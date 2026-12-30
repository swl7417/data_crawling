"""Give a model the open notices of one daily summary, and accept its commentary only after checking it.

No model is called here. The report is complete without commentary, so every problem leaves it out.
"""
import json
from datetime import date
from hashlib import sha256
from pathlib import Path

from pdis.llm_context import MODEL_INSTRUCTIONS, application_status, official_url, supply_context
from pdis.llm_response import RESPONSE_FORMAT, check_statements, load_json
from pdis.pdf_report import CLOSED, next_window

SECTIONS = ("priority", "notice")
INSTRUCTIONS = (
    "S 번호 하나가 공고 하나 또는 그 공고의 공급유형 하나입니다. 다른 S 번호와 섞지 마세요.",
    "verified_in_pdf는 공고문 PDF, stated_in_source는 공식 API나 공식 상세에 적힌 값입니다. 둘 다 확정 정보로 쓰고 나머지는 미확인입니다.",
    "먼저 볼 공고의 문장은 section을 priority로, 나머지는 notice로 적으세요. 마감이 가깝거나 접수 방법에 제한이 있는 공고를 먼저 고르고 이유를 쓰세요.",
    "남은 날짜처럼 계산한 숫자는 쓰지 마세요. 리포트가 따로 표시합니다.",
    "context_id를 응답에 그대로 옮기세요.",
)


def source_fact(citation_id: str, field: str, value, evidence: list[dict], **extra) -> dict:
    """A value read from an API or an official page keeps its own state, apart from reviewed PDF facts."""
    citations = []
    for item in evidence:
        kind, page = item.get("kind", "official_page"), item.get("pdf_page")
        if url := official_url(item.get("official_url")):
            row = {"official_url": url, "pdf_page": page, "kind": kind}
            if row not in citations:
                citations.append(row)
    confirmed = value not in (None, "", []) and bool(citations)
    in_pdf = confirmed and all(row["kind"] == "pdf" and row["pdf_page"] for row in citations)
    return {"citation_id": citation_id, "field": field,
            "state": "verified_in_pdf" if in_pdf else "stated_in_source" if confirmed else "unconfirmed",
            "value": value if confirmed else None, "evidence": citations if confirmed else [],
            **{key: item for key, item in extra.items() if item and confirmed}}


def notice_context(notice: dict, number: int, day: str) -> dict:
    group_id = f"S{number}"
    page = [{"official_url": notice["official_url"], "pdf_page": None, "kind": "official_page"}]
    application, details = notice["application"], notice.get("notice_details") or {}
    window = next_window(application, date.fromisoformat(day))
    dates = {key: window[key] for key in ("start", "deadline") if window.get(key)}
    if stages := application.get("stages"):
        dates = {"stages": [{key: stage[key] for key in ("scope", "start", "deadline")} for stage in stages]}
    if application["schedule_conflict"] or not window.get("deadline"):
        dates = None
    # A detail page is addressed by list position, so the notice's own address is cited instead.
    evidence = [item if item.get("kind") in ("pdf", "api") else page[0] for item in application.get("evidence", [])]
    facts = [source_fact(f"{group_id}.application", "application", dates, evidence or page, note=application.get("note"))]
    for index, term in enumerate(notice["rent_terms"] or [None], 1):
        amounts = {key: term[key] for key in ("deposit_krw", "monthly_rent_krw") if term[key] is not None} if term else None
        facts.append(source_fact(f"{group_id}.rent.{index}", "rent", amounts, [term["evidence"]] if term else [], unit={
            key: term[key] for key in ("complex", "unit_type", "audience") if term.get(key)} if term else None))
    for index, text in enumerate(details.get("eligibility") or [None], 1):
        facts.append(source_fact(f"{group_id}.requirement.{index}", "requirement", text, page))
    facts.append(source_fact(f"{group_id}.supply_count", "supply_count", details.get("supply"), page))
    method = {key: details[key] for key in ("channels", "channel_notes") if details.get(key)}
    facts.append(source_fact(f"{group_id}.application_method", "application_method", method or None, page))
    return {
        "group_id": group_id,
        "application_status": application_status(window if dates else None, day),
        "notice": {"title": notice["title"], "source": notice["source"], "external_id": notice["external_id"],
                   "official_url": official_url(notice["official_url"])},
        "supply": {"locality": ", ".join(notice.get("cities") or [notice["section"]])},
        "facts": facts,
    }


def build_report_context(payload: dict) -> dict:
    day, supplies = payload["date"], []
    for notice in payload["notices"]:
        if notice["application_status"] in CLOSED:
            continue
        # Reviewed PDF dates are not used while the sources disagree about the schedule.
        reviewed = [] if notice["application"]["schedule_conflict"] else notice.get("supply_types", [])
        for supply in reviewed:
            supplies.append(supply_context({**notice, "supply_type": supply}, len(supplies) + 1, "match", day))
        if not reviewed:
            supplies.append(notice_context(notice, len(supplies) + 1, day))
    # Group numbers shift when the notices change, so an answer must name the exact input it was written for.
    digest = sha256(json.dumps([day, supplies], ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
    statement = {"section": " 또는 ".join(SECTIONS), **RESPONSE_FORMAT["statements"][0]}
    return {
        "schema_version": 1, "kind": "housing_notice_llm_context", "context_id": digest,
        "summary_date": day, "timezone": payload["timezone"],
        "instructions": [*INSTRUCTIONS, *MODEL_INSTRUCTIONS[2:]],
        "response_format": {**RESPONSE_FORMAT, "context_id": digest, "statements": [statement]},
        "supplies": supplies,
    }


def commentary_paths(summary: Path) -> tuple[Path, Path]:
    day = summary.name[:10]
    return summary.with_name(f"{day}_해설입력.json"), summary.with_name(f"{day}_해설응답.json")


def load_commentary(summary: Path) -> tuple[list[dict], str | None]:
    """Return checked statements per notice in the order the model gave them, or the reason there are none."""
    path = commentary_paths(summary)[1]
    if not path.is_file():
        return [], None
    try:
        context = build_report_context(json.loads(summary.read_text(encoding="utf-8")))
        response, _ = load_json(path)
        errors, accepted, _ = check_statements(context, response)
        sections = [statement.get("section", "notice") for statement in response["statements"]] if not errors else []
        if errors or any(section not in SECTIONS for section in sections):
            if not errors:
                reason = "section 값이 잘못됐습니다"
            elif errors[0]["statement"] is None:
                reason = errors[0]["message"]
            else:
                reason = f"문장 {errors[0]['statement']}: {errors[0]['message']}"
            return [], f"해설이 근거 검사를 통과하지 못했습니다 ({reason})"
    except (ValueError, OSError) as error:
        return [], f"해설을 읽지 못했습니다 ({error if isinstance(error, ValueError) else type(error).__name__})"
    notices = {group["group_id"]: group["notice"] for group in context["supplies"]}
    entries = {}
    for section, statement in zip(sections, accepted):
        entry = entries.setdefault((section, statement["group_id"]), {
            "section": section, **notices[statement["group_id"]], "statements": []})
        entry["statements"].append(statement)
    return list(entries.values()), None
