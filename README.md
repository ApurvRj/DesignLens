# DesignLens: AI Low-Level Design Visualizer

> An agentic AI tool that turns a requirement or existing code into a validated class diagram and design review — with interactive iterative refinement, version history, finalization, and multi-format export.

![status](https://img.shields.io/badge/status-active-brightgreen) ![python](https://img.shields.io/badge/python-3.11+-blue)

## Capabilities

- **Generate Mode:** Enter a system requirement (e.g., *"Design a multi-floor parking lot"*) and a LangGraph workflow extracts entities, maps relationships, retrieves matching design patterns via RAG, generates Mermaid class & sequence diagrams, validates syntax with an automatic repair loop, and runs a SOLID review + confidence gate.
- **Analyze Mode:** Paste Python or Java code; AST parsers (`ast` and `javalang`) extract the real classes, fields, methods, and relationships directly from code and surface SOLID & coupling violations with suggested refactors.
- **Iterate for Finalisation:** Refine any design through natural-language instructions (*"Add EVChargingSpot"*, *"Apply Observer pattern"*, *"Apply SOLID fixes"*) or live-edit the Mermaid source directly. Switch across version history (`v1`, `v2`, ...) and click **Finalize Design** when ready.
- **Download / Export:** Export the finalized design as vector **SVG (`.svg`)**, high-DPI **PNG (`.png`)**, **Mermaid (`.mmd`)**, a complete **Markdown LLD Spec (`.md`)**, or structured **JSON (`.json`)**.

## Project Structure

```
DesignLens/
├── app/
│   ├── api.py                  # FastAPI endpoints & static web host
│   ├── config.py               # Pydantic settings (.env)
│   ├── graph.py                # LangGraph workflows (Generate, Analyze, Iterate)
│   ├── llm.py                  # Gemini client + local deterministic fallback
│   ├── models.py               # Pydantic data schemas
│   ├── rag.py                  # Local TF-IDF + keyword pattern knowledge base RAG
│   ├── session_store.py        # Session & version history manager
│   ├── nodes/                  # extract, map_relationships, patterns, generate, validate, repair, review, iterate
│   ├── parsers/                # python_parser.py (ast), java_parser.py (javalang)
│   └── prompts/                # LLM prompt templates
├── data/
│   ├── patterns/               # 11 design pattern reference documents for RAG
│   └── samples/                # Preset requirements & Python/Java violation samples
├── eval/
│   ├── cases.jsonl             # Benchmark LLD cases
│   └── run_eval.py             # Evaluation metrics script
├── scripts/
│   └── ingest.py               # Build local pattern index
├── tests/                      # Pytest unit & API integration tests
├── web/                        # Interactive UI + local Mermaid renderer
├── .env.example
├── requirements.txt
└── README.md
```

## Getting Started

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env            # Optional: set GEMINI_API_KEY
python scripts/ingest.py        # Index design pattern references
uvicorn app.api:app --reload    # Open http://127.0.0.1:8000
```

> **Works out of the box:** If `GEMINI_API_KEY` is left blank, DesignLens automatically runs using its local TF-IDF pattern RAG, deterministic requirement/iteration engine, and real Python/Java AST parsers.

## Running Tests & Evaluation

```bash
pytest
python eval/run_eval.py
```
