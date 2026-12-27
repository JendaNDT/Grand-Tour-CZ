"""Trolejové vedení nad kolejemi: dráty, závěsy a sloupy.

Drát vede přesně nad kolejemi z koleje.py. Kde ve skutečnosti stojí sloupy, data neříkají, je to odhad: závěsy jsou po zhruba 30 metrech,
co nejčastěji u skutečných lamp, protože ty ve městě na trolejových sloupech opravdu bývají. Místa závěsů se počítají jednou pro celou
mapu, čím který závěs drží (lampa, zeď domu nebo nový sloup), rozhodne až čtverec podle toho, kde je volno.
Místní metry: x = východ, y = jih. Vpravo ve směru (vx, vy) je (−vy, vx).
"""
import hashlib
import math
import pickle
from collections import Counter
from pathlib import Path

import numpy as np
import shapely
from scipy.ndimage import gaussian_filter1d
from scipy.spatial import cKDTree
from shapely.geometry import LineString

from . import koleje, nastaveni as N, vozovky

SOUBOR = N.MEZI / "troleje.pkl"
VYSKA, NEJNIZ = 5.5, 3.9         # metrů nad kolejí; níž drát klesá jen pod mosty
STOUPA = 0.04                    # o kolik metrů na metr smí drát klesat k mostu
NAD_DRATEM = 0.32                # o kolik výš vede závěsné lano
ROZTEC, V_OBLOUKU, OBLOUK = 31.0, 15.0, 120.0      # vzdálenost závěsů na rovince a v oblouku, a jaký poloměr už je oblouk
OD_KOLEJE = 2.1                  # od osy krajní koleje ke sloupu
NEJDAL, NEJDELE = 13.0, 17.0     # tak daleko od středu trati smí být sloup nebo zeď, která drát drží; až NEJDELE jen přes široké mosty a třídy, kde blíž nic není
VE_VOZOVNE = 45.0                # u vozovny se mezi koleje sloupy nevejdou, lano tam vede přes všechny naráz
JEN_RAMENO = 5.4                 # sloup takhle blízko středu trati drží drát sám na rameni
NEJDELSI_RAMENO = 8.2
VYSKA_SLOUPU, NA_LAMPE = 7.7, 6.9
POSUNY = 0, 4, -4, 8, -8         # když v místě závěsu není o co drát zavěsit, zkusí se o kus dál
MED, LANO, IZOLATOR, TRUBKA = ((66, 54, 44), 2.5, .6), ((84, 86, 88), 2.5, .5), ((74, 36, 26), .35, 0), ((112, 118, 116), .5, .5)
JINA_JMENA = {"Škoda III. brána": "III. brána", "CAN Skvrňanská": "Skvrňanská"}      # zastávky bez jmen firem


def _vpravo(v):
    v = np.asarray(v, float)
    return np.stack([-v[..., 1], v[..., 0]], -1)


def _zavesy(trate, lampy):
    """Místa závěsů podél všech tratí: [dict(bod, smer, dve, cislo)]."""
    strom, hotove = cKDTree(lampy), []
    for t in trate:
        b = t["body"]
        s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(b, axis=0).T))])
        delka, pul = s[-1], koleje.OSA_KOLEJE if t["dve"] else 0.0
        if delka < 9:
            continue
        v = np.gradient(b, s, axis=0)
        v /= np.hypot(*v.T)[:, None]
        zatoci = gaussian_filter1d(np.hypot(*np.gradient(v, s, axis=0).T), 6)
        q, kde = strom.query(b, distance_upper_bound=NEJDAL)
        u_lampy = [int(i) for i in np.unique(kde[np.isfinite(q)])]
        na_trati = []
        for i in u_lampy:
            k = int(np.hypot(*(b - lampy[i]).T).argmin())
            stranou = abs((lampy[i] - b[k]) @ _vpravo(v[k]))
            if pul + OD_KOLEJE - 0.2 < stranou < 11:
                na_trati.append((float(s[k]), float(stranou)))
        krok = lambda x: V_OBLOUKU if np.interp(x, s, zatoci) > 1 / OBLOUK else ROZTEC                                   # noqa: B023,E731
        x = min(krok(0) / 2, delka / 2)
        while x < delka - 3:
            blizke = [l for l in na_trati if abs(l[0] - x) < 0.24 * krok(x)]
            if blizke:
                x = min(blizke, key=lambda l: abs(l[0] - x) + 0.3 * l[1])[0]                                             # noqa: B023
            k = int(np.searchsorted(s, x).clip(0, len(b) - 1))
            if not any(np.hypot(*(z["bod"] - b[k])) < 9 and abs(z["smer"] @ v[k]) > 0.8 for z in hotove):
                hotove.append(dict(bod=b[k].copy(), smer=v[k].copy(), dve=t["dve"], cislo=t["cislo_cary"]))
            x += krok(x)
    return hotove


def _zastavky(linky):
    """Každá zastávka jednou, i když v ní staví víc linek: [dict(jmeno, linky, bod, kolej, smer)]."""
    ven = []
    for jmeno, l in linky.items():
        b = l["body"]
        for z in l["zastavky"]:
            i = z["bod_okruhu"]
            v = b[(i + 3) % len(b)] - b[i - 3]
            v = v / np.hypot(*v)
            stejna = next((q for q in ven if q["jmeno"] == JINA_JMENA.get(z["jmeno"], z["jmeno"]) and np.hypot(*(q["kolej"] - b[i])) < 6 and q["smer"] @ v > 0.5), None)
            if stejna:
                stejna["linky"].add(jmeno)
            else:
                ven.append(dict(jmeno=JINA_JMENA.get(z["jmeno"], z["jmeno"]), linky={jmeno}, bod=np.asarray(z["bod"], float), kolej=b[i].copy(), smer=v))
    return [z | dict(linky=sorted(z["linky"])) for z in ven]


def pripravit():
    from . import vybaveni
    vybaveni.stahni_vse()
    lampy = N.SUROVA / "plzen" / (vybaveni.LAMPY[1] + ".zip")
    otisk = hashlib.md5(Path(__file__).read_bytes() + koleje.SOUBOR.read_bytes() + str(lampy.stat().st_size).encode()).hexdigest()
    if not SOUBOR.exists() or pickle.loads(SOUBOR.read_bytes())["otisk"] != otisk:
        d = koleje.nacti()
        b, data = vybaveni._body(N.oblast(60), vybaveni.LAMPY)
        SOUBOR.write_bytes(pickle.dumps(dict(otisk=otisk, zavesy=_zavesy(d["trate"], b[np.isin(data["OBJEKT"], ["VO_lampa na stožáru"])]), zastavky=_zastavky(d["linky"]))))
    return SOUBOR


def nacti():
    return pickle.loads(SOUBOR.read_bytes())


def pod_mosty(mosty, utm, z, cislo):
    """Jak vysoko nad kolejí smí vést drát v bodech trati (UTM, `z` = výška koleje nad mořem), aby se vešel pod mosty."""
    h = np.full(len(utm), VYSKA)
    for m in mosty:
        if cislo in m.nahore:
            continue
        i = np.flatnonzero(shapely.contains_xy(m.deska.buffer(0.3), *utm.T))
        if len(i):
            strop = vozovky.vyska_mostovky(m.objekty, *utm[i].T, spodni=True) - z[i]
            ok = np.isfinite(strop) & (strop > 3.6)
            h[i[ok]] = np.minimum(h[i[ok]], np.maximum(strop[ok] - 0.12, NEJNIZ))
    return h


def pozvolna(h, krok):
    """K mostu drát klesá pomalu, aby mu sběrač stačil."""
    h = h.copy()
    for i in range(1, len(h)):
        h[i] = min(h[i], h[i - 1] + STOUPA * krok)
    for i in range(len(h) - 2, -1, -1):
        h[i] = min(h[i], h[i + 1] + STOUPA * krok)
    return h


def vyska_dratu(mosty, utm, z, cislo, krok):
    return pozvolna(pod_mosty(mosty, utm, z, cislo), krok)


class Troleje:
    """Závěsy a dráty v okně jednoho čtverce. Sloupy a lampy zapíše rovnou do vybavení ulic, zbytek vrátí `bloky`."""

    def __init__(self, vybaveni):
        from ulice.modely import Model
        self.v, self.pocty, self.kusy, self.bez_opory = vybaveni, Counter(), [], []
        self.Model, self.posun = Model, np.array(vybaveni.pilot.posun, float)
        steny, strom = vybaveni.steny_domu
        self.steny, self.strom_sten = steny, strom
        if not koleje.v_okne(vybaveni.pilot):
            return
        self.trate = shapely.STRtree([LineString(np.column_stack(vybaveni.pilot.mistni(*shapely.get_coordinates(l["geometrie"]).T))) for l in koleje.v_okne(vybaveni.pilot)])
        jezdi = cKDTree(np.concatenate([l["body"] for l in koleje.nacti()["linky"].values()]))
        for z in nacti()["zavesy"]:
            b = z["bod"] - self.posun
            if np.abs(b).max() < vybaveni.pul - 14:
                self.vozovna = jezdi.query(z["bod"])[0] > 4
                self._zaves(b, z["smer"], koleje.OSA_KOLEJE if z["dve"] else 0.0, z["cislo"])
        self._draty()

    # ------------------------------------------------------------ výška

    def _koleje_z(self, b, v, cislo):
        """Výška koleje (místní) v bodech."""
        p = self.v.pilot
        zem, utm = self.v.zem.vyska(*b.T), np.column_stack(p.z_mistnich(*b.T))
        most = koleje.na_moste(self.v.mosty, utm, v * [1, -1], cislo) - p.vyska_pocatku_m if len(self.v.mosty) else np.full(len(b), np.nan)
        return np.fmax(most, zem), utm

    # ------------------------------------------------------------ závěsy

    def _opora(self, stred, v, strana, pul, zr, h, nejdal):
        """Co drží závěs na jedné straně trati: (cena, vzdálenost od středu, druh, místo, nejvyšší výška) nebo None."""
        u, moznosti, zed = self.v, [], np.inf
        q = _vpravo(v) * strana
        paprsek = LineString([stred + q * (pul + 1.6), stred + q * nejdal])
        for i in self.strom_sten.query(paprsek, predicate="intersects"):
            c = paprsek.intersection(self.strom_sten.geometries[i])
            if c.is_empty:
                continue
            b = np.array(c.centroid.coords[0])
            d = float((b - stred) @ q)
            if d < zed:
                zed, nahore = d, self.steny[i][3]
                moznosti = [(d + (0 if np.hypot(*(b - u.start)) < 330 else 4), d, "zed", b, nahore - 0.6)] if nahore > zr + h + 1.6 else []
        for model in ("lampa_silnicni", "lampa_ulicni", "lampa_parkova", "lampa_trolejova"):
            for n, k in enumerate(u.kusy.get(model, ())):
                r = np.array(k[:2]) - stred
                d = float(r @ q)
                if abs(r @ v) < 2.3 and pul + OD_KOLEJE - 0.3 < d < min(nejdal, zed) and abs(k[2] - zr) < 1.3:
                    moznosti.append((d, d, "lampa", (model, n), k[2] + NA_LAMPE))
        for d in np.arange(pul + OD_KOLEJE, min(nejdal, zed - 0.3), 0.25):
            b = stred + q * d
            if np.abs(b).max() > u.pul - 1 or u.zakaz[u._policko(b)] or u._blizko(b, 0.8) or shapely.distance(u.pruhy, shapely.points(b)) < 0.8 or u._vynechano(b):
                continue
            if u._na_moste(b):
                m = u._misto_na_moste(b, *u._na_moste(b)) if round(d * 4) % 4 == 0 else None
                if m is None or np.hypot(*(m[0] - b)) > 1.2 or u._blizko(m[0], 0.8):
                    continue
                b, z = m
            else:
                z = float(u.zem.vyska(*b)[0])
            if abs(z - zr) < 1.3:
                moznosti.append((float((b - stred) @ q) + 1.5, float((b - stred) @ q), "sloup", (b, z), z + VYSKA_SLOUPU))
                break
        return min(moznosti, key=lambda m: m[0]) if moznosti else None

    def _zaves(self, puvodni, v, pul, cislo):
        self.pocty["závěsů"] += 1
        for nejdal, posun in [(d, x) for d in (NEJDAL, NEJDELE) + (VE_VOZOVNE,) * self.vozovna for x in POSUNY]:
            stred = puvodni + v * posun
            zr, utm = self._koleje_z(stred[None], v[None], cislo)
            zr, p = float(zr[0]), self.v.pilot
            if any(shapely.contains_xy(g, *stred) for g in self.v.domy_u(stred)):             # uvnitř vozovny drží drát střecha
                self.pocty["v budově"] += 1
                return
            h = float(vyska_dratu(self.v.mosty, utm, np.array([zr + p.vyska_pocatku_m]), cislo, 1.0)[0])
            if h < VYSKA - 0.01:                                                              # pod mostem drží drát most
                self.pocty["pod mostem"] += 1
                return
            opory = [self._opora(stred, v, s, pul, zr, h, nejdal) for s in (1, -1)]
            samo = [(o[1], s, o) for s, o in zip((1, -1), opory) if o and o[2] != "zed"]
            blizko = min((x for x in samo if x[0] <= JEN_RAMENO), key=lambda x: x[0], default=None)
            if blizko is None and not all(opory):
                blizko = min((x for x in samo if x[0] <= NEJDELSI_RAMENO), key=lambda x: x[0], default=None)
                if blizko is None:
                    continue
            if blizko:
                self._rameno(stred, v, pul, zr + h, blizko[1], self._postav(blizko[2], stred))
            else:
                self._lano(stred, v, pul, zr + h, [self._postav(o, stred) for o in opory], nejdal == VE_VOZOVNE)
            return
        self.pocty["bez opory"] += 1
        self.bez_opory.append(np.round(puvodni + self.posun).astype(int).tolist())

    def _postav(self, opora, stred):
        """Postaví sloup nebo přestaví lampu na trolejový sloup. Vrátí (místo, nejvyšší výška)."""
        _, _, druh, kde, nejvys = opora
        u = self.v
        self.pocty[{"zed": "na domech", "lampa": "na lampách", "sloup": "nových sloupů"}[druh]] += 1
        if druh == "zed":
            return kde, nejvys
        if druh == "lampa":
            model, n = kde
            k = u.kusy[model][n]
            if model != "lampa_trolejova":
                u.kusy[model].pop(n)
                u.kusy.setdefault("lampa_trolejova", []).append(k)
            return np.array(k[:2]), nejvys
        b, z = kde
        smer = stred - b
        u._pridej("sloup_trolej", b, z - 0.01, math.degrees(math.atan2(smer[1], smer[0])))
        u.obsazeno.append(b)
        return b, nejvys

    def _trubka(self, body, polomer, povrch, stran=4):
        self.kusy.append((np.asarray(body, float), polomer, povrch, stran))

    def _svislice(self, b, od, do):
        """Drát visí na závěsu přes izolátor."""
        self._trubka([[*b, od], [*b, do]], .008, LANO, 3)
        self._trubka([[*b, do + (od - do) * .35], [*b, do + (od - do) * .75]], .022, IZOLATOR, 6)

    def _lano(self, stred, v, pul, z, opory, pres_vsechny=False):
        q = _vpravo(v)
        nad = [stred + q * p for p in ((pul, -pul) if pul else (0.0,))]
        body = [[*b, z + NAD_DRATEM] for b in nad]
        for (b, nejvys), konec, u_konce in zip(opory, (nad[0], nad[-1]), (0, len(body))):
            d = np.hypot(*(b - konec))
            nahore = [*b, min(z + NAD_DRATEM + 0.2 + 0.07 * d, nejvys)]
            body.insert(0 if u_konce == 0 else len(body), nahore)
            a, c = np.array(nahore), np.array([*konec, z + NAD_DRATEM])
            for x in (0.55, d - 0.6):                                                         # izolátor u opory a před drátem
                if d > 2:
                    k = (c - a) / np.linalg.norm(c - a)
                    self._trubka([a + k * (x - .09), a + k * (x + .09)], .024, IZOLATOR, 6)
        self._trubka(body, .007, LANO, 3)
        for b in nad:
            self._svislice(b, z + NAD_DRATEM, z)
        if pres_vsechny:                                                                      # cestou podrží i dráty nad ostatními kolejemi
            lano = LineString([o[0] for o in opory])
            for i in self.trate.query(lano, predicate="intersects"):
                for b in shapely.get_coordinates(lano.intersection(self.trate.geometries[i])):
                    if min(np.hypot(*(b - c)) for c in nad) > 0.5:
                        nahore = np.interp(np.hypot(*(b - opory[0][0])), *np.array([(np.hypot(*(np.array(k[:2]) - opory[0][0])), k[2]) for k in body]).T)
                        self._svislice(b, nahore, float(self._koleje_z(b[None], v[None], -1)[0][0]) + VYSKA)

    def _rameno(self, stred, v, pul, z, strana, opora):
        (b, nejvys), q = opora, _vpravo(v) * strana
        nad = [stred + q * p for p in ((pul, -pul) if pul else (0.0,))]
        k = nad[-1] - q * 0.45
        ven, zr = (k - b) / np.hypot(*(k - b)), min(z + 0.55, nejvys - 0.5)
        self._trubka([[*b, zr], [*k, zr + 0.02]], .030, TRUBKA, 6)
        d, tah = np.hypot(*(k - b)), min(zr + 1.15, nejvys)
        self._trubka([[*(b + ven * .06), tah], [*(b + ven * d * .72), zr + .03]], .009, LANO, 3)
        self._trubka([[*(b + ven * .55), tah - (tah - zr) * .55 / (d * .72) - .01], [*(b + ven * .75), tah - (tah - zr) * .75 / (d * .72) - .01]], .024, IZOLATOR, 6)
        for w in (zr, tah):                                                                   # objímky na sloupu
            self._trubka([[*b, w - .05], [*b, w + .05]], .115, TRUBKA, 10)
        for b in nad:
            self._svislice(b, zr, z)

    # ------------------------------------------------------------ dráty

    def _draty(self):
        p = self.v.pilot
        pul = p.jadro_m / 2
        jadro, domy = shapely.box(-pul, -pul, pul, pul), shapely.STRtree(self.v.domy)
        self.nejniz = VYSKA
        for l in koleje.v_okne(p):
            g = l["geometrie"]
            n = max(int(round(g.length / 2)), 1)
            utm = shapely.get_coordinates(shapely.line_interpolate_point(g, np.linspace(0, g.length, n + 1)))
            b = np.column_stack(p.mistni(*utm.T))
            if len(b) < 3:
                continue
            v = np.gradient(b, axis=0)
            v /= np.hypot(*v.T)[:, None]
            z, _ = self._koleje_z(b, v, l["cislo_cary"])
            z = gaussian_filter1d(z, 4, mode="nearest")
            h = vyska_dratu(self.v.mosty, utm, z + p.vyska_pocatku_m, l["cislo_cary"], g.length / n)
            self.nejniz = min(self.nejniz, float(h.min()))
            zatoci = np.hypot(*np.gradient(v, g.length / n, axis=0).T) > 1 / 150
            nech = (np.arange(len(b)) % 5 == 0) | zatoci | (np.abs(np.gradient(h)) > 1e-3)
            nech[-1] = True
            cara = LineString(np.column_stack([b, z + h])[nech])
            cara = cara.intersection(jadro)
            uvnitr = [domy.geometries[i] for i in domy.query(cara, predicate="intersects")]
            cara = cara.difference(shapely.union_all(uvnitr)) if uvnitr else cara
            for c in shapely.get_parts(cara):
                if c.geom_type == "LineString" and c.length > 0.5:
                    self._trubka(shapely.get_coordinates(c, include_z=True), .009, MED, 3)
                    self.pocty["drátu m"] += c.length

    def bloky(self, bloku):
        """{název bloku: [(materiál, body, normály, uv, trojúhelníky, barvy)]}, jen to, co patří tomuhle čtverci."""
        p, modely = self.v.pilot, {}
        pul = p.jadro_m / 2
        for body, r, povrch, stran in self.kusy:
            for od in range(0, len(body) - 1, 24):                                            # dlouhý drát se rozdělí mezi bloky
                k = body[od:od + 25]
                x, y = k[len(k) // 2, :2] if len(k) > 2 else k[:, :2].mean(0)
                if povrch is not MED and not p.v_jadru(x, y):
                    continue
                i, j = (int(np.clip((w + pul) / (2 * pul / bloku), 0, bloku - 1)) for w in (y, x))
                m = modely.setdefault(f"znaceni_{i}{j}", self.Model())
                trubka(m, k, r, povrch, stran)
        return {n: [("draty", *m.cast()[1:])] for n, m in sorted(modely.items())}

    def zkontroluj(self):
        podil = self.pocty["bez opory"] / max(self.pocty["závěsů"], 1) * 100
        return [("Trolej bez závěsu", podil, "%", 15, f"Podíl z {self.pocty['závěsů']} míst, kde není o co drát zavěsit ani o 8 m dál: {self.bez_opory[:6]}")]


def trubka(m, body, r, povrch, stran):
    """Trubka kolem lomené čáry, která nikde nevede svisle vzhůru po celé délce, nebo krátká svislá. Konce nechá otevřené."""
    v = np.gradient(body, axis=0) if len(body) > 2 else np.repeat((body[1] - body[0])[None], 2, 0)
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    p = np.cross(v, [0, 0, 1.0] if np.abs(v[:, 2]).max() < 0.95 else [1.0, 0, 0])
    p /= np.linalg.norm(p, axis=1, keepdims=True)
    q = np.cross(v, p)
    u = np.linspace(0, 2 * np.pi, stran, endpoint=False) + np.pi / 2
    n = p[:, None] * np.cos(u)[None, :, None] + q[:, None] * np.sin(u)[None, :, None]
    m._pas(body[:, None] + n * r, n, povrch)
