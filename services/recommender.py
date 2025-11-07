
# services/recommender.py
import googlemaps
import os
import math

gmaps = googlemaps.Client(key=os.getenv("ROUTES_API_KEY"))

def haversine(lat1, lon1, lat2, lon2):
    """Calculate distance between two coordinates in km"""
    R = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat/2)**2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon/2)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))
    return R * c

def parse_distance(d):
    """Extract km value from distance string"""
    if not d or "km" not in d:
        return float("inf")
    try:
        return float(d.replace(" km", "").strip())
    except:
        return float("inf")

def calculate_popularity_score(place):
    """
    Calculate a popularity score based on Google metrics:
    - Rating (0-5) → normalized to 0-30
    - User ratings count (proxy) → normalized to 0-40
    - Place type visibility → normalized to 0-30
    """
    rating = float(place.get("rating", 0)) or 0
    rating_score = (rating / 5.0) * 30  # Max 30 points
    
    # Use number of reviews as proxy for popularity
    # If reviews are available, more reviews = more popular
    review_count = len(place.get("reviews", [])) if "reviews" in place else 0
    review_score = min((review_count / 10) * 40, 40)  # Max 40 points, cap at 40
    
    # Type visibility bonus
    type_bonus = 30
    
    return rating_score + review_score + type_bonus

def recommend_places_google_style(places_list, user_lat, user_lng, preference=None, top_n=20):
    """
    Google-style sorting:
    1. Visibility/Popularity (reviews, ratings)
    2. Distance from user
    3. Relevance to search
    
    This is used for "Explore Mangalore" - shows what's popular and nearby
    """
    scored_places = []
    
    for place in places_list:
        if not place.get("lat") or not place.get("lng"):
            continue
            
        dist = haversine(user_lat, user_lng, place["lat"], place["lng"])
        
        # Distance score (closer is better, max 35 points)
        if dist < 1:
            distance_score = 35
        elif dist < 5:
            distance_score = 30
        elif dist < 10:
            distance_score = 20
        elif dist < 20:
            distance_score = 10
        else:
            distance_score = max(0, 10 - (dist - 20) / 10)
        
        # Popularity score
        popularity = calculate_popularity_score(place)
        
        # Rating score
        rating = float(place.get("rating", 0)) or 0
        
        # Combined score (like Google's algorithm)
        # 40% popularity/visibility, 30% distance, 30% rating
        total_score = (popularity * 0.35) + (distance_score * 0.35) + (rating * 6)
        
        scored_places.append({
            **place,
            "distance_km": dist,
            "score": total_score,
            "popularity": popularity,
            "distance_score": distance_score
        })
    
    # Sort by combined score
    scored_places.sort(key=lambda x: x["score"], reverse=True)
    
    return scored_places[:top_n]

def recommend_places_by_preference(places_list, preference_weight, user_lat, user_lng, travel_mode="DRIVE", top_n=20):
    """
    Personalized recommendations based on:
    1. User preferences + history (weight)
    2. Distance from user location
    3. Quality (rating)
    
    This is used for "Places to Visit" - shows personalized picks
    """
    scored_places = []
    
    for place in places_list:
        if not place.get("lat") or not place.get("lng"):
            continue
        
        place_type = place.get("type", "").lower()
        pref_score = preference_weight.get(place_type, 0)
        
        dist = haversine(user_lat, user_lng, place["lat"], place["lng"])
        
        # Distance penalty (closer is better)
        if dist < 2:
            distance_score = 50
        elif dist < 5:
            distance_score = 40
        elif dist < 10:
            distance_score = 30
        elif dist < 15:
            distance_score = 20
        else:
            distance_score = max(5, 20 - (dist - 15) / 5)
        
        # Rating score (5 stars = 25 points)
        rating = float(place.get("rating", 0)) or 0
        rating_score = (rating / 5.0) * 25
        
        # Combined: 50% preference, 30% distance, 20% rating
        total_score = (pref_score * 0.5) + (distance_score * 0.3) + (rating_score * 0.2)
        
        scored_places.append({
            **place,
            "distance_km": dist,
            "score": total_score,
            "pref_weight": pref_score
        })
    
    # Sort by combined score
    scored_places.sort(key=lambda x: x["score"], reverse=True)
    
    return scored_places[:top_n]

def recommend_places_nearby(places_list, user_lat, user_lng, radius_km=10, top_n=20):
    """
    Nearby places (Use Current Location):
    1. Distance (closest first)
    2. Rating
    3. Popularity
    
    Filters by radius first, then sorts
    """
    nearby = []
    
    for place in places_list:
        if not place.get("lat") or not place.get("lng"):
            continue
        
        dist = haversine(user_lat, user_lng, place["lat"], place["lng"])
        
        # Only include places within radius
        if dist > radius_km:
            continue
        
        rating = float(place.get("rating", 0)) or 0
        review_count = len(place.get("reviews", [])) if "reviews" in place else 0
        
        # Score: 50% distance (inverse), 40% rating, 10% popularity
        distance_factor = 1 / (1 + dist)  # Inverse: closer = higher
        rating_factor = rating / 5.0
        popularity_factor = min(review_count / 50, 1.0)
        
        total_score = (distance_factor * 50) + (rating_factor * 40) + (popularity_factor * 10)
        
        nearby.append({
            **place,
            "distance_km": dist,
            "score": total_score
        })
    
    # Sort by score
    nearby.sort(key=lambda x: x["score"], reverse=True)
    
    return nearby[:top_n]

def recommend_places(places_list, preference=None, top_n=10, user_location=None, custom_location="Mangalore", travel_mode="driving"):
    """
    Legacy function - kept for compatibility
    Now uses Google-style sorting
    """
    def parse_distance(d):
        if not d or "km" not in d:
            return float("inf")
        return float(d.replace(" km","").strip())

    origin = None
    if custom_location:
        try:
            geocode = gmaps.geocode(custom_location)
            if geocode:
                loc = geocode[0]["geometry"]["location"]
                origin = (loc["lat"], loc["lng"])
        except:
            origin = None
    elif user_location:
        origin = user_location

    # Fetch actual distances if origin available
    if origin:
        destinations = [(p.get("lat"), p.get("lng")) for p in places_list if p.get("lat") and p.get("lng")]
        if destinations:
            try:
                matrix = gmaps.distance_matrix(origins=[origin], destinations=destinations, mode=travel_mode)
                elements = matrix["rows"][0].get("elements", [])
                for i, elem in enumerate(elements):
                    if i < len(places_list) and elem.get("status") == "OK":
                        places_list[i]["distance"] = elem["distance"]["text"]
                        places_list[i]["duration"] = elem["duration"]["text"]
            except Exception as e:
                print("Distance matrix error:", e)

    # Sort by rating (Google-style)
    places_list.sort(key=lambda x: (-float(x.get("rating",0)), parse_distance(x.get("distance"))))

    return places_list[:top_n]