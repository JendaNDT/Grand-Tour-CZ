"""Postaví v Unreal Engine 5.9 auto Radbuza, se kterým se dá jezdit.

Spouští se uvnitř editoru stejně jako importuj.py, a to po importuj.py a hrac.py. Potřebuje:
- v projektu zapnutý plugin ChaosVehiclesPlugin (fyzika jízdy, součást enginu),
- modely ve vystup/auta/radbuza, které vyrobí auta/radbuza.py v Blenderu.
Všechno ostatní (kostra, kolize, kola, ovládání, kamery, nastupování) se staví tady od nuly, ze šablon se nic nebere.
Skript se dá pouštět opakovaně. Auto, které už v mapě stojí, vymění za nové na stejném místě. Když tam žádné není,
postaví ho před začátek hráče.
"""
import importlib
import os
import sys

import unreal

try:
    _TADY = os.path.dirname(os.path.abspath(__file__))
except NameError:
    _TADY = os.path.dirname(os.path.abspath(sys.argv[0]))
if _TADY not in sys.path:
    sys.path.insert(0, _TADY)
import stavebnice as s  # noqa: E402

importlib.reload(s)            # editor si jinak pamatuje verzi z minulého spuštění

MODELY = os.path.join(os.path.dirname(_TADY), "vystup", "auta", "radbuza")
ZNACKA_SPZ = os.path.join(os.path.dirname(_TADY), "auta", "znacka.png")
AUTA = s.HRA + "/Auta"
CIL = AUTA + "/Radbuza"
JMENO_V_MAPE = "Radbuza"
zapis = s.Zprava("auto", os.path.join(_TADY, "posledni_auto.txt"))

# Skutečné rozměry a výkon obyčejného rodinného auta.
HMOTNOST = 1180.0
MOTOR = dict(max_torque=185.0, max_rpm=6500.0, engine_idle_rpm=850.0, engine_brake_effect=0.12, engine_rev_up_moi=4.0,
             engine_rev_down_rate=900.0)
TAH = ((0, 0.42), (1000, 0.60), (2000, 0.83), (3000, 0.96), (3800, 1.0), (4500, 0.97), (5500, 0.88), (6500, 0.70))   # otáčky: podíl tahu
RIZENI = ((0, 1.0), (30, 0.78), (60, 0.45), (90, 0.34), (130, 0.27))        # rychlost: jak moc se smí vytočit kola
PREVODY = dict(final_ratio=4.1, forward_gear_ratios=[3.45, 1.95, 1.36, 1.03, 0.85], reverse_gear_ratios=[3.25],
               change_up_rpm=5400.0, change_down_rpm=2100.0, gear_change_time=0.18, transmission_efficiency=0.92)
KOLA = dict(wheel_radius=31.0, wheel_width=19.5, wheel_mass=18.0, cornering_stiffness=900.0, suspension_max_raise=8.0,
            suspension_max_drop=9.0, suspension_damping_ratio=0.65, spring_rate=190.0, spring_preload=50.0,
            abs_enabled=True, traction_control_enabled=True)
KOLA_VPREDU = dict(KOLA, friction_force_multiplier=2.7, max_steer_angle=38.0, max_brake_torque=2300.0, max_hand_brake_torque=3000.0,
                   affected_by_engine=True, affected_by_steering=True, affected_by_handbrake=False)
KOLA_VZADU = dict(KOLA, friction_force_multiplier=2.9, max_steer_angle=0.0, max_brake_torque=1300.0, max_hand_brake_torque=3000.0,
                  affected_by_engine=False, affected_by_steering=False, affected_by_handbrake=True)
MISTA_KOL = {"Kolo_PL": (130.0, -73.5), "Kolo_PP": (130.0, 73.5), "Kolo_ZL": (-130.0, -73.5), "Kolo_ZP": (-130.0, 73.5)}     # cm, osa ve výšce 31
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


# ---------------------------------------------------------------- materiály

def materialy():
    slozka, vzory = CIL + "/Materialy", {}
    spz = s.importuj_obrazek(ZNACKA_SPZ, slozka, "T_Znacka")
    for jmeno, lak, obrazek in (("M_Auto", False, None), ("M_AutoLak", True, None), ("M_AutoZnacka", False, spz)):
        m = s.Material(slozka, jmeno)
        barva = (m.obrazek("Obrazek", obrazek), "RGB") if obrazek else m.barva("Barva")
        m.vystup(barva, "BASE_COLOR")
        m.vystup(m.cislo("Kovovost", 0.0), "METALLIC")
        m.vystup(m.cislo("Drsnost", 0.5), "ROUGHNESS")
        m.vystup(m.krat(barva, m.cislo("Svit", 0.0)), "EMISSIVE_COLOR")
        hodnoty = dict(used_with_nanite=True)
        if lak:
            hodnoty["shading_model"] = unreal.MaterialShadingModel.MSM_CLEAR_COAT
            m.vystup(m.cislo("Lesk", 1.0), "CUSTOM_DATA0")
            m.vystup(m.cislo("DrsnostLesku", 0.06), "CUSTOM_DATA1")
        vzory[jmeno] = m.hotovo(**hodnoty)
    hotove = {jmeno: s.odstin(slozka, "MI_" + jmeno, vzory["M_AutoLak" if lesk else "M_Auto"], dict(Kovovost=kov, Drsnost=drsnost), dict(Barva=barva))
              for jmeno, (barva, kov, drsnost, lesk) in LAKY.items()}
    hotove["Znacka"] = vzory["M_AutoZnacka"]
    return hotove


def obarvi(model, laky):
    seznam = [str(m.get_editor_property("material_slot_name")) for m in model.get_editor_property("static_materials")]
    for i, jmeno in enumerate(seznam):
        if jmeno not in laky:
            raise s.Chyba("Model {} má neznámý materiál {}.".format(model.get_name(), jmeno))
        model.set_material(i, laky[jmeno])
    s.uloz(model)
    return seznam


# ---------------------------------------------------------------- fyzika

def kvadr(jmeno, x, y, z):
    stred, rozmer = [(a + b) / 2 for a, b in (x, y, z)], [b - a for a, b in (x, y, z)]
    return '(Center=(X={},Y={},Z={}),X={},Y={},Z={},Name="{}")'.format(*stred, *rozmer, jmeno)


def kolizni_tvar(model):
    """Auto naráží třemi kvádry (spodek, karoserie, kabina), kola jsou koule."""
    pa = model.get_editor_property("physics_asset")
    if not pa:
        raise s.Chyba("Kostra auta nemá tvar pro fyziku.")
    telo = "(BoxElems=({}))".format(",".join([
        kvadr("spodek", (-165, 165), (-74, 74), (20, 34)),
        kvadr("karoserie", (-213, 209), (-82, 82), (34, 84)),
        kvadr("kabina", (-135, 45), (-62, 62), (84, 141))]))
    hotovo = []
    for i in range(20):
        b = unreal.load_object(None, "{}:SkeletalBodySetup_{}".format(pa.get_path_name(), i))
        if b:
            kost = str(b.get_editor_property("bone_name"))
            g = unreal.KAggregateGeom()
            g.import_text(telo if kost == "Telo" else "(SphereElems=((Radius=31.0)))")
            b.set_editor_property("agg_geom", g)
            hotovo.append(kost)
    if sorted(hotovo) != sorted(["Telo", *MISTA_KOL]):
        raise s.Chyba("Tvar pro fyziku má mít tělo a čtyři kola, má: {}.".format(hotovo))
    s.uloz(pa)
    s.uloz(model.get_editor_property("skeleton"))
    s.uloz(model)


def zkontroluj_kostru(model):
    """Kosti kol musí být přesně tam, kde se kreslí kola. Zjistí se na dočasném objektu, který se do mapy neuloží."""
    herci = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    pomocny = herci.spawn_actor_from_class(unreal.SkeletalMeshActor, unreal.Vector(0, 0, 0), transient=True)
    k = pomocny.get_editor_property("skeletal_mesh_component")
    k.set_skeletal_mesh_asset(model)
    potize = []
    for kost, (x, y) in dict(MISTA_KOL, Telo=(0.0, 0.0)).items():
        t = k.get_socket_transform(kost, unreal.RelativeTransformSpace.RTS_COMPONENT)
        if (t.translation - unreal.Vector(x, y, 31.0 if kost != "Telo" else 0.0)).length() > 0.5 or (kost == "Telo" and abs(t.rotation.w) < 0.9999):
            potize.append("{} {}".format(kost, t.translation.to_tuple()))
    herci.destroy_actor(pomocny)
    if potize:
        raise s.Chyba("Kosti jsou jinde, než mají být: " + ", ".join(potize))
    zapis("Kostra: tělo a všechna čtyři kola jsou na svém místě.")


def kola():
    vysledek = []
    for jmeno, hodnoty in (("BP_Kolo_Predni", KOLA_VPREDU), ("BP_Kolo_Zadni", KOLA_VZADU)):
        bp = s.blueprint(CIL, jmeno, unreal.ChaosVehicleWheel)
        s.nastav(unreal.get_default_object(bp.generated_class()), hodnoty)
        s.T.compile_blueprint(bp)
        vysledek.append(s.uloz(bp).generated_class())
    return vysledek


def krivka(body):
    k = unreal.RuntimeFloatCurve()
    k.import_text("(EditorCurveData=(Keys=({})))".format(",".join("(InterpMode=RCIM_Linear,Time={},Value={})".format(*b) for b in body)))
    if str(k.export_text()).count("Value=") < len(body):
        raise s.Chyba("Křivku se nepodařilo nastavit: " + k.export_text())
    return k


# ---------------------------------------------------------------- nastupování

def nastupovani():
    """Součást auta, která hlídá klávesu E: u auta nastoupí, za volantem vystoupí."""
    T = s.T
    bp = s.blueprint(AUTA, "AC_Nastupovani", unreal.ActorComponent)
    s.promenne(bp, Ridic=unreal.Character, Stisk="Boolean", DrzenoNaposledy="Float")
    g = s.Graf(bp)
    u = g.uzel

    def auto():
        return u("cast WheeledVehiclePawn", Object=u("self.GetOwner"))

    # Po spuštění hry auto stojí zabržděné.
    start = g.udalost("ReceiveBeginPlay")
    a0 = auto()
    pohyb0 = u("WheeledVehiclePawn.VehicleMovementComponent", self=(a0, "AsWheeled Vehicle Pawn"))
    g.rada(start, a0, u("ChaosVehicleMovementComponent.SetParked", self=pohyb0, bParked="true"))

    tik = g.udalost("ReceiveTick")
    a = auto()
    vuz = (a, "AsWheeled Vehicle Pawn")
    pohyb = u("WheeledVehiclePawn.VehicleMovementComponent", self=vuz)
    hrac = u("GameplayStatics.GetPlayerController", PlayerIndex="0")
    # Stisk platí jen jednou: klávesa musí být nejdřív aspoň chvilku puštěná, jinak by se při podržení nastupovalo pořád dokola.
    # Krátké ťuknutí se může celé vejít mezi dva snímky, proto se ptá na držení i na stisk.
    drzi = None
    for klavesa in ("E", "Gamepad_FaceButton_Top"):
        for dotaz in ("IsInputKeyDown", "WasInputKeyJustPressed"):
            ano = u("PlayerController." + dotaz, self=hrac, Key=klavesa)
            drzi = g.fce("BooleanOR", A=drzi, B=ano) if drzi else ano
    ted = u("KismetSystemLibrary.GetGameTimeInSeconds")
    novy = g.fce("BooleanAND", A=drzi, B=g.vetsi(g.minus(ted, u("self.DrzenoNaposledy")), 0.25))
    stisk = u("self.Stisk")
    ridi = g.kdyz(u("Pawn.IsPlayerControlled", self=vuz))
    g.rada(tik, a, u("set self.Stisk", Stisk=novy),
           u("set self.DrzenoNaposledy", DrzenoNaposledy=g.fce("SelectFloat", A=ted, B=u("self.DrzenoNaposledy"), bPickA=drzi)), ridi)

    # --- za volantem: vystoupit jde skoro na místě
    rychlost = u("ChaosVehicleMovementComponent.GetForwardSpeed", self=pohyb)
    chce_ven = g.kdyz(g.fce("BooleanAND", A=stisk, B=g.fce("InRange_FloatFloat", Value=rychlost, Min="-400.0", Max="400.0")))
    g.rada((ridi, "then"), chce_ven)
    ridic = u("self.Ridic")
    kde = u("Actor.GetTransform", self=vuz)
    smer = g.fce("MakeRotator", Yaw=(g.fce("BreakRotator", InRot=u("Actor.K2_GetActorRotation", self=vuz)), "Yaw"))

    def postav(misto):      # místo vedle auta, relativně k němu v cm
        return u("Actor.K2_TeleportTo", self=ridic, DestRotation=smer, DestLocation=g.fce("TransformLocation", T=kde, Location=misto))
    vlevo, vpravo, nahoru = postav("0,-165,105"), postav("0,165,105"), postav("0,0,260")
    vlevo_ok, vpravo_ok = g.kdyz((vlevo, "ReturnValue")), g.kdyz((vpravo, "ReturnValue"))
    ukaz_ridice = u("Actor.SetActorHiddenInGame", self=ridic, bNewHidden="false")
    g.rada((chce_ven, "then"), u("Actor.K2_DetachFromActor", self=ridic, LocationRule="KeepWorld", RotationRule="KeepWorld", ScaleRule="KeepWorld"),
           u("Actor.SetActorEnableCollision", self=ridic, bNewActorEnableCollision="true"), vlevo, vlevo_ok, ukaz_ridice)
    g.rada((vlevo_ok, "else"), vpravo, vpravo_ok)
    T.connect_pins(g.vyvod(vpravo_ok, "then", False), g.vyvod(ukaz_ridice, "execute", True))
    g.rada((vpravo_ok, "else"), nahoru)
    T.connect_pins(g.vyvod(nahoru, "then", False), g.vyvod(ukaz_ridice, "execute", True))
    g.rada(ukaz_ridice, u("ChaosVehicleMovementComponent.SetParked", self=pohyb, bParked="true"),
           u("Controller.Possess", self=hrac, InPawn=ridic), u("Controller.SetControlRotation", self=hrac, NewRotation=smer))

    # --- pěšky: nápověda a nastupování
    postava = u("cast Character", Object=u("Controller.K2_GetPawn", self=hrac))
    clovek = (postava, "AsCharacter")
    blizko = g.kdyz(g.fce("InRange_FloatFloat", Value=u("Actor.GetDistanceTo", self=clovek, OtherActor=vuz), Min="0.0", Max="330.0"))
    napoveda = u("KismetSystemLibrary.PrintString", InString="E: nastoupit / vystoupit", bPrintToScreen="true", bPrintToLog="false",
                 Duration="0.1", Key="nastup")
    chce_dovnitr = g.kdyz(stisk)
    g.rada((ridi, "else"), postava, blizko, napoveda, chce_dovnitr,
           u("set self.Ridic", Ridic=clovek),
           u("Actor.SetActorHiddenInGame", self=clovek, bNewHidden="true"),
           u("Actor.SetActorEnableCollision", self=clovek, bNewActorEnableCollision="false"),
           u("Actor.K2_AttachToActor", self=clovek, ParentActor=vuz, LocationRule="KeepWorld", RotationRule="KeepWorld",
             ScaleRule="KeepWorld", bWeldSimulatedBodies="false"),
           u("ChaosVehicleMovementComponent.SetParked", self=pohyb, bParked="false"),
           u("Controller.Possess", self=hrac, InPawn=vuz))
    g.hotovo(zapis)
    return s.uloz(bp)


# ---------------------------------------------------------------- auto

def ovladani():
    a = {j: s.akce(j) for j in ("Plyn", "Brzda", "Volant")}
    a.update({j: s.akce(j, "BOOLEAN") for j in ("RucniBrzda", "Kamera", "Svetla", "Prevratit")})
    a["Pohled"] = s.akce("Pohled", "AXIS2D")
    imc = s.klavesy("Auto", [
        (a["Plyn"], "W", []), (a["Plyn"], "Up", []), (a["Plyn"], "Gamepad_RightTriggerAxis", []),
        (a["Brzda"], "S", []), (a["Brzda"], "Down", []), (a["Brzda"], "Gamepad_LeftTriggerAxis", []),
        (a["Volant"], "D", []), (a["Volant"], "Right", []), (a["Volant"], "A", ["opacne"]), (a["Volant"], "Left", ["opacne"]),
        (a["Volant"], "Gamepad_LeftX", ["mrtva_zona"]), (a["RucniBrzda"], "SpaceBar", []), (a["RucniBrzda"], "Gamepad_FaceButton_Right", []),
        (a["Kamera"], "Tab", []), (a["Kamera"], "Gamepad_RightThumbstick", []), (a["Svetla"], "L", []), (a["Svetla"], "Gamepad_DPad_Up", []),
        (a["Prevratit"], "BackSpace", []), (a["Prevratit"], "Gamepad_Special_Left", []),
        (a["Pohled"], "Mouse2D", ["opacne_y"]), (a["Pohled"], "Gamepad_Right2D", ["mrtva_zona", "opacne_y", "podle_casu", "krat_60"])])
    return a, imc


def postav_auto(modely, sloty, predni, zadni, soucast):
    bp = s.blueprint(CIL, "BP_Radbuza", unreal.WheeledVehiclePawn)
    vychozi = unreal.get_default_object(bp.generated_class())
    telo = vychozi.get_component_by_class(unreal.SkeletalMeshComponent)
    s.nastav(telo, dict(skeletal_mesh_asset=modely["SKM_Radbuza"], visible=False))      # vidět jsou jen modely, které na kostře drží
    s.nastav(telo, dict(body_instance=s.nastav(telo.get_editor_property("body_instance"), dict(simulate_physics=True))))
    if not telo.get_editor_property("body_instance").get_editor_property("simulate_physics"):
        raise s.Chyba("U auta se nepodařilo zapnout fyziku.")
    pohyb = vychozi.get_component_by_class(unreal.ChaosWheeledVehicleMovementComponent)
    for jmeno, hodnoty in (("engine_setup", dict(MOTOR, torque_curve=krivka(TAH))), ("transmission_setup", PREVODY),
                           ("steering_setup", dict(steering_type=unreal.SteeringType.ACKERMANN, angle_ratio=0.7, steering_curve=krivka(RIZENI))),
                           ("differential_setup", dict(differential_type=unreal.VehicleDifferential.FRONT_WHEEL_DRIVE))):
        pohyb.set_editor_property(jmeno, s.nastav(pohyb.get_editor_property(jmeno), hodnoty))
    s.nastav(pohyb, dict(
        wheel_setups=[s.nastav(unreal.ChaosWheelSetup(), dict(wheel_class=predni if "_P" in k[:6] else zadni, bone_name=k)) for k in MISTA_KOL],
        mass=HMOTNOST, chassis_width=170.0, chassis_height=140.0, drag_coefficient=0.33, downforce_coefficient=0.1,
        enable_center_of_mass_override=True, center_of_mass_override=unreal.Vector(12.0, 0.0, 45.0)))

    koren = telo.get_name()
    naraz = [("Karoserie", "SM_Radbuza", (0, 0, 0), 0.0), ("Svetla", "SM_Radbuza_Svetla", (0, 0, 0), 0.0)]
    # Kolo má vnější stranu vpravo, na levé straně auta se proto otočí o půl kruhu.
    naraz += [(k, "SM_Radbuza_Kolo", (x, y, 31.0), 180.0 if y < 0 else 0.0) for k, (x, y) in MISTA_KOL.items()]
    for jmeno, model, misto, otoceni in naraz:
        dil = s.cast(bp, unreal.StaticMeshComponent, jmeno, koren, static_mesh=modely[model], relative_location=unreal.Vector(*misto),
                     relative_rotation=unreal.Rotator(roll=0, pitch=0, yaw=otoceni))
        dil.set_collision_profile_name("NoCollision")       # naráží jen kolizní tvar, ne každý šroubek
    for jmeno, y in (("Reflektor_L", -58.0), ("Reflektor_P", 58.0)):
        s.cast(bp, unreal.SpotLightComponent, jmeno, koren, relative_location=unreal.Vector(216.0, y, 64.0),
               relative_rotation=unreal.Rotator(roll=0, pitch=-4.0, yaw=0), intensity_units=unreal.LightUnits.CANDELAS, intensity=450.0,
               attenuation_radius=6000.0, inner_cone_angle=14.0, outer_cone_angle=36.0, light_color=unreal.Color(r=255, g=240, b=214), visible=False)
    s.cast(bp, unreal.SpringArmComponent, "Rameno", koren, target_arm_length=KAMERA["dalka"], relative_location=unreal.Vector(0, 0, 40),
           socket_offset=unreal.Vector(0, 0, KAMERA["vyska"]), inherit_pitch=False, inherit_roll=False, enable_camera_rotation_lag=True,
           camera_rotation_lag_speed=6.0, probe_size=14.0)
    s.cast(bp, unreal.CameraComponent, "KameraVzadu", "Rameno", field_of_view=88.0, relative_rotation=unreal.Rotator(roll=0, pitch=KAMERA["sklon"], yaw=0))
    s.cast(bp, unreal.CameraComponent, "KameraVpredu", koren, field_of_view=92.0, relative_location=unreal.Vector(72, 0, 128),
           relative_rotation=unreal.Rotator(roll=0, pitch=-5, yaw=0), auto_activate=False)
    s.cast(bp, soucast.generated_class(), "Nastupovani")
    s.promenne(bp, KameraYaw="Float", KameraPitch="Float", KameraCas="Float", NaStrese="Float",
               MatZadni=unreal.MaterialInstanceDynamic, MatPredni=unreal.MaterialInstanceDynamic)
    logika(bp, sloty)
    return s.uloz(bp)


def logika(bp, sloty):
    a, imc = ovladani()
    g = s.Graf(bp)
    u, M = g.uzel, "ChaosVehicleMovementComponent."
    pohyb = u("self.VehicleMovementComponent")

    # Po převzetí začnou platit klávesy auta, po opuštění se všechny pedály pustí.
    opusteno = g.ovladani(imc)
    g.rada(opusteno, *[u(M + "Set{}Input".format(j), self=pohyb, **{v: "0.0"}) for j, v in (("Throttle", "Throttle"), ("Brake", "Brake"), ("Steering", "Steering"))])
    for j, funkce, vstup in (("Plyn", "SetThrottleInput", "Throttle"), ("Brzda", "SetBrakeInput", "Brake"), ("Volant", "SetSteeringInput", "Steering")):
        e = g.akce(a[j])
        g.rada((e, "Triggered"), u(M + funkce, self=pohyb, **{vstup: (e, "ActionValue")}))
        g.rada((e, "Completed"), u(M + funkce, self=pohyb, **{vstup: "0.0"}))
    e = g.akce(a["RucniBrzda"])
    g.rada((e, "Started"), u(M + "SetHandbrakeInput", self=pohyb, bNewHandbrake="true"))
    g.rada((e, "Completed"), u(M + "SetHandbrakeInput", self=pohyb, bNewHandbrake="false"))
    e = g.akce(a["Kamera"])
    g.rada((e, "Started"), *[u("ActorComponent.ToggleActive", self=u("self." + k)) for k in ("KameraVzadu", "KameraVpredu")])
    e = g.akce(a["Pohled"])
    kam = g.fce("BreakVector2D", InVec=(e, "ActionValue"))
    g.rada((e, "Triggered"), u("set self.KameraYaw", KameraYaw=g.plus(u("self.KameraYaw"), g.krat((kam, "X"), 2.5))),
           u("set self.KameraPitch", KameraPitch=g.fce("FClamp", Value=g.plus(u("self.KameraPitch"), g.krat((kam, "Y"), -2.5)), Min="-45.0", Max="12.0")),
           u("set self.KameraCas", KameraCas=u("KismetSystemLibrary.GetGameTimeInSeconds")))

    # Světla: vlastní kopie materiálu, aby se rozsvítila jen tahle Radbuza.
    e = g.udalost("ReceiveBeginPlay")
    mat = [u("PrimitiveComponent.CreateDynamicMaterialInstance", self=u("self.Svetla"), ElementIndex=sloty.index(j)) for j in ("SvetloZadni", "SvetloPredni")]
    g.rada(e, mat[0], u("set self.MatZadni", MatZadni=(mat[0], "ReturnValue")), mat[1], u("set self.MatPredni", MatPredni=(mat[1], "ReturnValue")))
    sviti = lambda: u("SceneComponent.IsVisible", self=u("self.Reflektor_L"))
    e = g.akce(a["Svetla"])
    g.rada((e, "Started"), *[u("SceneComponent.ToggleVisibility", self=u("self." + k)) for k in ("Reflektor_L", "Reflektor_P")],
           u("MaterialInstanceDynamic.SetScalarParameterValue", self=u("self.MatPredni"), ParameterName="Svit",
             Value=g.fce("SelectFloat", A="12.0", B="0.0", bPickA=sviti())))

    # Každý snímek: kola podle fyziky, brzdová světla, kamera a kontrola, jestli auto neleží na střeše.
    e = g.udalost("ReceiveTick")
    vuz = u("cast ChaosWheeledVehicleMovementComponent", Object=pohyb)
    pole = u("ChaosWheeledVehicleMovementComponent.Wheels", self=(vuz, "AsChaos Wheeled Vehicle Movement Component"))
    kolo = [u("|GetArrayItem", Array=pole, **{"Dimension 1": i}) for i in range(4)]
    jsou = g.kdyz(u("KismetSystemLibrary.IsValid", Object=kolo[3]))
    konec = g.rada(e, vuz, jsou)
    kresli = []
    for k, (jmeno, (x, y)) in zip(kolo, MISTA_KOL.items()):
        W, vlevo = "ChaosVehicleWheel.", y < 0
        toceni, vytoceni = u(W + "GetRotationAngle", self=k), u(W + "GetSteerAngle", self=k)
        kresli.append(u("SceneComponent.K2_SetRelativeLocationAndRotation", self=u("self." + jmeno),
                        NewLocation=g.fce("MakeVector", X=x, Y=y, Z=g.plus(u(W + "GetSuspensionOffset", self=k), 31.0)),
                        NewRotation=g.fce("MakeRotator", Pitch=g.krat(toceni, -1.0 if vlevo else 1.0),
                                          Yaw=g.plus(vytoceni, 180.0 if vlevo else 0.0))))
    g.rada((konec, "then"), *kresli)

    rychlost = u(M + "GetForwardSpeed", self=pohyb)
    pedal = u(M + "GetBrakeInput", self=pohyb)
    brzdi = g.fce("BooleanOR", A=u(M + "GetHandbrakeInput", self=pohyb), B=g.fce("BooleanAND", A=g.vetsi((pedal, "ReturnValue"), 0.05), B=g.vetsi(rychlost, 20.0)))
    zadni = u("MaterialInstanceDynamic.SetScalarParameterValue", self=u("self.MatZadni"), ParameterName="Svit",
              Value=g.fce("SelectFloat", A="25.0", B=g.fce("SelectFloat", A="3.0", B="0.3", bPickA=sviti()), bPickA=brzdi))
    g.rada(kresli[-1], pedal, zadni)
    s.T.connect_pins(g.vyvod(jsou, "else", False), g.vyvod(pedal, "execute", True))

    # Kamera se po dvou vteřinách bez myši za jízdy vrátí za auto.
    dt = (e, "DeltaSeconds")
    klid = g.fce("BooleanAND", A=g.vetsi(g.minus(u("KismetSystemLibrary.GetGameTimeInSeconds"), u("self.KameraCas")), 2.0),
                 B=g.vetsi(g.fce("Abs", A=rychlost), 250.0))
    vrat = g.kdyz(klid)
    yaw0 = u("set self.KameraYaw", KameraYaw=g.fce("FInterpTo", Current=g.fce("NormalizeAxis", Angle=u("self.KameraYaw")), Target="0.0", DeltaTime=dt, InterpSpeed="2.5"))
    pitch0 = u("set self.KameraPitch", KameraPitch=g.fce("FInterpTo", Current=u("self.KameraPitch"), Target="0.0", DeltaTime=dt, InterpSpeed="2.5"))
    natoc = u("SceneComponent.K2_SetRelativeRotation", self=u("self.Rameno"), NewRotation=g.fce("MakeRotator", Pitch=u("self.KameraPitch"), Yaw=u("self.KameraYaw")))
    g.rada(zadni, vrat, yaw0, pitch0, natoc)
    s.T.connect_pins(g.vyvod(vrat, "else", False), g.vyvod(natoc, "execute", True))

    # Když leží na střeše nebo na boku déle než tři vteřiny, postaví se na kola. Totéž udělá klávesa Backspace.
    lezi = g.fce("Less_DoubleDouble", A=(g.fce("BreakVector", InVec=u("Actor.GetActorUpVector")), "Z"), B="0.25")
    cas = u("set self.NaStrese", NaStrese=g.fce("SelectFloat", A=g.plus(u("self.NaStrese"), dt), B="0.0", bPickA=lezi))
    dlouho = g.kdyz(g.vetsi(u("self.NaStrese"), 3.0))
    postav = u("Actor.K2_SetActorLocationAndRotation", NewLocation=g.fce("Add_VectorVector", A=u("Actor.K2_GetActorLocation"), B="0,0,90"),
               NewRotation=g.fce("MakeRotator", Yaw=(g.fce("BreakRotator", InRot=u("Actor.K2_GetActorRotation")), "Yaw")), bSweep="false", bTeleport="true")
    g.rada(natoc, cas, dlouho, postav, u("PrimitiveComponent.SetPhysicsLinearVelocity", self=u("self.Mesh"), NewVel="0,0,0"),
           u("PrimitiveComponent.SetPhysicsAngularVelocityInDegrees", self=u("self.Mesh"), NewAngVel="0,0,0"), u("set self.NaStrese", NaStrese="0.0"))
    e = g.akce(a["Prevratit"])
    s.T.connect_pins(g.vyvod(e, "Started", False), g.vyvod(postav, "execute", True))
    g.hotovo(zapis)


# ---------------------------------------------------------------- mapa

def auta_v_mape():
    return [h for h in unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors()
            if h.get_class().get_path_name().startswith(CIL + "/BP_Radbuza.")]


def ukliden_stary():
    """Auto postavené dřív ze šablony aut v Unrealu odstraní i s díly a vrátí místa, kde v mapě stálo."""
    if not s.L.does_asset_exist(CIL + "/BP_Radbuza") or "Chasis_Main" not in s.casti(s.nacti(CIL + "/BP_Radbuza")):
        return []
    s.otevri_mapu()
    stara = auta_v_mape()
    mista = [(h.get_actor_location(), h.get_actor_rotation()) for h in stara]
    for h in stara:
        unreal.get_editor_subsystem(unreal.EditorActorSubsystem).destroy_actor(h)
    s.uloz_mapu()
    if not s.L.delete_directory(AUTA):
        raise s.Chyba("Staré auto se nepodařilo smazat.")
    zapis("Auto postavené ze šablony jsem odstranil, stavím vlastní.")
    return mista


def do_mapy(bp, mista):
    herci, svet = unreal.get_editor_subsystem(unreal.EditorActorSubsystem), s.otevri_mapu()
    # Auto, které už v mapě stojí, si pamatuje staré nastavení. Vymění se proto za nové na stejném místě.
    for h in auta_v_mape():
        mista.append((h.get_actor_location(), h.get_actor_rotation()))
        herci.destroy_actor(h)
    kde = "tam, kde stálo předtím"
    if not mista:
        kde = "pět metrů před začátkem hráče"
        start = next((h for h in herci.get_all_level_actors() if isinstance(h, unreal.PlayerStart)), None)
        if not start:
            raise s.Chyba("V mapě chybí začátek hráče.")
        misto = start.get_actor_location() + start.get_actor_forward_vector() * 500.0
        zasah = unreal.SystemLibrary.line_trace_single(svet, misto + unreal.Vector(0, 0, 300), misto - unreal.Vector(0, 0, 600),
                                                       unreal.TraceTypeQuery.TRACE_TYPE_QUERY1, True, [start], unreal.DrawDebugTrace.NONE, True)
        zem = zasah.to_tuple()[4].z if zasah else misto.z - 120.0
        mista = [(unreal.Vector(misto.x, misto.y, zem + 8.0), start.get_actor_rotation())]
    for misto, otoceni in mista:
        auto = herci.spawn_actor_from_class(bp.generated_class(), misto, unreal.Rotator(roll=0, pitch=0, yaw=otoceni.yaw))
        if not auto:
            raise s.Chyba("Auto se nepodařilo postavit do mapy.")
        auto.set_actor_label(JMENO_V_MAPE)
        auto.set_folder_path("GrandTour/Auta")
    s.uloz_mapu()
    zapis("Auto stojí v mapě {}.".format(kde))


def hlavni():
    if not hasattr(unreal, "ChaosWheeledVehicleMovementComponent"):
        raise s.Chyba("V projektu není zapnutý plugin ChaosVehiclesPlugin, bez něj auto nemůže jezdit.")
    if not s.T:
        raise s.Chyba("V projektu není zapnutý plugin All Toolsets, bez něj nejde skládat Blueprinty.")
    mista = ukliden_stary()
    laky = materialy()
    modely = {j: s.importuj_model(os.path.join(MODELY, j + ".fbx"), CIL, j) for j in ("SM_Radbuza", "SM_Radbuza_Svetla", "SM_Radbuza_Kolo")}
    s.zkontroluj_rozmery(modely["SM_Radbuza"], [-220.0, -101.4, 16.4, 215.6, 101.4, 172.0], zapis)
    s.zkontroluj_rozmery(modely["SM_Radbuza_Kolo"], [-31.1, -9.9, -31.1, 31.1, 9.9, 31.1], zapis)
    sloty = {j: obarvi(m, laky) for j, m in modely.items()}["SM_Radbuza_Svetla"]
    modely["SKM_Radbuza"] = s.importuj_postavu(os.path.join(MODELY, "SKM_Radbuza.fbx"), CIL, "SKM_Radbuza")
    zkontroluj_kostru(modely["SKM_Radbuza"])
    kolizni_tvar(modely["SKM_Radbuza"])
    predni, zadni = kola()
    bp = postav_auto(modely, sloty, predni, zadni, nastupovani())
    zapis("Auto je postavené: " + bp.get_path_name())
    do_mapy(bp, mista)


zapis.spust(hlavni, "Auto je hotové.", "Auto se nepodařilo dokončit.")
