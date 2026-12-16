import math
from pathlib import Path
import numpy as np
import pandas as pd
from django.conf import settings
from scipy.spatial import cKDTree
from routing.models import FuelStation

EARTH_RADIUS_MILES = 3958.8


def latlon_to_xyz(lats: np.ndarray, lons: np.ndarray) -> np.ndarray:
    lat_rad = np.radians(lats)
    lon_rad = np.radians(lons)
    x = EARTH_RADIUS_MILES * np.cos(lat_rad) * np.cos(lon_rad)
    y = EARTH_RADIUS_MILES * np.cos(lat_rad) * np.sin(lon_rad)
    z = EARTH_RADIUS_MILES * np.sin(lat_rad)
    return np.column_stack((x, y, z))


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * math.asin(math.sqrt(a))


class StationSpatialIndex:
    def __init__(self):
        self.tree = None
        self.stations = []
        self.city_coords = {}

    def ensure_built(self):
        if self.tree is None or not self.city_coords:
            self.build()

    def build(self):
        qs = list(
            FuelStation.objects.values(
                "opis_id", "name", "address", "city", "state",
                "retail_price", "latitude", "longitude"
            )
        )
        if qs:
            self.stations = qs
            lats = np.array([s["latitude"] for s in qs], dtype=np.float64)
            lons = np.array([s["longitude"] for s in qs], dtype=np.float64)
            self.tree = cKDTree(latlon_to_xyz(lats, lons))
            for s in qs:
                key = f"{s['city'].strip().lower()}, {s['state'].strip().lower()}"
                if key not in self.city_coords:
                    self.city_coords[key] = (float(s["longitude"]), float(s["latitude"]))

        cities_file = Path(settings.BASE_DIR) / "data" / "us_cities_ref.csv"
        if cities_file.exists():
            df = pd.read_csv(cities_file)
            if {"CITY", "STATE_CODE", "LATITUDE", "LONGITUDE"}.issubset(df.columns):
                for row in df.itertuples():
                    key = f"{str(row.CITY).strip().lower()}, {str(row.STATE_CODE).strip().lower()}"
                    if key not in self.city_coords:
                        self.city_coords[key] = (float(row.LONGITUDE), float(row.LATITUDE))

    def get_corridor_stations(self, route_points: list[tuple[float, float]], buffer_miles: float = 12.0):
        self.ensure_built()
        if self.tree is None or not route_points:
            return []

        cum_miles = [0.0]
        for i in range(1, len(route_points)):
            d = haversine_miles(
                route_points[i - 1][0], route_points[i - 1][1],
                route_points[i][0], route_points[i][1]
            )
            cum_miles.append(cum_miles[-1] + d)

        sampled_indices = [0]
        last_m = 0.0
        for idx, m in enumerate(cum_miles):
            if m - last_m >= 2.0:
                sampled_indices.append(idx)
                last_m = m
        if sampled_indices[-1] != len(route_points) - 1:
            sampled_indices.append(len(route_points) - 1)

        s_lats = np.array([route_points[i][0] for i in sampled_indices])
        s_lons = np.array([route_points[i][1] for i in sampled_indices])
        s_xyz = latlon_to_xyz(s_lats, s_lons)

        nearby_lists = self.tree.query_ball_point(s_xyz, r=buffer_miles)

        best_match = {}
        for sample_pos, station_indices in enumerate(nearby_lists):
            route_idx = sampled_indices[sample_pos]
            r_lat, r_lon = route_points[route_idx]
            r_mile = cum_miles[route_idx]
            for st_idx in station_indices:
                st = self.stations[st_idx]
                dist = haversine_miles(r_lat, r_lon, st["latitude"], st["longitude"])
                if dist <= buffer_miles:
                    if st_idx not in best_match or dist < best_match[st_idx][0]:
                        best_match[st_idx] = (dist, r_mile)

        corridor = []
        for st_idx, (off_route_miles, mile_marker) in best_match.items():
            item = dict(self.stations[st_idx])
            item["mile_marker"] = round(mile_marker, 2)
            item["off_route_miles"] = round(off_route_miles, 2)
            corridor.append(item)

        corridor.sort(key=lambda x: x["mile_marker"])
        return corridor


spatial_index = StationSpatialIndex()
