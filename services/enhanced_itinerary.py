from services.google_places_enhanced import GooglePlacesService, RoutesService
import random
from datetime import datetime, timedelta
import math

class SmartItineraryPlanner:
    def __init__(self, places_api_key, routes_api_key):
        self.places_service = GooglePlacesService(places_api_key)
        self.routes_service = RoutesService(routes_api_key)
        
        # Mangalore coordinates
        self.mangalore_center = (12.9141, 74.8560)
        
        # Budget configurations
        self.budget_levels = {
            "budget": {
                "hotel_price_range": (800, 2000),
                "meal_price_range": (200, 500),
                "activity_budget": (300, 800)
            },
            "moderate": {
                "hotel_price_range": (2000, 5000),
                "meal_price_range": (500, 1500),
                "activity_budget": (800, 2000)
            },
            "luxury": {
                "hotel_price_range": (5000, 15000),
                "meal_price_range": (1500, 4000),
                "activity_budget": (2000, 6000)
            }
        }
    
    def create_itinerary(self, total_budget, num_days, user_preferences, user_lat=None, user_lng=None):
        """Create complete itinerary based on budget and preferences"""
        start_time = datetime.now()
        
        # Use provided location or default to Mangalore center
        base_lat = user_lat or self.mangalore_center[0]
        base_lng = user_lng or self.mangalore_center[1]
        
        # Determine budget level
        budget_per_day = total_budget / num_days
        budget_level = self._get_budget_level(budget_per_day)
        
        print(f"🎯 Planning {num_days} day itinerary with {budget_level} budget (₹{total_budget})")
        
        # Get hotel recommendations
        hotel = self._find_hotels(base_lat, base_lng, budget_level, num_days)
        
        # Generate daily plans
        daily_plans = []
        for day in range(1, num_days + 1):
            day_plan = self._create_daily_plan(
                day, hotel['lat'], hotel['lng'], budget_level, 
                user_preferences, base_lat, base_lng
            )
            daily_plans.append(day_plan)
        
        # Calculate costs
        cost_breakdown = self._calculate_costs(hotel, daily_plans, num_days, budget_level)
        
        total_time = (datetime.now() - start_time).total_seconds()
        print(f"✅ Itinerary created in {total_time:.2f}s")
        
        return {
            "hotel": hotel,
            "daily_plans": daily_plans,
            "cost_breakdown": cost_breakdown,
            "budget_level": budget_level,
            "total_days": num_days,
            "total_budget": total_budget
        }
    
    def _get_budget_level(self, budget_per_day):
        """Determine budget level based on daily budget"""
        if budget_per_day < 1500:
            return "budget"
        elif budget_per_day < 4000:
            return "moderate"
        else:
            return "luxury"
    
    def _find_hotels(self, lat, lng, budget_level, num_days):
        """Find hotels based on budget level"""
        budget_range = self.budget_levels[budget_level]["hotel_price_range"]
        
        # Search for hotels
        hotels = self.places_service.nearby_search(
            lat, lng, 
            place_type='lodging',
            radius=5000
        )
        
        # Filter and rank hotels
        suitable_hotels = []
        for hotel in hotels[:10]:  # Consider top 10 results
            price_level = hotel.get('price_level', 2)
            estimated_price = self._estimate_hotel_price(price_level, budget_range)
            
            if estimated_price <= budget_range[1]:
                suitable_hotels.append({
                    'name': hotel['name'],
                    'rating': hotel.get('rating', 0),
                    'address': hotel.get('vicinity', 'Address not available'),
                    'lat': hotel['geometry']['location']['lat'],
                    'lng': hotel['geometry']['location']['lng'],
                    'price_level': price_level,
                    'estimated_price_per_night': estimated_price,
                    'total_stay_price': estimated_price * num_days,
                    'place_id': hotel['place_id'],
                    'popularity_score': hotel.get('popularity_score', 0)
                })
        
        # Sort by rating and popularity
        if suitable_hotels:
            suitable_hotels.sort(key=lambda x: (x['rating'], x['popularity_score']), reverse=True)
            return suitable_hotels[0]
        else:
            # Fallback hotel
            return {
                'name': 'Mangalore Comfort Stay',
                'rating': 3.8,
                'address': 'Central Mangalore',
                'lat': lat,
                'lng': lng,
                'estimated_price_per_night': budget_range[0],
                'total_stay_price': budget_range[0] * num_days,
                'place_id': 'fallback_hotel'
            }
    
    def _estimate_hotel_price(self, price_level, budget_range):
        """Estimate hotel price based on Google's price_level"""
        price_map = {
            0: budget_range[0],  # Free
            1: budget_range[0] + (budget_range[1] - budget_range[0]) * 0.25,  # Inexpensive
            2: budget_range[0] + (budget_range[1] - budget_range[0]) * 0.5,   # Moderate
            3: budget_range[0] + (budget_range[1] - budget_range[0]) * 0.75,  # Expensive
            4: budget_range[1]  # Very Expensive
        }
        return price_map.get(price_level, budget_range[0])
    
    def _create_daily_plan(self, day_num, hotel_lat, hotel_lng, budget_level, preferences, base_lat, base_lng):
        """Create detailed plan for a single day"""
        print(f"📅 Creating plan for Day {day_num}")
        
        day_plan = {
            "day": day_num,
            "date": (datetime.now() + timedelta(days=day_num-1)).strftime("%Y-%m-%d"),
            "schedule": []
        }
        
        current_lat, current_lng = hotel_lat, hotel_lng
        
        # Morning activities (8:00 AM - 12:00 PM)
        morning_activities = self._get_activities(
            current_lat, current_lng, preferences, 
            budget_level, "morning", day_num
        )
        
        if morning_activities:
            activity = morning_activities[0]
            day_plan["schedule"].append({
                "time": "08:00",
                "type": "breakfast",
                "name": f"Breakfast at Hotel",
                "duration": "1 hour"
            })
            
            day_plan["schedule"].append({
                "time": "09:00",
                "type": "activity",
                "name": activity['name'],
                "location": activity,
                "duration": "3 hours",
                "best_time": activity.get('best_time', 'Morning'),
                "travel_time": "15 mins from hotel"
            })
            current_lat, current_lng = activity['geometry']['location']['lat'], activity['geometry']['location']['lng']
        
        # Lunch (12:00 PM - 1:00 PM)
        lunch_places = self._find_restaurants(current_lat, current_lng, budget_level, "lunch")
        if lunch_places:
            lunch = lunch_places[0]
            day_plan["schedule"].append({
                "time": "12:00",
                "type": "lunch",
                "name": f"Lunch at {lunch['name']}",
                "location": lunch,
                "duration": "1 hour",
                "cuisine_type": self._get_cuisine_type(lunch.get('types', []))
            })
            current_lat, current_lng = lunch['geometry']['location']['lat'], lunch['geometry']['location']['lng']
        
        # Afternoon activities (1:00 PM - 5:00 PM)
        afternoon_activities = self._get_activities(
            current_lat, current_lng, preferences, 
            budget_level, "afternoon", day_num
        )
        
        if afternoon_activities:
            activity = afternoon_activities[0]
            day_plan["schedule"].append({
                "time": "13:00",
                "type": "activity",
                "name": activity['name'],
                "location": activity,
                "duration": "4 hours",
                "best_time": activity.get('best_time', 'Afternoon'),
                "travel_time": "10 mins from lunch"
            })
            current_lat, current_lng = activity['geometry']['location']['lat'], activity['geometry']['location']['lng']
        
        # Dinner (7:00 PM - 8:30 PM)
        dinner_places = self._find_restaurants(current_lat, current_lng, budget_level, "dinner")
        if dinner_places:
            dinner = dinner_places[0]
            day_plan["schedule"].append({
                "time": "19:00",
                "type": "dinner",
                "name": f"Dinner at {dinner['name']}",
                "location": dinner,
                "duration": "1.5 hours",
                "cuisine_type": self._get_cuisine_type(dinner.get('types', []))
            })
        
        # Evening activities (8:30 PM onwards) - for moderate/luxury budgets
        if budget_level in ["moderate", "luxury"]:
            evening_activities = self._get_activities(
                current_lat, current_lng, preferences, 
                budget_level, "evening", day_num
            )
            if evening_activities:
                activity = evening_activities[0]
                day_plan["schedule"].append({
                    "time": "20:30",
                    "type": "activity",
                    "name": activity['name'],
                    "location": activity,
                    "duration": "2 hours",
                    "best_time": activity.get('best_time', 'Evening')
                })
        
        return day_plan
    
    def _get_activities(self, lat, lng, preferences, budget_level, time_of_day, day_num):
        """Get activities based on preferences and time of day"""
        activities = []
        
        # Convert preferences to search queries
        search_queries = self._preferences_to_queries(preferences, time_of_day, day_num)
        
        for query in search_queries[:3]:  # Limit to 3 queries
            found_activities = self.places_service.text_search(
                query, lat, lng, radius=10000
            )
            activities.extend(found_activities)
        
        # Remove duplicates and sort by rating
        unique_activities = {}
        for activity in activities:
            if activity['place_id'] not in unique_activities:
                unique_activities[activity['place_id']] = activity
        
        sorted_activities = sorted(
            unique_activities.values(), 
            key=lambda x: x.get('popularity_score', 0), 
            reverse=True
        )
        
        return sorted_activities[:4]  # Return top 4 activities
    
    def _preferences_to_queries(self, preferences, time_of_day, day_num):
        """Convert user preferences to search queries"""
        queries = []
        
        # Map preferences to search terms
        preference_map = {
            'beach': ['beach', 'seaside', 'coast'],
            'temple': ['temple', 'hindu temple', 'church', 'mosque'],
            'park': ['park', 'garden', 'nature'],
            'shopping': ['shopping mall', 'market', 'bazaar'],
            'restaurant': ['restaurant', 'food', 'cuisine'],
            'adventure': ['adventure park', 'water sports', 'trekking'],
            'historical': ['historical place', 'monument', 'fort'],
            'museum': ['museum', 'art gallery', 'exhibition']
        }
        
        for pref in preferences:
            if pref in preference_map:
                queries.extend(preference_map[pref])
            else:
                queries.append(pref)
        
        # Add time-specific queries
        if time_of_day == "morning":
            queries.extend(["sunrise point", "morning walk", "yoga center"])
        elif time_of_day == "evening":
            queries.extend(["sunset point", "night market", "evening walk"])
        
        # Ensure variety across days
        if day_num % 2 == 0:
            queries.extend(["cultural", "traditional"])
        else:
            queries.extend(["modern", "contemporary"])
        
        return list(set(queries))  # Remove duplicates
    
    def _find_restaurants(self, lat, lng, budget_level, meal_type):
        """Find restaurants based on budget and meal type"""
        price_level_map = {
            "budget": [1, 2],      # Inexpensive to Moderate
            "moderate": [2, 3],    # Moderate to Expensive
            "luxury": [3, 4]       # Expensive to Very Expensive
        }
        
        restaurants = self.places_service.nearby_search(
            lat, lng, 
            place_type='restaurant',
            radius=2000
        )
        
        # Filter by price level and sort by rating
        suitable_restaurants = []
        for restaurant in restaurants:
            price_level = restaurant.get('price_level', 2)
            if price_level in price_level_map[budget_level]:
                suitable_restaurants.append(restaurant)
        
        suitable_restaurants.sort(key=lambda x: x.get('rating', 0), reverse=True)
        return suitable_restaurants[:3]
    
    def _get_cuisine_type(self, types):
        """Extract cuisine type from place types"""
        cuisine_keywords = ['restaurant', 'food', 'cafe', 'bakery', 'bar']
        for t in types:
            if any(keyword in t for keyword in cuisine_keywords):
                return t.replace('_', ' ').title()
        return "Local Cuisine"
    
    def _calculate_costs(self, hotel, daily_plans, num_days, budget_level):
        """Calculate detailed cost breakdown"""
        hotel_cost = hotel['total_stay_price']
        
        # Estimate meal costs
        meal_budget = self.budget_levels[budget_level]["meal_price_range"]
        avg_meal_cost = sum(meal_budget) / 2
        estimated_meals = avg_meal_cost * 3 * num_days  # 3 meals per day
        
        # Estimate activity costs
        activity_budget = self.budget_levels[budget_level]["activity_budget"]
        avg_activity_cost = sum(activity_budget) / 2
        estimated_activities = avg_activity_cost * 2 * num_days  # 2 main activities per day
        
        # Estimate transportation
        transport_cost = 500 * num_days  # Rough estimate
        
        total_estimated = hotel_cost + estimated_meals + estimated_activities + transport_cost
        
        return {
            "hotel": hotel_cost,
            "meals": estimated_meals,
            "activities": estimated_activities,
            "transportation": transport_cost,
            "total": total_estimated,
            "budget_per_day": total_estimated / num_days
        }