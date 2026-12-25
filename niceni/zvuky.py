"""Vyrobí zvuky ničení: tříštění skla, praskání dřeva, drolení kamene, řinčení kovu, dopad kostky a švihnutí při hodu.

    python niceni/zvuky.py [--ukazka SOUBOR.wav]        (stačí numpy, trvá pár vteřin)

Všechno je spočítané, žádná nahrávka. Od každého zvuku je několik obměn, aby se neopakoval stejný. Výsledek je ve vystup/niceni/zvuky.
"""
import sys
from pathlib import Path

import numpy as np

KOREN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOREN))
from auta.zvuky import SR, pasmo, plynule, zapis  # noqa: E402

CIL = KOREN / "vystup" / "niceni" / "zvuky"
OBMEN = {"S_Sklo": 3, "S_Drevo": 3, "S_Kamen": 3, "S_Kov": 2, "S_Kostka": 2, "S_Hod": 1}


def _cinknuti(y, r, cas, tony, sila, doba):
    """Přičte jeden doznívající náraz: `tony` jsou kmitočty, vyšší doznívají rychleji."""
    i = int(cas * SR)
    n = min(len(y) - i, int(doba * 7 * SR))
    if n <= 0:
        return
    t = np.arange(n) / SR
    y[i:i + n] += sila * plynule(t / .0006) * sum(a * np.exp(-t / (doba * (tony[0] / f) ** .7)) * np.sin(2 * np.pi * f * t + p)
                                                  for f, a, p in zip(tony, 1 / np.arange(1, len(tony) + 1) ** .8, r.uniform(0, 6.28, len(tony))))


def _konec(y, sila):
    t = np.arange(len(y)) / SR
    y = y * (1 - plynule((t - t[-1] + .08) / .08))
    return y / np.abs(y).max() * sila


def sklo(r):
    """Prasknutí tabulky a za ním déšť střepů, který řídne."""
    y = np.zeros(int(1.7 * SR))
    t = np.arange(len(y)) / SR
    y += .55 * pasmo(r.normal(size=len(y)), 2200, 11000, 1) * np.exp(-t / .028) + .22 * pasmo(r.normal(size=len(y)), 500, 2600) * np.exp(-t / .018)
    y += .07 * pasmo(r.normal(size=len(y)), 4500, 13000, 1) * np.exp(-t / .22)
    for _ in range(150):
        cas = r.exponential(.23) if r.random() < .75 else r.uniform(.25, 1.3)
        f = np.exp(r.uniform(np.log(2300), np.log(8200)))
        _cinknuti(y, r, cas, [f, f * r.uniform(1.45, 1.8), f * r.uniform(2.1, 2.7)], .11 * r.uniform(.25, 1) * np.exp(-cas / .7), r.uniform(.012, .075))
    return _konec(y, .85)


def drevo(r):
    """Suché prasknutí: rychlá řada lupnutí, která rozezní desku, a pár třísek."""
    y = np.zeros(int(.95 * SR))
    t = np.arange(len(y)) / SR
    casy = np.sort(np.concatenate([[0], r.exponential(.028, 16), .06 + r.exponential(.11, 11)]))
    deska = r.uniform(170, 240)
    for i, cas in enumerate(casy):
        sila = (1.0 if i == 0 else .55 * r.uniform(.2, 1)) * np.exp(-cas / .22)
        _cinknuti(y, r, cas, [deska * k * r.uniform(.94, 1.06) for k in (1, 2.3, 3.9, 6.4)], .5 * sila, .024)
        j = int(cas * SR)
        n = min(len(y) - j, int(.03 * SR))
        if n > 0:
            y[j:j + n] += .75 * sila * pasmo(r.normal(size=n), 900, 6500, 1) * np.exp(-np.arange(n) / SR / r.uniform(.002, .006))
    y += .05 * pasmo(r.normal(size=len(y)), 1500, 7000, 1) * np.exp(-t / .12)
    return _konec(y, .80)


def kamen(r):
    """Tupý náraz do zdiva a po něm sypání drti."""
    y = np.zeros(int(1.5 * SR))
    t = np.arange(len(y)) / SR
    y += plynule(t / .001) * (.8 * np.sin(2 * np.pi * 74 * t) * np.exp(-t / .055) + .5 * np.sin(2 * np.pi * 131 * t) * np.exp(-t / .035)
                              + .75 * pasmo(r.normal(size=len(y)), 180, 2600) * np.exp(-t / .030))
    for _ in range(95):
        cas = .04 + (r.exponential(.20) if r.random() < .7 else r.uniform(.1, 1.0))
        f = np.exp(r.uniform(np.log(480), np.log(3200)))
        _cinknuti(y, r, cas, [f, f * r.uniform(1.5, 2.1)], .16 * r.uniform(.2, 1) * np.exp(-cas / .5), r.uniform(.002, .007))
    drt = pasmo(r.normal(size=len(y)), 1200, 6500, 1) * np.clip(pasmo(r.normal(size=len(y)), 6, 45) * 6, 0, 1)
    return _konec(y + .30 * drt * plynule(t / .06) * np.exp(-t / .33), .85)


def kov(r):
    """Kovaná mříž nebo lustr: neharmonické tóny, které dlouho znějí, a zařinčení."""
    y = np.zeros(int(2.0 * SR))
    zaklad = r.uniform(270, 380)
    for i, cas in enumerate(np.concatenate([[0], .03 + r.exponential(.16, 12)])):
        f = zaklad * r.uniform(.9, 1.7) * (1 if i == 0 else r.uniform(1, 3.2))
        _cinknuti(y, r, cas, [f, f * 2.32, f * 4.25, f * 6.63, f * 9.38], (1.0 if i == 0 else .45 * r.uniform(.2, 1)) * np.exp(-cas / .5), r.uniform(.10, .26))
    t = np.arange(len(y)) / SR
    return _konec(y + .5 * pasmo(r.normal(size=len(y)), 1500, 8000, 1) * np.exp(-t / .006), .75)


def kostka(r):
    """Žulová kostka na dlažbě: krátké klapnutí a dva odskoky."""
    y = np.zeros(int(.55 * SR))
    for cas, sila in ((0, 1), (.13, .35), (.215, .16)):
        _cinknuti(y, r, cas, [r.uniform(1050, 1250), 2350, 3900], .6 * sila, .006)
        _cinknuti(y, r, cas, [r.uniform(190, 230), 410], .7 * sila, .012)
    return _konec(y, .70)


def hod(r):
    """Švihnutí paže."""
    y = r.normal(size=int(.34 * SR))
    t = np.arange(len(y)) / SR / .34
    return _konec((pasmo(y, 250, 900) * (1 - t) + pasmo(y, 600, 2200) * t) * np.sin(np.pi * t) ** 3, .35)


def hlavni():
    CIL.mkdir(parents=True, exist_ok=True)
    hotove = {}
    for poradi, (jmeno, pocet) in enumerate(OBMEN.items()):
        for i in range(pocet):
            y = globals()[jmeno[2:].lower()](np.random.default_rng(700 + poradi * 10 + i))
            cele = f"{jmeno}_{i + 1}"
            zapis(CIL / f"{cele}.wav", y)
            hotove[cele] = y
            f, s = np.fft.rfftfreq(len(y), 1 / SR), np.abs(np.fft.rfft(y)) ** 2
            print(f"{cele}: {len(y) / SR:.2f} s, špička {np.abs(y).max():.2f}, těžiště {np.sum(f * s) / s.sum():.0f} Hz")
    if "--ukazka" in sys.argv:
        ticho = np.zeros(int(.25 * SR))
        zapis(Path(sys.argv[sys.argv.index("--ukazka") + 1]), np.concatenate([v for y in hotove.values() for v in (y, ticho)]))
    print("HOTOVO", CIL)


if __name__ == "__main__":
    hlavni()