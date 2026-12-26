"""Společné nástroje pro hrac.py, auto.py, doprava.py a noc.py: import modelů, materiály, ovládání a skládání Blueprintů.

Všechno se vyrábí od nuly, ze šablon Unrealu se nic nebere. Sám o sobě se tenhle soubor nespouští.
"""
import importlib
import os
import time
import traceback

import unreal

import denni_doba

importlib.reload(denni_doba)

L = unreal.EditorAssetLibrary
T = getattr(unreal, "BlueprintToolset", None)
HRA = "/Game/GrandTour"
MAPA = HRA + "/Mapy/plzen_centrum"
OVLADANI = HRA + "/Ovladani"


class Chyba(Exception):
    """Srozumitelná chyba, kterou ukážeme uživateli."""


class Zprava:
    def __init__(self, nazev, soubor):
        self.nazev, self.soubor, self.radky = nazev, soubor, []

    def __call__(self, text, uroven="log"):
        self.radky.append(text)
        getattr(unreal, uroven)("[Grand Tour {}] {}".format(self.nazev, text))

    def spust(self, prace, hotovo, nehotovo):
        """Pustí práci, výsledek zapíše do souboru a vrátí, jestli se povedla."""
        uspech = False
        try:
            prace()
            uspech = True
        except Chyba as e:
            self(str(e), "log_error")
        except Exception:
            self(traceback.format_exc(), "log_error")
        self.radky.insert(0, hotovo if uspech else nehotovo)
        with open(self.soubor, "w", encoding="utf-8") as f:
            f.write("\n".join(self.radky) + "\n")
        return uspech


# ---------------------------------------------------------------- assety

def nastav(objekt, hodnoty):
    for k, v in hodnoty.items():
        objekt.set_editor_property(k, v)
    return objekt


def uloz(objekt):
    for _ in range(10):                          # při souběžném importu si soubor může zrovna číst jiný editor
        if L.save_loaded_asset(objekt, only_if_is_dirty=False):
            return objekt
        time.sleep(1)
    raise Chyba("Nepodařilo se uložit " + objekt.get_path_name())


def nacti(cesta):
    objekt = L.load_asset(cesta)
    if not objekt:
        raise Chyba("V projektu chybí " + cesta)
    return objekt


def asset(slozka, jmeno, trida, tovarna):
    """Asset, který v projektu být má. Když ještě není, založí ho."""
    cesta = slozka + "/" + jmeno
    if L.does_asset_exist(cesta):
        return L.load_asset(cesta)
    novy = unreal.AssetToolsHelpers.get_asset_tools().create_asset(jmeno, slozka, trida, tovarna)
    if not novy:
        raise Chyba("Nepodařilo se založit " + cesta)
    return novy


def _uloha(soubor, slozka, jmeno, volby=None):
    if not os.path.exists(soubor):
        raise Chyba("Chybí soubor " + soubor)
    uloha = nastav(unreal.AssetImportTask(), dict(filename=soubor, destination_path=slozka, destination_name=jmeno, automated=True,
                                                  replace_existing=True, save=True, async_=False))
    if volby:
        uloha.set_editor_property("options", volby)
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([uloha])
    return L.load_asset(slozka + "/" + jmeno)


def importuj_model(soubor, slozka, jmeno):
    volby = nastav(unreal.FbxImportUI(), dict(
        import_mesh=True, import_materials=False, import_textures=False, import_animations=False, import_as_skeletal=False,
        automated_import_should_detect_type=False, mesh_type_to_import=unreal.FBXImportType.FBXIT_STATIC_MESH))
    nastav(volby.static_mesh_import_data, dict(combine_meshes=True, auto_generate_collision=False))
    model = _uloha(soubor, slozka, jmeno, volby)
    if not isinstance(model, unreal.StaticMesh):
        raise Chyba("Ze souboru {} nevznikl model.".format(os.path.basename(soubor)))
    return model


def importuj_postavu(soubor, slozka, jmeno, kostra=None):
    """Model s kostrou a s tvarem pro fyziku. Bez `kostra` dostane vlastní."""
    cesta = slozka + "/" + jmeno
    stary = L.load_asset(cesta) if L.does_asset_exist(cesta) else None
    kostra = kostra or (stary.get_editor_property("skeleton") if stary else None)
    volby = nastav(unreal.FbxImportUI(), dict(
        import_mesh=True, import_materials=False, import_textures=False, import_animations=False, import_as_skeletal=True,
        automated_import_should_detect_type=False, mesh_type_to_import=unreal.FBXImportType.FBXIT_SKELETAL_MESH, create_physics_asset=False))
    if kostra:
        volby.set_editor_property("skeleton", kostra)
    model = _uloha(soubor, slozka, jmeno, volby)
    if not isinstance(model, unreal.SkeletalMesh) or not model.get_editor_property("skeleton"):
        raise Chyba("Ze souboru {} nevznikl model s kostrou.".format(os.path.basename(soubor)))
    # Tvar pro fyziku import sám nezaloží.
    fyzika, E = cesta + "_PhysicsAsset", unreal.SkeletalMeshEditorSubsystem
    if not model.get_editor_property("physics_asset") \
            and not (L.does_asset_exist(fyzika) and E.assign_physics_asset(model, L.load_asset(fyzika))) and not E.create_physics_asset(model):
        raise Chyba("Model {} nemá tvar pro fyziku.".format(jmeno))
    return model


def importuj_pohyb(soubor, slozka, jmeno, kostra):
    volby = nastav(unreal.FbxImportUI(), dict(
        import_mesh=False, import_materials=False, import_textures=False, import_animations=True, import_as_skeletal=True,
        automated_import_should_detect_type=False, mesh_type_to_import=unreal.FBXImportType.FBXIT_ANIMATION, skeleton=kostra))
    pohyb = _uloha(soubor, slozka, jmeno, volby)
    if not isinstance(pohyb, unreal.AnimSequence):
        raise Chyba("Ze souboru {} nevznikl pohyb.".format(os.path.basename(soubor)))
    return pohyb


def importuj_obrazek(soubor, slozka, jmeno, druh="barva"):
    """druh: barva, data (šedé hodnoty) nebo normala."""
    o = _uloha(soubor, slozka, jmeno)
    if not isinstance(o, unreal.Texture2D):
        raise Chyba("Ze souboru {} nevznikl obrázek.".format(os.path.basename(soubor)))
    K = unreal.TextureCompressionSettings
    nastav(o, dict(srgb=druh == "barva", compression_settings={"barva": K.TC_DEFAULT, "data": K.TC_MASKS, "normala": K.TC_NORMALMAP}[druh]))
    return uloz(o)


def importuj_zvuk(soubor, slozka, jmeno, dokola=False):
    """Zvuk ze souboru WAV. dokola = smyčka, která musí navazovat a běžet i tehdy, když zrovna není slyšet."""
    z = _uloha(soubor, slozka, jmeno)
    if not isinstance(z, unreal.SoundWave):
        raise Chyba("Ze souboru {} nevznikl zvuk.".format(os.path.basename(soubor)))
    nastav(z, dict(looping=dokola))
    if dokola:
        nastav(z, dict(virtualization_mode=unreal.VirtualizationMode.PLAY_WHEN_SILENT, sound_asset_compression_type=unreal.SoundAssetCompressionType.PCM))
    return uloz(z)


def bez_nanite(model):
    """Průhledné materiály Nanite neumí."""
    E = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    n = E.get_nanite_settings(model)
    n.set_editor_property("enabled", False)
    E.set_nanite_settings(model, n, True)
    return uloz(model)


def zkontroluj_rozmery(model, ocekavane, zapis, tolerance=2.0):
    if isinstance(model, unreal.SkeletalMesh):
        b = model.get_bounds()
        mam = [getattr(b.origin, o) + z * getattr(b.box_extent, o) for z in (-1, 1) for o in "xyz"]
    else:
        k = model.get_bounding_box()
        mam = [k.min.x, k.min.y, k.min.z, k.max.x, k.max.y, k.max.z]
    if max(abs(a - b) for a, b in zip(mam, ocekavane)) > tolerance:
        raise Chyba("{} má jiné rozměry nebo otočení, než má mít: {} místo {} cm.".format(model.get_name(), [round(m, 1) for m in mam], ocekavane))
    zapis("{}: rozměry sedí ({} x {} x {} cm).".format(model.get_name(), *[round(mam[i + 3] - mam[i]) for i in range(3)]))


# ---------------------------------------------------------------- materiály

class Material:
    """Skládá nový materiál z uzlů."""

    def __init__(self, slozka, jmeno):
        self.E = unreal.MaterialEditingLibrary
        self.m = asset(slozka, jmeno, unreal.Material, unreal.MaterialFactoryNew())
        self.E.delete_all_material_expressions(self.m)
        self.y = -600

    def uzel(self, druh, **hodnoty):
        self.y += 130
        return nastav(self.E.create_material_expression(self.m, getattr(unreal, "MaterialExpression" + druh), -900 + self.y // 4, self.y), hodnoty)

    def cislo(self, jmeno, hodnota):
        return self.uzel("ScalarParameter", parameter_name=jmeno, default_value=hodnota)

    def denni(self, jmeno):
        """Číslo, které se ve hře mění podle denní doby (denni_doba.py)."""
        return denni_doba.napoj(self.uzel("CollectionParameter"), jmeno)

    def barva(self, jmeno, hodnota=(0.5, 0.5, 0.5)):
        return self.uzel("VectorParameter", parameter_name=jmeno, default_value=unreal.LinearColor(*hodnota, 1))

    def obrazek(self, jmeno, textura, souradnice=None, druh="Color"):
        u = self.uzel("TextureSampleParameter2D", parameter_name=jmeno, texture=textura,
                      sampler_type=getattr(unreal.MaterialSamplerType, "SAMPLERTYPE_" + druh.upper()))
        if souradnice:
            self.spoj(souradnice, u, "UVs")
        return u

    def spoj(self, odkud, kam, vstup, vystup=""):
        if isinstance(odkud, tuple):
            odkud, vystup = odkud
        if not self.E.connect_material_expressions(odkud, vystup, kam, vstup):
            raise Chyba("V materiálu {} nejde zapojit {}.".format(self.m.get_name(), vstup))
        return kam

    def krat(self, a, b):
        u = self.uzel("Multiply")
        for co, kam in ((a, "A"), (b, "B")):
            if isinstance(co, (int, float)):
                u.set_editor_property("const_" + kam.lower(), co)
            else:
                self.spoj(co, u, kam)
        return u

    def vypocet(self, popis, kod, vysledek, **vstupy):
        """Uzel s vlastním výpočtem. `vysledek`: kolik čísel vrací (1 až 3)."""
        u = self.uzel("Custom", code=kod, description=popis, output_type=getattr(unreal.CustomMaterialOutputType, "CMOT_FLOAT{}".format(vysledek)))
        u.set_editor_property("inputs", [nastav(unreal.CustomInput(), dict(input_name=j)) for j in vstupy])
        for jmeno, zdroj in vstupy.items():
            self.spoj(zdroj, u, jmeno)
        return u

    def vystup(self, odkud, vlastnost, vyvod=""):
        if isinstance(odkud, tuple):
            odkud, vyvod = odkud
        if not self.E.connect_material_property(odkud, vyvod, getattr(unreal.MaterialProperty, "MP_" + vlastnost)):
            raise Chyba("V materiálu {} nejde připojit výstup {}.".format(self.m.get_name(), vlastnost))

    def hotovo(self, **hodnoty):
        nastav(self.m, hodnoty)
        self.E.recompile_material(self.m)
        return uloz(self.m)


def odstin(slozka, jmeno, vzor, cisla=None, barvy=None, obrazky=None):
    """Obměna materiálu s vlastními hodnotami."""
    E = unreal.MaterialEditingLibrary
    mi = asset(slozka, jmeno, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    E.set_material_instance_parent(mi, vzor)
    for k, v in (cisla or {}).items():
        E.set_material_instance_scalar_parameter_value(mi, k, v)
    for k, v in (barvy or {}).items():
        E.set_material_instance_vector_parameter_value(mi, k, unreal.LinearColor(*v, 1))
    for k, v in (obrazky or {}).items():
        E.set_material_instance_texture_parameter_value(mi, k, v)
    E.update_material_instance(mi)
    return uloz(mi)


# ---------------------------------------------------------------- ovládání

def akce(jmeno, druh="AXIS1D"):
    """Jedna věc, kterou může hráč udělat (Input Action). druh: BOOLEAN, AXIS1D nebo AXIS2D."""
    a = asset(OVLADANI, "IA_" + jmeno, unreal.InputAction, unreal.InputAction_Factory())
    a.set_editor_property("value_type", getattr(unreal.InputActionValueType, druh))
    return uloz(a)


def klavesy(jmeno, seznam):
    """Přiřazení kláves (Input Mapping Context). seznam: (akce, klávesa, úpravy hodnoty)."""
    imc = asset(OVLADANI, "IMC_" + jmeno, unreal.InputMappingContext, unreal.InputMappingContext_Factory())
    druhy = {"osa_y": (unreal.InputModifierSwizzleAxis, dict(order=unreal.InputAxisSwizzle.YXZ)),
             "opacne": (unreal.InputModifierNegate, {}), "opacne_y": (unreal.InputModifierNegate, dict(x=False, y=True, z=False)),
             "mrtva_zona": (unreal.InputModifierDeadZone, dict(lower_threshold=0.15)),
             "podle_casu": (unreal.InputModifierScaleByDeltaTime, {}), "krat_60": (unreal.InputModifierScalar, dict(scalar=unreal.Vector(60, 60, 60)))}
    vysledek = []
    for a, klavesa, upravy in seznam:
        k = unreal.Key()
        if not k.import_text(klavesa) or k.export_text() != klavesa:
            raise Chyba("Neznámá klávesa " + klavesa)
        vysledek.append(nastav(unreal.EnhancedActionKeyMapping(), dict(
            action=a, key=k, modifiers=[nastav(unreal.new_object(druhy[u][0], imc), druhy[u][1]) for u in upravy])))
    data = imc.get_editor_property("default_key_mappings")
    data.set_editor_property("mappings", vysledek)
    imc.set_editor_property("default_key_mappings", data)
    if len(imc.get_editor_property("default_key_mappings").get_editor_property("mappings")) != len(seznam):
        raise Chyba("Klávesy se nepodařilo uložit do " + imc.get_name())
    return uloz(imc)


# ---------------------------------------------------------------- Blueprinty

def blueprint(slozka, jmeno, predek):
    cesta = slozka + "/" + jmeno
    if L.does_asset_exist(cesta):
        return L.load_asset(cesta)
    bp = T.create(slozka, jmeno, predek)
    if not bp:
        raise Chyba("Nepodařilo se založit Blueprint " + cesta)
    return bp


def promenne(bp, **druhy):
    """Proměnné Blueprintu. Hodnota je jméno typu, nebo třída, na kterou má proměnná odkazovat."""
    mam = {str(v.get_editor_property("name")) for v in T.list_variables(bp, unreal.BlueprintVariableScope.MEMBER)}
    for jmeno, druh in druhy.items():
        if jmeno not in mam:
            T.add_variable(bp, jmeno, druh) if isinstance(druh, str) else T.add_object_variable(bp, jmeno, druh)
    T.compile_blueprint(bp)


def casti(bp):
    """Součásti Blueprintu podle jména: (objekt, úchyt)."""
    s, F = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem), unreal.SubobjectDataBlueprintFunctionLibrary
    vysledek = {}
    for h in s.k2_gather_subobject_data_for_blueprint(bp):
        o = F.get_associated_object(s.k2_find_subobject_data_from_handle(h))
        if o:
            vysledek[o.get_name().replace("_GEN_VARIABLE", "")] = (o, h)
    return vysledek


def cast(bp, trida, jmeno, rodic=None, **hodnoty):
    """Přidá do Blueprintu součást (nebo najde tu, která už v něm je) a nastaví ji. rodic = jméno součásti, na které drží."""
    mam = casti(bp)
    if jmeno not in mam:
        s = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
        uchyt = mam[rodic][1] if rodic else s.k2_gather_subobject_data_for_blueprint(bp)[0]
        novy, duvod = s.add_new_subobject(unreal.AddNewSubobjectParams(parent_handle=uchyt, new_class=trida, blueprint_context=bp))
        if str(duvod) or not s.rename_subobject(novy, unreal.Text(jmeno)):
            raise Chyba("Součást {} se nepodařilo přidat: {}".format(jmeno, duvod))
        mam = casti(bp)
        if jmeno not in mam:
            raise Chyba("Součást {} po přidání v Blueprintu není.".format(jmeno))
    return nastav(mam[jmeno][0], hodnoty)


def zapis_text(bp, text):
    """Zapíše do Blueprintu události a funkce v textové podobě a přeloží ho. Chyba kterékoli funkce práci zastaví."""
    D = unreal.BlueprintDslToolset.get_default_object()
    try:
        D.call_method("Write", args=(bp.get_path_name().split(".")[0], text))
    except Exception as chyba:
        raise Chyba("Do {} se nepodařilo zapsat logiku: {}".format(bp.get_name(), chyba))
    potize = [str(p) for p in T.compile_blueprint(bp)]
    if potize:
        raise Chyba("{} nejde přeložit: {}".format(bp.get_name(), "; ".join(potize[:6])))


def funkce(bp, jmena):
    """Založí prázdné funkce, které v Blueprintu ještě nejsou."""
    mam = {g.get_name() for g in T.list_graphs(bp)}
    for jmeno in jmena:
        if jmeno not in mam:
            T.add_function_graph(bp, jmeno, None)


def zridka(bp, vterin):
    """Není potřeba počítat v každém snímku."""
    zaklad = unreal.get_default_object(bp.generated_class())
    tik = zaklad.get_editor_property("primary_actor_tick")
    tik.set_editor_property("tick_interval", vterin)
    zaklad.set_editor_property("primary_actor_tick", tik)


class Graf:
    """Skládá logiku v Blueprintu: uzel = odkaz na funkci, spoje podle jmen vývodů. Začíná s prázdným grafem."""

    def __init__(self, bp, jmeno="EventGraph"):
        self.bp, self.graf, self.poradi = bp, T.get_graph(bp, jmeno), 0
        for n in T.find_nodes(self.graf):
            T.delete_node(n)

    def udalost(self, jmeno):
        self.poradi += 1
        n = T.add_event(self.bp, jmeno, unreal.IntPoint(0, self.poradi * 400))
        if not n:
            raise Chyba("Nejde přidat událost " + jmeno)
        return n

    def akce(self, a):
        """Událost pro Input Action."""
        return self.udalost("entry EnhancedInput|" + a.get_path_name().split(".")[0])

    def uzel(self, odkaz, /, **vstupy):
        self.poradi += 1
        n = T.create_node(self.graf, odkaz, unreal.IntPoint(self.poradi * 40, self.poradi * 30))
        if not n:
            raise Chyba("Nejde vytvořit uzel " + odkaz)
        self.napoj(n, **vstupy)
        return n

    def napoj(self, n, /, **vstupy):
        # Nejdřív spoje, až pak čísla: početní uzly poznají typ vývodu teprve podle toho, co je k nim připojené.
        for jmeno, hodnota in sorted(vstupy.items(), key=lambda v: not isinstance(v[1], (tuple, unreal.EdGraphNode))):
            if isinstance(hodnota, tuple):
                T.connect_pins(self.vyvod(hodnota[0], hodnota[1], False), self.vyvod(n, jmeno, True))
            elif isinstance(hodnota, unreal.EdGraphNode):
                T.connect_pins(self.vyvod(hodnota, None, False), self.vyvod(n, jmeno, True))
            else:
                T.set_pin_value(self.vyvod(n, jmeno, True), str(hodnota))

    def vyvod(self, n, jmeno, vstup):
        info = T.get_node_infos([n])[0]
        vyvody = info.get_editor_property("input_pins" if vstup else "output_pins")
        jmena = [str(v.get_editor_property("name")) for v in vyvody]
        if jmeno is None:       # jediný datový výstup
            i = [k for k, v in enumerate(vyvody) if str(v.get_editor_property("type_id")) != "Exec"][0]
        elif jmeno in jmena:
            i = jmena.index(jmeno)
        elif jmeno.replace("_", " ") in jmena:
            i = jmena.index(jmeno.replace("_", " "))
        else:
            raise Chyba("Uzel {} nemá vývod {}, má {}.".format(info.get_editor_property("reference"), jmeno, jmena))
        return vyvody[i].get_editor_property("pin_id")

    def rada(self, zacatek, *uzly):
        """Zapojí uzly za sebe tak, jak se mají vykonat."""
        vychody = zacatek if isinstance(zacatek, list) else [zacatek]       # víc větví se může sejít do jedné
        for dalsi in uzly:
            for v in vychody:
                n, v = v if isinstance(v, tuple) else (v, "then")
                T.connect_pins(self.vyvod(n, v, False), self.vyvod(dalsi, "execute", True))
            vychody = [dalsi]
        return vychody[0]

    def jen_kdyz(self, zacatek, podminka, *uzly):
        """Uzly se vykonají, jen když platí podmínka. Vrátí obě větve, aby se dalo pokračovat."""
        vetev = self.kdyz(podminka)
        self.rada(zacatek, vetev)
        return [self.rada((vetev, "then"), *uzly), (vetev, "else")]

    def denni(self, jmeno):
        """Přečte číslo, které se ve hře mění podle denní doby (denni_doba.py). Uzel musí být v řadě dřív než ty, co hodnotu použijí."""
        denni_doba.zaloz()
        return self.uzel("KismetMaterialLibrary.GetScalarParameterValue", Collection="{0}.{1}".format(denni_doba.CESTA, denni_doba.JMENO), ParameterName=jmeno)

    # Časté výpočty
    def fce(self, jmeno, /, **vstupy):
        return self.uzel("KismetMathLibrary." + jmeno, **vstupy)

    def krat(self, a, b):
        return self.fce("Multiply_DoubleDouble", A=a, B=b)

    def plus(self, a, b):
        return self.fce("Add_DoubleDouble", A=a, B=b)

    def minus(self, a, b):
        return self.fce("Subtract_DoubleDouble", A=a, B=b)

    def vetsi(self, a, b):
        return self.fce("Greater_DoubleDouble", A=a, B=b)

    def a_zaroven(self, a, b):
        return self.fce("BooleanAND", A=a, B=b)

    def nebo(self, a, b):
        return self.fce("BooleanOR", A=a, B=b)

    def vyber(self, podminka, ano, ne):
        return self.fce("SelectFloat", A=ano, B=ne, bPickA=podminka)

    def podil(self, hodnota, od, do):
        """0 až 1 podle toho, kde je hodnota mezi od a do."""
        return self.fce("MapRangeClamped", Value=hodnota, InRangeA=od, InRangeB=do, OutRangeA="0.0", OutRangeB="1.0")

    def plynule(self, x):
        """Rozjezd a dojezd bez trhnutí: x*x*(3-2x), stejně jako v postava/clovek.py."""
        return self.krat(self.krat(x, x), self.minus(3.0, self.krat(x, 2.0)))

    def kdyz(self, podminka):
        return self.uzel("|IfThenElse", Condition=podminka)

    def ovladani(self, imc):
        """Klávesy začnou platit, když hráč postavu nebo auto převezme, a přestanou, když je opustí."""
        for udalost, vyvod, funkce in (("ReceivePossessed", "NewController", "Add"), ("ReceiveUnpossessed", "OldController", "Remove")):
            e = self.udalost(udalost)
            hrac = self.uzel("cast PlayerController", Object=(e, vyvod))
            vstupy = self.uzel("pcsubsystem EnhancedInputLocalPlayerSubsystem", PlayerController=(hrac, "AsPlayer Controller"))
            konec = self.rada(e, hrac, self.uzel("EnhancedInputSubsystemInterface.{}MappingContext".format(funkce), self=vstupy,
                                                 MappingContext=imc.get_path_name()))
        return konec

    def hotovo(self, zapis):
        T.arrange_graph_layered(self.graf, None)
        for v in T.compile_blueprint(self.bp):
            zapis("{}: {}".format(self.bp.get_name(), v), "log_warning")


# ---------------------------------------------------------------- mapa

def uloz_rozdelane():
    """Před změnou mapy uloží rozdělanou práci. V otevřeném editoru se zeptá, v editoru bez okna není koho."""
    E = unreal.EditorLoadingAndSavingUtils
    return E.save_dirty_packages(True, True) if unreal.SystemLibrary.is_unattended() else E.save_dirty_packages_with_dialog(True, True)


def otevri_mapu(mapa=MAPA):
    svet = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    if svet.get_path_name().split(".")[0] != mapa:
        if not uloz_rozdelane() \
                or not unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level(mapa):
            raise Chyba("Mapu {} se nepodařilo otevřít. Nejdřív spusť importuj.py.".format(mapa))
        svet = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    return svet


def uloz_mapu():
    if not unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).save_current_level():
        raise Chyba("Mapu se nepodařilo uložit.")
