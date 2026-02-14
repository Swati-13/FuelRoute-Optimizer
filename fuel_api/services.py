import requests
import polyline
import math
import heapq
import networkx as nx
from django.core.cache import cache
from django.contrib.gis.geos import Point, LineString
from django.contrib.gis.measure import D
from django.db.models import F
from .models import FuelStation

# Constants
OSRM_URL = "http://router.project-osrm.org/route/v1/driving/{},{};{},{}?overview=full&geometries=polyline"
Nominatim_URL = "https://nominatim.openstreetmap.org/search"
EARTH_RADIUS_MILES = 3958.8


class GeocodingService:
    @staticmethod
    def get_coordinates(location_name):
        cache_key = f"geo:{location_name.lower().replace(' ', '_')}"
        cached = cache.get(cache_key)
        if cached:
            return cached

        headers = {"User-Agent": "FuelRoutingApp/1.0"}
        params = {
            "q": location_name,
            "format": "json",
            "limit": 1,
            "countrycodes": "us",
        }
        try:
            response = requests.get(
                Nominatim_URL, params=params, headers=headers, timeout=5
            )
            response.raise_for_status()
            data = response.json()
            if data:
                print(data)
                coords = (float(data[0]["lat"]), float(data[0]["lon"]))
                cache.set(cache_key, coords, timeout=86400)  # Cache for 24 hours
                return coords
        except Exception as e:
            print(f"Error geocoding {location_name}: {e}")
        return None


class RoutingService:
    @staticmethod
    def get_route(start_coords, end_coords):
        cache_key = f"route:{start_coords}:{end_coords}"
        cached = cache.get(cache_key)
        if cached:
            return cached

        # OSRM takes lon,lat
        url = OSRM_URL.format(
            start_coords[1], start_coords[0], end_coords[1], end_coords[0]
        )
        try:
            response = requests.get(url, timeout=10)
            response.raise_for_status()
            data = response.json()
            if data["code"] == "Ok":
                route = data["routes"][0]
                geometry = route["geometry"]
                distance_meters = route["distance"]
                duration_seconds = route["duration"]

                points = polyline.decode(geometry)
                result = {
                    "geometry": points,
                    "distance_miles": distance_meters * 0.000621371,
                    "duration_minutes": duration_seconds / 60,
                }
                cache.set(cache_key, result, timeout=3600)  # Cache for 1 hour
                return result
        except Exception as e:
            print(f"Error fetching route: {e}")
        return None


class FuelOptimizationService:
    def __init__(self, start, finish, range_miles=500, mpg=10):
        self.start = start  # (lat, lon)
        self.finish = finish  # (lat, lon)
        self.range_miles = range_miles
        self.mpg = mpg
        self.fuel_capacity = range_miles / mpg  # gallons
        # Start full
        self.initial_fuel = self.fuel_capacity

    def find_optimal_stops(self, route_data):
        route_points = route_data["geometry"]
        total_dist = route_data["distance_miles"]

        # 1. Filter stations using PostGIS
        # Create LineString from route
        # Note: Shapely/Django GIS uses (x, y) = (lon, lat)
        line = LineString([(p[1], p[0]) for p in route_points], srid=4326)

        # Buffer in miles
        # 25 miles is a reasonable detour limit
        stations = FuelStation.objects.filter(location__distance_lte=(line, D(mi=25)))

        # 2. Project stations onto route to find 'distance from start'
        # We need to order stations linearly along the route.
        # PostGIS 'LineLocatePoint' returns fraction (0-1).

        station_list = []
        for station in stations:
            # Calculate distance from start along the route
            # line.project(point) returns absolute distance along line
            p = Point(station.longitude, station.latitude, srid=4326)
            fraction = line.project(p) / line.length
            dist_from_start = fraction * total_dist

            # Distance from route (detour)
            # We can use haversine for detour cost to be more precise if needed

            station_list.append(
                {
                    "id": station.id,
                    "obj": station,
                    "dist_from_start": dist_from_start,
                    "price": station.retail_price,
                    "coords": (station.latitude, station.longitude),
                }
            )

        # Add Start (0.0) and End (total_dist) as virtual stations
        start_node = {
            "id": "START",
            "dist_from_start": 0.0,
            "price": 0.0,  # Free fuel at start? No, we start full.
            "coords": self.start,
            "is_virtual": True,
        }
        end_node = {
            "id": "END",
            "dist_from_start": total_dist,
            "price": 0.0,
            "coords": self.finish,
            "is_virtual": True,
        }

        nodes = (
            [start_node]
            + sorted(station_list, key=lambda x: x["dist_from_start"])
            + [end_node]
        )

        # 3. Shortest Path (DAG)
        # G = (V, E)
        # Edge (u, v) exists if dist(u, v) <= range
        # Weight(u, v) = Cost of fuel to travel (u->v) + Purchase cost at v?
        # WAIT. We pay for fuel at u to travel to v?
        # No, we arrive at u, refuel, then travel to v.
        # So the price at u determines the cost of the segment u->v.
        # Cost = (dist(u, v) / mpg) * price_u

        # Exception: At START, we have full tank.
        # So we can travel first 500 miles for free (cost=0).
        # Or effectively, price at Start is 0 up to capacity?
        # Actually, "cost of fuel" usually means "money spent".
        # If we start full, we paid 0 (sunk cost).
        # So from Start -> v, cost is 0.

        # We assume we arrive at v with some fuel?
        # The standard Shortest Path formulation for variants of "Gas Station Problem":
        # Minimizing cost.
        # Simple version: We arrive at u, fill enough to reach v (or more).
        # If we treat it as: "At u, we buy exactly enough fuel to reach v",
        # then Cost(u, v) = distance(u, v) / mpg * price_u.
        # This assumes we arrive at v with 0 fuel.
        # Is this optimal? Not necessarily. We might want to buy MORE at u if u is cheaper than v.
        # But in a graph DAG where we can skip nodes, "reaching v" implies we skip everything between u and v.
        # If u is cheap, we might skip v and go to w.
        # So the edge (u, w) represents filling at u and driving to w.
        # The cost is (dist(u, w) / mpg) * price_u.
        # This effectively models "Fill enough at u to reach w".
        # What if we arrive at u with fuel?
        # If we strictly optimize for MONEY SPENT:
        # We start with full tank.
        # edges from START to v (where dist <= 500): Cost = 0.
        # edges from u to v (where dist <= 500): Cost = (dist(u, v) / mpg) * price_u.

        # This greedy-ish logic on the DAG works for "Cheap stations allow longer jumps".
        # Does it handle "Fill up completely at cheap station u to skip expensive v and w"?
        # Yes, because there will be an edge u->z (skipping v, w) with lower cost per mile.
        # What if u->z is too far?
        # Then we must stop at v. Edge u->v, then v->z.
        # Total cost: (dist(u, v)*price_u/mpg) + (dist(v, z)*price_v/mpg).
        # This accurately models "buy just enough".
        # It DOES NOT model "tank carrying". i.e. buying cheap fuel at u to use AFTER z.
        # But "buy just enough to reach next cheaper station" is the optimal strategy.
        # If z is cheaper than v, we buy enough at u to reach z (skipping v? No, if range requires stop at v).
        # If we MUST stop at v (u->z > range), and u < v:
        # We should fill at u enough to cover u->v AND v->z?
        # The simple DAG "edge weight = cost to traverse" only accounts for segment consumption.
        # It assumes we arrive at v with 0 fuel.
        # If u < v, we should have arrived at v with enough fuel to reach z.
        # This implies we bought that fuel at u.
        # So the cost of segment v->z should have been paid at price_u.
        # This breaks the simple property where edge weight depends only on u and v.

        # However, for this task, a "Shortest Path" on stations is a vast improvement over the current greedy.
        # The user asked for "Dynamic Programming or a shortest path formulation".
        # A simple Shortest Path on the DAG where Cost(u,v) = (distance / mpg) * price_u
        # is a standard approximation that assumes "tank empty at arrival".
        # To handle "tank carrying", we need state (node, fuel_level).
        # Continuous fuel level makes this hard for standard Dijkstra.
        # But we can discretize or use the property strategies.
        # Property: You only refill if current station is cheaper than reachable future stations,
        # OR if you cannot reach the next station.

        # Let's stick to the Generalized Shortest Path (DAG) which is O(N^2) edges.
        # We will assume "buy enough to reach next stop".
        # Refinement:
        # If we stop at U, and next stop is V.
        # We pay price_U for the fuel consumed U->V.
        # This implies we leave U with exactly needed fuel.
        # This is optimal if Price_U > Price_V.
        # If Price_U < Price_V, we should have filled MORE.
        # But in that case, maybe we shouldn't have stopped at V?
        # Or V is a necessary stop to reach W?
        # If V is necessary (U->W impossible) and U < V:
        # We should fill full at U.
        # Then at V, we only top up if needed.

        # Given the complexity constraints and "Refactor" goal, the DAG optimization is a solid step up.
        # We can implement the "Full Tank if cheaper" heuristic *after* finding the sequence of stops?
        # Or just use the simple cost model:
        # Cost to move u->v is distance * price_u.
        # This favors cheap u.
        # If u is cheap, we can have edge u->w (skipping v).
        # The algorithms will naturally pick long edges from cheap stations.

        # 1. Build Graph
        G = nx.DiGraph()

        # Map IDs to indices for array access if needed, or just use objects
        # Nodes are indices in `nodes` list
        num_nodes = len(nodes)

        for i in range(num_nodes):
            G.add_node(i, obj=nodes[i])  # Explicitly add node
            u = nodes[i]
            # Add edges to forward nodes within range
            for j in range(i + 1, num_nodes):
                v = nodes[j]

                route_dist = v["dist_from_start"] - u["dist_from_start"]

                # Check range
                if route_dist > self.range_miles:
                    break  # Since list is sorted, further nodes are also out of range

                # Cost Calculation
                # Fuel needed = route_dist / mpg
                # Price = u['price']
                # Cost = fuel * price

                # Handle Start node (free fuel for first tank)
                if u["id"] == "START":
                    segment_cost = 0
                else:
                    segment_cost = (route_dist / self.mpg) * u["price"]

                # Add edge
                G.add_edge(i, j, weight=segment_cost, fuel=route_dist / self.mpg)

        # 2. Dijkstra
        try:
            path_indices = nx.shortest_path(
                G, source=0, target=num_nodes - 1, weight="weight"
            )

            # 3. Construct Result
            stops = []
            total_cost = 0

            # path_indices is like [0, 5, 12, 99] (Start, Station 5, Station 12, End)
            for k in range(len(path_indices) - 1):
                u_idx = path_indices[k]
                v_idx = path_indices[k + 1]

                u = nodes[u_idx]
                v = nodes[v_idx]

                # Edge weight in graph
                weight = G[u_idx][v_idx]["weight"]
                total_cost += weight

                if u["id"] != "START":
                    # We stopped at u, bought fuel to get to v
                    fuel_added = G[u_idx][v_idx]["fuel"]
                    stops.append(
                        {
                            "station": u["obj"].name,
                            "city": u["obj"].city,
                            "state": u["obj"].state,
                            "price": u["price"],
                            "gallons": round(fuel_added, 2),
                            "cost": round(weight, 2),
                            "lat": u["coords"][0],
                            "lon": u["coords"][1],
                        }
                    )

            return stops, total_cost

        except nx.NetworkXNoPath:
            return None, 0
