"""Tramvajové koleje celé mapy: kudy linky jezdí a kde přesně leží každá kolej.

ZABAGED vede dvojkolejnou trať jednou čarou uprostřed, často metr vedle, a výhybky jako lomené spojky. Čára se proto nejdřív přitáhne
doprostřed tramvajového pásu z technické mapy (_srovnej_podle_mapy). Pak z ní vzniknou hladké koleje, po kterých
tramvaj opravdu projede: každá linka je uzavřený okruh z jedné konečné na druhou a zpátky, se smyčkami na konci. Podle stejných čar
se kreslí kolejnice (znaceni.py) i jezdí tramvaje (tramvaje.py), proto se počítají jednou pro celou mapu.
Místní metry centra: x = východ, y = jih. Vpravo ve směru jízdy (vx, vy) je (−vy, vx).
"""
import hashlib
import heapq
import json
import pickle
from pathlib import Path

import numpy as np
import shapely
from scipy.ndimage import gaussian_filter1d, median_filter
from shapely.geometry import LineString, Point

from . import jizdni_rad, nastaveni as N, osy, technicka_mapa, vozovky

SOUBOR = N.MEZI / "koleje.pkl"
OSA_KOLEJE = 1.55                # jak daleko od středu dvojkolejné trati je osa koleje
KROK = 0.5                       # metrů mezi body okruhu
K_ZASTAVCE = 14.0                # tak daleko od koleje smí být sloupek zastávky
VLEVO = 150.0                    # o kolik metrů zajížďky je horší, když je zastávka vlevo od koleje: nastupuje se zprava
KRATKA = 70.0                    # kratší jednokolejný kus je spojka, na které kolej plynule přejde ze strany na stranu
PRECHOD = 14.0                   # na téhle délce od konce dvojkolejné trati se kolej začíná přibližovat ke středu
VYHLAZENI = 2.5                  # metrů: víc by ubíralo z oblouků
SIRKA_PASU = (4.6, 7.6)          # tak široký tramvajový pás má dvě koleje a trať vede jeho středem
NEJVIC_VEDLE = 2.5               # o víc se čára neposouvá
NEJMENSI_POLOMER = 19.0          # ostřejší lom v datech se rozloží do oblouku


def _hladka(b, krok=KROK):
    """Lomená čára po stejných krocích, zaoblená, s konci na místě."""
    g = LineString(b)
    n = max(int(round(g.length / krok)), 2)
    q = shapely.get_coordinates(shapely.line_interpolate_point(g, np.linspace(0, g.length, n + 1)))
    pred, za = 2 * q[0] - q[1:25][::-1], 2 * q[-1] - q[-25:-1][::-1]
    return gaussian_filter1d(np.vstack([pred, q, za]), VYHLAZENI / krok, axis=0, mode="nearest")[len(pred):len(pred) + len(q)]


class Sit:
    """Tramvajové čáry ze ZABAGED jako graf. `hrany`: body (n, 2), `uzly`: (začátek, konec), `dve`: má trať obě koleje?"""

    def __init__(self):
        c = N.ctverec(0, 0)
        linie = [l for l in osy._vse()[0] if l["druh"] == "tramvaj" and l["geometrie"].length > 1]
        self.cisla = [l["cislo_cary"] for l in linie]
        self.dve = [not l["jedna_kolej"] for l in linie]
        self.hrany = [_hladka(np.column_stack(c.mistni(*shapely.get_coordinates(l["geometrie"]).T))) for l in linie]
        self.delky = [LineString(h).length for h in self.hrany]
        konce = np.array([h[k] for h in self.hrany for k in (0, -1)])
        self.mista, cislo = [], []
        for b in konce:
            i = next((i for i, m in enumerate(self.mista) if np.hypot(*(m - b)) < 1.5), None)
            if i is None:
                i = len(self.mista)
                self.mista.append(b)
            cislo.append(i)
        self.uzly = [(cislo[2 * i], cislo[2 * i + 1]) for i in range(len(self.hrany))]
        self._srovnej_podle_mapy(c, konce, cislo)
        self.z_uzlu = {}
        for i, (a, b) in enumerate(self.uzly):
            self.z_uzlu.setdefault(a, []).append((i, 1))
            self.z_uzlu.setdefault(b, []).append((i, -1))
        self.navazuje = {(i, s): self._dalsi(i, s) for i in range(len(self.hrany)) for s in (1, -1)}

    def _srovnej_podle_mapy(self, c, konce, uzel):
        """Přitáhne čáry doprostřed tramvajového pásu z technické mapy. Kde pás neznáme, posun plynule přejde mezi známými místy."""
        druhy, _, strom = technicka_mapa._vse()
        pas = shapely.union_all(strom.geometries[np.flatnonzero(druhy == "tramvaj")])
        shapely.prepare(pas)
        t, posuny = np.arange(-8, 8.01, 0.1), []
        for h, dve in zip(self.hrany, self.dve):
            posun = np.zeros_like(h)
            k = np.arange(4, len(h) - 4, 4)
            if dve and len(k) > 10:
                v = h[k + 4] - h[k - 4]
                v /= np.hypot(*v.T)[:, None]
                kolmo = np.column_stack([-v[:, 1], v[:, 0]])
                p = (h[k][:, None] + kolmo[:, None] * t[None, :, None]).reshape(-1, 2)
                uvnitr = shapely.contains_xy(pas, *c.z_mistnich(*p.T)).reshape(len(k), -1)
                stred = np.full(len(k), np.nan)
                for n, r in enumerate(uvnitr):
                    j = int(np.abs(np.where(r, t, 99)).argmin())
                    venku = np.flatnonzero(~r)
                    a, b = venku[venku < j], venku[venku > j]
                    if abs(t[j]) < NEJVIC_VEDLE and r[j] and len(a) and len(b) and SIRKA_PASU[0] < t[b[0]] - t[a[-1]] < SIRKA_PASU[1]:
                        stred[n] = (t[a[-1]] + t[b[0]]) / 2
                zname = np.flatnonzero(np.isfinite(stred) & (np.abs(stred) < NEJVIC_VEDLE))
                if len(zname) > 10:
                    x = median_filter(stred[zname], 15, mode="nearest")
                    daleko = np.min(np.abs(np.arange(len(k))[:, None] - zname[None]), 1) * 4 * KROK
                    x = gaussian_filter1d(np.interp(np.arange(len(k)), zname, x) * np.where((np.arange(len(k)) < zname[0]) | (np.arange(len(k)) > zname[-1]), np.clip(1 - daleko / 80, 0, 1), 1), 5, mode="nearest")
                    posun = kolmo[np.clip(np.searchsorted(k, np.arange(len(h))), 0, len(k) - 1)] * np.interp(np.arange(len(h)), k, x)[:, None]
                    posun = gaussian_filter1d(posun, 4, axis=0, mode="nearest")
            posuny.append(posun)
        v_uzlu = np.zeros((len(self.mista), 2))                       # čáry, které se potkávají, se tam posunou stejně
        kolik = np.zeros(len(self.mista))
        for i, p in enumerate(posuny):
            for n, konec in ((uzel[2 * i], p[0]), (uzel[2 * i + 1], p[-1])):
                if self.dve[i]:
                    v_uzlu[n] += konec
                    kolik[n] += 1
        v_uzlu /= np.maximum(kolik, 1)[:, None]
        for i, (h, p) in enumerate(zip(self.hrany, posuny)):
            s = np.linspace(0, self.delky[i], len(h))
            dosah = min(25.0, self.delky[i])
            for n, q in ((uzel[2 * i], s), (uzel[2 * i + 1], self.delky[i] - s)):
                w = np.clip(1 - q / dosah, 0, 1)
                p = p + (v_uzlu[n] - (p[0] if q is s else p[-1])) * (w * w * (3 - 2 * w))[:, None]
            self.hrany[i] = h + p
        self.mista = [m + v for m, v in zip(self.mista, v_uzlu)]
        self.delky = [LineString(h).length for h in self.hrany]

    def body(self, i, s):
        return self.hrany[i][::s]

    def _dalsi(self, i, s):
        """Kam se dá z hrany pokračovat, aniž by se tramvaj musela otočit na místě."""
        b = self.body(i, s)
        v = b[-1] - b[-min(9, len(b))]
        ven = []
        for j, z in self.z_uzlu[self.uzly[i][1 if s > 0 else 0]]:
            if j == i:
                if self.uzly[i][0] != self.uzly[i][1] or z != s:                     # smyčka, která začíná a končí ve stejném uzlu, se objíždí pořád stejně
                    continue
            q = self.body(j, z)
            w = q[min(8, len(q) - 1)] - q[0]
            if v @ w > 0.2 * np.hypot(*v) * np.hypot(*w):
                ven.append((j, z))
        return ven

    def u_zastavky(self, bod):
        """[(hrana, směr, kde na ní, cena)]: koleje, na kterých může tramvaj u zastávky stát."""
        ven = []
        for i, h in enumerate(self.hrany):
            g = LineString(h)
            p = Point(bod)
            d = g.distance(p)
            if d > K_ZASTAVCE:
                continue
            kde = g.project(p)
            k = min(int(kde / self.delky[i] * (len(h) - 1)), len(h) - 2)
            v = h[k + 1] - h[k]
            vpravo = (bod - h[k]) @ [-v[1], v[0]] > 0
            for s in (1, -1):
                ven.append((i, s, kde if s > 0 else self.delky[i] - kde, 8 * d + (0 if vpravo == (s > 0) else VLEVO)))
        return ven

    def cesta(self, odkud, kam):
        """Nejkratší cesta z místa (hrana, směr, kde) do každého z míst `kam`: [(metrů, [(hrana, směr)…])] nebo None."""
        i, s, x = odkud
        fronta, hotovo, pred = [(self.delky[i] - x, (i, s))], {}, {(i, s): None}
        ven = [(y - x, [(i, s)]) if (j, z) == (i, s) and y > x + 1 else None for j, z, y in kam]
        while fronta:
            d, h = heapq.heappop(fronta)
            if h in hotovo:
                continue
            hotovo[h] = d                                             # metrů na konec hrany
            for q in self.navazuje[h]:
                if q not in hotovo and q != (i, s):
                    nd = d + self.delky[q[0]]
                    if q not in pred or nd < min((f[0] for f in fronta if f[1] == q), default=np.inf):
                        pred[q] = h
                        heapq.heappush(fronta, (nd, q))
                elif q == (i, s) and "dokola" not in hotovo:
                    hotovo["dokola"] = d
                    pred["dokola"] = h
        for n, (j, z, y) in enumerate(kam):
            if ven[n] is None and ((j, z) in hotovo and (j, z) != (i, s) or (j, z) == (i, s) and "dokola" in hotovo):
                h, cesta = ((j, z), []) if (j, z) != (i, s) else (pred["dokola"], [(i, s)])
                while h is not None:
                    cesta.append(h)
                    h = pred[h]
                konec = hotovo[j, z] - self.delky[j] + y if (j, z) != (i, s) else hotovo["dokola"] + y
                ven[n] = konec, cesta[::-1]
        return ven

    def okruh(self, zastavky):
        """Okruh linky přes všechny zastávky a zpátky na první: ([(hrana, směr)…], [(pořadí hrany v okruhu, kde na ní)…])."""
        mozne = [self.u_zastavky(z["bod"]) for z in zastavky]
        for z, m in zip(zastavky, mozne):
            if not m:
                raise RuntimeError(f"Zastávka {z['jmeno']} {z['cislo']} nemá do {K_ZASTAVCE} m žádnou kolej.")
        nej = None
        for prvni in mozne[0]:
            vrstvy, ceny = [], {0: prvni[3]}
            for n in range(1, len(zastavky) + 1):
                odkud, kam = (mozne[n - 1] if n > 1 else [prvni]), (mozne[n] if n < len(zastavky) else [prvni])
                nove, zpet = {}, {}
                for a, cena in ceny.items():
                    for b, x in enumerate(self.cesta(odkud[a][:3], [k[:3] for k in kam])):
                        if x and cena + x[0] + kam[b][3] < nove.get(b, np.inf):
                            nove[b], zpet[b] = cena + x[0] + kam[b][3], (a, x[1])
                ceny = nove
                vrstvy.append(zpet)
            if 0 in ceny and (nej is None or ceny[0] < nej[0]):
                nej = ceny[0], prvni, vrstvy
        if nej is None:
            raise RuntimeError(f"Mezi zastávkami {zastavky[0]['jmeno']} a {zastavky[-1]['jmeno']} nevede po kolejích souvislá cesta.")
        _, prvni, vrstvy = nej
        b, useky = 0, []
        for n in range(len(vrstvy) - 1, -1, -1):
            a, cesta = vrstvy[n][b]
            useky.append((a, cesta))
            b = a
        hrany, kde = [], []
        for n, (a, cesta) in enumerate(useky[::-1]):
            kde.append((len(hrany), (mozne[n] if n else [prvni])[a][2]))
            hrany += cesta[:-1]                                       # poslední hranou začíná další úsek
        return hrany, kde


def _dokola(x, sigma):
    return gaussian_filter1d(x, sigma, axis=0, mode="wrap")


def polomery(b):
    """Poloměr oblouku v každém bodě uzavřené čáry, měřený přes 4 m."""
    k = int(round(4 / KROK))
    a, c = np.roll(b, k, 0), np.roll(b, -k, 0)
    u, v = b - a, c - b
    plocha = np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0])
    return np.hypot(*u.T) * np.hypot(*v.T) * np.hypot(*(c - a).T) / np.maximum(2 * plocha, 1e-6)


def _kolej(sit, hrany):
    """Osa koleje podél okruhu: (body po KROK metrech, pořadí hrany u každého bodu, kde na hraně)."""
    body, cislo, na_hrane, posun = [], [], [], []
    for n, (i, s) in enumerate(hrany):
        q = sit.body(i, s)
        t = np.linspace(0, sit.delky[i], len(q))
        w = np.full(len(q), OSA_KOLEJE if sit.dve[i] else 0.0 if sit.delky[i] > KRATKA else np.nan)
        for soused, u_konce in ((hrany[n - 1][0], t), (hrany[(n + 1) % len(hrany)][0], sit.delky[i] - t)):
            if sit.dve[soused] != sit.dve[i]:                         # tady se kolej přibližuje ke středu, nebo se od něj vzdaluje
                w[u_konce < min(PRECHOD, sit.delky[i] * 0.45)] = np.nan
        body.append(q[:-1]); cislo.append(np.full(len(q) - 1, n)); na_hrane.append(t[:-1]); posun.append(w[:-1])          # noqa: E702
    body, cislo, na_hrane, posun = map(np.concatenate, (body, cislo, na_hrane, posun))
    n = len(body)
    zname = np.flatnonzero(np.isfinite(posun))
    if len(zname) < n:                                                # mezi známými místy plynulý přechod bez zlomu na koncích
        i = np.arange(n)
        za = np.searchsorted(zname, i, side="left") % len(zname)
        a, b = zname[(za - 1) % len(zname)], zname[za]
        x = ((i - a) % n) / np.maximum((b - a) % n, 1)
        posun = np.where(np.isfinite(posun), posun, posun[a] + (posun[b] - posun[a]) * x * x * (3 - 2 * x))
    stred = _dokola(body, 1.0 / KROK)
    v = np.roll(stred, -2, 0) - np.roll(stred, 2, 0)
    v = _dokola(v / np.hypot(*v.T)[:, None], 2.0 / KROK)
    v /= np.hypot(*v.T)[:, None]
    b = stred + np.column_stack([-v[:, 1], v[:, 0]]) * _dokola(posun, 2.0 / KROK)[:, None]
    for _ in range(60):                                               # ostré lomy na výhybkách se rozloží do oblouku
        ostre = polomery(b) < NEJMENSI_POLOMER
        if not ostre.any():
            break
        vaha = np.clip(_dokola(ostre.astype(float), 5 / KROK) * 3, 0, 1)[:, None]
        b = b + (_dokola(b, 3 / KROK) - b) * vaha
    return b, cislo, na_hrane


def _otisk():
    h = hashlib.md5(osy.SOUBOR.read_bytes()[:200])                     # začíná otiskem os
    for f in (Path(__file__), Path(jizdni_rad.__file__), Path(technicka_mapa.__file__)):
        h.update(f.read_bytes())
    h.update(json.dumps([jizdni_rad.SOUBOR.stat().st_size, osy.SOUBOR.stat().st_size]).encode())
    return h.hexdigest()


def pripravit():
    """Spočítá okruhy linek a všechny koleje, když ještě nejsou nebo se něco změnilo."""
    rad = jizdni_rad.tramvaje()
    otisk = _otisk()
    if SOUBOR.exists() and pickle.loads(SOUBOR.read_bytes())["otisk"] == otisk:
        return SOUBOR
    c, sit = N.ctverec(0, 0), Sit()
    linky, koleje, projete, hotovo = {}, [], set(), []
    for jmeno, x in rad.items():
        zastavky = [z | dict(konecna=n in (0, len(smer) - 1), smer=k) for k, smer in enumerate(x["smery"]) for n, z in enumerate(smer)]
        hrany, kde = sit.okruh(zastavky)
        b, cislo, na_hrane = _kolej(sit, hrany)
        for z, (n, s) in zip(zastavky, kde):
            i = np.flatnonzero(cislo == n % len(hrany))                   # poslední zastávka může stát na hraně, kterou okruh začíná
            z["bod_okruhu"] = int(i[np.abs(na_hrane[i] - s).argmin()])
        linky[jmeno] = dict(body=b, zastavky=zastavky, spoju=x["spoju"], cisla=[sit.cisla[hrany[n][0]] for n in cislo])
        meze = np.flatnonzero(np.diff(np.concatenate([[-1], cislo, [-1]])))
        for od, do in zip(meze[:-1], meze[1:]):
            projete.add(hrany[cislo[od]])
            g = LineString(np.vstack([b[od:do], b[do % len(b)]]))
            okoli = g.buffer(0.5)
            stare = [k.intersection(okoli) for k in hotovo if k.intersects(okoli)]
            kusy = [k for k in shapely.get_parts(shapely.line_merge(g.difference(shapely.union_all(stare).buffer(0.04)))) if k.length > 0.6] if stare else [g]      # po stejné koleji už jede jiná linka
            for k in kusy:
                koleje.append((sit.cisla[hrany[cislo[od]][0]], k))
            hotovo.append(g)
    for i in range(len(sit.hrany)):                                   # koleje, po kterých žádná linka nejezdí: vozovna, spojky a druhá kolej smyček
        for s in ((1, -1) if sit.dve[i] else (1,)):
            if (i, s) in projete or not sit.dve[i] and (i, -s) in projete:
                continue
            g = LineString(sit.body(i, s))
            koleje.append((sit.cisla[i], LineString(g.offset_curve(OSA_KOLEJE).coords) if sit.dve[i] else g))
    utm = lambda g: LineString(np.column_stack(c.z_mistnich(*shapely.get_coordinates(g).T)))                                      # noqa: E731
    trate = [dict(cislo_cary=n, dve=dve, body=h) for n, dve, h in zip(sit.cisla, sit.dve, sit.hrany)]
    SOUBOR.write_bytes(pickle.dumps(dict(otisk=otisk, linky=linky, trate=trate, koleje=[dict(cislo_cary=n, geometrie=utm(g.simplify(0.01))) for n, g in koleje])))
    return SOUBOR


_nactene = {}


def nacti():
    """dict(linky, trate, koleje): okruhy linek, středy tratí a osy jednotlivých kolejí, viz pripravit()."""
    zmena = SOUBOR.stat().st_mtime_ns
    if zmena not in _nactene:
        _nactene.clear()
        _nactene[zmena] = pickle.loads(SOUBOR.read_bytes())
    return _nactene[zmena]


def na_moste(mosty, utm, smery, cislo):
    """Výška mostovky v bodech koleje (UTM), mimo most NaN. Koleje vedou i po druhém z dvojice mostů vedle sebe, ke kterému jejich čára nepatří."""
    v = np.full(len(utm), np.nan)
    bod = shapely.points(utm)
    for m in mosty:
        if cislo in m.dole:
            continue
        i = np.flatnonzero(shapely.contains(m.deska.buffer(0.05), bod))
        if cislo not in m.nahore:
            i = i[vozovky._podel_osy(m, utm[i], smery[i])]
        if len(i):
            v[i] = np.fmax(v[i], vozovky.vyska_mostovky(m.objekty, *utm[i].T))
    return v


def v_okne(pilot):
    """Koleje v okně čtverce, v UTM."""
    okno = shapely.box(pilot.vychod_0, pilot.sever_0, pilot.vychod_0 + pilot.velikost_m, pilot.sever_0 + pilot.velikost_m)
    return [k | dict(geometrie=g) for k in nacti()["koleje"] if k["geometrie"].intersects(okno)
            for g in shapely.get_parts(k["geometrie"].intersection(okno)) if g.geom_type == "LineString" and g.length > 0.5]


if __name__ == "__main__":
    pripravit()
    d = nacti()
    for jmeno, l in d["linky"].items():
        r = polomery(l["body"])
        print(jmeno, "okruh km", round(len(l["body"]) * KROK / 1000, 2), "zastávek", len(l["zastavky"]), "nejmenší poloměr", round(r.min(), 1), "pod 25 m bodů", int((r < 25).sum()))
    print("kolejí km", round(sum(k["geometrie"].length for k in d["koleje"]) / 1000, 2), "kusů", len(d["koleje"]))
