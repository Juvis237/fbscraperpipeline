import os
import json
import re
from datetime import datetime, timezone

# Housing / sublease related signals ONLY
PATTERNS = [
    r"\bsublease\b", r"\bsublet\b", r"\bsubleasing\b",
    r"\broommate\b", r"\broommates\b",
    r"\brent\b",
    r"\bmove[- ]?in\b", r"\blease\b"
]

HOUSING_RE = re.compile("|".join(PATTERNS), re.IGNORECASE)

def extract_text(post: dict) -> str:
    return (post.get("text") or "").strip()

def is_housing_related(post: dict) -> bool:
    text = extract_text(post)
    if not text:
        return False
    return bool(HOUSING_RE.search(text))

def filter_file(input_json_path: str, output_json_path: str, log_path: str, debug: bool = True) -> dict:
    with open(input_json_path, "r", encoding="utf-8") as f:
        posts = json.load(f)

    filtered = [p for p in posts if is_housing_related(p)]

    with open(output_json_path, "w", encoding="utf-8") as f:
        json.dump(filtered, f, ensure_ascii=False, indent=2)

    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    log_line = (
        f"{ts} | IN={os.path.basename(input_json_path)} "
        f"OUT={os.path.basename(output_json_path)} "
        f"MATCHES={len(filtered)}/{len(posts)}\n"
    )

    with open(log_path, "a", encoding="utf-8") as logf:
        logf.write(log_line)

    if debug:
        print(f"🧹 [FILTER] {log_line.strip()}", flush=True)

    return {
        "input": input_json_path,
        "output": output_json_path,
        "matched": len(filtered),
        "total": len(posts),
    }
