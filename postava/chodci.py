"""Vyrobí lidi do ulic: osm postav na stejné kostře jako hráč (postava/clovek.py), takže chodí jeho pohyby. Nic cizího.

Spuštění:  blender --background --factory-startup --python postava/chodci.py [-- --kdo zena_kabat,muz_svetr] [--obrazky SLOŽKA --jen postoj,tvar,kroky]
Výsledek je ve vystup/postava/chodci: jeden model FBX na postavu. Barvy oblečení, vlasů a kůže vybírá až materiál v Unrealu
(do_unrealu/provoz.py) pro každého člověka zvlášť. Centimetry, X = dopředu, Y = doleva, Z = nahoru.
"""
import math
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import clovek as C  # noqa: E402
from clovek import elipsoid, koule, krivka, kuzel, orez, pas, plynule, slij, sum_, trup, zrcadlo  # noqa: E402

CIL = C.CIL / "chodci"
C.LATKY.update({"Svrsek": ((0.10, 0.16, 0.24), 0.9), "Doplnek": ((0.30, 0.05, 0.05), 0.85), "VlasySede": ((0.42, 0.41, 0.40), 0.6)})


# ---------------------------------------------------------------- oblečení

def _vetsi(f, o):
    return lambda z: f(z) + o


def _trup(tl, od, kapsa=False, prosivani=0.0):
    """Trup oblečení: tl = o kolik je volnější než mikina, od = kde dole končí."""
    s, h = _vetsi(C.MIKINA_S, tl), _vetsi(C.MIKINA_H, tl)

    def f(p):
        z = p[..., 2]
        t = trup(p, s, h, C.MIKINA_X) - 0.40 * pas(z, 93, 125, 10) * sum_(p * [1, 1, 1.8], 14, 31)
        t = t - prosivani * (np.abs(np.sin((z - od) * math.pi / 7.5)) ** 0.6 - 0.6)
        t = t + 0.22 * np.exp(-(p[..., 1] / 0.35) ** 2) * (p[..., 0] > 3) * (tl > 0.3)             # zapínání
        return orez(orez(t, od - z, 1.0), z - 149.5, 1.5)
    return f


def _rukav(tl, prosivani=0.0):
    def f(p):
        q = zrcadlo(p)
        k = slij(kuzel(q, C.RAMENO, C.LOKET, 6.6 + tl, 5.7 + tl), kuzel(q, C.LOKET, C.ZAPESTI - 1.0 * C.SM, 5.7 + tl, 4.3 + tl * 0.7), 2.0)
        podel = (q - C.LOKET) @ C.SM
        k = k - prosivani * (np.abs(np.sin(podel * math.pi / 7.0)) ** 0.6 - 0.6) - 0.30 * pas(podel, -10, 18, 8) * sum_(q, 8, 33) * (prosivani == 0)
        return orez(k, podel - 24.2, 0.8)
    return f


def _limec(vyska, polomer=7.7, tl=0.75):
    def f(p):
        q = p - [-0.9, 0, 149.6]
        u = math.radians(-20)
        q = np.stack([q[..., 0] * math.cos(u) + q[..., 2] * math.sin(u), q[..., 1], -q[..., 0] * math.sin(u) + q[..., 2] * math.cos(u)], -1)
        return orez(np.abs(np.hypot(q[..., 0] / 1.02, q[..., 1] / 1.05) - polomer) - tl, np.abs(q[..., 2] - vyska / 2 + 1.5) - vyska / 2 - 1.5, 0.7)
    return f


def svrsek(tl=0.0, od=90.5, limec=1.2, prosivani=0.0, telo=None):
    telo, ruk, lim = telo or _trup(tl, od, prosivani=prosivani), _rukav(tl * 0.8, prosivani * 0.8), _limec(limec)

    def f(p):
        k = slij(telo(p), ruk(p), 5.0)
        k = slij(k, kuzel(zrcadlo(p), (-2.0, 5.0, 147.6), (-1.6, 15.5, 144.0), 4.2 + tl * 0.6, 4.9 + tl), 3.0)
        return slij(k, lim(p), 1.2)
    f.__name__ = "svrsek"
    return f


KABAT_S = krivka([(54, 20.6), (70, 20.2), (89, 19.7), (103, 18.3), (112, 17.5), (122, 17.9), (132, 18.9), (139, 18.1), (145, 14.7), (149, 10.9), (153, 7.9)])
KABAT_H = krivka([(54, 16.4), (70, 15.4), (89, 14.2), (103, 13.0), (112, 12.3), (122, 12.6), (132, 12.9), (139, 12.3), (145, 10.9), (149, 9.2), (153, 7.5)])


def telo_kabatu(p):
    z = p[..., 2]
    t = trup(p, KABAT_S, KABAT_H, C.MIKINA_X) - 0.30 * sum_(p * [1, 1, 1.2], 16, 41) - 0.45 * pas(z, 40, 85, 14) * np.sin(np.arctan2(p[..., 1], p[..., 0]) * 9)
    t = t + 0.28 * np.exp(-((p[..., 1] - 1.5) / 0.35) ** 2) * (p[..., 0] > 3)
    pasek = pas(z, 108, 112.5, 0.8) * 0.55
    return orez(orez(t - pasek, 56.0 - z, 0.8), z - 149.5, 1.5)


def vahy_kabatu(p):
    """Nahoře jako mikina, spodek jde s nohama."""
    w = C.vahy("mikina", p)
    paze = plynule((telo_kabatu(p) - _rukav(0.8)(p)) / 7 + 0.5)
    k = 0.88 * plynule((98 - p[:, 2]) / 30) * (1 - paze)
    vlevo = plynule(p[:, 1] / 18 + 0.5)
    w = w * (1 - k)[:, None]
    w[:, C.JMENA.index("stehno_L")] += k * vlevo
    w[:, C.JMENA.index("stehno_R")] += k * (1 - vlevo)
    return w


def kalhoty_pod_kabat(p):
    return orez(C.dziny(p), p[..., 2] - 74, 1.0)


# ---------------------------------------------------------------- vlasy a čepice

def _bez_usi(f, p):
    return orez(f, -(koule(zrcadlo(p), (-0.9, 8.6, 168.3), 2.0)), 0.5)


def _prameny(p, svisle=False):
    smer = p[..., 1] * 1.9 + 0.55 * p[..., 0] + 1.6 * np.sin(p[..., 0] * 0.55 + p[..., 2] * 0.3)
    if svisle:
        smer = np.arctan2(p[..., 1], p[..., 0] + 2) * 13
    return 0.28 * np.sin(smer * 1.5) + 0.18 * np.sin(smer * 3.1) + 0.18 * sum_(p, 3.5, 22)


def vlasy_kratke(p):
    """Krátké bez ofiny."""
    f = C.lebka(p) - 0.45 - 0.35 * np.clip((p[..., 2] - 168) / 8, 0, 1) - 0.5 * _prameny(p)
    return _bez_usi(orez(f, (C.VLASY_DOLE(p[..., 0]) + 0.3 * np.sin(p[..., 1] * 2.2) - p[..., 2]) * 0.62, 0.7), p)


def vlasy_pod_cepici(p):
    return orez(vlasy_kratke(p), p[..., 2] - 173.0, 0.4)


def vlasy_ples(p):
    """Jen po stranách a vzadu."""
    vrch = 171.5 - 0.25 * np.clip(p[..., 0], -6, 6) - p[..., 2]
    return orez(vlasy_kratke(p), -vrch * 0.8, 0.6)


HLADKE_DOLE = krivka([(-11, 161.0), (-7, 161.0), (-4, 164.5), (-2.6, 168.5), (0.2, 171.0), (3.0, 172.0), (4.5, 174.2), (6.5, 176.4), (9.0, 177.4), (12, 177.6)])


def _stazene(p):
    f = C.lebka(p) - 0.55 - 0.25 * np.sin(np.arctan2(p[..., 2] - 171, np.abs(p[..., 1]) + 1) * 26) * 0.6 - 0.12 * sum_(p, 4, 23)
    return _bez_usi(orez(f, (HLADKE_DOLE(p[..., 0]) - p[..., 2]) * 0.62, 0.7), p)


def vlasy_culik(p):
    c = slij(kuzel(p, (-9.3, 0, 174.5), (-14.5, 0, 171.0), 1.7, 2.6), kuzel(p, (-14.5, 0, 171.0), (-14.2, 0, 155.5), 2.6, 0.9), 1.5)
    return slij(_stazene(p), c - 0.25 * np.sin(p[..., 1] * 5 + p[..., 0] * 3), 0.6)


def vlasy_drdol(p):
    b = koule(p, (-9.8, 0, 176.8), 3.7)
    return slij(_stazene(p), b - 0.25 * np.sin(np.arctan2(p[..., 1], p[..., 2] - 176.8) * 5 + p[..., 0] * 2.2), 0.6)


def vlasy_dlouhe(p):
    """Na ramena, s pěšinkou uprostřed."""
    q, z = zrcadlo(p), p[..., 2]
    f = C.lebka(p) - 0.95 - 0.45 * np.clip((z - 168) / 8, 0, 1) + 0.5 * np.exp(-(p[..., 1] / 0.5) ** 2) * (z > 174)
    f = orez(f, (HLADKE_DOLE(p[..., 0]) - 1.0 - z) * 0.62, 0.7)
    bok = slij(kuzel(q, (-1.6, 7.4, 173.0), (-2.4, 8.0, 160.0), 2.2, 2.6), kuzel(q, (-2.4, 8.0, 160.0), (-1.8, 8.2, 148.5), 2.6, 1.7), 2.0)
    vzadu = trup(p, lambda v: v * 0 + 8.6, lambda v: v * 0 + 3.4, krivka([(144, -9.6), (152, -8.2), (160, -6.6), (170, -6.0)]))
    vzadu = orez(orez(vzadu, 144.5 + 0.8 * np.sin(p[..., 1] * 1.3) - z, 1.5), z - 172, 2.0)
    return slij(f, slij(bok, vzadu, 2.0), 1.8) - 0.8 * _prameny(p, True)


def vlasy_vlnite(p):
    """Krátká trvalá."""
    q = p - [-1.0, 0, 170.8]
    vlny = 0.55 * np.sin(q[..., 0] * 1.55) * np.sin(q[..., 1] * 1.55 + 0.8) * np.sin(q[..., 2] * 1.55)
    f = C.lebka(p) - 2.0 - vlny * 1.5
    return orez(f, (krivka([(-12, 160.0), (-6, 160.5), (-3, 162.5), (0, 165.5), (2.6, 169.5), (4.5, 173.5), (6.5, 175.8), (12, 177.0)])(p[..., 0]) - p[..., 2]) * 0.62, 0.8)


def cepice(p):
    z = p[..., 2] + 0.10 * p[..., 0]
    zebra = 0.16 * np.cos(np.arctan2(p[..., 1], p[..., 0] + 0.8) * 46)
    f = slij(C.lebka(p) - 1.25, elipsoid(p, (-2.4, 0, 177.0), (7.4, 6.4, 6.6)), 2.0) - zebra
    lem = orez(C.lebka(p) - 1.95 - zebra, np.abs(z - 173.4) - 2.3, 0.6)
    return np.minimum(orez(f, 172.4 - z, 0.5), lem)


def vousy(p):
    q, z = zrcadlo(p), p[..., 2]
    f = C.oblicej(p) - 0.42 - 0.10 * sum_(p, 1.6, 51)
    kraj = np.maximum(z - krivka([(-1.5, 167.0), (1.0, 165.4), (3.5, 164.2), (6.0, 164.7), (9.0, 164.95), (12, 165.0)])(p[..., 0]), 157.4 - z + np.clip(4 - p[..., 0], 0, 5) * 0.6)
    pusa = -elipsoid(q, (9.0, 0, 163.05), (3.2, 2.7, 0.95))
    return orez(orez(orez(f, kraj * 0.8, 0.4), pusa, 0.3), -0.6 - p[..., 0], 0.4)


def knir(p):
    return orez(vousy(p), np.maximum(163.4 - p[..., 2], np.abs(p[..., 1]) - 3.0), 0.3)


def bryle(p):
    q = zrcadlo(p)
    kolem = np.hypot((q[..., 1] - 3.25) / 1.12, (q[..., 2] - 169.45) / 0.92) - 2.0
    ram = np.hypot(kolem, q[..., 0] - 9.6 + 0.05 * q[..., 1] ** 2) - 0.21
    nozky = kuzel(q, (8.9, 5.55, 170.2), (-1.0, 7.95, 170.0), 0.20, 0.20)
    return np.minimum(np.minimum(ram, nozky), kuzel(q, (9.7, 0, 170.1), (9.55, 1.2, 170.1), 0.2, 0.2))


def batoh(p):
    q, z = zrcadlo(p), p[..., 2]
    def kvadr(c, r, zaobleni):
        d = np.abs(p - np.array(c, float)) - (np.array(r, float) - zaobleni)
        return np.linalg.norm(np.maximum(d, 0), axis=-1) + np.minimum(d.max(-1), 0) - zaobleni
    f = slij(kvadr((-17.6, 0, 124), (6.0, 13.5, 21.5), 5.0), kvadr((-24.2, 0, 116), (3.0, 10.5, 9.5), 2.5), 1.0)
    f = f + 0.25 * np.exp(-((z - 136) / 0.35) ** 2) * (p[..., 0] < -14)
    popruh = None
    body = [(-12.5, 7.5, 141.5), (-5.0, 9.6, 150.9), (3.5, 10.2, 148.9), (10.6, 10.6, 139.5), (12.4, 11.6, 130.0), (9.2, 15.2, 119.0), (-1.0, 18.2, 111.5), (-13.0, 12.5, 108.5)]
    for a, b in zip(body[:-1], body[1:]):
        k = kuzel(q, a, b, 1.35, 1.35)
        popruh = k if popruh is None else slij(popruh, k, 0.6)
    return np.minimum(f, popruh)


# ---------------------------------------------------------------- tvary postavy (posunou hotové body)

def zena(p):
    """Užší ramena a pas, širší boky, menší hlava s jemnější bradou a nosem."""
    x, y, z = p.T.copy()
    s, a = np.sign(y), np.abs(y)
    vys = plynule((z - 84) / 40) * plynule((158 - z) / 8)
    a = a - 1.7 * plynule(a / 14) * vys
    pasu = np.exp(-((z - 110) / 9.0) ** 2) * (a < 24)
    boky = np.exp(-((z - 92) / 9.0) ** 2) * (a < 22)
    a, x = a * (1 - 0.10 * pasu + 0.04 * boky), x * (1 - 0.09 * pasu + 0.02 * boky)
    x = x + 2.6 * np.exp(-((z - 128.5) / 6.2) ** 2 - ((a - 7.2) / 5.4) ** 2) * plynule((x - 3) / 5)
    noha = plynule((80 - z) / 25) * plynule((z - 9) / 12) * (z < 84)
    a, x = 10.0 + (a - 10.0) * (1 - 0.09 * noha), x * (1 - 0.09 * noha)
    x = x - 0.95 * np.exp(-((z - 153.8) / 1.5) ** 2 - (a / 1.4) ** 2) * (x > 2)             # bez ohryzku
    hl = plynule((z - 154) / 6)
    x, a, z = x * (1 - 0.045 * hl), a * (1 - 0.045 * hl), z + (156 - z) * 0.045 * hl
    celist = hl * plynule((165 - z) / 6) * (a < 8) * (x > -3.5)
    a = a * (1 - 0.09 * celist)
    x = np.where((x > 8.9) & (a < 1.9) & (z > 163.8) & (z < 170), 8.9 + (x - 8.9) * 0.70, x)
    krk = plynule((z - 148) / 3) * plynule((160 - z) / 4) * (a < 7)
    return np.column_stack([x * (1 - 0.08 * krk), s * a * (1 - 0.10 * krk), z])


def _bricho(o):
    def f(p):
        x, y, z = p.T.copy()
        k = np.exp(-((z - 107) / 12.0) ** 2) * (np.abs(y) < 25)
        x = x + o * k * plynule((x - 1) / 9) * np.sqrt(np.clip(1 - (y / 21) ** 2, 0, 1))
        return np.column_stack([x, y * (1 + 0.012 * o * k), z])
    return f


def _hubenejsi(p):
    x, y, z = p.T.copy()
    k = pas(z, 98, 140, 14) * (np.abs(y) < 24)
    return np.column_stack([x * (1 - 0.06 * k), y * (1 - 0.05 * k), z])


def starsi_zena(p):
    return _bricho(2.6)(zena(p))


# ---------------------------------------------------------------- kdo z čeho je

def _cast(jmeno, **zmeny):
    """Část hráče, jen z hrubší sítě: lidí je vidět hodně najednou."""
    hrubsi = {"mikina": (1.05, .16), "lem": (.60, .18), "dziny": (1.05, .14), "boty": (.68, .18), "podrazka": (.70, .15), "hlava": (.38, .17),
              "vlasy": (.55, .20), "oboci": (.14, .14), "rty": (.14, .14), "ruka": (.55, .24), "tkanicky": (.30, .14)}
    j, f, od, do, h, r, latka, hladit = next(c for c in C.CASTI if c[0] == jmeno)
    h, r = hrubsi[jmeno]
    return (j, zmeny.get("f", f), od, do, h, r, zmeny.get("latka", latka), hladit, *([zmeny["vazba"]] if "vazba" in zmeny else []))


def _spolecne(vlasy="Vlasy"):
    return [_cast("boty"), _cast("podrazka"), _cast("hlava"), _cast("oboci", latka=vlasy), _cast("rty"), _cast("ruka")]


VYREZ = ((-22, -56, 76), (22, 56, 160))
HLAVA = ((-19, -13, 140), (15, 13, 188))


def _svrsek(f):
    return ("svrsek", f, *VYREZ, 1.05, .16, "Svrsek", 6, "mikina")


def _vlasy(f, latka="Vlasy", ratio=.20):
    return ("vlasy", f, *HLAVA, .55, ratio, latka, 0)


def _navic(jmeno, f, latka, h=.30, ratio=.16, vyrez=HLAVA, vazba="vlasy"):
    return (jmeno, f, *vyrez, h, ratio, latka, 0, vazba)


BUNDA = dict(tl=1.6, od=84.0, limec=5.0, prosivani=1.0)
KABAT = ("kabat", svrsek(tl=0.9, limec=3.6, telo=telo_kabatu), (-24, -56, 53), (24, 56, 160), 1.15, .17, "Svrsek", 6, vahy_kabatu)
POD_KABAT = ("kalhoty", kalhoty_pod_kabat, (-19, -23, 1), (17, 23, 80), 1.05, .14, "Dziny", 6, "dziny")

LIDE = {       # jméno: (části, tvar)
    "muz_mikina": ([_cast("mikina", latka="Svrsek"), _cast("tkanicky"), _cast("lem", latka="Svrsek"), _cast("dziny"), _cast("vlasy"), *_spolecne()], None),
    "muz_perova": ([_svrsek(svrsek(**BUNDA)), _cast("dziny"), _navic("cepice", cepice, "Doplnek", .55), _vlasy(vlasy_pod_cepici), _navic("vousy", vousy, "Vlasy"), *_spolecne()], None),
    "muz_svetr": ([_svrsek(svrsek(tl=-0.3)), _cast("dziny"), _vlasy(vlasy_kratke), _navic("bryle", bryle, "Zornice", .22, .24), *_spolecne()], _hubenejsi),
    "muz_starsi": ([_svrsek(svrsek(tl=0.7, od=85, limec=2.6)), _cast("dziny"), _vlasy(vlasy_ples, "VlasySede"), _navic("knir", knir, "VlasySede"),
                    *_spolecne("VlasySede")], _bricho(6.0)),
    "zena_kabat": ([KABAT, POD_KABAT, _vlasy(vlasy_dlouhe), *_spolecne()], zena),
    "zena_svetr": ([_svrsek(svrsek(tl=-0.5)), _cast("dziny"), _vlasy(vlasy_culik),
                    ("batoh", batoh, (-30, -22, 98), (18, 22, 156), .85, .16, "Doplnek", 0, "tkanicky"), *_spolecne()], zena),
    "zena_perova": ([_svrsek(svrsek(**BUNDA)), _cast("dziny"), _vlasy(vlasy_drdol), *_spolecne()], zena),
    "zena_starsi": ([KABAT, POD_KABAT, _vlasy(vlasy_vlnite, "VlasySede"), _navic("bryle", bryle, "Zornice", .22, .24), *_spolecne("VlasySede")], starsi_zena),
}


def hlavni():
    a = sys.argv
    kdo = a[a.index("--kdo") + 1].split(",") if "--kdo" in a else list(LIDE)
    slozka = a[a.index("--obrazky") + 1] if "--obrazky" in a else None
    CIL.mkdir(parents=True, exist_ok=True)
    for jmeno in kdo:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        sc = bpy.context.scene
        sc.unit_settings.scale_length = 0.01
        sc.render.fps = C.SNIMKU
        casti, tvar = LIDE[jmeno]
        arm, m = C.kostra(), C.model(casti, "SKM_" + jmeno, tvar)
        m.parent = arm
        m.modifiers.new("kostra", "ARMATURE").object = arm
        print(f"CHODEC {jmeno}: {sum(len(p.vertices) - 2 for p in m.data.polygons)} trojúhelníků, rozměry {[round(d) for d in m.dimensions]} cm")
        if slozka:
            C.obrazky(slozka, arm)
            for soubor in Path(slozka).glob("clovek_*.png"):
                soubor.replace(soubor.with_name(f"{jmeno}_{soubor.name[7:]}"))
            for soubor in Path(slozka).glob("A_Chuze_*.png"):
                soubor.replace(soubor.with_name(f"{jmeno}_{soubor.name}"))
        else:
            C.CIL = CIL
            C.uloz("SKM_" + jmeno, [arm, m])


if __name__ == "__main__":
    hlavni()