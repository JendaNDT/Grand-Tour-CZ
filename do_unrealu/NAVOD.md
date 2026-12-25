# Jak dostat Plzeň do Unrealu

Všechno klikáš jen jednou. Umět programovat nepotřebuješ.

## 1. Zkontroluj Unreal Engine 5.9

1. Otevři **Epic Games Launcher**, vlevo **Unreal Engine**, nahoře **Library**.
2. U **Engine Versions** má být **5.9** bez slova **Preview**. Jestli tam máš Preview, nainstaluj přes **+** ostrou verzi.
3. Klikni na šipku vedle **Launch**, vyber **Options** a zkontroluj, že je zaškrtnuté **Templates and Feature Packs**. Zakládají se z něj nové projekty, i ten prázdný.

## 2. Stáhni si mapu

1. Stáhni [ZIP s projektem](https://github.com/JendaNDT/Grand-Tour-CZ/archive/refs/heads/claude/eager-galileo-6nbfaf.zip).
2. Rozbal ho do krátké cesty bez háčků a čárek, například `C:\GrandTour`.
3. Složky `do_unrealu` a `vystup` musí zůstat vedle sebe. Skript si podle toho najde data.

## 3. Založ projekt

1. Spusť Unreal Engine 5.9 a vyber **Games** a **Blank** (prázdný projekt). Postavu, auto i ovládání si hra přinese vlastní.
2. Vyber **Blueprint**. C++ přidáme, až ho budeme potřebovat, projekt se kvůli tomu nezakládá znovu.
3. Pojmenuj ho `GrandTourCZ`, ulož také na cestu bez háčků a klikni na **Create**.

## 4. Zapni dva doplňky

1. V menu **Edit > Plugins** najdi **Python Editor Script Plugin** a zaškrtni ho.
2. Tamtéž najdi a zaškrtni **ChaosVehiclesPlugin**. Bez něj auto nejezdí.
3. Klikni na **Restart Now**. Pokud už bylo obojí zaškrtnuté, nic dalšího neřeš.

## 5. Spusť import

1. V menu **Tools** vyber **Execute Python Script…** Pokud tam není, podívej se do menu **File**.
2. Otevři soubor `importuj.py` ze složky `do_unrealu`.
3. Pokud se Unreal zeptá na uložení rozdělané práce, ulož ji.
4. Počkej, až se objeví okno s výsledkem. Editor mezitím může vypadat zamrzle.

## 6. Přidej postavu, auto, provoz a noc

Když okno hlásí **Mapa je hotová**, spusť stejným způsobem (**Tools > Execute Python Script…**) ještě čtyři soubory ze složky `do_unrealu`, v tomhle pořadí:

1. `hrac.py` přidá postavu, ovládání a ukazatel rychlosti.
2. `auto.py` přidá auto.
3. `doprava.py` přidá jedoucí auta, chodce a semafory. Trvá asi minutu a půl.
4. `noc.py` přidá střídání dne a noci a rozsvítí lampy.

Žádné okno na konci neukážou. Výsledek je v souborech `posledni_hrac.txt`, `posledni_auto.txt`, `posledni_doprava.txt` a `posledni_noc.txt` tamtéž, první řádek má být **Hráč je hotový.**, **Auto je hotové.**, **Doprava, chodci a semafory jsou hotové.** a **Den a noc jsou hotové.**

## 7. Projdi a projeď se po Plzni

Klikni nahoře na zelený trojúhelník (**Play**). Stojíš na náměstí Republiky, koukáš na katedrálu a pět metrů před tebou stojí červená Radbuza. Hru ukončíš klávesou **Esc**.

Po ulicích jezdí auta a chodí lidé. Když se autu postavíš do cesty, zastaví a po chvíli zatroubí. Na šesti křižovatkách jsou semafory a auta i lidé na nich čekají na zelenou, tebe za jízdu na červenou nikdo nepotrestá. Do aut i do lidí se dá narazit.

Hra začíná ve tři čtvrtě na čtyři odpoledne a celý den trvá 48 minut. Po západu slunce se rozsvítí lampy, okna a světla aut, Radbuza si rozsvítí sama. Když se ti nechce čekat, podrž **N**: hodina uteče za dvě vteřiny a vpravo nahoře uvidíš, kolik je.

| Klávesa pěšky | Co dělá |
|---|---|
| **W A S D** | běh, myší se otáčí kamera |
| **levý Ctrl** | drž a postava půjde krokem |
| **mezerník** | skok |
| **E** | nastoupit do auta, když stojíš u něj. Ke dveřím si postava dojde sama, druhé **E** to cestou zruší |
| **N** | drž a čas poběží rychleji, funguje i v autě |

| Klávesa v autě | Co dělá |
|---|---|
| **E** | vystoupit, když auto skoro stojí |
| **W**, **S** | plyn a brzda, vestoje couvání |
| **A**, **D** | řízení |
| **mezerník** | ruční brzda |
| **Tab** | kamera za autem, nebo zepředu bez auta v záběru |
| **L** | světla, po setmění se rozsvítí sama |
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
| Chceš mít projekt úplně bez obsahu šablon, ale zakládal jsi ho z **Third Person** | Napiš Claudovi, ať ho uklidí. Skripty ho nepotřebují. |

## Co v mapě zatím není

Chybí tramvaje a řidiči v jedoucích autech. Do zaparkovaných aut se nedá nastoupit. Na mostech nejsou zvednuté chodníky.

Tvary domů, poloha stromů, lamp a dopravních značek, přechody a čáry na silnicích a to, které křižovatky mají semafory, odpovídají skutečnosti. Barvy domů, okna, obchody, druhy stromů a lamp, barva jejich světla, lavičky, zaparkovaná auta, čáry parkovacích míst a časy semaforů jsou vymyšlené. Šířky silnic odpovídají skutečnosti tam, kde jsou na nich čáry, jinde jsou odhadnuté.
