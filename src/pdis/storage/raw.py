import os
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile


class RawIntegrityError(OSError):
    """Stored bytes do not match their recorded hash."""


def raw_location(data_dir: Path, digest: str, relative_path: str | Path | None = None) -> Path:
    if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
        raise RawIntegrityError("invalid stored file hash")
    root = data_dir.resolve()
    relative = Path(relative_path) if relative_path is not None else Path("raw") / digest[:2] / digest
    if relative.is_absolute() or not (root / relative).resolve().is_relative_to(root):
        raise RawIntegrityError("stored file path is outside the data directory")
    return root / relative


def read_raw(data_dir: Path, digest: str, *, relative_path: str | Path | None = None) -> bytes:
    raw = raw_location(data_dir, digest, relative_path).read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise RawIntegrityError("stored file hash differs from its recorded hash")
    return raw


def save_raw(data_dir: Path, raw: bytes, *, relative_path: Path | None = None) -> tuple[str, str]:
    digest = sha256(raw).hexdigest()
    relative = relative_path if relative_path is not None else Path("raw") / digest[:2] / digest
    final = raw_location(data_dir, digest, relative)
    final.parent.mkdir(parents=True, exist_ok=True)
    if final.exists():
        read_raw(data_dir, digest, relative_path=relative)
        return digest, relative.as_posix()

    temporary = None
    try:
        with NamedTemporaryFile(dir=final.parent, prefix=".incoming-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(final)
    except OSError:
        if not final.exists():
            raise
        read_raw(data_dir, digest, relative_path=relative)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return digest, relative.as_posix()
