"""Requirement Agent: Jira story -> ambiguity / gap list with verbatim quotes + extra Gherkin AC."""
from __future__ import annotations

import os
import re
from typing import Literal

from pydantic import BaseModel, Field

from qa_agents.llm import prompt


class Issue(BaseModel):
    id: str
    category: Literal["clarity", "completeness", "consistency", "testability"]
    quote: str = Field(description="verbatim excerpt copied from the story")
    risk: str
    question: str


class Gherkin(BaseModel):
    title: str
    given: str
    when: str
    then: str


class ReqOut(BaseModel):
    score: int = Field(ge=0, le=10)
    readiness: Literal["Ready", "Needs Clarification", "Blocked"]
    issues: list[Issue]
    gherkin: list[Gherkin]


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("“", '"').replace("”", '"')).strip().casefold()


def system_rules(tools) -> list[dict]:
    project = os.getenv("JIRA_PROJECT", "SHOP")
    return tools.call("search_jira_issues", jql=f'project = {project} AND labels = "system-rules"', max_results=10)


def analyze_story(story: dict, rules: list[dict], llm) -> dict:
    text = f"{story['summary']}\n{story['description']}"
    rules_txt = "\n\n".join(f"[{r['key']}] {r['summary']}\n{r['description']}" for r in rules) or "(không có)"
    out: ReqOut = llm.json(f"# LUẬT HỆ THỐNG HIỆN CÓ\n{rules_txt}\n\n# USER STORY {story['key']}\n{text}",
                           ReqOut, prompt("requirement"))
    haystack = norm(text)
    valid = [i for i in out.issues if len(norm(i.quote)) >= 4 and norm(i.quote) in haystack]
    rejected = [i for i in out.issues if i not in valid]
    readiness = out.readiness
    if valid and readiness == "Ready":  # code, not the model, decides that open issues block "Ready"
        readiness = "Needs Clarification"
    if any(i.category == "consistency" for i in valid):
        readiness = "Blocked"
    return {"key": story["key"], "summary": story["summary"], "score": out.score, "readiness": readiness,
            "issues": [i.model_dump() for i in valid], "rejected": [i.model_dump() for i in rejected],
            "gherkin": [g.model_dump() for g in out.gherkin]}


def run(key: str, tools, llm) -> dict:
    return analyze_story(tools.call("get_jira_issue", key=key), system_rules(tools), llm)


def render(r: dict) -> str:
    out = [f"# Requirement review: {r['key']} {r['summary']}", "", "### 1. Đánh giá tổng quan",
           f"- Score: {r['score']}/10", f"- Ready for Dev: **{r['readiness']}**", "",
           "### 2. Danh sách câu hỏi cần làm rõ (Clarification Points)"]
    for i in r["issues"]:
        out += [f"- **Vấn đề {i['id']} ({i['category']}):** \"{i['quote']}\"",
                f"  - Rủi ro nếu bỏ qua: {i['risk']}", f"  - Đề xuất làm rõ cho BA/PO: {i['question']}"]
    if r["rejected"]:
        out.append(f"- _Đã loại {len(r['rejected'])} vấn đề vì trích dẫn không có nguyên văn trong story._")
    out += ["", "### 3. Đề xuất bổ sung Acceptance Criteria", "```gherkin"]
    for g in r["gherkin"]:
        out += [f"Scenario: {g['title']}", f"  Given {g['given']}", f"  When {g['when']}", f"  Then {g['then']}", ""]
    out.append("```")
    return "\n".join(out)
