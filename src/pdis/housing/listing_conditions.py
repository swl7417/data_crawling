"""User conditions for ordinary apartment listings, applied after storage and comparison (docs/SRS.md)."""
from decimal import Decimal

MINIMUM_AREA_M2 = Decimal("33.06")
MAXIMUM_DEPOSIT_KRW = 200_000_000
RATIO_GRADES = ((65, "최우선"), (70, "우선 검토"), (75, "주의"))


def evaluate_conditions(listing: dict, sale_reference: dict) -> dict:
    area, deposit = listing["exclusive_area_m2"], listing["deposit_krw"]
    price = sale_reference.get("minimum_reference_price_krw")

    def state(value, met) -> str:
        return "unconfirmed" if value is None else "met" if met(value) else "not_met"

    grade = None
    if deposit is not None and price:
        grade = next((name for limit, name in RATIO_GRADES if deposit * 100 <= limit * price), "비추천")
    area_state = state(area, lambda value: Decimal(value) > MINIMUM_AREA_M2)
    deposit_state = state(deposit, lambda value: value <= MAXIMUM_DEPOSIT_KRW)
    return {
        # Station access, parking, liens and guarantees have no evidence yet, so a listing is never marked suitable.
        "suitability": "부적합" if "not_met" in (area_state, deposit_state) else "미확인",
        "exclusive_area": {"state": area_state, "over_m2": str(MINIMUM_AREA_M2)},
        "deposit": {"state": deposit_state, "maximum_krw": MAXIMUM_DEPOSIT_KRW},
        "deposit_to_price": {"state": "reference" if grade else "unconfirmed", "grade": grade},
    }
