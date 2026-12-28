"""MCP server: Jira Cloud, GitHub, Qase and local document agent QA tools.

Run: python -m qa_mcp.server   (stdio). Config from env / .env, see .env.example.
Write tools never decide on their own: agents call them only with --apply (docs/RULES.md).
"""
from __future__ import annotations

import os

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from qa_agents.llm import load_env
from qa_mcp import documind, enterprise

load_env()
mcp = MCPServer("qa-tools", instructions="QA tools over Jira, GitHub, Qase and local DocuMindAI/Enterprise evidence. "
                "Local project review tools are read-only; write tools change real systems.")
TRANSPORT: httpx.BaseTransport | None = None  # tests inject httpx.MockTransport
OPEN_BUGS_JQL = 'project = {p} AND issuetype = Bug AND statusCategory != Done ORDER BY created DESC'


def _env(name: str) -> str:
    v = os.getenv(name)
    if not v:
        raise ToolError(f"{name} is not set (see .env.example)")
    return v


def _client(base: str, **kw) -> httpx.Client:
    return httpx.Client(base_url=base, transport=TRANSPORT, timeout=60, follow_redirects=True, **kw)


def _check(r: httpx.Response) -> httpx.Response:
    if r.status_code >= 400:
        raise ToolError(f"HTTP {r.status_code} {r.request.method} {r.request.url.path}: {r.text[:500]}")
    return r


# ------------------------------------------------------------------ Jira

@mcp.tool()
def get_documind_scope(files: list[str]) -> dict:
    """READ ONLY: changed DocuMindAI files -> advisory tests, required RAG evals and re-ingest advice.
    Does not execute tests/evals. DOCUMIND_ROOT configures the trusted local checkout."""
    return documind.scope(files)


@mcp.tool()
def get_documind_quality(report: str, baseline: str = "reports/eval_baseline.json",
                         arm: str = "pre_filter", junit: str | None = None) -> dict:
    """READ ONLY: analyze saved DocuMind eval JSON and optional pytest JUnit XML, repo-relative paths.
    Reuses DocuMind's RAG gate. Missing/stale/incomparable evidence cannot approve a release."""
    return documind.quality(report, baseline, arm, junit)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
def review_enterprise_qa(files: list[str], report: str | None = None, baseline: str | None = None,
                         acl: str | None = None, agent_junit: str | None = None,
                         backend_junit: str | None = None) -> dict:
    """Review Enterprise Document Intelligence changes and saved QA evidence.

    All paths are relative to the checkout configured by ENTERPRISE_ROOT. Supply changed paths
    (or an empty list), eval_agent.py JSON, optional baseline, ACL E2E JSON, and pytest JUnit
    by service. Returns suggested checks, case changes and recorded quality gate results.
    Reads artifacts only; the output does not authorize a release.
    """
    return enterprise.review(files, report, baseline, acl, agent_junit, backend_junit)

def _jira() -> httpx.Client:
    return _client(_env("JIRA_URL").rstrip("/"), auth=(_env("JIRA_EMAIL"), _env("JIRA_TOKEN")),
                   headers={"Accept": "application/json"})


def adf_to_text(node) -> str:
    """Atlassian Document Format -> plain text; block nodes end with a newline."""
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    if node.get("type") == "text":
        return node.get("text", "")
    if node.get("type") == "hardBreak":
        return "\n"
    inner = "".join(adf_to_text(c) for c in node.get("content", []))
    if node.get("type") == "listItem":
        return "- " + inner
    if node.get("type") in {"paragraph", "heading", "codeBlock"}:
        return inner + "\n"
    return inner


def text_to_adf(text: str) -> dict:
    # ponytail: one paragraph per line, no markdown rendering; Jira shows it as plain text.
    paras = [{"type": "paragraph", "content": [{"type": "text", "text": line}]} if line else {"type": "paragraph"}
             for line in text.splitlines()]
    return {"type": "doc", "version": 1, "content": paras or [{"type": "paragraph"}]}


def _issue(raw: dict, desc_limit: int | None = None) -> dict:
    f = raw.get("fields", {})
    desc = adf_to_text(f.get("description")).strip()
    return {"key": raw["key"], "summary": f.get("summary", ""),
            "description": desc[:desc_limit] if desc_limit else desc,
            "status": (f.get("status") or {}).get("name"), "priority": (f.get("priority") or {}).get("name"),
            "labels": f.get("labels", []), "issuetype": (f.get("issuetype") or {}).get("name"),
            "created": f.get("created")}


FIELDS = "summary,description,status,priority,labels,issuetype,created"


@mcp.tool()
def get_jira_issue(key: str) -> dict:
    """Read one Jira issue (summary, description as text, status, priority, labels)."""
    with _jira() as c:
        return _issue(_check(c.get(f"/rest/api/3/issue/{key}", params={"fields": FIELDS})).json())


@mcp.tool()
def search_jira_issues(jql: str, max_results: int = 20) -> list[dict]:
    """Search Jira with JQL. Descriptions are truncated to 1500 chars."""
    with _jira() as c:
        r = _check(c.get("/rest/api/3/search/jql", params={"jql": jql, "maxResults": max_results, "fields": FIELDS}))
        return [_issue(i, 1500) for i in r.json().get("issues", [])]


@mcp.tool()
def create_jira_issue(summary: str, description: str, issue_type: str = "Bug",
                      priority: str | None = None, labels: list[str] | None = None) -> dict:
    """WRITE: create a Jira issue in JIRA_PROJECT. Returns key and browse URL."""
    fields = {"project": {"key": _env("JIRA_PROJECT")}, "summary": summary[:250],
              "description": text_to_adf(description), "issuetype": {"name": issue_type}, "labels": labels or []}
    if priority:
        fields["priority"] = {"name": priority}
    with _jira() as c:
        r = c.post("/rest/api/3/issue", json={"fields": fields})
        if r.status_code == 400 and "priority" in r.text and priority:
            fields.pop("priority")  # team-managed projects may hide priority on the create screen
            r = c.post("/rest/api/3/issue", json={"fields": fields})
        key = _check(r).json()["key"]
    return {"key": key, "url": f"{os.environ['JIRA_URL'].rstrip('/')}/browse/{key}"}


@mcp.tool()
def add_jira_comment(key: str, body: str) -> dict:
    """WRITE: add a comment to a Jira issue."""
    with _jira() as c:
        return {"id": _check(c.post(f"/rest/api/3/issue/{key}/comment", json={"body": text_to_adf(body)})).json()["id"]}


# ------------------------------------------------------------------ GitHub

def _gh() -> httpx.Client:
    return _client("https://api.github.com", headers={"Authorization": f"Bearer {_env('GITHUB_TOKEN')}",
                                                       "Accept": "application/vnd.github+json"})


@mcp.tool()
def get_pr_diff(pr_number: int) -> dict:
    """Unified diff, title and head SHA of a GitHub pull request in GITHUB_REPO."""
    repo = _env("GITHUB_REPO")
    with _gh() as c:
        pr = _check(c.get(f"/repos/{repo}/pulls/{pr_number}")).json()
        diff = _check(c.get(f"/repos/{repo}/pulls/{pr_number}", headers={"Accept": "application/vnd.github.diff"})).text
    return {"title": pr["title"], "head_sha": pr["head"]["sha"], "diff": diff}


@mcp.tool()
def comment_pr(pr_number: int, body: str) -> dict:
    """WRITE: comment on a GitHub pull request."""
    with _gh() as c:
        r = _check(c.post(f"/repos/{_env('GITHUB_REPO')}/issues/{pr_number}/comments", json={"body": body}))
    return {"url": r.json()["html_url"]}


@mcp.tool()
def fetch_failed_logs(run_id: int) -> dict:
    """Logs of the failed jobs of a GitHub Actions run (last 200k chars per job)."""
    repo = _env("GITHUB_REPO")
    with _gh() as c:
        jobs = _check(c.get(f"/repos/{repo}/actions/runs/{run_id}/jobs")).json()["jobs"]
        out = [{"name": j["name"], "log": _check(c.get(f"/repos/{repo}/actions/jobs/{j['id']}/logs")).text[-200_000:]}
               for j in jobs if j.get("conclusion") == "failure"]
    return {"run_id": run_id, "jobs": out}


# ------------------------------------------------------------------ Qase

def _qase() -> httpx.Client:
    return _client("https://api.qase.io/v1", headers={"Token": _env("QASE_TOKEN"), "Accept": "application/json"})


@mcp.tool()
def list_test_cases() -> list[dict]:
    """All test cases of QASE_PROJECT: id, title, suite_id, tags."""
    code, out, offset = _env("QASE_PROJECT"), [], 0
    with _qase() as c:
        while True:
            res = _check(c.get(f"/case/{code}", params={"limit": 100, "offset": offset})).json()["result"]
            out += [{"id": e["id"], "title": e["title"], "suite_id": e.get("suite_id"),
                     "tags": [t.get("title") if isinstance(t, dict) else t for t in e.get("tags") or []]}
                    for e in res["entities"]]
            offset += 100
            if offset >= res.get("filtered", res.get("total", 0)) or not res["entities"]:
                return out


@mcp.tool()
def export_testcases(suite_title: str, cases: list[dict]) -> dict:
    """WRITE: create a Qase suite and bulk-create cases in it.
    Each case: title, preconditions, tags[], steps[{action, expected_result}]."""
    code = _env("QASE_PROJECT")
    with _qase() as c:
        suite_id = _check(c.post(f"/suite/{code}", json={"title": suite_title})).json()["result"]["id"]
        body = {"cases": [{"title": k["title"][:255], "preconditions": k.get("preconditions", ""),
                           "tags": k.get("tags", []), "suite_id": suite_id, "steps": k.get("steps", [])}
                          for k in cases]}
        ids = _check(c.post(f"/case/{code}/bulk", json=body)).json()["result"]["ids"]
    return {"suite_id": suite_id, "ids": ids}


@mcp.tool()
def report_test_run(title: str, results: list[dict]) -> dict:
    """WRITE: create a Qase run for the given results and complete it.
    Each result: title (= Qase case title), status (passed|failed|skipped|blocked), comment, stacktrace."""
    code = _env("QASE_PROJECT")
    by_title = {c["title"]: c["id"] for c in list_test_cases()}
    matched = [(by_title[r["title"]], r) for r in results if r["title"] in by_title]
    with _qase() as c:
        run_id = _check(c.post(f"/run/{code}", json={"title": title, "cases": [i for i, _ in matched]})).json()["result"]["id"]
        rows = [{"case_id": i, "status": r["status"], "comment": r.get("comment"), "stacktrace": r.get("stacktrace")}
                for i, r in matched]
        for k in range(0, len(rows), 200):  # API cap: 200 results per request
            _check(c.post(f"/result/{code}/{run_id}/bulk", json={"results": rows[k:k + 200]}))
        _check(c.post(f"/run/{code}/{run_id}/complete"))
    return {"run_id": run_id, "reported": len(matched), "unmatched": [r["title"] for r in results if r["title"] not in by_title]}


@mcp.tool()
def get_release_metrics(qase_run_id: int, jql: str | None = None) -> dict:
    """Qase run stats + open Jira bugs (default: open Bugs in JIRA_PROJECT)."""
    with _qase() as c:
        run = _check(c.get(f"/run/{_env('QASE_PROJECT')}/{qase_run_id}")).json()["result"]
    s = run.get("stats", {})
    stats = {k: s.get(k, 0) for k in ("total", "passed", "failed", "blocked", "skipped", "untested", "invalid")}
    stats.update({k: v for k, v in (s.get("statuses") or {}).items() if isinstance(v, int)})
    bugs = search_jira_issues(jql or OPEN_BUGS_JQL.format(p=_env("JIRA_PROJECT")), 100)
    return {"run": {"id": qase_run_id, "title": run.get("title"), **stats}, "bugs": bugs}


if __name__ == "__main__":
    mcp.run()
