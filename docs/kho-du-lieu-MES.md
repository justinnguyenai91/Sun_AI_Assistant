# Kho dữ liệu MES cho Sun — đề xuất G9 (duyệt từ backup 18/09/2026)

**Nguồn duyệt:** `backup_2026-09-18_2210.sql` (TMS, 5,6 GB, DB `dthaus_param`) và `Djvn/backup_2026-09-18_2230.sql` (DJVN, 2,2 GB), pg_dump custom, Postgres 14. Đã nạp thử vào Postgres local: DJVN đầy đủ (13 GB, 733 bảng, 37,4 triệu dòng), TMS 59 bảng lõi (8 GB).

## 1. Điều phải biết trước khi thiết kế

| Phát hiện | Hệ quả cho kho |
|---|---|
| **Mỗi bản backup chứa nhiều nhà máy.** TMS có `FAC01` (sống) + vài dòng `DJVN1`, `FAC02`, `TEST`. DJVN có `DJVN1` (sống) + **bản chép cũ của `FAC01`** (dừng máy 29.699 dòng so với 31.995 ở TMS) + `FAC02` (DJVN cũ) | Quy tắc cứng: từ bản TMS chỉ lấy `i_factory_code = 'FAC01'`, từ bản DJVN chỉ lấy `'DJVN1'`. Mọi bảng lõi có cột này **trừ `t_user_action_log`** (phát hiện khi nạp thật 19/09) — bảng đó là nhật ký của chính hệ thống trong bản backup, giữ nguyên không lọc — **và `t_common_code`** (bảng mã dùng chung, thêm 21/09, DDL cả hai bản không có cột này) |
| **Lỗi ghi ở hai cấp** *(chủ sản phẩm giải thích 19/09)*: `t_process_defect` = lỗi ở **thành phẩm** (con A của PO: symptom × workstation × ca), `t_part_defect` (+`_by_bom`) = lỗi ở **linh kiện** trong BOM của A, nhiều cấp (line × vật tư × PO, có số lượng, scrap, 4M). Cả hai nhà máy cùng cách ghi. Số liệu 18/09: TMS 306k thành phẩm / DJVN **0**; linh kiện TMS 11,5k / DJVN 10,2k (+74,6k theo BOM) | `mes_core.fact_defect` gộp hai bảng, thêm cột `level` = `product` / `part`; câu "tỷ lệ lỗi" mặc định lấy `product`, câu "linh kiện nào hay lỗi" lấy `part`. **DJVN không có dòng lỗi thành phẩm nào** — cần xác nhận (mục 7) |
| **Sản lượng có 3 tầng.** `t_production_scan` (từng lần quét serial/thùng: TMS 10,2 triệu, DJVN 1,2 triệu) → `t_production_summary` (đã gom) → `t_production_result_summary` (theo ngày × line × model × ca, tên đã sẵn — nhưng TMS chỉ có 01–04/2026, DJVN trống) | `mes_core.production_daily` tính từ `t_production_scan` + `t_md_production_order`, **không** dựa vào `result_summary` vì không đủ |
| **Gần nửa bảng là `*_history`** (bản ghi mỗi lần sửa; DJVN: 324 bảng, 20,6 triệu dòng = 55%) | G9 không nạp `_history` vào `mes_core`; giữ trong `mes_raw` để tra "ai sửa gì" khi cần |
| `t_equipment_raw_data_YYYY_MM` (cảm biến, phân vùng tháng từ 2023-04; DJVN ~6 triệu dòng/năm) | Nạp riêng, chỉ khi có câu hỏi cần; không vào `facts_daily` giai đoạn đầu |
| `t_user_action_log`: TMS 11,6 triệu dòng từ 12/2024, DJVN 2,4 triệu từ 03/2026; 80–107 người/tháng; có `i_user_id`, `i_start_time_request`, `i_time_request`, `i_page_id`, `i_url`, `i_param` | Đủ cho nhịp bình thường (G12). **Không cần CSV nữa.** Cột `i_param` có thể chứa dữ liệu nhập — không đưa vào câu trả lời |
| **Cột nhạy cảm:** `user_table.password`, `access_token`, `mobile_number`, `phone_number`, `address`, `birthday`, `tax_code`; `t_partner_code.i_account_number`, `i_account_name`; `t_hr_employee` | Bỏ hẳn khi tạo `mes_core`; reviewer kiểm bằng test "cột cấm không tồn tại" |
| `pm_result` có ngày tới 2028 (kế hoạch), `gi/gr` từ 2016 (di trú) | Coi ngày > hôm nay là kế hoạch, không phải thực tế |

### Hai loại dừng, không cộng chung (chủ sản phẩm 20/09/2026)

- **Production loss** (`t_production_loss`): **cả line dừng hẳn**. Nguyên nhân rộng, không chỉ máy móc; áp dụng được cho cả line thuần thao tác tay, không có máy.
- **Machine loss** (`t_machine_loss`): **một máy dừng** — máy nào, vì sao. **Máy dừng không có nghĩa là line dừng.**

Hai bảng loại trừ nhau (0 dòng có cả hai). Vì vậy `fact_loss_time` có cột `scope` = `production` | `machine`, và mọi câu trả lời phải nói rõ đang hỏi loại nào; "tổng thời gian dừng" gộp hai loại là sai nghĩa.

### Kiểm tra chất lượng và tồn kho (chủ sản phẩm 20/09/2026)

- **`t_inspection_gr_result` là kiểm hàng TRƯỚC KHI NHẬP KHO** — nguyên vật liệu, bán thành phẩm và thành phẩm. Không liên quan gì tới bảo trì hay linh kiện thay thế.
- Trong danh mục vật tư có cột **QC Y/N** (`i_qc_status`): `Y` thì phải đạt QC mới được nhập kho; `N` thì không bắt buộc, nhưng người dùng vẫn có thể nhập kết quả kiểm.
- **Tồn kho có 4 loại**, ba loại liên quan sản xuất: **trong kho**, **trên line**, **gia công (nhà cung cấp)**; loại thứ tư là **vật tư bảo trì**, không liên quan sản xuất → phải tách, không cộng chung. Tồn cuối kỳ của cả bốn nằm ở các bảng `*_closing_qty` / `*_report_closing` (số dòng DJVN): kho `t_stock_closing_report_closing_qty` 380.221 · line `t_line_stock_report_closing` 30.987 · gia công `t_supplier_stock_report_closing` 2.720 · bảo trì `t_maintenance_stock_closing_report_closing_qty` 496. Bảng kho chi tiết tới từng nhãn nên kho của Sun **tổng hợp lên mức tháng × vật tư** (chủ sản phẩm đồng ý 20/09); muốn truy vết lô thì đọc bảng thô. `t_stock_closing_report` và `t_maintenance_stock_closing_report` đều **rỗng**, không dùng.
  - *(B03e1)* Bốn loại tồn cuối kỳ nằm chung bảng `fact_stock_month`, tách bằng cột `scope`; mọi tổng luôn theo scope × đơn vị. Luật chốt 21/09 (chi tiết mục 3): DJVN chỉ lấy tồn từ **2026-06** (mốc go-live); đơn vị chỉ gom cách viết, không gộp đơn vị khác nhau; tồn line đơn vị rỗng lấy đơn vị danh mục vật tư, không có thì đơn vị duy nhất của vật tư trên line (B03y); nhãn kho trùng trong tháng chỉ giữ một dòng; tồn gia công trùng khoá chỉ giữ dòng ghi sau cùng.
- Có bảng **BOM thiết bị** (`t_md_equipment_bom`) nhưng người dùng chưa khai báo, nên chưa dùng được.
- Lịch làm việc DJVN khai chưa đầy đủ và chưa đúng thực tế; khi tính có thể tham khảo giờ nghỉ trong lịch, và `over_time` nhiều khả năng là tăng ca.
  - *(B03f1, đo trên bản 20/09)* `work_time`/`rest_time`/`over_time` là **giây**; `work_time` đã trừ giờ nghỉ. DJVN có 1.149 đoạn `work_time` âm và 113 đoạn > 86.400 giây → giữ trong `fact_work_calendar` với `is_valid = false` (cùng luật với dừng máy; đúng 86.400 vẫn hợp lệ). `over_time` hiện bằng 0 ở cả hai nhà máy.

**Ba quy tắc cho dừng máy (chủ sản phẩm 20/09/2026):**
- `productivity = 'Y'` → khoảng dừng **được tính vào OEE**; `'N'` → bỏ qua. (Dữ liệu hiện chỉ có `'Y'`.)
- Dòng **âm** hoặc **dài hơn 24 giờ** (TMS: 31 + 113 dòng, dài nhất ~300 ngày) là **dữ liệu sai do lỗi hệ thống → loại khỏi báo cáo**. Kho vẫn giữ dòng và đánh dấu `is_valid = false` kèm lý do, để khi MES sửa dữ liệu thì dùng lại được.
- Mã ca lạ không có trong danh mục (`D001007`, `D001008` — 3 dòng TMS) là **người dùng định nghĩa sai → gom vào ca 1**, như trường hợp ca NULL.
  - *(B03r)* Khi tra mã ca trong `t_md_shift_info` (`fact_production_scan`, `fact_loss_time`) chỉ tính dòng **`i_state <> 'DELETED'`** (giữ `HIDDEN`): mã ca chỉ còn ở dòng đã xoá coi như mã lạ → gom về ca 1, `shift_defaulted = true`. "Ca 1" (ca mặc định) chỉ lấy từ dòng `RUNNING`. Đo 22/09: mọi mã ca TMS/DJVN đều có dòng `RUNNING` → không đổi số nào.

### Quy tắc `i_state` (chủ sản phẩm chốt 20/09/2026)

Mọi bảng MES đều có `i_state` = `RUNNING` · `HIDDEN` · `DELETED`.

- **Bảng sự kiện** (lệnh sản xuất, quét sản lượng, lỗi, dừng máy, kho, kiểm tra, bảo trì): lấy **`i_state <> 'DELETED'`** — tức **giữ cả `HIDDEN`**. `HIDDEN` chỉ là ẩn khỏi danh sách chọn để người dùng không tạo dữ liệu mới trên đó (ví dụ line hết nhu cầu sản xuất), nhưng dữ liệu quá khứ vẫn là số thật và **phải tính trong báo cáo**.
- **Bảng danh mục**: giữ **cả ba trạng thái**, vì dữ liệu cũ còn trỏ tới mã đã ẩn/xoá; bỏ đi thì tra ngược mất tên.
- Số bị ảnh hưởng khi làm sai (đo 20/09): lấy cả `DELETED` thì kế hoạch dư 11.286 (TMS) và 400 (DJVN); bỏ `HIDDEN` thì mất 2 lệnh sản xuất TMS và 7 lượt quét.

## 2. Bảng lõi — 73 bảng nạp vào `mes_raw` mỗi đêm (`CORE_TABLES`: 24 danh mục + 33 sự kiện + 16 bảng duyệt 21/09)

Số dòng 18/09/2026 (TMS / DJVN), chỉ đếm nhà máy sống.

**Danh mục (`t_md_*`, nhỏ, đổi ít)** — 24 bảng, tổng < 30 MB:
`t_md_factory` (1/1) · `t_md_plant` (6/6) · `t_md_team` (8/8) · `t_md_group` (8/8) · `t_md_part` (18/18) · `t_md_line` (47/47) · `t_md_process` (263/305) · `t_md_work_station` (255/305) · `t_md_equipment_group` (59/63) · `t_md_equipment_code` (285/280) · `t_md_equipment_id` (223/273) · `t_md_material_group` (40/43) · `t_md_material_master` (5.129/7.319) · `t_md_bom` (697/8.589) · `t_md_flatting_bom` (994/11.498) · `t_partner_code` (184/384; `t_md_supplier` trống) · `t_md_shift_info` (27/12) · `t_md_tact_time` (284/1.132) · `t_md_defect_symptom_detail` (378/892) · `t_md_defect_cause_detail` (56/57) · `t_md_loss_master` + `t_loss_cause` (51+40 / 13+6) · `t_md_uom` (54/75 — số backup 20/09, thêm ở B03y)

**Sự kiện** — 33 bảng (bảng dưới gom theo nhóm):

| Bảng | TMS | DJVN | Từ | Dùng cho |
|---|---:|---:|---|---|
| `t_md_production_order` + `t_production_order_detail` | 3.302 + 3.394 | 7.397 + 15.926 | 10/2022 | PO, kế hoạch/thực tế, line, model, ca |
| `t_production_scan` | 10,17 triệu | 1,19 triệu | 10/2022 | Sản lượng thật theo giờ/ca/workstation (nguồn của `production_daily`) |
| `t_production_report_closing` | 2.772 | 4.753 | | Số chốt sổ theo tháng — để kiểm khớp |
| `t_process_defect` (+`t_serial_process_defect`) | 305.914 | 0 | 03/2023 | Lỗi TMS |
| `t_part_defect` (+`_by_bom`) | ? | 21.743 (+74.569) | 02/2026 | Lỗi DJVN |
| `t_loss_time` + `t_machine_loss` + `t_production_loss` | 31.995 | 51 | 10/2022 | Dừng máy theo nguyên nhân, máy, PO. **DJVN gần như không ghi dừng máy** |
| `t_machine_operation_status`, `t_machine_transaction` | 86, 0 | 199, 0 | | Trạng thái máy — dữ liệu rất mỏng, chờ API G5 |
| `t_good_receipt_result`, `t_good_issue_result`, `t_stock_movement` | 169k, 178k, 169k | 145k, 152k, 171k | 2016/2022 | Nhập, xuất, tồn theo nhãn |
| `t_stock_closing_report`, `t_line_stock_report`, `t_material_balance_stock` | 0, 2.978, 7.327 | 0, 8.959, 135k | | Tồn chốt tháng theo vật tư/line |
| `t_inbound_delivery`, `t_md_purchase_order(_detail)` | 138, 1.094/2.583 | 41, 2.183/4.972 | | Hàng đang về, PO mua |
| `t_inspection_gr_result`, `t_iqc_defect_report`, `t_pqc_defect`, `t_market_defect` | 4.279, 32, 8, 14 | 7.983, 12, 0, 50 | | Kiểm tra, khiếu nại |
| `t_pm_schedule`, `t_pm_result`, `t_md_maintenance_request` | 434, 551, 11 | 419, 652, 7 | 10/2022 | Bảo trì |
| `t_md_work_calendar`, `t_md_work_calendar_summary` | 29k, 77k | 7,8k, 24k | | Lịch làm việc → mẫu số OEE |
| `t_user_action_log` | 11,56 triệu | 2,36 triệu | 12/2024 / 03/2026 | Nhịp bình thường, tên gọi quen |

**Thêm 16 bảng** *(chủ sản phẩm duyệt 21/09, nạp lại bằng `load_raw --force` — B03t; `CORE_TABLES` = 72 tên, 73 từ B03y thêm `t_md_uom`)*. Số dòng giữ lại sau lọc nhà máy, backup 20/09 (TMS / DJVN):

| Việc | Bảng | TMS | DJVN |
|---|---|---:|---:|
| B03e1 tồn cuối kỳ | `t_stock_closing_report_closing_qty` | 156.456 | 380.221 |
| | `t_line_stock_report_closing` | 5.112 | 26.699 |
| | `t_supplier_stock_report_closing` | 2.089 | 1.314 |
| | `t_maintenance_stock_closing_report_closing_qty` | 24 | 496 |
| B03e2 kế hoạch nhập/xuất, vị trí kho | `t_md_good_receipt_plan` | 7.468 | 11.266 |
| | `t_md_good_issue_plan` | 26.503 | 40.738 |
| | `t_md_purchase_gr_plan` | 3.674 | 5.490 |
| | `t_md_production_gr_plan` | 3.739 | 5.776 |
| | `t_md_production_gi_plan` | 22.443 | 39.032 |
| | `t_md_shipping_gi_plan` | 4.060 | 1.706 |
| | `t_md_bin` | 162 | 385 |
| B03n thiết bị bảo trì, kiểm nhập | `t_maintenance_equipment` | 845 | 477 |
| | `t_inspection_gr_plan_result` | 4.279 | 4.670 |
| | `t_inspection_gr_label_result` | 2 | **0** (bảng trống trong dump DJVN) |
| | `t_md_gr_planning` | 2.849 | 5.234 |
| B03h mã dùng chung | `t_common_code` | 934 | 926 |

`t_common_code` không lọc nhà máy (không có `i_factory_code`, cùng diện `t_user_action_log`).

**Thêm `t_md_uom`** *(chủ sản phẩm duyệt 21/09 — B03y; `CORE_TABLES` = 73 tên)*: bảng **tên** đơn vị (`i_uom_id`, `i_code`, `i_name`), có `i_factory_code` ở cả hai dump nên lọc nhà máy như bảng thường. Backup 20/09: TMS 54 / DJVN 75 dòng, `i_code` không trùng trong mỗi nhà máy. Khoá ngoại: `t_md_material_master(i_main_unit, main_i_factory_code) → t_md_uom(i_uom_id, i_factory_code)`. **Không** dùng `t_md_unit_id` / `i_unit_id_id` (bảng id, không có tên).

**Cột nhạy cảm trong 16 bảng mới — phải chặn khi đưa lên `mes_core`** (chưa có bảng core nào dùng chúng):
- `t_md_bin.i_person_in_charge` — tên người phụ trách vị trí kho: bỏ.
- `t_md_shipping_gi_plan.i_unit_price` — giá bán: **chủ sản phẩm phải quyết** trước khi đưa vào core (mục "Không nạp ở G9" đang loại HR/lương/giá).
- `attached_file_pks` (`t_inspection_gr_plan_result`), `approval_id` (`t_inspection_gr_plan_result`, `t_md_good_receipt_plan`, `t_md_good_issue_plan`, `t_md_gr_planning`): bỏ — trỏ file đính kèm / luồng duyệt nội bộ.
- Văn bản tự do `remark`, `teco_remark` (các bảng kế hoạch nhập/xuất, `t_md_gr_planning`), `i_remark` (`t_md_bin`, `t_common_code`): chỉ đưa lên qua `clean_text()`.

Không nạp ở G9: `_history`, `t_equipment_raw_data_*`, `t_label*`/`t_box_label*`/`t_serial_label*` (nhãn, 1–1,5 triệu dòng mỗi bảng — chỉ cần khi truy vết serial), `email_record`, `data_directory_error_log`, `t_interface_data*`, `qrtz_*`, `document_*`, HR/lương/giá (`t_hr_overtime`, `t_key_material_price`, `t_material_costing`, `t_md_sales_price`).

## 3. `mes_core` — 12 bảng sạch (một dòng = một sự kiện, khoá chuẩn, chung cho hai nhà máy)

| Bảng | Từ | Cột chính |
|---|---|---|
| `dim_org` | cây `t_md_*` | `factory, plant, team, group, part, line_code, line_name, process_code, process_name, workstation_code` — một dòng mỗi workstation, đủ đường đi lên |
| `dim_equipment` | `t_md_equipment_id` + `_code` + `_group` | `equipment_code, name, group, line_code, process_code, workstation_code, status` |
| `dim_material` | `t_md_material_master` + `_group` | `material_code, name, group, type, model_code, unit, safety_stock` |
| `dim_bom` | `t_md_flatting_bom` | `top_model_code, child_material_code, level, qty` |
| `dim_partner` | `t_partner_code` (bỏ cột ngân hàng) | `partner_code, name, type, group` |
| `dim_defect_symptom`, `dim_loss_cause` | danh mục lỗi / dừng | mã, tên, lớp |
| `fact_production_order` | PO + detail | `po_no, factory, line_code, model_code, plan_date, plan_qty, actual_qty, defect_qty, status, actual_start, actual_end` |
| `fact_production_scan` | `t_production_scan` (chỉ `final_yn='Y'`, không hủy) | `scan_time, date, shift, factory, line_code, workstation_code, po_no, material_code, qty` |
| `fact_defect` | **gộp** `t_process_defect` (cấp thành phẩm) + `t_part_defect` (cấp linh kiện), cả hai nhà máy | `factory, source_table, src_id, level (product/part), register_mode (serial/model/none), date, defect_time, shift, qty, scrap_qty, po_id, po_no, model_code, line_id, line_code, process_id, process_code, workstation_id, workstation_code, symptom_id, symptom_code, symptom_name, part_material_id, part_material_code (linh kiện, nếu level=part), cause_code, reason_text, action_code, fourm_code, state` — `qty` của `product` đếm sản phẩm, của `part` là số vật tư: **không cộng chung hai level**. `reason_text` đã qua `clean_text()` (che email/SĐT, cắt 200 ký tự). *(B03r)* SĐT bị che: đầu `0` hoặc `84`/`+84` (đầu số có thể nằm trong ngoặc), ngay sau là đầu mạng VN hiện hành — `2` (số bàn) thì phải **đủ 10** chữ số sau `0`/`84` (`024 3812 3456`, `02838123456`), `3/5/7/8/9` (di động) thì **đúng 9** (`0212345678`, `84 250 300 400` không che); giữa các nhóm cho phép một dấu chấm/gạch hoặc 1–2 dấu cách/tab (`0912 345 678`, `0912.345.678`, `0912-345-678`, `84912345678`, `+84 912 345 678`, `(+84) 912 345 678`, `+84 (0) 912 345 678`, `024 3825 1234`, `(024) 3812 3456`, hai số nối bằng dấu phẩy `0912345678,0987654321`, kể cả khi tách nhóm `0912.345.678,0987.654.321`); **không** che khi dính liền chữ cái (kể cả chữ Việt có dấu) hay chữ số (mã PO, serial), khi là phần lẻ/phần nguyên của số thập phân ngắn (`1.0912345678`, `0.912345678`, `0912345678.5`), nhóm 2 chữ số (ngày `01.09.2026`), sau `84` không phải đầu mạng (`SL 84 150 200 300`), hay khi số **tách nhóm** mà sau nó (qua một dấu tách) còn một nhóm 3–4 chữ số (`0912 345 678 999` — dãy số dài, không che cả khối). Số **viết liền** thì che bất kể phía sau: `0912345678 150 pcs` → `[so-dien-thoai] 150 pcs`, `0912345678-123` → `[so-dien-thoai]-123`. Không xử lý `+840912345678`. Ngoại lệ có chủ đích (thiếu che, để không nuốt số liệu): SĐT viết liền ngay trước dấu phẩy/chấm + 1–8 chữ số (`0912345678,5 kg`, `0912345678.5`) bị coi là số thập phân, không che; SĐT đứng sau `a.b.` (`1.2.0912345678`) bị coi là phần lẻ, không che. Dấu phẩy sau số thập phân chấm là dấu liệt kê: `12.5,0912345678` → `12.5,[so-dien-thoai]`. Che trước, cắt 200 sau — số vắt qua ký tự 200 không lọt chữ số nào. Bản 20/09: regex cũ che nhầm 293 dòng TMS `t_process_defect.reason` (giá trị đo `value[1.0…E9]`), regex mới 0 dòng khớp trên cả 4 cột chữ tự gõ của hai nhà máy |
| `fact_loss_time` | `t_loss_time` + `t_machine_loss` + `t_production_loss` | `factory, source_table, src_id, scope (machine/production/none), date (= loss_date), shift, shift_defaulted, start_time, end_time, minutes (= loss_time/60, gốc là giây, không tính lại từ end−start), is_valid, invalid_reason (minutes_am/qua_24_gio), input_type, equipment_id, equipment_code, equipment_name, line_id, line_code, process_code, workstation_code, po_id, po_no, model_code, material_id, material_code, cause_id, cause_name, loss_item, classification, loss_cls, loss_type, productivity, reason_text, state` — mọi báo cáo **phải lọc `is_valid`** và **không cộng chung hai scope** (một máy dừng ≠ cả line dừng). `reason_text` đã qua `clean_text()`. `--check` đếm `loss_overlap` = lần dừng bắt đầu trước khi **mọi** lần dừng trước đó trên cùng máy kết thúc (B03r: `max(end_time)` của cửa sổ, không phải `lag()` — lag bỏ sót lần dừng nằm trong một lần dài phía trước khi giữa có lần khác). Bản 20/09 TMS: 1.358/31.745 dòng (lag() cũ: 369), phần chồng ~219 giờ / 56.102 giờ (0,4%) → chỉ đếm, không gộp; DJVN 0 |
| `fact_stock_move` | GR/GI result + movement | `time, date, factory, kind (GR/GI), material_code, qty, bin, label_no, partner_code, line_code` |
| `fact_work_calendar` | `t_md_work_calendar_summary` (**không** dùng `t_md_work_calendar` — đó là khuôn lịch, không có giờ theo ngày) | `factory, src_id (= i_work_calendar_summary_id), date (= work_date), shift (= i_shift_code, nguyên bản), calendar_type (= i_type, TMS lịch cũ NULL), process_id, process_code, line_id, line_code (qua process → line), start_time, end_time (giờ trong ngày), start_at, end_at (mốc đầy đủ, NULL ở lịch cũ TMS), minutes (= work_time/60, đã trừ nghỉ), rest_minutes, over_minutes (gốc là giây), is_valid, invalid_reason (minutes_am/qua_24_gio), state` — **một dòng = một đoạn giờ làm của một PROCESS**; một ca có nhiều đoạn quanh giờ nghỉ nên (process, ngày, ca, loại) không duy nhất, khoá là `src_id`. **Lịch ở mức process, không phải line: cộng mọi process của một line sẽ nhân mẫu số OEE** lên bằng số process — tầng OEE phải chọn process đại diện hoặc lấy max theo line/ngày/ca. Mẫu số OEE phải lọc `is_valid` |
| `fact_inspection` | `t_inspection_gr_result` (kiểm hàng trước khi nhập kho) | `factory, src_id (= inspection_id), inspection_time, date, qty, sample_qty, ng_qty, qc_result (mã D0240xx, chưa có tên — chờ B03h), remark (qua clean_text()), state` — bỏ `user_id`, `user_factory_code`, `i_usr_log_*`. Chưa có vật tư/NCC/phiếu nhập (chờ B03n). `ng_qty > qty` giữ nguyên, `--check` chỉ đếm |
| `fact_stock_month` *(B03e1)* | **gộp** 4 bảng tồn cuối kỳ: `scope` = `warehouse` (`t_stock_closing_report_closing_qty`, nơi = `stock`) · `line` (`t_line_stock_report_closing`, nơi = `line`) · `supplier` (`t_supplier_stock_report_closing`, nơi = `supplier`) · `maintenance` (`t_maintenance_stock_closing_report_closing_qty`, nơi = `stock`) — lọc `i_state <> 'DELETED'` và mốc go-live | `factory, scope, month ('YYYY-MM'), month_start (date), material_id, material_code, material_name (= max(material_desc) trong raw), location, unit, unit_filled (bool), closing_qty (numeric), src_rows (số dòng raw đã gom), is_latest` — **một dòng = tháng × vật tư × nơi × đơn vị** (khoá `scope, month, material_code, location, unit`). Luật: **không cộng khác scope** (4 chỗ khác nhau; bảo trì không liên quan sản xuất); **không cộng khác đơn vị** (DJVN 504 nhóm tháng × vật tư × line ghi 2 đơn vị, 207 vật tư đổi đơn vị giữa các tháng); lấy **`closing_qty`** (số chốt kỳ), **không** `current_qty`; `is_latest` = tháng lớn nhất **của từng scope** (bản 20/09: DJVN bảo trì 2026-07, còn lại 2026-08). Chỉ nối danh mục **đã gom theo mã** (bước đơn vị danh mục bên dưới — mỗi mã tối đa một dòng); không JOIN thẳng `dim_material`/`t_partner_code` (trùng mã làm phình dòng: TMS kho 156.456 → 167.166); không lấy nhãn/lot/bin/zone/`i_usr_log_*`. Lọc `DELETED` đổi số thật: DJVN kho 314.841/380.221 dòng raw là `DELETED` (MES chốt sổ lại nhiều lần) — không lọc thì tồn gấp ~6 lần. `month` sai dạng `^[0-9]{4}-(0[1-9]\|1[0-2])$` → cả lần dựng ROLLBACK.<br>**Luật chủ sản phẩm chốt 21/09:**<br>• **Mốc go-live** (`GO_LIVE_MONTH` trong `build_core.py`, dùng chung được cho fact khác sau này): DJVN triển khai từ **2026-06**, tháng 05 là tháng test → bỏ mọi dòng tồn DJVN `month < 2026-06` ở cả 4 scope (bản 20/09: kho 16.093 dòng raw — 2026-04 24, 2026-05 16.069; line 982 — 04: 65, 05: 917; gia công 342 — 03: 134, 05: 208). TMS không có mốc. Muốn giữ tháng cũ thì chỉ đổi hằng số. `--check` in số dòng bị loại theo scope × tháng. Các fact sự kiện dùng chung mốc này từ B03x (xem đoạn "Mốc go-live cho mọi fact" dưới bảng).<br>• **Đơn vị — chỉ gom cách viết**: `unit = upper(trim(unit_id))` (`Kg`/`KG` → `KG`, `Pcs` → `PCS`, `Set ` → `SET`); **không gộp đơn vị khác nhau** (`PCS` ≠ `EA`). Giá trị lạ (DJVN line `BA` 41 · `HT` 62 · `MG` 24 · `PR` 15 · `SA` 23 dòng) giữ nguyên, `--check` đếm.<br>• **Tồn LINE có đơn vị rỗng/NULL** (DJVN 1.059 dòng, phần lớn tồn rã theo BOM) → suy theo thứ tự *(chủ sản phẩm duyệt 21/09, B03y)*: **(1) đơn vị danh mục** — `t_md_material_master.i_main_unit` → `t_md_uom` qua khoá ngoại `(i_main_unit, main_i_factory_code)`, nối tồn qua `material_code = i_code`, chỉ danh mục `i_state <> 'DELETED'` (giữ `HIDDEN`; `i_state` NULL cũng bỏ) trỏ tới `t_md_uom` cũng `<> 'DELETED'` *(B03z; bản 20/09 uom 100% `RUNNING`, 0 NULL — không đổi số)*, gom theo `i_code` và chỉ dùng khi mọi dòng danh mục của mã đó cùng **một** `upper(trim(i_code))` (TMS có 106 `i_code` trùng khi tính mọi trạng thái — JOIN thẳng sẽ phình dòng); **(2) đơn vị duy nhất của chính vật tư đó trên các dòng tồn line khác**; **(3)** không có → giữ `''`, `--check` đếm. `unit_filled = true` ở nhóm có dòng được suy; `--check` tách số dòng suy từ danh mục / từ line, và *(B03z)* tính lại **từng nhóm** từ raw bằng SQL viết riêng (không dùng `stock_filter`, khoá khử trùng hay `core_70`) rồi EXCEPT hai chiều với core trên (scope, tháng, vật tư, nơi, đơn vị, `src_rows`, `closing_qty` làm tròn 6 số, `unit_filled`) — sửa tay đơn vị đã suy / `src_rows` / `unit_filled` là SAI, in 5 dòng đầu mỗi chiều. Dòng **đã có** đơn vị giữ nguyên số MES kể cả khi khác danh mục (kể cả mã lạ). Bản 20/09 sau mốc: DJVN 1.009 dòng suy được (cả 1.009 có đơn vị danh mục; 1.003 dòng trước đây suy từ line đều trùng đơn vị danh mục, 0 xung đột; 6 dòng mới: `7102-0300-P`, `G5576-E05-V`, `G5576-F01`, `G5576-PA`, `G5576-PB1-F` → `EA`, `SCW` → `KG`), 0 dòng còn rỗng (trước B03y: 1.003 / 6); TMS 8 dòng suy được (cả 8 từ danh mục, cùng đơn vị với luật line cũ), 0 rỗng (bảo trì TMS 6 dòng rỗng — luật chỉ cho line).<br>• **Nhãn kho không thể trùng trong một nhà máy**: scope `warehouse` mỗi (tháng, `trim(label_no)`) chỉ giữ dòng id nhỏ nhất (lọc DELETED/mốc trước, khử sau); dòng không có nhãn không khử. Bản 20/09: 1 nhãn trùng (DJVN 2026-07, id 480032/480035 → bỏ 480035), TMS 0; nhãn trùng mà khác nội dung → `--check` cảnh báo riêng (hiện 0). Bảng bảo trì cũng có cột `label_no` nhưng rỗng 100% → chưa áp.<br>• **Tồn gia công trùng khoá**: scope `supplier` mỗi (tháng, `material_code`, `supplier`, `production_supplier`, `coalesce(trim(lot_no),'')`, `upper(trim(coalesce(unit_id,'')))`) — lô/đơn vị NULL và `''` là một, khớp cột `unit` của core *(B03z; bản 20/09: lô NULL 100%, `''` 0, đơn vị 0 NULL/`''` ở cả hai nhà máy → không đổi số; `production_supplier` NULL 100%, `''` 0 — chưa gộp, chờ chủ sản phẩm nếu xuất hiện `''`)* chỉ giữ **dòng ghi sau cùng** (`i_dte_log_i` lớn nhất, hoà thì id lớn nhất); lọc DELETED/mốc trước, khử sau. Bản 20/09: chỉ TMS 2024-04 có 12 nhóm × 2 dòng y hệt (ví dụ id 38 ghi 29/04 và id 52 ghi 02/05, `10101-C02-BTP` / `CTVK` / 12,456) → TMS gia công 1.645 → 1.633 dòng raw, tổng giảm đúng 37.933,5 (3.114.264,531 → 3.076.331,031); DJVN từ 2026-06 không có trùng. Nhóm trùng mà khác số lượng → `--check` cảnh báo riêng (hiện 0).<br>• **Nhóm trùng y hệt** (giống mọi cột trừ id/nhật ký/`current_qty`) ở line/bảo trì: **chưa chốt** → giữ số raw, `--check` đếm (bản 20/09: DJVN line 28 nhóm +39.498,576 — đều trước mốc).<br>Bản 20/09 (dòng raw sau lọc → dòng core, tổng `closing_qty`): TMS kho 150.111 → 4.807 (46.531.335,242), line 3.985 → 3.985 (1.817.717,302), NCC 1.633 → 1.633 (3.076.331,031), bảo trì 24 → 24 (484); DJVN (từ 2026-06) kho 49.286 → 3.311 (25.071.634,140), line 5.230 → 4.209 (13.140.524,563; trước B03y 4.210 — 1 nhóm rỗng gộp vào nhóm cùng đơn vị), NCC 833 → 833 (4.977.347,027), bảo trì 330 → 330 (1.101) |
| `fact_maintenance` | các bảng tương ứng | như tên |
| `fact_user_action` | `t_user_action_log` (bỏ `i_param`, `additional_info`, `i_remote_address`) | `time, date, user_id, page_id, method, action_type, url_pattern, ms` |

**Mốc go-live cho mọi fact** *(chủ sản phẩm chốt 21/09, phương án B — B03x)*: DJVN chỉ lấy từ **2026-06-01** (cùng hằng số `GO_LIVE_MONTH` với tồn; 03–05/2026 là test). Raw giữ nguyên, TMS không có mốc. Bộ lọc viết một lần trong `build_core.fact_filter(bảng, nhà máy)`, đi vào SQL qua `-v *_filter`, `--check` đếm raw bằng đúng chuỗi đó (kèm `SET DateStyle = 'ISO, YMD'` như lần dựng).
- Cắt theo **ngày của chính dòng** (cùng biểu thức với cột `date` trong core): scan `s.i_scan_date::date`; lỗi `coalesce(d.defect_date::date, d.defect_time::date)`; dừng `l.loss_date::date`; lịch `c.work_date::date`; kiểm `i.inspection_time::date`.
- **PO**: giữ nếu `plan_date` ≥ 2026-06-01 **hoặc** có lượt quét hợp lệ (cùng `SCAN_FILTER`, cùng khoá nối với scan) ngày ≥ 2026-06-01 — ví dụ PO00000248 (id 2924, kế hoạch 27/05, quét 01/06) và PO00000121 (id 2778, kế hoạch 07/05, quét 24/06). `actual_qty` giữ số MES (không trừ phần quét trước mốc).
- **Ngày NULL đi qua** (không bị mốc nuốt) để `--check` thấy như ở TMS (scan `date` NULL → lỗi NOT NULL). Mốc sai dạng → `CoreError`.
- `--check` in số dòng raw bị loại theo bảng × tháng; báo lỗi nếu core còn dòng ngày < mốc hoặc PO kế hoạch trước mốc không có lượt quét nào từ mốc.
- *(B03z)* Vì lần dựng và phép đếm dùng chung `fact_filter`, `--check` thêm hai phép **không** dùng chung: (1) **cắt thừa** — dòng bị mốc loại mà tháng của chính nó ≥ tháng mốc (hoặc ngày NULL) là SAI; (2) **tập PO** phải giữ tính lại từ raw bằng JOIN/DISTINCT (không `ANY(ARRAY)`, không `SCAN_FILTER`), so hai chiều với `po_id` của core — xoá tay một PO được giữ vì có quét là SAI. `--check` đếm và cảnh báo PO `plan_date` NULL đi qua mốc.

Bản 20/09 (dòng core trước → sau): DJVN scan 806.866 → 103.189 (sum qty 14.989.148 → 14.166.809; bỏ 703.677 dòng raw: 03 115.989 · 04 154.861 · 05 432.827), lỗi 9.856 → 9.849 (bỏ 7 dòng `t_part_defect` tháng 05), dừng 51 → 51, lịch 23.009 → 20.851 (bỏ 2.158, tháng 05), kiểm 4.670 → 4.656 (bỏ 14: 04 4 · 05 10), PO 4.825 → 4.517 (4.515 kế hoạch ≥ 06 + 2 PO trên; bỏ 308: 2025-12 2 · 03 43 · 04 79 · 05 184); 0 lượt quét sau mốc mất mã PO; `fact_stock_month` không đổi. TMS mọi fact không đổi (PO 3.292, scan 1.666.329, lỗi 311.342, dừng 31.745, lịch 74.747, kiểm 4.279).

Mọi `fact_*` đều có `factory` → lọc quyền theo nhà máy (ROADMAP 7.2). Mọi mã (`line_code`…) là **mã**, không phải id số, để khớp với API và với tên cột chuẩn của Sun (`lineCode`).

## 4. Dung lượng, thời gian, nơi đặt

- Kho đầy đủ hai nhà máy (`mes_raw` bảng lõi + `mes_core` + 3 bản dump gần nhất): **~35 GB**; thêm `_history` và nhãn nếu sau này cần: +25 GB. Đề xuất đĩa cho kho: 150 GB.
- Nạp thử trên máy dev (4 luồng): DJVN đầy đủ 2,2 GB → 13 GB mất ~35 phút; TMS 59 bảng lõi ~15 phút. Trên 113 (44 luồng, đĩa SSD) ước ≤ 30 phút/đêm cho cả hai nếu chỉ nạp bảng lõi (`pg_restore -t`), 60–90 phút nếu nạp hết.
- Postgres kho: **container riêng `sun_dw`** trên 113 (không dùng chung `sun_postgres` của chat, không dùng `postgres-db` của dự án khác), volume trên ổ có ≥ 150 GB trống. Hiện 113 trống 223 GB → đủ để bắt đầu; gắn SSD riêng khi chạy thật.
- **Khoá nạp** `load_raw.lock` (trong thư mục đích): chỉ một lần nạp chạy tại một thời điểm (cron + chạy tay chồng nhau sẽ DROP/RENAME DB của nhau). Khoá cũ hơn 6 giờ là mồ côi; chiếm khoá mồ côi phải giữ file gác `load_raw.lock.takeover` (tạo độc quyền), không giữ được thì nhường *(B03sb — trước đó có đua thật: hai lần nạp chồng ~4 s)*. File gác chỉ sống vài ms; gác cũ hơn 10 phút (tiến trình chết đúng lúc chiếm) coi là mồ côi, xoá và ghi log.

## 5. Kiểm khớp kho ↔ API (bài kiểm tra bắt buộc mỗi đêm)

20 câu lớp A đã có snapshot API (tháng 8/2026): tính lại từ `mes_core` bằng SQL độc lập, so với snapshot, dung sai 0,2%. Ba câu dùng để chốt cách tính ngay tuần đầu:
1. Sản lượng tháng 8/2026 theo line (TMS) — `fact_production_scan` vs API `/production/search`.
2. Lỗi theo line tháng 8/2026 (TMS) — `fact_defect` vs `/process-defect/search-v2`.
3. Nhập kho tháng 8/2026 — `fact_stock_move` vs `/gr/purchase/search`.
Lệch → hoặc hiểu sai bảng, hoặc API có lọc ngầm (trạng thái, hủy) mà kho chưa áp — cả hai đều phải tìm ra trước khi đi tiếp.

## 6. Việc cụ thể (đã đưa vào BACKLOG B01–B05)

B01 tải Drive → B02 nạp `mes_raw` (chỉ 34 bảng lõi, lọc nhà máy sống) → B03 `mes_core` 12 bảng → B04 kiểm khớp 20 câu → B05 job đêm. Sau đó G10 (đồ thị từ `dim_org` + `dim_equipment` + `dim_bom` + `dim_partner`), G14 (kỳ đã đóng sổ đọc từ kho).

## 7. Đã xác nhận / còn hỏi (19/09/2026)
- ✅ Mỗi bản backup chỉ lấy nhà máy của nó; phần nhà máy khác là rác từ quá trình triển khai → bỏ.
- ✅ `t_process_defect` = lỗi thành phẩm, `t_part_defect` = lỗi linh kiện theo BOM; chung cho hai nhà máy.
- ✅ `t_production_result_summary` chỉ có 01–04/2026 trong backup TMS (đã kiểm theo tháng) → kho tự tính từ `t_production_scan`.
- ✅ *(kiểm trên raw 19/09)* **Sản lượng = tổng `i_serial_qty` của lượt quét `final_yn='Y'`, RUNNING, không huỷ**, ngày = `i_scan_date` (ngày sản xuất, không phải giờ quét — ca đêm lệch 106k dòng TMS). Dòng SERIAL qty = 1, dòng MANUAL qty tới 64.720. Khớp `PO.i_actual_qty` của PO đã đóng: DJVN 99,6%, TMS 2026 99,5%, 2025 94,6%, 2024 88,4%; TMS 2022–2023 hầu như không có dữ liệu quét → sản lượng kỳ đó chỉ có ở cấp PO. Model của PO đi qua `t_md_bom`.
- ✅ *(chủ sản phẩm 20/09)* **Lỗi tính theo line của TRẠM ghi lỗi**, không theo line của PO. Lý do: ở line motor, tem motor chỉ sinh ra ở cuối line; trước đó công nhân quét tem linh kiện (case, rotor, stator), tới cuối line mới ghép về line.
- ✅ *(chủ sản phẩm 20/09)* **Bỏ `t_part_defect_by_bom`**, chỉ dùng `t_part_defect`. `by_bom` là trường hợp người dùng nhập nhanh ở cấp cha, hệ thống tự rã theo BOM rồi ghi vào `t_part_defect` → gộp cả hai là đếm trùng.
- ✅ *(chủ sản phẩm 20/09, đã kiểm)* **Lỗi cấp bán thành phẩm & thành phẩm = 3 bảng, phải nối cả ba**: `t_process_defect` (bảng chung) + `t_serial_process_defect` (đăng ký theo serial, mỗi dòng 1 cái) + **`t_model_process_defect`** (đăng ký theo model, có `defect_qty`). Thiếu bảng thứ ba thì 646 dòng của TMS bị tính 1 thay vì tổng 5.733 → thiếu 5.087 đơn vị. `t_part_defect` là **linh kiện**, luồng riêng, không cộng chung.
- ✅ *(chủ sản phẩm 20/09)* TMS **44% lượt quét không có ca** là dữ liệu **trước khi cải tiến chia ca** → mặc định **ca 1**.
- ✅ *(chủ sản phẩm 20/09)* DJVN **không có serial vật lý**: mỗi trạm sinh một số serial ảo để đếm; dữ liệu IoT chưa chuẩn nên sản lượng từng trạm chưa đủ/đúng, và **trạm cuối người dùng nhập tay số lượng**. Vì vậy chỉ lấy lượt quét cuối là đúng. *(Mong muốn dài hạn của chủ sản phẩm: nối các serial ảo của từng trạm về một sản phẩm vật lý để truy vết cả line — chưa làm được khi IoT và thao tác người dùng còn thiếu.)*
- ❓ ~~TMS: 44% lượt quét không có ca~~ (`i_shift` NULL, 2022-10 → 2026-09-11; DJVN 0%). Câu "theo ca" của TMS sẽ thiếu gần nửa. Có muốn suy ca theo giờ quét + `t_md_shift_info` không?
- ✅ *(chủ sản phẩm 20/09)* DJVN ít dòng dừng máy là do **người dùng chưa nhập đủ**, không phải thực tế. Còn "0 lỗi thành phẩm" là hiểu nhầm của Sun: DJVN nhập lỗi **theo model** nên nằm ở luồng khác — xem quy tắc hai cách nhập ở trên.
- ✅ *(chủ sản phẩm 21/09)* **Duyệt nạp thêm 16 bảng** vào `mes_raw` (`CORE_TABLES`): 4 bảng tồn cuối kỳ (`t_stock_closing_report_closing_qty`, `t_line_stock_report_closing`, `t_supplier_stock_report_closing`, `t_maintenance_stock_closing_report_closing_qty` — B03e1); 6 bảng kế hoạch nhập/xuất (`t_md_good_receipt_plan`, `t_md_good_issue_plan`, `t_md_purchase_gr_plan`, `t_md_production_gr_plan`, `t_md_production_gi_plan`, `t_md_shipping_gi_plan`) + `t_md_bin` (B03e2); `t_maintenance_equipment`, `t_inspection_gr_plan_result`, `t_inspection_gr_label_result`, `t_md_gr_planning` (B03n); `t_common_code` (B03h). Nạp lại bằng `load_raw --force` (việc B03t).
- ✅ *(chủ sản phẩm 21/09)* **Đơn vị tồn kho**: gom cách viết về chữ hoa (`Kg`/`KG` → `KG`, `Pcs`/`PCS` → `PCS`) — chỉ cách viết, không gộp đơn vị khác nhau (`PCS` ≠ `EA`). Dòng tồn line đơn vị rỗng (phần lớn là tồn rã theo BOM, có `extract_from`) **lấy đơn vị của vật tư**, theo thứ tự: đơn vị danh mục (`t_md_uom` qua `i_main_unit`, nạp thêm bảng này — **không** dùng `t_md_unit_id`) → đơn vị duy nhất của vật tư trên line → để rỗng (B03y).
- ✅ *(chủ sản phẩm 21/09)* **DJVN triển khai từ 2026-06**; 03–05/2026 là dữ liệu test (tháng 05 trùng do user, ví dụ `t_line_stock_report_closing` id 14504/14526 — mỗi lần chốt tháng 05 đều sinh 2 dòng C3507S02 PR01) → `mes_core` chỉ lấy DJVN từ 2026-06 (raw giữ nguyên). Tồn: B03e1; các fact khác: B03x.
- ✅ *(chủ sản phẩm 21/09)* **Nhãn (`label_no`) không thể trùng trong cùng một nhà máy** → tồn kho mỗi (nhà máy, tháng, nhãn) chỉ giữ 1 dòng. Bản 20/09 chỉ có 1 ca: DJVN 2026-07, id 480032 / 480035 (y hệt, cách 22 ms).
- ✅ *(chủ sản phẩm 21/09)* **OEE có hai loại**: OEE **line** lấy lịch làm việc của **process cuối (final)** của line; OEE **máy** tính từng máy trên line rồi **lấy trung bình**. Không cộng lịch mọi process của line.
- ✅ *(chủ sản phẩm 21/09)* `t_user_action_log`: **không lấy URL và MAC**, chỉ giữ email người dùng.
- ✅ *(chủ sản phẩm 21/09)* `t_md_shipping_gi_plan.i_unit_price` (giá): **không đưa vào `mes_core`**, thêm sau nếu cần.
- ❓ Tồn line DJVN có đơn vị lạ `BA`, `HT`, `MG`, `PR`, `SA` (165 dòng) — chưa rõ nghĩa, **giữ nguyên** (chủ sản phẩm 21/09).
- ✅ *(chủ sản phẩm 21/09)* **PO DJVN quanh mốc 2026-06**: giữ PO nếu ngày kế hoạch ≥ 2026-06-01 **hoặc** có lượt quét hợp lệ ≥ 2026-06-01 (ví dụ PO00000248 kế hoạch 27/05 có quét 01/06; PO00000121 kế hoạch 07/05 chạy thật 24/06). Lượt quét / lỗi / lịch / kiểm / dừng cắt theo ngày của chính dòng; `actual_qty` của PO giữ số MES.
