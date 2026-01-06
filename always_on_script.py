print("THE MAIN FILE IS LOADED", flush=True)

import os
import time
import json
import asyncio
from datetime import datetime, timezone
from dotenv import load_dotenv

from fb_scraper_worker import run_once
from post_filter import filter_file

from scraper_config import GROUPS, RESULTS_LIMIT, VIEW_OPTION, RUN_EVERY_MINUTES, STATE_FILE

from classify_post import classify_post
from handle_sublessee import notify_sublessee, send_sublessee_alert_parallel, MAX_EMAIL_CONCURRENCY, TEST_EMAILS
from handle_sublessor import insert_sublessor_post
from db_mysql import init_db_mysql


# -----------------------------
# Paths anchored to this file
# -----------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

OUTPUTS_DIR = os.path.join(BASE_DIR, "outputs")
FILTERED_DIR = os.path.join(BASE_DIR, "outputs_filtered")

FILTER_LOG_PATH = os.path.join(BASE_DIR, "sublease_filter_log.txt")

PROCESSED_STATE_FILE = os.path.join(BASE_DIR, "processed_ids.json")
PROCESSING_ERROR_LOG = os.path.join(BASE_DIR, "processing_errors.log")

DB_PATH = os.path.join(BASE_DIR, "november_scrape.db")


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def filtered_name(raw_path: str) -> str:
    base = os.path.basename(raw_path).replace(".json", "")
    return os.path.join(FILTERED_DIR, f"{base}_filtered.json")


def stable_post_id(post: dict) -> str | None:
    # Your scraped sample includes: legacyId, id, url
    return post.get("legacyId") or post.get("id") or post.get("url")


def load_processed_ids(path: str) -> set[str]:
    if not os.path.exists(path):
        return set()
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        ids = data.get("processed_ids", [])
        return set(ids) if isinstance(ids, list) else set()
    except Exception:
        # If file got corrupted, don't crash your always-on
        return set()


def save_processed_ids(path: str, processed: set[str]) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"processed_ids": sorted(processed)}, f, indent=2)
    os.replace(tmp, path)


def append_error_log(message: str) -> None:
    stamp = datetime.now(timezone.utc).isoformat()
    with open(PROCESSING_ERROR_LOG, "a", encoding="utf-8") as f:
        f.write(f"[{stamp}] {message}\n")


async def process_filtered_file(filtered_path: str, conn, image_api_base: str, processed_ids: set[str]) -> dict:
    """
    Loads filtered posts and routes them:
      - sublessee -> email notification
      - sublessor -> refresh images -> insert into sqlite -> add to FAISS
    Updates processed_ids only on success.
    """
    if not os.path.exists(filtered_path):
        return {"ok": False, "error": f"filtered file missing: {filtered_path}"}

    try:
        with open(filtered_path, "r", encoding="utf-8") as f:
            posts = json.load(f)
    except Exception as e:
        return {"ok": False, "error": f"failed to load filtered json: {e}"}

    if not isinstance(posts, list) or not posts:
        return {"ok": True, "posts": 0, "processed": 0, "skipped": 0}

    processed_count = 0
    skipped_count = 0

    # We'll queue sublessee notifications and send them concurrently after the loop
    sublessee_queue: list[tuple[dict, str]] = []

    for post in posts:
        try:
            post_uid = stable_post_id(post)
            if not post_uid:
                skipped_count += 1
                append_error_log("SKIP: no stable id found on post")
                continue

            if post_uid in processed_ids:
                skipped_count += 1
                continue

           # text = (post.get("text") or "").strip() // Not needed, pass the full post

            # 1) classify (your LLM module)
            classify_output = classify_post(post)

            label = (classify_output or {}).get("label", "unknown")

            # 2) route
            if label == "sublessee":
                print("It was a sublessee", flush=True)
                #notify_sublessee(post)
                #processed_ids.add(post_uid)
                #processed_count += 1
                # add to queue to send
                sublessee_queue.append((post, post_uid))

            elif label == "sublessor":
                print("It was a sublessor", flush=True)
                if not image_api_base:
                    raise RuntimeError("IMAGE_API_BASE missing (needed for /upload-images refresh)")

                _listing_id = insert_sublessor_post(
                    conn=conn,
                    post=post,
                    classify_output=classify_output,
                    image_api_base=image_api_base,
                    image_endpoint="/upload-images",
                    embed_endpoint="/embed",
                )
                processed_ids.add(post_uid)
                processed_count += 1

            else:
                print("It was a unknown", flush=True)
                # unknown -> mark processed so we don't re-run forever
                processed_ids.add(post_uid)
                processed_count += 1

        except Exception as e:
            # Do NOT mark processed if it failed
            skipped_count += 1
            append_error_log(f"ERROR processing post: {repr(e)} | post_uid={stable_post_id(post)}")
    # --- SEND SUBLESSEE EMAILS IN PARALLEL (bounded concurrency) ---
    emails_sent = 0
    emails_failed = 0
      # Send all queued sublessee emails (per post), in parallel across recipients
    if sublessee_queue:
        for post, uid in sublessee_queue:
            try:
                await send_sublessee_alert_parallel(post)
                processed_ids.add(uid)
                processed_count += 1
                emails_sent += len(TEST_EMAILS)
            except Exception as e:
                # don't mark processed if send fails
                emails_failed += len(TEST_EMAILS)
                skipped_count += 1
                append_error_log(f"ERROR notify_sublessee parallel: {repr(e)} | post_uid={uid}")

    return {
        "ok": True,
        "posts": len(posts),
        "processed": processed_count,
        "skipped": skipped_count,
        "emails_sent": emails_sent,
        "emails_failed": emails_failed,
    }

    #return {"ok": True, "posts": len(posts), "processed": processed_count, "skipped": skipped_count}


def main():
    load_dotenv()

    TOKEN = os.getenv("APIFY_TOKEN")
    IMAGE_API_BASE = os.getenv("IMAGE_API_BASE")  # ex: https://yourimageapi.pythonanywhere.com
    # Email env vars are read inside handle_sublessee.py

    if not TOKEN:
        raise RuntimeError("APIFY_TOKEN not set")

    # Ensure dirs exist (PythonAnywhere-safe)
    os.makedirs(OUTPUTS_DIR, exist_ok=True)
    os.makedirs(FILTERED_DIR, exist_ok=True)

    # Init DB once
    conn = init_db_mysql()

    # Load processed ids once (we will re-save each cycle)
    processed_ids = load_processed_ids(PROCESSED_STATE_FILE)

    print("\n========================================", flush=True)
    print(f"✅ [BOOT] Always-on scraper STARTED/RESTARTED at {now()}", flush=True)
    print(f"✅ [BOOT] BASE_DIR={BASE_DIR}", flush=True)
    print(f"✅ [BOOT] OUTPUTS_DIR={OUTPUTS_DIR}", flush=True)
    print(f"✅ [BOOT] FILTERED_DIR={FILTERED_DIR}", flush=True)
    print(f"✅ [BOOT] Groups={len(GROUPS)} | Every={RUN_EVERY_MINUTES} min", flush=True)
    print(f"✅ [BOOT] DB_PATH={DB_PATH}", flush=True)
    print(f"✅ [BOOT] processed_ids_loaded={len(processed_ids)}", flush=True)
    print("========================================\n", flush=True)

  #  proc_report = process_filtered_file(
  #                  filtered_path="/home/juvis237/permanentLink/outputs_filtered/fb_groups_20251218_113024_filtered.json",
  #                  conn=conn,
  #                  image_api_base=IMAGE_API_BASE,
 #                   processed_ids=processed_ids,
  #              )
   # print("report", proc_report)
#    return
    cycle = 0
    while True:
        cycle += 1
        print(f"\n🔁 [CYCLE {cycle}] Starting scrape cycle at {now()}", flush=True)

        try:
            report = asyncio.run(
                run_once(
                    token=TOKEN,
                    groups=GROUPS,
                    state_file=STATE_FILE,
                    results_limit=RESULTS_LIMIT,
                    view_option=VIEW_OPTION,
                )
            )

            new_items = report.get("new_items", 0)
            raw_path = report.get("written")

            print(f"📌 [CYCLE {cycle}] Report: {report}", flush=True)

            if new_items == 0:
                print(f"ℹ️ [CYCLE {cycle}] No new listings found. Skipping filter + processing.", flush=True)
                save_processed_ids(PROCESSED_STATE_FILE, processed_ids)

            elif not raw_path or not os.path.exists(raw_path):
                print(f"⚠️ [CYCLE {cycle}] Expected raw file missing: {raw_path}", flush=True)
                append_error_log(f"Raw file missing: {raw_path}")
                save_processed_ids(PROCESSED_STATE_FILE, processed_ids)

            else:
                # 1) Filter
                out_path = filtered_name(raw_path)
                filter_report = filter_file(
                    input_json_path=raw_path,
                    output_json_path=out_path,
                    log_path=FILTER_LOG_PATH,
                    debug=True,
                )
                print(f"✅ [CYCLE {cycle}] Filter complete: {filter_report}", flush=True)

                # 2) Process filtered file
                proc_report = asyncio.run(
                        process_filtered_file(
                        filtered_path=out_path,
                        conn=conn,
                        image_api_base=IMAGE_API_BASE,
                        processed_ids=processed_ids,
                    )
                )

                print(f"✅ [CYCLE {cycle}] Processing complete: {proc_report}", flush=True)

                # Persist processed ids after each cycle
                save_processed_ids(PROCESSED_STATE_FILE, processed_ids)

        except Exception as e:
            print(f"❌ [CYCLE {cycle}] ERROR at {now()}: {repr(e)}", flush=True)
            append_error_log(f"CYCLE ERROR: {repr(e)}")
            # still try saving state
            try:
                save_processed_ids(PROCESSED_STATE_FILE, processed_ids)
            except Exception:
                pass

        sleep_s = RUN_EVERY_MINUTES * 60
        print(f"⏳ [CYCLE {cycle}] Sleeping {sleep_s}s. Next run in ~{RUN_EVERY_MINUTES} min", flush=True)
        time.sleep(sleep_s)


if __name__ == "__main__":
    main()
