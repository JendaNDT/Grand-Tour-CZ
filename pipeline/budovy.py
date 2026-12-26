"""Budovy, mosty a zdi z otevřeného 3D modelu Plzně 2024."""
import struct
import zipfile
from dataclasses import dataclass, field

import mapbox_earcut
import numpy as np
import shapely

from .nastaveni import SUROVA
from .souradnice import jtsk_na_utm, ramecek_jtsk, utm_na_jtsk
from .stahovani import stahni

STAZENI = "https://opendata.plzen.eu/public/opendata/download-file/{}"
MODEL_BUDOV, DOPLNENE_OBJEKTY = 38956, 38964


PROHNUTI = 0.15      # o tolik metrů smí body rovné plochy vybočit, víc už je prohnutá mostovka

POVLAK = 0.35        # plocha, která nikde nevyčnívá nad terén víc než takhle (metry), je jen povlak na zemi


@dataclass
class Objekt:
    id: str
    body: np.ndarray                 # (n, 3) východ, sever, výška Bpv
    steny: np.ndarray                # (m, 3) trojúhelníky – svislé plochy
    strechy: np.ndarray              # (m, 3) trojúhelníky – vše ostatní
    atributy: dict = field(default_factory=dict)
    kusy: list = field(default_factory=list)    # původní rovné plochy: (první bod, počet bodů, trojúhelníky, je to stěna)

    @property
    def trojuhelniky(self):
        return np.concatenate([self.steny, self.strechy])

    @property
    def stred(self):
        return (self.body[:, :2].min(0) + self.body[:, :2].max(0)) / 2


def _rozbal(cislo, jmeno):
    archiv = stahni(STAZENI.format(cislo), SUROVA / "plzen" / f"{jmeno}.zip", typ=b"PK")
    slozka = SUROVA / "plzen" / jmeno
    if not (slozka / ".hotovo").exists():
        with zipfile.ZipFile(archiv) as z:
            for i in z.infolist():
                # bereme jen soubory SHP multipatch, ostatní formáty nepotřebujeme
                if "MULTIPATCH" in i.filename.upper() and not i.is_dir():
                    i.filename = i.filename.replace("\\", "/").split("/")[-1]
                    z.extract(i, slozka)
        (slozka / ".hotovo").touch()
    return slozka


def _mimo(ramecek, okna):
    x0, y0, x1, y1 = ramecek
    return all(x1 < o[0] or x0 > o[2] or y1 < o[1] or y0 > o[3] for o in okna)


def _tabulka(cesta):
    """Sloupce z tabulky .dbf. Čte se přímo, protože GDAL odmítne celý soubor, když má jediný dům v .shp špatně zapsanou délku."""
    b = cesta.with_suffix(".dbf").read_bytes()
    pocet, hlavicka, delka = struct.unpack("<IHH", b[4:12])
    radky, od, sloupce = np.frombuffer(b, f"S{delka}", pocet, hlavicka), 1, {}
    for i in range(32, hlavicka - 31, 32):
        n, cislo = b[i + 16], b[i + 11:i + 12] in b"NF"
        hodnoty = [r[od:od + n].decode("utf-8", "replace").strip(" \0") for r in (x.ljust(delka) for x in radky.tolist())]
        sloupce[b[i:i + 11].split(b"\0")[0].decode()] = [float(h or "nan") for h in hodnoty] if cislo else hodnoty
        od += n
    return sloupce


def _cti_multipatch(cesta, okna):
    """Vrátí (pořadí záznamu, seznam ploch) pro objekty zasahující do některého z oken v S-JTSK."""
    b = memoryview(cesta.read_bytes())
    if _mimo(struct.unpack("<4d", b[36:68]), okna):
        return
    # Kde záznamy začínají, říká seznam .shx: čtyři domy mají v samotných datech špatně zapsanou délku.
    zacatky = np.frombuffer(cesta.with_suffix(".shx").read_bytes()[100:], ">i4").reshape(-1, 2)[:, 0].astype(int) * 2
    for poradi, (o, dalsi) in enumerate(zip(zacatky, [*zacatky[1:], len(b)])):
        z = b[o + 8:dalsi]
        typ = struct.unpack("<i", z[:4])[0]
        if typ == 0:
            continue
        if typ != 31:
            raise RuntimeError(f"{cesta.name}: neznámý typ geometrie {typ}")
        if _mimo(struct.unpack("<4d", z[4:36]), okna):
            continue
        casti, bodu = struct.unpack("<2i", z[36:44])
        zac = list(struct.unpack(f"<{casti}i", z[44:44 + 4 * casti])) + [bodu]
        typy = struct.unpack(f"<{casti}i", z[44 + 4 * casti:44 + 8 * casti])
        if set(typy) - {2, 4}:
            raise RuntimeError(f"{cesta.name}: neznámý typ plochy {set(typy)}")
        p = 44 + 8 * casti
        xy = np.frombuffer(z[p:p + 16 * bodu], "<f8").reshape(-1, 2)
        vysky = np.frombuffer(z[p + 16 * bodu + 16:p + 24 * bodu + 16], "<f8")
        body = np.column_stack([xy, vysky])
        yield poradi, [body[a:c] for a, c in zip(zac[:-1], zac[1:])]


def _prohnuta(p):
    """Trojúhelníky dlouhé prohnuté plochy (mostovky): spojují body, které jsou blízko sebe. Obyčejné dělení by z ní udělalo hřebeny."""
    obrys = shapely.Polygon(p[:, :2])
    if not obrys.is_valid:
        return None
    rohy = [shapely.get_coordinates(t)[:3] for t in shapely.get_parts(shapely.constrained_delaunay_triangles(obrys))]
    if not rohy:
        return None
    t = np.hypot(*(np.array(rohy)[:, :, None] - p[None, None, :, :2]).transpose(3, 0, 1, 2)).argmin(-1)
    plocha = shapely.area(shapely.polygons(p[t][:, :, :2])).sum()
    return t if abs(plocha - obrys.area) < 0.01 * obrys.area + 0.01 else None


def _plocha_na_trojuhelniky(p):
    """Rozdělí rovinnou plochu na trojúhelníky a zachová orientaci."""
    if len(p) > 1 and np.allclose(p[0], p[-1], atol=1e-6):
        p = p[:-1]
    if len(p) < 3:
        return None
    q = p - p.mean(0)
    dalsi = np.roll(q, -1, 0)
    normala = np.cross(q, dalsi).sum(0) / 2          # Newellova normála, délka = plocha
    obsah = np.linalg.norm(normala)
    if obsah < 1e-4:
        return None
    osa = int(np.argmax(np.abs(normala)))
    u, v = [(1, 2), (2, 0), (0, 1)][osa]
    if len(p) == 3:
        t = np.array([[0, 1, 2]])
    else:
        t = np.asarray(mapbox_earcut.triangulate_float64(
            q[:, [u, v]], np.array([len(q)], "uint32"))).reshape(-1, 3).astype(int)
    if len(p) > 4 and abs(normala[2]) > 0.7 * obsah and np.ptp(q @ (normala / obsah)) > PROHNUTI:
        lepsi = _prohnuta(p - [*p[:, :2].min(0), 0])
        t = t if lepsi is None else lepsi
    if not len(t):
        return None
    n = np.cross(q[t[:, 1]] - q[t[:, 0]], q[t[:, 2]] - q[t[:, 0]])
    opacne = n @ normala < 0
    t[opacne] = t[opacne][:, ::-1]
    return p, t, abs(normala[2]) / obsah


def _sestav(ident, plochy, atributy):
    body, steny, strechy, kusy, posun = [], [], [], [], 0
    for plocha in plochy:
        r = _plocha_na_trojuhelniky(np.asarray(plocha, float))
        if r is None:
            continue
        p, t, sklon = r
        (steny if sklon < 0.2 else strechy).append(t + posun)
        kusy.append((posun, len(p), t + posun, sklon < 0.2))
        body.append(p)
        posun += len(p)
    if not body:
        return None
    body = np.concatenate(body)
    e, n = jtsk_na_utm(body[:, 0], body[:, 1])
    body = np.column_stack([e, n, body[:, 2]])
    prazdne = np.zeros((0, 3), int)
    o = Objekt(ident, body, np.concatenate(steny) if steny else prazdne,
               np.concatenate(strechy) if strechy else prazdne, atributy, kusy)
    # Plochy mají koukat ven: záporný objem znamená, že je objekt naruby.
    q = body - body.mean(0)
    t = o.trojuhelniky
    if np.einsum("ij,ij->i", q[t[:, 0]], np.cross(q[t[:, 1]], q[t[:, 2]])).sum() < 0:
        o.steny, o.strechy = o.steny[:, ::-1], o.strechy[:, ::-1]
        o.kusy = [(z, k, t[:, ::-1], s) for z, k, t, s in o.kusy]
    _dopln_vrsky(o)
    return o


def _dopln_vrsky(o):
    """Některé střechy a mostovky jsou v datech otočené spodkem nahoru: shora by nebyly vidět a propadlo by se jimi. Dostanou i vrchní stranu."""
    nove = []
    for zacatek, pocet, t, stena in o.kusy:
        q = o.body[t]
        n = np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0])
        if stena or n[:, 2].sum() >= 0:
            continue
        vse = o.body[o.strechy]
        m = np.cross(vse[:, 1] - vse[:, 0], vse[:, 2] - vse[:, 0])
        vse, m = vse[np.abs(m[:, 2]) > 1e-6], m[np.abs(m[:, 2]) > 1e-6]
        c = q.mean(1)[:, None]                                        # nad středem kterých trojúhelníků už nic není
        hrana, k_bodu = (lambda i: vse[:, (i + 1) % 3] - vse[:, i]), (lambda i: c - vse[:, i])
        kriz = [hrana(i)[:, 0] * k_bodu(i)[:, :, 1] - hrana(i)[:, 1] * k_bodu(i)[:, :, 0] for i in range(3)]
        pod = np.all([k >= 0 for k in kriz], 0) | np.all([k <= 0 for k in kriz], 0)
        z = vse[:, 0, 2] - ((c[:, :, :2] - vse[:, 0, :2]) * m[:, :2]).sum(-1) / m[:, 2]
        volne = ~(pod & (z > c[:, :, 2] + 0.05)).any(1)
        plocha = np.linalg.norm(n, axis=1)
        if plocha[volne].sum() > 0.5 * plocha.sum():
            nove.append((zacatek, pocet, t[:, ::-1], False))
    if nove:
        o.kusy = o.kusy + nove
        o.strechy = np.concatenate([o.strechy, *(t for _, _, t, _ in nove)])


def patri(pilot, o):
    """Objekt patří tomu čtverci, ve kterém leží jeho střed – na hranicích se nic nezdvojí."""
    return bool(pilot.v_jadru(*pilot.mistni(*o.stred)))


def _zasahuje(pilot, o, navic=()):
    (e0, n0), (e1, n1) = o.body[:, :2].min(0), o.body[:, :2].max(0)
    okna = [(pilot.vychod_0, pilot.sever_0, pilot.vychod_0 + pilot.velikost_m, pilot.sever_0 + pilot.velikost_m), *navic]
    return not _mimo((e0, n0, e1, n1), okna)


def _nacti(pilot, cislo, jmeno, atributy, navic=()):
    """Objekty, které zasahují do okna nebo do některého z rámečků `navic` (východ, sever, východ, sever)."""
    okno, objekty, videne = [ramecek_jtsk(pilot)], [], set()
    for e0, n0, e1, n1 in navic:
        x, y = utm_na_jtsk([e0, e0, e1, e1], [n0, n1, n0, n1])
        okno.append((x.min(), y.min(), x.max(), y.max()))
    for shp in sorted(_rozbal(cislo, jmeno).glob("*.shp")):
        tabulka = None
        for poradi, plochy in _cti_multipatch(shp, okno):
            if tabulka is None:
                tabulka = _tabulka(shp)
            radek = {k: v[poradi] for k, v in tabulka.items()}
            ident = str(radek["BUDID_VYH"])
            o = _sestav(ident, plochy, {k: float(radek[v]) for k, v in atributy.items()})
            if o is None or not _zasahuje(pilot, o, navic):
                continue
            klic = (ident, tuple(o.body.min(0).round(1)), len(o.body))
            if klic in videne:
                continue
            videne.add(klic)
            objekty.append(o)
    return objekty


def stahni_modely():
    _rozbal(MODEL_BUDOV, "budovy")
    _rozbal(DOPLNENE_OBJEKTY, "doplnene_objekty")


def nacti_budovy(pilot):
    return _nacti(pilot, MODEL_BUDOV, "budovy",
                  {"vyska_m": "RELVYS_BUD", "vyska_okapu_m": "RELVYS_OKA", "nejvyssi_bod_m": "NMVYS_BUD"})


def nacti_mosty_a_zdi(pilot, linie=()):
    """Mosty, které do okna zasahují jen kouskem, se načtou celé, aby je všechny čtverce viděly stejně."""
    return _nacti(pilot, DOPLNENE_OBJEKTY, "doplnene_objekty", {}, [l["geometrie"].buffer(5).bounds for l in linie if l["druh"] in ("most", "lavka")])


def bez_povlaku(pilot, teren, ostatni, mostni):
    """Hráze a břehy vede model města jako plochy položené na zem. Kde nic nevyčnívá, stačí terén: povlak by zakryl trávu betonem. `mostni`: id objektů, které patří k mostům."""
    from . import teren as T
    ven = []
    for o in ostatni:
        if o.id.isdigit() and id(o) not in mostni and len(o.strechy):
            kusy = []
            for z, k, t, stena in o.kusy:
                if not stena:
                    r = o.body[t]                                                       # (počet, 3, 3)
                    b = np.concatenate([r, (r + r[:, [1, 2, 0]]) / 2, r.mean(1, keepdims=True)], axis=1)
                    nad = (b[..., 2].ravel() - T.vyska_v(pilot, teren, b[..., 0].ravel(), b[..., 1].ravel())).reshape(len(t), -1).max(1)
                    t = t[nad > POVLAK]
                if len(t):
                    kusy.append((z, k, t, stena))
            strechy = [t for _, _, t, stena in kusy if not stena]
            if not kusy:
                continue
            o.kusy, o.strechy = kusy, np.concatenate(strechy) if strechy else np.empty((0, 3), int)
        ven.append(o)
    return ven
