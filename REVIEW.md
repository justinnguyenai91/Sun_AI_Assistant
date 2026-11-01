# REVIEW — MUSE-R-MHM-P5-CHO (chấm chéo MUSE-MHM-P5-CHO của M2)

## Kết luận

không còn lỗi

Số lỗi: THẬT 0, GIẢ ĐỊNH 0. Không có test đỏ nào trên mã của bài; file
`Backend/tests/test_rv_MHM_P5_CHO.py` kèm theo là các ca thăm dò T3, DAT trên
mã của bài và đỏ (ModuleNotFoundError) trên goc — nó chứng minh phạm vi đã
kiểm, không phải một lỗi.

## Bảng kiểm

### T1 — Bộ chấp nhận (đề MUSE-MHM-P5-CHO)

- Lệnh: `cd Backend && python3 tests/test_mhm_p5_cho_bo_sung_chap_nhan.py`
- TRƯỚC (goc, worktree riêng, không sửa gói): HONG — 6 lỗi (13 ca):
  A2, A3, A4, A5, C1, F1. Đúng số và đúng lý do M2 tự báo.
- SAU (mã của bài, nhánh cham): HONG — 2 lỗi (13 ca), chỉ A3 và A4.
- A3/A4 còn đỏ KHÔNG tính là lỗi của bài: cả hai đều dùng cụm
  "Từ sáng tới giờ", mà bộ đọc thời gian chung hiện chưa hiểu cụm này
  (`hieu_thoi_gian('Từ sáng tới giờ') = []` trước P4). Đề gốc nói rõ điều này
  CHẤP NHẬN ĐƯỢC ở vòng này, và bắt buộc xanh chỉ là B, C, D, E, F.
  Các ca bắt buộc đều xanh: B1, B2, B3, C1, D1, E1, F1 (F1 chứng minh logic
  ghép bằng khung giờ rõ "từ 8h đến 9h30"), cùng A1, A2, A5, A6.
- Bộ đơn vị mới của bài: `cd Backend && python3 tests/test_cho_bo_sung.py` —
  DAT 11/11 khẳng định.

### T2 — Không hồi quy

Các bộ chạy trên mã của bài (python3, từ Backend, không docker theo đề gốc):

- test_b66_dem_serial.py: DAT — 0 lỗi
- test_b66_noi.py: DAT — 0 lỗi / 32 ca
- test_b66_noi_b.py: DAT — 0 lỗi / 59 ca
- test_b53b1_ngu_canh.py: DAT — 0 lỗi / 125 ca
- test_b53a_hoithoai.py: DAT — 0 lỗi / 730 ca
- test_b102b_chu_phien_e2e.py: DAT — 0 sai
- test_b69_ke_thua_ky.py: DAT — 0 lỗi / 332 ca
- test_nguong_gia_dinh.py: DAT — 0 lỗi / 220 ca

Không bộ nào trong số này nằm trong `Backend/tests/muse_loai.txt`
(grep trả rc=1, không có dòng khớp). Không có bộ đỏ mới so với M2 tự báo.
Tập grep `update_context|clarify` đầy đủ (~80 file, gồm helper và các bộ
bị loại) không chạy hết trong gói này, đúng như M2 ghi; các bộ bị loại là
việc của tester Claude trước khi gộp.
### T3 — Tận gốc hay vá: ≥5 câu thật cùng lớp, không nằm trong danh sách của bài

Tất cả chạy qua `cho_bo_sung.thu_ghep` công khai (file test_rv kèm theo),
máy EOLE 1 trong fixture của repo, cùng mốc 2026-10-21 15:20:40+07:00:

- "8h-9h30" → ghép thành câu gốc + "8h-9h30". DAT.
- "hôm nay từ 8h đến 9h30" → ghép. DAT.
- "từ 08:00 đến 09:30" → ghép. DAT.
- "từ 8 giờ đến 9 giờ 30" → ghép. DAT.
- "from 8am to 9:30am" (EN) → ghép. DAT.
- Biên 10 phút: đúng 10 phút vẫn ghép, 10 phút 1 giây thì không. DAT.
- "Đếm serial máy EOLE 2 từ 8h đến 9h30" (câu mới đủ ý cho máy khác)
  → không ghép, không ghép đôi. DAT.
- "Count serials through machine EOLE 1 from 8am to 9:30am" (câu mới đủ ý
  bằng EN) → không ghép. DAT.
- "sáng nay" một mình → không ghép; kiểm chéo cho thấy câu trực tiếp
  "Đếm số serial đi qua máy EOLE 1 sáng nay" cũng hỏi lại khung giờ, nên
  việc không ghép là nhất quán với dem_serial (cần khung giờ, không chỉ
  ngày), không phải lỗi của tầng CHO.

### T4 — Đột biến trên mã SAU (trong /tmp, không sửa gói)

Mỗi đột biến chạy bộ chấp nhận + bộ đơn vị của bài trên một bản sao:

1. Bỏ xoá khóa sau lượt kế (app.py: `{"cho_bo_sung": None}` thành giữ
   nguyên mục chờ): bộ chấp nhận HONG — 3 lỗi (A3, A4, A5) thay vì 2;
   A5 đỏ trực tiếp vì khóa còn lại. BẮT ĐƯỢC.
2. Bỏ kiểm hết hạn (cho_bo_sung.py: ngưỡng thành số rất lớn): bộ chấp nhận
   vẫn HONG — 2 lỗi (A3, A4, vì ca C dùng cụm chưa đọc được trước P4),
   nhưng bộ đơn vị ĐỎ tại "khong ghep: qua han 30 phut". BẮT ĐƯỢC.
3. Bỏ kiểm nhà máy (cho_bo_sung.py: điều kiện khác nhà máy thành False):
   bộ chấp nhận vẫn HONG — 2 lỗi (lý do như trên, ca D dùng cụm P4),
   nhưng bộ đơn vị ĐỎ tại "khong ghep: doi nha may TMS -> DJVN".
   BẮT ĐƯỢC.

Nhận xét trung thực như M2 đã ghi: B3/C1/D1 của bộ chấp nhận chỉ đỏ sau
khi P4 gộp (vì cụm "Từ sáng tới giờ" chưa đọc được); ở vòng này ba kiểm
trên vẫn được bắt, lần lượt bởi A5 và hai ca đơn vị.

### T5 — Phạm vi

- `git diff goc..HEAD --stat`: đúng 4 file trong danh sách đề cho phép,
  toàn là thêm dòng (261 dòng thêm): `Backend/app/planner/cho_bo_sung.py`
  (mới), `Backend/app/app.py` (đúng hai khối: đầu lượt ~2773 và khối
  dem_serial ~3748), `Backend/app/planner/context_manager.py` (chỉ thêm
  khóa `cho_bo_sung` vào cache, ~309-316),
  `Backend/tests/test_cho_bo_sung.py` (mới).
- Không sửa `test_mhm_p5_cho_bo_sung_chap_nhan.py`, `_mhm_p4p5_lib.py`,
  `tests/run_all.py` (diff của các file này = 0 dòng); không thêm thư viện.
- Nơi gọi hàm mới: chỉ `Backend/app/app.py:2782` (thu_ghep) và
  `Backend/app/app.py:3760` (ghi); context_manager chỉ cho khóa đi qua
  cache, không đổi chỗ khác.
- Kiểm lý do HoiLai ở khối ghi: danh sách gồm thieu_khung, khung_hong,
  khung_dao, khung_nhieu_ngay, khung_qua_nua_dem, khung_tuong_lai,
  hoi_ngay — bao hết các lý do khung giờ của dem_serial_service; các lý
  do còn lại (nhieu_may, thieu_nha_may, ngay_hong — ngày không đọc được
  từ args, không phải khung giờ) không ghi mục khung_gio là đúng.

## Ý kiến riêng (bắt buộc)

- Đúng TẦNG: trạng thái chờ sống trong ngữ cảnh phiên qua
  `context_manager.update_context` (không biến toàn cục, không cache riêng),
  quyết định ghép nằm trong hàm thuần `cho_bo_sung.thu_ghep`
  (`Backend/app/planner/cho_bo_sung.py:101`), và tính hợp lệ của khung
  giờ do bộ đọc thời gian chung quyết định, không so chuỗi riêng.
- TẬN GỐC trong phạm vi đề: bài đóng đúng ca B100 (dem_serial thiếu
  khung giờ) ở cả hai đầu — ghi mục chờ khi hỏi lại và ghép + xoá ở lượt
  kế — chứ không vá theo từng câu trả lời cụ thể. Phần còn đỏ A3/A4 là
  nợ của gói P4 (bộ đọc chưa hiểu "Từ sáng tới giờ"), không phải của bài
  này, và đề đã cho phép để lại tới sau khi P4 gộp.
- Phần để lại (không tính lỗi, đã được M2 ghi rõ trong XONG.txt):
  (a) mục chờ chỉ sống qua cache của update_context, không có cột DB —
  nếu cache mất trước lượt kế thì mục mất và hệ thống xử lý như câu mới
  (`Backend/app/planner/context_manager.py:309-316`);
  (b) theo hợp đồng "lượt kế luôn xoá", một lời đáp filler như "ừ" cũng
  xoá khóa, nên khung giờ rõ ở lượt SAU "ừ" sẽ không còn ghép vào câu cũ
  — muốn giữ chờ qua filler thì phải đổi hợp đồng, không phải sửa lén
  trong bài này;
  (c) các câu hỏi lại khác (thiếu máy, thiếu nhà máy, hỏi kỳ, thiếu trường
  hồ sơ) vẫn chưa có mục chờ — M2 đã liệt kê ở mục CHO CUNG LOAI, thuộc
  các gói khác, không sửa trong bài này.

## Đã thử nhưng không tính lỗi (gọn, cuối mục)

- GIẢ ĐỊNH: `luc` trong tương lai (mục chờ ghi lúc sau giờ hiện tại) thì
  `(now - luc)` âm nên vẫn ghép. Người dùng thật không đặt được `luc` (do
  hệ thống ghi lúc hỏi lại); chỉ có thể tạo bằng cách sửa trực tiếp ngữ
  cảnh. Không tính lỗi.
- Câu trả lời lẫn chủ đề (vd "từ 8h đến 9h30, còn dừng máy thì sao?"):
  hệ thống đếm serial EOLE 1 và bỏ phần dừng máy — nhưng đó là hành vi
  của bộ phân tích câu đã ghép / câu trực tiếp, không riêng tầng CHO, và
  đề không đặt kỳ vọng xử lý đa ý định trong một lượt. Không tính lỗi.
- Hậu tố "cho máy EOLE 2" sau khung giờ: câu ghép nhắc hai máy nên hệ
  thống trả "không thấy máy" thay vì đếm sai máy — phục hồi an toàn, không
  đếm lén sai máy. Không tính lỗi.

