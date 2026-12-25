"""Katedrála sv. Bartoloměje v Plzni: vnějšek stavby podle měření a fotek, dveře a tvar na narážení.

    python pamatky/katedrala.py

Vnitřek je v katedrala_vnitrek.py a jeho vybavení v katedrala_vybaveni.py, tenhle skript je pustí sám.

Místní osy: x po ose kostela k východu (k presbytáři), y k severu, z nahoru od výšky Z0. Všechno v metrech.
Odkud co je:
- obrys, opěráky, hřebeny a výška věže jsou z 3D modelu města Plzně (obrys sedí na decimetry),
- členění oken, římsy a střílny jsou z půdorysů a řezů bakalářské práce a z fotek, u kterých je dopočítané stanoviště,
- výšky říms, oken a portálu drží společné vyrovnání tří fotek proti střechám z dat města a dlažbě z terénu ČÚZK (odhad přesnosti 2 až 3 dm),
- drobné tesané kusy (kružby, fiály, kraby, sochy, vyřezávané dveře) jsou vymodelované podle vzhledu na fotkách, nejsou změřené.
Fotky sloužily jen jako předloha, seznam autorů je v pamatky/zdroje.json.
"""
import json
import sys
from pathlib import Path

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kamenik as K  # noqa: E402
import katedrala_vnitrek as uvnitr  # noqa: E402
import katedrala_vybaveni as vybaveni  # noqa: E402
import strepy  # noqa: E402
from kamenik import Dilo, Oblouk, Ram, Smer  # noqa: E402

VYSTUP = K.KOREN / "vystup" / "pamatky"
# kde stavba stojí: posun od středu mapy k východu a severu, pootočení osy x (stupně, kladně proti hodinám) a nadmořská výška nuly
KDE = dict(vychod=-359.763, sever=-22.712, otoceni=-13.54, z0=310.68, objekt="100681")

BARVY = dict(kvadry=(141, 119, 100), zdivo=(138, 117, 99), kamen=(115, 101, 91), omitka=(200, 196, 187), bridlice=(60, 61, 63), plech=(142, 184, 161), drevo=(104, 58, 34),
             sklo=(58, 58, 58), zelezo=(38, 38, 41), zlato=(208, 160, 62), tma=(15, 14, 14))
JIZNI = BARVY | dict(kvadry=(160, 142, 123), kamen=(133, 119, 107))
VEZ = BARVY | dict(kvadry=(137, 116, 97), zdivo=(137, 116, 96), kamen=(99, 86, 78))
ZACERNALA = BARVY | dict(kvadry=(118, 102, 88), kamen=(92, 80, 72))       # Šternberská kaple má na kružbách a fiálách nejvíc sazí
KRYTINA = (108, 114, 104)                   # zašedlý plech na předsíních

SOKL = 3.9                                  # vrch hlavní soklové římsy, běží kolem celé stavby
OKAP = 27.35

# Nula dat města leží 2 až 3 m pod dlažbou náměstí. Většina výšek v tomhle souboru je kresebná: odečtená z fotek s nulou u dlažby.
# Na skutečnou výšku nad Z0 je převádějí tyhle tabulky (kresebná, skutečná), od okapu nahoru už se nemění nic.
VYSKY_HALY = ((-1.2, .85), (0, 2.15), (1.22, 3.50), (2.95, 5.05), (3.9, 6.12), (9.6, 11.56), (16.95, 17.99), (24.4, 24.84), (27.35, 27.35))
VYSKY_VYCHODU = ((-1.2, .85), (0, 2.15), (1.22, 3.50), (2.95, 5.05), (3.9, 6.12), (10.0, 11.30), (14.02, 14.95), (19.2, 19.40), (22.2, 22.30), (24.4, 24.40))


def prevod(z, tabulka, zpet=False):
    """Kresebná výška na skutečnou, `zpet` obráceně."""
    a, b = np.array(tabulka, float).T[::-1 if zpet else 1]
    z = np.asarray(z, float)
    v = np.where(z <= a[0], z - a[0] + b[0], np.where(z >= a[-1], z - a[-1] + b[-1], np.interp(z, a, b)))
    return float(v) if v.ndim == 0 else v


ZEVNITR = []                                # okna a nadsvětlíky, kterými je vidět dovnitř: postaví z nich vnitřní stranu katedrala_vnitrek.py
DVERE = []                                  # [(rovina, střed, šířka, spodek, vrch)] ve skutečných výškách: otvory, kterými se chodí
KRIDLA = {}                                 # křídla dveří, která se ve hře otevírají: {jméno: (Dilo, závěs, směr otevírání)}


def H(z):
    """Skutečná výška nad Z0 na kresebnou, pro halu a věž."""
    return prevod(z, VYSKY_HALY, True)


def VY(z):
    """Totéž pro východní část, kapli a předsíně."""
    return prevod(z, VYSKY_VYCHODU, True)


def do_skutecnych(d, tabulka):
    """Přepočítá výšky hotového kusu a podle toho nakloní i normály."""
    def posun(b, n):
        z = b[:, 2]
        k = (prevod(z + .01, tabulka) - prevod(z - .01, tabulka)) / .02
        n = np.column_stack([n[:, 0], n[:, 1], n[:, 2] / k])
        return np.column_stack([b[:, :2], prevod(z, tabulka)]), n / np.linalg.norm(n, axis=1, keepdims=True).clip(1e-9)
    d.presun(posun)


def tabulka_okna(z):
    """Převodní tabulka výšek pro část stavby, do které okno patří."""
    return VYSKY_HALY if z["cast"] in ("hala", "vez") else VYSKY_VYCHODU


class Spina:
    """Kámen je u země a pod okapem tmavší."""
    vysky = (.1, 1.4, 4.0, 9.0, 21.0, 25.5)

    def __call__(self, z):
        return np.interp(z, (-1, .1, 1.4, 4.0, 9.0, 21.0, 25.5, 28), (.55, .70, .84, .94, 1.0, 1.02, .97, .88))


SPINA = Spina()


PODLAHA = 2.92                              # výška podlahy lodi nad Z0: o kousek výš než zem kolem hlavního portálu
SIN_J, SIN_S = 2.66, 2.66                   # podlahy jižní a severní předsíně, kousek nad zemí pod nimi. Do lodi se z nich stoupá po dvou schodech
SCHOD_J, SCHOD_S = 2.46, 2.50               # schod venku před dveřmi předsíní
# prahy dveří (místní x, y před dveřmi a skutečná výška), hlídá je kontrola: portál, jižní a severní předsíň, první schod sakristie
PRAHY = [(-28.9, -.5, PODLAHA), (-8.9, -18.9, SCHOD_J), (-4.5, -18.9, SCHOD_J), (-4.35, 17.0, SCHOD_S), (-8.85, 17.0, SCHOD_S), (18.05, 13.9, 2.32)]


# ---------------------------------------------------------------- společné kusy

def pod(smer, r, w, z=.6):
    """Půdorys opěráku."""
    return Polygon([smer.bod(-z, -w / 2), smer.bod(r, -w / 2), smer.bod(r, w / 2), smer.bod(-z, w / 2)])


def obvod(d, tvary, z, profil, material="kamen", bez=(), barva=None):
    """Římsa nebo sokl kolem spojeného půdorysu, vynechá místa `bez`."""
    for p in K.mnohouhelniky(unary_union(tvary)):
        c = list(p.exterior.coords)
        c = c if p.exterior.is_ccw else c[::-1]
        cara = LineString(c)
        zbylo = cara.difference(unary_union(bez)) if bez else cara
        if zbylo.equals(cara):
            K.tahni(d, material, c, z, profil, True, barva)
            continue
        casti = [np.asarray(g.coords) for g in getattr(zbylo, "geoms", [zbylo])]
        if len(casti) > 1 and np.allclose(casti[0][0], casti[-1][-1]):       # začátek a konec obrysu patří k sobě
            casti = [np.vstack([casti[-1], casti[0][1:]])] + casti[1:-1]
        for k in casti:
            if np.hypot(*np.diff(k, axis=0).T).sum() > .05:
                K.tahni(d, material, k, z, profil, False, barva)


def zed(d, ram, tvar, okna=(), posun=0.0, barva=None, pasy=SPINA, material="kvadry"):
    diry = unary_union([o[1] for o in okna]) if okna else Polygon()
    lemy = unary_union([o[0] for o in okna]).difference(diry).intersection(tvar) if okna else Polygon()
    K.plocha(d, material, ram, tvar.difference(lemy).difference(diry), 0, barva, posun, pasy=pasy)
    K.plocha(d, "kamen", ram, lemy, 0, None if barva is None else np.asarray(barva) * .9, posun, pasy=pasy)


PROFIL = [(-.08, 0), (-.08, -.03), (-.055, -.065), (-.01, -.07), (.03, -.04), (.04, .03), (.11, .07), (.13, .18), (.19, .30), (.20, .42)]


def okno(d, skla, ram, s, sklo, parapet, pata, vrchol, kresba, kraj=.25, hl=.50, tesat=.30, profil=PROFIL, prut=.11, zeleza=1.05, barva_skla=None, dilku=12, ozub=.42, **k):
    """Lomené okno: profilované ostění, kamenná kružba a sklo. `sklo` je šířka skla, parapet, pata a vrchol jsou na líci zdi. Vrátí (tesaný lem, díra ve zdi)."""
    o = Oblouk(s, sklo + 2 * kraj, parapet, pata, vrchol, dilku)
    K.osteni(d, "kamen", ram, o, [(a * kraj / .25 if a > 0 else a, h * hl / .5 if h > 0 else h) for a, h in profil] + [(kraj, hl), (kraj, hl + .28)])
    zdvih = hl * 1.1
    zv = pata + np.sqrt((o.r - kraj) ** 2 - o.c ** 2)
    K.kruzba(skla, ram, o, kraj, zdvih, hl + .04, kresba(s, sklo, parapet + zdvih, pata, zv) if kresba else [], prut, .17, zeleza=zeleza, barva_skla=barva_skla, zevnitr=ZEVNITR, **k)
    return K.lem(o, tesat, ozub), o.tvar(-.08)


def dily(s, w, n, z0, zp, prut=.10, kraj=.06):
    """Svislé díly okna: [(střed, šířka)] a jejich tvary."""
    q = (w - 2 * kraj - (n - 1) * prut) / n
    stredy = [s - w / 2 + kraj + q / 2 + i * (q + prut) for i in range(n)]
    return stredy, q, [K.dil_okna(x, q, z0 + .06, zp) for x in stredy]


def kresba_sit(n, posun=.1):
    """Síťová kružba nad n díly (velká okna haly)."""
    def tvary(s, w, z0, zp, zv):
        x, q, dl = dily(s, w, n, z0, zp + posun)
        k = w / n
        for i in range(9):
            for j in range(-n, n + 1):
                xx = s + (j + (.5 if (i + n) % 2 else 0)) * k
                if abs(xx - s) < w / 2 + .1:
                    dl.append(K.sitka(xx, zp + posun + k * (1.42 + i * .93), k * .96, k * 1.86))
        return dl
    return tvary


def kresba_zapad(s, w, z0, zp, zv):
    """Západní okno: šest dílů ve třech dvojicích, nad nimi dvě velká kola."""
    x, q, dl = dily(s, w, 6, z0, zp - .75, .11)
    h = zv - zp
    for i in range(3):
        dl.append(K.lalok(s + (i - 1) * w / 3, zp + .30, .40, 3, 90, .15))
    for z in (-1, 1):
        cx, cz = s + z * w * .215, zp + h * .47
        kolo = affinity.scale(Point(cx, cz).buffer(.80, 20), 1.0, .80)
        for u in (90, 210, 330):
            a = np.radians(u)
            dl.append(affinity.rotate(K.sitka(cx + .40 * np.cos(a), cz + .31 * np.sin(a), .42, .74, .5), u - 90 + 90, origin="center").intersection(kolo))
    dl.append(K.lalok(s, zp + h * .80, .36, 3, 90, .25))
    return dl


def kresba_osm(s, w, z0, zp, zv):
    """Velké jižní okno: osm dílů ve skupinách 2, 4, 2, v půlce výšky příčka."""
    x, q, dl = dily(s, w, 8, z0, zp - .30, .10)
    pricka = box(s - w, 15.55, s + w, 15.72)
    dl = [p for t in dl for p in K.mnohouhelniky(t.difference(pricka))]
    h = zv - zp
    for z in (-1, 1):
        dl.append(K.lalok(s + z * w * .375, zp + .62, .40, 3, 90, .12))
        dl.append(K.lalok(s + z * w * .125, zp + .50, .34, 3, 90, .12))
        kolo = Point(s + z * w * .268, zp + h * .47).buffer(.50, 18)
        dl += [K.mechyr(s + z * w * .268 + .16, zp + h * .47 + .20, .17, .55, 200).intersection(kolo), K.mechyr(s + z * w * .268 - .16, zp + h * .47 - .20, .17, .55, 20).intersection(kolo)]
    dl.append(K.lalok(s, zp + 1.30, .48, 4, 90, .1))
    for i in range(5):                                    # růžice nahoře
        a = np.radians(90 + 72 * i)
        dl.append(K.lalok(s + .52 * np.cos(a), zp + h * .66 + .52 * np.sin(a), .30, 4, 90 + 72 * i))
    dl.append(K.lalok(s, zp + h * .66, .17, 4))
    dl.append(K.lalok(s, zp + h * .905, .22, 3, 90))
    return dl


def kresba_dva(s, w, z0, zp, zv):
    """Úzké okno presbytáře: dva díly a nad nimi čtyřlist."""
    x, q, dl = dily(s, w, 2, z0, zp - .15, .11)
    return dl + [K.lalok(s, zp + w * .52, w * .25, 4, 45), K.sitka(s, zp + (zv - zp) * .80, w * .2, w * .38)]


def kresba_male(s, w, z0, zp, zv):
    x, q, dl = dily(s, w, 2, z0, zp - .10, .09, .05)
    return dl + [K.lalok(s, zp + (zv - zp) * .50, w * .23, 3, 90, .1)]


def kresba_plameny(s, w, z0, zp, zv):
    """Plaménková kružba Šternberské kaple."""
    x, q, dl = dily(s, w, 3, z0, zp - .10, .09, .05)
    k = w / 1.75
    return dl + [K.mechyr(s - .42 * k, zp + .72 * k, .19 * k, .62 * k, 52), K.mechyr(s + .38 * k, zp + .62 * k, .17 * k, .60 * k, 100), K.mechyr(s + .02, zp + .52 * k, .15 * k, .52 * k, 118),
                 K.mechyr(s + .10, zp + 1.42 * k, .14 * k, .45 * k, 120), K.lalok(s - .62 * k, zp + .34 * k, .13 * k, 3)]


def strilna(d, ram, u, z0, z1, w=.42, hl=.45, ramek=True, vypln="tma", lic=.16):
    """Úzké obdélné okénko s tesaným rámem."""
    t = box(u - w / 2, z0, u + w / 2, z1)
    K.boky(d, "kamen", ram, t, 0, hl, ven=False)
    K.plocha(d, vypln, ram, t, hl * .75)
    if ramek and vypln == "sklo":
        K.vytlac(d, "zelezo", ram, t.difference(unary_union([box(u - w / 2 + .03, z0 + .03 + i * (z1 - z0) / 3, u + w / 2 - .03, z0 - .01 + (i + 1) * (z1 - z0) / 3) for i in range(3)])), hl * .70, hl * .75)
    return t.buffer(lic, join_style=2), t


def skok_rimsy(d, ram, s, sirka, dole, z=SOKL, barva=None):
    """Soklová římsa, která u okna klesne pod parapet."""
    v = K.rimsa(.13, .24)
    a = sirka / 2
    K.lista(d, "kamen", ram, [(s - a - .30, z - .24), (s - a, z - .24), (s - a, dole - .24), (s + a, dole - .24), (s + a, z - .24), (s + a + .30, z - .24)], v, barva)


def male_okno(d, skla, ram, s, parapet=2.95, pata=6.75, vrchol=8.2, sklo=1.35):
    """Okno v přízemí věže a jihozápadní věžice (dva díly, kolem uskočená římsa)."""
    skok_rimsy(d, ram, s, sklo + 1.35, parapet)
    return okno(d, skla, ram, s, sklo, parapet, pata, vrchol, kresba_male, .30, .55, .30, prut=.09)


def dvere(d, ram, s, sirka, z0, vyska, hloubka, kridel=2, zdobene=True, barva=None, horni=None, vyrez=None, klika=.38):
    """Dubové dveře s rámy, vyřezávanými výplněmi, pásy a hřeby."""
    b = np.asarray(d.barvy["drevo"] if barva is None else barva, float)
    q = sirka / kridel
    tvar = box(s - sirka / 2, z0, s + sirka / 2, z0 + vyska)
    if horni is not None:
        tvar = tvar.union(horni)
    if vyrez is not None:
        tvar = tvar.intersection(vyrez)
    K.plocha(d, "drevo", ram, tvar, hloubka, b * .62)
    vyplne = []
    for i in range(kridel):
        x0 = s - sirka / 2 + i * q
        for a, c in ((.05, .20), (.23, .56), (.60, .95)):
            vyplne.append(box(x0 + q * .16, z0 + vyska * a, x0 + q * .84, z0 + vyska * c))
    ramy = tvar.difference(unary_union(vyplne)).difference(unary_union([box(s - sirka / 2 + i * q - .008, z0, s - sirka / 2 + i * q + .008, z0 + vyska) for i in range(1, kridel)]))
    K.vytlac(d, "drevo", ram, ramy, hloubka - .045, hloubka, b)
    for v in vyplne if zdobene else ():
        x0, a, x1, c = v.bounds
        sx, sz, w, h = (x0 + x1) / 2, (a + c) / 2, x1 - x0, c - a
        K.vytlac(d, "drevo", ram, v.buffer(-.035, join_style=2).difference(v.buffer(-.055, join_style=2)), hloubka - .02, hloubka, b * .9)
        ozdoba = [K.lalok(sx, sz + k * h * .24, min(w, h) * .27, 4, 45) for k in ((0,) if h < w * 1.5 else (-1, 0, 1))]
        ozdoba += [K.mechyr(sx + z * w * .12, sz + k * h * .36, w * .07, w * .32, 90 - z * 55 if k > 0 else 270 + z * 55) for z in (1, -1) for k in (1, -1)]
        K.vytlac(d, "drevo", ram, unary_union(ozdoba).intersection(v.buffer(-.07)).simplify(.003), hloubka - .022, hloubka, b * .82)
    for i in range(kridel):                               # hřeby po rámech
        x0 = s - sirka / 2 + i * q
        for x in (x0 + q * .08, x0 + q * .92):
            for z in np.arange(z0 + .15, z0 + vyska - .05, .24):
                K.boule(d, "zelezo", ram.bod(x, z, hloubka - .047), .016, 5, 3, (150, 148, 142))
    for i in range(kridel):
        x = s + (.10 if i else -.10) if kridel > 1 else s + sirka * klika
        K.vytlac(d, "zelezo", ram, unary_union([Point(x, z0 + vyska * .36).buffer(.045, 6), box(x - .02, z0 + vyska * .31, x + .02, z0 + vyska * .42)]), hloubka - .075, hloubka - .04, (150, 148, 142))


def kridla(jmeno, ram, s, sirka, z0, vyska, hloubka, tabulka, zdobene=True, barva=None, horni=None, tlouska=.07):
    """Dvoukřídlé dveře, které se dají otevřít: každé křídlo je zvlášť, se závěsem v nule a zdobené z obou stran."""
    q, k = sirka / 2, .045
    vrch = z0 + vyska if horni is None else horni.bounds[3]
    DVERE.append((ram, s, sirka, prevod(z0, tabulka), prevod(vrch, tabulka)))
    for i, strana in enumerate("lp"):
        d, x0 = Dilo(BARVY), s - q + i * q
        vyrez = box(x0 + .004, -9, x0 + q - .004, 99)
        dvere(d, ram, x0 + q / 2, q, z0, vyska, hloubka, 1, zdobene, barva, horni, vyrez, -.38 if i else .38)
        L = ram.delka
        zada = Ram(ram.bod(L, 0, hloubka + tlouska + k)[:2], ram.bod(0, 0, hloubka + tlouska + k)[:2])
        otoc = lambda t: affinity.scale(t, -1, 1, origin=(L / 2, 0))         # noqa: E731
        dvere(d, zada, L - x0 - q / 2, q, z0, vyska, k, 1, False, barva, None if horni is None else otoc(horni), otoc(vyrez), .38 if i else -.38)
        tvar = box(x0, z0, x0 + q, z0 + vyska)
        tvar = (tvar if horni is None else tvar.union(horni)).intersection(vyrez)
        K.boky(d, "drevo", ram, tvar, hloubka - k, hloubka + tlouska + k, barva)
        do_skutecnych(d, tabulka)
        zaves = np.array([*ram.bod(s + (q if i else -q), 0, hloubka)[:2], prevod(z0, tabulka)])
        d.presun(lambda b, n: (b - zaves, n))
        KRIDLA[f"dvere_{jmeno}_{strana}"] = d, zaves, -1 if i else 1             # 1 = dovnitř se otáčí proti směru hodin


def nadprazi(d, ram, oblouk, dovnitr=-.16, sirka=.20, vyloz=.17, kraby=7, r=.17, od=None, kyt=.9, barva=None):
    """Profilovaný hřbet nad portálem s kraby a kytkou na špičce."""
    b = oblouk.body(dovnitr)[1:-1]
    K.lista(d, "kamen", ram, b, [(0, sirka), (vyloz * .7, sirka * .9), (vyloz, sirka * .55), (vyloz * .8, sirka * .2), (vyloz * .25, 0), (0, -.02)], barva)
    delka = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(b, axis=0).T))])
    pul = delka[-1] / 2
    for i in range(kraby):
        for w in (pul * (i + .35) / kraby, delka[-1] - pul * (i + .35) / kraby):
            p = np.array([np.interp(w, delka, b[:, k]) for k in (0, 1)])
            t = np.array([np.interp(w + .02, delka, b[:, k]) for k in (0, 1)]) - p
            n = np.array([-t[1], t[0]]) / max(np.hypot(*t), 1e-6)
            q = p + n * (sirka + r * .45)
            K.boule(d, "kamen", ram.bod(*q, -vyloz * .55), r * .55, 7, 4, barva)
            K.boule(d, "kamen", ram.bod(*(q + [0, r * .42]), -vyloz * .9), r * .40, 6, 4, barva)
            K.boule(d, "kamen", ram.bod(*(q - n * r * .4 + [0, r * .1]), -vyloz * .9), r * .36, 6, 4, barva)
    vrch = b[len(b) // 2]
    if kyt:
        K.kytka(d, "kamen", ram.bod(vrch[0], vrch[1] + sirka * .8, -vyloz * .5), kyt * .28, kyt, barva)


def portal_profil(radu, dovnitr, hloubka):
    """Stupňovité ostění: střídá oblouny a výžlabky."""
    p = [(-.10, 0), (-.10, -.05), (-.02, -.06)]
    a, h = dovnitr / radu, hloubka / radu
    for i in range(radu):
        x, y = i * a, i * h
        r, sx, sy = a * .25, x + a * .31, y + h * .20                  # oblounek
        p += [(x + a * .02, y), (x + a * .02, y + h * .20)] + [(sx - r * np.cos(w), sy - r * np.sin(w)) for w in np.linspace(.15, 2.9, 7)]
        p += [(x + a * .57, y + h * .30)] + [(x + a * (.57 + .38 * np.sin(w)), y + h * (.96 - .62 * np.cos(w) ** 1.5)) for w in np.linspace(.25, 1.45, 5)]
    return p + [(dovnitr, hloubka), (dovnitr, hloubka + .35)]


def pudorys(ram, body):
    """Body (podél zdi, hloubka) převede na půdorys proti směru hodin."""
    p = np.array([ram.bod(u, 0, h)[:2] for u, h in body])
    s = np.sum(p[:, 0] * np.roll(p[:, 1], -1) - np.roll(p[:, 0], -1) * p[:, 1])
    return p if s > 0 else p[::-1]


def vikyrek(d, x, y, z, ven, mala=False):
    if mala:
        K.vikyr(d, (x, y, z), ven, .60, .80, .62, 1.9, "plech", "plech", "tma", (62, 64, 60), (56, 56, 54))
    else:
        K.vikyr(d, (x, y, z), ven, .92, 1.10, 1.25, 3.7, "plech", "plech", "tma", (70, 76, 70), (66, 64, 60))


# ---------------------------------------------------------------- hala

A, B, C, D = (-28.4, -14.0), (13.72, -13.4), (14.03, 12.7), (-19.10, 13.0)
HREBEN_Y, HREBEN_Z = -.72, 46.3

# pětiosé opěráky haly: vyložení a výšky stupňů
JIH_OP = [(1.72, 10.1), (1.66, 15.9), (1.58, 20.3), (1.50, 23.7)]
SEVER_OP = [(2.10, 10.1), (1.98, 15.9), (1.84, 20.3), (1.70, 23.7)]
VEZICE = [(2.62, 9.6), (2.55, 16.95, 1.80, 1.7), (1.52, 25.45), (1.46, 26.9)]          # dolní stupeň se štítem a kytkou


PORTAL_J, PORTAL_S = 21.75, 20.78            # osy portálů z předsíní do lodi, měřeno po jižní a severní zdi


def oblouk_portalu(s, sin):
    return Oblouk(s, 2.9, H(sin) - .3, H(PODLAHA + 2.85), H(PODLAHA + 4.65), 12)


def portal_lodi(d, ram, s, sin):
    """Portál, kterým se z předsíně vchází do lodi. Vrátí (tesaný lem, díra ve zdi)."""
    o = oblouk_portalu(s, sin)
    K.osteni(d, "kamen", ram, o, portal_profil(2, .35, .45), parapet=0)
    return K.lem(o, .2, .25, .5), o.tvar(-.10)


def hala(m, pud, skok):
    d, skla = m["hala"], m["okna_haly"]
    jizni = Dilo(JIZNI)
    J, V, S, Z = Ram(A, B), Ram(B, C), Ram(C, D), Ram((-28.3, 3.4), A)
    # jih
    okna = [okno(jizni, skla, J, x + 28.4, 2.7, 4.05, 20.9, 24.4, kresba_sit(4)) for x in (-15.5, 1.7, 9.35)]
    okna.append(okno(jizni, skla, J, -6.72 + 28.4, 5.0, 8.85, 19.9, 24.45, kresba_osm, .28, .55, .34, prut=.10))
    okna.append(male_okno(jizni, skla, J, -23.95 + 28.4))
    okna += [strilna(jizni, J, 4.4, H(20.1), H(21.85), .46, vypln="sklo"), strilna(jizni, J, 4.4, H(14.15), H(15.5), .36, vypln="sklo")]
    skok.append((J, 4.45, 1.35 + 1.35 + .6))
    okna.append(portal_lodi(jizni, J, PORTAL_J, SIN_J))
    zed(jizni, J, box(0, -1.2, J.delka, OKAP), okna)
    for x, w in ((-11.42, 1.45), (-2.25, 1.6), (5.3, 1.3)):
        s = Smer(J.bod(x + 28.4, 0)[:2], (0, -1))
        K.operak(jizni, s, w, JIH_OP, ("sikmy_stit", .95, 0, 26.2), z0=-1.2, pasy=SPINA)
        pud.append(pod(s, 1.80, w + .06))
        K.trubka(jizni, "zelezo", [(*(s.bod(.12, w / 2 + .16)), z) for z in (26.9, 1.5)], .065, 7)
    s = Smer(J.bod(8.83, 0)[:2], (0, -1))
    K.operak(jizni, s, 1.85, VEZICE, ("jehlan", .72), z0=-1.2, pasy=SPINA)
    pud.append(pod(s, 2.70, 1.92))
    s = Smer((-28.4, -14.0), (-1, -1))
    K.operak(jizni, s, 1.92, [(1.78, 9.6), (1.72, 16.95, 2.05, 1.7), (.84, 25.45), (.80, 26.9)], ("jehlan", .72), z0=-1.2, pasy=SPINA, zapust=1.0)
    pud.append(pod(s, 1.86, 2.0, 1.2))
    s = Smer((13.72, -13.4), (1, -1))
    K.operak(jizni, s, 1.25, [(1.62, 10.1), (1.45, 21.5)], ("sikmy", 25.1, -.63), z0=-1.2, pasy=SPINA, zapust=.9)
    pud.append(pod(s, 1.70, 1.32, 1.0))
    for z in (9.6, 16.95, 25.45):                        # římsy jen kolem jihozápadní věžice
        K.tahni(jizni, "kamen", [Z.bod(9.6, 0)[:2], A, J.bod(9.0, 0)[:2]], z - .24, K.rimsa(.13, .24))
    # východní zeď haly, nad ní bílý štít
    tv = Polygon([(0, -1.2), (V.delka, -1.2), (V.delka, 28.0), (0, 28.0)])
    ov = okno(d, skla, V, -8.55 + 13.4, 2.1, 14.6, 21.4, 24.1, kresba_plameny, prut=.10)
    # kde se lodí prochází do presbytáře a do kaple, tam venkovní líc nesmí být: zevnitř by průchod zakrýval
    pruchody = [(Polygon(), box(y0 + 13.4, -1.2, y1 + 13.4, H(PODLAHA + v))) for y0, y1, v in ((-4.95, 3.85, 21.0), (-10.4, -7.4, 6.6))]
    zed(d, V, tv, [ov, *pruchody])
    # sever
    okna = [okno(d, skla, S, 14.03 - x, w, 4.05, p, 24.4, k) for x, w, p, k in ((-15.4, 2.7, 20.9, kresba_sit(4)), (2.0, 1.8, 21.6, kresba_dva), (9.45, 2.7, 20.9, kresba_sit(4)))]
    okna.append(okno(d, skla, S, 14.03 + 6.6, 3.5, 9.6, 20.6, 24.4, kresba_sit(5)))
    okna.append(portal_lodi(d, S, PORTAL_S, SIN_S))
    zed(d, S, box(0, -1.2, S.delka, OKAP), okna)
    for x, w in ((-11.3, 1.6), (-1.87, 1.55), (5.42, 1.55), (13.27, 1.53)):
        s = Smer(S.bod(14.03 - x, 0)[:2], (0, 1))
        K.operak(d, s, w, SEVER_OP, ("sikmy_stit", .95, 0, 26.2), z0=-1.2, pasy=SPINA)
        pud.append(pod(s, 2.18, w + .06))
    # západní průčelí
    zapad(m, d, skla, Z, pud, skok)
    # hlavní římsa pod okapem
    for dd, cesta in ((jizni, [Z.bod(0, 0)[:2], A, B]), (d, [C, D])):
        K.tahni(dd, "kamen", cesta, OKAP - .52, K.hlavni_rimsa(.30, .50))
    for mat, casti in jizni.casti.items():
        d.casti.setdefault(mat, []).extend(casti)
    pud.append(Polygon([A, B, C, D, (-18.27, 3.4), (-28.3, 3.4)]))


def schody_na_vez(Z):
    """Tři schody ke dvířkům na věž: (skutečná výška, půdorys)."""
    return [(h, pudorys(Z, [(.02, -r), (1.00, -r), (1.00, .02), (.02, .02)])) for h, r in ((3.12, 1.05), (3.39, .70), (3.66, .36))]


def zapad(m, d, skla, Z, pud, skok):
    """Průčelí mezi věží a jihozápadní věžicí: velké okno, portál se sochami a dvířka na věž."""
    s = 3.9                                               # osa portálu, měřeno od věže k jihu
    dlazba, vrch_dveri, pata, prah = H(2.84), H(6.72), H(7.80), H(3.66)      # změřené výšky, `prah` je u dvířek na věž
    okna = [okno(d, skla, Z, s, 4.0, H(13.63), H(21.4), H(24.75), kresba_zapad, .32, .60, .42, prut=.10, zeleza=.85, barva_skla=(88, 98, 94), dilku=16)]
    okna.append(male_okno(d, skla, Z, 12.7))
    skok.append((Z, 12.7, 1.35 + 1.35 + .6))
    okna += [strilna(d, Z, 12.7, H(20.1), H(21.85), .46, vypln="sklo"), strilna(d, Z, 12.7, H(14.15), H(15.5), .36, vypln="sklo")]
    okna += [strilna(d, Z, .52, H(10.72), H(11.36), .42, .3, vypln="sklo", lic=.10), strilna(d, Z, .30, H(8.32), H(8.86), .40, .3, vypln="sklo", lic=.10)]
    p = Oblouk(s, 5.2, -1.2, pata, H(10.55), 18)
    K.osteni(d, "kamen", Z, p, portal_profil(4, 1.30, 1.25), parapet=0)
    dvirka = box(.08, prah, .84, H(5.58))
    K.boky(d, "kamen", Z, dvirka, 0, .4, ven=False)
    dvere(d, Z, .46, .76, prah, H(5.58) - prah, .28, 1, barva=(112, 60, 34))
    K.lista(d, "kamen", Z, [(0, H(5.70)), (.94, H(5.70))], K.hlavni_rimsa(.17, .24))
    okna += [(K.lem(p, .38, .5, .7), p.tvar(-.10)), (dvirka.buffer(.17, join_style=2), dvirka)]
    zed(d, Z, box(0, -1.2, Z.delka, OKAP), okna)
    # sokl portálu
    sokl = H(4.30)
    for z in (-1, 1):
        q = lambda u: s + z * (s - u)                     # noqa: E731
        obrys = [(q(1.12), -.10), (q(1.34), -.10), (q(2.74), 1.12), (q(2.74), 1.62), (q(1.12), 1.62)]
        pp = pudorys(Z, obrys)
        K.hranol(d, "kvadry", pp, -1.2, sokl, pasy=SPINA)
        cesta = [Z.bod(u, 0, h)[:2] for u, h in (obrys[:4] if z < 0 else obrys[:4][::-1])]
        K.tahni(d, "kamen", cesta, sokl - .10, [(0, .20), (.07, .08), (.07, .03), (.02, -.05), (0, -.10)])
        # socha na konzole u dveří
        misto = Z.bod(q(2.62), 0, .78)
        K.tocene(d, "kamen", (*misto[:2], H(5.25) - .60), [(.06, 0), (.10, .10), (.20, .30), (.24, .42), (.28, .52), (.28, .60)], 10)
        K.socha(d, (*misto[:2], H(5.25)), (-1, 0), 1.18, seminko=3 + z)
    # překlad, tympanon s oknem a krucifixem, dveře
    K.vytlac(d, "kamen", Z, box(s - 1.32, vrch_dveri, s + 1.32, H(7.04)), 1.10, 1.62)
    K.lista(d, "kamen", Z, [(s - 1.32, H(6.95)), (s + 1.32, H(6.95))], [(-1.10, .12), (-1.02, .08), (-1.02, .02), (-1.10, -.04)])
    t = Oblouk(s, 2.6, H(7.02), pata, pata + np.sqrt((p.r - 1.30) ** 2 - p.c ** 2), 14)
    K.kruzba(d, Z, t, 0, 0, 1.42, [box(s - 1.2, H(7.14), s - .10, H(7.92)), box(s + .10, H(7.14), s + 1.2, H(7.92)), box(s - 1.2, H(8.02), s - .10, 12), box(s + .10, H(8.02), s + 1.2, 12)], .10, .12, "drevo", zeleza=0, vystup=0, zevnitr=ZEVNITR)
    ram = H(8.68)                                         # výška ramen kříže
    K.vytlac(d, "drevo", Z, unary_union([box(s - .09, H(7.06), s + .09, H(9.26)), box(s - .85, ram - .08, s + .85, ram + .08)]), 1.24, 1.36, (92, 84, 76))
    kriz = lambda u, z, h=1.18: Z.bod(s + u, ram + z, h)  # noqa: E731
    K.trubka(d, "kamen", [kriz(0, -.98), kriz(.02, -.63), kriz(-.02, -.33), kriz(0, -.06)], .085, 8)
    K.boule(d, "kamen", kriz(.03, .10, 1.15), (.08, .08, .11), 9, 6)
    for z in (-1, 1):
        K.trubka(d, "kamen", [kriz(0, -.13), kriz(z * .28, -.06), kriz(z * .62, .04)], .038, 7)
    kridla("zapad", Z, s, 2.24, H(PODLAHA), vrch_dveri - H(PODLAHA), 1.42, VYSKY_HALY)
    for z in (-1, 1):
        K.vytlac(d, "kamen", Z, box(min(s + z * 1.12, s + z * 1.34), -1.2, max(s + z * 1.12, s + z * 1.34), vrch_dveri + .02), 1.28, 1.62)
    nadprazi(d, Z, p, -.12, .20, .17, 8, .19, kyt=0)
    # sv. Bartoloměj ve výklenku nad portálem
    x, y = Z.bod(s, 0, -.12)[:2]
    K.tocene(d, "kamen", (x, y, H(11.30) - .40), [(.004, 0), (.07, .01), (.16, .12), (.24, .24), (.32, .32), (.32, .40)], 12)
    K.socha(d, (x, y, H(11.30)), (-1, 0), 1.80, barva=(156, 142, 130), seminko=8)
    for u in (s - .52, s + .52):
        K.vytlac(d, "kamen", Z, box(u - .06, H(11.25), u + .06, H(13.3)), -.10, 0)
    # římsa pod oknem, věžice s opěrákem
    K.lista(d, "kamen", Z, [(-.1, H(13.46)), (8.0, H(13.46))], K.rimsa(.16, .24))
    o = Smer((-28.33, -5.3), (-1, 0))
    K.operak(d, o, 2.2, [(2.55, 9.7), (2.48, 16.95, 1.85, 1.7), (1.50, 25.45), (1.44, 26.9)], ("jehlan", .72), z0=-1.2, pasy=SPINA)
    pud.append(pod(o, 2.64, 2.28))
    # schody na věž a vývěsky
    for h, tvar in schody_na_vez(Z):
        K.hranol(d, "kamen", tvar, -1.2, H(h), (120, 116, 110))
    K.vytlac(d, "drevo", Z, box(6.69, H(4.35), 7.41, H(5.45)), -.09, 0, (52, 36, 28))
    K.plocha(d, "omitka", Z, box(6.78, H(4.44), 7.32, H(5.36)), -.095, (206, 206, 198))
    K.trubka(d, "zelezo", [(*Z.bod(8.15, 0, -.12)[:2], z) for z in (26.9, 1.4)], .06, 7)       # okapový svod


# ---------------------------------------------------------------- věž

VX0, VX1, VY0, VY1 = -28.23, -19.0, 3.4, 13.1
VS = (-23.5, (VY0 + VY1) / 2)
PASY_VEZE = (9.6, 16.95, 25.3, 33.3, 39.5)
HODINY_Z = 54.68


def zaluzie(d, ram, s, sirka, z0, zp, zv, hl):
    """Dřevěné okenice zvonového patra se šikmými lamelami."""
    o = Oblouk(s, sirka, z0, zp, zv, 10)
    hneda = (96, 58, 44)
    K.plocha(d, "tma", ram, o.tvar(), hl + .16)
    ramy = o.tvar().difference(unary_union([box(s - sirka / 2 + .10, z0 + .10, s - .06, zp - .55), box(s + .06, z0 + .10, s + sirka / 2 - .10, zp - .55),
                                            o.tvar(.10).intersection(box(s - sirka, zp - .43, s + sirka, zv))]))
    K.vytlac(d, "drevo", ram, ramy, hl, hl + .12, hneda)
    for z in np.arange(z0 + .16, zv - .1, .15):
        sire = sirka / 2 - .08 if z < zp else max(o.r - o.c, 0) * np.sqrt(max(1 - ((z - zp) / (zv - zp)) ** 2, 0)) * .94
        if sire < .12:
            continue
        a, b = ram.bod(s - sire, z, hl + .03), ram.bod(s + sire, z, hl + .03)
        c, e = ram.bod(s + sire, z + .13, hl + .13), ram.bod(s - sire, z + .13, hl + .13)
        K.rovina(d, "drevo", [a, b, c, e], hneda, .015, ven=ram.normala)


CISLICE = {1: "I", 2: "II", 3: "III", 4: "IIII", 5: "V", 6: "VI", 7: "VII", 8: "VIII", 9: "IX", 10: "X", 11: "XI", 12: "XII"}


def cifernik(d, ram, s, z, a=2.12):
    """Hodiny: bílá deska se znaky v rozích, černý kruh a zlaté římské číslice."""
    deska = box(s - a, z - a, s + a, z + a)
    K.vytlac(d, "zlato", ram, deska.difference(deska.buffer(-.10, join_style=2)), -.16, 0)
    K.plocha(d, "omitka", ram, deska.buffer(-.10, join_style=2), -.11, (214, 212, 200))
    K.plocha(d, "zelezo", ram, Point(s, z).buffer(a * .955, 40), -.125, (24, 24, 27))
    K.plocha(d, "zlato", ram, Point(s, z).buffer(a * .955, 40).difference(Point(s, z).buffer(a * .925, 40)), -.135)
    K.plocha(d, "zlato", ram, Point(s, z).buffer(a * .50, 32).difference(Point(s, z).buffer(a * .47, 32)), -.135)
    vys, r = a * .36, a * .72
    for h, text in CISLICE.items():
        sire = {"I": .13, "V": .30, "X": .30}
        celkem = sum(sire[c] for c in text)
        x, tahy = -celkem / 2, []
        for c in text:
            w = sire[c]
            if c == "I":
                tahy.append(box(x + w / 2 - .042, -vys / 2, x + w / 2 + .042, vys / 2))
            else:
                carky = [((.04, .5), (.5 if c == "V" else .96, -.5), .085), ((.96, .5), (.5 if c == "V" else .04, -.5), .045)]
                tahy += [LineString([(x + w * p[0], vys * p[1]), (x + w * q[0], vys * q[1])]).buffer(t / 2, cap_style=2) for p, q, t in carky]
            x += w
        g = affinity.rotate(affinity.translate(unary_union(tahy), 0, r), -30 * h, origin=(0, 0))
        K.plocha(d, "zlato", ram, affinity.translate(g, s, z), -.14)
    for i in range(60):
        g = affinity.rotate(box(-.012 if i % 5 else -.03, a * .925, .012 if i % 5 else .03, a * .895), -6 * i, origin=(0, 0))
        K.plocha(d, "zlato", ram, affinity.translate(g, s, z), -.137)
    for k, l in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
        x, y = s + k * a * .82, z + l * a * .82
        stit = Polygon([(x - .15, y + .17), (x + .15, y + .17), (x + .15, y - .02), (x, y - .19), (x - .15, y - .02)])
        K.plocha(d, "omitka", ram, stit, -.118, [(150, 52, 46), (62, 84, 124), (190, 150, 60), (90, 96, 92)][(k > 0) + 2 * (l > 0)])


def rucicky():
    """Ručičky hodin jako samostatné modely se středem otáčení v nule, míří nahoru a leží v rovině x–z."""
    h, m = Dilo(VEZ), Dilo(VEZ)
    ram = Ram((0, 0), (1, 0))
    tvary = {id(h): [Polygon([(-.05, -.35), (.05, -.35), (.045, .75), (-.045, .75)]), K.lalok(0, .86, .20, 3, 90, .2), Polygon([(-.05, 1.0), (.05, 1.0), (0, 1.32)])],
             id(m): [Polygon([(-.045, -.45), (.045, -.45), (.022, 1.55), (-.022, 1.55)]), affinity.scale(Point(0, 1.45).buffer(.085, 8), .8, 1.6), Polygon([(-.03, 1.5), (.03, 1.5), (0, 1.86)])]}
    for d, vysunuti in ((h, -.03), (m, -.07)):
        t = unary_union(tvary[id(d)] + [Point(0, 0).buffer(.12, 12)])
        K.vytlac(d, "zlato", ram, t, vysunuti, vysunuti + .025)
    return h, m


def vez(m, pud, skok):
    d, skla = m["vez"], m["okna_veze"]
    W, N = Ram((VX0, VY1), (VX0, VY0)), Ram((VX1, VY1), (VX0, VY1))
    E, S = Ram((VX1, VY0), (VX1, VY1)), Ram((VX0, VY0), (VX1, VY0))
    hodiny = []
    # hodiny a zvonové okno sedí mezi opěráky, ne uprostřed stěny (změřeno na fotkách)
    for ram, dole, s in ((W, -1.2, 4.95), (N, -1.2, 5.10), (E, 26.5, 4.85), (S, 26.5, 4.18)):
        okna = []
        # zvonové okno s okenicemi
        o = Oblouk(s, 3.05, 45.95, 50.1, 52.35, 12)
        K.osteni(d, "kamen", ram, o, [(-.06, 0), (-.05, -.05), (0, -.04), (.05, .04), (.10, .10), (.16, .28), (.24, .42), (.30, .52), (.38, .66), (.40, .75), (.40, 1.0)])
        zv = 50.1 + np.sqrt((o.r - .40) ** 2 - o.c ** 2)
        zaluzie(d, ram, s, 3.05 - .80, 46.78, 50.1, zv, .78)
        okna.append((K.lem(o, .34, .36), o.tvar(-.055)))
        if dole < 0:
            okna += [strilna(d, ram, s, a, b, .46, .5, vypln="sklo") for a, b in ((H(14.35), H(15.75)), (H(19.95), H(21.7)), (28.3, 30.0), (35.8, 37.3), (41.5, 43.0))]
            if ram is W:
                okna.append(male_okno(d, skla, ram, s + .3, 2.95, 6.7, 8.15))
                skok.append((W, s + .3, 1.35 + 1.35 + .6))
        zed(d, ram, box(0, dole, ram.delka, 58.4), okna, pasy=None if dole > 0 else SPINA, material="zdivo")
        # římsa pod zvonovým patrem uhýbá pod okno
        z, r = 46.5, K.rimsa(.13, .24)
        K.lista(d, "kamen", ram, [(-.05, z - .24), (s - 1.95, z - .24), (s - 1.95, 45.62), (s + 1.95, 45.62), (s + 1.95, z - .24), (ram.delka + .05, z - .24)], r)
        cifernik(d, ram, s, HODINY_Z)
        hodiny.append(ram.bod(s, HODINY_Z, -.15).tolist() + [float(np.degrees(np.arctan2(ram.u[1], ram.u[0])))])
    okruh = [(VX0, VY0), (VX1, VY0), (VX1, VY1), (VX0, VY1)]
    for z in PASY_VEZE:
        cesta = okruh if z > 27 else [(VX1, VY1), (VX0, VY1), (VX0, VY0)]
        K.tahni(d, "kamen", cesta, z - .24, K.rimsa(.13, .24), z > 27)
    K.tahni(d, "kamen", okruh, 58.15, K.hlavni_rimsa(.42, .66), True)
    # opěráky
    vys = [33.3, 39.5, 46.5]
    for smer, w, dolni, horni, zapust, vrch in ((Smer((VX0, VY1), (-1, 1)), 2.18, 2.10, .92, 1.2, (55.35, -1.1)), (Smer((VX1 - 1.18, VY1), (0, 1)), 2.36, 2.62, 1.34, .5, (56.7, 0)), (Smer((VX0, 4.49), (-1, 0)), 2.2, 2.62, 1.22, .5, (56.7, 0))):
        sklon = 1.9 / (dolni - horni)
        K.operak(d, smer, w, [(dolni, 9.6), (dolni - .06, 16.95, sklon, 1.7), (horni, 25.3)] + [(horni - .04 * (i + 1), z) for i, z in enumerate(vys)] + [(horni - .17, 54.0)], ("sikmy", *vrch), "zdivo", z0=-1.2, pasy=SPINA, zapust=zapust)
        pud.append(pod(smer, dolni + .08, w + .08, 1.0))
    K.operak(d, Smer((-19.58, VY0), (0, -1)), 1.9, [(.50, 33.3), (.48, 39.5), (.46, 46.5), (.44, 54.0)], ("sikmy", 55.4), "zdivo", z0=26.0)
    pud.append(box(VX0, VY0, VX1, VY1))
    ochoz(d)
    ban(m["ban"])
    return hodiny


def ochoz(d):
    """Vyhlídkový ochoz: zábradlí s čtyřlisty, ochranná klec a světnice pod bání."""
    cx, cy = VS
    ax, ay = (VX1 - VX0) / 2, (VY1 - VY0) / 2
    K.rovina(d, "kamen", [((VX0 + VX1) / 2 + i * (ax + .4), cy + j * (ay + .4), 58.80) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))], ven=(0, 0, 1))
    # světnice
    sx, sy = 3.78, 3.80
    p = [(cx - sx, cy - sy), (cx + sx, cy - sy), (cx + sx, cy + sy), (cx - sx, cy + sy)]
    for i in range(4):
        ram = Ram(p[i], p[(i + 1) % 4])
        otvory = []
        for k in (.18, .5, .82):
            o = Oblouk(ram.delka * k, .86, 59.75, 60.95, 61.65, 7)
            K.osteni(d, "kamen", ram, o, [(0, 0), (.06, .12), (.06, .30)])
            w = .74
            K.plocha(d, "sklo", ram, o.tvar(.06), .26, (70, 78, 86))
            ramy = o.tvar(.06).difference(unary_union([box(ram.delka * k + a * w / 2 - w / 4 - w * .19, z, ram.delka * k + a * w / 2 - w / 4 + w * .19, z + .52) for a in (0, 1) for z in (59.90, 60.50, 61.10)]))
            K.vytlac(d, "drevo", ram, ramy, .19, .26, (206, 200, 188))
            otvory.append((K.lem(o, .22, .2, .4), o.tvar()))
        zed(d, ram, box(0, 58.7, ram.delka, 62.45), otvory, barva=(96, 84, 70), pasy=None)
    # zábradlí
    zel = (44, 40, 40)
    q = [(VX0 - .34, VY0 - .34), (VX1 + .34, VY0 - .34), (VX1 + .34, VY1 + .34), (VX0 - .34, VY1 + .34)]
    for i in range(4):
        ram = Ram(q[i], q[(i + 1) % 4])
        n = 10
        w = ram.delka / n
        diry = []
        for k in range(n):
            x, z = w * (k + .5), 59.52
            pole = box(x - w * .43, 59.12, x + w * .43, 59.92)
            kvet = unary_union([K.lalok(x + a * .185, z + b * .185, .20, 3, np.degrees(np.arctan2(b, a))) for a in (-1, 1) for b in (-1, 1)])
            diry.append(kvet.intersection(pole).simplify(.004))
        t = box(0, 59.02, ram.delka, 60.0).difference(unary_union(diry))
        K.vytlac(d, "zelezo", ram, t, 0, .035, zel)
        K.plocha(d, "zelezo", ram, t, .035, zel, rub=True)
        K.lista(d, "zelezo", ram, [(-.04, 60.0), (ram.delka + .04, 60.0)], [(-.08, 0), (-.08, .07), (.05, .07), (.05, 0), (-.08, 0)], zel)
        for k in range(n + 1):
            x = min(max(w * k, .03), ram.delka - .03)
            K.vytlac(d, "zelezo", ram, box(x - .03, 58.8, x + .03, 60.05), -.03, .06, zel)
            K.plocha(d, "zelezo", ram, box(x - .03, 58.8, x + .03, 60.05), .06, zel, rub=True)
            # klec: tenké obloukové pruty od zábradlí k okapu
            f = np.linspace(0, np.pi / 2, 6)
            K.trubka(d, "zelezo", [ram.bod(x, 60.9 + .95 * np.sin(v), .02 + .62 * (1 - np.cos(v))) for v in f], .012, 4, zel)
            K.trubka(d, "zelezo", [ram.bod(x, 60.0, .02), ram.bod(x, 60.9, .02)], .012, 4, zel)
        for z, h in ((60.35, .02), (60.65, .02), (60.95, .02), (61.40, .11), (61.70, .33), (61.84, .55)):
            K.trubka(d, "zelezo", [ram.bod(0, z, h), ram.bod(ram.delka, z, h)], .008, 4, zel)


def ban(d):
    """Věžní báň: dole okřídlený čtverec, výš osmiboký jehlan, na čtyřech stranách plechové štíty, na špičce koule s křížem."""
    cx, cy = VS
    c = np.array([cx, cy])
    t = np.tan(np.pi / 8)
    med = np.asarray(BARVY["plech"], float)

    def ctverec(r, z):
        """Každá strana má čtyři body: roh, dva body osmiúhelníku, roh."""
        b = []
        for i in range(4):
            w = np.pi / 2 * i - np.pi / 2
            n, u = np.array([np.cos(w), np.sin(w)]), np.array([-np.sin(w), np.cos(w)])
            b += [np.array([*(c + n * r + u * r * q), z]) for q in (-1, -t, t)]
        return b
    pata = [(4.42, 62.10), (4.24, 62.42), (4.02, 62.86), (3.76, 63.5), (3.54, 64.3), (3.37, 65.3), (3.24, 66.5)]
    kruhy = [ctverec(r, z) for r, z in pata]
    for a, b in zip(kruhy, kruhy[1:]):
        for i in range(12):
            j = (i + 1) % 12
            K.rovina(d, "plech", [a[i], a[j], b[j], b[i]], med)
    K.rovina(d, "drevo", [kruhy[0][i] for i in (0, 3, 6, 9)], (70, 60, 52), ven=(0, 0, -1))
    r = lambda z: float(np.interp(z, (66.5, 72.6, 80.0, 83.4, 89.6, 93.0, 97.0, 101.4), (3.24, 2.60, 1.92, 1.62, 1.10, .80, .46, .10)))        # noqa: E731
    osm = lambda z, k=0.0: [np.array([*(c + (r(z) + k) / np.cos(np.pi / 8) * np.array([np.cos(w), np.sin(w)])), z]) for w in -np.pi / 2 - np.pi / 8 + np.arange(8) * np.pi / 4]       # noqa: E731
    vysky = [66.5, 69.5, 72.6, 76.3, 80.0, 83.4, 86.5, 89.6, 93.0, 97.0, 101.4]
    odstin = np.random.default_rng(5)
    for za, zb in zip(vysky, vysky[1:]):
        a, b = osm(za), osm(zb)
        for i in range(8):
            j = (i + 1) % 8
            K.rovina(d, "plech", [a[i], a[j], b[j], b[i]], med * odstin.uniform(.93, 1.05))
    for i in range(8):                                    # nároží lemovaná plechem
        K.trubka(d, "plech", [osm(z)[i] for z in vysky], .055, 5, med * .82)
    for z, k in ((80.0, .03), (89.6, .05)):
        o = osm(z, k)
        K.trubka(d, "plech", [*o, o[0]], .06, 5, med * .8)
    for i in range(4):
        w = np.pi / 2 * i - np.pi / 2
        n, u = np.array([np.cos(w), np.sin(w)]), np.array([-np.sin(w), np.cos(w)])
        b = lambda q, v, z: np.array([*(c + n * v + u * q), z])          # noqa: E731
        # plochý štít s okénkem vprostřed strany
        s = r(66.5) * t * .97
        L, P, V = b(-s, r(66.5) + .14, 66.38), b(s, r(66.5) + .14, 66.38), b(0, 3.02, 72.9)
        Q = b(0, r(73.2) - .02, 73.3)
        for body, ven in (((L, P, V), (*n, 0)), ((P, Q, V), (*u, .2)), ((L, V, Q), (*-u, .2))):
            K.rovina(d, "plech", list(body), med * .97, ven=ven)
        K.boule(d, "plech", V + [0, 0, .12], .11, 8, 5, med * .8)
        ram = Ram(L[:2], P[:2])
        ok = Oblouk(ram.delka / 2, .92, 66.75, 67.15, 67.62, 8).tvar()
        K.vytlac(d, "plech", ram, ok.buffer(.09).difference(ok), -.06, .5, med * .8)
        K.plocha(d, "tma", ram, ok, -.02)
        for z in np.arange(66.84, 67.5, .13):
            K.vytlac(d, "plech", ram, box(ram.delka / 2 - .5, z, ram.delka / 2 + .5, z + .05).intersection(ok), -.05, -.02, med * .6)
        # menší štítek přes roh
        w += np.pi / 4
        n, u = np.array([np.cos(w), np.sin(w)]), np.array([-np.sin(w), np.cos(w)])
        roh, h = b(0, 3.24 * np.sqrt(2), 66.5), b(0, r(69.7) + .05, 69.7)
        l, p = b(-3.24 * t, 3.24, 66.5), b(3.24 * t, 3.24, 66.5)
        K.rovina(d, "plech", [l, roh, h], med * .9, ven=(*n, .3))
        K.rovina(d, "plech", [roh, p, h], med * .9, ven=(*n, .3))
        K.boule(d, "plech", h + [0, 0, .06], .07, 7, 4, med * .8)
    K.tocene(d, "plech", (cx, cy, 101.2), [(.16, 0), (.12, .15), (.20, .22), (.10, .30)], 10, med * .8)
    K.boule(d, "zlato", (cx, cy, 101.85), .36, 16, 10, (176, 150, 96))
    K.tocene(d, "zelezo", (cx, cy, 102.15), [(.035, 0), (.02, 1.05)], 6)
    ram = Ram((cx, cy), (cx + 1, cy))
    kriz = unary_union([box(-.03, 102.2, .03, 103.2), box(-.26, 102.78, .26, 102.84), box(-.15, 102.98, .15, 103.03)])
    K.vytlac(d, "zlato", ram, kriz, -.02, .02)
    K.plocha(d, "zlato", ram, kriz, .02, rub=True)


# ---------------------------------------------------------------- presbytář, sakristie, kaple, předsíně

ZAVER = [(13.83, -6.30), (24.5, -6.43), (27.8, -5.12), (30.0, -2.4), (29.97, .93), (28.1, 3.75), (25.0, 4.93), (13.9, 4.93)]
PRES_OP = [(2.02, 9.8), (1.80, 14.7), (1.58, 19.7), (1.36, 22.5)]


def presbytar(m, pud, skok):
    d, skla = m["presbytar"], m["okna_presbytare"]
    posun = 0.0
    for i in range(7):
        ram = Ram(ZAVER[i], ZAVER[i + 1])
        okna = []
        if i == 0:
            okna = [okno(d, skla, ram, 18.7 - 13.83, 1.8, 15.6, 20.3, 22.15, kresba_dva), okno(d, skla, ram, 22.9 - 13.83, 1.8, 4.0, 20.3, 22.15, kresba_dva)]
        elif i < 6:
            okna = [okno(d, skla, ram, ram.delka / 2, 1.78, 4.0, 20.3, 22.15, kresba_dva)]
        zed(d, ram, box(0, -1.2, ram.delka, 24.4), okna, posun, material="zdivo")
        posun += ram.delka
    K.tahni(d, "kamen", ZAVER, 23.95, K.hlavni_rimsa(.30, .55))
    for roh, ven, w, r in ((ZAVER[1], (.02, -1), 1.1, 0), (ZAVER[2], (1.15, -1.58), 1.08, -.05), (ZAVER[3], (2.05, -.81), 1.08, .12), (ZAVER[4], (1.86, .53), 1.08, 0), (ZAVER[5], (1.17, 1.52), 1.08, -.05), (ZAVER[6], (-.02, 1), 1.1, 0)):
        s = Smer(roh, ven)
        K.operak(d, s, w, [(a + r, z, 1.25) for a, z in PRES_OP], ("sikmy", 23.9, -.24), "zdivo", z0=-1.2, pasy=SPINA, zapust=.7)
        pud.append(pod(s, PRES_OP[0][0] + r + .08, w + .06, .8))
    # opěrák, ke kterému přistavěli kapli: vyčnívá až nad její střechou, uvnitř kaple by překážel
    K.operak(d, Smer((21.35, -6.39), (0, -1)), .95, [(a - .75, z, 1.25) for a, z in PRES_OP[1:]], ("sikmy", 23.9, -.24), "zdivo", z0=VY(13.0), zapust=.7)
    pud.append(Polygon(ZAVER))


def schody_predsini():
    """Schod venku před dveřmi předsíní: (skutečná výška, půdorys)."""
    return [(SCHOD_J if r.n[1] < 0 else SCHOD_S, Polygon([r.bod(s + k * (w / 2 + .20), 0, h)[:2] for k, h in ((-1, -.32), (1, -.32), (1, .80), (-1, .80))])) for r, s, w, spodek, _ in DVERE if spodek < PODLAHA - .05]


def schody_sakristie(S):
    """Schody k sakristii: (kresebná výška, půdorys)."""
    return [(.15 + i * .15, pudorys(S, [(3.12, -1.05 + i * .30), (4.78, -1.05 + i * .30), (4.78, .1), (3.12, .1)])) for i in range(3)]


def sakristie(m, pud, skok):
    d, skla = m["sakristie"], m["okna_presbytare"]
    V, S = Ram((22.05, 4.93), (22.0, 12.72)), Ram((22.0, 12.72), (14.0, 12.73))
    jedno = lambda s, w, z0, zp, zv: [K.dil_okna(s, w - .10, z0 + .05, zp, "hrot")]          # noqa: E731
    ov = [okno(d, skla, V, 4.0, .80, a, p, v, jedno, .30, .42, .24, prut=.05, zeleza=.4, ozub=.25) for a, p, v in ((2.95, 5.55, 6.55), (8.55, 11.2, 12.2))]
    skok_rimsy(d, V, 4.0, 1.9, 2.95)
    skok_rimsy(d, V, 4.0, 1.9, 8.55, 9.55)
    skok.append((V, 4.0, 1.9 + .6))
    zed(d, V, Polygon([(0, -1.2), (V.delka, -1.2), (V.delka, 14.35), (0, 22.75)]), ov)
    K.lista(d, "kamen", V, [(V.delka, 14.42), (0, 22.82)][::-1], [(-.10, -.20), (-.10, .16), (.14, .16), (.16, .06), (.10, -.04), (0, -.14)])
    K.lista(d, "kamen", V, [(3.2, 13.35), (V.delka, 13.35)], K.hlavni_rimsa(.18, .36))
    os_ = [okno(d, skla, S, 2.6, .85, 8.95, 11.6, 12.6, jedno, .30, .42, .24, prut=.05, zeleza=.4, ozub=.25), okno(d, skla, S, 3.95, .80, 4.05, 5.35, 6.25, jedno, .28, .42, .22, prut=.05, zeleza=.4, ozub=.2)]
    dv = Oblouk(3.95, 1.15, .45, 2.35, 2.75, 8)
    K.osteni(d, "kamen", S, dv, [(-.05, 0), (-.05, -.05), (0, -.06), (.03, .04), (.09, .12), (.09, .45)], parapet=0)
    dvere(d, S, 3.95, .97, .45, 2.35, .36, 1, False, (122, 124, 140), dv.tvar(.09))
    os_.append((K.lem(dv, .25, .2, .5), dv.tvar(-.05)))
    zed(d, S, box(0, -1.2, S.delka, 14.0), os_)
    K.tahni(d, "kamen", [S.bod(0, 0)[:2], S.bod(S.delka, 0)[:2]], 13.55, K.hlavni_rimsa(.22, .42))
    K.lista(d, "kamen", S, [(.9, 8.65), (4.9, 8.65), (4.9, 9.3), (8.0, 9.3)], K.rimsa(.13, .24))
    for u in (2.95, 4.95):                                # pilířky u dveří
        x, y = S.bod(u, 0, -.22)[:2]
        K.kvadr(d, "kamen", (x, y, -1.2), (1, 0), (.34, .46, 4.7))
        K.stitova_strecha(d, Smer((x, y - .23), (0, 1)), .34, 0, .46, 3.5, .7, .45, "kamen")
    for h, tvar in schody_sakristie(S):
        K.hranol(d, "kamen", tvar, -1.2, h, (128, 122, 114))
    K.lista(d, "kamen", S, [(3.05, 3.1), (4.85, 3.1)], K.hlavni_rimsa(.16, .3))
    for s, w in ((Smer((22.25, 12.72), (0, 1)), 1.12), (Smer((22.02, 12.05), (1, 0)), 1.12)):
        r = 1.72 if s.n[1] > .5 else 2.2
        K.operak(d, s, w, [(r, 9.55), (r - .12, 13.1)], ("stit", .85), z0=-1.2, pasy=SPINA)
        x, y = s.bod(r - .38, 0)
        K.fiala(d, (x, y), .46, 13.0, 15.0, 17.5, s.n, krabu=0, barva=(82, 75, 72))
        pud.append(pod(s, r + .08, w + .08))
    pud.append(box(14, 4.9, 22.0, 12.72))
    # válcová schodišťová věžička v koutě u haly
    n = 24
    w = np.arange(n) * 2 * np.pi / n
    kruh = np.column_stack([14.85 + 1.45 * np.cos(w), 6.45 + 1.45 * np.sin(w)])
    K.plast(d, "kvadry", np.stack([np.column_stack([kruh, np.full(n, z)]) for z in (28.3, 15.0)]), zavreny=True, obrat=True)
    K.tahni(d, "kamen", kruh, 27.9, K.hlavni_rimsa(.20, .42), True)
    strecha = 1.17 * (kruh - [14.85, 6.45]) + [14.85, 6.45]
    K.jehlan(d, "bridlice", strecha, 28.32, (14.4, 6.45, 30.0))
    K.rovina(d, "bridlice", [(*p, 28.31) for p in strecha], ven=(0, 0, -1))
    for z in (19.6, 22.6, 26.0):
        ram = Ram((14.85 + 1.43 * np.cos(.3), 6.45 + 1.43 * np.sin(.3)), (14.85 + 1.43 * np.cos(.55), 6.45 + 1.43 * np.sin(.55)))
        K.plocha(d, "tma", ram, box(ram.delka / 2 - .09, z, ram.delka / 2 + .09, z + .55), -.03)


KAPLE = [(13.6, -13.42), (19.95, -13.45), (22.45, -11.05), (22.6, -6.35)]


def svazek(d, s, w=.92, r=1.42, vrch=14.0, plny=True):
    """Opěrák Šternberské kaple: dole panely, nad soklem trsy fiál ve dvou patrech, na vrcholu velká fiála."""
    rohy = [s.bod(-.5, -w / 2), s.bod(r, -w / 2), s.bod(r, w / 2), s.bod(-.5, w / 2)]
    for a, b in zip(rohy, rohy[1:]):
        ram = Ram(a, b)
        n = 1 if ram.delka < 1.2 else 3
        sl = [(ram.delka * (i + .5) / n, ram.delka / n * .66) for i in range(n)]
        K.panely(d, "kamen", ram, box(0, -1.2, ram.delka, SOKL - .1), sl, 1.62, 3.55, .06)
    K.rovina(d, "kamen", [(*p, SOKL - .1) for p in rohy], ven=(0, 0, 1))
    K.tahni(d, "kamen", rohy, SOKL - .26, K.rimsa(.15, .30))
    # jádro se dvěma ústupky
    K.operak(d, s, w * .74, [(r * .66, 8.6, 1.6), (r * .42, 10.9)], ("sikmy", 11.7), "kamen", z0=SOKL - .2, rimsy=False)
    if plny:
        K.stitova_strecha(d, s, w * .8, r * .5, r * .97, 4.75, .95, 0, "kamen", presah=.05)
        for k in (-1, 1):
            K.fiala(d, s.bod(r * .90, k * w * .40), .20, SOKL, 5.6, 7.1, s.n, krabu=4)
            K.fiala(d, s.bod(r * .62, k * w * .40), .20, 6.3, 8.0, 9.5, s.n, krabu=4, dno=True)
            K.fiala(d, s.bod(.30, k * w * .62), .15, 6.6, 8.0, 9.2, s.n, krabu=3, dno=True)
        K.fiala(d, s.bod(r * .80, 0), .27, 5.2, 7.0, 8.8, s.n, krabu=4)
        K.stitova_strecha(d, s, w * .62, r * .2, r * .70, 8.7, .75, 0, "kamen", presah=.05)
        K.fiala(d, s.bod(r * .55, 0), .22, 8.7, 9.9, 11.3, s.n, krabu=4)
    K.fiala(d, s.bod(r * .28, 0), .40, 10.7, 12.2, vrch, s.n, krabu=6)


def kaple(m, pud, skok):
    """Šternberská kaple: panelovaný sokl, bohatě profilovaná okna a trsy fiál."""
    d, skla = m["kaple"], m["okna_presbytare"]
    bohaty = [(-.16, 0), (-.16, -.05), (-.10, -.10), (-.03, -.09), (0, -.03), (.03, .06), (.09, .05), (.12, .10), (.13, .20), (.17, .26), (.21, .24), (.23, .30), (.245, .40)]
    kde = {0: [4.95], 1: [1.73], 2: [1.55]}
    for i in range(3):
        ram = Ram(KAPLE[i], KAPLE[i + 1])
        okna = [okno(d, skla, ram, u, 1.72 if i != 1 else 1.80, 3.95, 8.55, 10.45, kresba_plameny, .34, .55, .10, bohaty, .09, .95, barva_skla=(62, 68, 69), ozub=.0) for u in kde[i]]
        zed(d, ram, box(0, SOKL - .1, ram.delka, 12.3), okna, barva=(147, 128, 111))
        n = max(int(ram.delka / .50), 1)
        sl = [(ram.delka * (k + .5) / n, ram.delka / n * .74) for k in range(n)]
        K.panely(d, "kamen", ram, box(0, -1.2, ram.delka, SOKL - .1), sl, 1.62, 3.55, .06)
        # znak se štítem nad oknem
        if i == 1:
            u = kde[i][0]
            K.vytlac(d, "kamen", ram, Polygon([(u - .36, 11.75), (u + .36, 11.75), (u + .36, 11.2), (u, 10.85), (u - .36, 11.2)]), -.07, 0, (140, 122, 105))
            K.plocha(d, "kamen", ram, K.lalok(u, 11.38, .26, 8), -.08, (89, 79, 71))
            K.kytka(d, "kamen", ram.bod(u, 11.75, -.05), .12, .5)
        u0 = kde[i][0]
        for k in (-1, 1):                                 # štíhlé fiálky vedle oken
            if 0.15 < u0 + k * 1.42 < ram.delka - .15:
                K.fiala(d, ram.bod(u0 + k * 1.42, 0, -.06)[:2], .13, 7.4, 9.0, 10.2, ram.u, krabu=4, dno=True)
    K.tahni(d, "kamen", KAPLE, SOKL - .26, K.rimsa(.15, .30))
    K.tahni(d, "kamen", KAPLE, 11.95, K.hlavni_rimsa(.24, .42))
    for s, w in ((Smer((16.55, -13.44), (0, -1)), .92), (Smer((19.95, -13.45), (.36, -1)), .92), (Smer((22.45, -11.05), (1, -.36)), .92), (Smer((22.55, -7.9), (1, 0)), .75)):
        r = 1.42 if w > .8 else 1.0
        svazek(d, s, w, r, 14.0 if w > .8 else 13.0)
        pud.append(pod(s, r + .04, w + .04))
    pud.append(Polygon([*KAPLE, (13.6, -6.35)]))


def predsin_jizni(m, pud, skok):
    """Trojboká jižní předsíň: dva portály, stěny celé z panelů, v nároží fiála."""
    d = m["predsine"]
    L, H, R = (-10.3, -16.7), (-6.7, -20.0), (-3.1, -16.4)
    barva = (128, 114, 99)
    vrch = 7.0
    for i, (a, b, portal) in enumerate((((-10.3, -13.5), L, None), (L, H, 2.55), (H, R, 2.35), (R, (-3.1, -13.5), None))):
        ram = Ram(a, b)
        dira = Polygon()
        if portal:
            o = Oblouk(portal, 2.55, -1.2, 3.55, 5.25, 14)
            K.osteni(d, "kamen", ram, o, portal_profil(3, .42, .62), barva, parapet=0)
            dira = o.tvar(-.10)
            zv = 3.55 + np.sqrt((o.r - .42) ** 2 - o.c ** 2)
            t = Oblouk(portal, 1.71, 3.12, 3.55, zv, 10)
            K.vytlac(d, "kamen", ram, box(portal - .9, 2.95, portal + .9, 3.16), .58, .95, barva)
            K.kruzba(d, ram, t, 0, 0, .74, [box(portal - .8, 3.18, portal - .06, 6), box(portal + .06, 3.18, portal + .8, 6)], .08, .12, zeleza=0, vystup=0, barva=barva, zevnitr=ZEVNITR)
            kridla(f"jih{i}", ram, portal, 1.70, VY(SIN_J), 2.96 - VY(SIN_J), .76, VYSKY_VYCHODU, False, (112, 62, 36))
            nadprazi(d, ram, o, -.12, .15, .14, 5, .16, kyt=1.0, barva=(104, 92, 81))
        n = max(int(ram.delka / .56), 1)
        sl = [(ram.delka * (k + .5) / n, ram.delka / n * .72) for k in range(n)]
        K.panely(d, "kamen", ram, box(0, SOKL, ram.delka, vrch).difference(dira), sl, 4.1, 6.82, .08, barva)
        K.panely(d, "kamen", ram, box(0, 1.45, ram.delka, SOKL).difference(dira), sl, 1.62, 3.55, .08, barva)
        K.plocha(d, "kvadry", ram, box(0, -1.2, ram.delka, 1.45).difference(dira), 0, JIZNI["kvadry"], pasy=SPINA)
        for x0, x1 in ((-.02, portal - 1.42), (portal + 1.42, ram.delka + .02)) if portal else ((0, ram.delka),):
            K.lista(d, "kamen", ram, [(x0, SOKL - .22), (x1, SOKL - .22)], K.rimsa(.12, .22), barva)
            K.lista(d, "kvadry", ram, [(x0, 1.30), (x1, 1.30)], [(0, .24), (.10, .06), (.10, -2.4), (0, -2.4)], (119, 105, 93))
    cesta = [(-10.3, -13.5), L, H, R, (-3.1, -13.5)]
    K.tahni(d, "kamen", cesta, 6.95, K.hlavni_rimsa(.26, .46), barva=barva)
    smer = np.subtract(H, L)
    K.fiala(d, (H[0], H[1] - .04), .46, 6.7, 8.6, 11.1, smer, barva=(140, 123, 105), krabu=7)
    K.kvadr(d, "kamen", (H[0], H[1] + .02, -1.2), smer, (.52, .52, 8.0), barva)
    for bod, ven in (((-10.3, -15.9), (-1, 0)), ((-3.1, -15.7), (1, 0))):
        s = Smer(bod, ven)
        K.operak(d, s, .85, [(.80, 3.9), (.72, 5.9)], ("sikmy", 6.8), "kamen", z0=-1.2, barva=barva, barva_tes=(112, 99, 87))
        pud.append(pod(s, .85, .9))
    vrchol = (-6.7, -13.5, 9.45)
    o = [(-10.62, -13.5), (-10.62, -16.86), (-6.7, -20.44), (-2.78, -16.55), (-2.78, -13.5)]
    for a, b in zip(o, o[1:]):
        K.rovina(d, "plech", [(*a, 7.40), (*b, 7.40), vrchol], KRYTINA, .06, ven=(0, 0, 1))
    for a in o[1:4]:
        K.trubka(d, "plech", [(*a, 7.42), vrchol], .045, 5, np.asarray(KRYTINA) * .85)
    pud.append(Polygon([(-10.3, -13.0), L, H, R, (-3.1, -13.0)]))
    return [Polygon([(-10.9, -13.0), (-10.9, -17.0), (-6.7, -20.9), (-2.4, -16.9), (-2.4, -13.0)])]


def predsin_severni(m, pud, skok):
    """Severní předsíň se dvěma vchody, řadou lomených okének a obloukovou plechovou střechou."""
    d = m["predsine"]
    x0, x1, y0, y1 = -11.5, -1.8, 12.9, 16.4
    S = Ram((x1, y1), (x0, y1))
    barva = (110, 95, 83)
    okna = []
    for i, s in enumerate((2.55, 7.05)):
        o = Oblouk(s, 2.1, -1.2, 3.05, 4.35, 12)
        K.osteni(d, "kamen", S, o, portal_profil(2, .30, .50), barva, parapet=0)
        kridla(f"sever{i + 1}", S, s, 1.5, VY(SIN_S), 2.8 - VY(SIN_S), .72, VYSKY_VYCHODU, False, (92, 40, 32), Oblouk(s, 1.5, 2.0, 3.05, 4.02, 8).tvar())
        okna.append((K.lem(o, .24, .3, .5), o.tvar(-.10)))
    for s in [.95 + i * .68 for i in range(5)] + [5.75 + i * .68 for i in range(5)]:
        o = Oblouk(s, .46, 5.10, 5.95, 6.36, 6)
        K.osteni(d, "kamen", S, o, [(-.03, 0), (0, .02), (.05, .12), (.05, .40)], barva)
        K.plocha(d, "tma", S, o.tvar(), .38)
        okna.append((o.tvar(-.08), o.tvar(-.03)))
    zed(d, S, box(0, -1.2, S.delka, 6.7), okna)
    K.lista(d, "kamen", S, [(.4, 4.80), (S.delka - .4, 4.80)], K.rimsa(.13, .22), barva)
    for ram in (Ram((x1, y0), (x1, y1)), Ram((x0, y1), (x0, y0))):
        o = Oblouk(ram.delka / 2, .5, 5.10, 5.95, 6.36, 6)
        K.osteni(d, "kamen", ram, o, [(-.03, 0), (0, .02), (.05, .12), (.05, .40)], barva)
        K.plocha(d, "tma", ram, o.tvar(), .38)
        stresni = Polygon([(0, -1.2), (ram.delka, -1.2), (ram.delka, 6.7), (0, 6.7)])
        zed(d, ram, stresni, [(o.tvar(-.10), o.tvar(-.03))])
        K.lista(d, "kamen", ram, [(0, 4.80), (ram.delka, 4.80)], K.rimsa(.13, .22), barva)
    K.tahni(d, "kamen", [(x1, y0), (x1, y1), (x0, y1), (x0, y0)], 6.45, K.hlavni_rimsa(.20, .30), barva=barva)
    for bod, ven, w, r in (((x1, y1), (1, 1), .9, 1.0), ((x0, y1), (-1, 1), .9, 1.0), ((S.bod(4.85, 0)[0], y1), (0, 1), .62, .55)):
        s = Smer(bod, ven)
        K.operak(d, s, w, [(r, 5.0), (r - .14, 6.0)], ("sikmy", 6.9 if w > .7 else 6.6), z0=-1.2, pasy=SPINA)
        pud.append(pod(s, r + .06, w + .06))
    krivka = [(16.72, 6.72), (16.3, VY(8.62)), (15.6, VY(9.02)), (14.7, VY(9.42)), (13.8, VY(9.72)), (12.95, VY(9.90))]
    kruhy = np.array([[(x, y, z) for x in (x0 - .25, x1 + .25)] for y, z in krivka])
    K.plast(d, "plech", kruhy, np.asarray(KRYTINA) * .85, obrat=True)
    for x in np.arange(x0 - .2, x1 + .3, .62):            # drážky plechu
        K.trubka(d, "plech", [(x, y, z + .01) for y, z in krivka], .022, 4, np.asarray(KRYTINA) * .75)
    for x, ven in ((x1 + .25, (1, 0, 0)), (x0 - .25, (-1, 0, 0))):
        K.rovina(d, "plech", [(x, y, z) for y, z in krivka] + [(x, 12.95, 6.7)], np.asarray(KRYTINA) * .8, ven=ven)
    for x in (-9.3, -6.65, -4.0):
        s = Smer((x, 15.95), (0, 1))
        ram = Ram(s.bod(0, -.42), s.bod(0, .42))
        K.vytlac(d, "plech", ram, box(0, 7.35, .84, 8.45), 0, 1.4, np.asarray(KRYTINA) * .7)
        K.plocha(d, "tma", ram, box(.12, 7.62, .72, 8.32), -.01)
        K.rovina(d, "plech", [(*s.bod(.12, -.5), 8.45), (*s.bod(.12, .5), 8.45), (*s.bod(-1.8, .5), 8.75), (*s.bod(-1.8, -.5), 8.75)], np.asarray(KRYTINA) * .8, .06, ven=(0, 0, 1))
    pud.append(box(x0, 12.5, x1, y1))
    return [box(S.bod(s, 0)[0] - 1.2, 16.0, S.bod(s, 0)[0] + 1.2, 17.0) for s in (2.55, 7.05)]


# ---------------------------------------------------------------- střechy

def strechy(m):
    d = m["strechy"]
    hy, hz = HREBEN_Y, HREBEN_Z
    ok = OKAP + .02
    sj, ss = -6.15, 4.95                                  # kde nízká střecha končí u zdi pod hlavní střechou
    V, N = 13.86, 36.0
    ja, jb = (-28.68, -14.30, ok), (V + .12, -13.72, ok)
    roh = (-20.05, sj, N)
    K.rovina(d, "bridlice", [ja, jb, (V, sj, N), roh], ven=(0, 0, 1), tloustka=.06)
    K.rovina(d, "bridlice", [(-28.62, 3.4, ok), ja, roh, (-20.05, 3.4, N)], ven=(0, 0, 1), tloustka=.06)
    K.rovina(d, "bridlice", [(V + .15, 13.05, ok), (-19.02, 13.34, ok), (-19.02, ss, N), (V, ss, N)], ven=(0, 0, 1), tloustka=.06)
    K.hreben(d, "plech", ja, roh, .09, (84, 88, 86))
    # žlab
    for cesta in ([(-28.62, 3.4), (-28.68, -14.30), (V + .12, -13.72)], [(V + .15, 13.05), (-18.3, 13.33)]):
        K.trubka(d, "plech", [(*p, ok - .03) for p in cesta], .10, 8, (70, 74, 72))
    # pruh zdi pod hlavní střechou
    pruh = (206, 186, 142)
    for ram in (Ram((-20, sj), (V, sj)), Ram((V, ss), (-20, ss))):
        K.plocha(d, "omitka", ram, box(0, 35.7, ram.delka, 37.4), 0, pruh)
        for i in range(1, 5):
            K.trubka(d, "zelezo", [ram.bod(ram.delka * i / 5, z, -.08) for z in (37.0, 35.95)], .06, 6)
    # hlavní střecha
    sklon = (hz - 37.0) / (hy + 6.35)
    y1, y2 = hy - (hz - 36.62) / sklon, hy + (hz - 36.62) / sklon
    K.rovina(d, "bridlice", [(-19.9, y1, 36.62), (V, y1, 36.62), (V, hy, hz), (-19.9, hy, hz)], ven=(0, 0, 1), tloustka=.06)
    K.rovina(d, "bridlice", [(V, y2, 36.62), (-19.9, y2, 36.62), (-19.9, hy, hz), (V, hy, hz)], ven=(0, 0, 1), tloustka=.06)
    K.hreben(d, "plech", (-19.9, hy, hz), (V, hy, hz), .10, (84, 88, 86))
    for y in (y1, y2):
        K.trubka(d, "plech", [(-19.9, y, 36.6), (V, y, 36.6)], .08, 7, (70, 74, 72))
    # štíty
    bila = BARVY["omitka"]
    Z = Ram((-19.98, 6.0), (-19.98, -7.0))
    tvar = Polygon([(6.0 - y2 - .3, 35.8), (6.0 - y2 - .3, 36.7), (6.0 - hy, 46.6), (6.0 - y1 + .3, 36.7), (6.0 - y1 + .3, 35.8)])
    K.vytlac(d, "omitka", Z, tvar, 0, .35, bila)
    K.plocha(d, "omitka", Z, tvar, .35, bila, rub=True)
    E = Ram((V + .28, -13.6), (V + .28, 13.0))
    u = lambda y: y + 13.6                                # noqa: E731
    tvar = Polygon([(u(-13.5), 27.6), (u(12.95), 27.6), (u(12.95), 28.0), (u(ss), 36.35), (u(ss + .25), 36.9), (u(hy), 46.65), (u(sj - .3), 36.9), (u(sj), 36.35), (u(-13.5), 28.0)])
    otvory = [box(u(y) - .19, z, u(y) + .19, z + .72) for y, z in ((-2.35, 40.0), (1.0, 40.0), (-5.2, 34.8), (3.7, 34.8), (-9.0, 30.4), (7.6, 30.4))]
    K.plocha(d, "omitka", E, tvar.difference(unary_union(otvory)), 0, bila)
    K.boky(d, "omitka", E, tvar, 0, .4, bila)
    K.plocha(d, "omitka", E, tvar, .4, bila, rub=True)
    for t in otvory:
        K.boky(d, "omitka", E, t, 0, .3, np.asarray(bila) * .8, ven=False)
        K.plocha(d, "tma", E, t, .28)
    kryci = [(-.45, -.30), (-.45, .14), (.10, .14), (.12, .05), (.05, -.05), (0, -.08), (-.02, -.40)]
    for ram, cary in ((E, [[(u(-13.75), 27.95), (u(sj), 36.42), (u(sj - .3), 36.98), (u(hy), 46.72)], [(u(hy), 46.72), (u(ss + .25), 36.98), (u(ss), 36.42), (u(13.1), 27.95)]]),
                      (Z, [[(6.0 - y2 - .35, 36.65), (6.0 - hy, 46.66), (6.0 - y1 + .35, 36.65)]])):
        for c in cary:
            K.lista(d, "kamen", ram, c, kryci, (92, 86, 78))
    for x in (V + .05, -19.78):                           # kamenné nástavce na vrcholech štítů
        K.kvadr(d, "kamen", (x, hy, 46.3), (0, 1), (.85, .55, 1.15), (94, 86, 76))
        K.jehlan(d, "kamen", [(x - .275, hy - .425), (x + .275, hy - .425), (x + .275, hy + .425), (x - .275, hy + .425)], 47.45, (x, hy, 47.8), (94, 86, 76))
    # vikýře
    for x in (-14.6, -5.8, 2.8, 10.2):
        vikyrek(d, x, -11.35, 29.75, (0, -1))
        vikyrek(d, x, 10.65, 29.7, (0, 1))
    for x in (-14.6, -5.5, 3.5, 11.0):
        for z, y in ((-1, hy - (hz - 38.8) / sklon), (1, hy + (hz - 38.8) / sklon)):
            vikyrek(d, x, y + z * .30, 38.75, (0, z), True)
    vikyrek(d, -25.3, -5.0, 30.2, (-1, 0), True)
    K.sanktusnik(d, (-2.6, hy), 46.2, 48.8, 55.8, .98, "plech", "plech", n=8, natoc=22.5, barva=(150, 152, 156), barva_steny=(112, 115, 120))
    # presbytář
    sy = -.68
    ob = [(13.9, -6.66)] + [tuple(np.asarray(p) + v) for p, v in zip(ZAVER[1:7], ((.05, -.36), (.22, -.31), (.36, -.13), (.36, .12), (.22, .31), (.05, .36)))] + [(13.9, 5.30)]
    zo, kon, zac = 24.52, (24.9, sy, 35.05), (13.9, sy, 35.05)
    K.rovina(d, "bridlice", [(*ob[0], zo), (*ob[1], zo), kon, zac], ven=(0, 0, 1), tloustka=.06)
    K.rovina(d, "bridlice", [(*ob[6], zo), (*ob[7], zo), zac, kon], ven=(0, 0, 1), tloustka=.06)
    for a, b in zip(ob[1:6], ob[2:7]):
        K.rovina(d, "bridlice", [(*a, zo), (*b, zo), kon], ven=(0, 0, 1), tloustka=.06)
    for a in ob[1:7]:
        K.hreben(d, "plech", (*a, zo + .02), kon, .07, (84, 88, 86))
    K.hreben(d, "plech", zac, kon, .09, (84, 88, 86))
    K.trubka(d, "plech", [(*p, zo - .02) for p in ob], .09, 8, (70, 74, 72))
    K.makovice(d, (24.9, sy, 35.0), .24, 1.7, kriz=True)
    for x in (17.3, 23.0):
        vikyrek(d, x, -5.75, 25.9, (0, -1))
        vikyrek(d, x, 4.40, 25.9, (0, 1))
    vikyrek(d, 29.45, sy, 25.9, (1, 0))
    K.sanktusnik(d, (20.9, sy), 35.0, 39.8, 46.5, .78, "plech", "plech", n=8, natoc=22.5, barva=(92, 94, 98), barva_steny=(78, 80, 82))
    # sakristie
    K.rovina(d, "bridlice", [(22.0, 13.05, 14.02), (13.95, 13.05, 14.02), (13.95, 4.93, 22.55), (22.0, 4.93, 22.55)], ven=(0, 0, 1), tloustka=.06)
    K.trubka(d, "plech", [(22.0, 13.05, 14.0), (13.95, 13.05, 14.0)], .08, 7, (70, 74, 72))
    vikyrek(d, 17.9, 11.2, 16.35, (0, 1), True)
    # Šternberská kaple
    zk = 12.42
    a, b, c, e, f = (13.75, -13.74), (20.08, -13.76), (22.74, -11.18), (22.92, -6.3), (13.75, -6.3)
    p, q = (16.1, -9.5, 19.2), (20.0, -9.5, 19.2)
    for body in ([(*a, zk), (*b, zk), q, p], [(*b, zk), (*c, zk), q], [(*c, zk), (*e, zk), (22.0, -6.3, 14.6), q], [(22.0, -6.3, 14.6), (15.0, -6.3, 14.6), p, q], [(15.0, -6.3, 14.6), (13.75, -6.3, 14.0), (*a, zk), p]):
        K.rovina(d, "bridlice", body, ven=(0, 0, 1), tloustka=.06)
    for x, y in ((a, p), (b, q), (c, q), (e, q)):
        K.hreben(d, "plech", (*x, zk + .02), y, .06, (84, 88, 86))
    K.hreben(d, "plech", p, q, .07, (84, 88, 86))
    K.trubka(d, "plech", [(*x, zk) for x in (a, b, c, e)], .08, 7, (52, 54, 54))
    for x in (p, q):
        K.tocene(d, "zelezo", x, [(.03, 0), (.02, .5), (.06, .55), (.06, .62), (.01, .7), (.004, 1.0)], 6)


def drobnosti(m):
    """Krytá křížová skupina u závěru presbytáře."""
    d = m["predsine"]
    x, y = 30.75, -5.35
    s = Smer((x, y), (1, -.75))
    K.kvadr(d, "drevo", (x, y, -.2), s.n, (.20, .24, 5.3), (46, 38, 34))
    t = s.bod(.12, 0)
    ram = Ram(s.bod(.12, -.9), s.bod(.12, .9))
    K.vytlac(d, "drevo", ram, unary_union([box(.80, 1.5, 1.0, 4.35), box(.15, 3.35, 1.65, 3.52)]), 0, .10, (52, 42, 36))
    K.trubka(d, "kamen", [ram.bod(.9, 2.2, -.10), ram.bod(.93, 2.8, -.14), ram.bod(.9, 3.35, -.10)], .10, 8, (96, 88, 78))
    K.boule(d, "kamen", ram.bod(.92, 3.62, -.13), (.09, .09, .12), 9, 6, (96, 88, 78))
    for k in (-1, 1):
        K.trubka(d, "kamen", [ram.bod(.9, 3.28, -.10), ram.bod(.9 + k * .62, 3.44, -.08)], .045, 7, (96, 88, 78))
    n = 10
    w = np.arange(n) * 2 * np.pi / n
    k = lambda r, z: np.column_stack([t[0] + r * np.cos(w), t[1] + r * np.sin(w), np.full(n, z)])            # noqa: E731
    K.plast(d, "plech", np.stack([k(1.25, 4.45), k(.75, 4.78), k(.30, 5.12), k(.05, 5.65)]), (70, 80, 72), zavreny=True)
    K.plast(d, "drevo", np.stack([k(1.25, 4.45), k(.08, 4.60)]), (44, 38, 34), zavreny=True, obrat=True)
    K.hranol(d, "kamen", K.mnohostran((x, y), .55, 8), -1.0, VY(2.95), (126, 114, 98))


# ---------------------------------------------------------------- celek

MODELY = ("hala", "vez", "ban", "presbytar", "sakristie", "kaple", "predsine", "strechy", "okna_haly", "okna_veze", "okna_presbytare", "skla")


def postav():
    """Vrátí ({název: Dilo}, místa hodin)."""
    m = {n: Dilo(VEZ if n in ("vez", "ban", "okna_veze") else ZACERNALA if n == "kaple" else BARVY) for n in MODELY}
    pud, skok, predsin_j = [], [], []                                    # půdorysy pro sokl a okna, u kterých soklová římsa uhýbá
    ZEVNITR.clear()
    KRIDLA.clear()
    DVERE.clear()

    def zapamatuj(cast, vysledek):
        """K oknům, která část právě postavila, připíše její jméno."""
        for z in ZEVNITR:
            z.setdefault("cast", cast)
        return vysledek
    zapamatuj("hala", hala(m, pud, skok))
    hodiny = zapamatuj("vez", vez(m, pud, skok))
    zapamatuj("presbytar", presbytar(m, pud, skok))
    zapamatuj("sakristie", sakristie(m, pud, skok))
    for z in ZEVNITR:
        if z["cast"] == "sakristie":                                      # uvnitř vymodelovaná není: za rozbitým oknem je tma
            K.plocha(m["sakristie"], "tma", z["ram"], z["sklo"], z["rub"] + .02)
    bez = zapamatuj("predsin_j", predsin_jizni(m, predsin_j, skok))
    dvere_s = predsin_severni(m, pud, skok)
    hlavni = list(pud)
    kaple_od = len(pud)
    zapamatuj("kaple", kaple(m, pud, skok))
    obrys_kaple = unary_union(pud[kaple_od:])
    strechy(m)
    drobnosti(m)
    for h, p in schody_predsini():
        c = np.asarray(p.exterior.coords)[:-1]
        K.hranol(m["predsine"], "kamen", c if p.exterior.is_ccw else c[::-1], -1.2, VY(h), (128, 116, 102))
    # sokl kolem celé stavby a soklová římsa
    d = m["hala"]
    portal = box(-32.0, -3.42, -26.0, 3.3)
    sakr = box(16.6, 12.4, 19.4, 14.0)
    ke_kapli = unary_union([box(13.6, -7.2, 22.3, -6.0), box(13.6, -6.5, 14.3, 4.6)])          # stěna, ke které je přistavěná kaple, a oblouk mezi lodí a presbytářem
    patka = [(0, .24), (.15, 0), (.15, -2.4), (0, -2.4)]
    obvod(d, hlavni, 1.22, patka, "kvadry", [portal, sakr, *bez, *dvere_s, obrys_kaple, ke_kapli], (113, 99, 88))
    obvod(m["kaple"], [obrys_kaple], 1.32, patka, "kvadry", [unary_union(hlavni)], (113, 99, 88))
    uhyb = [LineString([r.bod(s - w / 2, 0, h)[:2] for h in (-.5, .5)] + [r.bod(s + w / 2, 0, h)[:2] for h in (.5, -.5)]).convex_hull for r, s, w in skok]
    predsin_s = box(-12.6, 12.5, -.7, 17.6)
    obvod(d, hlavni, SOKL - .24, K.rimsa(.13, .24), "kamen", [box(-32.0, -4.15, -26.0, 3.36), sakr, *bez, predsin_s, obrys_kaple, ke_kapli, *uhyb])
    for j, kus in m.items():
        do_skutecnych(kus, VYSKY_HALY if j in ("hala", "vez", "ban", "okna_haly", "okna_veze") else VYSKY_VYCHODU)
    # skla jsou zvlášť: nevrhají stín, takže slunce a obloha svítí okny doopravdy dovnitř. Tady jsou jen nerozbitná okénka ve věži, velká okna dělá strepy.py
    for j, kus in m.items():
        if j != "skla" and "sklo" in kus.casti:
            m["skla"].casti.setdefault("sklo", []).extend(kus.casti.pop("sklo"))
    m["rucicka_hodin"], m["rucicka_minut"] = rucicky()
    return m, hodiny, pud + predsin_j + [Point(30.75, -5.35).buffer(.6, 2)]          # předsíň a podstavec kříže nemají společný sokl, ale naráží se i do nich


def kolize(pud):
    """Hrubý tvar, do kterého se naráží: stěny kolem dutých místností, otvory dveří, podlahy, sloupy, vybavení a jednoduché střechy. Volat až po katedrala_vnitrek.postav()."""
    d = Dilo(BARVY)
    mistnosti, pruchody = uvnitr.mistnosti()
    duta, pruchozi = unary_union([*mistnosti, uvnitr.OBLOUK]), unary_union([*mistnosti, uvnitr.OBLOUK, *pruchody])
    dvere = [Polygon([r.bod(s + k * w / 2, 0, h)[:2] for k, h in ((-1, -.9), (1, -.9), (1, 1.8), (-1, 1.8))]).difference(pruchozi) for r, s, w, _, _ in DVERE]
    podvezi = unary_union(mistnosti[5:6])
    diry = strepy.diry_ve_zdech(ZEVNITR, lambda z, v: VY(prevod(v, tabulka_okna(z))))
    nad = VY(PODLAHA + 6.5)                                                 # nad průchody pokračuje zeď
    hala_, vez_, presb, kap = Polygon([A, B, C, D, (-18.27, 3.4), (-28.3, 3.4)]).buffer(.1, join_style=2), box(VX0 - .1, VY0 - .1, VX1 + .1, VY1 + .1), Polygon(ZAVER).buffer(.1, join_style=2), Polygon([*KAPLE, (13.6, -6.35)])
    for t, a, b in ((unary_union(pud).simplify(.05).difference(unary_union([pruchozi, *dvere])), -1.2, 6.5), (hala_.difference(pruchozi), 6.0, nad), (hala_.difference(duta), nad - .1, 27.4), (vez_.difference(pruchozi), 6.0, nad), (vez_.difference(podvezi), nad - .1, VY(PODLAHA + 9)),
                    (vez_, VY(PODLAHA + 9) - .1, 58.8), (presb.difference(pruchozi), 6.0, 24.5), (kap.difference(pruchozi), 6.0, nad), (kap.difference(duta), nad - .1, 12.4)):
        for kus, od, do in strepy.s_otvory(t.buffer(-.005, join_style=2).buffer(.005, join_style=2).simplify(.004), a, b, diry):
            uvnitr._teleso(d, kus, od, do)
    halda = [(kus, od, do) for kus, od, do in strepy.s_otvory(box(14, 4.9, 22.0, 12.72), 6.0, 14.1, diry)]
    halda += [(Polygon(p), -1.2, VY(h)) for h, p in schody_na_vez(Ram((-28.3, 3.4), A))] + [(Polygon(p), -1.2, h) for h, p in schody_sakristie(Ram((22.0, 12.72), (14.0, 12.73)))] + [(p, -1.2, VY(h)) for h, p in schody_predsini()]
    for t, a, b in halda:
        for p in K.mnohouhelniky(t):
            c = np.asarray(p.exterior.coords)[:-1]
            c = c if p.exterior.is_ccw else c[::-1]
            K.hranol(d, "kvadry", c, a, b)
    # střechy mají stejné roviny jako v strechy(), jen bez vikýřů, žlabů a věžiček
    ok, V, N, hy, hz, sj, ss = OKAP, 13.86, 36.0, HREBEN_Y, HREBEN_Z, -6.15, 4.95
    sklon = (hz - 37.0) / (hy + 6.35)
    y1, y2 = hy - (hz - 36.62) / sklon, hy + (hz - 36.62) / sklon
    zebra = [(13.9, -6.66), *ZAVER[1:7], (13.9, 5.30)]
    vrch, konec = (13.9, -.68, 35.05), (24.9, -.68, 35.05)
    a, b, c, e, p, q, zk = (13.75, -13.74), (20.08, -13.76), (22.74, -11.18), (22.92, -6.3), (16.1, -9.5, 19.2), (20.0, -9.5, 19.2), 12.42
    nahoru, zapad_, vychod, jih, sever = (0, 0, 1), (-1, 0, 0), (1, 0, 0), (0, -1, 0), (0, 1, 0)
    for ven, body in ((nahoru, [(-28.68, -14.3, ok), (V, -13.72, ok), (V, sj, N), (-20.05, sj, N)]), (nahoru, [(-28.62, 3.4, ok), (-28.68, -14.3, ok), (-20.05, sj, N), (-20.05, 3.4, N)]),
                      (nahoru, [(V, 13.05, ok), (-19.02, 13.34, ok), (-19.02, ss, N), (V, ss, N)]),
                      (jih, [(-19.98, sj, 35.7), (V, sj, 35.7), (V, sj, 37.1), (-19.98, sj, 37.1)]), (sever, [(-19.98, ss, 35.7), (V, ss, 35.7), (V, ss, 37.1), (-19.98, ss, 37.1)]),
                      (nahoru, [(-19.9, y1, 36.62), (V, y1, 36.62), (V, hy, hz), (-19.9, hy, hz)]), (nahoru, [(V, y2, 36.62), (-19.9, y2, 36.62), (-19.9, hy, hz), (V, hy, hz)]),
                      (zapad_, [(-19.98, sj, 35.7), (-19.98, ss, 35.7), (-19.98, ss, 37.0), (-19.98, hy, hz), (-19.98, sj, 37.0)]),
                      (vychod, [(V + .2, -13.6, ok), (V + .2, 13.0, ok), (V + .2, ss, 36.3), (V + .2, hy, hz + .3), (V + .2, sj, 36.3)]),
                      (nahoru, [(*zebra[0], 24.5), (*zebra[1], 24.5), konec, vrch]), (nahoru, [(*zebra[6], 24.5), (*zebra[7], 24.5), vrch, konec]), *((nahoru, [(*i, 24.5), (*j, 24.5), konec]) for i, j in zip(zebra[1:6], zebra[2:7])),
                      (nahoru, [(22.0, 13.05, 14.02), (13.95, 13.05, 14.02), (13.95, 4.93, 22.55), (22.0, 4.93, 22.55)]), (vychod, [(22.0, 4.93, 14.0), (22.0, 13.05, 14.0), (22.0, 4.93, 22.55)]),
                      (nahoru, [(*a, zk), (*b, zk), q, p]), (nahoru, [(*b, zk), (*c, zk), q]), (nahoru, [(*c, zk), (*e, zk), (22.0, -6.3, 14.6), q]), (nahoru, [(22.0, -6.3, 14.6), (15.0, -6.3, 14.6), p, q]),
                      (nahoru, [(15.0, -6.3, 14.6), (13.75, -6.3, 14.0), (*a, zk), p])):
        K.rovina(d, "kvadry", body, ven=ven)
    r = 4.4
    q = [(VS[0] - r, VS[1] - r), (VS[0] + r, VS[1] - r), (VS[0] + r, VS[1] + r), (VS[0] - r, VS[1] + r)]
    K.hranol(d, "kvadry", q, 58.8, 62.4)
    K.jehlan(d, "kvadry", [(VS[0] + (x - VS[0]) * .74, VS[1] + (y - VS[1]) * .74) for x, y in q], 62.4, (*VS, 101.6))
    do_skutecnych(d, VYSKY_VYCHODU)
    od = d.znacka()
    nadsvetliky = strepy.diry_ve_zdech(ZEVNITR, lambda z, v: prevod(v, tabulka_okna(z)) - PODLAHA)
    for t, (_, _, _, _, vrch) in zip(dvere, DVERE):                          # překlady nade dveřmi
        for kus, spodek, strop in strepy.s_otvory(t, vrch - PODLAHA, 5.6, nadsvetliky):
            uvnitr._teleso(d, kus, spodek, strop)
    for z in ZEVNITR:
        strepy.kruzba(d, z, lambda v: prevod(v, tabulka_okna(z)) - PODLAHA)          # noqa: B023
    uvnitr.kolize_vnitrku(d)
    d.presun(lambda b, n: (b + [0, 0, PODLAHA], n), od)
    return d


def vyprazdni(d, mistnost, vrch):
    """Odstraní z vnějšku trojúhelníky, které celé leží v místnosti nebo těsně u její zdi."""
    mistnost = mistnost.buffer(.15)
    for casti in d.casti.values():
        for i, (b, n, uv, t, c) in enumerate(casti):
            uvnitr = shapely.contains_xy(mistnost, b[:, 0], b[:, 1]) & (b[:, 2] < vrch)
            t = t[~uvnitr[t].all(1)]
            jen, t2 = np.unique(t, return_inverse=True)
            casti[i] = b[jen], n[jen], uv[jen], t2.reshape(-1, 3), c[jen]


def hlavni():
    VYSTUP.mkdir(parents=True, exist_ok=True)
    m, hodiny, pud = postav()
    vnitrek, kusy = uvnitr.postav(ZEVNITR), vybaveni.postav()
    vyprazdni(m["presbytar"], uvnitr.mistnosti()[0][2], 13.0)                              # rám okna, který by koukal do kaple
    K.zapis(VYSTUP / "katedrala.glb", {f"katedrala_{n}": d for n, d in m.items()})
    K.zapis(VYSTUP / "katedrala_vnitrek.glb", {f"katedrala_vn_{n}": d for n, d in vnitrek.items()})
    K.zapis(VYSTUP / "katedrala_vybaveni.glb", {f"katedrala_ks_{n}": d for n, d in kusy.items()} | {f"katedrala_{n}": k[0] for n, k in KRIDLA.items()})
    okna = {f"katedrala_okno_{i:02d}": strepy.okno(z, BARVY, lambda v: prevod(v, tabulka_okna(z)), PODLAHA, i) for i, z in enumerate(ZEVNITR)}          # noqa: B023
    K.zapis(VYSTUP / "katedrala_okna.glb", {n: d for n, (d, *_) in okna.items()})
    K.zapis(VYSTUP / "katedrala_kolize.glb", {"katedrala_kolize": kolize(pud)})
    popis = dict(jmeno="katedrála sv. Bartoloměje", kde=KDE, prahy=PRAHY, body_na_strese=[(-23.5, 8.25), (-6, -4), (8, 9), (20, -4), (18, -10)], hodiny=[[round(v, 4) for v in h] for h in hodiny], modely={n: d.pocet() for n, d in m.items()},
                 vnitrek=dict(podlaha=PODLAHA, modely={n: d.pocet() for n, d in (vnitrek | kusy).items()}, kusy=[["ks_" + n, round(x, 4), round(y, 4), round(z + PODLAHA, 4), round(u, 2)] for n, x, y, z, u in vybaveni.mista()],
                              obrysy={"ks_" + n: k for n, k in vybaveni.OBRYSY.items() if n not in vybaveni.KE_STAVBE}, upevnene=["ks_" + n for n in vybaveni.UPEVNENE], okna=[[n, *v] for n, (_, *v) in sorted(okna.items())], lety=[strepy.let(z, lambda v: prevod(v, tabulka_okna(z))) for z in ZEVNITR],          # noqa: B023
                              dvere=[[n, *(round(float(v), 4) for v in zaves), smer] for n, (_, zaves, smer) in KRIDLA.items()], svetla=vybaveni.svetla(), mista=[[round(v, 3) for v in q] for q in uvnitr.BOXY], podlozi=[[round(float(v), 3) for v in q] for q in uvnitr.podlozi()], podlahy=[PODLAHA] * 3 + [SIN_J, SIN_S], projit=uvnitr.PROJIT, pruhledy=uvnitr.PRUHLEDY))
    (VYSTUP / "katedrala.json").write_text(json.dumps(popis, ensure_ascii=False, indent=1), encoding="utf-8")
    return popis


if __name__ == "__main__":
    vysledek = hlavni()
    print("HOTOVO", sum(vysledek["modely"].values()), "trojúhelníků zvenku,", sum(vysledek["vnitrek"]["modely"].values()), "uvnitř")
