import os
import sys
from pathlib import Path
from urllib.parse import parse_qsl, urlencode

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

os.environ.setdefault("LANGCHAIN_TRACING_V2", "false")

from app.api import app as fastapi_app


class _VercelRewriteASGI:
    """Restore original /api/* path when Vercel rewrites /api/(.*) -> /api/index?__vpath=/api/$1."""

    def __init__(self, asgi_app) -> None:
        self.asgi_app = asgi_app

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") == "http":
            qs_raw = scope.get("query_string", b"").decode("latin-1")
            pairs = parse_qsl(qs_raw, keep_blank_values=True)
            vpath = None
            remaining = []
            for k, v in pairs:
                if k == "__vpath" and v.startswith("/"):
                    vpath = v
                else:
                    remaining.append((k, v))

            if vpath is None and scope.get("path") in ("/api/index", "/index"):
                headers = {k.lower(): v for k, v in scope.get("headers", [])}
                for hdr in (b"x-vercel-original-path", b"x-matched-path", b"x-rewrite-url"):
                    raw_val = headers.get(hdr)
                    if raw_val:
                        candidate = raw_val.decode("latin-1").split("?", 1)[0]
                        if candidate.startswith("/api/") and candidate != "/api/index":
                            vpath = candidate
                            break

            if vpath is not None:
                scope = dict(scope)
                scope["path"] = vpath
                scope["raw_path"] = vpath.encode("latin-1")
                scope["query_string"] = urlencode(remaining).encode("latin-1")

        await self.asgi_app(scope, receive, send)


app = _VercelRewriteASGI(fastapi_app)

__all__ = ["app"]
