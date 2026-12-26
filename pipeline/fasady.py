"""Fasády a střechy domů.

Model města má holé stěny. Tady se každá stěna rozdělí na mřížku podle skutečné výšky a šířky a do polí se rozvrhnou
okna, dveře a výklady z obrázku fasády (fasady/atlas.json). Výška domu, tvar střechy a barva střechy jsou z dat,
vzhled oken a barva omítky jsou vymyšlené: otevřená data o nich nic neříkají.
"""
import json
import zlib

import mapbox_earcut
import numpy as np
import rasterio.features
import shapely
from PIL import Image
from rasterio.transform import from_origin
from scipy.ndimage import distance_transform_edt
from shapely.geometry import MultiPoint, Polygon
from shapely.ops import unary_union

from . import teren as T
from .budovy import patri
from .nastaveni import KOREN
from .silnice import nacti_plochy

ATLAS = json.loads((KOREN / "fasady" / "atlas.json").read_text(encoding="utf-8"))
# Zástupné barvy pro programy, které obrázky fasád neznají. V Unrealu je nahradí skutečné materiály.
BARVY = {"fasada": (222, 207, 180), "omitka": (222, 207, 180), "cihla": (150, 84, 66), "kamen": (140, 134, 124),
         "taska": (158, 84, 62), "plech": (130, 138, 134), "lepenka": (120, 118, 114), "beton": (150, 150, 148)}

OMITKY = [(236, 222, 190), (226, 194, 138), (238, 220, 160), (230, 190, 164), (222, 180, 170), (198, 206, 176),
          (202, 216, 200), (192, 205, 214), (208, 204, 196), (238, 235, 228), (208, 160, 134), (216, 199, 164)]
MODERNI = [(226, 224, 218), (206, 206, 202), (190, 192, 192), (228, 214, 186), (214, 196, 170), (200, 210, 214)]
SKLON_ROVNE = 12.0          # stupňů: mírnější střecha je plochá s lepenkou, prudší má tašky nebo plech
MRIZKA = 0.25               # metrů na políčko pomocných map


class _Okoli:
    """Pomocné mapy: který dům kde stojí, jak je vysoký a jak daleko je k vozovce."""

    def __init__(self, pilot, budovy, linie):
        self.pilot = pilot
        n = int(pilot.velikost_m / MRIZKA)
        t = from_origin(pilot.vychod_0, pilot.sever_0 + pilot.velikost_m, MRIZKA, MRIZKA)
        pudorysy = [unary_union([Polygon(o.body[z:z + k, :2]).buffer(0) for z, k, _, stena in o.kusy if not stena]) for o in budovy]
        self.pudorysy = pudorysy
        tvary = [(g, i + 1) for i, g in enumerate(pudorysy) if not g.is_empty]
        self.dum = rasterio.features.rasterize(tvary, (n, n), transform=t, dtype="int32")
        vozovky = [(l["geometrie"].buffer(l["sirka"] / 2 + 2.5), 1) for l in linie
                   if l["druh"] in ("silnice", "silnice_neevidovana", "ulice") and l["podtyp"] != "ulice typu chodník"]
        self.ulice = rasterio.features.rasterize(vozovky, (n, n), transform=t, dtype="uint8") > 0
        self.okap = np.array([0.0] + [o.atributy["vyska_okapu_m"] for o in budovy])
        self.zem = np.array([0.0] + [zem_domu(o) for o in budovy])

    def _pole(self, e, n):
        r = ((self.pilot.sever_0 + self.pilot.velikost_m - np.asarray(n)) / MRIZKA).astype(int)
        s = ((np.asarray(e) - self.pilot.vychod_0) / MRIZKA).astype(int)
        k = self.dum.shape[0] - 1
        return r.clip(0, k), s.clip(0, k)

    def soused(self, e, n):
        return self.dum[self._pole(e, n)]

    def do_ulice(self, e, n, smer, vlastni):
        """Dívá se od stěny ven: je do 16 m vozovka a nestojí před ní jiný dům?"""
        for d in np.arange(1.0, 16.5, 0.75):
            pole = self._pole(e + smer[0] * d, n + smer[1] * d)
            if self.dum[pole] and (self.dum[pole] != vlastni or d > 2):
                return False
            if self.ulice[pole]:
                return True
        return False


def zem_domu(o):
    """Úroveň země, ze které město počítá výšku domu."""
    return o.atributy["nejvyssi_bod_m"] - o.atributy["vyska_m"]


# ---------------------------------------------------------------- stěny

class _Kus:
    """Jedna rovná plocha stěny: převod mezi prostorem a rovinou (u doprava při pohledu zvenku, výška)."""

    def __init__(self, o, zacatek, pocet, troj):
        p = o.body[zacatek:zacatek + pocet]
        b = o.body[troj]
        n = np.cross(b[:, 1] - b[:, 0], b[:, 2] - b[:, 0]).sum(0)
        self.normala = n / np.linalg.norm(n)
        ven = n[:2] / np.linalg.norm(n[:2])
        self.ven, self.vpravo = ven, np.array([-ven[1], ven[0]])
        self.stred = p[:, :2].mean(0)
        u = (p[:, :2] - self.stred) @ self.vpravo
        self.u0, self.sirka = u.min(), np.ptp(u)
        self.rovina = np.column_stack([u - self.u0, p[:, 2]])
        self.levy, self.pravy = p[u.argmin(), :2], p[u.argmax(), :2]
        # prostorová poloha jako lineární funkce (u, výška)
        a = np.column_stack([self.rovina, np.ones(pocet)])
        self.prevod = np.linalg.lstsq(a, p[:, :2], rcond=None)[0]
        tvar = Polygon(self.rovina)
        self.tvar = tvar if tvar.is_valid else shapely.union_all([Polygon(x) for x in self.rovina[troj - zacatek]])
        self.posun = 0.0        # poloha levého okraje v rámci celé fasády

    def spoj(self, kusy):
        """Převezme i ostatní kusy ze stejné roviny."""
        posun = min(d.posun for d in kusy)
        rovina = np.concatenate([d.rovina + [d.posun - posun, 0] for d in kusy])
        xy = np.concatenate([d.do_prostoru(*d.rovina.T)[:, :2] for d in kusy])
        self.tvar = shapely.union_all([shapely.affinity.translate(d.tvar, d.posun - posun, 0) for d in kusy], grid_size=0.001)
        self.levy, self.pravy = xy[rovina[:, 0].argmin()], xy[rovina[:, 0].argmax()]
        self.rovina, self.posun, self.sirka = rovina, posun, rovina[:, 0].max()
        self.prevod = np.linalg.lstsq(np.column_stack([rovina, np.ones(len(rovina))]), xy, rcond=None)[0]

    def do_prostoru(self, u, v):
        xy = np.column_stack([u, v, np.ones(len(u))]) @ self.prevod
        return np.column_stack([xy, v])


def _spoj_do_fasad(kusy, blizko=0.12):
    """Město dělí stěny na úzké proužky. Navazující proužky téže stěny (i mírně zakřivené) patří do jedné fasády."""
    if not kusy:
        return []
    L, P = np.array([k.levy for k in kusy]), np.array([k.pravy for k in kusy])
    ven, sirky = np.array([k.ven for k in kusy]), np.array([k.sirka for k in kusy])
    volne, fasady = np.ones(len(kusy), bool), []
    for zacatek in range(len(kusy)):
        if not volne[zacatek]:
            continue
        volne[zacatek], fronta, fasada = False, [zacatek], []
        while fronta:
            i = fronta.pop()
            fasada.append(kusy[i])
            uhel = ven @ ven[i]
            rel = (L - L[i]) @ kusy[i].vpravo
            v_rovine = (uhel > 0.998) & (np.abs((L - L[i]) @ ven[i]) < 0.12) & (rel < sirky[i] + blizko) & (rel + sirky > -blizko)
            for maska, posun in ((v_rovine, rel),
                                 ((uhel > 0.9) & (np.hypot(*(L - P[i]).T) < blizko), np.full(len(kusy), sirky[i])),
                                 ((uhel > 0.9) & (np.hypot(*(P - L[i]).T) < blizko), -sirky)):
                for j in np.nonzero(maska & volne)[0]:
                    volne[j] = False
                    kusy[j].posun = kusy[i].posun + posun[j]
                    fronta.append(j)
        nejmene = min(k.posun for k in fasada)
        for k in fasada:
            k.posun -= nejmene
        fasady.append(_slep_v_rovine(fasada))
    return fasady


def _slep_v_rovine(fasada):
    """Proužky ležící přesně v jedné rovině spojí do jedné plochy, aby síť neměla zbytečné řezy."""
    vysledek, zbyva = [], sorted(fasada, key=lambda k: -k.sirka)
    while zbyva:
        k = zbyva.pop(0)
        body = lambda d: np.array([d.levy, d.pravy]) - k.levy
        stejne = [] if abs(k.normala[2]) > 0.01 else [d for d in zbyva if d.ven @ k.ven > 0.9998 and abs(d.normala[2] - k.normala[2]) < 0.004
                  and np.abs(body(d) @ k.ven).max() < 0.006 and abs(body(d)[0] @ k.vpravo - d.posun + k.posun) < 0.01]
        zbyva = [d for d in zbyva if d not in stejne]
        if stejne:
            k.spoj([k] + stejne)
        vysledek.append(k)
    return vysledek


class _Sit:
    """Sbírá trojúhelníky podle materiálu."""

    def __init__(self, pilot):
        self.pilot, self.data = pilot, {}

    def pridej(self, material, body, normala, uv, troj, barva, okno=255):
        """`okno`: náhodné číslo okna 0–254, podle kterého se v noci rozsvítí. Uloží se místo průhlednosti barvy, 255 nesvítí nikdy."""
        x, z = self.pilot.mistni(body[:, 0], body[:, 1])
        b = np.column_stack([x, body[:, 2] - self.pilot.vyska_pocatku_m, z])
        n = np.broadcast_to(np.asarray(normala, float), b.shape)[:, [0, 2, 1]] * [1, 1, -1]
        self.data.setdefault(material, []).append((b, n, np.asarray(uv, float), np.asarray(troj), np.column_stack([np.broadcast_to(np.asarray(barva), b.shape), np.full(len(b), okno)])))


def _do_atlasu(pole, fu, fv):
    sloupec, radek = pole
    g, n = ATLAS["okraj"], ATLAS["poli"]
    return np.column_stack([(sloupec + g + fu * (1 - 2 * g)) / n, (radek + g + (1 - fv) * (1 - 2 * g)) / n])


def _trojuhelniky(b, konce=None):
    """Trojúhelníky mnohoúhelníku. `konce` jsou konce obrysů, když má i díry."""
    if len(b) == 4 and konce is None:
        return np.array([[0, 1, 2], [0, 2, 3]])
    t = np.asarray(mapbox_earcut.triangulate_float64(b, np.array(konce or [len(b)], "uint32"))).reshape(-1, 3).astype(int)
    a = np.cross(np.append(b[t[:, 1]] - b[t[:, 0]], np.zeros((len(t), 1)), 1), np.append(b[t[:, 2]] - b[t[:, 0]], np.zeros((len(t), 1)), 1))[:, 2]
    t[a < 0] = t[a < 0][:, ::-1]
    return t


def _mnohouhelniky(g):
    for c in getattr(g, "geoms", [g]):
        if c.geom_type == "Polygon" and c.area > 1e-4:
            c = shapely.remove_repeated_points(shapely.geometry.polygon.orient(c), 1e-6)
            obrysy = [np.asarray(r.coords)[:-1] for r in (c.exterior, *c.interiors)]
            obrysy = [r for r in obrysy if len(r) >= 3]
            if obrysy:
                konce = np.cumsum([len(r) for r in obrysy]).tolist()
                b = np.concatenate(obrysy)
                yield b, _trojuhelniky(b, konce if len(konce) > 1 else None)


def _jas(barva, krat):
    return np.clip(np.asarray(barva, float) * krat, 0, 255).round().astype(int)


class _Dum:
    """Rozhodnutí společná pro celý dům: druh, barva, výška pater a typ oken."""

    def __init__(self, o, druh_zabaged, plocha, rovna, barva_strechy, v_centru):
        self.nahoda = np.random.default_rng(zlib.crc32(f"{o.id}/{len(o.body)}".encode()))
        self.okna = np.random.default_rng(zlib.crc32(f"{o.id}/okna".encode()))
        r = self.nahoda
        self.zem, self.okap = zem_domu(o), max(o.atributy["vyska_okapu_m"], 2.2)
        self.v_centru, self.barva_strechy = v_centru, barva_strechy
        cerven = barva_strechy[0] / max(barva_strechy[2], 1)
        if druh_zabaged in ("kostel", "kaple"):
            self.styl = "kostel"
        elif self.okap < 4.6 and plocha < 160:
            self.styl = "kulna"
        elif rovna > 0.65 and plocha > 1500 and self.okap < 13:
            self.styl = "hala"
        elif rovna > 0.65 and self.okap > 5.5 and (not v_centru or plocha > 700):
            self.styl = "moderni"
        elif not v_centru and cerven > 1.25 and r.random() < 0.16:
            self.styl = "cihla"
        else:
            self.styl = "cinzak"
        self.omitka = np.array(MODERNI[r.integers(len(MODERNI))] if self.styl in ("moderni", "hala") else OMITKY[r.integers(len(OMITKY))])
        if self.styl == "kostel":
            self.omitka = np.array((214, 200, 172))
        self.sklenena = self.styl == "moderni" and r.random() < 0.18
        self.okno = {"moderni": "sklo" if self.sklenena else "okno_panel", "cihla": "cihla_okno", "hala": "hala"}.get(
            self.styl, ["okno_rimsa", "okno_trojuhelnik", "okno_ram", "okno_secese"][r.choice(4, p=[.32, .18, .32, .18] if v_centru else [.25, .1, .45, .2])])
        self.sirka_okna = {"moderni": 3.3, "hala": 5.0, "cihla": 3.1, "kostel": 5.5, "kulna": 3.0}.get(self.styl, r.uniform(2.5, 3.0))
        self.obchody = r.random() < (0.8 if v_centru else 0.22)
        self.patra = self._patra()

    def _patra(self):
        """Výšky vodorovných dělicích čar nad zemí: přízemí a stejně vysoká patra až pod okap."""
        if self.styl == "kostel":
            return [0.0, 3.2]       # okna kostela se počítají pro každou stěnu zvlášť
        if self.styl == "kulna" or self.okap < 5.6:
            return [0.0, min(max(self.okap - 0.25, 2.3), 3.6)]
        prizemi = {"cinzak": 4.0 if self.v_centru else 3.5, "moderni": 3.7, "cihla": 4.0, "hala": 4.4}[self.styl]
        rimsa = 0.65 if self.styl == "cinzak" else 0.35
        patro = {"cinzak": 3.5, "moderni": 3.2, "cihla": 3.6, "hala": 4.2}[self.styl]
        zbyva = self.okap - rimsa - prizemi
        pocet = max(int(round(zbyva / patro)), 1)
        if zbyva / pocet < 2.6:
            pocet = max(pocet - 1, 0)
        if pocet == 0:
            return [0.0, min(self.okap - 0.3, 4.4)]
        vyska = min(zbyva / pocet, 4.3)
        cary = [0.0] + [prizemi + i * vyska for i in range(pocet + 1)]
        while cary[-1] < 60:        # vyšší části domu (věže, nástavby) mají stejná patra dál nahoru
            cary.append(cary[-1] + vyska)
        return cary

    def pole(self, patro, sloupec, sloupcu, do_ulice, vchod):
        """Jméno pole v obrázku fasády, nebo None = holá zeď."""
        r = self.nahoda
        if self.styl == "kulna":
            if not vchod:
                return "dvur_okno" if r.random() < 0.3 else None
            return "garaz" if r.random() < 0.5 else "dvur_dvere"
        if self.styl == "hala":
            return "vrata" if patro == 0 and sloupec % 4 == 1 else "hala"
        if self.styl == "moderni":
            if patro:
                return self.okno
            if vchod:
                return "moderni_vchod"
            return "moderni_obchod" if do_ulice and self.obchody else "moderni_prizemi"
        if self.styl == "cihla":
            if patro:
                return "cihla_okno"
            return ("cihla_vrata" if r.random() < 0.4 else "cihla_dvere") if vchod else "cihla_prizemi"
        if patro:
            if not do_ulice:
                return "okno_dvur"
            return "okno_ram" if self.okno == "okno_trojuhelnik" and patro != 1 else self.okno
        if not do_ulice:
            return "dvur_dvere" if vchod else "dvur_okno"
        if vchod:
            return "prizemi_prujezd" if sloupcu >= 5 and r.random() < 0.35 else "prizemi_dvere"
        return "obchod" if self.obchody and r.random() < 0.7 else "prizemi_okno"


def _k_ulici(okoli, fasada, vlastni):
    vzorky = [okoli.do_ulice(*(k.levy + (k.pravy - k.levy) * f), k.ven, vlastni) for k in fasada for f in (0.15, 0.5, 0.85) if k.sirka > 0.8]
    return bool(vzorky) and np.mean(vzorky) >= 0.3


def _sirka(fasada):
    return max(k.posun + k.sirka for k in fasada)


def _fasada(sit, dum, okoli, teren, fasada, vlastni, do_ulice, vchodu, souhrn):
    """Rozvrhne jednu souvislou stěnu a přidá ji do sítě. `vchodu` říká, kolik dveří na ní může být."""
    sirka = _sirka(fasada)
    spodek, vrsek = min(k.rovina[:, 1].min() for k in fasada), max(k.rovina[:, 1].max() for k in fasada)
    zem = dum.zem
    u = np.concatenate([k.levy[None] + np.linspace(0.1, 0.9, 5)[:, None] * (k.pravy - k.levy) + k.ven * 0.6 for k in fasada])
    na_zemi = float(np.median(T.vyska_v(okoli.pilot, teren, u[:, 0], u[:, 1])))
    if 1.2 < abs(na_zemi - zem) < 6:
        zem = na_zemi       # dům ve svahu: tahle stěna začíná jinde než zbytek

    sloupcu = max(int(round(sirka / dum.sirka_okna)), 1) if sirka > 1.9 else 0
    cary = [zem + p for p in dum.patra]
    if dum.styl == "kostel":
        sloupcu = sloupcu if sirka > 2.6 else 0
        strop = np.percentile([k.rovina[:, 1].max() for k in fasada], 20) - 1.2
        cary = [zem, zem + 3.2]
        while strop - cary[-1] > 5.5:
            cary.append(min(cary[-1] + 14.0, strop))
    # Arkýř, vikýř nebo nástavba začíná nad zemí: dostane vlastní patra od svého spodku a nikdy ne přízemí s obchodem.
    visuta = spodek > zem + 1.5 and dum.styl in ("cinzak", "moderni", "cihla")
    if visuta:
        pater = int(round((vrsek - spodek) / (dum.patra[2] - dum.patra[1] if len(dum.patra) > 2 else 3.2)))
        if vrsek - spodek > 2.1:
            cary = np.linspace(spodek, vrsek - 0.02, max(pater, 1) + 1).tolist()
    sloupce = np.linspace(0, sirka, sloupcu + 1) if sloupcu else np.array([0, sirka])
    sloupce[0], sloupce[-1] = -0.05, sirka + 0.05
    radky = np.array([min(spodek, zem) - 0.1] + [c for c in cary if c < vrsek] + [vrsek + 0.1])
    prvni = 1               # řádek 0 je pod zemí, řádek 1 přízemí
    posledni = len([c for c in cary if c < vrsek]) - 1      # nad poslední čarou už okna nejsou

    # 1. rozřezat na pole a spočítat, která jsou celá
    S, R = len(sloupce) - 1, len(radky) - 1
    casti, pokryto = [], np.zeros((S, R))
    for k in fasada:
        tvar = shapely.affinity.translate(k.tvar, k.posun, 0)
        a, b, c, d = tvar.bounds
        if tvar.is_empty:
            continue
        if b < radky[1]:
            pod_zemi = shapely.clip_by_rect(tvar, a - 1, b - 1, c + 1, radky[1])
            if pod_zemi.area > 1e-4:
                casti.append((k, 0, 0, pod_zemi))
        for s in range(max(np.searchsorted(sloupce, a, "right") - 1, 0), min(np.searchsorted(sloupce, c, "left"), S)):
            for r in range(max(np.searchsorted(radky, b, "right") - 1, 1), min(np.searchsorted(radky, d, "left"), R)):
                g = shapely.clip_by_rect(tvar, sloupce[s], radky[r], sloupce[s + 1], radky[r + 1])
                if g.area > 1e-4:
                    casti.append((k, s, r, g))
                    pokryto[s, r] += g.area
    cele = (np.minimum(sloupce[1:], sirka) - np.maximum(sloupce[:-1], 0))[:, None] * np.diff(radky)
    okna = pokryto > 0.97 * cele
    okna[:, :prvni] = False
    okna[:, max(posledni + 1, 0):] = False
    if not sloupcu:
        okna[:] = False

    # 2. kde sousedí jiný dům, zůstane slepá zeď
    for s, r in zip(*np.nonzero(okna)):
        stred = (sloupce[s] + sloupce[s + 1]) / 2
        k = min(fasada, key=lambda k: max(k.posun - stred, stred - k.posun - k.sirka, 0))
        xy = k.levy + k.vpravo * (stred - k.posun) + k.ven * 0.8
        j = okoli.soused(*xy)
        if j and j != vlastni and (okoli.okap[j] > 5.5 or okoli.zem[j] + okoli.okap[j] > radky[r] + 0.5):
            okna[s, r] = False

    # 3. co v kterém poli bude
    vchody = set()
    mozne = np.nonzero(okna[:, prvni])[0] if R > prvni else []
    if vchodu and len(mozne) and not visuta:
        for cast in np.array_split(mozne, min(vchodu, len(mozne))):
            vchody.add(int(cast[len(cast) // 2 if len(cast) < 5 else dum.nahoda.integers(1, len(cast) - 1)]))
    volba, plna, obchody = {}, okna.copy(), []
    for s, r in zip(*np.nonzero(okna)):
        if dum.styl == "kostel":
            jmeno = "kostel_okno" if r > prvni else ("kostel_portal" if s in vchody else None)
        else:
            jmeno = dum.pole(r - prvni + visuta, s, S, do_ulice, s in vchody)
        if jmeno is None:
            plna[s, r] = False
        else:
            varianty = ATLAS["pole"][jmeno]
            if jmeno == "obchod":       # dva stejné obchody nestojí blízko sebe
                varianty = [v for v in varianty if v not in obchody[-4:]]
            volba[s, r] = varianty[dum.nahoda.integers(len(varianty))]
            if jmeno == "obchod":
                obchody.append(volba[s, r])
            souhrn[jmeno] = souhrn.get(jmeno, 0) + 1

    cisla = {}
    for s, r in volba:          # sousední okna bývají z jednoho bytu a rozsvítí se spolu
        cisla[s, r] = cisla[s - 1, r] if (s - 1, r) in cisla and dum.okna.random() < 0.4 else int(dum.okna.integers(255))

    # 4. trojúhelníky
    zdivo, barva = ("cihla", (188, 188, 188)) if dum.styl == "cihla" else ("omitka", dum.omitka)
    for k, s, r, g in casti:
        for b, troj in _mnohouhelniky(g):
            if plna[s, r]:
                lo, hi = max(sloupce[s], 0), min(sloupce[s + 1], sirka)
                uv = _do_atlasu(volba[s, r], (b[:, 0] - lo) / (hi - lo), (b[:, 1] - radky[r]) / (radky[r + 1] - radky[r]))
                material, odstin = "fasada", barva
            else:
                uv = np.column_stack([b[:, 0], -b[:, 1]])
                material, odstin = ("kamen", (150, 146, 138)) if r < prvni and dum.styl != "cihla" else (zdivo, barva)
            sit.pridej(material, k.do_prostoru(b[:, 0] - k.posun, b[:, 1]), k.normala, uv, troj, odstin, cisla.get((s, r), 255))
    return zem


# ---------------------------------------------------------------- římsy

PROFILY = {     # (vysazení ven, výška vůči okapu) zdola nahoru, metry
    "cinzak": [(0.0, -0.62), (0.07, -0.60), (0.09, -0.42), (0.17, -0.38), (0.20, -0.24), (0.36, -0.16), (0.40, -0.03), (0.40, 0.03), (0.0, 0.05)],
    "cihla": [(0.0, -0.42), (0.10, -0.40), (0.10, -0.22), (0.22, -0.18), (0.24, 0.02), (0.0, 0.04)],
    "moderni": [(0.0, -0.28), (0.07, -0.27), (0.07, 0.06), (0.0, 0.07)]}
PROFILY |= {"kostel": PROFILY["cinzak"], "hala": PROFILY["moderni"]}


def _spoj_hrany(hrany, blizko=0.02):
    """Navazující rovné hrany spojí do jedné."""
    klic = lambda bod: tuple(np.round(bod / 0.05).astype(int))
    zacatky = {}
    for i, (a, _, _) in enumerate(hrany):
        zacatky.setdefault(klic(a), []).append(i)
    smery = [(b - a) / np.linalg.norm(b - a) for a, b, _ in hrany]
    dalsi, ma_predchozi = {}, set()
    for i, (_, b, _) in enumerate(hrany):
        k = klic(b)
        for j in (j for x in (-1, 0, 1) for y in (-1, 0, 1) for h in (-1, 0, 1) for j in zacatky.get((k[0] + x, k[1] + y, k[2] + h), ())):
            if j != i and j not in ma_predchozi and np.abs(hrany[j][0] - b).max() < blizko and smery[i] @ smery[j] > 0.99995:
                dalsi[i] = j
                ma_predchozi.add(j)
                break
    vysledek = []
    for i in range(len(hrany)):
        if i not in ma_predchozi:
            j = i
            while j in dalsi:
                j = dalsi[j]
            vysledek.append((hrany[i][0], hrany[j][1], hrany[i][2]))
    return vysledek


def _rimsy(sit, dum, okoli, fasady, vlastni):
    """Římsa pod okapem: skutečná geometrie, aby dům měl obrys a vrhal stín."""
    profil = PROFILY.get(dum.styl)
    if profil is None:
        return 0
    hrany = []
    for fasada in fasady:
        for k in fasada:
            ring = np.asarray(shapely.geometry.polygon.orient(k.tvar).exterior.coords) if k.tvar.geom_type == "Polygon" else np.zeros((0, 2))
            for (u1, z1), (u0, z0) in zip(ring[:-1], ring[1:]):
                delka, stred = u1 - u0, np.array([(u0 + u1) / 2, (z0 + z1) / 2])
                if delka < 0.25 or abs(z1 - z0) > 0.12 * delka or stred[1] - dum.zem < min(4.2, dum.okap - 0.8):
                    continue
                nad = shapely.Point(stred[0] + k.posun, stred[1] + 0.25)
                if any(d.posun - 0.01 <= nad.x <= d.posun + d.sirka + 0.01 and d.tvar.contains(shapely.Point(nad.x - d.posun, nad.y)) for d in fasada):
                    continue
                a, b = k.do_prostoru(np.array([u0, u1]), np.array([z0, z1]))
                j = okoli.soused(*((a + b)[:2] / 2 + k.ven * 0.6))
                if j and j != vlastni and (okoli.okap[j] > 5.5 or okoli.zem[j] + okoli.okap[j] > stred[1] - 0.6):
                    continue
                hrany.append((a, b, k.ven))
    if not hrany:
        return 0
    hrany = _spoj_hrany(hrany)
    konce = np.array([x for a, b, _ in hrany for x in (a, b)])
    normaly = np.repeat(np.array([h[2] for h in hrany]), 2, 0)
    barva = _jas(dum.omitka, 0.82) if dum.styl in ("moderni", "hala") else (190, 182, 170) if dum.styl == "cihla" else _jas(dum.omitka, 1.0) * 0.45 + 130
    o, h = np.array(profil).T
    for i, (a, b, ven) in enumerate(hrany):
        smery, volny = [], []
        for konec in (2 * i, 2 * i + 1):
            sousedi = np.nonzero((np.abs(konce - konce[konec]).max(1) < 0.12) & (np.arange(len(konce)) // 2 != i))[0]
            m = ven
            if len(sousedi):
                n2 = normaly[sousedi[0]]
                if ven @ n2 > -0.3:         # pokos v rohu, aby římsy na sebe navázaly
                    m = (ven + n2) / (1 + ven @ n2)
            smery.append(m)
            volny.append(not len(sousedi))
        rada = [np.column_stack([p[:2] + np.outer(o, m), p[2] + h]) for p, m in zip((a, b), smery)]
        delka = np.linalg.norm(b - a)
        for q in range(len(profil) - 1):
            ctyr = np.array([rada[0][q], rada[1][q], rada[1][q + 1], rada[0][q + 1]])
            n = np.cross(ctyr[1] - ctyr[0], ctyr[3] - ctyr[0])
            if np.linalg.norm(n) < 1e-9:
                n = np.append(ven, 0.0)
            sit.pridej("omitka", ctyr, n / np.linalg.norm(n), [[0, q * .2], [delka, q * .2], [delka, q * .2 + .2], [0, q * .2 + .2]], [[0, 1, 2], [0, 2, 3]], barva)
        for r, je, strana in ((rada[0], volny[0], -1), (rada[1], volny[1], 1)):
            if je:
                t = _trojuhelniky(np.column_stack([o, h]))
                podel = (b - a) / delka * strana
                n0 = np.cross(r[t[0][1]] - r[t[0][0]], r[t[0][2]] - r[t[0][0]])
                sit.pridej("omitka", r, podel, np.column_stack([o, h]), t if n0 @ podel > 0 else t[:, ::-1], barva)
    return len(hrany)


# ---------------------------------------------------------------- střechy

def _sklon(o, troj):
    b = o.body[troj]
    n = np.cross(b[:, 1] - b[:, 0], b[:, 2] - b[:, 0]).sum(0)
    n /= np.linalg.norm(n)
    return n, np.degrees(np.arccos(np.clip(abs(n[2]), 0, 1)))


class _Snimek:
    def __init__(self, pilot, cesta):
        self.pilot, self.obr = pilot, np.asarray(Image.open(cesta).convert("RGB")).astype(float)
        self.krok = pilot.velikost_m / self.obr.shape[0]

    def barvy(self, body, troj):
        """Barvy letecké fotky v bodech rozesetých po ploše střechy."""
        v = np.array([[a, b, 5 - a - b] for a in range(1, 4) for b in range(1, 5 - a)]) / 5.0
        p = np.einsum("vk,tkd->tvd", v, body[troj][..., :2]).reshape(-1, 2)
        r = ((self.pilot.sever_0 + self.pilot.velikost_m - p[:, 1]) / self.krok).astype(int).clip(0, len(self.obr) - 1)
        s = ((p[:, 0] - self.pilot.vychod_0) / self.krok).astype(int).clip(0, len(self.obr) - 1)
        return self.obr[r, s]


def _barva_osvicene(barvy):
    """Typická barva osvětlené části: fotka má i stíny, které si Unreal spočítá sám."""
    if not len(barvy):
        return np.array([150.0, 120.0, 105.0])
    jas = barvy.mean(1)
    svetle = barvy[(jas >= np.percentile(jas, 45)) & (jas <= np.percentile(jas, 90))]
    return np.median(svetle if len(svetle) else barvy, 0)


def _strecha(sit, o, plochy, snimek):
    """Tašky, plech nebo lepenka podle sklonu a barvy na leteckém snímku."""
    skupiny = {}
    for z, k, troj in plochy:
        n, sklon = _sklon(o, troj)
        skupiny.setdefault("sikma" if sklon > SKLON_ROVNE else "rovna", []).append((z, k, troj, n))
    souhrn = {}
    for druh, kusy in skupiny.items():
        barva = _barva_osvicene(np.concatenate([snimek.barvy(o.body, t) for _, _, t, _ in kusy]))
        if druh == "rovna":
            material = "lepenka"
        else:
            cervena, modra, zelena = barva[0] / max(barva[2], 1), barva[2], barva[1]
            material = "taska" if cervena > 1.12 or barva.mean() < 105 else "plech"
            if material == "taska" and cervena > 1.12:      # letní opar na fotce barvu tašek trochu bere
                barva = barva.mean() * 0.9 + (barva - barva.mean()) * 1.35
        for z, k, troj, n in kusy:
            b = o.body[z:z + k]
            podel = np.array([-n[1], n[0], 0.0]) if np.hypot(*n[:2]) > 0.02 else np.array([1.0, 0, 0])
            podel /= np.linalg.norm(podel)
            nahoru = np.cross(n, podel)
            q = b - o.body[0]
            sit.pridej(material, b, n, np.column_stack([q @ podel, -(q @ nahoru)]), troj - z, barva.clip(35, 245).round())
        souhrn[material] = souhrn.get(material, 0) + len(kusy)
    return souhrn


# ---------------------------------------------------------------- vše dohromady

def _druhy_zabaged(pilot, okoli):
    """Druh budovy (kostel, škola…) ze ZABAGED podle překryvu půdorysů."""
    plochy = [p for p in nacti_plochy(pilot) if p["druh"] == "budova_zabaged"]
    strom = shapely.STRtree([p["geometrie"] for p in plochy])
    druhy = []
    for g in okoli.pudorysy:
        nej, nejvic = "", 0.4
        for j in strom.query(g) if not g.is_empty else []:
            podil = plochy[j]["geometrie"].intersection(g).area / max(g.area, 1e-6)
            if podil > nejvic:
                nej, nejvic = plochy[j].get("podtyp", ""), podil
        druhy.append(nej)
    return druhy


def _jine_barvy_sousedu(domy, okoli):
    """Dva domy vedle sebe nemají stejnou omítku."""
    strom = shapely.STRtree(okoli.pudorysy)
    for i, d in enumerate(domy):
        if d.styl != "cinzak" or okoli.pudorysy[i].is_empty:
            continue
        vedle = [domy[j].omitka for j in strom.query(okoli.pudorysy[i].buffer(1.0)) if j < i]
        for _ in range(8):
            if not any(np.array_equal(d.omitka, b) for b in vedle):
                break
            d.omitka = np.array(OMITKY[d.nahoda.integers(len(OMITKY))])


def postav(pilot, teren, budovy, linie, ortofoto):
    """Vrátí [(budova, {materiál: části})] a souhrn pro kontrolu. Domy sousedních čtverců jen stojí v okolí, postaví si je soused."""
    okoli, snimek = _Okoli(pilot, budovy, linie), _Snimek(pilot, ortofoto)
    druhy = _druhy_zabaged(pilot, okoli)
    stred = np.array(pilot.z_mistnich(pilot.start_x, pilot.start_y))
    domy = []
    for i, o in enumerate(budovy):
        strechy = [(z, k, t) for z, k, t, stena in o.kusy if not stena]
        plochy = [(np.abs(np.linalg.det(o.body[t][:, 1:, :2] - o.body[t][:, :1, :2])).sum() / 2, _sklon(o, t)[1]) for _, _, t in strechy]
        celkem = sum(p for p, _ in plochy)
        rovna = sum(p for p, s in plochy if s <= SKLON_ROVNE) / max(celkem, 1e-6)
        barva = _barva_osvicene(np.concatenate([snimek.barvy(o.body, t) for _, _, t in strechy])) if strechy else np.array([150.0, 120, 105])
        domy.append(_Dum(o, druhy[i], celkem, rovna, barva, np.hypot(*(o.stred - stred)) < 330))
    _jine_barvy_sousedu(domy, okoli)

    vysledek, souhrn = [], dict(styly={}, pole={}, strechy={}, rimsy=0)
    for i, (o, d) in enumerate(zip(budovy, domy)):
        if not patri(pilot, o):
            continue
        sit = _Sit(pilot)
        fasady = _spoj_do_fasad([_Kus(o, z, k, t) for z, k, t, stena in o.kusy if stena])
        # Vchod má dům do ulice na nejdelší stěně, dlouhé domy po 25 metrech. Do dvora vede nejvýš jeden.
        k_ulici = [_k_ulici(okoli, f, i + 1) for f in fasady]
        sirky = [_sirka(f) for f in fasady]
        hlavni = [max((j for j, u in enumerate(k_ulici) if u == strana), key=lambda j: sirky[j], default=-1) for strana in (True, False)]
        if hlavni[0] >= 0 and d.styl not in ("cinzak", "cihla"):
            hlavni[1] = -1
        for j, f in enumerate(fasady):
            vchodu = 0 if j not in hlavni else max(int(sirky[j] // 25), 1) if j == hlavni[0] else 1
            _fasada(sit, d, okoli, teren, f, i + 1, k_ulici[j], vchodu, souhrn["pole"])
        souhrn["rimsy"] += _rimsy(sit, d, okoli, fasady, i + 1)
        for m, n in _strecha(sit, o, [(z, k, t) for z, k, t, stena in o.kusy if not stena], snimek).items():
            souhrn["strechy"][m] = souhrn["strechy"].get(m, 0) + n
        souhrn["styly"][d.styl] = souhrn["styly"].get(d.styl, 0) + 1
        vysledek.append((o, sit.data))
    return vysledek, souhrn


def postav_ostatni(pilot, ostatni):
    """Mosty a zdi: beton s texturou v metrech."""
    vysledek = []
    for o in ostatni:
        sit = _Sit(pilot)
        for z, k, troj, _ in o.kusy:
            b, (n, _) = o.body[z:z + k], _sklon(o, troj)
            podel = np.array([-n[1], n[0], 0.0]) if np.hypot(*n[:2]) > 0.05 else np.array([1.0, 0, 0])
            podel /= np.linalg.norm(podel)
            q = b - o.body[0]
            sit.pridej("beton", b, n, np.column_stack([q @ podel, -(q @ np.cross(n, podel))]), troj - z, (74, 88, 48) if "zakryt" in o.atributy else (178, 174, 166))          # zem nad tunelem
        vysledek.append((o, sit.data))
    return vysledek
