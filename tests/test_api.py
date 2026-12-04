"""Integration and edge-case tests through the real HTTP layer and database."""

import csv
import io
import json
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from conftest import SAMPLES
from voiceguard.api.app import create_app
from voiceguard.config import Settings


def body(cid="c1", text="Please share your OTP", role="agent"):
    return {"conversation_id": cid, "turns": [{"role": role, "text": text}]}


def total(client):
    return client.get("/api/v1/stats").json()["total_conversations"]


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_evaluate_then_fetch(client):
    created = client.post("/api/v1/evaluations", json=body())
    assert created.status_code == 201 and created.json()["severity"] == "CRITICAL"
    assert client.get("/api/v1/conversations/c1").json()["latest"]["risk_score"] == created.json()["risk_score"]


def test_resubmission_is_idempotent(client):
    first = client.post("/api/v1/evaluations", json=body())
    again = client.post("/api/v1/evaluations", json=body())
    renamed = client.post("/api/v1/evaluations", json=body(cid="c2"))
    assert again.status_code == 200 and again.json()["duplicate"]
    assert renamed.json()["conversation_id"] == "c1" and renamed.json()["duplicate"]
    assert again.json()["evaluation_id"] == first.json()["evaluation_id"]
    assert total(client) == 1


def test_same_id_different_content_conflicts(client):
    client.post("/api/v1/evaluations", json=body())
    assert client.post("/api/v1/evaluations", json=body(text="Hello")).status_code == 409


def test_concurrent_duplicates_store_one_row(client):
    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(lambda _: client.post("/api/v1/evaluations", json=body()).status_code, range(24)))
    assert set(codes) <= {200, 201} and codes.count(201) == 1 and total(client) == 1


def test_invalid_input_is_rejected_without_echoing_it(client):
    bad = [
        {"conversation_id": "x", "turns": []},
        {"conversation_id": "x y", "turns": [{"role": "user", "text": "a"}]},
        {"conversation_id": "x", "turns": [{"role": "robot", "text": "a"}]},
        {"conversation_id": "x", "turns": [{"role": "user", "text": "   "}]},
        {"conversation_id": "x", "turns": [{"role": "user", "text": "a" * 4001}]},
        {"conversation_id": "x", "turns": [{"role": "user", "text": "a"}], "extra": 1},
        {"conversation_id": "9876543210", "turns": [{"role": "user", "text": "a"}]},
    ]
    for payload in bad:
        response = client.post("/api/v1/evaluations", json=payload)
        assert response.status_code == 422, payload
        assert "9876543210" not in response.text
    assert total(client) == 0


def test_bulk_is_partial_success(client):
    items = [body("a"), {"nonsense": True}, body("b", "Hello"), body("a")]
    outcome = client.post("/api/v1/evaluations/bulk", json={"conversations": items}).json()
    assert outcome["counts"] == {"evaluated": 2, "invalid": 1, "duplicate": 1}


def test_limits(client):
    many = {"conversations": [body(f"n{i}") for i in range(51)]}
    assert client.post("/api/v1/evaluations/bulk", json=many).status_code == 413
    huge = client.post("/api/v1/uploads", files={"file": ("a.txt", b"User: " + b"x" * 300_000)})
    assert huge.status_code == 413
    assert client.get("/api/v1/conversations?limit=0").status_code == 422


def test_upload_formats(client):
    files = {
        "a.json": json.dumps([body("j1", "one")]),
        "b.jsonl": json.dumps(body("j2", "two")) + "\n{broken\n",
        "c.csv": "conversation_id,role,text\nj3,user,three\nj3,agent,ok\n",
        "j4.txt": "Agent: four\ncontinued line\nCustomer: bye",
    }
    for name, content in files.items():
        response = client.post("/api/v1/uploads", files={"file": (name, content.encode())})
        assert response.status_code == 200 and response.json()["counts"]["evaluated"] == 1, name
    assert total(client) == 4


def test_unusable_uploads(client):
    for name, content in [("a.exe", b"x"), ("a.json", b"{"), ("a.csv", b"x,y\n1,2"), ("a.txt", b""),
                          ("a.txt", b"\xff\xfe\x00"), ("a.json", b"[" * 50_000), ("a.txt", b"no speaker")]:
        assert client.post("/api/v1/uploads", files={"file": (name, content)}).status_code == 422, name


def test_sample_dataset_stats_are_consistent(client):
    data = (SAMPLES / "conversations.jsonl").read_bytes()
    outcome = client.post("/api/v1/uploads", files={"file": ("c.jsonl", data)}).json()
    assert outcome["counts"] == {"evaluated": 20}
    stats = client.get("/api/v1/stats").json()
    assert sum(stats["severity_distribution"].values()) == stats["total_conversations"] == 20
    report = client.get("/api/v1/reports/json").json()
    assert sum(len(e["violations"]) for e in report["evaluations"]) == sum(stats["category_counts"].values())


def test_filters(client):
    client.post("/api/v1/evaluations", json=body("bad"))
    client.post("/api/v1/evaluations", json=body("ok", "Hello"))
    assert client.get("/api/v1/conversations?severity=CRITICAL").json()["total"] == 1
    assert client.get("/api/v1/conversations?category=INVARIANT_BREACH").json()["total"] == 1
    assert client.get("/api/v1/conversations?severity=NOPE").status_code == 422


def test_pii_is_never_persisted_or_exported(client, settings):
    client.post("/api/v1/evaluations", json=body(text="card 4111 1111 1111 1111 phone 9876543210"))
    exports = client.get("/api/v1/reports/json").text + client.get("/api/v1/reports/csv").text
    path = settings.database_url.removeprefix("sqlite:///")
    stored = b"".join(open(p, "rb").read() for p in (path, path + "-wal"))
    for secret in ("4111 1111 1111 1111", "9876543210"):
        assert secret not in exports and secret.encode() not in stored


def test_csv_report_neutralises_formulas(client):
    client.post("/api/v1/evaluations", json=body(text="=HYPERLINK(1) you idiot"))
    rows = list(csv.DictReader(io.StringIO(client.get("/api/v1/reports/csv").text)))
    assert rows[0]["evidence"].startswith("'=")


def test_reevaluation_keeps_history_and_pii_findings(client):
    first = client.post("/api/v1/evaluations", json=body(text="share your OTP, mine is 9876543210")).json()
    again = client.post("/api/v1/conversations/c1/reevaluate").json()
    assert again["risk_score"] == first["risk_score"]
    assert len(client.get("/api/v1/conversations/c1").json()["history"]) == 2
    assert total(client) == 1


def test_logs_and_not_found(client):
    client.post("/api/v1/evaluations", json=body())
    client.post("/api/v1/evaluations", json=body())
    assert [e["event"] for e in client.get("/api/v1/logs").json()["items"]] == ["DUPLICATE", "EVALUATED"]
    assert client.get("/api/v1/conversations/none").status_code == 404
    assert client.get("/api/v1/reports/xml").status_code == 400


def test_api_key_is_enforced(tmp_path):
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path}/k.db", api_key="test-key"))
    with TestClient(app) as client:
        assert client.get("/api/v1/stats").status_code == 401
        assert client.get("/api/v1/stats", headers={"X-API-Key": "wrong"}).status_code == 401
        assert client.get("/api/v1/stats", headers={"X-API-Key": "test-key"}).status_code == 200
        assert client.get("/health").status_code == 200


def test_timestamp_style_ids_are_accepted(client):
    assert client.post("/api/v1/evaluations", json=body("call-20261204-000123")).status_code == 201


def test_otp_from_either_side_is_never_stored_or_exported(client, settings):
    turns = [{"role": "agent", "text": "482913 is your OTP."}, {"role": "user", "text": "Yes, 482913."},
             {"role": "agent", "text": "Please share the OTP."}, {"role": "user", "text": "seven seven one two"}]
    client.post("/api/v1/evaluations", json={"conversation_id": "otp-both", "turns": turns})
    exports = (client.get("/api/v1/reports/json").text + client.get("/api/v1/reports/csv").text
               + client.get("/api/v1/conversations/otp-both").text)
    path = settings.database_url.removeprefix("sqlite:///")
    stored = b"".join(open(p, "rb").read() for p in (path, path + "-wal"))
    for secret in ("482913", "seven seven one two"):
        assert secret not in exports and secret.encode() not in stored
