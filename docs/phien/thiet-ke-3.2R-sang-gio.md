# Thiết kế 3.2-R "sáng giờ" — sửa tận gốc 4 tầng

S2 (Opus), 01/11/2026 10:52 VN. Lệnh từ giám sát (sau phán quyết của chủ SP: "sửa TẬN GỐC, không đánh đổi để deploy"). Thay cho hướng bật cờ YAML `bo_nhan_cau_yaml` trên nhánh sun/HF-SANG-GIO (hướng đó đã dừng; nhánh giữ lại để tham khảo).
Tài liệu gốc: `docs/phien/thiet-ke-3.2-kieu-thoi-gian.md` (tập kiểu, Q1/Q2 chủ SP đã chốt). Tài liệu này chỉ ghi phần **mới** của 3.2-R.

## 0. Bằng chứng (đo thật 01/11, gpt-oss-120b, cờ bật, khoảng 30 lượt Groq)

| Thử | "sáng giờ sản lượng TMS thế nào ?" | 4 câu kiểu trong ngày | Ghi chú |
|---|---|---|---|
| Prompt khung hiện tại (prod bật cờ) | `{"kind":"data","tool":"san_luong","args":{},"missing":["factory"]}`, **không có khung** | 0/4 có `thoi_gian` | `finish_reason=stop`, 55 token: model bỏ qua toàn bộ trường tuỳ chọn |
| Thêm câu "BẮT BUỘC có khung" | có khung, không có `thoi_gian` | 0/4 | |
| Thêm ví dụ thời gian vào prompt khung | có `thoi_gian` | 3/4 | kèm lỗi: `"trong_ngày"` (có dấu), tự bịa `hien_thi`/`sap_xep`/`chieu`, tool `tms_error` |
| `thoi_gian` bắt buộc ở cấp ngoài cùng, cùng prompt | 7/8 có trường | đúng 4/8 | `ket_thuc` sai, `"bay_giờ"`, tháng 10/2026 → ky_lich |
| **Lời gọi RIÊNG, prompt ngắn (1,7k ký tự) sinh từ ontology + ví dụ** | đúng | **4/4** | đúng 8/10 câu vi/en/ko; 2 câu sai: "ca đêm qua" → ky_lich (đúng là `ca`), "hôm qua từ sáng tới chiều" → ky_lich ngày trước |

Kết luận tầng 1: prompt chọn công cụ dài 7,8k ký tự, gánh hơn 15 trường khung tuỳ chọn, nên model ở `reasoning_effort=low` không sinh trường thời gian một cách tin cậy. Thêm chữ vào prompt đó chỉ là vá, còn làm hỏng các trường khác. Gốc rễ là **trộn việc hiểu thời gian vào lời gọi định tuyến**. Hướng sửa: tách thành một lời gọi riêng, chạy song song.

## 1. Tầng 1 — lời gọi `understand_time` riêng

- **Gọi:** `app/planner/time_understanding.py` (file mới, tên tiếng Anh), hàm `async understand_time(text, locale) -> dict`. Dùng cùng model, cùng `groq_keys.chat_async`, `temperature 0`, `reasoning_effort low`, `max_tokens 400`, `response_format json_object`. Không thêm công nghệ nào.
- **Chạy song song** với `goi_tool_select` bằng `asyncio.gather` ở chỗ đang gọi `goi_tool_select` (app.py), nên không cộng độ trễ. Lời gọi này chỉ chạy khi `HIEU_CAU_THOI_GIAN != tat`.
- **Tách cờ:** thời gian KHÔNG còn phụ thuộc `HIEU_CAU_KHUNG`. Hôm nay khối thời gian chỉ vào prompt khi cờ khung bật. Thử nghiệm cho thấy bật khung làm hỏng chọn công cụ (`tms_error`, `<ten>`), nên 3.2-R phải bật được **chỉ cờ thời gian**. Khi `HIEU_CAU_THOI_GIAN` bật, khối `_khoi_thoi_gian_prompt` bị gỡ khỏi prompt chọn công cụ. Khi cả hai cờ tắt, prompt và cache key của tool_select phải **y hệt từng byte** như cũ (giữ bất biến cũ).
- **Prompt sinh 100% từ ontology:**
  - Dùng bảng `khung.thoi_gian_kieu` như `_khoi_thoi_gian_prompt` hiện có.
  - Thêm khoá mới `examples` cho từng kiểu trong ontology: danh sách `{text, frame}`, vi/en/ko. Mỗi kiểu có ít nhất 1 ví dụ cho mỗi ngôn ngữ.
  - Bắt buộc có ví dụ cho `ca` ("ca đêm qua") và `trong_ngay` với `ngay.vi_tri=truoc`. Đây là 2 câu sai đã đo.
  - Không ghi cứng câu ví dụ trong `.py`.
  - Câu trong `examples` KHÔNG được trùng câu nào trong bộ 120 câu (tránh học thuộc). Test kiểm điều này.
- **Kiểm đầu ra (tất định, trong `hieu_cau.kiem_khung_thoi_gian` hiện có, mở rộng):**
  1. Nhận cả dạng có vỏ `{"thoi_gian":{…}}` lẫn dạng trần `{…}` (đã đo: model đôi khi bỏ vỏ).
  2. Giá trị liệt kê (`kieu`, `bat_dau`, `ket_thuc`, `don_vi`, `vi_tri`) được chuẩn hoá NFKD, bỏ dấu, thường hoá, **chỉ trên giá trị liệt kê**, rồi so với tập trong ontology. Không chuẩn hoá chữ người dùng. Đây không phải regex đọc câu (luật 2): chỉ đưa khoá ASCII về đúng dạng.
  3. Giá trị nằm ngoài tập → `kieu=khong_ro`.
  4. Mọi `*_nguyen_van` phải là chuỗi con của câu (`_la_chuoi_con` hiện có). Sai → `khong_ro`.
  5. Có chữ số nằm ngoài `*_nguyen_van` → `khong_ro` (luật cũ của 3.2).
- **Cache:** khoá `timeu:` + hash(câu, locale, phiên bản prompt). Kết quả chỉ chứa ký hiệu (`dau_ca`, `bay_gio`, `nay`), không chứa ngày, nên không phụ thuộc hôm nay. Kết quả lỗi thì không lưu cache.
- **Lỗi gọi** (429, timeout, JSON hỏng) → `{"loi": ma}`. Khi đó tầng 2 rơi về đường cũ `time_expressions.find` (dự phòng đúng luật 2: chỉ khi LLM lỗi). Có đếm và log mã lỗi, không in câu.

## 2. Tầng 2 → cổng hỏi lại đọc kết quả tầng 2

- **Hôm nay:** `app._needs_period_question` chỉ hỏi `_has_period(t)`, tức `time_expressions.find`, nên câu "sáng giờ" (find không ra) bị hỏi lại hoặc ra menu, dù tầng 2 đã có mốc.
- **Sửa:** `_needs_period_question` nhận thêm `time_result` (kết quả `doi_moc` mà selector gắn vào plan, xem mục 3):
  1. `time_result` là mốc hợp lệ → **không hỏi lại**.
  2. `time_result` là `HoiLai(ly_do)` của kieu_thoi_gian → hỏi lại **đúng câu của lý do đó**, lấy từ khung_tra_loi vi/en/ko. Ví dụ: `gio_la` → "chiều là mấy giờ?", `khung_dao`, `ca_chua_co_lich`. Không dùng câu hỏi kỳ chung chung.
  3. `kieu=khong_co` → luồng cũ giữ nguyên (kế thừa kỳ của ngữ cảnh, nếu không có thì hỏi lại; luật 6).
  4. `kieu=khong_ro` → hỏi lại kèm cụm `nguyen_van` model đã chép, nếu có.
  5. Tầng 1 lỗi (mục 1) → luồng cũ `find` giữ nguyên.
- `find()` vẫn còn ở cổng, nhưng chỉ trong nhánh 5 (dự phòng). Test đột biến: xoá nhánh 1 thì bộ chấp nhận phải đỏ.

## 3. Giữ HH:MM ở tool_selector (dòng 942 trên main)

- **Hôm nay:** `args["from"], args["to"] = str(moc_bat["from"])[:10], str(moc_bat["to"])[:10]` vứt `gio_tu`/`gio_den`/`do_chi_tiet`/`nguon`.
- **Hợp đồng mới** (khoá tiếng Anh, luật 10): `args["time_window"]`, chỉ có khi `do_chi_tiet` bắt đầu bằng `trong_ngay` hoặc `ca`:
  ```
  {"start": "dau_ca" | "<YYYY-MM-DDTHH:MM+07:00>",
   "end":   "bay_gio" | "het_ca" | "<YYYY-MM-DDTHH:MM+07:00>",
   "day":   "<YYYY-MM-DD>", "detail": "<do_chi_tiet>", "phrase": "<nguyen_van>"}
  ```
  - `from`/`to` vẫn là ngày như cũ, để mọi công cụ theo ngày chạy y hệt.
  - **`dau_ca` GIỮ NGUYÊN KÝ HIỆU:** selector không có lịch ca, và gọi `doi_moc(lich=None)` hôm nay ra mặc định 06:00, tức sai giờ thật. Công cụ mới giải `dau_ca` bằng lịch MES (mục 4).
  - `bay_gio` cũng giữ ký hiệu, để plan_cache không đóng băng giờ.
- `planner.py` (khoảng dòng 1587, chuẩn hoá from/to) và mọi chỗ chép args phải **chuyển `time_window` nguyên vẹn**. Test: plan đi hết planner vẫn còn `time_window` byte-y-hệt.
- Selector gắn `plan["time_result"] = moc_bat | {"hoi_lai": ly_do}` cho cổng ở mục 2.

## 4. Công cụ sản lượng trong ngày — NGUỒN SỐ

- **Nguồn số trong ngày** (chỉ MES API sống, không dùng kho: ngày đang mở — memory mes-live-stays, luật 4):
  - **Đầu ca:** `/work-calendar/search` qua `lich_ca` / `svc.lich_hom_nay`. Áp `dem_serial_service.moc_tu_sang`: ca có giờ bắt đầu sớm nhất trong **ngày lịch** hôm nay (khoá `dau_ca_ngay_lich`), theo luật gắn ca của chủ SP 31/10 (4.5).
    - Lịch lỗi → 06:00 lấy từ cấu hình, câu trả lời ghi rõ "không đọc được lịch ca".
    - Chưa tới đầu ca → `KhongThay chua_vao_ca`, không gọi MES quét.
  - **Số thực tế:** `/production-result/details/search` (ScreenId PP01010101, `displayType=actual`, `finalYn=Y`, `reflect=Y`). Đây đúng là nguồn `actual_qty` của OEE B08d và của kho `fact_production_scan`, nên số trong ngày và số cả ngày cùng một định nghĩa.
    - Lọc từng dòng theo `productionTime` (MES ghi UTC, đổi giờ VN bằng `_gio_vn` hiện có) trong `[đầu ca, bây giờ)`.
    - Cộng `serialQty`.
    - Gọi `from = ngày − 1` khi đầu ca trước 06:00 (giống `dem_serial`).
  - **Chia nhỏ** `group_by` line/model: theo `lineCode` / model của dòng quét. Các chiều khác (shift, process, month, date) → hỏi lại "trong ngày chỉ tách theo line/model" (không đoán).
  - **Kế hoạch:** `planQty` của productionOrder theo `planDate` là số **cả ngày**. Không chia theo giờ. Mặc định chỉ hiện "kế hoạch cả ngày X", **không tính tỷ lệ đạt trong ngày** (xem Q-R2).
- **Mã:**
  - Thêm `app/adapters/production_intraday.py` (tên tiếng Anh). Hàm thuần `sum_window(rows, t0, t1, group_by)` lo phần tính số; hàm `run(plan)` lo gọi MES.
  - Dùng lại `dem_serial_service.giai_khung` (đã dùng chung cho 3.2 G1), không viết bộ giải khung thứ hai.
  - `san_luong` rẽ vào đây khi và chỉ khi `args.time_window` có mặt và `day == hôm nay`.
  - Có `time_window` mà khác hôm nay → giải bằng `giai_khung`. Hôm nay hàm này nêu `_hoi_nhieu_ngay` khi khác ngày, nên ngày trước có giờ ("hôm qua 8h–12h") cần đọc lịch ngày đó: `lich` theo ngày (`_lich_ngay`). Giữ trong phạm vi 3.2-R vì bộ 120 câu có loại này.
  - Mọi lỗi giữ đúng các luật hiện có: token hỏng nổi lên; MES 5xx → câu báo lỗi, **không số**; dữ liệu bị cắt (`truncated`) → ghi rõ.
- **Câu trả lời** (khung_tra_loi vi/en/ko, khoá mới tiếng Anh, ví dụ `pi_window_calendar`):
  - "Từ đầu ca HH:MM (theo lịch ca MES[ — <tên ca>]) đến HH:MM: …"
  - "Từ 06:00 (mặc định — không đọc được lịch ca) đến HH:MM: …"
  - Dòng cuối: "Số lấy lúc HH:MM, ca còn đang chạy."
  - Số trong câu chỉ in lại số từ `sum_window` (luật 5).
- **Kiểm chéo bắt buộc trong test:** với fixture phát lại, `sum_window` của `[00:00, 24:00)` ngày D bằng tổng `actual_qty` theo `actualDate=D` mà OEE B08d tính trên cùng dữ liệu, sau khi trừ các dòng 00:00–06:00 thuộc ngày SX trước. Lệch → test đỏ. Đây là chỗ bảo đảm "một định nghĩa sản lượng".

## 5. Tiêu chí nghiệm thu

**A. Bộ chấp nhận viết trước (Sonnet, D2, tầng 1, không tốn quota)** — đỏ trên main, xanh khi xong:
1. Prompt `understand_time` sinh từ ontology. Thêm hoặc bớt một ví dụ trong yaml thì prompt đổi theo. Không có câu ví dụ nào nằm trong `.py` hay trùng bộ 120 câu.
2. Bộ kiểm đầu ra: dạng trần, `trong_ngày`/`bay_giờ` được chuẩn hoá, giá trị lạ → `khong_ro`, nguyen_van không phải chuỗi con → `khong_ro`.
3. Cờ: chỉ bật `HIEU_CAU_THOI_GIAN` thì prompt tool_select không có khối khung. Cả hai cờ tắt → prompt và cache key y hệt từng byte (bất biến cũ).
4. Selector + planner: `time_window` đi qua nguyên vẹn; `dau_ca`/`bay_gio` còn là ký hiệu; `from`/`to` vẫn là ngày.
5. Cổng: mốc hợp lệ → không hỏi; `HoiLai(gio_la)` → đúng câu đó (vi/en/ko); tầng 1 lỗi → luồng find cũ.
6. Công cụ trong ngày, với MES giả phát lại:
   - lịch ca 05:00 / 06:00 / lỗi lịch / chưa vào ca;
   - dòng quét 05:59 / 06:00 / bây giờ (biên nửa mở);
   - MANUAL `serialQty > 1` được cộng;
   - `finalYn=N` bị loại;
   - MES 5xx → không số;
   - bị cắt → ghi rõ;
   - group_by line;
   - kiểm chéo cả ngày == B08d;
   - câu vi/en/ko.
7. Đột biến (mỗi cái phải làm bộ A đỏ):
   - cắt `[:10]` trở lại;
   - cổng chỉ đọc find;
   - ghi cứng 06:00 thay lịch;
   - lọc theo `actualDate` thay `productionTime`;
   - bỏ tách cờ.
8. Ba câu thật của chủ SP là ca bắt buộc, ở dạng đã ẩn danh trong bộ chấp nhận:
   - "sáng giờ sản lượng TMS thế nào ?" (#1945);
   - "sáng sớm tới giờ";
   - "Từ 6h sáng tới giờ".

   Hai câu sau là ca PHAI_CO có sẵn trong bộ 120 câu. S2 suy ra đó là 2 câu thật còn lại; giám sát cần xác nhận hoặc thay.

   Fixture chat thật KHÔNG chuyển sang vùng Muse.

**B. Chạy THẬT end-to-end, cờ `HIEU_CAU_THOI_GIAN=bat` (chờ chủ SP duyệt quota)** — container tạm 19100, không deploy:
1. Ba câu thật đi qua `/analyze`:
   - câu trả lời có "từ đầu ca HH:MM đến HH:MM", **không menu, không hỏi lại**;
   - số khớp với script độc lập gọi đúng endpoint MES đó và tự cộng (MES gọi hẹp: 1 nhà máy, 1 ngày);
   - mỗi câu chạy một lần TMS và một lần DJVN.
2. Bộ 120 câu qua `understand_time` → tầng 2 → so với `ket_qua` mong đợi:
   - **đúng ≥ 95% mỗi ngôn ngữ**;
   - **0 câu sai lặng**, tức mốc khác mong đợi mà không hỏi lại. Câu mong đợi `hoi_lai` mà Sun hỏi lại thì tính đúng.
   - Chi phí ước tính: 120 × ~1k token. Chưa chạy.
3. Phép đo 3.3 làm lại (mục 6) cho thấy `hong_moi = 0`.

**Deploy** chỉ khi A xanh, B đạt, eval đạt và lô được chấm TẬN GỐC (luật 7). Bật cờ trên prod là quyết định của chủ SP.

## 6. Phép đo 3.3 làm lại

- **Hôm nay:** chạy bóng chỉ đếm `khop/lech/chi_mot_ben_co` giữa khung và `find`, tức đo **giống nhau**, không đo **đúng**. Khi `find` sai thì "khớp" vẫn là sai.
- **Mới:** `L0 --chay` hai lượt trên cùng bộ câu L0 (115 câu) cộng bộ 120 câu thời gian:
  - lượt **cờ tắt** (prod hôm nay);
  - lượt **cờ bật** (`HIEU_CAU_THOI_GIAN=bat`).

  Mỗi câu được chấm theo mốc mong đợi (L0 có `expected`; bộ 120 có `ket_qua`/`hoi_lai`) thành `dung | sai | hoi_lai_dung | hoi_lai_thua`.
- **Báo cáo:** `dung_tat`, `dung_bat`, `sua_dung` (sai → đúng), `hong_moi` (đúng → sai), `hoi_lai_thua` (mỗi lượt).
- **Cổng:** `hong_moi = 0`, `dung_bat ≥ dung_tat`, `hoi_lai_thua_bat ≤ hoi_lai_thua_tat`.
- `khop/lech` cũ giữ làm chẩn đoán, không còn là cổng.
- **Chi phí:** khoảng 235 câu × 2 lượt. Chờ chủ SP duyệt quota cùng mục 5B.

## 7. Chia gói

- **MUSE-32R-a** (tầng 1+2+3: `time_understanding.py`, `hieu_cau`, `tool_selector`, `planner`, `app.py` cổng, ontology `examples`) và **MUSE-32R-b** (tầng 4: `production_intraday.py`, nhánh `san_luong`, khung_tra_loi) có thể chạy **song song** vì hợp đồng `args.time_window` đã chốt ở mục 3.
  - Gói b test bằng plan dựng tay có `time_window`.
  - Gộp a+b → chạy bộ A → đủ điều kiện mục 5B.
- **Làn:** giám sát giao M1. Memory S2 ghi "M1 chỉ chủ SP dùng từ 31/10 14:20; Sun dùng M2+M3", nên cần giám sát xác nhận M1. Nếu không được dùng M1: a → M2, b → M3.

## 8. Câu hỏi cho chủ SP

- **Q-R1 — "đầu ca" cấp nhà máy.** Câu hỏi cả nhà máy ("sáng giờ TMS") lấy giờ bắt đầu **sớm nhất của mọi line** hôm nay theo lịch MES (đang là cách `moc_tu_sang` làm). Câu có line cụ thể thì lấy lịch của line đó. Đề xuất: giữ như vậy.
- **Q-R2 — kế hoạch trong ngày.** Kế hoạch MES chỉ có theo ngày. Đề xuất: chỉ hiện "kế hoạch cả ngày X", **không** tính % đạt trong ngày, không chia kế hoạch theo giờ (chia theo giờ là số do Sun tự đặt, trái luật 5).
- **Q-R3 — chi phí.** Mỗi câu hỏi dữ liệu thêm một lượt Groq ngắn (khoảng 800 token vào, 150 token ra, có cache theo câu). Đề xuất: chấp nhận, vì đây là cách duy nhất đo được đạt mức tin cậy; nhồi vào prompt chọn công cụ chỉ đạt 0–4/8 và làm hỏng chọn công cụ.

## 9. Ngoài phạm vi (ghi vào de-xuat-xu-ly-sau nếu cần)

- Bật `HIEU_CAU_KHUNG` làm hỏng chọn công cụ (`tms_error`, `<ten>`) trên gpt-oss-120b. Đây là vấn đề của 3.3 / khung, không phải của 3.2-R, và 3.2-R không bật cờ đó.
- Model trả `"missing":["factory"]` cả khi câu có "TMS" (chép từ mẫu trong prompt). Đã có code tất định bù (`_ten_nha_may_trong`), không đổi.
