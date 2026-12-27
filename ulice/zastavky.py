"""Tabulky se jménem zastávky a čísly linek. Náhled všech:  python ulice/zastavky.py SOUBOR.png

Jména a linky jsou z jízdního řádu PMDP (pipeline/jizdni_rad.py), podoba tabulky je vlastní. Kreslí se stejnými nástroji jako dopravní značky.
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ulice.znacky import BILA, CERNA, MODRA, SEDA, Znacka, _tramvaj  # noqa: E402
from PIL import Image  # noqa: E402

SIRKA, VYSKA, SPODEK = .56, .64, 1.48          # metry; spodek nad chodníkem
SLOUPCU, HUSTOTA, OKRAJ = 12, 300, 4


def nakresli(jmeno, linky):
    z = Znacka("obdelnik", SIRKA, VYSKA, MODRA, HUSTOTA)
    z.obdelnik(.012, .16, SIRKA - .012, VYSKA - .012, BILA)
    x, y, k = z.x0, z.y0, z.k
    z.x0, z.y0, z.k = .02, .012, .135
    _tramvaj(z, BILA, MODRA)
    z.x0, z.y0, z.k = x, y, k
    z.text(.17, .02, SIRKA - .02, .14, "TRAMVAJ", BILA, .07, MODRA)
    z.text(.025, .175, SIRKA - .025, .42, jmeno, CERNA, .092)
    w = .13
    for i, l in enumerate(linky):
        a = SIRKA / 2 + (i - (len(linky) - 1) / 2) * (w + .025) - w / 2
        z.obdelnik(a, .46, a + w, .46 + w, MODRA)
        z.text(a, .46, a + w, .46 + w, l, BILA, .11, MODRA)
    return z


def poskladej(klice):
    """`klice`: dvojice (jméno, (linky…)). Vrátí (obrázek, {dvojice: výřez v podílech obrázku})."""
    klice = sorted(klice)
    w, h = round(SIRKA * HUSTOTA) + 2 * OKRAJ, round(VYSKA * HUSTOTA) + 2 * OKRAJ
    rad = -(-(len(klice) + 1) // SLOUPCU)
    W, H = (int(2 ** np.ceil(np.log2(v))) for v in (w * SLOUPCU, h * rad))
    platno, mista = np.full((H, W, 3), SEDA, "uint8"), {}
    for i, k in enumerate(klice, 1):                                     # nultá buňka zůstane šedá: rub tabulky
        x, y = i % SLOUPCU * w, i // SLOUPCU * h
        platno[y:y + h, x:x + w] = np.pad(np.asarray(nakresli(*k).obrazek()), ((OKRAJ, OKRAJ), (OKRAJ, OKRAJ), (0, 0)), "edge")
        mista[k] = ((x + OKRAJ) / W, (y + OKRAJ) / H, (w - 2 * OKRAJ) / W, (h - 2 * OKRAJ) / H)
    return Image.fromarray(platno), mista


def tabulka(x, y, z, celem, vyrez):
    """Oboustranná tabulka na sloupku. Vrátí části (body, normály, uv, trojúhelníky) jako znacky.sloupek."""
    casti, c = [], np.asarray(celem, float)
    for c in (c, -c):
        vpravo, stred = np.array([c[1], -c[0]]), np.array([x, y]) + c * .043
        rohy = [(-SIRKA / 2, VYSKA), (SIRKA / 2, VYSKA), (SIRKA / 2, 0), (-SIRKA / 2, 0)]
        body = np.array([[*(stred + vpravo * a), z + SPODEK + b] for a, b in rohy])
        u, v, du, dv = vyrez
        casti.append((body, np.tile([*c, 0], (4, 1)), np.array([(u, v), (u + du, v), (u + du, v + dv), (u, v + dv)]), np.array([(0, 1, 2), (0, 2, 3)])))
    return casti


if __name__ == "__main__":
    from pipeline import troleje
    poskladej({(z["jmeno"], tuple(z["linky"])) for z in troleje.nacti()["zastavky"]})[0].save(sys.argv[1])
