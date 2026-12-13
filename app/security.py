from __future__ import annotations

import re
import threading
import time
from collections import deque
from typing import Callable

from fastapi import HTTPException, Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.config import settings

_DANGEROUS_MERMAID_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"<\s*script\b", re.IGNORECASE), "Inline <script> tags are forbidden in Mermaid diagrams."),
    (re.compile(r"<\s*iframe\b|<\s*object\b|<\s*embed\b", re.IGNORECASE), "Embedded HTML elements are forbidden in Mermaid diagrams."),
    (re.compile(r"\bjavascript\s*:", re.IGNORECASE), "'javascript:' URIs are forbidden in Mermaid diagrams."),
    (re.compile(r"\bvbscript\s*:", re.IGNORECASE), "'vbscript:' URIs are forbidden in Mermaid diagrams."),
    (re.compile(r"data\s*:\s*text/html", re.IGNORECASE), "'data:text/html' URIs are forbidden in Mermaid diagrams."),
    (re.compile(r"\bon[a-z]{2,20}\s*=", re.IGNORECASE), "Inline HTML event handlers (on*=) are forbidden in Mermaid diagrams."),
    (re.compile(r"%%\{", re.IGNORECASE), "Mermaid %%{...}%% directive overrides are disabled for security."),
]


def check_mermaid_xss(mermaid_text: str) -> list[str]:
    """Detect XSS, script injection, and unsafe directive payloads in Mermaid source."""
    errors: list[str] = []
    for pattern, msg in _DANGEROUS_MERMAID_PATTERNS:
        if pattern.search(mermaid_text or ""):
            errors.append(msg)
    return errors


def sanitize_prompt_input(text: str) -> str:
    """Strip null bytes and non-printable control characters while preserving newlines/tabs."""
    cleaned = text.replace("\x00", "")
    return "".join(ch for ch in cleaned if ch in ("\n", "\r", "\t") or ord(ch) >= 32).strip()


def safe_export_filename(title: str, version: int, ext: str) -> str:
    """Produce a safe ASCII Content-Disposition filename free of path/CRLF characters."""
    slug = re.sub(r"[^a-z0-9]+", "-", (title or "").lower()).strip("-")[:60] or "design"
    safe_ext = re.sub(r"[^a-z0-9]", "", ext.lower()) or "txt"
    return f"{slug}-v{int(version)}.{safe_ext}"


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter keyed by (tier, client_ip)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[tuple[str, str], deque[float]] = {}

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()

    def check(self, key: str, client_ip: str, limit: int, window_seconds: int = 60) -> tuple[bool, int, int]:
        """Check and record a request. Returns (allowed, remaining, retry_after_seconds)."""
        now = time.monotonic()
        cutoff = now - window_seconds
        bucket_key = (key, client_ip)
        with self._lock:
            q = self._buckets.setdefault(bucket_key, deque())
            while q and q[0] <= cutoff:
                q.popleft()

            if len(q) >= limit:
                retry_after = max(1, int(window_seconds - (now - q[0])) + 1)
                return False, 0, retry_after

            q.append(now)
            remaining = max(0, limit - len(q))
            return True, remaining, 0


rate_limiter = SlidingWindowRateLimiter()


def get_client_ip(request: Request) -> str:
    """Extract client IP without trusting spoofable headers unless local."""
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def enforce_rate_limit(tier: str, limit_getter: Callable[[], int]) -> Callable[[Request], None]:
    """FastAPI dependency enforcing sliding-window rate limits per endpoint tier."""

    def _dependency(request: Request) -> None:
        if not settings.rate_limit_enabled:
            return
        limit = limit_getter()
        client_ip = get_client_ip(request)
        allowed, remaining, retry_after = rate_limiter.check(tier, client_ip, limit=limit, window_seconds=60)
        request.state.rate_limit_headers = {
            "X-RateLimit-Limit": str(limit),
            "X-RateLimit-Remaining": str(remaining),
            "X-RateLimit-Window": "60",
        }
        if not allowed:
            raise HTTPException(
                status_code=429,
                detail=f"Rate limit exceeded for {tier} endpoints. Try again in {retry_after}s.",
                headers={
                    "Retry-After": str(retry_after),
                    "X-RateLimit-Limit": str(limit),
                    "X-RateLimit-Remaining": "0",
                },
            )

    return _dependency


class RequestSizeLimitMiddleware(BaseHTTPMiddleware):
    """Reject oversized HTTP request bodies before JSON/Pydantic parsing."""

    async def dispatch(self, request: Request, call_next) -> Response:
        max_bytes = settings.max_request_bytes
        content_len = request.headers.get("content-length")
        if content_len:
            try:
                if int(content_len) > max_bytes:
                    return JSONResponse(
                        status_code=413,
                        content={"detail": f"Request body exceeds limit of {max_bytes} bytes."},
                    )
            except ValueError:
                return JSONResponse(status_code=400, content={"detail": "Invalid Content-Length header."})

        body = await request.body()
        if len(body) > max_bytes:
            return JSONResponse(
                status_code=413,
                content={"detail": f"Request body exceeds limit of {max_bytes} bytes."},
            )
        return await call_next(request)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach baseline HTTP security headers and rate-limit metadata to every response."""

    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com data:; "
            "img-src 'self' data: blob:; "
            "connect-src 'self'; "
            "object-src 'none'; "
            "base-uri 'self'; "
            "frame-ancestors 'none';",
        )
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")

        rl_headers = getattr(request.state, "rate_limit_headers", None)
        if isinstance(rl_headers, dict):
            for k, v in rl_headers.items():
                response.headers[k] = v
        return response
