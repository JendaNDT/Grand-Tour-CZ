"""Nastavení pilotního čtverce a cesty ke složkám."""
import json
from dataclasses import dataclass, field
from pathlib import Path

KOREN = Path(__file__).resolve().parent.parent
SUROVA = KOREN / "data" / "surova"


@dataclass(frozen=True)
class Pilot:
    nazev: str
    popis: str
    vychod_0: float        # levý (západní) okraj v ETRS89 / UTM 33N, metry
    sever_0: float         # dolní (jižní) okraj, metry
    velikost_m: int        # 1008 m = 1009 bodů výškové mapy po 1 m (rozměr pro Unreal)
    vyska_min_m: float     # společný výškový rozsah pro celou ČR
    vyska_max_m: float
    vyska_pocatku_m: float # nadmořská výška, která bude v Unrealu Z = 0
    start_x: float         # kde ve hře začíná hráč: metry od středu na východ
    start_y: float         # a na jih
    povrchy: tuple = ()    # povrch určený ručně: {"nazev", "duvod", "povrch", "obvod": [[x, y], …]}
    nasypy: tuple = ()     # nájezdy, které v terénu chybí: body osy [x, y, výška nad počátkem] a šířka od osy
    prechody: tuple = ()   # přechody, které v datech města chybí: {"nazev", "duvod", "od": [x, y], "do": [x, y]} napříč vozovkou
    ostruvky: tuple = ()   # dopravní ostrůvky, které se na snímku tváří jako vozovka: {"nazev", "duvod", "obvod": [[x, y], …]}
    sipky: dict = field(default_factory=dict)      # šipky, u kterých data města neříkají směr: {"duvod", "seznam": [[x, y, směr ve stupních, druh], …]}
    smery: dict = field(default_factory=dict)      # jednosměrky, které data ani značky neprozradí: {"duvod", "seznam": [[x, y, směr ve stupních], …], "objezdy": [[x, y středu], …]}
    stani: tuple = ()      # řady stání na parkovištích, která data města nemají: {"nazev", "duvod", "cary", "rady": [{"od", "do", "pocet"}]}

    @property
    def vystup(self) -> Path:
        return KOREN / "vystup" / self.nazev

    @property
    def stred(self):
        return self.vychod_0 + self.velikost_m / 2, self.sever_0 + self.velikost_m / 2

    def mistni(self, vychod, sever):
        """Převod na místní metry: X = východ, Y = JIH (stejně jako v Unrealu)."""
        e, n = self.stred
        return vychod - e, n - sever

    def z_mistnich(self, x, y):
        e, n = self.stred
        return e + x, n - y


def nacti(cesta=KOREN / "pilot.json") -> Pilot:
    pilot = Pilot(**json.loads(Path(cesta).read_text(encoding="utf-8")))
    pilot.vystup.mkdir(parents=True, exist_ok=True)
    SUROVA.mkdir(parents=True, exist_ok=True)
    return pilot
