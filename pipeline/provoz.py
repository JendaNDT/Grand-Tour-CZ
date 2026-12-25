"""Zapíše jízdní pruhy, křižovatky, semafory, přechody a trasy chodců do provoz.json: pole čísel, se kterými pracuje provoz/logika.py.

Ve hře i v souboru jsou centimetry a vteřiny, x = východ, y = jih, z = výška nad počátkem.
"""
import json

import numpy as np


def _cm(b):
    return np.round(np.asarray(b, float) * 100, 1).tolist()


def pole(doprava, chodci):
    u, p = doprava.useky, doprava.prechody
    d = {k: [] for k in ("Body BodV UOd UN UL UKrok USpojka UZdroj UUhel URozchod UDalsiOd UDalsiN UKolizeOd UKolizeN UPrechodOd UPrechodN Dalsi DalsiP "
                         "Kolize KolizeDo KolizePrednost PrechodC PrechodS POd PDo TOd TN TBody TPrechod TStranou Losy USemafor UStop PSemafor SCyklus SZacatek SZelena SChodci").split()}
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
        if not x["spojka"] and x["delka"] > 25:
            d["Losy"] += [i] * int(max(1, round(x["delka"] / 40 * (3 if x["hlavni"] else 0.7 if x["zona"] else 1.6))))
    for x in p:
        for k, konec in (("POd", "od"), ("PDo", "do")):
            d[k].append(_cm([*x[konec], float(doprava.zem.vyska(*x["stred"])[0])]))
        d["PSemafor"].append(x.get("semafor", -1))
    for x in doprava.skupiny:
        for k in ("cyklus", "zacatek", "zelena", "chodci"):
            d["S" + k.capitalize()].append(x[k])
    for body, prechod, stranou in chodci.trasy:
        d["TOd"].append(len(d["TBody"]))
        d["TN"].append(len(body))
        d["TBody"] += _cm(body)
        d["TPrechod"] += [int(i) for i in prechod]
        d["TStranou"] += [round(float(s) * 100) for s in stranou]
    # Pro zkoušku testy/test_provozu.py: [pruh, kde na něm začíná skutečná stopčára]. Kousek za koncem pruhu, auto zastaví před ní.
    d["Stopcary"] = [[i, round(u[i]["delka"] * 100 + (dal - u[i].get("stop", 0.0) - 0.1) * 100)] for _, i, dal in doprava.stopcary()]
    # Kde sloupky stojí: v cm a stupních. Do logiky nepatří, staví je do_unrealu/doprava.py.
    d["Semafory"] = [dict(model=s["model"], misto=_cm([*s["misto"], s["z"] - 0.01]), smer=round(s["smer"], 1), skupina=s["skupina"]) for s in doprava.vybaveni.semafory]
    return d


def _oblibenost(cil, spojka):
    """Kam řidiči odbočují častěji: hlavní silnice a rovně."""
    return (3.0 if cil["hlavni"] else 0.5 if cil["zona"] else 1.4) * (1.6 if abs(spojka.get("uhel") or 0) < 35 else 1.0)


def uloz(slozka, doprava, chodci):
    d = pole(doprava, chodci)
    (slozka / "provoz.json").write_text(json.dumps(d, separators=(",", ":")), encoding="utf-8")
    return dict(useku=len(d["UOd"]), bodu=len(d["Body"]), kolizi=len(d["Kolize"]), prechodu=len(d["POd"]), tras=len(d["TOd"]), bodu_tras=len(d["TBody"]), semaforu=len(d["Semafory"]))