from __future__ import annotations

import re
from typing import Any

from app.llm import DesignLLMClient
from app.nodes.generate import render_class_diagram
from app.prompts.templates import REPAIR_MERMAID_PROMPT


def deterministic_repair_mermaid(mermaid_text: str) -> str:
    """Repair common Mermaid classDiagram syntax faults deterministically."""
    text = (mermaid_text or "").strip()

    # Strip markdown fences
    text = re.sub(r"^```(?:mermaid)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)

    lines = [ln.rstrip() for ln in text.splitlines()]
    fixed_lines: list[str] = []

    has_header = any(
        ln.strip() == "classDiagram" or ln.strip().startswith("classDiagram ")
        for ln in lines
        if ln.strip() and not ln.strip().startswith("%%")
    )
    if not has_header:
        fixed_lines.append("classDiagram")

    in_block = False
    for line in lines:
        s = line.strip()
        if not s:
            continue
        if s.startswith("```"):
            continue
        if s == "classDiagram":
            if not fixed_lines or fixed_lines[0] != "classDiagram":
                fixed_lines.insert(0, "classDiagram")
            continue

        if s == "}":
            if in_block:
                fixed_lines.append("    }")
                in_block = False
            continue

        if in_block:
            # Fix <T> generics inside class members while keeping <<interface>> stereotypes intact
            if not (s.startswith("<<") and s.endswith(">>")):
                s = s.replace("<", "~").replace(">", "~")
            if s.count("(") > s.count(")"):
                s += ")" * (s.count("(") - s.count(")"))
            elif s.count(")") > s.count("("):
                s = s.replace(")", "", s.count(")") - s.count("("))
            s = s.replace("{", "")
            fixed_lines.append(f"        {s}")
            continue

        if s.startswith("class ") and s.endswith("{"):
            # Ensure valid class name
            cname = re.sub(r"[^A-Za-z0-9_~]", "_", s[6:-1].strip()) or "Entity"
            fixed_lines.append(f"    class {cname} {{")
            in_block = True
            continue

        if s.startswith("class "):
            cname = re.sub(r"[^A-Za-z0-9_~]", "_", s[6:].strip()) or "Entity"
            fixed_lines.append(f"    class {cname}")
            continue

        # Normalize spaces in relationships or pass through
        fixed_lines.append(f"    {s}")

    if in_block:
        fixed_lines.append("    }")

    return "\n".join(fixed_lines)


def repair_mermaid_node(state: dict[str, Any]) -> dict[str, Any]:
    """Repair invalid Mermaid syntax and increment repair counter."""
    mermaid = state.get("mermaid", "")
    errors = state.get("validation_errors", [])
    repairs = int(state.get("repairs_needed", 0)) + 1

    llm = DesignLLMClient()
    if llm.is_live_llm and repairs == 1:
        repaired = llm.generate_text(
            REPAIR_MERMAID_PROMPT,
            f"Errors:\n{chr(10).join(errors)}\n\nDiagram:\n{mermaid}",
        )
        if repaired:
            repaired_clean = deterministic_repair_mermaid(repaired)
            return {"mermaid": repaired_clean, "repairs_needed": repairs}

    repaired_clean = deterministic_repair_mermaid(mermaid)
    # If deterministic line repair still yields nothing usable, regenerate from model
    if len(repaired_clean.splitlines()) <= 1 and state.get("entities"):
        repaired_clean = render_class_diagram(
            state.get("entities", []),
            state.get("relationships", []),
        )

    return {
        "mermaid": repaired_clean,
        "repairs_needed": repairs,
    }
