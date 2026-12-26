"""Import mapy do kopie projektu bez otevřeného okna a po několika čtvercích najednou:

    python do_unrealu/importuj_soubezne.py CESTA/Projekt.uproject [--najednou 3] [--dalsi doprava,noc] [--jen plzen_v1,plzen_s2]

Nejdřív jeden editor připraví společné modely a materiály, pak jich několik zároveň skládá sousední čtverce a nakonec jeden naimportuje
střed a zapojí do něj ostatní. Každý editor dostane jen pár čtverců a pak skončí, aby po sobě uklidil paměť. Když se některá skupina
nepovede, ostatní doběhnou a na konci je příkaz, který dodělá jen zbytek. Projekt přitom nesmí být otevřený v žádném jiném editoru. Spouští se mimo Unreal, ne v něm jako importuj.py.
"""
import argparse
import itertools
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TADY = Path(__file__).resolve().parent
LAUNCHER = Path(os.environ.get("PROGRAMDATA", "C:/ProgramData")) / "Epic/UnrealEngineLauncher/LauncherInstalled.dat"


def editor():
    """Unreal 5.9 podle seznamu instalací od Epicu, nebo tam, kam se instaluje sám."""
    slozky = [i["InstallLocation"] for i in json.loads(LAUNCHER.read_text(encoding="utf-8"))["InstallationList"] if i["AppName"] == "UE_5.9"] if LAUNCHER.exists() else []
    for slozka in slozky + [Path.home() / "Epic Games/UE_5.9", "C:/Program Files/Epic Games/UE_5.9"]:
        cesta = Path(slozka) / "Engine/Binaries/Win64/UnrealEditor.exe"
        if cesta.exists():
            return cesta
    raise SystemExit("Unreal Engine 5.9 jsem nenašel, zadej cestu k UnrealEditor.exe volbou --editor.")


def ctverce():
    """Jména sousedních čtverců, stejná jako v pipeline/nastaveni.py a ctverce.py."""
    mapa = json.loads((TADY.parent / "mapa.json").read_text(encoding="utf-8"))["ctverce"]
    jmeno = lambda s, r: "_".join(["plzen"] + ["vz"[s < 0] + str(abs(s))] * (s != 0) + ["sj"[r < 0] + str(abs(r))] * (r != 0))         # noqa: E731
    return [jmeno(*k) for k in mapa if k != [0, 0]]


def spust(program, projekt, skript, slozka, cislo, vybrane=""):
    """Pustí v editoru bez okna jeden skript a editor pak zase zavře."""
    obal = Path(slozka) / f"obal_{cislo}.py"
    obal.write_text(f"import runpy, unreal\ntry:\n    runpy.run_path({str(TADY / skript)!r}, run_name='__main__')\nfinally:\n    unreal.SystemLibrary.quit_editor()\n", encoding="utf-8")
    mapa = ["/Engine/Maps/Entry"] if vybrane else []              # hlavní mapa drží obrázky dálky otevřené a jiný editor by je nemohl přepsat
    prikaz = [str(program), str(projekt), *mapa, "-RenderOffscreen", "-unattended", "-nosplash", "-nosound", f"-ModelContextProtocolPort={8040 + cislo % 50}",
              f"-ExecCmds=py {obal.as_posix()}", f"-abslog={Path(slozka) / f'editor_{cislo}.log'}"]
    return subprocess.Popen(prikaz, env=dict(os.environ, GRANDTOUR_CTVERCE=vybrane))


def vysledek(soubor):
    """Vypíše zprávu skriptu a řekne, jestli se povedl."""
    text = (TADY / soubor).read_text(encoding="utf-8") if (TADY / soubor).exists() else "Skript nedoběhl, zpráva chybí"
    print("  " + "\n  ".join(r for r in text.splitlines() if r.strip()), flush=True)
    return not re.search("nepoved|nepodařilo|nesedí|chyb", text.splitlines()[0])


def hlavni():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    volby = argparse.ArgumentParser(description="Souběžný import mapy")
    volby.add_argument("projekt", type=Path)
    volby.add_argument("--najednou", type=int, default=3, help="kolik editorů běží zároveň, každý potřebuje 10 až 16 GB paměti")
    volby.add_argument("--po", type=int, default=4, help="kolik čtverců udělá jeden editor, než skončí")
    volby.add_argument("--jen", default="", help="jen tyhle čtverce, oddělené čárkou; společné modely a střed se importují vždycky")
    volby.add_argument("--dalsi", default="", help="skripty, které se po importu ještě pustí, oddělené čárkou")
    volby.add_argument("--editor", type=Path, help="cesta k UnrealEditor.exe, když ho skript nenajde sám")
    v = volby.parse_args()
    program = v.editor or editor()
    zacatek, slozka = time.time(), tempfile.mkdtemp(prefix="grandtour_")
    vse = [c for c in ctverce() if not v.jen or c in v.jen.split(",")]
    skupiny = [vse[i:i + v.po] for i in range(0, len(vse), v.po)]
    kroky = [[("importuj.py", "spolecne", "posledni_import_spolecne.txt")],
             [("importuj.py", ",".join(s), f"posledni_import_{s[0]}.txt") for s in skupiny],
             [("importuj.py", "", "posledni_import.txt")]] + [[(f"{j}.py", "", f"posledni_{j}.txt")] for j in v.dalsi.split(",") if j]
    cislo = itertools.count(1)

    def jeden(ukol):
        skript, vybrane, zprava = ukol
        (TADY / zprava).unlink(missing_ok=True)
        spust(program, v.projekt.resolve(), skript, slozka, next(cislo), vybrane).wait()
        povedlo_se = vysledek(zprava)
        print(f"== {skript} {vybrane}: {time.time() - zacatek:.0f} s", flush=True)
        return povedlo_se

    for krok in kroky:
        with ThreadPoolExecutor(v.najednou) as editory:
            povedlo_se = list(editory.map(jeden, krok))
        if not all(povedlo_se):
            print("Něco se nepovedlo, dál nepokračuji. Záznamy editorů jsou v", slozka)
            zbyva = [u[1] for u, ok in zip(krok, povedlo_se) if not ok and u[1] not in ("", "spolecne")]
            if zbyva:
                print("Zbytek dodělá stejný příkaz s volbou --jen", ",".join(zbyva))
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(hlavni())
