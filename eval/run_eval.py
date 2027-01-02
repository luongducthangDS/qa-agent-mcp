"""Eval. python -m eval.run_eval [--runs 3] [--offline]

- regression (offline, deterministic): 16 mutations of demo-shop; gold = tests that really fail on the full suite.
- defect: the same mutations' pytest logs through triage with an in-memory Jira; signature-only vs + LLM.
- requirement / testgen (LLM): seed/stories.json with planted gaps.
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from qa_agents import defect, requirement, testgen
from qa_agents.client import ScriptedTools
from qa_agents.impact import Index, analyze, nodeid
from qa_agents.llm import ROOT, Usage, get_llm

APP = ROOT / "demo-shop"
WORK = ROOT / "eval" / "_work"
MUTATIONS = json.loads((ROOT / "eval" / "mutations.json").read_text(encoding="utf-8"))
SEED = json.loads((ROOT / "seed" / "stories.json").read_text(encoding="utf-8"))


# ------------------------------------------------------------------ mutation runs

def validate_inputs(stories: list[dict], mutations: list[dict]) -> None:
    for label, records in (("stories", stories), ("mutations", mutations)):
        ids = [record.get("id") for record in records]
        if not ids or any(not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", key) for key in ids):
            raise ValueError(f"{label}: missing or invalid ID")
        if len(set(ids)) != len(ids):
            raise ValueError(f"{label}: duplicate ID")
    for story in stories:
        quotes = story["planted"]
        if not isinstance(quotes, list) or any(not quote or quote not in story["description"] for quote in quotes):
            raise ValueError(f"{story['id']}: planted quote missing from description")
    if not any(story["planted"] for story in stories) or not any(not story["planted"] for story in stories):
        raise ValueError("stories: expected both planted gaps and a control story")


def mutate(m: dict) -> tuple[Path, str]:
    d = WORK / m["id"]
    shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(APP, d / "demo-shop", ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    f = d / "demo-shop" / m["file"]
    old = f.read_text(encoding="utf-8")
    if not m["find"] or old.count(m["find"]) != 1:
        raise ValueError(f"{m['id']}: expected exactly one matching site")
    new = old.replace(m["find"], m["replace"], 1)
    f.write_text(new, encoding="utf-8")
    diff = "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                        f"a/demo-shop/{m['file']}", f"b/demo-shop/{m['file']}"))
    return d, diff


def run_pytest(d: Path) -> tuple[set[str], str]:
    p = subprocess.run([sys.executable, "-m", "pytest", "demo-shop/tests", "-q", "--tb=short", "-rf", "-p", "no:cacheprovider"],
                       cwd=d, capture_output=True, text=True, encoding="utf-8", errors="replace")
    failed = {m.removeprefix("demo-shop/") for m in re.findall(r"^FAILED (.+?::[^\[\s]+)", p.stdout, re.M)}
    (d / "pytest.log").write_text(p.stdout, encoding="utf-8")
    if p.returncode not in (0, 1) or (p.returncode == 1 and not failed) or re.search(r"^ERROR ", p.stdout, re.M):
        raise RuntimeError(f"{d.name}: invalid pytest evidence (exit {p.returncode}). See {d / 'pytest.log'}")
    return failed, p.stdout


def prepare() -> list[dict]:
    validate_inputs(SEED["stories"], MUTATIONS)
    rows = []
    for m in MUTATIONS:
        d, diff = mutate(m)
        failed, log = run_pytest(d)
        rows.append({**m, "dir": d, "diff": diff, "failed": failed, "log": log})
    return rows


# ------------------------------------------------------------------ regression

def eval_regression(rows: list[dict]) -> dict:
    all_tests = {nodeid(t) for t in Index(APP).tests}
    per, totals = [], {"agent": [0, 0, 0], "module": [0, 0, 0]}  # caught, failing, selected
    for r in rows:
        t0 = time.perf_counter()
        sel = set(analyze(r["diff"], r["dir"] / "demo-shop", "demo-shop/").selected)
        ms = (time.perf_counter() - t0) * 1000
        stem = Path(r["file"]).stem
        mod = {t for t in all_tests if t.startswith(f"tests/test_{stem}.py::")}
        row = {"id": r["id"], "desc": r["desc"], "failing": len(r["failed"]), "ms": round(ms, 1)}
        for name, s in (("agent", sel), ("module", mod)):
            caught = len(r["failed"] & s)
            row[name] = {"selected": len(s), "caught": caught, "missed": sorted(r["failed"] - s)}
            totals[name][0] += caught
            totals[name][1] += len(r["failed"])
            totals[name][2] += len(s)
        per.append(row)
    n, buggy = len(rows), [r for r in rows if r["failed"]]
    summary = {}
    for name, (caught, failing, selected) in totals.items():
        summary[name] = {"safety_recall": caught / failing if failing else 1.0,
                         "mutants_fully_caught": sum(not p[name]["missed"] for p in per if p["failing"]),
                         "mutants_with_failures": len(buggy),
                         "mean_selected": selected / n, "mean_reduction": 1 - selected / n / len(all_tests)}
    summary["total_tests"] = len(all_tests)
    return {"summary": summary, "per_mutation": per}


# ------------------------------------------------------------------ defect

class FakeJira:
    def __init__(self):
        self.issues: list[dict] = []
        self.comments: list[tuple[str, str]] = []
        self.current = None

    def search(self, jql: str, max_results: int = 20):
        if m := re.search(r'labels = "(sig-\w+)"', jql):
            return [i for i in self.issues if m.group(1) in i["labels"]][:max_results]
        return list(reversed(self.issues))[:max_results]

    def create(self, summary, description, issue_type="Bug", priority=None, labels=None):
        key = f"SHOP-{100 + len(self.issues)}"
        self.issues.append({"key": key, "summary": summary, "description": description, "labels": labels or [],
                            "priority": priority, "status": "To Do", "bug": self.current})
        return {"key": key}

    def comment(self, key, body):
        self.comments.append((key, self.current))
        return {"id": str(len(self.comments))}

    def tools(self):
        return ScriptedTools(search_jira_issues=self.search, create_jira_issue=self.create, add_jira_comment=self.comment)


def eval_defect(rows: list[dict], llm) -> dict:
    jira, tools = FakeJira(), None
    tools = jira.tools()
    buggy = [r for r in rows if r["failed"]]
    first, replay = [], []
    for phase, out in (("first", first), ("replay", replay)):
        for r in buggy:
            jira.current = r["id"]
            before_i, before_c = len(jira.issues), len(jira.comments)
            res = defect.run(r["log"], tools, llm, r["dir"], env="eval", apply=True)
            new = jira.issues[before_i:]
            linked = [b for k, b in jira.comments[before_c:]]
            dup_targets = [next((i["bug"] for i in jira.issues if i["key"] == b["duplicate_of"]), None)
                           for b in res["bugs"] if b["duplicate_of"]]
            hints = [next((i["bug"] for i in jira.issues if i["key"] == b.get("suspected_duplicate")), None)
                     for b in res["bugs"] if b.get("suspected_duplicate")]
            out.append({"id": r["id"], "groups": len(res["bugs"]), "new_tickets": len(new),
                        "hints": len(hints), "hints_right": sum(h == r["id"] for h in hints),
                        "tests_failed": sum(len(b["tests"]) for b in res["bugs"]),
                        "dups": len(dup_targets), "wrong_dups": sum(t != r["id"] for t in dup_targets),
                        "with_app_frame": sum(not b["location"].split(":")[0].split("/")[-1].startswith("test_") for b in res["bugs"]),
                        "root_in_mutated_file": sum(b["location"].startswith(f"demo-shop/{r['file']}") for b in res["bugs"]),
                        "by": [b["dedupe"] for b in res["bugs"]]})
    n = len(buggy)
    return {"bugs": n,
            "tickets_per_bug": sum(x["new_tickets"] for x in first) / n,
            "bugs_with_one_ticket": sum(x["new_tickets"] == 1 for x in first),
            "wrong_merges": sum(x["wrong_dups"] for x in first),
            "replay_wrong_links": sum(x["wrong_dups"] for x in replay),
            "llm_hints": sum(x["hints"] for x in first), "llm_hints_right": sum(x["hints_right"] for x in first),
            "replay_groups": sum(x["groups"] for x in replay),
            "replay_new_tickets": sum(x["new_tickets"] for x in replay),
            "replay_dedupe_rate": 1 - sum(x["new_tickets"] for x in replay) / max(sum(x["groups"] for x in replay), 1),
            "groups_first": sum(x["groups"] for x in first),
            "groups_with_app_frame": sum(x["with_app_frame"] for x in first),
            "root_in_mutated_file": sum(x["root_in_mutated_file"] for x in first) / max(sum(x["with_app_frame"] for x in first), 1),
            "first": first, "replay": replay}


# ------------------------------------------------------------------ requirement / testgen

def overlaps(quote: str, phrase: str) -> bool:
    q, p = requirement.norm(quote), requirement.norm(phrase)
    return p in q or (len(q) >= 6 and q in p)


def eval_requirement(llm) -> dict:
    rules = [{"key": "SHOP-RULES", **SEED["system_rules"]}]
    rows = []
    for s in SEED["stories"]:
        r = requirement.analyze_story({"key": s["id"], "summary": s["summary"], "description": s["description"]}, rules, llm)
        found = [p for p in s["planted"] if any(overlaps(i["quote"], p) for i in r["issues"])]
        rows.append({"id": s["id"], "planted": len(s["planted"]), "found": len(found), "missed": sorted(set(s["planted"]) - set(found)),
                     "issues": len(r["issues"]), "rejected_quotes": len(r["rejected"]), "readiness": r["readiness"]})
    planted = sum(x["planted"] for x in rows)
    total_q = sum(x["issues"] + x["rejected_quotes"] for x in rows)
    return {"recall": sum(x["found"] for x in rows) / planted, "found": sum(x["found"] for x in rows), "planted": planted,
            "valid_quote_rate": sum(x["issues"] for x in rows) / max(total_q, 1),
            "control_issues": next(x["issues"] for x in rows if x["id"] == "S6"),
            "conflict_blocked": [x["id"] for x in rows if x["readiness"] == "Blocked"], "stories": rows}


def eval_testgen(llm) -> dict:
    rows = []
    for s in SEED["stories"]:
        r = testgen.generate({"key": s["id"], "summary": s["summary"], "description": s["description"]}, llm)
        cov = r["coverage"]
        rows.append({"id": s["id"], "cases": len(r["cases"]), "layers": cov["layers"], "required": list(r["required"]),
                     "retried": r["retried"], "complete": not cov["missing_layers"] and not cov["missing_boundaries"],
                     "missing": cov["missing_boundaries"]})
    return {"complete": sum(x["complete"] for x in rows), "stories": len(rows),
            "retried": sum(x["retried"] for x in rows), "mean_cases": sum(x["cases"] for x in rows) / len(rows), "rows": rows}


# ------------------------------------------------------------------ report

def pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def report(res: dict) -> str:
    reg = res["regression"]
    s = reg["summary"]
    out = ["# Eval report", "", f"Ngày chạy: {res['date']}. Dữ liệu hư cấu (demo-shop, seed/stories.json). "
           f"Số trong README lấy từ file này.", "",
           "## 1. Regression scope (tất định, offline)",
           f"{len(reg['per_mutation'])} mutation (bug cấy) trên demo-shop, {s['total_tests']} test function. "
           "Gold = test thật sự fail khi chạy full suite.", "",
           "| Cách chọn | Safety recall (test fail được chọn) | Mutation bắt đủ | TB test chọn | Giảm số test |",
           "|---|---|---|---|---|",
           f"| Chạy tất cả | 100.0% | {s['agent']['mutants_with_failures']}/{s['agent']['mutants_with_failures']} | {s['total_tests']} | 0.0% |"]
    for name, label in (("module", "Cùng module (tests/test_<module>.py)"), ("agent", "**Agent (call graph)**")):
        x = s[name]
        out.append(f"| {label} | {pct(x['safety_recall'])} | {x['mutants_fully_caught']}/{x['mutants_with_failures']} | "
                   f"{x['mean_selected']:.1f} | {pct(x['mean_reduction'])} |")
    out += ["", "| Mutation | Mô tả | Test fail | Agent chọn | Agent bỏ sót | Module chọn | Module bỏ sót |", "|---|---|---|---|---|---|---|"]
    out += [f"| {p['id']} | {p['desc']} | {p['failing']} | {p['agent']['selected']} | {len(p['agent']['missed'])} | "
            f"{p['module']['selected']} | {len(p['module']['missed'])} |" for p in reg["per_mutation"]]
    for n, (name, d) in enumerate(res["defect"].items()):
        out += ["", f"## 2{'ab'[n]}. Defect triage ({name})",
                f"{d['bugs']} bug cấy có test fail; Jira giả lập trong bộ nhớ. Lượt 1 tạo ticket, lượt 2 phát lại cùng log.", "",
                f"- Ticket mới mỗi bug ở lượt 1: {d['tickets_per_bug']:.2f} (lý tưởng 1,00); bug ra đúng 1 ticket: {d['bugs_with_one_ticket']}/{d['bugs']}",
                f"- Gộp nhầm sang bug khác (tự động, theo chữ ký): {d['wrong_merges']}",
                f"- LLM nghi trùng với bug cũ (chỉ gợi ý, không tự liên kết): {d['llm_hints']}, đúng {d['llm_hints_right']}",
                f"- Lượt phát lại: {d['replay_groups']} nhóm lỗi, tạo mới {d['replay_new_tickets']} (tỉ lệ nhận ra trùng {pct(d['replay_dedupe_rate'])})",
                f"- Nhóm lỗi có frame trong code app (crash): {d['groups_with_app_frame']}/{d['groups_first']}; "
                f"trong đó vị trí gốc nằm đúng file bị cấy bug: {pct(d['root_in_mutated_file'])}. Còn lại là assertion, vị trí = test."]
    if "requirement" in res:
        runs = res["requirement"]
        out += ["", f"## 3. Requirement ({len(runs)} lần chạy)", "",
                "| Lần | Recall lỗ hổng cấy | Quote hợp lệ | Vấn đề ở story đối chứng S6 | Story bị Blocked |", "|---|---|---|---|---|"]
        out += [f"| {i} | {r['found']}/{r['planted']} ({pct(r['recall'])}) | {pct(r['valid_quote_rate'])} | {r['control_issues']} | "
                f"{', '.join(r['conflict_blocked']) or '-'} |" for i, r in enumerate(runs, 1)]
        out += ["", "Lỗ hổng bị bỏ sót (lần 1): " + "; ".join(f"{x['id']}: {x['missed']}" for x in runs[0]["stories"] if x["missed"]) or "không"]
    if "testgen" in res:
        runs = res["testgen"]
        out += ["", f"## 4. Test case generator ({len(runs)} lần chạy)", "",
                "| Lần | Story đủ 3 tầng + đủ ca biên | Cần bổ sung 1 lần | TB số case |", "|---|---|---|---|"]
        out += [f"| {i} | {r['complete']}/{r['stories']} | {r['retried']} | {r['mean_cases']:.1f} |" for i, r in enumerate(runs, 1)]
    if res.get("llm"):
        out += ["", f"LLM: {res['llm']['calls']} lượt gọi, {res['llm']['in']} token vào, {res['llm']['out']} token ra; model {res['llm']['models']}."]
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--offline", action="store_true", help="skip every LLM part")
    ap.add_argument("--only-defect", action="store_true", help="LLM part: defect triage only")
    a = ap.parse_args()
    rows = prepare()
    res = {"date": time.strftime("%Y-%m-%d"), "regression": eval_regression(rows), "defect": {}}
    res["defect"]["chỉ chữ ký"] = eval_defect(rows, None)
    llm = None if a.offline else get_llm()
    if llm:
        from qa_agents.llm import MODELS
        res["defect"]["chữ ký + LLM"] = eval_defect(rows, llm)
        if not a.only_defect:
            res["requirement"] = [eval_requirement(llm) for _ in range(a.runs)]
            res["testgen"] = [eval_testgen(llm) for _ in range(a.runs)]
        res["llm"] = {"calls": Usage.calls, "in": Usage.in_tokens, "out": Usage.out_tokens, "models": ",".join(MODELS)}
    for r in rows:
        r.pop("log"), r.pop("dir")
        r["failed"] = sorted(r["failed"])
    (ROOT / "eval" / "results.json").write_text(json.dumps({**res, "mutations": rows}, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    (ROOT / "eval" / "REPORT.md").write_text(report(res), encoding="utf-8")
    print(report(res))
    agent = res["regression"]["summary"]["agent"]
    if not agent["mutants_with_failures"] or agent["safety_recall"] < 1:
        raise SystemExit("Regression scope missed failing tests or the evaluation contained no failing mutation.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
