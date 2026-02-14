from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.utils.decorators import method_decorator
from django.views.decorators.cache import cache_page

from .serializers import RouteRequestSerializer
from .services import GeocodingService, RoutingService, FuelOptimizationService

from drf_spectacular.utils import extend_schema, OpenApiParameter
from drf_spectacular.types import OpenApiTypes

class RouteView(APIView):
    @extend_schema(
        parameters=[RouteRequestSerializer],
        responses={200: OpenApiTypes.OBJECT},
        description="Calculate optimal fuel stops along a route"
    )
    def get(self, request):
        serializer = RouteRequestSerializer(data=request.query_params)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        start_location = data['start_location']
        finish_location = data['finish_location']
        range_miles = data.get('range_miles', 500)
        mpg = data.get('mpg', 10)

        # 1. Geocode
        start_coords = GeocodingService.get_coordinates(start_location)
        finish_coords = GeocodingService.get_coordinates(finish_location)

        if not start_coords or not finish_coords:
            return Response({"error": "Could not geocode locations"}, status=status.HTTP_400_BAD_REQUEST)

        # 2. Get Route
        route_data = RoutingService.get_route(start_coords, finish_coords)
        if not route_data:
            return Response({"error": "No route found"}, status=status.HTTP_404_NOT_FOUND)

        # 3. Optimize Fuel Stops
        optimizer = FuelOptimizationService(
            start=start_coords,
            finish=finish_coords,
            range_miles=range_miles,
            mpg=mpg
        )
        stops, fuel_cost = optimizer.find_optimal_stops(route_data)
        
        if stops is None:
             return Response({
                "message": "Route exceeds vehicle range without reachable fueling stations.",
                "route": route_data
            }, status=status.HTTP_422_UNPROCESSABLE_ENTITY)

        return Response({
            "start": start_location,
            "finish": finish_location,
            "total_distance_miles": route_data['distance_miles'],
            "total_duration_minutes": route_data['duration_minutes'],
            "fuel_cost": round(fuel_cost, 2),
            "stops": stops,
            "route_geometry": route_data['geometry']
        })
