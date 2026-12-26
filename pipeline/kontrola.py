"""Kontroly, že terén, budovy a silnice na sebe opravdu sedí. Každá buď projde, nebo ne."""
import numpy as np

from . import silnice, teren as T, vozovky
from .souradnice import _prevodniky, jtsk_na_utm, utm_na_jtsk

PRES_HRANICI = 2.0           # tolik metrů za hranicí čtverce se jízda a voda ještě hodnotí
U_JEZU = 15.0                # metrů kolem čáry jezu, kde voda smí padat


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
    if not len(j):
        return 0.0, 0.0, 0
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


def diry_ve_zdech(pilot, teren, stavby, kazda=7, na_m2=0.35, tolerance=0.02):
    """Podíl náhodných bodů na původních zdech města, na kterých v nové fasádě nic není. Bere každý sedmý dům, vrátí i počet bodů."""
    r, chybi, celkem = np.random.default_rng(1), 0, 0
    for o, materialy in stavby[::kazda]:
        zdi = [t for _, _, t, stena in o.kusy if stena]
        if not zdi:
            continue
        a, b, c = (o.body[np.concatenate(zdi)[:, i]] for i in range(3))
        n = r.poisson(np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2 * na_m2)
        a, b, c = (np.repeat(v, n, axis=0) for v in (a, b, c))
        u = r.random((len(a), 2))
        u = np.where(u.sum(1, keepdims=True) > 1, 1 - u, u)
        body = a + (b - a) * u[:, :1] + (c - a) * u[:, 1:]
        body = body[body[:, 2] > T.vyska_v(pilot, teren, body[:, 0], body[:, 1]) + 0.05]     # co je pod zemí, není vidět
        x, z = pilot.mistni(body[:, 0], body[:, 1])
        p = np.column_stack([x, body[:, 2] - pilot.vyska_pocatku_m, z])
        t = np.concatenate([np.asarray(cast[0], float)[cast[3]] for casti in materialy.values() for cast in casti])
        a, e1, e2 = t[:, 0], t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
        n = np.cross(e1, e2)
        d2 = np.einsum("ij,ij->i", n, n)
        dobre = d2 > 1e-12
        a, e1, e2, n, d2 = a[dobre], e1[dobre], e2[dobre], n[dobre], d2[dobre]
        for kus in np.array_split(p, max(len(p) // 400, 1)):
            w = kus[:, None] - a[None]
            vzdal = np.abs(np.einsum("pti,ti->pt", w, n)) / np.sqrt(d2)
            g = np.einsum("pti,ti->pt", np.cross(e1[None], w), n) / d2
            b_ = np.einsum("pti,ti->pt", np.cross(w, e2[None]), n) / d2
            kryto = (vzdal < tolerance) & (g > -1e-3) & (b_ > -1e-3) & (g + b_ < 1.001)
            chybi += int((~kryto.any(1)).sum())
        celkem += len(p)
    return chybi / max(celkem, 1), celkem


def _nase(pilot, mista):
    """Jen řádky (hodnota, východ, sever, …) z tohohle čtverce a kousku přes hranici. Okraj hodnotí ten, komu patří: jen on zná svoje mosty."""
    e, n = pilot.stred
    pul = pilot.jadro_m / 2 + PRES_HRANICI
    uvnitr = np.maximum(np.abs(mista[:, 1] - e), np.abs(mista[:, 2] - n)) < pul
    return np.concatenate([np.zeros((1, mista.shape[1])), mista[uvnitr]])


def _pod_autem(zem, znaceni, pilot, pul_auta=1.0):
    """Podíl délky ulic, kde by auto jedoucí středem mělo pod koly něco jiného než vozovku."""
    import shapely
    mimo = celkem = 0.0
    pul = pilot.jadro_m / 2 + PRES_HRANICI
    mapa = shapely.box(-pul, -pul, pul, pul)
    kde = shapely.union_all([zem.plochy.v_rovine, znaceni.na_mostech, zem.plochy.podle_druhu.get("kolejiste")]).buffer(0.01)
    for o in zem.plochy.osy:
        for g in shapely.get_parts([g.intersection(mapa.buffer(-pul_auta)) for g in o["na_zemi"]]):
            if g.geom_type != "LineString" or g.is_empty:
                continue
            mimo += sum(shapely.difference(g.offset_curve(z * pul_auta), kde).length for z in (1, -1)) / 2
            celkem += g.length
    return mimo / max(celkem, 1)


def _voda_do_kopce(zem, jezy, pilot):
    """Kolik procent hladiny má větší sklon než 1 : 10, když se nepočítá U_JEZU metrů kolem jezů, které vede ZABAGED."""
    import shapely
    voda = np.array([d == "voda" for d, _ in zem.oblasti])[zem.oblast]
    voda &= np.abs(zem.troj.mean(1)).max(1) < pilot.jadro_m / 2 + PRES_HRANICI
    b, z = zem.troj[voda], zem.z[voda]
    u, v = (np.column_stack([b[:, k] - b[:, 0], z[:, k] - z[:, 0]]) for k in (1, 2))
    n = np.cross(u, v)
    plocha = np.abs(n[:, 2]) / 2
    prudke = np.hypot(n[:, 0], n[:, 1]) > 0.1 * np.abs(n[:, 2])
    if jezy and prudke.any():
        prudke[prudke] = ~shapely.dwithin(shapely.union_all(jezy), shapely.points(b[prudke].mean(1)), U_JEZU)
    return 100 * float(plocha[prudke].sum() / max(plocha.sum(), 500.0))           # v čtverci s jedinou louží by rozhodl jeden trojúhelník u břehu


def _nad_mostem(pilot, zem, mosty):
    """O kolik nejvýš zvednuté chodníky přerostly mostovku (metry). Zem, která byla nad mostovkou už v datech, se nepočítá."""
    import shapely
    from .zem import mostovka
    nejvic = 0.0
    for m in mosty:
        troj, z = mostovka(pilot, m)
        r = np.random.default_rng(5).dirichlet((1, 1, 1), (len(troj), 40))
        b, h = np.einsum("tpk,tkc->tpc", r, troj).reshape(-1, 2), np.einsum("tpk,tk->tp", r, z).reshape(-1)
        uvnitr = shapely.contains_xy(zem.puvodni_desky[id(m)].buffer(-0.3), *b.T) & (np.abs(b).max(1) < zem.pul - 1)
        if not uvnitr.any():
            continue
        b, h = b[uvnitr], h[uvnitr]
        nejvic = max(nejvic, (zem.vyska(*b.T) - np.maximum(h, zem.puvodni(*b.T))).max(initial=0.0))
    return nejvic


def zapis(nazev, hodnota, jednotka, mez, vysvetleni):
    return dict(nazev=nazev, hodnota=round(float(hodnota), 3), jednotka=jednotka, mez=mez, v_poradku=bool(abs(hodnota) <= mez), vysvetleni=vysvetleni)


def zkontroluj(pilot, teren, png, budovy, linie, plochy, mosty, stavby, porost, hledani, zem, znaceni, vybaveni, pamatky=(), nestoji=0):
    """Kontroly jednoho čtverce i s okolím, ve kterém se počítal. Provoz a chodce kontroluje pipeline/kroky.py pro celou mapu."""
    kontroly = []
    pridej = lambda *k: kontroly.append(zapis(*k))                                                 # noqa: E731

    # 1. převod souřadnic
    presny, _ = _prevodniky()
    pridej("Přesnost převodu souřadnic", presny.accuracy * 100, "cm", 5,
           "Udávaná přesnost převodu s korekční mřížkou ČÚZK.")

    # 2. výšková mapa po uložení
    o = pilot.okraj_m
    zpet = T.precti_vyskovou_mapu(pilot, png)
    pridej("Ztráta při uložení výškové mapy", np.abs(zpet - teren[o:len(teren) - o, o:len(teren) - o]).max() * 100, "cm", 1.3,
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
    pridej("Úroveň země pod budovami", np.median(zeme) if len(zeme) >= 5 else 0, "m", 0.5,
           "Typický rozdíl mezi zemí podle města Plzně a terénem ČÚZK. Kde je domů míň než pět, typický rozdíl neexistuje.")

    # 4. střechy proti nezávislému leteckému měření
    povrch, t = T.nacti_povrch(pilot)
    strechy = rastr_strech(budovy, t, povrch.shape)
    posun, vyska, pocet = _posun_strech(strechy, povrch, abs(t.a))
    if pocet > 2000:                                                    # z pár střech se posun poznat nedá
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
    pridej("Ulice vedoucí skrz domy", zasah / max(celkem, 1) * 100, "%", 3,
           "Podíl délky ulic pod půdorysem budovy (průjezdy a podloubí jsou v pořádku).")

    # 6. žádná vozovka není v datech dvakrát
    zdvojeno, vsechny = silnice.zdvojena_delka(linie)
    pridej("Zdvojené vozovky", zdvojeno / max(vsechny, 1) * 100, "%", 1, "Podíl délky, kde by dvě vozovky ležely na sobě.")

    # 7. po silnicích, ulicích a mostech se dá projet
    schody, sklony = (_nase(pilot, q) for q in vozovky.jizda(zem, linie, mosty))
    pridej("Největší schod na vozovce", schody[:, 0].max() * 100, "cm", 20,
           "Největší výškový rozdíl na půl metru jízdy ve třech stopách, i na mostech a jejich nájezdech. Limit je výška vysokého obrubníku.")
    pridej("Hrbolaté vozovky", (schody[:, 3] > 0.05).mean() * 100, "%", 0.5, "Podíl délky, kde se půlmetr liší od sklonu okolních pěti metrů o víc než 5 cm.")
    pridej("Nejprudší stoupání", sklony[:, 0].max() * 100, "%", 18,
           "Na pěti metrech jízdy. Větší sklon znamená, že v terénu nejspíš chybí násep nebo nájezd.")

    # 8. fasády nemají díry a stromy nestojí v cestě
    diry, bodu = diry_ve_zdech(pilot, teren, stavby)
    pridej("Díry ve zdech", diry * 100, "%", 0.5, f"Podíl míst na zdech, kde po novém rozvržení fasády nic není. Zkoušeno {bodu} míst.")
    from shapely import STRtree, contains_xy, points
    cesty = [l["geometrie"].buffer(l["sirka"] / 2) for l in linie if l["druh"] in ("silnice", "silnice_neevidovana", "ulice")]
    x, y = np.array([[s["x"], s["y"]] for s in porost]).reshape(-1, 2).T
    v_ceste = set(STRtree(cesty).query(points(np.column_stack(pilot.z_mistnich(x, y))), predicate="within")[0])
    for d in ("vozovka", "vozovka_kostky"):
        v_ceste |= set(np.nonzero(contains_xy(zem.plochy.podle_druhu[d], x, y))[0])
    pridej("Stromy ve vozovce", len(v_ceste), "stromů", 0, "Kmenů, které by překážely v jízdě nebo na parkovacím pruhu.")
    pridej("Stromy a lampy mimo zem", nestoji, "kusů", 0, "Stromů, lamp a košů, které by v hotové mapě nestály na zemi, zídce ani mostě.")
    pridej("Vysoká zeleň bez stromu", (1 - hledani["pokryto"]) * 100, "%", 20, "Podíl zeleně vyšší než 4 m podle ČÚZK, kterou nepokrývá koruna žádného stromu.")

    # 9. země je celá, obrubníky a čáry jsou na svých místech
    pridej("Škvíry v zemi", zem.spary(), "m", 0, "Délka hran, na které zevnitř mapy nic nenavazuje.")
    pokryto = sum(g.area for _, g in zem.oblasti)
    pridej("Zem bez povrchu nebo se dvěma", abs(pokryto - pilot.velikost_m ** 2) + zem.mezery_m2, "m²", 10,
           "Rozdíl mezi součtem ploch všech povrchů a plochou mapy.")
    pridej("Obrubník v cestě autu", _pod_autem(zem, znaceni, pilot) * 100, "%", 0.1, "Podíl délky ulic, kde by auto jedoucí středem najelo koly mimo vozovku.")
    pridej("Nejvyšší obrubník", zem.vysky_obrubniku().max() * 100, "cm", 12, "Běžný městský obrubník má 10 až 12 cm.")
    pridej("Chodník prorostlý mostem", _nad_mostem(pilot, zem, mosty) * 100, "cm", 3, "O kolik zvednutá zem přerostla mostovku proti původnímu terénu.")
    pridej("Voda do kopce", _voda_do_kopce(zem, silnice.nacti_jezy(pilot), pilot), "%", 2, "Podíl hladiny se sklonem přes 1 : 10. Dovolené jsou jen jezy, které má v mapě ČÚZK.")
    pridej("Čáry mimo vozovku", znaceni.mimo_vozovku(), "m²", 0.5, "Plocha bílého a žlutého značení, která neleží na vozovce nebo na mostě.")

    # 10. lampy, značky, lavičky a zaparkovaná auta nepřekážejí
    for kontrola in vybaveni.zkontroluj():
        pridej(*kontrola)

    # 11. ručně modelované památky sedí na svém místě
    for p in pamatky:
        for kontrola in p.zkontroluj(zem):
            pridej(*kontrola)
    return kontroly, dict(pokryti_budovami=float(pudorys.mean()), nad_zemi=nad_zemi)
