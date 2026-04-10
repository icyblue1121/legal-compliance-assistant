from __future__ import annotations

from app.services.alert import build_admin_record_url


def test_build_admin_record_url_custom_base():
    assert build_admin_record_url("https://app.example.com/", "abc-123") == (
        "https://app.example.com/admin/records/abc-123"
    )


def test_build_admin_record_url_strips_trailing_slash():
    assert build_admin_record_url("https://x.com", "id") == "https://x.com/admin/records/id"


def test_build_admin_record_url_fallback_when_empty():
    u = build_admin_record_url(None, "q1")
    assert u == "http://127.0.0.1:5173/admin/records/q1"
    assert build_admin_record_url("", "q1") == u
    assert build_admin_record_url("   ", "q1") == u
