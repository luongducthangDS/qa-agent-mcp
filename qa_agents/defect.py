"""Defect Triage Agent: pytest/CI log -> grouped failures -> dedupe vs Jira -> bug draft (create/comment with --apply)."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from qa_agents.client import ToolCallError
from qa_agents.llm import prompt
from qa_agents.logparse import Failure, parse

OPEN_BUGS = 'project = {p} AND issuetype = Bug AND statusCategory != Done ORDER BY created DESC'
JIRA_PRIORITY = {"Critical": "Highest", "Major": "High", "Minor": "Medium"}


class BugDraft(BaseModel):
    duplicate_of: str | None
    duplicate_reason: str
    summary: str
    severity: Literal["Critical", "Major", "Minor"]
    severity_reason: str
    root_cause: str
    steps: list[str]
    expected: str
    actual: str


def source_excerpt(repo_root: Path, f: Failure, radius: int = 8) -> str:
    r = f.root
    path = repo_root / r.file if r else None
    if not path or not path.exists():
        return "(không có mã nguồn)"
    lines = path.read_text(encoding="utf-8").splitlines()
    lo, hi = max(r.line - radius, 1), min(r.line + radius, len(lines))
    return "\n".join(f"{'>' if i == r.line else ' '}{i:4} {lines[i - 1]}" for i in range(lo, hi + 1))


def template_draft(group: list[Failure]) -> BugDraft:
    f = group[0]
    where = f.root.func if f.root else f.test.split("::")[-1]
    return BugDraft(duplicate_of=None, duplicate_reason="không có LLM", severity="Major",
                    summary=f"[{f.root.file.split('/')[-1] if f.root else 'test'}] {where}() phát sinh {f.exc_type}",
                    severity_reason="mặc định khi không có LLM", root_cause=f"{f.exc_type}: {f.message}",
                    steps=[f"Chạy test {x.test}" for x in group], expected="Test pass", actual=f"{f.exc_type}: {f.message}")


def _search(tools, jql: str, n: int, notes: list[str]) -> list[dict]:
    try:
        return tools.call("search_jira_issues", jql=jql, max_results=n)
    except ToolCallError as e:  # Jira not configured: triage still runs, dedupe is skipped and reported
        if not notes:
            notes.append(f"Không đọc được Jira nên bỏ qua kiểm tra trùng: {str(e)[:150]}")
        return []


def triage(failures: list[Failure], tools, llm, repo_root: Path, env: str, notes: list[str] | None = None) -> list[dict]:
    project = os.getenv("JIRA_PROJECT", "SHOP")
    notes = [] if notes is None else notes
    groups: dict[str, list[Failure]] = {}
    for f in failures:
        groups.setdefault(f.signature, []).append(f)
    out = []
    for sig, group in groups.items():
        f = group[0]
        exact = _search(tools, f'project = {project} AND labels = "sig-{sig}"', 5, notes)
        if exact:  # same exception at the same root function: duplicate by code, no LLM needed
            out.append({"signature": sig, "signatures": [sig], "tests": [x.test for x in group], "location": f.location, "exc": f.exc_type,
                        "message": f.message, "dedupe": "signature", "duplicate_of": exact[0]["key"], "draft": None})
            continue
        candidates = _search(tools, OPEN_BUGS.format(p=project), 20, notes)
        # groups already triaged in this run are candidates too (RUN-n): one bug often fails several tests
        # with different assertion messages, and Jira only sees them after apply.
        local = {f"RUN-{i}": b for i, b in enumerate(out, 1) if b["draft"] and not b["duplicate_of"]}
        candidates = candidates + [{"key": k, "priority": b["draft"]["severity"], "summary": b["draft"]["summary"],
                                    "description": f"(cùng lần chạy) {b['exc']}: {b['message']} tại {b['location']}; "
                                                   f"tests: {', '.join(b['tests'])}"} for k, b in local.items()]
        if llm is None:
            draft = template_draft(group)
        else:
            cand_txt = "\n".join(f"- {c['key']} [{c.get('priority')}] {c['summary']}\n  {c['description'][:400]}"
                                 for c in candidates) or "(không có bug mở)"
            tb = "\n".join(f.text.splitlines()[-40:])
            user = (f"# NHÓM LỖI (signature {sig})\nException: {f.exc_type}: {f.message}\nVị trí gốc (từ log): {f.location}\n"
                    f"Tests lỗi: {', '.join(x.test for x in group)}\nMôi trường: {env}\n\n# TRACEBACK (rút gọn)\n{tb}\n\n"
                    f"# MÃ NGUỒN QUANH VỊ TRÍ LỖI\n{source_excerpt(repo_root, f)}\n\n# BUG ĐANG MỞ TRÊN JIRA\n{cand_txt}")
            draft = llm.json(user, BugDraft, prompt("defect"))
        keys = {c["key"] for c in candidates}
        dup = draft.duplicate_of if draft.duplicate_of in keys else None  # only keys we actually showed the model
        if dup in local:
            local[dup]["tests"] += [x.test for x in group]
            local[dup]["signatures"].append(sig)
            continue
        # A link to an existing Jira bug is made only by signature (code). In eval the LLM's cross-run duplicate
        # calls were wrong more often than right, so they are kept as a hint for the human, not acted on.
        out.append({"signature": sig, "signatures": [sig], "tests": [x.test for x in group], "location": f.location,
                    "exc": f.exc_type, "message": f.message, "http_status": f.http_status, "dedupe": None,
                    "duplicate_of": None, "suspected_duplicate": dup, "draft": draft.model_dump()})
    return out


def description(b: dict, env: str) -> str:
    d = b["draft"]
    return "\n".join([f"Severity: {d['severity']} ({d['severity_reason']})", f"Environment: {env}",
                      f"Root cause location: {b['location']}", f"Exception: {b['exc']}: {b['message']}",
                      f"Analysis: {d['root_cause']}", "", "Steps to Reproduce:"]
                     + [f"{i}. {s}" for i, s in enumerate(d["steps"], 1)]
                     + ["", f"Expected: {d['expected']}", f"Actual: {d['actual']}", ""]
                     + ([f"Có thể trùng (LLM đề xuất, cần người xác nhận): {b['suspected_duplicate']}", ""]
                        if b.get("suspected_duplicate") else [])
                     + [
                        "Failing tests:"] + [f"- {t}" for t in b["tests"]] + ["", "signatures: " + ", ".join(b["signatures"])])


def apply_jira(bugs: list[dict], tools, env: str) -> None:
    for b in bugs:
        if b["duplicate_of"]:
            b["jira"] = tools.call("add_jira_comment", key=b["duplicate_of"],
                                   body=f"[qa-agent] Gặp lại lỗi ({env}): {b['exc']} tại {b['location']}\nTests: "
                                        + ", ".join(b["tests"]))
        else:
            d = b["draft"]
            b["jira"] = tools.call("create_jira_issue", summary=d["summary"], description=description(b, env),
                                   issue_type="Bug", priority=JIRA_PRIORITY[d["severity"]],
                                   labels=["qa-agent"] + [f"sig-{x}" for x in b["signatures"]])


def run(log: str, tools, llm, repo_root: Path, env: str = "CI", apply: bool = False, pr: int | None = None) -> dict:
    notes: list[str] = []
    bugs = triage(parse(log), tools, llm, repo_root, env, notes)
    r = {"env": env, "bugs": bugs, "notes": notes}
    if apply and pr:
        r["pr_comment"] = tools.call("comment_pr", pr_number=pr, body=render(r))  # CI: draft on the PR, no Jira write
    elif apply:
        apply_jira(bugs, tools, env)
    return r


def render(r: dict) -> str:
    if not r["bugs"]:
        return "Không tìm thấy test lỗi trong log."
    out = [f"# Defect triage ({r['env']}): {len(r['bugs'])} lỗi gốc từ {sum(len(b['tests']) for b in r['bugs'])} test fail", ""]
    for b in r["bugs"]:
        how = f"DUPLICATE of {b['duplicate_of']} ({b['dedupe']})" if b["duplicate_of"] else "NEW"
        out += [f"## {b['exc']} tại `{b['location']}`", f"Dedupe: **{how}** · signature `sig-{b['signature']}`"]
        if b["draft"] and not b["duplicate_of"]:
            d = b["draft"]
            out += ["- **Issue Type:** Bug", f"- **Summary:** {d['summary']}",
                    f"- **Severity / Priority:** {d['severity']} / {JIRA_PRIORITY[d['severity']]} ({d['severity_reason']})",
                    f"- **Environment:** {r['env']}", f"- **Root Cause:** `{b['location']}`: {d['root_cause']}",
                    "- **Steps to Reproduce:**"] + [f"  {i}. {s}" for i, s in enumerate(d["steps"], 1)] + \
                   [f"- **Expected:** {d['expected']}", f"- **Actual:** {d['actual']}"]
        if b.get("suspected_duplicate"):
            out.append(f"- **Có thể trùng:** {b['suspected_duplicate']} (LLM đề xuất, cần người xác nhận)")
        out.append("- **Tests lỗi:** " + ", ".join(f"`{t}`" for t in b["tests"]))
        if "jira" in b:
            out.append(f"- Jira: {b['jira']}")
        out.append("")
    out += [f"_{n}_" for n in r.get("notes", [])]
    if not any("jira" in b for b in r["bugs"]) and "pr_comment" not in r:
        out.append("DRY-RUN: chưa ghi Jira. Thêm --apply để tạo bug / comment vào bug trùng.")
    return "\n".join(out)
