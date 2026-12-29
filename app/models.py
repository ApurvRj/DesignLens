from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field


Visibility = Literal["+", "-", "#", "~"]
ClassKind = Literal["class", "interface", "abstract", "enum"]
RelationshipType = Literal[
    "inheritance",
    "realization",
    "composition",
    "aggregation",
    "association",
    "dependency",
]
SolidPrinciple = Literal["SRP", "OCP", "LSP", "ISP", "DIP", "Coupling"]


class FieldSpec(BaseModel):
    name: str
    type_hint: str = "Any"
    visibility: Visibility = "-"


class MethodSpec(BaseModel):
    name: str
    params: list[str] = Field(default_factory=list)
    return_type: str = "void"
    visibility: Visibility = "+"
    is_abstract: bool = False


class EntitySpec(BaseModel):
    name: str
    kind: ClassKind = "class"
    stereotype: str = ""
    fields: list[FieldSpec] = Field(default_factory=list)
    methods: list[MethodSpec] = Field(default_factory=list)
    description: str = ""
    source_origin: str = "requirement"


class RelationshipSpec(BaseModel):
    source: str
    target: str
    rel_type: RelationshipType = "association"
    label: str = ""
    source_cardinality: str = ""
    target_cardinality: str = ""


class DesignPatternMatch(BaseModel):
    name: str
    category: str = ""
    score: float = 0.0
    reason: str
    participants: list[str] = Field(default_factory=list)


class SolidFinding(BaseModel):
    principle: SolidPrinciple
    severity: Literal["high", "medium", "low"] = "medium"
    target: str = ""
    issue: str
    fix: str


class ValidationResult(BaseModel):
    valid: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class DesignVersion(BaseModel):
    version: int
    instruction: str
    timestamp: str
    mermaid: str
    sequence_mermaid: str = ""
    entities: list[EntitySpec] = Field(default_factory=list)
    relationships: list[RelationshipSpec] = Field(default_factory=list)
    patterns: list[DesignPatternMatch] = Field(default_factory=list)
    solid_findings: list[SolidFinding] = Field(default_factory=list)
    confidence: float = 0.0
    needs_human_review: bool = False
    review_reasons: list[str] = Field(default_factory=list)
    diagram_valid: bool = True
    repairs_needed: int = 0
    summary: str = ""


class VersionSummary(BaseModel):
    version: int
    instruction: str
    timestamp: str
    confidence: float
    diagram_valid: bool
    entity_count: int
    summary: str = ""


SESSION_ID_REGEX = r"^[A-Za-z0-9_-]{8,64}$"


class GenerateRequest(BaseModel):
    requirement: str = Field(..., min_length=3, max_length=8000)
    session_id: Optional[str] = Field(default=None, pattern=SESSION_ID_REGEX)
    include_sequence: bool = True


class FromTextRequest(BaseModel):
    mermaid: str = Field(..., min_length=5, max_length=30000)
    title: str = Field(default="Custom Text Diagram", min_length=1, max_length=120)
    session_id: Optional[str] = Field(default=None, pattern=SESSION_ID_REGEX)
    include_sequence: bool = True


class AnalyzeRequest(BaseModel):
    code: str = Field(..., min_length=5, max_length=50000)
    language: Literal["python", "java", "auto"] = "auto"
    session_id: Optional[str] = Field(default=None, pattern=SESSION_ID_REGEX)
    include_sequence: bool = False


class SessionSnapshot(BaseModel):
    title: str = Field(default="Low-Level Design", max_length=120)
    mode: Literal["generate", "analyze"] = "generate"
    requirement_or_source: str = Field(default="", max_length=50000)
    language: Optional[str] = Field(default=None, max_length=20)
    version: int = Field(default=1, ge=1, le=100)
    entities: list[EntitySpec] = Field(default_factory=list)
    relationships: list[RelationshipSpec] = Field(default_factory=list)
    patterns: list[DesignPatternMatch] = Field(default_factory=list)
    solid_findings: list[SolidFinding] = Field(default_factory=list)
    mermaid: str = Field(default="", max_length=30000)
    sequence_mermaid: str = Field(default="", max_length=30000)
    confidence: float = 0.8
    needs_human_review: bool = False
    diagram_valid: bool = True
    summary: str = Field(default="", max_length=1000)


class IterateRequest(BaseModel):
    session_id: str = Field(..., pattern=SESSION_ID_REGEX)
    instruction: str = Field(..., min_length=2, max_length=2000)
    mermaid_override: Optional[str] = Field(default=None, max_length=30000)
    apply_solid_fixes: bool = False
    include_sequence: bool = True
    fallback_snapshot: Optional[SessionSnapshot] = None


class ValidateRequest(BaseModel):
    mermaid: str = Field(..., max_length=30000)


class FinalizeRequest(BaseModel):
    session_id: str = Field(..., pattern=SESSION_ID_REGEX)
    finalized: bool = True
    notes: str = Field(default="", max_length=1000)
    fallback_snapshot: Optional[SessionSnapshot] = None


class DesignResponse(BaseModel):
    session_id: str
    title: str
    mode: Literal["generate", "analyze"]
    status: Literal["draft", "finalized"] = "draft"
    version: int
    requirement_or_source: str = ""
    language: Optional[str] = None
    diagram_valid: bool
    repairs_needed: int
    confidence: float
    needs_human_review: bool
    review_reasons: list[str] = Field(default_factory=list)
    patterns: list[DesignPatternMatch] = Field(default_factory=list)
    solid_findings: list[SolidFinding] = Field(default_factory=list)
    entities: list[EntitySpec] = Field(default_factory=list)
    relationships: list[RelationshipSpec] = Field(default_factory=list)
    mermaid: str
    sequence_mermaid: str = ""
    validation_errors: list[str] = Field(default_factory=list)
    summary: str = ""
    versions: list[VersionSummary] = Field(default_factory=list)
