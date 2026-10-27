# REVIEW MUSE-R-B110v3 — chấm chéo MUSE-P1-B110-V3 (M1)

## Kết luận

- Số lỗi: **THẬT 1, GIẢ ĐỊNH 0** (mục GIẢ ĐỊNH cuối chỉ ghi 1 hạn chế đã được tự thừa nhận, không tính là lỗi).
- Bài V3 sửa đúng 2 hồi quy trong phạm vi file được phép, nhưng **không đạt chuẩn SAI=0 của chính đề V3** vì còn 1 vị trí do B110 thêm nằm ngoài danh sách file được sửa. Không được deploy với tuyên bố bai59 SAI=0.

## Lỗi

### 1. THẬT — data_freshness.py vẫn chứa từ nhà máy tiếng Hàn dạng hằng chuỗi trong mã, vi phạm luật BAI59

Mô tả: `Backend/app/services/data_freshness.py:96` và `:152` vẫn dùng hằng chuỗi tiếng Hàn cho từ "nhà máy" trong mẫu của `_bo_cap_so_nha_may` và `factories_in`. Luật BAI59 yêu cầu mọi từ ngữ theo ngôn ngữ phải nằm ở cấu hình, mã chỉ đọc cấu hình; ratchet của test_bai59 vẫn báo mới ở file này.

Bằng chứng nguồn gốc B110: dòng 91 ghi `# B110: so nha may ...` ngay trên hàm dùng mẫu ở dòng 96; tự báo của M1 cũng ghi `factories_in (B110)`; hash của từ này (`19d82475f016`) không có trong baseline ratchet của test_bai59 (14 hash của file này) cũng không có trong phần bổ sung B102c1, trong khi V3 không sửa file này (diff goc..cham của file này rỗng, đã kiểm bằng diff trực tiếp).

Test đỏ (1 dòng, chạy trên mã của bài, rc=1):

```
cd Backend && ../.venv/bin/python tests/test_rv_P1_B110_V3.py
```

Kết quả trên mã SAU: `RV-P1-B110-V3 DAT 7, LOI 1`, dòng đỏ duy nhất là `ratchet data_freshness khong chua hang tu nha may: duoc [96, 152], ky vong []`.

Kỳ vọng đúng: sau khi chuyển từ này sang cấu hình (kiểu `khung.tu_loai_han` mà V3 đã làm cho scope/nhieu_line ở `Backend/app/config/ontology.yaml`), mã không còn hằng chuỗi tiếng Hàn đứng riêng đó, trong khi hành vi giữ nguyên — test RV kèm kiểm chứng hành vi `factories_in('ABC공장의 생산량')[1] == 'abc'`, hiện đã xanh, nên vòng sửa sau không được làm mất hành vi này.

Test chấp nhận đối chứng (cũng đỏ trên mã của bài, rc=1): `cd Backend && ../.venv/bin/python tests/test_bai59_chap_nhan.py` cho `DAT=285 SAI=1`, dòng ratchet `_moi` là `{'app.py': [...1...], 'services/data_freshness.py': [('공장', 2)]}`. Lưu ý: ca SAI này gộp cả app.py (N3v2, không tính vào bài này) và data_freshness; test RV ở trên mới tách riêng được data_freshness.

Lưu ý phạm vi: đề V3 cấm sửa data_freshness.py nhưng chuẩn đạt của đề V3 lại yêu cầu bai59 SAI=0 — hai điều này mâu thuẫn nhau khi còn app.py (N3) và data_freshness (B110). Lỗi này vì vậy không phải do code trong phạm vi V3 viết sai, mà là hồi quy B110 còn sót mà V3 không được phép sửa; Sun phải hoặc mở file này cho vòng sau, hoặc cập nhật baseline, chứ không thể coi V3 đã đạt SAI=0.
## Bảng kiểm

### T1 — Bộ chấp nhận (TRƯỚC = nhánh goc, SAU = nhánh cham, cùng lệnh, .venv ở root gói, chạy từ Backend)

| Bộ | TRƯỚC | SAU |
| --- | --- | --- |
| test_b65_7_thuc_the.py | HONG 1 lỗi / 392 ca (ca perf) | DAT 0 lỗi / 392 ca, rc=0 |
| test_bai59_chap_nhan.py | HONG 1 lỗi / 286 ca, DAT=285 SAI=1; _moi gồm app.py 1, planner/nhieu_line.py 2, planner/scope_filters.py 2, planner/thuc_the.py 4 (phần sau bị cắt ở 900 ký tự khi in; file data_freshness không đổi qua V3 nên trạng thái của nó không đổi) | HONG 1 lỗi / 286 ca, DAT=285 SAI=1; _moi chỉ còn app.py 1 + services/data_freshness.py (공장, 2); thuc_the/scope_filters/nhieu_line/ten_goi_map về 0 mới |
| test_b110_chap_nhan.py | Không chạy lại TRƯỚC vì bộ dài; SAU khớp tự báo | DAT=1904 SAI=0 (964 ca x 2 chế độ, dw=0: 952/0, dw=1: 952/0), ban sao lách sai 0, rc=0 |
| test_b110_them.py | DAT 22, LOI 0 | DAT 22, LOI 0 |
| test_rv_B110v2.py | DAT 8, LOI 0 | DAT 8, LOI 0 |
| test_rv_b110.py | DAT 11, LOI 3 (3 đỏ đã biết) | DAT 11, LOI 3 (giữ nguyên) |
| test_b102c1_v5_chap_nhan.py | DAT 269 SAI 0 | DAT 269 SAI 0 |
| test_ten_goi_map.py | DAT 0 lỗi (330/330) | DAT 0 lỗi (330/330) |
| test_b65_7c3.py | DAT 0 lỗi / 255 ca | DAT 0 lỗi / 255 ca |
| test_dinh_tuyen_chung.py | Chỉ chạy SAU | DAT 0 lỗi / 1119 ca |
| test_kiem_so_chung.py | Chỉ chạy SAU | DAT 0 lỗi / 412 ca |

Bài tự nêu còn đỏ: bai59 SAI=1 — kiểm lại đúng số (1) và đúng thành phần sau sửa (app.py + data_freshness), nhưng tự báo nói "trong phạm vi" là chưa đủ cho chuẩn đạt SAI=0 tuyệt đối của đề V3 (xem lỗi 1).

### T2 — Không hồi quy

Các bộ trong đề V3 (bảng trên) trước/sau cùng số ca, trừ 2 hồi quy đã sửa (b65 perf, ratchet trong phạm vi). Không có bộ nào mới đỏ. Bộ dinh_tuyen_chung (1119/0) và kiem_so_chung (412/0) chạy SAU đều xanh. Các bộ grep-liên quan thêm chạy ở worktree SAU: b65_7b_nhieu_line_muse 102/0, b65_7_luot2 146/0, b102c1_dong 83/0, b65_7c 52/0, b65_4c 136/0, b82 66/0, b62d_nhan_token 107/0 — không phát hiện đỏ mới.
### T3 — Câu thật cùng lớp, không có trong test của bài (đều xanh trên SAU, nằm trong test_rv_P1_B110_V3.py)

- P1 `라인 RA01에서 생산량` -> lineCode RA01 (trợ từ 에서, mã chưa có trong test của bài).
- P2 `공정 PR01는 생산량` -> processCode PR01 (trợ từ 는).
- P3 `라인 LA01의 생산량` -> lineCode LA01 (từ loại Hàn đứng trước mã, trợ từ 의 sau mã).
- P4 `공정 ST01로 생산량` -> processCode ST01 (trợ từ 로).
- P5 `_gan_line('라인 CA01의 생산량', 'CA01')` -> True.
- P6 `factories_in('ABC공장의 생산량')[1]` -> 'abc' (trợ từ 의 dính vào từ nhà máy Hàn).
- P7 `nha_may_trong_cau('생산량 ABC 공장')['la']` -> ['ABC'].
- Perf Hàn sạch (đo lại sau khi b110 xong, cùng script, 20 lần): câu `공장 ` x 2500 (7500 ký tự) SAU 28.8 ms/lần, TRƯỚC 32.0 ms/lần, đều dưới 50 ms; câu không Hàn `nhà máy ` x 2500 SAU 3.3 ms/lần. Con số 164.9 ms/lần đo vội trước đó ở lần chạy đầu đã bị nhiễu tải lười và không lặp lại được khi đo sạch, nên không tính là phát hiện.

### T4 — Đột biến trên mã SAU (trong worktree tạm, không sửa gói; mỗi đột biến đều bị test của bài bắt)

- M1: bỏ guard `_la_chu_han` ở `_do_dai_tro_tu_han`/`_bo_tro_tu_cuoi` trong thuc_the.py -> test_b65_7_thuc_the.py về HONG 1 lỗi / 392 ca (đúng ca perf).
- M2: thêm 1 literal Hàn vào cuối thuc_the.py -> test_bai59_chap_nhan.py vẫn SAI=1 nhưng _moi thêm `planner/thuc_the.py: ('가', 1)`.
- M3: cho `_tu_loai_han()` trong scope_filters.py trả rỗng -> test_b110_them.py từ 22/0 thành DAT 17, LOI 5 (scope lineHan/processHan và _gan_line Hàn đều đỏ).

### T5 — Phạm vi

- Patch của bài chỉ đổi 4 file, đúng danh sách đề V3: `Backend/app/planner/thuc_the.py`, `Backend/app/planner/scope_filters.py`, `Backend/app/planner/nhieu_line.py`, `Backend/app/config/ontology.yaml`. Không đổi test cũ (diff Backend/tests/ rỗng), không thêm thư viện (diff requirements/constraints rỗng).
- Trong phạm vi, ratchet về 0 mới: nhieu_line 0 literal Hàn, thuc_the/scope_filters chỉ còn literal đã có trong baseline (thuc_the `_NHAN_LOAI_KO`, scope_filters `_NOI_TOKEN` bổ sung B102c1, ten_goi_map không sửa).

## Ý KIẾN riêng (bắt buộc)

Đúng TẦNG và TẬN GỐC trong phạm vi file được phép: perf được sửa ở gốc (guard ký tự Hàn trước khi nạp cấu hình, index theo ký tự đầu/cuối, cache theo nội dung ontology ở `Backend/app/planner/thuc_the.py:269-304` và `Backend/app/planner/scope_filters.py:151-183`), không phải vá theo từng câu; ratchet được sửa ở gốc (chuyển từ loại Hàn sang `khung.tu_loai_han` ở `Backend/app/config/ontology.yaml`, mã chỉ đọc cấu hình), không phải sửa ratchet hay baseline. Phần để lại: `Backend/app/services/data_freshness.py:96,152` (lỗi 1, cần vòng sau mở file này) và `Backend/app/app.py` (câu Hàn của N3v2, không thuộc B110, không tính vào bài này).

## Không tính là lỗi của bài này

- `Backend/app/app.py`: mẫu câu Hàn trong `mark_note` của N3v2 (ratchet _moi SAU còn 1 câu này). Ngoài phạm vi V3 và không phải do B110, nên không tính vào số lỗi THẬT của V3; Sun cần N3v2 sửa hoặc cập nhật baseline.
- `test_rv_b110.py` 3 đỏ đã biết: TRƯỚC và SAU đều DAT 11, LOI 3, không phải hồi quy mới.

## GIẢ ĐỊNH (ghi gọn, không cần test đỏ, không tính là lỗi)

- `_tu_loai_han()` ở `Backend/app/planner/scope_filters.py:151-183`: nếu registry chưa nạp, nó đọc trực tiếp file ontology.yaml mặc định; nếu tester dùng `DomainRegistry` với ontology_path tùy chỉnh mà chưa nạp registry trước, từ loại Hàn sẽ lấy từ file mặc định. Chỉ tester dùng đường dẫn tùy chỉnh mới gặp, không phải người dùng nhà máy; tự báo của M1 đã thừa nhận điểm này (mục chưa chắc số 2).
