# Grand Tour CZ – Project Status
*Naposled aktualizováno: 25. 12. 2026*

## 🎯 Co to je
Hra ve stylu GTA ve skutečné České republice, postavená z otevřených geodat.
Stack: Unreal Engine 5.9 + Unreal MCP + Claude Code, příprava dat v Pythonu, vlastní modely skriptem v Blenderu 5.3.

## ⏭️ Příští krok
**Projet se a projít mezi auty a lidmi a říct, co nesedí** (moc nebo málo aut a lidí, moc opatrní nebo moc drzí řidiči, kudy lidé chodí, jestli semafory stojí a střídají se tak, jak to znáš). Pořád čeká i názor na ulice s lampami a značkami, nastupování, zvuk motoru, jízdu a novou zem. Pak noc se svítícími lampami, semafory už svítí. Jízdu Radbuzy doladit podle Jendova pocitu, čísla pro motor, brzdy, přilnavost a kameru jsou nahoře v `do_unrealu/auto.py`.
Běží na Jendově počítači (Ryzen 9 9950X3D, RTX 5080 16 GB, 64 GB RAM, 1,33 TB volno) v projektu `GrandTourCZ` (Blueprint, bez obsahu šablon), mapa `/Game/GrandTour/Mapy/plzen_centrum`. Výsledek posledního importu je v `do_unrealu/posledni_import.txt`.

## ✅ Hotovo
- Příprava mapy jedním příkazem (`python priprav_mapu.py`): stažení, převod, kontrola, náhled
- Pilotní čtverec 1008 × 1008 m: terén, 829 budov, 234 mostů, zdí a dalších staveb, 18,6 km silnic a ulic s názvy
- 41 automatických kontrol, všechny v pořádku (budovy sedí na 11 cm vodorovně a 9 cm výškově)
- Terén srovnaný pro jízdu (24. 12. 2026, `pipeline/vozovky.py`): největší schod na vozovce klesl z 5,97 m na 14 cm, díry mezi břehem a mosty jsou zasypané, vozovky vyhlazené, silnice v datech vedou po mostech ve výšce mostovky
- Nová mapa naimportovaná a vyzkoušená ve hře: postava přešla 120× konce mostů (tři stopy, oba směry) a přeběhla šest velkých mostů bez zaseknutí, ze 4610 bodů silnic a mostů změřených paprskem se jen jeden liší o víc než 5 cm (chodník u opěrné zdi, 12 cm)
- 3D náhled v prohlížeči i na mobilu
- Vlastní postava (24. 12. 2026, `postava/clovek.py`, `do_unrealu/hrac.py`): člověk v mikině a džínách vyrobený skriptem v Blenderu, vlastní kostra s 23 kostmi v Unrealu a pohyby stání, chůze, běh a skok. W A S D běh, levý Ctrl chůze, mezerník skok, myš kamera; gamepad je přiřazený, ale nevyzkoušený
- Radbuza je celá vlastní (24. 12. 2026): vlastní kostra, tvar pro fyziku, kola, ovládání, kamery, světla, ukazatel rychlosti i nastupování. Na kolech drží i při plném zatáčení ve 110 km/h, 0–100 za 8,5 s, brzdění ze 155 km/h na 64 m (měřeno na zkušební rovině)
- Z projektu `GrandTourCZ` zmizel všechen obsah šablon Epicu (24. 12. 2026): 287 souborů, zbylo 251 vlastních. Záloha v místním Gitu (`1ddce0d`), kopie z ní obnovená prošla ve hře: 398 z 400 tras pěšky (zbylé dvě jsou jedno místo u zdi), 12 z 12 přejezdů mostů, nastoupení, jízda, světla, převrácení i vystoupení, 120 snímků za sekundu
- Nastupování do auta (24. 12. 2026): po stisku E postava sama dojde ke dveřím řidiče i kolem auta, vezme za kliku, otevře, nasedne, zavře a drží volant, který se točí s koly. Vystoupí stejně. Od dveří to trvá 3 s, ven 2,6 s, druhé E cestu ke dveřím zruší. Když je u dveří zeď nebo se k nim nedá dojít, sedne si rovnou a vystoupí na druhou stranu
- Radbuza má dveře řidiče, vnitřek, průhledná skla a volant (24. 12. 2026), v autě je vidět řidič
- Zvuk motoru, startéru a dveří (24. 12. 2026, `auta/zvuky.py`): všechno spočítané, žádná nahrávka. Čtyři smyčky se prolínají podle otáček, bez plynu zní motor tlumeně. Nahrávka přímo ze hry: výška tónu sedí s otáčkami na 1 %, smyčky bez lupnutí. Jak se to poslouchá, musí říct Jenda
- Nastupování a zvuk jsou i ve skutečném projektu `GrandTourCZ` (místní Git `221d926`). V kopii z téhle zálohy prošlo nastoupení ze čtyř stran, u zdi, se zastavenou cestou i vystoupení; v kopii projektu i jízda, brzdy, couvání, světla, převrácení a skok, 120 snímků za sekundu
- Celý postup `importuj.py` → `hrac.py` → `auto.py` vyzkoušený i v prázdném projektu (mapa 44 s, hráč a auto dohromady 13 s)
- První auto Radbuza (24. 12. 2026): smyšlený český liftback, model vyrábí `auta/radbuza.py` v Blenderu, do Unrealu ho postaví `do_unrealu/auto.py`. Klávesa E nastoupí a vystoupí, W/S plyn a brzda, A/D řízení, mezerník ruční brzda, Tab kamera, L světla, Backspace postaví převrácené auto na kola
- První verze auta (ještě se základem ze šablony) změřená ve hře: 0–100 za 8,9 s, ze 100 na 0 za 28,5 m, po 42 s 164 km/h. Autopilot projel 6 mostů oběma směry bez nárazu. Z 87 tras po městě (16,5 km) dojel 81, na terénu se nezasekl ani jednou: 4 trasy skončily o dům, u 2 vypršel čas těsně před cílem
- České fasády a střechy (24. 12. 2026, `pipeline/fasady.py`): všech 829 domů má okna, dveře, římsy, tašky nebo plech. 557 činžáků, 89 moderních domů, 153 kůlen a garáží, 14 hal, 13 cihlových budov a 3 kostely. V přízemí do ulice jsou obchody s českými nápisy
- Stromy (24. 12. 2026, `pipeline/stromy.py`, `stromy/modely.py`): 1 285 stromů a 412 keřů na místech a ve výškách podle měření ČÚZK, 11 vlastních modelů, kmen auto zastaví, listí se hýbe ve větru
- Fasády a stromy jsou i ve skutečném projektu `GrandTourCZ`: import přes MCP trval 38 s, rozměry i výšky sedí na 0,0 cm, všech 1 697 stromů a keřů stojí na zemi
- Vyzkoušeno v kopiích projektu: na 93 trasách není v cestě žádný kmen a proti stavu před fasádami nepřibyla žádná překážka, 12 přejezdů mostů bez nárazu, 12 tras městem dopadlo stejně jako předtím. Náraz do stromu ve 49 km/h auto zastaví. Plynulost 120 snímků za sekundu (vypadá to na strop editoru), v parku při vykreslování 350 % (asi 3550 × 1925 bodů) 86
- Lampy, značky, lavičky, koše a zaparkovaná auta (24. 12. 2026, `pipeline/vybaveni.py`, `ulice/`): 927 lamp, 1 447 značek a tabulek na 871 sloupcích, 117 laviček, 63 košů a 403 aut ve čtyřech smyšlených karoseriích. Lampy a značky stojí podle otevřených dat Plzně a mají skutečné nápisy bez jmen firem, lavičky, koše a auta jsou odhad. Všechny modely jsou vlastní
- Zkoušky vybavení ulic ve hře (kopie projektu, 24. 12. 2026): postava se zastaví o lampu, koš, sloupek, lavičku i auto, auto narazí do lampy ze 34 na 0 km/h a do zaparkovaného auta ze 32 na 0 km/h, 12 z 12 přejezdů mostů bez nárazu. Plynulost 120 snímků za sekundu, při vykreslování 350 % 76 s vybavením a asi 79 bez něj. Chůze: 388 ze 400 tras, deset zastaví zaparkované auto stojící přímo na trase, dvě jsou staré známé místo u zdi
- Lampy, značky, lavičky a auta jsou i ve skutečném projektu `GrandTourCZ` (24. 12. 2026, místní Git `f2679c2`): import přes MCP trval 80 s, 62 modelů, odchylka rozměrů i výšek 0,0 cm. V kopii obnovené z téhle zálohy prošlo nastoupení, jízda, brzdy, vystoupení i všech 12 přejezdů mostů, 120 snímků za sekundu
- Doprava a chodci (25. 12. 2026, `provoz/`, `pipeline/doprava.py`, `pipeline/chodci.py`, `do_unrealu/doprava.py`): 45 aut jezdí po 180 jízdních pruzích a 253 průjezdech křižovatkami, dávají přednost, drží odstup, pouští lidi na přechodu, blikají a brzdí se světly. 40 chodců v osmi podobách chodí po 300 okruzích (133 km). Auta i lidé se objevují a mizí jen tam, kam hráč nevidí
- Auto zastaví před hráčem i jeho autem a po chvíli zatroubí. Nabourané auto převezme fyzika a rozsvítí výstražná světla, sražený chodec spadne, hráče auto odhodí. Projíždějící auta, klakson a náraz mají vlastní spočítané zvuky
- Pravidla provozu se zkouší bez Unrealu (`testy/test_provozu.py`): 7 běhů po 3 minutách a 5 běhů po 2 minutách s různou náhodou bez srážky a bez auta stojícího přes minutu, i když hráč schválně boural
- Zkoušky provozu ve hře (kopie projektu, 25. 12. 2026): auta zastaví asi 2 m před hráčem, 5 nárazů z 5 a 3 srážky s chodcem z 3 proběhly podle fyziky, chodcům, na které hráč vidí, stojná noha většinou neujede víc než 3 cm, trasy sedí na zemi (14 360 bodů pro auta a 111 000 pro lidi, větší rozdíl jen na hraně obrubníku a za okrajem mapy). Postava přešla konce mostů 32× z 32. Auto projelo mosty jednou 16× z 16, při druhém měření 14× z 16 (dvě jízdy nestihly čas, počítač byl zrovna vytížený), bez nárazu. Plynulost se zapnutým a vypnutým provozem vyšla stejně (64 snímků za sekundu se dvěma spuštěnými editory)
- Doprava a chodci jsou i ve skutečném projektu `GrandTourCZ` (25. 12. 2026, místní Git `05ab202`). Čistý klon z téhle zálohy prošel ve hře: provoz, chůze, nastoupení, jízda i vystoupení bez chyby
- Semafory pro auta i chodce (25. 12. 2026, `ulice/semafory.py`, `pipeline/doprava.py`, `pipeline/vybaveni.py`): šest křižovatek, 32 sloupků (16 vedle vozovky, 6 s výložníkem nad ní, 10 pro chodce), vlastní modely. Které křižovatky to jsou, říkají otevřená data Plzně (dopravní detektory a čísla řadičů K108, K111, K118, K129, K138 a K324). Fáze, časy, místa sloupků a přechody se signálem jsou odhad: zelená 12 s, žlutá 3 s, chodci asi 9 s, celý cyklus 34 nebo 51 s, nejdelší červená 42 s
- Auta na červenou zastaví před křižovatkou, chodci čekají na kraji chodníku. Zkouška bez Unrealu hlídá, že na červenou nikdo nevyrazí a nic se nezasekne: 13 běhů po 3 minutách bez chyby, u samotných semaforů v šesti z nich projelo 333 aut a přešlo 60 chodců. Když se pravidlo schválně vypne, zkouška to pozná
- Zkoušky semaforů ve hře (kopie projektu, 25. 12. 2026): prošlo všech šest křižovatek, na každé 45 až 150 vteřin, světla se střídají a na červenou nikdo nejel ani nešel. Chodce to prověřilo hlavně na dvou: u K324 jich přešlo 12 a u K118 9, čekali nejvýš 26 vteřin. U K108 a K129 za dobu zkoušky ve hře nikdo nepřešel
- Semafory jsou i ve skutečném projektu `GrandTourCZ` (25. 12. 2026, Git `a28bf3f`): `doprava.py` přes MCP běžel 60 s, rozměry modelů sedí. Čistý klon z téhle zálohy prošel ve hře u K324 a K118: 42 aut a 10 chodců přes semafory, nikdo na červenou, nic se nezaseklo
- 64 různých SPZ místo osmi, pro jedoucí i zaparkovaná auta
- Skutečná zem místo leteckého snímku (24. 12. 2026): asfaltové vozovky se značením, chodníky s dlažbou a 29,7 km obrubníků, dlážděné náměstí Republiky, tráva v parcích, parkoviště, koleje a řeka. Co kde leží, počítá `pipeline/povrchy.py`, zem rozřeže `pipeline/zem.py`, čáry a koleje kreslí `pipeline/znaceni.py`, obrázky povrchů dělá `zem/povrchy.py`
- Obrubník má 10 cm, u 81 přechodů, u vjezdů a mostů se snižuje. Vozovky zůstaly na milimetr tam, kde byly, zvedlo se jen okolí
- Rovná hladina řek (`pipeline/hladina.py`): v datech ČÚZK tekla voda na 23 % plochy do kopce, teď jen přes jez
- Zkoušky nové země v kopii projektu (24. 12. 2026): import do čisté kopie za 55 s, 47 modelů, výšky ve 36 bodech sedí. Auto projelo mosty 12× z 12 bez nárazu a přejelo 48 z 48 obrubníků. Postava přešla všech 120 konců mostů a 278 z 280 obrubníků (zbylé dva jsou jedno místo tam a zpět, kde stojí zeď). Hra běží na 120 snímcích za sekundu
- Nová zem je i ve skutečném projektu `GrandTourCZ` (24. 12. 2026): import přes MCP trval 57 s, 47 modelů, odchylka rozměrů i výšek 0,0 cm, uložená v místním Gitu (`ccafe78`). Kopie obnovená z téhle zálohy prošla ve hře: mosty 12× z 12 bez nárazu, chůze přes konce mostů a obrubníky 398 ze 400, nastoupení, jízda, brzda i vystoupení, 120 snímků za sekundu
- Trasy městem: z 87 jich 80 dojede (šest z nich až samostatně, ve skupině se auta na společném startu zaklínila do sebe). Šest nedojede stejně jako před novou zemí. Navíc teď nedojela trasa 64: vede tak těsně kolem rohu domu, že o průjezdu rozhoduje pár centimetrů, a při zkoušce s různým odstupem se tam auto zaseklo na staré i nové mapě
- Záloha projektu v Unrealu: místní Git ve složce `GrandTourCZ` (větev `hlavni`), obnova vyzkoušená (kopie obnovená ze zálohy s fasádami a stromy se spustila a auto v ní jezdí). Od 25. 12. 2026 je celý projekt i s historií také mimo počítač, v soukromém repozitáři `JendaNDT/GrandTourCZ` na GitHubu (první odeslání `05ab202`, 298 MB). Čerstvě stažená kopie souhlasila: stejný commit, 9 z 9 verzí, 375 souborů, `git fsck` bez chyby. Novější commity jsou jen na počítači, dokud Jenda neřekne, ať se pošlou
- Import do Unrealu 5.9 (24. 12. 2026): prošel napoprvé za 38 s bez úprav skriptu, 32 modelů, odchylka rozměrů i výšek 0,0 cm
- Vyzkoušeno ve spuštěné hře: chůze, skok a náraz do zdi katedrály; letecký snímek sedí s domy (kontrola pohledem shora)
- Propojení Claude Code s editorem přes Unreal MCP: import šel spustit nástrojem `execute_python` v otevřeném editoru, bez úpravy `.uproject` (Python zapíná plugin All Toolsets). Skript musí začínat `await asyncio.sleep(0)`, jinak se zabalí do jedné vratné operace

## 🔄 Rozjeté (nedodělané)
- Nic

## 📝 TODO
### MVP (nutné pro v1)
- Doladit jízdu auta (zatím hodně drží a málo se naklání)
- Další zvuky: kroky, pískání pneumatik, vítr, náraz hráčova auta do zdi, město
- Víc druhů výkladů: všechny obchody mají podobné zboží, liší se hlavně nápisem a barvou

### Backlog (později)
- Rozsvítit lampy (zatím je to jen model) a přidat noc
- Zastávkové přístřešky, zábradlí a sloupky na chodnících
- Skutečné čáry na silnicích: otevřená data Plzně mají vodorovné značení včetně čar pro zastavení a přechodů, ve hře jsou zatím odhadnuté. U semaforů je to vidět nejvíc
- Semafory s tlačítkem pro chodce, šipky pro odbočení, noční blikající žlutá a zvuk pro nevidomé
- Nastupovat i do zaparkovaných aut
- Stébla trávy zblízka (teď je trávník jen obrázek)
- Zvednuté chodníky na mostech
- Skutečné šířky vozovek (daly by se změřit z terénu nebo snímku)
- Tramvaje, autobusy a jiná auta než Radbuza a její karoserie
- Hustší provoz podle ulice a denní doby
- Policie, mise, dabing, autorádia
- Rozšíření na další čtverce a města
- Panelové sídliště (v pilotním čtverci skoro není)

## 🐛 Známé bugy
- Semafory mají pevné časy, na počet aut nereagují a sousední křižovatky na sebe nenavazují. Tlačítko na sloupku pro chodce je jen na ozdobu
- Na křižovatkách K111 a K138 nejsou semafory pro chodce: mapa tam na ramenech křižovatky nemá žádný přechod
- Hráče semafory nijak neomezují, za jízdu na červenou se nic nestane
- Jízdní pruhy, přednosti, jednosměrky a trasy chodců jsou odvozené z tvaru ulic a ze značek, na složitých křižovatkách nemusí odpovídat skutečnosti
- V jedoucích autech není vidět řidič a řidiči neobjíždějí překážku, jen před ní stojí a troubí. Když hráč odjede, auto se časem uklidí
- Sražení chodci se po chvíli uklidí a nikdo na nehodu nereaguje
- Na okraji mapy auta mizí asi 4 m za krajem země
- Chybí 9,3 % značek (druhy, které skript neumí nakreslit, nebo pro ně není volné místo) a 1,6 % lamp. Zemní světla a lampy zavěšené na lanech jsou vynechané schválně
- Natočení značek data neobsahují, počítá se ze směru jízdy: na složitých křižovatkách může některá koukat špatně. Město navíc upozorňuje, že u silnic I. až III. třídy nemusí být data aktuální
- Dvě místa na zkušebních trasách pro chodce (zeď u x −217, y −463 a lávka x −417, y −320) vycházejí stejně jako před vybavením ulic
- Dva podchody pro pěší (pod mostky x 70, y −75 a u Ukrajinské x 190, y 437) nemají v terénu průchod, v datech ČÚZK jsou zasypané
- Konec mostu U Jána má v modelu města zvýšenou hranu, na vozovce je tam schod asi 10–14 cm
- Dvě ulice vedou v datech skrz dům (x 100, y 36 a x −308, y 114), nejspíš průjezdy, které model města nemá; auto tam narazí do zdi
- Nápověda „E: nastoupit / vystoupit“ je jen ladicí text vlevo nahoře
- Při nasedání projde tělo místy 1–4 cm do dveří, prahu nebo stropu (měřeno po 0,1 s), z běžného pohledu to vidět není
- Vnitřek auta je jednoduchý: sedačky, palubka a volant, budíky na palubce nejsou
- Při hře v editoru svítí vlevo nahoře žluté varování „[VSM] Non-Nanite Marking Job Queue overflow“ (stíny). Nesouvisí s autem, postavou ani stromy: zůstane, i když se schovají, a bylo tam i před nastupováním. Hra přitom běží na 120 snímcích za sekundu, příčina v mapě zatím není dohledaná
- Chodníky na mostech nejsou zvednuté ani dlážděné, zůstal na nich světlý beton
- Jeden moderní dům u parkovacího pruhu (x 150, y 215) má přes okna kusy zdi: v datech města jsou tam dvě stěny do 6 cm od sebe. Bylo to tak už před novou zemí
- Dlažba na chodnících se v zatáčkách nestáčí, má jeden směr pro celý kus chodníku
- Břeh řeky je zubatý po dvou metrech a u nábřežních zdí místy trčí špička kamení
- Asi 12 % vysoké zeleně nemá svůj strom (kontrola „Vysoká zeleň bez stromu“, limit 20 %)
- Listí má přidané slabé vlastní světlo (`SVETLO_V_KORUNE` v `do_unrealu/vzhled.py`), na noc se bude muset ztlumit
- Unreal hru neposouvá, když je editor minimalizovaný: zkoušky přes MCP pak zůstanou viset
- V dálce za městem je jen modrá obloha bez krajiny
- 60 objektů se nedotýká země (například přístřešky nástupišť) – seznam je v `popis_dlazdice.json`, projít ručně
- Zdi a mosty na okraji přesahují čtverec, nejdelší asi o 200 m – oříznout při napojování dalších čtverců
- Šířky silnic, parkovací pruhy, přechody a čáry jsou odhad podle typu ulice, ne změřené. Kolejí na nádraží je víc než v datech: ZABAGED zná jednu osu, ostatní jsou doplněné souběžně po 4,9 m
- Za okrajem čtverce není zem ani zábrana, z náměstí je to na západ jen asi 160 m
- Unreal při importu hlásí u budov „nearly zero tangents“ (plochy s nulovou velikostí v datech města), na pohled to nevadí

## 🏗️ Klíčová rozhodnutí
- **Vlastní provoz místo MassTraffic a MassCrowd:** projekt je jen v Blueprintech a ukázkový obsah Epicu do něj nepatří. Celá logika je v jednom souboru v Pythonu (`provoz/logika.py`), který se dá vyzkoušet za minutu bez Unrealu a skript ho sám přeloží do Blueprintu
- **Provoz jezdí po pevných trasách, fyzika se zapne až po nárazu:** 45 aut tak hru nezpomalí a nemůžou se samy vybourat
- **Jedoucí auta mají stejné modely jako zaparkovaná:** kola, světla a blinkry rozhýbe materiál podle čísel, která posílá Blueprint
- **Semafory jen tam, kde je mají data:** město zveřejňuje smyčky ve vozovce i s číslem řadiče křižovatky. Podle typu silnic by se hádalo a semafory by stály i tam, kde nejsou
- **Časy semaforů se počítají při přípravě mapy, hra je jen přehrává:** kontrola tak ještě před hrou ověří, že se nikdy nepotkají dva směry, které si překážejí. Proti sobě smí mít zelenou i odbočující auta, dají si přednost
- **Projekt z Unrealu má vlastní soukromý repozitář:** v jeho historii jsou smazané soubory ze šablon Epicu a ty se veřejně šířit nemají. Veřejný `Grand-Tour-CZ` má skripty, data a vlastní modely
- **Unreal 5.9:** Jenda ho má nainstalovaný, je to ostrá verze a Unreal MCP je v ní zapnutý rovnou. Ukázkové město City Sample PCG Epic připravil pro 5.8 a podpora 5.9 není potvrzená; kdyby nešlo otevřít, nainstaluje se 5.8 vedle jen na prohlížení
- **Pilot 1 × 1 km v centru Plzně:** Plzeň má otevřený 3D model, čtverec má historii i průmysl a je dost malý na doladění
- **Měřítko 1:1, souřadnice EPSG:25833, výšky Bpv 80–1680 m:** stejné pro celou ČR, aby na sebe další čtverce navazovaly
- **Terén zatím jako 3D model, ne Landscape:** Landscape z Pythonu založit nejde ani v 5.9 (umí jen upravovat vrstvy hotového), model se importuje sám; k Landscape nebo Mesh Terrain se vrátíme při úpravách terénu
- **Začínáme Blueprint projektem:** C++ přidáme, až začne herní jádro, projekt se kvůli tomu nezakládá znovu
- **Přesný převod s mřížkou ČÚZK:** běžný převod by byl v Plzni vedle o 24 cm
- **ZABAGED místo OpenStreetMap:** stačí a má jednodušší licenci (CC BY 4.0)
- **Hunyuan3D nepoužívat:** licence výslovně vylučuje EU
- **Google Maps, Street View a Mapy.com nepoužívat:** podle podkladů jejich podmínky tvorbu 3D modelu zakazují
- **Terén se upravuje už při přípravě dat, ne v Unrealu:** dá se zopakovat pro každý další čtverec. Mění se jen pás vozovky a 3 m krajnice, zem u mostů se jen dosypává
- **Konec mostovky překrývá zem o 1 cm:** se zemí o 3 cm níž se o hranu na jednom mostě zasekl chodec
- **Nájezd v Lochotínské je doplněný ručně** (`nasypy` v `pilot.json`): v terénu ČÚZK chybí, výšky jsou podle opěrných zdí v modelu města
- **Auto je smyšlené:** skutečné značky a loga by potřebovaly licenci
- **Jen vlastní modely a Blueprinty, nic ze šablon Epicu:** Jenda to tak chce od začátku. Z Unrealu se používá jen engine a jeho pluginy (fyzika aut Chaos, Enhanced Input)
- **Pohyby postavy míchá Blend Space přímo z Blueprintu hráče:** animační Blueprint se skriptem z Pythonu složit nedá
- **Dveře i ruka se počítají z jednoho času:** pohyb `A_Nastup` je spočítaný v souřadnicích auta (`postava/clovek.py`) a skript auta si z `nastup.json` bere stejné časy a úhly, proto ruka z kliky nesklouzne
- **Zvuk motoru je počítaný, ne nahraný:** bez cizích licencí a každé další auto může mít vlastní jen změnou čísel
- **Kola na obrazovce natáčí Blueprint auta podle fyziky:** ze stejného důvodu, kostra auta je neviditelná
- **Blender na auta, fasády, stromy a pouliční vybavení, mapa zůstává v Pythonu:** oboje jde pouštět skriptem bez klikání
- **Fasády jsou obrázky na rovných stěnách, vystupují jen římsy:** domů je hodně a tvar stěn dává město, jednotlivá okna jako modely by hru zpomalila
- **Barvy, okna, obchody a druhy stromů jsou vymyšlené:** otevřená data je neobsahují a fotky z Google nebo Mapy.com použít nesmíme. Dům má při každé přípravě stejný vzhled
- **Modely stromů a obrázky fasád jsou vlastní:** žádné cizí licence, všechno jde znovu vyrobit skriptem
- **Rozsah expozice je omezený (0,5–2,2):** jinak Unreal pod stromy přepálí všechno, co je na slunci
- **Zem je pořád jeden model rozřezaný podle povrchů, ne vrstvy na sobě:** hrany jsou ostré i zblízka a nic neproblikává. Jen čáry a koleje jsou tenká vrstva 4–15 mm nad zemí bez kolizí
- **Vozovka se nehýbe, zvedají se chodníky:** jízda a mosty byly vyzkoušené, změna výšky vozovky by je rozbila
- **Letecký snímek zůstal jen v přípravě dat:** pozná se podle něj tráva a štěrk ve dvorech a jejich odstín, ve hře už není
- **Hladina se srovnává na nejnižší místa v okolí 61 m:** laser vodu neměří a výšky jsou přes řeku jen natažené od břehu k břehu
- **Skutečné firmy na značkách nejsou:** v datech města jsou i jména firem a hotelů u vyhrazeného stání, ve hře je místo nich obecný nápis. Úřady, řeky a místa zůstaly
- **Lampy, lavičky, koše a auta se sází jako stromy, značky jsou samostatný model:** tisíce kusů tak hru skoro nezpomalí a každá značka přitom může mít jiný nápis
- **Zaparkovaná auta vznikají z Radbuzy:** jeden skript, čtyři karoserie, barvu a SPZ dostane každý kus až v Unrealu
- **Stěny budov sahají 2 m pod zem:** tak je kreslí město schválně, neopravovat

## 📁 Stav souborů
- `priprav_mapu.py` – hlavní skript
- `pilot.json` – umístění čtverce a ručně doplněné nájezdy
- `pipeline/` – stahování, terén, hladina, povrchy, značení, budovy, fasády, stromy, silnice, srovnání vozovek, jízdní pruhy, trasy chodců, kontroly, náhled
- `zem/` – skript na obrázky povrchů
- `fasady/` – skripty na obrázky fasád a střech (první běží v Blenderu)
- `stromy/` – skript na modely stromů
- `ulice/` – skripty na lampy, lavičky, koše, značky, semafory a zaparkovaná auta (auta v Blenderu)
- `vystup/` – hotová data pro Unreal (204 MB, z toho 44 MB budovy, 42 MB obrázky povrchů a 33 MB obrázky fasád)
- `auta/` – skripty na model auta (Blender), na zvuky auta a na ciferník rychloměru
- `postava/` – skripty na postavu, její kostru, pohyby a látky a na osm chodců (Blender)
- `do_unrealu/` – import mapy, materiály a stromy, stavba hráče, auta a provozu, překladač pravidel do Blueprintu, společné nástroje a návod
- `provoz/` – pravidla provozu a chodců, ze stejného souboru běží zkouška i hra
- `testy/` – zkouška importu a provozu bez Unrealu
- `nahled/` – 3D náhled do prohlížeče
- `data/` – stažená surová data (nejsou v Gitu, stáhnou se znovu)
