import time
from pathlib import Path
import certifi
import pandas as pd
import requests
from django.conf import settings
from django.core.management.base import BaseCommand
from routing.models import FuelStation

US_STATES = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID",
    "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS",
    "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK",
    "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV",
    "WI", "WY", "DC",
}

US_CITIES_URLS = [
    "https://raw.githubusercontent.com/kelvins/US-Cities-Database/main/csv/us_cities.csv",
    "https://raw.githubusercontent.com/grammakov/USA-cities-and-states/master/us_cities_states_counties.csv",
]


class Command(BaseCommand):
    help = "Clean, geocode (once), and load US fuel stations into SQLite."

    def _download_cities_ref(self, cities_path: Path):
        for url in US_CITIES_URLS:
            try:
                resp = requests.get(url, timeout=30, verify=certifi.where())
                if resp.status_code == 200 and len(resp.content) > 10000:
                    cities_path.write_bytes(resp.content)
                    return True
            except Exception:
                pass
        return False

    def handle(self, *args, **options):
        data_dir = Path(settings.BASE_DIR) / "data"
        raw_csv = data_dir / "fuel-prices-for-be-assessment.csv"
        cached_geocoded_csv = data_dir / "geocoded_stations.csv"
        cities_path = data_dir / "us_cities_ref.csv"

        if not cities_path.exists():
            self.stdout.write("Downloading US cities coordinate reference table...")
            self._download_cities_ref(cities_path)

        if not cached_geocoded_csv.exists():
            self.stdout.write("Cleaning raw CSV and geocoding unique US stations...")
            df = pd.read_csv(raw_csv)
            df["State"] = df["State"].str.strip().str.upper()
            df["City_Clean"] = df["City"].str.strip()

            df = df[df["State"].isin(US_STATES)].copy()
            df = (
                df.sort_values("Retail Price")
                .groupby("OPIS Truckstop ID", as_index=False)
                .first()
            )

            df["city_key"] = df["City_Clean"].str.lower()
            if cities_path.exists():
                cities_df = pd.read_csv(cities_path)
                if {"CITY", "STATE_CODE", "LATITUDE", "LONGITUDE"}.issubset(cities_df.columns):
                    cities_df["city_key"] = cities_df["CITY"].str.strip().str.lower()
                    cities_df["state_key"] = cities_df["STATE_CODE"].str.strip().str.upper()
                    cities_df = cities_df.drop_duplicates(subset=["city_key", "state_key"])
                    merged = df.merge(
                        cities_df[["city_key", "state_key", "LATITUDE", "LONGITUDE"]],
                        left_on=["city_key", "State"],
                        right_on=["city_key", "state_key"],
                        how="left",
                    )
                else:
                    merged = df.copy()
                    merged["LATITUDE"] = pd.NA
                    merged["LONGITUDE"] = pd.NA
            else:
                merged = df.copy()
                merged["LATITUDE"] = pd.NA
                merged["LONGITUDE"] = pd.NA

            missing_pairs = (
                merged[merged["LATITUDE"].isna()][["City_Clean", "State"]]
                .drop_duplicates()
                .values.tolist()
            )
            self.stdout.write(
                f"Matched {merged['LATITUDE'].notna().sum()}/{len(merged)} stations instantly. "
                f"Geocoding {len(missing_pairs)} remaining towns..."
            )

            fallback_coords = {}
            headers = {"User-Agent": "SpotterFuelOptimizer/1.0"}
            for idx, (city, state) in enumerate(missing_pairs, 1):
                try:
                    resp = requests.get(
                        "https://nominatim.openstreetmap.org/search",
                        params={"city": city, "state": state, "country": "USA", "format": "json", "limit": 1},
                        headers=headers,
                        timeout=10,
                        verify=certifi.where(),
                    )
                    results = resp.json()
                    if results:
                        fallback_coords[(city, state)] = (
                            float(results[0]["lat"]),
                            float(results[0]["lon"]),
                        )
                except Exception:
                    pass
                if idx % 25 == 0:
                    self.stdout.write(f"  Geocoded {idx}/{len(missing_pairs)} towns...")
                time.sleep(1.05)

            for (city, state), (lat, lon) in fallback_coords.items():
                mask = (merged["City_Clean"] == city) & (merged["State"] == state)
                merged.loc[mask, "LATITUDE"] = lat
                merged.loc[mask, "LONGITUDE"] = lon

            final_df = merged.dropna(subset=["LATITUDE", "LONGITUDE"])[
                [
                    "OPIS Truckstop ID",
                    "Truckstop Name",
                    "Address",
                    "City_Clean",
                    "State",
                    "Retail Price",
                    "LATITUDE",
                    "LONGITUDE",
                ]
            ].rename(
                columns={
                    "OPIS Truckstop ID": "opis_id",
                    "Truckstop Name": "name",
                    "Address": "address",
                    "City_Clean": "city",
                    "State": "state",
                    "Retail Price": "retail_price",
                    "LATITUDE": "latitude",
                    "LONGITUDE": "longitude",
                }
            )
            final_df.to_csv(cached_geocoded_csv, index=False)
            self.stdout.write(self.style.SUCCESS(f"Saved {len(final_df)} stations to {cached_geocoded_csv}"))
        else:
            final_df = pd.read_csv(cached_geocoded_csv)

        FuelStation.objects.all().delete()
        objs = [
            FuelStation(
                opis_id=int(row.opis_id),
                name=str(row.name).strip(),
                address=str(row.address).strip(),
                city=str(row.city).strip(),
                state=str(row.state).strip(),
                retail_price=float(row.retail_price),
                latitude=float(row.latitude),
                longitude=float(row.longitude),
            )
            for row in final_df.itertuples()
        ]
        FuelStation.objects.bulk_create(objs, batch_size=1000)
        self.stdout.write(self.style.SUCCESS(f"Loaded {len(objs)} US fuel stations into DB!"))
