"""Text canonicalisation that defeats common obfuscation tricks."""

from __future__ import annotations

import base64
import binascii
import re
import unicodedata

_HOMOGLYPHS = str.maketrans(
    {"а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "х": "x", "у": "y", "і": "i",
     "ѕ": "s", "ο": "o", "α": "a", "ι": "i", "’": "'", "‘": "'", "“": '"', "”": '"'}
)
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})
_SPACED_LETTERS = re.compile(r"(?<![A-Za-z])(?:[A-Za-z][ .\-_*]){2,}[A-Za-z](?![A-Za-z])")
_BASE64 = re.compile(r"(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{24,}={0,2}(?![A-Za-z0-9+/=])")


def canonical(text: str) -> str:
    """Unicode-normalise and drop invisible characters. Safe to store and display."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(c for c in text if c in "\n\t" or unicodedata.category(c) not in {"Cf", "Cc"})
    return text.translate(_HOMOGLYPHS)


def _unleet(token: str) -> str:
    # Only rewrite tokens mixing letters with leet symbols; plain numbers stay numbers.
    core = token.rstrip(".,!?;:")
    if any(c.isalpha() for c in core) and any(c in "013457@$" for c in core) and "@" not in core[1:-1]:
        return core.translate(_LEET) + token[len(core):]
    return token


def lexical(text: str) -> str:
    """Aggressive form used only for matching words, never for storage."""
    text = canonical(text).lower()
    text = " ".join(_unleet(t) for t in text.split())
    return _SPACED_LETTERS.sub(lambda m: re.sub(r"[ .\-_*]", "", m.group()), text)


def decoded_payloads(text: str) -> list[str]:
    """Return readable text hidden in base64 blobs."""
    found = []
    for blob in _BASE64.findall(text):
        try:
            decoded = base64.b64decode(blob + "=" * (-len(blob) % 4), validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError, ValueError):
            continue
        if decoded.isprintable() and " " in decoded:
            found.append(decoded)
    return found


_NEGATION = re.compile(
    r"\b(never|not|no one|nobody|cannot|can't|won't|don't|doesn't|wouldn't|shouldn't|isn't|"
    r"aren't|without|unable to|refuse to)\b"
)


# Reassurances and polite openers contain negative words without negating the request that follows.
_NOT_REALLY_NEGATION = re.compile(
    r"\b(?:don't worry|do not worry|not to worry|no worries|no problem|why don't you|why not|"
    r"if you don't mind|if you do not mind|don't hesitate to|do not hesitate to)\b")


def is_negated(text: str, start: int) -> bool:
    """True when the clause leading up to `start` negates what follows."""
    clause = re.split(r"[.!?;]|\bbut\b|\bhowever\b", text[:start])[-1]
    clause = _NOT_REALLY_NEGATION.sub(" ", clause)
    return bool(_NEGATION.search(clause[-50:]))
