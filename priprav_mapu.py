"""Připraví mapová data pilotního čtverce jedním příkazem:  python priprav_mapu.py"""
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from pipeline import budovy as B
from pipeline import chodci, do_unrealu, doprava, fasady, hladina, kontrola, nahled, nastaveni, pamatky, povrchy, provoz, silnice, souradnice, stromy, teren as T, vozovky, vybaveni
from pipeline.zem import Zem
from pipeline.znaceni import Znaceni
from stromy import modely as modely_stromu
from ulice import modely as modely_ulic, semafory as modely_semaforu
from zem import povrchy as obrazky_zeme


def stahni_vse(pilot):
    """Z každého zdroje stahuje jen jedno vlákno, aby se servery nepřetěžovaly."""
    souradnice.ramecek_jtsk(pilot)
    with ThreadPoolExecutor(4) as vlakna:
        for uloha in [vlakna.submit(lambda: (T.nacti_teren(pilot), T.nacti_povrch(pilot), T.nacti_povrch_cely(pilot))),
                      vlakna.submit(T.stahni_ortofoto, pilot),
                      vlakna.submit(lambda: (B.stahni_modely(), vybaveni.stahni_vse())),
                      vlakna.submit(silnice.stahni_vse, pilot)]:
            uloha.result()


def hlavni():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # čeština i v konzoli Windows
    zacatek = time.time()
    pilot = nastaveni.nacti()
    print(f"{pilot.popis} – {pilot.velikost_m} × {pilot.velikost_m} m")

    print("Stahování (při dalším spuštění se přeskočí)")
    stahni_vse(pilot)
    print("1/10 Budovy, mosty a zdi")
    budovy, ostatni = B.nacti_budovy(pilot), B.nacti_mosty_a_zdi(pilot)
    print("2/10 Silnice, voda a zeleň")
    linie, plochy = silnice.nacti_linie(pilot), silnice.nacti_plochy(pilot)
    print("3/10 Terén srovnaný pod silnicemi a u mostů")
    teren, mosty = vozovky.srovnej(pilot, T.nacti_teren(pilot), linie, ostatni)
    s_kopci = teren
    teren, voda, rovna_voda = hladina.srovnej(pilot, teren, plochy, linie, mosty)
    hladina.protahni_pilire(pilot, ostatni, s_kopci, voda)
    print("4/10 Povrchy: vozovky, chodníky, dlažba, tráva a značení")
    ortofoto = T.uloz_ortofoto(pilot)
    obrazky_zeme.hlavni()
    povrch = povrchy.urci(pilot, teren, budovy, linie, plochy, mosty, ortofoto, silnice.nacti_namesti(pilot), rovna_voda)
    teren = vozovky.dorovnej(pilot, teren, povrch.podle_druhu["vozovka"], [o["cara"] for o in povrch.osy], mosty)      # skutečná vozovka bývá širší než pás srovnaný podél osy
    png, meritko_z = T.uloz_vyskovou_mapu(pilot, teren)
    znaceni = Znaceni(pilot, povrch, linie, mosty, povrchy.pudorysy(pilot, budovy))      # u přechodů sníží obrubníky, proto je před zemí
    zem = Zem(pilot, teren, povrch, mosty, ortofoto)
    print("5/10 Fasády a střechy")
    stavby, vzhled = fasady.postav(pilot, teren + zem.zvednuti_mapy(), budovy, linie, ortofoto)       # dveře patří na chodník, ne pod něj
    stavby, pamatky_mesta = pamatky.postav(pilot, stavby)                # ručně modelované stavby místo domů z dat města
    print("6/10 Stromy")
    modely_stromu.hlavni()
    porost, hledani = stromy.najdi(pilot, teren, budovy, ostatni, linie, plochy, ortofoto, zem)
    stromy.uloz(pilot, porost)
    print("7/10 Lampy, dopravní značky, lavičky, zaparkovaná auta a modely pro Unreal")
    modely_ulic.hlavni()
    modely_semaforu.hlavni()
    ulice = vybaveni.Vybaveni(pilot, povrch, linie, mosty, budovy, ostatni, zem, znaceni, porost)
    ulice.uloz()
    do_unrealu.uloz(pilot, zem, znaceni, budovy, stavby + fasady.postav_ostatni(pilot, ostatni), mosty, ulice.modely_znacek(do_unrealu.BLOKU), pamatky_mesta)

    def body(souradnice, vysky=None):
        e, n = np.asarray(souradnice, float).T
        vysky = T.vyska_v(pilot, teren, e, n) if vysky is None else vysky
        return np.column_stack([*pilot.mistni(e, n), vysky - pilot.vyska_pocatku_m]).round(2).tolist()

    (pilot.vystup / "silnice_x0_y0.json").write_text(json.dumps(dict(
        jednotky="metry; X = východ, Y = jih, Z = výška nad počátkem",
        linie=[{k: l[k] for k in ("druh", "podtyp", "nazev", "cislo", "sirka")} | {"body": body(*vozovky.vysky_cesty(pilot, teren, mosty, l["geometrie"], zem=zem)[:2])} for l in linie],
        plochy=[dict(druh=p["druh"], nazev=p["nazev"], obvod=body(p["geometrie"].exterior.coords),
                     diry=[body(d.coords) for d in p["geometrie"].interiors]) for p in plochy if p["druh"] != "budova_zabaged"]),
        ensure_ascii=False), encoding="utf-8")

    print("8/10 Jízdní pruhy, křižovatky, semafory a trasy chodců")
    jizda = doprava.Doprava(pilot, povrch, linie, mosty, zem, znaceni, ulice)
    ulice.postav_semafory(jizda)                                  # sloupky musí stát dřív, než se hledají trasy chodců
    pesi = chodci.Chodci(pilot, povrch, zem, ulice, jizda)
    provoz.uloz(pilot.vystup, jizda, pesi)

    print("9/10 Kontrola")
    kontroly, dalsi = kontrola.zkontroluj(pilot, teren, png, budovy, linie, plochy, mosty, stavby, porost, hledani, zem, znaceni, ulice, jizda, pesi, pamatky_mesta)
    ulice_km = sum(l["geometrie"].length for l in linie if l["druh"] in ("silnice", "silnice_neevidovana", "ulice")) / 1000
    nejvyssi = max(budovy, key=lambda o: o.atributy["vyska_m"])
    souhrn = dict(
        budov=len(budovy), mostu_a_zdi=len(ostatni), ulic_km=round(ulice_km, 1),
        teren_od_m=round(float(teren.min()), 1), teren_do_m=round(float(teren.max()), 1),
        nejvyssi_budova_m=round(nejvyssi.atributy["vyska_m"], 1), zastaveno_procent=round(dalsi["pokryti_budovami"] * 100, 1),
        objektu_nad_zemi=len(dalsi["nad_zemi"]), stromu=sum(s["druh"] != "ker" for s in porost), keru=sum(s["druh"] == "ker" for s in porost),
        domy=vzhled["styly"], pamatky=[p.popis["jmeno"] for p in pamatky_mesta],
        povrchy_m2={d: round(g.area) for d, g in sorted(povrch.podle_druhu.items(), key=lambda x: -x[1].area)},
        obrubniku_m=round(zem.delka_obrubniku), prechodu=len(znaceni.prechody), stopcar=len(znaceni.stopcary), sipek=len(znaceni.sipky), sipek_mimo_vozovku=len(znaceni.sipek_mimo), stani=len(znaceni.stani), vybaveni=ulice.pocty(), provoz=jizda.pocty() | pesi.pocty())
    pul = pilot.velikost_m * 50
    popis = dict(
        nazev=pilot.nazev, popis=pilot.popis, souradnicovy_system="ETRS89 / UTM 33N (EPSG:25833), výšky Bpv",
        roh_jihozapad=[pilot.vychod_0, pilot.sever_0], velikost_m=pilot.velikost_m, souhrn=souhrn, kontroly=kontroly,
        objekty_nad_zemi=dalsi["nad_zemi"],
        landscape=dict(poznamka="Jen pro ruční založení terénu typu Landscape. Běžný import používá unreal_import.json.",
                    vyskova_mapa=png.name, landscape_scale=[100, 100, meritko_z],
                    landscape_location_cm=[-pul, -pul, ((pilot.vyska_min_m + pilot.vyska_max_m) / 2 - pilot.vyska_pocatku_m) * 100]),
        zdroje=["Terén, ortofoto, silnice a zeleň © ČÚZK, CC BY 4.0", "3D model budov 2024, světelná místa, svislé a vodorovné dopravní značení a dopravní detektory: Město Plzeň, otevřená data",
                "Památky jsou vymodelované podle fotek z Wikimedia Commons, autoři a licence jsou v pamatky/zdroje.json"])
    (pilot.vystup / "popis_dlazdice.json").write_text(json.dumps(popis, ensure_ascii=False, indent=2), encoding="utf-8")

    print("10/10 Náhled do prohlížeče")
    nahled.uloz(pilot, teren, budovy, ostatni, linie, plochy, popis, mosty)

    print()
    for k in kontroly:
        print(f"  {'OK   ' if k['v_poradku'] else 'CHYBA'} {k['nazev']}: {k['hodnota']} {k['jednotka']} (limit {k['mez']})")
    print(f"\n  {souhrn}\nHotovo za {time.time() - zacatek:.0f} s → {pilot.vystup}")
    return 0 if all(k["v_poradku"] for k in kontroly) else 1


if __name__ == "__main__":
    sys.exit(hlavni())
