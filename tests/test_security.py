import pytest
from fastapi.testclient import TestClient

from app.api import app
from app.config import settings
from app.security import rate_limiter, safe_export_filename

client = TestClient(app)


@pytest.fixture(autouse=True)
def reset_limiter():
    rate_limiter.reset()
    yield
    rate_limiter.reset()


def test_security_headers_present_on_api_and_html():
    api_res = client.get("/api/health")
    assert api_res.status_code == 200
    assert api_res.headers.get("x-content-type-options") == "nosniff"
    assert api_res.headers.get("x-frame-options") == "DENY"
    assert api_res.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert "object-src 'none'" in api_res.headers.get("content-security-policy", "")
    assert api_res.headers.get("cache-control") == "no-store"

    page_res = client.get("/")
    assert page_res.status_code == 200
    assert page_res.headers.get("x-frame-options") == "DENY"


def test_cors_blocks_untrusted_origin():
    res = client.options(
        "/api/health",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert res.headers.get("access-control-allow-origin") != "https://evil.example.com"
    assert res.headers.get("access-control-allow-origin") != "*"


def test_rate_limiter_enforces_429_and_headers(monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_llm_per_minute", 2)
    monkeypatch.setattr(settings, "rate_limit_enabled", True)

    payload = {"mermaid": "classDiagram\n    class Order {\n        -str id\n    }"}
    r1 = client.post("/api/from-text", json=payload)
    assert r1.status_code == 200
    assert r1.headers.get("x-ratelimit-limit") == "2"
    assert r1.headers.get("x-ratelimit-remaining") == "1"

    r2 = client.post("/api/from-text", json=payload)
    assert r2.status_code == 200
    assert r2.headers.get("x-ratelimit-remaining") == "0"

    r3 = client.post("/api/from-text", json=payload)
    assert r3.status_code == 429
    assert "retry-after" in r3.headers
    assert "Rate limit exceeded" in r3.json()["detail"]


def test_mermaid_xss_and_directive_injection_rejected():
    xss_payloads = [
        "classDiagram\n    class A {\n        +<script>alert(1)</script> x\n    }",
        "classDiagram\n    click A \"javascript:alert(1)\"",
        "classDiagram\n    class A\n    %%{init: {'theme': 'base'}}%%",
        "classDiagram\n    class A {\n        +img onload=alert(1)\n    }",
    ]
    for mmd in xss_payloads:
        val = client.post("/api/validate", json={"mermaid": mmd})
        assert val.status_code == 200
        assert val.json()["valid"] is False

        create = client.post("/api/from-text", json={"mermaid": mmd})
        assert create.status_code == 422


def test_request_body_size_limit_returns_413(monkeypatch):
    monkeypatch.setattr(settings, "max_request_bytes", 128)
    big = {"requirement": "x" * 500}
    res = client.post("/api/generate", json=big)
    assert res.status_code == 413


def test_session_id_validation_and_entropy():
    bad = client.get("/api/sessions/..%2Fetc%2Fpasswd")
    assert bad.status_code in (404, 422)

    bad_short = client.get("/api/sessions/abc")
    assert bad_short.status_code == 422

    ok = client.post(
        "/api/from-text",
        json={"mermaid": "classDiagram\n    class Token {\n        -str id\n    }"},
    )
    assert ok.status_code == 200
    sid = ok.json()["session_id"]
    assert len(sid) >= 16


def test_export_filename_sanitization_prevents_header_injection():
    fname = safe_export_filename('Evil\r\nSet-Cookie: a=b /../../etc/passwd', 3, "md")
    assert "\r" not in fname and "\n" not in fname and "/" not in fname
    assert fname.endswith("-v3.md")


def test_oversized_ast_code_rejected_cleanly():
    res = client.post("/api/analyze", json={"code": "class A:\n    pass\n" * 4000, "language": "python"})
    assert res.status_code == 422
