"""Silnice a cesty celé mapy najednou, aby na hranici dvou čtverců navazovaly.

ZABAGED vede ulici jednou čarou, která bývá i dva metry vedle středu vozovky. Kde je k dispozici technická mapa, posune se osa doprostřed
skutečné vozovky a dostane její skutečnou šířku. Dnešní centrum zůstává, jak je: tam se neposouvá nic a u jeho hranice posun plynule zmizí.
"""
import hashlib
import json
import pickle
from pathlib import Path

import numpy as np
import shapely
from shapely.ops import substring
from scipy.ndimage import gaussian_filter1d, median_filter
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from shapely.geometry import LineString, Point, Polygon, box

from . import nastaveni as N, silnice, technicka_mapa, vozovky
from .povrchy import STRED_MESTA, mistni

VZOREK = 2.0                 # metrů mezi průřezy
DOSAH = 14.0                 # jak daleko od osy se hledá kraj vozovky
NEJBLIZ = 3.0                # tak daleko od osy smí vozovka začínat, aby ještě byla její
ZNAME_DOST, ZNAME_METRU = 0.3, 100.0      # jaká část ulice (nebo kolik metrů) musí být v technické mapě, aby její šířka platila pro celou
NEJSIRSI = 18.0              # širší průřez je křižovatka nebo plocha
NEJVIC = 3.0                 # největší posun osy
DOJEZD = 14.0                # na téhle délce se osa přizpůsobí společnému uzlu
NAJEZD_LAVKY = 60.0          # nejdelší nájezd na lávku
U_CENTRA = 20.0              # a na téhle zmizí posun u hranice centra
SPOLECNY_PAS = 0.1           # tramvajový pás, po kterém vede ulice aspoň na takhle velké části, patří celý k ní; přes ostatní ulice jen přejíždí
SOUBOR = N.MEZI / "linie.pkl"


def _centrum():
    c = N.ctverec(0, 0)
    return box(c.vychod_0, c.sever_0, c.vychod_0 + c.velikost_m, c.sever_0 + c.velikost_m)


def _podel(cara):
    s = np.linspace(0, cara.length, max(int(np.ceil(cara.length / VZOREK)), 1) + 1)
    b, a, z = (shapely.get_coordinates(shapely.line_interpolate_point(cara, np.clip(s + d, 0, cara.length))) for d in (0, -0.6, 0.6))
    v = z - a
    v /= np.maximum(np.hypot(*v.T), 1e-9)[:, None]
    return s, b, np.column_stack([v[:, 1], -v[:, 0]])               # normála vpravo ve směru čáry (sever nahoru)


def _prurezy(b, n, plochy):
    """Od kolika do kolika metrů vpravo od osy sahá vozovka v každém bodě. Kde žádná není, NaN."""
    paprsky = shapely.linestrings(np.stack([b - n * DOSAH, b + n * DOSAH], 1))
    i, j = plochy.query(paprsky, predicate="intersects")
    kusy, odkud = shapely.get_parts(shapely.intersection(paprsky[i], plochy.geometries[j]), return_index=True)
    ano = shapely.get_type_id(kusy) == 1
    kusy, i = kusy[ano], i[odkud[ano]]
    q = shapely.get_coordinates(kusy)
    kolik = shapely.get_num_coordinates(kusy)
    zac = np.cumsum(kolik) - kolik
    od, do = (((q[k] - b[i]) * n[i]).sum(1) for k in (zac, zac + kolik - 1))
    od, do = np.minimum(od, do), np.maximum(od, do)
    kraje = np.full((len(b), 2), np.nan)
    poradi = np.lexsort((od, i))
    i, od, do = i[poradi], od[poradi], do[poradi]
    hranice = np.flatnonzero(np.diff(np.concatenate([[-1], i, [-1]])))
    for x, y in zip(hranice[:-1], hranice[1:]):
        useky = []
        for p, k in zip(od[x:y], do[x:y]):                              # sousední plochy se dotýkají, mezi nimi hrana není
            if useky and p < useky[-1][1] + 0.15:
                useky[-1][1] = max(useky[-1][1], k)
            else:
                useky.append([p, k])
        p, k = min(useky, key=lambda u: max(u[0], -u[1], 0))
        if max(p, -k, 0) < NEJBLIZ and k - p > 2.2:
            kraje[i[x]] = p, k
    return kraje


def _spolecne(b, n, kraje, cizi, strom):
    """Kde ve stejném pruhu asfaltu vede souběžně ještě jiná osa (sjezd vedle dálnice, dva směry vedle sebe). Jeho střed pak nepatří ani jedné. `cizi`: číslo vlastní čáry."""
    i = np.flatnonzero(np.isfinite(kraje[:, 0]) & (np.diff(kraje, axis=1)[:, 0] < NEJSIRSI))
    ven = np.zeros(len(b), bool)
    if not len(i):
        return ven
    pricky = shapely.linestrings(np.stack([b[i] + n[i] * kraje[i, :1], b[i] + n[i] * kraje[i, 1:]], 1))
    q, j = strom.query(pricky, predicate="intersects")
    ano = cizi[i[q]] != j
    q, j = i[q[ano]], j[ano]
    cary = strom.geometries[j]
    kde = shapely.line_locate_point(cary, shapely.points(b[q]))
    smer = shapely.get_coordinates(shapely.line_interpolate_point(cary, np.minimum(kde + 0.5, shapely.length(cary)))) - shapely.get_coordinates(shapely.line_interpolate_point(cary, np.maximum(kde - 0.5, 0)))
    smer /= np.maximum(np.hypot(*smer.T), 1e-9)[:, None]
    ven[q[np.abs((smer * n[q]).sum(1)) < 0.4]] = True
    return ven


def _spojite(hodnoty, ok, s):
    """Doplní neznámá místa mezi sousedními a uhladí výsledek."""
    if not ok.any():
        return np.zeros(len(s))
    x = np.interp(s, s[ok], hodnoty[ok])
    return gaussian_filter1d(median_filter(x, 5, mode="nearest"), 2.0, mode="nearest")


def srovnej(linie, plochy):
    """Posune osy pro auta doprostřed vozovek a zapíše jejich šířku. `plochy`: STRtree ploch vozovek z technické mapy."""
    from .vozovky import pro_auta
    centrum, mostni = _centrum(), shapely.STRtree([l["geometrie"].buffer(3.0) for l in linie if l["druh"] == "most"])
    auta = [l for l in linie if pro_auta(l)]
    vzorky = [_podel(l["geometrie"]) for l in auta]
    if not auta:
        return
    vsechny, normaly = (np.concatenate([v[k] for v in vzorky]) for k in (1, 2))
    kraje = _prurezy(vsechny, normaly, plochy)
    spolecne = _spolecne(vsechny, normaly, kraje, np.repeat(np.arange(len(auta)), [len(v[0]) for v in vzorky]), shapely.STRtree([l["geometrie"] for l in auta]))
    na_moste = np.zeros(len(vsechny), bool)
    na_moste[mostni.query(shapely.points(vsechny), predicate="intersects")[0]] = True
    vaha = np.clip(shapely.distance(centrum, shapely.points(vsechny)) / U_CENTRA, 0, 1)
    vaha = vaha * vaha * (3 - 2 * vaha)
    posuny, a = [], 0
    for l, (s, b, n) in zip(auta, vzorky):
        r = slice(a, a + len(s))
        a += len(s)
        k, sirka = kraje[r], np.diff(kraje[r], axis=1)[:, 0]
        ok = np.isfinite(sirka) & (sirka < NEJSIRSI) & ~na_moste[r] & ~spolecne[r]
        if len(s) > 12:                                                # u konců bývá křižovatka
            ok &= (s > 6) & (s < s[-1] - 6)
        l["zname"] = float(np.isfinite(sirka).mean())                   # jaká část ulice má vozovku v technické mapě
        zmereno = l["zname"] >= ZNAME_DOST or l["zname"] * l["geometrie"].length >= ZNAME_METRU          # ne jen kousek u křižovatky, kde je vozovka širší
        if zmereno and ok.any() and l["geometrie"].centroid.distance(centrum) > 0:
            l["sirka"] = float(np.clip(np.median(sirka[ok]), 3.0, 16.0).round(2))
        posun = np.clip(_spojite(np.where(ok, k.sum(1) / 2, 0), ok | na_moste[r], s), -NEJVIC, NEJVIC)
        posuny.append(posun * vaha[r])

    # uzel se posune tam, kde se protnou posunuté osy všech ulic, které se v něm potkávají
    strom = shapely.STRtree([l["geometrie"] for l in auta])
    for i, l in enumerate(auta):
        s, b, n = vzorky[i]
        d = n * posuny[i][:, None]
        for konec in (0, -1):
            dal = s if konec == 0 else s[-1] - s
            N_, p_ = [], []
            for j in strom.query(Point(b[konec]), predicate="dwithin", distance=0.9):
                sj, bj, nj = vzorky[j]
                m = int(np.argmin(np.hypot(*(bj - b[konec]).T)))
                N_.append(nj[m])
                p_.append(posuny[j][m])
            M = np.array(N_)
            uzel = np.linalg.solve(M.T @ M + 0.05 * np.eye(2), M.T @ np.array(p_))
            delka = np.hypot(*uzel)
            uzel *= min(1.0, NEJVIC / max(delka, 1e-9))
            x = np.clip(1 - dal / min(DOJEZD, max(s[-1] / 2, 1e-6)), 0, 1)
            d += (uzel - n[konec] * posuny[i][konec]) * (x * x * (3 - 2 * x))[:, None]
        l["_nova"] = LineString(b + d).simplify(0.04) if np.hypot(*d.T).max() > 0.05 else l["geometrie"]
    for l in auta:
        l["geometrie"] = l.pop("_nova")


def _rozdel_u_centra(linie):
    """Šířka uvnitř centra zůstává podle typu ulice, proto se čára na jeho hranici rozdělí."""
    centrum, vysledek = _centrum(), []
    for l in linie:
        if l["druh"] in ("most", "lavka") or not l["geometrie"].crosses(centrum.boundary) and not l["geometrie"].intersects(centrum.boundary):
            vysledek.append(l)
            continue
        kusy = [k for g in (l["geometrie"].intersection(centrum), l["geometrie"].difference(centrum)) for k in silnice._usecky(g, 0.5)]
        vysledek += [l | dict(geometrie=silnice._po_smeru(k, l["geometrie"])) for k in kusy]
    return vysledek


def _mapa(co, jinak):
    return json.loads(N.soubor_mapy().read_text(encoding="utf-8")).get(co, jinak)


def _zrusene():
    return _mapa("zrusene_ulice", [])


def _bez_zrusenych(linie):
    """Vynechá kusy ulic, které mapa vede, ale už nejsou (`zrusene_ulice` v mapa.json), třeba pod novou halou."""
    ven, oblasti = [], [Polygon(z["obvod"]) for z in _zrusene()]
    for l in linie:
        g = l["geometrie"]
        for o in oblasti:
            if l["druh"] in ("silnice", "silnice_neevidovana", "ulice", "cesta") and g.intersects(o):
                g = g.difference(o)
        ven += [l] if g is l["geometrie"] else [l | dict(geometrie=silnice._po_smeru(k, l["geometrie"])) for k in silnice._usecky(g, 3.0)]
    return ven


def _k_lavkam(linie):
    """Krátká bezejmenná ulice, která na jednom konci pokračuje jen lávkou, je nájezd na lávku: auta na něj nepatří, i když ho mapa vede jako sjízdný."""
    auta = [l for l in linie if l["druh"] in ("silnice", "silnice_neevidovana", "ulice")]
    strom, lavky, centrum = shapely.STRtree([l["geometrie"] for l in auta]), [l["geometrie"] for l in linie if l["druh"] == "lavka"], _centrum()
    if not lavky:
        return
    konce = shapely.STRtree([Point(g.coords[k]) for g in lavky for k in (0, -1)])
    for l in auta:
        g = l["geometrie"]
        if l["druh"] == "ulice" and not l["nazev"] and g.length <= NAJEZD_LAVKY and not g.intersects(centrum):
            for k in (0, -1):
                p = Point(g.coords[k])
                if len(konce.query(p, predicate="dwithin", distance=NEJVIC + 0.5)) and len(strom.query(p, predicate="dwithin", distance=1.0)) == 1:
                    l["podtyp"] = "ulice nesjízdná v sídle"


def _plochy_s_ulici(linie):
    """Plochy z technické mapy, po kterých vede ulice, rozhodnuté pro celé město najednou: {"vozovka": plochy, "dvur": plochy, "tramvaj": plochy}.

    Okno čtverce vidí z dlouhé vozovky nebo velkého dvora jen kus a soused jiný. Kdyby každý rozhodoval podle svého, narazily by na hranici
    na sebe dva různé povrchy. Vozovky a dvory se berou jako celé souvislé plochy, z tramvajových pásů jen to, co ulice opravdu používá.
    """
    druhy, patra, strom = technicka_mapa._vse()
    ulice = [l for l in linie if vozovky.pro_auta(l)]
    cary = shapely.STRtree([l["geometrie"] for l in ulice])

    def delky(plochy):
        i, j = cary.query(plochy, predicate="intersects")
        return np.bincount(i, shapely.length(shapely.intersection(plochy[i], cary.geometries[j])), len(plochy))

    vyber = lambda druh: strom.geometries[(druhy == druh) & (patra == 0)]                                 # noqa: E731
    pasy, tramvaj = vyber("tramvaj"), []
    for g, delka in zip(pasy, delky(pasy)):
        if delka > 20 and delka * 7 > SPOLECNY_PAS * g.area:
            tramvaj.append(g)
        else:
            tramvaj += [g.intersection(ulice[i]["geometrie"].buffer(ulice[i]["sirka"] / 2 + 2)) for i in cary.query(g, predicate="intersects")]
    vysledek = {"tramvaj": np.array([g for g in tramvaj if g.area > 0.05], dtype=object)}
    for druh, plochy, mezera, metru in (("vozovka", np.concatenate([vyber("vozovka"), vysledek["tramvaj"]]), 0.3, 2.0), ("dvur", vyber("dvur"), 0.01, 5.0)):
        i, j = shapely.STRtree(plochy).query(plochy, predicate="dwithin", distance=mezera)
        _, celek = connected_components(coo_matrix((np.ones(len(i)), (i, j)), (len(plochy),) * 2), directed=False)
        vysledek[druh] = plochy[np.bincount(celek, delky(plochy))[celek] > metru]
    return vysledek


def _otisk():
    """Podle čeho se pozná, že je potřeba osy spočítat znovu."""
    h = hashlib.md5(json.dumps([N.ctverce(), _zrusene(), _mapa("dve_koleje", {})]).encode())
    for f in (__file__, silnice.__file__, technicka_mapa.__file__, vozovky.__file__):
        h.update(Path(f).read_bytes())
    h.update(str((technicka_mapa.SLOZKA / "plochy.pkl").stat().st_size).encode())
    return h.hexdigest()


def pripravit():
    """Spočítá osy celé mapy, když ještě nejsou nebo se něco změnilo."""
    technicka_mapa.stahni_vse()
    otisk = _otisk()
    if SOUBOR.exists() and pickle.loads(SOUBOR.read_bytes())["otisk"] == otisk:
        return SOUBOR
    linie = _rozdel_u_centra(_bez_zrusenych(silnice.vsechny_linie(N.oblast())))
    druhy, patra, strom = technicka_mapa._vse()
    ano = np.isin(druhy, ("vozovka", "tramvaj")) & (patra >= 0)
    srovnej(linie, shapely.STRtree(strom.geometries[ano]))
    c = N.ctverec(0, 0)
    for cislo, l in enumerate(linie):
        l["cislo_cary"] = cislo                                         # podle něj se pozná stejná cesta i po oříznutí
        if l["druh"] == "tramvaj":                                      # ulicemi středu města vede kolej jen jedna
            l["jedna_kolej"] = l["geometrie"].centroid.distance(Point(c.z_mistnich(c.start_x, c.start_y))) <= STRED_MESTA
    tramvaje = [l for l in linie if l["druh"] == "tramvaj"]
    for b in _mapa("dve_koleje", {}).get("body", ()):                   # kromě míst, kde jsou na snímku dvě
        min(tramvaje, key=lambda l: l["geometrie"].distance(Point(b)), default={})["jedna_kolej"] = False
    _k_lavkam(linie)
    mosty = shapely.STRtree([l["geometrie"] for l in linie if l["druh"] in ("most", "lavka")])
    for l in linie:
        l["podjede_se"] = l["druh"] not in ("most", "lavka") and _podjede_se(l["geometrie"], mosty)
    linie = [l for l in linie if "neexistující" not in l.get("podtyp", "") or l["geometrie"].intersects(_centrum())]        # ulice, které mají zatím jen jméno
    SOUBOR.parent.mkdir(parents=True, exist_ok=True)
    SOUBOR.write_bytes(pickle.dumps(dict(otisk=otisk, linie=linie, s_ulici=_plochy_s_ulici(linie))))
    return SOUBOR


_nactene = {}


def _vse():
    zmena = SOUBOR.stat().st_mtime_ns
    if zmena not in _nactene:
        d = pickle.loads(SOUBOR.read_bytes())
        _nactene.clear()
        _nactene[zmena] = d["linie"], shapely.STRtree([l["geometrie"] for l in d["linie"]]), d["s_ulici"]
    return _nactene[zmena]


def _podjede_se(cara, mosty):
    """Sjezd, který se otočí a podjede sám sebe: v místě, kde se čára kříží, stojí most. Bez mostu je to ulice kolem bloku a křižovatka na zemi."""
    if cara.is_simple:
        return False
    konce = shapely.points([cara.coords[0], cara.coords[-1]])
    krizeni = [p for g in shapely.get_parts(shapely.node(cara)) for p in (Point(g.coords[0]), Point(g.coords[-1])) if shapely.distance(p, konce).min() > 1.0]
    return bool(krizeni) and all(len(mosty.query(p, predicate="dwithin", distance=5.0)) for p in krizeni)


def _orez(l, okno):
    """Kusy čáry uvnitř okna. Průnik by smyčku, která podjíždí sama sebe, rozřízl i v tom křížení."""
    cara = l["geometrie"]
    if not l.get("podjede_se"):
        rez = cara.intersection(okno)
        return [silnice._po_smeru(g, cara) for g in getattr(rez, "geoms", [rez]) if g.geom_type == "LineString"]
    c = shapely.get_coordinates(cara)
    delky, rezy = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(c, axis=0).T))]), {0.0, cara.length}
    for i in range(len(c) - 1):
        p = shapely.get_coordinates(LineString(c[i:i + 2]).intersection(okno.boundary))
        rezy |= {float(delky[i] + np.hypot(*(q - c[i]))) for q in p}
    rezy = sorted(rezy)
    return [substring(cara, a, b) for a, b in zip(rezy, rezy[1:]) if b - a > 0.01 and okno.contains(cara.interpolate((a + b) / 2))]


def nacti(pilot):
    """Silnice a cesty v okně. Mosty a lávky zůstávají celé, aby je všechny čtverce viděly stejně."""
    linie, strom, _ = _vse()
    okno = box(pilot.vychod_0, pilot.sever_0, pilot.vychod_0 + pilot.velikost_m, pilot.sever_0 + pilot.velikost_m)
    vysledek = []
    for i in np.sort(strom.query(okno, predicate="intersects")):
        l = linie[i]
        if l["druh"] in ("most", "lavka"):
            vysledek.append(dict(l))
            continue
        vysledek += [l | dict(geometrie=g) for g in _orez(l, okno) if g.length > 0.5]
    return vysledek


def s_ulici(pilot):
    """{druh: plocha} z technické mapy v místních souřadnicích okna, po které vede ulice. Pro všechny čtverce stejně."""
    okno = box(pilot.vychod_0, pilot.sever_0, pilot.vychod_0 + pilot.velikost_m, pilot.sever_0 + pilot.velikost_m)
    return {druh: mistni(pilot, shapely.union_all(shapely.intersection(plochy[shapely.intersects(plochy, okno)], okno))) for druh, plochy in _vse()[2].items()}
