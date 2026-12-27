"""Tramvaje v Unrealu: model ze tří článků, materiály, zvuky a Blueprint BP_Tramvaj. Volá ho doprava.py, sám se nespouští.

Kudy a kdy tramvaj jede, počítá provoz/logika.py uvnitř BP_Provoz. Tady je jen to, co je vidět a slyšet: články se položí na koleje,
dveře se otevřou, sběrač se zvedne k drátu, displej ukáže linku a konečnou a v noci se rozsvítí vnitřek i světla.
Co je na modelu co, je zakódované v souřadnicích obrázku (tramvaj/vuz.py).
"""
import json
import os

import unreal

import stavebnice as s

KOREN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ZDROJ = os.path.join(KOREN, "vystup", "tramvaj")
CIL = s.HRA + "/Provoz/Tramvaj"
CLANKY = ("celo", "stred", "zad")
CLANEK = 900.0                      # cm, délka jednoho článku
PODROBNOST = ((1.0, 1.0), (0.45, 0.28), (0.14, 0.09), (0.05, 0.02))      # kolik trojúhelníků zbude, když je článek na obrazovce menší než tolik
HMOTNOST = 12000.0                  # kg na článek
SVETLO = dict(intensity=400.0, attenuation_radius=4500.0, inner_cone_angle=3.0, outer_cone_angle=26.0)     # úzký kužel, široký by zblízka zemi přepálil
DVERE_VEN, DVERE_STRANOU = 6.5, 63.0      # cm: dveře se nejdřív vysunou z boku a pak odjedou podél vozu
M = "KismetMathLibrary."


def popis():
    cesta = os.path.join(ZDROJ, "tramvaj.json")
    if not os.path.exists(cesta):
        raise s.Chyba("Chybí soubor {}. Vyrobí ho tramvaj/vuz.py.".format(cesta))
    with open(cesta, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- materiály

def _pohyb(m, d, uv, misto, casti, patka, vrchol):
    """Dveře a sběrač: o kolik se bod modelu posune."""
    kod = ("const int kod = (int)(floor((U.y + 0.02) / 2.0) + 0.5);\n"
           "if (kod == {vpred} || kod == {vzad}) return float3((kod == {vpred} ? 1 : -1) * {stranou} * smoothstep(0.18, 1.0, D), {ven} * smoothstep(0.0, 0.25, D), 0);\n"
           "if (kod == {sberac}) {{ const float k = saturate((H - {dole}) / {delka}), t = saturate((P.z - {dole}) / {delka});\n"
           "  return float3((1.0 - k) * 62.0 * (1.0 - abs(2.0 * t - 1.0)), 0, ({delka}) * t * (k - 1.0)); }}\n"
           "return float3(0, 0, 0);").format(vpred=casti["dvere_vpred"], vzad=casti["dvere_vzad"], sberac=casti["sberac"], stranou=DVERE_STRANOU, ven=DVERE_VEN,
                                             dole=patka * 100, delka=(vrchol - patka) * 100)
    posun = m.vypocet("Pohyb", kod, 3, P=misto, U=uv, D=d["Dvere"], H=d["Drat"])
    m.vystup(m.spoj(posun, m.uzel("Transform", transform_source_type=unreal.MaterialVectorCoordTransformSource.TRANSFORMSOURCE_LOCAL,
                                  transform_type=unreal.MaterialVectorCoordTransform.TRANSFORM_WORLD), ""), "WORLD_POSITION_OFFSET")


def _zaklad(jmeno, p):
    P = unreal.MaterialPositionTransformSource
    m = s.Material(CIL, jmeno)
    d = {j: m.uzel("ScalarParameter", parameter_name=j, default_value=v, use_custom_primitive_data=True, primitive_data_index=i)
         for i, (j, v) in enumerate((("Dvere", 0.0), ("Drat", 550.0), ("Napis", 0.0), ("Brzda", 0.0)))}
    uv = m.uzel("TextureCoordinate")
    misto = m.uzel("TransformPosition", transform_source_type=P.TRANSFORMPOSSOURCE_WORLD, transform_type=P.TRANSFORMPOSSOURCE_LOCAL)
    m.spoj(m.uzel("WorldPosition", world_position_shader_offset=unreal.WorldPositionIncludedOffsets.WPT_EXCLUDE_ALL_SHADER_OFFSETS), misto, "")
    if p:
        _pohyb(m, d, uv, misto, p["casti"], *p["sberac"])
    return m, d, uv, misto


def materialy(p):
    c = p["casti"]
    kod = "const int kod = (int)(floor((U.y + 0.02) / 2.0) + 0.5);\n"
    m, d, uv, misto = _zaklad("M_Tramvaj", p)
    bod = m.spoj(m.uzel("VertexColor"), m.uzel("Power", const_exponent=2.2), "Base")
    m.vystup(bod, "BASE_COLOR")
    m.vystup(m.vypocet("Drsnost", "return U.x;", 1, U=uv), "ROUGHNESS")
    m.vystup(m.vypocet("Kovovost", "return U.y - 2.0 * floor((U.y + 0.02) / 2.0);", 1, U=uv), "METALLIC")
    # Světla na stropě jsou jen svítící plochy. Aby vnitřek nebyl v noci černý, svítí jimi osvětlené věci samy trochu taky.
    # Meze `uvnitr` musí ležet mezi vnitřní a vnější stěnou, přesně na stěně by zrnila.
    m.vystup(m.vypocet("Svetla", kod +
                       "if (kod == {zadni}) return B * (S > 0.5 ? lerp(2.4, 22.0, D) : lerp(0.05 + 0.55 * L, 0.6, D));\n"
                       "if (kod == {predni}) return B * lerp(0.4 + 3.2 * L, 7.0, D);\n"
                       "if (kod == {vnitrni}) return B * lerp(1.6 * L, 3.0, D);\n"
                       "const bool uvnitr = abs(P.y) < 119.5 - 5.0 * saturate((P.z - 236.0) / 20.0) && P.z > 37.5 && P.z < 256.5 && abs(P.x) < 390.5;\n"
                       "return uvnitr ? B * 0.16 * L * lerp(0.55, 1.0, saturate((P.z - 38.0) / 180.0)) : float3(0, 0, 0);".format(**c), 3,
                       U=uv, B=bod, S=d["Brzda"], P=misto, L=m.denni("Lampy"), D=m.denni("Den")), "EMISSIVE_COLOR")
    hotove = {"ulice": m.hotovo(two_sided=True)}

    m, d, uv, misto = _zaklad("M_TramvajSklo", p)
    bod = m.spoj(m.uzel("VertexColor"), m.uzel("Power", const_exponent=2.2), "Base")
    m.vystup(m.krat(bod, 0.12), "BASE_COLOR")
    m.vystup(m.uzel("Constant", r=0.06), "ROUGHNESS")
    m.vystup(m.uzel("Constant", r=0.6), "SPECULAR")
    m.vystup(m.vypocet("Pruhlednost", "const float tmave = B.x < 0.1 ? 0.10 : 0.0;\nreturn lerp(0.20 + tmave, 0.85, saturate(F));", 1, B=bod,
                       F=m.uzel("Fresnel", exponent=4.0, base_reflect_fraction=0.02)), "OPACITY")
    hotove["sklo"] = m.hotovo(two_sided=True, blend_mode=unreal.BlendMode.BLEND_TRANSLUCENT, translucency_lighting_mode=unreal.TranslucencyLightingMode.TLM_SURFACE_PER_PIXEL_LIGHTING)

    m, d, uv, _ = _zaklad("M_TramvajDisplej", None)
    kde = m.vypocet("Radek", "return float2(U.x, (floor(N + 0.5) + clamp(U.y, 0.01, 0.99)) / {}.0);".format(p["radku"]), 2, U=uv, N=d["Napis"])
    o = m.obrazek("Barva", s.importuj_obrazek(os.path.join(ZDROJ, "T_tramvaj_cile.png"), CIL, "T_tramvaj_cile"), kde)
    m.vystup(m.krat((o, "RGB"), 0.05), "BASE_COLOR")
    m.vystup(m.vypocet("Zare", "return pow(B, 1.3) * lerp(0.7, 9.0, D);", 3, B=(o, "RGB"), D=m.denni("Den")), "EMISSIVE_COLOR")
    m.vystup(m.uzel("Constant", r=0.5), "ROUGHNESS")
    hotove["displej"] = m.hotovo()
    return hotove


# ---------------------------------------------------------------- modely a zvuky

def modely(p, latky, vzhled, zapis):
    slozka, E = CIL + "/Modely", unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    uloha = s.nastav(unreal.AssetImportTask(), dict(filename=os.path.join(ZDROJ, "tramvaj.glb"), destination_path=slozka, automated=True, replace_existing=True, save=True, async_=False))
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([uloha])
    mam = {a.get_name(): a for a in (s.L.load_asset(c) for c in s.L.list_assets(slozka, recursive=True)) if isinstance(a, unreal.StaticMesh)}
    hotove = []
    for jmeno in CLANKY:
        if jmeno not in mam:
            raise s.Chyba("V souboru tramvaj.glb chybí článek {}.".format(jmeno))
        model, x = mam[jmeno], p["modely"][jmeno]
        vzhled.obarvi(model, latky)
        vzhled._jednoduche_kolize(model, x["kolize"])
        s.bez_nanite(model)
        kusy = [unreal.StaticMeshReductionSettings(percent_triangles=kolik, screen_size=od) for od, kolik in PODROBNOST]
        if E.set_lods(model, unreal.StaticMeshReductionOptions(auto_compute_lod_screen_size=False, reduction_settings=kusy)) != len(PODROBNOST):
            raise s.Chyba("Článku tramvaje {} se nepodařilo vyrobit zjednodušené modely do dálky.".format(jmeno))
        s.uloz(model)
        s.zkontroluj_rozmery(model, [v * 100 for v in x["od"] + x["do"]], zapis)
        hotove.append(model)
    return hotove


def zvuky():
    slozka = CIL + "/Zvuky"
    hotove = {j: s.importuj_zvuk(os.path.join(ZDROJ, "zvuky", j + ".wav"), slozka, j) for j in ("S_TramvajJizda", "S_TramvajZvonek", "S_TramvajDvereOtevrit", "S_TramvajDvereZavrit")}
    s.uloz(s.nastav(hotove["S_TramvajJizda"], dict(looping=True, virtualization_mode=unreal.VirtualizationMode.SEEK_RESTART)))
    for jmeno, polomer, dosah in (("SA_Tramvaj", 500, 7500.0), ("SA_TramvajDvere", 300, 2800.0)):
        utlum = s.asset(slozka, jmeno, unreal.SoundAttenuation, unreal.SoundAttenuationFactory())
        n = utlum.get_editor_property("attenuation")
        s.nastav(n, dict(attenuation_shape=unreal.AttenuationShape.SPHERE, attenuation_shape_extents=unreal.Vector(polomer, 0, 0), falloff_distance=dosah,
                         distance_algorithm=unreal.AttenuationDistanceModel.NATURAL_SOUND, d_b_attenuation_at_max=-60.0))
        utlum.set_editor_property("attenuation", n)
        hotove[jmeno] = s.uloz(utlum)
    return hotove


# ---------------------------------------------------------------- Blueprint

POSTAV = """
(fn `Postav` %(hlava)s
  (bind a (`local.A`)) (bind b (`local.B`)) (bind c (`local.C`)) (bind d (`local.D`))
  (`SceneComponent.K2_SetWorldLocationAndRotation` (`self.Celo`) (`%(M)sMultiply_VectorFloat` (+ a b) 0.5) (`%(M)sMakeRotFromX` (- a b)) false false)
  (`SceneComponent.K2_SetWorldLocationAndRotation` (`self.Stred`) (`%(M)sMultiply_VectorFloat` (+ b c) 0.5) (`%(M)sMakeRotFromX` (- b c)) false false)
  (`SceneComponent.K2_SetWorldLocationAndRotation` (`self.Zad`) (`%(M)sMultiply_VectorFloat` (+ c d) 0.5) (`%(M)sMakeRotFromX` (- c d)) false false)
  (`PrimitiveComponent.SetCustomPrimitiveDataVector4` (`self.Celo`) 0 (`local.Cisla`))
  (`PrimitiveComponent.SetCustomPrimitiveDataVector4` (`self.Stred`) 0 (`local.Cisla`))
  (`PrimitiveComponent.SetCustomPrimitiveDataVector4` (`self.Zad`) 0 (`local.Cisla`)))
"""


def vuz(casti, zvuk, kolize):
    """Celá tramvaj je jeden herec se třemi články. Každý článek leží mezi dvěma místy na koleji, tak zatáčí sám."""
    bp = s.blueprint(CIL, "BP_Tramvaj", unreal.Actor)
    absolutne = dict(absolute_location=True, absolute_rotation=True, absolute_scale=True)
    for jmeno, model in zip(("Celo", "Stred", "Zad"), casti):
        dil = s.cast(bp, unreal.StaticMeshComponent, jmeno, None, static_mesh=model, mobility=unreal.ComponentMobility.MOVABLE, world_position_offset_disable_distance=30000, **absolutne)
        kolize(dil, "Vehicle", ignoruj=[unreal.CollisionChannel.ECC_CAMERA])
    s.cast(bp, unreal.AudioComponent, "Zvuk", "Stred", sound=zvuk["S_TramvajJizda"], attenuation_settings=zvuk["SA_Tramvaj"], relative_location=unreal.Vector(0, 0, 60), auto_activate=False, volume_multiplier=0.0)
    s.cast(bp, unreal.SpotLightComponent, "Svetlo", "Celo", relative_location=unreal.Vector(456, 0, 74), relative_rotation=unreal.Rotator(roll=0, pitch=-3, yaw=0),
           intensity_units=unreal.LightUnits.CANDELAS, light_color=unreal.Color(r=255, g=244, b=226), mobility=unreal.ComponentMobility.MOVABLE, visible=False, **SVETLO)
    s.funkce(bp, ["Postav"])
    hlava = "(params {} (Cisla :type \"Vector4 Structure\"))".format(" ".join("({} :type \"Vector Structure\")".format(x) for x in "ABCD"))
    s.zapis_text(bp, "(fn `Postav` {})".format(hlava))
    s.zapis_text(bp, POSTAV % dict(hlava=hlava, M=M))
    return s.uloz(bp)


def vyrob(vzhled, kolize, zapis):
    """Vrátí (Blueprint tramvaje, zvuky)."""
    p, zvuk = popis(), zvuky()
    bp = vuz(modely(p, materialy(p), vzhled, zapis), zvuk, kolize)
    zapis("Tramvaj: {} článků, {} nápisů na displeji.".format(len(CLANKY), len(p["cile"])))
    return bp, zvuk


# Část správce provozu (BP_Provoz), která tramvaje ukazuje. TStav: 0 schovaná, 1 jede, 2 má otevřené dveře, 3 zavírá.
UKAZ = """
(fn `ukazTramvaje` (locals (k :type Integer) (s :type Float) (stav :type Integer) (v :type Float))
  (for i (range (`KismetArrayLibrary.Array_Length` (`self.VStav`)))
    (bind tram %(Tramvaje)s)
    (set `local.stav` %(TStav)s)
    (if (and (== %(VStav)s 1) (< (`%(M)sVSizeXY` (- %(VPos)s (`self.HracPos`))) (`self.VidetVuz`)))
      (set `local.k` %(VLinka)s)
      (set `local.s` %(VS)s)
      (set `local.v` %(VV)s)
      (if (== (`local.stav`) 0)
        (`Actor.SetActorHiddenInGame` tram false)
        (`Actor.SetActorEnableCollision` tram true)
        (`AudioComponent.Play` (`%(tram_bp)s.Zvuk` tram) (`%(M)sRandomFloatInRange` 0.0 3.5))
        (set `local.stav` 1))
      (`%(tram_bp)s.Postav` tram %(VPos)s
        (`self.bod_koleje` (`local.k`) (`self.po_okruhu` (`local.k`) (- (`local.s`) %(clanek)s)))
        (`self.bod_koleje` (`local.k`) (`self.po_okruhu` (`local.k`) (- (`local.s`) (* 2.0 %(clanek)s))))
        (`self.bod_koleje` (`local.k`) (`self.po_okruhu` (`local.k`) (- (`local.s`) (* 3.0 %(clanek)s))))
        (`%(M)sMakeVector4` %(VDvere)s (`self.vyska_sberace` i) (`%(M)sConv_IntToDouble` (`self.napis` i))
          (`%(M)sSelectFloat` 1.0 0.0 (or (< (`local.v`) 5.0) (< %(VZrychl)s -40.0)))))
      (if (and (== (`local.stav`) 1) (> %(VDvere)s 0.01))
        (set `local.stav` 2)
        (`GameplayStatics.PlaySoundAtLocation` "%(otevrit)s" (+ %(VPos)s (0 0 120)) :`AttenuationSettings` "%(utlum_dveri)s")
       (elif (and (== (`local.stav`) 2) (< %(VStoji)s 3.4))
        (set `local.stav` 3)
        (`GameplayStatics.PlaySoundAtLocation` "%(zavrit)s" (+ %(VPos)s (0 0 120)) :`AttenuationSettings` "%(utlum_dveri)s")
       (elif (and (== (`local.stav`) 3) (< %(VDvere)s 0.01))
        (set `local.stav` 1))))
      (if (== (mod (+ (`self.Snimek`) i) 3) 0)
        (`AudioComponent.SetVolumeMultiplier` (`%(tram_bp)s.Zvuk` tram) (`%(M)sMapRangeClamped` (`local.v`) 0.0 1100.0 0.03 1.0))
        (`AudioComponent.SetPitchMultiplier` (`%(tram_bp)s.Zvuk` tram) (`%(M)sMapRangeClamped` (`local.v`) 0.0 1400.0 0.5 1.35)))
     (else
      (if (!= (`local.stav`) 0)
        (`Actor.SetActorHiddenInGame` tram true)
        (`Actor.SetActorEnableCollision` tram false)
        (`AudioComponent.Stop` (`%(tram_bp)s.Zvuk` tram))
        (set `local.stav` 0))))
    %(zapis_stav)s)
  (if (>= (`self.Zvoni`) 0)
    (`GameplayStatics.PlaySoundAtLocation` "%(zvonek)s" (+ (`|GetArrayItem` (`self.VPos`) (`self.Zvoni`)) (0 0 150)) :`AttenuationSettings` "%(utlum_tramvaje)s")
    (set `self.Zvoni` -1)))
"""
