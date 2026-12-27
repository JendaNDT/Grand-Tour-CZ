"""Řízení dopravy a chodců ve hře. Jeden zdroj pro zkoušku v Pythonu (testy/test_provozu.py) i pro Blueprint BP_Provoz.

Do Blueprintu soubor překládá do_unrealu/preklad.py, proto se tu smí používat jen to, co překlad umí: proměnné popsané
nahoře ve třídě, funkce s typy, if, while, return a slova z jazyk.py. `and` a `or` se vyhodnocují zleva a jen dokud je třeba.
Jednotky jsou jako v Unrealu: centimetry a vteřiny, x = východ, y = jih. Auto a chodec jsou čísla do polí.

Auto jede po úseku (pruh nebo průjezd křižovatkou) a v každém úseku tvoří auta řadu. Na konci pruhu potřebuje povolení
k průjezdu: dostane ho, když za křižovatkou je místo, nikdo mu nekříží cestu a nikoho s předností neomezí. Kde jsou semafory,
musí mít navíc zelenou. Světla se střídají podle pevného plánu, skupina světel je číslo do polí začínajících na S.

Tramvaj jezdí po uzavřeném okruhu své linky (pole začínající na K) a její poloha je jediné číslo: kolik cm od začátku okruhu má předek.
Auta před kolejemi pouštějí tramvaj, na společné koleji jedou za sebou. Kde se koleje kříží, vjede tam vždycky jen jedna.
"""
from provoz.jazyk import (Vector, clamp, delka, delka2d, floor, lerp, nahoda, nahoda_cele, nahoda_mezi, smer2d, smer_na_uhel,  # noqa: F401
                          soucin, sqrt, trunc, uhel_rozdil)


class Provoz:
    # Mapa. Plní ji pipeline/doprava.py a pipeline/chodci.py přes vystup/*/provoz.json a za hry se nemění.
    Body: "Vector[]"            # body všech úseků za sebou
    BodV: "float[]"             # nejvyšší rychlost v bodě
    UOd: "int[]"                # úsek: kde začínají jeho body
    UN: "int[]"                 # a kolik jich je
    UL: "float[]"               # délka
    UKrok: "float[]"            # vzdálenost dvou bodů
    USpojka: "bool[]"           # průjezd křižovatkou
    UZdroj: "int[]"             # ze kterého pruhu průjezd vede
    UUhel: "float[]"            # o kolik stupňů doprava se na něm zatočí
    URozchod: "float[]"         # jak daleko na průjezdu ještě překáží autům, která ze stejného pruhu jedou jinam
    UDalsiOd: "int[]"
    UDalsiN: "int[]"
    UKolizeOd: "int[]"
    UKolizeN: "int[]"
    UPrechodOd: "int[]"
    UPrechodN: "int[]"
    Dalsi: "int[]"              # kam se dá z úseku pokračovat
    DalsiP: "float[]"           # s jakou pravděpodobností (narůstá do 1)
    Kolize: "int[]"             # průjezdy, které se s tímhle kříží
    KolizeDo: "float[]"         # kde na nich křížení končí
    KolizePrednost: "bool[]"    # musím jim dát přednost
    PrechodC: "int[]"           # číslo přechodu na úseku
    PrechodS: "float[]"         # a kde na něm je
    PrechodDal: "float[]"       # jak daleko před ním zastaví střed auta: u stopčáry dál než jinde
    POd: "Vector[]"             # přechod: od kraje ke kraji vozovky
    PDo: "Vector[]"
    TOd: "int[]"                # trasa chodců: kde začínají její body
    TN: "int[]"
    TBody: "Vector[]"
    TPrechod: "int[]"           # přechod, na kterém bod leží, nebo -1
    TStranou: "float[]"         # o kolik se tam dá uhnout z trasy a do ničeho nenarazit
    Losy: "int[]"               # pruhy, kde se objevují nová auta; důležité a dlouhé jsou v seznamu víckrát, pokaždé s jinou částí
    LosyMin: "float[]"          # ta část pruhu: odkud
    LosyMax: "float[]"          # a kam
    Mista: "int[]"               # body tras, kde se objevují noví chodci
    MistaT: "int[]"              # a na které trase leží
    USemafor: "int[]"           # skupina světel, která řídí konec pruhu, nebo -1
    UStop: "float[]"            # o kolik cm před koncem pruhu stojí semafor
    PSemafor: "int[]"           # skupina světel pro chodce na přechodu, nebo -1
    SCyklus: "float[]"          # po kolika vteřinách se světla skupiny opakují
    SZacatek: "float[]"         # kdy v cyklu začíná zelená
    SZelena: "float[]"          # a jak dlouho svítí
    SChodci: "bool[]"           # světla pro chodce nemají oranžovou

    # Mřížka políček přes celou mapu. Co je u hráče, najde podle ní hra hned, i když je mapa velká. Seznamy výš jsou seřazené po políčkách.
    Mriz: "float"               # strana políčka
    MrizX: "float"              # levý horní roh mapy
    MrizY: "float"
    MrizS: "int"                # kolik je sloupců
    MrizR: "int"                # a řad
    MLosyOd: "int[]"            # kde v seznamu Losy začíná políčko
    MLosyN: "int[]"             # a kolik jich tam má
    MLosyNej: "int"             # nejvíc losů v jednom políčku
    MLideOd: "int[]"
    MLideN: "int[]"
    MLideNej: "int"
    MPrechodOd: "int[]"         # přechody v políčku a těsně kolem něj
    MPrechodN: "int[]"
    MPrechod: "int[]"
    MSemaforOd: "int[]"         # skupiny světel
    MSemaforN: "int[]"
    MSemafor: "int[]"

    # Tramvajové trati, plní je pipeline/tramvaje.py. Linka je uzavřený okruh, místa na něm jsou v cm od jeho začátku.
    KOd: "int[]"                # linka: kde začínají její body
    KN: "int[]"
    KL: "float[]"               # délka okruhu
    KKrok: "float[]"            # vzdálenost dvou bodů
    KDoba: "float[]"            # za kolik vteřin okruh objede
    KBody: "Vector[]"
    KDrat: "float[]"            # jak vysoko nad kolejí vede trolej
    KRychl: "float[]"           # nejvyšší rychlost v bodě
    KGlob: "float[]"            # místo na skutečné koleji: linky, které jedou po stejné, tu mají stejná čísla
    KMista: "float[]"           # kde je tramvaj po každé šedesátině okruhu, 61 čísel za linku
    KSpoju: "float[]"           # kolik spojů jede v kterou hodinu, 24 čísel za linku
    KVozuOd: "int[]"            # které tramvaje lince patří
    KVozuN: "int[]"
    KZastOd: "int[]"            # zastávky linky
    KZastN: "int[]"
    ZastS: "float[]"            # kde v nich stojí předek
    ZastStoji: "float[]"        # a kolik vteřin
    ZastKonec: "bool[]"         # konečná
    ZastCil: "int[]"            # co má tramvaj, která sem jede, napsané na displeji
    KSemOd: "int[]"             # semafory, kterými se linka řídí
    KSemN: "int[]"
    SvetloS: "float[]"          # kde před nimi zastaví předek
    SvetloG: "int[]"            # skupina světel
    KPrechOd: "int[]"           # přechody přes koleje
    KPrechN: "int[]"
    KPrechS: "float[]"
    KPrechC: "int[]"
    KBlokOd: "int[]"            # místa, kde by se mohly potkat dvě tramvaje: křížení, výhybky
    KBlokN: "int[]"
    BlokOd: "float[]"           # kde na okruhu začíná
    BlokDo: "float[]"           # a jak je dlouhé
    BlokParOd: "int[]"
    BlokParN: "int[]"
    BlokPar: "int[]"            # křížení na jiné trase, která s ním nesmí být obsazená zároveň
    UZonaOd: "int[]"            # kde úsek pro auta vede přes koleje nebo po nich
    UZonaN: "int[]"
    ZonaLinka: "int[]"
    ZonaOd: "float[]"           # odkud kam na úseku
    ZonaDo: "float[]"
    ZonaStop: "float[]"         # kde před kolejemi zastaví předek auta; -1000 = rozhodlo se už na předchozím úseku
    ZonaKOd: "float[]"          # a které místo okruhu to je
    ZonaKDelka: "float[]"
    ZonaSoubeh: "bool[]"        # auto jede po koleji stejným směrem jako tramvaj
    VDelka: "float"             # délka tramvaje

    # Úseky a přechody za hry
    UPrvni: "int[]"             # auto, které je v úseku nejdál
    UPosledni: "int[]"
    UVyjel: "int[]"             # auto, které úsek opustilo naposled
    UMiri: "int[]"              # kolik aut má povoleno do pruhu vjet
    PChodcu: "int[]"            # kolik lidí je na přechodu nebo na něj chce
    PAuto: "float[]"            # kdy naposled přes přechod jelo auto, které už nezastaví
    PDost: "float[]"            # do kdy další lidé počkají, protože auto před přechodem stojí už dlouho

    # Semafory
    SStav: "int[]"              # co skupina ukazuje: 1 červená, 2 červená s oranžovou, 3 zelená, 4 oranžová
    SZmena: "bool"              # něco se přepnulo; po překreslení světel se nastaví zpátky na ne

    # Auta
    AStav: "int[]"              # 0 čeká na místo v ulicích, 1 jede, 2 nabourané
    AUsek: "int[]"
    AS: "float[]"               # kde na úseku je střed auta
    AV: "float[]"
    AZrychleni: "float[]"
    ADalsi: "int[]"
    AMinuly: "int[]"
    AVpredu: "int[]"
    AVzadu: "int[]"
    APredtim: "int[]"           # auto, které před ním vyjelo ze stejného pruhu do křižovatky
    ASmi: "bool[]"              # má povolení k průjezdu křižovatkou
    ACeka: "float[]"            # jak dlouho už stojí, čekání na zelenou se nepočítá
    AStyl: "float[]"            # někdo jezdí rychleji, někdo pomaleji
    ABlinkr: "int[]"
    APos: "Vector[]"
    ASmer: "Vector[]"           # kam auto míří, i do kopce
    AKolo: "float[]"            # kolikrát se otočila kola
    AVolant: "float[]"          # o kolik stupňů doprava jsou zatočená přední kola
    ADt: "float[]"              # čas od posledního rozhodnutí
    AOdklad: "float[]"          # čas, o který se auto ještě neposunulo (v dálce stačí každý druhý snímek)
    ATrpi: "float[]"            # kdy naposled houkalo

    # Chodci
    CStav: "int[]"              # 0 čeká na místo, 1 jde, 2 čeká u přechodu, 3 stojí, 4 leží sražený
    CTrasa: "int[]"
    CS: "float[]"               # kde na trase je, v metrech
    CSmer: "int[]"              # 1 nebo -1
    CV: "float[]"
    CRychlost: "float[]"        # jak rychle chodí
    COdstup: "float[]"          # jak moc se drží vpravo: 0 = uprostřed, 1 = úplně na kraji
    CCas: "float[]"             # jak dlouho je v tomhle stavu
    CPrechod: "int[]"           # přechod, který teď zabírá, nebo -1
    CUhyb: "Vector[]"           # o kolik uskočil před autem
    CPos: "Vector[]"
    CUhel: "float[]"            # kam jde
    CNatoceni: "float[]"        # kam je zrovna otočený
    COdklad: "float[]"

    # Tramvaje
    VStav: "int[]"              # 0 ve vozovně, 1 na trati
    VLinka: "int[]"
    VS: "float[]"               # kde na okruhu má předek
    VV: "float[]"
    VZrychl: "float[]"
    VZast: "int[]"              # která zastávka linky ji čeká
    VStoji: "float[]"           # kolik vteřin ještě bude stát v zastávce, 0 = jede
    VDvere: "float[]"           # 0 zavřené, 1 otevřené
    VSvetlo: "int[]"            # které semafory, přechod a křížení má před sebou
    VPrech: "int[]"
    VBlok: "int[]"              # první křížení, do kterého ještě nesmí
    VBlokZa: "int[]"            # první, které ještě celá neopustila
    VCeka: "float[]"            # jak dlouho jí něco stojí v cestě
    VZvonil: "float[]"
    VDt: "float[]"
    VOdklad: "float[]"
    VPos: "Vector[]"            # kde má předek
    VBlizko: "bool[]"           # je u hráče, takže si všímá aut a lidí
    BDrzi: "int[]"              # kolik tramvají v křížení je, nebo do něj má povoleno
    Bliz: "int[]"               # tramvaje u hráče
    BlizN: "int"
    DoPredku: "float"           # druhý výsledek funkce kdo_vpredu
    Zvoni: "int"                # tramvaj, která právě zazvonila, nebo -1; po přečtení se nastaví na -1
    Hodina: "int"               # kolik je ve hře hodin
    VidetVuz: "float"           # na tuhle dálku je tramvaj vidět

    # Hráč a překážky na silnici
    Cas: "float"
    HracPos: "Vector"
    HracVel: "Vector"
    HracRidi: "bool"
    VuzPos: "Vector"            # hráčovo auto, i když v něm nesedí
    VuzSmer: "Vector"
    VuzVel: "Vector"
    HracPrechod: "int"          # přechod, na kterém stojí hráč, nebo -1
    HledaPrechod: "int"
    PrekN: "int"
    PrekB: "Vector[]"
    PrekR: "float[]"
    PrekVel: "Vector[]"
    Houka: "int"                # auto, které právě zatroubilo, nebo -1; po přečtení se nastaví na -1
    HracOdhod: "Vector"         # kam hráče odhodilo auto, které do něj narazilo; po přečtení se vynuluje

    # Nastavení
    Blizko: "float"             # blíž k hráči se nová auta neobjevují
    Daleko: "float"             # dál od hráče provoz není
    Snimek: "int"

    # ------------------------------------------------------------ místa na úsecích

    def bod_useku(self, u: int, s: float) -> Vector:
        k = s / self.UKrok[u]
        i = clamp(floor(k), 0, self.UN[u] - 2)
        o = self.UOd[u] + i
        return lerp(self.Body[o], self.Body[o + 1], k - i)

    def bod_auta(self, a: int, s: float) -> Vector:
        """Bod na trase auta; s smí přesahovat přes začátek i konec úseku o pár metrů."""
        u = self.AUsek[a]
        if s < 0.0:
            m = self.AMinuly[a]
            if m >= 0:
                return self.bod_useku(m, self.UL[m] + s)
        if s > self.UL[u]:
            d = self.ADalsi[a]
            if d >= 0:
                return self.bod_useku(d, s - self.UL[u])
        return self.bod_useku(u, s)

    # ------------------------------------------------------------ mřížka

    def policko(self, x: float, y: float) -> int:
        """Číslo políčka mřížky, ve kterém místo leží, mimo mapu -1."""
        s = floor((x - self.MrizX) / self.Mriz)
        r = floor((y - self.MrizY) / self.Mriz)
        if s < 0 or r < 0 or s >= self.MrizS or r >= self.MrizR:
            return -1
        return r * self.MrizS + s

    # ------------------------------------------------------------ semafory

    def prepni_semafory(self):
        """Rozsvítí semaforům do půl kilometru od hráče, co mají podle plánu v tuhle chvíli svítit. Dál žádný provoz není."""
        r = -2
        while r < 3:
            s = -2
            while s < 3:
                m = self.policko(self.HracPos.x + float(s) * self.Mriz, self.HracPos.y + float(r) * self.Mriz)
                if m >= 0:
                    k = self.MSemaforOd[m]
                    konec = k + self.MSemaforN[m]
                    while k < konec:
                        self.prepni_skupinu(self.MSemafor[k])
                        k = k + 1
                s = s + 1
            r = r + 1

    def prepni_skupinu(self, g: int):
        cyklus = self.SCyklus[g]
        t = self.Cas - self.SZacatek[g]
        t = t - floor(t / cyklus) * cyklus
        stav = 1
        if t < self.SZelena[g]:
            stav = 3
        elif not self.SChodci[g]:
            if t < self.SZelena[g] + 3.0:
                stav = 4
            elif t > cyklus - 1.0:
                stav = 2
        if stav != self.SStav[g]:
            self.SStav[g] = stav
            self.SZmena = True

    def ma_zelenou(self, g: int) -> bool:
        """Kde semafor není (skupina -1), je volno vždycky."""
        if g < 0:
            return True
        return self.SStav[g] == 3

    def ceka_na_zelenou(self, a: int) -> bool:
        """Stojí auto kvůli červené? I tehdy, když fronta od semaforu sahá až před křižovatku, kde je teď."""
        u = self.AUsek[a]
        if self.USemafor[u] >= 0:
            return not self.ma_zelenou(self.USemafor[u])
        c = self.ADalsi[a]
        if c < 0:
            return False
        if not self.USpojka[u]:
            c = self.Dalsi[self.UDalsiOd[c]]
        p = self.UPosledni[c]
        if p < 0 or self.ma_zelenou(self.USemafor[c]):
            return False
        return self.AV[p] < 40.0

    # ------------------------------------------------------------ řady aut

    def zarad(self, a: int, u: int):
        p = self.UPosledni[u]
        self.AVpredu[a] = p
        self.AVzadu[a] = -1
        if p >= 0:
            self.AVzadu[p] = a
        else:
            self.UPrvni[u] = a
        self.UPosledni[u] = a
        self.AUsek[a] = u

    def vyrad(self, a: int):
        u = self.AUsek[a]
        p = self.AVpredu[a]
        z = self.AVzadu[a]
        if p >= 0:
            self.AVzadu[p] = z
        else:
            self.UPrvni[u] = z
        if z >= 0:
            self.AVpredu[z] = p
        else:
            self.UPosledni[u] = p
        self.AVpredu[a] = -1
        self.AVzadu[a] = -1

    def vrat_povoleni(self, a: int):
        """Auto do křižovatky nakonec nevjede."""
        if self.ASmi[a]:
            c = self.Dalsi[self.UDalsiOd[self.ADalsi[a]]]
            self.UMiri[c] = self.UMiri[c] - 1
            self.ASmi[a] = False

    def odeber(self, a: int):
        """Auto zmizí z ulic."""
        u = self.AUsek[a]
        d = self.ADalsi[a]
        if d >= 0 and self.USpojka[u]:
            self.UMiri[d] = self.UMiri[d] - 1
        self.vrat_povoleni(a)
        self.vyrad(a)
        self.AStav[a] = 0
        self.AMinuly[a] = -1
        self.AV[a] = 0.0

    def vyber_dalsi(self, u: int) -> int:
        n = self.UDalsiN[u]
        if n == 0:
            return -1
        r = nahoda()
        k = self.UDalsiOd[u]
        while n > 1 and r > self.DalsiP[k]:
            k = k + 1
            n = n - 1
        return self.Dalsi[k]

    def pridej(self, a: int, u: int, s: float):
        self.AStav[a] = 1
        self.AS[a] = s
        self.AMinuly[a] = -1
        self.APredtim[a] = -1
        self.ASmi[a] = False
        self.ACeka[a] = 0.0
        self.AStyl[a] = nahoda_mezi(0.82, 1.08)
        self.zarad(a, u)
        self.ADalsi[a] = self.vyber_dalsi(u)
        self.AV[a] = self.BodV[self.UOd[u] + trunc(s / self.UKrok[u])] * 0.7
        self.AZrychleni[a] = 0.0
        self.postav_auto(a)

    def prejdi(self, a: int) -> bool:
        """Auto dojelo na konec úseku a pokračuje na další. Vrátí False, když odjelo z mapy."""
        u = self.AUsek[a]
        d = self.ADalsi[a]
        if d < 0:
            self.odeber(a)
            return False
        self.AS[a] = self.AS[a] - self.UL[u]
        self.vyrad(a)
        self.APredtim[a] = self.UVyjel[u]
        self.UVyjel[u] = a
        self.AMinuly[a] = u
        self.zarad(a, d)
        self.ADalsi[a] = self.vyber_dalsi(d)
        self.ASmi[a] = False
        if not self.USpojka[d]:
            self.UMiri[d] = self.UMiri[d] - 1
        return True

    # ------------------------------------------------------------ jízda

    def zrychleni(self, v: float, v0: float, mezera: float, dv: float) -> float:
        """Jak zrychlit nebo brzdit: chce jet v0, před sebou má mezeru a blíží se k překážce rychlostí dv."""
        chci = 200.0 + max(0.0, v * 1.1 + v * dv / 424.0)
        p = v / max(v0, 60.0)
        q = chci / max(mezera, 15.0)
        return 180.0 * (1.0 - p * p * p * p - q * q)

    def kvuli_autum(self, a: int, v: float, v0: float) -> float:
        """Auto vpředu v řadě, na dalším úseku i to, které zrovna odbočilo jinam."""
        nej = 999.0
        u = self.AUsek[a]
        d = self.ADalsi[a]
        if self.USpojka[u]:                                 # auto před ním odbočilo jinam, ale ještě překáží
            w = self.APredtim[a]
            if w >= 0 and w != a and self.AStav[w] == 1 and self.AMinuly[w] == self.UZdroj[u] and self.AUsek[w] != u:
                if self.AS[w] > self.AS[a] and self.AS[w] - 240.0 < self.URozchod[self.AUsek[w]]:
                    nej = self.zrychleni(v, v0, self.AS[w] - self.AS[a] - 440.0, v - self.AV[w])
        l = self.AVpredu[a]
        if l >= 0:
            return min(nej, self.zrychleni(v, v0, self.AS[l] - self.AS[a] - 440.0, v - self.AV[l]))
        zbyva = self.UL[u] - self.AS[a]
        if d < 0 or zbyva > 7000.0:
            return nej
        l = self.UPosledni[d]
        if l >= 0:
            nej = min(nej, self.zrychleni(v, v0, zbyva + self.AS[l] - 440.0, v - self.AV[l]))
        elif self.USpojka[d]:
            e = self.Dalsi[self.UDalsiOd[d]]
            l = self.UPosledni[e]
            if l >= 0:
                nej = min(nej, self.zrychleni(v, v0, zbyva + self.UL[d] + self.AS[l] - 440.0, v - self.AV[l]))
        w = self.UVyjel[u]
        if w >= 0 and self.AMinuly[w] == u and self.AUsek[w] != d and self.AS[w] - 240.0 < self.URozchod[self.AUsek[w]]:
            nej = min(nej, self.zrychleni(v, v0, zbyva + self.AS[w] - 440.0, v - self.AV[w]))
        return nej

    def kvuli_prechodum(self, a: int, u: int, posun: float, v: float, v0: float) -> float:
        """Pustí lidi na přechodech úseku u, který začíná `posun` cm před středem auta. Když je proud lidí nekonečný, po chvíli ho přeruší."""
        nej = 999.0
        k = self.UPrechodOd[u]
        konec = k + self.UPrechodN[u]
        while k < konec:
            d = posun + self.PrechodS[k]
            if d > -350.0 and d < 6000.0:
                n = self.PrechodC[k]
                zbyva = d - self.PrechodDal[k]               # předek auta je 2,2 m před středem, přechod je široký 3 m
                if zbyva <= 0.0:
                    self.PAuto[n] = self.Cas
                elif self.PChodcu[n] > 0 and zbyva > v * v / 1300.0:
                    nej = min(nej, self.zrychleni(v, v0, zbyva + 120.0, v))
                    if zbyva < 250.0:
                        v_ni = self.USpojka[self.AUsek[a]]   # stojí v křižovatce a zavírá ji ostatním
                        if self.PSemafor[n] < 0:
                            if self.ACeka[a] > 15.0 or (v_ni and self.ACeka[a] > 6.0):
                                self.PDost[n] = self.Cas + 3.0
                        elif v_ni and self.ACeka[a] > 15.0:  # u světel počká na lidi před křižovatkou: proud zastaví červená
                            self.PDost[n] = self.Cas + 3.0
                elif v > 80.0 and zbyva < v * v / 900.0 + 280.0:
                    self.PAuto[n] = self.Cas
            k = k + 1
        return nej

    def pred_prekazkou(self, a: int, i: int, v: float, v0: float) -> float:
        """Projde trasu před autem a zjistí, jestli na ní překážka i stojí."""
        dosah = v * v / 500.0 + v * 0.6 + 500.0
        u = self.AUsek[a]
        s = self.AS[a] + 150.0
        d = -70.0
        x = self.ADalsi[a]
        o = self.PrekB[i]
        mez = self.PrekR[i] + 105.0
        while d < dosah:
            if s > self.UL[u]:
                if x < 0:
                    return 999.0
                s = s - self.UL[u]
                u = x
                x = -1
                if self.UDalsiN[u] > 0:
                    x = self.Dalsi[self.UDalsiOd[u]]
            p = self.bod_useku(u, s)
            if delka2d(p - o) < mez and abs(p.z - o.z) < 300.0:
                vp = soucin(self.PrekVel[i], smer2d(p - self.bod_useku(u, s - 60.0)))
                return self.zrychleni(v, v0, d + 80.0, v - max(vp, 0.0))
            d = d + 100.0
            s = s + 100.0
        return 999.0

    def kvuli_prekazkam(self, a: int, v: float, v0: float) -> float:
        nej = 999.0
        b = self.APos[a]
        i = 0
        while i < self.PrekN:
            if delka2d(self.PrekB[i] - b) < 4000.0:
                nej = min(nej, self.pred_prekazkou(a, i, v, v0))
            i = i + 1
        return nej

    def smim(self, a: int, c: int) -> bool:
        """Smí auto vjet na průjezd c?"""
        u = self.AUsek[a]
        if not self.ma_zelenou(self.USemafor[u]):
            return False
        e = self.Dalsi[self.UDalsiOd[c]]
        p = self.UPosledni[e]
        volno = self.UL[e]
        if p >= 0:
            volno = self.AS[p] - 220.0
            if self.AV[p] > 400.0:
                volno = volno + 600.0
        if volno - 640.0 * self.UMiri[e] < 500.0:
            return False
        cas = (self.UL[u] - self.AS[a] + self.UL[c]) / max(self.AV[a], 380.0) + 0.9
        ceka = self.ACeka[a]
        k = self.UKolizeOd[c]
        konec = k + self.UKolizeN[c]
        while k < konec:
            if self.nekdo_kriz(k, cas, ceka):
                return False
            k = k + 1
        if self.UZonaN[c] > 0 and self.BlizN > 0:
            return not self.pusti_tramvaj(c, self.UL[u] - self.AS[a], self.AV[a])
        return True

    def nekdo_kriz(self, k: int, cas: float, ceka: float) -> bool:
        """Brání v průjezdu někdo na křížící se trase číslo k?"""
        j = self.Kolize[k]
        do = self.KolizeDo[k]
        p = self.UPosledni[j]
        while p >= 0:                                       # auta, která po ní zrovna jedou
            if self.AS[p] - 240.0 < do:
                return True
            p = self.AVpredu[p]
        w = self.UVyjel[j]
        if w >= 0 and self.AMinuly[w] == j and do <= self.UL[j] and self.UL[j] + self.AS[w] - 240.0 < do:
            return True                                     # vyjelo, ale zadkem tam ještě je
        z = self.UZdroj[j]
        p = self.UPrvni[z]
        while p >= 0 and self.ASmi[p]:                      # auta, která už mají povoleno
            if self.ADalsi[p] == j:
                return True
            p = self.AVzadu[p]
        if p < 0 or not self.ma_zelenou(self.USemafor[z]):  # kdo čeká na červené, nikomu cestu nekříží
            return False
        if self.ADalsi[p] != j:
            return False
        trpelivost = 15.0                                   # zdvořilost: kdo stojí na vedlejší moc dlouho, toho pustí
        ochota = 8.0                                        # ale sám kvůli tomu nestojí věčně
        if self.USemafor[z] >= 0:
            trpelivost = 8.0                                # u světel dřív, zelená trvá jen dvanáct vteřin
            ochota = 20.0
        if not self.KolizePrednost[k]:
            return ceka < ochota and self.ACeka[p] > trpelivost and self.ACeka[p] > ceka + 6.0
        if ceka > trpelivost and self.ACeka[p] < ochota and ceka > self.ACeka[p] + 6.0:      # kdo se takhle dočkal, jede hned: druhý ještě nemá povoleno a zastaví
            return False
        if ceka > 6.0 and self.AV[p] < 60.0:                # oba stojí a čekají na sebe: někdo musí začít
            return False
        t = (self.UL[z] - self.AS[p] - 230.0) / max(self.AV[p], 300.0)
        return t < cas + 1.2 - min(ceka * 0.12, 1.8)

    def rozhodni(self, a: int, dt: float):
        """Zrychlit, nebo brzdit? Stačí několikrát za vteřinu."""
        u = self.AUsek[a]
        s = self.AS[a]
        v = self.AV[a]
        d = self.ADalsi[a]
        zbyva = self.UL[u] - s
        v0 = self.BodV[self.UOd[u] + clamp(trunc((s + v * 0.3) / self.UKrok[u]), 0, self.UN[u] - 1)] * self.AStyl[a]
        if d >= 0 and zbyva < 5000.0:
            w = self.BodV[self.UOd[d]] * self.AStyl[a]
            v0 = min(v0, sqrt(w * w + 340.0 * max(zbyva, 0.0)))
        nej = min(self.zrychleni(v, v0, 99999.0, 0.0), (v0 - v) * 2.5)
        nej = min(nej, self.kvuli_autum(a, v, v0))
        nej = min(nej, self.kvuli_prechodum(a, u, -s, v, v0))
        na_prechodu = 999.0
        if d >= 0 and zbyva < 5000.0:
            na_prechodu = self.kvuli_prechodum(a, d, zbyva, v, v0)
            nej = min(nej, na_prechodu)
            if self.USpojka[d] and zbyva + self.UL[d] < 5000.0:
                nej = min(nej, self.kvuli_prechodum(a, self.Dalsi[self.UDalsiOd[d]], zbyva + self.UL[d], v, v0))
            if self.USpojka[u] and not self.ma_zelenou(self.USemafor[d]):   # krátký pruh mezi křižovatkami: světlo na jeho konci je vidět už odsud
                nej = min(nej, self.zrychleni(v, v0, zbyva + self.UL[d] - self.UStop[d] - 30.0, v))
        if self.PrekN > 0:
            nej = min(nej, self.kvuli_prekazkam(a, v, v0))
        if self.UZonaN[u] > 0:
            nej = min(nej, self.kvuli_tramvajim(a, u, -s, v, v0))
        if d >= 0 and zbyva < 5000.0:
            if self.UZonaN[d] > 0:
                nej = min(nej, self.kvuli_tramvajim(a, d, zbyva, v, v0))
        self.ABlinkr[a] = 0
        k = u
        if d >= 0 and self.USpojka[d]:
            if zbyva < 4500.0:
                k = d
            cara = zbyva - 230.0 - self.UStop[u]
            if self.ASmi[a] and not self.ma_zelenou(self.USemafor[u]):
                if cara > v * v / 560.0 + v * 0.15 - 25.0 or (v < 40.0 and cara > -100.0):     # zelená skončila a dá se zastavit ještě před čarou; kdo je moc blízko, dojede na oranžovou
                    self.vrat_povoleni(a)                   # koho těsně za čárou zastavil chodec, ten na červenou už nevyrazí
            stoji = v < 40.0 and na_prechodu < 25.0 and self.ACeka[a] > 3.0       # hned za čárou jdou lidé: ať zatím jedou ti, komu v cestě nejsou
            if self.ASmi[a] and stoji and cara > -30.0:     # předkem za čárou už povolení nevrací a pojede hned, jak lidé přejdou
                self.vrat_povoleni(a)
            if self.ASmi[a] and cara > 0.0:
                pr = self.UVyjel[u]                         # fronta sahá až k čáře: kdo by zastavil předkem těsně za ní, počká před ní
                if pr >= 0 and self.AMinuly[pr] == u and self.AV[pr] < 60.0:
                    if self.AS[pr] > 400.0 and self.AS[pr] < 560.0:
                        nej = min(nej, self.zrychleni(v, v0, cara + 200.0, v))
            if not self.ASmi[a]:
                if not stoji and cara < v * v / 440.0 + v * 0.4 + 500.0:
                    l = self.AVpredu[a]
                    if l < 0 or (self.ASmi[l] and self.ADalsi[l] == d):
                        if self.smim(a, d):
                            self.ASmi[a] = True
                            e = self.Dalsi[self.UDalsiOd[d]]
                            self.UMiri[e] = self.UMiri[e] + 1
                if not self.ASmi[a]:
                    nej = min(nej, self.zrychleni(v, v0, cara + 200.0, v))
        if self.USpojka[k]:
            if self.UUhel[k] > 30.0:
                self.ABlinkr[a] = 1
            if self.UUhel[k] < -30.0:
                self.ABlinkr[a] = -1
        if v < 15.0 and nej < 25.0:
            nej = -900.0            # poslední centimetry nedojíždí krokem, ale zastaví
        if v < 40.0:
            if not self.ceka_na_zelenou(a):
                self.ACeka[a] = self.ACeka[a] + dt
        elif v > 100.0:                                     # kdo se jen pohnul a zase stojí, ten pořád čeká
            self.ACeka[a] = 0.0
        self.AZrychleni[a] = clamp(nej, -900.0, 180.0)

    def pohni(self, a: int, dt: float):
        v = max(self.AV[a] + self.AZrychleni[a] * dt, 0.0)
        self.AV[a] = v
        self.AS[a] = self.AS[a] + v * dt
        while self.AStav[a] == 1 and self.AS[a] >= self.UL[self.AUsek[a]]:
            self.prejdi(a)

    def postav_auto(self, a: int):
        """Kde auto je a kam míří: předkem i zadkem se drží trasy."""
        s = self.AS[a]
        z = self.bod_auta(a, s - 125.0)
        p = self.bod_auta(a, s + 125.0)
        w = p - z
        self.APos[a] = lerp(z, p, 0.5)
        self.ASmer[a] = w
        self.AVolant[a] = clamp(uhel_rozdil(smer_na_uhel(self.bod_auta(a, s + 235.0) - p), smer_na_uhel(w)), -35.0, 35.0)

    # ------------------------------------------------------------ odkud se auta berou

    def lide_pred(self, u: int, s: float) -> bool:
        """Je na úseku kousek před místem s obsazený přechod?"""
        k = self.UPrechodOd[u]
        konec = k + self.UPrechodN[u]
        while k < konec:
            d = self.PrechodS[k] - s
            if d > -600.0 and d < 3500.0 and self.PChodcu[self.PrechodC[k]] > 0:
                return True
            k = k + 1
        return False

    def zkus_pridat_auto(self, a: int, blizko: float, daleko: float) -> bool:
        """Najde pro auto volné místo v ulicích ve správné vzdálenosti od hráče."""
        m = self.policko(self.HracPos.x + nahoda_mezi(-daleko, daleko), self.HracPos.y + nahoda_mezi(-daleko, daleko))
        if m < 0:
            return False
        n = self.MLosyN[m]
        if n == 0 or nahoda() * float(self.MLosyNej) > float(n):      # kde je ulic víc, tam se objevuje i víc aut
            return False
        i = self.MLosyOd[m] + nahoda_cele(n)
        u = self.Losy[i]
        s = nahoda_mezi(self.LosyMin[i], self.LosyMax[i])
        l = self.UPosledni[u]
        if l >= 0 and self.AS[l] - s < 1300.0:
            return False
        if self.UMiri[u] > 0 and s < 2500.0:
            return False
        if self.lide_pred(u, s) or self.tramvaj_tu(u, s):
            return False
        b = self.bod_useku(u, s)
        d = delka2d(b - self.HracPos)
        if d < blizko or d > daleko:
            return False
        if delka2d(b - self.VuzPos) < 2500.0:
            return False
        if self.Snimek > 0 and d < daleko * 0.8 and self.vidi(b):
            return False
        self.pridej(a, u, s)
        return True

    def uklid_auto(self, a: int, daleko: float):
        """Auto, které je daleko nebo dlouho stojí, se přesune jinam, ale jen když ho hráč nevidí."""
        d = delka2d(self.APos[a] - self.HracPos)
        pryc = d > daleko or (self.ACeka[a] > 50.0 and d > 4000.0) or (self.AStav[a] == 2 and d > 9000.0)
        if pryc:
            if d > daleko * 1.4 or not self.vidi(self.APos[a]):
                if self.AStav[a] == 2:                      # nabourané už v žádné řadě není
                    self.AStav[a] = 0
                else:
                    self.odeber(a)

    # ------------------------------------------------------------ nárazy

    def mezera(self, r: Vector, osa: Vector, u: Vector, w: Vector) -> float:
        """Mezera mezi dvěma auty při pohledu podél osy; u a w jsou jejich směry a r spojnice středů."""
        a = 212.0 * abs(u.x * osa.x + u.y * osa.y) + 84.0 * abs(u.x * osa.y - u.y * osa.x)
        b = 212.0 * abs(w.x * osa.x + w.y * osa.y) + 84.0 * abs(w.x * osa.y - w.y * osa.x)
        return abs(r.x * osa.x + r.y * osa.y) - a - b

    def narazil(self, a: int, dt: float) -> bool:
        """Narazí hráčovo auto v příštích třech snímcích do auta a, nebo už se ho dotýká?"""
        r = self.APos[a] - self.VuzPos
        if abs(r.z) > 250.0 or delka2d(r) > 700.0:
            return False
        u = smer2d(self.ASmer[a])
        blizi = soucin(self.VuzVel - u * self.AV[a], smer2d(r))
        w = smer2d(self.VuzSmer)
        mez = max(blizi, 0.0) * dt * 3.0 + 4.0
        if self.mezera(r, u, u, w) > mez or self.mezera(r, w, u, w) > mez:
            return False
        return self.mezera(r, Vector(-u.y, u.x, 0.0), u, w) < mez and self.mezera(r, Vector(-w.y, w.x, 0.0), u, w) < mez

    def srazi_hrace(self, a: int) -> bool:
        """Jede auto do hráče, který jde pěšky?"""
        r = self.HracPos - self.APos[a]
        if self.HracRidi or self.AV[a] < 150.0 or abs(r.z) > 200.0 or delka2d(r) > 300.0:
            return False
        u = smer2d(self.ASmer[a])
        podel = soucin(r, u)
        return podel > 0.0 and podel < 265.0 and abs(r.y * u.x - r.x * u.y) < 105.0

    # ------------------------------------------------------------ jeden snímek

    def napln(self):
        """Na začátku hry jsou ulice plné hned, i tam, kam hráč vidí."""
        i = 0
        while i < 40:
            a = 0
            while a < len(self.AStav):
                if self.AStav[a] == 0:
                    self.zkus_pridat_auto(a, 1500.0, self.Daleko)
                a = a + 1
            a = 0
            while a < len(self.CStav):
                if self.CStav[a] == 0:
                    self.zkus_pridat_chodce(a, 800.0, self.Daleko * 0.7)
                a = a + 1
            i = i + 1

    def krok_auta(self, a: int, dt: float):
        stav = self.AStav[a]
        if stav == 0:
            if nahoda() < dt * 8.0:
                self.zkus_pridat_auto(a, self.Blizko, self.Daleko)
            return
        if nahoda() < dt * 2.0:
            self.uklid_auto(a, self.Daleko * 1.25)
        if self.AStav[a] != 1:
            return
        self.ADt[a] = self.ADt[a] + dt
        if self.ADt[a] > 0.09:
            self.rozhodni(a, self.ADt[a])
            self.ADt[a] = 0.0
        self.pohni(a, dt)
        if self.AStav[a] != 1:
            return
        self.postav_auto(a)
        self.AKolo[a] = self.AKolo[a] + self.AV[a] * dt / 195.0
        if self.AKolo[a] > 100.0:
            self.AKolo[a] = self.AKolo[a] - 100.0
        if self.narazil(a, dt):
            v = self.AV[a]
            self.odeber(a)
            self.AStav[a] = 2
            self.AV[a] = v
        elif self.srazi_hrace(a):
            self.HracOdhod = self.ASmer[a] * (self.AV[a] / 250.0) + Vector(0.0, 0.0, 260.0)
        if self.ACeka[a] > 4.0 and self.Cas - self.ATrpi[a] > 6.0 * self.AStyl[a]:
            if not self.ceka_na_zelenou(a):
                self.zatrub(a)

    def zatrub(self, a: int):
        """Řidič zatroubí, když mu před autem stojí hráč nebo jeho auto."""
        self.ATrpi[a] = self.Cas
        r = self.HracPos - self.APos[a]
        if delka2d(r) < 900.0 and soucin(smer2d(r), smer2d(self.ASmer[a])) > 0.8:
            self.Houka = a

    def krok_jednoho_chodce(self, c: int, dt: float):
        stav = self.CStav[c]
        if stav == 0:
            if nahoda() < dt * 8.0:
                self.zkus_pridat_chodce(c, self.Blizko * 0.8, self.Daleko * 0.7)
            return
        if stav == 4:
            self.CCas[c] = self.CCas[c] + dt
        elif self.srazil(c):
            self.pusti_prechod(c)
            self.CStav[c] = 4
            self.CCas[c] = 0.0
        else:
            self.krok_chodce(c, dt)
        if nahoda() < dt * 2.0:
            self.uklid_chodce(c)

    def krok(self, dt: float):
        """Celý provoz o jeden snímek dál."""
        self.Cas = self.Cas + dt
        if self.Snimek % 3 == 0:
            self.prepni_semafory()
        self.najdi_prekazky()
        self.hledej_prechod_hrace(12)
        self.krok_tramvaji(dt)
        if self.Snimek == 0:
            self.napln()
        self.Snimek = self.Snimek + 1
        i = 0
        while i < len(self.AStav):
            self.AOdklad[i] = self.AOdklad[i] + dt
            if self.AOdklad[i] > 0.03 or delka2d(self.APos[i] - self.HracPos) < 8000.0:
                self.krok_auta(i, self.AOdklad[i])
                self.AOdklad[i] = 0.0
            i = i + 1
        i = 0
        while i < len(self.CStav):
            self.COdklad[i] = self.COdklad[i] + dt
            if self.COdklad[i] > 0.03 or delka2d(self.CPos[i] - self.HracPos) < 2500.0:
                self.krok_jednoho_chodce(i, self.COdklad[i])
                self.COdklad[i] = 0.0
            i = i + 1

    # ------------------------------------------------------------ tramvaje: místa na okruhu

    def po_okruhu(self, k: int, s: float) -> float:
        """Místo na okruhu linky k převedené mezi nulu a jeho délku."""
        if s < 0.0:
            return s + self.KL[k]
        if s >= self.KL[k]:
            return s - self.KL[k]
        return s

    def dal_o(self, k: int, m: float, s: float) -> float:
        """O kolik je místo m na okruhu k před místem s. Záporně, když je za ním: počítá se kratší cesta kolem okruhu."""
        d = m - s
        if d > self.KL[k] * 0.5:
            return d - self.KL[k]
        if d < self.KL[k] * -0.5:
            return d + self.KL[k]
        return d

    def cislo_bodu(self, k: int, s: float) -> int:
        """Poslední bod okruhu před místem s."""
        return self.KOd[k] + clamp(floor(self.po_okruhu(k, s) / self.KKrok[k]), 0, self.KN[k] - 1)

    def bod_koleje(self, k: int, s: float) -> Vector:
        q = self.po_okruhu(k, s) / self.KKrok[k]
        i = clamp(floor(q), 0, self.KN[k] - 1)
        o = self.KOd[k]
        return lerp(self.KBody[o + i], self.KBody[o + (i + 1) % self.KN[k]], q - i)

    def vyska_sberace(self, i: int) -> float:
        """Jak vysoko nad kolejí má tramvaj i sběrač. Drží na prostředním článku, 13,5 m za předkem."""
        k = self.VLinka[i]
        s = self.po_okruhu(k, self.VS[i] - 1350.0)
        q = s / self.KKrok[k]
        n = clamp(floor(q), 0, self.KN[k] - 1)
        o = self.KOd[k]
        return self.KDrat[o + n] + (self.KDrat[o + (n + 1) % self.KN[k]] - self.KDrat[o + n]) * (q - float(n))

    def napis(self, i: int) -> int:
        """Řádek na displeji tramvaje: linka a konečná, ke které zrovna jede."""
        return self.ZastCil[self.KZastOd[self.VLinka[i]] + self.VZast[i]]

    # ------------------------------------------------------------ tramvaje: jízda

    def k_mistu(self, v: float, d: float) -> float:
        """Jak brzdit, aby tramvaj zastavila předkem na místě, které má d cm před sebou."""
        if d < 1.0:
            return -280.0
        smi = sqrt(180.0 * d)
        if v > smi:
            return max(v * v * -0.55 / d, -280.0)
        return (smi - v) * 2.0

    def za_necim(self, v: float, d: float, dv: float) -> float:
        """Jede za něčím, co má d cm před sebou a k čemu se blíží rychlostí dv."""
        q = (200.0 + max(0.0, v * 1.2 + v * dv / 200.0)) / max(d, 15.0)
        return max(110.0 * (1.0 - q * q), -280.0)

    def kvuli_krizeni(self, i: int, k: int, s: float, v: float) -> float:
        """Kde se koleje kříží nebo sbíhají, vjede tramvaj, jen když tam není jiná, která by jí překážela."""
        if self.KBlokN[k] == 0:
            return 999.0
        b = self.KBlokOd[k] + self.VBlok[i]
        d = self.dal_o(k, self.BlokOd[b], s)
        if d < -100.0 or d > v * v / 160.0 + 1500.0:
            return 999.0
        if self.volny_blok(b):
            p = self.kdo_vpredu(i, k, s, d + self.BlokDo[b] + self.VDelka + 300.0)
            if p < 0 or self.VV[p] > 300.0 or self.DoPredku < d:
                self.BDrzi[b] = self.BDrzi[b] + 1
                self.VBlok[i] = (self.VBlok[i] + 1) % self.KBlokN[k]
                return 999.0
        return self.k_mistu(v, d - 100.0)

    def volny_blok(self, b: int) -> bool:
        j = self.BlokParOd[b]
        konec = j + self.BlokParN[b]
        while j < konec:
            if self.BDrzi[self.BlokPar[j]] > 0:
                return False
            j = j + 1
        return True

    def kdo_vpredu(self, i: int, k: int, s: float, dosah: float) -> int:
        """Tramvaj, která jede před tramvají i po stejné koleji, třeba i jiné linky, nebo -1. Do proměnné DoPredku zapíše, jak daleko má zadek."""
        nej = -1
        self.DoPredku = dosah
        j = 0
        while j < len(self.VStav):
            if self.VStav[j] == 1 and j != i:
                if delka2d(self.VPos[j] - self.VPos[i]) < self.DoPredku + self.VDelka + 600.0:
                    d = self.kde_na_trase(k, s, self.KGlob[self.cislo_bodu(self.VLinka[j], self.VS[j] - self.VDelka)], self.DoPredku)
                    if d < self.DoPredku:
                        self.DoPredku = d
                        nej = j
            j = j + 1
        return nej

    def kde_na_trase(self, k: int, s: float, g: float, dosah: float) -> float:
        """Za kolik cm dojede tramvaj z místa s na místo sítě kolejí g; když do dosahu nedojede, vrátí velké číslo."""
        krok = self.KKrok[k]
        o = self.KOd[k]
        n = self.KN[k]
        q = self.po_okruhu(k, s) / krok
        i = floor(q) - 3
        d = (float(i) - q) * krok
        while d < dosah:
            r = g - self.KGlob[o + (i + n) % n]
            if r > -30.0 and r < krok + 30.0:
                return d + r
            i = i + 1
            d = d + krok
        return 999999.0

    def kvuli_svetlum(self, i: int, k: int, s: float, v: float) -> float:
        """Tramvaj má stejná světla jako auta, která jedou vedle ní."""
        if self.KSemN[k] == 0:
            return 999.0
        j = self.KSemOd[k] + self.VSvetlo[i]
        d = self.dal_o(k, self.SvetloS[j], s)
        if d < -20.0 or d > 15000.0 or self.ma_zelenou(self.SvetloG[j]):
            return 999.0
        if d < v * v / 500.0 - 30.0:                        # už by nezastavila: z padesátky to po rozsvícení žluté stihne
            return 999.0
        return self.k_mistu(v, d)

    def kvuli_autum_na_kolejich(self, i: int, k: int, s: float, v: float) -> float:
        """Auta, která jedou po koleji před tramvají, nebo ji zrovna přejíždějí."""
        nej = 999.0
        a = 0
        while a < len(self.AStav):
            if self.AStav[a] == 1:
                if delka2d(self.APos[a] - self.VPos[i]) < 9000.0:
                    u = self.AUsek[a]
                    if self.UZonaN[u] > 0:
                        nej = min(nej, self.auto_v_draze(a, u, self.AS[a], k, s, v))
                    if self.AS[a] < 260.0 and self.AMinuly[a] >= 0:         # zadkem je ještě na minulém úseku
                        u = self.AMinuly[a]
                        nej = min(nej, self.auto_v_draze(a, u, self.AS[a] + self.UL[u], k, s, v))
            a = a + 1
        return nej

    def auto_v_draze(self, a: int, u: int, sa: float, k: int, s: float, v: float) -> float:
        nej = 999.0
        z = self.UZonaOd[u]
        konec = z + self.UZonaN[u]
        while z < konec:
            if self.ZonaLinka[z] == k and sa + 220.0 > self.ZonaOd[z] and sa - 220.0 < self.ZonaDo[z]:
                m = self.ZonaKOd[z]
                dv = v
                if self.ZonaSoubeh[z]:
                    m = m + clamp((sa - 220.0 - self.ZonaOd[z]) / max(self.ZonaDo[z] - self.ZonaOd[z], 1.0), 0.0, 1.0) * self.ZonaKDelka[z]
                    dv = v - self.AV[a]
                d = self.dal_o(k, m, s)
                if d > -500.0 and d < 8000.0:
                    if self.ZonaSoubeh[z] or d < 300.0:
                        nej = min(nej, self.za_necim(v, d - 60.0, dv))
                    else:
                        nej = min(nej, self.k_mistu(v, d - 200.0))
            z = z + 1
        return nej

    def kvuli_lidem_na_kolejich(self, i: int, k: int, s: float, v: float) -> float:
        """Na přechodech mají tramvaje přednost: lidé před ní počkají. Kdo už přechází, toho nechá dojít."""
        nej = 999.0
        n = self.KPrechN[k]
        j = 0
        while j < n:
            m = self.KPrechOd[k] + (self.VPrech[i] + j) % n
            d = self.dal_o(k, self.KPrechS[m], s)
            j = j + 1
            if d > 8000.0 or d < self.VDelka * -1.0 - 400.0:
                j = n
            else:
                p = self.KPrechC[m]
                zbyva = d - 230.0
                if zbyva < 0.0:
                    self.PDost[p] = max(self.PDost[p], self.Cas + 0.5)
                    self.PAuto[p] = self.Cas
                else:
                    if self.PChodcu[p] > 0 and zbyva > v * v / 520.0 - 20.0:
                        nej = min(nej, self.k_mistu(v, zbyva))
                        if zbyva < 1500.0 and self.VCeka[i] > 4.0:
                            self.PDost[p] = max(self.PDost[p], self.Cas + 3.0)
                    if v > 50.0 and zbyva < v * 4.5 + 200.0:
                        self.PDost[p] = max(self.PDost[p], self.Cas + 0.8)
        return nej

    def pred_vozem(self, i: int, k: int, s: float, v: float) -> float:
        """Hráč, jeho auto, vraky a sražení lidé, když stojí na koleji."""
        nej = 999.0
        dosah = v * v / 400.0 + 1500.0
        i2 = 0
        while i2 < self.PrekN:
            o = self.PrekB[i2]
            if delka2d(o - self.VPos[i]) < dosah + 300.0:
                mez = self.PrekR[i2] + 132.0
                d = 0.0
                while d < dosah:
                    b = self.bod_koleje(k, s + d)
                    if delka2d(b - o) < mez and abs(b.z - o.z) < 300.0:
                        vp = soucin(self.PrekVel[i2], smer2d(self.bod_koleje(k, s + d + 100.0) - b))
                        nej = min(nej, self.za_necim(v, d - 40.0, v - max(vp, 0.0)))
                        d = dosah
                    d = d + 120.0
            i2 = i2 + 1
        return nej

    def rozhodni_vuz(self, i: int, dt: float):
        """Zrychlit, nebo brzdit? Daleko od hráče řeší jen zastávky, křížení kolejí a tramvaj před sebou."""
        k = self.VLinka[i]
        s = self.VS[i]
        v = self.VV[i]
        nej = (self.KRychl[self.cislo_bodu(k, s + v * 0.2)] - v) * 2.0
        nej = min(nej, self.k_mistu(v, self.dal_o(k, self.ZastS[self.KZastOd[k] + self.VZast[i]], s)))
        nej = min(nej, self.kvuli_krizeni(i, k, s, v))
        if self.kdo_vpredu(i, k, s, v * v / 150.0 + 2500.0) >= 0:
            dv = v
            p = self.kdo_vpredu(i, k, s, self.DoPredku + 10.0)
            if p >= 0:
                dv = v - self.VV[p]
            nej = min(nej, self.za_necim(v, self.DoPredku - 150.0, dv))
        if delka2d(self.VPos[i] - self.HracPos) < 50000.0:  # o kus dál než auta a lidi, aby před červenou stihla zabrzdit
            nej = min(nej, self.kvuli_svetlum(i, k, s, v))
        if self.VBlizko[i]:
            prekazi = min(self.kvuli_autum_na_kolejich(i, k, s, v), self.kvuli_lidem_na_kolejich(i, k, s, v))
            if self.PrekN > 0:
                p2 = self.pred_vozem(i, k, s, v)
                if p2 < -40.0 or (p2 < 20.0 and self.VCeka[i] > 1.5):
                    if self.Cas - self.VZvonil[i] > 3.5 and delka2d(self.VPos[i] - self.HracPos) < 6000.0:
                        self.VZvonil[i] = self.Cas
                        self.Zvoni = i
                prekazi = min(prekazi, p2)
            nej = min(nej, prekazi)
        if v < 15.0 and nej < 20.0:
            nej = -280.0                                    # poslední centimetry nedojíždí krokem, ale zastaví
        if v < 40.0 and nej < 20.0:
            self.VCeka[i] = self.VCeka[i] + dt
        elif v > 100.0:
            self.VCeka[i] = 0.0
        self.VZrychl[i] = clamp(nej, -280.0, 110.0)

    def posun_ukazatele(self, i: int, k: int):
        """Která světla, přechod a křížení má tramvaj teď před sebou. Křížení, které opustila i zadkem, uvolní ostatním."""
        s = self.VS[i]
        if self.KSemN[k] > 0:
            if self.dal_o(k, self.SvetloS[self.KSemOd[k] + self.VSvetlo[i]], s) < -20.0:
                self.VSvetlo[i] = (self.VSvetlo[i] + 1) % self.KSemN[k]
        if self.KPrechN[k] > 0:
            if self.dal_o(k, self.KPrechS[self.KPrechOd[k] + self.VPrech[i]], s) < self.VDelka * -1.0 - 200.0:
                self.VPrech[i] = (self.VPrech[i] + 1) % self.KPrechN[k]
        if self.VBlokZa[i] != self.VBlok[i]:
            b = self.KBlokOd[k] + self.VBlokZa[i]
            if self.dal_o(k, self.po_okruhu(k, self.BlokOd[b] + self.BlokDo[b]), s) < self.VDelka * -1.0 - 100.0:
                self.BDrzi[b] = self.BDrzi[b] - 1
                self.VBlokZa[i] = (self.VBlokZa[i] + 1) % self.KBlokN[k]

    def stuj(self, i: int, k: int, dt: float):
        """Tramvaj v zastávce: otevře dveře, počká a zavře je. Na konečné počká i na to, aby tramvaje nejezdily hned za sebou."""
        z = self.KZastOd[k] + self.VZast[i]
        zbyva = self.VStoji[i] - dt
        cil = 0.0
        if zbyva > 2.5:
            cil = 1.0
        self.VDvere[i] = self.VDvere[i] + clamp(cil - self.VDvere[i], dt * -0.6, dt * 0.6)
        if zbyva < 4.0 and self.ZastKonec[z] and self.VCeka[i] < 90.0:
            if self.mezera_vpredu(i) < 0.7 * self.KL[k] / float(max(self.vozu_na_trati(k), 1)):
                self.VCeka[i] = self.VCeka[i] + dt
                zbyva = 4.0
        if zbyva <= 0.0:
            self.VDvere[i] = 0.0
            self.VCeka[i] = 0.0
            self.VZast[i] = (self.VZast[i] + 1) % self.KZastN[k]
            zbyva = 0.0
        self.VStoji[i] = zbyva

    def krok_vozu(self, i: int, dt: float):
        k = self.VLinka[i]
        if self.VStoji[i] > 0.0:
            self.stuj(i, k, dt)
            if self.VBlizko[i]:                             # stojí třeba zadkem na přechodu
                self.kvuli_lidem_na_kolejich(i, k, self.VS[i], 0.0)
            return
        self.VDt[i] = self.VDt[i] + dt
        if self.VDt[i] > 0.09:
            self.rozhodni_vuz(i, self.VDt[i])
            self.VDt[i] = 0.0
        v = max(self.VV[i] + self.VZrychl[i] * dt, 0.0)
        self.VV[i] = v
        self.VS[i] = self.po_okruhu(k, self.VS[i] + v * dt)
        z = self.KZastOd[k] + self.VZast[i]
        if v < 20.0:
            if self.dal_o(k, self.ZastS[z], self.VS[i]) < 40.0 and self.dal_o(k, self.ZastS[z], self.VS[i]) > -600.0:
                self.VV[i] = 0.0
                self.VZrychl[i] = 0.0
                self.VCeka[i] = 0.0
                self.VStoji[i] = self.ZastStoji[z] * nahoda_mezi(0.8, 1.25)
        self.posun_ukazatele(i, k)
        self.VPos[i] = self.bod_koleje(k, self.VS[i])

    # ------------------------------------------------------------ tramvaje: kolik jich jezdí a kde začínají

    def vozu_na_trati(self, k: int) -> int:
        n = 0
        i = self.KVozuOd[k]
        while i < self.KVozuOd[k] + self.KVozuN[k]:
            n = n + self.VStav[i]
            i = i + 1
        return n

    def ma_byt_vozu(self, k: int) -> int:
        """Kolik tramvají linka potřebuje, aby jezdily po tolika minutách jako ve skutečném jízdním řádu."""
        spoju = self.KSpoju[k * 24 + clamp(self.Hodina, 0, 23)]
        return min(self.KVozuN[k], floor(self.KDoba[k] * spoju / 3600.0 + 0.999))

    def mezera_vpredu(self, i: int) -> float:
        """Jak daleko je po okruhu k předchozí tramvaji stejné linky."""
        k = self.VLinka[i]
        nej = self.KL[k]
        j = self.KVozuOd[k]
        while j < self.KVozuOd[k] + self.KVozuN[k]:
            if j != i and self.VStav[j] == 1:
                nej = min(nej, self.po_okruhu(k, self.VS[j] - self.VS[i]))
            j = j + 1
        return nej

    def postav_vuz(self, i: int, k: int, s: float) -> bool:
        """Postaví tramvaj na okruh, když tam má místo a nestála by v křížení, kterým projíždí jiná."""
        self.VLinka[i] = k
        self.VS[i] = s
        self.VPos[i] = self.bod_koleje(k, s)
        if self.kdo_vpredu(i, k, self.po_okruhu(k, s - self.VDelka), self.VDelka + 1500.0) >= 0:
            return False
        j = 0
        while j < len(self.VStav):                          # jiná, která na jejím místě stojí aspoň předkem nebo je těsně za ní
            if self.VStav[j] == 1 and j != i:
                if delka2d(self.VPos[j] - self.VPos[i]) < 9000.0:
                    if self.kde_na_trase(self.VLinka[j], self.VS[j] - self.VDelka, self.KGlob[self.cislo_bodu(k, s - self.VDelka)], self.VDelka + 3000.0) < 99999.0:
                        return False
            j = j + 1
        self.VZast[i] = 0
        self.VSvetlo[i] = 0
        self.VPrech[i] = 0
        self.VBlok[i] = 0
        nej = 1.0e9
        j = 0
        while j < self.KZastN[k]:
            d = self.po_okruhu(k, self.ZastS[self.KZastOd[k] + j] - s)
            if d < nej:
                nej = d
                self.VZast[i] = j
            j = j + 1
        nej = 1.0e9
        j = 0
        while j < self.KSemN[k]:
            d = self.po_okruhu(k, self.SvetloS[self.KSemOd[k] + j] - s)
            if d < nej:
                nej = d
                self.VSvetlo[i] = j
            j = j + 1
        nej = 1.0e9
        j = 0
        while j < self.KPrechN[k]:
            d = self.po_okruhu(k, self.KPrechS[self.KPrechOd[k] + j] - self.po_okruhu(k, s - self.VDelka - 200.0))
            if d < nej:
                nej = d
                self.VPrech[i] = j
            j = j + 1
        nej = 1.0e9
        j = 0
        while j < self.KBlokN[k]:
            d = self.po_okruhu(k, self.BlokOd[self.KBlokOd[k] + j] - s)
            if d < nej:
                nej = d
                self.VBlok[i] = j
            j = j + 1
        self.VBlokZa[i] = self.VBlok[i]
        j = 0
        while j < self.KBlokN[k] - 1:                       # křížení, ve kterých by stála
            b = (self.VBlokZa[i] + self.KBlokN[k] - 1) % self.KBlokN[k]
            c = self.KBlokOd[k] + b
            if self.dal_o(k, self.po_okruhu(k, self.BlokOd[c] + self.BlokDo[c]), s) > self.VDelka * -1.0 - 100.0 and self.dal_o(k, self.BlokOd[c], s) <= 0.0:
                if not self.volny_blok(c):
                    self.uvolni_bloky(i, k)
                    return False
                self.BDrzi[c] = self.BDrzi[c] + 1
                self.VBlokZa[i] = b
                j = j + 1
            else:
                j = self.KBlokN[k]
        self.VStav[i] = 1
        self.VV[i] = 0.0
        self.VZrychl[i] = 0.0
        self.VStoji[i] = 0.0
        self.VDvere[i] = 0.0
        self.VCeka[i] = 0.0
        return True

    def uvolni_bloky(self, i: int, k: int):
        while self.VBlokZa[i] != self.VBlok[i]:
            c = self.KBlokOd[k] + self.VBlokZa[i]
            self.BDrzi[c] = self.BDrzi[c] - 1
            self.VBlokZa[i] = (self.VBlokZa[i] + 1) % self.KBlokN[k]

    def napln_koleje(self):
        """Na začátku hry jsou tramvaje rozestavěné po celém okruhu tak, aby jezdily po stejných časech."""
        k = 0
        while k < len(self.KOd):
            chci = self.ma_byt_vozu(k)
            posun = nahoda()
            i = 0
            while i < chci:
                t = (float(i) + posun) / float(chci) * 60.0
                m = clamp(floor(t), 0, 59)
                s = self.KMista[k * 61 + m] + (self.KMista[k * 61 + m + 1] - self.KMista[k * 61 + m]) * (t - float(m))
                pokus = 0
                while pokus < 12:
                    if self.postav_vuz(self.KVozuOd[k] + i, k, self.po_okruhu(k, s + float(pokus) * 2500.0)):
                        self.VV[self.KVozuOd[k] + i] = 0.0
                        pokus = 99
                    pokus = pokus + 1
                i = i + 1
            k = k + 1

    def srovnej_pocet(self, k: int):
        """Když se s hodinou změní jízdní řád, přidá tramvaj do největší mezery, nebo ubere tu, která jede hned za jinou. Vždycky jen tam, kam hráč nevidí."""
        mam = self.vozu_na_trati(k)
        chci = self.ma_byt_vozu(k)
        if mam == chci:
            return
        volna = -1
        nej = -1
        kolik = 0.0
        i = self.KVozuOd[k]
        while i < self.KVozuOd[k] + self.KVozuN[k]:
            if self.VStav[i] == 0:
                volna = i
            else:
                m = self.mezera_vpredu(i)
                if mam > chci:
                    if (nej < 0 or m < kolik) and delka2d(self.VPos[i] - self.HracPos) > self.VidetVuz:
                        nej = i
                        kolik = m
                elif m > kolik and delka2d(self.bod_koleje(k, self.VS[i] + m * 0.5) - self.HracPos) > self.VidetVuz:
                    nej = i
                    kolik = m
            i = i + 1
        if mam > chci:
            if nej >= 0:
                self.uvolni_bloky(nej, k)
                self.VStav[nej] = 0
        elif volna >= 0:
            s = nahoda() * self.KL[k]
            if nej >= 0:
                s = self.po_okruhu(k, self.VS[nej] + kolik * 0.5)
            if delka2d(self.bod_koleje(k, s) - self.HracPos) > self.VidetVuz:
                self.postav_vuz(volna, k, s)

    def krok_tramvaji(self, dt: float):
        """Všechny tramvaje o jeden snímek dál. Ty daleko od hráče se pohnou jednou za osm snímků."""
        if len(self.KOd) == 0:
            return
        if self.Snimek == 0:
            self.napln_koleje()
        self.BlizN = 0
        i = 0
        while i < len(self.VStav):
            if self.VStav[i] == 1:
                self.VOdklad[i] = self.VOdklad[i] + dt
                d = delka2d(self.VPos[i] - self.HracPos)
                self.VBlizko[i] = d < 42000.0
                if self.VBlizko[i]:
                    self.Bliz[self.BlizN] = i
                    self.BlizN = self.BlizN + 1
                if d < self.VidetVuz or (self.Snimek + i) % 8 == 0:
                    self.krok_vozu(i, self.VOdklad[i])
                    self.VOdklad[i] = 0.0
                    if self.VBlizko[i]:
                        self.vuz_do_hrace(i)
            i = i + 1
        if self.Snimek % 90 == 7:
            self.srovnej_pocet(trunc(float(self.Snimek) / 90.0) % len(self.KOd))

    def vuz_do_hrace(self, i: int):
        """Tramvaj hráče, který jde pěšky, odhodí."""
        r = self.HracPos - self.VPos[i]
        if self.HracRidi or self.VV[i] < 150.0 or abs(r.z) > 250.0 or delka2d(r) > 300.0:
            return
        u = smer2d(self.VPos[i] - self.bod_koleje(self.VLinka[i], self.VS[i] - 200.0))
        podel = soucin(r, u)
        if podel > -200.0 and podel < 90.0 and abs(r.y * u.x - r.x * u.y) < 145.0:
            self.HracOdhod = u * (self.VV[i] * 1.1) + Vector(0.0, 0.0, 260.0)

    # ------------------------------------------------------------ auta a tramvaje

    def prijede(self, w: int, k: int, z: int, do: float, od: float, v: float) -> bool:
        """Přijede tramvaj w na místo z, dřív než ho auto stihne opustit? `do`, `od`: kde místo končí a začíná před autem."""
        pred = self.dal_o(k, self.ZonaKOd[z], self.VS[w])
        if pred < self.ZonaKDelka[z] * -1.0 - self.VDelka - 60.0:
            return False
        if pred <= 0.0:
            return True
        if pred > 16000.0 or self.VCeka[w] > 2.0:           # stojí a na něco čeká
            return False
        cas = pred / max(self.VV[w], 450.0)
        if self.VStoji[w] > 0.0:
            cas = cas + self.VStoji[w]
        if cas > (min(do, od + 900.0) + 220.0) / max(v, 420.0) + 2.6:
            return False
        if self.KSemN[k] > 0:                               # zastaví ji červená
            j = self.KSemOd[k] + self.VSvetlo[w]
            d = self.dal_o(k, self.SvetloS[j], self.VS[w])
            if d >= 0.0 and d < pred:
                return self.ma_zelenou(self.SvetloG[j])
        return True

    def pusti_tramvaj(self, c: int, posun: float, v: float) -> bool:
        """Musí auto, které chce na průjezd c, počkat na tramvaj? Průjezd začíná `posun` cm před středem auta."""
        z = self.UZonaOd[c]
        konec = z + self.UZonaN[c]
        while z < konec:
            if self.ZonaStop[z] > -500.0:
                i = 0
                while i < self.BlizN:
                    if self.VLinka[self.Bliz[i]] == self.ZonaLinka[z]:
                        if self.prijede(self.Bliz[i], self.ZonaLinka[z], z, posun + self.ZonaDo[z], posun + self.ZonaOd[z], v):
                            return True
                    i = i + 1
            z = z + 1
        return False

    def kvuli_tramvajim(self, a: int, u: int, posun: float, v: float, v0: float) -> float:
        """Auto před kolejemi pouští tramvaj, na koleji jede za ní. Úsek u začíná `posun` cm před středem auta."""
        nej = 999.0
        z = self.UZonaOd[u]
        konec = z + self.UZonaN[u]
        while z < konec:
            od = posun + self.ZonaOd[z]
            do = posun + self.ZonaDo[z]
            if do > -220.0 and od < 5000.0:
                k = self.ZonaLinka[z]
                cara = posun + self.ZonaStop[z] - 260.0      # tolik zbývá k místu, kde má před kolejemi zastavit
                stihne = self.ZonaStop[z] > -500.0 and cara > v * v / 1100.0 - 40.0
                i = 0
                while i < self.BlizN:
                    w = self.Bliz[i]
                    if self.VLinka[w] == k:
                        za = False
                        if self.ZonaSoubeh[z]:
                            pred = self.dal_o(k, self.ZonaKOd[z], self.VS[w])
                            pomer = (do - od) / max(self.ZonaKDelka[z], 1.0)
                            zadek = od - (pred + self.VDelka) * pomer
                            if pred < 0.0 and pred + self.VDelka < 0.0 and pred > self.ZonaKDelka[z] * -1.0 - self.VDelka and zadek > 0.0:
                                za = True                   # celá už je na společné koleji a auto jede za ní
                                nej = min(nej, self.zrychleni(v, v0, zadek - 220.0, v - self.VV[w]))
                        if stihne and not za:
                            if self.prijede(w, k, z, do, od, v):
                                nej = min(nej, self.zrychleni(v, v0, cara + 200.0, v))
                    i = i + 1
                if stihne and not self.ZonaSoubeh[z]:
                    if self.plno_za(a, u, posun, od, do):
                        nej = min(nej, self.zrychleni(v, v0, cara + 200.0, v))
            z = z + 1
        return nej

    def plno_za(self, a: int, u: int, posun: float, od: float, do: float) -> bool:
        """Stojí hned za kolejemi auto, takže by tohle zůstalo stát na nich?"""
        p = self.UPosledni[u]
        o = posun
        if u == self.AUsek[a]:
            p = self.AVpredu[a]
        if p < 0 and self.UDalsiN[u] > 0:
            o = posun + self.UL[u]
            p = self.UPosledni[self.Dalsi[self.UDalsiOd[u]]]
        if p < 0 or p == a:
            return False
        return self.AV[p] < 150.0 and o + self.AS[p] > od and o + self.AS[p] - 220.0 < do + 470.0

    def tramvaj_tu(self, u: int, s: float) -> bool:
        """Stálo by nové auto na místě s úseku u v cestě tramvaji?"""
        z = self.UZonaOd[u]
        konec = z + self.UZonaN[u]
        while z < konec:
            if s > self.ZonaOd[z] - 700.0 and s < self.ZonaDo[z] + 500.0:
                i = 0
                while i < self.BlizN:
                    if self.VLinka[self.Bliz[i]] == self.ZonaLinka[z]:
                        d = self.dal_o(self.ZonaLinka[z], self.ZonaKOd[z], self.VS[self.Bliz[i]])
                        if d < 5000.0 and d > self.ZonaKDelka[z] * -1.0 - self.VDelka - 1500.0:
                            return True
                    i = i + 1
            z = z + 1
        return False

    # ------------------------------------------------------------ chodci

    def index_trasy(self, t: int, i: int) -> int:
        """Číslo bodu na okruhu; za koncem se jde znovu od začátku."""
        n = self.TN[t]
        k = i % n
        if k < 0:
            k = k + n
        return self.TOd[t] + k

    def bod_trasy(self, t: int, s: float) -> Vector:
        i = floor(s)
        return lerp(self.TBody[self.index_trasy(t, i)], self.TBody[self.index_trasy(t, i + 1)], s - i)

    def misto_chodce(self, c: int):
        """Spočítá, kde chodec je a kam se dívá: jde po své pravé straně chodníku."""
        t = self.CTrasa[c]
        s = self.CS[c]
        b = self.bod_trasy(t, s)
        v = smer2d(self.bod_trasy(t, s + 0.7) - self.bod_trasy(t, s - 0.7)) * float(self.CSmer[c])
        i = floor(s)
        a = self.TStranou[self.index_trasy(t, i)]
        o = self.COdstup[c] * (a + (self.TStranou[self.index_trasy(t, i + 1)] - a) * (s - i))
        self.CPos[c] = Vector(b.x - v.y * o, b.y + v.x * o, b.z) + self.CUhyb[c]
        if self.CV[c] > 15.0:
            self.CUhel[c] = smer_na_uhel(v)

    def pusti_prechod(self, c: int):
        p = self.CPrechod[c]
        if p >= 0:
            self.PChodcu[p] = self.PChodcu[p] - 1
            self.CPrechod[c] = -1

    def odeber_chodce(self, c: int):
        self.pusti_prechod(c)
        self.CStav[c] = 0

    def uklid_chodce(self, c: int):
        d = delka2d(self.CPos[c] - self.HracPos)
        if d > self.Daleko * 0.85 or (self.CStav[c] == 4 and self.CCas[c] > 25.0 and d > 3000.0):
            if d > self.Daleko * 1.2 or not self.vidi(self.CPos[c]):
                self.odeber_chodce(c)

    def hrac_se_riti(self, p: int) -> bool:
        """Blíží se k přechodu hráč autem tak, že už nezastaví?"""
        if not self.HracRidi:
            return False
        stred = lerp(self.POd[p], self.PDo[p], 0.5)
        r = stred - self.VuzPos
        v = delka2d(self.VuzVel)
        d = delka2d(r)
        if v < 100.0:
            return d < 420.0
        return d < v * 1.6 + 500.0 and soucin(r, self.VuzVel) > 0.6 * d * v

    def krok_chodce(self, c: int, dt: float):
        t = self.CTrasa[c]
        self.CCas[c] = self.CCas[c] + dt
        smer = self.CSmer[c]
        cil = self.CRychlost[c]
        tady = self.TPrechod[self.index_trasy(t, floor(self.CS[c] + 0.5))]
        vpredu = self.TPrechod[self.index_trasy(t, floor(self.CS[c] + 0.5 + 1.3 * smer))]
        drzi = self.CPrechod[c]
        ceka = self.TPrechod[self.index_trasy(t, floor(self.CS[c] + 0.5 + (1.3 + float(c % 4) * 0.5) * smer))]
        cervena = False
        if ceka >= 0:                                        # kdo už po přechodu jde, ten ho dojde
            if drzi != ceka or self.CStav[c] == 2:
                cervena = self.PDost[ceka] > self.Cas or not self.ma_zelenou(self.PSemafor[ceka])
                if cervena and drzi >= 0:
                    if drzi != ceka and self.PSemafor[ceka] >= 0:
                        if self.PSemafor[drzi] == self.PSemafor[ceka]:      # druhá půlka přechodu se stejnými světly: uprostřed se nečeká
                            cervena = False
        if cervena:                                          # na zelenou čeká kousek od vozovky, každý jinde, a řidiči kvůli němu nestojí
            if tady != drzi:
                self.pusti_prechod(c)
            self.CStav[c] = 1
            self.CCas[c] = 0.0
        elif vpredu >= 0 and drzi != vpredu:                 # přichází k vozovce: řidiči ho od teď vidí
            self.CStav[c] = 2
            if drzi >= 0:
                if self.PSemafor[vpredu] >= 0 and self.PSemafor[drzi] == self.PSemafor[vpredu]:
                    self.CStav[c] = 1
            self.pusti_prechod(c)
            self.CPrechod[c] = vpredu
            self.PChodcu[vpredu] = self.PChodcu[vpredu] + 1
            drzi = vpredu
            self.CCas[c] = 0.0
        if cervena:
            cil = 0.0
        elif self.CStav[c] == 2:
            cil = 0.0
            if self.CCas[c] > 0.7 and self.Cas - self.PAuto[drzi] > 0.6:
                if not self.hrac_se_riti(drzi):
                    self.CStav[c] = 1
        elif self.CStav[c] == 3:                             # zastavil se jen tak
            cil = 0.0
            if self.CCas[c] > 0.0:
                self.CStav[c] = 1
        elif drzi >= 0 and tady != drzi and vpredu != drzi:
            self.pusti_prechod(c)
        elif drzi < 0 and nahoda() < dt * 0.006:
            self.CStav[c] = 3
            self.CCas[c] = -nahoda_mezi(3.0, 14.0)
        if not self.HracRidi and drzi < 0:                   # hráč mu stojí v cestě
            r = self.HracPos - self.CPos[c]
            if delka(r) < 150.0:
                v = smer2d(self.bod_trasy(t, self.CS[c] + smer) - self.bod_trasy(t, self.CS[c]))
                if soucin(v, smer2d(r)) > 0.6:
                    cil = 0.0
                    if self.CStav[c] == 1 and self.CV[c] < 10.0 and self.CCas[c] > 2.5:
                        self.CSmer[c] = -smer
                        self.CCas[c] = 0.0
        self.CV[c] = self.CV[c] + clamp(cil - self.CV[c], -500.0 * dt, 250.0 * dt)
        self.CS[c] = self.CS[c] + smer * self.CV[c] * dt / 100.0
        self.uhni_autu(c, dt)
        self.misto_chodce(c)
        self.CNatoceni[c] = self.CNatoceni[c] + clamp(uhel_rozdil(self.CUhel[c], self.CNatoceni[c]), -260.0 * dt, 260.0 * dt)

    def uhni_autu(self, c: int, dt: float):
        """Před hráčovým autem chodec uskočí stranou a potom se vrátí."""
        v = delka2d(self.VuzVel)
        r = self.CPos[c] - self.VuzPos
        if self.HracRidi and v > 250.0 and delka(r) < 3000.0:
            w = smer2d(self.VuzVel)
            podel = soucin(r, w)
            stranou = r.y * w.x - r.x * w.y
            if podel > 0.0 and podel < v * 1.1 + 250.0 and abs(stranou) < 190.0:
                k = 420.0 * dt
                if stranou < 0.0:
                    k = -k
                self.CUhyb[c] = self.CUhyb[c] + Vector(-w.y * k, w.x * k, 0.0)
                return
        self.CUhyb[c] = self.CUhyb[c] * max(1.0 - dt * 0.8, 0.0)

    def srazil(self, c: int) -> bool:
        """Narazilo hráčovo auto do chodce?"""
        v = delka2d(self.VuzVel)
        r = self.CPos[c] - self.VuzPos
        if v < 280.0 or abs(r.z) > 250.0:
            return False
        podel = soucin(r, self.VuzSmer)
        stranou = r.y * self.VuzSmer.x - r.x * self.VuzSmer.y
        return abs(podel) < 250.0 and abs(stranou) < 112.0

    def zkus_pridat_chodce(self, c: int, blizko: float, daleko: float) -> bool:
        m = self.policko(self.HracPos.x + nahoda_mezi(-daleko, daleko), self.HracPos.y + nahoda_mezi(-daleko, daleko))
        if m < 0:
            return False
        n = self.MLideN[m]
        if n == 0 or nahoda() * float(self.MLideNej) > float(n):
            return False
        i = self.MLideOd[m] + nahoda_cele(n)
        o = self.Mista[i]
        t = self.MistaT[i]
        i = o - self.TOd[t]
        d = delka2d(self.TBody[o] - self.HracPos)
        if d < blizko or d > daleko:
            return False
        if self.Snimek > 0 and d < daleko * 0.85 and self.vidi(self.TBody[o]):
            return False
        self.CStav[c] = 1
        self.CTrasa[c] = t
        self.CS[c] = float(i)
        self.CSmer[c] = 1
        if nahoda() < 0.5:
            self.CSmer[c] = -1
        self.CRychlost[c] = nahoda_mezi(112.0, 162.0)
        self.CV[c] = self.CRychlost[c]
        self.COdstup[c] = nahoda_mezi(0.2, 1.0)
        self.CCas[c] = 0.0
        self.CPrechod[c] = -1
        self.CUhyb[c] = Vector(0.0, 0.0, 0.0)
        self.misto_chodce(c)
        self.CNatoceni[c] = self.CUhel[c]
        return True

    # ------------------------------------------------------------ hráč

    def prekazka(self, b: Vector, r: float, v: Vector):
        if self.PrekN < len(self.PrekR):
            self.PrekB[self.PrekN] = b
            self.PrekR[self.PrekN] = r
            self.PrekVel[self.PrekN] = v
            self.PrekN = self.PrekN + 1

    def najdi_prekazky(self):
        """Na co musí řidiči brzdit: hráč, jeho auto, nabouraná auta a sražení lidé."""
        self.PrekN = 0
        if not self.HracRidi:
            self.prekazka(self.HracPos, 40.0, self.HracVel)
        self.prekazka(self.VuzPos + self.VuzSmer * 125.0, 95.0, self.VuzVel)
        self.prekazka(self.VuzPos - self.VuzSmer * 125.0, 95.0, self.VuzVel)
        a = 0
        while a < len(self.AStav):
            if self.AStav[a] == 2:
                self.prekazka(self.APos[a], 190.0, Vector(0.0, 0.0, 0.0))
            a = a + 1
        a = 0
        while a < len(self.CStav):
            if self.CStav[a] == 4:
                self.prekazka(self.CPos[a], 80.0, Vector(0.0, 0.0, 0.0))
            a = a + 1

    def hledej_prechod_hrace(self, kolik: int):
        """Když pěší hráč vkročí na přechod, auta mu zastaví jako každému jinému. Za snímek projde jen pár přechodů kolem."""
        p = self.HracPrechod
        if p >= 0:
            if self.HracRidi or not self.na_prechodu(p):
                self.PChodcu[p] = self.PChodcu[p] - 1
                self.HracPrechod = -1
            return
        if self.HracRidi:
            return
        m = self.policko(self.HracPos.x, self.HracPos.y)
        if m < 0:
            return
        n = self.MPrechodN[m]
        zbyva = kolik
        while zbyva > 0 and n > 0:
            zbyva = zbyva - 1
            self.HledaPrechod = (self.HledaPrechod + 1) % n
            p = self.MPrechod[self.MPrechodOd[m] + self.HledaPrechod]
            if self.na_prechodu(p):
                self.HracPrechod = p
                self.PChodcu[p] = self.PChodcu[p] + 1
                zbyva = 0

    def na_prechodu(self, p: int) -> bool:
        a = self.POd[p]
        r = self.HracPos - a
        w = self.PDo[p] - a
        l = delka2d(w)
        v = smer2d(w)
        podel = r.x * v.x + r.y * v.y
        return podel > -60.0 and podel < l + 60.0 and abs(r.y * v.x - r.x * v.y) < 190.0 and abs(r.z) < 300.0
