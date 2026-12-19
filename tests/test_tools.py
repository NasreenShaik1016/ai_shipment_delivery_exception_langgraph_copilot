from delivery_copilot.tools.escalation import check_escalation_rules
from delivery_copilot.tools.lockers import check_locker_availability


def _locker(max_size="LARGE", status="OPEN"):
    return {"locker_id": "L1", "max_package_size": max_size, "capacity_status": status}


def _rules(**overrides):
    base = dict(customer_tier="STANDARD", exceptions_last_90d=0, attempt_number=1,
                package_type="STANDARD", status_code="ATTEMPTED", status_description="")
    base.update(overrides)
    return check_escalation_rules(**base)


# --- lockers ---
def test_locker_compatible():
    assert check_locker_availability([_locker()], "MEDIUM")[0]["eligible"] is True


def test_locker_too_small():
    result = check_locker_availability([_locker(max_size="SMALL")], "LARGE")[0]
    assert result["eligible"] is False and "max SMALL" in result["reason"]


def test_locker_full():
    assert check_locker_availability([_locker(status="FULL")], "SMALL")[0]["eligible"] is False


def test_locker_limited_only_small():
    assert check_locker_availability([_locker(status="LIMITED")], "SMALL")[0]["eligible"] is True
    assert check_locker_availability([_locker(status="LIMITED")], "MEDIUM")[0]["eligible"] is False


def test_unknown_package_size_is_ineligible():
    assert check_locker_availability([_locker()], "HUGE")[0]["eligible"] is False


def test_input_not_mutated():
    original = _locker()
    check_locker_availability([original], "SMALL")
    assert "eligible" not in original


# --- escalation ---
def test_no_triggers_for_simple_case():
    assert _rules()["has_triggers"] is False


def test_third_attempt_escalates():
    assert any("3rd" in t for t in _rules(attempt_number=3)["triggers"])


def test_vip_with_many_exceptions():
    assert _rules(customer_tier="VIP", exceptions_last_90d=3)["has_triggers"]


def test_damaged_perishable():
    assert _rules(status_code="DAMAGED", package_type="PERISHABLE")["has_triggers"]


def test_weather_delay_over_four_hours():
    result = _rules(status_code="WEATHER_DELAY", package_type="PERISHABLE",
                    status_description="Storm, delayed 5.5hr")
    assert result["has_triggers"]


def test_weather_delay_under_threshold():
    result = _rules(status_code="WEATHER_DELAY", package_type="PERISHABLE",
                    status_description="delayed 3 hours")
    assert result["has_triggers"] is False


def test_fraud_keyword():
    result = _rules(status_code="ADDRESS_ISSUE", status_description="Lot is vacant")
    assert any("fraud" in t.lower() for t in result["triggers"])


def test_standard_customer_discretionary():
    assert _rules(exceptions_last_90d=6)["triggers"][0].startswith("DISCRETIONARY")