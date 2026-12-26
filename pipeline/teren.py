"""Terén: výšková mapa pro Unreal a letecký snímek."""
import numpy as np
import rasterio
import shapely
from PIL import Image
from scipy.ndimage import map_coordinates

from .nastaveni import SUROVA
from .souradnice import jtsk_na_utm, ramecek_jtsk, utm_na_jtsk
from .stahovani import stahni

VYSKY = "https://ags.cuzk.gov.cz/arcgis2/rest/services/{}/ImageServer/exportImage"
ORTOFOTO = "https://ags.cuzk.gov.cz/arcgis1/rest/services/ORTOFOTO/MapServer/export"


# Rastry se stahují po čtvercích 1 × 1 km v S-JTSK, společných pro celou mapu. Sousední čtverce mapy tak čtou stejná data a nic se nestahuje dvakrát.
DILEK_M = 1000
RASTRY = {"dmr5g": ("dmr5g", 2.0), "dmp": ("dmp", 1.0)}          # model ČÚZK a velikost bodu v metrech
BOD_SNIMKU = 0.25
# Povrch má ČÚZK po půl metru. Při stažení po metru server vybere vždycky stejný ze sousedních bodů, takže hodnota nepatří středu políčka,
# ale místu o kousek vedle (východ, sever). Změřeno porovnáním s půlmetrovými výřezy na třech místech, sedí u všech bodů.
POSUN_VYBERU = {"dmp": (0.75, -0.25)}


def _dilky(b):
    """Čísla kilometrových dílků, které zakryjí rámeček."""
    return [(i, j) for j in range(b[1] // DILEK_M, -(-b[3] // DILEK_M)) for i in range(b[0] // DILEK_M, -(-b[2] // DILEK_M))]


def _zakryva(pilot, i, j, okraj=30):
    """Zasahuje dílek do čtverce? Čtverec mapy je proti S-JTSK natočený a rohové dílky rámečku nebývají potřeba."""
    t = np.linspace(0, DILEK_M, 41)
    x, y = np.meshgrid(i * DILEK_M + t, j * DILEK_M + t)
    e, n = jtsk_na_utm(x.ravel(), y.ravel())
    return bool(((e > pilot.vychod_0 - okraj) & (e < pilot.vychod_0 + pilot.velikost_m + okraj) & (n > pilot.sever_0 - okraj) & (n < pilot.sever_0 + pilot.velikost_m + okraj)).any())


def _soubor_dilku(druh, i, j):
    return SUROVA / "cuzk" / f"{druh}_{i}_{j}.{'jpg' if druh == 'ortofoto' else 'tif'}"


def _stahni_dilek(druh, i, j):
    bbox = ",".join(str(v * DILEK_M) for v in (i, j, i + 1, j + 1))
    cil = _soubor_dilku(druh, i, j)
    if druh == "ortofoto":
        bodu = int(DILEK_M / BOD_SNIMKU)
        return stahni(ORTOFOTO, cil, dict(bbox=bbox, bboxSR=5514, imageSR=5514, size=f"{bodu},{bodu}", format="jpg", f="image"), typ=b"\xff\xd8")
    model, krok = RASTRY[druh]
    bodu = int(DILEK_M / krok)
    return stahni(VYSKY.format(model), cil, dict(bbox=bbox, bboxSR=5514, imageSR=5514, size=f"{bodu},{bodu}", format="tiff", pixelType="F32",
                                                 interpolation="RSP_NearestNeighbor", f="image"), typ=(b"II", b"MM"))


def stahni_rastr(pilot, druh):
    return [_stahni_dilek(druh, i, j) for i, j in _dilky(ramecek_jtsk(pilot)) if _zakryva(pilot, i, j)]


def _rastr(pilot, druh):
    """Složí dílky do jednoho obrazu, který pokrývá čtverec. Vrátí data a převod na S-JTSK."""
    dilky = [d for d in _dilky(ramecek_jtsk(pilot)) if _zakryva(pilot, *d)]
    i0, j1 = min(i for i, _ in dilky), max(j for _, j in dilky) + 1
    sirka, vyska = max(i for i, _ in dilky) + 1 - i0, j1 - min(j for _, j in dilky)
    krok = BOD_SNIMKU if druh == "ortofoto" else RASTRY[druh][1]
    n = int(DILEK_M / krok)
    data = np.zeros((vyska * n, sirka * n, 3), "uint8") if druh == "ortofoto" else np.full((vyska * n, sirka * n), np.nan)
    for i, j in dilky:
        kam = data[(j1 - 1 - j) * n:(j1 - j) * n, (i - i0) * n:(i - i0 + 1) * n]
        cesta = _stahni_dilek(druh, i, j)
        if druh == "ortofoto":
            kam[:] = np.asarray(Image.open(cesta).convert("RGB"))
            continue
        with rasterio.open(cesta) as r:
            d = r.read(1).astype("float64")
            if r.nodata is not None:
                d[d == r.nodata] = np.nan
        d[(d < 50) | (d > 1700)] = np.nan
        kam[:] = d
    dx, dy = POSUN_VYBERU.get(druh, (0, 0))
    return data, rasterio.transform.from_origin(i0 * DILEK_M + dx, j1 * DILEK_M + dy, krok, krok)


def _vzorkuj(data, transform, e, n, rad=1):
    """Hodnoty rastru (v S-JTSK) v bodech zadaných v UTM."""
    x, y = utm_na_jtsk(e, n)
    sl, ra = ~transform * (x, y)
    return map_coordinates(data, [ra - 0.5, sl - 0.5], order=rad, mode="nearest")


def mrizka(pilot, krok=1.0, okraj=0.0):
    """Souřadnice bodů od severozápadu (první řádek = sever)."""
    pocet = int(round(pilot.velikost_m / krok)) + (1 if okraj == 0 else 0)
    p = np.arange(pocet) * krok + okraj
    return np.meshgrid(pilot.vychod_0 + p, pilot.sever_0 + pilot.velikost_m - p)


def nacti_teren(pilot):
    """Holý terén DMR 5G v mřížce bodů po 1 m."""
    teren = _vzorkuj(*_rastr(pilot, "dmr5g"), *mrizka(pilot))
    if np.isnan(teren).any():
        raise RuntimeError(f"V terénu chybí {int(np.isnan(teren).sum())} bodů.")
    return teren


def hladina_rybnika(obvod):
    """Jedna výška pro celou stojatou vodu. Počítá se z celého obvodu (UTM), i když do okna čtverce zasahuje jen kousek, aby vyšla všude stejně.
    Laser se od vody neodráží a u břehů bývá výškopis vyšší, proto dolní čtvrtina bodů, ne průměr."""
    krok = 1.0 if obvod.area < 5000 else 4.0
    x0, y0, x1, y1 = (v / krok for v in obvod.bounds)
    e, n = (v.ravel() * krok for v in np.meshgrid(np.arange(np.ceil(x0), x1), np.arange(np.ceil(y0), y1)))
    uvnitr = shapely.contains_xy(obvod, e, n)
    x, y = (np.asarray(v) for v in utm_na_jtsk(e[uvnitr], n[uvnitr]))
    vysky = [np.empty(0)]
    for i, j in sorted(set(zip((x // DILEK_M).astype(int).tolist(), (y // DILEK_M).astype(int).tolist()))):
        cesta = _soubor_dilku("dmr5g", i, j)
        if cesta.exists():                                                    # rybník může vyčnívat z mapy
            with rasterio.open(cesta) as r:
                d, tady = r.read(1), (x // DILEK_M == i) & (y // DILEK_M == j)
                sl, ra = ~r.transform * (x[tady], y[tady])
                vysky.append(d[np.clip(ra.astype(int), 0, d.shape[0] - 1), np.clip(sl.astype(int), 0, d.shape[1] - 1)].astype(float))
    vysky = np.concatenate(vysky)
    vysky = vysky[(vysky > 50) & (vysky < 1700)]
    return float(np.percentile(vysky, 25)) if len(vysky) else None


def nacti_povrch(pilot):
    """Povrch se střechami a stromy (DMP OK), bod po 1 m. Hledají se v něm stromy a kontrolují výšky domů."""
    return _rastr(pilot, "dmp")

def vyska_v(pilot, teren, e, n):
    ra = pilot.sever_0 + pilot.velikost_m - np.asarray(n, float)
    return map_coordinates(teren, [ra, np.asarray(e, float) - pilot.vychod_0], order=1, mode="nearest")


def uloz_vyskovou_mapu(pilot, teren):
    """16bitový PNG pro Unreal. Rozsah výšek je společný pro celou ČR, aby dlaždice navazovaly."""
    rozsah = pilot.vyska_max_m - pilot.vyska_min_m
    if teren.min() < pilot.vyska_min_m or teren.max() > pilot.vyska_max_m:
        raise RuntimeError("Terén je mimo nastavený výškový rozsah.")
    kody = np.rint((teren - pilot.vyska_min_m) / rozsah * 65536).clip(0, 65535).astype("uint16")
    cil = pilot.vystup / "teren_x0_y0.png"
    Image.fromarray(kody).save(cil)
    return cil, rozsah / 512 * 100


def precti_vyskovou_mapu(pilot, cil):
    kody = np.asarray(Image.open(cil)).astype("float64")
    return kody / 65536 * (pilot.vyska_max_m - pilot.vyska_min_m) + pilot.vyska_min_m


def nacti_snimek(pilot):
    """Letecký snímek v S-JTSK: (barvy bodů, převod na souřadnice)."""
    return _rastr(pilot, "ortofoto")


def uloz_ortofoto(pilot, cil=None, krok=0.5):
    """Letecký snímek srovnaný do čtverce, bod po půl metru."""
    obr, t = nacti_snimek(pilot)
    e, n = mrizka(pilot, krok, krok / 2)
    x, y = utm_na_jtsk(e, n)
    sl, ra = ~t * (x, y)
    kanaly = [map_coordinates(obr[..., k], [ra - 0.5, sl - 0.5], order=1, mode="nearest", output="float32") for k in range(3)]
    vystup = cil or pilot.vystup / "ortofoto_x0_y0.jpg"
    vystup.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.stack(kanaly, -1).round().clip(0, 255).astype("uint8")).save(vystup, quality=88)
    return vystup
