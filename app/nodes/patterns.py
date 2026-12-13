from __future__ import annotations

from typing import Any

from app.models import DesignPatternMatch, EntitySpec, RelationshipSpec
from app.rag import get_knowledge_base


def _infer_participants(pattern_name: str, entities: list[EntitySpec]) -> list[str]:
    p_low = pattern_name.lower()
    participants: list[str] = []
    for e in entities:
        el = e.name.lower()
        if "strategy" in p_low and ("strategy" in el or "pricing" in el or "scheduling" in el or "split" in el or "payment" in el or "fine" in el):
            participants.append(e.name)
        elif "state" in p_low and ("state" in el or "elevator" in el or "vending" in el or "atm" in el):
            participants.append(e.name)
        elif "observer" in p_low and ("observer" in el or "notifier" in el or "display" in el):
            participants.append(e.name)
        elif "chain" in p_low and ("dispenser" in el or "handler" in el):
            participants.append(e.name)
        elif "facade" in p_low and ("service" in el or "lot" in el or "library" in el or "controller" in el):
            participants.append(e.name)
        elif "factory" in p_low and ("factory" in el or "gate" in el or "creator" in el):
            participants.append(e.name)
        elif "singleton" in p_low and ("lot" in el or "controller" in el or "catalog" in el or "manager" in el):
            participants.append(e.name)
        elif "decorator" in p_low and ("decorator" in el or "wrapper" in el):
            participants.append(e.name)
        elif "command" in p_low and ("command" in el or "transaction" in el or "history" in el):
            participants.append(e.name)
        elif "adapter" in p_low and ("adapter" in el or "gateway" in el):
            participants.append(e.name)
        elif "builder" in p_low and ("builder" in el):
            participants.append(e.name)
    return participants[:5]


def select_patterns_node(state: dict[str, Any]) -> dict[str, Any]:
    """Retrieve matching design patterns from the RAG knowledge base and justify each fit."""
    requirement = state.get("requirement", "")
    entities: list[EntitySpec] = state.get("entities", [])
    relationships: list[RelationshipSpec] = state.get("relationships", [])
    mode = state.get("mode", "generate")

    entity_terms = " ".join(
        f"{e.name} {e.kind} {e.description} "
        + " ".join(f.name for f in e.fields)
        + " "
        + " ".join(m.name for m in e.methods)
        for e in entities
    )
    query = f"{requirement} {entity_terms}".strip()

    kb = get_knowledge_base()
    retrieved = kb.retrieve(query, top_k=5)

    patterns: list[DesignPatternMatch] = []
    for doc, score in retrieved:
        participants = _infer_participants(doc.name, entities)
        # In analyze mode, prioritize patterns actually evidenced in code or strongly suggested by smells
        if mode == "analyze" and not participants and score < 0.25:
            continue
        if score < 0.14 and not participants:
            continue

        reason = doc.intent
        if participants:
            reason = f"{doc.intent} Applied around {', '.join(participants)}."
        elif mode == "analyze":
            reason = f"Recommended candidate: {doc.intent}"

        patterns.append(
            DesignPatternMatch(
                name=doc.name,
                category=doc.category,
                score=round(float(score), 3),
                reason=reason,
                participants=participants,
            )
        )

    # Ensure at least top 1 pattern in generate mode if entities exist
    if not patterns and retrieved and entities:
        doc, score = retrieved[0]
        patterns.append(
            DesignPatternMatch(
                name=doc.name,
                category=doc.category,
                score=round(float(score), 3),
                reason=doc.intent,
                participants=[entities[0].name],
            )
        )

    return {"patterns": patterns[:4]}
