# qa-agent-mcp

Năm agent QA làm việc với **Jira Cloud, GitHub và Qase** qua **một MCP server**, để bỏ khâu copy-paste giữa các công cụ: rà story, sinh test case, chọn test hồi quy theo diff, triage log lỗi, ra quyết định Go/No-Go.

> Dữ liệu là hư cấu: app `demo-shop/` và 6 user story trong `seed/stories.json` do tôi viết để đo. Tích hợp Jira/Qase/GitHub viết theo REST API chính thức và mới được kiểm bằng test offline với HTTP giả lập, chưa chạy với tài khoản thật.

## Vì sao cần MCP
Không có MCP, AI chỉ là ô chat: người dùng copy story từ Jira vào, rồi copy kết quả sang TestRail. Ở đây mọi thao tác đọc/ghi đều là tool của `qa_mcp/server.py`:

| Tool | Hệ thống | Ghi? |
|---|---|---|
| `get_jira_issue`, `search_jira_issues` | Jira REST v3 | |
| `create_jira_issue`, `add_jira_comment` | Jira | ✔ |
| `get_pr_diff`, `fetch_failed_logs` | GitHub REST | |
| `comment_pr` | GitHub | ✔ |
| `list_test_cases`, `get_release_metrics` | Qase v1 (+ Jira) | |
| `export_testcases`, `report_test_run` | Qase | ✔ |

Agent chạy như MCP client (stdio). Cùng server đó dùng được từ Claude Code: `claude mcp add qa-tools -- <repo>/.venv/Scripts/python -m qa_mcp.server`.

## LLM làm gì, code làm gì
Phần quyết định được làm bằng code; LLM chỉ làm phần cần đọc hiểu ngôn ngữ (`docs/RULES.md`):

| Agent | Code (tất định) | LLM (Gemini, JSON schema) |
|---|---|---|
| Requirement | loại vấn đề có trích dẫn không nguyên văn trong story; có mâu thuẫn với luật hệ thống thì Blocked | tìm điểm mập mờ, viết Gherkin |
| Test case | tìm ràng buộc số trong AC → bắt buộc ca A-1/A/B/B+1; kiểm đủ 3 tầng; thiếu thì yêu cầu bổ sung đúng 1 lần | viết case |
| Regression | call graph bằng `ast` + route HTTP + fixture pytest → test bị ảnh hưởng, lý do = chuỗi gọi | không dùng |
| Defect | parse log pytest, vị trí gốc file:line, chữ ký lỗi, trùng theo chữ ký | so trùng với bug mở, viết ticket |
| Release | ngưỡng pass ≥ 98 %, P0 = 0, P1 ≤ 2, coverage 100 % → GO / CONDITIONAL GO / NO-GO | viết rủi ro còn lại (không đổi được phán quyết) |

Mọi thao tác ghi mặc định là dry-run; phải thêm `--apply`.

## Kết quả đo
Chi tiết ở [`eval/REPORT.md`](eval/REPORT.md) (chạy 11/11/2026, Gemini flash-lite, 3 lần cho phần LLM).

**Regression scope**: 16 bug cấy vào demo-shop (50 test function). Gold là các test thực sự fail khi chạy toàn bộ.

| Cách chọn test | Test fail được chọn (safety recall) | Bug bắt đủ | Số test chạy TB | Giảm |
|---|---|---|---|---|
| Chạy tất cả | 100 % | 13/13 | 50 | 0 % |
| Cùng module (`test_<module>.py`) | 62,1 % | 8/13 | 6,5 | 87,0 % |
| **Agent (call graph)** | **100 %** | **13/13** | 12,1 | **75,8 %** |

Chọn theo module rẻ hơn nhưng bỏ sót test tích hợp: ví dụ lỗi Luhn làm fail cả test checkout và test API. 3/16 mutation không làm test nào fail (M04, M10, M16). M16 chỉ đổi docstring và agent chọn 0 test; M04 và M10 là lỗ hổng của bộ test, không phải của agent.

**Defect triage**: log pytest thật của 13 bug, Jira giả lập trong bộ nhớ, chạy 2 lượt (lượt 2 phát lại cùng log).
- Lượt phát lại tạo **0 ticket mới / 21 nhóm**: chữ ký lỗi nhận ra 100 % trùng.
- 1,54 ticket mỗi bug khi chỉ dùng chữ ký; 1,46 khi để LLM gộp các nhóm trong cùng lần chạy. Một bug làm fail nhiều assertion khác nhau vẫn thường tách thành nhiều ticket.
- Gộp nhầm: lượt đo trên có 1 ca (M15 vào M02: cùng exception, cùng thông điệp, cùng dòng `raise`), báo cáo đếm 2 lần vì tính cả lượt phát lại. Từ 02/01/2027, với exception do code chủ động `raise`, chữ ký gồm cả đường gọi: đo lại offline còn 0 ca gộp nhầm, phát lại vẫn nhận ra 22/22, đổi lại 1,69 ticket mỗi bug thay vì 1,54 ([báo cáo](eval/baselines/2027-01-02-offline/REPORT.md)). Phần có LLM chưa đo lại.
- Ở phiên bản đầu, LLM được tự liên kết với bug Jira cũ. Trong eval, quyết định trùng duy nhất nó đưa ra là sai. Vì vậy giờ liên kết chỉ làm theo chữ ký; ý kiến của LLM được ghi thành "có thể trùng" để người xem quyết.

**Requirement**: 6 story, 11 lỗ hổng cấy, 1 story đối chứng sạch.
- Recall 10/11, 11/11, 10/11 qua 3 lần chạy; 100 % trích dẫn là nguyên văn.
- Story mâu thuẫn với luật hệ thống (S1: 3 mã so với tối đa 1; S3: 100 so với 99) bị Blocked trong cả 3 lần.
- Story đối chứng S6 vẫn bị báo 1 vấn đề mỗi lần (false positive).

**Test case generator**: 6/6 story đủ 3 tầng và đủ giá trị biên theo kiểm tra bằng code, trong cả 3 lần, không cần lượt bổ sung. Lượt bổ sung đã có test offline nhưng chưa lần nào phải dùng trên bộ story này.

**Release gate**: luật thuần code, có test bảng quyết định (`tests/test_agents.py`). LLM không đổi được phán quyết.

Chưa đo: chạy trên Jira/Qase thật (đang chờ tài khoản), và chất lượng nội dung case/bug do người chấm.

## Chạy
```bash
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt
cp .env.example .env    # điền token, xem phần Setup
.venv/Scripts/python -m pytest -q demo-shop/tests tests   # (chạy riêng 2 thư mục) test offline, không gọi mạng
.venv/Scripts/python -m eval.run_eval --runs 3            # --offline: chỉ phần không cần LLM

python scripts/seed.py --apply                  # story + luật lên Jira, 50 test case lên Qase
python -m qa_agents.cli requirement SHOP-2
python -m qa_agents.cli testgen SHOP-4 --apply
python -m qa_agents.cli regression --pr 1 --out selected.txt
python -m qa_agents.cli defect --run-id <github actions run id> --apply
python -m qa_agents.cli release <qase run id>   # exit 2 khi NO-GO
```
CI: `.github/workflows/qa-pipeline.yml` chạy trên mỗi PR sửa `demo-shop/`: chọn test → chỉ chạy các test đó → đẩy kết quả lên một Qase run → nếu đỏ thì comment bản nháp bug lên PR.

## Setup tài khoản (miễn phí)
1. **Jira Cloud**: tạo site tại atlassian.com (gói Free), tạo project Scrum key `SHOP`. API token: id.atlassian.com → Security → API tokens. Điền `JIRA_URL`, `JIRA_EMAIL`, `JIRA_TOKEN`.
2. **Qase**: đăng ký app.qase.io (gói Free), tạo project code `SHOP`. Token: Workspace settings → API tokens → `QASE_TOKEN`.
3. **GitHub**: `GITHUB_TOKEN` = `gh auth token`, `GITHUB_REPO` = `owner/qa-agent-mcp`. Với CI: `gh secret set JIRA_URL` (tương tự JIRA_EMAIL, JIRA_TOKEN, QASE_TOKEN, GOOGLE_API_KEY).

## Áp dụng cho Enterprise Document Intelligence

Lệnh `enterprise` gom phạm vi kiểm thử, kết quả pytest của agent/backend, ACL E2E và so sánh eval theo từng câu vào một báo cáo. Xem [cách chạy trên checkout Enterprise](docs/ENTERPRISE.md).

## Áp dụng cho DocuMindAI

Repo đích hiện tại là **DocuMindAI**. Đã có tích hợp **cục bộ qua MCP** để lấy phạm vi kiểm thử
và phân tích báo cáo eval có sẵn bằng chính `src/qa/` của DocuMind. Hướng dẫn và giới hạn:
[`docs/DOCUMIND.md`](docs/DOCUMIND.md). Chưa nối workflow này vào CI của DocuMind và chưa chạy eval mới.

```powershell
# Chạy tại thư mục qa-agent-mcp; Python 3.12 riêng, không đổi venv của DocuMind.
.venv312/Scripts/python -m qa_agents.cli documind --files src/rag/calculator.py

# Phân tích thử nghiệm lịch sử; dự kiến exit 2 vì thiếu bằng chứng cho bản hiện tại.
.venv312/Scripts/python -m qa_agents.cli documind --report reports/eval_e2e_deepseek_first.json --baseline reports/eval_e2e.json --out reports/documind-history.md
```

Số đo `demo-shop` ở trên không áp dụng cho hai repo này.

## Cấu trúc
`qa_mcp/server.py` (MCP server) · `qa_agents/` (5 agent, `impact.py`, `logparse.py`, `client.py`, `cli.py`) · `prompts/` · `demo-shop/` (FastAPI + 58 test) · `seed/` · `eval/` · `docs/`.

## Giấy phép
[MIT](LICENSE).
