"""Obrázky povrchů historických staveb: pískovcové kvádry, tesaný kámen, omítka, břidlice, plech, dřevo, dlažby a olovem spojovaná okna.

    python pamatky/povrchy.py

Všechno je spočítané, žádná fotka. Obrázky jsou šedé s průměrem 0,5, barvu jim dá až konkrétní stavba (je v bodech modelu).
Výsledek je ve vystup/pamatky: T_pam_<povrch>_Barva, _Normala a _Vlastnosti (R = zastínění, G = drsnost, B = kovovost).
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter

KOREN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOREN))
from fasady import povrchy as P  # noqa: E402

VYSTUP = KOREN / "vystup" / "pamatky"
# kolik metrů má jedno opakování obrázku a kolik má obrázek bodů
METRU = {"kvadry": 5.4, "zdivo": 4.8, "kamen": 3.0, "omitka": 5.0, "bridlice": 2.4, "plech": 3.6, "drevo": 1.6, "sklo": 1.5, "zed": 6.0, "podlaha": 6.4, "dlazdice": 4.0,
         "vitraz": 1.0, "vitraz_svetla": 1.0}       # vitráže mají souřadnice rovnou v násobcích obrázku
N = 2048
POLOVICNI = ("omitka", "kamen", "bridlice", "plech", "drevo", "sklo", "zed", "podlaha", "dlazdice")       # těmhle stačí 1024 bodů, projekt je pak o polovinu menší


def _png(pole, jmeno, pripona):
    if jmeno in POLOVICNI:
        pole = pole.reshape(N // 2, 2, N // 2, 2, 3).mean((1, 3))
    Image.fromarray((np.clip(pole, 0, 1) * 255).round().astype("uint8")).save(VYSTUP / f"T_pam_{jmeno}_{pripona}.png", compress_level=6)


def povrch(jmeno, vyska_m, jas, zastineni, drsnost, odstin=(1, 1, 1), kov=0.0):
    barva = np.broadcast_to(np.asarray(jas)[..., None] * odstin, (N, N, 3))
    barva = barva * (.5 / barva.mean((0, 1)))
    _png(P.na_srgb(barva), jmeno, "Barva")
    _png(P.normala(vyska_m, METRU[jmeno]), jmeno, "Normala")
    _png(np.dstack([np.broadcast_to(v, (N, N)) for v in (zastineni, drsnost, kov)]), jmeno, "Vlastnosti")


def _mrizka(m):
    y, x = (np.mgrid[0:N, 0:N] + .5) / N * m
    return x, y


def zdivo(m, rad, delka, nahoda, rozptyl):
    """Řádkové zdivo: řady různě vysoké, kvádry různě dlouhé. Vrátí vzdálenost ke spáře, číslo kvádru a polohu v kvádru."""
    r = np.random.default_rng(nahoda)
    x, y = _mrizka(m)
    vysky = r.uniform(1 - rozptyl, 1 + rozptyl, rad)
    hrany = np.concatenate([[0], np.cumsum(vysky)]) * m / vysky.sum()
    x = x + P.sum_(nahoda + 1, 30, 300) * .004
    yy = y + P.sum_(nahoda + 2, 60, 700) * .006
    yy = yy % m
    rada = np.clip(np.searchsorted(hrany, yy, "right") - 1, 0, rad - 1)
    okraj = np.minimum(yy - hrany[rada], hrany[rada + 1] - yy)
    cislo, fx = np.zeros((N, N), int), np.zeros((N, N))
    for i in range(rad):
        kusu = max(int(round(m / delka)), 2)
        d = r.uniform(.62, 1.45, kusu)
        h = np.cumsum(d) * m / d.sum() + r.uniform(0, m)
        h = np.sort(h % m)
        maska = rada == i
        q = x[maska] % m
        j = np.searchsorted(h, q, "right")
        leva, prava = np.where(j > 0, h[j - 1], h[-1] - m), np.where(j < kusu, h[j % kusu], h[0] + m)
        okraj[maska] = np.minimum(okraj[maska], np.minimum(q - leva, prava - q))
        cislo[maska] = i * 40 + j % kusu
        fx[maska] = (q - leva) / (prava - leva)
    return okraj, cislo, fx, (yy - hrany[rada]) / (hrany[rada + 1] - hrany[rada])


def kvadry():
    """Pískovcové kvádry: většina ztmavlá stářím, některé vyměněné za světlé, spáry zatřené světlou maltou."""
    m, r = METRU["kvadry"], np.random.default_rng(11)
    okraj, c, fx, fy = zdivo(m, 13, .74, 12, .16)
    pocet = 13 * 40
    jemny, hruby, skvrny = P.sum_(13, 2, 12, .5), P.sum_(14, 14, 160), P.sum_(15, 160, 1400, 1.2)
    okraj = okraj + hruby * .0025 + jemny * .0010
    kamen = P.stupen(okraj - .006, .010)
    jas = r.choice([.33, .39, .44, .50, .56, .64, .76], pocet, p=[.09, .18, .24, .24, .15, .07, .03]) * r.uniform(.93, 1.07, pocet)
    teplo = np.clip(r.normal(.004, .030, pocet), -.035, .09)[c][..., None] * np.array([1.0, .1, -1.2]) + 1
    sklon = (r.normal(0, .0022, pocet)[c] * (fx - .5) + r.normal(0, .0022, pocet)[c] * (fy - .5)) * kamen
    dolicky = np.clip(P.sum_(16, 5, 26, .3) - .33, 0, 1) * r.uniform(0, 1.6, pocet)[c]
    vrstvy = P.sum_(17, 3, 60, .8) * .5
    lic = jas[c] * (1 + hruby * .16 + jemny * .13 + vrstvy * .05 + skvrny * .14) - dolicky * .12
    # hrany kvádrů jsou obroušené a světlejší, do spár zatéká
    lic *= 1 + .10 * np.exp(-((okraj - .018) / .012) ** 2)
    malta = .60 + jemny * .07 + hruby * .08 + skvrny * .10
    povrch("kvadry", kamen * .010 + sklon + (jemny * .0011 + hruby * .0020 - dolicky * .004) * kamen + r.uniform(0, .004, pocet)[c] * kamen,
           malta * (1 - kamen) + lic * kamen, .62 + .38 * P.stupen(okraj, .02) - dolicky * .2, .90 + jemny * .05, 1 + (teplo - 1) * kamen[..., None])


def zdivo_vez():
    """Hrubší řádkové zdivo věže a presbytáře: kameny s tmavou kůrou a široké světlé spáry."""
    m, r = METRU["zdivo"], np.random.default_rng(81)
    okraj, c, fx, fy = zdivo(m, 14, .56, 82, .22)
    pocet = 14 * 40
    jemny, hruby, skvrny = P.sum_(83, 2, 12, .5), P.sum_(84, 14, 160), P.sum_(85, 160, 1400, 1.2)
    okraj = okraj + hruby * .0090 + jemny * .0025
    kamen = P.stupen(okraj - .017, .010)
    jas = r.choice([.24, .32, .40, .47, .54, .62], pocet, p=[.12, .20, .26, .22, .14, .06]) * r.uniform(.93, 1.07, pocet)
    teplo = np.clip(r.normal(.010, .040, pocet), -.03, .13)[c][..., None] * np.array([1.0, .1, -1.2]) + 1
    kura = np.clip(hruby * .9 + skvrny * .7 + .10, 0, 1) * r.uniform(.2, 1.0, pocet)[c]     # tmavá kůra uprostřed kamene
    lic = jas[c] * (1 + hruby * .20 + jemny * .16) * (1 - .42 * kura * P.stupen(okraj - .03, .05))
    malta = .70 + jemny * .08 + hruby * .10 + skvrny * .08
    vypukly = 1 - np.exp(-np.clip(okraj, 0, None) / .045)
    povrch("zdivo", kamen * .008 + vypukly * .010 + (jemny * .0015 + hruby * .0050) * kamen + r.uniform(0, .006, pocet)[c] * kamen,
           malta * (1 - kamen) + lic * kamen, .66 + .34 * P.stupen(okraj, .03), .92 + jemny * .05, 1 + (teplo - 1) * kamen[..., None])


def kamen():
    """Tesaný pískovec na římsy, kružby a ostění: jemné zrno, stékance a skvrny, spáry jen naznačené."""
    m = METRU["kamen"]
    jemny, hruby, skvrny = P.sum_(21, 2, 9, .4), P.sum_(22, 10, 140), P.sum_(23, 140, 1200, 1.2)
    x, y = _mrizka(m)
    stek = gaussian_filter(np.random.default_rng(24).normal(size=(N, N)), (70, 16), mode="wrap")
    stek = stek / (3 * stek.std())
    kusy = np.minimum(x % 1.0, 1 - x % 1.0)
    spara = P.stupen(kusy - .002, .004)
    odstin = np.random.default_rng(25).uniform(.9, 1.1, 3)[(x // 1.0).astype(int) % 3]
    dolicky = np.clip(P.sum_(26, 5, 22, .3) - .4, 0, 1)
    povrch("kamen", spara * .002 + jemny * .0010 + hruby * .0014 - dolicky * .004, (.5 + jemny * .08 + hruby * .11 + skvrny * .09 + stek * .035 - dolicky * .12) * odstin * (.7 + .3 * spara),
           1 - dolicky * .3, .87 + jemny * .05, 1 + (skvrny * .03)[..., None] * np.array([1, 0, -1.2]))


def omitka():
    jemny, hruby, skvrny = P.sum_(31, 2, 14, .6), P.sum_(32, 14, 180), P.sum_(33, 180, 1500, 1.4)
    stek = gaussian_filter(np.random.default_rng(34).normal(size=(N, N)), (160, 7), mode="wrap")
    stek = stek / (3 * stek.std())
    povrch("omitka", jemny * .0010 + hruby * .0032 + skvrny * .004, .5 + jemny * .02 + hruby * .02 + skvrny * .035 + stek * .035, 1 - np.clip(-hruby, 0, 1) * .1, .9 + jemny * .04)


def bridlice():
    """Břidlicové šupiny v řadách se zkoseným rohem, každá trochu jinak tmavá."""
    m = METRU["bridlice"]
    r = np.random.default_rng(41)
    rad, kusu = 16, 12
    vyska, sire = m / rad, m / kusu
    x, y = _mrizka(m)
    jemny, hruby, skvrny = P.sum_(42, 2, 10, .5), P.sum_(43, 10, 90), P.sum_(44, 150, 1300, 1.3)
    rozh = r.uniform(-.006, .006, (rad, kusu))

    def supina(ktera):
        xs = x + (ktera % 2) * sire / 2
        s = (xs // sire).astype(int) % kusu
        f = xs % sire
        dole = (ktera + 1) * vyska + rozh[ktera % rad, s]
        # spodní hrana je oblouk stoupající k jedné straně, jako u české šablony
        konec = dole - .042 * np.clip((f / sire - .35) / .65, 0, 1) ** 2 - .010 * np.clip((.18 - f / sire) / .18, 0, 1)
        return s, konec, np.minimum(f, sire - f)
    rada = (y // vyska).astype(int)
    s0, k0, o0 = supina(rada)
    s1, k1, o1 = supina(rada + 1)
    horni = y < k0
    s, konec, okraj = np.where(horni, s0, s1), np.where(horni, k0, k1), np.where(horni, o0, o1)
    ktera = np.where(horni, rada, rada + 1) % rad
    odstin = r.uniform(.80, 1.20, (rad, kusu))[ktera, s]
    podel = 1 - (konec - y) / (vyska * 1.35)
    hrana = P.stupen(okraj - .001, .003)
    stin = np.where(horni, 1.0, P.stupen(y - k0, .014) * .5 + .5)
    teplo = r.normal(0, .012, (rad, kusu))[ktera, s][..., None] * np.array([1.0, 0, -1.0]) + 1
    povrch("bridlice", np.clip(podel, 0, 1) * .010 * hrana + jemny * .0005 + hruby * .0010, (.5 * odstin + hruby * .05 + jemny * .03 + skvrny * .015) * (.62 + .38 * hrana) * stin,
           np.minimum(stin, .6 + .4 * hrana), .62 + jemny * .06 + (odstin - 1) * .12, teplo)


def plech():
    """Měděné tabule na báni věže, spojené drážkami, řady vystřídané."""
    m = METRU["plech"]
    r = np.random.default_rng(51)
    x, y = _mrizka(m)
    rad, kusu = 6, 6
    vyska, sire = m / rad, m / kusu
    rada = (y // vyska).astype(int) % rad
    xs = x + (rada % 2) * sire / 2
    s = (xs // sire).astype(int) % kusu
    fx, fy = xs % sire, y % vyska
    svisle, vodorovne = np.minimum(fx, sire - fx), np.minimum(fy, vyska - fy)
    drazka = np.maximum(np.clip(1 - svisle / .012, 0, 1), np.clip(1 - vodorovne / .009, 0, 1) * .7)
    jemny, hruby, vlny, skvrny = P.sum_(52, 2, 16, .6), P.sum_(53, 16, 220), P.sum_(54, 180, 800, 1.2), P.sum_(55, 200, 1600, 1.3)
    stek = gaussian_filter(r.normal(size=(N, N)), (120, 5), mode="wrap")
    stek = stek / (3 * stek.std())
    tabule = r.uniform(.86, 1.14, (rad, kusu))[rada, s]
    povrch("plech", drazka * .014 + vlny * .0035 + hruby * .0008, (.5 * tabule + hruby * .05 + stek * .09 + skvrny * .06 + jemny * .02) * (1 - .22 * np.clip(1 - np.abs(np.minimum(svisle, vodorovne) - .018) / .012, 0, 1)) + drazka * .05,
           1 - np.clip(1 - np.abs(np.minimum(svisle, vodorovne) - .016) / .012, 0, 1) * .3, .55 + hruby * .10 + stek * .06, 1 + (stek * .05)[..., None] * np.array([-.5, .1, .2]))


def drevo():
    """Dubová prkna svisle, s léty a suky."""
    m = METRU["drevo"]
    r = np.random.default_rng(61)
    x, y = _mrizka(m)
    prken = 10
    sire = m / prken
    p = (x // sire).astype(int) % prken
    f = np.minimum(x % sire, sire - x % sire)
    vlny = P.sum_(62, 200, 1400, 1.3) * .035
    leta = np.sin((x + vlny + r.uniform(0, 1, prken)[p]) * 2 * np.pi * np.round(r.uniform(36, 60, prken))[p] / m * 1.0)
    vlakno = gaussian_filter(r.normal(size=(N, N)), (46, 1.2), mode="wrap")
    vlakno = vlakno / (3 * vlakno.std())
    hrana = P.stupen(f - .0015, .004)
    povrch("drevo", hrana * .004 + leta * .0004 + vlakno * .0009, (.5 * r.uniform(.84, 1.16, prken)[p] + leta * .05 + vlakno * .13) * (.45 + .55 * hrana), .5 + .5 * hrana, .66 + vlakno * .12)


def sklo():
    """Olovem spojované tabulky: mříž obdélníků s kosočtvercem uprostřed, každé sklíčko trochu jinak barevné a nakloněné."""
    m = METRU["sklo"]
    r = np.random.default_rng(71)
    x, y = _mrizka(m)
    poli_x, poli_y = 10, 6
    sx, sy = m / poli_x, m / poli_y
    ix, iy = (x // sx).astype(int) % poli_x, (y // sy).astype(int) % poli_y
    fx, fy = x % sx / sx - .5, y % sy / sy - .5
    ko = np.abs(fx) + np.abs(fy) - .5                     # < 0 uvnitř kosočtverce
    mriz = np.minimum((.5 - np.abs(fx)) * sx, (.5 - np.abs(fy)) * sy)
    delka = np.hypot(1 / sx, 1 / sy)
    d = np.minimum(mriz, np.abs(ko) / delka)
    cislo = (iy * poli_x + ix) * 5 + np.where(ko < 0, 0, 1 + (fx > 0) + 2 * (fy > 0))
    pocet = poli_x * poli_y * 5
    olovo = np.clip(1 - np.clip(d - .0028, 0, None) / .0022, 0, 1)
    barvy = np.array([[1, 1, 1], [.86, .98, 1.1], [1.16, 1.04, .72], [.70, .95, .80], [1.25, .72, .62], [.66, .78, 1.3]])[r.choice(6, pocet, p=[.40, .24, .16, .09, .05, .06])]
    jas = r.uniform(.55, 1.45, pocet)
    jemny, hruby = P.sum_(72, 3, 30, .8), P.sum_(73, 60, 500, 1.2)
    ax, ay = r.normal(0, .028, pocet)[cislo], r.normal(0, .028, pocet)[cislo]
    vyska = (ax * (fx * sx) + ay * (fy * sy)) * (1 - olovo) + olovo * .0045 + jemny * .00035 + hruby * .0010
    povrch("sklo", vyska, (.5 * jas[cislo] * (1 + jemny * .10)) * (1 - olovo) + olovo * .22, 1 - olovo * .2, np.where(olovo > .5, .70, .30 + jemny * .06), 1 + (barvy[cislo] - 1) * (1 - olovo)[..., None])


def zed():
    """Kvádry zevnitř: nezvětralé, skoro stejně světlé, s tenkou světlou spárou."""
    m, r = METRU["zed"], np.random.default_rng(91)
    okraj, c, fx, fy = zdivo(m, 12, .86, 92, .12)
    pocet = 12 * 40
    jemny, hruby, skvrny = P.sum_(93, 2, 12, .5), P.sum_(94, 14, 160), P.sum_(95, 160, 1400, 1.2)
    okraj = okraj + hruby * .0014 + jemny * .0006
    kamen_ = P.stupen(okraj - .004, .007)
    jas = .5 * r.normal(1, .055, pocet).clip(.84, 1.14)
    teplo = np.clip(r.normal(0, .012, pocet), -.03, .03)[c][..., None] * np.array([1.0, .1, -1.2]) + 1
    lic = jas[c] * (1 + hruby * .07 + jemny * .07 + skvrny * .09)
    malta = .585 + jemny * .05 + hruby * .05 + skvrny * .05
    povrch("zed", kamen_ * .0045 + (jemny * .0008 + hruby * .0011) * kamen_ + r.uniform(0, .002, pocet)[c] * kamen_, malta * (1 - kamen_) + lic * kamen_,
           .74 + .26 * P.stupen(okraj, .014), .86 + jemny * .05, 1 + (teplo - 1) * kamen_[..., None])


def podlaha():
    """Velké ohlazené kamenné desky, každá trochu jiná, uprostřed vyšlapané do lesku."""
    m, r = METRU["podlaha"], np.random.default_rng(101)
    okraj, c, fx, fy = zdivo(m, 7, 1.05, 102, .16)
    pocet = 7 * 40
    jemny, hruby, skvrny = P.sum_(103, 2, 12, .5), P.sum_(104, 14, 170), P.sum_(105, 200, 1500, 1.3)
    okraj = okraj + hruby * .0022 + jemny * .0006
    deska = P.stupen(okraj - .004, .008)
    jas = .5 * r.normal(1, .12, pocet).clip(.70, 1.34)
    lic = jas[c] * (1 + hruby * .10 + jemny * .05 + skvrny * .14)
    vyslap = np.clip(okraj / .22, 0, 1)
    povrch("podlaha", deska * .004 + (hruby * .0010 + jemny * .0003) * deska + (r.normal(0, .0016, pocet)[c] * (fx - .5) + r.normal(0, .0016, pocet)[c] * (fy - .5)) * deska, .24 * (1 - deska) + lic * deska,
           .62 + .38 * P.stupen(okraj, .014), np.clip(.62 - vyslap * .16 + hruby * .09 + jemny * .05, .2, 1) * deska + .92 * (1 - deska),
           1 + (np.clip(r.normal(0, .022, pocet), -.05, .05)[c] * deska)[..., None] * np.array([1.0, .1, -1.0]))


def dlazdice():
    """Tmavá leštěná dlažba presbytáře na vazbu."""
    m, r = METRU["dlazdice"], np.random.default_rng(111)
    x, y = _mrizka(m)
    rad = 8
    s = m / rad
    j = (y // s).astype(int)
    xs = x + (j % 2) * s / 2
    i = (xs // s).astype(int) % rad
    f, g = xs % s, y % s
    okraj = np.minimum(np.minimum(f, s - f), np.minimum(g, s - g))
    jemny, hruby, zily = P.sum_(112, 2, 14, .6), P.sum_(113, 30, 300), P.sum_(114, 90, 900, 1.0)
    kus = P.stupen(okraj - .0012, .0025)
    zila = np.exp(-(zily / .05) ** 2)
    povrch("dlazdice", kus * .0016 + r.normal(0, .0009, (rad, rad))[j, i] * (f / s - .5) * kus + hruby * .00025, (.5 * r.uniform(.86, 1.16, (rad, rad))[j, i] * (1 + hruby * .16 + jemny * .08) + zila * .06) * (.35 + .65 * kus),
           .8 + .2 * kus, np.clip(.20 + hruby * .08 + jemny * .03, .05, 1) * kus + .8 * (1 - kus))


def _olovo(uzly, tlouska):
    """Tabulky skla kolem zadaných středů (metry, opakuje se do stran). Vrátí číslo tabulky a masku olova."""
    from scipy.spatial import cKDTree
    b, sx, sy = uzly, *ROZMER_VITRAZE
    vse = np.concatenate([b + (i * sx, j * sy) for i in (0, -1, 1) for j in (0, -1, 1)])
    y, x = (np.mgrid[0:N, 0:N] + .5) / N
    x = x * sx + P.sum_(121, 40, 300) * .006
    d, k = cKDTree(vse).query(np.column_stack([x.ravel(), (y * sy).ravel()]), 2, workers=-1)
    mezi = ((d[:, 1] ** 2 - d[:, 0] ** 2) / (2 * np.linalg.norm(vse[k[:, 0]] - vse[k[:, 1]], axis=1))).reshape(N, N)
    return k[:, 0].reshape(N, N) % len(b), np.clip(1 - np.clip(mezi - tlouska, 0, None) / .003, 0, 1)


ROZMER_VITRAZE = 2.6, 10.8                  # obrázek jsou čtyři svislé díly okna po 65 cm, na výšku 10,8 m
RUBIN, KOBALT, ZELENA, ZLUTA, FIALOVA, BILE, PLET, TYRKYS = (.80, .05, .05), (.06, .14, .82), (.07, .48, .16), (1.0, .66, .10), (.40, .10, .50), (.90, .88, .78), (.95, .66, .48), (.12, .55, .66)


def vitraz():
    """Barevná vitráž haly: v každém díle stojí nad sebou tři postavy se svatozáří pod gotickým baldachýnem."""
    r = np.random.default_rng(122)
    sx, sy = ROZMER_VITRAZE
    dil, patro = sx / 4, sy / 3
    # středy tabulek: uprostřed drobná síť, po krajích pravidelná bordura
    uzly = []
    for d in range(4):
        for k in range(int(sy / .105)):
            uzly += [((d + .5) * dil + s * .288, (k + .5) * .105) for s in (-1, 1)]
        for k in range(int(sy / .125)):
            for i in range(4):
                uzly.append(((d + .5) * dil + (-.195 + i * .13 + (k % 2) * .035) + r.normal(0, .016), (k + .5) * .125 + r.normal(0, .02)))
    uzly = np.array(uzly)
    barvy = np.zeros((len(uzly), 3))
    roucha = [RUBIN, KOBALT, ZELENA, FIALOVA, TYRKYS]
    for n, (x, y) in enumerate(uzly):
        d, p = int(x // dil) % 4, int(y // patro) % 3
        X, Y = x - (d + .5) * dil, patro - (y - p * patro)                # Y od spodku patra nahoru
        i = d * 3 + p * 5
        a, b, zem = roucha[i % 5], roucha[(i + 2) % 5], KOBALT if (d + p) % 2 else RUBIN
        sirka = .235 - .10 * np.clip((Y - .45) / 1.65, 0, 1)
        if abs(X) > .25:
            c = (RUBIN, BILE, KOBALT, ZLUTA)[int(y / .105) % 4]
        elif Y < .40:
            c = (ZLUTA, BILE, ZELENA)[r.integers(3)]
        elif Y < 2.12 and abs(X) < sirka:
            c = b if abs(X) < .075 and Y < 1.7 else a
        elif np.hypot(X, Y - 2.27) < .10:
            c = PLET
        elif np.hypot(X, Y - 2.27) < .22:
            c = ZLUTA
        elif Y > 2.62 and abs(X) < (3.50 - Y) * .30:
            c = (ZLUTA, BILE)[r.integers(2)]
        elif Y > 3.42:
            c = BILE
        else:
            c = zem if r.random() > .14 else (FIALOVA, TYRKYS)[r.integers(2)]
        barvy[n] = np.array(c) * r.uniform(.62, 1.25)
    cislo, olovo = _olovo(uzly, .0042)
    zelezo = np.clip(1 - np.abs((((np.mgrid[0:N, 0:N][0] + .5) / N * sy) % .9) - .45) / .014, 0, 1) > .3
    olovo = np.maximum(olovo, zelezo)
    _vitraz("vitraz", barvy, cislo, olovo)


def vitraz_svetla():
    """Světlá okna presbytáře: kosočtverce s barevnými terčíky a úzká barevná bordura."""
    r = np.random.default_rng(132)
    sx, sy = ROZMER_VITRAZE
    dil = sx / 4
    uzly, barvy = [], []
    for d in range(4):
        for k in range(int(sy / .09)):
            for s in (-1, 1):
                uzly.append(((d + .5) * dil + s * .290, (k + .5) * .09))
                barvy.append(np.array((RUBIN, KOBALT, ZLUTA, BILE)[(k + d) % 4]) * r.uniform(.7, 1.1))
        for k in range(int(sy / .15)):
            for i in range(-1, 2):
                X = i * .165 + (k % 2) * .0825 - .04
                if abs(X) > .24:
                    continue
                uzly.append(((d + .5) * dil + X, (k + .5) * .15))
                stred = k % 6 == 3 and abs(X) < .06
                barvy.append(np.array((RUBIN, KOBALT, ZELENA)[(k // 6 + d) % 3] if stred else (1.0, .965, .84)) * r.uniform(.80, 1.12) * (1 if stred else r.choice([1, 1, 1, .85])))
    cislo, olovo = _olovo(np.array(uzly), .0034)
    _vitraz("vitraz_svetla", np.array(barvy), cislo, olovo)


def _vitraz(jmeno, barvy, cislo, olovo):
    jemny, hruby = P.sum_(141, 3, 40, .8), P.sum_(142, 60, 600, 1.2)
    b = barvy[cislo] * (1 + jemny * .16 + hruby * .22)[..., None] * (1 - olovo)[..., None] + olovo[..., None] * .012
    _png(P.na_srgb(np.clip(b, 0, 1)), jmeno, "Barva")
    _png(P.normala(olovo * .004 + jemny * .0005, 2.6), jmeno, "Normala")
    _png(np.dstack([1 - olovo * .3, np.where(olovo > .5, .7, .22), np.zeros((N, N))]), jmeno, "Vlastnosti")


def hlavni():
    VYSTUP.mkdir(parents=True, exist_ok=True)
    puvodni, P.N = P.N, N
    try:
        with ThreadPoolExecutor(4) as vlakna:
            for u in [vlakna.submit(u) for u in (kvadry, zdivo_vez, kamen, omitka, bridlice, plech, drevo, sklo, zed, podlaha, dlazdice, vitraz, vitraz_svetla)]:
                u.result()
    finally:
        P.N = puvodni
    (VYSTUP / "povrchy.json").write_text(json.dumps(dict(metru=METRU), indent=1), encoding="utf-8")
    return sum(p.stat().st_size for p in VYSTUP.glob("T_*.png")) // 1024


if __name__ == "__main__":
    print("HOTOVO", hlavni(), "kB")
