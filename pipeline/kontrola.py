"""Kontroly, že terén, budovy a silnice na sebe opravdu sedí. Každá buď projde, nebo ne."""
import numpy as np

from . import silnice, teren as T, vozovky
from .souradnice import _prevodniky, jtsk_na_utm, utm_na_jtsk


def rastr_strech(objekty, t, tvar, do_jtsk=True):
    """Nejvyšší bod budov v každém políčku rastru (NaN = žádná budova)."""
    v = np.full(tvar, np.nan)
    for o in objekty:
        x, y = utm_na_jtsk(o.body[:, 0], o.body[:, 1]) if do_jtsk else (o.body[:, 0], o.body[:, 1])
        sl, ra = ~t * (np.asarray(x), np.asarray(y))
        for a, b, c in o.strechy:
            xs, ys, zs = sl[[a, b, c]] - 0.5, ra[[a, b, c]] - 0.5, o.body[[a, b, c], 2]
            i0, i1 = max(int(np.ceil(xs.min())), 0), min(int(np.floor(xs.max())), tvar[1] - 1)
            j0, j1 = max(int(np.ceil(ys.min())), 0), min(int(np.floor(ys.max())), tvar[0] - 1)
            d = (ys[1] - ys[2]) * (xs[0] - xs[2]) + (xs[2] - xs[1]) * (ys[0] - ys[2])
            if i1 < i0 or j1 < j0 or abs(d) < 1e-9:
                continue
            gx, gy = np.meshgrid(np.arange(i0, i1 + 1), np.arange(j0, j1 + 1))
            w0 = ((ys[1] - ys[2]) * (gx - xs[2]) + (xs[2] - xs[1]) * (gy - ys[2])) / d
            w1 = ((ys[2] - ys[0]) * (gx - xs[2]) + (xs[0] - xs[2]) * (gy - ys[2])) / d
            w2 = 1 - w0 - w1
            uvnitr = (w0 >= -1e-9) & (w1 >= -1e-9) & (w2 >= -1e-9)
            h = w0 * zs[0] + w1 * zs[1] + w2 * zs[2]
            okno = v[j0:j1 + 1, i0:i1 + 1]
            okno[uvnitr] = np.fmax(okno[uvnitr], h[uvnitr])
    return v


def _posun_strech(strechy, povrch, krok, dosah=6):
    """Hledá posun, při kterém střechy nejlépe sedí na nezávisle měřený povrch."""
    j, i = np.nonzero(np.isfinite(strechy))
    ok = (j >= dosah) & (j < strechy.shape[0] - dosah) & (i >= dosah) & (i < strechy.shape[1] - dosah)
    j, i = j[ok], i[ok]
    h = strechy[j, i]
    chyba = {}
    for dj in range(-dosah, dosah + 1):
        for di in range(-dosah, dosah + 1):
            r = np.abs(povrch[j + dj, i + di] - h)
            chyba[dj, di] = np.nanmean(np.minimum(r, 5))
    dj, di = min(chyba, key=chyba.get)
    def jemne(m, s, p):  # vrchol paraboly mezi třemi sousedy
        jm = m - 2 * s + p
        return 0.0 if jm <= 0 else float(np.clip((m - p) / (2 * jm), -0.5, 0.5))
    def c(a, b):
        return chyba.get((a, b), chyba[dj, di])
    sj = dj + jemne(c(dj - 1, di), c(dj, di), c(dj + 1, di))
    si = di + jemne(c(dj, di - 1), c(dj, di), c(dj, di + 1))
    rozdil = povrch[j, i] - h
    return float(np.hypot(si, sj) * krok), float(np.nanmedian(rozdil)), len(j)


def zkontroluj(pilot, teren, png, budovy, linie, plochy, mosty):
    kontroly = []

    def pridej(nazev, hodnota, jednotka, mez, vysvetleni):
        kontroly.append(dict(nazev=nazev, hodnota=round(float(hodnota), 3), jednotka=jednotka, mez=mez,
                             v_poradku=bool(abs(hodnota) <= mez), vysvetleni=vysvetleni))

    # 1. převod souřadnic
    presny, _ = _prevodniky()
    pridej("Přesnost převodu souřadnic", presny.accuracy * 100, "cm", 5,
           "Udávaná přesnost převodu s korekční mřížkou ČÚZK.")

    # 2. výšková mapa po uložení
    zpet = T.precti_vyskovou_mapu(pilot, png)
    pridej("Ztráta při uložení výškové mapy", np.abs(zpet - teren).max() * 100, "cm", 1.3,
           "Největší rozdíl mezi terénem a uloženým souborem pro Unreal.")

    # 3. budovy stojí na zemi
    # Město kreslí stěny schválně 2 m pod zem, proto neporovnáváme spodek modelu,
    # ale úroveň země, ze které město počítá výšku budovy.
    zeme, nad_zemi = [], []
    for o in budovy:
        nejnizsi = T.vyska_v(pilot, teren, o.body[:, 0], o.body[:, 1]).min()
        zeme.append(o.atributy["nejvyssi_bod_m"] - o.atributy["vyska_m"] - nejnizsi)
        if o.body[:, 2].min() - nejnizsi > 0.3:
            nad_zemi.append(o.id)
    pridej("Úroveň země pod budovami", np.median(zeme), "m", 0.5,
           "Typický rozdíl mezi zemí podle města Plzně a terénem ČÚZK.")

    # 4. střechy proti nezávislému leteckému měření
    povrch, t = T.nacti_povrch(pilot)
    strechy = rastr_strech(budovy, t, povrch.shape)
    posun, vyska, pocet = _posun_strech(strechy, povrch, abs(t.a))
    pridej("Vodorovný posun střech", posun, "m", 0.75,
           f"Proti nezávislému povrchu ČÚZK, porovnáno {pocet} míst.")
    pridej("Výškový rozdíl střech", vyska, "m", 0.5, "Typický rozdíl výšky střech proti povrchu ČÚZK.")

    # 5. ulice nevedou skrz domy
    from rasterio.transform import from_origin
    krok = 0.5
    t2 = from_origin(pilot.vychod_0, pilot.sever_0 + pilot.velikost_m, krok, krok)
    n = int(pilot.velikost_m / krok)
    pudorys = np.isfinite(rastr_strech(budovy, t2, (n, n), do_jtsk=False))
    zasah = celkem = 0
    for l in linie:
        if l["druh"] not in ("silnice", "silnice_neevidovana", "ulice"):
            continue
        g = l["geometrie"]
        b = np.array([g.interpolate(d).coords[0] for d in np.arange(0, g.length, 1.0)])
        sl, ra = ~t2 * (b[:, 0], b[:, 1])
        zasah += pudorys[np.clip(ra.astype(int), 0, n - 1), np.clip(sl.astype(int), 0, n - 1)].sum()
        celkem += len(b)
    pridej("Ulice vedoucí skrz domy", zasah / celkem * 100, "%", 3,
           "Podíl délky ulic pod půdorysem budovy (průjezdy a podloubí jsou v pořádku).")

    # 6. žádná vozovka není v datech dvakrát
    zdvojeno, vsechny = silnice.zdvojena_delka(linie)
    pridej("Zdvojené vozovky", zdvojeno / vsechny * 100, "%", 1, "Podíl délky, kde by dvě vozovky ležely na sobě.")

    # 7. po silnicích, ulicích a mostech se dá projet
    schody, sklony = vozovky.jizda(pilot, teren, linie, mosty)
    pridej("Největší schod na vozovce", schody[:, 0].max() * 100, "cm", 20,
           "Největší výškový rozdíl na půl metru jízdy ve třech stopách, i na mostech a jejich nájezdech. Limit je výška vysokého obrubníku.")
    pridej("Hrbolaté vozovky", (schody[:, 0] > 0.05).mean() * 100, "%", 0.5, "Podíl délky, kde je na půl metru rozdíl přes 5 cm.")
    pridej("Nejprudší stoupání", sklony[:, 0].max() * 100, "%", 18,
           "Na pěti metrech jízdy. Větší sklon znamená, že v terénu nejspíš chybí násep nebo nájezd.")
    return kontroly, dict(pokryti_budovami=float(pudorys.mean()), nad_zemi=nad_zemi)
