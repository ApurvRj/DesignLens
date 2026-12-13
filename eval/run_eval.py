#!/usr/bin/env python3
"""Run DesignLens evaluation across LLD generation cases and AST violation samples."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.graph import run_analyze, run_generate


def main() -> None:
    cases_path = ROOT / "eval" / "cases.jsonl"
    cases = [json.loads(line) for line in cases_path.read_text(encoding="utf-8").splitlines() if line.strip()]

    valid_first = 0
    valid_after_repair = 0
    recalls: list[float] = []
    pattern_hits = 0
    pattern_total = 0
    review_flags_correct = 0
    review_cases = 0
    latencies: list[float] = []

    for case in cases:
        t0 = time.perf_counter()
        res = run_generate(case["requirement"], include_sequence=False)
        elapsed = time.perf_counter() - t0
        latencies.append(elapsed)

        is_valid = bool(res.get("diagram_valid", False))
        repairs = int(res.get("repairs_needed", 0))
        if is_valid and repairs == 0:
            valid_first += 1
        if is_valid:
            valid_after_repair += 1

        got_names = {e.name for e in res.get("entities", [])}
        expected = set(case.get("expected_entities", []))
        if expected:
            recalls.append(len(got_names & expected) / len(expected))

        got_patterns = {p.name for p in res.get("patterns", [])}
        expected_pats = set(case.get("expected_patterns", []))
        if expected_pats:
            pattern_total += 1
            if got_patterns & expected_pats:
                pattern_hits += 1

        if case.get("expect_human_review"):
            review_cases += 1
            if res.get("needs_human_review"):
                review_flags_correct += 1

    # Analyze mode planted-violation checks
    samples_dir = ROOT / "data" / "samples"
    analyze_samples = [
        ("parking_lot_violation.py", "python", {"SRP", "OCP", "ISP"}),
        ("order_service_violation.java", "java", {"DIP", "OCP"}),
    ]
    solid_detected = 0
    solid_expected_total = 0
    for fname, lang, expected_principles in analyze_samples:
        code = (samples_dir / fname).read_text(encoding="utf-8")
        res = run_analyze(code, language=lang)
        found = {f.principle for f in res.get("solid_findings", [])}
        solid_expected_total += len(expected_principles)
        solid_detected += len(found & expected_principles)

    n = len(cases)
    avg_recall = (sum(recalls) / len(recalls) * 100) if recalls else 0.0
    avg_lat = sum(latencies) / n if n else 0.0

    print("=== DesignLens Evaluation Report ===")
    print(f"Generate cases: {n}")
    print(f"Mermaid valid on first attempt: {valid_first} / {n}")
    print(f"Mermaid valid after repair loop: {valid_after_repair} / {n}")
    print(f"Entity recall vs. reference: {avg_recall:.1f}%")
    print(f"Appropriate design pattern chosen: {pattern_hits} / {pattern_total}")
    print(f"Planted SOLID violations detected (Analyze): {solid_detected} / {solid_expected_total}")
    print(f"Flagged for human review (ambiguous): {review_flags_correct} / {review_cases}")
    print(f"Avg. generation time: {avg_lat:.4f} s")


if __name__ == "__main__":
    main()
