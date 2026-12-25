"""Vybavení ulic: lampy, dopravní značky, semafory, lavičky, koše a zaparkovaná auta.

Skutečné jsou polohy lamp a značek i nápisy na značkách (otevřená data Plzně). Šířka vozovky je místy jen odhad,
proto je někdy potřeba je kousek posunout. Kam se značka dívá, data neříkají: dopočítá se z polohy dodatkové tabulky a ze směru
jízdy. Odhad jsou druhy lamp, všechny lavičky a koše a to, kde zrovna parkuje auto. Stejné zadání dá vždy stejný výsledek.
Souřadnice jsou místní metry: x = východ, y = jih, z = výška nad počátkem.
"""
import json
import math
import re
import zlib
from collections import Counter

import numpy as np
import pyogrio.raw
import rasterio.features
import shapely
from affine import Affine
from scipy.ndimage import distance_transform_edt
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import nearest_points, unary_union

from . import glb, povrchy, vozovky
from .budovy import STAZENI
from .nastaveni import SUROVA
from .povrchy import STRED_MESTA, mistni
from .souradnice import jtsk_na_utm, ramecek_jtsk
from .stahovani import stahni
from .vodorovne import stahni_vse as stahni_vodorovne
from .znaceni import _bod

LAMPY, ZNACKY = (372, "svetelna_mista", "svetelnamista.shp"), (10, "svisle_znaceni", "dz_svisle_pnt.shp")
SMYCKY = (402, "dopravni_detektory", "dopravnidetektory.shp")       # detektory ve vozovce a k nim číslo křižovatky se semafory
KROK = 0.25                      # metrů na políčko mapy volných míst
OD_OBRUBNIKU = 0.35              # nejmenší vzdálenost sloupku od vozovky
NEJVETSI_POSUN = 4.0             # dál od skutečného místa už lampu ani značku neposouváme
NA_JEDNOM_STOZARU = 3.0          # světla blíž u sebe patří na společný stožár
V_JEDNOM_SLOUPKU = 2.75          # město kreslí značky z jednoho sloupku nad sebe zhruba po 2,4 m
DOSAH_STARTU = 12.0              # kolem začátku hry a hráčova auta zůstane volno
AUTO = (4.40, 1.74)              # obrys zaparkovaného auta bez zrcátek
NEROVNO = 0.05         # auto nezaparkuje tam, kde by mu kolo viselo ve vzduchu výš než tolik metrů
OBSAZENO = {"podelne": 0.74, "kostky": 0.5, "V10a": 0.74, "V10b": 0.62, "V10c": 0.66, "vyhrazene": 0.25}
KAROSERIE = ("auto_radbuza", "auto_berounka", "auto_mze", "auto_uslava")
CETNOST = (0.34, 0.26, 0.26, 0.14)
# Skutečné firmy ve hře nejsou, stejně jako značky aut. Úřady, policie, řeky a místa zůstávají.
FIRMY = re.compile(r"a\. ?s\.|s\. ?r\. ?o\.|\bKB\b|KOMERČNÍ BANK|BANK\b|\bVZP\b|\bfy\b|FIRMY|\bODS\b|Advokátní|AIMTEC|Worley|ANECT|OPTIMIA|VIKTORIA|SOKOL|"
                   r"PARKING PLZEŇ|INSIDE|RADOVÁNEK|č\. ?p\.|HOTEL \w|HOTELU|PENZION", re.I)
SLOUPY = ("lampa_silnicni", "lampa_ulicni", "lampa_historicka", "lampa_parkova")


def stahni_vse():
    for cislo, jmeno, _ in (LAMPY, ZNACKY, SMYCKY):
        stahni(STAZENI.format(cislo), SUROVA / "plzen" / f"{jmeno}.zip", typ=b"PK")
    stahni_vodorovne()


def _body(pilot, sada):
    """Body z otevřených dat města uvnitř mapy: (souřadnice, {sloupec: hodnoty})."""
    stahni_vse()
    cesta = f"/vsizip/{(SUROVA / 'plzen' / (sada[1] + '.zip')).as_posix()}/{sada[2]}"
    popis, _, tvary, pole = pyogrio.raw.read(cesta, bbox=tuple(ramecek_jtsk(pilot)))
    b = shapely.get_coordinates(shapely.from_wkb(tvary))
    b = np.column_stack(pilot.mistni(*(np.asarray(v) for v in jtsk_na_utm(b[:, 0], b[:, 1]))))
    uvnitr = np.abs(b).max(1) < pilot.velikost_m / 2 - 1
    return b[uvnitr], {n: h[uvnitr] for n, h in zip(popis["fields"], pole)}


def bez_firem(kod, text):
    """Nápis bez jména skutečné firmy: místo něj obecné vyhrazení."""
    if not text or not FIRMY.search(text):
        return text
    if kod[:3] == "IZ6":
        return re.sub(r",?\s*vozidla FIRMY.*", "", text, flags=re.I)
    if text.upper().startswith("MIMO"):
        return "MIMO DOPRAVNÍ OBSLUHY"
    if re.search("HOTEL|PENZION", text, re.I):
        return "HOTEL"
    return "RÉSERVÉ" if kod == "IP12" else "VYHRAZENO"


def _nahoda(x, y, k=0):
    return np.random.default_rng(zlib.crc32(f"{x:.1f}/{y:.1f}/{k}".encode()))


def _vpravo(v):
    """Směr doprava pro toho, kdo jde ve směru v (y míří na jih)."""
    return np.array([-v[1], v[0]])


def obrys(x, y, smer, delka=AUTO[0], sirka=AUTO[1]):
    v = np.array([math.cos(math.radians(smer)), math.sin(math.radians(smer))])
    a, b, s = v * delka / 2, _vpravo(v) * sirka / 2, np.array([x, y])
    return Polygon([s - a - b, s + a - b, s + a + b, s - a + b])


class Vybaveni:
    """`kusy`: {model: [(x, y, z, otočení, předklon, náklon ve stupních)]}, `sloupky`: značky, každý sloupek zvlášť."""

    def __init__(self, pilot, povrch, linie, mosty, budovy, ostatni, zem, znaceni, porost):
        self.pilot, self.povrch, self.mosty, self.zem, self.znaceni = pilot, povrch, mosty, zem, znaceni
        self.pul = pilot.velikost_m / 2
        self.start = np.array([pilot.start_x, pilot.start_y])
        self.domy = povrchy.pudorysy(pilot, budovy)
        self.jizdni = unary_union([znaceni.jizdni, znaceni.na_mostech])
        s_vozovkou = [m for m, _ in povrch.vozovka_na_mostech]
        self.desky = [(m, mistni(pilot, m.deska)) for m in mosty if any(m is q for q in s_vozovkou)]
        # Zábradlí a zdi bývají samostatné objekty: kde nad mostovkou něco stojí, sloupek být nemůže.
        self.na_deskach = {id(m): [o for o in ostatni if len(o.strechy) and mistni(pilot, vozovky._pudorys(o)).intersects(g)] for m, g in self.desky}
        self.podjezdy = [mistni(pilot, m.deska) for m in mosty if not any(m is q for q in s_vozovkou)]       # železniční mosty a lávky
        self.pruhy = unary_union([o["cara"].buffer(o["sirka"] / 2 - 0.15, cap_style="flat") for o in povrch.osy])
        shapely.prepare(self.pruhy)
        self.osy = [o for o in povrch.osy if o["nazev"] or o["hlavni"]]
        self.strom_os = shapely.STRtree([o["cara"] for o in self.osy])
        self.kusy, self.sloupky, self.semafory, self.obsazeno, self.souhrn = {}, [], [], [], Counter()
        self._volna_mista(ostatni, porost)
        self._lampy(budovy)
        self._znacky()
        self._lavicky(linie)
        self._auta()

    # ------------------------------------------------------------ kde se smí stát

    def _rastr(self, tvary):
        n = int(2 * self.pul / KROK)
        tvary = [g for g in tvary if not g.is_empty]
        return rasterio.features.rasterize([(g, 1) for g in tvary], (n, n), transform=Affine(KROK, 0, -self.pul, 0, KROK, -self.pul), dtype="uint8") > 0

    def _volna_mista(self, ostatni, porost):
        d = self.povrch.podle_druhu
        self.vozovky = unary_union([d[k] for k in ("vozovka", "vozovka_kostky", "parkoviste") if k in d] + [self.znaceni.na_mostech])
        shapely.prepare(self.vozovky)
        self.k_parkovani = unary_union([self.vozovky, self.znaceni.plocha_stani.buffer(0.2)])
        shapely.prepare(self.k_parkovani)
        koleje = [d[k] for k in ("voda", "tramvaj", "kolejiste") if k in d]
        stavby = [mistni(self.pilot, vozovky._pudorys(o)) for o in ostatni if len(o.strechy)]
        self.stromy = [Point(s["x"], s["y"]) for s in porost if s["druh"] != "ker"]
        self.zakaz = self._rastr([self.vozovky.buffer(OD_OBRUBNIKU), self.znaceni.plocha_stani.buffer(0.2)] + [g.buffer(0.35) for g in koleje] + self.podjezdy + [g.buffer(0.25) for g in self.domy + stavby] + [s.buffer(0.55) for s in self.stromy])
        self.dalka, self.nejblizsi = distance_transform_edt(self.zakaz, return_indices=True)
        self.dalka *= KROK
        # Jak daleko je volno, když se políčko samo počítá jako volné: kvůli lavičkám.
        self.volno = distance_transform_edt(~self.zakaz) * KROK

    def _policko(self, b):
        return tuple(np.clip(((np.asarray(b)[::-1] + self.pul) / KROK).astype(int), 0, self.zakaz.shape[0] - 1))

    def _na_moste(self, b):
        for m, deska in self.desky:
            if shapely.contains_xy(deska, *b):
                return m, deska
        return None

    def _misto_na_moste(self, b, m, deska):
        """Chodník na mostě: mimo vozovku a ne na zábradlí. Vrátí (bod, výška) nebo None."""
        chodnik = deska.buffer(-0.3).difference(self.znaceni.na_mostech.buffer(0.2))
        if chodnik.is_empty:
            return None
        b = np.array(nearest_points(chodnik, Point(b))[0].coords[0])
        osa = mistni(self.pilot, m.osa)
        na_ose = np.array(osa.interpolate(osa.project(Point(b))).coords[0])
        vrsek = lambda objekty, q: float(vozovky.vyska_mostovky(objekty, *(np.atleast_1d(v) for v in self.pilot.z_mistnich(*q)))[0]) - self.pilot.vyska_pocatku_m
        vyska = lambda q: vrsek(m.objekty, q)
        prekazka = lambda q: max(vrsek(self.na_deskach[id(m)], q + d) for d in np.array([[0, 0], [.12, 0], [-.12, 0], [0, .12], [0, -.12]]))
        for _ in range(5):
            if shapely.contains_xy(self.znaceni.na_mostech.buffer(0.15), *b):
                return None
            z, z0 = vyska(b), vyska(na_ose)
            zem = float(self.zem.vyska(*b)[0])
            if np.isfinite(z) and np.isfinite(z0) and abs(z - z0) < 0.35 and prekazka(b) < z + 0.1 and (z > zem + 1 or not self.zakaz[self._policko(b)]):
                return b, max(z, zem)
            b = b + (na_ose - b) / max(np.hypot(*(na_ose - b)), 1e-6) * 0.3
        return None

    def _postav(self, b, nejdal=NEJVETSI_POSUN, odstup=0.6):
        """Najde místo pro sloupek co nejblíž zadanému bodu. Vrátí (bod, výška) nebo None."""
        b = np.array(b, float)
        most = self._na_moste(b)
        if most:
            q = self._misto_na_moste(b, *most)
            if q is None or np.hypot(*(q[0] - b)) > nejdal or self._blizko(q[0], odstup):
                return None
        else:
            r, s = self._policko(b)
            if self.dalka[r, s] > nejdal:
                return None
            if self.zakaz[r, s]:
                r, s = (int(v[r, s]) for v in self.nejblizsi)
                b = np.array([s + 0.5, r + 0.5]) * KROK - self.pul
            if self._blizko(b, odstup):
                b = next((q for d in (0.7, 1.0, 1.4) for u in range(12)
                          for q in [b + d * np.array([math.cos(u * math.pi / 6), math.sin(u * math.pi / 6)])]
                          if not self.zakaz[self._policko(q)] and not self._blizko(q, odstup)), None)
                if b is None:
                    return None
            if self._na_moste(b):
                return None
            q = b, float(self.zem.vyska(*b)[0])
        self.obsazeno.append(q[0])
        return q

    def _blizko(self, b, odstup):
        return bool(self.obsazeno) and np.hypot(*(np.array(self.obsazeno) - b).T).min() < odstup

    def _osa(self, b):
        """Nejbližší ulice: (ulice, bod na ose, směr osy, vzdálenost doprava od osy)."""
        o = self.osy[self.strom_os.nearest(Point(b))]
        q, v = _bod(o["cara"], o["cara"].project(Point(b)))
        return o, q[0], v[0], float((b - q[0]) @ _vpravo(v[0]))

    def _pridej(self, model, b, z, smer, predklon=0.0, naklon=0.0):
        self.kusy.setdefault(model, []).append(tuple(round(float(v), 3) for v in (b[0], b[1], z, smer % 360, predklon, naklon)))

    def _druh(self, b):
        return next((d for d, g in self.povrch.podle_druhu.items() if shapely.contains_xy(g, *b)), "")

    # ------------------------------------------------------------ lampy

    def _steny(self, budovy):
        """Svislé stěny domů: začátek, konec, výška spodku a vršku a směr ven."""
        steny = []
        for o in budovy:
            dum = povrchy.pudorys(o, self.pilot)
            shapely.prepare(dum)
            for od, pocet, _, stena in o.kusy:
                if not stena:
                    continue
                b = o.body[od:od + pocet]
                p = np.column_stack(self.pilot.mistni(b[:, 0], b[:, 1]))
                i = np.argmax(np.hypot(*(p - p[0]).T))
                j = np.argmax(np.hypot(*(p - p[i]).T))
                if np.hypot(*(p[j] - p[i])) < 1.2:
                    continue
                n = _vpravo((p[j] - p[i]) / np.hypot(*(p[j] - p[i])))
                stred = (p[i] + p[j]) / 2
                venku = [not shapely.contains_xy(dum, *(stred + n * q)) for q in (0.4, -0.4)]
                if venku[0] != venku[1]:
                    steny.append((p[i], p[j], b[:, 2].min() - self.pilot.vyska_pocatku_m, b[:, 2].max() - self.pilot.vyska_pocatku_m, n if venku[0] else -n))
        return steny

    def _lampy(self, budovy):
        mista, data = _body(self.pilot, LAMPY)
        druhy = data["OBJEKT"]
        steny = self._steny(budovy)
        strom = shapely.STRtree([shapely.LineString([s[0], s[1]]) for s in steny])
        lampy = np.isin(druhy, ["VO_lampa na stožáru", "VO_lampa na objektu"])
        mista, druhy = mista[lampy], druhy[lampy]
        self.lamp_v_datech, hotove = len(mista), []
        for b, druh in zip(mista, druhy):
            if hotove and np.hypot(*(np.array(hotove) - b).T).min() < NA_JEDNOM_STOZARU:       # stožár s více světly
                self.souhrn["světel na společném stožáru"] += 1
                continue
            hotove.append(b)
            v_centru = np.hypot(*(b - self.start)) < STRED_MESTA
            # Lampa „na objektu“, u kterého žádný dům není (zídka, plot, přístřešek), dostane sloup.
            if druh == "VO_lampa na objektu" and self._lampa_na_dome(b, steny, strom, v_centru):
                self.souhrn["lamp na domech"] += 1
            elif druh in ("VO_lampa na stožáru", "VO_lampa na objektu"):
                ok = self._lampa_na_stozaru(b, v_centru)
                self.souhrn["lamp na stožáru" if ok else "lamp vynecháno"] += 1

    def _lampa_na_dome(self, b, steny, strom, v_centru):
        for i in sorted(strom.query(Point(b).buffer(5), predicate="intersects"), key=lambda i: Point(b).distance(strom.geometries[i])):
            a, c, dole, nahore, ven = steny[i]
            d = (c - a) / np.hypot(*(c - a))
            t = np.clip((b - a) @ d, 0.5, np.hypot(*(c - a)) - 0.5)
            q = a + d * t
            pata = float(self.zem.vyska(*(q + ven * 0.6))[0])
            vyska = min(4.3 if v_centru else 6.0, nahore - 0.5 - pata)
            if vyska < 3.0 or pata + vyska < dole + 0.5 or any(shapely.contains_xy(g, *(q + ven * 1.0)) for g in self.domy_u(q)):
                continue
            self._pridej("lampa_nastenna_historicka" if v_centru else "lampa_nastenna", q, pata + vyska, math.degrees(math.atan2(ven[1], ven[0])))
            return True
        return False

    def domy_u(self, b):
        if not hasattr(self, "_strom_domu"):
            self._strom_domu = shapely.STRtree(self.domy)
        return [self.domy[i] for i in self._strom_domu.query(Point(b).buffer(2))]

    def _lampa_na_stozaru(self, b, v_centru):
        m = self._postav(b)
        if m is None:
            return False
        q, z = m
        o, na_ose, _, _ = self._osa(q)
        dal, druh = np.hypot(*(na_ose - q)), self._druh(q)
        od_vozovky = self.vozovky.distance(Point(q))
        if od_vozovky > 5.0 and druh in ("trava", "mlat", "cesta_asfalt", "cesta_dlazba", "sterk") or dal > 40:
            model = "lampa_parkova"
        elif v_centru and druh in ("namesti", "chodnik_centrum") and not o["hlavni"]:
            model = "lampa_historicka"
        else:
            model = "lampa_silnicni" if o["hlavni"] and dal < 16 else "lampa_ulicni"
        smer = na_ose - q if dal > 0.5 else np.array([1.0, 0])
        self._pridej(model, q, z - 0.01, math.degrees(math.atan2(smer[1], smer[0])))
        return True

    # ------------------------------------------------------------ dopravní značky

    def _smer_jizdy(self, b, kody):
        """Kterým směrem jede řidič, kterému značka patří."""
        if kody & {"P4", "P6"}:                     # dej přednost a stopka patří vedlejší ulici, která tu do křižovatky přichází
            nej = None
            for i in self.strom_os.query(Point(b).buffer(16), predicate="intersects"):
                o = self.osy[i]
                g = o["cara"]
                for konec in (0, 1):
                    s = g.project(Point(b))
                    if o["smer"] == (1 if konec == 0 else -1) or (s if konec == 0 else g.length - s) > 30 or not o["volno"][konec]:
                        continue
                    q, v = _bod(g, s)
                    v = v[0] * (1 if konec else -1)
                    stranou = (b - q[0]) @ _vpravo(v)
                    cena = abs(stranou) + (6 if stranou < 0 else 0) + (8 if o["hlavni"] else 0)
                    if nej is None or cena < nej[0]:
                        nej = cena, v
            if nej:
                return nej[1]
        o, _, v, stranou = self._osa(b)
        if o["smer"]:
            return v * o["smer"] * (-1 if "B2" in kody else 1)
        if kody & {"B1", "B2", "IP4b"}:             # čte je ten, kdo do ulice teprve vjíždí, tedy od bližšího konce
            return v * (1 if o["cara"].project(Point(b)) < o["cara"].length / 2 else -1)
        return v * (1 if stranou >= 0 else -1)

    def _znacky(self):
        from ulice import znacky as Z
        b, data = _body(self.pilot, ZNACKY)
        klice = [(str(k), bez_firem(str(k), " ".join(str(t).split())) if t else None) for k, t in zip(data["OZNACENI"], data["TEXT"])]
        self.znacek_v_datech = len(b)
        self.obrazek, self.umisteni = Z.poskladej(set(klice))
        umim = np.array([k in self.umisteni for k in klice])
        self.nenakreslene = Counter(k[0] for k, u in zip(klice, umim) if not u)
        b, klice = b[umim], [k for k, u in zip(klice, umim) if u]
        tabulka = np.array([k[0][0] == "E" for k in klice])
        dvojice = cKDTree(b).query_pairs(V_JEDNOM_SLOUPKU, output_type="ndarray")
        _, skupina = connected_components(coo_matrix((np.ones(len(dvojice)), dvojice.T), (len(b), len(b))), directed=False)
        for s in range(skupina.max() + 1):
            i = np.nonzero(skupina == s)[0]
            if tabulka[i].all():
                self.souhrn["tabulek bez značky"] += len(i)
                continue
            self._sloupek(b[i], [klice[j] for j in i], tabulka[i])

    def _nohy(self, b, nohy):
        """Široká tabule má dvě nohy a volno musí být pod oběma. Když se nevejdou ani po posunutí, drží ji jedna uprostřed."""
        if len(nohy) == 1:
            return b, nohy
        if not self._na_moste(b):
            podel = nohy[0] / np.hypot(*nohy[0])
            for o in (0, 0.3, -0.3, 0.6, -0.6, 0.9, -0.9, 1.3, -1.3, 1.7, -1.7):
                q = b + podel * o
                if all(np.abs(q + n).max() < self.pul - 1 and not self.zakaz[self._policko(q + n)] and not self._na_moste(q + n) for n in nohy) \
                        and np.ptp([float(self.zem.vyska(*(q + n))[0]) for n in nohy]) < 0.3:
                    self.obsazeno += [q + n for n in nohy]
                    return q, nohy
        return b, [np.zeros(2)]

    def _sloupek(self, b, klice, tabulka):
        """Značky z jednoho sloupku. V datech jsou nad sebou tak, jak je vidí řidič, takže prozradí i směr."""
        from ulice import znacky as Z
        kody = {k[0] for k in klice}
        jizda = self._smer_jizdy(b[~tabulka].mean(0), kody)
        nahoru = jizda
        if tabulka.any():
            q = sum((m - t) / max(np.hypot(*(m - t)), 0.1) for t in b[tabulka] for m in [b[~tabulka][np.argmin(np.hypot(*(b[~tabulka] - t).T))]])
            if np.hypot(*q) > 0.5:
                nahoru = q / np.hypot(*q)
        elif len(b) > 1:
            osa = np.linalg.svd(b - b.mean(0))[2][0]
            _, na_ose, _, _ = self._osa(b.mean(0))
            od_silnice = (b.mean(0) - na_ose) / max(np.hypot(*(b.mean(0) - na_ose)), 0.1)
            nahoru = osa * (1 if osa @ (jizda + 0.5 * od_silnice) >= 0 else -1)
        nizke = any(k in ("Z3", "Z4a", "Z4b", "Z4c", "C4a", "C4b", "C4c") for k in kody)      # stojí na ostrůvku, na chodník nepatří
        m = self._postav(b.mean(0), 1.0 if nizke else NEJVETSI_POSUN)
        if m is None:
            self.souhrn["značek vynecháno"] += len(b)
            return
        poradi = np.argsort(-(b @ nahoru), kind="stable")
        predni, zadni = [], []
        kam = predni
        for i in poradi:
            konec = klice[i][0] in ("IZ5b", "IZ6b", "IZ8b") and klice[i][0][:-1] + "a" in kody        # konec zóny je z druhé strany
            if klice[i][0][0] != "E":
                kam = zadni if konec else predni
            kam.append(klice[i])
        if not predni:
            predni, zadni, nahoru = zadni, [], -nahoru
        misto, nohy = self._nohy(m[0], Z.nohy(-nahoru, predni + zadni, self.umisteni))
        self.sloupky.append(dict(misto=misto, z=m[1], celem=-nahoru, predni=predni, zadni=zadni, nohy=nohy, posun=float(np.hypot(*(misto - b.mean(0))))))
        self.souhrn["značek"] += len(b)

    def modely_znacek(self, bloku):
        """{název bloku: [(materiál, body, normály, uv, trojúhelníky, barvy)]} jako u ostatních souborů."""
        from ulice import znacky as Z
        bloky = {}
        for s in self.sloupky:
            r, c = (int(np.clip((v + self.pul) / (2 * self.pul / bloku), 0, bloku - 1)) for v in (s["misto"][1], s["misto"][0]))
            bloky.setdefault(f"znacky_{r}{c}", []).extend(Z.sloupek(*s["misto"], s["z"], s["celem"], s["predni"], s["zadni"], self.umisteni, self.obrazek.size, s["nohy"]))
        modely = {}
        for nazev, casti in sorted(bloky.items()):
            posun = np.cumsum([0] + [len(c[0]) for c in casti[:-1]])
            b, n, uv = (np.concatenate([np.asarray(c[i], float) for c in casti]) for i in range(3))
            t = np.concatenate([c[3] + p for c, p in zip(casti, posun)])
            opacne = (np.cross(b[t[:, 1]] - b[t[:, 0]], b[t[:, 2]] - b[t[:, 0]]) * n[t].sum(1)).sum(1) > 0       # výměna os strany obrátí
            t[opacne] = t[opacne][:, ::-1]
            modely[nazev] = [("znacky", b[:, [0, 2, 1]], n[:, [0, 2, 1]], uv, t, np.full((len(b), 3), 255.0))]
        return modely

    # ------------------------------------------------------------ lavičky a koše

    def _lavicka(self, b, smer, kos):
        """`smer` = kam se sedící dívá."""
        v = np.asarray(smer, float) / np.hypot(*smer)
        podel = _vpravo(v)
        rohy = np.array([b + podel * i * 0.9 + v * j * 0.3 for i in (-1, 0, 1) for j in (-1, 1)])
        if np.abs(rohy).max() > self.pul - 1 or np.hypot(*(b - self.start)) < DOSAH_STARTU or self._na_moste(b):
            return False
        if any(self.volno[self._policko(q)] < 0.25 for q in rohy) or self._blizko(b, 1.5):
            return False
        z = self.zem.vyska(*rohy.T)
        if np.ptp(z) > 0.06:                                            # ať nestojí nakřivo a postava na ni nevyleze ze svahu
            return False
        self._pridej("lavicka", b, z.min(), math.degrees(math.atan2(v[1], v[0])))
        self.obsazeno += [b - podel * 0.6, b + podel * 0.6]
        k = b + podel * 1.45
        if kos and self.volno[self._policko(k)] > 0.35 and not self._blizko(k, 0.7):
            self._pridej("kos", k, float(self.zem.vyska(*k)[0]), math.degrees(math.atan2(v[1], v[0])))
            self.obsazeno.append(k)
        return True

    def _lavicky(self, linie):
        poradi = 0
        for s in list(self.sloupky):                                    # u zastávek podle skutečných značek
            if not any(k[0].startswith("IJ4") for k in s["predni"]):
                continue
            _, na_ose, v, stranou = self._osa(s["misto"])
            od_silnice = _vpravo(v) * np.sign(stranou or 1)
            for podel in (-2.4, 2.4, -3.6, 3.6):
                if self._lavicka(s["misto"] + v * podel + od_silnice * 1.1, -od_silnice, True):
                    self.souhrn["laviček u zastávek"] += 1
                    break
        d = self.povrch.podle_druhu
        park = unary_union([d[k] for k in ("trava", "mlat") if k in d]).buffer(0.3)
        shapely.prepare(park)
        for l in linie:                                                 # podél cest v parku, střídavě po stranách
            if l["druh"] not in ("pesina", "cesta") and l["podtyp"] not in vozovky.JEN_PESKY:
                continue
            g = mistni(self.pilot, l["geometrie"])
            for s in np.arange(9.0, g.length - 6, 13.0):
                q, v = _bod(g, s)
                strana = 1 if poradi % 2 else -1
                b = q[0] + _vpravo(v[0]) * strana * (l["sirka"] / 2 + 0.75)
                if shapely.contains_xy(park, *b) and self.vozovky.distance(Point(b)) > 4 and not self._blizko(b, 11):
                    if self._lavicka(b, -_vpravo(v[0]) * strana, poradi % 3 == 0):
                        self.souhrn["laviček v parku"] += 1
                        poradi += 1
        for g in povrchy._plochy(d.get("namesti", Polygon()), 400):      # po obvodu náměstí, čelem dovnitř
            kraj = g.buffer(-2.6)
            for c in povrchy._plochy(kraj, 100):
                hrana = c.exterior
                for s in np.arange(6.0, hrana.length, 14.0):
                    q, v = _bod(hrana, s)
                    dovnitr = _vpravo(v[0])
                    dovnitr = dovnitr if shapely.contains_xy(c, *(q[0] + dovnitr)) else -dovnitr
                    if self._lavicka(q[0], dovnitr, poradi % 2 == 0):
                        self.souhrn["laviček na náměstí"] += 1
                        poradi += 1

    # ------------------------------------------------------------ zaparkovaná auta

    def _auto(self, b, smer, obsazeno, kde):
        r = _nahoda(*b)
        if r.random() > obsazeno:
            return
        podel, stranou, uhel = r.uniform(-0.25, 0.25), r.uniform(-0.05, 0.05), r.uniform(-1.1, 1.1)
        v = np.array([math.cos(math.radians(smer)), math.sin(math.radians(smer))])
        b = b + v * podel + _vpravo(v) * stranou
        o = obrys(*b, smer + uhel)
        if np.hypot(*(b - self.start)) < DOSAH_STARTU + 6 or not self.k_parkovani.contains(o) or self.pruhy.intersects(o) or np.abs(b).max() > self.pul - 4 \
                or shapely.distance(self.kmeny, o) < 0.35 or self._blizko(b, 0.6):
            self.souhrn["míst, kam se auto nevešlo"] += 1
            return
        prechody = [LineString(c) for c in self.znaceni.cesty] + [Point(c) for c in self.znaceni.mista_bez_car]
        if min((p.distance(Point(b)) for p in prechody), default=99) < 7.5 or self._na_moste(b):
            self.souhrn["míst u přechodu"] += 1
            return
        # Sklon podle výšky země pod koly
        v, q = (np.array([math.cos(math.radians(smer + uhel + p)), math.sin(math.radians(smer + uhel + p))]) for p in (0, 90))
        kola = np.array([b + v * i * 1.30 + q * j * 0.735 for i in (1, -1) for j in (1, -1)])
        z = self.zem.vyska(*kola.T)
        predklon = math.degrees(math.atan2((z[:2].mean() - z[2:].mean()), 2.60))
        naklon = -math.degrees(math.atan2((z[[0, 2]].mean() - z[[1, 3]].mean()), 1.47))
        kolo = float(np.abs(z - z.mean() - np.array([1, 1, -1, -1]) * (z[:2].mean() - z[2:].mean()) / 2
                            - np.array([1, -1, 1, -1]) * (z[[0, 2]].mean() - z[[1, 3]].mean()) / 2).max())
        if kolo > NEROVNO:                                              # vyznačené stání na hraně svahu nebo zdi
            self.souhrn["míst na nerovné zemi"] += 1
            return
        self._pridej(str(r.choice(KAROSERIE, p=CETNOST)), b, float(z.mean()), smer + uhel, predklon, naklon)
        self.kola.append(kolo)
        self.obrysy.append(o)
        self.souhrn[kde] += 1

    def _auta(self):
        self.kola, self.obrysy, self.kmeny = [], [], shapely.MultiPoint(self.stromy)
        for b, v, strana, kostky in self.znaceni.podelna_stani:
            o, _, w, _ = self._osa(b)
            smer = v * strana if not o["smer"] else w * o["smer"]          # vpravo ve směru jízdy, v jednosměrce všichni stejně
            self._auto(b, math.degrees(math.atan2(smer[1], smer[0])), OBSAZENO["kostky" if kostky else "podelne"], "aut v ulicích")
        for b, v, druh, vyhrazene in self.znaceni.stani:
            if druh == "V10a":
                o, _, w, _ = self._osa(b)
                smer = v if not o["smer"] or v @ w * o["smer"] > 0 else -v
            else:
                smer = v if _nahoda(*b, 1).random() < (0.7 if druh == "V10b" else 0.95) else -v
            self._auto(b, math.degrees(math.atan2(smer[1], smer[0])), OBSAZENO["vyhrazene" if vyhrazene else druh], "aut na vyznačených stáních")

    # ------------------------------------------------------------ semafory

    def postav_semafory(self, doprava):
        """Sloupky se světly: autům vpravo u místa, kde mají zastavit, chodcům na obou koncích přechodu naproti nim.

        Pouští se až po výpočtu jízdních pruhů. Kde sloupky ve skutečnosti stojí, data neříkají, je to odhad.
        `semafory`: [dict(model, misto, z, smer, skupina)], `smer` = kam svítí, `skupina` = číslo do doprava.skupiny.
        """
        for k in doprava.krizovatky:
            prijezdy = {}
            for i in k["pruhy"]:
                prijezdy.setdefault(doprava.useky[i]["ulice"], []).append(doprava.useky[i])
            for pruhy in prijezdy.values():
                self._semafor_pro_auta(doprava, min(pruhy, key=lambda p: p["pruh"]), len(pruhy) > 1)
                for p in pruhy:
                    v = p["body"][-1, :2] - p["body"][-2, :2]
                    dal = max(((s["misto"] - p["body"][-1, :2]) @ v / np.hypot(*v) for s in self.semafory if s["skupina"] == p["semafor"] and np.hypot(*(s["misto"] - p["body"][-1, :2])) < 18), default=1.0)
                    if p["u_cary"] and dal > -3:                                    # u šikmé stopčáry stojí levé auto o kousek dál než sloupek vpravo
                        dal = 1.0
                    p["stop"] = float(np.clip(1.0 - dal, 0, 14))
            for n in k["prechody"]:
                self._semafory_pro_chodce(doprava.prechody[n])

    def _sloupek_semaforu(self, model, misto, celem, skupina, nejdal):
        pred = len(self.obsazeno)
        m = self._postav(misto, nejdal, 0.7)
        if m is None:
            return False
        v = celem / np.hypot(*celem)
        okoli = np.array(self.obsazeno[:pred]) - m[0]                    # nesmí ho zakrývat značka ani lampa
        if ((okoli @ v > 0) & (okoli @ v < 9) & (np.abs(okoli @ _vpravo(v)) < 0.5)).any():
            del self.obsazeno[pred:]
            return False
        self.semafory.append(dict(model=model, misto=m[0], z=m[1], smer=math.degrees(math.atan2(celem[1], celem[0])) % 360, skupina=skupina))
        self.souhrn[model] += 1
        return True

    def _semafor_pro_auta(self, doprava, pruh, sirsi):
        """`sirsi`: nad dva pruhy sahá výložník s druhým světlem. Když je ústí křižovatky široké a sloupek stojí až na rohu před ním,
        zastavují auta už u něj: `stop` = o kolik metrů před koncem pruhu."""
        konec, v = pruh["body"][-1, :2], pruh["body"][-1, :2] - pruh["body"][-2, :2]
        v = v / np.hypot(*v)
        for strana in (1, -1):                                          # vlevo stojí, jen když vpravo není kam
            for dal in (0.8, 0.2, 1.6, 2.4, -0.6, 3.2, -1.4):
                b = konec + v * dal
                sirka = doprava._sirky(b, v)[0][0 if strana > 0 else 1]
                if sirka < 9 and self._sloupek_semaforu("semafor_vyloznik" if sirsi and strana > 0 else "semafor_auta", b + _vpravo(v) * strana * (sirka + 0.55), -v, pruh["semafor"], 1.2):
                    return
        t = np.arange(-9.0, 12.1, 0.4)
        podel, pricne = (q.ravel() for q in np.meshgrid(t[t < 7], t))        # nejbližší roh: raději vpravo a raději kousek za čárou než před ní
        for i in np.argsort(np.abs(pricne - 2.3) * np.where(pricne > 0, 1.0, 1.6) + np.abs(podel - 0.8), kind="stable"):
            b = konec + v * podel[i] + _vpravo(v) * pricne[i]
            if not self.zakaz[self._policko(b)] and self._sloupek_semaforu("semafor_vyloznik" if sirsi and pricne[i] > 0 else "semafor_auta", b, -v, pruh["semafor"], 0.3):
                return
        self.souhrn["příjezdů bez semaforu"] += 1

    def _semafory_pro_chodce(self, prechod):
        for konec in ("od", "do"):
            ven = prechod[konec] - prechod["stred"]
            ven = ven / np.hypot(*ven)
            for stranou, dal in ((s * z, d) for s in (1.95, 2.3, 2.8, 3.5) for d in (0.5, 0.9, 1.4) for z in (1, -1)):     # vedle přechodu, ne v cestě
                if self._sloupek_semaforu("semafor_chodci", prechod[konec] + ven * dal + prechod["podel"] * stranou, -ven, prechod["semafor"], 0.5):
                    break
            else:
                self.souhrn["konců přechodu bez semaforu"] += 1

    # ------------------------------------------------------------ výstup a kontrola

    def uloz(self):
        cil = self.pilot.vystup / "vybaveni.json"
        radky = ",\n".join(f"{json.dumps(m)}: [\n" + ",\n".join(json.dumps(k) for k in kusy) + "]" for m, kusy in sorted(self.kusy.items()))
        cil.write_text('{"jednotky": "metry a stupně; X = východ, Y = jih, Z = výška nad počátkem",\n"sloupce": ["x", "y", "z", "otoceni", "predklon", "naklon"],\n'
                       f'"kusy": {{\n{radky}\n}}}}\n', encoding="utf-8")
        cesta = self.pilot.vystup.parent / "ulice" / "T_znacky.png"
        cesta.parent.mkdir(parents=True, exist_ok=True)
        self.obrazek.save(cesta, optimize=True)
        return cil

    def pocty(self):
        kolik = lambda zacatek: sum(len(k) for m, k in self.kusy.items() if m.startswith(zacatek))
        return dict(lamp=kolik("lampa"), znacek=self.souhrn["značek"], sloupku_se_znackami=len(self.sloupky), lavicek=kolik("lavicka"), kosu=kolik("kos"), aut=kolik("auto"), semaforu=len(self.semafory))

    def zkontroluj(self):
        """[(název, hodnota, jednotka, mez, vysvětlení)]"""
        prekazi = unary_union([self.vozovky, self.povrch.podle_druhu.get("tramvaj", Polygon())]).buffer(0.1)
        stoji = np.array([k[:3] for m in (*SLOUPY, "lavicka", "kos") for k in self.kusy.get(m, [])] + [(*(s["misto"] + n), s["z"]) for s in self.sloupky for n in s["nohy"]]
                         + [(*s["misto"], s["z"]) for s in self.semafory])
        nad_zemi = stoji[:, 2] - self.zem.vyska(*stoji[:, :2].T) > 1            # na mostě, pod kterým může vést silnice
        ve_vozovce = np.where(nad_zemi, shapely.contains_xy(self.znaceni.na_mostech.buffer(0.1), *stoji[:, :2].T), shapely.contains_xy(prekazi, *stoji[:, :2].T))

        domy = unary_union(self.domy)
        strom = shapely.STRtree(self.obrysy)
        pres = sum(self.obrysy[i].intersection(self.obrysy[j]).area > 0.01 for i, j in strom.query(self.obrysy, predicate="intersects").T if i < j)
        stulpnute = cKDTree(np.array([k[:2] for m in SLOUPY for k in self.kusy.get(m, [])] + [s["misto"] + n for s in self.sloupky for n in s["nohy"]] + [s["misto"] for s in self.semafory])).query_pairs(0.3)
        v_datech = self.lamp_v_datech
        vynechane = self.souhrn["značek vynecháno"] + self.souhrn["tabulek bez značky"] + sum(self.nenakreslene.values())
        return [
            ("Lampy, značky a lavičky ve vozovce", int(ve_vozovce.sum()), "kusů", 0, "Sloupků, semaforů a laviček ve vozovce, na parkovišti nebo v kolejích."),
            ("Lampy, značky a lavičky v domech", int(shapely.contains_xy(domy, *stoji[:, :2].T).sum()), "kusů", 0, "Kusů uvnitř půdorysu domu."),
            ("Sloupky v sobě", len(stulpnute), "dvojic", 0, "Dvojic lamp nebo značek blíž než 30 cm."),
            ("Auta v jízdním pruhu", sum(o.intersection(self.pruhy).area > 0.02 for o in self.obrysy), "aut", 0, "Zaparkovaných aut, která zasahují do cesty jedoucím."),
            ("Auta v sobě", int(pres), "dvojic", 0, "Dvojic zaparkovaných aut, která se překrývají."),
            ("Kola aut mimo zem", max(self.kola, default=0) * 100, "cm", 6, "Nejvyšší mezera nebo zaboření kola u zaparkovaného auta."),
            ("Lampy z dat města, které chybí", self.souhrn["lamp vynecháno"] / v_datech * 100, "%", 5, f"Podíl z {v_datech} lamp, pro které se nenašlo volné místo do {NEJVETSI_POSUN:.0f} m."),
            ("Značky z dat města, které chybí", vynechane / self.znacek_v_datech * 100, "%", 15, f"Podíl z {self.znacek_v_datech} značek a tabulek, které skript neumí nakreslit nebo je neměl kam postavit."),
            ("Směry bez semaforu", self.souhrn["příjezdů bez semaforu"] + self.souhrn["konců přechodu bez semaforu"], "směrů", 0, "Příjezdů a konců přechodů u řízených křižovatek, kam se sloupek se světly nevešel."),
        ]
