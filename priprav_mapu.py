"""Připraví celou mapu jedním příkazem:  python priprav_mapu.py

Mapa se skládá ze čtverců, které vyjmenuje mapa.json. Každý se počítá zvlášť a několik najednou, provoz a chodci až ze všech dohromady.
Když se měnila jen druhá část přípravy (značení, zem, domy, lampy), stačí  python priprav_mapu.py --od druha,  a když jen doprava nebo chodci,
python priprav_mapu.py --od provoz.
"""
import os

for _promenna in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"):      # každý čtverec má vlastní proces, víc vláken v něm by si jen překáželo
    os.environ.setdefault(_promenna, "4")

import argparse
import json
import shutil
import sys
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed

from pipeline import budovy as B
from pipeline import koleje, kroky, nastaveni as N, osy, provoz_mapy, silnice, skladani, souradnice, technicka_mapa, teren as T, troleje, vybaveni
from stromy import modely as modely_stromu
from tramvaj import vuz as model_tramvaje, zvuky as zvuky_tramvaje
from ulice import modely as modely_ulic, semafory as modely_semaforu
from zem import povrchy as obrazky_zeme

NAJEDNOU = dict(prvni=8, druha=9)       # kolik čtverců se počítá zároveň: na jeden je potřeba 3 až 4 GB paměti
KROKY = ("prvni", "druha", "provoz")


def stahni_vse(okna):
    """Z každého zdroje stahuje jen jedno vlákno, aby se servery nepřetěžovaly."""
    souradnice.ramecek_jtsk(okna[0])
    with ThreadPoolExecutor(4) as vlakna:
        for uloha in [vlakna.submit(lambda: [T.stahni_rastr(p, d) for p in okna for d in ("dmr5g", "dmp")]),
                      vlakna.submit(lambda: [T.stahni_rastr(p, "ortofoto") for p in okna]),
                      vlakna.submit(lambda: (B.stahni_modely(), vybaveni.stahni_vse())),
                      vlakna.submit(lambda: silnice.stahni_vse(okna))]:
            uloha.result()
    technicka_mapa.stahni_vse()


def vsechny_ctverce(krok):
    """Pustí krok na všech čtvercích. Každý má čerstvý proces, aby po sobě uklidil paměť."""
    klice, nehotove = N.ctverce(), {}
    with ProcessPoolExecutor(min(NAJEDNOU[krok], os.cpu_count() or 1), max_tasks_per_child=1) as stroje:
        ulohy = {stroje.submit(getattr(kroky, krok), k): k for k in klice}
        for hotovo, uloha in enumerate(as_completed(ulohy), 1):
            if uloha.exception():                    # ostatní čtverce doběhnou, aby se chyby našly všechny najednou
                nehotove[ulohy[uloha]] = traceback.format_exception(uloha.exception())
                text = f"{ulohy[uloha]}: NEPOVEDLO SE, {uloha.exception()!r}"
            else:
                text = uloha.result()
            print(f"    [{hotovo}/{len(klice)}]", text.replace("\n", "\n    "), flush=True)
    if nehotove:
        print("".join("".join(v) for v in nehotove.values()))
        raise SystemExit(f"Krok {krok} se nepovedl u čtverců {sorted(nehotove)}, bez nich nejde pokračovat.")


def _kontrola(k):
    """Řádek z kontrol provozu ve stejném tvaru, jaký má pipeline/kontrola.py."""
    nazev, hodnota, jednotka, mez, vysvetleni = k
    return dict(nazev=nazev, hodnota=round(float(hodnota), 2), jednotka=jednotka, mez=mez, v_poradku=bool(abs(hodnota) <= mez), vysvetleni=vysvetleni)


def hlavni():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # čeština i v konzoli Windows
    volby = argparse.ArgumentParser(description="Příprava mapy")
    volby.add_argument("--od", choices=KROKY, default="prvni", help="od kterého kroku začít, předchozí zůstanou z minula")
    od = KROKY.index(volby.parse_args().od)
    zacatek = time.time()
    cas = lambda: f"{time.time() - zacatek:.0f} s"                                                      # noqa: E731
    N.nacti()
    klice = N.ctverce()
    print(f"Mapa: {len(klice)} čtverců {N.CTVEREC_M} × {N.CTVEREC_M} m")

    print("1/7 Stahování (při dalším spuštění se přeskočí)")
    stahni_vse([N.ctverec(*k, okraj=N.OKRAJ_M) for k in klice])
    print("2/7 Osy ulic a společné obrázky a modely")
    osy.pripravit()
    koleje.pripravit()
    troleje.pripravit()
    with ProcessPoolExecutor(4) as stroje:
        for uloha in [stroje.submit(f) for f in (obrazky_zeme.hlavni, modely_stromu.hlavni, modely_ulic.hlavni, modely_semaforu.hlavni, model_tramvaje.hlavni, zvuky_tramvaje.hlavni)]:
            uloha.result()
    vybaveni.obrazek_znacek()
    if od < 1:
        print("3/7 Domy, silnice, srovnaný terén a co kde leží")
        vsechny_ctverce("prvni")
        print(f"    plochy rozdělené hranicí čtverců, které dostaly stejnou barvu: {skladani.sjednot()} ({cas()})")
    if od < 2:
        print("4/7 Značení, zem s obrubníky, fasády, stromy, vybavení ulic a kontrola")
        vsechny_ctverce("druha")
        print(f"    {cas()}")
    print("5/7 Jízdní pruhy, křižovatky, semafory a trasy chodců přes celou mapu")
    jizda, trasy, trate, kontroly, pocty, _ = provoz_mapy.spocitej()
    provoz_mapy.uloz(N.nacti().vystup, jizda, trasy, trate)
    for k in klice:                                 # podklady pro souběžný výpočet, za každý čtverec stovky MB
        for co in ("ctverec", "chodci"):
            shutil.rmtree(N.ctverec(*k).mezi / co, ignore_errors=True)
    kontroly = [_kontrola(k) for k in kontroly]
    (N.VYSTUP / "provoz_kontrola.json").write_text(json.dumps(dict(pocty=pocty, kontroly=kontroly), ensure_ascii=False, indent=2), encoding="utf-8")

    print("6/7 Náhled centra do prohlížeče")
    kroky.nahled_centra(kontroly, pocty)

    print("7/7 Výsledek")
    spatne = 0
    for k in klice:
        popis = json.loads((N.ctverec(*k).vystup / "popis_dlazdice.json").read_text(encoding="utf-8"))
        chyby = [x for x in popis["kontroly"] if not x["v_poradku"]]
        spatne += len(chyby)
        print(f"  {popis['nazev']}: kontrol v pořádku {len(popis['kontroly']) - len(chyby)} z {len(popis['kontroly'])}")
        for x in chyby:
            print(f"    CHYBA {x['nazev']}: {x['hodnota']} {x['jednotka']} (limit {x['mez']})")
    print("  Provoz, chodci a švy mezi čtverci")
    for x in kontroly:
        spatne += not x["v_poradku"]
        print(f"    {'OK   ' if x['v_poradku'] else 'CHYBA'} {x['nazev']}: {x['hodnota']} {x['jednotka']} (limit {x['mez']})")
    print(f"  {pocty}\nHotovo za {cas()} → {N.VYSTUP}")
    return 1 if spatne else 0


if __name__ == "__main__":
    sys.exit(hlavni())
