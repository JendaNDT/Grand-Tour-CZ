"""Import mapy do Unreal Engine 5.9.

Spouští se uvnitř editoru: menu Tools (nebo File) > Execute Python Script… a vybrat tento soubor.
Návod krok za krokem je v souboru NAVOD.md vedle. Skript se dá pouštět opakovaně:
modely přepíše a svoje objekty v mapě nahradí, tvoje vlastní objekty nechá být.

Prostřední čtverec je v mapě plzen_centrum, každý další ve vlastní úrovni v Mapy/Ctverce. Sousední čtverec, na kterém se od
minula nic nezměnilo, se přeskočí. Proměnná prostředí GRANDTOUR_CTVERCE (jména oddělená čárkou) naimportuje jen vyjmenované
čtverce, slovo spolecne místo jmen jen společné modely a materiály. Díky tomu může víc editorů připravovat víc čtverců najednou,
stará se o to importuj_soubezne.py.
"""
import importlib
import json
import os
import re
import sys
import traceback
import zlib

import unreal

ZNACKA = "GrandTourImport"      # podle ní skript pozná objekty, které sám vytvořil
OTISK = "GrandTourOtisk"        # u úrovně čtverce: z čeho vznikla
TOLERANCE_CM = 5.0

try:
    _TADY = os.path.dirname(os.path.abspath(__file__))
except NameError:
    _TADY = os.path.dirname(os.path.abspath(sys.argv[0]))
VYBRANE = [j for j in os.environ.get("GRANDTOUR_CTVERCE", "").split(",") if j]
ZPRAVA = os.path.join(_TADY, "posledni_import{}.txt".format("_" + VYBRANE[0] if VYBRANE else ""))
SPOLECNE = os.path.join(os.path.dirname(_TADY), "vystup", "unreal_spolecne.json")
if _TADY not in sys.path:
    sys.path.insert(0, _TADY)
import vzhled  # noqa: E402
import pamatky  # noqa: E402
import stavebnice  # noqa: E402
import ctverce  # noqa: E402

importlib.reload(vzhled)            # editor si jinak pamatuje verzi z minulého spuštění
importlib.reload(pamatky)
importlib.reload(stavebnice)
importlib.reload(ctverce)

zprava = []


def zapis(text, uroven="log"):
    zprava.append(text)
    getattr(unreal, uroven)("[Grand Tour] " + text)


class ChybaImportu(Exception):
    """Srozumitelná chyba, kterou ukážeme uživateli."""


def subsystem(trida):
    return unreal.get_editor_subsystem(trida)


# ---------------------------------------------------------------- modely

def importuj_soubor(cesta, slozka):
    uloha = unreal.AssetImportTask()
    for vlastnost, hodnota in dict(filename=cesta, destination_path=slozka, automated=True,
                                   replace_existing=True, save=True, async_=False).items():
        uloha.set_editor_property(vlastnost, hodnota)
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([uloha])

    assety = subsystem(unreal.EditorAssetSubsystem)
    modely = [a for a in (assety.load_asset(c) for c in assety.list_assets(slozka, recursive=True))
              if isinstance(a, unreal.StaticMesh)]
    if not modely:
        raise ChybaImportu("Ze souboru {} nevznikl žádný model.".format(os.path.basename(cesta)))
    return modely


def stare_modely(slozka):
    """Modely, které ve složce zůstaly z minulého importu."""
    if not stavebnice.L.does_directory_exist(slozka):
        return []
    return [m for m in (stavebnice.L.load_asset(c) for c in stavebnice.L.list_assets(slozka, recursive=True)) if isinstance(m, unreal.StaticMesh)]


def nastav_model(model, laky):
    """Přesné kolize podle tvaru modelu, aby se dalo chodit po zemi, střechách i mostech, a materiály."""
    vzhled.obarvi(model, laky)
    telo = model.get_editor_property("body_setup")
    if telo:
        telo.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
    # Nanite by kolize zjednodušil a u tak malých modelů nic nepřinese.
    nastroj = subsystem(unreal.StaticMeshEditorSubsystem)
    nanite = nastroj.get_nanite_settings(model)
    nanite.set_editor_property("enabled", False)
    nastroj.set_nanite_settings(model, nanite, apply_changes=False)
    # Poloha obrázku na povrchu je v metrech přes celé město. Zkrácená čísla by ji pár kilometrů od středu zaokrouhlila na metry a tráva i dlažba by se roztáhly.
    stavba = nastroj.get_lod_build_settings(model, 0)
    stavba.set_editor_property("use_full_precision_u_vs", True)
    nastroj.set_lod_build_settings(model, 0, stavba)


def meze(model):
    k = model.get_bounding_box()
    return [k.min.x, k.min.y, k.min.z], [k.max.x, k.max.y, k.max.z]


def blok(model):
    """Jméno bloku mapy, ze kterého model je. Když Unreal všechny bloky spojil do jednoho modelu, vrátí None."""
    nalez = re.search(r"(teren|budovy|znaceni|znacky)_\d\d", model.get_name())
    return nalez.group(0) if nalez else None


def umisteni(model, bloky):
    """Porovná rozměry modelu s očekávanými a vrátí, kam ho v mapě položit."""
    if blok(model) in bloky:
        ocekavane = bloky[blok(model)]
    else:   # Unreal spojil všechny bloky do jednoho modelu
        ocekavane = {"min": [min(b["min"][i] for b in bloky.values()) for i in range(3)],
                     "max": [max(b["max"][i] for b in bloky.values()) for i in range(3)]}
    lo, hi = meze(model)
    olo, ohi = ocekavane["min"], ocekavane["max"]
    odchylka = max(abs(a - b) for a, b in zip(lo + hi, olo + ohi))
    if odchylka <= TOLERANCE_CM:
        return [0.0, 0.0, 0.0], odchylka

    # Stejná velikost, ale model je vycentrovaný do nuly: stačí ho posunout na místo.
    rozmer = max(abs((h - l) - (oh - ol)) for l, h, ol, oh in zip(lo, hi, olo, ohi))
    stredy = max(abs(l + h) / 2 for l, h in zip(lo[:2], hi[:2]))
    if rozmer <= TOLERANCE_CM and stredy <= TOLERANCE_CM:
        return [ol - l for l, ol in zip(lo, olo)], rozmer
    raise ChybaImportu(
        "Model {} má po importu jinou polohu, otočení nebo měřítko, než má mít.\n"
        "Očekáváno od {} do {}, naměřeno od {} do {} (cm).".format(
            model.get_name(), [round(v) for v in olo], [round(v) for v in ohi], [round(v) for v in lo], [round(v) for v in hi]))


# ---------------------------------------------------------------- mapa

def otevri_mapu(mapa):
    if not stavebnice.uloz_rozdelane():
        raise ChybaImportu("Ukládání rozdělané práce bylo zrušeno, import jsem proto nespustil.")
    urovne = subsystem(unreal.LevelEditorSubsystem)
    if subsystem(unreal.EditorAssetSubsystem).does_asset_exist(mapa):
        ok = urovne.load_level(mapa)
    else:
        ok = urovne.new_level(mapa)
    if not ok:
        raise ChybaImportu("Nepodařilo se otevřít mapu " + mapa + ".")


def smaz_predchozi_import():
    herci = subsystem(unreal.EditorActorSubsystem)
    stare = [h for h in herci.get_all_level_actors() if h and h.actor_has_tag(ZNACKA)]
    vzhled.smaz_porost(subsystem(unreal.UnrealEditorSubsystem).get_editor_world())
    if stare:
        herci.destroy_actors(stare)
        zapis("Nahrazuji {} objektů z minulého importu.".format(len(stare)))


def oznac(herec, jmeno, slozka):
    herec.set_actor_label(jmeno)
    herec.set_folder_path("GrandTour/" + slozka)
    herec.set_editor_property("tags", [ZNACKA])
    return herec


def pridej(co, jmeno, slozka, misto=(0, 0, 0), otoceni=None):
    herci = subsystem(unreal.EditorActorSubsystem)
    vloz = herci.spawn_actor_from_object if isinstance(co, unreal.Object) and not isinstance(co, type) else herci.spawn_actor_from_class
    herec = vloz(co, unreal.Vector(*misto), otoceni or unreal.Rotator(roll=0.0, pitch=0.0, yaw=0.0))
    if not herec:
        raise ChybaImportu("Nepodařilo se vložit do mapy: " + jmeno)
    return oznac(herec, jmeno, slozka)


def jen_na_oko(herec):
    """Čáry a koleje leží pár milimetrů nad vozovkou: narazit se do nich nedá a stín nevrhají."""
    dil = herec.get_component_by_class(unreal.StaticMeshComponent)
    dil.set_collision_profile_name("NoCollision")
    dil.set_editor_property("cast_shadow", False)


def pridej_svetlo_a_start(start):
    slunce = pridej(unreal.DirectionalLight, "Slunce", "Svetlo", (0, 0, 20000), unreal.Rotator(roll=0.0, pitch=-42.0, yaw=-50.0))
    svetlo = slunce.get_component_by_class(unreal.DirectionalLightComponent)
    svetlo.set_mobility(unreal.ComponentMobility.MOVABLE)
    svetlo.set_editor_property("atmosphere_sun_light", True)
    pridej(unreal.SkyAtmosphere, "Atmosfera", "Svetlo")
    obloha = pridej(unreal.SkyLight, "Obloha", "Svetlo", (0, 0, 20000)).get_component_by_class(unreal.SkyLightComponent)
    obloha.set_mobility(unreal.ComponentMobility.MOVABLE)
    obloha.set_editor_property("real_time_capture", True)
    obloha.set_editor_property("intensity", 1.6)            # jinak jsou stíny pod stromy skoro černé
    opar = pridej(unreal.ExponentialHeightFog, "Opar", "Svetlo").get_component_by_class(unreal.ExponentialHeightFogComponent)
    opar.set_editor_property("start_distance", 6000.0)      # venku to není poznat, uvnitř staveb by ale opar ze slunečné ulice všechno zašedil
    # Oko se přizpůsobuje světlu jen trochu. Bez omezení by pod stromy přepálilo všechno, co je na slunci.
    obraz = pridej(unreal.PostProcessVolume, "Expozice", "Svetlo")
    obraz.set_editor_property("unbound", True)
    volby = obraz.get_editor_property("settings")
    for jmeno, hodnota in (("auto_exposure_min_brightness", 0.5), ("auto_exposure_max_brightness", 2.2), ("lumen_skylight_leaking", 0.08)):
        volby.set_editor_property("override_" + jmeno, True)
        volby.set_editor_property(jmeno, hodnota)
    obraz.set_editor_property("settings", volby)

    misto = (start["x"], start["y"], start["z"] + 120.0)     # střed postavy je asi metr nad zemí
    smer = unreal.Rotator(roll=0.0, pitch=0.0, yaw=start["smer"])
    pridej(unreal.PlayerStart, "Start hrace", "Hra", misto, smer)
    subsystem(unreal.UnrealEditorSubsystem).set_level_viewport_camera_info(
        unreal.Vector(start["x"], start["y"], start["z"] + 250.0), smer)


# ---------------------------------------------------------------- kontrola

def zmer_body(body, posun):
    """Pustí shora paprsek a porovná výšku střech a země s připravenými daty. `posun`: kde leží střed čtverce (cm)."""
    svet = subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    nezmereno, chyby, nejvetsi = [], [], 0.0
    for b in body:
        zasah = unreal.SystemLibrary.line_trace_single(
            svet, unreal.Vector(b["x"] + posun[0], b["y"] + posun[1], 50000.0), unreal.Vector(b["x"] + posun[0], b["y"] + posun[1], -20000.0),
            unreal.TraceTypeQuery.ECC_VISIBILITY, True, [], unreal.DrawDebugTrace.NONE)
        # n-tice HitResult: 0 = zasáhl, 5 = místo dopadu
        udaje = zasah.to_tuple() if zasah else None
        if not udaje or not udaje[0]:
            nezmereno.append(b["nazev"])
            continue
        rozdil = abs(udaje[5].z - b["z"])
        nejvetsi = max(nejvetsi, rozdil)
        if rozdil > TOLERANCE_CM:
            chyby.append("{} o {:.0f} cm".format(b["nazev"], rozdil))
    return nezmereno, chyby, nejvetsi


def zmer_porost(mista, celkem):
    """Ověří, že v mapě jsou všechny stromy, lampy, lavičky i auta. U vybraných míst paprsek zkontroluje, že stojí na zemi."""
    herci = [h for h in subsystem(unreal.EditorActorSubsystem).get_all_level_actors() if isinstance(h, unreal.InstancedFoliageActor)]
    pocet = sum(c.get_instance_count() for h in herci for c in h.get_components_by_class(unreal.InstancedStaticMeshComponent))
    if pocet != celkem:
        return "Stromů, lamp, laviček a aut je v mapě {} místo {}.".format(pocet, celkem)
    svet = subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    spatne = 0
    for x, y, z, *na_moste in mista[::max(len(mista) // 120, 1)]:
        zasah = unreal.SystemLibrary.line_trace_single(
            svet, unreal.Vector(x, y, z + 250.0), unreal.Vector(x, y, z - 3000.0),       # zpod okapů a korun
            unreal.TraceTypeQuery.ECC_VISIBILITY, True, herci, unreal.DrawDebugTrace.NONE)
        udaje = zasah.to_tuple() if zasah else None
        zem = udaje[5].z if udaje and udaje[0] else None
        # Mostovka může patřit sousednímu čtverci, který tu teď není. Paprsek pak dopadne až pod most.
        spatne += (zem is None or abs(zem - z) > TOLERANCE_CM) and not (any(na_moste) and (zem is None or zem < z))
    return "{} zkontrolovaných stromů, lamp nebo košů nestojí na zemi.".format(spatne) if spatne else None


def spolecne(postup):
    """Materiály a modely, které mají všechny čtverce stejné. Cesty k nim zapíše, aby je další editor už nevyráběl."""
    if VYBRANE and VYBRANE != ["spolecne"]:
        if not os.path.isfile(SPOLECNE):
            raise ChybaImportu("Společné modely ještě nejsou v projektu. Nejdřív pusť importuj.py bez GRANDTOUR_CTVERCE.")
        with open(SPOLECNE, encoding="utf-8") as f:
            sada = json.load(f)
        nacti = lambda cesty: {k: stavebnice.nacti(c) for k, c in cesty.items()}                 # noqa: E731
        return {k: nacti(v) for k, v in sada["laky"].items()}, nacti(sada["stromy"]), sada["popis_stromu"], nacti(sada["ulice"]), nacti(sada["dalka"])
    postup.enter_progress_frame(1, "Materiály domů")
    laky = {"budovy": vzhled.materialy_domu()}
    postup.enter_progress_frame(1, "Materiály země")
    laky["teren"] = laky["znaceni"] = vzhled.materialy_zeme()
    postup.enter_progress_frame(1, "Modely stromů")
    typy, popis_stromu = vzhled.modely_stromu(importuj_soubor)
    postup.enter_progress_frame(1, "Lampy, lavičky a auta")
    laky["znacky"] = vzhled.materialy_ulic()
    typy_ulic, dalka = vzhled.modely_ulic(importuj_soubor, laky["znacky"]), ctverce.materialy_dalky(vzhled)
    cesty = lambda veci: {k: v.get_path_name().split(".")[0] for k, v in veci.items()}          # noqa: E731
    with open(SPOLECNE, "w", encoding="utf-8") as f:
        json.dump(dict(laky={k: cesty(v) for k, v in laky.items()}, stromy=cesty(typy), popis_stromu=popis_stromu, ulice=cesty(typy_ulic), dalka=cesty(dalka)), f)
    return laky, typy, popis_stromu, typy_ulic, dalka


def otisk(nazev):
    """Z čeho úroveň čtverce vzniká. Když se to od minula nezměnilo, není potřeba ji skládat znovu."""
    soucet = 0
    for cesta in [os.path.join(ctverce.slozka(nazev), f) for f in ("unreal_import.json", "teren.glb", "budovy.glb", "znaceni.glb", "znacky.glb", "stromy.json", "vybaveni.json", "dalka.glb", "dalka.png")] \
            + [os.path.join(_TADY, f) for f in ("importuj.py", "vzhled.py")]:
        with open(cesta, "rb") as f:
            soucet = zlib.crc32(f.read(), soucet)
    return str(soucet)


def hotovy(nazev):
    cesta = ctverce.uroven(nazev)
    return nazev != ctverce.CENTRUM and stavebnice.L.does_asset_exist(cesta) and stavebnice.L.get_metadata_tag(stavebnice.L.load_asset(cesta), OTISK) == otisk(nazev)


def ctverec(nazev, postup, laky, typy, popis_stromu, typy_ulic, dalka):
    """Naimportuje jeden čtverec, složí z něj jeho úroveň a zkontroluje ji. Vrátí, jestli je všechno v pořádku."""
    popis, data = ctverce.popis(nazev), ctverce.slozka(nazev)
    centrum = nazev == ctverce.CENTRUM
    obsah = "{}/{}".format(stavebnice.HRA if centrum else ctverce.MODELY, nazev)
    posun = [0.0, 0.0] if centrum else popis["posun"]
    otevri_mapu(ctverce.uroven(nazev))
    v_poradku = True
    kameny = pamatky.materialy(vzhled.skvrny_zeme()) if popis["pamatky"] else {}
    stavby = [(p, pamatky.modely(importuj_soubor, p, kameny, TOLERANCE_CM)) for p in popis["pamatky"]]
    hotove, zrusene = [], []
    for soubor in popis["soubory"]:
        postup.enter_progress_frame(1, "{}: {}".format(nazev, soubor["soubor"]))
        if not soubor["bloky"]:                          # v lese nemusí stát žádná budova ani značka, zbýt tu může jen něco z minulého importu
            zrusene += stare_modely(obsah + "/" + soubor["slozka"])
            continue
        modely = importuj_soubor(os.path.join(data, soubor["soubor"]), obsah + "/" + soubor["slozka"])
        zrusene += [m for m in modely if blok(m) and blok(m) not in soubor["bloky"]]      # z minulého importu, v nové mapě v tom místě nic není
        modely = [m for m in modely if not blok(m) or blok(m) in soubor["bloky"]]
        if len(modely) not in (1, len(soubor["bloky"])):
            raise ChybaImportu("Ze souboru {} vzniklo {} modelů místo {}.".format(soubor["soubor"], len(modely), len(soubor["bloky"])))
        for model in modely:
            misto, odchylka = umisteni(model, soubor["bloky"])
            nastav_model(model, laky[soubor["slozka"]])
            hotove.append((model, soubor["slozka"], [misto[0] + posun[0], misto[1] + posun[1], misto[2]], odchylka))
    for model, *_ in hotove:        # až nakonec: Unreal mezitím přepočítává všechny modely najednou
        stavebnice.uloz(model)
    if not centrum:
        ctverce.model_dalky(nazev, dalka, vzhled, importuj_soubor)
    zapis("{}: {} modelů, rozměry sedí (největší odchylka {:.1f} cm).".format(nazev, len(hotove), max(h[3] for h in hotove)))

    postup.enter_progress_frame(1, nazev + ": skládám")
    smaz_predchozi_import()
    for model, slozka, misto, _ in hotove:
        herec = pridej(model, model.get_name(), slozka.capitalize(), misto)
        if slozka == "znaceni":
            jen_na_oko(herec)
    for p, casti in stavby:
        pamatky.postav(pridej, p, casti)
        zapis("Památka {}: {} částí, rozměry sedí.".format(p["nazev"], len(casti)))
    if centrum:
        vzhled.uklid_letecky_snimek(obsah + "/teren")
        pridej_svetlo_a_start(popis["start"])

    nezmereno, chyby, nejvetsi = zmer_body(popis["kontrolni_body"], posun)
    zmereno = len(popis["kontrolni_body"]) - len(nezmereno)
    if chyby:
        v_poradku = False
        zapis("{}: výšky NESEDÍ: {}.".format(nazev, ", ".join(chyby)), "log_error")
    elif zmereno:
        zapis("Výšky střech a země sedí v {} místech (největší rozdíl {:.1f} cm).".format(zmereno, nejvetsi))
    if nezmereno:
        v_poradku = False
        zapis("{}: nešlo změřit: {}.".format(nazev, ", ".join(nezmereno)), "log_warning")

    # Stromy až po měření, jinak by paprsek shora končil v korunách.
    postup.enter_progress_frame(1, nazev + ": stromy, lampy, lavičky a auta")
    svet = subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    stromu, mista = vzhled.rozmisti_stromy(svet, os.path.join(data, "stromy.json"), typy, popis_stromu, posun)
    kusu, mista_kusu = vzhled.rozmisti_vybaveni(svet, os.path.join(data, "vybaveni.json"), typy_ulic, posun)
    potiz = zmer_porost(mista, stromu + kusu) or zmer_porost(mista_kusu, stromu + kusu)
    if potiz:
        v_poradku = False
        zapis(nazev + ": " + potiz, "log_error")
    else:
        zapis("Stromy a keře: {}, lampy, lavičky, koše a auta: {}. Stojí na zemi.".format(stromu, kusu))
    if v_poradku and not centrum:
        stavebnice.L.set_metadata_tag(svet, OTISK, otisk(nazev))
    if not subsystem(unreal.LevelEditorSubsystem).save_current_level():
        v_poradku = False
        zapis("Mapu {} se nepodařilo uložit.".format(nazev), "log_warning")
    for jmeno, cesta in [(m.get_name(), m.get_path_name()) for m in zrusene]:                # až teď: uložená mapa už je nepoužívá
        if unreal.EditorAssetLibrary.delete_asset(cesta):
            zapis("Smazal jsem starý model {}, nová mapa ho nemá.".format(jmeno))
        else:
            zapis("Starý model {} se nepodařilo smazat, v mapě ale není.".format(jmeno), "log_warning")
    return v_poradku


def hlavni():
    if VYBRANE == ["spolecne"]:
        with unreal.ScopedSlowTask(4, "Grand Tour CZ: společné modely") as postup:
            spolecne(postup)
        zapis("Společné modely a materiály jsou v projektu.")
        return True
    vse = ctverce.seznam()
    nezname = [j for j in VYBRANE if j not in vse]
    if nezname:
        raise ChybaImportu("Tyhle čtverce v mapa.json nejsou: " + ", ".join(nezname))
    prace = VYBRANE or vse[1:] + vse[:1]                # centrum nakonec: zůstane otevřené a sousedi už v něm mohou stát v dálce
    for nazev in prace:
        ctverce.popis(nazev)                            # chybějící data ať se poznají hned, ne po půl hodině
    v_poradku = True
    with unreal.ScopedSlowTask(4 + 6 * len(prace), "Grand Tour CZ: import mapy") as postup:
        postup.make_dialog(False)
        sada = spolecne(postup)
        for nazev in prace:
            if hotovy(nazev):
                postup.enter_progress_frame(6, nazev)
                zapis("{}: beze změny, nechávám ho být.".format(nazev))
                continue
            v_poradku &= ctverec(nazev, postup, *sada)
            unreal.SystemLibrary.collect_garbage()
        if not VYBRANE and len(vse) > 1:
            ctverce.do_mapy(vse[1:], pridej, oznac)
            subsystem(unreal.LevelEditorSubsystem).save_current_level()
            zapis("Čtverců kolem centra: {}, načítají se {:.0f} m od hráče.".format(len(vse) - 1, ctverce.NACIST / 100))
    return v_poradku


def spust():
    try:
        v_poradku = hlavni()
        nadpis = "Mapa je hotová" if v_poradku else "Mapa je v editoru, ale něco nesedí"
    except (ChybaImportu, vzhled.ChybaVzhledu, stavebnice.Chyba) as chyba:
        v_poradku, nadpis = False, "Import se nepovedl"
        zapis(str(chyba), "log_error")
    except Exception:
        v_poradku, nadpis = False, "Import skončil neočekávanou chybou"
        zapis(traceback.format_exc(), "log_error")
    text = "\n".join(zprava)
    with open(ZPRAVA, "w", encoding="utf-8") as f:
        f.write(nadpis + "\n" + unreal.SystemLibrary.get_engine_version() + "\n\n" + text + "\n")
    if not v_poradku:
        dovetek = "Pošli Claudovi obsah souboru:\n" + ZPRAVA
    elif unreal.EditorAssetLibrary.does_asset_exist("/Game/GrandTour/Postava/BP_Hrac"):
        dovetek = "Teď stejným způsobem spusť doprava.py a noc.py, ať doprava i lampy sedí na nové mapě."
    else:
        dovetek = "Teď stejným způsobem spusť hrac.py a po něm auto.py."
    unreal.EditorDialog.show_message(nadpis, text + "\n\n" + dovetek, unreal.AppMsgType.OK)
    return v_poradku


spust()
