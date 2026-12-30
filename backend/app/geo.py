from math import asin, cos, radians, sin, sqrt


def distance_m(a, b) -> float:
    """Great-circle distance between two objects with .lat and .lon."""
    lat1, lat2 = radians(a.lat), radians(b.lat)
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin(radians(b.lon - a.lon) / 2) ** 2
    return 2 * 6_371_000 * asin(sqrt(h))
