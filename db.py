from google.cloud import firestore
db = firestore.Client()
print(list(db.collections()))
