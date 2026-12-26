"""Model země: terén rozřezaný přesně podle hran povrchů, chodníky zvednuté o výšku obrubníku.

Vozovky zůstávají ve výšce, kterou jim dal pipeline/vozovky.py. Všechno vedle nich je u hrany o OBRUBNIK výš
a s rostoucí vzdáleností se plynule vrátí na původní terén. U mostů, vody, přechodů a cest je obrubník snížený.
Souřadnice jsou místní metry: x = východ, y = jih, výška nad počátkem.
"""
import mapbox_earcut
import numpy as np
import shapely
from scipy.ndimage import gaussian_filter, map_coordinates
from scipy.spatial import cKDTree
from PIL import Image

from . import do_unrealu
from .povrchy import POVRCHY, SIT, V_ROVINE, mistni, _plochy

OBRUBNIK = 0.10              # metrů nad vozovkou
SNIZENY = 0.015              # u přechodů a vjezdů
SIRKA_OBRUBNIKU = 0.20
ROVNA_CAST, KONEC = 3.5, 9.0 # tak daleko od vozovky je zem zvednutá celá a kde už zase vůbec
BARVA_OBRUBNIKU = (150, 147, 141)
K = 1 << 21                  # pro složení dvou celočíselných souřadnic do jednoho čísla


def _hladce(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def trojuhelniky(b, konce=None):
    """Trojúhelníky mnohoúhelníku proti směru hodinových ručiček v rovině (x, y)."""
    if len(b) == 3:
        t = np.array([[0, 1, 2]])
    else:
        t = np.asarray(mapbox_earcut.triangulate_float64(b, np.array(konce or [len(b)], "uint32"))).reshape(-1, 3).astype(int)
    u, v = b[t[:, 1]] - b[t[:, 0]], b[t[:, 2]] - b[t[:, 0]]
    d = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
    t[d < 0] = t[d < 0][:, ::-1]
    t = t[d != 0]
    for i in np.setdiff1d(np.arange(len(b)), t):                          # bod uprostřed rovné hrany, který se při dělení vynechal: soused ho má, tak se trojúhelník u ní rozdělí
        for j, (p, q, r) in enumerate(t.tolist()):
            for a, c, e in ((p, q, r), (q, r, p), (r, p, q)):
                u, v = b[c] - b[a], b[i] - b[a]
                s = u @ v / max(u @ u, 1e-18)
                if 0 < s < 1 and abs(u[0] * v[1] - u[1] * v[0]) < 1e-7 * np.hypot(*u):
                    t[j] = a, i, e
                    t = np.vstack([t, [i, c, e]])
                    break
            else:
                continue
            break
    return t


class _Vzdalenost:
    """Rychlá vzdálenost mnoha bodů k obrysu plochy."""

    def __init__(self, g):
        c, i = shapely.get_coordinates(shapely.get_parts(shapely.boundary(g)), return_index=True)
        stejna = i[1:] == i[:-1]
        self.strom = shapely.STRtree(shapely.linestrings(np.stack([c[:-1][stejna], c[1:][stejna]], axis=1))) if len(c) else None

    def __call__(self, body, dosah):
        d = np.full(len(body), np.inf)
        if self.strom is not None and len(body):
            (i, _), v = self.strom.query_nearest(shapely.points(body), max_distance=dosah, return_distance=True, all_matches=False)
            d[i] = v
        return d


class Zem:
    def __init__(self, pilot, teren, plochy, mosty, ortofoto):
        self.pilot, self.plochy, self.mosty = pilot, plochy, mosty
        self.krok, self.pul = do_unrealu.KROK_TERENU, pilot.velikost_m / 2
        self.h = teren[::self.krok, ::self.krok] - pilot.vyska_pocatku_m
        self.n = self.h.shape[0] - 1                                    # čtverečků na stranu
        self.okraj = pilot.okraj_m // self.krok                         # tolik čtverečků na každé straně patří sousedům
        foto = np.asarray(Image.open(ortofoto).convert("RGB").resize((pilot.velikost_m,) * 2, Image.BOX)).astype(float)
        self.foto = np.dstack([gaussian_filter(foto[..., k], 3) for k in range(3)])
        self.oblasti = [(d, g) for d, g, _, _ in plochy.kusy]
        self.vzhled = [(barva, uhel) for _, _, barva, uhel in plochy.kusy]
        self.rovne = np.array([d in V_ROVINE for d, _ in self.oblasti])
        self._zvednuti()
        self._rozrez()
        self._obrubniky()

    # ------------------------------------------------------------ výšky

    def puvodni(self, x, y):
        """Výška terénu bez obrubníků: na trojúhelnících po dvou metrech."""
        s, r = ((np.asarray(v, float) + self.pul) / self.krok for v in (x, y))
        i, j = (np.clip(v.astype(int), 0, self.n - 1) for v in (r, s))
        u, v, h = s - j, r - i, self.h
        a, b, c, d = h[i, j], h[i, j + 1], h[i + 1, j], h[i + 1, j + 1]
        return np.where(u + v <= 1, a + u * (b - a) + v * (c - a), d + (1 - u) * (c - d) + (1 - v) * (b - d))

    def _zvednuti(self):
        p = self.plochy
        self._k_vozovce = _Vzdalenost(p.v_rovine)
        self._k_vode = _Vzdalenost(p.podle_druhu["voda"])
        self.puvodni_desky = {id(m): mistni(self.pilot, m.deska) for m in self.mosty}
        self._desky = shapely.union_all(list(self.puvodni_desky.values()))
        self._k_mostu = _Vzdalenost(self._desky)
        self._snizene = np.array(p.snizene).reshape(-1, 3)
        self._strom_snizenych = cKDTree(self._snizene[:, :2]) if len(self._snizene) else None

    def zvednuti(self, body):
        """O kolik je zem v bodech mimo vozovku výš než původní terén."""
        r = OBRUBNIK * _hladce((KONEC - self._k_vozovce(body, KONEC)) / (KONEC - ROVNA_CAST))
        ano = np.nonzero(r > 0)[0]
        b = body[ano]
        v_mostu = shapely.contains_xy(self._desky, b[:, 0], b[:, 1])
        r[ano] *= np.where(v_mostu, 0, _hladce((self._k_mostu(b, 5.0) - 0.5) / 4)) * _hladce((self._k_vode(b, 3.0) - 0.3) / 2)
        if len(self._snizene) and len(b):
            u = np.isfinite(self._strom_snizenych.query(b, distance_upper_bound=self._snizene[:, 2].max() + 1.6)[0])
            ano, b = ano[u], b[u]                                        # většina bodů u žádného sníženého obrubníku neleží
            for x, y, polomer in self._snizene[(self._snizene[:, :2] + self._snizene[:, 2:] + 1.6 > b.min(0)).all(1) & (self._snizene[:, :2] - self._snizene[:, 2:] - 1.6 < b.max(0)).all(1)] if len(b) else ():
                d = np.hypot(b[:, 0] - x, b[:, 1] - y)
                blizko = d < polomer + 1.6
                strop = SNIZENY + (OBRUBNIK - SNIZENY) * _hladce((d[blizko] - polomer) / 1.6)
                r[ano[blizko]] = np.minimum(r[ano[blizko]], strop)
        return r

    def zvednuti_mapy(self):
        """Zvednutí v bodech výškové mapy po metru (na vozovkách nula), ať k chodníku sedí i spodky domů."""
        m = np.arange(self.pilot.velikost_m + 1) - self.pul
        x, y = (v.ravel() for v in np.meshgrid(m, m))
        r = self.zvednuti(np.column_stack([x, y]))
        r[shapely.contains_xy(self.plochy.v_rovine, x, y)] = 0
        return r.reshape(len(m), len(m))

    # ------------------------------------------------------------ kontroly

    def spary(self):
        """Délka hran, ke kterým zevnitř mapy nic nepřiléhá. Taková hrana by byla vidět jako škvíra v zemi."""
        k = self._klic(self.troj)
        konce = np.concatenate([self.troj[:, [a, b]] for a, b in ((0, 1), (1, 2), (2, 0))])
        hrany = np.sort(np.concatenate([k[:, [a, b]] for a, b in ((0, 1), (1, 2), (2, 0))]), axis=1)
        _, prvni, pocet = np.unique(hrany, axis=0, return_index=True, return_counts=True)
        c = konce[prvni[pocet == 1]]
        na_kraji = (np.abs(np.abs(c) - self.pul) < 1e-6).all(1).any(1)
        return float(np.linalg.norm(c[~na_kraji, 0] - c[~na_kraji, 1], axis=1).sum()) + float((pocet > 2).sum())

    def vysky_obrubniku(self):
        """Výška hrany nad vozovkou podél všech obrubníků (metry)."""
        return np.concatenate([np.zeros(1), *(self.zvednuti(c) for c in self.obrubniky)])

    # ------------------------------------------------------------ síť

    def _rozrez(self):
        """Rozřeže čtverečky terénu podle hran povrchů tak, aby na sebe kousky přesně navazovaly."""
        k, n = self.krok, self.n
        obrysy = shapely.get_parts(shapely.union_all(shapely.boundary([g for _, g in self.oblasti]), grid_size=SIT))
        r, s = (a.ravel() for a in np.mgrid[0:n, 0:n])
        x, y = s * k - self.pul, r * k - self.pul
        dotcene = np.zeros(n * n, bool)
        okraj = 3 * SIT                                                 # i obrys těsně vedle: zaokrouhlení ho může posunout až na hranu čtverečku
        dotcene[np.unique(shapely.STRtree(obrysy).query(shapely.box(x - okraj, y - okraj, x + k + okraj, y + k + okraj), predicate="intersects")[0])] = True
        oblasti = shapely.STRtree([g for _, g in self.oblasti])

        # celé čtverečky: dva trojúhelníky
        c = np.nonzero(~dotcene)[0]
        i, kde = oblasti.query(shapely.points(x[c] + k / 2, y[c] + k / 2), predicate="within")
        o = np.full(len(c), -1)
        o[i] = kde
        roh = np.stack([np.column_stack([x[c] + a, y[c] + b]) for a, b in ((0, 0), (k, 0), (0, k), (k, k))], axis=1)
        tr = np.concatenate([roh[:, [0, 1, 2]], roh[:, [1, 3, 2]]])
        cely = (tr, np.concatenate([o, o]), np.concatenate([c, c]))

        # rozřezané čtverečky
        c = np.nonzero(dotcene)[0]
        a = np.column_stack([x[c], y[c]])
        hrany = np.concatenate([np.stack([a + p, a + q], axis=1) for p, q in
                                (((0, 0), (k, 0)), ((0, 0), (0, k)), ((k, 0), (k, k)), ((0, k), (k, k)), ((k, 0), (0, k)))])
        hrany = np.unique(hrany.reshape(-1, 4), axis=0).reshape(-1, 2, 2)
        cary = shapely.union_all(np.concatenate([obrysy, shapely.linestrings(hrany)]), grid_size=SIT)
        kousky = shapely.get_parts(shapely.polygonize(shapely.get_parts(cary)))
        uvnitr = shapely.point_on_surface(kousky)
        b = shapely.get_coordinates(uvnitr)
        bunka = np.clip(((b[:, 1] + self.pul) / k).astype(int), 0, n - 1) * n + np.clip(((b[:, 0] + self.pul) / k).astype(int), 0, n - 1)
        ano = dotcene[bunka]
        kousky, uvnitr, bunka = kousky[ano], uvnitr[ano], bunka[ano]
        i, kde = oblasti.query(uvnitr, predicate="within")
        o = np.full(len(kousky), -1)
        o[i] = kde
        mezery = np.nonzero(o < 0)[0]                                   # vlasové mezery po zaokrouhlení dostane nejbližší povrch
        self.mezery_m2 = float(shapely.area(kousky[mezery]).sum())
        if len(mezery):
            o[mezery] = oblasti.nearest(uvnitr[mezery])
        tr, zdroj = [], []
        for j, g in enumerate(kousky):
            kruhy = [np.asarray(q.coords)[:-1] for q in (g.exterior, *g.interiors)]
            b = np.concatenate(kruhy)
            t = trojuhelniky(b, np.cumsum([len(q) for q in kruhy]).tolist() if len(kruhy) > 1 else None)
            tr.append(b[t])
            zdroj.append(np.full(len(t), j))
        zdroj = np.concatenate(zdroj)
        self.kousky, self.oblast_kousku = kousky, o
        tr = np.concatenate([cely[0], np.concatenate(tr)])
        oblast, bunka = np.concatenate([cely[1], o[zdroj]]), np.concatenate([cely[2], bunka[zdroj]])
        poradi = np.argsort(bunka, kind="stable")
        self.troj, self.oblast, self.bunka = tr[poradi], oblast[poradi], bunka[poradi]      # (počet, 3, 2), číslo oblasti, čtvereček
        self.zacatky = np.searchsorted(self.bunka, np.arange(n * n + 1))

        # výšky: stejný bod má na obou stranách hrany mezi dvěma chodníky stejnou výšku, u vozovky ne
        b = self.troj.reshape(-1, 2)
        klic = self._klic(b)
        _, prvni, zpet = np.unique(klic, return_index=True, return_inverse=True)
        jedine = b[prvni]
        zem = self.puvodni(jedine[:, 0], jedine[:, 1])
        zvyseni = self.zvednuti(jedine)
        nahore = ~np.repeat(self.rovne[self.oblast], 3)
        self.z = (zem[zpet] + np.where(nahore, zvyseni[zpet], 0)).reshape(-1, 3)

    @staticmethod
    def _klic(b):
        c = np.rint(np.asarray(b) / SIT).astype(np.int64) + K // 2
        return c[..., 0] * K + c[..., 1]

    def vyska(self, x, y):
        """Výška země přesně tak, jak bude ve hře."""
        x, y = np.atleast_1d(np.asarray(x, float)), np.atleast_1d(np.asarray(y, float))
        r, s = (np.clip(((v + self.pul) / self.krok).astype(int), 0, self.n - 1) for v in (y, x))
        od, do = self.zacatky[r * self.n + s], self.zacatky[r * self.n + s + 1]
        nej, v = np.full(len(x), -np.inf), self.puvodni(x, y)
        for j in range(int((do - od).max(initial=0))):
            i = np.nonzero(od + j < do)[0]
            t, z = self.troj[od[i] + j], self.z[od[i] + j]
            a, b, c = t[:, 0], t[:, 1], t[:, 2]
            d = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1])
            p = ((b[:, 1] - c[:, 1]) * (x[i] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (y[i] - c[:, 1])) / d
            q = ((c[:, 1] - a[:, 1]) * (x[i] - c[:, 0]) + (a[:, 0] - c[:, 0]) * (y[i] - c[:, 1])) / d
            w = np.minimum(np.minimum(p, q), 1 - p - q)                 # nejhlouběji uvnitř kterého trojúhelníku bod je
            lepsi = w > nej[i]
            nej[i[lepsi]] = w[lepsi]
            p, q, u = (np.clip(v_, 0, None) for v_ in (p, q, 1 - p - q))    # ve vlasové škvíře platí nejbližší hrana, ne rovina za ní
            p, q = p / (p + q + u), q / (p + q + u)
            v[i[lepsi]] = (p * z[:, 0] + q * z[:, 1] + (1 - p - q) * z[:, 2])[lepsi]
        return v

    def vyska_utm(self, e, n):
        """Totéž pro souřadnice UTM a nadmořskou výšku, aby se dala použít místo vozovky.vyska_site."""
        x, y = self.pilot.mistni(np.asarray(e, float), np.asarray(n, float))
        return self.vyska(x, y) + self.pilot.vyska_pocatku_m

    def normaly(self, x, y):
        """Hladké normály terénu (x, nahoru, y)."""
        if not hasattr(self, "_sklon"):
            self._sklon = np.gradient(self.h, self.krok)
        r, s = (np.asarray(y) + self.pul) / self.krok, (np.asarray(x) + self.pul) / self.krok
        dy, dx = (map_coordinates(g, [r, s], order=1, mode="nearest") for g in self._sklon)
        n = np.column_stack([-dx, np.ones_like(dx), -dy])
        return n / np.linalg.norm(n, axis=1, keepdims=True)

    # ------------------------------------------------------------ obrubníky

    def _obrubniky(self):
        """Hrany mezi vozovkou a vším ostatním, spojené do dlouhých čar. Zvýšená zem je po levé ruce."""
        c, i = shapely.get_coordinates(shapely.get_rings(self.kousky), return_index=True)
        kruh_kousku = np.repeat(np.arange(len(self.kousky)), shapely.get_num_interior_rings(self.kousky) + 1)
        za_sebou = np.nonzero(i[1:] == i[:-1])[0]
        a, b, kousek = c[za_sebou], c[za_sebou + 1], kruh_kousku[i[za_sebou]]
        ka, kb = self._klic(a), self._klic(b)
        dvojice = np.column_stack([np.minimum(ka, kb), np.maximum(ka, kb)])
        poradi = np.lexsort((dvojice[:, 1], dvojice[:, 0]))
        d = dvojice[poradi]
        stejne = np.nonzero((d[1:] == d[:-1]).all(1))[0]
        p, q = poradi[stejne], poradi[stejne + 1]
        o = self.oblast_kousku[kousek]
        rp, rq = self.rovne[o[p]], self.rovne[o[q]]
        ruzne = (rp != rq) & (o[p] >= 0) & (o[q] >= 0)
        nahore = np.where(rp, q, p)[ruzne]                              # hrana patřící zvýšenému kousku
        a, b = a[nahore], b[nahore]
        # Kousek nemusí být vypouklý, proto se strana pozná podle pořadí bodů v jeho obrysu.
        ccw = shapely.is_ccw(shapely.get_exterior_ring(self.kousky[kousek[nahore]]))
        a, b = np.where(ccw[:, None], a, b), np.where(ccw[:, None], b, a)
        zac = {}
        for j, kl in enumerate(self._klic(a)):
            zac.setdefault(int(kl), []).append(j)
        konec = self._klic(b)
        dalsi = np.full(len(a), -1)
        for j, kl in enumerate(konec):
            m = zac.get(int(kl), ())
            if len(m) == 1:
                dalsi[j] = m[0]
        ma_predchozi = np.zeros(len(a), bool)
        ma_predchozi[dalsi[dalsi >= 0]] = True
        volne, self.obrubniky = np.ones(len(a), bool), []
        for j in np.concatenate([np.nonzero(~ma_predchozi)[0], np.nonzero(ma_predchozi)[0]]):
            if not volne[j]:
                continue
            body = [a[j]]
            while j >= 0 and volne[j]:
                volne[j] = False
                body.append(b[j])
                j = dalsi[j]
            self.obrubniky.append(np.array(body))

    def _model_obrubniku(self, cara):
        """Svislá hrana k vozovce a vrch obrubníku. Vrátí (body, normály, uv, trojúhelníky) po kouscích čáry."""
        okruh = np.allclose(cara[0], cara[-1])
        usek = np.diff(cara, axis=0)
        delky = np.maximum(np.hypot(*usek.T), 1e-9)
        smer = usek / delky[:, None]
        ven = np.column_stack([-smer[:, 1], smer[:, 0]])                # doleva, na zvýšenou stranu
        pred, po = np.vstack([ven[-1:] if okruh else ven[:1], ven]), np.vstack([ven, ven[:1] if okruh else ven[-1:]])
        m = pred + po
        m /= np.maximum((m * m).sum(1, keepdims=True) / 2, 0.5)         # pokos v rohu, u ostrých rohů omezený
        s = np.concatenate([[0], np.cumsum(delky)])
        r = self.zvednuti(cara)
        zem = self.puvodni(*cara.T)
        kraj = cara + m * SIRKA_OBRUBNIKU
        zkos = cara + m * 0.012
        vnejsi = np.minimum(self.vyska(*kraj.T), zem + r + 0.02) - 0.004
        rada = [np.column_stack([cara, zem - 0.03]), np.column_stack([zkos, zem + r + 0.004]),
                np.column_stack([zkos, zem + r + 0.004]), np.column_stack([kraj, np.maximum(vnejsi, zem + r - 0.05)])]
        k_vozovce, nahoru = np.column_stack([-m, np.zeros(len(m))]), np.tile([0, 0, 1.0], (len(m), 1))
        normaly = [k_vozovce, k_vozovce + 0.7 * nahoru, 0.35 * k_vozovce + nahoru, nahoru]
        v = [np.zeros(len(s)), r + 0.03, r + 0.03, r + 0.03 + SIRKA_OBRUBNIKU]
        kladne = (r[:-1] > 0.004) | (r[1:] > 0.004)
        i = np.nonzero(kladne)[0]
        n = len(cara)
        troj = np.concatenate([np.column_stack([q * n + i, q * n + i + 1, (q + 1) * n + i + 1, (q + 1) * n + i]) for q in (0, 2)]) if len(i) else np.zeros((0, 4), int)
        b, no = np.concatenate(rada), np.concatenate(normaly)
        return b, no / np.linalg.norm(no, axis=1, keepdims=True), np.concatenate([np.column_stack([s, w]) for w in v]), troj

    # ------------------------------------------------------------ výstup

    def _barvy(self, oblast, x, y):
        druh, g = self.oblasti[oblast]
        zaklad = np.array(POVRCHY[druh][1], float)
        if druh == "trava":
            r, s = np.clip((np.array([y, x]) + self.pul).astype(int), 0, len(self.foto) - 1)
            c = self.foto[r, s]
            suchost = np.clip((c[:, 0] - c[:, 1] + 9) / 28, 0, 1)[:, None]
            jas = np.clip(c.mean(1) / 92, 0.86, 1.14)[:, None]
            return (np.array([76, 90, 45]) * (1 - suchost) + np.array([108, 105, 63]) * suchost) * jas
        b = self.vzhled[oblast][0]
        if b is not None:
            b = 0.84 * np.asarray(b)                            # snímek je nasvícený sluncem, povrch sám je tmavší
            zaklad = zaklad * 0.4 + np.clip(b, 55, 168) * 0.6 if druh == "sterk" else zaklad * 0.55 + np.clip(b, 75, 138) * 0.45
        return np.broadcast_to(zaklad, (len(x), 3))

    def bloky(self, bloku):
        """{název bloku: [(materiál, body, normály, uv, trojúhelníky, barvy)]} v osách glTF, bez přesahu do sousedních čtverců."""
        jadro = self.n - 2 * self.okraj
        m = jadro // bloku
        rada, sloupec = self.bunka // self.n - self.okraj, self.bunka % self.n - self.okraj
        nase = (rada >= 0) & (rada < jadro) & (sloupec >= 0) & (sloupec < jadro)
        blok = np.where(nase, rada // m * bloku + sloupec // m, -1)
        px, py = self.pilot.posun                                       # obrázky povrchů pokračují přes hranice čtverců
        material = np.array([list(dict.fromkeys(v[0] for v in POVRCHY.values())).index(POVRCHY[d][0]) for d, _ in self.oblasti])[self.oblast]
        jmena = list(dict.fromkeys(v[0] for v in POVRCHY.values()))
        modely = {f"teren_{r}{s}": [] for r in range(bloku) for s in range(bloku)}
        poradi = np.lexsort((self.oblast, material, blok))
        poradi = poradi[nase[poradi]]
        skupina = blok[poradi] * 100 + material[poradi]
        for ind in np.split(poradi, np.nonzero(np.diff(skupina))[0] + 1):
            b, z, o = self.troj[ind].reshape(-1, 2), self.z[ind].reshape(-1), np.repeat(self.oblast[ind], 3)
            klic = np.column_stack([o, self._klic(b)])
            _, prvni, zpet = np.unique(klic, axis=0, return_index=True, return_inverse=True)
            b, z, o = b[prvni], z[prvni], o[prvni]
            uv, barvy = np.zeros((len(b), 2)), np.zeros((len(b), 3))
            hranice = np.concatenate([[0], np.nonzero(np.diff(o))[0] + 1, [len(o)]])       # np.unique body seřadil podle oblastí
            for od, do in zip(hranice[:-1], hranice[1:]):
                u = self.vzhled[o[od]][1]
                x, y = b[od:do].T
                uv[od:do] = np.column_stack([(x + px) * np.cos(u) + (y + py) * np.sin(u), -(x + px) * np.sin(u) + (y + py) * np.cos(u)])
                barvy[od:do] = self._barvy(o[od], x, y)
            r, s = divmod(int(blok[ind[0]]), bloku)
            t = zpet.reshape(-1, 3)[:, ::-1]                    # v glTF je osa Z na jih, zem má koukat nahoru
            modely[f"teren_{r}{s}"].append((jmena[material[ind[0]]], np.column_stack([b[:, 0], z, b[:, 1]]), self.normaly(*b.T), uv, t, barvy.clip(0, 255)))
        self._pridej_obrubniky(modely, bloku, m)
        return modely

    def _pridej_obrubniky(self, modely, bloku, m):
        casti = {}
        self.delka_obrubniku = 0.0
        for cara in self.obrubniky:
            b, n, uv, ctyr = self._model_obrubniku(cara)
            if not len(ctyr):
                continue
            stred = b[ctyr].mean(1)
            self.delka_obrubniku += np.linalg.norm(b[ctyr[:len(ctyr) // 2, 1], :2] - b[ctyr[:len(ctyr) // 2, 0], :2], axis=1).sum()
            nase = self.pilot.v_jadru(stred[:, 0], stred[:, 1])
            r, s = (np.clip(((stred[:, k] + self.pul) / self.krok - self.okraj) // m, 0, bloku - 1).astype(int) for k in (1, 0))
            for kam in np.unique((r * 10 + s)[nase]):
                c = ctyr[(r * 10 + s == kam) & nase]
                pouzite, nove = np.unique(c, return_inverse=True)
                c = nove.reshape(-1, 4)
                casti.setdefault(f"teren_{kam:02d}", []).append((b[pouzite], n[pouzite], uv[pouzite], np.concatenate([c[:, [0, 2, 1]], c[:, [0, 3, 2]]])))
        for blok, kusy in casti.items():
            posun = np.cumsum([0] + [len(k[0]) for k in kusy[:-1]])
            b, n, uv = (np.concatenate([k[i] for k in kusy]) for i in range(3))
            modely[blok].append(("obrubnik", b[:, [0, 2, 1]], n[:, [0, 2, 1]], uv, np.concatenate([k[3] + p for k, p in zip(kusy, posun)]),
                                 np.broadcast_to(np.array(BARVA_OBRUBNIKU, float), b.shape)))


# ---------------------------------------------------------------- co leží na zemi

def poloz(tvary, troj, vysky, nad):
    """Položí rovinné tvary na trojúhelníkovou plochu, `nad` metrů nad ni.

    Vrátí (body x/y/výška, trojúhelníky, číslo tvaru každého bodu).
    """
    prazdne = np.zeros((0, 3)), np.zeros((0, 3), int), np.zeros(0, int)
    tvary = np.asarray(list(tvary), dtype=object)
    if not len(tvary):
        return prazdne
    lo, hi = troj.min(1), troj.max(1)
    hranice = shapely.total_bounds(tvary)
    blizko = np.nonzero((hi >= hranice[:2]).all(1) & (lo <= hranice[2:]).all(1))[0]
    i, j = shapely.STRtree(shapely.box(*lo[blizko].T, *hi[blizko].T)).query(tvary, predicate="intersects")
    j = blizko[j]
    casti, odkud = shapely.get_parts(shapely.intersection(shapely.polygons(troj[j]), tvary[i]), return_index=True)
    ano = (shapely.get_type_id(casti) == 3) & (shapely.area(casti) > 1e-6)
    casti, odkud = casti[ano], odkud[ano]
    if not len(casti):
        return prazdne
    b, t, cast = _rozdel(casti)
    k = j[odkud[cast]]                                       # na kterém trojúhelníku plochy každý bod leží
    p, z = troj[k], vysky[k]
    u, v, w = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0], b - p[:, 0]
    d = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
    q, r = (w[:, 0] * v[:, 1] - w[:, 1] * v[:, 0]) / d, (u[:, 0] * w[:, 1] - u[:, 1] * w[:, 0]) / d
    return np.column_stack([b, z[:, 0] + q * (z[:, 1] - z[:, 0]) + r * (z[:, 2] - z[:, 0]) + nad]), t, i[odkud[cast]]


def _rozdel(casti):
    """Mnohoúhelníky na trojúhelníky: (body, trojúhelníky, číslo mnohoúhelníku každého bodu)."""
    vypukle = (shapely.get_num_interior_rings(casti) == 0) & (shapely.area(shapely.convex_hull(casti)) - shapely.area(casti) < 1e-7)
    body, troj, cisla, posun = [], [], [], 0
    k = np.nonzero(vypukle)[0]
    if len(k):                                               # vypuklé najednou: vějíř z prvního bodu
        c, i = shapely.get_coordinates(casti[k], return_index=True)
        n = np.bincount(i) - 1
        zac = np.concatenate([[0], np.cumsum(n + 1)[:-1]])
        posledni = np.zeros(len(c), bool)
        posledni[zac + n] = True
        body.append(c[~posledni])
        cisla.append(k[i[~posledni]])
        zac = np.concatenate([[0], np.cumsum(n)[:-1]])
        m = n - 2
        z = np.repeat(zac, m)
        p = np.arange(m.sum()) - np.repeat(np.cumsum(m) - m, m) + 1
        troj.append(np.column_stack([z, z + p, z + p + 1]))
        posun = int(n.sum())
    for j in np.nonzero(~vypukle)[0]:
        kruhy = [np.asarray(q.coords)[:-1] for q in (casti[j].exterior, *casti[j].interiors)]
        b = np.concatenate(kruhy)
        t = trojuhelniky(b, np.cumsum([len(q) for q in kruhy]).tolist())
        body.append(b)
        troj.append(t + posun)
        cisla.append(np.full(len(b), j))
        posun += len(b)
    return np.concatenate(body), np.concatenate(troj), np.concatenate(cisla)


def mostovka(pilot, most):
    """Horní plocha mostovky jako trojúhelníky v místních metrech: (počet, 3, 2) a výšky (počet, 3)."""
    troj = np.concatenate([o.body[o.strechy] for o in most.objekty])
    n = np.cross(troj[:, 1] - troj[:, 0], troj[:, 2] - troj[:, 0])
    delka = np.linalg.norm(n, axis=1)
    troj = troj[(np.abs(n[:, 2]) > 0.5 * delka) & (delka > 1e-6)]
    from .vozovky import vyska_mostovky
    stred = troj.mean(1)
    troj = troj[np.abs(vyska_mostovky(most.objekty, *stred[:, :2].T) - stred[:, 2]) < 0.02]          # spodek mostu nás nezajímá
    x, y = pilot.mistni(troj[..., 0], troj[..., 1])
    return np.dstack([x, y]), troj[..., 2] - pilot.vyska_pocatku_m
