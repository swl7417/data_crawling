ALTER TABLE collection_run RENAME TO collection_run_v1;

CREATE TABLE collection_run (
    id INTEGER PRIMARY KEY,
    source_code TEXT NOT NULL REFERENCES source(code),
    mode TEXT NOT NULL CHECK (mode IN ('import', 'replay', 'collect')),
    parent_run_id INTEGER REFERENCES collection_run(id),
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL CHECK (status IN ('running', 'success', 'empty', 'partial', 'failed', 'interrupted')),
    raw_sha256 TEXT REFERENCES raw_artifact(sha256),
    snapshot_id INTEGER REFERENCES hug_snapshot(id),
    error TEXT,
    query_json TEXT,
    new_count INTEGER,
    changed_count INTEGER,
    unchanged_count INTEGER,
    duplicate_count INTEGER,
    CHECK ((status = 'running') = (finished_at IS NULL)),
    CHECK ((mode = 'replay') = (parent_run_id IS NOT NULL))
);

INSERT INTO collection_run (
    id, source_code, mode, parent_run_id, started_at, finished_at,
    status, raw_sha256, snapshot_id, error
)
SELECT id, source_code, mode, parent_run_id, started_at, finished_at,
       status, raw_sha256, snapshot_id, error
FROM collection_run_v1;

DROP TABLE collection_run_v1;

CREATE INDEX collection_run_by_start ON collection_run (started_at);
CREATE INDEX collection_run_by_source_and_finish
    ON collection_run (source_code, mode, finished_at DESC, id DESC);

CREATE TABLE api_fetch_attempt (
    run_id INTEGER NOT NULL REFERENCES collection_run(id),
    page_number INTEGER NOT NULL,
    attempt_number INTEGER NOT NULL,
    attempted_at TEXT NOT NULL,
    http_status INTEGER,
    result_code TEXT,
    error TEXT,
    raw_sha256 TEXT REFERENCES raw_artifact(sha256),
    PRIMARY KEY (run_id, page_number, attempt_number)
);

CREATE TABLE notice (
    id INTEGER PRIMARY KEY,
    source_code TEXT NOT NULL REFERENCES source(code),
    external_id TEXT NOT NULL,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    UNIQUE (source_code, external_id)
);

CREATE TABLE notice_version (
    id INTEGER PRIMARY KEY,
    notice_id INTEGER NOT NULL REFERENCES notice(id),
    unit_id TEXT NOT NULL,
    version_number INTEGER NOT NULL,
    content_sha256 TEXT NOT NULL,
    content_json TEXT NOT NULL,
    UNIQUE (notice_id, unit_id, version_number)
);

CREATE TABLE notice_observation (
    run_id INTEGER NOT NULL REFERENCES collection_run(id),
    notice_version_id INTEGER NOT NULL REFERENCES notice_version(id),
    page_number INTEGER NOT NULL,
    attempt_number INTEGER NOT NULL,
    record_number INTEGER NOT NULL,
    PRIMARY KEY (run_id, page_number, record_number),
    FOREIGN KEY (run_id, page_number, attempt_number)
        REFERENCES api_fetch_attempt(run_id, page_number, attempt_number)
);

PRAGMA user_version = 2;
