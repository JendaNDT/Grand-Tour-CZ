"""Zkouška dopravy a chodců bez Unrealu: pustí provoz/logika.py na skutečné síti ulic a hledá srážky a zácpy.

python testy/test_provozu.py [--soubor vystup/plzen_centrum/provoz.json] [--minut 6] [--aut 45] [--chodcu 60] [--seminko 1]

Hráč se při tom prochází, chvíli stojí na silnici a chvíli jezdí autem, takže se vyzkouší i zastavování před ním.
S --bourat místo toho pořád naráží do aut, aby se vyzkoušelo, že si s tím provoz poradí.
"""
import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from provoz import jazyk  # noqa: E402
from provoz.jazyk import Vector  # noqa: E402
from provoz.logika import Provoz  # noqa: E402
from provoz.vychozi import hodnoty  # noqa: E402

KROK = 1 / 30

class Zkouska(Provoz):
    def __init__(self, data, aut, chodcu):
        typy = {j: t.strip("\"'") for j, t in Provoz.__annotations__.items()}
        for jmeno, h in hodnoty(typy, data, aut, chodcu).items():
            if typy[jmeno] == "Vector[]":
                h = [Vector(*v) for v in h]
            setattr(self, jmeno, Vector(*h) if typy[jmeno] == "Vector" else list(h) if typy[jmeno].endswith("[]") else h)

    def vidi(self, b):
        return False


def osy_auta(p, a):
    v, z = p.bod_auta(a, p.AS[a] + 130), p.bod_auta(a, p.AS[a] - 130)
    d = v - z
    k = math.hypot(d.x, d.y) or 1
    return (v.x + z.x) / 2, (v.y + z.y) / 2, d.x / k, d.y / k, (v.z + z.z) / 2


def prekryv(a, b, pul=(212.0, 84.0)):
    """Protínají se obrysy dvou aut?"""
    dx, dy = b[0] - a[0], b[1] - a[1]
    if dx * dx + dy * dy > 460 ** 2 or abs(a[4] - b[4]) > 250:
        return False
    for ox, oy in ((a[2], a[3]), (-a[3], a[2]), (b[2], b[3]), (-b[3], b[2])):
        dosah = sum(pul[0] * abs(c[2] * ox + c[3] * oy) + pul[1] * abs(-c[3] * ox + c[2] * oy) for c in (a, b))
        if abs(dx * ox + dy * oy) >= dosah:
            return False
    return True


def bezi(data, minut, aut, chodcu, seminko, hrac=True, podrobne=False, bourat=False):
    jazyk.generator.seed(seminko)
    p = Zkouska(data, aut, chodcu)
    blizke = [t for t in range(len(p.TN)) if math.hypot(p.TBody[p.TOd[t]].x, p.TBody[p.TOd[t]].y) < 38000]      # hráč chodí po středu mapy
    p.trasa_hrace = blizke[seminko * 37 % len(blizke)]
    start = p.HracPos = p.TBody[p.TOd[p.trasa_hrace]]
    p.VuzPos = Vector(start.x, start.y, start.z + 5000)          # hráčovo auto je zatím mimo
    n = Counter()
    rychlost, stani, dvojice, sraz_chodec, uvizla = [], [], {}, {}, {}
    kroku = int(minut * 60 / KROK)
    ujeto = 0.0
    for k in range(kroku):
        cas = k * KROK
        faze = int(cas // 45) % 4                                # venku, stojí na silnici, jede autem, venku
        if bourat:
            _bourej(p, k)
        elif hrac:
            _hrac(p, faze, k)
        pred = p.AStav[:]
        p.krok(KROK)
        for a in range(aut):
            ujeto += p.AV[a] * KROK if p.AStav[a] == 1 else 0
            n["nových aut"] += pred[a] == 0 and p.AStav[a] == 1
            n["nabouraných hráčem"] += pred[a] == 1 and p.AStav[a] == 2
        n["odhozený hráč"] += p.HracOdhod.z > 0
        n["troubení"] += p.Houka >= 0
        p.HracOdhod, p.Houka = Vector(), -1
        if k % 5 == 0:
            _hlidej(p, k, dvojice, sraz_chodec, uvizla)
        if k % 30 == 0:
            jede = [a for a in range(aut) if p.AStav[a] == 1]
            rychlost += [p.AV[a] for a in jede]
            stani.append(sum(p.ACeka[a] > 20 for a in jede))
    n["ujeto km"] = round(ujeto / 1e5, 1)
    n["průměrná rychlost km/h"] = round(sum(rychlost) / max(len(rychlost), 1) * 0.036, 1)
    n["aut najednou"] = round(len(rychlost) / max(kroku // 30, 1), 1)
    n["nejvíc aut stojících přes 20 s"] = max(stani)
    if podrobne:
        for nazev, d in (("auto do auta", dvojice), ("auto do chodce", sraz_chodec), ("stojí přes minutu", uvizla)):
            for klic, popis in list(d.items())[:12]:
                print("  ", nazev, klic, popis)
    return dict(n), len(dvojice), len(sraz_chodec), len(uvizla), p


def _hrac(p, faze, k):
    """Hráč: jde po chodníku, stoupne si před auto, sedne do auta a popojíždí, zase jde."""
    p.HracRidi = faze == 2
    if faze in (0, 3):
        i = int(p.Cas * 1.5) % p.TN[p.trasa_hrace]
        p.HracPos = p.TBody[p.TOd[p.trasa_hrace] + i]
        p.HracVel = Vector(100.0, 0.0, 0.0)
    elif faze == 1 and k % 1350 == 0 or faze == 2 and k % 1350 == 0:
        u = max(range(len(p.UOd)), key=lambda u: (not p.USpojka[u] and p.UN[u] > 40) / (1 + jazyk.delka2d(p.bod_useku(u, p.UL[u] / 2) - p.HracPos)))
        p.usek_hrace, p.s_hrace = u, p.UL[u] / 2
        volno = p.UPosledni[u] < 0 or all(abs(p.AS[a] - p.s_hrace) > 1500 for a in range(len(p.AS)) if p.AStav[a] == 1 and p.AUsek[a] == u)
        if not volno:
            p.s_hrace = None
    if faze in (1, 2) and p.s_hrace is not None:
        u = p.usek_hrace
        b, q = p.bod_useku(u, p.s_hrace), p.bod_useku(u, p.s_hrace - 60)
        if faze == 1:
            p.HracPos, p.HracVel = b, Vector()
        else:
            v = 250.0 if p.s_hrace < p.UL[u] - 900 else 0.0
            p.s_hrace += v * KROK
            p.VuzPos, p.VuzSmer = b, jazyk.smer2d(b - q)
            p.VuzVel, p.HracPos = p.VuzSmer * v, b
    if faze not in (2,):
        p.VuzPos, p.VuzVel = Vector(p.HracPos.x, p.HracPos.y, p.HracPos.z + 5000), Vector()


def _bourej(p, k):
    """Každých deset vteřin narazí zezadu do některého auta a jede dál."""
    f = k % 300
    if f == 0:
        jede = [a for a in range(len(p.AStav)) if p.AStav[a] == 1]
        p.cil = min(jede, key=lambda a: abs(jazyk.delka2d(p.APos[a] - p.HracPos) - 6000)) if jede else None
    if p.cil is None:
        return
    p.HracRidi, a = True, p.cil
    if p.AStav[a] == 1:
        w = jazyk.smer2d(p.ASmer[a])
        p.VuzSmer, p.VuzVel = w, w * (p.AV[a] + 900.0)
        p.VuzPos = p.APos[a] - w * max(450.0 + (60 - f) * 30.0, 380.0)
    else:
        p.VuzVel = Vector()
    p.HracPos = p.VuzPos


def zkontroluj_rady(p):
    """Sedí po všech nárazech a odjezdech řady aut a počty povolení?"""
    miri = [0] * len(p.UOd)
    for a in range(len(p.AStav)):
        if p.AStav[a] == 1:
            d = p.ADalsi[a]
            if d >= 0 and p.USpojka[p.AUsek[a]]:
                miri[d] += 1
            if d >= 0 and p.ASmi[a]:
                miri[p.Dalsi[p.UDalsiOd[d]]] += 1
    chyb = sum(x != y for x, y in zip(miri, p.UMiri))
    for u in range(len(p.UOd)):
        rada, a = [], p.UPrvni[u]
        while a >= 0 and len(rada) < 100:
            rada.append(a)
            a = p.AVzadu[a]
        cekam = sorted((a for a in range(len(p.AStav)) if p.AStav[a] == 1 and p.AUsek[a] == u), key=lambda a: -p.AS[a])
        chyb += rada != cekam or p.UPosledni[u] != (cekam[-1] if cekam else -1)
    lidi = [0] * len(p.POd)
    for c in range(len(p.CStav)):
        if p.CStav[c] in (1, 2, 3) and p.CPrechod[c] >= 0:
            lidi[p.CPrechod[c]] += 1
    if p.HracPrechod >= 0:
        lidi[p.HracPrechod] += 1
    return chyb + sum(x != y for x, y in zip(lidi, p.PChodcu))


def _hlidej(p, k, dvojice, sraz_chodec, uvizla):
    jede = [a for a in range(len(p.AStav)) if p.AStav[a] == 1]
    o = {a: osy_auta(p, a) for a in jede}
    for i, a in enumerate(jede):
        for b in jede[i + 1:]:
            if abs(o[a][0] - o[b][0]) < 460 and prekryv(o[a], o[b]):
                dvojice.setdefault((a, b, k // 300), f"v {k * KROK:.0f}. s na [{o[a][0] / 100:.0f}, {o[a][1] / 100:.0f}], úseky {p.AUsek[a]} a {p.AUsek[b]}, rychlosti {p.AV[a]:.0f} a {p.AV[b]:.0f}")
        if p.ACeka[a] > 60:
            uvizla.setdefault((a, k // 1800), f"v {k * KROK:.0f}. s na [{o[a][0] / 100:.0f}, {o[a][1] / 100:.0f}], úsek {p.AUsek[a]} ({p.AS[a]:.0f} z {p.UL[p.AUsek[a]]:.0f}), další {p.ADalsi[a]}, smí {p.ASmi[a]}")
    for c, q in enumerate(p.CPos):
        if p.CStav[c] in (1, 2, 3):
            for a in jede:
                x = o[a]
                dx, dy = q.x - x[0], q.y - x[1]
                if abs(dx * x[2] + dy * x[3]) < 235 and abs(-dx * x[3] + dy * x[2]) < 105 and abs(q.z - x[4]) < 200 and p.AV[a] > 30:
                    sraz_chodec.setdefault((a, c, k // 300), f"v {k * KROK:.0f}. s na [{q.x / 100:.0f}, {q.y / 100:.0f}], chodec stav {p.CStav[c]}, přechod {p.CPrechod[c]}, auto {p.AV[a]:.0f}")


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--soubor", type=Path, default=Path(__file__).resolve().parents[1] / "vystup" / "plzen_centrum" / "provoz.json")
    a.add_argument("--minut", type=float, default=6)
    a.add_argument("--aut", type=int, default=45)
    a.add_argument("--chodcu", type=int, default=60)
    a.add_argument("--seminko", type=int, default=1)
    a.add_argument("--bez-hrace", action="store_true")
    a.add_argument("--bourat", action="store_true")
    v = a.parse_args()
    cisla, auta, chodci, uvizla, p = bezi(json.loads(v.soubor.read_text(encoding="utf-8")), v.minut, v.aut, v.chodcu, v.seminko, not v.bez_hrace, True, v.bourat)
    print(f"Zkouška provozu, {v.minut:g} min:", ", ".join(f"{k} {x}" for k, x in cisla.items()))
    print(f"Srážky aut: {auta}, srážky s chodci: {chodci}, auta stojící přes minutu: {uvizla}")
    rady = zkontroluj_rady(p)
    print("Řady aut a počty na přechodech sedí." if rady == 0 else f"Řady aut nebo počty na přechodech nesedí ({rady}).")
    ok = auta == 0 and chodci == 0 and rady == 0 and (uvizla == 0 or v.bourat) and cisla["ujeto km"] > v.minut
    print("Provoz je v pořádku." if ok else "V provozu je chyba.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
