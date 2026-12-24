"""Vyrobí zvuky Radbuzy: motor ve čtyřech otáčkách, startování, vypnutí a dveře, a k tomu projíždějící auto a klakson
pro ostatní řidiče. Všechno je spočítané, žádná nahrávka.

Spuštění:  python auta/zvuky.py [-- --ukazka SOUBOR.wav]        (stačí numpy, trvá pár vteřin)
Motor je čtyřválec: na dvě otáčky připadají čtyři zážehy. Každý zážeh je krátký tlakový pulz, který rozezní výfuk, sání a plech.
Smyčky se počítají dokola (kruhově), takže na sebe konec a začátek přesně navazují.
"""
import sys
import wave
from pathlib import Path

import numpy as np

CIL = Path(__file__).resolve().parent.parent / "vystup" / "auta" / "zvuky"
SR = 48000
OTACKY = (850, 1700, 3100, 5200)            # stejné hodnoty má v ZVUK_OTACKY do_unrealu/auto.py
VALCE = np.array([1.0, 0.90, 1.06, 0.95])   # každý válec zní trochu jinak
NAHODA = np.random.default_rng(1850)


def plynule(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def pasmo(x, od=None, do=None, strmost=2):
    """Propustí jen kmitočty od–do (Hz). Počítá dokola, smyčka zůstane smyčkou."""
    f = np.fft.rfftfreq(len(x), 1 / SR)
    h = np.ones_like(f)
    if do:
        h /= np.sqrt(1 + (f / do) ** (2 * strmost))
    if od:
        h *= 1 - 1 / np.sqrt(1 + (f / od) ** (2 * strmost))
    return np.fft.irfft(np.fft.rfft(x) * h, len(x))


def dozvuk(delka, tony, sum_=0.0, sum_doba=0.02):
    """Odezva výfuku nebo plechu: doznívající tóny (kmitočet, doba doznění v s, síla) a trocha šumu."""
    t = np.arange(int(delka * SR)) / SR
    y = sum(a * np.exp(-t / d) * np.sin(2 * np.pi * f * t) for f, d, a in tony)
    return y + sum_ * NAHODA.normal(size=len(t)) * np.exp(-t / sum_doba)


def dokola(x, odezva):
    n = len(x)
    h = np.zeros(n)
    np.add.at(h, np.arange(len(odezva)) % n, odezva)
    return np.fft.irfft(np.fft.rfft(x) * np.fft.rfft(h), n)


# Výfuk: trubka dlouhá necelé tři metry má tóny asi po 85 Hz, tlumič ubírá výšky.
VYFUK = dozvuk(0.16, [(43, .045, .55), (128, .040, 1.0), (214, .030, .85), (301, .024, .62), (389, .018, .45), (478, .014, .32),
                      (655, .010, .20), (842, .007, .12)], .05, .012)
SANI = dozvuk(0.06, [(175, .016, .6), (262, .013, .8), (540, .007, .4)], .10, .006)
BLOK = dozvuk(0.03, [(1150, .0030, .5), (1870, .0022, .5), (2900, .0015, .35), (4300, .0010, .2)], .2, .002)


def zazehy(n, casy, sily, otacky):
    """Tlakové pulzy. Pulz trvá pořád stejný kus otáčky, ve vysokých otáčkách je proto krátký a ostrý."""
    x = np.zeros(n)
    for c, s, r in zip(casy, sily, np.broadcast_to(otacky, np.shape(casy))):
        doba = 24 / 360 * 60 / r
        t = np.arange(int(5 * doba * SR)) / SR / doba
        p = t * np.exp(1 - t) - 0.35 * (t / 2.2) * np.exp(1 - t / 2.2)
        z = c * SR
        i = int(z)
        x[(np.arange(len(p)) + i) % n] += s * p * (1 - (z - i)) / doba * 0.004
        x[(np.arange(len(p)) + i + 1) % n] += s * p * (z - i) / doba * 0.004
    return x


def motor(n, casy, sily, otacky, klepani):
    pulzy = zazehy(n, casy, sily, otacky)
    vyfuk = pasmo(dokola(pulzy, VYFUK), 32, 1100)
    sani = pasmo(dokola(pulzy, SANI), 120, 1800)
    obalka = pasmo(np.abs(pulzy), None, 400)
    syceni = pasmo(NAHODA.normal(size=n), 700, 5200) * np.clip(obalka, 0, None)
    ventily = np.zeros(n)                       # dvě klepnutí na každý zážeh
    for c, s in zip(np.r_[casy, np.asarray(casy) + 0.31 * np.median(np.diff(casy))], NAHODA.uniform(.5, 1, 2 * len(casy))):
        ventily[int(c * SR) % n] += s
    ventily = dokola(ventily, BLOK)
    norm = lambda y: y / (np.sqrt(np.mean(y ** 2)) + 1e-12)
    y = norm(vyfuk) + 0.42 * norm(sani) + 0.11 * norm(syceni) + klepani * norm(ventily)
    return np.tanh(0.75 * norm(y)) / 0.75


def smycka(otacky):
    cyklu = round(2.6 * otacky / 120)
    n = round(cyklu * 120 / otacky * SR)
    klid = np.interp(otacky, (850, 3000), (1, 0.25))              # na volnoběh běží motor trochu nepravidelně
    k = np.arange(4 * cyklu)
    casy = (k + 0.25 + klid * 0.020 * NAHODA.normal(size=len(k))) * n / SR / len(k)
    sily = VALCE[k % 4] * (1 + klid * 0.13 * NAHODA.normal(size=len(k)))
    y = motor(n, casy, sily, otacky, np.interp(otacky, (850, 5200), (0.15, 0.06)))
    y -= y.mean()
    return y * 0.20 / np.sqrt(np.mean(y ** 2))


def promenne_otacky(delka, prubeh):
    """Zážehy při měnících se otáčkách. prubeh(t) -> otáčky za minutu."""
    t = np.arange(int(delka * SR)) / SR
    faze = np.cumsum(prubeh(t)) / SR / 30
    k = np.arange(1, int(faze[-1]))
    casy = np.interp(k, faze, t)
    return t, k, casy, np.maximum(prubeh(casy), 250)


def startovani():
    """Startér protáčí motor, ten chytne, vyletí do otáček a spadne na volnoběh."""
    delka, chytne = 1.70, 0.62
    prubeh = lambda t: np.where(t < chytne, 230, 230 + 1450 * plynule((t - chytne) / 0.22) - 830 * plynule((t - chytne - 0.24) / 0.65))
    t, k, casy, ot = promenne_otacky(delka, prubeh)
    bezi = plynule((casy - chytne + 0.05) / 0.16)
    m = motor(len(t) + SR // 2, casy, VALCE[k % 4] * (0.10 + 0.90 * bezi) * (1 + 0.2 * NAHODA.normal(size=len(k))), ot, 0.12)[:len(t)]
    m *= (0.18 + 0.82 * plynule((t - chytne) / 0.12)) * (1.15 - 0.15 * plynule((t - 1.0) / 0.5))
    zaber = 1 - 0.32 * np.maximum(0, np.sin(2 * np.pi * 7.7 * t)) ** 2                # komprese startér přibrzdí
    faze = 2 * np.pi * np.cumsum(505 * zaber * (0.80 + 0.20 * plynule(t / 0.09))) / SR
    bzucak = sum(a * np.sin(n * faze + n) for n, a in ((1, 1.0), (2, .75), (3, .5), (4, .3), (6, .22), (8, .1)))
    bzucak = (bzucak + pasmo(NAHODA.normal(size=len(t)), 900, 4000) * 1.4) * zaber ** 2 * plynule(t / 0.02) * (1 - plynule((t - chytne - 0.02) / 0.10))
    y = 0.20 * m + 0.045 * bzucak
    y[:int(.012 * SR)] += 0.25 * pasmo(NAHODA.normal(size=int(.012 * SR)), 300, 3000) * np.linspace(1, 0, int(.012 * SR))     # cvaknutí startéru
    return y * (1 - plynule((t - 1.40) / 0.30))          # konec se prolne se smyčkou volnoběhu


def vypnuti():
    t, k, casy, ot = promenne_otacky(0.9, lambda t: 850 * (1 - plynule(t / 0.62)) + 90)
    m = motor(len(t) + SR // 2, casy, VALCE[k % 4] * (1 - 0.75 * plynule(casy / 0.45)), ot, 0.12)[:len(t)]
    return 0.20 * m * plynule(t / 0.04) * (1 - plynule((t - 0.12) / 0.55))


def rana(delka, deje):
    """Krátké zvuky: (začátek, tóny, síla šumu, pásmo šumu, doba šumu)."""
    y = np.zeros(int(delka * SR))
    for zac, tony, sila, (od, do), doba in deje:
        i = int(zac * SR)
        t = np.arange(len(y) - i) / SR
        nabeh = plynule(t / 0.0012)
        y[i:] += nabeh * sum(a * np.exp(-t / d) * np.sin(2 * np.pi * f * t + f) for f, d, a in tony)
        y[i:] += nabeh * sila * pasmo(NAHODA.normal(size=len(t)), od, do) * np.exp(-t / doba)
    return y * (1 - plynule((np.arange(len(y)) / SR - delka + 0.05) / 0.05))


def dvere_otevrit():
    return rana(0.55, [(0.000, [(1650, .006, .10), (2700, .004, .07)], .25, (900, 5000), .004),            # klika
                       (0.075, [(210, .020, .20), (640, .010, .16), (1480, .007, .12)], .45, (500, 4500), .007),      # zámek povolí
                       (0.110, [(95, .045, .16)], .05, (150, 900), .10)])                                   # dveře se odlepí od těsnění


def dvere_zavrit():
    return rana(0.60, [(0.000, [(1900, .005, .10)], .30, (700, 4500), .005),
                       (0.012, [(58, .080, .44), (92, .060, .40), (147, .045, .24), (236, .030, .15), (415, .018, .08)], .66, (90, 1400), .022),
                       (0.034, [(1250, .010, .07), (2350, .006, .05)], .16, (900, 5000), .010)])


def projizdejici():
    """Auto slyšené z ulice: hlavně hukot pneumatik a pod ním tichý motor. Smyčka."""
    y = smycka(1700) / 0.20
    n = len(y)
    t = np.arange(n) / n
    guma = pasmo(NAHODA.normal(size=n), 260, 1500, 1) + 0.35 * pasmo(NAHODA.normal(size=n), 1500, 5200, 1)
    guma *= 1 + 0.10 * np.sin(2 * np.pi * 3 * t) + 0.07 * np.sin(2 * np.pi * 7 * t + 1)
    hluk = pasmo(NAHODA.normal(size=n), 45, 160)
    y = 0.42 * pasmo(y, None, 900) + guma / guma.std() + 0.45 * hluk / hluk.std()
    return y * 0.16 / np.sqrt(np.mean(y ** 2))


def klakson():
    """Dva tóny najednou, jak troubí obyčejné auto, krátké dvojité zatroubení."""
    t = np.arange(int(0.75 * SR)) / SR
    y = sum(a * np.sign(np.sin(2 * np.pi * f * t)) * (0.6 + 0.4 * np.abs(np.sin(2 * np.pi * f * t))) for f, a in ((415, 1.0), (523, 0.9)))
    y = pasmo(y, 380, 3600)
    obalka = plynule(t / 0.012) * (1 - plynule((t - 0.17) / 0.03)) + plynule((t - 0.29) / 0.012) * (1 - plynule((t - 0.66) / 0.06))
    return 0.24 * y / np.sqrt(np.mean(y ** 2)) * obalka


def naraz():
    """Rána plechu do plechu a za ní drobné sklo."""
    return 0.7 * rana(1.1, [(0.000, [(62, .110, .55), (97, .080, .42), (171, .055, .25), (263, .040, .18), (447, .028, .14), (883, .020, .08)], .60, (120, 2600), .045),
                            (0.018, [(1430, .030, .06), (2210, .022, .05), (3320, .016, .03)], .26, (900, 6500), .060),
                            (0.090, [(3900, .050, .02), (5200, .040, .02), (6100, .030, .015)], .07, (3500, 9000), .160)])


# ---------------------------------------------------------------- ukázka jízdy, míchá se stejně jako ve hře

def smichej(smycky, otacky, plyn):
    """Stejný výpočet jako ve hře: dvě sousední smyčky se prolnou a zrychlí nebo zpomalí na správné otáčky."""
    y, od = np.zeros(len(otacky)), np.log(np.array(OTACKY, float))
    kde = np.interp(np.log(np.clip(otacky, 500, None)), od, np.arange(len(od)))
    for i, s in enumerate(smycky):
        poloha = np.cumsum(otacky / OTACKY[i]) % len(s)
        y += np.sqrt(np.clip(1 - np.abs(kde - i), 0, 1)) * np.interp(poloha, np.arange(len(s) + 1), np.r_[s, s[0]])
    return y * np.interp(otacky, (850, 6000), (0.5, 1.0)) * (0.6 + 0.4 * plyn)


def ukazka(zvuky, soubor):
    body = [(0, 850, 0), (1.2, 850, 0), (1.5, 1500, .9), (3.6, 5400, 1), (3.8, 3300, .3), (6.0, 5400, 1), (6.2, 3800, .3), (8.6, 5200, 1),
            (8.8, 5000, 0), (12.2, 1500, 0), (13.4, 850, 0), (14.2, 850, 0)]
    t = np.arange(int(body[-1][0] * SR)) / SR
    ot, plyn = (np.interp(t, [b[0] for b in body], [b[i] for b in body]) for i in (1, 2))
    jizda = smichej([zvuky[f"S_Motor_{o}"] for o in OTACKY], ot, plyn)
    pred = int(2.6 * SR)
    y = np.zeros(pred + len(jizda) + SR)
    for zac, jmeno, sila in ((0.0, "S_DvereOtevrit", 1), (1.0, "S_DvereZavrit", 1), (1.35, "S_Startovani", .55), (pred / SR + t[-1], "S_Vypnuti", .5)):
        i = int(zac * SR)
        y[i:i + len(zvuky[jmeno])] += sila * zvuky[jmeno][:len(y) - i]
    y[pred:pred + len(jizda)] += jizda * plynule(t / 0.4)
    zapis(Path(soubor), y / np.abs(y).max() * 0.9)


def zapis(soubor, y):
    if np.abs(y).max() > 1:
        raise SystemExit(f"{soubor.name} je přebuzený ({np.abs(y).max():.2f}).")
    with wave.open(str(soubor), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((y * 32767).round().astype("<i2").tobytes())


def hlavni():
    CIL.mkdir(parents=True, exist_ok=True)
    zvuky = {f"S_Motor_{o}": smycka(o) for o in OTACKY}
    zvuky.update(S_Startovani=startovani(), S_Vypnuti=vypnuti(), S_DvereOtevrit=dvere_otevrit(), S_DvereZavrit=dvere_zavrit(),
                 S_Projizdejici=projizdejici(), S_Klakson=klakson(), S_Naraz=naraz())
    for jmeno, y in zvuky.items():
        zapis(CIL / f"{jmeno}.wav", y)
        popis = f"{len(y) / SR:.2f} s, špička {np.abs(y).max():.2f}"
        if "Motor" in jmeno:
            o = int(jmeno.split("_")[-1])
            skok, bezne = abs(y[0] - y[-1]), np.percentile(np.abs(np.diff(y)), 99)
            if skok > 1.5 * bezne:
                raise SystemExit(f"{jmeno} na sebe nenavazuje, bylo by slyšet lupnutí.")
            f, s = np.fft.rfftfreq(len(y), 1 / SR), np.abs(np.fft.rfft(y)) ** 2
            zazeh = o / 30
            blizko = np.abs(f / zazeh - np.round(f / zazeh)) < 0.06
            popis += f", zážehy {zazeh:.0f} Hz, {100 * s[blizko & (f > 10)].sum() / s.sum():.0f} % zvuku na jejich násobcích, " \
                     f"těžiště {np.sum(f * s) / s.sum():.0f} Hz, navazuje"
        print(f"{jmeno}: {popis}")
    if "--ukazka" in sys.argv:
        ukazka(zvuky, sys.argv[sys.argv.index("--ukazka") + 1])
    print("HOTOVO", CIL)


if __name__ == "__main__":
    hlavni()
