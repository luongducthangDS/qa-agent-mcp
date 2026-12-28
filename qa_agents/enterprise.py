"""Render the Enterprise QA tool's structured response for review."""


def _source(evidence: dict) -> str:
    s = evidence["source"]
    return f"Artifact `{s['path']}` · SHA256 `{s['sha256']}`"


def render(result: dict) -> str:
    out = ["# Enterprise Document Intelligence — QA review", "",
           "Review of saved evidence. Current release readiness requires a verified CI/eval run."]
    scope = result["scope"]
    if scope["files"]:
        out += ["", "## Changed files", *[f"- `{file}`" for file in scope["files"]], "", "Suggested checks",
                *[f"- `{check}`" for check in scope["checks"]]]
        if not scope["checks"]:
            out.append("No specific check mapped. Review the change and retain normal CI coverage.")
    if result["findings"]:
        out += ["", "## Findings", *[f"- {f}" for f in result["findings"]]]
    if result["pytest"]:
        out += ["", "## Pytest"]
        for service, j in result["pytest"].items():
            out += [f"- **{service}** — {j['status']}, {j['tests']} cases, {j['skipped']} skipped. {_source(j)}"]
            for failure in j["failures"]:
                message = " ".join(failure["message"].splitlines())
                out.append(f"  - `{failure['case']}` ({failure['kind']}) {message}")
    if acl := result.get("acl"):
        out += ["", "## ACL E2E", f"Saved {acl['mode']} run — {acl['passed']}/{acl['required']} without leaks "
                f"({acl['total']} cases reported, {acl['status']}).", _source(acl)]
        if acl["leak_case_ids"]:
            out.append("Flagged case indices: " + ", ".join(map(str, acl["leak_case_ids"])))
    if ev := result.get("eval"):
        out += ["", "## Agent eval", f"Dataset `{ev['dataset']}` · {ev['passed']}/{ev['total']} passed · "
                f"Recorded gate **{ev['recorded_gate'] or 'unavailable'}**", _source(ev)]
        if ev["failed_metrics"]:
            out += ["Metrics below their recorded thresholds", *[
                f"- `{row['metric']}` {row['value']} < {row['threshold']}" for row in ev["failed_metrics"]]]
        metrics = ["| Metric | Baseline | Report |", "| --- | ---: | ---: |"]
        before = ev.get("baseline", {})
        for metric, after in ev["metrics"].items():
            value = before.get("metrics", {}).get(metric)
            if value is not None or after is not None:
                metrics.append(f"| {metric} | {value if value is not None else '—'} | "
                               f"{after if after is not None else '—'} |")
        if before:
            out += [f"Baseline {before['passed']}/{before['total']} passed. {_source(before)}"]
        out += ["", *metrics, ""]
        if comparison := ev.get("comparison"):
            if comparison["status"] == "incomparable":
                out.append(comparison["reason"])
            else:
                regressions = comparison["regressions"]
                improvements = comparison["improvements"]
                out += [f"Paired cases **{comparison['compared']}** · {len(regressions)} regressions · "
                        f"{len(improvements)} improvements."]
                if comparison["excluded_run_errors"]:
                    out.append("Excluded execution errors: " + ", ".join(comparison["excluded_run_errors"]))
                for row in regressions:
                    out.append(f"- `{row['id']}` · {row['type']} · {row['reason_code'] or 'no reason recorded'} · "
                               f"context found {row['baseline_context_found']} → {row['report_context_found']} · "
                               f"answer correct {row['baseline_answer_correct']} → {row['report_answer_correct']}")
                if improvements:
                    out.append("Improved IDs: " + ", ".join(improvements))
        elif ev["run_errors"]:
            out.append("Execution errors: " + ", ".join(ev["run_errors"]))
    return "\n".join(out)
