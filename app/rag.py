from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

ROOT_DIR = Path(__file__).resolve().parent.parent
PATTERNS_DIR = ROOT_DIR / "data" / "patterns"
LOCAL_INDEX_PATH = ROOT_DIR / "data" / "patterns_index.json"

_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "when", "where",
    "have", "has", "are", "was", "were", "can", "should", "will", "use", "used",
    "system", "design", "object", "objects", "class", "classes", "method", "methods",
    "an", "a", "to", "of", "in", "on", "or", "by", "as", "is", "be", "it",
}


def _tokenize(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return [t for t in tokens if len(t) > 1 and t not in _STOPWORDS]


@dataclass
class PatternDocument:
    slug: str
    name: str
    category: str
    intent: str
    when_to_use: str
    structure: str
    keywords: list[str] = field(default_factory=list)
    raw_text: str = ""

    def to_dict(self) -> dict:
        return {
            "slug": self.slug,
            "name": self.name,
            "category": self.category,
            "intent": self.intent,
            "when_to_use": self.when_to_use,
            "structure": self.structure,
            "keywords": self.keywords,
            "raw_text": self.raw_text,
        }


def parse_pattern_markdown(path: Path) -> PatternDocument:
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()

    name = path.stem.replace("_", " ").title()
    for line in lines:
        if line.startswith("# "):
            raw_title = line[2:].strip()
            name = re.sub(r"\s+Pattern$", "", raw_title, flags=re.IGNORECASE).strip()
            break

    sections: dict[str, list[str]] = {}
    current_section = "header"
    sections[current_section] = []
    for line in lines:
        if line.startswith("## "):
            current_section = line[3:].strip().lower()
            sections[current_section] = []
        else:
            sections.setdefault(current_section, []).append(line)

    def _sec(key: str) -> str:
        return "\n".join(sections.get(key, [])).strip()

    kw_text = _sec("keywords")
    keywords = [k.strip().lower() for k in re.split(r"[,\n]+", kw_text) if k.strip()]

    return PatternDocument(
        slug=path.stem,
        name=name,
        category=_sec("category") or "General",
        intent=_sec("intent"),
        when_to_use=_sec("when to use"),
        structure=_sec("structure"),
        keywords=keywords,
        raw_text=text,
    )


def load_pattern_documents(patterns_dir: Path = PATTERNS_DIR) -> list[PatternDocument]:
    if not patterns_dir.exists():
        return []
    return [parse_pattern_markdown(p) for p in sorted(patterns_dir.glob("*.md"))]


class PatternKnowledgeBase:
    """Pure-Python TF-IDF + keyword hybrid RAG over design pattern markdown documents."""

    def __init__(self, patterns_dir: Path = PATTERNS_DIR) -> None:
        self.patterns_dir = patterns_dir
        self.docs: list[PatternDocument] = load_pattern_documents(patterns_dir)
        self.idf: dict[str, float] = {}
        self.doc_vectors: list[dict[str, float]] = []
        self._build_local_index()

    def _build_local_index(self) -> None:
        if not self.docs:
            return

        doc_tokens: list[list[str]] = []
        df: dict[str, int] = {}
        for doc in self.docs:
            combined = (
                f"{doc.name} {doc.name} {doc.category} {doc.intent} "
                f"{doc.when_to_use} {' '.join(doc.keywords * 2)}"
            )
            tokens = _tokenize(combined)
            doc_tokens.append(tokens)
            for tok in set(tokens):
                df[tok] = df.get(tok, 0) + 1

        n_docs = len(self.docs)
        self.idf = {
            term: math.log((n_docs + 1) / (freq + 1)) + 1.0
            for term, freq in df.items()
        }

        vectors: list[dict[str, float]] = []
        for tokens in doc_tokens:
            counts: dict[str, int] = {}
            for tok in tokens:
                counts[tok] = counts.get(tok, 0) + 1
            vec = {
                tok: (1.0 + math.log(cnt)) * self.idf[tok]
                for tok, cnt in counts.items()
            }
            norm = math.sqrt(sum(v * v for v in vec.values()))
            if norm > 0:
                vec = {tok: val / norm for tok, val in vec.items()}
            vectors.append(vec)
        self.doc_vectors = vectors

    def save_local_index(self, index_path: Path = LOCAL_INDEX_PATH) -> Path:
        payload = {
            "count": len(self.docs),
            "patterns": [d.to_dict() for d in self.docs],
            "vocab_size": len(self.idf),
        }
        index_path.parent.mkdir(parents=True, exist_ok=True)
        index_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return index_path

    def retrieve(self, query: str, top_k: int = 4) -> list[tuple[PatternDocument, float]]:
        """Retrieve top_k matching design patterns for a requirement or code summary."""
        if not self.docs:
            return []
        return self._retrieve_local(query, top_k=top_k)

    def _retrieve_local(self, query: str, top_k: int) -> list[tuple[PatternDocument, float]]:
        query_lower = query.lower()
        q_tokens = _tokenize(query)
        counts: dict[str, int] = {}
        for tok in q_tokens:
            if tok in self.idf:
                counts[tok] = counts.get(tok, 0) + 1
        q_vec = {
            tok: (1.0 + math.log(cnt)) * self.idf[tok]
            for tok, cnt in counts.items()
        }
        q_norm = math.sqrt(sum(v * v for v in q_vec.values()))
        if q_norm > 0:
            q_vec = {tok: val / q_norm for tok, val in q_vec.items()}

        scores: list[tuple[PatternDocument, float]] = []
        for idx, doc in enumerate(self.docs):
            d_vec = self.doc_vectors[idx]
            cos_sim = (
                sum(q_val * d_vec.get(tok, 0.0) for tok, q_val in q_vec.items())
                if q_norm > 0
                else 0.0
            )
            kw_hits = sum(
                1 for kw in doc.keywords if re.search(rf"\b{re.escape(kw)}\b", query_lower)
            )
            name_hit = 0.25 if doc.name.lower() in query_lower else 0.0
            kw_boost = min(0.45, kw_hits * 0.12)
            total_score = round(min(0.99, cos_sim * 0.75 + kw_boost + name_hit), 4)
            scores.append((doc, total_score))

        scores.sort(key=lambda item: item[1], reverse=True)
        return scores[:top_k]


_kb_singleton: Optional[PatternKnowledgeBase] = None


def get_knowledge_base() -> PatternKnowledgeBase:
    global _kb_singleton
    if _kb_singleton is None:
        _kb_singleton = PatternKnowledgeBase()
    return _kb_singleton
