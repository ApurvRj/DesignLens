# DesignLens — Architecture & Execution Flow (`flow.md`)

DesignLens turns natural-language requirements, Mermaid class diagrams, or Python/Java source code into validated UML diagrams, RAG-backed design pattern justifications, and SOLID reviews—with iterative versioned refinement, finalization, and multi-format export.

---

## 1. High-Level System Architecture

```mermaid
flowchart LR
    subgraph Input["User Input Modes"]
        A1["AI Prompt<br/>(POST /api/generate)"]
        A2["Mermaid Text<br/>(POST /api/from-text)"]
        A3["Python / Java Code<br/>(POST /api/analyze)"]
        A4["Iteration Instruction<br/>(POST /api/iterate)"]
    end

    subgraph LangGraph["LangGraph Orchestration (app/graph.py)"]
        E["extract_entities_node"]
        M["map_relationships_node"]
        AST["_ast_parse_node<br/>(ast / javalang)"]
        IT["iterate_design_node"]
        P["select_patterns_node<br/>(Local TF-IDF RAG)"]
        G["generate_mermaid_node"]
        V["validate_mermaid_node"]
        R["repair_mermaid_node<br/>(up to MAX_REPAIR_ATTEMPTS)"]
        REV["review_design_node<br/>(SOLID + Confidence Gate)"]
    end

    subgraph Storage["Session & Export"]
        SS["SessionStore<br/>(v1 .. vN, Draft / Finalized)"]
        EX["Export Engine<br/>(SVG, PNG, .mmd, .md, .json)"]
    end

    A1 --> E --> M --> P
    A2 --> IT --> P
    A3 --> AST --> P
    A4 --> IT --> P
    P --> G --> V
    V -- "invalid & repairs < max" --> R --> V
    V -- "valid or max repairs" --> REV
    REV --> SS --> EX
```

---

## 2. Three LangGraph Workflows (`app/graph.py`)

DesignLens compiles three `StateGraph` pipelines over a shared `DesignGraphState`:

### A. Generate Flow (`generate_graph`)
1. **`extract` (`app/nodes/extract.py`):**
   - Calls Gemini (`DesignLLMClient.generate_json`) when `GEMINI_API_KEY` is configured and reachable.
   - Falls back cleanly to curated domain blueprints (`local_blueprint_for_requirement`) or the heuristic noun extractor (`local_extract_generic`) when running offline or if an API error occurs.
   - Records requirement ambiguities (e.g., very short prompts under 4 words) in `review_reasons`.
2. **`map_relationships` (`app/nodes/map_relationships.py`):**
   - Maps `inheritance`, `realization`, `composition`, `aggregation`, `association`, and `dependency` edges with cardinalities (`"1"`, `"0..*"`, `"1..*"`).
3. **`select_patterns` (`app/nodes/patterns.py`):**
   - Queries `PatternKnowledgeBase` (`app/rag.py`) using a TF-IDF + keyword hybrid score across the 11 pattern markdown docs in `data/patterns/`.
   - Identifies concrete participant classes and generates pattern justifications.
4. **`generate_mermaid` (`app/nodes/generate.py`):**
   - Emits Mermaid `classDiagram` syntax (converting generics like `List<T>` to Mermaid-safe `List~T~` and mapping UML arrowheads).
   - Optionally generates a companion `sequenceDiagram` showing the primary runtime call flow.
5. **`validate` ↔ `repair` Loop (`app/nodes/validate.py`, `app/nodes/repair.py`):**
   - Checks header, balanced braces, valid relationship operators, unbalanced method parentheses, markdown fences, and stray `<T>` generic syntax.
   - If invalid and `repairs_needed < MAX_REPAIR_ATTEMPTS` (default `3`), routes to `repair_mermaid_node` (which applies Gemini repair on pass 1 if enabled, followed by deterministic syntax repair) and re-validates.
6. **`review` (`app/nodes/review.py`):**
   - Evaluates SOLID & coupling rules (`SRP`, `OCP`, `ISP`, `DIP`, `Coupling`), blends in Gemini review insights when live, computes `confidence` (`0.10`–`0.99`), and sets `needs_human_review = confidence < CONFIDENCE_THRESHOLD or not diagram_valid`.

### B. Analyze Flow (`analyze_graph`)
1. **`ast_parse` (`app/parsers/python_parser.py`, `app/parsers/java_parser.py`):**
   - Detects Python vs. Java (`detect_language`) and parses real ASTs using stdlib `ast` (Python) or `javalang` (Java).
   - Extracts classes, interfaces (`Protocol` / pure `ABC` / `interface`), abstract classes, enums, visibility (`+`, `-`, `#`, `~`), fields, methods, inheritance/realization, composition (internal `new` / instantiation), and aggregation/dependency.
   - Captures AST-level SOLID smells (`SRP` mixed concerns, `OCP` type-switching conditionals, `DIP` concrete infrastructure instantiation, `ISP` fat interfaces).
2. Continues into `select_patterns` → `generate_mermaid` → `validate`/`repair` → `review`.

### C. Iterate & Text-to-Diagram Flow (`iterate_graph`)
Used by both `POST /api/iterate` and `POST /api/from-text`:
1. **`iterate` (`app/nodes/iterate.py`):**
   - **Manual Mermaid text (`mermaid_override`):** Parses Mermaid `classDiagram` text (`parse_mermaid_to_model`) back into `EntitySpec` and `RelationshipSpec`.
   - **Auto-Fix SOLID (`apply_solid_fixes=True` or `"fix solid"`):** Refactors SRP god classes into dedicated repositories/notifiers/reporters, extracts `Strategy` interfaces for OCP branching, inverts concrete DIP dependencies behind interfaces, and splits fat ISP interfaces.
   - **Natural-language prompt:** Uses Gemini when live, or deterministic instruction parsing (`add class/interface/enum`, `remove`, `rename A to B`, `connect A to B`, `add field ... to ...`, `add method ... to ...`, `apply <Pattern> pattern`).
2. Re-runs `select_patterns` → `generate_mermaid` → `validate`/`repair` → `review`, and appends a new immutable version (`v2`, `v3`, …) in `SessionStore`.

---

## 3. Validate-and-Repair State Machine

```mermaid
stateDiagram-v2
    [*] --> GenerateMermaid
    GenerateMermaid --> ValidateSyntax
    ValidateSyntax --> ReviewDesign: valid == true
    ValidateSyntax --> RepairMermaid: valid == false && repairs < max
    ValidateSyntax --> ReviewDesign: valid == false && repairs >= max
    RepairMermaid --> ValidateSyntax: repairs += 1
    ReviewDesign --> [*]: Confidence Gate Applied
```

---

## 4. Iterative Lifecycle, Finalisation & Export

```mermaid
sequenceDiagram
    actor User
    participant UI as Web Studio (web/)
    participant API as FastAPI (app/api.py)
    participant Graph as LangGraph Pipelines
    participant Store as SessionStore

    User->>UI: Enter AI Prompt, Mermaid Text, or Code
    UI->>API: POST /api/generate | /api/from-text | /api/analyze
    API->>Graph: Invoke workflow
    Graph-->>API: Entities, Mermaid, Patterns, SOLID, Confidence
    API->>Store: Save v1 (status = draft)
    API-->>UI: DesignResponse (v1)

    loop Until Satisfied
        User->>UI: Refine via Prompt, Quick-Chip, or Mermaid Editor
        UI->>API: POST /api/iterate
        API->>Graph: Run iterate_graph
        Graph-->>API: Updated model + re-validated Mermaid + SOLID review
        API->>Store: Append vN (status = draft)
        API-->>UI: DesignResponse (vN)
    end

    User->>UI: Click "Finalize Design"
    UI->>API: POST /api/finalize (finalized = true)
    API->>Store: Mark session finalized
    API-->>UI: DesignResponse (status = finalized)

    User->>UI: Click "Export LLD"
    alt Vector / Raster Image
        UI->>UI: Serialize SVG or render 2x PNG via Canvas
    else Spec / Source / Model
        UI->>API: GET /api/export/{session_id}?format=mmd|md|json
        API-->>UI: Downloadable attachment
    end
```

---

## 5. Key Design Decisions

| Decision | Why | Where |
|---|---|---|
| **AST parsing for Analyze mode** | Prevents hallucinated classes/edges by extracting real structure from Python `ast` and Java `javalang`. | `app/parsers/` |
| **Mermaid as canonical DSL** | Plain text, diff-friendly, validatable before rendering, and exportable to SVG/PNG/Markdown. | `app/nodes/generate.py`, `app/nodes/validate.py` |
| **Zero-DB local pattern RAG** | TF-IDF + keyword hybrid retrieval over `data/patterns/*.md` works locally with zero external database setup. | `app/rag.py`, `scripts/ingest.py` |
| **Confidence gate** | Flags underspecified, repaired, or disconnected designs (`confidence < 0.72`) with `needs_human_review: true`. | `app/nodes/review.py` |
| **25s LLM timeout + fallback** | Ensures transient Gemini API latency or outages never hang the studio UI. | `app/llm.py` |

---

## 6. API Endpoints Reference (`app/api.py`)

| Method & Path | Purpose |
|---|---|
| `GET /api/health` | Reports server health, whether `GEMINI_API_KEY` is configured (`live_llm`), and indexed pattern count. |
| `GET /api/samples` | Returns preset requirements and Python/Java violation code samples from `data/samples/`. |
| `POST /api/generate` | Runs `generate_graph` from a natural-language requirement and creates `v1`. |
| `POST /api/from-text` | Parses Mermaid `classDiagram` text via `iterate_graph` and creates `v1`. |
| `POST /api/analyze` | Parses Python or Java code via AST (`analyze_graph`) and creates `v1`. |
| `POST /api/iterate` | Applies prompt instructions, SOLID auto-fixes, or manual Mermaid edits to create `vN`. |
| `POST /api/validate` | Validates Mermaid `classDiagram` syntax without modifying session state. |
| `POST /api/finalize` | Toggles session status between `draft` and `finalized`. |
| `GET /api/sessions/{id}` | Fetches the session (or a specific `?version=N` snapshot). |
| `GET /api/export/{id}` | Downloads `.mmd`, `.md`, or `.json` artifacts (`Content-Disposition: attachment`). |
