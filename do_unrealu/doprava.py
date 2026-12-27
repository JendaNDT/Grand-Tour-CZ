"""Rozjede v Unreal Engine 5.9 dopravu a chodce: jezdící auta, tramvaje, lidi na chodnících, semafory a správce, který je řídí.

Spouští se uvnitř editoru stejně jako importuj.py, a to až po importuj.py, hrac.py a auto.py. Potřebuje:
- vystup/<mapa>/provoz.json a provoz.bin s jízdními pruhy a trasami chodců, který zapíše priprav_mapu.py,
- model tramvaje ve vystup/tramvaj z tramvaj/vuz.py a její zvuky z tramvaj/zvuky.py (vyrobí je i priprav_mapu.py),
- modely semaforů ve vystup/ulice/semafory.glb z ulice/semafory.py (vyrobí je i priprav_mapu.py),
- modely lidí ve vystup/postava/chodci z postava/chodci.py a zvuky ve vystup/auta/zvuky z auta/zvuky.py,
- modely aut, které do projektu dal importuj.py (jsou to stejná auta, jaká v ulicích parkují).
Jak se auta a lidé chovají, je napsané v provoz/logika.py. Tenhle skript to přeloží do Blueprintu BP_Provoz a přidá, co jde
udělat jen v Unrealu: postavit modely na správná místa, zahrát zvuky a po nárazu zapnout fyziku. Dá se pouštět opakovaně.
"""
import bisect
import importlib
import json
import os
import sys

import unreal

try:
    _TADY = os.path.dirname(os.path.abspath(__file__))
except NameError:
    _TADY = os.path.dirname(os.path.abspath(sys.argv[0]))
KOREN = os.path.dirname(_TADY)
for _slozka in (_TADY, KOREN):
    if _slozka not in sys.path:
        sys.path.insert(0, _slozka)
import preklad  # noqa: E402
import stavebnice as s  # noqa: E402
import tramvaje  # noqa: E402
from provoz import data as data_provozu, vychozi  # noqa: E402

for _modul in (s, preklad, vychozi, data_provozu, tramvaje):        # editor si jinak pamatuje verzi z minulého spuštění
    importlib.reload(_modul)

VYSTUP = os.path.join(KOREN, "vystup")
CIL = s.HRA + "/Provoz"
JMENO_V_MAPE = "Provoz"
DLOUHY_SEZNAM = 20000       # delší seznamy (body pruhů a tras) patří do DA_Provoz_*: Blueprint by si je ukládal i jako text a měl by stovky MB
KUS_SEZNAMU = 600000        # tolik položek každého seznamu má jeden DA_Provoz_*, soubory pak mají nejvýš desítky MB
NEJVETSI_SOUBOR = 95e6      # GitHub bere nejvýš 100 MB
zapis = s.Zprava("doprava", os.path.join(_TADY, "posledni_doprava.txt"))

AUT, LIDI = 45, 40                          # kolik jich je v ulicích kolem hráče najednou
MODELY_AUT = ["auto_radbuza", "auto_berounka", "auto_radbuza", "auto_mze", "auto_berounka", "auto_uslava"]      # častější jsou dvakrát
HMOTNOST = 1150.0
KOLO = dict(X=130.0, Y=73.5, R=31.0)        # cm, stejná místa kol má auta/radbuza.py
ZARE = 4.0, 0.15                            # ve dne a v noci: jak silně svítí sklo semaforu; ve dne od 15 a v noci od 0.9 výš červená z pohledu hráče bledne do žluta
SVETLO_AUTA = dict(intensity=420.0, attenuation_radius=4200.0, inner_cone_angle=12.0, outer_cone_angle=34.0)     # obě světla dohromady, zapíná je BP_Obloha
CHUZE = 150.0                               # cm/s, pro tuhle rychlost je spočítaný pohyb A_Chuze

# Barvy oblečení (lineárně). Každý člověk si z řádku jednu vylosuje. Klíč říká, podle kterého ze čtyř náhodných čísel,
# násobek zařídí, aby dvě věci se stejným klíčem nebyly vždy sladěné.
LIDE = ["muz_mikina", "zena_kabat", "muz_svetr", "zena_perova", "muz_perova", "zena_svetr", "muz_starsi", "zena_starsi"]
SVRSKY = [(.014, .014, .016), (.018, .034, .085), (.16, .165, .17), (.13, .014, .022), (.07, .08, .035), (.36, .27, .17), (.012, .10, .11), (.40, .19, .03)]
LATKY = {       # látka: (barvy, klíč, násobek, drsnost, obrázky, opakování, hrbolatost)
    "Svrsek": (SVRSKY, 0, 1.0, .90, "Uplet", .6, .7), "Lem": ([tuple(.8 * x for x in b) for b in SVRSKY], 0, 1.0, .92, "Uplet", .6, .7),
    "Dziny": ([(.026, .044, .088), (.012, .013, .018), (.06, .09, .15), (.05, .045, .04), (.15, .115, .075), (.03, .03, .033)], 1, 1.0, .86, "Dzinovina", 1.0, .8),
    "Boty": ([(.55, .54, .51), (.015, .015, .016), (.09, .045, .022), (.14, .14, .15)], 1, 7.3, .62, "Uplet", 1.4, .25),
    "Podrazka": ([(.62, .61, .58), (.02, .02, .02), (.05, .035, .025), (.60, .60, .58)], 1, 7.3, .70, "Kuze", .5, .3),
    "Vlasy": ([(.045, .026, .016), (.014, .010, .008), (.10, .055, .028), (.32, .20, .085), (.16, .050, .016), (.06, .045, .036)], 2, 1.0, .55, "Kuze", .7, .2),
    "VlasySede": ([(.42, .41, .40), (.60, .59, .57), (.28, .27, .26)], 2, 1.0, .60, "Kuze", .7, .2),
    "Kuze": ([(.52, .29, .20), (.60, .36, .265), (.46, .245, .16), (.55, .31, .215), (.30, .15, .085)], 3, 1.0, .48, "Kuze", 1.0, .35),
    "Rty": ([(.40, .16, .135), (.45, .19, .165), (.35, .135, .11), (.42, .165, .14), (.21, .085, .062)], 3, 1.0, .42, "Kuze", 1.0, .3),
    "Doplnek": ([(.22, .014, .018), (.013, .013, .015), (.03, .055, .14), (.20, .20, .205), (.36, .20, .035), (.05, .10, .06)], 0, 5.7, .80, "Uplet", .8, .6),
    "Belmo": ([(.72, .70, .67)], 3, 1.0, .18, "Kuze", 1.0, 0.0), "Zornice": ([(.004, .004, .004)], 3, 1.0, .08, "Kuze", 1.0, 0.0),
    "Duhovka": ([(.06, .13, .16), (.05, .028, .014), (.07, .10, .05)], 3, 11.3, .12, "Kuze", 1.0, 0.0)}


# ---------------------------------------------------------------- materiály

def data_kusu(m, *jmena):
    """Čísla, která každému autu nebo člověku posílá BP_Provoz. Pořadí ve výčtu je číslo políčka."""
    return {j: m.uzel("ScalarParameter", parameter_name=j, default_value=0.0, use_custom_primitive_data=True, primitive_data_index=i) for i, j in enumerate(jmena) if j}


def materialy_aut(laky, vyber_spz):
    """Stejné modely jako zaparkovaná auta, jen se točí kola a svítí světla. Co je co, je zakódované v souřadnicích obrázku (ulice/auta.py)."""
    P, V = unreal.MaterialPositionTransformSource, unreal.MaterialVectorCoordTransform
    m = s.Material(CIL + "/Materialy", "M_JedouciAuto")
    d = data_kusu(m, "Kola", "Volant", "Brzda", "Blinkr", "Lak")
    uv = m.uzel("TextureCoordinate")
    misto = m.uzel("TransformPosition", transform_source_type=P.TRANSFORMPOSSOURCE_WORLD, transform_type=P.TRANSFORMPOSSOURCE_LOCAL)
    m.spoj(m.uzel("WorldPosition", world_position_shader_offset=unreal.WorldPositionIncludedOffsets.WPT_EXCLUDE_ALL_SHADER_OFFSETS), misto, "")
    otoc = ("const float a = K * 6.2831853, b = P.x > 0 ? radians(Z) : 0;\n"
            "float3 e = float3(D.x * cos(a) + D.z * sin(a), D.y, D.z * cos(a) - D.x * sin(a));\n"
            "e = float3(e.x * cos(b) - e.y * sin(b), e.x * sin(b) + e.y * cos(b), e.z);\n")
    kolo = "const bool kolo = abs(floor((U.y + 0.02) / 2.0) - 1.0) < 0.5;\n"
    posun = m.vypocet("Kola", kolo + "if (!kolo) return float3(0, 0, 0);\nconst float3 D = P - float3(P.x > 0 ? {X} : -{X}, P.y > 0 ? {Y} : -{Y}, {R});\n".format(**KOLO)
                      + otoc + "return e - D;", 3, P=misto, U=uv, K=d["Kola"], Z=d["Volant"])
    svet = lambda co: m.spoj(co, m.uzel("Transform", transform_source_type=unreal.MaterialVectorCoordTransformSource.TRANSFORMSOURCE_LOCAL,
                                        transform_type=V.TRANSFORM_WORLD), "")
    m.vystup(svet(posun), "WORLD_POSITION_OFFSET")
    normala = m.spoj(m.uzel("VertexNormalWS"), m.uzel("Transform", transform_source_type=unreal.MaterialVectorCoordTransformSource.TRANSFORMSOURCE_WORLD,
                                                       transform_type=V.TRANSFORM_LOCAL), "")
    m.vystup(svet(m.vypocet("NormalaKola", kolo + "if (!kolo) return D;\n" + otoc + "return e;", 3, P=misto, U=uv, D=normala, K=d["Kola"], Z=d["Volant"])), "NORMAL")

    bod = m.spoj(m.uzel("VertexColor"), m.uzel("Power", const_exponent=2.2), "Base")
    barvy = ", ".join("float3({}, {}, {})".format(*b) for b in laky)
    barva = m.vypocet("Lak", "const float3 p[{0}] = {{ {1} }};\nreturn U.x > 1.5 ? p[clamp((int)(N + 0.5), 0, {2})] : B;".format(len(laky), barvy, len(laky) - 1), 3,
                      U=uv, N=d["Lak"], B=bod)
    m.vystup(barva, "BASE_COLOR")
    m.vystup(m.vypocet("Drsnost", "return U.x > 1.5 ? U.x - 2.0 : U.x;", 1, U=uv), "ROUGHNESS")
    m.vystup(m.vypocet("Kovovost", "return U.y - 2.0 * floor((U.y + 0.02) / 2.0);", 1, U=uv), "METALLIC")
    m.vystup(m.vypocet("Svetla", "const int kod = (int)(floor((U.y + 0.02) / 2.0) + 0.5);\n"
                       "if (kod == 2) return B * (S > 0.5 ? lerp(2.4, 25.0, D) : lerp(0.05 + 0.55 * L, 0.6, D));     // zadní, brzdová\n"
                       "if (kod == 3) return B * lerp(0.3 + 3.2 * L, 2.0, D);                  // denní svícení, v noci tlumená světla\n"
                       "if (kod == 4 && (I * P.y > 0.0 || I > 1.5) && frac(T * 1.4) < 0.5) return B * lerp(2.0, 18.0, D);     // blinkr, po nárazu všechny\n"
                       "return float3(0, 0, 0);", 3, U=uv, B=bod, S=d["Brzda"], I=d["Blinkr"], P=misto, T=m.uzel("Time"), L=m.denni("Lampy"), D=m.denni("Den")), "EMISSIVE_COLOR")
    auto = m.hotovo(tangent_space_normal=False, used_with_nanite=True, max_world_position_offset_displacement=64.0)

    m = s.Material(CIL + "/Materialy", "M_JedouciSPZ")
    d = data_kusu(m, None, None, None, None, None, "SPZ")
    kde = m.vypocet("VyberSPZ", vyber_spz("floor(N + 0.5)"), 2, U=m.uzel("TextureCoordinate"), N=d["SPZ"])
    m.vystup((m.obrazek("Barva", s.nacti(s.HRA + "/Ulice/T_spz"), kde), "RGB"), "BASE_COLOR")
    m.vystup(m.uzel("Constant", r=0.4), "ROUGHNESS")
    return {"auto": auto, "spz": m.hotovo(used_with_nanite=True)}


def materialy_lidi():
    """Každý člověk má jinou barvu oblečení, vlasů i pleti, přitom všichni sdílejí stejné materiály."""
    nejvic, zdroj, vzory = max(len(v[0]) for v in LATKY.values()), s.HRA + "/Postava/Latky/", {}
    for jmeno, kuze in (("M_ChodecLatka", False), ("M_ChodecKuze", True)):
        m = s.Material(CIL + "/Materialy", jmeno)
        d = data_kusu(m, "Cislo0", "Cislo1", "Cislo2", "Cislo3")
        uv = m.krat(m.uzel("TextureCoordinate"), m.cislo("Opakovani", 1.0))
        odstin = m.obrazek("Odstin", s.nacti(zdroj + "T_Uplet_D"), uv, "Masks")
        normala = m.obrazek("Normala", s.nacti(zdroj + "T_Uplet_N"), uv, "Normal")
        barvy = {"B{}".format(i): m.barva("Barva{}".format(i)) for i in range(nejvic)}
        kod = ("const float n[4] = {{ N0, N1, N2, N3 }};\nconst float3 b[{0}] = {{ {1} }};\n"
               "return b[min((int)(frac(n[(int)(K + 0.5)] * M) * C), (int)(C - 0.5))];").format(nejvic, ", ".join(barvy))
        barva = m.vypocet("Barva", kod, 3, N0=d["Cislo0"], N1=d["Cislo1"], N2=d["Cislo2"], N3=d["Cislo3"], K=m.cislo("Klic", 0.0),
                          M=m.cislo("Nasobek", 1.0), C=m.cislo("Pocet", 1.0), **barvy)
        m.vystup(m.krat(m.krat(barva, (odstin, "R")), 2.0), "BASE_COLOR")
        m.vystup(m.cislo("Drsnost", 0.8), "ROUGHNESS")
        m.vystup(m.uzel("Constant", r=0.35), "SPECULAR")
        smes = m.uzel("LinearInterpolate")
        m.spoj(m.uzel("Constant3Vector", constant=unreal.LinearColor(0, 0, 1, 1)), smes, "A")
        m.spoj((normala, "RGB"), smes, "B")
        m.spoj(m.cislo("Hrbolatost", 1.0), smes, "Alpha")
        m.vystup(smes, "NORMAL")
        hodnoty = dict(used_with_skeletal_mesh=True)
        if kuze:
            hodnoty["shading_model"] = unreal.MaterialShadingModel.MSM_SUBSURFACE_PROFILE
        vzory[kuze] = m.hotovo(**hodnoty)
    return {jmeno: s.odstin(CIL + "/Materialy", "MI_" + jmeno, vzory[jmeno in ("Kuze", "Rty")],
                            dict(Klic=klic, Nasobek=nasobek, Pocet=len(barvy), Drsnost=drsnost, Opakovani=opakovani, Hrbolatost=hrbolatost),
                            {"Barva{}".format(i): b for i, b in enumerate(barvy)},
                            dict(Odstin=s.nacti(zdroj + "T_{}_D".format(obr)), Normala=s.nacti(zdroj + "T_{}_N".format(obr))))
            for jmeno, (barvy, klic, nasobek, drsnost, obr, opakovani, hrbolatost) in LATKY.items()}


def material_semaforu():
    """Které světlo svítí, řekne číslo z BP_Provoz: 1 červená, 2 červená s oranžovou, 3 zelená, 4 oranžová, 0 nic.
    Číslo skla je v souřadnicích obrázku jako dvojnásobek přičtený k drsnosti (ulice/semafory.py)."""
    m = s.Material(CIL + "/Materialy", "M_Semafor")
    stav, uv = data_kusu(m, "Stav")["Stav"], m.uzel("TextureCoordinate")
    bod = m.spoj(m.uzel("VertexColor"), m.uzel("Power", const_exponent=2.2), "Base")
    kod = ("const int sklo = (int)(U.x / 2.0), s = (int)(S + 0.5);\n"
           "const bool sviti = sklo == 1 && (s == 1 || s == 2) || sklo == 2 && (s == 2 || s == 4) || sklo == 3 && s == 3;\n")
    m.vystup(m.vypocet("Barva", kod + "return sklo == 0 ? B : B * (sviti ? 0.1 : 0.06) + 0.004;", 3, U=uv, S=stav, B=bod), "BASE_COLOR")
    m.vystup(m.vypocet("Zare", kod + "const float3 cista = B - min(B.x, min(B.y, B.z));\nreturn sviti ? cista / max(cista.x, max(cista.y, cista.z)) * lerp({1}, {0}, D) : float3(0, 0, 0);".format(*ZARE), 3, U=uv, S=stav, B=bod, D=m.denni("Den")), "EMISSIVE_COLOR")
    m.vystup(m.vypocet("Drsnost", "return U.x - 2.0 * floor(U.x / 2.0);", 1, U=uv), "ROUGHNESS")
    m.vystup(m.vypocet("Kovovost", "return U.y;", 1, U=uv), "METALLIC")
    m.vystup(m.uzel("Constant", r=0.4), "SPECULAR")
    return m.hotovo(two_sided=False)


# ---------------------------------------------------------------- modely a zvuky

def semafory(vzhled):
    """Modely semaforů a Blueprint, který jeden z nich postaví na ulici. Světla mu přepíná BP_Provoz podle čísla skupiny."""
    slozka, zdroj = CIL + "/Semafory", os.path.join(VYSTUP, "ulice", "semafory")
    for pripona in (".json", ".glb"):
        if not os.path.exists(zdroj + pripona):
            raise s.Chyba("Chybí soubor {}. Vyrobí ho ulice/semafory.py.".format(zdroj + pripona))
    with open(zdroj + ".json", encoding="utf-8") as f:
        popis = json.load(f)["modely"]
    uloha = s.nastav(unreal.AssetImportTask(), dict(filename=zdroj + ".glb", destination_path=slozka, automated=True, replace_existing=True, save=True, async_=False))
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([uloha])
    mam = {a.get_name(): a for a in (s.L.load_asset(c) for c in s.L.list_assets(slozka, recursive=True)) if isinstance(a, unreal.StaticMesh)}
    material, modely = material_semaforu(), {}
    for jmeno, p in popis.items():
        if jmeno not in mam:
            raise s.Chyba("V souboru semafory.glb chybí model {}.".format(jmeno))
        vzhled.obarvi(mam[jmeno], {"semafor": material})
        vzhled._jednoduche_kolize(mam[jmeno], p["kolize"])
        modely[jmeno] = s.bez_nanite(mam[jmeno])                 # sklíčka jsou tenká a sloupků je pár desítek
        s.zkontroluj_rozmery(modely[jmeno], [x * 100 for x in p["od"] + p["do"]], zapis)
    bp = s.blueprint(CIL, "BP_Semafor", unreal.StaticMeshActor)
    s.promenne(bp, Skupina="Integer", Poradi="Integer")
    for jmeno in ("Skupina", "Poradi"):
        unreal.BlueprintEditorLibrary.set_blueprint_variable_instance_editable(bp, jmeno, True)
    telo = unreal.get_default_object(bp.generated_class()).get_component_by_class(unreal.StaticMeshComponent)
    s.nastav(telo, dict(mobility=unreal.ComponentMobility.STATIC, static_mesh=modely["semafor_auta"]))
    kolize(telo, "BlockAll")
    s.T.compile_blueprint(bp)
    return s.uloz(bp), modely


def lide():
    materialy, kostra = materialy_lidi(), s.nacti(s.HRA + "/Postava/SKM_Hrac").get_editor_property("skeleton")
    modely = []
    for jmeno in LIDE:
        model = s.importuj_postavu(os.path.join(VYSTUP, "postava", "chodci", "SKM_{}.fbx".format(jmeno)), CIL + "/Lide", "SKM_" + jmeno, kostra)
        seznam = model.get_editor_property("materials")
        for i in range(len(seznam)):
            m = seznam[i]
            latka = str(m.get_editor_property("material_slot_name"))
            if latka not in materialy:
                raise s.Chyba("Chodec {} má neznámou látku {}.".format(jmeno, latka))
            m.set_editor_property("material_interface", materialy[latka])
            seznam[i] = m
        model.set_editor_property("materials", seznam)
        if not unreal.SkeletalMeshEditorSubsystem.regenerate_lod(model, 4, True):        # z dálky stačí zlomek podrobností
            zapis("Chodci {} se nepodařilo vyrobit zjednodušené modely do dálky.".format(jmeno), "log_warning")
        s.uloz(model)
        s.uloz(model.get_editor_property("physics_asset"))
        modely.append(model)
    s.uloz(kostra)
    zapis("Chodci: {} různých postav.".format(len(modely)))
    return modely


def zvuky():
    slozka = CIL + "/Zvuky"
    hotove = {j: s.importuj_zvuk(os.path.join(VYSTUP, "auta", "zvuky", j + ".wav"), slozka, j) for j in ("S_Projizdejici", "S_Klakson", "S_Naraz")}
    s.uloz(s.nastav(hotove["S_Projizdejici"], dict(looping=True, virtualization_mode=unreal.VirtualizationMode.SEEK_RESTART)))
    utlum = s.asset(slozka, "SA_Provoz", unreal.SoundAttenuation, unreal.SoundAttenuationFactory())
    n = utlum.get_editor_property("attenuation")
    s.nastav(n, dict(attenuation_shape=unreal.AttenuationShape.SPHERE, attenuation_shape_extents=unreal.Vector(300, 0, 0), falloff_distance=5000.0,
                     distance_algorithm=unreal.AttenuationDistanceModel.NATURAL_SOUND, d_b_attenuation_at_max=-60.0))
    utlum.set_editor_property("attenuation", n)
    hotove["utlum"] = s.uloz(utlum)
    nejvic = s.asset(slozka, "SC_Provoz", unreal.SoundConcurrency, unreal.SoundConcurrencyFactory())        # slyšet je jen osm nejbližších aut
    n = nejvic.get_editor_property("concurrency")
    s.nastav(n, dict(max_count=8, resolution_rule=unreal.MaxConcurrentResolutionRule.STOP_FARTHEST_THEN_OLDEST))
    nejvic.set_editor_property("concurrency", n)
    hotove["nejvic"] = s.uloz(nejvic)
    return hotove


# ---------------------------------------------------------------- Blueprinty psané textem

M = "KismetMathLibrary."


def kolize(dil, profil, ignoruj=(), jen=None, zapnuta=None):
    """`jen`: jediné, čemu má překážet; `ignoruj`: čemu překážet nemá."""
    dil.set_collision_profile_name(profil)
    if jen is not None:
        dil.set_collision_response_to_all_channels(unreal.CollisionResponseType.ECR_IGNORE)
        dil.set_collision_response_to_channel(jen, unreal.CollisionResponseType.ECR_BLOCK)
    for kanal in ignoruj:
        dil.set_collision_response_to_channel(kanal, unreal.CollisionResponseType.ECR_IGNORE)
    if zapnuta is not None:
        dil.set_collision_enabled(zapnuta)


def model_auta(jmeno):
    """Model, který importuj.py používá pro zaparkovaná auta."""
    return s.nacti(s.HRA + "/Ulice/FT_" + jmeno).get_editor_property("mesh")


def auto(materialy, zvuk):
    """Jedno auto v provozu. Jezdí po trase, jakou mu určí BP_Provoz, a teprve po nárazu ho převezme fyzika."""
    bp = s.blueprint(CIL, "BP_AutoProvoz", unreal.StaticMeshActor)
    telo = unreal.get_default_object(bp.generated_class()).get_component_by_class(unreal.StaticMeshComponent)
    prvni = model_auta(MODELY_AUT[0])
    sloty = [str(m.get_editor_property("material_slot_name")) for m in prvni.get_editor_property("static_materials")]
    s.nastav(telo, dict(mobility=unreal.ComponentMobility.MOVABLE, static_mesh=prvni, override_materials=[materialy[j] for j in sloty],
                        world_position_offset_disable_distance=12000))
    b = telo.get_editor_property("body_instance")
    s.nastav(b, dict(override_mass=True, mass_in_kg_override=HMOTNOST, com_nudge=unreal.Vector(12, 0, -18), angular_damping=0.6))
    telo.set_editor_property("body_instance", b)
    kolize(telo, "Vehicle", ignoruj=[unreal.CollisionChannel.ECC_CAMERA])
    s.cast(bp, unreal.AudioComponent, "Zvuk", telo.get_name(), sound=zvuk["S_Projizdejici"], attenuation_settings=zvuk["utlum"], concurrency_set={zvuk["nejvic"]},
           relative_location=unreal.Vector(0, 0, 50), auto_activate=False, volume_multiplier=0.0)
    s.cast(bp, unreal.SpotLightComponent, "Svetlo", telo.get_name(), relative_location=unreal.Vector(222, 0, 64), relative_rotation=unreal.Rotator(roll=0, pitch=-5, yaw=0),
           intensity_units=unreal.LightUnits.CANDELAS, light_color=unreal.Color(r=255, g=240, b=214), mobility=unreal.ComponentMobility.MOVABLE, visible=False, **SVETLO_AUTA)
    s.T.compile_blueprint(bp)
    return s.uloz(bp), sloty


def chodec(model):
    """Jeden člověk. Hýbe jím BP_Provoz, když ho srazí auto, spadne podle fyziky. Auto ho při tom odhodí jen jednou a dál už se
    s ním netlačí: jinak by ho pod podvozkem protlačilo skrz zem. Přehrávač pohybu se hledá až v Oblec, výměna postavy totiž založí nový."""
    bp = s.blueprint(CIL, "BP_Chodec", unreal.Actor)
    K = unreal.CollisionChannel
    valec = s.cast(bp, unreal.CapsuleComponent, "Valec", None, capsule_half_height=88.0, capsule_radius=26.0, relative_location=unreal.Vector(0, 0, 89))
    kolize(valec, "Pawn", jen=K.ECC_PAWN, zapnuta=unreal.CollisionEnabled.QUERY_ONLY)
    prehravani = unreal.SingleAnimationPlayData()
    s.nastav(prehravani, dict(anim_to_play=s.nacti(s.HRA + "/Postava/Pohyby/BS_Hrac"), saved_looping=True, saved_playing=True))
    telo = s.cast(bp, unreal.SkeletalMeshComponent, "Telo", None, skeletal_mesh_asset=model, animation_mode=unreal.AnimationMode.ANIMATION_SINGLE_NODE,
                  animation_data=prehravani, visibility_based_anim_tick_option=unreal.VisibilityBasedAnimTickOption.ONLY_TICK_POSE_WHEN_RENDERED,
                  enable_update_rate_optimizations=True)
    kolize(telo, "NoCollision")
    koren = [j for j in s.casti(bp) if "SceneRoot" in j][0]
    s.promenne(bp, Pohyb=unreal.AnimSingleNodeInstance, Lezi="Boolean", Krok="Float")
    s.funkce(bp, ["Oblec", "Jdi", "Spadni", "Zvedni"])
    hlavy = {"Oblec": "(params (Meritko :type Float) (Tempo :type Float))", "Jdi": "(params (Rychlost :type Float))",
             "Spadni": '(params (Kam :type "Vector Structure"))', "Zvedni": "(params)"}
    s.zapis_text(bp, "\n".join("(fn `{}` {})".format(*p) for p in hlavy.items()))
    s.zapis_text(bp, """
(fn `Oblec` %(Oblec)s
  (bind (n _ok) (cast `AnimSingleNodeInstance` (`SkeletalMeshComponent.GetAnimInstance` (`self.Telo`)) :!pure true))
  (set `self.Pohyb` n)
  (`PrimitiveComponent.SetCustomPrimitiveDataVector4` (`self.Telo`) 0
    (`%(M)sMakeVector4` (`%(M)sRandomFloat`) (`%(M)sRandomFloat`) (`%(M)sRandomFloat`) (`%(M)sRandomFloat`)))
  (`self.SetActorScale3D` self (`%(M)sMakeVector` (`local.Meritko`) (`local.Meritko`) (`local.Meritko`)))
  (set `self.Krok` -1.0)
  (if (`KismetSystemLibrary.IsValid` (`self.Pohyb`))
    (`AnimSingleNodeInstance.SetPlayRate` (`self.Pohyb`) (`local.Tempo`))
    (`SkeletalMeshComponent.SetPosition` (`self.Telo`) (`%(M)sRandomFloat`) false)))
(fn `Jdi` %(Jdi)s
  (if (> (`%(M)sAbs` (- (`local.Rychlost`) (`self.Krok`))) 1.0)
    (set `self.Krok` (`local.Rychlost`))
    (if (`KismetSystemLibrary.IsValid` (`self.Pohyb`))
      (`AnimSingleNodeInstance.SetBlendSpacePosition` (`self.Pohyb`) (`%(M)sMakeVector` (`local.Rychlost`) 0.0 0.0)))))
(fn `Spadni` %(Spadni)s
  (set `self.Lezi` true)
  (`PrimitiveComponent.SetCollisionEnabled` (`self.Valec`) "NoCollision")
  (`PrimitiveComponent.SetCollisionProfileName` (`self.Telo`) "Ragdoll" true)
  (`PrimitiveComponent.SetCollisionResponseToChannel` (`self.Telo`) "ECC_Vehicle" "ECR_Ignore")
  (`PrimitiveComponent.SetSimulatePhysics` (`self.Telo`) true)
  (`PrimitiveComponent.SetAllPhysicsLinearVelocity` (`self.Telo`) (`local.Kam`) false))
(fn `Zvedni` %(Zvedni)s
  (if (`self.Lezi`)
    (set `self.Lezi` false)
    (`PrimitiveComponent.SetSimulatePhysics` (`self.Telo`) false)
    (`PrimitiveComponent.SetCollisionProfileName` (`self.Telo`) "NoCollision" true)
    (`SceneComponent.K2_AttachToComponent` (`self.Telo`) (`self.%(koren)s`) "None" "SnapToTarget" "SnapToTarget" "SnapToTarget" false)
    (`PrimitiveComponent.SetCollisionEnabled` (`self.Valec`) "QueryOnly")))
""" % dict(hlavy, M=M, koren=koren))
    return s.uloz(bp)


def _cti(pole, i="i"):
    return "(`|GetArrayItem` (`self.{}`) {})".format(pole, i)


def _zapis(pole, hodnota, i="i"):
    return "(`KismetArrayLibrary.Array_Set` (`self.{}`) {} {} false)".format(pole, i, hodnota)


VIDI = """
(fn `vidi` (params (b :type "Vector Structure")) (returns (Vysledek :type Boolean))
  (bind kamera (`GameplayStatics.GetPlayerCameraManager` 0))
  (bind oko (`PlayerCameraManager.GetCameraLocation` kamera))
  (bind bod (+ (`local.b`) (0 0 110)))
  (if (< (`%(M)sDot_VectorVector` (`%(M)sGetForwardVector` (`PlayerCameraManager.GetCameraRotation` kamera)) (`%(M)sNormal` (- bod oko))) 0.45)
    (return false))
  (bind (_zasah plno) (`KismetSystemLibrary.LineTraceSingleForObjects` oko bod (`|MakeArray` "ObjectTypeQuery1" :!type "EObjectTypeQuery Enum") false))
  (return (not plno)))
"""

SPRAVCE = """
(event `self.ReceiveBeginPlay`
  (for k (range (`KismetArrayLibrary.Array_Length` (`self.Data`)))
    (bind kus (`|GetArrayItem` (`self.Data`) k))
    %(slozeni)s)
  (bind (a _nic) (cast `WheeledVehiclePawn` (`GameplayStatics.GetActorOfClass` "%(radbuza)s") :!pure true))
  (set `self.Vuz` a)
  (for i (range (`KismetArrayLibrary.Array_Length` (`self.AStav`)))
    (bind auto (`|SpawnActorFromClass` "%(auto)s" (`self.GetTransform`) "AlwaysSpawn"))
    (bind (x _je) (cast `%(auto_bp)s` auto :!pure true))
    (`StaticMeshComponent.SetStaticMesh` (`StaticMeshActor.StaticMeshComponent` x)
      (`|GetArrayItem` (`self.ModelyAut`) (mod i (`KismetArrayLibrary.Array_Length` (`self.ModelyAut`)))))
    (`KismetArrayLibrary.Array_Add` (`self.Auta`) x)
    (`self.zmenAuto` i 0))
  (for i (range (`KismetArrayLibrary.Array_Length` (`self.CStav`)))
    (bind clovek (`|SpawnActorFromClass` "%(chodec)s" (`self.GetTransform`) "AlwaysSpawn"))
    (bind (y _je2) (cast `%(chodec_bp)s` clovek :!pure true))
    (`SkeletalMeshComponent.SetSkeletalMeshAsset` (`%(chodec_bp)s.Telo` y)
      (`|GetArrayItem` (`self.ModelyLidi`) (mod i (`KismetArrayLibrary.Array_Length` (`self.ModelyLidi`)))))
    (`KismetArrayLibrary.Array_Add` (`self.Lide`) y)
    (`self.zmenCloveka` i 0))
  (for i (range (`KismetArrayLibrary.Array_Length` (`self.VStav`)))
    (bind vuz (`|SpawnActorFromClass` "%(tram)s" (`self.GetTransform`) "AlwaysSpawn"))
    (bind (t _je4) (cast `%(tram_bp)s` vuz :!pure true))
    (`Actor.SetActorHiddenInGame` t true)
    (`Actor.SetActorEnableCollision` t false)
    (`KismetArrayLibrary.Array_Add` (`self.Tramvaje`) t))
  (bind stoji (`GameplayStatics.GetAllActorsOfClass` "%(semafor)s"))
  (`KismetArrayLibrary.Array_Resize` (`self.Semafory`) (`KismetArrayLibrary.Array_Length` stoji))
  (for i (range (`KismetArrayLibrary.Array_Length` stoji))
    (bind (z _je3) (cast `%(semafor_bp)s` (`|GetArrayItem` stoji i) :!pure true))
    (`KismetArrayLibrary.Array_Set` (`self.Semafory`) (`%(semafor_bp)s.Poradi` z) z false)))

(event `self.ReceiveTick` (params (DeltaSeconds))
  (`self.prectiHrace`)
  (`self.krok` (`%(M)sFMin` DeltaSeconds 0.06))
  (`self.ukazAuta`)
  (`self.ukazLidi`)
  (`self.ukazSemafory`)
  (`self.ukazTramvaje`)
  (if (> (.z (`self.HracOdhod`)) 0.0)
    (bind (h _pesky) (cast `Character` (`GameplayStatics.GetPlayerPawn` 0) :!pure true))
    (if (`KismetSystemLibrary.IsValid` h)
      (`Character.LaunchCharacter` h (`self.HracOdhod`) true true))
    (set `self.HracOdhod` (0 0 0)))
  (if (>= (`self.Houka`) 0)
    (`GameplayStatics.PlaySoundAtLocation` "%(klakson)s" (+ (`|GetArrayItem` (`self.APos`) (`self.Houka`)) (0 0 60)) :`VolumeMultiplier` 0.8
      :`AttenuationSettings` "%(utlum)s")
    (set `self.Houka` -1)))

(fn `prectiHrace`
  (bind p (`GameplayStatics.GetPlayerPawn` 0))
  (if (`KismetSystemLibrary.IsValid` p)
    (bind (w ridi) (cast `WheeledVehiclePawn` p :!pure true))
    (set `self.HracVel` (`Actor.GetVelocity` p))
    (if ridi
      (set `self.Vuz` w)
      (set `self.HracRidi` true)
      (set `self.HracPos` (`Actor.K2_GetActorLocation` p))
     (else
      (set `self.HracRidi` (`KismetSystemLibrary.IsValid` (`Actor.GetAttachParentActor` p)))
      (set `self.HracPos` (- (`Actor.K2_GetActorLocation` p) (0 0 92))))))
  (if (`KismetSystemLibrary.IsValid` (`self.Vuz`))
    (set `self.VuzPos` (`Actor.K2_GetActorLocation` (`self.Vuz`)))
    (set `self.VuzSmer` (`Actor.GetActorForwardVector` (`self.Vuz`)))
    (set `self.VuzVel` (`Actor.GetVelocity` (`self.Vuz`)))
   (else (set `self.VuzPos` (0 0 -900000)))))

(fn `zmenAuto` (params (I :type Integer) (Stav :type Integer))
  (bind auto %(auto_i)s)
  (bind telo (`StaticMeshActor.StaticMeshComponent` auto))
  %(avidel)s
  (if (== (`local.Stav`) 2)
    (`PrimitiveComponent.SetSimulatePhysics` telo true)
    (`PrimitiveComponent.SetPhysicsLinearVelocity` :`self` telo :`NewVel` (`%(M)sMultiply_VectorFloat` (`%(M)sNormal` %(asmer_i)s) %(av_i)s))
    (`PrimitiveComponent.SetCustomPrimitiveDataFloat` telo 2 0.0)
    (`PrimitiveComponent.SetCustomPrimitiveDataFloat` telo 3 2.0)
    (`AudioComponent.Stop` (`%(auto_bp)s.Zvuk` auto))
    (`GameplayStatics.PlaySoundAtLocation` "%(naraz)s" %(apos_i)s :`VolumeMultiplier` (`%(M)sMapRangeClamped` (`%(M)sVSize` (- (`self.VuzVel`) (`%(M)sMultiply_VectorFloat` (`%(M)sNormal` %(asmer_i)s) %(av_i)s))) 150.0 1500.0 0.15 1.3)
      :`AttenuationSettings` "%(utlum)s")
   (else
    (`PrimitiveComponent.SetSimulatePhysics` telo false)
    (`Actor.SetActorHiddenInGame` auto (!= (`local.Stav`) 1))
    (`Actor.SetActorEnableCollision` auto (== (`local.Stav`) 1))
    (if (== (`local.Stav`) 1)
      (`PrimitiveComponent.SetCustomPrimitiveDataFloat` telo 4 (`%(M)sConv_IntToDouble` (`%(M)sRandomInteger` %(laku)d)))
      (`PrimitiveComponent.SetCustomPrimitiveDataFloat` telo 5 (`%(M)sConv_IntToDouble` (`%(M)sRandomInteger` %(spz)d)))
      (`AudioComponent.Play` (`%(auto_bp)s.Zvuk` auto) (`%(M)sRandomFloatInRange` 0.0 2.0))
     (else (`AudioComponent.Stop` (`%(auto_bp)s.Zvuk` auto)))))))

(fn `ukazAuta` (locals (stav :type Integer) (v :type Float))
  (for i (range (`KismetArrayLibrary.Array_Length` (`self.AStav`)))
    (set `local.stav` %(AStav)s)
    (if (!= (`local.stav`) %(AVidel)s)
      (`self.zmenAuto` i (`local.stav`)))
    (bind auto %(Auta)s)
    (if (== (`local.stav`) 2)
      %(apos_zpet)s
     (elif (and (== (`local.stav`) 1) (== %(AOdklad)s 0.0))
      (set `local.v` %(AV)s)
      (`Actor.K2_SetActorLocationAndRotation` auto %(APos)s (`%(M)sMakeRotFromX` %(ASmer)s) false false)
      (`PrimitiveComponent.SetCustomPrimitiveDataVector4` (`StaticMeshActor.StaticMeshComponent` auto) 0
        (`%(M)sMakeVector4` %(AKolo)s %(AVolant)s
          (`%(M)sSelectFloat` 1.0 0.0 (or (< (`local.v`) 5.0) (< %(AZrychleni)s -60.0)))
          (`%(M)sConv_IntToDouble` %(ABlinkr)s)))
      (if (and (== (mod (+ (`self.Snimek`) i) 4) 0) (< (`%(M)sVSizeXY` (- %(APos)s (`self.HracPos`))) 6500.0))
        (`AudioComponent.SetVolumeMultiplier` (`%(auto_bp)s.Zvuk` auto) (`%(M)sMapRangeClamped` (`local.v`) 0.0 1300.0 0.05 0.9))
        (`AudioComponent.SetPitchMultiplier` (`%(auto_bp)s.Zvuk` auto) (`%(M)sMapRangeClamped` (`local.v`) 0.0 1500.0 0.55 1.15)))))))

(fn `ukazSemafory`
  (if (`self.SZmena`)
    (set `self.SZmena` false)
    (for g (range (`KismetArrayLibrary.Array_Length` (`self.SStav`)))
      (if (!= %(SStav_g)s %(SVidel_g)s)
        %(svidel)s
        (for i (range %(SloupkyN_g)s)
          (`PrimitiveComponent.SetCustomPrimitiveDataFloat` (`StaticMeshActor.StaticMeshComponent` (`|GetArrayItem` (`self.Semafory`) (+ %(SloupkyOd_g)s i))) 0
            (`%(M)sConv_IntToDouble` %(SStav_g)s)))))))

(fn `zmenCloveka` (params (I :type Integer) (Stav :type Integer)) (locals (Meritko :type Float))
  (bind clovek %(lide_i)s)
  (if (== (`local.Stav`) 4)
    (`%(chodec_bp)s.Spadni` clovek (+ (`%(M)sMultiply_VectorFloat` (`self.VuzVel`) 1.1) (0 0 230)))
   (else
    (`%(chodec_bp)s.Zvedni` clovek)
    (`Actor.SetActorHiddenInGame` clovek (== (`local.Stav`) 0))
    (`Actor.SetActorEnableCollision` clovek (!= (`local.Stav`) 0))
    (if (and (!= (`local.Stav`) 0) (or (== %(cvidel_i)s 0) (== %(cvidel_i)s 4)))
      (set `local.Meritko` (`%(M)sRandomFloatInRange` 0.92 1.04))
      (`%(chodec_bp)s.Oblec` clovek (`local.Meritko`) (/ %(crychlost_i)s (* (`local.Meritko`) %(chuze)s))))))
  %(cvidel)s)

(fn `ukazLidi` (locals (stav :type Integer))
  (for i (range (`KismetArrayLibrary.Array_Length` (`self.CStav`)))
    (set `local.stav` %(CStav)s)
    (if (!= (`local.stav`) %(CVidel)s)
      (`self.zmenCloveka` i (`local.stav`)))
    (bind clovek %(Lide)s)
    (if (== (`local.stav`) 4)
      %(cpos_zpet)s
     (elif (and (> (`local.stav`) 0) (== %(COdklad)s 0.0))
      (`Actor.K2_SetActorLocationAndRotation` clovek %(CPos)s (`%(M)sMakeRotator` 0.0 0.0 %(CNatoceni)s) false false)
      (`%(chodec_bp)s.Jdi` clovek (/ (* %(CV)s %(chuze)s) (`%(M)sFMax` %(CRychlost)s 1.0)))))))
"""


def seznamy_na_kusy(dlouhe, typy):
    """Dlouhé seznamy uloží po kusech do DA_Provoz_*. Vrátí jejich Blueprint a kusy v pořadí, ve kterém na sebe navazují."""
    slozka, D = CIL + "/Data", unreal.BlueprintEditorLibrary
    bp = s.blueprint(CIL, "BP_ProvozData", unreal.PrimaryDataAsset)
    s.promenne(bp, **{j: preklad.druh_pinu(typy[j]) for j in dlouhe})
    for jmeno in dlouhe:
        D.set_blueprint_variable_instance_editable(bp, jmeno, True)
    D.compile_blueprint(bp)
    s.uloz(bp)
    mam = {str(v.get_editor_property("name")) for v in s.T.list_variables(bp, unreal.BlueprintVariableScope.MEMBER)}
    kusy, pocet = [], -(-max(len(h) for h in dlouhe.values()) // KUS_SEZNAMU)
    for i in range(pocet):
        kus = s.asset(slozka, "DA_Provoz_{:02d}".format(i + 1), bp.generated_class(), s.nastav(unreal.DataAssetFactory(), dict(data_asset_class=bp.generated_class())))
        for jmeno in mam:
            kus.set_editor_property(jmeno, dlouhe[jmeno][i * KUS_SEZNAMU:(i + 1) * KUS_SEZNAMU] if jmeno in dlouhe else [])
        kusy.append(s.uloz(kus))
    obsah = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_content_dir())
    velikosti = [os.path.getsize(obsah + k.get_path_name().split(".")[0].replace("/Game/", "") + ".uasset") for k in kusy]
    if sum(velikosti) < sum(len(h) * (24 if typy[j] == "Vector[]" else 4 if typy[j] == "int[]" else 1) for j, h in dlouhe.items()):
        raise s.Chyba("Trasy provozu se neuložily celé.")
    if max(velikosti) > NEJVETSI_SOUBOR:
        raise s.Chyba("Soubor s trasami má {:.0f} MB, zmenši KUS_SEZNAMU.".format(max(velikosti) / 1e6))
    for cesta in s.L.list_assets(slozka, recursive=False):          # kusy, které zbyly z větší mapy
        if cesta.split(".")[0].split("/")[-1] not in [k.get_name() for k in kusy]:
            s.L.delete_asset(cesta.split(".")[0])
    zapis("Trasy provozu: {} seznamů v {} souborech, největší má {:.0f} MB.".format(len(dlouhe), pocet, max(velikosti) / 1e6))
    return bp, kusy


def spravce(auto_bp, chodec_bp, semafor_bp, tram_bp, lidi, zvuk, laku, spz):
    """BP_Provoz: přeložená logika, data mapy a funkce, které výsledek ukážou."""
    with open(os.path.join(KOREN, "provoz", "logika.py"), encoding="utf-8") as f:
        zdrojak = f.read()
    try:
        program = preklad.Program(zdrojak, {"vidi": (["Vector"], "bool")})
        logika, hlavicky = program.zapis(), program.hlavicky()
    except preklad.ChybaPrekladu as chyba:
        raise s.Chyba(str(chyba))
    data = data_mapy()
    hodnoty = vychozi.hodnoty(program.promenne, data, AUT, LIDI)
    data_bp, kusy = seznamy_na_kusy({j: h for j, h in hodnoty.items() if program.promenne[j].endswith("[]") and len(h) > DLOUHY_SEZNAM}, program.promenne)
    dlouhe = [j for j, h in hodnoty.items() if program.promenne[j].endswith("[]") and len(h) > DLOUHY_SEZNAM]
    bp = s.blueprint(CIL, "BP_Provoz", unreal.Actor)
    cesta = lambda b: b.get_path_name().split(".")[0]
    druhy = {j: preklad.druh_pinu(d) for j, d in program.promenne.items()}
    ukazuje = dict(Auta="Array of {} Object Reference".format(cesta(auto_bp)), Lide="Array of {} Object Reference".format(cesta(chodec_bp)),
                 Semafory="Array of {} Object Reference".format(cesta(semafor_bp)), AVidel="Array of Integer", CVidel="Array of Integer", ModelyAut="Array of StaticMesh Object Reference",
                 ModelyLidi="Array of SkeletalMesh Object Reference", Data="Array of {} Object Reference".format(cesta(data_bp)),
                 Tramvaje="Array of {} Object Reference".format(cesta(tram_bp)), TStav="Array of Integer", SVidel="Array of Integer", SloupkyOd="Array of Integer", SloupkyN="Array of Integer", Vuz="WheeledVehiclePawn Object Reference")
    stejne = {j.lower() for j in druhy} & {j.lower() for j in ukazuje}         # Blueprint nerozlišuje velikost písmen
    if stejne:
        raise s.Chyba("Proměnná {} je v provoz/logika.py i ve správci provozu, jedna se musí přejmenovat.".format(", ".join(sorted(stejne))))
    druhy.update(ukazuje)
    s.promenne(bp, **druhy)
    vlastni = {"vidi": '(params (b :type "Vector Structure")) (returns (Vysledek :type Boolean))', "prectiHrace": "(params)", "ukazAuta": "(params)", "ukazLidi": "(params)",
               "ukazSemafory": "(params)", "ukazTramvaje": "(params)",
               "zmenAuto": "(params (I :type Integer) (Stav :type Integer))", "zmenCloveka": "(params (I :type Integer) (Stav :type Integer))"}
    chci = [*program.funkce, *vlastni]
    for g in s.T.list_graphs(bp):           # funkce, které už v logice nejsou
        if g.get_name() not in (*chci, "EventGraph", "UserConstructionScript"):
            unreal.BlueprintEditorLibrary.remove_function_graph(bp, g.get_name())
    s.funkce(bp, chci)
    s.zapis_text(bp, hlavicky + "\n" + "\n".join("(fn `{}` {})".format(*p) for p in vlastni.items()))

    doplnky = {p: _cti(p) for p in ("AStav", "AVidel", "Auta", "AOdklad", "AV", "APos", "ASmer", "AKolo", "AVolant", "AZrychleni", "ABlinkr",
                                    "CStav", "CVidel", "Lide", "Semafory", "COdklad", "CPos", "CNatoceni", "CV", "CRychlost")}
    I = "(`local.I`)"
    doplnky.update(M=M, chuze=CHUZE, laku=laku, spz=spz, auto_bp=cesta(auto_bp), chodec_bp=cesta(chodec_bp), semafor_bp=cesta(semafor_bp), semafor=semafor_bp.generated_class().get_path_name(), auto=auto_bp.generated_class().get_path_name(),
                   chodec=chodec_bp.generated_class().get_path_name(), radbuza=s.nacti(s.HRA + "/Auta/Radbuza/BP_Radbuza").generated_class().get_path_name(),
                   klakson=zvuk["S_Klakson"].get_path_name(), naraz=zvuk["S_Naraz"].get_path_name(), utlum=zvuk["utlum"].get_path_name(),
                   auto_i=_cti("Auta", I), asmer_i=_cti("ASmer", I), av_i=_cti("AV", I), apos_i=_cti("APos", I), lide_i=_cti("Lide", I), cvidel_i=_cti("CVidel", I),
                   crychlost_i=_cti("CRychlost", I), avidel=_zapis("AVidel", "(`local.Stav`)", I), cvidel=_zapis("CVidel", "(`local.Stav`)", I),
                   apos_zpet=_zapis("APos", "(`Actor.K2_GetActorLocation` auto)"),
                   slozeni="\n    ".join("(`KismetArrayLibrary.Array_Append` (`self.{0}`) (`{1}.{0}` kus))".format(j, cesta(data_bp)) for j in dlouhe),
                   svidel=_zapis("SVidel", _cti("SStav", "g"), "g"), **{p + "_g": _cti(p, "g") for p in ("SStav", "SVidel", "SloupkyOd", "SloupkyN")})
    doplnky.update(cpos_zpet=_zapis("CPos", "(`SceneComponent.GetSocketLocation` (`{}.Telo` clovek) \"panev\")".format(cesta(chodec_bp))))
    s.zapis_text(bp, logika + VIDI % doplnky)
    doplnky.update({p: _cti(p) for p in ("Tramvaje", "TStav", "VStav", "VPos", "VLinka", "VS", "VV", "VDvere", "VZrychl", "VStoji")},
                   zapis_stav=_zapis("TStav", "(`local.stav`)"), clanek=tramvaje.CLANEK, tram_bp=cesta(tram_bp), tram=tram_bp.generated_class().get_path_name(),
                   **{j: zvuk[a].get_path_name() for j, a in (("otevrit", "S_TramvajDvereOtevrit"), ("zavrit", "S_TramvajDvereZavrit"), ("zvonek", "S_TramvajZvonek"),
                                                              ("utlum_tramvaje", "SA_Tramvaj"), ("utlum_dveri", "SA_TramvajDvere"))})
    s.zapis_text(bp, tramvaje.UKAZ % doplnky)
    s.zapis_text(bp, SPRAVCE % doplnky)

    unreal.BlueprintEditorLibrary.compile_blueprint(bp)
    vychozi_ = unreal.get_default_object(bp.generated_class())
    vektor = lambda v: v if isinstance(v, unreal.Vector) else unreal.Vector(*v)
    for jmeno, h in hodnoty.items():
        typ = program.promenne[jmeno]
        vychozi_.set_editor_property(jmeno, [] if jmeno in dlouhe else [vektor(v) for v in h] if typ == "Vector[]" else vektor(h) if typ == "Vector" else h)
    skupin, sloupky = len(data["SCyklus"]), [x["skupina"] for x in _sloupky(data)]
    s.nastav(vychozi_, dict(AVidel=[0] * AUT, CVidel=[0] * LIDI, TStav=[0] * len(hodnoty["VStav"]), ModelyLidi=lidi, Data=kusy, SVidel=[0] * skupin,
                            SloupkyOd=[bisect.bisect_left(sloupky, g) for g in range(skupin)], SloupkyN=[sloupky.count(g) for g in range(skupin)],
                            ModelyAut=[model_auta(j) for j in MODELY_AUT]))
    zapis("Tramvaje: {} linek, {} vozů, {} zastávek.".format(len(data["KOd"]), len(hodnoty["VStav"]), len(data["ZastS"])))
    zapis("Správce provozu: {} funkcí, {} úseků silnic, {} přechodů, {} tras pro pěší, {} skupin světel.".format(
        len(chci), len(data["UOd"]), len(data["POd"]), len(data["TOd"]), len(data["SCyklus"])))
    return s.uloz(bp), data


def _sloupky(data):
    """Sloupky semaforů seřazené podle skupiny světel: BP_Provoz pak přepíná jen ty, kterých se změna týká."""
    return sorted(data["Semafory"], key=lambda x: x["skupina"])


def data_mapy():
    slozka = os.path.join(VYSTUP, s.MAPA.split("/")[-1])
    if not os.path.exists(os.path.join(slozka, "provoz.json")):
        raise s.Chyba("Ve složce {} chybí provoz.json. Vyrobí ho priprav_mapu.py.".format(slozka))
    return data_provozu.nacti(slozka, unreal.Vector)


# ---------------------------------------------------------------- mapa

def do_mapy(bp, data, semafor_bp, modely):
    herci = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    s.otevri_mapu()
    for h in herci.get_all_level_actors():
        if h.get_class().get_path_name().startswith(CIL + "/"):
            herci.destroy_actor(h)
    h = herci.spawn_actor_from_class(bp.generated_class(), unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))
    if not h:
        raise s.Chyba("Správce provozu se nepodařilo dát do mapy.")
    h.set_actor_label(JMENO_V_MAPE)
    h.set_folder_path("GrandTour/Provoz")
    for i, x in enumerate(_sloupky(data), 1):
        h = herci.spawn_actor_from_class(semafor_bp.generated_class(), unreal.Vector(*x["misto"]), unreal.Rotator(roll=0, pitch=0, yaw=x["smer"]))
        if not h:
            raise s.Chyba("Semafor {} se nepodařilo postavit.".format(i))
        h.static_mesh_component.set_static_mesh(modely[x["model"]])
        s.nastav(h, dict(Skupina=x["skupina"], Poradi=i - 1))
        h.set_actor_label("Semafor {}".format(i))
        h.set_folder_path("GrandTour/Provoz/Semafory")
    zapis("Semafory: {} sloupků se světly.".format(i))
    s.uloz_mapu()
    zapis("V ulicích bude {} aut a {} chodců.".format(AUT, LIDI))


def hlavni():
    if not s.T or not hasattr(unreal, "BlueprintDslToolset"):
        raise s.Chyba("V projektu není zapnutý plugin All Toolsets, bez něj nejde skládat Blueprinty.")
    import vzhled
    zvuk = zvuky()
    auto_bp, _ = auto(materialy_aut(vzhled.LAKY, vzhled.vyber_spz), zvuk)
    lidi = lide()
    semafor_bp, modely = semafory(vzhled)
    tram_bp, zvuk_tramvaje = tramvaje.vyrob(vzhled, kolize, zapis)
    zvuk.update(zvuk_tramvaje)
    bp, data = spravce(auto_bp, chodec(lidi[0]), semafor_bp, tram_bp, lidi, zvuk, len(vzhled.LAKY), vzhled.SPZ_V_OBRAZKU[0] * vzhled.SPZ_V_OBRAZKU[1])
    do_mapy(bp, data, semafor_bp, modely)


zapis.spust(hlavni, "Doprava, tramvaje, chodci a semafory jsou hotové.", "Dopravu, tramvaje, chodce a semafory se nepodařilo dokončit.")