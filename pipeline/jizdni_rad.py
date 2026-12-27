"""Jízdní řád Plzeňských městských dopravních podniků (GTFS, otevřená data): které linky kudy jezdí a jak často.

Řád se do hry nepřenáší po minutách. Den ve hře trvá 48 minut, takže by podle něj jezdilo vozů třicetkrát víc než ve skutečnosti.
Bere se z něj pořadí zastávek a interval v každé hodině všedního dne, a ten se ve hře odměřuje ve skutečných minutách.
"""
import csv
import io
import zipfile
from collections import Counter
from datetime import date, timedelta

import numpy as np
from pyproj import Transformer

from . import nastaveni as N
from .stahovani import stahni

ADRESA = "https://jizdnirady.pmdp.cz/jr/gtfs"
SOUBOR = N.SUROVA / "pmdp" / "gtfs.zip"
TRAMVAJ = "0"                                    # druh linky v GTFS
DNY = "monday tuesday wednesday thursday friday saturday sunday".split()


def _tabulka(z, jmeno):
    return list(csv.DictReader(io.StringIO(z.read(jmeno + ".txt").decode("utf-8-sig"))))


def _vteriny(cas):
    h, m, s = map(int, cas.split(":"))
    return h * 3600 + m * 60 + s


def _bezny_den(kalendar, vyjimky, spoje):
    """Sady spojů, které jedou v obyčejný všední den: takové pondělí až pátek, jakých je v řádu nejvíc. Prázdniny a svátky se tak nepočítají."""
    od, do = (date.fromisoformat(f"{x[:4]}-{x[4:6]}-{x[6:]}") for x in (min(k["start_date"] for k in kalendar), max(k["end_date"] for k in kalendar)))
    kolik = Counter(s["service_id"] for s in spoje)
    dny = Counter()
    for i in range((do - od).days + 1):
        d = od + timedelta(days=i)
        if d.weekday() > 4:
            continue
        klic = d.strftime("%Y%m%d")
        jede = {k["service_id"] for k in kalendar if k["start_date"] <= klic <= k["end_date"] and k[DNY[d.weekday()]] == "1"}
        for v in vyjimky:
            if v["date"] == klic:
                (jede.add if v["exception_type"] == "1" else jede.discard)(v["service_id"])
        dny[frozenset(s for s in jede if kolik[s])] += 1
    nejvic = max(dny.values())
    return max((s for s, n in dny.items() if n > nejvic / 2 and s), key=lambda s: sum(kolik[x] for x in s))      # jen dny, které nejsou výjimka


def tramvaje():
    """{linka: dict(smery=[[zastávka…], [zastávka…]], spoju=[24 čísel])}. Zastávka je dict(jmeno, cislo, bod v místních metrech centra).
    `spoju`: kolik jich v běžný všední den v každé hodině vyjede z první zastávky (průměr obou směrů)."""
    stahni(ADRESA, SOUBOR, typ=b"PK")
    with zipfile.ZipFile(SOUBOR) as z:
        linky, spoje, kalendar, vyjimky, casy, mista = (_tabulka(z, x) for x in ("routes", "trips", "calendar", "calendar_dates", "stop_times", "stops"))
    linky = {x["route_id"]: x["route_short_name"] for x in linky if x["route_type"] == TRAMVAJ}
    spoje = {x["trip_id"]: x for x in spoje if x["route_id"] in linky}
    prevod, centrum = Transformer.from_crs(4326, 25833, always_xy=True), N.ctverec(0, 0)
    mista = {m["stop_id"]: dict(jmeno=m["stop_name"], cislo=m["stop_code"], bod=np.array(centrum.mistni(*prevod.transform(float(m["stop_lon"]), float(m["stop_lat"])))))
             for m in mista}
    jizdy = {}
    for x in casy:
        if x["trip_id"] in spoje:
            jizdy.setdefault(x["trip_id"], []).append((int(x["stop_sequence"]), x["stop_id"], _vteriny(x["departure_time"])))
    dnes = _bezny_den(kalendar, vyjimky, spoje.values())
    ven = {}
    for linka in sorted(set(linky.values()), key=int):
        smery, spoju = [], np.zeros(24)
        for smer in ("0", "1"):
            moje = [sorted(jizdy[t]) for t, s in spoje.items() if linky[s["route_id"]] == linka and s["direction_id"] == smer and s["service_id"] in dnes]
            trasy = Counter(tuple(z[1] for z in j) for j in moje)
            hlavni = max((t for t, n in trasy.items() if n > 0.25 * trasy.most_common(1)[0][1]), key=len)      # nejdelší z těch, které jezdí běžně
            smery.append([mista[z] for z in hlavni])
            for j in moje:
                spoju[j[0][2] // 3600 % 24] += 0.5
        ven[linka] = dict(smery=smery, spoju=spoju.round(1).tolist())
    return ven


if __name__ == "__main__":
    for linka, x in tramvaje().items():
        print(linka, [f"{s[0]['jmeno']} > {s[-1]['jmeno']} ({len(s)})" for s in x["smery"]], x["spoju"])
