"""Co leží na zemi navrch: bílé značení, asfalt na mostech, tramvajové a železniční koleje, vzor dlažby na náměstí.

Všechno je jen vidět, kolize tyhle tenké vrstvy nemají. Kde přesně ve skutečnosti přechody a čáry jsou, otevřená data
neříkají: rozmístění je odhad podle šířky ulice, směru provozu a tvaru křižovatek. Rozměry jsou podle českých předpisů.
Souřadnice jsou místní metry: x = východ, y = jih.
"""
import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import substring, unary_union

from . import povrchy, vozovky
from .povrchy import POVRCHY, STRED_MESTA, V_ROVINE, _plochy, _uzavri, mistni

BILA, SPARA, OCEL = (208, 207, 201), (52, 51, 49), (150, 146, 140)
MATERIALY = ("asfalt", "cara", "kov", "kostky", "koleje")
NAD_ZEMI = {"asfalt": 0.005, "kostky": 0.004, "koleje": 0.012, "kov": 0.009, "cara": 0.009}     # metry; na mostě přijde ještě asfalt pod to
CARA, PREKOP = 0.125, 0.5                # tloušťka čáry a pruhu přechodu
PRECHOD = 3.0                            # délka přechodu ve směru jízdy
ROZCHOD = 1.435
OSY_KOLEJI = 4.9                         # vzdálenost sousedních kolejí na nádraží
KOLEJOVE_POLE = 2.9                      # šířka pásu se štěrkem a pražci
VZOR_NAMESTI = 5.2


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
        self._konce(domy)
        self._prechody()
        self._delici_cary(domy)
        self._parkovani()
        self._parkoviste()
        self._koleje(linie)
        self._namesti()
        for _, g in plochy.vozovka_na_mostech:
            self.tvary.append(("asfalt", g, POVRCHY["vozovka"][1], 0.0, True))

    def mimo_vozovku(self):
        """Plocha bílých čar, které neleží na asfaltu."""
        smi = unary_union([self.vozovka, self.na_mostech, self.plochy.podle_druhu.get("parkoviste", Polygon())]).buffer(0.01)
        bile = np.array([t[1] for t in self.tvary if t[0] == "cara" and t[2] == BILA], dtype=object)
        shapely.prepare(smi)
        venku = bile[~shapely.contains(smi, bile)]
        return float(shapely.area(shapely.difference(venku, smi)).sum())

    # ------------------------------------------------------------ křižovatky

    def _konce(self, domy):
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

    def _prechody(self):
        """Přechody přes ulice u křižovatek, kde je na obou stranách chodník."""
        p = self.plochy
        chodniky = unary_union([p.podle_druhu[d] for d in ("chodnik", "chodnik_centrum") if d in p.podle_druhu])
        shapely.prepare(chodniky)
        mista, hotove, pruhy = [], [], []
        for o in p.osy:
            if o["kostky"] or not o["nazev"] or (o["hlavni"] and o["smer"]) or o["cara"].length < 34:
                continue
            for konec in (0, 1):
                if 0 < o["volno"][konec] < 17:
                    mista.append((-o["cara"].length, o, konec))
        self.stopcary = []
        for _, o, konec in sorted(mista, key=lambda m: (m[0], m[2])):
            g = o["cara"]
            t = o["volno"][konec] + 0.5 + PRECHOD / 2
            b, v = _bod(g, t if konec == 0 else g.length - t)
            b, v = b[0], v[0] * (1 if konec else -1)                       # směr jízdy ke křižovatce
            vpravo = np.array([-v[1], v[0]])
            w = _prurez(self.jizdni, b, vpravo)
            if not 2 < min(w) or sum(w) > o["sirka"] + 2.6 or Point(b).within(self.na_mostech):
                continue
            if not all(chodniky.contains(Point(b + vpravo * z * (q + 0.8))) for z, q in zip((1, -1), w)):
                continue
            if any(np.hypot(*(b - h)) < 14 for h in hotove):
                continue
            hotove.append(b)
            q = np.arange(-w[1] + PREKOP * 0.9, w[0] - PREKOP * 0.6, 2 * PREKOP)
            q += (w[0] - PREKOP * 0.9 - q[-1]) / 2
            pruhy += list(_obdelnik(b + vpravo * q[:, None], np.tile(v, (len(q), 1)), PRECHOD, PREKOP))
            for z, s in zip((1, -1), w):
                p.snizene.append((*(b + vpravo * z * s), PRECHOD / 2 + 0.3))
            if o["krizi_hlavni"][konec]:
                self.stopcary += list(_obdelnik(b - v * (PRECHOD / 2 + 1.2) + vpravo * w[0] / 2, vpravo, w[0] - 0.4, 0.5))
        self.prechody = np.array(hotove).reshape(-1, 2)
        self._ulozit("cara", pruhy + self.stopcary, self.vozovka)
        self.u_prechodu = shapely.union_all(shapely.points(self.prechody).tolist() or [Polygon()]).buffer(4.2)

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

    def _delici_cary(self, domy):
        """Čáry mezi jízdními pruhy a na krajích hlavních silnic."""
        cary, osy = [], self.plochy.osy
        for o in osy:
            g, (od, do) = o["cara"], o["volno"]
            if o["kostky"] or g.length - od - do < 9:
                continue
            if o["hlavni"]:
                cary += _carkovana(g, od, g.length - do, 3.0, 6.0)
                ostatni = unary_union([x["cara"].buffer(x["sirka"] / 2 + 0.2, cap_style="round") for x in osy if x is not o and x["cara"].distance(g) < 14])
                stred = substring(g, min(od, 6.0), g.length - min(do, 6.0))
                for z in (1, -1):
                    kraj = stred.offset_curve(z * (o["sirka"] / 2 - 0.45)).difference(ostatni)
                    cary += [_pas(k, 0.25) for k in getattr(kraj, "geoms", [kraj]) if k.geom_type == "LineString" and k.length > 8]
            elif o["nazev"] and g.length > 40:
                s, b, smer = vozovky._body_podel(g, 4.0)
                kolmo = np.column_stack([-smer[:, 1], smer[:, 0]])
                sevrena = np.median(povrchy._volno(b, kolmo, domy) + povrchy._volno(b, -kolmo, domy)) < 17
                if not sevrena:                                 # v úzkých uličkách mezi domy se dělicí čára nemaluje
                    cary += _carkovana(g, od + 5.5, g.length - do - 5.5, 3.0, 6.0)
        self.delici = len(cary)
        na_zemi = self.vozovka.buffer(-0.12).difference(self.u_prechodu)
        self._ulozit("cara", cary, na_zemi.difference(self.na_mostech))
        self._ulozit("cara", cary, self.na_mostech.buffer(-0.12), na_moste=True)

    def _parkovani(self):
        """Podélná stání podél obrubníku."""
        cary, self.podelna_stani = [], []                 # stání: (střed, směr osy, strana, na kostkách?)
        for osa, strana, kostky in self.plochy.parkovani:
            n = max(int(osa.length // 5.75), 1)
            if osa.length / n > 5.2:
                b, v = _bod(osa, (np.arange(n) + 0.5) * osa.length / n)
                self.podelna_stani += [(q + np.array([-w[1], w[0]]) * strana * povrchy.PARKOVACI_PRUH / 2, w, strana, kostky) for q, w in zip(b, v)]
            if kostky:
                continue
            b, v = _bod(osa, np.linspace(0.06, osa.length - 0.06, n + 1))
            kolmo = np.column_stack([-v[:, 1], v[:, 0]]) * strana
            cary += list(_obdelnik(b + kolmo * povrchy.PARKOVACI_PRUH / 2, kolmo, povrchy.PARKOVACI_PRUH, CARA))
            cary.append(_pas(osa, CARA))
        self._ulozit("cara", cary, self.vozovka.difference(self.u_prechodu), zbytek=0.6)

    def _parkoviste(self):
        """Kolmá stání na velkých parkovištích: dvě řady proti sobě a mezi nimi 6 metrů na projetí."""
        self.stani, self.kolma_stani = 0, []             # stání: (střed, směr)
        for g in _plochy(self.plochy.podle_druhu.get("parkoviste", Polygon()), 250):
            r = np.asarray(g.minimum_rotated_rectangle.exterior.coords)
            a, b = r[1] - r[0], r[2] - r[1]
            if np.hypot(*a) < np.hypot(*b):
                a, b = b, a
            delka, sirka = np.hypot(*a), np.hypot(*b)
            a, b, stred = a / delka, b / sirka, r[:4].mean(0)
            rad = max(round(sirka / 16), 1)
            rozmisteni = [(-rad * 8 + 16 * i + posun) for i in range(rad) for posun in (2.5, 13.5)] if sirka > 13 else [-sirka / 2 + 2.6]
            u = np.arange(-delka / 2 + 0.6, delka / 2, 2.5)
            uvnitr, cary = g.buffer(-0.2), []
            for v in rozmisteni:
                if abs(v) < sirka / 2 - 1:
                    rada = _obdelnik(stred + a * u[:, None] + b * v, np.tile(b, (len(u), 1)), 5.0, CARA)
                    cary += list(rada)
                    ok = shapely.contains(uvnitr, rada)
                    self.kolma_stani += [(stred + a * (u[i] + 1.25) + b * v, b) for i in range(len(u) - 1) if ok[i] and ok[i + 1]]
            cele = [c for c in cary if uvnitr.contains(c)]
            self.stani += len(cele)
            self._ulozit("cara", cele, uvnitr)

    # ------------------------------------------------------------ koleje

    def _koleje(self, linie):
        p, start = self.pilot, Point(self.pilot.start_x, self.pilot.start_y)
        self.tramvaje = 0.0
        for l in linie:
            if l["druh"] != "tramvaj":
                continue
            g = _vyhlad(mistni(p, l["geometrie"]))
            s, b, smer = vozovky._body_podel(l["geometrie"], 1.0)
            most = np.isfinite(vozovky.vyska_na_moste(self.mosty, b, smer))
            osy = [g.offset_curve(z * 1.55) for z in (1, -1)] if g.centroid.distance(start) > STRED_MESTA else [g]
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
                        kus = kus.simplify(0.02).segmentize(24)
                        self.kolejnice.append(kus)
                        self.tvary.append(("koleje", _pas(kus, KOLEJOVE_POLE), POVRCHY["kolejiste"][1], kus, False))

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
        """Položí všechno na hotovou zem a mosty. Vrátí {název bloku: [(materiál, body, normály, uv, trojúhelníky, barvy)]}."""
        from .zem import mostovka, poloz
        vysky_mostu = [mostovka(self.pilot, m) for m in self.mosty]
        plochy_ = {False: (zem.troj, zem.z), True: tuple(np.concatenate(v) for v in zip(*vysky_mostu))}
        konce = self._zem_na_mostech(zem)
        casti = {}
        self.vyrobeno = {}
        for na_moste in (False, True):
            for material in MATERIALY:
                vyber = [t for t in self.tvary if t[0] == material and t[4] == na_moste]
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
        for kus in self.kolejnice:
            for z in (1, -1):
                hrana = kus.segmentize(6.0).offset_curve(z * (ROZCHOD / 2 + 0.035))
                for c in getattr(hrana, "geoms", [hrana]):
                    if c.length > 1:
                        casti.setdefault("kov", []).append(_model_kolejnice(np.asarray(c.coords), zem))
        return _do_bloku(casti, zem, bloku)


def _rozsahy(maska, s, meritko):
    hrany = np.flatnonzero(np.diff(np.concatenate([[0], maska.astype(int), [0]])))
    for a, b in zip(hrany[::2], hrany[1::2]):
        yield (0.0 if a == 0 else (s[a - 1] + s[a]) / 2) * meritko, (s[-1] if b == len(s) else (s[b - 1] + s[b]) / 2) * meritko


def _model_kolejnice(c, zem, vyska=0.13, sire=0.07):
    """Kolejnice jako nízký hranol bez spodku."""
    s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(c, axis=0).T))])
    v = np.gradient(c, axis=0)
    v /= np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)
    q, h, m = np.column_stack([-v[:, 1], v[:, 0]]), zem.vyska(*c.T), len(c)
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
        r, s = (np.clip(((stred[:, k] + zem.pul) / (2 * zem.pul / bloku)).astype(int), 0, bloku - 1) for k in (1, 0))
        for kam in np.unique(r * 10 + s):
            c = t[r * 10 + s == kam]
            pouzite, nove = np.unique(c, return_inverse=True)
            modely.setdefault(f"znaceni_{kam:02d}", []).append(
                (material, b[pouzite][:, [0, 2, 1]], n[pouzite][:, [0, 2, 1]], uv[pouzite], nove.reshape(-1, 3), barvy[pouzite]))
    return dict(sorted(modely.items()))
