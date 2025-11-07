# app.py
from flask import Flask, render_template, request, redirect, jsonify, url_for, session, flash
from models.user_model import User
from database.mongo_connection import get_db
from models.feedback_model import save_feedback, get_all_feedback
from services.google_places import (
    get_nearby_places, get_place_details, get_distance_and_time_routes,
    MANGALORE_LAT, MANGALORE_LNG, SUPPORTED_TYPES, NORMALIZE_MAP, SCATTERED_TYPES
)
from services.recommender import (
    recommend_places_google_style,
    recommend_places_by_preference, 
    recommend_places_nearby
)
from services.gemini_wikipedia import get_place_summary_with_gemini
import wikipediaapi
import math
import requests
from services.chatbot import ask_gemini
from config import GOOGLE_API_KEY
import os
from werkzeug.utils import secure_filename
from datetime import datetime, timedelta
from google.cloud.firestore import SERVER_TIMESTAMP
from flask import render_template, request, jsonify, send_file, session
from reportlab.lib.pagesizes import letter, A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, PageBreak, Image
from reportlab.lib.units import inch
from datetime import datetime, timedelta
import json
import io
from google.cloud.firestore import SERVER_TIMESTAMP

db = get_db()
wiki_wiki = wikipediaapi.Wikipedia(
    language='en',
    user_agent="TravelAssistantApp/1.0 (joyline@example.com)"
)

app = Flask(__name__)
app.secret_key = "supersecretkey123"
# Accept both with/without trailing slashes everywhere
app.url_map.strict_slashes = False

UPLOAD_FOLDER = 'static/uploads'
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# ------------------- HOME -------------------
@app.route("/")
def home():
    if 'user' in session:
        # If first-time user without preferences, direct them to the form
        try:
            existing_prefs = User.get_preferences(session['email'])
            if not existing_prefs:
                flash("Tell us what you like so we can recommend better.", "info")
                return redirect(url_for('preferences'))
        except Exception:
            pass
        return render_template(
            "index.html",
            name=session['user'],
            email=session['email'],
            user_image_url=session.get('user_image_url'),
            google_maps_api_key=GOOGLE_API_KEY
        )
    else:
        return redirect(url_for('login'))

# ------------------- FEEDBACK -------------------
@app.route("/feedback", methods=["GET", "POST"])
def feedback():
    if 'user' not in session:
        flash("Please login to give or view feedback.", "error")
        return redirect(url_for('login'))
    
    if request.method == "POST":
        username = session['user']
        location = request.form.get("location")
        feedback_text = request.form.get("feedback")
        save_feedback(username, location, feedback_text)
        return redirect("/feedback")
    
    feedbacks = get_all_feedback()
    return render_template("feedback.html", feedbacks=feedbacks)

# ------------------- NEW ROUTE: PLACE-SPECIFIC FEEDBACK -------------------
@app.route("/place/<place_id>/feedback", methods=["POST"])
def place_feedback(place_id):
    if 'user' not in session:
        return jsonify({"error": "Please login to submit feedback"}), 401
    
    try:
        data = request.get_json()
        username = session['user']
        feedback_text = data.get("feedback", "").strip()
        
        if not feedback_text:
            return jsonify({"error": "Feedback cannot be empty"}), 400
        
        # Save feedback to Firestore with place_id
        feedback_collection = db.collection("place_feedbacks")
        feedback_doc = {
            "place_id": place_id,
            "username": username,
            "feedback": feedback_text,
            "timestamp": SERVER_TIMESTAMP
        }
        feedback_collection.add(feedback_doc)
        
        return jsonify({
            "success": True,
            "feedback": {
                "username": username,
                "text": feedback_text
            }
        })
    except Exception as e:
        print("Error saving place feedback:", e)
        import traceback
        traceback.print_exc()
        return jsonify({"error": f"Failed to save feedback: {str(e)}"}), 500

# ------------------- NEW ROUTE: GET PLACE-SPECIFIC FEEDBACK -------------------
@app.route("/place/<place_id>/feedbacks", methods=["GET"])
def get_place_feedbacks(place_id):
    if 'user' not in session:
        return jsonify({"error": "Please login"}), 401
    
    try:
        feedback_collection = db.collection("place_feedbacks")
        docs = feedback_collection.where("place_id", "==", place_id).stream()
        
        feedbacks = []
        for doc in docs:
            data = doc.to_dict()
            feedbacks.append({
                "username": data.get("username", "Anonymous"),
                "text": data.get("feedback", ""),
                "timestamp": data.get("timestamp")
            })
        
        # Sort by timestamp (newest first) - handle None timestamps
        feedbacks.sort(key=lambda x: x.get("timestamp") or datetime.min, reverse=True)
        
        return jsonify({"feedbacks": feedbacks})
    except Exception as e:
        print("Error fetching place feedbacks:", e)
        import traceback
        traceback.print_exc()
        return jsonify({"feedbacks": []})

# ------------------- HELPER: GEOCODE -------------------
def geocode_location(location_name):
    """Convert custom location name to lat/lng using Google Geocoding API"""
    try:
        url = f"https://maps.googleapis.com/maps/api/geocode/json"
        params = {"address": location_name, "key": GOOGLE_API_KEY}
        resp = requests.get(url, params=params)
        data = resp.json()
        if data["status"] == "OK" and data["results"]:
            coords = data["results"][0]["geometry"]["location"]
            return coords["lat"], coords["lng"]
    except Exception as e:
        print("Geocoding error:", e)
    return MANGALORE_LAT, MANGALORE_LNG  # fallback

# =============== UPDATED: /places route ===============
@app.route("/places", methods=["GET", "POST"])
def places():
    if 'user' not in session:
        flash("Please login to explore places.", "error")
        return redirect(url_for('login'))
    
    if request.method == "GET":
        return render_template(
            "places.html",
            places=[],
            recommended=[],
            place_type=None,
            preference=None,
            mangalore_lat=MANGALORE_LAT,
            mangalore_lng=MANGALORE_LNG,
            google_maps_api_key=GOOGLE_API_KEY
        )
    
    if request.is_json:
        data = request.get_json()
    else:
        data = request.form
    
    # Get search location
    search_lat = data.get("lat")
    search_lng = data.get("lng")
    if not (search_lat and search_lng):
        search_lat, search_lng = MANGALORE_LAT, MANGALORE_LNG
    
    search_location = (float(search_lat), float(search_lng))
    
    # Get user location for distance calculation
    user_lat = data.get("user_lat")
    user_lng = data.get("user_lng")
    if user_lat and user_lng and user_lat != 'null':
        distance_origin_location = (float(user_lat), float(user_lng))
    else:
        distance_origin_location = search_location
    
    place_type = data.get("type") or data.get("place_type")
    preference = data.get("preference")  # "closest" or "rating"
    travel_mode = data.get("travel_mode", "DRIVE")
    
    # Handle custom place type
    if place_type == "custom":
        custom_type = data.get("custom_place_type")
        if custom_type and custom_type.strip():
            place_type = custom_type.strip().lower()
    
    # Fetch all nearby places
    results = get_nearby_places(
        place_type=place_type,
        lat=search_location[0],
        lng=search_location[1],
        radius=20000
    )
    
    places_with_distance = []
    seen_ids = set()
    
    for place in results.get("results", []):
        place_id = place["place_id"]
        if place_id in seen_ids:
            continue
        seen_ids.add(place_id)
        
        name = place.get("name", "Unknown")
        rating = place.get("rating", 0)
        location = place["geometry"]["location"]
        
        distance_info = get_distance_and_time_routes(
            user_lat=distance_origin_location[0],
            user_lng=distance_origin_location[1],
            place_lat=location["lat"],
            place_lng=location["lng"],
            mode=travel_mode
        )

        if not distance_info or not isinstance(distance_info, dict):
            distance_info = {"distance": "N/A", "duration": "N/A"}
        
        places_with_distance.append({
            "name": name,
            "rating": rating,
            "distance": distance_info.get("distance", "N/A"),
            "duration": distance_info.get("duration", "N/A"),
            "place_id": place_id,
            "type": place_type,
            "lat": location["lat"],
            "lng": location["lng"],
            "reviews": place.get("reviews", [])  # Include reviews for scoring
        })
    
    # Record search history
    try:
        if place_type:
            User.add_history_entry(session['email'], {
                "place_type": place_type,
                "lat": search_location[0],
                "lng": search_location[1],
                "source": "places"
            })
    except Exception as e:
        print("History recording failed:", e)
    
    # Sort using Google-style algorithm (popularity + distance + rating)
    # NOT by user preference, just by relevance
    recommended = recommend_places_google_style(
        places_with_distance,
        user_lat=distance_origin_location[0],
        user_lng=distance_origin_location[1],
        preference=preference,
        top_n=20
    )
    
    if request.is_json:
        return jsonify({"places": places_with_distance, "recommended": recommended})
    
    return render_template(
        "places.html",
        places=places_with_distance,
        recommended=recommended,
        place_type=place_type,
        preference=preference,
        mangalore_lat=MANGALORE_LAT,
        mangalore_lng=MANGALORE_LNG,
        google_maps_api_key=GOOGLE_API_KEY
    )

# ------------------- NEARBY MEDICAL PLACES -------------------
@app.route("/nearby_medical_places", methods=["POST"])
def nearby_medical_places():
    """Get nearby medical places for the map view"""
    if 'user' not in session:
        return jsonify({"error": "Please login first"}), 401
    
    data = request.get_json()
    lat = float(data.get("lat", MANGALORE_LAT))
    lng = float(data.get("lng", MANGALORE_LNG))
    place_type = data.get("place_type", "hospital")
    
    results = get_nearby_places(
        place_type=place_type,
        lat=lat,
        lng=lng,
        radius=5000
    )
    
    places_list = []
    for place in results.get("results", []):
        location = place["geometry"]["location"]
        places_list.append({
            "name": place.get("name", "Unknown"),
            "rating": place.get("rating", 0),
            "address": place.get("vicinity", "Address not available"),
            "place_id": place["place_id"],
            "lat": location["lat"],
            "lng": location["lng"]
        })
    
    try:
        User.add_history_entry(session['email'], {
            "place_type": place_type,
            "lat": lat,
            "lng": lng,
            "source": "nearby_medical_places"
        })
    except Exception as e:
        print("History recording failed:", e)
    
    return jsonify({"places": places_list})

# ------------------- WIKIPEDIA INFORMATION (NOW USING GEMINI) -------------------
@app.route("/wikipedia_info", methods=["POST"])
def wikipedia_info():
    """Get Wikipedia-style information for a place using Gemini"""
    if 'user' not in session:
        return jsonify({"error": "Please login first"}), 401
    
    data = request.get_json()
    place_name = data.get("place_name", "")
    
    if not place_name:
        return jsonify({"summary": "No information available.", "url": ""})
    
    try:
        # Use Gemini instead of Wikipedia
        summary = get_place_summary_with_gemini(place_name)
        
        return jsonify({
            "summary": summary,
            "url": ""  # No Wikipedia URL since we're using Gemini
        })
    except Exception as e:
        print("Gemini Wikipedia error:", e)
        return jsonify({"summary": "Error fetching information.", "url": ""})

# ------------------- PLACE REVIEWS -------------------
@app.route("/place_reviews", methods=["POST"])
def place_reviews():
    """Get detailed reviews for a place"""
    if 'user' not in session:
        return jsonify({"error": "Please login first"}), 401
    
    data = request.get_json()
    place_id = data.get("place_id", "")
    
    if not place_id:
        return jsonify({"reviews": []})
    
    try:
        details = get_place_details(place_id)
        place_info = details.get("result", {})
        reviews = place_info.get("reviews", [])
        
        limited_reviews = reviews[:5]
        
        return jsonify({"reviews": limited_reviews})
    except Exception as e:
        print("Reviews error:", e)
        return jsonify({"reviews": []})

# ------------------- PLACE DETAILS (NOW USING GEMINI) -------------------
@app.route("/place/<place_id>")
def place_details(place_id):
    if 'user' not in session:
        flash("Please login to view place details.", "error")
        return redirect(url_for('login'))
    
    details = get_place_details(place_id)
    place_info = details.get("result", {})
    name = place_info.get("name", "")
    
    # Use Gemini for Wikipedia-style summary instead of actual Wikipedia
    wiki_summary = get_place_summary_with_gemini(name, place_info)
    
    return render_template(
        "place_details.html",
        details=place_info,
        wiki_summary=wiki_summary,
        wiki_url=None,  # Remove Wikipedia URL since we're using Gemini
        festivals=[],
        place_id=place_id
    )

# ------------------- PREFERENCES -------------------
@app.route('/preferences', methods=['GET', 'POST'])
def preferences():
    if 'user' not in session:
        flash("Please login to manage preferences.", "error")
        return redirect(url_for('login'))

    categories = [
        'restaurant', 'cafe', 'beach', 'park', 'hindu_temple', 'church', 'mosque',
        'museum', 'shopping_mall', 'lodging', 'tourist_attraction'
    ]

    if request.method == 'POST':
        selected = request.form.getlist('preferences')
        custom_raw = request.form.get('custom_preferences', '')
        if custom_raw:
            for token in custom_raw.replace('\n', ',').split(','):
                token = token.strip()
                if token:
                    selected.append(token)

        seen = set()
        normalized = []
        for p in selected:
            key = (p or '').strip().lower()
            key = NORMALIZE_MAP.get(key, key)
            if key and key not in seen:
                seen.add(key)
                normalized.append(key)

        User.save_preferences(session['email'], normalized)
        flash('Preferences saved successfully.', 'success')
        return redirect(url_for('preferences'))

    existing = []
    try:
        existing = User.get_preferences(session['email'])
    except Exception:
        existing = []

    return render_template('preferences.html', categories=categories, existing=existing)

# ------------------- HISTORY -------------------
@app.route('/history')
def history():
    if 'user' not in session:
        flash("Please login to view history.", "error")
        return redirect(url_for('login'))

    try:
        recent = User.get_history(session['email'], limit=50)
        counts = User.get_history_counts(session['email'])
    except Exception:
        recent, counts = [], {}

    return render_template('history.html', recent=recent, counts=counts)

# =============== UPDATED: /places_to_visit route ===============
@app.route('/places_to_visit', methods=['GET', 'POST'])
def places_to_visit():
    if 'user' not in session:
        return jsonify({"error": "Please login first"}), 401

    data = request.get_json() if request.method == 'POST' else request.args
    data = data or {}
    lat = float(data.get('lat') or MANGALORE_LAT)
    lng = float(data.get('lng') or MANGALORE_LNG)
    travel_mode = (data.get('travel_mode', 'DRIVE') or 'DRIVE').upper()
    if travel_mode not in {"DRIVE", "WALK", "BICYCLE", "TWO_WHEELER"}:
        travel_mode = "WALK"

    # Get user preferences and history for weighting
    prefs = User.get_preferences(session['email'])
    counts = User.get_history_counts(session['email'])

    # Build preference weight dictionary
    weight = {}
    for p in prefs:
        weight[p] = weight.get(p, 0) + 5  # Base weight for preferences
    for k, v in counts.items():
        weight[k] = weight.get(k, 0) + int(v)  # Add historical weight

    # Get candidate types
    candidate_types = set(list(SUPPORTED_TYPES) + list(SCATTERED_TYPES) + list(NORMALIZE_MAP.keys()))
    scored_types = [(t, w) for t, w in weight.items() if t in candidate_types and w > 0]
    
    if not scored_types:
        # Fallback to common types if no preferences
        scored_types = [("restaurant", 1), ("cafe", 1), ("park", 1), ("tourist_attraction", 1)]

    scored_types.sort(key=lambda x: x[1], reverse=True)
    top_types = [t for t, _ in scored_types[:5]]  # Get top 5 types

    # Fetch places for top types
    combined = []
    seen_ids = set()
    
    for t in top_types:
        result = get_nearby_places(place_type=t, lat=lat, lng=lng, radius=15000)
        for place in result.get('results', [])[:20]:
            pid = place['place_id']
            if pid in seen_ids:
                continue
            seen_ids.add(pid)
            
            loc = place['geometry']['location']
            distance_info = get_distance_and_time_routes(
                user_lat=lat,
                user_lng=lng,
                place_lat=loc['lat'],
                place_lng=loc['lng'],
                mode=travel_mode
            )

            if not distance_info or not isinstance(distance_info, dict):
                distance_info = {"distance": "N/A", "duration": "N/A"}

            combined.append({
                "name": place.get('name', 'Unknown'),
                "rating": place.get('rating', 0),
                "distance": distance_info.get("distance", "N/A"),
                "duration": distance_info.get("duration", "N/A"),
                "place_id": pid,
                "type": t,
                "lat": loc['lat'],
                "lng": loc['lng'],
                "reviews": place.get("reviews", [])
            })

    # Sort using preference + distance algorithm
    top_results = recommend_places_by_preference(
        combined,
        preference_weight=weight,
        user_lat=lat,
        user_lng=lng,
        travel_mode=travel_mode,
        top_n=25
    )

    return jsonify({
        "recommended": top_results,
        "types": top_types
    })

# ------------------- SIGNUP -------------------
@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        name = request.form['name']
        email = request.form['email']
        password = request.form['password']
        
        existing_user = User.find_by_email(email)
        if existing_user:
            flash("Email already registered. Please login.", "error")
            return redirect(url_for('login'))
        
        new_user = User(name, email, password)
        new_user.save_to_db()
        flash("Signup successful! Please login.", "success")
        return redirect(url_for('login'))
    
    return render_template('signup.html')

# ------------------- LOGIN -------------------
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']
        
        user = User.find_by_email(email)
        if user and User.check_password(user['password'], password):
            session['user'] = user['name']
            session['email'] = user['email']
            session['user_image_url'] = user.get('user_image_url', None)
            try:
                prefs = User.get_preferences(user['email'])
            except Exception:
                prefs = []
            if not prefs:
                flash('Help us personalize your experience by selecting your interests.', 'info')
                return redirect(url_for('preferences'))
            return redirect(url_for('home'))
        else:
            flash("Invalid email or password.", "error")
            return redirect(url_for('login'))
    
    return render_template('login.html')

# ------------------- PROFILE -------------------
@app.route('/profile')
def profile():
    if 'user' in session:
        try:
            existing = User.get_preferences(session['email'])
        except Exception:
            existing = []
        return render_template(
            'profile.html',
            name=session['user'],
            email=session['email'],
            user_image_url=session.get('user_image_url'),
            preferences=existing
        )
    else:
        flash("You need to login first.", "error")
        return redirect(url_for('login'))

# ------------------- UPLOAD PROFILE PICTURE -------------------
@app.route('/upload_profile_picture', methods=['POST'])
def upload_profile_picture():
    if 'user' not in session:
        flash("You need to login to upload a picture.", "error")
        return redirect(url_for('login'))
    
    if 'profile_picture' not in request.files:
        flash('No file part', 'error')
        return redirect(url_for('profile'))
    
    file = request.files['profile_picture']
    if file.filename == '':
        flash('No selected file', 'error')
        return redirect(url_for('profile'))
    
    if file and allowed_file(file.filename):
        filename = secure_filename(file.filename)
        user_email_prefix = session['email'].split('@')[0]
        unique_filename = f"{user_email_prefix}_{filename}"
        
        file_path = os.path.join(app.config['UPLOAD_FOLDER'], unique_filename)
        file.save(file_path)
        image_url = url_for('static', filename=f'uploads/{unique_filename}')
        
        users_collection = db.collection('users')
        try:
            docs = users_collection.where('email', '==', session['email']).get()
            
            if docs:
                doc_id = docs[0].id
                users_collection.document(doc_id).update({
                    'user_image_url': image_url
                })
                session['user_image_url'] = image_url
                session.modified = True
                flash('Profile picture updated successfully!', 'success')
            else:
                flash('User not found in database.', 'error')
        except Exception as e:
            print("Firestore update error:", e)
            flash('Error updating profile picture in database.', 'error')
    else:
        flash('Invalid file type. Allowed types are png, jpg, jpeg, gif.', 'error')
    
    return redirect(url_for('profile'))

# ------------------- LOGOUT -------------------
@app.route('/logout')
def logout():
    session.clear()
    flash("You have been logged out.", "logout")
    return redirect(url_for('login'))

# ------------------- ENHANCED CHATBOT -------------------
@app.route("/chatbot", methods=["POST"])
def chatbot():
    """Enhanced chatbot route using the new NLP system"""
    if 'user' not in session:
        return jsonify({"error": "Please login to use the chatbot"}), 401
    
    data = request.get_json() or {}
    user_message = data.get("message", "").strip()
    
    if not user_message:
        return jsonify({"reply": "Please type a message to get started! 👋"})
    
    # Get user location if available
    lat = data.get("lat")
    lng = data.get("lng")
    email = session.get('email')
    
    try:
        # Convert string coordinates to float if they exist
        user_lat = float(lat) if lat and lat != 'null' else None
        user_lng = float(lng) if lng and lng != 'null' else None
        
        # Use the enhanced chatbot function with proper coordinates
        bot_reply = ask_gemini(user_message, user_lat, user_lng, email)
        return jsonify({"reply": bot_reply})
    except Exception as e:
        print(f"Chatbot error: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({"reply": "I'm having trouble processing your request. Please try again! 🤔"})

# ------------------- DISTANCE INFO -------------------
@app.route("/distance_info", methods=["POST"])
def distance_info():
    data = request.json
    user_lat = data.get("user_lat")
    user_lng = data.get("user_lng")
    place_lat = data.get("place_lat")
    place_lng = data.get("place_lng")
    mode = data.get("mode", "DRIVE")
    
    if not all([user_lat, user_lng, place_lat, place_lng]):
        return jsonify({"distance": "N/A", "duration": "N/A"})
    
    distance_data = get_distance_and_time_routes(
        float(user_lat), float(user_lng),
        float(place_lat), float(place_lng),
        mode=mode
    )
    
    if not distance_data or not isinstance(distance_data, dict):
        distance_data = {"distance": "N/A", "duration": "N/A"}
    
    return jsonify({
        "distance": distance_data.get("distance", "N/A"),
        "duration": distance_data.get("duration", "N/A")
    })

# ==================== ENHANCED TRIP PLANNING ROUTES ====================
@app.route('/trip_planner', methods=['GET'])
def trip_planner():
    """Trip planner page"""
    if 'user' not in session:
        flash("Please login to plan a trip.", "error")
        return redirect(url_for('login'))
    
    return render_template('trip_planner.html')

@app.route('/generate_itinerary', methods=['POST'])
def generate_itinerary():
    """Generate detailed itinerary"""
    if 'user' not in session:
        return jsonify({"error": "Please login"}), 401
    
    try:
        data = request.get_json()
        budget = int(data.get('budget', 0))
        days = int(data.get('days', 1))
        preferences = data.get('preferences', [])
        user_lat = float(data.get('lat', MANGALORE_LAT))
        user_lng = float(data.get('lng', MANGALORE_LNG))
        
        # Validate inputs
        if budget < 500:
            return jsonify({"error": "Minimum budget is ₹500"}), 400
        
        if days < 1 or days > 30:
            return jsonify({"error": "Number of days must be between 1 and 30"}), 400
        
        if not preferences:
            return jsonify({"error": "Please select at least one preference"}), 400
        
        itinerary = generate_trip_itinerary(budget, days, preferences, user_lat, user_lng)
        
        # Save to database
        try:
            users_ref = db.collection('users')
            user_docs = users_ref.where('email', '==', session['email']).get()
            
            if user_docs:
                user_doc = user_docs[0]
                trips_ref = user_doc.reference.collection('trip_plans')
                
                trip_data = {
                    'budget': budget,
                    'days': days,
                    'preferences': preferences,
                    'itinerary': itinerary,
                    'created_at': datetime.now(),
                    'user_email': session['email'],
                    'user_name': session['user']
                }
                trip_ref = trips_ref.add(trip_data)
                currentTripId = trip_ref[1].id
            else:
                currentTripId = None
        except Exception as e:
            print(f"Error saving trip: {e}")
            currentTripId = None
        
        return jsonify({
            "success": True, 
            "itinerary": itinerary,
            "trip_id": currentTripId
        })
        
    except Exception as e:
        print(f"Error generating itinerary: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500

def generate_trip_itinerary(budget, days, preferences, lat=MANGALORE_LAT, lng=MANGALORE_LNG):
    """Generate complete trip itinerary with intelligent time scheduling"""
    
    # Budget allocation
    total_budget = budget
    hotel_budget = (total_budget * 0.35)  # 35% for hotels
    meals_budget = (total_budget * 0.25)  # 25% for meals
    activities_budget = (total_budget * 0.40)  # 40% for activities
    
    daily_budget = total_budget / days
    
    # Get hotel
    hotel = find_best_hotel(hotel_budget, lat, lng, days)
    
    # Get restaurants
    restaurants = get_best_restaurants(meals_budget, days, lat, lng)
    
    # Get attractions based on preferences - ONLY MANGALORE
    attractions = get_attractions_by_preferences(preferences, activities_budget, lat, lng, days)
    
    itinerary = {
        "budget": total_budget,
        "days": days,
        "budget_breakdown": {
            "hotel": hotel_budget,
            "meals": meals_budget,
            "activities": activities_budget
        },
        "hotel": hotel,
        "daily_plans": []
    }
    
    # Create day-by-day plans
    for day in range(1, days + 1):
        day_plan = generate_day_plan(day, days, attractions, restaurants, lat, lng, daily_budget, preferences)
        itinerary["daily_plans"].append(day_plan)
    
    return itinerary

def find_best_hotel(budget, lat, lng, days):
    """Find best hotel within budget with enhanced search"""
    try:
        url = "https://maps.googleapis.com/maps/api/place/nearbysearch/json"
        params = {
            "location": f"{lat},{lng}",
            "radius": 15000,  # Increased radius
            "type": "lodging",
            "key": GOOGLE_API_KEY
        }
        
        response = requests.get(url, params=params)
        data = response.json()
        
        hotels = []
        for place in data.get("results", [])[:15]:  # More results
            details = get_place_details(place["place_id"])
            place_info = details.get("result", {})
            
            # Enhanced price estimation
            rating = place.get("rating", 3)
            price_level = place.get("price_level", 2)
            
            # Better price estimation based on price_level and rating
            price_multipliers = {0: 500, 1: 1000, 2: 2000, 3: 4000, 4: 8000}
            base_price = price_multipliers.get(price_level, 2000)
            estimated_price = base_price + (rating * 200)  # Better formula
            
            total_stay_price = estimated_price * days
            
            if total_stay_price <= budget:
                hotels.append({
                    "name": place.get("name", "Unknown"),
                    "rating": rating,
                    "address": place.get("vicinity", ""),
                    "estimated_price_per_night": estimated_price,
                    "total_stay_price": total_stay_price,
                    "place_id": place["place_id"],
                    "lat": place["geometry"]["location"]["lat"],
                    "lng": place["geometry"]["location"]["lng"],
                    "phone": place_info.get("formatted_phone_number", "N/A"),
                    "website": place_info.get("website", ""),
                    "user_ratings_total": place.get("user_ratings_total", 0)
                })
        
        if hotels:
            # Sort by rating and number of reviews
            hotels.sort(key=lambda x: (x["rating"], x["user_ratings_total"]), reverse=True)
            return hotels[0]
        
        # Fallback hotel with budget-friendly pricing
        return {
            "name": "Budget Stay Mangalore",
            "rating": 3.5,
            "address": "Central Mangalore Area",
            "estimated_price_per_night": budget / days,
            "total_stay_price": budget,
            "lat": lat,
            "lng": lng,
            "phone": "N/A",
            "website": ""
        }
    except Exception as e:
        print(f"Hotel search error: {e}")
        return None

def get_best_restaurants(budget, days, lat, lng):
    """Get restaurants for each meal"""
    try:
        restaurants_data = {
            "breakfast": [],
            "lunch": [],
            "dinner": []
        }
        
        for meal_type in restaurants_data.keys():
            url = "https://maps.googleapis.com/maps/api/place/textsearch/json"
            params = {
                "query": f"{meal_type} restaurant in Mangalore",
                "location": f"{lat},{lng}",
                "radius": 15000,
                "key": GOOGLE_API_KEY
            }
            
            response = requests.get(url, params=params)
            data = response.json()
            
            for place in data.get("results", [])[:8]:
                details = get_place_details(place["place_id"])
                place_info = details.get("result", {})
                
                restaurant = {
                    "name": place.get("name", "Unknown"),
                    "rating": place.get("rating", 0),
                    "address": place.get("formatted_address", place.get("vicinity", "")),
                    "lat": place["geometry"]["location"]["lat"],
                    "lng": place["geometry"]["location"]["lng"],
                    "place_id": place["place_id"],
                    "type": place.get("types", []),
                    "phone": place_info.get("formatted_phone_number", ""),
                    "website": place_info.get("website", "")
                }
                restaurants_data[meal_type].append(restaurant)
        
        return restaurants_data
    except Exception as e:
        print(f"Restaurant search error: {e}")
        return {"breakfast": [], "lunch": [], "dinner": []}

def get_attractions_by_preferences(preferences, budget, lat, lng, days):
    """Get attractions based on user preferences with intelligent filtering - ONLY MANGALORE"""
    try:
        attractions = []
        
        if not preferences:
            preferences = ["tourist_attraction", "beach", "museum", "park", "shopping_mall"]
        
        attractions_per_day = max(2, 10 // days)  # Adjust based on days
        
        for pref in preferences:
            normalized_pref = NORMALIZE_MAP.get(pref.lower(), pref.lower())
            
            results = get_nearby_places(
                place_type=normalized_pref,
                lat=lat,
                lng=lng,
                radius=25000  # Larger radius for more options
            )
            
            for place in results.get("results", [])[:attractions_per_day * 2]:  # Get more options
                details = get_place_details(place["place_id"])
                place_info = details.get("result", {})
                
                # Calculate popularity score
                rating = place.get("rating", 0)
                user_ratings_total = place.get("user_ratings_total", 0)
                popularity_score = rating * math.log(user_ratings_total + 1)
                
                # Get optimal time for this place type
                optimal_time = get_optimal_visit_time(pref)
                
                attraction = {
                    "name": place.get("name", "Unknown"),
                    "rating": rating,
                    "address": place.get("vicinity", ""),
                    "lat": place["geometry"]["location"]["lat"],
                    "lng": place["geometry"]["location"]["lng"],
                    "place_id": place["place_id"],
                    "type": pref,
                    "opening_hours": place_info.get("opening_hours", {}),
                    "phone": place_info.get("formatted_phone_number", ""),
                    "website": place_info.get("website", ""),
                    "best_time": get_best_visit_time(pref),
                    "optimal_time": optimal_time,  # Add optimal time for scheduling
                    "popularity_score": popularity_score,
                    "user_ratings_total": user_ratings_total
                }
                attractions.append(attraction)
        
        # Sort by popularity and rating
        attractions.sort(key=lambda x: (x["popularity_score"], x["rating"]), reverse=True)
        return attractions[:attractions_per_day * days]  # Return enough for all days
        
    except Exception as e:
        print(f"Attractions search error: {e}")
        return []
@app.route('/download_itinerary_direct', methods=['POST'])
def download_itinerary_direct():
    """Direct PDF download without trip ID"""
    if 'user' not in session:
        return jsonify({"error": "Please login"}), 401
    
    try:
        data = request.get_json()
        itinerary_data = data.get('itinerary')
        user_name = data.get('user_name', session.get('user', 'Traveler'))
        
        if not itinerary_data:
            return jsonify({"error": "No itinerary data"}), 400
        
        # Create trip data structure
        trip_data = {
            'itinerary': itinerary_data,
            'user_name': user_name,
            'created_at': datetime.now()
        }
        
        pdf_buffer = generate_pdf_itinerary(trip_data, user_name)
        
        return send_file(
            pdf_buffer,
            mimetype='application/pdf',
            as_attachment=True,
            download_name=f"mangalore_trip_plan_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
        )
        
    except Exception as e:
        print(f"Direct PDF download error: {e}")
        return jsonify({"error": str(e)}), 500
def get_best_visit_time(place_type):
    """Get intelligent best time to visit based on place type"""
    time_recommendations = {
        "beach": "5:00 PM - 7:00 PM (Perfect for sunset views)",
        "temple": "6:00 AM - 9:00 AM (Morning prayers, peaceful atmosphere)",
        "museum": "10:00 AM - 1:00 PM (Avoid crowds, best lighting)",
        "park": "6:00 AM - 8:00 AM (Morning walk) or 5:00 PM - 7:00 PM (Evening stroll)",
        "shopping_mall": "11:00 AM - 2:00 PM (Avoid weekend rush)",
        "restaurant": "Lunch: 1:00 PM - 2:30 PM, Dinner: 7:30 PM - 9:30 PM",
        "tourist_attraction": "9:00 AM - 11:00 AM (Beat the crowds)",
        "hindu_temple": "6:00 AM - 9:00 AM (Morning rituals)",
        "church": "8:00 AM - 10:00 AM (Morning mass)",
        "mosque": "5:00 AM - 7:00 AM (Morning prayers)",
        "cafe": "3:00 PM - 5:00 PM (Evening coffee break)",
        "zoo": "8:00 AM - 11:00 AM (Animals most active)",
        "garden": "6:00 AM - 8:00 AM (Morning freshness)",
        "viewpoint": "5:30 PM - 6:30 PM (Sunset views)",
        "market": "7:00 AM - 10:00 AM (Fresh produce) or 5:00 PM - 8:00 PM (Evening market)",
        "waterfall": "10:00 AM - 3:00 PM (Best water flow)",
        "adventure": "9:00 AM - 12:00 PM (Cooler temperatures)",
        "historical": "10:00 AM - 4:00 PM (Guided tours available)"
    }
    return time_recommendations.get(place_type.lower(), "9:00 AM - 5:00 PM")

def get_optimal_visit_time(place_type):
    """Get optimal start time for scheduling based on place type"""
    optimal_times = {
        "beach": "5:00 PM",
        "temple": "7:00 AM", 
        "museum": "10:00 AM",
        "park": "6:00 AM",  # Morning preference
        "shopping_mall": "11:00 AM",
        "restaurant": "1:00 PM",  # Lunch time
        "tourist_attraction": "9:00 AM",
        "hindu_temple": "7:00 AM",
        "church": "8:00 AM",
        "mosque": "6:00 AM",
        "cafe": "4:00 PM",
        "zoo": "9:00 AM",
        "garden": "7:00 AM",
        "viewpoint": "5:30 PM",
        "market": "8:00 AM",  # Morning market
        "waterfall": "11:00 AM",
        "adventure": "10:00 AM",
        "historical": "10:00 AM"
    }
    return optimal_times.get(place_type.lower(), "10:00 AM")

def generate_day_plan(day, total_days, attractions, restaurants, lat, lng, daily_budget, preferences):
    """Generate detailed plan for each day with PROPER time scheduling"""
    day_plan = {
        "day": day,
        "date": (datetime.now() + timedelta(days=day-1)).strftime("%Y-%m-%d"),
        "activities": [],
        "meals": {
            "breakfast": None,
            "lunch": None,
            "dinner": None
        },
        "total_cost": 0
    }
    
    # Select attractions for this day (distribute evenly across days)
    attractions_per_day = max(2, min(4, len(attractions) // total_days))
    start_idx = (day - 1) * attractions_per_day
    end_idx = start_idx + attractions_per_day
    day_attractions = attractions[start_idx:end_idx]
    
    # If we run out of attractions, start from beginning
    if not day_attractions and attractions:
        day_attractions = attractions[:attractions_per_day]
    
    # Sort attractions by optimal time
    day_attractions.sort(key=lambda x: parse_time_to_minutes(x.get("optimal_time", "10:00 AM")))
    
    # Build schedule with PROPER timing based on optimal times
    activities_scheduled = []
    
    # Group activities by time of day
    morning_activities = []
    afternoon_activities = [] 
    evening_activities = []
    
    for attraction in day_attractions:
        optimal_time = attraction.get("optimal_time", "10:00 AM")
        time_minutes = parse_time_to_minutes(optimal_time)
        
        if time_minutes < parse_time_to_minutes("12:00 PM"):
            morning_activities.append(attraction)
        elif time_minutes < parse_time_to_minutes("5:00 PM"):
            afternoon_activities.append(attraction)
        else:
            evening_activities.append(attraction)
    
    # Schedule morning activities (2 max)
    for activity in morning_activities[:2]:
        optimal_time = activity.get("optimal_time", "9:00 AM")
        activities_scheduled.append({
            "time": optimal_time,
            "place": activity["name"],
            "type": activity.get("type", ""),
            "address": activity.get("address", ""),
            "lat": activity.get("lat"),
            "lng": activity.get("lng"),
            "rating": activity.get("rating"),
            "best_time": activity.get("best_time", ""),
            "duration": "2 hours",
            "phone": activity.get("phone", ""),
            "website": activity.get("website", "")
        })
    
    # Lunch break
    if restaurants["lunch"] and len(restaurants["lunch"]) > 0:
        lunch_restaurant = restaurants["lunch"][day % len(restaurants["lunch"])]
        day_plan["meals"]["lunch"] = {
            "time": "1:00 PM",
            "place": lunch_restaurant,
            "cost": min(500, daily_budget * 0.15)
        }
    
    # Schedule afternoon activities (2 max)
    for activity in afternoon_activities[:2]:
        optimal_time = activity.get("optimal_time", "2:00 PM")
        activities_scheduled.append({
            "time": optimal_time,
            "place": activity["name"],
            "type": activity.get("type", ""),
            "address": activity.get("address", ""),
            "lat": activity.get("lat"),
            "lng": activity.get("lng"),
            "rating": activity.get("rating"),
            "best_time": activity.get("best_time", ""),
            "duration": "2 hours",
            "phone": activity.get("phone", ""),
            "website": activity.get("website", "")
        })
    
    # Schedule evening activities (1 max) - ONLY if they belong in evening
    for activity in evening_activities[:1]:
        optimal_time = activity.get("optimal_time", "5:00 PM")
        activities_scheduled.append({
            "time": optimal_time,
            "place": activity["name"],
            "type": activity.get("type", ""),
            "address": activity.get("address", ""),
            "lat": activity.get("lat"),
            "lng": activity.get("lng"),
            "rating": activity.get("rating"),
            "best_time": activity.get("best_time", ""),
            "duration": "1.5 hours",
            "phone": activity.get("phone", ""),
            "website": activity.get("website", "")
        })
    
    # Sort activities by time
    activities_scheduled.sort(key=lambda x: parse_time_to_minutes(x["time"]))
    day_plan["activities"] = activities_scheduled
    
    # Add meals
    if restaurants["breakfast"] and len(restaurants["breakfast"]) > 0:
        breakfast_restaurant = restaurants["breakfast"][day % len(restaurants["breakfast"])]
        day_plan["meals"]["breakfast"] = {
            "time": "8:00 AM",
            "place": breakfast_restaurant,
            "cost": min(300, daily_budget * 0.1)
        }
    
    if restaurants["dinner"] and len(restaurants["dinner"]) > 0:
        dinner_restaurant = restaurants["dinner"][(day + 1) % len(restaurants["dinner"])]
        day_plan["meals"]["dinner"] = {
            "time": "7:30 PM",
            "place": dinner_restaurant,
            "cost": min(700, daily_budget * 0.2)
        }
    
    # Calculate total cost
    breakfast_cost = day_plan["meals"]["breakfast"]["cost"] if day_plan["meals"]["breakfast"] else 0
    lunch_cost = day_plan["meals"]["lunch"]["cost"] if day_plan["meals"]["lunch"] else 0
    dinner_cost = day_plan["meals"]["dinner"]["cost"] if day_plan["meals"]["dinner"] else 0
    activity_cost = daily_budget * 0.3  # 30% for activities
    
    day_plan["total_cost"] = breakfast_cost + lunch_cost + dinner_cost + activity_cost
    
    return day_plan

def parse_time_to_minutes(time_str):
    """Convert time string to minutes for comparison"""
    try:
        if "AM" in time_str or "PM" in time_str:
            time_obj = datetime.strptime(time_str, "%I:%M %p")
        else:
            time_obj = datetime.strptime(time_str, "%I:%M")
        return time_obj.hour * 60 + time_obj.minute
    except:
        return 600  # Default to 10:00 AM

def add_time(time_str, hours):
    """Add hours to time string with proper AM/PM handling"""
    try:
        if "AM" in time_str or "PM" in time_str:
            time_obj = datetime.strptime(time_str, "%I:%M %p")
        else:
            time_obj = datetime.strptime(time_str, "%I:%M")
            
        new_time = time_obj + timedelta(hours=hours)
        return new_time.strftime("%I:%M %p").lstrip('0')
    except:
        # Fallback: simple hour addition
        if "AM" in time_str:
            base_time = time_str.replace(" AM", "")
            hours_part = int(base_time.split(":")[0])
            minutes_part = int(base_time.split(":")[1]) if ":" in base_time else 0
            new_hours = hours_part + int(hours)
            if new_hours >= 12:
                return f"{new_hours-12 if new_hours > 12 else 12}:{minutes_part:02d} PM"
            else:
                return f"{new_hours}:{minutes_part:02d} AM"
        else:
            base_time = time_str.replace(" PM", "")
            hours_part = int(base_time.split(":")[0])
            minutes_part = int(base_time.split(":")[1]) if ":" in base_time else 0
            new_hours = hours_part + int(hours)
            if new_hours >= 12:
                return f"{new_hours-12 if new_hours > 12 else 12}:{minutes_part:02d} PM"
            else:
                return f"{new_hours}:{minutes_part:02d} PM"

# ==================== FIXED PDF DOWNLOAD FUNCTIONALITY ====================

@app.route('/download_itinerary/<trip_id>', methods=['GET'])
def download_itinerary(trip_id):
    """Download itinerary as PDF - FIXED VERSION"""
    if 'user' not in session:
        flash("Please login to download itinerary.", "error")
        return redirect(url_for('login'))
    
    try:
        # Get trip data from database
        users_ref = db.collection('users')
        user_docs = users_ref.where('email', '==', session['email']).stream()
        
        for user_doc in user_docs:
            trip_ref = user_doc.reference.collection('trip_plans').document(trip_id)
            trip_doc = trip_ref.get()
            
            if trip_doc.exists:
                trip_data = trip_doc.to_dict()
                pdf_buffer = generate_pdf_itinerary(trip_data, session['user'])
                
                filename = f"mangalore_trip_plan_{trip_id}.pdf"
                
                response = send_file(
                    pdf_buffer,
                    mimetype='application/pdf',
                    as_attachment=True,
                    download_name=filename
                )
                
                return response
        
        flash("Trip plan not found.", "error")
        return redirect(url_for('trip_planner'))
        
    except Exception as e:
        print(f"PDF download error: {e}")
        import traceback
        traceback.print_exc()
        flash("Error generating PDF.", "error")
        return redirect(url_for('trip_planner'))

def generate_pdf_itinerary(trip_data, user_name):
    """Generate PDF from itinerary data - FIXED VERSION"""
    try:
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer, 
            pagesize=A4, 
            topMargin=0.5*inch, 
            bottomMargin=0.5*inch,
            title="Mangalore Trip Itinerary"
        )
        
        styles = getSampleStyleSheet()
        
        # Custom styles
        title_style = ParagraphStyle(
            'CustomTitle',
            parent=styles['Heading1'],
            fontSize=20,
            textColor=colors.HexColor('#4facfe'),
            spaceAfter=20,
            alignment=1
        )
        
        heading_style = ParagraphStyle(
            'CustomHeading',
            parent=styles['Heading2'],
            fontSize=14,
            textColor=colors.HexColor('#00f2fe'),
            spaceAfter=12
        )
        
        subheading_style = ParagraphStyle(
            'CustomSubheading',
            parent=styles['Heading3'],
            fontSize=12,
            textColor=colors.HexColor('#2c3e50'),
            spaceAfter=8
        )
        
        body_style = ParagraphStyle(
            'CustomBody',
            parent=styles['Normal'],
            fontSize=10,
            spaceAfter=6
        )
        
        elements = []
        
        # Title
        elements.append(Paragraph("Mangalore Trip Itinerary", title_style))
        elements.append(Spacer(1, 0.2*inch))
        
        # Trip overview
        elements.append(Paragraph("Trip Overview", heading_style))
        
        itinerary = trip_data.get('itinerary', {})
        
        trip_info_data = [
            ['Traveler:', user_name],
            ['Total Budget:', f"₹{itinerary.get('budget', 0):,}"],
            ['Duration:', f"{itinerary.get('days', 0)} Days"],
            ['Preferences:', ', '.join(trip_data.get('preferences', []))],
            ['Created:', trip_data.get('created_at', datetime.now()).strftime("%Y-%m-%d") if hasattr(trip_data.get('created_at'), 'strftime') else datetime.now().strftime("%Y-%m-%d")]
        ]
        
        trip_info_table = Table(trip_info_data, colWidths=[1.5*inch, 4*inch])
        trip_info_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#f0f8ff')),
            ('TEXTCOLOR', (0, 0), (-1, -1), colors.black),
            ('ALIGN', (0, 0), (0, -1), 'LEFT'),
            ('ALIGN', (1, 0), (1, -1), 'LEFT'),
            ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 10),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
            ('TOPPADDING', (0, 0), (-1, -1), 6),
            ('GRID', (0, 0), (-1, -1), 1, colors.lightgrey)
        ]))
        elements.append(trip_info_table)
        elements.append(Spacer(1, 0.2*inch))
        
        # Budget breakdown
        budget_breakdown = itinerary.get('budget_breakdown', {})
        
        elements.append(Paragraph("Budget Breakdown", heading_style))
        
        budget_data = [
            ['Category', 'Amount', 'Percentage'],
            ['Hotel', f"₹{budget_breakdown.get('hotel', 0):,}", '35%'],
            ['Meals', f"₹{budget_breakdown.get('meals', 0):,}", '25%'],
            ['Activities', f"₹{budget_breakdown.get('activities', 0):,}", '40%'],
            ['Total', f"₹{itinerary.get('budget', 0):,}", '100%']
        ]
        
        budget_table = Table(budget_data, colWidths=[2*inch, 1.5*inch, 1.5*inch])
        budget_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#4facfe')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 10),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
            ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#e8f5e9')),
            ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
            ('GRID', (0, 0), (-1, -1), 1, colors.lightgrey)
        ]))
        elements.append(budget_table)
        elements.append(Spacer(1, 0.2*inch))
        
        # Hotel information
        hotel = itinerary.get('hotel', {})
        if hotel:
            elements.append(Paragraph("Accommodation", heading_style))
            
            hotel_info = [
                ['Hotel:', hotel.get('name', 'N/A')],
                ['Rating:', f"⭐ {hotel.get('rating', 'N/A')}"],
                ['Address:', hotel.get('address', 'N/A')],
                ['Price/Night:', f"₹{hotel.get('estimated_price_per_night', hotel.get('estimated_price', 0)):,}"],
                ['Total Stay:', f"₹{hotel.get('total_stay_price', 0):,}"]
            ]
            
            hotel_table = Table(hotel_info, colWidths=[1.5*inch, 4*inch])
            hotel_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#e6f7ff')),
                ('TEXTCOLOR', (0, 0), (-1, -1), colors.black),
                ('ALIGN', (0, 0), (0, -1), 'LEFT'),
                ('ALIGN', (1, 0), (1, -1), 'LEFT'),
                ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, -1), 10),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
                ('GRID', (0, 0), (-1, -1), 1, colors.lightgrey)
            ]))
            elements.append(hotel_table)
            elements.append(Spacer(1, 0.2*inch))
        
        # Daily plans
        daily_plans = itinerary.get('daily_plans', [])
        for day_plan in daily_plans:
            elements.append(PageBreak())
            elements.append(Paragraph(f"Day {day_plan['day']} - {day_plan['date']}", heading_style))
            
            # Activities
            if day_plan.get('activities'):
                elements.append(Paragraph("Activities", subheading_style))
                
                for i, activity in enumerate(day_plan['activities']):
                    # Ensure activity time matches best time for the type
                    activity_text = f"<b>{activity['time']} - {activity['place']}</b><br/>" \
                                   f"Type: {activity.get('type', 'N/A')} | Duration: {activity.get('duration', 'N/A')}<br/>" \
                                   f"Best Time: {activity.get('best_time', 'N/A')}<br/>" \
                                   f"Rating: ⭐ {activity.get('rating', 'N/A')} | Address: {activity.get('address', 'N/A')}"
                    
                    elements.append(Paragraph(activity_text, body_style))
                    
                    if i < len(day_plan['activities']) - 1:
                        elements.append(Spacer(1, 0.1*inch))
                
                elements.append(Spacer(1, 0.15*inch))
            
            # Meals
            meals = day_plan.get('meals', {})
            if any(meals.values()):
                elements.append(Paragraph("Meals", subheading_style))
                
                for meal_type, meal_data in meals.items():
                    if meal_data:
                        meal_text = f"<b>{meal_type.title()} ({meal_data['time']})</b><br/>" \
                                   f"{meal_data['place'].get('name', 'N/A')}<br/>" \
                                   f"Cost: ₹{meal_data.get('cost', 0)}"
                        
                        elements.append(Paragraph(meal_text, body_style))
                        elements.append(Spacer(1, 0.08*inch))
                
                elements.append(Spacer(1, 0.1*inch))
            
            # Day summary
            cost_text = f"<b>Estimated Cost for Day {day_plan['day']}: ₹{day_plan.get('total_cost', 0):,}</b>"
            elements.append(Paragraph(cost_text, body_style))
            
            if day_plan['day'] < len(daily_plans):
                elements.append(Spacer(1, 0.2*inch))
        
        # Final page with tips
        elements.append(PageBreak())
        elements.append(Paragraph("Travel Tips for Mangalore", heading_style))
        
        tips = [
            "• Carry sunscreen and hats - Mangalore can be quite sunny",
            "• Stay hydrated and carry water bottles",
            "• Try local Mangalorean cuisine - especially seafood and Goli Bajje",
            "• Visit beaches during evening for beautiful sunsets (5-7 PM)",
            "• Temples are best visited in the morning (6-9 AM)",
            "• Carry cash as some local shops may not accept cards",
            "• Respect local customs and temple traditions",
            "• Keep emergency numbers handy"
        ]
        
        for tip in tips:
            elements.append(Paragraph(tip, body_style))
            elements.append(Spacer(1, 0.05*inch))
        
        elements.append(Spacer(1, 0.2*inch))
        elements.append(Paragraph("Happy Travels in Mangalore! 🧳", title_style))
        
        # Build PDF
        doc.build(elements)
        buffer.seek(0)
        return buffer
        
    except Exception as e:
        print(f"PDF generation error: {e}")
        # Return a simple error PDF
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=A4)
        styles = getSampleStyleSheet()
        elements = []
        elements.append(Paragraph("Error Generating PDF", styles['Heading1']))
        elements.append(Paragraph("There was an error generating your itinerary PDF.", styles['Normal']))
        doc.build(elements)
        buffer.seek(0)
        return buffer

@app.route('/saved_trips', methods=['GET'])
def saved_trips():
    """Get user's saved trip plans"""
    if 'user' not in session:
        return jsonify({"error": "Please login"}), 401
    
    try:
        users_ref = db.collection('users')
        user_docs = users_ref.where('email', '==', session['email']).stream()
        
        trips = []
        for user_doc in user_docs:
            trip_docs = user_doc.reference.collection('trip_plans').order_by('created_at', direction='DESCENDING').stream()
            for trip_doc in trip_docs:
                trip_data = trip_doc.to_dict()
                trip_data['trip_id'] = trip_doc.id
                # Convert Firestore timestamp to string
                if 'created_at' in trip_data and hasattr(trip_data['created_at'], 'strftime'):
                    trip_data['created_at'] = trip_data['created_at'].strftime("%Y-%m-%d %H:%M")
                trips.append(trip_data)
        
        return jsonify({"trips": trips})
    except Exception as e:
        print(f"Error fetching trips: {e}")
        return jsonify({"trips": []})

# ------------------- RUN -------------------
if __name__ == "__main__":
    app.run(debug=True, port=5000)