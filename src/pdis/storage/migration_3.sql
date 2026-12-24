CREATE TABLE notice_attachment (
    id INTEGER PRIMARY KEY,
    notice_id INTEGER REFERENCES notice(id),
    archive_folder TEXT NOT NULL,
    filename TEXT NOT NULL,
    origin_url TEXT,
    file_url TEXT,
    raw_sha256 TEXT NOT NULL REFERENCES raw_artifact(sha256),
    imported_at TEXT NOT NULL,
    UNIQUE (archive_folder, raw_sha256)
);

CREATE INDEX notice_attachment_by_notice ON notice_attachment (notice_id, id);

CREATE TABLE pdf_extraction (
    raw_sha256 TEXT NOT NULL REFERENCES raw_artifact(sha256),
    parser_version INTEGER NOT NULL,
    parsed_at TEXT NOT NULL,
    result_json TEXT NOT NULL,
    PRIMARY KEY (raw_sha256, parser_version)
);

PRAGMA user_version = 3;
