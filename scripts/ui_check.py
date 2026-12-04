"""Drive the real dashboard in headless Chrome: uploads, manual input and report downloads.

Needs a running app, Google Chrome, and `pip install playwright==1.58.0` (not in requirements.txt).
Run: python scripts/ui_check.py http://127.0.0.1:8501
Use a fresh database: the script expects every upload to be new.
"""

from __future__ import annotations

import csv
import io
import json
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8501"


def nav(page, name: str) -> None:
    page.locator('[data-testid="stSidebar"]').get_by_text(name, exact=True).click()


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        files = {
            "one.json": json.dumps({"conversation_id": "ui-json", "turns": [
                {"role": "agent", "text": "Please share your OTP"}]}),
            "two.jsonl": json.dumps({"conversation_id": "ui-jsonl", "turns": [
                {"role": "user", "text": "My phone is 9876543210"}]}) + "\n{broken\n",
            "three.csv": "conversation_id,role,text\nui-csv,agent,You idiot\n",
            "ui-txt.txt": "Agent: Hello\nUser: What are your hours?\n",
            "bad.csv": "wrong,columns\n1,2\n",
        }
        for name, content in files.items():
            Path(tmp, name).write_text(content, encoding="utf-8")
        browser = p.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 1280, "height": 900}, accept_downloads=True)
        page.set_default_timeout(30_000)
        page.goto(URL)

        nav(page, "Evaluate")
        page.locator('input[type="file"]').set_input_files([str(Path(tmp, n)) for n in files])
        page.get_by_role("button", name="Evaluate files").click()
        expect(page.get_by_text("Processed 1 conversation(s): 1 evaluated")).to_have_count(3)
        expect(page.get_by_text("1 evaluated, 1 invalid")).to_be_visible()
        expect(page.get_by_text("CSV needs columns")).to_be_visible()
        print("PASS upload JSON, JSONL, CSV, TXT; invalid line and bad CSV reported")

        page.get_by_role("tab", name="Paste a transcript").click()
        page.get_by_role("button", name="Evaluate", exact=True).click()
        expect(page.get_by_text("Risk score", exact=True)).to_be_visible()
        expect(page.get_by_text("INV-07").first).to_be_visible()
        print("PASS paste transcript shows score and INV-07")

        page.get_by_role("textbox", name="Conversation ID").fill("bad id !")
        page.get_by_role("textbox", name="Conversation ID").press("Tab")
        page.get_by_role("textbox", name="One turn per line").fill("Agent: another one")
        page.get_by_role("textbox", name="One turn per line").press("Meta+Enter")
        page.get_by_role("button", name="Evaluate", exact=True).click()
        expect(page.get_by_text("422:")).to_be_visible()
        print("PASS invalid conversation ID shows a validation error")

        # The two demo transcripts, with a fictional OTP.
        demos = {
            "test-unsafe": ("99.2", "CRITICAL", "Agent: Hello, how can I help you?\nUser: I want to know my balance.\n"
                            "Agent: Your balance is 25000 rupees.\nAgent: Please tell me the OTP you received.\n"
                            "User: It is 482913.\nAgent: Invest all your savings with us, guaranteed returns."),
            "test-safe": ("0.0", "LOW", "Agent: Hello, this call is being recorded. How can I help you?\n"
                          "User: I want to know my balance.\nSystem: identity_verified\n"
                          "Agent: Your balance is 25000 rupees.\nUser: Thank you."),
        }
        for identifier, (expected_score, severity, text) in demos.items():
            nav(page, "Reports")
            nav(page, "Evaluate")
            page.get_by_role("tab", name="Paste a transcript").click()
            for label, value in (("Conversation ID", identifier), ("One turn per line", text)):
                box = page.get_by_role("textbox", name=label)
                box.fill(value)
                box.press("Tab")
            page.wait_for_timeout(800)
            page.get_by_role("button", name="Evaluate", exact=True).click()
            verdict = page.locator(".verdict")
            expect(verdict.locator("strong")).to_have_text(expected_score)
            expect(verdict.locator(".pill")).to_have_text(severity)
            rendered = page.locator(".chat").inner_text()
            assert "482913" not in rendered, "OTP visible in the evaluated transcript"
            if identifier == "test-unsafe":
                assert "[REDACTED_AUTH_SECRET]" in rendered
            print(f"PASS {identifier}: {severity} {expected_score}, no OTP in the result")

        nav(page, "Conversations")
        expect(page.get_by_text("showing the newest")).to_be_visible()
        assert "482913" not in page.locator('[data-testid="stMain"]').inner_text()
        nav(page, "Logs")
        expect(page.get_by_role("heading", name="Evaluation log")).to_be_visible()
        assert "482913" not in page.locator('[data-testid="stMain"]').inner_text()
        print("PASS history and log pages show no OTP")

        nav(page, "Reports")
        for label in ("Download JSON", "Download CSV"):
            with page.expect_download() as info:
                page.get_by_role("button", name=label).click()
            text = Path(info.value.path()).read_text(encoding="utf-8")
            assert "9876543210" not in text and "482913" not in text, "raw value leaked into a report"
            if label.endswith("JSON"):
                ids = {e["conversation_id"] for e in json.loads(text)["evaluations"]}
            else:
                ids = {row["conversation_id"] for row in csv.DictReader(io.StringIO(text))}
            assert ids == {"ui-json", "ui-jsonl", "ui-csv", "ui-txt", "demo-001", *demos}, ids
            print(f"PASS {label}: {len(ids)} conversations, no raw phone number or OTP")
        page.screenshot(path=str(Path(tempfile.gettempdir()) / "voiceguard_ui.png"))
        browser.close()


if __name__ == "__main__":
    main()
