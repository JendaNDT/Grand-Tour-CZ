"""Data pro 3D náhled v prohlížeči (nahled/index.html)."""
import base64
import json

import numpy as np

from .nastaveni import KOREN
from .vozovky import vysky_cesty

KROK_TERENU = 3      # náhled má terén po 3 m, výšková mapa pro Unreal po 1 m
KVANT = 0.025        # souřadnice budov zaokrouhlené na 2,5 cm


def _b64(pole):
    return base64.b64encode(np.ascontiguousarray(pole).tobytes()).decode()


def _trojuhelniky(pilot, objekty, jen_uvnitr=False):
    """jen_uvnitr: dlouhé zdi a mosty se u hranice čtverce useknou."""
    casti, zacatky, celkem = [], [], 0
    for o in objekty:
        x, y = pilot.mistni(o.body[:, 0], o.body[:, 1])
        b = np.column_stack([x, o.body[:, 2] - pilot.vyska_pocatku_m, y])
        t = o.trojuhelniky
        if jen_uvnitr:
            t = t[np.abs(b[t][:, :, [0, 2]]).min(1).max(1) < pilot.velikost_m / 2]
            b = np.clip(b, -pilot.velikost_m * 0.8, pilot.velikost_m * 0.8)
        zacatky.append([celkem, len(o.steny), len(t)])
        celkem += len(t)
        casti.append(b[t].reshape(-1, 3))
    q = np.rint(np.concatenate(casti) / KVANT)
    if np.abs(q).max() > 32767:
        raise RuntimeError("Budova přesahuje rozsah náhledu.")
    return _b64(q.astype("<i2")), zacatky


def uloz(pilot, teren, budovy, ostatni, linie, plochy, popis, mosty):
    vysky = np.rint((teren[::KROK_TERENU, ::KROK_TERENU] - pilot.vyska_pocatku_m) * 100).astype("<i2")
    b, bz = _trojuhelniky(pilot, budovy)
    o, _ = _trojuhelniky(pilot, ostatni, jen_uvnitr=True)

    def body(g):
        x, y = pilot.mistni(*np.asarray(g.coords).T[:2])
        return np.column_stack([x, y]).round(1).tolist()

    def cesta(g):
        """Body cesty; na mostech mají i výšku, jinde si ji náhled vezme z terénu."""
        b, z, na_moste = vysky_cesty(pilot, teren, mosty, g)
        if not na_moste.any():
            return body(g)
        x, y = pilot.mistni(*b.T)
        return [[round(float(c), 2) for c in ((q, w, v - pilot.vyska_pocatku_m) if m else (q, w))] for q, w, v, m in zip(x, y, z, na_moste)]

    data = dict(
        velikost=pilot.velikost_m, krok=KROK_TERENU, n=vysky.shape[0], kvant=KVANT, vyska0=pilot.vyska_pocatku_m,
        teren=_b64(vysky), budovy=b, casti=bz, ostatni=o,
        vysky=[[round(x.atributy["vyska_m"], 1), round(x.atributy["nejvyssi_bod_m"], 1)] for x in budovy],
        linie=[[l["druh"], l["sirka"], l["nazev"], cesta(l["geometrie"])] for l in linie if l["druh"] != "most"],
        voda=[[body(k) for k in (p["geometrie"].exterior, *p["geometrie"].interiors)] for p in plochy if p["druh"] == "voda"],
        souhrn=popis["souhrn"], kontroly=popis["kontroly"],
        foto="data:image/jpeg;base64," + base64.b64encode((pilot.vystup / "ortofoto_x0_y0.jpg").read_bytes()).decode())
    cil = KOREN / "nahled" / "data.js"
    cil.parent.mkdir(exist_ok=True)
    cil.write_text("window.MAPA=" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";", encoding="utf-8")
    return cil
