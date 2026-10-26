# tests/_luu — bộ test đã bị bản mới thay, giữ để tra cứu

Chủ SP 26/10 (CT4 bước 2, Q2): bản test đã bị thay thì `git mv` vào đây, **không xoá**. `run_all` không chạy các file này.

| File | Việc | Bị thay bởi (đang đăng ký run_all) |
|---|---|---|
| test_bai54_v3.py | BÀI 54 vòng 3 (23/10, WIP, tạm dừng) | test_bai54_v5*.py, test_bai54_quet_dong.py, test_bai54_v7*.py |
| test_bai54_v3_tester.py | BÀI 54 v3 tester | như trên |
| test_bai54_v4.py | BÀI 54 v4 coder (23/10) | như trên |
| test_bai54_v4_tester.py | BÀI 54 v4 tester (từng HONG 2/432 ca) | test_bai54_v5b_tester.py (ma trận lỗi khai báo) |
| test_bai54_v5c_tester.py | BÀI 54 v5c tester: độ phủ điểm đọc khai báo của quét động | test_bai54_quet_dong.py, test_bai54_v5d_tester.py |

Giữ tại `tests/` (không chuyển) vì bộ đang đăng ký import chúng:
- `test_bai54_v5d_tester.py` — `test_bai54_quet_dong.py` import làm danh sách 7 cách lách (ratchet v6).
- `test_bai54_v6_tester.py` — `test_bai54_v7.py` import.

Các file ở đây chạy từ `tests/` cũ (đường dẫn `BACKEND = ..`); muốn chạy lại thì chép tạm về `tests/`, không sửa tại chỗ.
