"""Vzhled mapy v Unrealu: materiály fasád, střech a země, stromy, lampy, lavičky a zaparkovaná auta a jejich rozmístění.

Samostatně se nespouští, používá ho importuj.py. Opakované spuštění stávající materiály a stromy nahradí.
"""
import json
import os

import unreal

KOREN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OBRAZKY_FASAD = os.path.join(KOREN, "vystup", "fasady")
MODELY_STROMU = os.path.join(KOREN, "vystup", "stromy")
OBRAZKY_ZEME = os.path.join(KOREN, "vystup", "zem")
MODELY_ULIC = os.path.join(KOREN, "vystup", "ulice")
MATERIALY = "/Game/GrandTour/Materialy"
STROMY = "/Game/GrandTour/Stromy"
ULICE = "/Game/GrandTour/Ulice"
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
            raise ChybaVzhledu("Chybí obrázek {}. Vyrobí ho skripty ve složkách fasady, stromy, ulice a zem.".format(cesta))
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

    def obrazek(self, nazev, textura, uv=None, jako=None):
        """`jako`: druh obrázku, když se podle jména parametru poznat nedá."""
        druh = {"Normala": unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL, "Vlastnosti": unreal.MaterialSamplerType.SAMPLERTYPE_MASKS}
        return self.uzel("TextureSampleParameter2D", {"UVs": uv} if uv else {}, parameter_name=nazev, texture=textura,
                         sampler_type=druh.get(jako or nazev, unreal.MaterialSamplerType.SAMPLERTYPE_COLOR))

    def barva_bodu(self):
        """Barva domu uložená v bodech modelu. V souboru je tak, jak ji vidí oko, materiál ji chce lineární."""
        return self.uzel("Power", {"Base": self.uzel("VertexColor")}, const_exponent=2.2)

    def vypocet(self, popis, kod, vysledek, **vstupy):
        """Uzel s vlastním výpočtem. `vysledek`: kolik čísel vrací (2 nebo 3)."""
        u = self.uzel("Custom", code=kod, description=popis, output_type=getattr(unreal.CustomMaterialOutputType, "CMOT_FLOAT{}".format(vysledek)))
        seznam = []
        for jmeno in vstupy:
            v = unreal.CustomInput()
            v.set_editor_property("input_name", jmeno)
            seznam.append(v)
        u.set_editor_property("inputs", seznam)
        for jmeno, zdroj in vstupy.items():
            z, vystup = zdroj if isinstance(zdroj, tuple) else (zdroj, "")
            if not E.connect_material_expressions(z, vystup, u, jmeno):
                raise ChybaVzhledu("Materiál {}: nejde připojit {} do výpočtu {}.".format(self.m.get_name(), jmeno, popis))
        return u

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
        hotove[povrch] = _podle_vzoru("MI_" + povrch, zaklad, sada(povrch), Opakovani=1.0 / m)
    return hotove


def _podle_vzoru(jmeno, vzor, textury, **cisla):
    """Materiál, který se od vzoru liší jen obrázky a čísly."""
    cesta = MATERIALY + "/" + jmeno
    mi = L.load_asset(cesta) if L.does_asset_exist(cesta) else nastroje().create_asset(
        jmeno, MATERIALY, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    E.set_material_instance_parent(mi, vzor)
    for d, t in textury.items():
        E.set_material_instance_texture_parameter_value(mi, d, t)
    for n, h in cisla.items():
        E.set_material_instance_scalar_parameter_value(mi, n, h)
    E.update_material_instance(mi)
    uloz(mi)
    return mi


# ---------------------------------------------------------------- zem

# jak moc se povrch leskne (0,5 = obyčejný kámen) a jak silné jsou na něm velké světlé a tmavé skvrny
VZHLED_ZEME = {"asfalt": (0.42, 0.22), "trava": (0.18, 0.42), "mlat": (0.25, 0.24), "sterk": (0.3, 0.2), "kostky": (0.5, 0.16),
               "mozaika": (0.5, 0.16), "dlazdice": (0.45, 0.16), "obrubnik": (0.45, 0.12), "koleje": (0.3, 0.16)}


def _skvrny(m, textura):
    """Pomalé změny jasu po desítkách metrů, ať velké plochy nevypadají jako tapeta. Vrátí číslo kolem 0,5 a obrázek skvrn."""
    uv = m.uzel("TextureCoordinate")
    velke = m.obrazek("Skvrny", textura, m.krat(uv, m.cislo(1 / 47.0)), "Vlastnosti")
    male = m.obrazek("Skvrny", textura, m.krat(uv, m.cislo(1 / 11.3)), "Vlastnosti")
    return m.uzel("LinearInterpolate", {"A": (velke, "R"), "B": (male, "G")}, const_alpha=0.4), male


def _material_zeme(jmeno, textury, skvrny, volny):
    """Povrch opakovaný po metrech. `volny` = bez pravidelného vzoru: míchá se s pootočenou kopií, aby opakování nebylo vidět."""
    m = Material(jmeno)
    uv = m.krat(m.uzel("TextureCoordinate"), m.uzel("ScalarParameter", parameter_name="Opakovani", default_value=0.33))
    vlastnosti = m.obrazek("Vlastnosti", textury["Vlastnosti"], uv)
    barva, normala = (m.obrazek("Barva", textury["Barva"], uv), "RGB"), (m.obrazek("Normala", textury["Normala"], uv), "RGB")
    jas, male = _skvrny(m, skvrny)
    if volny:
        uv2 = m.vypocet("Pootocit", "return float2(U.y, -U.x) * 0.73 + 0.37;", 2, U=uv)
        kolik = m.vypocet("Michat", "return smoothstep(0.42, 0.58, S).xx;", 2, S=(male, "B"))
        barva = m.uzel("LinearInterpolate", {"A": barva, "B": (m.obrazek("Barva", textury["Barva"], uv2), "RGB"), "Alpha": (kolik, "")})
        normala = m.vypocet("Normaly", "return normalize(lerp(A, float3(-B.y, B.x, B.z), K.x));", 3, A=normala,
                            B=(m.obrazek("Normala", textury["Normala"], uv2), "RGB"), K=kolik)
    # Obrázky jsou šedé s průměrem 0,5: dvojnásobek krát barva v bodech modelu dá přesně barvu povrchu.
    sila = m.uzel("ScalarParameter", parameter_name="Skvrnitost", default_value=0.2)
    odstin = m.vypocet("Odstin", "return B * T * 2.0 * (1.0 + (S - 0.5) * 2.0 * K);", 3, B=barva, T=m.barva_bodu(), S=jas, K=sila)
    m.vystup(odstin, V.MP_BASE_COLOR)
    m.vystup(normala, V.MP_NORMAL)
    m.vystup((vlastnosti, "R"), V.MP_AMBIENT_OCCLUSION)
    m.vystup((vlastnosti, "G"), V.MP_ROUGHNESS)
    m.vystup(m.uzel("ScalarParameter", parameter_name="Lesk", default_value=0.4), V.MP_SPECULAR)
    return m.hotovo()


def _voda(textury):
    m = Material("M_Voda")
    uv = m.uzel("TextureCoordinate")
    vlny = [m.obrazek("Normala", textury["Normala"], m.uzel("Panner", {"Coordinate": m.krat(uv, m.cislo(k))}, speed_x=x, speed_y=y))
            for k, x, y in ((1 / 7.0, 0.012, 0.006), (1 / 2.9, -0.017, 0.021))]
    m.vystup(m.barva_bodu(), V.MP_BASE_COLOR)
    m.vystup(m.vypocet("Vlny", "return normalize(float3(A.xy * 0.4 + B.xy * 0.25, 1.0));", 3, A=(vlny[0], "RGB"), B=(vlny[1], "RGB")), V.MP_NORMAL)
    m.vystup(m.cislo(0.07), V.MP_ROUGHNESS)
    m.vystup(m.cislo(0.5), V.MP_SPECULAR)
    return m.hotovo()


def _cara(textury, metru):
    """Barva na vozovce, místy ošoupaná až na asfalt."""
    m = Material("M_Cara")
    uv = m.krat(m.uzel("TextureCoordinate"), m.cislo(1.0 / metru))
    barva, vlastnosti = m.obrazek("Barva", textury["Barva"], uv), m.obrazek("Vlastnosti", textury["Vlastnosti"], uv)
    natreno = m.krat(m.krat((barva, "RGB"), m.barva_bodu()), m.cislo(2.0))
    m.vystup(m.uzel("LinearInterpolate", {"A": m.barva(0.095, 0.095, 0.098), "B": natreno, "Alpha": (vlastnosti, "B")}), V.MP_BASE_COLOR)
    m.vystup((m.obrazek("Normala", textury["Normala"], uv), "RGB"), V.MP_NORMAL)
    m.vystup((vlastnosti, "G"), V.MP_ROUGHNESS)
    return m.hotovo()


def _kov():
    m = Material("M_Kolejnice")
    m.vystup(m.barva_bodu(), V.MP_BASE_COLOR)
    m.vystup(m.cislo(0.85), V.MP_METALLIC)
    m.vystup(m.cislo(0.36), V.MP_ROUGHNESS)
    return m.hotovo()


def materialy_zeme():
    """Vrátí {jméno části modelu: materiál} pro zem, obrubníky a všechno, co leží na zemi."""
    with open(os.path.join(OBRAZKY_ZEME, "povrchy.json"), encoding="utf-8") as f:
        popis = json.load(f)
    druhy = ("Barva", "Normala", "Vlastnosti")
    t = obrazky(OBRAZKY_ZEME, ["T_zem_{}_{}".format(p, d) for p in sorted(popis["metru"]) for d in druhy] + ["T_zem_skvrny_Vlastnosti"], MATERIALY)
    sada = lambda p: {d: t["T_zem_{}_{}".format(p, d)] for d in druhy}
    skvrny = t["T_zem_skvrny_Vlastnosti"]
    vzory = {True: _material_zeme("M_ZemVolna", sada("asfalt"), skvrny, True), False: _material_zeme("M_ZemVzor", sada("dlazdice"), skvrny, False)}
    hotove = {"voda": _voda(sada("voda")), "cara": _cara(sada("cara"), popis["metru"]["cara"]), "kov": _kov()}
    for povrch, (lesk, sila) in sorted(VZHLED_ZEME.items()):
        hotove[povrch] = _podle_vzoru("MI_zem_" + povrch, vzory[povrch in popis["volne"]], sada(povrch),
                                      Opakovani=1.0 / popis["metru"][povrch], Lesk=lesk, Skvrnitost=sila)
    return hotove


def uklid_letecky_snimek(slozka):
    """Dřívější verze mapy měla na zemi letecký snímek. Když ho už nic nepoužívá, z projektu zmizí."""
    for cesta in sorted(c for c in L.list_assets(slozka, recursive=True) if c.split("/")[-1].split(".")[0] == "ortofoto"):      # nejdřív materiál, pak obrázek
        if not [r for r in L.find_package_referencers_for_asset(cesta, False) if not str(r).startswith(slozka + "/")]:
            L.delete_asset(cesta)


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
    vitr = m.vypocet("Vitr", "float t = View.GameTime; float f = dot(P.xy, float2(0.0011, 0.0017)) + P.z * 0.0013;\n"
                             "float2 pomalu = float2(sin(t * 1.1 + f), sin(t * 0.83 + f * 1.3));\n"
                             "float rychle = sin(t * 4.7 + f * 9.0) * 0.35;\n"
                             "return float3(pomalu * 5.0 + rychle * 2.0, rychle * 3.0) * S * S;", 3, P=m.uzel("WorldPosition"), S=(body, "B"))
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


def smaz_porost(svet):
    """Odstraní z mapy stromy a vybavení ulic z minulého importu."""
    for slozka in (STROMY, ULICE):
        if L.does_directory_exist(slozka):
            for cesta in L.list_assets(slozka, recursive=False):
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


# ---------------------------------------------------------------- vybavení ulic

LAKY = [(0.62, 0.63, 0.63), (0.62, 0.63, 0.63), (0.33, 0.345, 0.36), (0.33, 0.345, 0.36), (0.075, 0.08, 0.088), (0.075, 0.08, 0.088), (0.012, 0.012, 0.014),
        (0.012, 0.012, 0.014), (0.016, 0.05, 0.16), (0.10, 0.20, 0.34), (0.30, 0.012, 0.014), (0.03, 0.075, 0.05), (0.42, 0.36, 0.25)]      # barvy laků, častější jsou dvakrát
SPZ_V_OBRAZKU = 4, 16        # sloupců a řad v obrázku T_spz


def vyber_spz(kolikata):
    """Výpočet pro materiál: místo v obrázku značek pro značku číslo `kolikata` (vzorec)."""
    return "const float n = {2};\nreturn (saturate(U) + float2(fmod(n, {0}.0), floor(n / {0}.0))) / float2({0}.0, {1}.0);".format(*SPZ_V_OBRAZKU, kolikata)


def materialy_ulic():
    """Vrátí {jméno části modelu: materiál} pro značky, lampy, lavičky a zaparkovaná auta."""
    t = obrazky(MODELY_ULIC, ["T_znacky", "T_spz"], ULICE)
    m = Material("M_Znacky")
    m.vystup((m.obrazek("Barva", t["T_znacky"]), "RGB"), V.MP_BASE_COLOR)
    m.vystup(m.cislo(0.42), V.MP_ROUGHNESS)
    hotove = {"znacky": m.hotovo()}

    # Barva je v bodech modelu, drsnost a kovovost v souřadnicích obrázku. Lak má k drsnosti přičtené 2 a barvu dostane podle kusu.
    # Ke kovovosti aut je přičtené, co se na jedoucím autě hýbe nebo svítí (viz ulice/auta.py), tady se to jen odečte.
    m = Material("M_Ulice")
    uv = m.uzel("TextureCoordinate")
    m.vystup(m.barva_bodu(), V.MP_BASE_COLOR)
    m.vystup(m.uzel("ComponentMask", {"": uv}, r=True, g=False, b=False, a=False), V.MP_ROUGHNESS)
    m.vystup(m.uzel("ComponentMask", {"": uv}, r=False, g=True, b=False, a=False), V.MP_METALLIC)
    hotove["ulice"] = m.hotovo()

    m = Material("M_ZaparkovaneAuto")
    uv, nahoda = m.uzel("TextureCoordinate"), m.uzel("PerInstanceRandom")
    barvy = ", ".join("float3({}, {}, {})".format(*b) for b in LAKY)
    m.vystup(m.vypocet("Lak", "const float3 p[{0}] = {{ {1} }};\nreturn U.x > 1.5 ? p[min((int)(N * {0}), {2})] : B;".format(len(LAKY), barvy, len(LAKY) - 1), 3,
                       U=uv, N=nahoda, B=m.barva_bodu()), V.MP_BASE_COLOR)
    m.vystup(m.uzel("ComponentMask", {"": m.vypocet("Drsnost", "return float2(U.x > 1.5 ? U.x - 2.0 : U.x, 0);", 2, U=uv)}, r=True, g=False, b=False, a=False), V.MP_ROUGHNESS)
    m.vystup(m.uzel("ComponentMask", {"": m.vypocet("Kovovost", "return float2(U.y - 2.0 * floor((U.y + 0.02) / 2.0), 0);", 2, U=uv)}, r=True, g=False, b=False, a=False), V.MP_METALLIC)
    hotove["auto"] = m.hotovo()

    m = Material("M_ZaparkovaneSPZ")
    kde = m.vypocet("VyberSPZ", vyber_spz("floor(frac(N * 7.31) * {}.0)".format(SPZ_V_OBRAZKU[0] * SPZ_V_OBRAZKU[1])), 2,
                    U=m.uzel("TextureCoordinate"), N=m.uzel("PerInstanceRandom"))
    m.vystup((m.obrazek("Barva", t["T_spz"], kde), "RGB"), V.MP_BASE_COLOR)
    m.vystup(m.cislo(0.4), V.MP_ROUGHNESS)
    hotove["spz"] = m.hotovo()
    return hotove


def _jednoduche_kolize(model, tvary):
    """Do lamp, laviček a aut se naráží podle kvádrů, válců a koulí z popisu modelů, je to rychlejší než podle celého tvaru."""
    kvadry, valce, koule = [], [], []
    for i, t in enumerate(tvary):
        x, y, z = (v * 100 for v in t["stred"])
        if t["tvar"] == "kvadr":
            a, b, c = (v * 100 for v in t["rozmer"])
            kvadry.append("(Center=(X={},Y={},Z={}),X={},Y={},Z={},Name=\"k{}\")".format(x, y, z, a, b, c, i))
        elif t["tvar"] == "koule":
            koule.append("(Center=(X={},Y={},Z={}),Radius={},Name=\"o{}\")".format(x, y, z, t["polomer"][0] * 100, i))
        else:
            r, h = t["polomer"] * 100, t["vyska"] * 100
            valce.append("(Center=(X={},Y={},Z={}),Radius={},Length={},Name=\"v{}\")".format(x, y, z, r, max(h - 2 * r, 1), i))
    casti = ["{}=({})".format(jmeno, ",".join(kusy)) for jmeno, kusy in (("BoxElems", kvadry), ("SphylElems", valce), ("SphereElems", koule)) if kusy]
    tvar = unreal.KAggregateGeom()
    tvar.import_text("({})".format(",".join(casti)))
    telo = model.get_editor_property("body_setup")
    telo.set_editor_property("agg_geom", tvar)
    telo.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_SIMPLE_AS_COMPLEX)


def modely_ulic(importuj_soubor, materialy):
    """Naimportuje lampy, lavičky, koše a auta. Vrátí {jméno: typ porostu}."""
    nastroj = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    typy = {}
    for soubor in ("ulice", "auta"):
        for pripona in (".json", ".glb"):
            if not os.path.isfile(os.path.join(MODELY_ULIC, soubor + pripona)):
                raise ChybaVzhledu("Chybí soubor vystup/ulice/{}. Vyrobí ho ulice/{}.py.".format(soubor + pripona, "modely" if soubor == "ulice" else "auta"))
        with open(os.path.join(MODELY_ULIC, soubor + ".json"), encoding="utf-8") as f:
            popis = json.load(f)["modely"]
        modely = {m.get_name(): m for m in importuj_soubor(os.path.join(MODELY_ULIC, soubor + ".glb"), "{}/Modely_{}".format(ULICE, soubor))}
        for jmeno, p in sorted(popis.items()):
            model = modely.get(jmeno)
            if model is None:
                raise ChybaVzhledu("V souboru {}.glb chybí model {}.".format(soubor, jmeno))
            k = model.get_bounding_box()
            rozdil = max(abs(a - b * 100) for a, b in zip((k.min.x, k.min.y, k.max.x, k.max.y), p["od"][:2] + p["do"][:2]))
            if rozdil > 5:
                raise ChybaVzhledu("Model {} má po importu jiné rozměry nebo otočení, než má mít (o {:.0f} cm).".format(jmeno, rozdil))
            obarvi(model, materialy)
            _jednoduche_kolize(model, p["kolize"])
            # Kusů jsou stovky a auta mají desítky tisíc trojúhelníků: Nanite je v dálce sám zjednoduší.
            nanite = nastroj.get_nanite_settings(model)
            nanite.set_editor_property("enabled", True)
            nastroj.set_nanite_settings(model, nanite, apply_changes=True)
            uloz(model)
            typy[jmeno] = _typ_vybaveni(jmeno, model, bool(p["kolize"]))
    return typy


def _typ_vybaveni(jmeno, model, prekazi):
    cesta = ULICE + "/FT_" + jmeno
    t = L.load_asset(cesta) if L.does_asset_exist(cesta) else nastroje().create_asset(
        "FT_" + jmeno, ULICE, unreal.FoliageType_InstancedStaticMesh, unreal.FoliageType_InstancedStaticMeshFactory())
    t.set_editor_property("mesh", model)
    telo = t.get_editor_property("body_instance")
    telo.set_editor_property("collision_profile_name", "BlockAll" if prekazi else "NoCollision")
    nastav(t, dict(body_instance=telo, affect_distance_field_lighting=jmeno.startswith("auto"), mobility=unreal.ComponentMobility.STATIC))
    uloz(t)
    return t


def rozmisti_vybaveni(svet, soubor, typy):
    """Vrátí počet kusů a místa lamp a košů pro kontrolu, že stojí na zemi."""
    with open(soubor, encoding="utf-8") as f:
        kusy = json.load(f)["kusy"]
    pocet, mista = 0, []
    for jmeno, seznam in sorted(kusy.items()):
        if jmeno not in typy:
            raise ChybaVzhledu("Pro vybavení {} chybí model.".format(jmeno))
        unreal.InstancedFoliageActor.add_instances(svet, typy[jmeno], [unreal.Transform(
            location=unreal.Vector(x * 100, y * 100, z * 100), rotation=unreal.Rotator(roll=naklon, pitch=predklon, yaw=otoceni),
            scale=unreal.Vector(1, 1, 1)) for x, y, z, otoceni, predklon, naklon in seznam])
        pocet += len(seznam)
        if jmeno == "kos" or jmeno.startswith("lampa") and "nastenna" not in jmeno:
            mista += [(x * 100, y * 100, z * 100) for x, y, z, *_ in seznam]
    return pocet, mista
