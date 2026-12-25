"""Vyrobí drobnosti k ničení památek: dlažební kostku na házení, kusy kamene, které odletují ze zdí, obláček prachu a otisk po nárazu.

    python niceni/modely.py [NAHLED.png]

Všechno je spočítané (pár vteřin). Výsledek je ve vystup/niceni: niceni.glb, niceni.json (rozměry a hmotnosti) a T_Otisk_*.png.
Do Unrealu to dává do_unrealu/niceni.py. Rozbité kusy oken a vybavení se tu nevyrábí, ty z modelů stavby dělí až Unreal.
"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter
from scipy.spatial import ConvexHull

KOREN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOREN))
from fasady import povrchy as P  # noqa: E402
from pipeline import glb  # noqa: E402

VYSTUP = KOREN / "vystup" / "niceni"
KOSTKA, ZULA = .065, 2650                       # hrana kostky z mozaikové dlažby (m) a hustota žuly (kg/m³)
PISKOVEC, ODLOMKU, ODLOMEK = 2100, 4, .13       # hustota, kolik různých odlomků a jak je největší dlouhý (m)
OBLACKU = 16                                    # z kolika chomáčků je obláček prachu
OTISK, BODU = .9, 512                           # kolik metrů otisk měří a kolik má obrázek bodů


def _sum(p, seminko, vln=24, od=1.0, do=5.0):
    """Hladký prostorový šum kolem nuly."""
    r = np.random.default_rng(seminko)
    f = r.normal(size=(vln, 3))
    f *= r.uniform(od, do, (vln, 1)) / np.linalg.norm(f, axis=1, keepdims=True)
    return (np.sin(p @ f.T * 2 * np.pi + r.uniform(0, 7, vln)) / np.linalg.norm(f, axis=1)).sum(1) / np.sqrt(vln)


def _normaly(b, t):
    n = np.zeros_like(b)
    k = np.cross(b[t[:, 1]] - b[t[:, 0]], b[t[:, 2]] - b[t[:, 0]])
    for i in range(3):
        np.add.at(n, t[:, i], k)
    return n / np.linalg.norm(n, axis=1, keepdims=True)


def _objem(b, t):
    return float(np.einsum("ij,ij->", b[t[:, 0]], np.cross(b[t[:, 1]], b[t[:, 2]])) / 6)


def _uv(b, n):
    """Souřadnice obrázku v metrech podle toho, kam plocha míří."""
    osa = np.abs(n).argmax(1)
    return np.where((osa == 0)[:, None], b[:, 1:], np.where((osa == 1)[:, None], b[:, [0, 2]], b[:, :2]))


def kostka(deleni=14):
    """Žulová kostka: skoro krychle s obitými hranami a nerovným lomem."""
    s = np.linspace(-1, 1, deleni + 1)
    body, troj = [], []
    for osa in range(3):
        for strana in (-1, 1):
            u, v = np.meshgrid(s, s, indexing="ij")
            b = np.zeros((u.size, 3))
            b[:, osa], b[:, (osa + 1) % 3], b[:, (osa + 2) % 3] = strana, u.ravel(), v.ravel()
            i = np.arange(deleni)[:, None] * (deleni + 1) + np.arange(deleni)
            q = np.stack([i, i + deleni + 1, i + deleni + 2, i + 1], -1).reshape(-1, 4) + sum(len(x) for x in body)
            troj.append(np.concatenate([q[:, [0, 1, 2]], q[:, [0, 2, 3]]])[:, ::strana])
            body.append(b)
    b, kam = np.unique(np.concatenate(body).round(6), axis=0, return_inverse=True)
    t = kam.reshape(-1)[np.concatenate(troj)]
    b = b / (np.abs(b) ** 7).sum(1, keepdims=True) ** (1 / 7)                  # zaoblené hrany
    b *= 1 + .05 * _sum(b, 3, od=.2, do=.7)[:, None] + .018 * _sum(b, 4, od=.9, do=2.4)[:, None]
    b *= np.array([1.04, .97, 1.0]) * KOSTKA / 2 / np.abs(b).max(0).mean()
    zrno = _sum(b / KOSTKA, 5, 60, 5, 11)
    barva = np.array([124, 125, 127]) * (1 + .16 * zrno[:, None])
    return b, _normaly(b, t), t, barva


def odlomek(seminko):
    """Ostrohranný kus pískovce: každá ploška má vlastní normálu."""
    r = np.random.default_rng(seminko)
    v = r.normal(size=(15, 3))
    v = v / np.linalg.norm(v, axis=1, keepdims=True) * r.uniform(.72, 1, (15, 1)) * r.permutation([1.0, r.uniform(.62, .85), r.uniform(.36, .55)])
    o = ConvexHull(v)
    t = np.array([s if np.cross(v[s[1]] - v[s[0]], v[s[2]] - v[s[0]]) @ e[:3] > 0 else s[::-1] for s, e in zip(o.simplices, o.equations)])
    b = v[t].reshape(-1, 3)
    b = (b - (b.max(0) + b.min(0)) / 2) * ODLOMEK / np.ptp(b, axis=0).max()
    t = np.arange(len(b)).reshape(-1, 3)
    return b, _normaly(b, t), t, np.repeat(np.array([[196, 176, 142]]) * r.uniform(.88, 1.08, (len(t), 1)), 3, 0)


def oblacek():
    """Čtverečky, které materiál M_Prach natočí ke kameře, rozletí a rozplyne. V barvě bodů je, kam který letí, v průhlednosti jeho náhodné číslo."""
    r = np.random.default_rng(11)
    smer = r.normal(size=(OBLACKU, 3)) * [1, 1, .8]
    smer = smer / np.linalg.norm(smer, axis=1, keepdims=True) * r.uniform(.25, 1, (OBLACKU, 1)) ** .6
    rohy = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], float)
    b = (smer[:, None] * .4 + np.pad(rohy - .5, ((0, 0), (1, 0)))[None] * .2).reshape(-1, 3)
    t = (np.arange(OBLACKU)[:, None, None] * 4 + np.array([[0, 1, 2], [0, 2, 3]])).reshape(-1, 3)
    barva = np.repeat(np.column_stack([smer * 127 + 128, r.uniform(0, 255, OBLACKU)]), 4, 0).round()
    return b, np.tile([1.0, 0, 0], (len(b), 1)), t, barva, np.tile(rohy, (OBLACKU, 1))


def otisk():
    """Vyštípnuté místo na zdi: světlý čerstvý lom s nerovným okrajem, kolem něj praskliny a poprašek."""
    n = BODU
    y, x = (np.mgrid[0:n, 0:n] + .5) / n * 2 - 1
    uhel, r = np.arctan2(y, x), np.hypot(x, y)
    nah = np.random.default_rng(21)
    kruh = np.column_stack([np.cos(uhel.ravel()), np.sin(uhel.ravel()), np.zeros(n * n)])
    okraj = .40 + .08 * _sum(kruh, 22, 20, .3, 1.1).reshape(n, n) + .10 * _sum(kruh, 23, 20, 1.2, 3.5).reshape(n, n) + .10 * _sum(kruh, 24, 30, 4, 11).reshape(n, n)
    hrube = sum(a * gaussian_filter(nah.normal(size=(n, n)), k) * k for a, k in ((1.0, 26), (.7, 11), (.5, 4), (.35, 1.5)))
    uvnitr = np.clip((okraj - r) / .10 + .12 * hrube, 0, 1)
    praskliny = np.zeros((n, n))
    for i in range(9):
        smer, delka = nah.uniform(0, 2 * np.pi), nah.uniform(.16, .40)
        a = np.linspace(0, 1, 220)          # po délce praskliny
        odchylka = np.cumsum(gaussian_filter(nah.normal(size=220), 4)) * .012
        rr = .34 + a * delka
        px, py = (((rr * f(smer) + odchylka * g) + 1) / 2 * n for f, g in ((np.cos, -np.sin(smer)), (np.sin, np.cos(smer))))
        ok = (px > 2) & (px < n - 3) & (py > 2) & (py < n - 3)
        np.maximum.at(praskliny, (py[ok].astype(int), px[ok].astype(int)), (1 - a[ok]) ** .6)
    praskliny = np.clip(gaussian_filter(praskliny, .9) * 2.6, 0, 1) * (1 - uvnitr)
    prach = np.clip(.42 - r * .48 + .06 * hrube, 0, .32) * (1 - uvnitr) * (r < .96)
    vyska = -.045 * uvnitr * (1 - .45 * np.clip(r / .42, 0, 1) ** 2) + .010 * hrube * uvnitr - .006 * praskliny          # metry
    jas = 1 + .16 * hrube * uvnitr - .30 * uvnitr * np.clip(1 - (okraj - r) / .07, 0, 1) * (r < okraj)
    barva = np.array([206, 188, 156]) / 255 * jas[..., None]
    barva = barva * (1 - praskliny[..., None]) + np.array([62, 54, 44]) / 255 * praskliny[..., None]
    kryti = np.clip(np.maximum(np.maximum(uvnitr * 1.6, praskliny * .85), prach), 0, 1) * np.clip((1 - r) / .08, 0, 1)
    Image.fromarray((np.clip(np.dstack([barva, kryti]), 0, 1) * 255).round().astype("uint8"), "RGBA").save(VYSTUP / "T_Otisk_Barva.png")
    Image.fromarray((np.clip(P.normala(vyska, OTISK), 0, 1) * 255).round().astype("uint8")).save(VYSTUP / "T_Otisk_Normala.png")


def hlavni():
    VYSTUP.mkdir(parents=True, exist_ok=True)
    kusy = {"kostka": (kostka(), ZULA), **{f"odlomek_{i + 1}": (odlomek(31 + i), PISKOVEC) for i in range(ODLOMKU)}}
    na_gltf = lambda v: v[:, [0, 2, 1]] * [1, 1, -1]          # noqa: E731
    modely, popis = {}, {}
    for n, ((b, norm, t, c), hustota) in kusy.items():
        modely[n] = [("drobnost", na_gltf(b), na_gltf(norm), _uv(b, norm), t, c.clip(0, 255).round())]
        popis[n] = dict(od=b.min(0).round(4).tolist(), do=b.max(0).round(4).tolist(), hmotnost=round(_objem(b, t) * hustota, 3), trojuhelniku=len(t))
        if popis[n]["hmotnost"] <= 0:
            raise SystemExit(f"{n} je naruby.")
    b, norm, t, c, uv = oblacek()
    modely["oblacek"] = [("drobnost", na_gltf(b), na_gltf(norm), uv, t, c)]
    popis["oblacek"] = dict(od=b.min(0).round(4).tolist(), do=b.max(0).round(4).tolist(), trojuhelniku=len(t))
    glb.zapis(VYSTUP / "niceni.glb", modely, {"drobnost": (255, 255, 255)})
    (VYSTUP / "niceni.json").write_text(json.dumps(popis, ensure_ascii=False, indent=1), encoding="utf-8")
    otisk()
    return popis


if __name__ == "__main__":
    for jmeno, p in hlavni().items():
        print(jmeno, p)
    print("HOTOVO", VYSTUP)