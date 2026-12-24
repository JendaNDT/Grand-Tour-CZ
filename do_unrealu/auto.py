"""Postaví v Unreal Engine 5.9 auto Radbuza, se kterým se dá jezdit.

Spouští se uvnitř editoru stejně jako importuj.py. Potřebuje:
- v projektu zapnutý plugin ChaosVehiclesPlugin (jízda),
- modely ve vystup/auta/radbuza, které vyrobí auta/radbuza.py v Blenderu.
Základ jízdy (kostra, animace kol, ovládání, ukazatel rychlosti) si zkopíruje ze šablony aut, která je součástí enginu.
Skript se dá pouštět opakovaně. Auto v mapě jen postaví na začátek hráče, když tam ještě žádné není.
"""
import os
import shutil
import sys
import traceback

import unreal

try:
    _TADY = os.path.dirname(os.path.abspath(__file__))
except NameError:
    _TADY = os.path.dirname(os.path.abspath(sys.argv[0]))
MODELY = os.path.join(os.path.dirname(_TADY), "vystup", "auta", "radbuza")
ZNACKA_SPZ = os.path.join(os.path.dirname(_TADY), "auta", "znacka.png")
ZPRAVA = os.path.join(_TADY, "posledni_auto.txt")
CIL = "/Game/GrandTour/Auta/Radbuza"
SABLONA = "/Game/VehicleTemplate/Blueprints/"
SPORTAK = "/Game/Vehicles/SportsCar/"
MAPA = "/Game/GrandTour/Mapy/plzen_centrum"
JMENO_V_MAPE = "Radbuza"

# Skutečné rozměry a výkon obyčejného rodinného auta, ne sportovního ze šablony.
HMOTNOST = 1180.0
MOTOR = dict(max_torque=185.0, max_rpm=6500.0, engine_idle_rpm=850.0, engine_brake_effect=0.12, engine_rev_up_moi=4.0,
             engine_rev_down_rate=900.0)
PREVODY = dict(final_ratio=4.1, forward_gear_ratios=[3.45, 1.95, 1.36, 1.03, 0.85], reverse_gear_ratios=[3.25],
               change_up_rpm=5400.0, change_down_rpm=2100.0, gear_change_time=0.18, transmission_efficiency=0.92)
KOLA = dict(wheel_radius=31.0, wheel_width=19.5, wheel_mass=18.0, cornering_stiffness=900.0, suspension_max_raise=8.0,
            suspension_max_drop=9.0, suspension_damping_ratio=0.65, spring_rate=190.0, spring_preload=50.0,
            abs_enabled=True, traction_control_enabled=True)
KOLA_VPREDU = dict(KOLA, friction_force_multiplier=2.7, max_steer_angle=38.0, max_brake_torque=2300.0, max_hand_brake_torque=3000.0,
                   affected_by_engine=True, affected_by_steering=True, affected_by_handbrake=False)
KOLA_VZADU = dict(KOLA, friction_force_multiplier=2.9, max_steer_angle=0.0, max_brake_torque=1300.0, max_hand_brake_torque=3000.0,
                  affected_by_engine=False, affected_by_steering=False, affected_by_handbrake=True)
KAMERA = dict(dalka=610.0, vyska=110.0, sklon=-8.0)     # cm za středem auta, cm nad ním a stupně dolů

LAKY = {        # barva, kovovost, drsnost, průhledný lak
    "Lak": ((0.33, 0.012, 0.018), 0.35, 0.32, True),
    "Plast": ((0.012, 0.012, 0.013), 0.0, 0.62, False),
    "Sklo": ((0.010, 0.014, 0.016), 0.0, 0.06, False),
    "Chrom": ((0.62, 0.63, 0.65), 1.0, 0.18, False),
    "SvetloPredni": ((0.80, 0.83, 0.86), 0.15, 0.10, False),
    "SvetloZadni": ((0.42, 0.006, 0.008), 0.0, 0.14, False),
    "Blinkr": ((0.75, 0.22, 0.01), 0.0, 0.16, False),
    "Pneu": ((0.016, 0.016, 0.017), 0.0, 0.85, False),
    "Disk": ((0.42, 0.43, 0.45), 0.9, 0.32, False),
    "Brzda": ((0.10, 0.10, 0.10), 0.6, 0.55, False),
}

zprava = []
L = unreal.EditorAssetLibrary


def zapis(text, uroven="log"):
    zprava.append(text)
    getattr(unreal, uroven)("[Grand Tour auto] " + text)


class ChybaAuta(Exception):
    """Srozumitelná chyba, kterou ukážeme uživateli."""


def nastav(objekt, hodnoty):
    for k, v in hodnoty.items():
        objekt.set_editor_property(k, v)


def uloz(objekt):
    if not L.save_loaded_asset(objekt, only_if_is_dirty=False):
        raise ChybaAuta("Nepodařilo se uložit " + objekt.get_path_name())


def nacti(cesta):
    objekt = L.load_asset(cesta)
    if not objekt:
        raise ChybaAuta("V projektu chybí " + cesta)
    return objekt


def znovu(zdroj, jmeno):
    """Čerstvá kopie assetu ze šablony. Když už kopie existuje, upraví se ta stávající, aby na ni mapa neztratila odkaz."""
    cesta = CIL + "/" + jmeno
    return L.load_asset(cesta) if L.does_asset_exist(cesta) else L.duplicate_asset(zdroj, cesta)


# ---------------------------------------------------------------- šablona a modely

def zkopiruj_sablonu():
    engine = os.path.join(unreal.Paths.convert_relative_path_to_full(unreal.Paths.engine_dir()), "..", "Templates")
    obsah = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_content_dir())
    vozidla = os.path.join(engine, "TemplateResources", "Standard", "Vehicles", "Content")
    cesty = [(os.path.join(engine, "TP_VehicleAdvBP", "Content", "VehicleTemplate", s), os.path.join(obsah, "VehicleTemplate", s))
             for s in ("Blueprints", "Input", "UI")]
    cesty.append((os.path.join(vozidla, "SportsCar"), os.path.join(obsah, "Vehicles", "SportsCar")))
    nove = 0
    for odkud, kam in cesty:
        if not os.path.isdir(odkud):
            raise ChybaAuta("V enginu chybí šablona aut: {}. V Epic Games Launcheru u verze 5.9 zapni v Options položku "
                            "Templates and Feature Packs.".format(odkud))
        for slozka, podslozky, soubory in os.walk(odkud):
            podslozky[:] = [x for x in podslozky if x not in ("OffroadCar", "Tools")]       # terénní auto nepoužíváme
            for s in soubory:
                if s.lower().endswith(".uasset"):
                    cil = os.path.join(kam, os.path.relpath(slozka, odkud), s)
                    if not os.path.exists(cil):
                        os.makedirs(os.path.dirname(cil), exist_ok=True)
                        shutil.copyfile(os.path.join(slozka, s), cil)
                        nove += 1
    if nove:
        unreal.AssetRegistryHelpers.get_asset_registry().scan_paths_synchronous(["/Game/VehicleTemplate", "/Game/Vehicles"], True)
        zapis("Ze šablony aut v enginu jsem zkopíroval {} souborů.".format(nove))


def importuj(jmeno, kostra=None):
    cesta = os.path.join(MODELY, jmeno + ".fbx")
    if not os.path.exists(cesta):
        raise ChybaAuta("Chybí soubor {}. Vyrobí ho auta/radbuza.py v Blenderu.".format(cesta))
    volby = unreal.FbxImportUI()
    nastav(volby, dict(import_mesh=True, import_materials=False, import_textures=False, import_animations=False,
                       import_as_skeletal=kostra is not None, automated_import_should_detect_type=False,
                       mesh_type_to_import=unreal.FBXImportType.FBXIT_SKELETAL_MESH if kostra else unreal.FBXImportType.FBXIT_STATIC_MESH))
    if kostra:
        nastav(volby, dict(skeleton=kostra, create_physics_asset=False))
    else:
        volby.static_mesh_import_data.set_editor_property("combine_meshes", True)
        volby.static_mesh_import_data.set_editor_property("auto_generate_collision", False)
    uloha = unreal.AssetImportTask()
    nastav(uloha, dict(filename=cesta, destination_path=CIL, destination_name=jmeno, automated=True, replace_existing=True,
                       save=True, async_=False, options=volby))
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([uloha])
    model = L.load_asset(CIL + "/" + jmeno)
    if not isinstance(model, unreal.SkeletalMesh if kostra else unreal.StaticMesh):
        raise ChybaAuta("Ze souboru {}.fbx nevznikl model.".format(jmeno))
    return model


def zkontroluj_rozmery(model, ocekavane):
    k = model.get_bounding_box()
    mam = [k.min.x, k.min.y, k.min.z, k.max.x, k.max.y, k.max.z]
    if max(abs(a - b) for a, b in zip(mam, ocekavane)) > 2.0:
        raise ChybaAuta("{} má jiné rozměry nebo otočení, než má mít: {} místo {} cm.".format(
            model.get_name(), [round(m, 1) for m in mam], ocekavane))
    zapis("{}: rozměry sedí ({} x {} x {} cm).".format(model.get_name(), *[round(mam[i + 3] - mam[i]) for i in range(3)]))


# ---------------------------------------------------------------- materiály

def zakladni_material(jmeno, pruhledny_lak=False, obrazek=None):
    cesta = CIL + "/Materialy/" + jmeno
    if L.does_asset_exist(cesta):
        return L.load_asset(cesta)
    m = unreal.AssetToolsHelpers.get_asset_tools().create_asset(jmeno, CIL + "/Materialy", unreal.Material, unreal.MaterialFactoryNew())
    E, V = unreal.MaterialEditingLibrary, unreal.MaterialProperty

    def cislo(nazev, hodnota, y, vlastnost):
        u = E.create_material_expression(m, unreal.MaterialExpressionScalarParameter, -500, y)
        nastav(u, dict(parameter_name=nazev, default_value=hodnota))
        if vlastnost:
            E.connect_material_property(u, "", vlastnost)
        return u
    if obrazek:
        barva = E.create_material_expression(m, unreal.MaterialExpressionTextureSample, -500, -300)
        barva.set_editor_property("texture", obrazek)
    else:
        barva = E.create_material_expression(m, unreal.MaterialExpressionVectorParameter, -500, -300)
        nastav(barva, dict(parameter_name="Barva", default_value=unreal.LinearColor(0.5, 0.5, 0.5, 1)))
    E.connect_material_property(barva, "RGB" if obrazek else "", V.MP_BASE_COLOR)
    cislo("Kovovost", 0.0, 0, V.MP_METALLIC)
    cislo("Drsnost", 0.5, 100, V.MP_ROUGHNESS)
    # Jméno parametru používá šablona pro brzdová světla.
    svit = cislo("BrakeLightPower", 0.0, 250, None)
    krat = E.create_material_expression(m, unreal.MaterialExpressionMultiply, -250, 250)
    E.connect_material_expressions(barva, "RGB" if obrazek else "", krat, "A")
    E.connect_material_expressions(svit, "", krat, "B")
    E.connect_material_property(krat, "", V.MP_EMISSIVE_COLOR)
    if pruhledny_lak:
        m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_CLEAR_COAT)
        cislo("Lesk", 1.0, 400, V.MP_CUSTOM_DATA0)
        cislo("DrsnostLesku", 0.06, 500, V.MP_CUSTOM_DATA1)
    m.set_editor_property("used_with_nanite", True)
    E.recompile_material(m)
    uloz(m)
    return m


def materialy():
    E, hotove = unreal.MaterialEditingLibrary, {}
    obycejny, lak = zakladni_material("M_Auto"), zakladni_material("M_AutoLak", True)
    nastroje = unreal.AssetToolsHelpers.get_asset_tools()
    for jmeno, (barva, kov, drsnost, lesk) in LAKY.items():
        cesta = "{}/Materialy/MI_{}".format(CIL, jmeno)
        mi = L.load_asset(cesta) if L.does_asset_exist(cesta) else nastroje.create_asset(
            "MI_" + jmeno, CIL + "/Materialy", unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        E.set_material_instance_parent(mi, lak if lesk else obycejny)
        E.set_material_instance_vector_parameter_value(mi, "Barva", unreal.LinearColor(*barva, 1))
        E.set_material_instance_scalar_parameter_value(mi, "Kovovost", kov)
        E.set_material_instance_scalar_parameter_value(mi, "Drsnost", drsnost)
        E.update_material_instance(mi)
        uloz(mi)
        hotove[jmeno] = mi
    uloha = unreal.AssetImportTask()
    nastav(uloha, dict(filename=ZNACKA_SPZ, destination_path=CIL + "/Materialy", destination_name="T_Znacka", automated=True,
                       replace_existing=True, save=True, async_=False))
    nastroje.import_asset_tasks([uloha])
    hotove["Znacka"] = zakladni_material("M_AutoZnacka", obrazek=nacti(CIL + "/Materialy/T_Znacka"))
    return hotove


def obarvi(model, laky):
    seznam = model.get_editor_property("static_materials")
    for i, s in enumerate(seznam):
        jmeno = str(s.get_editor_property("material_slot_name"))
        if jmeno not in laky:
            raise ChybaAuta("Model {} má neznámý materiál {}.".format(model.get_name(), jmeno))
        model.set_material(i, laky[jmeno])
    uloz(model)
    return [str(s.get_editor_property("material_slot_name")) for s in seznam]


# ---------------------------------------------------------------- fyzika

def kvadr(jmeno, x, y, z):
    s, r = [(a + b) / 2 for a, b in (x, y, z)], [b - a for a, b in (x, y, z)]
    return '(Center=(X={},Y={},Z={}),X={},Y={},Z={},Name="{}")'.format(*s, *r, jmeno)


def kolizni_tvar(kostra_modelu):
    pa = znovu(SPORTAK + "PA_SportsCar", "PA_Radbuza")
    telo = "(BoxElems=({}))".format(",".join([
        kvadr("spodek", (-165, 165), (-74, 74), (20, 34)),
        kvadr("karoserie", (-213, 209), (-82, 82), (34, 84)),
        kvadr("kabina", (-135, 45), (-62, 62), (84, 141))]))
    hotovo = 0
    for i in range(60):
        b = unreal.load_object(None, "{}.{}:SkeletalBodySetup_{}".format(pa.get_path_name().split(".")[0], pa.get_name(), i))
        if not b:
            continue
        g = unreal.KAggregateGeom()
        g.import_text(telo if str(b.get_editor_property("bone_name")) == "Root" else "(SphereElems=((Radius=31.0)))")
        b.set_editor_property("agg_geom", g)
        hotovo += 1
    if hotovo != 5:
        raise ChybaAuta("Kolizní tvar má mít 5 částí, našel jsem {}.".format(hotovo))
    kostra_modelu.set_editor_property("physics_asset", pa)
    uloz(pa)
    uloz(kostra_modelu)


def kola():
    vysledek = []
    for zdroj, jmeno, hodnoty in (("SportsCar_WheelsFront", "BP_Kolo_Predni", KOLA_VPREDU), ("SportsCar_WheelsRear", "BP_Kolo_Zadni", KOLA_VZADU)):
        bp = znovu(SABLONA + "SportsCar/" + zdroj, jmeno)
        nastav(unreal.get_default_object(bp.generated_class()), hodnoty)
        uloz(bp)
        vysledek.append(bp.generated_class())
    return vysledek


# ---------------------------------------------------------------- nastupování

class Graf:
    """Skládá logiku v Blueprintu: uzel = odkaz na funkci, spoje podle jmen vývodů."""

    def __init__(self, bp, jmeno="EventGraph"):
        self.T = unreal.BlueprintToolset
        self.graf, self.poradi = self.T.get_graph(bp, jmeno), 0

    def uzel(self, odkaz, /, **vstupy):
        self.poradi += 1
        n = self.T.create_node(self.graf, odkaz, unreal.IntPoint(self.poradi * 40, self.poradi * 30))
        if not n:
            raise ChybaAuta("Nejde vytvořit uzel " + odkaz)
        self.napoj(n, **vstupy)
        return n

    def napoj(self, n, /, **vstupy):
        for jmeno, hodnota in vstupy.items():
            if isinstance(hodnota, tuple):
                self.T.connect_pins(self.vyvod(hodnota[0], hodnota[1], False), self.vyvod(n, jmeno, True))
            elif isinstance(hodnota, unreal.EdGraphNode):
                self.T.connect_pins(self.vyvod(hodnota, None, False), self.vyvod(n, jmeno, True))
            else:
                self.T.set_pin_value(self.vyvod(n, jmeno, True), str(hodnota))

    def vyvod(self, n, jmeno, vstup):
        info = self.T.get_node_infos([n])[0]
        vyvody = info.get_editor_property("input_pins" if vstup else "output_pins")
        jmena = [str(v.get_editor_property("name")) for v in vyvody]
        if jmeno is None:       # jediný datový výstup
            i = [k for k, v in enumerate(vyvody) if str(v.get_editor_property("type_id")) != "Exec"][0]
        elif jmeno in jmena:
            i = jmena.index(jmeno)
        else:
            raise ChybaAuta("Uzel {} nemá vývod {}, má {}.".format(info.get_editor_property("reference"), jmeno, jmena))
        return vyvody[i].get_editor_property("pin_id")

    def rada(self, zacatek, *uzly):
        """Zapojí uzly za sebe tak, jak se mají vykonat."""
        n, v = zacatek if isinstance(zacatek, tuple) else (zacatek, "then")
        for dalsi in uzly:
            self.T.connect_pins(self.vyvod(n, v, False), self.vyvod(dalsi, "execute", True))
            n, v = dalsi, "then"
        return n


def nastupovani():
    """Součást auta, která hlídá klávesu E: u auta nastoupí, za volantem vystoupí."""
    T, cesta = unreal.BlueprintToolset, "/Game/GrandTour/Auta/AC_Nastupovani"
    if L.does_asset_exist(cesta):
        bp = L.load_asset(cesta)
        for n in T.find_nodes(T.get_graph(bp, "EventGraph")):
            T.delete_node(n)
    else:
        bp = T.create("/Game/GrandTour/Auta", "AC_Nastupovani", unreal.ActorComponent)
        ukazatele = unreal.load_class(None, "/Game/VehicleTemplate/UI/UI_Vehicle.UI_Vehicle_C")
        T.add_object_variable(bp, "Ridic", unreal.Character)
        T.add_object_variable(bp, "Ukazatele", ukazatele)
        T.compile_blueprint(bp)
    g = Graf(bp)
    u = g.uzel

    def auto():
        return u("cast WheeledVehiclePawn", Object=u("self.GetOwner"))

    # Po spuštění hry auto stojí zabržděné.
    start = T.add_event(bp, "ReceiveBeginPlay", unreal.IntPoint(0, -600))
    a0 = auto()
    pohyb0 = u("WheeledVehiclePawn.VehicleMovementComponent", self=(a0, "AsWheeled Vehicle Pawn"))
    g.rada(start, a0, u("ChaosVehicleMovementComponent.SetParked", self=pohyb0, bParked="true"))

    tik = T.add_event(bp, "ReceiveTick", unreal.IntPoint(0, 0))
    a = auto()
    vuz = (a, "AsWheeled Vehicle Pawn")
    pohyb = u("WheeledVehiclePawn.VehicleMovementComponent", self=vuz)
    hrac = u("GameplayStatics.GetPlayerController", PlayerIndex="0")
    stisk = u("KismetMathLibrary.BooleanOR",
              A=u("PlayerController.WasInputKeyJustPressed", self=hrac, Key="E"),
              B=u("PlayerController.WasInputKeyJustPressed", self=hrac, Key="Gamepad_FaceButton_Top"))
    ridi = u("|IfThenElse", Condition=u("Pawn.IsPlayerControlled", self=vuz))
    g.rada(tik, a, ridi)

    # --- za volantem: ukazatel rychlosti a vystupování
    rychlost = u("ChaosVehicleMovementComponent.GetForwardSpeed", self=pohyb)
    ukaz = u("self.Ukazatele")
    ma_ukaz = u("|IfThenElse", Condition=u("KismetSystemLibrary.IsValid", Object=ukaz))
    chce_ven = u("|IfThenElse", Condition=u("KismetMathLibrary.BooleanAND", A=stisk, B=u(
        "KismetMathLibrary.InRange_FloatFloat", Value=rychlost, Min="-400.0", Max="400.0")))
    g.rada((ridi, "then"), ma_ukaz,
           u("/Game/VehicleTemplate/UI/UI_Vehicle.UpdateSpeed", self=ukaz, NewSpeed=rychlost),
           u("/Game/VehicleTemplate/UI/UI_Vehicle.UpdateGear", self=ukaz, NewGear=u("ChaosVehicleMovementComponent.GetCurrentGear", self=pohyb)),
           chce_ven)
    T.connect_pins(g.vyvod(ma_ukaz, "else", False), g.vyvod(chce_ven, "execute", True))

    ridic = u("self.Ridic")
    kde = u("Actor.GetTransform", self=vuz)
    smer = u("KismetMathLibrary.MakeRotator", Yaw=(u("KismetMathLibrary.BreakRotator", InRot=u("Actor.K2_GetActorRotation", self=vuz)), "Yaw"))

    def postav(misto):      # místo vedle auta, relativně k němu v cm
        return u("Actor.K2_TeleportTo", self=ridic, DestRotation=smer,
                 DestLocation=u("KismetMathLibrary.TransformLocation", T=kde, Location=misto))
    vlevo, vpravo, nahoru = postav("0,-165,105"), postav("0,165,105"), postav("0,0,260")
    vlevo_ok = u("|IfThenElse", Condition=(vlevo, "ReturnValue"))
    vpravo_ok = u("|IfThenElse", Condition=(vpravo, "ReturnValue"))
    ukaz_ridice = u("Actor.SetActorHiddenInGame", self=ridic, bNewHidden="false")
    g.rada((chce_ven, "then"), u("Actor.K2_DetachFromActor", self=ridic, LocationRule="KeepWorld", RotationRule="KeepWorld", ScaleRule="KeepWorld"),
           u("Actor.SetActorEnableCollision", self=ridic, bNewActorEnableCollision="true"), vlevo, vlevo_ok, ukaz_ridice)
    g.rada((vlevo_ok, "else"), vpravo, vpravo_ok)
    T.connect_pins(g.vyvod(vpravo_ok, "then", False), g.vyvod(ukaz_ridice, "execute", True))
    g.rada((vpravo_ok, "else"), nahoru)
    T.connect_pins(g.vyvod(nahoru, "then", False), g.vyvod(ukaz_ridice, "execute", True))
    vstupy = u("pcsubsystem EnhancedInputLocalPlayerSubsystem", PlayerController=hrac)
    ovladani = ["/Game/VehicleTemplate/Input/IMC_Vehicle_Default.IMC_Vehicle_Default",
                "/Game/VehicleTemplate/Input/IMC_Vehicle_MouseLook.IMC_Vehicle_MouseLook"]
    konec = g.rada(ukaz_ridice,
                   *[u("EnhancedInputSubsystemInterface.RemoveMappingContext", self=vstupy, MappingContext=c) for c in ovladani],
                   u("ChaosVehicleMovementComponent.SetParked", self=pohyb, bParked="true"),
                   u("Controller.Possess", self=hrac, InPawn=ridic),
                   u("Controller.SetControlRotation", self=hrac, NewRotation=smer))
    je_ukaz = u("|IfThenElse", Condition=u("KismetSystemLibrary.IsValid", Object=ukaz))
    g.rada(konec, je_ukaz, u("Widget.RemoveFromParent", self=ukaz))

    # --- pěšky: nápověda a nastupování
    postava = u("cast Character", Object=u("Controller.K2_GetPawn", self=hrac))
    clovek = (postava, "AsCharacter")
    blizko = u("|IfThenElse", Condition=u("KismetMathLibrary.InRange_FloatFloat",
                                          Value=u("Actor.GetDistanceTo", self=clovek, OtherActor=vuz), Min="0.0", Max="330.0"))
    napoveda = u("KismetSystemLibrary.PrintString", InString="E: nastoupit / vystoupit", bPrintToScreen="true", bPrintToLog="false",
                 Duration="0.1", Key="nastup")
    chce_dovnitr = u("|IfThenElse", Condition=stisk)
    g.rada((ridi, "else"), postava, blizko, napoveda, chce_dovnitr,
           u("set self.Ridic", Ridic=clovek),
           u("Actor.SetActorHiddenInGame", self=clovek, bNewHidden="true"),
           u("Actor.SetActorEnableCollision", self=clovek, bNewActorEnableCollision="false"),
           u("Actor.K2_AttachToActor", self=clovek, ParentActor=vuz, LocationRule="KeepWorld", RotationRule="KeepWorld",
             ScaleRule="KeepWorld", bWeldSimulatedBodies="false"))
    pripoutan = T.find_nodes(g.graf, "", unreal.K2Node_CallFunction)[-1]
    tabule = u("|CreateWidget", Class="/Game/VehicleTemplate/UI/UI_Vehicle.UI_Vehicle_C", OwningPlayer=hrac)
    g.rada(pripoutan,
           u("ChaosVehicleMovementComponent.SetParked", self=pohyb, bParked="false"),
           u("Controller.Possess", self=hrac, InPawn=vuz),
           *[u("EnhancedInputSubsystemInterface.AddMappingContext", self=vstupy, MappingContext=c, Priority="1") for c in ovladani],
           tabule,
           u("set self.Ukazatele", Ukazatele=(tabule, "ReturnValue")),
           u("UserWidget.AddToViewport", self=u("self.Ukazatele")))
    T.arrange_graph_layered(g.graf, None)
    chyby = [str(c) for c in T.compile_blueprint(bp)]
    if chyby:
        zapis("Nastupování: " + "; ".join(chyby), "log_warning")
    unreal.get_default_object(bp.generated_class())
    uloz(bp)
    return bp


# ---------------------------------------------------------------- auto

def casti(bp):
    """Součásti Blueprintu podle jména, včetně zděděných."""
    s, F = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem), unreal.SubobjectDataBlueprintFunctionLibrary
    vysledek = {}
    for h in s.k2_gather_subobject_data_for_blueprint(bp):
        o = F.get_associated_object(s.k2_find_subobject_data_from_handle(h))
        if o:
            vysledek[o.get_name().replace("_GEN_VARIABLE", "")] = (o, h)
    return vysledek


def natoceni_kosti(model):
    """Jak jsou v kostře natočené kosti kol. Zjistí se na dočasném objektu, který se do mapy neuloží."""
    herci = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    pomocny = herci.spawn_actor_from_class(unreal.SkeletalMeshActor, unreal.Vector(0, 0, 0), transient=True)
    k = pomocny.get_editor_property("skeletal_mesh_component")
    k.set_skeletal_mesh_asset(model)
    vysledek = {}
    for konec in ("FL", "FR", "BL", "BR"):
        t = k.get_socket_transform("Phys_Wheel_" + konec, unreal.RelativeTransformSpace.RTS_COMPONENT)
        x, y = 130.0 * (1 if konec[0] == "F" else -1), 73.5 * (1 if konec[1] == "R" else -1)
        if (t.translation - unreal.Vector(x, y, 31.0)).length() > 0.5:
            raise ChybaAuta("Kost kola {} je jinde, než má být: {}".format(konec, t.translation.to_tuple()))
        vysledek[konec] = t.rotation.rotator()
    herci.destroy_actor(pomocny)
    zapis("Kostra: všechna čtyři kola jsou na svém místě.")
    return vysledek


def postav_auto(modely, predni, zadni, soucast):
    bp = znovu(SABLONA + "SportsCar/BP_VehicleAdvSportsCar", "BP_Radbuza")
    T, dily = unreal.BlueprintToolset, casti(bp)
    vzhled = {"Chasis_Main": "SM_Radbuza", "Chasis_Glass": "SM_Radbuza_Svetla"}
    vzhled.update({k + "_Wheel_0": "SM_Radbuza_Kolo" for k in ("FL", "FR", "BL", "BR")})
    for jmeno, model in vzhled.items():
        dil = dily[jmeno][0]
        dil.set_editor_property("static_mesh", modely[model])
        dil.set_editor_property("override_materials", [])
        dil.set_collision_profile_name("NoCollision")       # naráží jen kolizní tvar, ne každý šroubek
    # Kolo má vnější stranu vpravo, na levé straně auta se proto otočí o půl kruhu.
    for konec, otoceni in natoceni_kosti(modely["SKM_Radbuza"]).items():
        cil = unreal.Rotator(roll=0, pitch=0, yaw=180.0 if konec.endswith("L") else 0.0)
        relativni = unreal.MathLibrary.compose_rotators(cil, unreal.MathLibrary.negate_rotator(otoceni))
        nastav(dily[konec + "_Wheel_0"][0], dict(relative_rotation=relativni, relative_scale3d=unreal.Vector(1, 1, 1)))
    for jmeno, y in (("Headlight_L", -58.0), ("Headlight_R", 58.0)):
        nastav(dily[jmeno][0], dict(relative_location=unreal.Vector(212.0, y, 64.0), relative_rotation=unreal.Rotator(roll=0, pitch=-4.0, yaw=0),
                                    visible=False))

    vychozi = unreal.get_default_object(bp.generated_class())
    mesh = vychozi.get_component_by_class(unreal.SkeletalMeshComponent)
    mesh.set_editor_property("skeletal_mesh_asset", modely["SKM_Radbuza"])
    pohyb = vychozi.get_component_by_class(unreal.ChaosWheeledVehicleMovementComponent)
    for jmeno, hodnoty in (("engine_setup", MOTOR), ("transmission_setup", PREVODY),
                           ("differential_setup", dict(differential_type=unreal.VehicleDifferential.FRONT_WHEEL_DRIVE))):
        s = pohyb.get_editor_property(jmeno)
        nastav(s, hodnoty)
        pohyb.set_editor_property(jmeno, s)
    sestava = pohyb.get_editor_property("wheel_setups")
    for i in range(len(sestava)):       # prvky pole jsou kopie, musí se vrátit zpátky
        w = sestava[i]
        w.set_editor_property("wheel_class", predni if "_F" in str(w.get_editor_property("bone_name")) else zadni)
        sestava[i] = w
    nastav(pohyb, dict(wheel_setups=sestava, mass=HMOTNOST, chassis_width=170.0, chassis_height=140.0, drag_coefficient=0.33,
                       downforce_coefficient=0.1, enable_center_of_mass_override=True, center_of_mass_override=unreal.Vector(12.0, 0.0, 45.0)))

    # Brzdová světla: šablona je mění na kostře, tady patří na model světel.
    g = T.get_graph(bp, "UserConstructionScript")
    pomoc = Graf(bp, "UserConstructionScript")
    for n in T.find_nodes(g):
        odkaz = str(T.get_node_infos([n])[0].get_editor_property("reference"))
        if odkaz.endswith("CreateDynamicMaterialInstance"):
            zdroj = pomoc.uzel("self.Chasis_Glass")
            for stary in T.find_nodes(g):
                if str(T.get_node_infos([stary])[0].get_editor_property("reference")) in ("self.Mesh", "self.Chasis_Glass") and stary != zdroj:
                    T.delete_node(stary)
            pomoc.napoj(n, self=zdroj, ElementIndex=modely["svetla_zadni"])
    # Kamera za autem: díl patří předkovi ze šablony, proto se nastavuje až při stavbě auta.
    def odkaz_uzlu(n):
        return str(T.get_node_infos([n])[0].get_editor_property("reference"))
    for n in T.find_nodes(g):
        if odkaz_uzlu(n) in ("self.BackSpringArm", "self.BackCamera", "set SpringArmComponent.TargetArmLength",
                             "set SpringArmComponent.SocketOffset", "SceneComponent.K2_SetRelativeRotation"):
            T.delete_node(n)
    posledni = next(n for n in T.find_nodes(g) if odkaz_uzlu(n).startswith("set self.Mesh Material"))
    rameno = pomoc.uzel("self.BackSpringArm")
    pomoc.rada(posledni, pomoc.uzel("set SpringArmComponent.TargetArmLength", self=rameno, TargetArmLength=KAMERA["dalka"]),
               pomoc.uzel("set SpringArmComponent.SocketOffset", self=rameno, SocketOffset="0,0,{}".format(KAMERA["vyska"])),
               pomoc.uzel("SceneComponent.K2_SetRelativeRotation", self=pomoc.uzel("self.BackCamera"), NewRotation="{},0,0".format(KAMERA["sklon"])))
    T.arrange_graph_layered(g, None)
    pomoc = Graf(bp, "BrakeLights")
    for n in T.find_nodes(pomoc.graf):
        if str(T.get_node_infos([n])[0].get_editor_property("reference")).endswith("SelectFloat"):
            pomoc.napoj(n, A="25.0", B="0.4")

    if not any(isinstance(o, unreal.ActorComponent) and o.get_class() == soucast.generated_class() for o, _ in dily.values()):
        s = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
        koren = s.k2_gather_subobject_data_for_blueprint(bp)[0]
        _, duvod = s.add_new_subobject(unreal.AddNewSubobjectParams(parent_handle=koren, new_class=soucast.generated_class(), blueprint_context=bp))
        if str(duvod):
            raise ChybaAuta("Nastupování se nepodařilo přidat k autu: {}".format(duvod))
    for v in T.compile_blueprint(bp):
        zapis("Auto: " + str(v), "log_warning")
    uloz(bp)
    return bp


def do_mapy(bp):
    herci, urovne = unreal.get_editor_subsystem(unreal.EditorActorSubsystem), unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    svet = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    if svet.get_path_name().split(".")[0] != MAPA:
        if not unreal.EditorLoadingAndSavingUtils.save_dirty_packages_with_dialog(True, True) or not urovne.load_level(MAPA):
            raise ChybaAuta("Mapu {} se nepodařilo otevřít.".format(MAPA))
        svet = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    if any(h.get_class() == bp.generated_class() for h in herci.get_all_level_actors()):
        zapis("Auto už v mapě stojí, nechávám ho na místě.")
        return
    start = next((h for h in herci.get_all_level_actors() if isinstance(h, unreal.PlayerStart)), None)
    if not start:
        raise ChybaAuta("V mapě chybí začátek hráče.")
    p, otoceni = start.get_actor_location(), start.get_actor_rotation()
    misto = p + start.get_actor_forward_vector() * 500.0
    zasah = unreal.SystemLibrary.line_trace_single(svet, misto + unreal.Vector(0, 0, 300), misto - unreal.Vector(0, 0, 600),
                                                   unreal.TraceTypeQuery.TRACE_TYPE_QUERY1, True, [start], unreal.DrawDebugTrace.NONE, True)
    zem = zasah.to_tuple()[4].z if zasah else p.z - 120.0
    auto = herci.spawn_actor_from_class(bp.generated_class(), unreal.Vector(misto.x, misto.y, zem + 8.0), unreal.Rotator(roll=0, pitch=0, yaw=otoceni.yaw))
    if not auto:
        raise ChybaAuta("Auto se nepodařilo postavit do mapy.")
    auto.set_actor_label(JMENO_V_MAPE)
    auto.set_folder_path("GrandTour/Auta")
    if not urovne.save_current_level():
        raise ChybaAuta("Mapu s autem se nepodařilo uložit.")
    zapis("Auto stojí v mapě pět metrů před začátkem hráče.")


def hlavni():
    if not hasattr(unreal, "ChaosWheeledVehicleMovementComponent"):
        raise ChybaAuta("V projektu není zapnutý plugin ChaosVehiclesPlugin, bez něj auto nemůže jezdit.")
    zkopiruj_sablonu()
    laky = materialy()
    modely = {j: importuj(j) for j in ("SM_Radbuza", "SM_Radbuza_Svetla", "SM_Radbuza_Kolo")}
    zkontroluj_rozmery(modely["SM_Radbuza"], [-220.0, -101.4, 16.4, 215.6, 101.4, 172.0])
    zkontroluj_rozmery(modely["SM_Radbuza_Kolo"], [-31.1, -9.9, -31.1, 31.1, 9.9, 31.1])
    for j in list(modely):
        sloty = obarvi(modely[j], laky)
        if j == "SM_Radbuza_Svetla":
            zadni_svetla = sloty.index("SvetloZadni")
    modely["SKM_Radbuza"] = importuj("SKM_Radbuza", nacti(SPORTAK + "SK_SportsCar"))
    modely["SKM_Radbuza"].set_material(0, laky["Plast"]) if hasattr(modely["SKM_Radbuza"], "set_material") else None
    kolizni_tvar(modely["SKM_Radbuza"])
    modely["svetla_zadni"] = zadni_svetla
    predni, zadni = kola()
    bp = postav_auto(modely, predni, zadni, nastupovani())
    zapis("Auto je postavené: " + bp.get_path_name())
    do_mapy(bp)


def spust():
    uspech = False
    try:
        hlavni()
        uspech = True
        zprava.insert(0, "Auto je hotové.")
    except ChybaAuta as e:
        zapis(str(e), "log_error")
        zprava.insert(0, "Auto se nepodařilo dokončit.")
    except Exception:
        zapis(traceback.format_exc(), "log_error")
        zprava.insert(0, "Auto se nepodařilo dokončit kvůli nečekané chybě.")
    with open(ZPRAVA, "w", encoding="utf-8") as f:
        f.write("\n".join(zprava) + "\n")
    return uspech


spust()
