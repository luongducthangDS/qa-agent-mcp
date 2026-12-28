# Progress

## Kiểm chứng ngày 02/12/2026

- **Q-D1** Đối chiếu 6 story, 11 nhãn trích nguyên văn, 16 mutation. Chạy mới trong bản sao offline và lưu [báo cáo](../eval/baselines/2026-12-02-offline/REPORT.md) cùng JSON. Chọn đủ test lỗi của 13/13 mutation có lỗi test, trung bình 12,1/50 test. Triage theo chữ ký có 2 lượt gộp nhầm.
- **Q-B1/Q-U1** 53 test QA và 58 test demo-shop đạt. Chạy thân bước Bash của workflow với tệp thiếu, tệp rỗng, một dòng trống CRLF cũ, một test đạt và một test trượt, thu mã 1/0/0/0/1 đúng dự kiến. Chưa chạy PR trên GitHub hoặc gửi kết quả sang tracker.

## Tích hợp DocuMindAI (2026-11-18)
- User chọn DocuMindAI làm repo đích. CLI `documind` qua MCP có 2 tool đọc scope và quality evidence,
  tái sử dụng QA domain của DocuMind trong subprocess stdlib (không trộn MCP 1.x/2.x).
- Tạo venv `.venv312` riêng; 42 test offline qua. Smoke MCP stdio trên cặp báo cáo lịch sử e2e thật:
  4 câu thoái lui/4 câu sửa theo bộ chấm, có evidence và lệnh tái hiện, chặn GO do thiếu bằng chứng hiện tại.
- Không chạy mới mô hình/pytest DocuMind, không gọi tracker/production. Chi tiết: [DOCUMIND.md](DOCUMIND.md).

## Done (2026-11-11)
- demo-shop (FastAPI: auth, cart, discount, shipping, payment, checkout; 58 test).
- MCP server 11 tool (Jira REST v3, GitHub REST, Qase v1), client đồng bộ qua thread nền.
- 5 agent + CLI; seed script; CI offline + qa-pipeline cho PR.
- 22 test offline xanh (`tests/test_agents.py`), gồm test MCP thật in-process với httpx.MockTransport.
- Eval: xem `eval/REPORT.md`.

## Broken / bugs / giới hạn
- Chưa chạy với Jira/Qase thật (chưa có tài khoản). Endpoint Qase lấy từ tài liệu developers.qase.io; mã số priority/type của Qase không có tài liệu nên chỉ dùng tags.
- Mutation M04 (bỏ kiểm tra max qty) và M10 (ship tính trước giảm giá) không làm test nào fail: lỗ hổng của bộ test demo-shop, regression agent không bắt được thứ test không kiểm.
- Chữ ký defect: hai bug khác nhau raise cùng exception + cùng thông điệp tại cùng chỗ (M15 so với M02) bị gộp.
- Test fail kiểu assertion không có frame trong code app nên vị trí gốc là dòng test.
- Call graph theo tên ngắn: chọn dư khi trùng tên hàm; không thấy gọi động (getattr, dict dispatch).

## Next
- Ưu tiên: khôi phục venv DocuMind, chạy full pytest + eval mới cùng cấu hình/baseline phù hợp,
  đưa qa-agent-mcp vào CI DocuMind khi có nguồn cài được, đo hiệu quả trên thay đổi thực tế.
- Jira/Qase demo vẫn chưa có smoke thật; không bắt người dùng tạo tracker để dùng workflow DocuMind cục bộ.
