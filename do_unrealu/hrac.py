"""Postaví v Unreal Engine 5.9 hráče: vlastní postavu s pohyby, ovládání, kameru, ukazatel rychlosti a pravidla hry.

Spouští se uvnitř editoru stejně jako importuj.py, a to po něm. Potřebuje modely ve vystup/postava, které vyrobí
postava/clovek.py v Blenderu, a obrázek vystup/auta/T_Ukazatel.png z auta/ukazatel.py. Dá se pouštět opakovaně.
"""
import importlib
import os
import re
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

KOREN = os.path.dirname(_TADY)
MODELY = os.path.join(KOREN, "vystup", "postava")
CIL = s.HRA + "/Postava"
PRAVIDLA = s.HRA + "/Hra"
zapis = s.Zprava("hráč", os.path.join(_TADY, "posledni_hrac.txt"))

VYSKA, POLOMER = 184.0, 35.0      # válec, kterým postava naráží (cm)
CHUZE, BEH = 150.0, 500.0         # cm/s, pro stejné rychlosti jsou spočítané kroky v postava/clovek.py
POHYB = dict(max_walk_speed=BEH, max_acceleration=1500.0, braking_deceleration_walking=1800.0, ground_friction=8.0, min_analog_walk_speed=20.0,
             jump_z_velocity=430.0, air_control=0.3, max_step_height=45.0, orient_rotation_to_movement=True,
             rotation_rate=unreal.Rotator(roll=0, pitch=0, yaw=540.0),
             push_force_factor=40000.0, initial_push_force_factor=60.0)       # odkopne úlomky, ale neodsune celou lavici
RIZENI = {"A_RizeniVlevo": -1.0, "A_RizeniPulVlevo": -0.5, "A_RizeniRovne": 0.0, "A_RizeniPulVpravo": 0.5, "A_RizeniVpravo": 1.0}    # natočení volantu
KAMERA = dict(target_arm_length=370.0, socket_offset=unreal.Vector(0, 30, 45), use_pawn_control_rotation=True, enable_camera_lag=True,
              camera_lag_speed=14.0, probe_size=12.0)

LATKY = {       # látka: (barva, drsnost, obrázky, opakování na 10 cm, hrbolatost)
    "Kuze": ((0.52, 0.29, 0.20), 0.48, "Kuze", 1.0, 0.35), "Rty": ((0.40, 0.16, 0.135), 0.42, "Kuze", 1.0, 0.3),
    "Vlasy": ((0.045, 0.026, 0.016), 0.55, "Kuze", 0.7, 0.2), "Mikina": ((0.42, 0.205, 0.030), 0.92, "Uplet", 0.6, 0.7),
    "Lem": ((0.33, 0.158, 0.022), 0.92, "Uplet", 0.6, 0.7), "Dziny": ((0.026, 0.044, 0.088), 0.86, "Dzinovina", 1.0, 0.8),
    "Boty": ((0.60, 0.59, 0.56), 0.62, "Uplet", 1.4, 0.25), "Podrazka": ((0.72, 0.71, 0.67), 0.7, "Kuze", 0.5, 0.3),
    "Belmo": ((0.72, 0.70, 0.67), 0.18, "Kuze", 1.0, 0.0), "Duhovka": ((0.06, 0.13, 0.16), 0.12, "Kuze", 1.0, 0.0),
    "Zornice": ((0.004, 0.004, 0.004), 0.08, "Kuze", 1.0, 0.0)}


# ---------------------------------------------------------------- model, látky a pohyby

def latky():
    obrazky = {}
    for j in ("Uplet", "Dzinovina", "Kuze"):
        for konec, druh in (("D", "data"), ("N", "normala")):
            jmeno = "T_{}_{}".format(j, konec)
            obrazky[j, konec] = s.importuj_obrazek(os.path.join(MODELY, jmeno + ".png"), CIL + "/Latky", jmeno, druh)
    vzory = {}
    for jmeno, kuze in (("M_Latka", False), ("M_Kuze", True)):
        m = s.Material(CIL + "/Latky", jmeno)
        uv = m.krat(m.uzel("TextureCoordinate"), m.cislo("Opakovani", 1.0))
        odstin = m.obrazek("Odstin", obrazky["Uplet", "D"], uv, "Masks")
        normala = m.obrazek("Normala", obrazky["Uplet", "N"], uv, "Normal")
        m.vystup(m.krat(m.krat(m.barva("Barva"), (odstin, "R")), 2.0), "BASE_COLOR")
        m.vystup(m.cislo("Drsnost", 0.8), "ROUGHNESS")
        m.vystup(m.uzel("Constant", r=0.35), "SPECULAR")
        rovna = m.uzel("Constant3Vector", constant=unreal.LinearColor(0, 0, 1, 1))
        smes = m.uzel("LinearInterpolate")
        m.spoj(rovna, smes, "A")
        m.spoj((normala, "RGB"), smes, "B")
        m.spoj(m.cislo("Hrbolatost", 1.0), smes, "Alpha")
        m.vystup(smes, "NORMAL")
        hodnoty = dict(used_with_skeletal_mesh=True)
        if kuze:        # světlo se v kůži trochu rozptýlí
            hodnoty["shading_model"] = unreal.MaterialShadingModel.MSM_SUBSURFACE_PROFILE
        vzory[kuze] = m.hotovo(**hodnoty)
    return {jmeno: s.odstin(CIL + "/Latky", "MI_" + jmeno, vzory[jmeno in ("Kuze", "Rty")],
                            dict(Drsnost=drsnost, Opakovani=opakovani, Hrbolatost=hrbolatost), dict(Barva=barva),
                            dict(Odstin=obrazky[obr, "D"], Normala=obrazky[obr, "N"]))
            for jmeno, (barva, drsnost, obr, opakovani, hrbolatost) in LATKY.items()}


def postava():
    model = s.importuj_postavu(os.path.join(MODELY, "SKM_Hrac.fbx"), CIL, "SKM_Hrac")
    s.zkontroluj_rozmery(model, [-17.3, -50.6, 0.0, 18.7, 50.6, 182.3], zapis, 3.0)
    materialy, seznam = latky(), model.get_editor_property("materials")
    for i in range(len(seznam)):
        jmeno = str(seznam[i].get_editor_property("material_slot_name"))
        if jmeno not in materialy:
            raise s.Chyba("Postava má neznámou látku {}.".format(jmeno))
        m = seznam[i]
        m.set_editor_property("material_interface", materialy[jmeno])
        seznam[i] = m
    model.set_editor_property("materials", seznam)
    s.uloz(model)
    kostra = model.get_editor_property("skeleton")
    s.uloz(kostra)
    if model.get_editor_property("physics_asset"):
        s.uloz(model.get_editor_property("physics_asset"))
    pohyby = {j: s.importuj_pohyb(os.path.join(MODELY, j + ".fbx"), CIL + "/Pohyby", j, kostra)
              for j in ("A_Stani", "A_Chuze", "A_Beh", "A_SkokNahoru", "A_SkokDolu", "A_Nastup", *RIZENI)}
    for jmeno, delka in (("A_Stani", 4.0), ("A_Chuze", 0.95), ("A_Beh", 2 / 3), ("A_Nastup", 3.0)):
        mam = pohyby[jmeno].get_play_length()
        if abs(mam - delka) > 0.02:
            raise s.Chyba("Pohyb {} trvá {:.2f} s místo {:.2f} s.".format(jmeno, mam, delka))

    # Prostor pohybů: vodorovně rychlost, svisle 1 = letí nahoru, 0 = stojí na zemi, -1 = padá.
    tovarna = unreal.BlendSpaceFactoryNew()
    s.nastav(tovarna, dict(target_skeleton=kostra, preview_skeletal_mesh=model))
    bs = s.asset(CIL + "/Pohyby", "BS_Hrac", unreal.BlendSpace, tovarna)
    c = unreal.BlendSpaceScriptingLibrary.get_controller(bs)
    c.clear_samples()
    for i, (jmeno, od, do, dilku) in enumerate((("Rychlost", 0.0, BEH, 10), ("Vzduch", -1.0, 1.0, 2))):
        if not c.set_axis_parameter(i, unreal.BlendParameter(display_name=jmeno, min=od, max=do, grid_num=dilku)):
            raise s.Chyba("Nejde nastavit osu {}.".format(jmeno))
    for jmeno, x, y in (("A_Stani", 0, 0), ("A_Chuze", CHUZE, 0), ("A_Beh", BEH, 0), ("A_SkokNahoru", 0, 1), ("A_SkokNahoru", BEH, 1),
                        ("A_SkokDolu", 0, -1), ("A_SkokDolu", BEH, -1)):
        if c.add_animation_sample(pohyby[jmeno], unreal.Vector(x, y, 0)) < 0:
            raise s.Chyba("Pohyb {} nejde přidat.".format(jmeno))
    s.uloz(bs)

    # Za volantem: ruce drží volant a jdou s ním od plného levého po plné pravé zatočení.
    tovarna = unreal.BlendSpaceFactory1D()
    s.nastav(tovarna, dict(target_skeleton=kostra, preview_skeletal_mesh=model))
    sed = s.asset(CIL + "/Pohyby", "BS_Rizeni", unreal.BlendSpace1D, tovarna)
    c = unreal.BlendSpaceScriptingLibrary.get_controller(sed)
    c.clear_samples()
    if not c.set_axis_parameter(0, unreal.BlendParameter(display_name="Volant", min=-1.0, max=1.0, grid_num=4)):
        raise s.Chyba("Nejde nastavit osu volantu.")
    for jmeno, x in RIZENI.items():
        if c.add_animation_sample(pohyby[jmeno], unreal.Vector(x, 0, 0)) < 0:
            raise s.Chyba("Pohyb {} nejde přidat.".format(jmeno))
    s.uloz(sed)
    zapis("Postava má {} kostí a pohyby: stání, chůze, běh, skok, nastupování a řízení.".format(len(kostra.get_editor_property("bone_tree"))))
    return model, bs


# ---------------------------------------------------------------- ovládání

def ovladani():
    a = {"Pohyb": s.akce("Pohyb", "AXIS2D"), "Pohled": s.akce("Pohled", "AXIS2D"), "Skok": s.akce("Skok", "BOOLEAN"), "Krokem": s.akce("Krokem", "BOOLEAN")}
    pohled = [(a["Pohled"], "Mouse2D", ["opacne_y"]), (a["Pohled"], "Gamepad_Right2D", ["mrtva_zona", "opacne_y", "podle_casu", "krat_60"])]
    imc = s.klavesy("Pesky", [
        (a["Pohyb"], "W", ["osa_y"]), (a["Pohyb"], "S", ["osa_y", "opacne"]), (a["Pohyb"], "A", ["opacne"]), (a["Pohyb"], "D", []),
        (a["Pohyb"], "Up", ["osa_y"]), (a["Pohyb"], "Down", ["osa_y", "opacne"]), (a["Pohyb"], "Left", ["opacne"]), (a["Pohyb"], "Right", []),
        (a["Pohyb"], "Gamepad_Left2D", ["mrtva_zona"]), (a["Skok"], "SpaceBar", []), (a["Skok"], "Gamepad_FaceButton_Bottom", []),
        (a["Krokem"], "LeftControl", [])] + pohled)
    return a, imc


def hrac(model, pohyby):
    bp = s.blueprint(CIL, "BP_Hrac", unreal.Character)
    vychozi = unreal.get_default_object(bp.generated_class())
    s.nastav(vychozi, dict(use_controller_rotation_yaw=False))
    valec = vychozi.get_component_by_class(unreal.CapsuleComponent)
    s.nastav(valec, dict(capsule_half_height=VYSKA / 2, capsule_radius=POLOMER))
    s.nastav(vychozi.get_component_by_class(unreal.CharacterMovementComponent), POHYB)
    telo = vychozi.get_component_by_class(unreal.SkeletalMeshComponent)
    prehravani = unreal.SingleAnimationPlayData()
    s.nastav(prehravani, dict(anim_to_play=pohyby, saved_looping=True, saved_playing=True))
    s.nastav(telo, dict(skeletal_mesh_asset=model, relative_location=unreal.Vector(0, 0, -VYSKA / 2 - 1.0), relative_rotation=unreal.Rotator(0, 0, 0),
                        animation_mode=unreal.AnimationMode.ANIMATION_SINGLE_NODE, animation_data=prehravani))
    s.cast(bp, unreal.SpringArmComponent, "Rameno", None, relative_location=unreal.Vector(0, 0, 45), **KAMERA)
    s.cast(bp, unreal.CameraComponent, "Kamera", "Rameno", field_of_view=85.0)
    s.promenne(bp, PlynulaRychlost="Float", PlynulyVzduch="Float")

    a, imc = ovladani()
    g = s.Graf(bp)
    u = g.uzel
    g.ovladani(imc)

    # Chůze podle toho, kam kouká kamera.
    e = g.akce(a["Pohyb"])
    kam = g.fce("BreakVector2D", InVec=(e, "ActionValue"))
    smer = g.fce("MakeRotator", Yaw=(g.fce("BreakRotator", InRot=u("Pawn.GetControlRotation")), "Yaw"))
    g.rada((e, "Triggered"), u("Pawn.AddMovementInput", WorldDirection=g.fce("GetForwardVector", InRot=smer), ScaleValue=(kam, "Y")),
           u("Pawn.AddMovementInput", WorldDirection=g.fce("GetRightVector", InRot=smer), ScaleValue=(kam, "X")))
    e = g.akce(a["Pohled"])
    kam = g.fce("BreakVector2D", InVec=(e, "ActionValue"))
    g.rada((e, "Triggered"), u("Pawn.AddControllerYawInput", Val=(kam, "X")), u("Pawn.AddControllerPitchInput", Val=(kam, "Y")))
    e = g.akce(a["Skok"])
    g.rada((e, "Started"), u("Character.Jump"))
    g.rada((e, "Completed"), u("Character.StopJumping"))
    e = g.akce(a["Krokem"])
    for vyvod, rychlost in (("Started", CHUZE), ("Completed", BEH)):
        g.rada((e, vyvod), u("set CharacterMovementComponent.MaxWalkSpeed", self=u("self.CharacterMovement"), MaxWalkSpeed=rychlost))

    # Pohyb těla podle rychlosti a podle toho, jestli postava zrovna letí. Když je u auta nebo v něm, hýbe s ní auto.
    e = g.udalost("ReceiveTick")
    pesky = g.kdyz(g.fce("Not_PreBool", A=u("KismetSystemLibrary.IsValid", Object=u("Actor.GetAttachParentActor"))))
    g.rada(e, pesky)
    rychlost = u("Actor.GetVelocity")
    leti = u("NavMovementComponent.IsFalling", self=u("self.CharacterMovement"))
    svisle = g.fce("SelectFloat", A=g.fce("SignOfFloat", A=(g.fce("BreakVector", InVec=rychlost), "Z")), B="0.0", bPickA=leti)
    prehravac = u("cast AnimSingleNodeInstance", Object=u("SkeletalMeshComponent.GetAnimInstance", self=u("self.Mesh")))
    g.rada(pesky, prehravac, u("AnimSingleNodeInstance.SetBlendSpacePosition", self=(prehravac, "AsAnim Single Node Instance"),
                           InPosition=g.fce("MakeVector", X=u("self.PlynulaRychlost"), Y=u("self.PlynulyVzduch"))),
           u("set self.PlynulaRychlost", PlynulaRychlost=g.fce("FInterpTo", Current=u("self.PlynulaRychlost"), Target=g.fce("VSizeXY", A=rychlost),
                                                              DeltaTime=(e, "DeltaSeconds"), InterpSpeed="12.0")),
           u("set self.PlynulyVzduch", PlynulyVzduch=g.fce("FInterpTo", Current=u("self.PlynulyVzduch"), Target=svisle,
                                                          DeltaTime=(e, "DeltaSeconds"), InterpSpeed="9.0")))
    g.hotovo(zapis)
    return s.uloz(bp)


# ---------------------------------------------------------------- ukazatel rychlosti a pravidla hry

def palubka():
    """Budík s rychlostí a převodem vpravo dole, kreslí se jen za volantem. Hodiny vpravo nahoře ukazuje BP_Obloha (noc.py), když se posouvá čas."""
    cislik = s.importuj_obrazek(os.path.join(KOREN, "vystup", "auta", "T_Ukazatel.png"), PRAVIDLA, "T_Ukazatel")
    s.nastav(cislik, dict(lod_group=unreal.TextureGroup.TEXTUREGROUP_UI, mip_gen_settings=unreal.TextureMipGenSettings.TMGS_NO_MIPMAPS))
    s.uloz(cislik)
    bp = s.blueprint(PRAVIDLA, "BP_Palubka", unreal.HUD)
    g = s.Graf(bp)
    u, pismo = g.uzel, "/Engine/EngineFonts/Roboto.Roboto"
    e = g.udalost("ReceiveDrawHUD")
    auto = u("cast WheeledVehiclePawn", Object=u("HUD.GetOwningPawn"))
    pohyb = u("WheeledVehiclePawn.VehicleMovementComponent", self=(auto, "AsWheeled Vehicle Pawn"))
    kmh = g.krat(g.fce("Abs", A=u("ChaosVehicleMovementComponent.GetForwardSpeed", self=pohyb)), 0.036)
    # Všechno se počítá v bodech obrazovky vysoké 1080 a pak zvětší podle skutečné výšky.
    zoom = g.krat(g.fce("Conv_IntToDouble", InInt=(e, "SizeY")), 1 / 1080)
    stred_x = g.minus(g.fce("Conv_IntToDouble", InInt=(e, "SizeX")), g.krat(zoom, 170.0))
    stred_y = g.krat(zoom, 910.0)
    uhel = g.fce("MapRangeClamped", Value=kmh, InRangeA="0.0", InRangeB="200.0", OutRangeA="135.0", OutRangeB="405.0")
    kus = lambda fce, r: g.krat(g.krat(g.fce(fce, A=uhel), r), zoom)
    rucicka = u("HUD.DrawLine", StartScreenX=g.plus(stred_x, kus("DegCos", 78.0)), StartScreenY=g.plus(stred_y, kus("DegSin", 78.0)),
                EndScreenX=g.plus(stred_x, kus("DegCos", 118.0)), EndScreenY=g.plus(stred_y, kus("DegSin", 118.0)),
                LineColor="(R=1.0,G=0.32,B=0.05,A=1.0)", LineThickness=g.krat(zoom, 5.0))

    def napis(text, y, velikost, barva="(R=1.0,G=1.0,B=1.0,A=1.0)"):
        meritko = g.krat(zoom, velikost)
        rozmer = u("HUD.GetTextSize", Text=text, Font=pismo, Scale=meritko)
        return u("HUD.DrawText", Text=text, TextColor=barva, Font=pismo, Scale=meritko,
                 ScreenX=g.minus(stred_x, g.krat((rozmer, "OutWidth"), 0.5)),
                 ScreenY=g.minus(g.plus(stred_y, g.krat(zoom, y)), g.krat((rozmer, "OutHeight"), 0.5)))
    prevod = u("ChaosVehicleMovementComponent.GetCurrentGear", self=pohyb)
    cislo = lambda n: u("KismetStringLibrary.Conv_IntToString", InInt=n)
    zarazeno = g.fce("SelectString", A=cislo(prevod), B=g.fce("SelectString", A="N", B="R", bPickA=g.fce("EqualEqual_IntInt", A=prevod, B="0")),
                     bPickA=g.fce("Greater_IntInt", A=prevod, B="0"))

    cas, videt = g.denni("Cas"), g.denni("Hodiny")
    minuty = cislo(g.fce("FFloor", A=g.krat(g.minus(cas, g.fce("Conv_IntToDouble", InInt=g.fce("FFloor", A=cas))), 60.0)))
    spoj = lambda a, b: u("KismetStringLibrary.Concat_StrStr", A=a, B=b)
    minuty = u("KismetStringLibrary.Right", SourceString=spoj("0", minuty), Count="2")
    je_cas = g.kdyz(g.vetsi(videt, 0.5))
    g.rada(e, videt, cas, je_cas)
    hodiny = g.rada((je_cas, "then"), napis(spoj(spoj(cislo(g.fce("FFloor", A=cas)), ":"), minuty), -850.0, 2.4), napis("N = posunout čas", -800.0, 1.2, "(R=0.75,G=0.75,B=0.75,A=1.0)"))
    g.rada([hodiny, (je_cas, "else")], auto, u("HUD.DrawTextureSimple", Texture=cislik.get_path_name(), ScreenX=g.minus(stred_x, g.krat(zoom, 140.0)),
                      ScreenY=g.minus(stred_y, g.krat(zoom, 140.0)), Scale=g.krat(zoom, 280 / 1024)),
           rucicka, napis(cislo(g.fce("Round", A=kmh)), -8.0, 2.6), napis("km/h", 34.0, 0.8, "(R=0.75,G=0.75,B=0.75,A=1.0)"),
           napis(zarazeno, 84.0, 1.4, "(R=1.0,G=0.45,B=0.12,A=1.0)"))
    # Pěšky je uprostřed obrazu tečka, kam poletí hozená kostka (niceni.py).
    stred = lambda osa: g.minus(g.krat(g.fce("Conv_IntToDouble", InInt=(e, osa)), 0.5), g.krat(zoom, 2.0))          # noqa: E731
    g.rada((auto, "CastFailed"), u("HUD.DrawRect", RectColor="(R=1.0,G=1.0,B=1.0,A=0.55)", ScreenX=stred("SizeX"), ScreenY=stred("SizeY"), ScreenW=g.krat(zoom, 4.0), ScreenH=g.krat(zoom, 4.0)))
    g.hotovo(zapis)
    return s.uloz(bp)


def ovladac():
    """Hráčův ovladač. Pohled mezi postavou a autem plynule přejíždí (řídí to AC_Nastupovani), Unreal by ho jinak přepnul skokem."""
    bp = s.blueprint(PRAVIDLA, "BP_Ovladac", unreal.PlayerController)
    s.nastav(unreal.get_default_object(bp.generated_class()), dict(auto_manage_active_camera_target=False))
    g = s.Graf(bp)
    u = g.uzel
    e = g.udalost("ReceivePossess")
    jinam = g.fce("NotEqual_ObjectObject", A=u("Controller.GetViewTarget"), B=(e, "PossessedPawn"))
    g.jen_kdyz(e, jinam, u("PlayerController.SetViewTargetWithBlend", NewViewTarget=(e, "PossessedPawn"), BlendTime="0.0"))
    g.hotovo(zapis)
    return s.uloz(bp)


def pravidla(postava_hrace, ukazatele, ovladani_hrace):
    bp = s.blueprint(PRAVIDLA, "BP_Hra", unreal.GameModeBase)
    s.nastav(unreal.get_default_object(bp.generated_class()), dict(
        default_pawn_class=postava_hrace.generated_class(), hud_class=ukazatele.generated_class(), player_controller_class=ovladani_hrace.generated_class()))
    s.T.compile_blueprint(bp)
    return s.uloz(bp)


def nastav_projekt(hra):
    """Hra se spouští s naší mapou, postavou a jménem."""
    svet = s.otevri_mapu()
    svet.get_world_settings().set_editor_property("default_game_mode", hra.generated_class())
    s.uloz_mapu()
    mapa = "{0}.{1}".format(s.MAPA, s.MAPA.split("/")[-1])
    slozka = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_config_dir())
    zmeny = {"DefaultEngine.ini": {"/Script/EngineSettings.GameMapsSettings": dict(
                 EditorStartupMap=mapa, GameDefaultMap=mapa, GlobalDefaultGameMode=hra.generated_class().get_path_name())},
             "DefaultGame.ini": {"/Script/EngineSettings.GeneralProjectSettings": dict(ProjectName="Grand Tour CZ")}}
    for soubor, oddily in zmeny.items():
        cesta = os.path.join(slozka, soubor)
        text = ""
        if os.path.exists(cesta):
            with open(cesta, encoding="utf-8-sig", newline="") as f:
                text = f.read()
        konce = "\r\n" if "\r\n" in text else "\n"
        puvodni = text = text.replace("\r\n", "\n")
        for oddil, hodnoty in oddily.items():
            hlava = "[{}]".format(oddil)
            if hlava not in text:
                text = text.rstrip("\n") + "\n\n" + hlava + "\n"
            for klic, hodnota in hodnoty.items():
                zac = text.index(hlava) + len(hlava)
                kon = text.find("\n[", zac)
                kon = len(text) if kon < 0 else kon
                telo, nalezeno = re.subn(r"(?m)^{}=.*$".format(klic), "{}={}".format(klic, hodnota), text[zac:kon])
                text = text[:zac] + (telo if nalezeno else "\n{}={}".format(klic, hodnota) + telo) + text[kon:]
        if text != puvodni:
            with open(cesta, "w", encoding="utf-8", newline=konce) as f:
                f.write(text)
    # Otevřený editor má staré hodnoty v paměti a při zavření by je zapsal zpátky.
    nastaveni = unreal.get_default_object(unreal.GameMapsSettings)
    for klic, hodnota in (("editor_startup_map", mapa), ("game_default_map", mapa), ("global_default_game_mode", hra.generated_class().get_path_name())):
        try:
            nastaveni.set_editor_property(klic, unreal.SoftObjectPath(hodnota) if "map" in klic else unreal.SoftClassPath(hodnota))
        except Exception as chyba:
            zapis("{} se v editoru projeví až po jeho restartu ({}).".format(klic, str(chyba).split("\n")[0][:120]), "log_warning")
    zapis("Hra se spouští s mapou centra Plzně a s vlastní postavou.")


def hlavni():
    if not s.T:
        raise s.Chyba("V projektu není zapnutý plugin All Toolsets, bez něj nejde skládat Blueprinty.")
    if not hasattr(unreal, "WheeledVehiclePawn"):
        raise s.Chyba("V projektu není zapnutý plugin ChaosVehiclesPlugin, potřebuje ho ukazatel rychlosti a auto.")
    model, pohyby = postava()
    nastav_projekt(pravidla(hrac(model, pohyby), palubka(), ovladac()))


zapis.spust(hlavni, "Hráč je hotový.", "Hráče se nepodařilo dokončit.")
