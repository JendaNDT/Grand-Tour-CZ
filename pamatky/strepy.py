"""Okna památek jako skutečné tabulky skla: každá je dopředu rozdělená na střepy, které ve hře po zásahu vypadnou.

Samostatně se nespouští, volá ho skript památky. Okno popisuje kamenik.kruzba (seznam `zevnitr`), vitráž k němu doplní vnitřek stavby.
Střep je destička `TLOUSKA` silná: zvenku má obyčejné sklo, zevnitř vitráž. Kolem kamene a kolem želez jsou střepy menší a část z nich
drží v rámu, i když se zbytek tabulky vysype. V modelu okna jsou proto nejdřív všechny střepy, které drží, a po nich ty, které padají:
do_unrealu/niceni.py je pozná podle pořadí.
"""
import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import MultiPoint, Polygon, box
from shapely.ops import unary_union

import kamenik as K
from kamenik import Dilo

TLOUSKA = .012
DO_KAMENE = .014                # o tolik sahá sklo za hranu kamene
KRAJNI, VNITRNI = .29, .085     # rozestup střepů podél rámu (m) a plocha střepu uprostřed tabulky (m²)
DRZI = .55                      # jaká část krajních střepů zůstane po rozbití v rámu
MEZERA = .0003                  # střepy se nesmějí dotýkat, jinak by z nich Unreal složil zase jeden kus


def tabulky(okno):
    """Rozdělí prosklené otvory vodorovnými železy na tabulky."""
    x0, z0, x1, z1 = okno["sklo"].bounds
    rezy = [z0 - 1, *(np.arange(z0 + okno["zeleza"], z1 - .3, okno["zeleza"]) if okno["zeleza"] else ()), z1 + 1]
    for dira in K.mnohouhelniky(okno["diry"]):
        dira = dira.buffer(DO_KAMENE, join_style=2).simplify(.006)
        for a, b in zip(rezy, rezy[1:]):
            yield from (p for p in K.mnohouhelniky(dira.intersection(box(x0 - 1, a, x1 + 1, b))) if p.area > .002)


def rozbij(p, nahoda):
    """Rozdělí tabulku na [(střep, drží v rámu)]."""
    kraj = p.buffer(-min(.045, p.area / p.length * .5))
    kraj = max(K.mnohouhelniky(kraj), key=lambda q: q.area).exterior
    n = max(4, int(round(kraj.length / KRAJNI)))
    s = (np.arange(n) + nahoda.uniform(-.38, .38, n)) / n * kraj.length + nahoda.uniform(0, kraj.length)
    body = [np.array([kraj.interpolate(q % kraj.length).coords[0] for q in s])]
    m = int(round(p.area / VNITRNI))
    if m:
        x0, z0, x1, z1 = p.bounds
        v = nahoda.uniform((x0, z0), (x1, z1), (m * 6, 2))
        v = v[shapely.contains_xy(p.buffer(-.09), v[:, 0], v[:, 1])][:m]
        body.append(v)
    body = np.concatenate(body)
    # sklo praská do protáhlých cípů: rozdělení se dělá v prostoru staženém jedním směrem
    uhel, stred = nahoda.uniform(0, 180), tuple(p.centroid.coords[0])
    zpet = lambda g: affinity.rotate(affinity.scale(g, 1, 1 / .58, origin=stred), uhel, origin=stred)          # noqa: E731
    tam = lambda g: affinity.scale(affinity.rotate(g, -uhel, origin=stred), 1, .58, origin=stred)              # noqa: E731
    b = tam(MultiPoint(body))
    bunky = shapely.voronoi_polygons(b, extend_to=tam(p).buffer(1))
    kusy = [q for c in K.mnohouhelniky(bunky) for q in K.mnohouhelniky(zpet(c).intersection(p).buffer(-MEZERA, join_style=2)) if q.area > 2e-4]
    lem = p.exterior.buffer(MEZERA * 3)
    u_ramu = [q.intersection(lem).area / (MEZERA * 3) > .05 for q in kusy]
    vysledek = [[q, bool(r and nahoda.random() < DRZI)] for q, r in zip(kusy, u_ramu)]
    if vysledek and not any(d for _, d in vysledek):                              # aspoň jeden musí držet, jinak by celá tabulka spadla sama
        vysledek[int(np.argmax([r * q.area for q, r in zip(kusy, u_ramu)]))][1] = True
    return vysledek


def okno(okno, barvy, vyska, podlaha, seminko):
    """(Dilo střepů, kolik jich drží v rámu, kolik jich je celkem, jaký díl plochy skla drží). `vyska` převádí kresebné výšky na skutečné, od podlahy se počítá obrázek vitráže."""
    nahoda, R, d = np.random.default_rng(seminko), okno["ram"], Dilo(barvy)
    lic, rub = okno["lic_skla"] - TLOUSKA, okno["lic_skla"]
    x0, z0, x1, z1 = okno["sklo"].bounds
    vitraz, dilku = okno["uvnitr"].get("sklo", "vitraz_svetla"), okno["uvnitr"].get("dilku", 2)
    strepy = sorted((s for p in tabulky(okno) for s in rozbij(p, nahoda)), key=lambda s: not s[1])
    for strep, _ in strepy:
        b, t = K.trojuhelniky(strep)                                              # střep nemá díry, body jdou po obvodu
        z = vyska(b[:, 1] + R.z)
        kam = lambda h: np.column_stack([R.a + np.outer(b[:, 0], R.u) - h * R.n, z])          # noqa: E731, B023
        d.pridej("sklo", kam(lic), R.normala, np.column_stack([b[:, 0], -z]), t, okno["barva_skla"])
        d.pridej(vitraz, kam(rub), -R.normala, np.column_stack([(b[:, 0] - x0) / (x1 - x0) * dilku / 4, (podlaha - z) / 10.8]), t[:, ::-1], (255, 255, 255))
        predni, zadni = (np.stack([v, np.roll(v, -1, 0)], 1) for v in (kam(lic), kam(rub)))
        if not strep.exterior.is_ccw:
            predni, zadni = predni[:, ::-1], zadni[:, ::-1]
        n = len(b)
        hrana = predni[:, 1] - predni[:, 0]
        kolmo = np.cross(hrana, R.normala)
        kolmo /= np.linalg.norm(kolmo, axis=1, keepdims=True).clip(1e-9)
        d.pridej("sklo", np.concatenate([zadni, predni[:, ::-1]], 1).reshape(-1, 3), np.repeat(kolmo, 4, 0), np.tile([[0, 0], [1, 0], [1, TLOUSKA], [0, TLOUSKA]], (n, 1)) * .1,
                 (np.arange(n)[:, None, None] * 4 + np.array([[0, 1, 2], [0, 2, 3]])).reshape(-1, 3), okno["barva_skla"])
    return d, sum(drzi for _, drzi in strepy), len(strepy), round(sum(strep.area for strep, drzi in strepy if drzi) / sum(strep.area for strep, _ in strepy), 4)


# ---------------------------------------------------------------- díry v hrubém tvaru, do kterého se naráží

def diry_ve_zdech(okna, vyska):
    """[(půdorys díry, [(od, do, půdorys v téhle výšce)])]: kudy oknem proletí kámen. `vyska(okno, z)` vrátí výšku, ve které se staví hrubý tvar."""
    vysledek = []
    for z in okna:
        R, (x0, z0, x1, z1) = z["ram"], z["sklo"].bounds
        do = 2.6 if z["uvnitr"] else z["rub"] + .02                      # okno, za kterým není místnost, má za kružbou zeď
        pata = z["oblouk"].zp + z["zdvih"] * .2
        stupne = [z0, *np.linspace(pata, z1, 6)] if z1 - pata > .1 else [z0, z1]
        pasy = []
        for a, b in zip(stupne, stupne[1:]):
            r = z["sklo"].intersection(box(x0 - 1, (a + b) / 2 - .002, x1 + 1, (a + b) / 2 + .002)).bounds
            pasy.append((vyska(z, a + R.z), vyska(z, b + R.z), Polygon([R.bod(u, 0, h)[:2] for u, h in ((r[0], -.9), (r[2], -.9), (r[2], do), (r[0], do))])))
        vysledek.append((pasy[0][2], pasy))
    return vysledek


def s_otvory(tvar, a, b, diry):
    """Rozdělí stěnu (půdorys a dvě výšky) na [(půdorys, od, do)] tak, aby v ní byla okna průchozí."""
    moje = [(p, pasy) for p, pasy in diry if pasy[-1][1] > a and pasy[0][0] < b and p.intersects(tvar)]
    if not moje:
        return [(tvar, a, b)]
    sloupy = unary_union([p for p, _ in moje])
    kusy = [(tvar.difference(sloupy), a, b)]
    for sloup in K.mnohouhelniky(sloupy):
        pasy = [q for p, casti in moje if p.intersects(sloup) for q in casti]
        meze = sorted({a, b, *(v for q in pasy for v in q[:2] if a < v < b)})
        for od, do in zip(meze, meze[1:]):
            pryc = [q[2] for q in pasy if q[0] < (od + do) / 2 < q[1]]
            zbylo = sloup.intersection(tvar).difference(unary_union(pryc)) if pryc else sloup.intersection(tvar)
            if zbylo.area > 1e-4:
                kusy.append((zbylo, od, do))
    return kusy


def let(okno, vyska):
    """Přímka středem největší tabulky, zvenku až za sklo (x, y, z, x, y, z): zkouší se na ní, jestli oknem něco proletí."""
    c = max(tabulky(okno), key=lambda p: p.area).representative_point()
    do = okno["rub"] + (.25 if okno["uvnitr"] else .01)
    return [round(float(v), 3) for h in (-.6, do) for v in (*okno["ram"].bod(c.x, 0, h)[:2], vyska(c.y + okno["ram"].z))]


def kruzba(d, okno, vyska):
    """Kamenná síť jako hrubý tvar, o kousek užší než skutečná, aby v ní střepy nevězely."""
    kus, tvar = Dilo(d.barvy), okno["kamen"].buffer(-DO_KAMENE - .006, join_style=2).simplify(.03)
    K.vytlac(kus, "kvadry", okno["ram"], tvar, okno["lic"], okno["rub"])
    K.plocha(kus, "kvadry", okno["ram"], tvar, okno["rub"], rub=True)
    d.casti.setdefault("kvadry", []).extend((np.column_stack([b[:, :2], vyska(b[:, 2])]), n, uv, t, c) for b, n, uv, t, c in kus.casti.get("kvadry", []))