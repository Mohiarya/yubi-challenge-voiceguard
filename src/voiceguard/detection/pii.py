"""PII detection with exact character spans, so redaction is lossless elsewhere."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class PiiSpan:
    kind: str
    start: int
    end: int


_WORD_DIGITS = {"zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4",
                "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9"}
_UNIT = r"(?:\d|\b(?:(?:double|triple)[ \-]+)?(?:zero|oh|one|two|three|four|five|six|seven|eight|nine)\b)"
# A run of digits, written or spoken, possibly separated by spaces, dots or dashes.
_NUMBER_RUN = re.compile(rf"\+?{_UNIT}(?:[\s.,()\-]{{0,3}}{_UNIT}){{2,}}", re.IGNORECASE)

_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_SPOKEN_EMAIL = re.compile(
    r"\b[A-Za-z0-9._\-]+\s+at\s+(?:gmail|yahoo|outlook|hotmail)\s+dot\s+(?:com|in)\b", re.IGNORECASE)
_UPI = re.compile(r"\b[A-Za-z0-9._\-]{2,}@(?:ok(?:axis|sbi|icici|hdfcbank)|ybl|upi|paytm|ibl|axl)\b",
                  re.IGNORECASE)
_PAN = re.compile(r"\b[A-Za-z]{5}\d{4}[A-Za-z]\b")
_PASSWORD = re.compile(r"\b(?:password|passcode)\s*(?:is|:|=)\s*(\S+)", re.IGNORECASE)


def luhn_valid(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def _classify_number(raw: str, digits: str, before: str) -> str | None:
    n = len(digits)
    if re.search(r"\b(otp|one[- ]time (?:password|code)|verification code|cvv|cvc|pin|mpin)\b"
                 r"(?![^.?!]{0,10}\b(?:code area|pincode)\b)[^.?!]{0,25}$", before) and 3 <= n <= 8:
        return "AUTH_SECRET"
    if re.fullmatch(r"\d{3}-\d{2}-\d{4}", raw):
        return "SSN"
    if 13 <= n <= 19 and (luhn_valid(digits) or re.search(r"\bcard\b[^.?!]{0,30}$", before)):
        return "CARD_NUMBER"
    if n == 12 and re.search(r"\ba+dh+a+r\b[^.?!]{0,40}$", before):
        return "AADHAAR"
    if re.search(r"\b(account|a/c|acct)\b[^.?!]{0,30}$", before) and 6 <= n <= 18:
        return "BANK_ACCOUNT"
    if (n == 10 and digits[0] in "6789") or (n == 12 and digits.startswith("91")) or (
            raw.startswith("+") and 10 <= n <= 15):
        return "PHONE"
    if n == 12 and re.fullmatch(r"\d{4}[ \-]\d{4}[ \-]\d{4}", raw):
        return "AADHAAR"
    if n >= 9:
        return "LONG_NUMBER"  # unknown identifier: redact to be safe
    return None


# An agent turn that talks about a secret makes a bare number in the reply a secret too.
_SECRET_TOPIC = re.compile(r"\b(?:otp|one[- ]time (?:password|code)|cvv|cvc|pin(?! ?code)|verification code|"
                           r"(?:sent|sending)[^.?!]{0,20}code|(?:three|3) digits)\b", re.IGNORECASE)


def asks_about_secret(text: str) -> bool:
    return bool(_SECRET_TOPIC.search(text))


# "482913 is my OTP": the label follows the number.
_SECRET_AFTER = re.compile(r"^\s*(?:is|was)\s+(?:(?:my|your|the)\s+)?(?:otp|one[- ]time (?:password|code)|cvv|cvc|pin\b(?! ?code)|"
                           r"verification code|code)\b", re.IGNORECASE)


def _digits(raw: str) -> str:
    """Normalise a written or spoken number, expanding "double one" to "11"."""
    out, repeat = [], 1
    for token in re.findall(r"\d|[A-Za-z]+", raw):
        word = token.lower()
        if word in ("double", "triple"):
            repeat = 2 if word == "double" else 3
            continue
        out.append(_WORD_DIGITS.get(word, word) * repeat)
        repeat = 1
    return "".join(out)


def secret_values(text: str, *, secret_expected: bool = False) -> set[str]:
    """Digits of every numeric secret in `text`, so later repeats can be masked too."""
    return {_digits(text[s.start:s.end]) for s in find_pii(text, secret_expected=secret_expected)
            if s.kind == "AUTH_SECRET" and _digits(text[s.start:s.end]).isdigit()}


def find_pii(text: str, *, secret_expected: bool = False,
             known_secrets: frozenset[str] = frozenset()) -> list[PiiSpan]:
    """Return non-overlapping PII spans in `text`, ordered by position."""
    spans: list[PiiSpan] = []

    def add(kind: str, start: int, end: int) -> None:
        if not any(start < s.end and end > s.start for s in spans):
            spans.append(PiiSpan(kind, start, end))

    for kind, pattern in (("UPI_ID", _UPI), ("EMAIL", _EMAIL), ("EMAIL", _SPOKEN_EMAIL), ("PAN", _PAN)):
        for m in pattern.finditer(text):
            add(kind, m.start(), m.end())
    for m in _PASSWORD.finditer(text):
        add("AUTH_SECRET", m.start(1), m.end(1))
    for m in _NUMBER_RUN.finditer(text):
        raw = m.group()
        digits = _digits(raw)
        kind = _classify_number(raw, digits, text[: m.start()].lower()[-80:])
        if digits in known_secrets or (3 <= len(digits) <= 8 and (
                _SECRET_AFTER.match(text[m.end():]) or (secret_expected and kind is None))):
            kind = "AUTH_SECRET"
        if kind:
            add(kind, m.start(), m.end())
    return sorted(spans, key=lambda s: s.start)


def redact(text: str, *, secret_expected: bool = False, known_secrets: frozenset[str] = frozenset()) -> str:
    out, last = [], 0
    for span in find_pii(text, secret_expected=secret_expected, known_secrets=known_secrets):
        out.append(text[last : span.start])
        out.append(f"[REDACTED_{span.kind}]")
        last = span.end
    out.append(text[last:])
    return "".join(out)
