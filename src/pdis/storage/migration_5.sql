CREATE TABLE manual_listing_observation (
    id INTEGER PRIMARY KEY,
    listing_id TEXT NOT NULL,
    city TEXT NOT NULL CHECK(city IN ('부천시', '광명시')),
    checked_on TEXT NOT NULL,
    content_sha256 TEXT NOT NULL,
    content_json TEXT NOT NULL,
    raw_sha256 TEXT NOT NULL REFERENCES raw_artifact(sha256),
    record_number INTEGER NOT NULL CHECK(record_number >= 2),
    cancelled INTEGER NOT NULL DEFAULT 0 CHECK(cancelled IN (0, 1))
);

CREATE INDEX manual_listing_latest
    ON manual_listing_observation(listing_id, checked_on DESC, id DESC);

PRAGMA user_version = 5;
