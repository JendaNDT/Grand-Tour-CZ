"""Vyrobí modely lamp, laviček a košů a obrázek značek SPZ pro zaparkovaná auta:  python ulice/modely.py

Všechno se počítá, nic se nestahuje. Výsledek je ve vystup/ulice: ulice.glb, ulice.json (rozměry a tvary pro narážení)
a T_spz.png. Zaparkovaná auta dělá ulice/auta.py, dopravní značky ulice/znacky.py.
Metry; x = kam model míří (rameno lampy k silnici, sedící na lavičce), y = doprava, z = nahoru.
Barva je v bodech modelu, drsnost a kovovost místo souřadnic obrázku. Všem modelům tak stačí jeden materiál, jen průhledné sklo přístřešku má svůj.
Sklo, které v noci svítí, má ke kovovosti přičtený dvojnásobek čísla žárovky. Kde a jak silně lampa svítí, je v ulice.json u "svetlo".
"""
import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

KOREN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOREN))
from pipeline import glb  # noqa: E402
from ulice.znacky import _pismo  # noqa: E402

VYSTUP = KOREN / "vystup" / "ulice"
SPZ = 4, 16                 # sloupců a řad značek v obrázku, stejně jako SPZ_V_OBRAZKU v do_unrealu/vzhled.py

# povrch: (barva, drsnost, kovovost)
SEDY_NATER = (112, 118, 116), .5, .4
ZINEK, GRAFIT, LITINA = ((148, 153, 156), .48, .75), ((58, 62, 65), .5, .4), ((26, 32, 30), .46, .35)
SKLO, DIFUZOR = ((226, 220, 202), .22, 0), ((232, 234, 230), .3, 0)
# Barva světla (sRGB). Data města druh zdroje neuvádějí, je to odhad: hlavní ulice a parky mají bílé ledky, vedlejší oranžový sodík.
ZAROVKY = {"ledka": (255, 222, 184), "sodik": (255, 172, 92), "lucerna": (255, 200, 136)}
PRUHLEDNE = (170, 190, 188), .06, 0, "sklo"
DREVO, PLECH, CERNA = ((116, 82, 54), .72, 0), ((70, 78, 74), .5, .3), ((18, 18, 19), .8, 0)


def svitici(sklo, zarovka):
    return sklo[0], sklo[1], sklo[2] + 2 * (1 + list(ZAROVKY).index(zarovka))


class Model:
    def __init__(self):
        self.casti, self.kolize, self.svetlo = [], [], None

    def sviti(self, x, z, zarovka, kandel, uhel, dosah, sklon=-90):
        """Světlo lampy: místo (m), síla (cd), polovina kuželu (stupně), dosah (m) a sklon (-90 = přímo dolů, -60 = i trochu dopředu)."""
        self.svetlo = dict(misto=[round(x, 3), 0, round(z, 3)], zarovka=zarovka, kandel=kandel, uhel=uhel, dosah=dosah, sklon=sklon)

    def pridej(self, body, normaly, troj, povrch):
        """Trojúhelníky otočí tak, aby koukaly ven podle normál."""
        b, n, t = np.asarray(body, float), np.asarray(normaly, float), np.asarray(troj, int)
        n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
        kolmo = np.cross(b[t[:, 1]] - b[t[:, 0]], b[t[:, 2]] - b[t[:, 0]])
        t = t[np.linalg.norm(kolmo, axis=1) > 1e-10]
        kolmo = np.cross(b[t[:, 1]] - b[t[:, 0]], b[t[:, 2]] - b[t[:, 0]])
        dovnitr = (kolmo * n[t].sum(1)).sum(1) > 0          # výměna os při ukládání strany obrátí
        t[dovnitr] = t[dovnitr][:, ::-1]
        self.casti.append((b, n, t, povrch))

    def trubka(self, stredy, polomery, povrch, stran=16):
        """Hladká trubka kolem lomené čáry, konce uzavřené."""
        s = np.asarray(stredy, float)
        r = np.broadcast_to(np.asarray(polomery, float), len(s))
        v = np.gradient(s, axis=0)
        v /= np.linalg.norm(v, axis=1, keepdims=True)
        pomocny = np.array([0, 1.0, 0]) if np.abs(v[:, 1]).max() < .9 else np.array([1.0, 0, 0])
        p = np.cross(v, pomocny)
        p /= np.linalg.norm(p, axis=1, keepdims=True)
        q = np.cross(v, p)
        u = np.linspace(0, 2 * np.pi, stran, endpoint=False)
        n = p[:, None] * np.cos(u)[None, :, None] + q[:, None] * np.sin(u)[None, :, None]
        b = s[:, None] + n * r[:, None, None]
        self._pas(b, n, povrch)
        for i, k in ((0, -1), (-1, 1)):
            self._viko(b[i], v[i] * k, povrch)

    def _pas(self, b, n, povrch):
        m, k = b.shape[:2]
        i, j = np.meshgrid(np.arange(m - 1), np.arange(k), indexing="ij")
        a, c = (i * k + j).ravel(), (i * k + (j + 1) % k).ravel()
        self.pridej(b.reshape(-1, 3), n.reshape(-1, 3), np.concatenate([np.column_stack([a, c, c + k]), np.column_stack([a, c + k, a + k])]), povrch)

    def _viko(self, kruh, normala, povrch):
        k = len(kruh)
        self.pridej(np.vstack([kruh, kruh.mean(0)]), np.tile(normala, (k + 1, 1)), np.column_stack([np.arange(k), (np.arange(k) + 1) % k, np.full(k, k)]), povrch)

    def rotacni(self, profil, povrch, stred=(0, 0, 0), stran=20, hladke=False):
        """Těleso otočené kolem svislé osy, profil = (poloměr, výška) zdola nahoru. Hrany mezi úseky jsou ostré."""
        u = np.linspace(0, 2 * np.pi, stran, endpoint=False)
        c, s = np.cos(u), np.sin(u)
        krok = [profil] if hladke else [profil[i:i + 2] for i in range(len(profil) - 1)]
        for usek in krok:
            p = np.array(usek, float)
            d = np.gradient(p, axis=0)
            b = np.stack([np.stack([stred[0] + r * c, stred[1] + r * s, np.full(stran, stred[2] + z)], -1) for r, z in p])
            n = np.stack([np.stack([dz * c, dz * s, np.full(stran, -dr)], -1) for dr, dz in d])
            self._pas(b, n, povrch)

    def lat(self, a, b, sirka, tloustka, povrch, plocha=(0, 0, 1), zkos=0.0):
        """Tyč obdélníkového průřezu se zkosenými hranami z a do b. `plocha` = kam míří její široká strana."""
        a, b, w = (np.asarray(v, float) for v in (a, b, plocha))
        v = (b - a) / np.linalg.norm(b - a)
        q = np.cross(v, w)
        q /= np.linalg.norm(q)
        w = np.cross(q, v)
        s, t, z = sirka / 2, tloustka / 2, zkos
        r = [(s, -t + z), (s, t - z), (s - z, t), (-s + z, t), (-s, t - z), (-s, -t + z), (-s + z, -t), (s - z, -t)] if z else [(s, -t), (s, t), (-s, t), (-s, -t)]
        obrys = np.array([q * x + w * y for x, y in r])
        k = len(r)
        for i in range(k):
            j = (i + 1) % k
            n = np.cross(obrys[j] - obrys[i], v)
            n = n if n @ (obrys[i] + obrys[j]) > 0 else -n
            self.pridej([a + obrys[i], a + obrys[j], b + obrys[j], b + obrys[i]], np.tile(n, (4, 1)), [(0, 1, 2), (0, 2, 3)], povrch)
        for konec, smer in ((a, -v), (b, v)):
            self._viko(konec + obrys, smer, povrch)

    def cast(self, material="ulice"):
        casti = [c for c in self.casti if (c[3][3] if len(c[3]) > 3 else "ulice") == material]
        posun = np.cumsum([0] + [len(c[0]) for c in casti[:-1]])
        b, n = (np.concatenate([c[i] for c in casti]) for i in (0, 1))
        t = np.concatenate([c[2] + p for c, p in zip(casti, posun)])
        barvy = np.concatenate([np.tile(np.array(c[3][0], float), (len(c[0]), 1)) for c in casti])
        uv = np.concatenate([np.tile(np.array(c[3][1:3], float), (len(c[0]), 1)) for c in casti])
        return material, b[:, [0, 2, 1]], n[:, [0, 2, 1]], uv, t, barvy

    # tvary pro narážení: kvádr (střed, rozměr) a svislý válec (střed, poloměr, výška), v metrech
    def kvadr_kolize(self, stred, rozmer):
        self.kolize.append(dict(tvar="kvadr", stred=list(stred), rozmer=list(rozmer)))

    def valec_kolize(self, polomer, vyska, stred=(0, 0)):
        self.kolize.append(dict(tvar="valec", stred=[*stred, vyska / 2], polomer=polomer, vyska=vyska))


# ---------------------------------------------------------------- lampy

def _oblouk(x0, z0, x1, z1, bodu=9):
    """Čtvrtkruh ze svislého sloupu do skoro vodorovného ramene."""
    u = np.linspace(0, np.pi / 2 * .93, bodu)
    return np.column_stack([x0 + (x1 - x0) * (1 - np.cos(u)), np.zeros(bodu), z0 + (z1 - z0) * np.sin(u)])


def _hlava(m, x, z, delka, sirka, povrch, zarovka, **svetlo):
    """Ploché svítidlo na konci ramene, světlo míří dolů."""
    m.lat((x - .06, 0, z), (x + delka, 0, z + .03), sirka, .085, povrch, zkos=.028)
    m.lat((x + .02, 0, z + .05), (x + delka * .55, 0, z + .065), sirka * .55, .05, povrch, zkos=.02)
    m.lat((x + delka * .22, 0, z - .040), (x + delka * .95, 0, z - .018), sirka * .74, .016, svitici(DIFUZOR, zarovka))
    m.sviti(x + delka * .58, z - .06, zarovka, **svetlo)


def _patka(m, r, povrch):
    m.rotacni([(r * 2.0, 0), (r * 2.0, .02), (r * 1.15, .03), (r * 1.15, .05)], povrch)
    for u in range(4):
        a = math.pi / 4 + u * math.pi / 2
        m.rotacni([(.014, .02), (.014, .045), (0, .05)], ZINEK, (r * 1.6 * math.cos(a), r * 1.6 * math.sin(a), 0), 6)


def lampa_silnicni():
    m = Model()
    _patka(m, .10, ZINEK)
    m.trubka([(0, 0, 0), (0, 0, 1.4), (0, 0, 1.45), (0, 0, 7.2)], [.095, .092, .076, .052], ZINEK)
    m.lat((-.082, 0, .55), (-.082, 0, .95), .10, .02, ZINEK, (1, 0, 0), .004)          # dvířka
    o = _oblouk(0, 7.2, 1.55, 8.55)
    m.trubka(np.vstack([o, [1.95, 0, 8.62]]), np.linspace(.050, .032, len(o) + 1), ZINEK, 12)
    _hlava(m, 1.95, 8.63, .72, .30, ZINEK, "ledka", kandel=420, uhel=66, dosah=28)
    m.valec_kolize(.11, 7.5)
    return m


def _trolejovy_sloup(m):
    """Silnější ocelový sloup, který drží trolej."""
    _patka(m, .135, SEDY_NATER)
    m.trubka([(0, 0, 0), (0, 0, 2.6), (0, 0, 2.66), (0, 0, 5.2), (0, 0, 5.26), (0, 0, 8.0)], [.125, .125, .105, .105, .085, .085], SEDY_NATER, 14)
    m.rotacni([(.095, 7.98), (.095, 8.02), (0, 8.07)], SEDY_NATER, stran=14)
    m.lat((-.118, 0, .60), (-.118, 0, 1.0), .11, .022, SEDY_NATER, (1, 0, 0), .004)
    m.valec_kolize(.14, 8.0)


def sloup_trolej():
    m = Model()
    _trolejovy_sloup(m)
    return m


def lampa_trolejova():
    """Lampa na trolejovém sloupu, jaké bývají podél tramvajových tratí."""
    m = Model()
    _trolejovy_sloup(m)
    m.trubka([(0, 0, 7.85), (.6, 0, 8.25), (1.95, 0, 8.52)], [.045, .040, .032], SEDY_NATER, 12)
    _hlava(m, 1.95, 8.53, .72, .30, SEDY_NATER, "ledka", kandel=420, uhel=66, dosah=28)
    return m


def lampa_ulicni():
    m = Model()
    _patka(m, .075, GRAFIT)
    m.trubka([(0, 0, 0), (0, 0, 1.1), (0, 0, 1.14), (0, 0, 6.0)], [.072, .070, .056, .040], GRAFIT)
    m.lat((-.063, 0, .45), (-.063, 0, .80), .08, .016, GRAFIT, (1, 0, 0), .003)
    m.trubka([(0, 0, 5.75), (.32, 0, 5.95), (.72, 0, 6.02)], [.026, .024, .022], GRAFIT, 10)
    m.rotacni([(.044, 5.98), (.044, 6.03), (.0, 6.07)], GRAFIT, stran=12)
    _hlava(m, .72, 6.03, .56, .24, GRAFIT, "sodik", kandel=210, uhel=66, dosah=21)
    m.valec_kolize(.085, 6.0)
    return m


def _lucerna(m, x, z, k=1.0):
    """Šestiboká lucerna: dole užší, nahoře širší, stříška se špičkou. (x, z) je její spodek."""
    hran = 6
    u = np.arange(hran) * 2 * np.pi / hran + np.pi / 6
    kruh = lambda r, h: np.column_stack([x + r * k * np.cos(u), r * k * np.sin(u), np.full(hran, z + h * k)])
    dole, nahore = kruh(.105, .05), kruh(.175, .42)
    for i in range(hran):                                   # skla a mezi nimi rámečky
        j = (i + 1) % hran
        n = np.cross(dole[j] - dole[i], nahore[i] - dole[i])
        n = n if n @ (dole[i] - [x, 0, z + .05 * k]) > 0 else -n
        m.pridej([dole[i], dole[j], nahore[j], nahore[i]], np.tile(n, (4, 1)), [(0, 1, 2), (0, 2, 3)], svitici(SKLO, "lucerna"))
        m.trubka([dole[i], nahore[i]], .010 * k, LITINA, 6)
        for a, b in ((dole[i], dole[j]), (nahore[i], nahore[j])):
            m.trubka([a, b], .013 * k, LITINA, 6)
    m.rotacni([(.035 * k, 0), (.06 * k, .02 * k), (.115 * k, .05 * k)], LITINA, (x, 0, z), 12)
    m.rotacni([(0, .415 * k), (.205 * k, .42 * k), (.205 * k, .435 * k), (.13 * k, .50 * k), (.075 * k, .53 * k), (.075 * k, .57 * k), (.035 * k, .60 * k), (.016 * k, .63 * k), (.026 * k, .655 * k), (0, .70 * k)], LITINA, (x, 0, z), 12)


def lampa_historicka():
    m = Model()
    m.rotacni([(.20, 0), (.20, .10), (.165, .14), (.165, .20), (.14, .26), (.13, .62), (.15, .66), (.15, .72), (.10, .80), (.085, .90)], LITINA, stran=16)
    m.rotacni([(.085, .90), (.060, 1.05), (.052, 2.9), (.046, 3.30)], LITINA, hladke=True, stran=16)
    for h in (1.35, 2.75, 3.20):
        m.rotacni([(.05, h), (.082, h + .02), (.082, h + .05), (.05, h + .07)], LITINA, stran=16)
    m.trubka([(0, -.24, 3.02), (0, .24, 3.02)], .014, LITINA, 8)            # příčka na žebřík
    m.rotacni([(.046, 3.30), (.075, 3.36), (.040, 3.42), (.040, 3.46)], LITINA, stran=16)
    _lucerna(m, 0, 3.45, 1.25)
    m.sviti(0, 3.8, "lucerna", kandel=95, uhel=79, dosah=16)
    m.valec_kolize(.17, 3.4)
    return m


def lampa_parkova():
    m = Model()
    _patka(m, .06, GRAFIT)
    m.trubka([(0, 0, 0), (0, 0, .9), (0, 0, .93), (0, 0, 3.55)], [.060, .058, .044, .038], GRAFIT)
    m.rotacni([(.05, 3.52), (.085, 3.56), (.085, 3.60)], GRAFIT)
    m.rotacni([(.080, 3.60), (.115, 3.92)], svitici(SKLO, "ledka"))
    m.sviti(0, 3.8, "ledka", kandel=60, uhel=79, dosah=15)
    m.rotacni([(.10, 3.915), (.27, 3.92), (.27, 3.94), (.10, 4.0), (0, 4.02)], GRAFIT, stran=28)
    m.valec_kolize(.075, 3.7)
    return m


def lampa_nastenna():
    """Rameno na zdi, počátek je na omítce."""
    m = Model()
    m.lat((.012, 0, -.17), (.012, 0, .17), .14, .024, GRAFIT, (1, 0, 0), .005)
    m.trubka([(.02, 0, -.08), (.35, 0, .10), (.85, 0, .20)], [.026, .024, .021], GRAFIT, 10)
    _hlava(m, .85, .20, .54, .24, GRAFIT, "sodik", kandel=190, uhel=66, dosah=21, sklon=-70)
    return m


def lampa_stropni():
    """Zářivka na stropě podjezdu, počátek je na spodku mostovky."""
    m = Model()
    m.lat((-.62, 0, -.045), (.62, 0, -.045), .16, .09, GRAFIT, zkos=.02)
    m.lat((-.56, 0, -.098), (.56, 0, -.098), .115, .016, svitici(DIFUZOR, "ledka"))
    m.sviti(0, -.14, "ledka", kandel=150, uhel=79, dosah=15)
    return m


def lampa_nastenna_historicka():
    m = Model()
    m.lat((.012, 0, -.26), (.012, 0, .22), .10, .024, LITINA, (1, 0, 0), .006)
    m.trubka([(.02, 0, .12), (.70, 0, .12)], .014, LITINA, 8)
    u = np.linspace(0, np.pi / 2, 9)
    m.trubka(np.column_stack([.02 + .46 * np.sin(u), 0 * u, .11 - .32 * np.cos(u)]), .011, LITINA, 8)
    w = np.linspace(0, 2.6 * np.pi, 22)                     # ozdobná spirála pod ramenem
    r = np.linspace(.085, .015, 22)
    m.trubka(np.column_stack([.17 + r * np.cos(w + 2.4), 0 * w, .015 + r * np.sin(w + 2.4)]), .007, LITINA, 6)
    m.trubka([(.66, 0, .12), (.66, 0, .04)], .012, LITINA, 8)
    _lucerna(m, .66, -.66, 1.0)
    m.sviti(.72, -.42, "lucerna", kandel=85, uhel=72, dosah=16, sklon=-66)
    return m


# ---------------------------------------------------------------- lavičky a koše

def lavicka():
    m = Model()
    delka = 1.80
    for y in (-.68, .68):
        for body in ([(.24, y, 0), (.20, y, .22), (.19, y, .40)], [(-.27, y, 0), (-.20, y, .20), (-.19, y, .40), (-.25, y, .62), (-.33, y, .86)], [(-.20, y, .395), (.22, y, .405)]):
            for a, b in zip(body, body[1:]):
                m.lat(a, b, .055, .035, LITINA, (0, 1, 0), .006)
        m.trubka([(.19, y, .40), (.20, y, .56), (.14, y, .63), (-.10, y, .64), (-.255, y, .64)], .014, LITINA, 8)          # opěrka ruky
        for x in (.24, -.27):
            m.lat((x - .05, y, .008), (x + .05, y, .008), .09, .016, LITINA)
    for x in (.185, .095, .005, -.085, -.175):
        m.lat((x, -delka / 2, .432), (x, delka / 2, .432), .075, .034, DREVO, zkos=.008)
    for i, z in enumerate((.56, .66, .76, .85)):
        x = -.21 - (z - .56) * .34
        m.lat((x, -delka / 2, z), (x, delka / 2, z), .075, .030, DREVO, (1, 0, .30), .008)
    m.kvadr_kolize((0, 0, .26), (.46, delka, .52))          # o kousek výš než sedák, jinak na ni postava při chůzi sama vyleze (schod 45 cm)
    m.kvadr_kolize((-.27, 0, .66), (.14, delka, .44))
    return m


def kos():
    m = Model()
    m.rotacni([(.19, 0), (.19, .02), (.05, .03), (.05, .10)], LITINA)
    m.rotacni([(0, .10), (.185, .10), (.205, .14), (.215, .74), (.225, .75), (.225, .775), (.19, .775), (.185, .70), (0, .70)], PLECH, stran=28)
    u = np.arange(20) * 2 * np.pi / 20
    for a in u:                                             # svislé latě kolem nádoby
        c, s = math.cos(a), math.sin(a)
        m.lat((.212 * c, .212 * s, .15), (.222 * c, .222 * s, .73), .045, .016, DREVO, (c, s, 0), .004)
    m.rotacni([(0, .701), (.184, .701)], CERNA)
    for s in (1, -1):
        m.lat((0, s * .19, .76), (0, s * .19, .98), .03, .014, LITINA, (0, 1, 0))
    m.rotacni([(0, .96), (.235, .97), (.235, .985), (.12, 1.03), (0, 1.045)], PLECH, stran=28)
    m.valec_kolize(.24, 1.0)
    return m


def pristresek():
    """Přístřešek na zastávce, vlastní návrh. x = kam se dívají čekající (ke kolejím), y = podél nich. Obrys má PRISTRESEK v pipeline/vybaveni.py."""
    m = Model()
    for y in (-2.0, -.67, .67, 2.0):
        m.lat((-.70, y, -.15), (-.70, y, 2.42), .07, .07, GRAFIT, (0, 1, 0), .008)
        m.lat((-.72, y, 2.36), (.74, y, 2.47), .05, .09, GRAFIT, zkos=.008)
    for y in (-2.0, 2.0):
        m.lat((.38, y, -.15), (.38, y, 2.43), .05, .05, GRAFIT, (0, 1, 0), .006)
        for z in (.22, 2.12):
            m.lat((-.70, y, z), (.38, y, z), .03, .04, GRAFIT)
        m.lat((-.16, y, .24), (-.16, y, 2.10), 1.0, .012, PRUHLEDNE, (0, 1, 0))
    for a, b in ((-2.0, -.67), (-.67, .67), (.67, 2.0)):
        for z in (.22, 2.12):
            m.lat((-.70, a, z), (-.70, b, z), .04, .03, GRAFIT)
        m.lat((-.70, (a + b) / 2, .24), (-.70, (a + b) / 2, 2.10), 1.25, .012, PRUHLEDNE, (1, 0, 0))
    m.lat((0, -2.12, 2.50), (0, 2.12, 2.50), 1.62, .07, PLECH, zkos=.02)
    m.lat((.02, -1.4, 2.452), (.02, 1.4, 2.452), .11, .02, svitici(DIFUZOR, "ledka"))
    for x in (-.52, -.42, -.32, -.22):
        m.lat((x, -1.75, .46), (x, .55, .46), .085, .03, DREVO, zkos=.007)
    for y in (-1.5, -.6, .3):
        m.lat((-.66, y, .42), (-.18, y, .42), .05, .04, GRAFIT)
    m.lat((-.655, 1.02, 1.20), (-.655, 1.62, 1.20), .84, .025, ((232, 232, 226), .35, 0), (1, 0, 0))        # tabule s jízdním řádem
    m.sviti(.02, 2.42, "ledka", kandel=55, uhel=76, dosah=7)
    m.kvadr_kolize((-.70, 0, 1.15), (.10, 4.1, 2.3))
    for y in (-2.0, 2.0):
        m.kvadr_kolize((-.16, y, 1.15), (1.14, .08, 2.3))
    m.kvadr_kolize((-.40, -.6, .28), (.48, 2.4, .56))
    m.kvadr_kolize((0, 0, 2.5), (1.62, 4.24, .08))
    return m


MODELY = dict(sloup_trolej=sloup_trolej, lampa_trolejova=lampa_trolejova, pristresek=pristresek, lampa_silnicni=lampa_silnicni, lampa_ulicni=lampa_ulicni, lampa_historicka=lampa_historicka, lampa_parkova=lampa_parkova,
              lampa_stropni=lampa_stropni, lampa_nastenna=lampa_nastenna, lampa_nastenna_historicka=lampa_nastenna_historicka, lavicka=lavicka, kos=kos)


# ---------------------------------------------------------------- SPZ

def obrazek_spz():
    """Smyšlené značky aut. Písmeno G se na českých značkách nepoužívá, takže žádná z nich nemůže patřit skutečnému autu."""
    r, w, h = np.random.default_rng(2026), 512, 128
    o = Image.new("RGB", (w * SPZ[0], h * SPZ[1]), (16, 16, 16))
    d = ImageDraw.Draw(o)
    for i in range(SPZ[0] * SPZ[1]):
        l, y = i % SPZ[0] * w, i // SPZ[0] * h
        d.rounded_rectangle([l + 5, y + 11, l + w - 6, y + h - 12], 10, fill=(240, 240, 236))
        d.rectangle([l + 5, y + 11, l + 48, y + h - 12], fill=(10, 45, 140))
        for k in range(12):
            a = k * math.pi / 6
            x, z = l + 27 + 13 * math.cos(a), y + 42 + 13 * math.sin(a)
            d.ellipse([x - 2, z - 2, x + 2, z + 2], fill=(250, 205, 20))
        d.text((l + 27, y + 91), "CZ", font=_pismo(26), fill=(240, 240, 236), anchor="mm")
        for x, text in ((165, f"{r.integers(1, 9)}G{r.integers(0, 10)}"), (362, f"{r.integers(1000, 9999)}")):
            d.text((l + x, y + h / 2), text, font=_pismo(92), fill=(16, 16, 16), anchor="mm")
    o.save(VYSTUP / "T_spz.png", optimize=True)


def hlavni():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    VYSTUP.mkdir(parents=True, exist_ok=True)
    modely, popis = {}, {}
    for jmeno, vyrob in MODELY.items():
        m = vyrob()
        modely[jmeno] = [m.cast(material) for material in ("ulice", "sklo") if material == "ulice" or any(len(c[3]) > 3 for c in m.casti)]
        b = np.concatenate([c[1] for c in modely[jmeno]])
        popis[jmeno] = dict(od=b.min(0)[[0, 2, 1]].round(3).tolist(), do=b.max(0)[[0, 2, 1]].round(3).tolist(), trojuhelniku=sum(len(c[4]) for c in modely[jmeno]), kolize=m.kolize) | (dict(svetlo=m.svetlo) if m.svetlo else {})
        print(f"  {jmeno}: {popis[jmeno]['trojuhelniku']} trojúhelníků, výška {popis[jmeno]['do'][2]} m")
    glb.zapis(VYSTUP / "ulice.glb", modely, {"ulice": (255, 255, 255), "sklo": (255, 255, 255)})
    (VYSTUP / "ulice.json").write_text(json.dumps(dict(jednotky="metry", zarovky=ZAROVKY, modely=popis), ensure_ascii=False, indent=1), encoding="utf-8")
    obrazek_spz()


if __name__ == "__main__":
    hlavni()
