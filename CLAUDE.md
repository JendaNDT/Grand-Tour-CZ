# Grand Tour CZ: pokyny pro Claude

Hra ve stylu GTA ve skutečné České republice, Unreal Engine 5.9. Stav, další krok a důvody rozhodnutí jsou v `PROJECT_STATUS.md`, přečti ho jako první a po větší změně ho aktualizuj.

## Komunikace

- Česky, tykej, oslovuj Jendo. Neumí programovat: co jde, udělej za něj, a když musí něco kliknout, popiš přesně kam.
- Rád si věci ověřuje. Rozlišuj, co je změřené nebo vyzkoušené a co je jen odhad.

## Příkazy

- `pip install -r requirements.txt` a `python priprav_mapu.py`: stáhne data, připraví mapu a zkontroluje ji (Python 3.12 nebo novější, naposledy vyzkoušeno na 3.15)
- `python testy/test_provozu.py --minut 3`: zkouška dopravy a chodců bez Unrealu
- `python testy/test_importu.py`: zkouška importního skriptu bez Unrealu (asi minuta). Nepouštěj ji zároveň se skutečným importem, obojí zapisuje do `do_unrealu/posledni_import.txt`. Výsledek ze zkoušky má na druhém řádku „napodobenina“

## Import do Unrealu na Jendově počítači

Ruční postup je v `do_unrealu/NAVOD.md`. Když běžíš přímo na počítači s Unrealem, udělej ho za Jendu:

1. **Najdi engine a projekt.** Instalace z Launcheru bývá na Windows v `C:\Program Files\Epic Games\UE_5.9`, přesnou cestu má `C:\ProgramData\Epic\UnrealEngineLauncher\LauncherInstalled.dat`. Zjisti, který `.uproject` je otevřený. Když jich je víc, zeptej se, do kterého importovat. Když žádný není, nech Jendu založit prázdný projekt **Games > Blank > Blueprint** a zapnout v něm ChaosVehiclesPlugin.
2. **Spusť ho v otevřeném editoru** (takhle prošel 24. 12. 2026). Unreal MCP běží na `http://127.0.0.1:8000/mcp` a v 5.9 je zapnutý rovnou, stejně jako plugin All Toolsets, který zapíná i Python. `.uproject` se proto upravovat nemusí. Přes `call_tool` zavolej `execute_python` ze sady `editor_toolset.toolsets.python_scripting.PythonScriptingTools` s kódem, který spustí `do_unrealu/importuj.py` přes `runpy.run_path`:
   - Začni řádkem `await asyncio.sleep(0)`, jinak se celý import zabalí do jedné vratné operace.
   - Skript na konci ukáže okno a čeká na potvrzení. Buď ho potvrdí Jenda, nebo po dobu běhu nahraď `unreal.EditorDialog` třídou, která `show_message` jen zapíše do logu.
   - Po importu editor ještě chvíli kontroluje uložené soubory a další volání odmítne hláškou „slow task“. Nic se tím nepokazí, chvíli počkej a `doprava.py` pusť znovu.
3. **Když MCP neběží, použij příkazovou řádku.** Editor nikdy nezavírej násilím. Popros Jendu, ať práci uloží a editor zavře. Zálohuj `.uproject` a v poli `Plugins` zapni `PythonScriptPlugin` a `EditorScriptingUtilities`. Pak spusť:

   ```
   UnrealEditor.exe "<cesta>\Projekt.uproject" -ExecutePythonScript="<cesta>\do_unrealu\importuj.py"
   ```

   Spouštěj plný editor, ne `-run=pythonscript`: skript zakládá mapu a nastavuje kameru. Na konci ukáže okno, které musí Jenda potvrdit. Pokud se editor potom sám zavře, otevři ho znovu s mapou `/Game/GrandTour/Mapy/plzen_centrum`.
4. **Zkontroluj výsledek** v `do_unrealu/posledni_import.txt`. První řádek má být „Mapa je hotová“.

Skript ve skutečném editoru 5.9 prošel přes MCP bez úprav. Cesta přes příkazovou řádku (krok 3) zatím vyzkoušená není. Po každé úpravě skriptu pusť i `testy/test_importu.py`. Model bloku, který v nové mapě není, import sám smaže (`zrusene`). Po změně terénu nebo mostů nech ve spuštěné hře postavu přejít konce mostů: zaseknutí o hranu kontroly v Pythonu neodhalí.

## Postava, auto a zkoušky ve hře

- **Jen vlastní modely:** postavy, auta ani jiný obsah ze šablon a ukázek Epicu do projektu nepatří. Z Unrealu se používá jen engine a jeho pluginy. Když by se cizí obsah hodil, nejdřív se Jendy zeptej.
- Pořadí v editoru: `importuj.py` (mapa) → `hrac.py` (postava, ovládání, ukazatel rychlosti, pravidla hry, úvodní mapa) → `auto.py`. Společné nástroje mají v `stavebnice.py`. Všechny jdou pouštět opakovaně, výsledky jsou v `do_unrealu/posledni_*.txt`.
- Postava: `blender --background --factory-startup --python postava/clovek.py` (12 s), s `-- --obrazky SLOŽKA` ji i vykreslí. Rychlost chůze a běhu musí být stejná v `clovek.py` i v `hrac.py`, jinak podkluzují nohy. Ciferník rychloměru kreslí `python auta/ukazatel.py`.
- Pořadí při změně auta nebo postavy: `auta/radbuza.py` (zapíše `mista.json`) → `postava/clovek.py` (pohyb nastupování, `nastup.json`) → `hrac.py` → `auto.py`. Pohyb nastupování je spočítaný na dveře, sedadlo a volant Radbuzy, po změně jejich rozměrů proto pusť oba skripty v Blenderu. Náhled: `clovek.py -- --obrazky SLOŽKA --jen nastup`.
- Zvuky auta: `python auta/zvuky.py` (1 s), s `--ukazka SOUBOR.wav` udělá i jízdu na poslech. Otáčky smyček musí být stejné v `zvuky.py` (`OTACKY`) i v `auto.py` (`ZVUK_OTACKY`).
- Nastupování řídí `AC_Nastupovani` (stavy 0 až 4 jsou popsané v `nastupovani()` v `auto.py`). Zkouška ve hře čeká, až je `Stav` 3 (řídí) nebo 0 (venku), po stisku E to trvá několik vteřin.
- Model auta: `blender --background --factory-startup --python auta/radbuza.py` (Blender je v `C:\Program Files\Blender Foundation\Blender 5.3`), s `-- --obrazky SLOŽKA` ho i vykreslí. Pak pusť `do_unrealu/auto.py` v editoru, výsledek je v `do_unrealu/posledni_auto.txt`.
- `auto.py` auto v mapě vymění za nové na stejném místě: postavený kus si jinak pamatuje staré nastavení. Zkušební auta proto nikdy nenechávej v mapě, kterou pak skript uloží.
- Mazání assetů přes `delete_directory` je u stovek souborů neúměrně pomalé. Rychlejší je smazat na disku to, co editor nedrží, a přes editor jen zbytek.
- Větší změny zkoušej v kopii projektu (`git clone` složky `GrandTourCZ` do dočasné složky), ne v Jendově otevřeném editoru. Skript bez okna pustí `UnrealEditor-Cmd.exe <projekt> -run=pythonscript -script=<soubor> -AllowCommandletRendering -unattended`, hru `UnrealEditor.exe <projekt> -RenderOffscreen -unattended -ExecCmds="py <soubor>"`. Klávesy ve hře mačká konzolový příkaz `Input.+key W 1` a `Input.-key W`.
- Projekt `GrandTourCZ` má vlastní místní Git. Před změnou a po ní v něm udělej commit, do veřejného repozitáře ho neposílej. `origin` je soukromý repozitář `JendaNDT/GrandTourCZ`: musí zůstat soukromý a posílá se do něj jen na Jendův pokyn.

## Doprava a chodci

- Pořadí v editoru: `importuj.py` → `hrac.py` → `auto.py` → `doprava.py` (asi minuta, výsledek je v `do_unrealu/posledni_doprava.txt`) → `noc.py` → `interiery.py` (vteřina, výsledek je v `do_unrealu/posledni_interiery.txt`) → `niceni.py` (deset vteřin, poprvé asi čtyři minuty, výsledek je v `do_unrealu/posledni_niceni.txt`). Po každé nové přípravě mapy pusť `doprava.py`, `noc.py`, `interiery.py` i `niceni.py` znovu, trasy a místa lamp si ukládají do Blueprintů a import dveře, světla a rozbitné kusy uvnitř staveb uklidí.
- Pravidla provozu jsou jen v `provoz/logika.py`. `do_unrealu/preklad.py` je překládá do Blueprintu a umí jen část Pythonu (popsaná je v `provoz/jazyk.py`), počáteční hodnoty jsou v `provoz/vychozi.py`. Blueprint nerozlišuje velikost písmen, na to pozor u jmen. Jedna proměnná nesmí mít v téže funkci jednou celé a podruhé desetinné číslo: zkouška provozu to neodhalí, až `doprava.py` v editoru.
- Po každé změně pravidel nebo tras pusť `python testy/test_provozu.py --minut 3 --seminko 1` s několika různými semínky zároveň, jednou i s `--bourat` (hráč naráží do aut) a s `--bez-hrace`. U semaforů se provoz sejde s `--semafory`, semínko 0 až 5 vybírá křižovatku, pusť všech šest.
- Trasy počítají `pipeline/doprava.py` (pruhy, křižovatky, přednosti) a `pipeline/chodci.py` (okruhy po chodnících), do `provoz.json` je zapisuje `pipeline/provoz.py`. Tenký sloup se v mapě překážek po 25 cm snadno ztratí, hlídá to kontrola „Trasy chodců přes stromy a sloupy“.
- Semafory: které křižovatky je mají, říkají dopravní detektory z otevřených dat Plzně. Fáze a časy počítá `_semafory` v `pipeline/doprava.py` (časy jsou nahoře v souboru), sloupky staví `postav_semafory` v `pipeline/vybaveni.py`, chodce k nim posílá `_pres_semafory` v `pipeline/chodci.py`. Ve hře je přepíná `prepni_semafory` v `provoz/logika.py`.
- Ulice, které vedou nad sebou (mosty), rozlišuje doprava podle výšky (`_vys`, `PATRO`). Nové porovnávání pruhů podle vzdálenosti proto vždycky doplň i o `_nad_sebou`.
- Směr provozu hlídá kontrola „Šipky proti směru jízdy“. Když neprojde, podívej se na snímek: většinou je ulice jednosměrná a data to neříkají.
- Jízdní pruh končí u skutečné stopčáry (`_u_stopcary` v `pipeline/doprava.py`), zbytek ulice až do křižovatky patří k průjezdu. Kde auta u čar zastaví, hlídá kontrola „Stopčáry, před kterými auta nezastaví“ a za jízdy `testy/test_provozu.py` podle pole `Stopcary` v `provoz.json`, které hra nepoužívá.
- Stavy světel jsou 1 červená, 2 červená a žlutá, 3 zelená, 4 žlutá. `BP_Provoz` je posílá do materiálu `M_Semafor` jako číslo 0 u každého sloupku (Custom Primitive Data), jas je `ZARE` v `do_unrealu/doprava.py`. Barvy a jas posuzuj pohledem hráče (`HighResShot`, kameru nastaví `set_view_target_with_blend`), fotka z vedlejší kamery (SceneCapture) je přesvícená a červená v ní vypadá žlutě.
- Chodci se ve hře objevují nejblíž asi 48 m od hráče a mimo jeho pohled. K semaforu proto dojdou až po půl minutě, zkouška ve hře musí trvat aspoň minutu a půl.
- Chodci: `blender --background --factory-startup --python postava/chodci.py`, po změně `postava/clovek.py` je vyrob znovu, mají stejnou kostru.
- Co se na jedoucím autě točí a svítí, je zakódované v souřadnicích obrázku (`ulice/auta.py`), rozhýbe to materiál `M_JedouciAuto` podle čísel z `BP_Provoz`.
- Chodci, na které hráč nevidí, nemají schválně spočítaný pohyb. Na fotkách z vedlejší kamery (SceneCapture) proto vypadají, že kloužou: chůzi zkoušej pohledem hráče.
- Zkušební editor s `-nosound` nehraje žádný zvuk, `is_playing` tam vyjde vždy ne.

## Den a noc

- `do_unrealu/noc.py` (3 s, výsledek je v `do_unrealu/posledni_noc.txt`) staví `BP_Obloha`: slunce, měsíc, hvězdy, noční expozici a světla lamp. Pouští se až po `doprava.py`. Rychlost času, začátek hry, podíl svítících oken a jas měsíce jsou nahoře v souboru.
- Denní dobu si všechno předává přes `MPC_Obloha` (`do_unrealu/denni_doba.py`): `Noc`, `Den`, `Lampy`, `Okna`, `Vylohy`, `Cas`, `Hodiny`. Výchozí hodnoty jsou den. Hotové číslo v ní nemaž ani nezakládej znovu, materiály by ho přestaly vidět.
- Jak která lampa svítí, je v `ulice/modely.py` (`m.sviti`), do Unrealu to jde přes `ulice.json`: po změně stačí `python ulice/modely.py` a `noc.py`. Jas oken a skla lamp je nahoře u `_svit_oken` v `do_unrealu/vzhled.py`, mění ho až `importuj.py`.
- Která okna smí svítit a jak, kreslí `SVIT` ve `fasady/atlas.py` do `T_fasada_Svit.png`. Číslo okna (0 až 254, 255 nikdy) zapisuje `pipeline/fasady.py` do průhlednosti barvy bodů.
- Ve hře se čas nastaví proměnnou `Cas` u `BP_Obloha`. Po skoku v čase počkej aspoň 4 vteřiny, než se přizpůsobí obloha, odrazy a oko, jinak je fotka přesvícená.
- SpotLight je v Unrealu sám od sebe otočený o −90°, a proto má `BP_Lampa` natočení dílu vynulované. Bez toho svítí všechny lampy vodorovně do zdí.
- Plynulost měř, jen když neběží jiný editor: dva se o grafickou kartu dělí a čísla vyjdou třikrát horší.

## Památky

- Významné stavby se modelují ručně skriptem ve složce `pamatky/` a na mapě nahradí hrubý tvar z modelu města. Zatím je hotová katedrála: vnějšek je v `pamatky/katedrala.py`, zdi, klenby a podlahy uvnitř v `katedrala_vnitrek.py`, oltáře, lavice, sochy a světla v `katedrala_vybaveni.py`. Společné kamenické nástroje jsou v `kamenik.py`, obrázky povrchů v `povrchy.py`. Příprava mapy obojí pouští sama, zvlášť jde `python pamatky/katedrala.py` (asi 10 s, i s vnitřkem) a `python pamatky/povrchy.py` (asi půl minuty).
- Nová památka: vlastní skript se stejnými výstupy (`KDE`, `VYSTUP`, `hlavni`) a řádek ve `STAVBY` v `pipeline/pamatky.py`. Který dům z modelu města nahrazuje, říká `objekt` v `KDE`.
- Fotky jsou jen předloha: do obrázků ani do modelů nepatří, zůstávají v `data/pamatky`. Autora, licenci a odkaz každé použité fotky zapiš do `pamatky/zdroje.json`.
- Výšky v `katedrala.py` jsou většinou kresebné, s nulou u dlažby. Na skutečné je převádějí tabulky `VYSKY_HALY` a `VYSKY_VYCHODU` a funkce `H` a `VY`, protože základ z dat města leží 2 až 3 m pod dlažbou.
- Vnitřek má výšky skutečné, s nulou na podlaze lodi. Ta leží `PODLAHA` nad nulou stavby, podlahy předsíní jsou `SIN_J` a `SIN_S` a nesmí být níž než terén pod nimi (kontrola „Zem koukající z podlahy“).
- Venkovní zeď je vidět jen z líce. Kde se skrz ni zevnitř prochází, musí v ní být díra, jinak průchod z druhé strany zakryje. Hlídá to kontrola „Průchody zakryté zdí“, nový průchod dopiš do `PRUHLEDY` a `PROJIT` v `katedrala_vnitrek.py`.
- Dveře, světla a přizpůsobení oka uvnitř staveb dělá `do_unrealu/interiery.py`: `BP_Dvere` se otevře, když je hráč do 4 m, `BP_Svetlo` svítí jen do 60 m od hráče, `BP_Oko` mění expozici v místnosti. Barvu a jas vitráží má `VITRAZE` v `do_unrealu/pamatky.py`.
- Naráží se do zvláštního neviditelného tvaru (`kolize()`). Když přibude předsíň, schod nebo podstavec, doplň ho i tam: hlídá to kontrola „Zdi, do kterých nejde narazit“. Schod tam patří ve skutečné výšce, ne jako zeď.
- Obrázky povrchů jsou šedé, barvu dávají body modelu (`BARVY`). Barvy porovnávej s fotkou až ve hře pohledem hráče.
- Materiály, noční nasvícení (`NASVICENI`, `REFLEKTORY`) a hodiny, které jdou podle času ve hře, má `do_unrealu/pamatky.py`. Reflektory si počítá materiál, skutečná světla to nejsou.

## Ničení

- `do_unrealu/niceni.py` nahradí okna, vybavení a dveře památek rozbitnými kusy (Chaos Geometry Collection) a do stavby dá `BP_Zed`, ze které po tvrdém nárazu odletí kámen. Stavba sama nespadne. Kostky, úlomky a prach vyrábí `python niceni/modely.py`, zvuky `python niceni/zvuky.py` (oboje pár vteřin, příprava mapy je nepouští).
- Jak se co rozpadá a co vydrží, je v tabulce `KUSY` v `niceni.py`. Nový druh vybavení do ní dopiš, jinak zůstane nerozbitný. Dělí se jen to, co se změnilo (otisk modelu a postupu), po změně postupu se dělí znovu všechna okna (`okno`) nebo všechno vybavení (`rozdel`, `drobne_k_deskam`), po změně `sloz` obojí. Volání přes MCP mezitím skončí chybou, skript ale doběhne: počkej na `posledni_niceni.txt`.
- Úlomků má být málo a žádné příliš lehké. Hromada usne jen celá najednou a půlkilové řezby pod osmdesátikilovými deskami se chvějí pořád. Řezby lehčí než `DROBNE` proto zůstanou na své desce a úzké odřezky se spojí se sousedem, lavice se rozpadne nejvýš na 27 kusů. Usínání řídí `KLID`, meze si Unreal pamatuje od začátku hry, změna za běhu nic neukáže. Auto, které na hromadě stojí, ji drží vzhůru, to je v pořádku.
- Nezapínej `p.Chaos.Solver.Sleep.PartialIslandSleep`, za běhu shodí editor.
- Vybavení se nesmí překrývat ani stát ve zdi: po rozbití se kusy vytlačují a fyzika se neuklidní. Hlídá to kontrola „Vybavení, které stojí v sobě“. Rozměry v `OBRYSY` musí sedět s modelem.
- Co drží ve zdi nebo v podlaze (dveře, oltáře, mříže), je pro fyziku až do rozbití nehybné. Auto to proto rozbije už půl metru před nárazníkem (`AC_Naraznik`, meze v `NARAZ`), jinak by o dveře ztratilo skoro všechnu rychlost.
- `niceni.py` přidává součást i postavě (`AC_Hazeni`) a autu (`AC_Naraznik`). Po každém `hrac.py` a `auto.py` ho proto pusť znovu.
- Změnu ve `niceni.py` zkoušej i po čerstvém `interiery.py`, ne jen opakovaným spuštěním: napodruhé už jsou původní dveře skryté a chyba v zavěšení se neukáže.
- Pod podlahami leží neviditelné bloky (`podlozi` v `katedrala_vnitrek.py`, `BP_Podlozi`), jinak rychlé úlomky podlahou propadnou a padají do nekonečna.
- Nastavení součásti herce v mapě měň s `PropertyAccessChangeNotifyMode.NEVER` a součást si pokaždé znovu načti, jinak se neudrží. Hlídá to `_zkontroluj_kusy`.
- Zkouška ve hře: kostku hodí konzolový příkaz `Input.+key LeftMouseButton 1`, zda se kus rozbil, řekne `is_root_broken()`. V okamžiku nárazu nefoť, `HighResShot` hru na čtvrt vteřiny zastaví a náraz dopadne jinak.

## Fasády a stromy

- Obrázky fasád: `blender --background --factory-startup --python fasady/atlas.py` a hned po něm `python fasady/povrchy.py` (dohromady asi 30 s). Rozvržení polí v obrázku je ve `fasady/atlas.json`, co kde na domě bude, rozhoduje `pipeline/fasady.py`.
- Modely stromů: `python stromy/modely.py`. Kde stromy stojí, počítá `pipeline/stromy.py`. Materiály a rozmístění v Unrealu má `do_unrealu/vzhled.py`.
- Import mapy zkoušej v plném editoru (`UnrealEditor.exe <projekt> -RenderOffscreen -unattended -ExecCmds="py <soubor>"`). V `-run=pythonscript` chybí `StaticMeshEditorSubsystem` a import tam neprojde.

## Lampy, značky, lavičky a zaparkovaná auta

- Kde co stojí, počítá `pipeline/vybaveni.py`. Lampy a značky bere z otevřených dat Plzně, místa sloupků semaforů, lavičky, koše a obsazení parkovacích míst odhaduje. Stejné zadání dá vždy stejný výsledek.
- Modely: `python ulice/modely.py` (lampy, lavička, koš, obrázek se 64 SPZ), `ulice/znacky.py` (značky podle označení a textu, `python ulice/znacky.py SOUBOR.png` vykreslí ukázku), `ulice/semafory.py` (semafory, `python ulice/semafory.py --obrazek SOUBOR.png` vykreslí ukázku; do Unrealu je dává `doprava.py`, ne `importuj.py`). Po změně `auta/radbuza.py` pusť i `blender --background --factory-startup --python ulice/auta.py`, zaparkovaná auta jsou z ní odvozená.
- V modelech je barva v bodech a místo souřadnic obrázku drsnost a kovovost, lak má k drsnosti přičtené 2. Barvu laku a SPZ vybírá materiál podle kusu (`materialy_ulic` v `do_unrealu/vzhled.py`).
- Narážení se řídí jednoduchými tvary z `ulice.json` a `auta.json`, ne tvarem modelu. Co je nižší než 45 cm nad zemí, na to postava při chůzi sama vyleze.
- Jména skutečných firem na značkách nahrazuje `bez_firem`. Když přibude nový čtverec, projdi nápisy znovu (i kvůli registračním značkám a jménům lidí).

## Zem, obrubníky a značení

- Pořadí v `priprav_mapu.py` je důležité: `vozovky.srovnej` → `hladina.srovnej` → `povrchy.urci` (co kde leží) → `vozovky.dorovnej` (výška rozšířených vozovek) → `Znaceni` (u přechodů snižuje obrubníky, proto před zemí) → `Zem` (rozřezaná síť a výšky) → domy, památky, stromy, vybavení ulic, doprava a chodci, kontrola.
- Obrázky povrchů: `python zem/povrchy.py` (4 s). Barvy povrchů jsou v `POVRCHY` v `pipeline/povrchy.py`, výška obrubníku nahoře v `pipeline/zem.py`, materiály v Unrealu dělá `materialy_zeme` v `do_unrealu/vzhled.py`.
- Vodorovné značení čte `pipeline/vodorovne.py` z otevřených dat Plzně (sada 258), kreslí ho `pipeline/znaceni.py`. Kde město čáru nevede, nic se nekreslí. Co v datech chybí a je na snímku ČÚZK, patří do `pilot.json`: zebry do `prechody`, šipky bez směru do `sipky`, řady stání na parkovištích do `stani`, jednosměrky a středy objezdů bez značky C1 do `smery`.
- Vyznačená parkovací stání skládá `pipeline/parkovani.py`: město vede jen čáru u obrubníku a druh řady (podélná, kolmá, šikmá), příčky a obrysy stání se z ní dopočítají. Povrch pod nimi dělá `povrchy.urci`, auta na ně staví `vybaveni.py`. Kde se parkuje u obrubníku bez čar, je odhad a nic se tam nekreslí.
- Šířky vozovek dokazují čáry, přechody, šipky, vyznačená stání a snímek ČÚZK (`pipeline/sirky.py`), zapojuje je `povrchy.urci`. Kde nic z toho není, zůstává odhad podle typu ulice z `LINIE` v `pipeline/silnice.py`. Ostrůvek nebo kus chodníku, který vyjde jako vozovka, patří do `ostruvky` v `pilot.json`. Díry ve vozovce do 30 m² se zalijí, jen když na snímku není zřetelně tráva nebo dlažba. Po každé změně šířek projdi na snímku místa, kde je nový asfalt světlý nebo zelený.
- Rozšířenou vozovku srovná `vozovky.dorovnej` až po `povrchy.urci`: hýbe se jen terén dál od osy, u os a u mostů zůstává výška z `vozovky.srovnej`. Výšková mapa se proto ukládá až po něm.
- Když čára nesedí, porovnej ji nejdřív s ortofotem ve `vystup`, data města bývají přesná na decimetry. Co i tak padne mimo vozovku, se ořízne, krajní čáry a stopčáry se přitáhnou k obrubníku.
- Značení na vjezdech, dvorech a u nádraží, kde mapa silnici nemá, se jen nakreslí na povrch `dvur`: auta tam nejezdí.
- Vozovky musí zůstat přesně ve výšce z `vozovky.srovnej` a `vozovky.dorovnej`, zvedá se jen okolí. Značení je tenká vrstva 4 až 15 mm nad zemí bez kolizí.

## Pravidla

- Když neprojde kontrola, hledej příčinu. Limity a `TOLERANCE_CM` nezvyšuj jen proto, aby prošla.
- Nepoužívej Google Maps, Street View, Mapy.com ani lokální Hunyuan3D (důvody jsou v `PROJECT_STATUS.md`).
- ČÚZK musí být uvedený jako zdroj. Jeho servery nezatěžuj, stažená data zůstávají v `data/`.
- Repozitář je veřejný: žádné klíče, hesla ani osobní údaje.
