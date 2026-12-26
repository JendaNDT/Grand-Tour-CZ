"""Zjednodušený čtverec pro pohled do dálky: než se k němu hráč přiblíží, stojí ve hře místo podrobného.

Má síť země po osmi metrech s jedním obrázkem povrchů, domy bez skutečných oken a říms a stromy jako jednoduché koruny. Narazit do něj nejde.
"""
import json
import zlib

import numpy as np
import shapely
from PIL import Image, ImageDraw
from scipy.ndimage import gaussian_filter

from . import glb
from .nastaveni import KOREN
from .povrchy import POVRCHY

KROK = 8.0                   # metrů mezi body země
OBRAZEK = 1024               # bodů na straně obrázku povrchů
SUKNE = 4.0                  # o tolik níž sahá okraj země, aby mezi podrobným a zjednodušeným čtvercem nebyla vidět škvíra
OKNO = 2.7, 3.2              # šířka sloupce oken a výška patra, metry
STENY = {"fasada": None, "omitka": None, "cihla": (140, 82, 66)}
CIHLA = (140, 82, 66)
STRECHY = ("taska", "plech", "lepenka")
BETON = (150, 146, 138)
# barva a tvar koruny: (šířka nahoře, šířka dole) proti nejširšímu místu
STROMY = {"lipa": ((70, 84, 38), .55, .55), "javor": ((78, 88, 42), .55, .55), "briza": ((92, 102, 52), .35, .6), "smrk": ((38, 52, 32), .0, 1.0), "ker": ((66, 80, 40), .6, .9)}


def _zem(pilot, zem):
    n = int(round(pilot.jadro_m / KROK))
    t = np.linspace(-pilot.jadro_m / 2, pilot.jadro_m / 2, n + 1)
    x, y = (q.ravel() for q in np.meshgrid(t, t))
    z = zem.vyska(np.clip(x, t[0] + 0.01, t[-1] - 0.01), np.clip(y, t[0] + 0.01, t[-1] - 0.01))
    v = z.reshape(n + 1, n + 1)
    dy, dx = np.gradient(v, KROK)
    normaly = np.column_stack([-dx.ravel(), np.ones(len(z)), -dy.ravel()])
    normaly /= np.linalg.norm(normaly, axis=1, keepdims=True)
    i = np.arange((n + 1) ** 2).reshape(n + 1, n + 1)
    a, b, c, d = (q.ravel() for q in (i[:-1, :-1], i[:-1, 1:], i[1:, :-1], i[1:, 1:]))
    troj = [np.column_stack([a, c, b]), np.column_stack([b, c, d])]                       # osa Z v glTF míří na jih
    body, uv = np.column_stack([x, z, y]), np.column_stack([x, y]) / pilot.jadro_m + 0.5
    for kraj, otocit in ((i[0], False), (i[-1], True), (i[:, 0], True), (i[:, -1], False)):
        m = len(body) + np.arange(len(kraj))
        body, uv, normaly = np.vstack([body, body[kraj] - [0, SUKNE, 0]]), np.vstack([uv, uv[kraj]]), np.vstack([normaly, normaly[kraj]])
        p = [np.column_stack([kraj[:-1], kraj[1:], m[:-1]]), np.column_stack([kraj[1:], m[1:], m[:-1]])]
        troj += [q[:, ::-1] if otocit else q for q in p]
    return "dalka_zem", body, normaly, uv, np.concatenate(troj), np.full((len(body), 4), 255)


def _svetla(pilot, kusy):
    """Kaluže světla pod lampami, 0–1 na každý bod obrázku."""
    with open(KOREN / "vystup" / "ulice" / "ulice.json", encoding="utf-8") as f:
        modely = json.load(f)["modely"]
    m = np.zeros((OBRAZEK, OBRAZEK))
    for jmeno, seznam in kusy.items():
        sv = modely.get(jmeno, {}).get("svetlo")
        if not sv or not seznam:
            continue
        q = np.array([k[:4] for k in seznam], float)
        a = np.radians(q[:, 3])
        x, y = q[:, 0] + sv["misto"][0] * np.cos(a), q[:, 1] + sv["misto"][0] * np.sin(a)
        s, r = (((v / pilot.jadro_m + 0.5) * OBRAZEK).astype(int) for v in (x, y))
        ano = (s >= 0) & (s < OBRAZEK) & (r >= 0) & (r < OBRAZEK)
        np.add.at(m, (r[ano], s[ano]), sv["kandel"] / max(sv["misto"][2], 3.0) ** 2)
    m = gaussian_filter(m, 7.0 * OBRAZEK / pilot.jadro_m)
    return np.clip(m / 0.12, 0, 1)


def _obrazek(pilot, povrch, mosty, kusy):
    """Povrchy shora v barvách, jaké mají i zblízka; v průhlednosti je světlo lamp."""
    n = 2 * OBRAZEK
    obr = Image.new("RGB", (n, n), POVRCHY["dvur"][1])
    kresli = ImageDraw.Draw(obr)
    na = lambda c: [tuple(q) for q in (np.asarray(c.coords) / pilot.jadro_m + 0.5) * n]                # noqa: E731
    for druh, g in povrch.podle_druhu.items():
        for p in shapely.get_parts(g):
            if p.geom_type == "Polygon" and not p.is_empty:
                if not p.interiors:
                    kresli.polygon(na(p.exterior), fill=POVRCHY[druh][1])
                else:                                                             # plocha s dírami: přes masku, ať se nezakreslí, co je v dírách
                    maska = Image.new("1", (n, n))
                    k = ImageDraw.Draw(maska)
                    k.polygon(na(p.exterior), fill=1)
                    for d in p.interiors:
                        k.polygon(na(d), fill=0)
                    obr.paste(POVRCHY[druh][1], (0, 0), maska)
    obr = obr.resize((OBRAZEK, OBRAZEK), Image.LANCZOS)
    a = np.dstack([np.asarray(obr), (_svetla(pilot, kusy) * 255).round().astype("u1")])
    return Image.fromarray(a, "RGBA")


def _dum(pilot, o, data):
    """[(materiál, body, normály, uv, trojúhelníky, barvy)] jednoho domu."""
    from .fasady import zem_domu
    ven = []
    steny = [c for m in STENY for c in data.get(m, ())]
    barva = CIHLA if "cihla" in data else steny[0][4][0, :3] if steny else (190, 184, 172)
    okna, cislo, zem = "fasada" in data, zlib.crc32(o.id.encode()) % 255, zem_domu(o)
    for z, k, troj, stena in o.kusy:
        if not stena:
            continue
        b = o.body[z:z + k]
        n = np.cross(o.body[troj[:, 1]] - o.body[troj[:, 0]], o.body[troj[:, 2]] - o.body[troj[:, 0]]).sum(0)
        n = n / max(np.linalg.norm(n), 1e-9)
        ven_, u = n[:2] / max(np.hypot(*n[:2]), 1e-9), None
        u = (b[:, :2] - b[:, :2].mean(0)) @ np.array([-ven_[1], ven_[0]])
        x, y = pilot.mistni(b[:, 0], b[:, 1])
        ven.append(("dalka_domy" if okna else "dalka_barva", np.column_stack([x, b[:, 2] - pilot.vyska_pocatku_m, y]), np.broadcast_to([n[0], n[2], -n[1]], b.shape),
                    np.column_stack([(u - u.min()) / OKNO[0], (b[:, 2] - zem) / OKNO[1]]), troj - z, np.broadcast_to([*barva, cislo], (k, 4))))
    for m in STRECHY:
        ven += [("dalka_barva", b, n, uv * 0, t, np.column_stack([c[:, :3], np.full(len(b), 255)])) for b, n, uv, t, c in data.get(m, ())]
    return ven


def _stromy(pilot, porost):
    """Koruna ze tří pater po šesti bocích."""
    s = [q for q in porost if pilot.v_jadru(q["x"], q["y"])]
    if not s:
        return []
    uhly = np.radians(np.arange(6) * 60.0)
    kruh = np.column_stack([np.cos(uhly), np.sin(uhly)])
    i, j = np.arange(6), (np.arange(6) + 1) % 6
    troj = np.concatenate([np.column_stack([i, 6 + i, j]), np.column_stack([j, 6 + i, 6 + j]), np.column_stack([6 + i, 12 + i, 6 + j]), np.column_stack([6 + j, 12 + i, 12 + j]),
                           np.column_stack([12 + i, np.full(6, 18), 12 + j])])
    body, normaly, barvy, vse = [], [], [], []
    for q in s:
        barva, nahore, dole = STROMY[q["druh"]]
        r, od, do = q["polomer"], q["z"] + q["vyska"] * (0.05 if q["druh"] in ("smrk", "ker") else 0.22), q["z"] + q["vyska"]
        a = np.radians(q["otoceni"])
        k = kruh @ np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]])
        patra = [(od, dole * r), (od + (do - od) * (0.25 if q["druh"] == "smrk" else 0.45), r * (0.75 if q["druh"] == "smrk" else 1.0)), (od + (do - od) * 0.8, max(nahore, 0.18) * r)]
        b = np.vstack([np.column_stack([q["x"] + k[:, 0] * w, np.full(6, h), q["y"] + k[:, 1] * w]) for h, w in patra] + [[[q["x"], do, q["y"]]]])
        n = b - [q["x"], (od + do) / 2, q["y"]]
        vse.append(troj + 19 * len(body))
        body.append(b)
        normaly.append(n / np.linalg.norm(n, axis=1, keepdims=True))
        jas = 0.88 + 0.24 * ((q["otoceni"] * 7) % 100) / 100
        barvy.append(np.column_stack([np.outer(np.r_[np.full(6, .7), np.full(6, 1.0), np.full(7, 1.12)] * jas, barva), np.full(19, 255)]))
    body = np.vstack(body)
    return [("dalka_barva", body, np.vstack(normaly), np.zeros((len(body), 2)), np.concatenate(vse), np.vstack(barvy).clip(0, 255))]


def uloz(pilot, povrch, zem, domy, ostatni, mosty, porost, kusy):
    """Zapíše dalka.glb a dalka.png. Vrátí počty trojúhelníků."""
    casti = [_zem(pilot, zem)]
    for o, data in domy:
        casti += _dum(pilot, o, data)
    for _, data in ostatni:
        for c in (c for q in data.values() for c in q):
            nase = pilot.v_jadru(*np.asarray(c[0], float)[c[3]].mean(1)[:, [0, 2]].T)
            if nase.any():
                pouzite, nove = np.unique(c[3][nase], return_inverse=True)
                casti.append(("dalka_barva", c[0][pouzite], c[1][pouzite], np.zeros((len(pouzite), 2)), nove.reshape(-1, 3), np.broadcast_to([*BETON, 255], (len(pouzite), 4))))
    casti += _stromy(pilot, porost)
    model = []
    for material in ("dalka_zem", "dalka_domy", "dalka_barva"):
        k = [c for c in casti if c[0] == material]
        if k:
            posuny = np.cumsum([0] + [len(c[1]) for c in k[:-1]])
            model.append((material, *(np.concatenate([c[i] for c in k]) for i in (1, 2, 3)), np.concatenate([c[4] + p for c, p in zip(k, posuny)]), np.concatenate([c[5] for c in k])))
    glb.zapis(pilot.vystup / "dalka.glb", {"dalka": model}, dict.fromkeys([m[0] for m in model], (255, 255, 255)))
    _obrazek(pilot, povrch, mosty, kusy).save(pilot.vystup / "dalka.png")
    return {m[0]: len(m[4]) for m in model}
