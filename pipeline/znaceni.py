"""Co leží na zemi navrch: bílé značení, asfalt na mostech, tramvajové a železniční koleje, vzor dlažby na náměstí.

Všechno je jen vidět, kolize tyhle tenké vrstvy nemají. Přechody, stopčáry, dělicí čáry, vodicí čáry, stíny, žluté čáry a část
šipek leží tam, kde je vede město v otevřených datech (vodorovne.py), parkovací stání skládá z jeho čar parkovani.py. Co data
neříkají, ale je to vidět na leteckém snímku ČÚZK (zbylé šipky, řady na parkovištích), je v pilot.json. Vozovky jsou podle
čar už rozšířené (sirky.py). Co i tak padne mimo ně, se ořízne, vodicí čáry a stopčáry se přitáhnou k našemu obrubníku. Odhad jsou
místa bez čar, kde se přechází vedlejší ulice nebo parkuje u obrubníku. Rozměry čar jsou podle TP 133.
Souřadnice jsou místní metry: x = východ, y = jih.
"""
import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import substring, unary_union

from . import parkovani, povrchy, vodorovne, vozovky
from .povrchy import POVRCHY, V_ROVINE, _plochy, _uzavri, mistni

BILA, ZLUTA, SPARA, OCEL = (208, 207, 201), (205, 160, 38), (52, 51, 49), (150, 146, 140)
MATERIALY = ("asfalt", "cara", "kov", "kostky", "koleje")
NAD_ZEMI = {"asfalt": 0.005, "kostky": 0.004, "koleje": 0.012, "kov": 0.009, "cara": 0.009}     # metry; na mostě přijde ještě asfalt pod to
CARA, PREKOP = 0.125, 0.5                # tloušťka čáry a pruhu přechodu
PRECHOD = 3.0                            # délka přechodu ve směru jízdy
STOPCARA = 0.5                           # tloušťka stopčáry
OD_OBRUBNIKU = 0.35                      # kam se přitáhne vodicí čára, která podle dat vychází mimo naši vozovku
NEJDAL = 4.0                             # čáru, která je od naší vozovky dál, nekreslíme: vede po silnici, kterou mapa nemá
V_KRIZOVATCE = 20.0                      # blíž u křižovatky má přerušovaná čára V2b kratší čárky (na snímku sedí u 31 ze 40 čar)
ROZCHOD = 1.435
OSY_KOLEJI = 4.9                         # vzdálenost sousedních kolejí na nádraží
KOLEJOVE_POLE = 2.9                      # šířka pásu se štěrkem a pražci
SKLON_KOLEJE = 0.07                      # prudší už není trať, ale svah vedle ní: tam souběžné koleje ve skutečnosti nevedou
VZOR_NAMESTI = 5.2

# Šipky V9a, jak je Plzeň maluje: obrysy z dat města otočené dříkem vpřed, body (vpřed, vpravo) od středu v metrech.
_ROVNE = [(0.51, -0.46), (0.51, -0.06), (-2.5, -0.12), (-2.5, 0.12), (0.51, 0.06), (0.51, 0.46), (2.5, 0.0)]
_VPRAVO = [(0.4, 0.31), (1.15, 0.31), (1.14, 0.26), (1.11, 0.21), (1.03, 0.15), (0.98, 0.11), (0.88, 0.08), (0.77, 0.06), (0.64, 0.05), (-2.5, 0.12), (-2.5, -0.12),
           (0.93, -0.06), (1.05, -0.05), (1.17, -0.03), (1.29, 0.0), (1.39, 0.03), (1.48, 0.08), (1.56, 0.14), (1.62, 0.21), (1.64, 0.31), (2.5, 0.31), (1.28, 0.66)]
_ROVNE_VPRAVO = [(0.51, -0.46), (0.51, -0.06), (-2.5, -0.12), (-2.5, 0.12), (-1.04, 0.09), (-0.92, 0.19), (-0.84, 0.28), (-0.77, 0.36), (-0.71, 0.44), (-0.68, 0.5), (-1.3, 0.5),
                 (-0.63, 0.84), (0.29, 0.5), (-0.39, 0.5), (-0.42, 0.44), (-0.47, 0.35), (-0.52, 0.28), (-0.58, 0.19), (-0.64, 0.13), (-0.69, 0.08), (0.51, 0.06), (0.51, 0.46), (2.5, 0.0)]
_ZARAD_VPRAVO = [(-3.3, -0.52), (-3.3, -0.32), (0.05, -0.18), (0.55, -0.07), (0.5, 0.17), (1.9, 0.66), (0.72, -0.52), (0.6, -0.29), (0.05, -0.38)]     # V9b, změřená na snímku
_zrcadlo = lambda b: [(x, -y) for x, y in b]
SIPKY = {"rovne": Polygon(_ROVNE), "vpravo": Polygon(_VPRAVO), "vlevo": Polygon(_zrcadlo(_VPRAVO)), "rovne_vpravo": Polygon(_ROVNE_VPRAVO), "rovne_vlevo": Polygon(_zrcadlo(_ROVNE_VPRAVO)),
         "vlevo_vpravo": unary_union([Polygon(_VPRAVO), Polygon(_zrcadlo(_VPRAVO))]), "zarad_vpravo": Polygon(_ZARAD_VPRAVO), "zarad_vlevo": Polygon(_zrcadlo(_ZARAD_VPRAVO))}
_uhly = np.radians(np.arange(-30, 226, 30))
SYMBOL_VOZICKARE = unary_union([Point(0.52, -0.1).buffer(0.09, quad_segs=2)] + [LineString(c).buffer(0.045, cap_style="flat", join_style="mitre") for c in (
    [(0.4, -0.1), (0.02, -0.06), (0.0, 0.24), (-0.38, 0.36), (-0.34, 0.46)], [(0.24, -0.09), (0.2, 0.2)],
    np.column_stack([-0.12 - 0.3 * np.sin(_uhly), 0.02 - 0.3 * np.cos(_uhly)]))])                      # tělo, ruka a kolo


def _polozit(tvar, bod, smer):
    """Tvar v souřadnicích (vpřed, vpravo) položí na místo tak, aby vpřed mířilo podle jednotkového směru."""
    v = np.asarray(smer, float)
    return shapely.transform(tvar, lambda b: np.asarray(bod) + b[:, :1] * v + b[:, 1:] * np.array([-v[1], v[0]]))



def _obdelnik(stred, podel, delka, sirka):
    """Obdélníky: středy (n, 2), jednotkové směry (n, 2)."""
    stred, podel = np.atleast_2d(stred), np.atleast_2d(podel)
    a, b = podel * np.reshape(delka, (-1, 1)) / 2, np.column_stack([-podel[:, 1], podel[:, 0]]) * np.reshape(sirka, (-1, 1)) / 2
    return shapely.polygons(np.stack([stred - a - b, stred + a - b, stred + a + b, stred - a + b], axis=1))


def _bod(cara, s):
    """Bod a směr na čáře."""
    b = shapely.get_coordinates(shapely.line_interpolate_point(cara, np.atleast_1d(s)))
    a = shapely.get_coordinates(shapely.line_interpolate_point(cara, np.clip(np.atleast_1d(s) - 0.4, 0, cara.length)))
    c = shapely.get_coordinates(shapely.line_interpolate_point(cara, np.clip(np.atleast_1d(s) + 0.4, 0, cara.length)))
    v = c - a
    return b, v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)


def _prurez(plocha, bod, kolmo, dosah=12.0):
    """Kolik vozovky je v bodě osy na jednu a na druhou stranu."""
    vysledek = []
    for z in (1, -1):
        g = LineString([bod, bod + kolmo * z * dosah]).intersection(plocha)
        blizke = [c for c in getattr(g, "geoms", [g]) if c.length > 0 and c.distance(Point(bod)) < 0.05]
        vysledek.append(blizke[0].length if blizke else 0.0)
    return vysledek


def _carkovana(cara, od, do, plna, mezera, tloustka=CARA):
    s = np.arange(od + plna / 2, do - plna / 2 + 1e-6, plna + mezera)
    if not len(s):
        return []
    s += (do - plna / 2 - s[-1]) / 2                      # stejný kus na obou koncích
    b, v = _bod(cara, s)
    return list(_obdelnik(b, v, plna, tloustka))


def _vyhlad(cara):
    """Koleje nemají ostré zlomy: rohy čáry se třikrát po sobě uříznou ve čtvrtinách."""
    c = np.asarray(cara.simplify(0.35).coords)
    for _ in range(3):
        if len(c) > 2:
            c = np.vstack([c[:1], np.stack([c[:-1] * 0.75 + c[1:] * 0.25, c[:-1] * 0.25 + c[1:] * 0.75], axis=1).reshape(-1, 2), c[-1:]])
    return LineString(c)


def _pas(cara, tloustka):
    return cara.buffer(tloustka / 2, cap_style="flat", join_style="mitre")


class Znaceni:
    """`tvary`: seznam (materiál, tvar, barva, natočení textury nebo osa koleje, na mostě?)."""

    def __init__(self, pilot, plochy, linie, mosty, domy):
        self.pilot, self.plochy, self.mosty = pilot, plochy, mosty
        self.tvary, self.kolejnice = [], []
        self.vozovka = plochy.podle_druhu["vozovka"]
        self.na_mostech = unary_union([g for _, g in plochy.vozovka_na_mostech] or [Polygon()])
        self.jizdni = unary_union([self.vozovka, plochy.podle_druhu["vozovka_kostky"]])
        self.krizovatky, _ = povrchy.uzly(plochy.osy)
        self.data = vodorovne.nacti(pilot)
        self.silnice = unary_union([self.jizdni, self.na_mostech])
        self.ve_dvore, self.znacek_ve_dvore = plochy.ve_dvore, 0         # kousky asfaltu se skutečným značením, kam žádná silnice z mapy nevede
        self.skutecne, self.kraje = [], []       # tvary podle dat, odhad se jim vyhne; vodicí čáry zvlášť
        self._konce()
        self._prechody()
        self._mista_bez_car()
        self._stopcary()
        self._podelne()
        self._stiny_a_sipky()
        self._stani()
        self.skutecne = unary_union(self.skutecne)
        self._parkovani()
        self._koleje(linie)
        self._namesti()
        for _, g in plochy.vozovka_na_mostech:
            self.tvary.append(("asfalt", g, POVRCHY["vozovka"][1], 0.0, True))

    def mimo_vozovku(self):
        """Plocha bílých a žlutých čar, které neleží na vozovce."""
        smi = unary_union([self.silnice, self.smi_stani, self.ve_dvore]).buffer(0.01)
        bile = np.array([t[1] for t in self.tvary if t[0] == "cara" and t[2] in (BILA, ZLUTA)], dtype=object)
        shapely.prepare(smi)
        venku = bile[~shapely.contains(smi, bile)]
        return float(shapely.area(shapely.difference(venku, smi)).sum())

    # ------------------------------------------------------------ křižovatky

    def _konce(self):
        """U každého konce ulice zjistí, jestli tam je křižovatka a jak daleko od ní už má vozovka běžnou šířku."""
        osy = self.plochy.osy
        for o in osy:
            o["volno"], o["krizi_hlavni"] = [0.0, 0.0], [False, False]
        if not len(self.krizovatky):
            return
        uzly = shapely.STRtree(shapely.points(self.krizovatky))
        cary = shapely.STRtree([o["cara"] for o in osy])
        plocha = unary_union([self.jizdni, self.na_mostech])
        for o in osy:
            g = o["cara"]
            for konec in (0, 1):
                b = np.array(g.coords[0 if konec == 0 else -1])
                if not len(uzly.query(Point(b), predicate="dwithin", distance=1.0)):
                    continue
                sousede = [osy[j] for j in cary.query(Point(b).buffer(1.2), predicate="intersects") if osy[j] is not o]
                o["krizi_hlavni"][konec] = any(s["hlavni"] for s in sousede) and not o["hlavni"]
                o["volno"][konec] = min(g.length, 18.0)
                for t in np.arange(3.0, min(g.length, 18.0), 0.5):
                    p, v = _bod(g, t if konec == 0 else g.length - t)
                    if sum(_prurez(plocha, p[0], np.array([-v[0, 1], v[0, 0]]))) < o["sirka"] + 1.0:
                        o["volno"][konec] = float(t)
                        break

    def _ulice_v(self, bod, napric, nejdal):
        """Ulice, kterou úsečka `napric` kříží nejblíž bodu: (ulice, bod na její ose, směr osy, vzdálenost od `bod`) nebo None."""
        nej, dosah = None, LineString([bod - napric * nejdal, bod + napric * nejdal])
        for o in self.plochy.osy:
            if o["cara"].distance(Point(bod)) > nejdal:
                continue
            for q in shapely.get_parts(o["cara"].intersection(dosah)):
                if q.is_empty:
                    continue
                q = np.array(q.centroid.coords[0])
                v = _bod(o["cara"], o["cara"].project(Point(q)))[1][0]
                d = np.hypot(*(q - bod))
                if abs(napric @ v) < 0.5 and (nej is None or d < nej[3]):
                    nej = o, q, v, d
        return nej

    def _prechody(self):
        """Přechody z dat města. Těch pár, které v nich chybí, je v pilot.json podle leteckého snímku."""
        useky = [(np.array(c.coords[0]), np.array(c.coords[-1]), kod) for kod in ("V7a", "V7b") for c in vodorovne.cary(self.data, kod)]
        useky += [(np.array(q["od"], float), np.array(q["do"], float), "V7a") for q in self.pilot.prechody]
        skupiny, self.prechodu_mimo = [], 0
        for a, b, kod in useky:                                        # dvě půlky s ostrůvkem uprostřed jsou jeden přechod
            u, stred = (b - a) / np.hypot(*(b - a)), (a + b) / 2
            ulice = self._ulice_v(stred, u, 5.5)
            if ulice is None:
                pul = np.hypot(*(b - a)) / 2
                self.prechodu_mimo += not self._bez_ulice(LineString([a, b]), self._zebra(stred, u, np.array([-u[1], u[0]]), -pul, pul) if kod == "V7a" else [])
                continue
            o, q, v, _ = ulice
            g = next((g for g in skupiny if g["kod"] == kod and np.hypot(*(g["q"] - q)) < 3.0 and abs(g["u"] @ u) > 0.9), None)
            if g is None:
                skupiny.append(g := dict(kod=kod, q=q, v=v, u=u, useky=[]))
            g["useky"].append(sorted(((a - g["q"]) @ g["u"], (b - g["q"]) @ g["u"])))
        pruhy, okoli, platne = [], [], []
        for g in skupiny:
            q, u, v = g["q"], g["u"], g["v"]
            pres = np.array([-u[1], u[0]])
            pres = pres * np.sign(pres @ v)                            # kolmo na přechod, zhruba ve směru ulice
            vpravo, vlevo = _prurez(self.silnice, q, u)
            od, do = min(k[0] for k in g["useky"]), max(k[1] for k in g["useky"])
            od, do = (-vlevo if od - 1.5 < -vlevo else od), (vpravo if do + 1.5 > vpravo else do)       # od obrubníku k obrubníku
            if do - od < 1.2:                                          # čára leží jen na okraji vozovky, přejít se po ní nedá
                self.prechodu_mimo += 1
                continue
            platne.append(g)
            useky = [(od, do)]
            if len(g["useky"]) > 1 and vpravo + vlevo > max(k[1] for k in g["useky"]) - min(k[0] for k in g["useky"]) - 1.5:
                hrany = sorted(g["useky"])                             # na užší vozovce místo na ostrůvek není a přechod vede vcelku
                useky = [(od if i == 0 else k[0], do if i == len(hrany) - 1 else k[1]) for i, k in enumerate(hrany)]
            for a, b in useky:
                if b - a < 1.2:
                    continue
                if g["kod"] == "V7b":                                  # místo pro přecházení: jen přerušované čáry po stranách
                    pruhy += [c for z in (1, -1) for c in _carkovana(LineString([q + u * a + pres * z * (PRECHOD / 2 + 0.2), q + u * b + pres * z * (PRECHOD / 2 + 0.2)]), 0.1, b - a - 0.1, 0.5, 0.5, 0.25)]
                    continue
                pruhy += self._zebra(q, u, v, a, b)
            okoli.append(_pas(LineString([q + u * (od - 0.5), q + u * (do + 0.5)]), PRECHOD + 1.0))
            g["useky"] = [(q + u * od, q + u * do)]
        self.plochy_prechodu = unary_union(okoli) if okoli else Polygon()
        self._z_dat(pruhy, okoli=0.0)
        self._cesty_pres(platne)

    @staticmethod
    def _zebra(q, u, v, a, b):
        """Pruhy přechodu, který vede z bodu q směrem u od a do b, pruhy jsou rovnoběžné se směrem jízdy v."""
        kolmo = abs(u[0] * v[1] - u[1] * v[0])
        s = np.arange(a + PREKOP * 1.1, b - PREKOP * 1.1 + 1e-6, 2 * PREKOP / kolmo)
        if not len(s):                                             # kratší než jediný pruh
            return []
        s += (b - PREKOP * 1.1 - s[-1]) / 2
        return list(_obdelnik(q + u * s[:, None], np.tile(v, (len(s), 1)), PRECHOD / kolmo, PREKOP))

    def _bez_ulice(self, cara, tvary):
        """Stopčára nebo přechod, u kterých mapa nezná osu ulice (odbočovací pruh za ostrůvkem, vjezd): jen se nakreslí. Vrátí, jestli je kam."""
        if cara.intersection(self.silnice).length < 0.8 * cara.length:
            return self._do_dvora(tvary)
        self._z_dat(tvary, okoli=0.0)
        return True

    def _do_dvora(self, tvary):
        """Skutečná značka na asfaltu, kam žádná silnice z mapy nevede. Vrátí, jestli se nakreslila."""
        pred = len(self.tvary)
        self._ulozit("cara", tvary, self.ve_dvore.buffer(-0.02), zbytek=0.6)
        self.znacek_ve_dvore += len(self.tvary) > pred
        return len(self.tvary) > pred

    def _cesty_pres(self, skupiny):
        """Kudy se po přechodech jde od chodníku k chodníku. Dvě poloviny silnice se přecházejí naráz, když mapa mezi nimi ostrůvek nemá.

        `prechody`: místa na ose ulice, `cesty`: [(začátek, konec)] na obrubnících.
        """
        rady = []
        for g in sorted(skupiny, key=lambda g: tuple(g["q"])):
            a, b = g["useky"][0]
            u = (b - a) / np.hypot(*(b - a))
            for r in rady:
                s, kolmo = (np.array([a, b]) - r["a"]) @ r["u"], np.array([-r["u"][1], r["u"][0]])
                if abs(u @ r["u"]) > 0.95 and np.abs((np.array([a, b]) - r["a"]) @ kolmo).max() < 2.0 and s.min() < r["konec"] + 5 and s.max() > r["zacatek"] - 5:
                    r["zacatek"], r["konec"] = min(r["zacatek"], s.min()), max(r["konec"], s.max())
                    break
            else:
                rady.append(dict(a=a, u=u, zacatek=0.0, konec=np.hypot(*(b - a))))
        self.cesty, self.prechodu_bez_brehu = [], 0
        kraj, uvnitr = self.silnice.boundary, self.silnice.buffer(-0.3)
        for r in rady:
            konce = []
            for z, s in ((-1, r["zacatek"]), (1, r["konec"])):
                b = r["a"] + r["u"] * s
                rovne = [np.array(c) for g in shapely.get_parts(LineString([b - r["u"] * z * 1.5, b + r["u"] * z * 3.0]).intersection(kraj)) if g.geom_type == "Point" for c in g.coords]
                if rovne:
                    konce.append(min(rovne, key=lambda c: np.hypot(*(c - b))))
                else:                                                  # rovně k obrubníku je daleko: na nejbližší, třeba na ostrůvek
                    c = np.array(shapely.shortest_line(Point(b), kraj).coords[-1])
                    konce.append(c if np.hypot(*(c - b)) < 6.0 else None)
            if any(c is None for c in konce):
                self.prechodu_bez_brehu += 1
                continue
            u = konce[1] - konce[0]
            for c in shapely.get_parts(LineString(konce).intersection(uvnitr)):       # skutečný ostrůvek přechod rozdělí
                if c.geom_type == "LineString" and c.length > 1.0:
                    v = u / np.hypot(*u) * 0.3
                    self.cesty.append((np.array(c.coords[0]) - v, np.array(c.coords[-1]) + v))
        self.prechody = []
        for a, b in self.cesty:
            cara = LineString([a, b])
            osa = [q for o in self.plochy.osy for q in shapely.get_parts(o["cara"].intersection(cara)) if q.geom_type == "Point"]
            stred = min(osa, key=lambda q: q.distance(cara.centroid), default=cara.centroid)
            self.prechody.append(stred.coords[0])
            self.plochy.snizene += [(*a, PRECHOD / 2 + 0.3), (*b, PRECHOD / 2 + 0.3)]
        self.prechody = np.array(self.prechody).reshape(-1, 2)

    def _mista_bez_car(self):
        """Odhad: konce ulic, kde je na obou stranách chodník a vozovka se přechází, i když tam čáry nejsou. Obrubník je tam snížený."""
        p = self.plochy
        chodniky = unary_union([p.podle_druhu[d] for d in ("chodnik", "chodnik_centrum") if d in p.podle_druhu])
        shapely.prepare(chodniky)
        mista, hotove = [], []
        for o in p.osy:
            if o["kostky"] or not o["nazev"] or (o["hlavni"] and o["smer"]) or o["cara"].length < 34:
                continue
            for konec in (0, 1):
                if 0 < o["volno"][konec] < 17:
                    mista.append((-o["cara"].length, o, konec))
        for _, o, konec in sorted(mista, key=lambda m: (m[0], m[2])):
            g = o["cara"]
            t = o["volno"][konec] + 0.5 + PRECHOD / 2
            b, v = _bod(g, t if konec == 0 else g.length - t)
            b, v = b[0], v[0]
            vpravo = np.array([-v[1], v[0]])
            w = _prurez(self.jizdni, b, vpravo)
            if not 2 < min(w) or sum(w) > o["sirka"] + 2.6 or Point(b).within(self.na_mostech):
                continue
            if not all(chodniky.contains(Point(b + vpravo * z * (q + 0.8))) for z, q in zip((1, -1), w)):
                continue
            if any(np.hypot(*(b - h)) < 14 for h in [*self.prechody, *hotove]):
                continue
            hotove.append(b)
            for z, s in zip((1, -1), w):
                p.snizene.append((*(b + vpravo * z * s), PRECHOD / 2 + 0.3))
        self.mista_bez_car = np.array(hotove).reshape(-1, 2)
        self.u_prechodu = unary_union([self.plochy_prechodu.buffer(2.2), *(Point(b).buffer(4.2) for b in hotove)])

    def _stopcary(self):
        """Stopčáry z dat. Každá patří ke směru jízdy, který před ní zastavuje; která leží mimo naši vozovku, posune se na ni podél sebe.

        `stopcary`: [dict(cara, smer)], `cara` jde napříč pruhem prostředkem čáry, `smer` je směr jízdy.
        """
        self.stopcary, self.stopcar_mimo, self.stopcar_posunuto = [], 0, 0
        moznosti = []
        for c in vodorovne.cary(self.data, "V5"):
            a, b = np.array(c.coords[0]), np.array(c.coords[-1])
            u, stred = (b - a) / np.hypot(*(b - a)), (a + b) / 2
            ulice = self._ulice_v(stred, u, 8.0)
            if ulice is None and c.intersection(self.silnice).length > 0.8 * c.length:
                ulice = self._ulice_v(stred, u, 17.0)                  # odbočovací pruh nebo jízdní pás daleko od osy
            if ulice is None:
                self.stopcar_mimo += not self._bez_ulice(c, [_pas(c, STOPCARA)])
                continue
            o, q, v, d = ulice
            smer = v * (o["smer"] or self._ke_krizovatce(o, q, stred, v))
            moznosti.append((d, u, smer, o, q, c))
        for d, u, smer, o, q, c in sorted(moznosti, key=lambda m: m[0]):
            kus = max(shapely.get_parts(c.intersection(self.silnice)), key=lambda k: k.length, default=None)
            dal = [s for s in self.stopcary if s["smer"] @ smer > 0.8 and np.hypot(*(s["q"] - q)) < 25]
            if kus is None or kus.length < 2.4:                        # „nesedí“: stejně daleko od křižovatky, ale přes náš jízdní pruh
                if dal:
                    self.stopcar_mimo += 1                             # tenhle směr už svou čáru má, druhá patří pruhu, který mapa nemá
                    continue
                u = u * np.sign(u @ np.array([-smer[1], smer[0]]))
                w, vlevo = _prurez(self.silnice, q, u)
                kus = LineString([q + u * (0.2 if not o["smer"] else 0.2 - vlevo), q + u * (min(w, 8.0) - 0.2)])
                self.stopcar_posunuto += 1
            self.stopcary.append(dict(cara=kus, smer=smer, q=q))
        self._z_dat([_pas(s["cara"], STOPCARA) for s in self.stopcary], okoli=0.1)

    def _ke_krizovatce(self, ulice, q, stred, v):
        """Kterým směrem se jede přes stopčáru v obousměrné ulici: před ní je přechod nebo křižovatka blíž než za ní. Jinak se jezdí vpravo."""
        g = ulice["cara"]
        s, dal = g.project(Point(q)), {1: [99.0], -1: [99.0]}
        for konec, z in ((0, -1), (1, 1)):
            if ulice["volno"][konec]:
                dal[z].append((s if z < 0 else g.length - s) - ulice["volno"][konec] / 2)
        for c in self.cesty:
            for b in shapely.get_parts(g.intersection(LineString(c))):
                if b.geom_type == "Point":
                    d = g.project(b) - s
                    dal[1 if d > 0 else -1].append(abs(d))
        rozdil = min(dal[-1]) - min(dal[1])
        return (1 if rozdil > 0 else -1) if abs(rozdil) > 5 else (1 if (stred - q) @ np.array([-v[1], v[0]]) > 0 else -1)

    # ------------------------------------------------------------ čáry

    def _ulozit(self, material, tvary, kde, barva=BILA, natoceni=0.0, na_moste=False, zbytek=0.35):
        """Ořízne tvary na plochu, kde smějí být, a zahodí nesmyslně malé kousky."""
        tvary = np.asarray(list(tvary), dtype=object)
        if not len(tvary) or kde.is_empty:
            return
        shapely.prepare(kde)
        cele = shapely.contains(kde, tvary)
        orez = shapely.intersection(tvary[~cele], kde)
        orez = orez[shapely.area(orez) > zbytek * shapely.area(tvary[~cele])]
        for g in [*tvary[cele], *(c for g in orez for c in _plochy(g, 0.01))]:
            self.tvary.append((material, g, barva, natoceni, na_moste))

    def _z_dat(self, tvary, okoli=0.2, barva=BILA, zbytek=0.35, na_moste=None):
        """Uloží skutečné značení. `okoli` = jak daleko od přechodů má skončit, `na_moste` = jen na mostech, jen na zemi, nebo (None) podle místa."""
        smi = self.silnice.buffer(-0.05)
        if okoli:
            smi = smi.difference(self.plochy_prechodu.buffer(okoli - 0.5))
        pred = len(self.tvary)
        if na_moste is not True:
            self._ulozit("cara", tvary, smi if na_moste is False else smi.difference(self.na_mostech), barva, zbytek=zbytek)
        if na_moste is not False:
            self._ulozit("cara", tvary, smi.intersection(self.na_mostech), barva, na_moste=True, zbytek=zbytek)
        self.skutecne += [t[1] for t in self.tvary[pred:]]

    def _na_zemi_a_na_mostech(self, cary):
        """Rozdělí čáry podle toho, kde leží. Co vede pod mostem napříč, patří silnici dole."""
        zem, mosty = [], []
        for c in cary:
            for m, g in self.plochy.vozovka_na_mostech:
                for kus in shapely.get_parts(c.intersection(g)):
                    if kus.geom_type != "LineString" or kus.length < 0.1:
                        continue
                    osa, stred = mistni(self.pilot, m.osa), kus.interpolate(0.5, True)
                    if abs(_bod(osa, osa.project(stred))[1][0] @ _bod(kus, kus.length / 2)[1][0]) > 0.7:
                        mosty.append(kus)
                        c = c.difference(g.buffer(1e-6))
            zem += [k for k in shapely.get_parts(c) if k.geom_type == "LineString" and k.length > 0.1]
        return zem, mosty

    def _k_obrubniku(self, cary, od_kraje=OD_OBRUBNIKU):
        """Čáry, které vedou podél obrubníku. Kde podle dat vycházejí mimo naši vozovku, posunou se na její kraj: (na místě, posunuté)."""
        uvnitr, na_miste, posunute = self.silnice.buffer(-od_kraje), [], []
        shapely.prepare(uvnitr)
        for c in cary:
            s = np.linspace(0, c.length, max(int(c.length / 0.5), 1) + 1)
            b = shapely.get_coordinates(shapely.line_interpolate_point(c, s))
            venku = ~shapely.contains_xy(uvnitr, *b.T)
            d = shapely.distance(uvnitr, shapely.points(b))
            if venku.any():
                b[venku] = shapely.get_coordinates(shapely.shortest_line(uvnitr, shapely.points(b[venku])))[::2]
            krok = np.hypot(*np.diff(b, axis=0).T)
            ok = (d < NEJDAL)[1:] & (d < NEJDAL)[:-1] & (krok < 1.3) & (krok > 0.05)
            presne = ~(venku[1:] | venku[:-1])
            for ktere, kam, aspon in ((ok & presne, na_miste, 1.0), (ok & ~presne, posunute, 3.0)):
                for i, j in _useky(ktere):
                    if (j - i) * 0.5 >= aspon:
                        kam.append(LineString(b[i:j + 1]).simplify(0.04))
        return na_miste, posunute

    def _podelne(self):
        """Dělicí a vodicí čáry, žluté zákazy stání a přejezdy pro cyklisty podle dat."""
        cary = lambda *kody: vodorovne.cary(self.data, *kody)
        hlavni = unary_union([o["cara"].buffer(o["sirka"] / 2 + 6) for o in self.plochy.osy if o["hlavni"]] or [Polygon()])
        u_krizovatky = shapely.union_all(shapely.points(self.krizovatky).tolist() or [Polygon()]).buffer(V_KRIZOVATCE)
        na_miste, posunute = self._k_obrubniku(cary("V4"))
        vedle = unary_union(cary("V1a", "V1b", "V2a", "V2b") + na_miste).buffer(1.0)
        posunute = [k for c in posunute for k in shapely.get_parts(c.difference(vedle)) if k.geom_type == "LineString" and k.length > 3]      # jinak by vedle sebe byly dvě čáry
        self.vodicich_m = sum(c.length for c in na_miste), sum(c.length for c in posunute)
        zlute, zlute_posunute = self._k_obrubniku(cary("V12c"), 0.19)
        zlute_prerusovane = sum(self._k_obrubniku(cary("V12d"), 0.19), [])
        zlute += zlute_posunute + [c for c in cary("V12a") if c.intersection(self.silnice).length > 0.7 * c.length]
        self.delici, self.mezi_pruhy = 0, cary("V1a", "V1b", "V2a", "V2b") + na_miste      # mezi nimi jezdí auta (doprava.py)
        for na_moste in (False, True):
            tady = lambda c: self._na_zemi_a_na_mostech(c)[na_moste]
            plne = [_pas(c, CARA) for c in tady(cary("V1a"))] + [_pas(c.offset_curve(z * CARA), CARA) for c in tady(cary("V1b")) for z in (1, -1)]
            kraje = [_pas(c, 2 * CARA if c.intersection(hlavni).length > c.length / 2 else CARA) for c in tady(na_miste + posunute)]
            carky = [k for c in tady(cary("V2a")) for k in _carkovana(c, 0, c.length, 3.0, 6.0)]
            for c in tady(cary("V2b")):
                carky += _carkovana(c, 0, c.length, *((1.5, 1.5) if c.intersection(u_krizovatky).length > c.length / 2 else (3.0, 1.5)))
            carky += [k for c in tady(cary("V8b")) for k in _carkovana(c, 0, c.length, 0.5, 0.5, 0.5)]
            self.delici += len(plne) + len(carky)
            self._z_dat(_plochy(unary_union(plne), 0.05), zbytek=0.0, na_moste=na_moste)
            self._z_dat(carky, na_moste=na_moste)
            zluta = [_pas(c, CARA) for c in tady(zlute)] + [k for c in tady(zlute_prerusovane) for k in _carkovana(c, 0, c.length, 1.5, 1.5)]
            self._z_dat(_plochy(unary_union(zluta), 0.03), barva=ZLUTA, zbytek=0.0, na_moste=na_moste)
            pred = len(self.skutecne)
            self._z_dat(_plochy(unary_union(kraje), 0.05), zbytek=0.0, na_moste=na_moste)        # po přitažení se můžou sejít, spojené neproblikávají
            self.kraje += self.skutecne[pred:]
            del self.skutecne[pred:]                                   # podél vodicí čáry se parkovat smí
        self._z_dat(vodorovne.plochy(self.data, "V12b"), barva=ZLUTA, zbytek=0.0)

    def _stiny_a_sipky(self):
        """Šikmé pruhy V13a a šipky. U některých šipek mají data i obrys, ostatní jsou v pilot.json podle leteckého snímku.

        `sipky`: [(místo, směr, obrys)], doprava podle nich kontroluje směr jízdy. `sipek_mimo`: místa šipek, které na naši vozovku nevyšly.
        """
        tvary = []
        for g in self.data.get("V13a", []):
            casti = [c for c in shapely.get_parts(g) if c.geom_type == "LineString"]
            if not casti:
                continue
            obal = unary_union(shapely.get_parts(shapely.polygonize(shapely.get_parts(shapely.node(shapely.multilinestrings(casti))))))
            if obal.is_empty:
                continue
            obvod = obal.boundary
            tvary += [_pas(c, CARA).intersection(obal) for c in shapely.get_parts(shapely.line_merge(obvod)) if c.geom_type == "LineString"]
            for c in casti:
                uvnitr = c.difference(obvod.buffer(0.08))
                tvary += [_pas(k, PREKOP).intersection(obal) for k in shapely.get_parts(uvnitr) if k.geom_type == "LineString" and k.length > 0.4]
        self.stinu = len(tvary)
        self._z_dat([c for c in _plochy(unary_union(tvary), 0.02)], zbytek=0.0)
        sipky = vodorovne.plochy(self.data, "V9a")
        self.sipky = [(np.array(s.centroid.coords[0]), _smer_sipky(s), s) for s in sipky]
        for x, y, smer, druh in self.pilot.sipky.get("seznam", ()):
            v = np.array([np.cos(np.radians(smer)), np.sin(np.radians(smer))])
            self.sipky.append((np.array([x, y], float), v, _polozit(SIPKY[druh], (x, y), v)))
        kde = self.silnice.buffer(0.1)
        self.sipek_mimo = [np.round(b).tolist() for b, _, s in self.sipky if not kde.contains(s) and not self._do_dvora([s])]
        self.sipky = [s for s in self.sipky if kde.contains(s[2])]
        self._z_dat([s for _, _, s in self.sipky])

    def _stani(self):
        """Vyznačená parkovací stání: řady V10a, V10b a V10c, parkovací pruhy V10d a symboly vozíčkáře.

        `stani`: [(střed, směr auta čelem od jízdního pruhu, druh řady, vyhrazené?)], `plocha_stani`: kde všude jsou.
        """
        rady = self.plochy.rady
        self.stani = [(s[0], s[1], r.kod, i in r.vyhrazena) for r in rady for i, s in enumerate(r.stani)]
        self.plocha_stani = unary_union([s[2] for r in rady for s in r.stani] or [Polygon()])
        prechody = self.plochy_prechodu.buffer(-0.3)
        d = self.plochy.podle_druhu
        self.smi_stani = unary_union([self.silnice, *(d[k] for k in ("parkoviste", "namesti") if k in d), parkovani.plocha(rady)]).difference(self.na_mostech)
        pred = len(self.tvary)
        for c in vodorovne.cary(self.data, "V10d"):
            self._ulozit("cara", _carkovana(c, 0, c.length, 0.5, 0.5, 0.25), self.smi_stani.difference(prechody))
        cary = _plochy(unary_union([_pas(c, CARA) for r in rady for c in r.cary]), 0.03)
        self._ulozit("cara", cary, self.smi_stani.difference(prechody), zbytek=0.3)
        for r in rady:
            for b, v in r.symboly:
                self._ulozit("cara", [_polozit(SYMBOL_VOZICKARE, b, v)], self.smi_stani.difference(prechody), zbytek=0.9)
        self.skutecne += [t[1] for t in self.tvary[pred:]] + [self.plocha_stani]

    def _parkovani(self):
        """Místa, kde se podél obrubníku parkuje, i když tam žádné čáry nejsou. Je to odhad podle šířky ulice, proto se nic nemaluje."""
        self.podelna_stani, self.zrusenych_stani = [], 0                # místo: (střed, směr osy, strana, na kostkách?)
        for osa, strana, kostky in self.plochy.parkovani:
            n = max(int(osa.length // 5.75), 1)
            b, v = _bod(osa, (np.arange(n) + 0.5) * osa.length / n)
            stredy = b + np.column_stack([-v[:, 1], v[:, 0]]) * strana * povrchy.PARKOVACI_PRUH / 2
            volna = ~shapely.intersects(_obdelnik(stredy, v, osa.length / n - 0.3, povrchy.PARKOVACI_PRUH - 0.3), self.skutecne)      # v řadicím pruhu, u žluté čáry ani přes vyznačené stání
            self.zrusenych_stani += int((~volna).sum())
            if osa.length / n > 5.2:
                self.podelna_stani += [(q, w, strana, kostky) for q, w, ok in zip(stredy, v, volna) if ok]

    # ------------------------------------------------------------ koleje

    def _koleje(self, linie):
        p = self.pilot
        self.tramvaje = 0.0
        for l in linie:
            if l["druh"] != "tramvaj":
                continue
            g = _vyhlad(mistni(p, l["geometrie"]))
            s, b, smer = vozovky._body_podel(l["geometrie"], 1.0)
            most = np.isfinite(vozovky.vyska_na_moste(self.mosty, b, smer, cislo=l["cislo_cary"]))
            osy = [g.offset_curve(z * 1.55) for z in (1, -1)] if not l["jedna_kolej"] else [g]
            for osa in osy:
                if osa.geom_type != "LineString" or osa.is_empty:
                    continue
                self.tramvaje += osa.length
                for na_moste, maska in ((False, ~most), (True, most)):
                    for od, do in _rozsahy(maska, s, osa.length / g.length):
                        kus = substring(osa, od, do)
                        if kus.length < 0.5:
                            continue
                        for z in (1, -1):
                            for posun, sire, barva, material in ((0.0, 0.06, OCEL, "kov"), (-0.052, 0.044, SPARA, "cara")):
                                hrana = kus.offset_curve(z * (ROZCHOD / 2 + 0.03 + posun))
                                self.tvary += [(material, c, barva, 0.0, na_moste) for c in _plochy(_pas(hrana, sire))]
        # Na nádraží zná ZABAGED jen jednu osu, ostatní koleje vedou souběžně s ní.
        kolejiste = unary_union(_plochy(self.plochy.podle_druhu.get("kolejiste", Polygon())))
        for l in linie:
            if l["druh"] != "zeleznice" or kolejiste.is_empty:
                continue
            g = mistni(p, l["geometrie"])
            c = np.asarray(g.coords)
            za, pred = (c[0] - c[1]) / np.hypot(*(c[0] - c[1])), (c[-1] - c[-2]) / np.hypot(*(c[-1] - c[-2]))
            g = LineString(np.vstack([c[0] + za * 900, c, c[-1] + pred * 900]))
            kde = kolejiste.buffer(-1.7)
            for i in range(-30, 31):
                osa = g.offset_curve(i * OSY_KOLEJI, quad_segs=16) if i else g
                kusy = osa.intersection(kde)
                for kus in getattr(kusy, "geoms", [kusy]):
                    if kus.geom_type == "LineString" and kus.length > 30:
                        self.kolejnice.append(kus.simplify(0.02))

    def usad_koleje(self, zem):
        """Rozdělí koleje na kusy po zemi a po mostech. Kde by na zemi prudce klesaly (svah vedle trati, podjezd bez mostu), kolej není."""
        kusy, nula = [], self.pilot.vyska_pocatku_m
        for osa in self.kolejnice:
            s = np.append(np.arange(0, osa.length - 0.5, 1.0), osa.length)
            b, v = _bod(osa, s)
            most = vozovky.vyska_na_moste(self.mosty, np.column_stack(self.pilot.z_mistnich(*b.T)), v * [1, -1]) - nula
            z = zem.vyska(*b.T)
            most[~(most > z - 0.3)] = np.nan
            nahore = np.isfinite(most)
            prudce = np.zeros(len(s), bool)
            for i in np.nonzero((np.abs(z[6:] - z[:-6]) > 6 * SKLON_KOLEJE) & ~nahore[6:] & ~nahore[:-6])[0]:
                prudce[i:i + 7] = True
            for na_moste, maska in ((False, ~nahore & ~prudce), (True, nahore)):
                for od, do in _rozsahy(maska, s, 1.0):
                    if do - od > 15 or na_moste and do - od > 2:
                        kus = substring(osa, od, do)
                        kusy.append((kus.segmentize(24), LineString(np.column_stack([s, most])[nahore]) if na_moste and nahore.sum() > 1 else None, od))
                        self.tvary.append(("koleje", _pas(kus, KOLEJOVE_POLE), POVRCHY["kolejiste"][1], kus, na_moste))
        self.kolejnice = kusy

    def bez_koleji(self, porost):
        """Stromy, které nestojí v kolejích. Souběžné koleje na nádražích ZABAGED nezná, hledání stromů o nich proto neví."""
        if not self.kolejnice or not porost:
            return porost
        koleje = shapely.STRtree([k[0] for k in self.kolejnice])
        v_koleji = set(koleje.query(shapely.points([[s["x"], s["y"]] for s in porost]), predicate="dwithin", distance=KOLEJOVE_POLE / 2 + 0.3)[0])
        return [s for i, s in enumerate(porost) if i not in v_koleji]

    # ------------------------------------------------------------ náměstí

    def _namesti(self):
        """Pásy světlejší dlažby, které dělí náměstí na čtverce."""
        g = self.plochy.podle_druhu.get("namesti", Polygon())
        if g.is_empty:
            return
        u = self.plochy.smer_namesti
        a, b, stred = np.array([np.cos(u), np.sin(u)]), np.array([-np.sin(u), np.cos(u)]), np.asarray(g.centroid.coords[0])
        r = np.hypot(g.bounds[2] - g.bounds[0], g.bounds[3] - g.bounds[1]) / 2
        q = np.arange(-(r // VZOR_NAMESTI), r // VZOR_NAMESTI + 1) * VZOR_NAMESTI
        podel = _obdelnik(stred + b * q[:, None], np.tile(a, (len(q), 1)), 2 * r, 0.34)
        napric = shapely.difference(_obdelnik(stred + a * q[:, None], np.tile(b, (len(q), 1)), 2 * r, 0.34), unary_union(podel))
        uvnitr = g.buffer(-0.3)
        for v in (*podel, *napric):
            self.tvary += [("kostky", c, (166, 160, 150), u, False) for c in _plochy(v.intersection(uvnitr), 0.05)]

    # ------------------------------------------------------------ výstup

    def _zem_na_mostech(self, zem):
        """Trojúhelníky země, které jsou nad mostovkou nebo těsně pod ní: (trojúhelníky, výšky).

        Kde na konci mostu vozovka na zemi skoro splývá s mostovkou, dostane asfalt i mostovka, ať mezi nimi neprosvítá beton.
        """
        stred, vyber = zem.troj.mean(1), np.zeros(len(zem.troj), bool)
        asfalt = np.array([d == "vozovka" for d, _ in zem.oblasti])[zem.oblast]
        for m in self.mosty:
            deska = mistni(self.pilot, m.deska)
            i = np.nonzero(shapely.contains_xy(deska, *stred.T))[0]
            deska_z = vozovky.vyska_mostovky(m.objekty, *self.pilot.z_mistnich(*zem.troj[i].reshape(-1, 2).T)) - self.pilot.vyska_pocatku_m
            rozdil = zem.z[i] - deska_z.reshape(-1, 3)
            vyber[i[(np.nanmax(np.where(np.isfinite(rozdil), rozdil, -9), axis=1) > -0.02) & (np.nanmin(np.where(np.isfinite(rozdil), rozdil, 9), axis=1) < 0.6)]] = True
            u_hrany = i[(np.nanmax(np.abs(np.where(np.isfinite(rozdil), rozdil, 0)), axis=1) < 0.35) & np.isfinite(rozdil).any(1) & asfalt[i]]
            self.tvary += [("asfalt", g, POVRCHY["vozovka"][1], 0.0, True) for g in
                           _plochy(unary_union(shapely.polygons(zem.troj[u_hrany]).tolist()).buffer(0.15, join_style="mitre").intersection(deska), 0.05)]
        return zem.troj[vyber], zem.z[vyber]

    def bloky(self, zem, bloku):
        """Položí všechno na hotovou zem a mosty, jen to, co patří tomuhle čtverci. Vrátí {název bloku: [(materiál, body, normály, uv, trojúhelníky, barvy)]}."""
        from .zem import mostovka, poloz
        vysky_mostu = [mostovka(self.pilot, m) for m in self.mosty]
        plochy_ = {False: (zem.troj, zem.z), True: tuple(np.concatenate(v) for v in zip(*vysky_mostu)) if vysky_mostu else (np.zeros((0, 3, 2)), np.zeros((0, 3)))}
        pul = self.pilot.jadro_m / 2
        jadro = shapely.box(-pul, -pul, pul, pul)
        konce = self._zem_na_mostech(zem)
        casti = {}
        self.vyrobeno = {}
        for na_moste in (False, True):
            for material in MATERIALY:
                vyber = [(t[0], c, *t[2:]) for t in self.tvary if t[0] == material and t[4] == na_moste
                         for c in ([t[1]] if jadro.contains(t[1]) else _plochy(t[1].intersection(jadro), 1e-4))]
                if not vyber:
                    continue
                nad = NAD_ZEMI[material] + (0.006 if na_moste and material != "asfalt" else 0)
                b, t, c = poloz([v[1] for v in vyber], *plochy_[na_moste], nad)
                if na_moste:                    # na koncích mostu zem mostovku o chlup překrývá, tam to musí ležet i na ní
                    b2, t2, c2 = poloz([v[1] for v in vyber], *konce, nad)
                    b, t, c = np.concatenate([b, b2]), np.concatenate([t, t2 + len(b)]), np.concatenate([c, c2])
                self.vyrobeno[material, na_moste] = len(t)
                if not len(t):
                    continue
                barvy = np.array([v[2] for v in vyber], float)[c]
                uv = np.zeros((len(b), 2))
                if material == "koleje":
                    for i, v in enumerate(vyber):
                        ano = c == i
                        bod = shapely.points(b[ano, :2])
                        s = shapely.line_locate_point(v[3], bod)
                        p, q = shapely.get_coordinates(shapely.line_interpolate_point(v[3], s)), _bod(v[3], s)[1]
                        stranou = (b[ano, 1] - p[:, 1]) * q[:, 0] - (b[ano, 0] - p[:, 0]) * q[:, 1]
                        uv[ano] = np.column_stack([s, stranou + KOLEJOVE_POLE / 2])
                else:
                    u = np.array([v[3] for v in vyber], float)[c]
                    uv = np.column_stack([b[:, 0] * np.cos(u) + b[:, 1] * np.sin(u), -b[:, 0] * np.sin(u) + b[:, 1] * np.cos(u)])
                casti.setdefault(material, []).append((b, np.tile([0.0, 0, 1], (len(b), 1)) if na_moste else None, uv, t, barvy))
        for osa, profil, od in self.kolejnice:
            for z in (1, -1):
                for c in shapely.get_parts(osa.offset_curve(z * (ROZCHOD / 2 + 0.035)).intersection(jadro)):
                    if c.geom_type == "LineString" and c.length > 1:
                        c = shapely.get_coordinates(c.segmentize(2.0))          # až po odsunutí: to by body na rovince zase vynechalo
                        h = zem.vyska(*c.T) if profil is None else np.interp(od + shapely.line_locate_point(osa, shapely.points(c)), *shapely.get_coordinates(profil).T)
                        casti.setdefault("kov", []).append(_model_kolejnice(*_bez_zbytecnych(c, h)))
        return _do_bloku(casti, zem, bloku)


def _smer_sipky(obrys):
    """Směr jízdy podle obrysu šipky: od konce dříku ke špičce. Dřík končí tupě, hrot ostře."""
    r = np.asarray(obrys.minimum_rotated_rectangle.exterior.coords)
    a, b = r[1] - r[0], r[2] - r[1]
    v = (a if np.hypot(*a) > np.hypot(*b) else b) / max(np.hypot(*a), np.hypot(*b))
    stred, delka = r[:4].mean(0), max(np.hypot(*a), np.hypot(*b))
    konec = lambda z: obrys.intersection(LineString([stred + z * v * (delka / 2 - 0.15), stred + z * v * delka]).buffer(5, cap_style="flat"))
    return v if konec(1).area < konec(-1).area else -v


def _useky(maska):
    """Souvislé úseky, kde maska platí: (první, za posledním)."""
    hrany = np.flatnonzero(np.diff(np.concatenate([[0], np.asarray(maska, int), [0]])))
    return list(zip(hrany[::2], hrany[1::2]))


def _rozsahy(maska, s, meritko):
    for a, b in _useky(maska):
        yield (0.0 if a == 0 else (s[a - 1] + s[a]) / 2) * meritko, (s[-1] if b == len(s) else (s[b - 1] + s[b]) / 2) * meritko


def _bez_zbytecnych(c, h, tolerance=0.02):
    """Vynechá body čáry, bez kterých se její poloha ani výška nezmění o víc než `tolerance` metrů."""
    b, nech, hledej = np.column_stack([c, h]), np.zeros(len(c), bool), [(0, len(c) - 1)]
    nech[[0, -1]] = True
    while hledej:
        i, j = hledej.pop()
        if j - i < 2:
            continue
        u = b[j] - b[i]
        t = np.clip((b[i + 1:j] - b[i]) @ u / max(u @ u, 1e-12), 0, 1)
        vedle = np.linalg.norm(b[i + 1:j] - b[i] - t[:, None] * u, axis=1)
        k = int(vedle.argmax())
        if vedle[k] > tolerance:
            nech[i + 1 + k] = True
            hledej += [(i, i + 1 + k), (i + 1 + k, j)]
    return c[nech], h[nech]


def _model_kolejnice(c, h, vyska=0.13, sire=0.07):
    """Kolejnice jako nízký hranol bez spodku. `c`: body v půdorysu, `h`: jejich výšky."""
    s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(c, axis=0).T))])
    v = np.gradient(c, axis=0)
    v /= np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)
    q, m = np.column_stack([-v[:, 1], v[:, 0]]), len(c)
    body, normaly, uv, troj = [], [], [], []
    for k, (a, dole, b, nahore, n) in enumerate(((-1, 0.0, -1, vyska, (-1, 0)), (-1, vyska, 1, vyska, (0, 1)), (1, vyska, 1, 0.0, (1, 0)))):
        for strana, h1 in ((a, dole), (b, nahore)):
            body.append(np.column_stack([c + q * strana * sire / 2, h + h1]))
            normaly.append(np.column_stack([q * n[0], np.full(m, n[1])]))
            uv.append(np.column_stack([s, np.full(m, strana * sire / 2)]))
        i = np.arange(m - 1) + 2 * m * k
        troj += [np.column_stack([i, i + 1, i + m + 1]), np.column_stack([i, i + m + 1, i + m])]
    return np.concatenate(body), np.concatenate(normaly), np.concatenate(uv), np.concatenate(troj), np.tile(np.array(OCEL, float), (6 * m, 1))


def _do_bloku(casti, zem, bloku):
    modely = {}
    for material, kusy in casti.items():
        posun = np.cumsum([0] + [len(k[0]) for k in kusy[:-1]])
        b = np.concatenate([k[0] for k in kusy])
        hladke = np.column_stack(zem.normaly(*b[:, :2].T).T[[0, 2, 1]])
        n = np.concatenate([k[1] if k[1] is not None else hladke[p:p + len(k[0])] for k, p in zip(kusy, posun)])
        uv, barvy = (np.concatenate([k[i] for k in kusy]) for i in (2, 4))
        t = np.concatenate([k[3] + p for k, p in zip(kusy, posun)])
        # Přední strana musí koukat ven: pořadí bodů srovnáme podle normály.
        u, v = b[t[:, 1]] - b[t[:, 0]], b[t[:, 2]] - b[t[:, 0]]
        opacne = (np.cross(u, v) * n[t].sum(1)).sum(1) < 0
        t[opacne] = t[opacne][:, ::-1]
        t = t[:, ::-1]                                  # po přehození os na glTF se strany obrátí
        stred = b[t].mean(1)
        pul = zem.pilot.jadro_m / 2
        r, s = (np.clip(((stred[:, k] + pul) / (2 * pul / bloku)).astype(int), 0, bloku - 1) for k in (1, 0))
        for kam in np.unique(r * 10 + s):
            c = t[r * 10 + s == kam]
            pouzite, nove = np.unique(c, return_inverse=True)
            modely.setdefault(f"znaceni_{kam:02d}", []).append(
                (material, b[pouzite][:, [0, 2, 1]], n[pouzite][:, [0, 2, 1]], uv[pouzite], nove.reshape(-1, 3), barvy[pouzite]))
    return dict(sorted(modely.items()))
