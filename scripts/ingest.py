#!/usr/bin/env python3
"""Index design pattern markdown references into the local pattern knowledge base."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.rag import PatternKnowledgeBase


def main() -> None:
    kb = PatternKnowledgeBase()
    local_path = kb.save_local_index()
    print(f"Indexed {len(kb.docs)} design patterns locally -> {local_path}")


if __name__ == "__main__":
    main()
