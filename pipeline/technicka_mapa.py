"""Digitální technická mapa Plzeňského kraje: skutečné obrysy vozovek, chodníků, parkovišť a zeleně.

Veřejná část technické mapy se stahuje po městských obvodech přes portál DMVS. Je zaměřená na decimetry a plochy v ní na sebe navazují,
takže vozovky a chodníky nejsou odhad podle osy ulice. Bere se jen tvar, druh a patro plochy, žádné jiné údaje.
Dnešní centrum ji nepoužívá, má šířky ze značení a ze snímku (sirky.py) a ruční opravy.
"""
import pickle
import zipfile
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from xml.etree import ElementTree

import numpy as np
import requests
import shapely

from .nastaveni import SUROVA
from .povrchy import mistni
from .souradnice import jtsk_na_utm
from .stahovani import stahni

SEZNAM = "https://dmvs.cuzk.gov.cz/api/rest/open-data/datove-sady/stavove/seznam-url"
KRAJ, VYDANI = "CZ032", "2026-11-30"
OBVODY = (545970, 545988, 546003, 546208, 554731, 554758, 554766, 554774, 557978, 559199)       # městské obvody Plzně
SLOZKA = SUROVA / "dtm"

# Druh plochy v technické mapě → čím ve hře je. Co tu není, určí ZABAGED a letecký snímek jako jinde.
DRUHY = {
    "provozní plocha pozemní komunikace": "vozovka", "mostní váha": "vozovka",
    "parkoviště, odstavná plocha": "parkoviste",
    "chodník": "chodnik", "nástupiště": "chodnik", "schodiště": "chodnik", "terasa": "chodnik", "rampa": "chodnik",
    "nájezd": "najezd",
    "dopravní ostrůvek": "ostruvek", "dělící pás": "ostruvek", "přidružená plocha pozemní komunikace": "pridruzena",
    "manipulační plocha": "dvur", "dvůr, nádvoří": "dvur",
    "udržovaná plocha zeleně": "zelen", "zahrada": "zelen", "hospodářsky nevyužívaná plocha": "zelen", "zemědělská plocha": "zelen", "les": "zelen",
    "příkop, násep, zářez dopravní stavby": "zelen", "meliorační příkop, žlab": "zelen", "hřbitov": "zelen",
    "stavba pro zpevnění povrchu": "zpevneni", "hřiště": "hriste",
    "souhrnná plocha železničních drah": "kolejiste", "tramvajová dráha": "tramvaj"}


def _soubor(obvod):
    return SLOZKA / f"{obvod}.zip"


def stahni_vse():
    """Stáhne plochy všech obvodů a připraví z nich rychlý soubor. Po prvním spuštění se jen přeskočí."""
    chybi = [o for o in OBVODY if not _soubor(o).exists()]
    if chybi:
        odpoved = requests.post(SEZNAM, json=dict(isDtmk=[KRAJ], datumOd=VYDANI), timeout=120)
        odpoved.raise_for_status()
        adresy = [a for a in odpoved.text.replace('"', " ").replace(",", " ").split() if a.startswith("https://") and "ZPS_OPL" in a]
        for o in chybi:
            stahni(next(a for a in adresy if f"_MOMC_{o}_" in a), _soubor(o), typ=b"PK")
    return _pripravene()


def _precti(cesta):
    """[(druh, patro, [kruhy v S-JTSK])] z jednoho souboru."""
    plochy, typ = [], None
    with zipfile.ZipFile(cesta) as z, z.open(z.namelist()[0]) as f:
        for _, e in ElementTree.iterparse(f):
            jmeno = e.tag.rsplit("}", 1)[-1]
            if jmeno == "ObjektovyTypNazev":
                typ = e.text
            elif jmeno.startswith("ZaznamObjektu"):
                if typ in DRUHY:
                    patro, kruhy = 0, []
                    for a in e.iter():
                        co = a.tag.rsplit("}", 1)[-1]
                        if co == "UrovenUmisteniObjektuZPS":
                            patro = int(a.text or 0)
                        elif co == "Polygon":
                            kruhy = [np.array(b.text.split(), float).reshape(-1, 3 if b.get("srsDimension") == "3" else 2)[:, :2] for b in a.iter() if b.tag.endswith("posList")]
                    if kruhy and len(kruhy[0]) > 3:
                        plochy.append((DRUHY[typ], patro, kruhy))
                e.clear()
    return plochy


def _pripravene():
    cil = SLOZKA / "plochy.pkl"
    zdroje = [_soubor(o) for o in OBVODY]
    if not cil.exists() or cil.stat().st_mtime < max(z.stat().st_mtime for z in zdroje):
        with ProcessPoolExecutor(5) as vlakna:
            vse = [p for v in vlakna.map(_precti, zdroje) for p in v]
        kruhy = [k for _, _, ks in vse for k in ks]
        body = np.column_stack(jtsk_na_utm(*np.concatenate(kruhy).T))
        kusy = iter(np.split(body, np.cumsum([len(k) for k in kruhy])[:-1]))
        tvary = shapely.make_valid(np.array([shapely.Polygon(next(kusy), [next(kusy) for _ in ks[1:]]) for _, _, ks in vse], dtype=object))
        docasny = cil.with_suffix(".tmp")
        docasny.write_bytes(pickle.dumps(dict(druh=[d for d, _, _ in vse], patro=[p for _, p, _ in vse], tvar=shapely.to_wkb(tvary))))
        docasny.replace(cil)
    return cil


@lru_cache(maxsize=1)
def _vse():
    d = pickle.loads(_pripravene().read_bytes())
    return np.array(d["druh"]), np.array(d["patro"]), shapely.STRtree(shapely.from_wkb(d["tvar"]))


def nacti(pilot):
    """{druh: plocha} v místních souřadnicích okna. Vozovky a chodníky na mostech jsou zvlášť pod klíčem s příponou _most, co je pod zemí, chybí."""
    druhy, patra, strom = _vse()
    okno = shapely.box(pilot.vychod_0, pilot.sever_0, pilot.vychod_0 + pilot.velikost_m, pilot.sever_0 + pilot.velikost_m)
    i = strom.query(okno, predicate="intersects")
    vysledek = {}
    for d in np.unique(druhy[i]):
        for pripona, patro in (("", patra[i] == 0), ("_most", patra[i] > 0)):
            j = i[(druhy[i] == d) & patro]
            if len(j):
                g = shapely.union_all(shapely.get_parts(shapely.intersection(strom.geometries[j], okno)))
                plochy = [c for c in shapely.get_parts(g) if c.geom_type == "Polygon" and c.area > 0.05]
                if plochy:
                    vysledek[str(d) + pripona] = mistni(pilot, shapely.multipolygons(plochy))
    return vysledek


def pokryti(pilot, mapa):
    """Jakou část okna technická mapa popisuje."""
    return shapely.union_all(list(mapa.values())).area / pilot.velikost_m ** 2 if mapa else 0.0
