"""Vyrobí auta do ulic, zaparkovaná i jezdící: čtyři karoserie odvozené z naší Radbuzy (auta/radbuza.py), nic cizího.

Spuštění:  blender --background --factory-startup --python ulice/auta.py
Výsledek je ve vystup/ulice: auta.glb a auta.json. Auta jsou z jednoho kusu, bez vnitřku a s tmavými skly. Barvu laku a SPZ
vybírá až materiál v Unrealu pro každý kus zvlášť: lak má v souřadnicích obrázku drsnost zvětšenou o 2. Ke kovovosti je
přičtené, co se na jedoucím autě hýbe nebo svítí: 2 = kolo, 4 = zadní světlo, 6 = přední světlo, 8 = blinkr.
Názvy karoserií jsou po plzeňských řekách. Osy modelu: x = dopředu, y = doprava, z = nahoru.
"""
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix

KOREN = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(KOREN), str(KOREN / "auta")]
import radbuza as R  # noqa: E402
from pipeline import glb  # noqa: E402

CIL = KOREN / "vystup" / "ulice"
VNITREK = ("Vnitrek", "Calouneni")
KOLO, ZADNI_SVETLO, PREDNI_SVETLO, BLINKR = 2, 4, 6, 8
KONEC, ZACATEK = -2.19, -0.30            # konec auta a místo za prostředním sloupkem, odkud se karoserie začíná lišit


def _hladce(q):
    q = np.clip(q, 0, 1)
    return q * q * (3 - 2 * q)


def _zadek(kabina, konec, vyska=1.0):
    """Přetvoří zadní část: `kabina` = kde má v jaké výšce končit střecha a zadní sklo, `konec` = konec auta."""
    nova = R.krivka(kabina)

    def f(b):
        x, y, z = b.T
        dole = np.where(x < -1.70, -1.70 + (x + 1.70) * (konec + 1.70) / (KONEC + 1.70), x)      # karoserie pod okny
        stara, nove = R.KABINA.zadek(z), nova(z)
        t = (ZACATEK - x) / (ZACATEK - stara)
        nahore = np.where(t <= 0, x, np.where(t <= 1, ZACATEK - np.interp(t, [0, .55, 1], [0, .55 + .25 * (konec < -2), 1]) * (ZACATEK - nove),
                                              nove + (x - stara) * (konec - nove) / (KONEC - stara)))
        w = _hladce((z - 0.925) / 0.035)
        return np.column_stack([dole * (1 - w) + nahore * w, y, np.where(z > .95, .95 + (z - .95) * vyska, z)])
    return f


KAROSERIE = {
    "auto_radbuza": lambda b: b,
    "auto_berounka": _zadek([(0.84, -2.13), (0.95, -2.10), (1.10, -2.04), (1.25, -1.95), (1.41, -1.80)], KONEC),              # kombi
    "auto_mze": _zadek([(0.84, -1.84), (0.95, -1.81), (1.10, -1.70), (1.25, -1.55), (1.41, -1.36)], -1.95),                   # malé auto
    "auto_uslava": _zadek([(0.84, -2.14), (0.95, -2.12), (1.10, -2.09), (1.25, -2.05), (1.41, -1.97)], KONEC, 1.42),          # vysoké rodinné auto
}


def _pole(o):
    """Trojúhelníky objektu: (místa rohů, normály rohů, souřadnice obrázku, jméno materiálu každého trojúhelníku)."""
    sit = o.data
    sit.calc_loop_triangles()
    n = len(sit.loop_triangles)
    rohy, latky = np.empty(3 * n, int), np.empty(n, int)
    sit.loop_triangles.foreach_get("loops", rohy)
    sit.loop_triangles.foreach_get("material_index", latky)
    v, i, k = np.empty(3 * len(sit.vertices)), np.empty(len(sit.loops), int), np.empty(3 * len(sit.loops))
    sit.vertices.foreach_get("co", v)
    sit.loops.foreach_get("vertex_index", i)
    sit.corner_normals.foreach_get("vector", k)
    uv = np.zeros(2 * len(sit.loops))
    if sit.uv_layers:
        sit.uv_layers[0].data.foreach_get("uv", uv)
    m = np.array(o.matrix_world)
    b = v.reshape(-1, 3)[i[rohy]] @ m[:3, :3].T + m[:3, 3]
    jmena = np.array([x.name for x in sit.materials])
    return b.reshape(-1, 3, 3), (k.reshape(-1, 3)[rohy] @ m[:3, :3].T).reshape(-1, 3, 3), uv.reshape(-1, 2)[rohy].reshape(-1, 3, 2), jmena[latky]


def _zjednodus():
    """Zaparkovaných aut jsou stovky: karoserie i ozdoby se postaví z řidší sítě než auto pro hráče."""
    sit, plat, rotacni, kvadr = R.Tvar.sit, R.Stavba.plat, R.rotacni, R.kvadr
    R.Tvar.sit = lambda self: sit(self, 84, 18, 12)
    R.Stavba.plat = lambda self, bod, material, na=16, nb=8, *a, **k: plat(self, bod, material, max(round(na * .5), 2), max(round(nb * .5), 2), *a, **k)
    R.rotacni = lambda profil, stran=56: rotacni(profil, stran // 2)
    R.kvadr = lambda rozmer, zkoseni=0.0, deleni=2: kvadr(rozmer, zkoseni, max(deleni // 2, 1))


def cele_auto():
    """Postaví Radbuzu stejně jako pro hráče, ale spojí ji do jednoho kusu a zahodí, co zvenku vidět není.

    Vrátí i číslo, které u každého trojúhelníku říká, co se na jedoucím autě hýbe nebo svítí."""
    _zjednodus()
    telo, dvere = R.karoserie()
    dily, dily_dveri, skla, sklo_dveri, svetla = R.ozdoby()
    kolo = R.kolo()
    casti = []
    for o in (telo, dvere, dily[0], *dily_dveri, skla, sklo_dveri, svetla):
        R.vyhlad(o)
        b, n, uv, latka = _pole(o)
        s = b.mean(1)
        uvnitr = np.isin(latka, VNITREK) | ((np.abs(s[:, 1]) < .775) & (s[:, 0] > -.35) & (s[:, 0] < .70) & (s[:, 2] > .29) & (s[:, 2] < .80))
        vpredu = s[:, 0] > 0
        kod = np.select([latka == "SvetloZadni", (latka == "SvetloPredni") & vpredu, (latka == "Blinkr") | (latka == "SvetloPredni")],
                        [ZADNI_SVETLO, PREDNI_SVETLO, BLINKR], 0)               # světlý pruh v zadním světle slouží jako blinkr
        casti.append(tuple(p[~uvnitr] for p in (b, n, uv, latka, kod)))
    R.vyhlad(kolo)
    for x in (R.NAPRAVA, -R.NAPRAVA):
        for strana in (1, -1):
            kolo.matrix_world = Matrix.Translation((x, strana * R.ROZCHOD, R.KOLO)) @ Matrix.Rotation(math.pi if strana > 0 else 0, 4, "Z")
            pole = _pole(kolo)
            casti.append((*pole, np.full(len(pole[0]), KOLO)))
    return tuple(np.concatenate([c[i] for c in casti]) for i in range(5))


def pretvor(f, b, n):
    """Posune body a normály natočí podle toho, jak se v tom místě tvar zdeformoval."""
    p, q, h = b.reshape(-1, 3), n.reshape(-1, 3), 1e-4
    J = np.stack([(f(p + e) - f(p - e)) / (2 * h) for e in np.eye(3) * h], -1)
    J += np.eye(3) * 1e-6
    q = np.linalg.solve(J.transpose(0, 2, 1), q[..., None])[..., 0]
    return f(p).reshape(b.shape), (q / np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-9)).reshape(n.shape)


def cast(material, b, n, uv, barvy):
    """Sloučí stejné rohy a uloží v osách glTF."""
    b, n, uv, barvy = (np.asarray(p, float).reshape(-1, p.shape[-1]) for p in (b, n, uv, barvy))
    klic = np.round(np.hstack([b * 1e4, n * 200, uv * 4000, barvy]))
    _, prvni, cisla = np.unique(klic, axis=0, return_index=True, return_inverse=True)
    t = cisla.reshape(-1, 3)
    t = t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])]
    osy = lambda v: np.column_stack([v[:, 0], v[:, 2], -v[:, 1]])        # v Blenderu je y doleva
    return material, osy(b[prvni]), osy(n[prvni]), uv[prvni], t, barvy[prvni]


def hlavni():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    b, n, uv, latka, kod = cele_auto()
    barvy, vlastnosti = np.zeros((len(b), 3)), np.zeros((len(b), 2))
    for jmeno, (barva, kov, drsnost, _) in R.MATERIALY.items():
        ano = latka == jmeno
        lak = jmeno in ("Lak", "LakStrechy")
        barvy[ano] = 255 if lak else 255 * np.power(barva, 1 / 2.2)
        vlastnosti[ano] = (drsnost + (2 if lak else 0), kov)
    vlastnosti[:, 1] += kod
    spz = latka == "Znacka"
    rohy = lambda p: np.repeat(p[:, None], 3, 1)
    modely, popis = {}, {}
    for jmeno, f in KAROSERIE.items():
        b2, n2 = pretvor(f, b, n)
        casti = [cast("auto", b2[~spz], n2[~spz], rohy(vlastnosti)[~spz], rohy(barvy)[~spz]),
                 cast("spz", b2[spz], n2[spz], uv[spz] * [1, -1] + [0, 1], rohy(np.full((len(b), 3), 255.0))[spz])]
        modely[jmeno] = casti
        lo, hi = b2.reshape(-1, 3).min(0), b2.reshape(-1, 3).max(0)
        telo = b2.reshape(-1, 3)[np.abs(b2.reshape(-1, 3)[:, 1]) < .5]
        strecha = float(np.percentile(telo[(telo[:, 0] < .2) & (telo[:, 0] > -.8)][:, 2], 97))
        zad = float(f(np.array([[R.KABINA.zadek(np.array(1.25)), 0, 1.25]]))[0, 0])
        kolize = [dict(tvar="kvadr", stred=[(lo[0] + hi[0]) / 2, 0, .58], rozmer=[hi[0] - lo[0], 1.72, .76]),
                  dict(tvar="kvadr", stred=[(zad + .45) / 2, 0, (.90 + strecha) / 2], rozmer=[.45 - zad, 1.36, strecha - .90])]
        kolize += [dict(tvar="koule", stred=[x, y, R.KOLO], polomer=[R.KOLO]) for x in (-R.NAPRAVA, R.NAPRAVA) for y in (-R.ROZCHOD, R.ROZCHOD)]
        popis[jmeno] = dict(od=[round(float(lo[0]), 3), round(float(-hi[1]), 3), 0.0], do=[round(float(hi[0]), 3), round(float(-lo[1]), 3), round(strecha, 3)],
                            trojuhelniku=sum(len(c[4]) for c in casti), kolize=[{k: v if k == "tvar" else [round(float(q), 3) for q in v] for k, v in c.items()} for c in kolize])
        print(f"AUTO {jmeno}: {popis[jmeno]['trojuhelniku']} trojúhelníků, délka {hi[0] - lo[0]:.2f} m, šířka {hi[1] - lo[1]:.2f} m, střecha {strecha:.2f} m")
    CIL.mkdir(parents=True, exist_ok=True)
    glb.zapis(CIL / "auta.glb", modely, {"auto": (255, 255, 255), "spz": (255, 255, 255)})
    (CIL / "auta.json").write_text(json.dumps(dict(jednotky="metry", naprava=R.NAPRAVA, rozchod=R.ROZCHOD, polomer_kola=R.KOLO, modely=popis), ensure_ascii=False, indent=1), encoding="utf-8")
    print("HOTOVO", CIL / "auta.glb")


hlavni()
