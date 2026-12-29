from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Literal, Optional

from fastapi import Depends, FastAPI, HTTPException, Path as FastAPIPath, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.graph import run_analyze, run_generate, run_iterate
from app.llm import DesignLLMClient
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
    allow_headers=["Content-Type", "Accept"],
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
