"""Slova, která smí používat provoz/logika.py. Tady jsou pro zkoušku v Pythonu, do Blueprintu je převádí do_unrealu/preklad.py."""
import math
import random


class Vector:
    __slots__ = ("x", "y", "z")

    def __init__(self, x=0.0, y=0.0, z=0.0):
        self.x, self.y, self.z = x, y, z

    def __add__(self, o):
        return Vector(self.x + o.x, self.y + o.y, self.z + o.z)

    def __sub__(self, o):
        return Vector(self.x - o.x, self.y - o.y, self.z - o.z)

    def __mul__(self, k):
        return Vector(self.x * k, self.y * k, self.z * k)


def lerp(a, b, k):
    return Vector(a.x + (b.x - a.x) * k, a.y + (b.y - a.y) * k, a.z + (b.z - a.z) * k)


def soucin(a, b):
    """Skalární součin."""
    return a.x * b.x + a.y * b.y + a.z * b.z


def delka(a):
    return math.sqrt(a.x * a.x + a.y * a.y + a.z * a.z)


def delka2d(a):
    return math.hypot(a.x, a.y)


def smer2d(a):
    """Vodorovný směr dlouhý 1."""
    d = math.hypot(a.x, a.y)
    return Vector(a.x / d, a.y / d, 0.0) if d > 1e-4 else Vector()


def smer_na_uhel(a):
    """Směr ve stupních: 0 = východ, 90 = jih."""
    return math.degrees(math.atan2(a.y, a.x))


def uhel_rozdil(a, b):
    """O kolik stupňů se otočit z b do a, −180 až 180."""
    return (a - b + 180.0) % 360.0 - 180.0


floor = math.floor
sqrt = math.sqrt
trunc = math.trunc
generator = random.Random(1)


def clamp(x, a, b):
    return max(a, min(x, b))


def nahoda():
    return generator.random()


def nahoda_mezi(a, b):
    return generator.uniform(a, b)


def nahoda_cele(n):
    return generator.randrange(n) if n > 0 else 0
