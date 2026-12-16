# Spotter Backend Django Engineer Assessment — Fuel Route Optimizer

A high-performance Django REST API that calculates driving routes between any two US locations, identifies the most cost-effective fuel stops along the route (500-mile max vehicle range, 10 MPG), computes total fuel spend, and returns both GeoJSON and an interactive Leaflet map.

## Architecture & Key Design Decisions
- **1 External Routing Call Per Request:** Uses OpenRouteService (`api.openrouteservice.org/v2/directions/driving-car`) with an automatic free OSRM fallback (`router.project-osrm.org`) to fetch route distance and polyline geometry in a single HTTP request, plus Django in-memory caching for instant repeat queries.
- **Zero Live Geocoding Calls:** Pre-processes and geocodes the provided OPIS fuel price dataset once via a Django management command (`prepare_stations`), deduplicating 8,151 raw rows into 6,626 unique US stations.
- **Sub-5ms Spatial Corridor Search:** Loads all station coordinates into a 3D Cartesian `scipy.spatial.cKDTree` in memory to filter truckstops within a 12-mile highway corridor.
- **Greedy Lookahead Fuel Optimization:** Models a 50-gallon tank (500-mile range at 10 MPG), buying just enough fuel to reach cheaper stations ahead or filling up when at a local minimum price.

## Quickstart (macOS / Linux)
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # Optional: add ORS_API_KEY (works out-of-the-box via OSRM fallback too)
python manage.py migrate
python manage.py prepare_stations
python manage.py test
python manage.py runserver
```

## API Usage
- **Endpoint:** `POST /api/route/` (also supports `GET /api/route/?start=...&end=...`)
- **Body:**
  ```json
  {
    "start": "Los Angeles, CA",
    "end": "New York, NY"
  }
  ```
- **Interactive Map:** Open `http://127.0.0.1:8000/` or click the `map_url` returned in the JSON response.
