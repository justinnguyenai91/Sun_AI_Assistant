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


---

# REVIEW MUSE-R-B110v3b — chấm chéo MUSE-P1-B110-V3b-L2 (M1), trọng tâm patch 0003

## Kết luận

không còn lỗi

- Số lỗi: **THẬT 0, GIẢ ĐỊNH 0**.
- Patch 0003 (V3b) chuyển đúng từ "nhà máy" tiếng Hàn còn lại ở `Backend/app/services/data_freshness.py` (TRƯỚC ở dòng 96 và 152, dạng hằng chuỗi) sang `khung.tu_loai_han` trong `Backend/app/config/ontology.yaml` — dùng lại khoá `tu_loai_han` đã có của V3, chỉ thêm `nha_may: [공장]` vào cùng một dòng (yaml:1234), không khai trùng. Mã chỉ đọc cấu hình: `_tu_nha_may_han()` (data_freshness.py:94-122, cache 1 lần, ưu tiên registry đã nạp, không thì đọc ontology.yaml mặc định) và `_mau_nha_may()` (:125-129) cấp mẫu cho cả `_bo_cap_so_nha_may` (:131) và `factories_in` (:175). Hành vi Hàn/Việt/Anh giữ nguyên (bằng chứng T1/T3 dưới đây). Có thể deploy.

## Bảng kiểm

### T1 — Bộ chấp nhận (TRƯỚC = `goc` = master gói; `mid` = goc + 0001 + 0002, tức ngay trước 0003; SAU = `cham` = mid + 0003; chạy `python3 tests/<file>.py` từ `Backend`, python3 hệ thống vì gói không có .venv)

| Bộ | TRƯỚC | SAU |
| --- | --- | --- |
| test_rv_P1_B110_V3.py | DAT 7, LOI 1, rc=1 — đỏ duy nhất: ratchet data_freshness còn hằng từ nhà máy ở dòng [96, 152] (đỏ thật, đúng lỗi vòng trước) | DAT 8, LOI 0, rc=0 |
| test_b110_v3b.py (mới của bài) | không có file (bài chưa làm) | DAT 7, LOI 0, rc=0 (4 Hàn + 1 Việt + 1 Anh + 1 ca cấu hình không rỗng — đạt yêu cầu ≥3 Hàn + 1 vi + 1 en) |
| test_bai59_chap_nhan.py | (mid, theo REVIEW vòng trước đã kiểm) _moi còn `services/data_freshness.py` | DAT 285, SAI 1, rc=1; SAI duy nhất là ratchet `_moi` chỉ còn `app.py` (1 hằng, thuộc gói N3 — đề bảo bỏ qua). `services/data_freshness.py` KHÔNG còn trong `_moi` |
| test_b110_chap_nhan.py | không chạy lại (bộ dài; trạng thái mid không đổi phần B110 ngoài data_freshness) | DAT=1904 SAI=0, rc=0 (dw=0: 952/0, dw=1: 952/0); bản sao lách: V0 đỏ 0, V1 đỏ 264, V2 đỏ 656, V3 đỏ 220, V4 đỏ 176, V5 đỏ 48 — khớp từng số với tự báo |
| test_b110_them.py | DAT 22, LOI 0 (cả goc và mid) | DAT 22, LOI 0 |
| test_rv_B110v2.py | DAT 8, LOI 0 | DAT 8, LOI 0 |
| test_rv_b110.py | DAT 11, LOI 3 (3 đỏ đã biết: loi1 nm congjangABC, loi1 df congjangABC, loi4 nam khong la ten) | DAT 11, LOI 3 — y hệt, không đỏ mới |
| test_b65_7_thuc_the.py | (goc đỏ perf là việc của V3/0001, đã có trong SAU) | 0 lỗi / 392 ca, rc=0 |
| test_rv_P1_B110_V3b_L2.py (mới, của lượt chấm này) | DAT 13, LOI 0 trên mid (hành vi trước V3b) | DAT 13, LOI 0, rc=0 |

### T2 — Không hồi quy (bộ `grep -l "data_freshness|factories_in|_bo_cap_so_nha_may"`, trừ run_all và muse_loai.txt; SAU, cùng cách chạy)

- Xanh y hệt tự báo: b58_do_moi 155/155, b58_moc_tuong_doi 186/186, b58_tester2 29/29, b58_tester 140/140, b65_7_luot2 0 lỗi/146, b86_b88 0/38, b86_b88_tester 0/57, bai56_v4 0 lỗi (36 ca), dinh_tuyen_chung 0/1119, kiem_so_chung 0/412, thoi_gian_chung 0 lỗi (778 ca).
- test_bai56.py đỏ rc=1 `KeyError: 'chanso_fr'` (D8b) trên SAU — chạy lại trên mid (trước 0003) cũng đỏ y hệt rc=1 cùng KeyError: lỗi tiền tồn, ngoài phạm vi file được sửa, không phải hồi quy của 0003.

### T3 — Câu THẬT cùng lớp, không có trong test của bài (trong `Backend/tests/test_rv_P1_B110_V3b_L2.py`, 13 ca, xanh cả SAU lẫn mid)

- Hàn tên lạ (không phải tên đã biết): `공장 ABC의 재고` -> báo lạ `abc`; `DEF공장 생산량` -> `def`; `GHI공장의 재고` -> `ghi`.
- Hàn tên đã biết viết cách: `DJVN 공장 생산량` -> DJVN1; `TMS 공장의 생산량` -> FAC01.
- Việt/Anh tên lạ (test của bài chỉ có tên đã biết cho vi/en): `nhà máy ABC` -> `abc`; `plant XYZ` -> `xyz`; `factory ABC` -> `abc`.
- Đường `_bo_cap_so_nha_may` mà test của bài không phủ: `공장 1`, `1공장`, `공장 12`, `nha may 2`, `factory 3` đều bị bỏ cặp từ+số (câu còn toàn khoảng trắng).
- Ngoài file test: probe 21 ca factories_in/_bo_cap_so_nha_may (Hàn/Việt/Anh, tên biết/lạ, số trước/sau) cho kết quả GIỐNG HỆT giữa goc và SAU (diff rỗng) — kể cả ca tiền tồn `공장DEF` (tên lạ dính sau từ nhà máy) cho None ở cả hai bản: hạn chế cũ của B110, không phải hồi quy V3b, và đã nằm trong 3 đỏ đã biết của test_rv_b110.

### T4 — Đột biến trên mã SAU (worktree tạm, không sửa gói; đã hoàn nguyên)

| Đột biến | Bị bắt bởi |
| --- | --- |
| M1: thêm lại hằng chuỗi tiếng Hàn của từ nhà máy vào cuối data_freshness.py | test_rv_P1_B110_V3.py DAT 7, LOI 1 (ratchet dòng 435). test_b110_v3b vẫn 7/0 — đúng như đề dự tính (bai59/rv bắt, không phải test mới) |
| M2: xoá khoá `nha_may` khỏi `tu_loai_han` trong ontology.yaml | test_b110_v3b DAT 4, LOI 3 (cấu hình rỗng + ABC/XYZ lạ mất báo lạ); test_rv_P1_B110_V3 DAT 7, LOI 1 — khớp tự báo |
| M3: `_mau_nha_may()` bỏ phần đọc cấu hình (chỉ còn mẫu vi/en) | test_b110_v3b DAT 5, LOI 2; test_rv_P1_B110_V3 DAT 7, LOI 1 |

Ghi nhận (không phải lỗi): ở M2/M3, hai ca Hàn với tên ĐÃ BIẾT (TMS/DJVN) trong test_b110_v3b vẫn xanh vì `factories_in` nhận tên đã biết qua `thuc_the.ten_nha_may_go` trước khi cần tới từ nhà máy — tức 2 ca đó yếu, nhưng các ca tên lạ + ca cấu hình-không-rỗng đã phủ đúng phần cấu hình, nên đột biến vẫn bị bắt.

### T5 — Phạm vi

- 0003 chỉ đổi đúng 3 file đề cho phép: `Backend/app/services/data_freshness.py`, `Backend/app/config/ontology.yaml`, thêm mới `Backend/tests/test_b110_v3b.py`. Không đổi assertion test cũ, không sửa app.py/planner/ratchet, không thêm thư viện (diff requirements/constraints rỗng).
- Các dòng thêm trong data_freshness.py không chứa chữ Hàn (đã grep ký tự Hangul trên diff: rỗng) — comment/docstring sạch; chữ Hàn chỉ nằm trong ontology.yaml (cấu hình, đúng luật BAI59).
- Toàn bộ chuỗi patch: 0001 sửa 4 file của V3, 0002 chỉ thêm test RV + REVIEW của vòng trước — đúng như đề mô tả.

## Ý KIẾN riêng (bắt buộc)

Đúng TẦNG và TẬN GỐC: từ theo ngôn ngữ được đưa về đúng một nguồn cấu hình chung (`khung.tu_loai_han`, dùng lại chỗ V3 đã mở, không khai trùng), mã sản phẩm chỉ đọc cấu hình qua một hàm có cache dùng chung cho cả hai nơi gọi (`_bo_cap_so_nha_may` và `factories_in` cùng qua `_mau_nha_may()`), không vá theo từng câu và không đụng ratchet/baseline. Phần để lại: không có trong phạm vi V3b. Ngoài phạm vi: `Backend/app/app.py` còn 1 hằng Hàn trong ratchet `_moi` của bai59 (thuộc gói N3, đề bảo bỏ qua) và 3 đỏ đã biết của test_rv_b110 + lỗi tiền tồn của test_bai56 — tất cả đều có trước 0003 và không đổi sau 0003.

## GIẢ ĐỊNH (ghi gọn, không tính là lỗi, không cần test đỏ)

- `_tu_nha_may_han()` (data_freshness.py:94-122): nếu registry đã nạp mà `tu_loai_han` không có `nha_may` (hoặc rỗng), mã rơi về đọc ontology.yaml mặc định — tester dùng ontology tùy chỉnh cố ý bỏ từ này mới gặp, người dùng nhà máy dùng file mặc định thì không. Cùng họ với ghi nhận GIẢ ĐỊNH ở REVIEW vòng trước về scope_filters.

