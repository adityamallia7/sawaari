"""
maps_helper.py - adds real maps to the cab booking system.

Replaces the old fixed "Airport + 10 destinations" menu with:
  1. Any pickup and destination the user types (searched on OpenStreetMap)
  2. Real road distance and travel time (OSRM routing)
  3. A map with the route drawn on it, opened in the browser (Folium)

All three services are FREE and need NO API key.
Rule for the free servers: about 1 request per second, demo use only. Fine for this project.

Install once:   pip install requests folium
"""

import html
import os
import webbrowser

import folium
import requests

# Nominatim (the place search) requires an app name in every request, or it blocks you.
HEADERS = {"User-Agent": "Sawaari-cab-demo/1.0 (student project)"}
CITY_HINT = "Kochi, Kerala"  # added to searches so "Lulu Mall" finds the Kochi one first


def search_place(query):
    """Search OpenStreetMap for a place. Returns up to 5 (lat, lon, full_name) results."""
    response = requests.get(
        "https://nominatim.openstreetmap.org/search",
        params={"q": query, "format": "json", "limit": 5, "countrycodes": "in"},
        headers=HEADERS,
        timeout=10,
    )
    response.raise_for_status()  # turns HTTP errors (e.g. 403, 500) into a Python exception
    return [(float(p["lat"]), float(p["lon"]), p["display_name"]) for p in response.json()]


def choose_place(prompt):
    """Ask the user for a place, show matches, let them pick one. Loops until a valid choice."""
    while True:
        query = input(prompt).strip()
        if not query:
            continue
        try:
            # Try "<query>, Kochi, Kerala" first, then the plain query (e.g. for other cities).
            results = search_place(f"{query}, {CITY_HINT}") or search_place(query)
        except requests.RequestException:
            print("Could not reach the map service. Check your internet and try again.")
            continue

        if not results:
            print("No place found with that name. Try a different spelling or a nearby landmark.")
            continue

        print()
        for i, (_, _, name) in enumerate(results, start=1):
            print(f"  {i}. {name[:95]}")
        choice = input(f"Select 1-{len(results)} (or press Enter to search again): ").strip()
        if choice.isdigit() and 1 <= int(choice) <= len(results):
            return results[int(choice) - 1]


def get_route(pickup, drop):
    """Ask OSRM for the driving route. Returns (distance_km, duration_min, list_of_points)."""
    # OSRM wants longitude FIRST, then latitude (the opposite of most maps). Easy mistake.
    url = (
        "https://router.project-osrm.org/route/v1/driving/"
        f"{pickup[1]},{pickup[0]};{drop[1]},{drop[0]}"
    )
    response = requests.get(url, params={"overview": "full", "geometries": "geojson"},
                            headers=HEADERS, timeout=15)
    response.raise_for_status()
    data = response.json()
    if data.get("code") != "Ok" or not data.get("routes"):
        raise ValueError("No road route found between these two places.")

    route = data["routes"][0]
    km = route["distance"] / 1000          # OSRM gives metres
    minutes = route["duration"] / 60       # OSRM gives seconds
    points = [(lat, lon) for lon, lat in route["geometry"]["coordinates"]]  # flip back to (lat, lon)
    return km, minutes, points


def build_map(pickup, drop, points, km, minutes):
    """Draw pickup, drop and the route on a map and return it (used by the web app and show_map)."""
    # Background map pictures ("tiles"). OpenStreetMap's own servers and CARTO block maps
    # opened as a local file, so we use Esri's street map and satellite tiles (no API key).
    # show=False keeps the satellite layer hidden until you pick it in the layer switcher;
    # without it, every layer is drawn at once and the last one covers the others.
    m = folium.Map(location=pickup[:2], zoom_start=12, tiles=None, max_zoom=19)
    esri = "https://server.arcgisonline.com/ArcGIS/rest/services/{}/MapServer/tile/{{z}}/{{y}}/{{x}}"
    # max_native_zoom = deepest zoom Esri actually has pictures for in India.
    # Zooming past it enlarges those pictures instead of showing "Map data not yet available".
    folium.TileLayer(esri.format("World_Street_Map"), attr="Tiles &copy; Esri",
                     name="Street map", show=True, max_native_zoom=17, max_zoom=19).add_to(m)
    folium.TileLayer(esri.format("World_Imagery"), attr="Tiles &copy; Esri, Maxar, Earthstar Geographics",
                     name="Satellite", show=False, max_native_zoom=18, max_zoom=19).add_to(m)
    folium.Marker(pickup[:2], tooltip="Pickup", popup=html.escape(pickup[2]),
                  icon=folium.Icon(color="green", icon="play")).add_to(m)
    folium.Marker(drop[:2], tooltip="Destination", popup=html.escape(drop[2]),
                  icon=folium.Icon(color="red", icon="flag")).add_to(m)
    folium.PolyLine(points, weight=5, opacity=0.8,
                    tooltip=f"{km:.1f} km · about {minutes:.0f} min").add_to(m)
    folium.LayerControl().add_to(m)  # the switcher for Street map / Satellite
    m.fit_bounds(points)  # zoom so the whole route is visible
    return m


def show_map(pickup, drop, points, km, minutes, filename="route_map.html"):
    """Console version: build the map, save it as an HTML file, open it in the browser."""
    m = build_map(pickup, drop, points, km, minutes)
    m.save(filename)
    webbrowser.open("file://" + os.path.abspath(filename))


def plan_trip():
    """
    The one function your booking code calls.
    Returns (pickup_name, destination_name, distance_km), the same values the old menu produced.
    """
    print("\n------ Plan your trip ------")
    while True:
        pickup = choose_place("Enter pickup location: ")
        drop = choose_place("Enter destination: ")
        try:
            km, minutes, points = get_route(pickup, drop)
            break
        except (requests.RequestException, ValueError) as e:
            print(f"Route error: {e} Please try again.\n")

    show_map(pickup, drop, points, km, minutes)
    print(f"\nRoute: {km:.1f} km, about {minutes:.0f} minutes (map opened in your browser)\n")

    short = lambda place: place[2].split(",")[0][:60]  # "Lulu Mall, Edappally, ..." -> "Lulu Mall"
    return short(pickup), short(drop), round(km, 1)


if __name__ == "__main__":
    # Run "python maps_helper.py" to test the maps part on its own, without MySQL.
    p, d, dist = plan_trip()
    print("Pickup:", p, "| Destination:", d, "| Distance:", dist, "km | Fare at Rs 10/km:", dist * 10)
