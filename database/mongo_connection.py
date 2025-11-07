import firebase_admin
from firebase_admin import credentials, firestore
import os

def get_db():
    """
    Initialize and return Firebase Firestore database instance
    """
    try:
        # Use the correct filename that matches your actual file
        cred_path = os.path.join(os.path.dirname(__file__), "travelassistantapp-c856c-firebase-adminsdk-fbsvc-29eb7a8d1f.json")
        
        # Debug information
        print(f"🔍 Looking for Firebase credentials at: {cred_path}")
        print(f"📁 Current directory: {os.path.dirname(__file__)}")
        
        # Check if file exists
        if not os.path.exists(cred_path):
            print("❌ Firebase credentials file not found!")
            print(f"📂 Files in database directory: {os.listdir(os.path.dirname(__file__))}")
            raise FileNotFoundError(f"Firebase credentials file not found at: {cred_path}")
        
        print("✅ Firebase credentials file found!")
        
        # Initialize the Firebase app (only once)
        if not firebase_admin._apps:
            print("🔥 Initializing Firebase app...")
            cred = credentials.Certificate(cred_path)
            firebase_admin.initialize_app(cred)
            print("✅ Firebase app initialized successfully!")
        else:
            print("ℹ️ Firebase app already initialized")

        # Get Firestore client
        db = firestore.client()
        print("✅ Firestore client created successfully!")
        
        return db
        
    except Exception as e:
        print(f"❌ Error initializing Firebase: {e}")
        raise

# Alternative: Auto-detect the correct filename
def get_db_auto():
    """
    Automatically detect the correct Firebase credentials file
    """
    try:
        database_dir = os.path.dirname(__file__)
        files = os.listdir(database_dir)
        
        # Look for Firebase credential files
        firebase_files = [f for f in files if f.startswith('travelassistantapp') and f.endswith('.json')]
        
        if not firebase_files:
            raise FileNotFoundError("No Firebase credentials file found in database directory")
        
        # Use the first found Firebase credentials file
        cred_filename = firebase_files[0]
        cred_path = os.path.join(database_dir, cred_filename)
        
        print(f"🔍 Using Firebase credentials file: {cred_filename}")
        
        if not firebase_admin._apps:
            cred = credentials.Certificate(cred_path)
            firebase_admin.initialize_app(cred)
            print("✅ Firebase app initialized successfully!")

        return firestore.client()
        
    except Exception as e:
        print(f"❌ Error initializing Firebase: {e}")
        raise

# Use the auto-detect version to avoid filename issues
def get_db():
    return get_db_auto()