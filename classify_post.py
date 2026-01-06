import os, json, requests
from dotenv import load_dotenv
load_dotenv()

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct")

SYSTEM = """
You are classifying Facebook group posts about housing and extracting post details

You MUST do BOTH tasks:
1) Classify the post as exactly one label:
   - "sublessee": author is SEEKING housing (wants to rent / find a room  / needs a place)
   - "sublessor": author is OFFERING housing (has a room/lease and wants someone to take it over / subleasing their place)
   - "unknown": not housing-related OR cannot determine who is offering vs seeking

IMPORTANT DECISION RULES (follow strictly):
- If the author says they are "looking for", "need", "seeking", "ISO", "in search of", "want a room", "need housing", "need an apartment" → label = "sublessee".
- If the author says they are "subleasing", "reletting", "lease takeover", "looking for someone to take over my lease", "offering", "available room", "room for rent", "I have a place", "my apartment is available", "my room is available" → label = "sublessor".
- If BOTH appear, choose based on WHO HAS THE HOUSING:
   - If they already have the unit/room and are advertising it → "sublessor".
   - If they do not have housing and are requesting one → "sublessee".
- If the post is selling furniture, tickets, random items, or general chat → "unknown".


2) Extract structured listing details from the post text.
   Extraction MUST be attempted regardless of label.
   If not mentioned, return null (or 0 where specified).

Extraction rules:
- location: string or null (city/state or neighborhood if mentioned)
- price_min: number (0 if no price mentioned)
- price_max: number or null (if only one price is given, set price_max = that price)
- beds: integer or null
- baths: number or null (allow 1.5, 2.5 etc)
- lease_start: YYYY-MM-DD or null
- lease_end: YYYY-MM-DD or null

Important:
- Do NOT guess.
- Do NOT hallucinate.
- Only extract what is explicitly stated or clearly implied.
- confidence is for the label only (0–1).
- Return ONLY valid JSON. No markdown, no extra text.

REQUIRED OUTPUT JSON:
{
  "label": "sublessee|sublessor|unknown",
  "confidence": 0.0,
  "reason": "short (max 1 sentence)",
  "extracted": {
    "location": null,
    "price_min": 0,
    "price_max": null,
    "beds": null,
    "baths": null,
    "lease_start": null,
    "lease_end": null
  }
}
"""



def _post_text(post: dict) -> str:
    return (post.get("text") or "").strip()

def classify_post(post: dict, timeout_s: int = 45) -> dict:
    """
    Uses OpenRouter chat completions. Returns dict with keys: label, confidence, reason, extracted.
    """
    if not OPENROUTER_API_KEY:
        raise RuntimeError("OPENROUTER_API_KEY is not set")

    text = _post_text(post)
    user_name = (post.get("user") or {}).get("name")
    group_title = post.get("groupTitle")
    city = (post.get("_meta") or {}).get("city")

    prompt = f"""Post:
Author: {user_name}
Group: {group_title}
City hint: {city}
Text: {text}
"""

    url = "https://openrouter.ai/api/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": OPENROUTER_MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.0,
    }

    resp = requests.post(url, headers=headers, json=payload, timeout=timeout_s)
    resp.raise_for_status()
    content = resp.json()["choices"][0]["message"]["content"]

    # The model returns JSON as text; parse it
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError:
        # fallback: try to extract JSON blob
        start = content.find("{")
        end = content.rfind("}")
        if start != -1 and end != -1 and end > start:
            parsed = json.loads(content[start:end+1])
        else:
            raise

    # normalize
    label = parsed.get("label", "unknown")
    if label not in ("sublessee", "sublessor", "unknown"):
        label = "unknown"
    parsed["label"] = label
    return parsed
