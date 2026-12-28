# QA agent hỗ trợ DocuMindAI

## Mục đích

Hỗ trợ vòng phát triển của DocuMindAI: từ file thay đổi, biết phải chạy kiểm tra nào;
từ báo cáo eval, biết câu nào thoái lui, tầng hỏng, bằng chứng và lệnh tái hiện.
DocuMind là repo đích được chọn. `demo-shop` giữ vai trò fixture/eval gốc.

Không cần thêm Jira/Qase vào quy trình để bắt đầu có ích. Bộ tích hợp này chỉ đọc checkout và artifact cục bộ.

## Luồng thực thi

`qa_agents.cli documind` → MCP client stdio → `qa_mcp.server` →
`get_documind_scope` / `get_documind_quality` → tiến trình Python con → `DocuMindAI/src/qa/`.

- Phạm vi: tái sử dụng đồ thị import, liên hệ dữ liệu và gold của DocuMind.
- Defect/gate: tái sử dụng `src/qa/release.py` và ngưỡng ở `eval/ci_gate.py` của DocuMind.
- Các hàm QA này chỉ dùng stdlib; không import app, nạp vector store hoặc khởi động MCP của DocuMind.
  MCP 2.x của repo này và MCP 1.x của DocuMind không cài chung môi trường.
- Bộ gate Qase 98% của demo không được dùng thay cho gate chất lượng RAG.

## Cài và chạy

Mặc định checkout đích là `../DocuMindAI`. Đặt `DOCUMIND_ROOT` trong `.env` của qa-agent-mcp
hoặc môi trường nếu repo nằm nơi khác. Đây là cấu hình checkout tin cậy, không phải tham số đường dẫn do LLM tự chọn.

Venv `.venv` cũ trên máy này mất Python gốc; đã tạo **`.venv312`** riêng, không thay đổi venv DocuMind.
Máy khác có thể dùng `.venv` bình thường và thay tên trong các lệnh dưới đây.

```powershell
# Tại qa-agent-mcp, nếu chưa có môi trường:
uv venv --python 3.12 .venv312
uv pip install --python .venv312/Scripts/python.exe -r requirements.txt

# Những đường dẫn sau --files thuộc repo DocuMind, không phải qa-agent-mcp.
.venv312/Scripts/python -m qa_agents.cli documind --files src/rag/calculator.py --out reports/documind-scope.md

# Sau khi chạy eval và pytest trong môi trường DocuMind, đọc các artifact được tạo:
.venv312/Scripts/python -m qa_agents.cli documind --report reports/eval_e2e_pr.json --baseline reports/eval_e2e.json --junit reports/junit.xml --out reports/documind-qa.md

# JSON cho công cụ khác; --json là cờ toàn cục, đứng trước documind.
.venv312/Scripts/python -m qa_agents.cli --json documind --files src/rag/generator.py
```

`--report`, `--baseline`, `--junit` đều nằm trong checkout DocuMind. `--out` thuộc thư mục đang chạy CLI.
Chỉ nhận JSON/XML đúng loại, chặn đường dẫn thoát checkout. Không có `--apply` cho workflow này.
Chỉ lấy scope thì exit 0; thiếu bằng chứng/NO-GO thì exit 2. Lệnh scope không chứng nhận chất lượng.

Các lệnh chạy eval trong báo cáo là đề xuất, chưa được thực thi. Chạy chúng bằng venv và cấu hình
của DocuMind, không bằng venv MCP 2.x. Nếu chạy trên Qdrant từ local phải dùng collection đúng theo
`DocuMindAI/AGENTS.md`; không tự đổi provider/index của production.

## Cách sử dụng trong mỗi thay đổi

1. Cung cấp file đang sửa để lấy scope. Full pytest vẫn bắt buộc; danh sách test rút gọn chỉ tham khảo.
2. Khi sửa RAG/calculator/tables/compliance, chạy cả đánh giá câu trả lời đầu cuối bên cạnh retrieval.
3. Cung cấp báo cáo mới, baseline cùng bộ câu/cấu hình/mode và kết quả pytest JUnit.
4. Đọc câu trả lời trong evidence trước khi coi một câu thoái lui là bug: bộ chấm chuỗi có thể báo sai.

Không được dùng retrieval-only để kết luận chất lượng câu trả lời. Baseline và report phải có cùng
ID câu hỏi, mode, index, reranker, chế độ cache; report phải có metric, đủ hàng và provenance.
Report khác commit hiện tại, dirty hoặc thiếu kết quả pytest đều không cho kết luận GO.
JUnit được đọc từ artifact người dùng cung cấp; bộ tích hợp chưa tự chứng minh JUnit thuộc đúng
commit và đã chạy toàn suite. Phán quyết này là hỗ trợ review, chưa phải điều kiện tự deploy.

## Đã kiểm chứng ngày 2026-11-18

- Chạy CLI qua MCP stdio trên checkout DocuMind thật; không dùng ScriptedTools cho lần smoke này.
- Đọc `reports/eval_e2e_deepseek_first.json` so với `reports/eval_e2e.json`, arm `pre_filter`:
  bộ QA của DocuMind trả **4 câu thoái lui, 4 câu được sửa**. Đây là so sánh báo cáo thử nghiệm lịch sử,
  không chạy lại mô hình và không xác nhận bug hiện tại. Câu thoái lui: `g2_a012`, `g2_d004`, `lh_m03`, `g2_b031`.
- Từ chối kết luận sẵn sàng phát hành vì report mang SHA lịch sử `-dirty` và thiếu pytest hiện tại.
- Phát hiện không thể so báo cáo e2e với `eval_baseline.json` retrieval-only/cache như cùng phép đo.
- Scope của `calculator.py` được lấy từ repo thật; adapter bổ sung yêu cầu e2e cho thay đổi RAG,
  vì scope gốc chưa yêu cầu e2e cho mọi module RAG.
- 42 test offline của qa-agent-mcp qua, gồm subprocess bridge, MCP thật in-process,
  giữ blocker của domain gate, bộ câu/mode không khớp, report thiếu hàng/metric và JUnit lỗi/bỏ qua/rỗng.

Artifact smoke cục bộ (gitignored): `reports/documind-integration.md` và `.json`.

## Phần chưa hoàn thành

- Chưa chạy full pytest/eval mới của DocuMind; venv Python 3.11 của DocuMind đang mất interpreter gốc.
- Chưa tự đọc danh sách file từ PR trong workflow DocuMind, chưa publish/cài qa-agent-mcp cho CI.
- Chưa gửi báo cáo tích hợp này lên GitHub/Jira/Qase, chưa thay đổi production.
- Chưa đo thời gian triage tiết kiệm, recall chọn test hoặc chất lượng phát hiện lỗi trên bản hiện tại.
  Không sử dụng số giảm test 75.8% của demo-shop cho DocuMind.

Có thể mô tả hiện tại là “đã tích hợp QA cục bộ qua MCP để phân tích scope và artifact eval của DocuMindAI”.
Chỉ mô tả chạy trong CI hoặc giảm công sức sau khi quy trình đó được chạy và đo thực tế.
