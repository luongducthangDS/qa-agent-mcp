# QA cho Enterprise Document Intelligence

Chạy từ thư mục `qa-agent-mcp` với môi trường Python của repo này. Mặc định tool đọc checkout `../Enterprise-Document-Intelligence`. Đặt `ENTERPRISE_ROOT` nếu checkout nằm nơi khác.

```powershell
# Khi chọn kiểm tra cho một thay đổi
.venv312/Scripts/python -m qa_agents.cli enterprise --files src/retrieval/hybrid.py backend/app/services/chat_service.py

# Phân tích một bộ bằng chứng đã lưu
.venv312/Scripts/python -m qa_agents.cli enterprise `
  --files src/agents/nodes/react.py `
  --report eval/results/agent_eval_react_v2_20261109.json `
  --baseline eval/results/agent_eval_pipeline_20261109.json `
  --acl eval/results/acl_e2e_react_20261109.json `
  --backend-junit eval/results/final_backend_pytest_20260901.xml `
  --out reports/enterprise-qa.md
```

Các đường dẫn đầu vào nằm trong Enterprise. `--out` tính từ thư mục gọi CLI. Dùng `--json` trước `enterprise` để lấy dữ liệu có cấu trúc. MCP client cũng có thể gọi trực tiếp `review_enterprise_qa`.

Sau khi thay đổi CI được đưa lên Enterprise, hai job pytest sẽ xuất `enterprise-agent-pytest` và `enterprise-backend-pytest` kể cả khi pytest trả lỗi. Giải nén XML vào `eval/results/` của checkout Enterprise và truyền `--agent-junit` / `--backend-junit`. Workflow nightly có sẵn xuất JSON `nightly-eval-report` khi chạy live. Chọn baseline có cùng tên bộ câu hỏi, các ID và định nghĩa từng ca. Báo cáo giữ nguyên kết quả gate đã ghi trong artifact của Enterprise, tách lỗi thực thi khỏi so sánh từng câu, và đối chiếu ACL với 15 ca dự kiến theo quy tắc repo. `enterprise` trả exit 0 khi tạo được báo cáo, kể cả khi bằng chứng có lỗi. Quyết định release vẫn thuộc các gate của Enterprise và cần kết quả gắn với lần chạy hiện tại.

Đã kiểm tra qua MCP stdio cục bộ ngày 2026-11-18. Hai artifact lịch sử dùng cùng 68 ca dev. Pipeline đạt 33/68, ReAct v2 đạt 43/68 với 10 ca cải thiện và 0 ca thoái lui theo tiêu chí `passed`, khớp `compare_runs.py` của Enterprise. ReAct v2 vẫn dưới cả ba ngưỡng quality gate đã ghi và p95 tăng từ 6,81 s lên 13,58 s. Artifact ACL đạt 15/15 và JUnit backend có 152 ca đạt trong các lần chạy lịch sử riêng. Xem [bài kiểm tra đọc bằng chứng lịch sử](../eval/enterprise_mcp_evaluation.xml).

Kiểm tra integrity trên checkout hiện tại phát hiện bộ held-out còn 0 ca active. GitHub Actions chưa chạy bản sửa cục bộ và chưa tự gọi QA agent vì repo `qa-agent-mcp` chưa có remote để CI checkout. Chưa có số đo thời gian triage tiết kiệm.
