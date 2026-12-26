"""Čtverce mapy v Unrealu: jak se jmenují, kde leží, co po nich stojí v dálce a jak se kolem hráče načítají.

Prostřední čtverec je ve hře pořád. Každý další má vlastní úroveň a načte se, až když se k němu hráč přiblíží. Do té doby na jeho místě stojí
zjednodušený tvar bez kolizí (BP_Ctverec). Samostatně se nespouští, používají ho importuj.py a noc.py.
"""
import json
import os

import unreal

import stavebnice as s

KOREN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CENTRUM = "plzen_centrum"
UROVNE = s.HRA + "/Mapy/Ctverce"             # úrovně sousedních čtverců
MODELY = s.HRA + "/Ctverce"                  # jejich modely
DALKA = s.HRA + "/Dalka"                     # zjednodušené čtverce, ty jsou ve hře pořád
NACIST, ZAHODIT = 45000.0, 60000.0           # jak daleko od hráče se čtverec načte a kdy se zase zahodí (cm)

# Dokud není podrobný čtverec vidět, stojí na jeho místě zjednodušený.
LOGIKA = """
(event `self.ReceiveTick` (params (DeltaSeconds))
  (bind hrac (`GameplayStatics.GetPlayerPawn` 0))
  (if (`KismetSystemLibrary.IsValid` hrac)
    (bind kde (`%(M)sSubtract_VectorVector` (`Actor.K2_GetActorLocation` hrac) (`Actor.K2_GetActorLocation` self)))
    (bind dx (`%(M)sFMax` (- (`%(M)sAbs` (.x kde)) (`self.Pul`)) 0.0))
    (bind dy (`%(M)sFMax` (- (`%(M)sAbs` (.y kde)) (`self.Pul`)) 0.0))
    (set `self.Dal` (`%(M)sSqrt` (+ (* dx dx) (* dy dy))))
    (if (and (not (`self.Nacteny`)) (< (`self.Dal`) %(nacist)s))
      (bind (ok u) (`LevelStreamingDynamic.LoadLevelInstance` (`self.Uroven`) (0 0 0) (`%(M)sMakeRotator` 0.0 0.0 0.0)))
      (set `self.Cast` u)
      (set `self.Nacteny` ok))
    (if (and (`self.Nacteny`) (> (`self.Dal`) %(zahodit)s))
      (`SceneComponent.SetVisibility` (`self.Dalka`) true false)
      (`LevelStreaming.SetIsRequestingUnloadAndRemoval` (`self.Cast`) true)
      (set `self.Nacteny` false))
    (if (`self.Nacteny`)
      (`SceneComponent.SetVisibility` (`self.Dalka`) (not (`LevelStreaming.IsLevelVisible` (`self.Cast`))) false))))
"""


def jmeno(sloupec, rada):
    """Stejná jména dává pipeline/nastaveni.py."""
    if (sloupec, rada) == (0, 0):
        return CENTRUM
    casti = ["{}{}".format("vz"[v < 0] if osa == 0 else "sj"[v < 0], abs(v)) for osa, v in enumerate((sloupec, rada)) if v]
    return "_".join(["plzen"] + casti)


def seznam():
    """Jména všech čtverců mapy, centrum první."""
    with open(os.environ.get("GRANDTOUR_MAPA") or os.path.join(KOREN, "mapa.json"), encoding="utf-8") as f:            # jinou mapu si nastaví jen zkouška
        klice = [tuple(k) for k in json.load(f)["ctverce"]]
    return [jmeno(*k) for k in sorted(klice, key=lambda k: (k != (0, 0), max(abs(k[0]), abs(k[1])), k))]


def slozka(nazev):
    return os.path.join(KOREN, "vystup", nazev)


def uroven(nazev):
    return s.MAPA if nazev == CENTRUM else UROVNE + "/" + nazev


def popis(nazev):
    cesta = os.path.join(slozka(nazev), "unreal_import.json")
    if not os.path.isfile(cesta):
        raise s.Chyba("Nenašel jsem data v {}.\nVyrobí je priprav_mapu.py, složky do_unrealu a vystup musí zůstat vedle sebe.".format(slozka(nazev)))
    with open(cesta, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- dálka

def materialy_dalky(vzhled):
    """{jméno části modelu: materiál}. Obrázek země má každý čtverec vlastní, zbytek je pro všechny stejný."""
    V = unreal.MaterialProperty
    zem = vzhled.Material("M_DalkaZem")
    o = zem.uzel("TextureSampleParameter2D", parameter_name="Povrch", texture=s.nacti("/Engine/EngineResources/DefaultTexture"), sampler_type=unreal.MaterialSamplerType.SAMPLERTYPE_COLOR)
    zem.vystup((o, "RGB"), V.MP_BASE_COLOR)
    zem.vystup(zem.vypocet("Lampy", "return B * A * L * float3(1.0, 0.72, 0.42) * {};".format(SVETLO_LAMP), 3, B=(o, "RGB"), A=(o, "A"), L=zem.denni("Lampy")), V.MP_EMISSIVE_COLOR)
    zem.vystup(zem.cislo(0.92), V.MP_ROUGHNESS)
    zem.vystup(zem.cislo(0.25), V.MP_SPECULAR)

    domy = vzhled.Material("M_DalkaDomy")
    okno = domy.vypocet("Okno", "const float2 f = frac(U);\nconst float a = fwidth(U.x) + fwidth(U.y);\n"
                        "const float o = step(0.28, f.x) * step(f.x, 0.72) * step(0.30, f.y) * step(f.y, 0.78);\n"
                        "return lerp(o, 0.21, saturate(a * 1.5 - 0.3)).xx;", 2, U=domy.uzel("TextureCoordinate"))
    domy.vystup(domy.vypocet("Zed", "return lerp(B, float3(0.035, 0.04, 0.05), O.x);", 3, B=domy.barva_bodu(), O=okno), V.MP_BASE_COLOR)
    domy.vystup(domy.vypocet("Okna", "const float2 p = floor(U);\nconst float n = frac(sin(dot(float3(p, A * 255.0), float3(12.9898, 78.233, 37.719))) * 43758.5453);\n"
                             "const float druh = frac(n * 61.80), jas = 0.45 + 0.75 * frac(n * 75.49);\n"
                             "const float3 c = druh < 0.66 ? float3(1.0, 0.72, 0.42) : druh < 0.93 ? float3(1.0, 0.97, 0.90) : float3(0.30, 0.48, 1.0);\n"
                             "return c * jas * step(n, N) * O.x * {} * step(0.5, p.y + 0.5);".format(vzhled.JAS_OKEN * 0.5), 3,
                             U=domy.uzel("TextureCoordinate"), A=(domy.uzel("VertexColor"), "A"), N=domy.denni("Okna"), O=okno), V.MP_EMISSIVE_COLOR)
    domy.vystup(domy.vypocet("Lesk", "return lerp(0.9, 0.25, O.x).xx;", 2, O=okno), V.MP_ROUGHNESS)

    barva = vzhled.Material("M_DalkaBarva")
    barva.vystup(barva.barva_bodu(), V.MP_BASE_COLOR)
    barva.vystup(barva.cislo(0.9), V.MP_ROUGHNESS)
    barva.vystup(barva.cislo(0.25), V.MP_SPECULAR)
    return {"dalka_zem": zem.hotovo(), "dalka_domy": domy.hotovo(), "dalka_barva": barva.hotovo()}


SVETLO_LAMP = 0.35           # jak jasné jsou v noci z dálky kaluže světla pod lampami


def model_dalky(nazev, materialy, vzhled, importuj_soubor):
    """Zjednodušený čtverec: model a obrázek jeho země."""
    model = importuj_soubor(os.path.join(slozka(nazev), "dalka.glb"), "{}/{}".format(DALKA, nazev))[0]
    obrazek = s.importuj_obrazek(os.path.join(slozka(nazev), "dalka.png"), "{}/{}".format(DALKA, nazev), "T_" + nazev)
    mi = s.odstin("{}/{}".format(DALKA, nazev), "MI_" + nazev, materialy["dalka_zem"], obrazky={"Povrch": obrazek})
    vzhled.obarvi(model, dict(materialy, dalka_zem=mi))
    model.get_editor_property("body_setup").set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_SIMPLE_AS_COMPLEX)
    nastroj = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    nanite = nastroj.get_nanite_settings(model)
    nanite.set_editor_property("enabled", True)
    nastroj.set_nanite_settings(model, nanite, apply_changes=True)
    s.uloz(model)


def do_mapy(nazvy, pridej, oznac):
    """V otevřeném centru postaví za každý další čtverec jeho zjednodušený tvar, který si podrobnou úroveň načítá sám."""
    bp = s.blueprint(s.HRA + "/Mapy", "BP_Ctverec", unreal.Actor)
    s.cast(bp, unreal.StaticMeshComponent, "Dalka", None, mobility=unreal.ComponentMobility.MOVABLE)
    s.promenne(bp, Uroven="String", Pul="Float", Dal="Float", Nacteny="Boolean", Cast="LevelStreamingDynamic Object Reference")
    for j in ("Uroven", "Pul"):
        unreal.BlueprintEditorLibrary.set_blueprint_variable_instance_editable(bp, j, True)
    s.zapis_text(bp, LOGIKA % dict(M="KismetMathLibrary.", nacist=NACIST, zahodit=ZAHODIT))
    s.zridka(bp, 0.2)
    s.uloz(bp)
    for nazev in nazvy:
        p = popis(nazev)
        h = pridej(bp.generated_class(), "Ctverec " + nazev, "Ctverce", (*p["posun"], 0.0) if len(p["posun"]) == 2 else p["posun"])
        h.set_editor_property("Uroven", uroven(nazev))
        h.set_editor_property("Pul", p["strana"] / 2.0)
        dil = h.get_component_by_class(unreal.StaticMeshComponent)
        dil.set_static_mesh([a for a in map(s.L.load_asset, s.L.list_assets("{}/{}".format(DALKA, nazev))) if isinstance(a, unreal.StaticMesh)][0])
        dil.set_collision_profile_name("NoCollision")
        dil.set_editor_property("affect_distance_field_lighting", False)
