"""Media metadata extraction (EXIF date/time & GPS) and offline reverse geocoding."""

from __future__ import annotations

import json
import math
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import ExifTags, Image

# Built-in offline gazetteer fallback: (city, country, lat, lon)
_OFFLINE_CITIES: tuple[tuple[str, str, float, float], ...] = (
    ("London", "UK", 51.5074, -0.1278),
    ("Manchester", "UK", 53.4808, -2.2426),
    ("Edinburgh", "UK", 55.9533, -3.1883),
    ("Birmingham", "UK", 52.4862, -1.8904),
    ("Paris", "France", 48.8566, 2.3522),
    ("Berlin", "Germany", 52.5200, 13.4050),
    ("Munich", "Germany", 48.1351, 11.5820),
    ("Amsterdam", "Netherlands", 52.3676, 4.9041),
    ("Madrid", "Spain", 40.4168, -3.7038),
    ("Rome", "Italy", 41.9028, 12.4964),
    ("Zurich", "Switzerland", 47.3769, 8.5417),
    ("New York", "USA", 40.7128, -74.0060),
    ("San Francisco", "USA", 37.7749, -122.4194),
    ("Los Angeles", "USA", 34.0522, -118.2437),
    ("Chicago", "USA", 41.8781, -87.6298),
    ("Toronto", "Canada", 43.6532, -79.3832),
    ("Vancouver", "Canada", 49.2827, -123.1207),
    ("Chennai", "India", 13.0827, 80.2707),
    ("Bengaluru", "India", 12.9716, 77.5946),
    ("Mumbai", "India", 19.0760, 72.8777),
    ("New Delhi", "India", 28.6139, 77.2090),
    ("Singapore", "Singapore", 1.3521, 103.8198),
    ("Dubai", "UAE", 25.2048, 55.2708),
    ("Tokyo", "Japan", 35.6762, 139.6503),
    ("Sydney", "Australia", -33.8688, 151.2093),
    ("Melbourne", "Australia", -37.8136, 144.9631),
)


@dataclass(slots=True)
class MediaMetadata:
    """Extracted date/time and geolocation metadata for a media file."""

    captured_at: datetime | None
    latitude: float | None
    longitude: float | None
    location: str | None
    source: str


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def reverse_geocode(latitude: float, longitude: float) -> str:
    """Offline reverse geocoding with optional `reverse_geocoder` and built-in fallback."""
    try:
        import reverse_geocoder as rg  # type: ignore[import-not-found]

        results = rg.search((latitude, longitude), mode=1)
        if results:
            city = str(results[0].get("name", "")).strip()
            cc = str(results[0].get("cc", "")).strip()
            if city and cc:
                return f"{city}_{cc}".replace(" ", "_")
            if city:
                return city.replace(" ", "_")
    except Exception:
        pass

    nearest_name: str | None = None
    nearest_dist = float("inf")
    for city, country, clat, clon in _OFFLINE_CITIES:
        dist = _haversine_km(latitude, longitude, clat, clon)
        if dist < nearest_dist:
            nearest_dist = dist
            nearest_name = f"{city}_{country}".replace(" ", "_")

    if nearest_name and nearest_dist <= 150.0:
        return nearest_name

    ns = "N" if latitude >= 0 else "S"
    ew = "E" if longitude >= 0 else "W"
    return f"Geo_{abs(latitude):.1f}{ns}_{abs(longitude):.1f}{ew}"


def _parse_exif_datetime(raw: Any) -> datetime | None:
    if not raw or not isinstance(raw, str):
        return None
    text = raw.strip().split("+")[0].split("Z")[0].strip()
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y:%m:%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _rational_to_float(val: Any) -> float:
    if isinstance(val, tuple) and len(val) == 2 and val[1]:
        return float(val[0]) / float(val[1])
    return float(val)


def _dms_to_decimal(dms: Any, ref: str | None) -> float | None:
    try:
        deg = _rational_to_float(dms[0])
        minutes = _rational_to_float(dms[1])
        sec = _rational_to_float(dms[2])
        decimal = deg + minutes / 60.0 + sec / 3600.0
        if ref and ref.upper() in ("S", "W"):
            decimal = -abs(decimal)
        return decimal
    except Exception:
        return None


def _extract_with_exiftool(path: Path) -> tuple[datetime | None, float | None, float | None] | None:
    exiftool_bin = shutil.which("exiftool")
    if not exiftool_bin:
        return None
    try:
        proc = subprocess.run(
            [exiftool_bin, "-j", "-n", str(path)],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return None
        data = json.loads(proc.stdout)
        if not isinstance(data, list) or not data:
            return None
        entry = data[0]
        dt = (
            _parse_exif_datetime(entry.get("DateTimeOriginal"))
            or _parse_exif_datetime(entry.get("CreateDate"))
            or _parse_exif_datetime(entry.get("MediaCreateDate"))
        )
        lat = entry.get("GPSLatitude")
        lon = entry.get("GPSLongitude")
        lat_f = float(lat) if isinstance(lat, (int, float)) else None
        lon_f = float(lon) if isinstance(lon, (int, float)) else None
        return dt, lat_f, lon_f
    except Exception:
        return None


def _extract_with_pillow(path: Path) -> tuple[datetime | None, float | None, float | None]:
    dt: datetime | None = None
    lat: float | None = None
    lon: float | None = None
    try:
        with Image.open(path) as img:
            exif = img.getexif()
            if not exif:
                return None, None, None

            # Check main IFD and Exif sub-IFD (0x8769)
            exif_ifd = exif.get_ifd(0x8769) if hasattr(exif, "get_ifd") else {}
            for candidate in (
                exif_ifd.get(36867),  # DateTimeOriginal
                exif_ifd.get(36868),  # DateTimeDigitized
                exif.get(36867),
                exif.get(306),  # DateTime
            ):
                dt = _parse_exif_datetime(candidate)
                if dt is not None:
                    break

            # GPS IFD (0x8825)
            gps_ifd = exif.get_ifd(0x8825) if hasattr(exif, "get_ifd") else {}
            if not gps_ifd and 34853 in exif:
                raw_gps = exif[34853]
                if isinstance(raw_gps, dict):
                    gps_ifd = raw_gps

            if gps_ifd:
                gps_named = {ExifTags.GPSTAGS.get(k, k): v for k, v in gps_ifd.items()}
                if "GPSLatitude" in gps_named and "GPSLongitude" in gps_named:
                    lat = _dms_to_decimal(gps_named["GPSLatitude"], gps_named.get("GPSLatitudeRef"))
                    lon = _dms_to_decimal(gps_named["GPSLongitude"], gps_named.get("GPSLongitudeRef"))
    except Exception:
        return None, None, None
    return dt, lat, lon


def extract_media_metadata(path: Path | str, use_exiftool: bool = True) -> MediaMetadata:
    """Extract capture timestamp and GPS location from a photo or video file."""
    file_path = Path(path)
    dt: datetime | None = None
    lat: float | None = None
    lon: float | None = None
    source = "mtime"

    if use_exiftool:
        et_res = _extract_with_exiftool(file_path)
        if et_res is not None:
            dt, lat, lon = et_res
            if dt is not None or (lat is not None and lon is not None):
                source = "exiftool"

    if dt is None or (lat is None and lon is None):
        p_dt, p_lat, p_lon = _extract_with_pillow(file_path)
        if dt is None and p_dt is not None:
            dt = p_dt
            source = "pillow"
        if lat is None and p_lat is not None and lon is None and p_lon is not None:
            lat, lon = p_lat, p_lon
            if source == "mtime":
                source = "pillow"

    if dt is None and file_path.exists():
        dt = datetime.fromtimestamp(file_path.stat().st_mtime)

    location: str | None = None
    if lat is not None and lon is not None:
        location = reverse_geocode(lat, lon)

    return MediaMetadata(
        captured_at=dt,
        latitude=lat,
        longitude=lon,
        location=location,
        source=source,
    )
