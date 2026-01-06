import json
import re
import json
import requests
from datetime import datetime

OPENROUTER_API_KEY = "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"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"



def parse_model_json(content: str) -> dict:
    s = content.strip()

    # 1) remove ```json ... ``` or ``` ... ```
    if s.startswith("```"):
        s = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", s, flags=re.IGNORECASE | re.DOTALL).strip()

    # 2) remove zero-width/invisible whitespace that can break json.loads
    # (common when copying from rich text)
    s = s.replace("\ufeff", "").replace("\u200b", "").replace("\u200e", "").replace("\u200f", "")

    # 3) try direct parse
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        pass

    # 4) try to extract the first top-level JSON object
    start = s.find("{")
    if start != -1:
        depth = 0
        for i in range(start, len(s)):
            if s[i] == "{":
                depth += 1
            elif s[i] == "}":
                depth -= 1
                if depth == 0:
                    candidate = s[start:i+1]
                    try:
                        return json.loads(candidate)
                    except Exception:
                        break

    # 5) give up: return empty dict (caller will apply defaults)
    return {}

def _coerce_to_object(obj):
    """
    Normalize model output to a single dict:
    - If it's already a dict, try to unwrap 'data'/'result'/'output'.
    - If it's a list, pick the first dict element; else {}.
    - Otherwise, return {}.
    """
    # unwrap common wrappers
    if isinstance(obj, dict):
        for k in ("data", "result", "output"):
            if k in obj and isinstance(obj[k], dict):
                obj = obj[k]
                break
        return obj if isinstance(obj, dict) else {}

    if isinstance(obj, list):
        for item in obj:
            if isinstance(item, dict):
                # also unwrap common wrappers inside list items
                for k in ("data", "result", "output"):
                    if k in item and isinstance(item[k], dict):
                        return item[k]
                return item
        return {}

    return {}

def extract_listing_info(text: str, model: str= 'google/gemma-3n-e4b-it') -> dict:
    """
    Extracts structured listing info from free-form text using an OpenRouter model.

    Args:
        model (str): Model name (e.g., "openai/gpt-4o-mini" or "mistralai/mixtral-8x7b")
        text (str): Raw listing text or message content

    Returns:
        dict: Parsed listing fields with defaults where applicable
    """
    prompt = f"""
    You are a data extraction assistant. Given a rental listing description, extract:
    - location (string)
    - price_min (number, set 0 if none)
    - price_max (number, set to actual price or null if none)
    - beds (integer)
    - baths (integer)
    - lease_start (in YYYY-MM-DD format if mentioned, else null)
    - lease_end (in YYYY-MM-DD format if mentioned, else null)

    Return **only** a JSON object like this:
    {{
      "location": "...",
      "price_min": 0,
      "price_max": null,
      "beds": null,
      "baths": null,
      "lease_start": null,
      "lease_end": null
    }}

    Text: {text}
    """

    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
    }

    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
    }

    response = requests.post(OPENROUTER_URL, headers=headers, json=body)
    response.raise_for_status()
    data = response.json()

    # Extract model output
    content = data["choices"][0]["message"]["content"]
    

    # Attempt to parse model output as JSON
    try:
        result = _coerce_to_object(parse_model_json(content))
        #print("Model output:", result)
    except json.JSONDecodeError:
        print("⚠️ Model returned non-JSON output, falling back to defaults.")
        result = {}

    # Apply defaults
    result = {
        "location": result.get("location"),
        "price_min": result.get("price_min", 0) or 0,
        "price_max": result.get("price_max"),
        "beds": result.get("beds"),
        "baths": result.get("baths"),
        "lease_start": normalize_date(result.get("lease_start")),
        "lease_end": normalize_date(result.get("lease_end")),
    }

    return result


def normalize_date(date_str):
    """Ensure the date is in YYYY-MM-DD or return None."""
    if not date_str:
        return None
    try:
        # Try to parse flexible formats like 'Jan 2025' or '1/15/25'
        dt = datetime.fromisoformat(date_str[:10])
        return dt.strftime("%Y-%m-%d")
    except Exception:
        return None




def extract_location(text):
    # 1. Full street address
    address_match = re.search(r'\d{1,5}\s[\w\s]+,\s*\w+,\s*[A-Z]{2}\s*\d{5}', text)
    if address_match:
        return address_match.group(0)

    # 2. Apartment / Complex names (capitalized words with optional "The")
    complex_match = re.search(r'(?:The\s)?[A-Z][A-Za-z0-9&\-\']+(?:\s[A-Z][A-Za-z0-9&\-\']+){0,4}', text)
    if complex_match:
        return complex_match.group(0)

    # 3. City / University mentions
    city_uni_match = re.search(r'(Tallahassee|Athens|Tampa|College Town|FSU|UGA|USF)', text, re.IGNORECASE)
    if city_uni_match:
        return city_uni_match.group(0)

    return None

def extract_metadata(text):
    bedrooms, bathrooms, location, min_price, max_price = None, None, None, None, None

    # Bedrooms
    br_match = re.search(r'(\d+)\s*(?:BR|Bed|Beds|Bedroom|Bedrooms)', text, re.IGNORECASE)
    if br_match:
        bedrooms = int(br_match.group(1))

    # Bathrooms
    ba_match = re.search(r'(\d+(\.\d+)?)\s*(?:BA|Bath|Baths|Bathroom|Bathrooms)', text, re.IGNORECASE)
    if ba_match:
        bathrooms = float(ba_match.group(1))

    # Location extraction
    location = extract_location(text)

    # Prices
    prices = re.findall(r'\$([0-9]+(?:,[0-9]{3})*(?:\.\d{1,2})?)', text)
    prices = [float(p.replace(",", "")) for p in prices]
    if prices:
        if len(prices) == 1:
            min_price = 0
            max_price = prices[0]
        else:
            min_price = min(prices)
            max_price = max(prices)

    return  min_price, max_price,bedrooms, bathrooms, location