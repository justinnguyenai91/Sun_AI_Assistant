# Thiết kế mô hình miền của Sun (bản nháp S1, 22/10/2026, CHỜ CHỦ SP DUYỆT, chưa code)

**Mục tiêu.** Tầng 1 không đoán theo danh sách từ. Mọi câu được hiểu thành ba tham chiếu vào ba danh mục:

> **nút trong cây tổ chức** × **chỉ số trong bảng chỉ số** × **khoảng thời gian dựng từ mô hình thời gian**.

Khung LLM chỉ điền cấu trúc. Tầng 2 tra danh mục để ra giá trị thật. Câu hỏi nằm ngoài danh mục thì câu "chưa hỗ trợ" lấy lý do từ chính danh mục, không do code đoán.

Mọi dữ kiện kèm nguồn file:dòng ở sun/job 1bf3ef3. Những chỗ **[chưa tra số]** là do lệnh đọc kho (`sun_dw`, role `sun_reader`) bị chặn quyền (xem câu hỏi Q5).

---

## 1. Danh mục cây tổ chức

**Cấp:** factory → (plant) → team → group → part → line → process (công đoạn) → workstation (trạm) → tài nguyên ∈ {máy, người, không có}.

**Nguồn có sẵn:**
- `core_10_dim.sql:13-49`: `dim_org` có một dòng cho mỗi trạm, đủ đường lên. Cột: factory, plant_code, team_code, group_code, part_code, line_id/code/name, process_id/code/name, workstation_id/code/name, state.
- `core_10_dim.sql:58-81`: `dim_equipment` gắn máy vào `workstation_id`.
- API trả `workStation.process.line`.

**Thiếu so với cây:**
- Plant/team/group/part chỉ có mã, không có tên.
- MES chỉ có MỘT tên cho mỗi nút (`i_name`), không có vi/en/ko.
- `dim_org` chưa có cờ công đoạn cuối, dù `t_md_process.final_yn` có trong nguồn (kho-du-lieu-MES.md:270).
- Mã không duy nhất: TMS có 19 dòng line nhưng chỉ 18 mã; mã process chỉ duy nhất trong phạm vi một line (core_10:7; kho-du-lieu-MES.md:53-57).

**Thiết kế:**
- **Nút** = {cấp, id, mã, tên MES, cha_id, nhà máy, trạng thái, `la_cuoi` (process/trạm thuộc công đoạn final_yn=Y), loại tài nguyên}.
- Danh mục dựng hằng đêm trong job_dem (sau build_core) từ `dim_org` + `dim_equipment`. Trong ngày, nút lạ thì tra API danh mục.
- **Từ vựng của CẤP** khai một lần trong ontology, 9 cấp × vi/en/ko. Ví dụ: line/라인; công đoạn/process/공정; trạm/workstation/작업장·스테이션; máy/thiết bị/machine/equipment/설비·장비. Đây là tên của cấp, một tập đóng thuộc miền, không phải danh sách từ để chữa từng câu.
- **Tên NÚT** lấy từ danh mục (mã + tên MES). Tên gọi riêng của người dùng đi qua `ten_goi.yaml` đã duyệt (B07b, 89 tên, hiện chưa có cấp trạm), mở rộng ra mọi cấp.
- **Phân giải:**
  - khung ghi {cấp nếu câu có nói, chuỗi nguyên văn}; tầng 2 tra danh mục, ra nút;
  - mã trùng thì phân giải theo đường cha (line + process). Vẫn còn nhiều nút thì hỏi lại, dùng cơ chế B07b;
  - thuộc tính "final", "cuối", "최종" ánh xạ sang `la_cuoi` qua từ vựng cấp. Ví dụ "trạm final của CA01" = trạm thuộc công đoạn `final_yn=Y` của line CA01 (loại tài nguyên: không có máy).
- **Gỡ khi bật:**
  - `ontology.khung.doi_tuong_loai` đang ghi `tram: equipment` (SAI) và `cong_doan: null` (ontology.yaml:1038);
  - `_DS_MAY_RE` (tool_selector.py);
  - 3 chiều rời `line` / `processType` / `equipment`, thay bằng cấp của cây.

## 2. Bảng chỉ số × cấp × nguồn

Mỗi chỉ số khai các thông tin sau:
- **cấp thấp nhất đo được**;
- **cấp lọc được khi gọi API**;
- **nguồn kho / nguồn API**;
- **cách gộp lên cấp cha**: chỉ số đếm thì cộng; chỉ số tỉ lệ (OEE…) thì tính lại từ tử số và mẫu số.

| Chỉ số | Cấp thấp nhất (kho) | Cấp lọc API | Nguồn kho / API |
|---|---|---|---|
| Sản lượng | trạm (`fact_production_scan`, core_20:59) | process (`production-result`: plant…processPks; mỗi dòng có trạm) | fact_production_scan / productionOrder, production-result |
| **Lượt quét / serial, nguồn 1: sản lượng** | trạm | process, rồi lọc trạm phía Sun | **kho hiện chỉ có lượt quét final** (`final_yn='Y'`, kho-du-lieu:264) → cần bảng lượt quét MỌI công đoạn / production-result không có finalYn |
| **Lượt quét / serial, nguồn 2: equipment raw data** | máy × serial (`eq.thong_so`, kho-du-lieu:444) | máy (`equipment-raw-data/search-v2` PP04070202, equipCode) | **chưa có đường nào dùng** (`chua_co_cong_cu.thong_so_may`, ontology:996) |
| Lỗi | trạm (core_30:61) | process (`process-defect` PP03020304) | fact_defect / API |
| Dừng máy / dừng line | máy (`fact_loss_time` scope=machine) / trạm | máy (equipCode) / process | fact_loss_time / API |
| OEE | line × ngày (core_98:157) | — (Sun tự tính từ 6 API) | facts_daily_line_oee / oee_service |
| Bảo trì | máy | — | fact_maintenance |
| Nhân lực | line | — | fact_line_workforce |

**Luật lượt quét (chủ SP):**
- Có 2 nguồn, đếm DISTINCT serial.
- Đếm được ở mọi cấp: line, process, trạm, máy.
- Nguồn 2 chỉ có ở nút có máy; gộp lên trạm/process/line theo cây.
- Trạm không có máy (ví dụ trạm final) chỉ có nguồn 1, câu trả lời nói rõ điều này.
- Trả cả hai số; lệch thì nêu cả hai và mức lệch.
- **Không bao giờ** trả lượt quét bằng lỗi / OEE / dừng máy.

**Chọn nguồn theo kỳ:**
- Mỗi nguồn khai "có dữ liệu tới thời điểm T": kho raw data ≈ 22:00 hôm qua; fact = kỳ đã đóng (luật hiện nay theo tháng, tools.yaml:135).
- Kỳ hỏi ≤ T thì dùng kho; > T thì dùng API; cắt ngang T thì ghép hai phần và nêu ranh giới.
- Một luật chung cho mọi chỉ số, thay cho luật riêng của từng công cụ.

**Hỏi chỉ số ở cấp thấp hơn cấp đo được** (ví dụ OEE của trạm): câu "chưa hỗ trợ" SINH TỪ BẢNG, nêu chỉ số đó đo tới cấp nào. Bước đầu đã có ở B105 (`chan_doan` / `khong_khop`).

**Vị trí:** một tệp danh mục chỉ số trong ontology. tools.yaml/templates chỉ tham chiếu, không khai lại.

## 3. Mô hình thời gian ghép

**Hiện trạng:**
- 82 luật liệt kê theo cách nói (time_expressions.yaml, 1209 dòng; parser 2349 dòng; 52 commit).
- Giờ và buổi nằm ở các khối riêng; ca không có luật nào.
- Ít nhất 7 nơi khác tự hiểu thời gian:
  - `tool_selector:774` ghi đè from/to;
  - khung LLM;
  - `dem_serial_service` với `dau_ca` / 06:00;
  - `lich_ca`;
  - `gio_vn`;
  - `tra_kho.thang_dong`;
  - `oee_service` lùi ca đêm.

**Thiết kế: một biểu thức thời gian = Khoảng(đầu, cuối)**
- **Mốc** = neo + dịch + độ hạt + cạnh (đầu/cuối).
  - Neo ∈ {bây giờ, ngày, ca, buổi, tuần, tháng, quý, năm, ngày cụ thể}.
  - Dịch: ±N đơn vị.
  - Độ hạt: giờ / ca / ngày / tuần / tháng / quý / năm.
- **Toán tử khoảng:**
  - từ…đến;
  - từ… (đến nay);
  - trước / sau;
  - N kỳ gần nhất;
  - từ đầu kỳ đến nay;
  - liệt kê.
- **"giờ", "nay", "tới giờ"** = cạnh cuối mở, bằng bây giờ.
- **Buổi và ca theo lịch MES**, không dùng giờ cứng:
  - "sáng" = đầu ca đầu tiên của ngày theo `/work-calendar` hoặc `fact_work_calendar`;
  - "sáng giờ" / "từ sáng tới giờ" = [đầu ca đầu tiên hôm nay, bây giờ];
  - không có lịch thì lùi về 06:00 và nói rõ đã lùi.
- **Ngày sản xuất** 06:00→06:00 (`lich_ca.GIO_DAU_NGAY_SX`) dùng chung cho mọi chỉ số.
- **Phân công:**
  - khung LLM chỉ điền cây biểu thức (cấu trúc), không tự tính ngày;
  - MỘT bộ tính duy nhất (dùng `lich_ca` + `gio_vn`) ra from/to;
  - cả 7 nơi kể trên chuyển sang gọi bộ tính này. `dau_ca` của B99 bị thay.
- **Hỏi lại:** 7 luật hỏi lại hiện có (tuần mơ hồ, tháng không hợp lệ…) trở thành điều kiện hỏi lại của mô hình.
- **Lộ trình gỡ 82 luật:** trong lúc chạy bóng, 82 luật dùng làm bộ đối chiếu. Bảng đối chiếu luật → biểu thức ghép đủ mới gỡ.

## 4. Khung tầng 1 tham chiếu 3 danh mục

**Khung** = {
- `doi_tuong`: [{cấp?, nguyên văn}] → nút;
- `chi_so`: khoá trong bảng chỉ số;
- `thoi_gian`: cây biểu thức;
- `hien_thi`;
- `chua_hieu`

}.

**Kiểm hợp lệ** chạy trên các danh mục, không đọc lại câu gốc:
- nút có tồn tại không;
- chỉ số có đo được ở cấp đó không;
- thời gian có đủ không.

Kiểm không qua thì hỏi lại, hoặc trả "chưa hỗ trợ" kèm lý do lấy từ danh mục.

Chủ SP đã chốt: "tình hình sao?" là thiếu chỉ số → hỏi lại muốn xem chỉ số nào, giữ kỳ "hôm nay đến giờ".

## 5. Cách chấm

Tester **sinh câu từ danh mục**, không sinh từ câu eval hỏng:
- mọi cấp × mọi chỉ số × các dạng biểu thức thời gian × vi/en/ko;
- cộng thêm các nút thật lấy mẫu từ danh mục.

Đo: % phân giải đúng nút, % đúng chỉ số / cấp / nguồn, % khoảng thời gian đúng. Mỗi việc báo độ phủ, không báo "số ca đạt".

## 6. Thứ tự làm (sau khi chủ SP duyệt)

| Bước | Nội dung | Ghi chú |
|---|---|---|
| P1 | Danh mục cây: thêm `la_cuoi`, loại tài nguyên; job đêm xuất danh mục; từ vựng 9 cấp × 3 ngôn ngữ; tầng 2 phân giải nút | tầng 2 + kho |
| P2 | Bảng chỉ số × cấp × nguồn + luật nguồn theo kỳ; câu "chưa hỗ trợ" sinh từ bảng (nối với B105) | ontology |
| P3 | Lượt quét 2 nguồn: lượt quét mọi công đoạn (kho + API) và đường equipment raw data (kho `eq.thong_so` + API PP04070202) | tầng 4 |
| P4 | Bộ tính thời gian ghép + bảng đối chiếu 82 luật; chuyển 7 nơi sang gọi bộ tính | tầng 1–2 |
| P5 | Khung tham chiếu 3 danh mục; **chạy bóng L2b trên prod 1–2 ngày** (`HIEU_CAU_KHUNG=bong`) | |
| P6 | L3a bật + eval A/B; gỡ dần theo lô (ngày xoá đường cũ ghi trước) | |

P1, P2 và P4 làm song song được. P3 cần P1.

## 7. Câu hỏi cho chủ SP

1. Kho có cấp **plant** (`plant_code`) giữa factory và team. Có đưa plant vào cây không?
2. Trạm "**người**" nhận biết bằng dữ liệu nào? Đề xuất: trạm không có máy nhưng có lượt quét MANUAL.
3. MES chỉ có một tên cho mỗi nút. Tên gọi tiếng Việt/Hàn của người dùng sẽ đi qua `ten_goi` đã duyệt. Chủ SP đồng ý cách này không?
4. Lượt quét 2 nguồn lệch nhau: nêu ở mọi mức lệch, hay chỉ khi vượt một ngưỡng?
5. Cho phép S1/S2 **đọc kho** `sun_dw` qua role chỉ đọc `sun_reader` (`docker exec -i sun_dw psql -U sun_reader -d sun_core`, như `dw/bat_thuong.py:92`) để đếm nút mỗi cấp và kiểm trạm final của CA01? Lệnh này đang bị chặn quyền.
6. "Hôm nay" theo **ngày sản xuất** (06:00→06:00) cho mọi chỉ số. Đúng không?
