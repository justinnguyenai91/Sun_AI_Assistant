# Mô hình miền của Sun — 22/10/2026 (S1; **CHỦ SP ĐÃ DUYỆT 22/10**, quyết định ở mục 8)

**Cây tổ chức chủ SP xác nhận:** HQ (nút ảo Sun) → factory → plant → team → group → part → line → process → workstation (trạm) → máy | người | không có gì.
Các cây khác khai theo lược đồ quét từ dữ liệu:
- equipment_group → equipment_code → máy (máy có 2 cha: loại máy + trạm);
- stock → zone → bin;
- work_form → shift_info (cây Ca; nút ca = dòng shift_info). *Sửa 24/10 (chủ SP chốt Q3=b, MHM-P2b1): detail_time KHÔNG phải cấp của cây — giờ nghỉ là thuộc tính của ca. Bản duyệt 22/10 ghi "work_form → shift_info → detail_time".*
- material_group → vật tư.

Bước đầu sau duyệt: **P0** (mục 7).

**Mục tiêu.** Tầng 1 không đoán theo danh sách từ. Mọi câu hiểu thành ba tham chiếu: **nút** (trong một cây danh mục) × **chỉ số** × **khoảng thời gian**. Ba nguồn, mỗi nguồn một chủ:

| Nguồn | Chứa gì | Ai làm |
|---|---|---|
| **A. Lược đồ** | Có những LOẠI cấp nào, loại nào là cha của loại nào | **Sinh từ dữ liệu** bằng `app.dw.quet_luoc_do` (mục 1, phụ lục A), không viết theo trí nhớ |
| **B. Khai tay** | CHỈ phần dữ liệu không nói: vai trò cạnh, tên gọi vi/en/ko của LOẠI cấp, chỉ số × cấp × nguồn, luật nghiệp vụ | Tệp khai báo, chủ SP duyệt (mục 2) |
| **C. Phần tử** | Từng nhà máy / line / trạm / máy / kho / bin cụ thể | **KG dựng mỗi đêm** (`core.kg_node/kg_edge`), không khai tay (mục 3) |

ontology.yaml, tools.yaml, khung tầng 1 chỉ **tham chiếu** A + B. Test kiểm điều đó (mục 5).

---

## 1. Lược đồ lấy từ dữ liệu (A)

**Cách lấy.** `python -m app.dw.quet_luoc_do` đọc file backup MES mà job đêm đã tải (`pg_restore -s` lấy lược đồ, `pg_restore -a -t` đếm dòng). Script không nối DB nào. Quy ước:
- mỗi bảng `t_md_*` là một cấp;
- quan hệ cha–con lấy từ **FOREIGN KEY khai trong lược đồ MES**: 106/109 cạnh. Chỉ 3 cạnh suy theo tên cột `*_id` và được đánh dấu riêng;
- MES khai khoá tới MỌI tổ tiên (ví dụ `t_md_equipment_id` trỏ thẳng tới plant, team, group, part, line, process, trạm), nên script rút gọn bắc cầu: chỉ giữ cha trực tiếp (bỏ 44 cạnh);
- 104 bảng `*_history` là bản sao kiểm toán, để ngoài cây.

Kết quả đầy đủ ở **Phụ lục A**: 20 cây, 10 bảng lẻ, khoá ra ngoài, so sánh TMS/DJVN.

**Kết quả chính.** TMS và DJVN **cùng lược đồ** (cùng bảng, cùng cạnh). Các cây chủ SP nêu đều có trong dữ liệu:

| Cây (theo FK MES) | Ghi chú từ dữ liệu |
|---|---|
| **Tổ chức:** factory → plant → team → group → part → line → process → work_station → equipment_id | Cấp **plant** có thật giữa factory và team. Trạm là con của process. Máy là con của trạm (`i_equipment_workstation_id`). Con khác của process: work_calendar, cycle_time, lỗi theo công đoạn |
| **Thiết bị:** equipment_group → equipment_code → equipment_id | `equipment_id` có **hai cha**: code (phân loại) và work_station (vị trí). Một máy nằm trên hai cây |
| **Kho:** stock → zone → bin | Con của bin: `equipment_location` (vị trí máy), `maintenance_gr`. `line` và `material_master` cũng trỏ tới `stock` (kho mặc định), đây là tham chiếu, không phải chứa (mục 2.1) |
| **Ca:** work_form → shift_info → detail_time; process × work_form → work_calendar → shift_info → detail_time | Lịch ca gắn với process. Đây là nền cho "đầu ca" trong mô hình thời gian |
| **Vật tư:** material_group → material_master (cha phụ: stock, uom, unit_id, mrp_controller) | |
| Lỗi, bảo trì, kiểm tra, nhu cầu mua… | Xem phụ lục A |

Số dòng từng bảng của cả hai nhà máy có trong phụ lục A.

## 2. Phần khai tay (B): chỉ những gì dữ liệu không nói

Không khai từng phần tử. Mỗi mục dưới đây là khai theo LOẠI.

### 2.1 Vai trò của cạnh
FK không cho biết cạnh là "chứa", "phân loại" hay "tham chiếu". Khai một lần cho từng cạnh dùng trong câu hỏi:
- **chứa** (cộng dồn được lên cha): factory→…→work_station→máy; stock→zone→bin.
- **phân loại**: equipment_group→code→máy; material_group→vật tư.
- **tham chiếu** (không cộng dồn): line→stock, vật tư→stock.

Cạnh không khai thì mặc định là tham chiếu.

### 2.2 Tên gọi vi / en / ko của từng LOẠI cấp
Đây là tên của loại cấp, không phải tên phần tử. Tên phần tử lấy từ dữ liệu: mã + `i_name`; tên gọi riêng đi qua `ten_goi` đã duyệt.

| Loại | vi | en | ko |
|---|---|---|---|
| factory | nhà máy | factory | 공장 |
| plant | xưởng | plant | 플랜트 |
| team | tổ / team | team | 팀 |
| group | nhóm | group | 그룹 |
| part | bộ phận | part | 파트 |
| line | line, dây chuyền | line | 라인 |
| process | công đoạn | process | 공정 |
| work_station | trạm | workstation, station | 작업장, 스테이션 |
| equipment_id | máy, thiết bị | machine, equipment | 설비, 장비, 기계 |
| equipment_group / code | nhóm máy / loại máy | equipment group / equipment model | 설비그룹 / 설비모델 |
| stock / zone / bin | kho / khu / ô (bin) | storage / zone / bin | 창고 / 구역 / 빈 |
| shift_info | ca | shift | 근무조, 교대 |

| HQ (nút ảo) | toàn công ty | company-wide | 전사 |

**Chủ SP duyệt bảng này 22/10** (plant = xưởng, part = bộ phận). Chủ SP sẽ sửa sau nếu cần.
Sửa 24/10 (chủ SP chốt, MHM-P2b1): tên en/ko của equipment_code "type / 설비코드" → "equipment model / 설비모델". Tên kỹ thuật loại nút KG là `equipment_class` (không `equipment_model`: đã là cột dim_equipment.equipment_model).

Sửa 17/11 (GS E507, KHOAN-KO-GIGYE-ONTOLOGY-SUA): thêm tên ko "기계" cho equipment_id (yaml đã có từ 73c4e4d2); bảng 2.2 khớp lại 19/11 theo GS E646.

### 2.3 Chỉ số × cấp × nguồn
Mỗi chỉ số khai các thông tin sau:
- cấp thấp nhất đo được;
- cấp lọc được trên API;
- nguồn kho / API;
- cách gộp lên cha: số đếm thì cộng; tỉ lệ thì tính lại từ tử / mẫu.

Câu "chưa hỗ trợ" sinh ra từ bảng này (bước đầu: B105 `chan_doan`).

| Chỉ số | Cấp thấp nhất (kho) | Cấp lọc API | Nguồn kho / API |
|---|---|---|---|
| Sản lượng | trạm (`fact_production_scan`) | process (`production-result`, mỗi dòng có trạm) | fact_production_scan / productionOrder, production-result |
| **Lượt quét, nguồn 1: sản lượng** | trạm | process, rồi Sun lọc trạm | **kho hiện chỉ giữ lượt quét final** (`final_yn='Y'`) → cần bổ sung lượt quét mọi công đoạn |
| **Lượt quét, nguồn 2: equipment raw data** | máy × serial (`eq.thong_so`) | máy (`equipment-raw-data/search-v2` PP04070202) | **chưa có đường nào dùng** |
| Lỗi | trạm | process (`process-defect`) | fact_defect / API |
| Dừng máy / dừng line | máy / trạm | máy (equipCode) / process | fact_loss_time / API |
| OEE | line × ngày | — (Sun tự tính từ 6 API) | facts_daily_line_oee / oee_service |
| Bảo trì | máy | — | fact_maintenance |
| Nhân lực | line (nguồn có process) | — | fact_line_workforce |
| Tồn kho | bin? (**cần kiểm** — kho Sun có `core_70/90` stock/onhand) | | |

### 2.4 Luật nghiệp vụ (dữ liệu không nói)
1. **Loại trạm (chủ SP 22/10):**
   - trạm **máy** = có máy (`t_md_equipment_id.i_equipment_workstation_id`);
   - trạm **người** = không có máy **và** có lượt quét MANUAL;
   - **không có gì** = không có máy và không có lượt quét.
   - "Trạm final" là trạm thuộc process `final_yn=Y` của line, và không có máy.
2. **Lượt quét có 2 nguồn**: (i) sản lượng, (ii) equipment raw data. Đếm DISTINCT serial ở mọi cấp: line / process / trạm / máy.
   - Nút không có máy thì chỉ có nguồn (i), và câu trả lời nói rõ điều đó.
   - **Luôn nêu cả hai số và mức lệch** (chủ SP 22/10), ở mọi mức lệch.
   - **Không phán đạt / không đạt khi chưa có ngưỡng.**
   - **Không bao giờ** trả lượt quét bằng lỗi / OEE / dừng máy.
3. **Chọn kho hay API theo kỳ.** Mỗi nguồn khai mốc "có dữ liệu tới T": raw data trong kho tới khoảng 22:00 hôm qua; fact là kỳ đã đóng.
   - Kỳ ≤ T thì dùng kho; kỳ > T thì dùng API.
   - Kỳ cắt ngang T thì ghép hai phần và nêu ranh giới.
4. **Trục ngày (chủ SP 22/10; nền là H59 trong `docs/kho-du-lieu-MES.md` mục "Ca, ngày làm việc…"):**
   - **Chỉ số sản xuất** (sản lượng, lỗi, dừng máy, OEE, lượt quét) dùng **ngày sản xuất 06:00 → 06:00 hôm sau**. Giờ bắt đầu lấy từ **Factory Configuration** (`t_md_factory_configuration`, hiện là `0600` ở cả TMS và DJVN), không đặt cứng trong code.
   - **Kho, mua hàng** dùng ngày lịch 00:00 → 24:00.
   - Câu trả lời **ghi rõ đang dùng trục ngày nào**.
   - Ca: khung ca lấy từ lịch đăng ký ca của line ngày đó (H59: `fact_work_calendar` / `t_md_shift_info`; cây Ca ở mục 1). Line không có lịch ngày đó thì nói rõ là không có lịch ca, không trả số cả ngày thay cho ca.
5. **HQ** (chủ SP 22/10): xem mục 4.
6. **Phần tử mới trong ngày** (chủ SP 22/10): KG chỉ dựng mỗi đêm, nên một line / trạm / máy / kho / bin tạo trong ngày chưa có trong KG.
   - Tầng 2 không thấy nút trong KG thì **tra danh mục qua API MES** (đúng loại cấp, theo mã / tên).
   - API có thì dùng, và ghi nguồn là "danh mục MES (API)".
   - API cũng không có thì trả lời: **"chưa có trong danh mục tới tối qua"**, kèm mốc dựng KG. Không đoán, không thay bằng nút gần giống.

## 3. KG: đã có gì, chưa có gì, thứ tự đưa vào

**Đã có** (`build_core.KG_NODE_SOURCE` / `KG_TREE`, build_core.py:667–700):
- cây tổ chức factory → plant → team → group → part → line → process → work_station → equipment (rel `chua`);
- material, partner, po, symptom, loss_cause;
- các cạnh sự kiện: PO quét trạm, lỗi, dừng.

`KG_TREE` đang **viết tay**. Theo mô hình này, nó phải sinh từ lược đồ A cộng vai trò cạnh 2.1.

**Chưa có trong KG** (đã có trong lược đồ MES):

| Thứ tự | Cây | Câu hỏi người dùng cần đến | Bằng chứng |
|---|---|---|---|
| 1 | **Ca:** work_form → shift_info (+ work_calendar theo process) | "từ đầu ca", "ca 1", "sáng giờ", và mọi chỉ số theo ca | chat 1876 ("sáng giờ"), B99 |
| 2 | **Thiết bị:** equipment_group → equipment_code | "các máy air leak / tester", "loại máy X dừng bao lâu" | `_DS_MAY_RE` đang viết cứng "tester / airleak", B66 |
| 3 | **Kho:** stock → zone → bin | "vật tư X còn ở kho nào / bin nào", tồn kho, hàng về | entity inventory / goods_receipt đã có trong ontology |
| 4 | material_group | "nhóm vật tư Y nhập bao nhiêu" | |
| 5 | defect / cause class; bảo trì; kiểm tra | khi có câu hỏi thật | |

**Chủ SP duyệt thứ tự 22/10: Ca → Thiết bị → Kho.**

**Điều kiện nạp kho** (kiểm theo `load_manifest.json`, ký hiệu `[kho]` trong phụ lục A):
- **Chưa nạp vào mes_raw:** `t_md_work_form` (TMS 32 / DJVN 32), `t_md_detail_time` (38 / 27), `t_md_stock` (27 / 36), `t_md_zone` (33 / 62).
- **Đã nạp:** `shift_info`, `work_calendar`, `bin`, `equipment_group`, `equipment_code`.
- **Chủ SP DUYỆT nạp 4 bảng này (22/10).** Đã thêm vào `CORE_TABLES` (`load_raw.py`, nhánh sun/MHM). Manifest có `tables_sig` nên lần nạp đêm sau khi deploy sẽ tự nạp lại. Đây là bước đầu của P2.

**Phần tử mới trong ngày:** xem luật 6 ở mục 2.4.

## 4. Cấp HQ

**Kiểm dữ liệu:**
- `t_md_factory` không có cột cha.
- Không có bảng `t_md_*` nào cho HQ / company / corporation (grep lược đồ hai nhà máy).
- Mỗi backup là **một DB riêng của một nhà máy**.
- Bảng `organizational_chart_production` (không phải `t_md_*`) chỉ chứa danh sách pk factory / plant / team / group / part, không có cấp trên factory.

→ **MES không có cấp HQ.**

**Chủ SP chốt 22/10:**
- HQ là nút ảo của Sun, = gom **TMS (FAC01) + DJVN (DJVN1)**. **Bỏ** các mã `*_CLOUD`.
- Tên gọi: **"toàn công ty" / "company-wide" / "전사"**.
- **Luôn kèm số từng nhà máy.**
- Chỉ số đếm thì cộng. Chỉ số tỉ lệ thì **tính lại từ tử / mẫu**, không lấy trung bình các tỉ lệ.
- Truy vấn chạy riêng từng nhà máy (khác API, khác schema kho) rồi gộp.

## 5. Kiểm ontology.yaml và tools.yaml theo lược đồ

1. `quet_luoc_do` xuất thêm bản máy đọc (JSON: loại cấp, cạnh, nguồn fk/tên). Job đêm sinh lại; lược đồ đổi thì job báo.
2. Tệp khai tay B (YAML) tham chiếu loại cấp trong A. Tham chiếu một loại không có trong A thì nạp lỗi.
3. **test_luoc_do** (đăng ký run_all) kiểm:
   - mọi `dimensions` / chiều / khoá `group_by` / `filter` / tham số trong ontology.yaml, tools.yaml, templates.yaml phải trỏ tới (a) một loại cấp trong A, hoặc (b) một chiều khai tay ngoài cây (thời gian, model, symptom… cũng phải có trong A hoặc B);
   - mọi `ten_vi / en / ko` phải đủ 3 ngôn ngữ;
   - không có thì **HỎNG**.
   - Có đột biến: thêm chiều lạ thì phải hỏng; xoá một loại khỏi A thì phải hỏng.
4. Dự kiến hỏng ngay khi bật, và **đó là việc phải sửa**, không nới test:
   - `processType` (đang là danh sách từ "công đoạn");
   - `equipment` không gắn cấp;
   - `khung.doi_tuong_loai: tram: equipment` (SAI: trạm là cha của máy);
   - `cong_doan: null`;
   - không có trạm / plant / team / group / part / kho / ca.

## 6. Mô hình thời gian ghép (giữ từ bản trước)

- Khoảng = (mốc đầu, mốc cuối). Mốc = neo (bây giờ / ngày / **ca theo cây Ca** / buổi / tuần / tháng / quý / năm) + dịch ± N + độ hạt + cạnh.
- Toán tử: từ…đến; từ… (đến nay); trước / sau; N kỳ gần nhất; từ đầu kỳ đến nay; liệt kê.
- "giờ", "nay" = cạnh cuối mở, bằng bây giờ.
- "sáng giờ" = [đầu ca đầu tiên hôm nay theo lịch MES, bây giờ]; không có lịch thì lùi về 06:00 và nói rõ.
- Khung LLM chỉ điền cấu trúc. MỘT bộ tính thay cho 82 luật và 7 nơi đang tự tính (`tool_selector` ghi đè, `dem_serial` dau_ca, `tra_kho.thang_dong`, `oee_service` lùi ca đêm, `gio_vn`, `lich_ca`, khung).
- 82 luật dùng làm bộ đối chiếu khi chạy bóng, rồi gỡ.
- Dùng cho **mọi** chỉ số.

## 7. Thứ tự làm và ước lượng (chủ SP đã duyệt hướng 22/10)

Ước lượng tính theo ngày làm việc của một luồng bộ não (S2), đã gồm vòng coder → tester → sửa → gộp. Một số bước có thể song song với S3.

| Bước | Nội dung | Ước lượng | Xong khi |
|---|---|---|---|
| **P0** | `quet_luoc_do` xuất JSON (loại cấp, cạnh, nguồn fk / tên, số dòng) và chạy trong job đêm; lược đồ đổi thì job báo. Viết test_luoc_do (mục 5), đăng ký run_all ở trạng thái **HONG có danh sách lỗi**, kèm đột biến | 0,5–1 ngày | JSON sinh lại được; test_luoc_do liệt kê đúng các chỗ sai đã biết (mục 5.4) |
| P1 | Tệp khai tay B (YAML: vai trò cạnh, tên loại vi/en/ko, chỉ số × cấp × nguồn, luật 2.4). `KG_TREE` sinh từ A + B. Cờ `la_cuoi` (final_yn), loại trạm máy / người / không, nút HQ ảo | 1–1,5 ngày | KG dựng lại ra cùng cây tổ chức như hiện nay, cộng plant, HQ, loại trạm |
| P2 | Nạp 4 bảng mới (đã thêm vào CORE_TABLES, nạp đêm sau khi deploy). KG thêm cây Ca → Thiết bị → Kho. Tầng 2 phân giải nút bằng KG; phần tử mới trong ngày thì tra API danh mục (luật 6) | 2 ngày | Câu "các máy air leak", "ca 1", "bin X" phân giải được nút mà không dùng danh sách từ |
| P3 | Lượt quét 2 nguồn (kho + API, mọi cấp, luôn nêu cả hai số và mức lệch) | 1,5 ngày | Lượt quét theo line / process / trạm / máy ra cả hai số; nút không máy nói rõ |
| P4 | Bộ tính thời gian ghép (neo ca = cây Ca, trục ngày theo luật 4) + bảng đối chiếu 82 luật. **Gỡ G66 (B99 `dau_ca`)** | 2–2,5 ngày | Đối chiếu khớp 82 luật hoặc có danh sách lệch được chủ SP duyệt; dem_serial dùng bộ tính chung |
| P5 | Khung tầng 1 tham chiếu A + B. Sửa ontology / tools cho test_luoc_do xanh. **Làm lại L3a lô 1–3 theo khung mới** (các nhánh cũ để nguyên, không gộp). Chạy bóng L2b trên prod 1–2 ngày | 2 ngày + 1–2 ngày bóng | test_luoc_do DAT; báo cáo bóng không có lệch nghiêm trọng |
| P6 | L3a bật + eval A/B. Gỡ đường cũ theo lô, có ngày xoá | 2–3 ngày | Eval A/B không hồi quy; bảng gỡ cổng hết dòng mở |

**Tổng: khoảng 11–15 ngày làm việc** (đã gồm 1–2 ngày chạy bóng). Đây là ước lượng; sau mỗi bước sẽ cập nhật lại theo thực tế.

**Các nhánh L3a lô 1–3 của S2** (VIỆC 50): để nguyên, **không gộp**. Ở P5 làm lại theo khung tham chiếu A + B.

## 8. Quyết định của chủ SP (22/10)

| # | Câu hỏi | Quyết định |
|---|---|---|
| 1 | HQ | Nút ảo gom TMS + DJVN, bỏ `*_CLOUD`. Tên "toàn công ty" / "company-wide" / "전사". Luôn kèm số từng nhà máy. Tỉ lệ tính lại từ tử / mẫu |
| 2 | Trạm người | Không có máy + có lượt quét MANUAL. Không máy + không quét = "không có gì" |
| 3 | Tên loại cấp | Đồng ý bảng 2.2 (plant = xưởng, part = bộ phận); chủ SP sửa sau nếu cần |
| 4 | Lượt quét 2 nguồn | Luôn nêu cả hai số + mức lệch. Không phán đạt / không đạt khi chưa có ngưỡng |
| 5 | Trục ngày | Ngày sản xuất 06:00 → 06:00 chỉ cho chỉ số sản xuất (sản lượng, lỗi, dừng máy, OEE, lượt quét). Kho / mua hàng theo ngày lịch. Câu trả lời ghi rõ trục ngày. **Nền đã có từ H59 (18/10)**, lẽ ra S1 phải đọc lại trước khi hỏi |
| 6 | Thứ tự KG | Ca → Thiết bị → Kho |
| a | Nạp bảng | DUYỆT nạp `t_md_work_form`, `t_md_detail_time`, `t_md_stock`, `t_md_zone` |
| b | Phần tử mới trong ngày | Tra danh mục qua API MES; không có thì báo "chưa có trong danh mục tới tối qua" (luật 6) |
| c | L3a lô 1–3 | Để nguyên, làm lại theo khung ở P5, không gộp |
| d | B99 `dau_ca` (đã deploy 16eff9e) | Thay bằng mô hình thời gian ghép ở P4; đã ghi dòng G66 trong bảng gỡ cổng (`_data/bao_cao/B65-5-bang-go-cong.md`) |

**Luật làm việc:** trước khi hỏi chủ SP, luôn đọc lại các quyết định đã chốt trong BACKLOG và `docs/kho-du-lieu-MES.md`.

---
## Phụ lục A — Lược đồ cây danh mục MES (sinh bằng `app.dw.quet_luoc_do`, KHÔNG viết tay)

Nguồn: TMS `TMS_backup_2026-10-21_2200.sql`, DJVN `DJVN_backup_2026-10-21_2200.sql`. Bảng `t_md_*` (TMS): 209, trong đó 104 bảng lịch sử `*_history` (bản sao kiểm toán, không phải cấp, để ngoài cây) → 105 bảng xét. Cạnh cha–con trực tiếp: 109 (fk 106, suy theo tên 3); bỏ 44 cạnh trỏ thẳng tới tổ tiên xa (MES khai khoá tới mọi cấp trên — rút gọn bắc cầu). Gốc cây: 20. Bảng lẻ: 10.
Ký hiệu: `[kho]` = đã nạp vào mes_raw (load_manifest); `(ten)` = quan hệ suy theo tên cột, chưa có FK; `↺` = bảng tự trỏ (cây trong một bảng); `⇈` = có nhiều cha (đồ thị, không phải cây thuần).

### A.1 Các cây (gốc → lá)

- **t_md_contribution_class** — TMS 1 / DJVN 0
  - **t_md_contribution_rate** — cha qua `i_contribution_class_id`; TMS 1 / DJVN 0
    - **t_md_contribution_rate_detail** — cha qua `i_contribution_rate_id`; TMS 1 / DJVN 0
- **t_md_defect_cause_class** — TMS 7 / DJVN 8
  - **t_md_defect_cause_detail [kho]** — cha qua `cause_class_id`; TMS 56 / DJVN 57
    - **t_md_factory_defect_cause_class** — cha qua `defect_cause_id`; ⇈ cha: t_md_defect_cause_detail, t_md_process; TMS 4 / DJVN 4
- **t_md_defect_symptom_class** — TMS 57 / DJVN 119
  - **t_md_defect_symptom_detail [kho]** — cha qua `symptom_class_id`; TMS 378 / DJVN 892
    - **t_md_factory_defect_symptom** — cha qua `factory_detail_id`; ⇈ cha: t_md_defect_symptom_detail, t_md_process; TMS 106 / DJVN 113
- **t_md_document_master_data** — TMS 29 / DJVN 29
  - **t_md_document_version** — cha qua `i_document_master_data_code,i_document_master_data_id`; ⇈ cha: t_md_document_master_data, t_md_material_master; TMS 9 / DJVN 9
- **t_md_employee_info [kho]** — TMS 0 / DJVN 0
  - **t_md_daily_workforce_info [kho]** — cha qua `i_employee_info_code,i_employee_info_id`; ⇈ cha: t_md_employee_info, t_md_process; TMS 5917 / DJVN 2767
- **t_md_environment_parameters** — TMS 2 / DJVN 2
  - **t_md_environment_parameters_detail** — cha qua `environment_parameters_class_id`; TMS 3 / DJVN 3
    - **t_md_factory_environment_parameters** — cha qua `factory_detail_id`; ⇈ cha: t_md_environment_parameters_detail, t_md_equipment_id; TMS 7 / DJVN 7
- **t_md_equipment_group [kho]** — TMS 59 / DJVN 63
  - **t_md_equipment_code [kho]** — cha qua `i_equipment_group_id`; ⇈ cha: t_md_equipment_group, t_md_uom; TMS 285 / DJVN 281
    - **t_md_equipment_id [kho]** — cha qua `i_equipment_code_id`; ⇈ cha: t_md_equipment_code, t_md_work_station; TMS 223 / DJVN 274
      - **t_md_camera_point_mapping** — cha qua `i_camera_id,i_equipment_id_id`; TMS 39 / DJVN 40
      - **t_md_ecn_equipment_changes** — cha qua `equipment_id`; ⇈ cha: t_md_engineering_change_notice, t_md_equipment_id; TMS 0 / DJVN 0
      - **t_md_equipment_bom** — cha qua `i_equipment_id_id`; ⇈ cha: t_md_equipment_id, t_md_material_master; TMS 1 / DJVN 1
      - **t_md_equipment_location** — cha qua `i_equipment_id,i_equipment_target_id`; ⇈ cha: t_md_bin, t_md_equipment_id; TMS 0 / DJVN 0
      - **t_md_factory_environment_parameters** — cha qua `i_equipment_id_id`; ⇈ cha: t_md_environment_parameters_detail, t_md_equipment_id; TMS 7 / DJVN 7
      - **t_md_factory_inspection_item** — cha qua `i_equipment_id`; ⇈ cha: t_md_equipment_id, t_md_inspection_item_detail, t_md_material_master; TMS 5463 / DJVN 8013
      - **t_md_factory_maintenance_item** — cha qua `i_equipment_id_id`; ⇈ cha: t_md_equipment_id, t_md_maintenance_items_detail; TMS 563 / DJVN 495
      - **t_md_maintenance_request_equipment** — cha qua `i_equipment_id_id`; ⇈ cha: t_md_equipment_id, t_md_maintenance_request; TMS 13 / DJVN 9
      - **t_md_mold_model_mapping** — cha qua `i_equipment_id_id`; ⇈ cha: t_md_equipment_id, t_md_material_master; TMS 0 / DJVN 0
      - **t_md_tooling_amortization** — cha qua `i_equipment_id_id`; ⇈ cha: t_md_equipment_id, t_md_material_master; TMS 0 / DJVN 0
- **t_md_exchange_rate** — TMS 7 / DJVN 7
  - **t_md_maintenance_stock** — cha qua `i_exchange_rate_id`; ⇈ cha: t_md_exchange_rate, t_md_maintenance_gr; TMS 56 / DJVN 234
    - **t_md_maintenance_gi** — cha qua `i_maintenance_stock_id`; TMS 33 / DJVN 82
    - **t_md_maintenance_stock_daily_closing** — cha qua `i_maintenance_stock_id` (ten); TMS 0 / DJVN 0
- **t_md_factory [kho]** — TMS 4 / DJVN 3
  - **t_md_plant [kho]** — cha qua `factory_id`; TMS 6 / DJVN 6
    - **t_md_team [kho]** — cha qua `plant_id`; TMS 8 / DJVN 8
      - **t_md_group [kho]** — cha qua `team_id`; TMS 8 / DJVN 8
        - **t_md_part [kho]** — cha qua `group_id`; TMS 19 / DJVN 19
          - **t_md_line [kho]** — cha qua `part_id`; ⇈ cha: t_md_part, t_md_stock; TMS 47 / DJVN 47
            - **t_md_assign_group** — cha qua `i_line_id`; TMS 615 / DJVN 615
            - **t_md_good_receipt_slip_no** — cha qua `i_line_id`; ⇈ cha: t_md_good_receipt_plan, t_md_line; TMS 1912 / DJVN 5701
            - **t_md_process [kho]** — cha qua `line_id`; TMS 263 / DJVN 305
              - **t_md_cycle_time** — cha qua `process_id`; ⇈ cha: t_md_material_master, t_md_process; TMS 57 / DJVN 81
              - **t_md_daily_workforce_info [kho]** — cha qua `process_id` (ten); ⇈ cha: t_md_employee_info, t_md_process; TMS 5917 / DJVN 2767
              - **t_md_factory_defect_cause_class** — cha qua `process_id`; ⇈ cha: t_md_defect_cause_detail, t_md_process; TMS 4 / DJVN 4
              - **t_md_factory_defect_symptom** — cha qua `factory_process_id`; ⇈ cha: t_md_defect_symptom_detail, t_md_process; TMS 106 / DJVN 113
              - **t_md_work_calendar [kho]** — cha qua `process_id`; ⇈ cha: t_md_process, t_md_work_form; TMS 30452 / DJVN 10335
                - **t_md_work_calendar_shift_info** — cha qua `i_work_calendar_id`; TMS 31416 / DJVN 10650
                  - **t_md_work_calendar_detail_time** — cha qua `i_shift_info_id`; TMS 195330 / DJVN 32371
              - **t_md_work_calendar_summary [kho]** — cha qua `process_id`; TMS 80815 / DJVN 31562
              - **t_md_work_station [kho]** — cha qua `process_id`; TMS 255 / DJVN 305
                - **t_md_equipment_id [kho]** — cha qua `i_equipment_workstation_id`; ⇈ cha: t_md_equipment_code, t_md_work_station; TMS 223 / DJVN 274 — *(nhánh con đã liệt kê ở trên)*
            - **t_md_production_order [kho]** — cha qua `line_id`; ⇈ cha: t_md_bom, t_md_line; TMS 3440 / DJVN 8706
              - **t_md_production_gi_plan [kho]** — cha qua `i_prod_order_id`; ⇈ cha: t_md_good_issue_plan, t_md_production_order; TMS 23525 / DJVN 65545
              - **t_md_production_gi_plan_slip** — cha qua `i_prod_order_id`; TMS 3645 / DJVN 3369
              - **t_md_production_gr_plan [kho]** — cha qua `prod_order_id`; ⇈ cha: t_md_good_receipt_plan, t_md_production_order; TMS 3888 / DJVN 10302
            - **t_md_simulation_detail_parameters** — cha qua `i_equipment_line_id`; ⇈ cha: t_md_line, t_md_simulation_general_parameters; TMS 4 / DJVN 4
            - **t_md_tact_time [kho]** — cha qua `i_line_id`; ⇈ cha: t_md_line, t_md_material_master; TMS 301 / DJVN 1141
              - **t_md_tact_time_variant** — cha qua `i_tact_time_id`; TMS 53 / DJVN 4
- **t_md_inspection_item_class** — TMS 649 / DJVN 707
  - **t_md_inspection_item_detail** — cha qua `class_id`; TMS 6577 / DJVN 8226
    - **t_md_factory_inspection_item** — cha qua `factory_inspection_item,inspection_item_id`; ⇈ cha: t_md_equipment_id, t_md_inspection_item_detail, t_md_material_master; TMS 5463 / DJVN 8013
- **t_md_maintenance_items_class** — TMS 28 / DJVN 8
  - **t_md_maintenance_items_detail** — cha qua `i_maintenance_items_class_id`; TMS 237 / DJVN 100
    - **t_md_factory_maintenance_item** — cha qua `factory_detail_id`; ⇈ cha: t_md_equipment_id, t_md_maintenance_items_detail; TMS 563 / DJVN 495
- **t_md_maintenance_request [kho]** — TMS 11 / DJVN 7
  - **t_md_maintenance_request_equipment** — cha qua `i_maintenance_request_id`; ⇈ cha: t_md_equipment_id, t_md_maintenance_request; TMS 13 / DJVN 9
- **t_md_material_group [kho]** — TMS 40 / DJVN 43
  - **t_md_material_master [kho]** — cha qua `i_material_group_id`; ⇈ cha: t_md_material_group, t_md_mrp_controller, t_md_stock, t_md_unit_id, t_md_uom; TMS 5261 / DJVN 7588
    - **t_md_bom [kho]** — cha qua `material_child_code_id,material_parent_code_id`; TMS 697 / DJVN 8598
      - **t_md_ecr** — cha qua `bom_id`; TMS 1538 / DJVN 3365
      - **t_md_flatting_bom [kho]** — cha qua `i_bom_id` (ten); TMS 994 / DJVN 11634
      - **t_md_production_order [kho]** — cha qua `model_id,top_model_id`; ⇈ cha: t_md_bom, t_md_line; TMS 3440 / DJVN 8706 — *(nhánh con đã liệt kê ở trên)*
      - **t_md_shipping_data_input** — cha qua `model_id`; TMS 53 / DJVN 44
    - **t_md_cycle_time** — cha qua `i_material_master_id`; ⇈ cha: t_md_material_master, t_md_process; TMS 57 / DJVN 81
    - **t_md_document_version** — cha qua `i_material_code,i_material_id`; ⇈ cha: t_md_document_master_data, t_md_material_master; TMS 9 / DJVN 9
    - **t_md_engineering_change_request** — cha qua `i_material_master_id`; TMS 0 / DJVN 0
      - **t_md_engineering_change_notice** — cha qua `i_engineering_change_request_id`; TMS 0 / DJVN 0
        - **t_md_ecn_document_changes** — cha qua `ecn_id`; TMS 0 / DJVN 0
        - **t_md_ecn_equipment_changes** — cha qua `ecn_id`; ⇈ cha: t_md_engineering_change_notice, t_md_equipment_id; TMS 0 / DJVN 0
        - **t_md_ecn_inventory_info** — cha qua `ecn_id`; TMS 0 / DJVN 0
      - **t_md_engineering_change_request_item** — cha qua `ecr_id`; TMS 0 / DJVN 0
    - **t_md_equipment_bom** — cha qua `i_material_master_id`; ⇈ cha: t_md_equipment_id, t_md_material_master; TMS 1 / DJVN 1
    - **t_md_factory_inspection_item** — cha qua `i_material_master_id`; ⇈ cha: t_md_equipment_id, t_md_inspection_item_detail, t_md_material_master; TMS 5463 / DJVN 8013
    - **t_md_good_issue_plan [kho]** — cha qua `material_id`; TMS 27750 / DJVN 71346
      - **t_md_production_gi_plan [kho]** — cha qua `i_gi_plan_id`; ⇈ cha: t_md_good_issue_plan, t_md_production_order; TMS 23525 / DJVN 65545
      - **t_md_shipping_gi_plan [kho]** — cha qua `i_gi_plan_id`; ⇈ cha: t_md_good_issue_plan, t_md_purchase_order_detail; TMS 4225 / DJVN 5801
        - **t_md_shipping_gi_plan_slip** — cha qua `i_gi_plan_id`; TMS 3236 / DJVN 4021
    - **t_md_good_receipt_plan [kho]** — cha qua `material_id`; TMS 7806 / DJVN 20320
      - **t_md_good_receipt_slip_no** — cha qua `i_good_receipt_plan_id`; ⇈ cha: t_md_good_receipt_plan, t_md_line; TMS 1912 / DJVN 5701
      - **t_md_production_gr_plan [kho]** — cha qua `i_gr_plan_id`; ⇈ cha: t_md_good_receipt_plan, t_md_production_order; TMS 3888 / DJVN 10302
    - **t_md_maintenance_gr** — cha qua `i_material_id`; ⇈ cha: t_md_bin, t_md_material_master, t_md_purchase_order; TMS 56 / DJVN 234
      - **t_md_maintenance_stock** — cha qua `i_maintenance_gr_id`; ⇈ cha: t_md_exchange_rate, t_md_maintenance_gr; TMS 56 / DJVN 234 — *(nhánh con đã liệt kê ở trên)*
    - **t_md_mold_model_mapping** — cha qua `i_model1_id,i_model2_id`; ⇈ cha: t_md_equipment_id, t_md_material_master; TMS 0 / DJVN 0
    - **t_md_purchase_order_detail [kho]** — cha qua `i_material_master_id`; ⇈ cha: t_md_material_master, t_md_purchase_order; TMS 2794 / DJVN 5885
      - **t_md_purchase_order_convert** — cha qua `i_purchase_order_detail_id`; TMS 7646 / DJVN 5840
      - **t_md_shipping_gi_plan [kho]** — cha qua `i_purchase_order_detail_id`; ⇈ cha: t_md_good_issue_plan, t_md_purchase_order_detail; TMS 4225 / DJVN 5801 — *(nhánh con đã liệt kê ở trên)*
    - **t_md_quotation_record** — cha qua `i_material_master_id`; TMS 1233 / DJVN 3232
    - **t_md_sales_price** — cha qua `i_material_master_id`; TMS 5 / DJVN 12
    - **t_md_supplier_claim_cost** — cha qua `i_material_master_id`; TMS 1 / DJVN 0
    - **t_md_supplier_self_management** — cha qua `i_material_master_id`; TMS 0 / DJVN 0
    - **t_md_tact_time [kho]** — cha qua `i_material_master_id`; ⇈ cha: t_md_line, t_md_material_master; TMS 301 / DJVN 1141 — *(nhánh con đã liệt kê ở trên)*
    - **t_md_tooling_amortization** — cha qua `material_id`; ⇈ cha: t_md_equipment_id, t_md_material_master; TMS 0 / DJVN 0
    - **t_md_variable_registration** — cha qua `material_id`; TMS 50 / DJVN 45
- **t_md_mrp_controller** — TMS 12 / DJVN 12
  - **t_md_material_master [kho]** — cha qua `i_mrp_controller`; ⇈ cha: t_md_material_group, t_md_mrp_controller, t_md_stock, t_md_unit_id, t_md_uom; TMS 5261 / DJVN 7588 — *(nhánh con đã liệt kê ở trên)*
- **t_md_purchase_order [kho]** — TMS 1156 / DJVN 2456
  - **t_md_maintenance_gr** — cha qua `i_purchase_order_id`; ⇈ cha: t_md_bin, t_md_material_master, t_md_purchase_order; TMS 56 / DJVN 234 — *(nhánh con đã liệt kê ở trên)*
  - **t_md_purchase_order_detail [kho]** — cha qua `i_purchase_order_id`; ⇈ cha: t_md_material_master, t_md_purchase_order; TMS 2794 / DJVN 5885 — *(nhánh con đã liệt kê ở trên)*
- **t_md_simulation_general_parameters** — TMS 4 / DJVN 4
  - **t_md_simulation_detail_parameters** — cha qua `i_parameter_general_id`; ⇈ cha: t_md_line, t_md_simulation_general_parameters; TMS 4 / DJVN 4
- **t_md_stock** — TMS 27 / DJVN 36
  - **t_md_line [kho]** — cha qua `i_stock_id`; ⇈ cha: t_md_part, t_md_stock; TMS 47 / DJVN 47 — *(nhánh con đã liệt kê ở trên)*
  - **t_md_material_master [kho]** — cha qua `i_stock_id`; ⇈ cha: t_md_material_group, t_md_mrp_controller, t_md_stock, t_md_unit_id, t_md_uom; TMS 5261 / DJVN 7588 — *(nhánh con đã liệt kê ở trên)*
  - **t_md_zone** — cha qua `i_stock_id`; TMS 33 / DJVN 62
    - **t_md_bin [kho]** — cha qua `i_zone_id`; TMS 169 / DJVN 545
      - **t_md_equipment_location** — cha qua `i_bin_id`; ⇈ cha: t_md_bin, t_md_equipment_id; TMS 0 / DJVN 0
      - **t_md_maintenance_gr** — cha qua `i_bin_id`; ⇈ cha: t_md_bin, t_md_material_master, t_md_purchase_order; TMS 56 / DJVN 234 — *(nhánh con đã liệt kê ở trên)*
- **t_md_unit_id** — TMS 31 / DJVN 32
  - **t_md_material_master [kho]** — cha qua `i_unit_id_id`; ⇈ cha: t_md_material_group, t_md_mrp_controller, t_md_stock, t_md_unit_id, t_md_uom; TMS 5261 / DJVN 7588 — *(nhánh con đã liệt kê ở trên)*
- **t_md_uom [kho]** — TMS 113 / DJVN 129
  - **t_md_equipment_code [kho]** — cha qua `i_unit`; ⇈ cha: t_md_equipment_group, t_md_uom; TMS 285 / DJVN 281 — *(nhánh con đã liệt kê ở trên)*
  - **t_md_material_master [kho]** — cha qua `i_convert_unit,i_main_unit,i_purchase_unit`; ⇈ cha: t_md_material_group, t_md_mrp_controller, t_md_stock, t_md_unit_id, t_md_uom; TMS 5261 / DJVN 7588 — *(nhánh con đã liệt kê ở trên)*
- **t_md_work_form** — TMS 32 / DJVN 32
  - **t_md_shift_info [kho]** — cha qua `i_work_form_id`; TMS 27 / DJVN 12
    - **t_md_detail_time** — cha qua `i_shift_info_id`; TMS 38 / DJVN 27
  - **t_md_work_calendar [kho]** — cha qua `work_form_id`; ⇈ cha: t_md_process, t_md_work_form; TMS 30452 / DJVN 10335 — *(nhánh con đã liệt kê ở trên)*

### A.2 Bảng `t_md_*` không nằm trong cây nào (không cha, không con trong t_md_*)

- t_md_camera_area_layout — TMS 6 / DJVN 8
- t_md_cpk_report_config — TMS 10 / DJVN 10
- t_md_ecn_ecr_change_list — trỏ ra: document_request(approval_id), t_common_code(i_ec_type), t_hr_department(i_hr_department_id), t_partner_code(i_partner_code_id); TMS 3 / DJVN 1
- t_md_factory_configuration — TMS 65 / DJVN 63
- t_md_loss_master [kho] — trỏ ra: t_common_code(classification), t_common_code(loss_cls), t_common_code(loss_type); TMS 51 / DJVN 13
- t_md_period_closing [kho] — TMS 4 / DJVN 8
- t_md_supplier [kho] — TMS 0 / DJVN 0
- t_md_supplier_quality_certificate — trỏ ra: t_partner_code(i_partner_code_id); TMS 1 / DJVN 0
- t_md_time_period — TMS 608 / DJVN 608
- t_md_work_form_summary — trỏ ra: t_common_code(i_code), t_common_code(i_type); TMS 71 / DJVN 107

### A.3 Khoá ra ngoài `t_md_*` (mã chung, đối tác…) của các bảng trong cây

- t_md_assign_group → t_common_code(i_group_code), t_common_code(i_shift_code), t_common_code(i_work_type_code)
- t_md_bom → document_request(approval_id), t_common_code(i_dev_status)
- t_md_contribution_rate_detail → t_hr_department(i_hr_department_id)
- t_md_daily_workforce_info → t_common_code(i_shift), t_hr_department(i_hr_department_id), t_hr_employee(i_hr_employee_id)
- t_md_detail_time → t_common_code(i_code)
- t_md_document_master_data → department(i_department_id,i_department_code)
- t_md_document_version → document_request(i_approval_id), t_common_code(i_approval_status)
- t_md_ecn_document_changes → department(department_id), t_common_code(i_document_update)
- t_md_ecn_equipment_changes → department(department_id), t_common_code(i_type_of_changes_euipment)
- t_md_ecn_inventory_info → t_common_code(i_handling), t_common_code(i_inventory_status), user_table(i_requester_id)
- t_md_ecr → document_request(approval_id), t_common_code(i_dev_status)
- t_md_engineering_change_notice → department(department_id), document_request(approval_id), t_common_code(i_approval_status), t_partner_code(i_partner_code_id)
- t_md_engineering_change_request → department(department_id), document_request(approval_id), t_common_code(i_change_type), t_common_code(i_ppap_level), t_common_code(i_status), t_partner_code(i_partner_code_id), user_table(i_requester_id)
- t_md_equipment_bom → t_common_code(general_code)
- t_md_equipment_code → t_common_code(i_equipment_type), t_partner_code(maker_code_id), t_partner_code(vendor_code_id)
- t_md_equipment_id → t_common_code(i_equipment_status)
- t_md_exchange_rate → document_request(approval_id), t_common_code(i_from_currency), t_common_code(i_status), t_common_code(i_to_currency)
- t_md_factory_defect_cause_class → t_common_code(process_type_code), t_common_code(product_group)
- t_md_factory_defect_symptom → t_common_code(level), t_common_code(process_type_code), t_common_code(product_group)
- t_md_factory_environment_parameters → t_common_code(level)
- t_md_factory_inspection_item → t_common_code(input_type), t_common_code(product_group), t_common_code(special_check)
- t_md_flatting_bom → document_request(approval_id), t_common_code(i_dev_status)
- t_md_good_issue_plan → document_request(approval_id), t_common_code(app_status), t_common_code(gi_status), t_common_code(gi_type), t_common_code(teco)
- t_md_good_receipt_plan → document_request(approval_id), t_common_code(app_status), t_common_code(gr_status), t_common_code(gr_type), t_common_code(teco)
- t_md_good_receipt_slip_no → t_partner_code(i_partner_code_id_id)
- t_md_gr_planning → document_request(approval_id), t_common_code(app_status), t_common_code(gr_status), t_common_code(gr_type), t_partner_code(supplier_id)
- t_md_inspection_item_class → t_common_code(inspection_type)
- t_md_line → t_common_code(process_type), t_common_code(prod_group)
- t_md_maintenance_gi → t_label(i_label_id), t_partner_code(i_partner_code_id), t_pm_result(i_pm_result_id), t_pm_schedule(i_pm_schedule_id)
- t_md_maintenance_gr → t_common_code(i_currency), t_common_code(i_grtype), t_partner_code(i_partner_code_id)
- t_md_maintenance_request → document_request(approval_id), t_common_code(i_app_status), t_common_code(i_evaluate_value), t_common_code(i_pmtype), t_common_code(i_priority), t_common_code(i_request_status), user_table(i_user_id)
- t_md_maintenance_request_equipment → document_request(approval_id), t_common_code(i_app_status), t_common_code(i_evaluate_value), t_common_code(i_request_status)
- t_md_maintenance_stock → t_common_code(i_currency), t_label(i_label_id), t_partner_code(i_partner_code_id)
- t_md_material_master → t_common_code(i_detail_proc), t_common_code(i_dom_exp), t_common_code(i_gi_unit), t_common_code(i_material_type), t_common_code(i_model_code), t_common_code(i_mrp_type), t_common_code(i_price_control), t_common_code(i_prod_type), t_common_code(i_qc_size), t_common_code(i_status), t_tax_rate(i_tax_rate_id)
- t_md_mold_model_mapping → t_common_code(mapping_type)
- t_md_process → t_common_code(name)
- t_md_production_gi_plan_slip → user_table(user_id)
- t_md_production_order → document_request(approval_id), t_common_code(i_apr_status), t_common_code(i_po_type), t_common_code(i_process), t_common_code(i_prod_status), t_common_code(i_teco), t_production_order_operation_status(i_prod_order_operation_status_id)
- t_md_purchase_gr_plan → t_partner_code(supplier_id)
- t_md_purchase_order → document_request(approval_id), t_common_code(i_apr_status), t_common_code(i_incoterm), t_common_code(i_payment), t_common_code(i_purchase_order_class), t_common_code(i_purchase_order_status), t_common_code(i_purchase_order_type), t_hr_employee(i_requester_id), t_partner_code(i_vendor_id), user_table(i_purchaser_id)
- t_md_purchase_order_convert → t_common_code(i_incoterm), t_common_code(i_payment), t_common_code(i_purchase_order_class), t_common_code(i_purchase_order_type), t_hr_employee(i_requester_id), t_partner_code(i_vendor_id), t_tax_rate(i_tax_rate_id), user_table(i_purchaser_id)
- t_md_purchase_order_detail → t_tax_rate(i_tax_rate_id)
- t_md_quotation_record → document_request(approval_id), t_common_code(i_currency), t_common_code(i_incoterm), t_common_code(i_quotation_type), t_common_code(i_status), t_partner_code(i_partner_code_id)
- t_md_sales_price → document_request(approval_id), t_common_code(i_currency), t_common_code(i_distribution_channel), t_common_code(i_incoterm), t_common_code(i_sales_area), t_common_code(i_sales_order_type), t_common_code(i_status), t_partner_code(i_partner_code_id)
- t_md_shift_info → t_common_code(i_code)
- t_md_shipping_gi_plan → t_common_code(biz_object_type), t_common_code(currency), t_partner_code(supplier_id), t_shipping_forecast(i_shipping_forecast_id)
- t_md_shipping_gi_plan_slip → user_table(user_id)
- t_md_simulation_detail_parameters → t_common_code(i_simulation_object)
- t_md_simulation_general_parameters → t_common_code(i_simulation_object)
- t_md_stock → t_common_code(i_stock_type), t_common_code(i_warehouse_type)
- t_md_supplier_claim_cost → t_common_code(i_currency), t_partner_code(i_partner_code_id)
- t_md_supplier_self_management → t_partner_code(i_supplier_id)
- t_md_tact_time → t_common_code(shift)
- t_md_tooling_amortization → t_common_code(i_amortization_type), t_partner_code(i_partner_code_id)
- t_md_variable_registration → t_common_code(data_type)
- t_md_work_calendar_detail_time → t_common_code(i_code)
- t_md_work_calendar_shift_info → t_common_code(i_code)
- t_md_work_calendar_summary → t_common_code(i_group_code), t_common_code(i_shift_code), t_common_code(i_type)
- t_md_work_station → t_common_code(loss_calculation)

### A.4 Khác biệt lược đồ giữa các nhà máy (chỉ `t_md_*`)

- Không khác (cùng bảng, cùng cạnh cha–con).
