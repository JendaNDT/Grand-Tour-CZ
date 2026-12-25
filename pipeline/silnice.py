"""Silnice, ulice, cesty, koleje, voda a zeleň ze ZABAGED (ČÚZK)."""
import numpy as np
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import linemerge, unary_union

from .nastaveni import SUROVA
from .souradnice import jtsk_na_utm, ramecek_jtsk
from .stahovani import stahni_vrstvu

SLUZBA = "https://ags.cuzk.gov.cz/arcgis/rest/services/ZABAGED_POLOHOPIS/MapServer"
# druh: (číslo vrstvy, odhad šířky v metrech). ZABAGED má jen osu, šířku podle čar upřesní sirky.py.
LINIE = {"silnice": (79, 9.0), "silnice_neevidovana": (80, 6.0), "ulice": (84, 6.0), "cesta": (83, 3.0),
         "pesina": (82, 1.5), "tramvaj": (71, 2.6), "zeleznice": (75, 3.0), "vlecka": (76, 3.0),
         "lavka": (67, 2.5), "most": (73, 8.0)}
PLOCHY = {"voda": 132, "zelen": 134, "les": 142, "sad": 135, "trava": 139, "budova_zabaged": 99, "parkoviste": 123, "kolejiste": 122}
NAMESTI = 53                # bod, kterým ZABAGED označuje náměstí
SMERY = {1: 1, 2: -1}       # jednosměrná silnice: ve směru čáry, nebo proti němu; jinak obousměrná


def _ctverec(pilot):
    return box(pilot.vychod_0, pilot.sever_0, pilot.vychod_0 + pilot.velikost_m, pilot.sever_0 + pilot.velikost_m)


def _na_utm(body):
    b = np.asarray([p[:2] for p in body], float)
    return np.column_stack(jtsk_na_utm(b[:, 0], b[:, 1]))


def _stahni(pilot, druh, cislo):
    return stahni_vrstvu(SLUZBA, cislo, ramecek_jtsk(pilot), SUROVA / pilot.nazev / f"zabaged_{druh}.json")


def stahni_vse(pilot):
    for druh, (cislo, _) in LINIE.items():
        _stahni(pilot, druh, cislo)
    for druh, cislo in PLOCHY.items():
        _stahni(pilot, druh, cislo)
    _stahni(pilot, "namesti", NAMESTI)


def nacti_namesti(pilot):
    """Body náměstí v místních metrech."""
    prvky = _stahni(pilot, "namesti", NAMESTI)
    return [pilot.mistni(*_na_utm([(q["geometry"]["x"], q["geometry"]["y"])])[0]) for q in prvky]


def nacti_linie(pilot):
    ctverec, vysledek = _ctverec(pilot), []
    for druh, (cislo, sirka) in LINIE.items():
        for prvek in _stahni(pilot, druh, cislo):
            a = prvek["attributes"]
            for cara in prvek["geometry"]["paths"]:
                rez = LineString(_na_utm(cara)).intersection(ctverec)
                for g in getattr(rez, "geoms", [rez]):
                    if g.geom_type == "LineString" and g.length > 0.5:
                        vysledek.append(dict(
                            druh=druh, sirka=sirka, geometrie=g,
                            nazev=(a.get("nazev") or a.get("jmeno") or "").strip(),
                            cislo=str(a.get("silnice") or "").strip(),
                            povrch=str(a.get("povrch_p") or ""), smer=SMERY.get(a.get("dpr_smer_k"), 0),
                            podtyp=str(a.get("typulice_p") or a.get("typsil_p") or a.get("typcesty_p") or "").strip()))
    return _sluc_zdvojene(vysledek)


def _usecky(g, nejmene=0.5):
    """Rozloží výsledek řezu na jednotlivé čáry."""
    casti = [c for c in getattr(g, "geoms", [g]) if c.geom_type == "LineString" and c.length > 1e-6]
    if len(casti) > 1:
        g = linemerge(casti)
        casti = list(getattr(g, "geoms", [g]))
    return [c for c in casti if c.length > nejmene]


def _po_smeru(g, vzor):
    """Řez a spojení čar umí otočit pořadí bodů. Jednosměrka podle něj pozná směr, tak ho srovná podle původní čáry."""
    a, b = (vzor.project(Point(g.coords[i])) for i in (0, -1))
    return g if a <= b else g.reverse()


def _sluc_zdvojene(linie, blizko=0.5, spolecne=2.0):
    """ZABAGED vede tutéž vozovku jako silnici (s číslem) i jako ulici (s názvem).

    Ze společného úseku uděláme jednu silnici, která má číslo i název.
    """
    cesty = [l for l in linie if l["druh"] in ("silnice", "silnice_neevidovana", "cesta", "pesina", "lavka")]
    ulice = [l for l in linie if l["druh"] == "ulice"]
    vysledek = [l for l in linie if l not in cesty and l not in ulice]
    prekryte = {}
    for u in ulice:
        zbytek = u["geometrie"]
        for i, c in enumerate(cesty):
            pas = c["geometrie"].buffer(blizko)
            if not pas.intersects(zbytek):
                continue
            stejne = [g for g in _usecky(zbytek.intersection(pas)) if g.length > spolecne]
            if not stejne:
                continue          # jen se kříží
            vysledek += [c | dict(geometrie=_po_smeru(g, c["geometrie"]), nazev=u["nazev"] or c["nazev"]) for g in stejne]
            spolecny_pas = unary_union(stejne).buffer(blizko)
            prekryte.setdefault(i, []).append(spolecny_pas)
            zbytek = zbytek.difference(spolecny_pas)
        vysledek += [u | dict(geometrie=g) for g in _usecky(zbytek)]
    for i, c in enumerate(cesty):
        zbytek = c["geometrie"].difference(unary_union(prekryte[i])) if i in prekryte else c["geometrie"]
        vysledek += [c | dict(geometrie=_po_smeru(g, c["geometrie"])) for g in _usecky(zbytek)]
    return vysledek


def zdvojena_delka(linie, blizko=0.4):
    """Kolik metrů vozovek vede souběžně přes jinou vozovku (samotná křížení se nepočítají)."""
    from shapely import STRtree
    cary = [l["geometrie"] for l in linie if l["druh"] in ("silnice", "silnice_neevidovana", "ulice", "cesta")]
    strom, delka = STRtree(cary), 0.0
    for i, g in enumerate(cary):
        for j in strom.query(g):
            if j > i:
                delka += sum(c.length for c in _usecky(g.intersection(cary[j].buffer(blizko))) if c.length > 2)
    return delka, sum(c.length for c in cary)


def nacti_plochy(pilot):
    ctverec, vysledek = _ctverec(pilot), []
    for druh, cislo in PLOCHY.items():
        for prvek in _stahni(pilot, druh, cislo):
            # Esri: vnější obvod je po směru hodinových ručiček, díry proti směru
            kruhy = [Polygon(_na_utm(k)).buffer(0) for k in prvek["geometry"]["rings"] if len(k) > 3]
            vnejsi = [Polygon(_na_utm(k)).exterior.is_ccw is False for k in prvek["geometry"]["rings"] if len(k) > 3]
            plne = unary_union([k for k, v in zip(kruhy, vnejsi) if v])
            diry = unary_union([k for k, v in zip(kruhy, vnejsi) if not v])
            rez = plne.difference(diry).intersection(ctverec)
            for g in getattr(rez, "geoms", [rez]):
                if g.geom_type == "Polygon" and g.area > 1:
                    a = prvek["attributes"]
                    vysledek.append(dict(druh=druh, geometrie=g, nazev=(a.get("jmeno") or "").strip(),
                                         podtyp=str(a.get("druhbud") or a.get("typ_pudy_p") or "").strip()))
    return vysledek
