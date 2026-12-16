import os
import certifi
import polyline
import requests
from django.core.cache import cache
from routing.services.spatial import spatial_index

ORS_DIRECTIONS_URL = "https://api.openrouteservice.org/v2/directions/driving-car"
OSRM_DIRECTIONS_URL = "https://router.project-osrm.org/route/v1/driving"
ORS_GEOCODE_URL = "https://api.openrouteservice.org/geocode/search"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"


def resolve_us_location(location_str: str) -> tuple[float, float]:
    """Returns (lon, lat) for a US location string or 'lat,lon' pair."""
    spatial_index.ensure_built()
    cleaned = location_str.strip()
    cache_key = f"geo:{cleaned.lower()}"
    cached = cache.get(cache_key)
    if cached:
        return cached

    if "," in cleaned:
        parts = [p.strip() for p in cleaned.split(",")]
        if len(parts) == 2:
            try:
                lat, lon = float(parts[0]), float(parts[1])
                if 18.0 <= lat <= 72.0 and -180.0 <= lon <= -65.0:
                    cache.set(cache_key, (lon, lat), timeout=86400)
                    return (lon, lat)
            except ValueError:
                pass

    normalized = ", ".join(p.strip().lower() for p in cleaned.split(","))
    local = spatial_index.city_coords.get(normalized)
    if local:
        cache.set(cache_key, local, timeout=86400)
        return local

    api_key = os.getenv("ORS_API_KEY", "").strip()
    if api_key and "your_" not in api_key:
        try:
            resp = requests.get(
                ORS_GEOCODE_URL,
                params={"api_key": api_key, "text": cleaned, "boundary.country": "US", "size": 1},
                timeout=10,
                verify=certifi.where(),
            )
            if resp.status_code == 200:
                features = resp.json().get("features", [])
                if features:
                    lon, lat = features[0]["geometry"]["coordinates"]
                    cache.set(cache_key, (lon, lat), timeout=86400)
                    return (lon, lat)
        except Exception:
            pass

    resp = requests.get(
        NOMINATIM_URL,
        params={"q": cleaned, "countrycodes": "us", "format": "json", "limit": 1},
        headers={"User-Agent": "SpotterFuelOptimizer/1.0"},
        timeout=10,
        verify=certifi.where(),
    )
    resp.raise_for_status()
    results = resp.json()
    if not results:
        raise ValueError(f"Could not find US location: '{location_str}'")

    lon, lat = float(results[0]["lon"]), float(results[0]["lat"])
    cache.set(cache_key, (lon, lat), timeout=86400)
    return (lon, lat)


def fetch_route(start: str, end: str) -> dict:
    """Makes 1 call to OpenRouteService (with automatic free OSRM fallback) and caches the result."""
    start_lonlat = resolve_us_location(start)
    end_lonlat = resolve_us_location(end)

    cache_key = f"route:{start_lonlat}:{end_lonlat}"
    cached = cache.get(cache_key)
    if cached:
        return cached

    api_key = os.getenv("ORS_API_KEY", "").strip()
    total_meters = None
    duration_seconds = None
    decoded_latlon = None
    provider = "osrm"

    if api_key and "your_" not in api_key:
        try:
            headers = {"Authorization": api_key, "Content-Type": "application/json"}
            payload = {"coordinates": [list(start_lonlat), list(end_lonlat)]}
            resp = requests.post(
                ORS_DIRECTIONS_URL, json=payload, headers=headers, timeout=15, verify=certifi.where()
            )
            if resp.status_code == 200:
                route = resp.json()["routes"][0]
                total_meters = route["summary"]["distance"]
                duration_seconds = route["summary"]["duration"]
                decoded_latlon = polyline.decode(route["geometry"])
                provider = "openrouteservice"
        except Exception:
            pass

    if decoded_latlon is None:
        coords_str = f"{start_lonlat[0]},{start_lonlat[1]};{end_lonlat[0]},{end_lonlat[1]}"
        osrm_resp = requests.get(
            f"{OSRM_DIRECTIONS_URL}/{coords_str}",
            params={"overview": "full", "geometries": "polyline"},
            timeout=15,
            verify=certifi.where(),
        )
        osrm_resp.raise_for_status()
        osrm_route = osrm_resp.json()["routes"][0]
        total_meters = osrm_route["distance"]
        duration_seconds = osrm_route["duration"]
        decoded_latlon = polyline.decode(osrm_route["geometry"])
        provider = "osrm"

    result = {
        "provider": provider,
        "total_miles": round(total_meters * 0.000621371, 2),
        "duration_hours": round(duration_seconds / 3600.0, 2),
        "points": decoded_latlon,
        "start_coords": [start_lonlat[1], start_lonlat[0]],
        "end_coords": [end_lonlat[1], end_lonlat[0]],
    }
    cache.set(cache_key, result, timeout=3600)
    return result
