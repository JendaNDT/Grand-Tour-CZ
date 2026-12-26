"""Stahování s ukládáním na disk. Co už jednou máme, znovu nestahujeme."""
import json
import time
from pathlib import Path

import requests

_relace = requests.Session()


def _pozadavek(url, params=None, pokusu=4):
    for i in range(pokusu):
        try:
            r = _relace.get(url, params=params, timeout=90)
            r.raise_for_status()
            return r
        except requests.RequestException:
            if i == pokusu - 1:
                raise
            time.sleep(2 ** (i + 1))


def stahni(url, cil: Path, params=None, typ=None) -> Path:
    """Stáhne soubor. `typ` je začátek obsahu, který čekáme (pojistka proti chybové stránce)."""
    cil = Path(cil)
    if cil.exists():
        return cil
    print(f"   stahuji {cil.name} …", flush=True)
    obsah = _pozadavek(url, params).content
    if typ and not obsah.startswith(typ):
        raise RuntimeError(f"Server nevrátil očekávaný soubor {cil.name}: {obsah[:200]!r}")
    cil.parent.mkdir(parents=True, exist_ok=True)
    docasny = cil.with_name(cil.name + ".cast")
    docasny.write_bytes(obsah)
    docasny.replace(cil)
    return cil


def uloz_json(cil: Path, data):
    cil.parent.mkdir(parents=True, exist_ok=True)
    docasny = cil.with_name(cil.name + ".cast")
    docasny.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    docasny.replace(cil)


def stahni_vrstvu(sluzba, vrstva, ramecek, cil: Path | None = None):
    """Stáhne všechny prvky jedné vrstvy ArcGIS služby v zadaném rámečku (S-JTSK). Bez `cil` je jen vrátí a na disk neuloží."""
    if cil is not None and cil.exists():
        return json.loads(cil.read_text(encoding="utf-8"))
    prvky, posun = [], 0
    while True:
        r = _pozadavek(f"{sluzba}/{vrstva}/query", dict(
            where="1=1", geometry=",".join(map(str, ramecek)), geometryType="esriGeometryEnvelope",
            inSR=5514, outSR=5514, spatialRel="esriSpatialRelIntersects", outFields="*",
            orderByFields="OBJECTID", resultOffset=posun, resultRecordCount=1000, f="json")).json()
        if "error" in r:
            raise RuntimeError(f"Vrstva {vrstva}: {r['error']}")
        prvky += r["features"]
        posun += len(r["features"])
        if not r.get("exceededTransferLimit") or not r["features"]:
            break
    if cil is not None:
        uloz_json(cil, prvky)
    return prvky
