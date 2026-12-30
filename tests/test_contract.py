from __future__ import annotations

import asyncio

import pytest
from devpilot_contract import (
    CONTRACT_VERSION,
    Mode,
    RunResponse,
    Status,
    Tool,
    validate_artifacts,
)
from fastapi.testclient import TestClient

from app.api import app
from app.config import settings
from app.security import rate_limiter

client = TestClient(app)


@pytest.fixture(autouse=True)
def reset_state():
    rate_limiter.reset()
    yield
    rate_limiter.reset()


def test_contract_health_endpoint():
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {
        "status": "ok",
        "tool": "designlens",
        "contract_version": CONTRACT_VERSION,
    }


def test_contract_run_valid_prompt_mermaid_and_code_echoes_run_id(monkeypatch):
    # Force offline mode (no network in test sandbox) so meta.mode is deterministically offline
    monkeypatch.setattr(settings, "gemini_api_key", "")

    cases = [
        {"mode": "prompt", "text": "Design a multi-floor parking lot system with hourly pricing."},
        {
            "mode": "mermaid",
            "text": "classDiagram\n    class Order {\n        -str id\n    }\n    class Item {\n        -float price\n    }\n    Order *-- Item : contains",
        },
        {
            "mode": "code",
            "language": "python",
            "text": "class User:\n    def __init__(self, name: str):\n        self.name = name\n",
        },
    ]

    for idx, inp in enumerate(cases):
        run_id = f"test-run-id-{idx}"
        res = client.post(
            "/run",
            json={
                "run_id": run_id,
                "parent_run_id": "parent-orch-001",
                "input": inp,
                "options": {"include_sequence": False},
            },
        )
        assert res.status_code == 200
        parsed = RunResponse.model_validate(res.json())
        assert parsed.run_id == run_id
        assert parsed.tool == Tool.DESIGNLENS
        assert parsed.status in (Status.SUCCESS, Status.NEEDS_REVIEW)
        assert 0.0 <= parsed.confidence <= 1.0
        assert parsed.meta.mode == Mode.OFFLINE
        assert parsed.meta.model is None
        assert parsed.meta.latency_ms is not None and parsed.meta.latency_ms >= 0
        validate_artifacts(Tool.DESIGNLENS, parsed.artifacts)
        assert "classDiagram" in parsed.artifacts["mermaid"]


def test_contract_run_invalid_inputs_return_failed_not_crash():
    bad_payloads = [
        {"run_id": "bad-1", "input": {"mode": "prompt", "text": "Design X", "extra_key": 1}},
        {"run_id": "bad-2", "input": {"mode": "code", "language": "python", "text": "class Broken(:"}},
        {"run_id": "bad-3", "input": {"mode": "mermaid", "text": "classDiagram\n    class A {\n        +<script>alert(1)</script> x\n    }"}},
        {"run_id": "bad-4", "input": {"mode": "mermaid", "text": "not valid mermaid at all"}},
    ]
    for payload in bad_payloads:
        res = client.post("/run", json=payload)
        assert res.status_code == 200
        parsed = RunResponse.model_validate(res.json())
        assert parsed.run_id == payload["run_id"]
        assert parsed.status == Status.FAILED
        assert parsed.error is None


def test_contract_run_needs_review_path(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "")
    res = client.post(
        "/run",
        json={
            "run_id": "review-run-123",
            "input": {"mode": "prompt", "text": "Build app"},
        },
    )
    assert res.status_code == 200
    parsed = RunResponse.model_validate(res.json())
    assert parsed.run_id == "review-run-123"
    assert parsed.status == Status.NEEDS_REVIEW
    assert parsed.needs_human_review is True
    assert len(parsed.review_reasons) >= 1
    assert parsed.confidence < settings.confidence_threshold


def test_contract_run_timeout_and_internal_error_paths(monkeypatch):
    async def raise_timeout(coro, *args, **kwargs):
        coro.close()
        raise asyncio.TimeoutError("simulated timeout")

    monkeypatch.setattr("app.api.asyncio.wait_for", raise_timeout)
    res_to = client.post(
        "/run",
        json={"run_id": "err-timeout-1", "input": {"mode": "prompt", "text": "Design a parking lot"}},
    )
    assert res_to.status_code == 200
    parsed_to = RunResponse.model_validate(res_to.json())
    assert parsed_to.run_id == "err-timeout-1"
    assert parsed_to.status == Status.ERROR
    assert parsed_to.error is not None
    assert parsed_to.error.code == "upstream_timeout"
    assert parsed_to.error.retryable is True

    async def raise_boom(coro, *args, **kwargs):
        coro.close()
        raise RuntimeError("secret-token-should-never-leak")

    monkeypatch.setattr("app.api.asyncio.wait_for", raise_boom)
    res_err = client.post(
        "/run",
        json={"run_id": "err-boom-1", "input": {"mode": "prompt", "text": "Design a parking lot"}},
    )
    assert res_err.status_code == 200
    parsed_err = RunResponse.model_validate(res_err.json())
    assert parsed_err.run_id == "err-boom-1"
    assert parsed_err.status == Status.ERROR
    assert parsed_err.error is not None
    assert parsed_err.error.code == "internal_error"
    assert parsed_err.error.retryable is False
    assert "secret-token-should-never-leak" not in parsed_err.error.message


def test_contract_run_bearer_auth_enforced_when_configured(monkeypatch):
    monkeypatch.setattr(settings, "devpilot_api_key", "super-secret-devpilot-key")
    monkeypatch.setattr(settings, "gemini_api_key", "")

    unauth = client.post(
        "/run",
        json={"run_id": "auth-1", "input": {"mode": "prompt", "text": "Design a parking lot"}},
    )
    assert unauth.status_code == 401

    wrong = client.post(
        "/run",
        headers={"Authorization": "Bearer wrong-key"},
        json={"run_id": "auth-2", "input": {"mode": "prompt", "text": "Design a parking lot"}},
    )
    assert wrong.status_code == 401

    ok = client.post(
        "/run",
        headers={"Authorization": "Bearer super-secret-devpilot-key"},
        json={"run_id": "auth-3", "input": {"mode": "prompt", "text": "Design a parking lot"}},
    )
    assert ok.status_code == 200
    assert ok.json()["run_id"] == "auth-3"


def test_contract_run_reports_live_mode_only_when_llm_succeeds(monkeypatch):
    from app.llm import _llm_used_var

    def fake_live_execute(typed_input, options):
        _llm_used_var.set(True)
        return (
            {
                "title": "Simulated Live",
                "entities": [],
                "relationships": [],
                "patterns": [],
                "solid_findings": [],
                "mermaid": "classDiagram\n    class Order {\n        -str id\n    }",
                "sequence_mermaid": "",
                "diagram_valid": True,
                "repairs_needed": 0,
                "validation_errors": [],
                "confidence": 0.9,
                "needs_human_review": False,
                "review_reasons": [],
                "summary": "Live summary",
            },
            True,
        )

    monkeypatch.setattr(settings, "devpilot_api_key", "")
    monkeypatch.setattr(settings, "gemini_model", "gemini-3.5-flash-lite")
    monkeypatch.setattr("app.api._execute_contract_sync", fake_live_execute)

    res = client.post(
        "/run",
        json={"run_id": "live-1", "input": {"mode": "prompt", "text": "Design an order system"}},
    )
    assert res.status_code == 200
    parsed = RunResponse.model_validate(res.json())
    assert parsed.meta.mode == Mode.LIVE
    assert parsed.meta.model == "gemini-3.5-flash-lite"
