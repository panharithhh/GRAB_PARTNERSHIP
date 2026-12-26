"""Parsing helpers for organizer replies (contact details and proposal drafts). Owner: FS3."""
from dataclasses import dataclass, field
import datetime
import re
from typing import Any
from zoneinfo import ZoneInfo

from app.bot import messages
from app.services.scoring import CITY_NAMES

CAMBODIA_TZ = ZoneInfo("Asia/Phnom_Penh")

_KHMER_RE = re.compile(r"[\u1780-\u17FF\u19E0-\u19FF]")
_GREETINGS = {
    "hi",
    "hello",
    "hey",
    "good morning",
    "good afternoon",
    "good evening",
}
_MENU_WORDS = {"menu", "start", "help"}
_LIST_NUMBER_RE = re.compile(r"^\d+[.)]\s+")
_NUMBERED_ITEM_RE = re.compile(r"^\s*(\d+)[.)]\s+(.*)$", re.DOTALL)
_INLINE_NUM_SPLIT_RE = re.compile(r"\s+(?=(?:[1-9]|1\d|20)[.)]\s+)")
_COMMA_OUTSIDE_NUM_RE = re.compile(r"(?<!\d),|,(?!\d{3}\b)")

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
MAX_SHORT_TEXT_LEN = 200
MAX_INCLUDES_LEN = 300


def has_meaningful_text(raw: str) -> bool:
    """True when text contains at least one letter or digit (not only spaces, symbols or emoji)."""
    return any(ch.isalnum() for ch in raw)


def _validate_contact_text(raw: str) -> tuple[str | None, str | None]:
    s = raw.strip()
    if not s or len(s) > MAX_SHORT_TEXT_LEN or not has_meaningful_text(s):
        return None, messages.SHORT_ANSWER
    return s, None

_MONTHS: dict[str, int] = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}
_MONTH_PATTERN = "|".join(sorted(_MONTHS, key=len, reverse=True))
_MONTH_DAY_RE = re.compile(rf"^({_MONTH_PATTERN})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?$", re.IGNORECASE)
_YEAR_ONLY_RE = re.compile(r"^\d{4}$")

_ISO_DATE_RE = re.compile(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$")
_NUM_DATE_3_RE = re.compile(r"^(\d{1,2})([/.\-])(\d{1,2})\2(\d{2,4})$")
_NUM_DATE_2_RE = re.compile(r"^(\d{1,2})/(\d{1,2})$")
_DMY_TEXT_RE = re.compile(
    rf"^(\d{{1,2}})(?:st|nd|rd|th)?[\s\-]+({_MONTH_PATTERN})\.?(?:[\s,\-]+(\d{{4}}))?$",
    re.IGNORECASE,
)
_MDY_TEXT_RE = re.compile(
    rf"^({_MONTH_PATTERN})\.?[\s\-]+(\d{{1,2}})(?:st|nd|rd|th)?(?:[\s,\-]+(\d{{4}}))?$",
    re.IGNORECASE,
)
_HAS_MONTH_AND_DAY_RE = re.compile(
    rf"^(?=.*\b(?:{_MONTH_PATTERN})\b)(?=.*\b\d{{1,2}}(?:st|nd|rd|th)?\b)[\w\s,.\-/]+$",
    re.IGNORECASE,
)

_PEOPLE_WITH_UNIT_RE = re.compile(
    r"^\s*(?:about|around|approx\.?|~)?\s*([+-]?\d[\d,.]*)\s*"
    r"(?:people|persons|person|guests|attendees|participants|pax)\s*\.?$",
    re.IGNORECASE,
)
_BARE_NUMBER_RE = re.compile(r"^[+-]?\d+(?:,\d{3})*(?:\.\d+)?$")
_PLAIN_INT_RE = re.compile(r"^\d+(?:,\d{3})*$")

_BAD_CURRENCY_RE = re.compile(
    r"(?:[៛€£¥฿₩₫]|\b(?:riel|riels|khr|eur|euro|euros|gbp|thb|baht|vnd|sgd|myr|cny|rmb|jpy|aud)\b)",
    re.IGNORECASE,
)
_NO_MONEY_LEAD_RE = re.compile(
    r"^(?:no\s+(?:money|cash|budget|usd|funding|financial\s+support)(?:\s+needed)?|"
    r"without\s+money|in[\s\-]kind(?:\s+only)?)"
    r"(?:[\s,:\-;]+(.*))?$",
    re.IGNORECASE,
)
_ZERO_WITH_NOTE_RE = re.compile(
    r"^\$?0(?:\.0+)?(?:\s*usd)?[\s,:\-;]+(.+)$",
    re.IGNORECASE,
)
_ONLY_NOTE_RE = re.compile(
    r"^(?:we\s+(?:only|just)\s+need|we\s+need|only\s+need|just\s+need|need\s+only|only|just)\s+(.+)$",
    re.IGNORECASE,
)
_STRIP_ONLY_PREFIX_RE = re.compile(
    r"^(?:we\s+(?:only|just)\s+need|we\s+need|only\s+need|just\s+need|only|just|for)\b[\s,:\-]*",
    re.IGNORECASE,
)
_MONEY_TOKEN_RE = re.compile(r"[+-]?\$?\s*\d+(?:,\d{3})*(?:\.\d+)?\s*[kK]?")
_HAS_USD_CUE_RE = re.compile(
    r"(?:\$|\b(?:usd|dollars?|us\s+dollars?)\b|\b\d+(?:\.\d+)?\s*[kK]\b)",
    re.IGNORECASE,
)

_KNOWN_EXTRA_EVENT_TYPES = (
    "Festival",
    "Concert",
    "Sports",
    "University",
    "Conference",
    "Exhibition",
    "Market",
    "Community",
    "Private",
    "Religious",
    "Political",
    "Other",
)


@dataclass
class ContactParseResult:
    updates: dict[str, str] = field(default_factory=dict)
    phone_error: str | None = None  # "short", "long", or "invalid"
    text_error: str | None = None


@dataclass
class CounterParseResult:
    amount: int | None = None
    includes: str | None = None
    error: str | None = None


@dataclass
class DraftParseResult:
    field_updates: dict[str, Any] = field(default_factory=dict)
    package_prices: dict[int, float | int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    is_question: bool = False

    def add_error(self, err: str) -> None:
        if err not in self.errors:
            self.errors.append(err)

    @property
    def saved_any(self) -> bool:
        return bool(self.field_updates or self.package_prices)


def today_cambodia() -> datetime.date:
    """Current date in Cambodia (Asia/Phnom_Penh)."""
    return datetime.datetime.now(CAMBODIA_TZ).date()


def has_khmer(text: str) -> bool:
    """True if text contains any Khmer character."""
    return bool(_KHMER_RE.search(text))


def is_greeting(text: str) -> bool:
    """True only when the entire message is a simple greeting."""
    cleaned = re.sub(r"\s+", " ", text.strip()).rstrip("!.,?").strip().lower()
    return cleaned in _GREETINGS


def is_menu_word(text: str) -> bool:
    """True only when the entire message is 'menu', 'start', or 'help'."""
    cleaned = re.sub(r"\s+", " ", text.strip()).rstrip("!.,?").strip().lower()
    return cleaned in _MENU_WORDS


def is_question(text: str) -> bool:
    """True when the organizer's message ends with '?'."""
    return text.strip().endswith("?")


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
            val, err = _validate_contact_text(value)
            if err:
                result.text_error = err
            elif val is not None:
                result.updates[target] = val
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
                val, err = _validate_contact_text(value)
                if err:
                    result.text_error = err
                elif val is not None:
                    result.updates[field_name] = val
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
        val, err = _validate_contact_text(value)
        if err:
            result.text_error = err
        elif val is not None:
            result.updates[field_name] = val

    return result


# ---------------------------------------------------------------------------
# Draft proposal details parsing (Task 1.4)
# ---------------------------------------------------------------------------


def _next_occurrence(month: int, day: int, today: datetime.date) -> datetime.date | None:
    for offset in range(0, 8):
        year = today.year + offset
        try:
            candidate = datetime.date(year, month, day)
        except ValueError:
            continue
        if candidate > today:
            return candidate
    return None


def parse_event_date(raw: str, today: datetime.date | None = None) -> tuple[str | None, str | None]:
    """Return (iso_date, error_message). Rejects past/today and ambiguous dates like 03/04/2027."""
    ref_today = today or today_cambodia()
    cleaned = re.sub(r"\s+", " ", raw.strip()).rstrip(".")
    if not cleaned:
        return None, messages.WRONG_DATE

    iso_match = _ISO_DATE_RE.match(cleaned)
    if iso_match:
        y, m, d = (int(iso_match.group(1)), int(iso_match.group(2)), int(iso_match.group(3)))
        try:
            dt = datetime.date(y, m, d)
        except ValueError:
            return None, messages.WRONG_DATE
        return (dt.isoformat(), None) if dt > ref_today else (None, messages.WRONG_DATE)

    dmy_match = _DMY_TEXT_RE.match(cleaned)
    if dmy_match:
        day = int(dmy_match.group(1))
        month = _MONTHS[dmy_match.group(2).lower()]
        year_str = dmy_match.group(3)
        if year_str:
            try:
                dt = datetime.date(int(year_str), month, day)
            except ValueError:
                return None, messages.WRONG_DATE
            return (dt.isoformat(), None) if dt > ref_today else (None, messages.WRONG_DATE)
        dt = _next_occurrence(month, day, ref_today)
        return (dt.isoformat(), None) if dt else (None, messages.WRONG_DATE)

    mdy_match = _MDY_TEXT_RE.match(cleaned)
    if mdy_match:
        month = _MONTHS[mdy_match.group(1).lower()]
        day = int(mdy_match.group(2))
        year_str = mdy_match.group(3)
        if year_str:
            try:
                dt = datetime.date(int(year_str), month, day)
            except ValueError:
                return None, messages.WRONG_DATE
            return (dt.isoformat(), None) if dt > ref_today else (None, messages.WRONG_DATE)
        dt = _next_occurrence(month, day, ref_today)
        return (dt.isoformat(), None) if dt else (None, messages.WRONG_DATE)

    num3 = _NUM_DATE_3_RE.match(cleaned)
    if num3:
        a, b, y_raw = int(num3.group(1)), int(num3.group(3)), num3.group(4)
        year = int(y_raw) + 2000 if len(y_raw) == 2 else int(y_raw)
        if a <= 12 and b <= 12 and a != b:
            # Ambiguous DD/MM vs MM/DD, e.g. 03/04/2027.
            return None, messages.WRONG_DATE
        if a > 12 and b <= 12:
            day, month = a, b
        elif b > 12 and a <= 12:
            month, day = a, b
        else:
            day, month = a, b
        try:
            dt = datetime.date(year, month, day)
        except ValueError:
            return None, messages.WRONG_DATE
        return (dt.isoformat(), None) if dt > ref_today else (None, messages.WRONG_DATE)

    num2 = _NUM_DATE_2_RE.match(cleaned)
    if num2:
        a, b = int(num2.group(1)), int(num2.group(2))
        if a <= 12 and b <= 12 and a != b:
            return None, messages.WRONG_DATE
        if a > 12 and b <= 12:
            day, month = a, b
        elif b > 12 and a <= 12:
            month, day = a, b
        else:
            day, month = a, b
        dt = _next_occurrence(month, day, ref_today)
        return (dt.isoformat(), None) if dt else (None, messages.WRONG_DATE)

    return None, messages.WRONG_DATE


def _looks_like_date(raw: str) -> bool:
    s = raw.strip().rstrip(".")
    if not s:
        return False
    if _ISO_DATE_RE.match(s) or _NUM_DATE_3_RE.match(s) or _NUM_DATE_2_RE.match(s):
        return True
    if _DMY_TEXT_RE.match(s) or _MDY_TEXT_RE.match(s):
        return True
    if len(s.split()) <= 5 and _HAS_MONTH_AND_DAY_RE.match(s):
        return True
    return False


def parse_people(raw: str) -> tuple[int | None, str | None]:
    """Return (people_int, error_message). Whole number above 0."""
    s = raw.strip()
    unit_match = _PEOPLE_WITH_UNIT_RE.match(s)
    num_str = unit_match.group(1) if unit_match else s.rstrip(".")
    if not _PLAIN_INT_RE.match(num_str):
        return None, messages.WRONG_PEOPLE
    value = int(num_str.replace(",", ""))
    if value <= 0:
        return None, messages.WRONG_PEOPLE
    return value, None


def _normalize_number_amount(value: float) -> int | float:
    rounded = round(value, 2)
    return int(rounded) if float(rounded).is_integer() else rounded


def _parse_single_usd_token(token: str) -> float | None:
    s = token.strip().replace("$", "").replace(",", "").strip()
    mult = 1.0
    if s.lower().endswith("k"):
        mult = 1000.0
        s = s[:-1].strip()
    try:
        val = float(s) * mult
    except ValueError:
        return None
    return val


def parse_package_price(raw: str, pkg_name: str | None = None) -> tuple[int | float | None, str | None]:
    """Parse a positive USD amount for a package price."""
    s = raw.strip()
    if not s or _BAD_CURRENCY_RE.search(s):
        return None, messages.WRONG_AMOUNT
    if pkg_name:
        prefix_re = re.compile(rf"^{re.escape(pkg_name)}(?:\s+package)?\s*[:\-]?\s*", re.IGNORECASE)
        s = prefix_re.sub("", s).strip()

    tokens = _MONEY_TOKEN_RE.findall(s)
    if len(tokens) != 1:
        return None, messages.WRONG_AMOUNT

    amount = _parse_single_usd_token(tokens[0])
    if amount is None or amount <= 0:
        return None, messages.WRONG_AMOUNT

    leftover = _MONEY_TOKEN_RE.sub("", s, count=1)
    leftover = re.sub(r"(?:\$|\b(?:usd|us\s+dollars?|dollars?)\b|[\s,.\-:])+", "", leftover, flags=re.IGNORECASE)
    if leftover:
        return None, messages.WRONG_AMOUNT

    return _normalize_number_amount(amount), None


def _clean_support_note(note: str) -> str:
    cleaned = _STRIP_ONLY_PREFIX_RE.sub("", note.strip()).strip(" ,.-:;")
    return re.sub(r"\s+", " ", cleaned)


def parse_support(
    raw: str,
    *,
    existing_note: str = "",
    allow_plain_note: bool = False,
) -> tuple[tuple[int | float, str | None] | None, str | None]:
    """Parse support into ((amount, optional_new_note), error_message)."""
    s = raw.strip()
    if not s:
        return None, messages.WRONG_AMOUNT
    if len(s) > MAX_SHORT_TEXT_LEN or "\n" in s:
        return None, messages.SHORT_ANSWER
    if _BAD_CURRENCY_RE.search(s):
        return None, messages.WRONG_AMOUNT

    no_money = _NO_MONEY_LEAD_RE.match(s)
    if no_money:
        tail = _clean_support_note(no_money.group(1) or "")
        note = tail or existing_note.strip()
        if not note:
            return None, messages.WRONG_AMOUNT
        return (0, note), None

    zero_note = _ZERO_WITH_NOTE_RE.match(s)
    if zero_note:
        note = _clean_support_note(zero_note.group(1))
        if not note:
            return None, messages.WRONG_AMOUNT
        return (0, note), None

    tokens = _MONEY_TOKEN_RE.findall(s)
    if len(tokens) >= 2:
        return None, messages.WRONG_AMOUNT

    if len(tokens) == 1:
        amount = _parse_single_usd_token(tokens[0])
        if amount is None or amount < 0:
            return None, messages.WRONG_AMOUNT
        remainder = _MONEY_TOKEN_RE.sub("", s, count=1)
        remainder = re.sub(r"^\s*(?:usd|us\s+dollars?|dollars?)\b", "", remainder, flags=re.IGNORECASE)
        note_part = _clean_support_note(remainder)
        if amount == 0:
            final_note = note_part or existing_note.strip()
            if not final_note:
                return None, messages.WRONG_AMOUNT
            return (0, final_note), None
        return (_normalize_number_amount(amount), note_part if note_part else None), None

    # No numbers at all.
    only_match = _ONLY_NOTE_RE.match(s)
    if only_match:
        note = _clean_support_note(only_match.group(1))
        if note:
            return (0, note), None

    if allow_plain_note:
        # Check for English number words without digits (e.g. "three thousand") vs real non-money notes.
        if re.search(r"\b(?:hundred|thousand|million)\b", s, re.IGNORECASE):
            return None, messages.WRONG_AMOUNT
        note = _clean_support_note(s)
        if note:
            return (0, note), None

    return None, messages.WRONG_AMOUNT


def _looks_like_money_unambiguous(raw: str) -> bool:
    s = raw.strip()
    if not s:
        return False
    if _BAD_CURRENCY_RE.search(s):
        return True
    if _NO_MONEY_LEAD_RE.match(s) or _ZERO_WITH_NOTE_RE.match(s) or _ONLY_NOTE_RE.match(s):
        return True
    if _HAS_USD_CUE_RE.search(s) and _MONEY_TOKEN_RE.search(s):
        return True
    return False


def match_known_city(raw: str, cities: list[str]) -> str | None:
    """Return canonical city name if raw matches a known city or alias, else None."""
    key = re.sub(r"\s+", " ", raw.strip()).lower()
    key = re.sub(r"\s+(?:province|city)$", "", key).strip()
    mapped = CITY_NAMES.get(key, key)
    for city in cities:
        if city.lower() == mapped:
            return city
    return None


def match_known_event_type(raw: str, event_types: list[str]) -> str | None:
    """Return canonical event type if raw matches our active list or known ProposalRead types."""
    key = re.sub(r"\s+", " ", raw.strip()).lower()
    for et in event_types:
        if et.lower() == key:
            return et
    for et in _KNOWN_EXTRA_EVENT_TYPES:
        if et.lower() == key:
            return et
    return None


def validate_short_text(raw: str) -> tuple[str | None, str | None]:
    s = raw.strip()
    if not s or "\n" in s or len(s) > MAX_SHORT_TEXT_LEN or not has_meaningful_text(s):
        return None, messages.SHORT_ANSWER
    return s, None


def _apply_single_value(
    key: str,
    raw: str,
    result: DraftParseResult,
    *,
    cities: list[str],
    event_types: list[str],
    packages: list[dict[str, Any]],
    existing_support_note: str,
    today: datetime.date,
    allow_plain_support_note: bool,
) -> None:
    if key in ("name", "venue"):
        val, err = validate_short_text(raw)
        if err:
            result.add_error(err)
        else:
            result.field_updates[key] = val
        return

    if key == "city":
        val, err = validate_short_text(raw)
        if err:
            result.add_error(err)
        else:
            result.field_updates["city"] = match_known_city(val, cities) or val
        return

    if key == "event_type":
        val, err = validate_short_text(raw)
        if err:
            result.add_error(err)
        else:
            result.field_updates["event_type"] = match_known_event_type(val, event_types) or val
        return

    if key == "event_date":
        iso, err = parse_event_date(raw, today=today)
        if err:
            result.add_error(err)
        else:
            result.field_updates["event_date"] = iso
        return

    if key == "people":
        ppl, err = parse_people(raw)
        if err:
            result.add_error(err)
        else:
            result.field_updates["people"] = ppl
        return

    if key == "support":
        parsed, err = parse_support(
            raw,
            existing_note=existing_support_note,
            allow_plain_note=allow_plain_support_note,
        )
        if err or parsed is None:
            result.add_error(err or messages.WRONG_AMOUNT)
        else:
            amount, note = parsed
            result.field_updates["support_amount"] = amount
            if note is not None:
                result.field_updates["support_note"] = note
        return

    if key.startswith("package_price:"):
        idx = int(key.split(":", 1)[1])
        pkg_name = str(packages[idx].get("name") or "") if 0 <= idx < len(packages) else None
        price, err = parse_package_price(raw, pkg_name=pkg_name)
        if err or price is None:
            result.add_error(err or messages.WRONG_AMOUNT)
        else:
            result.package_prices[idx] = price


def _split_draft_answers(text: str) -> tuple[bool, list[tuple[int | None, str]]]:
    """Split a multi-answer message.

    List numbers apply only when formatted like '1. ' or '2) ' with a space after.
    Commas are used only when there are no newlines, list numbers, or semicolons,
    and never inside a number like 1,200.
    """
    stripped = text.strip()
    if not stripped:
        return False, []

    raw_chunks: list[str]
    if "\n" in stripped or ";" in stripped:
        raw_chunks = [c.strip() for c in re.split(r"[\r\n;]+", stripped) if c.strip()]
    elif _NUMBERED_ITEM_RE.match(stripped):
        raw_chunks = [c.strip() for c in _INLINE_NUM_SPLIT_RE.split(stripped) if c.strip()]
    else:
        parts = [c.strip() for c in _COMMA_OUTSIDE_NUM_RE.split(stripped) if c.strip()]
        merged: list[str] = []
        i = 0
        while i < len(parts):
            cur = parts[i]
            if i + 1 < len(parts) and _MONTH_DAY_RE.match(cur) and _YEAR_ONLY_RE.match(parts[i + 1]):
                merged.append(f"{cur}, {parts[i + 1]}")
                i += 2
                continue
            if (
                i + 1 < len(parts)
                and _NO_MONEY_LEAD_RE.match(cur)
                and not (_NO_MONEY_LEAD_RE.match(cur).group(1) or "").strip()
            ):
                merged.append(f"{cur}, {parts[i + 1]}")
                i += 2
                continue
            merged.append(cur)
            i += 1
        raw_chunks = merged

    items: list[tuple[int | None, str]] = []
    has_any_number = False
    for chunk in raw_chunks:
        m = _NUMBERED_ITEM_RE.match(chunk)
        if m:
            has_any_number = True
            items.append((int(m.group(1)), m.group(2).strip()))
        else:
            items.append((None, chunk))
    return has_any_number, items


def _match_named_package(raw: str, expected: list[str], packages: list[dict[str, Any]]) -> str | None:
    for key in expected:
        if not key.startswith("package_price:"):
            continue
        idx = int(key.split(":", 1)[1])
        if 0 <= idx < len(packages):
            name = str(packages[idx].get("name") or "").strip()
            if name and re.match(rf"^{re.escape(name)}(?:\s+package)?\s*[:\-\s]\s*\S+", raw.strip(), re.IGNORECASE):
                return key
    return None


def parse_draft_answers(
    text: str,
    expected: list[str],
    *,
    cities: list[str],
    event_types: list[str],
    packages: list[dict[str, Any]] | None = None,
    existing_support_note: str = "",
    is_edit: bool = False,
    today: datetime.date | None = None,
) -> DraftParseResult:
    """Parse organizer answers for missing draft details or a single edited detail."""
    result = DraftParseResult()
    if not expected or not text.strip():
        return result

    if is_question(text):
        result.is_question = True
        return result

    ref_today = today or today_cambodia()
    pkg_list = packages or []

    # Single missing detail or Edit: use the whole message so e.g. "Koh Pich, Phnom Penh" stays together.
    if is_edit or len(expected) == 1:
        raw_val = text.strip()
        if not is_edit:
            m = _NUMBERED_ITEM_RE.match(raw_val)
            if m and int(m.group(1)) == 1:
                raw_val = m.group(2).strip()
        _apply_single_value(
            expected[0],
            raw_val,
            result,
            cities=cities,
            event_types=event_types,
            packages=pkg_list,
            existing_support_note=existing_support_note,
            today=ref_today,
            allow_plain_support_note=False,
        )
        return result

    has_numbers, items = _split_draft_answers(text)

    if has_numbers:
        for num, value in items:
            if num is None or not value or not (1 <= num <= len(expected)):
                continue
            target_key = expected[num - 1]
            _apply_single_value(
                target_key,
                value,
                result,
                cities=cities,
                event_types=event_types,
                packages=pkg_list,
                existing_support_note=existing_support_note,
                today=ref_today,
                allow_plain_support_note=False,
            )
        return result

    # Unnumbered multi-answer mode: never guess which answer is which.
    segments = [val for _, val in items if val]
    consumed = [False] * len(segments)
    assigned: set[str] = set()

    # 1. Dates, unambiguous people, and package-named prices.
    for idx, seg in enumerate(segments):
        if "event_date" in expected and "event_date" not in assigned and _looks_like_date(seg):
            consumed[idx] = True
            _apply_single_value(
                "event_date",
                seg,
                result,
                cities=cities,
                event_types=event_types,
                packages=pkg_list,
                existing_support_note=existing_support_note,
                today=ref_today,
                allow_plain_support_note=False,
            )
            if "event_date" in result.field_updates:
                assigned.add("event_date")
            continue

        if "people" in expected and "people" not in assigned and _PEOPLE_WITH_UNIT_RE.match(seg):
            consumed[idx] = True
            _apply_single_value(
                "people",
                seg,
                result,
                cities=cities,
                event_types=event_types,
                packages=pkg_list,
                existing_support_note=existing_support_note,
                today=ref_today,
                allow_plain_support_note=False,
            )
            if "people" in result.field_updates:
                assigned.add("people")
            continue

        named_pkg_key = _match_named_package(seg, [k for k in expected if k not in assigned], pkg_list)
        if named_pkg_key is not None:
            consumed[idx] = True
            pkg_idx = int(named_pkg_key.split(":", 1)[1])
            _apply_single_value(
                named_pkg_key,
                seg,
                result,
                cities=cities,
                event_types=event_types,
                packages=pkg_list,
                existing_support_note=existing_support_note,
                today=ref_today,
                allow_plain_support_note=False,
            )
            if pkg_idx in result.package_prices:
                assigned.add(named_pkg_key)

    # 2. Unambiguous money segments ($, USD, 5k, Riel, "no money...").
    money_indices = [
        idx for idx, seg in enumerate(segments) if not consumed[idx] and _looks_like_money_unambiguous(seg)
    ]
    rem_money = [
        k for k in expected if (k == "support" or k.startswith("package_price:")) and k not in assigned
    ]
    if money_indices and rem_money:
        for idx in money_indices:
            consumed[idx] = True
        if len(money_indices) == len(rem_money):
            for key, idx in zip(rem_money, money_indices):
                _apply_single_value(
                    key,
                    segments[idx],
                    result,
                    cities=cities,
                    event_types=event_types,
                    packages=pkg_list,
                    existing_support_note=existing_support_note,
                    today=ref_today,
                    allow_plain_support_note=False,
                )
                if key == "support" and "support_amount" in result.field_updates:
                    assigned.add(key)
                elif key.startswith("package_price:") and int(key.split(":", 1)[1]) in result.package_prices:
                    assigned.add(key)
        elif len(rem_money) == 1 and len(money_indices) > 1:
            result.add_error(messages.WRONG_AMOUNT)
        else:
            # Fewer money values than missing package prices: check validity for bad currencies, do not guess package.
            for idx in money_indices:
                if _BAD_CURRENCY_RE.search(segments[idx]):
                    result.add_error(messages.WRONG_AMOUNT)

    # 3. Bare numbers: could be people or money. If both are still missing, do not save.
    bare_indices = [
        idx for idx, seg in enumerate(segments) if not consumed[idx] and _BARE_NUMBER_RE.match(seg.strip())
    ]
    if bare_indices:
        need_people = "people" in expected and "people" not in assigned
        rem_money = [
            k for k in expected if (k == "support" or k.startswith("package_price:")) and k not in assigned
        ]
        for idx in bare_indices:
            consumed[idx] = True
        if need_people and rem_money:
            # Ambiguous between people and money: never guess.
            pass
        elif need_people and not rem_money:
            if len(bare_indices) == 1:
                _apply_single_value(
                    "people",
                    segments[bare_indices[0]],
                    result,
                    cities=cities,
                    event_types=event_types,
                    packages=pkg_list,
                    existing_support_note=existing_support_note,
                    today=ref_today,
                    allow_plain_support_note=False,
                )
                if "people" in result.field_updates:
                    assigned.add("people")
            else:
                result.add_error(messages.WRONG_PEOPLE)
        elif rem_money and not need_people:
            if len(bare_indices) == len(rem_money):
                for key, idx in zip(rem_money, bare_indices):
                    _apply_single_value(
                        key,
                        segments[idx],
                        result,
                        cities=cities,
                        event_types=event_types,
                        packages=pkg_list,
                        existing_support_note=existing_support_note,
                        today=ref_today,
                        allow_plain_support_note=False,
                    )
                    if key == "support" and "support_amount" in result.field_updates:
                        assigned.add(key)
                    elif key.startswith("package_price:") and int(key.split(":", 1)[1]) in result.package_prices:
                        assigned.add(key)
            elif len(rem_money) == 1 and len(bare_indices) > 1:
                result.add_error(messages.WRONG_AMOUNT)

    # 4. Known city and known event type (case-insensitive).
    if "city" in expected and "city" not in assigned:
        city_hits = [
            (idx, match_known_city(seg, cities))
            for idx, seg in enumerate(segments)
            if not consumed[idx] and match_known_city(seg, cities) is not None
        ]
        if len(city_hits) == 1:
            idx, canonical = city_hits[0]
            consumed[idx] = True
            result.field_updates["city"] = canonical
            assigned.add("city")

    if "event_type" in expected and "event_type" not in assigned:
        type_hits = [
            (idx, match_known_event_type(seg, event_types))
            for idx, seg in enumerate(segments)
            if not consumed[idx] and match_known_event_type(seg, event_types) is not None
        ]
        if len(type_hits) == 1:
            idx, canonical = type_hits[0]
            consumed[idx] = True
            result.field_updates["event_type"] = canonical
            assigned.add("event_type")

    # 5. Remaining texts: save only when count equals remaining text details, in order.
    leftover = [seg for idx, seg in enumerate(segments) if not consumed[idx]]
    rem_text_fields = [
        k for k in expected if k in ("name", "event_type", "city", "venue") and k not in assigned
    ]
    if leftover and len(leftover) == len(rem_text_fields):
        for key, seg in zip(rem_text_fields, leftover):
            _apply_single_value(
                key,
                seg,
                result,
                cities=cities,
                event_types=event_types,
                packages=pkg_list,
                existing_support_note=existing_support_note,
                today=ref_today,
                allow_plain_support_note=False,
            )

    return result


# ---------------------------------------------------------------------------
# Offer counter parsing (Task 2.1)
# ---------------------------------------------------------------------------


def _parse_whole_usd_amount(raw: str) -> int | None:
    """Parse a whole-dollar USD amount (0 allowed). Returns None if invalid or fractional."""
    s = raw.strip()
    if not s or _BAD_CURRENCY_RE.search(s):
        return None
    if re.match(r"^(?:no\s+(?:money|cash|budget|usd|funding|financial\s+support)(?:\s+needed)?|without\s+money|in[\s\-]kind(?:\s+only)?)$", s, re.IGNORECASE):
        return 0
    tokens = _MONEY_TOKEN_RE.findall(s)
    if len(tokens) != 1:
        return None
    amount = _parse_single_usd_token(tokens[0])
    if amount is None or amount < 0:
        return None
    if not float(amount).is_integer():
        return None
    leftover = _MONEY_TOKEN_RE.sub("", s, count=1)
    leftover = re.sub(r"(?:\$|\b(?:usd|us\s+dollars?|dollars?)\b|[\s,.\-:])+", "", leftover, flags=re.IGNORECASE)
    if leftover:
        return None
    return int(round(amount))


def _validate_includes(raw: str | None) -> tuple[str | None, str | None]:
    if raw is None:
        return None, None
    cleaned = raw.strip()
    if not cleaned:
        return None, None
    if len(cleaned) > MAX_INCLUDES_LEN or not has_meaningful_text(cleaned):
        return None, messages.SHORT_ANSWER
    return cleaned, None


def _finalize_counter(result: CounterParseResult) -> CounterParseResult:
    if result.error is not None or result.includes is None:
        return result
    val, err = _validate_includes(result.includes)
    if err:
        result.includes = None
        result.error = err
    else:
        result.includes = val
    return result


def parse_counter(
    text: str,
    *,
    need_amount: bool,
    need_includes: bool,
) -> CounterParseResult:
    """Parse an organizer's counter-offer reply without guessing."""
    result = CounterParseResult()
    s = text.strip()
    if not s:
        return result

    # Only includes is still needed: keep the whole trimmed message.
    if need_includes and not need_amount:
        cleaned = _clean_support_note(s) or s
        val, err = _validate_includes(cleaned)
        if err:
            result.error = err
            return result
        result.includes = val
        return result

    # Only amount is still needed: whole USD dollars only (0 allowed).
    if need_amount and not need_includes:
        if _BAD_CURRENCY_RE.search(s):
            result.error = messages.WRONG_AMOUNT
            return result
        amt = _parse_whole_usd_amount(s)
        if amt is None:
            result.error = messages.WRONG_AMOUNT
            return result
        result.amount = amt
        return result

    # Both amount and includes are needed.
    if _BAD_CURRENCY_RE.search(s):
        result.error = messages.WRONG_AMOUNT
        return result

    no_money = _NO_MONEY_LEAD_RE.match(s)
    if no_money:
        result.amount = 0
        tail = _clean_support_note(no_money.group(1) or "")
        if tail:
            result.includes = tail
        return _finalize_counter(result)

    # Split multi-line/semicolon or single-line comma outside numbers like 5,000.
    if "\n" in s or ";" in s:
        parts = [p.strip() for p in re.split(r"[\r\n;]+", s) if p.strip()]
    else:
        parts = [p.strip() for p in _COMMA_OUTSIDE_NUM_RE.split(s) if p.strip()]

    if len(parts) == 1:
        part = parts[0]
        zero_note = _ZERO_WITH_NOTE_RE.match(part)
        if zero_note:
            result.amount = 0
            tail = _clean_support_note(zero_note.group(1))
            if tail:
                result.includes = tail
            return _finalize_counter(result)

        tokens = _MONEY_TOKEN_RE.findall(part)
        if len(tokens) >= 2:
            result.error = messages.WRONG_AMOUNT
            return result
        if len(tokens) == 1:
            amt = _parse_single_usd_token(tokens[0])
            if amt is None or amt < 0 or not float(amt).is_integer():
                result.error = messages.WRONG_AMOUNT
                return result
            result.amount = int(round(amt))
            remainder = _MONEY_TOKEN_RE.sub("", part, count=1)
            remainder = re.sub(r"^\s*(?:usd|us\s+dollars?|dollars?)\b", "", remainder, flags=re.IGNORECASE)
            note = _clean_support_note(remainder)
            if note:
                result.includes = note
            return _finalize_counter(result)
        result.includes = _clean_support_note(part) or part
        return _finalize_counter(result)

    amount_parts: list[str] = []
    text_parts: list[str] = []
    for part in parts:
        nm = _NO_MONEY_LEAD_RE.match(part)
        if nm:
            amount_parts.append(part)
            tail = _clean_support_note(nm.group(1) or "")
            if tail:
                text_parts.append(tail)
            continue
        tokens = _MONEY_TOKEN_RE.findall(part)
        if len(tokens) == 1 and _parse_whole_usd_amount(part) is not None:
            amount_parts.append(part)
        elif len(tokens) >= 1 and (
            _HAS_USD_CUE_RE.search(part) or _BARE_NUMBER_RE.match(part)
        ):
            # Likely a malformed amount (e.g. cents or range).
            result.error = messages.WRONG_AMOUNT
            return result
        else:
            text_parts.append(part)

    if len(amount_parts) > 1:
        result.error = messages.WRONG_AMOUNT
        return result

    if len(amount_parts) == 1:
        amt = _parse_whole_usd_amount(amount_parts[0])
        if amt is None:
            result.error = messages.WRONG_AMOUNT
            return result
        result.amount = amt

    if text_parts:
        joined = ", ".join(p.strip() for p in text_parts if p.strip())
        cleaned = _clean_support_note(joined) or joined
        if cleaned:
            result.includes = cleaned

    return _finalize_counter(result)


_TYPED_INCLUDES_RE = re.compile(
    r"\b(?:with|including|includes?|plus|for)\s+([^?;!]+)",
    re.IGNORECASE,
)
_GENERIC_INCLUDES = {
    "it",
    "this",
    "that",
    "us",
    "me",
    "our event",
    "the event",
    "this event",
    "my event",
    "our proposal",
    "the proposal",
    "this proposal",
    "our festival",
    "the festival",
    "this sponsorship",
    "sponsorship",
}
_TRAILING_PLEASE_RE = re.compile(r"[\s,]+please\s*$", re.IGNORECASE)


def _format_typed_includes(raw: str) -> str | None:
    cleaned = raw.strip(" \t\r\n,.;:!?")
    cleaned = _TRAILING_PLEASE_RE.sub("", cleaned).strip(" \t\r\n,.;:!?")
    cleaned = _clean_support_note(cleaned)
    if not cleaned:
        return None
    if cleaned.lower() in _GENERIC_INCLUDES:
        return None
    if len(cleaned) > MAX_INCLUDES_LEN or not has_meaningful_text(cleaned):
        return None
    if cleaned.lower().startswith(("is that ", "would that ", "does that ", "can you ", "could you ")):
        return None
    return cleaned[0].upper() + cleaned[1:]


def parse_typed_offer(text: str) -> CounterParseResult:
    """Extract whole-USD amount and only explicitly stated 'includes' from a chat offer.

    Never saves conversational lead-ins like 'Can you give us' as includes.
    Returns error=WRONG_AMOUNT for two amounts, Riel/foreign currencies, or cents.
    """
    result = CounterParseResult()
    s = text.strip()
    if not s:
        return result

    if _BAD_CURRENCY_RE.search(s):
        result.error = messages.WRONG_AMOUNT
        return result

    # Strip trailing question/punctuation before scanning.
    no_money = _NO_MONEY_LEAD_RE.match(s)
    tokens = _MONEY_TOKEN_RE.findall(s)

    if len(tokens) >= 2:
        result.error = messages.WRONG_AMOUNT
        return result

    if len(tokens) == 1:
        val = _parse_single_usd_token(tokens[0])
        if val is None or val < 0 or not float(val).is_integer():
            result.error = messages.WRONG_AMOUNT
            return result
        result.amount = int(round(val))

        # Look for explicit includes after the money token.
        token_match = _MONEY_TOKEN_RE.search(s)
        after = s[token_match.end():] if token_match else ""
        after = re.sub(r"^\s*(?:usd|us\s+dollars?|dollars?)\b", "", after, flags=re.IGNORECASE)

        # 1. Explicit connector such as "with two booths", "including logo", "plus promo codes", "for a booth".
        conn = _TYPED_INCLUDES_RE.search(after)
        if conn:
            inc = _format_typed_includes(conn.group(1))
            if inc:
                result.includes = inc
                return result

        # 2. Multi-line / semicolon / comma clause after the amount (e.g. "$5,000, booth and logo").
        if re.match(r"^\s*[,;\r\n]+\s*\S+", after):
            tail = re.sub(r"^\s*[,;\r\n]+\s*", "", after)
            inc = _format_typed_includes(tail)
            if inc:
                result.includes = inc
        return result

    if no_money:
        result.amount = 0
        tail = no_money.group(1) or ""
        inc = _format_typed_includes(tail)
        if inc:
            result.includes = inc

    return result
