"""Přesný převod mezi českým S-JTSK (EPSG:5514) a ETRS89 / UTM 33N (EPSG:25833).

Běžný převod má chybu až metr. S korekční mřížkou ČÚZK je to 3,5 cm.
"""
import threading
from functools import lru_cache

import numpy as np
import pyproj
from pyproj import Transformer
from pyproj.transformer import AreaOfInterest, TransformerGroup

from .nastaveni import SUROVA
from .stahovani import stahni

MRIZKA = "cz_cuzk_table_-y-x_3_v1710.tif"


_vlakno, _zamek = threading.local(), threading.Lock()


@lru_cache(maxsize=1)
def _mrizka():
    slozka = SUROVA / "proj"
    stahni(f"https://cdn.proj.org/{MRIZKA}", slozka / MRIZKA)
    pyproj.datadir.append_data_dir(str(slozka))


def _prevodniky():
    """Každé vlákno má vlastní: když se o jeden podělí víc vláken, knihovna PROJ spadne i s celým Pythonem."""
    if not hasattr(_vlakno, "dvojice"):
        with _zamek:
            _mrizka()
            cesko = AreaOfInterest(12.0, 48.5, 18.9, 51.1)
            presny = TransformerGroup(5514, 4258, always_xy=True, area_of_interest=cesko).transformers[0]
            if presny.accuracy > 0.05:
                raise RuntimeError(f"Přesný převod není k dispozici (nabídnutá přesnost {presny.accuracy} m).")
            _vlakno.dvojice = presny, Transformer.from_crs(4258, 25833, always_xy=True)
    return _vlakno.dvojice


def _over(vysledek):
    if not all(np.all(np.isfinite(v)) for v in vysledek):
        raise RuntimeError("Převod souřadnic selhal (bod mimo korekční mřížku).")
    return vysledek


def jtsk_na_utm(x, y):
    a, b = _prevodniky()
    return _over(b.transform(*a.transform(np.asarray(x, float), np.asarray(y, float))))


def utm_na_jtsk(e, n):
    a, b = _prevodniky()
    lon, lat = b.transform(np.asarray(e, float), np.asarray(n, float), direction="INVERSE")
    return _over(a.transform(lon, lat, direction="INVERSE"))


def ramecek_jtsk(pilot, okraj=30):
    """Obdélník v S-JTSK, který bezpečně pokrývá celý pilotní čtverec."""
    s = pilot.velikost_m
    t = np.linspace(0, s, 25)
    e = np.concatenate([t, t, 0 * t, 0 * t + s]) + pilot.vychod_0
    n = np.concatenate([0 * t, 0 * t + s, t, t]) + pilot.sever_0
    x, y = utm_na_jtsk(e, n)
    return tuple(int(v) for v in (np.floor(x.min() / 2) * 2 - okraj, np.floor(y.min() / 2) * 2 - okraj,
                                  np.ceil(x.max() / 2) * 2 + okraj, np.ceil(y.max() / 2) * 2 + okraj))
