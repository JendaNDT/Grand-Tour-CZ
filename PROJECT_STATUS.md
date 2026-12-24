# Grand Tour CZ – Project Status
*Naposled aktualizováno: 24. 12. 2026*

## 🎯 Co to je
Hra ve stylu GTA ve skutečné České republice, postavená z otevřených geodat.
Stack: Unreal Engine 5.9 + Unreal MCP + Claude Code, příprava dat v Pythonu, vlastní modely skriptem v Blenderu 5.3.

## ⏭️ Příští krok
**Doladit jízdu podle Jendova pocitu, pak stromy a české fasády.** Auto Radbuza jezdí, čísla pro motor, brzdy, přilnavost a kameru jsou nahoře v `do_unrealu/auto.py`. Projekt v Unrealu má zálohu jen na stejném disku, chybí kopie mimo počítač.
Běží na Jendově počítači (Ryzen 9 9950X3D, RTX 5080 16 GB, 64 GB RAM, 1,33 TB volno) v projektu `GrandTourCZ` (Third Person, Blueprint), mapa `/Game/GrandTour/Mapy/plzen_centrum`. Výsledek posledního importu je v `do_unrealu/posledni_import.txt`.

## ✅ Hotovo
- Příprava mapy jedním příkazem (`python priprav_mapu.py`): stažení, převod, kontrola, náhled
- Pilotní čtverec 1008 × 1008 m: terén, 829 budov, 234 mostů, zdí a dalších staveb, 18,6 km silnic a ulic s názvy
- 10 automatických kontrol, všechny v pořádku (budovy sedí na 11 cm vodorovně a 9 cm výškově)
- Terén srovnaný pro jízdu (24. 12. 2026, `pipeline/vozovky.py`): největší schod na vozovce klesl z 5,97 m na 14 cm, díry mezi břehem a mosty jsou zasypané, vozovky vyhlazené, silnice v datech vedou po mostech ve výšce mostovky
- Nová mapa naimportovaná a vyzkoušená ve hře: postava přešla 120× konce mostů (tři stopy, oba směry) a přeběhla šest velkých mostů bez zaseknutí, ze 4610 bodů silnic a mostů změřených paprskem se jen jeden liší o víc než 5 cm (chodník u opěrné zdi, 12 cm)
- 3D náhled v prohlížeči i na mobilu
- První auto Radbuza (24. 12. 2026): smyšlený český liftback, model vyrábí `auta/radbuza.py` v Blenderu, do Unrealu ho postaví `do_unrealu/auto.py`. Klávesa E nastoupí a vystoupí, W/S plyn a brzda, A/D řízení, mezerník ruční brzda, Tab kamera, L světla, Backspace postaví převrácené auto na kola
- Auto změřené ve hře (ve zkušební kopii projektu): 0–100 za 8,9 s, ze 100 na 0 za 28,5 m, po 42 s 164 km/h. Autopilot projel 6 mostů oběma směry bez nárazu. Z 87 tras po městě (16,5 km) dojel 81, na terénu se nezasekl ani jednou: 4 trasy skončily o dům, u 2 vypršel čas těsně před cílem
- Auto je i ve skutečném projektu `GrandTourCZ` (24. 12. 2026): přenesené jako hotové soubory ze zkušební kopie, plugin ChaosVehiclesPlugin zapnutý, v editoru vyzkoušené nastoupení, rozjezd, ruční brzda a brzdová světla. Spuštění `auto.py` z menu v otevřeném editoru zatím vyzkoušené není, stavba běžela jen z příkazové řádky
- Záloha projektu v Unrealu: místní Git ve složce `GrandTourCZ` (větev `hlavni`), obnova vyzkoušená (276 z 276 souborů shodných)
- Import do Unrealu 5.9 (24. 12. 2026): prošel napoprvé za 38 s bez úprav skriptu, 32 modelů, odchylka rozměrů i výšek 0,0 cm
- Vyzkoušeno ve spuštěné hře: chůze, skok a náraz do zdi katedrály; letecký snímek sedí s domy (kontrola pohledem shora)
- Propojení Claude Code s editorem přes Unreal MCP: import šel spustit nástrojem `execute_python` v otevřeném editoru, bez úpravy `.uproject` (Python zapíná plugin All Toolsets). Skript musí začínat `await asyncio.sleep(0)`, jinak se zabalí do jedné vratné operace

## 🔄 Rozjeté (nedodělané)
- Nic

## 📝 TODO
### MVP (nutné pro v1)
- Doladit jízdu auta (zatím hodně drží a málo se naklání)
- Zvuk motoru a interiér auta (skla jsou neprůhledná, řidič není vidět)
- Stromy (z rozdílu povrchu a terénu)
- České fasády a střechy místo jednobarevných ploch

### Backlog (později)
- Doprava a chodci (MassTraffic, MassCrowd)
- Policie, mise, dabing, autorádia
- Rozšíření na další čtverce a města
- Panelové sídliště (v pilotním čtverci skoro není)

## 🐛 Známé bugy
- Dva podchody pro pěší (pod mostky x 70, y −75 a u Ukrajinské x 190, y 437) nemají v terénu průchod, v datech ČÚZK jsou zasypané
- Konec mostu U Jána má v modelu města zvýšenou hranu, na vozovce je tam schod asi 10–14 cm
- Dvě ulice vedou v datech skrz dům (x 100, y 36 a x −308, y 114), nejspíš průjezdy, které model města nemá; auto tam narazí do zdi
- Nápověda „E: nastoupit / vystoupit“ je jen ladicí text vlevo nahoře
- Mostovky jsou jednobarevné, letecký snímek je jen na terénu
- 60 objektů se nedotýká země (například přístřešky nástupišť) – seznam je v `popis_dlazdice.json`, projít ručně
- Zdi a mosty na okraji přesahují čtverec, nejdelší asi o 200 m – oříznout při napojování dalších čtverců
- Šířky silnic jsou odhad podle typu, ne změřené
- Za okrajem čtverce není zem ani zábrana, z náměstí je to na západ jen asi 160 m
- Unreal při importu hlásí u budov „nearly zero tangents“ (plochy s nulovou velikostí v datech města), na pohled to nevadí

## 🏗️ Klíčová rozhodnutí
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
- **Základ jízdy je ze šablony aut v enginu:** do veřejného repozitáře ji nedáváme, `auto.py` si ji zkopíruje z instalace Unrealu
- **Blender na auta, fasády, stromy a pouliční vybavení, mapa zůstává v Pythonu:** oboje jde pouštět skriptem bez klikání
- **Stěny budov sahají 2 m pod zem:** tak je kreslí město schválně, neopravovat

## 📁 Stav souborů
- `priprav_mapu.py` – hlavní skript
- `pilot.json` – umístění čtverce a ručně doplněné nájezdy
- `pipeline/` – stahování, terén, budovy, silnice, srovnání vozovek, kontroly, náhled
- `vystup/` – hotová data pro Unreal
- `auta/` – skript na model auta pro Blender
- `do_unrealu/` – import mapy, stavba auta a návod
- `testy/` – zkouška importu bez Unrealu
- `nahled/` – 3D náhled do prohlížeče
- `data/` – stažená surová data (nejsou v Gitu, stáhnou se znovu)
