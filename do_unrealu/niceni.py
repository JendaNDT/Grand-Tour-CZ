"""Ničení památek v Unreal Engine 5.9: okna se tříští, vybavení, sochy a dveře se rozpadají a ze zdí odletují kusy kamene.

Spouští se uvnitř editoru stejně jako importuj.py, a to až po interiery.py. Dá se pouštět opakovaně, po každém novém importu mapy ho pusť znovu.
Rozbíjení počítá fyzika Unrealu (Chaos). Skript jí z modelů připraví předem rozdělené kusy (Geometry Collection) a postaví je do mapy
místo obyčejných modelů. Dokud do kusu nic nenarazí, vypadá stejně jako předtím. Samotná stavba nespadne.
"""
import hashlib
import importlib
import inspect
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

CIL = s.HRA + "/Niceni"
MODELY = s.HRA + "/Pamatky"
VYSTUP = os.path.join(KOREN, "vystup", "niceni")
ZNACKA = "GrandTourImport"          # stejná jako v importuj.py, nový import tak staré kusy uklidí
zapis = s.Zprava("ničení", os.path.join(_TADY, "posledni_niceni.txt"))

UKLID = (45.0, 75.0), (2.0, 4.0)        # za kolik vteřin klidu začnou úlomky mizet a jak dlouho jim to trvá
HOD = dict(rychlost=2300.0, prodleva=0.4, zije=25.0)        # hozená kostka: cm/s, kolik vteřin mezi hody, za kolik vteřin zmizí
KOSTKA = dict(polomer=32.0, sila=9000.0, strci=260.0)       # jak velké místo kostka rozbije (cm), jak silně a jak rychle od ní úlomky letí (cm/s)
NARAZ = dict(naraz_od=330.0, naraz_vaha=1000.0)                # od jaké rychlosti (cm/s) auto prorazí, co drží ve zdi nebo v podlaze, a jakou vahou (kg)
ZED = dict(prah=45000.0, nejvic=1200000.0)                  # náraz do zdi (kg·cm/s): od kdy se z ní odlupuje kámen a kdy už víc nepřibývá
# Jak se co rozpadá. `rez`: prkna = rozebrat na desky a ty nalomit napříč, uniform = nepravidelné kusy.
# `kusu`: kolik řezů nebo úlomků, `shluku`: na kolik větších částí se rozpadne nejdřív (0 = rovnou na jednotlivé úlomky), `hmota` v kg,
# `pevnost`: jaký náraz (kg·cm/s) odlomí část a jaký jednotlivý kus. Hozená kostka má v KOSTKA 9 000, auto při 15 km/h přes 400 000.
# `zrno`: jak podrobně je lomová plocha zvlněná (cm), velké kusy mají hrubší.
# `drzi`: volne = stojí na podlaze a dá se odsunout, visi = drží na zdi nebo na stropě, dokud ho nic nerozbije, dole = spodek je přizděný a zůstane stát.
DREVO, KAMEN, KOV = "drevo", "kamen", "kov"


def _kus(lom, hmota, kusu, shluku, *pevnost, rez="uniform", zrno=4.0, drzi="volne"):
    return dict(lom=lom, hmota=float(hmota), kusu=kusu, shluku=shluku, pevnost=list(pevnost), rez=rez, zrno=zrno, drzi=drzi)


KUSY = {
    "lavice": _kus(DREVO, 95, 3, 4, 8000, 6000, rez="prkna"), "lavice_kratka": _kus(DREVO, 72, 2, 4, 8000, 6000, rez="prkna"), "predsadka": _kus(DREVO, 45, 3, 3, 8000, 6000, rez="prkna"),
    "zidle": _kus(DREVO, 6, 1, 0, 5000, rez="prkna"), "stolek": _kus(DREVO, 24, 3, 3, 7000, 5000, rez="prkna"), "zpovednice": _kus(DREVO, 260, 45, 9, 8500, 7000, zrno=8.0),
    "hraci_stul": _kus(DREVO, 190, 30, 6, 8500, 7000, zrno=6.0), "varhany": _kus(DREVO, 520, 60, 0, 8500, zrno=14.0, drzi="dole"), "ambon": _kus(DREVO, 70, 18, 4, 7500, 6000),
    "obetni_stul": _kus(DREVO, 420, 30, 6, 8500, 7000, zrno=6.0), "kazatelna": _kus(KAMEN, 2600, 90, 0, 8500, zrno=14.0, drzi="dole"), "krtitelnice": _kus(KOV, 380, 22, 4, 8500, 8000, zrno=6.0),
    "oltar": _kus(DREVO, 3200, 160, 0, 8500, zrno=18.0, drzi="dole"), "bocni_oltar": _kus(DREVO, 900, 70, 0, 8500, zrno=12.0, drzi="dole"), "krucifix": _kus(DREVO, 210, 30, 6, 8000, 6000, zrno=8.0, drzi="visi"),
    "svetec_1": _kus(KAMEN, 260, 34, 7, 5000, 3500), "svetec_2": _kus(KAMEN, 260, 34, 7, 5000, 3500), "svetec_3": _kus(KAMEN, 260, 34, 7, 5000, 3500),
    "zastaveni_1": _kus(DREVO, 28, 16, 4, 5000, 3000, drzi="visi"), "zastaveni_2": _kus(DREVO, 28, 16, 4, 5000, 3000, drzi="visi"), "zastaveni_3": _kus(DREVO, 28, 16, 4, 5000, 3000, drzi="visi"),
    "lustr": _kus(KOV, 60, 26, 5, 5000, 7000, drzi="visi"), "mriz": _kus(KOV, 90, 10, 0, 8500, drzi="dole"), "svicen": _kus(KOV, 14, 5, 0, 8000), "svicky": _kus(KOV, 30, 12, 3, 7000, 5000),
}
DVERE = _kus(DREVO, 140, 26, 6, 8500, 7000, drzi="visi")
SKLO = 500.0                            # náraz, který vyrazí střep
SKLO_HUSTOTA = 2500.0                   # kg/m³
HRUBE = 26000                           # kolik trojúhelníků smí mít kus vybavení, ze kterého se dělají úlomky
DROBNE = 0.013                          # řezby a lišty s menším podílem na hmotnosti kusu zůstanou na desce, na které jsou
SPODEK = 14.0                           # díly, které sahají takhle nízko nad podlahu, jsou u velkých kusů přizděné (cm)
# Lomové plochy: obrázek povrchu, barva (lineárně), kolik metrů má jedno opakování, kovovost
LOMY = {DREVO: ("drevo", (0.46, 0.27, 0.13), 1.6, 0.0), KAMEN: ("kamen", (0.60, 0.51, 0.37), 3.0, 0.0), KOV: ("kamen", (0.20, 0.17, 0.14), 3.0, 0.7)}
# Zvuk a prach, když se kus rozbije: zvuk, velikost obláčku (cm, 0 = žádný), barva prachu
ROZBITI = {"sklo": ("S_Sklo", 0.0, (1, 1, 1)), DREVO: ("S_Drevo", 55.0, (0.42, 0.33, 0.24)), KAMEN: ("S_Kamen", 95.0, (0.62, 0.56, 0.46)), KOV: ("S_Kov", 0.0, (1, 1, 1))}
# Kdy se úlomky přestanou počítat. Unreal uspí hromadu, jen když se v ní nehýbe vůbec nic: rychleji než `rychlost` (cm/s) ani `otaceni` (rad/s) po `snimku` snímků za sebou.
# S výchozím nastavením (1 cm/s) by se hromada lavic drobně chvěla pořád a hra by po každém nárazu zůstala pomalejší.
KLID = dict(rychlost=14.0, otaceni=0.9, snimku=12, treni=0.7, odraz=0.05)
SVETLO_DO = 420.0                       # jak daleko od rozbitného kusu smí být světlo, které k němu patří (cm)

# ---------------------------------------------------------------- rozdělené kusy

def _graf():
    return unreal.get_editor_subsystem(unreal.DataflowScriptingSubsystem) or unreal.get_engine_subsystem(unreal.DataflowScriptingSubsystem)


def sloz(jmeno, uzly, spoje, **vlastnosti):
    """Vyrobí kus podle postupu (Dataflow): uzly = [(jméno, typ, vlastnosti)], poslední je výstup. Hotový kus vrátí."""
    D, cesta = _graf(), CIL + "/Kusy/" + jmeno
    kus = s.L.load_asset(cesta) if s.L.does_asset_exist(cesta) else D.create_asset_with_dataflow(unreal.GeometryCollection, cesta, "")
    if not kus:
        raise s.Chyba("Nepodařilo se založit " + cesta)
    postup = D.get_dataflow_from_asset(kus)
    stare = [n.path for n in D.get_graph_info(postup, "").nodes]
    if stare:
        D.remove_nodes(postup, stare)
    for i, (uzel, typ, hodnoty) in enumerate(uzly):
        D.add_node(postup, "", "F{}DataflowNode{}".format(*(typ.split("|") + [""])[:2]), uzel, unreal.Vector2D(i * 300, 0))
        if hodnoty:
            D.set_node_properties(postup, uzel, {k: str(v) for k, v in hodnoty.items()})
    for odkud, kam in spoje:
        D.add_link(postup, odkud, kam)
    D.set_dataflow_terminal(kus, uzly[-1][0])
    if not unreal.DataflowBlueprintLibrary.regenerate_asset_from_dataflow(kus):
        raise s.Chyba("Kus {} se nepodařilo rozdělit.".format(jmeno))
    klid, mizeni = UKLID
    s.nastav(kus, dict(enable_nanite=True, remove_on_max_sleep=True, slow_moving_as_sleeping=True, maximum_sleep_time=unreal.Vector2D(*klid), removal_duration=unreal.Vector2D(*mizeni), scale_on_removal=True, physics_material=s.nacti(CIL + "/Materialy/PM_Ulomky")))
    s.nastav(kus, vlastnosti)
    return s.uloz(kus)


def ulomky_material():
    """Tření úlomků a kdy se uklidní. Vlastní hmotnost mají dané jinde."""
    pm = s.asset(CIL + "/Materialy", "PM_Ulomky", unreal.PhysicalMaterial, unreal.PhysicalMaterialFactoryNew())
    s.nastav(pm, dict(friction=KLID["treni"], restitution=KLID["odraz"], sleep_linear_velocity_threshold=KLID["rychlost"], sleep_angular_velocity_threshold=KLID["otaceni"], sleep_counter_threshold=KLID["snimku"]))
    return s.uloz(pm)


def _model(cesta):
    return dict(StaticMesh="/Script/Engine.StaticMesh'{}'".format(cesta), bSetInternalFromMaterialIndex=False)


def _za_sebou(*uzly):
    return [(a + ".Collection", b + ".Collection") for a, b in zip(uzly, uzly[1:])]


def zhrub(cesta, trojuhelniku):
    """Bohatě vyřezávané kusy se dělí ze zjednodušené kopie, jinak by zabraly stovku megabajtů. Dokud je kus celý, kreslí se podrobný model."""
    model, U = s.nacti(cesta), unreal
    kopie = "{}/Hrube/{}".format(CIL, model.get_name())
    if s.L.does_asset_exist(kopie):
        s.L.delete_asset(kopie)
    jak = s.nastav(U.GeometryScriptCopyMeshFromAssetOptions(), dict(apply_build_settings=False, request_tangents=False))          # jinak to trvá půl minuty
    sit, _ = U.GeometryScript_AssetUtils.copy_mesh_from_static_mesh_v2(model, U.DynamicMesh(), jak, U.GeometryScriptMeshReadLOD(lod_type=U.GeometryScriptLODType.SOURCE_MODEL))
    if sit.get_triangle_count() <= trojuhelniku:
        return cesta
    U.GeometryScript_MeshSimplification.apply_simplify_to_triangle_count(sit, trojuhelniku, U.GeometryScriptSimplifyMeshOptions())
    volby = s.nastav(U.GeometryScriptCreateNewStaticMeshAssetOptions(), dict(enable_recompute_normals=False, enable_recompute_tangents=False, enable_nanite=False, enable_collision=False))
    hruby, _ = U.GeometryScript_NewAssetUtils.create_new_static_mesh_asset_from_mesh(sit, kopie, volby)
    if not hruby:
        raise s.Chyba("Zjednodušená kopie {} nevznikla.".format(kopie))
    hruby.set_editor_property("static_materials", model.get_editor_property("static_materials"))
    return s.uloz(hruby).get_path_name()

def drobne_k_deskam(kus):
    """Které drobné díly patří ke které desce: [[číslo dílu, ...]], čísla platí postupně, jak se skupiny jedna po druhé slučují.
    Samostatných řezeb by bylo z jedné lavice přes dvacet. Lehké drobky pod těžkými deskami se ve fyzice pořád chvějí a celá hromada pak neusne."""
    dil = unreal.new_object(unreal.GeometryCollectionComponent)
    dil.set_rest_collection(kus, False)
    miry = [dil.get_mass_and_extents(i) for i in range(len(dil.get_initial_local_rest_transforms()))]
    celkem, velke, skupiny = miry[0][0], [], {}
    velke = [i for i, (hmota, _) in enumerate(miry) if i and hmota >= DROBNE * celkem]
    for i, (hmota, k) in enumerate(miry):
        if not i or i in velke:
            continue
        def presah(j, kolem=1.5):
            o = miry[j][1]
            strany = [min(getattr(k.max, a) + kolem, getattr(o.max, a)) - max(getattr(k.min, a) - kolem, getattr(o.min, a)) for a in "xyz"]
            objem = (o.max.x - o.min.x) * (o.max.y - o.min.y) * (o.max.z - o.min.z)
            return (strany[0] * strany[1] * strany[2] if min(strany) > 0 else min(strany)), -objem          # nejvíc se překrývá, jinak je nejblíž
        if velke:
            skupiny.setdefault(max(velke, key=presah), []).append(i)
    zbyva, ven = list(range(len(miry))), []
    for deska, drobne in sorted(skupiny.items()):
        mista = sorted(zbyva.index(i) for i in [deska] + drobne)
        ven.append(mista)
        zbyva = [i for j, i in enumerate(zbyva) if j not in mista[1:]]          # sloučený díl zůstane na místě toho s nejnižším číslem
        zbyva[mista[0]] = deska
    return ven


def rozdel(jmeno, model, spodek, popis, lom):
    """Kus vybavení: rozřeže model, sousední úlomky spojí do větších částí a lomové plochy natře jejich vlastním materiálem.
    `spodek`: kvádr kolem dílů, které zůstanou přizděné (jen když popis["drzi"] je dole)."""
    kusu, zrno, jemny = popis["kusu"], popis["zrno"], zhrub(model, HRUBE)
    rezby = drobne_k_deskam(sloz(jmeno, [("Model", "StaticMeshToCollection|_v2", _model(jemny)), ("Prkna", "SplitIslands", {}), ("Kus", "GeometryCollectionTerminal|_v2", {})],
                                 _za_sebou("Model", "Prkna", "Kus") + [("Model.Materials", "Kus.Materials")], mass_as_density=False, mass=popis["hmota"])) if popis["rez"] == "prkna" else []
    if popis["rez"] == "prkna":
        kroky = [("Prkna", "SplitIslands", {})] + [("Rezby{}".format(i), "MergeInCollection", {}) for i in range(len(rezby))]
        kroky += [("Rez", "SliceCutter", dict(SlicesX=0, SlicesY=kusu, SlicesZ=0, SliceAngleVariation=35, SliceOffsetVariation=30, SplitIslands=False, Amplitude=3, Frequency=0.15, PointSpacing=zrno)),
                  ("Trisky", "FixTinyGeo", dict(MergeType="MergeGeometry", NeighborSelection="LargestNeighbor", SelectionMethod="RelativeVolume", RelativeVolume=0.14))]          # úzké odřezky zpátky k sousedům
        blizko = dict(ProximityMethod="Dataflow_ProximityMethod_ConvexHull", DistanceThreshold=1.0)          # desky se nedotýkají přesně celou plochou
    else:
        kroky = [("Rez", "UniformFracture", dict(MinVoronoiSites=kusu, MaxVoronoiSites=kusu, RandomSeed=7, SplitIslands=False, Amplitude=1.5 if zrno < 6 else 3.0, Frequency=0.8 / zrno, PointSpacing=zrno))]
        blizko = {}
    kroky.append(("Sousedi", "Proximity", blizko))
    vybery = [("Rezby{}".format(i - 1) if i else "Prkna", "Skupina{}".format(i), "CollectionTransformSelectionCustom", dict(BoneIndicies=" ".join(str(b) for b in k)), "Rezby{}".format(i)) for i, k in enumerate(rezby)]
    if popis["shluku"]:
        kroky.append(("Shluk", "AutoCluster", dict(ClusterSites=popis["shluku"])))
        vybery.append(("Sousedi", "Vse", "CollectionTransformSelectionLeaf", {}, "Shluk"))
    posledni = kroky[-1][0]
    if popis["drzi"] != "volne":          # celek je nehybný, jednotlivé úlomky ne
        kroky += [("Volne", "SetDynamicState", dict(DynamicState="Dynamic")), ("Celek", "SetDynamicState", dict(DynamicState="Kinematic"))]
        vybery += [(posledni, "Vsechny", "CollectionTransformSelectionAll", {}, "Volne"), (posledni, "Koren", "CollectionTransformSelectionRoot", {}, "Celek")]
        if popis["drzi"] == "dole":
            kroky.append(("Pevne", "SetDynamicState", dict(DynamicState="Kinematic")))
            vybery.append((posledni, "Spodek", "CollectionTransformSelectionInBox", dict(bAllVerticesMustContainedInBox=False), "Pevne"))
    kroky += [("Obal", "CreateLeafConvexHulls", dict(SimplificationDistanceThreshold=max(3.0, zrno / 2))), ("Vnitrek", "CollectionSelectInternalFaces", {}),
              ("Lom", "AssignMaterialInterfaceToCollection", dict(Material="/Script/Engine.MaterialInterface'{}'".format(lom)))]
    uzly = [("Model", "StaticMeshToCollection|_v2", _model(jemny))] + kroky + [("Kus", "GeometryCollectionTerminal|_v2", {})]
    spoje = _za_sebou(*[k[0] for k in uzly]) + [("Vnitrek.FaceSelection", "Lom.FaceSelection"), ("Model.Materials", "Lom.MaterialArray"), ("Lom.MaterialArray", "Kus.Materials"), ("Model.RootProxyMeshes", "Kus.RootProxyMeshes")]
    for odkud, vyber, typ, hodnoty, kam in vybery:
        uzly.insert(-1, (vyber, typ, hodnoty))
        spoje += [(odkud + ".Collection", vyber + ".Collection"), (vyber + ".TransformSelection", kam + ".TransformSelection")]
    if popis["drzi"] == "dole":
        uzly.insert(-1, ("Kvadr", "MakeBox", dict(DataType="Dataflow_MakeBox_DataType_MinMax", Min="(X={},Y={},Z={})".format(*spodek[:3]), Max="(X={},Y={},Z={})".format(*spodek[3:]))))
        spoje.append(("Kvadr.Box", "Spodek.Box"))
    kus = sloz(jmeno, uzly, spoje, mass_as_density=False, mass=popis["hmota"])
    cely = kus.get_editor_property("root_proxy_data")
    cely.set_editor_property("proxy_meshes", [s.nacti(model)])          # dokud je kus celý, kreslí se podrobný model
    kus.set_editor_property("root_proxy_data", cely)
    return s.uloz(kus)

def okno(jmeno, model, drzi):
    """Okno ze střepů: prvních `drzi` v modelu je pevně v rámu, ostatní na nich visí. Celek je nehybný a po rozbití spadne jen to, co už nic nedrží."""
    uzly = [("Sklo", "StaticMeshToCollection|_v2", _model(model)), ("Strepy", "SplitIslands", {}), ("Vse", "CollectionTransformSelectionAll", {}), ("Volne", "SetDynamicState", dict(DynamicState="Dynamic")),
            ("V_ramu", "CollectionTransformSelectionCustom", dict(BoneIndicies=" ".join(str(i + 1) for i in range(drzi)))), ("Ram", "SetDynamicState", dict(DynamicState="Kinematic")),
            ("Zaklad", "CollectionTransformSelectionCustom", dict(BoneIndicies="0")), ("Celek", "SetDynamicState", dict(DynamicState="Kinematic")),
            ("Sousedi", "Proximity", dict(ProximityMethod="Dataflow_ProximityMethod_ConvexHull", DistanceThreshold=0.4)), ("Obal", "CreateLeafConvexHulls", dict(SimplificationDistanceThreshold=0.2)),
            ("Kus", "GeometryCollectionTerminal|_v2", {})]
    spoje = _za_sebou("Sklo", "Strepy", "Volne", "Ram", "Celek", "Sousedi", "Obal", "Kus") + [("Sklo.Materials", "Kus.Materials")]
    for vyber, stav in (("Vse", "Volne"), ("V_ramu", "Ram"), ("Zaklad", "Celek")):
        spoje += [("Strepy.Collection", vyber + ".Collection"), (vyber + ".TransformSelection", stav + ".TransformSelection")]
    return sloz(jmeno, uzly, spoje, mass_as_density=True, mass=SKLO_HUSTOTA)


def otisky_modelu(soubor):
    """Otisk tvaru a barev každého modelu v souboru glb, aby se po novém importu dělilo jen to, co se opravdu změnilo."""
    with open(soubor, "rb") as f:
        obsah = f.read()
    delka = int.from_bytes(obsah[12:16], "little")
    popis, data = json.loads(obsah[20:20 + delka]), memoryview(obsah)[28 + delka:]
    ven = {}
    for sit in popis["meshes"]:
        h = hashlib.md5()
        for cast in sit["primitives"]:
            h.update(popis["materials"][cast["material"]]["name"].encode())
            for a in [cast["indices"]] + [cast["attributes"][k] for k in sorted(cast["attributes"])]:
                pohled = popis["bufferViews"][popis["accessors"][a]["bufferView"]]
                od = pohled.get("byteOffset", 0)
                h.update(data[od:od + pohled["byteLength"]])
        ven[sit["name"]] = h.hexdigest()
    return ven


def vyrob_kusy(pamatky, lomy):
    """Rozdělí všechno, co se dá rozbít. Co se od minula nezměnilo, nechá být. Vrátí {jméno modelu: (kus, popis rozpadu)}."""
    postupy = {d: "".join(inspect.getsource(f) for f in funkce_) + repr(cisla) for d, funkce_, cisla in (
        ("okna", (sloz, _model, okno), (UKLID, SKLO_HUSTOTA)), ("vybaveni", (sloz, _model, zhrub, drobne_k_deskam, rozdel), (UKLID, HRUBE, DROBNE, SPODEK)))}
    hotove, nove = {}, 0
    for p in pamatky:
        nazev = p["nazev"]
        zdroje = {d: "{}/{}_{}".format(MODELY, nazev, d) for d in ("okna", "vybaveni")}
        modely = {c.split(".")[-1]: c for z in zdroje.values() for c in s.L.list_assets(z)}
        otisky = {}
        for d in zdroje:
            otisky.update(otisky_modelu(os.path.join(KOREN, "vystup", "pamatky", "{}_{}.glb".format(nazev, d))))
        prace = [(o["model"], "okna", dict(drzi=o["drzi"], strepu=o["strepu"])) for o in p["okna"]]
        prace += [(d["model"], "vybaveni", DVERE) for d in p["dvere"]]
        for m in sorted({k[0] for k in p["kusy"]}):
            druh = m[len(nazev) + 4:]
            if druh in KUSY:
                prace.append((m, "vybaveni", KUSY[druh]))
            elif m in p["obrysy"]:
                zapis("{}: chybí v KUSY, zůstane nerozbitné.".format(m), "log_warning")
        for m, zdroj, popis in prace:
            jmeno, cesta = "GC_" + m[len(nazev) + 1:], CIL + "/Kusy/GC_" + m[len(nazev) + 1:]
            otisk = hashlib.md5((postupy[zdroj] + otisky[m] + repr(sorted(popis.items()))).encode()).hexdigest()
            kus = s.L.load_asset(cesta) if s.L.does_asset_exist(cesta) else None
            if not kus or s.L.get_metadata_tag(kus, "Otisk") != otisk:
                if zdroj == "okna":
                    kus = okno(jmeno, modely[m], popis["drzi"])
                else:
                    od, do = p["modely"][m]["min"], p["modely"][m]["max"]
                    kus = rozdel(jmeno, modely[m], [od[0] - 5, od[1] - 5, od[2] - 5, do[0] + 5, do[1] + 5, od[2] + SPODEK], popis, lomy[popis["lom"]].get_path_name())
                s.L.set_metadata_tag(kus, "Otisk", otisk)
                s.uloz(kus)
                nove += 1
            hotove[m] = kus, popis
    zapis("Rozdělených kusů {}, z toho nově {}.".format(len(hotove), nove))
    return hotove


# ---------------------------------------------------------------- materiály, drobnosti a zvuky

def materialy():
    slozka, textury = CIL + "/Materialy", MODELY
    lom = s.Material(slozka, "M_Lom")
    uv = lom.krat(lom.uzel("TextureCoordinate"), lom.cislo("Opakovani", 0.5))
    vlastnosti = lom.obrazek("Vlastnosti", s.nacti(textury + "/T_pam_kamen_Vlastnosti"), uv, "Masks")
    lom.vystup(lom.krat(lom.krat((lom.obrazek("Barva", s.nacti(textury + "/T_pam_kamen_Barva"), uv), "RGB"), 2.0), lom.barva("Odstin")), "BASE_COLOR")
    lom.vystup((lom.obrazek("Normala", s.nacti(textury + "/T_pam_kamen_Normala"), uv, "Normal"), "RGB"), "NORMAL")
    lom.vystup((vlastnosti, "G"), "ROUGHNESS")
    lom.vystup(lom.cislo("Kovovost", 0.0), "METALLIC")
    lom = lom.hotovo(used_with_geometry_collections=True, used_with_nanite=True)
    lomy = {n: s.odstin(slozka, "MI_Lom_" + n, lom, dict(Opakovani=1 / metru, Kovovost=kov), dict(Odstin=barva), {d: s.nacti("{}/T_pam_{}_{}".format(textury, povrch, d)) for d in ("Barva", "Normala", "Vlastnosti")})
            for n, (povrch, barva, metru, kov) in LOMY.items()}

    drobnost = s.Material(slozka, "M_Drobnost")          # kostka a odlomky: barva je v bodech modelu
    drobnost.vystup(drobnost.spoj(drobnost.uzel("VertexColor"), drobnost.uzel("Power", const_exponent=2.2), "Base"), "BASE_COLOR")
    drobnost.vystup(drobnost.uzel("Constant", r=0.88), "ROUGHNESS")
    drobnost = drobnost.hotovo()

    # Prach: každý čtvereček se natočí ke kameře, odletí svým směrem, naroste a rozplyne se. Čísla kusu: 0 čas vzniku, 1 až 3 barva, 4 velikost v cm.
    P = s.Material(slozka, "M_Prach")
    cislo = lambda i, vychozi=0.0: P.uzel("ScalarParameter", parameter_name="Kus{}".format(i), default_value=vychozi, use_custom_primitive_data=True, primitive_data_index=i)          # noqa: E731
    bod, uv, stari = P.uzel("VertexColor"), P.uzel("TextureCoordinate"), P.uzel("Subtract")
    P.spoj(P.uzel("Time"), stari, "A")
    P.spoj(cislo(0), stari, "B")
    S = unreal.MaterialVectorCoordTransformSource
    osa = lambda *v: P.spoj(P.uzel("Constant3Vector", constant=unreal.LinearColor(*v, 1)), P.uzel("Transform", transform_source_type=S.TRANSFORMSOURCE_VIEW, transform_type=unreal.MaterialVectorCoordTransform.TRANSFORM_WORLD), "")          # noqa: E731
    P.vystup(P.vypocet("Rozlet", "const float t = max(T, 0.0), a = 1.0 - exp(-2.6 * t), v = V * (0.75 + 0.5 * R);\n"
                       "const float3 stred = O + (D * 2.0 - 1.0) * V * 1.1 * a + float3(0, 0, V * (0.18 * a - 0.10 * t));\n"
                       "return stred + (X * (U.x - 0.5) + Y * (U.y - 0.5)) * v * (0.5 + 1.5 * a) - W;", 3,
                       T=stari, V=cislo(4, 80.0), R=(bod, "A"), D=(bod, "RGB"), O=P.uzel("ObjectPositionWS"), X=osa(1, 0, 0), Y=osa(0, 1, 0), U=uv,
                       W=P.uzel("WorldPosition", world_position_shader_offset=unreal.WorldPositionIncludedOffsets.WPT_EXCLUDE_ALL_SHADER_OFFSETS)), "WORLD_POSITION_OFFSET")
    hustota = P.vypocet("Hustota", "const float2 p = U * 3.1 + R * 37.0;\nfloat n = 0, k = 0.55; float2 q = p + T * 0.12;\n"
                        "for (int i = 0; i < 4; i++) {\n    const float2 c = floor(q), f = frac(q), w = f * f * (3.0 - 2.0 * f);\n"
                        "    #define H(b) frac(sin(dot(b, float2(127.1, 311.7))) * 43758.5453)\n"
                        "    n += k * lerp(lerp(H(c), H(c + float2(1, 0)), w.x), lerp(H(c + float2(0, 1)), H(c + 1), w.x), w.y);\n    #undef H\n    q = q * 2.03 + 11.7; k *= 0.5;\n}\n"
                        "const float kruh = saturate(1.0 - length(U - 0.5) * 2.0);\n"
                        "return saturate(smoothstep(0.0, 0.6, kruh) * smoothstep(0.25, 0.85, n)) * smoothstep(0.0, 0.05, T) * exp(-1.5 * max(T, 0.0)) * 0.34;", 1, U=uv, R=(bod, "A"), T=stari)
    P.vystup(P.spoj(hustota, P.uzel("DepthFade", fade_distance_default=25.0), "Opacity"), "OPACITY")
    spoj = P.uzel("AppendVector")
    P.spoj(P.spoj(cislo(2, 0.5), P.spoj(cislo(1, 0.5), P.uzel("AppendVector"), "A"), "B"), spoj, "A")
    P.vystup(P.spoj(cislo(3, 0.5), spoj, "B"), "BASE_COLOR")
    P.vystup(P.uzel("Constant", r=1.0), "ROUGHNESS")
    prach = P.hotovo(blend_mode=unreal.BlendMode.BLEND_TRANSLUCENT, translucency_lighting_mode=unreal.TranslucencyLightingMode.TLM_VOLUMETRIC_NON_DIRECTIONAL, two_sided=True)

    O = s.Material(slozka, "M_Otisk")
    barva = O.obrazek("Barva", s.importuj_obrazek(os.path.join(VYSTUP, "T_Otisk_Barva.png"), CIL + "/Drobnosti", "T_Otisk_Barva"))
    O.m.set_editor_property("material_domain", unreal.MaterialDomain.MD_DEFERRED_DECAL)
    O.m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_TRANSLUCENT)
    O.vystup((barva, "RGB"), "BASE_COLOR")
    O.vystup((barva, "A"), "OPACITY")
    O.vystup((O.obrazek("Normala", s.importuj_obrazek(os.path.join(VYSTUP, "T_Otisk_Normala.png"), CIL + "/Drobnosti", "T_Otisk_Normala", "normala"), druh="Normal"), "RGB"), "NORMAL")
    O.vystup(O.uzel("Constant", r=0.9), "ROUGHNESS")
    return lomy, drobnost, prach, O.hotovo()


def drobnosti(vzhled, drobnost, prach):
    """Kostka, odlomky kamene a obláček prachu. Vrátí ({jméno: model}, hmotnosti)."""
    slozka = CIL + "/Drobnosti"
    for soubor in ("niceni.json", "niceni.glb"):
        if not os.path.exists(os.path.join(VYSTUP, soubor)):
            raise s.Chyba("Chybí soubor {}. Vyrobí ho niceni/modely.py.".format(os.path.join(VYSTUP, soubor)))
    with open(os.path.join(VYSTUP, "niceni.json"), encoding="utf-8") as f:
        popis = json.load(f)
    uloha = s.nastav(unreal.AssetImportTask(), dict(filename=os.path.join(VYSTUP, "niceni.glb"), destination_path=slozka, automated=True, replace_existing=True, save=True, async_=False))
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([uloha])
    mam = {a.get_name(): a for a in (s.L.load_asset(c) for c in s.L.list_assets(slozka, recursive=True)) if isinstance(a, unreal.StaticMesh)}
    nastroj, hotove = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem), {}
    for n, p in popis.items():
        if n not in mam:
            raise s.Chyba("V souboru niceni.glb chybí model {}.".format(n))
        vzhled.obarvi(mam[n], {"drobnost": prach if n == "oblacek" else drobnost})
        nastroj.remove_collisions(mam[n])
        if n != "oblacek":
            nastroj.add_simple_collisions(mam[n], unreal.ScriptCollisionShapeType.BOX if n == "kostka" else unreal.ScriptCollisionShapeType.NDOP18)
        hotove[n] = s.bez_nanite(mam[n])
        s.zkontroluj_rozmery(hotove[n], [p["od"][0] * 100, -p["do"][1] * 100, p["od"][2] * 100, p["do"][0] * 100, -p["od"][1] * 100, p["do"][2] * 100], zapis)
    return hotove, {n: p.get("hmotnost") for n, p in popis.items()}


def zvuky():
    slozka, zdroj, hotove = CIL + "/Zvuky", os.path.join(VYSTUP, "zvuky"), {}
    if not os.path.isdir(zdroj):
        raise s.Chyba("Chybí složka {}. Vyrobí ji niceni/zvuky.py.".format(zdroj))
    for soubor in sorted(os.listdir(zdroj)):
        jmeno = soubor[:-4]
        hotove.setdefault(jmeno.rsplit("_", 1)[0], []).append(s.importuj_zvuk(os.path.join(zdroj, soubor), slozka, jmeno))
    utlum = s.asset(slozka, "SA_Niceni", unreal.SoundAttenuation, unreal.SoundAttenuationFactory())
    n = utlum.get_editor_property("attenuation")
    s.nastav(n, dict(attenuation_shape=unreal.AttenuationShape.SPHERE, attenuation_shape_extents=unreal.Vector(400, 0, 0), falloff_distance=6000.0,
                     distance_algorithm=unreal.AttenuationDistanceModel.NATURAL_SOUND, d_b_attenuation_at_max=-55.0))
    utlum.set_editor_property("attenuation", n)
    nejvic = s.asset(slozka, "SC_Niceni", unreal.SoundConcurrency, unreal.SoundConcurrencyFactory())          # víc než deset najednou už stejně není slyšet
    n = nejvic.get_editor_property("concurrency")
    s.nastav(n, dict(max_count=10, resolution_rule=unreal.MaxConcurrentResolutionRule.STOP_FARTHEST_THEN_OLDEST))
    nejvic.set_editor_property("concurrency", n)
    return hotove, s.uloz(utlum), s.uloz(nejvic)


# ---------------------------------------------------------------- co se děje ve hře

# Zvuk a prach, když se z kusu něco odlomí. Zhasne i světlo, které ke kusu patří.
ROZBITNE = """
(event `self.Kus.OnChaosBreakEvent` (params (BreakEvent))
  (bind ted (`KismetSystemLibrary.GetGameTimeInSeconds`))
  (if (> ted (`self.Pristi`))
    (set `self.Pristi` (+ ted 0.11))
    (bind (_dil misto) (break `ChaosBreakEvent` BreakEvent))
    (`GameplayStatics.PlaySoundAtLocation` (`|GetArrayItem` (`self.Zvuky`) (`%(M)sRandomInteger` (`KismetArrayLibrary.Array_Length` (`self.Zvuky`)))) misto
      :`VolumeMultiplier` (`%(M)sRandomFloatInRange` 0.6 1.0) :`PitchMultiplier` (`%(M)sRandomFloatInRange` 0.88 1.12) :`AttenuationSettings` "%(utlum)s" :`ConcurrencySettings` "%(nejvic)s")
    (if (> (`self.Prach`) 0.0)
      (bind mrak (`|SpawnActorFromClass` "%(prach)s" (`%(M)sMakeTransform` misto _ _) "AlwaysSpawn"))
      (bind (p _je) (cast `%(prach_bp)s` mrak :!pure true))
      (`%(prach_bp)s.Nastav` p (`self.BarvaPrachu`) (`self.Prach`)))
    (if (`KismetSystemLibrary.IsValid` (`self.Svetlo`))
      (`PrimitiveComponent.SetCustomPrimitiveDataFloat` (`self.Kus`) 0 1.0)
      (`Actor.K2_DestroyActor` (`self.Svetlo`)))))
"""

PRACH = """
(event `self.ReceiveBeginPlay`
  (`PrimitiveComponent.SetCustomPrimitiveDataFloat` (`self.Mrak`) 0 (`KismetSystemLibrary.GetGameTimeInSeconds`))
  (`Actor.SetLifeSpan` 4.0))

(event `Nastav` (params (Barva :type "Vector Structure") (Velikost :type Float))
  (`PrimitiveComponent.SetCustomPrimitiveDataVector3` (`self.Mrak`) 1 Barva)
  (`PrimitiveComponent.SetCustomPrimitiveDataFloat` (`self.Mrak`) 4 Velikost))
"""

ULOMEK = """
(event `self.ReceiveBeginPlay`
  (`StaticMeshComponent.SetStaticMesh` (`self.Kus`) (`|GetArrayItem` (`self.Tvary`) (`%(M)sRandomInteger` (`KismetArrayLibrary.Array_Length` (`self.Tvary`)))))
  (`Actor.SetLifeSpan` (`%(M)sRandomFloatInRange` 25.0 40.0)))
"""

# Zeď sama drží, ale tvrdý náraz z ní vyrazí kusy kamene: rozletí se, na zdi zůstane světlý otisk a zvedne se prach.
ZDI = """
(event `Odlom` (params (Misto :type "Vector Structure") (Normala :type "Vector Structure") (Sila :type Float))
  (for _i (range (`%(M)sRound` (`%(M)sLerp` 1.0 13.0 Sila)))
    (bind k (`|SpawnActorFromClass` "%(ulomek)s"
      (`%(M)sMakeTransform` (+ (+ Misto (`%(M)sMultiply_VectorFloat` Normala 12.0)) (`%(M)sMultiply_VectorFloat` (`%(M)sRandomUnitVector`) (`%(M)sLerp` 3.0 38.0 Sila)))
        (`%(M)sRandomRotator` true) _) "AlwaysSpawn"))
    (bind (u _je) (cast `%(ulomek_bp)s` k :!pure true))
    (bind kus (`%(ulomek_bp)s.Kus` u))
    (bind velky (* (`%(M)sRandomFloatInRange` 0.25 1.0) (`%(M)sLerp` 0.45 1.7 Sila)))
    (`SceneComponent.SetWorldScale3D` kus (`%(M)sConv_DoubleToVector` velky))
    (`PrimitiveComponent.SetPhysicsLinearVelocity` :`self` kus :`NewVel` (+ (`%(M)sMultiply_VectorFloat` Normala (`%(M)sRandomFloatInRange` 80.0 (`%(M)sLerp` 220.0 520.0 Sila)))
      (`%(M)sMultiply_VectorFloat` (`%(M)sRandomUnitVector`) (`%(M)sLerp` 90.0 260.0 Sila))))
    (`PrimitiveComponent.SetPhysicsAngularVelocityInDegrees` :`self` kus :`NewAngVel` (`%(M)sMultiply_VectorFloat` (`%(M)sRandomUnitVector`) 500.0)))
  (bind siroky (* (`%(M)sLerp` 9.0 75.0 Sila) (`%(M)sRandomFloatInRange` 0.85 1.15)))
  (`GameplayStatics.SpawnDecalAtLocation` "%(otisk)s" (`%(M)sMakeVector` 28.0 siroky siroky) Misto
    (`%(M)sComposeRotators` (`%(M)sMakeRotator` (`%(M)sRandomFloatInRange` 0.0 360.0) 0.0 0.0) (`%(M)sMakeRotFromX` (`%(M)sNegateVector` Normala))) 240.0)
  (bind mrak (`|SpawnActorFromClass` "%(prach)s" (`%(M)sMakeTransform` (+ Misto (`%(M)sMultiply_VectorFloat` Normala 15.0)) _ _) "AlwaysSpawn"))
  (bind (p _je2) (cast `%(prach_bp)s` mrak :!pure true))
  (`%(prach_bp)s.Nastav` p (0.62 0.56 0.46) (`%(M)sLerp` 45.0 210.0 Sila))
  (`GameplayStatics.PlaySoundAtLocation` (`|GetArrayItem` (`self.Zvuky`) (`%(M)sRandomInteger` (`KismetArrayLibrary.Array_Length` (`self.Zvuky`)))) Misto
    :`VolumeMultiplier` (`%(M)sLerp` 0.35 1.2 Sila) :`PitchMultiplier` (`%(M)sLerp` 1.25 0.85 Sila) :`AttenuationSettings` "%(utlum)s" :`ConcurrencySettings` "%(nejvic)s"))

(event `self.Tvar.OnComponentHit` (params (HitComponent) (OtherActor) (OtherComp) (NormalImpulse) (Hit))
  (bind naraz (`%(M)sVSize` NormalImpulse))
  (bind ted (`KismetSystemLibrary.GetGameTimeInSeconds`))
  (if (and (> naraz %(zed_prah)s) (> ted (`self.Pristi`)))
    (bind (_h1 _h2 _h3 _h4 _h5 misto _h6 n) (`GameplayStatics.BreakHitResult` Hit))
    (bind ven (`%(M)sSelectVector` n (`%(M)sNegateVector` n) (> (`%(M)sDot_VectorVector` n (- (`Actor.K2_GetActorLocation` OtherActor) misto)) 0.0)))
    (if (< (`%(M)sAbs` (.z n)) 0.6)
      (set `self.Pristi` (+ ted 0.18))
      (`self.Odlom` misto ven (`%(M)sMapRangeClamped` naraz %(zed_prah)s %(zed_nejvic)s 0.2 1.0)))))
"""

# Kostka letí rychle a sklo je tenké, fyzika by ji občas nechala proletět. Proto si každý kousek dráhy sama prohlédne a co trefí, to rozbije.
# Prut okna rozbít nejde, po prudké ráně do něj ale vypadne sklo, které je hned vedle.
KOSTKA_LETI = """
(event `self.ReceiveBeginPlay`
  (set `self.Odkud` (`SceneComponent.K2_GetComponentLocation` (`self.Kamen`)))
  (`Actor.SetLifeSpan` %(zije)s))

(event `self.ReceiveTick` (params (DeltaSeconds))
  (bind v (`self.Rychlost`))
  (bind rychle (`%(M)sVSize` v))
  (bind smer (`%(M)sNormal` v))
  (if (> rychle 260.0)
    (bind (zasah je) (`KismetSystemLibrary.LineTraceSingle` :`Start` (- (`self.Odkud`) (`%(M)sMultiply_VectorFloat` smer 4.0))
      :`End` (+ (`self.Odkud`) (`%(M)sMultiply_VectorFloat` smer (+ 9.0 (* rychle (* DeltaSeconds 1.15))))) :`TraceChannel` "TraceTypeQuery1" :`bIgnoreSelf` true))
    (if je
      (bind (_h1 _h2 _h3 _h4 _h5 misto _h6 n _h7 _h8 dil _h9 _h10 polozka) (`GameplayStatics.BreakHitResult` zasah))
      (bind (kus rozbitny) (cast `GeometryCollectionComponent` dil :!pure true))
      (if rozbitny
        (`GeometryCollectionComponent.ApplyExternalStrain` kus polozka misto %(polomer)s 0 1.0 (* %(sila)s (`%(M)sFClamp` (/ rychle 1400.0) 0.2 1.6)))
        (bind (cely _je) (cast `%(rozbitne_bp)s` (`ActorComponent.GetOwner` dil) :!pure true))
        (if (`%(rozbitne_bp)s.Sklo` cely)
          (`PrimitiveComponent.AddRadialImpulse` kus (- misto (`%(M)sMultiply_VectorFloat` smer 60.0)) 170.0 (* %(strci)s (`%(M)sFClamp` (/ rychle 1400.0) 0.2 1.6)) "RIF_Linear" true)
         (else
          (`GeometryCollectionComponent.ApplyBreakingLinearVelocity` kus polozka (`%(M)sMultiply_VectorFloat` smer (* 0.14 rychle)))))
        (`PrimitiveComponent.SetPhysicsLinearVelocity` :`self` (`self.Kamen`) :`NewVel` (`%(M)sMultiply_VectorFloat` (`SceneComponent.GetComponentVelocity` (`self.Kamen`)) 0.85))
       (else
        (bind (zed stavba) (cast `%(zed_bp)s` (`PrimitiveComponent.GetOwner` dil) :!pure true))
        (if (and stavba (and (> rychle 800.0) (< (`%(M)sAbs` (.z n)) 0.6)))
          (`%(zed_bp)s.Odlom` zed misto n 0.05)
          (bind (vedle je2) (`KismetSystemLibrary.SphereTraceSingleForObjects` :`Start` (- misto (`%(M)sMultiply_VectorFloat` smer 30.0)) :`End` (+ misto (`%(M)sMultiply_VectorFloat` smer 40.0)) :`Radius` 24.0
            :`ObjectTypes` (`|MakeArray` "ObjectTypeQuery6" :!type "EObjectTypeQuery Enum") :`bTraceComplex` false))
          (if je2
            (bind (_g1 _g2 _g3 _g4 _g5 misto2 _g6 _g7 _g8 _g9 dil2 _g10 _g11 polozka2) (`GameplayStatics.BreakHitResult` vedle))
            (bind (tabule _je3) (cast `GeometryCollectionComponent` dil2 :!pure true))
            (bind (okno je4) (cast `%(rozbitne_bp)s` (`ActorComponent.GetOwner` dil2) :!pure true))
            (if (and je4 (`%(rozbitne_bp)s.Sklo` okno))
              (`GeometryCollectionComponent.ApplyExternalStrain` tabule polozka2 misto2 %(polomer)s 0 1.0 %(sila)s)
              (`PrimitiveComponent.AddRadialImpulse` tabule (- misto2 (`%(M)sMultiply_VectorFloat` smer 60.0)) 130.0 (* 0.7 %(strci)s) "RIF_Linear" true))))
        (if (> (`KismetSystemLibrary.GetGameTimeInSeconds`) (`self.Pristi`))
          (set `self.Pristi` (+ (`KismetSystemLibrary.GetGameTimeInSeconds`) 0.12))
          (`GameplayStatics.PlaySoundAtLocation` (`|GetArrayItem` (`self.Zvuky`) (`%(M)sRandomInteger` (`KismetArrayLibrary.Array_Length` (`self.Zvuky`)))) misto
            :`VolumeMultiplier` (`%(M)sMapRangeClamped` rychle 260.0 2000.0 0.15 1.0) :`PitchMultiplier` (`%(M)sRandomFloatInRange` 0.9 1.15) :`AttenuationSettings` "%(utlum)s"))))))
  (set `self.Odkud` (`SceneComponent.K2_GetComponentLocation` (`self.Kamen`)))
  (set `self.Rychlost` (`SceneComponent.GetComponentVelocity` (`self.Kamen`))))
"""

# Co drží ve zdi nebo v podlaze, je pro fyziku až do rozbití nehybné: auto by o dveře ztratilo skoro všechnu rychlost dřív, než se rozpadnou.
# Dveře mívají dvě křídla, proto hledá všechno, co před autem je, a rozbije to už kousek před nárazníkem (o pár setin vteřiny dřív, fyzika to v témže snímku nestihne) a zpomalí ho jen váha volných úlomků.
NARAZNIK = """
(event `self.ReceiveTick` (params (DeltaSeconds))
  (bind auto (`ActorComponent.GetOwner`))
  (bind v (`Actor.GetVelocity` auto))
  (bind rychle (`%(M)sVSize` v))
  (if (> rychle %(naraz_od)s)
    (bind smer (`%(M)sNormal` v))
    (bind stred (+ (`Actor.K2_GetActorLocation` auto) (0 0 62)))
    (bind (zasahy _je) (`KismetSystemLibrary.BoxTraceMultiForObjects` :`Start` stred :`End` (+ stred (`%(M)sMultiply_VectorFloat` smer (+ 230.0 (* rychle (+ 0.035 (* DeltaSeconds 2.0))))))
      :`HalfSize` (6 72 36) :`Orientation` (`Actor.K2_GetActorRotation` auto) :`ObjectTypes` (`|MakeArray` "ObjectTypeQuery6" :!type "EObjectTypeQuery Enum") :`bTraceComplex` false :`bIgnoreSelf` true))
    (for zasah zasahy
      (bind (_h1 _h2 _h3 _h4 _h5 misto _h6 _h7 _h8 _h9 dil _h10 _h11 polozka) (`GameplayStatics.BreakHitResult` zasah))
      (bind (kus _je1) (cast `GeometryCollectionComponent` dil :!pure true))
      (bind (cely je2) (cast `%(rozbitne_bp)s` (`ActorComponent.GetOwner` dil) :!pure true))
      (if (and je2 (and (`%(rozbitne_bp)s.Drzi` cely) (> (`KismetSystemLibrary.GetGameTimeInSeconds`) (`%(rozbitne_bp)s.Prorazeno` cely))))
        (set `%(rozbitne_bp)s.Prorazeno` cely (+ (`KismetSystemLibrary.GetGameTimeInSeconds`) 0.2))
        (`GeometryCollectionComponent.ApplyExternalStrain` kus polozka misto 85.0 0 1.0 (* rychle %(naraz_vaha)s))
        (`GeometryCollectionComponent.ApplyBreakingLinearVelocity` kus polozka (`%(M)sMultiply_VectorFloat` v 0.5))))))
"""

# Házení je součást postavy, která si sama hlídá tlačítko. Kostka letí tam, kam míří tečka uprostřed obrazu.
HAZENI = """
(event `self.ReceiveTick` (params (DeltaSeconds))
  (bind (clovek _a) (cast `Pawn` (`ActorComponent.GetOwner`) :!pure true))
  (bind (hrac ovlada) (cast `PlayerController` (`Pawn.GetController` clovek) :!pure true))
  (bind ted (`KismetSystemLibrary.GetGameTimeInSeconds`))
  (if (and ovlada (> ted (`self.Pristi`)))
    (if (and (or (`PlayerController.WasInputKeyJustPressed` hrac "LeftMouseButton") (`PlayerController.WasInputKeyJustPressed` hrac "Gamepad_RightTrigger"))
             (not (`KismetSystemLibrary.IsValid` (`Actor.GetAttachParentActor` clovek))))
      (set `self.Pristi` (+ ted %(prodleva)s))
      (bind oko (`PlayerCameraManager.GetCameraLocation` (`GameplayStatics.GetPlayerCameraManager` 0)))
      (bind pohled (`PlayerCameraManager.GetCameraRotation` (`GameplayStatics.GetPlayerCameraManager` 0)))
      (bind smer (`%(M)sGetForwardVector` pohled))
      (bind konec (+ oko (`%(M)sMultiply_VectorFloat` smer 9000.0)))
      (bind (zasah je) (`KismetSystemLibrary.LineTraceSingle` :`Start` (+ oko (`%(M)sMultiply_VectorFloat` smer 380.0)) :`End` konec :`TraceChannel` "TraceTypeQuery1" :`bIgnoreSelf` true))
      (bind (_h1 _h2 _h3 _h4 _h5 misto) (`GameplayStatics.BreakHitResult` zasah))
      (bind cil (`%(M)sSelectVector` misto konec je))
      (bind natoceni (`%(M)sMakeRotator` 0.0 0.0 (.yaw pohled)))
      (`Actor.K2_SetActorRotation` clovek natoceni false)
      (bind ruka (+ (`Actor.K2_GetActorLocation` clovek) (`%(M)sGreaterGreater_VectorRotator` (45 30 62) natoceni)))
      (bind (rychlost dohodi) (`GameplayStatics.BlueprintSuggestProjectileVelocity` :`StartLocation` ruka :`EndLocation` cil :`LaunchSpeed` %(rychlost)s :`OverrideGravityZ` 0.0 :`TraceOption` "DoNotTrace" :`CollisionRadius` 0.0 :`bFavorHighArc` false :`bDrawDebug` false))
      (bind v (`%(M)sSelectVector` rychlost (`%(M)sMultiply_VectorFloat` (`%(M)sNormal` (+ smer (0 0 0.22))) %(rychlost)s) dohodi))
      (bind nova (`|SpawnActorFromClass` "%(kostka)s" (`%(M)sMakeTransform` ruka (`%(M)sRandomRotator` true) _) "AlwaysSpawn"))
      (bind (k _b) (cast `%(kostka_bp)s` nova :!pure true))
      (set `%(kostka_bp)s.Rychlost` k v)
      (`PrimitiveComponent.SetPhysicsLinearVelocity` :`self` (`%(kostka_bp)s.Kamen` k) :`NewVel` v)
      (`PrimitiveComponent.SetPhysicsAngularVelocityInDegrees` :`self` (`%(kostka_bp)s.Kamen` k) :`NewAngVel` (`%(M)sMultiply_VectorFloat` (`%(M)sRandomUnitVector`) 700.0))
      (`GameplayStatics.PlaySoundAtLocation` "%(svih)s" ruka :`AttenuationSettings` "%(utlum)s"))))
"""


def _odpovedi(dil, profil, ignoruj=()):
    dil.set_collision_profile_name(profil)
    for kanal in ignoruj:
        dil.set_collision_response_to_channel(getattr(unreal.CollisionChannel, "ECC_" + kanal), unreal.CollisionResponseType.ECR_IGNORE)


def _hmota(dil, kg, **dalsi):
    b = dil.get_editor_property("body_instance")
    s.nastav(b, dict(override_mass=True, mass_in_kg_override=kg, **dalsi))
    dil.set_editor_property("body_instance", b)


def blueprinty(modely, hmotnosti, zvuk, utlum, nejvic, otisk):
    volne = unreal.ComponentMobility.MOVABLE
    cesta = lambda bp: bp.get_path_name().split(".")[0]          # noqa: E731
    trida = lambda bp: bp.generated_class().get_path_name()          # noqa: E731
    zvuky_ = "Array of SoundWave Object Reference"
    D = dict(M="KismetMathLibrary.", utlum=utlum.get_path_name(), nejvic=nejvic.get_path_name(), otisk=otisk.get_path_name(), svih=zvuk["S_Hod"][0].get_path_name(),
             zed_prah=ZED["prah"], zed_nejvic=ZED["nejvic"], zije=HOD["zije"], prodleva=HOD["prodleva"], rychlost=HOD["rychlost"], **NARAZ, **KOSTKA)

    prach = s.blueprint(CIL, "BP_Prach", unreal.Actor)
    mrak = s.cast(prach, unreal.StaticMeshComponent, "Mrak", None, mobility=volne, static_mesh=modely["oblacek"], cast_shadow=False, affect_dynamic_indirect_lighting=False, affect_distance_field_lighting=False, bounds_scale=8.0)
    _odpovedi(mrak, "NoCollision")
    s.zapis_text(prach, PRACH % D)
    D.update(prach=trida(prach), prach_bp=cesta(prach))

    ulomek = s.blueprint(CIL, "BP_Ulomek", unreal.Actor)
    kus = s.cast(ulomek, unreal.StaticMeshComponent, "Kus", None, mobility=volne, static_mesh=modely["odlomek_1"])
    _odpovedi(kus, "PhysicsActor", ("PAWN", "CAMERA", "VEHICLE", "VISIBILITY"))
    kus.set_simulate_physics(True)
    s.promenne(ulomek, Tvary="Array of StaticMesh Object Reference")
    s.zapis_text(ulomek, ULOMEK % D)
    s.nastav(unreal.get_default_object(ulomek.generated_class()), dict(Tvary=[m for n, m in sorted(modely.items()) if n.startswith("odlomek")]))
    D.update(ulomek=trida(ulomek), ulomek_bp=cesta(ulomek))

    zed = s.blueprint(CIL, "BP_Zed", unreal.Actor)
    tvar = s.cast(zed, unreal.StaticMeshComponent, "Tvar", None, mobility=unreal.ComponentMobility.STATIC, visible=False)
    _odpovedi(tvar, "BlockAll")
    tvar.set_notify_rigid_body_collision(True)
    s.promenne(zed, Pristi="Float", Zvuky=zvuky_)
    s.zapis_text(zed, ZDI % D)
    s.nastav(unreal.get_default_object(zed.generated_class()), dict(Zvuky=zvuk["S_Kamen"]))
    D.update(zed_bp=cesta(zed))

    rozbitne = s.blueprint(CIL, "BP_Rozbitne", unreal.Actor)
    s.cast(rozbitne, unreal.GeometryCollectionComponent, "Kus", None, mobility=volne, notify_breaks=True)
    s.promenne(rozbitne, Pristi="Float", Zvuky=zvuky_, Prach="Float", BarvaPrachu="Vector", Svetlo=unreal.Actor, Sklo="Boolean", Drzi="Boolean", Prorazeno="Float")
    for j in ("Zvuky", "Prach", "BarvaPrachu", "Svetlo", "Sklo", "Drzi"):
        unreal.BlueprintEditorLibrary.set_blueprint_variable_instance_editable(rozbitne, j, True)
    s.zapis_text(rozbitne, ROZBITNE % D)
    D.update(rozbitne_bp=cesta(rozbitne))

    kostka = s.blueprint(CIL, "BP_Kostka", unreal.Actor)
    kamen = s.cast(kostka, unreal.StaticMeshComponent, "Kamen", None, mobility=volne, static_mesh=modely["kostka"])
    _odpovedi(kamen, "PhysicsActor", ("PAWN", "CAMERA", "VISIBILITY"))
    kamen.set_simulate_physics(True)
    _hmota(kamen, hmotnosti["kostka"], use_ccd=True, angular_damping=0.4)
    s.promenne(kostka, Odkud="Vector", Rychlost="Vector", Pristi="Float", Zvuky=zvuky_)
    s.zapis_text(kostka, KOSTKA_LETI % D)
    s.nastav(unreal.get_default_object(kostka.generated_class()), dict(Zvuky=zvuk["S_Kostka"]))
    D.update(kostka=trida(kostka), kostka_bp=cesta(kostka))

    hazeni = s.blueprint(CIL, "AC_Hazeni", unreal.ActorComponent)
    s.promenne(hazeni, Pristi="Float")
    s.zapis_text(hazeni, HAZENI % D)
    hrac = s.nacti(s.HRA + "/Postava/BP_Hrac")
    s.cast(hrac, hazeni.generated_class(), "Hazeni", None)
    s.T.compile_blueprint(hrac)
    naraznik = s.blueprint(CIL, "AC_Naraznik", unreal.ActorComponent)
    s.zapis_text(naraznik, NARAZNIK % D)
    auto = s.nacti(s.HRA + "/Auta/Radbuza/BP_Radbuza")
    s.cast(auto, naraznik.generated_class(), "Naraznik", None)
    s.T.compile_blueprint(auto)
    for bp in (prach, ulomek, zed, rozbitne, kostka, hazeni, hrac, naraznik, auto):
        s.uloz(bp)
    podlozi = s.blueprint(CIL, "BP_Podlozi", unreal.Actor)          # zastaví jen úlomky, hráč ani auto o něm nevědí
    blok = s.cast(podlozi, unreal.BoxComponent, "Blok", None, mobility=unreal.ComponentMobility.STATIC, box_extent=unreal.Vector(100, 100, 100))
    blok.set_collision_profile_name("Custom")
    blok.set_collision_enabled(unreal.CollisionEnabled.QUERY_AND_PHYSICS)
    blok.set_collision_object_type(unreal.CollisionChannel.ECC_WORLD_STATIC)
    blok.set_collision_response_to_all_channels(unreal.CollisionResponseType.ECR_IGNORE)
    for kanal in ("PHYSICS_BODY", "DESTRUCTIBLE"):
        blok.set_collision_response_to_channel(getattr(unreal.CollisionChannel, "ECC_" + kanal), unreal.CollisionResponseType.ECR_BLOCK)
    s.T.compile_blueprint(podlozi)
    s.uloz(podlozi)
    return rozbitne, zed, podlozi


# ---------------------------------------------------------------- do mapy

def _vloz_kus(h, model, kus, popis, zvuk):
    """Nastaví herci BP_Rozbitne, co je zač a co vydrží."""
    T, sklo, potichu = unreal.ObjectStateTypeEnum, "strepu" in popis, unreal.PropertyAccessChangeNotifyMode.NEVER
    dil = lambda: h.get_component_by_class(unreal.GeometryCollectionComponent)          # noqa: E731  po hlasité změně postaví editor součást znovu a stará už neplatí
    dil().set_rest_collection(kus, True)
    hodnoty = dict(object_type=T.CHAOS_OBJECT_SLEEPING if popis.get("drzi") == "volne" else T.CHAOS_OBJECT_DYNAMIC, damage_threshold=[SKLO] if sklo else popis["pevnost"],
                   enable_damage_from_collision=not sklo, notify_breaks=True)
    if sklo:            # skrz sklo svítí slunce i obloha a kostka jím proletí. Padající střepy nesmějí strhnout zbytek okna.
        hodnoty.update(cast_shadow=False, affect_dynamic_indirect_lighting=False, affect_distance_field_lighting=False)
    else:
        hodnoty.update(override_custom_renderer=True, custom_renderer_type=unreal.load_class(None, "/Script/GeometryCollectionEngine.GeometryCollectionRootProxyRenderer"))
    for n, v in hodnoty.items():
        dil().set_editor_property(n, v, potichu)
    _odpovedi(dil(), "Destructible", ("PHYSICS_BODY",) if sklo else ())
    jmeno_zvuku, prach, barva = ROZBITI["sklo" if sklo else popis["lom"]]
    for n, v in dict(Zvuky=zvuk[jmeno_zvuku], Prach=prach, BarvaPrachu=unreal.Vector(*barva), Sklo=sklo, Drzi=not sklo and popis["drzi"] != "volne").items():
        h.set_editor_property(n, v, potichu)
    return h, hodnoty


def _zkontroluj_kusy(vlozene):
    """Nastavení, které se v mapě neudrželo, by poznal až hráč: co má být křehké, by vydrželo náraz auta."""
    for h, hodnoty in vlozene:
        dil = h.get_component_by_class(unreal.GeometryCollectionComponent)
        for n, v in hodnoty.items():
            je = dil.get_editor_property(n)
            if (list(je) if isinstance(v, list) else je) != v:
                raise s.Chyba("{}: nastavení {} se neudrželo, je {} místo {}.".format(h.get_actor_label(), n, je, v))


def do_mapy(pamatky, kusy, zvuk, rozbitne, zed, podlozi):
    herci = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    s.otevri_mapu()
    nahradit = set(kusy) | {p["nazev"] + "_kolize" for p in pamatky}
    dvere, svetla, vlozene, zavesene = {}, [], [], []
    for h in herci.get_all_level_actors():
        jmeno = h.get_actor_label()
        if h.get_class().get_path_name().startswith(CIL + "/") or jmeno in nahradit and isinstance(h, unreal.StaticMeshActor):
            herci.destroy_actor(h)
        elif jmeno in nahradit:
            dvere[jmeno] = h                    # BP_Dvere z interiery.py
        elif "_svetlo_" in jmeno:
            svetla.append((jmeno.split("_svetlo_")[1].rsplit("_", 1)[0], h))

    def pridej(bp, jmeno, slozka, misto, otoceni):
        h = herci.spawn_actor_from_class(bp.generated_class(), unreal.Vector(*misto), unreal.Rotator(roll=0.0, pitch=0.0, yaw=otoceni))
        if not h:
            raise s.Chyba("Do mapy se nepodařilo vložit " + jmeno)
        h.set_actor_label(jmeno)
        h.set_folder_path("GrandTour/Pamatky/" + slozka)
        h.set_editor_property("tags", [ZNACKA])
        return h

    for p in pamatky:
        nazev = p["nazev"]
        kolize = "{}_kolize".format(nazev)
        model = next(s.nacti(c) for c in s.L.list_assets("{}/{}".format(MODELY, kolize)) if c.endswith("." + kolize))
        pridej(zed, kolize, nazev, p["misto"], p["otoceni"]).get_component_by_class(unreal.StaticMeshComponent).set_static_mesh(model)
        for i, b in enumerate(p["podlozi"]):
            pridej(podlozi, "{}_podlozi_{}".format(nazev, i), nazev + "/podlozi", b["stred"], p["otoceni"]).set_actor_scale3d(unreal.Vector(*(v / 100 for v in b["polomer"])))
        for o in p["okna"]:
            vlozene.append(_vloz_kus(pridej(rozbitne, o["model"], nazev + "/okna", p["misto"], p["otoceni"]), o["model"], *kusy[o["model"]], zvuk))
        zhasne = 0
        for m, x, y, z, otoceni in p["kusy"]:
            if m not in kusy:
                continue
            h = pridej(rozbitne, m, nazev + "/vybaveni", (x, y, z), otoceni)
            vlozene.append(_vloz_kus(h, m, *kusy[m], zvuk))
            druh = m[len(nazev) + 4:]
            blizka = sorted(((v.get_actor_location() - unreal.Vector(x, y, z)).length2d(), i) for i, (d, v) in enumerate(svetla) if d == druh)
            if blizka and blizka[0][0] < SVETLO_DO:
                h.set_editor_property("Svetlo", svetla[blizka[0][1]][1], unreal.PropertyAccessChangeNotifyMode.NEVER)
                zhasne += 1
        for d in p["dvere"]:
            if d["model"] not in dvere:
                raise s.Chyba("V mapě chybí dveře {}. Nejdřív spusť interiery.py.".format(d["model"]))
            kridlo = lambda: dvere[d["model"]].get_component_by_class(unreal.StaticMeshComponent)          # noqa: E731, B023  po změně ji editor může postavit znovu
            for n, v in dict(visible=False, cast_shadow=False).items():
                kridlo().set_editor_property(n, v, unreal.PropertyAccessChangeNotifyMode.NEVER)
            kridlo().set_collision_profile_name("NoCollision")
            h = pridej(rozbitne, d["model"] + "_kus", nazev, d["misto"], p["otoceni"])
            vlozene.append(_vloz_kus(h, d["model"], *kusy[d["model"]], zvuk))
            K = unreal.AttachmentRule.KEEP_WORLD
            h.attach_to_component(kridlo(), "", K, K, K, False)
            zavesene.append((h, dvere[d["model"]]))
        zapis("{}: {} oken, {} kusů vybavení a {} dveřních křídel se dá rozbít, s {} kusy zhasne i světlo.".format(
            nazev, len(p["okna"]), sum(k[0] in kusy for k in p["kusy"]), len(p["dvere"]), zhasne))
    _zkontroluj_kusy(vlozene)
    for h, d in zavesene:
        kridlo = d.get_component_by_class(unreal.StaticMeshComponent)
        if h.root_component.get_attach_parent() != kridlo or kridlo.get_editor_property("visible") or str(kridlo.get_collision_profile_name()) != "NoCollision":
            raise s.Chyba("{} nedrží na dveřích, hráč by narážel do neviditelných.".format(h.get_actor_label()))
    s.uloz_mapu()


def popis():
    cesta = os.path.join(KOREN, "vystup", s.MAPA.split("/")[-1], "unreal_import.json")
    if not os.path.exists(cesta):
        raise s.Chyba("Chybí soubor {}. Vyrobí ho priprav_mapu.py.".format(cesta))
    with open(cesta, encoding="utf-8") as f:
        return [p for p in json.load(f)["pamatky"] if p.get("uvnitr")]


def hlavni():
    if not s.T or not hasattr(unreal, "BlueprintDslToolset"):
        raise s.Chyba("V projektu není zapnutý plugin All Toolsets, bez něj nejde skládat Blueprinty.")
    if not hasattr(unreal, "DataflowScriptingSubsystem") or not hasattr(unreal, "GeometryScript_MeshSimplification"):
        raise s.Chyba("Chybí pluginy Geometry Collection a Geometry Script, bez nich nejde modely rozdělit na kusy. V Unrealu 5.9 je zapíná plugin All Toolsets.")
    import vzhled
    pamatky = popis()
    lomy, drobnost, prach, otisk = materialy()
    modely, hmotnosti = drobnosti(vzhled, drobnost, prach)
    zvuk, utlum, nejvic = zvuky()
    ulomky_material()
    kusy = vyrob_kusy(pamatky, lomy)
    do_mapy(pamatky, kusy, zvuk, *blueprinty(modely, hmotnosti, zvuk, utlum, nejvic, otisk))


if __name__ == "__main__":
    zapis.spust(hlavni, "Ničení je hotové.", "Ničení se nepodařilo dokončit.")
