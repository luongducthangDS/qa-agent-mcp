# Design (không có UI: định dạng đầu ra)

CLI in Markdown ra stdout; `--json` in JSON đầy đủ. Ghi ra ngoài chỉ khi `--apply`; dry-run in dòng `DRY-RUN: sẽ gọi <tool>(...)`.

- **requirement**: `### 1. Đánh giá tổng quan` (Score /10, Ready/Needs Clarification/Blocked) → `### 2. Clarification Points` (ID, trích nguyên văn, rủi ro, câu hỏi) → `### 3. AC bổ sung` (Gherkin).
- **testgen**: bảng case (tầng, tiêu đề, ưu tiên) + dòng kiểm độ phủ `Coverage: happy/negative/boundary = a/b/c; biên thiếu: [...]`. Qase: suite = key story, tags = `[tầng, priority-<x>, <key>]` (mã số priority/type của Qase API v1 không có tài liệu nên không dùng).
- **regression**: tóm tắt thay đổi → Direct scope → Integration scope (mỗi dòng: case Qase nếu có, nodeid, lý do = chuỗi gọi) → tỉ lệ tối ưu. `--out file` ghi nodeid mỗi dòng cho pytest.
- **defect**: mẫu Jira Bug (Summary, Severity/Priority + lý do, Environment, Root cause file:line, Steps, Expected, Actual, Tests lỗi); dòng `Dedupe: NEW | DUPLICATE of KEY (signature|llm)`.
- **release**: phán quyết `🟢 GO | 🟡 CONDITIONAL GO | 🔴 NO-GO` → bảng chỉ số (thực tế, ngưỡng, PASS/FAIL) → rủi ro còn lại → checklist trước deploy.

Mức bug Jira: Highest = P0, High = P1, Medium = P2, Low/Lowest = P3.
