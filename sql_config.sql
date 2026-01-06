-- Optional but recommended
-- CREATE DATABASE subleasa_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
-- USE subleasa_db;

-- -----------------------------
-- listings
-- -----------------------------
CREATE TABLE IF NOT EXISTS listings (
  listing_id   INT AUTO_INCREMENT PRIMARY KEY,
  text         LONGTEXT,
  location     TEXT,
  price_min    DOUBLE,
  price_max    DOUBLE,
  beds         INT,
  baths        INT,
  fb_id        VARCHAR(255),   -- facebook post/user id if available
  fb_name      VARCHAR(255),   -- facebook user name if available
  lease_start  VARCHAR(10),    -- 'YYYY-MM-DD'
  lease_end    VARCHAR(10),    -- 'YYYY-MM-DD'
  images       LONGTEXT        -- JSON array as string
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Optional: prevent re-inserting same FB post
CREATE UNIQUE INDEX idx_listings_fb_id ON listings(fb_id);

-- -----------------------------
-- sublessee_info
-- -----------------------------
CREATE TABLE IF NOT EXISTS sublessee_info (
  sub_id            INT AUTO_INCREMENT PRIMARY KEY,
  first_name        VARCHAR(255) NOT NULL,
  last_name         VARCHAR(255) NOT NULL,
  preferred_contact ENUM('phone','email','instagram') NOT NULL,
  contact_value     VARCHAR(255) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

-- -----------------------------
-- interest_form
-- -----------------------------
CREATE TABLE IF NOT EXISTS interest_form (
  listing_id   INT NOT NULL,
  sub_id       INT NOT NULL,
  request_date DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (listing_id, sub_id),
  CONSTRAINT fk_interest_listing
    FOREIGN KEY (listing_id) REFERENCES listings(listing_id) ON DELETE CASCADE,
  CONSTRAINT fk_interest_sub
    FOREIGN KEY (sub_id) REFERENCES sublessee_info(sub_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE INDEX idx_interest_form_listing_id ON interest_form(listing_id);
CREATE INDEX idx_interest_form_sub_id     ON interest_form(sub_id);

-- -----------------------------
-- reviews (one per (sub_id, listing_id))
-- -----------------------------
CREATE TABLE IF NOT EXISTS reviews (
  sub_id      INT NOT NULL,
  listing_id  INT NOT NULL,
  rating      INT NOT NULL,
  comment     TEXT,
  PRIMARY KEY (sub_id, listing_id),
  CONSTRAINT fk_reviews_sub
    FOREIGN KEY (sub_id) REFERENCES sublessee_info(sub_id) ON DELETE CASCADE,
  CONSTRAINT fk_reviews_listing
    FOREIGN KEY (listing_id) REFERENCES listings(listing_id) ON DELETE CASCADE,
  CONSTRAINT chk_reviews_rating
    CHECK (rating BETWEEN 1 AND 5)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

-- -----------------------------
-- verified (one row per listing)
-- -----------------------------
CREATE TABLE IF NOT EXISTS verified (
  listing_id INT PRIMARY KEY,
  status     TINYINT NOT NULL DEFAULT 0,
  CONSTRAINT fk_verified_listing
    FOREIGN KEY (listing_id) REFERENCES listings(listing_id) ON DELETE CASCADE,
  CONSTRAINT chk_verified_status
    CHECK (status IN (0,1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

-- -----------------------------
-- owner (map listing to owner_id string)
-- -----------------------------
CREATE TABLE IF NOT EXISTS owner (
  listing_id INT NOT NULL,
  owner_id   VARCHAR(255) NOT NULL,
  PRIMARY KEY (listing_id, owner_id),
  CONSTRAINT fk_owner_listing
    FOREIGN KEY (listing_id) REFERENCES listings(listing_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;
