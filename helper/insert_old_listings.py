import csv
from db_mysql import init_db_mysql

CSV_PATH = "/home/juvis237/permanentLink/cleaned_listings.csv"
TARGET_TABLE = "old_listings"
BATCH_SIZE = 500

def to_date(val: str):
    """Convert CSV date to YYYY-MM-DD or None."""
    if val is None:
        return None
    s = str(val).strip()
    if s == "" or s.lower() in {"none", "null", "nan"}:
        return None

    # Already MySQL-friendly
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return s[:10]

    # Try common formats
    for fmt in ("%m/%d/%Y", "%m/%d/%y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass

    # If unparseable, store NULL
    return None

def norm_int(val):
    s = str(val).strip() if val is not None else ""
    if s == "" or s.lower() in {"none", "null", "nan"}:
        return None
    try:
        return int(float(s))
    except ValueError:
        return None

def norm_float(val):
    s = str(val).strip() if val is not None else ""
    if s == "" or s.lower() in {"none", "null", "nan"}:
        return None
    try:
        return float(s)
    except ValueError:
        return None

def main():
    conn = init_db_mysql()

    with conn.cursor() as cur:
        # Ensure old_listings exists with same schema
        cur.execute("CREATE TABLE IF NOT EXISTS old_listings LIKE listings;")

    inserted = 0

    with open(CSV_PATH, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        # Expecting headers that match these names
        expected_cols = [
            "listing_id", "text", "location", "price_min", "price_max",
            "beds", "baths", "fb_id", "fb_name", "lease_start", "lease_end", "images"
        ]

        # Build insert (explicit columns = safer)
        col_list = ", ".join(f"`{c}`" for c in expected_cols)
        placeholders = ", ".join(["%s"] * len(expected_cols))
        sql = f"INSERT INTO `{TARGET_TABLE}` ({col_list}) VALUES ({placeholders})"

        batch = []
        for row in reader:
            batch.append((
                norm_int(row.get("listing_id")),                  # allow explicit IDs
                row.get("text"),
                row.get("location"),
                norm_float(row.get("price_min")),
                norm_float(row.get("price_max")),
                norm_int(row.get("beds")),
                norm_int(row.get("baths")),
                row.get("fb_id"),
                row.get("fb_name"),
                to_date(row.get("lease_start")),
                to_date(row.get("lease_end")),
                row.get("images"),
            ))

            if len(batch) >= BATCH_SIZE:
                with conn.cursor() as cur:
                    cur.executemany(sql, batch)
                inserted += len(batch)
                batch.clear()
                print(f"Inserted {inserted} rows...")

        if batch:
            with conn.cursor() as cur:
                cur.executemany(sql, batch)
            inserted += len(batch)

    print(f"✅ Done. Inserted {inserted} rows into {TARGET_TABLE}.")
    conn.close()

if __name__ == "__main__":
    main()