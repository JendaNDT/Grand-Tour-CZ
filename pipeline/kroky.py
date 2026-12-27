"""Kroky přípravy mapy, které běží pro každý čtverec zvlášť, i několik najednou. Pořadí je v priprav_mapu.py."""
import json
import time

import numpy as np

from . import budovy as B, cela_mapa, chodci, dalka, do_unrealu, fasady, kontrola, nahled, osy, pamatky, povrchy, silnice, skladani, stromy, teren as T, vozovky, vybaveni
from .zem import Zem
from .znaceni import Znaceni

ZDROJE = ["Terén, ortofoto, silnice a zeleň © ČÚZK, CC BY 4.0", "Digitální technická mapa Plzeňského kraje, veřejná část (DMVS, ČÚZK)",
          "3D model budov 2024, světelná místa, svislé a vodorovné dopravní značení a dopravní detektory: Město Plzeň, otevřená data",
          "Trasy, zastávky a jízdní řády tramvají: Plzeňské městské dopravní podniky, CC BY 4.0",
          "Památky jsou vymodelované podle fotek z Wikimedia Commons, autoři a licence jsou v pamatky/zdroje.json"]


def prvni(k):
    t = time.time()
    skladani.prvni(*k)
    return f"{k}: {time.time() - t:.0f} s"


def druha(k):
    """Druhá část čtverce: značení, zem s obrubníky, domy, stromy, vybavení ulic, soubory pro Unreal a kontroly."""
    zacatek = time.time()
    d = skladani.slozeny(*k)
    p, teren, povrch, mosty, budovy, ostatni, plochy = (d[x] for x in ("pilot", "teren", "povrch", "mosty", "budovy", "ostatni", "plochy"))
    linie = osy.nacti(p)
    p.vystup.mkdir(parents=True, exist_ok=True)
    foto = T.uloz_ortofoto(p, p.mezi / "ortofoto_2.jpg")
    jen_ctverec, o = p.okno(0), p.okraj_m
    T.uloz_ortofoto(jen_ctverec)
    png, meritko_z = T.uloz_vyskovou_mapu(jen_ctverec, teren[o:len(teren) - o, o:len(teren) - o])
    znaceni = Znaceni(p, povrch, linie, mosty, povrchy.pudorysy(p, budovy))      # u přechodů sníží obrubníky, proto je před zemí
    zem = Zem(p, teren, povrch, mosty, foto)
    znaceni.usad_koleje(zem)
    domy, vzhled = fasady.postav(p, teren + zem.zvednuti_mapy(), budovy, linie, foto)       # dveře patří na chodník, ne pod něj
    domy, pamatky_mesta = pamatky.postav(p, domy)                         # ručně modelované stavby místo domů z dat města
    porost, hledani = stromy.najdi(p, teren, budovy, ostatni, linie, plochy, foto, zem)
    porost = znaceni.bez_koleji(porost)
    stromy.uloz(p, porost)
    ulice = vybaveni.Vybaveni(p, povrch, linie, mosty, budovy, ostatni, zem, znaceni, porost)
    ulice.uloz()
    ostatni_site = fasady.postav_ostatni(p, ostatni)
    nestoji = do_unrealu.uloz(p, zem, znaceni, domy, ostatni_site, mosty, ulice.modely_znacek(do_unrealu.BLOKU), pamatky_mesta, ulice.troleje.bloky(do_unrealu.BLOKU))
    zdalky = dalka.uloz(p, povrch, zem, domy, ostatni_site, mosty, porost, ulice.kusy)
    hotovo = time.time() - zacatek
    kontroly, dalsi = kontrola.zkontroluj(p, teren, png, budovy, linie, plochy, mosty, domy, porost, hledani, zem, znaceni, ulice, pamatky_mesta, nestoji)

    nase = [s for s in porost if p.v_jadru(s["x"], s["y"])]
    souhrn = dict(budov=len(domy) + len(pamatky_mesta), mostu_a_zdi=len(ostatni),
                  ulic_km=round(sum(l["geometrie"].length for l in osy.nacti(jen_ctverec) if l["druh"] in ("silnice", "silnice_neevidovana", "ulice")) / 1000, 1),
                  teren_od_m=round(float(teren.min()), 1), teren_do_m=round(float(teren.max()), 1),
                  nejvyssi_budova_m=round(max((q.atributy["vyska_m"] for q, _ in domy), default=0), 1), zastaveno_procent=round(dalsi["pokryti_budovami"] * 100, 1),
                  objektu_nad_zemi=len(dalsi["nad_zemi"]), stromu=sum(s["druh"] != "ker" for s in nase), keru=sum(s["druh"] == "ker" for s in nase),
                  domy=vzhled["styly"], pamatky=[q.popis["jmeno"] for q in pamatky_mesta],
                  povrchy_m2={a: round(g.area) for a, g in sorted(povrch.podle_druhu.items(), key=lambda x: -x[1].area)},
                  obrubniku_m=round(zem.delka_obrubniku), prechodu=len(znaceni.prechody), stopcar=len(znaceni.stopcary), sipek=len(znaceni.sipky),
                  sipek_mimo_vozovku=len(znaceni.sipek_mimo), stani=len(znaceni.stani), vybaveni=ulice.pocty(), trojuhelniku_v_dalce=zdalky)
    pul = p.jadro_m * 50
    popis = dict(
        nazev=p.nazev, popis=p.popis, ctverec=list(p.kde), souradnicovy_system="ETRS89 / UTM 33N (EPSG:25833), výšky Bpv",
        roh_jihozapad=[jen_ctverec.vychod_0, jen_ctverec.sever_0], velikost_m=p.jadro_m, souhrn=souhrn, kontroly=kontroly, objekty_nad_zemi=dalsi["nad_zemi"],
        landscape=dict(poznamka="Jen pro ruční založení terénu typu Landscape. Běžný import používá unreal_import.json.",
                       vyskova_mapa=png.name, landscape_scale=[100, 100, meritko_z],
                       landscape_location_cm=[-pul, -pul, ((p.vyska_min_m + p.vyska_max_m) / 2 - p.vyska_pocatku_m) * 100]),
        zdroje=ZDROJE)
    (p.vystup / "popis_dlazdice.json").write_text(json.dumps(popis, ensure_ascii=False, indent=2), encoding="utf-8")
    # pro provoz a chodce: jen to, co se jinde nedá zjistit
    for x in ("dalka", "nejblizsi", "volno", "obrazek", "umisteni", "_volno_parkovist", "obrazek_zastavek", "umisteni_zastavek", "troleje", "steny_domu"):
        ulice.__dict__.pop(x, None)
    for x in ("kousky", "oblast_kousku", "foto"):
        delattr(zem, x)
    skladani._uloz(p.mezi / "druha.pkl", dict(pilot=p, povrch=povrch, linie=linie, mosty=mosty, zem=zem, znaceni=znaceni, ulice=ulice))
    spatne = [f"    CHYBA {x['nazev']}: {x['hodnota']} {x['jednotka']} (limit {x['mez']})" for x in kontroly if not x["v_poradku"]]
    return "\n".join([f"{k}: {time.time() - zacatek:.0f} s (z toho kontroly {time.time() - zacatek - hotovo:.0f} s), kontrol v pořádku {len(kontroly) - len(spatne)} z {len(kontroly)}"] + spatne)


def nahled_centra(kontroly, pocty):
    """3D náhled prostředního čtverce do prohlížeče. Dostane i kontroly a souhrn provozu z celé mapy."""
    d = skladani.slozeny(0, 0)
    p, o = d["pilot"].okno(0), d["pilot"].okraj_m
    popis = json.loads((p.vystup / "popis_dlazdice.json").read_text(encoding="utf-8"))
    popis["souhrn"]["provoz"], popis["kontroly"] = pocty, popis["kontroly"] + kontroly
    return nahled.uloz(p, d["teren"][o:-o, o:-o], [q for q in d["budovy"] if B._zasahuje(p, q)], [q for q in d["ostatni"] if B._zasahuje(p, q)], osy.nacti(p), d["plochy"], popis, d["mosty"])


def ctverec_provozu(k):
    """Připraví čtverec pro dopravu a chodce: vozovky v mřížce po 25 cm a stěny, do kterých by auta narazila."""
    cela_mapa.Ctverec(*k).uloz()


def chodci_prechody(k):
    """Chodci, první část: síť chodníků ve čtverci. Vrátí místa pro přecházení, která v ní chybí (v souřadnicích celé mapy)."""
    c = cela_mapa.Ctverec.nacti(*k)
    d = skladani.nacti(*k, "provoz")
    d["doprava"].sirky = c.sirky
    pesi = chodci.Chodci(c, cela_mapa.dopln_ulice(d["ulice"], c), d["doprava"])
    nove = pesi.prechody_navic()
    del d["doprava"].sirky                                      # s ní by se uložil celý čtverec znovu
    skladani.uloz_velke(c.pilot.mezi / "chodci", pesi)
    return [q | dict(stred=q["stred"] + c.posun) for q in nove]


def chodci_okruhy(k, prechody):
    """Chodci, druhá část: okruhy. `prechody`: všechny z celé mapy, které leží v okně čtverce."""
    c = cela_mapa.Ctverec.nacti(*k)
    pesi = skladani.nacti_velke(c.pilot.mezi / "chodci").pripoj(c)
    pesi.okruhy(prechody)
    return dict(trasy=pesi.ven(), kontroly=pesi.zkontroluj(), pocty=pesi.pocty(), chodniku=getattr(pesi, "chodniku", 0.0), proslapano=pesi.proslapano)


if __name__ == "__main__":
    import sys
    for co in sys.argv[2:]:
        print(globals()[sys.argv[1]](tuple(map(int, co.split(",")))), flush=True)
