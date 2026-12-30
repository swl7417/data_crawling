"""Check a model answer against the cited housing facts it was given.

The check is mechanical: citations, supply groups, confirmation states, numbers and a few forbidden claims.
It does not prove that a sentence paraphrases its source correctly, so a person still compares it with the original.
"""

import json
import re
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

RESPONSE_FORMAT = {
    "schema_version": 1, "kind": "housing_notice_llm_response",
    "statements": [{"group_id": "S1", "state": "confirmed 또는 unconfirmed", "text": "한 문장",
                    "citations": ["S1.application"]}],
}
CONFIRMED_STATES = {"verified_in_pdf", "stated_in_source"}
OPEN_STATES = {"open", "closes_on_summary_date"}
UNCONFIRMED_WORDS = re.compile(r"미확인|확인되지 않|확인할 수 없|확인이 필요|명시되지 않|알 수 없")
OPEN_CLAIM = re.compile(r"(?:접수|모집)\s*중(?!\s*(?:이|은|인 것은)?\s*(?:아니|아닙|아닌|아님|이?었))|(?:현재|지금)\s*신청")
VERDICT = re.compile(r"적합(?:합니다|하다|으로)|자격(?:이|을|은)?\s*(?:됩니다|있습니다|충족합니다|충족됩니다|갖추)|당첨\s*(?:가능|확률)")
# Block names such as S1BL are not group numbers.
GROUP_ID = re.compile(r"(?<![A-Za-z0-9])S\d+(?![A-Za-z0-9])(?:\.[a-z_]+(?:\.\d+)?)?")
# A dash right after a number, unit or counter is a range such as 1억-2억 or 19-39세.
NUMBER = re.compile(
    r"(?P<negative>(?<![\d억만천원세%㎡])[-−–－]|[△▲]\s*|마이너스\s*)?(?P<integer>\d{1,3}(?:,\d{3})+(?!\d)|\d+)"
    r"(?P<fraction>\.\d+)?(?P<unit>억|천만|백만|만|천)?"
)
UNITS = {"억": 10**8, "천만": 10**7, "백만": 10**6, "만": 10**4, "천": 10**3}
DOTTED_DATE = re.compile(r"(?<!\d)(\d{4})\.(\d{1,2})\.(\d{1,2})(?!\d)")
HOUR = re.compile(r"(오전|오후)\s*(\d{1,2})시")
KEY_NUMBERS = {word: Decimal(number) for number, word in enumerate(("one", "two", "three", "four", "five", "six"), 1)}


def load_json(path: Path) -> tuple[dict, str]:
    """Bytes let json detect the UTF-16 files that a PowerShell redirect writes."""
    content = path.read_bytes()
    try:
        value = json.loads(content.removeprefix(b"\xef\xbb\xbf"))
    except (ValueError, RecursionError):
        raise ValueError(f"JSON 형식을 읽을 수 없습니다 | {path.name}") from None
    if not isinstance(value, dict):
        raise ValueError(f"JSON 객체가 필요합니다 | {path.name}")
    return value, sha256(content).hexdigest()


def text_numbers(text: str) -> set[Decimal]:
    """Read 150,000,000 and 1억 5,000만 원 as the same number."""
    text = HOUR.sub(lambda hour: f"{int(hour[2]) % 12 + (12 if hour[1] == '오후' else 0)}시", text)
    text = DOTTED_DATE.sub(r"\1-\2-\3", text)
    numbers = set()
    total, unit, end = None, 0, 0
    for match in NUMBER.finditer(text):
        size = UNITS.get(match["unit"], 1)
        value = Decimal(match["integer"].replace(",", "") + (match["fraction"] or "")) * size
        negative = match["negative"] is not None
        if negative:
            value = value.copy_negate()
        amount_tail = size > 1 or re.match(r"\s*원", text[match.end():])
        if total is not None and unit > size and amount_tail and not negative and not text[end:match.start()].strip():
            total += value.copy_negate() if total.is_signed() else value
        else:
            if total is not None:
                numbers.add(total)
            total = value
        unit, end = size, match.end()
    if total is not None:
        numbers.add(total)
    return numbers


def source_numbers(value) -> set[Decimal]:
    if isinstance(value, bool) or value is None:
        return set()
    if isinstance(value, (int, float)):
        return {Decimal(str(value))}
    if isinstance(value, str):
        return text_numbers(value)
    if isinstance(value, dict):
        named = {KEY_NUMBERS[word] for key in value for word in key.split("_") if word in KEY_NUMBERS}
        digits = {Decimal(key) for key in value if key.isascii() and key.isdigit()}
        return named.union(digits, *map(source_numbers, value.values()))
    return set().union(*map(source_numbers, value))


def statement_errors(statement, groups: dict, facts: dict, summary_date: str | None) -> list[tuple[str, str]]:
    if not isinstance(statement, dict):
        return [("invalid_statement", "문장 항목은 JSON 객체여야 합니다")]
    text, state, citations = (statement.get(key) for key in ("text", "state", "citations"))
    group_id = statement.get("group_id")
    group = groups.get(group_id) if isinstance(group_id, str) else None
    if not isinstance(text, str) or not text.strip():
        return [("invalid_statement", "text가 비어 있습니다")]
    if state not in ("confirmed", "unconfirmed"):
        return [("invalid_statement", "state는 confirmed 또는 unconfirmed여야 합니다")]
    if group is None:
        return [("unknown_group", f"입력에 없는 공급유형입니다: {group_id}")]
    if not isinstance(citations, list) or not citations or not all(isinstance(item, str) for item in citations):
        return [("missing_citation", "인용 ID가 없습니다")]

    errors = []
    if unknown := [item for item in citations if item not in facts]:
        errors.append(("unknown_citation", f"입력에 없는 인용입니다: {', '.join(unknown)}"))
    cited = [facts[item] for item in citations if item in facts]
    mixed = {item["citation_id"] for item in cited if item["citation_id"].partition(".")[0] != group_id}
    mixed.update(item for item in GROUP_ID.findall(text) if item.partition(".")[0] != group_id)
    if mixed:
        errors.append(("mixed_supply", f"{group_id} 문장에 다른 공급유형이 섞였습니다: {', '.join(sorted(mixed))}"))
    withheld = [item["citation_id"] for item in cited if item["state"] not in CONFIRMED_STATES or item["value"] is None]
    if state == "confirmed" and withheld:
        errors.append(("unconfirmed_as_confirmed", f"미확인 항목을 확정했습니다: {', '.join(withheld)}"))
    if state == "unconfirmed" and cited and not withheld:
        errors.append(("confirmed_as_unconfirmed", "확정된 항목만 인용하고 미확인으로 표시했습니다"))
    if state == "unconfirmed" and not UNCONFIRMED_WORDS.search(text):
        errors.append(("unconfirmed_not_stated", "문장에 미확인이라는 표현이 없습니다"))
    if group["application_status"] not in OPEN_STATES and OPEN_CLAIM.search(text):
        errors.append(("application_status_conflict", f"접수 상태는 {group['application_status']}입니다"))
    if VERDICT.search(text):
        errors.append(("eligibility_verdict", "자격 충족이나 적합 여부를 판정했습니다"))

    known = [group["supply"].get(key) for key in ("locality", "track", "audience", "priority")]
    known += [group["notice"]["title"], summary_date]
    known += [item.get(key) for item in cited for key in ("value", "scope", "note", "unit")]
    if unsupported := text_numbers(GROUP_ID.sub(" ", text)) - source_numbers(known):
        numbers = ", ".join(f"{number.normalize():,f}" for number in sorted(unsupported))
        errors.append(("unsupported_number", f"인용한 항목에 없는 숫자입니다: {numbers}"))
    return errors


def check_statements(context: dict, response: dict) -> tuple[list[dict], list[dict], list[str]]:
    """Return the errors, the accepted statements with their evidence, and the groups left without an answer."""
    if (context.get("schema_version"), context.get("kind")) != (1, "housing_notice_llm_context"):
        raise ValueError("--llm-context로 만든 입력 JSON이 아닙니다")
    if (response.get("schema_version"), response.get("kind")) != (1, RESPONSE_FORMAT["kind"]):
        raise ValueError("지원하는 모델 응답 JSON 형식이 아닙니다")
    statements = response.get("statements")
    if not isinstance(statements, list):
        raise ValueError("모델 응답에 statements 목록이 없습니다")
    if "context_id" in context and response.get("context_id") != context["context_id"]:
        return [{"statement": None, "code": "stale_context",
                 "message": "해설을 쓴 뒤 공고 자료가 바뀌었습니다"}], [], []
    try:
        groups = {group["group_id"]: group for group in context["supplies"]}
        facts = {fact["citation_id"]: fact for group in groups.values() for fact in group["facts"]}
        errors = [{"statement": number, "code": code, "message": message}
                  for number, statement in enumerate(statements, 1)
                  for code, message in statement_errors(statement, groups, facts, context["summary_date"])]
    except (KeyError, TypeError, AttributeError):
        raise ValueError("LLM 입력 JSON의 필수 항목을 확인하세요") from None
    if groups and not statements:
        errors.append({"statement": None, "code": "no_statements", "message": "공급유형이 있는데 응답이 비어 있습니다"})
    accepted = [] if errors else [
        {**{key: statement[key] for key in ("group_id", "state", "text", "citations")},
         "evidence": [{"citation_id": item, **source} for item in dict.fromkeys(statement["citations"])
                      for source in facts[item]["evidence"]]}
        for statement in statements
    ]
    answered = {statement["group_id"] for statement in accepted}
    return errors, accepted, [] if errors else [key for key in groups if key not in answered]


def check_response(context_path: Path, response_path: Path) -> dict:
    context, context_digest = load_json(context_path)
    response, response_digest = load_json(response_path)
    errors, accepted, unanswered = check_statements(context, response)
    return {
        "status": "rejected" if errors else "accepted", "review": "needs_human_review",
        "context_sha256": context_digest, "response_sha256": response_digest,
        "summary_date": context["summary_date"], "statement_count": len(response["statements"]), "errors": errors,
        "statements": accepted, "unanswered_groups": unanswered,
    }
