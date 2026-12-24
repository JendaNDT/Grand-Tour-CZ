"""Vyrobí modely stromů a obrázky listí a kůry:  python stromy/modely.py

Všechno se počítá, nic se nestahuje. Výsledek je ve vystup/stromy: stromy.glb (každý strom ve třech podrobnostech),
T_listi.png (větvičky s listím), T_kura.png a T_kura_briza.png a stromy.json s rozměry. Stejné zadání dá vždy stejné stromy.
"""
import json
import math
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

KOREN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOREN))
from pipeline import glb  # noqa: E402

VYSTUP = KOREN / "vystup" / "stromy"
DLAZDICE = 1024                     # pixelů na jednu větvičku, v obrázku jsou 2 × 2
VETVICKY = {"lipa": (0, 0), "javor": (1, 0), "briza": (0, 1), "smrk": (1, 1)}
PODROBNOSTI = ((1.0, 1.0), (0.42, 1.42), (0.13, 2.35))     # kolik karet zůstane a kolikrát se zvětší

# model: (druh listí, výška, poloměr koruny, kde koruna začíná, chomáčů, karet v chomáči, velikost karty, semeno)
MODELY = {
    "lipa_a": ("lipa", 16.0, 5.0, .17, 30, 26, 1.75, 1), "lipa_b": ("lipa", 15.0, 5.0, .20, 27, 27, 1.75, 2),
    "javor_a": ("javor", 14.0, 4.6, .20, 26, 26, 1.7, 3), "javor_b": ("javor", 15.0, 4.4, .16, 28, 25, 1.7, 4),
    "briza_a": ("briza", 15.0, 3.0, .22, 26, 20, 1.45, 5), "briza_b": ("briza", 13.0, 2.7, .24, 22, 20, 1.4, 6),
    "smrk_a": ("smrk", 16.0, 3.0, .06, 0, 0, 1.6, 7),
    "mlady_a": ("lipa", 6.0, 1.8, .27, 13, 15, .95, 8), "mlady_b": ("javor", 6.0, 1.6, .29, 12, 15, .95, 9),
    "ker_a": ("briza", 2.4, 1.4, .0, 9, 12, .8, 10), "ker_b": ("lipa", 2.4, 1.4, .0, 8, 12, .8, 11),
}
LISTY = {   # polovina obrysu listu: (šířka, délka); délka 0 = stopka, 1 = špička
    "lipa": [(0, .07), (.17, 0), (.36, .07), (.45, .27), (.41, .48), (.28, .7), (.1, .9), (0, 1)],
    "javor": [(0, .03), (.14, .06), (.4, .01), (.31, .18), (.6, .36), (.47, .43), (.5, .64), (.29, .55), (.17, .6), (.21, .8), (.08, .84), (0, 1)],
    "briza": [(0, 0), (.2, .1), (.35, .3), (.28, .52), (.13, .78), (0, 1)],
}
BARVY = {"lipa": (78, 100, 44), "javor": (68, 92, 42), "briza": (92, 112, 54), "smrk": (44, 64, 40)}


# ---------------------------------------------------------------- obrázky

def vetvicka(druh):
    """Jedna olistěná větvička: vyrůstá zdola uprostřed. Kreslí se dvojnásobně velká a pak zmenší."""
    S, r = DLAZDICE * 2, random.Random(druh)
    o = Image.new("RGBA", (S, S), (*BARVY[druh], 0))
    d = ImageDraw.Draw(o)
    bod = lambda x, y: (x * S, (1 - y) * S)
    drevo = (92, 76, 54, 255)
    vetve = []                      # (od, do, tloušťka)
    osa = [(.5, 0)]
    for i in range(1, 9):
        osa.append((.5 + math.sin(i * 1.3) * .012 + r.uniform(-.01, .01), i / 8 * .9))
    vetve += [(a, b, .011 * (1 - i / 10)) for i, (a, b) in enumerate(zip(osa, osa[1:]))]
    postranni = []
    n = 26 if druh == "smrk" else 11
    for i in range(n):
        t = .1 + .84 * i / n
        k = min(int(t * 8), 7)
        a = tuple(osa[k][j] + (osa[k + 1][j] - osa[k][j]) * (t * 8 - k) for j in (0, 1))
        strana, uhel = (-1 if i % 2 else 1), math.radians(r.uniform(48, 66) if druh == "smrk" else r.uniform(28, 82))
        delka = (.46 * math.sin(math.pi * min(t * .82 + .2, 1)) + .05) * (r.uniform(.85, 1.05) if druh == "smrk" else r.uniform(.6, 1.12))
        b = (min(max(a[0] + strana * math.sin(uhel) * delka, .05), .95), min(a[1] + math.cos(uhel) * delka * .75, .95))
        vetve.append((a, b, .0055))
        postranni.append((a, b))
    for a, b, t in vetve:
        d.line([bod(*a), bod(*b)], fill=drevo, width=max(int(t * S), 2))
    if druh == "smrk":
        for vrstva in range(2):
            for a, b in postranni + list(zip(osa, osa[1:])):
                m = int(math.dist(a, b) / .0042)
                smer = math.atan2(b[1] - a[1], b[0] - a[0])
                for i in range(m):
                    t = i / m
                    x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
                    u, l = smer + r.choice((-1, 1)) * r.uniform(.5, 1.15), r.uniform(.022, .036)
                    s = r.uniform(.62, .95) if vrstva == 0 else r.uniform(.85, 1.35)
                    d.line([bod(x, y), bod(x + math.cos(u) * l, y + math.sin(u) * l)], fill=(*(int(c * s) for c in BARVY[druh]), 255), width=int(.0056 * S))
        return o.resize((DLAZDICE, DLAZDICE), Image.LANCZOS)
    listy, velikost = [], {"lipa": .1, "javor": .116, "briza": .068}[druh]
    husta = {"lipa": 17, "javor": 13, "briza": 34}[druh]
    for a, b in postranni + [(osa[4], osa[8])]:
        smer = math.atan2(b[1] - a[1], b[0] - a[0])
        for i in range(husta):
            t = (i + .6) / husta
            # listy visí na drobných stopkách kolem větvičky, ne přesně na ní, jinak by to vypadalo jako kapradina
            listy.append((a[0] + (b[0] - a[0]) * t + r.gauss(0, .032), a[1] + (b[1] - a[1]) * t + r.gauss(0, .032), smer + r.uniform(-1.5, 1.5)))
    r.shuffle(listy)
    for poradi, (x, y, uhel) in enumerate(listy):
        hloubka = poradi / len(listy)                       # první listy jsou vespod, a proto tmavší
        v, uzky = velikost * r.uniform(.75, 1.15), r.uniform(.62, 1.0)
        jas = (.62 + .42 * hloubka) * r.uniform(.9, 1.1)
        barva = [c * jas * r.uniform(.95, 1.05) for c in BARVY[druh]]
        c, s = math.cos(uhel - math.pi / 2), math.sin(uhel - math.pi / 2)
        na = lambda px, py: bod(min(max(x + (px * uzky * c - py * s) * v, .012), .988), min(max(y + (px * uzky * s + py * c) * v, .004), .988))
        for strana, svetlo in ((-1, 1.09), (1, .93)):
            d.polygon([na(strana * px, py) for px, py in LISTY[druh]], fill=(*(min(int(b * svetlo), 255) for b in barva), 255))
        d.line([na(0, 0), na(0, .92)], fill=(*(min(int(b * 1.28), 255) for b in barva), 255), width=max(int(.0022 * S), 1))
    return o.resize((DLAZDICE, DLAZDICE), Image.LANCZOS)


def obrazek_listi():
    cil = Image.new("RGBA", (DLAZDICE * 2, DLAZDICE * 2))
    pokryti = {}
    for druh, (sl, ra) in VETVICKY.items():
        p = np.asarray(vetvicka(druh)).copy()
        pruhledne = p[..., 3] < 8                           # pod průhledným místem je barva listí, jinak by listy měly světlý lem
        p[pruhledne, :3] = p[p[..., 3] > 200][:, :3].mean(0)
        pokryti[druh] = round(float((p[..., 3] > 127).mean()), 2)
        cil.paste(Image.fromarray(p), (sl * DLAZDICE, ra * DLAZDICE))
    cil.save(VYSTUP / "T_listi.png", optimize=True)
    return pokryti


def _sum(semeno, sirka, vyska, n=512):
    """Opakovatelný šum s vlnami zhruba `sirka` × `vyska` pixelů, výsledek kolem nuly."""
    fy, fx = np.meshgrid(np.fft.fftfreq(n), np.fft.fftfreq(n), indexing="ij")
    f = np.hypot(fx * sirka, fy * vyska)
    v = np.real(np.fft.ifft2(np.fft.fft2(np.random.default_rng(semeno).normal(size=(n, n))) * f * np.exp(-f ** 2 * 1.5)))
    return v / v.std()


def obrazky_kury():
    brazdy, jemne, flek = _sum(1, 26, 150), _sum(2, 6, 12), _sum(3, 160, 220)
    h = np.clip(np.abs(brazdy) * .9, 0, 1.4) / 1.4
    kura = np.array([112, 98, 82.]) * (.42 + .6 * h + jemne * .05 + flek * .05)[..., None]
    pruhy, tmave = _sum(4, 120, 9), _sum(5, 110, 120)
    bila = np.array([214, 210, 200.]) * (1 + jemne * .025 + flek * .04)[..., None]
    znacky = np.clip((pruhy - 1.35) * 2.2, 0, 1) + np.clip((tmave - 1.9) * 2, 0, 1)
    bila = bila * (1 - np.clip(znacky, 0, 1)[..., None] * .78)
    for jmeno, pole in (("T_kura", kura), ("T_kura_briza", bila)):
        Image.fromarray(np.clip(pole, 0, 255).astype("uint8")).save(VYSTUP / (jmeno + ".png"), optimize=True)


# ---------------------------------------------------------------- tvary (osy: x, y vodorovně, z nahoru; metry)

class Sit:
    def __init__(self):
        self.b, self.n, self.uv, self.t, self.c, self.pocet = [], [], [], [], [], 0

    def pridej(self, body, normaly, uv, troj, barvy):
        for kam, co in ((self.b, body), (self.n, normaly), (self.uv, uv), (self.t, np.asarray(troj) + self.pocet), (self.c, barvy)):
            kam.append(np.asarray(co, float))
        self.pocet += len(body)

    def cast(self, material):
        b, n, uv, t, c = (np.concatenate(k) for k in (self.b, self.n, self.uv, self.t, self.c))
        return material, b[:, [0, 2, 1]], n[:, [0, 2, 1]], uv, t.astype(int), np.clip(c, 0, 1) * 255


def _jednotka(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def trubka(sit, stredy, polomery, hran, stin, houpani):
    """Kmen nebo větev: kruhy kolem lomené čáry."""
    stredy, polomery = np.asarray(stredy, float), np.asarray(polomery, float)
    smery = _jednotka(np.gradient(stredy, axis=0))
    bok = _jednotka(np.cross(smery, np.where(np.abs(smery[:, 2:3]) > .9, [[1, 0, 0]], [[0, 0, 1]])))
    kolmo = np.cross(smery, bok)
    u = np.linspace(0, 2 * np.pi, hran + 1)
    n = bok[:, None] * np.cos(u)[None, :, None] + kolmo[:, None] * np.sin(u)[None, :, None]
    b = stredy[:, None] + n * polomery[:, None, None]
    delka = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(stredy, axis=0), axis=1))])
    opakovani = max(round(2 * np.pi * polomery[0] / .7), 1)
    uv = np.dstack(np.broadcast_arrays(u[None] / (2 * np.pi) * opakovani, delka[:, None] / 1.4))
    i, j = np.meshgrid(np.arange(len(stredy) - 1), np.arange(hran), indexing="ij")
    a = (i * (hran + 1) + j).reshape(-1)
    troj = np.concatenate([np.column_stack([a, a + 1, a + hran + 1]), np.column_stack([a + 1, a + hran + 2, a + hran + 1])])
    # strany trojúhelníků mají mířit ven
    p, q = b.reshape(-1, 3), n.reshape(-1, 3)
    if np.einsum("ij,ij->i", np.cross(p[troj[:, 1]] - p[troj[:, 0]], p[troj[:, 2]] - p[troj[:, 0]]), q[troj[:, 0]]).sum() > 0:
        troj = troj[:, ::-1]        # výměna os do glTF obrátí orientaci
    h = np.linspace(*houpani, len(stredy))
    barvy = np.dstack(np.broadcast_arrays(np.full((len(stredy), hran + 1), stin), .5, h[:, None]))
    sit.pridej(p, q, uv.reshape(-1, 2), troj, barvy.reshape(-1, 3))


def karty(sit, druh, stredy, smery, normaly, velikosti, jas, houpani, r):
    """Listové karty: obdélník ohnutý podél osy (6 bodů, 4 trojúhelníky). `smery` = kam větvička roste."""
    n = len(stredy)
    smery = _jednotka(smery)
    bok = _jednotka(np.cross(smery, normaly) + r.normal(size=(n, 3)) * .22)
    lic = _jednotka(np.cross(bok, smery))
    sl, ra = VETVICKY[druh]
    body, uv = [], []
    for v in (0, 1):
        for u in (-1, 0, 1):
            body.append(stredy + (bok * u * .5 + smery * (v - .42) + lic * (-.16 * abs(u) - .1 * (v - .4) ** 2 * 4)) * velikosti[:, None])
            uv.append(((sl + .5 + u * .497) / 2, (ra + 1 - .003 - v * .994) / 2))
    body = np.stack(body, 1)
    a = np.arange(n)[:, None] * 6
    troj = np.concatenate([a + t for t in ((0, 1, 3), (1, 4, 3), (1, 2, 4), (2, 5, 4))])
    # normály míří ven z koruny, ne kolmo na kartu – listí pak svítí jako jeden plný tvar
    ven = _jednotka(normaly[:, None] + (body - body.mean(1, keepdims=True)) / velikosti[:, None, None] * .55)
    barvy = np.stack([np.repeat(jas, 6), np.repeat(r.random(n), 6), np.repeat(houpani, 6)], 1)
    barvy[:, 2] *= np.tile([.6, .6, .6, 1, 1, 1], n)
    sit.pridej(body.reshape(-1, 3), ven.reshape(-1, 3), np.tile(uv, (n, 1)), troj, barvy)


def profil(druh, t):
    """Šířka koruny v poměrné výšce t (0 = spodek koruny, 1 = vrchol)."""
    t = np.clip(t, 0, 1)
    if druh == "smrk":
        return (1 - t) ** .85 * np.clip(.55 + t * 5, 0, 1)
    return np.sin(np.pi * t ** (.78 if druh != "briza" else .62)) ** (.62 if druh != "briza" else .8)


def listnac(jmeno, zadani, uroven):
    druh, vyska, polomer, spodek, chomacu, v_chomaci, karta, semeno = zadani
    r = np.random.default_rng(semeno)
    ker = jmeno.startswith("ker")
    z0 = vyska * spodek
    kmen, listi = Sit(), Sit()
    # chomáče listí po spirále, aby koruna nebyla ani souměrná, ani děravá
    t = np.clip((np.arange(chomacu) + .5) / chomacu * .96 + r.uniform(-.03, .03, chomacu), .06, .93)
    uhel = np.arange(chomacu) * 2.39996 + r.uniform(-.35, .35, chomacu)
    vnitrni = np.arange(chomacu) % 4 == 3
    dal = profil(druh, t) * polomer * np.where(vnitrni, r.uniform(.12, .35, chomacu), r.uniform(.6, .78, chomacu))
    stredy = np.column_stack([np.cos(uhel) * dal, np.sin(uhel) * dal, z0 + t * (vyska - z0)])
    velke = polomer * r.uniform(.3, .42, chomacu) * (1.25 if ker else 1) * np.where(t > .8, .8, 1)
    stredy[:, 2] = np.minimum(stredy[:, 2], vyska - velke * .8)
    if ker:
        stredy[:, 2] = np.maximum(stredy[:, 2] * .8, velke * .55)

    podil, krat = PODROBNOSTI[uroven]
    if not ker:
        rk = .0155 * vyska * (.8 if druh == "briza" else 1)
        vrchol = .86 * vyska
        zs = np.linspace(0, 1, (9, 5, 3)[uroven])
        osa = np.column_stack([np.sin(zs * 2.6 + semeno) * .018 * vyska * zs, np.cos(zs * 2.1 + semeno * 2) * .018 * vyska * zs, zs * vrchol])
        tl = rk * (1 - zs * .86) + rk * .55 * np.exp(-zs * vrchol / .35)
        trubka(kmen, osa, tl, (10, 7, 4)[uroven], .95, (0, .25))
        na_kmeni = lambda z: np.array([np.interp(z, osa[:, 2], osa[:, k]) for k in range(3)])
        if uroven < 2:
            for s, v in zip(stredy, velke):
                vod = np.hypot(s[0], s[1])
                pata = na_kmeni(max(s[2] - vod * (1.0 if druh != "briza" else 1.4) - .3, z0 * .85))
                q = np.linspace(0, 1, 5 if uroven == 0 else 3)[:, None]
                cara = pata + (s - pata) * q + np.array([0, 0, 1]) * np.sin(q * np.pi) * vod * -.1
                silna = rk * (.42 if vod > polomer * .3 else .25)
                trubka(kmen, cara, silna * (1 - q[:, 0] * .8), (5, 3)[uroven], .7, (.1, .4))

    n = chomacu * v_chomaci
    c = np.repeat(np.arange(chomacu), v_chomaci)
    smer = _jednotka(r.normal(size=(n, 3)) + [0, 0, .25])
    misto = stredy[c] + smer * (velke[c] * r.uniform(.55, 1.0, n) ** .6)[:, None] * [1, 1, .85]
    if ker:
        misto[:, 2] = np.maximum(misto[:, 2], .25)
    stred_koruny = np.array([0, 0, z0 + (vyska - z0) * .42])
    z_koruny = _jednotka((misto - stred_koruny) / [polomer, polomer, (vyska - z0) * .55])
    normaly = _jednotka(smer * .6 + z_koruny * .75 + [0, 0, .25])
    rust = _jednotka(smer * .8 + z_koruny * .5 + r.normal(size=(n, 3)) * .45 + ([0, 0, -.75] if druh == "briza" and not ker else [0, 0, -.1]))
    # tmavší je vnitřek koruny a spodek chomáčů
    okraj = np.clip(np.linalg.norm((misto - stred_koruny) / [polomer, polomer, (vyska - z0) * .56], axis=1), 0, 1)
    jas = np.clip(.38 + .42 * okraj ** 1.5 + .2 * (smer[:, 2] * .5 + .5), 0, 1)
    houpani = np.clip(.35 + .65 * okraj, 0, 1) * (.5 if ker else 1)
    vyber = r.permutation(n)[:max(int(n * podil), 8)]
    karty(listi, druh, misto[vyber], rust[vyber], normaly[vyber], karta * krat * r.uniform(.8, 1.15, n)[vyber], jas[vyber], houpani[vyber], r)
    return [listi.cast("listi")] + ([] if ker else [kmen.cast("kura_briza" if druh == "briza" else "kura")])


def jehlicnan(jmeno, zadani, uroven):
    druh, vyska, polomer, spodek, _, _, karta, semeno = zadani
    r = np.random.default_rng(semeno)
    kmen, listi = Sit(), Sit()
    zs = np.linspace(0, 1, (7, 4, 2)[uroven])
    trubka(kmen, np.column_stack([zs * 0, zs * 0, zs * vyska * .97]), .0125 * vyska * (1 - zs * .93), (8, 6, 4)[uroven], .75, (0, .2))
    misto, rust, velikost, jas = [], [], [], []
    pater, z = 0, vyska * spodek
    while z < vyska * .97:                                  # přesleny větví, nahoře hustší a kratší
        t = (z / vyska - spodek) / (1 - spodek)
        dosah = profil(druh, t) * polomer
        vetvi = max(int(5 + dosah * 2.6), 5)
        for k in range(vetvi):
            u = 2 * np.pi * (k + .5 * (pater % 2)) / vetvi + r.uniform(-.2, .2)
            ven = np.array([np.cos(u), np.sin(u), -.28 + t * .75])
            krok = karta * .62
            for d in np.arange(max(dosah - karta * .45, .1), -.01, -krok):
                misto.append(ven * [1, 1, 1] * d + [0, 0, z])
                rust.append(ven + r.normal(size=3) * .1)
                velikost.append(min(karta, .5 + dosah * .55) * r.uniform(.85, 1.1))
                jas.append(.42 + .5 * d / max(dosah, .3))
        z += .55 - .22 * t
        pater += 1
    misto, rust, velikost, jas = (np.array(p) for p in (misto, rust, velikost, jas))
    podil, krat = PODROBNOSTI[uroven]
    vyber = r.permutation(len(misto))[:max(int(len(misto) * podil), 8)]
    normaly = _jednotka(np.column_stack([rust[:, :2], np.full(len(rust), 1.1)]))
    karty(listi, druh, misto[vyber], rust[vyber], normaly[vyber], velikost[vyber] * krat, jas[vyber], np.full(len(vyber), .3), r)
    return [listi.cast("listi"), kmen.cast("kura")]


def hlavni():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    VYSTUP.mkdir(parents=True, exist_ok=True)
    modely, popis = {}, {}
    for jmeno, zadani in MODELY.items():
        trojuhelniku = []
        for uroven in range(len(PODROBNOSTI)):
            casti = (jehlicnan if zadani[0] == "smrk" else listnac)(jmeno, zadani, uroven)
            modely[f"{jmeno}_{uroven}"] = casti
            trojuhelniku.append(sum(len(c[4]) for c in casti))
        # skutečná velikost modelu, ne zadaná: podle ní se strom v mapě roztáhne na změřenou výšku a šířku koruny
        b = np.concatenate([c[1] for c in modely[f"{jmeno}_0"]])
        listi = modely[f"{jmeno}_0"][0][1]
        kmen = 0 if jmeno.startswith("ker") else .0155 * zadani[1]
        popis[jmeno] = dict(vyska=round(float(b[:, 1].max()), 2), polomer=round(float(np.percentile(np.hypot(listi[:, 0], listi[:, 2]), 96)), 2),
                            kmen_polomer=round(kmen, 3), koruna_od=round(zadani[1] * zadani[3], 2), trojuhelniku=trojuhelniku)
    glb.zapis(VYSTUP / "stromy.glb", modely, {"listi": (96, 116, 50), "kura": (96, 84, 70), "kura_briza": (210, 206, 196)})
    pokryti = obrazek_listi()
    obrazky_kury()
    (VYSTUP / "stromy.json").write_text(json.dumps(dict(jednotky="metry", modely=popis), ensure_ascii=False, indent=1), encoding="utf-8")
    for jmeno, p in popis.items():
        print(f"  {jmeno}: {p}")
    print("Pokrytí větviček listím:", pokryti)


if __name__ == "__main__":
    hlavni()
