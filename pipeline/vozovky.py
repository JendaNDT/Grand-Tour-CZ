"""Vozovky: napojí mosty na břehy a vyhladí terén pod silnicemi, aby se po nich dalo jezdit.

Terén ČÚZK je holá zem bez mostů a u mostů začíná klesat k vodě dřív, než v modelu města začne
mostovka. Mezi břehem a mostem tak zůstávala díra až několik metrů hluboká.
"""
import math
from dataclasses import dataclass, field

import numpy as np
import shapely
from scipy import sparse
from scipy.ndimage import binary_dilation, distance_transform_edt, gaussian_filter, gaussian_filter1d, map_coordinates
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import spsolve
from scipy.spatial import cKDTree
from shapely.ops import substring

from . import teren as T
from .budovy import Objekt
from .do_unrealu import KROK_TERENU

JIZDNI = ("silnice", "silnice_neevidovana", "ulice", "cesta")
PRO_AUTA = ("silnice", "silnice_neevidovana", "ulice")
JEN_PESKY = ("ulice typu chodník", "ulice nesjízdná v sídle")
VLNA = 25.0           # kratší nerovnosti vozovky vyhladíme (metry)
KRAJNICE = 3.0        # na téhle šířce přejde vozovka plynule do okolí
NEJMENE = 2.5         # vozovka pro auta se rovná aspoň na téhle šířce od osy, i když je ulička užší
STOPA = 3.5           # aspoň tak daleko od osy se vyrovná i zeď nebo sráz: síť země má body po dvou metrech a kola jedou 1,5 m od osy
POD_MOSTOVKOU = 0.03  # o kolik je zem pod mostovkou níž, aby neprosvítala
NAD_HRANOU = 0.01     # na konci mostovky ji zem naopak překryje: svislá hrana by zastavila chodce i kolo
NEJVYSSI_SCHOD = 0.6  # když je konec mostu výš nad břehem, vedou z něj schody a nic nezasypáváme
KOLA, HRBOL = 1.5, 0.08       # kola jedou takhle daleko od osy a svah nebo zeď vedle silnice jim smí zvednout zem nejvýš o tolik
HRBOLU_DO = 0.16      # a jen tak, aby v prudké ulici nevyšlo stoupání ve stopě větší než tohle
MEZI_MOSTY = 20       # na tuhle vzdálenost se za koncem mostu hledá začátek dalšího
U_OSY = 2.0           # tak daleko od osy zůstávají výšky z `vyhlad` beze změny
U_MOSTU = 8.0         # u mostů se zem napojuje na mostovku, tam ji dorovnává až `dorovnej_u_mostu`
U_KOLEJE = 4.2        # tak daleko od osy tramvajové trati leží body sítě, na kterých koleje stojí
MIMO_TRAT = 2.0       # o tolik blíž k trati než k ose ulice už bod patří trati
VEDLE_VOZOVKY = 2.2   # u mostů se srovná i tenhle kousek za krajem vozovky, jinak by se síť země zvedala ke zdi už v ní
DVE_UROVNE = 0.3      # sousední body, ke kterým patří takhle různě vysoké silnice, odděluje zeď a nerovnají se podle sebe
DOROVNANI = 3.0       # z jak širokého okolí se počítá rovina vozovky (metry)
OBLOUK = 3.0          # na kolika metrech se pro výšky zakulatí lomy osy
DOSAH = 15            # jak daleko za koncem mostu hledáme břeh
NA_MOSTE = 1.0        # cesta vede po mostě, když se u jeho konce zem přiblíží k mostovce aspoň na tolik metrů
PODJEZD = 1.5         # cesta vede pod mostem, dokud je zem aspoň o tolik níž než mostovka
VOLNO = 2.0           # tak široko vedle podjezdu se nic nezasypává (síť země má body po dvou metrech)
PUL_TRATI = 4.0       # polovina šířky dvojkolejné tramvajové trati i s tím, o kolik bývá její čára vedle
MEZERA = 5.0          # tak široká mezera mezi dvěma mostovkami, přes kterou vede silnice, se zakryje deskou
NEJVETSI_SKLON = 0.145 # prudší ulice v městě není: víc vyjde jen tam, kde výškopis vede přes zeď nebo přes propustek
SKLON_KRIZOVATKY, PRUDKA = 0.06, 0.10       # nejvyšší sklon uvnitř křižovatky, do které ústí ulice s průměrným sklonem aspoň PRUDKA
SROVNANY_SKLON = 0.15    # kolem míst ze `srovnat` se vozovka upraví tak, aby na metr nestoupala víc než takhle
HRB = 0.5             # o tolik musí terén pod mostem vystupovat nad silnici, aby to byl dopočítaný hrb, a ne skutečná zem
KRAJ_HRBU = 0.3       # a tolik nejvýš smí nad nejnižším místem ležet oba jeho konce, když ulice nikam dál nevede
TLOUSTKA = 0.5        # doplněné desky
CHYBI_POD = 0.6       # most, který v modelu města není, se doplní, když terén pod ním klesá aspoň o tolik
PREDPOLI = 22         # z kolika metrů silnice před mostem se pozná, jak vysoko a v jakém sklonu na něj vede
DIRA_U_MOSTU = 0.15   # o tolik smí zem hned za mostovkou klesnout pod silnici, větší díru zakryje deska
ZABRADLI = 0.9, 0.2   # výška a tloušťka zídky na kraji doplněného mostu
U_KRIZOVATKY = 40     # na tolika metrech od křižovatky se hlídá, aby se výšky ulic, které se teprve rozcházejí, moc nelišily
VEDLE_SEBE = 6.0      # dokud jsou jejich osy blíž než takhle
SKLON_NAPRIC = 0.10   # a rozdíl výšek na metr, který mezi nimi smí být
NAJEZD = 45           # jak daleko po silnici od konce mostu hledáme místo, kde se nájezd potká se zemí


@dataclass
class Zasyp:
    """Místo mezi břehem a mostovkou, kam doplníme zem."""
    plocha: object
    s: np.ndarray                     # vzdálenost podél osy mostu
    vysky: np.ndarray                 # a výška vozovky v ní
    stred: tuple                      # bod na ose uprostřed mezery
    osa: object = None                # čára, podél které se `s` měří, když to není osa mostu


@dataclass
class Most:
    nazev: str
    osa: shapely.LineString           # osa prodloužená na obě strany o DOSAH
    objekty: list                     # části modelu města, které tvoří mostovku
    deska: object = None              # půdorys mostovky kolem osy
    zasypy: list = field(default_factory=list)
    nahore: dict = field(default_factory=dict)      # číslo cesty → její kus, který vede po mostě
    dole: dict = field(default_factory=dict)        # a kus, který vede pod ním
    podjezd: object = field(default_factory=shapely.Polygon)      # místo pro cesty pod mostem
    najezd: object = field(default_factory=shapely.Polygon)       # silnice těsně za koncem mostovky


# ---------------------------------------------------------------- pomůcky

def vyhlazujeme(l):
    return l["druh"] in JIZDNI and l["podtyp"] != "ulice typu chodník"


def pro_auta(l):
    return l["druh"] in PRO_AUTA and l["podtyp"] not in JEN_PESKY


def _hladce(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def _plochy(casti):
    """Sjednocení, ze kterého zbydou jen plochy. Prázdné vstupy a zbylé čáry by další počítání s tvary shodily."""
    casti = [g for g in shapely.get_parts([c for c in casti if not c.is_empty]) if g.geom_type == "Polygon"]
    return shapely.union_all(casti) if casti else shapely.Polygon()


def _pudorys(o):
    return shapely.union_all(shapely.polygons(o.body[o.strechy][:, :, :2])).buffer(0.01)


def vyska_mostovky(objekty, e, n, spodni=False):
    """Nejvyšší plocha objektů v zadaných bodech, mimo ně NaN. `spodni`: naopak ta nejnižší, tedy strop podjezdu."""
    vyber = np.fmin if spodni else np.fmax
    e, n = np.asarray(e, float), np.asarray(n, float)
    v = np.full(e.shape, np.nan)
    if not e.size:
        return v
    od, do = np.array([e.min(), n.min()]) - 0.01, np.array([e.max(), n.max()]) + 0.01
    for o in objekty:
        troj = o.body[o.strechy].reshape(-1, 3, 3)
        blizko = ((troj[..., :2].max(1) >= od) & (troj[..., :2].min(1) <= do)).all(1)
        for (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) in troj[blizko]:
            d = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
            if abs(d) < 1e-9:
                continue
            a = ((y1 - y2) * (e - x2) + (x2 - x1) * (n - y2)) / d
            b = ((y2 - y0) * (e - x2) + (x0 - x2) * (n - y2)) / d
            uvnitr = (a >= -1e-6) & (b >= -1e-6) & (a + b <= 1 + 1e-6)
            v[uvnitr] = vyber(v[uvnitr], (a * z0 + b * z1 + (1 - a - b) * z2)[uvnitr])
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

def _zem_v_okne(pilot, teren, b):
    """Výška země v bodech, mimo okno NaN: most bývá celý, i když je z něj v okně jen kus."""
    e, n = np.asarray(b, float).T
    uvnitr = (e >= pilot.vychod_0) & (e <= pilot.vychod_0 + pilot.velikost_m) & (n >= pilot.sever_0) & (n <= pilot.sever_0 + pilot.velikost_m)
    return np.where(uvnitr, T.vyska_v(pilot, teren, e, n), np.nan)


def _deska(ident, obrys, vyska, druh="zaplata", tloustka=TLOUSTKA):
    """Vodorovná deska s boky a spodkem. `vyska` vrátí výšku horní plochy v daných bodech."""
    troj = [t for t in shapely.get_parts(shapely.constrained_delaunay_triangles(obrys)) if t.area > 1e-5]
    if not troj:
        return None
    rohy = np.concatenate([shapely.get_coordinates(shapely.orient_polygons(t))[:3] for t in troj])
    nahore = np.column_stack([rohy, vyska(rohy)])
    if not np.isfinite(nahore).all():
        return None
    body, steny, strechy, kusy, posun = [], [], [], [], 0

    def pridej(b, t, stena):
        nonlocal posun
        t = np.asarray(t) + posun
        (steny if stena else strechy).append(t)
        kusy.append((posun, len(b), t, stena))
        body.append(b)
        posun += len(b)

    dolu = np.array([0, 0, tloustka])
    for i in range(0, len(rohy), 3):
        pridej(nahore[i:i + 3], [[0, 1, 2]], False)
        pridej(nahore[i:i + 3] - dolu, [[0, 2, 1]], False)
    for g in shapely.get_parts(shapely.orient_polygons(obrys)):
        for kruh in (g.exterior, *g.interiors):
            b = shapely.get_coordinates(kruh)
            b = np.column_stack([b, vyska(b)])
            for a, c in zip(b[:-1], b[1:]):
                pridej(np.array([a - dolu, c - dolu, c, a]), [[0, 1, 2], [0, 2, 3]], True)
    return Objekt(ident, np.concatenate(body), np.concatenate(steny), np.concatenate(strechy), {druh: 1.0}, kusy)


def doplnky(pilot, teren, linie, ostatni):
    """Mosty a podjezdy z ručních oprav čtverce (`desky`), které v terénu ani v modelu města nejsou. Doplní `linie` a `ostatni`, vrátí terén.

    nad: most po bodech osy, výšky mezi nimi jsou rovné. pres: totéž přes hrbol na mostovce, která v modelu je.
    pod: silnice podejde to, co je nad ní. Terén se prokope a výkop zakryje deska ve výšce původní země.
    """
    novy = teren.copy()
    for d in pilot.desky:
        b = np.column_stack(pilot.z_mistnich(*np.array([q[:2] for q in d["body"]], float).T))
        osa, pul = shapely.LineString(b), d["sirka"] / 2
        ma, zem = np.array([len(q) > 2 for q in d["body"]]), T.vyska_v(pilot, teren, *b.T)
        zname = ma | np.isin(np.arange(len(b)), (0, len(b) - 1))                      # na krajích platí zem, mezi známými výškami se vede rovně
        if d["druh"] == "pres":
            zem = np.fmax(vyska_mostovky([o for o in ostatni if len(o.strechy)], *b.T), zem)
        vysky = np.where(ma, np.array([q[2] if len(q) > 2 else 0 for q in d["body"]]) + pilot.vyska_pocatku_m, zem)
        s = shapely.line_locate_point(osa, shapely.points(b))[zname]
        vysky = vysky[zname]
        cil = lambda e, n: np.interp(shapely.line_locate_point(osa, shapely.points(e, n)), s, vysky)               # noqa: B023, E731
        ident = "doplnek_{:.0f}_{:.0f}".format(*b[0])
        if d["druh"] != "pod":
            obrys = shapely.segmentize(osa.buffer(pul, cap_style="flat", join_style="mitre"), 3.0)
            ostatni.append(_deska(ident, obrys, lambda q: cil(*q.T), "zaplata" if d["druh"] == "pres" else "doplnek"))
            if d["druh"] == "nad":
                linie.append(dict(druh="most", geometrie=osa, nazev=d["nazev"], podtyp="", sirka=d["sirka"], vrstva=1, objekt=ident, cislo_cary=-round(b[0][0] % 1e5 * 10)))
            continue
        r, c, e, n = _okno(pilot, osa.buffer(pul + VOLNO, cap_style="flat"))
        uvnitr = shapely.contains_xy(osa.buffer(pul + VOLNO, cap_style="flat"), e, n)
        r, c = r[uvnitr], c[uvnitr]
        novy[r, c] = np.minimum(novy[r, c], cil(e[uvnitr], n[uvnitr]))
        k = np.arange(0, osa.length, 0.5)
        na_ose = shapely.get_coordinates(shapely.line_interpolate_point(osa, k))
        zakryt = k[T.vyska_v(pilot, teren, *na_ose.T) - np.interp(k, s, vysky) > 3.0]
        if len(zakryt):
            obrys = substring(osa, zakryt[0], zakryt[-1]).buffer(pul + VOLNO + KROK_TERENU, cap_style="flat")
            ostatni.append(_deska(ident, shapely.segmentize(obrys, 3.0), lambda q: T.vyska_v(pilot, teren, *q.T) + 0.02, "doplnek"))
    return novy


def _pokracovani(cary, l, bod, smer, delka):
    """Body po metru po cestě `l` od bodu směrem `smer` ven. Na konci cesty se pokračuje tou, která na ni navazuje nejrovněji, a když žádná není, rovně."""
    ven, videne = [np.asarray(bod, float)], {id(l)} if l else set()
    g = l["geometrie"] if l else None
    while len(ven) <= delka:
        if g is None:
            ven.append(ven[-1] + smer)
            continue
        s, d = g.project(shapely.Point(ven[-1])), 0.5
        a, b = (shapely.get_coordinates(g.interpolate(np.clip(s + z * d, 0, g.length)))[0] for z in (-1, 1))
        krok = 1 if (b - a) @ smer > 0 else -1
        while len(ven) <= delka and 0 <= s + krok <= g.length:
            s += krok
            ven.append(shapely.get_coordinates(g.interpolate(s))[0])
        if len(ven) > 1:
            smer = ven[-1] - ven[-2]
            smer = smer / max(np.hypot(*smer), 1e-9)
        konec, dalsi = shapely.Point(g.coords[-1 if krok > 0 else 0]), []
        for o in cary:
            if id(o) not in videne and o["geometrie"].distance(konec) < 0.5:
                q = o["geometrie"]
                for k in (0, 1):
                    if shapely.Point(q.coords[-k]).distance(konec) < 0.5:
                        dalsi.append((float(-_smer(q, k) @ smer), o["cislo_cary"], q, id(o)))
        rovne = max(dalsi, key=lambda x: x[:2], default=(0,))
        g = rovne[2] if rovne[0] > 0.8 else None
        if g is not None:
            videne.add(rovne[3])
    return np.array(ven)


def _sirka_z_mapy(osa, plocha):
    """Kolik metrů mostu z technické mapy je vlevo a vpravo od osy, nebo None."""
    strany = []
    for s in np.linspace(0.2, 0.8, 7) * osa.length:
        p, q = (shapely.get_coordinates(osa.interpolate(s + d))[0] for d in (0, 0.5))
        kolmo = np.array([p[1] - q[1], q[0] - p[0]]) / np.hypot(*(q - p))
        dvojice = []
        for z in (1, -1):
            useky = [g for g in shapely.get_parts(shapely.LineString([p, p + kolmo * z * 20]).intersection(plocha)) if g.distance(shapely.Point(p)) < 0.3]
            dvojice.append(useky[0].length if useky else 0.0)
        strany.append(dvojice)
    vlevo, vpravo = np.median(strany, axis=0)
    return (float(vlevo), float(vpravo)) if min(vlevo, vpravo) > 0.8 else None


def chybejici_mosty(pilot, teren, linie, ostatni, mapa, centrum):
    """Mostovky, které mapa zná a model města ne: na okraji města a na dálnici. Bez nich by silnice spadla do zářezu pod sebou.

    Výšku a sklon dá zem před mostem a za ním, šířku technická mapa, a když v ní most není, šířka cesty. Doplní `linie` a `ostatni`.
    """
    pudorysy = [_pudorys(o) for o in ostatni if len(o.strechy)]
    mosty = [l for l in linie if l["druh"] in ("most", "lavka")]
    cary = [l for l in linie if l["druh"] not in ("most", "lavka", "podjezd") and "cislo_cary" in l]
    podle_mapy = _plochy([g for d, g in (mapa or {}).items() if d.endswith("_most")])
    podle_mapy = podle_mapy if podle_mapy.is_empty else vozovka_utm(pilot, podle_mapy).buffer(0.2)
    doplneno, osy_mostu = 0, [m["geometrie"] for m in mosty]
    for l, osa in zip(mosty, osy_mostu):
        if "objekt" in l or osa.intersects(centrum) or any(g.intersection(osa).length >= min(5, 0.5 * osa.length) for g in pudorysy):
            continue
        spolu = {}
        for o in cary:
            if o["geometrie"].distance(osa) < 1.5:
                spolu.setdefault(o["cislo_cary"], []).append(o)
        po = [min(q, key=lambda o: o["cislo_cary"]) for q in spolu.values() if sum(o["geometrie"].intersection(osa.buffer(1.5)).length for o in q) > 0.8 * osa.length]
        po = min(po, key=lambda o: (not pro_auta(o), -o["sirka"], o["cislo_cary"]), default=None)
        konce = []
        for k in (0, 1):
            u_konce = po and min(spolu[po["cislo_cary"]], key=lambda o: o["geometrie"].distance(shapely.Point(osa.coords[-k])))
            b = _pokracovani(cary, u_konce, osa.coords[-k], _smer(osa, k), PREDPOLI)
            z, t = _zem_v_okne(pilot, teren, b), np.arange(len(b))
            if not np.isfinite(z).all():
                break
            sklon, vyska = np.polyfit(t[8:], z[8:], 1)
            rovne = np.abs(z - vyska - sklon * t) < 0.15
            i = next((i for i in range(11) if rovne[i:i + 3].all()), int(z[:9].argmax()))
            konce.append((b[:i + 1], float(z[i]), float(np.clip(sklon, -0.06, 0.06))))
        if len(konce) < 2:                                          # kousek mostu za oknem: celý ho má soused
            continue
        (b0, z0, k0), (b1, z1, k1) = konce
        cela = shapely.LineString(np.vstack([b0[::-1], shapely.get_coordinates(osa)[1:-1], b1]))
        d = cela.length

        def cil(b, z0=z0, z1=z1, m0=-k0 * d, m1=k1 * d, cela=cela, d=d):
            u = shapely.line_locate_point(cela, shapely.points(np.asarray(b)[:, :2])) / d
            return (2 * u ** 3 - 3 * u ** 2 + 1) * z0 + (u ** 3 - 2 * u ** 2 + u) * m0 + (3 * u ** 2 - 2 * u ** 3) * z1 + (u ** 3 - u ** 2) * m1

        _, body, _ = _body_podel(osa, 1.0)
        nad = np.nanmax(cil(body) - _zem_v_okne(pilot, teren, body))
        if not nad > CHYBI_POD:
            continue
        auta, koleje = po is not None and pro_auta(po), po is not None and po["druh"] in ("zeleznice", "vlecka", "tramvaj")
        pul = po["sirka"] / 2 + 1.0 if auta else (2.5 if po.get("jedna_kolej", True) else 4.5) if koleje else max(po["sirka"] if po else 0, l["sirka"] if l["druh"] == "lavka" else 3.0) / 2 + 0.3
        strany = _sirka_z_mapy(osa, podle_mapy) or (pul, pul)
        if auta:
            strany = [max(q, po["sirka"] / 2 + 0.3) for q in strany]
        for m in osy_mostu:                                         # dva mosty těsně vedle sebe se nepřekrývají
            c = m.centroid
            if m is not osa and osa.distance(c) < sum(strany) and abs(_smer(osa, 1) @ _smer(m, 1)) > 0.9:
                a, b = shapely.get_coordinates(osa)[[0, -1]]
                strana = 0 if (b - a)[0] * (c.y - a[1]) - (b - a)[1] * (c.x - a[0]) > 0 else 1
                strany = [min(q, osa.distance(c) / 2) if i == strana else q for i, q in enumerate(strany)]
        ident = "most_{:.0f}_{:.0f}".format(*shapely.get_coordinates(osa.interpolate(0.5, True))[0])
        deska = _deska(ident, shapely.segmentize(_pas(cela, *strany).buffer(0), 3.0), cil, "doplnek")
        if deska is None:
            continue
        ostatni.append(deska)
        l.update(geometrie=cela, objekt=ident)
        doplneno += 1
        if nad > 1.2:
            vyska, tloustka = ZABRADLI
            pasky = _pas(osa, *(q + tloustka for q in strany)).difference(_pas(osa, *strany))
            pasky = pasky.buffer(-0.03, join_style="mitre").buffer(0.03, join_style="mitre")      # bez vlasových výběžků, které by na konci mostu přehradily silnici
            for i, g in enumerate(shapely.get_parts(pasky)):
                if g.geom_type == "Polygon" and g.area > 0.3 and (zidka := _deska(f"{ident}_z{i}", shapely.segmentize(g, 3.0), lambda q: cil(q) + vyska, "zabradli", vyska + TLOUSTKA)):       # noqa: B023
                    ostatni.append(zidka)
    return doplneno


def zaplaty(linie, ostatni):
    """Desky přes úzké mezery mezi souběžnými mostovkami, po kterých vede silnice nebo tramvaj: model města je vynechává."""
    osy = [l["geometrie"] for l in linie if l["druh"] in ("most", "lavka")]
    if not osy:
        return []
    osy, desky = shapely.union_all(osy), []
    for o in ostatni:
        if len(o.strechy):
            g = _pudorys(o)
            if g.intersection(osy).length >= 5:
                desky.append((o, g))
    if not desky:
        return []
    cele = shapely.union_all([g for _, g in desky])
    vnitrek = cele.buffer(-0.1)
    mezery = cele.buffer(MEZERA / 2, join_style="mitre").buffer(-MEZERA / 2, join_style="mitre").difference(cele)
    pasy = [l["geometrie"].buffer(l["sirka"] / 2 + 1 if pro_auta(l) else PUL_TRATI, cap_style="flat") for l in linie if (pro_auta(l) or l["druh"] == "tramvaj") and l["geometrie"].intersects(cele.buffer(2.5))]
    hotove = []
    for g in shapely.get_parts(mezery.intersection(shapely.union_all(pasy))) if pasy else []:
        if g.geom_type != "Polygon" or g.area < 0.02:
            continue
        # O kousek přesahuje na obě strany, aby mezi deskou a mostovkou nebyla spára.
        g = shapely.segmentize(g.buffer(0.15, join_style="mitre").simplify(0.03), 2.0)
        u_kraje = lambda q: shapely.get_coordinates(shapely.shortest_line(vnitrek, shapely.points(q))).reshape(-1, 2, 2)[:, 0]        # noqa: E731
        deska = _deska("zaplata_{:.0f}_{:.0f}".format(*g.representative_point().coords[0]), g, lambda q: vyska_mostovky([o for o, _ in desky], *u_kraje(q).T))
        if deska:
            hotove.append(deska)
    return hotove


def najdi_mosty(pilot, teren, linie, ostatni):
    """Mosty a lávky, které mají v modelu města mostovku nad terénem."""
    pudorysy = [(o, _pudorys(o)) for o in ostatni if len(o.strechy)]
    mosty, doplnene = [], {l["objekt"] for l in linie if "objekt" in l}
    for l in linie:
        if l["druh"] not in ("most", "lavka"):
            continue
        osa = l["geometrie"]
        # Pilíře a zdi osu jen přetnou. Doplněný most je jen jeho deska, i když vede pod jiným mostem.
        casti = [(o, g) for o, g in pudorysy if (o.id == l["objekt"] if "objekt" in l else o.id not in doplnene and g.intersection(osa).length >= 5)]
        if not casti:
            continue
        casti += [(o, g) for o, g in pudorysy if "zaplata" in o.atributy and any(shapely.dwithin(g, d, 0.1) for _, d in casti) and all(o is not c for c, _ in casti)]
        b = shapely.get_coordinates(osa)
        b = np.vstack([b[0] + _smer(osa, 0) * DOSAH, b, b[-1] + _smer(osa, 1) * DOSAH])
        most = Most(l["nazev"] or l["druh"], shapely.LineString(b), [o for o, _ in casti])
        _, body, _ = _body_podel(osa, 1.0)
        rozdil = _zem_v_okne(pilot, teren, body) - vyska_mostovky(most.objekty, *body.T)
        if np.isfinite(rozdil).any() and np.nanmedian(rozdil) > 0.1:
            continue                     # silnice vede po zemi nad deskou podchodu, most tu nehraje roli
        most.deska = shapely.union_all([g for _, g in casti])
        mosty.append((most, osa))
    vsechny_osy = [(l["geometrie"]) for l in linie if l["druh"] in ("most", "lavka")]
    for most, osa in mosty:
        _pridej_zasyp(pilot, teren, most, [o for o in vsechny_osy if o is not osa])
    mosty = [m for m, _ in mosty]
    # Mezi dvěma souběžnými mosty a na odbočce mezi nimi zbývá deska, která nepřipadla žádné ose.
    cele = {id(o): g for o, g in pudorysy}
    zbytek = _plochy([_plochy([cele[id(o)] for m in mosty for o in m.objekty]).difference(_plochy([m.deska for m in mosty]))])
    for m in mosty:
        m.deska = _plochy([m.deska, *(cele[id(o)] for o in m.objekty if o.id in doplnene), _plochy([cele[id(o)] for o in m.objekty]).intersection(zbytek).intersection(m.osa.buffer(5, cap_style="flat"))])
    _kudy_vedou(pilot, teren, mosty, linie)
    _dlouhe_najezdy(pilot, teren, mosty, linie)
    return mosty


def prechodove_desky(pilot, teren, linie, ostatni, mosty):
    """Krátká deska za koncem mostovky, kde zem hned u ní padá pod most.

    Stojí-li opěra těsně u spodní silnice, nemá síť země s body po dvou metrech kde klesnout a za mostem by zůstala díra.
    Doplní `ostatni` i mosty, vrátí počet desek.
    """
    cary, desky, pocet = [l for l in linie if l["druh"] not in ("most", "lavka", "podjezd") and "cislo_cary" in l], _plochy([m.deska for m in mosty]), 0
    for most in mosty:
        for l in (l for c in sorted(most.nahore) for l in cary if l["cislo_cary"] == c and l["geometrie"].distance(most.deska) < 1):
            if not pro_auta(l):
                continue
            s, b, smer = _body_podel(l["geometrie"], 0.5)
            na, pul = shapely.contains_xy(desky, b), l["sirka"] / 2 + 0.5
            useky = _useky_nahore(most, l["cislo_cary"], l["geometrie"]) if any(l["cislo_cary"] in m.dole for m in mosty) else [(0, np.inf)]
            for krok in (-1, 1):
                for i in np.nonzero(na[max(-krok, 0):len(na) - max(krok, 0)] & ~na[max(krok, 0):len(na) - max(-krok, 0)])[0] + max(-krok, 0):
                    if not shapely.dwithin(most.deska, shapely.Point(b[i]), 0.1) or not any(od - 1.5 <= s[i] <= do + 1.5 for od, do in useky):
                        continue
                    ven = _pokracovani(cary, l, b[i], smer[i] * krok, MEZI_MOSTY)
                    if shapely.contains_xy(desky, ven[2:7]).any():               # za spárou pokračuje další most
                        continue
                    osa = np.gradient(ven, axis=0)
                    kolmo = np.column_stack([-osa[:, 1], osa[:, 0]]) / np.maximum(np.linalg.norm(osa, axis=1, keepdims=True), 1e-9)
                    napric, dovnitr = np.linspace(-pul, pul, int(4 * pul) + 1), np.arange(0, 4 * pul, 0.5)
                    zacatky = []
                    for q in napric:                                             # kde na téhle čáře mostovka končí
                        p = np.vstack([(ven[0] - osa[0] * dovnitr[:, None] + kolmo[0] * q)[::-1], ven[1:] + kolmo[1:] * q])
                        ano = np.nonzero(shapely.contains_xy(desky, p))[0]
                        zacatky.append(p[ano[-1]] if len(ano) else p[len(dovnitr) - 1])
                    # Když kousek dál začíná další mostovka, vede deska až na ni, i na její šikmý konec.
                    dalsi = np.nonzero(np.all([shapely.contains_xy(desky, ven[2:] + kolmo[2:] * q) for q in (-2, 0, 2)], axis=0))[0]
                    for delka in (dalsi[0] + 2,) if len(dalsi) else (5, 9, 15):
                        kraj = ven[delka] + kolmo[delka] * napric[:, None]
                        boky = [ven[1:delka] + kolmo[1:delka] * q for q in (pul, -pul)]
                        boky = [k[(k - zacatky[j]) @ osa[0] > 0.3] for k, j in zip(boky, (-1, 0))]
                        obrys = shapely.Polygon(np.vstack([zacatky, boky[0], kraj[::-1], boky[1][::-1]])).buffer(0)
                        vnitrek, konec = most.deska.buffer(-0.1), shapely.LineString(kraj)
                        zem_konce = vyska_site(pilot, teren, *kraj.T)
                        for m in mosty if len(dalsi) else ():
                            if m is not most:
                                zem_konce = np.fmax(zem_konce, vyska_mostovky(m.objekty, *kraj.T))
                        na_konci = zem_konce[len(napric) // 2]
                        rovina = np.clip(zem_konce, na_konci - 0.05 * np.abs(napric), na_konci + 0.05 * np.abs(napric))      # deska končí v rovině silnice, i když vedle ní zem ještě padá

                        def cil(q, vnitrek=vnitrek, konec=konec, most=most, kraj=kraj, rovina=rovina):
                            q = shapely.points(np.asarray(q)[:, :2])
                            u_mostu, u_zeme = (shapely.get_coordinates(shapely.shortest_line(g, q)).reshape(-1, 2, 2)[:, 0] for g in (vnitrek, konec))
                            a, c = (shapely.distance(q, shapely.points(k)) for k in (u_mostu, u_zeme))
                            t = np.clip(a / np.maximum(a + c, 1e-6), 0, 1)
                            return vyska_mostovky(most.objekty, *u_mostu.T) * (1 - t) + rovina[np.linalg.norm(u_zeme[:, None] - kraj[None], axis=2).argmin(1)] * t

                        z = cil(np.vstack([ven[:1], ven[delka:delka + 1]]))
                        if abs(z[1] - z[0]) < 0.12 * delka and (rovina - zem_konce)[np.abs(napric) < 2].max() < DIRA_U_MOSTU:
                            break
                    x0, y0, x1, y1 = obrys.bounds
                    x, y = (k.ravel() for k in np.meshgrid(np.arange(x0, x1, 0.5), np.arange(y0, y1, 0.5)))
                    v = shapely.contains_xy(obrys, x, y) & ~shapely.contains_xy(desky, x, y)
                    if not v.any() or not np.nanmax(cil(np.column_stack([x[v], y[v]])) - vyska_site(pilot, teren, x[v], y[v])) > DIRA_U_MOSTU:
                        continue
                    deska = _deska("prechod_{:.0f}_{:.0f}".format(*b[i]), shapely.segmentize(obrys, 1.0), cil, "zaplata")
                    if deska is None:
                        continue
                    ostatni.append(deska)
                    most.objekty.append(deska)
                    most.deska = _plochy([most.deska, obrys.buffer(0.01)])
                    pocet += 1
    return pocet


def _sikmy_konec(osa, pul, deska):
    """Rohy silnice u šikmo useknuté mostovky: osa z ní už sjela nebo ještě nesjela, kraj silnice je na tom opačně. Pod nimi je vždycky opěra."""
    s, b, smer = _body_podel(osa, 0.5)
    na, kolmo, rohy = shapely.contains_xy(deska, b), np.column_stack([-smer[:, 1], smer[:, 0]]), []
    napric = np.arange(-pul, pul + 0.01, 0.5)
    for krok in (-1, 1):
        for i in np.nonzero(na[max(-krok, 0):len(na) - max(krok, 0)] & ~na[max(krok, 0):len(na) - max(-krok, 0)])[0] + max(-krok, 0):
            zpet = np.clip(i - krok * np.arange(int(4 * pul)), 0, len(b) - 1)
            hloubka = [np.argmax(k) if (k := shapely.contains_xy(deska, b[zpet] + kolmo[zpet] * q)).any() else 0 for q in napric]
            ven = b[i + krok] + kolmo[i + krok] * napric[:, None]
            rohy.append(shapely.Polygon(np.vstack([ven, (b[zpet[hloubka]] + kolmo[zpet[hloubka]] * napric[:, None])[::-1]])).buffer(0))
    return rohy


def _useky_nahore(most, cislo, cara):
    """[(od, do)] v metrech podél čáry: kde cesta vede po mostě. Smyčka, která svůj most i podjíždí, má totéž číslo nahoře i dole."""
    useky = []
    for kus in shapely.get_parts(most.nahore[cislo]):
        konce = shapely.points([kus.coords[0], kus.coords[-1]])
        if shapely.distance(cara, konce).max() < 0.5:
            useky.append(tuple(sorted(shapely.line_locate_point(cara, konce))))
    return useky


def _po_moste(most, l, mosty):
    """Cesta z mostu bez kusu, kterým smyčka projíždí pod ním."""
    c = l["cislo_cary"]
    if not any(c in m.dole for m in mosty):
        return l["geometrie"]
    return _spoj([substring(g, max(od - DOSAH, 0), min(do + DOSAH, g.length)) for g in shapely.get_parts(l["geometrie"]) for od, do in _useky_nahore(most, c, g)])


def _spoj(cary):
    return shapely.multilinestrings([g for g in cary if g.geom_type == "LineString" and g.length > 0])


def _podle_cisla(cary):
    """{číslo: cesta celá}: okno čtverce rozřízne cestu, která z něj vyjde a zase se vrátí, na víc kusů se stejným číslem."""
    vysledek = {}
    for l in cary:
        c = l["cislo_cary"]
        vysledek[c] = l if c not in vysledek else l | dict(geometrie=shapely.multilinestrings(np.concatenate([shapely.get_parts(q["geometrie"]) for q in (vysledek[c], l)])))
    return vysledek


def _kudy_vedou(pilot, teren, mosty, linie):
    """U každé cesty, která se s mostem kříží nebo vede souběžně s ním, rozhodne, jestli je na něm, nebo pod ním."""
    cary = [l for l in linie if l["druh"] not in ("most", "lavka", "podjezd") and "cislo_cary" in l]
    strom, behy = shapely.STRtree([l["geometrie"] for l in cary]), []
    for most in mosty:
        for j in np.sort(strom.query(most.deska, predicate="intersects")):
            l = cary[j]
            s, b, smer = _body_podel(l["geometrie"], 1.0)
            na = shapely.contains_xy(most.deska, b)
            i = np.nonzero(na)[0]
            if not len(i):
                continue
            rovne = _podel_osy(most, b, smer)
            for beh in np.split(i, np.nonzero(np.diff(i) > 3)[0] + 1):
                od, do = beh[0], beh[-1]
                deska = vyska_mostovky(most.objekty, *b[od:do + 1].T)
                if not np.isfinite(deska).any():
                    continue
                kraje, uvnitr = [], []
                for i0, krok, kraj in ((od, -1, deska[np.isfinite(deska)][0]), (do, 1, deska[np.isfinite(deska)][-1])):
                    ven = np.arange(i0 + krok, i0 + krok * (DOSAH + 1), krok)
                    ven = ven[(ven >= 0) & (ven < len(s))]
                    if len(ven) and any(m is not most and shapely.contains_xy(m.deska, b[ven[:3]]).any() for m in mosty):
                        uvnitr.append(b[i0])                             # za koncem mostovky začíná další most, rozhodne se podle něj
                        continue
                    zem = _zem_v_okne(pilot, teren, b[ven]) if len(ven) else np.zeros(0)
                    if np.isfinite(zem).any():
                        kraje.append(bool(np.nanmin(np.abs(zem - kraj)) <= NA_MOSTE))
                    elif not len(ven):
                        uvnitr.append(b[i0])                             # cesta na mostě končí
                od_osy = float(np.median(shapely.distance(shapely.points(b[od:do + 1]), most.osa)))
                podel = rovne[od:do + 1].mean() > 0.5
                if podel and od_osy < 0.5:
                    nahore = True
                elif podel and kraje:
                    nahore = all(kraje) or (any(kraje) and od_osy < 4 and not uvnitr)
                else:
                    nahore = None if podel or (uvnitr and all(kraje)) else False
                kus = substring(l["geometrie"], s[max(od - 1, 0)], s[min(do + 1, len(s) - 1)])
                behy.append(dict(kus=kus, most=most, l=l, s=s, b=b, od=od, do=do, nahore=nahore, podel=podel, uvnitr=uvnitr, deska=float(np.nanmedian(deska))))
        for l in (cary[j] for j in np.sort(strom.query(most.deska, predicate="dwithin", distance=5.0))):
            if pro_auta(l) and not l["geometrie"].intersects(most.deska) and l["geometrie"].distance(most.deska) < l["sirka"] / 2:       # osa vede těsně vedle mostovky, krajem silnice pod ní
                s, b, _ = _body_podel(l["geometrie"], 1.0)
                i = np.nonzero(shapely.dwithin(most.deska, shapely.points(b), l["sirka"] / 2))[0]
                for beh in np.split(i, np.nonzero(np.diff(i) > 3)[0] + 1):
                    p = shapely.get_coordinates(shapely.shortest_line(most.deska.buffer(-0.3), shapely.points(b[beh]))).reshape(-1, 2, 2)[:, 0]
                    deska = vyska_mostovky(most.objekty, *p.T)
                    if len(beh) > 1 and np.isfinite(deska).any() and np.nanmax(_zem_v_okne(pilot, teren, b[beh]) - deska) < -PODJEZD:
                        kus = substring(l["geometrie"], s[beh[0]], s[beh[-1]])
                        behy.append(dict(kus=kus, most=most, l=l, s=s, b=b, od=beh[0], do=beh[-1], nahore=False, podel=False, uvnitr=[], deska=float(np.nanmedian(deska))))
    for _ in range(4):                                                   # co se nepozná samo, řekne cesta, která na ni na mostě navazuje
        for x in behy:
            if x["nahore"] is None:
                for y in behy:
                    if y is not x and y["nahore"] is not None and any(y["kus"].distance(shapely.Point(q)) < 3.0 and y["l"]["geometrie"].distance(shapely.Point(q)) < 1.0 for q in x["uvnitr"]):
                        x["nahore"] = y["nahore"]
                        break
    for x in behy:
        most, geom, cislo, kus = x["most"], x["l"]["geometrie"], x["l"]["cislo_cary"], x["kus"]
        nahore = x["podel"] if x["nahore"] is None else x["nahore"]
        s, b, od, do = x["s"], x["b"], x["od"], x["do"]
        kam = most.nahore if nahore else most.dole
        kam[cislo] = kus.union(kam[cislo]) if cislo in kam else kus
        if nahore or x["l"]["druh"] in ("zeleznice", "vlecka"):
            continue
        zem = _zem_v_okne(pilot, teren, b)
        hluboko = zem < x["deska"] - PODJEZD
        if not hluboko[od:do + 1].any():
            continue
        while od > 0 and hluboko[od - 1] and s[x["od"]] - s[od - 1] < 25:
            od -= 1
        while do < len(s) - 1 and hluboko[do + 1] and s[do + 1] - s[x["do"]] < 25:
            do += 1
        most.podjezd = most.podjezd.union(substring(geom, s[od], s[do]).buffer(x["l"]["sirka"] / 2 + VOLNO, cap_style="flat"))
    desky, podle_cisla = _plochy([m.deska for m in mosty]), _podle_cisla(cary)
    for most in mosty:
        if not most.podjezd.is_empty:                                    # za koncem mostovky už pod silnicí z mostu nic nevede
            z_mostu = [_po_moste(most, podle_cisla[c], mosty).intersection(most.deska.buffer(DOSAH)).difference(desky).buffer(podle_cisla[c]["sirka"] / 2 + 0.5, cap_style="flat") for c in most.nahore]
            z_mostu += [r for c in most.nahore for g in shapely.get_parts(_po_moste(most, podle_cisla[c], mosty)) for r in _sikmy_konec(g, podle_cisla[c]["sirka"] / 2 + 0.5, desky)]
            # Opěra stojí hned vedle spodní cesty: kraj mostovky musí mít oporu na dvou bodech sítě, jinak by se u něj zem propadla. Do cesty ale nesmí.
            pod = _plochy([podle_cisla[c]["geometrie"].buffer(podle_cisla[c]["sirka"] / 2 + 0.3, cap_style="flat") for c in most.dole])
            kola = _plochy([podle_cisla[c]["geometrie"].buffer(max(podle_cisla[c]["sirka"] / 2 + 0.3, KOLA + KROK_TERENU * 2 ** 0.5), cap_style="flat") for c in most.dole if pro_auta(podle_cisla[c])])
            z_mostu = _plochy([_plochy(z_mostu).difference(most.deska).difference(kola)])
            most.podjezd = _plochy([most.podjezd.difference(z_mostu).difference(z_mostu.buffer(KROK_TERENU * 1.5).difference(pod).difference(kola))])
            for z in most.zasypy:
                z.plocha = z.plocha.difference(most.podjezd).buffer(-0.4, join_style="mitre").buffer(0.4, join_style="mitre")
            most.zasypy = [z for z in most.zasypy if not z.plocha.is_empty]
    for most in mosty:
        pasy = [_po_moste(most, podle_cisla[c], mosty).intersection(most.deska.buffer(KRAJNICE + 1)).buffer(podle_cisla[c]["sirka"] / 2, cap_style="flat") for c in most.nahore if pro_auta(podle_cisla[c])]
        most.najezd = _plochy([_plochy(pasy).difference(_plochy([desky, *(m.podjezd for m in mosty)]))])


def _dlouhe_najezdy(pilot, teren, mosty, linie):
    """Nájezd na most mezi zdmi, který v terénu chybí a je delší, než kam sahá `_pridej_zasyp`: vede po silnici až tam, kde se výšky potkají."""
    desky = shapely.union_all([m.deska for m in mosty])
    for most in mosty:
        for l in (l for cislo in most.nahore for l in linie if l.get("cislo_cary") == cislo and l["geometrie"].distance(most.deska) < 1):
            if not vyhlazujeme(l):
                continue
            s, b, _ = _body_podel(l["geometrie"], 1.0)
            na = np.isfinite(vyska_mostovky(most.objekty, *b.T))
            if any(l["cislo_cary"] in m.dole for m in mosty):
                na &= np.any([np.zeros(len(s), bool)] + [(s >= od) & (s <= do) for od, do in _useky_nahore(most, l["cislo_cary"], l["geometrie"])], axis=0)
            na = np.nonzero(na)[0]
            if not len(na):
                continue
            for konec, krok in ((na[0], -1), (na[-1], 1)):
                i = np.arange(konec, konec + krok * (NAJEZD + 1), krok)
                i = i[(i >= 0) & (i < len(s))]
                if len(i) < 5 or shapely.contains_xy(desky, b[i[1:4]]).any():
                    continue
                zem, deska = _zem_v_okne(pilot, teren, b[i]), float(vyska_mostovky(most.objekty, *b[i[:1]].T)[0])
                if not zem[1:4].min() < deska - NEJVYSSI_SCHOD or any(z.plocha.distance(shapely.Point(b[i[2]])) < 0.5 for z in most.zasypy):
                    continue
                schazi = np.abs(zem - deska) <= NEJVYSSI_SCHOD + 0.08 * np.arange(len(i))      # osm procent stoupá každý nájezd
                rovno = np.abs(np.diff(zem, append=zem[-1])) < 0.12
                breh = next((j for j in range(3, len(i) - 2) if schazi[j] and rovno[j] and rovno[j + 1]), None)
                if breh is None:
                    continue
                od, do = sorted((s[i[0]], s[i[breh]]))
                plocha = substring(l["geometrie"], od, do).buffer(l["sirka"] / 2 + 1, cap_style="flat").difference(shapely.union_all([desky, *(m.podjezd for m in mosty)]))
                plocha = plocha.buffer(-0.4, join_style="mitre").buffer(0.4, join_style="mitre")
                if not plocha.is_empty:
                    vysky = np.interp(s, *zip(*sorted([(s[i[0]], deska), (s[i[breh]], zem[breh])])))
                    most.zasypy.append(Zasyp(plocha, s, vysky, tuple((b[i[0]] + b[i[breh]]) / 2), l["geometrie"]))


def _podel_osy(most, body, smery):
    """Které body cesty mají směr mostu. Křížící cesty vedou většinou pod ním."""
    s = shapely.line_locate_point(most.osa, shapely.points(body))
    osa = [shapely.get_coordinates(shapely.line_interpolate_point(most.osa, np.clip(s + d, 0, most.osa.length))) for d in (-0.5, 0.5)]
    podel = osa[1] - osa[0]
    podel /= np.maximum(np.linalg.norm(podel, axis=1, keepdims=True), 1e-9)
    return np.abs((podel * smery).sum(1)) > 0.85


def _smer(cara, konec):
    """Směr ven z čáry na jejím začátku (0) nebo konci (1)."""
    a, b = (0, min(2, cara.length)) if konec == 0 else (cara.length, max(cara.length - 2, 0))
    a, b = (shapely.get_coordinates(cara.interpolate(x))[0] for x in (a, b))
    return (a - b) / max(np.linalg.norm(a - b), 1e-9)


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
    zem, deska = _zem_v_okne(pilot, teren, b), vyska_mostovky(most.objekty, *b.T)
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
        vysky = np.where(np.isfinite(deska), deska, T.vyska_v(pilot, teren, *b.T))
        mezi = slice(min(breh, konec), max(breh, konec) + 1)
        vysky[mezi] = np.interp(s[mezi], *zip(*sorted([(s[breh], zem[breh]), (s[konec], deska[konec])])))
        most.zasypy.append(Zasyp(plocha, s, vysky, tuple((b[breh] + b[konec]) / 2)))


def zasyp_mezery(pilot, teren, mosty):
    """Doplní zem mezi břeh a mostovku. Terén tu jen zvedá, snížit ho smí jen ruční násep, který má `i_dolu`."""
    novy = teren.copy()

    def zvedni(osa, plocha, s, vysky, okraj, podjezd=None, i_dolu=False):
        r, c, e, n = _okno(pilot, plocha.buffer(okraj))
        body = shapely.points(e, n)
        w = _hladce(1 - shapely.distance(body, plocha) / okraj)
        if podjezd is not None:
            w[shapely.contains(podjezd, body)] = 0                       # silnici pod mostem násep nezasype
        cil = np.interp(shapely.line_locate_point(osa, body), s, vysky)
        if i_dolu:
            novy[r, c] += (cil - novy[r, c]) * w
        else:
            novy[r, c] = np.maximum(novy[r, c], teren[r, c] + np.maximum(cil - teren[r, c], 0) * w)

    for most in mosty:
        for z in most.zasypy:
            zvedni(most.osa if z.osa is None else z.osa, z.plocha, z.s, z.vysky, KRAJNICE, most.podjezd)
    for nasyp in pilot.nasypy:           # nájezdy mezi zdmi, které v terénu ČÚZK chybí
        x, y, vysky = np.array(nasyp["body"], float).T
        osa = shapely.LineString(np.column_stack(pilot.z_mistnich(x, y)))
        s = shapely.line_locate_point(osa, shapely.points(shapely.get_coordinates(osa)))
        zvedni(osa, _pas(osa, nasyp["vlevo"], nasyp["vpravo"]), s, vysky + pilot.vyska_pocatku_m, KROK_TERENU, i_dolu=nasyp.get("i_dolu", False))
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
        dole = shapely.contains(most.podjezd, body)
        kraj = (od_konce <= 2 * ctverec) & ~dole
        strop[(od_konce <= ctverec) & ~dole] += POD_MOSTOVKOU + NAD_HRANOU
        trci = (novy[r, c] > strop) & (novy[r, c] < strop + 1)
        meni = np.isfinite(strop) & (kraj | trci)
        novy[r[meni], c[meni]] = strop[meni]
        venku = _plochy([most.najezd, *(z.plocha for z in most.zasypy)])
        for plocha in () if venku.is_empty else shapely.get_parts(venku):      # vně mostovky zem na šířce krajnice plynule dojde k její hraně
            r, c, e, n = _okno(pilot, plocha)
            body = shapely.points(e, n)
            vne = shapely.intersects(plocha, body) & shapely.dwithin(body, most.deska, KRAJNICE)
            r, c, body = r[vne], c[vne], body[vne]
            if not len(r):
                continue
            hrana = shapely.get_coordinates(shapely.shortest_line(most.deska.buffer(-0.15), body)).reshape(-1, 2, 2)[:, 0]
            schod = vyska_mostovky(most.objekty, *hrana.T) + NAD_HRANOU - novy[r, c]
            schod = np.where(np.abs(schod) < 0.4, schod, 0)          # NaN i velké rozdíly necháme být
            novy[r, c] += schod * (1 - shapely.distance(body, most.deska) / KRAJNICE)
    return novy


def _od_soubezne(cara, body, smery):
    """Jak daleko od bodů cesty vede čára stejným směrem. Která ji jen kříží, je nekonečně daleko."""
    bod, nej = shapely.points(body), np.full(len(body), np.inf)
    for g in shapely.get_parts(cara):
        s = shapely.line_locate_point(g, bod)
        u = shapely.get_coordinates(shapely.line_interpolate_point(g, np.minimum(s + 0.5, g.length))) - shapely.get_coordinates(shapely.line_interpolate_point(g, np.maximum(s - 0.5, 0)))
        u /= np.maximum(np.linalg.norm(u, axis=1, keepdims=True), 1e-9)
        nej = np.fmin(nej, np.where(np.abs((u * smery).sum(1)) > 0.85, shapely.distance(g, bod), np.inf))
    return nej


def vyska_na_moste(mosty, body, smery, vedle=0.0, cislo=None):
    """Výška mostovky v bodech cesty, která po mostě vede. Jinde (i pod mostem) NaN.

    `cislo`: číslo cesty (nebo množina čísel), podle kterého se pozná, že vede pod mostem souběžně s ním. Bez něj rozhodne nejbližší cesta.
    `vedle`: vezme i body do téhle vzdálenosti od mostovky, s výškou nejbližšího místa na ní.
    """
    v = np.full(len(body), np.nan)
    bod, moje = shapely.points(body), cislo if isinstance(cislo, (set, frozenset)) else {cislo}
    for most in mosty:
        if not moje.isdisjoint(most.dole) and moje.isdisjoint(most.nahore):          # cesta, která vede jen pod mostem, na něm není ani kousek vedle
            continue
        blizko = shapely.dwithin(most.deska, bod, vedle)
        if not blizko.any():
            continue
        ano = _podel_osy(most, body[blizko], smery[blizko])
        if most.dole or most.nahore:
            smycka = cislo is None or not moje.isdisjoint(set(most.nahore) & set(most.dole))        # sjezd, který se otočí a podjede sám sebe, rozliší směr
            od_cest = [np.min([np.full(int(blizko.sum()), np.inf)] + [_od_soubezne(g, body[blizko], smery[blizko]) if smycka else shapely.distance(g, bod[blizko])
                                                                       for k, g in cesty.items() if cislo is None or k in moje], axis=0) for cesty in (most.nahore, most.dole)]
            if cislo is not None:
                ano |= od_cest[0] <= 5
            ano &= ~(od_cest[1] < np.minimum(od_cest[0], 6.0))
        ano = np.nonzero(blizko)[0][ano]
        if len(ano):
            na_desce = body[ano]
            if vedle:
                na_desce = shapely.get_coordinates(shapely.shortest_line(most.deska.buffer(-0.3), bod[ano])).reshape(-1, 2, 2)[:, 0]
            v[ano] = np.fmax(v[ano], vyska_mostovky(most.objekty, *na_desce.T))
    return v


# ---------------------------------------------------------------- vyhlazení vozovek

def _vedle_mostu(pilot, teren, mosty, l, b, smer):
    """Výška mostku, který je užší než silnice nad ním. Silnice, která jen vede souběžně s mostem dole vedle něj, se k němu nezvedá."""
    svoje, cizi = ([m for m in mosty if (l["cislo_cary"] in m.nahore) == ano] for ano in (True, False))
    v = vyska_na_moste(cizi, b, smer, l["sirka"] / 2, l["cislo_cary"])
    i = np.nonzero(np.isfinite(v))[0]
    if len(i):
        for beh in np.split(i, np.nonzero(np.diff(i) > 3)[0] + 1):
            kraje = [(beh[0], np.arange(max(beh[0] - DOSAH, 0), beh[0])), (beh[-1], np.arange(beh[-1] + 1, min(beh[-1] + 1 + DOSAH, len(b))))]
            zem = [np.nanmin(np.abs(z - v[k])) for k, ven in kraje if len(ven) for z in [_zem_v_okne(pilot, teren, b[ven])] if np.isfinite(z).any()]
            if not zem or max(zem) > NA_MOSTE:
                v[beh] = np.nan
    return np.fmax(v, vyska_na_moste(svoje, b, smer, l["sirka"] / 2, l["cislo_cary"]))


def _bez_hrbu(l, s, b, mereno, mosty):
    """Pod širokým mostem ČÚZK zem neviděl a dopočítal ji z náspů kolem: silnice by tam měla hrb. Vede rovně od jednoho kraje k druhému."""
    kusy = [m.dole[l["cislo_cary"]] for m in mosty if l["cislo_cary"] in m.dole]
    pod = np.zeros(len(s), bool)
    if not kusy:
        return mereno, pod
    i = np.nonzero(shapely.dwithin(shapely.union_all(kusy), shapely.points(b), 0.6))[0]
    novy = mereno.copy()
    for beh in np.split(i, np.nonzero(np.diff(i) > 12)[0] + 1) if len(i) else ():
        od, do = beh[0], beh[-1]
        while od > 0 and beh[0] - od < DOSAH and mereno[od] > mereno[od - 1] + 0.05:
            od -= 1
        while do < len(s) - 1 and do - beh[-1] < DOSAH and mereno[do] > mereno[do + 1] + 0.05:
            do += 1
        kraje = [k for k in (od, do) if 0 < k < len(s) - 1]
        if not kraje and mereno[[od, do]].max() < mereno[od:do + 1].min() + KRAJ_HRBU:      # ulice začíná a končí přesně pod kraji mostu, kde už je země správně
            kraje = [od, do]
        if kraje and (mereno[od:do + 1] - (rovne := np.interp(s[od:do + 1], s[kraje], mereno[kraje]))).max() > HRB:
            novy[od:do + 1], pod[od:do + 1] = rovne, True
    return novy, pod


def _omez_sklon(z, s, zac, pevne, spoje, v_krizovatce, nejvyssi_sklon, vedle):
    """Kde by ulice stoupala víc než NEJVETSI_SKLON, rozloží stoupání do větší délky. Jinde nechá výšky přesně, jak jsou.

    `v_krizovatce`: [(začátek, konec, sklon)] úseků, které leží v křižovatce, a nejvyšší sklon v nich. Ta je skoro rovná, stoupat se smí až za ní.
    `vedle`: (body, body, rozdíl) ulic, které se u společné křižovatky teprve rozcházejí, a kolik nejvýš se smí jejich výšky lišit.
    """
    a = np.setdiff1d(np.arange(len(z) - 1), np.array(zac[1:-1], int) - 1)
    mez = nejvyssi_sklon.copy()
    for od, do, nejvyssi in v_krizovatce:
        mez[od:do] = np.minimum(mez[od:do], nejvyssi)
    vi, vj, vn = vedle
    kolik = np.maximum(np.bincount(vi, minlength=len(z)) + np.bincount(vj, minlength=len(z)), 1)
    nejvic, pohyb = mez[a] * (s[a + 1] - s[a]), np.where(pevne, 0.0, 1.0)
    for _ in range(4000):
        horsi = 0.0
        for sudy in (0, 1):
            e = a[a % 2 == sudy]
            rozdil = z[e + 1] - z[e]
            pres = rozdil - np.clip(rozdil, -nejvic[a % 2 == sudy], nejvic[a % 2 == sudy])
            v = pohyb[e] + pohyb[e + 1]
            pres = np.where(v > 0, pres / np.maximum(v, 1), 0)
            horsi = max(horsi, np.abs(pres).max(initial=0))
            z[e] += pres * pohyb[e]
            z[e + 1] -= pres * pohyb[e + 1]
        if len(vi):
            rozdil = z[vj] - z[vi]
            pres = rozdil - np.clip(rozdil, -vn, vn)
            v = pohyb[vi] + pohyb[vj]
            pres = np.where(v > 0, pres / np.maximum(v, 1), 0)
            horsi = max(horsi, np.abs(pres).max())
            z += np.bincount(vi, pres * pohyb[vi], len(z)) / kolik - np.bincount(vj, pres * pohyb[vj], len(z)) / kolik
        if horsi < 1e-3:
            break
        for i, j in spoje:
            v = pohyb[i] + pohyb[j]
            if v and abs(z[i] - z[j]) > 0.02:
                r = (z[j] - z[i]) / v
                z[i] += r * pohyb[i]
                z[j] -= r * pohyb[j]
    return z


def _sousedni_ulice(cary, zac, patri, body, spoje):
    """Dvojice bodů dvou ulic, které vycházejí z jedné křižovatky a vedou ještě těsně vedle sebe: (body, body, kolik se smí lišit výška)."""
    vi, vj, vn = [], [], []
    for konec, j in spoje:
        k, m = patri[konec], patri[j]
        if not (cary[k]["auta"] and cary[m]["auta"]):
            continue
        a, c = np.arange(max(zac[k], konec - U_KRIZOVATKY), min(zac[k + 1], konec + U_KRIZOVATKY + 1)), np.arange(max(zac[m], j - U_KRIZOVATKY), min(zac[m + 1], j + U_KRIZOVATKY + 1))
        dal = np.linalg.norm(body[a][:, None] - body[c][None], axis=2)
        nej = dal.argmin(1)
        dal = dal[np.arange(len(a)), nej]
        ano = (dal > 1.2) & (dal < VEDLE_SEBE)
        vi.append(a[ano])
        vj.append(c[nej[ano]])
        vn.append(dal[ano] * SKLON_NAPRIC)
    return tuple(np.concatenate(x).astype(t) if x else np.empty(0, t) for x, t in ((vi, int), (vj, int), (vn, float)))


def _profily(pilot, teren, linie, mosty):
    """Výšky os všech jízdních cest najednou, aby na sebe v křižovatkách navazovaly."""
    cary = []
    for l in linie:
        if not vyhlazujeme(l):
            continue
        s, b, smer = _body_podel(l["geometrie"], 1.0)
        kolmo, pul = np.column_stack([-smer[:, 1], smer[:, 0]]), l["sirka"] / 2
        most = vyska_na_moste(mosty, b, smer, cislo=l["cislo_cary"])
        # Silnice bývá širší než mostek pod ní. Kus vedle něj by se propadl k podchodu, patří do výšky mostovky.
        pevne = np.where(np.isfinite(most), most, _vedle_mostu(pilot, teren, mosty, l, b, smer) if pro_auta(l) else np.nan)
        kroky = np.arange(1, int(pul) + 1)
        vlevo, vpravo = (np.array([T.vyska_v(pilot, teren, *(b + kolmo * q * z).T) for q in kroky]) for z in (1, -1))
        sklon = np.median((vlevo - vpravo) / (2 * kroky[:, None]), axis=0)
        sklon = np.where(np.isfinite(pevne), 0, np.clip(sklon, -0.06, 0.06))
        sklon = gaussian_filter1d(sklon, 8, mode="nearest")
        zem, hrb = T.vyska_v(pilot, teren, *b.T), np.zeros(len(s), bool)
        if pro_auta(l):
            zem, hrb = _bez_hrbu(l, s, b, zem, mosty)
            hrb &= ~np.isfinite(most)
        cary.append(dict(cara=l["geometrie"], cislo=l["cislo_cary"], pul=pul, auta=pro_auta(l), s=s, body=b, smer=smer, sklon=np.where(hrb, 0, sklon), hrb=hrb, na_moste=np.isfinite(most),
                         pevne=np.isfinite(pevne), mereno=np.where(np.isfinite(pevne), pevne, zem)))
    # Slepý konec: žádná jiná silnice tam nenavazuje, zem se proto srovná ještě o krok sítě dál, aby kola nesjela ze srázu.
    auta = [c for c in cary if c["auta"]]
    strom = shapely.STRtree([c["cara"] for c in auta])
    for c in cary:
        c["slepa"] = [c["auta"] and len(strom.query(shapely.Point(c["body"][k]), predicate="dwithin", distance=1.0)) < 2 for k in (0, -1)]
    zac = np.cumsum([0] + [len(c["s"]) for c in cary])
    mereno, body = np.concatenate([c["mereno"] for c in cary]), np.concatenate([c["body"] for c in cary])
    patri = np.repeat(np.arange(len(cary)), np.diff(zac))
    vaha = np.where(np.concatenate([c["pevne"] for c in cary]), 1e4, 1.0)

    vaha[np.concatenate([c["hrb"] for c in cary]) & (vaha == 1.0)] = 0.05

    krizeni, spoje, radky, tuhost = {}, [], [], (VLNA / (2 * np.pi)) ** 4        # při této tuhosti se vlna délky VLNA zmenší na polovinu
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
                spoje.append((konec, j))
                m = patri[j]
                if j in (zac[m], zac[m + 1] - 1) and k < m:      # dvě cesty jdou za sebou: hladce i přes spoj
                    dal = j + 1 if j == zac[m] else j - 1
                    u, v = body[konec] - body[vedle], body[dal] - body[j]
                    if u @ v > 0.85 * np.linalg.norm(u) * np.linalg.norm(v):
                        radky.append(([vedle, konec, j, dal], [1, -1, -1, 1], tuhost))
                u, v = body[konec] - body[vedle], body[min(j + 1, zac[m + 1] - 1)] - body[max(j - 1, zac[m])]
                if cary[k]["auta"] and cary[m]["auta"] and abs(u @ v) < 0.7 * np.linalg.norm(u) * np.linalg.norm(v):
                    krizeni[konec, k] = max(krizeni.get((konec, k), 0), cary[m]["pul"])
    r = np.concatenate([np.full(len(x[0]), i) for i, x in enumerate(radky)])
    A = sparse.csr_matrix((np.concatenate([np.array(x[1], float) * np.sqrt(x[2]) for x in radky]),
                           (r, np.concatenate([x[0] for x in radky]))), shape=(len(radky), len(mereno)))
    z = spsolve((A.T @ A + sparse.diags(vaha)).tocsc(), vaha * mereno)
    pevne = np.concatenate([c["pevne"] | (not c["auta"]) for c in cary])
    v_krizovatce = []
    for (konec, k), pul in krizeni.items():                          # kde prudká ulice ústí do jiné, leží na jejím kraji ještě ve výšce té druhé
        a, b = zac[k], zac[k + 1]
        n = int(np.ceil(pul + KRAJNICE / 2)) + 1
        prudka = b - a > 2 * n + 4 and abs(z[konec + n + 6 if konec == a else konec - n - 6] - z[konec]) > PRUDKA * (n + 6) or b - a <= 2 * n + 4 and abs(z[b - 1] - z[a]) > PRUDKA * (b - a)
        n = min(n, (b - a) // 4)
        od, do = (a, a + n) if konec == a else (b - 1 - n, b - 1)
        # Kde je zem v křižovatce rovná sama, nesmí ji prudký kus ulice za ní natáhnout do svahu.
        v_krizovatce.append((od, do, SKLON_KRIZOVATKY if prudka else np.clip(np.abs(np.diff(z[od:do + 1])), SKLON_KRIZOVATKY, NEJVETSI_SKLON)))
    # V zatáčce a kde se mění příčný sklon, stoupá vnitřní stopa kol víc než osa.
    nejvyssi = []
    for c in cary:
        i = np.arange(len(c["s"]))
        a, b = np.maximum(i - 2, 0), np.minimum(i + 2, len(i) - 1)
        zaobleni = np.linalg.norm(c["smer"][b] - c["smer"][a], axis=1) / np.maximum(c["s"][b] - c["s"][a], 1e-6)
        nejvyssi.append(NEJVETSI_SKLON * np.clip(1 - 1.5 * zaobleni, 0.6, 1) - np.clip(1.5 * np.abs(c["sklon"][b] - c["sklon"][a]) / np.maximum(c["s"][b] - c["s"][a], 1e-6), 0, 0.03))
    z = _omez_sklon(z, np.concatenate([c["s"] for c in cary]), zac, pevne, spoje, v_krizovatce, np.concatenate(nejvyssi), _sousedni_ulice(cary, zac, patri, body, spoje))
    for c, a, b in zip(cary, zac[:-1], zac[1:]):
        c["vyska"] = z[a:b]
    return cary


def _od_konce_mostu(c, desky):
    """Jak daleko je po ose od každého jejího bodu na mostě k místu, kde most končí. Mimo most nula."""
    if not c["na_moste"].any():
        return np.zeros(len(c["s"]))
    mimo = list(c["s"][~c["na_moste"]])
    for k, z in ((0, -1), (-1, 1)):
        if c["na_moste"][k] and not shapely.contains_xy(desky, *(c["body"][k] + z * c["smer"][k] * 1.5)):
            mimo.append(c["s"][k])
    return np.where(c["na_moste"], np.abs(c["s"][:, None] - np.array(mimo)[None]).min(1) if mimo else np.inf, 0)


def _podle_oblouku(c, body, s):
    """Místo na ose, podle kterého bod dostane výšku. Osa je lomená a na vnitřní straně lomu by výška poskočila, zatáčka je ale ve skutečnosti oblouk."""
    if len(c["s"]) < 12:
        return s
    pevne = np.abs(np.arange(len(c["s"])) - np.array([[0], [len(c["s"]) - 1]])).min(0) / 6
    w = np.clip(np.minimum(pevne, 1 - gaussian_filter1d(c["na_moste"].astype(float), 4)), 0, 1)[:, None]
    oblouk = c["body"] + w * (gaussian_filter1d(c["body"], OBLOUK, axis=0, mode="nearest") - c["body"])
    dal = np.concatenate([[0], np.cumsum(np.maximum(np.hypot(*np.diff(oblouk, axis=0).T), 1e-6))])
    podle = np.interp(shapely.line_locate_point(shapely.LineString(oblouk), body), dal, c["s"])
    return np.where((s <= 0) | (s >= c["cara"].length), s, podle)


def _rozpul_smycku(c):
    """Sjezd, který podjíždí sám sebe, rozdělí v půlce smyčky: bod pod mostem by jinak mohl dostat výšku silnice nad ním."""
    if c["cara"].is_simple:
        return [c]
    konce = shapely.points([c["cara"].coords[0], c["cara"].coords[-1]])
    for g in shapely.get_parts(shapely.node(c["cara"])):
        p = shapely.Point(g.coords[-1])
        u = np.nonzero(np.hypot(*(c["body"] - np.array(p.coords[0])).T) < 1.5)[0]
        if shapely.distance(p, konce).min() > 1.0 and len(u) and u[-1] - u[0] > 20:
            k, kusy = (u[0] + u[-1]) // 2, []
            for ano, slepa in ((slice(0, k + 1), [c["slepa"][0], False]), (slice(k, None), [False, c["slepa"][1]])):
                q = {j: v[ano] if isinstance(v, np.ndarray) and len(v) == len(c["s"]) else v for j, v in c.items()}
                kusy += _rozpul_smycku(q | dict(cara=substring(c["cara"], q["s"][0], q["s"][-1]), s=q["s"] - q["s"][0], slepa=slepa))
            return kusy
    return [c]


def vyhlad(pilot, teren, linie, mosty):
    """Pod vozovkou nahradí terén hladkou plochou s mírným příčným sklonem, kraje plynule napojí."""
    citatel, jmenovatel, nejvic = (np.zeros_like(teren) for _ in range(3))
    desky = shapely.union_all([m.deska for m in mosty])
    shapely.prepare(desky)
    for c in (q for c in _profily(pilot, teren, linie, mosty) for q in _rozpul_smycku(c)):
        r, sl, e, n = _okno(pilot, c["cara"].buffer(c["pul"] + KRAJNICE))
        body = shapely.points(e, n)
        d = shapely.distance(body, c["cara"])
        blizko = d < c["pul"] + KRAJNICE
        r, sl, e, n, body, d = (x[blizko] for x in (r, sl, e, n, body, d))
        s = _podle_oblouku(c, body, shapely.line_locate_point(c["cara"], body))
        i = np.abs(s[:, None] - c["s"][None]).argmin(1) if len(c["s"]) < 3 else np.clip(
            np.rint(s / c["s"][1]).astype(int), 0, len(c["s"]) - 1)
        # Za koncem slepé ulice už vozovka není, tam ji jen napojíme na okolí.
        za = np.where(s <= 0, -1, np.where(s >= c["cara"].length, 1, 0))
        presah = za * ((e - c["body"][i, 0]) * c["smer"][i, 0] + (n - c["body"][i, 1]) * c["smer"][i, 1])
        d = np.where(presah > np.where(za < 0, *(np.where(k, KROK_TERENU, 0.1) for k in c["slepa"])), d + c["pul"], d)
        stranou = c["smer"][i, 0] * (n - c["body"][i, 1]) - c["smer"][i, 1] * (e - c["body"][i, 0])
        z = np.interp(s, c["s"], c["vyska"]) + np.interp(s, c["s"], c["sklon"]) * stranou
        # Konec mostovky bývá šikmý: vedle ní je silnice ještě na zemi, i když její osa už vede po mostě.
        u_konce = _od_konce_mostu(c, desky)[i] <= c["pul"] * 1.3 + 1
        na_moste = c["na_moste"][i] & ~(u_konce & ~shapely.contains_xy(desky, e, n))
        w = _hladce(1 - (d - (max(c["pul"], NEJMENE) if c["auta"] else c["pul"])) / KRAJNICE) * ~na_moste
        for most in mosty:
            if c["cislo"] in most.nahore and not most.podjezd.is_empty:
                pod = shapely.contains_xy(most.podjezd, e, n)
                if any(c["cislo"] in m.dole for m in mosty):
                    pod &= np.any([np.zeros(len(s), bool)] + [(s > od - DOSAH) & (s < do + DOSAH) for od, do in _useky_nahore(most, c["cislo"], c["cara"])], axis=0)
                w[pod] = 0
        # Šířka je jen odhad: kde kraj vozovky vychází na zeď nebo sráz, necháme terén být. Střed silnic a ulic
        # srovnáme vždy, polní a parkové cesty jen tam, kde to nevyžaduje velký zásah do svahu.
        setrit = _hladce(d - STOPA) if c["auta"] else 1
        if c["hrb"].any():
            setrit = np.where(c["hrb"][i] & (d < c["pul"] + VOLNO), 0, setrit)
        w *= 1 - _hladce((np.abs(z - teren[r, sl]) - 0.5) / 0.5) * setrit
        citatel[r, sl] += w * w * z
        jmenovatel[r, sl] += w * w
        nejvic[r, sl] = np.maximum(nejvic[r, sl], w)
    ano = jmenovatel > 1e-6
    novy = teren.copy()
    novy[ano] += nejvic[ano] * (citatel[ano] / jmenovatel[ano] - teren[ano])
    return novy


def dorovnej(pilot, teren, vozovka, osy, mosty, nejvic=0.5, vedle=0.0):
    """Vyrovná terén pod těmi kusy vozovky, které jsou dál od osy a `vyhlad` na ně nedosáhl: každý bod leží v rovině okolní vozovky.

    `vozovka` a `osy` jsou v místních souřadnicích. Kolem osy se výšky nemění, u mostů taky ne. Kde by se terén měl pohnout o víc než `nejvic`,
    je v odhadnuté vozovce nejspíš zeď nebo sráz. Skutečné kraje z technické mapy zeď nepřekročí, tam to jen výškopis u zdi nestihl klesnout.
    Srovná se s nimi i pruh `vedle` metrů za krajem: síť země má body po metru a u zdi by se jinak zvedala už ve vozovce.
    """
    m = np.arange(pilot.velikost_m + 1) - pilot.velikost_m / 2
    x, y = np.meshgrid(m, m)
    shapely.prepare(vozovka)
    na_ni = shapely.contains_xy(vozovka, x, y)
    r, s = np.nonzero(shapely.contains_xy(vozovka.buffer(vedle), x, y) if vedle else na_ni)
    body = shapely.points(x[r, s], y[r, s])
    u_osy = np.zeros(len(r), bool)
    u_osy[shapely.STRtree(body).query(osy, predicate="dwithin", distance=U_OSY)[1]] = True
    e, n = pilot.z_mistnich(x[r, s], y[r, s])
    u_mostu = np.zeros(len(r), bool)
    for most in mosty:
        u_mostu |= shapely.dwithin(shapely.points(e, n), shapely.union_all([most.deska, *(z.plocha for z in most.zasypy)]), U_MOSTU)
    vaha = np.zeros(teren.shape)
    vaha[r, s] = np.where(u_osy, 1.0, 0.25) * na_ni[r, s]
    hladke = lambda a: gaussian_filter(a, DOROVNANI, truncate=2.5)
    zaklad, puvodni = float(teren[r, s].mean()), vaha.copy()
    i = tuple(k[~u_osy & ~u_mostu] for k in (r, s))
    jina = _jina_uroven(teren, r, s, body, osy, x, i) if vedle else None
    for _ in range(4 if vedle else 1):                                     # výškopis u zdi stoupá už ve vozovce: co z roviny vyčnívá, má na ni příště menší vliv
        z = np.where(vaha > 0, teren - zaklad, 0)
        rovina = _roviny(hladke, vaha, x, y, z, i) + zaklad
        if vedle and len(jina[0]):
            rovina[jina[0]] = _roviny_jedne_urovne(vaha, z, i, *jina) + zaklad
        vaha[i] = puvodni[i] / (1 + ((rovina - teren[i]) / 0.15) ** 2)
    zmena = rovina - teren[i]
    novy = teren.copy()
    novy[i] += zmena * (1 - _hladce((np.abs(zmena) - nejvic) / 0.5))              # zeď nebo sráz necháme být
    return novy


def drz_stopu(pilot, teren, linie, mosty, i_pod_mosty=True):
    """Svah nebo zeď těsně u úzké silnice nesmí sahat pod kola: síť země má body po dvou metrech a jediný bod ve svahu by zvedl i kus vozovky.

    Každý bod blízko osy se proto smí lišit od roviny vozovky jen o tolik, aby to ve stopě kol dělalo nejvýš HRBOL.
    `i_pod_mosty`: platí to i pro cestu, která vede jen pod mostem. Centrum má podjezdy vyzkoušené a zůstává, jak je.
    """
    dosah = KROK_TERENU * 2 ** 0.5                                        # nejdelší hrana v síti: dál od kol už bod na stopu nesahá
    cary = [l["geometrie"] for l in linie if pro_auta(l) and vyhlazujeme(l)]
    if not cary:
        return teren
    cisla, cary = np.array([l["cislo_cary"] for l in linie if pro_auta(l) and vyhlazujeme(l)]), np.array(cary, object)
    r, s, e, n = _okno(pilot, shapely.box(*shapely.total_bounds(cary)).buffer(KOLA + dosah))
    body = shapely.points(e, n)
    strom, nejblizsi = shapely.STRtree(cary), np.full(len(body), -1)
    i, j = strom.query_nearest(body, max_distance=KOLA + dosah - 0.05, all_matches=False)
    nejblizsi[i] = j
    i, j = strom.query(body, predicate="dwithin", distance=KOLA + dosah - 0.05)
    kde = shapely.line_locate_point(cary[j], body[i])
    u_desky = np.zeros(len(i), bool)
    for most in mosty:                                                    # výšku u mostovky určuje most, ale ne cestě, která vede jen pod ním
        jina = ~np.isin(cisla[j], [c for c in most.dole if i_pod_mosty and c not in most.nahore])
        u_desky[jina] |= shapely.dwithin(body[i[jina]], most.deska, 2.0)
    volne = ~u_desky & ((nejblizsi[i] == j) | (kde > 0) & (kde < shapely.length(cary[j])))      # za koncem ulice rozhoduje jen ta nejbližší
    i, j, kde = i[volne], j[volne], kde[volne]
    na_ose = lambda d: shapely.get_coordinates(shapely.line_interpolate_point(cary[j], np.clip(kde + d, 0, shapely.length(cary[j]))))      # noqa: E731
    pata, dal, zpet = na_ose(0), na_ose(0.5), na_ose(-0.5)
    smer = (dal - zpet) / np.maximum(np.linalg.norm(dal - zpet, axis=1, keepdims=True), 1e-9)
    kolmo = np.column_stack([-smer[:, 1], smer[:, 0]])
    od_osy = np.column_stack([e[i], n[i]]) - pata
    stranou, daleko = (od_osy * kolmo).sum(1), np.linalg.norm(od_osy, axis=1)
    vlevo, stred, vpravo = (T.vyska_v(pilot, teren, *(pata + kolmo * q).T) for q in (1.0, 0, -1.0))
    rovina = stred + np.clip((vlevo - vpravo) / 2, -0.08, 0.08) * stranou
    # V prudké ulici by stejný hrbol u kol udělal stoupání ještě o pár procent větší, proto smí být menší.
    sklon = np.abs(np.subtract(*(T.vyska_v(pilot, teren, *na_ose(d).T) for d in (2.5, -2.5)))) / 5
    smi = np.clip((HRBOLU_DO - sklon) * 2.5, 0.01, HRBOL) / np.clip(1 - (daleko - KOLA) / dosah, 1e-3, 1)
    dole, nahore, blizko = np.full(len(body), -np.inf), np.full(len(body), np.inf), np.full(len(body), np.inf)
    np.maximum.at(dole, i, rovina - smi)
    np.minimum.at(nahore, i, rovina + smi)
    np.minimum.at(blizko, i, daleko)
    k = np.nonzero((blizko > U_OSY) & np.isfinite(dole) & np.isfinite(nahore))[0]
    puvodni, stred = teren[r[k], s[k]], (dole[k] + nahore[k]) / 2              # dvě ulice těsně vedle sebe chtějí každá něco jiného: rozdíl se rozdělí napůl
    novy = teren.copy()
    novy[r[k], s[k]] = np.where(dole[k] <= nahore[k], np.clip(puvodni, dole[k], np.maximum(nahore[k], dole[k])), stred)
    return novy


def rozloz_stoupani(pilot, teren, vozovka, jinde, mosty):
    """Kde vozovka na kousku vyšla prudší, než jaká ve městě je, rozloží stoupání do větší délky. Jen kolem míst z ručních oprav (`srovnat`).

    Prudký kousek vznikne tam, kde se míchá výška dvou ulic, které se rozcházejí, nebo v zatáčce na svahu. Sousední body ve vozovce se
    k sobě posouvají, dokud se žádné dva neliší o víc, než dovoluje sklon. Okraj okruhu a mostovky se nehýbou, chodníky vedle se svezou s vozovkou.
    `jinde`: kudy se ještě jezdí (dvory, parkoviště). Srovnají se, jen když místo leží na nich, a ne na vozovce.
    """
    pul, novy = pilot.velikost_m / 2, teren.copy()
    for x0, y0, okruh in (b for o in pilot.srovnat for b in o["body"]):
        r0, s0, dal = int(round(y0 + pul)), int(round(x0 + pul)), int(okruh) + 5
        r1, s1 = max(r0 - dal, 0), max(s0 - dal, 0)
        kus = novy[r1:r0 + dal + 1, s1:s0 + dal + 1]
        if min(kus.shape) < dal:
            continue
        s, r = np.meshgrid(np.arange(kus.shape[1]) + s1 - pul, np.arange(kus.shape[0]) + r1 - pul)
        silnice = shapely.contains_xy((vozovka if vozovka.distance(shapely.Point(x0, y0)) < 2 else jinde).buffer(1.0), s, r)
        hybe_se = silnice & (np.hypot(s - x0, r - y0) < okruh)
        e, n = pilot.z_mistnich(s, r)
        body = shapely.points(e, n)
        for most in mosty:
            na_desce = shapely.contains(most.deska, body)
            if na_desce.any():                                                         # kde se po mostě jezdí, musí zem u jeho konce zůstat, pod vysokým mostem se hýbat smí
                vys = np.full(kus.shape, np.nan)
                vys[na_desce] = vyska_mostovky(most.objekty, e[na_desce], n[na_desce])
                hybe_se &= ~binary_dilation(np.abs(vys - kus) < 1.0, np.ones((5, 5), bool))
        z, p = kus.copy(), hybe_se.astype(float)
        for _ in range(3000):
            horsi = 0.0
            for dr, ds in ((0, 1), (1, 0), (1, 1), (1, -1)):
                mez = SROVNANY_SKLON * math.hypot(dr, ds)
                for sudy in (0, 1):
                    a = np.s_[:z.shape[0] - dr, max(-ds, 0):z.shape[1] - max(ds, 0)]
                    b = np.s_[dr:, max(ds, 0):z.shape[1] - max(-ds, 0)]
                    ktere = (np.indices(z[a].shape)[0 if dr else 1] % 2 == sudy) & silnice[a] & silnice[b]
                    rozdil, v = z[b] - z[a], p[a] + p[b]
                    pres = np.where(ktere & (v > 0), (rozdil - np.clip(rozdil, -mez, mez)) / np.maximum(v, 1), 0)
                    horsi = max(horsi, float(np.abs(pres).max()))
                    z[a] += pres * p[a]
                    z[b] -= pres * p[b]
            if horsi < 1e-3:
                break
        vedle, (i, j) = distance_transform_edt(~silnice, return_indices=True)
        zmena = (z - kus)[i, j] * np.clip(1 - vedle / KRAJNICE, 0, 1)
        novy[r1:r0 + dal + 1, s1:s0 + dal + 1] = kus + zmena
    return novy


def _jina_uroven(teren, r, s, body, osy, x, i):
    """Body, v jejichž okolí vede i jinak vysoká silnice, třeba nad opěrnou zdí. Vrátí jejich pořadí v `i` a pro každý, kteří sousedé jsou ve stejné úrovni."""
    b, nej = shapely.STRtree(osy).query_nearest(body, all_matches=False)
    osy = np.array(osy)
    paty = shapely.get_coordinates(shapely.line_interpolate_point(osy[nej], shapely.line_locate_point(osy[nej], body[b]))) - x[0, 0]
    vyska = np.full(teren.shape, np.nan)                                            # výška nejbližší osy
    vyska[r[b], s[b]] = map_coordinates(teren, np.clip(paty[:, ::-1].T, 0, len(teren) - 1), order=1)
    dr, ds = _okoli()
    hotove = [(np.zeros(0, int), np.zeros((0, len(dr)), bool))]
    for od in range(0, len(i[0]), 50000):                                           # po částech kvůli paměti
        a, c = (k[od:od + 50000, None] for k in i)
        rozdil = np.abs(vyska[np.clip(a + dr, 0, len(teren) - 1), np.clip(c + ds, 0, len(teren) - 1)] - vyska[a, c])
        jinde = rozdil > DVE_UROVNE + 1.3 * NEJVETSI_SKLON * np.hypot(dr, ds)
        n = np.nonzero(jinde.any(1))[0]
        hotove.append((n + od, ~jinde[n]))
    return tuple(np.concatenate(k) for k in zip(*hotove))


def _okoli():
    """Posuny sousedních bodů, ze kterých se počítá rovina vozovky."""
    dosah = int(2.5 * DOROVNANI + 0.5)
    return (k.ravel() for k in np.mgrid[-dosah:dosah + 1, -dosah:dosah + 1])


def _roviny_jedne_urovne(vaha, z, i, ktere, stejna):
    """Totéž co `_roviny`, jen sousedi z jiné úrovně nemají žádný vliv."""
    dr, ds = _okoli()
    a, c = (k[ktere, None] for k in i)
    a, c = np.clip(a + dr, 0, len(vaha) - 1), np.clip(c + ds, 0, len(vaha) - 1)
    w = vaha[a, c] * stejna * np.exp(-(dr ** 2 + ds ** 2) / (2 * DOROVNANI ** 2))
    w /= np.maximum(w.sum(1, keepdims=True), 1e-12)
    prumer = lambda q: (w * q).sum(1)                                                                                   # noqa: E731
    z = z[a, c]
    sx, sy, sz = prumer(ds), prumer(dr), prumer(z)
    xx, yy, xy = prumer(ds * ds) - sx ** 2 + 0.05, prumer(dr * dr) - sy ** 2 + 0.05, prumer(ds * dr) - sx * sy
    xz, yz = prumer(ds * z) - sx * sz, prumer(dr * z) - sy * sz
    return sz - ((xz * yy - yz * xy) * sx + (yz * xx - xz * xy) * sy) / (xx * yy - xy ** 2)


def _roviny(hladke, vaha, x, y, z, i):
    """Výška vážené roviny proložené okolím každého z bodů `i`."""
    # Vážená rovina kolem každého bodu: součty vah, souřadnic a výšek v okně, posunuté na jeho střed.
    v, vx, vy = hladke(vaha), hladke(vaha * x), hladke(vaha * y)
    vxx, vyy, vxy = hladke(vaha * x * x), hladke(vaha * y * y), hladke(vaha * x * y)
    vz, vxz, vyz = hladke(vaha * z), hladke(vaha * x * z), hladke(vaha * y * z)
    w = np.where(v[i] > 1e-12, v[i], np.nan)                     # kde okolí nemá žádnou jistou výšku, zůstane ta dosavadní
    sx, sy, sz = vx[i] / w, vy[i] / w, vz[i] / w
    xx, yy, xy = vxx[i] / w - sx ** 2 + 0.05, vyy[i] / w - sy ** 2 + 0.05, vxy[i] / w - sx * sy
    xz, yz = vxz[i] / w - sx * sz, vyz[i] / w - sy * sz
    d = xx * yy - xy ** 2
    vyska = sz + (xz * yy - yz * xy) / d * (x[i] - sx) + (yz * xx - xz * xy) / d * (y[i] - sy)
    return np.where(np.isfinite(vyska), vyska, z[i])


def dorovnej_u_mostu(pilot, teren, vozovka, osy, mosty, koleje=()):
    """Totéž co `dorovnej` pod mosty a těsně kolem nich, kde výškopis vede přes náspy a opěry.

    Vozovka tam od osy ke krajům pokračuje ve stejné výšce a na konci mostu dojde až k mostovce. Výšky se mezi místa, kde jsou jisté
    (kolem osy, dál od mostu a na mostovce), rozloží jako napnutá blána. `osy`: [(číslo cesty, čára)] v místních souřadnicích.
    `koleje`: tramvajové tratě [(číslo cesty, čára)] v souřadnicích mapy. Kde nevedou ulicí, ale vedle ní, mají vlastní výšku a rovnáním
    podle silnice by v nich vznikl schod.
    """
    m = np.arange(pilot.velikost_m + 1) - pilot.velikost_m / 2
    x, y = np.meshgrid(m, m)
    cary = [g for _, g in osy]
    if not mosty or not cary:
        return teren
    okoli = vozovka.buffer(VEDLE_VOZOVKY)
    shapely.prepare(okoli)
    shapely.prepare(vozovka)
    r, s = np.nonzero(shapely.contains_xy(okoli, x, y))
    e, n = pilot.z_mistnich(x[r, s], y[r, s])
    bod_utm = shapely.points(e, n)
    if len(koleje):
        volne = shapely.contains_xy(vozovka, x[r, s], y[r, s]) | ~shapely.dwithin(bod_utm, shapely.union_all([g for _, g in koleje]), U_KOLEJE)
        r, s, e, n, bod_utm = (k[volne] for k in (r, s, e, n, bod_utm))
    blizko = np.zeros(len(r), bool)
    for most in mosty:
        blizko |= shapely.dwithin(bod_utm, shapely.union_all([most.deska, *(z.plocha for z in most.zasypy)]), U_MOSTU)
    kraj = np.zeros(teren.shape, bool)
    kraj[r[blizko], s[blizko]] = True
    kraj = binary_dilation(kraj, np.ones((3, 3), bool))
    vyber = kraj[r, s]
    r, s, e, n, bod_utm, blizko = (k[vyber] for k in (r, s, e, n, bod_utm, blizko))
    if not len(r):
        return teren
    body = shapely.points(x[r, s], y[r, s])
    i, j = shapely.STRtree(cary).query_nearest(body, all_matches=False)
    patri, dal = np.zeros(len(r), int), np.full(len(r), np.inf)
    patri[i], dal[i] = j, shapely.distance(body[i], np.array(cary)[j])
    pata = np.array([cary[k].interpolate(cary[k].project(b)).coords[0] for k, b in zip(patri, body)])
    pata_utm = np.column_stack(pilot.z_mistnich(*pata.T))
    vyska_osy = T.vyska_v(pilot, teren, *pata_utm.T)
    jiste, hodnota, vynechat = dal <= U_OSY, teren[r, s].astype(float), dal > 16
    jiste |= ~blizko & shapely.contains_xy(vozovka, x[r, s], y[r, s])
    k_trati = np.array([shapely.distance(bod_utm, g) for _, g in koleje]).reshape(len(koleje), len(r))
    k_trati[:, dal < k_trati.min(0, initial=np.inf) + MIMO_TRAT] = np.inf
    jiste |= k_trati.min(0, initial=np.inf) <= U_KOLEJE
    for most in mosty:
        nahore = np.isin(patri, [k for k, (cislo, _) in enumerate(osy) if cislo in most.nahore])
        na_desce = shapely.intersects(most.deska, shapely.points(pata_utm)) & nahore
        vyska_osy[na_desce] = np.fmax(vyska_osy[na_desce], vyska_mostovky(most.objekty, *pata_utm[na_desce].T))
        # Vedle mostu, dál od jeho konce, už vozovka patří jiné silnici dole pod ním. U šikmého konce sahá o šířku silnice dál.
        na_zemi = shapely.union_all([vozovka_utm(pilot, g) for cislo, g in osy if cislo in most.nahore] or [shapely.Point()]).difference(most.deska)
        vynechat |= na_desce & ~(shapely.distance(shapely.points(pata_utm), na_zemi) < 1.2 * dal + 2)
        pod = shapely.contains(most.deska, bod_utm)
        strop = np.full(len(r), np.nan)
        strop[pod] = vyska_mostovky(most.objekty, e[pod], n[pod])
        u_konce = pod & nahore & (shapely.distance(most.deska.boundary, bod_utm) <= 2 * KROK_TERENU * 2 ** 0.5) & shapely.dwithin(vozovka_utm(pilot, vozovka), bod_utm, 2 * KROK_TERENU * 2 ** 0.5)
        u_konce &= np.isfinite(strop) & (np.abs(strop - vyska_osy) < NEJVYSSI_SCHOD) & ~shapely.contains(most.podjezd, bod_utm)
        for cislo_trati, k in zip((q for q, _ in koleje), k_trati):
            u_konce &= (cislo_trati in most.nahore) | (k > U_KOLEJE)         # trať, která jde jen kolem rohu mostu, se k němu nesnižuje
        vynechat |= pod & nahore & ~u_konce | shapely.contains(most.podjezd, bod_utm) & nahore
        nize = np.abs(hodnota - strop) > 2 * POD_MOSTOVKOU                   # co už k mostovce sahá, zůstane
        hodnota[u_konce & nize], jiste[u_konce] = strop[u_konce & nize] - POD_MOSTOVKOU, True
    jiste &= ~vynechat
    cislo = np.full(teren.shape, -1)
    cislo[r, s] = np.arange(len(r))
    hrany = []
    for dr, ds in ((0, 1), (1, 0)):
        a = np.arange(len(r))[(r + dr < teren.shape[0]) & (s + ds < teren.shape[1])]
        b = cislo[r[a] + dr, s[a] + ds]
        a, b = a[b >= 0], b[b >= 0]
        spolu = ~vynechat[a] & ~vynechat[b] & (np.abs(vyska_osy[a] - vyska_osy[b]) < DVE_UROVNE)
        hrany.append(np.column_stack([a[spolu], b[spolu]]))
    hrany = np.vstack(hrany)
    _, celek = connected_components(sparse.coo_matrix((np.ones(len(hrany)), hrany.T), (len(r),) * 2), directed=False)
    neznama = ~jiste & ~vynechat & (np.bincount(celek, jiste)[celek] > 0)
    if not neznama.any():
        return teren
    poradi = np.full(len(r), -1)
    poradi[neznama] = np.arange(neznama.sum())
    A, prava = sparse.lil_matrix((neznama.sum(),) * 2), np.zeros(neznama.sum())
    stupen = np.zeros(neznama.sum())
    radky, sloupce = [], []
    for a, b in np.vstack([hrany, hrany[:, ::-1]]):
        if poradi[a] < 0:
            continue
        stupen[poradi[a]] += 1
        if poradi[b] >= 0:
            radky.append(poradi[a])
            sloupce.append(poradi[b])
        elif jiste[b]:
            prava[poradi[a]] += hodnota[b]
        else:
            stupen[poradi[a]] -= 1
    A = sparse.diags(stupen + 1e-9) - sparse.csr_matrix((np.ones(len(radky)), (radky, sloupce)), shape=(len(stupen),) * 2)
    z = spsolve(A.tocsc(), prava + 1e-9 * vyska_osy[neznama])
    novy = teren.copy()
    novy[r[neznama], s[neznama]] = z
    na_desce = jiste & (hodnota != teren[r, s])
    novy[r[na_desce], s[na_desce]] = hodnota[na_desce]
    return novy


def vozovka_utm(pilot, vozovka):
    """Místní tvar (y na jih) v souřadnicích mapy."""
    return shapely.transform(vozovka, lambda b: np.column_stack(pilot.z_mistnich(*b.T)))


def srovnej(pilot, teren, linie, ostatni):
    """Vrátí terén připravený pro jízdu a mosty, které se na něj napojují."""
    mosty = najdi_mosty(pilot, teren, linie, ostatni)
    novy = vyhlad(pilot, zasyp_mezery(pilot, teren, mosty), linie, mosty)
    return srovnej_pod_mostovkami(pilot, novy, mosty), mosty


# ---------------------------------------------------------------- výšky cest a kontrola

def vysky_cesty(pilot, teren, mosty, cara, krok=5.0, zem=None, cislo=None):
    """Body cesty nejvýš po `krok` metrech i s výškou: po mostě vede po mostovce, jinde po zemi (se `zem` i po chodníku)."""
    cara = shapely.segmentize(cara, krok)
    b = shapely.get_coordinates(cara)
    s = shapely.line_locate_point(cara, shapely.points(b))
    kus = [shapely.get_coordinates(shapely.line_interpolate_point(cara, np.clip(s + d, 0, cara.length))) for d in (-0.3, 0.3)]
    smer = kus[1] - kus[0]
    smer /= np.maximum(np.linalg.norm(smer, axis=1, keepdims=True), 1e-9)
    most = vyska_na_moste(mosty, b, smer, cislo=cislo)
    return b, np.fmax(most, zem.vyska_utm(*b.T) if zem else vyska_site(pilot, teren, *b.T)), np.isfinite(most)


def jizda(zem, linie, mosty, krok=0.25, stranou=(-1.5, 0, 1.5)):
    """Projede všechny silnice a ulice třemi stopami po hotové zemi i s obrubníky.

    Vrátí výškové rozdíly na každém půlmetru (metry) a sklony na každých pěti metrech, obojí i s místem:
    dvě pole se sloupci (hodnota, východ, sever). Schody mají ještě čtvrtý: o kolik se půlmetr liší od sklonu okolních pěti metrů,
    aby se hrbol poznal i v ulici, která celá stoupá.
    """
    schody, sklony = [], []
    for l in linie:
        if not pro_auta(l):
            continue
        s, b, smer = _body_podel(l["geometrie"], krok)
        kolmo = np.column_stack([-smer[:, 1], smer[:, 0]])
        for q in stranou:
            p = b + kolmo * q
            z = np.fmax(vyska_na_moste(mosty, p, smer, cislo=l["cislo_cary"]), zem.vyska_utm(*p.T))
            for kam, metru in ((schody, 0.5), (sklony, 5.0)):
                o = round(metru / krok)
                if len(z) > o:
                    pole = np.column_stack([np.abs(z[o:] - z[:-o]) / (metru if kam is sklony else 1), p[o // 2:o // 2 + len(z) - o]])
                    if kam is schody:
                        i = np.arange(len(z) - o)
                        a, c = np.maximum(i - 9 * o // 2, 0), np.minimum(i + 11 * o // 2, len(z) - 1)
                        pole = np.column_stack([pole, np.abs(z[o:] - z[:-o] - (z[c] - z[a]) / (c - a) * o)])
                    kam.append(pole)
    return np.concatenate([np.zeros((1, 4)), *schody]), np.concatenate([np.zeros((1, 3)), *sklony])        # první řádek je pro čtverec bez silnic
