# Grand Tour CZ – Project Status
*Naposled aktualizováno: 27. 12. 2026*

## 🎯 Co to je
Hra ve stylu GTA ve skutečné České republice, postavená z otevřených geodat.
Stack: Unreal Engine 5.9 + Unreal MCP + Claude Code, příprava dat v Pythonu, vlastní modely skriptem v Blenderu 5.3.

## ⏭️ Příští krok
**Podívat se na tramvaje a říct, co nesedí:** linky 1, 2 a 4 jezdí po celém městě, nejbližší zastávka je asi 50 m za zády, když začneš hru. Zajímá nás, jestli jezdí, jak to znáš (rychlost, stání v zastávkách, kterými světly se řídí), jestli zastávky a koleje sedí, jak vůz vypadá a jak zní. Další části MHD v pořadí: autobusy a trolejbusy, pak svezení s tabulemi a hlášením. Začne se, až Jenda řekne.
**Projet se po celé Plzni a říct, co nesedí.** Mapa má teď celé město v jeho hranicích, 171 čtverců. Nejvíc pomůže, když projedeš ulice, které dobře znáš, a u chyby řekneš název ulice nebo křižovatky: kde auta jezdí jinak, než smějí, kde chybí nebo přebývá semafor, kde je silnice moc prudká a kde něco stojí v cestě. Pracuje se jen na téhle mapě, další území přijde možná časem jako DLC (Jendovo rozhodnutí z 26. 12. 2026).
**Vyzkoušet ničení v katedrále a říct, co nesedí:** levým tlačítkem myši (na ovladači pravou spouští) postava hodí dlažební kostkou, autem se dá prorazit vchod a projet lavicemi. Zajímá nás, jestli se věci nerozbíjejí moc snadno nebo moc těžko, jestli je úlomků akorát a jak to zní. Pořád čeká i názor na katedrálu samotnou (barva kamene, okna, věž, noční nasvícení, světlo a šero uvnitř, vitráže, oltáře, sochy). Další stavby v pořadí: radnice s Císařským domem, františkánský kostel s klášterem, hlavní nádraží, brána Prazdroje, Západočeské muzeum a Pivovarské muzeum.
Pořád platí i starší prosba: **projet se a projít mezi auty a lidmi a říct, co nesedí** (moc nebo málo aut a lidí, moc opatrní nebo moc drzí řidiči, kudy lidé chodí, jestli semafory stojí a střídají se tak, jak to znáš, a jestli čáry a přechody sedí s tím, co znáš z ulice). **A projet se večer:** klávesou N se posouvá čas, po setmění řekni, jestli není moc tma nebo moc světlo, jestli lampy mají barvu, jakou znáš, a jestli den dlouhý 48 minut vyhovuje. Pořád čeká i názor na ulice s lampami a značkami, nastupování, zvuk motoru, jízdu a novou zem. Jízdu Radbuzy doladit podle Jendova pocitu, čísla pro motor, brzdy, přilnavost a kameru jsou nahoře v `do_unrealu/auto.py`.
Běží na Jendově počítači (Ryzen 9 9950X3D, RTX 5080 16 GB, 64 GB RAM, 1,33 TB volno) v projektu `GrandTourCZ` (Blueprint, bez obsahu šablon), mapa `/Game/GrandTour/Mapy/plzen_centrum`. Výsledek posledního importu je v `do_unrealu/posledni_import.txt`.

## ✅ Hotovo
- Příprava mapy jedním příkazem (`python priprav_mapu.py`): stažení, převod, kontrola, náhled
- **Tramvaje 1, 2 a 4 (27. 12. 2026):** ve špičce 34 vozů, 118 zastávkových míst, tři okruhy dohromady 50,9 km po skutečných kolejích. Pořadí zastávek a interval v každé hodině jsou ze skutečného jízdního řádu PMDP. Tramvaj má vlastní model ze tří článků (28 m) s vnitřkem, řidičem, dveřmi, sběračem a displeji s linkou a cílem, vlastní zvuky (jízda, zvonek, dveře) a v noci svítí. Nad tratí jsou troleje, u zastávek označníky a 42 přístřešků
- Tramvaje a ostatní provoz: tramvaj se řídí semafory, u kolejí má přednost, auta za ní u zastávky počkají a pustí lidi. Před hráčem i autem na kolejích zazvoní a zabrzdí. Na 21 místech, kde se koleje kříží nebo sbíhají, jede vždycky jen jedna
- Zkoušky tramvají bez Unrealu (tři minuty provozu, 256 běhů s různou náhodou): 255 v pořádku. V jednom hráč narážel do aut tak dlouho, až deset vraků zavřelo křižovatku a auto za nimi stálo, což je správně. Po třech hodinách provozu ve čtyřech denních dobách sedí intervaly s řádem na méně než minutu a půl (třeba ve 14 hodin linka 1 po 4,9 min, řád 5,0, linka 4 po 3,0 min, řád 2,9)
- Zkoušky tramvají ve hře (kopie projektu, 27. 12. 2026): kola sedí na kolejích (553 měření, medián do 0,3 cm, nejhůř 5,5 cm), dveře se v zastávkách otevírají. Před autem na kolejích tramvaj zastavila ze 41 km/h, předkem 4 m od středu auta, náraz autem do boku ji neposune a ze 14 nárazů tramvaje do auta postaveného těsně před ni odstrčila auto nejvýš asi o 26 m. Plynulost u trati na šesti místech města: 8,9 až 10,3 ms na snímek (asi 100 snímků za sekundu), skoro stejně jako před tramvajemi
- Tramvaje jsou i ve skutečném projektu `GrandTourCZ` (27. 12. 2026, místní Git `f8581e6`, od téhož dne i na GitHubu: projekt v soukromém repozitáři, skripty a hotová data centra ve veřejném): všech 10 807 souborů souhlasí s vyzkoušenou kopií. V ní prošla znovu i zbylá hra: nastoupení, jízda, světla, vystoupení, večer a ráno, deset dveří katedrály, rozbití okna a proražení dveří autem. V Jendově editoru se s tím zatím nehrálo
- **Celá Plzeň (26. 12. 2026):** 171 čtverců, 174 km², celé město v jeho hranicích a k tomu kousky okolí v krajních čtvercích. 63 157 budov, 998 km ulic, 929 975 stromů, 114 303 keřů, 23 542 lamp, 19 787 sloupků se značkami, 10 260 laviček, 22 466 zaparkovaných aut, 54 286 vyznačených stání, 1 003 přechodů a 658 stopčar. Centrum zůstalo se všemi ručními opravami, semafory, katedrálou i ničením, ostatních 170 čtverců se připravuje stejným příkazem
- Čtverce na sebe navazují beze švu: na všech 309 hranicích je schod 0,0 cm a stejný povrch na obou stranách (změřeno v připravených datech). Hlídají to tři kontroly, provoz přes hranice další
- Mimo centrum berou ulice hrany vozovek a chodníků z Digitální technické mapy Plzeňského kraje, takže šířky jsou skutečné, ne odhadnuté. Centrum si nechalo svoje pravidla a obojí se potkává podél ulic, ne napříč
- Doprava jezdí po celém městě: 7 078 pruhů, 12 600 průjezdů křižovatkami, 1 082,1 km, 93 křižovatek se semafory (940 sloupků), 276 přechodů se světly. Chodci mají 8 834 okruhů. Zkoušky před přidáním tramvají, bez Unrealu po třech minutách provozu: 128 ze 128 v pořádku (každá křižovatka se semafory aspoň jednou, projížďky, bourání, běhy bez hráče a třináct čtvrtí), po šesti minutách taky 128 ze 128. Nikde se nic nesrazilo, nezaseklo a na červenou nikdo nejel ani nešel. Křižovatku, kterou rozděluje tramvaj nebo střední pás, řídí jeden plán světel pro obě půlky
- Ve hře se čtverce načítají samy, když se k nim hráč blíží na 450 m, a mizí nad 600 m. V dálce místo nich stojí zjednodušený tvar celého čtverce, celé město dohromady má 39,9 milionu trojúhelníků (50 až 540 tisíc na čtverec)
- Zkoušky celého města ve hře (kopie projektu, 26. 12. 2026): podél všech 309 hranic čtverců dopadlo 777 135 paprsků a zem nechyběla ani jednou. Auto projelo přes hranice 227 tras (36,7 km) a postava prošla 102 tras (8,1 km). Napoprvé mělo potíže 42 tras autem a jedna pěšky, většinou o zaparkované auto, sloupek nebo auto z provozu. Po opakování pomaleji a bez provozu zbyly čtyři: K Sinoru (x −4529, y 5782), Tisová (x 528, y 5543), 28. října (x 2049, y −3484) a x 5073, y −531. Ve všech zkušební řidič zkrátil oblouk o 0,5 až 1 m a zavadil o značku nebo lampu vedle silnice, v zemi ani na švu chyba není
- Čtyři trasy autem se napoprvé propadly hned na startu. Zkouška tam auto přenesla skokem, když počítači docházela paměť, a při opakování s volnou pamětí projely všechny. Při běžné jízdě se čtverec načítá 450 m předem
- Provoz ve hře na 16 místech města (26. 12. 2026): všude jezdilo 45 aut a chodilo 40 lidí, jen u jednoho místa v Božkově nejsou v okolí trasy pro pěší. Za minutu a čtvrt přejelo hranici čtverců až 77 aut, nikdo nebyl bez země pod sebou. Kola jsou v 99 % měření nejvýš 2,3 cm od vozovky, chodci nejvýš 12,7 cm (na obrubnících)
- Centrum prošlo ve velké mapě znovu (26. 12. 2026): nastoupení, jízda, světla, vystoupení, večerní rozsvícení a ranní zhasnutí, deset dveří a 23 světel v katedrále, rozbití okna kostkou a proražení dveří autem
- Dřívější zkoušky mapy 3 × 3 (26. 12. 2026): 96 z 99 tras autem a 69 z 69 pěšky přes hranice bez potíží, centrum prošlo znovu celé: nastoupení, jízda, světla, den a noc, dveře a světla v katedrále, rozbití okna kostkou a proražení dveří autem
- Celé město je i ve skutečném projektu `GrandTourCZ` (26. 12. 2026, místní Git `0a8471c`, od téhož dne i na GitHubu: projekt v soukromém repozitáři, skripty a hotová data centra ve veřejném; ostatních 170 čtverců je jen v počítači). Čistá kopie převzatá přes Git a doplněná o čtverce prošla ve hře: nastoupení, jízda, světla, večer a ráno a pět čtvrtí od Křimic po Černice. Všech 10 732 souborů v projektu s ní souhlasí. V Jendově editoru se s ním zatím nehrálo
- Plynulost celého města (neviditelný editor, 1920 × 1080, RTX 5080, bez jiné zátěže): při průletu rychlostí 100 km/h (pět tras přes celé město, tři z nich i v noci, dohromady 42,6 km, provoz zapnutý) trvá snímek v průměru 9,1 až 9,7 ms, tedy 103 až 110 snímků za sekundu, a 99 % snímků je do 13 až 17 ms. Ze 162 615 snímků jich bylo 239 delších než 30 ms, nejdelší 0,35 s hned při prvním průletu centrem, při opakování na stejném místě 0,10 s. Čtverec pod hráčem nechyběl ani jednou. Editor si bere nejvýš 20 GB paměti (při focení z výšky 28 GB) a grafická karta do 10,6 GB. Ve hře na 3 × 3 čtvercích to bylo 9,0 až 9,3 ms
- Při importu se našly a opravily díry shora: model města má u některých domů a mostů vodorovné plochy otočené naruby (v každém čtverci 5 až 29 staveb), shora nebyly vidět a dalo se jimi propadnout
- Zem v celém městě má obrázky povrchů ve správné velikosti (26. 12. 2026): Unreal jejich polohu ukládal zkráceně a pár kilometrů od náměstí se tráva a dlažba roztahovaly do pruhů, trochu to bylo znát už na mapě 3 × 3
- Panelová sídliště (Bory, Skvrňany, Doubravka, Slovany, Lochotín, Bolevec, Košutka, Vinice) mají vlastní panelové fasády, vily a chalupy taky. Dálnice D5 má tunel Valík, mosty a protihlukové stěny
- Původní čtverec v centru 1008 × 1008 m: terén, 829 budov, 234 mostů, zdí a dalších staveb, 18,6 km silnic a ulic s názvy
- Automatické kontroly: 4 895 ve 171 čtvercích a 26 pro provoz, chodce a švy, všechny v pořádku se stejnými limity (v původním čtverci jich bylo 49: budovy sedí na 11 cm vodorovně a 9 cm výškově)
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
- Lampy, značky, lavičky, koše a zaparkovaná auta (24. 12. 2026, `pipeline/vybaveni.py`, `ulice/`): 927 lamp, 1 447 značek a tabulek na 871 sloupcích, 117 laviček, 63 košů a 388 aut ve čtyřech smyšlených karoseriích. Lampy a značky stojí podle otevřených dat Plzně a mají skutečné nápisy bez jmen firem, lavičky, koše a auta jsou odhad. Všechny modely jsou vlastní
- Zkoušky vybavení ulic ve hře (kopie projektu, 24. 12. 2026): postava se zastaví o lampu, koš, sloupek, lavičku i auto, auto narazí do lampy ze 34 na 0 km/h a do zaparkovaného auta ze 32 na 0 km/h, 12 z 12 přejezdů mostů bez nárazu. Plynulost 120 snímků za sekundu, při vykreslování 350 % 76 s vybavením a asi 79 bez něj. Chůze: 388 ze 400 tras, deset zastaví zaparkované auto stojící přímo na trase, dvě jsou staré známé místo u zdi
- Lampy, značky, lavičky a auta jsou i ve skutečném projektu `GrandTourCZ` (24. 12. 2026, místní Git `f2679c2`): import přes MCP trval 80 s, 62 modelů, odchylka rozměrů i výšek 0,0 cm. V kopii obnovené z téhle zálohy prošlo nastoupení, jízda, brzdy, vystoupení i všech 12 přejezdů mostů, 120 snímků za sekundu
- Doprava a chodci (25. 12. 2026, `provoz/`, `pipeline/doprava.py`, `pipeline/chodci.py`, `do_unrealu/doprava.py`): 45 aut jezdí po 180 jízdních pruzích a 253 průjezdech křižovatkami, dávají přednost, drží odstup, pouští lidi na přechodu, blikají a brzdí se světly. 40 chodců v osmi podobách chodí po 340 okruzích (143 km). Auta i lidé se objevují a mizí jen tam, kam hráč nevidí
- Auto zastaví před hráčem i jeho autem a po chvíli zatroubí. Nabourané auto převezme fyzika a rozsvítí výstražná světla, sražený chodec spadne, hráče auto odhodí. Projíždějící auta, klakson a náraz mají vlastní spočítané zvuky
- Pravidla provozu se zkouší bez Unrealu (`testy/test_provozu.py`): 7 běhů po 3 minutách a 5 běhů po 2 minutách s různou náhodou bez srážky a bez auta stojícího přes minutu, i když hráč schválně boural
- Zkoušky provozu ve hře (kopie projektu, 25. 12. 2026): auta zastaví asi 2 m před hráčem, 5 nárazů z 5 a 3 srážky s chodcem z 3 proběhly podle fyziky, chodcům, na které hráč vidí, stojná noha většinou neujede víc než 3 cm, trasy sedí na zemi (14 360 bodů pro auta a 111 000 pro lidi, větší rozdíl jen na hraně obrubníku a za okrajem mapy). Postava přešla konce mostů 32× z 32. Auto projelo mosty jednou 16× z 16, při druhém měření 14× z 16 (dvě jízdy nestihly čas, počítač byl zrovna vytížený), bez nárazu. Plynulost se zapnutým a vypnutým provozem vyšla stejně (64 snímků za sekundu se dvěma spuštěnými editory)
- Doprava a chodci jsou i ve skutečném projektu `GrandTourCZ` (25. 12. 2026, místní Git `05ab202`). Čistý klon z téhle zálohy prošel ve hře: provoz, chůze, nastoupení, jízda i vystoupení bez chyby
- Semafory pro auta i chodce (25. 12. 2026, `ulice/semafory.py`, `pipeline/doprava.py`, `pipeline/vybaveni.py`): šest křižovatek, od zavedení skutečného značení 48 sloupků (16 vedle vozovky, 6 s výložníkem nad ní, 26 pro chodce), vlastní modely. Které křižovatky to jsou, říkají otevřená data Plzně (dopravní detektory a čísla řadičů K108, K111, K118, K129, K138 a K324). Fáze, časy, místa sloupků a to, které přechody mají světla, jsou odhad: zelená většinou 12 s, žlutá 3 s, chodci 6 až 23 s, celý cyklus 34, 51 nebo 58 s, nejdelší červená 52 s
- Auta na červenou zastaví před křižovatkou, chodci čekají na kraji chodníku. Zkouška bez Unrealu hlídá, že na červenou nikdo nevyrazí a nic se nezasekne: 13 běhů po 3 minutách bez chyby, u samotných semaforů v šesti z nich projelo 333 aut a přešlo 60 chodců. Když se pravidlo schválně vypne, zkouška to pozná
- Zkoušky semaforů ve hře (kopie projektu, 25. 12. 2026): prošlo všech šest křižovatek, na každé 45 až 150 vteřin, světla se střídají a na červenou nikdo nejel ani nešel. Chodce to prověřilo hlavně na dvou: u K324 jich přešlo 12 a u K118 9, čekali nejvýš 26 vteřin. U K108 a K129 za dobu zkoušky ve hře nikdo nepřešel
- Semafory jsou i ve skutečném projektu `GrandTourCZ` (25. 12. 2026, Git `a28bf3f`): `doprava.py` přes MCP běžel 60 s, rozměry modelů sedí. Čistý klon z téhle zálohy prošel ve hře u K324 a K118: 42 aut a 10 chodců přes semafory, nikdo na červenou, nic se nezaseklo
- 64 různých SPZ místo osmi, pro jedoucí i zaparkovaná auta
- Skutečné vodorovné značení z otevřených dat Plzně (25. 12. 2026, `pipeline/vodorovne.py`, `pipeline/znaceni.py`): stopčáry, přechody, dělicí a krajní čáry, přejezdy pro cyklisty, šikmé pruhy, žluté čáry a 51 šipek leží tam, kde je vede město. Z 81 dříve odhadnutých přechodů jich data potvrdila 13, teď je jich 36. Pět z nich v datech chybí, jsou doplněné ručně podle leteckého snímku ČÚZK (`prechody` v `pilot.json`)
- Auta zastavují předkem 0,2 až 0,9 m před skutečnou stopčárou. Čar je v mapě 27 a auta jezdí ke všem. Světla pro chodce má 14 přechodů místo původních pěti, nově i na křižovatce K138
- Jízdní pruhy se posunuly mezi skutečné čáry: na hlavních silnicích by jinak auta jela koly po čáře na 11,9 % délky, teď je to 3,0 %, na ostatních ulicích na 6,7 % místo 7,7 %
- Zkoušky značení bez Unrealu: 42 kontrol v pořádku, výška vozovek se proti dřívějšku nezměnila (103 tisíc bodů, rozdíl 0,000 mm), zkouška importu v pořádku, 30 běhů provozu po 3 minutách bez chyby (přes semafory 1 500 aut a 796 chodců, u čar zastavilo 1 046 aut). Když se stopčáry schválně posunou, zkouška to pozná
- Zkoušky značení ve hře (kopie projektu, 25. 12. 2026): import i doprava bez chyby, rozměry sedí na 0,0 cm. Postava přešla všech 36 přechodů tam i zpět, 72 ze 72. Na všech šesti křižovatkách nikdo nejel ani nešel na červenou a auta zastavila předkem 28 až 94 cm před začátkem skutečné čáry (měřeno z polohy modelu, 101 zastavení). Zkouška jednou nahlásila dva chodce na červenou, byl to planý poplach: měření začalo, když už na přechodu byli, a zkouška neviděla, že vyšli na zelenou. Nejvíc lidí přešlo u K129 (24 za minutu a půl), u K118 za celou zkoušku 10, u K138 7, u K324 2 a u K108 nikdo. K111 přechod nemá
- Skutečné značení je i ve skutečném projektu `GrandTourCZ` (25. 12. 2026, místní Git `2a24bf7`): import přes MCP trval 78 s a `doprava.py` 59 s, 62 modelů, odchylka rozměrů 0,0 cm, 174 míst k přecházení (36 se zebrou), 340 tras pro pěší a 48 sloupků semaforů. Čistý klon z téhle zálohy prošel ve hře: nastoupení, jízda, brzda i vystoupení, 72 ze 72 přechodů, u K118, K129 a K138 100 aut a 36 chodců přes semafory, nikdo na červenou, auta stojí předkem 29 až 94 cm před čarou. U K118 auto občas nestihne 12vteřinovou zelenou a čeká na další (nejdéle 73 s), nic se ale nezaseklo
- Parkovací stání podle dat města (25. 12. 2026, `pipeline/parkovani.py`): 629 vyznačených míst, z toho 78 podélných, 436 kolmých a 115 šikmých, 35 je vyhrazených pro vozíčkáře a má na zemi symbol. Na devíti parkovištích, která město nevede, jsou řady odečtené z leteckého snímku ČÚZK. Pod vyznačeným stáním je vždycky asfalt nebo dlažba, i kde barva na snímku vypadala jako trávník nebo štěrk. Vymyšlené čáry zmizely: podél ulic bez značení auta parkují dál, ale nic se tam nekreslí. Zaparkovaných aut je 517, z toho 272 na vyznačených místech
- Šipek na silnicích je 101 místo 51: směr a druh těch, u kterých město zná jen bod, je odečtený ze snímku ČÚZK (`sipky` v `pilot.json`). Nová kontrola „Šipky proti směru jízdy“ podle nich našla dvě místa, kde auta jezdila obráceně, než smějí (oba pásy Na Rychtářce u Tyršovy a smyčka na parkovišti autobusů), směry jsou opravené (`smery` v `pilot.json`)
- Přes Rooseveltův most jezdí auta oběma směry. Vypadl kvůli tomu, že se v půdorysu kříží s ulicí pod sebou; doprava teď rozlišuje, co vede nad čím
- Řidiči vidí červenou i za krátkým pruhem mezi dvěma křižovatkami. U K129 je takový pruh dlouhý jen 8 m a auto tam dřív občas zastavilo až metr a půl za čarou. Našla to zkouška bez Unrealu se semínkem 9. A koho chodec zastaví předkem až metr za čárou, ten už se na červenou nerozjede
- Import do Unrealu po sobě uklidí modely bloků, které v nové mapě nejsou. Dřív skončil chybou, když ve čtverci 252 × 252 m nezbylo žádné značení
- Zkoušky bez Unrealu po těchhle změnách: 43 kontrol a zkouška importu v pořádku, ze 128 běhů provozu po 3 minutách je 127 bez chyby (přes semafory 6 382 aut a 5 549 chodců, u čar zastavilo 3 826 aut, na červenou nikdo). V posledním (`--bez-hrace --seminko 8`) stálo jedno auto přes minutu ve frontě před přechodem, přes který šli lidé bez přestávky. Předchozí verze mapy měla ve stejně dlouhé zkoušce chyby tři. Od 26. 12. 2026 lidé po čtvrt minutě pustí auto, které před přechodem čeká, a zkouška prochází
- Ve hře vyzkoušeno v kopii projektu (25. 12. 2026): import má 61 modelů s odchylkou 0,0 cm, přes Rooseveltův most projelo za 130 s 17 aut oběma směry a kola měla nejhůř 2 cm od vozovky. Postava přešla všech 150 zkoušených stání (z obou stran 75 míst) a 72 přechodů. U všech šesti křižovatek se semafory po 95 s nikdo nejel ani nešel na červenou, auta u skutečných čar zastavila 115krát. Nastoupení, jízda, brzdění a vystoupení fungují
- Parkovací stání, šipky a provoz přes most jsou i ve skutečném projektu `GrandTourCZ` (25. 12. 2026, místní Git `f7f9ad4`): import přes MCP trval 88 s a `doprava.py` 62 s, 61 modelů, odchylka rozměrů 0,0 cm. Čistý klon z téhle zálohy prošel ve hře při 112 snímcích za sekundu: nastoupení, jízda, brzda i vystoupení, 12 z 12 stání pěšky, přes Rooseveltův most za 90 s 7 aut oběma směry, u K129 39 aut a 17 chodců přes semafory, nikdo na červenou. Přímo v otevřeném editoru zkouška neproběhla: s oknem na pozadí hra běží jen na 3 snímky za sekundu
- Skutečné šířky vozovek (25. 12. 2026, `pipeline/sirky.py`): kde je dokazují krajní a dělicí čáry, přechody, stopčáry, šipky, vyznačená stání nebo letecký snímek ČÚZK, je vozovka široká podle nich, ne podle odhadu. Přibylo 9 343 m² asfaltu (ze 111 066 na 120 409). Krajní čáry leží na svém místě na 7 449 m místo 4 122 m, k obrubníku se jich muselo přitáhnout jen 134 m místo 2 478 m
- Co to spravilo (stejné měření na staré a nové mapě): šipek je ve hře 150 místo 101 a nechybí žádná, chybějících stopčar 0 místo 8, přechodů mimo vozovku 0 místo 3. Stání, přes která auta při průjezdu zasahují, jsou 2 místo 37. Pruhů, které se mezi skutečné čáry nevešly, je 0 místo 28, u 11 dalších se posun povedl jen zčásti. Koly po čáře auta jedou na 0,5 % délky hlavních silnic místo 1,5 % a na 0,6 % ostatních ulic místo 2,1 %
- Přesnost: kraj vozovky poznaný ze snímku leží proti krajní čáře z dat města v polovině z 3 613 míst mezi −33 a +9 cm, v devíti z deseti mezi −63 a +37 cm (obrubník má být kousek za čárou, snímek ho tedy spíš podhodnocuje). Bez čar by šlo ze snímku změřit jen 16 % délky krajů, proto tam zůstal odhad
- Nové šířky ukázaly na chyby v provozu, opravené jsou v pravidlech i v přípravě tras. V pravidlech (`provoz/logika.py`): řidič nevjede za stopčáru, když by kvůli frontě zastavil těsně za ní, a na žlutou dojede ten, kdo by už před čárou nezastavil. V trasách: průjezdy křižovatkou si překážejí podle skutečných obrysů aut, krátký pruh nezačíná tam, kde by stojící auto překáželo vedlejšímu průjezdu, a chodec se po přechodu na semaforu nevrací hned zpátky
- Malé ostrůvky (25. 12. 2026): díra ve vozovce do 30 m² se zalije asfaltem, jen když na snímku není zřetelně tráva nebo dlažba. Zůstalo tak šest skutečných ostrůvků, které by jinak zmizely, i střed kruhového objezdu na konci Nádražní. Po tom objezdu auta dřív jezdila oběma směry, teď jen správně, proti směru hodinových ručiček
- Zkoušky šířek bez Unrealu (25. 12. 2026): všech 43 kontrol v pořádku se stejnými limity, zkouška importu v pořádku. Ze 150 běhů provozu po 3 minutách (i s narážením, bez hráče a všech šest křižovatek se semafory) prošlo 149, na staré mapě se stejnými semínky taky 149. Neprošel běh se semínkem 14: auta čekala přes minutu, protože přes přechod bez semaforu šli chodci jeden po druhém. Přes semafory projelo 8 041 aut a přešlo 4 720 chodců, na červenou nikdo, u čar zastavilo 4 187 aut předkem 0,1 až 3,0 m před nimi. Z 24 desetiminutových běhů prošlo 22 (na staré mapě 23), oba zbylé kvůli stejnému čekání na chodce, průměrná rychlost je 18,0 km/h proti 19,4
- Zkoušky šířek ve hře (kopie projektu, 25. 12. 2026): import má 61 modelů s odchylkou 0,0 cm. Autem prošlo 12 z 12 přejezdů mostů, 26 z 26 pruhů a 47 ze 48 obrubníků na posunutých krajích (jedno auto zastavila zeď 2,4 m za obrubníkem). V Pražské auto ve dvou z pěti průjezdů prudce zpomalilo vedle řady zaparkovaných aut, nejspíš o ni škrtlo. Pěšky prošlo 72 ze 72 přechodů, 171 ze 172 přechodů přes stání (za jedním stojí dům) a 493 ze 496 tras přes konce mostů, obrubníky a ostrůvky: dvě vedly po samém okraji lávky a postava spadla (terén se tam nezměnil), jedna skončila o 34 cm výš, než měla, nejspíš na zídce. Přes Rooseveltův most projelo 9 aut oběma směry, kola nejhůř 2 cm od vozovky. U všech šesti křižovatek se semafory nikdo nejel ani nešel na červenou a auta u čar zastavila 115krát, 29 až 32 cm před nimi. Po objezdu u Nádražní jela auta jen správným směrem. Nastoupení, jízda, brzdění a vystoupení fungují
- Skutečné šířky jsou i ve skutečném projektu `GrandTourCZ` (25. 12. 2026, místní Git `a71bed4`): import přes MCP trval 87 s a `doprava.py` 60 s, 61 modelů, odchylka rozměrů 0,0 cm, 423 úseků silnic, 163 míst k přecházení, 348 tras pro pěší a 53 sloupků semaforů. Čistý klon z téhle zálohy prošel ve hře: nastoupení, jízda, brzda i vystoupení, 72 ze 72 přechodů, 493 ze 496 tras chůze se stejnými třemi výjimkami jako v kopii, u křižovatky Americké a Ukrajinské za 50 s 18 aut přes semafory, nikdo na červenou, auta stojí předkem 27 až 31 cm před čarou
- Den a noc (25. 12. 2026, `do_unrealu/noc.py`, `do_unrealu/denni_doba.py`): slunce jde po obloze jako v Plzni začátkem května (východ asi v 5:50, západ asi ve 20:20), v noci svítí měsíc a hvězdy. Celý den trvá 48 minut, hra začíná v 15:45, držením klávesy N čas běží rychleji a vpravo nahoře se ukážou hodiny
- Všech 926 lamp v mapě po západu slunce svítí a vrhá stíny, rozsvěcejí se postupně během pár vteřin. Kde stojí, je z dat města. Druh žárovky data neuvádějí, je to odhad: hlavní ulice a parky mají bílé ledky, vedlejší ulice oranžový sodík, centrum teplé lucerny
- V noci svítí i okna a výklady (večer asi polovina oken, nad ránem skoro žádná, kdo kdy svítí, je vymyšlené), světla jedoucích aut a semafory. Radbuza si po setmění rozsvítí sama, když do ní sedneš, a při vystoupení zhasne. Prázdné zaparkované Radbuze už nesvítí brzdová světla
- Zkoušky dne a noci ve hře (kopie projektu, 25. 12. 2026): všech 926 lamp míří tam, kam má, večer se rozsvítí a ráno zhasnou všechny, světla má všech 45 jedoucích aut, přechod přes půlnoc funguje, herní den trvá 48,0 minuty. Nastoupení, jízda, brzdění, klávesa L a vystoupení v noci fungují. Rozsvěcení hrou necuklo, nejdelší snímek měl 18 ms
- Plynulost s nocí: 74 až 84 snímků za sekundu, ve dne i v noci stejně (neviditelný editor, 1600 × 900, bez omezení). Noc i se světly aut přidává asi 1 ms na snímek, lampy samy skoro nic
- Den a noc jsou i ve skutečném projektu `GrandTourCZ` (25. 12. 2026, místní Git `fa5f0e3`): převzaté přes Git z čisté kopie, kde prošlo celé pořadí skriptů (61 modelů, odchylka 0,0 cm, 926 lamp) i závěrečná zkouška ve hře. V Jendově editoru se noc zatím nehrála
- Katedrála sv. Bartoloměje zvenku (25. 12. 2026, `pamatky/katedrala.py`, `pipeline/pamatky.py`, `do_unrealu/pamatky.py`): vlastní model místo hrubého tvaru z dat města, 383 tisíc trojúhelníků ve 13 viditelných částech, osm vlastních obrázků povrchů. Má okna s kružbami, opěráky, římsy, portál se sochami, obě předsíně, Šternberskou kapli, sakristii, věž s ochozem a hodiny, které ukazují čas ve hře. Po setmění je nasvícená
- Odkud co je: půdorys, střechy a výška věže z modelu města a z měření ČÚZK. Okna, římsy a portály jsou rozměřené z půdorysů bakalářské práce a z fotek na Wikimedia Commons (odhad přesnosti 2 až 3 dm), drobné tesané kusy jsou jen podle vzhledu. Prošlo 84 fotek, autoři a licence jsou v `pamatky/zdroje.json`
- Jak sedí: střechy se od modelu města liší typicky o 0,18 m, výškou od povrchu ČÚZK o 0,43 m, prahy dveří leží nejvýš 12,4 cm od dlažby
- Zkoušky katedrály ve hře (kopie projektu, 25. 12. 2026): import mapy a 14 částí katedrály bez chyby, postava se o zeď zastavila ve všech 15 zkoušených směrech, na schody ke dvířkům na věž a k sakristii vystoupí a auto se o předsíň zastaví i v 50 km/h. První zkouška odhalila, že jižní předsíní se dalo projít dovnitř, od té doby to hlídá kontrola. Snímek trvá v pohledu na katedrálu 9,1 až 10,1 ms, s původním hrubým tvarem to bylo 8,5 až 8,8 ms
- Katedrála je i ve skutečném projektu `GrandTourCZ` (25. 12. 2026, místní Git `b77da8d`), převzatá přes Git ze zkušební kopie. Čistý klon z téhle zálohy se ve hře spustil a katedrála v něm vypadá stejně ve dne i v noci. V Jendově editoru se s ní zatím nehrálo
- Vnitřek katedrály (25. 12. 2026, `pamatky/katedrala_vnitrek.py`, `pamatky/katedrala_vybaveni.py`, `do_unrealu/interiery.py`): loď, presbytář, Šternberská kaple, podvěží a obě předsíně, 648 tisíc trojúhelníků. Má klenby, vitráže, hlavní a boční oltáře, kazatelnu, varhany na kruchtě, lavice, sochy, křížovou cestu a lustry. Deset dveřních křídel se otevírá samo, 23 světel svítí jen v okolí hráče a oko se uvnitř přizpůsobí šeru
- Odkud vnitřek je: rozvržení z půdorysů, sloupy, klenby, okna a vybavení podle 18 fotek zevnitř (všechny mezi těmi 84). Sochy, řezby a vzory vitráží jsou zjednodušené, vnitřek předsíní a podvěží je zčásti odhad
- Zkoušky vnitřku ve hře (kopie projektu, 25. 12. 2026): postava prošla hlavním vchodem, lodí, presbytářem, kaplí a oběma předsíněmi bez zaseknutí, do lavic a zdí se naráží, dveře se za hráčem zavřou. Snímek uvnitř trvá 9 až 10 ms ve dne i v noci. Zkouška odhalila, že venkovní zeď zevnitř zakrývala výhled z presbytáře do lodi a že z podlahy předsíní koukala dlažba. Obojí je opravené a hlídají to nové kontroly
- Vnitřek je i ve skutečném projektu `GrandTourCZ` (25. 12. 2026, místní Git `ea991bb`), převzatý přes Git. Čistý klon z téhle zálohy se ve hře spustil a prošel stejnou trasou. V Jendově editoru se v něm zatím nehrálo
- Ničení v katedrále (25. 12. 2026, `do_unrealu/niceni.py`, `niceni/`): rozbít jde 30 oken, 120 kusů vybavení (lavice, sochy, lustry, oltáře, varhany, kazatelna) a 10 dveřních křídel, se 14 kusy zhasne i jejich světlo. Postava hází dlažební kostkou (levé tlačítko myši, pravá spoušť), auto prorazí dveře a projede lavicemi, ze zdi po tvrdém nárazu odletí kameny, zvedne se prach a zůstane otisk. Každý materiál má vlastní zvuk. Stavba nespadne
- Zkoušky ničení ve hře (kopie projektu, 25. 12. 2026): auto ve 45 km/h rozbilo při průjezdu lodí kolem 20 kusů, hlavními dveřmi projelo v patnácti pokusech z patnácti (12 až 50 km/h), náraz do zdi v 60 km/h urazil 13 kamenů. Snímek trvá v klidu 9 až 11 ms, při bourání 18 až 24 ms, a jakmile auto odjede, do 20 vteřin se vrátí. Úlomky začnou mizet po 45 vteřinách. Zvuky jsou jen zkontrolované, že jsou zapojené, poslechnout si je musí Jenda
- Co zkoušky ničení odhalily a je opravené: lehké řezby pod těžkými deskami se nikdy neuklidnily a hra zůstala pomalá, rychlé úlomky propadaly podlahou o zavěšené dveře se auto občas zastavilo a po prvním spuštění skriptu se rozbitné dveře odpojily od závěsů (skript to teď sám kontroluje)
- Ničení je i ve skutečném projektu `GrandTourCZ` (25. 12. 2026, místní Git `0e0c250`), převzaté přes Git z čisté kopie, kde prošel celý postup od importu mapy po ničení i závěrečné zkoušky ve hře. V Jendově editoru se s ním zatím nehrálo. Celá katedrála je od 25. 12. 2026 i na GitHubu: projekt v soukromém repozitáři, skripty a hotová data ve veřejném
- Zkoušky bez Unrealu s vnitřkem: všech 53 kontrol mapy (od přidání ničení 55) v pořádku, zkouška importu 13 z 13. Ostatní data mapy zůstala beze změny
- Vlastní světlo listí, semaforů a aut se řídí hodnotou `Den`, ne `Noc`: krátce po západu slunce ubývá denní světlo rychleji, než přibývá noc, a stromy by jinak zeleně zářily. Proužek couvacích světel Radbuzy se s předními světly nerozsvěcí
- Zkoušky bez Unrealu po těchhle změnách: všech 43 kontrol mapy v pořádku, zkouška importu v pořádku, devět běhů provozu po 3 minutách (náhodně, s narážením, bez hráče a všech šest křižovatek se semafory) bez chyby. V připravené mapě se změnila jen čísla oken v `budovy.glb`
- Skutečná zem místo leteckého snímku (24. 12. 2026): asfaltové vozovky se značením, chodníky s dlažbou a 29,7 km obrubníků, dlážděné náměstí Republiky, tráva v parcích, parkoviště, koleje a řeka. Co kde leží, počítá `pipeline/povrchy.py`, zem rozřeže `pipeline/zem.py`, čáry a koleje kreslí `pipeline/znaceni.py`, obrázky povrchů dělá `zem/povrchy.py`
- Obrubník má 10 cm, u přechodů, u míst, kde se přechází vedlejší ulice, u vjezdů a mostů se snižuje. Vozovky zůstaly na milimetr tam, kde byly, zvedlo se jen okolí
- Rovná hladina řek (`pipeline/hladina.py`): v datech ČÚZK tekla voda na 23 % plochy do kopce, teď jen přes jez
- Zkoušky nové země v kopii projektu (24. 12. 2026): import do čisté kopie za 55 s, 47 modelů, výšky ve 36 bodech sedí. Auto projelo mosty 12× z 12 bez nárazu a přejelo 48 z 48 obrubníků. Postava přešla všech 120 konců mostů a 278 z 280 obrubníků (zbylé dva jsou jedno místo tam a zpět, kde stojí zeď). Hra běží na 120 snímcích za sekundu
- Nová zem je i ve skutečném projektu `GrandTourCZ` (24. 12. 2026): import přes MCP trval 57 s, 47 modelů, odchylka rozměrů i výšek 0,0 cm, uložená v místním Gitu (`ccafe78`). Kopie obnovená z téhle zálohy prošla ve hře: mosty 12× z 12 bez nárazu, chůze přes konce mostů a obrubníky 398 ze 400, nastoupení, jízda, brzda i vystoupení, 120 snímků za sekundu
- Trasy městem: z 87 jich 80 dojede (šest z nich až samostatně, ve skupině se auta na společném startu zaklínila do sebe). Šest nedojede stejně jako před novou zemí. Navíc teď nedojela trasa 64: vede tak těsně kolem rohu domu, že o průjezdu rozhoduje pár centimetrů, a při zkoušce s různým odstupem se tam auto zaseklo na staré i nové mapě
- Záloha projektu v Unrealu: místní Git ve složce `GrandTourCZ` (větev `hlavni`), obnova vyzkoušená (kopie obnovená ze zálohy s fasádami a stromy se spustila a auto v ní jezdí). Od 25. 12. 2026 je celý projekt i s historií také mimo počítač, v soukromém repozitáři `JendaNDT/GrandTourCZ` na GitHubu (první odeslání `05ab202`, 298 MB). Čerstvě stažená kopie souhlasila: stejný commit, 9 z 9 verzí, 375 souborů, `git fsck` bez chyby. Naposledy odesláno 26. 12. 2026 s celou Plzní (`0a8471c`). Novější commity jsou jen na počítači, dokud Jenda neřekne, ať se pošlou
- Import do Unrealu 5.9 (24. 12. 2026): prošel napoprvé za 38 s bez úprav skriptu, 32 modelů, odchylka rozměrů i výšek 0,0 cm
- Vyzkoušeno ve spuštěné hře: chůze, skok a náraz do zdi katedrály; letecký snímek sedí s domy (kontrola pohledem shora)
- Propojení Claude Code s editorem přes Unreal MCP: import šel spustit nástrojem `execute_python` v otevřeném editoru, bez úpravy `.uproject` (Python zapíná plugin All Toolsets). Skript musí začínat `await asyncio.sleep(0)`, jinak se zabalí do jedné vratné operace

## 🔄 Rozjeté (nedodělané)
- Nic

## 📝 TODO
### Památky
- Radnice s Císařským domem, františkánský kostel s klášterem, hlavní nádraží, brána Prazdroje, Západočeské muzeum, Pivovarské muzeum

### MVP (nutné pro v1)
- Doladit jízdu auta (zatím hodně drží a málo se naklání)
- Další zvuky: kroky, pískání pneumatik, vítr, náraz hráčova auta do zdi, město
- Víc druhů výkladů: všechny obchody mají podobné zboží, liší se hlavně nápisem a barvou

### Backlog (později)
- Nasvícení dalších památek a zemní světla (v datech města je jich 72, zatím jsou vynechaná)
- Počasí a roční období
- Čekající lidé na zastávkách, zábradlí a sloupky na chodnících
- Svézt se tramvají: nastoupit, jízdní řád na tabuli, hlášení zastávek
- Semafory s tlačítkem pro chodce, šipky pro odbočení, noční blikající žlutá a zvuk pro nevidomé
- Nastupovat i do zaparkovaných aut
- Stébla trávy zblízka (teď je trávník jen obrázek)
- Zvednuté chodníky na mostech
- Skutečné šířky ulic bez značení, hlavně v historickém centru. Ze snímku ČÚZK jde poznat jen asi 16 % jejich krajů, pomohla by Digitální technická mapa kraje, podle které jsou už udělané čtverce kolem centra. V centru by ale změnila hotové a odzkoušené ulice
- Autobusy a trolejbusy (další část MHD po tramvajích, jízdní řád už je stažený) a jiná auta než Radbuza a její karoserie
- Hustší provoz podle ulice a denní doby
- Policie, mise, dabing, autorádia
- Plzeňský kraj jako možné DLC, viz „Zvětšování mapy“ (odložené, je k němu jen návrh)
- Krajina za hranicí města: teď tam zem končí a v dálce je jen modrý pruh
- Okna na úzkých výstupcích fasád (pod 1,9 m): dům s takhle členěnou stěnou má teď zeď bez oken (třeba x −936, y 20)
- Lampy zavěšené na lanech nad ulicí (jen v devíti čtvercích kolem centra jich je v datech města asi 120)

## 🐛 Známé bugy
- Do tramvaje se nedá nastoupit, kromě řidiče v ní nikdo nejede a na zastávkách nikdo nečeká
- Tramvaje jezdí celý den podle běžného všedního dne, víkend, prázdniny a výluky hra nezná. Když hráč trať na dlouho zablokuje, vozy se za ním seřadí a interval se vyrovná až za několik minut
- Kde stojí trolejové sloupy a kterými světly na křižovatce se tramvaj řídí, je odhad. Vlastní tramvajová návěstidla na mapě nejsou
- Tramvaj po nárazu nevykolejí, jen zastaví
- Rozbité věci v katedrále se samy neopraví, celé jsou zase až po novém spuštění hry. Postava při hodu nehýbe rukou, chodci na ničení nereagují a stavba sama spadnout nemůže
- Ve zdi po nárazu zůstane jen světlý otisk a odletí z ní kameny, skutečná díra v ní nevznikne
- Když auto zůstane stát na hromadě trosek, snímek trvá asi 16 ms místo 9, dokud neodjede
- V katedrále se nedá na věž, na kruchtu ani do sakristie, zvenku není okny vidět dovnitř a chodci do ní nechodí. Sochy a reliéfy jsou zjednodušené
- Reflektory u katedrály nevrhají stíny a na sousední domy ani na auta nesvítí. Kde ve skutečnosti stojí a jak silně svítí, je odhad
- Semafory mají pevné časy, na počet aut nereagují a sousední křižovatky na sebe nenavazují. Tlačítko na sloupku pro chodce je jen na ozdobu
- Na křižovatce K111 nejsou semafory pro chodce: žádný přechod tam není v datech města ani na leteckém snímku, přes silnici tam vede lávka
- Hráče semafory nijak neomezují, za jízdu na červenou se nic nestane
- Jízdní pruhy, přednosti, jednosměrky a trasy chodců jsou odvozené z tvaru ulic a ze značek, na složitých křižovatkách nemusí odpovídat skutečnosti
- V jedoucích autech není vidět řidič a řidiči neobjíždějí překážku, jen před ní stojí a troubí. Když hráč odjede, auto se časem uklidí
- Sražení chodci se po chvíli uklidí a nikdo na nehodu nereaguje
- Na vnějším okraji mapy auta mizí asi 4 m za krajem země
- Přes přechod bez semaforu pouštějí auta chodce jednoho po druhém. Když jich jde souvislý proud, čeká fronta asi čtvrt minuty, pak lidé auto pustí
- Chybí 10,8 % značek (druhy, které skript neumí nakreslit, nebo pro ně není volné místo) a 1,8 % lamp. Zemní světla a lampy zavěšené na lanech jsou vynechané schválně
- Natočení značek data neobsahují, počítá se ze směru jízdy: na složitých křižovatkách může některá koukat špatně. Město navíc upozorňuje, že u silnic I. až III. třídy nemusí být data aktuální
- Dvě místa na zkušebních trasách pro chodce (zeď u x −217, y −463 a lávka x −417, y −320) vycházejí stejně jako před vybavením ulic
- Dva podchody pro pěší (pod mostky x 70, y −75 a u Ukrajinské x 190, y 437) nemají v terénu průchod, v datech ČÚZK jsou zasypané
- Konec mostu U Jána má v modelu města zvýšenou hranu, na vozovce je tam schod asi 10–14 cm
- Průjezdy domem má model města většinou jako plnou zeď, v centru třeba na x 100, y 36 a x −308, y 114: hráč s autem tam narazí. Auta a chodci tamtudy od 26. 12. 2026 nechodí ani nejezdí, kvůli zdem v cestě z něj vypadlo 17 vedlejších uliček a dvorů. Otevřít průjezdy v modelu domů by šlo ručně
- Nápověda „E: nastoupit / vystoupit“ je jen ladicí text vlevo nahoře
- Při nasedání projde tělo místy 1–4 cm do dveří, prahu nebo stropu (měřeno po 0,1 s), z běžného pohledu to vidět není
- Vnitřek auta je jednoduchý: sedačky, palubka a volant, budíky na palubce nejsou
- Při hře v editoru svítí vlevo nahoře žluté varování „[VSM] Non-Nanite Marking Job Queue overflow“ (stíny). Nesouvisí s autem, postavou ani stromy: zůstane, i když se schovají, a bylo tam i před nastupováním. Hra přitom běží na 120 snímcích za sekundu, příčina v mapě zatím není dohledaná
- Chodníky na mostech nejsou zvednuté ani dlážděné, zůstal na nich světlý beton
- Jeden moderní dům u parkovacího pruhu (x 150, y 215) má přes okna kusy zdi: v datech města jsou tam dvě stěny do 6 cm od sebe. Bylo to tak už před novou zemí
- Dlažba na chodnících se v zatáčkách nestáčí, má jeden směr pro celý kus chodníku
- Břeh řeky je zubatý po dvou metrech a u nábřežních zdí místy trčí špička kamení
- Asi 12 % vysoké zeleně nemá svůj strom (kontrola „Vysoká zeleň bez stromu“, limit 20 %)
- Pořád je začátek května a měsíc je vždycky v úplňku. V noci jezdí stejně aut a chodí stejně lidí jako ve dne
- Při nízkém slunci projde mezi domy naproti úzký proužek světla a kreslí na zeď tenkou čáru, nejspíš škvírou mezi sousedními domy
- Oblast za hranicí města je v noci vidět jako prázdná obloha se září města, ve dne jako tmavě modrý pruh na obzoru
- Unreal hru neposouvá, když je editor minimalizovaný: zkoušky přes MCP pak zůstanou viset
- 60 objektů se nedotýká země (například přístřešky nástupišť) – seznam je v `popis_dlazdice.json`, projít ručně
- Stavba, která leží přes hranici čtverců, patří celá jednomu z nich: dlouhý most nebo zeď se proto ukáže podrobně, až když se načte ten její
- Ulice bez značení a místa k parkování u obrubníku bez čar mají šířku odhadnutou podle typu ulice, ne změřenou. Na dvou vyznačených stáních (Na Poříčí a Denisovo nábřeží) auta při průjezdu zasahují přes čáru. Pět značek z dat města (přechody, stopčáry a šipky) leží na vjezdech a ve dvorech, kam v mapě žádná silnice nevede: jsou tam jen nakreslené a auta tam nejezdí. Jeden dělicí ostrůvek (Na Rychtářce u Tyršovy) vypadá na snímku jako asfalt a chodník v zatáčce Americké u Prokopovy vycházel jako vozovka, oba jsou proto zadané ručně (`ostruvky` v `pilot.json`)
- Na severním parkovišti (x −470, y −403) se řady z dat města neshodují se snímkem ČÚZK: auta na něm stojí kolmo k nim a povrch je starý. Nejspíš se předělávalo až po vyfocení, ve hře jsou řady podle města
- Dvě šipky u x −160, y 333 jsou na snímku pod stromem, jejich směr neznám, a proto ve hře nejsou
- Kolejí na nádraží je víc než v datech: ZABAGED zná jednu osu, ostatní jsou doplněné souběžně po 4,9 m
- Za hranicí města není zem ani zábrana, auto i postava tam spadnou
- Zjednodušený čtverec v dálce nemá lampy, značky ani auta a stromy v něm jsou hrubší. Přepnutí na podrobný je na 450 m vidět, když se na ně hráč dívá z výšky
- U podjezdu U Prazdroje chybí v modelu města železniční most u nástupiště a kolem x 760, y 500 se technická mapa neshoduje s leteckým snímkem (křižovatka se nejspíš přestavovala)
- Za hranicí města mapa končí rovným okrajem čtverců: město v ní je celé, z okolních obcí jen to, co se do krajních čtverců vešlo
- Na 62 vedlejších ulicích a dvorech auta nejezdí: v cestě tam stojí dům nebo zeď z modelu města, nebo osa ulice vede mimo vozovku. Hráč tam vjet může
- Dopravní ostrůvky přímo na ose ulice ve hře nejsou, auta by do nich najížděla
- Které přechody mají světla a jak se na dělených ulicích spojují do jedné křižovatky, je odhad podle dopravních detektorů a vzdálenosti. Regensburská je v provozu jen směrem na jih
- Mosty, které v modelu města chybí, mají jen jednoduché zábradlí. Asi na dvaceti místech je sklon ulice srovnaný ručně a dvě krátké rampy jsou doplněné, jejich výšky jsou odhad
- Solární panely na loukách (třeba v Křimicích u Chebské) vypadají ve hře jako pruhy asfaltu, příprava mapy je na snímku nepozná`n- Pár aut, lamp a značek je vynechaných, protože by stály v jízdním pruhu nebo v trase chodců
- Kde se smí parkovat u obrubníku bez značení, je pořád odhad, i mimo centrum
- Unreal při importu hlásí u budov „nearly zero tangents“ (plochy s nulovou velikostí v datech města), na pohled to nevadí

## 🏗️ Klíčová rozhodnutí
- **Rozbít jde vybavení, okna a dveře, stavba ne:** zdi jsou jeden pevný tvar, jinak by hra počítala tisíce kamenů pořád. Kde do zdi něco tvrdě narazí, odletí pár kamenů a zůstane otisk
- **Úlomky vyrábí Unreal předem, ne až při nárazu:** ve hře se jen uvolní, takže náraz hru nezasekne. Na disku to zabere asi 280 MB
- **Rozbité věci po minutě klidu postupně mizí:** jinak by se v katedrále hromadily a hra by se zpomalovala. Velká hromada ubývá pomalu, protože zmizelý kus pohne okolními a těm se čas počítá znovu. Co drží ve zdi nebo v podlaze, zůstane
- **Památky se modelují skriptem podle fotek, ne ze samotných fotek:** licence Commons by jinak přešla i na obrázky ve hře a na fotkách je světlo a lidi. Fotky slouží jen k měření a porovnání
- **Do památky se naráží přes zvláštní hrubý tvar:** podrobný model má statisíce trojúhelníků a postava by se zasekávala o každou římsu
- **Vnitřek staveb je pořád načtený v téže mapě:** vchází se bez čekání a výkon to skoro nestojí. Zhasínají se jen světla, když je hráč dál než 60 m
- **Noční nasvícení katedrály si počítá materiál:** skutečné reflektory by stály výkon, takhle nestojí skoro nic
- **Vlastní provoz místo MassTraffic a MassCrowd:** projekt je jen v Blueprintech a ukázkový obsah Epicu do něj nepatří. Celá logika je v jednom souboru v Pythonu (`provoz/logika.py`), který se dá vyzkoušet za minutu bez Unrealu a skript ho sám přeloží do Blueprintu
- **Provoz jezdí po pevných trasách, fyzika se zapne až po nárazu:** 45 aut tak hru nezpomalí a nemůžou se samy vybourat
- **Jedoucí auta mají stejné modely jako zaparkovaná:** kola, světla a blinkry rozhýbe materiál podle čísel, která posílá Blueprint
- **Semafory jen tam, kde je mají data:** město zveřejňuje smyčky ve vozovce i s číslem řadiče křižovatky. Podle typu silnic by se hádalo a semafory by stály i tam, kde nejsou
- **Kde město čáru nevede, ve hře není:** data jsou v pilotním čtverci skoro úplná a odhad byl horší než nic: z 81 odhadnutých přechodů data potvrdila 13 a dělicí čáru mělo navíc 50 ze 77 vedlejších ulic. Chodci tam přecházejí dál, jen bez zebry
- **Šipka, která nesedí do našeho pruhu, se vynechá, ne posune:** posunutá by ukazovala z jiného pruhu, než ze kterého se tam doopravdy odbočuje
- **Jízdní pruh končí u skutečné stopčáry, ne u hranice křižovatky:** auto tak zastaví na správném místě bez výjimek v pravidlech provozu
- **Časy semaforů se počítají při přípravě mapy, hra je jen přehrává:** kontrola tak ještě před hrou ověří, že se nikdy nepotkají dva směry, které si překážejí. Proti sobě smí mít zelenou i odbočující auta, dají si přednost
- **Projekt z Unrealu má vlastní soukromý repozitář:** v jeho historii jsou smazané soubory ze šablon Epicu a ty se veřejně šířit nemají. Veřejný `Grand-Tour-CZ` má skripty, data a vlastní modely
- **Unreal 5.9:** Jenda ho má nainstalovaný, je to ostrá verze a Unreal MCP je v ní zapnutý rovnou. Ukázkové město City Sample PCG Epic připravil pro 5.8 a podpora 5.9 není potvrzená; kdyby nešlo otevřít, nainstaluje se 5.8 vedle jen na prohlížení
- **Čtverce mají vlastní úrovně, které hra načítá sama, ne World Partition:** World Partition jde skriptem založit, ale velikost jeho mřížky a načítání se z Pythonu nastavit nedají. Takhle zůstalo centrum beze změny a čtverec jde připravit, naimportovat i vyměnit samostatně
- **Provoz a chodci se počítají pro celou mapu najednou:** hranici čtverců vůbec neznají. Krátké seznamy jsou v `provoz.json`, dlouhé (miliony bodů tras) v `provoz.bin`, který je proti textu asi desetkrát menší
- **Dlouhé seznamy tras jsou v několika datových assetech (`DA_Provoz_…`), ne v Blueprintu ani v mapě:** Blueprint si je ukládá i jako text a mapa by s nimi přerostla 100 MB, které GitHub u jednoho souboru dovolí
- **Terén se tam, kde se od měření stavělo, bere z novějšího povrchu:** holý terén ČÚZK je v některých čtvrtích starší než dnešní haly, parkoviště a sjezdy a ulice by vedly metry pod zemí nebo nad ní. Letecké snímky (DMP OK) jsou novější, ale vidí i střechy a stromy, proto se z nich bere jen plocha, na kterou se dá plynule dojít ze známé země
- **Mosty a nájezdy, které v modelu města chybí, se doplňují samy:** jednoduchá deska se zábradlím ve výšce podle terénu a technické mapy. Bez nich by silnice u řeky nebo nad tratí spadla dolů
- **Dálniční tunel Valík je zadaný ručně:** žádná otevřená data neříkají, jak vypadá uvnitř. Portály a výšky jsou podle výškopisu, šířka a obklad jsou odhad
- **Dvě ulice jsou vynechané ručně** (`zrusene_ulice` v `mapa.json`): na jedné dnes stojí prodejní hala, druhá je krátký vjezd na mezi, který by dělal schody v ulici pod ním
- **Dělená ulice má na křižovatce jeden plán světel:** auta i lidé by jinak zůstávali stát mezi oběma půlkami. Přes ostrůvek užší než 4,5 m se přechází najednou, na zelenou se na něm nečeká
- **Obrázky povrchů se ukládají v plné přesnosti:** zabere to o něco víc místa, ale jinak by se tráva a dlažba pár kilometrů od náměstí roztáhly do pruhů
- **Import po čtyřech čtvercích a nejvýš ve třech editorech:** každý editor si bere 10 až 17 GB paměti a po pár čtvercích ji nevrací. Se čtyřmi by 64 GB nestačilo
- **Tramvaje jezdí podle skutečného řádu, ale ve skutečných minutách:** den ve hře trvá 48 minut. Kdyby se řád zrychlil s ním, jezdilo by třicetkrát víc vozů a stály by za sebou v koloně. Z řádu se proto bere pořadí zastávek a interval v každé hodině
- **Každá linka je jeden okruh a poloha tramvaje jediné číslo:** všechny vozy ve městě tak jezdí pořád a skoro nic to nestojí, kreslí se jen ty u hráče. Intervaly se nerozpadnou, když hráč odjede jinam
- **Tramvaj je součást našeho provozu, ne zvláštní systém:** auta ji pouštějí, čekají za ní a ona brzdí před nimi, všechno podle stejných pravidel v `provoz/logika.py`, která se dají zkoušet bez Unrealu
- **Tramvaj je smyšlená:** skutečné vozy a jejich nátěr by potřebovaly licenci
- **Hra zůstává u Plzně, další území až časem jako DLC:** rozhodl Jenda 26. 12. 2026. Nejdřív se dotáhne tahle mapa
- **Kraj ne ve stejné podrobnosti jako město:** podle změřených čísel by se nevešel ani na disk, ani do rozumného času
- **V Gitu je jen centrum, ostatních 170 čtverců ne:** kdykoli se dají vyrobit znovu, data přípravou mapy a kusy v Unrealu importem. V projektu mají 4,5 GB v 10 028 souborech (největší 7 MB), připravená data 7,2 GB (největší soubor 66 MB). GitHub by je po souborech vzal, ale každý nový import je změní skoro všechny a historie by rostla o gigabajty. Projekt obnovený ze zálohy proto má podrobné jen centrum, dokud se znovu nespustí `importuj_soubezne.py`. Rychlejší je zkopírovat složky `Content/GrandTour/Ctverce`, `Mapy/Ctverce` a `Dalka` na jiný disk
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
- **Rozsah expozice je omezený (ve dne 0,5–2,2):** jinak Unreal pod stromy přepálí všechno, co je na slunci. V noci se posune na −2,1 až −0,6, na šero si oko začne zvykat ještě před západem slunce
- **Lampy svítí přes MegaLights v Unrealu:** stíny všech 926 lamp stojí stejně jako stíny jedné, klasické stíny byly v noci až o 4 ms na snímek pomalejší
- **Lampy se jako světla objeví až ve hře, v editoru je pořád den:** mapa zůstane malá a práce v editoru se nezpomalí
- **Svítící okna jsou součást obrázků fasád:** číslo okna je uložené v modelu domu, a tak se rozsvěcejí jednotlivě a nic nestojí
- **Zem je pořád jeden model rozřezaný podle povrchů, ne vrstvy na sobě:** hrany jsou ostré i zblízka a nic neproblikává. Jen čáry a koleje jsou tenká vrstva 4–15 mm nad zemí bez kolizí
- **Vozovka se nehýbe, zvedají se chodníky:** jízda a mosty byly vyzkoušené, změna výšky vozovky by je rozbila. Rozšířené kraje proto srovná `vozovky.dorovnej` jen dál od osy, u os a u mostů zůstala výška stejná
- **Vozovka se rozšíří jen tam, kde to něco dokazuje:** čára, značka, vyznačené stání nebo snímek. Odhad z okolních ulic by se od skutečnosti lišil stejně jako dosavadní odhad a nešel by zkontrolovat
- **Značení na dvorech se kreslí, ale silnice z něj není:** kde mapa ulici nemá, auta nejezdí a čára je jen na asfaltu dvora
- **Letecký snímek zůstal jen v přípravě dat:** pozná se podle něj tráva a štěrk ve dvorech a jejich odstín, ve hře už není
- **Hladina se srovnává na nejnižší místa v okolí 61 m:** laser vodu neměří a výšky jsou přes řeku jen natažené od břehu k břehu
- **Skutečné firmy na značkách nejsou:** v datech města jsou i jména firem a hotelů u vyhrazeného stání, ve hře je místo nich obecný nápis. Úřady, řeky a místa zůstaly
- **Lampy, lavičky, koše a auta se sází jako stromy, značky jsou samostatný model:** tisíce kusů tak hru skoro nezpomalí a každá značka přitom může mít jiný nápis
- **Zaparkovaná auta vznikají z Radbuzy:** jeden skript, čtyři karoserie, barvu a SPZ dostane každý kus až v Unrealu
- **Stěny budov sahají 2 m pod zem:** tak je kreslí město schválně, neopravovat

## 🗺️ Zvětšování mapy
- **Hotovo (26. 12. 2026): celá Plzeň, 171 čtverců, 174 km².** Změřeno: stažená data 2,7 GB, pracovní soubory při výpočtu 75 GB, hotová data 7,2 GB, v projektu 4,5 GB. Příprava trvá asi hodinu a čtvrt (součet změřených kroků), import do Unrealu asi hodinu a dvacet minut se třemi editory naráz
- **Plzeňský kraj je odložený, možná bude časem jako DLC. Je k němu jen návrh, nic se nestahuje ani nestaví.** Kraj má 7 646 km², tedy asi 7 500 čtverců. Kdyby byl celý tak podrobný jako město, vyšlo by to podle změřených čísel z Plzně (odhad) na 315 GB hotových dat, 195 GB v projektu, přes 3 TB pracovních souborů a skoro 60 hodin importu. Takhle to tedy nejde
- **Navržený postup pro kraj:**
  1. Krajina za hranicí města: zjednodušený terén s lesy, poli, vodou a hlavními silnicemi, nejdřív asi 10 km kolem Plzně. Město by přestalo končit hranou a obzor by nebyl prázdný
  2. Silnice mezi městy: podrobný pás kolem hlavních tahů, aby se dalo dojet do dalších měst
  3. Města a obce jedno po druhém: domy z půdorysů a výšek ČÚZK, silnice a chodníky z Digitální technické mapy kraje
- **Co v kraji chybí proti Plzni:** 3D model budov (Zeměměřický úřad ho pro celou republiku chystá k začátku roku 2030), otevřená data o lampách, značkách, čarách a semaforech. Tam by se muselo doplňovat podle pravidel, ne podle skutečnosti
- **Kolik by se stahovalo (odhad z několika listů):** terén 4,3 GB, technická mapa 1,3 GB. Povrch a letecký snímek mají pro celý kraj každý přes 100 GB, braly by se proto jen pro města a okolí silnic

## 📁 Stav souborů
- `priprav_mapu.py` – hlavní skript
- `mapa.json` – které čtverce mapa má
- `ctverce/` – ruční opravy čtverců mimo centrum, stejná pole jako v `pilot.json`
- `pilot.json` – umístění centra a jeho ručně doplněné nájezdy, povrchy, přechody, šipky, stání, směry a ostrůvky
- `pipeline/` – stahování, terén, hladina, povrchy, šířky vozovek, značení, budovy, fasády, stromy, silnice, srovnání vozovek, jízdní pruhy, trasy chodců, jízdní řád, koleje, troleje a okruhy tramvají, kontroly, náhled
- `niceni/` – skripty na dlažební kostku, odlomky kamene a prach a na zvuky rozbíjení
- `pamatky/` – skripty na významné stavby (zatím katedrála, zvlášť vnějšek, vnitřek a vybavení), jejich povrchy a seznam předloh s autory
- `zem/` – skript na obrázky povrchů
- `fasady/` – skripty na obrázky fasád a střech (první běží v Blenderu)
- `stromy/` – skript na modely stromů
- `ulice/` – skripty na lampy, lavičky, koše, značky, semafory, tabulky zastávek a zaparkovaná auta (auta v Blenderu)
- `vystup/` – hotová data pro Unreal (7,2 GB: 171 čtverců po 16 až 159 MB, k tomu památky, obrázky povrchů a fasád). Složky čtverců mimo centrum nejsou v Gitu, vyrobí je `priprav_mapu.py`
- `auta/` – skripty na model auta (Blender), na zvuky auta a na ciferník rychloměru
- `postava/` – skripty na postavu, její kostru, pohyby a látky a na osm chodců (Blender)
- `do_unrealu/` – import mapy, materiály a stromy, stavba hráče, auta, provozu, tramvají, dne s nocí, dveří a světel uvnitř staveb a ničení, překladač pravidel do Blueprintu, společné nástroje a návod
- `tramvaj/` – skripty na model tramvaje, její zvuky a náhled v Blenderu
- `provoz/` – pravidla provozu, tramvají a chodců, ze stejného souboru běží zkouška i hra
- `testy/` – zkouška importu a provozu bez Unrealu
- `nahled/` – 3D náhled do prohlížeče
- `data/` – stažená surová data (nejsou v Gitu, stáhnou se znovu)
