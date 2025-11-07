from database.mongo_connection import get_db

db = get_db()
feedback_collection = db.collection("feedbacks")  # Firestore collection name

def save_feedback(username, location, feedback_text):
    """Save a feedback document into Firestore."""
    feedback_doc = {
        "username": username,
        "location": location,
        "feedback": feedback_text
    }
    feedback_collection.add(feedback_doc)  # Firestore equivalent of insert_one()

def get_all_feedback():
    """Retrieve all feedback documents from Firestore."""
    docs = feedback_collection.stream()
    feedbacks = []

    for doc in docs:
        data = doc.to_dict()
        data["id"] = doc.id  # Optional: add document ID
        feedbacks.append(data)

    return feedbacks