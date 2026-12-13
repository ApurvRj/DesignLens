from __future__ import annotations

import json
from typing import Any

from app.config import settings
from app.llm import DesignLLMClient
from app.models import EntitySpec, RelationshipSpec, SolidFinding
from app.prompts.templates import REVIEW_SYSTEM_PROMPT


def _structural_solid_checks(
    entities: list[EntitySpec],
    relationships: list[RelationshipSpec],
    ast_smells: list[dict],
) -> list[SolidFinding]:
    findings: list[SolidFinding] = []
    seen_keys: set[tuple[str, str]] = set()

    def add_finding(
        principle: str,
        severity: str,
        target: str,
        issue: str,
        fix: str,
    ) -> None:
        key = (principle, target)
        if key in seen_keys:
            return
        seen_keys.add(key)
        findings.append(
            SolidFinding(
                principle=principle,  # type: ignore[arg-type]
                severity=severity,  # type: ignore[arg-type]
                target=target,
                issue=issue,
                fix=fix,
            )
        )

    # 1. Include direct AST-detected smells first
    for s in ast_smells:
        add_finding(
            s.get("principle", "SRP"),
            s.get("severity", "medium"),
            s.get("target", ""),
            s.get("issue", ""),
            s.get("fix", ""),
        )

    # 2. Graph-level structural checks
    outgoing_counts: dict[str, int] = {e.name: 0 for e in entities}
    total_degree: dict[str, int] = {e.name: 0 for e in entities}
    rel_targets_by_src: dict[str, list[str]] = {e.name: [] for e in entities}
    ent_by_name = {e.name: e for e in entities}

    for r in relationships:
        if r.source in outgoing_counts:
            outgoing_counts[r.source] += 1
            total_degree[r.source] += 1
            rel_targets_by_src[r.source].append(r.target)
        if r.target in total_degree:
            total_degree[r.target] += 1

    for ent in entities:
        # High fan-out coupling check
        fan_out = outgoing_counts.get(ent.name, 0)
        if fan_out >= 6 and ent.kind == "class":
            add_finding(
                "Coupling",
                "medium",
                ent.name,
                f"`{ent.name}` has high fan-out ({fan_out} outgoing dependencies), making it fragile to changes across collaborators.",
                f"Introduce a Facade or group cohesive collaborators behind narrower service interfaces.",
            )

        # Concrete infrastructure dependency check (DIP)
        for tgt in rel_targets_by_src.get(ent.name, []):
            tgt_ent = ent_by_name.get(tgt)
            if (
                tgt_ent
                and tgt_ent.kind == "class"
                and any(
                    k in tgt.lower()
                    for k in ("mysql", "postgres", "sqlite", "smtp", "redis", "kafka")
                )
            ):
                add_finding(
                    "DIP",
                    "high",
                    ent.name,
                    f"`{ent.name}` depends directly on concrete `{tgt}` instead of an abstraction.",
                    f"Extract an interface (e.g. `I{tgt}` or `Repository`/`Notifier`) and inject it into `{ent.name}`.",
                )

        # God-class SRP check
        if ent.kind == "class" and len(ent.methods) >= 7:
            add_finding(
                "SRP",
                "medium",
                ent.name,
                f"`{ent.name}` exposes {len(ent.methods)} methods, suggesting multiple responsibilities.",
                f"Split secondary concerns out of `{ent.name}` into dedicated helper or service classes.",
            )

        # Fat interface ISP check
        if ent.kind == "interface" and len(ent.methods) >= 5:
            add_finding(
                "ISP",
                "medium",
                ent.name,
                f"Interface `{ent.name}` declares {len(ent.methods)} operations; clients may be forced to implement unused methods.",
                f"Split `{ent.name}` into focused role interfaces.",
            )

        # Orphan entity warning when system has >= 3 entities
        if len(entities) >= 3 and total_degree.get(ent.name, 0) == 0:
            add_finding(
                "Coupling",
                "low",
                ent.name,
                f"`{ent.name}` is disconnected from all other entities in the diagram.",
                f"Either connect `{ent.name}` to its owning service/entity or remove it if unused.",
            )

    return findings


def review_design_node(state: dict[str, Any]) -> dict[str, Any]:
    """Review SOLID/coupling quality and compute confidence + human review gate."""
    entities: list[EntitySpec] = state.get("entities", [])
    relationships: list[RelationshipSpec] = state.get("relationships", [])
    ast_smells: list[dict] = state.get("code_smells", [])
    diagram_valid: bool = bool(state.get("diagram_valid", False))
    repairs_needed: int = int(state.get("repairs_needed", 0))
    requirement: str = state.get("requirement", "")
    mode: str = state.get("mode", "generate")
    review_reasons: list[str] = list(state.get("review_reasons", []))

    findings = _structural_solid_checks(entities, relationships, ast_smells)

    summary = ""
    llm = DesignLLMClient()
    if llm.is_live_llm and entities:
        payload = llm.generate_json(
            REVIEW_SYSTEM_PROMPT,
            json.dumps(
                {
                    "mode": mode,
                    "requirement": requirement[:500],
                    "entities": [e.model_dump() for e in entities],
                    "relationships": [r.model_dump() for r in relationships],
                }
            ),
        )
        if payload:
            summary = str(payload.get("summary", ""))
            existing_keys = {(f.principle, f.target) for f in findings}
            for item in payload.get("solid_findings", []):
                p = item.get("principle", "SRP")
                if p not in ("SRP", "OCP", "LSP", "ISP", "DIP", "Coupling"):
                    p = "SRP"
                sev = item.get("severity", "medium")
                if sev not in ("high", "medium", "low"):
                    sev = "medium"
                tgt = str(item.get("target", ""))
                if (p, tgt) not in existing_keys:
                    existing_keys.add((p, tgt))
                    findings.append(
                        SolidFinding(
                            principle=p,
                            severity=sev,
                            target=tgt,
                            issue=str(item.get("issue", "")),
                            fix=str(item.get("fix", "")),
                        )
                    )

    # Confidence scoring
    score = 0.92
    if not diagram_valid:
        score -= 0.45
        review_reasons.append("Generated Mermaid diagram failed syntax validation.")
    if repairs_needed > 0:
        score -= min(0.18, repairs_needed * 0.06)
        review_reasons.append(f"Mermaid diagram required {repairs_needed} syntax repair pass(es).")
    if len(entities) < 2:
        score -= 0.25
        review_reasons.append("Fewer than 2 entities extracted; design may be underspecified.")
    if mode == "generate" and len(requirement.split()) < 4:
        score -= 0.28

    # Orphan ratio penalty
    connected = set()
    for r in relationships:
        connected.add(r.source)
        connected.add(r.target)
    if len(entities) >= 3:
        orphan_count = sum(1 for e in entities if e.name not in connected)
        if orphan_count > 0:
            score -= min(0.20, orphan_count * 0.08)
            review_reasons.append(f"{orphan_count} entity(ies) have no relationships.")

    # High-severity SOLID violations slightly reduce confidence in Analyze mode only as advisory
    high_solid = sum(1 for f in findings if f.severity == "high")
    if mode == "generate" and high_solid > 0:
        score -= min(0.15, high_solid * 0.05)

    confidence = round(max(0.1, min(0.99, score)), 2)
    needs_human_review = confidence < settings.confidence_threshold or not diagram_valid

    # Deduplicate review reasons while preserving order
    dedup_reasons = list(dict.fromkeys(r for r in review_reasons if r))

    if not summary:
        pattern_names = [p.name for p in state.get("patterns", [])]
        pat_txt = f" Patterns applied: {', '.join(pattern_names)}." if pattern_names else ""
        if findings:
            summary = (
                f"Model contains {len(entities)} entities and {len(relationships)} relationships "
                f"with {len(findings)} SOLID/coupling finding(s) to review.{pat_txt}"
            )
        else:
            summary = (
                f"Clean design with {len(entities)} entities, {len(relationships)} relationships, "
                f"and no major SOLID violations detected.{pat_txt}"
            )

    return {
        "solid_findings": findings,
        "confidence": confidence,
        "needs_human_review": needs_human_review,
        "review_reasons": dedup_reasons,
        "summary": summary,
    }
