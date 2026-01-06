import os
import pymysql

def init_db_mysql():
    """
    MySQL init for PythonAnywhere.
    Set env vars:
      MYSQL_HOST, MYSQL_USER, MYSQL_PASSWORD, MYSQL_DB
    """
    conn = pymysql.connect(
        host=os.getenv("MYSQL_HOST", "juvis237.mysql.pythonanywhere-services.com"),
        user=os.getenv("MYSQL_USER", "juvis237"),
        password=os.getenv("MYSQL_PASSWORD", "Mysqlserver@2025"),
        database=os.getenv("MYSQL_DB", "juvis237$subleasadb"),
        charset="utf8mb4",
        autocommit=True,
        cursorclass=pymysql.cursors.DictCursor,  # returns dict rows (nice)
    )

    with conn.cursor() as cur:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS listings (
          listing_id   INT AUTO_INCREMENT PRIMARY KEY,
          text         TEXT,
          location     VARCHAR(255),
          price_min    DOUBLE NULL,
          price_max    DOUBLE NULL,
          beds         INT NULL,
          baths        INT NULL,
          fb_id        VARCHAR(255) NULL,
          fb_name      VARCHAR(255) NULL,
          lease_start  DATE NULL,
          lease_end    DATE NULL,
          images       LONGTEXT NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
        """)

        cur.execute("""
        CREATE TABLE IF NOT EXISTS sublessee_info (
          sub_id            INT AUTO_INCREMENT PRIMARY KEY,
          first_name        VARCHAR(255) NOT NULL,
          last_name         VARCHAR(255) NOT NULL,
          preferred_contact ENUM('phone','email','instagram') NOT NULL,
          contact_value     VARCHAR(255) NOT NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
        """)

        cur.execute("""
        CREATE TABLE IF NOT EXISTS interest_form (
          listing_id   INT NOT NULL,
          sub_id       INT NOT NULL,
          request_date TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
          PRIMARY KEY (listing_id, sub_id),
          CONSTRAINT fk_interest_listing
            FOREIGN KEY (listing_id) REFERENCES listings(listing_id) ON DELETE CASCADE,
          CONSTRAINT fk_interest_sub
            FOREIGN KEY (sub_id) REFERENCES sublessee_info(sub_id) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
        """)


    return conn
