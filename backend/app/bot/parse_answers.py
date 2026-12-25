"""Parsing helpers for organizer replies. Owner: FS3."""
from dataclasses import dataclass, field
import re

_KHMER_RE = re.compile(r"[\u1780-\u17FF\u19E0-\u19FF]")
_GREETINGS = {
    "hi",
    "hello",
    "hey",
    "good morning",
    "good afternoon",
    "good evening",
}
_LIST_NUMBER_RE = re.compile(r"^\d+[.)]\s+")
_PHONE_CHARS_RE = re.compile(r"^[\d\s+\-().]+$")
_NON_DIGIT_RE = re.compile(r"\D")

_LABEL_RE = re.compile(
    r"^(full\s+name|contact\s+name|your\s+name|name|"
    r"your\s+organization|organization|organisation|company|club|org|"
    r"your\s+phone\s+number|phone\s+number|phone|tel|telephone|mobile|number)"
    r"\s*[:\-]\s*(.+)$",
    re.IGNORECASE,
)

_NAME_LABELS = {"full name", "contact name", "your name", "name"}
_ORG_LABELS = {"your organization", "organization", "organisation", "company", "club", "org"}
_PHONE_LABELS = {"your phone number", "phone number", "phone", "tel", "telephone", "mobile", "number"}

PHONE_MIN_DIGITS = 8
PHONE_MAX_DIGITS = 15


@dataclass
class ContactParseResult:
    updates: dict[str, str] = field(default_factory=dict)
    phone_error: str | None = None  # "short", "long", or "invalid"


def has_khmer(text: str) -> bool:
    """True if text contains any Khmer character."""
    return bool(_KHMER_RE.search(text))


def is_greeting(text: str) -> bool:
    """True only when the entire message is a simple greeting."""
    cleaned = re.sub(r"\s+", " ", text.strip()).rstrip("!.,?").strip().lower()
    return cleaned in _GREETINGS


def check_phone(value: str) -> str:
    """Classify a phone string: 'valid', 'short', 'long', or 'invalid'."""
    digits = _NON_DIGIT_RE.sub("", value)
    if not digits:
        return "invalid"
    if len(digits) < PHONE_MIN_DIGITS:
        return "short"
    if len(digits) > PHONE_MAX_DIGITS:
        return "long"
    return "valid"


def _looks_like_phone(value: str) -> bool:
    return bool(_PHONE_CHARS_RE.match(value)) and bool(_NON_DIGIT_RE.sub("", value) != "")


def _strip_prefix(part: str) -> tuple[str | None, str]:
    """Strip an optional list number ('1. ') and label ('Name: ')."""
    cleaned = _LIST_NUMBER_RE.sub("", part.strip()).strip()
    match = _LABEL_RE.match(cleaned)
    if not match:
        return None, cleaned
    label = re.sub(r"\s+", " ", match.group(1).lower())
    value = match.group(2).strip()
    if label in _NAME_LABELS:
        return "contact_name", value
    if label in _ORG_LABELS:
        return "org_name", value
    if label in _PHONE_LABELS:
        return "phone", value
    return None, cleaned


def _split_parts(text: str) -> list[str]:
    """Split on lines when multi-line; split on commas only for a single line."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) > 1:
        return lines
    if not lines:
        return []
    single = lines[0]
    if "," in single:
        return [part.strip() for part in single.split(",") if part.strip()]
    return [single]


def parse_contact(text: str, missing: list[str]) -> ContactParseResult:
    """Extract missing contact fields from one organizer message."""
    result = ContactParseResult()
    if not missing or not text.strip():
        return result

    # When only one detail is missing, use the whole message for it.
    if len(missing) == 1:
        target = missing[0]
        _, value = _strip_prefix(text.strip())
        if not value:
            return result
        if target == "phone":
            status = check_phone(value)
            if status == "valid":
                result.updates["phone"] = value
            else:
                result.phone_error = status
        else:
            result.updates[target] = value
        return result

    parts = _split_parts(text)
    unlabeled: list[str] = []

    for raw_part in parts:
        field_name, value = _strip_prefix(raw_part)
        if not value:
            continue
        if field_name == "phone":
            if "phone" in missing and "phone" not in result.updates:
                status = check_phone(value)
                if status == "valid":
                    result.updates["phone"] = value
                    result.phone_error = None
                else:
                    result.phone_error = status
        elif field_name in ("contact_name", "org_name"):
            if field_name in missing and field_name not in result.updates:
                result.updates[field_name] = value
        else:
            unlabeled.append(value)

    remaining_text: list[str] = []
    for value in unlabeled:
        if "phone" in missing and _looks_like_phone(value):
            status = check_phone(value)
            if status == "valid" and "phone" not in result.updates:
                result.updates["phone"] = value
                result.phone_error = None
                continue
            if status in ("short", "long"):
                if "phone" not in result.updates and result.phone_error is None:
                    result.phone_error = status
                continue
        remaining_text.append(value)

    ordered_fields = [f for f in ("contact_name", "org_name") if f in missing and f not in result.updates]
    for field_name, value in zip(ordered_fields, remaining_text):
        result.updates[field_name] = value

    return result
