"""Vnitřek katedrály sv. Bartoloměje: zdi s okny zevnitř, sloupy, klenby s žebry, kruchta, podlahy a předsíně.

Samostatně se nespouští, volá ho katedrala.py. Vybavení (oltáře, lavice, varhany…) je v katedrala_vybaveni.py.
Osy jsou stejné jako venku (x k východu, y k severu), výšky se tu ale počítají od podlahy lodi. Na výšky nad Z0 je posune až konec.
Odkud co je:
- půdorys zdí, sloupů a kresba žeber jsou z půdorysů bakalářské práce, přiložených na obrys z dat města (odchylka do 2 až 3 dm),
- výšky kleneb, kruchty a oblouků jsou z jejích řezů, zmenšené tak, aby se klenby vešly pod okapy z dat města,
- profily žeber, konzoly a zábradlí jsou vymodelované podle vzhledu na fotkách.
"""
import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import polygonize, unary_union

import kamenik as K
from kamenik import Dilo, Oblouk, Ram, Smer

BARVY = dict(zed=(170, 155, 132), kamen=(150, 130, 108), omitka=(205, 183, 146), podlaha=(120, 109, 96), dlazdice=(62, 66, 66), drevo=(74, 42, 27), koberec=(122, 26, 30),
             sklo=(58, 58, 58), vitraz=(255, 255, 255), vitraz_svetla=(255, 255, 255), zelezo=(44, 42, 42), zlato=(196, 146, 62), tma=(15, 14, 14), latka=(228, 224, 214), svetlo=(255, 236, 200), cin=(168, 170, 172))
ZEBRA = (118, 96, 77)                       # žebra jsou proti omítce kleneb tmavě hnědá
BILA = (216, 211, 196)

# půdorys zevnitř
ZX, VX = -26.68, 12.55                      # západní a východní stěna haly
PILIR = -20.7, -18.9                        # zeď s oblouky mezi podvěžím a lodí
SEVER, OSA, JIH = 4.48, -.56, -5.60         # řady sloupů a osa hlavní lodi
SLOUPY_X = -11.45, -1.75, 5.68
# místnosti jako kvádry (x0, y0, x1, y1, spodek a vrch nad Z0): uvnitř se ve hře oko přizpůsobí menšímu světlu
BOXY = [(-26.7, -12.8, 12.6, 11.7, 2.5, 27.0), (12.6, -5.4, 29.0, 4.0, 2.5, 24.0), (12.6, -12.9, 22.0, -6.4, 2.5, 14.0), (-9.3, -18.9, -4.0, -12.9, 2.3, 8.0), (-10.8, 12.5, -2.5, 15.5, 2.3, 8.0)]
# místa, mezi kterými se musí dát projít: před třemi vchody, podvěží, loď, presbytář, kaple a obě předsíně
PROJIT = [(-31.0, -.5), (-10.5, -20.6), (-6.7, 19.0), (-22.6, -.5), (-23.5, 9.5), (-23.5, -10.0), (-13.0, -.55), (-6.7, 10.6), (15.6, -.8), (18.0, -9.0), (-6.7, -15.5), (-6.7, 14.0)]
# odkud kam musí být skrz průchody vidět: (x, y, x, y) ve výšce očí
PRUHLEDY = [(-25.0, -.5, 14.4, -.5), (11.0, -8.9, 19.0, -8.9), (-6.7, -15.5, -6.7, -10.5), (-6.7, 14.8, -6.7, 10.0), (-23.6, 9.0, -23.6, -10.0), (-24.0, 8.67, -19.5, 8.67), (-24.0, -9.5, -19.5, -9.5)]
R_SLOUP = .95
PRES_X = 13.95                              # za vítězným obloukem začíná presbytář
PRESBYTAR_Z = .45                           # presbytář je o tři schody výš
KRUCHTA = 9.9
PROSTORY = {}                               # půdorysy volných místností, podle kterých se dělá dutý tvar na narážení
# přední hrana kruchty: uprostřed se vlní do lodi
HRANA_KRUCHTY = np.array([(-16.62, 11.7), (-16.38, 9.6), (-16.12, 7.5), (-15.98, 5.6), (-15.82, 4.0), (-15.42, 2.5), (-14.86, 1.2), (-14.46, .1), (-14.36, -.75), (-14.48, -1.6), (-14.90, -2.6), (-15.44, -3.7), (-15.80, -5.0),
                          (-16.02, -6.6), (-16.38, -8.7), (-16.66, -10.6), (-16.92, -12.7)])


def y_sever(x):
    """Vnitřní líc severní zdi."""
    return 12.70 + (14.03 - x) * .30 / 33.13 - 1.27


def y_jih(x):
    return -14.0 + (x + 28.4) * .6 / 42.12 + 1.25


# ---------------------------------------------------------------- zdi

class Sero:
    """Zdi jsou dole ochozené a nahoře začouzené od svíček."""
    vysky = (.4, 2.2, 7.0, 14.0, 20.0)

    def __call__(self, z):
        return np.interp(z, (0, .4, 2.2, 7.0, 14.0, 20.0, 24.0), (.80, .90, 1.0, 1.02, .98, .92, .84))


SERO = Sero()


def zrcadli(tvar, delka):
    return affinity.scale(tvar, -1, 1, origin=(delka / 2, 0))


def stena(d, ram, tvar, okna=(), diry=(), sokl=None, barva=None):
    """Líc zdi do místnosti. `okna` jsou obrysy vrácené z okno_zevnitr, `sokl` = výška, po kterou je zeď bíle omítnutá."""
    zbylo = tvar.difference(unary_union([*okna, *diry]).buffer(0)) if len(okna) or len(diry) else tvar
    if sokl:
        dole = box(-99, -9, 999, sokl)
        K.plocha(d, "omitka", ram, zbylo.intersection(dole), 0, BILA)
        zbylo = zbylo.difference(dole)
    K.plocha(d, "zed", ram, zbylo, 0, barva, pasy=SERO)


def okno_zevnitr(m, cast, z, ram, vyska, rozsir=.60, sklon=.45, sklo="vitraz", dilku=4, barva=None):
    """Vnitřní strana okna: kružba zezadu, vitráž a ostění rozšířené do místnosti. `vyska` převádí kresebné výšky na zdejší. Vrátí obrys otvoru v líci zdi."""
    d, R, o, kraj, zdv, rub = m[cast], z["ram"], z["oblouk"], z["kraj"], z["zdvih"], z["rub"]
    kus = Dilo(BARVY)
    K.plocha(kus, "kamen", R, z["kamen"], rub, barva, rub=True)
    d.casti.setdefault("kamen", []).extend((np.column_stack([b[:, :2], vyska(b[:, 2])]), n, uv, t, c) for b, n, uv, t, c in kus.casti.get("kamen", []))
    z["uvnitr"].update(sklo=sklo, dilku=dilku)                                       # vitráž má obrázek natažený tak, aby každý svislý díl okna měl svůj pruh
    # ostění: od kružby k líci zdi, se dvěma oblými pruty
    w = np.linspace(-np.pi / 2, np.pi / 2, 5)
    profil = [(0, 0), (.02, .06)]
    for od, a in ((.14, .10), (.60, .62)):
        profil += [(a, od), *((a + .10 + .07 * np.sin(q) - .02, od + .09 - .055 * np.cos(q) * 1.6) for q in w), (a + .20, od + .19)]
    profil += [(1.0, .92), (1.0, 1.0)]
    kruhy = []
    for a, h in profil:
        b = o.body(kraj - rozsir * a, zdv - sklon * a)
        s = R.bod(b[:, 0], b[:, 1], 0)
        dal = ((s[:, :2] - ram.a) @ ram.n) / -(R.n @ ram.n) * -1                  # kolmá vzdálenost venkovního líce od vnitřního
        s[:, :2] -= (rub + (np.abs(dal) - rub) * h)[:, None] * R.n
        s[:, 2] = vyska(s[:, 2])
        kruhy.append(s)
    P = np.asarray(kruhy)
    K.plast(d, "kamen", P, barva, obrat=True)
    K.plast(d, "kamen", P[:, [-1, 0]], barva, obrat=True)
    return Polygon(np.column_stack([(P[-1, :, :2] - ram.a) @ ram.u, P[-1, :, 2]])).buffer(0)


def pruchod(d, r1, r2, o, okraj=.18, spodek=0.0, material="kamen", barva=None):
    """Oblouk skrz zeď mezi rovinami r1 a r2 (obě mají líc do místnosti), se zkosenými hranami. `o` je v souřadnicích r1. Vrátí díry (pro r1, pro r2)."""
    b0 = lambda k: o.body(-k)                                                      # noqa: E731
    p1 = lambda b: r1.bod(b[:, 0], b[:, 1])                                        # noqa: E731
    def naproti(b):
        q = r1.bod(b[:, 0], b[:, 1])
        dal = ((q[:, :2] - r2.a) @ r2.n) / (r1.n @ r2.n)
        q[:, :2] -= dal[:, None] * r1.n
        return q
    a, c = p1(b0(0)), naproti(b0(0))
    t = np.linalg.norm((c - a)[:, :2], axis=1)[:, None]
    dovnitr = -np.array([*r1.n, 0.0])
    P = np.asarray([p1(b0(okraj)), p1(b0(okraj * .45)) + dovnitr * okraj * .5, a + dovnitr * okraj * .62, a + dovnitr * okraj, c - dovnitr * okraj, c - dovnitr * okraj * .62, naproti(b0(okraj * .45)) - dovnitr * okraj * .5, naproti(b0(okraj))])
    P[..., 2] = np.maximum(P[..., 2], spodek)
    K.plast(d, material, P, barva, obrat=True)
    del t
    dira = lambda ram, q: Polygon(np.column_stack([(q[:, :2] - ram.a) @ ram.u, q[:, 2]])).buffer(0)              # noqa: E731
    return dira(r1, P[0]), dira(r2, P[-1])


# ---------------------------------------------------------------- klenby

def vejir(paty, z0, H, Rm, p=2.0):
    """Výška klenby: od každé paty (x, y, poloměr) stoupá stejný oblouk, platí ten od nejbližší. Žebra tak mají všechna stejnou křivku jako ve skutečnosti."""
    paty = np.asarray(paty, float)

    def vyska(x, y):
        x, y = np.asarray(x, float), np.asarray(y, float)
        r = np.min(np.hypot(x[..., None] - paty[:, 0], y[..., None] - paty[:, 1]) - paty[:, 2], -1)
        q = 1 - np.clip(r / Rm, 0, 1)
        return z0 + H * (1 - q ** p) ** (1 / p)
    return vyska


ZEBRO = [(-.115, .16), (-.115, -.01), (-.07, -.05), (-.08, -.13), (-.035, -.235), (.035, -.235), (.08, -.13), (.07, -.05), (.115, -.01), (.115, .16)]
PAS = [(-.17, .2), (-.17, -.03), (-.12, -.07), (-.13, -.17), (-.06, -.30), (.06, -.30), (.13, -.17), (.12, -.07), (.17, -.03), (.17, .2)]


def zebro(d, vyska, a, b, profil=ZEBRO, barva=ZEBRA, material="kamen", od=0.0, do=0.0, krok=.38):
    """Žebro nad úsečkou a–b v půdorysu. `od`, `do` = kolik metrů na začátku a konci vynechat (je schované ve sloupu)."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    L = np.hypot(*(b - a))
    if L - od - do < .05:
        return
    s = np.linspace(od, L - do, 90)
    xy = a + (b - a) * (s / L)[:, None]
    P = np.column_stack([xy, vyska(xy[:, 0], xy[:, 1])])
    delka = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    n = max(int(np.ceil(delka[-1] / krok)), 2)
    P = np.column_stack([np.interp(np.linspace(0, delka[-1], n + 1), delka, P[:, i]) for i in range(3)])
    T = K._jed(np.gradient(P, axis=0))
    B = np.array([-(b - a)[1], (b - a)[0], 0]) / L
    N = np.cross(T, B)
    N[N[:, 2] < 0] *= -1
    q = np.asarray(profil, float)
    kruhy = P[:, None] + q[None, :, :1] * B + q[None, :, 1:] * N[:, None]
    # strmý konec stojí na sloupu nebo na zdi: ještě kousek pokračuje dolů a zmizí v nich
    smer = np.array([*(b - a), 0]) / L
    if T[0][2] > .75:
        kruhy = np.concatenate([[P[0] - smer * .42 - [0, 0, .55] + (kruhy[0] - P[0]) * .35], kruhy])
    if T[-1][2] < -.75:
        kruhy = np.concatenate([kruhy, [P[-1] + smer * .42 - [0, 0, .55] + (kruhy[-1] - P[-1]) * .35]])
    kruhy = [kruhy[0] * 0 + kruhy[0].mean(0), *kruhy, kruhy[-1] * 0 + kruhy[-1].mean(0)]                  # zavřené konce
    K.plast(d, material, np.asarray(kruhy), barva, obrat=(np.cross(T[0], B)[2] < 0))


def svornik(d, vyska, x, y, r=.25, barva=ZEBRA, dolu=.34, zlaty=False):
    z = float(vyska(x, y))
    K.tocene(d, "kamen", (x, y, z), [(.01, -dolu), (r * .55, -dolu), (r * .72, -dolu + .03), (r * .95, -dolu + .06), (r, -dolu + .12), (r, 0), (r * .8, .1)], 14, barva)
    if zlaty:
        K.tocene(d, "zlato", (x, y, z), [(.01, -dolu - .02), (r * .42, -dolu - .01), (r * .5, -dolu + .02)], 12)


def klenba(d, vyska, obrys, cary, odstin=None, bulka=.20, tloustka=.10, sit=.55, material="omitka"):
    """Omítnuté plochy mezi žebry: rozřežou se podle žeber a každá se mírně vyklene nahoru. `odstin(x, y)` = násobek barvy."""
    hranice = unary_union([obrys.exterior, *[LineString(c) for c in cary]])
    zaklad = np.asarray(d.barvy[material], float)
    for bunka in polygonize(hranice):
        if bunka.area < .01 or not obrys.buffer(.02).contains(bunka.representative_point()):
            continue
        okraj = bunka.exterior
        z = lambda x, y: vyska(x, y) + tloustka + bulka * (1 - np.exp(-shapely.distance(okraj, shapely.points(x, y)) / .55))              # noqa: E731
        x0, y0, x1, y1 = bunka.bounds
        for i in range(int(np.floor(x0 / sit)), int(np.ceil(x1 / sit))):
            for j in range(int(np.floor(y0 / sit)), int(np.ceil(y1 / sit))):
                for p in K.mnohouhelniky(bunka.intersection(box(i * sit, j * sit, (i + 1) * sit, (j + 1) * sit))):
                    if p.area < 1e-4:
                        continue
                    b, t = K.trojuhelniky(p.simplify(1e-6))
                    x, y = b.T
                    zz = z(x, y)
                    e = .02
                    n = np.column_stack([z(x + e, y) - z(x - e, y), z(x, y + e) - z(x, y - e), np.full(len(x), -2 * e)])
                    d.pridej(material, np.column_stack([b, zz]), K._jed(n), b, t[:, ::-1], None if odstin is None else zaklad * np.asarray(odstin(x, y)))


def sum2(x, y, s, vlnovka):
    """Hladký náhodný odstín bez obrázku: součet několika vln."""
    r = np.random.default_rng(s)
    v = 0
    for i in range(5):
        u, f = r.uniform(0, 2 * np.pi, 2)
        k = 2 * np.pi / vlnovka * r.uniform(.6, 1.7)
        v = v + np.sin((x * np.cos(u) + y * np.sin(u)) * k + f)
    return v / 5


def zakoureni(seminko):
    return lambda x, y: (1 + .10 * sum2(x, y, seminko, 4.5) + .05 * sum2(x, y, seminko + 1, 1.4))[:, None] * [1, 1, 1]


def malby(x, y):
    """Vybledlé nástropní malby v presbytáři: teplé a modravé skvrny."""
    a, b, c = (sum2(x, y, i, w) for i, w in ((31, 3.2), (32, 1.5), (33, 1.0)))
    return np.column_stack([.80 + .16 * a + .10 * c, .74 + .10 * b, .70 - .12 * a + .14 * b])


# ---------------------------------------------------------------- sloupy a přípory

def sloup(d, x, y, vrch):
    n = 40
    r = R_SLOUP
    K.tocene(d, "zed", (x, y, 0), [(r + .13, -.05), (r + .13, .72)], n)
    K.tocene(d, "kamen", (x, y, 0), [(r + .13, .72), (r + .12, .76), (r + .02, .86), (r, .92)], n)
    K.tocene(d, "zed", (x, y, 0), [(r, .92), (r, 17.55)], n)
    K.tocene(d, "kamen", (x, y, 0), [(r, 17.55), (r + .07, 17.60), (r + .09, 17.67), (r + .05, 17.74), (r + .01, 17.78)], n, ZEBRA)
    K.tocene(d, "zed", (x, y, 0), [(r + .01, 17.78), (r + .01, 18.75)], n, (128, 92, 70))                    # malovaný pás pod klenbou
    K.tocene(d, "zed", (x, y, 0), [(r + .01, 18.75), (r + .01, vrch)], n)


PRIPORY = []                                # svislé pruty stojící na podlaze: (x, y, poloměr patky)


def pripora(d, x, y, z0, z1, r=.17, barva=None, konzola=False):
    PRIPORY.append((x, y, r * 1.7))
    if konzola:
        K.tocene(d, "kamen", (x, y, z0), [(.02, -.55), (r * .6, -.42), (r * 1.1, -.2), (r * 1.7, -.08), (r * 1.7, 0), (r, .06)], 12, barva)
    else:
        K.tocene(d, "kamen", (x, y, z0), [(r * 1.7, -.02), (r * 1.7, .55), (r * 1.35, .66), (r, .74)], 12, barva)
    K.tocene(d, "kamen", (x, y, 0), [(r, z0 + .05), (r, z1)], 12, barva)


def konzola(d, smer, z, r=.34, barva=None):
    """Kamenná konzola na zdi, ze které vyrůstají žebra."""
    x, y = smer.bod(.02, 0)
    K.tocene(d, "kamen", (x, y, z), [(.02, -.75), (r * .3, -.62), (r * .42, -.42), (r * .75, -.22), (r, -.10), (r, .02), (r * .8, .06)], 14, barva)


# ---------------------------------------------------------------- hala

def _hvezda(x, y, dx, dy, rohy, krize=True):
    """Žebra jednoho pole: z rohů do čtyř vrcholů hvězdy, uprostřed kříž. Vrátí úsečky a svorníky."""
    S, J, Z, V = (x, y + dy), (x, y - dy), (x - dx, y), (x + dx, y)
    sz, sv, jv, jz = rohy
    cary = [(sz, S), (sv, S), (jz, J), (jv, J), (sz, Z), (jz, Z), (sv, V), (jv, V)]
    return cary + ([(S, (x, y)), ((x, y), J), (Z, (x, y)), ((x, y), V)] if krize else []), [S, J, Z, V, (x, y)]


def klenby_haly(m):
    osy = [(-18.1, .95), *[(x, R_SLOUP) for x in SLOUPY_X], (12.95, .95)]
    # hlavní loď
    paty = [(x, y, r - .2) for x, r in osy for y in (SEVER, JIH)]
    S = vejir(paty, 17.7, 5.9, 6.1)
    x0, x1 = PILIR[1] - .1, VX + .1
    b = [[(x, SEVER), (x, JIH)] for x, _ in osy]
    c0, tri = OSA, 1.22
    cary, uzly = [], []
    # první pole u kruchty
    c, u = _hvezda(-15.1, c0, 1.5, 1.92, (b[0][0], b[1][0], b[1][1], b[0][1]))
    cary += c + [((-16.6, c0), (x0, c0 + 1.05)), ((-16.6, c0), (x0, c0 - 1.05)), ((-13.6, c0), (SLOUPY_X[0], c0 + tri)), ((-13.6, c0), (SLOUPY_X[0], c0 - tri))]
    uzly += u
    # druhé pole: šesticípá hvězda s velkým kruhovým svorníkem
    cx = -6.6
    Z2, V2, S2, J2 = (cx - 2.02, c0), (cx + 2.02, c0), (cx, c0 + 2.06), (cx, c0 - 2.06)
    cary += [((SLOUPY_X[0], c0 + tri), Z2), ((SLOUPY_X[0], c0 - tri), Z2), ((SLOUPY_X[1], c0 + tri), V2), ((SLOUPY_X[1], c0 - tri), V2)]
    for i, k in ((b[1], -1), (b[2], 1)):
        for roh, j, vrch in ((i[0], 1, S2), (i[1], -1, J2)):
            hrot = (cx + k * 1.36, c0 + j * 1.46)
            cary += [(roh, vrch), (roh, hrot), (roh, Z2 if k < 0 else V2)]
            cary += [(hrot, (cx + k * 1.36, c0 + j * .62)), ((cx + k * 1.36, c0 + j * .62), (cx, c0)), (hrot, (cx + k * .55, c0 + j * 1.40)), ((cx + k * .55, c0 + j * 1.40), (cx, c0)),
                     ((cx + k * .55, c0 + j * 1.40), vrch), ((cx + k * 1.36, c0 + j * .62), Z2 if k < 0 else V2)]
    # třetí pole: síť
    Z3, V3 = (-.12, c0), (4.14, c0)
    cary += [((SLOUPY_X[1], c0 + tri), Z3), ((SLOUPY_X[1], c0 - tri), Z3), ((SLOUPY_X[2], c0 + tri), V3), ((SLOUPY_X[2], c0 - tri), V3)]
    cary += [(b[2][0], b[3][1]), (b[3][0], b[2][1])]
    st, vr = (SLOUPY_X[1] + SLOUPY_X[2]) / 2, 1.96
    for roh, k, j, konec in ((b[2][0], -1, 1, V3), (b[3][0], 1, 1, Z3), (b[2][1], -1, -1, V3), (b[3][1], 1, -1, Z3)):
        cary += [(roh, (st, c0 + j * vr)), ((st, c0 + j * vr), konec)]
    uzly += [Z3, V3]
    # čtvrté pole před vítězným obloukem: kosočtverec s křížem
    c, u = _hvezda(9.5, c0, 1.6, 1.55, (b[3][0], (VX, SEVER - .6), (VX, JIH + .6), b[3][1]))
    S4, J4, Z4, V4 = u[:4]
    cary += c + [(S4, V4), (V4, J4), (J4, Z4), (Z4, S4), ((SLOUPY_X[2], c0 + tri), Z4), ((SLOUPY_X[2], c0 - tri), Z4)]
    uzly += u[:4]
    pasy = [((x, SEVER), (x, JIH)) for x in SLOUPY_X]
    d = m["klenba_lodi"]
    for a_, b_ in cary:
        zebro(d, S, a_, b_, od=_schovane(a_, osy), do=_schovane(b_, osy))
    for a_, b_ in pasy:
        zebro(d, S, a_, b_, PAS, od=.9, do=.9)
    for x, y in uzly:
        svornik(d, S, x, y, .22)
    svornik(d, S, cx, c0, .46, dolu=.42, zlaty=True)
    klenba(d, S, box(x0, JIH + .42, x1, SEVER - .42), cary + pasy, zakoureni(3))
    # boční lodě
    for jmeno, y0, y1, strana, sm in (("sever", SEVER + .42, None, SEVER, 1), ("jih", None, JIH - .42, JIH, -1)):
        zed = y_sever if sm > 0 else y_jih
        stred = (strana + sm * .45 + zed(-3)) / 2
        paty = [(x, strana, r - .2) for x, r in osy] + [(x if 0 < i < 4 else (PILIR[1] if i == 0 else VX), zed(x), .1) for i, (x, _) in enumerate(osy)]
        Sb = vejir(paty, 17.7, 5.9, 5.8)
        dd = m["klenba_" + jmeno]
        cary, uzly = [], []
        X = [PILIR[1], *SLOUPY_X, VX]
        for i in range(4):
            xs = (X[i] + X[i + 1]) / 2 + (.25 if i == 0 else 0)
            kraj = [(X[i], strana + sm * .1), (X[i + 1], strana + sm * .1), (X[i + 1], zed(X[i + 1])), (X[i], zed(X[i]))]
            rohy = (kraj[3], kraj[2], kraj[1], kraj[0]) if sm > 0 else kraj
            c, u = _hvezda(xs, stred, 2.45 if i == 1 else 1.62, 1.62, rohy)
            if i == 1:
                c += [(r, (xs, stred)) for r in rohy]
            cary += c
            uzly += u
        pasy = [((x, strana), (x, zed(x))) for x in SLOUPY_X]
        for a_, b_ in cary:
            zebro(dd, Sb, a_, b_, od=_schovane(a_, osy), do=_schovane(b_, osy))
        for a_, b_ in pasy:
            zebro(dd, Sb, a_, b_, PAS, od=.9, do=.05)
        for x, y in uzly:
            svornik(dd, Sb, x, y, .21)
        a, b2 = (strana + .42, zed(-3) + .25) if sm > 0 else (zed(-3) - .5, strana - .42)
        klenba(dd, Sb, box(x0, a, x1, b2), cary + pasy, zakoureni(5 + sm))
        # přípory na stěně a arkády mezi sloupy
        for x in (X[0] + .12, *SLOUPY_X, X[-1] - .12):
            pripora(m["zed_" + jmeno], x, zed(x) - sm * .04, 0, 18.4, .19)
        arkada = [(-.46, .75), (-.46, -.30), (-.40, -.36), (-.40, -.44), (-.27, -.62), (.27, -.62), (.40, -.44), (.40, -.36), (.46, -.30), (.46, .75)]
        Sa = vejir([(x, strana, r - .2) for x, r in osy], 17.7, 5.9, 5.9)
        for i in range(4):
            zebro(m["sloupy"], Sa, (osy[i][0], strana), (osy[i + 1][0], strana), arkada, BARVY["zed"], "zed", od=.86, do=.86 if i < 3 else .3)
    for x in SLOUPY_X:
        for y in (SEVER, JIH):
            sloup(m["sloupy"], x, y, 23.3)


def _schovane(p, osy):
    """Kolik z konce žebra je schované ve sloupu."""
    return .88 if any(abs(p[0] - x) < .3 and min(abs(p[1] - SEVER), abs(p[1] - JIH)) < .3 for x, _ in osy) else 0.0


VRCH_ZDI = 24.4


def zdi_haly(m, okna, H):
    """H převádí kresebné výšky haly na výšky nad podlahou."""
    # sever a jih: líc do lodi, okna z vnější zdi
    for jmeno, a, b, portal in (("sever", (PILIR[1], None), (VX, None), "S"), ("jih", (VX, None), (PILIR[1], None), "J")):
        y = y_sever if jmeno == "sever" else y_jih
        d, ram = m["zed_" + jmeno], Ram((a[0], y(a[0])), (b[0], y(b[0])))
        diry = [okno_zevnitr(m, "zed_" + jmeno, z, ram, H, dilku=5 if z["oblouk"].w > 4 else 4 if z["oblouk"].w > 2.5 else 2) for z in okna if z["cast"] == "hala" and z["strana"] == portal]
        o = z_portalu(portal)
        d2 = portal_zevnitr(m, "zed_" + jmeno, o, ram, H)
        stena(d, ram, box(0, 0, ram.delka, VRCH_ZDI), diry, [d2])
    # východní stěna haly s vítězným obloukem, oknem nad kaplí a vchodem do kaple
    d = m["zed_vychod"]
    a, b = Ram((VX, y_sever(VX)), (VX, y_jih(VX))), Ram((PRES_X, -6.6), (PRES_X, 5.2))
    dira = [okno_zevnitr(m, "zed_vychod", z, a, H, dilku=3) for z in okna if z["cast"] == "hala" and z["strana"] == "V"]
    o = Oblouk(a.a[1] - OSA, 7.7, -1, 14.6, 20.1, 16)
    d1, d2 = pruchod(d, a, b, o, .34)
    kap = Ram((14.5, -13.2), (14.5, -6.4))
    e1, e2 = pruchod(d, a, kap, Oblouk(a.a[1] + 8.9, 2.4, -1, 4.0, 6.1, 12), .22)
    celek = box(0, 0, a.delka, VRCH_ZDI)
    stena(d, a, celek, dira, [d1, e1])
    stena(d, b, box(0, PRESBYTAR_Z, b.delka, 21.5), [], [d2])
    for y in (SEVER - .55, JIH + .55):                     # přípory po stranách vítězného oblouku
        pripora(d, VX - .06, y, 0, 18.0, .16)
    # nízké konzoly na soše
    m["zed_vychod"].dira_kaple = e2


def z_portalu(strana):
    import katedrala as V
    if strana == "J":
        return Ram(V.A, V.B), V.oblouk_portalu(V.PORTAL_J, V.SIN_J), V.SIN_J
    return Ram(V.C, V.D), V.oblouk_portalu(V.PORTAL_S, V.SIN_S), V.SIN_S


def portal_zevnitr(m, cast, zadani, ram, H):
    """Vchod z předsíně: ostění rozšířené do lodi, uvnitř dva schody nahoru."""
    import katedrala as V
    (R, o, sin), d = zadani, m[cast]
    kruhy = []
    for a, h in ((.35, .78), (.35, .84), (.16, .92), (.16, .96), (.04, 1.10), (.04, 9)):
        b = o.body(a)
        s = R.bod(b[:, 0], b[:, 1], 0)
        dal = np.abs((s[:, :2] - ram.a) @ ram.n)
        s[:, :2] -= np.minimum(h, dal)[:, None] * R.n
        s[:, 2] = H(s[:, 2])
        kruhy.append(s)
    P = np.asarray(kruhy)
    K.plast(d, "kamen", P, obrat=True)
    # schody v průchodu mezi předsíní a lodí
    z0 = sin - V.PODLAHA
    L = float(np.abs((R.bod(o.s, 0, 0)[:2] - ram.a) @ ram.n))
    p = lambda u, h: R.bod(u, 0, h)[:2]                  # noqa: E731
    q = o.w / 2 - .35
    PROSTORY["portal_" + cast[4:]] = Polygon([p(o.s - q, -.02), p(o.s + q, -.02), p(o.s + q, L + .02), p(o.s - q, L + .02)])
    schody = [(h, z0 * (1 - i) / 2) for i, h in enumerate((.55, .92))]                       # (kde začíná, jak je vysoko)
    PROSTORY["schody_" + cast[4:]] = [(Polygon([p(o.s - q, h), p(o.s + q, h), p(o.s + q, L + .02), p(o.s - q, L + .02)]), v) for h, v in schody]
    w = o.w / 2 + .05
    f = m["podlaha"]
    for (h0, zz), (h1, _) in zip([(-.02, z0), *schody], [*schody, (L + .02, 0)]):
        K.rovina(f, "podlaha", [(*p(o.s - w, h0), zz), (*p(o.s + w, h0), zz), (*p(o.s + w, h1), zz), (*p(o.s - w, h1), zz)], ven=(0, 0, 1))
    for (_, dole), (h, nahore) in zip([(0, z0), *schody], schody):
        K.rovina(f, "podlaha", [(*p(o.s - w, h), dole), (*p(o.s + w, h), dole), (*p(o.s + w, h), nahore), (*p(o.s - w, h), nahore)], ven=(*R.n, 0))
    return Polygon(np.column_stack([(P[-1, :, :2] - ram.a) @ ram.u, P[-1, :, 2]])).buffer(0)


# ---------------------------------------------------------------- podvěží a kruchta

def podvezi(m, okna, H):
    d = m["podvezi"]
    x0, x1, x2 = ZX, *PILIR
    ys, yj = y_sever(-23), y_jih(-23)
    s0, s1, j1, j0 = 3.60, 5.55, -4.60, -6.45                                      # zdi mezi třemi poli podvěží
    vrch = KRUCHTA - .15
    # zeď do lodi: tři oblouky dole, nad kruchtou velký oblouk před varhanami
    vych, zap = Ram((x2, yj), (x2, ys)), Ram((x1, ys), (x1, yj))
    u = lambda y: y - yj                                                            # noqa: E731
    oblouky = [Oblouk(u(y), w, -1, pata, apex, 12) for y, w, pata, apex in ((8.67, 3.0, 5.6, 7.7), (-.45, 5.3, 5.0, 8.45), (-9.5, 3.0, 5.6, 7.7))]
    d1, e1 = zip(*[pruchod(d, vych, zap, o, .24) for o in oblouky])
    d2, e2 = pruchod(d, vych, zap, Oblouk(u(-.5), 5.1, KRUCHTA + .02, 16.6, 21.4, 14), .30)
    stena(d, vych, box(0, 0, vych.delka, VRCH_ZDI), [], [*d1, d2])
    stena(d, zap, box(0, 0, zap.delka, vrch).union(box(ys - s0, vrch, ys - j1, 24)), [], [*e1, e2])
    # příčné zdi podvěží s průchodem
    for a, b in ((s0, s1), (j0, j1)):
        jizni, severni = Ram((x0, a), (x1, a)), Ram((x1, b), (x0, b))
        o = Oblouk(-23.8 - x0, 3.1, -1, 5.3, 7.4, 12)
        q1, q2 = pruchod(d, jizni, severni, o, .22)
        nahoru = lambda k: box(0, 0, x1 - x0, 24 if k else vrch)                    # noqa: E731
        stena(d, jizni, nahoru(a == s0), [], [q1])
        stena(d, severni, nahoru(b == j1), [], [q2])
    # západní stěna: hlavní vchod, nadsvětlík, velké okno nad kruchtou a malá okna
    import katedrala as V
    Z = Ram((x0 - .1, yj), (x0, 3.6))
    Z = Ram((x0, yj), (x0, s0))
    N = Ram((x0, s1), (x0, ys))
    diry = []
    for z in okna:
        if z["cast"] == "hala" and z["strana"] == "Z":
            velke, svetlik = z["oblouk"].w > 4, z["oblouk"].s < 5 and z["oblouk"].w < 3
            diry.append(okno_zevnitr(m, "podvezi", z, Z, H, .02 if svetlik else .5, .02 if svetlik else .3, "vitraz_svetla" if svetlik else "vitraz", 6 if velke else 2))
    R = Ram((-28.3, 3.4), V.A)
    yd = R.bod(3.9, 0, 0)[1]
    dv = box(yd - 1.12 - yj, -.2, yd + 1.12 - yj, V.prevod(V.H(6.72), V.VYSKY_HALY) - V.PODLAHA)
    stena(d, Z, box(0, 0, Z.delka, vrch).union(box(j1 - yj, 0, Z.delka, 24)), diry, [dv])
    vez = [okno_zevnitr(m, "podvezi", z, N, H, .45, .3, "vitraz_svetla", 2) for z in okna if z["cast"] == "vez"]
    stena(d, N, box(0, 0, N.delka, vrch), vez)
    # boční stěny podvěží
    S = Ram((x0, ys), (x1, ys))
    stena(d, S, box(0, 0, S.delka, vrch))
    J = Ram((x1, yj), (x0, yj))
    stena(d, J, box(0, 0, J.delka, vrch), [okno_zevnitr(m, "podvezi", z, J, H, .4, .3, "vitraz_svetla", 2) for z in okna if z["cast"] == "hala" and z["strana"] == "J_vezice"])
    # šnekové schodiště v koutě u vchodu
    blok = [(x0 - .02, .98), (-25.25, .98), (-25.25, s0 + .02), (x0 - .02, s0 + .02)]
    for a, b in ((blok[0], blok[1]), (blok[1], blok[2])):
        ram = Ram(a, b)
        t = box(0, 0, ram.delka, vrch)
        if a is blok[1]:
            dv2 = Oblouk(ram.delka / 2, .9, 0, 1.75, 2.2, 7)
            K.boky(d, "kamen", ram, dv2.tvar(), 0, .18, ven=False)
            K.plocha(d, "drevo", ram, dv2.tvar(), .18, (84, 48, 30))
            t = t.difference(dv2.tvar())
        K.plocha(d, "zed", ram, t, pasy=SERO)
    # klenby podvěží
    dk = m["klenba_podvezi"]
    for a, b, druh in ((s1, ys, "hvezda"), (j1, s0, "sit"), (yj, j0, "hvezda")):
        rohy = [(x0, b), (x1, b), (x1, a), (x0, a)]
        S1 = vejir([(*r, .05) for r in rohy], 5.35, 3.75, 4.0)
        # když oblouk do lodi sahá výš než klenba, skulinu nad ní zazdí
        y = np.linspace(a, b, 40)
        nad = Polygon([(u(a), vrch), *zip(u(y), S1(np.full(40, x1 - .03), y) - .05), (u(b), vrch)]).buffer(0)
        for o in oblouky:
            if a < o.s + yj < b:
                K.plocha(d, "zed", Ram((x1 - .01, yj), (x1 - .01, ys)), nad.intersection(o.tvar(-.02)), pasy=SERO)
        cx, cy = (x0 + x1) / 2, (a + b) / 2
        if druh == "hvezda":
            cary, uzly = _hvezda(cx, cy, 1.5, 1.55, rohy)
            cary += [(r, (cx, cy)) for r in rohy] if a == s1 else []
        else:
            q = [(cx, cy + 2.15), (cx + 1.12, cy), (cx, cy - 2.1), (cx - 1.12, cy)]
            cary = [(rohy[0], q[0]), (rohy[1], q[0]), (rohy[2], q[2]), (rohy[3], q[2]), (q[0], q[1]), (q[1], q[2]), (q[2], q[3]), (q[3], q[0]), (rohy[1], q[1]), (rohy[2], q[1]), (rohy[0], q[3]), (rohy[3], q[3])]
            uzly = q
        for p, r in cary:
            zebro(dk, S1, p, r, barva=(150, 132, 108))
        for p in uzly:
            svornik(dk, S1, *p, .19, (150, 132, 108))
        klenba(dk, S1, box(x0 - .05, a - .05, x1 + .05, b + .05), cary, zakoureni(int(a) + 19))
        for x, y in rohy:
            sx, sy = np.sign(cx - x), np.sign(cy - y)
            konzola(dk, Smer((x, y), (sx, sy)), 5.5, .24, (150, 132, 108))
    # prostor nad kruchtou: klenba před západním oknem
    rohy = [(x0, s0), (x1, s0), (x1, j1), (x0, j1)]
    S2 = vejir([(*r, .05) for r in rohy], 17.2, 6.0, 4.1)
    cx, cy = (x0 + x1) / 2, (s0 + j1) / 2
    q = [(cx, cy + 1.75), (cx + 1.75, cy), (cx, cy - 1.75), (cx - 1.75, cy)]
    cary = [(rohy[0], q[0]), (rohy[1], q[0]), (rohy[2], q[2]), (rohy[3], q[2]), (rohy[1], q[1]), (rohy[2], q[1]), (rohy[0], q[3]), (rohy[3], q[3]), (q[0], q[1]), (q[1], q[2]), (q[2], q[3]), (q[3], q[0]), (q[0], q[2]), (q[1], q[3])]
    dn = m["klenba_nad_kruchtou"]
    for p, r in cary:
        zebro(dn, S2, p, r)
    klenba(dn, S2, box(x0 - .05, j1 - .05, x1 + .05, s0 + .05), cary, zakoureni(17))
    for x, y in rohy:
        konzola(dn, Smer((x, y), (np.sign(cx - x), np.sign(cy - y))), 17.4, .28, ZEBRA)
    # pilíře arkád vystupující do lodi
    for y in (SEVER, JIH):
        w = np.linspace(-np.pi / 2, np.pi / 2, 15)
        nos = [(x2 - .02, y - .93), (-18.1, y - .93), *[(-18.1 + .95 * np.cos(q), y + .93 * np.sin(q)) for q in w[1:-1]], (-18.1, y + .93), (x2 - .02, y + .93)]
        K.plast(m["sloupy"], "zed", [[(*p, 0) for p in nos], [(*p, 22.8) for p in nos]])
        K.plast(m["sloupy"], "kamen", [[(x2 - .02, y - 1.05, .8), *[(-18.1 + 1.07 * np.cos(q), y + 1.05 * np.sin(q), .8) for q in w], (x2 - .02, y + 1.05, .8)], [(x2 - .02, y - .93, .92), *[(-18.1 + .95 * np.cos(q), y + .93 * np.sin(q), .92) for q in w], (x2 - .02, y + .93, .92)]])
        K.plast(m["sloupy"], "zed", [[(x2 - .02, y - 1.05, z), *[(-18.1 + 1.07 * np.cos(q), y + 1.05 * np.sin(q), z) for q in w], (x2 - .02, y + 1.05, z)] for z in (0, .8)])


def hrana(k=0.0, krok=None):
    """Přední hrana kruchty od severu k jihu, posunutá o k metrů do lodi."""
    c = LineString(HRANA_KRUCHTY)
    s = np.linspace(0, c.length, 61)
    from scipy.interpolate import CubicSpline
    t = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(HRANA_KRUCHTY, axis=0).T))])
    b = CubicSpline(t, HRANA_KRUCHTY)(np.linspace(0, t[-1], len(s)))
    n = K._jed(np.gradient(b, axis=0))
    return b + np.column_stack([-n[:, 1], n[:, 0]]) * k * 1.0


def kruchta(m):
    d = m["kruchta"]
    x2 = PILIR[1]
    h = hrana()
    ys, yj = h[0, 1], h[-1, 1]
    # spodek: tři mušle vyrůstající z pilířů a stěn
    paty = [(x2, y_sever(x2), .02), (x2, 5.5, .05), (-17.9, SEVER + .75, .05), (-17.9, SEVER - .8, .05), (-17.9, JIH + .8, .05), (-17.9, JIH - .75, .05), (x2, -6.5, .05), (x2, y_jih(x2), .02)]
    S = vejir(paty, 5.3, 4.1, 3.7, 2.2)
    obrys = Polygon([(x2 - .05, ys), *h, (x2 - .05, yj)]).buffer(0)
    pilire = unary_union([box(x2 - .1, y - .92, -18.1, y + .92).union(Point(-18.1, y).buffer(.93)) for y in (SEVER, JIH)])
    prostor = max(K.mnohouhelniky(obrys.difference(pilire)), key=lambda p: p.area) if len(K.mnohouhelniky(obrys.difference(pilire))) == 1 else obrys.difference(pilire)
    kresba = [((-17.9, SEVER - .8), (-14.65, OSA - .2)), ((-17.9, JIH + .8), (-14.65, OSA - .2)), ((-17.9, SEVER - .8), (-15.35, 2.3)), ((-17.9, JIH + .8), (-15.45, -3.6)),
              ((x2, 5.5), (-17.15, 8.7)), ((x2, y_sever(x2)), (-17.15, 8.7)), ((x2, -6.5), (-17.15, -9.55)), ((x2, y_jih(x2)), (-17.15, -9.55)),
              ((x2, y_sever(x2)), (-16.4, 9.8)), ((x2, 5.5), (-16.1, 7.4)), ((x2, y_jih(x2)), (-16.7, -10.8)), ((x2, -6.5), (-16.4, -8.4)), ((-17.2, SEVER), (-15.9, SEVER + .1)), ((-17.2, JIH), (-15.95, JIH - .1))]
    svetla = (170, 150, 122)
    for a, b in kresba:
        zebro(d, S, a, b, barva=svetla, od=.1)
    omitka = lambda x, y: (1.04 + .05 * sum2(x, y, 21, 3))[:, None] * [1.0, .99, .93]         # noqa: E731
    for p in K.mnohouhelniky(prostor):
        klenba(d, S, p, kresba, omitka, bulka=.05, tloustka=.05, sit=.4)
    # čelo pod zábradlím
    dole = S(h[:, 0], h[:, 1]) + .02
    K.plast(d, "omitka", [np.column_stack([h, dole]), np.column_stack([h, np.full(len(h), KRUCHTA - .32)])], np.asarray(BARVY["omitka"]) * [1.02, 1.0, .92], obrat=True)
    K.trubka(d, "kamen", np.column_stack([hrana(.02), dole - .02]), .07, 8, svetla)
    # podlaha kruchty
    K.rovina(d, "drevo", [(x2 - 8, 3.55, KRUCHTA), *[(*p, KRUCHTA) for p in ((x2 - .02, 3.55), (x2 - .02, ys))], *[(*p, KRUCHTA) for p in h], (x2 - .02, yj, KRUCHTA), (x2 - .02, -4.55, KRUCHTA), (x2 - 8, -4.55, KRUCHTA)], (96, 66, 44), ven=(0, 0, 1))
    # dřevěná poprseň s výplněmi: spodní římsa, výplně, madlo
    tm, sv = (52, 31, 22), (78, 47, 30)
    vrstvy = [(-.05, -.42), (.06, -.38), (.16, -.30), (.17, -.22), (.10, -.16), (.05, -.10), (.05, .02), (.11, .06), (.11, .12), (.03, .16), (.03, .92), (.10, .96), (.18, 1.02), (.19, 1.10), (.12, 1.15), (-.08, 1.15), (-.10, 1.02), (-.05, .95), (-.05, .02)]
    K.plast(d, "drevo", [np.column_stack([hrana(k), np.full(len(h), KRUCHTA + z)]) for k, z in vrstvy], tm, obrat=True)
    # sloupky a vyřezávaná pole se zlatem
    t = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(h, axis=0).T))])
    kde = np.concatenate([np.linspace(.35, t[-1] - .35, 19)])
    bod = lambda s: np.array([np.interp(s, t, h[:, i]) for i in (0, 1)])            # noqa: E731
    for i, s in enumerate(kde):
        p, q = bod(s - .02), bod(s + .02)
        n = K._jed(np.array([-(q - p)[1], (q - p)[0]]))
        K.kvadr(d, "drevo", (*(p + n * .05), KRUCHTA + .12), q - p, (.20, .14, .82), tm)
        K.boule(d, "drevo", (*(p + n * .13), KRUCHTA - .28), (.13, .13, .17), 8, 5, tm)
        if i + 1 < len(kde):
            a, b = bod(s + .14) + n * .036, bod(kde[i + 1] - .14)
            n2 = K._jed(np.array([-(b - a)[1], (b - a)[0]]))
            b = b + n2 * .036
            ram = Ram(a - n2 * .0, b)
            ram = Ram(b, a) if ram.n @ n2 < 0 else ram
            w = ram.delka
            pole = box(.05, KRUCHTA + .24, w - .05, KRUCHTA + .86)
            K.vytlac(d, "drevo", ram, pole.difference(pole.buffer(-.045, join_style=2)), -.06, .0, sv)
            sx, sz = w / 2, KRUCHTA + .55
            mat, bz = ("zlato", None) if abs((a + b)[1] / 2 - OSA) < 3.2 else ("drevo", sv)
            K.vytlac(d, mat, ram, K.lalok(sx, sz, .085, 4, 45), -.055, .0, bz)
            for k in (-1, 1):
                t2 = np.linspace(0, 1, 18)
                a2, q2 = np.radians(90 + k * 90) - k * t2 * 1.5 * 2 * np.pi, .15 * (1 - .8 * t2)
                K.trubka(d, mat, ram.bod(sx + k * w * .24 + q2 * np.cos(a2), sz + q2 * np.sin(a2), -.03), .016, 5, bz)


# ---------------------------------------------------------------- presbytář

def presbytar(m, okna, VY):
    import katedrala as V
    d = m["presbytar"]
    vnitrni = Polygon([(PRES_X - 1.0, V.ZAVER[0][1]), *V.ZAVER[1:7], (PRES_X - 1.0, V.ZAVER[7][1])]).buffer(-.98, join_style=2)
    c = np.asarray(vnitrni.exterior.coords)[:-1]
    c = c if vnitrni.exterior.is_ccw else c[::-1]
    i = int(np.argmin(np.hypot(c[:, 0] - PRES_X, c[:, 1] + 5.35)))
    c = np.roll(c, -i, 0)                                                           # od jihozápadu kolem závěru k severozápadu
    c[0], c[-1] = (PRES_X, np.interp(PRES_X, [c[0, 0], c[1, 0]], [c[0, 1], c[1, 1]])), (PRES_X, c[-1, 1])
    m["presbytar"].rohy = c
    PROSTORY["presbytar"] = Polygon(c)
    z0, vrch = PRESBYTAR_Z, 21.0
    osa = c[1:-1]                                                                   # šest rohů závěru
    patky = [16.85, 20.95]
    J, N = (lambda x: float(np.interp(x, [c[0, 0], c[1, 0]], [c[0, 1], c[1, 1]]))), (lambda x: float(c[-1, 1]))
    pata = [(PRES_X + .05, J(PRES_X), .05), (PRES_X + .05, N(0), .05), *[(x, f(x), .05) for x in patky for f in (J, N)], *[(*p, .05) for p in osa]]
    S = vejir(pata, 16.4, 4.1, 4.85, 2.5)
    # stěny
    for j in range(len(c) - 1):
        ram = Ram(c[j + 1], c[j])                                                   # místnost je po pravé ruce
        diry = []
        for z in okna:
            if z["cast"] == "presbytar":
                s = z["ram"].bod(z["oblouk"].s, 0, .9)[:2]
                if abs((s - ram.a) @ ram.n) < .25 and 0 < (s - ram.a) @ ram.u < ram.delka:
                    diry.append(okno_zevnitr(m, "presbytar", z, ram, VY, .34, .30, "vitraz_svetla", 2))
        prostupy = []
        if j in (0, len(c) - 2):                                                    # dveře do sakristie a do kaple
            prostupy = [dvere_presbytare(d, ram, 19.6, j == 0)]
        stena(d, ram, box(0, z0, ram.delka, vrch), diry, prostupy, 3.15)
        K.lista(d, "kamen", ram, [(0, 3.15), (ram.delka, 3.15)], [(0, .10), (.05, .04), (.05, -.02), (0, -.05)], BILA)
    # svazkové přípory
    for x, y, _ in pata[2:]:
        j = np.argmin(np.hypot(c[:, 0] - x, c[:, 1] - y))
        ven = K._jed(np.array([24.6 if x > 24 else x, OSA - .15]) - (x, y))
        s = Smer((x, y), ven)
        for t, r, k in ((0, .15, .13), (-.19, .10, .06), (.19, .10, .06), (-.33, .07, .01), (.33, .07, .01)):
            p = s.bod(k, t)
            K.tocene(d, "kamen", (*p, 0), [(.02, 3.0), (r * .7, 3.15), (r * 1.25, 3.42), (r * 1.25, 3.5), (r, 3.6), (r, 17.2)], 10, (134, 118, 101))
    # klenba
    st = (24.62, OSA - .15)
    dk = m["klenba_presbytare"]
    X = [PRES_X + .05, *patky, None]
    cary, uzly, pasy = [], [], []
    a = [(X[0], J(X[0])), (X[0], N(0))]
    for x in patky + [None]:
        b = [(x, J(x)), (x, N(0))] if x else [tuple(osa[0]), tuple(osa[-1])]
        k = tuple(np.mean(a + b, 0))
        cary += [(p, k) for p in a + b]
        uzly.append(k)
        if x:
            pasy.append((b[0], b[1]))
        a = b
    pasy += [(tuple(osa[0]), st), (st, tuple(osa[-1]))]
    cary += [(tuple(p), st) for p in osa[1:-1]]
    for p, q in cary:
        zebro(dk, S, p, q, od=.12 if p not in uzly else 0)
    for p, q in pasy:
        zebro(dk, S, p, q, PAS)
    for p in uzly + [st]:
        svornik(dk, S, *p, .34, (170, 150, 120), .40, True)
    klenba(dk, S, Polygon(c).buffer(.06, join_style=2), cary + pasy, malby, bulka=.16, sit=.42)


def dvere_presbytare(d, ram, x, jizni):
    """Portálek s hřbetem do oslího hřbetu, kraby a kytkou."""
    import katedrala as V
    s = float((np.array([x, ram.a[1]]) - ram.a) @ ram.u)
    z0 = PRESBYTAR_Z
    o = Oblouk(s, 1.25, z0, z0 + 1.65, z0 + 2.45, 10)
    sed = (128, 122, 114)
    K.osteni(d, "kamen", ram, o, [(-.12, 0), (-.12, -.05), (-.05, -.08), (0, -.02), (.03, .06), (.09, .05), (.12, .14), (.16, .22)], sed, parapet=0)
    K.plocha(d, "drevo", ram, o.tvar(.15), .20, (98, 58, 36))
    for k in range(1, 6):
        K.vytlac(d, "zelezo", ram, box(s - .5 + k * .167 - .006, z0, s - .5 + k * .167 + .006, z0 + 1.8), .19, .2)
    V.nadprazi(d, ram, o, -.12, .12, .10, 5, .13, kyt=.75, barva=sed)
    return o.tvar(-.10)


# ---------------------------------------------------------------- Šternberská kaple a předsíně

KAPLE = [(14.5, -6.42), (14.5, -12.87), (19.72, -12.88), (21.88, -10.80), (21.95, -6.42)]


def kaple(m, okna, VY):
    d = m["kaple"]
    n = len(KAPLE)
    for i in range(n):
        ram = Ram(KAPLE[(i + 1) % n], KAPLE[i])
        diry = []
        for z in okna:
            if z["cast"] == "kaple":
                s = z["ram"].bod(z["oblouk"].s, 0, .55)[:2]
                if abs((s - ram.a) @ ram.n) < .3 and .3 < (s - ram.a) @ ram.u < ram.delka - .3:
                    diry.append(okno_zevnitr(m, "kaple", z, ram, VY, .16, .15, "vitraz_svetla", 3))
        prostup = [m["zed_vychod"].dira_kaple] if i == 0 else []
        if i == 0:
            v = Ram((14.5, -13.2), (14.5, -6.4))                                    # díra je změřená v téhle rovině
            posun = float((v.a - ram.a) @ ram.u)
            prostup = [affinity.translate(prostup[0], posun, 0)]
        stena(d, ram, box(0, 0, ram.delka, 11), diry, prostup, barva=(182, 164, 138))
    paty = [*KAPLE, (17.2, -6.42), (17.1, -12.87)]
    S = vejir([(*p, .03) for p in paty], 5.7, 4.6, 3.6, 2.2)
    C = (18.45, -9.55)
    ring = [(C[0] + 1.75 * np.cos(w), C[1] + 1.75 * np.sin(w)) for w in np.radians(np.arange(6) * 60 + 30)]
    cary = [(a, b) for a, b in zip(ring, ring[1:] + ring[:1])] + [(r, C) for r in ring]
    for p in paty:
        for r in sorted(ring, key=lambda q: np.hypot(q[0] - p[0], q[1] - p[1]))[:2]:
            cary.append((p, r))
    dk = m["klenba_kaple"]
    for p, q in cary:
        zebro(dk, S, p, q, barva=(158, 138, 112), krok=.3)
    for r in ring:
        svornik(dk, S, *r, .16, (158, 138, 112))
    klenba(dk, S, Polygon(KAPLE).buffer(.05, join_style=2), cary, zakoureni(27), sit=.45)
    # visutý svorník uprostřed: hvězda žeber sbíhající dolů
    z = float(S(*C))
    for w in np.radians(np.arange(6) * 60 + 30):
        t = np.linspace(0, 1, 9)
        r = 1.45 * (1 - t) ** 1.7 + .10
        K.trubka(dk, "kamen", np.column_stack([C[0] + r * np.cos(w), C[1] + r * np.sin(w), z - .15 - 2.3 * t]), .065, 7, (158, 138, 112))
    K.tocene(dk, "kamen", (*C, z - 2.9), [(.02, 0), (.10, .06), (.24, .20), (.26, .34), (.16, .46), (.10, .7)], 12, (158, 138, 112))
    for x, y in paty:
        ven = K._jed(np.array(C) - (x, y))
        pripora(d, *Smer((x, y), ven).bod(.05, 0), 0, 6.6, .12, (160, 140, 114))
    K.rovina(m["podlaha"], "podlaha", [(12.4, -7.6, .002), (12.4, -10.2, .002), (14.6, -10.2, .002), (14.6, -7.6, .002)], ven=(0, 0, 1))
    K.rovina(m["podlaha"], "podlaha", [(*p, 0) for p in KAPLE], (140, 126, 108), ven=(0, 0, 1))


def _podlaha_predsine(d, obrys, z0):
    """Podlaha končí pod dveřmi a zvenku je z ní vidět nízký práh."""
    p = obrys.buffer(.28, join_style=2)
    c = np.asarray(p.exterior.coords)[:-1]
    K.hranol(d, "podlaha", c if p.exterior.is_ccw else c[::-1], z0 - .5, z0, (132, 118, 100))


def predsine(m, nadsvetliky, VY):
    """Jižní trojboká a severní obdélná předsíň zevnitř."""
    import katedrala as V
    d = m["predsine"]
    # jižní
    z0, vrch = V.SIN_J - V.PODLAHA, 5.15
    L, Hb, R = (-10.3, -16.7), (-6.7, -20.0), (-3.1, -16.4)
    yz = lambda x: V.A[1] + (x - V.A[0]) * (V.B[1] - V.A[1]) / (V.B[0] - V.A[0])     # noqa: E731
    obrys = Polygon([(-10.3, -12.0), L, Hb, R, (-3.1, -12.0)]).buffer(-.97, join_style=2)
    obrys = obrys.intersection(Polygon([(-30, yz(-30)), (30, yz(30)), (30, -40), (-30, -40)]))
    c = np.asarray(obrys.exterior.coords)[:-1]
    c = c if obrys.exterior.is_ccw else c[::-1]
    for a, b in zip(c, np.roll(c, -1, 0)):
        ram = Ram(b, a)
        if abs((a + b)[1] / 2 - yz((a + b)[0] / 2)) < .05:
            continue                                                                # líc zdi lodi je v modelu zvenku
        diry = []
        for z in nadsvetliky:
            s = z["ram"].bod(z["oblouk"].s, 0, .97)[:2]
            if z["cast"] == "predsin_j" and abs((s - ram.a) @ ram.n) < .1 and 0 < (s - ram.a) @ ram.u < ram.delka:
                diry.append(okno_zevnitr(m, "predsine", z, ram, VY, .02, .02, "vitraz_svetla", 2))
                u = float((s - ram.a) @ ram.u)
                otvor = box(u - .85, z0, u + .85, float(VY(2.96)))
                K.boky(d, "kamen", ram, otvor, 0, .26, ven=False)
                diry.append(otvor)
        stena(d, ram, box(0, z0, ram.delka, vrch), diry)
    PROSTORY["predsin_j"] = obrys
    _podlaha_predsine(m["podlaha"], obrys, z0)
    stred = (-6.7, -16.0)
    S = vejir([(*p, .02) for p in c], 3.3, 1.75, 2.6, 2.2)
    cary = [(tuple(p), stred) for p in c]
    for p, q in cary:
        zebro(d, S, p, q, barva=(150, 132, 108))
    svornik(d, S, *stred, .2, (150, 132, 108))
    klenba(d, S, obrys.buffer(.05, join_style=2), cary, zakoureni(41), sit=.45)
    # severní
    z0 = V.SIN_S - V.PODLAHA
    x0, x1, y0, y1 = -10.75, -2.55, float(np.interp(-6.7, [V.D[0], V.C[0]], [V.D[1], V.C[1]])), 15.52
    s_ram, xs = Ram((x1, y1), (x0, y1)), [x0, (x0 + x1) / 2, x1]
    S0 = Ram((-1.8, 16.4), (-11.5, 16.4))
    s_in = Ram((x0, y1), (x1, y1))
    PROSTORY["predsin_s"] = box(x0, y0, x1, y1)
    diry = []
    for s in (2.55, 7.05):
        u = float((S0.bod(s, 0)[:2] - s_ram.a) @ s_ram.u)
        hor = Oblouk(s, 1.5, 2.0, 3.05, 4.02, 8).tvar()
        t = box(s - .75, float(V.VY(2.48)), s + .75, 2.8).union(hor)
        b = np.asarray(t.exterior.coords)
        diry.append(Polygon(np.column_stack([b[:, 0] - s + u, VY(b[:, 1])])).buffer(0))
        K.boky(d, "kamen", s_in, zrcadli(diry[-1], x1 - x0), 0, .12, ven=False)
    stena(d, s_in, box(0, z0, x1 - x0, vrch), [], [zrcadli(t, x1 - x0) for t in diry])
    for a, b in (((x1, y1), (x1, y0)), ((x0, y0), (x0, y1))):
        stena(d, Ram(a, b), box(0, z0, y1 - y0, vrch))
    _podlaha_predsine(m["podlaha"], box(x0, y0, x1, y1), z0)
    konzola(d, Smer((xs[1], y1), (0, -1)), 3.12, .22, (150, 132, 108))
    rohy = [(x0, y0), (x1, y0), (x1, y1), (xs[1], y1), (x0, y1)]                    # uprostřed jižní strany je portál, tam klenba pilíř nemá
    S = vejir([(*p, .02) for p in rohy], 3.2, 1.75, 2.75, 2.2)
    k = [(xs[1] - 1.75, 14.1), (xs[1] + 1.75, 14.1), (xs[1], 13.75)]
    cary = [(rohy[0], k[0]), (rohy[4], k[0]), (rohy[3], k[0]), (rohy[1], k[1]), (rohy[2], k[1]), (rohy[3], k[1]), (k[0], k[2]), (k[2], k[1]), (rohy[3], k[2])]
    for p in k:
        svornik(d, S, *p, .16, (150, 132, 108))
    for p, q in cary:
        zebro(d, S, p, q, barva=(150, 132, 108))
    klenba(d, S, box(x0 - .05, y0 - .02, x1 + .05, y1 + .05), cary, zakoureni(43), sit=.45)


# ---------------------------------------------------------------- podlahy

def podlahy(m):
    d = m["podlaha"]
    x0, x1 = ZX - .05, VX + .1
    K.rovina(d, "podlaha", [(x0 - .55, y_jih(x0) - .1, 0), (x1, y_jih(x1) - .1, 0), (x1, y_sever(x1) + .1, 0), (x0, y_sever(x0) + .1, 0)], ven=(0, 0, 1))
    K.rovina(d, "podlaha", [(ZX - .56, -1.7, .001), (ZX, -1.7, .001), (ZX, .7, .001), (ZX - .56, .7, .001)], ven=(0, 0, 1))
    K.rovina(d, "podlaha", [(ZX - .56, -1.7, -.4), (ZX - .56, .7, -.4), (ZX - .56, .7, 0), (ZX - .56, -1.7, 0)], ven=(-1, 0, 0))
    # vyvýšený presbytář: tři schody přes celou šířku vítězného oblouku
    c = m["presbytar"].rohy
    a = Polygon([(PRES_X - .1, -4.42), (PRES_X - .1, 3.30), (10.55, 3.30), (10.25, 2.4), (10.05, OSA), (10.25, -3.5), (10.55, -4.42)])
    for i in range(3):
        t = a.buffer(-.34 * i, join_style=2).union(box(12.0, -4.42, PRES_X, 3.30))
        p = np.asarray(t.exterior.coords)[:-1]
        p = p if t.exterior.is_ccw else p[::-1]
        K.hranol(d, "dlazdice", p, .15 * i - .02, .15 * (i + 1), (70, 72, 70))
    K.rovina(d, "dlazdice", [(*p, PRESBYTAR_Z) for p in Polygon(c).buffer(.08, join_style=2).exterior.coords[:-1]], ven=(0, 0, 1))


# ---------------------------------------------------------------- na co se naráží

def _teleso(d, tvar, z0, z1):
    """Svislé stěny a vrch nad půdorysem, který může mít díry."""
    for p in K.mnohouhelniky(tvar):
        b, t = K.trojuhelniky(p)
        d.pridej("kvadry", np.column_stack([b, np.full(len(b), z1)]), np.tile([0.0, 0, 1], (len(b), 1)), b, t)
        for kruh, ven in [(p.exterior, True), *[(i, False) for i in p.interiors]]:
            c = np.asarray(kruh.coords)
            c = c if kruh.is_ccw == ven else c[::-1]
            for a, e in zip(c[:-1], c[1:]):
                u = e - a
                n = np.array([u[1], -u[0], 0]) / max(np.hypot(*u), 1e-9)
                L = np.hypot(*u)
                d.pridej("kvadry", np.array([[*a, z0], [*e, z0], [*e, z1], [*a, z1]]), np.tile(n, (4, 1)), np.array([[0, -z0], [L, -z0], [L, -z1], [0, -z1]]), np.array([[0, 1, 2], [0, 2, 3]]))


def mistnosti():
    """(místnosti, průchody mezi nimi) jako půdorysy. Volat až po postav(), část rozměrů si pamatuje z ní."""
    x0, x1, x2 = ZX, *PILIR
    r = [Polygon([(x2, y_jih(x2)), (VX, y_jih(VX)), (VX, y_sever(VX)), (x2, y_sever(x2))]), PROSTORY["presbytar"], Polygon(KAPLE), PROSTORY["predsin_j"], PROSTORY["predsin_s"],
         box(x0, 5.55, x1, y_sever(-23)), box(x0, -4.60, x1, 3.60).difference(box(x0 - 1, .98, -25.25, 4)), box(x0, y_jih(-23), x1, -6.45)]
    pr = [box(x1 - .02, y - w / 2, x2 + .02, y + w / 2) for y, w in ((8.67, 3.0), (-.45, 5.3), (-9.5, 3.0))] + [box(-25.35, y - .02, -22.25, v + .02) for y, v in ((3.60, 5.55), (-6.45, -4.60))]
    pr += [box(VX - .02, -10.1, 14.52, -7.7), PROSTORY["portal_sever"], PROSTORY["portal_jih"]]
    return r, pr


def podlozi():
    """Silné bloky v podlahách jako kvádry (x0, y0, x1, y1, spodek a vrch nad Z0). Podlaha je jen tenká plocha: rychlý úlomek by jí propadl
    a drobné kousky by se na ní pořád chvěly. Vrch je proto 3 mm nad ní. Ve hře se o bloky zastaví jen úlomky.
    Poslední leží hluboko pod celou stavbou a zachytí, co propadlo zdí nebo zemí venku."""
    import katedrala as V
    r, pr = mistnosti()
    vysky = [0, PRESBYTAR_Z, 0, V.SIN_J - V.PODLAHA, V.SIN_S - V.PODLAHA] + [0] * (len(r) - 5 + 6)
    ven = [(*p.buffer(.35, join_style=2).bounds, -1.0, V.PODLAHA + z + .003) for p, z in zip(r + pr[:6] + [OBLOUK], vysky + [0])]
    return ven + [(-36.0, -26.0, 36.0, 24.0, -3.0, -1.0)]


OBLOUK = box(VX - .02, OSA - 3.85, PRES_X + .02, OSA + 3.85)         # vítězný oblouk je otevřený až nahoru


def sloupy_pudorys():
    p = [Point(x, y).buffer(R_SLOUP + .13, 5) for x in SLOUPY_X for y in (SEVER, JIH)]
    for y in (SEVER, JIH):
        w = np.linspace(-np.pi / 2, np.pi / 2, 9)
        p.append(Polygon([(PILIR[1] - .05, y - 1.05), *[(-18.1 + 1.07 * np.cos(q), y + 1.05 * np.sin(q)) for q in w], (PILIR[1] - .05, y + 1.05)]))
    return p


def kolize_vnitrku(d):
    """Podlahy, schody, sloupy a vybavení, do kterého se naráží. Výšky nad podlahou lodi, na výšky nad Z0 je posune volající."""
    import katedrala as V
    import katedrala_vybaveni as W
    r, pr = mistnosti()
    dole = -4.1
    zjih, zsev = V.SIN_J - V.PODLAHA, V.SIN_S - V.PODLAHA
    _teleso(d, unary_union([r[0], *r[2:3], *r[5:], *pr[:6], OBLOUK]).buffer(.35, join_style=2), dole, 0)
    for predsin, z, jmeno in (("predsin_j", zjih, "jih"), ("predsin_s", zsev, "sever")):
        _teleso(d, unary_union([PROSTORY[predsin].buffer(.28, join_style=2), PROSTORY["portal_" + jmeno]]), dole, z)
        for schod, v in PROSTORY["schody_" + jmeno]:
            _teleso(d, schod, dole, v)
        _teleso(d, PROSTORY[predsin].buffer(.5, join_style=2), 5.2, 5.6)              # strop předsíně
    a = Polygon([(PRES_X - .1, -4.42), (PRES_X - .1, 3.30), (10.55, 3.30), (10.25, 2.4), (10.05, OSA), (10.25, -3.5), (10.55, -4.42)])
    for i in range(3):
        _teleso(d, a.buffer(-.34 * i, join_style=2).union(box(12.0, -4.42, PRES_X, 3.30)), dole, .15 * (i + 1))
    _teleso(d, PROSTORY["presbytar"].buffer(.3, join_style=2), dole, PRESBYTAR_Z)
    for p in sloupy_pudorys() + [Point(x, y).buffer(r, 2) for x, y, r in PRIPORY]:
        _teleso(d, p, -.05, 17.0)
    x2 = PILIR[1]
    _teleso(d, Polygon([(x2 - 8, 3.6), (x2, 3.6), (x2, y_sever(x2)), *hrana(.1), (x2, y_jih(x2)), (x2, -4.6), (x2 - 8, -4.6)]).buffer(0), KRUCHTA - .8, KRUCHTA)
    for p, z0, z1 in W.prekazky():
        _teleso(d, Polygon(p), z0, z1)


# ---------------------------------------------------------------- celek

def strana_okna(z):
    """Ke které zdi haly okno patří."""
    n, s = z["ram"].n, z["ram"].bod(z["oblouk"].s, 0)[:2]
    if n[1] < -.7:
        return "J" if s[0] > PILIR[1] else "J_vezice"
    return "S" if n[1] > .7 else "V" if n[0] > .7 else "Z"


class Casti(dict):
    """Každý kus vnitřku je samostatný model: osvětlení v Unrealu si s menšími díly poradí líp než s jedním velkým."""
    def __missing__(self, jmeno):
        self[jmeno] = Dilo(BARVY)
        return self[jmeno]


def postav(zevnitr):
    """Vrátí {jméno: Dilo} ve skutečných výškách nad Z0."""
    import katedrala as V
    PROSTORY.clear()
    PRIPORY.clear()
    m = Casti()
    H = lambda z: V.prevod(z, V.VYSKY_HALY) - V.PODLAHA                             # noqa: E731
    VY = lambda z: V.prevod(z, V.VYSKY_VYCHODU) - V.PODLAHA                         # noqa: E731
    okna = [z | dict(strana=strana_okna(z)) for z in zevnitr if z["ram"].bod(z["oblouk"].s, 0)[0] is not None]
    zdi_haly(m, okna, H)
    klenby_haly(m)
    podvezi(m, okna, H)
    kruchta(m)
    presbytar(m, okna, VY)
    kaple(m, okna, VY)
    predsine(m, okna, VY)
    podlahy(m)
    for d in m.values():
        d.presun(lambda b, n: (b + [0, 0, V.PODLAHA], n))
    return dict(m)
