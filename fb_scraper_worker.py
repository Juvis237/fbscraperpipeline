import os, json
from datetime import datetime, timezone
from apify_client import ApifyClientAsync

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
print("BASE_DIR =", BASE_DIR,flush=True)

def utc_now_iso():
    return datetime.now(timezone.utc).isoformat()

def load_state(filename: str) -> set:
    path = os.path.join(BASE_DIR, filename)
    if not os.path.exists(path):
        return set()
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return set(data.get("seen_ids", []))

def save_state(filename: str, seen_ids: set) -> None:
    path = os.path.join(BASE_DIR, filename)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"seen_ids": sorted(list(seen_ids))}, f, indent=2)

def ensure_out_dir(dir_name: str) -> str:
    out_dir = os.path.join(BASE_DIR, dir_name)
    os.makedirs(out_dir, exist_ok=True)
    return out_dir

def safe_id(item: dict) -> str | None:
    return (
        item.get("legacyId")
        or item.get("facebookId")
        or item.get("id")
        or item.get("url")
    )


async def fetch_group_items(client: ApifyClientAsync, group_url: str, results_limit: int, view_option: str):
    actor_client = client.actor("apify/facebook-groups-scraper")

    run_input = {
        "startUrls": [{"url": group_url}],
        "resultsLimit": results_limit,
        "viewOption": view_option,
    }

    run = await actor_client.call(run_input=run_input)
    if run is None:
        return []

    dataset_client = client.dataset(run["defaultDatasetId"])
    page = await dataset_client.list_items()
    return page.items

async def run_once(token: str, groups: list[dict], state_file: str, results_limit: int, view_option: str):
    client = ApifyClientAsync(token)

    seen = load_state(state_file)
    new_seen = set(seen)

    all_new_items = []

    for g in groups:
        group_url = g["url"]
        city = g["city"]

        items = await fetch_group_items(client, group_url, results_limit, view_option)

        for it in items:
            it_id = safe_id(it)
            if it_id and it_id in new_seen:
                continue
            if it_id:
                new_seen.add(it_id)

            it["_meta"] = {
                "city": city,
                "group_url": group_url,
                "scraped_at": utc_now_iso(),
            }
            all_new_items.append(it)

    save_state(state_file, new_seen)

    if not all_new_items:
        print("ℹ️ No new items this run. Skipping raw file write.", flush=True)

        return {
            "written": None,
            "new_items": 0,
            "seen_total": len(new_seen),
        }

    # ✅ Write output (timestamped)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_dir = ensure_out_dir("outputs")
    out_path = os.path.join(out_dir, f"fb_groups_{ts}.json")
    print("WROTE JSON TO:", out_path, flush=True)


    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(all_new_items, f, ensure_ascii=False, indent=2)


    print("WROTE JSON TO:", out_path)  # <-- add this so you can see the exact location
    return {"written": out_path, "new_items": len(all_new_items), "seen_total": len(new_seen)}
