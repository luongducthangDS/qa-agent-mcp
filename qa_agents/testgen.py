"""Test Case Generator: story -> happy/negative/boundary cases; coverage checked in code; export to Qase."""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel

from qa_agents.llm import prompt


class Step(BaseModel):
    action: str
    expected_result: str


class Case(BaseModel):
    layer: Literal["happy", "negative", "boundary"]
    title: str
    priority: Literal["low", "medium", "high", "critical"]
    preconditions: str
    steps: list[Step]


class Cases(BaseModel):
    cases: list[Case]


NUM = r"(\d[\d.,_]*)"
RANGE = re.compile(rf"(?:từ|from|between)\s+{NUM}\s*(?:đến|tới|to|and|-|–)\s*{NUM}", re.I)
MAX = re.compile(rf"(?:tối đa|không quá|không vượt quá|max(?:imum)?|at most|up to)\s+{NUM}", re.I)
MIN = re.compile(rf"(?:tối thiểu|ít nhất|từ|min(?:imum)?|at least)\s+{NUM}(?!\s*(?:đến|tới|to|-|–)\s*\d)", re.I)
ANY_NUM = re.compile(r"(?<![\w.,])-?\d[\d.,_]*")


def to_int(s: str) -> int | None:
    # ponytail: '.' and ',' are read as thousand separators (VN style); decimals are not supported.
    digits = re.sub(r"[.,_]", "", s.rstrip(".,"))
    return int(digits) if re.fullmatch(r"-?\d+", digits) else None


def required_boundaries(text: str) -> dict[str, list[int]]:
    """Numeric constraints in the AC -> values a boundary case must use: {"1..99": [0, 1, 99, 100]}."""
    req = {}
    for m in RANGE.finditer(text):
        lo, hi = to_int(m.group(1)), to_int(m.group(2))
        if lo is not None and hi is not None and lo < hi:
            req[f"{lo}..{hi}"] = [lo - 1, lo, hi, hi + 1]
    for m in MAX.finditer(text):
        if (hi := to_int(m.group(1))) is not None and not any(k.endswith(f"..{hi}") for k in req):
            req[f"<={hi}"] = [hi, hi + 1]
    for m in MIN.finditer(text):
        if (lo := to_int(m.group(1))) is not None and not any(k.startswith(f"{lo}..") for k in req):
            req[f">={lo}"] = [lo - 1, lo]
    return req


def case_numbers(c: Case) -> set[int]:
    text = " ".join([c.title, c.preconditions] + [s.action + " " + s.expected_result for s in c.steps])
    return {n for m in ANY_NUM.findall(text) if (n := to_int(m)) is not None}


def coverage(cases: list[Case], required: dict[str, list[int]]) -> dict:
    layers = {k: sum(c.layer == k for c in cases) for k in ("happy", "negative", "boundary")}
    used = set().union(*(case_numbers(c) for c in cases)) if cases else set()
    missing = {k: [v for v in vals if v not in used] for k, vals in required.items()}
    return {"layers": layers, "missing_layers": [k for k, v in layers.items() if v == 0],
            "missing_boundaries": {k: v for k, v in missing.items() if v}}


def dedupe(cases: list[Case]) -> list[Case]:
    seen, out = set(), []
    for c in cases:
        k = re.sub(r"\W+", " ", c.title.casefold()).strip()
        if k not in seen:
            seen.add(k)
            out.append(c)
    return out


def generate(story: dict, llm) -> dict:
    text = f"{story['summary']}\n{story['description']}"
    required = required_boundaries(text)
    sys_prompt = prompt("testgen")
    cases = llm.json(f"# USER STORY {story['key']}\n{text}", Cases, sys_prompt).cases
    cov = coverage(cases, required)
    retried = False
    if cov["missing_layers"] or cov["missing_boundaries"]:  # one targeted top-up, then report what is still missing
        retried = True
        gap = (f"Thiếu tầng: {cov['missing_layers']}. " if cov["missing_layers"] else "") + \
              (f"Thiếu ca biên dùng đúng các giá trị: {cov['missing_boundaries']}." if cov["missing_boundaries"] else "")
        have = "\n".join(f"- [{c.layer}] {c.title}" for c in cases)
        extra = llm.json(f"# USER STORY {story['key']}\n{text}\n\n# CASE ĐÃ CÓ\n{have}\n\n# YÊU CẦU\nChỉ sinh THÊM case còn thiếu. {gap}",
                         Cases, sys_prompt).cases
        cases = dedupe(cases + extra)
        cov = coverage(cases, required)
    return {"key": story["key"], "summary": story["summary"], "required": required, "retried": retried,
            "coverage": cov, "cases": [c.model_dump() for c in cases]}


def qase_payload(r: dict) -> list[dict]:
    return [{"title": c["title"], "preconditions": c["preconditions"],
             "tags": [c["layer"], f"priority-{c['priority']}", r["key"]], "steps": c["steps"]} for c in r["cases"]]


def run(key: str, tools, llm, apply: bool = False) -> dict:
    r = generate(tools.call("get_jira_issue", key=key), llm)
    if apply:
        r["export"] = tools.call("export_testcases", suite_title=f"{key}: {r['summary']}"[:255], cases=qase_payload(r))
    return r


def render(r: dict) -> str:
    cov = r["coverage"]
    out = [f"# Test cases: {r['key']} {r['summary']}", "", "| # | Tầng | Ưu tiên | Tiêu đề | Số bước |", "|---|---|---|---|---|"]
    out += [f"| {i} | {c['layer']} | {c['priority']} | {c['title']} | {len(c['steps'])} |" for i, c in enumerate(r["cases"], 1)]
    out += ["", f"Coverage: happy/negative/boundary = {cov['layers']['happy']}/{cov['layers']['negative']}/{cov['layers']['boundary']}; "
                f"ràng buộc số: {list(r['required']) or 'không có'}; biên thiếu: {cov['missing_boundaries'] or 'không'}"
                + (" (sau 1 lần bổ sung)" if r["retried"] else "")]
    if "export" in r:
        out.append(f"Đã đẩy {len(r['export']['ids'])} case lên Qase, suite {r['export']['suite_id']}.")
    else:
        out.append(f"DRY-RUN: sẽ gọi export_testcases({len(r['cases'])} case). Thêm --apply để ghi lên Qase.")
    return "\n".join(out)
