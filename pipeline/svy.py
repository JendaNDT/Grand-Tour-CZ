"""Kontrola švů: na společné hranici musí mít sousední čtverce stejně vysokou zem i stejný povrch.

Povrchy se porovnávají ještě kousek za hranicí: každý čtverec si spočítal i první metr u souseda. Když tam oba vidí něco jiného, je na hranici
rovně useknutý chodník nebo parkoviště, i když se na samotné čáře shodnou. Skutečný obrubník, který vede podél hranice, vidí oba stejně.
"""
import numpy as np
import shapely

from . import nastaveni as N, skladani

KROK = 0.25                  # po kolika metrech se hranice měří
PUL = N.CTVEREC_M / 2
VEDLE = 0.3                  # tak daleko za hranicí se porovnává, co tam vidí jeden a co druhý


def _hranice(a, b):
    """Body na společné hraně čtverců a a b (klíče), v metrech celé mapy."""
    t = np.arange(-PUL + KROK / 2, PUL, KROK)
    (s0, r0), (s1, r1) = a, b
    x, y = (s0 + s1) / 2 * N.CTVEREC_M, -(r0 + r1) / 2 * N.CTVEREC_M
    return np.column_stack([np.full(len(t), x), y + t]) if r0 == r1 else np.column_stack([x + t, np.full(len(t), y)])


def _povrch(c, b):
    """Číslo povrchu v bodech, podle abecedy druhů; -1 = nic (dům)."""
    ven = np.full(len(b), -1)
    for i, d in enumerate(sorted(c.povrch.podle_druhu)):
        ven[shapely.contains_xy(c.povrch.podle_druhu[d], *b.T)] = hash_druhu(d)
    return ven


def hash_druhu(d):
    return int.from_bytes(d.encode()[:7], "big")


def zmer(ctverce):
    """[(dvojice čtverců, body, rozdíl výšek v cm, liší se povrch)] pro všechny sousedy."""
    ven = []
    for a in ctverce:
        for b in ((a[0] + 1, a[1]), (a[0], a[1] + 1)):
            if b not in ctverce:
                continue
            q, (ca, cb) = _hranice(a, b), (ctverce[k] for k in (a, b))
            v = [c.zem.vyska(*(q - c.posun).T) for c in (ca, cb)]
            p = [_povrch(c, q - c.posun) for c in (ca, cb)]
            ven.append(((a, b), q, (v[0] - v[1]) * 100, p[0] != p[1]))
    return ven


def useknute(ctverce):
    """{dvojice čtverců: na kolika procentech délky společné hranice každý z nich vidí na stejném místě jiný povrch}"""
    ven, videno = {}, {}
    for k in ctverce:
        styk, videno[k] = skladani.nacti(*k, "styk"), {}
        for d, g, *_ in styk["kusy"] + styk["za_hranou"]:
            videno[k].setdefault(d, []).append(g)
        videno[k] = {d: shapely.STRtree(g) for d, g in videno[k].items()}

    def povrch(k, b):
        body, ven = shapely.points(b - ctverce[k].posun), np.full(len(b), -1)
        for d, strom in videno[k].items():
            ven[strom.query(body, predicate="within")[0]] = hash_druhu(d)
        return ven

    for a in ctverce:
        for b in ((a[0] + 1, a[1]), (a[0], a[1] + 1)):
            if b in ctverce:
                q, v = _hranice(a, b), np.array([1.0, 0.0]) if a[1] == b[1] else np.array([0.0, -1.0])
                ven[a, b] = 100 * float(np.mean([povrch(a, q + v * z) != povrch(b, q + v * z) for z in (-VEDLE, VEDLE)]))
    return ven


def zkontroluj(ctverce):
    """Stejný tvar jako kontroly provozu: (název, hodnota, jednotka, mez, vysvětlení)."""
    mereni = zmer(ctverce)
    if not mereni:
        return []
    usek = useknute(ctverce)
    cm, jiny = np.abs(np.concatenate([m[2] for m in mereni])), np.concatenate([m[3] for m in mereni])
    mist = sum(int((np.diff(np.concatenate([[0], (np.abs(m[2]) > 3).astype(int)])) == 1).sum()) for m in mereni)
    return [("Schod na švu čtverců", float(cm.max()), "cm", 3, f"Největší rozdíl výšky země mezi sousedními čtverci na {len(mereni)} hranicích, měřeno po {KROK * 100:.0f} cm. Míst nad 3 cm: {mist}."),
            ("Jiný povrch na švu", 100 * float(jiny.mean()), "%", 1, "Podíl délky hranic, kde má každý ze sousedů jiný povrch."),
            ("Povrchy useknuté na švu", max(usek.values()), "%", 5, f"Na jaké části hranice vidí sousedé {VEDLE * 100:.0f} cm vedle ní každý jiný povrch. Průměr {np.mean(list(usek.values())):.2f} %, nejhorší hranice: {max(usek, key=usek.get)}.")]
