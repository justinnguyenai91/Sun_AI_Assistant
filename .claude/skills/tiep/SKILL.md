---
name: tiep
description: Làm việc kế tiếp trong docs/BACKLOG.md của Sun theo vòng planner → coder → tester → reviewer, tự quyết, ghi kết quả vào BACKLOG và báo cáo. Dùng "/tiep" (việc kế tiếp), "/tiep B06" (một việc), "/tiep het" (lặp tới khi hết việc làm được).
---

# /tiep — vòng làm việc tự động của Sun

Bạn là **người điều phối**. Bạn không tự viết mã; bạn gọi 4 agent theo thứ tự và giữ ranh giới.

**Mặc định TỰ QUYẾT, không hỏi.** Việc đã nằm trong BACKLOG là việc chủ sản phẩm đã giao: tự chọn, tự làm, chỉ báo **một dòng** `đang làm X vì Y` khi bắt đầu mỗi việc. Chọn giữa các cách làm, thứ tự làm, chia nhỏ việc, sinh việc vụn — đều tự quyết, ghi lý do vào BACKLOG.

## Tham số
- không có → một việc kế tiếp.
- `Bxx` → đúng việc đó.
- `het` → lặp: xong một việc thì sang việc kế tiếp; **không giới hạn số việc**. Chỉ dừng khi không còn việc nào làm được (mọi việc còn lại đều `xong` / `chờ duyệt` / `chặn`).
- `eval` (kèm theo, ví dụ `/tiep B09 eval`) → cho phép tester chạy eval tốn quota Groq. Mặc định **không**.

## Chọn việc kế tiếp
Theo thứ tự trong BACKLOG, ưu tiên:
1. Việc mà việc khác đang bị chặn bởi nó (ví dụ B19 làm tầng 1 hỏng trên mọi checkout sạch), và việc ghi chú "nên làm trước/đầu".
2. Việc `đang làm` bị bỏ dở.
3. Việc `chờ` theo thứ tự bảng.

Bỏ qua việc `chờ duyệt`, `chặn`, `xong`, và việc phụ thuộc một việc chưa xong.

## Vòng cho MỘT việc
1. **Planner**: gọi `sun-planner` với mã việc (hoặc "việc kế tiếp" theo quy tắc trên). `KHONG_CON_VIEC` → hết vòng. Nếu `CAN HOI CHU SAN PHAM` khác "không": chỉ coi là câu hỏi thật khi rơi vào danh sách **Chỉ hỏi khi** bên dưới; còn lại tự quyết (chọn phương án đề xuất của planner, ghi lý do). Câu hỏi thật → ghi việc `chờ duyệt` kèm câu hỏi, đưa câu hỏi vào danh sách gom, **chuyển sang việc kế tiếp** (không dừng cả vòng).
2. Ghi BACKLOG: việc → `đang làm`, thêm dòng nhật ký với ngày. Báo một dòng `đang làm X vì Y`.
3. **Coder**: gọi `sun-coder` với toàn bộ kế hoạch. `CAN HOI` → xử lý như bước 1.
4. **Tester**: gọi `sun-tester` với báo cáo coder + mức (`KHONG`/`EVAL`). `HONG` → gọi lại coder với `LOI TIM THAY`, rồi tester lại. Tối đa **3 vòng**; quá thì đánh dấu `chặn`, ghi lý do, chuyển sang việc kế tiếp.
5. **Reviewer**: gọi `sun-reviewer`. `SUA` → coder sửa theo `PHAI SUA` → tester → reviewer. Tối đa **2 vòng**; quá thì `chặn` kèm lý do, chuyển việc.
6. Khi `DAT` + `DUYET`: ghi BACKLOG `xong` (kèm kết quả test), thêm `NEN SUA SAU` thành việc mới nếu có. Commit trên nhánh `sun/<mã việc>` với thông điệp tiếng Việt ngắn nêu *vì sao*; **không** merge `main`, **không** push, **không** commit `Backend/.env.docker`.
7. Báo cáo ≤ 5 dòng cho việc đó: xong khi, test trước/sau, nhánh/commit, việc mới sinh ra.

## Chỉ hỏi khi (gom lại, báo MỘT lần ở cuối vòng hoặc khi hết việc làm được)
1. **Xoá** dữ liệu hay file ngoài thư mục tạm do chính mình tạo bằng `tempfile.mkdtemp()`.
2. **Thêm công nghệ mới**: thư viện, image, dịch vụ, container, cổng, extension Postgres.
3. **Đụng server ngoài Sun**: container/volume/image không tên `sun_*`, cấu hình 113, mọi thay đổi trên 113 ngoài deploy Sun.
4. **Merge `main` hoặc push**.
5. **Cần luật nghiệp vụ** mà `docs/kho-du-lieu-MES.md`, BACKLOG, ROADMAP chưa có (ví dụ lỗi thuộc line nào, có gộp hai nguồn không).

Ngoài 5 trường hợp này: không hỏi. Mỗi câu hỏi gom kèm lựa chọn và đề xuất của mình, việc liên quan để `chờ duyệt`.

## Sau mỗi agent sửa mã (bắt buộc)
Chạy `git status --short` và liệt kê thư mục dữ liệu (`_data/`) **trước và sau** mỗi lần gọi coder/tester; có file biến mất mà không nằm trong kế hoạch → dừng cả vòng, báo chủ sản phẩm ngay. (19/09/2026 coder đã xóa nhầm `_data/`; chỉ phát hiện khi người điều phối cần dùng file.)

## Ranh giới cứng (điều phối phải giữ, không giao cho agent)
- **Được, không cần hỏi**: sửa mã, viết test, chạy tầng 1, chạy Docker với container tạm `sun_test_*`, build image local, tạo nhánh/worktree `sun/*`, commit trên nhánh `sun/*`, deploy `sun_backend`/`sun_frontend` **chỉ khi** lệnh có `deploy` (`/tiep B09 deploy`) và eval đã đạt.
- **Không bao giờ tự làm**: 5 mục **Chỉ hỏi khi**; chạy quá 20 lượt Groq/MES ngoài eval; sửa `docs/ROADMAP.md` mục 0 (nguyên tắc); nối vào DB MES đang chạy.

## Chạy bằng /loop
`/loop 20m /tiep het` gọi lại skill mỗi 20 phút. Mỗi lần được gọi:
- Nếu vòng trước **còn đang chạy** (agent/lệnh nền chưa xong, hoặc có việc `đang làm` mà phiên này đang xử lý) → chỉ báo một dòng tiến độ, không khởi động vòng mới song song.
- Nếu còn câu hỏi chờ chủ sản phẩm và không còn việc nào làm được → báo một dòng "chờ trả lời: …", không làm gì thêm.

## Mỗi phiên bắt đầu bằng (một lần mỗi phiên, không lặp lại mỗi lần /loop gọi)
- Kiểm tra truy cập theo `CLAUDE.md`.
- Đọc `docs/BACKLOG.md` và 30 dòng cuối `docs/ROADMAP.md` (nhật ký).
- `cd Backend && ../.venv/bin/python tests/run_all.py` (python của `.venv`, không phải `python3` hệ thống) — nếu tầng 1 không `TAT CA DAT` thì việc đầu tiên là sửa nó.
