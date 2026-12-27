"""Čím je pokrytá zem: vozovky, chodníky, náměstí, tráva, cesty, voda.

Poloha silnic, zeleně, parkovišť, kolejiště a vody je ze ZABAGED. Kde ZABAGED nic neříká (dvory, volné plochy),
rozhodne barva na leteckém snímku. Šířky vozovek jsou skutečné tam, kde je dokazuje vodorovné značení nebo snímek (sirky.py),
jinde je to odhad podle typu ulice. Chodníky a parkovací pruhy bez čar jsou odhad. Kolem centra je místo odhadu technická mapa
Plzeňského kraje (technicka_mapa.py) se skutečnými obrubníky, chodníky, parkovišti a zelení.
Všechny souřadnice jsou místní metry: x = východ, y = jih.
"""
from dataclasses import dataclass, field

import numpy as np
import rasterio.features
import shapely
from PIL import Image
from rasterio.transform import from_origin
from scipy.ndimage import distance_transform_edt, gaussian_filter
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import polygonize, substring, unary_union

from . import parkovani as stani, sirky, vodorovne, vozovky
from .nastaveni import CTVEREC_M

# povrch: (materiál v Unrealu, barva 0–255). Obrázky povrchů jsou šedé, barvu dostanou až tady.
POVRCHY = {
    "vozovka": ("asfalt", (86, 86, 88)), "parkoviste": ("asfalt", (98, 97, 96)), "cesta_asfalt": ("asfalt", (106, 104, 101)),
    "dvur": ("asfalt", (112, 109, 104)), "namesti": ("kostky", (131, 123, 114)), "vozovka_kostky": ("kostky", (108, 104, 100)),
    "chodnik_centrum": ("mozaika", (134, 131, 125)), "chodnik": ("dlazdice", (136, 133, 127)), "cesta_dlazba": ("dlazdice", (128, 124, 117)),
    "tramvaj": ("dlazdice", (126, 120, 109)), "mlat": ("mlat", (156, 139, 112)), "sterk": ("sterk", (146, 135, 118)),
    "kolejiste": ("sterk", (112, 104, 94)), "trava": ("trava", (80, 92, 47)), "voda": ("voda", (40, 48, 40))}
V_ROVINE = ("vozovka", "parkoviste", "namesti", "vozovka_kostky")      # tady obrubník končí, všechno ostatní je o něj výš

NEJMIN_CHODNIK = 1.3        # tolik místa zbude u domu, i když by se vozovka vešla širší
ZAREZ = 15.0                # tak malý zářez v kraji vozovky se zacelí, i když na snímku není vidět, co v něm je
NEJMIN_OSTRUVEK = 4.0       # menší kousek uprostřed vozovky už ostrůvek není, ani když na snímku nevypadá jako asfalt
U_DOMU = 0.5                # a tolik tam, kde šířku dokazují čáry
PRUJEZD = 1.9               # půlka šířky, kterou vozovka má vždycky, aby projelo auto
PARKOVACI_PRUH = 2.0
OD_ULICE = 14.0              # metrů od osy ulice, kam až může sahat její vozovka
CHODNIK = 3.0               # šířka chodníku tam, kde vedle nestojí dům
STRED_MESTA = 330.0         # metrů od začátku hráče: chodníky z drobné mozaiky
SIRKA_CEST = {"cesta": 3.0, "pesina": 2.0, "ulice typu chodník": 4.0, "ulice nesjízdná v sídle": 4.0}
ZA_KONCEM = 0.7             # o kolik je slepá ulice delší než její osa
KROK = 0.5                  # metrů na políčko při čtení leteckého snímku
SIT = 1 / 512               # na tenhle krok se zaokrouhlují souřadnice, ať na sebe plochy navazují beze spár


@dataclass
class Plochy:
    podle_druhu: dict                                   # povrch → plocha, dohromady pokryjí celý čtverec a nepřekrývají se
    vozovka_na_mostech: list                            # (most, plocha vozovky na mostovce)
    osy: list                                           # osy pro auta: dict(cara, sirka, kostky, smer, hlavni, nazev)
    parkovani: list = field(default_factory=list)       # (osa parkovacího pruhu od vozovky ven, šířka)
    snizene: list = field(default_factory=list)         # místa, kde je obrubník snížený
    barvy: dict = field(default_factory=dict)           # povrch → [(plocha, barva)] tam, kde barvu říká letecký snímek
    smer_namesti: float = 0.0
    rady: list = field(default_factory=list)            # vyznačená parkovací stání (parkovani.Rada)
    prokazana: object = field(default_factory=Polygon)  # vozovka, kterou dokazují čáry nebo letecký snímek (sirky.py)
    ve_dvore: object = field(default_factory=Polygon)   # asfalt se skutečným značením tam, kde mapa silnici nemá
    kusy: list = field(default_factory=list)            # [(povrch, plocha, barva ze snímku nebo None, natočení dlažby)], složené i ze sousedních čtverců

    @property
    def v_rovine(self):
        return unary_union([self.podle_druhu[d] for d in V_ROVINE if d in self.podle_druhu])


def mistni(pilot, g):
    e, n = pilot.stred
    return shapely.transform(g, lambda b: np.column_stack([b[:, 0] - e, n - b[:, 1]]))


def _plochy(g, nejmene=0.0):
    return [c for c in getattr(g, "geoms", [g]) if c.geom_type == "Polygon" and c.area > nejmene]


def _jen_plochy(g, nejmene=0.0):
    return shapely.MultiPolygon(_plochy(g, nejmene))


def _zaokrouhli(g):
    """Souřadnice na síť. Když GEOS tvar odmítne, zaokrouhlí se bod po bodu a opraví se až výsledek."""
    try:
        return shapely.set_precision(g, SIT)
    except shapely.errors.GEOSException:
        return shapely.make_valid(shapely.set_precision(shapely.make_valid(g), SIT, mode="pointwise"))


def _na_siti(operace, a, b):
    """Průnik, rozdíl nebo sjednocení zaokrouhlené na síť. Některé tvary GEOS na síti odmítne: spočítají se bez ní a zaokrouhlí se až výsledek."""
    try:
        return operace(a, b, grid_size=SIT)
    except shapely.errors.GEOSException:
        return _zaokrouhli(operace(shapely.make_valid(a), shapely.make_valid(b)))


def _uzavri(g, r):
    return g.buffer(r, quad_segs=6).buffer(-r, quad_segs=6)


def _otevri(g, r):
    return g.buffer(-r, quad_segs=6).buffer(r, quad_segs=6)


# ---------------------------------------------------------------- vozovky

def _useky(cara, maska, s, nejmene=0.1):
    """Kusy čáry tam, kde platí maska vzorků."""
    hrany = np.flatnonzero(np.diff(np.concatenate([[0], maska.astype(int), [0]])))
    for a, b in zip(hrany[::2], hrany[1::2]):
        od, do = s[max(a - 1, 0)] if a else 0.0, s[min(b, len(s) - 1)]
        if do - od > nejmene:
            yield substring(cara, od, do)


def _volno(body, kolmo, domy, dosah=15.0):
    """Jak daleko je od osy k nejbližší stěně na jednu stranu."""
    paprsky = shapely.linestrings(np.stack([body, body + kolmo * dosah], axis=1))
    volno = np.full(len(body), dosah)
    strom = shapely.STRtree(domy)
    i, j = strom.query(paprsky, predicate="intersects")
    d = shapely.distance(shapely.points(body[i]), shapely.intersection(paprsky[i], np.asarray(domy, dtype=object)[j]))
    np.minimum.at(volno, i, d)
    return volno


def _parkovaci_pruhy(cara, sirka, uzly, domy):
    """Podél ulice sevřené domy, kde je dost místa, přidá pruh pro parkování."""
    s, b, smer = vozovky._body_podel(cara, 1.0)
    if cara.length < 25:
        return
    od_krizovatek = shapely.distance(shapely.points(b), uzly) > 13
    kolmo = np.column_stack([-smer[:, 1], smer[:, 0]])
    volno = {z: _volno(b, kolmo * z, domy) for z in (1, -1)}
    for z in (1, -1):
        ano = od_krizovatek & (volno[z] > sirka / 2 + PARKOVACI_PRUH + 2.0) & (volno[z] < 14)
        for kus in _useky(cara, ano, s, 13):
            osa = kus.offset_curve(z * (sirka / 2), quad_segs=4)
            if osa.geom_type == "LineString" and osa.length > 12:
                yield osa, z


def _vozovky(pilot, linie, domy, teren, mosty):
    """Osy pro auta v místních souřadnicích, každá rozdělená na část na zemi a část na mostě."""
    osy = []
    for l in linie:
        if not vozovky.pro_auta(l):
            continue
        cara = l["geometrie"]
        s, b, smer = vozovky._body_podel(cara, 1.0)
        most = vozovky.vyska_na_moste(mosty, b, smer, cislo=l["cislo_cary"])
        nad_zemi = most - vozovky.vyska_site(pilot, teren, *b.T)
        na_zemi = [mistni(pilot, k) for k in _useky(cara, ~(nad_zemi > 0.3), s)]
        na_moste = [mistni(pilot, k) for k in _useky(cara, np.isfinite(most), s)]
        osy.append(dict(cara=mistni(pilot, cara), na_zemi=na_zemi, na_moste=na_moste, sirka=l["sirka"], nazev=l["nazev"],
                        kostky=l["nazev"].startswith("náměstí"), hlavni=l["druh"] == "silnice", smer=l.get("smer", 0), cislo_cary=l["cislo_cary"]))
    return osy


def _mostovky(pilot, teren, mosty):
    """[(osa mostu, mostovka, její část, která je výš než zem)] v místních souřadnicích."""
    vysledek = []
    for m in mosty:
        s, b, smer = vozovky._body_podel(m.osa, 1.0)
        vys = vozovky.vyska_na_moste([m], b, smer) - vozovky.vyska_site(pilot, teren, *b.T)
        deska = mistni(pilot, m.deska)
        vysoko = unary_union([mistni(pilot, k).buffer(40, cap_style="flat") for k in _useky(m.osa, vys > 0.3, s)] or [Polygon()])
        vysledek.append((mistni(pilot, m.osa), deska, vysoko.intersection(deska)))
    return vysledek


def uzly(osy):
    """Místa, kde se potkávají aspoň tři ramena, a slepé konce."""
    konce = np.array([b for o in osy for b in (o["cara"].coords[0], o["cara"].coords[-1])])
    skupiny = {}
    for i, b in enumerate(np.round(konce / 0.6).astype(int)):
        skupiny.setdefault(tuple(b), []).append(i)
    # konec jedné ulice může ležet uprostřed jiné, ta se počítá jako dvě ramena
    cary = shapely.STRtree([o["cara"] for o in osy])
    krizovatky, slepe = [], []
    for clenove in skupiny.values():
        b = konce[clenove].mean(0)
        ramen = 0
        for j in cary.query(Point(b).buffer(0.8), predicate="intersects"):
            g = osy[j]["cara"]
            t = g.project(Point(b))
            ramen += (t > 1.0) + (t < g.length - 1.0)
        (krizovatky if ramen >= 3 else slepe if ramen <= 1 else []).append(b)
    return np.array(krizovatky).reshape(-1, 2), np.array(slepe).reshape(-1, 2)


# ---------------------------------------------------------------- letecký snímek

def _snimek(pilot, ortofoto, budovy_, n):
    """Druh povrchu a barva podle snímku. Pod střechami se vezme nejbližší viditelná zem."""
    foto = np.asarray(Image.open(ortofoto).convert("RGB").resize((n, n), Image.BOX)).astype(float)
    t = from_origin(-pilot.velikost_m / 2, pilot.velikost_m / 2, KROK, KROK)
    zakryto = rasterio.features.rasterize([(shapely.transform(b.buffer(1.0), lambda q: q * [1, -1]), 1) for b in budovy_], (n, n), transform=t) > 0
    _, (r, s) = distance_transform_edt(zakryto, return_indices=True)
    foto = foto[r, s]
    hladka = np.dstack([gaussian_filter(foto[..., k], 1.6) for k in range(3)])
    cerv, zel, mod = hladka[..., 0], hladka[..., 1], hladka[..., 2]
    jas = hladka.mean(2)
    druh = np.zeros((n, n), np.uint8)                          # 0 = dvůr, 1 = tráva, 2 = štěrk a písek
    druh[(jas > 150) & (cerv - mod > 14)] = 2
    druh[cerv - mod > 45] = 2                                  # antuka
    druh[zel - (cerv + mod) / 2 > 5.5] = 1
    druh[(jas < 58) & (zel - cerv > 3)] = 1                    # stín stromů
    for hodnota in (1, 2):                                     # osamělé tečky pryč, okraje zakulatit
        maska = gaussian_filter((druh == hodnota).astype(float), 2.4) > 0.5
        druh[(druh == hodnota) & ~maska] = 0
        druh[maska] = hodnota
    return druh, hladka


def _na_plochy(druh, hodnota, pilot, nejmene):
    t = from_origin(-pilot.velikost_m / 2, pilot.velikost_m / 2, KROK, KROK)
    maska = druh == hodnota
    tvary = [Polygon(g["coordinates"][0], g["coordinates"][1:]) for g, _ in rasterio.features.shapes(maska.astype("uint8"), mask=maska, transform=t)]
    tvary = [g for g in tvary if g.area > nejmene]
    g = shapely.transform(unary_union(tvary), lambda q: q * [1, -1]).simplify(0.8).buffer(0)
    g = _otevri(g, 1.5).simplify(0.2)
    return unary_union([Polygon(c.exterior, [d for d in c.interiors if Polygon(d).area > nejmene]) for c in _plochy(g, nejmene)])


def _barva(hladka, g, pilot):
    n, pul = hladka.shape[0], pilot.velikost_m / 2
    s0, r0, s1, r1 = (int(np.clip((v + pul) / KROK, 0, n - 1)) for v in g.bounds)
    m = rasterio.features.rasterize([(shapely.transform(g, lambda q: q * [1, -1]), 1)], (r1 - r0 + 1, s1 - s0 + 1),
                                    transform=from_origin(s0 * KROK - pul, pul - r0 * KROK, KROK, KROK)) > 0
    return np.median(hladka[r0:r1 + 1, s0:s1 + 1][m], 0) if m.any() else np.array([150.0, 142, 128])


# ---------------------------------------------------------------- vše dohromady

def _rozdej_drobky(vysledek, nejmene=12.0, sirka=0.6):
    """Zbylé úzké a malé kousky dvora připadnou sousedovi, se kterým mají nejdelší společnou hranu."""
    kusy = _plochy(vysledek["dvur"])
    male = [g for g in kusy if g.area < nejmene or g.buffer(-sirka).is_empty]
    sousedi = [(d, g) for d, p in vysledek.items() if d not in ("dvur", "voda", "vozovka", "vozovka_kostky") for g in _plochy(p)]
    strom = shapely.STRtree([g for _, g in sousedi])
    prideleno = {}
    for g, blizko in zip(male, [strom.query(g, predicate="intersects") for g in male]):
        nej = max(blizko, key=lambda j: shapely.intersection(g.boundary, sousedi[j][1].boundary).length, default=None)
        if nej is not None:
            prideleno.setdefault(sousedi[nej][0], []).append(g)
    if male:
        for d, casti in prideleno.items():
            vysledek[d] = _jen_plochy(_na_siti(shapely.union, vysledek[d], unary_union(casti)))
        pridelene = {id(g) for casti in prideleno.values() for g in casti}
        vysledek["dvur"] = shapely.MultiPolygon([g for g in kusy if id(g) not in pridelene])


def pudorys(o, pilot):
    casti = [Polygon(o.body[z:z + k, :2]).buffer(0) for z, k, _, stena in o.kusy if not stena]
    return mistni(pilot, unary_union(casti))


def pudorysy(pilot, budovy):
    return [c for o in budovy for c in _plochy(pudorys(o, pilot))]


def uhel_dlazby(druh, g, smer_namesti=0.0):
    """Natočení dlažby: podle delší strany plochy, na náměstí podle náměstí."""
    if druh in ("namesti", "vozovka_kostky"):
        return smer_namesti
    if druh.startswith(("chodnik", "cesta_dlazba", "tramvaj")) and g.area > 20:
        r = np.asarray(g.minimum_rotated_rectangle.exterior.coords)
        h = max(r[1] - r[0], r[2] - r[1], key=lambda v: np.hypot(*v))
        return float(np.arctan2(h[1], h[0]))
    return 0.0


def _odhadni_vozovky(pilot, osy, slepe, casti, skutecna, neni, za_carou, snimek, zelen_zabaged, foto_trava, dum, ctverec):
    """Vozovky podle os, čar a leteckého snímku. Vrátí (vozovka, asfalt se značením tam, kde mapa silnici nemá)."""
    pul = pilot.velikost_m / 2
    silnice = unary_union(casti[False] + casti[True]).difference(neni.difference(skutecna))
    # Slepý konec ulice je rovný, ne půlkruhový, a obrubník má až kousek za koncem osy.
    for b in slepe:
        if max(abs(b)) > pul - 1:
            continue
        o = min(osy, key=lambda o: o["cara"].distance(Point(b)))
        c = np.asarray(o["cara"].coords)
        a, z = (c[0], c[1]) if np.hypot(*(c[0] - b)) < np.hypot(*(c[-1] - b)) else (c[-1], c[-2])
        v = (a - z) / max(np.hypot(*(a - z)), 1e-9) * (o["sirka"] / 2 + 1)
        q = np.array([-v[1], v[0]])
        a = a + v / np.hypot(*v) * ZA_KONCEM
        silnice = silnice.difference(Polygon([a + q, a + q + v, a - q + v, a - q]))
    doplnek = _uzavri(silnice, 4.0).difference(silnice)                # zaoblené rohy křižovatek a mezery mezi souběžnými pruhy
    ostruvky = _otevri(doplnek.intersection(unary_union([zelen_zabaged, foto_trava])), 0.7)
    silnice = _uzavri(unary_union([silnice, doplnek.difference(ostruvky)]), 0.4)
    # Hlavní silnice sahá až k trávníku, jehož okraj ZABAGED měří. Odhad šířky by mezi nimi nechal zbytečný proužek.
    u_hlavni = unary_union([k.buffer(o["sirka"] / 2) for o in osy if o["hlavni"] for k in o["na_zemi"]] or [Polygon()])
    k_trave = _uzavri(unary_union([u_hlavni, zelen_zabaged]), 2.2).difference(zelen_zabaged).intersection(u_hlavni.buffer(4.4))
    silnice = unary_union([silnice, k_trave])
    jadro = unary_union([k.buffer(PRUJEZD, cap_style="square") for o in osy for k in o["na_zemi"]])
    odhad = unary_union([_otevri(silnice.difference(dum.buffer(NEJMIN_CHODNIK, join_style="mitre")).difference(neni.difference(skutecna)), 0.8), jadro])
    skutecna = _plochy(skutecna.difference(dum.buffer(U_DOMU, join_style="mitre")))
    ve_dvore = unary_union([g for g in skutecna if not g.intersects(odhad)])                 # značení na vjezdu nebo na nádraží, kde mapa silnici nemá: jen asfalt
    skutecna = unary_union([g for g in skutecna if g.intersects(odhad)])
    silnice = _uzavri(unary_union([odhad, skutecna]), 1.2)
    za_carou = _uzavri(za_carou, 2.5)                                  # celý ostrůvek, ne jen proužky podél jeho krajů
    for kout in _plochy(_uzavri(silnice, 5.0).difference(unary_union([silnice, neni, dum.buffer(NEJMIN_CHODNIK)])), 0.5):       # roh křižovatky, kde je na snímku asfalt
        asfalt, videt = snimek.podil(kout)
        zarez = kout.area < ZAREZ and (videt < 0.35 or asfalt > 0.5) and kout.buffer(-1.5).is_empty      # kousek, kde je krajní čára přerušená
        if asfalt > 0.7 and videt > 0.35 or zarez:
            silnice = unary_union([silnice, *(g.buffer(0.05) for g in _plochy(_otevri(kout.difference(za_carou), 0.4), 0.5) if g.distance(silnice) < 0.15)])      # za krajní čárou je ostrůvek
    rucne = unary_union([Polygon(o["obvod"]) for o in pilot.ostruvky] or [Polygon()])
    dopsane = [Polygon(o["obvod"]) for o in pilot.povrchy if o["povrch"] == "vozovka"]
    silnice = unary_union([_otevri(silnice, 0.8), jadro, *dopsane]).difference(rucne).intersection(ctverec)
    ostrov = lambda d: d.area > 30 or d.area > NEJMIN_OSTRUVEK and (lambda asfalt, videt: asfalt < 0.3 and videt > 0.6)(*snimek.podil(d))      # malá díra se zalije, jen když na snímku není zřetelně tráva nebo dlažba
    silnice = unary_union([Polygon(c.exterior, [d for d in c.interiors if ostrov(Polygon(d))]) for c in _plochy(silnice, 6)]).difference(rucne).simplify(0.03)
    return silnice if _plochy(silnice) else shapely.MultiPolygon(), ve_dvore              # čtverec bez ulic


# ---------------------------------------------------------------- podle technické mapy

def _zarostle(vozovky, osy, foto_trava):
    """Technická mapa má na okraji města jako vozovku i kus lesa nebo louky. Co je širší než 16 m, nevede tudy ulice a na snímku je souvisle
    zelené, vozovka není. Užší pruhy zůstanou: můžou to být cesty schované pod stromy nebo silnice, které jsou novější než snímek."""
    daleko = vozovky.difference(unary_union([o["cara"] for o in osy] or [Polygon()]).buffer(OD_ULICE))
    return unary_union(_plochy(_otevri(_uzavri(foto_trava, 2.5).intersection(daleko), 8.0), 300))


def _vozovky_z_mapy(tm, spolecne, osy, dum, ctverec, foto_trava):
    """Vozovky, po kterých vede osa nějaké ulice, plochy ve stejné výšce, přes které se jen projíždí, pruh pro auta přes ně, a vozovky bez ulice.

    `spolecne`: po kterých plochách vede ulice, rozhodnuté pro celé město (osy.s_ulici). Platí pro to, co přesahuje do sousedního čtverce."""
    nic, hrana = Polygon(), shapely.box(*np.array([-1, -1, 1, 1]) * CTVEREC_M / 2).boundary
    na_zemi = [k for o in osy for k in o["na_zemi"]]
    cary = shapely.STRtree(na_zemi)
    vede = lambda g, metru: len(j := cary.query(g, predicate="intersects")) and sum(cary.geometries[i].intersection(g).length for i in j) > metru      # noqa: E731
    na_hrane = {d: hrana.intersection(g) for d, g in spolecne.items()}
    s_ulici_je = lambda g, d, metru: na_hrane[d].intersection(g).length > 0.05 if hrana.intersection(g).length > 0.05 else vede(g, metru)      # noqa: E731
    koleje_v_ulici = _jen_plochy(spolecne["tramvaj"])                                                   # tramvaj a auta mají jeden pás
    prujezdne = unary_union([g for g in _plochy(tm.get("dvur", nic)) if s_ulici_je(g, "dvur", 5)])
    hranice = _uzavri(unary_union([tm.get("vozovka", nic), koleje_v_ulici]), 0.15)
    s_ulici, bez_ulice = [], []
    for g in _plochy(hranice, 1.0):
        (s_ulici if s_ulici_je(g, "vozovka", 2) else bez_ulice).append(g)
    zarostle = _zarostle(unary_union(s_ulici), osy, foto_trava)
    s_ulici = [_jen_plochy(unary_union(s_ulici).difference(zarostle), 30)] if not zarostle.is_empty else s_ulici
    ploche = unary_union([*s_ulici, prujezdne, tm.get("parkoviste", nic)])
    volna = ploche.buffer(0.5)
    odhad = [c.buffer(o["sirka"] / 2, cap_style="flat") for o in osy for k in o["na_zemi"] for c in shapely.get_parts(k.difference(volna)) if c.length > 6]
    jadro = unary_union([k.buffer(PRUJEZD, cap_style="square") for k in na_zemi]).difference(unary_union([prujezdne, tm.get("parkoviste", nic)]))
    silnice = unary_union([_otevri(unary_union([*s_ulici, *odhad]).difference(dum.buffer(0.3, join_style="mitre")), 0.4), _otevri(jadro, 0.5)])
    silnice = unary_union([Polygon(c.exterior, [d for d in c.interiors if Polygon(d).area > 1.0]) for c in _plochy(_uzavri(silnice, 0.3), 4)])
    silnice = _jen_plochy(silnice.intersection(ctverec).simplify(0.03))
    # Co z pruhu pro auta není vozovka, je sjízdná plocha: i úzký proužek mezi vozovkou a parkovištěm, který by jinak zarostl trávou.
    sjizdne = unary_union([k.buffer(PRUJEZD, cap_style="square") for k in na_zemi]).difference(unary_union([silnice, dum]))
    return silnice, prujezdne, _otevri(sjizdne, 0.3), unary_union(bez_ulice), koleje_v_ulici, zarostle.difference(silnice)


def _styky(plocha, silnice, nejkratsi=1.5, nejdelsi=30.0):
    """Místa, kde se plocha dotýká vozovky: tudy se na ni vjíždí a obrubník je snížený."""
    if plocha.is_empty:
        return []
    mista = []
    for c in shapely.get_parts(shapely.line_merge(shapely.multilinestrings([k for k in shapely.get_parts(silnice.boundary.intersection(plocha.buffer(0.2))) if k.geom_type == "LineString"]))):
        if nejkratsi < c.length < nejdelsi:
            n = max(int(np.ceil(c.length / 3.0)), 1)
            r = c.length / n / 2 + 0.3
            mista += [(*c.interpolate((i + 0.5) / n, normalized=True).coords[0], r) for i in range(n)]
    return mista


def _vrstvy_z_mapy(tm, silnice, prujezdne, sjizdne, bez_ulice, koleje_v_ulici, hladina, m, dum, cesty, foto_trava, foto_sterk, zelen_zabaged, stani_u_silnice, stani_ve_dvore, sterkova, asfaltova, tramvaj, rucne, ve_dvore, stred, ctverec):
    """Totéž pořadí vrstev jako u odhadu, jen se skutečnými plochami. Vrátí i místa, kde je obrubník snížený."""
    t = lambda *d: unary_union([tm[x] for x in d if x in tm] or [Polygon()])                             # noqa: E731
    chodniky = t("chodnik", "najezd")
    ostruvky = _plochy(t("ostruvek"))
    travnate = [g.intersection(foto_trava).area > 0.5 * g.area for g in ostruvky]
    chodniky = unary_union([chodniky, *(g for g, tr in zip(ostruvky, travnate) if not tr)])
    zelen = unary_union([t("zelen"), *(g for g, tr in zip(ostruvky, travnate) if tr)])
    pevne = unary_union([silnice, chodniky, t("parkoviste", "dvur", "zpevneni")])
    dvory = unary_union([t("dvur", "zpevneni", "pridruzena", "hriste"), bez_ulice]).difference(prujezdne)
    znamo = unary_union([pevne, zelen, dvory])
    koleje = _otevri(t("tramvaj").difference(koleje_v_ulici), 0.1)
    blizko_cest = pevne.buffer(2.0)
    vrstvy = [("voda", _jen_plochy(_otevri(hladina.difference(pevne), 0.6), 20)), ("vozovka", silnice), *rucne, ("dvur", ve_dvore.difference(chodniky)),
              ("parkoviste", asfaltova), ("parkoviste", sjizdne), ("sterk", sterkova), ("parkoviste", prujezdne),
              ("parkoviste", _otevri(stani_u_silnice.difference(pevne), 0.5)), ("tramvaj", unary_union([koleje, _otevri(tramvaj.difference(znamo), 0.5)])),
              *((d, g.intersection(k)) for g in [chodniky] for d, k in (("chodnik_centrum", stred), ("chodnik", ctverec))),
              ("kolejiste", unary_union([t("kolejiste"), m["kolejiste"].difference(znamo)])), ("dvur", stani_ve_dvore.difference(zelen))]
    vrstvy += [(d, _otevri(unary_union(c).difference(blizko_cest), 0.4)) for d, c in cesty.items() if c]
    vrstvy += [("trava", foto_trava.intersection(dvory)), ("sterk", foto_sterk.intersection(unary_union([dvory, zelen]))), ("trava", zelen.difference(dum)), ("dvur", dvory), ("sterk", m["voda"]),
               ("trava", zelen_zabaged.difference(dum)), ("trava", foto_trava), ("sterk", foto_sterk), ("dvur", ctverec)]
    snizene = _styky(t("najezd"), silnice) + _styky(dvory, silnice)
    return vrstvy, snizene


# ---------------------------------------------------------------- vše dohromady

def urci(pilot, teren, budovy, linie, plochy, mosty, ortofoto, bod_namesti=(), rovna_voda=None, tm=None, s_ulici=None):
    """`tm`: plochy z technické mapy, `s_ulici`: po kterých z nich vede ulice (osy.s_ulici). Bez nich se vozovky a chodníky odhadují ze značení, ze snímku a z typu ulice."""
    pul = pilot.velikost_m / 2
    ctverec = shapely.box(-pul, -pul, pul, pul)
    domy = pudorysy(pilot, budovy)
    dum = unary_union(domy)
    m = {d: unary_union([mistni(pilot, p["geometrie"]) for p in plochy if p["druh"] == d]).buffer(0) for d in
         ("voda", "zelen", "trava", "sad", "les", "parkoviste", "kolejiste")}
    zelen_zabaged = unary_union([m[d] for d in ("zelen", "trava", "sad", "les")])
    n = int(pilot.velikost_m / KROK)
    druh, hladka = _snimek(pilot, ortofoto, domy, n)
    hladina = m["voda"]
    if rovna_voda is not None:
        k = n // rovna_voda.shape[0]
        jemna = np.kron(rovna_voda, np.ones((k, k)))
        hladina = hladina.intersection(_na_plochy((gaussian_filter(jemna, 2.5) > 0.5).astype(np.uint8), 1, pilot, 60))
    foto_trava, foto_sterk = _na_plochy(druh, 1, pilot, 25), _na_plochy(druh, 2, pilot, 40)

    # --- vozovky na zemi a na mostech
    osy = _vozovky(pilot, linie, domy, teren, mosty)
    krizovatky, slepe = uzly(osy)
    body_uzlu = shapely.MultiPoint(krizovatky)
    parkovani, casti = [], {False: [], True: []}
    for o in osy:
        r = o["sirka"] / 2
        casti[o["kostky"]] += [k.buffer(r, cap_style="round", quad_segs=6) for k in o["na_zemi"]]
        if not o["hlavni"] and not tm:
            for osa, strana in _parkovaci_pruhy(o["cara"], o["sirka"], body_uzlu, domy):
                pruh = osa.buffer(strana * PARKOVACI_PRUH, single_sided=True, join_style="mitre")
                if pruh.geom_type == "Polygon" and not pruh.intersects(unary_union([x.deska for x in mosty] or [Point(1e6, 1e6)])):
                    casti[o["kostky"]].append(pruh)
                    parkovani.append((osa, strana, o["kostky"]))
    rady = stani.rady(pilot, vodorovne.nacti(pilot), [o["cara"] for o in osy], domy)
    s_carami = stani.plocha([r for r in rady if r.cary])
    skutecna, skutecna_na_mostech, neni, za_carou, snimek = sirky.vozovka(pilot, domy, _mostovky(pilot, teren, mosty), rady, osy)
    if tm:
        silnice, prujezdne, sjizdne, bez_ulice, koleje_v_ulici, zarostle = _vozovky_z_mapy(tm, s_ulici, osy, dum, ctverec, foto_trava)
        zelen_zabaged = unary_union([zelen_zabaged, zarostle])
        ve_dvore = unary_union([g for g in _plochy(skutecna.difference(dum.buffer(U_DOMU, join_style="mitre"))) if not g.intersects(silnice)]).difference(unary_union([prujezdne, sjizdne]))
        bod_namesti, prokazana = (), silnice
    else:
        silnice, ve_dvore = _odhadni_vozovky(pilot, osy, slepe, casti, skutecna, neni, za_carou, snimek, zelen_zabaged, foto_trava, dum, ctverec)
        prokazana = skutecna.intersection(silnice)
    # --- náměstí: plocha uzavřená osami ulic kolem bodu, kterým ho ZABAGED označuje
    namesti, smer_namesti = Polygon(), 0.0
    bloky = list(polygonize(unary_union([o["cara"] for o in osy])))
    for b in bod_namesti:
        for g in bloky:
            if g.contains(Point(b)) and g.area < 45000 and g.intersection(dum).area < 0.35 * g.area:
                namesti = namesti.union(g)
                r = np.asarray(g.minimum_rotated_rectangle.exterior.coords)
                hrana = r[1] - r[0]
                smer_namesti = float(np.arctan2(hrana[1], hrana[0]))
    na_kostkach = unary_union([o["cara"].buffer(o["sirka"] / 2 + PARKOVACI_PRUH + 1.5) for o in osy if o["kostky"]] or [Polygon()])
    kostky = _otevri(silnice.intersection(na_kostkach), 0.5) if not namesti.is_empty else Polygon()
    na_ostatnich = unary_union([o["cara"].buffer(o["sirka"] / 2 + 0.5, cap_style="flat") for o in osy if not o["kostky"]])
    kostky = kostky.difference(na_ostatnich.difference(namesti.buffer(3)))

    # --- cesty pro pěší podle povrchu
    cesty, snizene = {"cesta_asfalt": [], "cesta_dlazba": [], "mlat": []}, []
    for l in linie:
        klic = l["podtyp"] if l["podtyp"] in SIRKA_CEST else l["druh"]
        if klic not in SIRKA_CEST:
            continue
        g, p = mistni(pilot, l["geometrie"]), l.get("povrch", "")
        cesty["cesta_dlazba" if "dlažba" in p else "mlat" if "štěrk" in p or (l["druh"] == "pesina" and "asfalt" not in p) else "cesta_asfalt"].append(
            g.buffer(SIRKA_CEST[klic] / 2, quad_segs=4))
        for b in getattr(g.intersection(silnice.boundary), "geoms", [g.intersection(silnice.boundary)]):
            if b.geom_type == "Point":
                snizene.append((b.x, b.y, SIRKA_CEST[klic] / 2 + 0.6))
    tramvaj = unary_union([mistni(pilot, l["geometrie"]).buffer(1.8 if l["jedna_kolej"] else 3.4, cap_style="flat") for l in linie if l["druh"] == "tramvaj"] or [Polygon()])
    for l in linie:
        if l["druh"] == "tramvaj":
            r = mistni(pilot, l["geometrie"]).intersection(silnice.boundary)
            snizene += [(b.x, b.y, 4.2) for b in getattr(r, "geoms", [r]) if b.geom_type == "Point"]

    # --- vyznačená stání podle dat města: u silnice jsou ve stejné výšce jako ona, řady uvnitř dvorů mají jen asfalt
    parkoviste = _otevri(tm.get("parkoviste", Polygon()) if tm else m["parkoviste"], 0.5)
    stani_u_silnice, stani_ve_dvore = stani.povrchy(rady, unary_union([silnice, namesti]), parkoviste, domy)

    # --- chodníky: pás podél vozovky a všechno mezi vozovkou a domem, když je to úzké. Kde je u vozovky stání, vede chodník za ním.
    sirsi = unary_union([silnice, stani_u_silnice])
    u_domu = _uzavri(unary_union([sirsi, dum]), 3.6).intersection(sirsi.buffer(9))
    podel = sirsi.buffer(CHODNIK, quad_segs=6)
    zelen_zabaged = _uzavri(unary_union([silnice, zelen_zabaged]), 0.8).difference(silnice)       # mezi trávou a obrubníkem nezbyde proužek
    foto_trava_ = _uzavri(unary_union([silnice, foto_trava]), 0.8).difference(silnice)
    piskove = foto_sterk.buffer(2)
    svetla = [g.intersection(piskove).area > 0.45 * g.area for g in _plochy(parkoviste)]
    sterkova = [s and not g.intersects(s_carami) for g, s in zip(_plochy(parkoviste), svetla)]       # na štěrk se čáry nemalují, je to světlý beton
    svetla = unary_union([g for g, s, j in zip(_plochy(parkoviste), svetla, sterkova) if s and not j])
    parkoviste_asfalt, parkoviste_sterk = (unary_union([g for g, s in zip(_plochy(parkoviste), sterkova) if s == j]) for j in (False, True))
    hlavni = unary_union([o["cara"].buffer(o["sirka"] / 2 + 6) for o in osy if o["hlavni"]])
    stred = Point(pilot.start_x, pilot.start_y).buffer(STRED_MESTA)

    rucne = [(zvlast["povrch"], Polygon(zvlast["obvod"])) for zvlast in pilot.povrchy]
    if tm:
        vrstvy, dalsi = _vrstvy_z_mapy(tm, silnice, prujezdne, sjizdne, bez_ulice, koleje_v_ulici, hladina, m, dum, cesty, foto_trava, foto_sterk, zelen_zabaged, stani_u_silnice, stani_ve_dvore,
                                       parkoviste_sterk, parkoviste_asfalt, tramvaj, rucne, ve_dvore, stred, ctverec)
        snizene += dalsi
        svetla = unary_union([svetla, prujezdne, sjizdne.intersection(parkoviste_sterk)])
        rady = rady + stani.z_mapy(parkoviste_asfalt, silnice, rady, domy)
    else:
        vrstvy = [("voda", _jen_plochy(_otevri(hladina.difference(silnice), 0.6), 20)),
                  ("vozovka_kostky", kostky), ("vozovka", silnice),
                  ("namesti", namesti),
                  ("dvur", ve_dvore), ("tramvaj", tramvaj),
                  ("parkoviste", stani_u_silnice), ("dvur", stani_ve_dvore),
                  ("parkoviste", parkoviste_asfalt.difference(foto_trava_)),
                  ("sterk", parkoviste_sterk.difference(foto_trava_)),
                  ("kolejiste", m["kolejiste"]),
                  ("sterk", m["voda"])]                                      # co z řeky vyčnívá, je kamenitý břeh
        vrstvy += [(d, unary_union(c)) for d, c in cesty.items()]
        vrstvy += rucne
        vrstvy += [("sterk", foto_sterk.intersection(zelen_zabaged).difference(u_domu)),       # vyšlapaná a písková místa v parku
                   ("trava", zelen_zabaged.difference(dum)),
                   ("trava", foto_trava_.intersection(hlavni)),
                   ("chodnik_centrum", u_domu.intersection(stred)), ("chodnik", u_domu),
                   ("trava", foto_trava_),
                   ("chodnik_centrum", podel.intersection(stred)), ("chodnik", podel.difference(m["voda"])),
                   ("sterk", foto_sterk), ("dvur", ctverec)]
    vysledek, hotovo = {}, Polygon()
    for d, g in vrstvy:
        g = _jen_plochy(_na_siti(shapely.intersection, _zaokrouhli(g.buffer(0)), ctverec))
        zbytek = _na_siti(shapely.difference, g, hotovo)
        if d not in ("vozovka", "vozovka_kostky", "voda", "dvur"):
            r = 0.4 if d in ("trava", "sterk") else 0.12
            zbytek = _zaokrouhli(zbytek.buffer(-r, join_style="mitre").buffer(r, join_style="mitre").simplify(0.03))      # vlasové proužky připadnou další vrstvě
            zbytek = _na_siti(shapely.difference, _na_siti(shapely.intersection, zbytek, ctverec), hotovo)
        zbytek = _jen_plochy(zbytek, 0.0 if d == "dvur" else 0.3)
        vysledek[d] = _jen_plochy(_na_siti(shapely.union, vysledek.get(d, Polygon()), zbytek))
        hotovo = _jen_plochy(_na_siti(shapely.union, hotovo, zbytek))
    _rozdej_drobky(vysledek)

    # --- barva z leteckého snímku pro místa, kde je povrch poznat jen z něj
    barvy = {d: [(g, _barva(hladka, g, pilot)) for g in _plochy(vysledek.get(d, Polygon()), 30)] for d in ("sterk", "dvur")}
    barvy["parkoviste"] = [(g, _barva(hladka, g, pilot)) for g in _plochy(vysledek.get("parkoviste", Polygon()), 30) if g.intersection(svetla).area > 0.5 * g.area]

    kusy = []
    for d, p in vysledek.items():
        for g in _plochy(p):
            b = next((b for q, b in barvy.get(d, ()) if q.equals(g)), None)
            kusy.append((d, g, b, uhel_dlazby(d, g, smer_namesti)))

    na_mostech = []
    centrum = np.array([-1, -1, 1, 1]) * CTVEREC_M / 2 - np.tile(pilot.posun, 2)
    for most, prokazana in zip(mosty, skutecna_na_mostech):
        deska = mistni(pilot, most.deska)
        g = unary_union([k.buffer(o["sirka"] / 2, cap_style="flat") for o in osy for k in o["na_moste"] if k.intersection(deska).length > 2] or [Polygon()])
        g = unary_union([g, prokazana]) if not g.is_empty else g
        if tm and not g.is_empty and not shapely.box(*centrum).intersects(deska):       # most, který zasahuje do centra, počítají všichni stejně
            skutecna = tm.get("vozovka_most", Polygon()).intersection(deska)
            delka = lambda q: sum(k.intersection(q).length for o in osy for k in o["na_moste"])      # noqa: E731
            if delka(skutecna) > 0.7 * delka(deska):
                g = unary_union([skutecna, *(k.buffer(PRUJEZD, cap_style="flat").intersection(deska) for o in osy for k in o["na_moste"])])
        g = _jen_plochy(_uzavri(g, 0.4).intersection(deska.buffer(-0.6, join_style="mitre").union(unary_union([mistni(pilot, z.plocha) for z in most.zasypy] or [Polygon()]).buffer(1.5).intersection(deska))))
        if not g.is_empty:
            na_mostech.append((most, g))
    stani.posun_osy(osy, unary_union([vysledek[d] for d in ("vozovka", "vozovka_kostky", "parkoviste") if d in vysledek] + [g for _, g in na_mostech]), rady)
    prokazana = unary_union([prokazana, *(g for g in skutecna_na_mostech)])
    return Plochy(vysledek, na_mostech, osy, parkovani, snizene, barvy, smer_namesti, rady, prokazana, ve_dvore.intersection(vysledek["dvur"]), kusy)
