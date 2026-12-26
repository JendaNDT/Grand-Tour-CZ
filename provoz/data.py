"""Data provozu na disku: provoz.json s krátkými seznamy a provoz.bin s dlouhými (body pruhů a tras chodců).

Celé město má milióny bodů. Jako text by měly stovky MB a dlouho by se četly, takhle zaberou zlomek. Čte se to stejně v pipeline,
ve zkoušce provozu i v Pythonu uvnitř Unrealu, proto tu nesmí být nic, co není v Pythonu samo od sebe.
"""
import itertools
import json
import os
import zlib
from array import array

DLOUHY = 20000               # od téhle délky patří seznam do provoz.bin
DESETIN = 10                 # souřadnice jsou v centimetrech na jedno desetinné místo


def _zabal(cisla, druh):
    """Celá čísla se ukládají jako rozdíly od předchozího, protože sousední body jsou blízko sebe. Desetinná tak, jak jsou."""
    if druh == "i":
        cisla = array("i", [cisla[0]] + [b - a for a, b in zip(cisla, itertools.islice(cisla, 1, None))])
    return zlib.compress(array(druh, cisla).tobytes(), 6)


def _rozbal(data, druh):
    a = array(druh)
    a.frombytes(zlib.decompress(data))
    return array("i", itertools.accumulate(a)) if druh == "i" else a


class Body:
    """Dlouhý seznam bodů. Chová se jako seznam trojic, ale v paměti zabere jen tři řady celých čísel."""

    def __init__(self, osy, jako=None):
        self.osy, self.jako = osy, jako or (lambda x, y, z: (x, y, z))

    def __len__(self):
        return len(self.osy[0])

    def __getitem__(self, i):
        if isinstance(i, slice):
            return [self.jako(x / DESETIN, y / DESETIN, z / DESETIN) for x, y, z in zip(*(o[i] for o in self.osy))]
        return self.jako(self.osy[0][i] / DESETIN, self.osy[1][i] / DESETIN, self.osy[2][i] / DESETIN)

    def __iter__(self):
        return (self.jako(x / DESETIN, y / DESETIN, z / DESETIN) for x, y, z in zip(*self.osy))


def uloz(slozka, d):
    """Zapíše slovník seznamů. Hned ho přečte zpátky a porovná, ať se při balení nic neztratí."""
    kratke, obsah, kde = {}, {}, 0
    with open(os.path.join(slozka, "provoz.bin"), "wb") as f:
        for jmeno, h in d.items():
            if not isinstance(h, (list, Body)) or len(h) <= DLOUHY or isinstance(h[0], dict):
                kratke[jmeno] = h
                continue
            if isinstance(h, Body) or isinstance(h[0], (list, tuple)):
                druh, rady = "body", h.osy if isinstance(h, Body) else [[round(b[i] * DESETIN) for b in h] for i in range(3)]
            elif isinstance(h[0], bool):
                druh, rady = "ano", [[int(x) for x in h]]
            else:
                druh, rady = ("cela" if all(isinstance(x, int) for x in h) else "desetinna"), [h]
            casti = [_zabal(r, "d" if druh == "desetinna" else "i") for r in rady]
            for c in casti:
                f.write(c)
            obsah[jmeno] = dict(druh=druh, delek=[len(c) for c in casti], kde=kde, pocet=len(h))
            kde += sum(map(len, casti))
    with open(os.path.join(slozka, "provoz.json"), "w", encoding="utf-8") as f:
        json.dump(dict(kratke, _dlouhe=obsah), f, separators=(",", ":"))
    zpatky = nacti(slozka)
    for jmeno in obsah:
        if any(tuple(a) != tuple(b) if obsah[jmeno]["druh"] == "body" else a != b for a, b in zip(zpatky[jmeno], d[jmeno])) or len(zpatky[jmeno]) != len(d[jmeno]):
            raise RuntimeError("Seznam {} se při ukládání změnil.".format(jmeno))


def nacti(slozka, jako=None):
    """Všechny seznamy. Dlouhé body se skládají až při čtení, `jako` je funkce, která z x, y, z udělá bod."""
    with open(os.path.join(slozka, "provoz.json"), encoding="utf-8") as f:
        d = json.load(f)
    obsah = d.pop("_dlouhe", {})
    if not obsah:
        return d
    with open(os.path.join(slozka, "provoz.bin"), "rb") as f:
        data = f.read()
    for jmeno, o in obsah.items():
        kde, rady = o["kde"], []
        for n in o["delek"]:
            rady.append(_rozbal(data[kde:kde + n], "d" if o["druh"] == "desetinna" else "i"))
            kde += n
        if any(len(r) != o["pocet"] for r in rady):
            raise RuntimeError("Soubor provoz.bin nepatří k provoz.json, chybí v něm část seznamu {}.".format(jmeno))
        d[jmeno] = Body(rady, jako) if o["druh"] == "body" else [bool(x) for x in rady[0]] if o["druh"] == "ano" else rady[0].tolist()
    return d
