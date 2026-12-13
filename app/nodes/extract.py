from __future__ import annotations

from typing import Any

from app.llm import (
    DesignLLMClient,
    local_blueprint_for_requirement,
    local_extract_generic,
    sanitize_identifier,
)
from app.models import EntitySpec, FieldSpec, MethodSpec, RelationshipSpec
from app.prompts.templates import EXTRACT_SYSTEM_PROMPT


def extract_entities_node(state: dict[str, Any]) -> dict[str, Any]:
    """Extract entities, attributes, and behaviors constrained to the user requirement."""
    requirement = state.get("requirement", "").strip()
    llm = DesignLLMClient()

    ambiguities: list[str] = []
    if len(requirement.split()) < 4:
        ambiguities.append("Requirement is very brief; entity boundaries may need clarification.")

    # Try live Gemini extraction when configured
    if llm.is_live_llm:
        payload = llm.generate_json(
            EXTRACT_SYSTEM_PROMPT,
            f"Requirement:\n{requirement}",
        )
        if payload and isinstance(payload.get("entities"), list) and payload["entities"]:
            entities: list[EntitySpec] = []
            for raw in payload["entities"]:
                name = sanitize_identifier(raw.get("name", "Entity"))
                fields = [
                    FieldSpec(
                        name=f.get("name", "field"),
                        type_hint=str(f.get("type_hint", "Any")).replace("<", "~").replace(">", "~"),
                        visibility=f.get("visibility", "-")
                        if f.get("visibility") in ("+", "-", "#", "~")
                        else "-",
                    )
                    for f in raw.get("fields", [])
                ]
                methods = [
                    MethodSpec(
                        name=m.get("name", "execute"),
                        params=[
                            str(p).replace("<", "~").replace(">", "~")
                            for p in m.get("params", [])
                        ],
                        return_type=str(m.get("return_type", "void"))
                        .replace("<", "~")
                        .replace(">", "~"),
                        visibility=m.get("visibility", "+")
                        if m.get("visibility") in ("+", "-", "#", "~")
                        else "+",
                        is_abstract=bool(m.get("is_abstract", False)),
                    )
                    for m in raw.get("methods", [])
                ]
                kind = raw.get("kind", "class")
                if kind not in ("class", "interface", "abstract", "enum"):
                    kind = "class"
                entities.append(
                    EntitySpec(
                        name=name,
                        kind=kind,
                        stereotype=raw.get("stereotype", "")
                        or (kind if kind in ("interface", "abstract") else ("enumeration" if kind == "enum" else "")),
                        fields=fields,
                        methods=methods,
                        description=raw.get("description", ""),
                        source_origin="requirement",
                    )
                )
            llm_amb = [str(a) for a in payload.get("ambiguities", []) if a]
            return {
                "title": payload.get("title") or "Low-Level Design",
                "entities": entities,
                "relationships": [],
                "review_reasons": ambiguities + llm_amb,
            }

    # Local curated blueprint or generic extractor
    blueprint = local_blueprint_for_requirement(requirement)
    if blueprint is not None:
        title, entities, relationships = blueprint
        return {
            "title": title,
            "entities": entities,
            "relationships": relationships,
            "review_reasons": ambiguities,
        }

    title, entities, relationships = local_extract_generic(requirement)
    if len(requirement.split()) < 6:
        ambiguities.append("Generic requirement without explicit domain constraints; review extracted entities.")
    return {
        "title": title,
        "entities": entities,
        "relationships": relationships,
        "review_reasons": ambiguities,
    }
