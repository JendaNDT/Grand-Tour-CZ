"""Skutečné šířky vozovek: z vodorovného značení (otevřená data Plzně) a z leteckého snímku ČÚZK.

ZABAGED zná jen osu ulice. Kde město vede dělicí a krajní čáry, je mezi nimi vozovka a obrubník je kousek za krajní čárou.
Snímek k tomu říká, jestli je mezi dvěma čarami opravdu asfalt a kde za krajní čárou začíná trávník nebo chodník. Měření platí, jen když
se na něm shodne většina míst v okolí. Dál vozovku dokazují přechody, stopčáry, šipky a vyznačená stání, před kterými se musí dát projet.
Kde není nic z toho, zůstává odhad podle typu ulice: jen ze snímku by šlo změřit asi 16 % délky krajů, jinde vadí stín, stromy,
zaparkovaná auta a chodníky ve stejné barvě jako vozovka.
Souřadnice jsou místní metry: x = východ, y = jih.
"""
import numpy as np
import rasterio
import rasterio.features
import shapely
from affine import Affine
from PIL import Image
from scipy.ndimage import gaussian_filter1d, map_coordinates, percentile_filter
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

from . import teren as T, vodorovne
from .souradnice import utm_na_jtsk

KROK = 0.25                              # metrů na políčko mapy povrchů; snímek má bod asi po 31 cm
NEZNAMO, ASFALT, JINE = 0, 1, 2          # co je na políčku: nepozná se (stín, auto, strom, bílá čára), asfalt, tráva nebo chodník
PRUH = (2.2, 8.5)                        # nejmenší a největší vzdálenost dvou podélných čar, mezi kterými se hledá vozovka
JISTY_PRUH = 6.5                         # mezi vzdálenějšími čarami je vozovka, jen když je tam na snímku asfalt
NEJUZSI_PRUH = 2.75                      # vedle dělicí čáry je vždycky aspoň takhle široký pruh
ZA_KRAJNI = (0.45, 0.9)                  # obrubník za krajní čárou: běžně a nejdál
ZA_KRAJEM = 2.5                          # tak široký proužek za krajem změřeným na snímku určitě není vozovka
PRED_STANIM = (5.5, 3.4)                 # vozovka před řadou stání: na dvě auta, nebo aspoň na jedno
U_STANI = 4.0                            # tak blízko řady vede osa ulice, ze které se na stání zajíždí
PUL_PRUHU = 1.45                         # šipka leží uprostřed pruhu, kolem ní je aspoň tolik vozovky
SHODA = 0.35                             # o kolik se smějí lišit sousední měření
DELICI, KRAJNI = ("V1a", "V1b", "V2a", "V2b"), ("V4",)


class Snimek:
    """Mapa povrchů z původního leteckého snímku: asfalt je šedý a stejně světlý, tráva zelená, chodník a dlažba teplejší nebo světlejší."""

    def __init__(self, pilot, zakryto=()):
        self.pul = pilot.velikost_m / 2
        cil, b = T.stahni_ortofoto(pilot)
        obr = np.asarray(Image.open(cil).convert("RGB")).astype("float32")
        t = rasterio.transform.from_bounds(*b, obr.shape[1], obr.shape[0])
        n = int(pilot.velikost_m / KROK)
        uzly = np.arange(0, pilot.velikost_m + 8, 8.0) - self.pul                    # převod souřadnic po 8 m, mezi tím se dopočítá
        gx, gy = np.meshgrid(uzly, uzly)
        s, r = ~t * tuple(np.asarray(v) for v in utm_na_jtsk(*pilot.z_mistnich(gx.ravel(), gy.ravel())))
        m = (np.arange(n) + 0.5) * KROK / 8
        kde = np.meshgrid(m, m, indexing="ij")
        s, r = (map_coordinates(np.asarray(v).reshape(gx.shape), kde, order=1) - 0.5 for v in (s, r))
        self.barvy = np.stack([map_coordinates(obr[..., k], [r, s], order=1, mode="nearest") for k in range(3)], -1)
        cerv, zel, mod = np.moveaxis(self.barvy, -1, 0)
        jas, zelen, teplo = self.barvy.mean(-1), zel - (cerv + mod) / 2, cerv - mod
        self.druh = np.zeros((n, n), np.uint8)
        self.druh[(jas > 104) & (jas < 166) & (np.abs(teplo - 1) < 6) & (zelen < 5.5)] = ASFALT
        self.druh[(jas > 62) & ((teplo > 10) | (zelen > 8) & (teplo > -12))] = JINE
        if len(zakryto):
            self.druh[rasterio.features.rasterize([(g, 1) for g in zakryto], (n, n), transform=Affine(KROK, 0, -self.pul, 0, KROK, -self.pul)) > 0] = NEZNAMO

    def podil(self, g):
        """Jaká část plochy g je na snímku asfalt, počítáno z míst, kde se to pozná; druhé číslo je jejich podíl."""
        x0, y0, x1, y1 = g.bounds
        b = np.stack(np.meshgrid(np.arange(x0 + KROK / 2, x1, KROK), np.arange(y0 + KROK / 2, y1, KROK)), -1).reshape(-1, 2)
        d = self.v(b[shapely.contains_xy(g, *b.T)])
        znamo = max(int((d != NEZNAMO).sum()), 1)
        return float((d == ASFALT).sum() / znamo), znamo / max(len(d), 1)

    def v(self, b):
        """Druh povrchu v bodech, mimo mapu neznámo."""
        r, s = (np.floor((b[..., i] + self.pul) / KROK).astype(int) for i in (1, 0))
        ok = (r >= 0) & (s >= 0) & (r < len(self.druh)) & (s < len(self.druh))
        return np.where(ok, self.druh[np.clip(r, 0, len(self.druh) - 1), np.clip(s, 0, len(self.druh) - 1)], NEZNAMO)


def _podel(cara, krok=1.0):
    """Body na čáře, jednotkové normály (doprava ve směru čáry) a vzdálenosti."""
    s = np.linspace(0, cara.length, max(int(round(cara.length / krok)), 1) + 1)
    b, a, c = (shapely.get_coordinates(shapely.line_interpolate_point(cara, np.clip(s + d, 0, cara.length))) for d in (0, -0.6, 0.6))
    v = c - a
    v /= np.maximum(np.hypot(*v.T), 1e-9)[:, None]
    return s, b, np.column_stack([-v[:, 1], v[:, 0]])


def _kraj_na_snimku(druh, q, od=1.4):
    """Kde v každém průřezu končí asfalt. `druh`: (průřezy, vzdálenosti q). NaN, když to v něm není poznat."""
    kraj = np.full(len(druh), np.nan)
    jine = druh == JINE
    # hrana: aspoň 0,6 m něčeho jiného za sebou, a těsně před ní je asfalt
    n = int(round(0.6 / (q[1] - q[0])))
    rada = np.lib.stride_tricks.sliding_window_view(np.pad(jine, ((0, 0), (0, n - 1))), n, axis=1).mean(2) > 0.8
    rada &= jine & (q >= od)
    for i in np.nonzero(rada.any(1))[0]:
        k = rada[i].argmax()
        pred = druh[i, (q > q[k] - 1.3) & (q < q[k] - 0.1)]
        cestou = druh[i, (q > 0.3) & (q < q[k] - 0.1)]
        if (pred == ASFALT).mean() > 0.5 and (cestou == ASFALT).mean() > 0.55:
            kraj[i] = q[k]
    return kraj


def _shodne(kraj, okno=13, aspon=0.45):
    """Klouzavý medián měření. Platí, kde aspoň taková část okolních průřezů naměřila skoro totéž."""
    n, vysledek = okno // 2, np.full(len(kraj), np.nan)
    for i in range(len(kraj)):
        x = kraj[max(i - n, 0):i + n + 1]
        znam = x[np.isfinite(x)]
        if len(znam) >= max(aspon * len(x), 4):
            m = np.median(znam)
            if (np.abs(znam - m) < SHODA).sum() >= aspon * len(x):
                vysledek[i] = np.median(znam[np.abs(znam - m) < SHODA])
    return vysledek


# ---------------------------------------------------------------- vozovka mezi čarami

def _pasy(s, b, n, od, do):
    """Čtyřúhelníky mezi sousedními průřezy, které mají obě strany změřené a nemění se skokem. `od`, `do`: vzdálenosti na normále."""
    ok = np.isfinite(od) & np.isfinite(do)
    ok = ok[1:] & ok[:-1] & (np.abs(np.diff(np.nan_to_num(do))) < 1.2) & (np.abs(np.diff(np.nan_to_num(od))) < 1.2)
    a, z = b + n * np.nan_to_num(od)[:, None], b + n * np.nan_to_num(do)[:, None]
    g = shapely.polygons(np.stack([a[:-1], a[1:], z[1:], z[:-1]], 1)[ok])
    return [x for x in shapely.buffer(g, 0) if not x.is_empty]


def _dalsi_cara(strom, cary, i, b, n, v):
    """Nejbližší jiná souběžná čára na polopřímkách z bodů b ve směru n: (vzdálenost, je to dělicí čára?)."""
    paprsky = shapely.linestrings(np.stack([b + n * 0.4, b + n * PRUH[1]], 1))
    dal, delici = np.full(len(b), np.nan), np.zeros(len(b), bool)
    k, j = strom.query(paprsky, predicate="intersects")
    for x, y in zip(k, j):
        if y == i:
            continue
        for q in shapely.get_parts(paprsky[x].intersection(cary[y][0])):
            if q.geom_type != "Point" or q.is_empty:
                continue
            c = cary[y][0]
            t = c.project(q)
            u = np.array(c.interpolate(min(t + 0.5, c.length)).coords[0]) - np.array(c.interpolate(max(t - 0.5, 0)).coords[0])
            if abs(u @ v[x]) < 0.9 * np.hypot(*u):
                continue
            d = (np.array(q.coords[0]) - b[x]) @ n[x]
            if not dal[x] <= d:
                dal[x], delici[x] = d, cary[y][1]
    return dal, delici


def _vede_tudy(osy, b, n, dal):
    """Vede mezi čarou a její sousedkou osa některé ulice?"""
    tudy = np.zeros(len(b), bool)
    tudy[osy.query(shapely.linestrings(np.stack([b, b + n * np.where(np.isfinite(dal), dal, PRUH[1])[:, None]], 1)), predicate="intersects")[0]] = True
    return tudy


def podel_car(snimek, znaceni, osy):
    """Důkazy z podélných čar: [(čára, vozovka vedle ní, kde podle snímku vozovka není, co leží za krajní čárou)]."""
    osy = shapely.STRtree([o["cara"] for o in osy])
    cary = [(c, kod in DELICI) for kod in DELICI + KRAJNI for c in vodorovne.cary(znaceni, kod) if c.length > 1.5]
    strom, vysledek = shapely.STRtree([c for c, _ in cary]), []
    q = np.arange(0.0, PRUH[1] + 1.0, 0.125)
    for i, (c, delici) in enumerate(cary):
        s, b, n = _podel(c)
        v, nula, ano, ne, za_carou, strany = np.column_stack([n[:, 1], -n[:, 0]]), np.zeros(len(s)), [], [], [], []
        druhy = {z: snimek.v(b[:, None] + n[:, None] * z * q[None, :, None]) for z in (1, -1)}
        soused = {z: _dalsi_cara(strom, cary, i, b, n * z, v) for z in (1, -1)}
        tudy = {z: _vede_tudy(osy, b, n * z, soused[z][0]) for z in (1, -1)}
        blizka = {z: _shodne(_hned_za_carou(druhy[z], q)) for z in (1, -1)}      # kde za krajní čárou hned začíná tráva nebo chodník
        for z in (1, -1):
            druh, blizko = druhy[z], blizka[z]
            dal, sousedni = soused[z]
            je_soused = np.isfinite(dal)
            konec = np.maximum(np.where(je_soused, dal, 0), PRUH[0])
            uvnitr = (druh != NEZNAMO) & (q > 0.5) & (q < konec[:, None] - 0.3)
            asfalt = ((druh == ASFALT) & uvnitr).sum(1) / np.maximum(uvnitr.sum(1), 1)
            videt = uvnitr.sum(1) / np.maximum((konec - 0.8) / 0.125, 1)
            na_snimku = (percentile_filter(asfalt, 50, 9, mode="nearest") > 0.6) & (percentile_filter(videt, 50, 9, mode="nearest") > 0.3)
            kraj = _shodne(_kraj_na_snimku(druh, q, 0.6))
            do = np.where(je_soused & (dal > PRUH[0]) & (na_snimku | (delici | sousedni) & (dal < JISTY_PRUH)), dal, np.nan)      # vedle dělicí čáry je vozovka vždycky
            je_soused &= ~(dal > JISTY_PRUH) | na_snimku
            # I přerušovaná čára může být krajní, třeba přes ústí vedlejší ulice: hned za ní je tráva nebo chodník a před ní vozovka.
            krajni = ~je_soused & np.isfinite(blizko) & ~np.isfinite(blizka[-z]) if delici else np.ones(len(s), bool)
            volny = np.where(delici & krajni, np.nan, np.where(np.isfinite(kraj) & (kraj > 1.5), kraj, np.where(delici | np.isfinite(blizka[-z]), NEJUZSI_PRUH, np.nan)))
            do = np.where(~je_soused & (delici | na_snimku), volny, do)
            # Mezi dvěma krajními čarami neprochází osa žádné ulice, za čarou ano: je to ostrůvek, i když má na snímku barvu asfaltu.
            ostrov = np.isfinite(dal) & ~sousedni & ~tudy[z] & tudy[-z] & (not delici)
            do = np.where(ostrov, np.nan, do)
            ne += _pasy(s, b, n * z, np.where(ostrov, ZA_KRAJNI[0], np.nan), np.nan_to_num(dal) / 2 + 0.1)
            ano += _pasy(s, b, n * z, nula, do)
            strany.append(np.isfinite(do))
            if krajni.any():                                              # krajní čára: na druhé straně, kde asfalt není, je hned obrubník
                za = gaussian_filter1d(np.where(np.isfinite(blizko), np.clip(blizko, *ZA_KRAJNI), ZA_KRAJNI[0]), 3, mode="nearest")
                za = np.where(krajni, za, np.nan)
                ano += _pasy(s, b, n * z, nula, za)
                ne += _pasy(s, b, n * z, np.where(np.isfinite(blizko) & ~np.isfinite(do), za, np.nan), za + ZA_KRAJEM)
        if not delici:
            for z, vozovka_tady, vozovka_tam in ((1, *strany), (-1, *strany[::-1])):
                za_carou += _pasy(s, b, n * z, np.where(vozovka_tam & ~vozovka_tady, ZA_KRAJNI[0], np.nan), nula + ZA_KRAJEM)
        vysledek.append((c, unary_union(ano), unary_union(ne), unary_union(za_carou)))
    return vysledek


def _hned_za_carou(druh, q):
    """Kde za krajní čárou začíná tráva nebo chodník, když je to do necelého metru. NaN = dál, nebo to není poznat."""
    okno = (q > 0.9) & (q < 2.2)
    jine = (druh[:, okno] == JINE).mean(1) > 0.7
    prvni = q[np.argmax((druh == JINE) & (q > 0.2), axis=1)]
    return np.where(jine & (prvni > 0.2), prvni, np.nan)


def u_znacek(znaceni, sipky):
    """Důkazy ze značek napříč a uvnitř pruhů: přechody a stopčáry od kraje ke kraji, šipky a šikmé pruhy. [(směr jízdy jako úsečka, vozovka)]"""
    vysledek = []
    for kody, pul in ((("V7a", "V7b", "V8b"), 1.8), (("V5",), 3.0)):
        for c in vodorovne.cary(znaceni, *kody):
            a, z = np.array(c.coords[0]), np.array(c.coords[-1])
            u, s = (z - a) / np.hypot(*(z - a)), (a + z) / 2
            vysledek.append((LineString([s - _vpravo(u) * pul, s + _vpravo(u) * pul]), c.buffer(pul, cap_style="flat")))
    for g in znaceni.get("V13a", []):
        u = [c for c in shapely.get_parts(g) if c.geom_type == "LineString"]
        obal = unary_union(shapely.get_parts(shapely.polygonize(shapely.get_parts(shapely.node(shapely.multilinestrings(u)))))) if u else Polygon()
        if not obal.is_empty:
            r = np.asarray(obal.minimum_rotated_rectangle.exterior.coords)
            a = max(r[1] - r[0], r[2] - r[1], key=lambda w: np.hypot(*w)) / 2
            vysledek.append((LineString([r[:4].mean(0) - a, r[:4].mean(0) + a]), obal))
    for obrys in sipky:
        r = np.asarray(obrys.minimum_rotated_rectangle.exterior.coords)
        a = max(r[1] - r[0], r[2] - r[1], key=lambda w: np.hypot(*w)) / 2
        osa = LineString([r[:4].mean(0) - a, r[:4].mean(0) + a])
        vysledek.append((osa, osa.buffer(PUL_PRUHU, cap_style="flat")))
    return vysledek


def pred_stanim(snimek, rady, osy):
    """Před vyznačenými stáními se musí dát projet: pruh vozovky podél nich, na dvě auta jen tam, kde je na snímku asfalt."""
    casti, strom = [], shapely.STRtree([o["cara"] for o in osy])
    for r in rady:
        a, z, pricka = r.zaklad
        v = (z - a) / np.hypot(*(z - a))
        ven = _vpravo(v) * np.sign(_vpravo(v) @ pricka)
        if not r.stani:
            continue
        od, do = (f((shapely.get_coordinates([s[2] for s in r.stani]) - a) @ v) for f in (np.min, np.max))      # šikmá stání přesahují konce čáry z dat
        hrana = LineString([a + v * t + ven * (ven @ pricka) for t in (od, do)])
        if strom.geometries[strom.nearest(hrana)].distance(hrana) > U_STANI:      # řady uvnitř parkoviště
            continue
        s, b, _ = _podel(hrana)
        for sirka in PRED_STANIM:
            pas = Polygon([*hrana.coords, *(np.asarray(hrana.coords)[::-1] + ven * sirka)])
            asfalt, videt = snimek.podil(pas)
            if sirka == PRED_STANIM[-1] or asfalt > 0.6 and videt > 0.3:
                casti.append(pas)
                break
    return unary_union(casti)


def _vpravo(v):
    return np.array([-v[1], v[0]])


def _na_moste(cara, osa, deska):
    """Vede čára po mostě, nebo silnicí pod ním?"""
    kus = max(shapely.get_parts(cara.intersection(deska)), key=lambda k: k.length, default=None)
    if kus is None or kus.length < 0.1:
        return False
    a, b = (np.array(kus.coords[i]) for i in (0, -1))
    s = osa.project(kus.centroid)
    c, d = (np.array(osa.interpolate(max(s + x, 0)).coords[0]) for x in (-0.5, 0.5))
    return abs((b - a) @ (d - c)) > 0.7 * np.hypot(*(b - a)) * np.hypot(*(d - c))


def vozovka(pilot, domy, mosty, rady, osy):
    """Kde vozovka prokazatelně je a kde není.

    `mosty`: [(osa, mostovka, její část výš než zem)] v místních souřadnicích. Vrátí (vozovka na zemi, [vozovka na každém mostě], kde na zemi není, co leží za krajními čarami, snímek).
    """
    from .znaceni import SIPKY, _polozit
    data = vodorovne.nacti(pilot)
    snimek = Snimek(pilot, [g.buffer(0.3) for g in domy])
    smer = lambda u: (np.cos(np.radians(u)), np.sin(np.radians(u)))
    sipky = vodorovne.plochy(data, "V9a") + [_polozit(SIPKY[druh], (x, y), smer(u)) for x, y, u, druh in pilot.sipky.get("seznam", ())]
    podel, znacky = podel_car(snimek, data, osy), u_znacek(data, sipky)
    na_zemi, na_mostech = [pred_stanim(snimek, rady, osy)], [[] for _ in mosty]
    for cara, g in [(c, g) for c, g, _, _ in podel] + znacky:
        for i, (osa, deska, vysoko) in enumerate(mosty):
            if g.intersects(deska) and _na_moste(cara, osa, deska):
                na_mostech[i].append(g.intersection(deska))
                g = g.difference(vysoko)
        na_zemi.append(g)
    uhlad = lambda g: _otevri_a_zavri(unary_union(g))
    neni, za_carou = (unary_union([p[i] for p in podel]) for i in (2, 3))
    return uhlad(na_zemi), [uhlad(g) if g else Polygon() for g in na_mostech], neni, za_carou, snimek


def _otevri_a_zavri(g, r=0.8):
    """Zacelí mezírky mezi pásy a zahodí výstupky užší než 2r."""
    g = g.buffer(r, join_style="mitre", mitre_limit=2).buffer(-2 * r, join_style="mitre", mitre_limit=2).buffer(r, join_style="mitre", mitre_limit=2)
    return g.simplify(0.05).buffer(0)
