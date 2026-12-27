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
4. V ZIPu je hotové jen centrum. Zbytek města vyrobí příkaz `python priprav_mapu.py`, postup je v `README.md` (nebo řekni Claudovi, ať to udělá). Na Jendově počítači už hotové jsou.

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
4. Počkej, až se objeví okno s výsledkem. Celá Plzeň má 171 čtverců a každý trvá minutu až dvě, v otevřeném editoru to je na celou noc a paměť při tom může dojít. Rychlejší je zavřený editor a příkaz `python do_unrealu/importuj_soubezne.py CESTA\GrandTourCZ.uproject --dalsi doprava,noc,interiery,niceni`: pustí tři neviditelné editory najednou (nebo to řekni Claudovi). Při dalším spuštění se čtverce, které se nezměnily, přeskočí.

## 6. Přidej postavu, auto, provoz, noc, dveře a ničení

Když okno hlásí **Mapa je hotová**, spusť stejným způsobem (**Tools > Execute Python Script…**) ještě šest souborů ze složky `do_unrealu`, v tomhle pořadí:

1. `hrac.py` přidá postavu, ovládání a ukazatel rychlosti.
2. `auto.py` přidá auto.
3. `doprava.py` přidá jedoucí auta, tramvaje, chodce a semafory. Trvá několik minut.
4. `noc.py` přidá střídání dne a noci a rozsvítí lampy.
5. `interiery.py` přidá katedrále dveře, které se otevírají, a světla uvnitř.
6. `niceni.py` připraví okna, lavice, sochy a dveře katedrály tak, aby se daly rozbít. Poprvé to trvá asi čtyři minuty a editor při tom vypadá zamrzle.

Žádné okno na konci neukážou. Výsledek je v souborech `posledni_hrac.txt`, `posledni_auto.txt`, `posledni_doprava.txt`, `posledni_noc.txt`, `posledni_interiery.txt` a `posledni_niceni.txt` tamtéž, první řádek má být **Hráč je hotový.**, **Auto je hotové.**, **Doprava, tramvaje, chodci a semafory jsou hotové.**, **Den a noc jsou hotové.**, **Interiéry jsou hotové.** a **Ničení je hotové.**

## 7. Projdi a projeď se po Plzni

Klikni nahoře na zelený trojúhelník (**Play**). Stojíš na náměstí Republiky, koukáš na katedrálu sv. Bartoloměje a pět metrů před tebou stojí červená Radbuza. Hodiny na věži ukazují čas ve hře a po setmění je katedrála nasvícená. Dá se do ní vejít hlavním vchodem pod věží i oběma předsíněmi ze stran, dveře se otevřou samy, když k nim dojdeš. Všechno uvnitř, okna i dveře se dají rozbít kostkou nebo autem a ze zdí po nárazu odletí kámen. S novým spuštěním hry je všechno zase celé. Hru ukončíš klávesou **Esc**.

Po ulicích jezdí auta a chodí lidé. Když se autu postavíš do cesty, zastaví a po chvíli zatroubí. Na 93 křižovatkách jsou semafory a auta i lidé na nich čekají na zelenou, tebe za jízdu na červenou nikdo nepotrestá. Do aut i do lidí se dá narazit.

Po kolejích jezdí tramvaje linek 1, 2 a 4 a staví ve svých zastávkách. Číslo linky a konečnou mají na displeji. Když tramvaji stojíš v cestě, zazvoní a zastaví. Svézt se s ní zatím nedá.

Mapa pokrývá celou Plzeň v hranicích města, od Malesic a Křimic po Koterov a od Bolevce po Litice a Černice. Čtverce kolem tebe se načítají samy, když se k nim blížíš, a do té doby na jejich místě stojí zjednodušené domy. Za hranicí města zem končí a není tam zábrana.

Hra začíná ve tři čtvrtě na čtyři odpoledne a celý den trvá 48 minut. Po západu slunce se rozsvítí lampy, okna a světla aut, Radbuza si rozsvítí sama. Když se ti nechce čekat, podrž **N**: hodina uteče za dvě vteřiny a vpravo nahoře uvidíš, kolik je.

| Klávesa pěšky | Co dělá |
|---|---|
| **W A S D** | běh, myší se otáčí kamera |
| **levý Ctrl** | drž a postava půjde krokem |
| **mezerník** | skok |
| **levé tlačítko myši** | hodí dlažební kostku tam, kam míří tečka uprostřed obrazu |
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

Dovnitř se dá jen do katedrály, a ani v ní ne na věž, na kruchtu a do sakristie. Chybí autobusy, trolejbusy a řidiči v jedoucích autech a tramvajích. Do tramvaje se nedá nastoupit. Do zaparkovaných aut se nedá nastoupit. Na mostech nejsou zvednuté chodníky.

Tvary domů, katedrála, poloha stromů, lamp a dopravních značek, přechody a čáry na silnicích a to, které křižovatky mají semafory, odpovídají skutečnosti. Barvy domů, okna, obchody, druhy stromů a lamp, barva jejich světla, lavičky, zaparkovaná auta, čáry parkovacích míst a časy semaforů jsou vymyšlené. Šířky silnic odpovídají skutečnosti tam, kde jsou na nich čáry, jinde jsou odhadnuté.
