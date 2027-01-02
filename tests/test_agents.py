"""Offline tests: no network, no API key. Run: .venv/Scripts/python -m pytest -q tests"""
import json
import os
from pathlib import Path

import httpx
import pytest

from qa_agents import defect, regression, release, requirement, testgen
from qa_agents.cli import junit_results
from qa_agents.client import MCPTools, ScriptedTools
from qa_agents.impact import analyze, parse_diff
from qa_agents.llm import ROOT, ScriptedLLM
from qa_agents.logparse import parse

APP = ROOT / "demo-shop"


def test_eval_seed_rejects_bad_gold_or_duplicate_mutations():
    from eval.run_eval import MUTATIONS, SEED, validate_inputs

    stories = SEED["stories"]
    validate_inputs(stories, MUTATIONS)
    with pytest.raises(ValueError, match="quote"):
        validate_inputs([{**stories[0], "planted": ["missing excerpt"]}, *stories[1:]], MUTATIONS)
    with pytest.raises(ValueError, match="duplicate ID"):
        validate_inputs(stories, [MUTATIONS[0], *MUTATIONS])


@pytest.mark.parametrize("nodes", [[], ["demo-shop/tests/test_cart.py::test_example"]])
def test_regression_cli_writes_one_line_per_node(nodes, tmp_path, monkeypatch):
    from contextlib import nullcontext
    from qa_agents import cli

    monkeypatch.setattr(cli, "MCPTools", nullcontext)
    monkeypatch.setattr(regression, "run", lambda *args, **kwargs: {"pytest_args": nodes})
    monkeypatch.setattr(regression, "render", lambda data: "scope")
    diff = tmp_path / "diff"
    diff.touch()
    scope = tmp_path / "selected.txt"
    cli.main(["regression", "--diff-file", str(diff), "--out", str(scope)])
    assert scope.read_text(encoding="utf-8").splitlines() == nodes


def diff_for(rel: str, find: str, replace: str) -> str:
    import difflib
    old = (APP / rel).read_text(encoding="utf-8")
    new = old.replace(find, replace, 1)
    assert new != old
    return "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), f"a/demo-shop/{rel}", f"b/demo-shop/{rel}"))


# ------------------------------------------------------------------ MCP server over the real protocol (in-process)

@pytest.fixture
def server(monkeypatch):
    from qa_mcp import server as srv
    for k, v in dict(JIRA_URL="https://x.atlassian.net", JIRA_EMAIL="a@b.c", JIRA_TOKEN="t", JIRA_PROJECT="SHOP",
                     QASE_TOKEN="q", QASE_PROJECT="SHOP", GITHUB_TOKEN="g", GITHUB_REPO="o/r").items():
        monkeypatch.setenv(k, v)
    calls = []

    def handler(req: httpx.Request):
        calls.append((req.method, req.url.path, req.content))
        path = req.url.path
        if path == "/rest/api/3/issue/SHOP-1":
            return httpx.Response(200, json={"key": "SHOP-1", "fields": {"summary": "S", "priority": {"name": "High"}, "description": {
                "type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "dòng 1"}]},
                                           {"type": "bulletList", "content": [{"type": "listItem", "content": [
                                               {"type": "paragraph", "content": [{"type": "text", "text": "AC"}]}]}]}]}}})
        if path == "/rest/api/3/issue" and req.method == "POST":
            body = json.loads(req.content)
            if "priority" in body["fields"]:
                return httpx.Response(400, json={"errors": {"priority": "cannot be set"}})
            return httpx.Response(201, json={"key": "SHOP-9"})
        if path == "/rest/api/3/search/jql":
            return httpx.Response(200, json={"issues": [{"key": "SHOP-2", "fields": {"summary": "a"}},
                                                        {"key": "SHOP-3", "fields": {"summary": "b", "priority": {"name": "Highest"}}}]})
        if path == "/v1/case/SHOP":
            off = int(req.url.params["offset"])
            ents = [{"id": i, "title": f"t{i}"} for i in range(off, min(off + 100, 150))]
            return httpx.Response(200, json={"result": {"total": 150, "filtered": 150, "count": len(ents), "entities": ents}})
        if path == "/v1/run/SHOP" and req.method == "POST":
            return httpx.Response(200, json={"result": {"id": 7}})
        if path.startswith("/v1/result/SHOP/7/bulk") or path == "/v1/run/SHOP/7/complete":
            return httpx.Response(200, json={"status": True})
        if path == "/v1/run/SHOP/7":
            return httpx.Response(200, json={"result": {"title": "r", "stats": {"total": 10, "passed": 9, "failed": 1, "untested": 0}}})
        return httpx.Response(404, text="nope")

    srv.TRANSPORT = httpx.MockTransport(handler)
    with MCPTools(srv.mcp) as tools:
        yield tools, calls
    srv.TRANSPORT = None


def test_mcp_jira_tools(server):
    tools, calls = server
    issue = tools.call("get_jira_issue", key="SHOP-1")
    assert issue["description"] == "dòng 1\n- AC" and issue["priority"] == "High"
    assert [i["key"] for i in tools.call("search_jira_issues", jql="x")] == ["SHOP-2", "SHOP-3"]
    created = tools.call("create_jira_issue", summary="s", description="a\nb", priority="High", labels=["sig-1"])
    assert created["key"] == "SHOP-9"  # retried without priority after the 400
    posts = [json.loads(c) for m, p, c in calls if m == "POST" and p == "/rest/api/3/issue"]
    assert len(posts) == 2 and "priority" not in posts[1]["fields"] and len(posts[1]["fields"]["description"]["content"]) == 2


def test_mcp_qase_tools(server):
    tools, calls = server
    assert len(tools.call("list_test_cases")) == 150  # two pages
    r = tools.call("report_test_run", title="PR 1", results=[{"title": "t3", "status": "failed"}, {"title": "zzz", "status": "passed"}])
    assert r == {"run_id": 7, "reported": 1, "unmatched": ["zzz"]}
    m = tools.call("get_release_metrics", qase_run_id=7)
    assert m["run"]["passed"] == 9 and len(m["bugs"]) == 2


def test_mcp_tool_error_is_raised(server, monkeypatch):
    tools, _ = server
    monkeypatch.delenv("GITHUB_REPO")
    with pytest.raises(Exception, match="GITHUB_REPO"):
        tools.call("get_pr_diff", pr_number=1)


# ------------------------------------------------------------------ impact / regression

def test_parse_diff_lines():
    d = "--- a/x.py\n+++ b/x.py\n@@ -1,3 +1,3 @@\n a\n-b\n+B\n c\n--- a/gone.py\n+++ /dev/null\n@@ -1 +0,0 @@\n-x\n"
    assert parse_diff(d) == {"x.py": {2}, "gone.py": {-1, 1}}


def test_changed_function_selects_direct_and_integration():
    imp = analyze(diff_for("shop/shipping.py", "amount >= FREE_FROM", "amount > FREE_FROM"), APP, "demo-shop/")
    assert imp.changed_fns == ["shop/shipping.py::shipping_fee"]
    assert "tests/test_shipping.py::test_shipping_free_at_threshold" in imp.direct
    assert "tests/test_api.py::test_api_checkout_ok" in imp.integration  # route "/checkout" -> handler -> checkout -> shipping_fee
    assert not any(t.startswith("tests/test_auth.py") for t in imp.selected)


def test_module_constant_and_docstring():
    imp = analyze(diff_for("shop/cart.py", "MAX_QTY = 99", "MAX_QTY = 98"), APP, "demo-shop/")
    assert imp.changed_fns == ["shop/cart.py::Cart.add"]
    doc = analyze(diff_for("shop/shipping.py", "flat fee otherwise", "flat fee"), APP, "demo-shop/")
    assert doc.selected == []


def test_conftest_or_config_selects_everything():
    imp = analyze(diff_for("tests/conftest.py", "4111111111111111", "4111111111111111 "), APP, "demo-shop/")
    assert imp.select_all and len(imp.selected) == imp.total_tests


def test_regression_agent_maps_qase_cases_and_survives_missing_qase():
    from qa_agents.client import ToolCallError
    d = diff_for("shop/auth.py", "email = email.strip().lower()", "email = email.strip()")
    tools = ScriptedTools(list_test_cases=[{"id": 42, "title": "tests/test_auth.py::test_login_ok"}])
    r = regression.run(tools, APP, diff=d)
    assert any(x["case_id"] == 42 for x in r["direct"]) and "demo-shop/tests/test_auth.py::test_login_ok" in r["pytest_args"]

    def boom():
        raise ToolCallError("QASE_TOKEN is not set")
    r2 = regression.run(ScriptedTools(list_test_cases=boom), APP, diff=d)
    assert r2["selected"] == r["selected"] and "Qase" in r2["qase_note"]
    assert "giảm" in regression.render(r2)


# ------------------------------------------------------------------ log parsing / defect

LOG = """2026-11-11T10:00:00.0000000Z ================================== FAILURES ===================================
2026-11-11T10:00:00.0000000Z ________________________ test_checkout_small_order ________________________
2026-11-11T10:00:00.0000000Z /home/runner/work/r/r/demo-shop/tests/test_checkout.py:16: in test_checkout_small_order
2026-11-11T10:00:00.0000000Z     r = checkout(cart, CARD_OK, today=TODAY)
2026-11-11T10:00:00.0000000Z /home/runner/work/r/r/demo-shop/shop/checkout.py:16: in checkout
2026-11-11T10:00:00.0000000Z     discount = apply_discount(subtotal, code.upper(), today)
2026-11-11T10:00:00.0000000Z E   AttributeError: 'NoneType' object has no attribute 'upper'
2026-11-11T10:00:00.0000000Z ________________________ test_api_checkout_ok ________________________
2026-11-11T10:00:00.0000000Z /home/runner/work/r/r/demo-shop/tests/test_api.py:25: in test_api_checkout_ok
2026-11-11T10:00:00.0000000Z     r = client.post("/checkout", json={})
2026-11-11T10:00:00.0000000Z /opt/hostedtoolcache/Python/3.11/lib/python3.11/site-packages/starlette/testclient.py:399: in close_app
2026-11-11T10:00:00.0000000Z     raise exception
2026-11-11T10:00:00.0000000Z /home/runner/work/r/r/demo-shop/shop/checkout.py:16: in checkout
2026-11-11T10:00:00.0000000Z     discount = apply_discount(subtotal, code.upper(), today)
2026-11-11T10:00:00.0000000Z E   AttributeError: 'NoneType' object has no attribute 'upper'
2026-11-11T10:00:00.0000000Z ________________________ test_shipping_free_at_threshold ________________________
2026-11-11T10:00:00.0000000Z /home/runner/work/r/r/demo-shop/tests/test_shipping.py:9: in test_shipping_free_at_threshold
2026-11-11T10:00:00.0000000Z     assert shipping_fee(500_000) == 0
2026-11-11T10:00:00.0000000Z E   assert 30000 == 0
2026-11-11T10:00:00.0000000Z =========================== short test summary info ============================
"""


def test_logparse_root_frame_and_signature():
    f = parse(LOG)
    assert [x.test for x in f] == ["demo-shop/tests/test_checkout.py::test_checkout_small_order",
                                   "demo-shop/tests/test_api.py::test_api_checkout_ok",
                                   "demo-shop/tests/test_shipping.py::test_shipping_free_at_threshold"]
    assert f[0].location == "demo-shop/shop/checkout.py:16 in checkout()" and f[1].root == f[0].root
    assert f[0].signature == f[1].signature != f[2].signature
    assert f[2].root is None and f[2].exc_type == "AssertionError"


def test_signature_of_deliberate_raise_includes_call_path():
    """M02 vs M15 in the benchmark: same business rule raised, but one bug is in the rule and the other in its caller."""
    def log(test, caller=""):
        return (f"=================== FAILURES ===================\n___________ {test} ___________\n"
                f"demo-shop/tests/test_a.py:5: in {test}\n    run()\n{caller}"
                "demo-shop/shop/discount.py:30: in apply_discount\n    raise DiscountError(\"chưa đạt\")\n"
                "E   shop.discount.DiscountError: chưa đạt\n=========== short test summary info ===========\n")
    via_checkout = "demo-shop/shop/checkout.py:16: in checkout\n    discount = apply_discount(subtotal, code, today)\n"
    direct, direct2, through = (parse(x)[0].signature for x in (log("test_x"), log("test_y"), log("test_z", via_checkout)))
    assert direct == direct2 != through


def draft(**kw):
    base = dict(duplicate_of=None, duplicate_reason="", summary="[checkout] lỗi", severity="Critical", severity_reason="500",
                root_cause="code None", steps=["Đặt hàng không có mã"], expected="200", actual="500")
    return {**base, **kw}


def test_defect_signature_dup_skips_llm_and_llm_dup_must_be_a_candidate():
    sig = parse(LOG)[0].signature
    store = {"created": [], "comments": []}

    def search(jql, max_results=20):
        if f"sig-{sig}" in jql:
            return [{"key": "SHOP-5", "summary": "old", "description": ""}]
        if "labels" in jql:
            return []
        return [{"key": "SHOP-6", "summary": "ship", "description": "", "priority": "Medium"}]

    tools = ScriptedTools(search_jira_issues=search,
                          create_jira_issue=lambda **kw: store["created"].append(kw) or {"key": "SHOP-10"},
                          add_jira_comment=lambda **kw: store["comments"].append(kw) or {"id": "1"})
    llm = ScriptedLLM(draft(duplicate_of="SHOP-999"))  # not a shown candidate -> ignored
    r = defect.run(LOG, tools, llm, ROOT, apply=True)
    assert len(llm.prompts) == 1  # only the shipping group needed the model
    crash, ship = r["bugs"]
    assert crash["duplicate_of"] == "SHOP-5" and crash["dedupe"] == "signature" and len(crash["tests"]) == 2
    assert ship["duplicate_of"] is None and ship["suspected_duplicate"] is None  # SHOP-999 was never shown
    assert store["created"][0]["labels"] == ["qa-agent", f"sig-{ship['signature']}"]
    assert store["created"][0]["priority"] == "Highest" and store["comments"][0]["key"] == "SHOP-5"


def test_defect_pr_mode_comments_instead_of_jira():
    tools = ScriptedTools(search_jira_issues=[], comment_pr=lambda **kw: {"url": "u"})
    r = defect.run(LOG, tools, None, ROOT, apply=True, pr=3)
    assert r["pr_comment"] == {"url": "u"} and [c[0] for c in tools.calls].count("comment_pr") == 1
    assert "create_jira_issue" not in [c[0] for c in tools.calls]


# ------------------------------------------------------------------ requirement / testgen / release

STORY = {"key": "SHOP-1", "summary": "Giỏ hàng", "description": "Người dùng có thể thêm từ 1 đến 100 sản phẩm.\nHệ thống phản hồi nhanh chóng."}


def test_requirement_rejects_invented_quotes_and_overrides_readiness():
    issue = lambda q, cat="clarity": {"id": "R1", "category": cat, "quote": q, "risk": "r", "question": "q"}
    llm = ScriptedLLM({"score": 8, "readiness": "Ready", "gherkin": [],
                       "issues": [issue("phản hồi  nhanh chóng"), issue("thời gian phản hồi dưới 2 giây")]})
    r = requirement.analyze_story(STORY, [], llm)
    assert [i["quote"] for i in r["issues"]] == ["phản hồi  nhanh chóng"] and len(r["rejected"]) == 1
    assert r["readiness"] == "Needs Clarification"
    llm = ScriptedLLM({"score": 3, "readiness": "Needs Clarification", "gherkin": [], "issues": [issue("từ 1 đến 100", "consistency")]})
    assert requirement.analyze_story(STORY, [], llm)["readiness"] == "Blocked"


def case(layer, title, nums=""):
    return {"layer": layer, "title": title, "priority": "high", "preconditions": "",
            "steps": [{"action": f"Nhập số lượng {nums}", "expected_result": "ok"}]}


def test_boundary_rules_and_single_top_up():
    assert testgen.required_boundaries("thêm từ 1 đến 100 sản phẩm, tối đa 3 mã, đơn từ 500.000đ trở lên") == {
        "1..100": [0, 1, 100, 101], "<=3": [3, 4], ">=500000": [499999, 500000]}
    llm = ScriptedLLM({"cases": [case("happy", "Thêm 1", "1"), case("negative", "Thêm 0", "0")]},
                      {"cases": [case("boundary", "Thêm 100", "100"), case("boundary", "Thêm 101", "101"), case("happy", "thêm 1", "1")]})
    r = testgen.generate(STORY, llm)
    assert r["retried"] and len(llm.prompts) == 2 and "0" in llm.prompts[1]
    assert r["coverage"]["missing_boundaries"] == {} and r["coverage"]["missing_layers"] == []
    assert len(r["cases"]) == 4  # duplicate title dropped
    tools = ScriptedTools(get_jira_issue=STORY, export_testcases=lambda **kw: {"suite_id": 1, "ids": [1] * len(kw["cases"])})
    out = testgen.run("SHOP-1", tools, ScriptedLLM({"cases": r["cases"]}), apply=True)
    assert out["export"]["ids"] and tools.calls[-1][1]["cases"][0]["tags"][2] == "SHOP-1"


@pytest.mark.parametrize("run,bugs,verdict", [
    ({"total": 100, "passed": 99, "failed": 1}, [], "GO"),
    ({"total": 100, "passed": 99, "failed": 1}, [{"key": "B1", "summary": "", "priority": "High"}], "CONDITIONAL GO"),
    ({"total": 100, "passed": 97, "failed": 3}, [], "NO-GO"),
    ({"total": 100, "passed": 100}, [{"key": "B0", "summary": "", "priority": "Highest"}], "NO-GO"),
    ({"total": 100, "passed": 100}, [{"key": f"B{i}", "summary": "", "priority": "High"} for i in range(3)], "NO-GO"),
    ({"total": 100, "passed": 98, "untested": 2}, [], "NO-GO"),
    ({"total": 0}, [], "NO-GO"),
])
def test_release_gate_rules(run, bugs, verdict):
    assert release.gate(run, bugs)["verdict"] == verdict


def test_release_llm_cannot_change_verdict():
    tools = ScriptedTools(get_release_metrics={"run": {"total": 10, "passed": 10}, "bugs": [{"key": "B1", "summary": "x", "priority": "Low"}]})
    g = release.run(1, tools, ScriptedLLM({"residual_risks": ["NO-GO vì B1"], "actions": ["Thông báo CS"]}))
    assert g["verdict"] == "GO" and g["actions"][0].startswith("Xác nhận rollback")
    assert "🟢 GO" in release.render(g)


def test_junit_results_aggregate_params(tmp_path):
    x = tmp_path / "j.xml"
    x.write_text("""<testsuites><testsuite>
<testcase classname="demo-shop.tests.test_cart" name="test_q[0]" file="demo-shop/tests/test_cart.py"/>
<testcase classname="demo-shop.tests.test_cart" name="test_q[1]" file="demo-shop/tests/test_cart.py"><failure message="boom">tb</failure></testcase>
<testcase classname="demo-shop.tests.test_cart" name="test_ok" file="demo-shop/tests/test_cart.py"/>
</testsuite></testsuites>""", encoding="utf-8")
    r = {x["title"]: x["status"] for x in junit_results(x)}
    assert r == {"tests/test_cart.py::test_q": "failed", "tests/test_cart.py::test_ok": "passed"}


def test_defect_merges_groups_of_the_same_run_when_llm_says_so():
    created = []
    tools = ScriptedTools(search_jira_issues=[], create_jira_issue=lambda **kw: created.append(kw) or {"key": "SHOP-1"})
    llm = ScriptedLLM(draft(), draft(duplicate_of="RUN-1"))
    r = defect.run(LOG, tools, llm, ROOT, apply=True)
    assert "RUN-1" in llm.prompts[1] and len(r["bugs"]) == 1 and len(r["bugs"][0]["tests"]) == 3
    assert len(created) == 1 and len([l for l in created[0]["labels"] if l.startswith("sig-")]) == 2


def test_defect_llm_jira_duplicate_is_only_a_hint():
    created = []
    tools = ScriptedTools(search_jira_issues=lambda jql, max_results=20: [] if "labels" in jql else
                          [{"key": "SHOP-6", "summary": "old", "description": ""}],
                          create_jira_issue=lambda **kw: created.append(kw) or {"key": "SHOP-7"})
    r = defect.run(LOG, tools, ScriptedLLM(draft(duplicate_of="SHOP-6"), draft()), ROOT, apply=True)
    assert r["bugs"][0]["suspected_duplicate"] == "SHOP-6" and r["bugs"][0]["duplicate_of"] is None
    assert len(created) == 2 and "SHOP-6" in created[0]["description"]
