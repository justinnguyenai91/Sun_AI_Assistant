# ĐỀ SỬA V2 — KHOAN-SHIFT-1NGUON: một điểm quyết nguồn khung ca

Vòng 1 (gói này) chỉ khoanh vùng + test đo, KHÔNG sửa code sản phẩm. Đề này là đầu vào cho vòng V2 (sửa), giao sau khi M1 gộp KHOAN-B98-T1C-GIO (file `dem_serial_service.py` đang do M1 sở hữu — E177 cấm chồng file).

## 1. Lỗi và nguyên nhân (câu hỏi (a) của đề)

Phiên prod dbb3690b (E288 19:41 16/11, TMS): lượt 1 cửa sổ `dau_ca` trả nguồn `lich` ("theo lịch ca MES — SHIFT 1"), lượt 3 cửa sổ `current_shift` trả nguồn `factory_config` ("ca 1 — SHIFT 1, không có lịch ca, giờ bắt đầu ngày từ cấu hình nhà máy"). Cùng phiên, cùng 06:00, cùng tổng 3544 — một trong hai câu nói sai nguồn.

Lần đường (cả hai lượt đều qua `production_intraday._run_impl`, app.py gọi khi plan có `args.time_window`):

- Lượt 1, `start = "dau_ca"` (không `het_ca`): KHÔNG vào khối lịch riêng của production_intraday; rơi xuống `production_intraday.py:421` gọi `dem_serial_service.giai_khung` → `:582` `svc.lich_hom_nay(...)` → `oee_service.py:582` → `lich_ca.doan_tu_api` → `dem_serial_service.py:600` `moc_tu_sang` đọc khoá `dau_ca_ngay_lich` → nguồn `lich`, 06:00.
- Lượt 3, `start = "current_shift"`: vào khối `production_intraday.py:282-321`: `_shift_rows_day` (`:174`) tự gọi `_fetch_all("/work-calendar/search")` rồi tự chuyển bản ghi bằng `_calendar_rows` (`:126`), đưa vào `shift_frame.current_shift_frame` (`:304/:308`).

Điểm lệch đầu tiên: **dạng bản ghi của cùng một trả lời `/work-calendar/search`**. Bản ghi thật là bản ghi TỔNG HỢP gói các đoạn trong khoá `workCalendarSummaryItem` — bằng chứng trong code: `oee_service._load` (`oee_service.py:655`) đọc đúng khoá đó cho cùng endpoint, và `lich_ca._cac_doan_tho` (`lich_ca.py:171-187`) gỡ gói trước khi dựng `doan`/`dau_ca_ngay_lich` (ghi chú snapshot TMS 09/2026 ở đầu file `lich_ca.py`). Nhưng `_calendar_rows` (`production_intraday.py:126`) đọc thẳng `item.process` / `item.shift` / `item.startDateTime` trên bản ghi tổng hợp: `process` rỗng → `finalYn != "Y"` → **bỏ mọi dòng**. Kết quả: `_rows = []` (không lỗi), `current_shift_frame` không thấy lịch → rơi K1: `factory_day_start` đọc được cấu hình 06:00 → nguồn `factory_config`, khung [06:00, 06:00 hôm sau). Vì giờ cấu hình trùng giờ ca 1 (06:00) và cửa sổ K1 phủ cả ngày, **giờ bắt đầu và tổng trùng lượt 1** — chỉ câu nguồn là sai.

Loại trừ các giả thuyết khác của đề:

- Không phải tham số line/process/máy mang từ lượt 2 sang: cả hai đường đọc lịch đều chỉ theo nhà máy (`lich_hom_nay(factory, ngay)`; `_shift_rows_day(svc, routing, day)`), không lọc theo line/process/máy ở tầng đọc.
- Không phải cache: `_fetch_all` cache theo (factory, path, params, token) dùng chung cho cả hai lượt; đường `dau_ca` đọc cùng dữ liệu đó (qua `lich_hom_nay`) vẫn thấy lịch.
- Không phải "lịch đọc theo line vs theo nhà máy": `_calendar_rows` có giữ dòng cấp nhà máy (line rỗng, E201) — vấn đề nằm ở tầng gỡ gói, trước mọi logic line/nhà máy.

Test đo `Backend/tests/test_shift_single_source.py` tái hiện đúng hai câu prod trên gốc (MES giả, bản ghi gói, cấu hình 06:00): lượt `dau_ca` = "theo lịch ca MES — SHIFT 1", lượt `current_shift` = "không có lịch ca, giờ bắt đầu ngày từ cấu hình nhà máy", cùng 06:00, cùng tổng. Dòng chẩn đoán trong test: `doan_tu_api(bản ghi gói)` cho 2 mục `dau_ca_ngay_lich`, `_calendar_rows(bản ghi gói)` cho 0 dòng. Ca âm (thật sự không có lịch): cả hai lượt cùng nói `factory_config` — đạt trên gốc. Ca đối chứng (bản ghi PHẲNG như các test cũ): cả hai lượt cùng nói `lich` — đây là lý do test_32s xanh mà prod lệch.

## 2. Bảng (b): mọi nơi tự tính khung đầu ca KHÔNG qua `current_shift_frame`

| # | Nơi | Nguồn trả ra / vai trò |
|---|-----|------------------------|
| 1 | `dem_serial_service.py:229` `moc_tu_sang` | Tự quét `dau_ca_ngay_lich`/`doan` lấy giờ sớm nhất trong ngày lịch; nguồn `lich` / `mac_dinh` / `loi_lich`. Người gọi: `dem_serial_service.py:600` (nhánh `dau_ca` của `giai_khung`), `kieu_thoi_gian.py:939` (`giai_khung` dùng chung, nhánh `dau_ca`), `kieu_thoi_gian.py:1081` (`doi_moc` nhánh `dau_ca-het_ca`). |
| 2 | `dem_serial_service.py:609-623` + `:654-662` (trong `giai_khung`) | Điểm quyết nguồn THỨ HAI: lịch rỗng + nguồn `mac_dinh` → tự nâng lên K1 `factory_config` bằng `factory_day_start`/`_k1_frame`, rồi vá ngược vào kết quả của `kieu_thoi_gian.giai_khung`. |
| 3 | `production_intraday.py:421-424` (nhánh còn lại của `_run_impl`) | Đường `dau_ca` của sản lượng: qua #1+#2; câu nguồn chọn ở `production_intraday.py:462-471` theo `khung_sang["nguon"]` đó. |
| 4 | `production_intraday.py:126` `_calendar_rows` + `:174` `_shift_rows_day` | CÓ qua `current_shift_frame` (`:304`) nhưng là bộ đọc lịch RIÊNG thứ hai: hợp đồng bản ghi khác (phẳng, không gỡ gói `workCalendarSummaryItem`, không luật bỏ line ≥2 process cuối, bỏ đoạn suy biến `end == start`). Đây là đầu vào gây lỗi của gói này. Kèm `:318` tự dựng `_k1_frame` cho `line_default`. |
| 5 | `kieu_thoi_gian.py:1019` `_het_ca_gio` + `:1081-1093` (`doi_moc`) | Khung `dau_ca-het_ca` ở tầng planner: `moc_tu_sang` + tự quét `doan` tìm giờ hết ca; nguồn lấy theo `moc_tu_sang`. |
| 6 | `dem_serial_service.py:448` `current_shift_start` | CÓ qua `current_shift_frame` (`:474`) nhưng tự chuyển đầu vào bằng `_shift_rows_by_line` (`:281`, từ đầu ra `doan_tu_api`) và tự quyết K1 theo từng line khi line không có khung (`:478` `_k1_frame`). Hằng nguồn riêng trùng lặp: `dem_serial_service.py:353-354` so với `shift_frame.py:292-293`. |
| 7 | `app.py:1183-1194` `resolve_shift_for_question` | Ca có tên/số cụ thể: dùng `shift_frame.resolve_shift_frame` (`shift_frame.py:191`) trên dòng kho `fact_work_calendar` (qua dw_reader), KHÔNG phải `current_shift_frame`; trạng thái khung quyết đi tiếp hay hỏi lại. Bộ chọn ở `app.py:882`, ngày làm việc ở `app.py:932` (chỉ chọn ngày, không dựng khung). |
| 8 | `dw/truy_vet_serial.py:137` | Gán ca cho từng lượt quét bằng `shift_frame.shift_at` — gán ca, không sinh câu nguồn. |
| 9 | `ai/lich_ca.py:380` `phut_lam` (người gọi `app.py:2759`, `:2824`) | Tính phút làm theo line từ `doan` cho dự báo cuối ca — không dựng khung đầu ca, không sinh câu nguồn; liệt kê cho đủ vòng kiểm. |

## 3. Đề sửa V2

### 3.1 Một điểm quyết nguồn duy nhất

Giữ `app/planner/shift_frame.py:441` `current_shift_frame` là hàm quyết khung + nguồn DUY NHẤT cho mọi câu hỏi "từ đầu ca / ca đang chạy tới giờ" (đúng quyết GS E201 (2) đã ghi ở đầu `shift_frame.py:283-294`). Mọi đường gọi phải đưa về cùng MỘT đầu vào dòng lịch (warehouse-style rows) và đọc nguồn từ kết quả của hàm này — không đường nào tự quyết nguồn riêng:

1. **Hợp nhất bộ đọc lịch (sửa gốc của lỗi này).** Bỏ hợp đồng bản ghi riêng của `production_intraday._calendar_rows`: tầng đọc `/work-calendar/search` chỉ còn MỘT chỗ gỡ gói `workCalendarSummaryItem` (dùng lại `lich_ca._cac_doan_tho`, hoặc chuyển hẳn đường `current_shift`/`het_ca` của production_intraday sang nạp qua `svc.lich_hom_nay` → `doan_tu_api` → `dem_serial_service._shift_rows_by_line` như đường serial đang làm). Sau bước này, cùng một trả lời MES không thể cho hai tập dòng khác nhau nữa.
2. **Đường `dau_ca` cũng qua `current_shift_frame`.** `dem_serial_service.giai_khung` nhánh `dau_ca` và `kieu_thoi_gian.giai_khung`/`doi_moc` nhánh `dau_ca`: thay `moc_tu_sang` + khối nâng K1 (`dem_serial_service.py:609-623`) + vá ngược (`:654-662`) bằng `current_shift_frame(..., mode="first")` (chế độ đã có ở `shift_frame.py:379-393`) trên cùng tập dòng lịch của bước 1, cộng `day_start` từ `factory_day_start` — ngữ nghĩa K1 (lịch rỗng + giờ cấu hình) đã nằm sẵn trong `shift_frame._k1_result` (`shift_frame.py:315`). `moc_tu_sang` chỉ còn là chi tiết nội bộ của `lich_ca`/`phut_lam` hoặc bỏ hẳn sau khi `doi_moc` chuyển xong.
3. **Một bộ hằng nguồn.** Xoá hằng trùng ở `dem_serial_service.py:353-354`, import `SOURCE_*` từ `shift_frame.py:291-294` ở mọi nơi cần so nguồn.

Không đọc lại câu thô (E312), không regex trên câu, không đổi prompt ở vòng sửa này.

### 3.2 Các đường gọi sau khi sửa

- `production_intraday._run_impl`: cả `dau_ca`, `current_shift`, `het_ca` cùng nạp lịch một lần (hôm nay + hôm qua) qua bộ đọc hợp nhất, cùng gọi `current_shift_frame` (mode `first`/`current`/`het`); câu nguồn ở `:462-471` chỉ dịch `frame["source"]`.
- `dem_serial_service.giai_khung` + `chay`: giữ nguyên chữ ký; nội bộ dùng cùng khung/nguồn như trên (đường serial và đường sản lượng không còn hai bộ đọc).
- `kieu_thoi_gian.giai_khung`/`doi_moc`: nhận khung đã quyết (hoặc gọi cùng hàm với `lich` đã nạp), không tự dựng nguồn.
- Giữ nguyên ngoài phạm vi: `resolve_shift_for_question` (ca có tên/số, `resolve_shift_frame` trên kho), `truy_vet_serial.shift_at`, `lich_ca.phut_lam`.

### 3.3 File sở hữu đề xuất cho V2

- `Backend/app/adapters/production_intraday.py` — bộ đọc hợp nhất + bỏ `_calendar_rows` riêng. Đề xuất: làn đang giữ production_intraday (M3 nhận nếu S2 giao).
- `Backend/app/adapters/dem_serial_service.py` — **M1 đang sở hữu** (KHOAN-B98-T1C-GIO): V2 chỉ bắt đầu sau khi M1 gộp; phần `giai_khung`/`moc_tu_sang` do chủ file đó thực hiện hoặc S2 chuyển giao tường minh.
- `Backend/app/planner/kieu_thoi_gian.py` — chuyển nhánh `dau_ca` của `giai_khung`/`doi_moc` (cùng chủ sở hữu với dem_serial_service trong V2 để tránh nửa vời).
- `Backend/app/planner/shift_frame.py` — chỉ thêm nếu cần một hàm dựng rows dùng chung; không đổi luật chọn ca.
- Test: `Backend/tests/test_shift_single_source.py` (gói này) phải xanh nguyên vẹn sau sửa; các fake trong test_32s/test_m1_39 nên được bổ sung dạng bản ghi gói ở V2.

### 3.4 Rủi ro và bộ phải đo lại ở V2

- `test_m1_39_current_shift` — ghim khung `current_shift` của đường serial (M1): đổi bộ đọc/`giai_khung` dễ làm lệch `per_line` và cờ `chua_vao_ca`.
- `test_koen_serial_window` (121 ca, đạt trên gốc gói này) — câu nguồn serial vi/en/ko; hằng nguồn hợp nhất không được đổi giá trị chuỗi.
- `test_cho_bo_sung_han` (33 ca, đạt trên gốc) — đường `het_ca` dùng chung khối lịch với `current_shift` ở production_intraday `:282-348`.
- b98 T1c (`test_b98_tester`/`test_b98_synthesis`) — cửa sổ serial tường minh + mang khung qua lượt (lịch sử KHOAN-DONGHO-THAT: `reconcile_with_text` mang `gio_tu/gio_den`); V2 không được đụng đường đó nhưng phải đo lại vì dùng chung `dem_serial_service`.
- `test_32s_current_shift` (43 ca, đạt trên gốc) — fake của bộ này dùng bản ghi PHẲNG: sau hợp nhất bộ đọc, fake phải phục vụ dạng gói (hoặc cả hai dạng) nếu không bộ này đỏ giả.
- Ngữ nghĩa phải giữ: K1 khi lịch rỗng (giờ cấu hình → `factory_config`, không đọc được cấu hình → `mac_dinh`), `loi_lich` khi lượt đọc lịch lỗi (không được biến thành lịch rỗng), ca qua đêm 02:00, và khung theo từng line (line không lịch → khung nhà máy → K1).
