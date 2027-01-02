# PRD: qa-agent-mcp

## Vấn đề
QA là nút thắt khi chuyển tính năng từ Product/Dev sang Production: story mập mờ chỉ lộ ra lúc test, test case gõ tay và thiếu ca biên, không biết diff chạm tới đâu nên phải chạy lại toàn bộ hoặc chọn hú hoạ, triage log lỗi thủ công, quyết định Go/No-Go theo cảm tính.

## Người dùng
QA Lead / QA Engineer / Release manager của một đội nhỏ dùng Jira + GitHub + Qase.

## Repo đích đã chọn (2026-11-18)
Người dùng chọn **DocuMindAI** làm dự án được hỗ trợ thực tế. Workflow `documind` qua MCP tái sử dụng
QA chuyên biệt của DocuMind để lấy scope và phân tích artifact eval. Chi tiết: [DOCUMIND.md](DOCUMIND.md).
Tích hợp cục bộ đã chạy trên báo cáo lịch sử; CI và eval mới trên DocuMind chưa hoàn thành.

## Mục tiêu
5 agent đọc/ghi công cụ thật qua **một MCP server** (không copy-paste):
1. **Requirement**: đọc story Jira, chỉ ra điểm mập mờ (có trích nguyên văn), đề xuất AC Gherkin.
2. **Test Case Generator**: sinh case Happy/Negative/Boundary, kiểm đủ ca biên bằng code, đẩy lên Qase.
3. **Regression Scope**: đọc diff PR GitHub, chọn đúng test bị ảnh hưởng bằng call graph tĩnh.
4. **Defect Triage**: đọc log pytest/CI, tìm root cause file:line, chống trùng với Jira, soạn bug.
5. **Release Gate**: tổng hợp Qase run + bug Jira, ra GO / CONDITIONAL GO / NO-GO bằng luật cứng.

Thành công = có số đo trong `eval/REPORT.md`: safety recall của regression, tỉ lệ giảm test, recall lỗ hổng story, độ chính xác dedupe.

## Không làm
- Không thay QA: mọi thao tác ghi (tạo bug, đẩy case, comment) mặc định dry-run, cần `--apply`.
- Phân tích impact chỉ cho Python (demo-shop là Python).
- Không có UI web; CLI + GitHub Actions + MCP client bất kỳ (Claude Code/Desktop).
- Dữ liệu (story, app demo-shop) là hư cấu. Chưa chạy với tài khoản Jira/Qase thật.

## Yêu cầu nghiệm thu và theo dõi

**Mốc rà soát 02/12/2026.** QA engineer cần biết vì sao một test được chọn, CI thực sự đã chạy gì, và bằng chứng nào dẫn tới quyết định phát hành. Giao diện sản phẩm gồm CLI, bản tóm tắt GitHub Actions và kết quả MCP. Dự án tích hợp bằng chứng của [DocuMind](DOCUMIND.md) và [Enterprise](ENTERPRISE.md) theo hợp đồng riêng của từng repo.

### Dữ liệu và nguồn sự thật

| Đầu vào | Khóa và cách kiểm soát |
|---|---|
| [Story tổng hợp](../seed/stories.json) | 6 story có ID riêng, 11 trích dẫn gán nhãn đều tìm thấy trong mô tả. S6 là đối chứng. Runner kiểm ID duy nhất, trích dẫn khớp mô tả và sự hiện diện của story đối chứng trước khi đo. |
| [Mutation](../eval/mutations.json) và demo-shop | 16 thay đổi có chủ đích. Chạy toàn bộ test trên từng bản sao làm chuẩn. Đối chiếu tên test thực sự thất bại với danh sách agent chọn. Lỗi chạy hoặc thu thập pytest phải làm phép đánh giá thất bại. |
| Diff, JUnit, log pytest và kết quả ngoài | Giữ nguồn repo, lần chạy, đường dẫn và trạng thái test. Số liệu demo-shop, kết quả theo câu của DocuMind và phép kiểm ACL của Enterprise phải được đọc theo bộ tiêu chí tương ứng. Thao tác ghi qua MCP cần chế độ apply theo [RULES](RULES.md). |

### Bảng nghiệm thu

| Mã | Yêu cầu và phép thử | Trạng thái tại mốc rà soát |
|---|---|---|
| Q-D1 | Một story có vấn đề phải dẫn đúng câu gốc. Bộ mutation phải tạo được lỗi có test xác nhận. CI phải thất bại khi agent bỏ sót test lỗi hoặc toàn bộ benchmark không có mutation làm test thất bại. | **Có kiểm tra cục bộ.** Benchmark offline và [bộ test agent](../tests/test_agents.py) là điểm tái lập. Các chỉ số có LLM trong báo cáo 11/11 là lịch sử. |
| Q-B1 | Một diff tạo cùng danh sách node ID ở kết quả CLI và tệp cho CI. Thiếu tệp là lỗi, danh sách rỗng hợp lệ được ghi là bỏ qua, danh sách có test chạy đúng từng node. | **Đã sửa CLI và workflow.** CI truyền từng node thành một đối số. GitHub Actions thực còn cần xác minh trên PR. |
| Q-U1 | QA đọc được module thay đổi, lý do chọn, số test được chọn và hàm chưa có test. Người đọc biết trường hợp không chạy test, test thất bại và thiếu bằng chứng khác nhau thế nào. | **Kiểm ở CLI và logic workflow cục bộ.** Bản hiển thị trên trang PR còn chờ lần chạy GitHub. |
| Q-B2 | Release manager thấy lý do GO, CONDITIONAL GO hoặc NO-GO. Gate tính ngưỡng bằng code và xử lý run rỗng. | **Đạt trong test offline.** Pass ≥98%, P0 = 0, coverage 100% số ca Qase đã thực thi trên tổng số ca. Khi đạt các ngưỡng còn lại, 1–2 P1 đang mở cho CONDITIONAL GO. Run rỗng hoặc trượt ngưỡng cho NO-GO. Cần xác minh với dữ liệu live. |
| Q-B3 | Khi hai lỗi có chữ ký gần nhau, chỉ liên kết Jira nếu có đủ căn cứ. Đo số lần gộp nhầm và kiểm riêng việc phát lại cùng một log. | **Đạt phần offline (02/01/2027).** 1 cặp gộp nhầm (M15 vào M02), nay còn 0; phát lại tạo 0 ticket mới; số ticket mỗi bug tăng 1,54 → 1,69. [Báo cáo](../eval/baselines/2027-01-02-offline/REPORT.md). Chưa đo lại với LLM. |
| Q-R1 | Từ thay đổi ở repo đích, so phạm vi đề xuất, kết quả chạy mới và lỗi đã xác nhận. Ghi số lỗi bỏ sót và thời gian triage thực tế. | **Còn mở.** Tích hợp local đọc được artifact. Chờ lần chạy gắn với phiên bản repo đích và xác minh workflow trên GitHub. |

### Chạy lại và cập nhật

Chạy hai suite riêng trong môi trường Python của repo. Benchmark offline ghi lại `eval/results.json` và `eval/REPORT.md`, vì vậy dùng bản sao làm việc riêng khi cần giữ báo cáo có LLM trước đó.

```powershell
python -m pytest -q tests
python -m pytest -q demo-shop/tests
python -m eval.run_eval --offline
```

Chủ dự án duy trì phạm vi và tiêu chí trong PRD này, các ràng buộc trong [RULES](RULES.md), số đo trong báo cáo của từng lần chạy. Khi đổi schema, prompt, luật hoặc giao diện, ghi mã yêu cầu vào [TASKS](TASKS.md) và ghi ngày, cấu hình, bằng chứng vào [PROGRESS](PROGRESS.md). Chỉ đóng Q-R1 sau khi có kết quả của repo đích.
