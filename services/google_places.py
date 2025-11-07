
import os
import requests
import time
from config import GOOGLE_API_KEY, ROUTES_API_KEY

# Center of Mangalore
MANGALORE_LAT = 12.9141
MANGALORE_LNG = 74.8560

SUPPORTED_TYPES = [
    "restaurant", "cafe", "mosque", "hindu_temple", "church",
    "lodging", "park", "atm", "bank", "hospital", "school", "shopping_mall"
]

NORMALIZE_MAP = {
    "temples": "hindu_temple",
    "churches": "church",
    "mosques": "mosque",
    "parks": "park",
    "hotels": "lodging",
    "mall": "shopping_mall",
    "malls": "shopping_mall"
}

SCATTERED_TYPES = ["museum", "tourist_attraction", "beach", "historical place"]


def get_nearby_places(place_type="restaurant", lat=None, lng=None, radius=20000):
    """
    Fetch ALL places for a given type/keyword, biased by the user's location.
    Uses Text Search for:
      - scattered categories (museum, beach, etc.)
      - exact names or custom types (like "PA College of Engineering")
    Deduplicates results by place_id.
    """
    place_type_lower = place_type.lower()
    place_type = NORMALIZE_MAP.get(place_type_lower, place_type_lower)

    # Fallback to Mangalore if no location is provided
    if lat is None or lng is None:
        lat, lng = MANGALORE_LAT, MANGALORE_LNG

    # Decide when to use Text Search vs. Nearby Search
    use_text_search = (
        place_type_lower in SCATTERED_TYPES
        or place_type_lower not in SUPPORTED_TYPES  # Treat any unrecognized type as a custom text search
    )

    all_results = []

    if use_text_search:
        # Text search for specific names or scattered categories
        url = "https://maps.googleapis.com/maps/api/place/textsearch/json"
        
        # --- FIX ---
        # The query is now just the place type. The location is passed as a separate
        # parameter to bias the search results around the user's coordinates.
        params = {
            "query": place_type,
            "location": f"{lat},{lng}",
            "radius": radius,
            "key": GOOGLE_API_KEY
        }

        while True:
            response = requests.get(url, params=params)
            if response.status_code != 200:
                print("Google Places API Error:", response.status_code, response.text)
                break
            data = response.json()
            all_results.extend(data.get("results", []))
            next_page_token = data.get("next_page_token")
            if not next_page_token:
                break
            time.sleep(2.5)
            # Subsequent requests for the next page
            params = {"pagetoken": next_page_token, "key": GOOGLE_API_KEY}

    else:
        # Nearby search for supported generic types
        url = "https://maps.googleapis.com/maps/api/place/nearbysearch/json"
        params = {
            "location": f"{lat},{lng}",
            "radius": radius,
            "key": GOOGLE_API_KEY,
            "type": place_type_lower # Use the official Google type
        }

        while True:
            response = requests.get(url, params=params)
            if response.status_code != 200:
                print("Google Places API Error:", response.status_code, response.text)
                break
            data = response.json()
            all_results.extend(data.get("results", []))
            next_page_token = data.get("next_page_token")
            if not next_page_token:
                break
            time.sleep(2.5)
            params = {"pagetoken": next_page_token, "key": GOOGLE_API_KEY}

    # Deduplicate by place_id
    seen = set()
    unique_results = []
    for r in all_results:
        if r["place_id"] not in seen:
            seen.add(r["place_id"])
            unique_results.append(r)

    return {"results": unique_results}


def get_place_details(place_id):
    """ Fetch details (ratings, reviews, website, etc.) """
    url = "https://maps.googleapis.com/maps/api/place/details/json"
    params = {
        "place_id": place_id,
        "fields": "name,rating,formatted_address,geometry,reviews,website",
        "key": GOOGLE_API_KEY
    }
    response = requests.get(url, params=params)
    return response.json()


def get_distance_and_time_routes(user_lat, user_lng, place_lat, place_lng, mode="DRIVE"):
    if abs(user_lat - place_lat) < 0.00001 and abs(user_lng - place_lng) < 0.00001:
        return {"distance": "0.0 km", "duration": "0 min"}

    url = "https://routes.googleapis.com/directions/v2:computeRoutes"
    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": ROUTES_API_KEY,
        "X-Goog-FieldMask": "routes.distanceMeters,routes.duration"
    }
    body = {
        "origin": {"location": {"latLng": {"latitude": user_lat, "longitude": user_lng}}},
        "destination": {"location": {"latLng": {"latitude": place_lat, "longitude": place_lng}}},
        "travelMode": mode.upper()
    }

    try:
        response = requests.post(url, headers=headers, json=body)
        if response.status_code != 200:
            print(f"Google Routes API Error: {response.status_code}", response.text)
            return {"distance": "N/A", "duration": "N/A"}

        data = response.json()
        if "routes" not in data or not data["routes"]:
            return {"distance": "No path", "duration": "N/A"}

        route = data["routes"][0]
        distance_km = round(route["distanceMeters"] / 1000, 2)
        duration_raw = route["duration"]
        duration_sec = int(duration_raw.rstrip('s'))
        mins, sec = divmod(duration_sec, 60)
        hrs, mins = divmod(mins, 60)

        duration_str = ""
        if hrs > 0:
            duration_str += f"{hrs} hr "
        if mins > 0:
            duration_str += f"{mins} min"
        if hrs == 0 and mins == 0:
            duration_str = f"{sec} sec" if sec > 0 else "0 min"

        return {"distance": f"{distance_km} km", "duration": duration_str.strip()}

    except Exception as e:
        print("Routes API Parsing Error:", e)
