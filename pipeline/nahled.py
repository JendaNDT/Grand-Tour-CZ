"""Data pro 3D náhled v prohlížeči (nahled/index.html)."""
import base64
import json

import numpy as np

from .nastaveni import KOREN

KROK_TERENU = 3      # náhled má terén po 3 m, výšková mapa pro Unreal po 1 m
KVANT = 0.025        # souřadnice budov zaokrouhlené na 2,5 cm


def _b64(pole):
    return base64.b64encode(np.ascontiguousarray(pole).tobytes()).decode()


def _trojuhelniky(pilot, objekty):
    casti, zacatky, celkem = [], [], 0
    for o in objekty:
        x, y = pilot.mistni(o.body[:, 0], o.body[:, 1])
        b = np.column_stack([x, o.body[:, 2] - pilot.vyska_pocatku_m, y])
        t = o.trojuhelniky
        zacatky.append([celkem, len(o.steny), len(t)])
        celkem += len(t)
        casti.append(b[t].reshape(-1, 3))
    q = np.rint(np.concatenate(casti) / KVANT)
    if np.abs(q).max() > 32767:
        raise RuntimeError("Budova přesahuje rozsah náhledu.")
    return _b64(q.astype("<i2")), zacatky


def uloz(pilot, teren, budovy, ostatni, linie, plochy, popis):
    vysky = np.rint((teren[::KROK_TERENU, ::KROK_TERENU] - pilot.vyska_pocatku_m) * 100).astype("<i2")
    b, bz = _trojuhelniky(pilot, budovy)
    o, _ = _trojuhelniky(pilot, ostatni)

    def body(g):
        x, y = pilot.mistni(*np.asarray(g.coords).T[:2])
        return np.column_stack([x, y]).round(1).tolist()

    data = dict(
        velikost=pilot.velikost_m, krok=KROK_TERENU, n=vysky.shape[0], kvant=KVANT, vyska0=pilot.vyska_pocatku_m,
        teren=_b64(vysky), budovy=b, casti=bz, ostatni=o,
        vysky=[[round(x.atributy["vyska_m"], 1), round(x.atributy["nejvyssi_bod_m"], 1)] for x in budovy],
        linie=[[l["druh"], l["sirka"], l["nazev"], body(l["geometrie"])] for l in linie if l["druh"] != "most"],
        voda=[[body(k) for k in (p["geometrie"].exterior, *p["geometrie"].interiors)] for p in plochy if p["druh"] == "voda"],
        souhrn=popis["souhrn"], kontroly=popis["kontroly"],
        foto="data:image/jpeg;base64," + base64.b64encode((pilot.vystup / "ortofoto_x0_y0.jpg").read_bytes()).decode())
    cil = KOREN / "nahled" / "data.js"
    cil.parent.mkdir(exist_ok=True)
    cil.write_text("window.MAPA=" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";", encoding="utf-8")
    return cil
