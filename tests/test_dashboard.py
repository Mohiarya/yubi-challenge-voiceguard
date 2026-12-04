"""Smoke test: every dashboard page renders and shows a clear error when the API is down."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "src" / "dashboard" / "app.py"


@pytest.mark.parametrize("page", ["Overview", "Conversations", "Reports", "Logs"])
def test_page_survives_api_outage(page, monkeypatch):
    monkeypatch.syspath_prepend(str(APP.parent))
    import api_client

    monkeypatch.setattr(api_client, "BASE_URL", "http://127.0.0.1:1")
    app = AppTest.from_file(str(APP), default_timeout=30).run()
    app.sidebar.radio[0].set_value(page).run()
    assert not app.exception
    assert "Cannot reach the API" in app.error[0].value
