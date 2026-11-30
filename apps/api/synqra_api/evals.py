"""Offline evaluation harness: run the case set against available models and score deterministic checks.
Results inform routing quality scores in config/models.yaml — change weights only after reviewing them."""

import argparse
import asyncio
import json
import re
import time
from pathlib import Path
from typing import Any

import yaml

from .config import API_ROOT
from .providers import ChatMessage, GenerateRequest, ProviderError, get_registry


def grade(case: dict[str, Any], text: str) -> tuple[bool, list[str]]:
    issues = []
    for needle in case.get("must_include", []):
        if needle.lower() not in text.lower():
            issues.append(f"missing {needle!r}")
    for pattern in case.get("must_match", []):
        if not re.search(pattern, text):
            issues.append(f"no match for /{pattern}/")
    if "max_chars" in case and len(text) > int(case["max_chars"]):
        issues.append(f"too long ({len(text)} > {case['max_chars']})")
    return not issues, issues


async def run(model_ids: list[str] | None, cases: list[dict[str, Any]]) -> dict[str, Any]:
    registry = get_registry()
    models = [m for m in registry.available() if not model_ids or m.id in model_ids]
    report: dict[str, Any] = {"models": {}, "cases": len(cases)}
    for m in models:
        rows: list[dict[str, Any]] = []
        by_intent: dict[str, list[bool]] = {}
        for case in cases:
            started, text, err = time.monotonic(), "", None
            try:
                async for chunk in registry.provider_for(m).stream(
                    GenerateRequest(model_id=m.id, messages=[ChatMessage("user", case["prompt"])], max_tokens=512)
                ):
                    text += chunk.text
            except ProviderError as exc:
                err = exc.message
            ok, issues = (False, [err]) if err else grade(case, text)
            rows.append(
                {
                    "case": case["id"],
                    "intent": case["intent"],
                    "pass": ok,
                    "issues": issues,
                    "latency_ms": int((time.monotonic() - started) * 1000),
                }
            )
            by_intent.setdefault(case["intent"], []).append(ok)
        report["models"][m.id] = {
            "pass_rate": round(sum(r["pass"] for r in rows) / max(1, len(rows)), 3),
            "by_intent": {k: round(sum(v) / len(v), 3) for k, v in by_intent.items()},
            "results": rows,
        }
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description="SYNQRA offline model evaluation")
    ap.add_argument("--models", help="comma-separated model IDs (default: all available)")
    ap.add_argument("--cases", default=str(API_ROOT / "config" / "evals.yaml"))
    ap.add_argument("--out", help="write JSON results here")
    args = ap.parse_args()
    cases = yaml.safe_load(Path(args.cases).read_text())["cases"]
    report = asyncio.run(run(args.models.split(",") if args.models else None, cases))
    for mid, r in report["models"].items():
        print(f"{mid:32} pass {r['pass_rate']:.0%}  " + "  ".join(f"{k}:{v:.0%}" for k, v in r["by_intent"].items()))
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
