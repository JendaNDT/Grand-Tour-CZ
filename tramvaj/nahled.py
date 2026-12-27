"""Vykreslí tramvaj z vystup/tramvaj do obrázků:  blender --background --factory-startup --python tramvaj/nahled.py -- SLOŽKA [zatáčka v m]"""
import math
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

KOREN = Path(__file__).resolve().parent.parent
ZDROJ = KOREN / "vystup" / "tramvaj"


def latky():
    """Materiály podobné těm v Unrealu. Rub ploch se schválně nekreslí, ať je poznat obrácený trojúhelník."""
    for m in bpy.data.materials:
        m.use_nodes, m.use_backface_culling = True, True
        t = m.node_tree
        t.nodes.clear()
        n = t.nodes.new
        ven, geom, prazdno, mix = n("ShaderNodeOutputMaterial"), n("ShaderNodeNewGeometry"), n("ShaderNodeBsdfTransparent"), n("ShaderNodeMixShader")
        b = n("ShaderNodeBsdfPrincipled")
        uv = n("ShaderNodeUVMap")
        if m.name.startswith("displej"):
            o = n("ShaderNodeTexImage")
            o.image = bpy.data.images.load(str(ZDROJ / "T_tramvaj_cile.png"), check_existing=True)
            mapa = n("ShaderNodeMapping")
            mapa.inputs["Scale"].default_value = (1, 1 / 8, 1)
            mapa.inputs["Location"].default_value = (0, 7 / 8, 0)
            t.links.new(uv.outputs[0], mapa.inputs[0])
            t.links.new(mapa.outputs[0], o.inputs[0])
            t.links.new(o.outputs[0], b.inputs["Emission Color"])
            b.inputs["Emission Strength"].default_value = 1.5
            b.inputs["Base Color"].default_value = (.01, .01, .01, 1)
        else:
            barva = n("ShaderNodeVertexColor")
            t.links.new(barva.outputs[0], b.inputs["Base Color"])
            x = n("ShaderNodeSeparateXYZ")
            t.links.new(uv.outputs[0], x.inputs[0])
            t.links.new(x.outputs[0], b.inputs["Roughness"])
        t.links.new(geom.outputs["Backfacing"], mix.inputs[0])
        t.links.new(prazdno.outputs[0], mix.inputs[2])
        t.links.new(mix.outputs[0], ven.inputs[0])
        if m.name.startswith("sklo"):
            pul = n("ShaderNodeMixShader")
            pul.inputs[0].default_value = .30
            t.links.new(prazdno.outputs[0], pul.inputs[1])
            t.links.new(b.outputs[0], pul.inputs[2])
            t.links.new(pul.outputs[0], mix.inputs[1])
        else:
            t.links.new(b.outputs[0], mix.inputs[1])


def hlavni():
    a = sys.argv[sys.argv.index("--") + 1:]
    slozka, R = Path(a[0]), float(a[1]) if len(a) > 1 else 0
    slozka.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(ZDROJ / "tramvaj.glb"))
    latky()

    def misto(s):                                              # bod na koleji s metrů před středem vozu
        return Vector((s, 0, 0)) if not R else Vector((R * math.sin(s / R), -R * (1 - math.cos(s / R)), 0))
    for i, jmeno in enumerate(("celo", "stred", "zad")):
        p, z = misto(13.5 - 9 * i), misto(4.5 - 9 * i)
        o = next(o for o in bpy.data.objects if o.name.startswith(jmeno))
        d = p - z
        o.matrix_world = Matrix.Translation((p + z) / 2) @ Matrix.Rotation(math.atan2(d.y, d.x), 4, "Z") @ o.matrix_world
    sc = bpy.context.scene
    bpy.ops.mesh.primitive_plane_add(size=300)
    zem = bpy.context.object
    m = bpy.data.materials.new("zem")
    m.use_nodes = True
    next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Base Color"].default_value = (.16, .16, .165, 1)
    zem.data.materials.append(m)
    sc.world = bpy.data.worlds.new("obloha")
    sc.world.use_nodes = True
    next(n for n in sc.world.node_tree.nodes if n.type == "BACKGROUND").inputs[0].default_value = (.55, .68, .9, 1)
    sl = bpy.data.objects.new("slunce", bpy.data.lights.new("slunce", "SUN"))
    sl.data.energy, sl.data.angle = 3.2, .02
    sl.rotation_euler = (math.radians(48), 0, math.radians(35))
    sc.collection.objects.link(sl)
    kamera = bpy.data.objects.new("kamera", bpy.data.cameras.new("kamera"))
    sc.collection.objects.link(kamera)
    sc.camera = kamera
    sc.render.engine = "CYCLES"
    sc.cycles.samples, sc.cycles.use_denoising, sc.cycles.transparent_max_bounces = 48, True, 24
    sc.render.resolution_x, sc.render.resolution_y = 1280, 640
    sc.view_settings.view_transform = "AgX"
    # v Blenderu je y doleva: dveře (vpravo) jsou na straně −y
    for jmeno, odkud, kam, ohnisko in (("a_predek", (25, -11, 2.2), (4, 0, 1.7), 40), ("b_bok", (0, -34, 2.6), (0, 0, 1.9), 40), ("c_zadek", (-24, 12, 3.4), (-5, 0, 1.6), 42),
                                       ("d_kloub", (8.5, -6.5, 2.3), (4.0, 0, 1.7), 32), ("e_uvnitr", (10.9, .1, 1.72), (-6, -.05, 1.25), 18), ("f_celo", (20.5, -.6, 1.9), (10, 0, 1.75), 45)):
        kamera.location, kamera.data.lens = odkud, ohnisko
        kamera.rotation_euler = (Vector(kam) - Vector(odkud)).to_track_quat("-Z", "Y").to_euler()
        kamera.data.clip_start = .05
        sc.render.filepath = str(slozka / f"{jmeno}.png")
        bpy.ops.render.render(write_still=True)


hlavni()
