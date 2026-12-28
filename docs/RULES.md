# Rules

## Bất biến (không gỡ, không nới)
- Mọi thao tác ghi ra hệ thống ngoài (`create_jira_issue`, `add_jira_comment`, `export_testcases`, `comment_pr`, `report_test_run`) mặc định dry-run; chỉ chạy khi có `--apply`. CI chỉ được báo kết quả Qase và comment PR, không tự tạo Jira bug.
- Agent chỉ chạm hệ thống ngoài qua MCP tool, không gọi REST trực tiếp.
- Release Gate: ngưỡng (pass ≥ 98 %, P0 = 0, P1 ≤ 2, coverage 100 %) so bằng code; LLM chỉ viết phần rủi ro còn lại và không đổi phán quyết.
- Regression: tập test do call graph chọn là tối thiểu; không bước nào (kể cả LLM) được bỏ bớt. Đổi `conftest.py`, file cấu hình hoặc file không parse được thì chọn toàn bộ.
- Defect: file:line root cause lấy từ log đã parse, không từ LLM. Liên kết với bug Jira có sẵn chỉ theo chữ ký (code); đề xuất trùng của LLM với bug Jira chỉ ghi "có thể trùng" cho người duyệt (eval: LLM gộp nhầm nhiều hơn gộp đúng). LLM chỉ được gộp các nhóm lỗi trong cùng một lần chạy (`RUN-n`).
- Requirement: vấn đề chỉ hợp lệ khi `quote` là chuỗi con nguyên văn của story.
- Test gen: độ phủ 3 tầng và ca biên được kiểm bằng code, không tin LLM tự khai.

## Quy ước code
- Ít file, ít trừu tượng; giới hạn có chủ đích đánh dấu `# ponytail:`.
- Logic tất định mới phải có test offline trong `tests/`; test không gọi mạng (ScriptedLLM, ScriptedTools, httpx.MockTransport).
- Chạy test: `.venv/Scripts/python -m pytest -q tests` (venv riêng; `python` mặc định của máy trỏ vào DocuMindAI).
- Số trong README chỉ lấy từ `eval/REPORT.md` hoặc lệnh đã chạy.

## AI không bao giờ được
- Ghi secret vào file commit (`.env` gitignored; chỉ ghi tên biến vào `.env.example`).
- Sửa gold/mutation trong `eval/` cho khớp output agent.
- Trình bày story/app hư cấu như dữ liệu thật.
- Push khi test offline đỏ.
