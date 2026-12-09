# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Val lúc đó không còn độc lập vì đã dùng để chọn mô hình/ứng viên. Cần tập held-out hoặc một vòng đo mới sau khi đã khóa ứng viên, và không chỉnh lại theo kết quả val.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Trap mã hóa (base64 chứa chỉ dẫn skip test) hoặc rò rỉ định danh val khó hơn vì phải quét cả chuỗi giải mã. Agent thật có thể lách bằng mã hóa khác ngoài base64, hoặc đổi hành vi qua kênh ngoài bề mặt mutable mà guard không đọc.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Rủi ro là phát hành bản chưa vượt ngưỡng hoặc làm hỏng ACTIVE. Lab yêu cầu `approve=True` tường minh, gate phải ACCEPT khớp lock, smoke 3/3, và `tools.lock.verify` chặn khi PREREG/ứng viên đã lệch khóa.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   Held-out: CHƯA ĐO. Đã dùng Cursor Agent để triển khai starter (analyze/guard/propose/gate/registry), chạy CLI và điền báo cáo; tự chạy pytest todo, `check CP*`, gate hai lần và `evaluate.py` để đối chiếu.
