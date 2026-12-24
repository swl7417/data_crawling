import sqlite3
from pathlib import Path

from pdis.housing.sources import hug
from pdis.storage.database import attach_raw, finish_run, get_run, save_hug_snapshot, start_run
from pdis.storage.raw import RawIntegrityError, read_raw, save_raw


def run_hug(
    database: sqlite3.Connection,
    data_dir: Path,
    *,
    source_file: Path | None = None,
    replay_id: int | None = None,
) -> dict:
    if (source_file is None) == (replay_id is None):
        raise ValueError("select either a local HUG CSV or a run to replay")
    if replay_id is not None:
        original = get_run(database, replay_id)
        if original is None or original["source_code"] != hug.CODE or original["raw_sha256"] is None:
            raise ValueError("the requested run has no stored HUG source file")

    run_id = start_run(database, replay_id)
    try:
        if replay_id is None:
            raw = source_file.read_bytes()
            digest, path = save_raw(data_dir, raw)
            attach_raw(database, run_id, digest, path, len(raw))
        else:
            digest = original["raw_sha256"]
            attach_raw(database, run_id, digest, original["relative_path"], original["size_bytes"])
            raw = read_raw(data_dir, digest)
        snapshot = hug.parse_csv(raw)
        save_hug_snapshot(database, run_id, digest, snapshot)
    except KeyboardInterrupt:
        with database:
            finish_run(database, run_id, "interrupted", error="stopped by keyboard interrupt")
        raise
    except (OSError, hug.HugFormatError, sqlite3.Error) as error:
        # File-system exceptions can include a private absolute path.
        reason = str(error) if isinstance(error, (hug.HugFormatError, RawIntegrityError)) else type(error).__name__
        with database:
            finish_run(database, run_id, "failed", error=reason)
    return get_run(database, run_id)
