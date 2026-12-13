from __future__ import annotations

import re
from typing import Any

from app.models import EntitySpec, RelationshipSpec


def _mermaid_safe_type(type_str: str) -> str:
    cleaned = type_str.strip() or "Any"
    # Mermaid classDiagram uses ~T~ for generics instead of <T>
    cleaned = cleaned.replace("<", "~").replace(">", "~")
    cleaned = cleaned.replace("[", "~").replace("]", "~")
    cleaned = re.sub(r"[{}|;`\"']", "", cleaned)
    return cleaned


def _mermaid_safe_ident(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", name.strip())
    return cleaned or "Item"


def render_class_diagram(
    entities: list[EntitySpec],
    relationships: list[RelationshipSpec],
) -> str:
    """Render entities and relationships into valid Mermaid classDiagram syntax."""
    lines: list[str] = ["classDiagram"]
    known_names = {_mermaid_safe_ident(e.name) for e in entities}

    for ent in entities:
        cname = _mermaid_safe_ident(ent.name)
        has_body = bool(ent.stereotype or ent.fields or ent.methods)
        if not has_body:
            lines.append(f"    class {cname}")
            continue

        lines.append(f"    class {cname} {{")
        if ent.kind == "interface":
            lines.append("        <<interface>>")
        elif ent.kind == "abstract":
            lines.append("        <<abstract>>")
        elif ent.kind == "enum":
            lines.append("        <<enumeration>>")
        elif ent.stereotype:
            lines.append(f"        <<{_mermaid_safe_ident(ent.stereotype)}>>")

        for fld in ent.fields:
            fname = _mermaid_safe_ident(fld.name)
            if ent.kind == "enum":
                lines.append(f"        {fname}")
            else:
                ftype = _mermaid_safe_type(fld.type_hint)
                lines.append(f"        {fld.visibility}{ftype} {fname}")

        for meth in ent.methods:
            mname = _mermaid_safe_ident(meth.name)
            safe_params: list[str] = []
            for p in meth.params:
                p_clean = _mermaid_safe_type(p).replace(":", "")
                safe_params.append(re.sub(r"\s+", " ", p_clean).strip())
            param_str = ", ".join(safe_params)
            ret = _mermaid_safe_type(meth.return_type)
            abs_suffix = "*" if meth.is_abstract else ""
            lines.append(f"        {meth.visibility}{mname}({param_str}){abs_suffix} {ret}")

        lines.append("    }")

    for rel in relationships:
        src = _mermaid_safe_ident(rel.source)
        tgt = _mermaid_safe_ident(rel.target)
        if src not in known_names or tgt not in known_names or src == tgt:
            continue

        sc = f' "{rel.source_cardinality}"' if rel.source_cardinality else ""
        tc = f' "{rel.target_cardinality}"' if rel.target_cardinality else ""
        lbl = re.sub(r"[:\n\r]", " ", rel.label).strip()
        label_suffix = f" : {lbl}" if lbl else ""

        if rel.rel_type == "inheritance":
            # Arrow points to parent (target)
            lines.append(f"    {tgt} <|-- {src}{label_suffix}")
        elif rel.rel_type == "realization":
            lines.append(f"    {tgt} <|.. {src}{label_suffix}")
        elif rel.rel_type == "composition":
            lines.append(f"    {src}{sc} *--{tc} {tgt}{label_suffix}")
        elif rel.rel_type == "aggregation":
            lines.append(f"    {src}{sc} o--{tc} {tgt}{label_suffix}")
        elif rel.rel_type == "dependency":
            lines.append(f"    {src}{sc} ..>{tc} {tgt}{label_suffix}")
        else:
            lines.append(f"    {src}{sc} -->{tc} {tgt}{label_suffix}")

    return "\n".join(lines)


def render_sequence_diagram(entities: list[EntitySpec], title: str = "Primary Flow") -> str:
    """Generate a concise companion sequenceDiagram from the top coordinator & collaborators."""
    if len(entities) < 2:
        return ""

    # Pick a likely entry-point / service / controller entity first
    coordinator = next(
        (
            e
            for e in entities
            if any(
                k in e.name.lower()
                for k in ("service", "controller", "lot", "machine", "atm", "library", "manager", "processor")
            )
        ),
        entities[0],
    )
    collaborators = [e for e in entities if e.name != coordinator.name and e.kind != "enum"][:4]
    if not collaborators:
        return ""

    lines = [
        "sequenceDiagram",
        f"    title {re.sub(r'[:#;]', '', title)} - Primary Flow",
        "    actor Client",
        f"    participant {_mermaid_safe_ident(coordinator.name)}",
    ]
    for col in collaborators:
        lines.append(f"    participant {_mermaid_safe_ident(col.name)}")

    entry_method = coordinator.methods[0].name if coordinator.methods else "execute"
    coord_id = _mermaid_safe_ident(coordinator.name)
    lines.append(f"    Client->>+{coord_id}: {entry_method}()")

    for col in collaborators:
        col_id = _mermaid_safe_ident(col.name)
        mname = col.methods[0].name if col.methods else "process"
        lines.append(f"    {coord_id}->>+{col_id}: {mname}()")
        lines.append(f"    {col_id}-->>-{coord_id}: result")

    lines.append(f"    {coord_id}-->>-Client: response")
    return "\n".join(lines)


def generate_mermaid_node(state: dict[str, Any]) -> dict[str, Any]:
    """Generate Mermaid classDiagram (and optional sequenceDiagram) from the LLD model."""
    # Allow direct user Mermaid edits to pass straight to validation
    if state.get("mermaid_override"):
        return {
            "mermaid": state["mermaid_override"].strip(),
            "sequence_mermaid": state.get("sequence_mermaid", ""),
            "repairs_needed": 0,
        }

    entities: list[EntitySpec] = state.get("entities", [])
    relationships: list[RelationshipSpec] = state.get("relationships", [])
    include_seq: bool = bool(state.get("include_sequence", True))
    title: str = state.get("title", "Low-Level Design")

    mermaid = render_class_diagram(entities, relationships)
    seq_mermaid = render_sequence_diagram(entities, title) if include_seq else ""
    return {
        "mermaid": mermaid,
        "sequence_mermaid": seq_mermaid,
        "repairs_needed": 0,
    }
