"""Obrázky českých fasád vyrobené v Blenderu (vyzkoušeno na 5.3).

    blender --background --factory-startup --python fasady/atlas.py

Vymodeluje 64 polí fasády (okna se šambránou, výklady, vrata, kostelní okna…) podle fasady/atlas.json, vyfotí je zepředu
a uloží do vystup/fasady: barvu, normálovou mapu a vlastnosti (červená = zastínění, zelená = drsnost, modrá = kolik barvy
omítky se má na dané místo použít) a svit (jak okna a výklady vypadají v noci, když se za nimi svítí). Vedle toho vyrobí i opakovatelnou cihlovou zeď. Vše je vymyšlené, žádný skutečný dům.
"""
import json
import math
import random
from pathlib import Path

import bpy

KOREN = Path(__file__).resolve().parent.parent
VYSTUP = KOREN / "vystup" / "fasady"
ATLAS = json.loads((KOREN / "fasady" / "atlas.json").read_text(encoding="utf-8"))
P = 3.0                      # strana jednoho pole ve scéně
N = ATLAS["poli"]
ROZLISENI = 4096
OKRAJ = ATLAS["okraj"]

# barva (sRGB), podíl barvy omítky, drsnost
LATKY = {
    "omitka": ((188, 188, 188), 1.0, .88), "omitka_tmava": ((150, 150, 150), 1.0, .9), "sambrana": ((222, 220, 214), .35, .8),
    "kamen": ((158, 150, 138), 0, .85), "kamen_tmavy": ((112, 107, 100), 0, .88),
    "ram_bily": ((232, 232, 226), 0, .45), "ram_hnedy": ((92, 58, 36), 0, .5), "ram_sedy": ((84, 88, 92), 0, .4),
    "sklo": ((26, 33, 38), 0, .06), "sklo_svetle": ((58, 72, 80), 0, .06), "sklo_tmave": ((14, 17, 20), 0, .06),
    "zaclona": ((168, 170, 166), 0, .12), "zaclona_stin": ((132, 136, 134), 0, .12), "zaves": ((128, 92, 70), 0, .12), "zaves_stin": ((98, 68, 50), 0, .12),
    "roleta": ((196, 190, 176), 0, .15), "parapet": ((120, 124, 124), 0, .45),
    "drevo": ((98, 60, 34), 0, .5), "drevo_tmave": ((70, 41, 24), 0, .52), "drevo_zelene": ((44, 72, 54), 0, .5), "drevo_sede": ((120, 112, 100), 0, .7),
    "kov": ((92, 94, 96), 0, .4), "mosaz": ((176, 138, 66), 0, .3), "cerna": ((24, 24, 26), 0, .5), "bila": ((236, 234, 228), 0, .55),
    "p_zelena": ((36, 66, 48), 0, .4), "p_vinova": ((92, 26, 32), 0, .4), "p_modra": ((30, 48, 84), 0, .4), "p_hneda": ((80, 50, 32), 0, .45),
    "p_cerna": ((32, 32, 34), 0, .4), "p_cervena": ((166, 34, 30), 0, .4), "p_zluta": ((214, 164, 44), 0, .45), "p_kremova": ((222, 208, 176), 0, .5),
    "vyloha": ((74, 62, 48), 0, .08), "vyloha_svetla": ((168, 148, 112), 0, .08), "zbozi1": ((158, 74, 52), 0, .1), "zbozi2": ((196, 168, 96), 0, .1),
    "zbozi3": ((92, 116, 90), 0, .1), "zbozi4": ((202, 196, 184), 0, .1),
    "plech": ((176, 180, 180), .6, .45), "plech_tmavy": ((140, 144, 146), .6, .45), "vrata": ((196, 198, 196), .25, .45),
    "cihla1": ((150, 78, 58), 0, .86), "cihla2": ((136, 66, 48), 0, .86), "cihla3": ((164, 92, 68), 0, .86), "cihla4": ((120, 58, 46), 0, .86), "malta": ((158, 150, 138), 0, .92),
    "vitraz1": ((46, 60, 78), 0, .1), "vitraz2": ((70, 62, 52), 0, .1), "vitraz3": ((60, 74, 66), 0, .1),
}

# Jak látka vypadá v noci, když se za ní svítí (sRGB). Co tu není, nesvítí. Která okna zrovna svítí, vybírá až materiál v Unrealu.
SVIT = {
    "sklo": (206, 160, 98), "sklo_svetle": (228, 186, 122), "sklo_tmave": (122, 88, 52),
    "zaclona": (250, 222, 176), "zaclona_stin": (220, 188, 140), "zaves": (150, 80, 44), "zaves_stin": (104, 54, 30), "roleta": (178, 140, 92),
    "vyloha": (212, 174, 116), "vyloha_svetla": (255, 232, 188), "zbozi1": (172, 84, 58), "zbozi2": (216, 184, 106), "zbozi3": (106, 132, 102), "zbozi4": (228, 220, 206),
}


class Sit:
    """Sbírá plochy po látkách, na konci z každé udělá jeden objekt."""

    def __init__(self):
        self.data = {}

    def plocha(self, latka, body):
        b, f = self.data.setdefault(latka, ([], []))
        f.append(tuple(range(len(b), len(b) + len(body))))
        b.extend(body)

    def hotovo(self):
        for latka, (b, f) in self.data.items():
            m = bpy.data.meshes.new(latka)
            m.from_pydata(b, [], f)
            m.materials.append(material(latka))
            bpy.context.collection.objects.link(bpy.data.objects.new(latka, m))


def material(latka):
    return bpy.data.materials.get(latka) or bpy.data.materials.new(latka)


class Pole:
    """Kreslí do jednoho pole. x 0–3 doprava, z 0–3 nahoru, `ven` = o kolik plocha vystupuje ze zdi (záporné = zapuštěná)."""

    def __init__(self, sit, x, z, nahoda):
        self.sit, self.x, self.z, self.r = sit, x, z, nahoda

    def deska(self, latka, x0, z0, x1, z1, ven, hrana=.012):
        """Obdélník se zkosenou hranou."""
        h = min(hrana, (x1 - x0) / 2.2, (z1 - z0) / 2.2)
        X, Z, y = self.x, self.z, -ven
        a = [(X + x0, y + h, Z + z0), (X + x1, y + h, Z + z0), (X + x1, y + h, Z + z1), (X + x0, y + h, Z + z1)]
        b = [(X + x0 + h, y, Z + z0 + h), (X + x1 - h, y, Z + z0 + h), (X + x1 - h, y, Z + z1 - h), (X + x0 + h, y, Z + z1 - h)]
        self.sit.plocha(latka, b)
        for i in range(4):
            j = (i + 1) % 4
            self.sit.plocha(latka, [a[i], a[j], b[j], b[i]])

    def tvar(self, latka, obrys, ven, diry=(), hrana=.012):
        """Libovolný obrys s dírami (křivka vyplněná Blenderem)."""
        k = bpy.data.curves.new("tvar", "CURVE")
        k.dimensions, k.fill_mode, k.extrude, k.bevel_depth, k.bevel_resolution, k.offset = "2D", "BOTH", .02, hrana, 0, -hrana
        for body in (obrys, *diry):
            s = k.splines.new("POLY")
            s.points.add(len(body) - 1)
            for p, (x, z) in zip(s.points, body):
                p.co = (x, z, 0, 1)
            s.use_cyclic_u = True
        k.materials.append(material(latka))
        o = bpy.data.objects.new("tvar", k)
        o.location, o.rotation_euler = (self.x, -ven + .02 + hrana, self.z), (math.pi / 2, 0, 0)
        bpy.context.collection.objects.link(o)

    def text(self, latka, slovo, x, z, vyska, sirka, ven, pismo):
        k = bpy.data.curves.new("text", "FONT")
        k.body, k.align_x, k.align_y, k.size, k.extrude = slovo, "CENTER", "CENTER", vyska * 1.35, .004
        if pismo:
            k.font = pismo
        k.materials.append(material(latka))
        o = bpy.data.objects.new("text", k)
        o.location, o.rotation_euler = (self.x + x, -ven, self.z + z), (math.pi / 2, 0, 0)
        bpy.context.collection.objects.link(o)
        bpy.context.view_layer.update()
        if o.dimensions.x > sirka:
            o.scale = (sirka / o.dimensions.x, 1, 1)

    # ------------------------------------------------ stavební díly

    def zed(self, otvory=(), latka="omitka"):
        """Zeď přes celé pole s otvory (x0, z0, x1, z1)."""
        xs = sorted({0, P, *[v for o in otvory for v in (o[0], o[2])]})
        zs = sorted({0, P, *[v for o in otvory for v in (o[1], o[3])]})
        X, Z = self.x, self.z
        for x0, x1 in zip(xs, xs[1:]):
            for z0, z1 in zip(zs, zs[1:]):
                if any(o[0] <= x0 and x1 <= o[2] and o[1] <= z0 and z1 <= o[3] for o in otvory):
                    continue
                self.sit.plocha(latka, [(X + x0, 0, Z + z0), (X + x1, 0, Z + z0), (X + x1, 0, Z + z1), (X + x0, 0, Z + z1)])
        for x0, z0, x1, z1 in otvory:       # ostění
            for a, b in (((x0, z0), (x0, z1)), ((x1, z1), (x1, z0)), ((x0, z1), (x1, z1)), ((x1, z0), (x0, z0))):
                self.sit.plocha(latka, [(X + a[0], 0, Z + a[1]), (X + b[0], 0, Z + b[1]), (X + b[0], .25, Z + b[1]), (X + a[0], .25, Z + a[1])])

    def bosaz(self, otvory=(), latka="omitka", vyska=.3, od=.3, do=P):
        """Vodorovné pásy v omítce přízemí."""
        z = od
        while z < do - .05:
            z1 = min(z + vyska, do)
            useky = [(0, P)]
            for o in otvory:
                if o[1] < z1 and o[3] > z:
                    useky = [u for a, b in useky for u in ((a, min(b, o[0])), (max(a, o[2]), b)) if u[1] - u[0] > .02]
            for a, b in useky:
                self.deska(latka, a - (.05 if a == 0 else 0), z + .012, b + (.05 if b == P else 0), z1 - .012, .035, .018)
            z = z1

    def sokl(self, vyska=.3, latka="kamen", otvory=()):
        useky = [(-.05, P + .05)]
        for o in otvory:
            if o[1] < vyska:
                useky = [u for a, b in useky for u in ((a, min(b, o[0])), (max(a, o[2]), b)) if u[1] - u[0] > .02]
        for a, b in useky:
            self.deska(latka, a, -.05, b, vyska, .05, .015)

    def sklo(self, x0, z0, x1, z1, uvnitr, hloubka=.16):
        """Tabule skla a to, co je za ní."""
        r = self.r
        self.deska("sklo", x0, z0, x1, z1, -hloubka, .001)
        w, h = x1 - x0, z1 - z0
        def rasy(latka, stin, a, b, c, d):
            n = max(int((b - a) / .045), 2)
            for i in range(n):
                self.deska(latka if i % 2 else stin, a + (b - a) * i / n, c, a + (b - a) * (i + 1) / n, d, -hloubka + .004, .001)
        if uvnitr == "zaclona":
            rasy("zaclona", "zaclona_stin", x0, x1, z0 + h * r.choice((0, .25, .4)), z1)
        elif uvnitr == "zavesy":
            k = w * r.uniform(.2, .3)
            rasy("zaves", "zaves_stin", x0, x0 + k, z0, z1)
            rasy("zaves", "zaves_stin", x1 - k, x1, z0, z1)
        elif uvnitr == "roleta":
            self.deska("roleta", x0, z1 - h * r.uniform(.3, .65), x1, z1, -hloubka + .004, .002)
        elif uvnitr == "tma":
            self.deska("sklo_tmave", x0, z0, x1, z0 + h * .45, -hloubka + .002, .001)

    def ram(self, x0, z0, x1, z1, latka="ram_bily", sloupky=(.5,), pricky=(.68,), sire=.055, hloubka=.13):
        w, h = x1 - x0, z1 - z0
        for a in ((x0, z0, x0 + sire, z1), (x1 - sire, z0, x1, z1), (x0, z0, x1, z0 + sire), (x0, z1 - sire, x1, z1)):
            self.deska(latka, *a, -hloubka + .03, .01)
        for s in sloupky:
            self.deska(latka, x0 + w * s - sire * .6, z0 + sire, x0 + w * s + sire * .6, z1 - sire, -hloubka + .025, .01)
        for p in pricky:
            self.deska(latka, x0 + sire, z0 + h * p - sire * .55, x1 - sire, z0 + h * p + sire * .55, -hloubka + .035, .01)

    def okno(self, x0, z0, x1, z1, uvnitr, latka="ram_bily", parapet=True, **k):
        self.sklo(x0, z0, x1, z1, uvnitr)
        self.ram(x0, z0, x1, z1, latka, **k)
        if parapet:
            self.deska("parapet", x0 - .05, z0 - .05, x1 + .05, z0, .07, .012)

    def sambrana(self, x0, z0, x1, z1, s=.15, ven=.05, usi=False, latka="sambrana"):
        """Orámování okna."""
        self.deska(latka, x0 - s, z0, x0, z1 + s, ven, .02)
        self.deska(latka, x1, z0, x1 + s, z1 + s, ven, .02)
        self.deska(latka, x0, z1, x1, z1 + s, ven, .02)
        if usi:
            for a in (x0 - s - .06, x1 + s):
                self.deska(latka, a, z1 - .12, a + .06, z1 + s, ven, .012)

    def rimsicka(self, x0, x1, z, latka="sambrana"):
        self.deska(latka, x0 + .05, z, x1 - .05, z + .05, .08, .012)
        self.deska(latka, x0, z + .05, x1, z + .12, .14, .02)

    def kazety(self, latka, x0, z0, x1, z1, sloupcu, radku, ven, mezera=.07):
        for i in range(sloupcu):
            for j in range(radku):
                w, h = (x1 - x0 - mezera) / sloupcu, (z1 - z0 - mezera) / radku
                a, b = x0 + mezera + i * w, z0 + mezera + j * h
                self.deska(latka, a, b, a + w - mezera, b + h - mezera, ven, .025)


def oblouk(x0, x1, z0, zpata, vyska, n=20):
    """Otvor s obloukem nahoře (vyska = vzepětí)."""
    w = (x1 - x0) / 2
    R = (w * w + vyska * vyska) / (2 * vyska)
    s, c = (x0 + x1) / 2, zpata + vyska - R
    a = math.asin(min(w / R, 1)) if vyska <= w else math.pi - math.asin(w / R)
    return [(x0, z0), (x1, z0)] + [(s + R * math.sin(a - 2 * a * i / n), c + R * math.cos(a - 2 * a * i / n)) for i in range(n + 1)]


def lomeny(x0, x1, z0, zpata, n=12):
    """Gotický lomený oblouk: dvě kružnice o poloměru šířky otvoru."""
    w = x1 - x0
    prava = [(x0 + w * math.cos(t), zpata + w * math.sin(t)) for t in [i / n * math.pi / 3 for i in range(n + 1)]]
    leva = [(x1 - w * math.cos(t), zpata + w * math.sin(t)) for t in [(n - i) / n * math.pi / 3 for i in range(1, n + 1)]]
    return [(x0, z0), (x1, z0)] + prava + leva


CELE = [(-.02, -.02), (P + .02, -.02), (P + .02, P + .02), (-.02, P + .02)]
VNITREK = ("zaclona", "zavesy", "roleta", "tma")


def nakresli(jmeno, i, p, pisma):
    r = p.r
    uvnitr = VNITREK[i % 4]
    if jmeno in ("okno_rimsa", "okno_trojuhelnik", "okno_ram", "okno_dvur"):
        x0, x1, z0, z1 = .93, 2.07, .72, 2.38
        if jmeno == "okno_dvur":
            x0, x1, z0, z1 = .98, 2.02, .85, 2.35
        p.zed([(x0, z0, x1, z1)])
        p.okno(x0, z0, x1, z1, uvnitr, "ram_hnedy" if jmeno == "okno_ram" else "ram_bily")
        if jmeno != "okno_dvur":
            p.sambrana(x0, z0, x1, z1, .14, .05, usi=jmeno == "okno_ram")
            p.deska("sambrana", x0 - .2, z0 - .14, x1 + .2, z0 - .05, .09, .015)
        if jmeno in ("okno_rimsa", "okno_trojuhelnik"):
            p.rimsicka(x0 - .24, x1 + .24, 2.56)
            p.deska("sambrana", x0 - .02, .22, x1 + .02, .52, .03, .02)          # parapetní výplň
            p.deska("omitka", x0 + .07, .29, x1 - .07, .45, .045, .02)
            for a in (x0 - .13, x1 + .03):                                         # konzolky
                p.deska("sambrana", a, 2.38, a + .1, 2.56, .1, .02)
        if jmeno == "okno_trojuhelnik":
            p.tvar("sambrana", [(x0 - .26, 2.68), (x1 + .26, 2.68), (1.5, 2.95)], .13, [[(x0 + .02, 2.72), (x1 - .02, 2.72), (1.5, 2.87)]], .012)
        if jmeno == "okno_ram":
            p.tvar("sambrana", [(1.42, 2.34), (1.58, 2.34), (1.64, 2.62), (1.36, 2.62)], .1)
    elif jmeno == "okno_secese":
        x0, x1, z0, z1 = .72, 2.28, .68, 2.42
        otvor = oblouk(x0, x1, z0, 2.12, .3)
        p.tvar("omitka", CELE, 0, [otvor], .004)
        p.sklo(x0, z0, x1, z1, uvnitr)
        p.ram(x0, z0, x1, z1, "ram_bily", sloupky=(.3, .7), pricky=(.66,))
        p.tvar("sambrana", oblouk(x0 - .13, x1 + .13, z0, 2.12, .43), .05, [oblouk(x0, x1, z0 - .01, 2.12, .3)])
        p.deska("parapet", x0 - .08, z0 - .06, x1 + .08, z0, .08)
        for a in (.62, 1.0, 1.38, 1.76, 2.14):
            p.deska("sambrana", a, .16, a + .24, .52, .035, .02)
        p.tvar("sambrana", [(1.5 + .13 * math.cos(t / 8 * math.pi), 2.68 + .13 * math.sin(t / 8 * math.pi)) for t in range(16)], .1)
        for a in (-1, 1):
            p.tvar("sambrana", [(1.5 + a * .16, 2.74), (1.5 + a * .62, 2.6), (1.5 + a * .6, 2.52), (1.5 + a * .16, 2.62)][::a], .05)
    elif jmeno == "okno_panel":
        x0, x1, z0, z1 = .45, 2.55, .85, 2.3
        p.zed([(x0, z0, x1, z1)])
        p.okno(x0, z0, x1, z1, uvnitr, "ram_bily", sloupky=(.36, .68) if i % 2 else (.5,), pricky=())
        p.deska("omitka_tmava", -.05, .0, P + .05, .03, .004, .003)
    elif jmeno == "prizemi_okno":
        x0, x1, z0, z1 = .9, 2.1, .85, 2.35
        p.zed([(x0, z0, x1, z1)])
        p.bosaz([(x0 - .13, z0 - .1, x1 + .13, z1 + .13)], do=2.68)
        p.okno(x0, z0, x1, z1, uvnitr, "ram_hnedy" if i == 1 else "ram_bily")
        p.sambrana(x0, z0, x1, z1, .12, .06)
        p.sokl(.38)
        p.rimsicka(-.06, P + .06, 2.74)
    elif jmeno == "prizemi_dvere":
        x0, x1 = .85, 2.15
        otvor = oblouk(x0, x1, .0, 1.95, .5)
        p.tvar("omitka", CELE, 0, [otvor], .004)
        p.bosaz([(x0 - .18, 0, x1 + .18, 2.6)], do=2.68)
        drevo = ("drevo", "drevo_zelene")[i]
        p.deska("sklo", x0, 1.95, x1, 2.46, -.16, .001)
        p.deska(drevo, x0, 0, x1, 1.95, -.14, .005)
        for a, b in ((x0 + .04, 1.49), (1.51, x1 - .04)):
            p.kazety(drevo + "_tmave" if drevo == "drevo" else drevo, a, .1, b, 1.85, 1, 3, -.1)
        p.deska(drevo, x0, 1.9, x1, 2.0, -.08)
        for t in (.25, .5, .75):
            p.deska(drevo, x0 + (x1 - x0) * t - .02, 2.0, x0 + (x1 - x0) * t + .02, 2.46, -.12, .005)
        p.deska("mosaz", 1.54, .95, 1.58, 1.12, -.04, .008)
        p.tvar("kamen", oblouk(x0 - .17, x1 + .17, 0, 1.95, .66), .08, [oblouk(x0, x1, -.01, 1.95, .5)], .02)
        p.tvar("kamen", [(1.41, 2.42), (1.59, 2.42), (1.65, 2.72), (1.35, 2.72)], .12)
        p.sokl(.38, otvory=[(x0 - .17, 0, x1 + .17, 1)])
        p.rimsicka(-.06, P + .06, 2.74)
    elif jmeno == "prizemi_prujezd":
        x0, x1 = .3, 2.7
        otvor = oblouk(x0, x1, 0, 1.75, .75)
        p.tvar("omitka", CELE, 0, [otvor], .004)
        p.deska("drevo_tmave", x0, 0, x1, 2.55, -.14, .005)
        for a, b in ((x0 + .06, 1.47), (1.53, x1 - .06)):
            p.kazety("drevo", a, .1, b, 1.75, 2, 3, -.1)
            p.kazety("drevo", a, 1.78, b, 2.4, 2, 1, -.1)
        p.tvar("kamen", oblouk(x0 - .16, x1 + .16, 0, 1.75, .9), .08, [oblouk(x0, x1, -.01, 1.75, .75)], .02)
        p.sokl(.38, otvory=[(x0 - .16, 0, x1 + .16, 1)])
        p.rimsicka(-.06, P + .06, 2.74)
    elif jmeno == "dvur_okno":
        p.zed([(1.0, .95, 2.0, 2.2)])
        p.okno(1.0, .95, 2.0, 2.2, "zaclona")
        p.sokl(.3)
    elif jmeno == "dvur_dvere":
        p.zed([(1.0, 0, 2.0, 2.25)])
        p.deska("drevo", 1.0, 0, 2.0, 2.25, -.12, .005)
        p.kazety("drevo_tmave", 1.04, .08, 1.96, 1.2, 2, 1, -.08)
        p.sklo(1.14, 1.3, 1.86, 2.1, "tma", .1)
        p.ram(1.14, 1.3, 1.86, 2.1, "drevo", pricky=(), hloubka=.1)
        p.deska("kov", 1.86, 1.0, 1.93, 1.15, -.04, .005)
        p.sokl(.3, otvory=[(1.0, 0, 2.0, 1)])
    elif jmeno == "obchod":
        napis, barva, pism, serif = [("PEKÁRNA", "p_hneda", "p_kremova", 1), ("KNIHY", "p_zelena", "p_kremova", 1), ("LÉKÁRNA", "p_zelena", "bila", 0),
                                     ("HOSPODA", "p_vinova", "p_zluta", 1), ("POTRAVINY", "p_cervena", "bila", 0), ("KVĚTINY", "p_kremova", "p_zelena", 1),
                                     ("CUKRÁRNA", "p_modra", "p_kremova", 1), ("ŘEZNICTVÍ", "p_cerna", "bila", 0)][i]
        x0, x1, zdvere = .2, 2.8, (i % 3 == 0)
        p.zed([(x0, 0, x1, 2.72)])
        p.deska(barva, x0, 0, x1, 2.72, -.24, .005)
        p.deska(barva, x0, 0, x0 + .1, 2.3, -.02)
        p.deska(barva, x1 - .1, 0, x1, 2.3, -.02)
        p.deska(barva, x0, 2.05, x1, 2.3, -.02)
        p.deska(barva, x0 - .04, 2.2, x1 + .04, 2.68, .1, .03)                     # štít s nápisem
        p.deska(barva, x0 - .08, 2.66, x1 + .08, 2.76, .16, .02)
        p.text(pism, napis, 1.5, 2.43, .26, 2.3, .108, pisma[serif])
        meze = [(x0 + .1, 1.72), (1.84, x1 - .1)] if zdvere else [(x0 + .1, x1 - .1)]
        for j, (a, b) in enumerate(meze):
            dvere = zdvere and j == 1
            dole = .12 if dvere else .45
            p.deska("vyloha", a, dole, b, 2.1, -.2, .001)
            if not dvere:
                p.deska("vyloha_svetla", a, 1.55, b, 2.1, -.198, .001)
                for police in (dole + .02, 1.05):
                    p.deska("drevo", a, police - .03, b, police, -.17, .005)
                    x = a + .06
                    while x < b - .15:
                        w, h = r.uniform(.09, .22), r.uniform(.14, .42)
                        p.deska(r.choice(("zbozi1", "zbozi2", "zbozi3", "zbozi4")), x, police, min(x + w, b - .04), police + h, -.17, .02)
                        x += w + r.uniform(.03, .1)
                p.deska(barva, a, 0, b, dole, -.08)
                p.kazety(barva, a - .04, .04, b + .04, .43, 2 if b - a < 1.8 else 3, 1, -.05, .06)
                p.ram(a, dole, b, 2.1, barva, sloupky=() if b - a < 1.8 else (.5,), pricky=(.82,), sire=.05, hloubka=.12)
            else:
                p.ram(a, dole, b, 2.1, barva, sloupky=(), pricky=(.35, .82), sire=.1, hloubka=.1)
                p.deska("mosaz", a + .13, .95, a + .17, 1.25, .0, .01)
        p.deska("sambrana", -.05, 2.8, P + .05, 2.92, .1, .02)
    elif jmeno == "moderni_prizemi":
        x0, x1, z0, z1 = .4, 2.6, 1.0, 2.35
        p.zed([(x0, z0, x1, z1)])
        p.okno(x0, z0, x1, z1, ("roleta", "tma")[i], "ram_sedy", sloupky=(.5,), pricky=())
        p.sokl(.55, "kamen_tmavy")
    elif jmeno == "moderni_vchod":
        p.zed([(.5, 0, 2.5, 2.45)])
        p.sklo(.5, 0, 2.5, 2.45, "tma")
        p.ram(.5, 0, 2.5, 2.45, "ram_sedy", sloupky=(.27, .5, .73), pricky=(.84,), sire=.06)
        p.deska("kov", .3, 2.52, 2.7, 2.66, .3, .02)
        p.deska("kov", 1.4, .95, 1.43, 1.35, -.02, .008)
        p.deska("kov", 1.57, .95, 1.6, 1.35, -.02, .008)
        p.sokl(.55, "kamen_tmavy", [(.5, 0, 2.5, 2)])
    elif jmeno == "moderni_obchod":
        p.zed([(0, .15, 3.0, 2.3)])
        p.deska("vyloha", -.02, .15, 3.02, 2.3, -.18, .001)
        x = .1
        while x < 2.8:
            w = r.uniform(.12, .4)
            p.deska(r.choice(("zbozi1", "zbozi2", "zbozi3", "zbozi4", "vyloha_svetla")), x, .2, x + w, .2 + r.uniform(.4, 1.5), -.175, .01)
            x += w + r.uniform(.05, .3)
        p.ram(-.03, .15, 3.03, 2.3, "ram_sedy", sloupky=(.33, .66), pricky=(), sire=.06)
        p.deska(("p_cervena", "p_modra")[i], -.05, 2.35, P + .05, 2.8, .08, .015)
        p.text("bila", ("ELEKTRO", "DROGERIE")[i], 1.5, 2.57, .24, 2.3, .09, pisma[0])
        p.sokl(.15, "kamen_tmavy")
    elif jmeno == "hala":
        for k in range(20):
            p.deska("plech" if k % 2 else "plech_tmavy", k * .15, -.02, k * .15 + .15, P + .02, .02 if k % 2 else 0, .018)
        if i == 0:
            p.deska("sklo", -.02, 1.85, 3.02, 2.5, .03, .002)
            p.ram(-.05, 1.85, 3.05, 2.5, "ram_sedy", sloupky=(.25, .5, .75), pricky=(), hloubka=-.03)
        p.sokl(.25, "kamen_tmavy")
    elif jmeno == "vrata":
        p.zed([(.2, 0, 2.8, 2.6)], ("omitka", "plech")[i])
        for k in range(6):
            p.deska("vrata", .2, k * .433, 2.8, k * .433 + .433, -.1, .02)
        for k in range(4):
            p.deska("sklo", .42 + k * .57, 1.4, .8 + k * .57, 1.62, -.095, .01)
        p.sambrana(.2, 0, 2.8, 2.6, .08, .03, latka="kov")
    elif jmeno == "kostel_okno":
        x0, x1, zpata = .85, 2.15, 1.5
        otvor = lomeny(x0, x1, .25, zpata)
        p.tvar("omitka", CELE, 0, [otvor], .004)
        p.tvar("kamen", lomeny(x0 - .16, x1 + .16, .17, zpata), .05, [lomeny(x0, x1, .25, zpata)], .02)
        for a in range(10):
            for b in range(23):
                p.deska(r.choice(("sklo", "sklo", "vitraz1", "vitraz1", "vitraz2", "vitraz3")), x0 + a * .13, .25 + b * .11, x0 + a * .13 + .13, .36 + b * .11, -.2, .004)
        for t in ((.5,), (.333, .667))[i]:
            p.deska("kamen", x0 + 1.3 * t - .035, .25, x0 + 1.3 * t + .035, 1.72 + (.3 if t == .5 else .2), -.06, .02)
        w = .65 if i == 0 else .4333
        for k in range(2 if i == 0 else 3):
            a = x0 + k * w
            p.tvar("kamen", lomeny(a, a + w, 1.3, 1.35), -.06, [lomeny(a + .05, a + w - .05, 1.29, 1.35)], .01)
        c, R = (1.5, 2.1), .2
        p.tvar("kamen", [(c[0] + R * math.cos(t / 12 * math.pi), c[1] + R * math.sin(t / 12 * math.pi)) for t in range(24)], -.05,
               [[(c[0] + (R - .05) * math.cos(t / 12 * math.pi), c[1] + (R - .05) * math.sin(t / 12 * math.pi)) for t in range(24)]], .01)
        p.deska("kamen", x0 - .2, .12, x1 + .2, .25, .1, .03)
    elif jmeno == "kostel_portal":
        x0, x1 = .95, 2.05
        p.tvar("omitka", CELE, 0, [lomeny(x0, x1, -.01, 1.35)], .004)
        for k, s in enumerate((.3, .2, .1)):
            p.tvar("kamen", lomeny(x0 - s, x1 + s, 0, 1.35), .08 - k * .05, [lomeny(x0 - s + .1, x1 + s - .1, -.01, 1.35)], .02)
        p.deska("drevo_tmave", x0, 0, x1, 2.8, -.2, .005)
        for k in range(8):
            p.deska("drevo", x0 + k * .1375, 0, x0 + k * .1375 + .133, 2.8, -.18, .012)
        for z in (.4, 1.1, 1.7):
            for a in (x0, 1.5):
                p.deska("cerna", a + .03, z, a + .5, z + .05, -.16, .008)
    elif jmeno == "garaz":
        p.zed([(.25, 0, 2.75, 2.35)])
        for k in range(14):
            p.deska("drevo_sede", .25 + k * .1786, 0, .25 + k * .1786 + .172, 2.35, -.1, .01)
        for z in (.35, 1.85):
            for a in (.27, 1.55):
                p.deska("cerna", a, z, a + 1.15, z + .06, -.08, .008)
    elif jmeno == "sklo":
        for a in range(2):
            for b in range(3):
                dole = b == 0
                p.deska("ram_sedy" if dole else r.choice(("sklo", "sklo_svetle", "sklo")), a * 1.5, b * 1.0 - (0 if b < 2 else .0), a * 1.5 + 1.5, b * 1.0 + 1.0, -.02, .002)
                if not dole and r.random() < .35:
                    p.deska("roleta", a * 1.5, b + r.uniform(.3, .7), a * 1.5 + 1.5, b + 1.0, -.018, .002)
        for a in (0, 1.5, 3.0):
            p.deska("kov", a - .03, -.02, a + .03, P + .02, .05, .012)
        for b in (0, 1.0, 3.0):
            p.deska("kov", -.02, b - .03, P + .02, b + .03, .03, .012)
    elif jmeno.startswith("cihla"):
        otvory = {"cihla_okno": (.75, .7, 2.25, 2.3), "cihla_prizemi": (.75, .95, 2.25, 2.3), "cihla_dvere": (.95, 0, 2.05, 2.3), "cihla_vrata": (.35, 0, 2.65, 2.45)}[jmeno]
        x0, z0, x1, z1 = otvory
        cihly(p.sit, p.x, p.z, P, P, r, [(x0 - .001, z0, x1 + .001, z1 + .22)])
        s, polovina = (x0 + x1) / 2, (x1 - x0) / 2
        n = int((x1 - x0) / .1)
        for k in range(n):                      # překlad z cihel nastojato
            a = x0 + k * (x1 - x0) / n
            p.deska(r.choice(("cihla2", "cihla4")), a + .004, z1, a + (x1 - x0) / n - .004, z1 + .22, .03, .008)
        if jmeno in ("cihla_okno", "cihla_prizemi"):
            p.deska("sklo", x0, z0, x1, z1, -.16, .001)
            for a in range(5):
                for b in range(6):
                    if r.random() < .22:
                        p.deska(r.choice(("sklo_svetle", "sklo_tmave")), x0 + a * .3, z0 + b * (z1 - z0) / 6, x0 + a * .3 + .3, z0 + (b + 1) * (z1 - z0) / 6, -.158, .001)
            p.ram(x0, z0, x1, z1, "ram_sedy", sloupky=(.2, .4, .6, .8), pricky=tuple(k / 6 for k in range(1, 6)), sire=.03)
            p.deska("kamen", x0 - .08, z0 - .1, x1 + .08, z0, .07, .015)
        else:
            drevo = "drevo_zelene" if jmeno == "cihla_vrata" else "drevo"
            m = int((x1 - x0) / .16)
            for k in range(m):
                a = x0 + k * (x1 - x0) / m
                p.deska(drevo, a, 0, a + (x1 - x0) / m - .008, z1, -.12, .012)
            for z in (.4, 1.75):
                p.deska("cerna", x0 + .02, z, x1 - .02, z + .06, -.1, .008)
    else:
        raise SystemExit("Neznámé pole " + jmeno)


def cihly(sit, x0, z0, sirka, vyska, r, vynechat=()):
    """Cihlová zeď: běhounová vazba, 12 cihel na 3 metry šířky a 36 řad na výšku, aby se dala opakovat."""
    w, h = P / 12, P / 36
    kresli = Pole(sit, x0, z0, r)
    xs = sorted({0, sirka, *[max(min(v, sirka), 0) for o in vynechat for v in (o[0], o[2])]})
    zs = sorted({0, vyska, *[max(min(v, vyska), 0) for o in vynechat for v in (o[1], o[3])]})
    for a, b in zip(xs, xs[1:]):
        for c, d in zip(zs, zs[1:]):
            if not any(o[0] <= a and b <= o[2] and o[1] <= c and d <= o[3] for o in vynechat):
                sit.plocha("malta", [(x0 + a, .012, z0 + c), (x0 + b, .012, z0 + c), (x0 + b, .012, z0 + d), (x0 + a, .012, z0 + d)])
    for j in range(round(vyska / h)):
        for i in range(-1, round(sirka / w) + 1):
            a, b = i * w + (w / 2 if j % 2 else 0), j * h
            useky = [(max(a + .006, 0), min(a + w - .006, sirka))]
            for o in vynechat:
                if o[1] < b + h - .01 and o[3] > b + .01:
                    useky = [u for c, d in useky for u in ((c, min(d, o[0])), (max(c, o[2]), d))]
            barva = random.Random(j * 1000 + (i % round(sirka / w)) + (7 if vynechat else 0)).choice(("cihla1", "cihla1", "cihla2", "cihla3", "cihla4"))
            for c, d in useky:
                if d - c > .01:
                    kresli.deska(barva, c, b + .006, d, b + h - .006, .0, .006)


# ---------------------------------------------------------------- focení

def linearne(barva):
    return [((c / 255 + .055) / 1.055) ** 2.4 if c > 10 else c / 255 / 12.92 for c in barva]


def nastav_latky(ktera):
    """Všechny látky jen svítí zadanou hodnotou, takže fotka je přesná a bez světel."""
    for jmeno, (barva, omitka, drsnost) in LATKY.items():
        m = bpy.data.materials.get(jmeno)
        if not m:
            continue
        m.use_nodes = True
        u, s = m.node_tree.nodes, m.node_tree.links
        u.clear()
        svit, konec = u.new("ShaderNodeEmission"), u.new("ShaderNodeOutputMaterial")
        s.new(svit.outputs[0], konec.inputs[0])
        if ktera == "barva":
            svit.inputs[0].default_value = (*linearne(barva), 1)
        elif ktera == "svit":
            svit.inputs[0].default_value = (*linearne(SVIT.get(jmeno, (0, 0, 0))), 1)
        elif ktera == "vlastnosti":     # R se doplní zastíněním
            svit.inputs[0].default_value = (0, drsnost, omitka, 1)
        elif ktera == "zastineni":
            a = u.new("ShaderNodeAmbientOcclusion")
            a.inputs["Distance"].default_value = .3
            a.samples = 4
            s.new(a.outputs["AO"], svit.inputs[0])
        elif ktera == "normala":        # doprava, DOLŮ (tak to chce Unreal), k divákovi
            g, k, d = u.new("ShaderNodeNewGeometry"), u.new("ShaderNodeSeparateXYZ"), u.new("ShaderNodeCombineXYZ")
            s.new(g.outputs["Normal"], k.inputs[0])
            for i, (osa, krat) in enumerate((("X", .5), ("Z", -.5), ("Y", -.5))):
                v = u.new("ShaderNodeMath")
                v.operation = "MULTIPLY_ADD"
                v.inputs[1].default_value, v.inputs[2].default_value = krat, .5
                s.new(k.outputs[osa], v.inputs[0])
                s.new(v.outputs[0], d.inputs[i])
            s.new(d.outputs[0], svit.inputs[0])


def vyfot(cil, stred, strana, rozliseni, ktera):
    sc = bpy.context.scene
    kamera = sc.camera
    kamera.data.ortho_scale = strana
    kamera.location = (stred[0], -10, stred[1])
    sc.render.resolution_x = sc.render.resolution_y = rozliseni // 2 if ktera in ("zastineni", "svit") else rozliseni      # tady ostrost není poznat
    sc.view_settings.view_transform = "Standard" if ktera in ("barva", "svit") else "Raw"
    sc.cycles.samples = 32 if ktera == "zastineni" else 16
    sc.render.filepath = str(cil)
    nastav_latky(ktera)
    bpy.ops.render.render(write_still=True)


def hlavni():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    volby = bpy.context.preferences.addons["cycles"].preferences
    for druh in ("OPTIX", "CUDA", "HIP", "ONEAPI", "METAL"):
        try:
            volby.compute_device_type = druh
            volby.get_devices()
            if any(z.type == druh for z in volby.devices):
                for z in volby.devices:
                    z.use = z.type == druh
                sc.cycles.device = "GPU"
                break
        except TypeError:
            continue
    sc.cycles.use_denoising, sc.cycles.use_adaptive_sampling = False, False
    sc.cycles.max_bounces = 0
    sc.render.dither_intensity = 0
    sc.render.image_settings.file_format, sc.render.image_settings.color_mode, sc.render.image_settings.color_depth = "PNG", "RGB", "8"
    kamera = bpy.data.objects.new("kamera", bpy.data.cameras.new("kamera"))
    kamera.data.type, kamera.rotation_euler = "ORTHO", (math.pi / 2, 0, 0)
    sc.collection.objects.link(kamera)
    sc.camera = kamera

    pisma = []
    for soubor in ("arialbd.ttf", "georgiab.ttf"):
        cesta = Path("C:/Windows/Fonts") / soubor
        pisma.append(bpy.data.fonts.load(str(cesta)) if cesta.exists() else None)
    sit = Sit()
    for jmeno, mista in ATLAS["pole"].items():
        for i, (sloupec, radek) in enumerate(mista):
            nakresli(jmeno, i, Pole(sit, sloupec * P, (N - 1 - radek) * P, random.Random(f"{jmeno}{i}")), pisma)
    cihly(sit, 40.0, 0.0, P, P, random.Random(1))
    sit.hotovo()

    VYSTUP.mkdir(parents=True, exist_ok=True)
    for ktera in ("barva", "vlastnosti", "zastineni", "normala"):
        vyfot(VYSTUP / f"fasada_{ktera}.png", (N * P / 2, N * P / 2), N * P, ROZLISENI, ktera)
        vyfot(VYSTUP / f"cihla_{ktera}.png", (40 + P / 2, P / 2), P, 1024, ktera)
    vyfot(VYSTUP / "fasada_svit.png", (N * P / 2, N * P / 2), N * P, ROZLISENI, "svit")
    print("HOTOVO", VYSTUP)


hlavni()
