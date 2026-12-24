"""Soubory pro import do Unrealu: terén a budovy po blocích a údaje pro kontrolu po importu."""
import io
import json

import numpy as np
from PIL import Image

from . import glb

BLOKU = 4            # čtverec dělíme na 4 × 4 bloky po 252 m
KROK_TERENU = 2      # zdrojový terén ČÚZK má bod po 2 m, hustší síť by nic nepřidala
BARVY = {"stena": (222, 207, 180), "strecha": (158, 84, 62), "ostatni": (150, 150, 148)}


def _do_unrealu(body):
    """glTF (X východ, Y nahoru, Z jih, metry) → Unreal (X východ, Y jih, Z nahoru, centimetry)."""
    return np.asarray(body)[..., [0, 2, 1]] * 100.0


def _teren(pilot, teren):
    k, pul = KROK_TERENU, pilot.velikost_m / 2
    h = teren[::k, ::k] - pilot.vyska_pocatku_m
    n = h.shape[0]
    osa = np.arange(n) * k - pul
    x, z = np.meshgrid(osa, osa)
    dz, dx = np.gradient(h, k)
    normaly = np.dstack([-dx, np.ones_like(h), -dz])
    normaly /= np.linalg.norm(normaly, axis=2, keepdims=True)
    body, uv = np.dstack([x, h, z]), np.dstack([(x + pul), (z + pul)]) / pilot.velikost_m
    m = (n - 1) // BLOKU
    a = (np.arange(m)[:, None] * (m + 1) + np.arange(m)).reshape(-1)
    troj = np.concatenate([np.column_stack([a, a + m + 1, a + 1]), np.column_stack([a + 1, a + m + 1, a + m + 2])])
    modely = {}
    for r in range(BLOKU):
        for s in range(BLOKU):
            v = np.s_[r * m:(r + 1) * m + 1, s * m:(s + 1) * m + 1]
            modely[f"teren_{r}{s}"] = [("ortofoto", body[v].reshape(-1, 3), normaly[v].reshape(-1, 3), uv[v].reshape(-1, 2), troj)]
    return modely


def _cast(pilot, o, troj):
    """Body, normály a souřadnice textury (v metrech) jedné skupiny ploch objektu."""
    pouzite, nove = np.unique(troj, return_inverse=True)
    x, z = pilot.mistni(o.body[:, 0], o.body[:, 1])
    b = np.column_stack([x, o.body[:, 2] - pilot.vyska_pocatku_m, z])[pouzite]
    t = nove.reshape(-1, 3)
    kolmice = np.cross(b[t[:, 1]] - b[t[:, 0]], b[t[:, 2]] - b[t[:, 0]])
    normaly = np.zeros_like(b)
    for i in range(3):           # každá plocha má vlastní body, hrany tedy zůstanou ostré
        np.add.at(normaly, t[:, i], kolmice)
    velikost = np.linalg.norm(normaly, axis=1, keepdims=True)
    # Několik trojúhelníků v datech města má nulovou plochu, těm dáme směr nahoru.
    normaly = np.where(velikost > 1e-9, normaly / np.maximum(velikost, 1e-12), [0, 1.0, 0])
    podel = np.column_stack([normaly[:, 2], np.zeros(len(b)), -normaly[:, 0]])
    delka = np.linalg.norm(podel, axis=1, keepdims=True)
    podel = np.where(delka > 0.05, podel / np.maximum(delka, 1e-12), [1.0, 0, 0])
    nahoru = np.cross(normaly, podel)
    q = b - b[0]
    return b, normaly, np.column_stack([(q * podel).sum(1), -(q * nahoru).sum(1)]), t


def _stavby(pilot, budovy, ostatni):
    bloky = {}
    strana = pilot.velikost_m / BLOKU
    for objekty, druhy in ((budovy, ("steny", "strechy")), (ostatni, ("trojuhelniky",))):
        for o in objekty:
            e, n = o.stred
            s = min(int((e - pilot.vychod_0) / strana), BLOKU - 1)
            r = min(int((pilot.sever_0 + pilot.velikost_m - n) / strana), BLOKU - 1)
            for druh in druhy:
                troj = getattr(o, druh)
                if len(troj):
                    material = {"steny": "stena", "strechy": "strecha", "trojuhelniky": "ostatni"}[druh]
                    bloky.setdefault(f"budovy_{r}{s}", {}).setdefault(material, []).append(_cast(pilot, o, troj))
    modely = {}
    for nazev in sorted(bloky):
        modely[nazev] = []
        for material, casti in bloky[nazev].items():
            posuny = np.cumsum([0] + [len(c[0]) for c in casti[:-1]])
            modely[nazev].append((material, *(np.concatenate([c[i] for c in casti]) for i in range(3)),
                                  np.concatenate([c[3] + p for c, p in zip(casti, posuny)])))
    return modely


def nejvyssi_plocha(modely, x, z):
    """Výška nejvyšší plochy nad bodem – to, co uvidí paprsek puštěný shora. Bez zásahu vrátí None."""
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
            h = float((u * a[:, 1] + v * b[:, 1] + (1 - u - v) * c[:, 1])[ok].max())
            nej = h if nej is None else max(nej, h)
    return nej


def _rovne_misto(modely, x, z, okoli):
    h = [nejvyssi_plocha(modely, x + dx, z + dz) for dx in (-okoli, 0, okoli) for dz in (-okoli, 0, okoli)]
    return None if None in h or max(h) - min(h) > 0.4 else h[4]


def _kontrolni_body(pilot, budovy, vse, mosty):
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
    for most in mosty:                   # nájezdy na mosty: po importu ověří, že mezi břehem a mostem není díra
        for zasyp in most.zasypy:
            x, z = (float(v) for v in pilot.mistni(*zasyp.stred))
            h = _rovne_misto(vse, x, z, 0.5)
            if h is not None:
                body.append(dict(nazev=f"nájezd {len(body) + 1} ({most.nazev})", x=x, y=z, z=h))
    return [b | {k: round(b[k] * 100, 1) for k in "xyz"} for b in body]


def uloz(pilot, teren, budovy, ostatni, ortofoto, mosty):
    foto = io.BytesIO()
    Image.open(ortofoto).resize((4096, 4096), Image.LANCZOS).save(foto, "JPEG", quality=85)
    soubory = {"teren": glb.zapis(pilot.vystup / "teren.glb", _teren(pilot, teren), {"ortofoto": None}, ("ortofoto", foto.getvalue())),
               "budovy": glb.zapis(pilot.vystup / "budovy.glb", _stavby(pilot, budovy, ostatni), BARVY)}
    modely = {n: glb.precti(s) for n, s in soubory.items()}
    vse = {k: v for m in modely.values() for k, v in m.items()}

    # Hráč začíná na volném místě náměstí a dívá se na katedrálu (nejvyšší budovu).
    katedrala = pilot.mistni(*max(budovy, key=lambda o: o.atributy["vyska_m"]).stred)
    x, z = pilot.start_x, pilot.start_y
    zem = _rovne_misto(modely["teren"], x, z, 3)
    if zem is None or any(nejvyssi_plocha(modely["budovy"], x + a, z + b) is not None for a in (-3, 0, 3) for b in (-3, 0, 3)):
        raise RuntimeError("Na místě startu hráče stojí budova nebo tam není rovno. Uprav start_x a start_y v pilot.json.")
    smer = float(np.degrees(np.arctan2(katedrala[1] - z, katedrala[0] - x)))

    popis = dict(
        nazev=pilot.nazev, jednotky="centimetry Unrealu: X = východ, Y = jih, Z = nahoru",
        soubory=[dict(soubor=s.name, slozka=n, bloky={
            k: dict(min=_do_unrealu(b).min(0).round(2).tolist(), max=_do_unrealu(b).max(0).round(2).tolist())
            for k, (b, _) in modely[n].items()}) for n, s in soubory.items()],
        kontrolni_body=_kontrolni_body(pilot, budovy, vse, mosty),
        start=dict(x=x * 100, y=z * 100, z=round(zem * 100, 1), smer=round(smer, 1)))
    (pilot.vystup / "unreal_import.json").write_text(json.dumps(popis, ensure_ascii=False, indent=1), encoding="utf-8")
    return popis
