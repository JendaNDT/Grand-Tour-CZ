"""Nakreslí české dopravní značky do jednoho obrázku a udělá z nich modely na sloupcích.

Náhled všech značek:  python ulice/znacky.py SOUBOR.png
Které značky v mapě stojí, kde a co je na nich napsané, říkají otevřená data Plzně (pipeline/vybaveni.py). Obrázky jsou
kreslené tady, nic se nestahuje. Značka, kterou skript nakreslit neumí, se vynechá: `nakresli` vrátí None.
Rozměry jsou v metrech, x doprava, y dolů od levého horního rohu značky.
"""
import math
import re
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

KOREN = Path(__file__).resolve().parent.parent
VYSTUP = KOREN / "vystup" / "ulice"
HUSTOTA, HUSTOTA_TABULI = 300, 150       # pixelů na metr: běžné značky a velké směrové tabule
VZOREK = 3                               # kreslí se třikrát větší a pak zmenší
OKRAJ = 6                                # pixelů kolem značky, aby se v dálce barvy nemíchaly se sousedem

BILA, CERNA, SEDA = (238, 238, 234), (22, 22, 24), (150, 152, 154)
MODRA, CERVENA, ZLUTA, ZELENA, HNEDA = (0, 78, 152), (190, 18, 32), (247, 198, 0), (0, 108, 62), (108, 62, 34)


# ---------------------------------------------------------------- písmo

@lru_cache(None)
def _pismo(px):
    for soubor, osy in (("bahnschrift.ttf", [700, 85]), ("arialbd.ttf", None), ("DejaVuSans-Bold.ttf", None)):
        for cesta in (Path("C:/Windows/Fonts") / soubor, soubor):
            try:
                f = ImageFont.truetype(str(cesta), px)
            except OSError:
                continue
            if osy:
                try:
                    f.set_variation_by_axes(osy)
                except OSError:
                    pass
            return f
    raise RuntimeError("Nenašel jsem žádné písmo na popisky značek.")


# ---------------------------------------------------------------- obrázkové symboly (v jednotkovém čtverci)

def _sipka(p, a, b, sire, barva, hlava=2.6):
    """Šipka z a do b."""
    a, b = np.array(a, float), np.array(b, float)
    v = (b - a) / np.hypot(*(b - a))
    k = np.array([-v[1], v[0]])
    krk = b - v * sire * hlava * 0.85
    p.mnohouhelnik([a + k * sire / 2, krk + k * sire / 2, krk + k * sire * hlava / 2, b, krk - k * sire * hlava / 2, krk - k * sire / 2, a - k * sire / 2], barva)


def _kolo(p, b, _):
    for x in (.22, .78):
        p.kruznice((x, .66), .18, .055, b)
    for cara in ([(.22, .66), (.42, .36), (.70, .36), (.48, .66), (.22, .66)], [(.40, .27), (.48, .66)], [(.62, .22), (.72, .24), (.78, .66)], [(.32, .27), (.49, .27)]):
        p.cara(cara, .055, b)


def _chodec(p, b, _):
    p.kruh((.56, .10), .085, b)
    p.mnohouhelnik([(.44, .21), (.64, .21), (.66, .52), (.46, .54)], b)
    for cara in ([(.60, .50), (.68, .72), (.76, .95)], [(.51, .50), (.42, .74), (.26, .94)], [(.47, .25), (.30, .42), (.27, .58)], [(.62, .25), (.74, .42), (.88, .47)]):
        p.cara(cara, .095, b)


def _auto(p, b, pod):
    p.mnohouhelnik([(.02, .70), (.03, .52), (.20, .46), (.34, .27), (.68, .27), (.82, .46), (.96, .51), (.98, .70)], b)
    p.mnohouhelnik([(.28, .46), (.37, .33), (.48, .33), (.48, .46)], pod)
    p.mnohouhelnik([(.53, .46), (.53, .33), (.65, .33), (.74, .46)], pod)
    for x in (.24, .77):
        p.kruh((x, .70), .125, pod)
        p.kruh((x, .70), .09, b)


def _nakladni(p, b, pod):
    p.mnohouhelnik([(.02, .20), (.62, .20), (.62, .68), (.02, .68)], b)
    p.mnohouhelnik([(.65, .32), (.83, .32), (.97, .50), (.97, .68), (.65, .68)], b)
    p.mnohouhelnik([(.72, .38), (.81, .38), (.89, .50), (.72, .50)], pod)
    for x in (.17, .34, .80):
        p.kruh((x, .70), .105, pod)
        p.kruh((x, .70), .078, b)


def _bus(p, b, pod):
    p.mnohouhelnik([(.03, .24), (.97, .24), (.97, .72), (.03, .72)], b)
    for i in range(5):
        p.mnohouhelnik([(.08 + i * .175, .30), (.215 + i * .175, .30), (.215 + i * .175, .47), (.08 + i * .175, .47)], pod)
    for x in (.24, .76):
        p.kruh((x, .72), .105, pod)
        p.kruh((x, .72), .078, b)


def _trolejbus(p, b, pod):
    _bus(p, b, pod)
    for x in (.0, .1):
        p.cara([(.52 + x, .25), (.20 + x, .06)], .03, b)


def _tramvaj(p, b, pod):
    p.mnohouhelnik([(.28, .24), (.72, .24), (.76, .80), (.24, .80)], b)
    p.mnohouhelnik([(.33, .32), (.67, .32), (.69, .54), (.31, .54)], pod)
    p.cara([(.50, .24), (.38, .14), (.50, .04)], .035, b)
    p.cara([(.34, .04), (.66, .04)], .035, b)
    p.cara([(.16, .90), (.84, .90)], .05, b)
    for x in (.35, .65):
        p.kruh((x, .67), .04, pod)


def _motorka(p, b, pod):
    for x in (.2, .8):
        p.kruznice((x, .70), .17, .06, b)
    p.mnohouhelnik([(.22, .48), (.52, .42), (.68, .36), (.74, .50), (.58, .68), (.36, .68)], b)
    p.cara([(.62, .22), (.70, .26), (.80, .70)], .055, b)
    p.cara([(.20, .70), (.40, .60)], .06, b)


def _vozik(p, b, _):
    p.kruh((.40, .09), .085, b)
    p.cara([(.41, .22), (.45, .52), (.68, .52), (.78, .82), (.92, .78)], .085, b)
    p.cara([(.43, .34), (.64, .36)], .06, b)
    p.oblouk((.44, .66), .26, 20, 262, .065, b)


def _pivo(p, b, pod):
    p.mnohouhelnik([(.22, .24), (.66, .24), (.66, .92), (.22, .92)], b)
    p.kruznice((.70, .56), .17, .07, b)
    for x, y in ((.28, .20), (.44, .15), (.60, .20)):
        p.kruh((x, y), .11, b)
    for x in (.33, .55):
        p.cara([(x, .40), (x, .80)], .05, pod)


def _rovne(p, b, _):
    _sipka(p, (.5, .95), (.5, .05), .2, b)


def _stani(uhel):
    def f(p, b, _):
        for i in range(3):
            x, k = .2 + .3 * i, math.radians(uhel)
            p.cara([(x - .16 * math.sin(k), .5 + .30 * math.cos(k)), (x + .16 * math.sin(k), .5 - .30 * math.cos(k))], .13, b)
        p.cara([(.0, .92), (1.0, .92)], .05, b)
    return f


def _traktor(p, b, pod):
    p.mnohouhelnik([(.08, .16), (.46, .16), (.50, .44), (.90, .44), (.90, .68), (.08, .68)], b)
    p.mnohouhelnik([(.14, .22), (.40, .22), (.43, .44), (.14, .44)], pod)
    p.cara([(.74, .44), (.74, .24)], .05, b)
    for x, y, r in ((.27, .68, .22), (.80, .76, .13)):
        p.kruh((x, y), r + .03, pod)
        p.kruh((x, y), r, b)
        p.kruh((x, y), r * .4, pod)


def _jelen(p, b, _):
    p.mnohouhelnik([(.10, .52), (.20, .42), (.52, .44), (.66, .30), (.68, .20), (.84, .26), (.90, .32), (.78, .34), (.70, .56), (.56, .64), (.30, .62), (.16, .62)], b)
    for cara in ([(.60, .60), (.76, .66), (.92, .60)], [(.62, .58), (.72, .76), (.86, .78)], [(.18, .58), (.10, .74), (.02, .90)], [(.24, .60), (.22, .76), (.14, .92)]):
        p.cara(cara, .045, b)
    for cara in ([(.70, .22), (.62, .10), (.64, .0)], [(.63, .11), (.54, .08)], [(.72, .22), (.76, .10), (.86, .04)], [(.76, .11), (.74, .02)]):
        p.cara(cara, .03, b)


def _kun(p, b, _):
    p.mnohouhelnik([(.12, .44), (.56, .42), (.70, .24), (.80, .22), (.96, .36), (.92, .44), (.80, .40), (.72, .60), (.56, .66), (.26, .64), (.14, .62)], b)
    for cara in ([(.64, .60), (.72, .76), (.70, .95)], [(.58, .60), (.50, .78), (.56, .95)], [(.20, .58), (.24, .78), (.18, .95)], [(.26, .60), (.34, .78), (.30, .95)], [(.13, .46), (.04, .58), (.05, .74)]):
        p.cara(cara, .06, b)
    p.kruh((.44, .07), .065, b)
    p.cara([(.42, .17), (.40, .42)], .12, b)
    p.cara([(.42, .42), (.52, .60)], .07, b)
    p.cara([(.44, .20), (.64, .32)], .05, b)


def _postel(p, b, _):
    p.cara([(.06, .26), (.06, .80)], .06, b)
    p.cara([(.94, .54), (.94, .80)], .06, b)
    p.obdelnik(.06, .56, .94, .68, b)
    p.kruh((.20, .45), .075, b)
    p.mnohouhelnik([(.31, .40), (.84, .44), (.90, .54), (.31, .54)], b)


def _nemocnice(p, b, pod):
    _postel(p, b, pod)
    _krizek(p, CERVENA, pod, .62, .20, .16)


def _krizek(p, b, _, x=.5, y=.5, r=.36):
    p.obdelnik(x - r, y - r / 3, x + r, y + r / 3, b)
    p.obdelnik(x - r / 3, y - r, x + r / 3, y + r, b)


def _cerpadlo(p, b, pod):
    p.obdelnik(.20, .12, .62, .90, b)
    p.obdelnik(.27, .20, .55, .42, pod)
    p.cara([(.62, .30), (.76, .40), (.76, .74), (.86, .74), (.86, .34), (.74, .22)], .05, b)


def _klic(p, b, pod):
    p.cara([(.30, .74), (.68, .32)], .13, b)
    for (x, y), s in (((.74, .25), (.86, .12)), ((.24, .80), (.13, .92))):
        p.kruh((x, y), .15, b)
        p.cara([(x, y), s], .11, pod)


def _pribor(p, b, _):
    for x in (.22, .30, .38):
        p.cara([(x, .10), (x, .34)], .035, b)
    p.cara([(.22, .34), (.38, .34)], .05, b)
    p.cara([(.30, .34), (.30, .90)], .07, b)
    p.mnohouhelnik([(.64, .08), (.76, .18), (.76, .52), (.64, .52)], b)
    p.cara([(.70, .50), (.70, .90)], .07, b)


def _salek(p, b, _):
    p.mnohouhelnik([(.18, .40), (.68, .40), (.62, .78), (.24, .78)], b)
    p.kruznice((.72, .54), .11, .05, b)
    p.cara([(.12, .88), (.76, .88)], .05, b)
    for x in (.34, .50):
        p.cara([(x, .30), (x + .04, .21), (x, .12)], .035, b)


def _privez(p, b, pod):
    p.mnohouhelnik([(.08, .30), (.16, .24), (.78, .24), (.86, .36), (.86, .68), (.08, .68)], b)
    p.mnohouhelnik([(.18, .34), (.44, .34), (.44, .50), (.18, .50)], pod)
    p.cara([(.84, .66), (.98, .66)], .05, b)
    p.kruh((.44, .70), .13, pod)
    p.kruh((.44, .70), .10, b)


def _stan(p, b, pod):
    p.mnohouhelnik([(.50, .16), (.94, .84), (.06, .84)], b)
    p.mnohouhelnik([(.50, .46), (.66, .84), (.34, .84)], pod)


SYMBOLY = {"TRAKTOR": _traktor, "ZVĚŘ": _jelen, "KŮŇ": _kun, "POSTEL": _postel, "NEMOCNICE": _nemocnice, "KŘÍŽEK": lambda p, b, pod: _krizek(p, CERVENA, pod), "ČERPADLO": _cerpadlo,
           "KLÍČ": _klic, "PŘÍBOR": _pribor, "ŠÁLEK": _salek, "PŘÍVĚS": _privez, "STAN": _stan, "KOLO": _kolo, "CHODEC": _chodec, "OA": _auto, "NA": _nakladni, "BUS": _bus, "TBUS": _trolejbus, "TRAM": _tramvaj, "MOTORKA": _motorka,
           "01": _vozik, "PIVOVAR": _pivo, "ŠIPKA ROVNĚ": _rovne, "KOLMÉ STÁNÍ": _stani(0), "ŠIKMÉ STÁNÍ": _stani(35), "PODÉLNÉ STÁNÍ": _stani(90)}


# ---------------------------------------------------------------- kreslicí plocha

class Platno:
    """`vyrez` posune a zmenší souřadnice, symboly se tak kreslí v jednotkovém čtverci."""

    def __init__(self, sirka, vyska, barva, hustota=HUSTOTA):
        self.sirka, self.vyska, self.hustota = sirka, vyska, hustota
        self.o = Image.new("RGB", (max(round(sirka * hustota), 4) * VZOREK, max(round(vyska * hustota), 4) * VZOREK), barva)
        self.d, self.m, self.x0, self.y0, self.k = ImageDraw.Draw(self.o), hustota * VZOREK, 0.0, 0.0, 1.0

    def __getstate__(self):
        return {k: v for k, v in self.__dict__.items() if k not in ("o", "d")}        # hotová značka je už ve společném obrázku

    def _b(self, bod):
        return ((self.x0 + bod[0] * self.k) * self.m, (self.y0 + bod[1] * self.k) * self.m)

    def mnohouhelnik(self, body, barva):
        self.d.polygon([self._b(b) for b in body], fill=barva)

    def obdelnik(self, x0, y0, x1, y1, barva):
        self.mnohouhelnik([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], barva)

    def kruh(self, stred, r, barva):
        (x, y), r = self._b(stred), r * self.k * self.m
        self.d.ellipse([x - r, y - r, x + r, y + r], fill=barva)

    def kruznice(self, stred, r, tloustka, barva):
        (x, y), r, t = self._b(stred), (r + tloustka / 2) * self.k * self.m, tloustka * self.k * self.m
        self.d.ellipse([x - r, y - r, x + r, y + r], outline=barva, width=max(round(t), 1))

    def oblouk(self, stred, r, od, do, tloustka, barva):
        (x, y), r, t = self._b(stred), (r + tloustka / 2) * self.k * self.m, tloustka * self.k * self.m
        self.d.arc([x - r, y - r, x + r, y + r], od, do, fill=barva, width=max(round(t), 1))

    def cara(self, body, tloustka, barva):
        t = tloustka * self.k * self.m
        b = [self._b(q) for q in body]
        self.d.line(b, fill=barva, width=max(round(t), 1), joint="curve")
        for x, y in b:
            self.d.ellipse([x - t / 2, y - t / 2, x + t / 2, y + t / 2], fill=barva)

    def symbol(self, jmeno, x, y, velikost, barva, pod):
        puvodni = self.x0, self.y0, self.k
        self.x0, self.y0, self.k = x, y, velikost
        SYMBOLY[jmeno](self, barva, pod)
        self.x0, self.y0, self.k = puvodni

    def vloz(self, obr, x, y, vyska):
        """Vloží jinou značku i s jejím tvarem."""
        h = max(round(vyska * self.m), 2)
        w = max(round(h * obr.sirka / obr.vyska), 2)
        maska = Image.new("L", (w, h), 0)
        ImageDraw.Draw(maska).polygon([(a / obr.sirka * w, b / obr.vyska * h) for a, b in obr.obrys()], fill=255)
        self.o.paste(obr.o.resize((w, h), Image.LANCZOS), (round(x * self.m), round(y * self.m)), maska)

    def text(self, x0, y0, x1, y1, text, barva, nejvyssi=0.075, pod=BILA):
        """Vysází text i se symboly ve složených závorkách co největším písmem, které se do obdélníku vejde."""
        # rozsah hodin („17 - 9“) drží pohromadě na jednom řádku
        kusy = [k for k in re.findall(r"\{[^}]*\}|\n|\d[\d.]* - \d[\d.]*,?|[^\s{]+", text) if k not in ("", ",")]
        sire, vyse = (x1 - x0) * self.m, (y1 - y0) * self.m
        px = nejvyssi * self.m
        while px >= 5:
            f = _pismo(max(int(px), 4))
            radek, mezera = px * 1.12, px * 0.27
            delky = [self._sirka_kusu(k, f, px) for k in kusy]
            radky, akt, w = [], [], 0
            for k, d in zip(kusy, delky):
                if k == "\n" or akt and w + mezera + d > sire:
                    radky.append((akt, w))
                    akt, w = [], 0
                if k != "\n":
                    w += d + (mezera if akt else 0)
                    akt.append((k, d))
            radky.append((akt, w))
            if max(delky, default=0) <= sire and radek * len(radky) <= vyse:
                break
            px *= 0.94
        y = y0 * self.m + (vyse - radek * len(radky)) / 2
        for akt, w in radky:
            x = x0 * self.m + (sire - w) / 2
            for k, d in akt:
                if k[0] == "{":
                    self._symbol_v_textu(k, x / self.m, y / self.m, px / self.m, barva, pod)
                else:
                    self.d.text((x, y + radek / 2), k, font=f, fill=barva, anchor="lm")
                x += d + mezera
            y += radek
        return len(radky)

    def _sirka_kusu(self, k, f, px):
        if k == "\n":
            return 0
        if k[0] != "{":
            return f.getlength(k)
        znacka = _znacka_v_textu(k)
        return px * (znacka.sirka / znacka.vyska if znacka else 1.25 * max(k.count(",") + 1, 1))

    def _symbol_v_textu(self, k, x, y, vyska, barva, pod):
        znacka = _znacka_v_textu(k)
        if znacka:
            self.vloz(znacka, x, y + vyska * 0.06, vyska)
            return
        for i, jmeno in enumerate(j.strip().upper() for j in k[1:-1].split(",")):
            if jmeno in SYMBOLY:
                self.symbol(jmeno, x + i * vyska * 1.25, y - vyska * 0.05, vyska * 1.2, barva, pod)


@lru_cache(None)
def _znacka_v_textu(k):
    m = re.fullmatch(r'\{([A-Z]+\d+[a-z]?)(?: "([^"]*)")?\}', k)
    return nakresli(m[1], m[2]) if m else None


# ---------------------------------------------------------------- značky

class Znacka(Platno):
    """Kreslicí plocha s tvarem. Co je mimo tvar, má barvu okraje, aby se v dálce nerozmazal cizí odstín."""

    def __init__(self, tvar, sirka, vyska, barva, hustota=HUSTOTA):
        super().__init__(sirka, vyska, barva, hustota)
        self.tvar = tvar

    def obrys(self):
        """Vrcholy tvaru po směru hodin při pohledu zepředu."""
        w, h = self.sirka, self.vyska
        if self.tvar == "kruh":
            u = np.linspace(0, 2 * np.pi, 24, endpoint=False)
            return [(w / 2 * (1 + math.sin(a)), h / 2 * (1 - math.cos(a))) for a in u]
        if self.tvar == "osmiuhelnik":
            q = (1 - math.tan(math.pi / 8)) / 2
            return [(w * a, h * b) for a, b in ((q, 0), (1 - q, 0), (1, q), (1, 1 - q), (1 - q, 1), (q, 1), (0, 1 - q), (0, q))]
        if self.tvar == "trojuhelnik":
            return [(w / 2 - .02, 0), (w / 2 + .02, 0), (w, h - .03), (w - .02, h), (.02, h), (0, h - .03)]
        if self.tvar == "trojuhelnik_dolu":
            return [(.02, 0), (w - .02, 0), (w, .03), (w / 2 + .02, h), (w / 2 - .02, h), (0, .03)]
        if self.tvar == "kosoctverec":
            return [(w / 2, 0), (w, h / 2), (w / 2, h), (0, h / 2)]
        if self.tvar == "kriz":                                             # dvě zkřížená ramena, každé je samostatný obdélník
            a, b = .11 * w, .19 * h
            return [(a, 0), (w, h - b), (w - a, h), (0, b), (w - a, 0), (w, b), (a, h), (0, h - b)]
        return [(0, 0), (w, 0), (w, h), (0, h)]

    def trojuhelniky(self):
        if self.tvar == "kriz":
            return np.array([(0, 1, 2), (0, 2, 3), (4, 5, 6), (4, 6, 7)])
        n = len(self.obrys())
        return np.column_stack([np.zeros(n - 2, int), np.arange(1, n - 1), np.arange(2, n)])

    def obrazek(self):
        return self.o.resize((self.o.width // VZOREK, self.o.height // VZOREK), Image.LANCZOS)


D = 0.60            # průměr kruhových značek


def _zakaz(symbol=None, text=None, skrtnuto=False):
    z = Znacka("kruh", D, D, CERVENA)
    z.kruh((D / 2, D / 2), D / 2 - .065, BILA)
    if symbol:
        for i, s in enumerate(symbol):
            v = .30 if len(symbol) == 1 else .22
            z.symbol(s, D / 2 - v / 2, D / 2 - v / 2 + (i - (len(symbol) - 1) / 2) * .19, v, CERNA, BILA)
    if text:
        z.text(.11, .20, D - .11, .40, text, CERNA, .17)
    if skrtnuto:
        z.cara([(.13, .13), (D - .13, D - .13)], .05, CERVENA)
    return z


def _zakaz_odboceni(vlevo):
    z = _zakaz()
    s = -1 if vlevo else 1
    x = lambda q: D / 2 + s * q
    z.cara([(x(-.07), .45), (x(-.07), .27), (x(-.02), .22)], .055, CERNA)
    _sipka(z, (x(-.03), .22), (x(.16), .22), .055, CERNA)
    z.cara([(x(-.17), .17), (x(.17), .43)], .045, CERVENA)
    return z


def _stani_zakazano(krizem):
    z = Znacka("kruh", D, D, CERVENA)
    z.kruh((D / 2, D / 2), D / 2 - .06, MODRA)
    q = D / 2 * .72
    z.cara([(D / 2 - q, D / 2 - q), (D / 2 + q, D / 2 + q)], .055, CERVENA)
    if krizem:
        z.cara([(D / 2 + q, D / 2 - q), (D / 2 - q, D / 2 + q)], .055, CERVENA)
    return z


def _prikaz(kresba, konec=False):
    z = Znacka("kruh", D, D, BILA)
    z.kruh((D / 2, D / 2), D / 2 - .012, MODRA)
    kresba(z)
    if konec:
        z.cara([(.09, D - .09), (D - .09, .09)], .05, CERVENA)
    return z


def _smery(*kam):
    def f(z):
        s = D / 2
        if len(kam) > 1:
            z.cara([(s, .50), (s, .32)], .075, BILA)
        for k in kam:
            if k == "rovne":
                _sipka(z, (s, .50), (s, .09), .075, BILA)
            else:
                q = 1 if k == "vpravo" else -1
                if len(kam) == 1:
                    z.cara([(s - q * .10, .48), (s - q * .10, .27)], .075, BILA)
                _sipka(z, (s - q * (.10 if len(kam) == 1 else 0), .27 if len(kam) == 1 else .32), (s + q * .20, .27 if len(kam) == 1 else .32), .075, BILA)
    return f


def _objizdeni(*strany):
    def f(z):
        for q in strany:
            _sipka(z, (D / 2 - q * (.13 if len(strany) == 1 else -.03), .17), (D / 2 + q * (.15 if len(strany) == 1 else .20), .45), .075, BILA)
    return f


def _kruhovy(z):
    for u in (0, 120, 240):
        z.oblouk((D / 2, D / 2), .15, u + 10, u + 92, .055, BILA)
        a = math.radians(u + 92)
        b = np.array([D / 2 + .15 * math.cos(a), D / 2 + .15 * math.sin(a)])
        _sipka(z, b, b + .085 * np.array([-math.sin(a + .3), math.cos(a + .3)]), .05, BILA, 2.8)


def _stezka(*symboly, svisle=False):
    def f(z):
        if len(symboly) == 1:
            z.symbol(symboly[0], .12, .12, .36, BILA, MODRA)
            return
        for i, s in enumerate(symboly):
            x, y = (.075 + .235 * i, .19) if svisle else (.19, .07 + .23 * i)
            z.symbol(s, x, y, .22, BILA, MODRA)
        z.cara([(D / 2, .08), (D / 2, D - .08)] if svisle else [(.08, D / 2), (D - .08, D / 2)], .018, BILA)
    return f


def _vystraha(kresba):
    w, h = .80, .70
    z = Znacka("trojuhelnik", w, h, CERVENA)
    z.mnohouhelnik([(w / 2, .125), (w - .125, h - .07), (.125, h - .07)], BILA)
    kresba(z)
    return z


def _obousmerny(z):
    _sipka(z, (.35, .30), (.35, .58), .05, CERNA)
    _sipka(z, (.45, .58), (.45, .30), .05, CERNA)


def _hlavni(konec=False):
    w = .70
    z = Znacka("kosoctverec", w, w, BILA)
    k = lambda r: [(w / 2, w / 2 - r), (w / 2 + r, w / 2), (w / 2, w / 2 + r), (w / 2 - r, w / 2)]
    z.mnohouhelnik(k(.225), CERNA)
    z.mnohouhelnik(k(.21), ZLUTA)
    if konec:
        for q in (-.05, 0, .05):
            z.cara([(.16 + q, w - .16 + q), (w - .16 + q, .16 + q)], .016, CERNA)
    return z


def _prednost():
    w, h = .80, .70
    z = Znacka("trojuhelnik_dolu", w, h, CERVENA)
    z.mnohouhelnik([(.13, .072), (w - .13, .072), (w / 2, h - .13)], BILA)
    return z


def _stop():
    z = Znacka("osmiuhelnik", .66, .66, BILA)
    q = (1 - math.tan(math.pi / 8)) / 2
    z.mnohouhelnik([(.02 + .62 * a, .02 + .62 * b) for a, b in ((q, 0), (1 - q, 0), (1, q), (1, 1 - q), (1 - q, 1), (q, 1), (0, 1 - q), (0, q))], CERVENA)
    z.text(.05, .18, .61, .48, "STOP", BILA, .26)
    return z


def _deska(w, h, barva=MODRA, lem=BILA, tvar="obdelnik", hustota=HUSTOTA):
    z = Znacka(tvar, w, h, lem, hustota)
    z.obdelnik(.012, .012, w - .012, h - .012, barva)
    return z


def _parkoviste(dole=None, text=None, vyska=.70):
    z = _deska(.50, vyska)
    z.text(.05, .03, .45, .42 if vyska > .6 else .46, "P", BILA, .46)
    if dole:
        dole(z)
    if text:
        z.text(.03, .42, .47, vyska - .03, text, BILA, .095, MODRA)
    return z


def _automat(z):
    z.obdelnik(.17, .44, .33, .66, BILA)
    z.obdelnik(.20, .47, .30, .53, MODRA)
    z.kruh((.25, .59), .028, MODRA)


def _kotouc(z):
    z.obdelnik(.14, .44, .36, .66, BILA)
    z.oblouk((.25, .59), .075, 180, 360, .018, MODRA)
    z.cara([(.25, .59), (.29, .53)], .014, MODRA)


def _strecha_nad_p(z):
    z.mnohouhelnik([(.04, .13), (.25, .03), (.46, .13), (.46, .17), (.25, .07), (.04, .17)], BILA)


def _symbol_dole(jmeno):
    return lambda z: z.symbol(jmeno, .15, .43, .22, BILA, MODRA)


def _prechod():
    z = _deska(.50, .50)
    z.mnohouhelnik([(.25, .05), (.46, .43), (.04, .43)], BILA)
    for i in range(5):
        z.obdelnik(.115 + i * .058, .39, .145 + i * .058, .425, CERNA)
    z.symbol("CHODEC", .155, .155, .21, CERNA, BILA)
    return z


def _retarder():
    z = _deska(.50, .50)
    z.mnohouhelnik([(.25, .05), (.46, .43), (.04, .43)], BILA)
    z.mnohouhelnik([(.12, .40), (.19, .37), (.23, .33), (.27, .33), (.31, .37), (.38, .40)], CERNA)
    return z


def _podchod():
    z = _deska(.50, .50)
    z.cara([(.05, .20), (.16, .20), (.16, .27), (.24, .27), (.24, .34), (.32, .34), (.32, .41), (.45, .41)], .03, BILA)
    z.symbol("CHODEC", .20, .04, .25, BILA, MODRA)
    return z


def _slepa(navest):
    z = _deska(.50, .50)
    if navest:
        z.obdelnik(.14, .08, .20, .45, BILA)
        z.obdelnik(.20, .22, .34, .28, BILA)
        z.obdelnik(.34, .16, .39, .34, CERVENA)
    else:
        z.obdelnik(.215, .15, .285, .45, BILA)
        z.obdelnik(.11, .08, .39, .15, CERVENA)
    return z


def _jednosmerka():
    z = _deska(.50, .50)
    _sipka(z, (.25, .45), (.25, .05), .085, BILA)
    return z


def _radici_pruhy():
    z = _deska(1.0, .90)
    for x in (.5,):
        for i in range(4):
            z.cara([(x, .10 + i * .20), (x, .20 + i * .20)], .015, BILA)
    _sipka(z, (.25, .80), (.25, .14), .07, BILA)
    z.cara([(.70, .80), (.70, .44)], .07, BILA)
    _sipka(z, (.70, .50), (.70, .14), .07, BILA)
    _sipka(z, (.70, .44), (.91, .44), .07, BILA)
    return z


def _zastavka_kruh():
    z = Znacka("kruh", D, D, CERVENA)
    z.kruh((D / 2, D / 2), D / 2 - .055, ZLUTA)
    z.text(.09, .20, D - .09, .32, "ZASTÁVKA", CERVENA, .085)
    z.symbol("BUS", .22, .30, .16, CERVENA, ZLUTA)
    return z


def _zastavka(*symboly):
    z = _deska(.50, .50)
    z.obdelnik(.07, .07, .43, .43, BILA)
    v = .32 if len(symboly) == 1 else .20
    for i, s in enumerate(symboly):
        z.symbol(s, .25 - v / 2, .25 - v / 2 + (i - (len(symboly) - 1) / 2) * .16, v, CERNA, BILA)
    return z


def _obytna(konec):
    z = _deska(.90, .60)
    z.mnohouhelnik([(.56, .12), (.70, .05), (.84, .12), (.84, .34), (.56, .34)], BILA)
    z.obdelnik(.66, .20, .73, .34, MODRA)
    z.symbol("OA", .50, .33, .24, BILA, MODRA)
    z.symbol("CHODEC", .08, .10, .40, BILA, MODRA)
    z.symbol("CHODEC", .32, .30, .20, BILA, MODRA)
    if konec:
        z.cara([(.08, .53), (.82, .07)], .05, CERVENA)
    return z


def _zona(nadpis, obsah, konec):
    znacky = re.findall(r'\{(?:B|IP)\d+[a-z]?(?: "[^"]*")?\}', obsah)
    zbytek = " ".join(re.sub(r'\{(?:B|IP)\d+[a-z]?(?: "[^"]*")?\}', " ", obsah).split())
    zbytek = re.sub(r'\{E\d+[a-z]? "([^"]*)"\}', r"\1", zbytek).strip(" ,")
    rad = math.ceil(len(znacky) / 2)
    w, vyska_textu = .70, (.09 + .05 * min(len(zbytek) // 18, 4)) if zbytek else 0
    h = .20 + rad * .33 + vyska_textu + .03
    z = _deska(w, h, BILA, CERNA)
    z.text(.04, .04, w - .04, .17, nadpis, CERNA, .12)
    for i, k in enumerate(znacky):
        s = _znacka_v_textu(k)
        if s:
            v_rade = 2 if i // 2 < len(znacky) // 2 else 1
            sirka = .30 * s.sirka / s.vyska
            z.vloz(s, w * (.27 + .46 * (i % 2) if v_rade == 2 else .5) - sirka / 2, .19 + (i // 2) * .33, .30)
    if zbytek:
        z.text(.04, h - vyska_textu - .025, w - .04, h - .025, zbytek, CERNA, .07)
    if konec:
        z.o = Image.blend(z.o.convert("L").convert("RGB"), Image.new("RGB", z.o.size, BILA), .25)
        z.d = ImageDraw.Draw(z.o)
        for q in (-.05, 0, .05):
            z.cara([(.05 + q, h - .06), (w - .05 + q, .06)], .014, CERNA)
    return z


def _pesi(text, konec):
    zbytek = re.sub(r"^\s*PĚŠÍ ZÓNA[\s,]*", "", text or "")
    z = _deska(.70, .95 if zbytek else .70)
    z.symbol("CHODEC", .17, .03, .36, BILA, MODRA)
    z.text(.04, .40, .66, .62, "PĚŠÍ ZÓNA", BILA, .10)
    if zbytek:
        z.obdelnik(.03, .64, .67, .92, BILA)
        z.text(.045, .65, .655, .91, zbytek, CERNA, .075)
    if konec:
        z.cara([(.07, z.vyska - .08), (.63, .08)], .05, CERVENA)
    return z


def _tabule(text, pozadi, pismo, smer=None, kolo=False):
    """Směrová tabule. `smer`: rovne, vlevo, vpravo nebo nic."""
    radky = [r.strip() for r in re.split(r"[;,]", text) if r.strip()]
    nejdelsi = max(len(re.sub(r"\{[^}]*\}", "XX", r)) for r in radky)
    navic = (.22 if smer else 0) + (.26 if kolo else 0)
    pis = .10 if kolo else .15
    w, h = min(max(.16 + navic + pis * .56 * nejdelsi, .55), 2.4), .10 + pis * 1.35 * len(radky)
    h = max(h, .28)
    z = _deska(w, h, pozadi, pismo, hustota=HUSTOTA if w < .8 else HUSTOTA_TABULI)
    x0, x1 = .05, w - .05
    if smer:
        x, y, r = (w - .15 if smer == "vpravo" else .15), h / 2, min(h * .34, .13)
        kam = {"rovne": (0, -1), "vlevo": (-1, 0), "vpravo": (1, 0)}[smer]
        _sipka(z, (x - kam[0] * r, y - kam[1] * r), (x + kam[0] * r, y + kam[1] * r), .045, pismo)
        x0, x1 = (x0, x1 - .22) if smer == "vpravo" else (x0 + .22, x1)
    if kolo:
        z.symbol("KOLO", x0, h / 2 - .13, .24, pismo, pozadi)
        x0 += .26
    z.text(x0, .03, x1, h - .03, "\n".join(radky), pismo, pis, pozadi)
    return z


def _dodatkova(text=None, kresba=None, h=None):
    t = text or ""
    delka = len(re.sub(r"\{[^}]*\}", "XXX", t))
    h = h or min(max(.17, .065 * math.ceil(delka / 13) + .06), .55)
    z = _deska(.50, h, BILA, CERNA)
    if kresba:
        kresba(z)
    else:
        z.text(.03, .025, .47, h - .025, t, CERNA, .095)
    return z


def _usek(nahoru, dolu, vodorovne=False):
    def f(z):
        if vodorovne:
            _sipka(z, (.24, .085), (.06, .085), .03, CERNA)
            _sipka(z, (.26, .085), (.44, .085), .03, CERNA)
            z.cara([(.2, .085), (.3, .085)], .03, CERNA)
            return
        if nahoru:
            _sipka(z, (.25, .20), (.25, .04), .035, CERNA)
        if dolu:
            _sipka(z, (.25, .14 if nahoru else .10), (.25, .26), .035, CERNA)
        z.cara([(.25, .10), (.25, .20)], .035, CERNA)
    return f


def _krizovatka(z):
    z.cara([(.25, .45), (.25, .05)], .06, CERNA)
    z.cara([(.06, .25), (.44, .25)], .022, CERNA)


def _kolo_obousmerne(z):
    z.symbol("KOLO", .06, .02, .26, CERNA, BILA)
    _sipka(z, (.37, .25), (.37, .06), .025, CERNA)
    _sipka(z, (.44, .06), (.44, .25), .025, CERNA)


def _smerovaci(doprava):
    w, h = .25, 1.0
    z = Znacka("obdelnik", w, h, BILA)
    for i in range(-3, 9):
        y = i * .22
        z.mnohouhelnik([(0, y + (.25 if doprava else 0)), (w, y + (0 if doprava else .25)), (w, y + .11 + (0 if doprava else .25)), (0, y + .11 + (.25 if doprava else 0))], CERVENA)
    return z


def _vodici():
    z = Znacka("obdelnik", .50, .50, CERVENA)
    for x in (-.02, .15, .32):
        z.mnohouhelnik([(x + .02, .04), (x + .11, .04), (x + .22, .25), (x + .11, .46), (x + .02, .46), (x + .13, .25)], BILA)
    return z


def _cislo_silnice(text, barva):
    z = _deska(.20 + .09 * len(text), .30, barva)
    z.text(.03, .03, z.sirka - .03, .27, text, BILA, .20)
    return z


def _vyska(text):
    z = _zakaz(text=text)
    z.mnohouhelnik([(.25, .10), (.35, .10), (.30, .16)], CERNA)
    z.mnohouhelnik([(.25, .50), (.35, .50), (.30, .44)], CERNA)
    return z


def _delka(text):
    z = _zakaz(text=text)
    z.symbol("NA", .20, .36, .19, CERNA, BILA)
    return z


def _navest(w, h, *kam, barva=MODRA):
    """Návěst před křižovatkou: kudy se jede. Co je na skutečné tabuli napsané, data neříkají, proto je bez názvů."""
    z = _deska(w, h, barva, hustota=HUSTOTA_TABULI)
    x, t = w / 2, .085
    if "rovne" in kam:
        _sipka(z, (x, h - .15), (x, .14), t, BILA)
    else:
        z.cara([(x, h - .18), (x, h * .5)], t, BILA)
    for k in kam:
        if k != "rovne":
            q = 1 if k == "vpravo" else -1
            _sipka(z, (x, h * .5), (x + q * (w / 2 - .14), h * .5), t, BILA)
    return z


def _jen_sipka(barva, pismo, smer, kolo=False):
    """Směrová tabulka, u které data město nebo ulici neříkají."""
    z = _deska(.62, .28, barva, pismo)
    x = .47 if smer != "vlevo" else .15
    kam = {"rovne": (0, -1), "vlevo": (-1, 0), "vpravo": (1, 0)}.get(smer)
    if kam:
        _sipka(z, (x - kam[0] * .09, .14 - kam[1] * .09), (x + kam[0] * .09, .14 + kam[1] * .09), .045, pismo)
    if kolo:
        z.symbol("KOLO", .06 if smer != "vlevo" else .31, .015, .25, pismo, barva)
    return z


def _uzsi(z):
    z.cara([(.33, .55), (.33, .42), (.36, .34), (.36, .27)], .03, CERNA)
    z.cara([(.47, .55), (.47, .42), (.44, .34), (.44, .27)], .03, CERNA)


def _hrby(z):
    z.mnohouhelnik([(.22, .56), (.24, .52), (.30, .47), (.36, .50), (.40, .53), (.44, .50), (.50, .47), (.56, .52), (.58, .56)], CERNA)


def _zatacka(z):
    z.cara([(.37, .56), (.37, .44), (.42, .38)], .05, CERNA)
    _sipka(z, (.41, .39), (.47, .28), .05, CERNA)


def _svetla(z):
    z.obdelnik(.35, .26, .45, .58, CERNA)
    for y, b in ((.31, CERVENA), (.42, ZLUTA), (.53, ZELENA)):
        z.kruh((.40, y), .038, b)


def _deti(z):
    z.symbol("CHODEC", .25, .33, .22, CERNA, BILA)
    z.symbol("CHODEC", .37, .29, .26, CERNA, BILA)


def _pred_prechodem(z):
    z.symbol("CHODEC", .28, .26, .24, CERNA, BILA)
    for i in range(5):
        z.obdelnik(.24 + i * .068, .53, .275 + i * .068, .575, CERNA)


def _protijedouci(muze):
    """P7: přednost mají protijedoucí, P8: přednost před protijedoucími."""
    z = _deska(.50, .50) if muze else _zakaz()
    s = .25 if muze else D / 2
    _sipka(z, (s + .08, s + .16), (s + .08, s - .16), .06, BILA if muze else CERVENA)
    _sipka(z, (s - .08, s - .16), (s - .08, s + .16), .06, CERVENA if muze else CERNA)
    return z


def _predjizdeni():
    z = _zakaz()
    z.symbol("OA", .10, .19, .21, CERVENA, BILA)
    z.symbol("OA", .30, .19, .21, CERNA, BILA)
    return z


def _prejezd_kol():
    z = _deska(.50, .50)
    z.mnohouhelnik([(.25, .05), (.46, .43), (.04, .43)], BILA)
    z.symbol("KOLO", .145, .17, .21, CERNA, BILA)
    return z


def _sluzba(symbol=None, napis=None, text=None):
    """Služby u silnice: bílý čtverec se symbolem, pod ním případně text."""
    z = _deska(.50, .70)
    z.obdelnik(.055, .055, .445, .445, BILA)
    if symbol:
        for i, s in enumerate(symbol):
            v = .32 if len(symbol) == 1 else .19
            z.symbol(s, .25 - v / 2, .25 - v / 2 + (i - (len(symbol) - 1) / 2) * .18, v, CERNA, BILA)
    if napis:
        z.text(.07, .07, .43, .43, napis, CERNA, .30 if len(napis) == 1 else .13)
    if text:
        z.text(.03, .47, .47, .67, text, BILA, .10, MODRA)
    return z


def _skrtni(z, barva=CERVENA):
    """Konec platnosti: šikmý pruh přes celou tabuli."""
    z.cara([(.05, z.vyska - .05), (z.sirka - .05, .05)], .05, barva)
    return z


def _obec(text, konec=False):
    z = _deska(max(1.0, .30 + .13 * len(text)), .50 if len(text) < 12 else .60, BILA, CERNA, hustota=HUSTOTA_TABULI)
    z.text(.07, .06, z.sirka - .07, z.vyska - .06, text, CERNA, .24)
    return _skrtni(z) if konec else z


def _konec(kresba=None):
    """Kulatá značka, která něco ruší: bez červeného kraje, šedá, s černými pruhy."""
    z = Znacka("kruh", D, D, CERNA)
    z.kruh((D / 2, D / 2), D / 2 - .010, BILA)
    if kresba:
        kresba(z)
    for q in (-.05, -.025, 0, .025, .05):
        z.cara([(.13 + q, D - .13 + q), (D - .13 + q, .13 + q)], .010, CERNA)
    return z


def _otaceni():
    z = _zakaz()
    z.cara([(.37, .44), (.37, .25)], .05, CERNA)
    z.oblouk((.30, .25), .07, 180, 360, .05, CERNA)
    _sipka(z, (.23, .24), (.23, .45), .05, CERNA)
    z.cara([(.13, .13), (D - .13, D - .13)], .045, CERVENA)
    return z


def _sirka_vozidla(text):
    z = _zakaz(text=text)
    z.mnohouhelnik([(.08, .25), (.08, .35), (.13, .30)], CERNA)
    z.mnohouhelnik([(D - .08, .25), (D - .08, .35), (D - .13, .30)], CERNA)
    return z


def _voda_a_naklad():
    z = _zakaz(["NA"])
    for y in (.42, .46):
        z.cara([(.17 + .026 * i, y + (.010 if i % 2 else -.010)) for i in range(11)], .020, MODRA)
    return z


def _zastav(text):
    z = _zakaz()
    z.obdelnik(.09, .285, D - .09, .315, CERNA)
    horni, _, dolni = text.partition(" ")
    z.text(.13, .13, D - .13, .28, horni, CERNA, .11)
    z.text(.13, .32, D - .13, .47, dolni, CERNA, .11)
    return z


def _dvojita_zatacka(vpravo):
    q = 1 if vpravo else -1
    return lambda z: (z.cara([(.40, .58), (.40, .50), (.40 + q * .07, .44), (.40 + q * .07, .40), (.40, .34)], .045, CERNA), _sipka(z, (.40 + q * .01, .35), (.40 - q * .02, .22), .045, CERNA))


def _kruhovy_objezd(z):
    for u in (0, 120, 240):
        z.oblouk((.40, .44), .10, u + 10, u + 88, .035, CERNA)
        a = math.radians(u + 88)
        b = np.array([.40 + .10 * math.cos(a), .44 + .10 * math.sin(a)])
        _sipka(z, b, b + .062 * np.array([-math.sin(a + .3), math.cos(a + .3)]), .032, CERNA, 2.8)


def _smyk(z):
    z.symbol("OA", .30, .24, .20, CERNA, BILA)
    for x in (.34, .43):
        z.cara([(x, .42), (x + .035, .46), (x - .02, .51), (x + .02, .57)], .018, CERNA)


def _vitr(z):
    z.cara([(.27, .58), (.27, .28)], .022, CERNA)
    z.mnohouhelnik([(.28, .27), (.54, .33), (.54, .39), (.28, .41)], CERNA)
    for x in (.36, .45):
        z.obdelnik(x, .26, x + .025, .42, BILA)


def _kameni(z):
    z.obdelnik(.20, .555, .60, .575, CERNA)
    for x, y, r in ((.29, .52, .030), (.36, .50, .045), (.45, .52, .032), (.51, .525, .025), (.41, .42, .034), (.33, .43, .022)):
        z.kruh((x, y), r, CERNA)


def _krajnice(z):
    z.symbol("OA", .27, .26, .24, CERNA, BILA)
    z.obdelnik(.20, .535, .42, .575, CERNA)
    for i in range(5):
        z.kruh((.45 + .035 * i, .555 + (.008 if i % 2 else -.006)), .013, CERNA)


def _zavory(z):
    for x in (.27, .35, .43, .51):
        z.obdelnik(x, .36, x + .025, .57, CERNA)
    for y in (.41, .50):
        z.obdelnik(.235, y, .565, y + .022, CERNA)


def _lokomotiva(z):
    z.obdelnik(.25, .40, .47, .50, CERNA)
    z.obdelnik(.44, .32, .55, .50, CERNA)
    z.obdelnik(.47, .35, .52, .41, BILA)
    z.mnohouhelnik([(.28, .31), (.34, .31), (.325, .40), (.295, .40)], CERNA)
    for x, r in ((.29, .030), (.37, .030), (.49, .038)):
        z.kruh((x, .53), r, CERNA)


def _navestni_deska(pruhu):
    z = _deska(.30, 1.0, BILA, CERNA)
    for i in range(pruhu):
        y = .32 + .20 * i
        z.mnohouhelnik([(.012, y + .14), (.288, y), (.288, y + .09), (.012, y + .23)], CERVENA)
    return z


def _ondrejsky_kriz():
    z = Znacka("kriz", 1.10, .60, CERVENA)
    w, h = z.sirka, z.vyska
    for (x0, y0), (x1, y1) in (((.06, .057), (w - .06, h - .057)), ((w - .06, .057), (.06, h - .057))):
        z.cara([(x0 + (x1 - x0) * .14, y0 + (y1 - y0) * .14), (x1 - (x1 - x0) * .14, y1 - (y1 - y0) * .14)], .062, BILA)
    return z


def _vedlejsi_silnice(z):
    _sipka(z, (.40, .59), (.40, .24), .062, CERNA, 2.2)
    z.obdelnik(.27, .435, .53, .465, CERNA)


def _prednost_tramvaji():
    z = _prednost()
    z.symbol("TRAM", .285, .09, .23, CERNA, BILA)
    return z


def _sipky_desky(vlevo):
    z = Znacka("obdelnik", .25, 1.0, CERVENA)
    for i in range(3):
        y, x = .17 + .33 * i, lambda q: .125 + (-q if vlevo else q)                         # noqa: E731
        z.mnohouhelnik([(x(-.085), y - .11), (x(-.02), y - .11), (x(.085), y), (x(-.02), y + .11), (x(-.085), y + .11), (x(.02), y)], BILA)
    return z


def _pruhy(*kam):
    """Uspořádání jízdních pruhů: každý pruh jedna šipka."""
    z = _deska(.16 + .24 * len(kam), .75)
    for i, k in enumerate(kam):
        x = .20 + .24 * i
        _sipka(z, *(((x, .66), (x, .10)) if k else ((x, .10), (x, .66))), .055, BILA)
        if i:
            for y in (.10, .32, .54):
                z.obdelnik(x - .125, y, x - .115, y + .12, BILA)
    return z


def _pocet_pruhu(pribyva):
    z = _deska(.75, .75)
    _sipka(z, (.24, .66), (.24, .10), .06, BILA)
    if pribyva:
        z.cara([(.24, .58), (.24, .50), (.50, .36)], .06, BILA)
        _sipka(z, (.50, .38), (.50, .10), .06, BILA)
    else:
        z.cara([(.52, .66), (.52, .46), (.28, .30)], .06, BILA)
    return z


def _vyhrazeny_pruh():
    z = _deska(.75, .75)
    z.symbol("BUS", .37, .10, .28, BILA, MODRA)
    _sipka(z, (.51, .66), (.51, .40), .05, BILA)
    _sipka(z, (.19, .66), (.19, .10), .06, BILA)
    for y in (.10, .32, .54):
        z.obdelnik(.335, y, .345, y + .12, BILA)
    return z


def _omezeni_v_pruhu():
    z = _pruhy(1, 1)
    z.vloz(_zakaz(), .33, .28, .22)
    return z


def _podel_tramvaje():
    z = _deska(.50, .50)
    z.symbol("TRAM", .20, .07, .28, BILA, MODRA)
    z.cara([(.33, .44), (.14, .44), (.10, .38)], .035, BILA)
    _sipka(z, (.10, .40), (.10, .08), .035, BILA)
    return z


def _z_tramvajoveho_pasu():
    z = _deska(.50, .50)
    z.symbol("BUS", .08, .06, .24, BILA, MODRA)
    z.cara([(.16, .44), (.16, .38), (.30, .30)], .035, BILA)
    _sipka(z, (.29, .305), (.43, .22), .035, BILA)
    return z


def _okruh():
    z = _deska(.50, .50)
    z.kruznice((.25, .25), .15, .04, BILA)
    z.kruh((.25, .25), .05, BILA)
    return z


def _jednosmerny_provoz():
    z = _deska(.75, .30)
    _sipka(z, (.08, .15), (.67, .15), .07, BILA)
    return z


def _mereni_rychlosti(text=None):
    z = _deska(.75, .75)
    z.obdelnik(.21, .10, .47, .27, BILA)
    z.mnohouhelnik([(.48, .16), (.58, .11), (.58, .26), (.48, .21)], BILA)
    z.kruh((.30, .185), .045, MODRA)
    z.cara([(.33, .28), (.26, .38)], .022, BILA)
    z.cara([(.35, .28), (.42, .38)], .022, BILA)
    z.text(.04, .41, .71, .71, text or "MĚŘENÍ RYCHLOSTI", BILA, .11, MODRA)
    return z


def _dalnice():
    z = _deska(.75, .75, ZELENA)
    z.mnohouhelnik([(.31, .15), (.36, .15), (.33, .62), (.17, .62)], BILA)
    z.mnohouhelnik([(.39, .15), (.44, .15), (.58, .62), (.42, .62)], BILA)
    z.obdelnik(.14, .28, .61, .35, BILA)
    return z


def _pro_motorova():
    z = _deska(.75, .75)
    z.mnohouhelnik([(.22, .20), (.53, .20), (.60, .38), (.62, .42), (.62, .58), (.13, .58), (.13, .42), (.15, .38)], BILA)
    z.mnohouhelnik([(.25, .24), (.50, .24), (.55, .37), (.20, .37)], MODRA)
    for x in (.21, .54):
        z.kruh((x, .47), .035, MODRA)
        z.obdelnik(x - .045, .56, x + .045, .65, BILA)
    return z


def _sdilena():
    z = _deska(.75, .75)
    z.symbol("CHODEC", .08, .08, .32, BILA, MODRA)
    z.symbol("KOLO", .38, .10, .30, BILA, MODRA)
    z.symbol("OA", .23, .38, .32, BILA, MODRA)
    return z


def _dve_krizovatky(z):
    z.cara([(.25, .46), (.25, .04)], .055, CERNA)
    z.cara([(.07, .33), (.25, .33)], .022, CERNA)
    z.cara([(.25, .16), (.43, .16)], .022, CERNA)


def _dest(z):
    for x, y, r in ((.18, .11, .05), (.25, .08, .06), (.32, .11, .05)):
        z.kruh((x, y), r, CERNA)
    z.obdelnik(.18, .10, .32, .16, CERNA)
    for x in (.18, .25, .32):
        z.cara([(x, .19), (x - .02, .26)], .014, CERNA)


def _poplatek(mytne, plati):
    def f(z):
        if mytne:
            z.symbol("NA", .06, .02, .24, CERNA, BILA)
        else:
            z.obdelnik(.09, .06, .25, .24, CERNA)
            z.text(.10, .07, .24, .23, "D", BILA, .12, CERNA)
        z.text(.30, .05, .46, .25, "Kč", CERNA, .12)
        if not plati:
            z.cara([(.06, .27), (.44, .03)], .025, CERVENA)
    return f


def _kolo_jednim_smerem(z):
    z.symbol("KOLO", .06, .02, .26, CERNA, BILA)
    _sipka(z, (.40, .26), (.40, .05), .03, CERNA)


SMER = {"a": "rovne", "b": "vlevo", "c": "vpravo"}


@lru_cache(None)
def nakresli(kod, text=None):
    """Značka podle označení z vyhlášky a textu z dat města, nebo None."""
    t = " ".join(text.split()) if text else ""
    pevne = {
        "B1": _zakaz, "B4": lambda: _zakaz(["NA"]), "B8": lambda: _zakaz(["KOLO"]), "B11": lambda: _zakaz(["MOTORKA", "OA"]), "B30": lambda: _zakaz(["CHODEC"]),
        "B24a": lambda: _zakaz_odboceni(False), "B24b": lambda: _zakaz_odboceni(True), "B28": lambda: _stani_zakazano(True), "B29": lambda: _stani_zakazano(False),
        "C1": lambda: _prikaz(_kruhovy), "C2a": lambda: _prikaz(_smery("rovne")), "C2b": lambda: _prikaz(_smery("vpravo")), "C2c": lambda: _prikaz(_smery("vlevo")),
        "C2d": lambda: _prikaz(_smery("rovne", "vpravo")), "C2e": lambda: _prikaz(_smery("rovne", "vlevo")), "C2f": lambda: _prikaz(_smery("vpravo", "vlevo")),
        "C4a": lambda: _prikaz(_objizdeni(1)), "C4b": lambda: _prikaz(_objizdeni(-1)), "C4c": lambda: _prikaz(_objizdeni(1, -1)),
        "C7a": lambda: _prikaz(_stezka("CHODEC")), "C8a": lambda: _prikaz(_stezka("KOLO")), "C8b": lambda: _prikaz(_stezka("KOLO"), True),
        "C9a": lambda: _prikaz(_stezka("CHODEC", "KOLO")), "C9b": lambda: _prikaz(_stezka("CHODEC", "KOLO"), True),
        "C10a": lambda: _prikaz(_stezka("CHODEC", "KOLO", svisle=True)), "C10b": lambda: _prikaz(_stezka("CHODEC", "KOLO", svisle=True), True),
        "P2": _hlavni, "P3": lambda: _hlavni(True), "P4": _prednost, "P6": _stop,
        "A9": lambda: _vystraha(_obousmerny), "A19": lambda: _vystraha(lambda z: z.symbol("KOLO", .27, .30, .26, CERNA, BILA)),
        "IP2": _retarder, "IP3": _podchod, "IP4b": _jednosmerka, "IP6": _prechod, "IP10a": lambda: _slepa(False), "IP10b": lambda: _slepa(True), "IP19": _radici_pruhy,
        "IP11b": lambda: _parkoviste(_symbol_dole("KOLMÉ STÁNÍ")), "IP11c": lambda: _parkoviste(_symbol_dole("PODÉLNÉ STÁNÍ")),
        "IP11d": lambda: _parkoviste(_symbol_dole("KOLMÉ STÁNÍ")), "IP11e": lambda: _parkoviste(_symbol_dole("ŠIKMÉ STÁNÍ")), "IP11g": lambda: _parkoviste(_symbol_dole("PODÉLNÉ STÁNÍ")),
        "IP13a": lambda: _parkoviste(_strecha_nad_p, vyska=.50), "IP13b": lambda: _parkoviste(_kotouc), "IP13c": lambda: _parkoviste(_automat),
        "IP13e": lambda: _parkoviste(text="K+R"),
        "IJ4a": _zastavka_kruh, "IJ4b": lambda: _zastavka("BUS"), "IJ4c": lambda: _zastavka("BUS"), "IJ4d": lambda: _zastavka("TRAM"), "IJ4D": lambda: _zastavka("TRAM"),
        "IJ4e": lambda: _zastavka("TBUS"), "IZ5a": lambda: _obytna(False), "IZ5b": lambda: _obytna(True),
        "E2b": lambda: _dodatkova(kresba=_krizovatka, h=.50), "E2c": lambda: _dodatkova(kresba=_krizovatka, h=.50),
        "E7a": lambda: _dodatkova(kresba=lambda z: _sipka(z, (.25, .26), (.25, .04), .04, CERNA), h=.30),
        "E7b": lambda: _dodatkova(kresba=lambda z: _sipka(z, (.08, .085), (.42, .085), .04, CERNA), h=.17),
        "E8a": lambda: _dodatkova(kresba=_usek(True, False), h=.30), "E8b": lambda: _dodatkova(kresba=_usek(True, True), h=.30),
        "E8c": lambda: _dodatkova(kresba=_usek(False, True), h=.30),
        "E12a": lambda: _dodatkova(kresba=_kolo_obousmerne, h=.30), "E12b": lambda: _dodatkova(kresba=_kolo_obousmerne, h=.30),
        "A1a": lambda: _vystraha(_zatacka), "A6a": lambda: _vystraha(_uzsi), "A6b": lambda: _vystraha(_uzsi), "A7a": lambda: _vystraha(_hrby), "A7b": lambda: _vystraha(_hrby),
        "A10": lambda: _vystraha(_svetla), "A11": lambda: _vystraha(_pred_prechodem), "A12a": lambda: _vystraha(lambda z: z.symbol("CHODEC", .27, .28, .27, CERNA, BILA)),
        "A12b": lambda: _vystraha(_deti), "A22": lambda: _vystraha(lambda z: z.text(.25, .22, .55, .62, "!", CERNA, .36)),
        "A25": lambda: _vystraha(lambda z: z.symbol("TRAM", .27, .28, .27, CERNA, BILA)),
        "B21a": _predjizdeni, "P7": lambda: _protijedouci(False), "P8": lambda: _protijedouci(True), "IP7": _prejezd_kol,
        "IS6b": lambda: _navest(1.5, 1.2, "rovne", "vpravo"), "IS6e": lambda: _navest(1.8, 1.4, "vlevo", "rovne"), "IS6f": lambda: _navest(1.8, 1.4, "rovne", "vpravo"),
        "IS6g": lambda: _navest(1.8, 1.4, "rovne"), "IS7a": lambda: _navest(1.5, 1.2, "vpravo"),
        **{f"IS9{x}": lambda: _navest(1.6, 1.4, "vlevo", "rovne", "vpravo") for x in "abcde"},
        "Z3": _vodici, "Z4e": lambda: _sipky_desky(False), "Z4a": lambda: _smerovaci(False), "Z4b": lambda: _smerovaci(True), "Z4c": lambda: _smerovaci(True),
        "Z4d": lambda: _sipky_desky(True), "Z5a": lambda: _smerovaci(False), "Z5b": lambda: _smerovaci(True),
        "A1b": lambda: _vystraha(lambda z: (z.cara([(.43, .56), (.43, .44), (.38, .38)], .05, CERNA), _sipka(z, (.39, .39), (.33, .28), .05, CERNA))),
        "A2a": lambda: _vystraha(_dvojita_zatacka(True)), "A2b": lambda: _vystraha(_dvojita_zatacka(False)),
        "A3": lambda: _vystraha(lambda z: (z.cara([(.32, .34), (.48, .54)], .05, CERNA), z.cara([(.48, .34), (.32, .54)], .05, CERNA))),
        "A4": lambda: _vystraha(_kruhovy_objezd), "A8": lambda: _vystraha(_smyk), "A14": lambda: _vystraha(lambda z: z.symbol("ZVĚŘ", .25, .27, .30, CERNA, BILA)),
        "A16": lambda: _vystraha(_vitr), "A18": lambda: _vystraha(_kameni), "A28": lambda: _vystraha(_krajnice), "A29": lambda: _vystraha(_zavory), "A30": lambda: _vystraha(_lokomotiva),
        "A31a": lambda: _navestni_deska(3), "A31b": lambda: _navestni_deska(2), "A31c": lambda: _navestni_deska(1), "A32a": _ondrejsky_kriz, "A32b": _ondrejsky_kriz,
        "B5": lambda: _zakaz(["BUS"]), "B6": lambda: _zakaz(["TRAKTOR"]), "B7": lambda: _zakaz(["MOTORKA"]), "B19": _voda_a_naklad, "B25": _otaceni, "B26": _konec,
        "B31": lambda: _zakaz(["KŮŇ"]),
        "C3a": lambda: _prikaz(lambda z: _sipka(z, (.11, D / 2), (D - .11, D / 2), .085, BILA)), "C3b": lambda: _prikaz(lambda z: _sipka(z, (D - .11, D / 2), (.11, D / 2), .085, BILA)),
        "C7b": lambda: _prikaz(_stezka("CHODEC"), True), "P1": lambda: _vystraha(_vedlejsi_silnice), "P5": _prednost_tramvaji,
        "IP1": _okruh, "IP1a": _okruh, "IP4a": _jednosmerny_provoz, "IP11f": lambda: _parkoviste(_symbol_dole("KOLMÉ STÁNÍ")), "IP13d": lambda: _parkoviste(text="P+R"),
        "IP16": lambda: _pruhy(0, 1, 1), "IP17": lambda: _pruhy(0, 1, 1), "IP18a": lambda: _pocet_pruhu(True), "IP18b": lambda: _pocet_pruhu(False),
        "IP20a": _vyhrazeny_pruh, "IP20b": lambda: _skrtni(_vyhrazeny_pruh()), "IP21": _omezeni_v_pruhu, "IP23b": _podel_tramvaje, "IP23c": _z_tramvajoveho_pasu,
        "IP31a": lambda: _mereni_rychlosti(t), "IP31b": lambda: _skrtni(_mereni_rychlosti(t)),
        "IZ1a": _dalnice, "IZ1b": lambda: _skrtni(_dalnice()), "IZ2a": _pro_motorova, "IZ2b": lambda: _skrtni(_pro_motorova()), "IZ10a": _sdilena, "IZ10b": lambda: _skrtni(_sdilena()),
        "IJ1": lambda: _sluzba(napis="POLICIE", text=t), "IJ2": lambda: _sluzba(["NEMOCNICE"], text=t), "IJ3": lambda: _sluzba(["KŘÍŽEK"], text=t), "IJ5": lambda: _sluzba(napis="i", text=t),
        "IJ7": lambda: _sluzba(["ČERPADLO"], text="" if "{" in t else t), "IJ8": lambda: _sluzba(["KLÍČ"], text=t), "IJ9": lambda: _sluzba(napis="STK", text=t),
        "IJ10": lambda: _sluzba(["POSTEL"], text=t), "IJ11a": lambda: _sluzba(["PŘÍBOR"], text=t), "IJ11b": lambda: _sluzba(["ŠÁLEK"], text=t), "IJ12": lambda: _sluzba(napis="WC", text=t),
        "IJ14b": lambda: _sluzba(["PŘÍVĚS"], text=t), "IJ14c": lambda: _sluzba(["STAN", "PŘÍVĚS"], text=t),
        "E2d": lambda: _dodatkova(kresba=_dve_krizovatky, h=.50), "E6": lambda: _dodatkova(kresba=_dest, h=.30),
        "E11a": lambda: _dodatkova(kresba=_poplatek(False, False), h=.30), "E11b": lambda: _dodatkova(kresba=_poplatek(False, True), h=.30),
        "E11c": lambda: _dodatkova(kresba=_poplatek(True, False), h=.30), "E11d": lambda: _dodatkova(kresba=_poplatek(True, True), h=.30),
        "E12c": lambda: _dodatkova(kresba=_kolo_jednim_smerem, h=.30),
    }
    if kod in pevne:
        return pevne[kod]()
    if kod == "B2":
        z = Znacka("kruh", D, D, BILA)
        z.kruh((D / 2, D / 2), D / 2 - .012, CERVENA)
        z.obdelnik(.10, .245, D - .10, .355, BILA)
        return z
    if kod in ("B20a", "B13", "B32") and t:
        return _zakaz(text=t)
    if kod == "B16" and t:
        return _vyska(t)
    if kod == "B17" and t:
        return _delka(t)
    if kod == "IP11a":
        return _parkoviste(text=t or None, vyska=.70 if t else .50)
    if kod == "IP12":
        return _parkoviste(text=t or "RÉSERVÉ")
    if kod in ("IZ4a", "IZ4b") and t:
        return _obec(t, kod == "IZ4b")
    if kod == "B12" and (vozidla := [s for s in (k.strip().upper() for k in re.findall(r"\{([^}]*)\}", t)) if s in SYMBOLY]):
        return _zakaz(vozidla[:2])
    if kod == "B15" and t:
        return _sirka_vozidla(t)
    if kod == "B20b" and t:
        return _konec(lambda z: z.text(.11, .18, D - .11, .42, t, SEDA, .24))
    if kod == "B27" and t:
        return _zastav(t)
    if kod == "C14a" and t:
        return _prikaz(lambda z: z.text(.09, .15, D - .09, D - .15, t.upper(), BILA, .09, MODRA))
    if kod in ("IZ8a", "IZ8b") and t:
        return _zona("ZÓNA", re.sub(r"^ZÓNA\s*", "", t), kod == "IZ8b")
    if kod in ("IZ6a", "IZ6b"):
        return _pesi(t, kod == "IZ6b")
    if kod in ("IS16b", "IS17") and t:
        return _cislo_silnice(t, MODRA if kod == "IS16b" else ZELENA)
    if kod == "A5a" and t:
        return _vystraha(lambda z: (z.mnohouhelnik([(.25, .58), (.55, .58), (.55, .47)], CERNA), z.text(.27, .30, .53, .46, t, CERNA, .12)))
    if kod in ("IP5", "IP22", "E3b") and t:
        return {"IP5": lambda: _tabule(t, MODRA, BILA), "IP22": lambda: _tabule(t, BILA, CERNA), "E3b": lambda: _dodatkova(t)}[kod]()
    if kod == "ZPI2" and t:
        return _tabule(t, MODRA, BILA)
    if not t and re.fullmatch(r"IS(1|3|4)[abc]", kod):
        return _jen_sipka(*{"1": (ZELENA, BILA), "3": (MODRA, BILA), "4": (BILA, CERNA)}[kod[2]], SMER[kod[-1]])
    if not t and re.fullmatch(r"IS(19|21)[abcd]|IS20", kod):
        return _jen_sipka(ZLUTA, CERNA, SMER.get(kod[-1]), kolo=True)
    if t and re.fullmatch(r"IS(1|3|4)[abc]", kod):
        return _tabule(t, *{"1": (ZELENA, BILA), "3": (MODRA, BILA), "4": (BILA, CERNA)}[kod[2]], SMER[kod[-1]])
    if t and kod == "IS5":
        return _tabule(t, BILA, CERNA)
    if t and re.fullmatch(r"IS(19|21)[abcd]|IS20", kod):
        return _tabule(t, ZLUTA, CERNA, SMER.get(kod[-1]), kolo=True)
    if t and kod == "IS15a":
        return _tabule(t.upper(), MODRA, BILA)
    if t and kod in ("IS23", "IS24b", "IS24c"):
        return _tabule(t, HNEDA, BILA)
    if re.fullmatch(r"IS2[a-f]", kod):
        smer = SMER[chr((ord(kod[-1]) - ord("a")) % 3 + ord("a"))]
        return _tabule(t, MODRA, BILA, smer) if t else _jen_sipka(MODRA, BILA, smer)
    if t and kod == "IS8b":
        return _tabule(t, MODRA, BILA)
    if t and kod in ("IS14", "IS22d"):
        return _tabule(t, BILA, CERNA)
    if kod in ("E8d", "E8e"):
        return _dodatkova(t) if t else _dodatkova(kresba=_usek(False, False, True), h=.17)
    if t and kod in ("E1", "E3a", "E4", "E5", "E9", "E13", "E14"):
        return _dodatkova(t)
    return None


# ---------------------------------------------------------------- jeden obrázek se všemi značkami

SEDY_CTVEREC = 16           # pixelů v levém horním rohu: barva sloupků a rubu značek
SIRKA_OBRAZKU = 4096


def poskladej(klice):
    """Nakreslí zadané dvojice (označení, text) a složí je do jednoho obrázku. Vrátí (obrázek, {dvojice: (značka, výřez v pixelech)})."""
    hotove = {k: z for k in sorted(klice, key=lambda k: (k[0], k[1] or "")) if (z := nakresli(*k))}
    obr = {k: np.asarray(z.obrazek()) for k, z in hotove.items()}
    poradi = sorted(obr, key=lambda k: (-obr[k].shape[0], -obr[k].shape[1], k[0], k[1] or ""))
    for sirka in (SIRKA_OBRAZKU, 2 * SIRKA_OBRAZKU):                 # vyšší než 2 × 4096 už být nemá, Unreal takový obrázek neumí načítat po částech
        x, y, radek, mista = SEDY_CTVEREC + 2 * OKRAJ, 0, SEDY_CTVEREC, {}
        for k in poradi:
            h, w = (v + 2 * OKRAJ for v in obr[k].shape[:2])
            if x + w > sirka:
                x, y, radek = 0, y + radek, 0
            mista[k] = (x + OKRAJ, y + OKRAJ)
            x, radek = x + w, max(radek, h)
        vyska = 2 ** math.ceil(math.log2(max(y + radek, 256)))
        if vyska <= 2 * SIRKA_OBRAZKU:
            break
    platno = np.full((vyska, sirka, 3), SEDA, "uint8")
    for k, (x, y) in mista.items():
        h, w = obr[k].shape[:2]
        platno[y - OKRAJ:y + h + OKRAJ, x - OKRAJ:x + w + OKRAJ] = np.pad(obr[k], ((OKRAJ, OKRAJ), (OKRAJ, OKRAJ), (0, 0)), "edge")
    return Image.fromarray(platno), {k: (hotove[k], (*mista[k], obr[k].shape[1], obr[k].shape[0])) for k in hotove}


# ---------------------------------------------------------------- modely

SLOUPEK, MEZERA = 0.030, 0.02            # poloměr sloupku a mezera mezi značkami nad sebou
SPODEK = 2.2                             # nejnižší hrana značky nad chodníkem
NIZKE = ("Z3", "Z4a", "Z4b", "Z4c", "Z4d", "Z4e", "Z5a", "Z5b")      # stojí u země


def _valec(x, y, z0, z1, r, stran, uv):
    u = np.arange(stran) * 2 * np.pi / stran
    c = np.column_stack([np.cos(u), np.sin(u)])
    body = np.concatenate([np.column_stack([x + c[:, 0] * r, y + c[:, 1] * r, np.full(stran, z)]) for z in (z0, z1)] + [[[x, y, z1 + r * .5]]])
    n = np.concatenate([np.column_stack([c, np.zeros(stran)])] * 2 + [[[0, 0, 1.0]]])
    a = np.arange(stran)
    b = (a + 1) % stran
    troj = np.concatenate([np.column_stack([a, b, b + stran]), np.column_stack([a, b + stran, a + stran]), np.column_stack([a + stran, b + stran, np.full(stran, 2 * stran)])])
    return body, n, np.tile(uv, (len(body), 1)), troj


def nohy(celem, znacky, umisteni):
    """Kde pod tabulí stojí sloupky, od jejího středu. Široká tabule stojí na dvou."""
    sirka = max(umisteni[k][0].sirka for k in znacky)
    q = np.array([celem[1], -celem[0]]) * sirka * 0.36
    return [q, -q] if sirka > 1.3 else [q * 0]


def sloupek(x, y, z, celem, predni, zadni, umisteni, rozmer, stoji=None):
    """Sloupek se značkami. `celem` = jednotkový směr, kam se dívají přední značky; `predni` a `zadni` jsou shora dolů.

    Vrátí části modelu (body, normály, uv, trojúhelníky).
    """
    W, H = rozmer
    seda = (SEDY_CTVEREC / 2 / W, SEDY_CTVEREC / 2 / H)
    casti, vrch = [], 0.0
    vpravo = lambda c: np.array([c[1], -c[0]])               # z pohledu toho, kdo se na značku dívá
    for znacky, c in ((predni, np.array(celem, float)), (zadni, -np.array(celem, float))):
        if not znacky:
            continue
        znacky = sorted(znacky, key=lambda k: k[0] in NIZKE)
        dole = 0.15 if znacky[-1][0] in NIZKE else SPODEK
        h = dole + sum(umisteni[k][0].vyska for k in znacky) + MEZERA * (len(znacky) - 1)
        vrch = max(vrch, h)
        for k in znacky:
            znacka, (px, py, w, v) = umisteni[k]
            o = np.array(znacka.obrys())
            n = len(o)
            for strana, dal in ((1, SLOUPEK + 0.012), (-1, SLOUPEK + 0.008)):
                misto = np.array([x, y]) + c * dal + np.outer(o[:, 0] - znacka.sirka / 2, vpravo(c))
                body = np.column_stack([misto, z + h - o[:, 1]])
                uv = np.column_stack([(px + o[:, 0] / znacka.sirka * w) / W, (py + o[:, 1] / znacka.vyska * v) / H]) if strana == 1 else np.tile(seda, (n, 1))
                troj = znacka.trojuhelniky()
                casti.append((body, np.tile([*(c * strana), 0], (n, 1)), uv, troj))
            h -= znacka.vyska + MEZERA
    return casti + [_valec(x + n[0], y + n[1], z - 0.10, z + vrch - 0.03, SLOUPEK, 8, seda) for n in (nohy(celem, predni + zadni, umisteni) if stoji is None else stoji)]

if __name__ == "__main__":
    ukazka = [("B1", None), ("B2", None), ("B4", None), ("B11", None), ("B13", "34 t"), ("B16", "4,2 m"), ("B17", "12 m"), ("B20a", "30"), ("B24a", None), ("B24b", None), ("B28", None),
              ("B29", None), ("B30", None), ("C1", None), ("C2a", None), ("C2b", None), ("C2c", None), ("C2d", None), ("C2f", None), ("C4a", None), ("C4c", None), ("C7a", None), ("C8a", None),
              ("C9a", None), ("C9b", None), ("C10a", None), ("P2", None), ("P3", None), ("P4", None), ("P6", None), ("A9", None), ("A19", None), ("IP2", None), ("IP3", None), ("IP4b", None),
              ("IP6", None), ("IP10a", None), ("IP10b", None), ("IP11a", None), ("IP11a", "CENTRUM"), ("IP11e", None), ("IP12", "RÉSERVÉ"), ("IP12", "RÉSERVÉ {01}"), ("IP13a", None),
              ("IP13b", None), ("IP13c", None), ("IP19", None), ("IJ4a", None), ("IJ4c", None), ("IJ4d", None), ("IJ4e", None), ("IZ5a", None), ("IZ6a", "PĚŠÍ ZÓNA {kolo}, ZÁSOBOVÁNÍ 17 - 9 h"),
              ("IZ8a", 'ZÓNA {B20a "30"} {B4} {E5 "3,5t"} {E13 "9.00 - 17.00"}'), ("IZ8b", 'ZÓNA {B20a "30"} {B4} {E5 "3,5t"} {E13 "9.00 - 17.00"}'), ("IS1b", "PRAHA"), ("IS3b", "PÍSEK 87, KLATOVY 44"),
              ("IS4c", "CENTRUM"), ("IS5", "STADION"), ("IS15a", "RADBUZA"), ("IS16b", "26"), ("IS17", "E 49"), ("IS19c", "35; MANĚTÍN 38, LEDCE 12"), ("IS21a", "(35) (37)"), ("IS24b", "Pivovar"),
              ("E1", "7x"), ("E2b", None), ("E7b", None), ("E8a", None), ("E8b", None), ("E8c", None), ("E8d", None), ("E9", "{NA} 12 m"), ("E12a", None),
              ("E13", "Po - So 07 - 20 hod. S PLATNÝM PARKOVACÍM OPRÁVNĚNÍM ZÓNA A"), ("E13", "MIMO MHD, ZÁKLADNÍ SLOŽKY IZS A {KOLO}"), ("E13", "{kolmé stání}"), ("Z3", None), ("Z4b", None)] + [(k, None) for k in """A1b A2a A2b A3 A4 A8 A14 A16 A18 A28 A29 A30 A31a A31b A31c A32a B5 B6 B7 B19 B25 B26 B31 C3a C3b C7b P1 P5
              IP1 IP4a IP11f IP13d IP16 IP18a IP18b IP20a IP20b IP21 IP23b IP23c IP31a IP31b IZ1a IZ1b IZ2a IZ2b IZ10a IZ10b IJ1 IJ2 IJ3 IJ5 IJ7 IJ8 IJ9 IJ10 IJ11a IJ11b IJ12 IJ14b IJ14c
              E2d E6 E11a E11b E11c E11d E12c Z4d Z4e Z5a""".split()] + [("IZ4a", "PLZEŇ"), ("IZ4b", "PLZEŇ KŘIMICE"), ("B12", "{NA} {BUS}"), ("B15", "2,2 m"), ("B20b", "70"), ("B27", "STOP KONTROLA"),
              ("C14a", "Cyklisto brzdi, stopka"), ("IS2e", "27; KLATOVY, PŘEŠTICE, {E11d}"), ("IS14", "Okres Plzeň - město"), ("IS24c", "ÚŘAD PRÁCE"), ("E14", "TRANZIT"), ("IJ5", "200 m")]
    obrazky = [nakresli(*k).obrazek() for k in ukazka]
    cil, x, y, radek = Image.new("RGB", (2400, 3400), (112, 118, 122)), 12, 12, 0
    for znacka, o in zip((nakresli(*k) for k in ukazka), obrazky):
        if x + o.width > 2390:
            x, y, radek = 12, y + radek + 12, 0
        maska = Image.new("L", o.size, 0)
        ImageDraw.Draw(maska).polygon([(a / znacka.sirka * o.width, b / znacka.vyska * o.height) for a, b in znacka.obrys()], fill=255)
        cil.paste(o, (x, y), maska)
        x, radek = x + o.width + 12, max(radek, o.height)
    cil.crop((0, 0, 2400, y + radek + 12)).save(sys.argv[1])
