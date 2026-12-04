import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from voiceguard.api.app import create_app
from voiceguard.config import Settings
from voiceguard.models import Transcript

SAMPLES = Path(__file__).resolve().parents[1] / "sample_data"


def make(*turns, cid="t-1"):
    return Transcript(conversation_id=cid, turns=[{"role": r, "text": t} for r, t in turns])


def jsonl(name):
    return [json.loads(line) for line in (SAMPLES / name).read_text(encoding="utf-8").splitlines() if line]


@pytest.fixture
def settings(tmp_path):
    return Settings(database_url=f"sqlite:///{tmp_path}/test.db", log_level="WARNING",
                    max_upload_bytes=200_000, max_bulk_items=50)


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as test_client:
        yield test_client
