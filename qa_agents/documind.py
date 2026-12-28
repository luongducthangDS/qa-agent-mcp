"""DocuMind QA workflow: delegate domain analysis via MCP, retain evidence and blockers."""
from __future__ import annotations


def run(tools, files: list[str], report: str | None = None, baseline: str | None = None,
        arm: str = "pre_filter", junit: str | None = None) -> dict:
    result = {"project": "DocuMindAI"}
    if files:
        result["scope"] = tools.call("get_documind_scope", files=files)
    if report:
        result["quality"] = tools.call("get_documind_quality", report=report,
                                       baseline=baseline or "reports/eval_baseline.json", arm=arm, junit=junit)
    return result


def render(result: dict) -> str:
    out = ["# DocuMindAI — QA report", "", "Read-only analysis; suggested checks have not been executed."]
    if s := result.get("scope"):
        out += ["", "## Changes and checks", *[f"- `{f}`" for f in s["changed"]],
                "", f"Required: `{s['pytest_cmd']}` (full suite; scope is advisory)",
                f"Native scope suggestion: `{s['suggested_pytest_cmd']}`",
                f"Re-ingest required: {s['reingest']}"]
        for e in s["evals"]:
            out += [f"- {e['name']}: {e['reason']}", f"  `{e['cmd']}`"]
    if q := result.get("quality"):
        out += ["", f"## Evidence decision: {q['decision']}", q["notice"],
                f"Comparable reports: {q['comparable']}", "", *[f"- {b}" for b in q["blockers"]]]
        for label, source in q["sources"].items():
            out += [f"- {label}: `{source['path']}` (SHA256 `{source['sha256']}`)",
                    f"  index `{source['meta'].get('index')}`; git `{source['meta'].get('git_sha')}`"]
        if card := q["domain_scorecard"]:
            out += ["", "## DocuMind domain gate", card["metrics_table"]]
            for d in card["defects"]["defects"]:
                out += [f"- `{d['id']}` — {d['severity']}/{d['category']}: {d['question']}",
                        f"  Reproduce in DocuMindAI: `{d['repro']}`"]
                evidence = d.get("evidence", {})
                out += [f"  Gold rank baseline → report: {evidence.get('gold_rank')}",
                        "", "Observed answer excerpt (historical artifact):",
                        *[f"> {line}" for line in evidence.get("answer", "").splitlines()], ""]
            out += [f"- {w}" for w in card["warnings"]]
    return "\n".join(out)
