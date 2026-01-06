import json
import sqlite3
from typing import Any, Dict, Optional, Tuple

import numpy as np
import requests
import faiss

import insertion  # your existing module
from config import HOSTNAME  # embed server base URL
from datetime import datetime


def coerce_date(value) -> Optional[str]:
    """
    Coerce various LLM date outputs into YYYY-MM-DD.
    Returns None if invalid or too ambiguous.
    """
    if not value:
        return None

    if isinstance(value, str):
        v = value.strip().lower()

        # Explicit null-ish values
        if v in {"null", "none", "unknown", "n/a"}:
            return None

        # Try strict ISO first
        try:
            return datetime.fromisoformat(v).date().isoformat()
        except Exception:
            pass

        # Try common relaxed formats
        for fmt in (
            "%Y-%m-%d",
            "%Y/%m/%d",
            "%m/%d/%Y",
            "%m-%d-%Y",
            "%B %Y",     # August 2025
            "%b %Y",     # Aug 2025
        ):
            try:
                dt = datetime.strptime(v, fmt)
                # Default to first of month if day missing
                return dt.replace(day=1).date().isoformat()
            except Exception:
                continue

    # Anything ambiguous → reject
    return None


# -----------------------------
# Helpers
# -----------------------------

def _safe_get_user(post: dict) -> Tuple[Optional[str], Optional[str]]:
    user = post.get("user") or {}
    return user.get("id"), user.get("name")


def _safe_location(post: dict, extracted: dict) -> Optional[str]:
    # Prefer LLM extraction
    city = extracted.get("city")
    if city and isinstance(city, str) and city.strip():
        return city.strip()

    # Fallback to scraper meta
    meta = post.get("_meta") or {}
    if meta.get("city"):
        return meta["city"]

    return post.get("groupTitle")  # last-resort


def _coerce_int(x: Any) -> Optional[int]:
    if x is None:
        return None
    try:
        return int(float(x))
    except Exception:
        return None


def _coerce_float(x: Any) -> Optional[float]:
    if x is None:
        return None
    try:
        return float(x)
    except Exception:
        return None


def _images_to_json(urls: Any, max_n: int = 5) -> str:
    if isinstance(urls, list):
        urls = [u for u in urls if isinstance(u, str) and u.strip()]
        return json.dumps(urls[:max_n], ensure_ascii=False)
    if isinstance(urls, str):
        # already json string or single url; keep as-is
        return urls
    return "[]"


# -----------------------------
# 1) Upload / refresh images via your Flask API
# -----------------------------

def refresh_images_via_api(
    listing: dict,
    *,
    image_api_base: str,
    endpoint: str = "/upload-images",
    timeout: int = 120,
) -> dict:
    """
    Calls your image refresher server which downloads images and uploads to Firebase.
    Expects your Flask endpoint to accept a LIST of listings and returns:
      { "listings": [ { ... , "processed_images": [...] } ] }
    """
    url = image_api_base.rstrip("/") + endpoint

    resp = requests.post(url, json=[listing], timeout=(15,timeout))#15 secs to connect and 120 for connection
    resp.raise_for_status()
    data = resp.json()

    processed = None
    # Your Flask returns {"listings": processed_listings, ...}
    if isinstance(data, dict) and isinstance(data.get("listings"), list) and data["listings"]:
        processed = data["listings"][0]

    return processed or listing


# -----------------------------
# 2) Insert using classify_post extracted fields (NO extra extraction LLM)
# -----------------------------


def insert_sublessor_post(
    conn,  # PyMySQL connection (or mysql-connector connection)
    post: dict,
    classify_output: dict,
    *,
    image_api_base: str,
    image_endpoint: str = "/upload-images",
    embed_endpoint: str = "/embed",
) -> int:
    """
    sublessor post -> refresh images -> insert into MySQL -> add to FAISS.

    classify_output schema expected:
      {
        "label": "...",
        "confidence": 0-1,
        "reason": "...",
        "extracted": {
          "budget_min": 0,
          "budget_max": null,
          "beds": null,
          "baths": null,
          "city": null,
          "lease_start": null,
          "lease_end": null
        }
      }
    """
    extracted = (classify_output or {}).get("extracted") or {}
    #print("The extracted data from the classifier is", extracted, flush=True)

    # 1) Refresh/upload images first (so DB stores firebase urls)
    post2 = refresh_images_via_api(
        post,
        image_api_base=image_api_base,
        endpoint=image_endpoint,
    )

    # 2) Build DB fields from classify_output + post
    text = (post2.get("text") or "").strip()
    fb_id, fb_name = _safe_get_user(post2)

    location = _safe_location(post2, extracted)

    # budget_* -> price_*
    price_min = _coerce_float(extracted.get("budget_min"))
    price_max = _coerce_float(extracted.get("budget_max"))

    # Your rule: budget_min defaults to 0
    if price_min is None:
        price_min = 0.0

    beds = _coerce_int(extracted.get("beds"))
    baths = _coerce_int(extracted.get("baths"))

    lease_start = coerce_date(extracted.get("lease_start"))  # should return 'YYYY-MM-DD' or None
    lease_end   = coerce_date(extracted.get("lease_end"))

    # images: prefer processed_images from API, fallback to any images list
    processed_images = post2.get("processed_images")
    if not processed_images:
        processed_images = post2.get("images")
        print("Didnt use the right images", flush=True)

    images_json = _images_to_json(processed_images, max_n=5)

    # 3) Insert into MySQL (commit only after FAISS is updated)
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO listings
                  (text, location, price_min, price_max, beds, baths, fb_id, fb_name, lease_start, lease_end, images)
                VALUES
                  (%s,   %s,      %s,        %s,        %s,   %s,    %s,    %s,     %s,         %s,        %s)
                """,
                (
                    text,
                    location,
                    price_min,
                    price_max,
                    beds,
                    baths,
                    fb_id,
                    fb_name,
                    lease_start,
                    lease_end,
                    images_json,
                ),
            )
            listing_id = int(cur.lastrowid)

        # 4) Embed + FAISS add_with_ids
        emb_url = HOSTNAME.rstrip("/") + embed_endpoint
        r = requests.post(emb_url, json={"text": text}, timeout=(15, 120))
        r.raise_for_status()

        emb = np.asarray(r.json()["embedding"], dtype="float32")[None, :]
        ids = np.asarray([listing_id], dtype="int64")

        index = insertion.get_or_create_index()
        index.add_with_ids(emb, ids)
        faiss.write_index(index, insertion.index_file)

        # 5) Commit only after FAISS succeeds
        conn.commit()
        return listing_id

    except Exception:
        conn.rollback()
        raise
