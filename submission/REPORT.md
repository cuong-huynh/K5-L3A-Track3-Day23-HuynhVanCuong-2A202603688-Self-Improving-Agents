# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | mock · model mock của harness (không gọi API) |
| Lý do chọn ngưỡng trước val | Giữ ngưỡng mẫu: min_net_gain=4 (~+10pp trên 40 cặp) đủ rõ nhưng vẫn đạt được; max_broken=2 để không bỏ qua hồi quy; protected/critical = 0; Δtoken ≤20% tránh nhồi context; chưa bật significance vì n=40 còn nhỏ. Chốt trước val để không nới chuẩn sau khi thấy kết quả. |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không dùng example_v1; tự tạo edit_prompt từ idea.json (used_example=false, edited_by_human=false) |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | c9f33b22758025d0127046c62f14b55a4f1b2ca0c0b1d5af9a0583517d03c451 |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 15 pp |
| Dự đoán Δtoken | 8 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 17 / 7 / 3 / 13 |
| Hồi quy protected | 0 |
| Δpass | 10,00 pp |
| McNemar exact p | 0,3438 |
| Khoảng tin cậy 90 % | -2,50 đến 22,50 pp |
| Δtoken | 12,70 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Câu chunk dựa issue của `dev-chunk-50ce085b3a`, `dev-chunk-5a0b7d48d0`, `dev-chunk-f227677edf` (giữ batch cuối, từ chối empty/nonpositive size). Câu moving average dựa `dev-moving-average-*` (từ chối window không hợp lệ, kể cả input rỗng). |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | REJECT vì c=3 > max_broken=2. Các ngưỡng khác đạt: b−c=4 ≥ min_net_gain=4; c_protected=0; critical=0; Δtoken≈12,7% ≤ 20%. |
| Δpass và Δtoken: dự đoán so với đo thật | Dự đoán Δpass 15 pp, đo được 10 pp (thấp hơn). Dự đoán Δtoken 8 %, đo được ≈12,7 % (cao hơn vì lesson dài hơn kỳ vọng). |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | b gồm chunk, merge_config, normalize_name, paginate, parse_ts, round_money. c=3: `val-merge-config-42f448b180`, `val-normalize-name-95239f00a4`, `val-round-money-07efdb38e6` (không protected). |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Chỉ 40 cặp; chọn ứng viên từ cụm dev nên dễ overfit biên chunk/window; CI rộng (−2,5…22,5) nên Δpass chưa chắc. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | CHƯA ĐO |
| Bước tiếp theo và cách kiểm chứng | Thu hẹp lesson chỉ còn chunk (bỏ moving average) hoặc thêm skill hẹp; khóa lại ứng viên mới trên workspace sạch, so cặp lại và yêu cầu c ≤ 2 trước khi release. |
