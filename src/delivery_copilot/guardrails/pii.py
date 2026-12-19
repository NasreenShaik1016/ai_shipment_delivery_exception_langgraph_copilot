"""PII redaction for text sent to LLMs, traces and logs."""
import re

SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
CARD = re.compile(r"\b(?:\d[ -]?){13,16}\b")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?<!\w)(?:\+?1[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]?\d{3}[\s.-]?\d{4}(?!\w)")


def _luhn_ok(number: str) -> bool:
    digits = [int(c) for c in number if c.isdigit()]
    if not 13 <= len(digits) <= 16:
        return False
    checksum = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        checksum += d
    return checksum % 10 == 0


def redact_pii(text: str | None, known_names: list[str] | tuple[str, ...] = ()) -> str:
    """Replace emails, phones, SSNs, valid card numbers and known names with tags."""
    if not text:
        return ""
    text = SSN.sub("[SSN]", text)
    text = CARD.sub(lambda m: "[CARD]" if _luhn_ok(m.group()) else m.group(), text)
    text = EMAIL.sub("[EMAIL]", text)
    text = PHONE.sub("[PHONE]", text)
    for full_name in known_names:
        if not full_name:
            continue
        for token in [full_name, *full_name.split()]:
            if len(token) >= 3:
                text = re.sub(rf"\b{re.escape(token)}\b", "[NAME]", text, flags=re.IGNORECASE)
    return text