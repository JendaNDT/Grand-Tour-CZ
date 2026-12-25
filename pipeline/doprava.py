"""Kudy jezdí auta: jízdní pruhy, průjezdy křižovatkami, přednosti a přechody.

Osy silnic jsou ze ZABAGED. Jednosměrky, pěší zóny, zákazy odbočení a přednosti prozradí skutečné dopravní značky z otevřených
dat Plzně. Které křižovatky řídí semafory, prozradí detektory ve vozovce, které k nim město vede. Odhad jsou počty pruhů,
povolené rychlosti a u semaforů to, kdo má zelenou s kým a jak dlouho. Přechody a stopčáry jsou z dat města (znaceni.py), místa
bez čar, kudy se přechází vedlejší ulice, jsou odhad.
Souřadnice jsou místní metry: x = východ, y = jih, z = výška nad počátkem.
"""
import json
import math
from collections import Counter

import numpy as np
import shapely
from scipy.ndimage import distance_transform_edt, gaussian_filter1d, map_coordinates, minimum_filter1d
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import nearest_points, substring, unary_union

from . import vozovky
from .povrchy import mistni
from .vybaveni import KROK as POLICKO, SMYCKY, _body
from .znaceni import PRECHOD, STOPCARA, _bod

KROK = 1.5                        # vzdálenost bodů na pruhu
AUTO = (4.40, 1.74)               # délka a šířka jezdícího auta
NAPRAVA = 1.30                    # od středu auta k nápravě
ROZESTUP = 2.15                   # blíž u sebe už se dvě projíždějící auta počítají jako srážka
NAJEDE = 0.5                 # o tolik metrů smí auto při odbočení přečnívat přes obrubník
VEDLE = 1.95                 # auto je široké 1,74 m
OD_KRAJE = 1.05              # a tak daleko od obrubníku
MRIZ = 0.25                  # po kolika metrech se poloha pruhu na šířku silnice hledá
DALEKO = 10.0                # jak daleko od osy může ležet jízdní pás dělené silnice
OD_CARY = 1.15               # tak daleko od podélné čáry vede střed auta, když je kam uhnout
NEJKRATSI = 13.0                  # kratší kus ulice mezi křižovatkami patří do křižovatky
KRATKY = 6.6                      # tolik stačí, když pruh zkrátil skutečný přechod nebo stopčára: vejde se jedno auto
PRED_PRECHODEM = PRECHOD / 2 + 1.6      # tady od středu přechodu zastaví předek auta, když tam není stopčára
PRED_CAROU = STOPCARA / 2 + 0.15        # tady od středu stopčáry končí pruh
RYCHLOST = {"hlavni": 50 / 3.6, "ulice": 38 / 3.6, "zona": 20 / 3.6, "krizovatka": 30 / 3.6}
DO_STRANY, BRZDENI = 2.2, 1.8     # pohodlné zrychlení v zatáčce a při brzdění (m/s²)
VEN = "ven"                       # okraj mapy
PATRO = 2.5                       # o tolik metrů výš už vede silnice po mostě nad tou druhou a nepotkají se
# Semafory, všechno ve vteřinách. Oranžovou má ve stejné délce i provoz/logika.py.
ZELENA, NEJKRATSI_ZELENA = 12.0, 10.0     # zelená pro auta, kratší je u křižovatek, kde se střídají čtyři směry
ORANZOVA, VYKLIZENI = 3.0, 2.0            # než dostane zelenou další směr
CHUZE, NEJKRATSI_PRO_LIDI = 1.12, 5.0     # tak rychle (m/s) jde nejpomalejší chodec
ODBOCUJE = 35                             # od kolika stupňů auto odbočuje a chodcům s ním může svítit zelená zároveň


def _vpravo(v):
    """Směr doprava pro toho, kdo jede ve směru v (y míří na jih)."""
    v = np.asarray(v, float)
    return np.stack([-v[..., 1], v[..., 0]], -1)


def _uhel(a, b):
    """O kolik stupňů se zatočí doprava ze směru a do směru b (−180 až 180)."""
    return math.degrees(math.atan2(a[0] * b[1] - a[1] * b[0], a[0] * b[0] + a[1] * b[1]))


def _delky(b):
    return np.concatenate([[0], np.cumsum(np.hypot(*np.diff(b[:, :2], axis=0).T))])


def _prevzorkuj(b, krok=KROK):
    s = _delky(b)
    q = np.linspace(0, s[-1], max(int(round(s[-1] / krok)), 1) + 1)
    return np.column_stack([np.interp(q, s, b[:, i]) for i in range(b.shape[1])])


def _smery(b):
    v = np.gradient(b[:, :2], axis=0) if len(b) > 1 else np.array([[1.0, 0]])
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)


def _vyhlad(b, sigma):
    """Zakulatí rohy, konce i jejich směr zůstanou na místě."""
    n = min(int(4 * sigma), len(b) - 1)
    if n < 2:
        return b
    okraj = np.vstack([2 * b[0] - b[n:0:-1], b, 2 * b[-1] - b[-2:-n - 2:-1]])
    return gaussian_filter1d(okraj, sigma, axis=0)[n:-n]


def _krivka(p0, v0, p1, v1, a, b):
    """Oblouk mezi dvěma pruhy; a, b = jak daleko se drží směru na začátku a na konci."""
    t, d = np.linspace(0, 1, 40)[:, None], np.hypot(*(p1 - p0))
    q0, q1 = p0 + v0 * d * a, p1 - v1 * d * b
    return (1 - t) ** 3 * p0 + 3 * t * (1 - t) ** 2 * q0 + 3 * t ** 2 * (1 - t) * q1 + t ** 3 * p1


def obrysy(b, delka=AUTO[0], sirka=AUTO[1]):
    """Obrysy auta, které projíždí body b."""
    v = _smery(b)
    a, q, s = v * delka / 2, _vpravo(v) * sirka / 2, b[:, :2]
    return shapely.polygons(np.stack([s - a - q, s + a - q, s + a + q, s - a + q], 1))


def _nejmensi_polomer(b):
    v = _smery(b)
    d = np.abs([_uhel(v[i], v[i + 1]) for i in range(len(v) - 1)])
    k = np.hypot(*np.diff(b[:, :2], axis=0).T)
    return float((k / np.maximum(np.radians(d), 1e-6)).min())


def _rada(faze, start, n):
    """Fáze, které jdou od `start` hned po sobě (po poslední zase první)."""
    rada = [start]
    while len(rada) < n and (rada[-1] + 1) % n in faze:
        rada.append((rada[-1] + 1) % n)
    return rada


class Doprava:
    """`useky`: pruhy a průjezdy křižovatkami, `prechody`: místa, kde přes vozovku chodí lidé."""

    def __init__(self, pilot, povrch, linie, mosty, zem, znaceni, ulice):
        self.pilot, self.povrch, self.mosty, self.zem, self.znaceni, self.vybaveni = pilot, povrch, mosty, zem, znaceni, ulice
        self.pul = pilot.velikost_m / 2
        silnice = ulice._rastr([znaceni.jizdni, znaceni.na_mostech])
        self.hloubka = ((distance_transform_edt(silnice) - 0.5) * silnice - (distance_transform_edt(~silnice) - 0.5) * ~silnice).astype(np.float32) * POLICKO
        self.souhrn, self.rozpory = Counter(), []
        self.tramvaje = unary_union([mistni(pilot, l["geometrie"]).buffer(3.0) for l in linie if l["druh"] == "tramvaj"] or [Polygon()])
        self._osy()
        self._smery_ze_znacek()
        self._uklid()
        self._mista_prechodu()
        self._pruhy()
        self._krizovatky()
        self._prednosti()
        self._rychlosti()
        self._prechody_na_pruzich()
        self._semafory()

    def _od_kraje(self, b):
        """Jak daleko uvnitř vozovky bod je, mimo ni záporně."""
        b = np.asarray(b, float)
        return map_coordinates(self.hloubka, [(b[..., 1].ravel() + self.pul) / POLICKO - 0.5, (b[..., 0].ravel() + self.pul) / POLICKO - 0.5], order=1, mode="nearest").reshape(b.shape[:-1])

    def _sirky(self, b, v, dosah=12.0):
        """Kolik vozovky je od bodů vpravo a vlevo: pole (n, 2)."""
        b, v = np.atleast_2d(b), np.atleast_2d(v)
        t = np.arange(0, dosah, 0.1)
        w = []
        for z in (1, -1):
            venku = self._od_kraje(b[:, None] + _vpravo(v)[:, None] * z * t[None, :, None]) <= 0
            w.append(np.where(venku.any(1), t[venku.argmax(1)], dosah))
        return np.stack(w, 1)

    def _vysky(self, b, v):
        """Výška vozovky v bodech b, kterými se jede směrem v: po mostě vede po mostovce, pod mostem po zemi."""
        utm = np.column_stack(self.pilot.z_mistnich(*np.asarray(b, float).T))
        most = vozovky.vyska_na_moste(self.mosty, utm, v * [1, -1]) - self.pilot.vyska_pocatku_m
        zeme = self.zem.vyska(*np.asarray(b, float).T)
        return np.fmax(np.fmax(most, zeme), self._okraj_mostu(utm, zeme))

    def _vys(self, g, h, bod=None):
        """O kolik metrů výš vede čára g než h v tomhle místě, jinak tam, kde jsou si nejblíž."""
        body = nearest_points(g, h) if bod is None else (bod, bod)
        b, v = zip(*(_bod(c, c.project(q)) for c, q in zip((g, h), body)))
        z = self._vysky(np.vstack(b), np.vstack(v))
        return float(z[0] - z[1])

    def _nad_sebou(self, g, h, bod=None):
        """Vedou čáry každá v jiném patře?"""
        return abs(self._vys(g, h, bod)) > PATRO

    def _presah(self, b):
        """O kolik metrů auto na trase nejvíc přečnívá přes obrubník."""
        v = _smery(b)
        rohy = np.concatenate([b[:, :2] + v * i * AUTO[0] / 2 + _vpravo(v) * j * AUTO[1] / 2 for i in (1, 0, -1) for j in (1, -1)])
        rohy = rohy[np.abs(rohy).max(1) < self.pul - 1]
        return max(float(-self._od_kraje(rohy).min()), 0.0) if len(rohy) else 0.0

    # ------------------------------------------------------------ síť ulic

    def _osy(self):
        """Osy, po kterých se jezdí, rozdělené ve všech křižovatkách."""
        cary = [dict(cara=o["cara"], hlavni=o["hlavni"], nazev=o["nazev"], smer=o["smer"], sirka=o["sirka"], kostky=o["kostky"], hlasy=0, zakaz=False, zona=False)
                for o in self.povrch.osy if o["cara"].length > 0.3]
        konce = cKDTree(np.array([k for o in cary for k in (o["cara"].coords[0], o["cara"].coords[-1])]))
        hotove = []
        for o in cary:
            g = o["cara"]
            if not o["hlavni"] and not o["nazev"]:
                krizi = [x for x in cary if x is not o and g.crosses(x["cara"]) and not any(len(konce.query_ball_point(q.coords[0], 1.0)) for q in shapely.get_parts(g.intersection(x["cara"])))]
                # Most nad jinou ulicí ve skutečnosti provoz má, i když v datech nemá jméno (Rooseveltův).
                krizi = [x for x in krizi if not (x["hlavni"] or x["nazev"]) or not all(self._vys(g, x["cara"], q) > PATRO for q in shapely.get_parts(g.intersection(x["cara"])))]
                if krizi or g.intersection(self.tramvaje).length > 0.5 * g.length:       # podjezd nebo tramvajové těleso
                    self.souhrn["os mimo provoz"] += 1
                    continue
            u_osy = [i for i in range(len(konce.data)) if g.distance(Point(konce.data[i])) < 0.8]
            u_osy = [i for i in u_osy if not self._nad_sebou(g, cary[i // 2]["cara"], Point(konce.data[i]))]       # ulice pod mostem se s ním nekříží
            rezy = sorted({round(g.project(Point(konce.data[i])), 2) for i in u_osy})
            rezy = [0.0] + [s for s in rezy if 1.0 < s < g.length - 1.0] + [g.length]
            hotove += [o | dict(cara=substring(g, a, b)) for a, b in zip(rezy[:-1], rezy[1:])]
        self.osy = hotove
        self._ocisluj()

    def _ocisluj(self):
        """Každé ose dá čísla uzlů na začátku a na konci."""
        k = np.array([b for o in self.osy for b in (o["cara"].coords[0], o["cara"].coords[-1])])
        d = cKDTree(k).query_pairs(0.9, output_type="ndarray")
        _, u = connected_components(coo_matrix((np.ones(len(d)), d.T), (len(k), len(k))), directed=False)
        self.uzly = np.array([k[u == i].mean(0) for i in range(u.max() + 1)])
        for i, o in enumerate(self.osy):
            o["u"] = (int(u[2 * i]), int(u[2 * i + 1]))

    def _okraj(self, u):
        return np.abs(self.uzly[u]).max() > self.pul - 9

    def _smery_ze_znacek(self):
        """Jednosměrky a zákazy vjezdu. Značka stojí u toho konce ulice, kterého se týká."""
        self.znacky = []
        for s in self.vybaveni.sloupky:
            for strana, kody in ((1, s["predni"]), (-1, s["zadni"])):
                self.znacky += [dict(kod=k, m=np.asarray(s["misto"]), celem=np.asarray(s["celem"]) * strana) for k, _ in kody]
        for z in self.znacky:
            if z["kod"] not in ("IP4b", "B2", "IZ6a", "B1", "B11", "IZ5a"):
                continue
            nej = None
            for o in self.osy:
                g, p = o["cara"], Point(z["m"])
                if o["hlavni"] or g.distance(p) > 11 or g.length < 12:
                    continue
                s = g.project(p)
                v = _bod(g, s)[1][0]
                od_konce, konec = min((s, 0), (g.length - s, 1))
                if abs(v @ z["celem"]) < 0.75 or od_konce > max(26, 0.42 * g.length):
                    continue
                cena = g.distance(p) + 0.15 * od_konce
                if nej is None or cena < nej[0]:
                    nej = cena, o, konec
            if nej is None:
                self.souhrn["značek bez ulice"] += 1
                continue
            _, o, konec = nej
            if z["kod"] in ("IP4b", "B2"):
                o["hlasy"] += (1 if konec == 0 else -1) * (1 if z["kod"] == "IP4b" else -1)
            elif z["kod"] == "IZ5a":
                o["zona"] = True
            else:
                o["zakaz"] = True

        for x, y, smer in self.pilot.smery.get("seznam", ()):
            g = min(self.osy, key=lambda o: o["cara"].distance(Point(x, y)))
            v = _bod(g["cara"], g["cara"].project(Point(x, y)))[1][0]
            g["smer"] = 1 if v @ [math.cos(math.radians(smer)), math.sin(math.radians(smer))] > 0 else -1

    def _uklid(self):
        """Zahodí slepé ulice a místa, odkud se nedá odjet, a spojí ulice, které na sebe jen navazují."""
        self.osy = [o for o in self.osy if not o["zakaz"] or o["hlavni"]]
        self._bez_slepych()
        self._spoj()
        for o in self.osy:
            if not o["smer"] and o["hlasy"]:
                o["smer"] = 1 if o["hlasy"] > 0 else -1
            if o["smer"] == -1:
                o["cara"], o["smer"], o["u"], o["hlasy"] = o["cara"].reverse(), 1, o["u"][::-1], -o["hlasy"]
        self._kruhove_objezdy()
        self._delene_silnice()
        # Úzkou ulicí se dvě auta neminou. Když ji značka neurčí, je jednosměrná směrem, který víc ulic zachová.
        for o in self.osy:
            o["uzka"] = self._uzka(o)
        for o in [o for o in self.osy if o["uzka"] and not o["smer"]]:
            pocty = []
            for smer in (1, -1):
                o["smer"] = smer
                pocty.append(len(self._silne_souvisle()))
            o["smer"] = 1
            if pocty[1] > pocty[0]:
                o["cara"], o["u"] = o["cara"].reverse(), o["u"][::-1]
            self.souhrn["úzkých ulic jedním směrem"] += 1
        while True:
            zije = self._silne_souvisle()
            nove = []
            for i, o in enumerate(self.osy):
                a, b = (i, 0) in zije, (i, 1) in zije
                if a or b:
                    if a != b and not o["smer"]:
                        o["smer"] = 1
                        if b:
                            o["cara"], o["u"] = o["cara"].reverse(), o["u"][::-1]
                    nove.append(o)
            stejne = len(nove) == len(self.osy)
            self.osy = nove
            self._ocisluj()
            pred = len(self.osy)
            self._bez_slepych()
            self._spoj()
            if stejne and pred == len(self.osy):
                break

    def _uzka(self, o):
        if o["hlavni"]:
            return False
        s = np.arange(1, o["cara"].length, 1.5)
        b, v = _bod(o["cara"], s)
        return int((self._sirky(b, v).sum(1) < 4.3).sum()) > 3

    def _bez_slepych(self):
        while True:
            stupen = Counter(u for o in self.osy for u in o["u"])
            zbyde = [o for o in self.osy if not any(stupen[u] == 1 and not self._okraj(u) for u in o["u"]) and o["u"][0] != o["u"][1]]
            if len(zbyde) == len(self.osy):
                return
            self.souhrn["slepých ulic"] += len(self.osy) - len(zbyde)
            self.osy = zbyde

    def _spoj(self):
        """Dvě ulice, mezi kterými není křižovatka, jsou pro auta jedna."""
        while True:
            u_uzlu = {}
            for o in self.osy:
                for u in o["u"]:
                    u_uzlu.setdefault(u, []).append(o)
            for u, d in u_uzlu.items():
                if len(d) != 2 or d[0] is d[1] or self._okraj(u) or d[0]["hlavni"] != d[1]["hlavni"] or d[0]["zona"] != d[1]["zona"] or set(d[0]["u"]) == set(d[1]["u"]):
                    continue
                a, b = (dict(o) for o in d)
                for o, konec in ((a, 1), (b, 0)):
                    if o["u"][konec] != u:
                        o["cara"], o["u"], o["smer"], o["hlasy"] = o["cara"].reverse(), o["u"][::-1], -o["smer"], -o["hlasy"]
                if a["smer"] * b["smer"] < 0:
                    self.rozpory.append((a["nazev"], b["nazev"], [round(v) for v in self.uzly[u]]))
                    continue
                if a["hlasy"] * b["hlasy"] < 0:
                    self.rozpory.append(("značky", a["nazev"], b["nazev"], [round(v) for v in self.uzly[u]]))
                cara = LineString(np.vstack([a["cara"].coords, b["cara"].coords[1:]]))
                nova = a | dict(cara=cara, u=(a["u"][0], b["u"][1]), smer=a["smer"] or b["smer"], hlasy=a["hlasy"] + b["hlasy"], nazev=a["nazev"] or b["nazev"],
                                kostky=a["kostky"] and b["kostky"])
                self.osy = [o for o in self.osy if o is not d[0] and o is not d[1]] + [nova]
                break
            else:
                return

    def _kruhove_objezdy(self):
        """Malý kruh z ulic se značkami C1, nebo zadaný v pilot.json, se objíždí proti směru hodinových ručiček."""
        zadane = [Point(b) for b in self.pilot.smery.get("objezdy", ())]
        for g in shapely.get_parts(shapely.polygonize([o["cara"] for o in self.osy])):
            if not any(g.contains(b) for b in zadane) and (g.area > 2500 or 4 * math.pi * g.area / g.length ** 2 < 0.85
                                                           or not any(z["kod"] == "C1" and g.distance(Point(z["m"])) < 15 for z in self.znacky)):
                continue
            for o in self.osy:
                if g.boundary.buffer(0.3).contains(o["cara"]):
                    s, stred = o["cara"], np.asarray(g.centroid.coords[0])
                    b, v = _bod(s, s.length / 2)
                    if v[0] @ _vpravo(b[0] - stred) > 0:              # po směru hodin
                        o["cara"], o["u"] = s.reverse(), o["u"][::-1]
                    o["smer"], o["objezd"] = 1, True
            self.souhrn["kruhových objezdů"] += 1

    def _delene_silnice(self):
        """Kde se hlavní silnice rozdvojí a jedna polovina je jednosměrná, vede druhá opačným směrem."""
        for u in range(len(self.uzly)):
            vetve = []
            for o in self.osy:
                if o["hlavni"] and u in o["u"]:
                    g = o["cara"] if o["u"][0] == u else o["cara"].reverse()
                    v = np.array(g.interpolate(min(20, g.length)).coords[0]) - np.array(g.coords[0])
                    vetve.append((o, v / np.hypot(*v)))
            for a, va in vetve:
                for b, vb in vetve:
                    if a["smer"] and not b["smer"] and va @ vb > 0.85 and any(va @ vc < -0.75 for _, vc in vetve):
                        ven = a["u"][0] == u                       # jednosměrná polovina vede od rozdvojení pryč
                        if (b["u"][0] == u) == ven:
                            b["cara"], b["u"] = b["cara"].reverse(), b["u"][::-1]
                        b["smer"] = 1
                        self.souhrn["doplněných polovin dělené silnice"] += 1

    def _navaznosti(self):
        """Kam se dá pokračovat z každého směru každé ulice: (ulice, směr) → [(ulice, směr)]. Otáčet se nesmí."""
        smery = [(i, k) for i, o in enumerate(self.osy) for k in ((0,) if o["smer"] == 1 else (0, 1))]
        odjezdy = {}
        for i, k in smery:
            odjezdy.setdefault(self.osy[i]["u"][k], []).append((i, k))
        dal = {}
        for i, k in smery:
            u = self.osy[i]["u"][1 - k]
            dal[i, k] = [VEN] if self._okraj(u) else [x for x in odjezdy.get(u, []) if x[0] != i and abs(self._zatoceni((i, k), x)) < 150]
        dal[VEN] = [(i, k) for i, k in smery if self._okraj(self.osy[i]["u"][k])]
        return dal

    def _cara(self, x):
        g = self.osy[x[0]]["cara"]
        return g if x[1] == 0 else g.reverse()

    def _zatoceni(self, a, b):
        g, h = self._cara(a), self._cara(b)
        da, db = min(9.0, g.length), min(9.0, h.length)
        v = np.array(g.coords[-1]) - np.array(g.interpolate(g.length - da).coords[0])
        w = np.array(h.interpolate(db).coords[0]) - np.array(h.coords[0])
        return _uhel(v, w)

    def _silne_souvisle(self):
        dal = self._navaznosti()
        cisla = {x: i for i, x in enumerate(dal)}
        hrany = np.array([(cisla[a], cisla[b]) for a, kam in dal.items() for b in kam])
        _, s = connected_components(coo_matrix((np.ones(len(hrany)), hrany.T), (len(cisla),) * 2), connection="strong")
        nej = np.bincount(s).argmax()
        return {x for x, i in cisla.items() if s[i] == nej}

    # ------------------------------------------------------------ přechody

    def _mista_prechodu(self):
        """Skutečné přechody a k nim odhadnutá místa bez čar na koncích ulic, kudy se chodí přes vedlejší ulici."""
        self.prechody = []
        chodnik = unary_union([self.povrch.podle_druhu[d] for d in ("chodnik", "chodnik_centrum", "namesti") if d in self.povrch.podle_druhu])
        shapely.prepare(chodnik)
        for b, cesta in [*zip(self.znaceni.prechody, self.znaceni.cesty), *((b, None) for b in self.znaceni.mista_bez_car)]:
            o = min(self.povrch.osy, key=lambda o: o["cara"].distance(Point(b)))
            q, v = _bod(o["cara"], o["cara"].project(Point(b)))
            if cesta is None:
                self.prechody.append(dict(stred=q[0], podel=v[0], sirky=self._sirky(q, v)[0].tolist(), cary=False))
                continue
            od, do = cesta                                         # skutečný přechod nemusí vést přes ulici přesně kolmo
            u = (do - od) / np.hypot(*(do - od))
            if np.array([u[1], -u[0]]) @ v[0] < 0:
                od, do, u = do, od, -u
            self.prechody.append(dict(stred=b, podel=np.array([u[1], -u[0]]), sirky=[float((do - b) @ u), float((b - od) @ u)], cary=True))
        for o in self.osy:
            o["volno"] = [self._volno(o, k) for k in (0, 1)]
            if o.get("objezd") and sum(o["volno"]) > 0.55 * o["cara"].length > 0.55 / 0.45 * NEJKRATSI:      # objezd je u vjezdů široký skoro celý, na delším oblouku ale pruh zůstat musí
                o["volno"] = [v * 0.55 * o["cara"].length / sum(o["volno"]) for v in o["volno"]]
            for konec in (0, 1):
                g, t = o["cara"], o["volno"][konec] + 0.5 + PRECHOD / 2
                if o["hlavni"] or o.get("objezd") or self._okraj(o["u"][konec]) or g.length < 34:
                    continue
                b, v = (x[0] for x in _bod(g, t if konec == 0 else g.length - t))
                w = self._sirky(b, v)[0].tolist()
                if any(np.hypot(*(b - p["stred"])) < 15 for p in self.prechody) or min(w) < 1.5 or sum(w) > o["sirka"] + 3.5 or Point(b).within(self.znaceni.na_mostech):
                    continue
                if all(chodnik.contains(Point(b + _vpravo(v) * z * (q + 0.8))) for z, q in zip((1, -1), w)):
                    self.prechody.append(dict(stred=b, podel=v, sirky=w, cary=False))

    def _volno(self, o, konec, dosah=20.0):
        """Jak daleko od křižovatky má ulice běžnou šířku."""
        g = o["cara"]
        t = np.arange(3.0, min(g.length, dosah), 0.5)
        if len(t):
            bezna = self._sirky(*_bod(g, t if konec == 0 else g.length - t)).sum(1) < o["sirka"] + 1.2
            if bezna.any():
                return float(t[bezna.argmax()])
        return float(min(g.length, 9.0))

    # ------------------------------------------------------------ jízdní pruhy

    def _odsazeni(self, x):
        """Pruhy od pravého: jak daleko vpravo od osy vedou."""
        o = self.osy[x[0]]
        if o["hlavni"]:
            return [2.05, -2.05] if o["smer"] else [2.2]
        return [0.0] if o["smer"] else [1.5]

    def _pruhy(self):
        """Pruhy mezi křižovatkami. Kratší kusy ulic zůstanou součástí křižovatky."""
        self.dal = self._navaznosti()
        self.useky, self.pruhy_ulice, self.vnitrni = [], {}, {}
        krivky = self._krivky_pruhu()
        for x in [x for x in self.dal if x != VEN]:
            o, g = self.osy[x[0]], self._cara(x)
            volno = o["volno"][::-1] if x[1] else o["volno"]
            od, do = (0.0 if self._okraj(o["u"][k]) else max(v + 0.4, 3.0 if o.get("objezd") else 6.0) for k, v in zip(x[1:] + (1 - x[1],), volno))
            skutecny = False
            for p in self.prechody:
                pas = LineString([p["stred"] - _vpravo(p["podel"]) * p["sirky"][1], p["stred"] + _vpravo(p["podel"]) * p["sirky"][0]])
                if g.distance(pas if p["cary"] else Point(p["stred"])) > (0.1 if p["cary"] else 1.0):
                    continue
                t = g.project(g.intersection(pas).centroid if p["cary"] and g.intersects(pas) else Point(p["stred"]))
                skutecny |= p["cary"] and (t < od + 7 or g.length - t < do + 7)
                if od and t < od + 7:
                    od = max(od, t + PRECHOD / 2 + 0.5)
                if do and g.length - t < do + 7:
                    do = max(do, g.length - t + PRED_PRECHODEM)
            s, pruhy = krivky[x]
            cary, puvodni_do = [self._u_stopcary(b, bool(o["smer"])) for b in pruhy], do
            if any(c is not None for c in cary):                      # před skutečnou stopčárou končí pruh, ať je od křižovatky jakkoli daleko
                do = s[-1] - min(c[0] * s[-1] / _delky(b)[-1] for c, b in zip(cary, pruhy) if c is not None)
            if s[-1] - od - do < (KRATKY if skutecny or any(cary) else NEJKRATSI):
                self.vnitrni[x] = pruhy
                continue
            self.pruhy_ulice[x] = []
            for k, b in enumerate(pruhy):
                t = _delky(b)
                m = s[-1] / t[-1]
                konec = cary[k][0] if cary[k] is not None else t[-1] - do / m
                kus = lambda a, z: np.column_stack([np.interp(np.linspace(a, z, 200), t, b[:, i]) for i in (0, 1)])
                za_carou = t[-1] - puvodni_do / m                      # od stopčáry se ještě kousek jede po ulici, až pak se zatáčí
                self.pruhy_ulice[x].append(len(self.useky))
                self.useky.append(dict(body=_prevzorkuj(kus(od / m, konec)), zbytek=kus(konec, za_carou) if za_carou > konec + 3 else None,
                                       spojka=False, ulice=x, pruh=k, dalsi=[], u_cary=cary[k] is not None, hlavni=o["hlavni"], zona=o["zona"] or o["kostky"],
                                       konci=self._okraj(o["u"][1 - x[1]]), zacina=self._okraj(o["u"][x[1]]), nazev=o["nazev"]))

        self._zkrat_u_sebe()

    def _krivky_pruhu(self):
        """Čára každého pruhu od křižovatky ke křižovatce: {směr ulice: (vzdálenosti na ose, [body pruhů])}."""
        krivky, posunute = {}, {}
        for x in [x for x in self.dal if x != VEN]:
            krok = 1.0
            osa = _vyhlad(_prevzorkuj(np.asarray(self._cara(x).coords), krok), 2.5 / krok)
            s, v = _delky(osa), _smery(osa)
            w = self._sirky(osa, v)
            uzsi, uzsi_vlevo = (gaussian_filter1d(minimum_filter1d(np.maximum(w[:, i], 1.0), 5), 2) for i in (0, 1))
            krivky[x] = s, []
            q = np.array([np.minimum(posun, np.maximum(uzsi - AUTO[1] / 2 - 0.22, 0.75 if not self.osy[x[0]]["smer"] else -0.5)) for posun in self._odsazeni(x)])
            if len(q) > 1:                                                # levý pruh se vyhne levému obrubníku, dokud mu pravý nechá místo
                q[1] = np.maximum(q[1], np.minimum(-(uzsi_vlevo - AUTO[1] / 2 - 0.22), q[0] - VEDLE - 0.3))
            krivky[x][1].extend(self._hladky(osa + _vpravo(v) * p[:, None]) for p in q)
            lepsi = self._mezi_cary(x, osa, v, q)
            for k in range(len(q)) if lepsi is not None else ():
                if np.abs(lepsi[k] - q[k]).max() > 0.1:
                    posunute[x, k] = dict(bezne=osa + _vpravo(v) * q[k][:, None], posun=_vpravo(v) * (lepsi[k] - q[k])[:, None], vaha=np.ones(len(osa)))
        # Posunutý pruh nesmí přijít moc blízko k jinému, ani narazit do zaparkovaného auta: tam, kde by to hrozilo, zůstane na běžném místě.
        def mimo_krizovatku(x, b):
            """V křižovatce se čáry pruhů kříží vždycky."""
            volno, cara = self.osy[x[0]]["volno"][::-1 if x[1] else 1], LineString(b)
            return substring(cara, min(volno[0], cara.length / 2 - 0.5), max(cara.length - volno[1], cara.length / 2 + 0.5))

        def vrat(p, vadna):
            """Kolem vadných bodů pruh neposune, deset metrů od nich už zase naplno."""
            dal = np.abs(np.arange(len(vadna))[:, None] - np.nonzero(vadna)[0][None]).min(1)
            p["vaha"] = np.minimum(p["vaha"], vozovky._hladce((dal - 3) / 10))
            p["cara"] = self._hladky(p["bezne"] + p["posun"] * p["vaha"][:, None])

        cary = {(x, k): mimo_krizovatku(x, b) for x, (_, pruhy) in krivky.items() for k, b in enumerate(pruhy)}
        auta = shapely.union_all([o.buffer(AUTO[1] / 2 + 0.15) for o in self.vybaveni.obrysy])
        shapely.prepare(auta)
        for p in posunute.values():
            p["cara"] = self._hladky(p["bezne"] + p["posun"])
            for _ in range(3):
                vadna = shapely.contains_xy(auta, *(p["bezne"] + p["posun"] * p["vaha"][:, None]).T) & (p["vaha"] > 0)
                if not vadna.any():
                    break
                vrat(p, vadna)
        platne = lambda p: np.abs(p["posun"] * p["vaha"][:, None]).max() > 0.1
        for _ in range(12):
            ted = [(kde, mimo_krizovatku(kde[0], posunute[kde]["cara"]) if kde in posunute and platne(posunute[kde]) else c) for kde, c in cary.items()]
            strom, vadne = shapely.STRtree([c for _, c in ted]), {}
            for i, (kde, c) in enumerate(ted):
                if kde in posunute and platne(posunute[kde]):
                    p = posunute[kde]
                    body = shapely.points(p["bezne"] + p["posun"] * p["vaha"][:, None])
                    for j in strom.query(c, predicate="dwithin", distance=VEDLE + 0.1):
                        if j != i and cary[kde].distance(cary[ted[j][0]]) > c.distance(ted[j][1]) + 0.01:
                            for okoli in (VEDLE + 0.1, VEDLE + 1.0, VEDLE + 3.0):          # uhne ta část, která je ještě posunutá
                                blizko = shapely.dwithin(body, ted[j][1], okoli) & shapely.dwithin(body, c, 0.6) & (p["vaha"] > 0)
                                if blizko.any():
                                    vadne[kde] = vadne.get(kde, False) | blizko
                                    break
            if not vadne:
                break
            for kde, vadna in vadne.items():
                vrat(posunute[kde], vadna)
        else:
            for kde in vadne:                                            # nepovedlo se najít místo pro oba: zůstane běžné
                posunute[kde]["vaha"][:] = 0
        for (x, k), p in posunute.items():
            if platne(p):
                krivky[x][1][k] = p["cara"]
        zbylo = {kde: p["posun"] * (1 - p["vaha"][:, None]) for kde, p in posunute.items()}
        self.souhrn["pruhů posunutých mezi čáry"] = sum(platne(p) for p in posunute.values())
        self.souhrn["pruhů, které posunout nešlo"] = sum(not platne(p) for p in posunute.values())
        self.souhrn["pruhů posunutých jen zčásti"] = sum(platne(p) and np.abs(zbylo[kde]).max() > 0.3 for kde, p in posunute.items())
        self.neposunute = [(self.osy[x[0]]["nazev"], np.round(posunute[x, k]["bezne"][int(np.abs(d).max(1).argmax())]).tolist(), "vůbec" if not platne(posunute[x, k]) else "zčásti")
                           for (x, k), d in zbylo.items() if np.abs(d).max() > 0.3 or not platne(posunute[x, k])]
        return krivky

    def _mezi_cary(self, x, osa, v, q):
        """Kudy vést pruhy jedné ulice, aby auta nejezdila po skutečných podélných čarách: odsazení od osy, nebo None, když to potřeba není.

        `q`: běžná odsazení (pruh, bod osy). Hledá se cesta mřížkou, která jede co nejméně po čarách, nepřejíždí je zbytečně a drží se běžného místa.
        Osa dělené silnice může v datech vést mezi jízdními pásy, třeba po tramvajovém tělese. Pruh se pak najde na skutečném pásu.
        """
        kolmo, o, n = _vpravo(v), self.osy[x[0]], len(osa)
        bezne = osa[None] + kolmo[None] * q[..., None]
        vedle = np.zeros(n, bool)
        if o["hlavni"]:
            prokazana = self.povrch.prokazana.difference(self.tramvaje)
            vedle = ~shapely.contains_xy(prokazana, *bezne[0].T) & shapely.dwithin(prokazana, shapely.points(bezne[0]), DALEKO)
        dosah = DALEKO + 3.0 if vedle.sum() > 20 else 5.5
        mriz = np.arange(-dosah, dosah + 0.01, MRIZ)
        pricky = shapely.linestrings(np.stack([osa - kolmo * (dosah + 1.5), osa + kolmo * (dosah + 1.5)], 1))
        cary = shapely.STRtree(self.znaceni.mezi_pruhy)
        i, j = cary.query(pricky, predicate="intersects")
        if not len(i):
            return None
        kde = ((shapely.get_coordinates(shapely.centroid(shapely.intersection(pricky[i], cary.geometries[j]))) - osa[i]) * kolmo[i]).sum(1)
        od_cary = np.full((n, len(mriz)), 9.0)
        for a, k in zip(i, kde):
            od_cary[a] = np.minimum(od_cary[a], np.abs(mriz - k))
        body = osa[:, None] + kolmo[:, None] * mriz[None, :, None]
        kraj = self._od_kraje(body)
        misto = 1.2 * np.clip(1 - od_cary / OD_CARY, 0, None) + 4.0 * np.clip(OD_KRAJE - kraj, 0, 2)
        if vedle.any():
            misto += 0.5 * (vedle[:, None] & ~shapely.contains_xy(prokazana, *body.reshape(-1, 2).T).reshape(body.shape[:2]))
        ceny = [misto + 0.02 * np.abs(mriz[None] - p[:, None]) for p in q]
        if not o["smer"]:                                                 # protijedoucí mají svou polovinu
            ceny[0] = ceny[0] + 50.0 * (mriz[None] < np.minimum(q[0], VEDLE / 2 + 0.1)[:, None] - 1e-6)
        if len(ceny) == 1:
            stav = lambda m: ceny[0][m]
        else:                                                             # pravý pruh a vlevo od něj levý
            zakaz = 50.0 * (mriz[:, None] - mriz[None] < VEDLE + 0.25)
            stav = lambda m: ceny[0][m][:, None] + ceny[1][m][None] + zakaz
        posuny = [(d,) for d in (0, 1, -1)] if len(ceny) == 1 else [(d, e) for d in (0, 1, -1) for e in (0, 1, -1)]
        soucet, odkud = stav(0), []
        for m in range(1, n):
            moznosti = []
            for p in posuny:                                              # na metr délky se uhne nejvýš o jedno políčko
                c = soucet
                for rozmer, d in enumerate(p):
                    c = np.roll(c, d, rozmer)
                    if d:
                        c = c.copy()
                        c[(slice(None),) * rozmer + ((0 if d > 0 else -1),)] = 1e6
                moznosti.append(c + 0.12 * sum(map(abs, p)))
            moznosti = np.stack(moznosti)
            nej = moznosti.argmin(0)
            odkud.append(nej)
            soucet = np.take_along_axis(moznosti, nej[None], 0)[0] + stav(m)
        kde = [np.array(np.unravel_index(soucet.argmin(), soucet.shape))]
        for nej in odkud[::-1]:
            kde.append(kde[-1] - np.array(posuny[nej[tuple(kde[-1])]]))
        cil = mriz[np.array(kde[::-1])].T
        d = gaussian_filter1d(cil - q, 2.5, axis=1, mode="nearest")
        return q + d if np.abs(d).max() > 0.2 else None

    def _u_stopcary(self, b, jednosmerka, dosah=45.0):
        """Kde má pruh s body b skončit, aby auto zastavilo před stopčárou: (vzdálenost od začátku, číslo stopčáry) nebo None."""
        cara, delka, nej = LineString(b[:, :2]), _delky(b)[-1], None
        for n, s in enumerate(self.znaceni.stopcary):
            a, c = np.array(s["cara"].coords[0]), np.array(s["cara"].coords[-1])
            u = (c - a) / np.hypot(*(c - a))
            for q in shapely.get_parts(cara.intersection(LineString([a - u, c + u]))):       # pruh nemusí vést přesně přes ni
                if q.is_empty:
                    continue
                p = cara.project(q.centroid)
                v = _bod(cara, p)[1][0]
                if delka - p < dosah and p > KRATKY and (v @ s["smer"] > 0.7 or jednosmerka and v @ s["smer"] < -0.7) and (nej is None or p > nej[0]):
                    nej = p, n
                    if v @ s["smer"] < 0:                             # že je ulice jednosměrná, prozradily až značky
                        s["smer"] = -s["smer"]
        return (nej[0] - PRED_CAROU, nej[1]) if nej else None

    def _u_sebe(self):
        """Dvojice pruhů, na kterých by se dvě auta nevešla vedle sebe."""
        pruhy = [i for i, p in enumerate(self.useky) if not p["spojka"]]
        cary = [LineString(self.useky[i]["body"][:, :2]) for i in pruhy]
        return [(pruhy[a], pruhy[b]) for a, b in shapely.STRtree(cary).query(cary, predicate="dwithin", distance=VEDLE).T if a < b and not self._nad_sebou(cary[a], cary[b])]

    def _zkrat_u_sebe(self):
        """Kde se ulice sbíhají v ostrém úhlu, skončí jeden pruh dřív a zbytek cesty patří ke křižovatce."""
        for _ in range(12):
            dvojice = self._u_sebe()
            for i, j in dvojice:
                moznosti = []
                for a, b in ((i, j), (j, i)):
                    p, druhy = self.useky[a], LineString(self.useky[b]["body"])
                    blizko = np.nonzero(shapely.distance(druhy, shapely.points(p["body"])) < VEDLE + 0.1)[0]
                    if len(blizko):
                        od_konce, od_zacatku, n = len(p["body"]) - blizko[0], blizko[-1] + 1, len(p["body"])
                        for kolik, novy in ((od_konce, slice(0, n - od_konce)), (od_zacatku, slice(od_zacatku, n))):
                            moznosti.append((kolik * (2 if p["hlavni"] else 1) + (1000 if (n - kolik) * KROK < 9 else 0), a, novy))
                if moznosti:
                    cena, a, novy = min(moznosti, key=lambda x: x[0])
                    if cena < 1000:
                        self.useky[a]["body"] = self.useky[a]["body"][novy]
            if not dvojice:
                break

    def _hladky(self, b):
        """Zakulatí pruh jen tolik, aby zatáčka šla projet a auto přitom nevyjelo na chodník."""
        nej = None
        for sigma in (0, 1.5, 3.0, 4.5, 6.0):
            c = _vyhlad(_prevzorkuj(b, 1.0), sigma) if sigma else b
            cena = self._presah(c) * 6 + max(0, 6 - _nejmensi_polomer(_prevzorkuj(c))) + 0.05 * sigma
            if nej is None or cena < nej[0]:
                nej = cena, c
        return nej[1]

    # ------------------------------------------------------------ průjezdy křižovatkami

    def _cesty(self, x):
        """Všechny průjezdy křižovatkou z ulice x: seznamy [x, krátké kusy..., cílová ulice]."""
        hotove, fronta = [], [[x]]
        while fronta:
            c = fronta.pop()
            for y in self.dal[c[-1]]:
                if y == VEN or any(y[0] == z[0] for z in c):
                    continue
                (fronta if y in self.vnitrni else hotove).append(c + [y])
        nej = {}
        for c in hotove:                                         # ke stejnému cíli jen nejkratší cesta
            d = sum(self._cara(y).length for y in c[1:-1])
            if c[-1] not in nej or d < nej[c[-1]][0]:
                nej[c[-1]] = d, c
        return [c for _, c in nej.values()]

    def _zakazane_odboceni(self, x):
        """Značky „přikázaný směr“ a „zákaz odbočování“ u konce ulice: které směry zbývají."""
        smi = {"vpravo", "rovne", "vlevo"}
        g = self._cara(x)
        v = _bod(g, max(g.length - 6, 0))[1][0]
        for z in self.znacky:
            co = {"C2a": {"rovne"}, "C2b": {"vpravo"}, "C2c": {"vlevo"}, "C2d": {"rovne", "vpravo"}, "C2e": {"rovne", "vlevo"}, "C2f": {"vpravo", "vlevo"},
                  "B24a": {"rovne", "vlevo"}, "B24b": {"rovne", "vpravo"}}.get(z["kod"])
            if co and g.distance(Point(z["m"])) < 9 and g.length - g.project(Point(z["m"])) < 28 and -z["celem"] @ v > 0.75 and (z["m"] - np.array(g.interpolate(g.project(Point(z["m"]))).coords[0])) @ _vpravo(v) > -1:
                smi &= co
        return smi

    def _krizovatky(self):
        """Postaví průjezdy. Pruh, přes jehož konec vede cizí průjezd, zkrátí a zkusí to znovu."""
        self.hotove_krivky = {}
        for _ in range(8):
            self.useky = [p | dict(dalsi=[]) for p in self.useky if not p["spojka"]]
            for k in ("zakázaných odbočení", "příliš ostrých odbočení"):
                self.souhrn[k] = 0
            self._postav_prujezdy()
            zkraceno = False
            for i, j in self._pres_cizi_pruh():
                p = self.useky[j]
                blizko = np.nonzero(shapely.distance(LineString(self.useky[i]["body"]), shapely.points(p["body"])) < VEDLE + 0.1)[0]
                if len(blizko):
                    n = len(p["body"])
                    od_konce, od_zacatku = n - blizko[0], blizko[-1] + 1
                    if (n - min(od_konce, od_zacatku)) * KROK > 9 and min(od_konce, od_zacatku) * KROK < 45:
                        p["body"] = p["body"][:n - od_konce] if od_konce <= od_zacatku else p["body"][od_zacatku:]
                        zkraceno = True
            for j in self._pres_zacatek():
                if (len(self.useky[j]["body"]) - 1) * KROK > 9:
                    self.useky[j]["body"] = self.useky[j]["body"][1:]
                    zkraceno = True
            if not zkraceno:
                break
        # Pruh, ze kterého není kam jet, by auta zablokoval.
        self.slepe = [i for i, p in enumerate(self.useky) if not p["spojka"] and not p["dalsi"] and not p["konci"]]

    def _pres_cizi_pruh(self):
        cary = [LineString(p["body"][:, :2]) for p in self.useky]
        strom = shapely.STRtree(cary)
        dvojice = []
        for i, p in enumerate(self.useky):
            if p["spojka"]:
                z, do = self.useky[p["zdroj"]], self.useky[p["dalsi"][0]]
                vedle = [k for x in (z, do) for k in self.pruhy_ulice[x["ulice"]]]
                dvojice += [(i, int(j)) for j in strom.query(cary[i], predicate="dwithin", distance=VEDLE - 0.15) if not self.useky[j]["spojka"] and j not in vedle and not self._nad_sebou(cary[i], cary[j])]
        return dvojice

    def _pres_zacatek(self):
        """Pruhy, na jejichž začátku by stojící auto překáželo průjezdu do vedlejšího pruhu."""
        zacatky = {j: obrysy(p["body"][:2])[0] for j, p in enumerate(self.useky) if not p["spojka"]}
        cisla, strom = list(zacatky), shapely.STRtree(list(zacatky.values()))
        ven = set()
        for p in self.useky:
            if not p["spojka"]:
                continue
            tvary = obrysy(p["body"])
            for i, n in zip(*strom.query(tvary, predicate="intersects")):
                j = cisla[n]
                if j not in (p["zdroj"], p["dalsi"][0]) and tvary[i].intersection(zacatky[j]).area > 0.02 and not self._nad_sebou(LineString(p["body"][:, :2]), LineString(self.useky[j]["body"][:, :2])):
                    ven.add(j)
        return ven

    def _postav_prujezdy(self):
        for x, pruhy in list(self.pruhy_ulice.items()):
            cesty = [(c, sum(self._zatoceni(a, b) for a, b in zip(c[:-1], c[1:]))) for c in self._cesty(x)]
            cesty = [(c, u) for c, u in cesty if abs(u) < 158]
            if not cesty:
                continue
            smi = self._zakazane_odboceni(x)
            nazev = lambda u: "rovne" if abs(u) < 32 else "vpravo" if u > 0 else "vlevo"
            povolene = [(c, u) for c, u in cesty if nazev(u) in smi]
            if povolene:
                self.souhrn["zakázaných odbočení"] += len(cesty) - len(povolene)
                cesty = povolene
            uhly = [u for _, u in cesty]
            for k, i in enumerate(pruhy):                         # k = 0 je pravý pruh
                for c, u in cesty:
                    cil = self.pruhy_ulice[c[-1]]
                    if len(pruhy) == 2 and len(cesty) > 1:
                        if (nazev(u) == "vpravo" and k == 1 and u > min(uhly) + 20) or (nazev(u) == "vlevo" and k == 0 and u < max(uhly) - 20):
                            continue
                    kam = cil[0] if len(cil) == 1 else cil[k] if len(pruhy) == 2 else cil[0 if u > -32 else 1]
                    self._spojka(i, kam, c, u, k)
        self._bez_ostrych()

    def _bez_ostrych(self, polomer=3.4, uhel=118):
        """Vynechá odbočení, která by auto neprojelo plynule nebo bez najetí na obrubník, pokud se dá jet i jinudy."""
        do = Counter(p["dalsi"][0] for p in self.useky if p["spojka"])
        pryc = set()
        for i, p in sorted(((i, p) for i, p in enumerate(self.useky) if p["spojka"]), key=lambda x: x[1]["polomer"]):
            zdroj = self.useky[p["zdroj"]]
            if (p["polomer"] < polomer or abs(p["uhel"]) > uhel or p["venku"] > NAJEDE) and len(zdroj["dalsi"]) > 1 and do[p["dalsi"][0]] > 1:
                pryc.add(i)
                zdroj["dalsi"].remove(i)
                do[p["dalsi"][0]] -= 1
        nova = {i: n for n, i in enumerate(i for i in range(len(self.useky)) if i not in pryc)}
        self.useky = [p for i, p in enumerate(self.useky) if i not in pryc]
        for p in self.useky:
            p["dalsi"] = [nova[i] for i in p["dalsi"]]
            if p["spojka"]:
                p["zdroj"] = nova[p["zdroj"]]
        self.souhrn["příliš ostrých odbočení"] = len(pryc)

    def _spojka(self, i, j, cesta, uhel, k):
        a, b, zbytek = self.useky[i]["body"], self.useky[j]["body"], self.useky[i].get("zbytek")
        pred = [] if zbytek is None else [_prevzorkuj(np.vstack([a[-1:], zbytek[1:]]))]
        p0, p1, v0, v1 = (a if zbytek is None else zbytek)[-1], b[0], _smery(a if zbytek is None else zbytek)[-1], _smery(b)[0]
        stredy = []
        for y in cesta[1:-1]:
            pruhy = self.vnitrni[y]
            c = pruhy[min(k, len(pruhy) - 1)]
            m = len(c) // 2
            stredy.append((c[m], _smery(c)[m]))
        klic = (*p0, *p1, i, j)
        nej = self.hotove_krivky.get(klic)
        for ha, hb in () if nej else ((x, y) for x in (0.38, 0.5, 0.62, 0.3, 0.75) for y in (0.38, 0.5, 0.62, 0.3, 0.75)):
            body = [(p0, v0)] + stredy + [(p1, v1)]
            c = np.vstack([_krivka(p, v, q, w, ha, hb)[(0 if n == 0 else 1):] for n, ((p, v), (q, w)) in enumerate(zip(body[:-1], body[1:]))])
            if stredy:
                c = _vyhlad(_prevzorkuj(c, 0.5), 4)
            c = _prevzorkuj(np.vstack([*(q[:-1] for q in pred), c]))
            venku = self._presah(c)
            r = _nejmensi_polomer(c) if len(c) > 2 else 99
            cena = venku * 6 + max(0, 5.5 - r) * 1.2 + 0.01 * _delky(c)[-1]
            if nej is None or cena < nej[0]:
                nej = cena, c, venku, r
        self.hotove_krivky[klic] = nej
        _, c, venku, r = nej
        self.useky[i]["dalsi"].append(len(self.useky))
        self.useky.append(dict(body=c, spojka=True, zdroj=i, dalsi=[j], uhel=uhel, venku=venku, polomer=r, hlavni=self.useky[i]["hlavni"] and self.useky[j]["hlavni"], zona=False,
                               konci=False, zacina=False, cesta=cesta, nazev=self.useky[j]["nazev"]))

    # ------------------------------------------------------------ přednosti

    def _prednosti(self):
        """Které průjezdy se kříží a kdo komu dává přednost."""
        for p in self.useky:
            p["kolize"] = []
            if not p["spojka"]:
                p["hodnost"] = 2 if p["hlavni"] else 1
        for z in self.znacky:                                     # P4 a P6: dej přednost, P2 a P3 jen potvrzují hlavní
            if z["kod"] not in ("P4", "P6", "P2"):
                continue
            nej = None
            for i, p in enumerate(self.useky):
                if p["spojka"] or p["konci"]:
                    continue
                b, v = p["body"][-1], _smery(p["body"])[-1]
                d = np.hypot(*(b - z["m"]))
                if d < 22 and -z["celem"] @ v > 0.7 and (z["m"] - b) @ _vpravo(v) > -3 and (nej is None or d < nej[0]):
                    nej = d, p["ulice"]
            if nej:
                for i in self.pruhy_ulice[nej[1]]:
                    self.useky[i]["hodnost"] = 0 if z["kod"] in ("P4", "P6") else max(self.useky[i]["hodnost"], 2)
                self.souhrn["značek přednosti"] += 1
        for i, p in enumerate(self.useky):
            if not p["spojka"] and self.osy[p["ulice"][0]].get("objezd"):
                p["hodnost"] = 3
        spojky = [i for i, p in enumerate(self.useky) if p["spojka"]]
        jemne = {i: _prevzorkuj(self.useky[i]["body"], 0.5) for i in spojky}
        stromy = {i: cKDTree(b) for i, b in jemne.items()}
        for i in spojky:                                          # dokud se dráhy ze stejného pruhu nerozejdou, jedou auta za sebou
            sousedni = [j for j in self.useky[self.useky[i]["zdroj"]]["dalsi"] if j != i]
            blizko = [np.nonzero(stromy[j].query(jemne[i])[0] < ROZESTUP)[0] for j in sousedni]
            self.useky[i]["rozchod"] = max([0.0] + [float(x[-1]) * 0.5 for x in blizko if len(x)])
        tvary = {i: obrysy(b) for i, b in jemne.items()}
        zabere = {i: unary_union(t) for i, t in tvary.items()}      # co auto cestou přejede i s předkem a zadkem
        obaly = shapely.STRtree([LineString(jemne[i]).buffer(ROZESTUP / 2 + 0.6) for i in spojky])
        for m, i in enumerate(spojky):
            for n in obaly.query(obaly.geometries[m], predicate="intersects"):
                j = spojky[n]
                a, b = self.useky[i], self.useky[j]
                if i == j or a["zdroj"] == b["zdroj"]:            # ze stejného pruhu jedou za sebou
                    continue
                d, _ = stromy[i].query(jemne[j])                  # kde na trase j je to blízko trasy i
                blizko = np.nonzero((d < ROZESTUP) | (shapely.area(shapely.intersection(tvary[j], zabere[i])) > 0.02))[0]
                if not len(blizko) or self._nad_sebou(LineString(a["body"][:, :2]), LineString(b["body"][:, :2])):
                    continue
                spolecny_cil = a["dalsi"] == b["dalsi"]
                od, do = blizko[0] * 0.5, (len(jemne[j]) * 0.5 + 99 if spolecny_cil else blizko[-1] * 0.5 + 0.5)
                if not spolecny_cil and blizko[-1] >= len(jemne[j]) - 2:      # překáží i těsně za koncem průjezdu, dokud neodjede celé
                    do = math.floor(LineString(b["body"][:, :2]).length * 10) / 10
                a["kolize"].append((j, round(od, 1), round(do, 1), self._dava_prednost(i, j)))

    def _dava_prednost(self, i, j):
        """Musí auto na průjezdu i pustit auto na průjezdu j?"""
        a, b = self.useky[i], self.useky[j]
        ha, hb = (self.useky[p["zdroj"]]["hodnost"] for p in (a, b))
        if ha != hb and not all("semafor" in self.useky[p["zdroj"]] for p in (a, b)):
            return ha < hb
        va, vb = (_smery(self.useky[p["zdroj"]]["body"])[-1] for p in (a, b))
        if va @ vb < -0.6:                                        # protijedoucí: kdo odbočuje vlevo, čeká
            return a["uhel"] < b["uhel"] - 20
        if va @ vb > 0.75:                                        # souběžné pruhy: levý pouští pravý
            return self.useky[a["zdroj"]]["pruh"] > self.useky[b["zdroj"]]["pruh"]
        return bool(vb @ _vpravo(va) < 0)                         # přijíždí zprava

    # ------------------------------------------------------------ semafory

    def _semafory(self):
        """Najde řízené křižovatky a rozdělí jim zelenou.

        `krizovatky`: [dict(nazev, spojky, pruhy, stred, faze, cyklus)], `skupiny`: [dict(krizovatka, chodci, cyklus, zacatek, zelena)].
        Pruh i přechod si pamatuje číslo své skupiny světel jako `semafor`.
        """
        self.krizovatky, self.skupiny = [], []
        n = len(self.useky)
        hrany = [(i, k[0]) for i, p in enumerate(self.useky) for k in p["kolize"]] + [(i, j) for i, p in enumerate(self.useky) if not p["spojka"] for j in p["dalsi"]]
        _, celek = connected_components(coo_matrix((np.ones(len(hrany)), np.array(hrany).T), (n, n)), directed=False)
        cary = shapely.STRtree([LineString(p["body"][:, :2]) for p in self.useky])
        hlasy, data = {}, _body(self.pilot, SMYCKY)
        for b, nazev in zip(data[0], data[1]["KRIZOVATKA"]):      # smyčka patří ke křižovatce, ke které vede její pruh
            i = int(cary.query_nearest(Point(b))[0])
            if cary.geometries[i].distance(Point(b)) < 9:
                cil = i if self.useky[i]["spojka"] else next(iter(self.useky[i]["dalsi"]), None)
                hlasy.setdefault(str(nazev), Counter())[None if cil is None else int(celek[cil])] += 1
        self.smycek = len(data[0])
        for nazev, h in sorted(hlasy.items()):
            c, kolik = h.most_common(1)[0]
            if c is None or kolik < 2 or any(k["celek"] == c for k in self.krizovatky):
                self.souhrn["řadičů mimo mapu"] += 1
                continue
            spojky = [i for i, p in enumerate(self.useky) if p["spojka"] and celek[i] == c]
            stred = np.mean([self.useky[i]["body"][len(self.useky[i]["body"]) // 2, :2] for i in spojky], 0)
            self.krizovatky.append(dict(nazev=nazev, celek=c, spojky=spojky, pruhy=sorted({self.useky[i]["zdroj"] for i in spojky}), stred=stred))
        for k in self.krizovatky:
            self._rozdel_zelenou(k)
        for i, p in enumerate(self.useky):                        # značky přednosti platí, jen když semafor nesvítí
            p["kolize"] = [(j, od, do, self._dava_prednost(i, j)) for j, od, do, _ in p["kolize"]]

    def _spolu(self, a, b):
        """Můžou mít dva pruhy zelenou zároveň? Ano, když se nekříží, vedou souběžně nebo když jeden odbočuje a dá protijedoucímu přednost."""
        va, vb = (_smery(self.useky[i]["body"])[-1] for i in (a, b))
        for i in self.useky[a]["dalsi"]:
            for j, *_ in self.useky[i]["kolize"]:
                if self.useky[j]["zdroj"] != b or va @ vb > 0.75:
                    continue
                if va @ vb > -0.6 or max(abs(self.useky[k]["uhel"]) for k in (i, j)) < ODBOCUJE:
                    return False
        return True

    def _rozdel_zelenou(self, k):
        """Rozdělí příjezdy do co nejmenšího počtu fází a k nim přidá přechody."""
        prijezdy = {}
        for i in k["pruhy"]:
            prijezdy.setdefault(self.useky[i]["ulice"], []).append(i)
        prijezdy = list(prijezdy.values())
        smi = [[all(self._spolu(x, y) and self._spolu(y, x) for x in a for y in b) for b in prijezdy] for a in prijezdy]

        def rozdeleni(zbyva):                                     # všechny způsoby, jak příjezdy rozdělit do skupin, které se snesou
            if not zbyva:
                yield []
                return
            a, dal = zbyva[0], zbyva[1:]
            for maska in range(2 ** len(dal)):
                s = [a] + [x for m, x in enumerate(dal) if maska >> m & 1]
                if all(smi[x][y] for x in s for y in s):
                    for d in rozdeleni([x for x in dal if x not in s]):
                        yield [s] + d

        faze = min(rozdeleni(list(range(len(prijezdy)))), key=len)
        uhel = lambda i: math.atan2(*(self.useky[i]["body"][-1, :2] - k["stred"])[::-1])
        faze = [[i for a in f for i in prijezdy[a]] for f in sorted(faze, key=lambda f: uhel(prijezdy[f[0]][0]))]        # zelená jde kolem dokola

        prechody = {}                                             # přechod → ve kterých fázích po něm auta jen odbočují
        for i in k["spojky"]:
            p = self.useky[i]
            for n, s in p["prechody"]:
                bezpecne = abs(p["uhel"]) >= ODBOCUJE and s > p["delka"] / 2
                prechody.setdefault(n, set(range(len(faze))))
                if not bezpecne:
                    prechody[n] -= {f for f, pruhy in enumerate(faze) if p["zdroj"] in pruhy}
        vyklizeni = {n: (sum(self.prechody[n]["sirky"]) + 2.0) / CHUZE + 1.0 for n in prechody}
        delky = [NEJKRATSI_ZELENA if len(faze) > 3 else ZELENA] * len(faze)
        if any(not f for f in prechody.values()):                 # přes tuhle silnici se jinak nedostanou: fáze jen pro chodce
            faze.append([])
            delky.append(1.0)
            for f in prechody.values():
                f.add(len(faze) - 1)
        rady = {n: max((_rada(f, start, len(faze)) for start in f), key=len) for n, f in prechody.items()}
        mezi = ORANZOVA + VYKLIZENI
        for n, rada in rady.items():                              # zelená pro chodce i s jejich odchodem se musí do fází vejít
            chybi = NEJKRATSI_PRO_LIDI + vyklizeni[n] - sum(delky[f] + mezi for f in rada)
            if chybi > 0:
                delky[rada[0]] += math.ceil(chybi)
        zacatky = np.concatenate([[0], np.cumsum(np.array(delky) + mezi)])
        k["cyklus"], k["faze"], k["zacatky"], k["delky"] = float(zacatky[-1]), faze, zacatky[:-1].tolist(), delky
        posun = 7.0 * len(self.krizovatky) - 7.0 * self.krizovatky.index(k)      # ať se všechny křižovatky nepřepínají naráz
        for f, pruhy in enumerate(faze):
            if pruhy:
                for i in pruhy:
                    self.useky[i]["semafor"] = len(self.skupiny)
                self.skupiny.append(dict(krizovatka=k["nazev"], chodci=False, cyklus=k["cyklus"], zacatek=(zacatky[f] + posun) % k["cyklus"], zelena=float(delky[f])))
        for n, rada in sorted(rady.items()):
            self.prechody[n]["semafor"] = len(self.skupiny)
            zelena = sum(delky[f] + mezi for f in rada) - vyklizeni[n] if len(rada) < len(faze) else k["cyklus"]
            self.skupiny.append(dict(krizovatka=k["nazev"], chodci=True, cyklus=k["cyklus"], zacatek=(zacatky[rada[0]] + posun) % k["cyklus"], zelena=round(float(zelena), 1)))
        k["prechody"] = sorted(rady)

    @staticmethod
    def svetlo(s, cas):
        """Co skupina světel ukazuje: 1 červená, 2 červená s oranžovou, 3 zelená, 4 oranžová. Stejně to počítá provoz/logika.py."""
        t = (cas - s["zacatek"]) % s["cyklus"]
        if t < s["zelena"]:
            return 3
        if s["chodci"]:
            return 1
        return 4 if t < s["zelena"] + ORANZOVA else 2 if t > s["cyklus"] - 1 else 1

    # ------------------------------------------------------------ rychlosti a výšky

    def _rychlosti(self):
        for p in self.useky:
            b = p["body"]
            v = _smery(b)
            p["body"] = np.column_stack([b, self._vysky(b, v)])
            s = _delky(b)
            p["delka"] = float(s[-1])
            strop = RYCHLOST["krizovatka" if p["spojka"] and abs(p["uhel"]) > 25 else "hlavni" if p["hlavni"] else "zona" if p["zona"] else "ulice"]
            zmena = np.radians(np.abs([_uhel(v[max(i - 1, 0)], v[min(i + 1, len(v) - 1)]) for i in range(len(v))]))
            delka = np.array([s[min(i + 1, len(s) - 1)] - s[max(i - 1, 0)] for i in range(len(s))])
            p["rychlost"] = np.minimum(strop, np.sqrt(DO_STRANY * delka / np.maximum(zmena, 1e-4)))
        for _ in range(3):                                        # před pomalým místem musí auto stihnout zabrzdit
            for p in self.useky:
                r, krok = p["rychlost"], p["delka"] / (len(p["body"]) - 1)
                if p["spojka"]:
                    r[-1] = min(r[-1], self.useky[p["dalsi"][0]]["rychlost"][0])
                for i in range(len(r) - 2, -1, -1):
                    r[i] = min(r[i], math.sqrt(r[i + 1] ** 2 + 2 * BRZDENI * krok))

    def _okraj_mostu(self, utm, zeme):
        """Výška mostku i tam, kde pod silnicí vyčnívá ze své desky: zem je pod ním schválně níž. Jinde NaN."""
        v = np.full(len(utm), np.nan)
        bod = shapely.points(utm)
        for most in self.mosty:
            if shapely.dwithin(most.deska, bod, 6.0).any():
                v = np.fmax(v, vozovky.vyska_mostovky(most.objekty, *utm.T) - self.pilot.vyska_pocatku_m)
        return np.where(np.abs(v - zeme) < 0.6, v, np.nan)

    def _prechody_na_pruzich(self):
        for p in self.useky:
            p["prechody"] = []
        cary = shapely.STRtree([LineString(p["body"][:, :2]) for p in self.useky])
        for n, q in enumerate(self.prechody):
            v = _vpravo(q["podel"])
            q["od"], q["do"] = q["stred"] - v * q["sirky"][1], q["stred"] + v * q["sirky"][0]
            pas = LineString([q["od"], q["do"]])
            for i in cary.query(pas, predicate="intersects"):
                b = shapely.get_parts(cary.geometries[i].intersection(pas))[0]
                self.useky[i]["prechody"].append((n, round(float(cary.geometries[i].project(b)), 2)))
        for p in self.useky:
            p["prechody"].sort(key=lambda x: x[1])

    # ------------------------------------------------------------ kontrola

    def stopcary(self):
        """Jak auta zastavují u skutečných stopčar: [(číslo stopčáry, pruh, kolik metrů před ní stojí předek auta)], záporně za ní."""
        vysledek = []
        for i, p in enumerate(self.useky):
            if p["spojka"] or p["konci"]:
                continue
            b, v = p["body"][-1, :2], _smery(p["body"])[-1]
            for n, s in enumerate(self.znaceni.stopcary):
                a, c = np.array(s["cara"].coords[0]), np.array(s["cara"].coords[-1])
                u, kolmo = (c - a) / np.hypot(*(c - a)), s["smer"]
                dal = (a - b) @ np.array([-u[1], u[0]]) / (v @ np.array([-u[1], u[0]]))      # kolik zbývá od konce pruhu k čáře
                stranou = (b + v * dal - a) @ u
                if v @ kolmo > 0.7 and -1.2 < stranou < np.hypot(*(c - a)) + 1.2 and -25 < dal < 25:
                    vysledek.append((n, i, float(dal - STOPCARA / 2 + 0.1 + p.get("stop", 0.0))))
        return vysledek

    def _spatne_stopcary(self):
        """Stopčáry, přes které vede jízdní pruh nebo průjezd ve směru jízdy, a přitom u nich auto nestojí tam, kde má."""
        dobre = {n for n, _, d in self.stopcary() if 0 < d < 1.5}
        vede = set()
        for p in self.useky:
            cara = LineString(p["body"][:, :2])
            for n, s in enumerate(self.znaceni.stopcary):
                q = cara.intersection(s["cara"])
                if not q.is_empty and _bod(cara, cara.project(q.centroid))[1][0] @ s["smer"] > 0.7:
                    vede.add(n)
        return len(vede - dobre) + sum(not 0 < d < 1.5 for n, _, d in self.stopcary() if n in dobre)

    def _proti_sipkam(self):
        """Šipky na vozovce, u kterých vedou jen pruhy opačným směrem."""
        cary = shapely.STRtree([LineString(p["body"][:, :2]) for p in self.useky])
        spatne = []
        for b, v, _ in self.znaceni.sipky:
            u_ni = [cary.geometries[i] for i in cary.query(Point(b), predicate="dwithin", distance=1.7)]
            if u_ni and all(_bod(c, c.project(Point(b)))[1][0] @ v < 0.3 for c in u_ni):
                spatne.append(np.round(b).astype(int).tolist())
        return spatne

    def zkontroluj(self):
        """[(název, hodnota, jednotka, mez, vysvětlení)]"""
        vsechny = [obrysy(p["body"]) for p in self.useky]
        venku = max(self._presah(p["body"]) for p in self.useky)
        auta = [*zip(self.vybaveni.obrysy, self.zem.vyska(*shapely.get_coordinates(shapely.centroid(self.vybaveni.obrysy)).T))]
        stoji = [(*(s["misto"] + n), s["z"]) for s in self.vybaveni.sloupky for n in s["nohy"]] + [(*s["misto"], s["z"]) for s in self.vybaveni.semafory] + \
                [k[:3] for m, kusy in self.vybaveni.kusy.items() if m.startswith("lampa_") and "nastenna" not in m for k in kusy]
        tvary, vysky = zip(*auta, *((Point(x, y).buffer(0.12), z) for x, y, z in stoji))
        prekazky = shapely.STRtree(tvary)
        srazky = {int(j) for p, o in zip(self.useky, vsechny) for i, j in prekazky.query(o, predicate="intersects").T if abs(p["body"][i, 2] - vysky[j]) < PATRO}
        schod = max(float(np.abs(np.diff(p["body"][:, 2])).max()) for p in self.useky)
        return [
            ("Pruhy příliš blízko u sebe", len(self._u_sebe()), "dvojic", 0, f"Pruhů, mezi kterými je méně než {VEDLE} m."),
            ("Průjezdy přes cizí pruh", len(self._pres_cizi_pruh()), "dvojic", 0, "Průjezdů křižovatkou, které zasahují do pruhu, se kterým nesouvisejí."),
            ("Auta mimo vozovku", venku * 100, "cm", 60, "O kolik nejvíc projíždějící auto přečnívá přes obrubník."),
            ("Pruhy přes zaparkovaná auta a sloupky", len(srazky), "kusů", 0, "Zaparkovaných aut, lamp a značek, do kterých by projíždějící auto narazilo."),
            ("Pruhy bez pokračování", len(self.slepe), "pruhů", 0, "Pruhů, ze kterých auto nemá kam jet."),
            ("Stopčáry, před kterými auta nezastaví", self._spatne_stopcary(), "čar", 0, "Skutečných stopčar na ulicích s provozem, za kterými by auto zastavilo pozdě, nebo víc než 1,5 m před nimi."),
            ("Šipky proti směru jízdy", len(self._proti_sipkam()), "šipek", 0, "Skutečných šipek na vozovce, přes které auta jezdí jen opačným směrem."),
            ("Schody na pruzích", schod * 100, "cm", 25, f"Největší výškový rozdíl mezi dvěma body pruhu ({KROK} m)."),
            ("Zelená kolizním směrům zároveň", self._kolizni_zelena(), "dvojic", 0, "Dvojic průjezdů nebo průjezdů a přechodů, které se kříží, jeden druhému nedává přednost a přitom mají zelenou naráz."),
            ("Nejdelší červená", max((s["cyklus"] - s["zelena"] for s in self.skupiny), default=0), "s", 60, "Jak dlouho se u semaforu nejdéle čeká na zelenou."),
        ]

    def _kolizni_zelena(self):
        """Projde celý cyklus každé křižovatky po čtvrt vteřině, nezávisle na tom, jak fáze vznikly."""
        spatne = set()
        for k in self.krizovatky:
            for cas in np.arange(0, k["cyklus"], 0.25):
                jede = lambda i: self.svetlo(self.skupiny[self.useky[self.useky[i]["zdroj"]]["semafor"]], cas) in (3, 4)
                sviti = [i for i in k["spojky"] if jede(i)]
                for i in sviti:
                    p = self.useky[i]
                    for j, *_ in p["kolize"]:
                        q = self.useky[j]
                        proti = _smery(self.useky[p["zdroj"]]["body"])[-1] @ _smery(self.useky[q["zdroj"]]["body"])[-1]
                        if j not in sviti or proti > 0.75 or self._dava_prednost(i, j) or self._dava_prednost(j, i):
                            continue
                        if proti < -0.6 and min(abs(p["uhel"]), abs(q["uhel"])) >= ODBOCUJE:
                            continue                              # oba protijedoucí odbočují: kdo vjede první, na toho druhý počká
                        spatne.add((min(i, j), max(i, j)))
                    for n, s in p["prechody"]:
                        if self.svetlo(self.skupiny[self.prechody[n]["semafor"]], cas) == 3 and (abs(p["uhel"]) < ODBOCUJE or s < p["delka"] / 2):
                            spatne.add((i, -1 - n))
        return len(spatne)

    def pocty(self):
        return dict(jizdnich_pruhu=sum(not p["spojka"] for p in self.useky), prujezdu_krizovatkami=sum(p["spojka"] for p in self.useky),
                    pruhu_km=round(sum(p["delka"] for p in self.useky if not p["spojka"]) / 1000, 1), mist_pro_prechazeni=len(self.prechody),
                    jednosmerek=sum(o["smer"] != 0 and not o["hlavni"] for o in self.osy), krizovatek_se_semafory=len(self.krizovatky),
                    prechodu_se_semafory=sum(s["chodci"] for s in self.skupiny))
