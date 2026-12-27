"""Kudy, jak rychle a kolik jezdí tramvají: okruhy linek, zastávky, světla a místa, kde se potkávají s auty, chodci a mezi sebou.

Každá linka je jeden uzavřený okruh po skutečných kolejích (koleje.py) se skutečnými zastávkami a počtem spojů z jízdního řádu
(jizdni_rad.py). Odhad jsou rychlosti, doba stání, místa u semaforů a to, kterými světly se tramvaj řídí: bere si ta, která mají
auta jedoucí vedle ní. Počítá se pro celou mapu najednou až po jízdních pruzích. Souřadnice jsou místní metry centra.
"""
import math

import numpy as np
import shapely
from scipy.ndimage import gaussian_filter1d
from scipy.spatial import cKDTree
from shapely.geometry import LineString

from . import koleje, troleje
from .doprava import AUTO, _prevzorkuj, _smery

KROK = 2.0                        # vzdálenost bodů okruhu
VUZ = (27.0, 2.48)                # délka a šířka tramvaje, stejné rozměry má tramvaj/vuz.py
NEJVIC = 50 / 3.6                 # nejvyšší rychlost
V_KRIZENI = 30 / 3.6              # a přes výhybky a křížení
DO_STRANY = 0.9                   # pohodlné zrychlení v oblouku (m/s²)
BRZDI = 1.0                       # stejně to má provoz/logika.py
STOJI, STOJI_NA_KONECNE = 16.0, 40.0      # vteřin v zastávce, obojí odhad
MIMO_TRAMVAJ = 0.12               # tolik místa zbude mezi tramvají a autem, které kolem ní projede
OBLOUK = 0.35                     # o tolik článek v nejprudším oblouku vyčnívá ze své dráhy
SPOLECNA = 0.5                    # blíž u sebe jsou dvě trasy na téže koleji
HLADCE = 1.5                      # na kolika metrech se výška trati vyhladí
VEDLE_SEBE = 2.85                 # blíž už by se dvě tramvaje dotkly
KUS_BLOKU = 34.0                  # křížení kolejí blíž za sebou, než je dlouhá tramvaj, se projíždějí naráz
ZA_USEKEM = 15.0                  # kolik metrů za úsekem se ještě hledá další kolej, aby auto nezastavilo mezi dvěma
PRED_SPOJENIM = 12.0              # kde byla tramvaj tolik metrů před místem, kde se její kolej potká s autem,
ZBOKU = 3.5                       # a jak daleko od cesty auta, aby to znamenalo, že přijíždí odjinud
NA_SPOJI = 1.0                    # koleje takhle blízko za začátkem úseku hlídá už úsek před ním
MEZI_KOLEJEMI = 6.5               # na tolik místa mezi dvěma kolejemi se auto nevejde
SVETLA_DO_STRANY = 9.0            # jak daleko od koleje smí vést pruh, jehož světla platí i pro tramvaj


def _useky(ano, spoj=1):
    """Souvislé kusy pravdivých hodnot jako [(první, poslední)]; mezery do `spoj` členů se přeskočí."""
    i = np.flatnonzero(ano)
    if not len(i):
        return []
    rez = np.flatnonzero(np.diff(i) > spoj)
    return list(zip(i[np.r_[0, rez + 1]].tolist(), i[np.r_[rez, len(i) - 1]].tolist()))


def _dokola(ano, spoj):
    """Totéž na okruhu: kus přes jeho konec má poslední číslo větší než počet bodů."""
    n = len(ano)
    if ano.all():
        return [(0, n - 1)]
    posun = int(np.flatnonzero(~ano)[0]) if ano.any() else 0
    kusy = _useky(np.roll(ano, -posun), spoj)
    if len(kusy) > 1 and kusy[0][0] + n - kusy[-1][1] <= spoj:
        kusy = [(kusy[-1][0], kusy[0][1] + n)] + kusy[1:-1]
    return sorted((a + posun - n * (a + posun >= n), b + posun - n * (a + posun >= n)) for a, b in kusy)


class Linka:
    """Okruh jedné linky po bodech, které jsou od sebe `krok` metrů (blízko 2 m, aby jich byl celý počet)."""

    def __init__(self, jmeno, x, mapa):
        self.jmeno, self.spoju = jmeno, x["spoju"]
        b, puvodni = x["body"], len(x["body"])
        self.delka = float(np.hypot(*(np.roll(b, -1, 0) - b).T).sum())
        n = int(round(self.delka / KROK))
        s = np.concatenate([[0], np.cumsum(np.hypot(*(np.roll(b, -1, 0) - b).T))])
        self.krok, q = self.delka / n, np.arange(n) * self.delka / n
        self.body = np.column_stack([np.interp(q, s, np.r_[b[:, i], b[0, i]]) for i in (0, 1)])
        v = np.roll(self.body, -1, 0) - np.roll(self.body, 1, 0)
        self.smer = v / np.hypot(*v.T)[:, None]
        cisla = np.array(x["cisla"])[np.minimum((q / self.delka * puvodni).astype(int), puvodni - 1)]
        self.z = self._vysky(mapa, cisla)
        self.drat = self._drat(mapa, cisla)
        r = koleje.polomery(b)[np.minimum((q / self.delka * puvodni).astype(int), puvodni - 1)]
        self.polomer = np.minimum.reduce([np.roll(r, i) for i in range(-3, 4)])                      # oblouk platí, dokud v něm je celý článek
        self.zastavky = [z | dict(s=float(s[z["bod_okruhu"] % puvodni])) for z in x["zastavky"]]
        self.strom = cKDTree(self.body)

    def _vysky(self, mapa, cisla):
        """Výška temene kolejí. Po mostech se jede po mostovce, proto se ptá po kusech se stejnou osou."""
        z, meze = np.empty(len(cisla)), np.r_[0, np.flatnonzero(cisla[1:] != cisla[:-1]) + 1, len(cisla)]
        for a, b in zip(meze[:-1], meze[1:]):
            z[a:b] = mapa._rozdel(self.body[a:b], lambda c, q, i, a=a, b=b: self._vyska(c, q, self.smer[a:b][i], int(cisla[a])))
        return gaussian_filter1d(z, HLADCE / self.krok, mode="wrap")                                                                  # tramvaj hrbolky vozovky nekopíruje

    def _drat(self, mapa, cisla):
        """Výška trolejového drátu nad kolejí, podle ní se zvedá sběrač."""
        h, meze = np.empty(len(cisla)), np.r_[0, np.flatnonzero(cisla[1:] != cisla[:-1]) + 1, len(cisla)]
        for a, b in zip(meze[:-1], meze[1:]):
            h[a:b] = mapa._rozdel(self.body[a:b], lambda c, q, i, a=a, b=b: troleje.pod_mosty(c.mosty, np.column_stack(c.pilot.z_mistnich(*q.T)), self.z[a:b][i] + c.pilot.vyska_pocatku_m, int(cisla[a])))
        n = len(h)
        return troleje.pozvolna(np.tile(h, 3), self.krok)[n:2 * n]

    @staticmethod
    def _vyska(c, b, v, cislo):
        zeme, utm = c.zem.vyska(*b.T), np.column_stack(c.pilot.z_mistnich(*b.T))
        most = koleje.na_moste(c.mosty, utm, v * [1, -1], cislo) - c.pilot.vyska_pocatku_m
        return np.fmax(most, zeme) if len(c.mosty) else zeme

    def rychlosti(self, pomalu):
        """Nejvyšší rychlost v každém bodě tak, aby stihla před pomalejším místem zabrzdit."""
        v = np.minimum(NEJVIC, np.sqrt(DO_STRANY * np.maximum(self.polomer, 15)))
        v[pomalu] = np.minimum(v[pomalu], V_KRIZENI)
        for _ in range(2):
            for i in range(len(v) - 1, -1, -1):
                v[i] = min(v[i], math.sqrt(v[(i + 1) % len(v)] ** 2 + 2 * BRZDI * self.krok))
        self.rychlost = v

    def doba_okruhu(self):
        """Za kolik vteřin objede okruh i se zastávkami, a kde je po každé šedesátině téhle doby. Bez čekání na světla."""
        v, n = self.rychlost.copy(), len(self.body)
        for z in self.zastavky:                                            # brzdí do zastávky a zase se rozjíždí
            i = np.arange(-120, 121)
            k = (int(z["s"] / self.krok) + i) % n
            v[k] = np.minimum(v[k], np.sqrt(2 * BRZDI * np.abs(i) * self.krok + 0.5))
        dt = self.krok / v
        for z in self.zastavky:
            dt[int(z["s"] / self.krok) % n] += z["stoji"]
        t = np.concatenate([[0], np.cumsum(dt)])
        self.doba = float(t[-1])
        self.mista = np.interp(np.linspace(0, self.doba, 61), t, np.arange(n + 1) * self.krok).tolist()

    def misto(self, i):
        return i % len(self.body) * self.krok


class Tramvaje:
    """`linky`, `zony` (kde úsek pro auta zasahuje do dráhy tramvaje), `bloky` (kde by se potkaly dvě tramvaje), u každé linky `svetla` a `prechody`."""

    def __init__(self, mapa, doprava):
        self.mapa, self.doprava = mapa, doprava
        self.linky = [Linka(j, x, mapa) for j, x in koleje.nacti()["linky"].items()]
        self._globalne()
        self._bloky()
        for k, l in enumerate(self.linky):
            pomalu = np.zeros(len(l.body), bool)
            for b in self.bloky:
                if b["linka"] == k:
                    pomalu[np.arange(b["bod_od"], b["bod_do"] + 1) % len(pomalu)] = True
            l.rychlosti(pomalu)
        self._prechody()
        self._zastavky()
        for l in self.linky:
            l.doba_okruhu()
        self._zony()
        self._svetla()

    # ------------------------------------------------------------ tramvaje mezi sebou

    def _globalne(self):
        """Každý bod okruhu dostane místo na skutečné koleji (`globalni`, metry). Linky, které jedou po téže koleji, tam mají stejná čísla,
        a tramvaj tak pozná, kdo jede před ní, i když patří k jiné lince."""
        for k, l in enumerate(self.linky):
            l.globalni = 100000.0 * (k + 1) + np.arange(len(l.body)) * l.krok
            for m in self.linky[:k]:
                volne = l.globalni >= 100000.0 * (k + 1)
                d, i = m.strom.query(l.body)
                r = l.body - m.body[i]
                podel, stranou = (r * m.smer[i]).sum(1), np.abs(r[:, 0] * -m.smer[i, 1] + r[:, 1] * m.smer[i, 0])
                stejne = volne & (d < 2 * KROK) & (stranou < SPOLECNA) & ((l.smer * m.smer[i]).sum(1) > 0.9)
                l.globalni[stejne] = (m.globalni[i] + podel)[stejne]

    def _bloky(self):
        """Místa, kde se koleje kříží, sbíhají nebo rozbíhají: tramvaj do nich smí, jen když tam nejede jiná po trase, která jí překáží."""
        dvojice = []
        for k, l in enumerate(self.linky):
            for m, o in enumerate(self.linky):
                sousedi = l.strom.query_ball_tree(o.strom, VEDLE_SEBE + 0.35)
                a = np.repeat(np.arange(len(sousedi)), [len(x) for x in sousedi])
                b = np.array([j for x in sousedi for j in x])
                r = o.body[b] - l.body[a]
                stejna = (np.abs(l.globalni[a] - o.globalni[b]) < 6) | (k == m) & (np.abs((a - b + len(l.body) // 2) % len(l.body) - len(l.body) // 2) * l.krok < 12)
                blizko = np.hypot(*r.T) < VEDLE_SEBE
                podel = (l.smer[a] * o.smer[b]).sum(1)
                soubezne = (podel < -0.9) & (np.abs(r[:, 0] * -l.smer[a, 1] + r[:, 1] * l.smer[a, 0]) > 2.7)                 # protijedoucí na druhé koleji
                ano = blizko & ~stejna & ~soubezne
                dvojice += [(k, int(x), m, int(y)) for x, y in zip(a[ano], b[ano])]
        self.bloky, kde = [], {}
        for k, l in enumerate(self.linky):
            obsazene = np.zeros(len(l.body), bool)
            obsazene[[x for q, x, _, _ in dvojice if q == k]] = True
            for od, do in _dokola(obsazene, int(KUS_BLOKU / l.krok)):
                for i in range(od, do + 1):
                    kde[k, i % len(l.body)] = len(self.bloky)
                self.bloky.append(dict(linka=k, bod_od=od, bod_do=do, prekazi=set()))
        for k, x, m, y in dvojice:
            a, b = kde[k, x], kde[m, y]
            self.bloky[a]["prekazi"].add(b)
            self.bloky[b]["prekazi"].add(a)

    # ------------------------------------------------------------ přechody a zastávky

    def _prechody(self):
        """Přechody, přes které vede kolej: u každé linky [(kde, číslo přechodu)]."""
        pasy = shapely.STRtree([LineString([q["od"], q["do"]]) for q in self.doprava.prechody])
        for l in self.linky:
            l.prechody = []
            for a in range(0, len(l.body), 100):
                kus = LineString(l.body[np.arange(a, a + 101) % len(l.body)])
                for n in np.sort(pasy.query(kus, predicate="intersects")).tolist():
                    for q in shapely.get_parts(shapely.intersection(kus, pasy.geometries[n])):
                        l.prechody.append(((a * l.krok + kus.project(q.centroid)) % l.delka, n))
            l.prechody.sort()

    def _zastavky(self):
        """Kde stojí předek tramvaje a jak dlouho. Když by zadkem nebo předkem stála na přechodu, kousek popojede nebo zastaví dřív."""
        self.na_prechodu = []
        for l in self.linky:
            for z in l.zastavky:
                cil = z["s"] + 1.0
                blizke = [((p - cil + l.delka / 2) % l.delka) - l.delka / 2 for p, _ in l.prechody]
                blizke = [p for p in blizke if -VUZ[0] - 22 < p < 22]
                volno = lambda d: all(p > d + 2.6 or p < d - VUZ[0] - 2.2 for p in blizke)                                       # noqa: B023,E731
                posun = next((d for d in sorted(np.arange(-16, 16.1, 0.5), key=lambda d: (abs(d), d)) if volno(d)), None)
                if posun is None:
                    self.na_prechodu.append((l.jmeno, z["jmeno"]))
                    posun = 0.0
                z["posun"], z["s"] = float(posun), (cil + float(posun)) % l.delka
                z["stoji"] = STOJI_NA_KONECNE if z["konecna"] else STOJI
            l.zastavky.sort(key=lambda z: z["s"])

    # ------------------------------------------------------------ tramvaje a auta

    def _cesta(self, i):
        """Body úseku po půl metru a za ním ještě kousek toho, který na něj navazuje."""
        u = self.doprava.useky
        b = u[i]["body"][:, :2]
        self_delka = LineString(b).length
        if u[i]["dalsi"]:
            dal, d = [], u[i]["dalsi"][0]
            while d is not None and sum(len(x) for x in dal) * 1.5 < ZA_USEKEM + 3:
                dal.append(u[d]["body"][1:, :2])
                d = u[d]["dalsi"][0] if u[d]["dalsi"] else None
            b = np.vstack([b] + dal)
        c = _prevzorkuj(b, 0.5)
        s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(c, axis=0).T))])
        n = int(np.searchsorted(s, self_delka + ZA_USEKEM))
        return c[:n], s[:n], self_delka

    def _zony(self):
        """Pro každý úsek a každou linku: odkud kam na úseku by auto stálo v dráze tramvaje a které místo okruhu to je.

        `soubeh`: auto jede po koleji stejným směrem, jedou tedy za sebou. Jinak ji jen přejíždí a tramvaj pouští.
        `stop`: kde má před kolejemi zastavit předek auta; leží-li dvě koleje moc blízko u sebe, čeká se už před první. −1000 = tady se nečeká.
        """
        self.zony, self.proti = [[] for _ in self.doprava.useky], []
        pul_vozu, pul_auta = VUZ[1] / 2 + MIMO_TRAMVAJ, AUTO[1] / 2 + 0.08
        for i, p in enumerate(self.doprava.useky):
            c, s, delka = self._cesta(i)
            v = _smery(c)
            for k, l in enumerate(self.linky):
                sousedi = l.strom.query_ball_point(c, pul_vozu + pul_auta + OBLOUK + 1.2)
                if not any(sousedi):
                    continue
                a = np.repeat(np.arange(len(c)), [len(x) for x in sousedi])
                b = np.array([j for x in sousedi for j in x], int)
                r, cos = l.body[b] - c[a], (v[a] * l.smer[b]).sum(1)
                stranou, podel = np.abs(r[:, 0] * -l.smer[b, 1] + r[:, 1] * l.smer[b, 0]), np.abs((r * l.smer[b]).sum(1))
                presah = np.where(l.polomer[b] < 80, OBLOUK * np.clip(20 / l.polomer[b], 0, 1), 0)
                ano = (podel <= l.krok * 0.6) & (stranou < pul_vozu + presah + pul_auta * np.abs(cos))
                if not ano.any():
                    continue
                if abs(p["body"][len(p["body"]) // 2, 2] - l.z[b[ano][0]]) > 3.0 and abs(p["body"][0, 2] - l.z[b[ano][0]]) > 2.5:      # po mostě nad tratí nebo pod ní
                    continue
                a, b, cos = a[ano], b[ano], cos[ano]
                for od, do in _useky(np.bincount(a, minlength=len(c)) > 0, 3):
                    self._zona(i, k, c, delka, s, od, do, a, b, cos)
            self._zastav_pred(i, delka)

    def _zona(self, i, k, cesta, delka, s, od, do, a, b, cos):
        """Jeden souvislý kus úseku u kolejí. Okruh kolem něj může vést víckrát (tam a zpátky), každý průjezd je zóna zvlášť."""
        l = self.linky[k]
        uvnitr = (a >= od) & (a <= do)
        n = len(l.body)
        ktere = np.zeros(n, bool)
        ktere[b[uvnitr]] = True
        for z, konec in _dokola(ktere, 6):
            v_ni = uvnitr & (((b - z) % n) <= konec - z)
            x, y, c = a[v_ni], (b[v_ni] - z) % n + z, cos[v_ni]
            predtim = l.body[int(z - round(PRED_SPOJENIM / l.krok)) % n]
            zboku = np.hypot(*(cesta - predtim).T).min() > ZBOKU           # tramvaj na místo přijede odjinud než auto
            if s[x.min()] > delka + ZA_USEKEM - 1 or s[x.max()] < 0.3:
                continue
            podelne = np.abs(c) > 0.7
            soubeh = c[podelne].size > 0 and np.median(c) > 0.7
            if not soubeh and (c < -0.85).sum() * 0.5 / 2 > 3:
                self.proti.append((i, self.linky[k].jmeno, round(float(s[x.max()] - s[x.min()]), 1), np.round(l.body[z % n]).astype(int).tolist()))
            if soubeh:                                                     # kde začátek a konec zóny na okruhu opravdu leží
                prvni, posledni = np.median(y[x == x.min()]), np.median(y[x == x.max()])
                z, konec = min(prvni, posledni), max(prvni, posledni, min(prvni, posledni) + 1)
            self.zony[i].append(dict(linka=k, od=float(s[x.min()]), do=float(s[x.max()]), k_od=l.misto(z), k_delka=float((konec - z) * l.krok), soubeh=bool(soubeh), zboku=bool(zboku)))

    def _zastav_pred(self, i, delka):
        """Kde má auto před kolejemi zastavit. Mezi dvěma kolejemi nestojí, ale na koleji, po které samo jede, počká na protijedoucí tramvaj i na tu, která se připojí z boku."""
        zony = self.zony[i] = [z for z in sorted(self.zony[i], key=lambda z: z["od"]) if z["od"] < delka + ZA_USEKEM - 1]
        zacatek, konec, pres, po_koleji = None, -99.0, -99.0, None         # odkud se čeká, kam až koleje sahají, konec posledního křížení, odkud jede po koleji
        for z in zony:
            sve_misto = po_koleji is not None and (z["zboku"] or not z["soubeh"]) and z["od"] > max(1.0, pres + MEZI_KOLEJEMI, po_koleji + MEZI_KOLEJEMI if po_koleji > 1.0 else 0.0)
            if zacatek is None or z["od"] > konec + MEZI_KOLEJEMI or sve_misto:
                zacatek = z["od"]
            if z["soubeh"]:
                po_koleji = z["od"] if po_koleji is None or z["od"] > konec + MEZI_KOLEJEMI else po_koleji
            else:
                pres = max(pres, z["do"])
            konec = max(konec, z["do"])
            z["stop"] = zacatek if zacatek > NA_SPOJI else -1000.0          # zóna od začátku úseku: rozhodlo se už na tom předchozím
        self.zony[i] = [z for z in zony if z["stop"] <= delka + NA_SPOJI + 0.5]      # a ten ji proto musí znát, i když začíná až těsně za ním

    # ------------------------------------------------------------ světla

    def _svetla(self):
        """Tramvaj se řídí světly aut, která jedou vedle ní stejným směrem: u každé linky [(kde zastaví předek, skupina)]."""
        u = self.doprava.useky
        for l in self.linky:
            l.svetla = []
        for kriz in self.doprava.krizovatky:
            for l in self.linky:
                navrhy = []
                for i in kriz["pruhy"]:
                    b, v = u[i]["body"][-1, :2], _smery(u[i]["body"])[-1]
                    for n in l.strom.query_ball_point(b - v * u[i].get("stop", 0.0), SVETLA_DO_STRANY):
                        r = l.body[n] - b
                        if v @ l.smer[n] > 0.85 and abs(r @ l.smer[n]) <= l.krok * 0.6:
                            navrhy.append((n, float(np.hypot(*r)), u[i]["semafor"], i))
                for od, do in _useky(np.isin(np.arange(len(l.body)), [x[0] for x in navrhy]), 15):          # jeden příjezd ke křižovatce
                    moznosti = [x for x in navrhy if od <= x[0] <= do]
                    n, _, g, i = min(moznosti, key=lambda x: x[1])
                    n = min(x[0] for x in moznosti if x[2] == g)
                    if self._ma_proc_stat(l, n, kriz):
                        l.svetla.append((l.misto(n), g))
        for l in self.linky:
            l.svetla.sort()

    def _ma_proc_stat(self, l, n, kriz):
        """Kříží tramvaj za světly něco, co řídí stejná křižovatka?"""
        kus = LineString(l.body[np.arange(n, n + int(60 / l.krok)) % len(l.body)])
        stopy = [LineString(self.doprava.useky[i]["body"][:, :2]) for i in kriz["spojky"]]
        pres = [LineString([self.doprava.prechody[m]["od"], self.doprava.prechody[m]["do"]]) for m in kriz["prechody"]]
        for g in stopy + pres:
            q = g.intersection(kus)
            if not q.is_empty and (g in pres or abs(self._uhel(g, kus, q.centroid)) > 25):
                return True
        return False

    @staticmethod
    def _uhel(g, h, bod):
        v = [np.subtract(*(np.array(c.interpolate(min(max(c.project(bod) + d, 0), c.length)).coords[0]) for d in (1.5, -1.5))) for c in (g, h)]
        return math.degrees(math.atan2(v[0][0] * v[1][1] - v[0][1] * v[1][0], v[0] @ v[1])) % 180 if min(np.hypot(*x) for x in v) > 0.1 else 0

    # ------------------------------------------------------------ výsledek

    def pole(self):
        """Seznamy pro provoz/logika.py. Centimetry a vteřiny."""
        cm = lambda x: round(float(x) * 100, 1)                                                                                        # noqa: E731
        d = {k: [] for k in ("KOd KN KL KKrok KDoba KBody KDrat KRychl KGlob KMista KSpoju KZastOd KZastN ZastS ZastStoji ZastKonec ZastCil KSemOd KSemN SvetloS SvetloG "
                             "KPrechOd KPrechN KPrechS KPrechC KBlokOd KBlokN BlokOd BlokDo BlokParOd BlokParN BlokPar KVozuOd KVozuN "
                             "UZonaOd UZonaN ZonaLinka ZonaOd ZonaDo ZonaStop ZonaKOd ZonaKDelka ZonaSoubeh").split()}
        poradi = {id(b): n for n, b in enumerate(self.bloky)}
        for k, l in enumerate(self.linky):
            d["KOd"].append(len(d["KBody"]))
            d["KN"].append(len(l.body))
            d["KL"].append(round(l.delka * 100, 3))
            d["KKrok"].append(round(l.krok * 100, 6))
            d["KDoba"].append(round(l.doba, 1))
            d["KBody"] += [[cm(x), cm(y), cm(z)] for (x, y), z in zip(l.body, l.z)]
            d["KDrat"] += [cm(h) for h in l.drat]
            d["KRychl"] += [cm(v) for v in l.rychlost]
            d["KGlob"] += [cm(g) for g in l.globalni]
            d["KMista"] += [cm(x) for x in l.mista]
            d["KSpoju"] += [float(x) for x in l.spoju]
            bloky = sorted((b for b in self.bloky if b["linka"] == k), key=lambda b: b["bod_od"])
            assert [poradi[id(b)] for b in bloky] == list(range(len(d["BlokOd"]), len(d["BlokOd"]) + len(bloky)))
            for jmeno, cil, seznam in (("KZast", "ZastS", l.zastavky), ("KSem", "SvetloS", l.svetla), ("KPrech", "KPrechS", l.prechody), ("KBlok", "BlokOd", bloky)):
                d[jmeno + "Od"].append(len(d[cil]))
                d[jmeno + "N"].append(len(seznam))
                if jmeno == "KZast":
                    d["ZastS"] += [cm(z["s"]) for z in seznam]
                    d["ZastStoji"] += [z["stoji"] for z in seznam]
                    d["ZastKonec"] += [bool(z["konecna"]) for z in seznam]
                    d["ZastCil"] += [2 * k + int(z["smer"]) for z in seznam]                    # řádek nápisu na displeji, stejné pořadí má cile() v tramvaj/vuz.py
                elif jmeno == "KSem":
                    d["SvetloS"] += [cm(x[0]) for x in seznam]
                    d["SvetloG"] += [int(x[1]) for x in seznam]
                elif jmeno == "KPrech":
                    d["KPrechS"] += [cm(x[0]) for x in seznam]
                    d["KPrechC"] += [int(x[1]) for x in seznam]
                else:
                    for b in seznam:
                        d["BlokOd"].append(cm(l.misto(b["bod_od"])))
                        d["BlokDo"].append(cm((b["bod_do"] - b["bod_od"]) * l.krok))
                        d["BlokParOd"].append(len(d["BlokPar"]))
                        d["BlokParN"].append(len(b["prekazi"]))
                        d["BlokPar"] += sorted(b["prekazi"])
            d["KVozuOd"].append(sum(d["KVozuN"]))
            d["KVozuN"].append(max(self.vozu(l, h) for h in range(24)))
        for zony in self.zony:
            d["UZonaOd"].append(len(d["ZonaOd"]))
            d["UZonaN"].append(len(zony))
            for z in zony:
                d["ZonaLinka"].append(z["linka"])
                d["ZonaSoubeh"].append(z["soubeh"])
                for jmeno, klic in (("ZonaOd", "od"), ("ZonaDo", "do"), ("ZonaStop", "stop"), ("ZonaKOd", "k_od"), ("ZonaKDelka", "k_delka")):
                    d[jmeno].append(cm(z[klic]))
        d["VDelka"] = cm(VUZ[0])
        return d

    @staticmethod
    def vozu(l, hodina):
        """Kolik tramvají linka v tuhle hodinu potřebuje, aby jezdily po tolika minutách jako ve skutečnosti."""
        return int(math.ceil(l.doba * l.spoju[hodina] / 3600)) if l.spoju[hodina] else 0

    def zkontroluj(self):
        """[(název, hodnota, jednotka, mez, vysvětlení)]"""
        schod = max(float(np.abs(np.diff(np.r_[l.z, l.z[0]])).max()) for l in self.linky)
        rozestup = max(max(np.diff([z["s"] for z in l.zastavky] + [l.zastavky[0]["s"] + l.delka])) for l in self.linky)
        dlouhe = [x for x in self.proti if x[2] > 25]
        return [
            ("Schody na tramvajové trati", schod * 100, "cm", 25, f"Největší výškový rozdíl mezi dvěma body okruhu ({KROK:.0f} m)."),
            ("Nejprudší oblouk tramvaje", 1000 / min(float(l.polomer.min()) for l in self.linky), "‰", 1000 / 18, "Převrácená hodnota nejmenšího poloměru v tisícinách: 55 je poloměr 18 m."),
            ("Auta proti tramvaji", len(dlouhe), "úseků", 0, "Pruhů a průjezdů křižovatkou, které vedou víc než 25 m po koleji, po které jezdí tramvaje proti nim. " + str(dlouhe[:6] or "")),
            ("Tramvaje stojící na přechodu", len(self.na_prechodu), "zastávek", 0, "Zastávek, ve kterých by tramvaj zavírala přechod pro chodce. " + str(self.na_prechodu or "")),
            ("Nejdelší kus bez zastávky", rozestup, "m", 1600, "Největší vzdálenost dvou zastávek na okruhu."),
        ]

    def pocty(self):
        return dict(tramvajovych_linek=len(self.linky), tramvaji_ve_spicce=sum(max(self.vozu(l, h) for h in range(24)) for l in self.linky), tramvajovych_zastavek=sum(len(l.zastavky) for l in self.linky),
                    okruhy_tramvaji_km=round(sum(l.delka for l in self.linky) / 1000, 1), mist_kde_se_koleje_krizi=len(self.bloky), mist_kde_auta_potkaji_tramvaj=sum(map(len, self.zony)),
                    svetel_pro_tramvaje=sum(len(l.svetla) for l in self.linky))


__all__ = ["Tramvaje"]
