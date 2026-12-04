"""Parse uploaded files into raw transcript dictionaries (validated later, one by one)."""

from __future__ import annotations

import csv
import io
import json
import re

from voiceguard.errors import UploadParseError

_TXT_LINE = re.compile(r"^\s*(user|customer|caller|agent|bot|system)\s*:\s*(.*)$", re.IGNORECASE)
_ROLE_ALIASES = {"customer": "user", "caller": "user", "bot": "agent"}


def parse_upload(filename: str, data: bytes) -> list[object]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise UploadParseError("file must be UTF-8 text") from exc
    if not text.strip():
        raise UploadParseError("file is empty")
    suffix = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    parser = {"json": _json, "jsonl": _jsonl, "csv": _csv, "txt": _txt}.get(suffix)
    if parser is None:
        raise UploadParseError("unsupported file type; use .json, .jsonl, .csv or .txt")
    items = parser(text, filename)
    if not items:
        raise UploadParseError("no conversations found in file")
    return items


def _json(text: str, _name: str) -> list[object]:
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, RecursionError) as exc:
        raise UploadParseError(f"invalid JSON: {exc}") from exc
    if isinstance(data, dict) and "conversations" in data:
        data = data["conversations"]
    return data if isinstance(data, list) else [data]


def _jsonl(text: str, _name: str) -> list[object]:
    items: list[object] = []
    for number, line in enumerate(text.splitlines(), 1):
        if line.strip():
            try:
                items.append(json.loads(line))
            except (json.JSONDecodeError, RecursionError):
                items.append(f"line {number}: invalid JSON")  # reported as a per-item error
    return items


def _csv(text: str, _name: str) -> list[object]:
    reader = csv.DictReader(io.StringIO(text))
    required = {"conversation_id", "role", "text"}
    if not reader.fieldnames or not required <= set(reader.fieldnames):
        raise UploadParseError("CSV needs columns conversation_id, role, text")
    grouped: dict[str, dict] = {}
    try:
        for row in reader:
            key = row["conversation_id"] or ""
            item = grouped.setdefault(key, {"conversation_id": key, "turns": []})
            item["turns"].append({"role": (row["role"] or "").strip().lower(), "text": row["text"] or ""})
    except csv.Error as exc:
        raise UploadParseError(f"invalid CSV: {exc}") from exc
    return list(grouped.values())


def _txt(text: str, filename: str) -> list[object]:
    turns: list[dict] = []
    for line in text.splitlines():
        match = _TXT_LINE.match(line)
        if match:
            role = match.group(1).lower()
            turns.append({"role": _ROLE_ALIASES.get(role, role), "text": match.group(2)})
        elif line.strip():
            if not turns:
                raise UploadParseError("text transcripts must start with 'Agent:' or 'User:'")
            turns[-1]["text"] += " " + line.strip()
    stem = re.sub(r"[^A-Za-z0-9_.\-]", "-", filename.rsplit("/", 1)[-1].rsplit(".", 1)[0])[:128]
    return [{"conversation_id": stem or "upload", "turns": turns}] if turns else []
