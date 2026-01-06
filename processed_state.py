import os, json
from typing import Set

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

PROCESSED_FILE_DEFAULT = "processed_ids.json"

def load_processed_ids(filename: str = PROCESSED_FILE_DEFAULT) -> Set[str]:
    path = os.path.join(BASE_DIR, filename)
    if not os.path.exists(path):
        return set()
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return set(data.get("processed_ids", []))

def save_processed_ids(processed_ids: Set[str], filename: str = PROCESSED_FILE_DEFAULT) -> None:
    path = os.path.join(BASE_DIR, filename)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"processed_ids": sorted(list(processed_ids))}, f, indent=2)

def mark_processed(processed_ids: Set[str], uid: str) -> None:
    processed_ids.add(uid)
