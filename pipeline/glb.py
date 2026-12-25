"""Malý zapisovač a čtečka souborů GLB (glTF 2.0). Metry, osa Y nahoru."""
import json
import struct

import numpy as np

_TYPY = {5123: "<u2", 5125: "<u4", 5126: "<f4"}
_SLOZEK = {"SCALAR": 1, "VEC2": 2, "VEC3": 3}


def zapis(cil, modely, materialy, obrazek=None):
    """modely: {název: [(materiál, body, normály, uv, trojúhelníky[, barvy bodů 0–255, i s průhledností]), …]}, materialy: {název: (r, g, b) nebo None = obrázek}"""
    data, pohledy, pristupy, site, uzly = bytearray(), [], [], [], []

    def uloz(pole, cil_typ=None):
        while len(data) % 4:
            data.append(0)
        surove = np.ascontiguousarray(pole).tobytes()
        pohledy.append(dict(buffer=0, byteOffset=len(data), byteLength=len(surove)) | ({"target": cil_typ} if cil_typ else {}))
        data.extend(surove)
        return len(pohledy) - 1

    def pristup(pole, typ, cil_typ, meze=False):
        druh = {"u1": 5121, "u2": 5123, "u4": 5125, "f4": 5126}[pole.dtype.str[1:]]
        p = dict(bufferView=uloz(pole, cil_typ), componentType=druh, count=len(pole), type=typ)
        if druh == 5121:
            p["normalized"] = True
        if meze:
            p |= dict(min=pole.min(0).tolist(), max=pole.max(0).tolist())
        pristupy.append(p)
        return len(pristupy) - 1

    poradi = {n: i for i, n in enumerate(materialy)}
    for nazev, casti in modely.items():
        primitiva = []
        for material, body, normaly, uv, troj, *barvy in casti:
            cisla = np.asarray(troj).reshape(-1).astype("<u2" if len(body) < 65535 else "<u4")
            primitiva.append(dict(
                attributes=dict(POSITION=pristup(body.astype("<f4"), "VEC3", 34962, True),
                                NORMAL=pristup(normaly.astype("<f4"), "VEC3", 34962),
                                TEXCOORD_0=pristup(uv.astype("<f4"), "VEC2", 34962))
                | ({"COLOR_0": pristup(np.column_stack([barvy[0], np.full((len(body), 4 - np.shape(barvy[0])[1]), 255)]).astype("u1"), "VEC4", 34962)} if barvy else {}),
                indices=pristup(cisla, "SCALAR", 34963), material=poradi[material]))
        site.append(dict(name=nazev, primitives=primitiva))
        uzly.append(dict(name=nazev, mesh=len(site) - 1))

    popis = dict(asset=dict(version="2.0", generator="Grand Tour CZ"), scene=0,
                 scenes=[dict(nodes=list(range(len(uzly))))], nodes=uzly, meshes=site, materials=[])
    for nazev, barva in materialy.items():
        pbr = dict(metallicFactor=0.0, roughnessFactor=0.9)
        if barva is None:
            pbr["baseColorTexture"] = dict(index=0)
        else:  # glTF chce barvy v lineárním prostoru
            pbr["baseColorFactor"] = [round((c / 255) ** 2.2, 4) for c in barva] + [1.0]
        popis["materials"].append(dict(name=nazev, pbrMetallicRoughness=pbr, doubleSided=barva is not None))
    if obrazek is not None:
        popis |= dict(images=[dict(name=obrazek[0], mimeType="image/jpeg", bufferView=uloz(np.frombuffer(obrazek[1], "u1")))],
                      samplers=[dict(wrapS=33071, wrapT=33071)], textures=[dict(source=0, sampler=0)])
    while len(data) % 4:
        data.append(0)
    popis |= dict(bufferViews=pohledy, accessors=pristupy, buffers=[dict(byteLength=len(data))])
    text = json.dumps(popis, ensure_ascii=True, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    with open(cil, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(data)))
        f.write(struct.pack("<I4s", len(text), b"JSON") + text)
        f.write(struct.pack("<I4s", len(data), b"BIN\0") + data)
    return cil


def precti(cesta):
    """Vrátí {název: (body, trojúhelníky)} – stačí na kontrolu."""
    b = open(cesta, "rb").read()
    delka = struct.unpack("<I", b[12:16])[0]
    popis, data = json.loads(b[20:20 + delka]), memoryview(b)[28 + delka:]

    def pole(i):
        a = popis["accessors"][i]
        v, n = popis["bufferViews"][a["bufferView"]], _SLOZEK[a["type"]]
        p = np.frombuffer(data, _TYPY[a["componentType"]], a["count"] * n, v["byteOffset"])
        return p.reshape(-1, n) if n > 1 else p

    modely = {}
    for sit in popis["meshes"]:
        body, troj, posun = [], [], 0
        for p in sit["primitives"]:
            body.append(pole(p["attributes"]["POSITION"]))
            troj.append(pole(p["indices"]).reshape(-1, 3).astype(int) + posun)
            posun += len(body[-1])
        modely[sit["name"]] = np.concatenate(body), np.concatenate(troj)
    return modely
