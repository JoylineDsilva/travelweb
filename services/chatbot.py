import os
import google.generativeai as genai
import requests
import re
from dotenv import load_dotenv
from models.user_model import User

load_dotenv()

# API keys
genai.configure(api_key=os.getenv("GEMINI_API_KEY"))
GOOGLE_PLACES_API_KEY = os.getenv("GOOGLE_MAPS_API_KEY")
ROUTES_API_KEY = os.getenv("ROUTES_API_KEY")

# Default location (Mangalore)
MANGALORE_LAT = 12.9141
MANGALORE_LNG = 74.8560

# City coordinates mapping
CITY_COORDINATES = {
    'mangalore': (12.9141, 74.8560),
    'mangaluru': (12.9141, 74.8560),
    'bangalore': (12.9716, 77.5946),
    'bengaluru': (12.9716, 77.5946),
    'mumbai': (19.0760, 72.8777),
    'delhi': (28.7041, 77.1025),
    'goa': (15.2993, 74.1240),
    'chennai': (13.0827, 80.2707),
    'hyderabad': (17.3850, 78.4867),
    'pune': (18.5204, 73.8567),
    'kolkata': (22.5726, 88.3639)
}

# Greetings and casual conversation
GREETINGS = {
    'hello': "Hello! 👋 I'm your travel assistant. Ask me about places, directions, or anything travel-related!",
    'hi': "Hi there! 🌍 Ready to explore? I can help you find places, get directions, and more!",
    'hey': "Hey! ✈️ Looking for great places? I'm here to help you discover amazing spots!",
    'good morning': "Good morning! ☀️ What would you like to explore today?",
    'good afternoon': "Good afternoon! 🌤️ Ready for some adventure?",
    'good evening': "Good evening! 🌆 Planning your evening? Let me help!",
}

FAREWELLS = {
    'bye': "Safe travels! 👋 Come back anytime!",
    'goodbye': "Goodbye! 🌟 Have an amazing journey!",
    'see you': "See you soon! 🗺️ Happy exploring!",
    'thanks': "You're welcome! 😊 Enjoy your travels!",
    'thank you': "Happy to help! ✨ Have a wonderful trip!",
}

def text_search_places(query, lat=None, lng=None, radius=20000):
    """Use Google Places Text Search to find relevant places"""
    try:
        url = "https://maps.googleapis.com/maps/api/place/textsearch/json"
        params = {
            "query": query,
            "key": GOOGLE_PLACES_API_KEY
        }
        
        # Add location bias if available
        if lat and lng:
            params["location"] = f"{lat},{lng}"
            params["radius"] = radius
        
        response = requests.get(url, params=params, timeout=10)
        data = response.json()
        
        if data.get("status") == "OK" and data.get("results"):
            places = []
            for place in data.get("results", [])[:8]:  # Limit to 8 results
                place_lat = place["geometry"]["location"]["lat"]
                place_lng = place["geometry"]["location"]["lng"]
                
                # Calculate distance if user location available
                distance = None
                if lat and lng:
                    distance = calculate_distance(lat, lng, place_lat, place_lng)
                
                travel_time = None
                if lat and lng:
                    travel_time = get_travel_time(lat, lng, place_lat, place_lng)
                
                places.append({
                    'name': place.get('name', 'Unknown'),
                    'rating': place.get('rating', 'N/A'),
                    'address': place.get('formatted_address', place.get('vicinity', 'Address not available')),
                    'distance': f"{distance} km" if distance else "N/A",
                    'travel_time': travel_time or "N/A",
                    'lat': place_lat,
                    'lng': place_lng,
                    'types': place.get('types', [])
                })
            
            return places
        else:
            print(f"Text search API error: {data.get('status')}")
            return []
            
    except Exception as e:
        print(f"Text search error: {e}")
        return []

def calculate_distance(lat1, lng1, lat2, lng2):
    """Calculate distance using Haversine formula"""
    from math import radians, sin, cos, sqrt, atan2
    
    R = 6371  # Earth's radius in km
    
    lat1, lng1, lat2, lng2 = map(radians, [lat1, lng1, lat2, lng2])
    dlat = lat2 - lat1
    dlng = lng2 - lng1
    
    a = sin(dlat/2)**2 + cos(lat1) * cos(lat2) * sin(dlng/2)**2
    c = 2 * atan2(sqrt(a), sqrt(1-a))
    distance = R * c
    
    return round(distance, 2)

def get_travel_time(user_lat, user_lng, place_lat, place_lng, mode='DRIVE'):
    """Get travel time using Google Routes API"""
    try:
        url = "https://routes.googleapis.com/directions/v2:computeRoutes"
        headers = {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": ROUTES_API_KEY,
            "X-Goog-FieldMask": "routes.duration"
        }
        body = {
            "origin": {"location": {"latLng": {"latitude": user_lat, "longitude": user_lng}}},
            "destination": {"location": {"latLng": {"latitude": place_lat, "longitude": place_lng}}},
            "travelMode": mode.upper()
        }
        
        response = requests.post(url, headers=headers, json=body, timeout=5)
        if response.status_code == 200:
            data = response.json()
            if "routes" in data and data["routes"]:
                duration_raw = data["routes"][0]["duration"]
                duration_sec = int(duration_raw.rstrip('s'))
                mins = duration_sec // 60
                
                if mins < 60:
                    return f"{mins} min"
                else:
                    hrs = mins // 60
                    mins = mins % 60
                    return f"{hrs}h {mins}min"
    except Exception as e:
        print(f"Travel time error: {e}")
    
    return None

def geocode_location(location_name):
    """Convert location name to coordinates"""
    try:
        url = "https://maps.googleapis.com/maps/api/geocode/json"
        params = {
            "address": location_name + ", India",
            "key": GOOGLE_PLACES_API_KEY
        }
        response = requests.get(url, params=params, timeout=5)
        data = response.json()
        
        if data["status"] == "OK" and data["results"]:
            location = data["results"][0]["geometry"]["location"]
            return location["lat"], location["lng"]
        
        # If geocoding fails, use our predefined coordinates
        location_lower = location_name.lower()
        if location_lower in CITY_COORDINATES:
            return CITY_COORDINATES[location_lower]
            
    except Exception as e:
        print(f"Geocoding error: {e}")
        location_lower = location_name.lower()
        if location_lower in CITY_COORDINATES:
            return CITY_COORDINATES[location_lower]
    
    return None, None

def format_places_response(places, query, location_type="near you"):
    """Format places in a nice readable way without ** formatting"""
    if not places:
        return f"I couldn't find any places for '{query}'. Try being more specific or check the spelling! 😊"
    
    if "near me" in query.lower() or "nearby" in query.lower():
        response = f"Here are places near you:\n\n"
    else:
        response = f"Here are places for '{query}':\n\n"
    
    for i, place in enumerate(places, 1):
        rating = place['rating']
        if rating != 'N/A' and str(rating).replace('.', '').isdigit():
            stars = "⭐" * min(5, int(float(rating)))
            rating_text = f"{rating} {stars}"
        else:
            rating_text = "No ratings"
            
        response += f"{i}. {place['name']}\n"
        response += f"   Rating: {rating_text}\n"
        response += f"   Distance: {place['distance']}\n"
        response += f"   Travel time: {place['travel_time']}\n"
        response += f"   Address: {place['address']}\n\n"
    
    response += "Tip: Ask me for directions or more details about any place!"
    return response

def detect_query_type(message):
    """Enhanced query type detection for location-based queries"""
    msg_lower = message.lower().strip()
    
    # Check greetings
    for greeting in GREETINGS.keys():
        if greeting in msg_lower:
            return 'greeting', greeting
    
    # Check farewells
    for farewell in FAREWELLS.keys():
        if farewell in msg_lower:
            return 'farewell', farewell
    
    # Check for help
    if any(word in msg_lower for word in ['help', 'what can you do']):
        return 'help', None
    
    # Check for "near me" queries
    near_me_patterns = [
        'near me',
        'nearby',
        'close to me',
        'around me',
        'near to me',
        'what is near me',
        'places near me'
    ]
    
    if any(pattern in msg_lower for pattern in near_me_patterns):
        # Extract the actual query (remove "near me" parts)
        query = re.sub(r'\b(near me|nearby|close to me|around me|near to me)\b', '', msg_lower).strip()
        if not query or query in ['what is', 'places', '']:
            query = "tourist places"  # Default for "what's near me"
        return 'near_me', query
    
    # Check for location-specific queries (e.g., "in mangalore", "at bangalore")
    location_patterns = [
        r'in\s+(\w+)',
        r'at\s+(\w+)',
        r'near\s+(\w+)',
        r'(\w+)\s+places',
    ]
    
    for pattern in location_patterns:
        match = re.search(pattern, msg_lower)
        if match:
            location = match.group(1).lower()
            if location in CITY_COORDINATES:
                # Extract the main query (remove location part)
                query = re.sub(pattern, '', msg_lower).strip()
                if not query:
                    query = "tourist places"  # Default for "places in mangalore"
                return 'location_specific', (query, location)
    
    # Check for distance queries
    distance_patterns = [
        r'how\s+far\s+is\s+(.+)',
        r'distance\s+to\s+(.+)',
        r'how\s+far\s+to\s+(.+)',
        r'how\s+long\s+to\s+(.+)',
    ]
    
    for pattern in distance_patterns:
        match = re.search(pattern, msg_lower)
        if match:
            return 'distance', match.group(1).strip()
    
    # Everything else is a general search query
    return 'search', message

def get_distance_response(place_query, user_lat, user_lng):
    """Handle distance queries"""
    if not (user_lat and user_lng):
        return "Please enable location access so I can calculate distances for you! 😊"
    
    # Search for the place first
    places = text_search_places(place_query, user_lat, user_lng, radius=50000)
    
    if not places:
        return f"I couldn't find '{place_query}'. Try being more specific! 🗺️"
    
    place = places[0]  # Take the first result
    
    distance = calculate_distance(user_lat, user_lng, place['lat'], place['lng'])
    travel_time = get_travel_time(user_lat, user_lng, place['lat'], place['lng'])
    
    response = f"Distance to {place['name']}\n\n"
    response += f"Distance: {distance} km\n"
    response += f"Travel time: {travel_time or 'Not available'}\n"
    response += f"Address: {place['address']}\n\n"
    
    # Add context
    if distance < 2:
        response += "Very close! You can walk there."
    elif distance < 10:
        response += "A short drive away."
    elif distance < 30:
        response += "Moderate distance - plan your trip."
    else:
        response += "Quite far - consider your travel plans."
    
    return response

def ask_gemini(user_message, lat=None, lng=None, email=None):
    """Main chatbot function with enhanced location handling"""
    
    # Clean the message
    user_message = user_message.strip()
    if not user_message:
        return "Hello! 👋 I'm your travel assistant. Ask me about places, directions, or anything travel-related! 🌍"
    
    # Detect query type
    query_type, data = detect_query_type(user_message)
    
    # Handle different query types
    if query_type == 'greeting':
        return GREETINGS[data]
    
    elif query_type == 'farewell':
        return FAREWELLS[data]
    
    elif query_type == 'help':
        return """How I can help you:

Find Places: 
   • Restaurants near me
   • Shopping malls in Mangalore 
   • Tourist places in Bangalore
   • Hotels nearby
   • ATM near me

Get Directions:
   • How far is airport from me
   • Distance to railway station
   • Travel time to beach

Popular Queries:
   • Best cafes in Mangalore
   • Temples near me 
   • Beaches to visit
   • Movie theaters nearby

Just ask me naturally! I'll find the best places for you! 😊"""
    
    elif query_type == 'distance':
        return get_distance_response(data, lat, lng)
    
    elif query_type == 'near_me':
        # User wants places near their current location
        if not (lat and lng):
            return "I need your location to find places near you. Please enable location access! 📍"
        
        query = data
        places = text_search_places(query, lat, lng, radius=10000)
        return format_places_response(places, query, "near you")
    
    elif query_type == 'location_specific':
        # User wants places in a specific city
        query, location = data
        target_lat, target_lng = geocode_location(location)
        
        if not target_lat:
            return f"Sorry, I couldn't find the location '{location}'. Please try with a different spelling! 🗺️"
        
        # Search in the target location
        places = text_search_places(f"{query} {location}", target_lat, target_lng, radius=20000)
        
        # Calculate distance from user if available
        user_distance = None
        if lat and lng:
            user_distance = calculate_distance(lat, lng, target_lat, target_lng)
        
        response = format_places_response(places, f"{query} in {location}", f"in {location}")
        
        # Add distance info if user is far from the search location
        if user_distance and user_distance > 10:
            response = f"Note: {location.title()} is {user_distance} km from your current location.\n\n" + response
        
        return response
    
    elif query_type == 'search':
        # General search - use user location if available, otherwise default to Mangalore
        search_lat, search_lng = (lat, lng) if (lat and lng) else (MANGALORE_LAT, MANGALORE_LNG)
        location_text = "near you" if (lat and lng) else "in Mangalore"
        
        places = text_search_places(user_message, search_lat, search_lng)
        return format_places_response(places, user_message, location_text)
    
    # Fallback
    return "I'm here to help you explore! 🌍 Try asking me about places, directions, or anything travel-related! 😊"