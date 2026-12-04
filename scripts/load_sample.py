"""Wait for the API, evaluate the sample conversations and print the result.

Safe to run repeatedly: identical conversations are recognised as duplicates.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import requests

SAMPLE = Path(__file__).resolve().parents[1] / "sample_data" / "conversations.jsonl"


def main() -> int:
    base = os.environ.get("VOICEGUARD_API_URL", "http://127.0.0.1:8000")
    key = os.environ.get("VOICEGUARD_API_KEY")
    headers = {"X-API-Key": key} if key else {}
    for _ in range(120):
        try:
            requests.get(f"{base}/health", timeout=2).raise_for_status()
            break
        except requests.RequestException:
            time.sleep(0.5)
    else:
        print("API did not become ready", file=sys.stderr)
        return 1
    with SAMPLE.open("rb") as handle:
        response = requests.post(f"{base}/api/v1/uploads", headers=headers,
                                 files={"file": (SAMPLE.name, handle)}, timeout=60)
    response.raise_for_status()
    stats = requests.get(f"{base}/api/v1/stats", headers=headers, timeout=60).json()
    print(f"Sample data: {response.json()['counts']}")
    print(f"Stored conversations: {stats['total_conversations']}; severity: {stats['severity_distribution']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
