"""Spherical geometry and Maidenhead locator helpers (all angles in degrees)."""
import math
from datetime import datetime, timezone

EARTH_KM = 6371.0
KM_PER_DEG = EARTH_KM * math.pi / 180


def locator_to_latlon(loc):
    """Centre of a 2, 4, 6 or 8 character locator as (lat, lon). Raises ValueError."""
    s = loc.strip().upper()
    if len(s) not in (2, 4, 6, 8):
        raise ValueError("Locator must have 2, 4, 6 or 8 characters")
    lon, lat, w, h = -180.0, -90.0, 360.0, 180.0
    for i, (base, count) in enumerate((("A", 18), ("0", 10), ("A", 24), ("0", 10))):
        if 2 * i >= len(s):
            break
        a, b = ord(s[2 * i]) - ord(base), ord(s[2 * i + 1]) - ord(base)
        if not (0 <= a < count and 0 <= b < count):
            raise ValueError("Invalid locator: " + loc)
        w, h = w / count, h / count
        lon += a * w
        lat += b * h
    return lat + h / 2, lon + w / 2


def latlon_to_locator(lat, lon, length=6):
    x = ((lon + 180) % 360) / 360
    y = min(max((lat + 90) / 180, 0), 1 - 1e-12)
    out = ""
    for i, (base, count) in enumerate((("A", 18), ("0", 10), ("a", 24), ("0", 10))):
        if 2 * i >= length:
            break
        x, y = x * count, y * count
        out += chr(ord(base) + int(x)) + chr(ord(base) + int(y))
        x, y = x % 1, y % 1
    return out


def bearing_distance(lat1, lon1, lat2, lon2):
    """Short-path initial bearing (0..360) and distance in km."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    dist = 2 * EARTH_KM * math.asin(min(1.0, math.sqrt(h)))
    return math.degrees(math.atan2(y, x)) % 360, dist


def destination(lat, lon, bearing, dist_km):
    p, t, d = math.radians(lat), math.radians(bearing), dist_km / EARTH_KM
    p2 = math.asin(math.sin(p) * math.cos(d) + math.cos(p) * math.sin(d) * math.cos(t))
    l2 = math.radians(lon) + math.atan2(
        math.sin(t) * math.sin(d) * math.cos(p), math.cos(d) - math.sin(p) * math.sin(p2))
    return math.degrees(p2), (math.degrees(l2) + 180) % 360 - 180


def subsolar_point(when=None):
    """Approximate sub-solar (lat, lon); good to about a degree, enough for a greyline."""
    when = when or datetime.now(timezone.utc)
    day = when.timetuple().tm_yday
    hours = when.hour + when.minute / 60 + when.second / 3600
    dec = -23.44 * math.cos(2 * math.pi * (day + 10) / 365.24)
    b = 2 * math.pi * (day - 81) / 364
    eot = 9.87 * math.sin(2 * b) - 7.53 * math.cos(b) - 1.5 * math.sin(b)
    lon = -15 * (hours - 12 + eot / 60)
    return dec, (lon + 180) % 360 - 180
