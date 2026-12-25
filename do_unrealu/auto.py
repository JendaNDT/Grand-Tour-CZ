"""Postaví v Unreal Engine 5.9 auto Radbuza, se kterým se dá jezdit.

Spouští se uvnitř editoru stejně jako importuj.py, a to po importuj.py a hrac.py. Potřebuje:
- v projektu zapnutý plugin ChaosVehiclesPlugin (fyzika jízdy, součást enginu),
- modely ve vystup/auta/radbuza, které vyrobí auta/radbuza.py v Blenderu, a zvuky ve vystup/auta/zvuky z auta/zvuky.py,
- vystup/postava/nastup.json, který s pohybem nastupování zapíše postava/clovek.py.
Všechno ostatní (kostra, kolize, kola, ovládání, kamery, nastupování) se staví tady od nuly, ze šablon se nic nebere.
Skript se dá pouštět opakovaně. Auto, které už v mapě stojí, vymění za nové na stejném místě. Když tam žádné není,
postaví ho před začátek hráče.
"""
import importlib
import json
import math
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

VYSTUP = os.path.join(os.path.dirname(_TADY), "vystup")
MODELY = os.path.join(VYSTUP, "auta", "radbuza")
ZVUKY = os.path.join(VYSTUP, "auta", "zvuky")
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
ZVUK_OTACKY = (850, 1700, 3100, 5200)       # pro tyhle otáčky jsou v auta/zvuky.py spočítané smyčky motoru
KAMERA = dict(dalka=610.0, vyska=110.0, sklon=-8.0)     # cm za středem auta, cm nad ním a stupně dolů

LAKY = {        # barva, kovovost, drsnost, druh
    "Lak": ((0.33, 0.012, 0.018), 0.35, 0.32, "lak"),
    "Plast": ((0.012, 0.012, 0.013), 0.0, 0.62, ""),
    "Sklo": ((0.010, 0.014, 0.016), 0.0, 0.06, "sklo"),
    "Chrom": ((0.62, 0.63, 0.65), 1.0, 0.18, ""),
    "SvetloPredni": ((0.80, 0.83, 0.86), 0.15, 0.10, ""),
    "SvetloZadni": ((0.42, 0.006, 0.008), 0.0, 0.14, ""),
    "Blinkr": ((0.75, 0.22, 0.01), 0.0, 0.16, ""),
    "Pneu": ((0.016, 0.016, 0.017), 0.0, 0.85, ""),
    "Disk": ((0.42, 0.43, 0.45), 0.9, 0.32, ""),
    "Brzda": ((0.10, 0.10, 0.10), 0.6, 0.55, ""),
    "Vnitrek": ((0.055, 0.055, 0.058), 0.0, 0.80, ""),
    "Calouneni": ((0.075, 0.080, 0.092), 0.0, 0.92, ""),
}


# ---------------------------------------------------------------- materiály

def materialy():
    slozka, vzory = CIL + "/Materialy", {}
    spz = s.importuj_obrazek(ZNACKA_SPZ, slozka, "T_Znacka")
    for jmeno, druh, obrazek in (("M_Auto", "", None), ("M_AutoLak", "lak", None), ("M_AutoSklo", "sklo", None), ("M_AutoZnacka", "spz", spz)):
        m = s.Material(slozka, jmeno)
        barva = (m.obrazek("Obrazek", obrazek), "RGB") if obrazek else m.barva("Barva")
        m.vystup(barva, "BASE_COLOR")
        m.vystup(m.cislo("Kovovost", 0.0), "METALLIC")
        m.vystup(m.cislo("Drsnost", 0.5), "ROUGHNESS")
        # Proužek couvacích světel vzadu má stejnou látku jako přední světla, rozsvítit se s nimi ale nesmí.
        m.vystup(m.vypocet("Sviti", "return J > 0.5 && P.x < 0.0 ? float3(0, 0, 0) : B * S;", 3, B=barva, S=m.cislo("Svit", 0.0), J=m.cislo("JenVpredu", 0.0),
                           P=m.uzel("LocalPosition")), "EMISSIVE_COLOR")
        hodnoty = dict(used_with_nanite=druh != "sklo")
        if druh == "sklo":          # tónované okno: je vidět dovnitř i odraz oblohy
            hodnoty.update(blend_mode=unreal.BlendMode.BLEND_TRANSLUCENT, translucency_lighting_mode=unreal.TranslucencyLightingMode.TLM_SURFACE_PER_PIXEL_LIGHTING)
            m.vystup(m.cislo("Kryti", 0.35), "OPACITY")
        if druh == "lak":
            hodnoty["shading_model"] = unreal.MaterialShadingModel.MSM_CLEAR_COAT
            m.vystup(m.cislo("Lesk", 1.0), "CUSTOM_DATA0")
            m.vystup(m.cislo("DrsnostLesku", 0.06), "CUSTOM_DATA1")
        vzory[druh] = m.hotovo(**hodnoty)
    hotove = {jmeno: s.odstin(slozka, "MI_" + jmeno, vzory[druh], dict(Kovovost=kov, Drsnost=drsnost), dict(Barva=barva))
              for jmeno, (barva, kov, drsnost, druh) in LAKY.items()}
    hotove["Znacka"] = vzory["spz"]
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

def ze_souboru(*cesta):
    cesta = os.path.join(*cesta)
    if not os.path.exists(cesta):
        raise s.Chyba("Chybí soubor {}. Nejdřív pusť v Blenderu auta/radbuza.py a postava/clovek.py.".format(cesta))
    with open(cesta, encoding="utf-8") as f:
        return json.load(f)


def nastupovani(zvuk):
    """Součást auta, která hlídá klávesu E: dovede postavu ke dveřím, posadí ji za volant a zase ji pustí ven.

    Stav: 0 nic, 1 postava jde ke dveřím, 2 nastupuje, 3 řídí, 4 vystupuje. Cas říká, kde zrovna je pohyb A_Nastup: při nastupování
    roste, při vystupování klesá. Úhel dveří se počítá ze stejného času, a proto ruka drží kliku po celou dobu."""
    N = ze_souboru(VYSTUP, "postava", "nastup.json")
    DELKA, (O1, O2), (Z1, Z2) = N["delka"], N["otevrit"], N["zavrit"]
    x0, y0, yaw0 = N["misto"][0], -N["misto"][1], -N["natoceni"]          # v Blenderu je Y doleva, v Unrealu doprava
    hrac_bp = unreal.get_default_object(s.nacti(s.HRA + "/Postava/BP_Hrac").generated_class())
    pata = -hrac_bp.get_component_by_class(unreal.SkeletalMeshComponent).get_editor_property("relative_location").z
    MISTO, NATOCENI = "{},{},{}".format(x0, y0, pata), "0,{},0".format(yaw0)
    POHYBY = s.HRA + "/Postava/Pohyby/"
    for j in ("A_Nastup", "BS_Rizeni", "BS_Hrac"):
        s.nacti(POHYBY + j)

    bp = s.blueprint(AUTA, "AC_Nastupovani", unreal.ActorComponent)
    s.promenne(bp, Ridic=unreal.Character, Stisk="Boolean", DrzenoNaposledy="Float", Stav="Integer", Cas="Float", CasPred="Float", Primo="Boolean",
               OdkudMisto="Vector", OdkudNatoceni="Rotator", UhelDveri="Float", Zatoceni="Float", Motor="Boolean", MotorCas="Float")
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
    dt = (tik, "DeltaSeconds")
    a = auto()
    vuz = (a, "AsWheeled Vehicle Pawn")
    pohyb = u("WheeledVehiclePawn.VehicleMovementComponent", self=vuz)
    hrac = u("GameplayStatics.GetPlayerController", PlayerIndex="0")
    ridic = u("self.Ridic")
    telo, chuze = u("Character.Mesh", self=ridic), u("Character.CharacterMovement", self=ridic)
    kde = u("Actor.GetTransform", self=vuz)
    smer_auta = g.fce("MakeRotator", Yaw=(g.fce("BreakRotator", InRot=u("Actor.K2_GetActorRotation", self=vuz)), "Yaw"))
    ted = u("KismetSystemLibrary.GetGameTimeInSeconds")
    cas = u("self.Cas")

    # Kousky, které se opakují
    dej = lambda **co: [u("set self." + k, **{k: v}) for k, v in co.items()]
    mensi = lambda x, y: g.fce("LessEqual_DoubleDouble", A=x, B=y)
    aspon = lambda x, y: g.fce("GreaterEqual_DoubleDouble", A=x, B=y)
    parkuj = lambda ano: u("ChaosVehicleMovementComponent.SetParked", self=pohyb, bParked=ano)
    prevezmi = lambda koho: u("Controller.Possess", self=hrac, InPawn=koho)
    naraz = lambda ano: u("Actor.SetActorEnableCollision", self=ridic, bNewActorEnableCollision=ano)
    odpoj = lambda: u("Actor.K2_DetachFromActor", self=ridic, LocationRule="KeepWorld", RotationRule="KeepWorld", ScaleRule="KeepWorld")
    prehraj = lambda co, dokola: u("SkeletalMeshComponent.PlayAnimation", self=telo, NewAnimToPlay=POHYBY + co, bLooping=dokola)
    nastup_od = lambda: [prehraj("A_Nastup", "false"), u("SkeletalMeshComponent.Stop", self=telo),
                         u("SkeletalMeshComponent.SetPosition", self=telo, InPos=cas, bFireNotifies="false")]
    v_aute = lambda bod: g.fce("TransformLocation", T=kde, Location=bod)
    zahraj = lambda co, sila: u("GameplayStatics.PlaySoundAtLocation", Sound=zvuk[co].get_path_name(), Location=v_aute("0,-95,80"), VolumeMultiplier=sila,
                                AttenuationSettings=zvuk["utlum"].get_path_name())

    def pohled(koho, doba):         # kamera plynule přejede jinam, zatímco se postava hýbe
        return u("PlayerController.SetViewTargetWithBlend", self=hrac, NewViewTarget=koho, BlendTime=doba, BlendFunc="VTBlend_EaseInOut",
                 BlendExp="2.0", bLockOutgoing="true")

    def prave(t, dolu=False):       # pohyb v tomhle snímku prošel okamžikem t
        pred = u("self.CasPred")
        return g.a_zaroven(aspon(pred, t), g.fce("Less_DoubleDouble", A=cas, B=t)) if dolu else \
            g.a_zaroven(g.fce("Less_DoubleDouble", A=pred, B=t), aspon(cas, t))

    def plno():                     # je vedle dveří zeď, strom nebo jiné auto?
        return u("KismetSystemLibrary.CapsuleTraceSingle", Start=v_aute("{},{},102".format(x0, y0)), End=v_aute("12,-135,102"), Radius="32.0",
                 HalfHeight="80.0", TraceChannel="TraceTypeQuery1", bTraceComplex="false", DrawDebugType="None", bIgnoreSelf="true")

    def posun(zacatek, novy_cas):   # postava, její pohyb i dveře podle jednoho času
        k = g.plynule(g.podil(cas, 0.0, 0.35))
        otevreno = g.minus(g.plynule(g.podil(cas, O1, O2)), g.plynule(g.podil(cas, Z1, Z2)))
        return g.rada(zacatek, *dej(Cas=novy_cas),
                      u("Actor.K2_SetActorRelativeLocation", self=ridic, bSweep="false", bTeleport="true",
                        NewRelativeLocation=g.fce("VLerp", A=u("self.OdkudMisto"), B=MISTO, Alpha=k)),
                      u("Actor.K2_SetActorRelativeRotation", self=ridic, bSweep="false", bTeleport="true",
                        NewRelativeRotation=g.fce("RLerp", A=u("self.OdkudNatoceni"), B=NATOCENI, Alpha=k, bShortestPath="true")),
                      u("SkeletalMeshComponent.SetPosition", self=telo, InPos=cas, bFireNotifies="false"),
                      *dej(UhelDveri=g.vyber(u("self.Primo"), 0.0, g.krat(otevreno, N["otevreno"]))))

    # Stisk platí jen jednou: klávesa musí být nejdřív aspoň chvilku puštěná, jinak by se při podržení nastupovalo pořád dokola.
    # Krátké ťuknutí se může celé vejít mezi dva snímky, proto se ptá na držení i na stisk.
    drzi = None
    for klavesa in ("E", "Gamepad_FaceButton_Top"):
        for dotaz in ("IsInputKeyDown", "WasInputKeyJustPressed"):
            ano = u("PlayerController." + dotaz, self=hrac, Key=klavesa)
            drzi = g.nebo(drzi, ano) if drzi else ano
    novy = g.a_zaroven(drzi, g.vetsi(g.minus(ted, u("self.DrzenoNaposledy")), 0.25))
    stisk = u("self.Stisk")
    je = {n: g.kdyz(g.fce("EqualEqual_IntInt", A=u("self.Stav"), B=n)) for n in (3, 2, 4, 1)}
    g.rada(tik, a, *dej(Stisk=novy, DrzenoNaposledy=g.vyber(drzi, ted, u("self.DrzenoNaposledy")), CasPred=cas), je[3])
    for n, dalsi in ((3, 2), (2, 4), (4, 1)):
        g.rada((je[n], "else"), je[dalsi])

    # --- 0: pěšky u auta
    postava = u("cast Character", Object=u("Controller.K2_GetPawn", self=hrac))
    clovek = (postava, "AsCharacter")
    blizko = g.kdyz(g.fce("InRange_FloatFloat", Value=u("Actor.GetDistanceTo", self=clovek, OtherActor=vuz), Min="0.0", Max="330.0"))
    napoveda = u("KismetSystemLibrary.PrintString", InString="E: nastoupit / vystoupit", bPrintToScreen="true", bPrintToLog="false",
                 Duration="0.1", Key="nastup")
    volny = g.fce("Not_PreBool", A=u("Controller.IsMoveInputIgnored", self=hrac))       # když ho nemá v práci jiné auto
    chce_dovnitr = g.kdyz(g.a_zaroven(stisk, volny))
    zkus0 = plno()
    obsazeno0 = g.kdyz((zkus0, "ReturnValue"))
    g.rada((je[1], "else"), postava, blizko, napoveda, chce_dovnitr, *dej(Ridic=clovek),
           u("Controller.SetIgnoreMoveInput", self=hrac, bNewMoveInput="true"), zkus0, obsazeno0)
    g.rada((obsazeno0, "else"), *dej(Cas=0.0, Stav=1))

    # --- 1: cesta ke dveřím řidiče, v souřadnicích auta (cm). Kolem auta se jde přes jeho rohy, druhé E cestu zruší.
    P = g.fce("BreakVector", InVec=g.fce("InverseTransformLocation", T=kde, Location=u("Actor.K2_GetActorLocation", self=ridic)))
    x, y = (P, "X"), (P, "Y")
    za_rohem = aspon(g.fce("Abs", A=x), 255.0)
    vlevo = mensi(y, g.vyber(za_rohem, -125.0, -100.0))
    u_boku = g.a_zaroven(g.vetsi(y, 100.0), g.fce("Not_PreBool", A=za_rohem))
    cil_x = g.vyber(vlevo, x0, g.vyber(g.vetsi(x, 45.0), 275.0, -275.0))
    cil_y = g.vyber(vlevo, y0, g.vyber(u_boku, g.fce("FMax", A=y, B=135.0), -150.0))
    dalka = g.fce("VSizeXY", A=g.fce("MakeVector", X=g.minus(x0, x), Y=g.minus(y0, y)))
    smer = g.fce("Normal", A=g.fce("TransformDirection", T=kde, Direction=g.fce("MakeVector", X=g.minus(cil_x, x), Y=g.minus(cil_y, y))))
    zrusit, u_dveri, dlouho = g.kdyz(stisk), g.kdyz(mensi(dalka, 15.0)), g.kdyz(g.vetsi(cas, 4.5))
    g.rada((je[1], "then"), *dej(Cas=g.plus(cas, dt)), zrusit)
    g.rada((zrusit, "then"), u("Controller.ResetIgnoreMoveInput", self=hrac), *dej(Stav=0))
    g.rada((zrusit, "else"), u_dveri)
    g.rada((u_dveri, "else"), dlouho)
    g.rada((dlouho, "else"), u("Pawn.AddMovementInput", self=ridic, WorldDirection=smer, bForce="true",
                               ScaleValue=g.fce("FClamp", Value=g.krat(dalka, 1 / 90), Min="0.3", Max="1.0")))
    # Když u dveří není místo nebo se k nim postava nedostane, sedne si rovnou a dveře zůstanou zavřené.
    rovnou = g.rada([(obsazeno0, "then"), (dlouho, "then")], *dej(Primo="true", Cas=2.40))
    dvermi = g.rada((u_dveri, "then"), *dej(Primo="false", Cas=0.0))
    g.rada([rovnou, dvermi], *dej(Stav=2), u("MovementComponent.StopMovementImmediately", self=chuze), u("CharacterMovementComponent.DisableMovement", self=chuze),
           naraz("false"), u("Actor.K2_AttachToActor", self=ridic, ParentActor=vuz, LocationRule="KeepWorld", RotationRule="KeepWorld", ScaleRule="KeepWorld",
                             bWeldSimulatedBodies="false"),
           *dej(OdkudMisto=g.fce("InverseTransformLocation", T=kde, Location=u("Actor.K2_GetActorLocation", self=ridic)),
                OdkudNatoceni=g.fce("InverseTransformRotation", T=kde, Rotation=u("Actor.K2_GetActorRotation", self=ridic))),
           *nastup_od(), pohled(vuz, 1.6))

    # --- 2: nastupuje. Startér se ozve při zavírání dveří, motor chytne právě ve chvíli, kdy se dá jet.
    dal = posun((je[2], "then"), g.fce("FMin", A=g.plus(cas, dt), B=DELKA))
    dal = g.jen_kdyz(dal, prave(O1 - 0.07), zahraj("S_DvereOtevrit", 1.2))
    dal = g.jen_kdyz(dal, prave(DELKA - 0.55), *dej(Motor="true", MotorCas=ted))
    dal = g.jen_kdyz(dal, prave(Z2 - 0.06), zahraj("S_DvereZavrit", 1.0))
    g.jen_kdyz(dal, aspon(cas, DELKA), *dej(Stav=3), prehraj("BS_Rizeni", "true"), u("Controller.ResetIgnoreMoveInput", self=hrac), parkuj("false"), prevezmi(vuz))

    # --- 3: řídí. Ruce jdou s volantem, vystoupit jde skoro na místě.
    prehravac = u("cast AnimSingleNodeInstance", Object=u("SkeletalMeshComponent.GetAnimInstance", self=telo))
    ruce = u("AnimSingleNodeInstance.SetBlendSpacePosition", self=(prehravac, "AsAnim Single Node Instance"), InPosition=g.fce("MakeVector", X=u("self.Zatoceni")))
    g.rada((je[3], "then"), prehravac, ruce)
    rychlost = u("ChaosVehicleMovementComponent.GetForwardSpeed", self=pohyb)
    chce_ven = g.kdyz(g.a_zaroven(stisk, g.fce("InRange_FloatFloat", Value=rychlost, Min="-400.0", Max="400.0")))
    zkus3 = plno()
    obsazeno3 = g.kdyz((zkus3, "ReturnValue"))
    g.rada([ruce, (prehravac, "CastFailed")], chce_ven, *dej(Motor="false"), parkuj("true"), zkus3, obsazeno3)
    # Postavu hráč dostane hned, aby už neovládal auto, pohled ale zůstane u auta, dokud nevyleze.
    g.rada((obsazeno3, "else"), *dej(Stav=4, Primo="false", Cas=DELKA, OdkudMisto=MISTO, OdkudNatoceni=NATOCENI), *nastup_od(), prevezmi(ridic),
           u("Controller.SetIgnoreMoveInput", self=hrac, bNewMoveInput="true"), pohled(vuz, 0.0))

    # --- 4: vystupuje, stejný pohyb pozpátku
    dal = posun((je[4], "then"), g.fce("FMax", A=g.minus(cas, g.krat(dt, 1.15)), B=0.0))
    dal = g.jen_kdyz(dal, prave(Z2 + 0.07, True), zahraj("S_DvereOtevrit", 1.2))
    dal = g.jen_kdyz(dal, prave(0.95, True), u("Controller.SetControlRotation", self=hrac, NewRotation=smer_auta), pohled(ridic, 0.8))
    dal = g.jen_kdyz(dal, prave(O1 + 0.06, True), zahraj("S_DvereZavrit", 1.0))
    venku = g.kdyz(mensi(cas, 0.0))
    rovne = g.fce("MakeRotator", Yaw=(g.fce("BreakRotator", InRot=u("Actor.K2_GetActorRotation", self=ridic)), "Yaw"))
    g.rada(dal, venku)
    dvermi = g.rada((venku, "then"), odpoj(), naraz("true"), u("Actor.K2_TeleportTo", self=ridic, DestRotation=rovne, DestLocation=g.fce(
        "Add_VectorVector", A=u("Actor.K2_GetActorLocation", self=ridic), B="0,0,1")))

    # Když vedle dveří není místo, postaví se vpravo, a když nejde ani to, vlevo nebo nad auto.
    zkus = [u("Actor.K2_TeleportTo", self=ridic, DestRotation=smer_auta, DestLocation=v_aute(m)) for m in ("0,165,105", "0,-165,105", "0,0,260")]
    vyslo = [g.kdyz((n, "ReturnValue")) for n in zkus[:2]]
    g.rada((obsazeno3, "then"), odpoj(), naraz("true"), zkus[0], vyslo[0])
    g.rada((vyslo[0], "else"), zkus[1], vyslo[1])
    g.rada((vyslo[1], "else"), zkus[2])
    jinudy = g.rada([(vyslo[0], "then"), (vyslo[1], "then"), zkus[2]], prevezmi(ridic), u("Controller.SetControlRotation", self=hrac, NewRotation=smer_auta))
    g.rada([dvermi, jinudy], u("CharacterMovementComponent.SetMovementMode", self=chuze, NewMovementMode="MOVE_Falling"), prehraj("BS_Hrac", "true"),
           *dej(Stav=0, UhelDveri=0.0), u("Controller.ResetIgnoreMoveInput", self=hrac))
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


def postav_auto(modely, sloty, predni, zadni, soucast, zvuk):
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
    mista = ze_souboru(MODELY, "mista.json")
    doprava = lambda m: (m[0], -m[1], m[2])         # v Blenderu je Y doleva, v Unrealu doprava
    naraz = [("Karoserie", "SM_Radbuza", (0, 0, 0), 0.0), ("Svetla", "SM_Radbuza_Svetla", (0, 0, 0), 0.0), ("Skla", "SM_Radbuza_Skla", (0, 0, 0), 0.0),
             ("Volant", "SM_Radbuza_Volant", doprava(mista["volant"]), 0.0), ("Dvere", "SM_Radbuza_Dvere", doprava(mista["pant"]), 0.0),
             ("SkloDveri", "SM_Radbuza_DvereSklo", (0, 0, 0), 0.0)]
    # Kolo má vnější stranu vpravo, na levé straně auta se proto otočí o půl kruhu.
    naraz += [(k, "SM_Radbuza_Kolo", (x, y, 31.0), 180.0 if y < 0 else 0.0) for k, (x, y) in MISTA_KOL.items()]
    for jmeno, model, misto, otoceni in naraz:
        dil = s.cast(bp, unreal.StaticMeshComponent, jmeno, "Dvere" if jmeno == "SkloDveri" else koren, static_mesh=modely[model], relative_location=unreal.Vector(*misto),
                     relative_rotation=unreal.Rotator(roll=0, pitch=0, yaw=otoceni))
        dil.set_collision_profile_name("NoCollision")       # naráží jen kolizní tvar, ne každý šroubek
    for jmeno, z in [("Motor_{}".format(o), zvuk["S_Motor_{}".format(o)]) for o in ZVUK_OTACKY] + [("Starter", zvuk["S_Startovani"])]:
        s.cast(bp, unreal.AudioComponent, jmeno, koren, sound=z, attenuation_settings=zvuk["utlum"], relative_location=unreal.Vector(130, 0, 60),
               auto_activate=False, enable_low_pass_filter=jmeno != "Starter", low_pass_filter_frequency=9000.0)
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
               MotorHraje="Boolean", MaSvitit="Boolean", Nabeh="Float", OtackyZvuku="Float", PlynZvuku="Float",
               MatZadni=unreal.MaterialInstanceDynamic, MatPredni=unreal.MaterialInstanceDynamic)
    logika(bp, sloty, mista["volant_sklon"])
    return s.uloz(bp)


def logika(bp, sloty, sklon_volantu):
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
    g.rada(e, mat[0], u("set self.MatZadni", MatZadni=(mat[0], "ReturnValue")), mat[1], u("set self.MatPredni", MatPredni=(mat[1], "ReturnValue")),
           u("MaterialInstanceDynamic.SetScalarParameterValue", self=u("self.MatPredni"), ParameterName="JenVpredu", Value="1.0"))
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

    # Volant a s ním i ruce řidiče se točí podle skutečného vytočení předních kol. Dveře otevírá AC_Nastupovani.
    dt, soucast = (e, "DeltaSeconds"), u("self.Nastupovani")
    z_auta = lambda jmeno: u("{}/AC_Nastupovani.{}".format(AUTA, jmeno), self=soucast)
    vytoceni = g.krat(g.plus(*[u("ChaosVehicleWheel.GetSteerAngle", self=k) for k in kolo[:2]]), 0.5 / KOLA_VPREDU["max_steer_angle"])
    zatoc = u("set {}/AC_Nastupovani.Zatoceni".format(AUTA), self=soucast, Zatoceni=g.fce(
        "FInterpTo", Current=z_auta("Zatoceni"), Target=g.fce("FClamp", Value=vytoceni, Min="-1.0", Max="1.0"), DeltaTime=dt, InterpSpeed="10.0"))
    volant = u("SceneComponent.K2_SetRelativeRotation", self=u("self.Volant"), NewRotation=g.fce(
        "MakeRotator", Pitch=-sklon_volantu, Roll=g.krat(z_auta("Zatoceni"), ze_souboru(VYSTUP, "postava", "nastup.json")["volant"])))
    dvere = u("SceneComponent.K2_SetRelativeRotation", self=u("self.Dvere"), NewRotation=g.fce("MakeRotator", Yaw=z_auta("UhelDveri")))
    g.rada(kresli[-1], zatoc, volant, dvere)

    rychlost = u(M + "GetForwardSpeed", self=pohyb)
    pedal = u(M + "GetBrakeInput", self=pohyb)
    brzdi = g.fce("BooleanOR", A=u(M + "GetHandbrakeInput", self=pohyb), B=g.fce("BooleanAND", A=g.vetsi((pedal, "ReturnValue"), 0.05), B=g.vetsi(rychlost, 20.0)))
    ridi = g.fce("EqualEqual_IntInt", A=z_auta("Stav"), B="3")
    lampy, denni = g.denni("Lampy"), g.denni("Den")         # v noci se oko přizpůsobí tmě, silná světla by zbělala
    podle = lambda den, noc: g.fce("Lerp", A=noc, B=den, Alpha=denni)
    zadni = u("MaterialInstanceDynamic.SetScalarParameterValue", self=u("self.MatZadni"), ParameterName="Svit",
              Value=g.fce("SelectFloat", A=podle(25.0, 2.2), B=g.fce("SelectFloat", A=podle(3.0, 0.5), B=podle(0.3, 0.0), bPickA=sviti()), bPickA=g.a_zaroven(ridi, brzdi)))
    g.rada([dvere, (jsou, "else")], pedal, lampy, denni, zadni)
    po_zvuku = zvuk_motoru(g, zadni, dt, pohyb, vuz, z_auta)

    # Kamera se po dvou vteřinách bez myši za jízdy vrátí za auto.
    klid = g.fce("BooleanAND", A=g.vetsi(g.minus(u("KismetSystemLibrary.GetGameTimeInSeconds"), u("self.KameraCas")), 2.0),
                 B=g.vetsi(g.fce("Abs", A=rychlost), 250.0))
    vrat = g.kdyz(klid)
    yaw0 = u("set self.KameraYaw", KameraYaw=g.fce("FInterpTo", Current=g.fce("NormalizeAxis", Angle=u("self.KameraYaw")), Target="0.0", DeltaTime=dt, InterpSpeed="2.5"))
    pitch0 = u("set self.KameraPitch", KameraPitch=g.fce("FInterpTo", Current=u("self.KameraPitch"), Target="0.0", DeltaTime=dt, InterpSpeed="2.5"))
    natoc = u("SceneComponent.K2_SetRelativeRotation", self=u("self.Rameno"), NewRotation=g.fce("MakeRotator", Pitch=u("self.KameraPitch"), Yaw=u("self.KameraYaw")))
    g.rada(po_zvuku, vrat, yaw0, pitch0, natoc)
    s.T.connect_pins(g.vyvod(vrat, "else", False), g.vyvod(natoc, "execute", True))

    # Když leží na střeše nebo na boku déle než tři vteřiny, postaví se na kola. Totéž udělá klávesa Backspace.
    lezi = g.fce("Less_DoubleDouble", A=(g.fce("BreakVector", InVec=u("Actor.GetActorUpVector")), "Z"), B="0.25")
    cas = u("set self.NaStrese", NaStrese=g.fce("SelectFloat", A=g.plus(u("self.NaStrese"), dt), B="0.0", bPickA=lezi))
    dlouho = g.kdyz(g.vetsi(u("self.NaStrese"), 3.0))
    postav = u("Actor.K2_SetActorLocationAndRotation", NewLocation=g.fce("Add_VectorVector", A=u("Actor.K2_GetActorLocation"), B="0,0,90"),
               NewRotation=g.fce("MakeRotator", Yaw=(g.fce("BreakRotator", InRot=u("Actor.K2_GetActorRotation")), "Yaw")), bSweep="false", bTeleport="true")
    # Po setmění si řidič rozsvítí sám a při vystoupení zhasne. Klávesa L mezitím světla přepíná dál.
    tma = g.a_zaroven(g.vetsi(lampy, 0.5), ridi)
    zmena = g.kdyz(g.fce("NotEqual_BoolBool", A=tma, B=u("self.MaSvitit")))
    rozsvit = g.rada((zmena, "then"), u("set self.MaSvitit", MaSvitit=tma),
                     *[u("SceneComponent.SetVisibility", self=u("self." + k), bNewVisibility=u("self.MaSvitit")) for k in ("Reflektor_L", "Reflektor_P")],
                     u("MaterialInstanceDynamic.SetScalarParameterValue", self=u("self.MatPredni"), ParameterName="Svit",
                       Value=g.fce("SelectFloat", A="12.0", B="0.0", bPickA=u("self.MaSvitit"))))
    g.rada(natoc, zmena)
    g.rada([rozsvit, (zmena, "else")], cas, dlouho, postav, u("PrimitiveComponent.SetPhysicsLinearVelocity", self=u("self.Mesh"), NewVel="0,0,0"),
           u("PrimitiveComponent.SetPhysicsAngularVelocityInDegrees", self=u("self.Mesh"), NewAngVel="0,0,0"), u("set self.NaStrese", NaStrese="0.0"))
    e = g.akce(a["Prevratit"])
    s.T.connect_pins(g.vyvod(e, "Started", False), g.vyvod(postav, "execute", True))
    g.hotovo(zapis)


# ---------------------------------------------------------------- zvuk

def zvuky():
    slozka = CIL + "/Zvuky"
    hotove = {j: s.importuj_zvuk(os.path.join(ZVUKY, j + ".wav"), slozka, j, j.startswith("S_Motor"))
              for j in ["S_Motor_{}".format(o) for o in ZVUK_OTACKY] + ["S_Startovani", "S_Vypnuti", "S_DvereOtevrit", "S_DvereZavrit"]}
    utlum = s.asset(slozka, "SA_Auto", unreal.SoundAttenuation, unreal.SoundAttenuationFactory())
    n = utlum.get_editor_property("attenuation")        # do osmi metrů naplno, pak se vzdáleností slábne
    s.nastav(n, dict(attenuation_shape=unreal.AttenuationShape.SPHERE, attenuation_shape_extents=unreal.Vector(800, 0, 0), falloff_distance=7000.0,
                     distance_algorithm=unreal.AttenuationDistanceModel.NATURAL_SOUND, d_b_attenuation_at_max=-60.0))
    utlum.set_editor_property("attenuation", n)
    hotove["utlum"] = s.uloz(utlum)
    return hotove


def zvuk_motoru(g, zacatek, dt, pohyb, vuz, z_auta):
    """Čtyři smyčky motoru se prolínají podle otáček, stejně jako v ukázce z auta/zvuky.py. Startér je zvlášť."""
    u, A = g.uzel, "AudioComponent."
    smycky = [u("self.Motor_{}".format(o)) for o in ZVUK_OTACKY]
    starter, bezi, nabeh, otacky, plyn = z_auta("Motor"), u("self.MotorHraje"), u("self.Nabeh"), u("self.OtackyZvuku"), u("self.PlynZvuku")
    komponenta = u("self.Starter")
    zmena = g.kdyz(g.fce("NotEqual_BoolBool", A=starter, B=bezi))
    nastartovat = g.kdyz(starter)
    g.rada(zacatek, zmena)
    g.rada((zmena, "then"), u("set self.MotorHraje", MotorHraje=starter), nastartovat)
    start = g.rada((nastartovat, "then"), u(A + "SetVolumeMultiplier", self=komponenta, NewVolumeMultiplier="0.9"), u(A + "Play", self=komponenta),
                   u("set self.Nabeh", Nabeh="0.0"), u("set self.OtackyZvuku", OtackyZvuku="850.0"), u("set self.PlynZvuku", PlynZvuku="0.0"),
                   *[n for k in smycky for n in (u(A + "SetVolumeMultiplier", self=k, NewVolumeMultiplier="0.0"), u(A + "Play", self=k))])
    konec = g.rada((nastartovat, "else"), u(A + "Stop", self=komponenta), u(
        "GameplayStatics.PlaySoundAtLocation", Sound=CIL + "/Zvuky/S_Vypnuti", Location=u("SceneComponent.K2_GetComponentLocation", self=komponenta),
        VolumeMultiplier="0.8", AttenuationSettings=CIL + "/Zvuky/SA_Auto"))
    hraje = g.kdyz(g.nebo(bezi, g.vetsi(nabeh, 0.0)))
    g.rada([start, konec, (zmena, "else")], hraje)

    # Smyčky převezmou zvuk od startéru, až motor běží, a když hráč hned přidá plyn, ještě dřív.
    pedal = u("ChaosVehicleMovementComponent.GetThrottleInput", self=pohyb)
    od_startu = g.minus(u("KismetSystemLibrary.GetGameTimeInSeconds"), z_auta("MotorCas"))
    uz = g.a_zaroven(bezi, g.nebo(g.vetsi(od_startu, 1.35), g.a_zaroven(g.vetsi(od_startu, 0.60), g.vetsi((pedal, "ReturnValue"), 0.05))))
    # Stojící auto fyzika uspí i s posledními otáčkami, bez plynu proto zní volnoběh.
    stoji = g.a_zaroven(g.fce("Less_DoubleDouble", A=g.fce("Abs", A=u("ChaosVehicleMovementComponent.GetForwardSpeed", self=pohyb)), B=20.0),
                        g.fce("LessEqual_DoubleDouble", A=(pedal, "ReturnValue"), B=0.05))
    skutecne = g.vyber(stoji, 850.0, g.fce("FMax", A=u(
        "ChaosWheeledVehicleMovementComponent.GetEngineRotationSpeed", self=(vuz, "AsChaos Wheeled Vehicle Movement Component")), B=850.0))
    blizi_se = lambda co, kam, jak: g.fce("FInterpTo", Current=co, Target=kam, DeltaTime=dt, InterpSpeed=jak)
    n = g.rada((hraje, "then"), pedal,
               u("set self.Nabeh", Nabeh=g.fce("FInterpTo_Constant", Current=nabeh, Target=g.vyber(uz, 1.0, 0.0), DeltaTime=dt, InterpSpeed="4.0")),
               u("set self.OtackyZvuku", OtackyZvuku=blizi_se(otacky, skutecne, 12.0)),
               u("set self.PlynZvuku", PlynZvuku=blizi_se(plyn, (pedal, "ReturnValue"), 8.0)),
               u(A + "SetVolumeMultiplier", self=komponenta, NewVolumeMultiplier=g.krat(g.minus(1.0, nabeh), 0.9)))
    log = g.fce("Loge", A=otacky)
    celkem = g.krat(g.krat(g.fce("MapRangeClamped", Value=otacky, InRangeA=850.0, InRangeB=6000.0, OutRangeA=0.8, OutRangeB=1.6),
                           g.plus(0.6, g.krat(plyn, 0.4))), nabeh)
    vysky = g.plus(2500.0, g.plus(g.krat(plyn, 7000.0), g.krat(g.podil(otacky, 850.0, 6000.0), 5000.0)))        # bez plynu zní motor tlumeně
    for i, (k, o) in enumerate(zip(smycky, ZVUK_OTACKY)):
        nahoru = g.podil(log, math.log(ZVUK_OTACKY[i - 1]), math.log(o)) if i else 1.0
        dolu = g.minus(1.0, g.podil(log, math.log(o), math.log(ZVUK_OTACKY[i + 1]))) if i + 1 < len(ZVUK_OTACKY) else 1.0
        n = g.rada(n, u(A + "SetVolumeMultiplier", self=k, NewVolumeMultiplier=g.krat(g.fce("Sqrt", A=g.fce("FMin", A=nahoru, B=dolu)), celkem)),
                   u(A + "SetPitchMultiplier", self=k, NewPitchMultiplier=g.krat(otacky, 1 / o)),
                   u(A + "SetLowPassFilterFrequency", self=k, InLowPassFilterFrequency=vysky))
    ticho = g.jen_kdyz(n, g.a_zaroven(g.fce("Not_PreBool", A=bezi), g.fce("LessEqual_DoubleDouble", A=nabeh, B=0.0)),
                       *[u(A + "Stop", self=k) for k in smycky])
    return ticho + [(hraje, "else")]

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
    modely = {j: s.importuj_model(os.path.join(MODELY, j + ".fbx"), CIL, j) for j in (
        "SM_Radbuza", "SM_Radbuza_Dvere", "SM_Radbuza_Skla", "SM_Radbuza_DvereSklo", "SM_Radbuza_Svetla", "SM_Radbuza_Volant", "SM_Radbuza_Kolo")}
    for j in ("SM_Radbuza_Skla", "SM_Radbuza_DvereSklo"):
        s.bez_nanite(modely[j])
    s.zkontroluj_rozmery(modely["SM_Radbuza"], [-220.0, -87.5, 15.9, 216.1, 101.4, 171.5], zapis)       # levé zrcátko je na dveřích
    s.zkontroluj_rozmery(modely["SM_Radbuza_Kolo"], [-31.1, -9.9, -31.1, 31.1, 9.9, 31.1], zapis)
    sloty = {j: obarvi(m, laky) for j, m in modely.items()}["SM_Radbuza_Svetla"]
    modely["SKM_Radbuza"] = s.importuj_postavu(os.path.join(MODELY, "SKM_Radbuza.fbx"), CIL, "SKM_Radbuza")
    zkontroluj_kostru(modely["SKM_Radbuza"])
    kolizni_tvar(modely["SKM_Radbuza"])
    predni, zadni = kola()
    zvuk = zvuky()
    bp = postav_auto(modely, sloty, predni, zadni, nastupovani(zvuk), zvuk)
    zapis("Auto je postavené: " + bp.get_path_name())
    do_mapy(bp, mista)


zapis.spust(hlavni, "Auto je hotové.", "Auto se nepodařilo dokončit.")
