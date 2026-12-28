"""Read-only bridge to DocuMind's domain QA; never imports its application/vector store.

Run the existing stdlib-only QA modules in a child process, keeping MCP 1.x (DocuMind)
and MCP 2.x (this project) out of each other's environments.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET


_BRIDGE = """
import json, sys
payload = json.load(sys.stdin)
sys.path.insert(0, payload.pop('root'))
if payload.pop('operation') == 'scope':
    from src.qa.regression_scope import regression_scope
    result = regression_scope(payload['files'])
else:
    from src.qa.release import release_scorecard
    result = release_scorecard(payload['new'], payload['base'], payload['arm'], payload['tests_passed'])
print(json.dumps(result, ensure_ascii=False))
"""


def root() -> Path:
    default = Path(__file__).resolve().parents[2] / "DocuMindAI"
    repo = Path(os.getenv("DOCUMIND_ROOT") or default).resolve()
    for name in ("src/qa/release.py", "src/qa/regression_scope.py", "eval/ci_gate.py"):
        if not (repo / name).is_file():
            raise ValueError("DOCUMIND_ROOT must point to a DocuMindAI checkout with src/qa and eval/ci_gate.py")
    return repo


def _path(repo: Path, name: str, suffix: str | None = None) -> Path:
    p = (repo / name.replace("\\", "/")).resolve()
    if not p.is_relative_to(repo) or p == repo or (suffix and p.suffix.lower() != suffix):
        raise ValueError(f"Expected a {suffix or 'file'} path inside DocuMindAI: {name}")
    return p


def _run(repo: Path, operation: str, **payload) -> dict:
    proc = subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", "-c", _BRIDGE], cwd=repo,
        input=json.dumps({"root": str(repo), "operation": operation, **payload}),
        capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    if proc.returncode:
        raise ValueError(f"DocuMind QA failed: {proc.stderr[-2000:]}")
    return json.loads(proc.stdout)


def scope(files: list[str]) -> dict:
    repo = root()
    if not files:
        raise ValueError("Provide the changed DocuMindAI files; an empty scope is not evidence of safety")
    files = [_path(repo, f).relative_to(repo).as_posix() for f in files]
    result = _run(repo, "scope", files=files)
    # Advisory until independently validated on DocuMind. Preserve the native suggestions.
    result["suggested_pytest_cmd"] = result["pytest_cmd"]
    result["pytest_cmd"] = "pytest -q"
    result["run_all_tests"] = True
    result["advisory_only"] = True
    result["reasons"].append("qa-agent-mcp: keep the full pytest suite; scope is advisory")
    if any(f.startswith(("src/rag/", "data/compliance/", "data/tables/")) for f in files):
        if not any(e["name"] == "e2e" for e in result["evals"]):
            result["evals"].append({"name": "e2e", "reason": "RAG/calculation/table changes can affect the final answer",
                                    "cmd": "python eval/temporal_eval.py --gold data/eval/legal_qa_200.json "
                                           "--arms pre_filter --output reports/eval_e2e_pr.json"})
    return result


def _report(repo: Path, name: str, arm: str) -> tuple[dict, dict]:
    path = _path(repo, name, ".json")
    raw = path.read_bytes()
    data = json.loads(raw)
    if not isinstance(data, dict) or not all(k in data for k in ("meta", "rows", "summary")):
        raise ValueError(f"Not a temporal_eval report: {name}")
    rows = data["rows"]
    ids = [r["id"] for r in rows]
    if not rows or len(set(ids)) != len(ids) or data["meta"].get("n_questions") != len(rows):
        raise ValueError(f"Empty, duplicate or incomplete question rows: {name}")
    if arm not in data["summary"].get("overall", {}) or any(arm not in r["arms"] for r in rows):
        raise ValueError(f"Missing arm {arm}: {name}")
    metrics = data["summary"]["overall"][arm]
    required = ("recall_at_1", "recall_at_5", "recall_at_8", "mrr", "context_clean")
    if any(not isinstance(metrics.get(k), (int, float)) or not 0 <= metrics[k] <= 1 for k in required):
        raise ValueError(f"Missing or invalid retrieval metrics: {name}")
    if not isinstance(data["meta"].get("retrieval_only"), bool):
        raise ValueError(f"Missing retrieval_only mode: {name}")
    if not data["meta"]["retrieval_only"]:
        if not isinstance(metrics.get("answer_accuracy"), (int, float)):
            raise ValueError(f"Missing answer_accuracy for end-to-end report: {name}")
        if any(not isinstance((r["arms"][arm].get("score") or {}).get("correct"), bool) for r in rows):
            raise ValueError(f"Missing answer scores for end-to-end report: {name}")
    return data, {"path": path.relative_to(repo).as_posix(), "sha256": hashlib.sha256(raw).hexdigest(),
                  "meta": data["meta"]}


def _pytest(repo: Path, junit: str | None) -> dict:
    if not junit:
        return {"passed": None, "reason": "No pytest JUnit report supplied"}
    path = _path(repo, junit, ".xml")
    raw = path.read_bytes()
    tree = ET.fromstring(raw)
    cases = list(tree.iter("testcase"))
    failures = len(list(tree.iter("failure"))) + len(list(tree.iter("error")))
    skipped = len(list(tree.iter("skipped")))
    return {"passed": bool(cases) and not failures and not skipped, "tests": len(cases),
            "failed_or_errors": failures, "skipped": skipped,
            "path": path.relative_to(repo).as_posix(), "sha256": hashlib.sha256(raw).hexdigest()}


def quality(report: str, baseline: str, arm: str = "pre_filter", junit: str | None = None) -> dict:
    repo = root()
    if _path(repo, report) == _path(repo, baseline):
        raise ValueError("Report and baseline must be different files; self-comparison is not a regression check")
    new, new_source = _report(repo, report, arm)
    base, base_source = _report(repo, baseline, arm)
    blockers = []
    for key in ("gold_set", "n_questions", "retrieval_only", "index", "reranker_active", "embed_cache"):
        if new["meta"].get(key) != base["meta"].get(key):
            blockers.append(f"Report/baseline differ in {key}; choose a comparable baseline")
    if {r["id"] for r in new["rows"]} != {r["id"] for r in base["rows"]}:
        blockers.append("Report/baseline question IDs differ")
    if not new["meta"].get("index") or not new["meta"].get("git_sha"):
        blockers.append("Report lacks index or git provenance")
    if base["meta"].get("n_degraded"):
        blockers.append("Baseline contains degraded measurements")
    comparable = not blockers
    tests = _pytest(repo, junit)
    card = _run(repo, "quality", new=new, base=base, arm=arm, tests_passed=tests["passed"]) if comparable else None
    if card:
        blockers.extend(card["blockers"])
    if tests["passed"] is not True:
        blockers.append("Fresh passing pytest evidence is required; skipped/empty runs do not qualify")
    revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True,
                              text=True, encoding="utf-8", timeout=10)
    head = revision.stdout.strip() if revision.returncode == 0 else ""
    report_sha = new["meta"].get("git_sha") or ""
    if not head or len(report_sha) < 7 or not head.startswith(report_sha) or report_sha.endswith("-dirty"):
        blockers.append("Report is historical or has no clean match to the current DocuMind commit; rerun eval")
    dirty = subprocess.run(["git", "status", "--porcelain", "--", "src", "tests", "eval", "data",
                            "requirements*.txt", "pytest.ini", "pyproject.toml", ".github"],
                           cwd=repo, capture_output=True, text=True, encoding="utf-8", timeout=10)
    if dirty.returncode or dirty.stdout.strip():
        blockers.append("DocuMind code/data has uncommitted changes or its status could not be checked")
    return {"project": "DocuMindAI", "decision": "NO-GO" if blockers else "GO", "blockers": blockers,
            "comparable": comparable, "domain_scorecard": card, "pytest": tests,
            "sources": {"report": new_source, "baseline": base_source}, "current_sha": head,
            "notice": "Analyzed saved reports only; no eval, pytest, LLM, API or deployment was run"}
