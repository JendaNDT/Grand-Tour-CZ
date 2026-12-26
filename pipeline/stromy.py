"""Stromy: poloha, výška a šířka koruny z rozdílu povrchu (DMP OK) a terénu (DMR 5G).

Druh stromu v otevřených datech není, volí se podle tvaru koruny a barvy na leteckém snímku.
"""
import json
import zlib

import numpy as np
import rasterio.features
import shapely
from PIL import Image
from rasterio.transform import from_origin
from scipy.ndimage import distance_transform_edt, gaussian_filter, maximum_filter
from scipy.spatial import cKDTree
from shapely.geometry import Polygon
from shapely.ops import unary_union

from . import teren as T

NEJNIZSI_STROM, NEJNIZSI_KER, NEJVYSSI = 4.0, 1.6, 36.0      # metry
ZELEN = 9.0                 # o kolik musí být na snímku zelená silnější než průměr červené a modré
KROK = 0.5                  # metrů na políčko
DRUHY = ("lipa", "javor", "briza", "smrk", "ker")


def _pudorys(o):
    casti = [Polygon(o.body[z:z + k, :2]).buffer(0) for z, k, _, stena in o.kusy if not stena]
    return unary_union(casti)


def _mapa(pilot, tvary, n):
    t = from_origin(pilot.vychod_0, pilot.sever_0 + pilot.velikost_m, KROK, KROK)
    tvary = [g for g in tvary if not g.is_empty]
    return rasterio.features.rasterize([(g, 1) for g in tvary], (n, n), transform=t, dtype="uint8") > 0 if tvary else np.zeros((n, n), bool)


def zakazana_mista(pilot, budovy, ostatni, linie, plochy, zem, n):
    """Kde nesmí stát kmen: domy, mosty a zdi, vozovky i s parkovacími pruhy, koleje a voda."""
    e0, n0 = pilot.stred
    vozovky = [shapely.transform(zem.plochy.podle_druhu[d], lambda b: np.column_stack([b[:, 0] + e0, n0 - b[:, 1]])).buffer(0.5)
               for d in ("vozovka", "vozovka_kostky")]
    stani = [shapely.transform(s[2].buffer(-0.2), lambda b: np.column_stack([b[:, 0] + e0, n0 - b[:, 1]])) for r in zem.plochy.rady for s in r.stani]
    cesty = [l["geometrie"].buffer(l["sirka"] / 2 + (0.9 if l["druh"] in ("silnice", "silnice_neevidovana", "ulice") else 0.4)) for l in linie]
    return _mapa(pilot, [_pudorys(o).buffer(0.8) for o in budovy] + [_pudorys(o).buffer(0.4) for o in ostatni]
                 + cesty + vozovky + stani + [p["geometrie"] for p in plochy if p["druh"] == "voda"], n)


def _dopln_les(hladka, vysoka, zakaz, r, c, h, polomer):
    """V souvislém lese mají koruny stejnou výšku a vlastní vrchol jen některé. Do mezer, které mezi nalezenými stromy zbyly, přidá další."""
    for _ in range(3):
        pr, pc = np.nonzero(vysoka)
        dal, ke = cKDTree(np.column_stack([c, r]) * KROK).query(np.column_stack([pc, pr]) * KROK)
        mezera = np.zeros(vysoka.shape, bool)
        mezera[pr, pc] = dal >= polomer[ke] + 1.5
        hloubka = np.where(zakaz, 0, distance_transform_edt(mezera) * KROK)
        nr, nc = np.nonzero((hloubka == maximum_filter(hloubka, 5)) & (hloubka >= 1.0))
        if not len(nr):
            break
        poradi = np.argsort(-hloubka[nr, nc], kind="stable")
        nr, nc = nr[poradi], nc[poradi]
        nh, body = hladka[nr, nc], np.column_stack([nc, nr]) * KROK
        strom, volny, vybrane = cKDTree(body), np.ones(len(nr), bool), []
        for i in range(len(nr)):
            if volny[i]:
                vybrane.append(i)
                volny[strom.query_ball_point(body[i], np.clip(1.3 + 0.17 * nh[i], 1.8, 5.2))] = False
        nr, nc, nh = nr[vybrane], nc[vybrane], nh[vybrane]
        r, c, h = np.append(r, nr), np.append(c, nc), np.append(h, nh)
        polomer = np.append(polomer, np.clip(hloubka[nr, nc] + 1.0, 0.12 * nh + 0.3, 0.3 * nh + 0.6))
    return r, c, h, polomer


def najdi(pilot, teren, budovy, ostatni, linie, plochy, ortofoto, zem):
    n = int(pilot.velikost_m / KROK)
    e, s = T.mrizka(pilot, KROK, KROK / 2)
    povrch, t = T.nacti_povrch(pilot)
    vyska = T._vzorkuj(povrch, t, e, s) - T.vyska_v(pilot, teren, e, s)
    # Domy a mosty mají svoje výšky, ty mezi stromy nepatří. Okraj střech povrch ČÚZK trochu rozmazává.
    stavby = _mapa(pilot, [_pudorys(o).buffer(1.2) for o in budovy] + [_pudorys(o).buffer(1.0) for o in ostatni if o.body[:, 2].max() - o.body[:, 2].min() > 1.0], n)
    foto = np.asarray(Image.open(ortofoto).convert("RGB").resize((n, n), Image.BILINEAR)).astype(float)
    zelen = gaussian_filter(foto[..., 1] - (foto[..., 0] + foto[..., 2]) / 2, 2)
    jas = gaussian_filter(foto.mean(2), 3)
    vyska = np.where(stavby | (vyska > NEJVYSSI), 0, vyska)
    hladka = gaussian_filter(np.clip(vyska, 0, None), 1.6)

    # vrcholy od nejvyššího, kolem každého je místo pro korunu
    vrchol = (hladka == maximum_filter(hladka, 3)) & (hladka > NEJNIZSI_KER) & (zelen > ZELEN)
    r, c = np.nonzero(vrchol)
    poradi = np.argsort(-hladka[r, c])
    r, c = r[poradi], c[poradi]
    body, h = np.column_stack([c, r]) * KROK, hladka[r, c]
    if not len(r):
        return [], dict(pokryto=1.0, zahozeno=0, zakaz=None)
    strom, volny, vybrane = cKDTree(body), np.ones(len(r), bool), []
    for i in range(len(r)):
        if volny[i]:
            vybrane.append(i)
            odstup = np.clip(1.3 + 0.17 * h[i], 1.8, 5.2)
            volny[strom.query_ball_point(body[i], odstup)] = False
    r, c, h, body = r[vybrane], c[vybrane], h[vybrane], body[vybrane]

    # koruna: políčka blízko vrcholu, která jsou vyšší než třetina stromu
    porost = (hladka > NEJNIZSI_KER) & (zelen > ZELEN * 0.6)
    pr, pc = np.nonzero(porost)
    dal, ke = cKDTree(body).query(np.column_stack([pc, pr]) * KROK)
    patri = (dal < 8) & (hladka[pr, pc] > 0.35 * h[ke])
    polomer = np.sqrt(np.bincount(ke[patri], minlength=len(h)) * KROK ** 2 / np.pi)
    polomer = np.clip(polomer, 0.12 * h + 0.3, 0.42 * h + 0.6)

    # kmen nesmí stát ve vozovce ani ve vodě: posune se na nejbližší volné místo, nebo strom vypadne
    zakaz = zakazana_mista(pilot, budovy, ostatni, linie, plochy, zem, n)
    dalka, (rr, cc) = distance_transform_edt(zakaz, return_indices=True)
    posun = dalka[r, c] * KROK
    r, c = rr[r, c], cc[r, c]
    necham = (posun < np.maximum(polomer, 1.5) + 0.5)
    zahozeno, r, c, h, polomer = int((~necham).sum()), r[necham], c[necham], h[necham], polomer[necham]
    vysoka = (hladka > NEJNIZSI_STROM) & (zelen > ZELEN)
    if len(r) and pilot.kde != (0, 0):                                       # stromy v centru zůstávají, jak jsou
        r, c, h, polomer = _dopln_les(hladka, vysoka, zakaz, r, c, h, polomer)
    vysledek, obsazeno = [], {}
    for i in range(len(r)):
        klic = (int(r[i]), int(c[i]))
        if klic in obsazeno:
            continue
        obsazeno[klic] = True
        x, y = (c[i] + 0.5) * KROK - pilot.velikost_m / 2, (r[i] + 0.5) * KROK - pilot.velikost_m / 2
        nahoda = np.random.default_rng(zlib.crc32(f"{x + pilot.posun[0]:.1f}/{y + pilot.posun[1]:.1f}".encode()))
        stihlost = polomer[i] / h[i]
        if h[i] < NEJNIZSI_STROM:
            druh = "ker"
        elif stihlost < 0.19 and jas[r[i], c[i]] < 62 and h[i] > 7:
            druh = "smrk"
        elif stihlost < 0.23:
            druh = "briza" if nahoda.random() < 0.75 else "javor"
        else:
            druh = "lipa" if nahoda.random() < 0.58 else "javor"
        vysledek.append(dict(druh=druh, x=round(float(x), 2), y=round(float(y), 2), vyska=round(float(h[i]), 1),
                             polomer=round(float(polomer[i]), 1), otoceni=int(nahoda.integers(360))))
    for v, z in zip(vysledek, zem.vyska([v["x"] for v in vysledek], [v["y"] for v in vysledek])):
        v["z"] = round(float(z), 2)
    # kolik zeleně na snímku mají stromy pokrýt a kolik jí pokryly
    koruny = cKDTree(np.array([[v["x"], v["y"]] for v in vysledek]) + pilot.velikost_m / 2)
    vysoka = (hladka > NEJNIZSI_STROM) & (zelen > ZELEN)
    pr, pc = np.nonzero(vysoka)
    dal, ke = koruny.query(np.column_stack([pc + .5, pr + .5]) * KROK)
    pokryto = float((dal < np.array([v["polomer"] for v in vysledek])[ke] + 1.5).mean())
    return vysledek, dict(pokryto=pokryto, zahozeno=zahozeno, zakaz=zakaz)


def uloz(pilot, stromy):
    cil = pilot.vystup / "stromy.json"
    stromy = [s for s in stromy if pilot.v_jadru(s["x"], s["y"])]
    radky = ",\n".join(json.dumps([DRUHY.index(s["druh"]), s["x"], s["y"], s["z"], s["vyska"], s["polomer"], s["otoceni"]]) for s in stromy)
    cil.write_text('{"jednotky": "metry; X = východ, Y = jih, Z = výška nad počátkem",\n"sloupce": ["druh", "x", "y", "z", "vyska", "polomer koruny", "otoceni"],\n'
                   f'"druhy": {json.dumps(DRUHY)},\n"stromy": [\n{radky}\n]}}\n', encoding="utf-8")
    return cil
