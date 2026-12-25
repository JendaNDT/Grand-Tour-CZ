"""Společná čísla denní doby: jestli je noc, svítí lampy a kolik oken. Samostatně se nespouští.

Ve hře je mění BP_Obloha (staví ho noc.py), řídí se podle nich materiály domů, lamp, stromů, semaforů a aut, světla Radbuzy a hodiny.
Výchozí hodnoty jsou den, proto v editoru a bez noc.py všechno vypadá jako dřív.
"""
import unreal

SLOZKA, JMENO = "/Game/GrandTour/Materialy", "MPC_Obloha"
CESTA = SLOZKA + "/" + JMENO
HODNOTY = {
    "Noc": 0.0,         # 0 = den, 1 = úplná tma
    "Den": 1.0,         # kolik je venku denního světla: k západu slunce ubývá mnohem rychleji, než přibývá Noc
    "Lampy": 0.0,       # jaký podíl veřejného osvětlení už svítí
    "Okna": 0.0,        # jaký podíl oken v domech svítí
    "Vylohy": 0.0,      # totéž pro výklady obchodů
    "Cas": 15.75,       # hodina 0 až 24
    "Hodiny": 0.0,      # 1 = na obrazovce jsou vidět hodiny
}


def zaloz():
    """Vrátí sadu čísel, a když v projektu ještě není, založí ji. Hotové číslo se nikdy nepřepisuje: materiály na něj odkazují
    podle skrytého označení a po výměně by ho přestaly vidět."""
    L = unreal.EditorAssetLibrary
    m = L.load_asset(CESTA) if L.does_asset_exist(CESTA) else unreal.AssetToolsHelpers.get_asset_tools().create_asset(
        JMENO, SLOZKA, unreal.MaterialParameterCollection, unreal.MaterialParameterCollectionFactoryNew())
    mam = list(m.get_editor_property("scalar_parameters") or [])
    jmena = {str(p.get_editor_property("parameter_name")) for p in mam}
    chybi = [j for j in HODNOTY if j not in jmena]
    for jmeno in chybi:
        p = unreal.CollectionScalarParameter()
        p.set_editor_property("parameter_name", jmeno)
        p.set_editor_property("default_value", HODNOTY[jmeno])
        mam.append(p)
    if chybi:
        m.set_editor_property("scalar_parameters", mam)
        L.save_loaded_asset(m, only_if_is_dirty=False)
    return m


def napoj(uzel, jmeno):
    """Uzlu CollectionParameter v materiálu řekne, které číslo má číst."""
    if jmeno not in HODNOTY:
        raise KeyError(jmeno)
    uzel.set_editor_property("collection", zaloz())
    uzel.set_editor_property("parameter_name", jmeno)
    return uzel