from app.nodes.repair import deterministic_repair_mermaid
from app.nodes.validate import validate_mermaid_class_diagram


def test_valid_class_diagram_passes():
    diagram = """classDiagram
    class ParkingLot {
        -List~ParkingFloor~ floors
        +parkVehicle(Vehicle v) Ticket
    }
    class ParkingFloor {
        -int floorNumber
    }
    ParkingLot "1" *-- "1..*" ParkingFloor : contains"""
    res = validate_mermaid_class_diagram(diagram)
    assert res.valid is True
    assert res.errors == []


def test_invalid_generics_and_fences_fail_and_repair():
    broken = """```mermaid
classDiagram
    class OrderProcessor {
        -List<Order> orders
        +process(Order o
    }"""
    res_before = validate_mermaid_class_diagram(broken)
    assert res_before.valid is False
    assert len(res_before.errors) >= 2

    repaired = deterministic_repair_mermaid(broken)
    res_after = validate_mermaid_class_diagram(repaired)
    assert res_after.valid is True
    assert "List~Order~" in repaired
