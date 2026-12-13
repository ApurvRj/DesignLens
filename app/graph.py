from __future__ import annotations

from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from app.config import settings
from app.models import (
    DesignPatternMatch,
    EntitySpec,
    RelationshipSpec,
    SolidFinding,
)
from app.nodes.extract import extract_entities_node
from app.nodes.generate import generate_mermaid_node
from app.nodes.iterate import iterate_design_node
from app.nodes.map_relationships import map_relationships_node
from app.nodes.patterns import select_patterns_node
from app.nodes.repair import repair_mermaid_node
from app.nodes.review import review_design_node
from app.nodes.validate import validate_mermaid_node
from app.parsers import parse_source_code


class DesignGraphState(TypedDict, total=False):
    mode: Literal["generate", "analyze"]
    title: str
    requirement: str
    code: str
    language: str
    instruction: str
    mermaid_override: str
    apply_solid_fixes: bool
    include_sequence: bool
    entities: list[EntitySpec]
    relationships: list[RelationshipSpec]
    code_smells: list[dict]
    patterns: list[DesignPatternMatch]
    mermaid: str
    sequence_mermaid: str
    diagram_valid: bool
    validation_errors: list[str]
    repairs_needed: int
    solid_findings: list[SolidFinding]
    confidence: float
    needs_human_review: bool
    review_reasons: list[str]
    summary: str


def _route_after_validation(state: DesignGraphState) -> Literal["repair", "review"]:
    if state.get("diagram_valid", False):
        return "review"
    repairs = int(state.get("repairs_needed", 0))
    if repairs < settings.max_repair_attempts:
        return "repair"
    return "review"


def _ast_parse_node(state: DesignGraphState) -> dict[str, Any]:
    code = state.get("code", "")
    lang = state.get("language", "auto")
    signals = parse_source_code(code, language=lang)
    first_class = signals.entities[0].name if signals.entities else "Code"
    return {
        "language": signals.language,
        "title": f"{first_class} ({signals.language.title()} Analysis)",
        "entities": signals.entities,
        "relationships": signals.relationships,
        "code_smells": signals.code_smells,
        "review_reasons": [],
    }


def build_generate_graph():
    graph = StateGraph(DesignGraphState)
    graph.add_node("extract", extract_entities_node)
    graph.add_node("map_relationships", map_relationships_node)
    graph.add_node("select_patterns", select_patterns_node)
    graph.add_node("generate_mermaid", generate_mermaid_node)
    graph.add_node("validate", validate_mermaid_node)
    graph.add_node("repair", repair_mermaid_node)
    graph.add_node("review", review_design_node)

    graph.add_edge(START, "extract")
    graph.add_edge("extract", "map_relationships")
    graph.add_edge("map_relationships", "select_patterns")
    graph.add_edge("select_patterns", "generate_mermaid")
    graph.add_edge("generate_mermaid", "validate")
    graph.add_conditional_edges(
        "validate",
        _route_after_validation,
        {"repair": "repair", "review": "review"},
    )
    graph.add_edge("repair", "validate")
    graph.add_edge("review", END)
    return graph.compile()


def build_analyze_graph():
    graph = StateGraph(DesignGraphState)
    graph.add_node("ast_parse", _ast_parse_node)
    graph.add_node("select_patterns", select_patterns_node)
    graph.add_node("generate_mermaid", generate_mermaid_node)
    graph.add_node("validate", validate_mermaid_node)
    graph.add_node("repair", repair_mermaid_node)
    graph.add_node("review", review_design_node)

    graph.add_edge(START, "ast_parse")
    graph.add_edge("ast_parse", "select_patterns")
    graph.add_edge("select_patterns", "generate_mermaid")
    graph.add_edge("generate_mermaid", "validate")
    graph.add_conditional_edges(
        "validate",
        _route_after_validation,
        {"repair": "repair", "review": "review"},
    )
    graph.add_edge("repair", "validate")
    graph.add_edge("review", END)
    return graph.compile()


def build_iterate_graph():
    graph = StateGraph(DesignGraphState)
    graph.add_node("iterate", iterate_design_node)
    graph.add_node("select_patterns", select_patterns_node)
    graph.add_node("generate_mermaid", generate_mermaid_node)
    graph.add_node("validate", validate_mermaid_node)
    graph.add_node("repair", repair_mermaid_node)
    graph.add_node("review", review_design_node)

    graph.add_edge(START, "iterate")
    graph.add_edge("iterate", "select_patterns")
    graph.add_edge("select_patterns", "generate_mermaid")
    graph.add_edge("generate_mermaid", "validate")
    graph.add_conditional_edges(
        "validate",
        _route_after_validation,
        {"repair": "repair", "review": "review"},
    )
    graph.add_edge("repair", "validate")
    graph.add_edge("review", END)
    return graph.compile()


generate_graph = build_generate_graph()
analyze_graph = build_analyze_graph()
iterate_graph = build_iterate_graph()


def run_generate(requirement: str, include_sequence: bool = True) -> DesignGraphState:
    return generate_graph.invoke(
        {
            "mode": "generate",
            "requirement": requirement,
            "include_sequence": include_sequence,
            "repairs_needed": 0,
        }
    )


def run_analyze(
    code: str,
    language: str = "auto",
    include_sequence: bool = False,
) -> DesignGraphState:
    return analyze_graph.invoke(
        {
            "mode": "analyze",
            "code": code,
            "language": language,
            "include_sequence": include_sequence,
            "repairs_needed": 0,
        }
    )


def run_iterate(
    current_state: dict[str, Any],
    instruction: str,
    mermaid_override: str | None = None,
    apply_solid_fixes: bool = False,
    include_sequence: bool = True,
) -> DesignGraphState:
    return iterate_graph.invoke(
        {
            "mode": current_state.get("mode", "generate"),
            "title": current_state.get("title", "Low-Level Design"),
            "requirement": current_state.get("requirement", ""),
            "entities": current_state.get("entities", []),
            "relationships": current_state.get("relationships", []),
            "solid_findings": current_state.get("solid_findings", []),
            "instruction": instruction,
            "mermaid_override": mermaid_override or "",
            "apply_solid_fixes": apply_solid_fixes,
            "include_sequence": include_sequence,
            "repairs_needed": 0,
        }
    )
