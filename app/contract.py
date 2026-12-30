"""DevPilot v0.1.0 contract adapter & models (uses devpilot_contract when installed, with embedded v0.1.0 fallback for serverless deployments)."""

from __future__ import annotations

try:
    from devpilot_contract import (  # type: ignore
        CONTRACT_VERSION,
        Meta,
        Mode,
        RunRequest,
        RunResponse,
        Status,
        Tool,
        ToolError,
        validate_artifacts,
        validate_input,
    )
    from devpilot_contract.models import DesignLensArtifacts, DesignLensInput  # type: ignore
except ImportError:
    from enum import Enum
    from typing import Any, Literal, Optional
    from uuid import uuid4

    from pydantic import BaseModel, ConfigDict, Field, model_validator

    CONTRACT_VERSION = "0.1.0"

    class Tool(str, Enum):
        DEPLOYDOCTOR = "deploydoctor"
        MIGRATEMATE = "migratemate"
        PIPELINEFORGE = "pipelineforge"
        DESIGNLENS = "designlens"
        RELEASEGUARD = "releaseguard"

    class Status(str, Enum):
        SUCCESS = "success"
        NEEDS_REVIEW = "needs_review"
        FAILED = "failed"
        ERROR = "error"

    class Mode(str, Enum):
        LIVE = "live"
        OFFLINE = "offline"
        MOCK = "mock"

    class ToolError(BaseModel):
        model_config = ConfigDict(extra="forbid")
        code: str
        message: str
        retryable: bool = False

    class Meta(BaseModel):
        model_config = ConfigDict(extra="forbid")
        contract_version: str = CONTRACT_VERSION
        tool_version: Optional[str] = None
        model: Optional[str] = None
        mode: Mode = Mode.LIVE
        latency_ms: Optional[float] = Field(default=None, ge=0)

    class RunRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")
        run_id: str = Field(default_factory=lambda: str(uuid4()))
        parent_run_id: Optional[str] = None
        input: dict[str, Any]
        options: dict[str, Any] = Field(default_factory=dict)

    class RunResponse(BaseModel):
        model_config = ConfigDict(extra="forbid")
        run_id: str
        tool: Tool
        status: Status
        outcome: str
        confidence: float = Field(ge=0.0, le=1.0)
        needs_human_review: bool
        review_reasons: list[str] = Field(default_factory=list)
        artifacts: dict[str, Any] = Field(default_factory=dict)
        report: dict[str, Any] = Field(default_factory=dict)
        error: Optional[ToolError] = None
        meta: Meta = Field(default_factory=Meta)

        @model_validator(mode="after")
        def _consistency(self) -> "RunResponse":
            if self.status == Status.NEEDS_REVIEW and not self.needs_human_review:
                raise ValueError("status=needs_review requires needs_human_review=true")
            if self.needs_human_review and not self.review_reasons:
                raise ValueError("needs_human_review=true requires at least one review_reason")
            if self.status == Status.ERROR and self.error is None:
                raise ValueError("status=error requires an error object")
            if self.status != Status.ERROR and self.error is not None:
                raise ValueError("error must be null unless status=error")
            return self

    class DesignLensInput(BaseModel):
        model_config = ConfigDict(extra="forbid")
        mode: Literal["prompt", "mermaid", "code"]
        text: str = Field(min_length=1)
        language: Optional[Literal["python", "java"]] = None

    class DesignLensArtifacts(BaseModel):
        model_config = ConfigDict(extra="allow")
        mermaid: str = ""
        patterns: list[dict[str, Any]] = Field(default_factory=list)
        solid_findings: list[dict[str, Any]] = Field(default_factory=list)

    def validate_input(tool: Tool | str, payload: dict[str, Any]) -> BaseModel:
        if Tool(tool) != Tool.DESIGNLENS:
            raise ValueError(f"Unsupported tool: {tool}")
        return DesignLensInput.model_validate(payload)

    def validate_artifacts(tool: Tool | str, payload: dict[str, Any]) -> BaseModel:
        if Tool(tool) != Tool.DESIGNLENS:
            raise ValueError(f"Unsupported tool: {tool}")
        return DesignLensArtifacts.model_validate(payload)


__all__ = [
    "CONTRACT_VERSION",
    "DesignLensArtifacts",
    "DesignLensInput",
    "Meta",
    "Mode",
    "RunRequest",
    "RunResponse",
    "Status",
    "Tool",
    "ToolError",
    "validate_artifacts",
    "validate_input",
]
