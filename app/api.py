from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
import time
from pathlib import Path
from typing import Any, Literal, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Path as FastAPIPath, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from app.config import settings
from app.contract import (
    CONTRACT_VERSION,
    DesignLensInput,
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
from app.graph import run_analyze, run_generate, run_iterate
from app.llm import DesignLLMClient, reset_llm_tracker, was_live_llm_used
from app.models import (
    SESSION_ID_REGEX,
    AnalyzeRequest,
    DesignResponse,
    FinalizeRequest,
    FromTextRequest,
    GenerateRequest,
    IterateRequest,
    ValidateRequest,
    ValidationResult,
)
from app.nodes.validate import validate_mermaid_class_diagram
from app.rag import get_knowledge_base
from app.security import (
    RequestSizeLimitMiddleware,
    SecurityHeadersMiddleware,
    check_mermaid_xss,
    enforce_rate_limit,
    safe_export_filename,
    sanitize_prompt_input,
)
from app.session_store import DesignSession, session_store

logger = logging.getLogger("designlens.api")

ROOT_DIR = Path(__file__).resolve().parent.parent
SAMPLES_DIR = ROOT_DIR / "data" / "samples"
WEB_DIR = ROOT_DIR / "web"

app = FastAPI(
    title="DesignLens API",
    description="AI Low-Level Design Visualizer with LangGraph, AST parsing, RAG patterns, iterative refinement, and export.",
    version="1.0.0",
)

app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RequestSizeLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Accept", "Authorization"],
)

_limit_llm = enforce_rate_limit("llm", lambda: settings.rate_limit_llm_per_minute)
_limit_api = enforce_rate_limit("api", lambda: settings.rate_limit_per_minute)


@app.exception_handler(Exception)
async def safe_unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error. Please try again."},
    )


def _format_markdown_export(sess: DesignSession, version_num: Optional[int] = None) -> str:
    resp = sess.to_response(version_num=version_num)
    lines = [
        f"# {resp.title} (v{resp.version})",
        "",
        f"- **Mode:** `{resp.mode}`",
        f"- **Status:** `{resp.status}`",
        f"- **Confidence:** `{resp.confidence:.2f}`"
        + (" *(Needs Human Review)*" if resp.needs_human_review else ""),
        f"- **Diagram Valid:** `{resp.diagram_valid}` (Repairs needed: `{resp.repairs_needed}`)",
        "",
        "## Summary",
        resp.summary or "N/A",
        "",
        "## Class Diagram",
        "```mermaid",
        resp.mermaid,
        "```",
        "",
    ]
    if resp.sequence_mermaid:
        lines.extend(
            [
                "## Sequence Diagram",
                "```mermaid",
                resp.sequence_mermaid,
                "```",
                "",
            ]
        )

    lines.append("## Design Patterns (RAG)")
    if resp.patterns:
        for p in resp.patterns:
            parts = f" ({', '.join(p.participants)})" if p.participants else ""
            lines.append(f"- **{p.name}** [{p.category}, score={p.score}]{parts}: {p.reason}")
    else:
        lines.append("- None identified.")

    lines.extend(["", "## Entities"])
    for e in resp.entities:
        lines.append(f"### `{e.name}` ({e.kind})")
        if e.description:
            lines.append(e.description)
        if e.fields:
            lines.append("- **Fields:** " + ", ".join(f"`{f.visibility}{f.type_hint} {f.name}`" for f in e.fields))
        if e.methods:
            lines.append("- **Methods:** " + ", ".join(f"`{m.visibility}{m.name}({', '.join(m.params)}) -> {m.return_type}`" for m in e.methods))
        lines.append("")

    lines.append("## SOLID & Coupling Review")
    if resp.solid_findings:
        for s in resp.solid_findings:
            lines.append(f"- **[{s.severity.upper()}] {s.principle}** (`{s.target}`): {s.issue} — *Fix:* {s.fix}")
    else:
        lines.append("- No major SOLID violations flagged.")

    lines.extend(["", "## Version History"])
    for v in resp.versions:
        lines.append(f"- **v{v.version}**: {v.instruction} (confidence={v.confidence:.2f}, entities={v.entity_count})")

    return "\n".join(lines)


@app.get("/health")
def contract_health() -> dict:
    return {
        "status": "ok",
        "tool": Tool.DESIGNLENS.value,
        "contract_version": CONTRACT_VERSION,
    }


def _verify_devpilot_bearer(authorization: Optional[str]) -> None:
    expected = settings.devpilot_api_key.strip()
    if not expected:
        return
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Invalid or missing Bearer token")
    provided = authorization[len("Bearer "):].strip()
    if not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing Bearer token")


def _execute_contract_sync(typed_input: DesignLensInput, options: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Run existing DesignLens pipeline synchronously and report whether live LLM succeeded."""
    reset_llm_tracker()
    include_seq = bool(options.get("include_sequence", typed_input.mode != "code"))

    if typed_input.mode == "prompt":
        clean_text = sanitize_prompt_input(typed_input.text)
        if len(clean_text) < 3:
            raise ValueError("Prompt text must contain at least 3 printable characters.")
        state = run_generate(clean_text, include_sequence=include_seq)
        return dict(state), was_live_llm_used()

    if typed_input.mode == "mermaid":
        from app.nodes.iterate import parse_mermaid_to_model

        xss_errs = check_mermaid_xss(typed_input.text)
        if xss_errs:
            raise ValueError(xss_errs[0])
        parsed_ents, _ = parse_mermaid_to_model(typed_input.text)
        if not parsed_ents:
            raise ValueError("No Mermaid classes or relationships found in diagram text.")
        state = run_iterate(
            current_state={
                "mode": "generate",
                "title": "Custom Text Diagram",
                "requirement": "Custom Text Diagram",
                "entities": [],
                "relationships": [],
                "solid_findings": [],
            },
            instruction="Contract mermaid input",
            mermaid_override=typed_input.text,
            apply_solid_fixes=False,
            include_sequence=include_seq,
        )
        return dict(state), was_live_llm_used()

    # typed_input.mode == "code"
    lang = typed_input.language or "auto"
    state = run_analyze(typed_input.text, language=lang, include_sequence=include_seq)
    return dict(state), was_live_llm_used()


@app.post("/run", response_model=RunResponse, dependencies=[Depends(_limit_llm)])
async def contract_run(
    req: RunRequest,
    authorization: Optional[str] = Header(default=None),
) -> RunResponse:
    _verify_devpilot_bearer(authorization)
    started = time.perf_counter()
    logger.info("contract /run received run_id=%s parent_run_id=%s", req.run_id, req.parent_run_id)

    def _elapsed_ms() -> float:
        return round((time.perf_counter() - started) * 1000, 2)

    try:
        typed_input = validate_input(Tool.DESIGNLENS, req.input)
    except ValidationError as exc:
        return RunResponse(
            run_id=req.run_id,
            tool=Tool.DESIGNLENS,
            status=Status.FAILED,
            outcome="invalid_input",
            confidence=0.0,
            needs_human_review=False,
            review_reasons=[],
            artifacts={},
            report={"validation_errors": [f"{err['loc']}: {err['msg']}" for err in exc.errors()]},
            error=None,
            meta=Meta(
                contract_version=CONTRACT_VERSION,
                tool_version=app.version,
                model=None,
                mode=Mode.OFFLINE,
                latency_ms=_elapsed_ms(),
            ),
        )

    raw_timeout = req.options.get("timeout_s", 45.0)
    try:
        timeout_s = max(1.0, min(90.0, float(raw_timeout)))
    except (TypeError, ValueError):
        timeout_s = 45.0

    try:
        state, live_used = await asyncio.wait_for(
            asyncio.to_thread(_execute_contract_sync, typed_input, req.options),
            timeout=timeout_s,
        )
    except ValueError as exc:
        return RunResponse(
            run_id=req.run_id,
            tool=Tool.DESIGNLENS,
            status=Status.FAILED,
            outcome="parse_failed" if typed_input.mode == "code" else "invalid_input",
            confidence=0.0,
            needs_human_review=False,
            review_reasons=[],
            artifacts={},
            report={"reason": str(exc)},
            error=None,
            meta=Meta(
                contract_version=CONTRACT_VERSION,
                tool_version=app.version,
                model=None,
                mode=Mode.OFFLINE,
                latency_ms=_elapsed_ms(),
            ),
        )
    except (asyncio.TimeoutError, TimeoutError):
        return RunResponse(
            run_id=req.run_id,
            tool=Tool.DESIGNLENS,
            status=Status.ERROR,
            outcome="error",
            confidence=0.0,
            needs_human_review=False,
            review_reasons=[],
            artifacts={},
            report={},
            error=ToolError(
                code="upstream_timeout",
                message=f"Execution timed out after {timeout_s:.1f}s.",
                retryable=True,
            ),
            meta=Meta(
                contract_version=CONTRACT_VERSION,
                tool_version=app.version,
                model=None,
                mode=Mode.OFFLINE,
                latency_ms=_elapsed_ms(),
            ),
        )
    except Exception:
        logger.exception("contract /run unexpected error run_id=%s", req.run_id)
        return RunResponse(
            run_id=req.run_id,
            tool=Tool.DESIGNLENS,
            status=Status.ERROR,
            outcome="error",
            confidence=0.0,
            needs_human_review=False,
            review_reasons=[],
            artifacts={},
            report={},
            error=ToolError(
                code="internal_error",
                message="Unexpected internal execution error.",
                retryable=False,
            ),
            meta=Meta(
                contract_version=CONTRACT_VERSION,
                tool_version=app.version,
                model=None,
                mode=Mode.OFFLINE,
                latency_ms=_elapsed_ms(),
            ),
        )

    # If mermaid mode input yielded zero entities and invalid diagram, mark failed
    if typed_input.mode == "mermaid" and not state.get("diagram_valid") and not state.get("entities"):
        return RunResponse(
            run_id=req.run_id,
            tool=Tool.DESIGNLENS,
            status=Status.FAILED,
            outcome="invalid_mermaid",
            confidence=0.0,
            needs_human_review=False,
            review_reasons=[],
            artifacts={},
            report={"validation_errors": list(state.get("validation_errors", []))},
            error=None,
            meta=Meta(
                contract_version=CONTRACT_VERSION,
                tool_version=app.version,
                model=None,
                mode=Mode.OFFLINE,
                latency_ms=_elapsed_ms(),
            ),
        )

    entities = state.get("entities", [])
    relationships = state.get("relationships", [])
    patterns = state.get("patterns", [])
    solid_findings = state.get("solid_findings", [])

    artifacts: dict[str, Any] = {
        "mermaid": state.get("mermaid", ""),
        "patterns": [p.model_dump() for p in patterns],
        "solid_findings": [s.model_dump() for s in solid_findings],
        "entities": [e.model_dump() for e in entities],
        "relationships": [r.model_dump() for r in relationships],
        "sequence_mermaid": state.get("sequence_mermaid", ""),
    }
    validate_artifacts(Tool.DESIGNLENS, artifacts)

    confidence = float(state.get("confidence", 0.0))
    needs_review = bool(state.get("needs_human_review", False))
    review_reasons = [str(r) for r in state.get("review_reasons", []) if str(r).strip()]
    if needs_review and not review_reasons:
        review_reasons = [
            f"Confidence {confidence:.2f} is below review threshold ({settings.confidence_threshold:.2f})."
        ]

    status = Status.NEEDS_REVIEW if needs_review else Status.SUCCESS
    if status == Status.NEEDS_REVIEW:
        outcome = "needs_review"
    elif typed_input.mode == "prompt":
        outcome = "design_generated"
    elif typed_input.mode == "mermaid":
        outcome = "diagram_parsed"
    else:
        outcome = "code_analyzed"

    report: dict[str, Any] = {
        "title": state.get("title", ""),
        "input_mode": typed_input.mode,
        "language": state.get("language"),
        "diagram_valid": bool(state.get("diagram_valid", False)),
        "repairs_needed": int(state.get("repairs_needed", 0)),
        "validation_errors": list(state.get("validation_errors", [])),
        "summary": state.get("summary", ""),
        "entity_count": len(entities),
        "relationship_count": len(relationships),
    }

    return RunResponse(
        run_id=req.run_id,
        tool=Tool.DESIGNLENS,
        status=status,
        outcome=outcome,
        confidence=confidence,
        needs_human_review=needs_review,
        review_reasons=review_reasons,
        artifacts=artifacts,
        report=report,
        error=None,
        meta=Meta(
            contract_version=CONTRACT_VERSION,
            tool_version=app.version,
            model=settings.gemini_model if live_used else None,
            mode=Mode.LIVE if live_used else Mode.OFFLINE,
            latency_ms=_elapsed_ms(),
        ),
    )


@app.get("/api/health")
def health() -> dict:
    kb = get_knowledge_base()
    llm = DesignLLMClient()
    return {
        "status": "ok",
        "live_llm": llm.is_live_llm,
        "patterns_indexed": len(kb.docs),
    }


@app.get("/api/samples")
def get_samples() -> dict:
    req_file = SAMPLES_DIR / "requirements.json"
    requirements = json.loads(req_file.read_text(encoding="utf-8")) if req_file.exists() else []

    code_samples = []
    for fname, title, lang in [
        ("parking_lot_violation.py", "Parking Lot (Python SOLID Violations)", "python"),
        ("order_service_violation.java", "Order Processor (Java SOLID Violations)", "java"),
        ("clean_elevator.py", "Elevator Controller (Clean Python)", "python"),
    ]:
        fpath = SAMPLES_DIR / fname
        if fpath.exists():
            code_samples.append(
                {
                    "id": fpath.stem,
                    "title": title,
                    "language": lang,
                    "code": fpath.read_text(encoding="utf-8"),
                }
            )

    return {"requirements": requirements, "code_samples": code_samples}


@app.post("/api/generate", response_model=DesignResponse, dependencies=[Depends(_limit_llm)])
def generate_design(req: GenerateRequest) -> DesignResponse:
    clean_req = sanitize_prompt_input(req.requirement)
    if len(clean_req) < 3:
        raise HTTPException(status_code=422, detail="Requirement is empty after sanitization.")
    state = run_generate(clean_req, include_sequence=req.include_sequence)
    sess = session_store.create_or_update_initial(
        session_id=req.session_id,
        mode="generate",
        title=state.get("title", "Low-Level Design"),
        requirement_or_source=clean_req,
        language=None,
        graph_state=state,
    )
    return sess.to_response()


@app.post("/api/from-text", response_model=DesignResponse, dependencies=[Depends(_limit_llm)])
def create_from_text(req: FromTextRequest) -> DesignResponse:
    xss_errs = check_mermaid_xss(req.mermaid)
    if xss_errs:
        raise HTTPException(status_code=422, detail=xss_errs[0])
    clean_title = sanitize_prompt_input(req.title) or "Custom Text Diagram"
    state = run_iterate(
        current_state={
            "mode": "generate",
            "title": clean_title,
            "requirement": clean_title,
            "entities": [],
            "relationships": [],
            "solid_findings": [],
        },
        instruction="Initial Mermaid text diagram",
        mermaid_override=req.mermaid,
        apply_solid_fixes=False,
        include_sequence=req.include_sequence,
    )
    sess = session_store.create_or_update_initial(
        session_id=req.session_id,
        mode="generate",
        title=clean_title,
        requirement_or_source=req.mermaid,
        language=None,
        graph_state=state,
    )
    return sess.to_response()


@app.post("/api/analyze", response_model=DesignResponse, dependencies=[Depends(_limit_llm)])
def analyze_code(req: AnalyzeRequest) -> DesignResponse:
    try:
        state = run_analyze(
            req.code,
            language=req.language,
            include_sequence=req.include_sequence,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    sess = session_store.create_or_update_initial(
        session_id=req.session_id,
        mode="analyze",
        title=state.get("title", "Code Analysis"),
        requirement_or_source=req.code,
        language=state.get("language"),
        graph_state=state,
    )
    return sess.to_response()


@app.post("/api/iterate", response_model=DesignResponse, dependencies=[Depends(_limit_llm)])
def iterate_design(req: IterateRequest) -> DesignResponse:
    sess = session_store.get(req.session_id)
    if sess is None and req.fallback_snapshot is not None:
        sess = session_store.restore_from_snapshot(req.session_id, req.fallback_snapshot)
    if sess is None:
        raise HTTPException(status_code=404, detail=f"Session '{req.session_id}' not found.")

    if req.mermaid_override:
        xss_errs = check_mermaid_xss(req.mermaid_override)
        if xss_errs:
            raise HTTPException(status_code=422, detail=xss_errs[0])

    clean_inst = sanitize_prompt_input(req.instruction)
    if len(clean_inst) < 2:
        raise HTTPException(status_code=422, detail="Iteration instruction is too short.")

    cur = sess.current_version()
    current_state = {
        "mode": sess.mode,
        "title": sess.title,
        "requirement": sess.requirement_or_source if sess.mode == "generate" else sess.title,
        "entities": cur.entities,
        "relationships": cur.relationships,
        "solid_findings": cur.solid_findings,
    }
    new_state = run_iterate(
        current_state=current_state,
        instruction=clean_inst,
        mermaid_override=req.mermaid_override,
        apply_solid_fixes=req.apply_solid_fixes,
        include_sequence=req.include_sequence,
    )
    try:
        updated = session_store.append_iteration(
            session_id=req.session_id,
            instruction=clean_inst,
            graph_state=new_state,
        )
    except ValueError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    return updated.to_response()


@app.post("/api/validate", response_model=ValidationResult, dependencies=[Depends(_limit_api)])
def validate_mermaid(req: ValidateRequest) -> ValidationResult:
    return validate_mermaid_class_diagram(req.mermaid)


@app.post("/api/finalize", response_model=DesignResponse, dependencies=[Depends(_limit_api)])
def finalize_design(req: FinalizeRequest) -> DesignResponse:
    sess = session_store.get(req.session_id)
    if sess is None and req.fallback_snapshot is not None:
        session_store.restore_from_snapshot(req.session_id, req.fallback_snapshot)
    try:
        sess = session_store.set_finalized(req.session_id, finalized=req.finalized)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return sess.to_response()


@app.get("/api/sessions", dependencies=[Depends(_limit_api)])
def list_sessions() -> dict:
    return {"sessions": session_store.list_sessions()}


@app.get("/api/sessions/{session_id}", response_model=DesignResponse, dependencies=[Depends(_limit_api)])
def get_session(
    session_id: str = FastAPIPath(..., pattern=SESSION_ID_REGEX),
    version: Optional[int] = Query(default=None, ge=1),
) -> DesignResponse:
    sess = session_store.get(session_id)
    if sess is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.")
    return sess.to_response(version_num=version)


@app.get("/api/export/{session_id}", dependencies=[Depends(_limit_api)])
def export_design(
    session_id: str = FastAPIPath(..., pattern=SESSION_ID_REGEX),
    format: Literal["md", "mmd", "json"] = Query(default="md"),
    version: Optional[int] = Query(default=None, ge=1),
) -> Response:
    sess = session_store.get(session_id)
    if sess is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.")

    resp = sess.to_response(version_num=version)

    if format == "mmd":
        fname = safe_export_filename(resp.title, resp.version, "mmd")
        return PlainTextResponse(
            content=resp.mermaid,
            media_type="text/plain; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )
    if format == "json":
        fname = safe_export_filename(resp.title, resp.version, "json")
        return Response(
            content=json.dumps(resp.model_dump(), indent=2),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )

    fname = safe_export_filename(resp.title, resp.version, "md")
    md_text = _format_markdown_export(sess, version_num=version)
    return PlainTextResponse(
        content=md_text,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@app.get("/", include_in_schema=False)
def root_page() -> FileResponse:
    index_path = WEB_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="Frontend index not found.")
    return FileResponse(index_path, media_type="text/html")


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> FileResponse:
    return FileResponse(WEB_DIR / "favicon.svg", media_type="image/svg+xml")


@app.get("/info")
def info_page() -> FileResponse:
    return FileResponse(WEB_DIR / "info.html")


if WEB_DIR.exists():
    app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")
