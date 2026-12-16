from django.urls import path
from routing.views import OptimizeRouteAPIView, route_map_view

urlpatterns = [
    path("route/", OptimizeRouteAPIView.as_view(), name="optimize-route"),
    path("route/map/", route_map_view, name="route-map"),
]
