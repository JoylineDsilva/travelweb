import requests
import math
from datetime import datetime, timedelta
import time

class GooglePlacesService:
    def __init__(self, api_key):
        self.api_key = api_key
        self.base_url = "https://maps.googleapis.com/maps/api/place"
        
    def nearby_search(self, lat, lng, radius=5000, place_type=None, keyword=None):
        """Enhanced nearby search with proper error handling"""
        url = f"{self.base_url}/nearbysearch/json"
        params = {
            'location': f"{lat},{lng}",
            'radius': radius,
            'key': self.api_key
        }
        
        if place_type:
            params['type'] = place_type
        if keyword:
            params['keyword'] = keyword
            
        try:
            response = requests.get(url, params=params, timeout=10)
            data = response.json()
            
            if data['status'] == 'OK':
                return self._enhance_places_data(data['results'])
            else:
                print(f"Places API Error: {data['status']}")
                return []
                
        except Exception as e:
            print(f"Error in nearby_search: {e}")
            return []
    
    def place_details(self, place_id):
        """Get detailed place information"""
        url = f"{self.base_url}/details/json"
        params = {
            'place_id': place_id,
            'fields': 'name,rating,formatted_address,geometry,photos,types,opening_hours,website,formatted_phone_number,price_level,reviews,user_ratings_total',
            'key': self.api_key
        }
        
        try:
            response = requests.get(url, params=params, timeout=10)
            data = response.json()
            return data.get('result', {})
        except Exception as e:
            print(f"Error in place_details: {e}")
            return {}
    
    def text_search(self, query, lat=None, lng=None, radius=10000):
        """Text-based place search"""
        url = f"{self.base_url}/textsearch/json"
        params = {
            'query': query,
            'key': self.api_key
        }
        
        if lat and lng:
            params['location'] = f"{lat},{lng}"
            params['radius'] = radius
            
        try:
            response = requests.get(url, params=params, timeout=10)
            data = response.json()
            return self._enhance_places_data(data.get('results', []))
        except Exception as e:
            print(f"Error in text_search: {e}")
            return []
    
    def _enhance_places_data(self, places):
        """Add additional calculated fields to places data"""
        enhanced_places = []
        for place in places:
            enhanced_place = place.copy()
            
            # Calculate popularity score
            rating = place.get('rating', 0)
            user_ratings_total = place.get('user_ratings_total', 0)
            enhanced_place['popularity_score'] = self._calculate_popularity_score(rating, user_ratings_total)
            
            # Categorize place
            enhanced_place['category'] = self._categorize_place(place.get('types', []))
            
            # Best time to visit
            enhanced_place['best_time'] = self._suggest_best_time(place.get('types', []))
            
            enhanced_places.append(enhanced_place)
            
        return enhanced_places
    
    def _calculate_popularity_score(self, rating, user_ratings_total):
        """Calculate a popularity score based on rating and number of reviews"""
        if user_ratings_total == 0:
            return rating * 10
        
        # Normalize based on rating and review count
        base_score = rating * 20
        review_bonus = min(math.log(user_ratings_total + 1) * 5, 30)
        return base_score + review_bonus
    
    def _categorize_place(self, types):
        """Categorize place based on Google types"""
        categories = {
            'beach': ['beach', 'natural_feature'],
            'temple': ['hindu_temple', 'church', 'mosque', 'place_of_worship'],
            'park': ['park', 'tourist_attraction'],
            'museum': ['museum', 'art_gallery'],
            'shopping': ['shopping_mall', 'department_store'],
            'restaurant': ['restaurant', 'food', 'cafe', 'bakery'],
            'adventure': ['amusement_park', 'aquarium', 'zoo'],
            'historical': ['historical_landmark', 'monument']
        }
        
        for category, type_list in categories.items():
            if any(t in types for t in type_list):
                return category
        return 'general'
    
    def _suggest_best_time(self, types):
        """Suggest best time to visit based on place type"""
        type_str = ' '.join(types)
        
        if any(t in type_str for t in ['beach', 'park', 'natural_feature']):
            return "Morning (6-10 AM) or Evening (4-7 PM) to avoid heat"
        elif any(t in type_str for t in ['temple', 'church', 'place_of_worship']):
            return "Morning (7-11 AM) for prayers and peaceful atmosphere"
        elif any(t in type_str for t in ['restaurant', 'food', 'cafe']):
            return "Lunch (12-2 PM) or Dinner (7-10 PM)"
        elif any(t in type_str for t in ['shopping_mall', 'store']):
            return "Afternoon (2-6 PM) to avoid crowds"
        elif any(t in type_str for t in ['museum', 'art_gallery']):
            return "Morning (10 AM-12 PM) for fewer visitors"
        else:
            return "Daytime (9 AM-5 PM)"

class RoutesService:
    def __init__(self, api_key):
        self.api_key = api_key
        
    def calculate_route(self, origin_lat, origin_lng, dest_lat, dest_lng, mode='driving'):
        """Calculate route with distance and time"""
        url = "https://maps.googleapis.com/maps/api/distancematrix/json"
        params = {
            'origins': f"{origin_lat},{origin_lng}",
            'destinations': f"{dest_lat},{dest_lng}",
            'mode': mode,
            'key': self.api_key
        }
        
        try:
            response = requests.get(url, params=params, timeout=10)
            data = response.json()
            
            if data['status'] == 'OK' and data['rows'][0]['elements'][0]['status'] == 'OK':
                element = data['rows'][0]['elements'][0]
                return {
                    'distance': element['distance']['text'],
                    'duration': element['duration']['text'],
                    'distance_meters': element['distance']['value'],
                    'duration_seconds': element['duration']['value']
                }
            return {'distance': 'N/A', 'duration': 'N/A', 'distance_meters': 0, 'duration_seconds': 0}
            
        except Exception as e:
            print(f"Error in calculate_route: {e}")
            return {'distance': 'N/A', 'duration': 'N/A', 'distance_meters': 0, 'duration_seconds': 0}
    
    def optimize_route(self, waypoints, origin_lat, origin_lng):
        """Optimize route order for minimal travel time"""
        if len(waypoints) <= 1:
            return waypoints
            
        # Simple optimization: sort by distance from origin
        waypoints_with_dist = []
        for wp in waypoints:
            dist = self._haversine(origin_lat, origin_lng, wp['lat'], wp['lng'])
            waypoints_with_dist.append((wp, dist))
        
        waypoints_with_dist.sort(key=lambda x: x[1])
        return [wp for wp, dist in waypoints_with_dist]
    
    def _haversine(self, lat1, lon1, lat2, lon2):
        """Calculate great-circle distance between two points"""
        R = 6371000  # Earth radius in meters
        phi1 = math.radians(lat1)
        phi2 = math.radians(lat2)
        delta_phi = math.radians(lat2 - lat1)
        delta_lambda = math.radians(lon2 - lon1)
        
        a = math.sin(delta_phi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(delta_lambda/2)**2
        c = 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))
        
        return R * c