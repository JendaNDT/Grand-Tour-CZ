"""Vyrobí zvuky tramvaje: jízdu, dveře a zvonek. Všechno je spočítané, žádná nahrávka.

Spuštění:  python tramvaj/zvuky.py        (pár vteřin)
Jízda je smyčka: hukot kol na kolejích, bručení motorů a tiché cvakání spojek. Hra ji podle rychlosti zesiluje a zvyšuje.
"""
import sys
from pathlib import Path

import numpy as np

KOREN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOREN / "auta"))
import zvuky as Z  # noqa: E402

CIL = KOREN / "vystup" / "tramvaj" / "zvuky"
SR, plynule, pasmo = Z.SR, Z.plynule, Z.pasmo


def jizda():
    """Smyčka pro 30 km/h. Všechny tóny mají v délce smyčky celý počet kmitů, takže na sebe navazuje."""
    delka = 4.0
    n = int(delka * SR)
    t = np.arange(n) / SR
    hz = lambda f: round(f * delka) / delka                                                                  # noqa: E731
    huk = pasmo(Z.NAHODA.normal(size=n), 60, 420, 1)
    huk *= 1 + 0.22 * np.sin(2 * np.pi * hz(3.25) * t) + 0.10 * np.sin(2 * np.pi * hz(7.5) * t + 1)
    kov = pasmo(Z.NAHODA.normal(size=n), 700, 2600, 2)
    motor = sum(a * np.sin(2 * np.pi * hz(f) * t + 0.35 * np.sin(2 * np.pi * hz(5.25) * t) + f) for f, a in ((118, 1.0), (236, .6), (354, .35), (590, .30), (826, .16)))
    skripot = pasmo(Z.NAHODA.normal(size=n), 2850, 3150, 4) * (0.5 + 0.5 * np.sin(2 * np.pi * hz(0.5) * t)) ** 4
    klap = np.zeros(n)
    for z in (0.35, 0.57, 2.10, 2.32):                      # dvě nápravy podvozku přes styk kolejnic
        i = np.arange(int(.12 * SR))
        klap[(int(z * SR) + i) % n] += np.exp(-i / SR / .018) * (np.sin(2 * np.pi * 165 * i / SR) + .5 * np.sin(2 * np.pi * 410 * i / SR))
    y = huk / huk.std() + 0.16 * kov / kov.std() + 0.34 * motor / motor.std() + 0.05 * skripot / skripot.std() + 0.8 * klap
    return y * 0.17 / np.sqrt(np.mean(y ** 2))


def zvonek():
    """Dvojité zazvonění na chodce: úder do ocelové misky."""
    n = int(1.5 * SR)
    y = np.zeros(n)
    for zac, sila in ((0.0, 1.0), (0.17, .9), (0.34, .95), (0.51, .85)):
        i = int(zac * SR)
        t = np.arange(n - i) / SR
        y[i:] += sila * plynule(t / .0008) * sum(a * np.exp(-t / d) * np.sin(2 * np.pi * f * t) for f, d, a in
                                                ((1180, .42, 1.0), (1187, .40, .6), (2790, .20, .62), (4930, .09, .35), (7400, .04, .18)))
    y *= 1 - plynule((np.arange(n) / SR - 1.3) / .2)
    return y * 0.8 / np.abs(y).max()


def _pohon(t, od, delka, f0, f1):
    """Elektrický pohon dveří: tón, který se rozjede a zase zastaví."""
    q = np.clip((t - od) / delka, 0, 1)
    obalka = plynule(q / .12) * (1 - plynule((q - .85) / .15))
    faze = 2 * np.pi * np.cumsum(np.interp(q, (0, .2, .8, 1), (f0, f1, f1, f0))) / SR
    return obalka * (np.sin(faze) + .5 * np.sin(2 * faze + 1) + .25 * np.sin(3 * faze) + .5 * pasmo(Z.NAHODA.normal(size=len(t)), 500, 3500))


def dvere(zavrit):
    n = int((3.0 if zavrit else 2.1) * SR)
    t = np.arange(n) / SR
    zac = 0.95 if zavrit else 0.05
    y = 0.10 * _pohon(t, zac, 1.55, 95, 150)
    if zavrit:                                               # výstraha před zavřením: tři pípnutí
        for z in (0.0, .28, .56):
            i = (t >= z) & (t < z + .17)
            q = t[i] - z
            y[i] += 0.16 * plynule(q / .008) * (1 - plynule((q - .14) / .03)) * (np.sin(2 * np.pi * 1320 * q) + .3 * np.sin(2 * np.pi * 2640 * q))
    rana = Z.rana(.4, [(0.0, [(88, .05, .30), (190, .03, .22), (620, .012, .10)], .30, (150, 2500), .02)])
    for z, k in ((zac, .35), (zac + 1.55, .75)):
        i = int(z * SR)
        y[i:i + len(rana)] += k * rana[:n - i]
    return y * (1 - plynule((t - n / SR + .06) / .06))


def hlavni():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    CIL.mkdir(parents=True, exist_ok=True)
    for jmeno, y in dict(S_TramvajJizda=jizda(), S_TramvajZvonek=zvonek(), S_TramvajDvereOtevrit=dvere(False), S_TramvajDvereZavrit=dvere(True)).items():
        Z.zapis(CIL / f"{jmeno}.wav", y)
        if jmeno == "S_TramvajJizda" and abs(y[0] - y[-1]) > 2 * np.percentile(np.abs(np.diff(y)), 99):
            raise SystemExit("Smyčka jízdy na sebe nenavazuje, bylo by slyšet lupnutí.")
        print(f"  {jmeno}: {len(y) / SR:.2f} s, špička {np.abs(y).max():.2f}")


if __name__ == "__main__":
    hlavni()
