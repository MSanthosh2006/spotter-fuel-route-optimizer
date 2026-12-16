from urllib.parse import urlencode
from django.shortcuts import render
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from routing.services.optimizer import optimize_fuel_stops
from routing.services.ors_client import fetch_route
from routing.services.spatial import spatial_index


class OptimizeRouteAPIView(APIView):
    def get(self, request):
        start = request.query_params.get("start")
        end = request.query_params.get("end")
        return self._handle(request, start, end)

    def post(self, request):
        start = request.data.get("start")
        end = request.data.get("end")
        return self._handle(request, start, end)

    def _handle(self, request, start, end):
        if not start or not end:
            return Response(
                {"error": "Both 'start' and 'end' locations within the USA are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            route = fetch_route(start, end)
            corridor = spatial_index.get_corridor_stations(route["points"], buffer_miles=12.0)
            optimization = optimize_fuel_stops(route["total_miles"], corridor)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            return Response(
                {"error": f"Routing failed: {str(exc)}"},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        map_query = urlencode({"start": start, "end": end})
        map_url = request.build_absolute_uri(f"/api/route/map/?{map_query}")

        return Response(
            {
                "start": start,
                "end": end,
                "routing_provider": route.get("provider", "osrm"),
                "total_distance_miles": route["total_miles"],
                "estimated_drive_hours": route["duration_hours"],
                "map_url": map_url,
                **optimization,
                "route_geojson": {
                    "type": "LineString",
                    "coordinates": [[lon, lat] for lat, lon in route["points"]],
                },
            }
        )


def route_map_view(request):
    start = request.GET.get("start", "Austin, TX")
    end = request.GET.get("end", "Chicago, IL")
    error = None
    route = None
    optimization = None

    try:
        route = fetch_route(start, end)
        corridor = spatial_index.get_corridor_stations(route["points"], buffer_miles=12.0)
        optimization = optimize_fuel_stops(route["total_miles"], corridor)
    except Exception as exc:
        error = str(exc)

    return render(
        request,
        "routing/map.html",
        {
            "start": start,
            "end": end,
            "route": route,
            "optimization": optimization,
            "error": error,
        },
    )
