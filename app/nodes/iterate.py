from __future__ import annotations

import json
import re
from typing import Any

from app.llm import DesignLLMClient, sanitize_identifier
from app.models import (
    EntitySpec,
    FieldSpec,
    MethodSpec,
    RelationshipSpec,
    SolidFinding,
)
from app.prompts.templates import ITERATE_SYSTEM_PROMPT


def parse_mermaid_to_model(
    mermaid_text: str,
) -> tuple[list[EntitySpec], list[RelationshipSpec]]:
    """Parse edited Mermaid classDiagram text back into EntitySpec and RelationshipSpec."""
    entities: dict[str, EntitySpec] = {}
    relationships: list[RelationshipSpec] = []

    current_cls: str | None = None
    for raw_line in mermaid_text.splitlines():
        s = raw_line.strip()
        if not s or s.startswith("%%") or s == "classDiagram":
            continue

        if s == "}":
            current_cls = None
            continue

        if current_cls is not None:
            ent = entities[current_cls]
            if s.startswith("<<") and s.endswith(">>"):
                stereo = s[2:-2].strip().lower()
                ent.stereotype = stereo
                if stereo == "interface":
                    ent.kind = "interface"
                elif stereo == "abstract":
                    ent.kind = "abstract"
                elif stereo in ("enum", "enumeration"):
                    ent.kind = "enum"
            elif "(" in s and ")" in s:
                vis = s[0] if s[0] in ("+", "-", "#", "~") else "+"
                body = s[1:] if s[0] in ("+", "-", "#", "~") else s
                is_abs = "*" in body
                body = body.replace("*", "")
                m = re.match(r"^([A-Za-z0-9_]+)\(([^)]*)\)\s*(.*)$", body.strip())
                if m:
                    params = [p.strip() for p in m.group(2).split(",") if p.strip()]
                    ret = m.group(3).strip() or "void"
                    ent.methods.append(
                        MethodSpec(
                            name=m.group(1),
                            params=params,
                            return_type=ret,
                            visibility=vis,  # type: ignore[arg-type]
                            is_abstract=is_abs,
                        )
                    )
            else:
                vis = s[0] if s[0] in ("+", "-", "#", "~") else "-"
                body = s[1:].strip() if s[0] in ("+", "-", "#", "~") else s
                parts = body.split()
                if len(parts) >= 2:
                    ent.fields.append(
                        FieldSpec(name=parts[-1], type_hint=" ".join(parts[:-1]), visibility=vis)  # type: ignore[arg-type]
                    )
                elif parts:
                    ent.fields.append(
                        FieldSpec(name=parts[0], type_hint="Any", visibility=vis)  # type: ignore[arg-type]
                    )
            continue

        cls_m = re.match(r"^class\s+([A-Za-z_][A-Za-z0-9_]*)\s*(\{)?\s*$", s)
        if cls_m:
            cname = cls_m.group(1)
            entities.setdefault(
                cname,
                EntitySpec(name=cname, source_origin="iteration"),
            )
            if cls_m.group(2):
                current_cls = cname
            continue

        rel_m = re.match(
            r"^([A-Za-z_][A-Za-z0-9_]*)(?:\s+\"([^\"]*)\")?\s*"
            r"(<\|--|--\|>|<\|\.\.|\.\.\|>|\*--|--\*|o--|--o|<--|-->|<\.\.|\.\.>|--|\.\.)"
            r"(?:\s+\"([^\"]*)\")?\s*([A-Za-z_][A-Za-z0-9_]*)(?:\s*:\s*(.*))?$",
            s,
        )
        if rel_m:
            left, lc, op, rc, right, lbl = rel_m.groups()
            entities.setdefault(left, EntitySpec(name=left, source_origin="iteration"))
            entities.setdefault(right, EntitySpec(name=right, source_origin="iteration"))
            lbl = (lbl or "").strip()
            if op == "<|--":
                relationships.append(RelationshipSpec(source=right, target=left, rel_type="inheritance", label=lbl))
            elif op == "--|>":
                relationships.append(RelationshipSpec(source=left, target=right, rel_type="inheritance", label=lbl))
            elif op == "<|..":
                relationships.append(RelationshipSpec(source=right, target=left, rel_type="realization", label=lbl))
            elif op == "..|>":
                relationships.append(RelationshipSpec(source=left, target=right, rel_type="realization", label=lbl))
            elif op == "*--":
                relationships.append(RelationshipSpec(source=left, target=right, rel_type="composition", label=lbl, source_cardinality=lc or "", target_cardinality=rc or ""))
            elif op == "--*":
                relationships.append(RelationshipSpec(source=right, target=left, rel_type="composition", label=lbl, source_cardinality=rc or "", target_cardinality=lc or ""))
            elif op == "o--":
                relationships.append(RelationshipSpec(source=left, target=right, rel_type="aggregation", label=lbl, source_cardinality=lc or "", target_cardinality=rc or ""))
            elif op == "--o":
                relationships.append(RelationshipSpec(source=right, target=left, rel_type="aggregation", label=lbl, source_cardinality=rc or "", target_cardinality=lc or ""))
            elif op == "..>" or op == "<..":
                src, tgt = (left, right) if op == "..>" else (right, left)
                relationships.append(RelationshipSpec(source=src, target=tgt, rel_type="dependency", label=lbl))
            else:
                src, tgt = (right, left) if op == "<--" else (left, right)
                relationships.append(RelationshipSpec(source=src, target=tgt, rel_type="association", label=lbl, source_cardinality=lc or "", target_cardinality=rc or ""))

    return list(entities.values()), relationships


def _apply_solid_refactors(
    entities: list[EntitySpec],
    relationships: list[RelationshipSpec],
    findings: list[SolidFinding],
) -> tuple[list[EntitySpec], list[RelationshipSpec], list[str]]:
    """Deterministically refactor entities & relationships to address SOLID findings."""
    ent_map = {e.name: e.model_copy(deep=True) for e in entities}
    rels = [r.model_copy(deep=True) for r in relationships]
    changes: list[str] = []

    def add_rel_unique(src: str, tgt: str, rtype: str, label: str = "") -> None:
        if src == tgt or src not in ent_map or tgt not in ent_map:
            return
        if not any(r.source == src and r.target == tgt and r.rel_type == rtype for r in rels):
            rels.append(
                RelationshipSpec(
                    source=src,
                    target=tgt,
                    rel_type=rtype,  # type: ignore[arg-type]
                    label=label,
                )
            )

    for finding in findings:
        tgt_base = finding.target.split(".")[0]
        if tgt_base not in ent_map:
            continue
        ent = ent_map[tgt_base]

        if finding.principle == "SRP":
            # Extract persistence / notification / reporting methods into dedicated services
            persist_methods = [m for m in ent.methods if any(k in m.name.lower() for k in ("save", "load", "db", "postgres", "sql", "repo"))]
            notify_methods = [m for m in ent.methods if any(k in m.name.lower() for k in ("sms", "email", "notify", "send"))]
            report_methods = [m for m in ent.methods if any(k in m.name.lower() for k in ("pdf", "csv", "report", "export", "invoice"))]

            if persist_methods:
                repo_name = f"{tgt_base}Repository"
                ent_map.setdefault(
                    repo_name,
                    EntitySpec(
                        name=repo_name,
                        kind="interface",
                        stereotype="interface",
                        methods=[m.model_copy(update={"is_abstract": True}) for m in persist_methods],
                        description=f"Extracted persistence contract from {tgt_base}",
                        source_origin="iteration",
                    ),
                )
                ent.methods = [m for m in ent.methods if m not in persist_methods]
                add_rel_unique(tgt_base, repo_name, "aggregation", "persistsVia")
                changes.append(f"Extracted `{repo_name}` from `{tgt_base}` (SRP)")

            if notify_methods:
                notif_name = "NotificationService"
                ent_map.setdefault(
                    notif_name,
                    EntitySpec(
                        name=notif_name,
                        kind="interface",
                        stereotype="interface",
                        methods=[m.model_copy(update={"is_abstract": True}) for m in notify_methods],
                        description=f"Extracted notification contract from {tgt_base}",
                        source_origin="iteration",
                    ),
                )
                ent.methods = [m for m in ent.methods if m not in notify_methods]
                add_rel_unique(tgt_base, notif_name, "aggregation", "notifiesVia")
                changes.append(f"Extracted `{notif_name}` from `{tgt_base}` (SRP)")

            if report_methods:
                rep_name = "ReportGenerator"
                ent_map.setdefault(
                    rep_name,
                    EntitySpec(
                        name=rep_name,
                        kind="class",
                        methods=report_methods,
                        description=f"Extracted reporting responsibility from {tgt_base}",
                        source_origin="iteration",
                    ),
                )
                ent.methods = [m for m in ent.methods if m not in report_methods]
                add_rel_unique(tgt_base, rep_name, "dependency", "reportsVia")
                changes.append(f"Extracted `{rep_name}` from `{tgt_base}` (SRP)")

        elif finding.principle == "OCP":
            strat_name = f"{tgt_base}Strategy"
            if strat_name not in ent_map:
                ent_map[strat_name] = EntitySpec(
                    name=strat_name,
                    kind="interface",
                    stereotype="interface",
                    methods=[MethodSpec(name="execute", params=["context: dict"], return_type="Any", is_abstract=True)],
                    description=f"Strategy abstraction replacing conditional branching in {tgt_base}",
                    source_origin="iteration",
                )
                default_impl = f"Default{strat_name}"
                ent_map[default_impl] = EntitySpec(
                    name=default_impl,
                    kind="class",
                    methods=[MethodSpec(name="execute", params=["context: dict"], return_type="Any")],
                    description=f"Concrete strategy implementation",
                    source_origin="iteration",
                )
                add_rel_unique(default_impl, strat_name, "realization")
                add_rel_unique(tgt_base, strat_name, "aggregation", "delegatesTo")
                changes.append(f"Introduced `{strat_name}` to resolve OCP branching in `{tgt_base}`")

        elif finding.principle == "DIP":
            # Replace direct links to concrete infra classes with an interface
            new_rels: list[RelationshipSpec] = []
            for r in rels:
                if r.source == tgt_base and any(
                    k in r.target.lower() for k in ("mysql", "postgres", "smtp", "redis", "http")
                ):
                    concrete_name = r.target
                    iface_name = (
                        "OrderRepository"
                        if "repo" in concrete_name.lower()
                        else (
                            "EmailSender"
                            if "email" in concrete_name.lower()
                            else f"I{concrete_name}"
                        )
                    )
                    if iface_name not in ent_map:
                        concrete_ent = ent_map.get(concrete_name)
                        iface_methods = (
                            [m.model_copy(update={"is_abstract": True}) for m in concrete_ent.methods if m.name != concrete_name]
                            if concrete_ent
                            else [MethodSpec(name="execute", is_abstract=True)]
                        )
                        ent_map[iface_name] = EntitySpec(
                            name=iface_name,
                            kind="interface",
                            stereotype="interface",
                            methods=iface_methods,
                            description=f"Dependency inversion abstraction for {concrete_name}",
                            source_origin="iteration",
                        )
                    add_rel_unique(concrete_name, iface_name, "realization")
                    new_rels.append(
                        RelationshipSpec(
                            source=tgt_base,
                            target=iface_name,
                            rel_type="aggregation",
                            label="injected",
                        )
                    )
                    changes.append(f"Inverted dependency from `{tgt_base}` -> `{concrete_name}` via `{iface_name}` (DIP)")
                else:
                    new_rels.append(r)
            rels = new_rels

        elif finding.principle == "ISP" and ent.kind == "interface" and len(ent.methods) >= 5:
            half = len(ent.methods) // 2
            part_a = ent.methods[:half]
            part_b = ent.methods[half:]
            ent.methods = part_a
            split_name = f"{ent.name}Extended"
            ent_map[split_name] = EntitySpec(
                name=split_name,
                kind="interface",
                stereotype="interface",
                methods=part_b,
                description=f"Segregated interface split from {ent.name}",
                source_origin="iteration",
            )
            changes.append(f"Split fat interface `{ent.name}` into `{ent.name}` and `{split_name}` (ISP)")

    return list(ent_map.values()), rels, changes


def _inject_pattern(
    entities: list[EntitySpec],
    relationships: list[RelationshipSpec],
    pattern_keyword: str,
) -> tuple[list[EntitySpec], list[RelationshipSpec], str]:
    ent_map = {e.name: e.model_copy(deep=True) for e in entities}
    rels = [r.model_copy(deep=True) for r in relationships]
    root = next(
        (
            e.name
            for e in entities
            if any(k in e.name.lower() for k in ("service", "controller", "lot", "manager", "machine", "atm", "library", "processor"))
        ),
        entities[0].name if entities else "System",
    )

    def add_rel(src: str, tgt: str, rtype: str, lbl: str = "") -> None:
        if src != tgt and src in ent_map and tgt in ent_map:
            if not any(r.source == src and r.target == tgt and r.rel_type == rtype for r in rels):
                rels.append(RelationshipSpec(source=src, target=tgt, rel_type=rtype, label=lbl))  # type: ignore[arg-type]

    pk = pattern_keyword.lower()
    if "observer" in pk:
        ent_map.setdefault(
            "EventObserver",
            EntitySpec(
                name="EventObserver",
                kind="interface",
                stereotype="interface",
                methods=[MethodSpec(name="onEvent", params=["event: str"], return_type="void", is_abstract=True)],
                source_origin="iteration",
            ),
        )
        ent_map.setdefault(
            "AuditLoggerObserver",
            EntitySpec(
                name="AuditLoggerObserver",
                kind="class",
                methods=[MethodSpec(name="onEvent", params=["event: str"], return_type="void")],
                source_origin="iteration",
            ),
        )
        add_rel("AuditLoggerObserver", "EventObserver", "realization")
        add_rel(root, "EventObserver", "aggregation", "notifies")
        return list(ent_map.values()), rels, "Applied Observer pattern (`EventObserver`, `AuditLoggerObserver`)."

    if "factory" in pk:
        ent_map.setdefault(
            "EntityFactory",
            EntitySpec(
                name="EntityFactory",
                kind="class",
                methods=[MethodSpec(name="create", params=["kind: str"], return_type="object")],
                source_origin="iteration",
            ),
        )
        add_rel(root, "EntityFactory", "dependency", "createsVia")
        return list(ent_map.values()), rels, "Applied Factory pattern (`EntityFactory`)."

    if "strategy" in pk:
        ent_map.setdefault(
            "PolicyStrategy",
            EntitySpec(
                name="PolicyStrategy",
                kind="interface",
                stereotype="interface",
                methods=[MethodSpec(name="apply", params=["payload: dict"], return_type="float", is_abstract=True)],
                source_origin="iteration",
            ),
        )
        ent_map.setdefault(
            "StandardPolicyStrategy",
            EntitySpec(
                name="StandardPolicyStrategy",
                kind="class",
                methods=[MethodSpec(name="apply", params=["payload: dict"], return_type="float")],
                source_origin="iteration",
            ),
        )
        add_rel("StandardPolicyStrategy", "PolicyStrategy", "realization")
        add_rel(root, "PolicyStrategy", "aggregation", "uses")
        return list(ent_map.values()), rels, "Applied Strategy pattern (`PolicyStrategy`, `StandardPolicyStrategy`)."

    if "state" in pk:
        ent_map.setdefault(
            "LifecycleState",
            EntitySpec(
                name="LifecycleState",
                kind="interface",
                stereotype="interface",
                methods=[MethodSpec(name="handle", params=["context: object"], return_type="void", is_abstract=True)],
                source_origin="iteration",
            ),
        )
        ent_map.setdefault(
            "ActiveState",
            EntitySpec(
                name="ActiveState",
                kind="class",
                methods=[MethodSpec(name="handle", params=["context: object"], return_type="void")],
                source_origin="iteration",
            ),
        )
        add_rel("ActiveState", "LifecycleState", "realization")
        add_rel(root, "LifecycleState", "composition", "currentState")
        return list(ent_map.values()), rels, "Applied State pattern (`LifecycleState`, `ActiveState`)."

    if "decorator" in pk:
        ent_map.setdefault(
            "FeatureDecorator",
            EntitySpec(
                name="FeatureDecorator",
                kind="abstract",
                stereotype="abstract",
                fields=[FieldSpec(name="wrapped", type_hint="object", visibility="#")],
                methods=[MethodSpec(name="execute", return_type="void", is_abstract=True)],
                source_origin="iteration",
            ),
        )
        add_rel(root, "FeatureDecorator", "aggregation", "wraps")
        return list(ent_map.values()), rels, "Applied Decorator pattern (`FeatureDecorator`)."

    if "command" in pk:
        ent_map.setdefault(
            "Command",
            EntitySpec(
                name="Command",
                kind="interface",
                stereotype="interface",
                methods=[
                    MethodSpec(name="execute", return_type="void", is_abstract=True),
                    MethodSpec(name="undo", return_type="void", is_abstract=True),
                ],
                source_origin="iteration",
            ),
        )
        ent_map.setdefault(
            "CommandHistory",
            EntitySpec(
                name="CommandHistory",
                kind="class",
                fields=[FieldSpec(name="stack", type_hint="List~Command~", visibility="-")],
                methods=[MethodSpec(name="push", params=["cmd: Command"], return_type="void")],
                source_origin="iteration",
            ),
        )
        add_rel("CommandHistory", "Command", "aggregation", "records")
        add_rel(root, "CommandHistory", "composition", "tracks")
        return list(ent_map.values()), rels, "Applied Command pattern (`Command`, `CommandHistory`)."

    return list(ent_map.values()), rels, ""


def iterate_design_node(state: dict[str, Any]) -> dict[str, Any]:
    """Apply user iteration feedback, direct Mermaid edits, or automated SOLID fixes."""
    instruction: str = state.get("instruction", "").strip()
    mermaid_override: str = (state.get("mermaid_override") or "").strip()
    apply_solid_fixes: bool = bool(state.get("apply_solid_fixes", False))
    entities: list[EntitySpec] = list(state.get("entities", []))
    relationships: list[RelationshipSpec] = list(state.get("relationships", []))
    solid_findings: list[SolidFinding] = list(state.get("solid_findings", []))
    change_notes: list[str] = []

    # 1. Direct Mermaid source edit takes precedence for diagram structure
    if mermaid_override:
        parsed_entities, parsed_rels = parse_mermaid_to_model(mermaid_override)
        if parsed_entities:
            entities = parsed_entities
            relationships = parsed_rels
        return {
            "entities": entities,
            "relationships": relationships,
            "mermaid_override": mermaid_override,
            "code_smells": [],
            "review_reasons": [],
            "summary": f"Applied manual Mermaid diagram edit ({instruction or 'manual edit'}).",
        }

    inst_lower = instruction.lower()

    # 2. Apply SOLID refactors if requested
    if apply_solid_fixes or any(
        k in inst_lower for k in ("fix solid", "apply solid", "fix srp", "fix ocp", "fix dip", "fix isp", "resolve solid")
    ):
        entities, relationships, solid_changes = _apply_solid_refactors(
            entities, relationships, solid_findings
        )
        change_notes.extend(solid_changes)

    # 3. Try live Gemini structured iteration when configured (and not solely a deterministic fix)
    llm = DesignLLMClient()
    if llm.is_live_llm and instruction and not apply_solid_fixes:
        payload = llm.generate_json(
            ITERATE_SYSTEM_PROMPT,
            json.dumps(
                {
                    "instruction": instruction,
                    "current_entities": [e.model_dump() for e in entities],
                    "current_relationships": [r.model_dump() for r in relationships],
                }
            ),
        )
        if payload and isinstance(payload.get("entities"), list) and payload["entities"]:
            try:
                new_entities = [EntitySpec(**e) for e in payload["entities"]]
                new_rels = [RelationshipSpec(**r) for r in payload.get("relationships", [])]
                return {
                    "entities": new_entities,
                    "relationships": new_rels,
                    "code_smells": [],
                    "review_reasons": [],
                    "summary": payload.get("summary") or f"Updated design for: {instruction}",
                }
            except Exception:
                pass

    # 4. Deterministic natural-language iteration interpreter
    ent_map = {e.name: e.model_copy(deep=True) for e in entities}
    rels = [r.model_copy(deep=True) for r in relationships]
    root = next(
        (
            e.name
            for e in entities
            if any(k in e.name.lower() for k in ("service", "controller", "lot", "manager", "machine", "atm", "library", "processor"))
        ),
        entities[0].name if entities else "",
    )

    # Remove entity: "remove X" / "delete X"
    for rem_m in re.finditer(r"\b(?:remove|delete|drop)\s+([A-Za-z_][A-Za-z0-9_]*)", instruction, flags=re.IGNORECASE):
        target = rem_m.group(1)
        matched = next((k for k in ent_map if k.lower() == target.lower()), None)
        if matched:
            del ent_map[matched]
            rels = [r for r in rels if r.source != matched and r.target != matched]
            change_notes.append(f"Removed `{matched}`.")

    # Rename entity: "rename OldName to NewName"
    for ren_m in re.finditer(r"\brename\s+([A-Za-z_][A-Za-z0-9_]*)\s+to\s+([A-Za-z_][A-Za-z0-9_]*)", instruction, flags=re.IGNORECASE):
        old_raw, new_raw = ren_m.groups()
        matched = next((k for k in ent_map if k.lower() == old_raw.lower()), None)
        if matched:
            new_name = sanitize_identifier(new_raw)
            ent_obj = ent_map.pop(matched)
            ent_obj.name = new_name
            ent_map[new_name] = ent_obj
            for r in rels:
                if r.source == matched:
                    r.source = new_name
                if r.target == matched:
                    r.target = new_name
            change_notes.append(f"Renamed `{matched}` to `{new_name}`.")

    # Add field: "add field foo: str to Bar"
    field_m = re.search(
        r"\badd\s+field\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s*:\s*([A-Za-z0-9_~]+))?\s+(?:to|in)\s+([A-Za-z_][A-Za-z0-9_]*)",
        instruction,
        flags=re.IGNORECASE,
    )
    if field_m:
        fname, ftype, cls_target = field_m.groups()
        matched = next((k for k in ent_map if k.lower() == cls_target.lower()), None)
        if matched:
            ent_map[matched].fields.append(
                FieldSpec(name=fname, type_hint=ftype or "str", visibility="-")
            )
            change_notes.append(f"Added field `{fname}` to `{matched}`.")

    # Add method: "add method foo to Bar"
    meth_m = re.search(
        r"\badd\s+method\s+([A-Za-z_][A-Za-z0-9_]*)(?:\([^)]*\))?\s+(?:to|in)\s+([A-Za-z_][A-Za-z0-9_]*)",
        instruction,
        flags=re.IGNORECASE,
    )
    if meth_m:
        mname, cls_target = meth_m.groups()
        matched = next((k for k in ent_map if k.lower() == cls_target.lower()), None)
        if matched:
            ent_map[matched].methods.append(MethodSpec(name=mname, return_type="void", visibility="+"))
            change_notes.append(f"Added method `{mname}()` to `{matched}`.")

    # Inject pattern if requested
    for pat in ("strategy", "observer", "factory", "state", "decorator", "command"):
        if pat in inst_lower and any(w in inst_lower for w in ("pattern", "use", "apply", "add", "introduce")):
            updated_ents, updated_rels, note = _inject_pattern(list(ent_map.values()), rels, pat)
            ent_map = {e.name: e for e in updated_ents}
            rels = updated_rels
            if note:
                change_notes.append(note)

    # Explicit "add class/interface/enum/entity X" or domain noun addition
    add_matches = re.findall(
        r"\b(?:add|create|include)\s+(?:(interface|enum|abstract|class|entity)\s+)?([A-Za-z][A-Za-z0-9_]*)",
        instruction,
        flags=re.IGNORECASE,
    )
    for kind_word, raw_name in add_matches:
        if raw_name.lower() in ("field", "method", "pattern", "a", "an", "the", "new"):
            continue
        if not kind_word and not raw_name[0].isupper():
            continue
        cname = sanitize_identifier(raw_name)
        if cname not in ent_map:
            kind = kind_word.lower() if kind_word and kind_word.lower() in ("interface", "enum", "abstract") else "class"
            ent_map[cname] = EntitySpec(
                name=cname,
                kind=kind,  # type: ignore[arg-type]
                stereotype=kind if kind in ("interface", "abstract") else ("enumeration" if kind == "enum" else ""),
                fields=[FieldSpec(name="id", type_hint="str", visibility="-")] if kind != "interface" else [],
                methods=[MethodSpec(name="process", return_type="bool", is_abstract=(kind == "interface"))],
                description=f"Added during iteration: {instruction}",
                source_origin="iteration",
            )
            if root and root in ent_map and root != cname:
                rels.append(RelationshipSpec(source=root, target=cname, rel_type="association", label="uses"))
            change_notes.append(f"Added `{cname}` ({kind}).")

    # Connect entities: "connect A to B" / "link A and B"
    for conn_m in re.finditer(
        r"\b(?:connect|link)\s+([A-Za-z_][A-Za-z0-9_]*)\s+(?:to|with|and)\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s+(?:as|via)\s+(inheritance|realization|composition|aggregation|association|dependency))?",
        instruction,
        flags=re.IGNORECASE,
    ):
        src_raw, tgt_raw, rtype_raw = conn_m.groups()
        src_name = next((k for k in ent_map if k.lower() == src_raw.lower()), None)
        tgt_name = next((k for k in ent_map if k.lower() == tgt_raw.lower()), None)
        if src_name and tgt_name and src_name != tgt_name:
            rtype = (rtype_raw or "association").lower()
            rels.append(RelationshipSpec(source=src_name, target=tgt_name, rel_type=rtype))  # type: ignore[arg-type]
            change_notes.append(f"Connected `{src_name}` -> `{tgt_name}` ({rtype}).")

    # If no structured match hit yet, add a feature entity/method derived from the instruction
    if not change_notes and instruction:
        tokens = [
            t
            for t in re.findall(r"[A-Za-z][A-Za-z0-9_]+", instruction)
            if t.lower() not in {"add", "make", "update", "change", "support", "with", "the", "for", "and", "into", "also", "please", "new"}
            and len(t) > 2
        ]
        if tokens:
            new_name = sanitize_identifier("".join(w.capitalize() for w in tokens[:2]))
            if new_name not in ent_map:
                ent_map[new_name] = EntitySpec(
                    name=new_name,
                    kind="class",
                    fields=[FieldSpec(name="id", type_hint="str", visibility="-")],
                    methods=[MethodSpec(name="execute", return_type="bool", visibility="+")],
                    description=f"Added from feedback: {instruction}",
                    source_origin="iteration",
                )
                if root and root in ent_map:
                    rels.append(RelationshipSpec(source=root, target=new_name, rel_type="aggregation", label="integrates"))
                change_notes.append(f"Added `{new_name}` from instruction.")

    return {
        "entities": list(ent_map.values()),
        "relationships": rels,
        "code_smells": [],
        "review_reasons": [],
        "summary": " ".join(change_notes) if change_notes else f"Iterated design: {instruction}",
    }
