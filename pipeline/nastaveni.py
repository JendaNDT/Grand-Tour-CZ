"""Nastavení mapy: mřížka čtverců, ruční opravy a cesty ke složkám.

Mapa je mřížka čtverců 1008 × 1008 m. Čtverec (0, 0) je centrum z pilot.json, první číslo roste na východ a druhé na sever. Které
čtverce mapa má, říká mapa.json. Každý čtverec se počítá v okně, které je na každé straně o OKRAJ_M větší, aby na sousedy navazoval.
"""
import json
import os
from dataclasses import dataclass, field, fields, replace
from functools import lru_cache
from pathlib import Path

import numpy as np

KOREN = Path(__file__).resolve().parent.parent
SUROVA = KOREN / "data" / "surova"
VYSTUP = KOREN / "vystup"
MEZI = KOREN / "data" / "mezi"           # rozpracované čtverce mezi kroky přípravy
OPRAVY = KOREN / "ctverce"               # ruční opravy dalších čtverců: <název>.json se stejnými poli jako pilot.json
CTVEREC_M = 1008                         # 1008 m = 1009 bodů výškové mapy po 1 m (rozměr pro Unreal)
OKRAJ_M = 120                            # přesah okna, ve kterém se čtverec počítá


@dataclass(frozen=True)
class Pilot:
    nazev: str
    popis: str
    vychod_0: float        # levý (západní) okraj v ETRS89 / UTM 33N, metry
    sever_0: float         # dolní (jižní) okraj, metry
    velikost_m: int        # strana počítaného okna i s přesahem
    vyska_min_m: float     # společný výškový rozsah pro celou ČR
    vyska_max_m: float
    vyska_pocatku_m: float # nadmořská výška, která bude v Unrealu Z = 0
    start_x: float         # kde ve hře začíná hráč: metry od středu na východ
    start_y: float         # a na jih
    povrchy: tuple = ()    # povrch určený ručně: {"nazev", "duvod", "povrch", "obvod": [[x, y], …]}
    nasypy: tuple = ()     # nájezdy, které v terénu chybí: body osy [x, y, výška nad počátkem] a šířka od osy
    desky: tuple = ()      # mosty a podjezdy, které v datech chybí: {"nazev", "duvod", "druh": "nad" | "pod" | "pres", "body": [[x, y] nebo [x, y, výška nad počátkem], …], "sirka"}
    prechody: tuple = ()   # přechody, které v datech města chybí: {"nazev", "duvod", "od": [x, y], "do": [x, y]} napříč vozovkou
    ostruvky: tuple = ()   # dopravní ostrůvky, které se na snímku tváří jako vozovka: {"nazev", "duvod", "obvod": [[x, y], …]}
    sipky: dict = field(default_factory=dict)      # šipky, u kterých data města neříkají směr: {"duvod", "seznam": [[x, y, směr ve stupních, druh], …]}
    smery: dict = field(default_factory=dict)      # jednosměrky, které data ani značky neprozradí: {"duvod", "seznam": [[x, y, směr ve stupních], …], "objezdy": [[x, y středu], …]}
    vedeni: tuple = ()     # kudy vede pruh, když to čáry ani osa neřeknou: (x, y, směr ve stupních), v JSON {"duvod", "seznam": [[x, y, směr], …]}
    stani: tuple = ()      # řady stání na parkovištích, která data města nemají: {"nazev", "duvod", "cary", "rady": [{"od", "do", "pocet"}]}
    vynechat: tuple = ()   # lampy, značky a zaparkovaná auta, která by ve hře stála v cestě: {"duvod", "body": [[x, y], …]}
    srovnat: tuple = ()    # místa, kolem kterých silnice vyšla prudší než jaká ve městě je, a stoupání se má rozložit: {"duvod", "body": [[x, y, okruh v metrech], …]}
    kde: tuple = (0, 0)    # sloupec a řada v mřížce
    okraj_m: int = 0       # o kolik je okno na každé straně větší než čtverec

    @property
    def vystup(self) -> Path:
        return VYSTUP / self.nazev

    @property
    def mezi(self) -> Path:
        return MEZI / self.nazev

    @property
    def stred(self):
        return self.vychod_0 + self.velikost_m / 2, self.sever_0 + self.velikost_m / 2

    @property
    def jadro_m(self):
        """Strana samotného čtverce bez přesahu."""
        return self.velikost_m - 2 * self.okraj_m

    @property
    def posun(self):
        """Kde leží střed čtverce v místních metrech centra, to jsou souřadnice ve hře (X = východ, Y = jih)."""
        return self.kde[0] * CTVEREC_M, -self.kde[1] * CTVEREC_M

    def mistni(self, vychod, sever):
        """Převod na místní metry: X = východ, Y = JIH (stejně jako v Unrealu)."""
        e, n = self.stred
        return vychod - e, n - sever

    def z_mistnich(self, x, y):
        e, n = self.stred
        return e + x, n - y

    def v_jadru(self, x, y):
        """Patří místo tomuhle čtverci? Na společné hraně patří vždy právě jednomu."""
        pul, x, y = self.jadro_m / 2, np.asarray(x, float), np.asarray(y, float)
        return (x >= -pul) & (x < pul) & (y >= -pul) & (y < pul)

    def okno(self, okraj=OKRAJ_M):
        """Tentýž čtverec s jiným přesahem. Střed a místní souřadnice zůstávají."""
        zmena = okraj - self.okraj_m
        return replace(self, vychod_0=self.vychod_0 - zmena, sever_0=self.sever_0 - zmena, velikost_m=self.velikost_m + 2 * zmena, okraj_m=okraj)


# ---------------------------------------------------------------- mřížka

def jmeno(s, r):
    """Název čtverce, například plzen_z1_s2 = jeden na západ a dva na sever od centra."""
    if (s, r) == (0, 0):
        return _centrum()["nazev"]
    casti = [f"{'v' if s > 0 else 'z'}{abs(s)}"] * bool(s) + [f"{'s' if r > 0 else 'j'}{abs(r)}"] * bool(r)
    return "plzen_" + "_".join(casti)


def v_mrizce(vychod, sever):
    """Sloupec a řada čtverce, ve kterém místo leží."""
    c = _centrum()
    return (np.floor((np.asarray(v, float) - o) / CTVEREC_M).astype(int) for v, o in ((vychod, c["vychod_0"]), (sever, c["sever_0"])))


@lru_cache(maxsize=1)
def _centrum():
    c = json.loads((KOREN / "pilot.json").read_text(encoding="utf-8"))
    if c["velikost_m"] != CTVEREC_M:
        raise RuntimeError("Mřížka čtverců počítá s velikostí 1008 m, v pilot.json je jiná.")
    return c


def soubor_mapy():
    """Seznam čtverců a věcí, které patří celé mapě. Jinou mapu si nastaví jen zkouška."""
    return Path(os.environ.get("GRANDTOUR_MAPA") or KOREN / "mapa.json")


@lru_cache(maxsize=1)
def ctverce():
    """[(sloupec, řada)] všech čtverců mapy, centrum první."""
    vse = [tuple(k) for k in json.loads(soubor_mapy().read_text(encoding="utf-8"))["ctverce"]]
    return sorted(set(vse), key=lambda k: (k != (0, 0), max(map(abs, k)), k))


@lru_cache(maxsize=1)
def delene_ulice():
    """Jména ulic, které mají pro každý směr vlastní vozovku. Mapa u nich směr jízdy neuvádí, je ověřený na snímku."""
    return tuple(json.loads(soubor_mapy().read_text(encoding="utf-8")).get("delene_ulice", ()))


# ---------------------------------------------------------------- ruční opravy

def _opravy(s, r):
    if (s, r) == (0, 0):
        return _centrum()
    soubor = OPRAVY / f"{jmeno(s, r)}.json"
    return json.loads(soubor.read_text(encoding="utf-8")) if soubor.exists() else {}


def _posunute(opravy, dx, dy, pul):
    """Ruční opravy v souřadnicích posunutých o (dx, dy). Nechá jen ty, které zasahují do okna."""
    b = lambda p: [p[0] + dx, p[1] + dy, *p[2:]]                                             # noqa: E731
    uvnitr = lambda body: any(abs(p[0]) < pul and abs(p[1]) < pul for p in body)               # noqa: E731
    ven = {}
    for druh, pole in (("povrchy", "obvod"), ("ostruvky", "obvod"), ("nasypy", "body"), ("desky", "body"), ("vynechat", "body"), ("srovnat", "body")):
        ven[druh] = [o | {pole: q} for o in opravy.get(druh, ()) if uvnitr(q := [b(p) for p in o[pole]])]
    ven["prechody"] = [o | dict(od=b(o["od"]), do=b(o["do"])) for o in opravy.get("prechody", ()) if uvnitr([b(o["od"]), b(o["do"])])]
    ven["stani"] = [o | dict(rady=rady) for o in opravy.get("stani", ())
                    if (rady := [x | dict(od=b(x["od"]), do=b(x["do"])) for x in o["rady"] if uvnitr([b(x["od"]), b(x["do"])])])]
    ven["sipky"] = [q for p in opravy.get("sipky", {}).get("seznam", ()) if uvnitr([q := b(p)])]
    ven["smery"] = [q for p in opravy.get("smery", {}).get("seznam", ()) if uvnitr([q := b(p)])]
    ven["vedeni"] = [q for p in opravy.get("vedeni", {}).get("seznam", ()) if uvnitr([q := b(p)])]
    ven["objezdy"] = [q for p in opravy.get("smery", {}).get("objezdy", ()) if uvnitr([q := b(p)])]
    return ven


def ctverec(s, r, okraj=0) -> Pilot:
    """Nastavení jednoho čtverce mapy. Ruční opravy sousedů, které zasahují do okna, platí i v něm."""
    return _ctverec(int(s), int(r), int(okraj))


@lru_cache(maxsize=64)
def _ctverec(s, r, okraj):
    c = _centrum()
    pul, vse = CTVEREC_M / 2 + okraj, {}
    for ds in (-1, 0, 1):
        for dr in (-1, 0, 1):
            if okraj or (ds, dr) == (0, 0):
                for druh, seznam in _posunute(_opravy(s + ds, r + dr), ds * CTVEREC_M, -dr * CTVEREC_M, pul).items():
                    vse.setdefault(druh, []).extend(seznam)
    popis = c["popis"] if (s, r) == (0, 0) else _opravy(s, r).get("popis", f"Plzeň, čtverec {jmeno(s, r)[6:].replace('_', ' ')}")
    return Pilot(nazev=jmeno(s, r), popis=popis, vychod_0=c["vychod_0"] + s * CTVEREC_M - okraj, sever_0=c["sever_0"] + r * CTVEREC_M - okraj,
                 velikost_m=CTVEREC_M + 2 * okraj, vyska_min_m=c["vyska_min_m"], vyska_max_m=c["vyska_max_m"], vyska_pocatku_m=c["vyska_pocatku_m"],
                 start_x=c["start_x"] - s * CTVEREC_M, start_y=c["start_y"] + r * CTVEREC_M,
                 povrchy=tuple(vse["povrchy"]), nasypy=tuple(vse["nasypy"]), desky=tuple(vse["desky"]), prechody=tuple(vse["prechody"]),
                 ostruvky=tuple(vse["ostruvky"]), sipky=dict(seznam=vse["sipky"]), smery=dict(seznam=vse["smery"], objezdy=vse["objezdy"]), stani=tuple(vse["stani"]),
                 vynechat=tuple(vse["vynechat"]), srovnat=tuple(vse["srovnat"]), vedeni=tuple(vse["vedeni"]), kde=(s, r), okraj_m=okraj)


def oblast(okraj=OKRAJ_M) -> Pilot:
    """Nejmenší čtvercové okno kolem centra, do kterého se vejde celá mapa. Počítá se v něm provoz, který hranice čtverců nezná."""
    daleko = max(max(map(abs, k)) for k in ctverce())
    c, pul, vse = _centrum(), CTVEREC_M * (daleko + 0.5) + okraj, {}
    for s, r in ctverce():
        for druh, seznam in _posunute(_opravy(s, r), s * CTVEREC_M, -r * CTVEREC_M, pul).items():
            vse.setdefault(druh, []).extend(seznam)
    p = _ctverec(0, 0, 0)
    d = CTVEREC_M * daleko + okraj
    return replace(p, vychod_0=c["vychod_0"] - d, sever_0=c["sever_0"] - d, velikost_m=int(2 * pul), okraj_m=okraj, povrchy=tuple(vse["povrchy"]), nasypy=tuple(vse["nasypy"]),
                   desky=tuple(vse["desky"]), prechody=tuple(vse["prechody"]), ostruvky=tuple(vse["ostruvky"]), sipky=dict(seznam=vse["sipky"]),
                   smery=dict(seznam=vse["smery"], objezdy=vse["objezdy"]), stani=tuple(vse["stani"]), vynechat=tuple(vse["vynechat"]), srovnat=tuple(vse["srovnat"]), vedeni=tuple(vse["vedeni"]))


def nacti() -> Pilot:
    """Centrum bez přesahu."""
    pilot = ctverec(0, 0)
    pilot.vystup.mkdir(parents=True, exist_ok=True)
    SUROVA.mkdir(parents=True, exist_ok=True)
    return pilot


assert {f.name for f in fields(Pilot)} >= {"kde", "okraj_m"}
