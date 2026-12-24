"""Vyrobí model auta Radbuza (smyšlený český liftback) a uloží ho pro Unreal.

Spuštění:  blender --background --factory-startup --python auta/radbuza.py [-- --obrazky SLOŽKA]
Metry, X = dopředu, Y = doleva, Z = nahoru, počátek na zemi uprostřed mezi koly.

Karoserie je dutá: z plného tvaru se vyřízne vnitřek, okna a dveře řidiče, které se otevírají. Kde je sedadlo, volant,
klika a pant, zapíše skript do mista.json. Čte to postava/clovek.py (pohyb nastupování) a do_unrealu/auto.py.
"""
import json
import math
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

SLOZKA = Path(__file__).resolve().parent
CIL = SLOZKA.parent / "vystup" / "auta" / "radbuza"

NAPRAVA = 1.30        # vzdálenost nápravy od středu auta
ROZCHOD = 0.735       # vzdálenost středu kola od osy auta
KOLO = 0.31           # poloměr kola
SIRKA_PNEU = 0.195
NADKOLI = 0.365

# Místa pro řidiče
PANT = (0.745, 0.858)                       # svislá osa, kolem které se otevírají dveře řidiče (x, y)
SEDADLO = (-0.18, 0.36, 0.49)               # kyčle sedícího řidiče
VOLANT, VOLANT_R, VOLANT_SKLON = (0.24, 0.36, 0.91), 0.18, 25      # střed, poloměr a náklon ve stupních
PODLAHA = 0.26
KLIKA, MADLO = (-0.100, 0.800), (-0.075, 0.700)     # vnější klika a vnitřní madlo dveří (x, z)
SKLOPENI = 14                               # sklon opěradla ve stupních

MATERIALY = {         # název: (barva, kovovost, drsnost, svítivost)
    "Lak": ((0.33, 0.012, 0.018), 0.35, 0.28, 0),
    "Plast": ((0.012, 0.012, 0.013), 0, 0.62, 0),
    "Sklo": ((0.010, 0.014, 0.016), 0, 0.06, 0),
    "Chrom": ((0.62, 0.63, 0.65), 1, 0.18, 0),
    "Znacka": ((0.85, 0.85, 0.85), 0, 0.45, 0),
    "SvetloPredni": ((0.80, 0.83, 0.86), 0.15, 0.10, 0),
    "SvetloZadni": ((0.42, 0.006, 0.008), 0, 0.14, 0),
    "Blinkr": ((0.75, 0.22, 0.01), 0, 0.16, 0),
    "Pneu": ((0.016, 0.016, 0.017), 0, 0.85, 0),
    "Disk": ((0.42, 0.43, 0.45), 0.9, 0.32, 0),
    "Brzda": ((0.10, 0.10, 0.10), 0.6, 0.55, 0),
    "LakStrechy": ((0.33, 0.012, 0.018), 0.35, 0.28, 0),          # jen při stavbě, aby se poznala hrana mezi kabinou a kapotou
    "Vnitrek": ((0.055, 0.055, 0.058), 0, 0.80, 0),
    "Calouneni": ((0.075, 0.080, 0.092), 0, 0.92, 0),
}


# ---------------------------------------------------------------- tvary

def krivka(body):
    """Hladká křivka přes zadané body (Catmull–Rom); mimo rozsah drží krajní hodnotu."""
    x, y = np.array(sorted(body), float).T
    sklon = np.gradient(y, x)

    def f(q):
        q = np.clip(q, x[0], x[-1])
        i = np.clip(np.searchsorted(x, q, side="right") - 1, 0, len(x) - 2)
        h = x[i + 1] - x[i]
        t = (q - x[i]) / h
        return ((2 * t**3 - 3 * t**2 + 1) * y[i] + (t**3 - 2 * t**2 + t) * h * sklon[i]
                + (3 * t**2 - 2 * t**3) * y[i + 1] + (t**3 - t**2) * h * sklon[i + 1])
    return f


class Tvar:
    """Uzavřené těleso z vodorovných řezů. Řez je zaoblený obdélník: úhel 0 = střed předku, pí = střed zadku."""

    def __init__(self, sirka, predek, zadek, spodek, hrana, klenba, stred, n_vpredu, n_vzadu, r_nahore, r_dole):
        self.__dict__.update(locals())

    def _zuzeni(self, x, z):
        nahore = np.clip((z - (self.hrana(x) - self.r_nahore)) / self.r_nahore, 0, 1)
        dole = np.clip(((self.spodek(x) + self.r_dole) - z) / self.r_dole, 0, 1)
        return self.r_nahore * (1 - np.sqrt(1 - nahore**2)) + self.r_dole * (1 - np.sqrt(1 - dole**2))

    def obrys(self, uhel, z):
        """Bod boku ve výšce z."""
        c, s = np.cos(uhel), np.sin(uhel)
        x = self.stred + c
        for _ in range(3):           # výška hrany závisí na x, proto pár opakování
            u = self._zuzeni(x, z)
            w = self.sirka(z) - u
            a = np.where(c >= 0, self.predek(z) - u - self.stred, self.stred - self.zadek(z) - u)
            n = np.where(c >= 0, self.n_vpredu, self.n_vzadu)
            x = self.stred + np.sign(c) * a * np.abs(c) ** (2 / n)
        return np.stack([x, w * np.abs(s) ** (2 / n), np.broadcast_to(z, np.shape(x))], -1)

    def uhel_y(self, y, z, vpredu=True):
        n = self.n_vpredu if vpredu else self.n_vzadu
        a = np.arcsin(np.clip(np.abs(y) / self.sirka(z), 0, 1) ** (n / 2))
        return a if vpredu else np.pi - a

    def uhel_x(self, x, z):
        vpredu = x >= self.stred
        a = np.where(vpredu, self.predek(z) - self.stred, self.stred - self.zadek(z))
        n = np.where(vpredu, self.n_vpredu, self.n_vzadu)
        u = np.arccos(np.clip(np.abs(x - self.stred) / a, 0, 1) ** (n / 2))
        return np.where(vpredu, u, np.pi - u)

    def vrch(self, x, y):
        """Výška střechy nebo kapoty. Vyklenutí ke všem krajům plynule mizí, jinak by na kraji vznikl zlom."""
        z = self.hrana(x)
        w = np.maximum(self.sirka(z) - self.r_nahore, 1e-3)
        a = np.where(x >= self.stred, self.predek(z) - self.stred, self.stred - self.zadek(z)) - self.r_nahore
        return z + self.klenba(x) * (1 - np.clip(np.abs(y) / w, 0, 1) ** 2) * (1 - np.clip(np.abs(x - self.stred) / a, 0, 1) ** 4)

    def sit(self, podel=170, svisle=32, pres=30):
        hrube = np.linspace(0, np.pi, 6000)
        b = self.obrys(hrube, np.full_like(hrube, float(self.hrana(self.stred)) * 0.75))
        s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(b, axis=0), axis=1))]
        uhly = np.interp(np.linspace(0, s[-1], podel), s, hrube)
        xr = self.obrys(uhly, np.full_like(uhly, float(self.hrana(self.stred)) * 0.8))[:, 0]
        v = 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, svisle))
        v = 0.45 * v + 0.55 * np.linspace(0, 1, svisle)
        boky = [self.obrys(uhly, self.spodek(xr) + (self.hrana(xr) - self.spodek(xr)) * q) for q in v]
        # Spodek a vršek jsou z prstenců, které se stahují do středu. Řady bodů se tak nikde neskládají na sebe.
        def prstenec(okraj, k, vyska):
            x, y = self.stred + (okraj[:, 0] - self.stred) * k, okraj[:, 1] * k
            return np.stack([x, y, vyska(x, y)], -1)
        dole = [prstenec(boky[0], k, lambda x, y: self.spodek(x)) for k in np.linspace(0, 1, 7)[:-1]]
        nahore = [prstenec(boky[-1], k, self.vrch) for k in np.linspace(1, 0, pres)[1:]]
        body = np.stack(dole + boky + nahore)
        body[:, [0, -1], 1] = 0           # švy vpředu a vzadu přesně na ose, jinak by těleso nebylo uzavřené
        return body


KAROSERIE = Tvar(
    sirka=krivka([(0.15, 0.775), (0.28, 0.825), (0.45, 0.853), (0.60, 0.860), (0.75, 0.848), (0.96, 0.805)]),
    predek=krivka([(0.15, 2.02), (0.28, 2.11), (0.42, 2.145), (0.52, 2.130), (0.60, 2.085), (0.72, 2.050), (0.85, 1.98)]),
    zadek=krivka([(0.15, -2.04), (0.28, -2.14), (0.44, -2.185), (0.54, -2.170), (0.62, -2.125), (0.80, -2.115), (0.99, -2.06)]),
    spodek=krivka([(-2.2, 0.27), (-1.8, 0.20), (-1.0, 0.17), (1.0, 0.17), (1.8, 0.19), (2.2, 0.22)]),
    hrana=krivka([(-2.2, 0.955), (-1.6, 0.950), (-0.8, 0.925), (0.0, 0.910), (0.9, 0.880), (1.5, 0.815), (1.9, 0.745), (2.2, 0.695)]),
    klenba=krivka([(-2.2, 0.018), (-1.5, 0.030), (0.8, 0.045), (1.6, 0.042), (2.2, 0.020)]),
    stred=0.0, n_vpredu=6.5, n_vzadu=8.0, r_nahore=0.050, r_dole=0.050)

KABINA = Tvar(
    sirka=krivka([(0.84, 0.800), (0.95, 0.772), (1.10, 0.715), (1.25, 0.655), (1.41, 0.590)]),
    predek=krivka([(0.84, 1.010), (0.95, 0.830), (1.10, 0.585), (1.25, 0.345), (1.36, 0.160), (1.41, 0.060)]),
    zadek=krivka([(0.84, -1.900), (0.95, -1.720), (1.10, -1.430), (1.25, -1.150), (1.36, -0.945), (1.41, -0.850)]),
    spodek=lambda x: np.full(np.shape(x), 0.84), hrana=lambda x: np.full(np.shape(x), 1.405),
    klenba=krivka([(-1.0, 0.020), (-0.4, 0.034), (0.2, 0.022)]),
    stred=-0.35, n_vpredu=8.0, n_vzadu=8.0, r_nahore=0.055, r_dole=0.001)


# ---------------------------------------------------------------- stavba sítě

def strany(zrcadlit):
    """True = obě strany auta, False = jak je zadáno (vlevo), -1 = jen zrcadlově (vpravo)."""
    return (1, -1) if zrcadlit is True else (-1,) if zrcadlit == -1 else (1,)


class Stavba:
    """Sbírá plochy jednoho modelu, pro každý bod si pamatuje i souřadnice obrázku."""

    def __init__(self):
        self.bm = bmesh.new()
        self.uv = self.bm.loops.layers.uv.new("UVMap")
        self.sloty = []

    def slot(self, material):
        if material not in self.sloty:
            self.sloty.append(material)
        return self.sloty.index(material)

    def mrizka(self, body, material, zrcadlit=False, uv=None, obratit=False):
        r, s = body.shape[:2]
        for strana in strany(zrcadlit):
            v = [[self.bm.verts.new((p[0], p[1] * strana, p[2])) for p in rada] for rada in body]
            for i in range(r - 1):
                for j in range(s - 1):
                    q = [(i, j), (i, j + 1), (i + 1, j + 1), (i + 1, j)]
                    if (strana == 1) == obratit:
                        q.reverse()
                    f = self.bm.faces.new([v[a][b] for a, b in q])
                    f.material_index, f.smooth = self.slot(material), True
                    for smycka, (a, b) in zip(f.loops, q):
                        smycka[self.uv].uv = (b / (s - 1), a / (r - 1)) if uv else (body[a][b][0] * 0.25, body[a][b][2] * 0.25)

    def plat(self, bod, material, na=16, nb=8, odsazeni=0.004, zrcadlit=False, uv=None):
        """Plát kopírující karoserii. bod(a, b) pro a, b od 0 do 1 vrací místo na povrchu."""
        a, b = np.meshgrid(np.linspace(0, 1, na), np.linspace(0, 1, nb))
        p, h = bod(a, b), 1e-4
        kolmo = np.cross(bod(a + h, b) - bod(a - h, b), bod(a, b + h) - bod(a, b - h))
        kolmo /= np.maximum(np.linalg.norm(kolmo, axis=-1, keepdims=True), 1e-12)
        ven = p - np.array([np.clip(p[..., 0], -1.2, 1.2).mean(), 0, 0.6])
        otocit = (kolmo * ven).sum() < 0
        kolmo = -kolmo if otocit else kolmo
        self.mrizka(p + kolmo * odsazeni, material, zrcadlit, uv, obratit=otocit)

    def pridej(self, objekt_bm, material, matice=Matrix(), zrcadlit=False, hladce=True):
        for strana in strany(zrcadlit):
            m = Matrix.Scale(-1, 4, (0, 1, 0)) @ matice if strana == -1 else matice
            mapa = {v: self.bm.verts.new(m @ v.co) for v in objekt_bm.verts}
            for f in objekt_bm.faces:
                vrcholy = [mapa[v] for v in f.verts]
                n = self.bm.faces.new(vrcholy[::-1] if strana == -1 else vrcholy)
                n.material_index, n.smooth = self.slot(material), hladce
        objekt_bm.free()

    def objekt(self, jmeno, spoj=1e-5):
        bmesh.ops.remove_doubles(self.bm, verts=self.bm.verts, dist=spoj)
        bmesh.ops.dissolve_degenerate(self.bm, dist=1e-6, edges=self.bm.edges)
        sit = bpy.data.meshes.new(jmeno)
        self.bm.to_mesh(sit)
        self.bm.free()
        o = bpy.data.objects.new(jmeno, sit)
        bpy.context.collection.objects.link(o)
        for m in self.sloty:
            sit.materials.append(material(m))
        return o


def material(nazev):
    if nazev in bpy.data.materials:
        return bpy.data.materials[nazev]
    barva, kov, drsnost, _ = MATERIALY[nazev]
    m = bpy.data.materials.new(nazev)
    m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = (*barva, 1)
    b.inputs["Metallic"].default_value, b.inputs["Roughness"].default_value = kov, drsnost
    if nazev == "Lak":
        b.inputs["Coat Weight"].default_value = 1
    if nazev == "Znacka" and (SLOZKA / "znacka.png").exists():
        t = m.node_tree.nodes.new("ShaderNodeTexImage")
        t.image = bpy.data.images.load(str(SLOZKA / "znacka.png"))
        m.node_tree.links.new(t.outputs["Color"], b.inputs["Base Color"])
    m.diffuse_color = (*barva, 1)
    return m


def kvadr(rozmer, zkoseni=0.0, deleni=2):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1)
    bmesh.ops.scale(bm, verts=bm.verts, vec=rozmer)
    if zkoseni:
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=zkoseni, segments=deleni, affect="EDGES", profile=0.5)
    return bm


def valec(polomer, delka, stran=24, osa="Y"):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=stran, radius1=polomer, radius2=polomer, depth=delka)
    if osa != "Z":
        bmesh.ops.rotate(bm, verts=bm.verts, matrix=Matrix.Rotation(math.pi / 2, 3, "X" if osa == "Y" else "Y"))
    return bm


def rotacni(profil, stran=56):
    """Rotační těleso kolem osy Y z profilu (poloměr, y)."""
    u = np.linspace(0, 2 * np.pi, stran + 1)
    return np.array([[(r * np.cos(a), y, r * np.sin(a)) for a in u] for r, y in profil])


def mezi(a, b, t):
    return a + (b - a) * t


# ---------------------------------------------------------------- auto

def hranol(body, od, do, material, osa="Y"):
    """Hranol z mnohoúhelníku. Osa Y: body jsou (x, z), osa X: body jsou (y, z)."""
    s = Stavba()
    kam = (lambda b, q: (b[0], q, b[1])) if osa == "Y" else (lambda b, q: (q, b[0], b[1]))
    dno, vrch = [[s.bm.verts.new(kam(b, q)) for b in body] for q in (od, do)]
    n = len(body)
    for f in [dno, vrch] + [[dno[i], dno[(i + 1) % n], vrch[(i + 1) % n], vrch[i]] for i in range(n)]:
        s.bm.faces.new(f).material_index = s.slot(material)
    bmesh.ops.recalc_face_normals(s.bm, faces=s.bm.faces)
    return s.objekt("rez")


def rez(o, nastroj, jak="DIFFERENCE"):
    """Spojí nebo odečte dvě tělesa, nástroj pak zmizí. Nové plochy dostanou materiál nástroje."""
    m = o.modifiers.new("rez", "BOOLEAN")
    m.object, m.operation, m.solver, m.material_mode = nastroj, jak, "EXACT", "TRANSFER"
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.modifier_apply(modifier=m.name)
    bpy.data.objects.remove(nastroj)
    bm = bmesh.new()
    bm.from_mesh(o.data)
    diry = sum(not e.is_manifold for e in bm.edges)
    bm.free()
    if diry or not o.data.polygons:
        raise SystemExit(f"Karoserie po řezu není uzavřené těleso ({diry} volných hran).")


def sloupek_a(z):
    """Přední hrana okna řidiče v dané výšce."""
    return KABINA.predek(z) - 0.175


def sloupek_c(z):
    return KABINA.zadek(z) + 0.330


def tvar_dveri(okraj=0.0):
    """Obrys dveří řidiče při pohledu z boku (x, z), případně o `okraj` větší. Je vypuklý."""
    a, b = float(sloupek_a(0.94)) + 0.05, float(sloupek_a(1.350)) + 0.05
    sklon = (b - a) / 0.41
    p = [(0.745, 0.285), (0.745, 0.94 + (0.745 - a) / sklon), (b, 1.350), (-0.260, 1.350), (-0.260, 0.285)]
    v = []
    for i in range(len(p)):              # každou hranu posunout ven a najít nové průsečíky
        h = []
        for q, r in ((p[i - 1], p[i]), (p[i], p[(i + 1) % len(p)])):
            d = np.subtract(r, q)
            n = np.array([-d[1], d[0]]) / np.hypot(*d)
            n = n if n @ (np.array([0.2, 0.7]) - q) < 0 else -n
            h.append((n, n @ q + okraj))
        v.append(tuple(np.linalg.solve([h[0][0], h[1][0]], [h[0][1], h[1][1]])))
    return v


def karoserie():
    """Karoserie bez dveří řidiče a zvlášť dveře řidiče."""
    C, zaklad = KABINA, []
    vnitrek = Tvar(sirka=lambda z: C.sirka(z) - 0.035, predek=lambda z: C.predek(z) - 0.045, zadek=lambda z: C.zadek(z) + 0.060,
                   spodek=lambda x: np.full(np.shape(x), 0.90), hrana=lambda x: np.full(np.shape(x), 1.375), klenba=C.klenba,
                   stred=C.stred, n_vpredu=8.0, n_vzadu=8.0, r_nahore=0.045, r_dole=0.001)
    for tvar, latka in ((KAROSERIE, "Lak"), (C, "LakStrechy"), (vnitrek, "Vnitrek")):
        s = Stavba()
        s.mrizka(tvar.sit(), latka, zrcadlit=True)
        o = s.objekt("cast")
        bm = bmesh.new()
        bm.from_mesh(o.data)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(o.data)
        bm.free()
        zaklad.append(o)
    telo, kabina, vnitrek = zaklad
    rez(telo, kabina, "UNION")
    for x in (NAPRAVA, -NAPRAVA):       # výřezy pro kola, uvnitř černé
        for strana in (1, -1):
            s = Stavba()
            s.pridej(valec(NADKOLI, 0.42, 64), "Plast", Matrix.Translation((x, strana * 0.75, KOLO + 0.012)))
            rez(telo, s.objekt("rez"))
    rez(telo, vnitrek)
    rez(telo, hranol([(0.80, PODLAHA), (0.80, 0.92), (-0.93, 0.92), (-0.93, PODLAHA)], -0.765, 0.765, "Vnitrek"))
    vysky = np.linspace(0.958, 1.325, 7)
    rez(telo, hranol([(-0.225, vysky[-1]), (-0.225, vysky[0])] + [(float(sloupek_a(z)), z) for z in vysky], -1.2, 1.2, "Plast"))
    rez(telo, hranol([(-0.295, vysky[-1]), (-0.295, vysky[0])] + [(float(sloupek_c(z)), z) for z in vysky], -1.2, 1.2, "Plast"))
    for z0, z1, okraj, od, do in ((0.960, 1.328, 0.095, 0.0, 1.2), (1.010, 1.323, 0.105, -2.1, -0.9)):     # přední a zadní sklo
        vysky = np.linspace(z0, z1, 5)
        kraj = [(float(C.sirka(z)) - okraj, z) for z in vysky]
        rez(telo, hranol(kraj + [(-y, z) for y, z in kraj[::-1]], od, do, "Plast", "X"))
    dvere = telo.copy()
    dvere.data = telo.data.copy()
    bpy.context.collection.objects.link(dvere)
    rez(dvere, hranol(tvar_dveri(), 0.45, 1.2, "Lak"), "INTERSECT")
    rez(telo, hranol(tvar_dveri(0.0035), 0.45, 1.2, "Plast"))
    return telo, dvere


def odeber_dvere(o):
    """Z ozdob vyřízne to, co patří na dveře řidiče, a vrátí to jako samostatný model."""
    p = tvar_dveri()
    roviny = []
    for i in range(len(p)):
        d = np.subtract(p[(i + 1) % len(p)], p[i])
        n = np.array([-d[1], d[0]]) / np.hypot(*d)
        n = n if n @ (np.array([0.2, 0.7]) - p[i]) < 0 else -n
        roviny.append((Vector((p[i][0], 0, p[i][1])), Vector((n[0], 0, n[1]))))
    bm = bmesh.new()
    bm.from_mesh(o.data)
    kandidati = lambda: [f for f in bm.faces if f.calc_center_median().y > 0.5 and
                         any(v.co.y > 0.5 and -0.30 < v.co.x < 0.80 and 0.27 < v.co.z < 1.36 for v in f.verts)]
    for misto, ven in roviny:
        f = kandidati()
        bmesh.ops.bisect_plane(bm, geom=list({*f, *(e for q in f for e in q.edges), *(v for q in f for v in q.verts)}),
                               dist=1e-5, plane_co=misto, plane_no=ven)
    bm.faces.index_update()
    na_dverich = {f.index for f in bm.faces if f.calc_center_median().y > 0.5 and all((f.calc_center_median() - m) @ n < 0 for m, n in roviny)}
    bm.to_mesh(o.data)
    bm.free()
    dvere = o.copy()
    dvere.data = o.data.copy()
    bpy.context.collection.objects.link(dvere)
    for kus, smazat in ((o, lambda i: i in na_dverich), (dvere, lambda i: i not in na_dverich)):
        bm = bmesh.new()
        bm.from_mesh(kus.data)
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if smazat(f.index)], context="FACES")
        bm.to_mesh(kus.data)
        bm.free()
    return dvere


def ozdoby():
    """Všechno, co je na karoserii přidělané. Vrátí ozdoby, díly dveří řidiče, skla, sklo dveří a světla."""
    s, sv, dv, sk, ds = [Stavba() for _ in range(5)]
    K, C = KAROSERIE, KABINA

    def na_boku(t, x0, x1, z0, z1):     # x0, x1 mohou být funkce výšky
        def f(a, b):
            z = mezi(z0, z1, b)
            xa, xb = (q(z) if callable(q) else np.full_like(z, q) for q in (x0, x1))
            return t.obrys(t.uhel_x(mezi(xa, xb, a), z), z)
        return f

    def na_cele(t, y0, y1, z0, z1, vpredu=True):
        def f(a, b):
            z = mezi(z0, z1, b)
            ya, yb = (q(z) if callable(q) else np.full_like(z, q) for q in (y0, y1))
            y = mezi(ya, yb, a)
            p = t.obrys(t.uhel_y(y, z, vpredu), z)
            p[..., 1] *= np.sign(y) + (y == 0)
            return p
        return f

    def kolem_rohu(t, y0, x1, z0, z1, vpredu=True, zkos=0.0):
        """Od místa y0 na čele kolem rohu až po místo x1 na boku."""
        def f(a, b):
            z = mezi(z0, z1, b)
            u0, u1 = t.uhel_y(np.full_like(z, y0), z, vpredu), t.uhel_x(np.full_like(z, x1), z)
            # Rovnoměrně podle délky, jinak by se body nahrnuly do rohu.
            jemne = np.linspace(0, 1, 200)
            c = t.obrys(mezi(u0.mean(), u1.mean(), jemne), np.full(200, z.mean()))
            d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))]
            q = np.interp(a * d[-1], d, jemne)
            z = mezi(z0 + zkos * a, z1 - zkos * 0.4 * a, b)
            return t.obrys(mezi(u0, u1, q), z)
        return f

    # okna: černý rámeček kolem otvoru a v něm průhledné sklo, o kousek větší než otvor
    for x0, x1, z0, z1 in ((lambda z: sloupek_a(z) + 0.045, lambda z: sloupek_c(z) - 0.045, 0.935, 0.958),
                           (lambda z: sloupek_a(z) + 0.045, lambda z: sloupek_c(z) - 0.045, 1.325, 1.345),
                           (lambda z: sloupek_a(z) + 0.045, sloupek_a, 0.958, 1.325), (-0.225, -0.295, 0.958, 1.325),
                           (sloupek_c, lambda z: sloupek_c(z) - 0.045, 0.958, 1.325)):
        s.plat(na_boku(C, x0, x1, z0, z1), "Plast", 40 if z1 - z0 < 0.1 else 4, 3 if z1 - z0 < 0.1 else 12, 0.003, True)
    predni = na_boku(C, lambda z: sloupek_a(z) + 0.008, -0.217, 0.950, 1.333)
    sk.plat(predni, "Sklo", 24, 12, -0.010, -1)
    ds.plat(predni, "Sklo", 24, 12, -0.010)
    sk.plat(na_boku(C, -0.303, lambda z: sloupek_c(z) - 0.008, 0.950, 1.333), "Sklo", 24, 12, -0.010, True)
    for z0, z1, okraj, vpredu in ((0.935, 1.350, 0.065, True), (0.985, 1.345, 0.075, False)):
        kraj = lambda k: (lambda z: C.sirka(z) - okraj - k)
        opak = lambda k: (lambda z: okraj + k - C.sirka(z))
        dole, nahore = z0 + 0.025, z1 - 0.022
        s.plat(na_cele(C, opak(0), kraj(0), z0, dole, vpredu), "Plast", 34, 3, 0.003)
        s.plat(na_cele(C, opak(0), kraj(0), nahore, z1, vpredu), "Plast", 34, 3, 0.003)
        s.plat(na_cele(C, kraj(0.03), kraj(0), dole, nahore, vpredu), "Plast", 3, 12, 0.003, True)
        sk.plat(na_cele(C, opak(0.022), kraj(0.022), dole - 0.008, nahore + 0.008, vpredu), "Sklo", 34, 12, -0.010)

    # předek
    s.plat(na_cele(K, -0.415, 0.415, 0.592, 0.690), "Plast", 24, 6, 0.006)
    for z in (0.615, 0.641, 0.667):
        s.plat(na_cele(K, -0.405, 0.405, z - 0.004, z + 0.004), "Chrom", 24, 3, 0.012)
    s.plat(na_cele(K, -0.055, 0.055, 0.606, 0.676), "Chrom", 6, 4, 0.016)
    s.plat(kolem_rohu(K, 0.425, 1.800, 0.582, 0.704, True, 0.022), "Plast", 26, 7, 0.005, True)
    sv.plat(kolem_rohu(K, 0.440, 1.905, 0.594, 0.694, True, 0.014), "SvetloPredni", 24, 7, 0.013, True)
    sv.plat(kolem_rohu(K, 0.815, 1.815, 0.606, 0.684, True, 0.006), "Blinkr", 12, 6, 0.015, True)
    s.plat(na_cele(K, -0.52, 0.52, 0.255, 0.355), "Plast", 24, 5, 0.006)
    s.plat(na_cele(K, -0.26, 0.26, 0.408, 0.520), "Znacka", 14, 4, 0.016, uv=True)

    # zadek
    s.plat(kolem_rohu(K, 0.470, -1.845, 0.640, 0.868, False, 0.030), "Plast", 26, 8, 0.004, True)
    sv.plat(kolem_rohu(K, 0.482, -1.860, 0.652, 0.856, False, 0.028), "SvetloZadni", 24, 8, 0.013, True)
    sv.plat(kolem_rohu(K, 0.500, -2.02, 0.700, 0.738, False), "SvetloPredni", 14, 3, 0.017, True)
    s.plat(na_cele(K, -0.44, 0.44, 0.655, 0.850, False), "Plast", 24, 6, 0.003)
    s.plat(na_cele(K, 0.26, -0.26, 0.692, 0.804, False), "Znacka", 14, 4, 0.012, uv=True)
    s.plat(na_cele(K, -0.40, 0.40, 0.852, 0.872, False), "Chrom", 20, 3, 0.012)
    s.plat(na_cele(K, -0.60, 0.60, 0.285, 0.350, False), "Plast", 24, 4, 0.006)

    # nárazníkové lišty, boční lišta, prahy
    s.plat(kolem_rohu(K, 0.0, 1.690, 0.532, 0.562), "Plast", 60, 4, 0.010, True)
    s.plat(kolem_rohu(K, 0.0, -1.690, 0.548, 0.578, False), "Plast", 60, 4, 0.010, True)
    s.plat(na_boku(K, 0.915, -0.915, 0.485, 0.535), "Plast", 40, 5, 0.012, True)
    s.plat(na_boku(K, 0.930, -0.930, 0.215, 0.275), "Plast", 40, 4, 0.006, True)

    # spáry dveří, kapoty a víka kufru
    spara = 0.0032
    for x, kde in ((0.745, -1), (-0.260, -1), (-1.030, True)):       # dveře řidiče mají spáru skutečnou
        s.plat(na_boku(K, x + spara, x - spara, 0.285, 0.905), "Plast", 2, 34, 0.0025, kde)
    s.plat(na_boku(K, 0.745, -1.030, 0.285 - spara, 0.285 + spara), "Plast", 40, 2, 0.0025, -1)
    s.plat(na_boku(K, -0.260, -1.030, 0.285 - spara, 0.285 + spara), "Plast", 20, 2, 0.0025)
    s.plat(na_cele(K, -0.62, 0.62, 0.636 - spara, 0.636 + spara, False), "Plast", 24, 2, 0.0025)

    def kapota(a, b):
        x = mezi(1.945, 0.90, b)
        y = mezi(0.600, 0.690, b) + (a - 0.5) * 2 * spara
        return np.stack([x, y, K.vrch(x, y)], -1)
    s.plat(kapota, "Plast", 2, 30, 0.0025, True)

    # lem kolem nadkolí
    for x in (NAPRAVA, -NAPRAVA):
        u = np.linspace(-0.12, np.pi + 0.12, 40)
        r = np.array([[(x + rr * np.cos(a), 0, KOLO + 0.012 + rr * np.sin(a)) for a in u] for rr in (NADKOLI - 0.004, NADKOLI + 0.010, NADKOLI + 0.024)])
        r[..., 2] = np.maximum(r[..., 2], 0.20)
        for i, ven in enumerate((0.004, 0.015, 0.003)):
            r[i, :, 1] = K.obrys(K.uhel_x(r[i, :, 0], r[i, :, 2]), r[i, :, 2])[:, 1] + ven
        s.mrizka(r, "Lak", zrcadlit=True, obratit=False)

    # kliky, zrcátka, stěrače, anténa, výfuk
    for x in (KLIKA[0], -0.900):
        m = Matrix.Translation((x, bok(x, KLIKA[1]) + 0.010, KLIKA[1]))
        for kam, kde in ((dv, False), (s, -1)) if x == KLIKA[0] else ((s, True),):
            kam.pridej(kvadr((0.175, 0.030, 0.030), 0.011), "Plast", m, kde)
    for kam, kde in ((dv, False), (s, -1)):
        kam.pridej(kvadr((0.115, 0.215, 0.140), 0.042, 4), "Lak", Matrix.Translation((0.655, 0.905, 0.985)) @ Matrix.Rotation(-0.16, 4, "Z"), kde)
        kam.pridej(kvadr((0.010, 0.170, 0.105), 0.003), "Chrom", Matrix.Translation((0.598, 0.912, 0.987)) @ Matrix.Rotation(-0.16, 4, "Z"), kde)
        kam.pridej(kvadr((0.070, 0.110, 0.030), 0.010), "Plast", Matrix.Translation((0.665, 0.800, 0.935)), kde)
        # vnitřek dveří: výplň, loketní opěrka a madlo
        kam.pridej(kvadr((0.80, 0.020, 0.40), 0.008), "Calouneni", Matrix.Translation((0.20, 0.760, 0.600)), kde)
        kam.pridej(kvadr((0.46, 0.070, 0.045), 0.018, 3), "Plast", Matrix.Translation((0.10, 0.725, 0.640)), kde)
        kam.pridej(kvadr((0.150, 0.026, 0.030), 0.010), "Chrom", Matrix.Translation((MADLO[0] + 0.02, 0.728, MADLO[1])), kde)
    for y0, y1 in ((0.52, -0.06), (-0.02, -0.58)):
        p = [Vector((float(C.predek(z)) + 0.022 - 0.05 * abs(y), y, z)) for y, z in ((y0, 0.945), (y1, 0.985))]
        smer = p[1] - p[0]
        s.pridej(kvadr((0.014, smer.length, 0.012), 0.003), "Plast",
                 Matrix.Translation((p[0] + p[1]) / 2) @ smer.to_track_quat("Y", "Z").to_matrix().to_4x4())
    s.pridej(valec(0.0035, 0.34, 8, "Z"), "Plast", Matrix.Translation((-0.55, 0.0, 1.56)) @ Matrix.Rotation(-0.45, 4, "Y"))
    s.pridej(valec(0.026, 0.20, 20, "X"), "Chrom", Matrix.Translation((-2.10, -0.50, 0.245)))
    s.pridej(kvadr((3.2, 1.16, 0.10), 0.03), "Plast", Matrix.Translation((0, 0, 0.215)))
    ozdoby_, vnitrek = s.objekt("ozdoby"), Stavba()
    dvere = odeber_dvere(ozdoby_)
    vnitrek_auta(vnitrek)
    return (ozdoby_, vnitrek.objekt("vnitrek")), (dvere, dv.objekt("dily_dveri")), sk.objekt("SM_Radbuza_Skla"), ds.objekt("SM_Radbuza_DvereSklo"), sv.objekt("SM_Radbuza_Svetla")


def bok(x, z):
    """Jak daleko od osy auta je v daném místě povrch karoserie."""
    return float(KAROSERIE.obrys(KAROSERIE.uhel_x(np.array(x), np.array(z)), np.array(z))[1])


def vnitrek_auta(s):
    """Sedačky, palubní deska, sloupek volantu, řadicí páka a pedály."""
    def naklon(stupne):
        return Matrix.Rotation(math.radians(stupne), 4, "Y")
    P = Matrix.Translation
    for y in (SEDADLO[1], -SEDADLO[1]):
        s.pridej(kvadr((0.44, 0.38, 0.08), 0.01), "Plast", P((-0.06, y, PODLAHA + 0.04)))
        s.pridej(kvadr((0.52, 0.49, 0.13), 0.050, 5), "Calouneni", P((-0.05, y, 0.345)) @ naklon(-6))
        operadlo = P((SEDADLO[0] - 0.165, y, 0.40)) @ naklon(-SKLOPENI)
        s.pridej(kvadr((0.12, 0.47, 0.62), 0.050, 5), "Calouneni", operadlo @ P((0, 0, 0.31)))
        s.pridej(kvadr((0.09, 0.25, 0.17), 0.040, 4), "Calouneni", operadlo @ P((0.01, 0, 0.755)))
        for kraj in (-0.06, 0.06):
            s.pridej(valec(0.006, 0.14, 10, "Z"), "Chrom", operadlo @ P((0.005, kraj, 0.65)))
    s.pridej(kvadr((0.44, 1.30, 0.17), 0.050, 5), "Calouneni", P((-0.68, 0, 0.42)) @ naklon(-5))
    s.pridej(kvadr((0.12, 1.30, 0.52), 0.050, 5), "Calouneni", P((-0.865, 0, 0.67)) @ naklon(-12))
    s.pridej(kvadr((0.34, 1.44, 0.25), 0.070, 6), "Vnitrek", P((0.68, 0, 0.800)))
    s.pridej(kvadr((0.17, 0.36, 0.09), 0.035, 4), "Plast", P((0.545, VOLANT[1], 0.945)))
    s.pridej(kvadr((0.012, 0.29, 0.075), 0.005), "Plast", P((0.503, VOLANT[1], 0.885)) @ naklon(-12))
    s.pridej(kvadr((0.22, 0.25, 0.36), 0.030, 3), "Plast", P((0.60, 0, 0.560)))
    s.pridej(kvadr((1.55, 0.21, 0.14), 0.030, 3), "Vnitrek", P((-0.08, 0, PODLAHA + 0.05)))
    s.pridej(valec(0.007, 0.17, 12, "Z"), "Chrom", P((0.20, 0, 0.455)) @ naklon(-10))
    s.pridej(kvadr((0.042, 0.042, 0.052), 0.018, 3), "Plast", P((0.186, 0, 0.545)))
    s.pridej(valec(0.036, 0.34, 20, "X"), "Plast", P(VOLANT) @ naklon(VOLANT_SKLON) @ P((0.20, 0, 0)))
    for y, sirka in ((0.27, 0.055), (0.37, 0.075), (0.47, 0.075)):
        s.pridej(kvadr((0.016, sirka, 0.075), 0.005), "Plast", P((0.735, y, 0.395)) @ naklon(-35))


def volant():
    """Volant se středem v počátku, otáčí se kolem osy X."""
    s, r = Stavba(), VOLANT_R
    u, w = np.meshgrid(np.linspace(0, 2 * np.pi, 49), np.linspace(0, 2 * np.pi, 13))
    s.mrizka(np.stack([0.0145 * np.sin(w), (r + 0.0145 * np.cos(w)) * np.sin(u), (r + 0.0145 * np.cos(w)) * np.cos(u)], -1), "Plast")
    s.pridej(kvadr((0.045, 0.135, 0.105), 0.022, 4), "Plast", Matrix.Translation((0.012, 0, -0.005)))
    for uhel in (90, 180, 270):
        s.pridej(kvadr((0.012, 0.034, 0.120), 0.004), "Plast", Matrix.Rotation(math.radians(uhel), 4, "X") @ Matrix.Translation((0.006, 0, 0.115)))
    o = s.objekt("SM_Radbuza_Volant")
    srovnej_normaly(o)
    return o


def srovnej_normaly(o):
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(o.data)
    bm.free()


def kolo():
    """Kolo se středem v počátku, osa Y, vnější strana míří do minus Y."""
    s, w = Stavba(), SIRKA_PNEU / 2
    rafek = 0.200
    s.mrizka(rotacni([(rafek, -w + 0.012), (rafek + 0.030, -w), (KOLO - 0.030, -w - 0.002), (KOLO - 0.008, -w + 0.014), (KOLO, -w + 0.034),
                      (KOLO, w - 0.034), (KOLO - 0.008, w - 0.014), (KOLO - 0.030, w + 0.002), (rafek + 0.030, w), (rafek, w - 0.012)]), "Pneu")
    for y in (-0.045, -0.015, 0.015, 0.045):      # drážky běhounu
        s.mrizka(rotacni([(KOLO + 0.0008, y - 0.004), (KOLO + 0.0008, y + 0.004)]), "Plast")
    s.mrizka(rotacni([(rafek + 0.002, -w + 0.010), (rafek - 0.010, -w + 0.006), (rafek - 0.018, -w + 0.020), (rafek - 0.022, w - 0.02)]), "Disk")
    s.mrizka(rotacni([(rafek - 0.02, 0.005), (0.0001, 0.005)]), "Brzda")
    s.mrizka(rotacni([(0.130, -0.022), (0.128, -0.030), (0.045, -0.030)]), "Brzda")
    s.mrizka(rotacni([(0.062, -0.020), (0.058, -w + 0.030), (0.045, -w + 0.022), (0.0001, -w + 0.018)], 32), "Disk")
    for i in range(5):
        for dvojice in (-0.17, 0.17):
            m = Matrix.Rotation(2 * math.pi * i / 5 + dvojice, 4, "Y") @ Matrix.Translation((0, -w + 0.034, 0.118)) @ Matrix.Rotation(0.05, 4, "X")
            s.pridej(kvadr((0.030, 0.026, 0.150), 0.007), "Disk", m)
        s.pridej(valec(0.008, 0.012, 10), "Chrom", Matrix.Rotation(2 * math.pi * i / 5 + 0.31, 4, "Y") @ Matrix.Translation((0, -w + 0.020, 0.040)))
    o = s.objekt("SM_Radbuza_Kolo")
    srovnej_normaly(o)
    return o


def kostra():
    """Neviditelná kostra pro fyziku Unrealu, v centimetrech: Telo a čtyři kola (P/Z = přední/zadní, L/P = levé/pravé).

    Každé kolo má uvnitř neviditelný kvádr, podle kterého Unreal pozná, že má kolem kosti udělat těleso pro fyziku.
    """
    cm = 100
    data = bpy.data.armatures.new("Telo")
    o = bpy.data.objects.new("Telo", data)
    bpy.context.collection.objects.link(o)
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.mode_set(mode="EDIT")
    mista = {f"Kolo_{n}{s}": (x, y * ROZCHOD, KOLO) for n, x in (("P", NAPRAVA), ("Z", -NAPRAVA)) for s, y in (("L", 1), ("P", -1))}
    for jmeno, misto in mista.items():
        k = data.edit_bones.new(jmeno)
        k.head, k.tail = Vector(misto) * cm, (Vector(misto) + Vector((0, 0.1, 0))) * cm      # kost ve směru Y nemá žádné natočení
    bpy.ops.object.mode_set(mode="OBJECT")
    bm = bmesh.new()
    for misto in mista.values():
        bmesh.ops.create_cube(bm, size=cm, matrix=Matrix.Translation(Vector(misto) * cm) @ Matrix.Diagonal((0.40, 0.16, 0.40, 1)))
    sit = bpy.data.meshes.new("SKM_Radbuza")
    bm.to_mesh(sit)
    bm.free()
    m = bpy.data.objects.new("SKM_Radbuza", sit)
    bpy.context.collection.objects.link(m)
    sit.materials.append(material("Plast"))
    m.parent = o
    m.modifiers.new("kostra", "ARMATURE").object = o
    for i, jmeno in enumerate(mista):
        m.vertex_groups.new(name=jmeno).add(range(8 * i, 8 * i + 8), 1.0, "REPLACE")
    return o, m


def vyber(*objekty):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objekty:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objekty[0]


def uloz(jmeno, *objekty):
    vyber(*objekty)
    CIL.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.fbx(filepath=str(CIL / f"{jmeno}.fbx"), use_selection=True, object_types={"MESH", "ARMATURE"},
                             mesh_smooth_type="FACE", add_leaf_bones=False, bake_anim=False, use_mesh_modifiers=True)


def obrazky(slozka, vzor, dvere, sklo_dveri, kolo_rizeni):
    kolo_rizeni.matrix_world = Matrix.Translation(VOLANT) @ Matrix.Rotation(math.radians(VOLANT_SKLON), 4, "Y")
    sklo = bpy.data.materials["Sklo"]
    b = next(n for n in sklo.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Alpha"].default_value = 0.25
    kola = []
    for x in (NAPRAVA, -NAPRAVA):
        for y in (1, -1):
            k = vzor.copy()
            k.matrix_world = Matrix.Translation((x, y * ROZCHOD, KOLO)) @ Matrix.Rotation(math.pi if y > 0 else 0, 4, "Z")
            bpy.context.collection.objects.link(k)
            kola.append(k)
    vzor.hide_render = True
    zem = Stavba()
    zem.mrizka(np.array([[(-30, 30, 0), (30, 30, 0)], [(-30, -30, 0), (30, -30, 0)]], float), "Brzda", obratit=True)
    zem.objekt("zem")
    sc = bpy.context.scene
    sc.render.engine = next(e for e in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT", "CYCLES") if e in {i.identifier for i in type(sc.render).bl_rna.properties["engine"].enum_items} or e == "CYCLES")
    sc.world = bpy.data.worlds.new("obloha")
    sc.world.use_nodes = True
    pozadi = next(n for n in sc.world.node_tree.nodes if n.type == "BACKGROUND")
    pozadi.inputs["Color"].default_value, pozadi.inputs["Strength"].default_value = (0.55, 0.68, 0.85, 1), 0.9
    slunce = bpy.data.objects.new("slunce", bpy.data.lights.new("slunce", "SUN"))
    slunce.data.energy, slunce.data.angle, slunce.rotation_euler = 3.5, 0.05, (0.75, 0.25, 0.6)
    sc.collection.objects.link(slunce)
    for i, (x, y, z, sila) in enumerate(((4, 5, 4, 260), (-5, -4, 4, 220))):
        l = bpy.data.objects.new(f"plocha{i}", bpy.data.lights.new(f"plocha{i}", "AREA"))
        l.data.energy, l.data.size, l.location = sila, 4, (x, y, z)
        l.rotation_euler = (Vector((0, 0, 0.6)) - l.location).to_track_quat("-Z", "Y").to_euler()
        sc.collection.objects.link(l)
    kamera = bpy.data.objects.new("kamera", bpy.data.cameras.new("kamera"))
    sc.collection.objects.link(kamera)
    sc.camera, kamera.data.lens = kamera, 55
    sc.render.resolution_x, sc.render.resolution_y = 960, 540
    for jmeno, oko, cil, otevreno in (("predek", (5.6, 3.6, 1.7), (0.1, 0, 0.62), 0), ("bok", (0, 8.2, 1.0), (0, 0, 0.68), 0),
                                      ("zadek", (-5.6, 3.6, 2.0), (-0.1, 0, 0.62), 0), ("shora", (4.6, 2.6, 4.4), (0.1, 0, 0.8), 0),
                                      ("dvere", (-3.2, 4.4, 1.9), (0.1, 0.5, 0.75), 48), ("vnitrek", (-1.3, 2.5, 1.5), (0.25, 0.3, 0.75), 48)):
        for o in (dvere, sklo_dveri):
            o.matrix_world = Matrix.Translation((*PANT, 0)) @ Matrix.Rotation(math.radians(-otevreno), 4, "Z")
        kamera.location = oko
        kamera.rotation_euler = (Vector(cil) - Vector(oko)).to_track_quat("-Z", "Y").to_euler()
        sc.render.filepath = str(Path(slozka) / f"radbuza_{jmeno}.png")
        bpy.ops.render.render(write_still=True)


def spoj(jmeno, *casti_):
    vyber(*casti_)
    if len(casti_) > 1:
        bpy.ops.object.join()
    o = bpy.context.view_layer.objects.active
    o.name = o.data.name = jmeno
    return o


def vyhlad(o):
    """Hladké stínování s ostrými hranami. Kabina na kapotu navazuje vždycky ostře."""
    s = o.data
    s.set_sharp_from_angle(angle=math.radians(38))
    jmena = [m.name for m in s.materials]
    if "LakStrechy" not in jmena:
        return
    lak, strecha = jmena.index("Lak"), jmena.index("LakStrechy")
    bm = bmesh.new()
    bm.from_mesh(s)
    for e in bm.edges:
        if {f.material_index for f in e.link_faces} == {lak, strecha}:
            e.smooth = False
    for f in bm.faces:
        if f.material_index == strecha:
            f.material_index = lak
    bm.to_mesh(s)
    bm.free()
    pouzite = sorted({p.material_index for p in s.polygons})      # prázdné materiály pryč
    cisla = [pouzite.index(p.material_index) for p in s.polygons]
    latky = [s.materials[i] for i in pouzite]
    s.materials.clear()
    for m in latky:
        s.materials.append(m)
    s.polygons.foreach_set("material_index", cisla)


def zapis_mista():
    """Místa pro řidiče v centimetrech, Y = doleva. V Unrealu má Y opačné znaménko."""
    cm = lambda b: [round(100 * float(q), 2) for q in b]
    CIL.mkdir(parents=True, exist_ok=True)
    (CIL / "mista.json").write_text(json.dumps({
        "pant": cm((*PANT, 0)), "klika": cm((KLIKA[0], bok(*KLIKA) + 0.02, KLIKA[1])), "madlo": cm((MADLO[0], 0.715, MADLO[1])),
        "sedadlo": cm(SEDADLO), "sklopeni": SKLOPENI, "podlaha": 100 * PODLAHA,
        "volant": cm(VOLANT), "volant_polomer": 100 * VOLANT_R, "volant_sklon": VOLANT_SKLON}, indent=1), encoding="utf-8")


def hlavni():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    telo, dvere_kov = karoserie()
    dily, dily_dveri, skla, sklo_dveri, svetla = ozdoby()
    auto = spoj("SM_Radbuza", telo, *dily)
    dvere = spoj("SM_Radbuza_Dvere", dvere_kov, *dily_dveri)
    for o in (dvere, sklo_dveri):               # počátek dveří je v pantu
        o.data.transform(Matrix.Translation((-PANT[0], -PANT[1], 0)))
        o.location = (*PANT, 0)
    vzor, kolo_rizeni = kolo(), volant()
    modely = (auto, dvere, skla, sklo_dveri, svetla, vzor, kolo_rizeni)
    for o in modely:
        vyhlad(o)
        k = [[f(v.co[i] for v in o.data.vertices) for i in range(3)] for f in (min, max)]
        print(f"MODEL {o.name}: {len(o.data.vertices)} bodů, {sum(len(p.vertices) - 2 for p in o.data.polygons)} trojúhelníků, "
              f"od {[round(100 * q, 1) for q in k[0]]} do {[round(100 * q, 1) for q in k[1]]} cm, materiály {[m.name for m in o.data.materials]}")
    if "--obrazky" in sys.argv:
        obrazky(sys.argv[sys.argv.index("--obrazky") + 1], vzor, dvere, sklo_dveri, kolo_rizeni)
        return
    for o in modely:
        o.matrix_world = Matrix()
        uloz(o.name, o)
    # Kostra musí mít v souboru měřítko 1, jinak by ji Unreal stokrát zvětšil.
    bpy.context.scene.unit_settings.scale_length = 0.01
    uloz("SKM_Radbuza", *kostra())
    zapis_mista()
    print("HOTOVO", CIL)


if __name__ == "__main__":
    hlavni()
