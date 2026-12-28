# Eval report

Ngày chạy: 2026-11-11. Dữ liệu hư cấu (demo-shop, seed/stories.json). Số trong README lấy từ file này.

## 1. Regression scope (tất định, offline)
16 mutation (bug cấy) trên demo-shop, 50 test function. Gold = test thật sự fail khi chạy full suite.

| Cách chọn | Safety recall (test fail được chọn) | Mutation bắt đủ | TB test chọn | Giảm số test |
|---|---|---|---|---|
| Chạy tất cả | 100.0% | 13/13 | 50 | 0.0% |
| Cùng module (tests/test_<module>.py) | 62.1% | 8/13 | 6.5 | 87.0% |
| **Agent (call graph)** | 100.0% | 13/13 | 12.1 | 75.8% |

| Mutation | Mô tả | Test fail | Agent chọn | Agent bỏ sót | Module chọn | Module bỏ sót |
|---|---|---|---|---|---|---|
| M01 | mã chỉ có khoảng trắng không bị chặn | 1 | 18 | 0 | 8 | 0 |
| M02 | biên giá trị đơn tối thiểu | 1 | 15 | 0 | 8 | 0 |
| M03 | mất trần giảm giá | 3 | 15 | 0 | 8 | 2 |
| M04 | bỏ kiểm tra số lượng tối đa | 0 | 18 | 0 | 8 | 0 |
| M05 | không cộng dồn số lượng | 1 | 18 | 0 | 8 | 0 |
| M06 | biên miễn phí ship | 1 | 13 | 0 | 3 | 0 |
| M07 | cho phép thanh toán 0 đồng | 1 | 14 | 0 | 6 | 0 |
| M08 | sai thuật toán Luhn | 9 | 16 | 0 | 6 | 5 |
| M09 | crash khi không có mã (None) | 4 | 10 | 0 | 7 | 1 |
| M10 | tính ship trên tiền trước giảm giá | 0 | 10 | 0 | 7 | 0 |
| M11 | khoá sau 6 lần thay vì 5 | 1 | 8 | 0 | 6 | 0 |
| M12 | email phân biệt hoa thường | 1 | 8 | 0 | 6 | 0 |
| M13 | trừ kho sai số lượng | 2 | 12 | 0 | 5 | 1 |
| M14 | lỗi thanh toán thành 500 | 1 | 7 | 0 | 7 | 0 |
| M15 | tạm tính bỏ số lượng | 3 | 12 | 0 | 8 | 2 |
| M16 | chỉ đổi docstring (không có bug) | 0 | 0 | 0 | 3 | 0 |

## 2a. Defect triage (chỉ chữ ký)
13 bug cấy có test fail; Jira giả lập trong bộ nhớ. Lượt 1 tạo ticket, lượt 2 phát lại cùng log.

- Ticket mới mỗi bug ở lượt 1: 1.54 (lý tưởng 1,00); bug ra đúng 1 ticket: 9/13
- Gộp nhầm sang bug khác (tự động, theo chữ ký): 2
- LLM nghi trùng với bug cũ (chỉ gợi ý, không tự liên kết): 0, đúng 0
- Lượt phát lại: 21 nhóm lỗi, tạo mới 0 (tỉ lệ nhận ra trùng 100.0%)
- Nhóm lỗi có frame trong code app (crash): 6/21; trong đó vị trí gốc nằm đúng file bị cấy bug: 66.7%. Còn lại là assertion, vị trí = test.

## 2b. Defect triage (chữ ký + LLM)
13 bug cấy có test fail; Jira giả lập trong bộ nhớ. Lượt 1 tạo ticket, lượt 2 phát lại cùng log.

- Ticket mới mỗi bug ở lượt 1: 1.46 (lý tưởng 1,00); bug ra đúng 1 ticket: 9/13
- Gộp nhầm sang bug khác (tự động, theo chữ ký): 2
- LLM nghi trùng với bug cũ (chỉ gợi ý, không tự liên kết): 1, đúng 0
- Lượt phát lại: 21 nhóm lỗi, tạo mới 0 (tỉ lệ nhận ra trùng 100.0%)
- Nhóm lỗi có frame trong code app (crash): 6/20; trong đó vị trí gốc nằm đúng file bị cấy bug: 66.7%. Còn lại là assertion, vị trí = test.

## 3. Requirement (3 lần chạy)

| Lần | Recall lỗ hổng cấy | Quote hợp lệ | Vấn đề ở story đối chứng S6 | Story bị Blocked |
|---|---|---|---|---|
| 1 | 10/11 (90.9%) | 100.0% | 1 | S1, S3, S5 |
| 2 | 11/11 (100.0%) | 100.0% | 1 | S1, S3 |
| 3 | 10/11 (90.9%) | 100.0% | 1 | S1, S3 |

Lỗ hổng bị bỏ sót (lần 1): S3: ['bị ẩn hoặc vô hiệu hoá']

## 4. Test case generator (3 lần chạy)

| Lần | Story đủ 3 tầng + đủ ca biên | Cần bổ sung 1 lần | TB số case |
|---|---|---|---|
| 1 | 6/6 | 0 | 5.7 |
| 2 | 6/6 | 0 | 6.3 |
| 3 | 6/6 | 0 | 6.2 |

LLM: 56 lượt gọi, 61266 token vào, 36805 token ra; model gemini-3.5-flash-lite,gemini-3.5-flash.
