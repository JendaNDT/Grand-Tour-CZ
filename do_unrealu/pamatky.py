"""Ručně modelované památky v Unrealu: materiály, modely, neviditelný tvar na narážení, vybavení uvnitř a hodiny, které jdou podle času ve hře.

Samostatně se nespouští, používá ho importuj.py. Dveře tu stojí zavřené, otevírat je začne a světla dovnitř dá až interiery.py.
"""
import importlib
import json
import os

import unreal

import vzhled

importlib.reload(vzhled)
V = vzhled.V
OBRAZKY = os.path.join(vzhled.KOREN, "vystup", "pamatky")
UVNITR = "vn_", "ks_", "dvere_"        # začátky jmen: vnitřek stavby, kusy vybavení a křídla dveří
SLOZKA = "/Game/GrandTour/Pamatky"
NASVICENI = 0.16            # jak silně stavbu v noci osvětlují reflektory
REFLEKTORY = ((-58, -36), (-58, 36), (0, -60), (0, 60), (56, -38), (56, 38))         # kde kolem stavby stojí (metry od jejího středu, osa x po délce)
# lesk povrchu, síla velkých skvrn, jak moc je na něm v noci vidět světlo reflektorů
VZHLED = {"kvadry": (0.35, 0.22, 1.0), "zdivo": (0.35, 0.24, 1.0), "kamen": (0.35, 0.22, 1.0), "omitka": (0.4, 0.14, 0.8), "bridlice": (0.2, 0.16, 0.5),
          "plech": (0.5, 0.18, 1.0), "drevo": (0.45, 0.10, 0.8), "sklo": (0.4, 0.0, 0.10)}
HLADKE = {"zelezo": (0.55, 0.4, 0.7), "zlato": (0.32, 0.9, 1.0), "tma": (1.0, 0.0, 0.0)}         # drsnost, kovovost, světlo reflektorů
# totéž uvnitř, kam reflektory zvenku nesvítí
VZHLED_UVNITR = {"zed": (0.3, 0.14), "kamen": (0.32, 0.16), "omitka": (0.25, 0.10), "podlaha": (0.5, 0.14), "dlazdice": (0.5, 0.10), "drevo": (0.45, 0.08)}
HLADKE_UVNITR = {"zelezo": (0.5, 0.5), "zlato": (0.34, 0.9), "tma": (1.0, 0.0), "koberec": (0.95, 0.0), "latka": (0.85, 0.0), "cin": (0.38, 0.85)}
VITRAZE = {"vitraz": 0.16, "vitraz_svetla": 0.09}         # jak jasně oknem prosvítá denní obloha
SVETLO = 0.25, 1.6                                       # jak jasně září skla lustrů a plameny svíček: ve dne a kolik přibude, když se večer rozsvítí lampy


def _mistni_bod(m):
    """Místo na stavbě v jejích vlastních souřadnicích (centimetry, bez otočení na mapě)."""
    S = unreal.MaterialPositionTransformSource
    return m.uzel("TransformPosition", {"": m.uzel("WorldPosition", world_position_shader_offset=unreal.WorldPositionIncludedOffsets.WPT_EXCLUDE_ALL_SHADER_OFFSETS)},
                  transform_source_type=S.TRANSFORMPOSSOURCE_WORLD, transform_type=S.TRANSFORMPOSSOURCE_LOCAL)


def _reflektory(m, barva, zastineni=None):
    """Večerní nasvícení ze stožárů kolem stavby. Skutečná světla by stála výkon, tady si je materiál jen spočítá: bez vržených stínů, ale s reliéfem."""
    normala = m.uzel("Transform", {"": m.uzel("PixelNormalWS")}, transform_source_type=unreal.MaterialVectorCoordTransformSource.TRANSFORMSOURCE_WORLD,
                     transform_type=unreal.MaterialVectorCoordTransform.TRANSFORM_LOCAL)
    mista = ", ".join("float3({}, {}, 7)".format(x, y) for x, y in REFLEKTORY)
    return m.vypocet("Reflektory", "const float3 kde[{0}] = {{ {1} }};\nconst float3 b = P * 0.01, n = normalize(N);\nfloat s = 0;\n"
                     "for (int i = 0; i < {0}; i++) {{\n    const float3 d = kde[i] - b;\n    const float v = length(d);\n"
                     "    s += pow(saturate(dot(n, d / v)), 1.5) / (0.4 + v * v / 1600.0);\n}}\n"
                     "return B * float3(1.0, 0.72, 0.42) * s * O * O * L * K;".format(len(REFLEKTORY), mista), 3,
                     B=barva, N=normala, P=_mistni_bod(m), O=zastineni or m.cislo(1.0), L=m.denni("Lampy"),
                     K=m.krat(m.uzel("ScalarParameter", parameter_name="Nasviceni", default_value=1.0), m.cislo(NASVICENI)))


def _kamenny(textury, skvrny):
    m = vzhled.Material("M_Pamatka", used_with_geometry_collections=True)          # rozbitné kusy (niceni.py)
    uv = m.krat(m.uzel("TextureCoordinate"), m.uzel("ScalarParameter", parameter_name="Opakovani", default_value=0.2))
    barva, vlastnosti = m.obrazek("Barva", textury["Barva"], uv), m.obrazek("Vlastnosti", textury["Vlastnosti"], uv)
    jas, _ = vzhled._skvrny(m, skvrny)
    # Obrázky jsou šedé s průměrem 0,5: dvojnásobek krát barva v bodech modelu dá přesně barvu povrchu.
    odstin = m.vypocet("Odstin", "return B * T * 2.0 * (1.0 + (S - 0.5) * 2.0 * K);", 3, B=(barva, "RGB"), T=m.barva_bodu(), S=jas,
                       K=m.uzel("ScalarParameter", parameter_name="Skvrnitost", default_value=0.2))
    m.vystup(odstin, V.MP_BASE_COLOR)
    m.vystup((m.obrazek("Normala", textury["Normala"], uv), "RGB"), V.MP_NORMAL)
    m.vystup((vlastnosti, "R"), V.MP_AMBIENT_OCCLUSION)
    m.vystup((vlastnosti, "G"), V.MP_ROUGHNESS)
    m.vystup((vlastnosti, "B"), V.MP_METALLIC)
    m.vystup(m.uzel("ScalarParameter", parameter_name="Lesk", default_value=0.4), V.MP_SPECULAR)
    m.vystup(_reflektory(m, odstin, (vlastnosti, "R")), V.MP_EMISSIVE_COLOR)
    return m.hotovo()


def _hladky():
    m = vzhled.Material("M_PamatkaHladka", used_with_geometry_collections=True)
    barva = m.barva_bodu()
    m.vystup(barva, V.MP_BASE_COLOR)
    m.vystup(m.uzel("ScalarParameter", parameter_name="Drsnost", default_value=0.6), V.MP_ROUGHNESS)
    m.vystup(m.uzel("ScalarParameter", parameter_name="Kovovost", default_value=0.0), V.MP_METALLIC)
    m.vystup(_reflektory(m, barva), V.MP_EMISSIVE_COLOR)
    return m.hotovo()


def _rucicka():
    """Ručička hodin: v souboru míří nahoru, tady se pootočí podle hodiny ve hře. `Otacek` je kolikrát za den obejde ciferník."""
    m = vzhled.Material("M_PamatkaRucicka")
    barva = m.barva_bodu()
    m.vystup(barva, V.MP_BASE_COLOR)
    m.vystup(m.cislo(0.4), V.MP_ROUGHNESS)
    m.vystup(m.cislo(0.8), V.MP_METALLIC)
    m.vystup(m.krat(barva, m.krat(m.denni("Lampy"), m.cislo(NASVICENI))), V.MP_EMISSIVE_COLOR)
    posun = m.vypocet("Pootocit", "const float u = frac(T / 24.0 * O) * 6.2831853;\n"
                      "return float3(P.x * cos(u) + P.z * sin(u) - P.x, 0.0, P.z * cos(u) - P.x * sin(u) - P.z);", 3,
                      P=_mistni_bod(m), T=m.denni("Cas"), O=m.uzel("ScalarParameter", parameter_name="Otacek", default_value=2.0))
    m.vystup(m.uzel("Transform", {"": posun}, transform_source_type=unreal.MaterialVectorCoordTransformSource.TRANSFORMSOURCE_LOCAL,
                    transform_type=unreal.MaterialVectorCoordTransform.TRANSFORM_WORLD), V.MP_WORLD_POSITION_OFFSET)
    return m.hotovo()


def _vitraz(textury):
    """Barevné okno zevnitř: samo svítí podle toho, kolik je venku denního světla. V noci je skoro černé."""
    m = vzhled.Material("M_PamatkaVitraz", used_with_geometry_collections=True)
    uv = m.uzel("TextureCoordinate")
    barva, vlastnosti = (m.obrazek("Barva", textury["Barva"], uv), "RGB"), m.obrazek("Vlastnosti", textury["Vlastnosti"], uv)
    m.vystup(m.vypocet("Sklo", "return B * 0.12;", 3, B=barva), V.MP_BASE_COLOR)
    m.vystup((m.obrazek("Normala", textury["Normala"], uv), "RGB"), V.MP_NORMAL)
    m.vystup((vlastnosti, "G"), V.MP_ROUGHNESS)
    m.vystup(m.vypocet("Prosvita", "return lerp(dot(B, float3(0.3, 0.5, 0.2)).xxx, B, 0.8) * (D * J + 0.004);", 3, B=barva, D=m.denni("Den"), J=m.uzel("ScalarParameter", parameter_name="Jas", default_value=0.5)), V.MP_EMISSIVE_COLOR)
    return m.hotovo()


def _svetlo():
    """Skla lustrů a plameny svíček."""
    m = vzhled.Material("M_PamatkaSvetlo", used_with_geometry_collections=True)
    barva = m.barva_bodu()
    m.vystup(barva, V.MP_BASE_COLOR)
    m.vystup(m.cislo(0.4), V.MP_ROUGHNESS)
    zhasnuto = m.uzel("ScalarParameter", parameter_name="Zhasnuto", default_value=0.0, use_custom_primitive_data=True, primitive_data_index=0)          # 1 = rozbitý lustr (niceni.py)
    m.vystup(m.vypocet("Zare", "return B * float3(1.0, 0.80, 0.55) * ({} + {} * L) * (1.0 - Z);".format(*SVETLO), 3, B=barva, L=m.denni("Lampy"), Z=zhasnuto), V.MP_EMISSIVE_COLOR)
    return m.hotovo()


def materialy(skvrny):
    """Vrátí {jméno části modelu: materiál}. Ručičky hodin jsou pod jménem svého modelu, vnitřek má před jménem "uvnitr_"."""
    with open(os.path.join(OBRAZKY, "povrchy.json"), encoding="utf-8") as f:
        metru = json.load(f)["metru"]
    druhy = ("Barva", "Normala", "Vlastnosti")
    t = vzhled.obrazky(OBRAZKY, ["T_pam_{}_{}".format(p, d) for p in sorted(metru) for d in druhy], SLOZKA)
    sada = lambda p: {d: t["T_pam_{}_{}".format(p, d)] for d in druhy}          # noqa: E731
    for obrazek in t.values():              # stavba je vysoká a Unreal by u ní ostrost odhadoval špatně, proto jsou obrázky v paměti celé
        obrazek.set_editor_property("never_stream", True)
        vzhled.uloz(obrazek)
    vzor, hladky, rucicka = _kamenny(sada("kvadry"), skvrny), _hladky(), _rucicka()
    hotove = {p: vzhled._podle_vzoru("MI_pam_" + p, vzor, sada(p), Opakovani=1.0 / metru[p], Lesk=lesk, Skvrnitost=sila, Nasviceni=svetlo)
              for p, (lesk, sila, svetlo) in sorted(VZHLED.items())}
    hotove.update({p: vzhled._podle_vzoru("MI_pam_" + p, hladky, {}, Drsnost=drsnost, Kovovost=kov, Nasviceni=svetlo) for p, (drsnost, kov, svetlo) in sorted(HLADKE.items())})
    hotove.update({n: vzhled._podle_vzoru("MI_pam_" + n, rucicka, {}, Otacek=o) for n, o in (("rucicka_hodin", 2.0), ("rucicka_minut", 24.0))})
    hotove.update({"uvnitr_" + p: vzhled._podle_vzoru("MI_pam_uvnitr_" + p, vzor, sada(p), Opakovani=1.0 / metru[p], Lesk=lesk, Skvrnitost=sila, Nasviceni=0.0)
                   for p, (lesk, sila) in sorted(VZHLED_UVNITR.items())})
    hotove.update({"uvnitr_" + p: vzhled._podle_vzoru("MI_pam_uvnitr_" + p, hladky, {}, Drsnost=drsnost, Kovovost=kov, Nasviceni=0.0) for p, (drsnost, kov) in sorted(HLADKE_UVNITR.items())})
    sklo = _vitraz(sada("vitraz"))
    hotove.update({"uvnitr_" + p: vzhled._podle_vzoru("MI_pam_uvnitr_" + p, sklo, sada(p), Jas=jas) for p, jas in VITRAZE.items()})
    hotove["uvnitr_svetlo"] = _svetlo()
    return hotove


def modely(importuj_soubor, pamatka, laky, tolerance):
    """Naimportuje části stavby. Vrátí {jméno: model}. Do viditelných částí se nenaráží, na to je hrubý tvar <název>_kolize. Dveře mají vlastní kvádr."""
    nastroj = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    uvnitr = {n[7:]: m for n, m in laky.items() if n.startswith("uvnitr_")}
    laky = {n: m for n, m in laky.items() if not n.startswith("uvnitr_")}
    nazev, hotove = pamatka["nazev"], {}
    for soubor in pamatka["soubory"]:
        cesta = os.path.join(OBRAZKY, soubor)
        if not os.path.isfile(cesta):
            raise vzhled.ChybaVzhledu("Chybí soubor {}. Vyrobí ho pamatky/{}.py.".format(cesta, nazev))
        hotove.update({m.get_name(): m for m in importuj_soubor(cesta, "{}/{}".format(SLOZKA, soubor[:-4]))})
    chybi = sorted(set(pamatka["modely"]) - set(hotove))
    if chybi:
        raise vzhled.ChybaVzhledu("Památce {} po importu chybí části: {}.".format(nazev, ", ".join(chybi)))
    hotove = {n: hotove[n] for n in sorted(pamatka["modely"])}
    for jmeno, model in hotove.items():
        k, ma_byt = model.get_bounding_box(), pamatka["modely"][jmeno]
        rozdil = max(abs(a - b) for a, b in zip((k.min.x, k.min.y, k.min.z, k.max.x, k.max.y, k.max.z), ma_byt["min"] + ma_byt["max"]))
        if rozdil > tolerance:
            raise vzhled.ChybaVzhledu("Model {} má po importu jiné rozměry nebo otočení, než má mít (o {:.0f} cm).".format(jmeno, rozdil))
        cast = jmeno[len(nazev) + 1:]
        rucicka, kolize = cast.startswith("rucicka"), cast == "kolize"
        vzhled.obarvi(model, dict.fromkeys(laky, laky[cast]) if rucicka else uvnitr if cast.startswith(UVNITR) else {**uvnitr, **laky})          # okno má zvenku sklo a zevnitř vitráž
        if kolize:
            model.get_editor_property("body_setup").set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
        elif cast.startswith("dvere_"):
            od, do = ma_byt["min"], ma_byt["max"]
            vzhled._jednoduche_kolize(model, [dict(tvar="kvadr", stred=[(a + b) / 200 for a, b in zip(od, do)], rozmer=[(b - a) / 100 for a, b in zip(od, do)])])
        elif jmeno in pamatka["obrysy"]:
            vzhled._jednoduche_kolize(model, pamatka["obrysy"][jmeno])
        # Tesaných kusů jsou statisíce trojúhelníků: Nanite kreslí jen ty, které jsou zrovna vidět.
        nanite = nastroj.get_nanite_settings(model)
        nanite.set_editor_property("enabled", not kolize and not rucicka)
        nastroj.set_nanite_settings(model, nanite, apply_changes=True)
        vzhled.uloz(model)
    return hotove


def postav(pridej, pamatka, hotove):
    """Postaví stavbu do mapy. Vrátí počet objektů."""
    nazev, slozka = pamatka["nazev"], "Pamatky/" + pamatka["nazev"]
    zvlast = tuple(nazev + "_" + z for z in ("rucicka_", "ks_", "dvere_", "okno_"))
    kusy = [(n, pamatka["misto"], pamatka["otoceni"]) for n in hotove if not n.startswith(zvlast)]
    kusy += [(n, misto, otoceni) for n, *misto, otoceni in pamatka["kusy"]]
    kusy += [(d["model"], d["misto"], pamatka["otoceni"]) for d in pamatka["dvere"]]
    kusy += [(o["model"], pamatka["misto"], pamatka["otoceni"]) for o in pamatka["okna"]]
    kusy += [("{}_rucicka_{}".format(nazev, r), h["misto"], h["otoceni"]) for h in pamatka["hodiny"] for r in ("hodin", "minut")]
    for n, misto, otoceni in kusy:
        herec = pridej(hotove[n], n, slozka + ("/vybaveni" if "_ks_" in n else "/okna" if "_okno_" in n else ""), misto, unreal.Rotator(roll=0.0, pitch=0.0, yaw=otoceni))
        dil = herec.get_component_by_class(unreal.StaticMeshComponent)
        if n == nazev + "_kolize":
            dil.set_editor_property("visible", False)               # jen na narážení, vidět jsou podrobné části
            continue
        if "_dvere_" in n or n in pamatka["obrysy"]:
            continue                                                 # do dveří a vybavení se naráží
        dil.set_collision_profile_name("NoCollision")
        if n.endswith("_skla") or "_okno_" in n:                                    # okna propouštějí slunce i světlo oblohy dovnitř
            vzhled.nastav(dil, dict(cast_shadow=False, affect_dynamic_indirect_lighting=False, affect_distance_field_lighting=False))
        if "_rucicka_" in n:
            dil.set_editor_property("cast_shadow", False)
            dil.set_editor_property("bounds_scale", 3.0)            # otočená ručička sahá jinam než model v souboru
    return len(kusy)