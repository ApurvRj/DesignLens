from fastapi.testclient import TestClient

from app.api import app

client = TestClient(app)


def test_health_and_samples_endpoints():
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["patterns_indexed"] >= 10

    samples = client.get("/api/samples")
    assert samples.status_code == 200
    data = samples.json()
    assert len(data["requirements"]) >= 5
    assert len(data["code_samples"]) >= 3


def test_full_generate_iterate_finalize_export_lifecycle():
    # 1. Generate
    gen_res = client.post(
        "/api/generate",
        json={"requirement": "Design an elevator control system with multiple elevators and scheduling strategies."},
    )
    assert gen_res.status_code == 200
    gen_data = gen_res.json()
    sid = gen_data["session_id"]
    assert gen_data["version"] == 1
    assert gen_data["status"] == "draft"
    assert gen_data["diagram_valid"] is True

    # 2. Iterate (add entity + Observer pattern)
    iter_res = client.post(
        "/api/iterate",
        json={
            "session_id": sid,
            "instruction": "Add class EmergencyBrake and use Observer pattern",
        },
    )
    assert iter_res.status_code == 200
    iter_data = iter_res.json()
    assert iter_data["version"] == 2
    assert len(iter_data["versions"]) == 2
    assert any(e["name"] == "EmergencyBrake" for e in iter_data["entities"])

    # 3. Inspect historical v1
    v1_res = client.get(f"/api/sessions/{sid}?version=1")
    assert v1_res.status_code == 200
    assert v1_res.json()["version"] == 1

    # 4. Finalize
    fin_res = client.post("/api/finalize", json={"session_id": sid, "finalized": True})
    assert fin_res.status_code == 200
    assert fin_res.json()["status"] == "finalized"

    # 5. Export in md, mmd, json
    for fmt in ("md", "mmd", "json"):
        exp = client.get(f"/api/export/{sid}?format={fmt}")
        assert exp.status_code == 200
        assert "attachment;" in exp.headers.get("content-disposition", "")


def test_validate_endpoint_and_analyze_error_handling():
    bad_val = client.post("/api/validate", json={"mermaid": "not a diagram"})
    assert bad_val.status_code == 200
    assert bad_val.json()["valid"] is False

    bad_code = client.post("/api/analyze", json={"code": "class Foo(:", "language": "python"})
    assert bad_code.status_code == 422


def test_web_ui_static_assets_served():
    from api.index import app as vercel_app

    assert vercel_app is app
    for path in ("/", "/info", "/info.html", "/favicon.svg", "/favicon.ico", "/styles.css", "/app.js", "/vendor/mermaid.min.js"):
        res = client.get(path)
        assert res.status_code == 200

    with client.stream("GET", "/vendor/mermaid.min.js", headers={"Accept-Encoding": "gzip"}) as gzip_res:
        assert gzip_res.status_code == 200
        assert gzip_res.headers.get("content-encoding") == "gzip"
        raw_bytes = b"".join(gzip_res.iter_raw())
        assert len(raw_bytes) < 4_500_000


def test_create_from_text_and_iterate_rename_connect():
    mmd = """classDiagram
    class Cart {
        -List~Item~ items
    }
    class Item {
        -str name
    }
    Cart "1" *-- "0..*" Item : holds"""
    res = client.post("/api/from-text", json={"mermaid": mmd, "title": "Cart LLD"})
    assert res.status_code == 200
    data = res.json()
    sid = data["session_id"]
    assert data["diagram_valid"] is True
    assert {e["name"] for e in data["entities"]} == {"Cart", "Item"}

    iter_res = client.post(
        "/api/iterate",
        json={
            "session_id": sid,
            "instruction": "Rename Cart to ShoppingCart, add class CheckoutService, and connect CheckoutService to ShoppingCart",
        },
    )
    assert iter_res.status_code == 200
    iter_data = iter_res.json()
    names = {e["name"] for e in iter_data["entities"]}
    assert "ShoppingCart" in names
    assert "CheckoutService" in names
    assert "Cart" not in names
    assert any(
        r["source"] == "CheckoutService" and r["target"] == "ShoppingCart"
        for r in iter_data["relationships"]
    )


def test_vercel_entrypoint_handles_post_and_export():
    from api.index import app as vercel_app

    vercel_client = TestClient(vercel_app)
    gen = vercel_client.post(
        "/api/generate",
        json={"requirement": "Design a parking lot with floors and spots."},
    )
    assert gen.status_code == 200
    sid = gen.json()["session_id"]

    exp = vercel_client.get(f"/api/export/{sid}?format=mmd")
    assert exp.status_code == 200
    assert "classDiagram" in exp.text


def test_stateless_serverless_iterate_fallback_snapshot():
    gen = client.post(
        "/api/generate",
        json={"requirement": "Design a vending machine with inventory shelves."},
    )
    assert gen.status_code == 200
    snap = gen.json()

    # Simulate hitting a fresh worker that does not have session_id in RAM
    iter_res = client.post(
        "/api/iterate",
        json={
            "session_id": "freshworker12345",
            "instruction": "Add class MaintenancePanel",
            "fallback_snapshot": {
                "title": snap["title"],
                "mode": snap["mode"],
                "requirement_or_source": snap["requirement_or_source"],
                "version": snap["version"],
                "entities": snap["entities"],
                "relationships": snap["relationships"],
                "patterns": snap["patterns"],
                "solid_findings": snap["solid_findings"],
                "mermaid": snap["mermaid"],
                "sequence_mermaid": snap["sequence_mermaid"],
                "confidence": snap["confidence"],
                "needs_human_review": snap["needs_human_review"],
                "diagram_valid": snap["diagram_valid"],
                "summary": snap["summary"],
            },
        },
    )
    assert iter_res.status_code == 200
    assert any(e["name"] == "MaintenancePanel" for e in iter_res.json()["entities"])


