"""Kudy chodí lidé: okruhy po chodnících, náměstích a parcích, přes vozovku jen na místech pro přecházení.

Po volné ploše se rozhodí body, sousední se spojí, když mezi nimi nic nestojí, a po téhle síti se hledají okružní procházky.
Každý okruh se dá jít oběma směry a nikde nekončí. Kudy lidé skutečně chodí, data neříkají, je to odhad.

Každý čtverec se počítá zvlášť v okně s přesahem, okruhy proto vedou i kousek k sousedům a lidé hranici přecházejí. Nejdřív všechny čtverce
řeknou, kde chybí místa pro přecházení (`prechody_navic`), a teprve když je mapa zná všechna, hledají se okruhy (`okruhy`).
Souřadnice jsou místní metry čtverce: x = východ, y = jih, z = výška nad počátkem.
"""
import numpy as np
import shapely
from scipy.ndimage import distance_transform_edt, gaussian_filter1d, map_coordinates, minimum_filter1d
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Point

from . import koleje
from .doprava import _delky, _prevzorkuj, _vpravo, _vyhlad
from .vybaveni import KROK as POLICKO, PRISTRESEK, SLOUPY, obrys
from .znaceni import PRECHOD

KROK = 1.0                   # vzdálenost bodů na trase
OKRUHU = 260                 # v centru
OKRUHU_JINDE = 130           # v ostatních čtvercích se stejně hustými chodníky, kde je jich míň, tam poměrně méně
CHODNIKU = 1655.0            # `chodniku` v centru
OKRUHU_NA_SEMAFOR = 8        # a k tomu tolik přes každý přechod se semafory
OD_SEMAFORU = 110.0          # aspoň tak daleko od něj vedou: chodci se objevují nejblíž 48 m od hráče a musí k němu mít odkud přijít
DELKA = (120.0, 800.0)       # jak dlouhé okruhy hledáme
ODSTUP = 0.36                # tolik místa potřebuje chodec na každou stranu, kolem lampy na úzkém chodníku víc není
U_PREKAZKY = 0.27            # blíž už se počítá, že trasa vede přes překážku
OD_KOLEJE = 1.75             # sem od osy koleje smí člověk jen na přechodu: skříň tramvaje má od osy 1,24 m a v oblouku vybočuje
POHODLI = 1.5
CHODI_SE = ("chodnik", "chodnik_centrum", "namesti", "cesta_asfalt", "cesta_dlazba", "mlat")
KRAJNICE = ("trava", "dvur", "sterk")      # kde u vedlejší ulice chodník v datech chybí, jde se podél ní
NEJVYSSI_SCHOD = 0.35        # okruh, na kterém by po zakulacení byl vyšší schod na metr chůze, se nepoužije
NEJKRATSI_ZASTAVKA = 6     # kdo přejde silnici a vrací se stejným přechodem, projde se za ní aspoň tolik kroků
Z_CTVERCE = ("zem", "zdi", "ve_zdi")
MIMO_CHODNIK = 2.2           # o kolik delší se zdá cesta po ulici bez provozu


def _schudne(z, krok):
    """Obrubník ano, vysoký schod ani prudký svah ne. `z`: výšky po cestách v řádcích, `krok`: vzdálenost bodů."""
    ok = np.ones(len(z), bool)
    for k in (1, 2, 4):
        ok &= (np.abs(z[:, k:] - z[:, :-k]) < 0.17 + 0.12 * k * krok).all(1)
    return ok


class Chodci:
    """`trasy`: uzavřené okruhy (body, přechod v každém bodě nebo -1, o kolik se tam dá uhnout stranou).

    `ctverec` je cela_mapa.Ctverec, `ulice` a `doprava` jsou z cela_mapa.Mapa.vyrez.
    """

    def __init__(self, ctverec, ulice, doprava):
        self.pilot, self.zem, self.doprava = ctverec.pilot, ctverec.zem, doprava
        self.pul = self.pilot.velikost_m / 2
        self.zdi, self.ve_zdi = ctverec.zdi, ctverec.ve_zdi
        self._volna_plocha(ctverec.povrch, ulice, ctverec.ve_zdi)
        self._rozhod_body()
        self._sit()

    def __getstate__(self):
        return {k: v for k, v in self.__dict__.items() if k not in Z_CTVERCE}        # to samé je už uložené u čtverce

    def pripoj(self, ctverec):
        for k in Z_CTVERCE:
            setattr(self, k, getattr(ctverec, k))
        return self

    def prechody_navic(self):
        """Místa pro přecházení, která ve čtverci chybí, aby na sebe chodníky navazovaly."""
        znamych = len(self.doprava.prechody)
        for obchazka in (None, 150.0):                                # nejdřív spojí oddělené chodníky, pak zkrátí dlouhé obcházení
            self._doplnkove_prechody(obchazka)
            self._sit()
        return [p for p in self.doprava.prechody[znamych:] if self.pilot.v_jadru(*p["stred"])]

    def okruhy(self, prechody):
        """Najde okruhy, které ve čtverci začínají. `prechody`: všechny v okně, i doplněné."""
        self.doprava.prechody = prechody
        self._sit()
        self._okruhy()

    # ------------------------------------------------------------ kde se dá jít

    def _volna_plocha(self, povrch, ulice, ve_zdi):
        d = povrch.podle_druhu
        chodnik = ulice._rastr([d[k] for k in CHODI_SE if k in d])
        bez_provozu = ulice._rastr([d[k] for k in ("vozovka_kostky", "vozovka") if k in d])
        jezdi_se = ulice._rastr([LineString(p["body"][:, :2]).buffer(1.9) for p in self.doprava.useky])
        u_ulice = ulice._rastr([shapely.union_all([LineString(p["body"][:, :2]).buffer(7) for p in self.doprava.useky if not p["hlavni"]]).intersection(ulice.vozovky.buffer(2.6))])
        krajnice = ulice._rastr([d[k] for k in KRAJNICE if k in d]) & u_ulice
        self.koleje = [LineString(np.column_stack(self.pilot.mistni(*shapely.get_coordinates(k["geometrie"]).T))) for k in koleje.v_okne(self.pilot)]
        # I v ulici bez aut, po které jezdí jen tramvaj, se chodí vedle kolejí.
        na_kolejich = ulice._rastr([d[k] for k in ("tramvaj", "kolejiste", "voda") if k in d] + [k.buffer(OD_KOLEJE) for k in self.koleje])
        # Sloup je užší než políčko. Kruh musí zakrýt střed aspoň jednoho, jinak by v mapě překážek chyběl.
        sloup = POLICKO * 0.72
        kusy = [(m, Point(k[:2]) if m != "pristresek" else obrys(k[0], k[1], k[3], *PRISTRESEK)) for m, k in ((m, k) for m, v in ulice.kusy.items() for k in v) if not m.startswith(("auto", "lampa_nastenna", "lampa_stropni"))]
        sloupky = [Point(s["misto"] + n) for s in ulice.sloupky for n in s["nohy"]] + [Point(s["misto"]) for s in ulice.semafory]
        stoji = [b.buffer(sloup if m in SLOUPY else 0.15 if m == "pristresek" else 0.95 if m == "lavicka" else 0.3) for m, b in kusy] + [b.buffer(sloup) for b in sloupky]
        kmeny = [s.buffer(0.35) for s in ulice.stromy]
        self.v_ceste = shapely.STRtree(ulice.stromy + [b for m, b in kusy if m != "lavicka"] + sloupky)
        self.stoji = ulice.obrysy
        prekazky = ulice._rastr(stoji + kmeny + [o.buffer(0.15) for o in ulice.obrysy] + ulice.podjezdy + [g for _, g in ulice.desky])
        steny = ulice.zakaz & ~ulice._rastr([ulice.vozovky.buffer(0.36)]) | ve_zdi   # domy, zdi a voda; na vozovce jen zdi, které na ní opravdu stojí
        volno = (chodnik | bez_provozu | krajnice) & ~jezdi_se & ~na_kolejich & ~prekazky & ~steny
        volno[:4] = volno[-4:] = volno[:, :4] = volno[:, -4:] = False
        self.volno, self.chodnik = volno, chodnik
        self.dalka = distance_transform_edt(volno).astype(np.float32) * POLICKO

    def _misto(self, b):
        """Kolik volného místa je kolem bodů."""
        b = np.asarray(b, float)
        return map_coordinates(self.dalka, [(b[..., 1].ravel() + self.pul) / POLICKO - 0.5, (b[..., 0].ravel() + self.pul) / POLICKO - 0.5], order=1, mode="constant").reshape(b.shape[:-1])

    def _na_chodniku(self, b):
        r, s = (np.clip(((b[..., i] + self.pul) / POLICKO).astype(int), 0, self.chodnik.shape[0] - 1) for i in (1, 0))
        return self.chodnik[r, s]

    # ------------------------------------------------------------ síť bodů

    def _rozhod_body(self):
        r = np.random.default_rng(5)
        n = int(2 * self.pul / 2.4)
        b = (np.stack(np.meshgrid(np.arange(n), np.arange(n)), -1).reshape(-1, 2) + r.uniform(0.1, 0.9, (n * n, 2))) * 2.4 - self.pul
        # Body se stáhnou doprostřed chodníku, ať lidé nechodí po hraně.
        gy, gx = np.gradient(self.dalka)
        b = b[self._misto(b) > 0.12]
        for _ in range(8):
            i = [(b[:, 1] + self.pul) / POLICKO - 0.5, (b[:, 0] + self.pul) / POLICKO - 0.5]
            v = np.column_stack([map_coordinates(g, i, order=1) for g in (gx, gy)]) / POLICKO
            b = b + v * np.clip(POHODLI - self._misto(b), 0, 0.3)[:, None]
        self.volne = b[self._misto(b) > ODSTUP]

    def _brehy(self, stred, podel, sirky):
        """Kde se dá na jedné a na druhé straně přechodu stát, aby cestou od vozovky nestál sloup, strom ani zeď."""
        v, strany = _vpravo(podel), []
        for z, sirka in ((1, sirky[0]), (-1, sirky[1])):
            q = stred + v * z * (sirka + np.arange(-0.2, 2.6, 0.15))[:, None]
            r, s = (np.clip(((q[:, i] + self.pul) / POLICKO).astype(int), 0, len(self.ve_zdi) - 1) for i in (1, 0))
            stoji = self.ve_zdi[r, s]
            stoji[self.v_ceste.query(shapely.points(q), predicate="dwithin", distance=0.4)[0]] = True
            volno = ~np.logical_or.accumulate(stoji)
            q, volno = q[6:], volno[6:]
            m = np.where(volno & (np.abs(self.zem.vyska(*q.T) - self.zem.vyska(*(stred + v * z * (sirka - 0.3)))) < 0.28), self._misto(q), 0)
            strany.append(q[m.argmax()] if m.max() > ODSTUP else None)
        return strany

    def _sit(self):
        b = self.volne
        self.prechody = []                                          # (číslo přechodu, bod na jedné a na druhé straně)
        konce = []
        for i, p in enumerate(self.doprava.prechody):
            for posun in (0, 0.7, -0.7, 1.2, -1.2) if p.get("cary", True) else (0,):      # po čarách se dá jít i kousek vedle jejich středu
                strany = self._brehy(p["stred"] + p["podel"] * posun, p["podel"], p["sirky"])
                if all(s is not None for s in strany):
                    break
            if all(s is not None for s in strany):
                self.prechody.append((i, len(b) + len(konce), len(b) + len(konce) + 1))
                konce += strany
        self.body = np.vstack([b, np.array(konce).reshape(-1, 2)])
        dvojice = cKDTree(self.body).query_pairs(5.6, output_type="ndarray")
        a, c = self.body[dvojice[:, 0]], self.body[dvojice[:, 1]]
        t = np.linspace(0, 1, 24)[None, :, None]
        podel = a[:, None] * (1 - t) + c[:, None] * t
        misto = self._misto(podel)
        ok = misto.min(1) > ODSTUP - 0.04
        dvojice, podel, misto = dvojice[ok], podel[ok], misto[ok]
        z = self.zem.vyska(*podel.reshape(-1, 2).T).reshape(podel.shape[:2])
        delka = np.hypot(*(podel[:, -1] - podel[:, 0]).T)
        ok = _schudne(z, delka[:, None] / 23)
        dvojice, podel, misto, delka = dvojice[ok], podel[ok], misto[ok], delka[ok]
        tesno = np.clip(1 - misto.min(1) / POHODLI, 0, 1)
        cena = delka * (1 + 0.7 * tesno + (MIMO_CHODNIK - 1) * (1 - self._na_chodniku(podel).mean(1)))
        pres = np.array([(x, y) for _, x, y in self.prechody], int).reshape(-1, 2)
        sirka = np.hypot(*(self.body[pres[:, 0]] - self.body[pres[:, 1]]).T)
        i, j = np.concatenate([dvojice, pres]).T
        w = np.concatenate([cena, sirka * 1.3 + 4])
        n = len(self.body)
        self.graf = coo_matrix((np.concatenate([w, w]), (np.concatenate([i, j]), np.concatenate([j, i]))), (n, n)).tocsr()
        self.pres = {frozenset((x, y)): k for k, x, y in self.prechody}
        _, self.skupina = connected_components(self.graf, directed=False)

    def _doplnkove_prechody(self, obchazka):
        """Místa bez čar, kudy se přechází vedlejší ulice. V datech nejsou, bez nich by ale chodníky na sebe nenavazovaly."""
        strom, velikost = cKDTree(self.body), np.bincount(self.skupina)
        mista = []
        for p in self.doprava.useky:
            if p["spojka"] or p["delka"] < 18:
                continue
            for i in range(6, len(p["body"]) - 6, 3):
                if np.abs(p["body"][i, :2]).max() < self.pul - 14:
                    mista.append((p["body"][i, :2], p["body"][i + 1, :2] - p["body"][i - 1, :2], p["hlavni"]))
        if not mista:
            return
        b, v = np.array([x[0] for x in mista]), np.array([x[1] for x in mista])
        v /= np.hypot(*v.T)[:, None]
        sirky = self.doprava.sirky(b, v)
        stoji = shapely.STRtree([o.buffer(0.7) for o in self.stoji])
        rizene = shapely.STRtree([LineString(self.doprava.useky[i]["body"][:, :2]) for k in self.doprava.krizovatky for i in k["spojky"]])
        kandidati = []
        for (stred, _, hlavni), podel, w in zip(mista, v, sirky):
            if w.sum() > (9.0 if hlavni else 11.0) or w.min() < 0.8 or w.max() > 9:
                continue
            strany = self._brehy(stred, podel, w)
            if any(s is None for s in strany) or len(stoji.query(LineString(strany), predicate="intersects")):
                continue
            if len(rizene.query(LineString(strany), predicate="intersects")):      # křižovatkou se semafory se chodí jen na zelenou
                continue
            d, k = strom.query(np.array(strany))
            if d.max() < 3 and velikost[self.skupina[k]].min() >= 18:
                kandidati.append((w.sum() + 5 * hlavni, stred, podel, w, k))
        kandidati.sort(key=lambda x: x[0])
        skupina = {int(i): int(i) for i in np.unique(self.skupina)}

        def koren(i):
            while skupina[i] != i:
                i = skupina[i]
            return i

        for _, stred, podel, w, k in kandidati:
            if min((np.hypot(*(stred - p["stred"])) for p in self.doprava.prechody), default=99) < (24 if obchazka is None else 36):
                continue
            x, y = (koren(int(self.skupina[i])) for i in k)
            if obchazka is None:
                if x == y:
                    continue
                skupina[x] = y
            elif np.isfinite(dijkstra(self.graf, directed=False, indices=int(k[0]), limit=obchazka)[k[1]]):
                continue
            self.doprava.prechody.append(dict(stred=stred, podel=podel, sirky=w.tolist(), cary=False))

    # ------------------------------------------------------------ okruhy

    def _okruhy(self):
        r = np.random.default_rng(11)
        velikost = np.bincount(self.skupina)
        dost = np.nonzero((velikost[self.skupina] > 60) & self.pilot.v_jadru(*self.body.T))[0]
        self.trasy, self.proslapano = [], 1.0
        if not len(dost):
            return
        strom = cKDTree(self.body[dost])
        proslapano = np.zeros(len(dost))                              # ať se dostane na všechny chodníky
        start = np.array([self.pilot.start_x, self.pilot.start_y])
        natesno = np.array([len(x) for x in strom.query_ball_point(self.body[dost], 8.0)])      # na náměstí je bodů mnohem víc než na chodníku
        blizko_centra = np.exp(-np.hypot(*(self.body[dost] - start).T) / 260)
        radky = np.repeat(np.arange(len(self.body)), np.diff(self.graf.indptr))
        self._pres_semafory(r)
        self.chodniku = float((1 / natesno).sum())                    # kolik je kudy chodit
        okruhu = int(np.ceil((OKRUHU if tuple(self.pilot.kde) == (0, 0) else OKRUHU_JINDE) * min(self.chodniku / CHODNIKU, 1)))
        cil_okruhu = okruhu + len(self.trasy)
        for _ in range(okruhu * 4):
            if len(self.trasy) >= cil_okruhu:
                break
            vaha = (0.35 + blizko_centra) / (1 + proslapano) ** 3 / natesno
            a = int(r.choice(dost, p=vaha / vaha.sum()))
            d, zpet = dijkstra(self.graf, directed=False, indices=a, return_predecessors=True, limit=DELKA[1] / 2)
            cile = dost[np.isfinite(d[dost]) & (d[dost] > DELKA[0] / 2.5)]
            t = None
            if len(cile) >= 5:
                tam = self._cesta(zpet, a, int(r.choice(cile)))
                blizko = cKDTree(self.body[tam]).query(self.body)[0] < 7      # zpátky pokud možno jinudy
                g = self.graf.copy()
                g.data = g.data * np.where(blizko[radky] & blizko[g.indices], 8.0, 1.0)
                _, zpet = dijkstra(g, directed=False, indices=tam[-1], return_predecessors=True)
                t = self._hladka(self._dokola(tam, self._cesta(zpet, tam[-1], a)))
            if t is None or self._schod(t) > NEJVYSSI_SCHOD:
                proslapano[strom.query_ball_point(self.body[a], 6)] += 0.5
                continue
            self.trasy.append(t)
            blizke = strom.query_ball_point(t[0][::3, :2], 2.5)
            proslapano[np.unique(np.concatenate([np.asarray(x, int) for x in blizke]))] += 1
        self.proslapano = float((proslapano >= 1).mean())

    def _pres_semafory(self, r):
        """Okruhy přes přechody se semafory. Řízené křižovatky jsou na kraji mapy a náhodou by na ně skoro žádný okruh nevyšel."""
        radky = np.repeat(np.arange(len(self.body)), np.diff(self.graf.indptr))
        for k, x, y in self.prechody:
            if "semafor" not in self.doprava.prechody[k] or not self.pilot.v_jadru(*self.doprava.prechody[k]["stred"]):
                continue
            g = self.graf.copy()                                      # síť bez tohohle přechodu
            g.data = np.where((radky == x) & (g.indices == y) | (radky == y) & (g.indices == x), 1e7, g.data)

            def prochazka(odkud, kam):
                """Cesta z `odkud` někam na procházku a pokud možno jinudy zpátky do `kam`. Na konci slepého chodníku se člověk otočí."""
                d, zpet = dijkstra(g, directed=False, indices=odkud, return_predecessors=True, limit=DELKA[1] / 2)
                cile = np.nonzero(np.isfinite(d) & (d > min(OD_SEMAFORU, 0.6 * d[np.isfinite(d)].max())) & (d > 12))[0]
                if len(cile) < 2:
                    return []
                tam = self._cesta(zpet, odkud, int(r.choice(cile)))
                blizko = cKDTree(self.body[tam]).query(self.body)[0] < 7
                h = g.copy()
                h.data = h.data * np.where(blizko[radky] & blizko[h.indices], 8.0, 1.0)
                d, zpet = dijkstra(h, directed=False, indices=tam[-1], return_predecessors=True, limit=1e6)
                return tam + self._cesta(zpet, tam[-1], kam)[1:] if np.isfinite(d[kam]) else []

            hotovo = 0
            for pokus in range(40):
                if hotovo == OKRUHU_NA_SEMAFOR:
                    break
                a, b = (x, y) if pokus % 2 else (y, x)
                cesta = prochazka(b, a)                               # přes přechod a na druhé straně jinudy zpátky
                if cesta:
                    cesta = [a] + cesta[:-1]
                else:                                                 # jinudy to nejde: projde se po obou stranách a přejde tam i zpátky
                    tady, tam = prochazka(a, a), prochazka(b, b)
                    if not tady or not tam:
                        continue
                    cesta = tady + tam
                t = self._hladka(cesta, True)
                if t is not None and (t[1] == k).any() and len(t[0]) * KROK < 2 * DELKA[1] and self._schod(t) < NEJVYSSI_SCHOD:
                    self.trasy.append(t)
                    hotovo += 1

    def _dokola(self, tam, zpatky):
        """Z cesty tam a zpátky nechá jen okruh: společný začátek i konec odřízne."""
        for _ in range(2):
            if len(tam) < 3 or len(zpatky) < 3:
                return []
            daleko = np.nonzero(cKDTree(self.body[zpatky]).query(self.body[tam])[0] > 4.5)[0]
            if not len(daleko):
                return []
            i = max(daleko[0] - 1, 0)
            sousede = {tam[i], *self.graf.indices[self.graf.indptr[tam[i]]:self.graf.indptr[tam[i] + 1]].tolist()}
            j = next((j for j, x in enumerate(zpatky) if x in sousede), None)      # kde se cesta zpátky poprvé vrátí k místu, kde se rozešly
            if j is None:
                return []
            tam, zpatky = zpatky[:j + 1], tam[i:]                                   # a totéž z druhého konce
        return tam + [x for x in zpatky if x not in (tam[0], tam[-1])]

    @staticmethod
    def _cesta(zpet, a, b):
        c = [b]
        while c[-1] != a:
            c.append(int(zpet[c[-1]]))
            if c[-1] < 0:
                return []
        return c[::-1]

    def _hladka(self, cesta, i_zpatky=False):
        """Uzavřený okruh z bodů sítě: narovnaný a zakulacený. Tam a zpátky po stejné cestě vede, jen když je `i_zpatky`."""
        zmena = True
        while zmena and len(cesta) > 6:                              # otočky na místě se vynechají
            zmena = False
            for i in range(len(cesta)):
                if cesta[i] == cesta[(i + 2) % len(cesta)] and not i_zpatky or cesta[i] == cesta[(i + 1) % len(cesta)]:
                    cesta = [x for k, x in enumerate(cesta) if k != (i + 1) % len(cesta)]
                    zmena = True
                    break
        if len(cesta) < 12:
            return None
        n, kusy = len(cesta), []
        hrany = [self.pres.get(frozenset((cesta[i], cesta[(i + 1) % n])), -1) for i in range(n)]
        if max(hrany) >= 0:                                          # ať okruh začíná hned za přechodem
            k = next(i for i in range(n) if hrany[i] >= 0) + 1
            cesta, hrany = [cesta[(i + k) % n] for i in range(n)], [hrany[(i + k) % n] for i in range(n)]
        i = 0
        while i < n:                                                  # úseky po chodníku a mezi nimi přechody
            j = i
            while j < n and hrany[j] < 0:
                j += 1
            usek = [cesta[k % n] for k in range(i, j + 1)]
            otocky = [k for k in range(1, len(usek) - 1) if usek[k - 1] == usek[k + 1]]      # na konec slepého chodníku se opravdu dojde
            for od, do in zip([0] + otocky, otocky + [len(usek) - 1]):
                if do > od:
                    kusy.append((self._narovnej(self.body[usek[od:do + 1]]), -1))
            if j < n:
                kusy.append((self.body[[cesta[j], cesta[(j + 1) % n]]], hrany[j]))
            i = j + 1
        casti, znacky = [], []
        for b, prechod in kusy:
            c = _prevzorkuj(b, KROK / 2)
            if prechod < 0:
                for sigma in (2.2, 1.2, 0.6):                         # zakulatit, jen dokud to nevede přes schod
                    h = _vyhlad(c, sigma)
                    h = np.where((self._misto(h) > ODSTUP - 0.06)[:, None], h, c)
                    if self._da_se(h) and self._mezi(h) > min(self._mezi(c), ODSTUP) - 0.06:
                        c = h
                        break
            casti.append(c[:-1])
            znacky.append(np.full(len(c) - 1, prechod))
        b, z = np.vstack(casti), np.concatenate(znacky)
        if len(b) * KROK / 2 < DELKA[0] * 0.6:                       # po narovnání z okruhu skoro nic nezbylo
            return None
        if len(kusy) == 1:                                            # bez přechodu: zakulatit i místo, kde se okruh uzavírá
            pas = np.vstack([b[-12:], b, b[:12]])
            pas = _vyhlad(pas, 2.2)[12:-12]
            pas = np.where((self._misto(pas) > ODSTUP - 0.06)[:, None], pas, b)
            if self._da_se(pas) and self._mezi(pas) > min(self._mezi(b), ODSTUP) - 0.06:
                b = pas
        s = _delky(np.vstack([b, b[:1]]))
        m = int(round(s[-1] / KROK))
        if m < DELKA[0] * 0.6:
            return None
        q = np.arange(m) * s[-1] / m
        uzavreny = np.vstack([b, b[:1]])
        c = np.column_stack([np.interp(q, s, uzavreny[:, i]) for i in (0, 1)])
        if len(self.v_ceste.query(shapely.points(c), predicate="dwithin", distance=0.25)[0]):
            return None                                               # mapa překážek je po 25 cm, tenký sloupek by člověk po zakulacení mohl zavadit
        k = np.clip(np.searchsorted(s, q, side="right") - 1, 0, len(z) - 1)
        prechod = z[k]
        volno = self._misto(c) >= U_PREKAZKY
        for i in np.unique(prechod[prechod >= 0]):                    # přechod platí jen na vozovce a tam, kde by čekající stál ještě v cestě autům, ne na chodníku před ní
            p = self.doprava.prechody[i]
            stranou = (c - p["stred"]) @ _vpravo(p["podel"])
            prechod[(prechod == i) & volno & ((stranou > p["sirky"][0] + 0.2) | (stranou < -p["sirky"][1] - 0.2))] = -1
        if self._hned_zpatky(prechod):
            return None
        stranou = np.clip(self._misto(c) - 0.3, 0, 0.9)                # o kolik se dá uhnout z trasy a do ničeho nenarazit
        stranou[prechod >= 0] = 0.9
        stranou = np.minimum(stranou, self._rovne_vedle(c))
        stranou = gaussian_filter1d(minimum_filter1d(stranou, 5, mode="wrap"), 1.0, mode="wrap")
        return np.column_stack([c, self.zem.vyska(*c.T)]), prechod, stranou

    @staticmethod
    def _hned_zpatky(prechod):
        """Vrací se okruh na přechod, sotva z něj sešel? Chodec by se na kraji vozovky otočil a na semaforu šel zpátky na červenou."""
        n, na = len(prechod), np.nonzero(prechod >= 0)[0]
        kroku = (np.roll(na, -1) - na - 1) % n
        return bool(((kroku > 0) & (kroku < NEJKRATSI_ZASTAVKA) & (prechod[np.roll(na, -1)] == prechod[na])).any())

    def _rovne_vedle(self, c):
        """Jak daleko vedle trasy je zem ještě stejně vysoko. Chodec jde ve výšce trasy, nad svahem by se vedle ní vznášel."""
        v = np.roll(c, -1, 0) - np.roll(c, 1, 0)
        v = _vpravo(v / np.maximum(np.hypot(*v.T), 1e-6)[:, None])
        z, ven, rovne = self.zem.vyska(*c.T), np.zeros(len(c)), np.ones(len(c), bool)
        for o in (0.15, 0.3, 0.45, 0.6, 0.75, 0.9):
            for strana in (1, -1):
                rovne &= np.abs(self.zem.vyska(*(c + v * o * strana).T) - z) < 0.18
            ven[rovne] = o
        return ven

    def _mezi(self, b):
        """Nejmenší volné místo na půli cesty mezi sousedními body: zakulacená cesta nesmí sloup obejít každým krokem z jiné strany."""
        return float(self._misto((b[1:] + b[:-1]) / 2).min())

    def _da_se(self, b):
        return bool(_schudne(self.zem.vyska(*b.T)[None], np.hypot(*np.diff(b, axis=0).T).mean())[0])

    def _narovnej(self, b):
        """Vynechá body, bez kterých cesta vede rovně a je kolem ní dost místa."""
        nove, i = [b[0]], 0
        while i < len(b) - 1:
            j = min(i + 9, len(b) - 1)
            while j > i + 1:
                if np.hypot(*(b[j] - b[i])) < 0.5 * np.hypot(*np.diff(b[i:j + 1], axis=0).T).sum():      # okolo a zpátky: zkratkou by z procházky nic nezbylo
                    j -= 1
                    continue
                t = np.linspace(0, 1, max(40, int(np.hypot(*(b[j] - b[i])) / 0.15)))[:, None]      # dost hustě, ať mezi body nezapadne sloup
                primo = b[i] * (1 - t) + b[j] * t
                meze = min(self._misto(b[i:j + 1]).min(), 1.1)
                if self._misto(primo).min() >= max(meze - 0.1, ODSTUP - 0.04) and self._na_chodniku(primo).mean() >= self._na_chodniku(b[i:j + 1]).mean() - 0.05 \
                        and self._da_se(primo):
                    break
                j -= 1
            nove.append(b[j])
            i = j
        return np.array(nove)

    @staticmethod
    def _schod(t):
        """Největší výškový rozdíl dvou sousedních bodů trasy mimo přechody."""
        return float(np.abs(np.diff(np.append(t[0][:, 2], t[0][0, 2])))[t[1] < 0].max())

    # ------------------------------------------------------------ kontrola

    def ven(self):
        """Okruhy v souřadnicích celé mapy a s čísly přechodů, která v ní platí."""
        cisla = np.array([p["cislo"] for p in self.doprava.prechody] + [-1])
        return [(b + [*self.pilot.posun, 0], cisla[p], s) for b, p, s in self.trasy]

    def zkontroluj(self):
        if not self.trasy:
            return []
        b = np.concatenate([t[0] for t in self.trasy])
        p = np.concatenate([t[1] for t in self.trasy])
        mimo = (p < 0) & (self._misto(b[:, :2]) < U_PREKAZKY)
        schod = max(self._schod(t) for t in self.trasy)
        krok = max(float(np.hypot(*np.diff(np.vstack([t[0], t[0][:1]])[:, :2], axis=0).T).max()) for t in self.trasy)
        stoji = self.v_ceste.query(shapely.points(b[:, :2]), predicate="dwithin", distance=0.25)
        return [
            ("Trasy chodců přes stromy a sloupy", len(np.unique(stoji[1])), "kusů", 0, "Stromů, lamp, značek a košů, kterými by člověk na své trase prošel."),
            ("Trasy chodců skrz zdi", self._skrz_zdi(), "kusů", 0, "Tras, na kterých by člověk prošel stěnou domu nebo zdí. Nejčastěji v průjezdu domem, který model města nemá otevřený."),
            ("Trasy chodců po kolejích", self._po_kolejich(b, p), "m", 0, "Kolik metrů tras vede mimo přechod tak blízko koleje, že by člověka srazila tramvaj."),
            ("Trasy chodců mimo chodník", float(mimo.mean() * 100), "%", 0.5, "Podíl tras, které vedou přes překážku, dům nebo vozovku mimo místo pro přecházení."),
            ("Schody na trasách chodců", schod * 100, "cm", 40, "Největší výškový rozdíl na metr chůze."),
            ("Mezery na trasách chodců", krok, "m", 1.6, "Největší vzdálenost dvou bodů trasy, které mají být po metru."),
        ]

    def _po_kolejich(self, b, prechod):
        if not self.koleje:
            return 0
        blizko = shapely.STRtree(self.koleje).query(shapely.points(b[:, :2]), predicate="dwithin", distance=1.24 + 0.2)[0]
        return int((prechod[np.unique(blizko)] < 0).sum())

    def _skrz_zdi(self):
        if not len(self.zdi):
            return 0
        strom, kolik = cKDTree(self.zdi[:, :2]), 0
        for b, _, _ in self.trasy:
            b = np.vstack([b, b[:1]])
            t = np.arange(0, len(b) - 1, 0.2)
            q = np.column_stack([np.interp(t, np.arange(len(b)), x) for x in b.T])
            kolik += any(len(i) and ((self.zdi[i, 2] < z + 1.5) & (self.zdi[i, 3] > z + 0.45)).any() for i, z in zip(strom.query_ball_point(q[:, :2], 0.14), q[:, 2]))
        return kolik

    def pocty(self):
        return dict(okruhu_pro_chodce=len(self.trasy), okruhy_km=round(sum(len(t[0]) for t in self.trasy) * KROK / 1000, 1),
                    pouzitych_prechodu=len({int(i) for t in self.trasy for i in t[1] if i >= 0}))
