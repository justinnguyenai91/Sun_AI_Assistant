# BAO-KHOANH-E880A — loss time năm 2025 và 2026: cắt 3 tháng giữ ĐUÔI, không giữ đầu (M2, KHOANH, KHÔNG sửa code)

Gốc: `7c6b62bc57da` (bản lưu 1 commit `5c1065b` trong ws). Chỉ đọc code, chạy probe tạm ở `/tmp` và test lẻ; KHÔNG patch file nào trong `Backend/`. Không gọi MES/LLM/DB. `groq_keys.py` thiếu trong snapshot nhưng probe import được thẳng bằng `python3`, không cần stub. `BAO-KHOANH-E875` không có trong `docs/phien/` nên báo cáo này theo dạng `BAO-KHOANH-E866.md` (file khoanh gần nhất có sẵn).

Câu hỏi: `thời gian dừng máy năm 2025 và 2026` (mô phỏng: `loss time 2025, 2026`, EN `loss time for 2025 and 2026`, KO tương đương), ngày hỏi 21/11/2026, nhà máy TMS, công cụ `dung_may`, entity `loss_time`, `loai_so` `san_xuat` (`Backend/app/config/ontology.yaml:1837`). Nhà máy không ảnh hưởng chuỗi thời gian (doi_moc/clamp không đọc nhà máy; phiếu mô phỏng không mang `nha_may_nguyen_van`).

## Bảng trước (tái hiện)

Lệnh repro (script tay, ở `/tmp`, không commit): `cd Backend && python3 /tmp/repro_e880a.py` — chuỗi thật `ticket_adapter.to_legacy_obj` -> `hieu_cau.kiem_khung` -> `kieu_thoi_gian.doi_moc` (hom_nay 2026-11-21, `san_xuat`) -> `decision_engine._cut_open_actual_period` -> `_clamp_time_range` -> `ktl.cau("cat_pham_vi", ...)` như `app.py:7011`.

| biến thể phiếu tay | khung sau kiem_khung | doi_moc | sau cắt mở + cắt 3 tháng | ghi chú cat_pham_vi (vi) |
|---|---|---|---|---|
| F: `ngay_ten`, `nam_nguyen_van` = `năm 2025 và 2026` | `ngay_ten` giữ nguyên | 2025-01-01..2026-11-21 | 2026-09-01..2026-11-21 | `… lấy dữ liệu từ 2026-09-01 đến 2026-11-21 thay vì 2025-01-01.` |
| G: `khoang` `từ năm 2025 đến năm 2026` | `khoang` giữ nguyên | 2025-01-01..2026-11-21 | 2026-09-01..2026-11-21 | như F |
| J: EN `ngay_ten` `2025 and 2026` | `ngay_ten` giữ nguyên | 2025-01-01..2026-11-21 | 2026-09-01..2026-11-21 | như F |
| K1/K2: KO `ngay_ten` `2025년, 2026년` / `2025년과 2026년` | `ngay_ten` giữ nguyên | 2025-01-01..2026-11-21 | 2026-09-01..2026-11-21 | như F |
| K3: `loss time 2025, 2026` | `ngay_ten` giữ nguyên | 2025-01-01..2026-11-21 | 2026-09-01..2026-11-21 | như F |
| H (đối chứng): `ngay_ten` chỉ `năm 2025` | `ngay_ten` giữ nguyên | 2025-01-01..2025-12-31 | **2025-10-01..2025-12-31** | `… từ 2025-10-01 đến 2025-12-31 thay vì 2025-01-01.` |
| I (đối chứng): `ngay_ten` chỉ `năm 2026` | `ngay_ten` giữ nguyên | 2026-01-01..2026-11-21 | 2026-09-01..2026-11-21 | `… từ 2026-09-01 đến 2026-11-21 thay vì 2026-01-01.` |
| A: `khoang` với `nguyen_van` `năm 2025 và 2026` | `khong_ro` (mất khung) | — hỏi lại, không ra số | — | — |
| B: `ky_lich` `don_vi` `nam`, `nam_nguyen_van` `2025 và 2026` | adapter trả `khong_ro` | — hỏi lại | — | — |
| F2: `ngay_ten` `năm 2025, 2026` nhưng câu hỏi viết `và` | `khong_ro` (cụm phẩy không phải chuỗi con của câu `và`) | — hỏi lại | — | — |
| D: `tu_moc_den_nay`, `moc_nguyen_van` `năm 2025` | khung mất `thoi_gian` (adapter không đọc `moc_nguyen_van` thành sub-frame) | — hỏi lại | — | — |

## Bảng KẾT QUẢ

| điểm | kết luận trên gốc | phân loại | phương án / đề xuất |
|---|---|---|---|
| (a) Năm 2026 bị bỏ, khoảng thực chỉ 01/10/2025-31/12/2025? | **KHÔNG tái hiện — ngược lại.** Mọi dạng nhiều năm đọc được (F/G/J/K1/K2/K3) đều giữ ĐUÔI 2026-09-01..2026-11-21; phần bị bỏ là 2025 + 2026-01..08. Khoảng 2025-10-01..2025-12-31 chỉ ra từ khung CHỈ năm 2025 (H) — tức 2026 đã mất TRƯỚC doi_moc (phiếu chỉ ghi 2025, hoặc prod tiền-E814 chỉ đọc năm đầu). | CHƯA XÁC NHẬN TRÊN GỐC — CAN-S2 | S2 chạy lại repro trên prod `c0faee0c` / tier-1 (xem CAN-S2-1). Nếu prod đúng như nghi vấn thì mới là CODE (đọc danh sách năm), GS chia làn lúc đó. |
| (b) Ghi chú viết `từ <tu> đến nay` trong khi khoảng thực kết thúc 31/12/2025 — ghi chú sai sự thật? | **KHÔNG tái hiện.** Note luôn ghi ngày thật, không bao giờ ghi `nay` (E814 đã sửa; xem §(ii)). | SẴN-CÓ (E814) | Không làm gì trên gốc. Nếu prod còn chữ `nay` thì prod chưa có E814 — CAN-S2-1 xác nhận. |
| (c) Hướng cắt (giữ đầu 2025-10..12 hay giữ cuối gần hôm nay)? | Cắt giữ ĐUÔI: `_clamp_time_range` neo `min_from` theo `to` (`decision_engine.py:268-271`), nên với `to` = 2026-11-21 thì giữ 2026-09-01..2026-11-21. Hợp lý cho guardrail “dữ liệu mới nhất”, nhưng với câu so sánh 2 năm thì nó bỏ đúng năm cũ mà câu hỏi cần. | G (G2) | Chờ chủ SP chọn: giữ đuôi như hiện tại / giữ đầu / chia giai đoạn (hỏi lại từng giai đoạn). M2 không tự đổi hướng cắt vì ảnh hưởng mọi entity. |
| (4) Sai số lặng hay chỉ ghi chú sai? | **Không có sai số lặng trên gốc** với các dạng đọc được: note ghi đúng khoảng áp dụng (2026-09-01→2026-11-21) VÀ `yeu_cau` (2025-01-01), nên phần bị cắt nhìn thấy được từ hai con số; các dạng không đọc được thì hỏi lại, không ra số. Không có ghi chú sai (b) nên cũng không có “chỉ ghi chú sai”. | — | Ưu tiên xử lý là CAN-S2-1 (xác minh prod) rồi G2 (hướng cắt). |

## (i) Vì sao dạng nhiều năm giữ đuôi 2026, không phải đầu 2025

1. `doi_moc` đọc danh sách năm liên tiếp thành MỘT span (E814): `_ngay_ten_range` (`Backend/app/planner/kieu_thoi_gian.py:868-875`) — `nam_cuoi` từ `_parse_truong` (`nam 2025 và 2026` -> `{"nam": 2025, "nam_cuoi": 2026}`) cho span 01/01 năm đầu .. 31/12 năm cuối, rồi `_cat_mo` (`:304-307`) cắt đầu mở ở hôm nay vì `loai_so` `san_xuat` cắt kỳ mở: 2025-01-01..2026-11-21. Dạng `khoang` (G) cũng vậy: mỗi đầu qua `_range_cua_khung` rồi cắt ở 2026-11-21.
2. `_cut_open_actual_period` (E854, `decision_engine.py:193-197`) chạy TRƯỚC clamp nên `to` đã là 2026-11-21 khi clamp neo.
3. `_clamp_time_range` (`decision_engine.py:246-280`): `loss_time` lấy `months = 3` (`:266-267`, `default_oee` khi không có `RANGE_LIMIT_MONTHS_JSON`), `min_from` = ngày 1 của tháng lùi 2 tháng từ `to` (`:268-271`) = 2026-09-01; `from` 2025-01-01 < `min_from` nên `from` := 2026-09-01, `range_clamped = {requested_from: 2025-01-01, applied_from: 2026-09-01, months: 3, applied_to: 2026-11-21}` (`:279`). Cắt neo theo `to` nên luôn giữ đuôi.
4. Không có bước nào trong chuỗi này giữ đầu kỳ: muốn giữ đầu (2025-01-01..2025-03-31) hay chia giai đoạn thì phải đổi luật cắt — đó là quyết định G2, không phải sửa lỗi.
5. `_listed_periods` (`ticket_adapter.py:711`) chỉ quét đơn vị quý/tháng, KHÔNG quét năm: danh sách năm không qua đường gộp E856 mà qua `_parse_truong`/`nam_cuoi` (E814) ở tầng doi_moc.

## (ii) Vì sao `%(den)s` không bao giờ thành `nay` trên gốc

- Mẫu `cat_pham_vi` (`Backend/app/ai/khung_tra_loi.py:932-938`): `… lấy dữ liệu từ %(tu)s đến %(den)s thay vì %(yeu_cau)s…` — không có chữ `nay`/`hiện tại` nào trong mẫu; `%(den)s` là giá trị điền vào.
- Chỗ gọi duy nhất (`Backend/app/app.py:7011`): `ktl.cau("cat_pham_vi", locale, thang=rc["months"], tu=rc["applied_from"], den=rc["applied_to"], yeu_cau=rc["requested_from"])` — `den` = `applied_to` thật.
- `range_clamped` (`decision_engine.py:275-279`, E814): `applied_to` = `filters["to"]` thật sau bước cắt kỳ mở (E854), “so the note can name it instead of the hard-coded 'until now'”. Grep toàn `Backend/app` không còn chỗ nào ghi `đến nay`/`until now` vào note này (chỉ còn comment ở `decision_engine.py:276` kể lại hành vi cũ).
- Bằng chứng ghim: `Backend/tests/test_e814_nhieu_nam_den_that.py` **DAT 0/31** (chạy trên gốc), trong đó có ca `note vi khong 'den nay'`, ca `to = hom nay: note van dung ngay, khong 'nay'`; `test_e854_cut_before_clamp.py` **DAT 0/17**.
- Đối chứng H cho thấy ngay cả khi khoảng thực kết thúc 2025-12-31 thì note vẫn ghi đúng `đến 2025-12-31`, không ghi `nay`. Vậy (b) như đề nêu chỉ có thể là hành vi của prod trước E814 — cần CAN-S2-1 xác nhận, không có CODE nào để sửa trên gốc cho (b).
- Reconcile không giấu thêm: `reconcile.py:36` `_PERIOD_COVER = ("cat_pham_vi", "mac_dinh_ky")` — note cắt đã nói thì không nói lại dòng lệch kỳ nữa; note này là dòng duy nhất nói về kỳ.

## (iii) Dạng phiếu nào ra đúng khoảng 2025-10-01..2025-12-31 của đề — và dạng nào hỏi lại

- Chỉ khung CHỈ năm 2025 mới ra khoảng đó (H): `doi_moc` 2025-01-01..2025-12-31 (năm đã đóng, `_cat_mo` không cắt) rồi clamp neo theo `to` = 2025-12-31 -> `min_from` 2025-10-01. Cùng một luật cắt, đổi `to` là đổi đầu giữ. Một phiếu `ky_lich` `don_vi` `nam` `vi_tri` `truoc` (năm trước = 2025, xem `test_nam_tuong_doi_doi_moc.py:145`) cũng ra khoảng này.
- Nghĩa là: nếu trên prod câu hai năm thật sự ra 2025-10-01..2025-12-31 thì 2026 đã mất TRƯỚC `doi_moc` — phiếu LLM chỉ ghi 2025, hoặc bản prod đọc danh sách năm chỉ lấy năm đầu (tiền-E814: `_parse_truong` chưa có `nam_cuoi`). Trên gốc này, `_parse_truong("nam 2024, 2025") == {"nam": 2024, "nam_cuoi": 2025}` (ghim ở `test_e814:76`) nên không còn đường mất năm cuối đó.
- Các dạng hỏi lại (A/B/F2/D) không ra số nên không thể là nguồn của khoảng 2025-10..12: A (`khoang` mà `nguyen_van` chỉ liệt kê `và`, không có `từ…đến`) bị `_check_time_frame` trả `khong_ro`; B (`ky_lich` liệt kê năm) bị adapter trả `khong_ro` (`_period_list_frame` chỉ nhận quý/tháng, `ky_lich` chỉ hỏi lại — `ticket_adapter.py:768-769, 789-790`); F2 (cụm phẩy không phải chuỗi con của câu viết `và`) bị `_check_time_frame` trả `khong_ro`; D (`tu_moc_den_nay` với `moc_nguyen_van` lẻ) bị adapter bỏ `moc`, khung mất `thoi_gian`. Đây là hỏi-lại-đúng, không phải sai lặng.

## (iv) So sánh với prod c0faee0c — KHÔNG làm được tại chỗ

`git cat-file -t c0faee0c` -> `fatal: Not a valid object name` — clone này chỉ có 1 commit (`5c1065b`, gốc `7c6b62bc57da`) nên không có thư mục tạm prod để so. Tiền lệ E809 cũng vậy (cây cũ vắng trong clone 1 commit). Kết luận (a)/(b) trên prod vì thế để CAN-S2-1, không đoán.

## Bảng chứng (file:dòng + lệnh)

| kiểm | trước (gốc) | sau (khoanh này) |
|---|---|---|
| Probe `/tmp/repro_e880a.py` F/G/J (nhiều năm VI/EN/khoang) | — | `doi_moc` 2025-01-01..2026-11-21, clamp 2026-09-01..2026-11-21, note ghi đúng ngày |
| Probe K1/K2/K3 (KO + `loss time 2025, 2026`) | — | cùng kết quả F |
| Probe H (chỉ 2025) / I (chỉ 2026) | — | H: clamp 2025-10-01..2025-12-31 (đúng khoảng đề nêu); I: 2026-09-01..2026-11-21 |
| Probe A/B/F2/D (dạng liệt kê/khoang-`và`/ky_lich-list/mốc lẻ) | — | `khong_ro` / mất khung -> hỏi lại, không ra số |
| `test_e814_nhieu_nam_den_that.py` | DAT 0/31 | giữ nguyên DAT 0/31 (không sửa code) |
| `test_e854_cut_before_clamp.py` | DAT 0/17 | giữ nguyên DAT 0/17 (không sửa code) |
| Đột biến (suy luận từ đối chứng, không sửa code): `to` = 2025-12-31 thay vì 2026-11-21 | — | clamp đổi đầu giữ thành 2025-10-01 — chứng tỏ hướng cắt do `to` quyết, không do năm nào “được ưu tiên” |

Lệnh repro: `cd Backend && python3 /tmp/repro_e880a.py` (+ `/tmp/dbg2_e880a.py`, `/tmp/dbg3_e880a.py` cho đối chứng/KO; các script ở `/tmp`, không commit). Test lẻ: `cd Backend && python3 tests/test_e814_nhieu_nam_den_that.py` và `python3 tests/test_e854_cut_before_clamp.py`. Tiền: 0$.

## CAN-S2

1. **CAN-S2-1 (xác minh prod, ưu tiên):** S2 chạy lại đúng repro trên prod `c0faee0c` / tier-1 với câu `thời gian dừng máy năm 2025 và 2026` ngày 21/11/2026: (a) khoảng thực có đúng 2025-10-01..2025-12-31 và 2026 có bị bỏ không; (b) note có ghi `đến nay` không. Clone M2 không có `c0faee0c` nên không tự so được. Nếu prod tái hiện (a) thì đó là hành vi tiền-E814 (đọc danh sách năm chỉ lấy năm đầu) — lúc đó GS mới chia làn CODE (file sở hữu cần ghi: `hieu_cau.py` = M1 E873; `bai56` test = M4; riêng đường note `khung_tra_loi.py` / `decision_engine.py` và chỗ gọi `app.py:7011` — `app.py` là file M2 chống ghi, phiếu sửa cần S2 điều phối).
2. **CAN-S2-2 (G2 — quyết định hướng cắt):** chủ SP chọn cho câu nhiều năm vượt 3 tháng: (i) giữ đuôi như hiện tại (2026-09-01..2026-11-21), (ii) giữ đầu (2025-01-01..2025-03-31), hay (iii) chia giai đoạn / hỏi lại từng giai đoạn. M2 không tự đổi `_clamp_time_range` (`decision_engine.py:246-280`) vì đổi hướng neo ảnh hưởng mọi entity, không riêng `loss_time`.
3. **Không có CODE nào giao ngay trên gốc:** (b) đã có sẵn từ E814; (a) không tái hiện; (c) là G2. Nếu GS sau CAN-S2-1 muốn ghim thêm ca nhiều-năm 2025+2026 ở tầng ticket (F/G/J/K) thì đó là test mới, không phải sửa code — ghi vào phiếu sau, không làm trong vòng khoanh này.
