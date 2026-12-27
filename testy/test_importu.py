"""Zkouška importního skriptu bez Unrealu:  python testy/test_importu.py

Nahradí modul `unreal` jednoduchou napodobeninou, která čte skutečné soubory GLB. Neověřuje
Unreal samotný, ale to, že skript projde celý a že pozná špatně naimportovaný model. Zkouší se s centrem a jedním
sousedním čtvercem, ostatní se importují úplně stejně.
"""
import importlib
import json
import os
import runpy
import sys
import tempfile
import types
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

KOREN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOREN))
from pipeline import glb, nastaveni as N  # noqa: E402

CENTRUM, SOUSED = "/Game/GrandTour/Mapy/plzen_centrum", "/Game/GrandTour/Mapy/Ctverce/plzen_v1"


def data(nazev, soubor):
    return json.loads((KOREN / "vystup" / nazev / soubor).read_text(encoding="utf-8"))


STROMU = {m: len(data(m.split("/")[-1], "stromy.json")["stromy"]) for m in (CENTRUM, SOUSED)}
VYBAVENI = {m: {k: len(v) for k, v in data(m.split("/")[-1], "vybaveni.json")["kusy"].items()} for m in (CENTRUM, SOUSED)}
POPIS = data("plzen_centrum", "unreal_import.json")
BLOKU = {m: {s["slozka"]: len(s["bloky"]) for s in data(m.split("/")[-1], "unreal_import.json")["soubory"]} for m in (CENTRUM, SOUSED)}
MODELU = sum(BLOKU[CENTRUM].values())
SOUSED_CM = data("plzen_v1", "unreal_import.json")["posun"]
# části staveb i s křídly dveří, ručičky na každém ciferníku a kusy vybavení
PAMATEK = sum(sum("_rucicka_" not in m and "_ks_" not in m for m in p["modely"]) + 2 * len(p["hodiny"]) + len(p["kusy"]) for p in POPIS["pamatky"])
PAMATKY = tuple(p["nazev"] for p in POPIS["pamatky"])
STARY_SNIMEK = "/Game/GrandTour/plzen_centrum/teren/teren"
STARY_BLOK = "/Game/GrandTour/plzen_centrum/znaceni/znaceni/StaticMeshes/znaceni_99.znaceni_99"


def napodobenina(rezim):
    u = types.ModuleType("unreal")
    stav = u.stav = dict(assety={}, herci=[], mapy={}, znacky={}, otevreno=None, okna=[], poradi=[])

    class Vector:
        def __init__(self, x=0.0, y=0.0, z=0.0): self.x, self.y, self.z = map(float, (x, y, z))

    class Rotator:
        def __init__(self, roll=0.0, pitch=0.0, yaw=0.0): self.roll, self.pitch, self.yaw = roll, pitch, yaw

    class Object:
        VLASTNOSTI = ()
        def __init__(self): self._v = {}
        def set_editor_property(self, n, h):
            assert n in self.VLASTNOSTI, f"{type(self).__name__} nemá vlastnost {n}"
            self._v[n] = h
        def get_editor_property(self, n):
            assert n in self.VLASTNOSTI, f"{type(self).__name__} nemá vlastnost {n}"
            return self._v.get(n)

    class AssetImportTask(Object):
        VLASTNOSTI = ("filename", "destination_path", "destination_name", "automated", "replace_existing", "save", "async_")
    class BodySetup(Object): VLASTNOSTI = ("collision_trace_flag", "agg_geom")
    class MeshNaniteSettings(Object): VLASTNOSTI = ("enabled",)
    class MeshBuildSettings(Object): VLASTNOSTI = ("use_full_precision_u_vs",)
    class Asset(Object):
        """Cokoli, co se dá založit a nastavit: obrázek, materiál, typ porostu. Vlastnosti nehlídá."""
        cesta = ""
        def set_editor_property(self, n, h): self._v[n] = h
        def get_editor_property(self, n): return self._v.get(n)
        def get_name(self): return self.cesta.split("/")[-1]
        def get_path_name(self): return self.cesta
    for jmeno in ("Material", "Texture2D", "MaterialInstanceConstant", "FoliageType", "MaterialParameterCollection"):
        setattr(u, jmeno, type(jmeno, (Asset,), {}))
    class FoliageType_InstancedStaticMesh(u.FoliageType):
        def __init__(self): super().__init__(); self._v["body_instance"] = Asset()
    Material = u.Material

    class StaticMesh(Object):
        VLASTNOSTI = ("body_setup", "static_materials")
        def __init__(self, jmeno, body, troj, casti=()):
            super().__init__(); self.jmeno, self.body, self.troj = jmeno, body, troj
            self.podrobnosti = {0: len(troj)}
            self._v["static_materials"] = []
            self._v["body_setup"] = BodySetup(); self.nanite = MeshNaniteSettings(); self.nanite._v["enabled"] = True; self.stavba = MeshBuildSettings()
            for c in casti:
                s = Asset(); s.set_editor_property("material_slot_name", c); self._v["static_materials"].append(s)
        def obarveno(self): return all(s.get_editor_property("material_interface") is not None for s in self._v["static_materials"])
        def get_path_name(self): return next(c for c, a in stav["assety"].items() if a is self)
        def get_name(self): return self.jmeno
        def get_bounding_box(self):
            return types.SimpleNamespace(min=Vector(*self.body.min(0)), max=Vector(*self.body.max(0)))

    class Transform:
        def __init__(self, location, rotation, scale): self.location, self.rotation, self.scale = location, rotation, scale

    class Actor(Object):
        VLASTNOSTI = ("tags", "Uroven", "Pul")
        def __init__(self, misto=None): super().__init__(); self.misto, self.model, self.dil, self.yaw = misto, None, None, 0.0
        def set_actor_label(self, t): self.label = t
        def set_folder_path(self, t): self.slozka = t
        def actor_has_tag(self, t): return t in (self._v.get("tags") or [])
        def get_component_by_class(self, t):
            if t is not StaticMeshComponent: return t()
            self.dil = self.dil or t()
            return self.dil

    class StaticMeshComponent(Object):
        VLASTNOSTI = ("cast_shadow", "visible", "bounds_scale", "affect_dynamic_indirect_lighting", "affect_distance_field_lighting")
        kolize = "BlockAll"
        def set_collision_profile_name(self, n): self.kolize = n

    class Komponenta(Object):
        VLASTNOSTI = ("atmosphere_sun_light", "real_time_capture", "intensity", "start_distance")
        def set_mobility(self, m): pass

    for jmeno in ("DirectionalLight", "SkyAtmosphere", "SkyLight", "ExponentialHeightFog", "PlayerStart"):
        setattr(u, jmeno, type(jmeno, (Actor,), {}))
    class PostProcessVolume(Actor):
        VLASTNOSTI = ("tags", "unbound", "settings")
        def __init__(self, misto=None): super().__init__(misto); self._v["settings"] = Asset()
    u.PostProcessVolume = PostProcessVolume
    u.DirectionalLightComponent = type("DirectionalLightComponent", (Komponenta,), {})
    u.SkyLightComponent = type("SkyLightComponent", (Komponenta,), {})
    u.ExponentialHeightFogComponent = type("ExponentialHeightFogComponent", (Komponenta,), {})

    class InstancedStaticMeshComponent:
        def __init__(self, n): self.n = n
        def get_instance_count(self): return self.n

    class InstancedFoliageActor(Actor):
        """Porost: jeden objekt v mapě, stromy v něm nejsou samostatné."""
        def __init__(self): super().__init__(); self.porost = {}
        def get_components_by_class(self, t): return [t(len(v)) for v in self.porost.values()]
        @staticmethod
        def _najdi(zaloz=False):
            for h in stav["herci"]:
                if isinstance(h, InstancedFoliageActor): return h
            if zaloz: stav["herci"].append(InstancedFoliageActor()); return stav["herci"][-1]
        @staticmethod
        def add_instances(svet, typ, transformace):
            assert typ.get_editor_property("mesh") is not None
            InstancedFoliageActor._najdi(True).porost.setdefault(typ.cesta, []).extend(transformace[:-1] if rezim == "ztraceny_strom" else transformace)
        @staticmethod
        def remove_all_instances(svet, typ):
            h = InstancedFoliageActor._najdi()
            if h: h.porost.pop(typ.cesta, None)

    def nacti(uloha):
        slozka = uloha.get_editor_property("destination_path")
        assert uloha.get_editor_property("async_") is False
        soubor = uloha.get_editor_property("filename")
        if soubor.endswith(".png"):
            t = u.Texture2D(); t.cesta = slozka + "/" + uloha.get_editor_property("destination_name")
            stav["assety"][t.cesta] = t
            return
        with open(soubor, "rb") as f:
            hlavicka = f.read(20); popis = json.loads(f.read(int.from_bytes(hlavicka[12:16], "little")))
        slot = {m["name"]: [popis["materials"][p["material"]]["name"] for p in m["primitives"]] for m in popis["meshes"]}
        pamatka = Path(soubor).stem.split("_")[0] in PAMATKY
        if pamatka or soubor.endswith(("stromy.glb", "ulice.glb", "auta.glb")):       # u stromů a lamp se špatné rozměry nezkoušejí, jen úplnost
            for n, (b, t) in glb.precti(soubor).items():
                if pamatka and rezim == "pamatka_metry": b = b / 100.0
                stav["assety"][f"{slozka}/StaticMeshes/{n}"] = StaticMesh(n, b.astype(float)[:, [0, 2, 1]] * 100.0, t, slot[n])
            return
        modely = {}
        for n, (b, t) in glb.precti(soubor).items():
            b = b.astype(float)[:, [0, 2, 1]] * (1.0 if rezim == "metry" else 100.0)
            if rezim == "zrcadlo": b = b * [1, -1, 1]
            if rezim == "otocene": b = b[:, [1, 0, 2]] * [-1, 1, 1]
            if rezim == "vycentrovane": b = b - (b.min(0) + b.max(0)) / 2
            modely[n] = (b, t)
        if rezim == "spojene":
            posun = np.cumsum([0] + [len(b) for b, _ in modely.values()])
            modely = {"cele": (np.concatenate([b for b, _ in modely.values()]),
                               np.concatenate([t + p for (_, t), p in zip(modely.values(), posun)]))}
        for n, (b, t) in modely.items():
            sloty = slot.get(n) or sorted({x for v in slot.values() for x in v})
            stav["assety"][f"{slozka}/StaticMeshes/{n}.{n}"] = StaticMesh(n, b, t, sloty + ["neznamy"] * (rezim == "cizi_material"))
        stav["assety"][f"{slozka}/Materials/m.m"] = Material()

    class Nastroje:
        def import_asset_tasks(self, ulohy):
            for x in ulohy: nacti(x)
        def create_asset(self, jmeno, slozka, trida, tovarna):
            a = trida(); a.cesta = f"{slozka}/{jmeno}"; assert a.cesta not in stav["assety"]
            stav["assety"][a.cesta] = a
            return a

    class EditorAssetLibrary:
        @staticmethod
        def load_asset(c): return c if c in stav["mapy"] else stav["assety"].get(c)
        @staticmethod
        def does_asset_exist(c): return c in stav["assety"] or c in stav["mapy"]
        @staticmethod
        def set_metadata_tag(svet, klic, hodnota): stav["znacky"][stav["otevreno"], klic] = hodnota
        @staticmethod
        def get_metadata_tag(mapa, klic): return stav["znacky"].get((mapa, klic), "")
        @staticmethod
        def find_package_referencers_for_asset(c, nacti=False): return []
        @staticmethod
        def delete_asset(c): del stav["assety"][c]; return True
        @staticmethod
        def does_directory_exist(c): return any(a.startswith(c + "/") for a in stav["assety"])
        @staticmethod
        def list_assets(c, recursive=True): return [a for a in stav["assety"] if a.startswith(c + "/") and (recursive or "/" not in a[len(c) + 1:])]
        @staticmethod
        def save_loaded_asset(a, only_if_is_dirty=True): return True
        @staticmethod
        def duplicate_asset(odkud, kam):
            v = stav["assety"][odkud]; stav["assety"][kam] = StaticMesh(kam.split("/")[-1], v.body, v.troj, [str(s.get_editor_property("material_slot_name")) for s in v.get_editor_property("static_materials")])
            return stav["assety"][kam]
        @staticmethod
        def delete_directory(c):
            stav["assety"] = {k: a for k, a in stav["assety"].items() if not k.startswith(c + "/")}
            return True

    class MaterialEditingLibrary:
        """Materiály se tu neskládají doopravdy, hlídá se jen, že se nikdo neptá na neexistující uzel."""
        @staticmethod
        def create_material_expression(m, trida, x, y): return trida()
        connect_material_expressions = staticmethod(lambda a, va, b, vb: a is not None and b is not None)
        connect_material_property = staticmethod(lambda a, va, kam: a is not None)
        delete_all_material_expressions = recompile_material = update_material_instance = staticmethod(lambda m: None)
        set_material_instance_parent = staticmethod(lambda mi, m: None)
        set_material_instance_texture_parameter_value = set_material_instance_scalar_parameter_value = staticmethod(lambda mi, n, h: True)

    class EditorAssetSubsystem:
        def list_assets(self, slozka, recursive=True, include_folder=False): return [a for a in stav["assety"] if a.startswith(slozka + "/")]
        def load_asset(self, c): return stav["assety"][c]
        def does_asset_exist(self, c): return c in stav["mapy"]
        def save_loaded_asset(self, a, only_if_is_dirty=True): return True

    class EditorActorSubsystem:
        def _vloz(self, h): stav["herci"].append(h); return h
        def spawn_actor_from_object(self, o, misto, otoceni, transient=False):
            h = Actor(misto); h.model, h.yaw = o, otoceni.yaw * (-1 if rezim == "pamatka_opacne" else 1); return self._vloz(h)
        def spawn_actor_from_class(self, t, misto, otoceni, transient=False): return self._vloz(t(misto))
        def get_all_level_actors(self): return list(stav["herci"])
        def destroy_actors(self, hs): stav["herci"][:] = [h for h in stav["herci"] if h not in hs]; return True

    class LevelEditorSubsystem:
        def new_level(self, c, is_partitioned_world=False): stav["poradi"].append("nova"); stav["herci"] = stav["mapy"][c] = []; stav["otevreno"] = c; return True
        def load_level(self, c): stav["poradi"].append("otevrena"); stav["herci"], stav["otevreno"] = stav["mapy"].get(c), c; return c in stav["mapy"]
        def save_current_level(self): stav["poradi"].append("ulozena"); return True

    class StaticMeshEditorSubsystem:
        def get_nanite_settings(self, m): return m.nanite
        def set_nanite_settings(self, m, n, apply_changes=True): m.nanite = n
        def get_lod_build_settings(self, m, i): return m.stavba
        def set_lod_build_settings(self, m, i, v): m.stavba = v
        def set_lod_from_static_mesh(self, m, i, zdroj, j, stejne): m.podrobnosti[i] = len(zdroj.troj); return i
        def set_lod_screen_sizes(self, m, v): assert len(v) == len(m.podrobnosti); return True

    class UnrealEditorSubsystem:
        def get_editor_world(self): return "svet"
        def set_level_viewport_camera_info(self, a, b): pass

    class SystemLibrary:
        @staticmethod
        def get_engine_version(): return "napodobenina"
        is_unattended = staticmethod(lambda: False)
        collect_garbage = staticmethod(lambda: None)
        @staticmethod
        def line_trace_single(svet, a, b, kanal, presne, ignoruj, kresli):
            if rezim == "bez_kolizi": return None
            nej = None
            for h in stav["herci"]:
                if h.model is None or h in ignoruj or h.dil and h.dil.kolize == "NoCollision": continue
                s, c = np.sin(np.radians(h.yaw)), np.cos(np.radians(h.yaw))                  # kladné otočení v Unrealu jde od osy X k ose Y
                zpet = (h.model.body @ np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]]) + [h.misto.x, h.misto.y, h.misto.z])[:, [0, 2, 1]]
                v = nejvyssi({"m": (zpet, h.model.troj)}, a.x, a.y, a.z)
                nej = v if nej is None else nej if v is None else max(nej, v)
            if nej is None: return None
            return types.SimpleNamespace(to_tuple=lambda: (True, False, 0.5, 1.0, None, Vector(a.x, a.y, nej)))

    class EditorLoadingAndSavingUtils:
        @staticmethod
        def save_dirty_packages_with_dialog(a, b): stav["poradi"].append("dotaz"); return rezim != "zruseno"

    class ScopedSlowTask:
        def __init__(self, n, t): self.zbyva = n
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def make_dialog(self, zrusit=False): pass
        def enter_progress_frame(self, n=1, t=""): self.zbyva -= n; assert self.zbyva >= 0

    from pipeline.do_unrealu import nejvyssi_plocha as nejvyssi
    # výčty a drobné třídy, na kterých nezáleží
    class Vycet:
        def __getattr__(self, n): return n
    for n in ("MaterialProperty", "TextureCompressionSettings", "MaterialSamplerType", "BlendMode", "TranslucencyLightingMode", "MaterialShadingModel", "CustomMaterialOutputType",
              "WorldPositionIncludedOffsets", "MaterialPositionTransformSource", "MaterialVectorCoordTransformSource", "MaterialVectorCoordTransform"):
        setattr(u, n, Vycet())
    for n in ("MaterialFactoryNew", "MaterialInstanceConstantFactoryNew", "FoliageType_InstancedStaticMeshFactory", "CustomInput", "MaterialParameterCollectionFactoryNew", "CollectionScalarParameter",
              *["MaterialExpression" + x for x in ("Multiply", "Constant", "Constant3Vector", "TextureSampleParameter2D", "Power", "VertexColor", "TextureCoordinate",
                "ScalarParameter", "LinearInterpolate", "Add", "Panner", "PerInstanceRandom", "TwoSidedSign", "Custom", "WorldPosition", "ComponentMask", "CollectionParameter",
                "PixelNormalWS", "VertexNormalWS", "Fresnel", "CameraPositionWS", "ActorPositionWS", "Transform", "TransformPosition")]):
        setattr(u, n, type(n, (Asset,), {}))
    u.LinearColor = u.Vector4 = lambda *a: a
    class KAggregateGeom:
        def import_text(self, t): self.t = t
    u.AssetToolsHelpers = types.SimpleNamespace(get_asset_tools=Nastroje)
    u.get_editor_subsystem = lambda t: t()
    u.CollisionTraceFlag = types.SimpleNamespace(CTF_USE_COMPLEX_AS_SIMPLE="presne", CTF_USE_SIMPLE_AS_COMPLEX="kmen")
    u.ComponentMobility = types.SimpleNamespace(MOVABLE=2, STATIC=0)
    u.TraceTypeQuery = types.SimpleNamespace(ECC_VISIBILITY=0)
    u.DrawDebugTrace = types.SimpleNamespace(NONE=0)
    u.AppMsgType = types.SimpleNamespace(OK=0)
    u.EditorDialog = types.SimpleNamespace(show_message=lambda n, t, d: stav["okna"].append((n, t)))
    u.log = u.log_warning = u.log_error = lambda t: None
    for t in (Vector, Rotator, Object, AssetImportTask, StaticMesh, StaticMeshComponent, EditorAssetSubsystem, EditorActorSubsystem, LevelEditorSubsystem,
              StaticMeshEditorSubsystem, UnrealEditorSubsystem, SystemLibrary, EditorLoadingAndSavingUtils, ScopedSlowTask,
              Transform, InstancedStaticMeshComponent, InstancedFoliageActor, FoliageType_InstancedStaticMesh, EditorAssetLibrary, MaterialEditingLibrary,
              KAggregateGeom):
        setattr(u, t.__name__, t)
    return u


def spust(rezim, opakovani=1, soused=(1, 0), zbytky=()):
    u = sys.modules["unreal"] = napodobenina(rezim)
    for cesta in zbytky:                                                        # modely, které v projektu zůstaly z dřívějška
        u.stav["assety"][cesta] = u.StaticMesh(cesta.split(".")[-1], np.zeros((3, 3)), np.array([[0, 1, 2]]))
    for cast in ("Materials", "Textures"):                                      # zbytek po dřívější verzi mapy
        u.stav["assety"][f"{STARY_SNIMEK}/{cast}/ortofoto.ortofoto"] = object()
    u.stav["assety"][STARY_BLOK] = u.StaticMesh("znaceni_99", np.zeros((3, 3)), np.array([[0, 1, 2]]))
    # Blueprint pro načítání čtverců a vzhled dálky se zkouší až ve skutečném editoru, tady se jen hlídá, že se na ně dostane.
    for m in ("denni_doba", "stavebnice", "vzhled", "pamatky", "ctverce"):
        sys.modules.pop(m, None)
    sys.path.insert(0, str(KOREN / "do_unrealu"))
    import ctverce
    u.stav["dalky"], u.stav["ctverce"] = [], []
    ctverce.materialy_dalky = lambda vzhled: {"dalka_barva": next(a for a in u.stav["assety"].values() if isinstance(a, u.Material))}
    ctverce.model_dalky = lambda nazev, *_: u.stav["dalky"].append(nazev)
    ctverce.do_mapy = lambda nazvy, pridej, oznac: u.stav["ctverce"].append((u.stav["otevreno"], list(nazvy)))
    importlib.reload = lambda m: m
    with tempfile.TemporaryDirectory() as docasna:
        os.environ["GRANDTOUR_MAPA"] = str(Path(docasna) / "mapa.json")
        Path(os.environ["GRANDTOUR_MAPA"]).write_text(json.dumps(dict(ctverce=[list(soused), [0, 0]])), encoding="utf-8")
        for _ in range(opakovani):
            runpy.run_path(str(KOREN / "do_unrealu" / "importuj.py"), run_name="__main__")
    return u.stav


# režim, čím má začínat výsledné okno, počet modelů v centru (sousední čtverec se importuje před ním)
VSE = MODELU + PAMATEK
REZIMY = [("spravne", "Mapa je hotová", VSE), ("spojene", "Mapa je hotová", len(BLOKU[CENTRUM]) + PAMATEK), ("vycentrovane", "Mapa je hotová", VSE),
          ("zrcadlo", "Import se nepovedl", 0), ("otocene", "Import se nepovedl", 0), ("metry", "Import se nepovedl", 0),
          ("bez_kolizi", "Mapa je v editoru, ale", VSE), ("zruseno", "Import se nepovedl", 0),
          ("cizi_material", "Import se nepovedl", 0), ("ztraceny_strom", "Mapa je v editoru, ale", VSE),
          ("pamatka_metry", "Import se nepovedl", 0), ("pamatka_opacne", "Mapa je v editoru, ale", VSE)]


def zkus(rezim, nadpis, modelu):
    stav = spust(rezim)
    pocet = sum(h.model is not None for h in stav["mapy"].get(CENTRUM, []))
    ok = stav["okna"][0][0].startswith(nadpis) and pocet == modelu
    return ok, f"{rezim} → {stav['okna'][0][0]} | modelů v mapě: {pocet}" + ("" if ok else "\n" + stav["okna"][0][1])


def dvakrat():
    """Druhé spuštění musí v centru všechno nahradit, ne přidat podruhé, a sousední čtverec, na kterém se nic nezměnilo, přeskočit."""
    stav = spust("spravne", 2)
    soused, centrum = stav["mapy"][SOUSED], stav["mapy"][CENTRUM]
    zasazeno_u_souseda = sum(len(v) for h in soused if type(h).__name__ == "InstancedFoliageActor" for v in h.porost.values())
    modely_souseda = [h for h in soused if h.model]
    soused_ok = len(modely_souseda) == sum(BLOKU[SOUSED].values()) and zasazeno_u_souseda == STROMU[SOUSED] + sum(VYBAVENI[SOUSED].values()) and all(
        [h.misto.x, h.misto.y] == SOUSED_CM[:2] for h in modely_souseda) and stav["dalky"] == ["plzen_v1"] and stav["ctverce"] == [(CENTRUM, ["plzen_v1"])] * 2 and stav["otevreno"] == CENTRUM
    stav["herci"] = centrum
    presne = all(h.model.get_editor_property("body_setup").get_editor_property("collision_trace_flag") == "presne"
                 and h.model.nanite.get_editor_property("enabled") is False
                 and (h.model.jmeno.startswith(PAMATKY) or h.model.stavba.get_editor_property("use_full_precision_u_vs")) for h in stav["herci"] if h.model and (not h.model.jmeno.startswith(PAMATKY) or h.model.jmeno.endswith("_kolize")))
    stromy = [h for h in stav["herci"] if type(h).__name__ == "InstancedFoliageActor"]
    zasazeno = sum(len(v) for h in stromy for v in h.porost.values())
    sm = {c: a for c, a in stav["assety"].items() if "/Stromy/SM_" in c}
    stromy_ok = zasazeno == STROMU[CENTRUM] + sum(VYBAVENI[CENTRUM].values()) and len(sm) == 11 and all(
        len(a.podrobnosti) == 3 and a.podrobnosti[0] > a.podrobnosti[1] > a.podrobnosti[2]
        and a.obarveno() for a in sm.values())
    podle_typu = {c.split("/FT_")[-1]: len(v) for h in stromy for c, v in h.porost.items() if "/Ulice/" in c}
    ulice = [a for c, a in stav["assety"].items() if "/Ulice/Modely_" in c and type(a).__name__ == "StaticMesh"]
    ulice_ok = podle_typu == VYBAVENI[CENTRUM] and len(ulice) == sum(len(data("ulice", f)["modely"]) for f in ("ulice.json", "auta.json")) and all(a.obarveno() and a.nanite.get_editor_property("enabled") == (a.jmeno != "pristresek") for a in ulice)
    modely = [h for h in stav["herci"] if h.model]
    obarveno = all(h.model.obarveno() for h in modely)
    # Do čar, kolejí a viditelných částí památek se nenaráží, do jejich dveří, vybavení a do všeho ostatního ano. Tvar na narážení zase není vidět.
    narazi = {n for p in POPIS["pamatky"] for n in p["obrysy"]} | {d["model"] for p in POPIS["pamatky"] for d in p["dvere"]} | {p["nazev"] + "_kolize" for p in POPIS["pamatky"]}
    pamatky = [h for h in modely if h.model.jmeno.startswith(PAMATKY)]
    kolize_ok = all((h.dil is not None and h.dil.kolize == "NoCollision") == (h.model.jmeno.startswith("znaceni") or h in pamatky and h.model.jmeno not in narazi) for h in modely)
    skla = [h for h in pamatky if "_okno_" in h.model.jmeno]              # okna musí propouštět světlo dovnitř
    dvere = [h for h in pamatky if "_dvere_" in h.model.jmeno]
    pamatky_ok = len(pamatky) == PAMATEK and len(dvere) == sum(len(p["dvere"]) for p in POPIS["pamatky"]) and all(
        h.model.get_editor_property("body_setup").get_editor_property("agg_geom") for h in dvere) and len(skla) == sum(len(p["okna"]) for p in POPIS["pamatky"]) and all(
        h.dil.get_editor_property("cast_shadow") is False and h.dil.get_editor_property("affect_dynamic_indirect_lighting") is False for h in skla) and all(
        (h.dil.get_editor_property("visible") is False) == h.model.jmeno.endswith("_kolize")
        and h.model.nanite.get_editor_property("enabled") == (not h.model.jmeno.endswith("_kolize") and "_rucicka_" not in h.model.jmeno) for h in pamatky)
    uklizeno = STARY_BLOK not in stav["assety"] and not any(c.endswith("/ortofoto.ortofoto") for c in stav["assety"])
    casti = dict(pocet=len(stav["herci"]) == VSE + 6 + 1, soused=soused_ok, pamatky=pamatky_ok, presne=presne, stromy=stromy_ok, ulice=ulice_ok, obarveno=obarveno, kolize=kolize_ok, uklizeno=uklizeno,
                 poradi=stav["poradi"] == ["dotaz", "nova", "ulozena"] * 2 + ["ulozena"] + ["dotaz", "otevrena", "ulozena", "ulozena"])
    ok = all(casti.values())
    return ok, (f"dvakrát po sobě → {'' if ok else [k for k, v in casti.items() if not v]} objektů v centru: {len(stav['herci'])} | v sousedním čtverci: {len(soused)} | stromů: {STROMU[CENTRUM]} | lamp, laviček, košů a aut: {sum(podle_typu.values())} "
                f"| {stav['poradi']}")


def les():
    """Čtverec, ve kterém není žádná budova ani značka: prázdný soubor se přeskočí a modely z minulého importu zmizí."""
    for soused in json.loads((KOREN / "mapa.json").read_text(encoding="utf-8"))["ctverce"]:
        nazev = N.jmeno(*soused)
        bloky = {s["slozka"]: len(s["bloky"]) for s in data(nazev, "unreal_import.json")["soubory"]} if (KOREN / "vystup" / nazev / "unreal_import.json").exists() else {}
        if bloky and not bloky["budovy"] and not bloky["znacky"]:
            break
    else:
        return True, "les → v mapě není čtverec bez budov, není co zkoušet"
    zbytek = f"/Game/GrandTour/Ctverce/{nazev}/budovy/budovy/StaticMeshes/budovy_03.budovy_03"
    stav = spust("spravne", soused=soused, zbytky=[zbytek])
    pocet = sum(h.model is not None for h in stav["mapy"].get(f"/Game/GrandTour/Mapy/Ctverce/{nazev}", []))
    ok = stav["okna"][0][0].startswith("Mapa je hotová") and pocet == sum(bloky.values()) and zbytek not in stav["assety"]
    return ok, f"les → {nazev}: {stav['okna'][0][0]} | modelů v mapě: {pocet}" + ("" if ok else f"\n{stav['okna'][0][1]}, zbytek smazaný: {zbytek not in stav['assety']}")


def hlavni():
    zapisuje = [KOREN / "do_unrealu" / "posledni_import.txt", KOREN / "vystup" / "unreal_spolecne.json"]
    puvodni = [f.read_bytes() if f.exists() else None for f in zapisuje]
    selhalo = 0
    with ProcessPoolExecutor(4) as procesy:                 # každá zkouška má vlastní napodobeninu, můžou běžet naráz
        ulohy = [procesy.submit(dvakrat), procesy.submit(les)] + [procesy.submit(zkus, *r) for r in REZIMY]
        for uloha in ulohy[2:] + ulohy[:2]:
            ok, text = uloha.result()
            selhalo += not ok
            print("OK   " if ok else "CHYBA", text)
    for f, obsah in zip(zapisuje, puvodni):                 # skutečný import po zkoušce najde svoje soubory
        if obsah is None:
            f.unlink(missing_ok=True)
        else:
            f.write_bytes(obsah)
    return selhalo


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(hlavni())
