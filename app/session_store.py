from __future__ import annotations

import secrets
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Literal, Optional

MAX_SESSIONS = 500
MAX_VERSIONS_PER_SESSION = 50

from app.models import DesignResponse, DesignVersion, SessionSnapshot, VersionSummary


@dataclass
class DesignSession:
    session_id: str
    title: str
    mode: Literal["generate", "analyze"]
    requirement_or_source: str
    language: Optional[str] = None
    status: Literal["draft", "finalized"] = "draft"
    versions: list[DesignVersion] = field(default_factory=list)

    def current_version(self) -> DesignVersion:
        return self.versions[-1]

    def to_response(self, version_num: Optional[int] = None) -> DesignResponse:
        target = self.versions[-1]
        if version_num is not None:
            matched = [v for v in self.versions if v.version == version_num]
            if matched:
                target = matched[0]

        summaries = [
            VersionSummary(
                version=v.version,
                instruction=v.instruction,
                timestamp=v.timestamp,
                confidence=v.confidence,
                diagram_valid=v.diagram_valid,
                entity_count=len(v.entities),
                summary=v.summary,
            )
            for v in self.versions
        ]

        return DesignResponse(
            session_id=self.session_id,
            title=self.title,
            mode=self.mode,
            status=self.status,
            version=target.version,
            requirement_or_source=self.requirement_or_source,
            language=self.language,
            diagram_valid=target.diagram_valid,
            repairs_needed=target.repairs_needed,
            confidence=target.confidence,
            needs_human_review=target.needs_human_review,
            review_reasons=target.review_reasons,
            patterns=target.patterns,
            solid_findings=target.solid_findings,
            entities=target.entities,
            relationships=target.relationships,
            mermaid=target.mermaid,
            sequence_mermaid=target.sequence_mermaid,
            validation_errors=[],
            summary=target.summary,
            versions=summaries,
        )


class SessionStore:
    """Thread-safe in-memory session store supporting iterative LLD refinement & finalization."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sessions: OrderedDict[str, DesignSession] = OrderedDict()

    def create_or_update_initial(
        self,
        session_id: Optional[str],
        mode: Literal["generate", "analyze"],
        title: str,
        requirement_or_source: str,
        language: Optional[str],
        graph_state: dict,
    ) -> DesignSession:
        with self._lock:
            sid = session_id or secrets.token_urlsafe(16)
            now = datetime.now(timezone.utc).isoformat()
            version = DesignVersion(
                version=1,
                instruction="Initial generation" if mode == "generate" else "Initial AST analysis",
                timestamp=now,
                mermaid=graph_state.get("mermaid", ""),
                sequence_mermaid=graph_state.get("sequence_mermaid", ""),
                entities=graph_state.get("entities", []),
                relationships=graph_state.get("relationships", []),
                patterns=graph_state.get("patterns", []),
                solid_findings=graph_state.get("solid_findings", []),
                confidence=float(graph_state.get("confidence", 0.0)),
                needs_human_review=bool(graph_state.get("needs_human_review", False)),
                review_reasons=graph_state.get("review_reasons", []),
                diagram_valid=bool(graph_state.get("diagram_valid", True)),
                repairs_needed=int(graph_state.get("repairs_needed", 0)),
                summary=graph_state.get("summary", ""),
            )
            sess = DesignSession(
                session_id=sid,
                title=title,
                mode=mode,
                requirement_or_source=requirement_or_source,
                language=language,
                status="draft",
                versions=[version],
            )
            self._sessions[sid] = sess
            self._sessions.move_to_end(sid)
            while len(self._sessions) > MAX_SESSIONS:
                self._sessions.popitem(last=False)
            return sess

    def append_iteration(
        self,
        session_id: str,
        instruction: str,
        graph_state: dict,
    ) -> DesignSession:
        with self._lock:
            sess = self._sessions.get(session_id)
            if sess is None:
                raise KeyError(f"Session '{session_id}' not found.")
            if len(sess.versions) >= MAX_VERSIONS_PER_SESSION:
                raise ValueError(
                    f"Session reached maximum version limit ({MAX_VERSIONS_PER_SESSION})."
                )
            now = datetime.now(timezone.utc).isoformat()
            next_ver = sess.versions[-1].version + 1
            version = DesignVersion(
                version=next_ver,
                instruction=instruction,
                timestamp=now,
                mermaid=graph_state.get("mermaid", ""),
                sequence_mermaid=graph_state.get("sequence_mermaid", ""),
                entities=graph_state.get("entities", []),
                relationships=graph_state.get("relationships", []),
                patterns=graph_state.get("patterns", []),
                solid_findings=graph_state.get("solid_findings", []),
                confidence=float(graph_state.get("confidence", 0.0)),
                needs_human_review=bool(graph_state.get("needs_human_review", False)),
                review_reasons=graph_state.get("review_reasons", []),
                diagram_valid=bool(graph_state.get("diagram_valid", True)),
                repairs_needed=int(graph_state.get("repairs_needed", 0)),
                summary=graph_state.get("summary", ""),
            )
            sess.versions.append(version)
            sess.status = "draft"
            return sess

    def get(self, session_id: str) -> Optional[DesignSession]:
        with self._lock:
            return self._sessions.get(session_id)

    def restore_from_snapshot(
        self, session_id: str, snapshot: SessionSnapshot
    ) -> DesignSession:
        """Restore a session in a stateless serverless worker from a client snapshot."""
        with self._lock:
            existing = self._sessions.get(session_id)
            if existing is not None:
                return existing
            now = datetime.now(timezone.utc).isoformat()
            ver = DesignVersion(
                version=snapshot.version,
                instruction="Restored session snapshot",
                timestamp=now,
                mermaid=snapshot.mermaid,
                sequence_mermaid=snapshot.sequence_mermaid,
                entities=snapshot.entities,
                relationships=snapshot.relationships,
                patterns=snapshot.patterns,
                solid_findings=snapshot.solid_findings,
                confidence=snapshot.confidence,
                needs_human_review=snapshot.needs_human_review,
                diagram_valid=snapshot.diagram_valid,
                repairs_needed=0,
                summary=snapshot.summary,
            )
            sess = DesignSession(
                session_id=session_id,
                title=snapshot.title,
                mode=snapshot.mode,
                requirement_or_source=snapshot.requirement_or_source,
                language=snapshot.language,
                status="draft",
                versions=[ver],
            )
            self._sessions[session_id] = sess
            self._sessions.move_to_end(session_id)
            while len(self._sessions) > MAX_SESSIONS:
                self._sessions.popitem(last=False)
            return sess

    def set_finalized(self, session_id: str, finalized: bool = True) -> DesignSession:
        with self._lock:
            sess = self._sessions.get(session_id)
            if sess is None:
                raise KeyError(f"Session '{session_id}' not found.")
            sess.status = "finalized" if finalized else "draft"
            return sess

    def list_sessions(self) -> list[dict]:
        with self._lock:
            return [
                {
                    "session_id": s.session_id,
                    "title": s.title,
                    "mode": s.mode,
                    "status": s.status,
                    "version": s.versions[-1].version,
                    "confidence": s.versions[-1].confidence,
                }
                for s in self._sessions.values()
            ]


session_store = SessionStore()
