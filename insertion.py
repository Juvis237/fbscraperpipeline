import faiss
import requests
import numpy as np
import json
import os
from extraction import extract_metadata, extract_listing_info
from config import HOSTNAME, dim, FAISS_PATH, DB_PATH
from datetime import datetime, timezone
import sqlite3
from typing import Dict, Any

# Initialize FAISS index (dimension = 384 for MiniLM)
dim = 384
index_file = 'faiss_listings_index.idx'

def normalize_images(images, max_images=5):
    images = images[:max_images]  # trim
    while len(images) < max_images:
        images.append(None)  # pad with None
    return images

def get_or_create_index():
    """Get existing index or create new one with ID support"""
    global index_file, dim

    if os.path.exists(FAISS_PATH):
        # Load existing index
        try:
            index = faiss.read_index(FAISS_PATH)
            print(f"Loaded existing FAISS index with {index.ntotal} vectors")
            return index
        except Exception as e:
            print(f"Error loading index: {e}, creating new one...")

    # Create new index with ID support
    base_index = faiss.IndexFlatL2(dim)
    index = faiss.IndexIDMap(base_index)  # This wrapper enables add_with_ids

    # Save the empty index
    faiss.write_index(index, FAISS_PATH)
    print("Created new FAISS index with ID support")
    return index

# Initialize index once when module is imported
index = get_or_create_index()


def _images_to_json_array(listing, max_n=5) -> str:
    """
    Build a JSON array of image URLs from `listing`.
    Accepts:
        - dict with listing['processed_images'] or listing['images'] (list of URLs), or
        - a plain list of URLs.
    Returns JSON string, e.g. '["https://.../1.jpg","https://.../2.jpg"]'
    """
    urls = []
    if isinstance(listing, dict):
        if isinstance(listing.get("processed_images"), list):
            urls = listing["processed_images"]
        elif isinstance(listing.get("images"), list):
            urls = listing["images"]
    elif isinstance(listing, list):
        urls = listing

    urls = [u for u in urls if isinstance(u, str) and u.strip()]
    return json.dumps(urls[:max_n], ensure_ascii=False)


def insert_listing(conn, text, user_id, user_name, listing, *, embed_endpoint: str = None):
    """
    Single insertion using LLM extraction + images JSON column.

    Args:
      conn: sqlite3 connection (foreign_keys ON recommended)
      text: listing description
      user_id, user_name: accepted (for app logic), not stored in current schema
      listing: dict with processed_images/images list OR a plain list of URLs
      model: OpenRouter model name for extraction (e.g. "openai/gpt-4o-mini")
      embed_endpoint: override for f"{HOSTNAME}/embed"

    Returns:
      listing_id (int)
    """
    global index, index_file, HOSTNAME

    cur = conn.cursor()
    try:
        # 1) Extract with LLM
        meta = extract_listing_info(text)
        # meta has: location, price_min(0 if none), price_max(None if none), beds, baths,
        #           lease_start, lease_end, fb_id (optional)

        # 2) Prepare images JSON array
        images_json = _images_to_json_array(listing, max_n=5)

        # 3) Insert (no commit yet; we commit after FAISS is updated successfully)
        cur.execute("""
            INSERT INTO listings
              (text, location, price_min, price_max, beds, baths, fb_id,fb_name, lease_start, lease_end, images)
            VALUES (?,    ?,        ?,         ?,       ?,    ?,     ?,     ?,     ?,      ?,        ?)
        """, (
            text,
            meta.get("location"),
            meta.get("price_min", 0) or 0,
            meta.get("price_max"),
            meta.get("beds"),
            meta.get("baths"),
            user_id,
            user_name,
            meta.get("lease_start"),
            meta.get("lease_end"),
            images_json
        ))
        listing_id = cur.lastrowid

        # 4) Get embedding
        endpoint = embed_endpoint or f"{HOSTNAME}/embed"
        r = requests.post(endpoint, json={"text": text}, timeout=30)
        if r.status_code != 200:
            raise RuntimeError(f"Embedding server error: {r.status_code} {r.text}")

        emb = np.asarray(r.json()["embedding"], dtype="float32")[None, :]  # shape (1, d)
        ids = np.asarray([listing_id], dtype="int64")

        # 5) Update FAISS and persist
        index.add_with_ids(emb, ids)
        faiss.write_index(index, index_file)

        # 6) Commit DB only after FAISS success
        conn.commit()
        print(f"Successfully inserted listing {listing_id}")
        return listing_id

    except Exception as e:
        # If anything fails, revert the pending INSERT
        conn.rollback()
        print(f"Error inserting listing: {e}")
        raise
    finally:
        cur.close()

def batch_insert_listings(conn, listings_data, *, embed_batch_endpoint: str = None):
    """
    listings_data: list of listing dicts. Each item should contain:
      - "text": str
      - optional "user": {"id": "...", "name": "..."}
      - optional "processed_images" or "images": [urls...]
    """
    global index, index_file, HOSTNAME

    cur = conn.cursor()
    try:
        print(f"Starting batch insertion of {len(listings_data)} listings...")
        inserted_ids = []
        texts_for_embedding = []
        LOG_FILE = "extracted_metadata_log.json" # remove this on server
        prepared = []
        for ld in listings_data:
            text = ld["text"]
            #meta = extract_listing_info(text)  # default model inside
            # Log the metadata for debugging/audit
            try:
                meta = extract_listing_info(text)
            except Exception as ex:
                print(f"extract_listing_info failed; using defaults: {ex}")
                meta = {"location": None, "price_min": 0, "price_max": None, "beds": None, "baths": None, "lease_start": None, "lease_end": None, "fb_id": None}


            try:
                #print("Logging extracted metadata...")
                #print(meta)
                log_entry = {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "text_preview": text[:120].replace("\n", " "),  # short snippet for context
                    "metadata": meta,
                }

                # Ensure file exists; append as JSON line
                with open(LOG_FILE, "a", encoding="utf-8") as f:
                    json.dump(log_entry, f, ensure_ascii=False)
                    f.write("\n")

            except Exception as log_err:
                print(f"⚠️ Logging failed: {log_err}")

            user = (ld or {}).get("user", {}) or {}
            fb_id = meta.get("fb_id") or user.get("id")
            fb_name = user.get("name")

            images_json = _images_to_json_array(ld, max_n=5)

            prepared.append((text, meta, fb_id, fb_name, images_json))
        print("Prepared all listings for insertion.")
        # Insert all (no commit yet)
        for text, meta, fb_id, fb_name, images_json in prepared:
            cur.execute("""
                INSERT INTO listings
                  (text, location, price_min, price_max, beds, baths, fb_id, fb_name, lease_start, lease_end, images)
                VALUES (?,    ?,        ?,         ?,       ?,    ?,     ?,      ?,        ?,           ?,        ?)
            """, (
                text,
                meta.get("location"),
                meta.get("price_min", 0) or 0,
                meta.get("price_max"),
                meta.get("beds"),
                meta.get("baths"),
                fb_id,
                fb_name,
                meta.get("lease_start"),
                meta.get("lease_end"),
                images_json
            ))
            inserted_ids.append(cur.lastrowid)
            texts_for_embedding.append(text)
        print(f"Inserted {len(inserted_ids)} listings into DB, now embedding...")
        # Batch embed
        endpoint = embed_batch_endpoint or f"{HOSTNAME}/embeds"
        r = requests.post(endpoint, json={"texts": texts_for_embedding}, timeout=90)
        print("Received embedding response.")
        if r.status_code != 200:
            raise RuntimeError(f"Embedding server error: {r.status_code} {r.text}")

        embs = np.asarray(r.json()["embeddings"], dtype="float32")
        if embs.shape[0] != len(inserted_ids):
            raise ValueError(f"Embedding count mismatch: got {embs.shape[0]} vs {len(inserted_ids)}")

        ids = np.asarray(inserted_ids, dtype="int64")

        index.add_with_ids(embs, ids)
        faiss.write_index(index, index_file)
        print(f"Successfully embedded and indexed {len(inserted_ids)} listings.")
        conn.commit()
        return inserted_ids

    except Exception:
        conn.rollback()
        raise
    finally:
        try: cur.close()
        except Exception: pass

def insert_interest_form_entry(conn: sqlite3.Connection, listing_id: int, sublessee_data: Dict[str, Any]) -> int:
    """
    Inserts a new sublessee into sublessee_info (if not already exists)
    and creates a corresponding record in interest_form linking them to a listing.

    Args:
        conn: Active sqlite3 connection.
        listing_id: The listing_id the sublessee is interested in.
        sublessee_data: Dict containing the following keys:
            {
                "first_name": "John",
                "last_name": "Doe",
                "preferred_contact": "email",  # must be one of 'phone','email','instagram'
                "contact_value": "john@example.com"
            }

    Returns:
        int: The sub_id (ID of the sublessee in sublessee_info)
    """

    required_fields = {"first_name", "last_name", "preferred_contact", "contact_value"}
    missing = required_fields - set(sublessee_data)
    if missing:
        raise ValueError(f"Missing required fields: {', '.join(missing)}")

    # Normalize input
    preferred_contact = sublessee_data["preferred_contact"].lower()
    if preferred_contact not in ("phone", "email", "instagram"):
        raise ValueError("preferred_contact must be one of: 'phone', 'email', 'instagram'")

    # Extract fields
    first_name = sublessee_data["first_name"].strip()
    last_name = sublessee_data["last_name"].strip()
    contact_value = sublessee_data["contact_value"].strip()

    with conn:  # starts a transaction
        cur = conn.cursor()

        # 1️⃣ Check if this sublessee already exists
        cur.execute("""
            SELECT sub_id FROM sublessee_info
            WHERE first_name = ? AND last_name = ? AND preferred_contact = ? AND contact_value = ?
        """, (first_name, last_name, preferred_contact, contact_value))
        row = cur.fetchone()

        if row:
            sub_id = row[0]
        else:
            # 2️⃣ Insert new sublessee
            cur.execute("""
                INSERT INTO sublessee_info (first_name, last_name, preferred_contact, contact_value)
                VALUES (?, ?, ?, ?)
            """, (first_name, last_name, preferred_contact, contact_value))
            sub_id = cur.lastrowid

        # 3️⃣ Link sublessee to the listing in interest_form
        # Skip if already linked
        cur.execute("""
            SELECT 1 FROM interest_form WHERE listing_id = ? AND sub_id = ?
        """, (listing_id, sub_id))
        exists = cur.fetchone()

        if not exists:
            request_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            cur.execute(""" INSERT INTO interest_form (listing_id, sub_id, request_date)
        VALUES (?, ?, ?)
    """, (listing_id, sub_id, request_date))

    return sub_id
def get_index_stats():
    """Get statistics about the current index"""
    global index
    return {
        "total_vectors": index.ntotal,
        "dimension": index.d,
        "index_type": type(index).__name__
    }