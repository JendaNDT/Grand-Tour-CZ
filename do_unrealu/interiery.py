"""Otevře v Unreal Engine 5.9 památky zevnitř: dveře, které se před hráčem samy otevřou, světla lustrů a svíček a oko, které si uvnitř zvykne na šero.

Spouští se uvnitř editoru stejně jako importuj.py, a to až po importuj.py, hrac.py, auto.py, doprava.py a noc.py. Bez něj jsou dveře zavřené
a uvnitř je tma. Kde co je, čte z vystup/<mapa>/unreal_import.json, který zapíše priprav_mapu.py. Dá se pouštět opakovaně, po každém
novém importu mapy ho pusť znovu.
"""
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
if _TADY not in sys.path:
    sys.path.insert(0, _TADY)
import stavebnice as s  # noqa: E402

importlib.reload(s)            # editor si jinak pamatuje verzi z minulého spuštění

CIL = s.HRA + "/Interiery"
MODELY = s.HRA + "/Pamatky"
ZNACKA = "GrandTourImport"          # stejná jako v importuj.py, nový import tak staré kusy uklidí
zapis = s.Zprava("interiéry", os.path.join(_TADY, "posledni_interiery.txt"))

OTEVRIT, ZAVRIT = 400.0, 520.0          # na jakou vzdálenost od hráče se dveře otevřou a kdy se zase zavřou (cm)
OTEVIRANI = 0.8                         # vteřin trvá, než se křídlo otevře
OKO = -3.6, 0.6                         # na jak málo světla se uvnitř přizpůsobí oko (EV)
ZTLUMIT = -0.35                         # o kolik je obraz uvnitř tmavší než venku (EV)
TEPLOTA = 6950.0                        # vyvážení bílé: světlo oblohy je uvnitř jinak moc studené
PRECHOD = 130.0                         # tak daleko za zdí ještě oko vidí jako uvnitř (cm)
VE_DNE = 0.35                           # jakým dílem své síly svítí světla uvnitř ve dne
KRESLIT = 6000.0                        # dál od hráče jsou světla uvnitř zhasnutá (cm)
# síla (kandely), dosah (m), o kolik níž světlo visí (cm), jak je zdroj velký (cm), barva
SVETLA = {"lustr": (3.0, 15.0, 45.0, 50.0, (255, 196, 132)), "oltar": (7.0, 14.0, 0.0, 30.0, (255, 208, 150)), "mala": (2.4, 8.0, 0.0, 12.0, (255, 196, 132)),
          "svicky": (0.7, 5.0, 0.0, 10.0, (255, 160, 80)), "kruchta": (4.0, 14.0, 0.0, 25.0, (255, 200, 140))}

# Před autem se dveře neotevřou, musí je prorazit (niceni.py).
DVERE = """
(event `self.ReceiveTick` (params (DeltaSeconds))
  (bind hrac (`GameplayStatics.GetPlayerPawn` 0))
  (if (`KismetSystemLibrary.IsValid` hrac)
    (bind dalka (`%(M)sVector_Distance` (`Actor.K2_GetActorLocation` hrac) (`self.Stred`)))
    (bind mez (`%(M)sSelectFloat` %(zavrit)s %(otevrit)s (> (`self.Otevreno`) 0.5)))
    (bind (_auto ridi) (cast `WheeledVehiclePawn` hrac :!pure true))
    (bind novy (`%(M)sFInterpTo_Constant` (`self.Otevreno`) (`%(M)sSelectFloat` 1.0 0.0 (and (< dalka mez) (not ridi))) DeltaSeconds %(rychlost)s))
    (if (> (`%(M)sAbs` (- novy (`self.Otevreno`))) 0.00001)
      (set `self.Otevreno` novy)
      (`SceneComponent.K2_SetRelativeRotation` (`self.Kridlo`) (`%(M)sMakeRotator` 0.0 0.0 (* (`self.Uhel`) (* (* novy novy) (- 3.0 (* novy 2.0))))) false false))))
"""

# Světlo má vlastní objekt, aby šlo zhasnout, až se lustr rozbije.
SVETLO = """
(event `self.ReceiveTick` (params (DeltaSeconds))
  (bind hrac (`GameplayStatics.GetPlayerPawn` 0))
  (if (`KismetSystemLibrary.IsValid` hrac)
    (bind blizko (< (`%(M)sVector_Distance` (`Actor.K2_GetActorLocation` hrac) (`SceneComponent.K2_GetComponentLocation` (`self.Zdroj`))) %(kreslit)s))
    (`SceneComponent.SetVisibility` (`self.Zdroj`) blizko false)
    (if blizko
      (`LightComponent.SetIntensity` (`self.Zdroj`) (* (`self.Kandel`) (`%(M)sLerp` %(ve_dne)s 1.0 (`KismetMaterialLibrary.GetScalarParameterValue` "%(mpc)s" "Lampy")))))))
"""


def popis():
    cesta = os.path.join(KOREN, "vystup", s.MAPA.split("/")[-1], "unreal_import.json")
    if not os.path.exists(cesta):
        raise s.Chyba("Chybí soubor {}. Vyrobí ho priprav_mapu.py.".format(cesta))
    with open(cesta, encoding="utf-8") as f:
        return [p for p in json.load(f)["pamatky"] if p.get("uvnitr")]


def _zridka(bp, vterin):
    """Není potřeba počítat v každém snímku."""
    zaklad = unreal.get_default_object(bp.generated_class())
    tik = zaklad.get_editor_property("primary_actor_tick")
    tik.set_editor_property("tick_interval", vterin)
    zaklad.set_editor_property("primary_actor_tick", tik)


def blueprinty():
    hodnoty = dict(M="KismetMathLibrary.", otevrit=OTEVRIT, zavrit=ZAVRIT, rychlost=round(1 / OTEVIRANI, 4), kreslit=KRESLIT, ve_dne=VE_DNE,
                   mpc="{0}.{1}".format(s.denni_doba.CESTA, s.denni_doba.JMENO))
    volne = unreal.ComponentMobility.MOVABLE
    dvere = s.blueprint(CIL, "BP_Dvere", unreal.Actor)
    s.cast(dvere, unreal.StaticMeshComponent, "Kridlo", None, mobility=volne)
    s.promenne(dvere, Otevreno="Float", Uhel="Float", Stred="Vector Structure")
    svetlo = s.blueprint(CIL, "BP_Svetlo", unreal.Actor)
    s.cast(svetlo, unreal.PointLightComponent, "Zdroj", None, mobility=volne, intensity_units=unreal.LightUnits.CANDELAS, cast_shadows=True, visible=False)
    s.promenne(svetlo, Kandel="Float")
    for bp, jmena, logika in ((dvere, ("Uhel", "Stred"), DVERE), (svetlo, ("Kandel",), SVETLO)):
        for j in jmena:
            unreal.BlueprintEditorLibrary.set_blueprint_variable_instance_editable(bp, j, True)
        s.zapis_text(bp, logika % hodnoty)
    _zridka(svetlo, 0.2)

    oko = s.blueprint(CIL, "BP_Oko", unreal.Actor)
    K = unreal.CollisionEnabled
    kde = s.cast(oko, unreal.BoxComponent, "Kde", None, mobility=volne)
    # Podle tvaru kvádru se pozná, jestli je kamera uvnitř. Musí proto být ve fyzice, i když se do něj nenaráží.
    kde.set_collision_enabled(K.QUERY_ONLY)
    kde.set_collision_response_to_all_channels(unreal.CollisionResponseType.ECR_IGNORE)
    obraz = s.cast(oko, unreal.PostProcessComponent, "Obraz", "Kde", unbound=False, priority=2.0, blend_radius=PRECHOD)
    volby = obraz.get_editor_property("settings")
    for jmeno, hodnota in (("auto_exposure_min_brightness", OKO[0]), ("auto_exposure_max_brightness", OKO[1]), ("auto_exposure_speed_down", 2.0), ("auto_exposure_bias", ZTLUMIT), ("white_temp", TEPLOTA)):
        s.nastav(volby, {"override_" + jmeno: True, jmeno: hodnota})
    s.nastav(volby, dict(override_b_mega_lights=True, mega_lights=True))
    obraz.set_editor_property("settings", volby)
    s.T.compile_blueprint(oko)
    return [s.uloz(bp) for bp in (dvere, svetlo, oko)]


def do_mapy(pamatky, dvere, svetlo, oko):
    herci = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    s.otevri_mapu()
    kridla = {d["model"] for p in pamatky for d in p["dvere"]}
    for h in herci.get_all_level_actors():
        if h.get_class().get_path_name().startswith(CIL + "/") or h.get_actor_label() in kridla:
            herci.destroy_actor(h)

    def pridej(bp, jmeno, slozka, misto, otoceni=0.0):
        h = herci.spawn_actor_from_class(bp.generated_class(), unreal.Vector(*misto), unreal.Rotator(roll=0.0, pitch=0.0, yaw=otoceni))
        if not h:
            raise s.Chyba("Do mapy se nepodařilo vložit " + jmeno)
        h.set_actor_label(jmeno)
        h.set_folder_path("GrandTour/Pamatky/" + slozka)
        h.set_editor_property("tags", [ZNACKA])
        return h

    for p in pamatky:
        nazev = p["nazev"]
        modely = {c.split(".")[-1]: c for c in s.L.list_assets("{}/{}_vybaveni".format(MODELY, nazev))}
        for d in p["dvere"]:
            druhe = next(q["misto"] for q in p["dvere"] if q["model"][:-1] == d["model"][:-1] and q is not d)
            h = pridej(dvere, d["model"], nazev, d["misto"], p["otoceni"])
            dil = h.get_component_by_class(unreal.StaticMeshComponent)
            dil.set_static_mesh(s.nacti(modely[d["model"]]))
            dil.set_collision_profile_name("BlockAllDynamic")
            s.nastav(h, dict(Uhel=float(d["otevrit"]), Stred=unreal.Vector(*[(a + b) / 2 for a, b in zip(d["misto"], druhe)])))
        for i, (druh, x, y, z) in enumerate(p["svetla"]):
            sila, dosah, niz, velky, barva = SVETLA[druh]
            h = pridej(svetlo, "{}_svetlo_{}_{}".format(nazev, druh, i), nazev + "/svetla", (x, y, z - niz))
            s.nastav(h, dict(Kandel=sila))
            s.nastav(h.get_component_by_class(unreal.PointLightComponent), dict(
                attenuation_radius=dosah * 100, source_radius=velky, light_color=unreal.Color(r=barva[0], g=barva[1], b=barva[2])))
        for i, m in enumerate(p["uvnitr"]):
            h = pridej(oko, "{}_oko_{}".format(nazev, i), nazev, m["stred"], p["otoceni"])
            h.get_component_by_class(unreal.BoxComponent).set_box_extent(unreal.Vector(*m["polomer"]))
        zapis("{}: {} dveřních křídel, {} světel, {} místností.".format(nazev, len(p["dvere"]), len(p["svetla"]), len(p["uvnitr"])))
    s.uloz_mapu()


def hlavni():
    if not s.T or not hasattr(unreal, "BlueprintDslToolset"):
        raise s.Chyba("V projektu není zapnutý plugin All Toolsets, bez něj nejde skládat Blueprinty.")
    do_mapy(popis(), *blueprinty())


zapis.spust(hlavni, "Interiéry jsou hotové.", "Interiéry se nepodařilo dokončit.")