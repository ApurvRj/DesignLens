from pathlib import Path

import pytest

from app.parsers import detect_language, parse_source_code

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "data" / "samples"


def test_python_ast_parser_extracts_classes_and_violations():
    code = (SAMPLES_DIR / "parking_lot_violation.py").read_text(encoding="utf-8")
    assert detect_language(code) == "python"
    signals = parse_source_code(code, language="python")
    names = {e.name for e in signals.entities}
    assert {"Vehicle", "ParkingLotManager", "WorkerInterface"} <= names
    principles = {s["principle"] for s in signals.code_smells}
    assert "SRP" in principles
    assert "OCP" in principles
    assert "ISP" in principles


def test_java_ast_parser_extracts_classes_and_dip_violation():
    code = (SAMPLES_DIR / "order_service_violation.java").read_text(encoding="utf-8")
    assert detect_language(code) == "java"
    signals = parse_source_code(code, language="java")
    names = {e.name for e in signals.entities}
    assert {"Order", "OrderProcessor", "MySqlOrderRepository", "SmtpEmailSender"} <= names
    principles = {s["principle"] for s in signals.code_smells}
    assert "DIP" in principles
    assert "OCP" in principles


def test_python_parser_clean_elevator_relationships():
    code = (SAMPLES_DIR / "clean_elevator.py").read_text(encoding="utf-8")
    signals = parse_source_code(code, language="python")
    rel_tuples = {(r.source, r.target, r.rel_type) for r in signals.relationships}
    assert ("NearestElevatorStrategy", "SchedulingStrategy", "realization") in rel_tuples
    assert ("DisplayBoard", "ElevatorObserver", "realization") in rel_tuples


def test_invalid_python_raises_value_error():
    with pytest.raises(ValueError, match="Invalid Python syntax"):
        parse_source_code("class Broken(:\n    pass", language="python")
