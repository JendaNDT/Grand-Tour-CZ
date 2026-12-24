"""Zkouška importního skriptu bez Unrealu:  python testy/test_importu.py

Nahradí modul `unreal` jednoduchou napodobeninou, která čte skutečné soubory GLB. Neověřuje
Unreal samotný, ale to, že skript projde celý a že pozná špatně naimportovaný model.
"""
import runpy
import sys
import types
from pathlib import Path

import numpy as np

KOREN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOREN))
from pipeline import glb  # noqa: E402


def napodobenina(rezim):
    u = types.ModuleType("unreal")
    stav = u.stav = dict(assety={}, herci=[], mapy=set(), okna=[], poradi=[])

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
        VLASTNOSTI = ("filename", "destination_path", "automated", "replace_existing", "save", "async_")
    class BodySetup(Object): VLASTNOSTI = ("collision_trace_flag",)
    class MeshNaniteSettings(Object): VLASTNOSTI = ("enabled",)
    class Material(Object): pass

    class StaticMesh(Object):
        VLASTNOSTI = ("body_setup",)
        def __init__(self, jmeno, body, troj):
            super().__init__(); self.jmeno, self.body, self.troj = jmeno, body, troj
            self._v["body_setup"] = BodySetup(); self.nanite = MeshNaniteSettings(); self.nanite._v["enabled"] = True
        def get_name(self): return self.jmeno
        def get_bounding_box(self):
            return types.SimpleNamespace(min=Vector(*self.body.min(0)), max=Vector(*self.body.max(0)))

    class Actor(Object):
        VLASTNOSTI = ("tags",)
        def __init__(self, misto=None): super().__init__(); self.misto, self.model = misto, None
        def set_actor_label(self, t): self.label = t
        def set_folder_path(self, t): self.slozka = t
        def actor_has_tag(self, t): return t in (self._v.get("tags") or [])
        def get_component_by_class(self, t): return t()

    class Komponenta(Object):
        VLASTNOSTI = ("atmosphere_sun_light", "real_time_capture")
        def set_mobility(self, m): pass

    for jmeno in ("DirectionalLight", "SkyAtmosphere", "SkyLight", "ExponentialHeightFog", "PlayerStart"):
        setattr(u, jmeno, type(jmeno, (Actor,), {}))
    u.DirectionalLightComponent = type("DirectionalLightComponent", (Komponenta,), {})
    u.SkyLightComponent = type("SkyLightComponent", (Komponenta,), {})

    def nacti(uloha):
        slozka = uloha.get_editor_property("destination_path")
        assert uloha.get_editor_property("async_") is False
        modely = {}
        for n, (b, t) in glb.precti(uloha.get_editor_property("filename")).items():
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
            stav["assety"][f"{slozka}/StaticMeshes/{n}.{n}"] = StaticMesh(n, b, t)
        stav["assety"][f"{slozka}/Materials/m.m"] = Material()

    class Nastroje:
        def import_asset_tasks(self, ulohy):
            for x in ulohy: nacti(x)

    class EditorAssetSubsystem:
        def list_assets(self, slozka, recursive=True, include_folder=False): return [a for a in stav["assety"] if a.startswith(slozka + "/")]
        def load_asset(self, c): return stav["assety"][c]
        def does_asset_exist(self, c): return c in stav["mapy"]
        def save_loaded_asset(self, a, only_if_is_dirty=True): return True

    class EditorActorSubsystem:
        def _vloz(self, h): stav["herci"].append(h); return h
        def spawn_actor_from_object(self, o, misto, otoceni, transient=False):
            h = Actor(misto); h.model = o; return self._vloz(h)
        def spawn_actor_from_class(self, t, misto, otoceni, transient=False): return self._vloz(t(misto))
        def get_all_level_actors(self): return list(stav["herci"])
        def destroy_actors(self, hs): stav["herci"] = [h for h in stav["herci"] if h not in hs]; return True

    class LevelEditorSubsystem:
        def new_level(self, c, is_partitioned_world=False): stav["poradi"].append("nova"); stav["mapy"].add(c); stav["herci"] = []; return True
        def load_level(self, c): stav["poradi"].append("otevrena"); return c in stav["mapy"]
        def save_current_level(self): stav["poradi"].append("ulozena"); return True

    class StaticMeshEditorSubsystem:
        def get_nanite_settings(self, m): return m.nanite
        def set_nanite_settings(self, m, n, apply_changes=True): m.nanite = n

    class UnrealEditorSubsystem:
        def get_editor_world(self): return "svet"
        def set_level_viewport_camera_info(self, a, b): pass

    class SystemLibrary:
        @staticmethod
        def get_engine_version(): return "napodobenina"
        @staticmethod
        def line_trace_single(svet, a, b, kanal, presne, ignoruj, kresli):
            if rezim == "bez_kolizi": return None
            nej = None
            for h in stav["herci"]:
                if h.model is None: continue
                zpet = (h.model.body + [h.misto.x, h.misto.y, h.misto.z])[:, [0, 2, 1]]
                v = nejvyssi({"m": (zpet, h.model.troj)}, a.x, a.y)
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
    u.AssetToolsHelpers = types.SimpleNamespace(get_asset_tools=Nastroje)
    u.get_editor_subsystem = lambda t: t()
    u.CollisionTraceFlag = types.SimpleNamespace(CTF_USE_COMPLEX_AS_SIMPLE="presne")
    u.ComponentMobility = types.SimpleNamespace(MOVABLE=2)
    u.TraceTypeQuery = types.SimpleNamespace(TRACE_TYPE_QUERY1=0)
    u.DrawDebugTrace = types.SimpleNamespace(NONE=0)
    u.AppMsgType = types.SimpleNamespace(OK=0)
    u.EditorDialog = types.SimpleNamespace(show_message=lambda n, t, d: stav["okna"].append((n, t)))
    u.log = u.log_warning = u.log_error = lambda t: None
    for t in (Vector, Rotator, Object, AssetImportTask, StaticMesh, EditorAssetSubsystem, EditorActorSubsystem, LevelEditorSubsystem,
              StaticMeshEditorSubsystem, UnrealEditorSubsystem, SystemLibrary, EditorLoadingAndSavingUtils, ScopedSlowTask):
        setattr(u, t.__name__, t)
    return u


def spust(rezim, opakovani=1):
    u = sys.modules["unreal"] = napodobenina(rezim)
    for _ in range(opakovani):
        runpy.run_path(str(KOREN / "do_unrealu" / "importuj.py"), run_name="__main__")
    return u.stav


def hlavni():
    zprava = KOREN / "do_unrealu" / "posledni_import.txt"
    puvodni = zprava.read_bytes() if zprava.exists() else None
    selhalo = 0
    # režim, čím má začínat výsledné okno, počet modelů v mapě
    for rezim, nadpis, modelu in [("spravne", "Mapa je hotová", 32), ("spojene", "Mapa je hotová", 2),
                                  ("vycentrovane", "Mapa je hotová", 32), ("zrcadlo", "Import se nepovedl", 0),
                                  ("otocene", "Import se nepovedl", 0), ("metry", "Import se nepovedl", 0),
                                  ("bez_kolizi", "Mapa je v editoru, ale", 32), ("zruseno", "Import se nepovedl", 0)]:
        stav = spust(rezim)
        pocet = sum(h.model is not None for h in stav["herci"])
        ok = stav["okna"][0][0].startswith(nadpis) and pocet == modelu
        selhalo += not ok
        print("OK   " if ok else "CHYBA", rezim, "→", stav["okna"][0][0], "| modelů v mapě:", pocet)
        if not ok:
            print(stav["okna"][0][1])
    stav = spust("spravne", 2)
    presne = all(h.model.get_editor_property("body_setup").get_editor_property("collision_trace_flag") == "presne"
                 and h.model.nanite.get_editor_property("enabled") is False for h in stav["herci"] if h.model)
    ok = len(stav["herci"]) == 32 + 5 and presne and stav["poradi"] == ["dotaz", "nova", "ulozena", "dotaz", "otevrena", "ulozena"]
    selhalo += not ok
    print("OK   " if ok else "CHYBA", "dvakrát po sobě → objektů v mapě:", len(stav["herci"]), stav["poradi"])
    if puvodni is None:
        zprava.unlink(missing_ok=True)
    else:
        zprava.write_bytes(puvodni)
    return selhalo


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(hlavni())
