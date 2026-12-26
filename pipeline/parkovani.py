"""Parkovací stání: řady podle otevřených dat Plzně a na velkých parkovištích podle leteckého snímku ČÚZK (pilot.json).

Město vede každou řadu jako jednu čáru se značkou V10a (podélná stání), V10b (kolmá) nebo V10c (šikmá). Na snímku je vidět,
že čára leží u zadní hrany stání a u V10a a V10b jsou stání vlevo ve směru čáry; u V10c leží na té straně, kde je ulice.
Počet stání se počítá z délky čáry. Rozměry stání a sklon šikmých jsou změřené na snímku.
Souřadnice jsou místní metry: x = východ, y = jih.
"""
from dataclasses import dataclass, field

import numpy as np
import shapely
from scipy.ndimage import gaussian_filter1d, maximum_filter1d, minimum_filter1d
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

from . import vodorovne

PODELNE, KOLME, SIKME = "V10a", "V10b", "V10c"
HLOUBKA = {PODELNE: 2.0, KOLME: 5.0, SIKME: 4.5}        # od čáry k jízdnímu pruhu
ROZTEC = {PODELNE: 5.75, KOLME: 2.5, SIKME: 2.9}        # běžná délka jednoho stání podél čáry
SKLON = 57.0                                            # stupňů mezi šikmým stáním a čárou
NAVAZUJE, ULICKA = 1.4, 7.2                              # mezera k silnici, která se ještě vyasfaltuje, a šířka uličky mezi řadami ve dvoře
VEDLE = 4.5                                             # jak daleko od konce čáry ještě může být stání pro vozíčkáře
PRICKA = 0.5                                            # podélná stání: krátká čárka podél jízdního pruhu na konci příčky
PATKA = 1.2                                             # tak krátká kolmá čárka na konci čáry je její patka
V_DOME = 0.05                                           # větší část stání v půdorysu domu znamená, že tam stání není
PRES = 0.12                                             # o tolik se smí dvě stání překrývat, víc znamená, že jedno z nich tam není


@dataclass
class Rada:
    kod: str
    zaklad: tuple                                       # čára z dat (od, do) a vektor příčky
    cary: list = field(default_factory=list)            # osy čar, které se malují
    stani: list = field(default_factory=list)           # (střed, směr auta čelem od jízdního pruhu, obrys)
    symboly: list = field(default_factory=list)         # (místo, směr) symbolu vozíčkáře
    vyhrazena: set = field(default_factory=set)         # pořadí vyhrazených stání
    podle_snimku: bool = False
    strana: int = 1                                     # na které straně čáry stání leží, 1 = vlevo ve směru čáry


def _vlevo(v):
    return np.array([v[1], -v[0]])


def _rada(kod, a, b, pocet=None, hloubka=None, strana=1, cary=True, podle_snimku=False):
    """Řada stání podél úsečky a–b, `strana` 1 = vlevo ve směru od a k b."""
    delka = np.hypot(*(b - a))
    v = (b - a) / delka
    k_silnici, hloubka = _vlevo(v) * strana, hloubka or HLOUBKA[kod]
    if pocet is None:
        pocet = int(round(delka / ROZTEC[kod])) or int(delka > 0.8 * ROZTEC[kod])
    # Příčky šikmých stání míří od obrubníku k jízdnímu pruhu dozadu proti směru čáry.
    pricka = k_silnici * hloubka - (v * hloubka / np.tan(np.radians(SKLON)) if kod == SIKME else 0)
    r = Rada(kod, (a, b, pricka), podle_snimku=podle_snimku, strana=strana)
    kraje = a + v * np.linspace(0, delka, pocet + 1)[:, None] if pocet else a[None]
    for p, q in zip(kraje[:-1], kraje[1:]):
        celem = v if kod == PODELNE else -pricka / np.hypot(*pricka)
        r.stani.append(((p + q + pricka) / 2, celem, Polygon([p, q, q + pricka, p + pricka])))
    if cary:
        for i, p in enumerate(kraje):
            r.cary.append(LineString([p, p + pricka]))
            if kod == PODELNE:
                od, do = (0 if i == 0 else -PRICKA), (0 if i == len(kraje) - 1 else PRICKA)
                if do > od:
                    r.cary.append(LineString([p + pricka + v * od, p + pricka + v * do]))
    return r


def _obrysove(useky):
    """Která z čar jsou přímo namalované příčky velkých stání, třeba pro autobusy: mají na konci kolmou patku."""
    smer = [(q - p) / np.hypot(*(q - p)) for p, q in useky]
    patky = [i for i, (p, q) in enumerate(useky) if np.hypot(*(q - p)) < PATKA]
    ven = set()
    for i, u in enumerate(useky):
        for j in patky:
            if i not in patky and abs(smer[i] @ smer[j]) < 0.3 and min(np.hypot(*(a - b)) for a in u for b in useky[j]) < 0.15:
                ven |= {i, j}
    return ven


def _pres(rada, ostatni):
    """Kolik metrů čtverečních stání řady leží ve stáních jiných řad."""
    return sum(s[2].intersection(ostatni).area for s in rada.stani)


def _prohod_sikme(vsechny, znacene):
    """Uprostřed parkoviště, kde ulice blízko není, prozradí stranu šikmé řady sousední řady: stání nemůžou ležet přes sebe."""
    for _ in range(4):
        zmena = False
        for n in znacene:
            r = vsechny[n]
            ostatni = unary_union([s[2] for m, q in enumerate(vsechny) if m != n for s in q.stani])
            ted = _pres(r, ostatni)
            if ted < 1.0:
                continue
            a, b, _ = r.zaklad
            jinak = _rada(r.kod, a, b, strana=-1 if r.strana > 0 else 1)
            if _pres(jinak, ostatni) < 0.3 * ted:
                vsechny[n], zmena = jinak, True
        if not zmena:
            return


def _bez_dvojitych(vsechny):
    """Kde se dvě čáry z dat překrývají, platí stání té delší řady."""
    hotova = []
    for r in sorted(vsechny, key=lambda r: (r.podle_snimku, -np.hypot(*(r.zaklad[1] - r.zaklad[0])))):
        strom, pred = shapely.STRtree(hotova), len(r.stani)
        r.stani = [s for s in r.stani if not hotova or all(hotova[i].intersection(s[2]).area < PRES * s[2].area for i in strom.query(s[2]))]
        if pred and not r.stani:
            r.cary = []
        hotova += [s[2] for s in r.stani]


def _k_ulici(a, b, osy):
    """Na které straně čáry je blíž osa ulice."""
    v = (b - a) / np.hypot(*(b - a))
    dal = {z: min((o.distance(Point((a + b) / 2 + _vlevo(v) * z * 6)) for o in osy), default=0.0) for z in (1, -1)}
    return 1 if dal[1] <= dal[-1] else -1


def _mimo_jizdu(vsechny, sikme, osy, dum):
    """Kde by osa ulice vedla skrz šikmá stání, leží stání na druhé straně čáry, pokud tam není ani dům, ani jiná ulice."""
    strom = shapely.STRtree(osy)

    def v_ose(r):
        uvnitr = unary_union([s[2] for s in r.stani]).buffer(-0.5)
        return sum(osy[i].intersection(uvnitr).length for i in strom.query(uvnitr)) if not uvnitr.is_empty else 0.0

    for n in sikme:
        r = vsechny[n]
        a, b, _ = r.zaklad
        delka = np.hypot(*(b - a))
        if not r.stani or v_ose(r) < 0.5 * delka:
            continue
        jinak = _rada(r.kod, a, b, strana=-1 if r.strana > 0 else 1)
        if v_ose(jinak) < 0.1 * delka and all(s[2].intersection(dum).area < V_DOME * s[2].area for s in jinak.stani):
            vsechny[n] = jinak


def rady(pilot, znaceni, osy, domy):
    """Všechny řady uvnitř mapy. Stání, která podle náklonu střech na snímku nebo nepřesnosti dat vycházejí do domu, vypadnou."""
    vsechny, sikme = [], []
    for kod in (PODELNE, KOLME, SIKME):
        useky = [(p, q) for c in vodorovne.cary(znaceni, kod) for b in [np.asarray(c.coords)] for p, q in zip(b[:-1], b[1:]) if np.hypot(*(q - p)) > 0.3]
        obrysove = _obrysove(useky) if kod == SIKME else set()
        for i, (p, q) in enumerate(useky):
            if i in obrysove:                                          # auta tu neparkují, čára se jen namaluje
                vsechny.append(Rada(kod, (p, q, _vlevo((q - p) / np.hypot(*(q - p))) * HLOUBKA[kod]), cary=[LineString([p, q])], podle_snimku=True))
                continue
            if kod == SIKME:
                sikme.append(len(vsechny))
            vsechny.append(_rada(kod, p, q, strana=_k_ulici(p, q, osy) if kod == SIKME else 1))
    dum = unary_union(domy)
    shapely.prepare(dum)
    if osy:
        _mimo_jizdu(vsechny, sikme, osy, dum)
    _prohod_sikme(vsechny, sikme)
    for misto in pilot.stani:
        for r in misto["rady"]:
            vsechny.append(_rada(r.get("druh", KOLME), np.array(r["od"], float), np.array(r["do"], float), r["pocet"], r.get("hloubka"), cary=misto["cary"], podle_snimku=True))
    _bez_dvojitych(vsechny)
    for r in vsechny:
        r.stani = [s for s in r.stani if s[2].intersection(dum).area < V_DOME * s[2].area]
        r.cary = [c for c in r.cary if not c.intersects(dum)]
    _pro_vozickare(vsechny, vodorovne.body(znaceni, "V10f"))
    return [r for r in vsechny if r.cary or r.stani]


def _pro_vozickare(vsechny, body):
    """Stání se symbolem vozíčkáře. Čára řady je většinou vynechává, protože bývají širší: přidají se vedle ní."""
    for b in body:
        moznosti = []
        for r in vsechny:
            a, z, pricka = r.zaklad
            v = (z - a) / np.hypot(*(z - a))
            dal = (b - a) @ _vlevo(v) / (pricka @ _vlevo(v))             # 0 = u čáry, 1 = u jízdního pruhu
            podel = (b - a - pricka * dal) @ v
            mimo = max(-podel, podel - np.hypot(*(z - a)), 0.0)
            if not r.podle_snimku and -0.2 < dal < 1.2 and mimo < VEDLE:
                moznosti.append((mimo, len(moznosti), r, a + v * podel + pricka / 2, v))
        if not moznosti:
            continue
        _, _, r, stred, v = min(moznosti, key=lambda m: m[:2])
        pricka = r.zaklad[2]
        celem = v if r.kod == PODELNE else -pricka / np.hypot(*pricka)
        r.symboly.append((stred, celem))
        nase = [n for n, s in enumerate(r.stani) if s[2].contains(Point(b))]
        if nase:
            r.vyhrazena.add(nase[0])
            continue
        for sirka in (6.0, 5.0) if r.kod == PODELNE else (3.5, 3.0, 2.5):
            p = v * sirka / 2
            obrys = Polygon([stred - p - pricka / 2, stred + p - pricka / 2, stred + p + pricka / 2, stred - p + pricka / 2])
            if all(obrys.intersection(s[2]).area < 0.1 * obrys.area for q in vsechny for s in q.stani):
                r.vyhrazena.add(len(r.stani))
                r.stani.append((stred, celem, obrys))
                break


def z_mapy(parkoviste, silnice, rady_, domy, u_silnice=1.5):
    """Řady stání na parkovištích z technické mapy, kde město čáry nevede. Pruh u silnice má šířku jednoho stání, na větší ploše stojí auta podél
    obou delších stran. Rozdělení na stání je odhad, proto se nemaluje."""
    zname, dum, nove = plocha(rady_), unary_union(domy), []
    shapely.prepare(silnice)
    for g in shapely.get_parts(parkoviste):
        if g.is_empty or g.area < 9 or g.intersection(zname).area > 5:
            continue
        r = np.asarray(g.minimum_rotated_rectangle.exterior.coords)[:4]
        if np.hypot(*(r[1] - r[0])) < np.hypot(*(r[2] - r[1])):
            r = np.roll(r, -1, 0)
        delka, sirka = np.hypot(*(r[1] - r[0])), np.hypot(*(r[2] - r[1]))
        if g.area < 0.72 * delka * sirka:
            continue
        hrany = [(r[0], r[1]), (r[2], r[3])]
        dal = [silnice.distance(LineString(h)) for h in hrany]
        if sirka < 7:
            kod = PODELNE if 1.7 <= sirka < 3.2 else KOLME if 4.0 <= sirka else None
            if kod is None or min(dal) > u_silnice:
                continue
            zadni = [hrany[int(dal[0] < dal[1])]]                      # stání začíná u hrany dál od silnice
        elif sirka >= 10.5:
            kod, zadni = KOLME, hrany if sirka >= 15 else [hrany[int(dal[0] < dal[1])]]
        else:
            continue
        for a, b in zadni:
            v = (b - a) / np.hypot(*(b - a))
            strana = 1 if (r.mean(0) - a) @ _vlevo(v) > 0 else -1
            a, b = a + v * 0.3, b - v * 0.3
            rada = _rada(kod, a, b, hloubka=min(HLOUBKA[kod], sirka), strana=strana, cary=False, podle_snimku=True)
            rada.stani = [s for s in rada.stani if s[2].intersection(g).area > 0.8 * s[2].area and s[2].intersection(dum).area < V_DOME * s[2].area]
            if rada.stani:
                nove.append(rada)
    return nove


def plocha(rady_):
    """Všechna stání dohromady."""
    return unary_union([s[2].buffer(0.15, join_style="mitre") for r in rady_ for s in r.stani] or [Polygon()])


def posun_osy(osy, vozovka, rady_, pul=2.5, nejvic=5.0, dojezd=10.0):
    """Kde vyznačená stání zabírají část vozovky, jezdí se jen po zbytku: osa ulice se posune doprostřed něj.

    `pul`: kolik místa od osy na každou stranu auta potřebují. Křižovatka u stání se posune taky a ostatní ulice v ní se na posledních
    `dojezd` metrech přizpůsobí, ať na sebe pořád navazují.
    """
    vsechna = unary_union([s[2] for r in rady_ for s in r.stani] or [Polygon()])
    volno = vozovka.difference(vsechna.buffer(0.15))
    shapely.prepare(volno)
    puvodni, body, posuny = [o["cara"] for o in osy], [], []
    for cara in puvodni:
        s = np.linspace(0, cara.length, max(int(cara.length), 1) + 1)
        b, a, z = (shapely.get_coordinates(shapely.line_interpolate_point(cara, np.clip(s + d, 0, cara.length))) for d in (0, -0.5, 0.5))
        n = np.column_stack([-(z - a)[:, 1], (z - a)[:, 0]])
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
        posun = np.zeros(len(s))
        for i in np.nonzero(shapely.dwithin(vsechna, shapely.points(b), pul))[0]:
            kusy = [(shapely.get_coordinates(k) - b[i]) @ n[i] for k in shapely.get_parts(volno.intersection(LineString([b[i] - n[i] * 9, b[i] + n[i] * 9])))]
            kusy = [(k.min(), k.max()) for k in kusy if len(k) and np.ptp(k) > 2.4]
            if kusy:
                od, do = min(kusy, key=lambda k: max(k[0], -k[1], 0))    # ta volná část, ve které osa leží nebo je jí nejblíž
                misto = min(pul, (do - od) / 2)
                posun[i] = np.clip(np.clip(0, od + misto, do - misto), -nejvic, nejvic)
        nejvys, nejniz = maximum_filter1d(posun, 9), minimum_filter1d(posun, 9)      # uhnout se musí dřív, než stání začne
        posun = gaussian_filter1d(np.where(nejvys > -nejniz, nejvys, nejniz), 2, mode="nearest")
        body.append((s, b))
        posuny.append(n * np.where(np.abs(posun) > 0.02, posun, 0)[:, None])
    konce = [(i, k, np.array(c.coords[k])) for i, c in enumerate(puvodni) for k in (0, -1)]
    strom, na_konci = shapely.STRtree(puvodni), {}
    for i, k, b in konce:                                                # každá ulice v křižovatce chce jinam: rozhodne ta, kterou stání tlačí nejvíc
        chce = [posuny[j][int(np.argmin(np.hypot(*(body[j][1] - b).T)))] for j in strom.query(Point(b), predicate="dwithin", distance=0.9)]
        na_konci[i, k] = max(chce, key=lambda v: np.hypot(*v), default=np.zeros(2))
    for i, o in enumerate(osy):
        (s, b), d = body[i], posuny[i].copy()
        for k, dal in ((0, s), (-1, s[-1] - s)):
            x = np.clip(1 - dal / min(dojezd, max(s[-1] / 2, 1e-6)), 0, 1)
            d += (na_konci[i, k] - posuny[i][k]) * (x * x * (3 - 2 * x))[:, None]
        if np.hypot(*d.T).max() > 0.15:
            o["cara"] = LineString(b + d).simplify(0.05)


def povrchy(rady_, silnice, parkoviste, domy):
    """(stání, která navazují na silnici nebo parkoviště a leží ve stejné výšce; stání uvnitř dvorů).

    Asfalt dostanou i stání na parkovišti, které mapa zná ze ZABAGED: podle barvy na snímku by z nich mohl být trávník.
    """
    u_silnice, ve_dvore, zbyva = unary_union([silnice, parkoviste]), [], [r for r in rady_ if r.stani]
    while True:                                                         # řada za řadou: navazovat můžou i jedna na druhou
        nove = [r for r in zbyva if plocha([r]).distance(u_silnice) < NAVAZUJE]
        if not nove:
            break
        zbyva = [r for r in zbyva if not any(r is q for q in nove)]
        u_silnice = unary_union([u_silnice, plocha(nove)])
    ve_dvore, nase = plocha(zbyva), plocha([r for r in rady_ if not any(r is q for q in zbyva)])
    dum = unary_union(domy).buffer(0.2, join_style="mitre")
    uzavri = lambda g, r: g.buffer(r, join_style="mitre").buffer(-r, join_style="mitre")
    navic = uzavri(u_silnice, NAVAZUJE / 2 + 0.1).intersection(nase.buffer(NAVAZUJE + 0.1)).union(nase).difference(silnice).difference(dum)
    return navic, uzavri(ve_dvore, ULICKA / 2).difference(dum)
