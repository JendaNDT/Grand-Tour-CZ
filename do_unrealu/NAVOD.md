# Jak dostat Plzeň do Unrealu

Všechno klikáš jen jednou. Umět programovat nepotřebuješ.

## 1. Zkontroluj Unreal Engine 5.9

1. Otevři **Epic Games Launcher**, vlevo **Unreal Engine**, nahoře **Library**.
2. U **Engine Versions** má být **5.9** bez slova **Preview**. Jestli tam máš Preview, nainstaluj přes **+** ostrou verzi.
3. Klikni na šipku vedle **Launch**, vyber **Options** a zkontroluj, že je zaškrtnuté **Templates and Feature Packs**. Bez toho nepůjde založit projekt s postavou.

## 2. Stáhni si mapu

1. Stáhni [ZIP s projektem](https://github.com/JendaNDT/Grand-Tour-CZ/archive/refs/heads/claude/eager-galileo-6nbfaf.zip).
2. Rozbal ho do krátké cesty bez háčků a čárek, například `C:\GrandTour`.
3. Složky `do_unrealu` a `vystup` musí zůstat vedle sebe. Skript si podle toho najde data.

## 3. Založ projekt

1. Spusť Unreal Engine 5.9 a vyber **Games** a **Third Person**. Získáš tím postavu, se kterou se dá chodit.
2. Vyber **Blueprint**. C++ přidáme, až ho budeme potřebovat, projekt se kvůli tomu nezakládá znovu.
3. Pojmenuj ho `GrandTourCZ`, ulož také na cestu bez háčků a klikni na **Create**.

## 4. Zapni Python

1. V menu **Edit > Plugins** najdi **Python Editor Script Plugin** a zaškrtni ho.
2. Klikni na **Restart Now**. Pokud už zaškrtnutý byl, nic dalšího neřeš.

## 5. Spusť import

1. V menu **Tools** vyber **Execute Python Script…** Pokud tam není, podívej se do menu **File**.
2. Otevři soubor `importuj.py` ze složky `do_unrealu`.
3. Pokud se Unreal zeptá na uložení rozdělané práce, ulož ji.
4. Počkej, až se objeví okno s výsledkem. Editor mezitím může vypadat zamrzle.

## 6. Projdi se po Plzni

Když okno hlásí **Mapa je hotová**, klikni nahoře na zelený trojúhelník (**Play**). Stojíš na náměstí Republiky a koukáš na katedrálu. Chodí se klávesami **W A S D**, skáče mezerníkem a hru ukončíš klávesou **Esc**.

## 7. Přidej auto

1. V menu **Edit > Plugins** najdi **ChaosVehiclesPlugin**, zaškrtni ho a klikni na **Restart Now**. Bez něj auto nejezdí.
2. V menu **Tools** vyber **Execute Python Script…** a otevři soubor `auto.py` ze složky `do_unrealu`. Žádné okno na konci neukáže, výsledek je v souboru `do_unrealu\posledni_auto.txt`. První řádek má být **Auto je hotové.**
3. Klikni na **Play**. Červená Radbuza stojí pět metrů před tebou.

| Klávesa | Co dělá |
|---|---|
| **E** | nastoupit a vystoupit (vystoupit jde, až když auto skoro stojí) |
| **W**, **S** | plyn a brzda, vestoje couvání |
| **A**, **D** | řízení |
| **mezerník** | ruční brzda |
| **Tab** | kamera za autem, nebo zepředu bez auta v záběru |
| **L** | světla |
| **Backspace** | postaví převrácené auto na kola |

## Když se něco nepovede

Skript sám měří, jestli modely mají správnou polohu a velikost. Když něco nesedí, napíše to do okna i do souboru `do_unrealu\posledni_import.txt`. Pošli Claudovi jeho obsah.

| Co vidíš | Co s tím |
|---|---|
| **Execute Python Script…** není v **Tools** ani ve **File** | Python ještě není zapnutý, vrať se ke kroku 4. |
| Položku v menu pořád nevidíš | Do pole **Cmd** dole v editoru napiš `py "C:\cesta\k\do_unrealu\importuj.py"` se svou skutečnou cestou. |
| „Nenašel jsem data“ | Složky `do_unrealu` a `vystup` nejsou vedle sebe. Rozbal ZIP znovu celý. |
| Obraz je první minuty tmavý, šedý nebo se seká | Unreal připravuje materiály. Počkej, až dole vpravo zmizí počítadlo. |
| Chceš import zopakovat | Spusť skript znovu. Své objekty nahradí, tvoje i auto nechá být. |

## Co v mapě zatím není

Chybí doprava i lidé, značky, semafory a lavičky. Na mostech nejsou zvednuté chodníky.

Tvary domů a poloha stromů odpovídají skutečnosti. Barvy domů, okna, obchody, druhy stromů, přechody a čáry na silnicích jsou vymyšlené, šířky silnic odhadnuté.
