"""Obnova terénu tam, kde se od leteckého měření výšek stavělo.

Holý terén (DMR 5G) je starší než povrch se střechami a stromy (DMP OK) z posledních snímků. Kde se povrch liší, a přitom to není dům, strom,
auto ani most, vznikl nový násep, zářez nebo srovnaná plocha: třeba nový kruhový objezd nebo ulice ve stráni. Za zem se povrch bere jen tam,
kam se po něm dá plynule dojít z místa, kde se oba modely shodují. Na střechu ani do koruny stromu se tak nedojde.
Kde je země podle nového povrchu výš, musí to být zpevněná plocha: v poli by mohlo jít o vzrostlé obilí.
"""
import numpy as np
import shapely
from rasterio import features, transform
from scipy.ndimage import binary_opening, gaussian_filter, label, maximum_filter, median_filter
from shapely.geometry import box

from . import nastaveni as N, teren as T
from .stromy import ZELEN, _pudorys
from .vozovky import pro_auta

ZMENA = 0.8                  # aspoň tolik metrů musí být rozdíl, aby se terén obnovil
KRAJ_ZMENY = 0.35            # a k tomuhle rozdílu se obnovený kus dotáhne
SHODA = 0.3                  # do tohohle rozdílu se oba modely shodují
SCHUDNE = 0.5                # strmější povrch je hrana střechy, koruny nebo zdi
NEJMENSI = 120               # m²: menší rozdíly jsou auta, kontejnery a chyby měření
U_CENTRA = 20.0              # terén centra zůstává, za jeho hranicí obnova na téhle délce naběhne


def _raster(tvary, pilot, n):
    tvary = [g for g in tvary if not g.is_empty]
    t = transform.from_origin(pilot.vychod_0 - 0.5, pilot.sever_0 + pilot.velikost_m + 0.5, 1, 1)
    return features.rasterize(tvary, (n, n), transform=t, all_touched=True).astype(bool) if tvary else np.zeros((n, n), bool)


def _zelen(pilot, e, n):
    """Jak je místo na leteckém snímku zelené, po metru."""
    obr, t = T.nacti_snimek(pilot)
    v, s = (k // 4 * 4 for k in obr.shape[:2])
    maly = obr[:v, :s].astype(np.float32).reshape(v // 4, 4, s // 4, 4, 3).mean((1, 3))
    zel = gaussian_filter(maly[..., 1] - (maly[..., 0] + maly[..., 2]) / 2, 2)
    return T._vzorkuj(zel, t * t.scale(4, 4), e, n)


def teren(pilot, budovy, ostatni, linie, plochy, mapa):
    """Terén čtverce i s tím, co se postavilo po měření. `mapa`: plochy z technické mapy v místních souřadnicích."""
    stary = T.nacti_teren(pilot)
    if pilot.kde == (0, 0):
        return stary
    e, n = T.mrizka(pilot)
    povrch = T._vzorkuj(*T.nacti_povrch(pilot), e, n)
    povrch = median_filter(np.where(np.isfinite(povrch), povrch, stary), 5)
    rozdil = povrch - stary
    if np.abs(rozdil).max() < ZMENA:
        return stary
    velikost, osa = len(stary), shapely.union_all([l["geometrie"].buffer(3.0) for l in linie if pro_auta(l)])
    posun = lambda g: shapely.transform(g, lambda b: np.column_stack(pilot.z_mistnich(*b.T)))                                    # noqa: E731
    pevne = _raster([osa, *(posun(mapa[d]).buffer(0.5) for d in ("vozovka", "parkoviste", "dvur", "zpevneni", "chodnik", "najezd") if d in mapa)], pilot, velikost)
    prekazky = _raster([_pudorys(o).buffer(2.0) for o in budovy] + [_pudorys(o).buffer(3.0) for o in ostatni if len(o.strechy)]
                       + [l["geometrie"].buffer(8.0) for l in linie if l["druh"] in ("most", "lavka")] + [p["geometrie"].buffer(2.0) for p in plochy if p["druh"] == "voda"], pilot, velikost)
    svah = maximum_filter(np.hypot(*np.gradient(povrch)), 3)
    zem = (svah < SCHUDNE) & ~prekazky & ((rozdil < SHODA) | pevne & (_zelen(pilot, e, n) < ZELEN * 0.6))
    kusy, pocet = label(zem)
    if not pocet:
        return stary
    shodne = np.bincount(kusy.ravel(), (np.abs(rozdil) < SHODA).ravel(), pocet + 1)
    shodne[0] = 0
    zem = (shodne > NEJMENSI)[kusy]

    jine, pocet = label(zem & (np.abs(rozdil) > KRAJ_ZMENY))
    if not pocet:
        return stary
    jadro = binary_opening(zem & (np.abs(rozdil) > ZMENA), np.ones((3, 3)))
    kolik = np.bincount(jine.ravel(), jadro.ravel(), pocet + 1)
    kolik[0] = 0
    nove = (kolik > NEJMENSI)[jine]
    if not nove.any():
        return stary
    oprava, vaha = np.where(nove, rozdil, 0.0), zem.astype(float)
    hladka = lambda s: (gaussian_filter(oprava * vaha, s, truncate=3), gaussian_filter(vaha, s, truncate=3))                    # noqa: E731
    vysledek, hotovo = np.zeros_like(stary), np.zeros(stary.shape, bool)
    for s in (1.5, 4.0, 10.0):                                             # pod domy a stromy se rozdíl převezme z okolí, čím dál od známé země, tím hladší
        a, b = hladka(s)
        ano = ~hotovo & (b > 0.15)
        vysledek[ano], hotovo = (a / np.maximum(b, 1e-9))[ano], hotovo | ano
    vysledek = gaussian_filter(vysledek, 1.0)
    stred = N.ctverec(0, 0)
    dal = shapely.distance(box(stred.vychod_0, stred.sever_0, stred.vychod_0 + stred.velikost_m, stred.sever_0 + stred.velikost_m), shapely.points(e, n))
    return stary + vysledek * np.clip(dal / U_CENTRA, 0, 1)
