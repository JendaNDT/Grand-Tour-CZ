"""Silniční tunely: silnice vede pod kopcem, kterým se terén prokope, a výkop zakryje deska ve výšce původní země.

Terén je výšková mapa a dvě výšky nad sebou mít nemůže. Tunely jsou proto vyjmenované v mapa.json (`tunely`): osa po bodech s výškou silnice
(UTM a metry nad mořem, výšky u portálů z výškopisu, mezi nimi rovně) a světlá šířka. Obezdívka a deska jsou po kusech, každý kus patří
jednomu čtverci a ve všech oknech vyjde stejně.
"""
import json

import numpy as np
import shapely
from shapely.ops import substring

from . import nastaveni as N, teren as T, vozovky

SVETLOST = 5.6               # výška stropu nad silnicí
OSTENI = 0.6                 # tloušťka stěn
KUS = 40.0                   # délka jednoho kusu obezdívky
VEDLE = vozovky.VOLNO + 0.8  # o kolik je výkop širší než vnitřek tunelu


def vsechny():
    return json.loads(N.soubor_mapy().read_text(encoding="utf-8")).get("tunely", [])


def _v_okne(pilot):
    okno = shapely.box(pilot.vychod_0, pilot.sever_0, pilot.vychod_0 + pilot.velikost_m, pilot.sever_0 + pilot.velikost_m)
    for t in vsechny():
        b = np.array(t["body"], float)
        osa = shapely.LineString(b[:, :2])
        if osa.intersects(okno):
            s = shapely.line_locate_point(osa, shapely.points(b[:, :2]))
            yield osa, s, b[:, 2], t["sirka"] / 2, okno


def bez_tunelu(pilot, linie):
    """Silnice bez úseků v tunelu: kopec nad nimi se kvůli nim nesrovnává."""
    pasy = [osa.buffer(3.0, cap_style="flat") for osa, *_ in _v_okne(pilot)]
    if not pasy:
        return linie
    pasy, vysledek = shapely.union_all(pasy), []
    for l in linie:
        if vozovky.pro_auta(l) and l["geometrie"].intersection(pasy).length > 10:
            vysledek += [l | dict(geometrie=g) for g in shapely.get_parts(l["geometrie"].difference(pasy)) if g.length > 0.5]
        else:
            vysledek.append(l)
    return vysledek


def prokop(pilot, teren, ostatni):
    """Vrátí terén s výkopy a do `ostatni` přidá stěny, strop a desku se zemí nad ním."""
    novy = teren.copy()
    for osa, s, vysky, pul, okno in _v_okne(pilot):
        cil = lambda q: np.interp(shapely.line_locate_point(osa, shapely.points(np.asarray(q)[:, :2])), s, vysky)                 # noqa: B023, E731
        zeme = lambda q: T.vyska_v(pilot, teren, *np.asarray(q)[:, :2].T)                                                        # noqa: E731
        vykop = osa.buffer(pul + VEDLE, cap_style="flat")
        r, c, e, n = vozovky._okno(pilot, vykop)
        ano = shapely.contains_xy(vykop, e, n)
        r, c, b = r[ano], c[ano], np.column_stack([e, n])[ano]
        novy[r, c] = np.minimum(novy[r, c], cil(b))
        for od in np.arange(0, osa.length, KUS):
            usek = substring(osa, od, min(od + KUS, osa.length))
            if not okno.contains(usek.buffer(pul + 8)):                     # kus za oknem má celý soused
                continue
            k = np.arange(0, usek.length + 0.01, 0.5)
            na_ose = shapely.get_coordinates(shapely.line_interpolate_point(usek, np.minimum(k, usek.length)))
            zakryt = k[zeme(na_ose) - cil(na_ose) > SVETLOST + 0.7]
            if len(zakryt) < 4:
                continue
            usek = substring(usek, zakryt[0], min(zakryt[-1], usek.length))
            jmeno = "tunel_{:.0f}_{:.0f}_{}".format(*shapely.get_coordinates(usek)[0], "{}")
            _, na_ose, smer = vozovky._body_podel(usek, 3.0)
            kolmo = np.column_stack([-smer[:, 1], smer[:, 0]])
            pas = lambda a, b_: shapely.segmentize(shapely.Polygon(np.vstack([na_ose + kolmo * a, (na_ose + kolmo * b_)[::-1]])), 3.0)              # noqa: B023, E731
            siroko = pul + VEDLE + 1.5 * vozovky.KROK_TERENU
            strop = lambda q: cil(q) + SVETLOST                                                                                      # noqa: B023, E731
            kusy = [vozovky._deska(jmeno.format("strop"), pas(-pul - OSTENI, pul + OSTENI), lambda q: strop(q) + 0.5, "tunel"),                      # noqa: B023
                    vozovky._deska(jmeno.format("zem"), pas(-siroko, siroko), lambda q: zeme(q) + 0.05, "zakryt")]          # noqa: B023
            for i, stena in enumerate((pas(pul, pul + OSTENI), pas(-pul - OSTENI, -pul))):
                kusy.append(vozovky._deska(jmeno.format(f"stena{i}"), stena, strop, "tunel", SVETLOST + 0.5))
            ostatni.extend(q for q in kusy if q is not None)
    return novy
