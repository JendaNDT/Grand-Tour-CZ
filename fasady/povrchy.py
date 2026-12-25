"""Dokončí obrázky pro fasády a střechy:  python fasady/povrchy.py

Nejdřív pusť fasady/atlas.py v Blenderu. Tenhle skript z jeho fotek složí hotové textury a dopočítá opakovatelné povrchy
(omítka, kámen, tašky, plech, lepenka, beton). Povrchy jsou šedé, barvu jim dá až konkrétní dům.
"""
import json
from pathlib import Path

import numpy as np
from PIL import Image

VYSTUP = Path(__file__).resolve().parent.parent / "vystup" / "fasady"
N = 1024
# kolik metrů má jedno opakování textury
METRU = {"omitka": 4.0, "kamen": 2.4, "taska": 1.8, "plech": 2.4, "lepenka": 4.0, "beton": 4.0, "cihla": 3.0}


def na_srgb(x):
    x = np.clip(x, 0, 1)
    return np.where(x <= .0031308, x * 12.92, 1.055 * x ** (1 / 2.4) - .055)


def z_srgb(x):
    return np.where(x <= .04045, x / 12.92, ((x + .055) / 1.055) ** 2.4)


def sum_(semeno, nejmensi, nejvetsi, sklon=1.0):
    """Opakovatelný šum: vlny od `nejvetsi` po `nejmensi` velikost v pixelech, výsledek −1 až 1."""
    r = np.random.default_rng(semeno)
    f = np.hypot(*np.meshgrid(np.fft.fftfreq(N), np.fft.fftfreq(N)))
    filtr = np.where((f >= 1 / nejvetsi) & (f <= 1 / nejmensi), 1 / np.maximum(f, 1e-6) ** sklon, 0)
    v = np.real(np.fft.ifft2(np.fft.fft2(r.normal(size=(N, N))) * filtr))
    return np.clip(v / (3 * v.std()), -1, 1)


def normala(vyska_m, metru):
    """Normálová mapa z výšky v metrech: doprava, dolů, k divákovi (jak chce Unreal)."""
    k = metru / N
    dx = (np.roll(vyska_m, -1, 1) - np.roll(vyska_m, 1, 1)) / (2 * k)
    dy = (np.roll(vyska_m, -1, 0) - np.roll(vyska_m, 1, 0)) / (2 * k)
    n = np.dstack([-dx, -dy, np.ones_like(dx)])
    return n / np.linalg.norm(n, axis=2, keepdims=True) * .5 + .5


def uloz(jmeno, barva, norm, zastineni, drsnost, omitka):
    def png(pole, pripona):
        Image.fromarray((np.clip(pole, 0, 1) * 255).round().astype("uint8")).save(VYSTUP / f"T_{jmeno}_{pripona}.png", optimize=True)
    png(barva, "Barva")
    png(norm, "Normala")
    png(np.dstack(np.broadcast_arrays(zastineni, drsnost, omitka)), "Vlastnosti")


def povrch(jmeno, vyska, jas, zastineni, drsnost, teplo=0.0):
    """`jas` je lineární odraz kolem 0,5 – materiál ho v Unrealu vynásobí dvojnásobkem barvy domu."""
    jas = jas * (.5 / jas.mean())
    barva = na_srgb(np.dstack([jas * (1 + teplo), jas, jas * (1 - teplo)]))
    uloz(jmeno, barva, normala(vyska, METRU[jmeno]), zastineni, drsnost, 1.0)


def stupen(vzdalenost, sire):
    return np.clip(vzdalenost / sire, 0, 1)


def dlazdicky(sirka, vyska, metru, posun=.5, nahoda=1):
    """Vazba bloků: vrátí vzdálenost k nejbližší spáře a náhodné číslo každého bloku."""
    k = metru / N
    y, x = np.mgrid[0:N, 0:N] * k + k / 2
    rada = (y // vyska).astype(int)
    xs = x + (rada % 2) * sirka * posun
    sloupec = (xs // sirka).astype(int) % round(metru / sirka)
    fx, fy = xs % sirka, y % vyska
    r = np.random.default_rng(nahoda).random((rada.max() + 1, sloupec.max() + 1))
    return np.minimum(np.minimum(fx, sirka - fx), np.minimum(fy, vyska - fy)), r[rada, sloupec]


def opakovatelne():
    jemny, hruby, skvrny = sum_(1, 2, 12, .6), sum_(2, 8, 90), sum_(3, 90, 600, 1.4)

    povrch("omitka", jemny * .0012 + hruby * .0018, .5 + jemny * .03 + hruby * .025 + skvrny * .05, 1 - np.clip(-jemny, 0, 1) * .12, .88 + jemny * .05)

    spara, r = dlazdicky(.6, .3, METRU["kamen"], nahoda=4)
    blok = stupen(spara - .006, .014)
    povrch("kamen", blok * .016 + jemny * .002 * blok, (.42 + r * .16 + hruby * .05 + jemny * .04) * (.62 + .38 * blok), .6 + .4 * blok, .84 + jemny * .06, .02)

    spara, r = dlazdicky(2.0, 1.0, METRU["beton"], 0, 6)
    deska = stupen(spara - .004, .01)
    povrch("beton", deska * .006 + jemny * .001 + hruby * .001, (.5 + (r - .5) * .05 + skvrny * .09 + hruby * .04 + jemny * .02) * (.8 + .2 * deska), .8 + .2 * deska, .86 + jemny * .05)

    # bobrovka: řady tašek s oblým koncem, každá druhá řada o půl tašky posunutá
    k, sire, rozestup = METRU["taska"] / N, .18, .15
    y, x = np.mgrid[0:N, 0:N] * k + k / 2
    rad, sloupcu = round(METRU["taska"] / rozestup), round(METRU["taska"] / sire)
    rada = (y // rozestup).astype(int)

    def taska(ktera):
        xs = x + (ktera % 2) * sire / 2
        stred = xs % sire - sire / 2
        konec = (ktera + 1) * rozestup - (1 - np.sqrt(np.clip(1 - (stred / (sire / 2 * 1.02)) ** 2, 0, 1))) * .055
        return stred, konec, (xs // sire).astype(int) % sloupcu
    s0, konec0, c0 = taska(rada)
    horni = y < konec0              # taška horní řady tu ještě překrývá tu pod ní
    s1, konec1, c1 = taska(rada + 1)
    stred, konec = np.where(horni, s0, s1), np.where(horni, konec0, konec1)
    ktera, sloupec = np.where(horni, rada, rada + 1) % rad, np.where(horni, c0, c1)
    r = np.random.default_rng(7).random((rad, sloupcu))[ktera, sloupec]
    podel = 1 - (konec - y) / (rozestup + .055)                    # 0 nahoře, 1 u spodního okraje tašky
    okraj = stupen(sire / 2 - np.abs(stred), .006)
    stin = np.where(horni, 1.0, stupen(y - konec0, .02) * .45 + .55)
    povrch("taska", podel * .014 * okraj + jemny * .0006, (.36 + r * .26 + hruby * .05 + jemny * .03) * (.7 + .3 * okraj) * stin,
           np.minimum(stin, .7 + .3 * okraj), .78 + jemny * .06 - r * .06, .03)

    x_drazka = np.abs((x * METRU["plech"] / METRU["taska"]) % .6 - .3)
    drazka = np.clip(1 - x_drazka / .018, 0, 1)
    vlny = sum_(9, 120, 500, 1.2)
    povrch("plech", drazka * .025 + vlny * .0025, .5 + skvrny * .07 + hruby * .02 + drazka * .06, 1 - np.clip(1 - np.abs(x_drazka - .03) / .02, 0, 1) * .3, .46 + hruby * .06)

    y4 = y * METRU["lepenka"] / METRU["taska"]
    pas = (y4 % 1.0)
    preplat = stupen(pas, .012)
    r = np.random.default_rng(11).random(4)[(y4 // 1.0).astype(int) % 4]
    zrno = sum_(12, 2, 5, .2)
    povrch("lepenka", preplat * .004 * (1 - pas) + zrno * .0012 + vlny * .002, (.46 + r * .06 + skvrny * .12 + hruby * .05 + zrno * .06) * (.72 + .28 * preplat), .7 + .3 * preplat, .93)


def z_blenderu():
    for zdroj, jmeno in (("fasada", "fasada"), ("cihla", "cihla")):
        nacti = lambda k: np.asarray(Image.open(VYSTUP / f"{zdroj}_{k}.png").convert("RGB")).astype(np.float32) / 255
        barva, vlastnosti, norm = nacti("barva"), nacti("vlastnosti"), nacti("normala")
        stin = Image.open(VYSTUP / f"{zdroj}_zastineni.png").convert("L").resize(barva.shape[1::-1], Image.BICUBIC)
        stin = np.asarray(stin).astype(np.float32) / 255
        stin = np.clip(stin / np.percentile(stin, 90), 0, 1)
        barva = na_srgb(z_srgb(barva) * (.35 + .65 * stin)[..., None])       # hloubka je vidět i ve stínu
        uloz(jmeno, barva, norm, stin, vlastnosti[..., 1], vlastnosti[..., 2] if jmeno == "fasada" else 1.0)
        for k in ("barva", "vlastnosti", "normala", "zastineni"):
            (VYSTUP / f"{zdroj}_{k}.png").unlink()
    (VYSTUP / "fasada_svit.png").replace(VYSTUP / "T_fasada_Svit.png")


if __name__ == "__main__":
    z_blenderu()
    opakovatelne()
    (VYSTUP / "povrchy.json").write_text(json.dumps(METRU, indent=1), encoding="utf-8")
    print("HOTOVO", sum(p.stat().st_size for p in VYSTUP.glob("T_*.png")) // 1024, "kB")
