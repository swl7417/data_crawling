from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPSConnection
from urllib.parse import unquote, urlencode, urlsplit

from pdis.housing.sources.public_api import ApiSource


@dataclass(frozen=True)
class HttpResponse:
    status: int
    body: bytes
    retry_after: str | None = None


def request_page(source: ApiSource, parameters: dict, key: str) -> HttpResponse:
    endpoint = urlsplit(source.endpoint)
    query = urlencode({**parameters, "serviceKey": unquote(key)})
    connection = HTTPSConnection(endpoint.hostname, port=endpoint.port, timeout=8)
    try:
        connection.connect()
        connection.sock.settimeout(15)
        connection.request("GET", f"{endpoint.path}?{query}", headers={"Accept": "application/json"})
        with connection.getresponse() as response:
            return HttpResponse(response.status, response.read(), response.getheader("Retry-After"))
    finally:
        connection.close()


def retry_delay(header: str | None, attempt: int) -> float:
    if not header:
        return 2 ** (attempt - 1)
    if header.strip().isdecimal():
        return int(header)
    try:
        when = parsedate_to_datetime(header)
        if when.tzinfo is not None:
            return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())
    except (ValueError, OverflowError):
        pass
    return 2 ** (attempt - 1)
