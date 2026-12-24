CREATE TABLE IF NOT EXISTS source (
    code TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    dataset_url TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS raw_artifact (
    sha256 TEXT PRIMARY KEY,
    relative_path TEXT NOT NULL UNIQUE,
    size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0)
);

CREATE TABLE IF NOT EXISTS hug_snapshot (
    id INTEGER PRIMARY KEY,
    raw_sha256 TEXT NOT NULL REFERENCES raw_artifact(sha256),
    parser_version INTEGER NOT NULL,
    encoding TEXT NOT NULL,
    UNIQUE (raw_sha256, parser_version)
);

CREATE TABLE IF NOT EXISTS hug_snapshot_row (
    snapshot_id INTEGER NOT NULL REFERENCES hug_snapshot(id),
    record_number INTEGER NOT NULL CHECK (record_number >= 2),
    announced_date TEXT,
    announced_time TEXT,
    application_start_date TEXT,
    application_start_time TEXT,
    application_end_date TEXT,
    application_end_time TEXT,
    expected_winner_date TEXT,
    documents_candidate_date TEXT,
    region_name TEXT,
    district_name TEXT,
    exclusive_area_sqm TEXT,
    deposit_krw INTEGER CHECK (deposit_krw >= 0),
    dwelling_type TEXT,
    contract_start_date TEXT,
    contract_end_date TEXT,
    PRIMARY KEY (snapshot_id, record_number)
);

CREATE TABLE IF NOT EXISTS hug_snapshot_issue (
    snapshot_id INTEGER NOT NULL REFERENCES hug_snapshot(id),
    record_number INTEGER NOT NULL CHECK (record_number >= 2),
    reason TEXT NOT NULL,
    PRIMARY KEY (snapshot_id, record_number)
);

CREATE TABLE IF NOT EXISTS collection_run (
    id INTEGER PRIMARY KEY,
    source_code TEXT NOT NULL REFERENCES source(code),
    mode TEXT NOT NULL CHECK (mode IN ('import', 'replay')),
    parent_run_id INTEGER REFERENCES collection_run(id),
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL CHECK (status IN ('running', 'success', 'empty', 'partial', 'failed', 'interrupted')),
    raw_sha256 TEXT REFERENCES raw_artifact(sha256),
    snapshot_id INTEGER REFERENCES hug_snapshot(id),
    error TEXT,
    CHECK ((status = 'running') = (finished_at IS NULL)),
    CHECK ((mode = 'replay') = (parent_run_id IS NOT NULL))
);

CREATE INDEX IF NOT EXISTS collection_run_by_start ON collection_run (started_at);
CREATE INDEX IF NOT EXISTS collection_run_by_source_and_finish
    ON collection_run (source_code, mode, finished_at DESC, id DESC);

PRAGMA user_version = 1;
