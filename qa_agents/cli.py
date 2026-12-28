"""python -m qa_agents.cli <agent> ...   (writes to Jira/Qase/GitHub only with --apply)"""
from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from qa_agents import defect, documind, enterprise, regression, release, requirement, testgen
from qa_agents.client import MCPTools, ToolCallError
from qa_agents.llm import ROOT, get_llm


def junit_results(path: Path, prefix: str = "demo-shop/") -> list[dict]:
    """junit xml -> one result per Qase case title (node id without params; failed if any param failed)."""
    agg: dict[str, dict] = {}
    for tc in ET.parse(path).getroot().iter("testcase"):
        file = tc.get("file") or tc.get("classname", "").replace(".", "/") + ".py"
        name = re.sub(r"\[.*\]$", "", tc.get("name", ""))
        title = file.replace("\\", "/").removeprefix(prefix) + "::" + name
        bad = tc.find("failure") if tc.find("failure") is not None else tc.find("error")
        status = "failed" if bad is not None else "skipped" if tc.find("skipped") is not None else "passed"
        r = agg.setdefault(title, {"title": title, "status": "passed", "comment": "", "stacktrace": None})
        if status == "failed" or (status == "skipped" and r["status"] == "passed"):
            r["status"] = status
        if bad is not None:
            r["comment"], r["stacktrace"] = (bad.get("message") or "")[:500], (bad.text or "")[-4000:]
    return list(agg.values())


def need_llm():
    llm = get_llm()
    if llm is None:
        sys.exit("GOOGLE_API_KEY is not set (.env)")
    return llm


def main(argv=None):
    ap = argparse.ArgumentParser(prog="qa_agents")
    ap.add_argument("--json", action="store_true", help="print full JSON instead of Markdown")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("requirement", help="review a Jira story")
    s.add_argument("key")
    s = sub.add_parser("testgen", help="generate test cases for a Jira story")
    s.add_argument("key")
    s.add_argument("--apply", action="store_true")
    s = sub.add_parser("regression", help="select tests for a PR diff")
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--pr", type=int)
    g.add_argument("--diff-file", type=Path)
    s.add_argument("--out", type=Path, help="write pytest node ids, one per line")
    s = sub.add_parser("report", help="push junit results to a new Qase run")
    s.add_argument("--junit", type=Path, required=True)
    s.add_argument("--title", required=True)
    s.add_argument("--apply", action="store_true")
    s = sub.add_parser("defect", help="triage failures from a pytest log or a GitHub Actions run")
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--log", type=Path)
    g.add_argument("--run-id", type=int)
    s.add_argument("--env", default="CI")
    s.add_argument("--pr", type=int, help="with --apply: post the draft as a PR comment instead of writing Jira")
    s.add_argument("--apply", action="store_true")
    s = sub.add_parser("release", help="Go/No-Go for a Qase run")
    s.add_argument("run_id", type=int)
    s = sub.add_parser("documind", help="read-only QA of the local DocuMindAI checkout via MCP")
    s.add_argument("--files", nargs="*", default=[], help="changed paths relative to DocuMindAI")
    s.add_argument("--report", help="saved temporal_eval JSON relative to DocuMindAI")
    s.add_argument("--baseline", default="reports/eval_baseline.json")
    s.add_argument("--arm", default="pre_filter")
    s.add_argument("--junit", help="pytest JUnit XML relative to DocuMindAI")
    s.add_argument("--out", type=Path, help="save the Markdown/JSON report locally")
    s = sub.add_parser("enterprise", help="review Enterprise scope, eval, ACL and pytest evidence via MCP")
    s.add_argument("--files", nargs="*", default=[], help="changed paths relative to Enterprise")
    s.add_argument("--report", help="saved eval_agent.py JSON relative to Enterprise")
    s.add_argument("--baseline", help="baseline eval_agent.py JSON relative to Enterprise")
    s.add_argument("--acl", help="ACL E2E JSON relative to Enterprise")
    s.add_argument("--agent-junit", help="agent pytest JUnit XML relative to Enterprise")
    s.add_argument("--backend-junit", help="backend pytest JUnit XML relative to Enterprise")
    s.add_argument("--out", type=Path, help="save the Markdown/JSON report locally")
    a = ap.parse_args(argv)
    if a.cmd == "documind" and (not (a.files or a.report) or (a.junit and not a.report)):
        ap.error("documind needs --files and/or --report; --junit requires --report")
    if a.cmd == "enterprise" and (not (a.files or a.report or a.acl or a.agent_junit or a.backend_junit)
                                  or (a.baseline and not a.report)):
        ap.error("enterprise needs changed files or artifacts; --baseline requires --report")

    with MCPTools() as tools:
        if a.cmd == "documind":
            r = documind.run(tools, a.files, a.report, a.baseline, a.arm, a.junit)
            text = documind.render(r)
        elif a.cmd == "enterprise":
            try:
                r = tools.call("review_enterprise_qa", files=a.files, report=a.report, baseline=a.baseline,
                               acl=a.acl, agent_junit=a.agent_junit, backend_junit=a.backend_junit)
            except ToolCallError as exc:
                ap.exit(1, f"{exc}\n")
            text = enterprise.render(r)
        elif a.cmd == "requirement":
            r = requirement.run(a.key, tools, need_llm())
            text = requirement.render(r)
        elif a.cmd == "testgen":
            r = testgen.run(a.key, tools, need_llm(), a.apply)
            text = testgen.render(r)
        elif a.cmd == "regression":
            diff = a.diff_file.read_text(encoding="utf-8") if a.diff_file else None
            r = regression.run(tools, ROOT / regression.APP, pr=a.pr, diff=diff)
            if a.out:
                a.out.write_text("".join(f"{node}\n" for node in r["pytest_args"]), encoding="utf-8")
            text = regression.render(r)
        elif a.cmd == "report":
            results = junit_results(a.junit)
            if a.apply:
                r = tools.call("report_test_run", title=a.title, results=results)
                text = f"Qase run {r['run_id']}: {r['reported']} kết quả; không khớp case: {len(r['unmatched'])}"
            else:
                r = {"results": results}
                text = f"DRY-RUN: sẽ gọi report_test_run({len(results)} kết quả, " \
                       f"{sum(x['status'] == 'failed' for x in results)} failed). Thêm --apply."
        elif a.cmd == "defect":
            if a.log:
                log = a.log.read_text(encoding="utf-8", errors="replace")
            else:
                log = "\n".join(j["log"] for j in tools.call("fetch_failed_logs", run_id=a.run_id)["jobs"])
            r = defect.run(log, tools, get_llm(), ROOT, a.env, a.apply, a.pr)
            text = defect.render(r)
        else:
            r = release.run(a.run_id, tools, get_llm())
            text = release.render(r)
    output = json.dumps(r, ensure_ascii=False, indent=2, default=str) if a.json else text
    if a.cmd in {"documind", "enterprise"} and a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(output + "\n", encoding="utf-8")
    print(output)
    if a.cmd == "documind" and r.get("quality", {}).get("decision") == "NO-GO":
        sys.exit(2)
    if a.cmd == "release" and r["verdict"] == "NO-GO":
        sys.exit(2)  # lets a pipeline step block the deploy


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
