import re

ROUTINE_CODES = frozenset({"DELIVERED", "IN_TRANSIT", "OUT_FOR_DELIVERY", "SCANNED"})
ANOMALY = re.compile(
    r"\b(?:damag|wrong|suspicious|overdue|missing|unexpected|misroute|lost|stolen|"
    r"abandon|leak|crush|broke|delay|late|fraud)"
)


def _is_true(value) -> bool:
    return value is True or str(value).strip().lower() in {"true", "1", "yes"}


def _attempt(row: dict) -> int:
    try:
        return int(row.get("attempt_number") or 0)
    except (TypeError, ValueError):
        return 0


def deduplicate_rows(rows: list[dict]) -> list[dict]:
    return [r for r in rows if not _is_true(r.get("is_duplicate_scan", False))]


def consolidate_event(unique_rows: list[dict], raw_rows: list[dict]) -> dict:
    """One event per shipment: the highest attempt wins; earlier notes are kept as context."""
    primary = max(unique_rows, key=_attempt) if unique_rows else raw_rows[0]
    prior = [f"Attempt {_attempt(r)}: {r.get('status_description', '')}"
             for r in unique_rows if r is not primary]
    return {
        "shipment_id": primary.get("shipment_id"),
        "timestamp": primary.get("timestamp"),
        "status_code": str(primary.get("status_code", "")).upper(),
        "status_description": primary.get("status_description", ""),
        "customer_id": primary.get("customer_id"),
        "delivery_address": primary.get("delivery_address", ""),
        "package_type": str(primary.get("package_type", "STANDARD")).upper(),
        "package_size": str(primary.get("package_size", "MEDIUM")).upper(),
        "attempt_number": _attempt(primary),
        "prior_attempt_notes": prior,
        "total_rows": len(raw_rows),
        "duplicates_removed": len(raw_rows) - len(unique_rows),
    }


def is_routine_noise(event: dict) -> bool:
    """A routine status with no anomaly wording needs no action."""
    if event["status_code"] not in ROUTINE_CODES:
        return False
    return not ANOMALY.search(str(event.get("status_description", "")).lower())