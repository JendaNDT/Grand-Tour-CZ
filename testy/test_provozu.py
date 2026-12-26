"""Zkouška dopravy a chodců bez Unrealu: pustí provoz/logika.py na skutečné síti ulic a hledá srážky, zácpy a jízdu na červenou.

python testy/test_provozu.py [--slozka vystup/plzen_centrum] [--minut 6] [--aut 45] [--chodcu 60] [--seminko 1]
S --semafory přijde hráč na začátku k jedné z řízených křižovatek (kterou, určí semínko) a zůstane u ní, takže se provoz sejde kolem ní.

Hráč se při tom prochází, chvíli stojí na silnici a chvíli jezdí autem, takže se vyzkouší i zastavování před ním.
S --bourat místo toho pořád naráží do aut, aby se vyzkoušelo, že si s tím provoz poradí.
S --kde X,Y se pohybuje kolem jiného místa mapy (metry od středu), třeba na hranici dvou čtverců. S --projizdka přeletí celou mapu
rychlostí auta, takže se vyzkouší, že se provoz kolem něj přidává a uklízí i na hranicích čtverců.
"""
import argparse
import math
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from provoz import data as data_provozu, jazyk  # noqa: E402
from provoz.jazyk import Vector  # noqa: E402
from provoz.logika import Provoz  # noqa: E402
from provoz.vychozi import hodnoty  # noqa: E402

KROK = 1 / 30
ZA_CAROU = 130.0            # cm od středu auta k místu, kde má u semaforu stát předek; blíž už auto čáru přejelo, správně zastaví ve 230 cm


class Zkouska(Provoz):
    def __init__(self, data, aut, chodcu):
        typy = {j: t.strip("\"'") for j, t in Provoz.__annotations__.items()}
        for jmeno, h in hodnoty(typy, data, aut, chodcu).items():
            if typy[jmeno] == "Vector[]" and isinstance(h, list):          # dlouhé seznamy bodů vektory skládají samy
                h = [Vector(*v) for v in h]
            setattr(self, jmeno, Vector(*h) if typy[jmeno] == "Vector" else list(h) if isinstance(h, list) else h)

    def vidi(self, b):
        return False


def osy_auta(p, a):
    v, z = p.bod_auta(a, p.AS[a] + 130), p.bod_auta(a, p.AS[a] - 130)
    d = v - z
    k = math.hypot(d.x, d.y) or 1
    return (v.x + z.x) / 2, (v.y + z.y) / 2, d.x / k, d.y / k, (v.z + z.z) / 2


def prekryv(a, b, pul=(212.0, 84.0)):
    """Protínají se obrysy dvou aut?"""
    dx, dy = b[0] - a[0], b[1] - a[1]
    if dx * dx + dy * dy > 460 ** 2 or abs(a[4] - b[4]) > 250:
        return False
    for ox, oy in ((a[2], a[3]), (-a[3], a[2]), (b[2], b[3]), (-b[3], b[2])):
        dosah = sum(pul[0] * abs(c[2] * ox + c[3] * oy) + pul[1] * abs(-c[3] * ox + c[2] * oy) for c in (a, b))
        if abs(dx * ox + dy * oy) >= dosah:
            return False
    return True


def bezi(data, minut, aut, chodcu, seminko, hrac=True, podrobne=False, bourat=False, u_semaforu=False, kde=(0, 0), projizdka=False):
    jazyk.generator.seed(seminko)
    p = Zkouska(data, aut, chodcu)
    blizke = [t for t in range(len(p.TN)) if math.hypot(p.TBody[p.TOd[t]].x - kde[0] * 100, p.TBody[p.TOd[t]].y - kde[1] * 100) < 38000]      # hráč chodí po středu mapy
    p.trasa_hrace = blizke[seminko * 37 % len(blizke)]
    start = p.HracPos = p.TBody[p.TOd[p.trasa_hrace]]
    if u_semaforu:
        stred = {}
        for sl in data["Semafory"]:                              # křižovatka jsou sloupky do 75 m od sebe
            stred.setdefault(next((m for m in stred if math.hypot(m[0] - sl["misto"][0], m[1] - sl["misto"][1]) < 7500), tuple(sl["misto"])), 0)
        krizovatka, hrac = Vector(*sorted(stred)[seminko % len(stred)]), False
    p.VuzPos = Vector(start.x, start.y, start.z + 5000)          # hráčovo auto je zatím mimo
    n = Counter()
    rychlost, stani, dvojice, sraz_chodec, uvizla = [], [], {}, {}, {}
    kroku = int(minut * 60 / KROK)
    semafory = Semafory(p, data.get("Stopcary", ()), bourat)
    ujeto = 0.0
    for k in range(kroku):
        cas = k * KROK
        faze = int(cas // 45) % 4                                # venku, stojí na silnici, jede autem, venku
        if u_semaforu and k == 60:                               # až po naplnění ulic, ať lidé musí přijít sami jako ve hře
            p.HracPos = krizovatka
        if bourat:
            _bourej(p, k)
        elif projizdka:
            _projizdka(p, k)
        elif hrac:
            _hrac(p, faze, k)
        pred = p.AStav[:]
        p.krok(KROK)
        semafory.krok(p, cas)
        for a in range(aut):
            ujeto += p.AV[a] * KROK if p.AStav[a] == 1 else 0
            n["nových aut"] += pred[a] == 0 and p.AStav[a] == 1
            n["nabouraných hráčem"] += pred[a] == 1 and p.AStav[a] == 2
        n["odhozený hráč"] += p.HracOdhod.z > 0
        n["troubení"] += p.Houka >= 0
        p.HracOdhod, p.Houka = Vector(), -1
        if k % 5 == 0:
            _hlidej(p, k, dvojice, sraz_chodec, uvizla)
        if k % 30 == 0:
            jede = [a for a in range(aut) if p.AStav[a] == 1]
            rychlost += [p.AV[a] for a in jede]
            stani.append(sum(p.ACeka[a] > 20 for a in jede))
    n["ujeto km"] = round(ujeto / 1e5, 1)
    n["průměrná rychlost km/h"] = round(sum(rychlost) / max(len(rychlost), 1) * 0.036, 1)
    n["aut najednou"] = round(len(rychlost) / max(kroku // 30, 1), 1)
    n["nejvíc aut stojících přes 20 s"] = max(stani)
    if podrobne:
        for nazev, d in (("auto do auta", dvojice), ("auto do chodce", sraz_chodec), ("stojí přes minutu", uvizla)):
            for klic, popis in list(d.items())[:12]:
                print("  ", nazev, klic, popis)
    return dict(n), len(dvojice), len(sraz_chodec), len(uvizla), p, semafory


class Semafory:
    """Hlídá, že nikdo nevyrazí na červenou a že se u semaforů nic nezasekne. Čas stání si měří sám, nezávisle na logice."""

    def __init__(self, p, stopcary=(), bourat=False):
        self.bourat = bourat
        self.nejdelsi = max(p.SCyklus, default=0.0)
        self.auto_za, self.chodec_na = [None] * len(p.AStav), [-1] * len(p.CStav)
        self.stoji, self.ceka = {}, {}                           # auto: (úsek, místo, od kdy); chodec: (přechod, od kdy)
        self.na_cervenou, self.zasekle, self.stavy, self.nestridaji = {}, {}, {}, {}
        self.projelo, self.preslo, self.cekalo = Counter(), Counter(), Counter()
        self.zelena = {}                                         # kdy skupina naposled svítila zeleně
        self.stopcary, self.pred_carou, self.za_carou = dict(stopcary), {}, {}

    def krok(self, p, cas):
        pobliz = self.pobliz(p)
        for g in set(self.stavy) - pobliz:                       # hráč odešel: dál se skupina nepřepíná a příště se počítá znovu
            self._stridani(p, g, self.stavy.pop(g))
        for g in pobliz:
            self.stavy.setdefault(g, Counter())[p.SStav[g]] += 1
        for a in range(len(p.AStav)):
            u = p.AUsek[a]
            if p.AStav[a] != 1:
                self.auto_za[a] = None
                self.stoji.pop(a, None)
                continue
            g, misto = p.USemafor[u], (u, p.UL[u] - p.AS[a] - p.UStop[u] < ZA_CAROU)
            if g >= 0 and misto[1] and self.auto_za[a] == (u, False):
                self.projelo[g] += 1
                if p.SStav[g] not in (3, 4):
                    self.na_cervenou.setdefault(("auto", a, int(cas)), f"v {cas:.0f}. s, pruh {u}, skupina {g}, světlo {p.SStav[g]}, rychlost {p.AV[a]:.0f}")
            self.auto_za[a] = misto
            if p.AV[a] < 2 and not p.ASmi[a] and self.stopcary.get(u, 1e9) - p.AS[a] < 520:      # čeká první u skutečné stopčáry, předek je 2,2 m před středem
                mezera = self.stopcary[u] - p.AS[a] - 220
                (self.pred_carou if mezera >= 0 else self.za_carou)[a, u, int(cas) // 20] = mezera / 100
            s = self.stoji.get(a)
            if s is None or s[0] != u or p.AS[a] - s[1] > 100:
                self.stoji[a] = u, p.AS[a], cas
            elif cas - s[2] > 60 + 1.5 * self.nejdelsi:           # dva celé cykly a k tomu minuta na místě
                self.zasekle.setdefault(("auto", a, int(cas) // 60), f"v {cas:.0f}. s, úsek {u}, {p.AS[a]:.0f} z {p.UL[u]:.0f}, stojí {cas - s[2]:.0f} s")
        for c in range(len(p.CStav)):
            if p.CStav[c] not in (1, 2, 3):
                self.chodec_na[c] = -2                            # nově postavený chodec na přechod nevstoupil
                self.ceka.pop(c, None)
                continue
            t = p.CTrasa[c]
            na = p.TPrechod[p.index_trasy(t, jazyk.floor(p.CS[c] + 0.5))]
            if na >= 0 and self.chodec_na[c] == -1 and p.PSemafor[na] >= 0:
                g = p.PSemafor[na]
                self.preslo[g] += 1
                if p.SStav[g] != 3 and cas - self.zelena.get(g, -9) > 2.5:       # kdo vykročil na zelenou, je na vozovce do dvou vteřin
                    self.na_cervenou.setdefault(("chodec", c, int(cas)), f"v {cas:.0f}. s, přechod {na}, skupina {g}, zelená skončila před {cas - self.zelena.get(g, -9):.1f} s")
            self.chodec_na[c] = na
            pred = p.TPrechod[p.index_trasy(t, jazyk.floor(p.CS[c] + 0.5 + 2.8 * p.CSmer[c]))]
            if pred < 0 or p.PSemafor[pred] < 0 or p.CV[c] > 10 or na >= 0:
                self.ceka.pop(c, None)
            elif self.bourat and self.zatarasen(p, pred):         # hráč naboural auto a další za ním uvázlo na přechodu: přes něj se jít nedá
                self.ceka.pop(c, None)
            else:
                od = self.ceka.setdefault(c, (pred, cas))[1]
                self.cekalo[p.PSemafor[pred]] += abs(cas - od - 1) < KROK / 2
                if cas - od > 1.5 * self.nejdelsi:
                    self.zasekle.setdefault(("chodec", c, int(cas) // 60), f"v {cas:.0f}. s, přechod {pred}, čeká {cas - od:.0f} s")
        for g, stav in enumerate(p.SStav):
            if stav == 3:
                self.zelena[g] = cas

    @staticmethod
    def pobliz(p):
        """Skupiny světel v políčku, kde je hráč, a v těch sousedních: jen tam se světla musí střídat, dál žádný provoz není."""
        ven = []
        for i in range(9):
            m = p.policko(p.HracPos.x + (i % 3 - 1) * p.Mriz, p.HracPos.y + (i // 3 - 1) * p.Mriz)
            if m >= 0:
                ven += p.MSemafor[p.MSemaforOd[m]:p.MSemaforOd[m] + p.MSemaforN[m]]
        return set(ven)

    @staticmethod
    def zatarasen(p, prechod):
        """Stojí na přechodu auto?"""
        for a in range(len(p.AStav)):
            if p.AStav[a] == 1 and p.AV[a] < 5:
                u = p.AUsek[a]
                for k in range(p.UPrechodOd[u], p.UPrechodOd[u] + p.UPrechodN[u]):
                    if p.PrechodC[k] == prechod and -350 < p.PrechodS[k] - p.AS[a] <= 390:
                        return True
        return False

    def chyby(self, p):
        """Co u semaforů nebylo v pořádku, jako seznam vět."""
        ven = [f"auto {a} stojí v {t * 20}. s na stopčáře, pruh {u}, {-d:.1f} m za jejím začátkem" for (a, u, t), d in self.za_carou.items()]
        ven += [f"na červenou {x[0]} {x[1]}: {popis}" for x, popis in self.na_cervenou.items()] + [f"zaseklo se {x[0]} {x[1]}: {popis}" for x, popis in self.zasekle.items()]
        for g, stavy in self.stavy.items():
            self._stridani(p, g, stavy)
        return ven + [f"skupina {g} se nestřídá, ukázala jen {stavy}" for g, stavy in self.nestridaji.items()]

    def _stridani(self, p, g, stavy):
        """Za nepřerušený pobyt delší než cyklus musí skupina ukázat všechna světla."""
        if sum(stavy.values()) * KROK > 1.2 * p.SCyklus[g] and set(stavy) != ({1, 3} if p.SChodci[g] else {1, 2, 3, 4}):
            self.nestridaji[g] = sorted(stavy)


def _hrac(p, faze, k):
    """Hráč: jde po chodníku, stoupne si před auto, sedne do auta a popojíždí, zase jde. Když na silnici není místo, jde po chodníku dál."""
    if faze in (1, 2) and k % 1350 == 0:
        u = max(range(len(p.UOd)), key=lambda u: (not p.USpojka[u] and p.UN[u] > 40) / (1 + jazyk.delka2d(p.bod_useku(u, p.UL[u] / 2) - p.HracPos)))
        p.usek_hrace, p.s_hrace = u, p.UL[u] / 2
        volno = p.UPosledni[u] < 0 or all(abs(p.AS[a] - p.s_hrace) > 1500 for a in range(len(p.AS)) if p.AStav[a] == 1 and p.AUsek[a] == u)
        if not volno:
            p.s_hrace = None
    p.HracRidi = faze == 2 and p.s_hrace is not None
    if faze in (0, 3) or p.s_hrace is None:
        i = int(p.Cas * 1.5) % p.TN[p.trasa_hrace]
        p.HracPos = p.TBody[p.TOd[p.trasa_hrace] + i]
        p.HracVel = Vector(100.0, 0.0, 0.0)
    else:
        u = p.usek_hrace
        b, q = p.bod_useku(u, p.s_hrace), p.bod_useku(u, p.s_hrace - 60)
        if faze == 1:
            p.HracPos, p.HracVel = b, Vector()
        else:
            v = 250.0 if p.s_hrace < p.UL[u] - 900 else 0.0
            p.s_hrace += v * KROK
            p.VuzPos, p.VuzSmer = b, jazyk.smer2d(b - q)
            p.VuzVel, p.HracPos = p.VuzSmer * v, b
    if not p.HracRidi:
        p.VuzPos, p.VuzVel = Vector(p.HracPos.x, p.HracPos.y, p.HracPos.z + 5000), Vector()


def _projizdka(p, k):
    """Hráč letí nad mapou rychlostí 50 km/h od jednoho kraje k druhému a zase zpátky, pokaždé jinudy. Nikomu nepřekáží."""
    if k == 0:
        p.cil = p.HracPos
    if jazyk.delka2d(p.HracPos - p.cil) < 2000:
        s, r = jazyk.generator.random(), jazyk.generator.random()
        p.cil = Vector(p.MrizX + s * p.MrizS * p.Mriz, p.MrizY + r * p.MrizR * p.Mriz, 9000.0)
    v = jazyk.smer2d(p.cil - p.HracPos) * 1390.0
    p.HracPos, p.HracVel = Vector(p.HracPos.x + v.x * KROK, p.HracPos.y + v.y * KROK, 9000.0), v
    p.VuzPos = Vector(p.HracPos.x, p.HracPos.y, 14000.0)


def _bourej(p, k):
    """Každých deset vteřin narazí zezadu do některého auta a jede dál."""
    f = k % 300
    if f == 0:
        jede = [a for a in range(len(p.AStav)) if p.AStav[a] == 1]
        p.cil = min(jede, key=lambda a: abs(jazyk.delka2d(p.APos[a] - p.HracPos) - 6000)) if jede else None
    if p.cil is None:
        return
    p.HracRidi, a = True, p.cil
    if p.AStav[a] == 1:
        w = jazyk.smer2d(p.ASmer[a])
        p.VuzSmer, p.VuzVel = w, w * (p.AV[a] + 900.0)
        p.VuzPos = p.APos[a] - w * max(450.0 + (60 - f) * 30.0, 380.0)
    else:
        p.VuzVel = Vector()
    p.HracPos = p.VuzPos


def zkontroluj_rady(p):
    """Sedí po všech nárazech a odjezdech řady aut a počty povolení?"""
    miri = [0] * len(p.UOd)
    for a in range(len(p.AStav)):
        if p.AStav[a] == 1:
            d = p.ADalsi[a]
            if d >= 0 and p.USpojka[p.AUsek[a]]:
                miri[d] += 1
            if d >= 0 and p.ASmi[a]:
                miri[p.Dalsi[p.UDalsiOd[d]]] += 1
    chyb = sum(x != y for x, y in zip(miri, p.UMiri))
    for u in range(len(p.UOd)):
        rada, a = [], p.UPrvni[u]
        while a >= 0 and len(rada) < 100:
            rada.append(a)
            a = p.AVzadu[a]
        cekam = sorted((a for a in range(len(p.AStav)) if p.AStav[a] == 1 and p.AUsek[a] == u), key=lambda a: -p.AS[a])
        chyb += rada != cekam or p.UPosledni[u] != (cekam[-1] if cekam else -1)
    lidi = [0] * len(p.POd)
    for c in range(len(p.CStav)):
        if p.CStav[c] in (1, 2, 3) and p.CPrechod[c] >= 0:
            lidi[p.CPrechod[c]] += 1
    if p.HracPrechod >= 0:
        lidi[p.HracPrechod] += 1
    return chyb + sum(x != y for x, y in zip(lidi, p.PChodcu))


def _hlidej(p, k, dvojice, sraz_chodec, uvizla):
    jede = [a for a in range(len(p.AStav)) if p.AStav[a] == 1]
    o = {a: osy_auta(p, a) for a in jede}
    for i, a in enumerate(jede):
        for b in jede[i + 1:]:
            if abs(o[a][0] - o[b][0]) < 460 and prekryv(o[a], o[b]):
                dvojice.setdefault((a, b, k // 300), f"v {k * KROK:.0f}. s na [{o[a][0] / 100:.0f}, {o[a][1] / 100:.0f}], úseky {p.AUsek[a]} a {p.AUsek[b]}, rychlosti {p.AV[a]:.0f} a {p.AV[b]:.0f}")
        if p.ACeka[a] > 60:
            uvizla.setdefault((a, k // 1800), f"v {k * KROK:.0f}. s na [{o[a][0] / 100:.0f}, {o[a][1] / 100:.0f}], úsek {p.AUsek[a]} ({p.AS[a]:.0f} z {p.UL[p.AUsek[a]]:.0f}), další {p.ADalsi[a]}, smí {p.ASmi[a]}")
    for c, q in enumerate(p.CPos):
        if p.CStav[c] in (1, 2, 3):
            for a in jede:
                x = o[a]
                dx, dy = q.x - x[0], q.y - x[1]
                if abs(dx * x[2] + dy * x[3]) < 235 and abs(-dx * x[3] + dy * x[2]) < 105 and abs(q.z - x[4]) < 200 and p.AV[a] > 30:
                    sraz_chodec.setdefault((a, c, k // 300), f"v {k * KROK:.0f}. s na [{q.x / 100:.0f}, {q.y / 100:.0f}], chodec stav {p.CStav[c]}, přechod {p.CPrechod[c]}, auto {p.AV[a]:.0f}")


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--slozka", type=Path, default=Path(__file__).resolve().parents[1] / "vystup" / "plzen_centrum", help="kde je provoz.json a provoz.bin")
    a.add_argument("--minut", type=float, default=6)
    a.add_argument("--aut", type=int, default=45)
    a.add_argument("--chodcu", type=int, default=60)
    a.add_argument("--seminko", type=int, default=1)
    a.add_argument("--bez-hrace", action="store_true")
    a.add_argument("--bourat", action="store_true")
    a.add_argument("--semafory", action="store_true")
    a.add_argument("--projizdka", action="store_true")
    a.add_argument("--kde", default="0,0")
    v = a.parse_args()
    cisla, auta, chodci, uvizla, p, semafory = bezi(data_provozu.nacti(v.slozka, Vector), v.minut, v.aut, v.chodcu, v.seminko, not v.bez_hrace, True, v.bourat, v.semafory,
                                                         tuple(float(x) for x in v.kde.split(",")), v.projizdka)
    print(f"Zkouška provozu, {v.minut:g} min:", ", ".join(f"{k} {x}" for k, x in cisla.items()))
    print(f"Srážky aut: {auta}, srážky s chodci: {chodci}, auta stojící přes minutu: {uvizla}")
    rady = zkontroluj_rady(p)
    print("Řady aut a počty na přechodech sedí." if rady == 0 else f"Řady aut nebo počty na přechodech nesedí ({rady}).")
    spatne = semafory.chyby(p)
    print(f"Semafory: skupin {len(p.SStav)}, projelo {sum(semafory.projelo.values())} aut, přešlo {sum(semafory.preslo.values())} chodců, na zelenou jich čekalo {sum(semafory.cekalo.values())}.")
    if semafory.pred_carou:
        d = sorted(semafory.pred_carou.values())
        print(f"U skutečných stopčar zastavilo {len(d)} aut na {len({u for _, u, _ in semafory.pred_carou})} pruzích, předkem {d[0]:.1f} až {d[-1]:.1f} m před čarou, v polovině případů do {d[len(d) // 2]:.1f} m.")
    print("Na červenou nikdo nejel ani nešel a nic se nezaseklo." if not spatne else "Chyby u semaforů:\n  " + "\n  ".join(spatne[:20]))
    ok = auta == 0 and chodci == 0 and rady == 0 and not spatne and (uvizla == 0 or v.bourat) and cisla["ujeto km"] > v.minut
    print("Provoz je v pořádku." if ok else "V provozu je chyba.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
