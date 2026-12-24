"""Rovná hladina řek.

Laser se od vody neodráží, takže výšky ČÚZK jsou přes řeku jen natažené od břehu k břehu a u nábřežních zdí tvoří
kopce vysoké i několik metrů. Hladina se proto srovná na nejnižší místa v okolí a u břehu zbyde úzký kamenitý svah.
Jezy zůstanou: rozdíl hladin nad nimi a pod nimi je delší než okno, ve kterém se kopce hledají.
"""
import numpy as np
import shapely
from scipy.ndimage import gaussian_filter, grey_dilation, grey_erosion
from shapely.ops import unary_union

from .do_unrealu import KROK_TERENU
from .povrchy import mistni

OKNO = 61                    # metrů; kopec užší než tohle na hladinu nepatří
SOUS = 0.05                  # o kolik je zem nad hladinou, aby to už byl břeh
ZAKLADY = 1.0                # tak hluboko pod hladinu se protáhnou pilíře
PILIR = 2.5                  # nižší svislé hrany jsou okraje mostovek, ne pilíře


def srovnej(pilot, teren, plochy, linie, mosty):
    """Vrátí (terén s rovnou hladinou, hladina po metru – mimo vodu nan, čtverečky terénu, které jsou celé rovné)."""
    voda = unary_union([mistni(pilot, p["geometrie"]) for p in plochy if p["druh"] == "voda"])
    m = np.arange(teren.shape[0]) - pilot.velikost_m / 2
    x, y = np.meshgrid(m, m)
    ve_vode = shapely.contains_xy(voda, x, y)
    for v in (ve_vode, ve_vode.T):                                      # řeka pokračuje i za okrajem čtverce
        v[0], v[-1] = v[1], v[-2]
    if not ve_vode.any():
        return teren, np.full(teren.shape, np.nan), np.zeros([(n - 1) // KROK_TERENU for n in teren.shape], bool)
    hladina = grey_erosion(np.where(ve_vode, teren, np.inf), size=(OKNO, OKNO))
    hladina = grey_dilation(np.where(ve_vode, hladina, -np.inf), size=(OKNO, OKNO))
    vaha = gaussian_filter(ve_vode.astype(float), 4)
    hladina = np.where(ve_vode, gaussian_filter(np.where(ve_vode, hladina, 0.0), 4) / np.maximum(vaha, 1e-9), np.nan)
    # Zem pod konci mostů a kolem silnic zůstane, jak ji připravil pipeline/vozovky.py.
    nechat = [mistni(pilot, z.plocha).buffer(4) for most in mosty for z in most.zasypy]
    nechat += [mistni(pilot, l["geometrie"]).difference(unary_union([mistni(pilot, most.deska) for most in mosty])).buffer(l["sirka"] / 2 + 4)
               for l in linie if l["druh"] in ("silnice", "silnice_neevidovana", "ulice")]
    volne = ve_vode & ~shapely.contains_xy(unary_union(nechat), x, y)
    novy = np.where(volne, hladina, teren)
    sucho = ~ve_vode | (novy > np.where(ve_vode, hladina, 0) + SOUS)
    mokro = ~sucho[::KROK_TERENU, ::KROK_TERENU]                      # terén ve hře má výšky jen po dvou metrech
    return novy, hladina, mokro[:-1, :-1] & mokro[1:, :-1] & mokro[:-1, 1:] & mokro[1:, 1:]


def protahni_pilire(pilot, objekty, teren, hladina):
    """Pilíře, které stály na kopci uprostřed řeky, protáhne pod srovnanou hladinu. Vrátí jejich počet."""
    pocet = 0
    for o in objekty:
        b = o.body.reshape(-1, 3)
        x, y = pilot.mistni(b[:, 0], b[:, 1])
        r, s = (np.clip(np.rint(v + pilot.velikost_m / 2).astype(int), 0, teren.shape[0] - 1) for v in (y, x))
        voda = np.where((np.abs(x) < pilot.velikost_m / 2) & (np.abs(y) < pilot.velikost_m / 2), hladina[r, s], np.nan)
        if not np.isfinite(voda).any():
            continue
        _, kde = np.unique(np.rint(b[:, :2] * 100).astype(np.int64), axis=0, return_inverse=True)
        kde = kde.ravel()
        dole, nahore = np.full(kde.max() + 1, np.inf), np.full(kde.max() + 1, -np.inf)
        np.minimum.at(dole, kde, b[:, 2])
        np.maximum.at(nahore, kde, b[:, 2])
        pata = (b[:, 2] < dole[kde] + 0.05) & (nahore[kde] - dole[kde] > PILIR) & (np.abs(b[:, 2] - teren[r, s]) < 0.6) & (b[:, 2] > voda - 0.3)
        if pata.any():
            b[pata, 2] = voda[pata] - ZAKLADY
            o.body = b.reshape(o.body.shape)
            pocet += 1
    return pocet
