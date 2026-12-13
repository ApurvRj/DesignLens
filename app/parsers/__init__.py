from __future__ import annotations

from dataclasses import dataclass, field

from app.models import EntitySpec, RelationshipSpec
from app.parsers.java_parser import parse_java_code
from app.parsers.python_parser import parse_python_code


@dataclass
class CodeAnalysisSignals:
    language: str
    entities: list[EntitySpec] = field(default_factory=list)
    relationships: list[RelationshipSpec] = field(default_factory=list)
    code_smells: list[dict] = field(default_factory=list)


def detect_language(code: str) -> str:
    stripped = code.strip()
    java_hints = (
        "public class ",
        "private ",
        "protected ",
        "implements ",
        "extends ",
        "package ",
        "import java.",
        "System.out.",
        "interface ",
    )
    python_hints = ("def ", "elif ", "self.", "from ", "__init__", "class ")
    java_score = sum(1 for h in java_hints if h in stripped)
    py_score = sum(1 for h in python_hints if h in stripped)
    if ";" in stripped and "{" in stripped and java_score >= py_score:
        return "java"
    if "def " in stripped or "self." in stripped:
        return "python"
    return "java" if java_score > py_score else "python"


def parse_source_code(code: str, language: str = "auto") -> CodeAnalysisSignals:
    lang = detect_language(code) if language == "auto" else language
    if lang == "java":
        entities, relationships, smells = parse_java_code(code)
    else:
        entities, relationships, smells = parse_python_code(code)
    return CodeAnalysisSignals(
        language=lang,
        entities=entities,
        relationships=relationships,
        code_smells=smells,
    )
