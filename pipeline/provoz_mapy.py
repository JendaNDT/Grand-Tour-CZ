"""Provoz a chodci na celé mapě: jízdní pruhy, semafory a trasy chodců přes všechny čtverce, provoz.json a jejich kontroly."""
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from . import chodci, doprava, kroky, nastaveni as N, provoz, skladani, svy, tramvaje
from .cela_mapa import Mapa

NAJEDNOU = 5                 # kolik čtverců se počítá zároveň


def _rozumne(prechody, nove):
    """Doplněná místa pro přecházení ze všech čtverců bez těch, která na hranici vyšla dvakrát vedle sebe."""
    ven, stredy = [], [p["stred"] for p in prechody]
    for k, seznam in nove.items():
        cizi = np.array(stredy).reshape(-1, 2)                    # ve vlastním čtverci už si vzdálenosti pohlídal
        for p in seznam:
            if not len(cizi) or np.hypot(*(cizi - p["stred"]).T).min() >= 24:
                ven.append(p)
                stredy.append(p["stred"])
    return ven


def spocitej(vypis=print):
    """(doprava, trasy, tramvajové tratě, kontroly, počty)"""
    t = time.time()
    with ProcessPoolExecutor(NAJEDNOU) as stroje:
        list(stroje.map(kroky.ctverec_provozu, N.ctverce()))
    vypis(f"    čtverce připravené: {time.time() - t:.0f} s")
    mapa = Mapa()
    vypis(f"    čtverce načtené: {time.time() - t:.0f} s")
    jizda = doprava.Doprava(mapa)
    mapa.postav_semafory(jizda)                                   # sloupky musí stát dřív, než se hledají trasy chodců
    vypis(f"    jízdní pruhy a semafory: {time.time() - t:.0f} s")
    klice = list(mapa.ctverce)
    for k in klice:
        c, ulice, vyrez = mapa.vyrez(k, jizda)
        skladani._uloz(c.pilot.mezi / "provoz.pkl", dict(ulice=ulice, doprava=vyrez))
    with ProcessPoolExecutor(NAJEDNOU) as stroje:
        nove = dict(zip(klice, stroje.map(kroky.chodci_prechody, klice)))
        jizda.prechody += _rozumne(jizda.prechody, nove)
        jizda._prechody_na_pruzich()
        trate = tramvaje.Tramvaje(mapa, jizda)                    # až teď: tramvaj potřebuje vědět o všech přechodech
        vypis(f"    místa pro přecházení: {time.time() - t:.0f} s")
        vysledky = list(stroje.map(kroky.chodci_okruhy, klice, [mapa.vyrez(k, jizda)[2].prechody for k in klice]))
    trasy = [x for v in vysledky for x in v["trasy"]]
    kontroly = jizda.zkontroluj() + trate.zkontroluj() + svy.zkontroluj(mapa.ctverce)
    kontroly.append(("Směry bez semaforu", len(mapa.bez_semaforu), "směrů", 0, "Příjezdů a konců přechodů u řízených křižovatek, ke kterým se nenašlo místo pro světla. " + str(mapa.bez_semaforu or "")))
    podle_jmena = {}
    for v in vysledky:
        for x in v["kontroly"]:
            podle_jmena.setdefault(x[0], []).append(x)
    kontroly += [(jmeno, (sum if x[0][2] == "kusů" else max)(q[1] for q in x), *x[0][2:]) for jmeno, x in podle_jmena.items()]
    pocty = jizda.pocty() | trate.pocty() | dict(okruhu_pro_chodce=len(trasy), okruhy_km=round(sum(len(x[0]) for x in trasy) * chodci.KROK / 1000, 1),
                                 pouzitych_prechodu=len({int(i) for x in trasy for i in np.unique(x[1]) if i >= 0}))
    vypis(f"    trasy chodců: {time.time() - t:.0f} s")
    return jizda, trasy, trate, kontroly, pocty, {N.jmeno(*k): {x: v[x] for x in ("pocty", "chodniku", "proslapano")} for k, v in zip(klice, vysledky)}


def uloz(slozka, jizda, trasy, trate):
    return provoz.uloz(slozka, jizda, trasy, trate)
