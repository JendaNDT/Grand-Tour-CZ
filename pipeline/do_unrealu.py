"""Soubory pro import do Unrealu: zem, značení, budovy a dopravní značky po blocích a údaje pro kontrolu po importu."""
import json

import numpy as np
from shapely.geometry import Point

from . import fasady, glb

BLOKU = 4            # čtverec dělíme na 4 × 4 bloky po 252 m
KROK_TERENU = 2      # zdrojový terén ČÚZK má bod po 2 m, hustší síť by nic nepřidala


def _do_unrealu(body):
    """glTF (X východ, Y nahoru, Z jih, metry) → Unreal (X východ, Y jih, Z nahoru, centimetry)."""
    return np.asarray(body)[..., [0, 2, 1]] * 100.0


def _stavby(pilot, objekty):
    """Rozdělí domy, mosty a zdi do bloků. Objekt patří tam, kde leží jeho střed."""
    bloky = {}
    strana = pilot.velikost_m / BLOKU
    for o, materialy in objekty:
        e, n = o.stred
        s = min(int((e - pilot.vychod_0) / strana), BLOKU - 1)
        r = min(int((pilot.sever_0 + pilot.velikost_m - n) / strana), BLOKU - 1)
        for material, casti in materialy.items():
            bloky.setdefault(f"budovy_{r}{s}", {}).setdefault(material, []).extend(casti)
    modely = {}
    for nazev in sorted(bloky):
        modely[nazev] = []
        for material in sorted(bloky[nazev]):
            casti = bloky[nazev][material]
            posuny = np.cumsum([0] + [len(c[0]) for c in casti[:-1]])
            b, n, uv = (np.concatenate([c[i] for c in casti]) for i in range(3))
            modely[nazev].append((material, b, n, uv, np.concatenate([c[3] + p for c, p in zip(casti, posuny)]),
                                  np.concatenate([c[4] for c in casti])))
    return modely


def nejvyssi_plocha(modely, x, z, pod=np.inf):
    """Výška nejvyšší plochy nad bodem – to, co uvidí paprsek puštěný shora z výšky `pod`. Bez zásahu vrátí None."""
    nej = None
    for body, troj in modely.values():
        if not (body[:, 0].min() <= x <= body[:, 0].max() and body[:, 2].min() <= z <= body[:, 2].max()):
            continue
        a, b, c = (body[troj[:, i]].astype(float) for i in range(3))
        d = (b[:, 2] - c[:, 2]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 2] - c[:, 2])
        lezici = np.abs(d) > 1e-9        # svislé stěny shora vidět nejsou
        a, b, c, d = a[lezici], b[lezici], c[lezici], d[lezici]
        u = ((b[:, 2] - c[:, 2]) * (x - c[:, 0]) + (c[:, 0] - b[:, 0]) * (z - c[:, 2])) / d
        v = ((c[:, 2] - a[:, 2]) * (x - c[:, 0]) + (a[:, 0] - c[:, 0]) * (z - c[:, 2])) / d
        ok = (u >= 0) & (v >= 0) & (u + v <= 1)
        if ok.any():
            h = (u * a[:, 1] + v * b[:, 1] + (1 - u - v) * c[:, 1])[ok]
            h = float(h[h <= pod].max(initial=-np.inf))
            if h > -np.inf:
                nej = h if nej is None else max(nej, h)
    return nej


def _rovne_misto(modely, x, z, okoli):
    h = [nejvyssi_plocha(modely, x + dx, z + dz) for dx in (-okoli, 0, okoli) for dz in (-okoli, 0, okoli)]
    return None if None in h or max(h) - min(h) > 0.4 else h[4]


def _u_obrubniku(zem, dvojic=3):
    """Dvojice bodů uprostřed ulice a na chodníku vedle: po importu ověří i výšku obrubníku."""
    chodnik = {d: zem.plochy.podle_druhu[d] for d in ("chodnik", "chodnik_centrum") if d in zem.plochy.podle_druhu}
    for o in sorted(zem.plochy.osy, key=lambda o: -o["cara"].length):
        if dvojic and o["nazev"] and not o["kostky"] and not o["na_moste"]:
            g = o["cara"]
            a, b, c = (np.array(g.interpolate(0.5 * g.length + d).coords[0]) for d in (-0.5, 0, 0.5))
            q = np.array([a[1] - c[1], c[0] - a[0]]) / np.hypot(*(c - a))
            for z in (1, -1):
                bok = b + q * z * (o["sirka"] / 2 + 1.2)
                if any(p.buffer(-0.7).contains(Point(bok)) for p in chodnik.values()):
                    yield f"vozovka ({o['nazev']})", *b
                    yield f"chodník ({o['nazev']})", *bok
                    dvojic -= 1
                    break


def _kontrolni_body(pilot, budovy, vse, mosty, zem, pamatky):
    """Ploché střechy vysokých budov a volná místa na zemi, rozeseté nesouměrně po mapě."""
    body = []
    for o in sorted(budovy, key=lambda o: -o.atributy["vyska_m"]):
        x, z = (float(v) for v in pilot.mistni(*o.stred))
        h = _rovne_misto(vse, x, z, 1.0)
        if h is not None and all(np.hypot(x - b["x"], z - b["y"]) > 150 for b in body):
            body.append(dict(nazev=f"střecha {len(body) + 1}", x=x, y=z, z=h))
        if len(body) == 4:
            break
    for i, (x, z) in enumerate([(-400, -400), (-150, 330), (60, -250), (330, 380), (430, -60), (-60, 60)]):
        h = _rovne_misto(vse, x, z, 0.5)
        if h is not None:
            body.append(dict(nazev=f"místo {i + 1}", x=x, y=z, z=h))
    for nazev, x, z in _u_obrubniku(zem):
        h = _rovne_misto(vse, x, z, 0.3)
        if h is not None:
            body.append(dict(nazev=nazev, x=float(x), y=float(z), z=h))
    for most in mosty:                   # nájezdy na mosty: po importu ověří, že mezi břehem a mostem není díra
        for zasyp in most.zasypy:
            x, z = (float(v) for v in pilot.mistni(*zasyp.stred))
            h = _rovne_misto(vse, x, z, 0.5)
            if h is not None:
                body.append(dict(nazev=f"nájezd {len(body) + 1} ({most.nazev})", x=x, y=z, z=h))
    for p in pamatky:                    # místa na střechách rozesetá nesouměrně: poznají i špatné otočení
        for i, (x, y) in enumerate(p.popis["body_na_strese"]):
            x, z = (float(v[0]) for v in p.na_mapu([x], [y]))
            body.append(dict(nazev=f"{p.popis['jmeno']} {i + 1}", x=x, y=z, z=nejvyssi_plocha(vse, x, z)))
    return [b | {k: round(b[k] * 100, 1) for k in "xyz"} for b in body]


def _bile(modely):
    """Materiály použité v modelech. Barva je v bodech modelu, tady proto bílá."""
    return dict.fromkeys(sorted({c[0] for casti in modely.values() for c in casti}), (255, 255, 255))


def uloz(pilot, zem, znaceni, budovy, stavby, mosty, znacky, pamatky=()):
    povrch, navrch = zem.bloky(BLOKU), znaceni.bloky(zem, BLOKU)
    soubory = {"teren": glb.zapis(pilot.vystup / "teren.glb", povrch, _bile(povrch)),
               "budovy": glb.zapis(pilot.vystup / "budovy.glb", _stavby(pilot, stavby), fasady.BARVY),
               "znaceni": glb.zapis(pilot.vystup / "znaceni.glb", navrch, _bile(navrch)),
               "znacky": glb.zapis(pilot.vystup / "znacky.glb", znacky, _bile(znacky))}
    modely = {n: glb.precti(s) for n, s in soubory.items()}
    vse = {k: v for n, m in modely.items() if n != "znaceni" for k, v in m.items()}      # do značení se narazit nedá
    for p in pamatky:
        vse |= p.kolize_na_mape()

    # Hráč začíná na volném místě náměstí a dívá se na katedrálu (nejvyšší budovu).
    katedrala = pilot.mistni(*max(budovy, key=lambda o: o.atributy["vyska_m"]).stred)
    x, z = pilot.start_x, pilot.start_y
    vyska = _rovne_misto(modely["teren"], x, z, 3)
    if vyska is None or any(nejvyssi_plocha(modely["budovy"], x + a, z + b) is not None for a in (-3, 0, 3) for b in (-3, 0, 3)):
        raise RuntimeError("Na místě startu hráče stojí budova nebo tam není rovno. Uprav start_x a start_y v pilot.json.")
    smer = float(np.degrees(np.arctan2(katedrala[1] - z, katedrala[0] - x)))

    popis = dict(
        nazev=pilot.nazev, jednotky="centimetry Unrealu: X = východ, Y = jih, Z = nahoru",
        soubory=[dict(soubor=s.name, slozka=n, bloky={
            k: dict(min=_do_unrealu(b).min(0).round(2).tolist(), max=_do_unrealu(b).max(0).round(2).tolist())
            for k, (b, _) in modely[n].items()}) for n, s in soubory.items()],
        pamatky=[p.pro_unreal() for p in pamatky],
        kontrolni_body=_kontrolni_body(pilot, budovy, vse, mosty, zem, pamatky),
        start=dict(x=x * 100, y=z * 100, z=round(vyska * 100, 1), smer=round(smer, 1)))
    (pilot.vystup / "unreal_import.json").write_text(json.dumps(popis, ensure_ascii=False, indent=1), encoding="utf-8")
    return popis
