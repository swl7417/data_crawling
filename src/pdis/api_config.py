import os
from configparser import ConfigParser, Error
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlsplit

from pdis.housing.sources.public_api import ApiSource

DEFAULT_API_CONFIG = Path("config/local/apis.ini")


class MissingApiKey(ValueError):
    """An API operation has no configured service key."""


def api_connection(source: ApiSource, config_path: Path | None) -> tuple[ApiSource, str]:
    path = DEFAULT_API_CONFIG if config_path is None else config_path
    config = ConfigParser(interpolation=None)
    try:
        with path.open(encoding="utf-8-sig") as stream:
            config.read_file(stream)
    except FileNotFoundError:
        if config_path is not None:
            raise ValueError(f"API config file not found: {path}") from None
    except (Error, OSError, UnicodeError):
        # INI parser errors can include the line containing a service key.
        raise ValueError(f"could not read API config as UTF-8 INI: {path}") from None

    if config.defaults():
        raise ValueError(f"put API settings under [{source.code}], not [DEFAULT]: {path}")
    endpoint = config.get(source.code, "endpoint", fallback="").strip() or source.endpoint
    key = config.get(source.code, "service_key", fallback="").strip()
    try:
        address = urlsplit(endpoint)
        port = address.port
        valid_endpoint = (
            not any(character.isspace() or ord(character) < 32 for character in endpoint)
            and address.scheme == "https"
            and address.hostname
            and address.path
            and address.username is None
            and (port is None or port > 0)
            and "?" not in endpoint
            and "#" not in endpoint
        )
    except ValueError:
        valid_endpoint = False
    if not valid_endpoint:
        raise ValueError(f"[{source.code}] endpoint must be an HTTPS operation URL without credentials, query, or fragment")
    if endpoint == source.endpoint:
        key = key or os.environ.get(source.key_variable, "").strip()
    if not key:
        fallback = f" or set {source.key_variable}" if endpoint == source.endpoint else ""
        raise MissingApiKey(f"set service_key under [{source.code}] in {path}{fallback}")
    if any(character.isspace() for character in key):
        raise ValueError(f"[{source.code}] service_key must be a single token")
    return replace(source, endpoint=endpoint), key
