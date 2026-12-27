"""Vybavení ulic: lampy, dopravní značky, semafory, lavičky, koše, zastávky tramvají a zaparkovaná auta.

Skutečné jsou polohy lamp a značek i nápisy na značkách (otevřená data Plzně). Šířka vozovky je místy jen odhad,
proto je někdy potřeba je kousek posunout. Kam se značka dívá, data neříkají: dopočítá se z polohy dodatkové tabulky a ze směru
jízdy. Odhad jsou druhy lamp, všechny lavičky a koše a to, kde zrovna parkuje auto. Stejné zadání dá vždy stejný výsledek.
Souřadnice jsou místní metry: x = východ, y = jih, z = výška nad počátkem.
"""
import json
import math
import os
import pickle
import zlib
from collections import Counter
from pathlib import Path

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

from . import glb, povrchy, troleje, vozovky
from .budovy import STAZENI
from .do_unrealu import kusy_do_textu
from .nastaveni import SUROVA, ctverce, ctverec
from .povrchy import STRED_MESTA, mistni
from .souradnice import jtsk_na_utm, ramecek_jtsk
from .stahovani import stahni
from .vodorovne import stahni_vse as stahni_vodorovne
from .znaceni import _bod
from ulice.napisy import bez_firem

LAMPY, ZNACKY = (372, "svetelna_mista", "svetelnamista.shp"), (10, "svisle_znaceni", "dz_svisle_pnt.shp")
STAZENE_ZNACKY = SUROVA / "plzen" / "svisle_znaceni.zip"
SMYCKY = (402, "dopravni_detektory", "dopravnidetektory.shp")       # detektory ve vozovce a k nim číslo křižovatky se semafory
KROK = 0.25                      # metrů na políčko mapy volných míst
OD_OBRUBNIKU = 0.35              # nejmenší vzdálenost sloupku od vozovky
NEJVETSI_POSUN = 4.0             # dál od skutečného místa už lampu ani značku neposouváme
NA_JEDNOM_STOZARU = 3.0          # světla blíž u sebe patří na společný stožár
OD_JIZDY = 0.9                   # nejmenší vzdálenost lampy na parkovišti od pruhu, kterým se přes něj jezdí
SAMOSTATNE = ("POSYP", "BUĎME", "POZOR")     # nápisy na bílé tabulce, která stojí i sama, bez značky nad sebou
U_ZNACKY = 4.5                  # metrů: dodatková tabulka, která není s žádnou značkou ve sloupku, patří k nejbližší do téhle vzdálenosti
V_JEDNOM_SLOUPKU = 2.75          # město kreslí značky z jednoho sloupku nad sebe zhruba po 2,4 m
DOSAH_STARTU = 12.0              # kolem začátku hry a hráčova auta zůstane volno
AUTO = (4.40, 1.74)              # obrys zaparkovaného auta bez zrcátek
NEROVNO = 0.05         # auto nezaparkuje tam, kde by mu kolo viselo ve vzduchu výš než tolik metrů
OBSAZENO = {"podelne": 0.74, "kostky": 0.5, "V10a": 0.74, "V10b": 0.62, "V10c": 0.66, "vyhrazene": 0.25}
KAROSERIE = ("auto_radbuza", "auto_berounka", "auto_mze", "auto_uslava")
CETNOST = (0.34, 0.26, 0.26, 0.14)
SLOUPY = ("lampa_silnicni", "lampa_ulicni", "lampa_historicka", "lampa_parkova", "lampa_trolejova", "sloup_trolej")
PRISTRESEK = 1.70, 4.30          # hloubka a délka přístřešku na zastávce, podle ulice/modely.py
PRED_PRISTRESKEM = 1.3           # tolik místa zbude mezi přístřeškem a krajem chodníku
NA_ZASTAVCE = ("chodnik", "chodnik_centrum", "namesti", "cesta_asfalt", "cesta_dlazba", "mlat")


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


def napisy_znacek(sloupce):
    """Dvojice (označení, text) dopravních značek bez jmen firem."""
    return [(str(k), bez_firem(str(k), " ".join(str(t).split())) if t else None) for k, t in zip(sloupce["OZNACENI"], sloupce["TEXT"])]


def obrazek_znacek():
    """Společný obrázek značek celé mapy a kde na něm která je. Skládá se jednou, další čtverce si ho přečtou."""
    from ulice import napisy, znacky as Z
    vzor = zlib.crc32(b"".join(Path(x.__file__).read_bytes() for x in (napisy, Z)) + repr(ctverce()).encode())
    soubor = STAZENE_ZNACKY.with_name(f"obrazek_znacek_{vzor:08x}.pkl")
    if not soubor.exists():
        hotovo = Z.poskladej({k for c in ctverce() for k in napisy_znacek(_body(ctverec(*c, 60), ZNACKY)[1])})
        for stary in soubor.parent.glob("obrazek_znacek_*.pkl"):
            stary.unlink(missing_ok=True)
        zatim = soubor.with_suffix(f".{os.getpid()}")
        zatim.write_bytes(pickle.dumps(hotovo))
        zatim.replace(soubor)
    return pickle.loads(soubor.read_bytes())


def obrazek_zastavek():
    """Společný obrázek tabulek se jmény zastávek a kde na něm která je."""
    from ulice import zastavky
    return zastavky.poskladej({(z["jmeno"], tuple(z["linky"])) for z in troleje.nacti()["zastavky"]})


def _nahoda(x, y, k=0):
    return np.random.default_rng(zlib.crc32(f"{x:.1f}/{y:.1f}/{k}".encode()))


def _vpravo(v):
    """Směr doprava pro toho, kdo jde ve směru v (y míří na jih). Umí i pole směrů."""
    v = np.asarray(v, float)
    return np.stack([-v[..., 1], v[..., 0]], -1)


def obrys(x, y, smer, delka=AUTO[0], sirka=AUTO[1]):
    v = np.array([math.cos(math.radians(smer)), math.sin(math.radians(smer))])
    a, b, s = v * delka / 2, _vpravo(v) * sirka / 2, np.array([x, y])
    return Polygon([s - a - b, s + a - b, s + a + b, s - a + b])


def _spoj(casti):
    """Slepí části modelu se stejným materiálem do jedné: (body, normály, uv, trojúhelníky, barvy)."""
    posun = np.cumsum([0] + [len(c[1]) for c in casti[:-1]])
    b, n, uv, barvy = (np.concatenate([c[i] for c in casti]) for i in (1, 2, 3, 5))
    return b, n, uv, np.concatenate([c[4] + p for c, p in zip(casti, posun)]), barvy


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
        self._zastavky()
        self.troleje = troleje.Troleje(self)
        self._lavicky(linie)
        self._auta()

    def _nahoda(self, b, k=0):
        """Náhoda podle místa na celé mapě, ať na hranici čtverců vyjde v obou stejně."""
        return _nahoda(b[0] + self.pilot.posun[0], b[1] + self.pilot.posun[1], k)

    # ------------------------------------------------------------ kde se smí stát

    def _rastr(self, tvary):
        n = int(2 * self.pul / KROK)
        tvary = [g for g in tvary if not g.is_empty]
        if not tvary:
            return np.zeros((n, n), bool)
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
        self._zakaz(self._rastr([self.vozovky.buffer(OD_OBRUBNIKU), self.znaceni.plocha_stani.buffer(0.2)] + [g.buffer(0.35) for g in koleje] + self.podjezdy + [g.buffer(0.25) for g in self.domy + stavby] + [s.buffer(0.55) for s in self.stromy]))

    def _zakaz(self, zakaz):
        self.zakaz = zakaz
        self.dalka, self.nejblizsi = distance_transform_edt(self.zakaz, return_indices=True)
        self.dalka *= KROK
        # Jak daleko je volno, když se políčko samo počítá jako volné: kvůli lavičkám.
        self.volno = distance_transform_edt(~self.zakaz) * KROK

    def _na_parkovisti(self, b):
        """Místo pro lampu nebo značku uprostřed parkoviště, kde kolem žádný chodník není: co nejblíž skutečnému, ale mimo stání a jízdní pruhy. (bod, výška) nebo None."""
        if self._druh(b) not in ("parkoviste", "dvur"):
            return None
        if not hasattr(self, "_volno_parkovist"):
            d = self.povrch.podle_druhu
            vozovky_ = unary_union([d[k] for k in ("vozovka", "vozovka_kostky") if k in d] + [self.znaceni.na_mostech])
            zakaz = self.zakaz & ~(self._rastr([d["parkoviste"]] if "parkoviste" in d else []) & ~self._rastr(
                [vozovky_.buffer(OD_OBRUBNIKU), self.znaceni.plocha_stani.buffer(0.2)] + self.podjezdy + [g.buffer(0.25) for g in self.domy] + [s.buffer(0.55) for s in self.stromy]))
            zakaz |= self._rastr([self.pruhy.buffer(OD_JIZDY)])
            self._volno_parkovist = (*distance_transform_edt(zakaz, return_indices=True), zakaz)
        dal, nejblizsi, zakaz = self._volno_parkovist
        r, s = self._policko(b)
        if dal[r, s] * KROK > NEJVETSI_POSUN:
            return None
        if zakaz[r, s]:
            r, s = (int(v[r, s]) for v in nejblizsi)
            b = np.array([s + 0.5, r + 0.5]) * KROK - self.pul
        if self._blizko(b, 0.6) or self._na_moste(b):
            return None
        self.obsazeno.append(b)
        self.na_parkovistich.append(b)
        return b, float(self.zem.vyska(*b)[0])

    def _policko(self, b):
        return tuple(np.clip(((np.asarray(b)[::-1] + self.pul) / KROK).astype(int), 0, self.zakaz.shape[0] - 1))

    def _na_moste(self, b):
        for m, deska in self.desky:
            if shapely.contains_xy(deska, *b):
                return m, deska
        return None

    def _misto_na_moste(self, b, m, deska):
        """Chodník na mostě: mimo vozovku a ne na zábradlí. Vrátí (bod, výška) nebo None."""
        chodnik = deska.buffer(-0.3).difference(self.znaceni.na_mostech.buffer(0.2)).difference(unary_union([g.buffer(0.25) for g in self.domy_u(b)]))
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
            if np.isfinite(z) and np.isfinite(z0) and abs(z - z0) < 0.35 and prekazka(b) < z + 0.1 and (z > zem + 1 or not self._v_ceste(b)):
                return b, max(z, zem)
            b = b + (na_ose - b) / max(np.hypot(*(na_ose - b)), 1e-6) * 0.3
        return None

    def _v_ceste(self, b):
        """Totéž co `zakaz`, jen bez staveb: nízká mostovka, na které sloupek stojí, je v něm taky."""
        b = Point(b)
        return self.vozovky.distance(b) < OD_OBRUBNIKU or self.znaceni.plocha_stani.distance(b) < 0.2 or any(s.distance(b) < 0.55 for s in self.stromy)

    def _nejblizsi_volne(self, r, s):
        return tuple(int(v[r, s]) for v in self.nejblizsi)

    def _od_volneho(self, r, s):
        """Kolik metrů je to k nejbližšímu volnému políčku."""
        return self.dalka[r, s]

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
            if self._od_volneho(r, s) > nejdal:
                return None
            if self.zakaz[r, s]:
                r, s = self._nejblizsi_volne(r, s)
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
        if self._vynechano(q[0]):
            return None
        self.obsazeno.append(q[0])
        return q

    def _vynechano(self, b):
        """Místo, na kterém podle ručních oprav nemá nic stát."""
        return any(math.hypot(b[0] - x, b[1] - y) < 1.0 for o in self.pilot.vynechat for x, y in o["body"])

    def _blizko(self, b, odstup):
        return bool(self.obsazeno) and np.hypot(*(np.array(self.obsazeno) - b).T).min() < odstup

    def _osa(self, b):
        """Nejbližší ulice: (ulice, bod na ose, směr osy, vzdálenost doprava od osy). Kde žádná není, vymyslí si jednu hodně daleko."""
        if not self.osy:
            return dict(smer=0, hlavni=False), b + [1000.0, 0], np.array([0.0, 1.0]), -1000.0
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
        self.steny_domu = steny, strom
        lampy = np.isin(druhy, ["VO_lampa na stožáru", "VO_lampa na objektu"])
        mista, druhy = mista[lampy], druhy[lampy]
        self.lamp_v_datech, self.na_parkovistich, hotove = len(mista), [], []
        for b, druh in zip(mista, druhy):
            if hotove and np.hypot(*(np.array(hotove) - b).T).min() < NA_JEDNOM_STOZARU:       # stožár s více světly
                self.souhrn["světel na společném stožáru"] += 1
                continue
            hotove.append(b)
            v_centru = np.hypot(*(b - self.start)) < STRED_MESTA
            # Lampa „na objektu“, u kterého žádný dům není (zídka, plot, přístřešek), dostane sloup.
            if druh == "VO_lampa na objektu" and self._lampa_pod_mostem(b):
                self.souhrn["lamp pod mosty"] += 1
            elif druh == "VO_lampa na objektu" and self._lampa_na_dome(b, steny, strom, v_centru):
                self.souhrn["lamp na domech"] += 1
            elif druh in ("VO_lampa na stožáru", "VO_lampa na objektu"):
                ok = self._lampa_na_stozaru(b, v_centru)
                if not ok and druh == "VO_lampa na stožáru" and self._lampa_pod_mostem(b):      # stožár na mostě nebo hned vedle něj, dole je silnice
                    self.souhrn["lamp pod mosty"] += 1
                elif not ok and any(shapely.contains_xy(g, *b) and g.boundary.distance(Point(b)) > NEJVETSI_POSUN for g in self.domy_u(b)):
                    self.souhrn["lamp uvnitř budov"] += 1                                         # třeba světla pod střechou vozovny
                elif not ok and druh == "VO_lampa na objektu" and not strom.query(Point(b), predicate="dwithin", distance=5).size:
                    self.souhrn["lamp na objektu, který v modelu města není"] += 1               # třeba na stropě podjezdu nebo na přístřešku nástupiště
                else:
                    self.souhrn["lamp na stožáru" if ok else "lamp vynecháno"] += 1

    def _lampa_pod_mostem(self, b):
        """Světlo na stropě podjezdu: visí na spodku mostovky přímo nad skutečným místem."""
        if self._druh(b) == "voda":                                       # tahle stojí na mostě přes řeku, ne pod ním
            return False
        utm = self.pilot.z_mistnich(*b)
        for m in self.mosty:
            if not shapely.contains_xy(m.deska, *utm):
                continue
            strop = float(vozovky.vyska_mostovky(m.objekty, *(np.atleast_1d(v) for v in utm), spodni=True)[0]) - self.pilot.vyska_pocatku_m
            if 2.6 < strop - float(self.zem.vyska(*b)[0]) < 12:
                v = self._osa(b)[2]
                self._pridej("lampa_stropni", b, strop, math.degrees(math.atan2(v[1], v[0])))
                return True
        return False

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
        m = self._postav(b) or self._na_parkovisti(b)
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
        b, data = _body(self.pilot, ZNACKY)
        klice = napisy_znacek(data)
        self.znacek_v_datech = len(b)
        self.obrazek, self.umisteni = obrazek_znacek()
        umim = np.array([k in self.umisteni for k in klice], bool)
        self.nenakreslene = Counter(k[0] for k, u in zip(klice, umim) if not u)
        b, klice = b[umim], [k for k, u in zip(klice, umim) if u]
        tabulka = np.array([k[0][0] == "E" and not (k[0] == "E13" and any(s in (k[1] or "").upper() for s in SAMOSTATNE)) for k in klice], bool)
        if not len(b):
            return
        dvojice = cKDTree(b).query_pairs(V_JEDNOM_SLOUPKU, output_type="ndarray")
        _, skupina = connected_components(coo_matrix((np.ones(len(dvojice)), dvojice.T), (len(b), len(b))), directed=False)
        if tabulka.any() and not tabulka.all():
            dal, k_ni = cKDTree(b[~tabulka]).query(b)
            for s in np.unique(skupina[tabulka]):                                  # tabulka o kousek dál patří k nejbližší značce
                i = np.nonzero(skupina == s)[0]
                if tabulka[i].all() and dal[i].min() < U_ZNACKY:
                    skupina[i] = skupina[~tabulka][k_ni[i[dal[i].argmin()]]]
        for s in np.unique(skupina):
            i = np.nonzero(skupina == s)[0]
            if tabulka[i].all():
                self.souhrn["tabulek bez značky"] += len(i)
                continue
            self._sloupek(b[i], [klice[j] for j in i], tabulka[i])

    def _nohy(self, b, nohy):
        """Široká tabule má dvě nohy a volno musí být pod oběma. Když se nevejdou ani po posunutí, drží ji jedna uprostřed."""
        if len(nohy) == 1:
            return b, nohy
        jine = np.array(self.obsazeno[:-1]).reshape(-1, 2)                       # poslední je místo téhle značky
        if not self._na_moste(b):
            podel = nohy[0] / np.hypot(*nohy[0])
            for o in (0, 0.3, -0.3, 0.6, -0.6, 0.9, -0.9, 1.3, -1.3, 1.7, -1.7):
                q = b + podel * o
                if all(np.abs(q + n).max() < self.pul - 1 and not self.zakaz[self._policko(q + n)] and not self._na_moste(q + n)
                       and np.hypot(*(jine - q - n).T).min(initial=9) > 0.5 for n in nohy) \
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
        m = self._postav(b.mean(0), 1.0 if nizke else NEJVETSI_POSUN) or (None if nizke else self._na_parkovisti(b.mean(0)))
        if m is None:
            na_ose = nizke and self.vozovky.contains(Point(b.mean(0))) and abs(self._osa(b.mean(0))[3]) < povrchy.PRUJEZD + OD_OBRUBNIKU         # ostrůvek uprostřed ulice, přes který vede ve hře pruh pro auta
            self.souhrn["značek na ostrůvku, který mapa nemá" if na_ose else "značek vynecháno"] += len(b)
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
        from ulice.zastavky import tabulka
        bloky = {}
        pul = self.pilot.jadro_m / 2
        for s in self.sloupky:
            if not self.pilot.v_jadru(*s["misto"]):
                continue
            r, c = (int(np.clip((v + pul) / (2 * pul / bloku), 0, bloku - 1)) for v in (s["misto"][1], s["misto"][0]))
            bloky.setdefault(f"znacky_{r}{c}", []).extend(Z.sloupek(*s["misto"], s["z"], s["celem"], s["predni"], s["zadni"], self.umisteni, self.obrazek.size, s["nohy"]))
        modely = {}
        for nazev, casti in sorted(bloky.items()):
            posun = np.cumsum([0] + [len(c[0]) for c in casti[:-1]])
            b, n, uv = (np.concatenate([np.asarray(c[i], float) for c in casti]) for i in range(3))
            t = np.concatenate([c[3] + p for c, p in zip(casti, posun)])
            opacne = (np.cross(b[t[:, 1]] - b[t[:, 0]], b[t[:, 2]] - b[t[:, 0]]) * n[t].sum(1)).sum(1) > 0       # výměna os strany obrátí
            t[opacne] = t[opacne][:, ::-1]
            modely[nazev] = [("znacky", b[:, [0, 2, 1]], n[:, [0, 2, 1]], uv, t, np.full((len(b), 3), 255.0))]
        for o in self.oznacniky:
            if self.pilot.v_jadru(*o["misto"]):
                r, c = (int(np.clip((v + pul) / (2 * pul / bloku), 0, bloku - 1)) for v in (o["misto"][1], o["misto"][0]))
                casti = tabulka(*o["misto"], o["z"], o["celem"], self.umisteni_zastavek[o["co"]])
                b, n, uv = (np.concatenate([np.asarray(q[i], float) for q in casti]) for i in range(3))
                t = np.concatenate([q[3] + 4 * i for i, q in enumerate(casti)])
                opacne = (np.cross(b[t[:, 1]] - b[t[:, 0]], b[t[:, 2]] - b[t[:, 0]]) * n[t].sum(1)).sum(1) > 0
                t[opacne] = t[opacne][:, ::-1]
                modely.setdefault(f"znacky_{r}{c}", []).append(("zastavky", b[:, [0, 2, 1]], n[:, [0, 2, 1]], uv, t, np.full((len(b), 3), 255.0)))
        for k, v in modely.items():                                      # každý materiál v bloku jen jednou
            modely[k] = [(m, *_spoj([q for q in v if q[0] == m])) for m in sorted({q[0] for q in v})]
        return dict(sorted(modely.items()))

    # ------------------------------------------------------------ zastávky

    def _zastavky(self):
        """Tabulka se jménem na sloupku skutečné zastávkové značky, nebo na novém, a přístřešek, když se na chodník vejde."""
        self.oznacniky, self.pristresky, k_zastavce = [], [], set()
        self.obrazek_zastavek, self.umisteni_zastavek = obrazek_zastavek()
        for z in troleje.nacti()["zastavky"]:
            kolej, v = z["kolej"] - self.pilot.posun, z["smer"]
            if np.abs(kolej).max() > self.pul - 5:
                continue
            q = _vpravo(v)
            u_ni = [s for s in self.sloupky if any(k[0].startswith("IJ4") for k in s["predni"]) and id(s) not in k_zastavce
                    and -34 < (s["misto"] - kolej) @ v < 9 and 1.2 < (s["misto"] - kolej) @ q < 15]
            s = min(u_ni, key=lambda s: np.hypot(*(s["misto"] + self.pilot.posun - z["bod"])), default=None)
            if s is None:
                m = self._postav(kolej + q * max((z["bod"] - z["kolej"]) @ q, 2.0) + v, 6)
                if m is None:
                    self.souhrn["zastávek bez sloupku"] += 1
                    continue
                s = dict(misto=m[0], z=m[1], celem=-v, predni=[("IJ4D", None)], zadni=[], nohy=[np.zeros(2)], posun=0.0)
                self.sloupky.append(s)
            k_zastavce.add(id(s))
            self.oznacniky.append(dict(misto=s["misto"], z=s["z"], celem=s["celem"], co=(z["jmeno"], tuple(z["linky"]))))
            self.souhrn["zastávek"] += 1
            if self._pristresek(kolej, v):
                self.souhrn["přístřešků"] += 1
                s["pristresek"] = True
        if self.pristresky:
            self._zakaz(self.zakaz | self._rastr([g.buffer(0.3) for g in self.pristresky]))

    def _pristresek(self, kolej, v):
        q, (hloubka, delka) = _vpravo(v), PRISTRESEK
        a, b = (w.ravel() for w in np.meshgrid(np.arange(-delka / 2 - 0.15, delka / 2 + 0.16, 0.25), np.arange(-hloubka / 2 - 0.15, hloubka / 2 + 0.16, 0.25)))
        obsazeno, nej = np.array(self.obsazeno).reshape(-1, 2), None
        for podel in np.arange(-5.0, -24.1, -1.0):
            for stranou in np.arange(1.25 + 0.9 + hloubka / 2, 13, 0.25):
                cena = stranou + 0.2 * abs(podel + 9)
                if nej is not None and cena >= nej[0]:
                    break
                stred = kolej + v * podel + q * stranou
                body = stred + v * a[:, None] + q * b[:, None]
                if np.abs(body).max() > self.pul - 1 or any(self.zakaz[self._policko(x)] for x in body):
                    continue
                pred = stred - q * (hloubka / 2 + PRED_PRISTRESKEM)                    # vepředu ho jde obejít a dá se tam čekat
                r = obsazeno - stred
                if any(self.zakaz[self._policko(pred + v * x)] for x in (-1.8, -0.6, 0.6, 1.8)) or (np.abs(r @ v) < delka / 2 + 0.4).__and__(np.abs(r @ q) < hloubka / 2 + 0.4).any():
                    continue
                if any(self._druh(stred + v * x) not in NA_ZASTAVCE for x in (-1.8, 0, 1.8)) or self._na_moste(stred) or self._vynechano(stred) or shapely.distance(self.pruhy, Point(stred)) < hloubka:
                    continue
                z = self.zem.vyska(*body.T)
                if np.ptp(z) < 0.14:
                    nej = cena, stred, float(z.min())
        if nej is None:
            return False
        _, stred, z = nej
        smer = math.degrees(math.atan2(-q[1], -q[0]))
        self._pridej("pristresek", stred, z, smer)
        self.pristresky.append(obrys(*stred, smer, hloubka, delka))
        self.obsazeno += [stred + v * x for x in (-1.9, -0.95, 0, 0.95, 1.9)]
        return True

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
            if s.get("pristresek") or not any(k[0].startswith("IJ4") for k in s["predni"]):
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
        r = self._nahoda(b)
        if r.random() > obsazeno:
            return
        podel, stranou, uhel = r.uniform(-0.25, 0.25), r.uniform(-0.05, 0.05), r.uniform(-1.1, 1.1)
        v = np.array([math.cos(math.radians(smer)), math.sin(math.radians(smer))])
        b = b + v * podel + _vpravo(v) * stranou
        o = obrys(*b, smer + uhel)
        if self._vynechano(b):
            self.souhrn["aut vynechaných ručně"] += 1
            return
        if np.hypot(*(b - self.start)) < DOSAH_STARTU + 6 or not self.k_parkovani.contains(o) or self.pruhy.intersects(o) or np.abs(b).max() > self.pul - 4 \
                or shapely.distance(self.kmeny, o) < 0.35 or self._blizko(b, 0.6) or self.obrysy and shapely.area(shapely.intersection(np.array(self.obrysy), o)).max() > 0.01:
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
                smer = v if self._nahoda(b, 1).random() < (0.7 if druh == "V10b" else 0.95) else -v
            self._auto(b, math.degrees(math.atan2(smer[1], smer[0])), OBSAZENO["vyhrazene" if vyhrazene else druh], "aut na vyznačených stáních")

    # ------------------------------------------------------------ semafory

    def sloupek_semaforu(self, model, misto, celem, skupina, nejdal):
        """Postaví sloupek se světly co nejblíž zadanému místu. Vrátí dict(model, misto, z, smer, skupina), nebo None, když tam není kam.

        Kde má stát, ví až cela_mapa.py: semafory se počítají pro celou mapu najednou.
        """
        pred = len(self.obsazeno)
        m = self._postav(misto, nejdal, 0.7)
        if m is None:
            return None
        v = celem / np.hypot(*celem)
        okoli = np.array(self.obsazeno[:pred]).reshape(-1, 2) - m[0]     # nesmí ho zakrývat značka ani lampa
        if ((okoli @ v > 0) & (okoli @ v < 9) & (np.abs(okoli @ _vpravo(v)) < 0.5)).any():
            del self.obsazeno[pred:]
            return None
        return dict(model=model, misto=m[0], z=m[1], smer=math.degrees(math.atan2(celem[1], celem[0])) % 360, skupina=skupina)

    # ------------------------------------------------------------ výstup a kontrola

    def uloz(self):
        cil = self.pilot.vystup / "vybaveni.json"
        nase = {m: [k for k in kusy if self.pilot.v_jadru(k[0], k[1])] for m, kusy in sorted(self.kusy.items())}
        na_mostech = [k[:2] for m, kusy in nase.items() if m.startswith("lampa") for k in kusy if self._na_moste(k[:2])]
        cil.write_text(kusy_do_textu(na_mostech, nase), encoding="utf-8")
        if self.pilot.kde == (0, 0):                                    # obrázek značek je pro všechny čtverce stejný
            cesta = self.pilot.vystup.parent / "ulice" / "T_znacky.png"
            cesta.parent.mkdir(parents=True, exist_ok=True)
            self.obrazek.save(cesta, optimize=True)
            self.obrazek_zastavek.save(cesta.with_name("T_zastavky.png"), optimize=True)
        return cil

    def pocty(self):
        kolik = lambda zacatek: sum(bool(self.pilot.v_jadru(q[0], q[1])) for m, k in self.kusy.items() if m.startswith(zacatek) for q in k)
        nase = [s for s in self.sloupky if self.pilot.v_jadru(*s["misto"])]
        return dict(lamp=kolik("lampa"), znacek=sum(len(s["predni"]) + len(s["zadni"]) for s in nase), sloupku_se_znackami=len(nase), lavicek=kolik("lavicka"), pristresku=kolik("pristresek"), trolejovych_sloupu=kolik("sloup_trolej") + kolik("lampa_trolejova"), kosu=kolik("kos"), aut=kolik("auto"))

    def zkontroluj(self):
        """[(název, hodnota, jednotka, mez, vysvětlení)]"""
        prekazi = unary_union([self.vozovky, self.povrch.podle_druhu.get("tramvaj", Polygon())]).buffer(0.1)
        stoji = np.array([k[:3] for m in (*SLOUPY, "lavicka", "kos", "pristresek") for k in self.kusy.get(m, [])] + [(*(s["misto"] + n), s["z"]) for s in self.sloupky for n in s["nohy"]]
                         + [(*s["misto"], s["z"]) for s in self.semafory]).reshape(-1, 3)
        nad_zemi = stoji[:, 2] - self.zem.vyska(*stoji[:, :2].T) > 1            # na mostě, pod kterým může vést silnice
        if self.na_parkovistich:                                                # co stojí uprostřed parkoviště i ve skutečnosti, jen nesmí stát v cestě
            na_nem = cKDTree(np.array(self.na_parkovistich)).query(stoji[:, :2])[0] < 0.01
            ve_vozovce = na_nem & (shapely.distance(self.pruhy, shapely.points(stoji[:, :2])) < OD_JIZDY - KROK)
        else:
            na_nem = ve_vozovce = np.zeros(len(stoji), bool)
        ve_vozovce |= ~na_nem & np.where(nad_zemi, shapely.contains_xy(self.znaceni.na_mostech.buffer(0.1), *stoji[:, :2].T), shapely.contains_xy(prekazi, *stoji[:, :2].T))

        domy = unary_union(self.domy)
        strom = shapely.STRtree(self.obrysy)
        pres = sum(self.obrysy[i].intersection(self.obrysy[j]).area > 0.01 for i, j in strom.query(np.array(self.obrysy, object), predicate="intersects").T if i < j)
        stulpnute = cKDTree(np.array([k[:2] for m in SLOUPY for k in self.kusy.get(m, [])] + [s["misto"] + n for s in self.sloupky for n in s["nohy"]] + [s["misto"] for s in self.semafory]).reshape(-1, 2)).query_pairs(0.3)
        v_datech = max(self.lamp_v_datech, 1)
        vynechane = self.souhrn["značek vynecháno"] + self.souhrn["tabulek bez značky"] + sum(self.nenakreslene.values())
        return [
            ("Lampy, značky a lavičky ve vozovce", int(ve_vozovce.sum()), "kusů", 0, f"Sloupků, semaforů a laviček ve vozovce, na parkovišti nebo v kolejích. Lamp a značek, které stojí uprostřed parkovišť i ve skutečnosti: {len(self.na_parkovistich)}, u těch se hlídá odstup od jízdních pruhů."),
            ("Lampy, značky a lavičky v domech", int(shapely.contains_xy(domy, *stoji[:, :2].T).sum()), "kusů", 0, "Kusů uvnitř půdorysu domu."),
            ("Sloupky v sobě", len(stulpnute), "dvojic", 0, "Dvojic lamp nebo značek blíž než 30 cm."),
            ("Auta v jízdním pruhu", sum(o.intersection(self.pruhy).area > 0.02 for o in self.obrysy), "aut", 0, "Zaparkovaných aut, která zasahují do cesty jedoucím."),
            ("Auta v sobě", int(pres), "dvojic", 0, "Dvojic zaparkovaných aut, která se překrývají."),
            ("Kola aut mimo zem", max(self.kola, default=0) * 100, "cm", 6, "Nejvyšší mezera nebo zaboření kola u zaparkovaného auta."),
            ("Lampy z dat města, které chybí", self.souhrn["lamp vynecháno"] / v_datech * 100, "%", 5, f"Podíl z {v_datech} lamp, pro které se nenašlo volné místo do {NEJVETSI_POSUN:.0f} m. "
             f"Nepočítá se {self.souhrn['lamp na objektu, který v modelu města není']} světel na objektech, které v modelu města chybí (stropy podjezdů, přístřešky)."),
            ("Značky z dat města, které chybí", vynechane / max(self.znacek_v_datech, 1) * 100, "%", 15, f"Podíl z {self.znacek_v_datech} značek a tabulek, které skript neumí nakreslit nebo je neměl kam postavit. "
         f"Nepočítá se {self.souhrn['značek na ostrůvku, který mapa nemá']} směrových značek na ostrůvcích uprostřed ulic, které ve hře nejsou."),
        ] + (self.troleje.zkontroluj() if self.troleje.kusy else [])
