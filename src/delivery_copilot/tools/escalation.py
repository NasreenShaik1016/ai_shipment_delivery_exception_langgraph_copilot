import re

DELAY_HOURS = re.compile(r"(\d+(?:\.\d+)?)\s*(?:hr|hrs|hour|hours)\b")
FRAUD_KEYWORDS = ("vacant", "demolished", "construction site", "empty lot")


def check_escalation_rules(
    customer_tier: str,
    exceptions_last_90d: int,
    attempt_number: int,
    package_type: str,
    status_code: str,
    status_description: str,
) -> dict:
    """Deterministic escalation rules. No LLM involved."""
    tier = (customer_tier or "STANDARD").upper()
    package_type = (package_type or "").upper()
    status_code = (status_code or "").upper()
    description = (status_description or "").lower()
    triggers: list[str] = []

    # Automatic triggers
    if attempt_number >= 3:
        triggers.append("AUTOMATIC: 3rd failed delivery attempt")
    if tier == "VIP" and exceptions_last_90d >= 3:
        triggers.append(f"AUTOMATIC: VIP customer with {exceptions_last_90d} exceptions in 90d (>=3)")
    if status_code == "DAMAGED" and package_type == "PERISHABLE":
        triggers.append("AUTOMATIC: Damaged perishable package")
    if status_code == "WEATHER_DELAY" and package_type == "PERISHABLE":
        hours = [float(h) for h in DELAY_HOURS.findall(description)]
        if hours and max(hours) > 4:
            triggers.append(f"AUTOMATIC: Perishable with {max(hours)}hr delay (>4hr threshold)")
    if status_code == "ADDRESS_ISSUE" and any(k in description for k in FRAUD_KEYWORDS):
        triggers.append("AUTOMATIC: Potential fraud - address is vacant/demolished")

    # Discretionary triggers
    if tier == "STANDARD" and exceptions_last_90d > 5:
        triggers.append(f"DISCRETIONARY: Standard customer with {exceptions_last_90d} exceptions in 90d (>5)")
    if tier == "PREMIUM" and package_type == "PERISHABLE" and status_code == "WEATHER_DELAY":
        triggers.append("DISCRETIONARY: Premium customer with perishable in weather delay")

    return {
        "has_triggers": bool(triggers),
        "trigger_count": len(triggers),
        "triggers": triggers,
    }