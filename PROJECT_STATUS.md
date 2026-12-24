# Grand Tour CZ – Project Status
*Naposled aktualizováno: 24. 12. 2026*

## 🎯 Co to je
Hra ve stylu GTA ve skutečné České republice, postavená z otevřených geodat.
Stack: Unreal Engine 5.8 (C++ projekt) + Unreal MCP + Claude Code, příprava dat v Pythonu.

## ⏭️ Příští krok
**Nainstalovat Unreal Engine 5.8 a dostat do něj terén a budovy pilotního čtverce.**
Běží na Jendově počítači (Ryzen 9 9950X3D, RTX 5080 16 GB, 64 GB RAM, 1,33 TB volno). Hodnoty pro import jsou ve `vystup/plzen_centrum/popis_dlazdice.json`, v editoru ještě nejsou vyzkoušené.

## ✅ Hotovo
- Příprava mapy jedním příkazem (`python priprav_mapu.py`): stažení, převod, kontrola, náhled
- Pilotní čtverec 1008 × 1008 m: terén, 829 budov, 234 mostů, zdí a dalších staveb, 18,6 km silnic a ulic s názvy
- 7 automatických kontrol přesnosti, všechny v pořádku (budovy sedí na 11 cm vodorovně a 9 cm výškově)
- 3D náhled v prohlížeči i na mobilu

## 📝 TODO
### MVP (nutné pro v1)
- Import do Unrealu a ověření, že orientace a měřítko sedí
- Srovnání terénu pod silnicemi a kolem mostů
- Jízda autem a chůze po pilotním čtverci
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

## 🏗️ Klíčová rozhodnutí
- **Unreal 5.8, ne 5.9:** ukázkové město City Sample PCG připravil Epic pro 5.8, podpora 5.9 není ověřená
- **Pilot 1 × 1 km v centru Plzně:** Plzeň má otevřený 3D model, čtverec má historii i průmysl a je dost malý na doladění
- **Měřítko 1:1, souřadnice EPSG:25833, výšky Bpv 80–1680 m:** stejné pro celou ČR, aby na sebe další čtverce navazovaly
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
- `nahled/` – 3D náhled do prohlížeče
- `data/` – stažená surová data (nejsou v Gitu, stáhnou se znovu)
