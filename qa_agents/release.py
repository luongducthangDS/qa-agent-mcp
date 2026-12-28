"""Release Gate Agent: Qase run stats + open Jira bugs -> GO / CONDITIONAL GO / NO-GO.
The verdict is computed here in code; the LLM only writes residual risks and actions."""
from __future__ import annotations

from pydantic import BaseModel

from qa_agents.llm import prompt

THRESHOLDS = {"pass_rate": 98.0, "p0": 0, "p1": 2, "coverage": 100.0}
P_LEVEL = {"highest": "P0", "blocker": "P0", "critical": "P0", "high": "P1", "major": "P1",
           "medium": "P2", "low": "P3", "lowest": "P3", "minor": "P3", "trivial": "P3"}


class Narrative(BaseModel):
    residual_risks: list[str]
    actions: list[str]


def level(bug: dict) -> str:
    # ponytail: no priority on the issue -> P2 (Jira's default "Medium").
    return P_LEVEL.get((bug.get("priority") or "medium").lower(), "P2")


def gate(run: dict, bugs: list[dict], t: dict = THRESHOLDS) -> dict:
    total = run.get("total", 0)
    executed = total - run.get("untested", 0) - run.get("skipped", 0)
    pass_rate = 100 * run.get("passed", 0) / total if total else 0.0
    coverage = 100 * executed / total if total else 0.0
    by = {p: [b for b in bugs if level(b) == p] for p in ("P0", "P1", "P2", "P3")}
    rows = [
        ("Test Run Pass Rate", f"{pass_rate:.1f}% ({run.get('passed', 0)}/{total})", f">= {t['pass_rate']:g}%", pass_rate >= t["pass_rate"]),
        ("P0 Defect mở", f"{len(by['P0'])} bug" + _keys(by["P0"]), f"= {t['p0']}", len(by["P0"]) <= t["p0"]),
        ("P1 Defect mở", f"{len(by['P1'])} bug" + _keys(by["P1"]), f"<= {t['p1']}", len(by["P1"]) <= t["p1"]),
        ("Regression Coverage", f"{coverage:.1f}% ({executed}/{total} đã chạy)", f"{t['coverage']:g}%", coverage >= t["coverage"]),
    ]
    if total == 0:
        verdict = "NO-GO"
    elif not all(ok for *_, ok in rows):
        verdict = "NO-GO"
    elif by["P1"]:
        verdict = "CONDITIONAL GO"  # P1 within limit is allowed only with an approved hotfix/workaround plan
    else:
        verdict = "GO"
    return {"verdict": verdict, "rows": [{"name": n, "actual": a, "threshold": th, "pass": ok} for n, a, th, ok in rows],
            "bugs": {p: [{"key": b["key"], "summary": b["summary"]} for b in v] for p, v in by.items()},
            "failed": run.get("failed", 0), "run": run}


def _keys(bugs: list[dict]) -> str:
    return f" ({', '.join(b['key'] for b in bugs[:5])})" if bugs else ""


def fallback(g: dict) -> Narrative:
    risks = [f"{p} {b['key']}: {b['summary']}" for p in ("P1", "P2", "P3") for b in g["bugs"][p]][:6]
    actions = ["Xác nhận rollback plan từ đội DevOps."]
    actions += [f"Thông báo CS/Support về {b['key']} và cách xử lý tạm thời." for b in g["bugs"]["P1"]]
    if g["failed"]:
        actions.append(f"Phân tích {g['failed']} test fail bằng defect agent trước khi phát hành.")
    return Narrative(residual_risks=risks or ["Không có bug mở."], actions=actions)


def run(run_id: int, tools, llm) -> dict:
    m = tools.call("get_release_metrics", qase_run_id=run_id)
    g = gate(m["run"], m["bugs"])
    if llm is None:
        n = fallback(g)
    else:
        facts = "\n".join(f"- {r['name']}: {r['actual']} (ngưỡng {r['threshold']}) {'PASS' if r['pass'] else 'FAIL'}" for r in g["rows"])
        bugs = "\n".join(f"- {p} {b['key']}: {b['summary']}" for p, v in g["bugs"].items() for b in v) or "(không có)"
        n = llm.json(f"# PHÁN QUYẾT (cố định): {g['verdict']}\n# CHỈ SỐ\n{facts}\n# BUG MỞ\n{bugs}", Narrative, prompt("release"))
        if not any("rollback" in a.lower() for a in n.actions):
            n.actions.insert(0, "Xác nhận rollback plan từ đội DevOps.")
    g.update(n.model_dump())
    return g


def render(g: dict) -> str:
    icon = {"GO": "🟢 GO", "CONDITIONAL GO": "🟡 CONDITIONAL GO", "NO-GO": "🔴 NO-GO"}[g["verdict"]]
    out = [f"### 1. Phán quyết phát hành: [ {icon} ]", "", "### 2. Bảng tổng hợp chỉ số (Quality Scorecard)",
           "| Tiêu chí | Kết quả thực tế | Ngưỡng yêu cầu | Đánh giá |", "| :--- | :--- | :--- | :--- |"]
    out += [f"| {r['name']} | {r['actual']} | {r['threshold']} | {'PASS' if r['pass'] else 'FAIL'} |" for r in g["rows"]]
    out += ["", "### 3. Phân tích rủi ro còn lại (Residual Risks)"] + [f"- {x}" for x in g.get("residual_risks", [])]
    out += ["", "### 4. Hành động cần thực hiện trước khi Deploy"] + [f"- [ ] {x}" for x in g.get("actions", [])]
    return "\n".join(out)
