# Grand Tour CZ

Hra ve stylu GTA zasazená do skutečné České republiky, postavená z otevřených dat v Unreal Engine 5.9.

Kde projekt je a co následuje, najdeš v [PROJECT_STATUS.md](PROJECT_STATUS.md).

## Co už tu je

Nástroj, který z veřejných dat připraví mapu pro Unreal. Terén přitom srovná pod silnicemi a napojí na mosty, aby se po něm dalo jezdit. Mapa se skládá ze čtverců 1008 × 1008 m, které na sebe navazují beze švů. Dnes jich je 171 a pokrývají celou Plzeň v hranicích města. Které čtverce mapa má, říká `mapa.json`. V repozitáři jsou hotová data jen pro centrum, ostatní vyrobí skript.

Každý čtverec má ve složce `vystup/` svou složku. Centrum je `plzen_centrum`, ostatní se jmenují podle světové strany a pořadí: `plzen_v1` leží jeden čtverec na východ, `plzen_z1_j1` jeden na západ a jeden na jih.

| Soubor ve složce čtverce | Co obsahuje |
|---|---|
| `teren_x0_y0.png` | výšková mapa pro ruční založení terénu typu Landscape, 1009 × 1009 bodů po 1 m |
| `teren.glb` | zem rozřezaná podle povrchů: vozovky, chodníky s obrubníky, dlažba, tráva, voda, 16 bloků |
| `znaceni.glb` | přechody, stopčáry, dělicí čáry, šipky a parkovací stání podle dat města, železniční koleje a koleje, po kterých jezdí tramvaje, asfalt na mostech; tenká vrstva bez kolizí |
| `budovy.glb` | budovy s českými fasádami a střechami, mosty a zdi, 16 bloků |
| `../tramvaj/` | model tramvaje, nápisy na displeje a zvuky |
| `../niceni/` | kostka, úlomky, prach a zvuky k ničení památek |
| `../pamatky/` | ručně modelované památky (zatím katedrála i s vnitřkem), tvar na narážení a obrázky povrchů |
| `stromy.json` | poloha, druh, výška a šířka koruny každého stromu a keře |
| `znacky.glb` | dopravní značky a tabule podle dat města, i s nápisy |
| `vybaveni.json` | poloha a natočení každé lampy, lavičky, koše a zaparkovaného auta |
| `provoz.json`, `provoz.bin` | jen v centru: jízdní pruhy, průjezdy křižovatkami, přednosti, přechody, trasy chodců a okruhy tramvají celé mapy; dlouhé seznamy jsou v druhém souboru a čte je `provoz/data.py` |
| `dalka.glb`, `dalka.png` | zjednodušený čtverec, který je vidět z dálky, než se načte podrobný |
| `unreal_import.json` | očekávané rozměry a výšky, podle kterých import kontroluje sám sebe |
| `ortofoto_x0_y0.jpg` | letecký snímek, podle kterého se pozná tráva a štěrk (ve hře vidět není) |
| `popis_dlazdice.json` | souhrn a výsledky kontrol |

## Import do Unrealu

Postup krok za krokem je v [do_unrealu/NAVOD.md](do_unrealu/NAVOD.md).

## Postava

Postavu, její kostru, látky a pohyby (stání, chůze, běh, skok, nastupování a řízení) vyrobí Blender, hotové soubory jsou ve `vystup/postava/`:

```bash
blender --background --factory-startup --python postava/clovek.py
```

Do Unrealu ji i s ovládáním a ukazatelem rychlosti přidá skript `do_unrealu/hrac.py`. Ovládání: W A S D běh, levý Ctrl chůze, mezerník skok, myš kamera. V projektu není nic ze šablon Unrealu, všechny modely a Blueprinty jsou vlastní.

## Auto

Radbuza je smyšlené české auto. Model vyrobí Blender (vyzkoušeno na 5.3), hotové soubory jsou ve `vystup/auta/radbuza/`:

```bash
blender --background --factory-startup --python auta/radbuza.py
python auta/zvuky.py
```

Druhý skript spočítá zvuky motoru, startéru, dveří, projíždějících aut, klaksonu a nárazu do `vystup/auta/zvuky/` (žádné nahrávky), s `--ukazka SOUBOR.wav` přidá krátkou jízdu na poslech. Pohyb nastupování je spočítaný přesně na dveře a volant Radbuzy: když se změní jejich rozměry, pusť po `radbuza.py` i `postava/clovek.py`.

Do Unrealu ho postaví skript `do_unrealu/auto.py`, spouští se po `hrac.py` stejně jako import mapy. Ciferník rychloměru kreslí `python auta/ukazatel.py`. V projektu musí být zapnutý plugin ChaosVehiclesPlugin. Ovládání: E nastoupit a vystoupit (postava si ke dveřím dojde sama), W/S plyn a brzda, A/D řízení, mezerník ruční brzda, Tab kamera, L světla, Backspace postaví auto zpátky na kola.

## Fasády a stromy

Obrázky fasád a střech jsou ve `vystup/fasady/`, modely stromů ve `vystup/stromy/`. Obojí je vlastní, bez cizích fotek a modelů. Obrázky fasád vyrobí Blender a druhý skript je poskládá:

```bash
blender --background --factory-startup --python fasady/atlas.py
python fasady/povrchy.py
```

Modely stromů vyrobí `python stromy/modely.py`, příprava mapy ho pouští sama. Poloha a výška stromů jsou z měření ČÚZK (rozdíl povrchu a terénu), druhy stromů jsou odhad. Vzhled fasád je také vymyšlený: skutečný je tvar domu, ne jeho barva, okna ani obchody.

## Památky

Významné stavby nejsou jen hrubé tvary z modelu města, ale vlastní podrobné modely. První je katedrála sv. Bartoloměje, dá se do ní i vejít. Vyrobí ji skript, příprava mapy ho pouští sama:

```bash
python pamatky/katedrala.py
```

Půdorys, střechy a výška věže sedí na model města a měření ČÚZK. Okna, římsy, opěráky a portály jsou rozměřené podle půdorysů a fotek s přesností odhadem 2 až 3 decimetry, drobné tesané kusy jsou vymodelované podle vzhledu. Uvnitř sedí na půdorysy a fotky rozvržení, sloupy, klenby, okna, oltáře, kruchta a kazatelna. Sochy, řezby a vzory vitráží jsou zjednodušené, vnitřky dvou předsíní a věže jsou zčásti odhad. Fotky sloužily jen jako předloha, ve hře žádná není. Kdo je vyfotil a pod jakou licencí, je v [pamatky/zdroje.json](pamatky/zdroje.json).

## Zem

Kde je vozovka, park, voda, parkoviště nebo koleje, říká ZABAGED, trávu a štěrk mezi nimi pozná skript z leteckého snímku. Vozovky leží přesně ve výšce srovnaného terénu, chodníky jsou o 10 cm výš a u přechodů, vjezdů a mostů se snižují. Hladina řek je rovná. Obrázky povrchů jsou ve `vystup/zem/`, jsou vlastní, bez cizích fotek, a vyrobí je `python zem/povrchy.py` (příprava mapy ho pouští sama).

Přechody, stopčáry, dělicí a krajní čáry, šikmé pruhy, žluté čáry, parkovací stání a část šipek jsou z otevřených dat města Plzně. Co v datech chybí, je doplněné ručně podle leteckého snímku ČÚZK (v `pilot.json`): pět přechodů, směr a druh zbylých šipek, řady stání na devíti parkovištích, pět jednosměrných úseků, jeden kruhový objezd, jeden dělicí ostrůvek a kus chodníku. Kde město čáru nevede, ve hře není.

Šířky vozovek v centru jsou skutečné tam, kde je dokazují čáry, přechody, šipky a vyznačená stání z dat města nebo letecký snímek ČÚZK (`pipeline/sirky.py`). Ulice bez značení, hlavně v historickém centru, mají šířku odhadnutou podle typu ulice. Kolem centra jsou hrany vozovek a chodníků zaměřené, bere je z Digitální technické mapy Plzeňského kraje `pipeline/technicka_mapa.py`. Odhad jsou i místa k parkování u obrubníku bez čar a druhy dlažby.

## Lampy, značky, lavičky a zaparkovaná auta

Polohy lamp a značek a nápisy na značkách jsou z otevřených dat města Plzně. Když by sloupek vyšel do vozovky nebo do zdi, skript ho posune na nejbližší volné místo na chodníku, nejvýš asi o 4 metry. Jména firem na tabulkách nahrazuje obecným nápisem. Odhad jsou druhy lamp, natočení značek (data ho neobsahují, počítá se ze směru jízdy), všechny lavičky a koše a to, na kterých parkovacích místech zrovna stojí auto.

Modely jsou vlastní a hotové soubory jsou ve `vystup/ulice/`. Lampy, lavičky a koše vyrobí `python ulice/modely.py`, značky nakreslí `ulice/znacky.py` (oboje pouští příprava mapy sama). Zaparkovaná auta vznikají z Radbuzy v Blenderu ve čtyřech karoseriích, po změně Radbuzy je proto vyrob znovu:

```bash
blender --background --factory-startup --python ulice/auta.py
```

## Doprava a chodci

Po ulicích jezdí auta a chodí lidé. Kudy, počítá příprava mapy (`pipeline/doprava.py` a `pipeline/chodci.py`) ze silnic, značek, čar na vozovce a chodníků. Pruhy, přednosti a trasy chodců jsou proto odhad, ale auta zastavují před skutečnými stopčárami a kde to šířka vozovky dovolí, drží se mezi skutečnými čarami.

Semafory pro auta a pro chodce má 93 křižovatek. Že tam ve skutečnosti jsou, je z otevřených dat Plzně (dopravní detektory s číslem křižovatky). Odhad jsou časy zelené a červené, místa sloupků a to, které přechody mají vlastní světla. Modely vyrobí `python ulice/semafory.py`, příprava mapy ho pouští sama.

Jak se auta a lidé chovají, je v jediném souboru `provoz/logika.py`. Do Unrealu ho převede skript `do_unrealu/doprava.py`, který se spouští po `auto.py`. Stejný soubor se dá vyzkoušet i bez Unrealu:

```bash
python testy/test_provozu.py --minut 3
python testy/test_provozu.py --minut 3 --semafory --seminko 0
```

Druhý příkaz postaví hráče k jedné z křižovatek se semafory, číslo vybírá kterou (od nuly). Zkouška hlídá i to, že nikdo nejede ani nejde na červenou, že auta zastaví před skutečnou stopčárou a že se nic nezasekne.

Osm různých chodců vyrobí Blender z hráčovy postavy, hotové soubory jsou ve `vystup/postava/chodci/`:

```bash
blender --background --factory-startup --python postava/chodci.py
```

## Tramvaje

Linky 1, 2 a 4 jezdí po skutečných kolejích a staví ve skutečných zastávkách. Pořadí zastávek a to, jak často která linka v kterou hodinu jede, je z jízdního řádu Plzeňských městských dopravních podniků. Interval se ve hře odměřuje ve skutečných minutách. Odhad jsou rychlosti, doba stání, místa trolejových sloupů a to, kterými světly na křižovatce se tramvaj řídí.

Vůz je smyšlený, vlastní návrh bez značek a log. Model a zvuky vyrobí dva skripty, příprava mapy je pouští sama:

```bash
python tramvaj/vuz.py
python tramvaj/zvuky.py
```

Do Unrealu tramvaje staví `do_unrealu/doprava.py` spolu s auty. Auta je na kolejích pouštějí. Provoz kolem kolejí se dá vyzkoušet i bez Unrealu:

```bash
python testy/test_provozu.py --minut 3 --u-koleji --seminko 1
```

## Den a noc

Střídání dne a noci přidá skript `do_unrealu/noc.py`, spouští se po `doprava.py`. Po něm už jdou jen `do_unrealu/interiery.py`, který přidá dveře a světla uvnitř katedrály, a `do_unrealu/niceni.py` (viz Ničení). Slunce jde po obloze jako v Plzni začátkem května, po setmění se rozsvítí lampy, okna, výklady a světla aut. Celý den trvá 48 minut, podržením klávesy N čas běží rychleji.

Kde lampy stojí, je z otevřených dat města. Barva a síla světla jsou odhad, stejně jako to, která okna zrovna svítí.

## Ničení

Katedrála se dá poničit. Vitráže se tříští, lavice, dveře, sochy, lustry i oltáře se rozpadají a ze zdí po tvrdém nárazu odletují kusy kamene. Stavba sama stojí dál. Pěšky se levým tlačítkem myši hází dlažební kostka tam, kam míří tečka uprostřed obrazu, víc škody nadělá auto.

Rozbíjení počítá fyzika Unrealu, kusy k němu připraví skript `do_unrealu/niceni.py` z modelů stavby. Kostku, úlomky a prach vyrobí `python niceni/modely.py`, zvuky `python niceni/zvuky.py`, hotové jsou ve `vystup/niceni/`. Všechno je vlastní, bez cizích modelů a nahrávek. Rozbité kusy po chvíli zmizí a s novým spuštěním hry je všechno zase celé.

## Prohlížení

Stáhni si projekt a dvojklikem otevři `nahled/index.html`. Potřebuješ jen prohlížeč a internet.

## Nová příprava dat

Potřebuješ Python 3.12 nebo novější (naposledy vyzkoušeno na 3.15). Poprvé nainstaluj knihovny:

```bash
pip install -r requirements.txt
```

Pak stačí jeden příkaz:

```bash
python priprav_mapu.py
```

Skript data stáhne, převede, zkontroluje a obnoví náhled centra. Několik čtverců počítá zároveň. Celé město (171 čtverců) trvá na Jendově počítači asi hodinu a čtvrt a je k tomu potřeba asi 40 GB volné paměti a 90 GB na disku. Na konci vypíše u každé kontroly OK, nebo CHYBA. Co už jednou stáhl, podruhé nestahuje. Další čtverec se přidá do `mapa.json`, ruční opravy centra jsou v `pilot.json` a ostatních čtverců ve složce `ctverce/`. Budovy se zatím umí načíst jen pro Plzeň.

Když se měnila jen část přípravy, stačí `python priprav_mapu.py --od druha` (značení, zem, domy, lampy), nebo `--od provoz` (doprava a chodci).

Importní skript se dá zkontrolovat i bez Unrealu. Zkouška bere i sousední čtverec `plzen_v1`, který v repozitáři není, takže napřed musí proběhnout `priprav_mapu.py`:

```bash
python testy/test_importu.py
```

## Zdroje dat

- Terén (DMR 5G), povrch (DMP OK), ortofoto a ZABAGED: © ČÚZK, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.cs). Terén je pod silnicemi, u mostů a v řekách upravený.
- Hrany vozovek, chodníků a dalších ploch mimo centrum: Digitální technická mapa Plzeňského kraje, veřejná část vydaná jako otevřená data v [Digitální mapě veřejné správy](https://cuzk.gov.cz/dmvs), stav k 30. 11. 2026. Ve hře jsou upravené.
- 3D model budov 2024: [město Plzeň, otevřená data](https://opendata.plzen.eu/public/opendata/detail/238)
- Lampy, dopravní značky a semafory: [světelná místa](https://opendata.plzen.eu/public/opendata/detail/130) a [svislé dopravní značení](https://opendata.plzen.eu/public/opendata/detail/6), křižovatky se semafory: [dopravní detektory](https://opendata.plzen.eu/public/opendata/detail/162), město Plzeň, otevřená data. Město upozorňuje, že u silnic I. až III. třídy nemusí být značky aktuální.
- Přechody, stopčáry a další čáry na silnicích: [vodorovné dopravní značení](https://opendata.plzen.eu/public/opendata/detail/258), město Plzeň, otevřená data.
- Tramvajové linky, zastávky a intervaly: [jízdní řády ve formátu GTFS](https://jizdnirady.pmdp.cz/jr/gtfs), Plzeňské městské dopravní podniky, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.cs). Ve hře jsou upravené.
- Předlohy pro památky: fotky a půdorysy z [Wikimedia Commons](https://commons.wikimedia.org) (licence CC BY a CC BY-SA) a bakalářská práce Karla Ďurži o stavebním vývoji kostela sv. Bartoloměje (Univerzita Karlova, 2012). Úplný seznam s autory je v [pamatky/zdroje.json](pamatky/zdroje.json).
- Korekční mřížka pro převod souřadnic: ČÚZK přes [cdn.proj.org](https://cdn.proj.org), CC BY 4.0

Uvedení ČÚZK jako zdroje je podmínka licence a musí být i v titulcích hry.
