import sqlite3

def init_db(db_path: str = "november_scrape.db"):
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    # Enforce foreign keys
    cur.execute("PRAGMA foreign_keys = ON;")

    # --- listings ---
    # images: JSON-encoded TEXT array of URLs (e.g., '["url1","url2",...]')
    # lease_*: store as ISO-8601 TEXT (YYYY-MM-DD)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS listings (
        listing_id   INTEGER PRIMARY KEY AUTOINCREMENT,
        text         TEXT,
        location     TEXT,
        price_min    REAL,
        price_max    REAL,
        beds         INTEGER,
        baths        INTEGER,
        fb_id        TEXT,              -- facebook post/user id if available
        fb_name      TEXT,              -- facebook user name if available

        lease_start  TEXT,              -- ISO date as TEXT (e.g., '2025-01-15')
        lease_end    TEXT,              -- ISO date as TEXT
        images       TEXT               -- JSON array of image URLs
    );
    """)

    # Optional: unique fb_id if you want to avoid re-inserting the same listing
    # cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_listings_fb_id ON listings(fb_id);")

    # --- sublessee_info ---
    # preferred_contact limited to 'phone' | 'email' | 'instagram'
    cur.execute("""
    CREATE TABLE IF NOT EXISTS sublessee_info (
        sub_id            INTEGER PRIMARY KEY AUTOINCREMENT,
        first_name        TEXT NOT NULL,
        last_name         TEXT NOT NULL,
        preferred_contact TEXT NOT NULL CHECK (preferred_contact IN ('phone','email','instagram')),
        contact_value     TEXT NOT NULL
    );
    """)

    # --- interest_form ---
    # composite primary key (listing_id, sub_id)
    # request_date defaults to current timestamp
    cur.execute("""
    CREATE TABLE IF NOT EXISTS interest_form (
        listing_id   INTEGER NOT NULL,
        sub_id       INTEGER NOT NULL,
        request_date TEXT    NOT NULL DEFAULT (datetime('now')),
        PRIMARY KEY (listing_id, sub_id),
        FOREIGN KEY (listing_id) REFERENCES listings(listing_id) ON DELETE CASCADE,
        FOREIGN KEY (sub_id)     REFERENCES sublessee_info(sub_id) ON DELETE CASCADE
    );
    """)

    # Helpful indexes for joins/lookups
    cur.execute("CREATE INDEX IF NOT EXISTS idx_interest_form_listing_id ON interest_form(listing_id);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_interest_form_sub_id     ON interest_form(sub_id);")

    conn.commit()
    return conn
#password supabase: Subleasadb@2025