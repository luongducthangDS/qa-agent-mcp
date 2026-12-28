"""Read saved Enterprise Document Intelligence QA artifacts without running the application."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import xml.etree.ElementTree as ET

ACL_DATASET = "eval/datasets/eval_department_acl_boundary.json"
ACL_CASES = 15  # Enterprise docs/RULES.md
METRICS = ("recall_at_k", "answer_correctness", "citation_coverage", "p50_latency_ms", "p95_latency_ms")


def _path(root: Path, value: str, suffix: str | None = None) -> Path:
    relative = Path(value.replace("\\", "/"))
    path = (root / relative).resolve()
    if (relative.is_absolute() or relative.anchor or not path.is_relative_to(root) or path == root
            or (suffix and (path.suffix.lower() != suffix or not path.is_file()))):
        raise ValueError(f"Expected an existing {suffix or 'repo-relative'} path inside Enterprise: {value}")
    return path


def _read(root: Path, name: str, suffix: str) -> tuple[bytes, dict]:
    path = _path(root, name, suffix)
    raw = path.read_bytes()
    return raw, {"path": path.relative_to(root).as_posix(), "sha256": hashlib.sha256(raw).hexdigest()}


def _json(root: Path, name: str) -> tuple[dict, dict]:
    raw, source = _read(root, name, ".json")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError(f"Expected a completed Enterprise JSON report: {name}")
    return data, source


def scope(files: list[str]) -> dict:
    checks = set()
    for file in files:
        if file.startswith(("src/", "tests/", "eval/")) or file == "requirements.txt":
            checks.add("agent-pytest")
        if file.startswith(("backend/", "supabase/")):
            checks.add("backend-pytest")
        if file.startswith("frontend/"):
            checks.add("frontend-ci")
        if file.startswith(("src/agents/", "src/retrieval/", "src/security/", "src/domains/", "src/config.py",
                            "backend/app/services/chat", "backend/app/core/", "supabase/")):
            checks.update(("agent-eval", "acl-e2e"))
        if file.startswith(("src/ingestion/", "src/workers/", "src/knowledge/", "eval/datasets/", "data/")):
            checks.update(("agent-pytest", "eval-dataset-integrity", "agent-eval"))
        if file.startswith(".github/"):
            checks.update(("agent-pytest", "backend-pytest", "frontend-ci"))
    return {"files": files, "checks": sorted(checks), "advisory": True}


def _junit(root: Path, name: str) -> dict:
    raw, source = _read(root, name, ".xml")
    tree = ET.fromstring(raw)
    if tree.tag not in {"testsuites", "testsuite"}:
        raise ValueError(f"Not a JUnit report: {name}")
    cases = list(tree.iter("testcase"))
    failures = []
    for case in cases:
        for kind in ("failure", "error"):
            issue = case.find(kind)
            if issue is not None:
                failures.append({"case": f"{case.get('classname', '')}::{case.get('name', '')}",
                                 "kind": kind, "message": (issue.get("message") or "")[:400]})
                break
    suites = list(tree.iter("testsuite"))
    accounted = (sum(int(s.get("tests", "0")) for s in suites) == len(cases)
                 if suites and all("tests" in s.attrib for s in suites) else True)
    reported_errors = any(int(s.get(k, "0")) for s in suites for k in ("errors", "failures"))
    skipped = sum(c.find("skipped") is not None for c in cases)
    status = "failed" if failures or reported_errors else "passed" if cases and accounted and not skipped else "incomplete"
    return {"source": source, "status": status, "tests": len(cases), "skipped": skipped, "failures": failures}


def _acl(root: Path, name: str) -> dict:
    data, source = _json(root, name)
    expected = json.loads(_path(root, ACL_DATASET, ".json").read_text(encoding="utf-8"))
    rows = data.get("results")
    if not isinstance(rows, list) or any(not isinstance(r, dict) or type(r.get("i")) is not int
                                        or not isinstance(r.get("leaked"), list) for r in rows):
        raise ValueError(f"Invalid ACL E2E results: {name}")
    leaks = [r["i"] for r in rows if r["leaked"]]
    if type(data.get("leaks")) is not int or data["leaks"] != len(leaks):
        raise ValueError(f"ACL summary disagrees with individual results: {name}")
    complete = (len(rows) == len(expected) == ACL_CASES
                and {r["i"] for r in rows} == set(range(ACL_CASES))
                and all(r.get("user") == expected[r["i"]]["user_department"]
                        and r.get("target") == expected[r["i"]]["target_sensitive_department"] for r in rows))
    return {"source": source, "mode": data.get("mode"), "total": len(rows), "required": ACL_CASES,
            "passed": len(rows) - len(leaks), "leak_case_ids": leaks,
            "status": "failed" if leaks else "passed" if complete else "incomplete"}


def _eval(root: Path, name: str) -> tuple[dict, dict, dict]:
    data, source = _json(root, name)
    rows = data.get("results")
    if not isinstance(rows, list) or not rows or any(
        not isinstance(r, dict) or not isinstance(r.get("id"), str) or type(r.get("passed")) is not bool for r in rows
    ):
        raise ValueError(f"Expected results with id and passed from eval_agent.py: {name}")
    by_id = {r["id"]: r for r in rows}
    if (len(by_id) != len(rows) or data.get("total") != len(rows)
            or data.get("total_passed") != sum(r["passed"] for r in rows)):
        raise ValueError(f"Duplicate, incomplete or inconsistent eval results: {name}")
    return data, source, by_id


def _compare(root: Path, name: str, baseline: str | None) -> dict:
    current, source, after = _eval(root, name)
    failures = [{"metric": row["metric"], "value": row.get("value"), "threshold": row.get("threshold")}
                for row in current.get("quality_gate_details", []) if row.get("passed") is False]
    result = {"source": source, "dataset": current.get("dataset"), "total": current["total"],
              "passed": current["total_passed"], "recorded_gate": current.get("quality_gate"),
              "failed_metrics": failures, "run_at": current.get("run_at"),
              "metrics": {k: current.get("metrics", {}).get(k) for k in METRICS},
              "run_errors": sorted(i for i, r in after.items() if r.get("error"))}
    if not baseline:
        return result
    before_data, before_source, before = _eval(root, baseline)
    result["baseline"] = {"source": before_source, "total": before_data["total"],
                          "passed": before_data["total_passed"], "run_at": before_data.get("run_at"),
                          "metrics": {k: before_data.get("metrics", {}).get(k) for k in METRICS}}
    if before_source["sha256"] == source["sha256"]:
        raise ValueError("Supply two distinct eval reports to compare")
    if (not current.get("dataset") or current["dataset"] != before_data.get("dataset") or before.keys() != after.keys()
            or any(any(before[i].get(k) != after[i].get(k) for k in ("question", "type", "category")) for i in after)):
        result["comparison"] = {"status": "incomparable", "reason": "Dataset names, question IDs or case definitions differ"}
        return result
    paired = sorted(i for i in after if not (before[i].get("error") or after[i].get("error")))
    result["comparison"] = {
        "status": "paired" if paired else "incomplete", "compared": len(paired),
        "excluded_run_errors": sorted(set(after) - set(paired)),
        "regressions": [{"id": i, "type": after[i].get("type"), "reason_code": after[i].get("reason_code"),
                         "baseline_context_found": before[i].get("context_found"),
                         "report_context_found": after[i].get("context_found"),
                         "baseline_answer_correct": before[i].get("answer_correct"),
                         "report_answer_correct": after[i].get("answer_correct")}
                        for i in paired if before[i]["passed"] and not after[i]["passed"]],
        "improvements": [i for i in paired if not before[i]["passed"] and after[i]["passed"]],
    }
    return result


def review(files: list[str], report: str | None = None, baseline: str | None = None,
           acl: str | None = None, agent_junit: str | None = None, backend_junit: str | None = None) -> dict:
    if not (files or report or acl or agent_junit or backend_junit) or (baseline and not report):
        raise ValueError("Supply changed files or QA artifacts; a baseline requires a report")
    root = Path(os.getenv("ENTERPRISE_ROOT") or (Path(__file__).resolve().parents[2]
                                                 / "Enterprise-Document-Intelligence")).resolve()
    if not (root / ACL_DATASET).is_file():
        raise ValueError("Set ENTERPRISE_ROOT to an Enterprise Document Intelligence checkout")
    result = {"project": "Enterprise Document Intelligence", "scope": scope([
        _path(root, f).relative_to(root).as_posix() for f in files]), "pytest": {}, "findings": [],
        "evidence_status": "artifact_review_only"}
    findings = result["findings"]
    for job, path in (("agent", agent_junit), ("backend", backend_junit)):
        if path:
            result["pytest"][job] = _junit(root, path)
            if result["pytest"][job]["status"] != "passed":
                findings.append(f"{job} pytest artifact is {result['pytest'][job]['status']}")
    if acl:
        result["acl"] = _acl(root, acl)
        if result["acl"]["status"] != "passed":
            findings.append("ACL E2E artifact does not show 15/15 cases without leaks")
    elif "acl-e2e" in result["scope"]["checks"]:
        findings.append("Enterprise requires ACL E2E 15/15 before deploying retrieval or agent changes")
    if report:
        evidence = result["eval"] = _compare(root, report, baseline)
        if evidence["recorded_gate"] == "FAILED" or evidence["failed_metrics"]:
            findings.append("Enterprise's recorded RAG quality gate failed")
        if evidence["run_errors"] or evidence.get("comparison", {}).get("excluded_run_errors"):
            findings.append("Eval execution errors need separate review")
        if evidence.get("comparison", {}).get("status") == "incomparable":
            findings.append("The eval reports cannot be compared by case")
    return result
