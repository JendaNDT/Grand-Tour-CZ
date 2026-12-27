"""Skládání mapy ze čtverců, aby na sebe navazovaly.

1. `prvni`: každý čtverec se spočítá sám v okně s přesahem OKRAJ_M: srovnaný terén, voda a co kde leží. Z toho, co leží uvnitř čtverce,
   vznikne `styk.pkl` pro sousedy.
2. `sjednot`: povrchy, které hranice čtverců rozdělila na dva kusy, dostanou společnou barvu a natočení dlažby.
3. `slozeny`: okno s menším přesahem OKRAJ_2, ve kterém terén přechází plynule z jednoho čtverce do druhého a povrchy za hranicí jsou ty,
   které má soused. Zem, obrubníky, čáry i vybavení proto na hranici vyjdou v obou čtvercích stejně.
Rozpracované soubory jsou v data/mezi/<čtverec>.
"""
import pickle
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import MultiPolygon, Polygon, box
from shapely.ops import unary_union

from . import budovy as B, hladina, nastaveni as N, obnova, osy, povrchy, prechod, silnice, technicka_mapa, teren as T, tunely, vozovky
from .povrchy import POVRCHY, _jen_plochy, _na_siti, _plochy

OKRAJ_2 = 60                 # přesah druhé části (metry): obrubníky, lampy a stromy dál než sem nevidí
PRECHOD = 20                 # na tolika metrech na obě strany hranice přejde terén jednoho čtverce do druhého
VELKE = 1 << 20              # pole od téhle velikosti (bajty) se u rozpracovaných čtverců čtou z disku
OKOLI = [(s, r) for s in (-1, 0, 1) for r in (-1, 0, 1)]


def _uloz(cesta, co):
    cesta.parent.mkdir(parents=True, exist_ok=True)
    cesta.write_bytes(pickle.dumps(co, protocol=5))


def nacti(s, r, co):
    """Rozpracovaný soubor čtverce, vždycky nově načtený, aby se do něj dalo zapisovat."""
    return pickle.loads((N.MEZI / N.jmeno(s, r) / f"{co}.pkl").read_bytes())


class _SVelkymi(pickle.Pickler):
    """Velká pole čísel ukládá vedle, každé do vlastního souboru."""

    def __init__(self, slozka, kam):
        super().__init__(kam, protocol=5)
        self.slozka, self.cisla, self.drzim = slozka, {}, []

    def persistent_id(self, o):
        if type(o) is not np.ndarray or o.dtype.hasobject or o.nbytes < VELKE:
            return None
        if id(o) not in self.cisla:
            self.cisla[id(o)] = len(self.cisla)
            self.drzim.append(o)                                 # ať stejné id mezitím nedostane jiné pole
            np.save(self.slozka / f"{self.cisla[id(o)]}.npy", o)
        return self.cisla[id(o)]


class _ZVelkych(pickle.Unpickler):
    def __init__(self, slozka, odkud):
        super().__init__(odkud)
        self.slozka, self.pole = slozka, {}

    def persistent_load(self, cislo):
        if cislo not in self.pole:
            self.pole[cislo] = np.load(self.slozka / f"{cislo}.npy", mmap_mode="r")
        return self.pole[cislo]


def uloz_velke(slozka, co):
    """Uloží objekt tak, aby se jeho velká pole po načtení četla z disku, až když jsou potřeba. Celé město by se do paměti nevešlo."""
    slozka.mkdir(parents=True, exist_ok=True)
    for f in slozka.iterdir():
        f.unlink()
    with open(slozka / "vse.pkl", "wb") as f:
        _SVelkymi(slozka, f).dump(co)


def nacti_velke(slozka):
    with open(slozka / "vse.pkl", "rb") as f:
        return _ZVelkych(slozka, f).load()


def jadro():
    pul = N.CTVEREC_M / 2
    return box(-pul, -pul, pul, pul)


# ---------------------------------------------------------------- 1. čtverec sám

def prvni(s, r):
    """První část přípravy čtverce: domy, silnice, srovnaný terén a co kde leží."""
    p = N.ctverec(s, r, N.OKRAJ_M)
    p.mezi.mkdir(parents=True, exist_ok=True)
    linie, plochy = osy.nacti(p), silnice.nacti_plochy(p)
    budovy, ostatni = B.nacti_budovy(p), B.nacti_mosty_a_zdi(p, linie)
    ostatni += vozovky.zaplaty(linie, ostatni)
    mapa = technicka_mapa.nacti(p)
    puvodni = vozovky.doplnky(p, obnova.teren(p, budovy, ostatni, linie, plochy, mapa), linie, ostatni)
    linie = [dict(l) for l in linie]
    vozovky.chybejici_mosty(p, puvodni, linie, ostatni, mapa, box(*np.array([-1, -1, 1, 1]) * N.CTVEREC_M / 2 + np.tile(N.nacti().stred, 2)))
    teren, mosty = vozovky.srovnej(p, puvodni, tunely.bez_tunelu(p, linie), ostatni)
    if (s, r) != (0, 0):
        vozovky.prechodove_desky(p, teren, linie, ostatni, mosty)
    s_kopci = teren
    teren, voda, rovna_voda = hladina.srovnej(p, teren, plochy, linie, mosty)
    hladina.protahni_pilire(p, ostatni, s_kopci, voda)
    teren = tunely.prokop(p, teren, ostatni)
    if (s, r) != (0, 0):
        ostatni = B.bez_povlaku(p, teren, ostatni, {id(o) for m in mosty for o in m.objekty})
    foto = T.uloz_ortofoto(p, p.mezi / "ortofoto.jpg")
    spocitej = lambda m: povrchy.urci(p, teren, budovy, linie, plochy, mosty, foto, silnice.nacti_namesti(p), rovna_voda, m, m and osy.s_ulici(p))              # noqa: E731
    if (s, r) == (0, 0):                                                      # centrum zůstává podle dosavadních pravidel, jen u kraje navazuje na sousedy
        with ProcessPoolExecutor(1) as vedle:
            podle_mapy = vedle.submit(povrchy.urci, p, teren, budovy, linie, plochy, mosty, foto, silnice.nacti_namesti(p), rovna_voda, mapa, osy.s_ulici(p))
            povrch = spocitej(None)
            povrch, prechod_centra = prechod.prolni(p, povrch, podle_mapy.result(), _orez, _stred_rady)
        _uloz(p.mezi / "prechod.pkl", prechod_centra)
    else:
        povrch = spocitej(mapa)
    if not povrch.podle_druhu["vozovka"].is_empty:
        teren = vozovky.dorovnej(p, teren, povrch.podle_druhu["vozovka"], [o["cara"] for o in povrch.osy], mosty, *((0.5, 0.0) if (s, r) == (0, 0) else (1.5, 1.2)))      # skutečná vozovka bývá širší než pás srovnaný podél osy
        if (s, r) != (0, 0):                                                  # skutečné kraje vozovek pod mosty známe jen z technické mapy
            teren = vozovky.dorovnej_u_mostu(p, teren, povrch.podle_druhu["vozovka"], [(o["cislo_cary"], o["cara"]) for o in povrch.osy], mosty, [(l["cislo_cary"], l["geometrie"]) for l in linie if l["druh"] == "tramvaj"])
            teren = vozovky.drz_stopu(p, teren, linie, mosty, i_pod_mosty=(s, r) != (0, 0))
            teren = vozovky.rozloz_stoupani(p, teren, povrch.podle_druhu["vozovka"], shapely.union_all([povrch.podle_druhu[d] for d in ("dvur", "parkoviste") if d in povrch.podle_druhu]), mosty)
    if not np.isfinite(teren).all():
        raise ValueError(f"{p.nazev}: v terénu je {(~np.isfinite(teren)).sum()} neplatných výšek, ve hře by byly díry")
    _uloz(p.mezi / "prvni.pkl", dict(teren=teren, linie=linie, plochy=plochy, budovy=budovy, ostatni=ostatni, mosty=mosty, povrch=povrch))
    _uloz(p.mezi / "styk.pkl", _styk(p, teren, povrch))


def _orez(kusy, kam):
    """Kusy povrchů oříznuté na plochu `kam`, jejíž hrany leží na síti."""
    ven = []
    for d, g, barva, uhel in kusy:
        if kam.contains(g):
            ven.append((d, g, barva, uhel))
        elif g.intersects(kam):
            ven += [(d, c, barva, uhel) for c in _plochy(_na_siti(shapely.intersection, g, kam), 1e-5)]
    return ven


def _stred_rady(rada):
    return np.mean([q[0] for q in rada.stani], 0) if rada.stani else np.array(rada.cary[0].centroid.coords[0])


def _styk(p, teren, povrch):
    """Co z čtverce potřebují vědět sousedé: jen to, co leží uvnitř něj. `za_hranou` je pro kontrolu švů: co by podle něj leželo na prvním metru u souseda."""
    j = jadro()
    uvnitr = lambda b: bool(p.v_jadru(*b))                                                                              # noqa: E731
    return dict(teren=teren, kusy=_orez(povrch.kusy, j), za_hranou=_orez(povrch.kusy, j.buffer(1, join_style="mitre").difference(j)), snizene=[x for x in povrch.snizene if uvnitr(x[:2])],
                parkovani=[x for x in povrch.parkovani if uvnitr(x[0].interpolate(0.5, True).coords[0])],
                rady=[x for x in povrch.rady if uvnitr(_stred_rady(x))],
                prokazana=povrch.prokazana.intersection(j), ve_dvore=povrch.ve_dvore.intersection(j), smer_namesti=povrch.smer_namesti)


# ---------------------------------------------------------------- 2. společné barvy

def sjednot():
    """Plochám, které hranice čtverců jen rozdělila, dá stejnou barvu a natočení dlažby: v centru jeho, jinde průměr podle velikosti."""
    kusy = {k: nacti(*k, "styk")["kusy"] for k in N.ctverce()}
    pul, rodic = N.CTVEREC_M / 2, {}

    def koren(x):
        while rodic.setdefault(x, x) != x:
            x = rodic[x]
        return x

    for (s, r), vlastni in kusy.items():
        for ds, dr, moje, jeho in ((1, 0, ((pul, -pul), (pul, pul)), ((-pul, -pul), (-pul, pul))), (0, 1, ((-pul, -pul), (pul, -pul)), ((-pul, pul), (pul, pul)))):
            if (s + ds, r + dr) not in kusy:
                continue
            strany = []
            for cizi, hrana in ((vlastni, moje), (kusy[s + ds, r + dr], jeho)):
                hrana, osa = shapely.LineString(hrana), ds == 1           # svislá hranice se měří podle y, vodorovná podle x
                i = np.nonzero(shapely.intersects([g for _, g, _, _ in cizi], hrana))[0]
                strany.append([(cizi[n][0], n, q.bounds[osa], q.bounds[2 + osa]) for n in i for q in shapely.get_parts(cizi[n][1].intersection(hrana)) if q.length > 0.05])
            for d, n, od, do in strany[0]:
                for d2, m, od2, do2 in strany[1]:
                    if d == d2 and min(do, do2) - max(od, od2) > 0.05:
                        rodic[koren((s, r, n))] = koren((s + ds, r + dr, m))
    skupiny = {}
    for x in rodic:
        skupiny.setdefault(koren(x), []).append(x)
    nove = {}
    for clenove in skupiny.values():
        if len(clenove) < 2:
            continue
        data = [(x, kusy[x[:2]][x[2]]) for x in clenove]
        hlavni = [q for x, q in data if x[:2] == (0, 0)] or [q for _, q in data]
        vaha = np.array([q[1].area for q in hlavni])
        s_barvou = [q[2] is not None for q in hlavni]
        barva = np.average([q[2] for q, ano in zip(hlavni, s_barvou) if ano], axis=0, weights=vaha[s_barvou]) if vaha[s_barvou].sum() > vaha.sum() / 2 else None
        for x in clenove:
            nove[x] = barva, hlavni[int(vaha.argmax())][3]
    _uloz(N.MEZI / "barvy.pkl", nove)
    return len(nove)


# ---------------------------------------------------------------- 3. okno složené se sousedy

def _posunuta_rada(rada, dx, dy):
    from .parkovani import Rada
    b = lambda q: np.asarray(q, float) + [dx, dy]                                                                       # noqa: E731
    return Rada(rada.kod, rada.zaklad, [affinity.translate(c, dx, dy) for c in rada.cary], [(b(q), v, affinity.translate(g, dx, dy)) for q, v, g in rada.stani],
                [(b(q), v) for q, v in rada.symboly], rada.vyhrazena, rada.podle_snimku)


def _teren(p, tereny):
    """Terén okna: na hranicích čtverců plynulý přechod mezi jejich výškami."""
    m = np.arange(p.velikost_m + 1) - p.velikost_m / 2
    citatel, jmenovatel = np.zeros((len(m),) * 2), np.zeros((len(m),) * 2)
    for (ds, dr), teren in tereny.items():
        x, y = m - ds * N.CTVEREC_M, m + dr * N.CTVEREC_M                         # totéž v místních metrech souseda
        wx, wy = (np.clip((N.CTVEREC_M / 2 + PRECHOD - np.abs(v)) / (2 * PRECHOD), 0, 1) for v in (x, y))
        i, j = np.nonzero(wy)[0], np.nonzero(wx)[0]
        if not len(i) or not len(j):
            continue
        k = (teren.shape[0] - 1) // 2
        w = np.outer(wy[i], wx[j])
        citatel[np.ix_(i, j)] += w * teren[np.ix_((y[i] + k).astype(int), (x[j] + k).astype(int))]
        jmenovatel[np.ix_(i, j)] += w
    vlastni, o = tereny[0, 0], (tereny[0, 0].shape[0] - len(m)) // 2
    vlastni = vlastni[o:o + len(m), o:o + len(m)]
    return np.where(jmenovatel > 0, citatel / np.where(jmenovatel > 0, jmenovatel, 1), vlastni)        # na kraji mapy pokračuje vlastní


def slozeny(s, r):
    """Čtverec v okně s přesahem OKRAJ_2 poskládaný se sousedy: slovník se vším, co potřebuje druhá část přípravy."""
    p, d = N.ctverec(s, r, OKRAJ_2), nacti(s, r, "prvni")
    okno = box(*np.array([-1, -1, 1, 1]) * p.velikost_m / 2)
    vse, barvy = set(N.ctverce()), pickle.loads((N.MEZI / "barvy.pkl").read_bytes())
    styky = {(ds, dr): nacti(s + ds, r + dr, "styk") for ds, dr in OKOLI if (s + ds, r + dr) in vse}
    kusy, snizene, parkovani, rady, prokazana, ve_dvore, zname = [], [], [], [], [], [], []
    for (ds, dr), q in styky.items():
        dx, dy = ds * N.CTVEREC_M, -dr * N.CTVEREC_M
        posun = (lambda g, dx=dx, dy=dy: affinity.translate(g, dx, dy)) if (ds, dr) != (0, 0) else (lambda g: g)
        zname.append(posun(jadro()))
        videt = affinity.translate(okno, -dx, -dy)
        for n, (druh, g, barva, uhel) in enumerate(q["kusy"]):
            if g.intersects(videt):
                kusy.append((druh, posun(g), *barvy.get((s + ds, r + dr, n), (barva, uhel))))
        snizene += [(x + dx, y + dy, m) for x, y, m in q["snizene"]]
        parkovani += [(posun(a), z, k) for a, z, k in q["parkovani"] if a.intersects(videt)]
        rady += [_posunuta_rada(x, dx, dy) for x in q["rady"] if any(g.intersects(videt) for g in (*(q[2] for q in x.stani), *x.cary))]
        prokazana.append(posun(q["prokazana"]))
        ve_dvore.append(posun(q["ve_dvore"]))
    kusy = _orez(kusy, okno)
    vlastni, venku = d["povrch"], okno.difference(unary_union(zname))
    if venku.area > 1:                                                    # za krajem mapy pokračuje vlastní výpočet
        kusy += _orez(vlastni.kusy, venku)
        prokazana.append(vlastni.prokazana.intersection(venku))
        ve_dvore.append(vlastni.ve_dvore.intersection(venku))
        snizene += [x for x in vlastni.snizene if venku.contains(shapely.Point(x[:2]))]
        rady += [x for x in vlastni.rady if venku.contains(shapely.Point(_stred_rady(x)))]
    podle_druhu = {k: MultiPolygon() for k in POVRCHY}
    for druh in {k[0] for k in kusy}:
        podle_druhu[druh] = _jen_plochy(shapely.union_all([g for k, g, _, _ in kusy if k == druh], grid_size=povrchy.SIT))
    povrch = povrchy.Plochy(podle_druhu=podle_druhu, vozovka_na_mostech=vlastni.vozovka_na_mostech, osy=vlastni.osy, parkovani=parkovani, snizene=snizene, smer_namesti=vlastni.smer_namesti,
                            rady=rady, prokazana=_jen_plochy(unary_union(prokazana).intersection(okno)), ve_dvore=_jen_plochy(unary_union(ve_dvore).intersection(okno)), kusy=kusy)
    d["plochy"] = [q for q in d["plochy"] if q["geometrie"].intersects(box(p.vychod_0, p.sever_0, p.vychod_0 + p.velikost_m, p.sever_0 + p.velikost_m))]
    return d | dict(pilot=p, teren=_teren(p, {k: q["teren"] for k, q in styky.items()}), povrch=povrch, budovy=[o for o in d["budovy"] if B._zasahuje(p, o)])
