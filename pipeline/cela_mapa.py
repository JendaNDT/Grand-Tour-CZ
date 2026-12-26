"""Všechny čtverce mapy pohromadě, pro provoz a chodce: ti hranice čtverců neznají.

Každý čtverec přispívá jen tím, co leží uvnitř něj. Souřadnice jsou všude místní metry centra: x = východ, y = jih, stejně jako ve hře.
"""
from collections import Counter
from types import SimpleNamespace

import numpy as np
import shapely
from scipy.ndimage import binary_dilation, distance_transform_edt, map_coordinates
from scipy.spatial import cKDTree
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

from . import budovy, nastaveni as N, skladani, vozovky
from .povrchy import mistni
from .vybaveni import KROK as POLICKO, _vpravo

CHODNIKY = ("chodnik", "chodnik_centrum", "namesti")
VE_VYSCE_AUTA = 0.35, 1.5    # zeď překáží autu, když zasahuje do tohohle rozsahu nad vozovkou
STYK = 3.0                   # tak daleko od sebe můžou na hranici čtverců být konce jedné ulice: osu posouvají vyznačená stání


class Ctverec:
    """Jeden čtverec z druhé části přípravy. Uvnitř počítá ve svých místních metrech, `posun` je střed čtverce v metrech centra."""

    def __init__(self, s, r):
        d = skladani.nacti(s, r, "druha")
        self.kde, self.pilot, self.povrch, self.linie, self.mosty, self.zem, self.znaceni, self.ulice = \
            (s, r), *(d[k] for k in ("pilot", "povrch", "linie", "mosty", "zem", "znaceni", "ulice"))
        self.posun, self.pul = np.array(self.pilot.posun, float), self.pilot.velikost_m / 2
        self.jadro = box(-N.CTVEREC_M / 2, -N.CTVEREC_M / 2, N.CTVEREC_M / 2, N.CTVEREC_M / 2)
        self.meze_mostu = np.array([m.deska.bounds for m in self.mosty]).reshape(-1, 4)
        silnice = self.ulice._rastr([self.znaceni.jizdni, self.znaceni.na_mostech, self._pres_dvory()])
        self.zdi, self.ve_zdi = self._zdi(silnice)
        silnice &= ~self._sloupky() & ~self._auta() & ~self.ve_zdi
        self.hloubka = ((distance_transform_edt(silnice) - 0.5) * silnice - (distance_transform_edt(~silnice) - 0.5) * ~silnice).astype(np.float32) * POLICKO

    def uloz(self):
        skladani.uloz_velke(self.pilot.mezi / "ctverec", self)

    @classmethod
    def nacti(cls, s, r):
        """Čtverec, který předtím připravil a uložil kroky.ctverec_provozu."""
        c = skladani.nacti_velke(N.MEZI / N.jmeno(s, r) / "ctverec")
        c.ulice.na_deskach = dict(zip((id(m) for m, _ in c.ulice.desky), c.ulice.na_deskach.values()))      # po načtení ze souboru mají mosty nová id
        return c

    def _pres_dvory(self):
        """Dvory a parkoviště, přes které vede ulice a vlastní vozovku na nich v mapě nemá: jsou stejně vysoko a jezdí se po nich."""
        silnice = self.znaceni.jizdni.buffer(0.3)
        kusy = [g for o in self.povrch.osy for k in o["na_zemi"] for g in shapely.get_parts(k.difference(silnice)) if g.length > 1]
        plochy = shapely.get_parts(self.povrch.podle_druhu.get("parkoviste", Polygon()))
        if not kusy or not len(plochy):
            return Polygon()
        cary = shapely.STRtree(kusy)
        return unary_union([g for g in plochy if g.geom_type == "Polygon" and sum(cary.geometries[i].intersection(g).length for i in cary.query(g, predicate="intersects")) > 1] or [Polygon()])

    def _auta(self):
        """Políčka pod zaparkovanými auty: jedoucí auta se jim vyhnou jako obrubníku. Co stojí pod mostem, tomu na mostě nepřekáží."""
        desky = [deska for _, deska in self.ulice.desky]
        return self.ulice._rastr([o for o in self.ulice.obrysy if not any(o.intersects(d) for d in desky)])

    def _sloupky(self):
        """Políčka, na kterých uprostřed vozovky stojí značka nebo lampa: auta je objedou jako ostrůvek."""
        zakaz = np.zeros(self.ulice.zakaz.shape, bool)
        b = [(*(s["misto"] + n), s["z"]) for s in self.ulice.sloupky for n in s["nohy"]] + \
            [k[:3] for m, kusy in self.ulice.kusy.items() if m.startswith("lampa_") and not m.startswith(("lampa_nastenna", "lampa_stropni")) for k in kusy]
        if b:
            b = np.array(b, float)
            b = b[np.abs(b[:, 2] - self.zem.vyska(*b[:, :2].T)) < 1.5]             # co stojí na mostě, silnici pod ním nepřekáží
            r, s = (np.floor((b[:, i] + self.pul) / POLICKO).astype(int) for i in (1, 0))
            for dr in (-1, 0, 1):
                for ds in (-1, 0, 1):
                    zakaz[(r + dr).clip(0, len(zakaz) - 1), (s + ds).clip(0, len(zakaz) - 1)] = True
        return zakaz

    def _zdi(self, silnice):
        """Stěny domů, zdí a mostů na vozovkách: body po 20 cm (x, y, odkud a kam v tom místě stěna sahá) a políčka, kde stojí v cestě.

        Průjezdy domem model města většinou otevřené nemá, na ulici je v nich plná zeď.
        """
        d = skladani.nacti(*self.kde, "prvni")
        steny = [o.body[o.steny].reshape(-1, 3, 3) for o in d["budovy"] + d["ostatni"] if len(o.steny) and budovy._zasahuje(self.pilot, o)]
        ve_zdi, nic = np.zeros(silnice.shape, bool), np.empty((0, 4))
        if not steny:
            return nic, ve_zdi
        w = np.concatenate(steny).astype(float)
        w = np.dstack([w[..., 0] - self.pilot.stred[0], self.pilot.stred[1] - w[..., 1], w[..., 2] - self.pilot.vyska_pocatku_m])
        strany = np.stack([np.hypot(*(w[:, a, :2] - w[:, b, :2]).T) for a, b in ((0, 1), (1, 2), (2, 0))], 1)
        nej, delka, i = strany.argmax(1), strany.max(1), np.arange(len(w))
        a, smer = w[i, nej], (w[i, (nej + 1) % 3] - w[i, nej])[:, :2] / np.maximum(delka, 1e-9)[:, None]
        kolik = np.where(delka > 0.05, np.ceil(delka / 0.2).astype(int) + 1, 0)
        kdo = np.repeat(i, kolik)
        t = np.minimum((np.arange(len(kdo)) - np.repeat(np.cumsum(kolik) - kolik, kolik)) * 0.2, delka[kdo] - 1e-6)
        b = a[kdo, :2] + smer[kdo] * t[:, None]
        r, s = (np.floor((b[:, k] + self.pul) / POLICKO).astype(int) for k in (1, 0))
        blizko = binary_dilation(silnice, iterations=4)
        ano = (r >= 0) & (s >= 0) & (r < len(silnice)) & (s < len(silnice))
        ano[ano] = blizko[r[ano], s[ano]]
        kdo, t, b, r, s = kdo[ano], t[ano], b[ano], r[ano], s[ano]
        if not len(b):
            return nic, ve_zdi
        podel = np.einsum("nij,nj->ni", w[:, :, :2] - a[:, None, :2], smer)[kdo]      # vrcholy trojúhelníku podél stěny
        od, do = np.full(len(b), np.inf), np.full(len(b), -np.inf)
        for m, n in ((0, 1), (1, 2), (2, 0)):                                        # kde svislice v bodě protne strany trojúhelníku
            u, v, zu, zv = podel[:, m], podel[:, n], w[kdo, m, 2], w[kdo, n, 2]
            protne = (np.minimum(u, v) - 1e-6 <= t) & (t <= np.maximum(u, v) + 1e-6)
            svisla = np.abs(v - u) < 1e-6
            z = zu + (zv - zu) * np.clip(np.where(svisla, 0, (t - u) / np.where(svisla, 1, v - u)), 0, 1)
            od = np.where(protne, np.minimum(od, np.where(svisla, np.minimum(zu, zv), z)), od)
            do = np.where(protne, np.maximum(do, np.where(svisla, np.maximum(zu, zv), z)), do)
        zeme = self.zem.vyska(*b.T)
        nahore, utm = np.full(len(b), np.nan), np.column_stack(self.pilot.z_mistnich(*b.T))
        for m in self.mosty:
            nahore = np.fmax(nahore, vozovky.vyska_mostovky(m.objekty, *utm.T) - self.pilot.vyska_pocatku_m)
        zasah = lambda z: (od < z + VE_VYSCE_AUTA[1]) & (do > z + VE_VYSCE_AUTA[0])          # noqa: E731
        # U mostu může zeď překážet jen dole, nebo jen nahoře. Do políček patří, až když stojí v cestě v obou patrech.
        v_ceste = np.where(np.isnan(nahore), zasah(zeme), zasah(np.nan_to_num(nahore)) & (zasah(zeme) | (np.abs(np.nan_to_num(nahore) - zeme) < 0.6)))
        ve_zdi[r[v_ceste], s[v_ceste]] = True
        return np.column_stack([b, od, do]), ve_zdi

    def ven(self, g):
        """Tvar z čtverce v souřadnicích celé mapy."""
        return affinity.translate(g, *self.posun)

    def uvnitr(self, b):
        return bool(self.pilot.v_jadru(b[0], b[1]))

    def od_kraje(self, b):
        """Jak daleko uvnitř vozovky bod (v místních metrech čtverce) je, mimo ni záporně."""
        return map_coordinates(self.hloubka, [(b[..., 1].ravel() + self.pul) / POLICKO - 0.5, (b[..., 0].ravel() + self.pul) / POLICKO - 0.5],
                               order=1, mode="nearest").reshape(b.shape[:-1])

    def sirky(self, b, v, dosah=12.0):
        """Kolik vozovky je od bodů vpravo a vlevo: pole (n, 2)."""
        return _sirky(self.od_kraje, b, v, dosah)

    def vysky(self, b, v, cisla=None):
        """Výška vozovky v bodech b, kterými se jede směrem v: po mostě vede po mostovce, pod mostem po zemi. `cisla`: po kterých osách."""
        utm, zeme = np.column_stack(self.pilot.z_mistnich(*b.T)), self.zem.vyska(*b.T)
        if not len(self.mosty):
            return zeme
        a, z = utm.min(0) - 6, utm.max(0) + 6
        m = self.meze_mostu
        mosty = [self.mosty[i] for i in np.nonzero((m[:, 0] < z[0]) & (m[:, 1] < z[1]) & (m[:, 2] > a[0]) & (m[:, 3] > a[1]))[0]]
        if not mosty:
            return zeme
        most = np.full(len(utm), np.nan)
        for q in mosty:                                                    # o ulici, která s mostem nic nemá, rozhodne směr a vzdálenost
            zna = bool(cisla) and not cisla.isdisjoint([*q.nahore, *q.dole])
            most = np.fmax(most, vozovky.vyska_na_moste([q], utm, v * [1, -1], cislo=cisla if zna else None))
        most -= self.pilot.vyska_pocatku_m
        return np.fmax(np.fmax(most, zeme), self._okraj_mostu(mosty, utm, zeme))

    def _okraj_mostu(self, mosty, utm, zeme):
        """Výška mostku i tam, kde pod silnicí vyčnívá ze své desky: zem je pod ním schválně níž. Jinde NaN."""
        v, bod = np.full(len(utm), np.nan), shapely.points(utm)
        for most in mosty:
            if shapely.dwithin(most.deska, bod, 6.0).any():
                v = np.fmax(v, vozovky.vyska_mostovky(most.objekty, *utm.T) - self.pilot.vyska_pocatku_m)
        return np.where(np.abs(v - zeme) < 0.6, v, np.nan)


def _sirky(od_kraje, b, v, dosah):
    b, v = np.atleast_2d(b), np.atleast_2d(v)
    t = np.arange(0, dosah, 0.1)
    w = []
    for z in (1, -1):
        venku = od_kraje(b[:, None] + _vpravo(v)[:, None] * z * t[None, :, None]) <= 0
        w.append(np.where(venku.any(1), t[venku.argmax(1)], dosah))
    return np.stack(w, 1)


def _az_na_konec(kus, cela):
    """Když z ulice za hranicí čtverce zbývá jen pár centimetrů, soused je zahodí. Kus proto skončí až ve skutečném konci ulice."""
    body = np.array(kus.coords)
    for konec in (0, -1):
        for b in (cela.coords[0], cela.coords[-1]):
            if 0 < np.hypot(*(body[konec] - b)) < 0.05:
                body[konec] = b
    return LineString(body)


def dopln_ulice(ulice, c):
    for x in ("zakaz", "vozovky", "podjezdy", "desky", "_rastr"):
        setattr(ulice, x, getattr(c.ulice, x))
    return ulice


class Mapa:
    """`osy`, `prechody`, `stopcary`, `sloupky`, `kusy` a další mají stejný tvar jako u jednoho čtverce, jen platí pro celou mapu."""

    def __init__(self, klice=None):
        klice = list(klice or N.ctverce())
        self.ctverce = {k: Ctverec.nacti(*k) for k in klice}
        self._pripravene = []
        self.pilot = N.oblast()
        self.tvar = unary_union([c.ven(c.jadro.buffer(1e-6)) for c in self.ctverce.values()])
        self.hranice = self.tvar.boundary
        shapely.prepare(self.hranice)
        vse = list(self.ctverce.values())
        self.preruseno = []
        self.osy = self._osy()
        plochy = lambda najdi: unary_union([c.ven(g.intersection(c.jadro)) for c in vse for g in najdi(c) if not g.is_empty])      # noqa: E731
        self.tramvaje = plochy(lambda c: [unary_union([mistni(c.pilot, l["geometrie"]).buffer(3.0) for l in c.linie if l["druh"] == "tramvaj"] or [Polygon()])])
        self.prokazana = plochy(lambda c: [c.povrch.prokazana]).difference(self.tramvaje)
        self.chodnik = plochy(lambda c: [c.povrch.podle_druhu[d] for d in CHODNIKY if d in c.povrch.podle_druhu])
        self.na_mostech = plochy(lambda c: [c.znaceni.na_mostech])
        for g in (self.tramvaje, self.prokazana, self.chodnik, self.na_mostech):
            shapely.prepare(g)
        self.prechody, self.cesty, self.mista_bez_car, self.stopcary, self.sipky, self.mezi_pruhy = [], [], [], [], [], []
        self.sloupky, self.kusy, self.obrysy, self.stromy, self.semafory, self.souhrn = [], {}, [], [], [], Counter()
        for c in vse:
            z, p = c.znaceni, c.posun
            for b, (od, do) in zip(z.prechody, z.cesty):
                if c.uvnitr(b):
                    self.prechody.append(b + p)
                    self.cesty.append((od + p, do + p))
            self.mista_bez_car += [b + p for b in z.mista_bez_car if c.uvnitr(b)]
            self.stopcary += [s | dict(cara=c.ven(s["cara"]), q=s["q"] + p) for s in z.stopcary if c.uvnitr(s["cara"].centroid.coords[0])]
            self.sipky += [(b + p, v, None) for b, v, _ in z.sipky if c.uvnitr(b)]
            self.mezi_pruhy += [c.ven(q) for g in z.mezi_pruhy if g.intersects(c.jadro) for q in shapely.get_parts(g.intersection(c.jadro)) if q.length > 0.01]
            self.sloupky += [s | dict(misto=np.asarray(s["misto"]) + p) for s in c.ulice.sloupky if c.uvnitr(s["misto"])]
            for model, kusy in c.ulice.kusy.items():
                self.kusy.setdefault(model, []).extend((k[0] + p[0], k[1] + p[1], *k[2:]) for k in kusy if c.uvnitr(k))
            self.obrysy += [c.ven(o) for o in c.ulice.obrysy if c.uvnitr(o.centroid.coords[0])]
            self.stromy += [c.ven(s) for s in c.ulice.stromy if c.uvnitr(s.coords[0])]
        self.zdi = np.concatenate([c.zdi + [*c.posun, 0, 0] for c in vse])
        self._strom_zdi = cKDTree(self.zdi[:, :2])
        self.prechody, self.mista_bez_car = np.array(self.prechody).reshape(-1, 2), np.array(self.mista_bez_car).reshape(-1, 2)

    # ------------------------------------------------------------ osy ulic

    def _osy(self):
        """Osy všech ulic. Na hranici čtverců je každá rozdělená a oba kusy v jednom bodě končí."""
        osy, konce = [], []
        for c in self.ctverce.values():
            for o in c.povrch.osy:
                for g in shapely.get_parts(o["cara"].intersection(c.jadro)) if not c.jadro.contains(o["cara"]) else [o["cara"]]:
                    if g.geom_type != "LineString" or g.length < 0.05:
                        continue
                    g = _az_na_konec(g, o["cara"])
                    osy.append({k: o[k] for k in ("hlavni", "nazev", "smer", "sirka", "kostky", "cislo_cary")} | dict(cara=c.ven(g)))
                    puvodni = shapely.points([o["cara"].coords[0], o["cara"].coords[-1]])
                    for konec in (0, -1):                                     # který konec vznikl rozdělením na hranici
                        b = Point(g.coords[konec])
                        if c.jadro.exterior.distance(b) < 1e-6 and shapely.distance(puvodni, b).min() > 1e-6:
                            konce.append((len(osy) - 1, konec, np.array(b.coords[0]) + c.posun, c.kde))
        strom = cKDTree(np.array([k[2] for k in konce]).reshape(-1, 2)) if konce else None
        hotovo = set()
        for n, (i, konec, b, kde) in enumerate(konce):
            if n in hotovo:
                continue
            druhy = [m for m in strom.query_ball_point(b, STYK) if m not in hotovo and konce[m][3] != kde and osy[konce[m][0]]["cislo_cary"] == osy[i]["cislo_cary"]]
            if druhy:
                m = min(druhy, key=lambda m: np.hypot(*(konce[m][2] - b)))
                stred = (b + konce[m][2]) / 2
                for j, k in ((i, konec), (konce[m][0], konce[m][1])):
                    body = np.array(osy[j]["cara"].coords)
                    body[k] = stred
                    osy[j]["cara"] = LineString(body)
                hotovo |= {n, m}
            elif self.hranice.distance(Point(b)) > 0.5:
                self.preruseno.append((osy[i]["nazev"], np.round(b).astype(int).tolist()))
        return osy

    # ------------------------------------------------------------ dotazy na místo

    def _ktere(self, b):
        """[(čtverec, které body mu patří)] pro body tvaru (n, 2)."""
        s, r = (np.floor((z * b[:, i] + N.CTVEREC_M / 2) / N.CTVEREC_M).astype(int) for i, z in ((0, 1), (1, 1)))
        r = -r
        ven = []
        for k in dict.fromkeys(zip(s.tolist(), r.tolist())):
            i = (s == k[0]) & (r == k[1])
            if k not in self.ctverce:                                          # kousek za krajem mapy: nejbližší čtverec, má přesah
                stred = b[i].mean(0)
                k = min(self.ctverce, key=lambda q: np.abs(stred - self.ctverce[q].posun).max())
            ven.append((self.ctverce[k], i))
        return ven

    def _rozdel(self, b, co):
        """Zavolá co(čtverec, místní body, které) pro body (n, 2). Když se všechny vejdou do okna jednoho čtverce, jen jednou."""
        c = self._ktere(b[len(b) // 2:len(b) // 2 + 1])[0][0]
        mistne = b - c.posun
        if np.abs(mistne).max() < c.pul - 1:
            return co(c, mistne, slice(None))
        v = np.empty(len(b))
        for c, i in self._ktere(b):
            v[i] = co(c, b[i] - c.posun, i)
        return v

    def od_kraje(self, b):
        """Jak daleko uvnitř vozovky bod je, mimo ni záporně."""
        b = np.asarray(b, float)
        return self._rozdel(b.reshape(-1, 2), lambda c, q, i: c.od_kraje(q)).reshape(b.shape[:-1])

    def sirky(self, b, v, dosah=12.0):
        return _sirky(self.od_kraje, b, v, dosah)

    def vysky(self, b, v, cisla=None):
        """Výška vozovky na cestě: viz Ctverec.vysky."""
        b, v = np.asarray(b, float)[:, :2], np.asarray(v, float)
        return self._rozdel(b, lambda c, q, i: c.vysky(q, v[i], cisla))

    def vyska(self, x, y):
        """Výška země přesně tak, jak bude ve hře."""
        b = np.column_stack([np.atleast_1d(np.asarray(x, float)), np.atleast_1d(np.asarray(y, float))])
        return self._rozdel(b, lambda c, q, i: c.zem.vyska(*q.T))

    # ------------------------------------------------------------ semafory

    def postav_semafory(self, doprava):
        """Sloupky se světly: autům vpravo u místa, kde mají zastavit, chodcům na obou koncích přechodu naproti nim.

        Pouští se až po výpočtu jízdních pruhů. Kde sloupky ve skutečnosti stojí, data neříkají, je to odhad.
        `semafory`: [dict(model, misto, z, smer, skupina)], `smer` = kam svítí, `skupina` = číslo do doprava.skupiny.
        """
        self.bez_semaforu = []
        for k in doprava.krizovatky:
            prijezdy = {}
            for i in k["pruhy"]:
                prijezdy.setdefault(doprava.useky[i]["ulice"], []).append(doprava.useky[i])
            for pruhy in prijezdy.values():
                self._semafor_pro_auta(min(pruhy, key=lambda p: p["pruh"]), len(pruhy) > 1)
                for p in pruhy:
                    v = p["body"][-1, :2] - p["body"][-2, :2]
                    dal = max(((s["misto"] - p["body"][-1, :2]) @ v / np.hypot(*v) for s in self.semafory if s["skupina"] == p["semafor"] and np.hypot(*(s["misto"] - p["body"][-1, :2])) < 18), default=1.0)
                    if p["u_cary"] and dal > -3:                                    # u šikmé stopčáry stojí levé auto o kousek dál než sloupek vpravo
                        dal = 1.0
                    p["stop"] = float(np.clip(1.0 - dal, 0, 14))
            for n in k["prechody"]:
                self._semafory_pro_chodce(doprava.prechody[n], doprava)

    def ve_zdi(self, b, do):
        """Které body cesty (n, 3) mají ve výšce auta blíž než `do` metrů zeď."""
        spodek, vrsek = VE_VYSCE_AUTA
        return np.array([bool(len(i)) and bool(((self.zdi[i, 2] < z + vrsek) & (self.zdi[i, 3] > z + spodek)).any())
                         for i, z in zip(self._strom_zdi.query_ball_point(b[:, :2], do), b[:, 2])], bool)

    def _u_silnice(self, b):
        """Vybavení ulic ve čtverci, kterému bod patří, připravené hledat volná místa."""
        c = self._ktere(np.asarray(b, float)[None])[0][0]
        if not hasattr(c.ulice, "dalka"):
            c.ulice.dalka, c.ulice.nejblizsi = distance_transform_edt(c.ulice.zakaz, return_indices=True)
            c.ulice.dalka = c.ulice.dalka * POLICKO
            self._pripravene.append(c.ulice)
            if len(self._pripravene) > 6:                                # na čtverec je to přes 300 MB
                stare = self._pripravene.pop(0)
                del stare.dalka, stare.nejblizsi
        return c

    def je_kam(self, b, do=1.5):
        """Vejde se u konce přechodu sloupek se světly? Uprostřed dělené ulice s tramvajemi často ne."""
        c = self._u_silnice(b)
        return bool(c.ulice.dalka[c.ulice._policko(b - c.posun)] < do)

    def _sloupek(self, model, misto, celem, skupina, nejdal):
        c = self._u_silnice(misto)
        s = c.ulice.sloupek_semaforu(model, misto - c.posun, celem, skupina, nejdal)
        if s is None:
            return False
        self.semafory.append(s | dict(misto=s["misto"] + c.posun))
        self.souhrn[model] += 1
        return True

    def _semafor_pro_auta(self, pruh, sirsi):
        """`sirsi`: nad dva pruhy sahá výložník s druhým světlem. Když je ústí křižovatky široké a sloupek stojí až na rohu před ním,
        zastavují auta už u něj: `stop` = o kolik metrů před koncem pruhu."""
        konec, v = pruh["body"][-1, :2], pruh["body"][-1, :2] - pruh["body"][-2, :2]
        v = v / np.hypot(*v)
        for strana in (1, -1):                                          # vlevo stojí, jen když vpravo není kam
            for dal in (0.8, 0.2, 1.6, 2.4, -0.6, 3.2, -1.4):
                b = konec + v * dal
                sirka = self.sirky(b, v)[0][0 if strana > 0 else 1]
                if sirka < 9 and self._sloupek("semafor_vyloznik" if sirsi and strana > 0 else "semafor_auta", b + _vpravo(v) * strana * (sirka + 0.55), -v, pruh["semafor"], 1.2):
                    return
        t = np.arange(-9.0, 12.1, 0.4)
        podel, pricne = (q.ravel() for q in np.meshgrid(t[t < 7], t))        # nejbližší roh: raději vpravo a raději kousek za čárou než před ní
        for i in np.argsort(np.abs(pricne - 2.3) * np.where(pricne > 0, 1.0, 1.6) + np.abs(podel - 0.8), kind="stable"):
            b = konec + v * podel[i] + _vpravo(v) * pricne[i]
            c = self._u_silnice(b)
            if not c.ulice.zakaz[c.ulice._policko(b - c.posun)] and self._sloupek("semafor_vyloznik" if sirsi and pricne[i] > 0 else "semafor_auta", b, -v, pruh["semafor"], 0.3):
                return
        self.souhrn["příjezdů bez semaforu"] += 1
        self.bez_semaforu.append(("auta", np.round(konec).astype(int).tolist()))

    def _semafory_pro_chodce(self, prechod, doprava):
        for konec in ("od", "do"):
            if self._semafor_pro_chodce(prechod, konec, prechod):
                continue
            druhy = doprava.prechody[prechod["pokracuje"][konec]] if konec in prechod["pokracuje"] else None
            if druhy is not None:                                       # uprostřed dělené ulice není místo: světla stojí až na protějším chodníku
                stejne = druhy.get("semafor") == prechod["semafor"]
                protejsi = max(("od", "do"), key=lambda x: np.hypot(*(druhy[x] - prechod[konec])))
                if stejne or self._semafor_pro_chodce(druhy, protejsi, prechod):      # druhá půlka ukazuje totéž a svůj sloupek tam má
                    continue
            self.souhrn["konců přechodu bez semaforu"] += 1
            self.bez_semaforu.append(("chodci", np.round(prechod[konec]).astype(int).tolist()))

    def _semafor_pro_chodce(self, prechod, konec, svetla):
        """Sloupek na konci přechodu, který ukazuje, co mají `svetla`. Vrátí, jestli se tam vešel."""
        ven = prechod[konec] - prechod["stred"]
        ven = ven / np.hypot(*ven)
        for stranou, dal in ((s * z, d) for s in (1.95, 2.3, 2.8, 3.5) for d in (0.5, 0.9, 1.4) for z in (1, -1)):         # vedle přechodu, ne v cestě
            if self._sloupek("semafor_chodci", prechod[konec] + ven * dal + prechod["podel"] * stranou, -ven, svetla["semafor"], 0.5):
                return True
        t = np.arange(-4.5, 4.6, 0.3)                                   # stísněné místo: nejbližší volné, kudy se zrovna nepřechází
        podel, dal = (q.ravel() for q in np.meshgrid(t[np.abs(t) > 1.8], t[t > -0.9]))
        for i in np.argsort(np.hypot(np.abs(podel) - 1.95, dal - 0.5), kind="stable"):
            b = prechod[konec] + ven * dal[i] + prechod["podel"] * podel[i]
            c = self._u_silnice(b)
            if not c.ulice.zakaz[c.ulice._policko(b - c.posun)] and self._sloupek("semafor_chodci", b, -ven, svetla["semafor"], 0.3):
                return True
        return False

    # ------------------------------------------------------------ jeden čtverec pro chodce

    def vyrez(self, k, doprava):
        """Podklady pro chodce v okně jednoho čtverce, v jeho místních metrech: (země, ulice, provoz). `cislo` přechodu platí v celé mapě.
        Ulicím ještě chybí to, co je v uloženém čtverci: doplní to `dopln_ulice`."""
        c, p = self.ctverce[k], self.ctverce[k].posun
        okno = box(*(np.array([-1, -1, 1, 1]) * c.pul + [*p, *p]))
        blizko = lambda b: np.abs(np.asarray(b[:2], float) - p).max() < c.pul                                                    # noqa: E731
        zpet = lambda g: affinity.translate(g, *-p)                                                                               # noqa: E731
        ulice = SimpleNamespace(
            stromy=[zpet(s) for s in self.stromy if blizko(s.coords[0])], obrysy=[zpet(o) for o in self.obrysy if blizko(o.centroid.coords[0])],
            kusy={m: [(q[0] - p[0], q[1] - p[1], *q[2:]) for q in kusy if blizko(q)] for m, kusy in self.kusy.items()},
            sloupky=[s | dict(misto=s["misto"] - p) for s in self.sloupky if blizko(s["misto"])],
            semafory=[s | dict(misto=s["misto"] - p) for s in self.semafory if blizko(s["misto"])])
        useky, nove = [], {}
        for i, u in enumerate(doprava.useky):
            b = u["body"]
            if (np.abs(b[:, :2] - p).max(1) < c.pul + 10).any() and LineString(b[:, :2]).intersects(okno):
                nove[i] = len(useky)
                useky.append(dict(body=np.column_stack([b[:, :2] - p, b[:, 2]]), spojka=u["spojka"], delka=u["delka"], hlavni=u["hlavni"]))
        posunuty = lambda q, i: q | dict(cislo=i, stred=q["stred"] - p) | {x: q[x] - p for x in ("od", "do") if x in q}          # noqa: E731
        return c, ulice, SimpleNamespace(
            useky=useky, prechody=[posunuty(q, i) for i, q in enumerate(doprava.prechody) if np.abs(q["stred"] - p).max() < c.pul - 14],
            krizovatky=[dict(spojky=[nove[i] for i in x["spojky"] if i in nove]) for x in doprava.krizovatky])

