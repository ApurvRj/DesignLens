from __future__ import annotations

import re
from typing import Any

from app.models import ValidationResult
from app.security import check_mermaid_xss

_REL_PATTERN = re.compile(
    r"^\s*([A-Za-z_][A-Za-z0-9_]*)(?:\s+\"[^\"]*\")?\s*"
    r"(<\|--|--\|>|<\|\.\.|\.\.\|>|\*--|--\*|o--|--o|<--|-->|<\.\.|\.\.>|--|\.\.)"
    r"(?:\s+\"[^\"]*\")?\s*([A-Za-z_][A-Za-z0-9_]*)(?:\s*:\s*.*)?$"
)
_CLASS_HEADER = re.compile(r"^\s*class\s+([A-Za-z_][A-Za-z0-9_~]*)\s*(\{)?\s*$")


def validate_mermaid_class_diagram(mermaid_text: str) -> ValidationResult:
    """Validate Mermaid classDiagram syntax deterministically."""
    errors: list[str] = []
    warnings: list[str] = []

    raw = (mermaid_text or "").strip()
    if not raw:
        return ValidationResult(valid=False, errors=["Diagram text is empty."])

    xss_errors = check_mermaid_xss(raw)
    if xss_errors:
        errors.extend(xss_errors)

    if "```" in raw:
        errors.append("Markdown code fences (```) are not allowed inside Mermaid diagram text.")

    lines = [ln.rstrip() for ln in raw.splitlines()]
    non_empty = [
        ln for ln in lines if ln.strip() and not ln.strip().startswith("%%")
    ]
    if not non_empty:
        return ValidationResult(valid=False, errors=["Diagram contains no statements."])

    first = non_empty[0].strip()
    if not (first == "classDiagram" or first.startswith("classDiagram ")):
        errors.append(
            f"Diagram must start with 'classDiagram', found '{first[:40]}'."
        )

    in_class_block = False
    open_braces = 0
    declared_classes: set[str] = set()
    referenced_classes: set[str] = set()

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("%%") or stripped == "classDiagram":
            continue
        if stripped.startswith(("direction ", "title ", "note ", "namespace ")):
            continue

        if stripped == "{":
            errors.append(f"Line {idx}: Stray opening '{{' outside class header.")
            open_braces += 1
            continue

        if stripped == "}":
            if not in_class_block:
                errors.append(f"Line {idx}: Unexpected closing '}}' with no open class block.")
            else:
                in_class_block = False
            open_braces = max(0, open_braces - 1)
            continue

        if in_class_block:
            if "{" in stripped:
                errors.append(f"Line {idx}: Nested '{{' inside class block is invalid: {stripped}")
            if "<" in stripped and not (stripped.startswith("<<") and stripped.endswith(">>")):
                errors.append(
                    f"Line {idx}: Use '~T~' instead of '<T>' for generic types in Mermaid classDiagram: {stripped}"
                )
            if ">" in stripped and not (stripped.startswith("<<") and stripped.endswith(">>")):
                errors.append(
                    f"Line {idx}: Unescaped '>' in class member (use '~T~' for generics): {stripped}"
                )
            if stripped.count("(") != stripped.count(")"):
                errors.append(f"Line {idx}: Unbalanced parentheses in member: {stripped}")
            continue

        cls_match = _CLASS_HEADER.match(stripped)
        if cls_match:
            cname = cls_match.group(1)
            declared_classes.add(cname.split("~")[0])
            if cls_match.group(2):
                in_class_block = True
                open_braces += 1
            continue

        rel_match = _REL_PATTERN.match(stripped)
        if rel_match:
            referenced_classes.add(rel_match.group(1))
            referenced_classes.add(rel_match.group(3))
            continue

        # Allow inline member syntax `ClassName : +field`
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*\s*:\s*.+$", stripped):
            cname = stripped.split(":", 1)[0].strip()
            referenced_classes.add(cname)
            continue

        errors.append(f"Line {idx}: Unrecognized classDiagram statement: '{stripped}'")

    if in_class_block or open_braces > 0:
        errors.append("Unclosed class block: missing closing '}'.")

    if not declared_classes and not referenced_classes:
        errors.append("Diagram declares no classes or relationships.")

    undeclared = referenced_classes - declared_classes
    if undeclared and declared_classes:
        warnings.append(
            f"Relationships reference classes without explicit blocks: {', '.join(sorted(undeclared))}"
        )

    return ValidationResult(valid=len(errors) == 0, errors=errors, warnings=warnings)


def validate_mermaid_node(state: dict[str, Any]) -> dict[str, Any]:
    """LangGraph validator node checking Mermaid syntax before rendering."""
    mermaid = state.get("mermaid", "")
    res = validate_mermaid_class_diagram(mermaid)
    return {
        "diagram_valid": res.valid,
        "validation_errors": res.errors,
    }
