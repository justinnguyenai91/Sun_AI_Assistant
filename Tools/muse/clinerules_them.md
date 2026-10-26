## Chờ lệnh dài
- Cline cắt mọi lệnh sau 30 giây. Lệnh dài thì chạy nền, ghi ra file MỚI, cuối lệnh in dấu kết thúc:
  `(lệnh; echo "KET THUC rc=$?") > /tmp/<tên>.log 2>&1 &`
- Chờ bằng MỘT lệnh: `/srv/muse/tools/cho.sh /tmp/<tên>.log 'KET THUC rc=' 25`. Lệnh này chờ tối đa 25 giây, in 20 dòng cuối. Mã thoát: 0 là đã thấy mẫu, 1 là hết giờ, 2 là sai tham số.
- Hết giờ thì chạy đúng lệnh "Goi tiep" mà cho.sh in ra (lệnh này đã có số byte mới).
- KHÔNG viết vòng `sleep` + `tail`/`cat` để chờ. Lặp lại nguyên một lệnh 5 lần thì Cline sẽ dừng cả bài.
- Hết giờ 2 lần liền mà file không lớn thêm: kiểm tiến trình còn sống không (`ps -ef | grep <lệnh>`), rồi mới chờ tiếp.
  Nếu tiến trình đã chết thì đọc log và xử lý, không chờ nữa.

## Chạy test
- KHÔNG chạy `run_all --nhanh` và không chạy tầng 1 đầy đủ. Tầng 1 là việc của tester Claude.
- Chỉ chạy:
  - bộ chấp nhận ghi trong đề;
  - `cd Backend && /srv/muse/tools/tang1_muse.sh python3 tests/run_all.py --chi <các bộ nêu trong đề>` (gói Muse không có .venv: dùng python3);
  - hoặc chạy lẻ từng file test.
- Bộ dùng docker hoặc `run_all` luôn chạy qua `tang1_muse.sh`.

## Viết test
- Test không được chép bảng, danh sách từ hay regex của sản phẩm.
- Kỳ vọng phải lấy từ nguồn độc lập: đề bài, dữ liệu mẫu tự viết tay, hoặc quy tắc nói bằng lời. Không lấy bằng cách gọi lại hay sao lại mã đang kiểm.
- Test mà sửa sản phẩm sai cũng không đỏ là test hỏng.
