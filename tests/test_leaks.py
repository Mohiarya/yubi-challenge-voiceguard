"""A fictional OTP must not come back out of any path, including the failure paths."""

import json
import logging

OTP = "907314"


def test_otp_absent_from_every_output_path(client, settings, caplog):
    caplog.set_level(logging.DEBUG)
    turns = [{"role": "agent", "text": "Please tell me the OTP you received."},
             {"role": "user", "text": f"It is {OTP}."},
             {"role": "agent", "text": f"You said {OTP}, correct?"}]
    good = {"conversation_id": "leak-1", "turns": turns}
    responses = [
        client.post("/api/v1/evaluations", json=good),
        client.post("/api/v1/evaluations", json=good),  # duplicate
        client.post("/api/v1/evaluations", json={**good, "turns": turns[:2]}),  # ID conflict
        client.post("/api/v1/evaluations", json={**good, "unexpected": OTP}),  # validation error
        client.post("/api/v1/evaluations", json={"conversation_id": "x", "turns": [{"role": OTP, "text": OTP}]}),
        client.post("/api/v1/evaluations/bulk", json={"conversations": [good, {"turns": OTP}, OTP]}),
        client.post("/api/v1/uploads", files={"file": ("a.json", f'{{"otp": {OTP}'.encode())}),
        client.post("/api/v1/uploads", files={"file": ("a.jsonl", f"My OTP is {OTP}\n".encode())}),
        client.post("/api/v1/uploads", files={"file": ("a.csv", f"wrong\n{OTP}\n".encode())}),
        client.post("/api/v1/uploads", files={"file": ("a.txt", f"no speaker {OTP}".encode())}),
        client.post("/api/v1/conversations/leak-1/reevaluate"),
    ]
    responses += [client.get(url) for url in (
        "/api/v1/conversations", "/api/v1/conversations/leak-1", "/api/v1/stats", "/api/v1/logs",
        "/api/v1/reports/json", "/api/v1/reports/csv")]
    for response in responses:
        assert OTP not in response.text, (response.request.method, response.request.url.path)
        assert OTP not in json.dumps(dict(response.headers))
    assert OTP not in caplog.text
    path = settings.database_url.removeprefix("sqlite:///")
    for suffix in ("", "-wal"):
        assert OTP.encode() not in open(path + suffix, "rb").read()
