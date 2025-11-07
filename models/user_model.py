from werkzeug.security import generate_password_hash, check_password_hash
from database.mongo_connection import get_db
from datetime import datetime

db = get_db()


class User:
    def __init__(self, name, email, password):
        self.name = name
        self.email = email
        self.password = generate_password_hash(password)

    def save_to_db(self):
        users_ref = db.collection("users")
        users_ref.add({
            "name": self.name,
            "email": self.email,
            "password": self.password,
            "user_image_url": None,
            "preferences": [],
        })

    @staticmethod
    def find_by_email(email):
        users_ref = db.collection("users")
        query = users_ref.where("email", "==", email).stream()
        for doc in query:
            user_data = doc.to_dict()
            user_data["id"] = doc.id
            return user_data
        return None

    @staticmethod
    def check_password(stored_password, entered_password):
        return check_password_hash(stored_password, entered_password)

    # -------------------- Preferences --------------------
    @staticmethod
    def _get_user_doc(email):
        users_ref = db.collection("users")
        docs = users_ref.where("email", "==", email).get()
        if docs:
            doc = docs[0]
            return users_ref.document(doc.id), doc.to_dict()
        return None, None

    @staticmethod
    def get_preferences(email):
        doc_ref, data = User._get_user_doc(email)
        if not data:
            return []
        return data.get("preferences", []) or []

    @staticmethod
    def save_preferences(email, preferences_list):
        doc_ref, _ = User._get_user_doc(email)
        if not doc_ref:
            return False
        # Normalize and dedupe
        normalized = []
        seen = set()
        for item in preferences_list or []:
            key = str(item).strip().lower()
            if key and key not in seen:
                seen.add(key)
                normalized.append(key)
        doc_ref.set({"preferences": normalized}, merge=True)
        return True

    # -------------------- History --------------------
    @staticmethod
    def add_history(email, query, location_type=None, lat=None, lng=None):
        doc_ref, _ = User._get_user_doc(email)
        if not doc_ref:
            return False
        hist_ref = doc_ref.collection("history")
        hist_ref.add({
            "query": (query or "").strip().lower(),
            "location_type": location_type or "unknown",
            "lat": lat,
            "lng": lng,
            "timestamp": datetime.utcnow().isoformat(),
        })
        return True

    @staticmethod
    def get_history(email, limit=25):
        doc_ref, _ = User._get_user_doc(email)
        if not doc_ref:
            return []
        docs = list(doc_ref.collection("history").stream())
        history = []
        for d in docs:
            rec = d.to_dict()
            rec["id"] = d.id
            history.append(rec)
        history.sort(key=lambda r: r.get("timestamp", ""), reverse=True)
        return history[:limit]

    @staticmethod
    def add_history_entry(email, entry):
        """Compatibility wrapper to store history entries with place_type key."""
        if not entry:
            return False
        place_type = entry.get("place_type") or entry.get("query") or ""
        return User.add_history(
            email=email,
            query=place_type,
            location_type=entry.get("source"),
            lat=entry.get("lat"),
            lng=entry.get("lng"),
        )

    @staticmethod
    def get_history_counts(email):
        """Return frequency dict of searched place types from history."""
        entries = User.get_history(email, limit=500)
        counts = {}
        for h in entries:
            key = (h.get("query") or h.get("place_type") or "").strip().lower()
            if not key:
                continue
            counts[key] = counts.get(key, 0) + 1
        return counts