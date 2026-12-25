"""Vybavení katedrály sv. Bartoloměje: hlavní oltář, krucifix, kazatelna, lavice, varhany, lustry, sochy, zpovědnice…

Samostatně se nespouští, volá ho katedrala.py. Všechno je vymodelované podle vzhledu na fotkách, rozměry jsou z nich odhadnuté.
Každý kus stojí v počátku, čelem k východu (osa x) a s podlahou v nule. Kam ve skutečnosti patří, říká MISTA:
kusy, kterých je víc (lavice, lustry, sochy), jsou v souboru jen jednou a ve hře stojí na víc místech.
"""
import numpy as np
from shapely import affinity
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

import kamenik as K
from kamenik import Dilo, Oblouk, Ram, Smer

BARVY = dict(kamen=(150, 130, 108), omitka=(214, 208, 194), drevo=(66, 38, 25), koberec=(118, 22, 26), zelezo=(38, 36, 36), zlato=(186, 134, 56), tma=(16, 14, 13), latka=(226, 222, 212), svetlo=(255, 238, 206), cin=(150, 152, 156), zula=(188, 180, 168))
OLTAR = (112, 84, 50)                       # tmavé zlacené dřevo hlavního oltáře
REZBA = (92, 60, 38)
LIPA = (118, 88, 62)                       # světlé dřevo soch u krucifixu
MODRA, VINOVA, ZELENA = (56, 66, 92), (100, 46, 44), (66, 78, 60)
SEDA = (98, 92, 86)
PLET, VLASY = (168, 134, 112), (62, 46, 36)          # tváře a vlasy malovaných soch


def otoc(d, uhel, x=0.0, y=0.0, z=0.0, od=None):
    """Otočí kus kolem svislé osy a posune ho na místo."""
    c, s = np.cos(np.radians(uhel)), np.sin(np.radians(uhel))
    m = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    d.presun(lambda b, n: (b @ m.T + [x, y, z], n @ m.T), od)


def celo(x, sirka, z=0.0):
    """Svislá rovina s lícem k východu, široká `sirka` kolem osy. Vodorovná souřadnice jde od jihu k severu, střed je sirka/2."""
    return Ram((x, -sirka / 2), (x, sirka / 2), z)


def bok(y, x0, x1, sever):
    return Ram((x1, y), (x0, y)) if sever else Ram((x0, y), (x1, y))


def skrin(d, material, x0, x1, sirka, z0, z1, barva=None, y=0.0, vrch=True):
    p = [(x0, y - sirka / 2), (x1, y - sirka / 2), (x1, y + sirka / 2), (x0, y + sirka / 2)]
    K.hranol(d, material, p, z0, z1, barva, vrch=vrch, spodek=z0 > .02)


def rimsa(d, material, x0, x1, sirka, z, profil, barva=None, y=0.0):
    K.tahni(d, material, [(x0, y - sirka / 2), (x1, y - sirka / 2), (x1, y + sirka / 2), (x0, y + sirka / 2)], z, profil, barva=barva)


def postava(d, misto, ven, vyska, material, barva=None, seminko=1, vous=True):
    """Socha na nízké desce, aby pod sukni nebylo vidět."""
    malovana = barva in (MODRA, VINOVA, ZELENA, REZBA, SEDA)
    if malovana:
        plast = {MODRA: VINOVA, VINOVA: MODRA, ZELENA: REZBA, REZBA: ZELENA, SEDA: (52, 48, 46)}[barva]
        K.socha(d, misto, ven, vyska, material, barva, seminko, plast_barva=plast, plet=PLET, vlasy=(VLASY, (112, 104, 96), (90, 66, 44))[seminko % 3], lem="zlato", vous=vous)
    else:
        K.socha(d, misto, ven, vyska, material, barva, seminko)
    r = .19 * vyska
    K.tocene(d, material, misto, [(.01, -.03), (r, -.03), (r, .012), (.01, .014)], 12, barva)


def zavit(ram, u, z, r, natoc, smer=1, otocek=1.6, nad=.03, n=22):
    """Spirálová úponka v ploše řezby: body pro trubku. Začíná venku pod úhlem `natoc` a stáčí se dovnitř."""
    t = np.linspace(0, 1, n)
    a = np.radians(natoc) + smer * t * otocek * 2 * np.pi
    q = r * (1 - .84 * t)
    return ram.bod(u + q * np.cos(a), z + q * np.sin(a), -nad)


def vyklenek(d, ram, s, z0, w, vyska, hloubka, material="drevo", barva=None, pozadi="zlato", barva_pozadi=None):
    """Hrotitý výklenek se zlatým pozadím. Vrátí díru do líce."""
    o = Oblouk(s, w, z0, z0 + vyska - w * .62, z0 + vyska, 7)
    t = o.tvar()
    K.boky(d, material, ram, t, 0, hloubka, barva, ven=False)
    K.plocha(d, pozadi, ram, t, hloubka, barva_pozadi)
    K.lista(d, material, ram, o.body(-.03), [(0, .07), (.05, .05), (.06, 0), (.02, -.03)], barva)
    return t


def stitek(d, ram, s, w, z0, z1, material, barva, zlato=True):
    """Štítek nad výklenkem s kraby a kytkou."""
    p = Polygon([(s - w / 2, z0), (s + w / 2, z0), (s, z1)])
    K.vytlac(d, material, ram, p.difference(affinity.scale(p, .62, .62, origin=(s, z0 + (z1 - z0) * .30))), -.08, .02, barva)
    K.vytlac(d, "zlato" if zlato else material, ram, K.lalok(s, z0 + (z1 - z0) * .36, w * .15, 3), -.05, .02, None if zlato else barva)
    vrch = ram.bod(s, z1, -.03)
    for k in (-1, 1):
        K.krabi(d, material, ram.bod(s + k * w / 2, z0, -.03), vrch, K._jed(np.array([*(ram.u * k), .6])), 4, .05, barva)
    K.kytka(d, material, vrch, .07, .24, barva)


# ---------------------------------------------------------------- presbytář

def oltar_stupne():
    """Stupně s kobercem, na kterých hlavní oltář stojí. Jsou zvlášť, protože patří ke stavbě a rozbít nejdou."""
    d = Dilo(BARVY)
    for i in range(5):
        z = .15 * i
        skrin(d, "koberec", -1.0, 3.05 - .36 * i, 6.3 - .5 * i, z - (.05 if i == 0 else 0), z + .15)
    return d


def oltar():
    """Novogotický hlavní oltář: menza, predela, pět výklenků se sochami a nad nimi další pětice pod baldachýny."""
    d = Dilo(BARVY)
    b, tm = OLTAR, (84, 60, 38)
    p = .75
    # menza s řezaným čelem
    R = celo(1.05, 3.3)
    pole = unary_union([Oblouk(.33 + .66 * i, .48, p + .16, p + .62, p + .80, 6).tvar() for i in range(5)])
    K.plocha(d, "drevo", R, box(0, p, 3.3, p + .98).difference(pole), 0, b)
    K.boky(d, "drevo", R, pole, 0, .07, b, ven=False)
    K.plocha(d, "zlato", R, pole, .07)
    for s in (True, False):
        K.plocha(d, "drevo", bok(1.65 if s else -1.65, 0, 1.05, s), box(0, p, 1.05, p + .98), 0, b)
    skrin(d, "latka", -.02, 1.12, 3.42, p + .98, p + 1.04)
    K.rovina(d, "latka", [(1.125, -1.0, p + 1.04), (1.125, 1.0, p + 1.04), (1.125, 1.0, p + .74), (1.125, -1.0, p + .74)], ven=(1, 0, 0))
    # tělo oltáře
    W, x = 5.3, -.05
    R, s0 = celo(x, W), W / 2
    skrin(d, "drevo", x - .75, x, W, p, p + 1.55, b)
    K.vytlac(d, "drevo", R, unary_union([K.lalok(.38 + i * .505, p + .55, .19, 4, 45) for i in range(10)]), -.03, .01, tm)
    rimsa(d, "drevo", x - .75, x, W, p + 1.55, [(0, .16), (.12, .14), (.12, .08), (.04, .02), (0, 0)], b)
    # predela: čtyři výklenky se sedícími postavami, uprostřed svatostánek
    z = p + 1.71
    diry = [vyklenek(d, R, s0 + y, z + .14, .82, 1.28, .34, "drevo", b) for y in (-2.02, -1.07, 1.07, 2.02)]
    K.plocha(d, "drevo", R, box(0, z, W, z + 1.62).difference(unary_union(diry)), 0, b)
    for i, y in enumerate((-2.02, -1.07, 1.07, 2.02)):
        postava(d, (x - .14, y, z + .14), (1, 0), 1.02, "drevo", (VINOVA, MODRA, ZELENA, VINOVA)[i], 11 + i)
    skrin(d, "drevo", x - .02, x + .26, .86, p + 1.04, z + 1.35, b)
    T = celo(x + .26, .86)
    dvirka = Oblouk(.43, .46, z - .30, z + .42, z + .70, 7).tvar()
    K.vytlac(d, "zlato", T, dvirka, -.03, .01)
    stitek(d, T, .43, .80, z + .82, z + 1.72, "drevo", b)
    K.fiala(d, (x + .12, 0), .34, z + 1.35, z + 2.05, z + 3.15, material="zlato", krabu=4)
    for y in (-.47, .47):
        K.fiala(d, (x + .16, y), .16, p + 1.04, z + 1.55, z + 2.1, material="drevo", barva=b, krabu=3)
    rimsa(d, "drevo", x - .75, x, W, z + 1.62, [(0, .20), (.16, .18), (.16, .11), (.05, .03), (0, 0)], b)
    # hlavní patro
    z = z + 1.82
    ys = (-2.06, -1.03, 0, 1.03, 2.06)
    vys = [2.55, 2.55, 2.95, 2.55, 2.55]
    diry = [vyklenek(d, R, s0 + y, z + .12, .84, v, .42, "drevo", b) for y, v in zip(ys, vys)]
    horni = z + 3.25
    K.plocha(d, "drevo", R, box(0, z, W, horni).difference(unary_union(diry)), 0, b)
    for i, y in enumerate(ys):
        K.tocene(d, "zlato", (x - .16, y, z + .12), [(.24, 0), (.24, .10), (.18, .16), (.18, .24), (.01, .24)], 8)
        postava(d, (x - .16, y, z + .36), (1, 0), 1.86 if i != 2 else 2.0, "zlato" if i == 2 else "drevo", None if i == 2 else (VINOVA, ZELENA, 0, MODRA, REZBA)[i], 21 + i)
        stitek(d, R, s0 + y, .98, z + vys[i] - .22, z + vys[i] + 1.05, "drevo", b)
    skrin(d, "drevo", x - .55, x, W, horni, horni + .02, b)
    for y in (-2.56, -1.545, -.515, .515, 1.545, 2.56):
        K.fiala(d, (x + .05, y), .17, z, horni + .15, horni + 1.05, material="drevo", barva=b, krabu=4)
    # horní pětice pod baldachýny
    for i, y in enumerate(ys):
        z1 = horni + (.95 if i == 2 else .45 if i in (1, 3) else .15)
        y = y * .93
        skrin(d, "drevo", x - .55, x - .03, .62, horni, z1, b, y)
        postava(d, (x - .26, y, z1), (1, 0), 1.75, "drevo", (MODRA, VINOVA, REZBA, MODRA, VINOVA)[i], 31 + i)
        for k in (-.33, .33):
            K.fiala(d, (x - .12, y + k), .10, z1 - .1, z1 + 2.0, z1 + 2.7, material="drevo", barva=b, krabu=3)
            K.fiala(d, (x - .50, y + k), .10, z1 - .1, z1 + 2.0, z1 + 2.7, material="drevo", barva=b, krabu=3)
        B = Ram((x - .06, y - .36), (x - .06, y + .36))
        stitek(d, B, .36, .66, z1 + 1.92, z1 + 2.62, "drevo", b)
        K.hranol(d, "drevo", K.mnohostran((x - .31, y), .36, 4, 45), z1 + 1.9, z1 + 2.05, b, spodek=True)
        K.fiala(d, (x - .31, y), .26, z1 + 2.0, z1 + 2.75 + (1.0 if i == 2 else .2), z1 + 4.1 + (1.9 if i == 2 else .4), material="drevo", barva=b, krabu=5)
    # postranní křídla s kružbou
    for k in (-1, 1):
        K.fiala(d, (x - .2, k * 2.86), .26, p, horni - .4, horni + .9, material="drevo", barva=b, krabu=5)
        postava(d, (x + .05, k * 2.84, z + .2), (1, 0), 1.35, "drevo", LIPA, 41 + k)
        K.tocene(d, "drevo", (x + .05, k * 2.84, z), [(.02, -.4), (.10, -.2), (.2, 0), (.22, .2), (.01, .2)], 8, b)
    # svícny na menze
    for y in (-1.35, -.95, .95, 1.35):
        _svice(d, (.45, y, p + 1.04), .42)
    return d


def _svice(d, misto, vyska):
    K.tocene(d, "zlato", misto, [(.09, 0), (.08, .03), (.02, .07), (.025, vyska * .5), (.016, vyska * .6), (.05, vyska * .9), (.05, vyska)], 8)
    K.tocene(d, "latka", (misto[0], misto[1], misto[2] + vyska), [(.022, 0), (.022, .30)], 7)
    K.tocene(d, "svetlo", (misto[0], misto[1], misto[2] + vyska + .30), [(.004, 0), (.014, .02), (.010, .05), (.001, .09)], 6)


def krucifix():
    """Trám ve vítězném oblouku se třemi sochami a velkým křížem (tělo je z jednoduchých oblých tvarů)."""
    d = Dilo(BARVY)
    b = (58, 38, 26)
    K.kvadr(d, "drevo", (0, 0, 9.5), (0, 1), (4.7, .34, .26), b, dole=True)
    K.vytlac(d, "drevo", celo(.19, 4.7), unary_union([K.lalok(.35 + i * .5, 9.63, .10, 4, 45) for i in range(9)]), -.02, .01, REZBA)
    for y in (-1.75, 1.75):
        postava(d, (0, y, 9.76), (1, 0), 2.0, "drevo", LIPA, 51 + int(y > 0))
    postava(d, (.05, .62, 9.76), (1, 0), 1.55, "drevo", LIPA, 53)
    K.kvadr(d, "drevo", (-.1, 0, 9.76), (0, 1), (.24, .16, 7.0), b)
    K.kvadr(d, "drevo", (-.1, 0, 15.55), (0, 1), (3.3, .16, .24), b, dole=True)
    for y, z in ((0, 16.85), (1.72, 15.67), (-1.72, 15.67)):
        K.boule(d, "zlato", (-.1, y, z), (.11, .16, .16), 8, 5)
    K.kvadr(d, "latka", (.0, 0, 16.25), (0, 1), (.42, .04, .24))
    kuze = (178, 128, 92)
    K.boule(d, "drevo", (.12, .04, 15.72), (.13, .12, .17), 10, 7, kuze)                      # hlava
    K.boule(d, "drevo", (.09, .05, 15.76), (.145, .135, .15), 10, 6, (62, 40, 28))
    K.boule(d, "drevo", (.10, 0, 15.12), (.15, .23, .42), 12, 8, kuze)
    K.boule(d, "latka", (.10, 0, 14.62), (.17, .22, .19), 12, 6)
    for k in (-1, 1):
        K.trubka(d, "drevo", [(.09, k * .17, 15.38), (.12, k * .75, 15.50), (.02, k * 1.40, 15.67)], .058, 8, kuze)
        K.boule(d, "drevo", (.03, k * 1.45, 15.68), (.05, .08, .05), 7, 5, kuze)
        K.trubka(d, "drevo", [(.10, k * .11, 14.58), (.24, k * .13, 14.08), (.06, k * .04, 13.55)], .082, 8, kuze)
    K.boule(d, "drevo", (.12, 0, 13.45), (.13, .09, .07), 8, 5, kuze)
    for y in (-1.5, 1.5):
        K.trubka(d, "zelezo", [(-.05, y, 9.76), (-.05, y * .72, 19.4)], .012, 5)
    return d


def obetni_stul():
    d, b = Dilo(BARVY), BARVY["zula"]
    skrin(d, "kamen", -.46, .46, 2.7, .90, 1.02, b)
    K.rovina(d, "kamen", [(-.46, -1.35, .90), (-.46, 1.35, .90), (.46, 1.35, .90), (.46, -1.35, .90)], b, ven=(0, 0, -1))
    for y in (-.92, .92):
        skrin(d, "kamen", -.34, .34, .62, 0, .90, b, y, False)
    skrin(d, "kamen", -.10, .10, 1.3, 0, .90, b, 0, False)
    for x in (-.47, .47):
        K.rovina(d, "latka", [(x, -.55, 1.026), (x, .55, 1.026), (x, .55, .62), (x, -.55, .62)], ven=(np.sign(x), 0, 0))
    skrin(d, "latka", -.47, .47, 1.1, 1.02, 1.027)
    for y in (-1.15, 1.15):
        _svice(d, (0, y, 1.02), .22)
    return d


def ambon():
    d, b = Dilo(BARVY), BARVY["zula"]
    skrin(d, "kamen", -.20, .20, .62, 0, 1.02, b, 0, False)
    K.rovina(d, "kamen", [(-.34, -.42, 1.24), (-.34, .42, 1.24), (.34, .42, 1.02), (.34, -.42, 1.02)], b, tloustka=.05, ven=(0, 0, 1))
    K.rovina(d, "latka", [(-.22, -.26, 1.21), (-.22, .26, 1.21), (.22, .26, 1.07), (.22, -.26, 1.07)], ven=(0, 0, 1))
    return d


def krtitelnice():
    """Gotická cínová křtitelnice na třech nohou."""
    d = Dilo(BARVY)
    K.tocene(d, "cin", (0, 0, 0), [(.40, .30), (.43, .34), (.40, .40), (.42, .62), (.46, .84), (.50, .90), (.50, .95), (.44, .96)], 24)
    K.tocene(d, "cin", (0, 0, 0), [(.48, .95), (.46, 1.02), (.34, 1.10), (.12, 1.18), (.05, 1.24), (.07, 1.30), (.01, 1.36)], 24)
    K.tocene(d, "cin", (0, 0, 0), [(.01, .30), (.40, .30)][::-1], 24)
    for w in np.radians((0, 120, 240)):
        c, s = np.cos(w), np.sin(w)
        K.trubka(d, "cin", [(c * .36, s * .36, .42), (c * .46, s * .46, .22), (c * .40, s * .40, .06), (c * .50, s * .50, .0)], .045, 7)
    for w in np.radians(np.arange(12) * 30):
        K.boule(d, "cin", (.43 * np.cos(w), .43 * np.sin(w), .60), (.035, .035, .12), 6, 4)
    return d


def svicen():
    d = Dilo(BARVY)
    K.tocene(d, "zlato", (0, 0, 0), [(.20, 0), (.20, .03), (.09, .10), (.04, .18), (.05, .45), (.03, .55), (.035, .95), (.09, 1.08), (.09, 1.12), (.01, 1.12)], 10)
    K.tocene(d, "latka", (0, 0, 1.12), [(.038, 0), (.038, .75)], 8)
    K.tocene(d, "svetlo", (0, 0, 1.87), [(.005, 0), (.02, .03), (.014, .07), (.001, .12)], 6)
    return d


def zidle():
    d, b = Dilo(BARVY), (84, 46, 28)
    for x, y, v in ((.2, -.2, .43), (.2, .2, .43), (-.2, -.2, 1.12), (-.2, .2, 1.12)):
        K.kvadr(d, "drevo", (x, y, 0), (1, 0), (.05, .05, v), b)
    K.kvadr(d, "koberec", (0, 0, .43), (1, 0), (.46, .46, .06))
    K.kvadr(d, "drevo", (-.2, 0, .62), (0, 1), (.36, .03, .44), b, dole=True)
    return d


# ---------------------------------------------------------------- loď

SLOUP_R = .95


def kazatelna():
    """Kazatelna u sloupu: kamenný koš, schodiště kolem sloupu a vysoká novogotická stříška. Počátek je v ose sloupu, koš míří k východu."""
    d = Dilo(BARVY)
    kam, tes = (120, 116, 102), (128, 90, 54)
    c = np.array([1.42, 0.0])
    r = .80
    osm = lambda r, k=22.5: K.mnohostran(c, r, 8, k)                                  # noqa: E731
    # noha a spodek koše
    K.tocene(d, "kamen", (*c, 0), [(.62, 0), (.62, .22), (.46, .32), (.30, .46), (.27, 1.05), (.34, 1.16), (.30, 1.26), (.46, 1.55), (.74, 1.86), (.86, 1.96), (.86, 2.04)], 16, kam)
    pud = osm(r)
    K.hranol(d, "kamen", pud, 2.0, 3.12, kam)
    for a, b in zip(pud, np.roll(pud, -1, 0)):
        R = Ram(a, b)
        w = R.delka
        if R.n[0] < -.8:
            continue
        t = unary_union([K.dil_okna(w * (.28 + .44 * i), w * .34, 2.18, 2.72) for i in (0, 1)])
        K.vytlac(d, "kamen", R, box(.03, 2.10, w - .03, 3.0).difference(t), -.05, .01, kam)
        K.fiala(d, a, .10, 1.95, 2.86, 3.10, material="kamen", barva=kam, krabu=2)
    K.tahni(d, "kamen", np.asarray(pud), 3.12, [(0, .16), (.10, .15), (.13, .09), (.06, .02), (0, 0)], True, kam)
    K.hranol(d, "koberec", osm(r + .08), 3.26, 3.32)
    # dřík zády ke sloupu
    K.kvadr(d, "drevo", (.96, 0, 3.1), (0, 1), (.9, .10, 2.3), tes)
    # stříška: osm štítů, nad nimi otevřené patro se sochou a dlouhá špička
    z = 5.3
    ven, nit = np.asarray(osm(1.02)), np.asarray(osm(.74))
    K.hranol(d, "drevo", osm(.98), z, z + .30, tes, spodek=True)
    K.tahni(d, "drevo", ven, z + .28, [(0, .14), (.09, .12), (.09, .06), (.02, 0)], True, tes)
    for i, (a, b) in enumerate(zip(ven, np.roll(ven, -1, 0))):
        R = Ram(a, b)
        w = R.delka
        krajka = box(0, z - .22, w, z + .02).difference(unary_union([K.lalok(w * (.17 + .33 * j), z - .20, .11, 3) for j in range(3)]))
        K.vytlac(d, "drevo", R, krajka, 0, .06, tes)
        K.plocha(d, "drevo", R, krajka, .06, tes, rub=True)
        stitek(d, R, w / 2, w * 1.02, z + .42, z + 2.15, "drevo", tes)
        K.fiala(d, a, .14, z + .2, z + 1.55, z + 2.6, material="drevo", barva=tes, krabu=5)
    for a, b in zip(nit, np.roll(nit, -1, 0)):
        R = Ram(a, b)
        w = R.delka
        o = K.dil_okna(w / 2, w * .62, z + .55, z + 2.5)
        K.vytlac(d, "drevo", R, box(0, z + .40, w, z + 3.1).difference(o), 0, .08, tes)
        K.plocha(d, "tma", R, o, .09)
        stitek(d, R, w / 2, w, z + 2.9, z + 4.0, "drevo", tes)
        K.fiala(d, a * .96 + c * .04, .12, z + 2.4, z + 3.7, z + 4.7, material="drevo", barva=tes, krabu=5)
    K.hranol(d, "drevo", osm(.72), z + 3.0, z + 3.12, tes)
    postava(d, (*c, z + 3.5), (1, 0), 1.7, "drevo", LIPA, 61)
    K.hranol(d, "drevo", osm(.34), z + 3.1, z + 3.5, tes)
    for w in np.radians(np.arange(6) * 60 + 30):
        p = c + .50 * np.array([np.cos(w), np.sin(w)])
        K.trubka(d, "drevo", [(*p, z + 3.1), (*p, z + 5.6)], .035, 6, tes)
        K.fiala(d, p, .10, z + 5.3, z + 6.2, z + 7.0, material="drevo", barva=tes, krabu=4)
    K.hranol(d, "drevo", K.mnohostran(c, .56, 6, 0), z + 5.45, z + 5.75, tes, spodek=True)
    K.fiala(d, c, .46, z + 5.7, z + 7.2, z + 9.6, material="drevo", barva=tes, krabu=9)
    # schodiště kolem sloupu
    n, od, do = 11, 28.0, 186.0
    for i in range(n):
        w = np.radians(np.linspace(do, od, n + 1))[i:i + 2][::-1]
        v = 2.0 * (i + 1) / n
        q = np.linspace(w[0], w[1], 3)
        p = [(1.72 * np.cos(a), 1.72 * np.sin(a)) for a in q] + [(.93 * np.cos(a), .93 * np.sin(a)) for a in q[::-1]]
        K.hranol(d, "kamen", p, max(0, v - .42), v, kam, spodek=True)
    a = np.radians(np.linspace(do - 3, od, 25))
    dole = np.linspace(0, 1.85, 25)
    for rr, ot in ((1.74, True), (1.66, False)):
        K.plast(d, "kamen", [np.column_stack([rr * np.cos(a), rr * np.sin(a), np.maximum(dole - .30, 0)]), np.column_stack([rr * np.cos(a), rr * np.sin(a), dole + 1.05])], kam, obrat=ot)
    K.trubka(d, "kamen", np.column_stack([1.70 * np.cos(a), 1.70 * np.sin(a), dole + 1.08]), .075, 8, kam)
    return d


def _bocnice(d, y, sm, x0=-.50, v=1.08, prvni=False):
    """Řezaná bočnice lavice: vysoká u opěradla, vpředu nižší, s akantovými závity."""
    b, sv = (56, 32, 22), (80, 48, 31)
    obrys = Polygon([(0, 0), (.92, 0), (.92, .16), (.84, .26), (.80, .44), (.86, .60), (.82, .74), (.66, .82), (.50, .86), (.40, .96), (.32, 1.06), (.16, v), (.03, 1.02), (0, .86), (.05, .66), (.03, .40)]).buffer(.02).buffer(-.02)
    ram = Ram((x0, y), (x0 + .92, y)) if sm < 0 else Ram((x0 + .92, y), (x0, y))
    t = obrys if sm < 0 else affinity.scale(obrys, -1, 1, origin=(.46, 0))
    K.vytlac(d, "drevo", ram, t, 0, .07, b)
    zada = Ram(ram.bod(.92, 0, .07)[:2], ram.bod(0, 0, .07)[:2])
    K.plocha(d, "drevo", zada, affinity.scale(t, -1, 1, origin=(.46, 0)), 0, b)
    f = (lambda x: x) if sm < 0 else (lambda x: .92 - x)
    k = 1 if sm < 0 else -1
    lem = t.buffer(-.02).difference(t.buffer(-.055))
    K.vytlac(d, "drevo", ram, lem.simplify(.005), -.018, .0, sv)
    for x, z, r, natoc, sm2 in ((.23, .74, .17, 250, 1), (.56, .55, .16, 60, -1), (.27, .34, .16, 80, 1), (.62, .22, .13, 240, -1)):
        K.trubka(d, "drevo", zavit(ram, f(x), z, r, natoc if k > 0 else 180 - natoc, sm2 * k), .024, 5, sv)
        b3 = ram.bod(f(x), z, -.03)
        K.boule(d, "drevo", b3, (.045, .045, .045), 6, 4, sv)
    listy = [K.mechyr(f(x), z, .035, .15, u if k > 0 else 180 - u) for x, z, u in ((.42, .70, 20), (.40, .47, 200), (.45, .30, 340), (.42, .10, 160), (.12, .55, 100), (.74, .40, 80))]
    K.vytlac(d, "drevo", ram, unary_union(listy).intersection(t.buffer(-.05)).simplify(.006), -.03, .0, sv)


def lavice(delka=2.6):
    d, b = Dilo(BARVY), (74, 43, 28)
    h = delka / 2
    skrin(d, "drevo", -.48, .42, delka, 0, .06, (58, 36, 25))                                      # řady jsou po 95 cm, lavice proto smí být hluboká nejvýš 93
    for sm in (-1, 1):
        _bocnice(d, sm * (h - (0 if sm < 0 else 0)), sm)
    v = delka - .14
    K.kvadr(d, "drevo", (-.10, 0, .42), (0, 1), (v, .40, .045), b, dole=True)                      # sedák
    K.kvadr(d, "drevo", (.06, 0, .06), (0, 1), (v, .03, .36), b)
    for zz, x in ((.50, -.335), (.74, -.375)):                                                    # opěradlo ze dvou prken
        K.rovina(d, "drevo", [(x + .02, -v / 2, zz), (x + .02, v / 2, zz), (x - .02, v / 2, zz + .22), (x - .02, -v / 2, zz + .22)], b, tloustka=.03, ven=(1, 0, .1))
    K.kvadr(d, "drevo", (-.42, 0, .96), (0, 1), (v, .17, .035), b, dole=True)                      # pultík pro řadu za ní
    K.kvadr(d, "drevo", (-.425, 0, .06), (0, 1), (v, .025, .90), b)
    K.kvadr(d, "drevo", (-.36, 0, .97), (0, 1), (v, .05, .07), (62, 36, 24), dole=True)
    K.kvadr(d, "drevo", (.33, 0, .06), (0, 1), (v, .16, .10), (62, 36, 24))                         # klekátko
    return d


def predsadka(delka=2.6):
    """Řezaná deska před první řadou lavic."""
    d, b, sv = Dilo(BARVY), (52, 30, 21), (78, 46, 30)
    skrin(d, "drevo", -.05, .02, delka, 0, 1.0, b)
    K.kvadr(d, "drevo", (-.06, 0, 1.0), (0, 1), (delka + .06, .26, .05), b, dole=True)
    K.kvadr(d, "drevo", (.035, 0, 0), (0, 1), (delka, .05, .07), b)                                # sokl a nohy, aby sama stála
    for y in (-delka / 2 + .25, 0, delka / 2 - .25):
        K.kvadr(d, "drevo", (-.13, y, 0), (0, 1), (.05, .16, .55), b)
    for x, R in ((.02, celo(.02, delka)), (-.05, Ram((-.05, delka / 2), (-.05, -delka / 2)))):
        poli = max(int(round(delka / 1.0)), 1)
        w = delka / poli
        for i in range(poli):
            p = box(i * w + .06, .12, (i + 1) * w - .06, .88)
            K.vytlac(d, "drevo", R, p.difference(p.buffer(-.06, join_style=2)), -.03, 0, sv)
            s = (i + .5) * w
            for k in (-1, 1):
                for j in (-1, 1):
                    K.trubka(d, "drevo", zavit(R, s + k * w * .21, .5 + j * .15, .135, 90 - 90 * k - 60 * j * k + (0 if k > 0 else 0), -j * k, 1.5), .022, 5, sv)
            z = [K.mechyr(s + k * w * .07, .5 + j * .05, .035, .16, 90 - 90 * k + 55 * j * k) for k in (-1, 1) for j in (-1, 1)] + [K.lalok(s, .5, .085, 6), K.mechyr(s, .62, .04, .17, 90), K.mechyr(s, .38, .04, .17, 270)]
            K.vytlac(d, "drevo", R, unary_union(z).intersection(p.buffer(-.07)).simplify(.006), -.045, 0, sv)
    return d


def lustr():
    """Moderní svítidlo: dvě zkřížená ramena s bílými skleněnými krychlemi, zavěšené na tyči z klenby."""
    d = Dilo(BARVY)
    z, kov = 4.25, (62, 54, 46)
    K.kvadr(d, "zelezo", (0, 0, z), (1, 0), (1.9, .05, .05), kov, dole=True)
    K.kvadr(d, "zelezo", (0, 0, z), (0, 1), (1.9, .05, .05), kov, dole=True)
    K.kvadr(d, "zelezo", (0, 0, z - .22), (1, 0), (.05, .05, .62), kov, dole=True)
    for w in np.radians(np.arange(4) * 90):
        c, s = np.cos(w), np.sin(w)
        for r, zz in ((.93, .04), (.62, -.17), (.36, .04)):
            K.kvadr(d, "svetlo", (c * r, s * r, z + zz), (1, 0), (.17, .17, .17), dole=True)
    K.trubka(d, "zelezo", [(0, 0, z + .4), (0, 0, 18.6)], .012, 5, kov)
    K.tocene(d, "zelezo", (0, 0, z + .85), [(.02, -.12), (.15, 0), (.16, .02), (.05, .10), (.012, .12)], 10, kov)
    return d


def svetec(barva, seminko):
    """Socha na dřevěném podstavci u sloupu."""
    d = Dilo(BARVY)
    b = (54, 34, 24)
    K.hranol(d, "drevo", K.mnohostran((0, 0), .42, 8, 22.5), 0, .16, b)
    K.hranol(d, "drevo", K.mnohostran((0, 0), .32, 8, 22.5), .16, 1.0, b, vrch=False)
    K.tahni(d, "drevo", np.asarray(K.mnohostran((0, 0), .32, 8, 22.5)), 1.0, [(0, .14), (.10, .13), (.10, .07), (.03, 0)], True, b)
    K.hranol(d, "drevo", K.mnohostran((0, 0), .34, 8, 22.5), 1.1, 1.14, b)
    postava(d, (0, 0, 1.14), (1, 0), 1.85, "drevo", barva, seminko)
    t = np.linspace(0, 2 * np.pi, 25)                                                             # svatozář za hlavou
    for r in (.17, .20):
        K.trubka(d, "zlato", np.column_stack([np.full(25, -.13), .02 + r * np.cos(t), 2.88 + r * np.sin(t)]), .009, 6)
    for a in np.radians(np.arange(12) * 30):
        K.trubka(d, "zlato", [(-.13, .02 + q * np.cos(a), 2.88 + q * np.sin(a)) for q in (.19, .26)], .006, 5)
    return d


def bocni_oltar():
    """Barokní boční oltář: točené sloupy, obraz, rozeklaný štít a zlatá svatozář."""
    d = Dilo(BARVY)
    b, tm = (76, 44, 30), (58, 34, 24)
    skrin(d, "kamen", -.55, 1.15, 3.1, 0, .16, (140, 126, 108))
    skrin(d, "drevo", -.1, .72, 2.1, .16, 1.10, b)
    skrin(d, "latka", -.1, .78, 2.2, 1.10, 1.15)
    R = celo(.72, 2.1)
    K.vytlac(d, "zlato", R, unary_union([K.lalok(1.05, .62, .22, 6), K.mechyr(.55, .62, .08, .4, 180), K.mechyr(1.55, .62, .08, .4, 0)]), -.03, .01)
    skrin(d, "drevo", -.55, -.05, 2.9, .16, 1.75, tm)
    rimsa(d, "drevo", -.55, -.05, 2.9, 1.75, [(0, .12), (.10, .10), (.10, .05), (0, 0)], b)
    Z = celo(-.25, 2.9)
    o = Oblouk(1.45, 1.25, 1.98, 3.75, 4.25, 8)
    skrin(d, "drevo", -.55, -.25, 2.9, 1.87, 4.55, tm)
    K.vytlac(d, "zlato", Z, o.tvar(-.10).difference(o.tvar()), -.09, .01)
    # tmavé pozadí a před ním malovaná socha se svatozáří z paprsků
    K.plocha(d, "drevo", Z, o.tvar(), -.02, (40, 32, 28))
    for w in np.radians(np.arange(24) * 15):
        K.trubka(d, "zlato", [(-.225, q * np.cos(w), 3.42 + q * np.sin(w)) for q in (.24, .52 if int(np.degrees(w) / 15 + .5) % 2 else .42)], .010, 5)
    postava(d, (-.02, 0, 1.90), (1, 0), 1.72, "drevo", MODRA, 81, vous=False)
    for y in (-1.18, -.86, .86, 1.18):                                                          # točené sloupy
        t = np.linspace(0, 1, 34)
        a = t * 5 * 2 * np.pi
        z = 1.95 + t * 2.15
        K.trubka(d, "drevo", np.column_stack([-.06 + .03 * np.cos(a), y + .03 * np.sin(a), z]), .085, 8, (90, 52, 34))
        K.trubka(d, "zlato", np.column_stack([-.06 + .085 * np.cos(a + 2), y + .085 * np.sin(a + 2), z]), .016, 5)
        K.tocene(d, "zlato", (-.06, y, 4.08), [(.08, 0), (.10, .06), (.14, .20), (.16, .24)], 10)
        K.tocene(d, "drevo", (-.06, y, 1.87), [(.14, 0), (.14, .05), (.10, .10)], 10, tm)
    skrin(d, "drevo", -.55, .10, 2.95, 4.32, 4.62, b)
    rimsa(d, "drevo", -.55, .10, 2.95, 4.62, [(0, .18), (.18, .16), (.18, .10), (.06, .03), (0, 0)], b)
    for k in (-1, 1):                                                                         # rozeklaný štít
        t = np.linspace(0, np.pi * .62, 12)
        K.trubka(d, "drevo", np.column_stack([np.full(12, -.2), k * (1.45 - .75 * np.sin(t) * .95), 4.80 + .75 * (1 - np.cos(t))]), .10, 8, b)
        K.boule(d, "zlato", (-.18, k * .72, 5.9), (.13, .13, .13), 9, 6)
        postava(d, (-.1, k * 1.30, 4.80), (1, 0), .95, "zlato", None, 71 + k)
    K.tocene(d, "zlato", (-.2, 0, 5.75), [(.14, -.06), (.30, -.06), (.32, 0), (.30, .06), (.14, .06)], 16, osa=(1, 0, 0))
    for w in np.radians(np.arange(16) * 22.5):
        c, s = np.cos(w), np.sin(w)
        l_ = .85 if int(np.degrees(w) / 22.5 + .5) % 2 else .62
        K.rovina(d, "zlato", [(-.2, .24 * c - .05 * s, 5.75 + .24 * s + .05 * c), (-.2, .24 * c + .05 * s, 5.75 + .24 * s - .05 * c), (-.2, l_ * c, 5.75 + l_ * s)], ven=(1, 0, 0))
    K.boule(d, "latka", (-.16, 0, 5.75), (.08, .20, .20), 12, 8)
    for y in (-.75, .75):
        _svice(d, (.35, y, 1.15), .35)
    return d


def zpovednice():
    d, b, tm, sv = Dilo(BARVY), (74, 43, 28), (54, 32, 22), (92, 56, 36)
    W = 2.5
    R = celo(.42, W)
    otvory = [box(.90, .18, 1.60, 2.05)]
    strany = [box(.14, .18, .74, 2.05), box(1.76, .18, 2.36, 2.05)]
    K.plocha(d, "drevo", R, box(0, 0, W, 2.25).difference(unary_union(otvory + strany)), 0, b)
    for t in otvory + strany:
        K.boky(d, "drevo", R, t, 0, .06, b, ven=False)
    K.plocha(d, "koberec", R, unary_union(strany), .06, (84, 24, 34))
    K.plocha(d, "drevo", R, box(.90, .18, 1.60, .95), .05, tm)
    K.plocha(d, "koberec", R, box(.90, .95, 1.60, 2.05), .07, (62, 22, 30))
    for t in strany:                                                                          # závěsy ve skladech
        for i in range(6):
            x = t.bounds[0] + .05 + i * .10
            K.trubka(d, "koberec", [(.42 - .05, x - W / 2, .22), (.42 - .05, x - W / 2, 2.05)], .035, 6, (96, 28, 38))
    for y, s in ((W / 2, True), (-W / 2, False)):
        K.plocha(d, "drevo", bok(y, -.42, .42, s), box(0, 0, .84, 2.25), 0, b)
    rimsa(d, "drevo", -.42, .42, W, 2.25, [(0, .16), (.14, .14), (.14, .08), (.04, 0)], b)
    skrin(d, "drevo", -.42, .42, W, 2.35, 2.41, b)
    K.vytlac(d, "drevo", R, unary_union([K.mechyr(1.25 + k * .22, 2.50, .11, .55, 90 - k * 78) for k in (-1, 1)] + [K.lalok(1.25, 2.62, .20, 5)]), -.02, .06, sv)
    for x in (.05, .80, 1.68, 2.43):
        K.vytlac(d, "drevo", R, box(x - .04, .1, x + .04, 2.2), -.035, 0, sv)
    return d


def zastaveni(seminko):
    """Obraz křížové cesty v novogotickém rámu."""
    d = Dilo(BARVY)
    r = np.random.default_rng(seminko)
    R = celo(.03, 1.0, 1.45)
    o = Oblouk(.5, .74, .10, .92, 1.25, 7)
    K.vytlac(d, "drevo", R, unary_union([box(.05, .0, .95, 1.0), Polygon([(.05, 1.0), (.95, 1.0), (.5, 1.62)])]).difference(o.tvar()), -.05, .03, REZBA)
    K.boky(d, "zlato", R, o.tvar(), -.05, .0, ven=False)
    K.plocha(d, "drevo", R, o.tvar(), .0, (126, 104, 74))
    for i in range(4):
        x, w = .26 + i * .15 + r.uniform(-.03, .03), r.uniform(.10, .15)
        v = r.uniform(.42, .66)
        K.vytlac(d, "drevo", R, Polygon([(x - w, .12), (x + w, .12), (x + w * .45, v), (x - w * .45, v)]).intersection(o.tvar()), -.02 - .004 * i, .0, ((104, 52, 46), (62, 70, 92), (140, 122, 94), (78, 84, 64))[r.integers(4)])
        K.vytlac(d, "drevo", R, K.lalok(x, v + .06, .055, 8), -.025 - .004 * i, .0, (196, 150, 116))
    kriz = affinity.rotate(unary_union([box(.47, .3, .53, 1.12), box(.28, .84, .72, .90)]), r.uniform(-28, 28), origin=(.5, .6))
    K.vytlac(d, "drevo", R, kriz.intersection(o.tvar()), -.045, .0, (70, 44, 28))
    K.kytka(d, "drevo", (.05, 0, 3.05), .05, .2, REZBA)
    return d


def varhany():
    """Varhanní skříň na kruchtě: tři věže cínových píšťal v novogotickém dubovém průčelí."""
    d = Dilo(BARVY)
    b, tm = (84, 50, 32), (60, 36, 25)
    W, H1 = 1.5, 1.7
    skrin(d, "drevo", -.9, 0, W, 0, H1, tm)
    R = celo(0, W)
    K.vytlac(d, "drevo", R, unary_union([box(.06 + .48 * i, .15, .48 + .48 * i, 1.5).difference(Oblouk(.27 + .48 * i, .28, .3, 1.05, 1.32, 6).tvar()) for i in range(3)]), -.04, .01, b)
    rimsa(d, "drevo", -.9, 0, W, H1, [(0, .18), (.14, .16), (.14, .09), (.04, 0)], b)
    v0 = H1 + .18
    skrin(d, "tma", -.9, -.30, W - .04, v0, v0 + 4.7)
    for y, s in ((W / 2, True), (-W / 2, False)):
        K.plocha(d, "drevo", bok(y, -.9, 0, s), box(0, v0, .9, v0 + 4.9), 0, b)
    for i in range(4):
        K.fiala(d, (-.05, -W / 2 + W * i / 3), .11, v0, v0 + 5.4, v0 + 6.5, material="drevo", barva=b, krabu=5)
    for j in range(3):                                                                       # píšťaly: v každém poli pět, prostřední nejvyšší
        y0 = -W / 2 + W * (j + .5) / 3
        for i in range(5):
            y = y0 + (i - 2) * .082
            v = 4.1 - abs(i - 2) * .42 - (0 if j != 1 else -.25)
            x = -.10 - abs(i - 2) * .025
            K.tocene(d, "cin", (x, y, v0 + .05), [(.012, 0), (.038, .42), (.038, v)], 9)
            K.rovina(d, "tma", [(x + .0395, y - .018, v0 + .50), (x + .0395, y + .018, v0 + .50), (x + .0395, y + .018, v0 + .54), (x + .0395, y - .018, v0 + .54)], ven=(1, 0, 0))
        S = Ram((-.02, y0 - W / 6 + .03), (-.02, y0 + W / 6 - .03))
        w = S.delka
        hrot = Polygon([(0, v0 + 5.0), (0, v0 + 3.75), (w * .22, v0 + 4.15), (w / 2, v0 + 4.62 + (.2 if j == 1 else 0)), (w * .78, v0 + 4.15), (w, v0 + 3.75), (w, v0 + 5.0)])
        K.vytlac(d, "drevo", S, hrot, -.03, .05, b)
        K.plocha(d, "drevo", S, hrot, .05, b, rub=True)
        stitek(d, S, w / 2, w, v0 + 4.9, v0 + 5.9, "drevo", b)
    skrin(d, "drevo", -.9, 0, W, v0 + 4.9, v0 + 5.0, b)
    return d


def hraci_stul():
    d, b = Dilo(BARVY), (84, 50, 32)
    skrin(d, "drevo", -.45, .25, 1.7, 0, 1.15, b)
    skrin(d, "drevo", .25, .62, 1.3, .68, .78, b)
    for i in range(3):
        K.kvadr(d, "latka", (.42 - i * .10, 0, .80 + i * .07), (0, 1), (1.05, .11, .025))
    skrin(d, "drevo", 1.0, 1.35, 1.3, .42, .50, b)
    for y in (-.6, .6):
        skrin(d, "drevo", 1.0, 1.35, .06, 0, .42, b, y)
    return d


def mriz(sirka=1.42):
    """Díl kované mříže s hroty."""
    d = Dilo(BARVY)
    b = (58, 56, 54)
    w = sirka / 2
    for z in (.12, 1.02, 2.02):
        K.kvadr(d, "zelezo", (0, 0, z), (0, 1), (sirka, .035, .03), b, dole=True)
    n = int(round(sirka / .145))
    for i in range(n + 1):
        y = -w + sirka * i / n
        K.kvadr(d, "zelezo", (0, y, .04), (1, 0), (.02, .02, 2.42 if i % 2 else 2.1), b)
        if i % 2:
            K.tocene(d, "zelezo", (0, y, 2.44), [(.010, 0), (.028, .05), (.018, .10), (.002, .26)], 6, b)
            for k in (-1, 1):
                K.trubka(d, "zelezo", [(0, y, 2.06), (0, y + k * .035, 2.26), (0, y + k * .085, 2.40)], .008, 4, b)
        elif i < n:
            K.trubka(d, "zelezo", [(0, y + (sirka / n) * (1 - np.cos(t)), 2.02 + .16 * np.sin(t)) for t in np.linspace(0, np.pi, 7)], .008, 4, b)
    return d


def svicky():
    """Stojan se zapálenými svíčkami u jižního vchodu."""
    d = Dilo(BARVY)
    for y in (-.55, .55):
        K.kvadr(d, "zelezo", (0, y, 0), (1, 0), (.42, .04, .04))
        K.kvadr(d, "zelezo", (-.15, y, 0), (1, 0), (.04, .04, 1.1))
    r = np.random.default_rng(9)
    for i in range(3):
        K.kvadr(d, "zelezo", (.12 - i * .15, 0, .78 + i * .14), (0, 1), (1.2, .13, .02), dole=True)
        for j in range(9):
            if r.random() < .8:
                K.tocene(d, "koberec", (.12 - i * .15, -.52 + j * .13, .80 + i * .14), [(.030, 0), (.034, .07)], 8, (176, 26, 22))
                K.tocene(d, "svetlo", (.12 - i * .15, -.52 + j * .13, .86 + i * .14), [(.006, 0), (.013, .02), (.008, .045), (.001, .07)], 5)
    return d


def stolek():
    d = Dilo(BARVY)
    for x, y in ((-.24, -.5), (.24, -.5), (-.24, .5), (.24, .5)):
        K.kvadr(d, "drevo", (x, y, 0), (1, 0), (.06, .06, .76), (72, 36, 24))
    K.kvadr(d, "drevo", (0, 0, .72), (0, 1), (1.2, .62, .06), (84, 42, 27), dole=True)
    r = np.random.default_rng(3)
    for i in range(7):
        u = r.uniform(-.2, .2)
        K.kvadr(d, "latka", (r.uniform(-.15, .15), -.45 + i * .15, .78), (np.sin(u), np.cos(u)), (.13, .20, .008 + .02 * r.random()), ((226, 222, 212), (150, 176, 206), (206, 128, 96))[r.integers(3)])
    return d


# ---------------------------------------------------------------- co kde stojí

KUSY = dict(oltar_stupne=oltar_stupne, oltar=oltar, krucifix=krucifix, obetni_stul=obetni_stul, ambon=ambon, krtitelnice=krtitelnice, svicen=svicen, zidle=zidle, kazatelna=kazatelna, lavice=lavice, lavice_kratka=lambda: lavice(1.8), predsadka=predsadka, lustr=lustr,
            svetec_1=lambda: svetec(VINOVA, 81), svetec_2=lambda: svetec(MODRA, 82), svetec_3=lambda: svetec(SEDA, 83), bocni_oltar=bocni_oltar, zpovednice=zpovednice,
            zastaveni_1=lambda: zastaveni(1), zastaveni_2=lambda: zastaveni(2), zastaveni_3=lambda: zastaveni(4), varhany=varhany, hraci_stul=hraci_stul, mriz=mriz, svicky=svicky, stolek=stolek)
# neprůchozí obrysy kusů: (x0, y0, x1, y1, výška). Co tu není, na to se nenaráží (visí nebo je u stropu)
OBRYSY = dict(oltar=[(-1.0, -2.9, .1, 2.9, 9.0), (-.1, -1.7, 1.12, 1.7, 1.8)], oltar_stupne=[(-1.0, -3.15 + .25 * i, 3.05 - .36 * i, 3.15 - .25 * i, .15 * (i + 1)) for i in range(5)], obetni_stul=[(-.47, -1.35, .47, 1.35, 1.02)], ambon=[(-.36, -.42, .34, .42, 1.2)],
              krtitelnice=[(-.5, -.5, .53, .5, 1.3)], svicen=[(-.2, -.2, .2, .2, 1.8)], zidle=[(-.24, -.24, .24, .24, 1.0)], kazatelna=[(.75, -.87, 2.29, .87, 3.3), (-1.78, 0, 1.35, 1.1, 3.0), (-1.1, 1.1, 1.1, 1.78, 3.0)], lavice=[(-.51, -1.37, .42, 1.37, 1.0)], lavice_kratka=[(-.51, -.97, .42, .97, 1.0)],
              predsadka=[(-.21, -1.33, .08, 1.33, 1.05)], svetec_1=[(-.4, -.47, .4, .47, 2.9)], svetec_2=[(-.4, -.47, .4, .47, 2.9)], svetec_3=[(-.4, -.47, .4, .47, 2.9)], bocni_oltar=[(-.6, -1.66, .78, 1.66, 5.0), (.78, -1.55, 1.15, 1.55, .16)],
              zpovednice=[(-.42, -1.39, .56, 1.39, 2.4)], hraci_stul=[(-.45, -.85, .62, .85, 1.1), (.62, -.6, 1.35, .6, .6)], varhany=[(-.9, -.75, .05, .75, 7.0)], mriz=[(-.03, -.71, .03, .71, 2.5)], svicky=[(-.25, -.6, .24, .6, 1.2)], stolek=[(-.31, -.6, .31, .6, .78)])
KE_STAVBE = "oltar_stupne",               # tyhle kusy patří k hrubému tvaru stavby, ostatní mají vlastní a ve hře se rozbíjejí
UPEVNENE = "oltar", "kazatelna", "bocni_oltar", "varhany"          # přizděné kusy smí zasahovat do zdi, ostatní ne
RADY = np.arange(-10.45, 8.6, .95)          # řady lavic v hlavní lodi
BLOKY = 1.92, -3.04                         # středy lavic severně a jižně od uličky


def mista():
    """[(kus, x, y, výška nad podlahou lodi, otočení proti směru hodin)]"""
    import katedrala_vnitrek as N
    P, osa = N.PRESBYTAR_Z, N.OSA
    m = [("oltar_stupne", 26.55, -.70, P, 180), ("oltar", 26.55, -.70, P, 180), ("krucifix", 13.1, osa, 0, 180), ("obetni_stul", 12.55, osa, P, 180), ("ambon", 11.9, 2.15, P, 200), ("krtitelnice", 16.6, -2.9, P, 0), ("svicen", 14.7, 1.3, P, 0), ("svicen", 14.7, -2.4, P, 0)]
    m += [("zidle", 17.0 + i * .75, 3.35, P, -90) for i in range(3)]
    m += [("kazatelna", N.SLOUPY_X[2], N.SEVER, 0, -50)]
    # lavice: dva bloky v hlavní lodi, kratší v lodích bočních
    for i, x in enumerate(RADY):
        for y in BLOKY:
            if y > 0 and x > 5.0:                                # u kazatelny a jejího schodiště lavice nejsou
                continue
            if any(abs(x - .045 - sx) < .93 and (y < 0 or sx < 0) for sx in N.SLOUPY_X[1:]):          # u sloupu stojí socha, lavice k ní nedosáhne
                m.append(("lavice_kratka", float(x), y + (.4 if y < 0 else -.4), 0, 0))
            else:
                m.append(("lavice", float(x), y, 0, 0))
    m += [("predsadka", float(RADY[-1]) + .86, BLOKY[1], 0, 0), ("predsadka", 4.75 + .66, BLOKY[0], 0, 0), ("predsadka", float(RADY[0]) - .76, BLOKY[0], 0, 180), ("predsadka", float(RADY[0]) - .76, BLOKY[1], 0, 180)]
    m += [("lavice_kratka", float(x), y, 0, 0) for x in np.arange(-.2, 6.0, .95) for y in (8.1, -9.1)]
    # lustry: v hlavní lodi u každého sloupu, v bočních uprostřed polí
    m += [("lustr", x + .1, y, 0, 0) for x in N.SLOUPY_X for y in (3.15, -4.25)]
    m += [("lustr", x, y, 0, 0) for x in (-6.6, 2.0) for y in (8.2, -9.2)] + [("lustr", -15.3, 8.2, 0, 0), ("lustr", 9.4, 8.2, 0, 0), ("lustr", 9.4, -9.2, 0, 0)]
    r = SLOUP_R + .13 + .42                                        # socha se sloupu nedotýká, jinak by ji od něj fyzika odstrčila
    m += [("svetec_1", N.SLOUPY_X[0] - r, N.SEVER, 0, 180), ("svetec_2", N.SLOUPY_X[0] - r, N.JIH, 0, 180), ("svetec_3", N.SLOUPY_X[1], N.SEVER - r, 0, -90), ("svetec_1", N.SLOUPY_X[1], N.JIH + r, 0, 90),
          ("svetec_2", N.SLOUPY_X[2], N.JIH + r, 0, 90)]
    m += [("bocni_oltar", N.VX - .55, 8.35, 0, 180), ("bocni_oltar", N.SLOUPY_X[1] - SLOUP_R - .68, N.SEVER + .1, 0, 180), ("bocni_oltar", N.SLOUPY_X[1] - SLOUP_R - .68, N.JIH - .1, 0, 180)]
    m[-2] = ("bocni_oltar", 2.05, N.y_sever(2) - .60, 0, -90)
    m[-1] = ("bocni_oltar", 8.6, N.y_jih(8.6) + .60, 0, 90)
    m += [("zpovednice", -14.6, N.y_sever(-14.6) - .46, 0, -90), ("zpovednice", 9.2, N.y_sever(9.2) - .46, 0, -90), ("zpovednice", -14.2, N.y_jih(-14.2) + .46, 0, 90)]
    # křížová cesta po obou stranách, vyhýbá se portálům, oltářům a zpovědnicím
    i = 0
    for y, uhel, xs in ((N.y_sever, -90, (-17.2, -12.4, -10.2, -3.6, -.7, 4.7, 6.8)), (N.y_jih, 90, (6.4, 4.6, .6, -.9, -3.4, -10.2, -12.3))):
        for x in xs:
            i += 1
            m.append((f"zastaveni_{i % 3 + 1}", x, y(x) + (.0 if uhel > 0 else -.0), 0, uhel))
    # kruchta s varhanami
    z = N.KRUCHTA
    m += [("varhany", N.PILIR[1] + .92, 2.80, z, 0), ("varhany", N.PILIR[1] + .92, -3.86, z, 0), ("hraci_stul", N.PILIR[1] + 1.38, osa, z, 180)]
    m += [("varhany", N.PILIR[1] + .92, y, z, 0) for y in (6.75, 8.45, 10.15, -7.75, -9.45, -11.15)]
    # mříž mezi podvěžím a lodí, křídla brány jsou otevřená dozadu
    x = -19.8
    m += [("mriz", x, 1.48, 0, 0), ("mriz", x, -2.38, 0, 0), ("mriz", x - .71, .74, 0, 90), ("mriz", x - .71, -1.64, 0, 90)]
    m += [("svicky", -3.0, N.y_jih(-3.0) + .35, 0, 90), ("stolek", -13.2, 2.4, 0, 0)]
    return m


def svetla():
    """[(druh, x, y, výška nad Z0)]: odkud ve hře večer svítí lustry, oltář a svíčky"""
    import katedrala_vnitrek as N
    import katedrala as V
    s = [("lustr", x, y, 4.0) for k, x, y, *_ in mista() if k == "lustr"]
    s += [("oltar", 21.8, -.70, 9.0), ("oltar", 9.0, N.OSA, 13.5), ("lustr", 18.2, -9.2, 5.8), ("lustr", -23.7, -.5, 6.6), ("mala", -23.7, 8.5, 5.8), ("mala", -23.7, -9.4, 5.8), ("mala", -6.7, -16.0, 3.6), ("mala", -6.7, 14.0, 3.6),
          ("svicky", -3.0, N.y_jih(-3) + .55, 1.35), ("kruchta", -21.5, -.5, 15.5)]
    return [(k, round(x, 3), round(y, 3), round(z + V.PODLAHA, 3)) for k, x, y, z in s]


def postav():
    return {n: f() for n, f in KUSY.items()}


def prekazky():
    """Kusy, které patří ke stavbě: [(čtyři rohy půdorysu, spodek, vrch)] ve výškách nad podlahou lodi"""
    hotove = []
    for kus, x, y, z, uhel in mista():
        if kus not in KE_STAVBE:
            continue
        c, s = np.cos(np.radians(uhel)), np.sin(np.radians(uhel))
        for x0, y0, x1, y1, v in OBRYSY.get(kus, ()):
            hotove.append(([(x + c * a - s * b, y + s * a + c * b) for a, b in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))], z - .05, z + v))
    return hotove
