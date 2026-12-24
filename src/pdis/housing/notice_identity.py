import re
from urllib.parse import parse_qs, urlsplit


def gh_url_key(url: str) -> str | None:
    parsed = urlsplit(url)
    section = re.fullmatch(r"/sb/sr/sr(715[05])/selectPbancDetailView\.do", parsed.path)
    query = parse_qs(parsed.query)
    number = query.get("pbancNo", [""])[0]
    kind = query.get("pbancKndCd", [""])[0]
    if parsed.hostname == "apply.gh.or.kr" and section and number.isdecimal() and kind.isdecimal():
        return f"{section[1]}:{kind}:{number}"
    return None


def sh_url_key(url: str) -> str | None:
    parsed = urlsplit(url)
    sequence = parse_qs(parsed.query).get("seq", [""])[0]
    if parsed.hostname in {"i-sh.co.kr", "www.i-sh.co.kr"} and parsed.path.endswith("/view.do") and sequence.isdecimal():
        return sequence
    return None


def notice_key(source: str, external_id: str, fields: dict) -> tuple[str, str]:
    if source == "myhome" and fields.get("publisher_url"):
        try:
            url = urlsplit(fields["publisher_url"])
            if key := gh_url_key(fields["publisher_url"]):
                return "gh", key
            if key := sh_url_key(fields["publisher_url"]):
                return "sh_portal", key
        except ValueError:
            return source, external_id
        if url.hostname == "apply.lh.or.kr":
            values = {key.lower(): items[0] for key, items in parse_qs(url.query).items()}
            if values.get("panid") and values.get("ccrcnntsysdscd"):
                return "lh", f"{values['ccrcnntsysdscd']}:{values['panid']}"
    return source, external_id
