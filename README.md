# Grand Tour CZ

Hra ve stylu GTA zasazená do skutečné České republiky, postavená z otevřených dat v Unreal Engine 5.8.

Kde projekt je a co následuje, najdeš v [PROJECT_STATUS.md](PROJECT_STATUS.md).

## Co už tu je

Nástroj, který z veřejných dat připraví jeden čtverec mapy (1008 × 1008 m) pro Unreal. Pilotní čtverec je centrum Plzně od náměstí Republiky po Prazdroj.

| Soubor ve `vystup/plzen_centrum/` | Co obsahuje |
|---|---|
| `teren_x0_y0.png` | výšková mapa pro Unreal, 1009 × 1009 bodů po 1 m, 16 bitů |
| `budovy_x0_y0.glb` | 3D model budov, mostů a zdí v metrech |
| `silnice_x0_y0.json` | silnice, ulice s názvy, koleje, cesty, voda a zeleň |
| `ortofoto_x0_y0.jpg` | letecký snímek |
| `popis_dlazdice.json` | hodnoty pro import do Unrealu a výsledky kontrol |

## Prohlížení

Stáhni si projekt a dvojklikem otevři `nahled/index.html`. Potřebuješ jen prohlížeč a internet.

## Nová příprava dat

Potřebuješ Python 3.12 nebo 3.13. Poprvé nainstaluj knihovny:

```bash
pip install -r requirements.txt
```

Pak stačí jeden příkaz:

```bash
python priprav_mapu.py
```

Skript data stáhne, převede, zkontroluje a obnoví náhled. Na konci vypíše u každé kontroly OK, nebo CHYBA. Co už jednou stáhl, podruhé nestahuje. Umístění čtverce se mění v `pilot.json`; budovy se zatím umí načíst jen pro Plzeň.

## Zdroje dat

- Terén (DMR 5G), povrch (DMP OK), ortofoto a ZABAGED: © ČÚZK, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.cs)
- 3D model budov 2024: [město Plzeň, otevřená data](https://opendata.plzen.eu/public/opendata/detail/238)
- Korekční mřížka pro převod souřadnic: ČÚZK přes [cdn.proj.org](https://cdn.proj.org), CC BY 4.0

Uvedení ČÚZK jako zdroje je podmínka licence a musí být i v titulcích hry.
