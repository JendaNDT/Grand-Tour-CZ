"""Vzhled mapy v Unrealu: materiály fasád a střech, modely stromů a jejich rozmístění.

Samostatně se nespouští, používá ho importuj.py. Opakované spuštění stávající materiály a stromy nahradí.
"""
import json
import os

import unreal

KOREN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OBRAZKY_FASAD = os.path.join(KOREN, "vystup", "fasady")
MODELY_STROMU = os.path.join(KOREN, "vystup", "stromy")
MATERIALY = "/Game/GrandTour/Materialy"
STROMY = "/Game/GrandTour/Stromy"
VELIKOST_LOD = (1.0, 0.32, 0.12)        # od jaké velikosti na obrazovce se strom kreslí podrobně, středně a hrubě
DOHLED_VETRU = 9000                     # cm, dál se listí nehýbe

L = unreal.EditorAssetLibrary
E = unreal.MaterialEditingLibrary
V = unreal.MaterialProperty


class ChybaVzhledu(Exception):
    """Srozumitelná chyba, kterou ukážeme uživateli."""


def nastav(objekt, hodnoty):
    for k, v in hodnoty.items():
        objekt.set_editor_property(k, v)


def uloz(objekt):
    if not L.save_loaded_asset(objekt, only_if_is_dirty=False):
        raise ChybaVzhledu("Nepodařilo se uložit " + objekt.get_path_name())


def nastroje():
    return unreal.AssetToolsHelpers.get_asset_tools()


# ---------------------------------------------------------------- obrázky

def obrazky(slozka, jmena, kam):
    """Naimportuje obrázky a nastaví jim správný druh podle konce jména."""
    ulohy = []
    for jmeno in jmena:
        cesta = os.path.join(slozka, jmeno + ".png")
        if not os.path.isfile(cesta):
            raise ChybaVzhledu("Chybí obrázek {}. Vyrobí ho skripty ve složkách fasady a stromy.".format(cesta))
        u = unreal.AssetImportTask()
        nastav(u, dict(filename=cesta, destination_path=kam, destination_name=jmeno, automated=True, replace_existing=True, save=False, async_=False))
        ulohy.append(u)
    nastroje().import_asset_tasks(ulohy)
    hotove = {}
    for jmeno in jmena:
        t = L.load_asset(kam + "/" + jmeno)
        if not isinstance(t, unreal.Texture2D):
            raise ChybaVzhledu("Obrázek {} se nepodařilo naimportovat.".format(jmeno))
        if jmeno.endswith("_Normala"):
            nastav(t, dict(srgb=False, compression_settings=unreal.TextureCompressionSettings.TC_NORMALMAP))
        elif jmeno.endswith("_Vlastnosti"):
            nastav(t, dict(srgb=False, compression_settings=unreal.TextureCompressionSettings.TC_MASKS))
        else:
            nastav(t, dict(srgb=True, compression_settings=unreal.TextureCompressionSettings.TC_DEFAULT))
        if jmeno == "T_listi":              # zmenšené listí by jinak v dálce zprůhlednělo
            nastav(t, dict(do_scale_mips_for_alpha_coverage=True, alpha_coverage_thresholds=unreal.Vector4(0, 0, 0, 0.4)))
        uloz(t)
        hotove[jmeno] = t
    return hotove


# ---------------------------------------------------------------- materiály

class Material:
    """Pomůcka na skládání materiálu z uzlů."""

    def __init__(self, jmeno, **vlastnosti):
        cesta = MATERIALY + "/" + jmeno
        self.m = L.load_asset(cesta) if L.does_asset_exist(cesta) else nastroje().create_asset(jmeno, MATERIALY, unreal.Material, unreal.MaterialFactoryNew())
        E.delete_all_material_expressions(self.m)
        nastav(self.m, dict(used_with_nanite=True, used_with_instanced_static_meshes=True, **vlastnosti))
        self.y = 0

    def uzel(self, druh, vstupy=None, **vlastnosti):
        u = E.create_material_expression(self.m, getattr(unreal, "MaterialExpression" + druh), -900, self.y)
        self.y += 140
        nastav(u, vlastnosti)
        for vstup, zdroj in (vstupy or {}).items():
            z, vystup = zdroj if isinstance(zdroj, tuple) else (zdroj, "")
            if not E.connect_material_expressions(z, vystup, u, vstup):
                raise ChybaVzhledu("Materiál {}: nejde propojit {} do {}.".format(self.m.get_name(), vystup, vstup))
        return u

    def krat(self, a, b):
        return self.uzel("Multiply", {"A": a, "B": b})

    def cislo(self, hodnota):
        return self.uzel("Constant", r=hodnota)

    def barva(self, r, g, b):
        return self.uzel("Constant3Vector", constant=unreal.LinearColor(r, g, b, 1))

    def obrazek(self, nazev, textura, uv=None):
        druh = {"Normala": unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL, "Vlastnosti": unreal.MaterialSamplerType.SAMPLERTYPE_MASKS}
        return self.uzel("TextureSampleParameter2D", {"UVs": uv} if uv else {}, parameter_name=nazev, texture=textura,
                         sampler_type=druh.get(nazev, unreal.MaterialSamplerType.SAMPLERTYPE_COLOR))

    def barva_bodu(self):
        """Barva domu uložená v bodech modelu. V souboru je tak, jak ji vidí oko, materiál ji chce lineární."""
        return self.uzel("Power", {"Base": self.uzel("VertexColor")}, const_exponent=2.2)

    def vystup(self, zdroj, kam):
        z, vystup = zdroj if isinstance(zdroj, tuple) else (zdroj, "")
        if not E.connect_material_property(z, vystup, kam):
            raise ChybaVzhledu("Materiál {}: nejde připojit výstup {}.".format(self.m.get_name(), kam))

    def hotovo(self):
        E.recompile_material(self.m)
        uloz(self.m)
        return self.m


def _material_domu(jmeno, textury, opakovat):
    m = Material(jmeno)
    uv = m.krat(m.uzel("TextureCoordinate"), m.uzel("ScalarParameter", parameter_name="Opakovani", default_value=0.25)) if opakovat else None
    barva, vlastnosti = m.obrazek("Barva", textury["Barva"], uv), m.obrazek("Vlastnosti", textury["Vlastnosti"], uv)
    # Obrázky jsou šedé s průměrem 0,5: dvojnásobek krát barva domu dá přesně barvu domu.
    obarvena = m.krat(m.krat((barva, "RGB"), m.barva_bodu()), m.cislo(2.0))
    m.vystup(m.uzel("LinearInterpolate", {"A": (barva, "RGB"), "B": obarvena, "Alpha": (vlastnosti, "B")}), V.MP_BASE_COLOR)
    m.vystup((vlastnosti, "R"), V.MP_AMBIENT_OCCLUSION)
    m.vystup((vlastnosti, "G"), V.MP_ROUGHNESS)
    m.vystup((m.obrazek("Normala", textury["Normala"], uv), "RGB"), V.MP_NORMAL)
    return m.hotovo()


def materialy_domu():
    """Vrátí {jméno části modelu: materiál}."""
    with open(os.path.join(OBRAZKY_FASAD, "povrchy.json"), encoding="utf-8") as f:
        metru = json.load(f)
    druhy = ("Barva", "Normala", "Vlastnosti")
    t = obrazky(OBRAZKY_FASAD, ["T_{}_{}".format(p, d) for p in ["fasada"] + sorted(metru) for d in druhy], MATERIALY)
    sada = lambda p: {d: t["T_{}_{}".format(p, d)] for d in druhy}
    hotove = {"fasada": _material_domu("M_Fasada", sada("fasada"), False)}
    zaklad = _material_domu("M_Povrch", sada("omitka"), True)
    for povrch, m in sorted(metru.items()):
        jmeno = "MI_" + povrch
        cesta = MATERIALY + "/" + jmeno
        mi = L.load_asset(cesta) if L.does_asset_exist(cesta) else nastroje().create_asset(
            jmeno, MATERIALY, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        E.set_material_instance_parent(mi, zaklad)
        for d in druhy:
            E.set_material_instance_texture_parameter_value(mi, d, sada(povrch)[d])
        E.set_material_instance_scalar_parameter_value(mi, "Opakovani", 1.0 / m)
        E.update_material_instance(mi)
        uloz(mi)
        hotove[povrch] = mi
    return hotove


SVETLO_V_KORUNE = 0.3       # platí pro denní světlo, na noc se bude muset ztlumit


def materialy_stromu():
    t = obrazky(MODELY_STROMU, ["T_listi", "T_kura", "T_kura_briza"], STROMY)
    m = Material("M_Listi", two_sided=True, blend_mode=unreal.BlendMode.BLEND_MASKED, opacity_mask_clip_value=0.4,
                 shading_model=unreal.MaterialShadingModel.MSM_TWO_SIDED_FOLIAGE)
    obr, body = m.obrazek("Listi", t["T_listi"]), m.uzel("VertexColor")
    # R = světlejší okraj koruny, G = náhoda pro každou větvičku, B = jak moc se houpe
    stin = m.uzel("LinearInterpolate", {"Alpha": (body, "R")}, const_a=0.8, const_b=1.2)
    odstin = m.uzel("LinearInterpolate", {"A": m.barva(0.80, 0.90, 0.72), "B": m.barva(1.16, 1.06, 0.86),
                                          "Alpha": m.uzel("Add", {"A": m.krat((body, "G"), m.cislo(0.35)), "B": m.krat(m.uzel("PerInstanceRandom"), m.cislo(0.65))})})
    barva = m.krat(m.krat((obr, "RGB"), stin), odstin)
    m.vystup(barva, V.MP_BASE_COLOR)
    m.vystup(m.krat(barva, m.barva(0.95, 1.15, 0.38)), V.MP_SUBSURFACE_COLOR)        # listí prosvítá do žlutozelena
    # Světlo, které se v koruně odráží od listu k listu, Unreal u řídkého listí nespočítá a stinná strana by byla skoro černá.
    m.vystup(m.krat(barva, m.cislo(SVETLO_V_KORUNE)), V.MP_EMISSIVE_COLOR)
    m.vystup((obr, "A"), V.MP_OPACITY_MASK)
    m.vystup(m.cislo(0.72), V.MP_ROUGHNESS)
    m.vystup(m.cislo(0.25), V.MP_SPECULAR)
    # Normály v modelu míří ven z koruny. U rubu listu je Unreal otočí, tímhle se vrátí zpátky.
    m.vystup(m.krat(m.barva(0, 0, 1), m.uzel("TwoSidedSign")), V.MP_NORMAL)
    vitr = m.uzel("Custom", code="float t = View.GameTime; float f = dot(P.xy, float2(0.0011, 0.0017)) + P.z * 0.0013;\n"
                                 "float2 pomalu = float2(sin(t * 1.1 + f), sin(t * 0.83 + f * 1.3));\n"
                                 "float rychle = sin(t * 4.7 + f * 9.0) * 0.35;\n"
                                 "return float3(pomalu * 5.0 + rychle * 2.0, rychle * 3.0) * S * S;",
                  output_type=unreal.CustomMaterialOutputType.CMOT_FLOAT3, description="Vitr")
    vstupy = []
    for jmeno in ("P", "S"):
        v = unreal.CustomInput()
        v.set_editor_property("input_name", jmeno)
        vstupy.append(v)
    vitr.set_editor_property("inputs", vstupy)
    E.connect_material_expressions(m.uzel("WorldPosition"), "", vitr, "P")
    E.connect_material_expressions(body, "B", vitr, "S")
    m.vystup(vitr, V.MP_WORLD_POSITION_OFFSET)
    hotove = {"listi": m.hotovo()}
    for slot in ("kura", "kura_briza"):
        k = Material("M_" + slot)
        o = k.obrazek("Barva", t["T_" + slot])
        k.vystup((o, "RGB"), V.MP_BASE_COLOR)
        k.vystup(k.cislo(0.9), V.MP_ROUGHNESS)
        hotove[slot] = k.hotovo()
    return hotove


def obarvi(model, materialy):
    """Nastaví všechny materiály naráz: po každé změně totiž Unreal celý model znovu přepočítá."""
    seznam = list(model.get_editor_property("static_materials"))
    for s in seznam:
        jmeno = str(s.get_editor_property("material_slot_name"))
        if jmeno not in materialy:
            raise ChybaVzhledu("Model {} má neznámý materiál {}.".format(model.get_name(), jmeno))
        s.set_editor_property("material_interface", materialy[jmeno])
    model.set_editor_property("static_materials", seznam)


# ---------------------------------------------------------------- modely stromů

def _kolize_kmene(model, popis):
    """Narazit se dá jen do kmene, listím se projde. Keře nepřekážejí vůbec."""
    r, h = popis["kmen_polomer"] * 100, popis["koruna_od"] * 100 + 60
    tvar = unreal.KAggregateGeom()
    tvar.import_text("(SphylElems=((Center=(X=0,Y=0,Z={}),Radius={},Length={},Name=\"kmen\")))".format(h / 2, r * 1.1, max(h - 2 * r, 1)) if r else "()")
    telo = model.get_editor_property("body_setup")
    telo.set_editor_property("agg_geom", tvar)
    telo.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_SIMPLE_AS_COMPLEX)


def modely_stromu(importuj_soubor):
    """Naimportuje stromy a složí jim tři úrovně podrobnosti. Vrátí {jméno: typ porostu}."""
    with open(os.path.join(MODELY_STROMU, "stromy.json"), encoding="utf-8") as f:
        popis = json.load(f)["modely"]
    materialy = materialy_stromu()
    dily = {m.get_name(): m for m in importuj_soubor(os.path.join(MODELY_STROMU, "stromy.glb"), STROMY + "/Dily")}
    nastroj = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    typy = {}
    for jmeno, p in sorted(popis.items()):
        urovne = [dily.get("{}_{}".format(jmeno, i)) for i in range(len(p["trojuhelniku"]))]
        if None in urovne:
            raise ChybaVzhledu("V souboru stromů chybí některá podrobnost stromu {}.".format(jmeno))
        for u in urovne:
            obarvi(u, materialy)
            nanite = nastroj.get_nanite_settings(u)
            nanite.set_editor_property("enabled", False)
            nastroj.set_nanite_settings(u, nanite, apply_changes=True)
        cil = STROMY + "/SM_" + jmeno
        if L.does_asset_exist(cil):
            model = L.load_asset(cil)
            if nastroj.set_lod_from_static_mesh(model, 0, urovne[0], 0, True) < 0:
                raise ChybaVzhledu("Strom {} se nepodařilo obnovit.".format(jmeno))
        else:
            model = L.duplicate_asset(urovne[0].get_path_name(), cil)
        for i, u in enumerate(urovne[1:], 1):
            if nastroj.set_lod_from_static_mesh(model, i, u, 0, True) < 0:
                raise ChybaVzhledu("Strom {}: nepodařilo se přidat podrobnost {}.".format(jmeno, i))
        nastroj.set_lod_screen_sizes(model, list(VELIKOST_LOD))
        _kolize_kmene(model, p)
        obarvi(model, materialy)
        uloz(model)
        typy[jmeno] = _typ_porostu(jmeno, model, p)
    L.delete_directory(STROMY + "/Dily")
    return typy, popis


def _typ_porostu(jmeno, model, popis):
    cesta = STROMY + "/FT_" + jmeno
    t = L.load_asset(cesta) if L.does_asset_exist(cesta) else nastroje().create_asset(
        "FT_" + jmeno, STROMY, unreal.FoliageType_InstancedStaticMesh, unreal.FoliageType_InstancedStaticMeshFactory())
    t.set_editor_property("mesh", model)
    telo = t.get_editor_property("body_instance")
    telo.set_editor_property("collision_profile_name", "BlockAll" if popis["kmen_polomer"] else "NoCollision")
    nastav(t, dict(body_instance=telo, world_position_offset_disable_distance=DOHLED_VETRU, affect_distance_field_lighting=False,
                   mobility=unreal.ComponentMobility.STATIC))
    uloz(t)
    return t


# ---------------------------------------------------------------- rozmístění

def vyber_model(druh, vyska, otoceni):
    dvojice = "ab"[int(otoceni) % 2]
    if druh == "smrk":
        return "smrk_a"
    if druh == "ker":
        return "ker_" + dvojice
    if vyska < 7.5:
        return "mlady_a" if druh == "lipa" else "mlady_b"
    return druh + "_" + dvojice


def smaz_stromy(svet):
    if L.does_directory_exist(STROMY):
        for cesta in L.list_assets(STROMY, recursive=False):
            t = L.load_asset(cesta)
            if isinstance(t, unreal.FoliageType):
                unreal.InstancedFoliageActor.remove_all_instances(svet, t)


def rozmisti_stromy(svet, soubor, typy, popis):
    """Každému stromu dá změřenou výšku a šířku koruny. Vrátí počet a místa pro kontrolu."""
    with open(soubor, encoding="utf-8") as f:
        data = json.load(f)
    podle_modelu, mista = {}, []
    for d, x, y, z, vyska, polomer, otoceni in data["stromy"]:
        jmeno = vyber_model(data["druhy"][d], vyska, otoceni)
        p = popis[jmeno]
        svisle = vyska / p["vyska"]
        sirka = min(max(polomer / p["polomer"], svisle * 0.6), svisle * 1.7)
        podle_modelu.setdefault(jmeno, []).append(unreal.Transform(
            location=unreal.Vector(x * 100, y * 100, z * 100 - 6), rotation=unreal.Rotator(roll=0, pitch=0, yaw=otoceni),
            scale=unreal.Vector(sirka, sirka, svisle)))
        mista.append((x * 100, y * 100, z * 100))
    for jmeno, transformace in sorted(podle_modelu.items()):
        unreal.InstancedFoliageActor.add_instances(svet, typy[jmeno], transformace)
    return len(mista), mista
