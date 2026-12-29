from __future__ import annotations

import re
import threading
import time
from collections import deque
from typing import Callable

from fastapi import HTTPException, Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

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
    """Extract client IP safely."""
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


class RequestSizeLimitMiddleware:
    """Pure ASGI middleware rejecting oversized HTTP request bodies before parsing."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        max_bytes = settings.max_request_bytes
        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        raw_cl = headers.get(b"content-length")
        if raw_cl is not None:
            try:
                if int(raw_cl) > max_bytes:
                    resp = JSONResponse(
                        status_code=413,
                        content={"detail": f"Request body exceeds limit of {max_bytes} bytes."},
                    )
                    await resp(scope, receive, send)
                    return
            except ValueError:
                resp = JSONResponse(status_code=400, content={"detail": "Invalid Content-Length header."})
                await resp(scope, receive, send)
                return

        total_bytes = 0

        async def bounded_receive() -> Message:
            nonlocal total_bytes
            message = await receive()
            if message["type"] == "http.request":
                total_bytes += len(message.get("body", b""))
                if total_bytes > max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"Request body exceeds limit of {max_bytes} bytes.",
                    )
            return message

        try:
            await self.app(scope, bounded_receive, send)
        except HTTPException as exc:
            if exc.status_code == 413:
                resp = JSONResponse(status_code=413, content={"detail": exc.detail})
                await resp(scope, receive, send)
                return
            raise


class SecurityHeadersMiddleware:
    """Pure ASGI middleware attaching HTTP security headers and rate-limit metadata."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                raw_headers: list[tuple[bytes, bytes]] = list(message.get("headers", []))
                existing = {k.lower() for k, _ in raw_headers}

                def set_default(name: bytes, value: bytes) -> None:
                    if name.lower() not in existing:
                        raw_headers.append((name, value))
                        existing.add(name.lower())

                set_default(b"x-content-type-options", b"nosniff")
                set_default(b"x-frame-options", b"DENY")
                set_default(b"referrer-policy", b"strict-origin-when-cross-origin")
                set_default(b"permissions-policy", b"geolocation=(), microphone=(), camera=()")
                set_default(b"cross-origin-opener-policy", b"same-origin")
                set_default(
                    b"content-security-policy",
                    b"default-src 'self'; "
                    b"script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
                    b"style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
                    b"font-src 'self' https://fonts.gstatic.com data:; "
                    b"img-src 'self' data: blob:; "
                    b"connect-src 'self'; "
                    b"object-src 'none'; "
                    b"base-uri 'self'; "
                    b"frame-ancestors 'none';",
                )
                if path.startswith("/api/"):
                    set_default(b"cache-control", b"no-store")

                state_dict = scope.get("state")
                rl_headers = (
                    state_dict.get("rate_limit_headers")
                    if isinstance(state_dict, dict)
                    else getattr(state_dict, "rate_limit_headers", None)
                )
                if isinstance(rl_headers, dict):
                    for k, v in rl_headers.items():
                        raw_headers.append((k.lower().encode("latin-1"), v.encode("latin-1")))

                message["headers"] = raw_headers
            await send(message)

        await self.app(scope, receive, send_with_headers)
