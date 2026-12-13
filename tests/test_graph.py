from pathlib import Path

from app.graph import run_analyze, run_generate, run_iterate
from app.nodes.repair import repair_mermaid_node
from app.nodes.validate import validate_mermaid_node

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "data" / "samples"


def test_generate_parking_lot_pipeline():
    state = run_generate(
        "Design a multi-floor parking lot system supporting motorcycles, cars, and trucks with pricing strategies."
    )
    assert state["diagram_valid"] is True
    assert state["repairs_needed"] == 0
    assert state["confidence"] >= 0.72
    assert state["needs_human_review"] is False
    names = {e.name for e in state["entities"]}
    assert {"ParkingLot", "ParkingFloor", "ParkingSpot", "PricingStrategy"} <= names
    assert any(p.name == "Strategy" for p in state["patterns"])
    assert "sequenceDiagram" in state["sequence_mermaid"]


def test_ambiguous_requirement_triggers_human_review():
    state = run_generate("Build app")
    assert state["needs_human_review"] is True
    assert state["confidence"] < 0.72


def test_iterate_adds_entity_and_applies_solid_fixes():
    py_code = (SAMPLES_DIR / "parking_lot_violation.py").read_text(encoding="utf-8")
    analyzed = run_analyze(py_code, language="python")
    assert len(analyzed["solid_findings"]) >= 3

    iterated = run_iterate(
        current_state=analyzed,
        instruction="Apply SOLID fixes and add class EVCharger",
        apply_solid_fixes=True,
    )
    assert iterated["diagram_valid"] is True
    names = {e.name for e in iterated["entities"]}
    assert "EVCharger" in names
    assert "ParkingLotManagerRepository" in names
    assert "NotificationService" in names


def test_validate_and_repair_nodes_roundtrip():
    broken_state = {"mermaid": "class Broken {\n-List<Item> items", "repairs_needed": 0}
    v1 = validate_mermaid_node(broken_state)
    assert v1["diagram_valid"] is False
    broken_state.update(v1)
    repaired = repair_mermaid_node(broken_state)
    v2 = validate_mermaid_node(repaired)
    assert v2["diagram_valid"] is True
