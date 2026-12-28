"""Seed Jira + Qase through the MCP server (same tools the agents use).

python scripts/seed.py            # dry-run: show what would be created
python scripts/seed.py --apply    # create; skips what already exists (labels `seed-<id>` in Jira, case titles in Qase)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from qa_agents.client import MCPTools  # noqa: E402
from qa_agents.impact import Index, nodeid  # noqa: E402
from qa_agents.llm import ROOT  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    seed = json.loads((ROOT / "seed" / "stories.json").read_text(encoding="utf-8"))
    items = [("RULES", "Task", seed["system_rules"]["summary"], seed["system_rules"]["description"], ["system-rules", "seed-RULES"])]
    items += [(s["id"], "Story", s["summary"], s["description"], ["seed", f"seed-{s['id']}"]) for s in seed["stories"]]
    by_file: dict[str, list[str]] = {}
    for t in Index(ROOT / "demo-shop").tests:
        by_file.setdefault(t.file, []).append(nodeid(t))

    with MCPTools() as tools:
        for sid, itype, summary, desc, labels in items:
            found = tools.call("search_jira_issues", jql=f'labels = "seed-{sid}"', max_results=1)
            if found:
                print(f"Jira  {sid}: đã có {found[0]['key']}")
            elif a.apply:
                print(f"Jira  {sid}: tạo {tools.call('create_jira_issue', summary=summary, description=desc, issue_type=itype, labels=labels)['key']}")
            else:
                print(f"Jira  {sid}: DRY-RUN tạo {itype} '{summary}'")
        existing = {c["title"] for c in tools.call("list_test_cases")}
        for file, ids in sorted(by_file.items()):
            new = [i for i in sorted(ids) if i not in existing]
            if not new:
                print(f"Qase  {file}: đủ {len(ids)} case")
            elif a.apply:
                r = tools.call("export_testcases", suite_title=file,
                               cases=[{"title": i, "tags": ["automated", "regression"]} for i in new])
                print(f"Qase  {file}: tạo {len(r['ids'])} case trong suite {r['suite_id']}")
            else:
                print(f"Qase  {file}: DRY-RUN tạo {len(new)} case")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
