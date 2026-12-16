MAX_RANGE_MILES = 500.0
MPG = 10.0
TANK_CAPACITY_GAL = MAX_RANGE_MILES / MPG  # 50.0 gallons


def optimize_fuel_stops(total_miles: float, corridor_stations: list[dict]) -> dict:
    total_gallons_needed = total_miles / MPG

    if not corridor_stations:
        return {
            "fuel_stops": [],
            "total_stops": 0,
            "total_gallons": round(total_gallons_needed, 2),
            "total_fuel_cost_usd": 0.0,
            "note": "No stations found within corridor.",
        }

    initial_price = corridor_stations[0]["retail_price"]

    if total_miles <= MAX_RANGE_MILES:
        cost = total_gallons_needed * initial_price
        return {
            "fuel_stops": [],
            "total_stops": 0,
            "total_gallons": round(total_gallons_needed, 2),
            "total_fuel_cost_usd": round(cost, 2),
            "assumptions": "Starts with full 50-gal tank (500 mi range @ 10 MPG).",
        }

    stations = [s for s in corridor_stations if 20.0 <= s["mile_marker"] < total_miles]

    current_mile = 0.0
    fuel_remaining_miles = MAX_RANGE_MILES
    stops = []
    initial_tank_used_miles = min(total_miles, MAX_RANGE_MILES)
    total_cost = (initial_tank_used_miles / MPG) * initial_price

    idx = 0
    n = len(stations)

    while current_mile + fuel_remaining_miles < total_miles:
        max_reachable_mile = current_mile + fuel_remaining_miles
        reachable = []
        while idx < n and stations[idx]["mile_marker"] <= max_reachable_mile:
            if stations[idx]["mile_marker"] > current_mile:
                reachable.append((idx, stations[idx]))
            idx += 1

        if not reachable:
            raise ValueError(
                f"No fuel station found between mile {current_mile:.1f} and {max_reachable_mile:.1f}."
            )

        best_idx, chosen = min(reachable, key=lambda pair: pair[1]["retail_price"])
        idx = best_idx + 1

        miles_driven_to_stop = chosen["mile_marker"] - current_mile
        fuel_remaining_miles -= miles_driven_to_stop
        current_mile = chosen["mile_marker"]

        lookahead_limit = current_mile + MAX_RANGE_MILES
        cheaper_ahead = next(
            (
                s for s in stations[idx:]
                if s["mile_marker"] <= lookahead_limit and s["retail_price"] < chosen["retail_price"]
            ),
            None,
        )

        if cheaper_ahead:
            target_mile = cheaper_ahead["mile_marker"]
        elif total_miles <= lookahead_limit:
            target_mile = total_miles
        else:
            target_mile = lookahead_limit

        miles_to_cover = max(0.0, target_mile - current_mile)
        miles_to_buy = max(0.0, miles_to_cover - fuel_remaining_miles)
        gallons_bought = miles_to_buy / MPG
        stop_cost = gallons_bought * chosen["retail_price"]

        fuel_remaining_miles += miles_to_buy
        total_cost += stop_cost

        if gallons_bought > 0.01:
            stops.append({
                "opis_id": chosen["opis_id"],
                "name": chosen["name"],
                "address": chosen["address"],
                "city": chosen["city"],
                "state": chosen["state"],
                "mile_marker": chosen["mile_marker"],
                "retail_price_per_gal": round(chosen["retail_price"], 3),
                "gallons_purchased": round(gallons_bought, 2),
                "cost_usd": round(stop_cost, 2),
                "latitude": chosen["latitude"],
                "longitude": chosen["longitude"],
            })

    return {
        "fuel_stops": stops,
        "total_stops": len(stops),
        "total_gallons": round(total_gallons_needed, 2),
        "total_fuel_cost_usd": round(total_cost, 2),
        "assumptions": "Starts with full 50-gal tank (500 mi range @ 10 MPG).",
    }
