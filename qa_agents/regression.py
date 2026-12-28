"""Regression Scope Agent: PR diff (GitHub via MCP) -> tests to rerun, mapped to Qase cases. No LLM:
selection and the reason for each test (call chain) come from impact.py."""
from __future__ import annotations

import re

from qa_agents.client import ToolCallError
from qa_agents.impact import analyze

APP = "demo-shop"


def base_id(nodeid: str) -> str:
    return re.sub(r"\[.*\]$", "", nodeid)


def run(tools, app_root, pr: int | None = None, diff: str | None = None, prefix: str = APP + "/") -> dict:
    title = ""
    if diff is None:
        info = tools.call("get_pr_diff", pr_number=pr)
        diff, title = info["diff"], info["title"]
    imp = analyze(diff, app_root, prefix)
    try:
        cases = {c["title"]: c["id"] for c in tools.call("list_test_cases")}
        qase_note = ""
    except ToolCallError as e:  # Qase not configured: selection still works, only IDs are missing
        cases, qase_note = {}, f"Qase không đọc được: {str(e)[:120]}"
    rows = lambda d: [{"nodeid": n, "case_id": cases.get(n), "reason": why} for n, why in sorted(d.items())]
    return {"pr": pr, "title": title, "changed_files": imp.changed_files, "outside_app": imp.outside_app,
            "changed_functions": imp.changed_fns, "select_all": imp.select_all, "untested": imp.untested,
            "direct": rows(imp.direct), "integration": rows(imp.integration), "total": imp.total_tests,
            "selected": len(imp.selected), "pytest_args": [prefix + n for n in imp.selected], "qase_note": qase_note}


def render(r: dict) -> str:
    modules = sorted({f.split("::")[0] for f in r["changed_functions"]})
    out = [f"# Regression scope{' PR #' + str(r['pr']) if r['pr'] else ''} {r['title']}".rstrip(), "",
           "### 1. Tóm tắt thay đổi mã nguồn",
           f"- Số file thay đổi trong app: {len(r['changed_files'])} | Module bị tác động: {', '.join(modules) or 'không'}",
           f"- Hàm bị sửa: {', '.join(f.split('::')[1] for f in r['changed_functions']) or 'không'}"]
    if r["outside_app"]:
        out.append(f"- File ngoài app (không ảnh hưởng test app): {', '.join(r['outside_app'])}")
    if r["select_all"]:
        out.append(f"- **Chọn toàn bộ:** {r['select_all']}")
    if r["untested"]:
        out.append(f"- ⚠️ Hàm bị sửa nhưng KHÔNG test nào chạm tới: {', '.join(r['untested'])}")
    out += ["", "### 2. Khuyến nghị phạm vi kiểm thử hồi quy"]
    for label, key in (("Direct scope (cần test ngay)", "direct"), ("Integration scope (luồng tích hợp)", "integration")):
        out.append(f"- **{label}:** {len(r[key])}")
        out += [f"  - `{'C' + str(x['case_id']) if x['case_id'] else '-'}` {x['nodeid']}: {x['reason']}" for x in r[key]]
    pct = 100 * (1 - r["selected"] / r["total"]) if r["total"] else 0
    out += ["", "### 3. Tỷ lệ tối ưu hoá", f"- Tổng số test: {r['total']}",
            f"- Số test chỉ định chạy: {r['selected']} (giảm {pct:.1f}% số test)"]
    if r["qase_note"]:
        out.append(f"- {r['qase_note']}")
    return "\n".join(out)
