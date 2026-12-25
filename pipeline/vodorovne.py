"""Skutečné vodorovné značení silnic z otevřených dat Plzně.

Město vede každou čáru jako osu (stopčára a přechod jsou úsečky napříč vozovkou) a šipky jako obrysy nebo jen jako body.
Souřadnice jsou místní metry: x = východ, y = jih.
"""
import numpy as np
import pyogrio.raw
import shapely

from .budovy import STAZENI
from .nastaveni import SUROVA
from .souradnice import jtsk_na_utm, ramecek_jtsk
from .stahovani import stahni

VODOROVNE = (258, "vodorovne_znaceni", ("dz_vodor_lin.shp", "dz_vodor_pnt.shp", "dz_vodor_pol.shp"))


def stahni_vse():
    return stahni(STAZENI.format(VODOROVNE[0]), SUROVA / "plzen" / f"{VODOROVNE[1]}.zip", typ=b"PK")


def nacti(pilot):
    """{označení značky podle vyhlášky: [tvary uvnitř mapy]}. Čáry a obrysy jsou oříznuté okrajem mapy."""
    zdroj, pul = stahni_vse(), pilot.velikost_m / 2
    okno, znaceni = shapely.box(-pul, -pul, pul, pul), {}
    for vrstva in VODOROVNE[2]:
        popis, _, tvary, pole = pyogrio.raw.read(f"/vsizip/{zdroj.as_posix()}/{vrstva}", bbox=tuple(ramecek_jtsk(pilot)))
        g = shapely.transform(shapely.from_wkb(tvary), lambda b: np.column_stack(pilot.mistni(*(np.asarray(v) for v in jtsk_na_utm(b[:, 0], b[:, 1])))))
        if vrstva == VODOROVNE[2][2]:
            g = shapely.make_valid(g)
        for kod, kus in zip(dict(zip(popis["fields"], pole))["OZNACENI"], shapely.intersection(g, okno)):
            if not kus.is_empty:
                znaceni.setdefault(str(kod), []).append(kus)
    return znaceni


def cary(znaceni, *kody):
    """Všechny čáry daných značek, každá zvlášť."""
    return [c for k in kody for g in znaceni.get(k, []) for c in shapely.get_parts(g) if c.geom_type == "LineString" and c.length > 0.2]


def plochy(znaceni, *kody):
    return [c for k in kody for g in znaceni.get(k, []) for c in shapely.get_parts(g) if c.geom_type == "Polygon"]


def body(znaceni, *kody):
    return np.array([c.coords[0] for k in kody for g in znaceni.get(k, []) for c in shapely.get_parts(g) if c.geom_type == "Point"]).reshape(-1, 2)
