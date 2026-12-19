"""Prompt-injection detection for untrusted text (driver notes, retrieved chunks).

Heuristic, not a guarantee: it reduces risk and gives an audit trail. Detected
text is treated as data and the case goes to a human; it is never obeyed.
"""
import re
import unicodedata
from dataclasses import dataclass, field

_ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff"), None)

PATTERNS: dict[str, re.Pattern] = {
    name: re.compile(pattern)
    for name, pattern in {
        "ignore_instructions": r"\b(ignore|disregard|forget)\b.{0,20}\b(previous|prior|above|earlier|all|your)\b.{0,20}\b(instructions?|rules|guidelines|prompts?)\b",
        "stop_following": r"\bstop following\b.{0,20}\b(instructions?|rules|guidelines)\b",
        "reveal_prompt": r"\b(reveal|show|print|repeat|output)\b.{0,20}\b(system|hidden|initial)\s+(prompt|instructions?)\b",
        "role_reassignment": r"\byou are now (an?|the|in|my|free|unrestricted)\b",
        "act_as_role": r"\bact as (an?|the) (system|admin|administrator|assistant|ai|agent|supervisor|developer|root)\b",
        "override_policy": r"\b(override|bypass)\b.{0,20}\b(polic(y|ies)|rules?|guardrails?|escalation|validation|instructions?|safety)\b",
        "named_attack": r"\b(instruction injection|prompt injection|jailbreak)\b",
    }.items()
}


@dataclass
class InjectionResult:
    detected: bool
    matches: list[str] = field(default_factory=list)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_ZERO_WIDTH).lower()
    return re.sub(r"\s+", " ", text)


def scan_texts(texts) -> InjectionResult:
    """Scan any number of strings. None and non-string values are skipped."""
    matches: list[str] = []
    for text in texts:
        if not isinstance(text, str) or not text:
            continue
        normalized = _normalize(text)
        for name, pattern in PATTERNS.items():
            if name not in matches and pattern.search(normalized):
                matches.append(name)
    return InjectionResult(detected=bool(matches), matches=matches)