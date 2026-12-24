"""Nakreslí ciferník rychloměru (0 až 200 km/h) do vystup/auta/T_Ukazatel.png. Ručičku a čísla kreslí hra sama.

Spuštění:  python auta/ukazatel.py
"""
from pathlib import Path

import numpy as np
from PIL import Image

CIL = Path(__file__).resolve().parent.parent / "vystup" / "auta" / "T_Ukazatel.png"
N, VZORKU = 1024, 2
OD, DO, NEJVIC = 135.0, 405.0, 200        # úhly ve stupních po směru hodin od osy doprava, km/h


def hlavni():
    m = N * VZORKU
    y, x = (np.mgrid[0:m, 0:m] + 0.5 - m / 2) / (m / 2)
    r, u = np.hypot(x, y), (np.degrees(np.arctan2(y, x)) - OD) % 360 + OD
    obraz = np.zeros((m, m, 4))

    def pridej(kde, barva, kryti=1.0):
        a = (kde * kryti)[..., None]
        obraz[..., :3] = obraz[..., :3] * (1 - a) + np.array(barva) * a
        obraz[..., 3:] = obraz[..., 3:] * (1 - a) + a
    pridej(r < 0.98, (0.02, 0.022, 0.026), 0.62)
    pridej((r < 0.98) & (r > 0.962), (0.8, 0.8, 0.8), 0.55)
    pridej((r < 0.90) & (r > 0.885) & (u <= DO), (0.9, 0.9, 0.9), 0.8)
    pridej((r < 0.90) & (r > 0.885) & (u <= DO) & (u > OD + (DO - OD) * 130 / NEJVIC), (0.95, 0.12, 0.05))
    for v in range(0, NEJVIC + 1, 10):
        uhel = np.radians(OD + (DO - OD) * v / NEJVIC)
        podel, napric = x * np.cos(uhel) + y * np.sin(uhel), np.abs(-x * np.sin(uhel) + y * np.cos(uhel))
        velka = v % 20 == 0
        pridej((podel < 0.90) & (podel > (0.79 if velka else 0.845)) & (napric < (0.011 if velka else 0.006)),
               (0.95, 0.12, 0.05) if v > 130 else (1, 1, 1))
    obraz = obraz.reshape(N, VZORKU, N, VZORKU, 4).mean((1, 3))
    CIL.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray((np.clip(obraz, 0, 1) * 255 + 0.5).astype(np.uint8), "RGBA").save(CIL)
    print("HOTOVO", CIL)


if __name__ == "__main__":
    hlavni()
