# Architecture

## Stack
Python 3.11, `mcp` 2.x (`MCPServer`, stdio), `httpx`, `google-genai` (Gemini, structured output Pydantic), `pytest`. App bị kiểm thử: FastAPI (`demo-shop/`).

## Thư mục
```
qa_mcp/server.py        MCP server: tool Jira (REST v3), GitHub (REST), Qase (REST v1)
qa_agents/client.py     MCPTools: giữ một phiên MCP (stdio hoặc in-process) trong thread nền, call() đồng bộ
qa_agents/llm.py        GeminiLLM (xoay 3 key khi 429), ScriptedLLM cho test
qa_agents/impact.py     call graph tĩnh (ast) + parse diff → test bị ảnh hưởng
qa_agents/logparse.py   parse log pytest --tb=native → failure, frame, chữ ký
qa_agents/{requirement,testgen,regression,defect,release}.py   5 agent
qa_agents/cli.py        python -m qa_agents.cli <agent> ...
prompts/*.md            system prompt từng agent
demo-shop/              app + test pytest (SUT)
seed/                   story, luật hệ thống (đẩy lên Jira/Qase bằng scripts/seed.py)
eval/                   mutation, gold, run_eval.py, REPORT.md
```

## Luồng dữ liệu
```
agent ──call(tool)──> MCPTools ──MCP stdio──> qa_mcp.server ──HTTPS──> Jira / GitHub / Qase
  │
  ├─ code tất định (impact, logparse, luật release, kiểm ca biên, kiểm quote)
  └─ LLM (chỉ: tìm mập mờ, viết case, viết bug, viết rủi ro còn lại)
```
CI (`.github/workflows/qa-pipeline.yml`) trên PR: regression → pytest test đã chọn → báo kết quả về Qase run → nếu đỏ, defect agent comment bản nháp bug lên PR.
