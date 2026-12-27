"""Kudy jezdí auta: jízdní pruhy, průjezdy křižovatkami, přednosti a přechody.

Osy silnic jsou ze ZABAGED. Jednosměrky, pěší zóny, zákazy odbočení a přednosti prozradí skutečné dopravní značky z otevřených
dat Plzně. Které křižovatky řídí semafory, prozradí detektory ve vozovce, které k nim město vede. Odhad jsou počty pruhů,
povolené rychlosti a u semaforů to, kdo má zelenou s kým a jak dlouho. Přechody a stopčáry jsou z dat města (znaceni.py), místa
bez čar, kudy se přechází vedlejší ulice, jsou odhad.
Počítá se pro celou mapu najednou, protože auta hranice čtverců neznají. Souřadnice jsou místní metry centra: x = východ, y = jih,
z = výška nad počátkem.
"""
import hashlib
import math
from collections import Counter

import numpy as np
import shapely
from scipy.ndimage import gaussian_filter1d, minimum_filter1d
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Point
from shapely.ops import nearest_points, substring, unary_union

from . import koleje, nastaveni as N, vozovky
from .vybaveni import SLOUPY, SMYCKY, _body
from .znaceni import PRECHOD, STOPCARA, _bod

KROK = 1.5                        # vzdálenost bodů na pruhu
AUTO = (4.40, 1.74)               # délka a šířka jezdícího auta
NAPRAVA = 1.30                    # od středu auta k nápravě
ROZESTUP = 2.15                   # blíž u sebe už se dvě projíždějící auta počítají jako srážka
NAJEDE = 0.5                 # o tolik metrů smí auto při odbočení přečnívat přes obrubník
MIMO = 0.6                   # vedlejší ulice, na které pruh přečnívá víc, má v datech osu mimo vozovku a provoz na ní není
VEDLE = 1.95                 # auto je široké 1,74 m
OD_KRAJE = 1.05              # a tak daleko od obrubníku
MRIZ = 0.25                  # po kolika metrech se poloha pruhu na šířku silnice hledá
DALEKO = 10.0                # jak daleko od osy může ležet jízdní pás dělené silnice
DRUHA_VOZOVKA = 6.0, 32.0     # jak daleko od osy jedné vozovky dělené ulice vede osa té druhé
OD_CARY = 1.15               # tak daleko od podélné čáry vede střed auta, když je kam uhnout
VEDLE_KOLEJE = 2.35          # blíž k ose koleje už by auto jedoucí tramvaj zavadilo
U_VEDENI = 15                # kolik metrů před místem z ručních oprav (`vedeni`) a za ním pruh vede přesně tudy
U_SIPKY = 6.0, 1.5           # kolem šipky na vozovce je tohle pruh jejího směru: metry podél a na každou stranu
PRED_STOPCAROU = 14.0        # a tak dlouhý kus před stopčárou patří autům, která u ní zastaví
ZASTAVI = 3.1                # tak daleko od středu přechodu stojí předek auta, které na něm pouští lidi (provoz/logika.py)
SMYCKA = 3.0, 60               # odbočka, která nezačíná aspoň o tolik metrů dál a kvůli které by se auto otočilo o tolik stupňů navíc
U_SEBE_CARY = 6.0            # dvě stopčáry takhle blízko za sebou patří každá jinému pruhu, auto zastaví už u první
ZA_STOPCAROU = 15.0          # co se s cestou kříží dál, kvůli tomu už stopčára není
NEJDELSI_SMYCKA = 120.0           # delší už není jen místo na otočení
NEJKRATSI = 13.0                  # kratší kus ulice mezi křižovatkami patří do křižovatky
KRATKY = 6.6                      # tolik stačí, když pruh zkrátil skutečný přechod nebo stopčára: vejde se jedno auto
PRED_PRECHODEM = PRECHOD / 2 + 1.6      # tady od středu přechodu zastaví předek auta, když tam není stopčára
PRED_CAROU = STOPCARA / 2 + 0.15        # tady od středu stopčáry končí pruh
RYCHLOST = {"hlavni": 50 / 3.6, "ulice": 38 / 3.6, "zona": 20 / 3.6, "krizovatka": 30 / 3.6}
DO_STRANY, BRZDENI = 2.2, 1.8     # pohodlné zrychlení v zatáčce a při brzdění (m/s²)
U_KONCE = 22                      # tolik bodů pruhu od křižovatky se smí zkrátit, aby se auto vyhnulo ostrůvku
ODSUNUTI = sorted(((a, b) for a in (0, 2, 4, 6, 9, 12) for b in (0, 2, 4, 6, 8, 11, 14) if a or b), key=sum)      # o kolik bodů dřív skončit a o kolik později začít
U_KRAJE = 3.5                     # tak daleko od kraje ulice ještě stojí značka, která na ní zakazuje vjezd
VEN = "ven"                       # okraj mapy
PATRO = 2.5                       # o tolik metrů výš už vede silnice po mostě nad tou druhou a nepotkají se
# Semafory, všechno ve vteřinách. Oranžovou má ve stejné délce i provoz/logika.py.
ZELENA, NEJKRATSI_ZELENA = 12.0, 10.0     # zelená pro auta, kratší je u křižovatek, kde se střídají čtyři směry
ORANZOVA, VYKLIZENI = 3.0, 2.0            # než dostane zelenou další směr
CHUZE, NEJKRATSI_PRO_LIDI = 1.12, 5.0     # tak rychle (m/s) jde nejpomalejší chodec
OHYB = 60                                 # ostřejší ohyb obousměrné ulice projíždí auta jako křižovatku, jinak by se v něm protijedoucí pruhy moc přiblížily
PULKA = 30.0                              # kratší kus ulice mezi dvěma kříženími u semaforů je střed jedné křižovatky, světla má až před ní
U_RADICE = 45, 60                         # do tolika metrů od středu křižovatky hledat její druhou půlku, do dvojnásobku důkazů dál
OSTRUVEK, MALY_OSTRUVEK = 9.0, 4.5        # konce dvou přechodů blíž u sebe jsou jeden přes obě půlky dělené ulice; na malém ostrůvku se čekat nedá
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


def _otisk(*casti):
    """Krátký klíč podle obsahu polí a čísel."""
    h = hashlib.blake2b(digest_size=16)
    for c in casti:
        c = None if c is None else np.ascontiguousarray(np.asarray(c, float))
        h.update(b"-" if c is None else repr(c.shape).encode() + c.tobytes())
    return h.digest()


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


def _natazena(cara, o=1.2):
    """Úsečka prodloužená na obě strany."""
    a, c = np.array(cara.coords[0]), np.array(cara.coords[-1])
    u = (c - a) / np.hypot(*(c - a)) * o
    return LineString([a - u, c + u])


def _rada(faze, start, n):
    """Fáze, které jdou od `start` hned po sobě (po poslední zase první)."""
    rada = [start]
    while len(rada) < n and (rada[-1] + 1) % n in faze:
        rada.append((rada[-1] + 1) % n)
    return rada


class Doprava:
    """`useky`: pruhy a průjezdy křižovatkami, `prechody`: místa, kde přes vozovku chodí lidé. `mapa` je cela_mapa.Mapa."""

    def __init__(self, mapa):
        self.pilot, self.mapa = mapa.pilot, mapa
        self._od_kraje, self._sirky = mapa.od_kraje, mapa.sirky
        self.prehrazene, self._ulice, self._pamet = set(), None, {}
        while True:                                       # ulice, na kterých auto zdi neuhne, z provozu vypadnou a počítá se znovu
            self.souhrn, self.rozpory = Counter(), []
            self._osy()
            self._smery_ze_znacek()
            self._uklid()
            self._mista_prechodu()
            self._pruhy()
            self._krizovatky()
            nove = self._prehrazene() - self.prehrazene
            if not nove:
                break
            self.prehrazene |= nove
            print(f"    přehrazených ulic {len(self.prehrazene)}, pruhy se počítají znovu bez nich", flush=True)
        self._prednosti()
        self._rychlosti()
        self._prechody_na_pruzich()
        self._semafory()

    def _pamatuj(self, co, klic, spocitej):
        """Čáry se počítají znovu po každé vyřazené ulici a po každém zkráceném pruhu, ale většina je pořád stejná: co má stejné zadání, se jen přečte."""
        klic = co, klic
        if klic not in self._pamet:
            v = self._pamet[klic] = spocitej()
            for pole in v if isinstance(v, tuple) else (v,):
                if isinstance(pole, np.ndarray):
                    pole.setflags(write=False)                            # používá ho víc míst zároveň
        return self._pamet[klic]

    def _presah_cary(self, c):
        """Totéž co `_presah` pro čáru s body po metru."""
        b = np.asarray(c.coords)
        return self._pamatuj("presah", _otisk(b), lambda: self._presah(_prevzorkuj(b, 1.0)))

    def _vys(self, g, h, bod=None, cisla=(None, None)):
        """O kolik metrů výš vede čára g než h v tomhle místě, jinak tam, kde jsou si nejblíž. `cisla`: osy, po kterých která vede."""
        body = nearest_points(g, h) if bod is None else (bod, bod)
        z = [float(self.mapa.vysky(*_bod(c, c.project(q)), n)[0]) for c, q, n in zip((g, h), body, cisla)]
        return z[0] - z[1]

    def _nad_sebou(self, g, h, bod=None, cisla=(None, None)):
        """Vedou čáry každá v jiném patře?"""
        return abs(self._vys(g, h, bod, cisla)) > PATRO

    def _cisla(self, p):
        """Čísla os, po kterých úsek vede."""
        return frozenset().union(*(self.osy[x[0]]["cisla"] for x in (p["cesta"] if p["spojka"] else [p["ulice"]])))

    def _useky_nad_sebou(self, i, j):
        a, b = self.useky[i], self.useky[j]
        return self._nad_sebou(LineString(a["body"][:, :2]), LineString(b["body"][:, :2]), cisla=(self._cisla(a), self._cisla(b)))

    def _presah_bodu(self, b):
        """Totéž co `_presah` pro každý bod trasy zvlášť."""
        v = _smery(b)
        rohy = np.stack([b[:, :2] + v * i * AUTO[0] / 2 + _vpravo(v) * j * AUTO[1] / 2 for i in (1, 0, -1) for j in (1, -1)])
        x0, y0, x1, y1 = self.mapa.tvar.bounds
        uvnitr = (rohy[..., 0] > x0) & (rohy[..., 0] < x1) & (rohy[..., 1] > y0) & (rohy[..., 1] < y1)
        venku = np.zeros(uvnitr.shape)
        venku[uvnitr] = -self._od_kraje(rohy[uvnitr])
        return np.maximum(venku.max(0), 0)

    def _presah(self, b):
        """O kolik metrů auto na trase nejvíc přečnívá přes obrubník."""
        v = _smery(b)
        rohy = np.concatenate([b[:, :2] + v * i * AUTO[0] / 2 + _vpravo(v) * j * AUTO[1] / 2 for i in (1, 0, -1) for j in (1, -1)])
        x0, y0, x1, y1 = self.mapa.tvar.bounds
        rohy = rohy[(rohy[:, 0] > x0) & (rohy[:, 0] < x1) & (rohy[:, 1] > y0) & (rohy[:, 1] < y1)]        # za krajem mapy už nic není
        return max(float(-self._od_kraje(rohy).min()), 0.0) if len(rohy) else 0.0

    def _uhni(self, b):
        """Odsune trasu od obrubníku a sloupků, přes které by auto jelo. Oba konce i s jejich směrem zůstanou."""
        return self._pamatuj("uhni", _otisk(b), lambda: self._uhni_znovu(np.array(b)))

    def _uhni_znovu(self, b):
        n = len(b)
        if n < 6:
            return b
        nej, c = (self._presah(b), b), np.array(b[:, :2], float)
        vaha = vozovky._hladce(np.clip(np.minimum(np.arange(n), np.arange(n)[::-1]) * KROK / 5.0, 0, 1))
        for _ in range(12):
            v = _smery(c)
            volno = np.stack([np.min([self._od_kraje(c + v * i * AUTO[0] / 2 + _vpravo(v) * j * AUTO[1] / 2) for i in (1, 0.5, 0, -0.5, -1)], 0) for j in (-1, -0.5, 0, 0.5, 1)])
            vlevo, vpravo = (np.clip(0.15 - volno[k].min(0), 0, 0.8) for k in (slice(0, 2), slice(3, 5)))
            stred = np.clip(0.15 - volno[2], 0, 0.8) * np.where(volno[:2].min(0) > volno[3:].min(0), -1, 1)
            posun = np.where(np.maximum(vlevo, vpravo) > 0, vlevo - vpravo, stred) * vaha
            if np.abs(posun).max() < 0.03:
                break
            c = c + _vpravo(v) * (gaussian_filter1d(posun, 1.5) * 1.3)[:, None]
            venku = self._presah(c)
            if venku < nej[0] - 0.02:
                nej = venku, c.copy()
        return nej[1]

    # ------------------------------------------------------------ síť ulic

    def _osy(self):
        """Osy, po kterých se jezdí, rozdělené ve všech křižovatkách, bez přehrazených."""
        if self._ulice is None:
            self._ulice, self._mimo_provoz = self._rozdelene_osy(), self.souhrn["os mimo provoz"]
        self.osy = [dict(o) for i, o in enumerate(self._ulice) if i not in self.prehrazene]
        self.souhrn.update({"os mimo provoz": self._mimo_provoz, "přehrazených ulic": len(self.prehrazene)})
        self._ocisluj()

    def _prehrazene(self):
        """Čísla ulic, na kterých by auto projelo zdí nebo jelo mimo vozovku. Nejčastěji jsou to průjezdy domem: v modelu města je v nich plná zeď."""
        ven = set()
        for i, b in self._skrz_zdi():
            cisla = self._cisla(self.useky[i])
            blizko = sorted((o["cara"].distance(Point(b)), n) for n, o in enumerate(self._ulice) if n not in self.prehrazene and not o["hlavni"] and not cisla.isdisjoint(o["cisla"]))
            if blizko and blizko[0][0] < 6:
                ven.add(blizko[0][1])
        for p in self.useky:                                               # osa, která v datech vede mimo vozovku, třeba přes trávník ve dvoře
            if not p["spojka"] and not p["hlavni"] and self._presah(p["body"]) > MIMO:
                b, cisla = Point(p["body"][self._presah_bodu(p["body"]).argmax(), :2]), self._cisla(p)
                blizko = min(((o["cara"].distance(b), n) for n, o in enumerate(self._ulice) if n not in self.prehrazene and not o["hlavni"] and not cisla.isdisjoint(o["cisla"])), default=(99, 0))
                if blizko[0] < 6:
                    ven.add(blizko[1])
        return ven

    def _rozdelene_osy(self):
        cary = [dict(cara=o["cara"], hlavni=o["hlavni"], nazev=o["nazev"], smer=o["smer"], sirka=o["sirka"], kostky=o["kostky"], cisla=frozenset([o["cislo_cary"]]), hlasy=0, zakaz=False, zona=False)
                for o in self.mapa.osy if o["cara"].length > 0.3]
        konce = cKDTree(np.array([k for o in cary for k in (o["cara"].coords[0], o["cara"].coords[-1])]))
        strom, strom_koncu = shapely.STRtree([o["cara"] for o in cary]), shapely.STRtree(shapely.points(konce.data))
        hotove = []
        for o in cary:
            g = o["cara"]
            if not o["hlavni"] and not o["nazev"]:
                krizi = [x for x in (cary[i] for i in np.sort(strom.query(g, predicate="crosses"))) if x is not o and not any(len(konce.query_ball_point(q.coords[0], 1.0)) for q in shapely.get_parts(g.intersection(x["cara"])))]
                # Most nad jinou ulicí ve skutečnosti provoz má, i když v datech nemá jméno (Rooseveltův).
                krizi = [x for x in krizi if not (x["hlavni"] or x["nazev"]) or not all(self._vys(g, x["cara"], q, (o["cisla"], x["cisla"])) > PATRO for q in shapely.get_parts(g.intersection(x["cara"])))]
                if krizi or self.mapa.tramvaje.intersects(g) and g.intersection(self.mapa.tramvaje).length > 0.5 * g.length:       # podjezd nebo tramvajové těleso
                    self.souhrn["os mimo provoz"] += 1
                    continue
            u_osy = np.sort(strom_koncu.query(g, predicate="dwithin", distance=0.8)).tolist()
            u_osy = [i for i in u_osy if not self._nad_sebou(g, cary[i // 2]["cara"], Point(konce.data[i]), (o["cisla"], cary[i // 2]["cisla"]))]       # ulice pod mostem se s ním nekříží
            rezy = sorted({round(g.project(Point(konce.data[i])), 2) for i in u_osy})
            rezy = [0.0] + [s for s in rezy if 1.0 < s < g.length - 1.0] + [g.length]
            hotove += [o | dict(cara=substring(g, a, b)) for a, b in zip(rezy[:-1], rezy[1:])]
        return hotove

    def _ocisluj(self):
        """Každé ose dá čísla uzlů na začátku a na konci."""
        k = np.array([b for o in self.osy for b in (o["cara"].coords[0], o["cara"].coords[-1])])
        d = cKDTree(k).query_pairs(0.9, output_type="ndarray")
        d = d[~self._v_jinem_patre(k, d)]
        _, u = connected_components(coo_matrix((np.ones(len(d)), d.T), (len(k), len(k))), directed=False)
        pocet = np.bincount(u)
        self.uzly = np.column_stack([np.bincount(u, k[:, i]) / pocet for i in (0, 1)])
        k_hranici = shapely.distance(self.mapa.hranice, shapely.points(self.uzly))
        self.u_kraje = (k_hranici < 0.3) | (k_hranici < 9.0) & (pocet == 1)                # křižovatka kousek před hranicí okraj není, končí až pahýl za ní
        ulice = {}
        for i, o in enumerate(self.osy):
            o["u"] = (int(u[2 * i]), int(u[2 * i + 1]))
            for uzel, druhy in (o["u"], o["u"][::-1]):
                ulice.setdefault(uzel, []).append((o["cara"].length, druhy))
        okraj = self.u_kraje.copy()                                        # a taky ne tam, kde z ní za ni vedou jen pahýly a zbývá jediná ulice
        for uzel in np.nonzero((k_hranici < 9.0) & ~okraj)[0]:
            self.u_kraje[uzel] = sum(not (okraj[druhy] and delka < 9.0) for delka, druhy in ulice[int(uzel)]) <= 1

    def _v_jinem_patre(self, k, d):
        """Které dvojice konců ulic `d` leží nad sebou: dálniční sjezd, který podjíždí sám sebe, má v datech v místě křížení uzel."""
        ven = np.zeros(len(d), bool)
        for n in np.nonzero(shapely.dwithin(self.mapa.na_mostech, shapely.points(k[d[:, 0]]), 3.0))[0] if len(d) else ():
            z = []
            for i in d[n]:
                o = self.osy[i // 2]
                b, v = _bod(o["cara"], o["cara"].length if i % 2 else 0.0)
                z.append(self._pamatuj("patro", (b.tobytes(), v.tobytes(), o["cisla"]), lambda b=b, v=v, o=o: float(self.mapa.vysky(b, v, o["cisla"])[0])))
            ven[n] = abs(z[0] - z[1]) > PATRO
        return ven

    def _okraj(self, u):
        return self.u_kraje[u]

    def _smery_ze_znacek(self):
        """Jednosměrky a zákazy vjezdu. Značka stojí u toho konce ulice, kterého se týká."""
        self.znacky = []
        for s in self.mapa.sloupky:
            for strana, kody in ((1, s["predni"]), (-1, s["zadni"])):
                self.znacky += [dict(kod=k, m=np.asarray(s["misto"]), celem=np.asarray(s["celem"]) * strana) for k, _ in kody]
        strom = shapely.STRtree([o["cara"] for o in self.osy])
        for z in self.znacky:
            if z["kod"] not in ("IP4b", "B2", "IZ6a", "B1", "B11", "IZ5a"):
                continue
            nej = None
            for o in (self.osy[i] for i in np.sort(strom.query(Point(z["m"]), predicate="dwithin", distance=11))):
                g, p = o["cara"], Point(z["m"])
                if o["hlavni"] or g.distance(p) > 11 or g.length < 12:
                    continue
                if z["kod"] in ("B1", "B11", "IZ6a") and g.distance(p) > o["sirka"] / 2 + U_KRAJE:     # stojí u vjezdu vedle ulice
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
            g = self.osy[strom.nearest(Point(x, y))]
            if g["cara"].distance(Point(x, y)) > 8:                         # ulice mezitím z mapy zmizela
                self.souhrn["zadaných směrů bez ulice"] += 1
                continue
            v = _bod(g["cara"], g["cara"].project(Point(x, y)))[1][0]
            g["smer"] = 1 if v @ [math.cos(math.radians(smer)), math.sin(math.radians(smer))] > 0 else -1
        self._delene_ulice()

    def _delene_ulice(self):
        """Ulice, které mají pro každý směr vlastní vozovku (`delene_ulice` v mapa.json): po každé se jede jen jedním směrem, ta druhá je po levé ruce."""
        jmena = set(N.delene_ulice())
        ulice = [o for o in self.osy if o["nazev"] in jmena]
        if not ulice:
            return
        strom = shapely.STRtree([o["cara"] for o in ulice])
        for o in [o for o in ulice if not o["smer"] and o["cara"].length > 12]:
            g, strany = o["cara"], []
            for q, w in zip(*_bod(g, np.linspace(0.08, 0.92, 9) * g.length)):
                for p in (ulice[j] for j in np.sort(strom.query(Point(q), predicate="dwithin", distance=DRUHA_VOZOVKA[1]))):
                    s = p["cara"].project(Point(q))
                    if p is o or p["nazev"] != o["nazev"] or not 0 < s < p["cara"].length or p["cara"].distance(Point(q)) < DRUHA_VOZOVKA[0]:
                        continue
                    r, u = (x[0] for x in _bod(p["cara"], s))
                    if abs(u @ w) > 0.92:
                        strany.append(np.sign(_vpravo(w) @ (r - q)))
                        break
            if len(strany) >= 5 and abs(np.mean(strany)) > 0.6:
                o["pul"] = -1 if np.mean(strany) > 0 else 1
        for o in ulice:
            if "pul" in o:
                o["smer"], o["hlavni"] = o.pop("pul"), True
                self.souhrn["polovin dělených ulic"] += 1
        def schazeji_se(o, konec):
            """Potkávají se na tomhle konci obě vozovky, jedna sem a druhá odsud?"""
            kam = o["cara"].coords[-konec]
            return len({p["smer"] * (1 if k == 0 else -1) for p in ulice if p is not o and p["smer"] and p["nazev"] == o["nazev"] for k in (0, 1) if math.dist(p["cara"].coords[-k], kam) < 0.9}) == 2

        # Kousky u křižovatek, vedle kterých druhá vozovka nevede, pokračují ve směru svých sousedů. Přes křižovatku, před kterou i za kterou se obě vozovky sejdou, se jezdí oběma směry.
        oba = {id(o) for o in ulice if not o["smer"] and schazeji_se(o, 0) and schazeji_se(o, 1)}
        self.souhrn["společných kusů dělených ulic"] = len(oba)
        zmena = True
        while zmena:
            zmena = False
            for o in [o for o in ulice if not o["smer"] and id(o) not in oba]:
                hlasy = set()
                for konec in (0, 1):
                    g = o["cara"] if konec else o["cara"].reverse()                    # čára, která do tohohle konce vede
                    v = np.subtract(g.coords[-1], g.interpolate(max(g.length - 8, 0)).coords[0])
                    for p in ulice:
                        for k in (0, 1) if p["smer"] and p["nazev"] == o["nazev"] else ():
                            h = p["cara"] if k == 0 else p["cara"].reverse()
                            if math.dist(h.coords[0], g.coords[-1]) < 0.9 and abs(_uhel(v, np.subtract(h.interpolate(min(8, h.length)).coords[0], h.coords[0]))) < 35:
                                hlasy.add(p["smer"] * (1 if k == 0 else -1) * (1 if konec else -1))
                if len(hlasy) == 1:
                    o["smer"], o["hlavni"], zmena = hlasy.pop(), True, True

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
        self._smycky()
        self._delene_silnice()
        # Úzkou ulicí se dvě auta neminou. Když ji značka neurčí, je jednosměrná směrem, který víc ulic zachová.
        for o in self.osy:
            o["uzka"] = self._uzka(o)
        uzke = [i for i, o in enumerate(self.osy) if o["uzka"] and not o["smer"]]
        if uzke:
            smi = np.array([ano for o in self.osy for ano in (True, o["smer"] != 1)] + [True])      # po které ulici a kterým směrem se smí, poslední je okraj mapy
            hrany = self._vsechny_navaznosti()

            def zije():
                h = hrany[smi[hrany].all(1)]
                _, s = connected_components(coo_matrix((np.ones(len(h)), h.T), (len(smi),) * 2), connection="strong")
                return np.bincount(s[smi]).max()
            for i in uzke:
                pocty = []
                for smer in (0, 1):
                    smi[2 * i:2 * i + 2] = smer == 0, smer == 1
                    pocty.append(zije())
                if pocty[1] <= pocty[0]:
                    smi[2 * i:2 * i + 2] = True, False
                self.souhrn["úzkých ulic jedním směrem"] += 1
            for i in uzke:
                o = self.osy[i]
                o["smer"] = 1
                if not smi[2 * i]:
                    o["cara"], o["u"] = o["cara"].reverse(), o["u"][::-1]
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
        if len(s) < 4:                                                  # krátký kousek mezi dvěma křižovatkami
            return False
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
        zije, u_uzlu = {id(o): o for o in self.osy}, {}
        for o in self.osy:
            for u in o["u"]:
                u_uzlu.setdefault(u, []).append(o)
        ceka = list(u_uzlu)
        while ceka:
            u = ceka.pop(0)
            d = u_uzlu[u]
            if len(d) != 2 or d[0] is d[1] or self._okraj(u) or d[0]["hlavni"] != d[1]["hlavni"] or d[0]["zona"] != d[1]["zona"] or set(d[0]["u"]) == set(d[1]["u"]):
                continue
            a, b = (dict(o) for o in d)
            for o, konec in ((a, 1), (b, 0)):
                if o["u"][konec] != u:
                    o["cara"], o["u"], o["smer"], o["hlasy"] = o["cara"].reverse(), o["u"][::-1], -o["smer"], -o["hlasy"]
            pred, po = np.subtract(self.uzly[u], a["cara"].interpolate(-5).coords[0]), np.subtract(b["cara"].interpolate(5).coords[0], self.uzly[u])
            if abs(_uhel(pred, po)) > OHYB and not a["smer"] and not b["smer"] and min(a["cara"].length, b["cara"].length) > 30:      # v pravoúhlém ohybu se zatáčí jako na křižovatce
                continue
            if a["smer"] * b["smer"] < 0:
                self.rozpory.append((a["nazev"], b["nazev"], [round(v) for v in self.uzly[u]]))
                continue
            if a["hlasy"] * b["hlasy"] < 0:
                self.rozpory.append(("značky", a["nazev"], b["nazev"], [round(v) for v in self.uzly[u]]))
            cara = LineString(np.vstack([a["cara"].coords, b["cara"].coords[1:]]))
            nova = a | dict(cara=cara, u=(a["u"][0], b["u"][1]), smer=a["smer"] or b["smer"], hlasy=a["hlasy"] + b["hlasy"], nazev=a["nazev"] or b["nazev"],
                            kostky=a["kostky"] and b["kostky"], cisla=a["cisla"] | b["cisla"])
            for o in d:
                del zije[id(o)]
            zije[id(nova)] = nova
            u_uzlu[u] = []
            for kde, stara in ((nova["u"][0], d[0]), (nova["u"][1], d[1])):
                u_uzlu[kde] = [nova if o is stara else o for o in u_uzlu[kde]]
        self.osy = list(zije.values())
        for o in self.osy:                                                 # jednosměrka vede vždycky po směru své čáry
            if o["smer"] == -1:
                o["cara"], o["smer"], o["u"], o["hlasy"] = o["cara"].reverse(), 1, o["u"][::-1], -o["hlasy"]

    def _smycky(self):
        """Smyčka kolem ostrůvku na konci ulice, kde se dá jen otočit: objíždí se vpravo, ostrůvek zůstane po levé ruce."""
        stupen, dvojice = Counter(u for o in self.osy for u in o["u"]), {}
        for o in self.osy:
            dvojice.setdefault(frozenset(o["u"]), []).append(o)
        for konce, ulice in dvojice.items():
            if len(ulice) != 2 or not any(stupen[u] == 2 for u in konce) or sum(o["cara"].length for o in ulice) > NEJDELSI_SMYCKA:
                continue
            tvar = shapely.convex_hull(shapely.union_all([o["cara"] for o in ulice]))
            for o in ulice:
                b, v = _bod(o["cara"], o["cara"].length / 2)
                if v[0] @ _vpravo(b[0] - np.asarray(tvar.centroid.coords[0])) > 0:
                    o["cara"], o["u"] = o["cara"].reverse(), o["u"][::-1]
                o["smer"], o["smycka"] = 1, True
            if ulice[0]["u"][0] == ulice[1]["u"][0]:                       # oblouky nejsou proti sobě: druhý vede opačně
                o = max(ulice, key=lambda o: o["cara"].distance(tvar.centroid))
                o["cara"], o["u"] = o["cara"].reverse(), o["u"][::-1]
            self.souhrn["smyček na konci ulice"] += 1

    def _kruhove_objezdy(self):
        """Malý kruh ze samých jednosměrek, z ulic se značkami C1, nebo zadaný v pilot.json, se objíždí proti směru hodinových ručiček."""
        zadane = [Point(b) for b in self.pilot.smery.get("objezdy", ())]
        strom = shapely.STRtree([o["cara"] for o in self.osy])
        for g in shapely.get_parts(shapely.polygonize([o["cara"] for o in self.osy])):
            kulaty = g.area <= 2500 and 4 * math.pi * g.area / g.length ** 2 >= 0.85
            if not kulaty and not any(g.contains(b) for b in zadane):
                continue
            kruh = g.boundary.buffer(0.3)
            po_kruhu = [self.osy[i] for i in np.sort(strom.query(kruh, predicate="contains"))]
            if not any(g.contains(b) for b in zadane) and not all(o["smer"] for o in po_kruhu) and not any(z["kod"] == "C1" and g.distance(Point(z["m"])) < 15 for z in self.znacky):
                continue
            for o in po_kruhu:
                s, stred = o["cara"], np.asarray(g.centroid.coords[0])
                b, v = _bod(s, s.length / 2)
                if v[0] @ _vpravo(b[0] - stred) > 0:                  # po směru hodin
                    o["cara"], o["u"] = s.reverse(), o["u"][::-1]
                o["smer"], o["objezd"] = 1, True
            self.souhrn["kruhových objezdů"] += 1

    def _delene_silnice(self):
        """Kde se hlavní silnice rozdvojí a jedna polovina je jednosměrná, vede druhá opačným směrem."""
        u_uzlu = {}
        for o in self.osy:
            if o["hlavni"]:
                for u in set(o["u"]):
                    u_uzlu.setdefault(u, []).append(o)
        for u, ulice in sorted(u_uzlu.items()):
            vetve = []
            for o in ulice:
                g = o["cara"] if o["u"][0] == u else o["cara"].reverse()
                v = np.array(g.interpolate(min(20, g.length)).coords[0]) - np.array(g.coords[0])
                vetve.append((o, v / np.hypot(*v)))
            for a, va in vetve:
                for b, vb in vetve:
                    stejna = not a["nazev"] or not b["nazev"] or a["nazev"] == b["nazev"]      # jinak jsou to dvě ulice, které se jen ostře sbíhají
                    if stejna and a["smer"] and not b["smer"] and va @ vb > 0.85 and any(va @ vc < -0.75 for _, vc in vetve):
                        ven = a["u"][0] == u                       # jednosměrná polovina vede od rozdvojení pryč
                        if (b["u"][0] == u) == ven:
                            b["cara"], b["u"] = b["cara"].reverse(), b["u"][::-1]
                        b["smer"] = 1
                        self.souhrn["doplněných polovin dělené silnice"] += 1
        # Jednosměrná polovina dělené silnice nepřejde v obousměrnou, dokud vedle ní vede ta druhá.
        ceka = [u for u, ulice in sorted(u_uzlu.items()) if len(ulice) == 2]
        while ceka:
            u = ceka.pop()
            a, b = sorted(u_uzlu[u], key=lambda o: not o["smer"])
            if not a["smer"] or b["smer"] or a is b:
                continue
            ven = a["u"][1] == u                                   # po jednosměrné se k uzlu přijíždí, dál se tedy jede od něj
            cara = b["cara"] if (b["u"][0] == u) == ven else b["cara"].reverse()
            q, v = (x[0] for x in _bod(cara, cara.length / 2))
            if any(o["hlavni"] and o["smer"] and o is not a and 5 < o["cara"].distance(Point(q)) < 35 and _bod(o["cara"], o["cara"].project(Point(q)))[1][0] @ v < -0.8 for o in self.osy):
                if cara is not b["cara"]:
                    b["cara"], b["u"] = cara, b["u"][::-1]
                b["smer"] = 1
                self.souhrn["doplněných polovin dělené silnice"] += 1
                ceka += [w for w in b["u"] if len(u_uzlu.get(w, ())) == 2]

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

    def _vsechny_navaznosti(self):
        """Totéž, jako by žádná ulice nebyla jednosměrná: dvojice čísel stavů. Stav je 2 × ulice + směr, poslední je okraj mapy."""
        ven = 2 * len(self.osy)
        odjezdy, hrany = {}, []
        for i, o in enumerate(self.osy):
            for k in (0, 1):
                odjezdy.setdefault(o["u"][k], []).append((i, k))
        for i, o in enumerate(self.osy):
            for k in (0, 1):
                if self._okraj(o["u"][1 - k]):
                    hrany.append((2 * i + k, ven))
                else:
                    hrany += [(2 * i + k, 2 * j + m) for j, m in odjezdy[o["u"][1 - k]] if j != i and abs(self._zatoceni((i, k), (j, m))) < 150]
                if self._okraj(o["u"][k]):
                    hrany.append((ven, 2 * i + k))
        return np.array(hrany)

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

    def _za_stopcaru(self, cara, q, v):
        """Odhadnuté místo k přecházení nesmí ležet na stopčáře ani těsně před ní, stála by na něm auta. Posune se kousek za ni."""
        for s in self.mapa.stopcary:
            a = (q[0] - np.array(s["cara"].centroid.coords[0])) @ s["smer"]
            if abs(v[0] @ s["smer"]) > 0.7 and -3 < a < PRECHOD / 2 + 0.4 and s["cara"].distance(Point(q[0])) < 5:
                return _bod(cara, cara.project(Point(q[0] + s["smer"] * (PRECHOD / 2 + 0.4 - a))))[0]
        return q

    def _mista_prechodu(self):
        """Skutečné přechody a k nim odhadnutá místa bez čar na koncích ulic, kudy se chodí přes vedlejší ulici."""
        self.prechody = []
        chodnik, strom = self.mapa.chodnik, shapely.STRtree([o["cara"] for o in self.mapa.osy])
        for b, cesta in [*zip(self.mapa.prechody, self.mapa.cesty), *((b, None) for b in self.mapa.mista_bez_car)]:
            o = self.mapa.osy[strom.nearest(Point(b))]
            q, v = _bod(o["cara"], o["cara"].project(Point(b)))
            if cesta is None:
                q = self._za_stopcaru(o["cara"], q, v)
                self.prechody.append(dict(stred=q[0], podel=v[0], sirky=self._sirky(q, v)[0].tolist(), cary=False))
                continue
            od, do = cesta                                         # skutečný přechod nemusí vést přes ulici přesně kolmo
            u = (do - od) / np.hypot(*(do - od))
            if np.array([u[1], -u[0]]) @ v[0] < 0:
                od, do, u = do, od, -u
            self.prechody.append(dict(stred=b, podel=np.array([u[1], -u[0]]), sirky=[float((do - b) @ u), float((b - od) @ u)], cary=True))
        stredy = [p["stred"] for p in self.prechody]
        for o in self.osy:
            o["volno"] = [self._volno(o, k) for k in (0, 1)]
            if o.get("objezd") and sum(o["volno"]) > 0.55 * o["cara"].length > 0.55 / 0.45 * NEJKRATSI:      # objezd je u vjezdů široký skoro celý, na delším oblouku ale pruh zůstat musí
                o["volno"] = [v * 0.55 * o["cara"].length / sum(o["volno"]) for v in o["volno"]]
            for konec in (0, 1):
                g, t = o["cara"], o["volno"][konec] + 0.5 + PRECHOD / 2
                if o["hlavni"] or o.get("objezd") or self._okraj(o["u"][konec]) or g.length < 34:
                    continue
                b, v = _bod(g, t if konec == 0 else g.length - t)
                b, v = self._za_stopcaru(g, b, v)[0], v[0]
                w = self._sirky(b, v)[0].tolist()
                if stredy and np.hypot(*(np.array(stredy) - b).T).min() < 15 or min(w) < 1.5 or sum(w) > o["sirka"] + 3.5 or self.mapa.na_mostech.contains(Point(b)):
                    continue
                if all(chodnik.contains(Point(b + _vpravo(v) * z * (q + 0.8))) for z, q in zip((1, -1), w)):
                    self.prechody.append(dict(stred=b, podel=v, sirky=w, cary=False))
                    stredy.append(b)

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
        self._stopcary_na_sirku = shapely.STRtree([_natazena(s["cara"]) for s in self.mapa.stopcary])
        krivky = self.krivky = self._krivky_pruhu()
        pasy = [LineString([p["stred"] - _vpravo(p["podel"]) * p["sirky"][1], p["stred"] + _vpravo(p["podel"]) * p["sirky"][0]]) for p in self.prechody]
        strom = shapely.STRtree(pasy)
        for x in [x for x in self.dal if x != VEN]:
            o, g = self.osy[x[0]], self._cara(x)
            volno = o["volno"][::-1] if x[1] else o["volno"]
            od, do = (0.0 if self._okraj(o["u"][k]) else max(v + 0.4, 3.0 if o.get("objezd") else 6.0) for k, v in zip(x[1:] + (1 - x[1],), volno))
            skutecny, volne_do = False, do
            for n in np.sort(strom.query(g, predicate="dwithin", distance=1.0)):
                p, pas = self.prechody[n], pasy[n]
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
            if any(cary) and not all(cary):                                # souběžné pruhy končí u stejné čáry, i když je jeden o kousek delší
                cary = [c or self._u_stopcary(b, bool(o["smer"]), 55.0) for b, c in zip(pruhy, cary)]
            if any(c is not None for c in cary):                      # před skutečnou stopčárou končí pruh, ať je od křižovatky jakkoli daleko
                do = s[-1] - min(c[0] * s[-1] / _delky(b)[-1] for c, b in zip(cary, pruhy) if c is not None)
            if (od == 0 or do == 0) and s[-1] - od - do < KRATKY and not any(cary):      # u okraje mapy zbývá jen kousek, přijíždí se po něm ale taky
                od, do = (min(q, max(s[-1] - KRATKY, 3.0)) if q else 0.0 for q in (od, do))
            if s[-1] - od - do < (KRATKY if skutecny or any(cary) or od == 0 or do == 0 else NEJKRATSI) - 0.01:
                self.vnitrni[x] = pruhy
                continue
            self.pruhy_ulice[x] = []
            for k, b in enumerate(pruhy):
                t = _delky(b)
                m = s[-1] / t[-1]
                konec = cary[k][0] if cary[k] is not None else t[-1] - do / m
                kus = lambda a, z: np.column_stack([np.interp(np.linspace(a, z, max(200, int((z - a) / 0.5))), t, b[:, i]) for i in (0, 1)])      # i na dlouhé silnici tak hustě, aby neřízl zatáčku
                za_carou = t[-1] - puvodni_do / m                      # od stopčáry se ještě kousek jede po ulici, až pak se zatáčí
                self.pruhy_ulice[x].append(len(self.useky))
                self.useky.append(dict(body=_prevzorkuj(kus(od / m, konec)), zbytek=kus(konec, za_carou) if za_carou > konec + 3 else None,
                                       dal_po_pruhu=kus(konec, t[-1] - volne_do / m) if cary[k] is not None and t[-1] - volne_do / m > konec + 3 else None,
                                       spojka=False, ulice=x, pruh=k, dalsi=[], u_cary=cary[k] is not None, hlavni=o["hlavni"], zona=o["zona"] or o["kostky"],
                                       konci=self._okraj(o["u"][1 - x[1]]), zacina=self._okraj(o["u"][x[1]]), nazev=o["nazev"]))

        self._zkrat_na_ostruvku()
        self._zkrat_u_sebe()

    def _zkrat_na_ostruvku(self):
        """Pruh, který svým koncem najíždí na ostrůvek nebo na obrubník, skončí před ním a začne až za ním. Zbytek objede průjezd křižovatkou."""
        for p in self.useky:
            if self._presah(p["body"]) <= NAJEDE:
                continue
            spatne, n = np.nonzero(self._presah_bodu(p["body"]) > 0.3)[0], len(p["body"])
            od = max((i + 1 for i in spatne if i < U_KONCE), default=0)
            do = min((i for i in spatne if i >= n - U_KONCE), default=n)
            do = n if p["u_cary"] or p["konci"] else do
            od = 0 if p["zacina"] else od
            if (od or do < n) and (do - od - 1) * KROK > 9:
                p["body"] = p["body"][od:do]

    def _krivky_pruhu(self):
        """Čára každého pruhu od křižovatky ke křižovatce: {směr ulice: (vzdálenosti na ose, [body pruhů])}."""
        krivky, posunute, self.jednopruhe = {}, {}, []
        self._cary = shapely.STRtree(self.mapa.mezi_pruhy)
        self._priprav_znaceni()
        for x in [x for x in self.dal if x != VEN]:
            krok = 1.0
            osa = _vyhlad(_prevzorkuj(np.asarray(self._cara(x).coords), krok), 2.5 / krok)
            s, v = _delky(osa), _smery(osa)
            w = self._pamatuj("sirky", _otisk(osa), lambda: self._sirky(osa, v))
            uzsi, uzsi_vlevo = (gaussian_filter1d(minimum_filter1d(w[:, i], 5), 2) for i in (0, 1))
            krivky[x] = s, []
            misto, vlevo = uzsi - AUTO[1] / 2 - 0.22, uzsi_vlevo - AUTO[1] / 2 - 0.22          # kam až od osy se auto vejde
            if self.osy[x[0]]["smer"]:
                q = np.array([np.minimum(posun, np.maximum(misto, np.minimum(-0.5, -vlevo))) for posun in self._odsazeni(x)])
            else:                                                         # kde má jeden směr málo místa, druhý mu uhne
                oba = VEDLE + 0.3 - vlevo
                q = np.array([np.minimum(np.maximum(posun, np.minimum(oba, misto)), np.maximum(misto, np.minimum(0.75, oba))) for posun in self._odsazeni(x)])
            if len(q) > 1:                                                # levý pruh se vyhne levému obrubníku, dokud mu pravý nechá místo
                q[1] = np.maximum(q[1], np.minimum(-(uzsi_vlevo - AUTO[1] / 2 - 0.22), q[0] - VEDLE - 0.3))
            if len(q) > 1:                                                # vedle zastávky nebo ostrůvku se dva pruhy vejít nemusí
                volno = self.osy[x[0]]["volno"][::-1 if x[1] else 1]
                if ((np.minimum(misto + vlevo, q[0] - q[1]) < VEDLE) & (s > volno[0]) & (s < s[-1] - volno[1])).sum() * krok > 3:
                    q = np.minimum(0.0, np.maximum(misto, np.minimum(-0.5, -vlevo)))[None]
                    self.souhrn["ulic, kde se vejde jen jeden pruh"] += 1
                    self.jednopruhe.append((self.osy[x[0]]["nazev"], np.round(osa[len(osa) // 2]).tolist()))
            krivky[x][1].extend(self._hladky(osa + _vpravo(v) * p[:, None]) for p in q)
            blizko = [self._co_plati[n] for n in np.sort(self._strom_znaceni.query(LineString(osa), predicate="dwithin", distance=DALEKO + 3.5))]
            lepsi = self._pamatuj("mezi cary", _otisk(osa, q, [self.osy[x[0]]["hlavni"], self.osy[x[0]]["smer"]], *(c for b in blizko for c in b)), lambda: self._mezi_cary(x, osa, v, q))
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
        auta = shapely.union_all([o.buffer(AUTO[1] / 2 + 0.15) for o in self.mapa.obrysy])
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
        for x, (_, pruhy) in krivky.items():
            for k, b in enumerate(pruhy):
                c = mimo_krizovatku(x, b)
                if c.length > 3 and self._presah_cary(c) > 0.3:
                    pruhy[k] = self._uhni(_prevzorkuj(b))
        for i, o in enumerate(self.osy):
            if (i, 0) in krivky and (i, 1) in krivky:
                self._od_sebe(krivky[i, 0][1], krivky[i, 1][1])
                self._udelej_misto(*((krivky[x][1], lambda b, x=x: mimo_krizovatku(x, b)) for x in ((i, 0), (i, 1))))
        zbylo = {kde: p["posun"] * (1 - p["vaha"][:, None]) for kde, p in posunute.items()}
        self.souhrn["pruhů posunutých mezi čáry"] = sum(platne(p) for p in posunute.values())
        self.souhrn["pruhů, které posunout nešlo"] = sum(not platne(p) for p in posunute.values())
        self.souhrn["pruhů posunutých jen zčásti"] = sum(platne(p) and np.abs(zbylo[kde]).max() > 0.3 for kde, p in posunute.items())
        self.neposunute = [(self.osy[x[0]]["nazev"], np.round(posunute[x, k]["bezne"][int(np.abs(d).max(1).argmax())]).tolist(), "vůbec" if not platne(posunute[x, k]) else "zčásti")
                           for (x, k), d in zbylo.items() if np.abs(d).max() > 0.3 or not platne(posunute[x, k])]
        return krivky

    def _od_sebe(self, tam, zpet):
        """Protisměrné pruhy jedné ulice, které se v ostré zatáčce nebo v úzkém místě přiblížily, se od sebe odsunou."""
        a, b = np.array(tam[0], float), np.array(zpet[0], float)
        for _ in range(6):
            nove = []
            for c, d in ((a, b), (b, a)):
                k = shapely.get_coordinates(shapely.shortest_line(LineString(d), shapely.points(c))).reshape(-1, 2, 2)
                smer, dal = k[:, 1] - k[:, 0], np.hypot(*(k[:, 1] - k[:, 0]).T)
                chybi = np.clip(VEDLE + 0.2 - dal, 0, None) / 2
                nove.append(c + gaussian_filter1d(smer / np.maximum(dal, 0.05)[:, None] * chybi[:, None], 1.5, axis=0) * 1.4 if chybi.any() else c)
            if nove[0] is a and nove[1] is b:                              # všude už je místa dost
                break
            a, b = nove
        if LineString(a).distance(LineString(b)) > LineString(tam[0]).distance(LineString(zpet[0])):
            tam[0], zpet[0] = a, b

    def _udelej_misto(self, *smery):
        """Když se jeden směr ulice nevejde k obrubníku a druhý má na své straně místa dost, uhnou oba tím směrem."""
        def presah(k, b):
            c = smery[k][1](b)
            return self._presah_cary(c) if c.length > 3 else 0.0

        ted = [presah(k, pruhy[0]) for k, (pruhy, _) in enumerate(smery)]
        for _ in range(4):
            k = int(np.argmax(ted))
            if ted[k] <= 0.3:
                return
            a, b = smery[k][0][0], np.array(_prevzorkuj(smery[1 - k][0][0]), float)
            c = self._uhni(_prevzorkuj(a))
            for _ in range(6):                                            # uhýbá jen ten, kdo má kam
                q = shapely.get_coordinates(shapely.shortest_line(LineString(c), shapely.points(b))).reshape(-1, 2, 2)
                smer, dal = q[:, 1] - q[:, 0], np.hypot(*(q[:, 1] - q[:, 0]).T)
                chybi = np.clip(VEDLE + 0.2 - dal, 0, None)
                if not chybi.any():
                    break
                b = b + gaussian_filter1d(smer / np.maximum(dal, 0.05)[:, None] * chybi[:, None], 1.5, axis=0) * 1.3
            nove = [presah(k, c), presah(1 - k, b)][::1 if k == 0 else -1]
            if max(nove) > max(ted) - 0.02 or LineString(c).distance(LineString(b)) < min(VEDLE + 0.05, LineString(a).distance(LineString(smery[1 - k][0][0]))) - 0.01:
                return
            smery[k][0][0], smery[1 - k][0][0], ted = c, b, nove

    def _mezi_cary(self, x, osa, v, q):
        """Kudy vést pruhy jedné ulice, aby auta nejezdila po skutečných podélných čarách: odsazení od osy, nebo None, když to potřeba není.

        `q`: běžná odsazení (pruh, bod osy). Hledá se cesta mřížkou, která jede co nejméně po čarách, nepřejíždí je zbytečně a drží se běžného místa.
        Osa dělené silnice může v datech vést mezi jízdními pásy, třeba po tramvajovém tělese. Pruh se pak najde na skutečném pásu.
        """
        kolmo, o, n = _vpravo(v), self.osy[x[0]], len(osa)
        bezne = osa[None] + kolmo[None] * q[..., None]
        vedle = np.zeros(n, bool)
        if o["hlavni"]:
            prokazana = self.mapa.prokazana
            vedle = ~shapely.contains_xy(prokazana, *bezne[0].T) & shapely.dwithin(prokazana, shapely.points(bezne[0]), DALEKO)
        zadano = any(delsi < 0 and u @ v[np.hypot(*(osa - b).T).argmin()] > 0.8 for b, u, _, _, delsi in
                     (self._co_plati[k] for k in self._strom_znaceni.query(LineString(osa), predicate="dwithin", distance=DALEKO)))
        po_koleji = self._pres_koleje(osa, v, kolmo, q[0])
        dosah = DALEKO + 3.0 if vedle.sum() > 20 or zadano or po_koleji > 20 else 5.5
        mriz = np.arange(-dosah, dosah + 0.01, MRIZ)
        if o["hlavni"] and dosah < DALEKO:                                # přes běžné místo vede šipka protisměru: osa není uprostřed silnice
            znaceni = self._podle_znaceni(osa, v, kolmo, mriz)
            if znaceni is not None and max(np.take_along_axis(znaceni, np.abs(mriz[None] - p[:, None]).argmin(1)[:, None], 1).max() for p in q) > 0:
                dosah = DALEKO + 3.0
                mriz = np.arange(-dosah, dosah + 0.01, MRIZ)
        pricky = shapely.linestrings(np.stack([osa - kolmo * (dosah + 1.5), osa + kolmo * (dosah + 1.5)], 1))
        cary = self._cary
        i, j = cary.query(pricky, predicate="intersects")
        znaceni = self._podle_znaceni(osa, v, kolmo, mriz)
        if not len(i) and znaceni is None and not po_koleji:
            return None
        kde = ((shapely.get_coordinates(shapely.centroid(shapely.intersection(pricky[i], cary.geometries[j]))) - osa[i]) * kolmo[i]).sum(1)
        od_cary = np.full((n, len(mriz)), 9.0)
        for a, k in zip(i, kde):
            od_cary[a] = np.minimum(od_cary[a], np.abs(mriz - k))
        body = osa[:, None] + kolmo[:, None] * mriz[None, :, None]
        kraj = self._od_kraje(body)
        misto = 1.2 * np.clip(1 - od_cary / OD_CARY, 0, None) + 4.0 * np.clip(OD_KRAJE - kraj, 0, 2)
        if znaceni is not None:
            misto += znaceni
        if po_koleji:
            misto += self._cena_koleji(osa, v, kolmo, mriz)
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

    def _koleje_napric(self, osa, v, kolmo, dosah):
        """Kde ulici kříží nebo provázejí tramvajové koleje: (čísla bodů osy, jak daleko vpravo od nich kolej je, jak moc tramvaj jede stejným směrem)."""
        pricky = shapely.linestrings(np.stack([osa - kolmo * dosah, osa + kolmo * dosah], 1))
        i, j = self._koleje.query(pricky, predicate="intersects")
        kde = ((shapely.get_coordinates(shapely.centroid(shapely.intersection(pricky[i], self._koleje.geometries[j]))) - osa[i]) * kolmo[i]).sum(1)
        return i, kde, (self._smery_koleji[j] * v[i]).sum(1)

    def _pres_koleje(self, osa, v, kolmo, q):
        """Na kolika bodech by běžně vedený pruh vedl po tramvajové koleji nebo těsně vedle ní."""
        i, kde, shoda = self._koleje_napric(osa, v, kolmo, DALEKO + 3.0)
        return len(np.unique(i[(np.abs(kde - q[i]) < VEDLE_KOLEJE) & (np.abs(shoda) > 0.7)]))

    def _cena_koleji(self, osa, v, kolmo, mriz):
        """Přirážka za jízdu po koleji: pole (bod osy, místo na šířku). Kde je místo i vedle kolejí, jezdí auta tam. Kde není, jedou
        po koleji s tramvají, ale nikdy po té, po které jezdí tramvaje proti nim."""
        cena = np.zeros((len(osa), len(mriz)))
        i, kde, shoda = self._koleje_napric(osa, v, kolmo, mriz[-1] + VEDLE_KOLEJE)
        for ano, kolik in ((shoda > 0.7, 0.6), (shoda < -0.7, 4.0)):
            np.maximum.at(cena, i[ano], kolik * (np.abs(mriz[None] - kde[ano, None]) < VEDLE_KOLEJE))
        return cena

    def _podle_znaceni(self, osa, v, kolmo, mriz):
        """Přirážka za jízdu přes šipku nebo stopčáru, která patří protisměru, a mimo stopčáru svého směru: pole (bod osy, místo na šířku) nebo None."""
        cena, okoli = None, LineString(osa)
        for b, u, podel, sire, delsi in (self._co_plati[n] for n in np.sort(self._strom_znaceni.query(okoli, predicate="dwithin", distance=mriz[-1]))):
            i = int(np.hypot(*(osa - b).T).argmin())
            shoda, stranou = v[i] @ u, (b - osa[i]) @ kolmo[i]
            if abs(shoda) < 0.8 or abs(stranou) > mriz[-1] or abs((b - osa[i]) @ v[i]) > 3 or delsi < 0 and shoda < 0:
                continue
            if delsi < 0:                                                  # tudy má pruh vést podle ruční opravy
                cena = np.zeros((len(osa), len(mriz))) if cena is None else cena
                cena[max(i - podel, 0):i + podel + 1] += 4.0 * (np.abs(mriz - stranou) > sire - AUTO[1] / 2)
                continue
            od, do = (i - podel, i + delsi) if shoda > 0 else (i - delsi, i + podel)
            uvnitr = np.abs(mriz - stranou) < sire + (0.4 if delsi and shoda < 0 else 0)      # protisměru se vyhne celým pruhem
            if shoda > 0 and not delsi:                                    # před stopčárou jede náš směr jen tam, kam čára sahá
                uvnitr = np.abs(mriz - stranou) > max(sire - AUTO[1] / 2, 0.3)
            elif shoda > 0:
                continue
            cena = np.zeros((len(osa), len(mriz))) if cena is None else cena
            cena[max(int(od), 0):int(do) + 1] += 4.0 * uvnitr
            if shoda > 0:                                                  # za stopčárou nemá auto před sebou ostrůvek
                pred = osa[i] + kolmo[i] * mriz[:, None] + v[i] * np.arange(1.0, 9.0)[:, None, None]
                cena[max(int(od), 0):int(do) + 1] += np.clip(OD_KRAJE - self._od_kraje(pred).min(0), 0, 2)
        return cena

    def _priprav_znaceni(self):
        """Šipky a stopčáry: (místo, směr jízdy, kolik metrů před ním platí, na kolik metrů do stran, kolik za ním). Ručně zadané vedení pruhu má místo posledního čísla −1."""
        self._co_plati = [(np.asarray(b, float), np.asarray(u, float), U_SIPKY[0], U_SIPKY[1], U_SIPKY[0]) for b, u, _ in self.mapa.sipky]
        self._co_plati += [(np.array(s["cara"].centroid.coords[0]), np.asarray(s["smer"], float), PRED_STOPCAROU, s["cara"].length / 2, 0) for s in self.mapa.stopcary]
        for x, y, smer in self.pilot.vedeni:                                # ruční oprava: kudy pruh tímhle směrem vede
            self._co_plati.append((np.array([x, y]), np.array([math.cos(math.radians(smer)), math.sin(math.radians(smer))]), U_VEDENI, AUTO[1] / 2 + 0.6, -1))
        self._strom_znaceni = shapely.STRtree([Point(x[0]) for x in self._co_plati])
        kusy = [np.vstack([b, b[:1]])[a:a + 11] for b in (l["body"] for l in koleje.nacti()["linky"].values()) for a in range(0, len(b), 10)]      # okruhy linek po pěti metrech
        self._koleje = shapely.STRtree([LineString(k) for k in kusy])
        smer = np.array([k[-1] - k[0] for k in kusy])
        self._smery_koleji = smer / np.hypot(*smer.T)[:, None]

    def _u_stopcary(self, b, jednosmerka, dosah=45.0):
        """Kde má pruh s body b skončit, aby auto zastavilo před stopčárou: (vzdálenost od začátku, číslo stopčáry) nebo None."""
        cara, delka, nej, vsechny = LineString(b[:, :2]), _delky(b)[-1], None, []
        for n in np.sort(self._stopcary_na_sirku.query(cara, predicate="intersects")):
            s = self.mapa.stopcary[n]
            for q in shapely.get_parts(cara.intersection(self._stopcary_na_sirku.geometries[n])):       # pruh nemusí vést přesně přes ni
                if q.is_empty:
                    continue
                p = cara.project(q.centroid)
                v = _bod(cara, p)[1][0]
                if delka - p < dosah and p > KRATKY and (v @ s["smer"] > 0.7 or jednosmerka and v @ s["smer"] < -0.7):
                    vsechny.append((p, int(n)))
                    if v @ s["smer"] < 0:                             # že je ulice jednosměrná, prozradily až značky
                        s["smer"] = -s["smer"]
        for p in sorted(vsechny, reverse=True):                            # poslední, a když jsou dvě těsně za sebou, ta první z nich
            if nej is None or nej[0] - p[0] < U_SEBE_CARY:
                nej = p
        return (nej[0] - PRED_CAROU, nej[1]) if nej else None

    def _u_sebe(self):
        """Dvojice pruhů, na kterých by se dvě auta nevešla vedle sebe."""
        pruhy = [i for i, p in enumerate(self.useky) if not p["spojka"]]
        cary = [LineString(self.useky[i]["body"][:, :2]) for i in pruhy]
        return [(pruhy[a], pruhy[b]) for a, b in shapely.STRtree(cary).query(cary, predicate="dwithin", distance=VEDLE).T if a < b and not self._useky_nad_sebou(pruhy[a], pruhy[b])]

    def _zkrat_u_sebe(self):
        """Kde se ulice sbíhají v ostrém úhlu, skončí jeden pruh dřív a zbytek cesty patří ke křižovatce."""
        for _ in range(40):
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
        return self._pamatuj("hladky", _otisk(b), lambda: self._hladky_znovu(np.array(b)))

    def _hladky_znovu(self, b):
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
                po_smycce = len(c) > 2 and y == (x[0], 1 - x[1]) and all(self.osy[z[0]].get("smycka") for z in c[1:])      # na konci slepé ulice se dá otočit
                if y == VEN or any(y[0] == z[0] for z in c) and not po_smycce:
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
        for z in (self.znacky[i] for i in np.sort(self._strom_znacek.query(g, predicate="dwithin", distance=9))):
            co = {"C2a": {"rovne"}, "C2b": {"vpravo"}, "C2c": {"vlevo"}, "C2d": {"rovne", "vpravo"}, "C2e": {"rovne", "vlevo"}, "C2f": {"vpravo", "vlevo"},
                  "B24a": {"rovne", "vlevo"}, "B24b": {"rovne", "vpravo"}}.get(z["kod"])
            if co and g.distance(Point(z["m"])) < 9 and g.length - g.project(Point(z["m"])) < 28 and -z["celem"] @ v > 0.75 and (z["m"] - np.array(g.interpolate(g.project(Point(z["m"]))).coords[0])) @ _vpravo(v) > -1:
                smi &= co
        return smi

    def _krizovatky(self):
        """Postaví průjezdy. Pruh, přes jehož konec vede cizí průjezd, zkrátí a zkusí to znovu."""
        self._strom_znacek = shapely.STRtree([Point(z["m"]) for z in self.znacky])
        self._odsunute = set()
        for _ in range(60):
            self.useky = [p | dict(dalsi=[]) for p in self.useky if not p["spojka"]]
            for k in ("zakázaných odbočení", "příliš ostrých odbočení"):
                self.souhrn[k] = 0
            self._postav_prujezdy()
            zkraceno, zrus = False, set()
            for i, j in self._pres_cizi_pruh():
                p = self.useky[j]
                blizko = np.nonzero(shapely.distance(LineString(self.useky[i]["body"]), shapely.points(p["body"])) < VEDLE + 0.1)[0]
                if len(blizko):
                    n = len(p["body"])
                    od_konce, od_zacatku = n - blizko[0], blizko[-1] + 1
                    nejvic = 45 if n * KROK < 300 else 90                    # nájezd na dálnici jde vedle hlavního pruhu dlouho
                    if (n - min(od_konce, od_zacatku)) * KROK > 9 and min(od_konce, od_zacatku) * KROK < nejvic:
                        p["ustoupil"] = p.get("ustoupil", False) or od_konce <= od_zacatku and p["u_cary"]
                        p["body"] = p["body"][:n - od_konce] if od_konce <= od_zacatku else p["body"][od_zacatku:]
                        zkraceno = True
                    elif n * KROK < NEJKRATSI + 6 and not p["u_cary"]:
                        zrus.add(p["ulice"])
            for j in self._pres_zacatek():
                if (len(self.useky[j]["body"]) - 1) * KROK > 9:
                    self.useky[j]["body"] = self.useky[j]["body"][1:]
                    zkraceno = True
            if zrus:
                self._do_krizovatky(zrus)
            elif not zkraceno and not self._odsun_najezdy() and not self._bez_smycek():
                break
        else:
            raise RuntimeError("Zkracování pruhů u křižovatek se neustálilo.")
        # Pruh, ze kterého není kam jet, by auta zablokoval.
        self.slepe = [i for i, p in enumerate(self.useky) if not p["spojka"] and not p["dalsi"] and not p["konci"]]

    def _odsun_najezdy(self):
        """Kde by auto v křižovatce najelo na ostrůvek, navazuje další pruh až o kousek dál, nebo ten předchozí skončí dřív."""
        zmena = False
        for p in [p for p in self.useky if p["spojka"] and p["venku"] > NAJEDE]:
            z, c = self.useky[p["zdroj"]], self.useky[p["dalsi"][0]]
            klic = z["ulice"], z["pruh"], c["ulice"], c["pruh"]
            if klic in self._odsunute or z is c:
                continue
            self._odsunute.add(klic)
            nej = p["venku"] - 0.2, 0, 0
            for konec, zacatek in ODSUNUTI:
                if nej[0] < 0.3 and konec + zacatek > nej[1] + nej[2]:           # stačilo menší
                    break
                a, b = z["body"][:len(z["body"]) - konec], c["body"][zacatek:]
                if min(len(a), len(b)) * KROK > 10 and not (konec and z["u_cary"]):
                    venku = self._tvar_spojky(z, a, b, p["cesta"], z["pruh"])[2]
                    if venku < nej[0] - 0.05:
                        nej = venku, konec, zacatek
            if nej[1] or nej[2]:
                z["body"], c["body"], zmena = z["body"][:len(z["body"]) - nej[1]], c["body"][nej[2]:], True
        return zmena

    def _bez_smycek(self):
        """Kde další pruh začíná vedle konce toho předchozího nebo až za jeho zády, muselo by se auto otočit smyčkou. Předchozí pruh proto skončí dřív."""
        zmena = False
        for p in self.useky:
            if not p["spojka"] or len(p["cesta"]) > 2:
                continue
            z, c = self.useky[p["zdroj"]], self.useky[p["dalsi"][0]]
            v, w = _smery(z["body"])[-1], _smery(c["body"])[0]
            vpred = (c["body"][0] - z["body"][-1]) @ v
            smery = np.vstack([v, _smery(p["body"]), w])
            otoceni = sum(abs(_uhel(a, b)) for a, b in zip(smery[:-1], smery[1:]))
            if vpred < SMYCKA[0] and abs(_uhel(v, w)) < 158 and otoceni - abs(_uhel(v, w)) > SMYCKA[1]:
                n = len(z["body"]) - math.ceil((SMYCKA[0] + 1 - vpred) / KROK)
                if n * KROK > 10:
                    z["body"], z["ustoupil"], zmena = z["body"][:n], z.get("ustoupil", False) or z["u_cary"], True
        return zmena

    def _do_krizovatky(self, ulice):
        """Krátké kusy ulic, na kterých by stojící auto překáželo jiným, přestanou být samostatným pruhem a jen se jimi projíždí."""
        for x in ulice:
            self.vnitrni[x] = self.krivky[x][1]
            del self.pruhy_ulice[x]
        zbyde = [i for i, p in enumerate(self.useky) if not p["spojka"] and p["ulice"] not in ulice]
        nova, self.useky = {i: n for n, i in enumerate(zbyde)}, [self.useky[i] for i in zbyde]
        self.pruhy_ulice = {x: [nova[i] for i in pruhy] for x, pruhy in self.pruhy_ulice.items()}

    def _pres_cizi_pruh(self):
        cary = [LineString(p["body"][:, :2]) for p in self.useky]
        strom = shapely.STRtree(cary)
        dvojice = []
        for i, p in enumerate(self.useky):
            if p["spojka"]:
                z, do = self.useky[p["zdroj"]], self.useky[p["dalsi"][0]]
                vedle = [k for x in (z, do) for k in self.pruhy_ulice[x["ulice"]]]
                dvojice += [(i, int(j)) for j in strom.query(cary[i], predicate="dwithin", distance=VEDLE - 0.15) if not self.useky[j]["spojka"] and j not in vedle and not self._useky_nad_sebou(i, j)]
        return dvojice

    def _pres_zacatek(self):
        """Pruhy, na jejichž začátku by stojící auto překáželo průjezdu do vedlejšího pruhu."""
        zacatky = {j: obrysy(p["body"][:2])[0] for j, p in enumerate(self.useky) if not p["spojka"]}
        cisla, strom = list(zacatky), shapely.STRtree(list(zacatky.values()))
        ven = set()
        for cislo, p in enumerate(self.useky):
            if not p["spojka"]:
                continue
            tvary = obrysy(p["body"])
            for i, n in zip(*strom.query(tvary, predicate="intersects")):
                j = cisla[n]
                if j not in (p["zdroj"], p["dalsi"][0]) and tvary[i].intersection(zacatky[j]).area > 0.02 and not self._useky_nad_sebou(cislo, j):
                    ven.add(j)
        return ven

    def _postav_prujezdy(self):
        for x, pruhy in list(self.pruhy_ulice.items()):
            cesty = [(c, sum(self._zatoceni(a, b) for a, b in zip(c[:-1], c[1:]))) for c in self._cesty(x)]
            cesty = [(c, u) for c, u in cesty if abs(u) < 158 or c[-1][0] == x[0]]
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
            zdroj, cil = self.useky[p["zdroj"]], self.useky[p["dalsi"][0]]
            vedle = p["venku"] > NAJEDE and any(do[j] for j in self.pruhy_ulice[cil["ulice"]] if j != p["dalsi"][0])      # stačí, že se dá dojet do pruhu vedle
            if (p["polomer"] < polomer or abs(p["uhel"]) > uhel or p["venku"] > NAJEDE) and len(zdroj["dalsi"]) > 1 and (do[p["dalsi"][0]] > 1 or vedle):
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

    def _tvar_spojky(self, zdroj, a, b, cesta, k):
        """Nejlepší průjezd z konce pruhu s body `a` na začátek pruhu s body `b`, viz `_nejlepsi_spojka`."""
        p1, v1 = b[0], _smery(b)[0]
        stredy = []
        for y in cesta[1:-1]:
            pruhy = self.vnitrni[y]
            c = pruhy[min(k, len(pruhy) - 1)]
            m = len(c) // 2
            stredy.append((c[m], _smery(c)[m]))
        kousky = zdroj.get("zbytek"), zdroj.get("dal_po_pruhu")
        return self._pamatuj("spojka", _otisk(a[-1], _smery(a)[-1], p1, v1, *(q for s in stredy for q in s), *kousky), lambda: self._nejlepsi_spojka(a, p1, v1, stredy, kousky))

    def _spojka(self, i, j, cesta, uhel, k):
        _, c, venku, r = self._tvar_spojky(self.useky[i], self.useky[i]["body"], self.useky[j]["body"], cesta, k)
        self.useky[i]["dalsi"].append(len(self.useky))
        self.useky.append(dict(body=c, spojka=True, zdroj=i, dalsi=[j], uhel=uhel, venku=venku, polomer=r, hlavni=self.useky[i]["hlavni"] and self.useky[j]["hlavni"], zona=False,
                               konci=False, zacina=False, cesta=cesta, nazev=self.useky[j]["nazev"]))

    def _nejlepsi_spojka(self, a, p1, v1, stredy, kousky):
        """Čára z konce pruhu `a` do bodu p1 ve směru v1: (cena, body, o kolik přečnívá přes obrubník, nejmenší poloměr)."""
        nej = None
        for zbytek in kousky:                                             # kousek po svém pruhu, než se začne zatáčet
            if nej is not None and (zbytek is None or nej[2] < 0.3):        # druhý, delší kousek jen tam, kde by se jinak najelo na ostrůvek
                break
            od = a if zbytek is None else _prevzorkuj(np.vstack([a[-1:], zbytek[1:]]))
            pred, body = [] if zbytek is None else [od], [(od[-1], _smery(od)[-1])] + stredy + [(p1, v1)]
            for ha, hb in ((x, y) for x in (0.38, 0.5, 0.62, 0.3, 0.75) for y in (0.38, 0.5, 0.62, 0.3, 0.75)):
                c = np.vstack([_krivka(p, v, q, w, ha, hb)[(0 if n == 0 else 1):] for n, ((p, v), (q, w)) in enumerate(zip(body[:-1], body[1:]))])
                if stredy:
                    c = _vyhlad(_prevzorkuj(c, 0.5), 4)
                c = _prevzorkuj(np.vstack([*(q[:-1] for q in pred), c]))
                venku = self._presah(c)
                r = _nejmensi_polomer(c) if len(c) > 2 else 99
                cena = venku * 6 + max(0, 5.5 - r) * 1.2 + 0.01 * _delky(c)[-1]
                if nej is None or cena < nej[0]:
                    nej = cena, c, venku, r
        if nej[2] > 0.02:
            c = _prevzorkuj(self._uhni(nej[1]))
            venku, r = self._presah(c), _nejmensi_polomer(c)
            if venku < nej[2] - 0.02 and r > min(nej[3], 3.0) - 0.3:
                nej = nej[0], c, venku, r
        return nej

    # ------------------------------------------------------------ přednosti

    def _prednosti(self):
        """Které průjezdy se kříží a kdo komu dává přednost."""
        for p in self.useky:
            p["kolize"] = []
            if not p["spojka"]:
                p["hodnost"] = 2 if p["hlavni"] else 1
        konci = [i for i, p in enumerate(self.useky) if not p["spojka"] and not p["konci"]]
        strom = cKDTree(np.array([self.useky[i]["body"][-1] for i in konci]))
        for z in self.znacky:                                     # P4 a P6: dej přednost, P2 a P3 jen potvrzují hlavní
            if z["kod"] not in ("P4", "P6", "P2"):
                continue
            nej = None
            for p in (self.useky[konci[m]] for m in sorted(strom.query_ball_point(z["m"], 22))):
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
                if not len(blizko) or self._useky_nad_sebou(i, j):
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

        `krizovatky`: [dict(nazev, spojky, pruhy, vnitrni, stred, faze, cyklus)], `skupiny`: [dict(krizovatka, chodci, cyklus, zacatek, zelena)].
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
            self.krizovatky.append(dict(nazev=nazev, celek=c, celky={c}))
        self._spoj_pulky(celek, hlasy)
        self._parovani_prechodu()
        for k in self.krizovatky:
            self._rozdel_zelenou(k)
        for i, p in enumerate(self.useky):                        # značky přednosti platí, jen když semafor nesvítí
            p["kolize"] = [(j, od, do, self._dava_prednost(i, j)) for j, od, do, _ in p["kolize"]]

    def _spoj_pulky(self, celek, hlasy):
        """Dělená ulice nebo tramvaje uprostřed rozdělí křižovatku na několik míst, kde se auta kříží. Řídí je jeden řadič a patří k sobě.

        Půlka je blízko a buď u ní řadič má smyčky, nebo do ní vede jen krátký kus ulice. Ten je uvnitř křižovatky a světla nemá:
        kdo na něm zůstane stát, dojede, až mu ostatní uvolní cestu (`vnitrni`: pruh → pruhy před křižovatkou, ze kterých se na něj jezdí).
        """
        shluky, pred = {}, {}
        for i, p in enumerate(self.useky):
            if p["spojka"]:
                shluky.setdefault(int(celek[i]), []).append(i)
                pred.setdefault(p["dalsi"][0], []).append(i)
        stredy = {c: np.mean([self.useky[i]["body"][len(self.useky[i]["body"]) // 2, :2] for i in s], 0) for c, s in shluky.items()}
        zdroj = lambda i: self.useky[i]["zdroj"]
        rizeni = {}                                               # má tam semafor co řídit?
        for c, s in shluky.items():
            krizi = len({zdroj(i) for i in s if any(zdroj(j) != zdroj(i) for j, *_ in self.useky[i]["kolize"])}) >= 2
            rizeni[c] = krizi, krizi or any(self.useky[i]["prechody"] for i in s)
        kratke = {}
        for i, p in enumerate(self.useky):
            if not p["spojka"] and p["dalsi"] and i in pred and LineString(p["body"][:, :2]).length < PULKA and p["hodnost"] < 3:
                kam = int(celek[p["dalsi"][0]])
                for j in pred[i]:
                    if int(celek[j]) != kam:
                        kratke.setdefault(kam, set()).add(int(celek[j]))
                        kratke.setdefault(int(celek[j]), set()).add(kam)
        volne = set(shluky) - {k["celek"] for k in self.krizovatky}
        while True:
            navrhy = []
            for n, k in enumerate(self.krizovatky):
                for c in volne:
                    d, h = float(np.hypot(*(stredy[c] - stredy[k["celek"]]))), hlasy[k["nazev"]].get(c, 0)
                    if d < U_RADICE[1] and (rizeni[c][1] and (h >= 2 or h and d < U_RADICE[0]) or rizeni[c][0] and d < U_RADICE[0] and kratke.get(c, set()) & k["celky"]):
                        navrhy.append((-h, d, n, c))
            if not navrhy:
                break
            _, _, n, c = min(navrhy)
            self.krizovatky[n]["celky"].add(c)
            volne.discard(c)
        for k in self.krizovatky:
            k["spojky"] = sorted(i for c in k["celky"] for i in shluky[c])
            uvnitr, zdroje = set(k["spojky"]), sorted({zdroj(i) for c in k["celky"] for i in shluky[c]})
            k["stred"] = np.mean([self.useky[i]["body"][len(self.useky[i]["body"]) // 2, :2] for i in k["spojky"]], 0)
            vnitrni = [i for i in zdroje if i in pred and set(pred[i]) <= uvnitr and LineString(self.useky[i]["body"][:, :2]).length < PULKA and self.useky[i]["hodnost"] < 3]
            k["pruhy"], k["vnitrni"] = [i for i in zdroje if i not in vnitrni], {}
            for i in vnitrni:
                odkud, znam, fronta = set(), {i}, [i]
                while fronta:
                    for q in {zdroj(j) for j in pred[fronta.pop()]} - znam:
                        znam.add(q)
                        (fronta.append if q in vnitrni else odkud.add)(q)
                k["vnitrni"][i] = odkud
                self.useky[i]["hodnost"] = -1                     # pouští všechny, kdo mají zelenou

    def _parovani_prechodu(self):
        """Přechod přes dělenou ulici jsou v datech dva za sebou: `pokracuje` = {konec: číslo druhého}."""
        konce = [(n, konec, q[konec], (q[konec] - q["stred"]) / np.hypot(*(q[konec] - q["stred"]))) for n, q in enumerate(self.prechody) for konec in ("od", "do")]
        for q in self.prechody:
            q["pokracuje"] = {}
        if not konce:
            return
        strom = cKDTree(np.array([k[2] for k in konce]))
        for n, konec, b, ven in konce:
            u_nej = sorted((float(np.hypot(*(konce[j][2] - b))), konce[j][0]) for j in strom.query_ball_point(b, OSTRUVEK)
                           if konce[j][0] != n and ven @ konce[j][3] < -0.85 and abs((konce[j][2] - b) @ _vpravo(ven)) < 2.5)
            if u_nej:
                self.prechody[n]["pokracuje"][konec] = u_nej[0][1]

    def _spolu(self, a, b):
        """Můžou mít dva pruhy z různých ulic zelenou zároveň? Ano, když se nekříží, když souběžně jedoucí jen míří do téže ulice nebo když jeden odbočuje a dá protijedoucímu přednost."""
        if self.useky[a]["ulice"] == self.useky[b]["ulice"]:
            return True
        va, vb = (_smery(self.useky[i]["body"])[-1] for i in (a, b))
        for i in self.useky[a]["dalsi"]:
            for j, *_ in self.useky[i]["kolize"]:
                if self.useky[j]["zdroj"] != b or va @ vb > 0.75 and self.useky[i]["dalsi"] == self.useky[j]["dalsi"]:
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
        snesou = lambda a, b: all(self._spolu(x, y) and self._spolu(y, x) for x in a for y in b)
        smi = [[snesou(a, b) for b in prijezdy] for a in prijezdy]
        stred = [[i for i, odkud in k["vnitrni"].items() if odkud & set(a)] for a in prijezdy]      # přes střed křižovatky
        ceka = [[not snesou(s, b) for b in prijezdy] for s in stred]                                 # kdo by uprostřed zůstal stát, dokud mají druzí zelenou

        def rozdeleni(zbyva, nejvic):                             # všechny způsoby, jak příjezdy rozdělit do nejvýš tolika skupin, které se snesou
            if not zbyva:
                yield []
                return
            if not nejvic:
                return
            a, dal = zbyva[0], [x for x in zbyva[1:] if smi[zbyva[0]][x] and smi[x][zbyva[0]]]
            for maska in range(2 ** len(dal)):
                s = [a] + [x for m, x in enumerate(dal) if maska >> m & 1]
                if all(smi[x][y] for x in s for y in s):
                    for d in rozdeleni([x for x in zbyva if x not in s], nejvic - 1):
                        yield [s] + d

        kolik = next(n for n in range(1, len(prijezdy) + 1) if next(rozdeleni(list(range(len(prijezdy))), n), None))
        faze = min(rozdeleni(list(range(len(prijezdy))), kolik), key=lambda f: sum(ceka[x][y] for s in f for x in s for y in s))
        uhel = lambda i: math.atan2(*(self.useky[i]["body"][-1, :2] - k["stred"])[::-1])
        faze = [[i for a in f for i in prijezdy[a]] for f in sorted(faze, key=lambda f: uhel(prijezdy[f[0]][0]))]        # zelená jde kolem dokola

        prechody, pres = {}, {}                                   # přechod → ve kterých fázích po něm auta jen odbočují, a kolik průjezdů v nich přes něj vede

        def prejede(p, n, s):
            prechody.setdefault(n, set(range(len(faze))))
            ve_fazich = {f for f, pruhy in enumerate(faze) if self._odkud(k, p) & set(pruhy)}
            pres.setdefault(n, Counter()).update(ve_fazich)
            if abs(p["uhel"]) < ODBOCUJE or s < p["delka"] / 2:
                prechody[n] -= ve_fazich

        for i in k["spojky"]:
            for n, s in self.useky[i]["prechody"]:
                prejede(self.useky[i], n, s)
        k["za"] = []                                              # přechod, na který auto najede až kousek za křižovatkou: [(průjezd, přechod)]
        for i in k["spojky"]:
            ven = self.useky[self.useky[i]["dalsi"][0]]
            for n, s in ven["prechody"]:
                if s < ZA_STOPCAROU and (n in prechody or any(m in prechody for m in self.prechody[n]["pokracuje"].values())):
                    k["za"].append((i, n))
        for i, n in k["za"]:
            prejede(self.useky[i], n, math.inf)
        sirky, s_kym = {n: sum(self.prechody[n]["sirky"]) for n in prechody}, {}
        for n in sorted(prechody):                                # uprostřed není kam postavit světla ani sebe: obě půlky mají jedna světla a přechází se naráz
            for konec, m in self.prechody[n]["pokracuje"].items():
                if n < m and m in prechody and n not in s_kym and m not in s_kym:
                    mezera = min(np.hypot(*(self.prechody[n][konec] - self.prechody[m][b])) for b in ("od", "do"))
                    if mezera < MALY_OSTRUVEK or not self.mapa.je_kam(self.prechody[n][konec]):
                        s_kym[n], s_kym[m] = n, n
                        prechody[n] &= prechody.pop(m)
                        pres[n].update(pres.pop(m))
                        sirky[n] = float(max(np.hypot(*(self.prechody[n][a] - self.prechody[m][b])) for a in ("od", "do") for b in ("od", "do")))
        for n, f in prechody.items():                             # auta přes něj jen odbočují: i tak se zelená střídá, vynechá fázi, ve které jich odbočuje nejvíc
            if len(f) == len(faze):
                f.discard(max(sorted(f), key=lambda x: pres[n][x]))
        vyklizeni = {n: (sirky[n] + 2.0) / CHUZE + 1.0 for n in prechody}
        jen_lide = any(not f for f in prechody.values())          # přes některou silnici se jinak nedostanou: fáze jen pro chodce
        delky = [NEJKRATSI_ZELENA if len(faze) + jen_lide > 3 else ZELENA] * len(faze)
        if jen_lide:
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
        for m, n in s_kym.items():
            self.prechody[m]["semafor"] = self.prechody[n]["semafor"]
        k["prechody"] = sorted(set(rady) | set(s_kym))

    @staticmethod
    def _odkud(k, p):
        """Pruhy se světly, ze kterých auta na průjezd p přijíždějí, i když jedou přes střed křižovatky."""
        return k["vnitrni"].get(p["zdroj"], {p["zdroj"]})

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
            p["body"] = np.column_stack([b, self.mapa.vysky(b, v, self._cisla(p))])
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
        # Stopčára před přechodem uprostřed ulice: auta, která pouští lidi, zastaví už u ní.
        carami, self.u_prechodu = shapely.STRtree([s["cara"] for s in self.mapa.stopcary]), {}
        for i, p in enumerate(self.useky):
            p["prechody"].sort(key=lambda x: x[1])
            p["pred_prechodem"] = {}
            if not p["prechody"]:
                continue
            for n, s in self._pres_stopcary(p, carami):
                za = [(m, t - s) for m, t in p["prechody"] if 0.5 < t - s < ZA_STOPCAROU]
                if za:
                    m, dal = za[0]
                    p["pred_prechodem"][m] = max(dal + PRED_CAROU - ZASTAVI, 0.0)
                    self.u_prechodu[i, n] = max(ZASTAVI - dal, PRED_CAROU) - STOPCARA / 2 + 0.1     # kolik metrů před čárou auto stojí
            if p["spojka"]:                                           # přechod hned za koncem pruhu: lidi auto pouští ze svého místa u čáry, ne předkem za ní
                m, s = p["prechody"][0]
                dal = s + self.useky[p["zdroj"]].get("stop", 0.0) - 2.38
                if 0 < dal - p["pred_prechodem"].get(m, 0.0) < 2.5:
                    p["pred_prechodem"][m] = dal

    # ------------------------------------------------------------ kontrola

    def stopcary(self):
        """Jak auta zastavují u skutečných stopčar: [(číslo stopčáry, pruh, kolik metrů před ní stojí předek auta)], záporně za ní."""
        vysledek, strom = [], shapely.STRtree([s["cara"] for s in self.mapa.stopcary])
        for i, p in enumerate(self.useky):
            if p["spojka"] or p["konci"]:
                continue
            b, v = p["body"][-1, :2], _smery(p["body"])[-1]
            for n in np.sort(strom.query(Point(b), predicate="dwithin", distance=32)).tolist():
                s = self.mapa.stopcary[n]
                a, c = np.array(s["cara"].coords[0]), np.array(s["cara"].coords[-1])
                u, kolmo = (c - a) / np.hypot(*(c - a)), s["smer"]
                dal = (a - b) @ np.array([-u[1], u[0]]) / (v @ np.array([-u[1], u[0]]))      # kolik zbývá od konce pruhu k čáře
                stranou = (b + v * dal - a) @ u
                if v @ kolmo > 0.7 and -1.2 < stranou < np.hypot(*(c - a)) + 1.2 and -25 < dal < 25:
                    vysledek.append((n, i, float(dal - STOPCARA / 2 + 0.1 + p.get("stop", 0.0))))
        return vysledek

    def _pres_stopcary(self, p, strom):
        """Stopčáry, které úsek přejíždí ve směru jízdy: [(číslo, kolik metrů od jeho začátku)]."""
        cara, ven = LineString(p["body"][:, :2]), []
        for n in np.sort(strom.query(cara, predicate="intersects")).tolist():
            s = self.mapa.stopcary[n]
            q = cara.intersection(s["cara"])
            if not q.is_empty and _bod(cara, cara.project(q.centroid))[1][0] @ s["smer"] > 0.7:
                ven.append((n, cara.project(q.centroid)))
        return ven

    def _spatne_stopcary(self):
        """Stopčáry, přes které se jezdí, a přitom u nich auto nestojí tam, kde má: [(číslo, úsek, proč)].

        Nepočítají se ty, u kterých ve hře není proč zastavit (`self.stopcar_bez_duvodu`): uprostřed ulice, kde ji nic nekříží (třeba výjezd tramvají),
        uvnitř křižovatky složené z několika blízkých, na kterou auta čekají už před ní, a ta, u které by stojící auto zavíralo výjezd z jiné ulice.
        """
        vsechny, strom = self.stopcary(), shapely.STRtree([s["cara"] for s in self.mapa.stopcary])
        dobre = {(n, i) for n, i, d in vsechny if 0 < d < 1.5} | {(n, i) for (i, n), d in self.u_prechodu.items() if 0 < d < 1.5}
        u_cary, spatne, bez = {n for n, _ in dobre}, [], set()
        for i, p in enumerate(self.useky):
            for n, s in self._pres_stopcary(p, strom):
                if (n, i) in dobre:
                    continue
                if not p["spojka"]:
                    if p["delka"] - s < ZA_STOPCAROU and not p["konci"] or any(0.5 < t - s < ZA_STOPCAROU for _, t in p["prechody"]):
                        spatne.append((n, i, "auto zastaví až za ní"))
                    else:
                        bez.add(n)
                elif n not in u_cary:
                    if s < U_SEBE_CARY + 1 and any(k == p["zdroj"] for _, k in dobre):
                        continue                                           # auto stojí u té těsně před ní
                    z_boku = _smery(self.useky[p["zdroj"]]["body"])[-1] @ self.mapa.stopcary[n]["smer"] < 0.3      # čára patří autům na ulici, na kterou se teprve vjíždí
                    if s < 8 and not z_boku and not self.useky[p["zdroj"]].get("ustoupil"):
                        spatne.append((n, i, "auto zastaví daleko před ní"))
                    else:
                        bez.add(n)
        for n, i, d in vsechny:                                    # druhý ze souběžných pruhů, ne pruh, ze kterého se k čáře teprve přijíždí
            if n in u_cary and not 0 < d < 1.5 and not any((n, k) in dobre for j in self.useky[i]["dalsi"] for k in self.useky[j]["dalsi"]):
                spatne.append((n, i, f"auto stojí {d:.1f} m před ní"))
        self.stopcar_bez_duvodu = sorted(bez - u_cary)
        return spatne

    def _proti_sipkam(self):
        """Šipky na vozovce, u kterých vedou jen pruhy opačným směrem."""
        cary = shapely.STRtree([LineString(p["body"][:, :2]) for p in self.useky if not p["spojka"] or abs(p["uhel"]) < 45])      # kdo přes šipku jen odbočuje, proti ní nejede
        spatne = []
        for b, v, _ in self.mapa.sipky:
            u_ni = [cary.geometries[i] for i in cary.query(Point(b), predicate="dwithin", distance=1.7)]
            if u_ni and all(_bod(c, c.project(Point(b)))[1][0] @ v < 0.3 for c in u_ni):
                spatne.append(np.round(b).astype(int).tolist())
        return spatne

    def zkontroluj(self):
        """[(název, hodnota, jednotka, mez, vysvětlení)]"""
        vsechny = [obrysy(p["body"]) for p in self.useky]
        venku = max(self._presah(p["body"]) for p in self.useky)
        m = self.mapa
        auta = [*zip(m.obrysy, m.vyska(*shapely.get_coordinates(shapely.centroid(m.obrysy)).T))]
        stoji = [(*(s["misto"] + n), s["z"]) for s in m.sloupky for n in s["nohy"]] + [(*s["misto"], s["z"]) for s in m.semafory] + \
                [k[:3] for m, kusy in self.mapa.kusy.items() if m in SLOUPY for k in kusy]
        tvary, vysky = zip(*auta, *((Point(x, y).buffer(0.12), z) for x, y, z in stoji))
        prekazky = shapely.STRtree(tvary)
        srazky = {int(j) for p, o in zip(self.useky, vsechny) for i, j in prekazky.query(o, predicate="intersects").T if abs(p["body"][i, 2] - vysky[j]) < PATRO}
        schod = max(float(np.abs(np.diff(p["body"][:, 2])).max()) for p in self.useky)
        return [
            ("Ulice přerušené na hranici čtverců", len(self.mapa.preruseno), "ulic", 0, "Ulic, které na hranici dvou čtverců končí a v sousedním nepokračují."),
            ("Pruhy příliš blízko u sebe", len(self._u_sebe()), "dvojic", 0, f"Pruhů, mezi kterými je méně než {VEDLE} m."),
            ("Průjezdy přes cizí pruh", len(self._pres_cizi_pruh()), "dvojic", 0, "Průjezdů křižovatkou, které zasahují do pruhu, se kterým nesouvisejí."),
            ("Auta mimo vozovku", venku * 100, "cm", 60, "O kolik nejvíc projíždějící auto přečnívá přes obrubník."),
            ("Pruhy přes zaparkovaná auta a sloupky", len(srazky), "kusů", 0, "Zaparkovaných aut, lamp a značek, do kterých by projíždějící auto narazilo."),
            ("Pruhy skrz zdi", len(self._skrz_zdi()), "úseků", 0, "Pruhů a průjezdů křižovatkou, na kterých by auto projelo stěnou domu, zdí nebo pilířem mostu."),
            ("Pruhy bez pokračování", len(self.slepe), "pruhů", 0, "Pruhů, ze kterých auto nemá kam jet."),
            ("Stopčáry, před kterými auta nezastaví", len(self._spatne_stopcary()), "čar", 0, "Skutečných stopčar na ulicích s provozem, za kterými by auto zastavilo pozdě, nebo víc než 1,5 m před nimi. "
             f"Nepočítá se {len(self.stopcar_bez_duvodu)} čar, u kterých ve hře není proč stát."),
            ("Šipky proti směru jízdy", len(self._proti_sipkam()), "šipek", 0, "Skutečných šipek na vozovce, přes které auta jezdí jen opačným směrem."),
            ("Schody na pruzích", schod * 100, "cm", 25, f"Největší výškový rozdíl mezi dvěma body pruhu ({KROK} m)."),
            ("Zelená kolizním směrům zároveň", self._kolizni_zelena(), "dvojic", 0, "Dvojic průjezdů nebo průjezdů a přechodů, které se kříží, jeden druhému nedává přednost a přitom mají zelenou naráz."),
            ("Nejdelší červená", max((s["cyklus"] - s["zelena"] for s in self.skupiny), default=0), "s", 60, "Jak dlouho se u semaforu nejdéle čeká na zelenou."),
        ]

    def _skrz_zdi(self):
        """[(úsek, první místo, kde auto zavadí o zeď)]"""
        ven = []
        for i, p in enumerate(self.useky):
            b = p["body"]
            if b.shape[1] == 2:                           # výšky dostanou pruhy až v _rychlosti
                b = np.column_stack([b, self.mapa.vysky(b, _smery(b), self._cisla(p))])
            t = np.arange(0, len(b) - 0.75, 0.25).clip(0, len(b) - 1)                                 # hustěji, než jsou body pruhu
            b = np.column_stack([np.interp(t, np.arange(len(b)), x) for x in b.T])
            zasah = self.mapa.ve_zdi(b, AUTO[1] / 2 + 0.05)
            if zasah.any():
                ven.append((i, b[zasah.argmax(), :2]))
        return ven

    def _kolizni_zelena(self):
        """Projde celý cyklus každé křižovatky po čtvrt vteřině, nezávisle na tom, jak fáze vznikly."""
        spatne = set()
        for k in self.krizovatky:
            for cas in np.arange(0, k["cyklus"], 0.25):
                jede = lambda i: any(self.svetlo(self.skupiny[self.useky[z]["semafor"]], cas) in (3, 4) for z in self._odkud(k, self.useky[i]))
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
                    for n, s in p["prechody"] + [(n, math.inf) for x, n in k["za"] if x == i]:
                        if self.svetlo(self.skupiny[self.prechody[n]["semafor"]], cas) == 3 and (abs(p["uhel"]) < ODBOCUJE or s < p["delka"] / 2):
                            spatne.add((i, -1 - n))
        return len(spatne)

    def pocty(self):
        return dict(jizdnich_pruhu=sum(not p["spojka"] for p in self.useky), prujezdu_krizovatkami=sum(p["spojka"] for p in self.useky),
                    pruhu_km=round(sum(p["delka"] for p in self.useky if not p["spojka"]) / 1000, 1), mist_pro_prechazeni=len(self.prechody),
                    jednosmerek=sum(o["smer"] != 0 and not o["hlavni"] for o in self.osy), krizovatek_se_semafory=len(self.krizovatky),
                    prechodu_se_semafory=sum(s["chodci"] for s in self.skupiny))
