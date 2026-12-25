"""Postaví v Unreal Engine 5.9 střídání dne a noci: pohyb slunce, měsíc, hvězdy, svítící lampy a okna, světla aut a hodiny.

Spouští se uvnitř editoru stejně jako importuj.py, a to až po importuj.py, hrac.py, auto.py a doprava.py. Potřebuje:
- vystup/<mapa>/vybaveni.json s místy lamp, který zapíše priprav_mapu.py,
- vystup/ulice/ulice.json, ve kterém ulice/modely.py popisuje, kde a jak silně která lampa svítí.
V editoru zůstává den, noc běží až ve spuštěné hře. Dá se pouštět opakovaně. Po nové přípravě mapy ho pusť znovu, místa lamp
si ukládá do Blueprintu BP_Obloha.
"""
import importlib
import json
import math
import os
import random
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

CIL = s.HRA + "/Obloha"
JMENO_V_MAPE = "Den a noc"
zapis = s.Zprava("noc", os.path.join(_TADY, "posledni_noc.txt"))

DEN_MINUT = 48.0            # tolik skutečných minut trvá celý herní den, stejně jako v GTA
RYCHLE = 0.5                # kolik hodin uteče za vteřinu, když hráč drží klávesu N
ZACATEK = 15.75             # hra začíná ve tři čtvrtě na čtyři odpoledne
SIRKA = 49.75               # zeměpisná šířka Plzně
SKLON_SLUNCE, POLEDNE = 15.0, 13.07         # začátek května: výška slunce nad rovníkem a kdy je v Plzni nejvýš (letní čas)
SKLON_MESICE = 4.0          # úplněk stojí proti slunci
MESIC = 0.10                # síla měsíčního světla, slunce má 10
OKO = -2.1, -0.6            # na jak málo světla se v noci přizpůsobí oko (EV), ve dne to má na starosti objekt Expozice
SERO = 20.0, -3.0           # mezi těmito výškami slunce (stupně) si oko zvyká na tmu: v ulicích je šero dřív, než slunce zapadne
NAJEDNOU = 5                # tolik lamp se rozsvítí v jednom snímku, všechny naráz by hrou cukly
# Jaký podíl oken a výkladů svítí v kterou hodinu, když je venku tma. Odhad: večer se svítí nejvíc, nad ránem skoro vůbec.
OKNA = [.16, .09, .05, .04, .06, .14, .28, .30, .25, .20, .20, .20, .20, .20, .20, .22, .28, .36, .44, .50, .54, .54, .42, .27]
VYLOHY = [.42, .38, .35, .35, .35, .40, .60, .80, .95, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, .92, .75, .58, .48]

HVEZDY = """
if (D < 2000000.0) return C;                            // před oblohou něco stojí
const float3 v = -normalize(V), pol = float3(0.0, -{cos}, {sin});
float3 vysledek = C + float3(0.030, 0.019, 0.010) * exp(-max(v.z, 0.0) * 7.0) * N;             // záře města nad obzorem
const float a = T * 0.2617994, c = cos(a), s = sin(a);
const float3 w = v * c + cross(pol, v) * s + pol * dot(pol, v) * (1.0 - c), q = abs(w);         // obloha se točí kolem Polárky
float2 uv; float strana;
if (q.x > q.y && q.x > q.z) {{ uv = w.yz / q.x; strana = w.x > 0.0 ? 0.0 : 1.0; }}
else if (q.y > q.z) {{ uv = w.xz / q.y; strana = w.y > 0.0 ? 2.0 : 3.0; }}
else {{ uv = w.xy / q.z; strana = w.z > 0.0 ? 4.0 : 5.0; }}
const float bod = max(length(ddx(v)), length(ddy(v)));                                          // jak velký kus oblohy je jeden bod obrazovky
for (int vrstva = 0; vrstva < 2; vrstva++) {{
    const float dilku = vrstva == 0 ? 22.0 : 61.0;                                              // málo jasných, hodně slabých
    const float2 u = (uv * 0.5 + 0.5) * dilku, bunka = floor(u);
    const float3 klic = float3(bunka, strana + 7.0 * vrstva);
    const float h1 = frac(sin(dot(klic, float3(12.9898, 78.233, 37.719))) * 43758.5453), h2 = frac(sin(dot(klic, float3(39.346, 11.135, 83.155))) * 24634.6345);
    const float h3 = frac(sin(dot(klic, float3(73.156, 52.235, 9.151))) * 35614.1287), h4 = frac(h1 * 91.7 + h2 * 13.3);
    const float d = length(frac(u) - 0.15 - 0.7 * float2(h1, h2)) * 2.0 / dilku / max(bod, 1e-6);         // vzdálenost v bodech obrazovky
    const float jas = (vrstva == 0 ? 0.10 + 1.1 * pow(h3, 5.0) : 0.02 + 0.10 * h3 * h3) * step(0.55, h4);
    const float3 barva = lerp(float3(1.0, 0.80, 0.60), float3(0.72, 0.84, 1.0), smoothstep(0.55, 0.85, h4));
    vysledek += barva * jas * exp(-d * d / 0.6) * smoothstep(0.03, 0.40, v.z) * N * N;
}}
return vysledek;
"""

# Slunce pod obzorem dál barví oblohu, ale na domy už svítit nesmí. Proto se mu vypnou kanály světla, ne celé světlo.
LOGIKA = """
(event `self.ReceiveBeginPlay`
  (bind (a _nic) (cast `DirectionalLight` (`GameplayStatics.GetActorOfClass` "/Script/Engine.DirectionalLight") :!pure true))
  (set `self.Slunce` a)
  (set `self.HodinyDo` 8.0)
  (for i (range (`KismetArrayLibrary.Array_Length` (`self.LDruh`)))
    (bind druh (`|GetArrayItem` (`self.LDruh`) i))
    (bind herec (`|SpawnActorFromClass` "%(lampa)s" (`%(M)sMakeTransform` (`|GetArrayItem` (`self.LMisto`) i) (`|GetArrayItem` (`self.LNatoceni`) i) (1 1 1)) "AlwaysSpawn"))
    (bind (x _je) (cast `SpotLight` herec :!pure true))
    (bind dil (`SpotLight.SpotLightComponent` x))
    (`LightComponent.SetIntensity` dil (`|GetArrayItem` (`self.DKandel`) druh))
    (`LightComponent.SetLightColor` dil (`|GetArrayItem` (`self.DBarva`) druh) true)
    (`LocalLightComponent.SetAttenuationRadius` dil (`|GetArrayItem` (`self.DDosah`) druh))
    (`SpotLightComponent.SetOuterConeAngle` dil (`|GetArrayItem` (`self.DUhel`) druh))
    (`SpotLightComponent.SetInnerConeAngle` dil (* (`|GetArrayItem` (`self.DUhel`) druh) 0.4))
    (`KismetArrayLibrary.Array_Add` (`self.Lampy`) x))
  (`self.obloha`))

(event `self.ReceiveTick` (params (DeltaSeconds))
  (bind rychle (`PlayerController.IsInputKeyDown` (`GameplayStatics.GetPlayerController` 0) "N"))
  (bind ted (`KismetSystemLibrary.GetGameTimeInSeconds`))
  (set `self.Cas` (+ (`self.Cas`) (* DeltaSeconds (`%(M)sSelectFloat` %(rychle)s %(tempo)s rychle))))
  (if (>= (`self.Cas`) 24.0)
    (set `self.Cas` (- (`self.Cas`) 24.0)))
  (if rychle
    (set `self.HodinyDo` (+ ted 3.0)))
  (`KismetMaterialLibrary.SetScalarParameterValue` "%(mpc)s" "Hodiny" (`%(M)sSelectFloat` 1.0 0.0 (< ted (`self.HodinyDo`))))
  (`self.obloha`)
  (`self.prepniLampy`))

(fn `smer` (params (Hodina :type Float) (Sklon :type Float)) (returns (Vysledek :type "Vector Structure"))
  (bind u (* (- (`local.Hodina`) %(poledne)s) 15.0))
  (bind cs (`%(M)sDegCos` (`local.Sklon`)))
  (bind ss (`%(M)sDegSin` (`local.Sklon`)))
  (return (`%(M)sMakeVector`
    (* (* cs (`%(M)sDegSin` u)) -1.0)
    (- (* (* %(sinf)s cs) (`%(M)sDegCos` u)) (* %(cosf)s ss))
    (+ (* %(sinf)s ss) (* (* %(cosf)s cs) (`%(M)sDegCos` u))))))

(fn `podle` (params (Hodnoty :type "Array of Float")) (returns (Vysledek :type Float))
  (bind h (`%(M)sFFloor` (`self.Cas`)))
  (return (`%(M)sLerp` (`|GetArrayItem` (`local.Hodnoty`) (mod h 24)) (`|GetArrayItem` (`local.Hodnoty`) (mod (+ h 1) 24)) (- (`self.Cas`) (`%(M)sConv_IntToDouble` h)))))

(fn `obloha` (locals (kde :type "Vector Structure") (vyska :type Float) (vyskaMesice :type Float) (noc :type Float))
  (set `local.kde` (`self.smer` (`self.Cas`) %(sklon_slunce)s))
  (set `local.vyska` (`%(M)sDegAsin` (.z (`local.kde`))))
  (set `self.VyskaSlunce` (`local.vyska`))
  (if (`KismetSystemLibrary.IsValid` (`self.Slunce`))
    (`Actor.K2_SetActorRotation` (`self.Slunce`) (`%(M)sMakeRotFromX` (`%(M)sMultiply_VectorFloat` (`local.kde`) -1.0)) false)
    (bind svetlo (`Light.LightComponent` (`self.Slunce`)))
    (`SceneComponent.SetVisibility` svetlo (> (`local.vyska`) -14.0) false)
    (bind den (> (`local.vyska`) -0.3))
    (`LightComponentBase.SetCastShadows` svetlo den)
    (`LightComponent.SetLightingChannels` svetlo den false false))
  (set `local.kde` (`self.smer` (+ (`self.Cas`) 12.0) %(sklon_mesice)s))
  (set `local.vyskaMesice` (`%(M)sDegAsin` (.z (`local.kde`))))
  (set `local.noc` (`%(M)sMapRangeClamped` (`local.vyska`) 1.0 -8.0 0.0 1.0))
  (`SceneComponent.K2_SetWorldRotation` (`self.Mesic`) (`%(M)sMakeRotFromX` (`%(M)sMultiply_VectorFloat` (`local.kde`) -1.0)) false false)
  (`LightComponent.SetIntensity` (`self.Mesic`) (* (* %(mesic)s (`local.noc`)) (`%(M)sMapRangeClamped` (`local.vyskaMesice`) 0.0 12.0 0.0 1.0)))
  (`SceneComponent.SetVisibility` (`self.Mesic`) (and (> (`local.noc`) 0.01) (> (`local.vyskaMesice`) -1.0)) false)
  (set `PostProcessComponent.BlendWeight` (`self.NocniOko`) (`%(M)sMapRangeClamped` (`local.vyska`) %(sero)s 0.0 1.0))
  (`KismetMaterialLibrary.SetScalarParameterValue` "%(mpc)s" "Cas" (`self.Cas`))
  (`KismetMaterialLibrary.SetScalarParameterValue` "%(mpc)s" "Noc" (`local.noc`))
  (`KismetMaterialLibrary.SetScalarParameterValue` "%(mpc)s" "Den" (`%(M)sMultiplyMultiply_FloatFloat` (`%(M)sMapRangeClamped` (`local.vyska`) -5.0 20.0 0.0 1.0) 2.5))
  (`KismetMaterialLibrary.SetScalarParameterValue` "%(mpc)s" "Okna" (* (`self.podle` (`self.OknaPodle`)) (`%(M)sMapRangeClamped` (`local.vyska`) 4.0 -3.0 0.0 1.0)))
  (`KismetMaterialLibrary.SetScalarParameterValue` "%(mpc)s" "Vylohy" (* (`self.podle` (`self.VylohyPodle`)) (`%(M)sMapRangeClamped` (`local.vyska`) 6.0 0.0 0.0 1.0))))

(fn `prepniLampy` (locals (cil :type Integer) (ano :type Boolean))
  (set `local.ano` (< (`self.VyskaSlunce`) -1.5))
  (set `local.cil` (`%(M)sSelectInt` (`KismetArrayLibrary.Array_Length` (`self.Lampy`)) 0 (`local.ano`)))
  (if (!= (`self.Sviti`) (`local.cil`))
    (for k (range %(najednou)d)
      (if (< (`self.Sviti`) (`local.cil`))
        (`SceneComponent.SetVisibility` (`SpotLight.SpotLightComponent` (`|GetArrayItem` (`self.Lampy`) (`self.Sviti`))) true false)
        (set `self.Sviti` (+ (`self.Sviti`) 1))
       (elif (> (`self.Sviti`) (`local.cil`))
        (set `self.Sviti` (- (`self.Sviti`) 1))
        (`SceneComponent.SetVisibility` (`SpotLight.SpotLightComponent` (`|GetArrayItem` (`self.Lampy`) (`self.Sviti`))) false false))))
    (`KismetMaterialLibrary.SetScalarParameterValue` "%(mpc)s" "Lampy" (/ (`%(M)sConv_IntToDouble` (`self.Sviti`)) (`%(M)sFMax` (`%(M)sConv_IntToDouble` (`KismetArrayLibrary.Array_Length` (`self.Lampy`))) 1.0))))
  (if (!= (`self.AutaSviti`) (`local.ano`))
    (set `self.AutaSviti` (`local.ano`))
    (bind auta (`GameplayStatics.GetAllActorsOfClass` "%(auto)s"))
    (for i (range (`KismetArrayLibrary.Array_Length` auta))
      (bind (z _je) (cast `%(auto_bp)s` (`|GetArrayItem` auta i) :!pure true))
      (`SceneComponent.SetVisibility` (`%(auto_bp)s.Svetlo` z) (`local.ano`) false))))
"""


def hvezdy():
    """Hvězdy a záře města se dokreslí do obrazu tam, kde za ničím není nic než obloha. Ve dne se tenhle krok úplně přeskočí."""
    m = s.Material(CIL, "M_Hvezdy")
    I = unreal.SceneTextureId
    obraz, dalka = (m.uzel("SceneTexture", scene_texture_id=i) for i in (I.PPI_POST_PROCESS_INPUT0, I.PPI_SCENE_DEPTH))
    rgb, r = m.uzel("ComponentMask", r=True, g=True, b=True, a=False), m.uzel("ComponentMask", r=True, g=False, b=False, a=False)
    m.spoj((obraz, "Color"), rgb, "")
    m.spoj((dalka, "Color"), r, "")
    f = math.radians(SIRKA)
    m.vystup(m.vypocet("Hvezdy", HVEZDY.format(sin=math.sin(f), cos=math.cos(f)).strip(), 3, C=rgb, D=r, V=m.uzel("CameraVectorWS"), T=m.denni("Cas"), N=m.denni("Noc")), "EMISSIVE_COLOR")
    return m.hotovo(material_domain=unreal.MaterialDomain.MD_POST_PROCESS, blendable_location=unreal.BlendableLocation.BL_SCENE_COLOR_BEFORE_BLOOM)


def lampy():
    """Druhy světel a místo každé lampy v mapě (cm). Pořadí je zamíchané, aby se lampy večer nerozsvěcely po ulicích jako domino."""
    cesty = os.path.join(KOREN, "vystup", "ulice", "ulice.json"), os.path.join(KOREN, "vystup", s.MAPA.split("/")[-1], "vybaveni.json")
    for c in cesty:
        if not os.path.exists(c):
            raise s.Chyba("Chybí soubor {}. Vyrobí ho priprav_mapu.py.".format(c))
    with open(cesty[0], encoding="utf-8") as f:
        popis = json.load(f)
    with open(cesty[1], encoding="utf-8") as f:
        kusy = json.load(f)["kusy"]
    druhy = [j for j, m in popis["modely"].items() if "svetlo" in m]
    if any(j.startswith("lampa") and j not in druhy for j in kusy):
        raise s.Chyba("V ulice.json chybí u některé lampy, jak svítí. Pusť znovu ulice/modely.py.")
    mista = []
    for d, jmeno in enumerate(druhy):
        sv = popis["modely"][jmeno]["svetlo"]
        for x, y, z, otoceni, *_ in kusy.get(jmeno, []):
            a = math.radians(otoceni)
            mista.append((d, (x + sv["misto"][0] * math.cos(a), y + sv["misto"][0] * math.sin(a), z + sv["misto"][2]), sv["sklon"], otoceni))
    random.Random(1).shuffle(mista)
    svetla = [popis["modely"][j]["svetlo"] for j in druhy]
    return mista, svetla, [popis["zarovky"][sv["zarovka"]] for sv in svetla]


def obloha(material):
    lampa = s.blueprint(CIL, "BP_Lampa", unreal.SpotLight)
    dil = unreal.get_default_object(lampa.generated_class()).get_component_by_class(unreal.SpotLightComponent)
    # SpotLight je v Unrealu sám od sebe otočený dolů a k tomu by se přičetl i sklon z LNatoceni. Lampy by pak svítily vodorovně do zdí.
    s.nastav(dil, dict(relative_rotation=unreal.Rotator(0, 0, 0), mobility=unreal.ComponentMobility.MOVABLE, intensity_units=unreal.LightUnits.CANDELAS, source_radius=9.0, cast_shadows=True, visible=False))
    s.T.compile_blueprint(lampa)
    s.uloz(lampa)

    bp = s.blueprint(CIL, "BP_Obloha", unreal.Actor)
    s.cast(bp, unreal.DirectionalLightComponent, "Mesic", None, mobility=unreal.ComponentMobility.MOVABLE, atmosphere_sun_light=True, atmosphere_sun_light_index=1, intensity=0.0,
           light_color=unreal.Color(r=176, g=200, b=255), light_source_angle=0.7, atmosphere_sun_disk_color_scale=unreal.LinearColor(0.012, 0.012, 0.012, 1), visible=False)
    oko = s.cast(bp, unreal.PostProcessComponent, "NocniOko", None, unbound=True, priority=1.0, blend_weight=0.0)
    volby = oko.get_editor_property("settings")
    for jmeno, hodnota in (("auto_exposure_min_brightness", OKO[0]), ("auto_exposure_max_brightness", OKO[1])):
        s.nastav(volby, {"override_" + jmeno: True, jmeno: hodnota})
    # Stovky lamp i se stíny za stálou cenu, ať jich na obrazovce svítí kolik chce.
    s.nastav(volby, dict(override_b_mega_lights=True, mega_lights=True,
                         weighted_blendables=unreal.WeightedBlendables(array=[unreal.WeightedBlendable(weight=1.0, object=material)])))
    oko.set_editor_property("settings", volby)

    s.promenne(bp, Cas="Float", Slunce="DirectionalLight Object Reference", HodinyDo="Float", VyskaSlunce="Float", Sviti="Integer", AutaSviti="Boolean",
               Lampy="Array of SpotLight Object Reference", LDruh="Array of Integer", LMisto="Array of Vector Structure", LNatoceni="Array of Rotator Structure", DKandel="Array of Float",
               DBarva="Array of LinearColor Structure", DDosah="Array of Float", DUhel="Array of Float", OknaPodle="Array of Float", VylohyPodle="Array of Float")
    unreal.BlueprintEditorLibrary.set_blueprint_variable_instance_editable(bp, "Cas", True)
    hlavy = {"smer": '(params (Hodina :type Float) (Sklon :type Float)) (returns (Vysledek :type "Vector Structure"))',
             "podle": '(params (Hodnoty :type "Array of Float")) (returns (Vysledek :type Float))', "obloha": "(params)", "prepniLampy": "(params)"}
    s.funkce(bp, hlavy)
    s.zapis_text(bp, "\n".join("(fn `{}` {})".format(*p) for p in hlavy.items()))
    auto = s.nacti(s.HRA + "/Provoz/BP_AutoProvoz")
    if "Svetlo" not in s.casti(auto):
        raise s.Chyba("Auta v provozu ještě nemají světla. Nejdřív spusť doprava.py.")
    f = math.radians(SIRKA)
    s.zapis_text(bp, LOGIKA % dict(
        M="KismetMathLibrary.", lampa=lampa.generated_class().get_path_name(), auto=auto.generated_class().get_path_name(), auto_bp=auto.get_path_name().split(".")[0],
        mpc="{0}.{1}".format(s.denni_doba.CESTA, s.denni_doba.JMENO), rychle=RYCHLE, tempo=round(24.0 / (DEN_MINUT * 60.0), 7), poledne=POLEDNE, najednou=NAJEDNOU, mesic=MESIC, sero="{} {}".format(*SERO),
        sinf=round(math.sin(f), 6), cosf=round(math.cos(f), 6), sklon_slunce=SKLON_SLUNCE, sklon_mesice=SKLON_MESICE))

    mista, svetla, barvy = lampy()
    s.nastav(unreal.get_default_object(bp.generated_class()), dict(
        Cas=ZACATEK, OknaPodle=OKNA, VylohyPodle=VYLOHY, LDruh=[m[0] for m in mista], LMisto=[unreal.Vector(*[v * 100 for v in m[1]]) for m in mista],
        LNatoceni=[unreal.Rotator(roll=0, pitch=m[2], yaw=m[3]) for m in mista], DKandel=[float(sv["kandel"]) for sv in svetla], DDosah=[sv["dosah"] * 100.0 for sv in svetla],
        DUhel=[float(sv["uhel"]) for sv in svetla], DBarva=[unreal.LinearColor(*[(x / 255.0) ** 2.2 for x in b], 1) for b in barvy]))
    zapis("Veřejné osvětlení: {} lamp, {} druhů.".format(len(mista), len(svetla)))
    return s.uloz(bp), len(mista)


def do_mapy(bp, pocet):
    herci = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    s.otevri_mapu()
    for h in herci.get_all_level_actors():
        if h.get_class().get_path_name().startswith(CIL + "/"):
            herci.destroy_actor(h)
    if not any(isinstance(h, unreal.DirectionalLight) for h in herci.get_all_level_actors()):
        raise s.Chyba("V mapě není slunce. Nejdřív spusť importuj.py.")
    h = herci.spawn_actor_from_class(bp.generated_class(), unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))
    if not h or len(h.get_editor_property("LMisto")) != pocet:
        raise s.Chyba("Den a noc se nepodařilo dát do mapy i s místy lamp.")
    h.set_actor_label(JMENO_V_MAPE)
    h.set_folder_path("GrandTour/Svetlo")
    s.uloz_mapu()
    zapis("Hra začíná v {}:{:02d}, celý den trvá {:.0f} minut. Podržením klávesy N čas běží rychleji.".format(int(ZACATEK), int(ZACATEK % 1 * 60), DEN_MINUT))


def hlavni():
    if not s.T or not hasattr(unreal, "BlueprintDslToolset"):
        raise s.Chyba("V projektu není zapnutý plugin All Toolsets, bez něj nejde skládat Blueprinty.")
    do_mapy(*obloha(hvezdy()))


zapis.spust(hlavni, "Den a noc jsou hotové.", "Den a noc se nepodařilo dokončit.")