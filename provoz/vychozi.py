"""Hodnoty, se kterými provoz začíná. Používá je zkouška v Pythonu i stavba Blueprintu v Unrealu (do_unrealu/provoz.py)."""
import ast

DO_PREKAZEK = 24            # kolik překážek na silnici se vejde do seznamu
ZACATEK = {"AVpredu": -1, "AVzadu": -1, "AUsek": -1, "ADalsi": -1, "AMinuly": -1, "APredtim": -1, "ATrpi": -99.0, "CSmer": 1, "CPrechod": -1,
           "UPrvni": -1, "UPosledni": -1, "UVyjel": -1, "PAuto": -9.0, "PDost": -9.0, "VZvonil": -99.0}
PRAZDNO = {"int": 0, "float": 0.0, "bool": False, "Vector": (0.0, 0.0, 0.0)}


def typy(zdrojak):
    """{proměnná: typ} ze zdrojového textu logika.py."""
    trida = next(u for u in ast.parse(zdrojak).body if isinstance(u, ast.ClassDef))
    return {u.target.id: u.annotation.value for u in trida.body if isinstance(u, ast.AnnAssign)}


def hodnoty(typy_, data, aut, chodcu):
    """Všechny proměnné. Vektory jsou trojice čísel."""
    usek = {"UPrvni", "UPosledni", "UVyjel", "UMiri"}
    delky = {"P": len(data["POd"]), "S": len(data["SCyklus"]), "A": aut, "C": chodcu, "V": sum(data["KVozuN"]), "BDrzi": len(data["BlokOd"]), "Bliz": sum(data["KVozuN"])}
    ven = {}
    for jmeno, typ in typy_.items():
        if jmeno in data:
            ven[jmeno] = data[jmeno]
        elif typ.endswith("[]"):
            n = len(data["UOd"]) if jmeno in usek else DO_PREKAZEK if jmeno.startswith("Prek") else delky.get(jmeno, delky.get(jmeno[0]))
            ven[jmeno] = [ZACATEK.get(jmeno, PRAZDNO[typ[:-2]])] * n
        else:
            ven[jmeno] = PRAZDNO[typ]
    ven["ADt"] = [0.09 * a / aut for a in range(aut)]           # každé auto se rozhoduje v jiném snímku
    ven.update(HracPrechod=-1, Houka=-1, Zvoni=-1, Hodina=9, VidetVuz=90000.0, Blizko=6000.0, Daleko=26000.0, VuzSmer=(1.0, 0.0, 0.0))
    return ven
