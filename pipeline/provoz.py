"""Zapíše jízdní pruhy, křižovatky, semafory, přechody, trasy chodců a tramvajové tratě do provoz.json a provoz.bin: pole čísel, se kterými pracuje provoz/logika.py.

Ve hře i v souboru jsou centimetry a vteřiny, x = východ, y = jih, z = výška nad počátkem.
"""
import numpy as np
import shapely

from provoz import data

from . import nastaveni as N

OSTRUVEK_BODU = 12           # tolik bodů trasy (po metru) nejvýš vede mezi dvěma půlkami jednoho přechodu
POLICKO = 25200              # cm: čtvrtina čtverce. Auta a lidé jsou do 260 m od hráče, stačí proto prohledat pár políček kolem něj

def _cm(b):
    return np.round(np.asarray(b, float) * 100, 1).tolist()


def pole(doprava, trasy, trate):
    u, p = doprava.useky, doprava.prechody
    d = {k: [] for k in ("Body BodV UOd UN UL UKrok USpojka UZdroj UUhel URozchod UDalsiOd UDalsiN UKolizeOd UKolizeN UPrechodOd UPrechodN Dalsi DalsiP PrechodDal "
                         "Kolize KolizeDo KolizePrednost PrechodC PrechodS POd PDo TOd TN TBody TPrechod TStranou USemafor UStop PSemafor SCyklus SZacatek SZelena SChodci").split()}
    losy = []                                                       # (pruh, od, do, místo): část pruhu, kde se smí objevit nové auto
    for i, x in enumerate(u):
        d["UOd"].append(len(d["Body"]))
        d["UN"].append(len(x["body"]))
        d["Body"] += _cm(x["body"])
        d["BodV"] += [round(float(v) * 100) for v in x["rychlost"]]
        d["UL"].append(round(x["delka"] * 100, 2))
        d["UKrok"].append(round(x["delka"] * 100 / (len(x["body"]) - 1), 4))
        d["USpojka"].append(bool(x["spojka"]))
        d["UZdroj"].append(int(x["zdroj"]) if x["spojka"] else -1)
        d["UUhel"].append(round(float(x.get("uhel") or 0), 1))
        d["URozchod"].append(round(x.get("rozchod", 0) * 100))
        d["USemafor"].append(x.get("semafor", -1))
        d["UStop"].append(round(x.get("stop", 0) * 100))
        vahy = np.array([_oblibenost(u[u[j]["dalsi"][0]] if u[j]["spojka"] else u[j], u[j]) for j in x["dalsi"]])
        for nazev, seznam in (("Dalsi", [int(j) for j in x["dalsi"]]), ("Kolize", [int(k[0]) for k in x["kolize"]]), ("Prechod", x["prechody"])):
            d[f"U{nazev}Od"].append(len(d["PrechodC" if nazev == "Prechod" else nazev]))
            d[f"U{nazev}N"].append(len(seznam))
            if nazev != "Prechod":
                d[nazev] += seznam
        d["DalsiP"] += np.round(np.cumsum(vahy) / vahy.sum(), 4).tolist() if len(vahy) else []
        d["KolizeDo"] += [round(float(k[2]) * 100, 1) for k in x["kolize"]]
        d["KolizePrednost"] += [bool(k[3]) for k in x["kolize"]]
        d["PrechodC"] += [int(k[0]) for k in x["prechody"]]
        d["PrechodS"] += [round(float(k[1]) * 100, 1) for k in x["prechody"]]
        d["PrechodDal"] += [round(390.0 + x["pred_prechodem"].get(k[0], 0.0) * 100, 1) for k in x["prechody"]]
        if not x["spojka"] and x["delka"] > 25:
            kolik, delka = int(max(1, round(x["delka"] / 40 * (3 if x["hlavni"] else 0.7 if x["zona"] else 1.6)))), x["delka"] * 100
            meze = np.clip(np.linspace(0, delka, kolik + 1), 300, max(delka - 1500, 400))
            stredy = np.column_stack([np.interp((meze[:-1] + meze[1:]) / 2, np.linspace(0, delka, len(x["body"])), x["body"][:, k] * 100) for k in (0, 1)])
            losy += [(i, round(float(od)), round(float(do)), b) for od, do, b in zip(meze[:-1], meze[1:], stredy) if do > od]
    for x in p:
        for k, konec in (("POd", "od"), ("PDo", "do")):
            d[k].append(_cm([*x[konec], float(doprava.mapa.vyska(*x["stred"])[0])]))
        d["PSemafor"].append(x.get("semafor", -1))
    for x in doprava.skupiny:
        for k in ("cyklus", "zacatek", "zelena", "chodci"):
            d["S" + k.capitalize()].append(x[k])
    for body, prechod, stranou in trasy:
        d["TOd"].append(len(d["TBody"]))
        d["TN"].append(len(body))
        d["TBody"] += _cm(body)
        d["TPrechod"] += _bez_ostruvku([int(i) for i in prechod], d["PSemafor"])
        d["TStranou"] += [round(float(s) * 100) for s in stranou]
    _do_policek(d, losy, p, doprava)
    # Pro zkoušku testy/test_provozu.py: [pruh, kde na něm začíná skutečná stopčára]. Kousek za koncem pruhu, auto zastaví před ní.
    # Čáry, které auto přejíždí až za svým místem na zastavení, posuzuje Doprava._spatne_stopcary, tady by měřily jiný pruh.
    d["Stopcary"] = [[i, round(u[i]["delka"] * 100 + (dal - u[i].get("stop", 0.0) - 0.1) * 100)] for _, i, dal in doprava.stopcary() if dal > 0]
    # Kde sloupky stojí: v cm a stupních. Do logiky nepatří, staví je do_unrealu/doprava.py.
    d |= trate.pole()
    d["Semafory"] = [dict(model=s["model"], misto=_cm([*s["misto"], s["z"] - 0.01]), smer=round(s["smer"], 1), skupina=s["skupina"]) for s in doprava.mapa.semafory]
    return d


def _bez_ostruvku(prechod, skupiny):
    """Mezi dvěma půlkami přechodu se stejnými světly se nečeká: i ostrůvek mezi nimi patří k přechodu."""
    n, ven = len(prechod), list(prechod)
    for i in range(n):
        a = prechod[i]
        if a < 0 or skupiny[a] < 0 or prechod[(i + 1) % n] >= 0:
            continue
        for dal in range(2, OSTRUVEK_BODU + 2):
            b = prechod[(i + dal) % n]
            if b >= 0:
                if b != a and skupiny[b] == skupiny[a]:
                    for q in range(1, dal):
                        ven[(i + q) % n] = a
                break
    return ven


def _do_policek(d, losy, prechody, doprava):
    """Seřadí místa pro nová auta a lidi, přechody a semafory po políčkách mřížky, aby je hra kolem hráče našla hned."""
    kde = np.array(N.ctverce())
    pul, c = N.CTVEREC_M * 50, N.CTVEREC_M * 100
    d["Mriz"], d["MrizX"], d["MrizY"] = float(POLICKO), float(kde[:, 0].min() * c - pul), float(-kde[:, 1].max() * c - pul)
    d["MrizS"], d["MrizR"] = (int((kde[:, i].max() - kde[:, i].min() + 1) * c // POLICKO) for i in (0, 1))

    def rozdel(jmeno, mista, co, seznamy, okoli=0.0):
        """`co`: řádky k místům. `okoli`: řádek dostanou i políčka, od kterých je místo jen tak daleko."""
        s, r = (np.floor((np.asarray(mista, float).reshape(-1, 2)[:, i] - o) / POLICKO).astype(int) for i, o in ((0, d["MrizX"]), (1, d["MrizY"])))
        dvojice = [(int(b) * d["MrizS"] + int(a), n) for n, (a, b) in enumerate(zip(s, r)) if 0 <= a < d["MrizS"] and 0 <= b < d["MrizR"]]
        if okoli:
            policka = shapely.STRtree([shapely.box(d["MrizX"] + a * POLICKO, d["MrizY"] + b * POLICKO, d["MrizX"] + (a + 1) * POLICKO, d["MrizY"] + (b + 1) * POLICKO)
                                       for b in range(d["MrizR"]) for a in range(d["MrizS"])])
            n, m = policka.query(shapely.points(np.asarray(mista, float).reshape(-1, 2)), predicate="dwithin", distance=okoli)
            dvojice = list(zip(m.tolist(), n.tolist()))
        dvojice.sort()
        pocet = np.bincount([m for m, _ in dvojice], minlength=d["MrizS"] * d["MrizR"]) if dvojice else np.zeros(d["MrizS"] * d["MrizR"], int)
        d[f"M{jmeno}Od"], d[f"M{jmeno}N"] = (np.cumsum(pocet) - pocet).tolist(), pocet.tolist()
        for k, seznam in enumerate(seznamy):
            d[seznam] = [co[n][k] for _, n in dvojice]
        return int(pocet.max())

    d["MLosyNej"] = rozdel("Losy", [x[3] for x in losy], losy, ("Losy", "LosyMin", "LosyMax"))
    lide = [(o, t) for t, (od, n) in enumerate(zip(d["TOd"], d["TN"])) for o in range(od, od + n, 2) if d["TPrechod"][o] < 0]
    d["MLideNej"] = rozdel("Lide", [d["TBody"][o][:2] for o, _ in lide], lide, ("Mista", "MistaT"))
    rozdel("Prechod", [x["stred"] * 100 for x in prechody], [(i,) for i in range(len(prechody))], ("MPrechod",), 2000.0)
    stredy = {}
    for k in doprava.krizovatky:
        for g in {u["semafor"] for u in (doprava.useky[i] for i in k["pruhy"])} | {prechody[n]["semafor"] for n in k["prechody"]}:
            stredy[g] = k["stred"] * 100
    rozdel("Semafor", [stredy[g] for g in sorted(stredy)], [(g,) for g in sorted(stredy)], ("MSemafor",))


def _oblibenost(cil, spojka):
    """Kam řidiči odbočují častěji: hlavní silnice a rovně."""
    return (3.0 if cil["hlavni"] else 0.5 if cil["zona"] else 1.4) * (1.6 if abs(spojka.get("uhel") or 0) < 35 else 1.0)


def uloz(slozka, doprava, trasy, trate):
    d = pole(doprava, trasy, trate)
    data.uloz(slozka, d)
    return dict(useku=len(d["UOd"]), bodu=len(d["Body"]), kolizi=len(d["Kolize"]), prechodu=len(d["POd"]), tras=len(d["TOd"]), bodu_tras=len(d["TBody"]), semaforu=len(d["Semafory"]))