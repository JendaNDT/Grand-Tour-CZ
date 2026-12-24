"""Obrázky povrchů země: asfalt, dlažby, tráva, štěrk, obrubník, voda, značení a koleje.

    python zem/povrchy.py

Všechno je spočítané, žádná fotka. Obrázky jsou šedé s průměrem 0,5, barvu jim dá až konkrétní místo na mapě.
Výsledek je ve vystup/zem: T_zem_<povrch>_Barva, _Normala a _Vlastnosti (R = zastínění, G = drsnost, B = kolik se barví).
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import gaussian_filter
from scipy.spatial import cKDTree

KOREN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOREN))
from fasady.povrchy import N, dlazdicky, na_srgb, normala, stupen, sum_  # noqa: E402

VYSTUP = KOREN / "vystup" / "zem"
# kolik metrů má jedno opakování obrázku
METRU = {"asfalt": 3.0, "kostky": 2.0, "mozaika": 1.5, "dlazdice": 2.4, "trava": 2.6, "mlat": 3.0, "sterk": 1.8, "obrubnik": 2.0,
         "cara": 2.0, "koleje": 2.9, "voda": 7.0}
VOLNE = ("asfalt", "trava", "mlat", "sterk")      # nemají pravidelný vzor: Unreal je smí pootočit, aby nebylo vidět opakování


def _png(pole, jmeno, pripona):
    Image.fromarray((np.clip(pole, 0, 1) * 255).round().astype("uint8")).save(VYSTUP / f"T_zem_{jmeno}_{pripona}.png", compress_level=6)


def povrch(jmeno, vyska_m, jas, zastineni, drsnost, odstin=(1, 1, 1), barveni=1.0):
    """`jas` je lineární odraz, srovná se na průměr 0,5. `odstin` může být pro každý bod jiný."""
    barva = np.broadcast_to(np.asarray(jas)[..., None] * odstin, (N, N, 3))
    barva = barva * (.5 / barva.mean((0, 1)))
    _png(na_srgb(barva), jmeno, "Barva")
    _png(normala(vyska_m, METRU[jmeno]), jmeno, "Normala")
    _png(np.dstack([np.broadcast_to(v, (N, N)) for v in (zastineni, drsnost, barveni)]), jmeno, "Vlastnosti")


def _bunky(body):
    """Opakovatelné Voroného buňky: číslo buňky a vzdálenost k její hranici v podílech obrázku."""
    strom = cKDTree(body % 1, boxsize=1)
    y, x = (np.mgrid[0:N, 0:N] + .5) / N
    d, i = strom.query(np.column_stack([x.ravel(), y.ravel()]), k=2, workers=2)
    a, b = body[i[:, 0]] % 1, body[i[:, 1]] % 1
    mezi = b - a
    mezi -= np.round(mezi)
    return i[:, 0].reshape(N, N), ((d[:, 1] ** 2 - d[:, 0] ** 2) / (2 * np.linalg.norm(mezi, axis=1))).reshape(N, N)


def asfalt():
    r = np.random.default_rng(21)
    kaminek, okraj = _bunky(r.random((52000, 2)))                    # zrna asi po centimetru
    odstin = r.normal(0, 1, 52000)[kaminek]
    zrno = stupen(okraj * METRU["asfalt"], .0022)
    vidi = (odstin > .2) * zrno
    jemny, skvrny = sum_(22, 2, 8, .5), sum_(23, 60, 500, 1.2)
    povrch("asfalt", zrno * .0011 * (odstin > -.6) + jemny * .0004, .44 + vidi * (.05 + .07 * np.clip(odstin, 0, 2)) + jemny * .04 + skvrny * .035,
           .82 + .18 * zrno, .86 - vidi * .08 + jemny * .03)


def _kameny(jmeno, n, nahoda, rozhozeni, spara_m, oblouk_m, rozptyl, posun):
    """Kamenné kostky v řadách, každá trochu jiná."""
    m, r = METRU[jmeno], np.random.default_rng(nahoda)
    vlneni = [sum_(nahoda + 5 + i, 40, 260, 1.0) * rozhozeni * 1.3 + sum_(nahoda + 7 + i, 8, 40, .8) * rozhozeni * .35 for i in (0, 1)]
    y, x = ((np.mgrid[0:N, 0:N] + .5) / N * n + vlneni) % n
    rada = y.astype(int) % n
    x = (x + (rada % 2) * posun + r.uniform(-.18, .18, n)[rada]) % n
    sloupec = x.astype(int) % n
    spary_ = r.uniform(-.11, .11, (n, n))                            # svislé spáry nejsou v řadě stejně daleko od sebe
    od, do = spary_[rada, sloupec], 1 + spary_[rada, (sloupec + 1) % n]
    fx = x - np.floor(x)
    sloupec = np.where(fx < od, sloupec - 1, np.where(fx > do, sloupec + 1, sloupec)) % n
    okraj = np.minimum(np.minimum(np.abs(fx - od), np.abs(do - fx)), np.minimum(y % 1, 1 - y % 1)) * m / n
    cislo = rada * n + sloupec
    okraj = okraj + sum_(nahoda + 1, 3, 20, .8) * .0012
    kamen = stupen(okraj - spara_m, .006)
    kupole = np.sqrt(stupen(okraj - spara_m * .5, .5 * m / n))
    jas = np.clip(r.normal(.5, rozptyl, n * n), .24, .78)[cislo]
    teplo = r.normal(0, .035, n * n)[cislo][..., None] * np.array([1, .15, -1.1]) + 1
    jemny = sum_(nahoda + 3, 2, 9, .5)
    sklon = r.normal(0, .0016, n * n)[cislo]                         # každá kostka sedí o chlup jinak vysoko
    spara = .19 + jemny * .05
    povrch(jmeno, kupole * oblouk_m + kamen * .003 + sklon * kamen + jemny * .0005, spara * (1 - kamen) + (jas + jemny * .05) * kamen,
           .45 + .55 * np.minimum(kamen, .4 + .6 * kupole), .92 - .24 * kupole * kamen + jemny * .04, 1 + (teplo - 1) * kamen[..., None])


def dlazdice():
    m = METRU["dlazdice"]
    spara, r = dlazdicky(.3, .3, m, 0, 31)
    jemny, hruby, skvrny = sum_(32, 2, 10, .5), sum_(33, 10, 90), sum_(34, 100, 600, 1.3)
    deska = stupen(spara - .0025 + hruby * .0008, .0035)
    nerovne = (np.random.default_rng(35).random(64)[(r * 63).astype(int)] - .5) * .003
    povrch("dlazdice", deska * (.006 + nerovne) + jemny * .0005, (.47 + (r - .5) * .13 + hruby * .035 + jemny * .035 + skvrny * .05) * (.42 + .58 * deska),
           .5 + .5 * deska, .88 - .07 * deska + jemny * .04)


def trava():
    """Stébla nakreslená od spodních tmavých po horní světlá."""
    m, nasobek = METRU["trava"], 2
    r, velikost = np.random.default_rng(41), N * nasobek
    vyska = Image.new("F", (velikost, velikost), 0.0)
    odstin = Image.new("F", (velikost, velikost), 0.0)
    kv, ko = ImageDraw.Draw(vyska), ImageDraw.Draw(odstin)
    pocet = 85000
    trs = sum_(42, 25, 200, 1.0)
    x, y = r.random((2, pocet)) * velikost
    uhel = r.random(pocet) * 2 * np.pi
    delka = r.uniform(.022, .062, pocet) / m * velikost
    nahore = np.linspace(.12, 1, pocet) * r.uniform(.75, 1, pocet)
    nahore *= .8 + .2 * trs[(y / nasobek).astype(int) % N, (x / nasobek).astype(int) % N]
    druh = r.random(pocet)
    dx, dy = np.cos(uhel) * delka, np.sin(uhel) * delka
    sire = r.integers(3, 6, pocet)
    for i in range(pocet):
        for px in ((0, velikost) if x[i] < 160 else (0, -velikost) if x[i] > velikost - 160 else (0,)):
            for py in ((0, velikost) if y[i] < 160 else (0, -velikost) if y[i] > velikost - 160 else (0,)):
                a = (x[i] + px, y[i] + py, x[i] + px + dx[i], y[i] + py + dy[i])
                kv.line(a, fill=float(nahore[i]), width=int(sire[i]))
                ko.line(a, fill=float(druh[i]), width=int(sire[i]))
    zmensi = lambda o: np.asarray(o.resize((N, N), Image.BOX))
    v, d = zmensi(vyska), zmensi(odstin)[..., None]
    zluta = np.clip((d - .8) / .2, 0, 1)                              # sem tam suché stéblo
    barvy = np.array([1, 1, 1]) * (1 - zluta) + np.array([1.5, 1.12, .95]) * zluta
    stin = np.clip((v - gaussian_filter(v, 7, mode="wrap")) * 1.1 + .62, .2, 1)
    povrch("trava", gaussian_filter(v, .7, mode="wrap") * .020, (.14 + .52 * v) * (.55 + .45 * stin), .45 + .55 * stin, .93, barvy)


def mlat():
    r = np.random.default_rng(51)
    kaminek, okraj = _bunky(r.random((24000, 2)))
    velky = (r.random(24000) > .72)[kaminek] * stupen(okraj * METRU["mlat"], .003)
    jemny, hruby, skvrny = sum_(52, 2, 7, .3), sum_(53, 8, 80), sum_(54, 90, 600, 1.3)
    povrch("mlat", velky * .003 + jemny * .0009 + hruby * .002, .48 + jemny * .07 + hruby * .035 + skvrny * .05 + velky * (r.normal(.03, .08, 24000)[kaminek]),
           .9 + .1 * velky, .94)


def _sterk(metru, zrno_m, nahoda):
    r, n = np.random.default_rng(nahoda), int((metru / zrno_m) ** 2)
    cislo, okraj = _bunky(r.random((n, 2)))
    okraj = okraj * metru
    kupole = np.sqrt(stupen(okraj, zrno_m * .45))
    vyska = kupole * zrno_m * .42 + r.uniform(0, zrno_m * .35, n)[cislo] * stupen(okraj, .003)
    jas = (np.clip(r.normal(.5, .13, n), .2, .85)[cislo] + sum_(nahoda + 1, 2, 12, .5) * .05) * (.35 + .65 * kupole)
    return gaussian_filter(vyska, 1.6, mode="wrap"), jas, .35 + .65 * kupole


def sterk():
    vyska, jas, stin = _sterk(METRU["sterk"], .034, 61)
    povrch("sterk", vyska * .7, jas, stin, .92)


def obrubnik():
    """Žulové obrubníky po metru: spára jen napříč."""
    x = (np.mgrid[0:N, 0:N][1] + .5) / N * METRU["obrubnik"]
    k_spare = np.minimum(x % 1.0, 1 - x % 1.0)
    r, zrno = np.random.default_rng(71), sum_(72, 2, 5, .2)
    kus = stupen(k_spare - .003, .004)
    jas = np.array([.47, .55])[(x // 1.0).astype(int) % 2] + zrno * .11 + (r.random((N, N)) > .93) * -.12 + sum_(73, 20, 200) * .03
    povrch("obrubnik", kus * .005 + zrno * .0006 + sum_(74, 12, 60) * .0008, jas * (.35 + .65 * kus), .5 + .5 * kus, .8 + zrno * .06)


def cara():
    """Bílá barva místy ošoupaná až na asfalt (modrá složka Vlastností: 1 = barva drží)."""
    jemny, hruby = sum_(81, 2, 10, .5), sum_(82, 10, 160, .9)
    drzi = np.clip((hruby * .9 + jemny * .55 + .62) / .28, 0, 1)
    povrch("cara", drzi * .0012 + jemny * .0005, .5 + jemny * .03 + hruby * .03, 1.0, .62 + .25 * (1 - drzi) + jemny * .04, barveni=.12 + .88 * drzi)


def koleje():
    """Štěrkové lože s betonovými pražci. Kolejnice jsou samostatný model."""
    m = METRU["koleje"]
    vyska, jas, stin = _sterk(m, .045, 91)
    y, x = (np.mgrid[0:N, 0:N] + .5) / N * m
    podel, napric = np.abs(x % (m / 5) - m / 10), np.abs(y - m / 2)
    prazec = stupen(np.minimum(.13 - podel, 1.27 - napric) + sum_(93, 8, 60) * .004, .012)
    beton = .62 + sum_(94, 2, 12, .5) * .05 + sum_(95, 30, 300) * .06
    rez = np.exp(-((napric - .7525) / .11) ** 2)                      # u kolejnic je všechno rezavé a tmavší
    odstin = 1 + (rez * .5)[..., None] * np.array([.22, -.05, -.3])
    povrch("koleje", vyska * .8 * (1 - prazec) + prazec * .05, (jas * (1 - prazec) + beton * prazec) * (1 - .38 * rez), stin * (1 - prazec) + prazec, .9, odstin)


def voda():
    vlny = sum_(101, 14, 60, 1.0) * .010 + sum_(102, 60, 300, 1.2) * .035
    povrch("voda", vlny, np.full((N, N), .5), 1.0, .06)


def skvrny():
    """Pomalé změny jasu na velkých plochách: R po desítkách metrů, G po metrech, B ještě jinak."""
    pole = np.dstack([sum_(111, 90, 700, 1.2), sum_(112, 25, 200, 1.0), sum_(113, 120, 900, 1.4)]) * .5 + .5
    _png(pole, "skvrny", "Vlastnosti")


def hlavni():
    VYSTUP.mkdir(parents=True, exist_ok=True)
    ulohy = [asfalt, lambda: _kameny("kostky", 20, 24, .13, .0035, .008, .085, .5), lambda: _kameny("mozaika", 26, 34, .17, .0025, .004, .10, .5),
             dlazdice, trava, mlat, sterk, obrubnik, cara, koleje, voda, skvrny]
    with ThreadPoolExecutor(4) as vlakna:
        for u in [vlakna.submit(u) for u in ulohy]:
            u.result()
    (VYSTUP / "povrchy.json").write_text(json.dumps(dict(metru=METRU, volne=VOLNE), indent=1), encoding="utf-8")
    return sum(p.stat().st_size for p in VYSTUP.glob("T_*.png")) // 1024


if __name__ == "__main__":
    print("HOTOVO", hlavni(), "kB")
