"""Vyrobí model tramvaje:  python tramvaj/vuz.py

Smyšlená nízkopodlažní tramvaj ze tří článků, vlastní návrh bez značek a log. Rozměry musí sedět s VUZ v pipeline/tramvaje.py:
články jsou po 9 metrech a každý se klade mezi dvě místa na koleji, vpředu tak pěkně zatáčejí. Výsledek je ve vystup/tramvaj:
tramvaj.glb (celo, stred, zad), tramvaj.json (rozměry a tvary pro narážení) a T_tramvaj_cile.png (nápisy na displejích).
Metry; x = dopředu, y = doprava (tam jsou dveře), z = nahoru, počátek je uprostřed článku na temeni koleje.
Barva je v bodech modelu, drsnost a kovovost místo souřadnic obrázku. Ke kovovosti je přičtený dvojnásobek čísla, které říká, co se
na voze hýbe nebo svítí (CASTI), rozhýbe to materiál v do_unrealu/tramvaje.py. Dveře se předsunou ven a rozjedou do stran.
Náhled:  blender --background --factory-startup --python tramvaj/nahled.py -- SLOŽKA
"""
import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

KOREN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOREN))
from pipeline import glb  # noqa: E402
from ulice.modely import Model  # noqa: E402
from ulice.znacky import _pismo  # noqa: E402

VYSTUP = KOREN / "vystup" / "tramvaj"
CLANEK, DELKA, SIRKA = 9.0, 27.0, 2.48
CASTI = {"predni": 1, "zadni": 2, "dvere_vpred": 3, "dvere_vzad": 4, "vnitrni": 5, "sberac": 6}
KONEC = 3.93                       # kde končí skříň u kloubu, od středu článku
PATKA_SBERACE, SBERAC = 3.50, 5.5  # odkud se sběrač zvedá a jak vysoko sahá v modelu
PODLAHA, STROP = 0.38, 2.56
PAS = 0.98, 2.42                   # okenní pás
RADKU = 8                          # řádků v obrázku nápisů

ZLUTA, ZELENA = ((238, 176, 22), .24, 0), ((14, 92, 58), .26, 0)
CERNA, KREM = ((17, 18, 20), .16, 0), ((226, 224, 214), .28, 0)
STRECHA, SEDA = ((128, 131, 132), .5, .2), ((92, 95, 98), .5, .4)
SPODEK, GUMA = ((20, 20, 21), .8, 0), ((26, 26, 28), .85, 0)
OCEL, NEREZ = ((150, 152, 154), .35, .9), ((188, 190, 190), .3, .9)
STENA, PODLAHOVINA = ((196, 199, 196), .55, 0), ((58, 62, 66), .75, 0)
TYC, SEDAK, SKORAPKA = ((240, 186, 30), .3, 0), ((24, 74, 92), .85, 0), ((70, 74, 78), .5, 0)
SKLO, TMAVE_SKLO = ((120, 140, 138), .05, 0, "sklo"), ((52, 60, 60), .05, 0, "sklo")


def cast(povrch, jmeno):
    """Stejný povrch, jen s číslem toho, co se na voze hýbe nebo svítí."""
    return (povrch[0], povrch[1], povrch[2] + 2 * CASTI[jmeno], *povrch[3:])


def _krivka(body):
    z, h = np.array(body, float).T
    return lambda q: np.interp(q, z, h)


def _hladka_krivka(body):
    """Hladká křivka přes zadané body, bez překmitů (monotónní)."""
    from scipy.interpolate import PchipInterpolator
    z, h = np.array(body, float).T
    f = PchipInterpolator(z, h)
    return lambda q: f(np.clip(q, z[0], z[-1]))


PULKA = _hladka_krivka([(.20, 1.175), (.34, 1.215), (.55, 1.236), (.95, 1.24), (1.6, 1.236), (2.42, 1.212), (2.70, 1.165), (2.90, 1.075), (3.04, .93)])      # půl šířky ve výšce z
CELO = _hladka_krivka([(.20, 4.22), (.34, 4.36), (.60, 4.47), (.90, 4.50), (1.10, 4.475), (1.7, 4.29), (2.42, 3.98), (2.70, 3.80), (2.90, 3.60), (3.04, 3.36)])
ZACATEK, OBLOUK = 2.45, 2.75      # odkud se skříň vpředu zaobluje a jak dlouhé je zaoblení po obvodu
VRCH = 3.04
CELNI = 3.62                       # kde na boku začíná čelní sklo


class Clanek(Model):
    """`celo`: 1 = zaoblený předek vpředu, −1 = vzadu, 0 = prostřední článek s klouby na obou koncích."""

    def __init__(self, celo):
        super().__init__()
        self.celo = celo
        self.displeje = []
        t = np.linspace(0, 1, 400)                             # zaoblení po stejných krocích délky
        b = self._oblouk(t, 1.5)
        s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(b, axis=0).T))])
        self.t_delky = lambda u: np.interp(np.clip(u, 0, 1), s / s[-1], t)

    @staticmethod
    def _oblouk(t, z):
        uhel, n = np.pi / 2 * (1 - np.asarray(t, float)), 3.1
        return np.stack([ZACATEK + (CELO(z) - ZACATEK) * np.abs(np.cos(uhel)) ** (2 / n), PULKA(z) * np.abs(np.sin(uhel)) ** (2 / n)], -1)

    def bod(self, u, z, strana):
        """Bod na skříni: `u` = kolik metrů od středu článku směrem k čelu, za ZACATEK po zaoblení až do osy vozu."""
        u, z = np.broadcast_arrays(np.asarray(u, float), np.asarray(z, float))
        rovne = np.stack([u, PULKA(z)], -1)
        if self.celo:
            o = self._oblouk(self.t_delky((u - ZACATEK) / OBLOUK), z)
            rovne = np.where((u > ZACATEK)[..., None], o, rovne)
        return np.stack([rovne[..., 0] * (self.celo or 1), rovne[..., 1] * strana, z], -1)

    def plat(self, u0, u1, z0, z1, strana, povrch, odsun=0.0, dovnitr=False, krok=.22):
        """Obdélník na skříni. `odsun` ven, `dovnitr`: je vidět zevnitř vozu."""
        nu = max(1, math.ceil((u1 - max(u0, ZACATEK if self.celo else 99)) / .09)) + (u0 < ZACATEK) if self.celo and u1 > ZACATEK else 1
        u = np.unique(np.concatenate([np.linspace(max(u0, ZACATEK), u1, nu + 1), [u0]])) if self.celo and u1 > ZACATEK else np.array([u0, u1])
        z = np.linspace(z0, z1, max(1, math.ceil((z1 - z0) / krok)) + 1)
        U, Z = np.meshgrid(u, z, indexing="ij")
        h = 2e-3
        kolmo = np.cross(self.bod(np.minimum(U + h, ZACATEK + OBLOUK), Z, strana) - self.bod(U - h, Z, strana), self.bod(U, Z + h, strana) - self.bod(U, Z - h, strana))
        kolmo[..., 1] = np.where(self.celo and (U > ZACATEK + OBLOUK - 1e-6), 0, kolmo[..., 1])
        kolmo /= np.maximum(np.linalg.norm(kolmo, axis=-1, keepdims=True), 1e-9)
        p = self.bod(U, Z, strana)
        ven = p - np.array([(self.celo or 1) * -1.0, 0, 1.2])
        smer = np.where((kolmo * ven * [1, 1, .3]).sum(-1, keepdims=True) < 0, -1, 1)
        kolmo = kolmo * smer
        b = p + kolmo * odsun
        n = -kolmo if dovnitr else kolmo
        i, j = np.meshgrid(np.arange(len(u) - 1), np.arange(len(z) - 1), indexing="ij")
        a = (i * len(z) + j).ravel()
        k = len(z)
        self.pridej(b.reshape(-1, 3), n.reshape(-1, 3), np.concatenate([np.column_stack([a, a + k, a + k + 1]), np.column_stack([a, a + k + 1, a + 1])]), povrch)

    def deska(self, rohy, normala, povrch):
        self.pridej(rohy, np.tile(normala, (4, 1)), [(0, 1, 2), (0, 2, 3)], povrch)

    def ram(self, u0, u1, z0, z1, strana, povrch, w=.045, **k):
        """Rámeček po obvodu okna."""
        self.plat(u0, u1, z0, z0 + w, strana, povrch, **k)
        self.plat(u0, u1, z1 - w, z1, strana, povrch, **k)
        self.plat(u0, u0 + w, z0 + w, z1 - w, strana, povrch, **k)
        self.plat(u1 - w, u1, z0 + w, z1 - w, strana, povrch, **k)

    # ------------------------------------------------------------ skříň

    def skrin(self, strana, okna, dvere):
        """`okna`: [(od, do)], `dvere`: [(od, do, počet křídel)], všechno v metrech podél skříně."""
        od, do = -KONEC, (ZACATEK + OBLOUK if self.celo else KONEC)
        vne = [(a, b) for a, b, _ in dvere]
        volne, x = [], od
        for a, b in sorted(vne):
            volne.append((x, a))
            x = b
        volne.append((x, do))
        for a, b in volne:                                      # pod okny: zelený lem, žlutý bok
            self.plat(a, b, .20, .42, strana, ZELENA)
            self.plat(a, b, .42, PAS[0], strana, ZLUTA, krok=.14)
            self.plat(a, min(b, ZACATEK + .2), PODLAHA, PAS[0], strana, STENA, -.055, True)
        for a, b in vne:
            self.plat(a, b, .20, .335, strana, ZELENA)
        x = od                                                  # sloupky mezi okny jsou černé a lesklé jako sklo
        for a, b in sorted(okna + vne):
            if a - x > .01:
                self.plat(x, a, *PAS, strana, CERNA)
                self.plat(x, a, *PAS, strana, STENA, -.055, True)
            x = b
        kraj = CELNI if self.celo else do
        if kraj - x > .01:
            self.plat(x, kraj, *PAS, strana, CERNA)
        if self.celo:                                           # čelní sklo přes celou šířku vozu
            self.plat(CELNI, CELNI + .06, *PAS, strana, CERNA)
            self.plat(CELNI + .06, do, PAS[0], PAS[0] + .07, strana, CERNA)
            self.plat(CELNI + .06, do, PAS[1] - .05, PAS[1], strana, CERNA)
            self.plat(CELNI + .06, do, PAS[0] + .07, PAS[1] - .05, strana, TMAVE_SKLO, krok=.12)
        for a, b in okna:
            predni = b > ZACATEK + .5
            self.ram(a, b, *PAS, strana, CERNA)
            self.ram(a, b, *PAS, strana, GUMA, odsun=-.012, dovnitr=True)
            self.plat(a + .045, b - .045, PAS[0] + .045, PAS[1] - .045, strana, TMAVE_SKLO if predni else SKLO, -.002)
        self.plat(od, do, PAS[1], 2.56, strana, KREM, krok=.07)
        self.plat(od, do, 2.56, VRCH, strana, KREM, krok=.05)
        self.plat(od, min(do, ZACATEK + .2), PAS[1], STROP, strana, STENA, -.055, True)
        for a, b, kridel in dvere:
            self._dvere(a, b, kridel, strana)

    def _dvere(self, a, b, kridel, strana):
        k = self.celo or 1
        stred = (a + b) / 2
        # Křídlo jede vždycky od středu dveří, u jednokřídlých dozadu.
        kridla = [(a, stred - .006, -1), (stred + .006, b, 1)] if kridel == 2 else [(a, b, -1 * k)]
        for u0, u1, kam in kridla:
            jmeno = "dvere_vpred" if kam * k > 0 else "dvere_vzad"
            for odsun, dovnitr in ((.006, False), (-.028, True)):
                barva = cast(CERNA if not dovnitr else SEDA, jmeno)
                self.ram(u0 + .006, u1 - .006, .345, 2.415, strana, barva, .06, odsun=odsun, dovnitr=dovnitr)
                self.plat(u0 + .066, u1 - .066, .405, .62, strana, cast(ZELENA, jmeno) if not dovnitr else barva, odsun, dovnitr)
            self.plat(u0 + .066, u1 - .066, .62, 2.355, strana, cast(SKLO, jmeno), -.004)
            x = (u0 if kam > 0 else u1) * k                     # madlo na křídle
            q = PULKA(1.2) - .07
            self.trubka([(x + (.12 if kam * k > 0 else -.12), strana * q, .95), (x + (.12 if kam * k > 0 else -.12), strana * q, 1.65)], .014, cast(TYC, jmeno), 8)
        for u in (a, b):                                        # ostění dveří a schůdek
            x, y0, y1 = u * k, PULKA(1) - .055, PULKA(1) - .005
            self.deska([(x, strana * y0, .34), (x, strana * y1, .34), (x, strana * y1, 2.42), (x, strana * y0, 2.42)], (np.sign(stred - u) * k, 0, 0), SEDA)
        y0, y1 = 1.02, PULKA(.34) - .004
        self.deska([(a * k, strana * y0, .375), (b * k, strana * y0, .375), (b * k, strana * y1, .345), (a * k, strana * y1, .345)], (0, strana * .1, 1), TYC)

    def strecha(self):
        x = np.linspace(-KONEC, KONEC if not self.celo else ZACATEK, 3)
        if self.celo:
            x = np.concatenate([x, ZACATEK + (CELO(VRCH) - ZACATEK) * np.sin(np.linspace(0, np.pi / 2, 12)[1:]) * .9999])
        n = 3.1
        w = np.where(x > ZACATEK, PULKA(VRCH) * np.maximum(1 - ((x - ZACATEK) / (CELO(VRCH) - ZACATEK)).clip(0, 1) ** n, 0) ** (1 / n), PULKA(VRCH)) if self.celo else np.full(len(x), PULKA(VRCH))
        f = np.linspace(-1, 1, 13)
        b = np.stack([np.tile(x[:, None] * (self.celo or 1), (1, 13)), w[:, None] * f, VRCH + .10 * (1 - np.abs(f) ** 2.6) * (1 - ((x - ZACATEK) / (CELO(VRCH) - ZACATEK)).clip(0, 1) ** 4 if self.celo else np.ones(len(x)))[:, None]], -1)
        sklon = np.sign(f) * np.abs(f) ** 1.6 * .26 / PULKA(VRCH)
        nn = np.broadcast_to(np.stack([0 * f, sklon, np.ones(13)], -1), b.shape)
        i, j = np.meshgrid(np.arange(len(x) - 1), np.arange(12), indexing="ij")
        a = (i * 13 + j).ravel()
        self.pridej(b.reshape(-1, 3), nn.reshape(-1, 3), np.concatenate([np.column_stack([a, a + 13, a + 14]), np.column_stack([a, a + 14, a + 1])]), STRECHA)

    def konec_skrine(self, kam):
        """Zadní stěna článku u kloubu s průchodem. `kam` = na kterou stranu se dívá."""
        x = kam * KONEC
        z = np.unique(np.r_[np.linspace(.20, VRCH, 16), PODLAHA, 2.24])
        for s in (1, -1):
            for z0, z1 in zip(z, z[1:]):
                y = [min(.74, PULKA(q)) if PODLAHA < q < 2.24 else 0 for q in (z0 + 1e-6, z1 - 1e-6)]
                self.deska([(x, s * y[0], z0), (x, s * PULKA(z0), z0), (x, s * PULKA(z1), z1), (x, s * y[1], z1)], (kam, 0, 0), GUMA)
                if PODLAHA - .1 < z0 and z1 < STROP + .1:
                    self.deska([(x - kam * .05, s * y[0], z0), (x - kam * .05, s * (PULKA(z0) - .05), z0), (x - kam * .05, s * (PULKA(z1) - .05), z1), (x - kam * .05, s * y[1], z1)], (-kam, 0, 0), STENA)
        self.deska([(x, -PULKA(VRCH), VRCH), (x, PULKA(VRCH), VRCH), (x, .6, VRCH + .092), (x, -.6, VRCH + .092)], (kam, 0, 0), GUMA)

    def kloub(self, x):
        """Měch kolem kloubu: na každé straně kus válce, takže sedí v každé zatáčce. Uprostřed se prochází."""
        k = 64
        for strana in (1, -1):
            u = strana * np.pi / 2 + np.radians(np.linspace(-40, 40, 31))
            r = np.where(np.arange(31) % 2, 1.185, 1.115)
            i = np.arange(30)
            for znam in (1, -1):
                q = r - .02 * (znam < 0)
                c = np.stack([x + q * np.cos(u), q * np.sin(u)], -1)
                nn = np.stack([np.cos(u), np.sin(u), 0 * u], -1) * znam
                b = np.concatenate([np.column_stack([c, np.full(31, z)]) for z in (.33, 2.96)])
                self.pridej(b, np.concatenate([nn, nn]), np.concatenate([np.column_stack([i, i + 1, i + 32]), np.column_stack([i, i + 32, i + 31])]), GUMA)
        u = np.arange(2 * k) * np.pi / k
        kruh = lambda q, z: np.column_stack([x + q * np.cos(u), q * np.sin(u), np.full(2 * k, z)])                      # noqa: E731
        self._viko(kruh(1.15, 2.96), (0, 0, 1), GUMA)
        self._viko(kruh(1.15, .33), (0, 0, -1), GUMA)
        self._viko(kruh(1.10, 2.5), (0, 0, -1), STENA)
        self._viko(kruh(1.10, PODLAHA + .012), (0, 0, 1), PODLAHOVINA)

    def podvozek(self):
        for x in (-.92, .92):
            for y in (-.7175, .7175):
                s = np.sign(y)
                self.trubka([(x, y - s * .06, .30), (x, y + s * .055, .30)], .30, OCEL, 28)
                self.trubka([(x, y + s * .055, .30), (x, y + s * .075, .30)], .20, SPODEK, 20)
            self.trubka([(x, -.66, .30), (x, .66, .30)], .07, SPODEK, 10)
        for y in (-.98, .98):
            self.lat((-1.35, y, .33), (1.35, y, .33), .14, .12, SPODEK)
        a, b = (-KONEC, 3.4) if self.celo else (-KONEC, KONEC)
        self.deska([(a * (self.celo or 1), -1.15, .235), (b * (self.celo or 1), -1.15, .235), (b * (self.celo or 1), 1.15, .235), (a * (self.celo or 1), 1.15, .235)], (0, 0, -1), SPODEK)

    # ------------------------------------------------------------ vnitřek

    def vnitrek(self, sedadla, tyce):
        k, (a, b) = self.celo or 1, ((-KONEC, 2.25) if self.celo else (-KONEC, KONEC))
        w = PULKA(1.0) - .05
        for x0, x1 in zip(np.linspace(a, b, 5), np.linspace(a, b, 5)[1:]):
            self.deska([(x0 * k, -w, PODLAHA), (x1 * k, -w, PODLAHA), (x1 * k, w, PODLAHA), (x0 * k, w, PODLAHA)], (0, 0, 1), PODLAHOVINA)
            self.deska([(x0 * k, -w, STROP), (x1 * k, -w, STROP), (x1 * k, w, STROP), (x0 * k, w, STROP)], (0, 0, -1), STENA)
        for y in (-.62, .62):                                   # světla na stropě
            self.lat(((a + .15) * k, y, STROP - .012), ((b - .1) * k, y, STROP - .012), .12, .02, cast(((236, 238, 232), .3, 0), "vnitrni"))
        for x, y, kam in sedadla:
            self._sedadlo(x, y, kam)
        for x, y in tyce:
            self.trubka([(x, y, PODLAHA), (x, y, STROP)], .0175, TYC, 10)
        for y in (-.48, .48):                                   # madla u stropu
            self.trubka([((a + .3) * k, y, 1.96), ((b - .3) * k, y, 1.96)], .016, TYC, 8)
            for x in np.linspace(a + .5, b - .5, 5):
                self.trubka([(x * k, y, 1.96), (x * k, y, STROP)], .010, TYC, 6)

    def _sedadlo(self, x, y, kam):
        """Dvojsedadlo nebo sedadlo u okna, `kam` = 1 čelem dopředu."""
        w = .43
        self.lat((x - kam * .20, y, .78), (x + kam * .22, y, .80), w, .075, SEDAK, zkos=.02)
        self.lat((x - kam * .21, y, .80), (x - kam * .31, y, 1.42), w, .065, SEDAK, (1, 0, .16), zkos=.02)
        self.lat((x - kam * .255, y, .78), (x - kam * .355, y, 1.44), w + .02, .02, SKORAPKA, (1, 0, .16))
        self.lat((x - kam * .20, y, .735), (x + kam * .20, y, .745), w + .01, .03, SKORAPKA)
        self.lat((x - .02, y, PODLAHA), (x - .02, y, .74), .08, .06, SKORAPKA, (0, 1, 0))
        self.trubka([(x - kam * .345, y - w * .42, 1.43), (x - kam * .355, y - w * .3, 1.50), (x - kam * .355, y + w * .3, 1.50), (x - kam * .345, y + w * .42, 1.43)], .013, TYC, 8)

    def kabina(self, s_ridicem):
        """Přepážka za řidičem, pult a u předního článku i řidič."""
        k, x = self.celo, 2.27
        w = PULKA(1.0) - .05
        self.lat((x * k, 0, PODLAHA), (x * k, 0, 1.05), 2 * w, .04, SEDA, (1, 0, 0))
        self.lat((x * k, 0, 1.05), (x * k, 0, STROP), 2 * w, .012, TMAVE_SKLO, (1, 0, 0))
        for y in (-w, -.42, .42, w):
            self.lat((x * k, y, 1.05), (x * k, y, STROP), .05, .05, SEDA, (1, 0, 0))
        self.deska([(x * k, -w, PODLAHA), (3.95 * k, -.95, PODLAHA), (3.95 * k, .95, PODLAHA), (x * k, w, PODLAHA)], (0, 0, 1), PODLAHOVINA)
        self.deska([(x * k, -w, STROP), (3.62 * k, -.8, STROP), (3.62 * k, .8, STROP), (x * k, w, STROP)], (0, 0, -1), SEDA)
        self.lat((3.72 * k, -.92, .95), (3.72 * k, .92, .95), .62, .10, ((38, 40, 43), .6, 0), zkos=.03)
        self.lat((3.98 * k, -.9, .62), (3.98 * k, .9, .62), .30, .62, ((38, 40, 43), .6, 0))
        self.lat((3.60 * k, -.32, 1.06), (3.60 * k, .32, 1.06), .26, .05, CERNA, (-.5 * k, 0, 1))
        self.lat((2.72 * k, 0, .84), (3.14 * k, 0, .86), .48, .10, SEDAK, zkos=.03)
        self.lat((2.72 * k, 0, .88), (2.60 * k, 0, 1.62), .46, .09, SEDAK, (1, 0, .16), zkos=.03)
        self.trubka([(2.9 * k, 0, PODLAHA), (2.9 * k, 0, .80)], .05, SKORAPKA, 12)
        if s_ridicem:
            self._ridic(2.80 * k, k)

    def _ridic(self, x, k):
        kosile, kalhoty, kuze, vlasy = ((52, 78, 112), .8, 0), ((30, 32, 38), .85, 0), ((198, 150, 122), .55, 0), ((52, 38, 28), .8, 0)
        self.trubka([(x, 0, .92), (x - .02 * k, 0, 1.12), (x - .05 * k, 0, 1.36), (x - .05 * k, 0, 1.47), (x - .045 * k, 0, 1.53)], [.155, .165, .185, .12, .06], kosile, 18)
        self.trubka([(x - .045 * k, 0, 1.50), (x - .03 * k, 0, 1.60)], .055, kuze, 12)
        u = np.linspace(-np.pi / 2, np.pi / 2, 9)
        self.rotacni([(.088 * math.cos(q), .115 * math.sin(q)) for q in u], kuze, (x - .015 * k, 0, 1.69), 18, True)
        self.rotacni([(.096 * math.cos(q), .118 * math.sin(q)) for q in np.linspace(.15, np.pi / 2, 6)], vlasy, (x - .028 * k, 0, 1.695), 18, True)
        for y in (-.21, .21):
            self.trubka([(x - .05 * k, y * .85, 1.43), (x - .02 * k, y * 1.2, 1.30), (x + .10 * k, y * 1.35, 1.13), (x + .36 * k, y * 1.1, 1.06), (x + .46 * k, y, 1.06)], [.06, .058, .05, .042, .036], kosile, 12)
            self.trubka([(x + .46 * k, y, 1.06), (x + .55 * k, y, 1.065)], [.036, .03], kuze, 10)
            self.trubka([(x, y * .5, .96), (x + .42 * k, y * .6, .97), (x + .50 * k, y * .6, .90), (x + .54 * k, y * .6, .46)], [.09, .075, .07, .055], kalhoty, 12)

    # ------------------------------------------------------------ čelo

    def celo_vozu(self, predek):
        k, konec = self.celo, ZACATEK + OBLOUK
        for s in (1, -1):
            for z0, z1, u0, jmeno in ((.70, .80, konec - 1.02, "predni"), (.56, .64, konec - .95, "predni")) if predek else ((.62, .86, konec - .98, "zadni"),):
                self.plat(u0 - .03, u0 + .42, z0 - .03, z1 + .03, s, CERNA, .006)
                self.plat(u0, u0 + .39, z0, z1, s, cast(((238, 240, 238), .1, 0) if predek else ((150, 10, 12), .15, 0), jmeno), .011)
            self.plat(konec - 1.25, konec, .905, .98, s, CERNA, .004)
            zrc = self.bod(ZACATEK + .55, 2.28, s)                # zpětné zrcátko (kamera)
            if predek:
                self.lat(zrc, zrc + np.array([.16 * k, s * .16, .02]), .05, .035, CERNA, zkos=.008)
            stir = [self.bod(konec - .1 if s < 0 else konec - .55, 1.06, s) + [.02 * k, 0, 0], self.bod(konec - .62 if s < 0 else konec - .05, 1.62, s) + [.025 * k, 0, 0]]
            if predek:
                self.trubka(stir, .010, SPODEK, 6)
        x = float(CELO(2.27))                                     # displej za čelním sklem
        self._displej((x - .10) * k, 2.13, 2.33, .62, k)
        x = float(CELO(.36))
        self.lat(((x - .25) * k, 0, .33), ((x + .02) * k, 0, .33), .34, .16, SPODEK, zkos=.03)      # kryt spřáhla

    def _displej(self, x, z0, z1, w, k):
        sklon = (CELO(z1) - CELO(z0)) * k
        rohy = [(x, w * k, z1), (x, -w * k, z1), (x - sklon, -w * k, z0), (x - sklon, w * k, z0)]
        self.displeje.append((rohy, (k, 0, .4)))

    def bocni_displej(self, u, strana):
        y, w = strana * (PULKA(2.3) - .03), .42 * strana
        self.displeje.append(([(u - w, y, 2.36), (u + w, y, 2.36), (u + w, y, 2.20), (u - w, y, 2.20)], (0, strana, 0)))

    def displej(self):
        b = np.concatenate([d[0] for d in self.displeje]).astype(float)
        n = np.concatenate([np.tile(np.array(d[1], float) / np.linalg.norm(d[1]), (4, 1)) for d in self.displeje])
        uv = np.tile([(0.0, 0), (1, 0), (1, 1), (0, 1)], (len(self.displeje), 1))
        t = np.concatenate([np.array([(0, 1, 2), (0, 2, 3)]) + 4 * i for i in range(len(self.displeje))])
        opacne = (np.cross(b[t[:, 1]] - b[t[:, 0]], b[t[:, 2]] - b[t[:, 0]]) * n[t].sum(1)).sum(1) > 0
        t[opacne] = t[opacne][:, ::-1]
        return "displej", b[:, [0, 2, 1]], n[:, [0, 2, 1]], uv, t, np.full((len(b), 3), 255.0)

    # ------------------------------------------------------------ střecha

    def skrine_na_strese(self, kde):
        for a, b, w in kde:
            self.lat((a, 0, VRCH + .21), (b, 0, VRCH + .21), 2 * w, .28, STRECHA, zkos=.05)
            n = max(int((b - a) / .16), 2)
            for x in np.linspace(a + .12, b - .12, n):            # žebra větráku
                self.lat((x, -w * .7, VRCH + .355), (x, w * .7, VRCH + .355), .07, .012, SEDA)

    def sberac(self, x):
        """Polopantograf. V modelu je vytažený do SBERAC, níž ho podle drátu stáhne materiál."""
        p, z0 = "sberac", PATKA_SBERACE
        self.lat((x - .75, 0, VRCH + .22), (x + .55, 0, VRCH + .22), .9, .10, SEDA, zkos=.02)
        for y in (-.42, .42):
            for q in (x - .62, x + .42):
                self.trubka([(q, y, VRCH + .10), (q, y, VRCH + .40)], .045, ((116, 48, 34), .3, 0), 10)
            self.trubka([(x - .66, y, VRCH + .42), (x + .46, y, VRCH + .42)], .028, OCEL, 8)
        self.trubka([(x - .5, -.42, VRCH + .42), (x - .5, .42, VRCH + .42)], .035, OCEL, 8)
        koleno = (x + .74, z0 + (SBERAC - z0) * .47)
        c = cast(OCEL, p)
        self.trubka([(x - .5, 0, z0 - .02), (koleno[0], 0, koleno[1])], [.042, .034], c, 10)
        self.trubka([(x - .28, 0, z0 - .02), (koleno[0] - .08, 0, koleno[1] - .12)], .012, c, 6)
        self.trubka([(koleno[0], -.10, koleno[1]), (koleno[0], .10, koleno[1])], .045, c, 10)
        for y in (-.07, .07):
            self.trubka([(koleno[0], y, koleno[1]), (x - .12, y * 4.5, SBERAC - .11)], [.022, .018], c, 8)
        self.trubka([(x - .12, -.40, SBERAC - .11), (x - .12, .40, SBERAC - .11)], .016, c, 8)
        for q in (x - .27, x + .03):                              # smykadla se zahnutými konci
            self.trubka([(q, -.83, SBERAC - .20), (q, -.70, SBERAC - .07), (q, -.50, SBERAC - .02), (q, .50, SBERAC - .02), (q, .70, SBERAC - .07), (q, .83, SBERAC - .20)], .016, c, 8)
            self.trubka([(q, -.50, SBERAC - .005), (q, .50, SBERAC - .005)], .014, cast(((44, 42, 42), .7, .1), p), 6)
        for y in (-.38, .38):
            self.trubka([(x - .27, y, SBERAC - .03), (x - .12, y, SBERAC - .11), (x + .03, y, SBERAC - .03)], .010, c, 6)


def _sedadla(rady, y=(-.985, -.545), kam=1):
    return [(x, q, kam) for x in rady for q in y]


def clanky():
    c = Clanek(1)                                                 # přední článek s řidičem
    c.skrin(1, [(-3.80, -2.62), (-1.02, .82), (2.30, 3.45)], [(-2.50, -1.14, 2), (.96, 1.86, 1)])
    c.skrin(-1, [(-3.80, -2.45), (-2.33, -.98), (-.86, .49), (.61, 1.96), (2.30, 3.45)], [])
    c.strecha(); c.konec_skrine(-1); c.podvozek(); c.kabina(True); c.celo_vozu(True)                                   # noqa: E702
    c.vnitrek(_sedadla((-3.25, -2.45, -1.65, -.85, -.05, .75, 1.55)) + _sedadla((-.45, .35), (.985,)), [(-2.62, .62), (-1.02, .62), (.88, .62), (1.95, .5), (-2.8, -.32), (-1.2, -.32), (.4, -.32)])
    c.skrine_na_strese([(-3.2, -.9, .80), (-.5, 1.7, .80)])
    c.bocni_displej(-.10, 1)

    s = Clanek(0)
    s.skrin(1, [(-3.80, -2.86), (-1.24, 1.24), (2.86, 3.80)], [(-2.74, -1.38, 2), (1.38, 2.74, 2)])
    s.skrin(-1, [(-3.80, -2.36), (-2.24, -.80), (-.68, .68), (.80, 2.24), (2.36, 3.80)], [])
    s.strecha(); s.konec_skrine(1); s.konec_skrine(-1); s.podvozek(); s.kloub(CLANEK / 2); s.kloub(-CLANEK / 2)          # noqa: E702
    s.vnitrek(_sedadla((-3.2, -2.4, -1.6, -.8)) + _sedadla((.8, 1.6, 2.4, 3.2), kam=-1) + _sedadla((-.75, .0), (.985,)),
              [(-2.86, .62), (-1.26, .62), (1.26, .62), (2.86, .62), (-2.0, -.32), (0, -.32), (2.0, -.32)])
    s.skrine_na_strese([(-3.3, -1.5, .80), (1.7, 3.3, .80)])
    s.sberac(.1)

    z = Clanek(-1)                                                # zadní článek: x v seznamech se počítá od kloubu k zádi
    z.skrin(1, [(-3.80, -2.62), (-1.02, 1.05), (2.30, 3.45)], [(-2.50, -1.14, 2)])
    z.skrin(-1, [(-3.80, -2.45), (-2.33, -.98), (-.86, .49), (.61, 1.96), (2.30, 3.45)], [])
    z.strecha(); z.konec_skrine(1); z.podvozek(); z.kabina(False); z.celo_vozu(False)                                   # noqa: E702
    z.vnitrek(_sedadla((3.2, 2.4, 1.6, .8, 0, -.8, -1.6)) + _sedadla((.45, -.4, -1.25), (.985,)), [(2.62, .62), (1.02, .62), (2.0, -.32), (.4, -.32), (-1.2, -.32)])
    z.skrine_na_strese([(.9, 3.2, .80), (-1.7, .5, .80)])
    z.bocni_displej(.1, 1)
    for m, predek, zadek in ((c, 4.42, -4.0), (s, 4.45, -4.45), (z, 4.0, -4.42)):
        m.kvadr_kolize(((predek + zadek) / 2, 0, 1.66), (predek - zadek, 2.42, 2.86))
    return dict(celo=c, stred=s, zad=z)


def cile():
    """Řádky na displejích: pro každou linku jeden cíl za každý směr, poslední je prázdná jízda."""
    from pipeline import koleje
    radky = []
    for jmeno, l in koleje.nacti()["linky"].items():
        for smer in (0, 1):
            radky.append((jmeno, [z for z in l["zastavky"] if z["smer"] == smer][-1]["jmeno"]))
    return radky


def obrazek_cilu():
    """Svítící nápisy jako na panelu ze světelných bodů."""
    w, h = 256, 40                                                # bodů na řádek
    platno = np.zeros((h * RADKU, w), "uint8")
    for i, (cislo, kam) in enumerate(cile()[:RADKU - 1] + [("", "Zkušební jízda")] * (RADKU - min(len(cile()), RADKU - 1))):
        if i >= RADKU:
            break
        o = Image.new("L", (w, h), 0)
        d = ImageDraw.Draw(o)
        d.text((24, h / 2 + 1), cislo, font=_pismo(40), fill=255, anchor="mm")
        px = 30
        while d.textlength(kam, font=_pismo(px)) > w - 62:
            px -= 1
        d.text((54 + (w - 60) / 2, h / 2 + 1), kam, font=_pismo(px), fill=255, anchor="mm")
        platno[i * h:(i + 1) * h] = np.asarray(o) > 110
    bod = np.array([[0, 1, 1, 0], [1, 1, 1, 1], [1, 1, 1, 1], [0, 1, 1, 0]]) * .9 + .1
    velke = np.kron(platno, np.ones((4, 4))) * np.tile(bod, (h * RADKU, w))
    barva = 10 + velke[..., None] * (np.array([255, 176, 40]) - 10)
    Image.fromarray(barva.astype("uint8")).resize((1024, 1024), Image.LANCZOS).save(VYSTUP / "T_tramvaj_cile.png", optimize=True)


def hlavni():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    VYSTUP.mkdir(parents=True, exist_ok=True)
    modely, popis = {}, {}
    for jmeno, m in clanky().items():
        modely[jmeno] = [m.cast(), m.cast("sklo")] + ([m.displej()] if m.displeje else [])
        b = np.concatenate([c[1] for c in modely[jmeno]])
        popis[jmeno] = dict(od=b.min(0)[[0, 2, 1]].round(3).tolist(), do=b.max(0)[[0, 2, 1]].round(3).tolist(), trojuhelniku=sum(len(c[4]) for c in modely[jmeno]), kolize=m.kolize)
        print(f"  {jmeno}: {popis[jmeno]['trojuhelniku']} trojúhelníků, od {popis[jmeno]['od']} do {popis[jmeno]['do']}")
    glb.zapis(VYSTUP / "tramvaj.glb", modely, {m: (255, 255, 255) for m in ("ulice", "sklo", "displej")})
    (VYSTUP / "tramvaj.json").write_text(json.dumps(dict(jednotky="metry", clanek=CLANEK, casti=CASTI, sberac=[PATKA_SBERACE, SBERAC], radku=RADKU, cile=cile(), modely=popis), ensure_ascii=False, indent=1), encoding="utf-8")
    obrazek_cilu()


if __name__ == "__main__":
    hlavni()
