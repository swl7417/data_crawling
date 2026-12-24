from dataclasses import dataclass
from pathlib import PurePosixPath
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser

PUBLIC_HOSTS = {
    "apply.gh.or.kr", "apply-cdn.gh.or.kr", "apply.lh.or.kr",
    "www.myhome.go.kr", "www.khug.or.kr",
    "www.mss.go.kr",
    "housing.seoul.go.kr",
}
USER_AGENT = "PDIS-PublicNoticeBot/0.1"
MAX_PDF_BYTES = 40 * 1024 * 1024


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@dataclass(frozen=True)
class PublicPdf:
    filename: str
    file_url: str
    content: bytes


class PdfLinks(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: dict[str, str] = {}
        self.href = None
        self.label = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href = dict(attrs).get("href")
            self.label = []

    def handle_data(self, data):
        if self.href:
            self.label.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.href:
            label = " ".join("".join(self.label).split())
            location = unquote(urlsplit(self.href).path)
            if ".pdf" in label.lower() or location.lower().endswith(".pdf"):
                self.links[self.href] = label
            self.href = None


def official_host(url: str) -> str:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname not in PUBLIC_HOSTS or (
        parsed.port not in (None, 443) or parsed.username is not None
    ):
        raise ValueError("등록된 공공기관의 HTTPS 주소가 필요합니다")
    return parsed.hostname


def read_response(opener, url: str, limit: int, *, follow_robots_redirect: bool = False) -> tuple[bytes, str]:
    for _ in range(4):
        try:
            with opener.open(Request(url, headers={"User-Agent": USER_AGENT}), timeout=15) as response:
                body = response.read(limit + 1)
                if len(body) > limit:
                    raise ValueError("공개 응답이 파일 크기 한도를 초과했습니다")
                return body, response.headers.get_content_charset() or "utf-8"
        except HTTPError as error:
            if follow_robots_redirect and error.code in {301, 302, 303, 307, 308} and error.headers.get("Location"):
                target = urljoin(url, error.headers["Location"])
                official_host(target)
                parsed = urlsplit(target)
                if parsed.path == "/robots.txt" and not (parsed.query or parsed.fragment):
                    url = target
                    continue
            raise ValueError(f"공개 경로가 HTTP {error.code}을 반환했습니다") from None
        except (OSError, URLError):
            raise ValueError("공개 경로에 연결할 수 없습니다") from None
    raise ValueError("robots.txt의 주소 이동이 반복됐습니다")


class PublicWebSession:
    def __init__(self) -> None:
        self.opener = build_opener(NoRedirect())
        self.robots = {}

    def fetch(self, address: str, limit: int) -> tuple[bytes, str]:
        host = official_host(address)
        if host not in self.robots:
            body, charset = read_response(self.opener, f"https://{host}/robots.txt", 512 * 1024,
                                          follow_robots_redirect=True)
            policy = RobotFileParser()
            text = body.decode(charset, errors="replace")
            if "user-agent:" not in text.lower():
                raise ValueError(f"{host}의 robots.txt 규칙을 확인할 수 없습니다")
            policy.parse(text.splitlines())
            self.robots[host] = policy
        if not self.robots[host].can_fetch(USER_AGENT, address):
            raise ValueError("공식 사이트가 이 경로의 자동 접근을 제한합니다. 직접 받은 PDF를 --pdf로 가져오세요")
        return read_response(self.opener, address, limit)


def download_pdf(url: str) -> PublicPdf:
    fetch = PublicWebSession().fetch
    body, charset = fetch(url, MAX_PDF_BYTES)
    filename = PurePosixPath(unquote(urlsplit(url).path)).name
    if not body.startswith(b"%PDF-"):
        links = PdfLinks()
        links.feed(body.decode(charset, errors="replace"))
        candidates = [(urljoin(url, link), label) for link, label in links.links.items()
                      if urljoin(url, link).startswith("https://")]
        if len(candidates) != 1:
            raise ValueError("공개 직접 PDF 링크를 하나로 특정할 수 없습니다. 공식 PDF 주소나 직접 받은 파일을 사용하세요")
        url, label = candidates[0]
        filename = label[:label.lower().index(".pdf") + 4] if ".pdf" in label.lower() else (
            PurePosixPath(unquote(urlsplit(url).path)).name
        )
        body, _ = fetch(url, MAX_PDF_BYTES)
    if not body.startswith(b"%PDF-"):
        raise ValueError("다운로드 응답이 PDF 형식이 아닙니다")
    return PublicPdf(filename if filename.lower().endswith(".pdf") else "공고문.pdf", url, body)
