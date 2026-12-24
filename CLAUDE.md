# Grand Tour CZ: pokyny pro Claude

Hra ve stylu GTA ve skutečné České republice, Unreal Engine 5.9. Stav, další krok a důvody rozhodnutí jsou v `PROJECT_STATUS.md`, přečti ho jako první a po větší změně ho aktualizuj.

## Komunikace

- Česky, tykej, oslovuj Jendo. Neumí programovat: co jde, udělej za něj, a když musí něco kliknout, popiš přesně kam.
- Rád si věci ověřuje. Rozlišuj, co je změřené nebo vyzkoušené a co je jen odhad.

## Příkazy

- `pip install -r requirements.txt` a `python priprav_mapu.py`: stáhne data, připraví mapu a zkontroluje ji (Python 3.12 nebo 3.13)
- `python testy/test_importu.py`: zkouška importního skriptu bez Unrealu

## Import do Unrealu na Jendově počítači

Ruční postup je v `do_unrealu/NAVOD.md`. Když běžíš přímo na počítači s Unrealem, udělej ho za Jendu:

1. **Najdi engine a projekt.** Instalace z Launcheru bývá na Windows v `C:\Program Files\Epic Games\UE_5.9`, přesnou cestu má `C:\ProgramData\Epic\UnrealEngineLauncher\LauncherInstalled.dat`. Zjisti, který `.uproject` je otevřený. Když jich je víc, zeptej se, do kterého importovat. Když žádný není, nech Jendu založit **Games > Third Person > Blueprint**.
2. **Zkus otevřený editor.** Unreal MCP je v 5.9 zapnutý rovnou a běží na `http://127.0.0.1:8000/mcp`. Potřebuje zapnutý plugin All Toolsets. Jestli některý nástroj umí spustit soubor s Pythonem, spusť přes něj `do_unrealu/importuj.py`.
3. **Jinak přes příkazovou řádku.** Editor nikdy nezavírej násilím. Popros Jendu, ať práci uloží a editor zavře. Zálohuj `.uproject` a v poli `Plugins` zapni `PythonScriptPlugin` a `EditorScriptingUtilities`. Pak spusť:

   ```
   UnrealEditor.exe "<cesta>\Projekt.uproject" -ExecutePythonScript="<cesta>\do_unrealu\importuj.py"
   ```

   Spouštěj plný editor, ne `-run=pythonscript`: skript zakládá mapu a nastavuje kameru. Na konci ukáže okno, které musí Jenda potvrdit. Pokud se editor potom sám zavře, otevři ho znovu s mapou `/Game/GrandTour/Mapy/plzen_centrum`.
4. **Zkontroluj výsledek** v `do_unrealu/posledni_import.txt`. První řádek má být „Mapa je hotová“.

Skript ve skutečném editoru ještě neběžel, počítej s opravami. Po opravě pusť i `testy/test_importu.py`.

## Pravidla

- Když neprojde kontrola, hledej příčinu. Limity a `TOLERANCE_CM` nezvyšuj jen proto, aby prošla.
- Nepoužívej Google Maps, Street View, Mapy.com ani lokální Hunyuan3D (důvody jsou v `PROJECT_STATUS.md`).
- ČÚZK musí být uvedený jako zdroj. Jeho servery nezatěžuj, stažená data zůstávají v `data/`.
- Repozitář je veřejný: žádné klíče, hesla ani osobní údaje.
