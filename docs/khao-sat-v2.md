# Khảo sát v2 — đặc tả (B50)

Chủ sản phẩm giao 30/09/2026. Phiên giám sát làm, 113 không đụng các file khảo sát tới khi B50 xong.
Tài liệu này là **hợp đồng chung** giữa backend (`Khaosat/`) và giao diện (`Frontend/src/khaosat/`).

## 0. Vì sao làm lại

Kết quả vòng 1 (2 người, đều IT/MES Admin × Manager) cho thấy bộ câu v1 không dùng được để đo:

- Câu `need3` "Anh/chị có cần hỏi Sun câu này không?" hiểu hai nghĩa. Chủ SP chọn GD-01/02/06 vào **top 3 quan trọng nhất** nhưng cũng chấm chính 3 câu đó **"Không cần"**.
- Không câu nào ra **con số**: "Dưới 15 phút / 15–30 phút", "Rất cần / Có thì tốt" không làm được mốc.
- IT/MES Admin bị hỏi 6 câu của Giám đốc, chấm "Không cần" cả 6.
- Góp ý chữ: *"trả lời lan man, không đúng trọng tâm"*, *"tại sao số ở các màn hình không khớp nhau?"*.

## 1. Mục tiêu v2

1. **Mọi câu ra số** (phút, lần, %, điểm) — báo cáo tính được trung vị / trung bình.
2. **Mốc (milestone)**: số hiện trạng = **M0 (mốc nền)**; người dùng đặt **ngưỡng chấp nhận** và **thứ tự năng lực** → mốc M1…M6 của Sun có chỉ tiêu đo được.
3. **Theo sản phẩm**: khung chung cho `chat_ai` (Sun) và `mes` (sau). **Vòng này chỉ `chat_ai`, người dùng KHÔNG chọn sản phẩm** (1 sản phẩm đang mở → tự dùng).
4. **Nhanh**: ≤ 25 màn hình, ≤ 10 phút trên điện thoại.
5. **Giao diện** chuyên nghiệp, hiện đại, phong cách MES.

## 2. Kiểu câu (YAML `type`)

| type | Người dùng làm | value gửi lên | Lưu | Giây ước lượng |
|---|---|---|---|---|
| `number` | nhập số, có nút −/+ và đơn vị | số (int/float) trong `[min,max]` | `value_num` | 12 |
| `choice` | chọn 1 | `"<option id>"` | `value_text` = id; `value_num` = `option.value` nếu có | 10 |
| `multi` | chọn nhiều (≥1) | `["id",...]` | `value_text` JSON list | 15 |
| `scale` | chọn 1 điểm trên thang `min..max` (có nhãn 2 đầu) | int | `value_num` | 8 |
| `pick_list` | chọn nhiều từ **danh sách câu nghiệp vụ của vai trò** (`items_for: role`) | `["SX-01",...]` (0..n, được bỏ trống) | `value_text` JSON list | 30 |
| `rank` | chọn và **xếp thứ tự** tối đa `max` mục (chạm lần lượt = 1,2,3) | `["id1","id2","id3"]` có thứ tự | `value_text` JSON list | 25 |
| `text` | gõ chữ (không bắt buộc) | chuỗi | `value_text` | 40 |

- `options_from` cho `rank`: `"fixed"` (dùng `options`) hoặc `"<id câu pick_list>"` (lấy các mục người đó đã chọn).
- `repeat_for: "<id câu rank>"`: hỏi lại câu này cho **từng mục đã xếp** ở câu rank đó; `item` = id mục. Dùng cho mọi type (không chỉ current_state như v1).
- `option.value` (số): mã hoá số cho báo cáo, vd tần suất "Hằng ngày" = 22 lần/tháng; bucket phút "5–15 phút" = 10.
- Bỏ các type v1 (`need3`, `pick3`, `current_state`, `scale5`) khỏi YAML v2. Code đọc câu trả lời cũ (vòng 1) trong báo cáo: câu không còn trong YAML → mục "Không khớp" như hiện nay, không lỗi.

## 3. Sản phẩm và vòng

- `meta.products`: `chat_ai` (active: true), `mes` (active: false — chưa có câu).
- `respondent.product` (cột mới, `text NOT NULL DEFAULT 'chat_ai'`) — `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`, không mất dữ liệu cũ.
- Khi chỉ 1 sản phẩm active: UI **không** hiện bước chọn sản phẩm; API gán sản phẩm đó. Khi ≥ 2 active: UI hiện màn chọn sản phẩm (làm sẵn logic, ẩn vì hiện chỉ 1).
- Câu có `product: chat_ai` (mỗi câu thuộc đúng 1 sản phẩm). `meta.version: 2`.

## 4. Vai trò, cấp

Giữ nguyên `job_titles`, `levels`, `factories` và cách chọn 1 hoặc 2 nhà máy (B49b). Luật lọc: `roles` ("*" = mọi vai trò) × `levels`.

Danh sách câu nghiệp vụ cho `pick_list` (`items_for: role`) — `meta.role_items`:

| Vai trò | Mục (mã trong docs/cau-hoi-theo-vai-tro.md) |
|---|---|
| Line Leader, Production Supervisor | SX-01…SX-12 |
| Production Planner | KH-01…KH-12 |
| Purchasing Staff | MH-01…MH-12 |
| QC/QA Engineer | QA-01…QA-12 |
| Maintenance Engineer | BT-01…BT-10 |
| Warehouse Keeper | KO-01…KO-06 |
| Plant Manager | GD-01…GD-06 |
| **IT/MES Admin** | **IT-01…IT-06 (mới, dưới đây)** |
| cấp Director của mọi vai trò | thêm GD-01…GD-06 vào danh sách của vai trò đó |

Mỗi mục có `vi/en/ko` (lấy nguyên câu tiếng Việt từ tài liệu, dịch en, ko nháp). Mục IT mới:

| Mã | vi |
|---|---|
| IT-01 | Cùng một chỉ số mà các màn hình / báo cáo MES ra số khác nhau — vì sao, lệch ở đâu? |
| IT-02 | Con số trên màn hình này lấy từ bảng nào, lọc theo điều kiện gì? |
| IT-03 | Tuần này người dùng gặp lỗi gì nhiều nhất, ở màn hình nào? |
| IT-04 | Màn hình / chức năng MES nào ít người dùng, cái nào dùng nhiều nhất? |
| IT-05 | Dữ liệu nhập sai / thiếu ở đâu (dừng máy không ghi nguyên nhân, lịch ca chồng giờ…)? |
| IT-06 | Đồng bộ dữ liệu đêm qua có lỗi không, bảng nào lệch? |

Kiểm tự động: mọi mã SX/KH/MH/QA/BT/KO/GD trong tài liệu phải có mặt trong `role_items` (như v1). IT-xx không cần có trong tài liệu.

## 5. Bộ câu `chat_ai` (thứ tự hiển thị A → B → C → D)

Tên khối hiển thị: **A. Hiện trạng · B. Nhu cầu · C. Mốc & kỳ vọng · D. Niềm tin**.

### A. Hiện trạng — mốc nền M0 (mọi vai trò, mọi cấp)

| id | type | vi | tuỳ chọn / ràng buộc |
|---|---|---|---|
| A1-PHUT-NGAY | number | Trung bình **mỗi ngày làm việc**, anh/chị mất khoảng **bao nhiêu phút** để tìm / tra / tổng hợp số liệu (MES, Excel, hỏi người)? | unit phút, 0–480, step 5, mặc định trống |
| A2-LAN-TUAN | number | **Mỗi tuần** anh/chị cần tra một con số (sản lượng, lỗi, tồn, dừng máy…) khoảng **bao nhiêu lần**? | unit lần/tuần, 0–200, step 1 |
| A3-THOI-GIAN-1-CAU | choice | Một câu hỏi số liệu thường gặp (vd "sản lượng chuyền X hôm qua") — từ lúc cần đến lúc có số **mất bao lâu**? | <1 phút (0.5) · 1–5 phút (3) · 5–15 phút (10) · 15–30 phút (22) · 30–60 phút (45) · >1 giờ (90) · Thường không lấy được (null, id `khong_lay_duoc`) |
| A4-MAN-HINH | number | Để trả lời câu đó, anh/chị phải mở **bao nhiêu màn hình / file**? | unit màn hình, 0–30 |
| A5-LECH-SO | choice | **Tháng vừa rồi**, bao nhiêu lần anh/chị thấy **cùng một số liệu nhưng các màn hình / báo cáo ra khác nhau**? | 0 (0) · 1–2 (1.5) · 3–5 (4) · 6–10 (8) · >10 (15) |
| A6-CHAM-QUYET-DINH | choice | **Tháng vừa rồi**, bao nhiêu lần một việc / quyết định **bị chậm vì chờ số liệu**? | 0 (0) · 1–2 (1.5) · 3–5 (4) · 6–10 (8) · >10 (15) |

### B. Nhu cầu — theo vai trò (mọi vai trò, mọi cấp)

| id | type | vi | ghi chú |
|---|---|---|---|
| B1-CAU-CAN | pick_list | Trong công việc, anh/chị **thật sự phải trả lời** những câu hỏi nào dưới đây? (chọn tất cả câu đúng) | items_for: role; được chọn 0 |
| B2-TOP3 | rank | Xếp **3 câu quan trọng nhất** (chạm theo thứ tự 1 → 2 → 3) | options_from: B1-CAU-CAN, max 3; bỏ qua nếu B1 < 1 |
| B3-TAN-SUAT | choice | "{mục}" — anh/chị cần câu trả lời này **thường xuyên thế nào**? | repeat_for: B2-TOP3. Nhiều lần mỗi ngày (66) · Hằng ngày (22) · 2–3 lần/tuần (10) · Hằng tuần (4) · Hằng tháng (1) · Hiếm khi (0.3) — đơn vị lần/tháng |
| B4-PHUT-MOI-LAN | choice | "{mục}" — hiện nay **mỗi lần mất bao lâu** để có câu trả lời? | repeat_for: B2-TOP3. Cùng bucket A3 |
| B5-THEM | text | Còn câu nào anh/chị đang phải tra tay mà chưa có ở trên? (không bắt buộc) | |

Báo cáo tính cho từng mục: **phút/tháng = B3.value × B4.value** — đây là "chi phí hiện tại" của câu đó, dùng xếp ưu tiên.

### C. Mốc & kỳ vọng — milestone (mọi vai trò, mọi cấp)

Năng lực của Sun theo lộ trình (id option = mã mốc):

| id | vi (ngắn) | Lộ trình |
|---|---|---|
| M1 | Hỏi là có số ngay (sản lượng, lỗi, dừng máy, tồn kho) | Giai đoạn 1 — đang làm |
| M2 | Số khớp nhau, có ghi nguồn (bảng, bộ lọc, kỳ) | Giai đoạn 1 |
| M3 | So sánh kỳ, xu hướng (tháng này vs tháng trước) | Giai đoạn 1 |
| M4 | Giải thích **vì sao** số xấu đi, kèm bằng chứng | Giai đoạn 2 |
| M5 | Cảnh báo sớm khi có bất thường | Giai đoạn 2 |
| M6 | Truy vết con hàng / lô vật tư | Giai đoạn 2 |
| M7 | Tự làm báo cáo giao ban | Giai đoạn 3 |

| id | type | vi | tuỳ chọn |
|---|---|---|---|
| C1-UU-TIEN | rank | Sun nên làm được gì **trước**? Xếp **3 việc** quan trọng nhất với anh/chị | options_from: fixed M1…M7, max 3 |
| C2-DO-CHINH-XAC | choice | Sun phải trả lời **đúng ít nhất bao nhiêu %** số câu thì anh/chị mới dùng thay cách hiện tại? | 80% (80) · 90% (90) · 95% (95) · 99% (99) · 100%, sai 1 lần là không dùng (100) |
| C3-TOC-DO | choice | Một câu trả lời số liệu, anh/chị chấp nhận **chờ tối đa** bao lâu? | 5 giây (5) · 15 giây (15) · 30 giây (30) · 1 phút (60) · Vài phút, miễn đúng (180) |
| C4-GIAM-THOI-GIAN | choice | Nếu Sun đạt các mức trên, anh/chị kỳ vọng **giảm bao nhiêu %** thời gian tra số hằng ngày? | 10% (10) · 25% (25) · 50% (50) · 75% (75) · Trên 75% (90) |
| C5-LAN-DUNG | number | Khi đạt các mức trên, anh/chị **dự kiến hỏi Sun bao nhiêu lần mỗi tuần**? | unit lần/tuần, 0–200 |
| C6-THU-NGHIEM | choice | Anh/chị có muốn **dùng thử giai đoạn 1** (M1–M3) không? | Có, dùng ngay (1) · Có, sau khi xem demo (0.5) · Chưa (0) |

### D. Niềm tin & rủi ro

| id | type | vi | tuỳ chọn |
|---|---|---|---|
| D1-TIN-MES | scale | Anh/chị **tin số liệu MES hiện nay** ở mức nào? | 1–5; 1 = "Hay phải kiểm lại", 5 = "Dùng thẳng, không kiểm" |
| D2-DE-TIN | multi | Để **tin câu trả lời của Sun**, Sun cần kèm theo gì? | Ghi rõ nguồn (bảng, bộ lọc, kỳ) · Nút mở đúng màn hình MES · Bảng số chi tiết để tự kiểm · Nói rõ khi không chắc / thiếu dữ liệu · Trả lời ngắn, đúng trọng tâm |
| D3-LO-NGAI | multi | Anh/chị **lo ngại** điều gì? | Trả lời sai số · Trả lời lan man, không đúng câu hỏi · Lộ dữ liệu nhà máy · Chậm hơn tự tra · Không có thời gian học cách dùng · Không lo ngại gì |
| D4-GOP-Y | text | Góp ý thêm (không bắt buộc) | |

**Đếm**: A 6 + B (B1, B2, 3×B3, 3×B4, B5) 9 + C 6 + D 4 = **25 màn hình** tối đa. Giây ước lượng ≤ 600 — test phải chứng minh cho mọi (vai trò × cấp).

## 6. Báo cáo (`bao_cao.py`) — phần mới "Mốc & chỉ số"

1. **M0 — mốc nền** (theo vai trò và toàn bộ): trung vị + trung bình A1 phút/ngày, A2 lần/tuần, A3 phút/câu (value), A4 màn hình, A5 lần lệch/tháng, A6 lần chậm/tháng; % "thường không lấy được".
2. **Chi phí hiện tại theo câu nghiệp vụ**: mỗi mục trong top 3 → số người, tổng và trung vị phút/tháng (B3×B4), điểm xếp hạng (hạng 1 = 3 điểm, 2 = 2, 3 = 1).
3. **Ưu tiên năng lực M1…M7**: điểm rank (3/2/1), số người xếp hạng 1.
4. **Chỉ tiêu cho mốc**: phân bố C2 (%) và C3 (giây) → **ngưỡng đạt được ≥ 80% người** (vd "95% đúng, ≤ 15 giây").
5. **Tiềm năng tiết kiệm**: Σ người (A1 × 22 ngày × C4%) phút/tháng; C5 lần/tuần dự kiến; % muốn dùng thử (C6).
6. D1 trung bình; D2, D3 phân bố.
Giữ nguyên luật che tên, cảnh báo ô < 3 người, mục "Không khớp".

## 7. Thiết kế giao diện

- Phong cách **MES / công nghiệp hiện đại**: nền xám thép rất nhạt, thanh đầu xanh navy đậm (#0F2238 hoặc gần), điểm nhấn **một** màu (xanh ngọc #0FA3A3 hoặc cam công nghiệp #F08C00 — chọn một, dùng tiết chế); màu trạng thái riêng.
- **Mobile-first** (360–430 px), chạy tốt trên máy tính. Không thư viện mới, không font / CDN ngoài (container có thể không ra Internet) — dùng font hệ thống.
- Đầu trang: logo chữ "Sun · Survey", tên khảo sát, nút đổi ngôn ngữ EN / VI / KO.
- **Thanh tiến độ theo khối** A B C D (4 đoạn, đoạn hiện tại sáng), dòng phụ "Câu 7/25 · còn ~5 phút".
- Mỗi màn một câu, thẻ trắng bo nhẹ; câu hỏi chữ lớn; **từ khoá in đậm** (YAML dùng `**…**`); nút lựa chọn to (≥ 48 px), chạm là chọn; `number` có nút −/+ và đơn vị; `rank` chạm lần lượt hiện số thứ tự 1-2-3 trên nút; `scale` là 5 ô có nhãn hai đầu.
- Màn đầu: giới thiệu 2 dòng (mục đích, ~8 phút, không ẩn danh — dùng để cải tiến sản phẩm), rồi hồ sơ (tên, chức vụ, cấp, nhà máy).
- Màn cuối: cảm ơn + tóm tắt số câu đã trả lời; không hiện kết quả người khác.
- Giữ: tự lưu mỗi lần chọn, hàng đợi khi mất mạng, làm tiếp bằng token, đổi ngôn ngữ giữa chừng không mất bài.
- Tôn trọng `prefers-reduced-motion`; focus bàn phím nhìn thấy.

## 8. Tương thích và ràng buộc

- Không thêm thư viện Python / npm, không đổi image node (quy tắc 1).
- `Backend/.env.khaosat` không commit. Không đụng `sun_dw`.
- Câu trả lời vòng 1 (v1) giữ nguyên trong DB; báo cáo vòng 1 vẫn chạy được (các câu v1 vào "Không khớp").
- Deploy: chỉ `docker compose -p sun build khaosat && up -d --no-deps khaosat`.

## 9. Hợp đồng API v2 (backend và giao diện làm song song theo đúng mục này)

`GET /health` → `{"ok": true, "version": 2}`

`GET /danh-muc[?k=]` → như v1, thêm:
```json
{"round_id": 5, "round": "chat-v2", "langs": ["vi","en","ko"],
 "products": [{"id": "chat_ai", "vi": "Trợ lý AI Sun", "en": "Sun AI assistant", "ko": "...", "active": true}],
 "product_default": "chat_ai",
 "intro": {"vi": "...", "en": "...", "ko": "..."},
 "job_titles": [...], "levels": [...], "factories": [...]}
```
`product_default` = id sản phẩm active duy nhất; nếu ≥ 2 active thì `null` → giao diện hiện màn chọn sản phẩm. Bỏ `need3_prompt`.

`GET /cau-hoi?job_title=&level=&lang=&product=chat_ai[&k=]` →
```json
{"product": "chat_ai", "lang": "vi", "so_cau": 25, "so_giay": 540,
 "blocks": [{"id": "A", "label": "Hiện trạng"}, {"id": "B", "label": "Nhu cầu"},
            {"id": "C", "label": "Mốc & kỳ vọng"}, {"id": "D", "label": "Niềm tin"}],
 "questions": [
  {"id": "A1-PHUT-NGAY", "block": "A", "type": "number", "text": "… **mỗi ngày làm việc** …",
   "hint": null, "unit": "phút", "min": 0, "max": 480, "step": 5, "required": true},
  {"id": "A3-THOI-GIAN-1-CAU", "block": "A", "type": "choice", "text": "…",
   "options": [{"id": "lt1", "label": "Dưới 1 phút", "value": 0.5}, …], "required": true},
  {"id": "B1-CAU-CAN", "block": "B", "type": "pick_list", "text": "…",
   "items": [{"id": "SX-01", "label": "Ca này chuyền CA01 ra được bao nhiêu…"}, …], "required": false},
  {"id": "B2-TOP3", "block": "B", "type": "rank", "text": "…", "options_from": "B1-CAU-CAN", "max": 3, "options": []},
  {"id": "B3-TAN-SUAT", "block": "B", "type": "choice", "text": "“{item}” — …", "repeat_for": "B2-TOP3", "options": [...]},
  {"id": "C1-UU-TIEN", "block": "C", "type": "rank", "options_from": "fixed", "max": 3,
   "options": [{"id": "M1", "label": "…", "note": "Giai đoạn 1"}, …]},
  {"id": "D1-TIN-MES", "block": "D", "type": "scale", "min": 1, "max": 5,
   "min_label": "Hay phải kiểm lại", "max_label": "Dùng thẳng, không kiểm"},
  {"id": "D2-DE-TIN", "block": "D", "type": "multi", "options": [...]},
  {"id": "D4-GOP-Y", "block": "D", "type": "text", "required": false}]}
```
- Mọi câu có đủ khoá: `id, block, type, text, hint, options, items, unit, min, max, step, min_label, max_label, options_from, repeat_for, max, required` (khoá không dùng = `null` / `[]`).
- `text` có thể chứa `**đậm**`; `{item}` trong câu `repeat_for` được giao diện thay bằng nhãn của mục đang hỏi.
- `so_cau` / `so_giay` đếm câu `repeat_for` theo `max` của câu rank nguồn (3 lần).
- Thứ tự `questions` = thứ tự hiển thị (A → B → C → D, trong khối theo YAML).

`POST /nguoi-tra-loi` → như v1, thêm `"product": "chat_ai"` (thiếu → `product_default`; sản phẩm không active → 422).

`POST /tra-loi` `{"token","question_id","item","value"}` — `value` theo §2. Kiểm:
- `number`: số hữu hạn trong `[min,max]`; `choice`: id có trong options; `multi`: list ≥1 id, không trùng;
- `scale`: int trong `[min,max]`; `pick_list`: list id ⊂ `items` của vai trò người đó (được rỗng);
- `rank`: list 1..`max` id, không trùng, ⊂ options (fixed) hoặc ⊂ câu trả lời đã lưu của câu `options_from`;
- `repeat_for`: `item` phải thuộc câu trả lời đã lưu của câu rank nguồn; câu thường `item = ""`.
- Lưu lại câu `pick_list` / `rank` → xoá dây chuyền câu trả lời phụ thuộc không còn hợp lệ (rank lấy từ pick_list; repeat_for lấy từ rank), cùng giao dịch (như v1 K2-TOP3 → K1-CACH-LAY).
- `value_num` = số (number/scale) hoặc `option.value` (choice, nếu có).

`GET /tra-loi?token=` → như v1, thêm `"product"`. `GET /xuat.csv|json` → thêm cột `product`, `value_num`.

## 10. Sửa sau lần chủ SP làm thử (30/09/2026) — B50b

Chủ SP báo 3 lỗi:
1. **Xem lại bị kẹt từ A sang B.** Câu `choice` / `scale` tự sang câu sau khi chạm và KHÔNG có nút Tiếp → khi xem lại (đã có đáp án) không có cách đi tiếp nếu không chạm lại. Sửa: câu tự sang **đã có đáp án** thì hiện nút **Tiếp** (giữ đáp án, không gửi lại).
2. **Không có giới thiệu Sun là gì, khảo sát để làm gì.** Thêm **màn giới thiệu** trước màn hồ sơ.
3. **Cuối khảo sát không hỏi có muốn gửi (submit) không.** Thêm **màn xác nhận gửi** + trạng thái "đã nộp".

### 10.1 Nội dung giới thiệu — `meta.intro` (YAML, chủ SP sửa được)

`intro` = `{"vi": "<chuỗi>", "en": "...", "ko": "..."}`. Chuỗi nhiều dòng; giao diện hiểu:
- dòng bắt đầu `## ` → tiêu đề nhỏ; dòng bắt đầu `- ` → gạch đầu dòng; dòng trống → ngắt đoạn; `**…**` → đậm.
Nội dung phải có 4 phần: **Sun là gì** (trợ lý AI gắn vào MES của TMS và DJVN; hỏi bằng tiếng Việt / Anh / Hàn, trả lời bằng số liệu MES kèm nguồn; đang phát triển giai đoạn 1), **Khảo sát này để làm gì** (đo thời gian anh/chị đang mất để tìm số liệu → làm mốc; chọn việc Sun nên làm trước; đặt tiêu chuẩn Sun phải đạt — % đúng, thời gian trả lời), **Cách làm** (4 phần A–D, khoảng 6 phút, mỗi câu tự lưu, cuối cùng bấm Gửi), **Dữ liệu dùng thế nào** (không ẩn danh; chỉ nhóm phát triển sản phẩm đọc; không dùng để đánh giá cá nhân). Giọng của Giám đốc sản phẩm AI, ngắn, rõ.

### 10.2 API

- `GET /danh-muc` → `intro` như 10.1 (vẫn là chuỗi theo ngôn ngữ).
- `POST /nop` `{"token": "..."}` → `200 {"ok": true, "submitted_at": "<iso>"}`. Gọi lại khi đã nộp → 200, trả `submitted_at` cũ (không đổi). Token lạ → 404; vòng đã đóng → 403. Chưa trả lời đủ câu bắt buộc → vẫn cho nộp (giao diện đã cảnh báo), nhưng trả thêm `"thieu": ["A1-PHUT-NGAY", ...]` (id câu bắt buộc chưa có đáp án, không tính câu repeat_for bị bỏ qua hợp lệ).
- `POST /tra-loi` sau khi đã nộp → **409** `{"detail": "da nop"}` (không sửa được bài đã nộp).
- `GET /tra-loi?token=` → thêm `"submitted_at": null | "<iso>"`.
- `/xuat.csv|json` → thêm cột `submitted_at`.
- DB: `respondent.submitted_at timestamptz` — `ADD COLUMN IF NOT EXISTS`, NULL cho bài cũ.
- Báo cáo: đầu file thêm "Đã nộp: n / Chưa nộp: m"; mục Mốc & chỉ số tính trên **mọi** bài có câu trả lời (ghi rõ), kèm số đã nộp.

### 10.3 Giao diện

- Luồng: (chọn sản phẩm nếu ≥ 2) → **Giới thiệu** (nút "Bắt đầu") → Hồ sơ → câu hỏi → **Xác nhận gửi** → Cảm ơn.
- Người quay lại bài dở: bỏ qua màn giới thiệu, vào thẳng câu chưa trả lời (như hiện nay). Có nút nhỏ "Giới thiệu" ở màn hồ sơ để xem lại.
- **Màn xác nhận gửi**: tiêu đề "Gửi khảo sát?"; bảng 4 dòng A–D: số câu đã trả lời / tổng; nếu còn câu bắt buộc chưa trả lời → danh sách, chạm để nhảy tới câu đó; nút **"Xem lại câu trả lời"** (về câu đầu) và **"Gửi khảo sát"** (nút chính). Bấm Gửi: chờ hàng đợi lưu gửi hết; còn câu chưa gửi được (mất mạng) → báo "Chưa gửi được n câu, kiểm tra mạng rồi thử lại", không gọi /nop.
- Sau khi nộp: màn Cảm ơn **không** còn nút sửa; mở lại link → thấy màn Cảm ơn (đã nộp lúc …).
- Câu tự sang (choice / scale) **đã có đáp án** → hiện nút Tiếp.
- Nút Quay lại ở câu đầu của khối B/C/D vẫn về câu cuối khối trước.

## 11. Màn giới thiệu theo mẫu của chủ SP (01/10/2026) — B50c

Chủ SP: "mọi thứ tạm OK ngoài trang hero" — gửi trang mẫu `preview.html` (lưu tại `docs/khao-sat-hero-mau.html`). Làm lại màn Giới thiệu **theo đúng bố cục và nội dung của mẫu**, giữ 3 ngôn ngữ.

### 11.1 Bố cục (theo mẫu)
1. **Hero**: nhãn nhỏ "GIỚI THIỆU" có gạch ngang dưới; tiêu đề lớn "Khảo sát về Sun"; câu phụ; 2 thẻ meta ("Thời gian thực hiện · khoảng 6 phút", "4 phần khảo sát") có icon tròn; bên phải là **thẻ minh hoạ** (logo Sun + một câu hỏi mẫu + 4 cột biểu đồ nhỏ) — ẩn trên điện thoại.
2. **Lưới 2 cột** (1 cột trên điện thoại) gồm 4 thẻ đánh số **01–04** (ô số navy góc trên trái như mẫu):
   - 01 **Sun là gì?** — đoạn mô tả; khung "Sun có thể hỗ trợ:" với 5 ô tính năng có icon; khung ghi chú "đang trong giai đoạn phát triển ban đầu…".
   - 02 **Khảo sát để làm gì?** — câu dẫn; 4 dòng chủ đề A–D (icon tròn + tiêu đề + mô tả); khung kết quả "➜ … ưu tiên phát triển … tiêu chuẩn đánh giá Sun".
   - 03 **Khảo sát có những gì?** — dòng 4 bước A→B→C→D có số tròn và mũi tên; nhãn "Tổng thời gian: khoảng 6 phút"; danh sách đánh số "Cách thực hiện" (4 ý).
   - 04 **Lưu ý** — 4 dòng (icon tròn + tiêu đề đậm + mô tả).
3. **Dải CTA** cuối: nền navy chéo, "Sẵn sàng bắt đầu?", câu phụ, nút "Bắt đầu khảo sát →" → sang màn Hồ sơ.

Màu theo mẫu (navy #123d6b, xanh #1769aa / #2b86d3, nền thẻ #f0f7fd, viền #cfe1f1) **chỉ trong màn này**; thanh đầu trang (Sun · Survey + EN/VI/KO) giữ như hiện tại. Icon vẽ bằng **SVG inline** (không ký tự Unicode lạ, không emoji, không thư viện, không font/ảnh ngoài). Không `alert()`. Màn này rộng tới ~1100 px trên máy tính (các màn câu hỏi giữ ~632 px). Tôn trọng `prefers-reduced-motion`; chữ trên nền màu đạt tương phản ≥ 4.5:1.

### 11.2 Dữ liệu — `meta.gioi_thieu` trong YAML (chủ SP sửa chữ được)
Mỗi ngôn ngữ `vi` / `en` / `ko` (ko nháp, `ko_draft: true`) là một object:
```yaml
gioi_thieu:
  vi:
    nhan: "GIỚI THIỆU"
    tieu_de: "Khảo sát về Sun"
    phu_de: "Cùng chúng tôi tìm hiểu cách Sun có thể hỗ trợ công việc trên hệ thống MES."
    thoi_gian_nhan: "Thời gian thực hiện"
    thoi_gian: "khoảng 6 phút"
    so_phan: "4 phần khảo sát"
    cau_mau: "Hôm nay có bao nhiêu lệnh sản xuất đang chạy?"
    the:
      - so: "01"
        tieu_de: "Sun là gì?"
        doan: "Sun là trợ lý AI cho hệ thống MES, …"
        tinh_nang_tieu_de: "Sun có thể hỗ trợ:"
        tinh_nang: [{icon: "tim", chu: "Tra cứu thông tin"}, ...]      # 5 mục
        ghi_chu_dam: "Sun hiện đang trong giai đoạn phát triển ban đầu."
        ghi_chu: "Ý kiến thực tế của anh/chị …"
      - so: "02"
        tieu_de: "Khảo sát để làm gì?"
        doan: "…"
        chu_de: [{icon: "dong_ho", tieu_de: "Hiện trạng", chu: "…"}, ...]   # 4 mục
        ket_qua: "Kết quả khảo sát được dùng để xác định **ưu tiên phát triển** và **tiêu chuẩn đánh giá Sun**."
      - so: "03"
        tieu_de: "Khảo sát có những gì?"
        doan: "Khảo sát gồm 4 phần, theo trình tự:"
        buoc: ["Hiện trạng", "Nhu cầu", "Mốc & kỳ vọng", "Niềm tin"]          # khớp meta.blocks
        tong_thoi_gian: "Tổng thời gian: khoảng **6 phút**"
        cach_lam_tieu_de: "Cách thực hiện:"
        cach_lam: ["…", "…", "…", "Hoàn thành cả 4 phần và bấm **Gửi khảo sát**."]
      - so: "04"
        tieu_de: "Lưu ý"
        muc: [{icon: "chu_y", tieu_de: "Không có câu trả lời đúng hay sai", chu: "…"}, ...]  # 4 mục
    cta_tieu_de: "Sẵn sàng bắt đầu?"
    cta_chu: "Khoảng 6 phút để giúp chúng tôi hiểu Sun nên được xây dựng như thế nào."
    cta_nut: "Bắt đầu khảo sát"
```
- Nội dung tiếng Việt lấy **nguyên văn** từ mẫu; tiếng Anh viết tay tương đương; tiếng Hàn nháp.
- `icon` là tên trong bộ icon cố định của giao diện: `dong_ho, phan, tim, tong_hop, hoi_dap, nhanh, lien_ket, muc_tieu, mui_ten, kim_cuong, chu_y, nguoi, cam, tai_lieu, sun`. Tên lạ → validator báo lỗi.
- `**…**` = đậm. Validator kiểm đủ khoá, đủ 3 ngôn ngữ, số mục (5 tính năng, 4 chủ đề, 4 bước khớp nhãn `meta.blocks`, 4 cách làm, 4 lưu ý), `**` chẵn.
- `GET /danh-muc` trả thêm `"gioi_thieu": {"vi": {...}, "en": {...}, "ko": {...}}` (bỏ `ko_draft`). Giữ `intro` cũ (chuỗi) để tương thích; giao diện dùng `gioi_thieu` nếu có, không thì quay về `intro`.
