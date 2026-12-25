"""Památky vymodelované ručně (složka pamatky/) místo hrubých tvarů z modelu města: vyrobí je, vyřadí z domů to, co nahrazují, a zkontroluje, jak sedí."""
import json
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import LineString, Polygon
from shapely.ops import polygonize, unary_union

from pamatky import katedrala, katedrala_vnitrek, katedrala_vybaveni, povrchy  # noqa: F401

from . import glb, teren as T

STAVBY = {"katedrala": katedrala}


def _obrazky():
    """Obrázky povrchů se kreslí asi půl minuty, proto jen když chybí nebo se změnil skript."""
    zdroje = [Path(m.__file__) for m in (povrchy, povrchy.P)]
    hotove = [povrchy.VYSTUP / f"T_pam_{p}_{d}.png" for p in povrchy.METRU for d in ("Barva", "Normala", "Vlastnosti")] + [povrchy.VYSTUP / "povrchy.json"]
    if any(not c.exists() for c in hotove) or min(c.stat().st_mtime for c in hotove) < max(z.stat().st_mtime for z in zdroje):
        povrchy.hlavni()


class Pamatka:
    """Jedna stavba: soubory, místo na mapě a hrubý tvar, do kterého se naráží."""

    def __init__(self, pilot, nazev, popis, nahrazene):
        self.pilot, self.nazev, self.popis, self.kde, self.nahrazene = pilot, nazev, popis, popis["kde"], nahrazene
        self.slozka = STAVBY[nazev].VYSTUP
        u = np.radians(self.kde["otoceni"])
        self.r = np.array([[np.cos(u), -np.sin(u)], [np.sin(u), np.cos(u)]])
        self.nula = self.kde["z0"] - pilot.vyska_pocatku_m            # výška nuly modelu nad počátkem mapy
        self.uvnitr = popis.get("vnitrek")                            # stavba, do které se dá vejít
        self.soubory = [nazev + pripona + ".glb" for pripona in ("", *(("_okna", "_vnitrek", "_vybaveni") if self.uvnitr else ()), "_kolize")]
        self.modely = {n: v for s in self.soubory for n, v in glb.precti(self.slozka / s).items()}
        # vlastní stavba zvenku, bez skla oken, vnitřku, vybavení a křídel dveří
        self.venek = [n for n in self.modely if not n.endswith("_kolize") and not any(k in n for k in ("rucicka", "_okno_", "_vn_", "_ks_", "_dvere_"))]

    def na_mapu(self, x, y):
        """Místní souřadnice (východ po ose, sever) → mapa (X východ, Y jih)."""
        e, n = self.r @ np.vstack([x, y]) + [[self.kde["vychod"]], [self.kde["sever"]]]
        return e, -n

    def _cast_na_mape(self, jmeno):
        b, t = self.modely[jmeno]
        x, z = self.na_mapu(b[:, 0], -b[:, 2])
        return np.column_stack([x, b[:, 1] + self.nula, z]), t

    def kolize_na_mape(self):
        """Hrubý tvar v souřadnicích mapy jako glTF, stejně jako ostatní modely."""
        return {self.nazev: self._cast_na_mape(self.nazev + "_kolize")}

    def _rez(self, jmeno, vyska):
        """Plocha, kde je v dané výšce hmota (místní x, y). Místnosti uvnitř zdí do ní nepatří."""
        b, t = self.modely[jmeno]
        usecky = []
        for troj in b[t][:, :, [0, 2, 1]] * [1, -1, 1]:
            body = [p + (q - p) * (vyska - p[2]) / (q[2] - p[2]) for p, q in zip(troj, np.roll(troj, -1, 0)) if (p[2] < vyska) != (q[2] < vyska)]
            if len(body) == 2 and np.any(np.round(body[0][:2], 4) != np.round(body[1][:2], 4)):
                n = np.cross(troj[1] - troj[0], troj[2] - troj[0])
                p, q = (np.round(x[:2], 4) for x in body)
                usecky.append((p, q) if (q - p) @ [-n[1], n[0]] > 0 else (q, p))          # ven ze zdi je vpravo od směru úsečky
        u = np.array(usecky)
        plochy = [p for p in polygonize(unary_union([LineString(x) for x in u])) if p.area > 1e-4]
        # kolikrát zdi místo obejdou: v místnosti se směry obvodu a díry vyruší
        c = np.array([p.representative_point().coords[0] for p in plochy])
        y0, y1, dx = u[:, 0, 1], u[:, 1, 1], u[:, 1, 0] - u[:, 0, 0]
        pres = (y0 <= c[:, 1:]) != (y1 <= c[:, 1:])
        with np.errstate(divide="ignore", invalid="ignore"):
            vpravo = u[:, 0, 0] + (c[:, 1:] - y0) / (y1 - y0) * dx > c[:, :1]
        obeh = (np.where(y1 > y0, 1, -1) * (pres & vpravo)).sum(1)
        return unary_union([p for p, o in zip(plochy, obeh) if o > 0])

    def _kusy_ve_vysce(self, vyska):
        """Obrysy kusů vybavení, které v dané výšce překážejí (místní x, y)."""
        for n, x, y, z, u in self.uvnitr["kusy"]:
            c, s = np.cos(np.radians(u)), np.sin(np.radians(u))
            for x0, y0, x1, y1, v in self.uvnitr["obrysy"].get(n, ()):
                if z < vyska < z + v:
                    yield Polygon([(x + c * a - s * b, y + s * a + c * b) for a, b in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))])

    def _v_sobe(self):
        """O kolik cm nejvíc zasahuje kus vybavení do jiného kusu, do zdi, sloupu nebo schodu."""
        presah = lambda a, b: 2 * a.intersection(b).area / max(a.intersection(b).length, .01) * 100          # noqa: E731  úzký pruh: obsah / délka
        kusy, rezy, nejvic = [], {}, 0
        for i, (n, x, y, z, u) in enumerate(self.uvnitr["kusy"]):
            c, s = np.cos(np.radians(u)), np.sin(np.radians(u))
            for x0, y0, x1, y1, v in self.uvnitr["obrysy"].get(n, ()):
                kusy.append((i, z, z + v, Polygon([(x + c * a - s * b, y + s * a + c * b) for a, b in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))])))
                for vys in () if n in self.uvnitr["upevnene"] else (round(z + .06, 2), round(z + .3, 2), round(z + .9, 2)):
                    if vys < z + v:
                        if vys not in rezy:
                            rezy[vys] = self._rez(self.nazev + "_kolize", vys)
                        nejvic = max(nejvic, presah(kusy[-1][3], rezy[vys]))
        for i, (a, od, do, obrys) in enumerate(kusy):
            for b, od2, do2, druhy in kusy[i + 1:]:
                if a != b and min(do, do2) - max(od, od2) > .01:
                    nejvic = max(nejvic, presah(obrys, druhy))
        return nejvic

    def pro_unreal(self):
        """Údaje pro import: centimetry Unrealu (X = východ, Y = jih, Z = nahoru), otočení po směru hodin při pohledu shora."""
        cm = lambda b: (np.asarray(b, float)[:, [0, 2, 1]] * 100)          # noqa: E731
        misto = lambda x, y, z: [round(float(v) * 100, 1) for v in (*(k[0] for k in self.na_mapu([x], [y])), z + self.nula)]        # noqa: E731
        yaw = -self.kde["otoceni"]
        uvnitr = self.uvnitr or dict(kusy=[], dvere=[], svetla=[], mista=[], podlozi=[], obrysy={}, okna=[])
        kvadr = lambda x0, y0, x1, y1, z0, z1: dict(stred=misto((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2), polomer=[round(v * 50, 1) for v in (x1 - x0, y1 - y0, z1 - z0)])          # noqa: E731
        return dict(nazev=self.nazev, soubory=self.soubory, misto=misto(0, 0, 0), otoceni=yaw,
                    modely={n: dict(min=cm(b).min(0).round(2).tolist(), max=cm(b).max(0).round(2).tolist()) for n, (b, _) in self.modely.items()},
                    hodiny=[dict(misto=misto(x, y, z), otoceni=round(yaw - u, 2)) for x, y, z, u in self.popis["hodiny"]],
                    kusy=[[f"{self.nazev}_{n}", *misto(x, y, z), round(yaw - u, 2)] for n, x, y, z, u in uvnitr["kusy"]],
                    obrysy={f"{self.nazev}_{n}": [dict(tvar="kvadr", stred=[(x0 + x1) / 2, -(y0 + y1) / 2, v / 2], rozmer=[x1 - x0, y1 - y0, v]) for x0, y0, x1, y1, v in k] for n, k in uvnitr["obrysy"].items()},
                    okna=[dict(model=n, drzi=drzi, strepu=celkem, podil=podil) for n, drzi, celkem, podil in uvnitr["okna"]],
                    dvere=[dict(model=f"{self.nazev}_{n}", misto=misto(x, y, z), otevrit=-95 * smer) for n, x, y, z, smer in uvnitr["dvere"]],
                    svetla=[[druh, *misto(x, y, z)] for druh, x, y, z in uvnitr["svetla"]], uvnitr=[kvadr(*q) for q in uvnitr["mista"]], podlozi=[kvadr(*q) for q in uvnitr["podlozi"]])

    def zkontroluj(self, zem):
        """[(název, hodnota, jednotka, mez, vysvětlení)]"""
        from .do_unrealu import nejvyssi_plocha
        def shora(modely):
            return np.array([nejvyssi_plocha(modely, *q) for q in zip(x, z)], float) + self.pilot.vyska_pocatku_m        # None = mimo stavbu

        meze = np.array([[b[:, 0].min(), -b[:, 2].max(), b[:, 0].max(), -b[:, 2].min()] for b in (self.modely[n][0] for n in self.venek)])
        x, z = self.na_mapu(*(v.ravel() for v in np.meshgrid(*(np.arange(meze[:, i].min(), meze[:, i + 2].max(), 1.5) for i in (0, 1)))))
        mesto = {}
        for i, o in enumerate(self.nahrazene):
            e, n = self.pilot.mistni(o.body[:, 0], o.body[:, 1])
            mesto[i] = np.column_stack([e, o.body[:, 2] - self.pilot.vyska_pocatku_m, n]), np.concatenate([k[2] for k in o.kusy])
        tvar = self.kolize_na_mape()
        stavba = shora({n: self._cast_na_mape(n) for n in self.venek})
        puvodni, narazi = shora(mesto), shora(tvar)
        data, t = T.nacti_povrch_cely(self.pilot)
        povrch = T._vzorkuj(data, t, *self.pilot.z_mistnich(x, z), 0)
        strecha = np.isfinite(stavba) & np.isfinite(puvodni) & np.isfinite(narazi) & (povrch > self.kde["z0"] + 8)          # jen kde i letecké měření vidělo střechu
        b = tvar[self.nazev][0]
        dole = b[b[:, 1] < b[:, 1].min() + .01]
        px, py, pz = np.array(self.popis["prahy"], float).T
        videt = np.concatenate([self.modely[n][0][:, [0, 2, 1]] for n in self.venek]) * [1, -1, 1]
        trci = 0
        for od in (zem.vyska(*self.na_mapu(px, py)) - self.nula).min() + np.array([.4, .85, 1.3]):          # od kolen po hlavu
            hmota = self._rez(self.nazev + "_kolize", od)
            pas = videt[(videt[:, 2] > od + .01) & (videt[:, 2] < od + .45), :2]
            trci = max(trci, shapely.distance(hmota, shapely.points(pas)).max(initial=0))
        prahy = np.abs(pz + self.nula - zem.vyska(*self.na_mapu(px, py)))
        jmeno = self.popis["jmeno"]
        kontroly = [(f"Střechy proti modelu města: {jmeno}", np.median(np.abs(stavba - puvodni)[strecha]), "m", .5, f"Typická odchylka od hrubého modelu, který památka nahradila, porovnáno {int(strecha.sum())} míst."),
                (f"Výškový rozdíl střech: {jmeno}", np.median((stavba - povrch)[strecha]), "m", .5, "Typický rozdíl výšky střech proti povrchu ČÚZK."),
                (f"Tvar na narážení: {jmeno}", np.median(np.abs(narazi - stavba)[strecha]), "m", .3, "Typická odchylka neviditelného tvaru, do kterého se naráží, od viditelných střech."),
                (f"Zdi, do kterých nejde narazit: {jmeno}", trci * 100, "cm", 30, "O kolik nejvíc trčí viditelná stavba ve výšce postavy z tvaru, do kterého se naráží."),
                (f"Prahy dveří: {jmeno}", prahy.max() * 100, "cm", 15, f"Největší rozdíl mezi prahem a dlažbou před ním, dveří {len(prahy)}."),
                (f"Zdi nad zemí: {jmeno}", max(0, (dole[:, 1] - zem.vyska(dole[:, 0], dole[:, 2])).max()) * 100, "cm", 0, "O kolik kouká spodek zdí nad zem. Musí být všude pod ní.")]
        return kontroly + (self._zkontroluj_vnitrek(zem) if self.uvnitr else [])

    def _zkontroluj_vnitrek(self, zem):
        """Totéž zevnitř: na co je vidět, do toho se naráží, všude se dá dojít a z podlahy nikde nekouká zem."""
        podlaha, jmeno = self.uvnitr["podlaha"], self.popis["jmeno"]
        videt = [self.modely[n][0][:, [0, 2, 1]] * [1, -1, 1] for n in self.modely if "_vn_" in n]
        for n, x, y, z, u in self.uvnitr["kusy"]:
            c, s = np.cos(np.radians(u)), np.sin(np.radians(u))
            videt.append(self.modely[f"{self.nazev}_{n}"][0][:, [0, 2, 1]] * [1, -1, 1] @ np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]]) + [x, y, z])
        videt = np.concatenate(videt)
        trci, volno = 0, None
        for od in (.5, .9, 1.4):                                          # schody a stupně pod 45 cm se dají vyjít
            hmota = unary_union([self._rez(self.nazev + "_kolize", podlaha + od), *self._kusy_ve_vysce(podlaha + od)])
            pas = videt[(videt[:, 2] > podlaha + od + .01) & (videt[:, 2] < podlaha + od + .4), :2]
            trci = max(trci, shapely.distance(hmota, shapely.points(pas)).max(initial=0))
            volno = hmota if volno is None else volno.union(hmota)
        kudy = shapely.box(*(np.array(volno.bounds) + [-6, -6, 6, 6])).difference(volno.buffer(.36))          # postava je široká 70 cm
        cast = lambda p: next((i for i, q in enumerate(getattr(kudy, "geoms", [kudy])) if q.contains(shapely.Point(p))), None)          # noqa: E731
        kde = [cast(p) for p in self.uvnitr["projit"]]
        nejde = sum(k is None or k != kde[0] for k in kde)
        trojice = lambda jmena: np.concatenate([self.modely[n][0][self.modely[n][1].reshape(-1, 3)] for n in jmena])[..., [0, 2, 1]] * [1, -1, 1]          # noqa: E731
        zdi, hruby = trojice([n for n in self.modely if n in self.venek or "_vn_" in n]), trojice([self.nazev + "_kolize"])
        zakryto = sum(_protne(zdi, [xa, ya, podlaha + 1.7], [xb, yb, podlaha + 1.7]) for xa, ya, xb, yb in self.uvnitr["pruhledy"])
        zadelana = sum(_protne(hruby, q[:3], q[3:]) for q in self.uvnitr["lety"])
        kouka = 0
        for (x0, y0, x1, y1, *_), vyska in zip(self.uvnitr["mista"], self.uvnitr["podlahy"]):
            x, y = (v.ravel() for v in np.meshgrid(np.arange(x0, x1, .8), np.arange(y0, y1, .8)))
            kouka = max(kouka, (zem.vyska(*self.na_mapu(x, y)) - self.nula - vyska).max())
        return [(f"Vnitřek, do kterého nejde narazit: {jmeno}", trci * 100, "cm", 30, "O kolik nejvíc trčí zdi, sloupy a vybavení uvnitř z tvaru, do kterého se naráží."),
                (f"Místa uvnitř, kam se nedá dojít: {jmeno}", nejde, "", 0, f"Zkouší se cesta široká 70 cm mezi {len(kde)} místy, od všech vchodů až do presbytáře a kaple."),
                (f"Průchody zakryté zdí: {jmeno}", zakryto, "", 0, f"V kolika z {len(self.uvnitr['pruhledy'])} průchodů stojí mezi místnostmi zeď, kterou je vidět, i když se jí dá projít."),
                (f"Okna, kterými nic neproletí: {jmeno}", zadelana, "", 0, f"V kolika z {len(self.uvnitr['lety'])} oken stojí uprostřed tabulky skla hrubý tvar, do kterého se naráží. Kámen by se odrazil a sklo nerozbil."),
                (f"Vybavení, které stojí v sobě: {jmeno}", round(self._v_sobe(), 2), "cm", 0, "O kolik nejvíc zasahuje kus vybavení do jiného kusu, zdi nebo sloupu. Fyzika by je po prvním nárazu bez konce odtlačovala."),
                (f"Zem koukající z podlahy: {jmeno}", max(0, kouka) * 100, "cm", 0, "O kolik je terén uvnitř stavby nad podlahou.")]


def _protne(plochy, a, b):
    """Jestli mezi dvěma místy stojí nějaká plocha. Líc zdi je vidět jen z jedné strany, proto se hledá jakákoli."""
    a, smer = np.asarray(a, float), np.subtract(b, a)
    e1, e2, od = plochy[:, 1] - plochy[:, 0], plochy[:, 2] - plochy[:, 0], a - plochy[:, 0]
    h, q = np.cross(smer, e2), np.cross(od, e1)
    det = (e1 * h).sum(1)
    det = np.where(np.abs(det) < 1e-9, np.nan, det)
    b1, b2, t = (od * h).sum(1) / det, q @ smer / det, (e2 * q).sum(1) / det
    return bool(((b1 >= 0) & (b2 >= 0) & (b1 + b2 <= 1) & (t > 0) & (t < 1)).any())


def postav(pilot, stavby):
    """Vyrobí památky, které na mapě jsou. Vrátí (domy bez těch, které památky nahradily, [Pamatka])."""
    zbyle, hotove = stavby, []
    for nazev, stavba in STAVBY.items():
        nahrazene = [s[0] for s in zbyle if str(s[0].id).endswith(stavba.KDE["objekt"])]
        if not nahrazene:
            continue                    # na jiném čtverci mapy
        _obrazky()
        stavba.hlavni()
        popis = json.loads((stavba.VYSTUP / (nazev + ".json")).read_text(encoding="utf-8"))
        zbyle = [s for s in zbyle if not any(s[0] is o for o in nahrazene)]
        hotove.append(Pamatka(pilot, nazev, popis, nahrazene))
    return zbyle, hotove