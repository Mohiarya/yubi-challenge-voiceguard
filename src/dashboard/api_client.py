"""Tiny HTTP client; the dashboard never touches the database directly."""

from __future__ import annotations

import os

import requests

BASE_URL = os.environ.get("VOICEGUARD_API_URL", "http://127.0.0.1:8000").rstrip("/")
API_KEY = os.environ.get("VOICEGUARD_API_KEY")


class ApiError(RuntimeError):
    pass


def _call(method: str, path: str, **kwargs) -> requests.Response:
    headers = {"X-API-Key": API_KEY} if API_KEY else {}
    try:
        response = requests.request(method, BASE_URL + path, headers=headers, timeout=120, **kwargs)
    except requests.RequestException as exc:
        raise ApiError(f"Cannot reach the API at {BASE_URL}. Is it running?") from exc
    if response.status_code >= 400:
        try:
            body = response.json()
        except ValueError:
            body = {}
        details = "; ".join(f"{d['field']}: {d['message']}" for d in body.get("details", []))
        raise ApiError(f"{response.status_code}: {details or body.get('message') or body.get('error') or 'request failed'}")
    return response


def get(path: str, **params):
    return _call("GET", path, params={k: v for k, v in params.items() if v is not None}).json()


def post(path: str, **kwargs):
    return _call("POST", path, **kwargs).json()


def download(path: str, **params) -> bytes:
    return _call("GET", path, params={k: v for k, v in params.items() if v is not None}).content
