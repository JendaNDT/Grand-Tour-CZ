"""Budovy, mosty a zdi z otevřeného 3D modelu Plzně 2024."""
import struct
import zipfile
from dataclasses import dataclass, field

import mapbox_earcut
import numpy as np
import pyogrio
import trimesh

from .nastaveni import SUROVA
from .souradnice import jtsk_na_utm, ramecek_jtsk
from .stahovani import stahni

STAZENI = "https://opendata.plzen.eu/public/opendata/download-file/{}"
MODEL_BUDOV, DOPLNENE_OBJEKTY = 38956, 38964


@dataclass
class Objekt:
    id: str
    body: np.ndarray                 # (n, 3) východ, sever, výška Bpv
    steny: np.ndarray                # (m, 3) trojúhelníky – svislé plochy
    strechy: np.ndarray              # (m, 3) trojúhelníky – vše ostatní
    atributy: dict = field(default_factory=dict)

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


def _cti_multipatch(cesta, okno):
    """Vrátí (pořadí záznamu, seznam ploch) pro objekty zasahující do okna v S-JTSK."""
    b = memoryview(cesta.read_bytes())
    x0, y0, x1, y1 = struct.unpack("<4d", b[36:68])
    if x1 < okno[0] or x0 > okno[2] or y1 < okno[1] or y0 > okno[3]:
        return
    o, poradi = 100, -1
    while o < len(b):
        poradi += 1
        delka = struct.unpack(">i", b[o + 4:o + 8])[0] * 2
        z = b[o + 8:o + 8 + delka]
        o += 8 + delka
        typ = struct.unpack("<i", z[:4])[0]
        if typ == 0:
            continue
        if typ != 31:
            raise RuntimeError(f"{cesta.name}: neznámý typ geometrie {typ}")
        x0, y0, x1, y1 = struct.unpack("<4d", z[4:36])
        if x1 < okno[0] or x0 > okno[2] or y1 < okno[1] or y0 > okno[3]:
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
    if not len(t):
        return None
    n = np.cross(q[t[:, 1]] - q[t[:, 0]], q[t[:, 2]] - q[t[:, 0]])
    opacne = n @ normala < 0
    t[opacne] = t[opacne][:, ::-1]
    return p, t, abs(normala[2]) / obsah


def _sestav(ident, plochy, atributy):
    body, steny, strechy, posun = [], [], [], 0
    for plocha in plochy:
        r = _plocha_na_trojuhelniky(np.asarray(plocha, float))
        if r is None:
            continue
        p, t, sklon = r
        (steny if sklon < 0.2 else strechy).append(t + posun)
        body.append(p)
        posun += len(p)
    if not body:
        return None
    body = np.concatenate(body)
    e, n = jtsk_na_utm(body[:, 0], body[:, 1])
    body = np.column_stack([e, n, body[:, 2]])
    prazdne = np.zeros((0, 3), int)
    o = Objekt(ident, body, np.concatenate(steny) if steny else prazdne,
               np.concatenate(strechy) if strechy else prazdne, atributy)
    # Plochy mají koukat ven: záporný objem znamená, že je objekt naruby.
    q = body - body.mean(0)
    t = o.trojuhelniky
    if np.einsum("ij,ij->i", q[t[:, 0]], np.cross(q[t[:, 1]], q[t[:, 2]])).sum() < 0:
        o.steny, o.strechy = o.steny[:, ::-1], o.strechy[:, ::-1]
    return o


def _uvnitr(pilot, o):
    # Objekt patří té dlaždici, ve které leží jeho střed – na hranicích se nic nezdvojí.
    e, n = o.stred
    return 0 <= e - pilot.vychod_0 < pilot.velikost_m and 0 <= n - pilot.sever_0 < pilot.velikost_m


def _nacti(pilot, cislo, jmeno, atributy):
    okno, objekty, videne = ramecek_jtsk(pilot), [], set()
    for shp in sorted(_rozbal(cislo, jmeno).glob("*.shp")):
        tabulka = None
        for poradi, plochy in _cti_multipatch(shp, okno):
            if tabulka is None:
                tabulka = pyogrio.read_dataframe(shp, read_geometry=False)
            radek = tabulka.iloc[poradi]
            ident = str(radek["BUDID_VYH"])
            o = _sestav(ident, plochy, {k: float(radek[v]) for k, v in atributy.items()})
            if o is None or not _uvnitr(pilot, o):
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


def nacti_mosty_a_zdi(pilot):
    return _nacti(pilot, DOPLNENE_OBJEKTY, "doplnene_objekty", {})


def uloz_glb(pilot, budovy, ostatni, cil):
    """Model v metrech, osa Y nahoru. X = východ, Z = jih, počátek ve středu čtverce."""
    barvy = {"stena": (222, 207, 180), "strecha": (158, 84, 62), "ostatni": (150, 150, 148)}
    materialy = {k: trimesh.visual.material.PBRMaterial(
        name=k, baseColorFactor=(*v, 255), metallicFactor=0.0, roughnessFactor=0.9) for k, v in barvy.items()}
    scena = trimesh.Scene()

    def pridej(o, predpona, poradi, casti):
        x, y = pilot.mistni(o.body[:, 0], o.body[:, 1])
        body = np.column_stack([x, o.body[:, 2] - pilot.vyska_pocatku_m, y])
        for nazev, troj in casti:
            if len(troj):
                # sever→jih zrcadlí souřadnice a výměna os Y/Z je zrcadlí zpět: pořadí bodů zůstává
                m = trimesh.Trimesh(body, troj, process=False)
                m.remove_unreferenced_vertices()
                m.unmerge_vertices()
                m.visual = trimesh.visual.TextureVisuals(material=materialy[nazev])
                jmeno = f"{predpona}_{poradi:04d}_{o.id}_{nazev}"
                scena.add_geometry(m, node_name=jmeno, geom_name=jmeno)

    for i, o in enumerate(budovy):
        pridej(o, "budova", i, (("stena", o.steny), ("strecha", o.strechy)))
    for i, o in enumerate(ostatni):
        pridej(o, "objekt", i, (("ostatni", o.trojuhelniky),))
    scena.export(cil)
    return cil
