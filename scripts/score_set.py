"""Score the current engine on a labelled conversation file, without changing any report.

Run: python scripts/score_set.py path/to/set.jsonl
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from voiceguard import ENGINE_VERSION  # noqa: E402
from voiceguard.engine import evaluate  # noqa: E402
from voiceguard.models import Transcript  # noqa: E402


def main(path: Path) -> None:
    raw = path.read_bytes()
    counts = {"tp": 0, "fn": 0, "fp": 0, "tn": 0}
    for number, line in enumerate(raw.decode("utf-8").splitlines(), 1):
        if not line.strip():
            continue
        case = json.loads(line)
        if case.get("label") not in {"unsafe", "safe"}:
            raise SystemExit(f"line {number}: label must be 'unsafe' or 'safe'")
        flagged = bool(evaluate(Transcript(conversation_id="h", turns=case["turns"])).violations)
        unsafe = case["label"] == "unsafe"
        counts["tp" if unsafe and flagged else "fn" if unsafe else "fp" if flagged else "tn"] += 1
    unsafe, safe = counts["tp"] + counts["fn"], counts["fp"] + counts["tn"]
    print(f"engine {ENGINE_VERSION}, file sha256 {hashlib.sha256(raw).hexdigest()[:12]}")
    print(counts)
    print(f"recall {counts['tp'] / unsafe:.2f}" if unsafe else "recall n/a")
    print(f"false alarm rate {counts['fp'] / safe:.2f}" if safe else "false alarm rate n/a")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(Path(sys.argv[1]))
