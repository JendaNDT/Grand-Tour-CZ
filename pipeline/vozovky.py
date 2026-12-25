"""Vozovky: napojí mosty na břehy a vyhladí terén pod silnicemi, aby se po nich dalo jezdit.

Terén ČÚZK je holá zem bez mostů a u mostů začíná klesat k vodě dřív, než v modelu města začne
mostovka. Mezi břehem a mostem tak zůstávala díra až několik metrů hluboká.
"""
from dataclasses import dataclass, field

import numpy as np
import shapely
from scipy import sparse
from scipy.ndimage import gaussian_filter, gaussian_filter1d
from scipy.sparse.linalg import spsolve
from scipy.spatial import cKDTree
from shapely.ops import substring

from . import teren as T
from .do_unrealu import KROK_TERENU

JIZDNI = ("silnice", "silnice_neevidovana", "ulice", "cesta")
PRO_AUTA = ("silnice", "silnice_neevidovana", "ulice")
JEN_PESKY = ("ulice typu chodník", "ulice nesjízdná v sídle")
VLNA = 25.0           # kratší nerovnosti vozovky vyhladíme (metry)
KRAJNICE = 3.0        # na téhle šířce přejde vozovka plynule do okolí
POD_MOSTOVKOU = 0.03  # o kolik je zem pod mostovkou níž, aby neprosvítala
NAD_HRANOU = 0.01     # na konci mostovky ji zem naopak překryje: svislá hrana by zastavila chodce i kolo
NEJVYSSI_SCHOD = 0.6  # když je konec mostu výš nad břehem, vedou z něj schody a nic nezasypáváme
U_OSY = 2.0           # tak daleko od osy zůstávají výšky z `vyhlad` beze změny
U_MOSTU = 8.0         # u mostů se zem napojuje na mostovku, tam se dorovnávat nesmí
DOROVNANI = 3.0       # z jak širokého okolí se počítá rovina vozovky (metry)
DOSAH = 15            # jak daleko za koncem mostu hledáme břeh


@dataclass
class Zasyp:
    """Místo mezi břehem a mostovkou, kam doplníme zem."""
    plocha: object
    s: np.ndarray                     # vzdálenost podél osy mostu
    vysky: np.ndarray                 # a výška vozovky v ní
    stred: tuple                      # bod na ose uprostřed mezery


@dataclass
class Most:
    nazev: str
    osa: shapely.LineString           # osa prodloužená na obě strany o DOSAH
    objekty: list                     # části modelu města, které tvoří mostovku
    deska: object = None              # půdorys mostovky kolem osy
    zasypy: list = field(default_factory=list)


# ---------------------------------------------------------------- pomůcky

def vyhlazujeme(l):
    return l["druh"] in JIZDNI and l["podtyp"] != "ulice typu chodník"


def pro_auta(l):
    return l["druh"] in PRO_AUTA and l["podtyp"] not in JEN_PESKY


def _hladce(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def _pudorys(o):
    return shapely.union_all(shapely.polygons(o.body[o.strechy][:, :, :2])).buffer(0.01)


def vyska_mostovky(objekty, e, n):
    """Nejvyšší plocha objektů v zadaných bodech, mimo ně NaN."""
    e, n = np.asarray(e, float), np.asarray(n, float)
    v = np.full(e.shape, np.nan)
    for o in objekty:
        for (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) in o.body[o.strechy]:
            d = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
            if abs(d) < 1e-9:
                continue
            a = ((y1 - y2) * (e - x2) + (x2 - x1) * (n - y2)) / d
            b = ((y2 - y0) * (e - x2) + (x0 - x2) * (n - y2)) / d
            uvnitr = (a >= -1e-6) & (b >= -1e-6) & (a + b <= 1 + 1e-6)
            v[uvnitr] = np.fmax(v[uvnitr], (a * z0 + b * z1 + (1 - a - b) * z2)[uvnitr])
    return v


def vyska_site(pilot, teren, e, n):
    """Výška přesně na trojúhelnících terénu, které dostane Unreal (síť po KROK_TERENU metrech)."""
    h = teren[::KROK_TERENU, ::KROK_TERENU]
    x = np.clip((np.asarray(e, float) - pilot.vychod_0) / KROK_TERENU, 0, h.shape[1] - 1.0001)
    y = np.clip((pilot.sever_0 + pilot.velikost_m - np.asarray(n, float)) / KROK_TERENU, 0, h.shape[0] - 1.0001)
    s, r = x.astype(int), y.astype(int)
    u, v = x - s, y - r
    a, b, c, d = h[r, s], h[r, s + 1], h[r + 1, s], h[r + 1, s + 1]
    return np.where(u + v <= 1, a + u * (b - a) + v * (c - a), d + (1 - u) * (c - d) + (1 - v) * (b - d))


def _body_podel(cara, krok):
    s = np.linspace(0, cara.length, max(int(np.ceil(cara.length / krok)), 1) + 1)
    b = shapely.get_coordinates(shapely.line_interpolate_point(cara, s))
    dopredu = shapely.get_coordinates(shapely.line_interpolate_point(cara, np.minimum(s + 0.5, cara.length)))
    dozadu = shapely.get_coordinates(shapely.line_interpolate_point(cara, np.maximum(s - 0.5, 0)))
    smer = dopredu - dozadu
    return s, b, smer / np.maximum(np.linalg.norm(smer, axis=1, keepdims=True), 1e-9)


def _okno(pilot, plocha):
    """Body výškové mapy v obdélníku kolem plochy: (řádky, sloupce, východ, sever)."""
    x0, y0, x1, y1 = plocha.bounds
    s = np.arange(max(int(x0 - pilot.vychod_0), 0), min(int(x1 - pilot.vychod_0) + 2, pilot.velikost_m + 1))
    horni = pilot.sever_0 + pilot.velikost_m
    r = np.arange(max(int(horni - y1), 0), min(int(horni - y0) + 2, pilot.velikost_m + 1))
    r, s = (a.ravel() for a in np.meshgrid(r, s, indexing="ij"))
    return r, s, pilot.vychod_0 + s, horni - r


# ---------------------------------------------------------------- mosty

def najdi_mosty(pilot, teren, linie, ostatni):
    """Mosty a lávky, které mají v modelu města mostovku nad terénem."""
    pudorysy = [(o, _pudorys(o)) for o in ostatni if len(o.strechy)]
    mosty = []
    for l in linie:
        if l["druh"] not in ("most", "lavka"):
            continue
        osa = l["geometrie"]
        casti = [(o, g) for o, g in pudorysy if g.intersection(osa).length >= 5]     # pilíře a zdi osu jen přetnou
        if not casti:
            continue
        b = shapely.get_coordinates(osa)
        b = np.vstack([b[0] + _smer(osa, 0) * DOSAH, b, b[-1] + _smer(osa, 1) * DOSAH])
        most = Most(l["nazev"] or l["druh"], shapely.LineString(b), [o for o, _ in casti])
        _, body, _ = _body_podel(osa, 1.0)
        rozdil = T.vyska_v(pilot, teren, *body.T) - vyska_mostovky(most.objekty, *body.T)
        if np.nanmedian(rozdil) > 0.1:
            continue                     # silnice vede po zemi nad deskou podchodu, most tu nehraje roli
        most.deska = shapely.union_all([g for _, g in casti])
        mosty.append((most, osa))
    vsechny_osy = [(l["geometrie"]) for l in linie if l["druh"] in ("most", "lavka")]
    for most, osa in mosty:
        _pridej_zasyp(pilot, teren, most, [o for o in vsechny_osy if o is not osa])
    return [m for m, _ in mosty]


def _smer(cara, konec):
    """Směr ven z čáry na jejím začátku (0) nebo konci (1)."""
    a, b = (0, min(2, cara.length)) if konec == 0 else (cara.length, max(cara.length - 2, 0))
    a, b = (shapely.get_coordinates(cara.interpolate(x))[0] for x in (a, b))
    return (a - b) / np.linalg.norm(a - b)


def _sirka_desky(most, s, ostatni_osy):
    """Kolik metrů mostovky je vlevo a vpravo od osy v místě s."""
    bod = most.osa.interpolate(s)
    p = shapely.get_coordinates(bod)[0]
    q = shapely.get_coordinates(most.osa.interpolate(s + 0.5))[0] - shapely.get_coordinates(most.osa.interpolate(s - 0.5))[0]
    kolmo = np.array([-q[1], q[0]]) / np.linalg.norm(q)
    # Jedna deska může nést víc silnic vedle sebe, každá si pak bere jen svou půlku cesty k sousedovi.
    mez = min([25.0] + [bod.distance(o) / 2 - 1 for o in ostatni_osy if most.deska.intersection(o).length > 3])
    rozpeti = []
    for znamenko in (1, -1):
        paprsek = shapely.LineString([p, p + kolmo * znamenko * 25]).intersection(most.deska)
        prvni = [g for g in getattr(paprsek, "geoms", [paprsek]) if g.distance(bod) < 0.3 and g.length > 0]
        rozpeti.append(min(prvni[0].length if prvni else 0.0, mez))
    return rozpeti


def _pas(cara, vlevo, vpravo):
    return shapely.union_all([cara.buffer(max(vlevo, 0.5), single_sided=True), cara.buffer(-max(vpravo, 0.5), single_sided=True)])


def _pridej_zasyp(pilot, teren, most, ostatni_osy):
    s, b, _ = _body_podel(most.osa, 1.0)
    zem, deska = T.vyska_v(pilot, teren, *b.T), vyska_mostovky(most.objekty, *b.T)
    na = np.nonzero(np.isfinite(deska))[0]
    prvni, posledni = na[0], na[-1]
    sirky = [_sirka_desky(most, s[i], ostatni_osy) for i in np.linspace(prvni + 2, posledni - 2, 9).astype(int)]
    cely_pas = _pas(most.osa, *(max(w[i] for w in sirky) for i in (0, 1)))
    most.deska = most.deska.intersection(cely_pas)
    for konec, krok in ((prvni, -1), (posledni, 1)):
        breh = None
        i = konec + krok
        while 0 <= i + 2 * krok < len(s):
            rovno = max(abs(zem[i] - zem[i + krok]), abs(zem[i + krok] - zem[i + 2 * krok])) < 0.08
            if rovno and abs(zem[i] - deska[konec]) <= NEJVYSSI_SCHOD:
                breh = i
                break
            i += krok
        if breh is None:
            continue
        vlevo, vpravo = _sirka_desky(most, s[konec] - 3 * krok, ostatni_osy)
        pres = max(vlevo, vpravo)        # konec mostovky bývá zkosený, zasahujeme proto i vedle ní
        od, do = sorted((np.clip(s[breh] + krok * min(pres, 5), 0, s[-1]), np.clip(s[konec] - krok * pres, 0, s[-1])))
        plocha = _pas(substring(most.osa, od, do), vlevo, vpravo).difference(most.deska)
        plocha = plocha.buffer(-0.4, join_style="mitre").buffer(0.4, join_style="mitre")
        if plocha.is_empty:
            continue
        vysky = np.where(np.isfinite(deska), deska, zem)
        mezi = slice(min(breh, konec), max(breh, konec) + 1)
        vysky[mezi] = np.interp(s[mezi], *zip(*sorted([(s[breh], zem[breh]), (s[konec], deska[konec])])))
        most.zasypy.append(Zasyp(plocha, s, vysky, tuple((b[breh] + b[konec]) / 2)))


def zasyp_mezery(pilot, teren, mosty):
    """Doplní zem mezi břeh a mostovku. Terén tu jen zvedá, nikdy nesnižuje."""
    novy = teren.copy()

    def zvedni(osa, plocha, s, vysky, okraj):
        r, c, e, n = _okno(pilot, plocha.buffer(okraj))
        body = shapely.points(e, n)
        w = _hladce(1 - shapely.distance(body, plocha) / okraj)
        cil = np.interp(shapely.line_locate_point(osa, body), s, vysky)
        novy[r, c] = np.maximum(novy[r, c], teren[r, c] + np.maximum(cil - teren[r, c], 0) * w)

    for most in mosty:
        for z in most.zasypy:
            zvedni(most.osa, z.plocha, z.s, z.vysky, KRAJNICE)
    for nasyp in pilot.nasypy:           # nájezdy mezi zdmi, které v terénu ČÚZK chybí
        x, y, vysky = np.array(nasyp["body"], float).T
        osa = shapely.LineString(np.column_stack(pilot.z_mistnich(x, y)))
        s = shapely.line_locate_point(osa, shapely.points(shapely.get_coordinates(osa)))
        zvedni(osa, _pas(osa, nasyp["vlevo"], nasyp["vpravo"]), s, vysky + pilot.vyska_pocatku_m, KROK_TERENU)
    return novy


def srovnej_pod_mostovkami(pilot, teren, mosty):
    """Zem nesmí trčet skrz most. Konec mostovky těsně překryje a pak se pod ni plynule zanoří, takže nevznikne schod."""
    novy = teren.copy()
    for most in mosty:
        r, c, e, n = _okno(pilot, most.deska)
        body = shapely.points(e, n)
        uvnitr = shapely.contains(most.deska, body)
        r, c, body = r[uvnitr], c[uvnitr], body[uvnitr]
        strop = vyska_mostovky(most.objekty, e[uvnitr], n[uvnitr]) - POD_MOSTOVKOU
        od_konce = np.min([np.full(len(r), np.inf)] + [shapely.distance(body, z.plocha) for z in most.zasypy], axis=0)
        ctverec = KROK_TERENU * 2 ** 0.5     # nejdelší hrana v síti terénu, dál už konec mostovky neovlivní
        kraj = od_konce <= 2 * ctverec
        strop[od_konce <= ctverec] += POD_MOSTOVKOU + NAD_HRANOU
        trci = (novy[r, c] > strop) & (novy[r, c] < strop + 1)
        meni = np.isfinite(strop) & (kraj | trci)
        novy[r[meni], c[meni]] = strop[meni]
        for z in most.zasypy:                # vně mostovky zem na šířce krajnice plynule dojde k její hraně
            r, c, e, n = _okno(pilot, z.plocha)
            body = shapely.points(e, n)
            vne = shapely.contains(z.plocha, body) & shapely.dwithin(body, most.deska, KRAJNICE)
            r, c, body = r[vne], c[vne], body[vne]
            if not len(r):
                continue
            hrana = shapely.get_coordinates(shapely.shortest_line(most.deska.buffer(-0.15), body)).reshape(-1, 2, 2)[:, 0]
            schod = vyska_mostovky(most.objekty, *hrana.T) + NAD_HRANOU - novy[r, c]
            schod = np.where(np.abs(schod) < 0.4, schod, 0)          # NaN i velké rozdíly necháme být
            novy[r, c] += schod * (1 - shapely.distance(body, most.deska) / KRAJNICE)
    return novy


def vyska_na_moste(mosty, body, smery, vedle=0.0):
    """Výška mostovky v bodech cesty, která po mostě vede. Jinde (i pod mostem) NaN.

    `vedle`: vezme i body do téhle vzdálenosti od mostovky, s výškou nejbližšího místa na ní.
    """
    v = np.full(len(body), np.nan)
    bod = shapely.points(body)
    for most in mosty:
        blizko = shapely.dwithin(most.deska, bod, vedle)
        if not blizko.any():
            continue
        s = shapely.line_locate_point(most.osa, bod[blizko])
        osa = [shapely.get_coordinates(shapely.line_interpolate_point(most.osa, np.clip(s + d, 0, most.osa.length))) for d in (-0.5, 0.5)]
        podel = osa[1] - osa[0]
        podel /= np.maximum(np.linalg.norm(podel, axis=1, keepdims=True), 1e-9)
        ano = np.nonzero(blizko)[0][np.abs((podel * smery[blizko]).sum(1)) > 0.85]       # křížící cesty vedou pod mostem
        if len(ano):
            na_desce = body[ano]
            if vedle:
                na_desce = shapely.get_coordinates(shapely.shortest_line(most.deska.buffer(-0.3), bod[ano])).reshape(-1, 2, 2)[:, 0]
            v[ano] = np.fmax(v[ano], vyska_mostovky(most.objekty, *na_desce.T))
    return v


# ---------------------------------------------------------------- vyhlazení vozovek

def _profily(pilot, teren, linie, mosty):
    """Výšky os všech jízdních cest najednou, aby na sebe v křižovatkách navazovaly."""
    cary = []
    for l in linie:
        if not vyhlazujeme(l):
            continue
        s, b, smer = _body_podel(l["geometrie"], 1.0)
        kolmo, pul = np.column_stack([-smer[:, 1], smer[:, 0]]), l["sirka"] / 2
        most = vyska_na_moste(mosty, b, smer)
        # Silnice bývá širší než mostek pod ní. Kus vedle něj by se propadl k podchodu, patří do výšky mostovky.
        pevne = np.where(np.isfinite(most), most, vyska_na_moste(mosty, b, smer, pul) if pro_auta(l) else np.nan)
        kroky = np.arange(1, int(pul) + 1)
        vlevo, vpravo = (np.array([T.vyska_v(pilot, teren, *(b + kolmo * q * z).T) for q in kroky]) for z in (1, -1))
        sklon = np.median((vlevo - vpravo) / (2 * kroky[:, None]), axis=0)
        sklon = np.where(np.isfinite(pevne), 0, np.clip(sklon, -0.06, 0.06))
        sklon = gaussian_filter1d(sklon, 8, mode="nearest")
        cary.append(dict(cara=l["geometrie"], pul=pul, auta=pro_auta(l), s=s, body=b, smer=smer, sklon=sklon, na_moste=np.isfinite(most),
                         pevne=np.isfinite(pevne), mereno=np.where(np.isfinite(pevne), pevne, T.vyska_v(pilot, teren, *b.T))))
    zac = np.cumsum([0] + [len(c["s"]) for c in cary])
    mereno, body = np.concatenate([c["mereno"] for c in cary]), np.concatenate([c["body"] for c in cary])
    patri = np.repeat(np.arange(len(cary)), np.diff(zac))
    vaha = np.where(np.concatenate([c["pevne"] for c in cary]), 1e4, 1.0)

    radky, tuhost = [], (VLNA / (2 * np.pi)) ** 4        # při této tuhosti se vlna délky VLNA zmenší na polovinu
    for a, b in zip(zac[:-1], zac[1:]):
        i = np.arange(a + 1, b - 1)
        radky += [([j - 1, j, j + 1], [1, -2, 1], tuhost) for j in i]
    strom = cKDTree(body)
    for k, (a, b) in enumerate(zip(zac[:-1], zac[1:])):
        for konec, vedle in ((a, a + 1), (b - 1, b - 2)):
            for j in strom.query_ball_point(body[konec], 1.2):
                if patri[j] == k or abs(mereno[j] - mereno[konec]) > 0.5:
                    continue
                radky.append(([konec, j], [1, -1], 100.0))
                m = patri[j]
                if j in (zac[m], zac[m + 1] - 1) and k < m:      # dvě cesty jdou za sebou: hladce i přes spoj
                    dal = j + 1 if j == zac[m] else j - 1
                    u, v = body[konec] - body[vedle], body[dal] - body[j]
                    if u @ v > 0.85 * np.linalg.norm(u) * np.linalg.norm(v):
                        radky.append(([vedle, konec, j, dal], [1, -1, -1, 1], tuhost))
    r = np.concatenate([np.full(len(x[0]), i) for i, x in enumerate(radky)])
    A = sparse.csr_matrix((np.concatenate([np.array(x[1], float) * np.sqrt(x[2]) for x in radky]),
                           (r, np.concatenate([x[0] for x in radky]))), shape=(len(radky), len(mereno)))
    z = spsolve((A.T @ A + sparse.diags(vaha)).tocsc(), vaha * mereno)
    for c, a, b in zip(cary, zac[:-1], zac[1:]):
        c["vyska"] = z[a:b]
    return cary


def vyhlad(pilot, teren, linie, mosty):
    """Pod vozovkou nahradí terén hladkou plochou s mírným příčným sklonem, kraje plynule napojí."""
    citatel, jmenovatel, nejvic = (np.zeros_like(teren) for _ in range(3))
    for c in _profily(pilot, teren, linie, mosty):
        r, sl, e, n = _okno(pilot, c["cara"].buffer(c["pul"] + KRAJNICE))
        body = shapely.points(e, n)
        d = shapely.distance(body, c["cara"])
        blizko = d < c["pul"] + KRAJNICE
        r, sl, e, n, body, d = (x[blizko] for x in (r, sl, e, n, body, d))
        s = shapely.line_locate_point(c["cara"], body)
        i = np.abs(s[:, None] - c["s"][None]).argmin(1) if len(c["s"]) < 3 else np.clip(
            np.rint(s / c["s"][1]).astype(int), 0, len(c["s"]) - 1)
        # Za koncem slepé ulice už vozovka není, tam ji jen napojíme na okolí.
        za = np.where(s <= 0, -1, np.where(s >= c["cara"].length, 1, 0))
        presah = za * ((e - c["body"][i, 0]) * c["smer"][i, 0] + (n - c["body"][i, 1]) * c["smer"][i, 1])
        d = np.where(presah > 0.1, d + c["pul"], d)
        stranou = c["smer"][i, 0] * (n - c["body"][i, 1]) - c["smer"][i, 1] * (e - c["body"][i, 0])
        z = np.interp(s, c["s"], c["vyska"]) + np.interp(s, c["s"], c["sklon"]) * stranou
        w = _hladce(1 - (d - c["pul"]) / KRAJNICE) * ~c["na_moste"][i]
        # Šířka je jen odhad: kde kraj vozovky vychází na zeď nebo sráz, necháme terén být. Střed silnic a ulic
        # srovnáme vždy, polní a parkové cesty jen tam, kde to nevyžaduje velký zásah do svahu.
        w *= 1 - _hladce((np.abs(z - teren[r, sl]) - 0.5) / 0.5) * (_hladce(d - 2.5) if c["auta"] else 1)
        citatel[r, sl] += w * w * z
        jmenovatel[r, sl] += w * w
        nejvic[r, sl] = np.maximum(nejvic[r, sl], w)
    ano = jmenovatel > 1e-6
    novy = teren.copy()
    novy[ano] += nejvic[ano] * (citatel[ano] / jmenovatel[ano] - teren[ano])
    return novy


def dorovnej(pilot, teren, vozovka, osy, mosty):
    """Vyrovná terén pod těmi kusy vozovky, které jsou dál od osy a `vyhlad` na ně nedosáhl: každý bod leží v rovině okolní vozovky.

    `vozovka` a `osy` jsou v místních souřadnicích. Kolem osy se výšky nemění, u mostů taky ne.
    """
    m = np.arange(pilot.velikost_m + 1) - pilot.velikost_m / 2
    x, y = np.meshgrid(m, m)
    shapely.prepare(vozovka)
    na_ni = shapely.contains_xy(vozovka, x, y)
    r, s = np.nonzero(na_ni)
    body = shapely.points(x[r, s], y[r, s])
    u_osy = np.zeros(len(r), bool)
    u_osy[shapely.STRtree(body).query(osy, predicate="dwithin", distance=U_OSY)[1]] = True
    e, n = pilot.z_mistnich(x[r, s], y[r, s])
    u_mostu = np.zeros(len(r), bool)
    for most in mosty:
        u_mostu |= shapely.dwithin(shapely.points(e, n), shapely.union_all([most.deska, *(z.plocha for z in most.zasypy)]), U_MOSTU)
    vaha = np.zeros(teren.shape)
    vaha[r, s] = np.where(u_osy, 1.0, 0.25)
    hladke = lambda a: gaussian_filter(a, DOROVNANI, truncate=2.5)
    # Vážená rovina kolem každého bodu: součty vah, souřadnic a výšek v okně, posunuté na jeho střed.
    v, vx, vy = hladke(vaha), hladke(vaha * x), hladke(vaha * y)
    vxx, vyy, vxy = hladke(vaha * x * x), hladke(vaha * y * y), hladke(vaha * x * y)
    zaklad = float(teren[r, s].mean())
    z = np.where(vaha > 0, teren - zaklad, 0)
    vz, vxz, vyz = hladke(vaha * z), hladke(vaha * x * z), hladke(vaha * y * z)
    i = tuple(k[~u_osy & ~u_mostu] for k in (r, s))
    w = v[i]
    sx, sy, sz = vx[i] / w, vy[i] / w, vz[i] / w
    xx, yy, xy = vxx[i] / w - sx ** 2 + 0.05, vyy[i] / w - sy ** 2 + 0.05, vxy[i] / w - sx * sy
    xz, yz = vxz[i] / w - sx * sz, vyz[i] / w - sy * sz
    d = xx * yy - xy ** 2
    rovina = sz + (xz * yy - yz * xy) / d * (x[i] - sx) + (yz * xx - xz * xy) / d * (y[i] - sy) + zaklad
    zmena = rovina - teren[i]
    novy = teren.copy()
    novy[i] += zmena * (1 - _hladce((np.abs(zmena) - 0.5) / 0.5))              # zeď nebo sráz necháme být
    return novy


def srovnej(pilot, teren, linie, ostatni):
    """Vrátí terén připravený pro jízdu a mosty, které se na něj napojují."""
    mosty = najdi_mosty(pilot, teren, linie, ostatni)
    novy = vyhlad(pilot, zasyp_mezery(pilot, teren, mosty), linie, mosty)
    return srovnej_pod_mostovkami(pilot, novy, mosty), mosty


# ---------------------------------------------------------------- výšky cest a kontrola

def vysky_cesty(pilot, teren, mosty, cara, krok=5.0, zem=None):
    """Body cesty nejvýš po `krok` metrech i s výškou: po mostě vede po mostovce, jinde po zemi (se `zem` i po chodníku)."""
    cara = shapely.segmentize(cara, krok)
    b = shapely.get_coordinates(cara)
    s = shapely.line_locate_point(cara, shapely.points(b))
    kus = [shapely.get_coordinates(shapely.line_interpolate_point(cara, np.clip(s + d, 0, cara.length))) for d in (-0.3, 0.3)]
    smer = kus[1] - kus[0]
    smer /= np.maximum(np.linalg.norm(smer, axis=1, keepdims=True), 1e-9)
    most = vyska_na_moste(mosty, b, smer)
    return b, np.fmax(most, zem.vyska_utm(*b.T) if zem else vyska_site(pilot, teren, *b.T)), np.isfinite(most)


def jizda(zem, linie, mosty, krok=0.25, stranou=(-1.5, 0, 1.5)):
    """Projede všechny silnice a ulice třemi stopami po hotové zemi i s obrubníky.

    Vrátí výškové rozdíly na každém půlmetru (metry) a sklony na každých pěti metrech, obojí i s místem:
    dvě pole se sloupci (hodnota, východ, sever).
    """
    schody, sklony = [], []
    for l in linie:
        if not pro_auta(l):
            continue
        s, b, smer = _body_podel(l["geometrie"], krok)
        kolmo = np.column_stack([-smer[:, 1], smer[:, 0]])
        for q in stranou:
            p = b + kolmo * q
            z = np.fmax(vyska_na_moste(mosty, p, smer), zem.vyska_utm(*p.T))
            for kam, metru in ((schody, 0.5), (sklony, 5.0)):
                o = round(metru / krok)
                if len(z) > o:
                    kam.append(np.column_stack([np.abs(z[o:] - z[:-o]) / (metru if kam is sklony else 1), p[o // 2:o // 2 + len(z) - o]]))
    return np.concatenate(schody), np.concatenate(sklony)
