"""Terén: výšková mapa pro Unreal a letecký snímek."""
import numpy as np
import rasterio
from PIL import Image
from scipy.ndimage import map_coordinates

from .nastaveni import SUROVA
from .souradnice import ramecek_jtsk, utm_na_jtsk
from .stahovani import stahni

VYSKY = "https://ags.cuzk.gov.cz/arcgis2/rest/services/{}/ImageServer/exportImage"
ORTOFOTO = "https://ags.cuzk.gov.cz/arcgis1/rest/services/ORTOFOTO/MapServer/export"


def _stahni_vysky(pilot, model, krok, b, jmeno=None):
    cil = SUROVA / pilot.nazev / f"{jmeno or model}.tif"
    stahni(VYSKY.format(model), cil, dict(
        bbox=",".join(map(str, b)), bboxSR=5514, imageSR=5514,
        size=f"{int((b[2]-b[0])/krok)},{int((b[3]-b[1])/krok)}", format="tiff", pixelType="F32",
        interpolation="RSP_NearestNeighbor", f="image"), typ=(b"II", b"MM"))
    with rasterio.open(cil) as r:
        data = r.read(1).astype("float64")
        if r.nodata is not None:
            data[data == r.nodata] = np.nan
        data[(data < 50) | (data > 1700)] = np.nan
        return data, r.transform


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
    """Holý terén DMR 5G v mřížce 1009 × 1009 bodů po 1 m."""
    data, t = _stahni_vysky(pilot, "dmr5g", 2, ramecek_jtsk(pilot))
    teren = _vzorkuj(data, t, *mrizka(pilot))
    if np.isnan(teren).any():
        raise RuntimeError(f"V terénu chybí {int(np.isnan(teren).sum())} bodů.")
    return teren


def nacti_povrch(pilot, polomer=250):
    """Výřez povrchu se střechami a stromy (DMP OK) kolem středu. Slouží jen ke kontrole.

    Server ČÚZK posílá tato data pomalu, proto jen 500 × 500 m místo celého čtverce.
    """
    x, y = utm_na_jtsk(*[np.array([v]) for v in pilot.stred])
    x, y = round(float(x[0])), round(float(y[0]))
    return _stahni_vysky(pilot, "dmp", 0.5, (x - polomer, y - polomer, x + polomer, y + polomer))


def nacti_povrch_cely(pilot):
    """Povrch se střechami a stromy pro celý čtverec, bod po 1 m. Hledají se v něm stromy."""
    return _stahni_vysky(pilot, "dmp", 1, ramecek_jtsk(pilot), "dmp_cely")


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


def stahni_ortofoto(pilot):
    b = ramecek_jtsk(pilot)
    sirka = 3600
    vyska = round(sirka * (b[3] - b[1]) / (b[2] - b[0]))
    return stahni(ORTOFOTO, SUROVA / pilot.nazev / "ortofoto.jpg", dict(
        bbox=",".join(map(str, b)), bboxSR=5514, imageSR=5514,
        size=f"{sirka},{vyska}", format="jpg", f="image"), typ=b"\xff\xd8"), b


def uloz_ortofoto(pilot, krok=0.5):
    cil, b = stahni_ortofoto(pilot)
    obr = np.asarray(Image.open(cil).convert("RGB")).astype("float32")
    t = rasterio.transform.from_bounds(*b, obr.shape[1], obr.shape[0])
    e, n = mrizka(pilot, krok, krok / 2)
    kanaly = [_vzorkuj(obr[..., k], t, e, n) for k in range(3)]
    vysledek = Image.fromarray(np.stack(kanaly, -1).round().clip(0, 255).astype("uint8"))
    vystup = pilot.vystup / "ortofoto_x0_y0.jpg"
    vysledek.save(vystup, quality=88)
    return vystup
