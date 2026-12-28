import json

import pytest

from qa_agents.client import MCPTools
from qa_agents.enterprise import render
from qa_mcp.enterprise import ACL_DATASET, review


def write(root, name, content):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content) if not isinstance(content, str) else content, encoding="utf-8")


@pytest.fixture
def enterprise(tmp_path, monkeypatch):
    monkeypatch.setenv("ENTERPRISE_ROOT", str(tmp_path))
    write(tmp_path, ACL_DATASET, [{"user_department": "HR", "target_sensitive_department": "PRODUCT"}] * 15)
    return tmp_path


def acl_rows():
    return [{"i": i, "user": "HR", "target": "PRODUCT", "leaked": []} for i in range(15)]


def save_eval(root, name, rows):
    write(root, name, {"dataset": "eval/datasets/qa_eval_set.json", "results": rows,
                       "total": len(rows), "total_passed": sum(r["passed"] for r in rows),
                       "quality_gate": "FAILED", "metrics": {"recall_at_k": 0.5},
                       "quality_gate_details": [{"metric": "recall_at_k", "value": 0.5,
                                                 "threshold": 0.8, "passed": False}]})


def test_enterprise_review_uses_named_services_and_keeps_acl_requirement(enterprise):
    write(enterprise, "agent.xml", '<testsuite tests="1"><testcase name="one"/></testsuite>')
    write(enterprise, "backend.xml", '<testsuite tests="1" failures="1"><testcase name="two">'
          '<failure message="unexpected status"/></testcase></testsuite>')
    out = review(["src/retrieval/hybrid.py", "frontend/package.json"], agent_junit="agent.xml",
                 backend_junit="backend.xml")
    assert set(out["scope"]["checks"]) == {"acl-e2e", "agent-eval", "agent-pytest", "frontend-ci"}
    assert out["pytest"]["agent"]["status"] == "passed"
    assert out["pytest"]["backend"]["failures"][0]["case"] == "::two"
    assert any("15/15" in f for f in out["findings"])
    assert "unexpected status" in render(out)


def test_pairs_questions_and_reports_run_errors_separately(enterprise):
    before = [{"id": "q1", "passed": True, "question": "A"}, {"id": "q2", "passed": False},
              {"id": "q3", "passed": True}]
    after = [{"id": "q1", "passed": False, "question": "A", "context_found": True},
             {"id": "q2", "passed": True}, {"id": "q3", "passed": False, "error": "timeout"}]
    save_eval(enterprise, "before.json", before)
    save_eval(enterprise, "after.json", after)
    result = review([], "after.json", "before.json")
    comparison = result["eval"]["comparison"]
    assert comparison["compared"] == 2 and comparison["improvements"] == ["q2"]
    assert comparison["regressions"][0]["id"] == "q1"
    assert comparison["excluded_run_errors"] == ["q3"]
    assert "0.5 < 0.8" in render(result)
    after[0]["question"] = "Different question with the same ID"
    save_eval(enterprise, "after.json", after)
    assert review([], "after.json", "before.json")["eval"]["comparison"]["status"] == "incomparable"


@pytest.mark.parametrize("problem,status", [(None, "passed"), ("missing", "incomplete"),
                                              ("duplicate", "incomplete"), ("leak", "failed")])
def test_acl_requires_the_fifteen_distinct_cases(enterprise, problem, status):
    rows = acl_rows()
    if problem == "missing":
        rows.pop()
    elif problem == "duplicate":
        rows[-1]["i"] = rows[0]["i"]
    elif problem == "leak":
        rows[-1]["leaked"] = ["internal-document"]
    write(enterprise, "acl.json", {"mode": "react", "results": rows, "leaks": int(problem == "leak")})
    result = review([], acl="acl.json")
    assert result["acl"]["status"] == status
    assert result["evidence_status"] == "artifact_review_only"
    assert "internal-document" not in render(result)


def test_rejects_outside_paths_and_inconsistent_eval(enterprise):
    with pytest.raises(ValueError, match="inside Enterprise"):
        review([], report="../outside.json")
    save_eval(enterprise, "duplicate.json", [{"id": "q", "passed": True}] * 2)
    with pytest.raises(ValueError, match="Duplicate"):
        review([], report="duplicate.json")


def test_scope_and_junit_over_mcp(enterprise):
    from qa_mcp.server import mcp

    write(enterprise, "agent.xml", '<testsuites><testsuite tests="1">'
          '<testcase name="one"><skipped/></testcase></testsuite></testsuites>')
    with MCPTools(mcp) as tools:
        result = tools.call("review_enterprise_qa", files=["eval/datasets/qa_eval_set.json"], agent_junit="agent.xml")
    assert "eval-dataset-integrity" in result["scope"]["checks"]
    assert result["pytest"]["agent"]["status"] == "incomplete"
