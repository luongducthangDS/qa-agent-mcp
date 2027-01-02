# Tasks

## Nghiệm thu theo PRD từ 02/12/2026

- [x] **Q-B3** So hai ca triage gộp nhầm trong benchmark offline với chữ ký và log gốc. Kiểm thử lại tỉ lệ gộp nhầm và khả năng nhận diện lần phát lại. Xong 02/01/2027: chữ ký của `raise` chủ động gồm đường gọi. Ticket Jira tạo trước ngày này cho loại lỗi đó sẽ không được nhận ra là trùng ở lần đầu gặp lại.
- [ ] **Q-B1/Q-R1** Chạy workflow trên PR thật, xác nhận job summary, JUnit và kết quả tracker, rồi đối chiếu một thay đổi được biết trước của repo đích. Tiêu chí trong [PRD](PRD.md).

## Enterprise Document Intelligence (2026-11-18)

- [x] CLI và MCP đọc scope, pytest theo service, ACL E2E và eval theo ca.
- [x] Chạy cục bộ trên artifact Enterprise và đối chiếu với `compare_runs.py`.
- [x] Sửa workflow Enterprise cục bộ để xuất JUnit theo service.
- [ ] Chạy workflow trên GitHub và tự tạo báo cáo QA khi `qa-agent-mcp` có nguồn checkout cho CI.
- [ ] Đo hiệu quả triage trên lần chạy mới của Enterprise sau khi khôi phục bộ held-out.

## Ưu tiên: hỗ trợ DocuMindAI (2026-11-18)

- [x] Chọn DocuMindAI theo yêu cầu người dùng; tái sử dụng QA RAG hiện có thay vì gate demo.
- [x] CLI `documind`, 2 tool MCP chỉ đọc, scope + phân tích report với bằng chứng.
- [x] Smoke MCP stdio trên checkout/báo cáo DocuMind thật; 42 test offline qua.
- [ ] Khôi phục môi trường riêng DocuMind để chạy pytest/eval hiện tại và có baseline so sánh phù hợp.
- [ ] Đưa workflow vào CI DocuMind sau khi có nguồn qa-agent-mcp cài được trong CI.
- [ ] Đo giá trị trên thay đổi của DocuMind: câu thoái lui xác nhận bởi người review, thời gian triage, lỗi bị bỏ sót.

## Bộ demo và tích hợp tracker ban đầu

- [x] Repo, venv, 6 file docs, AGENTS.md/CLAUDE.md
- [x] demo-shop (app + test pytest)
- [x] MCP server (Jira, GitHub, Qase) + test MockTransport
- [x] MCPTools client + LLM wrapper
- [x] impact.py + regression agent + test
- [x] logparse.py + defect agent + test
- [x] requirement agent + test
- [x] testgen agent + test
- [x] release agent + test
- [x] CLI
- [x] seed (story có lỗ hổng cấy, luật hệ thống) + scripts/seed.py
- [x] eval: mutation (regression + defect), requirement, testgen; REPORT.md
- [x] CI offline (ci.yml) + qa-pipeline.yml
- [x] README
- [ ] **User:** tạo Jira Cloud free (project SHOP), Qase free (project SHOP), điền `.env`, đặt GitHub secrets
- [ ] Smoke thật: seed lên Jira/Qase, chạy 5 agent, mở PR bug cấy để thấy pipeline
- [ ] Đăng ký server vào Claude Code (`claude mcp add`)
