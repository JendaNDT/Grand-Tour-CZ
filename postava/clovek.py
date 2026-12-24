"""Vyrobí hlavní postavu hry: model, kostru, pohyby a obrázky látek. Všechno je spočítané, nic převzaté.

Spuštění:  blender --background --factory-startup --python postava/clovek.py [-- --obrazky SLOŽKA]
Centimetry, X = dopředu, Y = doleva, Z = nahoru, počátek na zemi mezi chodidly.

Tělo je složené ze zaoblených těles (kužely, elipsoidy), která se do sebe plynule slijí. Povrch se z nich vytáhne
jako síť. Pohyby se počítají: chodidlo ve stoji jede po zemi přesně rychlostí postavy, zbytek nohy se dopočítá.
Nastupování do auta se počítá podle vystup/auta/radbuza/mista.json, proto musí auta/radbuza.py proběhnout dřív. Kdy se mají
otevírat dveře a kam se má postava postavit, zapíše skript do nastup.json, který čte do_unrealu/auto.py.
"""
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

CIL = Path(__file__).resolve().parent.parent / "vystup" / "postava"
AUTO = CIL.parent / "auta" / "radbuza"
SNIMKU = 60                       # za sekundu
CHUZE, BEH = 150.0, 500.0         # cm/s, stejné rychlosti má nastavené do_unrealu/hrac.py

LATKY = {       # název: (barva, drsnost) – jen pro náhled v Blenderu, v Unrealu je nastavuje do_unrealu/hrac.py
    "Kuze": ((0.56, 0.31, 0.21), 0.5), "Rty": ((0.42, 0.16, 0.13), 0.45), "Vlasy": ((0.055, 0.030, 0.017), 0.6),
    "Mikina": ((0.42, 0.215, 0.035), 0.9), "Lem": ((0.30, 0.150, 0.025), 0.9), "Dziny": ((0.028, 0.048, 0.095), 0.85),
    "Boty": ((0.62, 0.61, 0.58), 0.6), "Podrazka": ((0.75, 0.74, 0.70), 0.7), "Belmo": ((0.75, 0.73, 0.70), 0.2),
    "Duhovka": ((0.06, 0.13, 0.16), 0.15), "Zornice": ((0.004, 0.004, 0.004), 0.1)}


# ---------------------------------------------------------------- kostra v základním postoji

SM = np.array([0.0, math.sin(math.radians(30)), -math.cos(math.radians(30))])      # paže visí 30 stupňů od těla
RAMENO = np.array([-1.0, 17.6, 142.8])
LOKET = RAMENO + 28.0 * SM
ZAPESTI = LOKET + 25.5 * SM + [1.2, 0, 0]
KYCEL, KOLENO, KOTNIK, BRISKO = np.array([0, 9.3, 93.0]), np.array([0.9, 10.2, 50.5]), np.array([-1.5, 10.8, 9.0]), np.array([12.0, 11.6, 2.5])
KOSTI = {       # název: (začátek, konec, rodič); levé strany, pravé se dopočítají zrcadlově
    "panev": ((0, 0, 97), (0, 0, 106), None), "pater1": ((0, 0, 106), (0, 0, 120), "panev"), "pater2": ((0, 0, 120), (-0.5, 0, 134), "pater1"),
    "hrud": ((-0.5, 0, 134), (-1, 0, 149), "pater2"), "krk": ((-1, 0, 149), (0, 0, 158), "hrud"), "hlava": ((0, 0, 158), (0, 0, 180), "krk"),
    "klic_L": ((0, 3, 144), RAMENO, "hrud"), "paze_L": (RAMENO, LOKET, "klic_L"), "predlokti_L": (LOKET, ZAPESTI, "paze_L"),
    "ruka_L": (ZAPESTI, ZAPESTI + 9 * SM, "predlokti_L"),
    "stehno_L": (KYCEL, KOLENO, "panev"), "lytko_L": (KOLENO, KOTNIK, "stehno_L"), "chodidlo_L": (KOTNIK, BRISKO, "lytko_L"),
    "spicka_L": (BRISKO, BRISKO + [7, 0.4, 0], "chodidlo_L")}
for _k, (_a, _b, _r) in list(KOSTI.items()):
    if _k.endswith("_L"):
        z = np.array([1, -1, 1])
        KOSTI[_k[:-1] + "R"] = (np.array(_a) * z, np.array(_b) * z, _r[:-1] + "R" if _r.endswith("_L") else _r)
JMENA = list(KOSTI)


# ---------------------------------------------------------------- tělesa (vzdálenost od povrchu, uvnitř záporná)

def krivka(body):
    """Hladká křivka přes zadané body, mimo rozsah drží krajní hodnotu."""
    x, y = np.array(sorted(body), float).T
    s = np.gradient(y, x)

    def f(q):
        q = np.clip(q, x[0], x[-1])
        i = np.clip(np.searchsorted(x, q, side="right") - 1, 0, len(x) - 2)
        h = x[i + 1] - x[i]
        t = (q - x[i]) / h
        return (2 * t**3 - 3 * t**2 + 1) * y[i] + (t**3 - 2 * t**2 + t) * h * s[i] + (3 * t**2 - 2 * t**3) * y[i + 1] + (t**3 - t**2) * h * s[i + 1]
    return f


def slij(a, b, k):
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0, 1)
    return b * (1 - h) + a * h - k * h * (1 - h)


def orez(a, b, k):
    return -slij(-a, -b, k)


def koule(p, c, r):
    return np.linalg.norm(p - np.asarray(c, float), axis=-1) - r


def elipsoid(p, c, r, sklon=0.0):
    """`sklon` otáčí kolem osy Y (stupně, kladný = dopředu dolů)."""
    q = p - np.asarray(c, float)
    if sklon:
        u = math.radians(sklon)
        q = np.stack([q[..., 0] * math.cos(u) - q[..., 2] * math.sin(u), q[..., 1], q[..., 0] * math.sin(u) + q[..., 2] * math.cos(u)], -1)
    r = np.asarray(r, float)
    k0, k1 = np.linalg.norm(q / r, axis=-1), np.linalg.norm(q / r**2, axis=-1)
    return k0 * (k0 - 1) / np.maximum(k1, 1e-9)


def kuzel(p, a, b, ra, rb):
    a, b = np.asarray(a, float), np.asarray(b, float)
    u = b - a
    t = np.clip(((p - a) @ u) / (u @ u), 0, 1)
    return np.linalg.norm(p - a - t[..., None] * u, axis=-1) - (ra + (rb - ra) * t)


def trup(p, sirka, hloubka, stred, n=2.4):
    x, y, z = p[..., 0], p[..., 1], p[..., 2]
    w, d = sirka(z), hloubka(z)
    return (((np.abs(y) / w) ** n + (np.abs(x - stred(z)) / d) ** n) ** (1 / n) - 1) * np.minimum(w, d)


def zrcadlo(p):
    return np.stack([p[..., 0], np.abs(p[..., 1]), p[..., 2]], -1)


def sum_(p, meritko, seminko=0):
    """Hladký nepravidelný šum −1 až 1."""
    r = np.random.default_rng(seminko)
    v = 0
    for i in range(6):
        s = r.normal(size=3)
        s /= np.linalg.norm(s)
        v = v + np.sin((p @ s) * 2 * math.pi / (meritko * r.uniform(0.7, 1.5)) + r.uniform(0, 6.3) + 1.3 * np.sin((p @ np.roll(s, 1)) * 2 * math.pi / (meritko * 1.7)))
    return v / 3.2


def pas(v, od, do, prechod):
    return np.clip((v - od) / prechod + 0.5, 0, 1) * np.clip((do - v) / prechod + 0.5, 0, 1)


# ---------------------------------------------------------------- části těla

MIKINA_S = krivka([(89, 18.3), (94, 18.9), (103, 17.8), (112, 16.8), (122, 17.2), (132, 18.2), (139, 17.4), (145, 14.0), (149, 10.2), (153, 7.4)])
MIKINA_H = krivka([(89, 12.9), (94, 13.5), (103, 12.4), (112, 11.6), (122, 11.9), (132, 12.2), (139, 11.6), (145, 10.2), (149, 8.8), (153, 7.2)])
MIKINA_X = krivka([(89, -0.7), (103, 0.5), (112, 0.6), (122, 0.1), (132, -0.5), (140, -1.0), (148, -1.4), (153, -0.8)])


def rukav(p):
    p = zrcadlo(p)
    k = slij(kuzel(p, RAMENO, LOKET, 6.7, 5.9), kuzel(p, LOKET, ZAPESTI - 2.0 * SM, 5.9, 4.9), 2.0)
    podel = (p - LOKET) @ SM
    k = orez(k, podel - 21.4, 1.0)
    # Záhyby: u lokte a nahrnuté nad manžetou.
    return k - 0.40 * pas(podel, 10, 20, 6) * np.sin(podel * 1.55 + 0.35 * p[..., 0]) - 0.32 * pas(podel, -8, 8, 6) * sum_(p, 7, 3)


def telo_mikiny(p):
    t = trup(p, MIKINA_S, MIKINA_H, MIKINA_X)
    z = p[..., 2]
    t = t - 0.45 * pas(z, 93, 112, 8) * sum_(p * [1, 1, 1.9], 13, 5) - 0.25 * sum_(p * [1, 1, 1.4], 20, 6)
    kapsa = pas(z, 98, 113, 1.0) * pas(np.abs(p[..., 1]), -1, 13.5 - np.clip(z - 104, 0, 9) * 0.75, 1.0) * (p[..., 0] > 3)
    return orez(orez(t - 0.55 * kapsa, 90.5 - z, 1.0), z - 149.5, 1.5)


def kapuce(p):
    q = p - [-0.9, 0, 149.2]
    u = math.radians(-22)
    q = np.stack([q[..., 0] * math.cos(u) + q[..., 2] * math.sin(u), q[..., 1], -q[..., 0] * math.sin(u) + q[..., 2] * math.cos(u)], -1)
    limec = np.hypot(np.hypot(q[..., 0] / 1.02, q[..., 1] / 1.05) - 7.9, q[..., 2] * 0.75) - 1.9
    vak = elipsoid(p, (-10.6, 0, 143.0), (4.4, 10.5, 9.0), -14)
    return slij(limec, vak - 0.35 * sum_(p, 9, 8), 3.5)


def mikina(p):
    f = slij(telo_mikiny(p), rukav(p), 5.0)
    f = slij(f, kuzel(zrcadlo(p), (-2.0, 5.0, 147.6), (-1.6, 15.5, 144.0), 4.2, 5.0), 3.0)       # svah od krku k rameni
    return slij(f, kapuce(p), 2.0)


def na_povrchu(f, y, z, ven=0.0, od=20.0):
    """Bod na přední straně tělesa v daném místě, posunutý o `ven` dopředu."""
    x = np.linspace(od, 0, 4001)
    v = f(np.stack([x, np.full_like(x, y), np.full_like(x, z)], -1))
    return np.array([x[np.argmax(v < 0)] + ven, y, z])


def snura(f, p, body, polomery, ven=0.0):
    """Šňůra položená na povrch tělesa přes body (y, z)."""
    b = [na_povrchu(f, y, z, ven) for y, z in body]
    k = None
    for i in range(len(b) - 1):
        d = kuzel(p, b[i], b[i + 1], polomery[i], polomery[i + 1])
        k = d if k is None else slij(k, d, 0.15)
    return k


def tkanicky(p):
    f = lambda q: slij(telo_mikiny(q), kapuce(q), 2.0)
    q = zrcadlo(p)
    s = snura(f, q, [(2.9, 146.0), (3.1, 143.0), (3.3, 140.0), (3.3, 137.0), (3.5, 134.0), (3.4, 131.0)], [0.42] * 6, 0.18)
    return np.minimum(s, snura(f, q, [(3.4, 131.2), (3.4, 129.2)], [0.55, 0.50], 0.2))


def lem(p):
    """Žebrovaný spodní lem a manžety."""
    q, z = zrcadlo(p), p[..., 2]
    zebra = 0.16 * np.cos(np.arctan2(p[..., 1], p[..., 0]) * 90)
    dole = orez(trup(p, lambda v: v * 0 + 18.1, lambda v: v * 0 + 13.0, lambda v: v * 0 - 0.7) - zebra, np.abs(z - 88.6) - 3.1, 0.8)
    a, b = ZAPESTI - 4.6 * SM, ZAPESTI + 0.6 * SM
    u = q - a
    podel = u @ SM
    bok = np.linalg.norm(u - podel[..., None] * SM, axis=-1)
    uhel = np.arctan2(u[..., 0], u @ np.cross(SM, [1, 0, 0]))
    manzeta = orez(bok - 3.9 - 0.13 * np.cos(uhel * 26), np.abs(podel - 2.6) - 2.6, 0.7)
    return np.minimum(dole, manzeta)


def noha(p):
    p = zrcadlo(p)
    z = p[..., 2]
    f = slij(kuzel(p, KYCEL + [0, -0.9, -4], KOLENO, 8.7, 7.0), kuzel(p, KOLENO, KOTNIK + [-0.2, 0, -4], 7.0, 7.1), 2.0)
    f = f - 0.35 * pas(z, 40, 60, 10) * sum_(p * [1, 1, 1.7], 9, 11) - 0.45 * pas(z, 5, 22, 7) * np.sin(z * 0.95 + 0.4 * p[..., 0] + 0.5 * p[..., 1])
    return f - 0.3 * pas(z, 70, 90, 10) * sum_(p * [1, 1, 1.5], 11, 12)


def dziny(p):
    q, z = zrcadlo(p), p[..., 2]
    boky = trup(p, krivka([(78, 12), (84, 15.6), (92, 15.9), (100, 14.6)]), krivka([(78, 8), (84, 10.4), (92, 10.9), (100, 10.0)]), krivka([(80, -0.5), (100, 0)]))
    boky = orez(boky, 80.5 - z, 5.0)
    zadek = koule(q, (-4.4, 6.4, 89.0), 7.9)
    f = slij(slij(boky, zadek, 4.0), noha(p), 3.0)
    vnitrni_sev = 0.18 * np.exp(-((np.abs(q[..., 0]) - 0.2) / 0.35) ** 2) * (z < 78)
    return orez(orez(f - vnitrni_sev, 4.0 - z, 0.5), z - 93.0, 1.0)


def _noha_v_bote(p):
    """Souřadnice podél boty: x od kotníku ke špičce, y napříč."""
    q = zrcadlo(p) - [0, KOTNIK[1], 0]
    u = math.radians(5)
    return np.stack([q[..., 0] * math.cos(u) + q[..., 1] * math.sin(u), -q[..., 0] * math.sin(u) + q[..., 1] * math.cos(u), q[..., 2]], -1)


def boty(p):
    q = _noha_v_bote(p)
    f = slij(kuzel(q, (-4.0, 0, 4.8), (10.5, 0, 4.0), 3.6, 4.1), kuzel(q, (10.5, 0, 4.0), (16.8, -0.3, 3.2), 4.1, 3.0), 2.0)
    f = slij(f, kuzel(q, (-1.9, 0, 6), (-1.6, 0, 10.5), 4.2, 4.2), 2.5)
    f = slij(f, kuzel(q, (1.0, 0, 8.6), (9.5, 0, 5.2), 3.3, 3.0), 2.5)
    for i in range(5):      # tkaničky
        x = 2.2 + 1.65 * i
        f = np.minimum(f, kuzel(q, (x, -2.6, 10.3 - 0.80 * i), (x + 0.4, 2.6, 10.3 - 0.80 * i), 0.42, 0.42) + 0.10 * np.abs(q[..., 1]) ** 1.6 * 0.6)
    return orez(orez(f, 1.6 - q[..., 2], 0.4), q[..., 2] - 10.4, 0.6)


def podrazka(p):
    q = _noha_v_bote(p)
    r = q * [1, 1, 0]
    f = slij(kuzel(r, (-4.7, 0, 0), (4.5, 0.3, 0), 4.3, 4.0), kuzel(r, (4.5, 0.3, 0), (11.5, 0, 0), 4.0, 4.9), 2.0)
    f = slij(f, kuzel(r, (11.5, 0, 0), (16.8, -0.4, 0), 4.9, 3.7), 2.0)
    zdvih = 0.045 * np.clip(q[..., 0] - 11, 0, 20) ** 1.7        # špička se trochu zvedá
    return orez(orez(f, zdvih - q[..., 2], 0.35), q[..., 2] - 2.7 - zdvih, 0.5)


def lebka(p):
    return elipsoid(p, (-0.8, 0, 170.3), (9.4, 7.5, 9.8), 6)


def oblicej(p):
    """Hlava bez rtů a obočí."""
    q = zrcadlo(p)
    f = slij(lebka(p), elipsoid(p, (2.8, 0, 164.6), (6.5, 5.1, 6.8), 8), 3.0)
    f = slij(f, elipsoid(q, (6.5, 0, 160.2), (2.5, 2.3, 2.0)), 2.6)                             # brada
    f = slij(f, kuzel(q, (-1.8, 5.1, 163.9), (4.6, 2.6, 160.2), 1.1, 1.3), 2.4)                 # čelist
    f = slij(f, koule(q, (5.0, 4.1, 166.9), 2.1), 2.4)                                         # lícní kost
    f = slij(f, kuzel(q, (8.0, 0.8, 171.6), (6.3, 4.7, 171.9), 0.95, 0.9), 1.6)                 # nadočnicový oblouk
    f = orez(f, -elipsoid(q, (9.6, 3.2, 169.6), (1.9, 2.0, 1.35)), 1.1)                         # oční důlek
    vicka = orez(koule(q, (7.15, 3.15, 169.65), 1.50), -elipsoid(q, (8.7, 3.2, 169.57), (1.4, 1.25, 0.41)), 0.14)
    f = slij(f, vicka, 0.35)
    f = slij(f, elipsoid(q, (7.3, 0, 163.3), (2.1, 3.4, 2.5)), 2.2)                             # kolem úst
    f = slij(f, kuzel(p, (8.6, 0, 171.0), (10.7, 0, 167.1), 0.60, 0.92), 1.3)                   # hřbet nosu
    f = slij(f, koule(p, (10.85, 0, 166.8), 0.95), 0.8)
    f = slij(f, elipsoid(q, (9.8, 1.10, 166.5), (1.05, 0.70, 0.70)), 0.55)                      # chřípí
    f = orez(f, -elipsoid(q, (10.2, 0.68, 165.8), (0.60, 0.32, 0.45)), 0.2)
    ucho = orez(elipsoid(q, (-0.9, 7.75, 168.4), (1.9, 0.95, 3.05), -12), -elipsoid(q, (-0.4, 8.85, 168.8), (1.15, 0.75, 1.9), -12), 0.35)
    f = slij(f, ucho, 0.5)
    krk = kuzel(p, (-2.0, 0, 145), (-0.7, 0, 160), 5.9, 5.2)
    return orez(slij(slij(f, krk, 2.6), koule(p, (4.35, 0, 153.8), 0.6), 2.2), 145.0 - p[..., 2], 1.0)


def rty(p):
    q = zrcadlo(p)
    horni = snura(oblicej, q, [(0.0, 163.42), (0.75, 163.60), (1.6, 163.34), (2.45, 163.02)], [0.30, 0.32, 0.26, 0.12], -0.10)
    dolni = snura(oblicej, q, [(0.0, 162.62), (1.0, 162.66), (1.8, 162.80), (2.40, 163.00)], [0.38, 0.36, 0.26, 0.12], -0.10)
    return np.minimum(horni, dolni)


def hlava(p):
    return oblicej(p) + 0.12 * np.exp(-((p[..., 2] - 163.04) / 0.25) ** 2) * (np.abs(p[..., 1]) < 2.4) * (p[..., 0] > 6)      # rýha mezi rty


VLASY_DOLE = krivka([(-11, 159.6), (-6.5, 160.6), (-3.6, 163.2), (-2.6, 167.5), (-0.2, 171.6), (1.6, 171.0), (3.0, 170.9), (4.0, 173.6), (6.0, 176.2), (9.0, 177.3), (12, 177.6)])


def vlasy(p):
    q = zrcadlo(p)
    f = lebka(p) - 0.75 - 0.55 * np.clip((p[..., 2] - 168) / 8, 0, 1)
    f = slij(f, elipsoid(p, (4.6, 0.8, 178.0), (5.4, 5.6, 3.0), 14), 2.5)                       # vyčesaná ofina
    # Prameny jdou zepředu dozadu a trochu do strany.
    smer = p[..., 1] * 1.9 + 0.55 * p[..., 0] + 1.6 * np.sin(p[..., 0] * 0.55 + p[..., 2] * 0.3)
    prameny = 0.30 * np.sin(smer * 1.5) + 0.20 * np.sin(smer * 3.1 + p[..., 0] * 0.5) + 0.22 * sum_(p, 3.5, 21)
    f = f - prameny * np.clip((p[..., 2] - 163) / 9, 0.25, 1)
    kraj = (VLASY_DOLE(p[..., 0]) + 0.35 * np.sin(p[..., 1] * 2.2) - p[..., 2]) * 0.62
    return orez(orez(f, kraj, 0.7), -(koule(q, (-0.9, 8.6, 168.3), 2.0)), 0.5)


def oboci(p):
    return snura(oblicej, zrcadlo(p), [(1.55, 172.15), (2.6, 172.55), (3.7, 172.75), (4.7, 172.55), (5.5, 172.05)], [0.22, 0.30, 0.28, 0.22, 0.15], -0.05)


def ruka(p):
    q = zrcadlo(p)
    f, dop, dov = None, np.array([1.0, 0, 0]), np.array([0, -math.cos(math.radians(30)), -math.sin(math.radians(30))])
    rozpeti = (3.0, 1.0, -1.0, -2.9)
    for s in rozpeti:       # dlaň
        k = kuzel(q, ZAPESTI + dop * s * 0.55 - SM * 2, ZAPESTI + dop * s + SM * 8.6, 1.95, 1.22)
        f = k if f is None else slij(f, k, 1.6)
    for s, delky, tl in zip(rozpeti, ((4.3, 2.6, 2.1), (4.8, 3.0, 2.2), (4.4, 2.8, 2.1), (3.4, 2.1, 1.8)), (0.92, 0.95, 0.90, 0.80)):
        a = ZAPESTI + dop * s + SM * 8.4
        prst = None
        for d, uhel, r in zip(delky, (16, 40, 62), (1.0, 0.92, 0.85)):
            b = a + d * (SM * math.cos(math.radians(uhel)) + dov * math.sin(math.radians(uhel)) - dop * s * 0.012)
            k = kuzel(q, a, b, tl * r, tl * r * 0.92)
            prst = k if prst is None else slij(prst, k, 0.3)
            a = b
        f = slij(f, prst, 0.5)
    a = ZAPESTI + dop * 1.9 + SM * 2.4 + dov * 0.4
    b = a + 4.3 * (dop * 0.70 + SM * 0.66 + dov * 0.28)
    c = b + 3.3 * (dop * 0.30 + SM * 0.90 + dov * 0.32)
    return slij(f, slij(kuzel(q, a, b, 1.55, 1.15), kuzel(q, b, b + (c - b) * 1.0, 1.10, 0.88), 0.4), 1.1)


# ---------------------------------------------------------------- síť z těles

def povrch(f, od, do, h):
    """Povrch tělesa jako čtyřúhelníková síť: jeden bod na každou krychličku, kterou povrch prochází."""
    od, do = np.array(od, float), np.array(do, float)
    for _ in range(12):
        n = np.ceil((do - od) / h).astype(int) + 1
        osy = [od[i] + h * np.arange(n[i]) for i in range(3)]
        v = np.stack([f(np.stack(np.meshgrid(osy[0][i:i + 1], osy[1], osy[2], indexing="ij"), -1))[0] for i in range(n[0])])
        uvnitr = v < 0
        kraj = [[np.take(uvnitr, k, axis=a).any() for a in range(3)] for k in (0, -1)]
        if not np.any(kraj):
            break
        od, do = od - 3 * np.array(kraj[0]), do + 3 * np.array(kraj[1])       # těleso přesahuje, výřez zvětšit
    else:
        raise ValueError(f"{f.__name__}: těleso nemá konec")
    soucet, pocet = np.zeros((*(n - 1), 3)), np.zeros(n - 1)
    ctverce = []
    for a in range(3):
        b, c = (a + 1) % 3, (a + 2) % 3
        rez0, rez1 = [slice(None)] * 3, [slice(None)] * 3
        rez0[a], rez1[a] = slice(None, -1), slice(1, None)
        i = np.argwhere(uvnitr[tuple(rez0)] != uvnitr[tuple(rez1)])
        j = i.copy()
        j[:, a] += 1
        va, vb = v[tuple(i.T)], v[tuple(j.T)]
        bod = i.astype(float)
        bod[:, a] += va / (va - vb)
        roh = []
        for db, dc in ((0, 0), (-1, 0), (-1, -1), (0, -1)):
            k = i.copy()
            k[:, b] += db
            k[:, c] += dc
            np.add.at(soucet, tuple(k.T), bod)
            np.add.at(pocet, tuple(k.T), 1)
            roh.append(np.ravel_multi_index(k.T, n - 1))
        r = np.stack(roh, 1)
        ctverce.append(np.where((va < 0)[:, None], r, r[:, ::-1]))
    ma = np.flatnonzero(pocet.ravel())
    cislo = np.full(pocet.size, -1)
    cislo[ma] = np.arange(len(ma))
    body = od + h * soucet.reshape(-1, 3)[ma] / pocet.ravel()[ma, None]
    for _ in range(3):      # body dosednou přesně na povrch
        g, e = np.empty_like(body), 0.08
        for a in range(3):
            d = np.zeros(3)
            d[a] = e
            g[:, a] = (f(body + d) - f(body - d)) / (2 * e)
        krok = f(body)[:, None] * g / np.maximum((g**2).sum(1), 0.05)[:, None]
        body -= np.clip(krok, -0.4 * h, 0.4 * h)
    return body, cislo[np.concatenate(ctverce)]


# ---------------------------------------------------------------- váhy kostí

def plynule(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def _za_kloubem(p, kloub, smer, sirka):
    """0 před kloubem, 1 za ním."""
    s = np.asarray(smer, float)
    return plynule(((p - kloub) @ (s / np.linalg.norm(s))) / sirka + 0.5)


def vahy_trupu(p):
    w, z = np.zeros((len(p), len(JMENA))), p[:, 2]
    a, b, c = plynule((z - 99) / 14 + 0), plynule((z - 113) / 14), plynule((z - 127) / 14)
    for jmeno, v in (("panev", 1 - a), ("pater1", a * (1 - b)), ("pater2", a * b * (1 - c)), ("hrud", a * b * c)):
        w[:, JMENA.index(jmeno)] = v
    return w


def vahy_paze(p):
    """Rozdělení podél paže; `p` už je na levé straně."""
    w = np.zeros((len(p), len(JMENA)))
    rameno, loket, zapesti = _za_kloubem(p, RAMENO + 1.0 * SM, SM, 13), _za_kloubem(p, LOKET, SM, 8), _za_kloubem(p, ZAPESTI - 0.5 * SM, SM, 3.5)
    for jmeno, v in (("klic_L", 0.7 * (1 - rameno)), ("hrud", 0.3 * (1 - rameno)), ("paze_L", rameno * (1 - loket)),
                     ("predlokti_L", loket * (1 - zapesti)), ("ruka_L", zapesti)):
        w[:, JMENA.index(jmeno)] = v
    return w


def vahy_nohy(p):
    w = np.zeros((len(p), len(JMENA)))
    kycel = _za_kloubem(p, KYCEL + [0, 0, -9], (0, 0.30, -0.95), 15)
    koleno, kotnik = _za_kloubem(p, KOLENO, KOTNIK - KYCEL, 11), _za_kloubem(p, KOTNIK, (0.15, 0, -1), 6)
    spicka = _za_kloubem(p, BRISKO - [0.5, 0, 0], (1, 0, 0), 4)
    for jmeno, v in (("panev", 1 - kycel), ("stehno_L", kycel * (1 - koleno)), ("lytko_L", kycel * koleno * (1 - kotnik)),
                     ("chodidlo_L", kycel * koleno * kotnik * (1 - spicka)), ("spicka_L", kycel * koleno * kotnik * spicka)):
        w[:, JMENA.index(jmeno)] = v
    return w


def na_stranu(w, y):
    """Váhy spočítané pro levou stranu přesune u bodů vpravo na pravé kosti."""
    v = w.copy()
    vpravo = y < 0
    for i, j in enumerate(JMENA):
        if j.endswith("_L"):
            k = JMENA.index(j[:-1] + "R")
            v[vpravo, k], v[vpravo, i] = w[vpravo, i], 0
    return v


def vahy(cast, p):
    q, y = zrcadlo(p), p[:, 1]
    if cast == "tkanicky":
        w = vahy_trupu(p)
    elif cast in ("mikina", "lem"):
        paze = plynule(((telo_mikiny(p) if cast == "mikina" else np.where(np.abs(y) > 20, 9, -9)) - (rukav(p) if cast == "mikina" else 0)) / 7 + 0.5)
        w = vahy_trupu(p) * (1 - paze)[:, None] + na_stranu(vahy_paze(q), y) * paze[:, None]
        krk = 0.35 * plynule((p[:, 2] - 147) / 6)
        w *= (1 - krk)[:, None]
        w[:, JMENA.index("krk")] += krk
    elif cast == "ruka":
        w = na_stranu(vahy_paze(q), y)
    elif cast == "dziny":
        w = na_stranu(vahy_nohy(q), y)
        w[:, JMENA.index("chodidlo_L")] = w[:, JMENA.index("chodidlo_R")] = w[:, JMENA.index("spicka_L")] = w[:, JMENA.index("spicka_R")] = 0
        dole = 0.5 * plynule((11 - p[:, 2]) / 7)
        for s in "LR":
            w[:, JMENA.index("lytko_" + s)] += (1 - w.sum(1)) * ((y > 0) == (s == "L"))
            w[:, JMENA.index("chodidlo_" + s)] = w[:, JMENA.index("lytko_" + s)] * dole
            w[:, JMENA.index("lytko_" + s)] *= 1 - dole
    elif cast in ("boty", "podrazka"):
        w = np.zeros((len(p), len(JMENA)))
        s = _za_kloubem(q, BRISKO - [0.5, 0, 0], (1, 0, 0), 5)
        w[:, JMENA.index("chodidlo_L")], w[:, JMENA.index("spicka_L")] = 1 - s, s
        w = na_stranu(w, y)
    else:
        w, z = np.zeros((len(p), len(JMENA))), p[:, 2]
        dopredu = np.clip(p[:, 0], -8, 8) * 0.45          # brada patří k hlavě, šíje ve stejné výšce ke krku
        h, k = plynule((z + dopredu - 154.5) / 7), plynule((z - 146) / 7)
        w[:, JMENA.index("hlava")], w[:, JMENA.index("krk")], w[:, JMENA.index("hrud")] = h, (1 - h) * k, (1 - h) * (1 - k)
        if cast != "hlava":
            w[:] = 0
            w[:, JMENA.index("hlava")] = 1
    return w / w.sum(1, keepdims=True)


def vyhlad(w, hrany, kolikrat):
    n = len(w)
    stupen = np.bincount(hrany.ravel(), minlength=n)[:, None]
    for _ in range(kolikrat):
        s = np.zeros_like(w)
        np.add.at(s, hrany[:, 0], w[hrany[:, 1]])
        np.add.at(s, hrany[:, 1], w[hrany[:, 0]])
        w = 0.5 * w + 0.5 * s / np.maximum(stupen, 1)
    return w


# ---------------------------------------------------------------- model v Blenderu

CASTI = [       # název, těleso, výřez od, do, jemnost (cm), zjednodušení, látka, vyhlazení vah
    ("mikina", mikina, (-20, -54, 88), (18, 54, 160), 0.80, 0.36, "Mikina", 6),
    ("tkanicky", tkanicky, (6, -5, 127), (16, 5, 149), 0.22, 0.40, "Podrazka", 0),
    ("lem", lem, (-17, -52, 84), (17, 52, 106), 0.40, 0.40, "Lem", 2),
    ("dziny", dziny, (-19, -23, 1), (17, 23, 101), 0.80, 0.36, "Dziny", 6),
    ("boty", boty, (-12, -20, 0), (24, 20, 15), 0.50, 0.45, "Boty", 2),
    ("podrazka", podrazka, (-12, -20, -1), (24, 20, 6), 0.45, 0.35, "Podrazka", 2),
    ("hlava", hlava, (-13, -11, 143), (14, 11, 183), 0.30, 0.34, "Kuze", 3),
    ("vlasy", vlasy, (-14, -11, 156), (14, 11, 185), 0.40, 0.42, "Vlasy", 0),
    ("oboci", oboci, (5, -7, 170), (11, 7, 175), 0.10, 0.25, "Vlasy", 0),
    ("rty", rty, (6, -4, 161), (12, 4, 165), 0.10, 0.25, "Rty", 0),
    ("ruka", ruka, (-7, -60, 73), (12, 60, 107), 0.42, 0.60, "Kuze", 2)]


def latka(jmeno):
    m = bpy.data.materials.get(jmeno)
    if not m:
        m = bpy.data.materials.new(jmeno)
        m.use_nodes = True
        b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value = (*LATKY[jmeno][0], 1), LATKY[jmeno][1]
    return m


def objekt(jmeno, body, plochy, latky, druh=None):
    s = bpy.data.meshes.new(jmeno)
    s.from_pydata([tuple(b) for b in body], [], [tuple(int(i) for i in f) for f in plochy])
    for l in latky:
        s.materials.append(latka(l))
    if druh is not None:
        s.polygons.foreach_set("material_index", np.asarray(druh, np.int32))
    s.polygons.foreach_set("use_smooth", np.ones(len(s.polygons), bool))
    o = bpy.data.objects.new(jmeno, s)
    bpy.context.collection.objects.link(o)
    return o


def body_site(s):
    b = np.empty(len(s.vertices) * 3)
    s.vertices.foreach_get("co", b)
    return b.reshape(-1, 3)


def osatky(o, cast, hladit):
    """Přiřadí body kostem a rozloží na ně látku (1 obrázek = 10 cm)."""
    s = o.data
    p = body_site(s)
    w = cast(p) if callable(cast) else vahy(cast, p)
    if hladit:
        h = np.empty(len(s.edges) * 2, np.int32)
        s.edges.foreach_get("vertices", h)
        w = vyhlad(w, h.reshape(-1, 2), hladit)
    w[w < 0.01] = 0
    poradi = np.argsort(-w, axis=1)
    np.put_along_axis(w, poradi[:, 4:], 0, axis=1)
    w /= w.sum(1, keepdims=True)
    for i, j in enumerate(JMENA):
        g = o.vertex_groups.new(name=j)
        for b in np.flatnonzero(w[:, i]):
            g.add([int(b)], float(w[b, i]), "REPLACE")
    uv = s.uv_layers.new(name="latka")
    for f in s.polygons:
        n = np.abs(np.array(f.normal))
        a = int(np.argmax(n * [1, 1, 0.8]))
        for l in f.loop_indices:
            b = p[s.loops[l].vertex_index]
            uv.data[l].uv = ((b[1], b[2]) if a == 0 else (b[0], b[2]) if a == 1 else (b[0], b[1]))
            uv.data[l].uv = uv.data[l].uv * 0.1
    return p


def oci():
    """Oko je koule; duhovka a zornice jsou její přední část."""
    body, plochy, druh = [], [], []
    n, m = 28, 20
    for strana in (1, -1):
        zac = len(body)
        for i in range(m + 1):
            u = math.pi * (i / m) ** 1.35
            for j in range(n):
                t = 2 * math.pi * j / n
                r = 1.40 + 0.05 * math.exp(-(u / 0.42) ** 4)
                body.append((7.15 + r * math.cos(u), strana * 3.15 + r * math.sin(u) * math.cos(t), 169.65 + r * math.sin(u) * math.sin(t)))
        for i in range(m):
            for j in range(n):
                a, b = zac + i * n + j, zac + i * n + (j + 1) % n
                plochy.append((a + n, b + n, b, a))
                stred = math.pi * ((i + 0.5) / m) ** 1.35
                druh.append(2 if stred < 0.17 else 1 if stred < 0.44 else 0)
    return objekt("oci", body, plochy, ("Belmo", "Duhovka", "Zornice"), druh)


def vyber(*objekty):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objekty:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objekty[0]


def model(casti=CASTI, nazev="SKM_Hrac", tvar=None):
    """Složí postavu z částí. Část může mít navíc jméno části (nebo funkci), po které převezme váhy kostí.

    tvar: funkce, která hotové body posune (jiná postava na stejné kostře)."""
    dily = []
    for jmeno, f, od, do, h, ratio, l, hladit, *vazba in casti:
        o = objekt(jmeno, *povrch(f, od, do, h), (l,))
        vyber(o)
        d = o.modifiers.new("mene", "DECIMATE")
        d.ratio = ratio
        bpy.ops.object.modifier_apply(modifier="mene")
        osatky(o, vazba[0] if vazba else jmeno, hladit)
        print(f"  {jmeno}: {len(o.data.vertices)} bodů")
        dily.append(o)
    o = oci()
    osatky(o, "oci", 0)
    dily.append(o)
    if tvar:
        for o in dily:
            o.data.vertices.foreach_set("co", tvar(body_site(o.data)).ravel())
            o.data.update()
    vyber(*dily)
    bpy.ops.object.join()
    o = bpy.context.view_layer.objects.active
    o.name = o.data.name = nazev
    return o


def kostra():
    data = bpy.data.armatures.new("koren")
    o = bpy.data.objects.new("koren", data)
    bpy.context.collection.objects.link(o)
    vyber(o)
    bpy.ops.object.mode_set(mode="EDIT")
    for j, (a, b, r) in KOSTI.items():
        k = data.edit_bones.new(j)
        k.head, k.tail = Vector(a), Vector(b)
        k.parent = data.edit_bones[r] if r else None
        k.align_roll(Vector((1, 0, 0)) if abs((k.tail - k.head).normalized().x) < 0.7 else Vector((0, 0, 1)))
    bpy.ops.object.mode_set(mode="OBJECT")
    for k in o.pose.bones:
        k.rotation_mode = "QUATERNION"
    return o


# ---------------------------------------------------------------- pohyby

def ry(st):
    """Otočení kolem osy Y, kladné = předklon (vršek jde dopředu)."""
    return Matrix.Rotation(math.radians(st), 3, "Y")


def rx(st):
    return Matrix.Rotation(math.radians(st), 3, "X")


def rz(st):
    return Matrix.Rotation(math.radians(st), 3, "Z")


V = lambda b: Vector(tuple(float(x) for x in b))
ZAKLAD = {j: (V(a), V(b), r) for j, (a, b, r) in KOSTI.items()}
STEHNO, LYTKO = (ZAKLAD["lytko_L"][0] - ZAKLAD["stehno_L"][0]).length, (ZAKLAD["chodidlo_L"][0] - ZAKLAD["lytko_L"][0]).length


def smerem(od, do):
    return od.normalized().rotation_difference(do.normalized()).to_matrix()


def osy(smer, vpred):
    """Osy kosti: první podél ní, druhá co nejblíž směru `vpred`."""
    x = smer.normalized()
    y = (vpred - x * vpred.dot(x)).normalized()
    return Matrix((x, y, x.cross(y))).transposed()


DLAN = 7.5          # střed dlaně za zápěstím


def dosahni(rameno, horni, dolni, s, vaha, cil, loket):
    """Natočí paži tak, aby dlaň byla v místě `cil` a loket mířil směrem `loket`. Váha 0 nechá paži, jak je, 1 = úplně."""
    predl = ZAKLAD["predlokti_" + s][0] - ZAKLAD["paze_" + s][0]
    zap = ZAKLAD["ruka_" + s][0] - ZAKLAD["predlokti_" + s][0]
    a, b, d = predl.length, zap.length + DLAN, cil - rameno
    delka = min(d.length, (a + b) * 0.995)
    u = d.normalized()
    kam = (loket - u * loket.dot(u)).normalized()
    c = max(-a, min(a, (a * a + delka * delka - b * b) / (2 * delka)))
    ohyb = rameno + u * c + kam * math.sqrt(a * a - c * c)
    vzad = Vector((-1, 0, 0))
    h = osy(ohyb - rameno, kam) @ osy(predl, vzad).inverted()
    e = osy(rameno + u * delka - ohyb, kam) @ osy(zap, vzad).inverted()
    smichej = lambda x, y: x.to_quaternion().slerp(y.to_quaternion(), vaha).to_matrix()
    return smichej(horni, h), smichej(dolni, e), (d.length - delka) if vaha > 0.98 else 0.0


def postoj(panev, otoceni_panve, trup_, hlava_, paze, nohy):
    """Složí jeden snímek. Vrátí pro každou kost (místo kloubu, otočení proti základnímu postoji).

    paze: strana -> (otočení paže, ohyb lokte ve stupních, vytočení předloktí, zdvih ramene, případně co drží: váha, místo dlaně, směr lokte)
    nohy: strana -> (místo kotníku, náklon chodidla, ohyb špičky, případně natočení chodidla)
    """
    p = {}
    p["panev"] = (panev, otoceni_panve)

    def dal(jmeno, otoceni):
        zac, _, rodic = ZAKLAD[jmeno]
        rp, ro = p[rodic]
        p[jmeno] = (rp + ro @ (zac - ZAKLAD[rodic][0]), otoceni)
        return p[jmeno][0]
    for j, o in zip(("pater1", "pater2", "hrud"), trup_):
        dal(j, o)
    dal("krk", trup_[2].lerp(hlava_, 0.5) if hasattr(trup_[2], "lerp") else hlava_)
    dal("hlava", hlava_)
    for s, z in (("L", 1), ("R", -1)):
        hrud = p["hrud"][1]
        otoc, loket, vytoc, zdvih, *drzi = paze[s]
        dal("klic_" + s, hrud @ rx(z * zdvih))
        svisle = smerem(ZAKLAD["predlokti_" + s][0] - ZAKLAD["paze_" + s][0], Vector((0, z * math.sin(math.radians(9)), -1)))
        horni = hrud @ otoc @ svisle
        dal("paze_" + s, horni)
        osa = hrud @ otoc @ rz(-z * vytoc)
        dolni = osa @ ry(-loket) @ osa.inverted() @ horni
        if drzi:
            horni, dolni, p["_ruka_" + s] = dosahni(p["paze_" + s][0], horni, dolni, s, *drzi)
            dal("paze_" + s, horni)
        dal("predlokti_" + s, dolni)
        dal("ruka_" + s, dolni @ rz(0))
        # noha: dva klouby, koleno míří dopředu
        cil, naklon, spicka, *kam = nohy[s]           # kam = natočení chodidla ve stupních, jinak se řídí pánví
        kycel = dal("stehno_" + s, Matrix.Identity(3))
        d = cil - kycel
        delka = min(d.length, (STEHNO + LYTKO) * 0.9985)
        u = d.normalized()
        dopredu = (otoceni_panve @ Vector((1, z * 0.10, 0)))
        if kam:
            dopredu = dopredu.normalized() + rz(kam[0]) @ Vector((1, z * 0.10, 0))
        dopredu = (dopredu - u * dopredu.dot(u)).normalized()
        c = (STEHNO**2 + delka**2 - LYTKO**2) / (2 * delka)
        koleno = kycel + u * c + dopredu * math.sqrt(max(STEHNO**2 - c**2, 0))
        kotnik = kycel + u * delka
        for j, a, b, puvodni in (("stehno_" + s, kycel, koleno, "lytko_" + s), ("lytko_" + s, koleno, kotnik, "chodidlo_" + s)):
            stare = ZAKLAD[puvodni][0] - ZAKLAD[j][0]
            # Otočit tak, aby kost mířila správně a čéška zůstala vepředu.
            p[j] = (a, osy(b - a, dopredu) @ osy(stare, Vector((1, z * 0.05, 0))).inverted())
        yaw = rz(kam[0]) if kam else rz(math.degrees(math.atan2(*(otoceni_panve @ Vector((1, 0, 0))).yx)) * 0.3)
        p["chodidlo_" + s] = (kotnik, yaw @ ry(naklon))
        dal("spicka_" + s, yaw @ ry(naklon - spicka))
        p["_chyba_" + s] = (cil - kotnik).length
    return p


def chodidlo(faze, T, v, opora, predni, zadni, zdvih, naklon_dopad, naklon_odraz, tvar):
    """Místo kotníku (x, z), náklon chodidla a ohyb špičky v dané části kroku. Fáze 0 = dopad.

    Ve stoji se bod dotyku (pata, celé chodidlo, bříško) posouvá dozadu přesně rychlostí v.
    """
    vyska, bris, pata = ZAKLAD["chodidlo_L"][0].z, 13.0, -5.0
    draha = v * T * opora

    def stoj(f):
        """f od 0 (dopad) do 1 (odraz)."""
        x = predni - draha * f
        if f < 0.22 and naklon_dopad < 0:           # přes patu
            n = naklon_dopad * (1 - plynule(f / 0.22))
            o, sp = Vector((pata, 0, 0)), 0.0
        else:                                       # přes bříško
            n = naklon_odraz * plynule((f - zadni) / (1 - zadni))
            o, sp = Vector((bris, 0, 0)), None
        k = o + ry(n) @ (Vector((0, 0, vyska)) - o)
        return x + k.x, k.z, n, (n if sp is None else 0.0)
    if faze < opora:
        return stoj(faze / opora)
    g = (faze - opora) / (1 - opora)
    x0, z0, n0, s0 = stoj(1.0)
    x1, z1, n1, _ = stoj(0.0)
    h = (1 - opora) * T
    d0, d1 = -v * h * tvar[0], -v * h * tvar[1]
    x = (2 * g**3 - 3 * g**2 + 1) * x0 + (g**3 - 2 * g**2 + g) * d0 + (3 * g**2 - 2 * g**3) * x1 + (g**3 - g**2) * d1
    z = z0 + (z1 - z0) * plynule(g) + zdvih * math.sin(math.pi * g ** tvar[2]) ** 1.3
    n = n0 * (1 - plynule(g / 0.75)) + n1 * plynule((g - 0.45) / 0.55) + tvar[3] * math.sin(math.pi * g) ** 2
    return x, float(z), float(n), float(s0 * (1 - plynule(g / 0.35)))


def krok(t, T, v, nastaveni):
    """Snímek chůze nebo běhu v čase t."""
    n = nastaveni
    f = t / T
    nohy = {}
    for s, z, posun in (("L", 1, 0.0), ("R", -1, 0.5)):
        x, vys, nak, sp = chodidlo((f + posun) % 1.0, T, v, n["opora"], n["predni"], n["zadni"], n["zdvih"], n["dopad"], n["odraz"], n["tvar"])
        nohy[s] = (Vector((x, z * n["stopa"], vys)), nak, sp)
    vlna = 2 * math.pi * (f - n["opora"] / 2)          # 0 = levá noha uprostřed stoje
    panev = Vector((n["panev_x"], n["vychyleni"] * math.cos(vlna), n["panev_z"] + n["houpani"] * math.cos(2 * vlna)))
    tocit = math.sin(vlna)                             # kladné = levá noha vzadu
    o_panve = rz(-n["tocit_panev"] * -tocit) @ rx(n["klopit"] * math.cos(vlna)) @ ry(n["predklon"] * 0.35)
    trup_ = [rz(k * n["tocit_hrud"] * tocit * -1) @ rx(-0.4 * n["klopit"] * math.cos(vlna)) @ ry(n["predklon"] * m) for k, m in ((0.1, 0.6), (0.6, 0.85), (1.0, 1.0))]
    hlava_ = rz(-0.15 * n["tocit_hrud"] * tocit) @ ry(n["predklon"] * 0.25)
    paze = {}
    for s, z in (("L", 1), ("R", -1)):
        kyv = tocit * z                                # levá noha vzadu = levá ruka vpředu
        uhel = -(n["paze_stred"] + n["paze_kyv"] * kyv)
        loket = n["loket"] + n["loket_kyv"] * kyv
        paze[s] = (rz(-z * n["paze_dovnitr"]) @ ry(uhel), loket, n["vytoceni"], 0.0)
    return postoj(panev, o_panve, trup_, hlava_, paze, nohy)


NASTAVENI = {
    "A_Chuze": dict(T=0.95, v=CHUZE, opora=0.60, predni=36.0, zadni=0.45, zdvih=5.0, dopad=-20, odraz=52, tvar=(0.9, 0.55, 0.85, 8), stopa=7.0,
                    panev_x=1.0, panev_z=94.3, houpani=1.5, vychyleni=2.2, tocit_panev=6, tocit_hrud=6, klopit=2.5, predklon=3,
                    paze_stred=2, paze_kyv=22, loket=18, loket_kyv=9, paze_dovnitr=4, vytoceni=18),
    "A_Beh": dict(T=2 / 3, v=BEH, opora=0.27, predni=34.0, zadni=0.30, zdvih=33.0, dopad=-6, odraz=62, tvar=(0.20, 0.25, 0.80, 28), stopa=5.0,
                  panev_x=0.0, panev_z=89.0, houpani=-4.0, vychyleni=1.2, tocit_panev=9, tocit_hrud=11, klopit=2.5, predklon=13,
                  paze_stred=-6, paze_kyv=40, loket=88, loket_kyv=14, paze_dovnitr=9, vytoceni=26)}


def stani(t, T):
    """Klidný postoj: dýchání a pomalé přenášení váhy."""
    d, k = math.sin(2 * math.pi * t / T * 1.0), math.sin(2 * math.pi * t / T * 1.0 + 1.1)
    panev = Vector((0.2, 1.1 * k, 96.5 - 0.12 * d))
    trup_ = [rx(0.5 * k) @ ry(1.0), rx(0.3 * k) @ ry(0.2 - 0.6 * d), rx(-0.4 * k) @ ry(2.0 - 1.1 * d)]
    hlava_ = rz(3.0 * math.sin(2 * math.pi * t / T)) @ ry(1.5 + 0.5 * d)
    paze = {s: (rx(z * (1.2 + 0.5 * d)) @ ry(-3 + 1.0 * d), 16 - 1.5 * d, 20, 1.0 * d) for s, z in (("L", 1), ("R", -1))}
    nohy = {"L": (Vector((1.0, 11.5, 9.0)), 0, 0), "R": (Vector((-3.5, -11.5, 9.0)), 0, 0)}
    return postoj(panev, rx(-0.8 * k), trup_, hlava_, paze, nohy)


def skok(t, T, nahoru):
    """Ve vzduchu: nahoru s kolenem vepředu a rukama ve švihu, dolů s nohama připravenýma na dopad."""
    k = math.sin(2 * math.pi * t / T)
    panev = Vector((0, 0, 96))
    if nahoru:
        trup_ = [ry(4), ry(7), ry(9)]
        paze = {"L": (rx(14) @ ry(-52 - 3 * k), 62, 25, 3), "R": (rx(-16) @ ry(28 + 3 * k), 48, 20, 3)}
        nohy = {"L": (Vector((-20, 8, 26 + k)), 48, 12), "R": (Vector((19, -8, 40 + k)), 12, 4)}
        hlava_ = ry(-2)
    else:
        trup_ = [ry(5), ry(9), ry(12)]
        paze = {s: (rx(z * (38 + 3 * k)) @ ry(-24 - 4 * k * z), 46, 15, 5) for s, z in (("L", 1), ("R", -1))}
        nohy = {"L": (Vector((13, 11, 19 + k)), 6, 0), "R": (Vector((-9, -11, 22 - k)), 24, 6)}
        hlava_ = ry(9)
    return postoj(panev, ry(3), trup_, hlava_, paze, nohy)


# ---------------------------------------------------------------- nastupování do auta

M = json.loads((AUTO / "mista.json").read_text(encoding="utf-8"))       # souřadnice auta v cm, X dopředu, Y doleva
NASTUP = dict(delka=3.0, misto=[-45.0, 123.0], natoceni=-55.0,          # kde a jak otočená postava stojí, než začne nastupovat
              otevreno=48.0, otevrit=[0.40, 1.00], zavrit=[2.20, 2.85],  # úhel dveří a kdy se hýbou (rozjezd i dojezd jsou plynulé)
              volant=60.0)                                               # kolik stupňů se otočí volant při plném zatočení


def dvere(t):
    """Úhel otevření dveří ve stupních. Stejně ho počítá i do_unrealu/auto.py."""
    (a, b), (c, d) = NASTUP["otevrit"], NASTUP["zavrit"]
    return NASTUP["otevreno"] * float(plynule((t - a) / (b - a)) - plynule((t - c) / (d - c)))


def na_dverich(bod, uhel):
    """Kde je bod dveří, když jsou otevřené o daný úhel."""
    pant = Vector(M["pant"])
    return pant + rz(-uhel) @ (Vector(bod) - pant)


def na_volantu(s, zatoceni=0.0):
    """Místo na věnci, kde drží levá nebo pravá ruka. Zatočení je od -1 (vlevo) do 1 (vpravo)."""
    z = 1 if s == "L" else -1
    u = math.radians(72 - z * zatoceni * NASTUP["volant"])
    nahoru = ry(M["volant_sklon"]) @ Vector((0, 0, 1))
    return Vector(M["volant"]) + M["volant_polomer"] * (math.cos(u) * nahoru + math.sin(u) * Vector((0, z, 0)))


def do_mista(p):
    """Přepočítá postoj ze souřadnic auta do souřadnic postavy, která stojí u dveří."""
    zpet, misto = rz(-NASTUP["natoceni"]), Vector((*NASTUP["misto"], 0))
    return {j: (zpet @ (v[0] - misto), zpet @ v[1]) if isinstance(v, tuple) else v for j, v in p.items()}


def sezeni(zatoceni=0.0):
    """Za volantem, ruce na věnci."""
    k = M["sklopeni"]
    panev = Vector(M["sedadlo"]) + Vector((0, 0, 4))
    trup_ = [rz(-2 * zatoceni) @ ry(-k - 4), rz(-6 * zatoceni) @ ry(-k + 1), rz(-11 * zatoceni) @ ry(-k + 5)]     # rameno jde za rukou
    paze = {s: (Matrix.Identity(3), 40, 10, 0, 1.0, na_volantu(s, zatoceni), Vector((-0.15, z * 0.45, -0.9))) for s, z in (("L", 1), ("R", -1))}
    y, dole = M["sedadlo"][1], M["podlaha"] + ZAKLAD["chodidlo_L"][0].z
    nohy = {"L": (Vector((46, y + 11, dole)), -6, 0, 4), "R": (Vector((49, y - 9, dole + 1.6)), -16, 0, -4)}
    return postoj(panev, ry(-k - 6), trup_, rz(-14 * zatoceni) @ ry(-1), paze, nohy)


# čas: hodnota. Úhly ve stupních: natočení (doprava záporné), předklon, úklon doprava (do auta), natočení a sklon hlavy.
_K = dict(
    x=((0, -45), (0.35, -40), (0.75, -40), (1.05, -12), (1.35, -2), (1.65, -8), (1.95, -17), (2.10, -18)),
    y=((0, 123), (0.35, 116), (0.75, 113), (1.05, 98), (1.35, 74), (1.65, 49), (1.95, 37), (2.10, 36)),
    z=((0, 96.4), (0.35, 91), (0.75, 92), (1.05, 85), (1.20, 72), (1.35, 63), (1.65, 54.5), (1.95, 53), (2.10, 53)),
    natoceni=((0, -55), (0.40, -53), (0.75, -48), (1.05, -34), (1.35, -18), (1.65, -4), (1.95, 3), (2.35, 7), (2.80, 0)),
    predklon=((0, 1.5), (0.38, 27), (0.70, 15), (1.05, 15), (1.35, 26), (1.65, 12), (1.95, -5), (2.35, 2), (2.60, -7), (2.90, -13)),
    uklon=((0, 0), (0.75, 0), (1.05, 12), (1.35, 36), (1.65, 23), (1.95, 0), (2.35, -20), (2.60, -10), (2.90, 0)),
    hlava=((0, -55), (0.40, -58), (0.90, -40), (1.35, -24), (1.95, 8), (2.30, 34), (2.60, 22), (2.95, 0)),
    sklon=((0, 2), (0.38, 26), (0.90, 18), (1.35, 22), (1.95, 8), (2.30, 14), (2.95, -1)))
_K = {j: krivka(b) for j, b in _K.items()}
_NOHA_P = [krivka([(q, b[i]) for q, b in ((0, (-56.4, 119.3, 9)), (0.30, (-25, 104, 33)), (0.52, (10, 81, 48)), (0.75, (38, 48, 45)), (1.0, (49, 27, 36.6)))]) for i in range(3)]
_NOHA_L = [krivka([(q, b[i]) for q, b in ((0, (8, 100, 9)), (0.28, (14, 91, 40)), (0.55, (27, 72, 49)), (0.80, (42, 53, 42)), (1.0, (46, 47, 35)))]) for i in range(3)]


def nastup(t):
    """Nastoupení: levá ruka otevře dveře, pravá noha jde dovnitř, dosednutí, levá noha dovnitř, levá ruka zavře dveře."""
    h = {j: float(f(t)) for j, f in _K.items()}
    konec = NASTUP["delka"]
    k = float(plynule((t - 1.35) / 0.6))            # 0 = stojí, 1 = sedí
    sed = M["sklopeni"]
    usazeni = float(plynule((t - 2.4) / (konec - 2.4)))
    smer = rz(h["natoceni"]) @ rx(h["uklon"])
    panev = Vector((h["x"], h["y"], h["z"]))
    o_panve = rz(h["natoceni"]) @ rx(0.45 * h["uklon"]) @ ry(h["predklon"] * 0.5 * (1 - k) - (sed + 6) * k)
    trup_ = [rz(h["natoceni"]) @ rx(m * h["uklon"]) @ ry(h["predklon"] * n + usazeni * d - (1 - usazeni) * k * e)
             for m, n, d, e in ((0.65, 0.75, -5 - 0.25 * -13, 6), (0.9, 0.95, -0.65, 2), (1.0, 1.0, 4, 0))]
    hlava_ = rz(h["hlava"]) @ rx(0.45 * h["uklon"]) @ ry(h["sklon"])

    # nohy
    q = float(plynule((t - 0.70) / 0.34))
    vlevo = Vector((-35.0, 128.8, 9)).lerp(Vector((8, 100, 9)), q) + Vector((0, 0, 9 * math.sin(math.pi * q)))
    naklon_l, kam_l = 14 * math.sin(math.pi * q), -55 + 75 * q
    if t > 1.90:
        q = float(plynule((t - 1.90) / 0.58))
        vlevo, naklon_l, kam_l = Vector([float(f(q)) for f in _NOHA_L]), 24 * math.sin(math.pi * q) - 6 * q, 20 - 16 * q
    q = float(plynule((t - 0.92) / 0.62))
    vpravo, naklon_p, kam_p = Vector([float(f(q)) for f in _NOHA_P]), 22 * math.sin(math.pi * q) - 16 * q, -55 + 51 * q
    nohy = {"L": (vlevo, naklon_l, 0, kam_l), "R": (vpravo, naklon_p, 0, kam_p)}

    # ruce: levá na klice, volná, na madle a na volantu, pravá se při dosedání chytí volantu
    u = dvere(t)
    if t < 1.3:
        vaha_l, cil_l, loket_l = float(plynule(t / 0.36) * (1 - plynule((t - 0.70) / 0.35))), na_dverich(M["klika"], u) + rz(-u) @ Vector((0, 4, 3)), Vector((-0.6, 0.5, -0.6))
    else:
        q = float(plynule((t - 2.68) / (konec - 2.68)))
        vaha_l, cil_l = float(plynule((t - 1.98) / 0.50)), (na_dverich(M["madlo"], u) + rz(-u) @ Vector((0, -4, 2))).lerp(na_volantu("L"), q)
        loket_l = Vector((0.05, 0.1, -1)).lerp(Vector((-0.15, 0.45, -0.9)), q)
    vaha_p = float(plynule((t - 1.30) / 0.45))
    vzad = 46 * float(plynule(t / 0.3) * (1 - plynule((t - 0.98) / 0.35)))          # pravá ruka se drží dál od karoserie
    visi = lambda z: (rx(z * 1.7) @ ry(-3 - 0.9 * max(h["predklon"], 0) + (vzad if z < 0 else 0)), 18 + (0.5 * vzad if z < 0 else 0), 20, 0)
    paze = {"L": (*visi(1), vaha_l, cil_l, loket_l), "R": (*visi(-1), vaha_p, na_volantu("R"), Vector((-0.15, -0.45, -0.9)))}
    p = postoj(panev, o_panve, trup_, hlava_, paze, nohy)
    # Začátek plynule navazuje na klidný postoj a konec na sezení za volantem.
    if t < 0.25:
        stoji = stani(0.0, 4.0)
        ven, misto = rz(NASTUP["natoceni"]), Vector((*NASTUP["misto"], 0))
        p = prolni({j: (misto + ven @ v[0], ven @ v[1]) if isinstance(v, tuple) else v for j, v in stoji.items()}, p, float(plynule(t / 0.25)))
    if t > konec - 0.35:
        p = prolni(p, sezeni(), float(plynule((t - konec + 0.35) / 0.35)))
    return do_mista(p)


def prolni(a, b, vaha):
    """Prolne dva postoje. Klouby se dopočítají znovu, aby kosti nezměnily délku."""
    p = {j: v for j, v in b.items() if not isinstance(v, tuple)}
    for j, (zac, _, rodic) in ZAKLAD.items():
        o = a[j][1].to_quaternion().slerp(b[j][1].to_quaternion(), vaha).to_matrix()
        p[j] = (p[rodic][0] + p[rodic][1] @ (zac - ZAKLAD[rodic][0]) if rodic else a[j][0].lerp(b[j][0], vaha), o)
    return p


RIZENI = {"A_RizeniVlevo": -1.0, "A_RizeniPulVlevo": -0.5, "A_RizeniRovne": 0.0, "A_RizeniPulVpravo": 0.5, "A_RizeniVpravo": 1.0}
JEDNOU = ("A_Nastup",)              # nejde dokola, poslední snímek je opravdu poslední

POHYBY = {"A_Stani": (4.0, lambda t: stani(t, 4.0)), "A_SkokNahoru": (1.0, lambda t: skok(t, 1.0, True)), "A_SkokDolu": (1.0, lambda t: skok(t, 1.0, False))}
for _j, _n in NASTAVENI.items():
    POHYBY[_j] = (_n["T"], lambda t, n=_n: krok(t, n["T"], n["v"], n))
POHYBY["A_Nastup"] = (NASTUP["delka"], nastup)
for _j, _n in RIZENI.items():
    POHYBY[_j] = (0.2, lambda t, n=_n: do_mista(sezeni(n)))


def zapis_pohyb(arm, jmeno):
    delka, f = POHYBY[jmeno]
    n = round(delka * SNIMKU)
    sc = bpy.context.scene
    sc.frame_start, sc.frame_end = 0, n
    arm.animation_data_clear()
    arm.animation_data_create()
    arm.animation_data.action = bpy.data.actions.new(jmeno)
    zaklad = {k.name: k.bone.matrix_local.copy() for k in arm.pose.bones}
    chyba, kde, minule = 0.0, "", {}
    for i in range(n + 1):
        p = f((i if jmeno in JEDNOU else i % n) / SNIMKU)
        for s in "LR":
            for co in ("_chyba_", "_ruka_"):
                d = p.pop(co + s, 0.0)
                if d > chyba:
                    chyba, kde = d, f"({'noha' if co == '_chyba_' else 'ruka'} {s} ve snímku {i})"
        m = {}
        for k in arm.pose.bones:
            misto, otoceni = p[k.name]
            m[k.name] = Matrix.Translation(misto) @ (otoceni.to_4x4() @ zaklad[k.name].to_3x3().to_4x4())
            if k.parent:
                r = k.parent.name
                b = (zaklad[r].inverted() @ zaklad[k.name]).inverted() @ m[r].inverted() @ m[k.name]
            else:
                b = zaklad[k.name].inverted() @ m[k.name]
            q = b.to_quaternion()
            if k.name in minule and minule[k.name].dot(q) < 0:
                q.negate()
            minule[k.name] = q
            k.rotation_quaternion = q
            k.keyframe_insert("rotation_quaternion", frame=i)
            if not k.parent:
                k.location = b.to_translation()
                k.keyframe_insert("location", frame=i)
    print(f"  {jmeno}: {n} snímků, noha nebo ruka nedosáhla o {chyba:.1f} cm {kde}")
    return chyba


# ---------------------------------------------------------------- obrázky látek (10 × 10 cm, navazují na sebe)

def obrazek(jmeno, rgb):
    n = rgb.shape[0]
    o = bpy.data.images.new(jmeno, n, n)
    o.colorspace_settings.name = "Non-Color"
    o.pixels.foreach_set(np.dstack([rgb, np.ones((n, n))]).astype(np.float32).ravel())
    o.filepath_raw, o.file_format = str(CIL / f"{jmeno}.png"), "PNG"
    o.save()


def latky(n=1024):
    """Úplet, džínovina a kůže: odstín (střed 0,5) a hrbolatost jako normálová mapa pro Unreal (zelená dolů)."""
    r = np.random.default_rng(7)
    x, y = np.meshgrid(np.arange(n) / n, np.arange(n) / n)

    def sum_navazny(*pasma):       # šum z náhodných vln s danou hustotou (vln na obrázek)
        s = np.fft.fft2(r.normal(size=(n, n)))
        k = np.hypot(*np.meshgrid(np.fft.fftfreq(n, 1 / n), np.fft.fftfreq(n, 1 / n)))
        v = np.real(np.fft.ifft2(s * np.exp(-((np.log(np.maximum(k, 0.5)) - math.log(math.sqrt(pasma[0] * pasma[1]))) / math.log(pasma[1] / pasma[0])) ** 2 * 2)))
        return v / v.std()
    radky, sloupky = 64, 64
    u = np.abs((x * sloupky) % 1 - 0.5) * 2
    ocka = np.cos(2 * math.pi * (y * radky + 0.45 * u)) * (0.55 + 0.45 * np.cos(math.pi * u) ** 2)
    sikmo = np.cos(2 * math.pi * (x * 90 + y * 60))
    nit = np.cos(2 * math.pi * y * 180) * np.sign(sikmo) * 0.25
    latky_ = {"Uplet": (0.55 * ocka + 0.25 * sum_navazny(60, 200), 0.5 + 0.045 * ocka + 0.03 * sum_navazny(40, 200) + 0.02 * sum_navazny(2, 8), 1.0),
              "Dzinovina": (0.5 * sikmo + nit + 0.2 * sum_navazny(80, 250), 0.5 + 0.10 * sikmo + 0.05 * sum_navazny(60, 250) + 0.04 * sum_navazny(3, 14), 0.9),
              "Kuze": (0.45 * sum_navazny(60, 140) + 0.3 * sum_navazny(20, 60), 0.5 + 0.02 * sum_navazny(4, 20) + 0.012 * sum_navazny(60, 200), 0.35)}
    for jmeno, (vyska, odstin, sila) in latky_.items():
        dx, dy = (np.roll(vyska, -1, 1) - np.roll(vyska, 1, 1)) * sila, (np.roll(vyska, -1, 0) - np.roll(vyska, 1, 0)) * sila
        d = np.sqrt(dx**2 + dy**2 + 1)
        obrazek(f"T_{jmeno}_N", np.dstack([0.5 - 0.5 * dx / d, 0.5 + 0.5 * dy / d, 0.5 + 0.5 / d]))
        obrazek(f"T_{jmeno}_D", np.repeat(np.clip(odstin, 0, 1)[..., None], 3, 2))


# ---------------------------------------------------------------- uložení a náhled

def uloz(jmeno, objekty, pohyb=False):
    vyber(*objekty)
    CIL.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.fbx(filepath=str(CIL / f"{jmeno}.fbx"), use_selection=True, object_types={"MESH", "ARMATURE"}, mesh_smooth_type="FACE",
                             add_leaf_bones=False, use_mesh_modifiers=True, bake_anim=pohyb, bake_anim_use_all_bones=True, bake_anim_use_nla_strips=False,
                             bake_anim_use_all_actions=False, bake_anim_force_startend_keying=True, bake_anim_simplify_factor=0.0)


def obrazky(slozka, arm):
    sc = bpy.context.scene
    zem = objekt("zem", [(-3000, -3000, 0), (3000, -3000, 0), (3000, 3000, 0), (-3000, 3000, 0)], [(0, 1, 2, 3)], ("Podrazka",))
    zem.data.materials[0] = bpy.data.materials.new("zem")
    zem.data.materials[0].use_nodes = True
    next(n for n in zem.data.materials[0].node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Base Color"].default_value = (0.22, 0.22, 0.23, 1)
    druhy = {i.identifier for i in type(sc.render).bl_rna.properties["engine"].enum_items}
    sc.render.engine = next(e for e in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT", "CYCLES") if e in druhy or e == "CYCLES")
    sc.view_settings.view_transform = "Standard"
    sc.world = bpy.data.worlds.new("obloha")
    sc.world.use_nodes = True
    b = next(n for n in sc.world.node_tree.nodes if n.type == "BACKGROUND")
    b.inputs["Color"].default_value, b.inputs["Strength"].default_value = (0.60, 0.70, 0.85, 1), 0.7
    for smer, sila in (((0.75, 0.35, 0.6), 3.2), ((0.9, -0.5, 2.6), 0.9)):
        l = bpy.data.objects.new("slunce", bpy.data.lights.new("slunce", "SUN"))
        l.data.energy, l.data.angle, l.rotation_euler = sila, 0.05, smer
        sc.collection.objects.link(l)
    kam = bpy.data.objects.new("kamera", bpy.data.cameras.new("kamera"))
    sc.collection.objects.link(kam)
    sc.camera, kam.data.clip_end = kam, 100000

    def snimek(jmeno, oko, cil, ohnisko=60, rozmer=(480, 800)):
        kam.location, kam.data.lens = oko, ohnisko
        kam.rotation_euler = (Vector(cil) - Vector(oko)).to_track_quat("-Z", "Y").to_euler()
        sc.render.resolution_x, sc.render.resolution_y = rozmer
        sc.render.filepath = str(Path(slozka) / f"{jmeno}.png")
        bpy.ops.render.render(write_still=True)
    pohled = sys.argv[sys.argv.index("--jen") + 1].split(",") if "--jen" in sys.argv else ("postoj", "tvar", "kroky")
    if "postoj" in pohled:
        zapis_pohyb(arm, "A_Stani")
        sc.frame_set(0)
        for jmeno, oko in (("predek", (430, 150, 130)), ("zadek", (-430, 150, 150)), ("bok", (40, 460, 110))):
            snimek("clovek_" + jmeno, oko, (0, 0, 92))
    if "tvar" in pohled:
        zapis_pohyb(arm, "A_Stani")
        sc.frame_set(0)
        snimek("clovek_hlava", (110, 52, 172), (0, 0, 167), 70, (640, 640))
        snimek("clovek_profil", (25, 122, 172), (0, 0, 167), 70, (640, 640))
        snimek("clovek_ruka", (90, 120, 100), (5, 26, 90), 70, (640, 640))
    if "nastup" in pohled:
        dily = {}
        for j in ("SM_Radbuza", "SM_Radbuza_Dvere", "SM_Radbuza_Volant"):
            pred = set(bpy.data.objects)
            bpy.ops.import_scene.fbx(filepath=str(AUTO / f"{j}.fbx"))
            dily[j] = (set(bpy.data.objects) - pred).pop()
        meritko = 432 / dily["SM_Radbuza"].dimensions.x if dily["SM_Radbuza"].dimensions.x < 100 else 1
        ven = Matrix.Translation(Vector((*NASTUP["misto"], 0))) @ rz(NASTUP["natoceni"]).to_4x4()        # auto kolem postavy
        zaklad = {j: o.matrix_world.copy() for j, o in dily.items()}
        def postav(t):
            for j, o in dily.items():
                m = Matrix.Scale(meritko, 4) @ zaklad[j]
                if j.endswith("Dvere"):
                    m = Matrix.Translation(Vector(M["pant"])) @ rz(-dvere(t)).to_4x4() @ m
                if j.endswith("Volant"):
                    m = Matrix.Translation(Vector(M["volant"])) @ ry(M["volant_sklon"]).to_4x4() @ m
                o.matrix_world = ven.inverted() @ m
        zapis_pohyb(arm, "A_Nastup")
        casy = [float(x) for x in sys.argv[sys.argv.index("--casy") + 1].split(",")] if "--casy" in sys.argv else [0, 0.4, 0.7, 1.0, 1.25, 1.5, 1.8, 2.1, 2.4, 2.7, 3.0]
        for i, t in enumerate(casy):
            sc.frame_set(round(t * SNIMKU))
            postav(t)
            for jmeno, oko, cil in (("a", (-330, 330, 175), (0, 75, 85)), ("b", (90, 420, 150), (0, 60, 85)), ("c", (420, 110, 190), (0, 60, 85))):
                if jmeno in (sys.argv[sys.argv.index("--pohledy") + 1] if "--pohledy" in sys.argv else "ab"):
                    snimek(f"nastup_{jmeno}{i:02d}", ven.inverted() @ Vector(oko), ven.inverted() @ Vector(cil), 45, (560, 480))
    for jmeno in ("A_Chuze", "A_Beh", "A_SkokNahoru", "A_SkokDolu") if "kroky" in pohled else ():
        zapis_pohyb(arm, jmeno)
        for i in range(4 if "Skok" not in jmeno else 1):
            sc.frame_set(round(sc.frame_end * i / 8))
            snimek(f"{jmeno}_{i}", (60, 520, 105), (0, 0, 92))


def hlavni():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.unit_settings.scale_length = 0.01          # jednotka je centimetr, jinak by Unreal kostru stokrát zvětšil
    sc.render.fps = SNIMKU
    arm = kostra()
    m = model()
    m.parent = arm
    m.modifiers.new("kostra", "ARMATURE").object = arm
    print(f"MODEL {m.name}: {len(m.data.vertices)} bodů, {sum(len(p.vertices) - 2 for p in m.data.polygons)} trojúhelníků, "
          f"rozměry {[round(d, 1) for d in m.dimensions]} cm, látky {[l.name for l in m.data.materials]}")
    if "--obrazky" in sys.argv:
        obrazky(sys.argv[sys.argv.index("--obrazky") + 1], arm)
        return
    uloz("SKM_Hrac", [arm, m])
    latky()
    chyba = 0
    for jmeno in POHYBY:
        chyba = max(chyba, zapis_pohyb(arm, jmeno))
        uloz(jmeno, [arm], True)
    if chyba > 1.5:
        raise SystemExit(f"Noha nebo ruka v některém pohybu nedosáhne, kam má, o {chyba:.1f} cm.")
    (CIL / "nastup.json").write_text(json.dumps(NASTUP, indent=1), encoding="utf-8")
    print("HOTOVO", CIL)


if __name__ == "__main__":
    hlavni()
