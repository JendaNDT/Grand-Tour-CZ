"""Přechod mezi centrem a sousedními čtverci, které mají povrchy podle jiných pravidel.

Centrum má šířky vozovek ze značení, ze snímku a z ručních oprav, kolem něj platí technická mapa. Kdyby se pravidla měnila přesně na
hranici čtverce, byly by tam nástupiště, chodníky a dvory rovně useknuté. V pásu u kraje centra se proto spočítají obě verze a dělicí čára
mezi nimi vede tudy, kde se shodují, nebo kde rozdíl nejmíň vadí (nejmenší řez grafem). Čím je dál od kraje, tím víc z centra zůstane, jak je.
"""
import numpy as np
import rasterio.features
import shapely
from rasterio.transform import from_origin
from scipy import sparse
from scipy.sparse.csgraph import breadth_first_order, maximum_flow
from shapely.geometry import LineString, MultiPolygon, Polygon, box
from shapely.ops import unary_union

from . import nastaveni as N, povrchy

PAS = 150                    # jak hluboko do centra smí přechod nejvýš sahat (metry)
# Jak moc vadí, když je na každé straně přechodu něco jiného. Co tu není, má CIZI.
PODOBNE = {frozenset(d): c for d, c in ((("dvur", "parkoviste"), 6), (("trava", "sterk"), 10), (("trava", "mlat"), 10), (("sterk", "mlat"), 4), (("dvur", "sterk"), 12),
                                       (("chodnik", "chodnik_centrum"), 4), (("chodnik", "cesta_dlazba"), 5), (("chodnik", "cesta_asfalt"), 10), (("vozovka", "vozovka_kostky"), 15))}
CIZI, VOZOVKA = 25, 70
RUCNE = 5000                 # tolik by stálo přepsat ruční opravu


def _mrizka(povrch, druhy, n):
    """Číslo druhu v každém čtverečku 0,5 m uvnitř čtverce."""
    ven = np.zeros((2 * n, 2 * n), np.uint8)
    for i, d in enumerate(druhy, 1):
        g = povrch.podle_druhu.get(d)
        if g is not None and not g.is_empty:
            ven[rasterio.features.rasterize([(shapely.transform(g, lambda q: q * [1, -1]), 1)], ven.shape, transform=from_origin(-n / 2, n / 2, 0.5, 0.5)) > 0] = i
    return ven


def _rucni_opravy(pilot):
    b = lambda q: [w[:2] for w in q]                                                                    # noqa: E731
    return unary_union([Polygon(o["obvod"]).buffer(3) for o in (*pilot.ostruvky, *pilot.povrchy)] + [LineString([o["od"][:2], o["do"][:2]]).buffer(6) for o in pilot.prechody]
                       + [LineString(b(o["body"])).buffer(6) for o in (*pilot.nasypy, *pilot.desky)] + [LineString([x["od"][:2], x["do"][:2]]).buffer(6) for o in pilot.stani for x in o["rady"]]
                       + [shapely.Point(x[:2]).buffer(6) for x in (*pilot.sipky.get("seznam", ()), *pilot.smery.get("seznam", ()), *pilot.smery.get("objezdy", ()))] or [Polygon()])


def kde_nove(pilot, stary, novy):
    """Část čtverce u jeho kraje, kde platí nová pravidla. Hrany má na celých metrech."""
    n = N.CTVEREC_M
    druhy = sorted(set(stary.podle_druhu) | set(novy.podle_druhu))
    cena = np.zeros((len(druhy) + 1,) * 2, np.int32)
    for i, a in enumerate(druhy, 1):
        for j, b in enumerate(druhy, 1):
            if a != b:
                cena[i, j] = PODOBNE.get(frozenset((a, b)), VOZOVKA if "vozovka" in a or "vozovka" in b else CIZI)
        cena[i, 0] = cena[0, i] = CIZI
    rozdil = cena[_mrizka(stary, druhy, n), _mrizka(novy, druhy, n)].reshape(n, 2, n, 2).sum((1, 3))            # na čtvereční metr
    k = np.arange(n)
    hloubka = np.minimum(np.minimum.outer(k, k), np.minimum.outer(n - 1 - k, n - 1 - k))
    pas = hloubka < PAS
    cislo = np.full((n, n), -1)
    cislo[pas] = np.arange(pas.sum())
    zdroj, konec = int(pas.sum()), int(pas.sum()) + 1
    kde, kam, kolik = [], [], []
    for a, b in ((np.s_[:, :-1], np.s_[:, 1:]), (np.s_[:-1], np.s_[1:])):
        ok = pas[a] & pas[b]
        c = 2 + rozdil[a][ok] + rozdil[b][ok]
        kde += [cislo[a][ok], cislo[b][ok]]
        kam += [cislo[b][ok], cislo[a][ok]]
        kolik += [c, c]
    kraj = cislo[hloubka == 0]
    kde.append(np.full(len(kraj), zdroj))
    kam.append(kraj)
    kolik.append(np.full(len(kraj), 10 ** 6))
    uvnitr = np.where(hloubka == PAS - 1, 10 ** 6, 0)
    x, y = np.meshgrid(k + 0.5 - n / 2, k + 0.5 - n / 2)
    opravy = _rucni_opravy(pilot)
    if not opravy.is_empty:
        uvnitr[shapely.contains_xy(opravy, x, y) & pas] += RUCNE
    u = uvnitr > 0
    kde.append(cislo[u])
    kam.append(np.full(u.sum(), konec))
    kolik.append(uvnitr[u])
    graf = sparse.csr_matrix((np.concatenate(kolik).astype(np.int32), (np.concatenate(kde), np.concatenate(kam))), shape=(konec + 1,) * 2)
    zbyva = graf - maximum_flow(graf, zdroj, konec).flow
    zbyva.data = np.maximum(zbyva.data, 0)
    zbyva.eliminate_zeros()
    dosah = breadth_first_order(zbyva, zdroj, return_predecessors=False)
    nove = np.zeros(konec + 1, bool)
    nove[dosah] = True
    maska = np.zeros((n, n), np.uint8)
    maska[pas] = nove[:zdroj]
    tvary = [shapely.geometry.shape(g) for g, v in rasterio.features.shapes(maska, maska > 0, connectivity=4, transform=from_origin(-n / 2, n / 2, 1, 1)) if v]
    return shapely.transform(unary_union(tvary), lambda q: q * [1, -1]), float((rozdil[maska > 0] > 0).sum())


def _spolecne_barvy(stare, nove):
    """Kusy stejného povrchu, které přechod jen rozdělil, dostanou stejnou barvu a natočení dlažby."""
    rodic = {}

    def koren(q):
        while rodic.setdefault(q, q) != q:
            q = rodic[q]
        return q
    for i, j in shapely.STRtree([k[1] for k in nove]).query([k[1] for k in stare], predicate="intersects").T:
        if stare[i][0] == nove[j][0] and shapely.intersection(stare[i][1].boundary, nove[j][1].boundary).length > 0.5:
            rodic[koren((1, int(j)))] = koren((0, int(i)))
    skupiny, kusy = {}, (list(stare), list(nove))
    for q in list(rodic):
        skupiny.setdefault(koren(q), []).append(q)
    for clenove in skupiny.values():
        data = [kusy[a][b] for a, b in clenove]
        vaha, s_barvou = np.array([q[1].area for q in data]), np.array([q[2] is not None for q in data])
        barva = np.average([q[2] for q in data if q[2] is not None], axis=0, weights=vaha[s_barvou]) if vaha[s_barvou].sum() > vaha.sum() / 2 else None
        for a, b in clenove:
            kusy[a][b] = (*kusy[a][b][:2], barva, data[int(vaha.argmax())][3])
    return kusy[0] + kusy[1]


def prolni(pilot, stary, novy, orez, stred_rady):
    """Složí centrum ze dvou verzí povrchů. Vrátí (Plochy, plocha s novými pravidly uvnitř čtverce)."""
    pul = N.CTVEREC_M / 2
    jadro, okno = box(-pul, -pul, pul, pul), box(*np.array([-1, -1, 1, 1]) * pilot.velikost_m / 2)
    nove, _ = kde_nove(pilot, stary, novy)
    zona, zbytek = unary_union([okno.difference(jadro), nove]), jadro.difference(nove)
    for g in (zona, zbytek):
        shapely.prepare(g)
    v_zone = lambda b: bool(shapely.contains_xy(zona, b[0], b[1]))                                       # noqa: E731
    kusy = _spolecne_barvy(orez(stary.kusy, zbytek), orez(novy.kusy, zona))
    podle_druhu = {d: povrchy._jen_plochy(shapely.union_all([g for k, g, _, _ in kusy if k == d], grid_size=povrchy.SIT)) for d in sorted({k[0] for k in kusy})}
    vyber = lambda co, kde: [x for q, ano in ((stary, False), (novy, True)) for x in getattr(q, co) if v_zone(kde(x)) == ano]        # noqa: E731
    osy = [b if v_zone(a["cara"].interpolate(0.5, True).coords[0]) else a for a, b in zip(stary.osy, novy.osy, strict=True)]
    slozeno = lambda co: povrchy._jen_plochy(unary_union([getattr(stary, co).intersection(zbytek), getattr(novy, co).intersection(zona)]))      # noqa: E731
    return povrchy.Plochy(podle_druhu={k: podle_druhu.get(k, MultiPolygon()) for k in {*stary.podle_druhu, *podle_druhu}}, vozovka_na_mostech=novy.vozovka_na_mostech, osy=osy,
                          parkovani=vyber("parkovani", lambda x: x[0].interpolate(0.5, True).coords[0]), snizene=vyber("snizene", lambda x: x), barvy=stary.barvy,
                          smer_namesti=stary.smer_namesti, rady=vyber("rady", stred_rady), prokazana=slozeno("prokazana"), ve_dvore=slozeno("ve_dvore"), kusy=kusy), nove
