"""Vyrobí modely semaforů pro auta a pro chodce:  python ulice/semafory.py [--obrazek SOUBOR.png]

Všechno se počítá, nic se nestahuje. Výsledek je ve vystup/ulice: semafory.glb a semafory.json (rozměry a tvary pro narážení).
Metry; x = kam světla svítí, y = doprava, z = nahoru. Barva je v bodech modelu, drsnost a kovovost místo souřadnic obrázku.
Skla mají k drsnosti přičtené dvojnásobek čísla světla: 1 červené, 2 oranžové, 3 zelené. Které z nich zrovna svítí, ví
BP_Provoz a rozsvítí ho materiál M_Semafor (do_unrealu/doprava.py).
"""
import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

KOREN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOREN))
from pipeline import glb  # noqa: E402
from ulice.modely import CERNA, GRAFIT, VYSTUP, ZINEK, Model, _oblouk, _patka  # noqa: E402

SKRIN, RAM = ((22, 23, 24), .55, 0), ((222, 224, 220), .5, 0)          # komora se světly a bílý lem kontrastního štítu
BARVY = {1: (255, 26, 12), 2: (255, 142, 8), 3: (18, 255, 96)}          # LED světla
KOMORA = .30                                                            # výška jednoho světla
VYLOZENI, VYSKA_VYLOZNIKU = 4.6, 5.55                                   # výložník sahá mezi dva pruhy, spodek světel je 4,7 m nad vozovkou


def sklo(cislo):
    """Sklo světla: barva, k drsnosti přičtené číslo světla, žádný kov."""
    return BARVY[cislo], .25 + 2 * cislo, 0


def _kruh(m, x, y, z, polomer, povrch, stran=24):
    u = np.linspace(0, 2 * np.pi, stran, endpoint=False)
    m._viko(np.column_stack([np.full(stran, x), y + polomer * np.cos(u), z + polomer * np.sin(u)]), (1, 0, 0), povrch)


def _strizka(m, x, y, z, polomer, delka=.17):
    """Clona nad světlem, aby na něj nesvítilo slunce: horní část trubky, vidět je z obou stran."""
    u = np.radians(np.linspace(-25, 205, 17))
    kraj = np.column_stack([0 * u, np.cos(u), np.sin(u)])
    konce = delka * (.35 + .65 * np.clip(np.sin(u) + .35, 0, 1))
    for r, z_ in ((polomer, 1), (polomer - .006, -1)):
        a = np.array([x, y, z]) + kraj * r
        b = a + np.column_stack([konce, 0 * u, 0 * u])
        i = np.arange(len(u) - 1)
        m.pridej(np.vstack([a, b]), np.vstack([kraj, kraj]) * z_, np.vstack([np.column_stack([i, i + 1, i + 1 + len(u)]), np.column_stack([i, i + 1 + len(u), i + len(u)])]), CERNA)


def _komora(m, x, y, z, pocet, stit=False):
    """Skříň s několika světly nad sebou, (x, y, z) je střed zadní stěny dole. Vrátí středy světel shora."""
    h, s, d = KOMORA * pocet, .30, .20
    m.lat((x + d / 2, y, z), (x + d / 2, y, z + h), s, d, SKRIN, (1, 0, 0), .022)
    if stit:                                                            # u rychlejších silnic je za světly černý štít s bílým lemem
        m.lat((x + .02, y, z - .14), (x + .02, y, z + h + .14), .62, .012, RAM, (1, 0, 0))
        m.lat((x + .028, y, z - .10), (x + .028, y, z + h + .10), .54, .012, CERNA, (1, 0, 0))
    return [(x + d + .002, y, z + h - KOMORA * (i + .5)) for i in range(pocet)]


def _svetla(m, x, y, z, stit=False):
    """Červená, oranžová a zelená pro auta."""
    for cislo, (a, b, c) in enumerate(_komora(m, x, y, z, 3, stit), 1):
        _kruh(m, a, b, c, .118, CERNA)
        _kruh(m, a + .003, b, c, .105, sklo(cislo))
        _strizka(m, a - .004, b, c, .125)


def _panacek(m, x, y, z, cislo):
    """Stojící (1) nebo kráčející (3) postava. Kráčí doleva, stejně jako na českých semaforech."""
    p = sklo(cislo)
    _kruh(m, x, y, z + .068, .017, p, 14)

    def tah(a, b, sirka):
        m.lat((x, y + a[0], z + a[1]), (x, y + b[0], z + b[1]), sirka, .003, p, (1, 0, 0))

    if cislo == 1:
        tah((0, .047), (0, -.012), .036)
        for s in (1, -1):
            tah((s * .027, .044), (s * .030, -.010), .011)
            tah((s * .010, -.010), (s * .011, -.082), .015)
    else:
        tah((0, .047), (.002, -.012), .034)
        for a, b, c in (((-.014, .040), (-.034, .014), (-.052, .004)), ((.014, .040), (.030, .012), (.034, -.012))):
            tah(a, b, .011)
            tah(b, c, .010)
        for a, b, c in (((-.004, -.008), (-.026, -.042), (-.044, -.080)), ((.006, -.008), (.016, -.046), (.046, -.074))):
            tah(a, b, .015)
            tah(b, c, .013)


def _sloup(m, r, vyska):
    _patka(m, r, ZINEK)
    m.trubka([(0, 0, 0), (0, 0, vyska)], [r, r * .94], ZINEK)
    m.rotacni([(r * 1.05, vyska - .02), (r * 1.05, vyska + .015), (0, vyska + .04)], ZINEK, stran=14)


def _uchyt(m, x, y, vysky):
    for z in vysky:
        m.trubka([(0, y, z), (x + .01, y, z)], .016, GRAFIT, 8)


def semafor_auta():
    m = Model()
    _sloup(m, .057, 3.45)
    _uchyt(m, .10, 0, (2.52, 3.22))
    _svetla(m, .10, 0, 2.42)
    m.valec_kolize(.075, 3.4)
    return m


def semafor_vyloznik():
    """Sloup s výložníkem nad jízdní pruhy: jedno světlo na sloupu, druhé visí nad vozovkou."""
    m = Model()
    _patka(m, .10, ZINEK)
    m.trubka([(0, 0, 0), (0, 0, 1.4), (0, 0, 1.45), (0, 0, 4.7)], [.098, .096, .084, .072], ZINEK)
    o = _oblouk(0, 4.7, .75, VYSKA_VYLOZNIKU)[:, [1, 0, 2]]                                            # rameno vede doprava, od řidiče doleva nad silnici
    m.trubka(np.vstack([o, [0, VYLOZENI + .25, VYSKA_VYLOZNIKU + .16]]), np.linspace(.070, .042, len(o) + 1), ZINEK, 14)
    _uchyt(m, .13, 0, (2.52, 3.22))
    _svetla(m, .13, 0, 2.42)
    z = VYSKA_VYLOZNIKU - .60
    for y in (VYLOZENI - .07, VYLOZENI + .07):
        m.trubka([(0, y, z + .20), (0, y, VYSKA_VYLOZNIKU + .13)], .014, GRAFIT, 8)
        m.trubka([(0, y, z + .22), (.09, y, z + .22)], .014, GRAFIT, 8)
        m.trubka([(0, y, z + .60), (.09, y, z + .60)], .014, GRAFIT, 8)
    _svetla(m, .08, VYLOZENI, z - .25, True)
    m.valec_kolize(.11, 4.6)
    return m


def semafor_chodci():
    m = Model()
    _sloup(m, .05, 2.95)
    _uchyt(m, .09, 0, (2.22, 2.62))
    for cislo, (x, y, z) in zip((1, 3), _komora(m, .09, 0, 2.12, 2)):
        _kruh(m, x, y, z, .118, CERNA)
        _panacek(m, x + .004, y, z, cislo)
        _strizka(m, x - .004, y, z, .125, .13)
    m.lat((.075, 0, 1.00), (.075, 0, 1.20), .09, .05, ((214, 160, 16), .5, 0), (1, 0, 0), .010)          # žlutá krabička s tlačítkem
    _kruh(m, .1015, 0, 1.10, .022, ((150, 20, 14), .4, 0), 14)
    m.valec_kolize(.07, 2.9)
    return m


MODELY = dict(semafor_auta=semafor_auta, semafor_vyloznik=semafor_vyloznik, semafor_chodci=semafor_chodci)


def hlavni():
    VYSTUP.mkdir(parents=True, exist_ok=True)
    modely, popis = {}, {}
    for jmeno, vyrob in MODELY.items():
        m = vyrob()
        cast = ("semafor", *m.cast()[1:])
        modely[jmeno] = [cast]
        popis[jmeno] = dict(od=cast[1].min(0)[[0, 2, 1]].round(3).tolist(), do=cast[1].max(0)[[0, 2, 1]].round(3).tolist(), trojuhelniku=len(cast[4]), kolize=m.kolize)
        print(f"  {jmeno}: {len(cast[4])} trojúhelníků, výška {popis[jmeno]['do'][2]} m")
    glb.zapis(VYSTUP / "semafory.glb", modely, {"semafor": (255, 255, 255)})
    (VYSTUP / "semafory.json").write_text(json.dumps(dict(jednotky="metry", modely=popis), ensure_ascii=False, indent=1), encoding="utf-8")


def obrazek(soubor):
    """Náhled zepředu a z boku bez Unrealu; svítí všechna světla naráz."""
    from PIL import Image, ImageDraw
    k, w, h = 150, 1500, 950
    o = Image.new("RGB", (w, h), (120, 150, 180))
    d = ImageDraw.Draw(o)
    for sloupec, vyrob in ((130, semafor_auta), (330, semafor_vyloznik), (1230, semafor_chodci)):
        for posun, natoceni in ((0, 0.0), (90 if vyrob is not semafor_vyloznik else -90, 75.0)):
            c, s = math.cos(math.radians(natoceni)), math.sin(math.radians(natoceni))
            _, b, _, uv, t, barvy = vyrob().cast()
            x, y, z = b[:, 0], b[:, 2], b[:, 1]
            hloubka, stranou = x * c - y * s, x * s + y * c
            for i in np.argsort(hloubka[t].mean(1)):
                r = t[i]
                p = [(sloupec + posun + stranou[j] * k, h - 25 - z[j] * k) for j in r]
                n = np.cross(b[r[1]] - b[r[0]], b[r[2]] - b[r[0]])
                sv = .55 + .45 * abs(n[1]) / max(np.linalg.norm(n), 1e-9) if uv[r[0], 0] < 2 else 1
                d.polygon(p, fill=tuple(int(v * sv) for v in barvy[r[0]]))
    o.save(soubor)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    a = argparse.ArgumentParser()
    a.add_argument("--obrazek")
    v = a.parse_args()
    hlavni()
    if v.obrazek:
        obrazek(v.obrazek)
