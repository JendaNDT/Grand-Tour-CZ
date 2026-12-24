"""Překládá logiku psanou v Pythonu (provoz/logika.py) do textového zápisu Blueprintů.

Umí jen to, co logika potřebuje: proměnné třídy s typy, funkce s typy, přiřazení, if, while, return, čísla, pravdivost,
vektory a slova z provoz/jazyk.py. Cokoli jiného ohlásí jako chybu i s číslem řádku. Unreal k tomu není potřeba.

Proč ne přímo Blueprint: logika se tak dá zkoušet v Pythonu tisíckrát rychleji než ve hře (testy/test_provozu.py).
"""
import ast

DRUHY = {"int": "Integer", "float": "Float", "bool": "Boolean", "Vector": "Vector Structure"}
M = "KismetMathLibrary."
POCTY = {ast.Add: "Add", ast.Sub: "Subtract", ast.Mult: "Multiply", ast.Div: "Divide"}
POROVNANI = {ast.Lt: "Less", ast.LtE: "LessEqual", ast.Gt: "Greater", ast.GtE: "GreaterEqual", ast.Eq: "EqualEqual", ast.NotEq: "NotEqual"}
# slovo z jazyk.py: (funkce Unrealu, typy vstupů, typ výsledku)
SLOVA = {"sqrt": ("Sqrt", ["float"], "float"), "floor": ("FFloor", ["float"], "int"), "trunc": ("FTrunc", ["float"], "int"),
         "lerp": ("VLerp", ["Vector", "Vector", "float"], "Vector"), "soucin": ("Dot_VectorVector", ["Vector", "Vector"], "float"),
         "delka": ("VSize", ["Vector"], "float"), "delka2d": ("VSizeXY", ["Vector"], "float"), "smer2d": ("Vector_Normal2D", ["Vector"], "Vector"),
         "nahoda": ("RandomFloat", [], "float"), "nahoda_mezi": ("RandomFloatInRange", ["float", "float"], "float"),
         "nahoda_cele": ("RandomInteger", ["int"], "int"), "Vector": ("MakeVector", ["float"] * 3, "Vector")}
PODLE_TYPU = {"min": ("Min", "FMin"), "max": ("Max", "FMax"), "clamp": ("Clamp", "FClamp"), "abs": ("Abs_Int", "Abs")}


class ChybaPrekladu(Exception):
    pass


def druh_pinu(typ):
    return "Array of " + DRUHY[typ[:-2]] if typ.endswith("[]") else DRUHY[typ]


def _typ(uzel):
    if uzel is None or isinstance(uzel, ast.Constant) and uzel.value is None:
        return None
    return uzel.value if isinstance(uzel, ast.Constant) else uzel.id


def cislo(x, typ):
    return repr(float(x)) if typ == "float" else str(int(x))


class Funkce:
    def __init__(self, uzel, program):
        self.uzel, self.program = uzel, program
        self.jmeno = uzel.name
        self.parametry = [(a.arg, _typ(a.annotation)) for a in uzel.args.args[1:]]
        self.vraci = _typ(uzel.returns)
        self.typy, self.mistni, self.poradi = dict(self.parametry), {}, 0
        # Blueprint nerozlišuje velká a malá písmena: místní „cas“ by se pletl s proměnnou „Cas“
        self.obsazena = {j.lower() for j in (*program.promenne, *program.zvenku, *program.jmena, *self.typy)}
        self.jinak = {}

    # -------------------------------------------------------- pomůcky

    def chyba(self, uzel, text):
        raise ChybaPrekladu("logika.py, řádek {}: {}".format(uzel.lineno, text))

    def nova(self, typ):
        """Pomocná místní proměnná."""
        self.poradi += 1
        jmeno = "_p{}".format(self.poradi)
        self.typy[jmeno] = self.mistni[jmeno] = typ
        return jmeno

    def prevod(self, uzel, hodnota, chci):
        text, typ = hodnota
        if typ == chci:
            return text
        if typ == "int" and chci == "float":
            if text.lstrip("-").isdigit():
                return text + ".0"
            return "(`{}Conv_IntToDouble` {})".format(M, text)
        self.chyba(uzel, "místo {} tu je {}".format(chci, typ))

    # -------------------------------------------------------- výrazy: vrací (text, typ), do `pred` přidá, co se musí stát předtím

    def vyraz(self, u, pred):
        if isinstance(u, ast.Constant):
            if isinstance(u.value, bool):
                return ("true" if u.value else "false"), "bool"
            if isinstance(u.value, (int, float)):
                typ = "int" if isinstance(u.value, int) else "float"
                return cislo(u.value, typ), typ
        elif isinstance(u, ast.Name):
            if u.id not in self.typy:
                self.chyba(u, "proměnná {} ještě nemá hodnotu".format(u.id))
            return "(`local.{}`)".format(self.jinak.get(u.id, u.id)), self.typy[u.id]
        elif isinstance(u, ast.Attribute):
            return self._clen(u, pred)
        elif isinstance(u, ast.Subscript):
            pole, typ = self.vyraz(u.value, pred)
            if not typ.endswith("[]"):
                self.chyba(u, "{} není pole".format(ast.unparse(u.value)))
            return "(`|GetArrayItem` {} {})".format(pole, self.prevod(u, self.vyraz(u.slice, pred), "int")), typ[:-2]
        elif isinstance(u, ast.UnaryOp):
            return self._jeden(u, pred)
        elif isinstance(u, ast.BinOp):
            return self._pocet(u, pred)
        elif isinstance(u, ast.Compare) and len(u.ops) == 1:
            a, b = self.vyraz(u.left, pred), self.vyraz(u.comparators[0], pred)
            spolu = a[1] if a[1] == b[1] else "float"
            if spolu not in ("int", "float") and not (spolu == "bool" and isinstance(u.ops[0], (ast.Eq, ast.NotEq))):
                self.chyba(u, "tyhle hodnoty neumím porovnat")
            pripona = {"int": "IntInt", "float": "DoubleDouble", "bool": "BoolBool"}[spolu]
            return "(`{}{}_{}` {} {})".format(M, POROVNANI[type(u.ops[0])], pripona, self.prevod(u, a, spolu), self.prevod(u, b, spolu)), "bool"
        elif isinstance(u, ast.BoolOp):
            return self._logicke(u, pred)
        elif isinstance(u, ast.Call):
            return self._volani(u, pred)
        self.chyba(u, "tohle překlad neumí: " + ast.unparse(u))

    def _clen(self, u, pred):
        if isinstance(u.value, ast.Name) and u.value.id == "self":
            if u.attr not in self.program.promenne:
                self.chyba(u, "třída nemá proměnnou " + u.attr)
            return "(`self.{}`)".format(u.attr), self.program.promenne[u.attr]
        text, typ = self.vyraz(u.value, pred)
        if typ != "Vector" or u.attr not in ("x", "y", "z"):
            self.chyba(u, "{} nemá .{}".format(typ, u.attr))
        return "(.{} {})".format(u.attr, text), "float"

    def _jeden(self, u, pred):
        text, typ = self.vyraz(u.operand, pred)
        if isinstance(u.op, ast.Not):
            return "(`{}Not_PreBool` {})".format(M, self.prevod(u, (text, typ), "bool")), "bool"
        if isinstance(u.op, ast.USub) and typ in ("int", "float"):
            if isinstance(u.operand, ast.Constant):
                return "-" + text, typ
            return ("(`{}Subtract_IntInt` 0 {})" if typ == "int" else "(`{}Subtract_DoubleDouble` 0.0 {})").format(M, text), typ
        self.chyba(u, "tohle překlad neumí: " + ast.unparse(u))

    def _pocet(self, u, pred):
        a, b = self.vyraz(u.left, pred), self.vyraz(u.right, pred)
        if "Vector" in (a[1], b[1]):
            if isinstance(u.op, (ast.Add, ast.Sub)) and a[1] == b[1]:
                return "(`{}{}_VectorVector` {} {})".format(M, POCTY[type(u.op)], a[0], b[0]), "Vector"
            if isinstance(u.op, ast.Mult) and a[1] == "Vector":
                return "(`{}Multiply_VectorFloat` {} {})".format(M, a[0], self.prevod(u, b, "float")), "Vector"
            self.chyba(u, "vektory umím jen sčítat, odčítat a násobit číslem")
        if isinstance(u.op, ast.Mod) and a[1] == b[1] == "int":
            return "(`{}Percent_IntInt` {} {})".format(M, a[0], b[0]), "int"
        if type(u.op) not in POCTY:
            self.chyba(u, "tohle překlad neumí: " + ast.unparse(u))
        typ = "int" if a[1] == b[1] == "int" and not isinstance(u.op, ast.Div) else "float"
        return "(`{}{}_{}` {} {})".format(M, POCTY[type(u.op)], "IntInt" if typ == "int" else "DoubleDouble", self.prevod(u, a, typ), self.prevod(u, b, typ)), typ

    @staticmethod
    def _bezpecne(u):
        """Dá se výraz spočítat i tehdy, když na něm nezáleží? Čtení z pole s neplatným číslem by Unreal hlásil jako chybu."""
        return not any(isinstance(x, (ast.Subscript, ast.Call)) for x in ast.walk(u))

    def _logicke(self, u, pred):
        """Blueprint vyhodnotí vždy obě strany. Kde to vadí, rozepíšeme `and` a `or` na podmínky."""
        a_zaroven = isinstance(u.op, ast.And)
        if all(self._bezpecne(x) for x in u.values[1:]):
            text = self.prevod(u, self.vyraz(u.values[0], pred), "bool")
            for x in u.values[1:]:
                text = "(`{}{}` {} {})".format(M, "BooleanAND" if a_zaroven else "BooleanOR", text, self.prevod(x, self.vyraz(x, pred), "bool"))
            return text, "bool"
        v = self.nova("bool")
        pred.append("(set `local.{}` {})".format(v, self.prevod(u, self.vyraz(u.values[0], pred), "bool")))
        for x in u.values[1:]:
            uvnitr = []
            hodnota = self.prevod(x, self.vyraz(x, uvnitr), "bool")
            uvnitr.append("(set `local.{}` {})".format(v, hodnota))
            podminka = "(`local.{}`)".format(v) if a_zaroven else "(`{}Not_PreBool` (`local.{}`))".format(M, v)
            pred.append("(if {} {})".format(podminka, " ".join(uvnitr)))
        return "(`local.{}`)".format(v), "bool"

    def _volani(self, u, pred):
        if isinstance(u.func, ast.Attribute):                       # vlastní funkce
            f = self.program.podpis(u.func.attr)
            if f is None or len(f[0]) != len(u.args):
                self.chyba(u, "neznámá funkce nebo jiný počet vstupů: " + ast.unparse(u))
            vstupy = [self.prevod(u, self.vyraz(a, pred), t) for a, t in zip(u.args, f[0])]
            text = "(`self.{}`{})".format(u.func.attr, "".join(" " + v for v in vstupy))
            if f[1] is None:
                return text, None
            self.poradi += 1
            jmeno = "v{}".format(self.poradi)
            pred.append("(bind {} {})".format(jmeno, text))
            return jmeno, f[1]
        jmeno = u.func.id
        vstupy = [self.vyraz(a, pred) for a in u.args]
        if jmeno == "len":
            return "(`KismetArrayLibrary.Array_Length` {})".format(vstupy[0][0]), "int"
        if jmeno == "float":
            return self.prevod(u, vstupy[0], "float"), "float"
        if jmeno in PODLE_TYPU:
            typ = "int" if all(v[1] == "int" for v in vstupy) else "float"
            return "(`{}{}` {})".format(M, PODLE_TYPU[jmeno][typ == "float"], " ".join(self.prevod(u, v, typ) for v in vstupy)), typ
        if jmeno == "smer_na_uhel":
            return "(`{0}DegAtan2` (.y {1}) (.x {1}))".format(M, vstupy[0][0]), "float"
        if jmeno == "uhel_rozdil":
            return "(`{0}NormalizeAxis` (`{0}Subtract_DoubleDouble` {1} {2}))".format(M, *(self.prevod(u, v, "float") for v in vstupy)), "float"
        if jmeno in SLOVA and len(vstupy) == len(SLOVA[jmeno][1]):
            f, typy, vysledek = SLOVA[jmeno]
            return "(`{}{}`{})".format(M, f, "".join(" " + self.prevod(u, v, t) for v, t in zip(vstupy, typy))), vysledek
        self.chyba(u, "tohle slovo překlad nezná: " + jmeno)

    # -------------------------------------------------------- příkazy

    def prikazy(self, seznam):
        ven = []
        for u in seznam:
            self.prikaz(u, ven)
        return ven

    def prikaz(self, u, ven):
        if isinstance(u, ast.Expr) and isinstance(u.value, ast.Constant):
            return                                                    # popis funkce
        if isinstance(u, ast.Expr) and isinstance(u.value, ast.Call):
            pred = []
            text, typ = self.vyraz(u.value, pred)
            ven += pred + ([text] if typ is None else [])
        elif isinstance(u, ast.Assign) and len(u.targets) == 1:
            pred = []
            hodnota = self.vyraz(u.value, pred)
            self._prirad(u, u.targets[0], hodnota, pred)
            ven += pred
        elif isinstance(u, ast.If):
            pred = []
            podminka = self.prevod(u, self.vyraz(u.test, pred), "bool")
            jinak = " (else {})".format(" ".join(self.prikazy(u.orelse))) if u.orelse else ""
            ven += pred + ["(if {} {}{})".format(podminka, " ".join(self.prikazy(u.body)), jinak)]
        elif isinstance(u, ast.While) and not u.orelse:
            pred = []
            podminka = self.prevod(u, self.vyraz(u.test, pred), "bool")
            if pred:                                                  # podmínka se nedá spočítat jedním výrazem: před smyčkou a na konci každého kola
                v = self.nova("bool")
                telo, znovu = self.prikazy(u.body), []
                podminka2 = self.prevod(u, self.vyraz(u.test, znovu), "bool")
                ven += pred + ["(set `local.{}` {})".format(v, podminka)]
                ven.append("(while (`local.{0}`) {1} (set `local.{0}` {2}))".format(v, " ".join(telo + znovu), podminka2))
            else:
                ven.append("(while {} {})".format(podminka, " ".join(self.prikazy(u.body))))
        elif isinstance(u, ast.Return):
            pred = []
            text = "" if u.value is None else " " + self.prevod(u, self.vyraz(u.value, pred), self.vraci)
            ven += pred + ["(return{})".format(text)]
        else:
            self.chyba(u, "tohle překlad neumí: " + ast.unparse(u).splitlines()[0])

    def _prirad(self, u, cil, hodnota, pred):
        if isinstance(cil, ast.Name):
            if cil.id in dict(self.parametry):
                self.chyba(u, "vstup {} se nesmí měnit".format(cil.id))
            if cil.id not in self.typy:
                jmeno = cil.id
                while jmeno.lower() in self.obsazena:
                    jmeno += "_"
                self.obsazena.add(jmeno.lower())
                self.jinak[cil.id] = jmeno
                self.typy[cil.id] = self.mistni[jmeno] = hodnota[1]
            pred.append("(set `local.{}` {})".format(self.jinak[cil.id], self.prevod(u, hodnota, self.typy[cil.id])))
        elif isinstance(cil, ast.Attribute):
            text, typ = self._clen(cil, pred)
            pred.append("(set `self.{}` {})".format(cil.attr, self.prevod(u, hodnota, typ)))
        elif isinstance(cil, ast.Subscript):
            pole, typ = self.vyraz(cil.value, pred)
            misto = self.prevod(u, self.vyraz(cil.slice, pred), "int")
            pred.append("(`KismetArrayLibrary.Array_Set` {} {} {} false)".format(pole, misto, self.prevod(u, hodnota, typ[:-2])))
        else:
            self.chyba(u, "sem se nedá přiřadit")

    # -------------------------------------------------------- celá funkce

    def hlavicka(self):
        text = "(params{})".format("".join(" ({} :type {})".format(j, _uvozovky(DRUHY[t])) for j, t in self.parametry))
        if self.vraci:
            text += " (returns (Vysledek :type {}))".format(_uvozovky(DRUHY[self.vraci]))
        return text

    def zapis(self):
        telo = self.prikazy(self.uzel.body)
        mistni = "".join(" ({} :type {})".format(j, _uvozovky(DRUHY[t])) for j, t in self.mistni.items())
        return "(fn `{}` {} (locals{})\n  {})".format(self.jmeno, self.hlavicka(), mistni, "\n  ".join(telo))


def _uvozovky(druh):
    return '"{}"'.format(druh) if " " in druh else druh


class Program:
    """`zvenku`: funkce, které jsou napsané přímo v Blueprintu, jako {jméno: ([typy vstupů], typ výsledku)}."""

    def __init__(self, zdrojak, zvenku=None):
        trida = next(u for u in ast.parse(zdrojak).body if isinstance(u, ast.ClassDef))
        self.promenne = {u.target.id: _typ(u.annotation) for u in trida.body if isinstance(u, ast.AnnAssign)}
        self.zvenku = zvenku or {}
        self.jmena = [u.name for u in trida.body if isinstance(u, ast.FunctionDef)]
        self.funkce = {u.name: Funkce(u, self) for u in trida.body if isinstance(u, ast.FunctionDef)}

    def podpis(self, jmeno):
        if jmeno in self.zvenku:
            return self.zvenku[jmeno]
        f = self.funkce.get(jmeno)
        return f and ([t for _, t in f.parametry], f.vraci)

    def hlavicky(self):
        return "\n".join("(fn `{}` {})".format(f.jmeno, f.hlavicka()) for f in self.funkce.values())

    def zapis(self):
        return "\n\n".join(f.zapis() for f in self.funkce.values())
