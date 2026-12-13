from __future__ import annotations

import json
import re
from typing import Any

from app.llm import DesignLLMClient
from app.models import EntitySpec, RelationshipSpec
from app.prompts.templates import MAP_RELATIONSHIPS_PROMPT


def map_relationships_node(state: dict[str, Any]) -> dict[str, Any]:
    """Map OOP relationships and cardinalities between extracted entities."""
    entities: list[EntitySpec] = state.get("entities", [])
    existing_rels: list[RelationshipSpec] = state.get("relationships", [])
    requirement = state.get("requirement", "")
    known = {e.name for e in entities}

    if existing_rels:
        # Filter to valid endpoints only
        valid_rels = [r for r in existing_rels if r.source in known and r.target in known and r.source != r.target]
        return {"relationships": valid_rels}

    llm = DesignLLMClient()
    if llm.is_live_llm and entities:
        ent_summary = json.dumps(
            [
                {
                    "name": e.name,
                    "kind": e.kind,
                    "fields": [f"{f.name}: {f.type_hint}" for f in e.fields],
                    "methods": [m.name for m in e.methods],
                }
                for e in entities
            ],
            indent=2,
        )
        payload = llm.generate_json(
            MAP_RELATIONSHIPS_PROMPT,
            f"Requirement: {requirement}\n\nEntities:\n{ent_summary}",
        )
        if payload and isinstance(payload.get("relationships"), list):
            rels: list[RelationshipSpec] = []
            valid_types = {
                "inheritance",
                "realization",
                "composition",
                "aggregation",
                "association",
                "dependency",
            }
            for raw in payload["relationships"]:
                src = raw.get("source", "")
                tgt = raw.get("target", "")
                rtype = raw.get("rel_type", "association")
                if src in known and tgt in known and src != tgt and rtype in valid_types:
                    rels.append(
                        RelationshipSpec(
                            source=src,
                            target=tgt,
                            rel_type=rtype,
                            label=raw.get("label", ""),
                            source_cardinality=raw.get("source_cardinality", ""),
                            target_cardinality=raw.get("target_cardinality", ""),
                        )
                    )
            if rels:
                return {"relationships": rels}

    # Deterministic relationship inference from entity fields & method signatures
    rels: list[RelationshipSpec] = []
    seen: set[tuple[str, str, str]] = set()
    interface_names = {e.name for e in entities if e.kind in ("interface", "abstract")}

    def add(src: str, tgt: str, rtype: str, label: str = "", sc: str = "", tc: str = "") -> None:
        if src == tgt or src not in known or tgt not in known:
            return
        if (src, tgt, rtype) in seen:
            return
        seen.add((src, tgt, rtype))
        rels.append(
            RelationshipSpec(
                source=src,
                target=tgt,
                rel_type=rtype,  # type: ignore[arg-type]
                label=label,
                source_cardinality=sc,
                target_cardinality=tc,
            )
        )

    for ent in entities:
        for fld in ent.fields:
            is_coll = any(c in fld.type_hint.lower() for c in ("list", "set", "dict", "map"))
            for k in known:
                if re.search(rf"\b{re.escape(k)}\b", fld.type_hint):
                    add(
                        ent.name,
                        k,
                        "aggregation",
                        label=fld.name,
                        sc="1",
                        tc="0..*" if is_coll else "1",
                    )
        for meth in ent.methods:
            sig = " ".join(meth.params) + " " + meth.return_type
            for k in known:
                if re.search(rf"\b{re.escape(k)}\b", sig):
                    add(ent.name, k, "dependency", label=meth.name)

    # Connect concrete classes sharing prefix/suffix with interfaces if any
    for ent in entities:
        if ent.kind == "class":
            for iface in interface_names:
                stem = iface.replace("Interface", "").replace("Abstract", "")
                if stem and stem in ent.name and ent.name != iface:
                    add(ent.name, iface, "realization")

    return {"relationships": rels}
