import os
import faiss

HOSTNAME = "https://subleasa-juvis237.pythonanywhere.com" # Replace with your actual hostname

dim=384


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "november_scrape.db")
FAISS_PATH = os.path.join(BASE_DIR, "faiss_listings_index.idx")