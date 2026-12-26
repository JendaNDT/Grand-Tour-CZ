"""Rovná hladina řek.

Laser se od vody neodráží, takže výšky ČÚZK jsou přes řeku jen natažené od břehu k břehu a u nábřežních zdí tvoří
kopce vysoké i několik metrů. Hladina se proto srovná na nejnižší místa v okolí a u břehu zbyde úzký kamenitý svah.
Rybníky a přehrada mají po celé ploše jednu výšku z teren.hladina_rybnika, jinak by je potok pod hrází stáhl dolů.
Jezy zůstanou: rozdíl hladin nad nimi a pod nimi je delší než okno, ve kterém se kopce hledají.
"""
import numpy as np
import shapely
from scipy.ndimage import gaussian_filter, grey_dilation, grey_erosion
from shapely.ops import unary_union

from . import nastaveni
from .do_unrealu import KROK_TERENU
from .povrchy import mistni
from .teren import hladina_rybnika

OKNO = 61                    # metrů; kopec užší než tohle na hladinu nepatří
SOUS = 0.05                  # o kolik je zem nad hladinou, aby to už byl břeh
POTOK = 12.0                 # užší voda je potok: síť po dvou metrech by jí zvedla kraje, proto se kousek břehu srovná s ní
ZED = 1.0                    # vyšší břeh je zeď a ta zůstane na svém místě
RYBNIK = 118.0               # metrů: nejdelší rozměr vodní plochy bez určeného druhu, která se do okna čtverce i s okolím vždycky vejde celý
ZAKLADY = 1.0                # tak hluboko pod hladinu se protáhnou pilíře
PILIR = 2.5                  # nižší svislé hrany jsou okraje mostovek, ne pilíře


def srovnej(pilot, teren, plochy, linie, mosty):
    """Vrátí (terén s rovnou hladinou, hladina po metru – mimo vodu nan, čtverečky terénu, které jsou celé rovné)."""
    voda = unary_union([mistni(pilot, p["geometrie"]) for p in plochy if p["druh"] == "voda"])
    stojate = [(mistni(pilot, p["geometrie"]), hladina_rybnika(p["rybnik"])) for p in plochy if "rybnik" in p]
    m = np.arange(teren.shape[0]) - pilot.velikost_m / 2
    x, y = np.meshgrid(m, m)
    ve_vode = shapely.contains_xy(voda, x, y)
    rybnik = np.full(teren.shape, np.nan)
    for g, vyska in stojate:
        if vyska is not None:
            rybnik[shapely.contains_xy(g, x, y)] = vyska
    for v in (ve_vode, ve_vode.T, rybnik, rybnik.T):                    # řeka pokračuje i za okrajem čtverce
        v[0], v[-1] = v[1], v[-2]
    if not ve_vode.any():
        return teren, np.full(teren.shape, np.nan), np.zeros([(n - 1) // KROK_TERENU for n in teren.shape], bool)
    tece = ve_vode & np.isnan(rybnik)
    hladina = grey_erosion(np.where(tece, teren, np.inf), size=(OKNO, OKNO))
    hladina = grey_dilation(np.where(tece, hladina, -np.inf), size=(OKNO, OKNO))
    # Malá vodní plocha má hladinu jen jednu, i když zem hned za hrází leží níž. Větší by mohla z okna vyčnívat a soused by jí dal jinou výšku.
    for g in shapely.get_parts(unary_union([voda.buffer(0.1)])):
        o = np.array(shapely.minimum_rotated_rectangle(g).exterior.coords)
        if np.hypot(*(o[2] - o[0])) < RYBNIK and np.abs(np.array(g.bounds)).max() < pilot.velikost_m / 2 - 1:
            x0, y0, x1, y1 = (np.array(g.bounds) + pilot.velikost_m / 2).astype(int)
            okno = slice(max(y0, 0), y1 + 2), slice(max(x0, 0), x1 + 2)
            v_nem = tece[okno] & shapely.contains_xy(g, x[okno], y[okno])
            if v_nem.any():
                hladina[okno] = np.where(v_nem, np.median(hladina[okno][v_nem]), hladina[okno])
    nejvys, nejniz = grey_dilation(np.where(tece, hladina, -np.inf), size=(17, 17)), grey_erosion(np.where(tece, hladina, np.inf), size=(17, 17))
    u_jezu = np.clip((np.where(tece, np.where(tece, nejvys, 0) - np.where(tece, nejniz, 0), 0) - 0.4) / 0.4, 0, 1)                 # jez je krátký spád, ne patnáctimetrová skluzavka
    hladka, ostra = (gaussian_filter(np.where(tece, hladina, 0.0), s) / np.maximum(gaussian_filter(tece.astype(float), s), 1e-9) for s in (4, 1.2))
    hladina = np.where(tece, hladka * (1 - u_jezu) + ostra * u_jezu, rybnik)
    # Zem pod konci mostů a kolem silnic zůstane, jak ji připravil pipeline/vozovky.py.
    nechat = [mistni(pilot, z.plocha).buffer(4) for most in mosty for z in most.zasypy]
    nechat += [mistni(pilot, l["geometrie"]).difference(unary_union([mistni(pilot, most.deska) for most in mosty])).buffer(l["sirka"] / 2 + 4)
               for l in linie if l["druh"] in ("silnice", "silnice_neevidovana", "ulice")]
    mimo_cesty = ~shapely.contains_xy(unary_union(nechat), x, y)
    novy = np.where(ve_vode & mimo_cesty, hladina, teren)
    potoky = voda.difference(voda.buffer(-POTOK / 2).buffer(POTOK / 2 + 0.5)).buffer(0.75 * KROK_TERENU)
    dx, dy = np.array(pilot.stred) - nastaveni.nacti().stred
    v_centru = (np.abs(x + dx) <= nastaveni.CTVEREC_M / 2) & (np.abs(y - dy) <= nastaveni.CTVEREC_M / 2)               # centrum zůstává, jak je
    breh = ~ve_vode & mimo_cesty & ~v_centru & shapely.contains_xy(potoky, x, y)
    vedle = gaussian_filter(np.where(ve_vode, hladina, 0.0), 1.2) / np.maximum(gaussian_filter(ve_vode.astype(float), 1.2), 1e-9)
    novy = np.where(breh & (teren - vedle < ZED), np.minimum(teren, vedle), novy)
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
