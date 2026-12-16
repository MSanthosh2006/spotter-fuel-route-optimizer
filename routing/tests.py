from unittest.mock import patch
from django.test import TestCase
from rest_framework.test import APIClient
from routing.models import FuelStation
from routing.services.optimizer import optimize_fuel_stops


class FuelOptimizerTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        FuelStation.objects.create(
            opis_id=101, name="Cheap Stop A", address="I-35 Exit 10",
            city="Waco", state="TX", retail_price=2.80, latitude=31.5493, longitude=-97.1467
        )
        FuelStation.objects.create(
            opis_id=102, name="Pricey Stop B", address="I-35 Exit 200",
            city="Oklahoma City", state="OK", retail_price=3.60, latitude=35.4676, longitude=-97.5164
        )

    def test_short_route_needs_zero_stops(self):
        corridor = [{"opis_id": 101, "name": "Cheap Stop A", "address": "I-35", "city": "Waco",
                     "state": "TX", "retail_price": 3.00, "mile_marker": 50.0,
                     "latitude": 31.55, "longitude": -97.15}]
        res = optimize_fuel_stops(total_miles=300.0, corridor_stations=corridor)
        self.assertEqual(res["total_stops"], 0)
        self.assertEqual(res["total_gallons"], 30.0)
        self.assertEqual(res["total_fuel_cost_usd"], 90.0)

    def test_long_route_selects_optimal_stops(self):
        corridor = [
            {"opis_id": 1, "name": "Origin", "address": "A", "city": "A", "state": "TX",
             "retail_price": 3.50, "mile_marker": 5.0, "latitude": 30.0, "longitude": -97.0},
            {"opis_id": 2, "name": "Mid Cheap", "address": "B", "city": "B", "state": "OK",
             "retail_price": 2.90, "mile_marker": 400.0, "latitude": 35.0, "longitude": -97.5},
            {"opis_id": 3, "name": "Late Expensive", "address": "C", "city": "C", "state": "KS",
             "retail_price": 3.80, "mile_marker": 850.0, "latitude": 38.0, "longitude": -97.5},
        ]
        res = optimize_fuel_stops(total_miles=1100.0, corridor_stations=corridor)
        self.assertGreaterEqual(res["total_stops"], 1)
        self.assertEqual(res["total_gallons"], 110.0)
        self.assertGreater(res["total_fuel_cost_usd"], 0)

    def test_missing_parameters_returns_400(self):
        resp = self.client.post("/api/route/", {"start": "Austin, TX"}, format="json")
        self.assertEqual(resp.status_code, 400)

    @patch("routing.views.fetch_route")
    def test_api_endpoint_returns_route_and_map_url(self, mock_fetch):
        mock_fetch.return_value = {
            "provider": "openrouteservice",
            "total_miles": 250.0,
            "duration_hours": 4.0,
            "points": [(30.2672, -97.7431), (31.5493, -97.1467), (32.7767, -96.7970)],
            "start_coords": [30.2672, -97.7431],
            "end_coords": [32.7767, -96.7970],
        }
        resp = self.client.post(
            "/api/route/", {"start": "Austin, TX", "end": "Dallas, TX"}, format="json"
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["total_distance_miles"], 250.0)
        self.assertIn("map_url", data)
        self.assertIn("route_geojson", data)
