"""Kamenické nářadí na historické stavby: zdi s okny, ostění, kružby, římsy, opěráky, fiály, střechy a sochy.

Samostatně se nespouští, používají ho skripty jednotlivých památek (katedrala.py).
Souřadnice jsou v metrech: x a y vodorovně, z nahoru. Barva je uložená v bodech modelu, souřadnice obrázku jsou v metrech.
"""
import sys
from pathlib import Path

import mapbox_earcut
import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box
from shapely.ops import unary_union

KOREN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOREN))
from pipeline import glb  # noqa: E402

HLADKE = np.cos(np.radians(38))         # plochy, které svírají menší úhel, vypadají jako oblé


def _jed(v):
    v = np.asarray(v, float)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def mnohouhelniky(g):
    if g.is_empty:
        return []
    if isinstance(g, Polygon):
        return [g]
    return [p for d in getattr(g, "geoms", []) for p in mnohouhelniky(d)]


def trojuhelniky(p):
    """Rozdělí mnohoúhelník s dírami na trojúhelníky. Vrátí body a trojúhelníky proti směru hodin."""
    kruhy = [np.asarray(r.coords)[:-1, :2] for r in [p.exterior, *p.interiors]]
    b = np.concatenate(kruhy).astype(float)
    t = mapbox_earcut.triangulate_float64(b, np.cumsum([len(k) for k in kruhy]).astype(np.uint32)).reshape(-1, 3).astype(int)
    a, c, d = b[t[:, 0]], b[t[:, 1]], b[t[:, 2]]
    s = (c[:, 0] - a[:, 0]) * (d[:, 1] - a[:, 1]) - (c[:, 1] - a[:, 1]) * (d[:, 0] - a[:, 0])
    t[s < 0] = t[s < 0][:, ::-1]
    return b, t[np.abs(s) > 1e-9]


class Dilo:
    """Sbírá plochy podle materiálu. `kolize` je hrubý tvar, do kterého se ve hře naráží."""

    def __init__(self, barvy):
        self.barvy, self.casti, self.kolize = barvy, {}, []

    def pridej(self, material, body, normaly, uv, troj, barva=None):
        b = np.asarray(body, float).reshape(-1, 3)
        if not len(troj):
            return
        n = np.broadcast_to(np.asarray(normaly, float), b.shape)
        c = np.broadcast_to(np.asarray(self.barvy[material] if barva is None else barva, float), b.shape)
        self.casti.setdefault(material, []).append((b, n, np.asarray(uv, float), np.asarray(troj, int), c))

    def pocet(self):
        return sum(len(c[3]) for casti in self.casti.values() for c in casti)

    def presun(self, funkce, od=None):
        """Projde body všech ploch (nebo jen těch přidaných po značce `od`) a posune je."""
        for m, casti in self.casti.items():
            for i in range((od or {}).get(m, 0), len(casti)):
                b, n, uv, t, c = casti[i]
                casti[i] = (*funkce(b, n), uv, t, c)

    def znacka(self):
        return {m: len(c) for m, c in self.casti.items()}

    def slozeno(self):
        """[(materiál, body, normály, uv, trojúhelníky, barvy)] pro glb.zapis: glTF má osu Y nahoru."""
        vysledek = []
        for m in sorted(self.casti):
            casti = self.casti[m]
            posun = np.cumsum([0] + [len(c[0]) for c in casti[:-1]])
            b, n, uv = (np.concatenate([c[i] for c in casti]) for i in range(3))
            t = np.concatenate([c[3] + p for c, p in zip(casti, posun)])
            barva = np.concatenate([c[4] for c in casti])
            vysledek.append((m, b[:, [0, 2, 1]] * [1, 1, -1], n[:, [0, 2, 1]] * [1, 1, -1], uv, t, barva.clip(0, 255).round()))
        return vysledek


def zapis(cil, modely):
    """modely: {název: Dilo}. Do kolizí se nepíše nic, ukládají se zvlášť."""
    hotove = {k: d.slozeno() for k, d in modely.items()}
    return glb.zapis(cil, hotove, dict.fromkeys(sorted({c[0] for casti in hotove.values() for c in casti}), (255, 255, 255)))


# ---------------------------------------------------------------- roviny a pláště

class Ram:
    """Svislá rovina zdi od bodu `a` k bodu `b`. Líc zdi je vpravo od směru chůze."""

    def __init__(self, a, b, z=0.0):
        self.a, d = np.asarray(a, float), np.subtract(b, a)
        self.delka, self.z = float(np.hypot(*d)), z
        self.u = d / self.delka
        self.n = np.array([self.u[1], -self.u[0]])

    def bod(self, u, z, hloubka=0.0):
        """`hloubka` míří dovnitř zdi."""
        u, z, h = np.broadcast_arrays(np.asarray(u, float), np.asarray(z, float), np.asarray(hloubka, float))
        p = self.a + u[..., None] * self.u - h[..., None] * self.n
        return np.concatenate([p, (z + self.z)[..., None]], -1)

    @property
    def normala(self):
        return np.array([*self.n, 0.0])


def plocha(d, material, ram, tvar, hloubka=0.0, barva=None, posun=0.0, rub=False, pasy=None):
    """Rovinná plocha v líci zdi. `pasy`: funkce výšky, která vrátí násobek barvy (zašpinění), plocha se kvůli ní rozřeže po výšce."""
    for p in mnohouhelniky(tvar):
        if p.area < 1e-5:
            continue
        kusy = [p]
        if pasy is not None:
            x0, z0, x1, z1 = p.bounds
            rezy = [z for z in pasy.vysky if z0 < z < z1]
            kusy = [k for a, b in zip([z0, *rezy], [*rezy, z1]) for k in mnohouhelniky(p.intersection(box(x0 - 1, a, x1 + 1, b)))] if rezy else [p]
        for k in kusy:
            b, t = trojuhelniky(k)
            c = np.asarray(d.barvy[material] if barva is None else barva, float)
            if pasy is not None:
                c = np.outer(pasy(b[:, 1] + ram.z), c)
            d.pridej(material, ram.bod(b[:, 0], b[:, 1], hloubka), -ram.normala if rub else ram.normala,
                     np.column_stack([b[:, 0] + posun, -(b[:, 1] + ram.z)]), t[:, ::-1] if rub else t, c)


def boky(d, material, ram, tvar, od, do, barva=None, ven=True):
    """Stěny kolem obrysu tvaru mezi dvěma hloubkami. `ven`: tvar vystupuje (kámen), jinak je to díra."""
    for p in mnohouhelniky(tvar):
        for i, kruh in enumerate([p.exterior, *p.interiors]):
            b = np.asarray(kruh.coords)[:, :2]
            if kruh.is_ccw != (i == 0):
                b = b[::-1]
            body = np.stack([ram.bod(b[:, 0], b[:, 1], do), ram.bod(b[:, 0], b[:, 1], od)])
            plast(d, material, body, barva, obrat=not ven)


def vytlac(d, material, ram, tvar, od, do, barva=None, posun=0.0, pasy=None):
    """Deska s lícem v hloubce `od` a boky až do hloubky `do`."""
    plocha(d, material, ram, tvar, od, barva, posun, pasy=pasy)
    boky(d, material, ram, tvar, od, do, barva)


def plast(d, material, kruhy, barva=None, zavreny=False, obrat=False, uv0=(0.0, 0.0), hladce=HLADKE):
    """Plášť mezi řadami bodů (řada × bod × 3). Mělké hrany vyhladí, ostré nechá."""
    P = np.asarray(kruhy, float)
    if zavreny:
        P = np.concatenate([P, P[:, :1]], 1)
    a, b, c, e = P[:-1, :-1], P[:-1, 1:], P[1:, 1:], P[1:, :-1]
    N = np.cross(c - a, e - b)
    velikost = np.linalg.norm(N, axis=-1)
    dobre = velikost > 1e-10
    N = N / np.maximum(velikost, 1e-12)[..., None]

    def hrana(di, dj):
        """Normála v rohu: průměr sousedních plošek, které svírají malý úhel."""
        s = N.copy()
        for i, j in ((di, 0), (0, dj), (di, dj)):
            Q = np.roll(N, (-i, -j), (0, 1))
            plati = np.ones(N.shape[:2], bool) & np.roll(dobre, (-i, -j), (0, 1))
            if i:
                plati[-1 if i > 0 else 0] = False
            if j and not zavreny:
                plati[:, -1 if j > 0 else 0] = False
            s += Q * (plati & ((Q * N).sum(-1) > hladce))[..., None]
        return _jed(s)
    rohy = np.stack([a, b, c, e], 2)
    norm = np.stack([hrana(-1, -1), hrana(-1, 1), hrana(1, 1), hrana(1, -1)], 2)
    su = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P, axis=1), axis=-1).max(0))]) + uv0[0]
    sv = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=-1).max(1))]) + uv0[1]
    U, W = np.meshgrid(su, sv)
    uv = np.stack([np.stack([X[:-1, :-1], X[:-1, 1:], X[1:, 1:], X[1:, :-1]], -1) for X in (U, W)], -1)
    vyber = dobre
    rohy, norm, uv = rohy[vyber].reshape(-1, 3), norm[vyber].reshape(-1, 3), uv[vyber].reshape(-1, 2)
    t = np.arange(len(rohy)).reshape(-1, 4)
    t = np.concatenate([t[:, [0, 1, 2]], t[:, [0, 2, 3]]])
    if obrat:
        t, norm = t[:, ::-1], -norm
    if barva is not None and np.ndim(barva) == 3:        # barva pro každý bod řady
        if zavreny:
            barva = np.concatenate([barva, barva[:, :1]], 1)
        barva = np.stack([barva[:-1, :-1], barva[:-1, 1:], barva[1:, 1:], barva[1:, :-1]], 2)[vyber].reshape(-1, 3)
    d.pridej(material, rohy, norm, uv, t, barva)


def rovina(d, material, body, barva=None, tloustka=0.0, diry=(), okraj=None, ven=None):
    """Rovinná plocha kdekoli v prostoru (střecha, deska). Líc je tam, odkud jdou body proti směru hodin, nebo na straně, kam míří `ven`. Obrázek leží podle spádu."""
    b = np.asarray(body, float)
    n = _jed(sum(np.cross(b[i], b[(i + 1) % len(b)]) for i in range(len(b))))
    if ven is not None and n @ np.asarray(ven, float) < 0:
        b, n = b[::-1], -n
    u = _jed(np.cross([0, 0, 1.0], n)) if np.hypot(*n[:2]) > 1e-3 else np.array([1.0, 0, 0])
    v = np.cross(n, u)
    o = b[0]
    tvar = Polygon(np.column_stack([(b - o) @ u, (b - o) @ v]), [np.column_stack([(np.asarray(k) - o) @ u, (np.asarray(k) - o) @ v]) for k in diry])
    for p in mnohouhelniky(tvar if tvar.is_valid else tvar.buffer(0)):
        q, t = trojuhelniky(p)
        d.pridej(material, o + q[:, :1] * u + q[:, 1:] * v, n, np.column_stack([q[:, 0] + o @ u, -(q[:, 1] + o @ v)]), t, barva)
        if tloustka:
            for i, kruh in enumerate([p.exterior, *p.interiors]):
                c = np.asarray(kruh.coords)
                if kruh.is_ccw != (i == 0):
                    c = c[::-1]
                h = o + c[:, :1] * u + c[:, 1:] * v
                plast(d, okraj or material, np.stack([h - n * tloustka, h]), barva)
            if tloustka > 0.05:
                d.pridej(okraj or material, o + q[:, :1] * u + q[:, 1:] * v - n * tloustka, -n, q, t[:, ::-1], barva)


def tahni(d, material, cesta, z, profil, zavrena=False, barva=None, cela=True):
    """Římsa: profil [(vyložení, výška)] odshora dolů tažený podél cesty, líc je vpravo. Rohy jsou na pokos."""
    c = np.asarray(cesta, float)
    if zavrena and np.allclose(c[0], c[-1]):
        c = c[:-1]
    s = _jed(np.roll(c, -1, 0) - c)
    n = np.column_stack([s[:, 1], -s[:, 0]])
    pred, po = np.roll(n, 1, 0), n.copy()
    if not zavrena:
        pred[0], po[-1] = n[0], n[-2]
    pokos = (pred + po) / np.maximum(1 + (pred * po).sum(1), 0.25)[:, None]
    p = np.asarray(profil, float)
    zz = np.broadcast_to(np.asarray(z, float), (len(c),))
    K = np.empty((len(c), len(p), 3))
    K[..., :2] = c[:, None] + pokos[:, None] * p[None, :, :1]
    K[..., 2] = zz[:, None] + p[None, :, 1]
    R = np.concatenate([K, K[:1]]) if zavrena else K
    plast(d, material, R.transpose(1, 0, 2), barva, obrat=True)
    if not zavrena and cela:
        for i, obrat in ((0, False), (-1, True)):
            tvar = Polygon(p)
            if not tvar.is_valid or tvar.area < 1e-5:
                continue
            q, t = trojuhelniky(tvar)
            body = np.empty((len(q), 3))
            body[:, :2], body[:, 2] = c[i] + pokos[i] * q[:, :1], zz[i] + q[:, 1]
            nn = np.array([*s[0 if i == 0 else -2], 0.0]) * (-1 if i == 0 else 1)
            a, b2, c2 = body[t[0]]
            if np.cross(b2 - a, c2 - a) @ nn < 0:
                t = t[:, ::-1]
            d.pridej(material, body, nn, q, t, barva)


def lista(d, material, ram, cesta, profil, barva=None, cela=True):
    """Lišta v ploše zdi podle čáry (vodorovně, svisle i do oblouku). cesta: [(podél zdi, výška)], profil: [(vyložení, posun doleva od směru čáry)] shora dolů."""
    c = np.asarray(cesta, float)
    s = _jed(np.diff(c, axis=0))
    s = np.vstack([s, s[-1:]])
    n = np.column_stack([-s[:, 1], s[:, 0]])
    pred = np.vstack([n[:1], n[:-1]])
    pokos = (pred + n) / np.maximum(1 + (pred * n).sum(1), 0.3)[:, None]
    p = np.asarray(profil, float)
    q = c[None] + pokos[None] * p[:, 1][:, None, None]
    plast(d, material, ram.bod(q[..., 0], q[..., 1], -p[:, :1]), barva, obrat=True)
    tvar = Polygon(p)
    if cela and len(p) > 2 and tvar.is_valid and tvar.area > 1e-5:      # uzavřené konce
        r, t = trojuhelniky(tvar)
        for i, z in ((0, -1), (-1, 1)):
            body = ram.bod(c[i, 0] + pokos[i, 0] * r[:, 1], c[i, 1] + pokos[i, 1] * r[:, 1], -r[:, 0])
            ven = np.array([*(ram.u * s[i, 0]), s[i, 1]]) * z
            a, b, e = body[t[0]]
            d.pridej(material, body, ven, r, t[:, ::-1] if np.cross(b - a, e - a) @ ven < 0 else t, barva)


def panely(d, material, ram, tvar, sloupce, z0, z1, hloubka=.07, barva=None, hlava=True):
    """Zeď se slepými gotickými panely: vpadlá svislá pole zakončená trojlistem. Vrátí nic, tvar vyplní celý."""
    pole = []
    for x, w in sloupce:
        pole.append(dil_okna(x, w, z0, z1 - w * .85) if hlava else box(x - w / 2, z0, x + w / 2, z1))
    pole = unary_union(pole).intersection(tvar.buffer(-.03)).simplify(.002)
    plocha(d, material, ram, tvar.difference(pole), 0, barva)
    boky(d, material, ram, pole, 0, hloubka, barva, ven=False)
    plocha(d, material, ram, pole, hloubka, barva)


def kvadr(d, material, stred, osa, delky, barva=None, dole=False):
    """Kvádr: `stred` dolní podstavy, `osa` směr délky (dx, dy), `delky` = (délka, šířka, výška)."""
    u = _jed(np.asarray(osa, float))
    v = np.array([-u[1], u[0]])
    a, b, h = delky
    r = [np.asarray(stred[:2]) + u * x * a / 2 + v * y * b / 2 for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    z = stred[2]
    for i in range(4):
        ram = Ram(r[i], r[(i + 1) % 4], z)
        plocha(d, material, ram, box(0, 0, ram.delka, h), barva=barva, posun=float(stred[0] + stred[1]))
    rovina(d, material, [(*p, z + h) for p in r], barva)
    if dole:
        rovina(d, material, [(*p, z) for p in r[::-1]], barva)


def hranol(d, material, pudorys, z0, z1, barva=None, vrch=True, pasy=None, spodek=False):
    """Svislé zdi nad půdorysem (body proti směru hodin), případně i vodorovný vrch."""
    p = np.asarray(pudorys, float)
    delka = 0.0
    for a, b in zip(p, np.roll(p, -1, 0)):
        if np.hypot(*(b - a)) < 1e-6:
            continue
        ram = Ram(a, b)
        plocha(d, material, ram, box(0, z0, ram.delka, z1), barva=barva, posun=delka, pasy=pasy)
        delka += ram.delka
    if vrch:
        rovina(d, material, [(*q, z1) for q in p], barva)
    if spodek:
        rovina(d, material, [(*q, z0) for q in p[::-1]], barva)


def mnohostran(stred, polomer, n, natoc=0.0):
    w = np.radians(natoc) + np.arange(n) * 2 * np.pi / n
    return np.column_stack([stred[0] + polomer * np.cos(w), stred[1] + polomer * np.sin(w)])


def jehlan(d, material, pudorys, z0, vrchol, barva=None):
    """Jehlan z půdorysu do špičky, hrany zůstanou ostré."""
    p = np.asarray(pudorys, float)
    for a, b in zip(p, np.roll(p, -1, 0)):
        rovina(d, material, [(*a, z0), (*b, z0), vrchol], barva)


def tocene(d, material, stred, profil, n=12, barva=None, osa=None):
    """Rotační těleso: profil [(poloměr, výška)] odspoda nahoru."""
    w = np.arange(n) * 2 * np.pi / n
    p = np.asarray(profil, float)
    K = np.stack([np.outer(p[:, 0], np.cos(w)), np.outer(p[:, 0], np.sin(w)), np.repeat(p[:, 1:], n, 1)], -1)
    if osa is not None:                                   # nakloněné těleso
        z = _jed(np.asarray(osa, float))
        x = _jed(np.cross([0, 0, 1.0] if abs(z[2]) < 0.9 else [1.0, 0, 0], z))
        K = K[..., :1] * x + K[..., 1:2] * np.cross(z, x) + K[..., 2:] * z
    plast(d, material, K + np.asarray(stred, float), barva, zavreny=True)


def boule(d, material, stred, polomery, n=8, m=5, barva=None):
    """Elipsoid, z kterého jsou listy krabů, kytky a koule na špičkách."""
    f = np.linspace(-np.pi / 2, np.pi / 2, m + 1)
    rx, ry, rz = np.broadcast_to(np.asarray(polomery, float), (3,))
    w = np.arange(n) * 2 * np.pi / n
    K = np.stack([rx * np.outer(np.cos(f), np.cos(w)), ry * np.outer(np.cos(f), np.sin(w)), np.repeat(rz * np.sin(f)[:, None], n, 1)], -1)
    plast(d, material, K + np.asarray(stred, float), barva, zavreny=True, hladce=0.2)


# ---------------------------------------------------------------- oblouky, ostění a kružby

class Oblouk:
    """Lomený oblouk: šířka, parapet, pata a vrchol na líci zdi. Odsazené obrysy mají stejné středy kružnic."""

    def __init__(self, stred, sirka, parapet, pata, vrchol, dilku=10):
        self.s, self.w, self.z0, self.zp, self.zv, self.dilku = stred, sirka, parapet, pata, vrchol, dilku
        pul, h = sirka / 2, vrchol - pata
        self.c = (h * h / pul - pul) / 2                  # vzdálenost středu kružnice od osy okna
        self.r = self.c + pul

    def body(self, dovnitr=0.0, zdvih=0.0):
        """Obrys zleva zdola přes vrchol doprava dolů, vždy stejný počet bodů."""
        r = self.r - dovnitr
        konec = np.arccos(np.clip(self.c / r, -1, 1))
        w = np.linspace(0, konec, self.dilku + 1)
        x, z = r * np.cos(w) - self.c, r * np.sin(w)
        pul = self.w / 2 - dovnitr
        prava = np.column_stack([x, z + self.zp])[::-1]
        leva = np.column_stack([-x, z + self.zp])
        dole = self.z0 + zdvih
        b = np.concatenate([[[-pul, dole]], leva, prava[1:], [[pul, dole]]])
        return b + [self.s, 0]

    def tvar(self, dovnitr=0.0, zdvih=0.0):
        return Polygon(self.body(dovnitr, zdvih))


def osteni(d, material, ram, oblouk, profil, barva=None, parapet=None):
    """Zešikmené a profilované ostění. profil: [(odsazení dovnitř, hloubka)] od líce ke sklu, parapet se zvedá s hloubkou."""
    kruhy = []
    for dovnitr, hloubka in profil:
        b = oblouk.body(dovnitr, hloubka * (parapet if parapet is not None else 1.1))
        kruhy.append(ram.bod(b[:, 0], b[:, 1], hloubka))
    K = np.asarray(kruhy)
    plast(d, material, K, barva, obrat=True)
    # šikmý parapet mezi prvním a posledním obrysem
    a, b = K[0][[0, -1]], K[-1][[0, -1]]
    rovina(d, material, [a[0], a[1], b[1], b[0]], barva)


def _nej(shapes):
    return unary_union([s for s in shapes if s is not None and not s.is_empty])


def lalok(x, z, r, n, natoc=90.0, spicaty=0.0):
    """Trojlist, čtyřlist… z kruhů."""
    w = np.radians(natoc) + np.arange(n) * 2 * np.pi / n
    vzd, kruh = (r * 0.5, r * 0.5) if n > 3 else (r * 0.48, r * 0.53)
    g = unary_union([Point(x + vzd * np.cos(q), z + vzd * np.sin(q)).buffer(kruh, 7) for q in w] + [Point(x, z).buffer(r * 0.35, 6)])
    if spicaty:
        g = unary_union([g] + [Polygon([(x + r * .75 * np.cos(q - .28), z + r * .75 * np.sin(q - .28)), (x + r * (1 + spicaty) * np.cos(q), z + r * (1 + spicaty) * np.sin(q)),
                                        (x + r * .75 * np.cos(q + .28), z + r * .75 * np.sin(q + .28))]) for q in w])
    return g


def sitka(x, z, sirka, vyska, hrot=.42):
    """Oko síťové kružby: špičatý ovál se dvěma nosy."""
    a, b = sirka / 2, vyska / 2
    r = (a * a + b * b) / (2 * a)
    g = Point(x - r + a, z).buffer(r, 24).intersection(Point(x + r - a, z).buffer(r, 24))
    nosy = [Polygon([(x + s * a * 1.1, z - a * .55), (x + s * a * hrot, z), (x + s * a * 1.1, z + a * .55)]) for s in (1, -1)]
    return g.difference(unary_union(nosy))


def mechyr(x, z, r, delka, uhel):
    """Plamének: kruh, který se táhne do zahnuté špičky. Uhel je směr špičky."""
    t = np.linspace(0, 1, 9)
    stred = np.column_stack([t * delka, 0.22 * delka * t ** 2])
    kusy = [Point(*p).buffer(max(r * (1 - q) ** 0.8, 0.004), 6) for p, q in zip(stred, t)]
    g = unary_union([a.union(b).convex_hull for a, b in zip(kusy, kusy[1:])])
    return affinity.translate(affinity.rotate(g, uhel, origin=(0, 0)), x, z)


def dil_okna(x, sirka, z0, z1, hlava="trojlist"):
    """Jeden svislý díl okna mezi pruty, nahoře s trojlistým nebo hrotitým záklenkem. z1 = pata záklenku."""
    w = sirka
    rovne = box(x - w / 2, z0, x + w / 2, z1)
    if hlava == "trojlist":
        return unary_union([rovne, Point(x - w * .235, z1 + w * .04).buffer(w * .265, 7), Point(x + w * .235, z1 + w * .04).buffer(w * .265, 7),
                            Point(x, z1 + w * .40).buffer(w * .27, 7), Polygon([(x - w * .2, z1 + w * .5), (x + w * .2, z1 + w * .5), (x, z1 + w * .82)])])
    return unary_union([rovne, Oblouk(x, w, z1 - .1, z1, z1 + w * .9, 7).tvar()])


def kruzba(d, ram, oblouk, dovnitr, zdvih, hloubka, tvary, prut=0.11, tlouska=0.17, material="kamen", barva=None, sklo="sklo", vystup=0.07, zeleza=1.05, barva_skla=None, zevnitr=None):
    """Kamenná síť okna. `tvary` jsou otvory v pořadí důležitosti, zbylá místa se prolomí sama. Vrátí obrys skla. Do seznamu `zevnitr` zapíše tvar kamene, skla a hloubky pro pohled zevnitř."""
    otvor = oblouk.tvar(dovnitr, zdvih)
    if not otvor.is_valid:
        otvor = otvor.buffer(0)
    uvnitr, hotovo = otvor.buffer(-prut * .55, join_style=2), []
    for t in tvary:
        t = t.intersection(uvnitr)
        if hotovo:
            t = t.difference(_nej(hotovo).buffer(prut, 5))
        t = t.buffer(-.012).buffer(.012, 5)
        hotovo += [p for p in mnohouhelniky(t) if p.area > .01]
    zbytek = uvnitr.difference(_nej(hotovo).buffer(prut * .85, 5)).buffer(-.028).buffer(.028, 5)
    od = min(p.bounds[3] for p in hotovo) - .35 if hotovo else oblouk.zp           # svislé pruty zůstanou celé
    hotovo += [p for p in mnohouhelniky(zbytek) if p.area > .014 and p.bounds[1] > od]
    diry = _nej(hotovo).simplify(.0035)
    kamen = otvor.difference(diry)
    vytlac(d, material, ram, kamen, hloubka, hloubka + tlouska, barva)
    if vystup:
        vytlac(d, material, ram, kamen.buffer(-prut * .27, join_style=2).simplify(.003), hloubka - vystup, hloubka, barva)
    if zevnitr is None:
        plocha(d, sklo, ram, otvor, hloubka + tlouska * .55, barva_skla)
    else:                                                 # sklo z jednotlivých střepů vyrobí strepy.py, vitráž doplní vnitřek stavby do `uvnitr`
        zevnitr.append(dict(ram=ram, oblouk=oblouk, kraj=dovnitr, zdvih=zdvih, kamen=kamen, diry=diry, sklo=otvor, lic=hloubka, rub=hloubka + tlouska, lic_skla=hloubka + tlouska * .55 + .012,
                            zeleza=zeleza, barva_skla=barva_skla, uvnitr={}))
    if zeleza:                                            # vodorovná železa, na kterých drží olovo
        x0, z0, x1, z1 = otvor.bounds
        for z in np.arange(z0 + zeleza, z1 - .3, zeleza):
            c = LineString([(x0 - .1, z), (x1 + .1, z)]).buffer(.017, cap_style=2).intersection(diry)
            vytlac(d, "zelezo", ram, c, hloubka + tlouska * .3, hloubka + tlouska * .55)
    return otvor


def lem(oblouk, sire, ozub=0.42, vyska=0.62, dilku=14):
    """Tesané kvádry kolem okna: oblouk z klenáků, po stranách střídavě delší a kratší kámen."""
    ven = Oblouk(oblouk.s, oblouk.w + 2 * sire, oblouk.z0, oblouk.zp, oblouk.zp + np.sqrt(max((oblouk.r + sire) ** 2 - oblouk.c ** 2, .01)), dilku).tvar()
    kusy, z, i = [ven], oblouk.z0, 0
    while z < oblouk.zp - .2:
        v = min(vyska, oblouk.zp - z)
        if i % 2:
            kusy.append(box(oblouk.s - oblouk.w / 2 - ozub, z, oblouk.s + oblouk.w / 2 + ozub, z + v))
        z, i = z + v, i + 1
    return unary_union(kusy)


# ---------------------------------------------------------------- římsy, opěráky, fiály

def rimsa(vylozeni, vyska, okap=True):
    """Profil římsy odshora: šikmá horní plocha, výžlabek a okapní hrana. (vyložení, výška od spodku)"""
    v, h = vylozeni, vyska
    vrch = [(0, h), (v * .55, h * .62), (v, h * .34), (v, h * .16)]
    w = np.linspace(0, np.pi / 2, 5)
    zlab = [(v * .94 - v * .62 * np.sin(q), h * (.16 - .16 * (1 - np.cos(q)))) for q in w] if okap else [(v * .5, 0)]
    return np.array(vrch + zlab + [(v * .22, -h * .12), (0, -h * .2)])


def hlavni_rimsa(vylozeni, vyska):
    """Profil korunní římsy odshora: deska, výžlabek, oblounek."""
    v, h = vylozeni, vyska
    w = np.linspace(0, np.pi / 2, 7)
    vyzlabek = [(v * (.92 - .62 * np.sin(q)), h * (.62 - .40 * (1 - np.cos(q)))) for q in w]
    oblounek = [(v * (.18 + .10 * np.cos(q)), h * (.11 + .09 * np.sin(q))) for q in np.linspace(np.pi / 2, -np.pi / 2, 6)]
    return np.array([(0, h), (v, h), (v, h * .72), (v * .92, h * .70)] + vyzlabek + oblounek + [(0, 0)])


class Smer:
    """Místo na zdi a směr kolmo ven: pomůcka pro opěráky. bod(r, t) = r metrů ven, t metrů doprava při pohledu na zeď zvenku."""

    def __init__(self, stred, ven):
        self.s = np.asarray(stred, float)
        self.n = _jed(np.asarray(ven, float))
        self.t = np.array([-self.n[1], self.n[0]])

    def bod(self, r, t):
        return self.s + self.n * r + self.t * t


def kytka(d, material, misto, r, vyska, barva=None):
    """Křížová kytka na špičce: dřík, dvě patra listů a poupě."""
    x, y, z = misto
    tocene(d, material, (x, y, z), [(r * .34, -r * .4), (r * .26, vyska * .28), (r * .42, vyska * .33), (r * .24, vyska * .38), (r * .2, vyska * .7)], 8, barva)
    for k, (v, s) in enumerate(((.50, 1.0), (.78, .66))):
        for i in range(4):
            w = np.pi / 2 * i + np.pi / 4
            boule(d, material, (x + np.cos(w) * r * .62 * s, y + np.sin(w) * r * .62 * s, z + vyska * v), (r * .44 * s, r * .44 * s, r * .36 * s), 7, 4, barva)
    boule(d, material, (x, y, z + vyska * .93), (r * .3, r * .3, vyska * .11), 8, 5, barva)


def krabi(d, material, od, do, ven, pocet, r, barva=None):
    """Řada krabů (kamenných lístků) po hraně."""
    od, do = np.asarray(od, float), np.asarray(do, float)
    n = _jed(np.asarray(ven, float))
    for i in range(pocet):
        p = od + (do - od) * (i + .6) / pocet + n * r * .55
        q = r * (1 - .35 * i / max(pocet, 1))
        boule(d, material, p + [0, 0, q * .35], (q * .62 + abs(n[0]) * q * .3, q * .62 + abs(n[1]) * q * .3, q * .5), 7, 4, barva)
        boule(d, material, p - [0, 0, q * .12], (q * .4, q * .4, q * .55), 6, 3, barva)


def fiala(d, stred, sirka, z0, z1, z2, osa=(1, 0), material="kamen", barva=None, krabu=5, dno=False):
    """Fiála: čtyřboký dřík s výklenky, štítky a jehlanec s kraby a kytkou. z1 = pata jehlance, z2 = vrchol."""
    u = _jed(np.asarray(osa, float))
    v = np.array([-u[1], u[0]])
    s = np.asarray(stred, float)[:2]
    a = sirka / 2
    roh = lambda q: [s + u * i * q + v * j * q for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    vyska_stitu = sirka * 1.25
    p = roh(a)
    for i in range(4):
        ram = Ram(p[i], p[(i + 1) % 4])
        licni = box(0, z0, ram.delka, z1)
        vyklenek = Oblouk(a, sirka * .62, z0 + sirka * .3, z1 - sirka * .75, z1 - sirka * .1, 6)
        if z1 - z0 > sirka * 1.7:
            o = vyklenek.tvar()
            plocha(d, material, ram, licni.difference(o), 0, barva)
            boky(d, material, ram, o, 0, sirka * .1, barva, ven=False)
            plocha(d, material, ram, o, sirka * .1, barva)
        else:
            plocha(d, material, ram, licni, 0, barva)
        stit = Polygon([(-sirka * .1, z1), (sirka * 1.1, z1), (a, z1 + vyska_stitu)])
        vytlac(d, material, ram, stit, -sirka * .12, sirka * .3, barva)
        krabi(d, material, ram.bod(-sirka * .05, z1 + sirka * .1, -sirka * .06), ram.bod(a, z1 + vyska_stitu, -sirka * .06), [*(-ram.u), .6], 2, sirka * .13, barva)
        krabi(d, material, ram.bod(sirka * 1.05, z1 + sirka * .1, -sirka * .06), ram.bod(a, z1 + vyska_stitu, -sirka * .06), [*ram.u, .6], 2, sirka * .13, barva)
        boule(d, material, ram.bod(a, z1 + vyska_stitu + sirka * .1, -sirka * .06), (sirka * .13,) * 3, 7, 4, barva)
    q = roh(a * .8)
    spic = np.array([*s, z2 - sirka * .55])
    jehlan(d, material, q, z1, spic, barva)
    for r in q:
        krabi(d, material, [*(r + (s - r) * .16), z1 + (z2 - z1) * .24], spic - [0, 0, (z2 - z1) * .06], [*(r - s), .15], krabu, sirka * .16, barva)
    kytka(d, material, spic - [0, 0, sirka * .2], sirka * .30, sirka * .95, barva)
    if dno:
        rovina(d, material, [(*r, z0) for r in p[::-1]], barva)


def operak(d, smer, sirka, stupne, vrch, material="kvadry", tesany="kamen", z0=-1.0, barva=None, barva_tes=None, pasy=None, rimsy=True, zapust=0.5, rimsa_v=0.13, hrubka=0.24):
    """Odstupňovaný opěrák. stupne: [(vyložení, horní hrana, sklon šikmé plochy)], vrch: ("sikmy", výška u zdi, kam až pokračuje za líc zdi), ("stit", výška štítku, kytka), ("sikmy_stit", výška štítku, vzdálenost od zdi, výška okapu u zdi), ("jehlan", výška) nebo ("plochy",)."""
    w = sirka / 2
    # silueta z boku: r = vzdálenost od zdi, z = výška
    body, dole = [(-zapust, z0)], z0
    celni, sikme = [], []
    for i, (r, z, *sklon) in enumerate(stupne):
        body += [(r, dole), (r, z)]
        celni.append((r, dole, z))
        dalsi = stupne[i + 1][0] if i + 1 < len(stupne) else None
        if dalsi is not None:
            h = z + (r - dalsi) * (sklon[0] if sklon else 1.5)
            stitek = len(sklon) > 1
            sikme.append((r, z, dalsi, h, stitek, sklon[1] if stitek else 0))
            dole = z if stitek else h
    r, z = stupne[-1][:2]
    if vrch[0] == "sikmy":
        kam = vrch[2] if len(vrch) > 2 else 0.0           # u nárožních opěráků leží zeď až za rohem
        konec = (kam, vrch[1] - kam * (vrch[1] - z) / max(r, .01))
        body += [konec, (-zapust, konec[1])]
    else:
        body.append((-zapust, z))
    # za štítkem pokračuje užší stupeň svisle
    bok = Polygon(body).buffer(0)
    levy, pravy = Ram(smer.bod(0, -w), smer.bod(1, -w)), Ram(smer.bod(1, w), smer.bod(0, w))
    plocha(d, material, levy, bok, barva=barva, pasy=pasy)
    plocha(d, material, pravy, affinity.scale(bok, -1, 1, origin=(0.5, 0)), barva=barva, posun=.31, pasy=pasy)
    for r, zd, zh in celni:
        ram = Ram(smer.bod(r, -w), smer.bod(r, w))
        plocha(d, material, ram, box(0, zd, sirka, zh), barva=barva, posun=r, pasy=pasy)
    for r, z, dalsi, h, stitek, kyt in sikme:
        if stitek:
            stitova_strecha(d, smer, sirka, dalsi - .02, r, z, h - z if h - z > .2 else sirka * .85, kyt, material, tesany, barva, barva_tes)
        elif r - dalsi > .1:
            deska(d, smer, w, (r, z), (dalsi, h), tesany, barva_tes)
        elif r > dalsi:                                   # nepatrný ústupek je jen zkosený
            rovina(d, tesany, [(*smer.bod(r, -w), z), (*smer.bod(r, w), z), (*smer.bod(dalsi, w), h), (*smer.bod(dalsi, -w), h)], barva_tes, ven=(0, 0, 1))
    r, z = stupne[-1][:2]
    if vrch[0] == "sikmy":
        deska(d, smer, w, (r, z), konec, tesany, barva_tes)
    elif vrch[0] == "stit":
        stitova_strecha(d, smer, sirka, -zapust, r, z, vrch[1], vrch[2] if len(vrch) > 2 else 0, material, tesany, barva, barva_tes)
    elif vrch[0] == "sikmy_stit":                         # štítek, jehož hřeben stoupá ke zdi
        _, vyska, kde, vys = vrch
        ra, rb = r + .07, kde
        o = .06
        for z_ in (1, -1):
            H = [(*smer.bod(ra, z_ * (w + o)), z), (*smer.bod(ra, 0), z + vyska), (*smer.bod(rb, 0), vys + vyska), (*smer.bod(rb, z_ * (w + o)), vys)]
            rovina(d, tesany, H if z_ < 0 else H[::-1], barva_tes, .09)
        ram = Ram(smer.bod(r, -w), smer.bod(r, w))
        plocha(d, material, ram, Polygon([(0, z), (sirka, z), (w, z + vyska)]), barva=barva)
        for ram_, strana in ((levy, 1), (pravy, -1)):
            t = Polygon([(rb, z), (r, z), (rb, vys)])
            plocha(d, material, ram_, t if strana > 0 else affinity.scale(t, -1, 1, origin=(0.5, 0)), barva=barva)
    elif vrch[0] == "jehlan":                             # nízká valbová stříška
        o, h = .10, vrch[1]
        A, B, C, D = [(*smer.bod(x, y), z) for x, y in ((-zapust, -w - o), (r + o, -w - o), (r + o, w + o), (-zapust, w + o))]
        E, F = (*smer.bod(-zapust, 0), z + h), (*smer.bod(max(r - w, -zapust + .1), 0), z + h)
        for body in ((A, B, F, E), (B, C, F), (C, D, E, F)):
            rovina(d, tesany, body, barva_tes, .06, ven=(0, 0, 1))
    if rimsy:
        for i, (r, z, *_) in enumerate(stupne[:-1] if vrch[0] in ("sikmy", "plochy") else stupne):
            tahni(d, tesany, [smer.bod(-.05, -w), smer.bod(r, -w), smer.bod(r, w), smer.bod(-.05, w)], z - hrubka * .8, rimsa(rimsa_v, hrubka), barva=barva_tes)


def deska(d, smer, w, spodni, horni, material, barva=None, presah=.05, tloustka=.09):
    """Šikmá krycí deska opěráku."""
    (r1, z1), (r2, z2) = spodni, horni
    s = _jed([r2 - r1, z2 - z1])
    r1, z1 = r1 - s[0] * presah * 1.5, z1 - s[1] * presah * 1.5
    o = np.array([s[1], -s[0]]) * .05                     # kousek nad zdivem
    o = o if o[1] > 0 else -o
    w = w + presah
    rovina(d, material, [(*smer.bod(r1 + o[0], -w), z1 + o[1]), (*smer.bod(r1 + o[0], w), z1 + o[1]), (*smer.bod(r2 + o[0], w), z2 + o[1]), (*smer.bod(r2 + o[0], -w), z2 + o[1])],
           barva, tloustka)


def stitova_strecha(d, smer, sirka, od, do, z, vyska, kyt=0, material="kvadry", tesany="kamen", barva=None, barva_tes=None, presah=.08):
    """Sedlová stříška opěráku se štítem dopředu. od/do = vzdálenosti od zdi."""
    w = sirka / 2
    ram = Ram(smer.bod(do, -w), smer.bod(do, w))
    plocha(d, material, ram, Polygon([(0, z), (sirka, z), (w, z + vyska)]), barva=barva)
    k = vyska / w
    for s in (1, -1):
        r = (w + presah) * s
        body = [(*smer.bod(do + presah, r), z - presah * k + .06), (*smer.bod(do + presah, 0), z + vyska + .06), (*smer.bod(od, 0), z + vyska + .06), (*smer.bod(od, r), z - presah * k + .06)]
        rovina(d, tesany, body, barva_tes, .1, ven=(0, 0, 1))
    if kyt:
        kytka(d, tesany, (*smer.bod(do - .05, 0), z + vyska), kyt * .28, kyt, barva_tes)


# ---------------------------------------------------------------- střechy, věžičky, sochy

def hreben(d, material, a, b, r=.11, barva=None, n=8):
    """Oblý hřeben nebo nároží mezi dvěma body."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    s = _jed(b - a)
    x = _jed(np.cross(s, [0, 0, 1.0]))
    y = np.cross(x, s)
    w = np.linspace(-np.pi / 2, np.pi * 1.5, n + 4)
    K = np.stack([p + np.outer(np.cos(w), x) * r + np.outer(np.sin(w), y) * r for p in (a, b)])
    plast(d, material, K, barva, obrat=True)


def trubka(d, material, body, r, n=8, barva=None):
    """Okapový svod, zábradlí nebo drát podle lomené čáry."""
    p = np.asarray(body, float)
    s = _jed(np.gradient(p, axis=0)) if len(p) > 2 else np.repeat(_jed(p[1:] - p[:1]), 2, 0)
    ref = np.array([0, 0, 1.0]) if np.abs(s[:, 2]).max() < .9 else np.array([1.0, .02, 0]) if np.abs(s[:, 0]).max() < .9 else np.array([0.02, 1.0, 0])
    x = _jed(np.cross(s, ref))
    y = np.cross(s, x)
    w = np.arange(n) * 2 * np.pi / n
    K = p[:, None] + (np.cos(w)[None, :, None] * x[:, None] + np.sin(w)[None, :, None] * y[:, None]) * r
    plast(d, material, K, barva, zavreny=True, hladce=0.2)
    if np.linalg.norm(p[0] - p[-1]) > 1e-6:                # uzavřené konce
        t = np.array([[0, i, i + 1] for i in range(1, n - 1)])
        for i, z in ((0, -1), (-1, 1)):
            a, b, e = K[i][t[0]]
            d.pridej(material, K[i], s[i] * z, np.column_stack([np.cos(w), np.sin(w)]) * r, t if np.cross(b - a, e - a) @ s[i] * z > 0 else t[:, ::-1], barva)


def vikyr(d, misto, ven, sirka, hloubka, vyska, spicka, strecha="bridlice", stena="drevo", tma="tma", barva=None, barva_steny=None):
    """Vikýřek s jehlancovou stříškou a makovičkou. misto = střed čela dole, hloubka jde do střechy."""
    s = Smer(misto[:2], ven)
    z = misto[2]
    w = sirka / 2
    p = [s.bod(-hloubka, w), s.bod(-hloubka, -w), s.bod(0, -w), s.bod(0, w)]
    for i in (1, 2, 3):
        ram = Ram(p[i], p[(i + 1) % 4])
        plocha(d, stena, ram, box(0, z - .6, ram.delka, z + vyska), barva=barva_steny)
    ram = Ram(p[2], p[3])
    otvor = box(sirka * .2, z + vyska * .18, sirka * .8, z + vyska * .84)
    plocha(d, tma, ram, otvor, -.015)
    o = sirka * .16
    q = [s.bod(-hloubka - o, w + o), s.bod(-hloubka - o, -w - o), s.bod(o, -w - o), s.bod(o, w + o)]
    stred = s.bod(-hloubka / 2, 0)
    q2 = [stred + (np.asarray(a) - stred) * .55 for a in q]
    h1 = z + vyska + (spicka - vyska) * .24
    for i in range(4):
        j = (i + 1) % 4
        rovina(d, strecha, [(*q[i], z + vyska - .05), (*q[j], z + vyska - .05), (*q2[j], h1), (*q2[i], h1)], barva)
        rovina(d, strecha, [(*q2[i], h1), (*q2[j], h1), (*stred, z + spicka)], barva)
    rovina(d, stena, [(*a, z + vyska - .05) for a in q[::-1]], barva_steny)
    tocene(d, "zelezo", (*stred, z + spicka - .12), [(.025, 0), (.018, .3), (.07, .36), (.07, .44), (.012, .5), (.004, .95)], 6)


def sanktusnik(d, stred, z0, z_rimsa, z_spicka, r, stena="plech", strecha="bridlice", korouhev=True, n=6, barva=None, natoc=0.0, barva_steny=None):
    """Štíhlá věžička na hřebeni: sokl, zvonicové patro s okny, okřídlená stříška, makovice a korouhvička."""
    x, y = stred
    p = mnohostran(stred, r, n, natoc)
    vyska_oken = min(1.55, (z_rimsa - z0) * .45)
    for i in range(n):
        ram = Ram(p[i], p[(i + 1) % n])
        w = ram.delka
        o = Oblouk(w / 2, w * .5, z_rimsa - vyska_oken - .25, z_rimsa - .25 - w * .42, z_rimsa - .22, 6)
        plocha(d, stena, ram, box(0, z0 - 1.6, w, z_rimsa).difference(o.tvar()), barva=barva_steny)
        boky(d, stena, ram, o.tvar(), 0, .14, barva_steny, ven=False)
        plocha(d, "tma", ram, o.tvar(), .14)
    okruh = np.vstack([p, p[:1]])
    tahni(d, stena, okruh, z_rimsa - vyska_oken - .55, rimsa(.09, .16), True, barva_steny)
    tahni(d, stena, okruh, z_rimsa - .12, hlavni_rimsa(.2, .2), True, barva_steny)
    patra = [(r * 1.42, z_rimsa + .02), (r * .98, z_rimsa + (z_spicka - z_rimsa) * .11), (r * .62, z_rimsa + (z_spicka - z_rimsa) * .27), (r * .1, z_spicka)]
    for (ra, za), (rb, zb) in zip(patra, patra[1:]):
        A, B = mnohostran(stred, ra, n, natoc), mnohostran(stred, rb, n, natoc)
        for i in range(n):
            j = (i + 1) % n
            rovina(d, strecha, [(*A[i], za), (*A[j], za), (*B[j], zb), (*B[i], zb)], barva)
    rovina(d, stena, [(*q, z_rimsa + .02) for q in mnohostran(stred, r * 1.42, n, natoc)[::-1]], barva_steny)
    makovice(d, (x, y, z_spicka - .1), .16, 1.9, korouhev)


def makovice(d, misto, r, vyska, korouhev=False, kriz=False, material="zlato"):
    """Pozlacená koule s tyčí, křížem nebo korouhvičkou."""
    x, y, z = misto
    tocene(d, material, misto, [(r * .3, 0), (r * .3, r * .6), (r * .75, r * .75), (r * .3, r * .95)], 8)
    boule(d, material, (x, y, z + r * 1.8), r, 12, 8)
    tocene(d, "zelezo" if not kriz else material, (x, y, z + r * 2.6), [(r * .16, 0), (r * .1, vyska)], 6)
    if korouhev:
        ram = Ram((x, y), (x + .8, y + .6))
        t = Polygon([(.03, 0), (.55, .06), (.75, .2), (.5, .25), (.68, .42), (.03, .38)])
        t = affinity.translate(t, 0, z + r * 2.6 + vyska * .55)
        plocha(d, material, ram, t, -.006)
        plocha(d, material, ram, t, .006, rub=True)
    if kriz:
        h = vyska
        for osa, delka, zz in (((0, 1), h * .62, z + r * 2.6 + h * .58), ((0, 1), h * .3, z + r * 2.6 + h * .8)):
            kvadr(d, material, (x, y, zz - r * .16), osa, (delka, r * .3, r * .3), dole=True)
        kvadr(d, material, (x, y, z + r * 2.6), (0, 1), (r * .3, r * .3, h))


def socha(d, misto, ven, vyska, material="kamen", barva=None, seminko=1, plna=True, plast_barva=None, plet=None, vlasy=None, lem=None, vous=True):
    """Postava v říze z kamene: záhyby, ruce u těla, hlava s vousem. misto = střed podstavce nahoře.
    Malovaná socha má plášť (plast_barva), tvář a ruce (plet), vlasy a materiál zlatého lemu pláště (lem)."""
    r = np.random.default_rng(seminko)
    s = Smer((0, 0), ven)
    h = vyska
    urovne = np.array([0, .02, .10, .25, .42, .55, .66, .74, .80, .835, .85])
    sire = np.array([.185, .19, .165, .15, .145, .135, .148, .155, .13, .06, .045])
    hloubky = np.array([.15, .155, .135, .12, .115, .11, .115, .11, .09, .05, .045])
    n = 28
    w = np.arange(n) * 2 * np.pi / n
    faze = r.uniform(0, 6, 3)
    K = []
    for i, (u, a, b) in enumerate(zip(urovne, sire, hloubky)):
        zahyb = 1 + (.10 * np.sin(7 * w + faze[0] + u * 3) + .06 * np.sin(11 * w + faze[1] - u * 5)) * np.clip((.7 - u) / .55, 0, 1) + .03 * np.sin(5 * w + u * 14) * (u < .8)
        q = np.column_stack([np.cos(w) * a * zahyb * h, np.sin(w) * b * zahyb * h])
        naklon = .02 * h * np.sin(u * 4)
        xy = np.outer(q[:, 0] + naklon, s.t) + np.outer(q[:, 1], s.n)
        K.append(np.column_stack([xy, np.full(n, u * h)]))
    K = np.asarray(K) + np.asarray(misto, float)
    plast(d, material, K, barva, zavreny=True, obrat=True, hladce=0.1)
    m = np.asarray(misto, float)
    hl = lambda t, v, z: m + np.array([*(s.t * t * h + s.n * v * h), z * h])
    kuze = barva if plet is None else plet
    ucesy = barva if vlasy is None else vlasy
    boule(d, material, hl(.012, .012, .915), (.052 * h, .052 * h, .072 * h), 14, 9, kuze)           # hlava
    if plet is None:
        boule(d, material, hl(.012, -.012, .925), (.062 * h, .062 * h, .062 * h), 12, 7, barva)     # vlasy
    else:
        boule(d, material, hl(.012, -.010, .938), (.060 * h, .060 * h, .058 * h), 14, 8, ucesy)
        if not vous:
            boule(d, material, hl(.012, -.022, .920), (.076 * h, .070 * h, .092 * h), 14, 9, plast_barva)          # rouška přes hlavu
    if vous and plet is None:
        boule(d, material, hl(.012, .045, .872), (.034 * h, .034 * h, .05 * h), 9, 6, barva)
    elif vous:
        boule(d, material, hl(.012, .044, .858), (.029 * h, .024 * h, .034 * h), 10, 6, ucesy)
    if plet is not None:
        boule(d, material, hl(.012, .066, .915), (.009 * h, .013 * h, .019 * h), 6, 5, kuze)        # nos
        boule(d, material, hl(.012, .052, .935), (.032 * h, .017 * h, .008 * h), 8, 4, np.asarray(kuze) * .82)          # obočí
    if plast_barva is not None:                           # plášť přes ramena, vpředu rozevřený
        L = []
        for i, u in enumerate((.035, .10, .25, .42, .55, .66, .74, .79, .825)):
            otvor = np.radians(np.interp(u, (0, .5, .8), (34, 40, 16)))
            v = np.pi / 2 + otvor + np.linspace(0, 1, 26) * (2 * np.pi - 2 * otvor)
            a, b_ = (np.interp(u, urovne, q) + np.interp(u, (0, .4, .8), (.036, .024, .012)) for q in (sire, hloubky))
            vlna = 1 + (.09 * np.sin(6 * v + faze[2] + u * 2) + .04 * np.sin(13 * v + faze[0])) * np.clip((.78 - u) / .6, 0, 1)
            L.append(m + np.column_stack([np.outer(np.cos(v) * a * vlna * h + .02 * h * np.sin(u * 4), s.t) + np.outer(np.sin(v) * b_ * vlna * h, s.n), np.full(26, u * h)]))
        L = np.asarray(L)
        plast(d, material, L, plast_barva, obrat=True, hladce=0.1)
        stred = m + np.array([*(s.t * .02 * h * np.sin(2)), 0])
        plast(d, material, stred * [1, 1, 0] + (L - stred * [1, 1, 0]) * [.96, .96, 1], np.asarray(plast_barva) * .7, hladce=0.1)          # podšívka
        for kraj in (L[:, 0], L[:, -1]):
            trubka(d, lem or material, kraj, .007 * h, 6, None if lem else plast_barva)
        trubka(d, lem or material, L[0], .007 * h, 6, None if lem else plast_barva)
    for strana, loket, ruka in ((1, (.17, .02, .60), (.03, .15, .63)), (-1, (-.17, .02, .58), (-.07, .15, .54))):
        body = np.array([hl(strana * .125, 0, .775), hl(*loket), hl(*ruka)])
        t = np.linspace(0, 1, 7)[:, None]
        krivka = (1 - t) ** 2 * body[0] + 2 * t * (1 - t) * (body[1] * 1.5 - (body[0] + body[2]) * .25) + t ** 2 * body[2]
        trubka(d, material, krivka, .045 * h, 9, barva if plast_barva is None else plast_barva)
        boule(d, material, body[2] if plet is None else krivka[-1] + (krivka[-1] - krivka[-2]) * .25, .035 * h if plet is None else .028 * h, 8, 5, kuze)
    if plna:                                              # kniha nebo atribut v ruce
        kvadr(d, material, hl(.0, .16, .60), s.t, (.10 * h, .04 * h, .13 * h), barva if vlasy is None else np.asarray(vlasy) * .9, True)
