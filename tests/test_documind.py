"""Offline contract tests for DocuMind delegation, evidence and MCP orchestration."""
import copy
import json
from types import SimpleNamespace

import pytest

from qa_agents import documind as agent
from qa_agents.client import MCPTools, ScriptedTools
from qa_mcp import documind


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for name in ("src/qa/release.py", "src/qa/regression_scope.py", "eval/ci_gate.py"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")
    # Contract fixture, not a copy of DocuMind algorithms. Actual checkout is smoke-tested separately.
    (tmp_path / "src/qa/regression_scope.py").write_text(
        "def regression_scope(files):\n"
        "    return dict(changed=files, tests=['tests/test_calculator.py'], pytest_cmd='pytest -q tests/test_calculator.py', "
        "run_all_tests=False, reingest=False, reasons=[], evals=[], gold_ids={})\n", encoding="utf-8")
    monkeypatch.setenv("DOCUMIND_ROOT", str(tmp_path))
    return tmp_path


def report_data():
    return {"meta": {"gold_set": "data/eval/gold.json", "n_questions": 1, "retrieval_only": True,
                     "index": "provider/collection/model/1/hash", "git_sha": "a" * 40, "n_degraded": 0,
                     "reranker_active": False, "embed_cache": True},
            "summary": {"overall": {"pre_filter": {"recall_at_1": 1.0, "recall_at_5": 1.0,
                                                       "recall_at_8": 1.0, "mrr": 1.0, "context_clean": 1.0}}},
            "rows": [{"id": "q1", "arms": {"pre_filter": {"context": {"gold_rank": 1}}}}]}


def save_reports(repo, new=None, base=None):
    for name, data in (("new.json", new or report_data()), ("base.json", base or report_data())):
        (repo / name).write_text(json.dumps(data), encoding="utf-8")


@pytest.fixture
def domain(monkeypatch):
    calls = []

    def invoke(repo, operation, **payload):
        calls.append((operation, payload))
        return {"decision": "NO-GO", "blockers": ["critical wrong_verdict: q1"], "warnings": [],
                "metrics_table": "native metrics", "defects": {"defects": []}}

    def git(args, **kw):
        assert args[0] == "git"
        return SimpleNamespace(returncode=0, stdout="a" * 40 if args[1] == "rev-parse" else "")

    monkeypatch.setattr(documind, "_run", invoke)
    monkeypatch.setattr(documind.subprocess, "run", git)
    return calls


def test_scope_delegates_in_isolated_process_and_keeps_full_suite(repo):
    s = documind.scope(["src/rag/calculator.py"])
    assert s["tests"] == ["tests/test_calculator.py"]
    assert s["suggested_pytest_cmd"].endswith("test_calculator.py")
    assert s["pytest_cmd"] == "pytest -q" and s["advisory_only"] and s["run_all_tests"]
    assert any(e["name"] == "e2e" for e in s["evals"])


@pytest.mark.parametrize("name", ["../outside.py", "src/../../outside.py"])
def test_scope_rejects_paths_outside_checkout(repo, name):
    with pytest.raises(ValueError, match="inside DocuMindAI"):
        documind.scope([name])


def test_empty_scope_and_self_comparison_are_not_safety_evidence(repo):
    with pytest.raises(ValueError, match="empty scope"):
        documind.scope([])
    with pytest.raises(ValueError, match="self-comparison"):
        documind.quality("new.json", "new.json")


def test_quality_retains_native_critical_blocker_and_reports_missing_pytest(repo, domain):
    save_reports(repo)
    q = documind.quality("new.json", "base.json")
    assert q["decision"] == "NO-GO" and q["comparable"]
    assert "critical wrong_verdict: q1" in q["blockers"]
    assert any("pytest" in b for b in q["blockers"])
    assert q["sources"]["report"]["sha256"]
    assert domain[0][1]["tests_passed"] is None


@pytest.mark.parametrize("change", ["mode", "ids", "index", "count"])
def test_incomparable_reports_never_reach_domain_gate(repo, domain, change):
    new, base = report_data(), report_data()
    if change == "mode":
        base["meta"]["retrieval_only"] = False
        base["summary"]["overall"]["pre_filter"]["answer_accuracy"] = 1.0
        base["rows"][0]["arms"]["pre_filter"]["score"] = {"correct": True}
    elif change == "ids":
        base["rows"][0]["id"] = "other"
    elif change == "index":
        base["meta"]["index"] = "different-model"
    else:
        row = copy.deepcopy(base["rows"][0])
        row["id"] = "q2"
        base["rows"].append(row)
        base["meta"]["n_questions"] = 2
    save_reports(repo, new, base)
    q = documind.quality("new.json", "base.json")
    assert not q["comparable"] and q["decision"] == "NO-GO" and not domain


def test_old_eval_and_baseline_degradation_are_blockers(repo, domain):
    new, base = report_data(), report_data()
    new["meta"]["git_sha"] = "bbbbbbb-dirty"
    base["meta"]["n_degraded"] = 1
    save_reports(repo, new, base)
    q = documind.quality("new.json", "base.json")
    assert any("historical" in b for b in q["blockers"])
    assert any("degraded" in b for b in q["blockers"])
    assert not domain


@pytest.mark.parametrize("xml", ["<testsuite/>", "<testsuite><error/></testsuite>",
                                   "<testsuite><testcase><skipped/></testcase></testsuite>",
                                   "<testsuite><testcase><failure/></testcase></testsuite>"])
def test_empty_error_skipped_or_failed_junit_cannot_pass(repo, xml):
    (repo / "junit.xml").write_text(xml, encoding="utf-8")
    assert documind._pytest(repo, "junit.xml")["passed"] is False


def test_complete_evidence_can_pass_only_if_domain_gate_passes(repo, domain, monkeypatch):
    save_reports(repo)
    (repo / "junit.xml").write_text("<testsuite><testcase name='test_answer'/></testsuite>", encoding="utf-8")
    monkeypatch.setattr(documind, "_run", lambda *a, **kw: {
        "decision": "GO", "blockers": [], "warnings": [], "metrics_table": "native metrics",
        "defects": {"defects": []}})
    q = documind.quality("new.json", "base.json", junit="junit.xml")
    assert q["decision"] == "GO" and q["pytest"]["passed"]


def test_incomplete_rows_and_missing_metrics_are_rejected(repo):
    data = report_data()
    data["rows"] *= 2
    save_reports(repo, data)
    with pytest.raises(ValueError, match="incomplete"):
        documind.quality("new.json", "base.json")
    data = report_data()
    del data["summary"]["overall"]["pre_filter"]["mrr"]
    save_reports(repo, data)
    with pytest.raises(ValueError, match="metrics"):
        documind.quality("new.json", "base.json")


def test_agent_calls_documind_mcp_tools_and_renders_evidence():
    tools = ScriptedTools(get_documind_scope={"changed": ["src/rag/calculator.py"], "pytest_cmd": "pytest -q",
                                            "suggested_pytest_cmd": "pytest -q tests", "reingest": False, "evals": []})
    result = agent.run(tools, ["src/rag/calculator.py"])
    assert tools.calls[0][0] == "get_documind_scope"
    assert "full suite" in agent.render(result)


def test_documind_scope_over_real_mcp_protocol(repo):
    from qa_mcp.server import mcp
    with MCPTools(mcp) as tools:
        s = tools.call("get_documind_scope", files=["src/rag/calculator.py"])
    assert s["pytest_cmd"] == "pytest -q" and s["advisory_only"]
