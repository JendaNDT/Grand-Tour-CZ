# Grand Tour CZ – Project Status
*Naposled aktualizováno: 24. 12. 2026*

## 🎯 Co to je
Hra ve stylu GTA ve skutečné České republice, postavená z otevřených geodat.
Stack: Unreal Engine 5.9 + Unreal MCP + Claude Code, příprava dat v Pythonu.

## ⏭️ Příští krok
**Vybrat další krok z MVP níže.** Mapa je naimportovaná a dá se po ní chodit.
Běží na Jendově počítači (Ryzen 9 9950X3D, RTX 5080 16 GB, 64 GB RAM, 1,33 TB volno) v projektu `GrandTourCZ` (Third Person, Blueprint), mapa `/Game/GrandTour/Mapy/plzen_centrum`. Výsledek posledního importu je v `do_unrealu/posledni_import.txt`.

## ✅ Hotovo
- Příprava mapy jedním příkazem (`python priprav_mapu.py`): stažení, převod, kontrola, náhled
- Pilotní čtverec 1008 × 1008 m: terén, 829 budov, 234 mostů, zdí a dalších staveb, 18,6 km silnic a ulic s názvy
- 7 automatických kontrol přesnosti, všechny v pořádku (budovy sedí na 11 cm vodorovně a 9 cm výškově)
- 3D náhled v prohlížeči i na mobilu
- Import do Unrealu 5.9 (24. 12. 2026): prošel napoprvé za 38 s bez úprav skriptu, 32 modelů, odchylka rozměrů i výšek 0,0 cm
- Vyzkoušeno ve spuštěné hře: chůze, skok a náraz do zdi katedrály; letecký snímek sedí s domy (kontrola pohledem shora)
- Propojení Claude Code s editorem přes Unreal MCP: import šel spustit nástrojem `execute_python` v otevřeném editoru, bez úpravy `.uproject` (Python zapíná plugin All Toolsets). Skript musí začínat `await asyncio.sleep(0)`, jinak se zabalí do jedné vratné operace

## 🔄 Rozjeté (nedodělané)
- Nic

## 📝 TODO
### MVP (nutné pro v1)
- Srovnání terénu pod silnicemi a kolem mostů
- Jízda autem po pilotním čtverci
- Stromy (z rozdílu povrchu a terénu)
- České fasády a střechy místo jednobarevných ploch

### Backlog (později)
- Doprava a chodci (MassTraffic, MassCrowd)
- Policie, mise, dabing, autorádia
- Rozšíření na další čtverce a města
- Panelové sídliště (v pilotním čtverci skoro není)

## 🐛 Známé bugy
- Silnice pod mosty kopírují terén až k hladině řeky – vyřeší se spolu se srovnáním terénu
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
- **Stěny budov sahají 2 m pod zem:** tak je kreslí město schválně, neopravovat

## 📁 Stav souborů
- `priprav_mapu.py` – hlavní skript
- `pilot.json` – umístění čtverce
- `pipeline/` – stahování, terén, budovy, silnice, kontroly, náhled
- `vystup/` – hotová data pro Unreal
- `do_unrealu/` – importní skript a návod
- `testy/` – zkouška importu bez Unrealu
- `nahled/` – 3D náhled do prohlížeče
- `data/` – stažená surová data (nejsou v Gitu, stáhnou se znovu)
