# Hướng dẫn tích hợp Sun cho Frontend MES

> **Phiên bản hợp đồng dữ liệu:** `response_version: 2` · cập nhật 24/10/2026 (khoá cột kỹ thuật cho mọi bảng — mục 4.2)
> **Đối tượng:** lập trình viên Frontend MES (React) nhúng chat box Sun vào MES.

Tài liệu này mô tả **cách gọi Sun** và **cách hiển thị từng loại dữ liệu Sun trả về**. Điểm quan trọng nhất nằm ở mục 4: Sun không chỉ trả chữ — một câu trả lời có thể gồm chữ, bảng, biểu đồ, thẻ số liệu, câu hỏi lựa chọn, file tải về… FE cần hiểu từng loại để hiển thị cho đúng.

---

## Mục lục

1. [Tổng quan](#1-tổng-quan)
2. [Gọi API](#2-gọi-api)
3. [Cấu trúc phản hồi](#3-cấu-trúc-phản-hồi)
4. [Các loại khối hiển thị](#4-các-loại-khối-hiển-thị) ⭐
5. [Các loại dữ liệu chưa có](#5-các-loại-dữ-liệu-chưa-có)
6. [Xử lý lỗi, thời gian chờ, giới hạn](#6-xử-lý-lỗi-thời-gian-chờ-giới-hạn)
6b. [Lịch sử chat theo người dùng](#6b-lịch-sử-chat-theo-người-dùng)
6c. [Đánh giá câu trả lời 👍 / 👎](#6c-đánh-giá-câu-trả-lời---)
7. [Phân quyền theo người dùng](#7-phân-quyền-theo-người-dùng)
8. [Bảo mật](#8-bảo-mật)
9. [Mã mẫu React](#9-mã-mẫu-react)
10. [Danh sách kiểm tra & câu hỏi thử](#10-danh-sách-kiểm-tra--câu-hỏi-thử)

---

## 1. Tổng quan

```
 Trình duyệt người dùng (trang MES)
        │  POST /analyze   (API key MES + thông tin người dùng)
        ▼
 Sun  http://113.161.32.179:18081
        │  gọi MES bằng token của chính người dùng (nếu MES truyền)
        ▼
 MES API (TMS / DJVN)
```

- Mỗi tin nhắn người dùng gõ = **một** lần `POST /analyze`.
- Sun giữ ngữ cảnh hội thoại theo `session_id`: câu sau có thể ngắn ("thế còn tháng 8?") vì Sun nhớ câu trước.
- Một phản hồi có danh sách `blocks` **có thứ tự**. FE duyệt từ trên xuống và vẽ theo `type`.

---

## 2. Gọi API

### 2.1 Endpoint

| | |
|---|---|
| URL | `POST http://113.161.32.179:18081/analyze` |
| Header | `Authorization: Bearer <API_KEY_MES>` · `Content-Type: application/json` |
| Thời gian trả lời | thường **3–20 giây**; câu phân tích lớn có thể tới **60 giây** |

API key MES được gửi riêng qua kênh nội bộ, **không ghi vào tài liệu này**.

### 2.2 Thân yêu cầu

```json
{
  "input": "sản lượng tháng 8 theo line",
  "context": {
    "session_id": "FAC01-73-FAC01-f62f7027-bd60-4fea-906b-6b0fc4c4b97a",
    "locale": "vi",
    "factoryCode": "TMS",
    "userId": "nguyen.van.a@dongjin.vn",
    "userName": "Nguyễn Văn A",
    "mesToken": "<token đăng nhập MES của người dùng>"
  }
}
```

| Trường | Bắt buộc | Ý nghĩa |
|---|---|---|
| `input` | ✅ | Nguyên văn câu người dùng gõ. **Không** tự sửa, không ghép thêm. |
| `context.session_id` | ✅ | Mã hội thoại. **Giữ nguyên** trong cả một cuộc trò chuyện; tạo mã mới khi người dùng bấm "Cuộc trò chuyện mới". Nên có tiền tố nhà máy như hiện tại. |
| `context.locale` | nên có | `vi` hoặc `en`. Câu ngắn không rõ ngôn ngữ ("Hi") Sun vẫn trả lời tiếng Việt. |
| `context.factoryCode` | nên có | Nhà máy của trang MES đang mở: `TMS`, `DJVN`, `FAC01_CLOUD`, `DJVN1_CLOUD`. Người dùng gõ tên nhà máy khác trong câu thì Sun theo câu. |
| `context.userId` | ✅ | **Email** người dùng. Dùng để tính phí theo người dùng — phải **luôn cùng một giá trị** cho cùng một người. Chỉ gửi khoá `userId` (Sun có nhận `user_id` cho client cũ, nhưng gửi cả hai mà khác nhau thì Sun lấy `userId`). `userId` rỗng / chỉ có khoảng trắng hay ký tự vô hình (ZWSP, BOM…) coi như **không gửi**. |
| `context.userName` | ✅ | Tên hiển thị của người dùng. |
| `context.mesToken` | nên có | Token đăng nhập MES của người dùng. Có token này thì Sun lấy dữ liệu **theo đúng quyền** của người đó (xem mục 7). |
| `context.messToken` | không dùng | **Chỉ để tương thích.** FE MES Production từng gửi nhầm `messToken` (thừa chữ s); Sun nhận như `mesToken` (khoá chuẩn `mesToken` đứng trước nếu gửi cả hai). Tên chuẩn **bắt buộc** là `context.mesToken`; đề nghị nhóm FE MES sửa lại cho đúng chính tả ở bản phát hành tới. Sun che mọi khoá có chữ `token` khỏi log, lịch sử chat và câu trả lời. |

---

## 3. Cấu trúc phản hồi

```json
{
  "response_version": 2,
  "request_id": "f17b5f1e51a7405b",
  "session_id": "FAC01-73-FAC01-...",
  "blocks": [ { "type": "text", ... }, { "type": "table", ... } ],
  "usage": { "prompt_tokens": 4650, "completion_tokens": 1785, "total_tokens": 6435, "llm_calls": 2 },

  "chat_text": "...",
  "planner_result": { "data": [...], "count": 5 },
  "decision": { ... }
}
```

| Trường | Dùng thế nào |
|---|---|
| `response_version` | Kiểm tra `=== 2`. Khác thì hiển thị `chat_text` như chữ thường. |
| `request_id` | Hiện nhỏ (hoặc ẩn, cho copy khi bấm) để người dùng báo lỗi — bên Sun tra đúng câu đó trong nhật ký (dòng lỗi ghi `request_id=<mã>`). Đây là **mã duy nhất** FE cần giữ: dùng cho `/feedback`, có trong `/history`, có cả trong thân lỗi `5xx`. Header `x-request-id` của phản hồi là mã nội bộ khác — **không** dùng thay `request_id`; FE tự gửi header `x-request-id` thì Sun **không** lấy làm `request_id`. |
| `session_id` | Mã hội thoại Sun **thực sự dùng** cho câu này. Thường trùng `context.session_id` đã gửi; nếu mã đó thuộc người dùng khác (hoặc cuộc cũ không gắn `userId`) Sun cấp mã **mới** và không dùng ngữ cảnh cũ — FE luôn lưu lại `session_id` của phản hồi để gửi ở câu sau. |
| `blocks` | **Nguồn hiển thị chính.** Xem mục 4. |
| `usage` | Số token của riêng câu này. Không bắt buộc hiển thị. |
| `chat_text`, `planner_result`, `decision` | Trường cũ, giữ để tương thích. **FE mới không nên dựa vào** — dùng `blocks`. |

---

## 4. Các loại khối hiển thị

### Quy tắc chung

1. Vẽ các khối **theo đúng thứ tự** trong mảng.
2. Gặp `type` **chưa biết** → **bỏ qua**, không báo lỗi. Sun sẽ thêm loại khối mới theo thời gian.
3. Một phản hồi có thể có **nhiều** khối cùng loại.
4. Không tự suy luận thêm từ trường cũ khi đã có `blocks`.
5. **Bất biến (B106): chỉ đọc các khối `text` là đủ ý câu trả lời.** Mọi phản hồi có ít nhất một khối `text` có chữ; các khối khác (nút, bảng, biểu đồ, thẻ số, màu…) chỉ **tăng cường**. Vì vậy FE chưa vẽ được một loại khối thì bỏ qua nó (quy tắc 2) mà người dùng vẫn đọc được đủ ý — kể cả câu hỏi lại, câu báo lỗi. FE tối thiểu chỉ vẽ `text` vẫn dùng được. Sun **bảo đảm** điều này ở cả `/analyze` lẫn `/history`, và thiếu chữ **không** bị coi là lỗi (B106 sửa 3): còn khối dữ liệu (bảng, biểu đồ, link…) thì giữ nguyên chúng và thêm **một** khối `text` câu tối thiểu sinh từ dữ liệu theo vi/en/ko (vd "Đã lấy 3 dòng dữ liệu."); `notice` có `code` mà thiếu `message` thì giữ nguyên `code`, câu lấy theo mã + ngôn ngữ; **chỉ khi** không còn khối nào có nội dung mới trả `notice` `internal_error` cùng khối `text` mang câu cố định theo ngôn ngữ người hỏi (mục 4.5); `last_message_preview` ở `/history/conversations` cũng lấy từ chính các khối `text` này.
6. **`text_ref` — khối thay cho một khối text.** Khối mang chữ (`clarify`, `notice`) luôn đi kèm một khối `text` đứng **ngay trước** chứa cùng nội dung bằng chữ (với `clarify`: câu hỏi + các lựa chọn viết thành chữ — mọi lựa chọn khi có ≤ 8, 8 lựa chọn đầu + "và M mục khác" khi nhiều hơn; lựa chọn nào câu hỏi chưa nêu được viết thêm một dòng). Khối đó có `id`, khối `clarify` / `notice` trỏ lại bằng `text_ref`. FE **vẽ được** khối có `text_ref` thì **không vẽ** khối `text` có `id` đó (tránh hiện hai lần); FE chưa vẽ được thì bỏ khối đó, khối `text` hiện đủ ý.
7. Các khối hình ảnh hóa (`chart`, `gantt`, `timeline`, `heatmap`) **không mang dữ liệu riêng**: trường `data_ref` trỏ tới `id` của một khối `table` trong **cùng phản hồi**. Tra bảng theo `id` trên toàn mảng `blocks`, đừng giả định bảng đứng ngay trước.

### Bảng tóm tắt

| `type` | Hiển thị | Khi nào xuất hiện |
|---|---|---|
| `text` | Đoạn chữ Markdown | **Mọi** câu trả lời (bất biến, quy tắc 5) |
| `table` | Bảng dữ liệu | Câu hỏi số liệu có kết quả |
| `chart` | Biểu đồ | Người dùng yêu cầu vẽ biểu đồ |
| `kpi` | Các thẻ số liệu lớn | Bảng cân đối vật tư (đủ/thiếu) |
| `notice` | Dải thông báo có màu | Lỗi, thiếu quyền, ghi chú phụ |
| `clarify` | Câu hỏi + các nút lựa chọn | Sun cần hỏi lại (vd. chưa biết nhà máy) |
| `suggestions` | Các nút gợi ý câu hỏi tiếp | Sau khi trả dữ liệu |
| `file` | Nút tải file | Bảng có thể tải về |
| `source` | Dòng chú thích nhỏ | Nguồn dữ liệu: nhà máy, kỳ |
| `ui_command` | Không vẽ — thao tác lên bảng trước | "bỏ cột X", "hiện cột Y" |
| `gantt` | Biểu đồ Gantt theo line | Lịch sản xuất |
| `timeline` | Dòng thời gian | Hàng đang về (ETA), lịch bảo trì |
| `heatmap` | Bảng màu hai chiều | Bảng "line × ngày/tháng/ca" (OEE, lỗi, dừng máy…) |
| `link` | Nút mở màn hình MES | Hầu hết câu hỏi số liệu, kể cả khi không có dòng nào |

---

### 4.1 `text` — đoạn chữ

```json
{ "type": "text", "format": "markdown", "content": "**Đánh giá KPI tháng 8/2026 (nhà máy TMS)**\n\n| Line | Tỷ lệ đạt | ... |" }
```

- `content` là **Markdown có bảng (GFM)**: in đậm, danh sách, tiêu đề, **bảng Markdown**.
- React: `react-markdown` + `remark-gfm`. Bảng Markdown cần CSS có viền và cuộn ngang.
- **Không** bật HTML thô (`rehype-raw`) — nội dung do AI viết, bật HTML là mở lỗ XSS.
- Không cắt ngắn `content`: câu phân tích có thể dài 2.000–3.000 ký tự.
- Có thể có `id` (`txt1`, `txt2`…): khối này là chữ của một khối `clarify` / `notice` có `text_ref` trỏ tới. FE vẽ được khối đó thì bỏ khối text này (quy tắc 6); không thì vẽ như mọi khối text.

---

### 4.2 `table` — bảng dữ liệu

```json
{
  "type": "table",
  "id": "t1",
  "total_rows": 5,
  "columns": [
    { "key": "lineCode",     "label": "Mã line",   "type": "text",    "align": "left"  },
    { "key": "totalActualQty","label": "Thực tế",  "type": "number",  "align": "right" },
    { "key": "plan_attainment_percent", "label": "Tỷ lệ đạt %", "type": "percent", "align": "right" },
    { "key": "productionStatusLabels", "label": "Trạng thái", "type": "list", "align": "left" },
    { "key": "conclusion", "label": "Kết luận", "type": "status", "align": "left",
      "status_map": { "Đủ": "ok", "Đủ nếu hàng về đúng hẹn": "warning", "Thiếu": "danger" } },
    { "key": "factoryCode",  "label": "Nhà máy",   "type": "text",    "align": "left", "hidden": true }
  ],
  "rows": [
    { "lineCode": "CA01", "totalActualQty": 10160.0, "plan_attainment_percent": 82.24,
      "productionStatusLabels": ["PLANNED", "COMPLETED"], "factoryCode": "TMS" }
  ]
}
```

**Cột** — hiển thị theo `columns` (đúng thứ tự), lấy giá trị bằng `row[column.key]`, tiêu đề là `label`.

**Định dạng theo `type`:**

| `type` | Giá trị nhận được | Cách hiển thị | Ví dụ |
|---|---|---|---|
| `text` | chuỗi | nguyên văn | `CASE ASS'Y - A` |
| `number` | số | `toLocaleString('vi-VN')`, tối đa 2 chữ số lẻ, căn phải | `10.160` · `47,34` |
| `percent` | **số** (đã bỏ dấu %) | thêm `%`, 2 chữ số lẻ, căn phải | `82,24%` |
| `date` | `YYYY-MM-DD` | `DD/MM/YYYY` | `22/09/2026` |
| `datetime` | ISO 8601 **có múi giờ**, vd. `2026-09-17T06:00:00+07:00` | `DD/MM/YYYY HH:mm` theo giờ nhà máy | `17/09/2026 06:00` |
| `file` | object `{name, url, mime, auth}` | nút/biểu tượng tải — xem mục 4.8 | 📄 IQC_GR00003292.pdf |
| `month` | `YYYY-MM` | `MM/YYYY` | `08/2026` |
| `status` | chuỗi | nhãn màu theo `status_map`: `ok` xanh · `warning` vàng · `danger` đỏ · `info` xanh dương · `neutral` xám | 🟥 Thiếu |
| `list` | mảng | nối bằng `, ` hoặc các nhãn nhỏ | `PLANNED, COMPLETED` |
| `boolean` | true/false | ✓ / — | |

**Lưu ý quan trọng:**

- `hidden: true` → **ẩn mặc định** (vd. cột nhà máy khi mọi dòng cùng một nhà máy), nhưng cho người dùng bật lại được.
- `null` / thiếu → hiển thị `—`, **không** hiển thị `0`.
- **Số âm và số > 100% là dữ liệu thật**, không được làm tròn hay ẩn đi. Ví dụ OP 297% (lịch làm việc khai thiếu), tồn khả dụng âm (backflush lệch). Sun đã giải thích trong khối `text`.
- Sun trả **đầy đủ** dòng (có bảng hàng trăm dòng). Từ ~50 dòng nên **phân trang hoặc cuộn ảo** (virtual scroll); tiêu đề cố định khi cuộn; cuộn ngang khi nhiều cột.
- Nên cho sắp xếp theo cột khi bấm tiêu đề — xử lý phía FE, không cần gọi lại Sun.
- **Tiêu đề cột luôn lấy từ `label`**, không lấy từ `key`. `label` theo ngôn ngữ của câu hỏi (hỏi tiếng Anh → nhãn tiếng Anh).

**Tên cột (`key`) cố định — từ 19/09/2026.** Cùng một ý nghĩa luôn cùng một `key`, không đổi theo nguồn dữ liệu hay ngôn ngữ, giá trị phần trăm luôn là **số**:

| `key` | Ý nghĩa | Thay cho tên cũ (không còn xuất hiện) |
|---|---|---|
| `lineCode` | Mã line (mọi bảng: sản lượng, OEE, dừng máy, lịch) | `line`, `line_code` |
| `plan_attainment_percent` | Tỷ lệ đạt kế hoạch (thực tế ÷ kế hoạch) | `Tỷ lệ đạt`, `Achievement %` (chuỗi `"95.2%"`) |
| `defect_percent` | Tỷ lệ lỗi (lỗi ÷ thực tế) | `Lỗi %`, `Defect %` |
| `yield_percent` | Chất lượng ((thực tế − lỗi) ÷ thực tế) | `Chất lượng %`, `Yield %` |
| `oa_pct` · `op_pct` · `oq_pct` · `oee_pct` | OEE thật và 3 thành phần | `OA %` · `OP %` · `OQ %` · `OEE %` |

**Từ 24/10/2026 (BÀI 56 v5) MỌI bảng dùng khoá kỹ thuật ASCII**, kể cả bảng tra cứu chứng từ (lịch PO, nhập hàng, bảo trì, biên bản IQC/OQC) và bảng vật tư / tồn kho. Trước đây các bảng này dùng khoá tiếng Việt (`Bắt đầu KH`, `Tình trạng`, `Kết luận`…); nay khoá cố định, **nhãn** (`label`) theo ngôn ngữ của câu hỏi (vi / en / ko). FE đang đọc khoá tiếng Việt cũ thì đổi theo bảng dưới:

| Bảng | Khoá cũ → khoá mới |
|---|---|
| Lịch PO (`gantt`) | `Lệnh SX`→`po_no` · `Công đoạn`→`process` · `Model`→`po_model` · `Tên model`→`po_model_name` · `Lot`→`lot_no` · `Bắt đầu KH`→`planned_start` · `Kết thúc KH`→`planned_end` · `Bắt đầu thực tế`→`actual_start` · `Kế hoạch`→`po_plan_qty` · `Thực tế`→`po_actual_qty` · `Tiến độ %`→`po_progress_percent` · `Tình trạng`→`status` |
| Hàng đang về | `Mã vật tư`→`material_code` · `Tên vật tư`→`material_name` · `Số lượng`→`delivery_qty` · `Nhà cung cấp`→`supplier` · `Số inbound`→`inbound_no` · `Chứng từ`→`document_no` · `ETA`→`eta` · `ETA theo PO`→`po_eta` · `Chậm so với PO (ngày)`→`delay_vs_po_days` · `Tình trạng`→`status` |
| Lịch bảo trì | `Ngày kế hoạch`→`planned_date` · `Ngày thực hiện`→`done_date` · `Mã máy`→`equipment` · `Tên máy`→`equipment_name` · `Loại PM`→`pm_type` · `Chu kỳ`→`pm_cycle` · `Số PM`→`pm_no` · `Tình trạng`→`status` |
| Biên bản IQC/OQC | `Ngày`→`receipt_date` · `Ngày SX`→`production_date` · `Loại`→`inspection_type` · `Phiếu nhập`→`receipt_no` · `Mã vật tư`→`material_code` · `Tên vật tư`→`material_name` · `Kết quả`→`result` · `SL lô`→`lot_qty` · `SL mẫu`→`sample_qty` · `NG`→`ng_qty` · `Tỷ lệ NG %`→`ng_percent` · `Xử lý`→`action` · `Biên bản`→`report_file` |
| Cân đối vật tư / tồn kho | `Mã vật tư`→`material_code` · `Tên vật tư`→`material_name` · `Loại`→`material_type` · `Đơn vị`→`unit` · `Cần dùng`→`required_qty` · `Tồn kho`→`stock_qty` · `Tồn trên line`→`line_stock_qty` · `Tồn ở NCC`→`supplier_stock_qty` · `Tồn tại nhà máy`→`factory_stock_qty` · `Khả dụng`→`available_qty` · `Đang trên đường`→`in_transit_qty` · `Chờ nhập kho`→`pending_receipt_qty` · `Sắp về`→`incoming_qty` · `ETA`→`eta` · `Thiếu`→`shortage_qty` · `Thiếu sau khi hàng về`→`shortage_after_inbound_qty` · `Về sau kỳ`→`after_period_qty` · `Kết luận`→`conclusion` · `Nguồn nhu cầu`→`demand_source` · `Mã thành phẩm`→`product_code` · `Tên thành phẩm`→`product_name` · `Nhu cầu`→`demand_qty` · `Còn phải làm`→`remaining_qty` |
| Nhập – xuất – tồn | dùng chính khoá API MES: `Tồn đầu kỳ`→`monthStartQty` · `Nhập kho`→`grToWH` · `Nhập khác`→`exceptGR` · `Điều chỉnh tăng`→`adjustIncrease` · `Xuất cho line`→`giToLine` · `Xuất khác`→`exceptGI` · `Điều chỉnh giảm`→`adjustDecrease` · `Tồn cuối kỳ`→`closingQty` · `Chênh lệch`→`gap` |

- **Giá trị ô** (vd. `status` = `Đang trên đường`, `conclusion` = `Thiếu`) **chưa đổi** — vẫn là chữ tiếng Việt như MES trả; `status_map` vẫn khoá theo các giá trị này.
- Các trường của `gantt` / `timeline` (`start`, `date`, `bar_label`…) trỏ tới khoá mới (mục 4.11, 4.12).

**Hỏi sâu "vì sao lỗi / dừng tăng" (B11b2) — nhiều bảng trong một phản hồi.** Câu như *vì sao lỗi line FC01 tháng 9/2026 tăng?* trả **2–3 khối `table`** (`id` `t1`, `t2`, `t3`), mỗi khối có thêm hai trường:

- `title` — tiêu đề bảng, hiện phía trên bảng (vd. "Nghi phạm lỗi sản phẩm", "Nghi phạm linh kiện (đơn vị vật tư, xếp riêng)", "Nghi phạm dừng máy", "Lịch làm việc / nhân lực (kỳ xét so với nền)").
- `role` — `suspects` (bảng xếp hạng nghi phạm) hoặc `calendar_workforce` (bảng lịch / nhân lực, 2 dòng: kỳ xét và nền 28 ngày).

Hỏi về lỗi → 2 bảng nghi phạm (lỗi sản phẩm, linh kiện) **khác đơn vị, hạng đánh riêng — FE không được gộp hay cộng hai bảng**; hỏi về dừng → 1 bảng. Bảng không có nghi phạm thì không gửi (Sun nói rõ trong khối `text`). Cột của bảng nghi phạm: `rank`, `suspect_type`, `code`, `score` (tỷ lệ kỳ − nền), `period_rate`, `baseline_rate`, `ratio`, `period_qty`, `baseline_qty`, `unit`, `enough_sample` (boolean), `reached_from_line` (boolean hoặc `null` = không biết), `evidence_edges`, kèm `lineCode` (và `modelCode` khi lọc model). Bảng lịch: `window`, `days`, `days_with_calendar`, `days_without_calendar`, `plan_minutes_avg`, `overtime_minutes_avg`, `shifts`, `staffed_days`, `headcount_avg`, `staffing_coverage`, `output_qty`. Số không tính được là `null` → hiện `—`.

Câu hỏi sâu thiếu line → phản hồi `intent.source = "hoi_sau_line"`, câu hỏi lại nằm ở `chat_text` (có thể kèm danh sách line gợi ý). Không phân tích được từ kho (MES test, không token, kho lỗi…) → `intent.source = "hoi_sau_ve_duong_cu"`: Sun trả lời như câu hỏi thường về kết quả, đầu `chat_text` có một câu giải thích.

---

### 4.3 `chart` — biểu đồ

```json
{
  "type": "chart",
  "id": "c1",
  "data_ref": "t1",
  "chart_type": "bar",
  "x": "lineCode",
  "y": ["totalPlanQty", "totalDefectQty", "totalActualQty"],
  "value_type": "number",
  "series_labels": { "totalPlanQty": "Kế hoạch", "totalDefectQty": "Lỗi", "totalActualQty": "Thực tế" }
}
```

| Trường | Ý nghĩa |
|---|---|
| `data_ref` | `id` của khối `table` chứa dữ liệu. **Biểu đồ không mang dữ liệu riêng** — lấy `rows` của bảng đó. |
| `chart_type` | `bar` (cột) · `line` (đường) · `pie` (tròn) |
| `x` | Khóa cột làm trục ngang |
| `y` | Các khóa cột làm chuỗi giá trị (tối đa 4; `pie` chỉ 1) |
| `value_type` | `number` hoặc `percent` — đơn vị **trục dọc**. Sun đảm bảo mọi chuỗi trong `y` **cùng đơn vị**. |
| `series_labels` | Tên hiển thị trong chú giải |

- Thư viện gợi ý: **Recharts** hoặc **ECharts**.
- `value_type: "percent"` → nhãn trục thêm `%`.
- Giá trị cột dạng `percent` trong `rows` đã là số, dùng thẳng.
- **Vẫn vẽ bảng** bên dưới (khối `table` có trong cùng phản hồi) — người dùng cần số chính xác.
- Không vẽ được (thiếu thư viện, dữ liệu lỗi) → bỏ qua khối `chart`, bảng vẫn hiện.

---

### 4.4 `kpi` — thẻ số liệu

```json
{
  "type": "kpi",
  "items": [
    { "label": "Tổng mã vật tư",           "value": 115, "unit": "mã", "status": "neutral" },
    { "label": "Đủ",                       "value": 68,  "unit": "mã", "status": "ok" },
    { "label": "Đủ nếu hàng về đúng hẹn",  "value": 3,   "unit": "mã", "status": "warning" },
    { "label": "Thiếu, phải mua thêm",     "value": 44,  "unit": "mã", "status": "danger" }
  ]
}
```

- `label` và `unit` theo ngôn ngữ của câu hỏi (en: `Total material codes` · `Sufficient` · `Sufficient if deliveries arrive on time` · `Short, must buy more`, đơn vị `codes`; ko: `전체 자재 코드`…, đơn vị `개`).
- Hiển thị thành hàng thẻ ngang (xuống dòng trên màn hình hẹp).
- `status`: `ok` xanh · `warning` vàng · `danger` đỏ · `neutral` xám.
- Luôn đứng **trước** bảng tương ứng.

---

### 4.5 `notice` — thông báo

```json
[
  { "type": "text", "format": "markdown", "id": "txt1", "content": "Không kết nối được tới hệ thống MES lúc này..." },
  { "type": "notice", "level": "error", "code": "mes_unreachable", "message": "Không kết nối được tới hệ thống MES lúc này...", "text_ref": "txt1" }
]
```

`message` của `notice` luôn có trong khối `text` mà `text_ref` trỏ tới (B106, quy tắc 6): FE vẽ `notice` thì bỏ khối text đó; FE chưa vẽ `notice` vẫn hiện được thông điệp.
Hai khối `notice` cùng `message` trỏ chung **một** khối `text` (cùng `text_ref`), không có hai khối text trùng.

| `level` | Màu gợi ý |
|---|---|
| `info` | xanh dương nhạt |
| `warning` | vàng |
| `error` | đỏ nhạt |

| `code` | Nghĩa | FE nên làm gì |
|---|---|---|
| `time_defaulted` | Câu hỏi không nêu thời gian, Sun tự lấy tháng hiện tại. Kèm `period: {from, to}` | Hiển thị nhỏ phía trên câu trả lời |
| `no_permission` | **Tài khoản người dùng** không có quyền xem dữ liệu này trên MES | Hiện thông báo; **không** gợi ý thử lại |
| `mes_unauthorized` | Token **tích hợp** của Sun bị MES từ chối — lỗi hệ thống, không phải lỗi người dùng | Hiện thông báo; báo quản trị |
| `mes_unreachable` | Sun không kết nối được máy chủ MES | Cho nút "Thử lại" |
| `internal_error` | Sun gặp lỗi khi dựng phản hồi, hoặc không có chữ nào để trả lời (vd mô hình AI trả rỗng) — HTTP vẫn `200` (lỗi dựng phản hồi kèm `"error": "internal_error"`); `message` là câu cố định (tiếng Việt, như `detail` ở mục 6) khi đi cùng `"error": "internal_error"`; khi chỉ vì không còn khối nào có nội dung thì câu theo ngôn ngữ người hỏi (vi/en/ko), có khối `text` + `text_ref` như mọi `notice` | Hiện thông báo kèm `request_id` |

Khi có `notice` mức `error`, phản hồi **thường chỉ có** khối đó cùng khối `text` mang chữ của nó. Notice `dang_xu_ly` (gửi trùng câu đang chạy) cũng theo cùng bất biến.

`time_defaulted` chỉ được tách khi câu mặc định thời gian đứng đầu câu trả lời. Từ B98/B101, mọi câu trả lời có dữ liệu mở đầu bằng **dòng khung** (chỉ số · nhà máy · kỳ, vd "**OEE** · TMS · hôm qua 20/10/2026"); câu mặc định thời gian đứng **ngay sau** dòng khung (nó giải thích kỳ), nên thường không có khối này — câu nằm trong khối `text` theo thứ tự: khung → câu mặc định kỳ → cảnh báo đổi nghĩa số (vd "ℹ️ Đây là số toàn nhà máy…") → câu trả lời chính → ghi chú ℹ️/⚠️ → 🕒 / "Bộ lọc đã dùng". Cờ `time_note_first` cho biết câu đó có đứng đầu hay không.

---

### 4.6 `clarify` — Sun hỏi lại

Phản hồi hỏi lại luôn có **hai khối**: khối `text` (câu hỏi + các lựa chọn viết thành chữ, đúng ngôn ngữ người hỏi) rồi khối `clarify` (nút bấm) trỏ lại bằng `text_ref`:

```json
[
  { "type": "text", "format": "markdown", "id": "txt1",
    "content": "Bạn muốn xem dữ liệu nhà máy nào?\n• **TMS** hoặc **DJVN** — hệ thống production\n• **FAC01_CLOUD** hoặc **DJVN1_CLOUD** — hệ thống test trên cloud" },
  {
    "type": "clarify",
    "field": "factoryCode",
    "question": "Bạn muốn xem dữ liệu nhà máy nào?",
    "options": [
      { "label": "TMS",         "value": "TMS",         "group": "production" },
      { "label": "DJVN",        "value": "DJVN",        "group": "production" },
      { "label": "FAC01_CLOUD", "value": "FAC01_CLOUD", "group": "test" },
      { "label": "DJVN1_CLOUD", "value": "DJVN1_CLOUD", "group": "test" }
    ],
    "text_ref": "txt1"
  }
]
```

- **FE chưa vẽ `clarify`**: bỏ khối `clarify` (quy tắc 2) → khối `text` vẫn hiện câu hỏi và các lựa chọn bằng chữ. Không còn bong bóng trắng (B106).
- **FE vẽ `clarify`**: **không vẽ** khối `text` có `id` = `text_ref` (nút đã thay cho danh sách chữ), hiện `question` và **mỗi `option` là một nút**, có thể nhóm theo `group`. Không bỏ khối text thì câu hỏi hiện hai lần.
- Danh sách chữ trong khối text có thể ngắn hơn số nút: tên gọi ứng với nhiều mã chỉ liệt kê 8 dòng đầu + "và M mục khác"; nút thì đủ.
- Người dùng bấm → **gửi lại đúng câu hỏi trước đó** (FE tự giữ), đặt `context[field] = option.value`:

```js
send(lastUserInput, { ...context, [block.field]: option.value });
```

- **Không** gửi chữ "TMS" như một tin nhắn mới.
- Nếu trang MES luôn gửi `factoryCode` thì khối này hầu như không xuất hiện.

Các giá trị `field` hiện có — FE xử lý giống nhau (gửi lại câu cũ, `context[field] = option.value`), **trừ `ten_goi`: nối vào danh sách**:

| `field` | Khi nào | `option.value` |
|---|---|---|
| `factoryCode` | Câu hỏi dữ liệu chưa biết nhà máy | Mã nhà máy (`TMS`, `DJVN`, ...) |
| `period` | Câu hỏi dữ liệu không có mốc thời gian | Cụm thời gian (`hôm nay`, `tháng này`, ...) |
| `ten_goi` | Tên gọi trong câu ứng với **nhiều mã** (vd. "main box" TMS = 5 mã vật tư, "SHAFT" TMS = model hoặc công đoạn) | Mã đã chọn (`T695201-PB1-A`, `06S1`, ...) — **ngoại lệ:** FE **nối** vào danh sách, không ghi đè (xem dưới) |

Khối `ten_goi` (B07b) — mỗi nút hiển thị `mã — tên danh mục`, `group` là loại (`line`, `máy`, `model`, `vật tư`, `công đoạn`, `NCC`); như mọi khối `clarify`, đứng ngay sau khối `text` `txt1` mang câu hỏi + danh sách mã bằng chữ:

```json
{
  "type": "clarify",
  "field": "ten_goi",
  "question": "“main box” ứng với 5 mã khác nhau — bạn muốn xem mã nào?",
  "options": [
    { "label": "T695201-PB1-A — MAIN BOX", "value": "T695201-PB1-A", "group": "vật tư" },
    { "label": "10106-PB1-A — MAIN BOX",   "value": "10106-PB1-A",   "group": "vật tư" }
  ],
  "text_ref": "txt1"
}
```

`context.ten_goi` là **danh sách mã**. Bấm nút → **nối** mã vào danh sách đã gửi lần trước của cùng câu hỏi, **không ghi đè**:

```js
const chosen = [...(lastContext.ten_goi || []), option.value];
send(lastUserInput, { ...context, ten_goi: chosen });
```

- Một câu có thể có **hai tên mơ hồ** (vd. "tồn kho rear cover và main box"): Sun hỏi tên thứ nhất, FE gửi `["10106-C04"]`; Sun hỏi tiếp tên thứ hai, FE gửi `["10106-C04", "T695201-PB1-A"]` → có số. Ghi đè bằng mã cuối cùng thì Sun lại hỏi tên thứ nhất, lặp mãi.
- Mỗi mã chỉ chốt cho tên có mã đó trong danh sách lựa chọn; Sun chỉ hỏi tên còn mơ hồ.
- Chuỗi đơn (`ten_goi: "T695201-PB1-A"`) vẫn được nhận như danh sách một mã.
- Câu hỏi mới (người dùng gõ) thì **xoá** `ten_goi` khỏi context.
- Người dùng gõ sẵn mã nằm trong các lựa chọn (vd. "vật tư main box T695201-PB1-A") thì Sun chọn luôn mã đó, không hỏi.

---

### 4.7 `suggestions` — gợi ý câu hỏi tiếp

```json
{ "type": "suggestions", "items": [
  { "label": "Vẽ biểu đồ cột",   "query": "vẽ biểu đồ cột dựa theo dữ liệu trên" },
  { "label": "Phân tích kỹ hơn", "query": "phân tích kỹ hơn giúp mình" }
]}
```

- Hiện dạng nút nhỏ (chip) dưới câu trả lời. Bấm → gửi `query` như **tin nhắn mới** (hiện trong khung chat như người dùng gõ).
- Chỉ hiện dưới **tin nhắn mới nhất**; tin cũ nên ẩn gợi ý.

---

### 4.8 `file` — tải file

```json
{ "type": "file", "name": "sun-ket-qua.csv", "mime": "text/csv",
  "url": "/export/last-result.csv?session_id=FAC01-73-FAC01-...&user_id=nguyen.van.a%40dongjin.vn&lang=vi", "auth": "bearer",
  "label": "Tải bảng (CSV / Excel)" }
```

- `url` là **đường dẫn tương đối** → ghép với địa chỉ Sun: `http://113.161.32.179:18081` + `url`.
- `auth: "bearer"` → **phải gửi header `Authorization`**. Không dùng `<a href>` trơn (không gửi được header):

```js
const res = await fetch(SUN_BASE + block.url, { headers: { Authorization: `Bearer ${API_KEY}` } });
const blob = await res.blob();
const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: block.name });
a.click(); URL.revokeObjectURL(a.href);
```

- File CSV có BOM UTF-8 → mở thẳng bằng Excel không lỗi tiếng Việt.
- **Dòng tiêu đề CSV theo ngôn ngữ** của lượt hỏi: `url` kèm `lang` (`vi` / `en` / `ko`), tiêu đề = cùng nhãn cột như `label` của khối `table`. Thiếu `lang` → tiếng Việt; giá trị khác → tiếng Anh. `label` của khối `file` cũng theo ngôn ngữ (`Download table (CSV / Excel)` · `표 다운로드 (CSV / Excel)`).
- **Chỉ chủ phiên tải được** (cùng luật với `/history`): `url` đã kèm sẵn `user_id` (lấy từ `context.userId` lúc hỏi) — FE dùng nguyên `url`, không tự ghép. `user_id` khác chủ phiên / phiên không tồn tại → `404`; thiếu `user_id` → `422`; Sun tắt DB → `503`. Hỏi **không gửi `context.userId`** thì Sun **không trả** khối `file` (link sẽ luôn `404`).
- File là **bảng gần nhất của phiên**: bấm tải ở một tin nhắn cũ sẽ ra bảng mới nhất. Nên chỉ hiện nút tải ở tin mới nhất.

**File trong ô bảng (cột `type: "file"`)** — hiện có ở bảng *biên bản kiểm tra IQC/OQC*:

```json
{ "name": "IQC_GR00003292.pdf", "url": "/files/mes?factory=TMS&path=uploads%2F2026%2F06%2Fabc.pdf",
  "mime": "application/pdf", "auth": "bearer" }
```

- Tải giống khối `file` ở trên (`fetch` + `Authorization`). Có `context.mesToken` thì gửi thêm header `X-Mes-Token` để MES tự kiểm quyền.
- PDF: nên **mở ở tab mới** (`window.open(URL.createObjectURL(blob))`) thay vì tải xuống.
- File đi **qua Sun** chứ không dùng link gốc của MES, vì MES trả địa chỉ IP nội bộ (`172.16.x`) mà trình duyệt người dùng thường không vào được.
- Khác khối `file`: ô file **không** phụ thuộc phiên — tải được ở cả tin nhắn cũ.
- Mã lỗi: `403` không có quyền · `404` file không còn trên MES · `502` không kết nối được MES.

---

### 4.9 `source` — nguồn dữ liệu

```json
{ "type": "source", "entity": "defect_summary", "factory": "TMS",
  "period": { "from": "2026-08-01", "to": "2026-10-05" }, "row_count": 115,
  "origin": "kho+mes_api",
  "snapshot_date": "30/09",
  "fetched_at": "2026-10-05T14:32:10+07:00",
  "scope": { "lineCodes": ["L1", "L2"] },
  "method": [ { "metric": "defect_rate", "formula": "(defect_count / actual_production_qty) * 100", "unit": "percent" } ],
  "coverage": { "row_count": 115, "complete": false, "pages_read": 5, "total_pages": 12 },
  "data_url": "/export/last-result.csv?session_id=FAC01-73-FAC01-...&user_id=nguyen.van.a%40dongjin.vn" }
```

| Khoá | Ý nghĩa |
|---|---|
| `entity`, `factory`, `period`, `row_count` | Như cũ. |
| `origin` | `kho` (bản sao ngoại tuyến), `mes_api` (lấy trực tiếp từ MES) hoặc `kho+mes_api` (kỳ vắt sang tháng đang mở). `null` khi không rõ. |
| `snapshot_date` | Ngày bản sao kho (`dd/mm`). Chỉ có khi `origin` có `kho`; không rõ ngày thì `null` (không bịa). |
| `fetched_at` | Giờ lấy dữ liệu từ MES, ISO giờ VN (`+07:00`). Chỉ có khi `origin` có `mes_api`. |
| `scope` | Bộ lọc mã đã áp (line / model / công đoạn...), hoặc `null`. |
| `method` | Danh sách công thức của chỉ số (lấy từ ontology, không do AI sinh), hoặc `null`. |
| `coverage` | `complete: true` khi đọc đủ; `false` kèm `pages_read` / `total_pages` khi bảng bị cắt. |
| `data_url` | Link **"Xem dữ liệu"**: bảng CSV vừa trả (cùng URL khối `file`, tải bằng `fetch` + `Authorization` như mục 4.8, chỉ chủ phiên). `null` khi hỏi không kèm `context.userId`. |

Hiển thị một dòng chữ nhỏ, màu nhạt dưới bảng: *"Nguồn: TMS · 01/08/2026 – 05/10/2026 · 115 dòng · kho bản sao 30/09 + MES lúc 14:32 · chưa đủ (5/12 trang)"*. FE cũ bỏ qua các khoá mới vẫn chạy bình thường.

Response `/analyze` **không** còn trả `decision.auth` (token MES của người hỏi) và không có trường `data_source`; `data_warnings` (nếu có) chỉ gồm `pages`, `total_pages`, `reason`.

---

### 4.10 `ui_command` — thao tác lên bảng

```json
{ "type": "ui_command", "command": { "type": "hide_column", "column": "Mã công đoạn" } }
```

| `command.type` | Hành động |
|---|---|
| `hide_column` | Ẩn cột có `label` hoặc `key` khớp `column` ở **bảng gần nhất** trong khung chat |
| `show_column` | Hiện lại cột đó |

Không vẽ gì. Khớp tên cột **không phân biệt hoa thường**; không khớp thì bỏ qua. Lệnh không kèm câu trả lời nào khác thì Sun thêm khối `text` mô tả lệnh (vd "Ẩn cột “Mã công đoạn” trong bảng gần nhất.") — không có `text_ref`, FE luôn vẽ khối text này (bất biến, quy tắc 5).

---

### 4.11 `gantt` — lịch sản xuất

```json
{
  "type": "gantt", "id": "g1", "data_ref": "t1",
  "row_key": "lineCode", "row_label": "lineName",
  "bar_label": "po_no", "bar_detail": ["po_model", "po_plan_qty", "po_actual_qty"],
  "start": "planned_start", "end": "planned_end", "actual_start": "actual_start",
  "progress": "po_progress_percent", "status": "status",
  "status_map": { "Chưa chạy": "info", "Đang chạy": "warning", "Tạm dừng": "neutral",
                  "Hoàn thành": "ok", "Trễ so với kế hoạch": "danger" }
}
```

Mọi trường (trừ `type`, `id`, `data_ref`, `status_map`) là **khoá cột** (`key`) trong bảng `data_ref`; mỗi dòng của bảng là một thanh. Chữ hiển thị (tooltip, tiêu đề) lấy `label` của cột đó trong khối `table`. Lịch PO dùng `po_model` / `po_model_name` (không phải `model`: `model` là chiều của bảng sản lượng theo model).

| Trường | Dùng thế nào |
|---|---|
| `row_key` / `row_label` | Mỗi hàng Gantt là một line: gom theo `row_key`, hiển thị `row_label` |
| `start` / `end` | Hai đầu thanh (kiểu `datetime`, đã có múi giờ nhà máy) |
| `actual_start` | Có thể rỗng (lệnh chưa chạy). Có thì vẽ vạch nhỏ trên thanh |
| `progress` | Số 0–100+ (có thể **> 100** nếu làm vượt). Tô phần đã làm trong thanh |
| `status` + `status_map` | Màu thanh |
| `bar_label` / `bar_detail` | Chữ trên thanh / nội dung tooltip |

- Trục thời gian nên có vạch **"bây giờ"**. Khoảng thời gian lấy theo min/max của `start`/`end`.
- Thư viện gợi ý: `frappe-gantt`, `gantt-task-react`, hoặc ECharts (custom series). Không vẽ được → bỏ qua, bảng vẫn hiện.

---

### 4.12 `timeline` — dòng thời gian

```json
{
  "type": "timeline", "id": "tl1", "data_ref": "t1",
  "date": "eta", "secondary_date": "po_eta",
  "title": "material_name", "subtitle": "material_code",
  "detail": ["delivery_qty", "supplier", "inbound_no"],
  "group": "supplier", "status": "status",
  "status_map": { "Đang trên đường": "info", "Đã về": "ok", "Quá ETA chưa về": "danger" },
  "today_marker": true
}
```

Hiện dùng cho 2 loại dữ liệu:

| Câu hỏi | `date` | `secondary_date` | `status` có các giá trị |
|---|---|---|---|
| Hàng đang về | `eta` | `po_eta` (ngày cam kết ban đầu) | Đang trên đường · Quá ETA chưa về · Đã về |
| Lịch bảo trì | `planned_date` | `done_date` | Chưa làm · Quá hạn chưa làm · Đúng hạn · Trễ hạn |

Lịch bảo trì: `title` = `equipment_name`, `subtitle` = `equipment`, `detail` = `pm_type` · `pm_cycle` · `pm_no`, `group` = `equipment`.

- Mỗi dòng bảng là một mốc, đặt theo `date` (kiểu `date`, có thể rỗng → xếp cuối, ghi "chưa có ngày").
- `secondary_date` khác `date` thì vẽ mờ để thấy độ lệch (vd. ETA bị lùi so với PO).
- `group`: cho phép gom/lọc theo cột này (không bắt buộc).
- `today_marker: true` → vẽ vạch **hôm nay**; mốc quá hạn nằm bên trái vạch.
- Có thể dựng bằng danh sách dọc chia theo ngày — không cần thư viện.

---

### 4.13 `heatmap` — bảng màu hai chiều

```json
{
  "type": "heatmap", "id": "h1", "data_ref": "t1",
  "x": "date", "y": "lineCode", "y_label": "lineName",
  "value": "oee_pct", "value_type": "percent",
  "value_options": ["oee_pct", "oa_pct", "op_pct", "loss_minutes"],
  "lower_is_better": false
}
```

Sun tự thêm khối này khi bảng là dạng **đối tượng × thời gian** (line/máy/model × ngày/tháng/tuần/ca), có ít nhất 2×2 ô và mỗi cặp chỉ một dòng. Không thêm khi người dùng đã yêu cầu biểu đồ (`chart`).

| Trường | Dùng thế nào |
|---|---|
| `x` / `y` | Cột làm trục ngang / trục dọc. `y_label` (có thể `null`) là cột tên hiển thị cho `y` |
| `value` | Cột tô màu mặc định |
| `value_options` | Các cột số khác người dùng có thể chọn đổi (dropdown) |
| `value_type` | `percent` hoặc `number` — cách in số trong ô |
| `lower_is_better` | `true` (lỗi, dừng máy) → **đảo thang màu**: thấp xanh, cao đỏ |

- Ô không có dòng tương ứng → để trống (xám), **không** hiển thị 0.
- Giá trị > 100% (vd. OP 297%) là dữ liệu thật — tô màu cực đại và vẫn in đúng số.
- Nên hiển thị như **một chế độ xem khác của bảng** (tab "Bảng | Bản đồ nhiệt") thay vì vẽ thêm bên dưới.
- Đổi `value` khi chọn trong `value_options` → cập nhật ngay thang màu (min/max của cột đó) — **tính ở FE**, không gọi lại Sun.

---

### 4.14 `link` — mở màn hình MES

```json
{
  "type": "link",
  "items": [
    { "label": "Mở trên MES: Báo cáo tồn kho", "screen": "PP05010103", "factory": "FAC01-6",
      "path": "/pages/PP05010103?factory=FAC01-6",
      "url": "http://192.168.1.49/pages/PP05010103?factory=FAC01-6", "target": "mes" }
  ]
}
```

- Chat box **nằm trong MES** → dùng `path` với router của MES (`navigate(item.path)`), không tải lại trang, không phụ thuộc MES chạy ở địa chỉ nào.
- `url` là địa chỉ đầy đủ, dùng khi mở ở tab mới hoặc khi chat box chạy ngoài MES.
- Hiện dạng nút nhỏ/đường dẫn ngay dưới câu trả lời; nhiều `items` → nhiều nút.
- Có cả khi **không có dòng dữ liệu nào**, để người dùng tự kiểm tra trên MES.

Ánh xạ hiện tại:

| Loại dữ liệu | Màn hình MES |
|---|---|
| Sản lượng, lịch sản xuất | `PP01010101` |
| Lỗi công đoạn | `PP03020304` |
| Kế hoạch nhu cầu | `PP01020101` |
| Nhập kho / Xuất kho | `PP01020103` / `PP01020104` |
| Dừng máy | `PP04010201`, `PP02030101` |
| OEE | `PP02030101`, `MD01010203` (lịch làm việc) |
| Kiểm tra IQC/PQC/OQC, biên bản kiểm tra | `PP03010101` |
| Bảo trì, lịch bảo trì | `PP04040102` |
| Tồn kho | `PP05010103`, `PP05010102` (trên line), `PP05010106` (ở NCC) |
| Cân đối vật tư | `PP01020101` (nhu cầu), `PP05010103`, `MM01010601` |
| Hàng đang về | `MM01010601` |

Bảng trên là **nút dẫn** sang MES, không phải danh sách quyền. Riêng **OEE**, token người dùng (`context.mesToken`) phải có quyền đọc đủ **4 màn hình**: `MD01010203` (lịch làm việc), `PP02030101` (dừng line), `PP01010101` (lệnh SX + lượt quét sản lượng theo ngày quét, B08d) và `PP03020304` (lỗi công đoạn). Thiếu `PP01010101` thì MES trả 0 lượt quét → OP/OEE = `null`, OQ rỗng, kèm ghi chú "có thể thiếu quyền PP01010101 hoặc chưa có lượt quét" (Sun không phân biệt được hai trường hợp); thiếu `PP03020304` thì OQ tính như không có lỗi (MES trả bảng rỗng, không báo lỗi — xem mục 7).

Địa chỉ gốc: TMS / DJVN → `http://192.168.1.49`; môi trường cloud/test → `http://113.161.32.179:9080`. Tham số `factory`: TMS = `FAC01-6`, DJVN = `DJVN1-13`.

---

## 5. Các loại dữ liệu chưa có

Sun **chưa phát ra** các khối dưới đây. Gặp `type` chưa hỗ trợ thì **bỏ qua**, như quy tắc ở mục 4.

| `type` (dự kiến) | Hiển thị | Tình trạng |
|---|---|---|
| `image` | Ảnh (có thể phóng to) | Ảnh lỗi sản phẩm, bản vẽ. *Kiểm tra 17/09/2026: MES **chưa lưu ảnh** — chỉ có biên bản kiểm tra dạng PDF, đã trả qua cột `file` (mục 4.8)* |
| `action` | Nút hành động **có xác nhận** | Sun đề xuất thao tác ghi dữ liệu (vd. tạo yêu cầu mua) — người dùng bấm xác nhận, Sun không tự ghi. Chưa làm |
| `attachment` (chiều gửi lên) | Người dùng đính kèm ảnh / file | *Chưa làm được: nhà cung cấp AI hiện dùng không có model đọc ảnh* |

---

## 6. Xử lý lỗi, thời gian chờ, giới hạn

| HTTP | Nghĩa | FE làm gì |
|---|---|---|
| `200` | Thành công (kể cả khi có `notice` lỗi bên trong) | Vẽ `blocks` |
| `400` | Thiếu `input` | Lỗi lập trình — kiểm tra thân yêu cầu |
| `401` / `403` | Thiếu / sai API key | Lỗi cấu hình — báo quản trị |
| `429` | Gửi quá nhanh | Chờ vài giây rồi thử lại, không thử liên tục |
| `5xx` / hết thời gian | Sun gặp sự cố | Hiện "Sun đang bận, thử lại sau" + nút Thử lại |

- Thân lỗi `5xx` của `/analyze`: `{"error": "internal_error" | "llm_unavailable" | "upstream_timeout", "detail": "<câu chung tiếng Việt>", "request_id": "..."}` (`500` / `503` / `504`). `detail` là **câu cố định**, không chứa chi tiết kỹ thuật (địa chỉ máy chủ, đường dẫn API) — FE hiện theo `error`, kèm `request_id` (cùng loại mã với phản hồi thành công, mục 3) để bộ phận hỗ trợ tra log; chi tiết lỗi chỉ nằm ở nhật ký Sun, đã che khoá/mật khẩu. `503 llm_unavailable` có header `Retry-After: 2`.
- Lỗi không qua Sun (proxy, mất mạng, hết thời gian chờ phía FE) có thể không có thân JSON / không có `request_id` — FE vẫn hiện "Sun đang bận" và không đòi `request_id`.
- **Thời gian chờ phía FE: 180 giây.** Đa số câu dưới 20 giây, nhưng phân tích bảng lớn có thể tới 60 giây.
- Trong lúc chờ: hiện chỉ báo "Sun đang trả lời…", **khóa ô nhập** để tránh gửi chồng.
- Hỏi tiếp bằng `session_id` của người khác **không** báo lỗi: Sun trả `200` với `session_id` mới (cuộc trò chuyện trống). FE dùng `session_id` trong phản hồi, đừng giữ mã cũ.
- **Không** tự động thử lại câu đã gửi — Sun ghi nhận mỗi lần gọi để tính phí.
- Gửi trùng **cùng câu, cùng `session_id`, cùng người dùng** trong vài giây (nhấp đúp, mạng chậm gửi lại): Sun chỉ xử lý một lần, lần gửi sau nhận lại **đúng phản hồi** của lần trước (cùng `request_id`). Hợp đồng không đổi. Nếu lần trước còn chạy quá 30 giây, lần sau nhận `notice` `dang_xu_ly` ("Sun đang xử lý câu này…") — chờ rồi hỏi lại.
- CORS: Sun chỉ nhận từ các địa chỉ đã khai báo. Hiện có `http://192.168.1.49` (MES production), `http://113.161.32.179:9080` (MES Test) và máy dev trong mạng `192.168.1.x`. Trang MES chạy ở địa chỉ khác → báo bên Sun thêm vào, nếu không trình duyệt sẽ chặn (lỗi này hiện ra là `error_occurred_when_calling_ai`, không phải lỗi của Sun).

---

## 6b. Lịch sử chat theo người dùng

Sun lưu **nguyên văn** mọi câu trả lời (đủ các khối `blocks`), nên FE hiển thị lại lịch sử **giống hệt lúc hỏi** bằng chính bộ vẽ khối ở mục 4 — không cần viết giao diện riêng.

Cả 3 API dùng cùng API key với `/analyze` và **bắt buộc `user_id`** (email, trùng `context.userId`). Người dùng chỉ xem / xóa được cuộc trò chuyện **của chính mình**; hỏi cuộc của người khác trả `404`.

### 6b.1 Danh sách cuộc trò chuyện

`GET /history/conversations?user_id=<email>&limit=30&offset=0[&factory=TMS]`

```json
{
  "user_id": "nguyen.van.a@dongjin.vn",
  "total": 12, "limit": 30, "offset": 0,
  "items": [
    {
      "session_id": "FAC01-73-FAC01-f62f7027-...",
      "title": "sản lượng tháng 8 theo line",
      "factory_code": "TMS",
      "created_at": "2026-09-17T05:20:11Z",
      "updated_at": "2026-09-17T05:24:40Z",
      "message_count": 6,
      "last_message_preview": "Biểu đồ cột theo **lineCode** cho bảng bạn vừa xem..."
    }
  ]
}
```

- Sắp xếp **mới nhất lên đầu** (`updated_at`). `title` = câu hỏi đầu tiên (tối đa 80 ký tự).
- Thời gian là **UTC** (`Z`) → FE đổi sang giờ Việt Nam khi hiển thị.
- `limit` tối đa 100; dùng `offset` để tải thêm khi cuộn.

### 6b.2 Mở lại một cuộc trò chuyện

`GET /history/conversations/<session_id>?user_id=<email>`

```json
{
  "session_id": "FAC01-73-FAC01-f62f7027-...",
  "factory_code": "TMS",
  "messages": [
    { "id": 901, "role": "user", "created_at": "2026-09-17T05:20:11Z", "request_id": "a386ae67a9b74449",
      "content": "sản lượng tháng 8 theo line" },
    { "id": 902, "role": "assistant", "created_at": "2026-09-17T05:20:15Z", "request_id": "a386ae67a9b74449",
      "feedback": "up",
      "response": { "response_version": 2, "request_id": "a386ae67a9b74449",
                    "blocks": [ { "type": "text", "...": "..." }, { "type": "table", "...": "..." } ],
                    "usage": { "total_tokens": 4491 } } }
  ]
}
```

- `role: "user"` → hiển thị `content` như bong bóng tin nhắn người dùng.
- `role: "assistant"` → đưa `response` vào **đúng bộ vẽ khối** như phản hồi `/analyze` (component `SunMessage` ở mục 9.2).
- Tin nhắn **cũ trước ngày 17/09/2026** chưa lưu khối: `response` có `"legacy": true` và chỉ một khối `text`.
- Mỗi tin `assistant` có thêm `"feedback": "up" | "down" | null` — phiếu người dùng này đã bấm (mục 6c) → tô sáng nút tương ứng khi mở lại.
- Khi xem lịch sử: **ẩn** `suggestions` và `file` ở mọi tin (truyền `isLatest=false`) — nút tải file luôn ra bảng mới nhất của phiên, không phải bảng của tin cũ.
- **Hỏi tiếp trong cuộc cũ:** đặt `context.session_id` = `session_id` của cuộc đó rồi gọi `/analyze` như bình thường — Sun nhớ ngữ cảnh (nhà máy, kỳ, chủ đề) của cuộc đó.

### 6b.3 Xóa cuộc trò chuyện

`DELETE /history/conversations/<session_id>?user_id=<email>` → `{ "ok": true }`

- Xóa khỏi lịch sử và xóa luôn ngữ cảnh / bảng tạm của phiên đó.
- **Nhật ký tính phí vẫn giữ** — xóa lịch sử không làm mất số liệu thu phí.
- Nên hỏi xác nhận trước khi xóa.

### 6b.4 Gợi ý giao diện

- Cột trái (hoặc menu trượt trong widget): danh sách cuộc trò chuyện, nhóm "Hôm nay / 7 ngày qua / Cũ hơn".
- Nút **"Cuộc trò chuyện mới"** → tạo `session_id` mới, khung chat trống.
- Bấm một cuộc → tải chi tiết, vẽ lại, cho hỏi tiếp.

---

## 6c. Đánh giá câu trả lời 👍 / 👎

Dưới **mỗi** câu trả lời của Sun đặt hai nút 👍 / 👎. Phiếu giúp bên Sun tìm ra câu trả lời sai để sửa — đây là nguồn chính để Sun tự rà và cải tiến.

`POST /feedback` — cùng API key với `/analyze` (header `Authorization: Bearer <key>`).

```json
{
  "user_id": "nguyen.van.a@dongjin.vn",
  "request_id": "a386ae67a9b74449",
  "vote": "down",
  "ly_do": "Số tháng 8 lệch với báo cáo line 3"
}
```

→ `200 { "ok": true, "request_id": "a386ae67a9b74449", "vote": "down" }`

| Trường | Bắt buộc | Ghi chú |
|---|---|---|
| `user_id` | có | Email, **trùng `context.userId`** đã gửi khi hỏi |
| `request_id` | có | Lấy từ `request_id` của phản hồi `/analyze` (mục 3), hoặc của tin `assistant` trong `/history/conversations/<session_id>` (mục 6b.2) |
| `vote` | có | Chỉ `"up"` hoặc `"down"` (chữ thường) |
| `ly_do` | không | Ô nhập tuỳ chọn, **tối đa 500 ký tự** (sau khi bỏ khoảng trắng đầu/cuối). Để trống → không lưu lý do |

- **Bấm lại = ghi đè:** mỗi người chỉ có một phiếu cho một câu trả lời. Đổi 👍 sang 👎 (hoặc sửa lý do) cứ gọi lại; phiếu mới thay phiếu cũ, kể cả `ly_do` (không gửi `ly_do` → lý do cũ bị xoá).
- Chỉ đánh giá được câu trả lời **của chính người đó**, trong cuộc trò chuyện có gửi `session_id` + `userId` lúc hỏi.
- **Xoá cuộc trò chuyện (6b.3) KHÔNG xoá phiếu** — phiếu được giữ lại để bên Sun rà soát. Sau khi xoá thì không bỏ phiếu mới cho các câu của cuộc đó được nữa (`404`).
- Mở lại lịch sử: trường `feedback` của tin `assistant` cho biết nút nào đã bấm.
- Gợi ý giao diện: bấm 👎 → mở ô "Sai ở đâu? (không bắt buộc)" có đếm ký tự /500; bấm 👍 → gửi ngay. Khoá nút trong lúc gửi; lỗi thì để nút về trạng thái cũ, không tự gửi lại liên tục.

| HTTP | Nghĩa | FE làm gì |
|---|---|---|
| `200` | Đã lưu | Tô sáng nút đã chọn |
| `401` / `403` | Thiếu / sai API key | Lỗi cấu hình — báo quản trị |
| `404` | Không có câu trả lời này **hoặc** không phải của người dùng này (một câu báo chung, cố ý không phân biệt) | Ẩn nút đánh giá ở tin đó |
| `422` | `vote` khác `up`/`down`, `ly_do` quá 500 ký tự hoặc chứa ký tự NUL, thiếu trường, body không phải JSON | Lỗi lập trình / chặn ở ô nhập |
| `503` | Cơ sở dữ liệu của Sun đang tắt | Hiện "chưa gửi được, thử lại sau" |

```jsx
export async function voteSun(apiKey, userId, requestId, vote, lyDo) {
  const res = await fetch(`${SUN_BASE}/feedback`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${apiKey}` },
    body: JSON.stringify({ user_id: userId, request_id: requestId, vote, ly_do: lyDo?.trim() || undefined }),
  });
  if (!res.ok) throw new Error(`Sun feedback HTTP ${res.status}`);
  return res.json(); // { ok, request_id, vote }
}
```

## 6d. Hồ sơ cá nhân: chuyền / model / nhà máy của tôi

Mỗi người tự khai chuyền, model, nhà máy mặc định của mình, sau đó hỏi được "sản lượng **chuyền tôi** tuần này". Hồ sơ **không mở rộng quyền**: Sun vẫn gọi MES bằng `context.mesToken` của người hỏi. Nhà máy trong hồ sơ chỉ là mặc định, dùng khi câu hỏi, `context.factoryCode` và phiên đều không có nhà máy. Mã gõ thẳng trong câu ("line CA01") luôn được ưu tiên hơn hồ sơ.

**Cách 1 — khai ngay trong chat** (FE không cần làm gì thêm). Sun trả lời bằng câu cố định, không qua LLM; `intent.source = "ca_nhan"`:

| Người dùng gõ | Sun làm |
|---|---|
| `chuyền của tôi là line rotor a` / `chuyền của tôi là RA01 ở TMS` / `my line is RA01` | Lưu mã chuyền (kiểm theo danh mục tên gọi của nhà máy) |
| `model của tôi là ROTOR BELL` | Lưu mã model |
| `nhà máy của tôi là TMS` / `my factory is DJVN` | Lưu nhà máy. **Đổi nhà máy thì chuyền/model cũ bị bỏ** |
| `hồ sơ của tôi` / `chuyền của tôi là gì` | Đọc lại hồ sơ |
| `quên chuyền của tôi` / `quên hồ sơ của tôi` | Xoá một trường / cả hồ sơ |

Tên không rõ (ứng với nhiều mã, hoặc có ở cả hai nhà máy) → Sun hỏi lại kèm danh sách mã (`decision.mode = "clarify"`). Muốn khai được thì tin `/analyze` phải có `context.userId`.

**Cách 2 — màn hình cài đặt gọi `/profile`** (cùng API key với `/analyze`, header `Authorization: Bearer <key>`). `user_id` theo **cùng luật với `/feedback`** (trùng `context.userId`, tối đa 100 ký tự). Mỗi lệnh chỉ đọc/sửa hồ sơ của đúng `user_id` gửi lên.

- `GET /profile?user_id=<email>` → `200 { "user_id", "factory_code", "line_code", "model_code", "updated_at" }`. Chưa khai thì các trường là `null`.
- `PUT /profile` với body `{ "user_id": "...", "factory_code": "FAC01", "line_code": "RA01", "model_code": null }`:
  - **Không gửi** một trường = giữ nguyên; gửi `null` hoặc `""` = xoá trường đó. Phải có ít nhất một trong ba trường.
  - `factory_code` là mã API: `FAC01` (TMS) hoặc `DJVN1` (DJVN).
  - `line_code` / `model_code` nhận mã hoặc tên gọi, được kiểm theo danh mục tên gọi của nhà máy trong hồ sơ. Sun lưu **mã**.
  - Trả về hồ sơ sau khi sửa (cùng dạng `GET`).
- `DELETE /profile?user_id=<email>` → `200 { "ok": true, "user_id" }`.

| HTTP | Nghĩa | FE làm gì |
|---|---|---|
| `200` | OK | Hiện hồ sơ |
| `401` / `403` | Thiếu / sai API key | Lỗi cấu hình — báo quản trị |
| `422` | Body không phải JSON, thiếu `user_id`, không có trường nào, nhà máy lạ, tên ứng với nhiều mã (`detail` liệt kê mã), mã có ở nhiều nhà máy (gửi kèm `factory_code`), mã không có trong danh mục | Hiện `detail` cạnh ô nhập |
| `503` | Cơ sở dữ liệu của Sun đang tắt | Hiện "chưa lưu được, thử lại sau" |

**Khi người dùng hỏi "chuyền tôi" mà chưa khai:** phản hồi `/analyze` có `needs_profile: true`, `profile_field: "line" | "model" | "factory"`, `decision.mode = "clarify"`, `intent.source = "ca_nhan"`, cùng khối `clarify` có `field: "profile"`, `profile_field`, `question` (câu hướng dẫn khai, ví dụ "chuyền của tôi là …") và `options: []`. FE hiện câu hỏi như mọi khối `clarify` (mục 4.6). Có thể thêm nút mở màn hình hồ sơ (gọi `PUT /profile`). Sun cũng hỏi lại theo cách này khi chuyền trong hồ sơ thuộc nhà máy khác với nhà máy đang hỏi, hoặc tin nhắn thiếu `context.userId`.

Khi Sun dùng hồ sơ để trả lời, câu trả lời có một dòng ghi chú (ví dụ "Chuyền của bạn: RA01 (theo hồ sơ cá nhân).") để người dùng biết Sun đã lọc theo gì.

---

## 7. Phân quyền theo người dùng

Khi `context.mesToken` có giá trị, Sun gọi MES **bằng chính token đó** → người dùng chỉ thấy dữ liệu mình có quyền.

- MES từ chối → khối `notice` với `code: "no_permission"`.
- Kết quả rỗng khi chạy bằng quyền người dùng → Sun ghi rõ *"có thể do chưa có số liệu, hoặc tài khoản chưa được cấp quyền"*. MES hiện trả **bảng rỗng** chứ không trả lỗi cho dữ liệu ngoài quyền, nên Sun không thể khẳng định chắc.
- Không gửi `mesToken` → Sun dùng token dịch vụ (thấy toàn bộ dữ liệu).
- Khoá có mà rỗng (`""`, `null`, chỉ khoảng trắng — vd. chưa đăng nhập) cũng tính là không gửi.
- **Gửi `mesToken` mà giá trị hỏng** (`"Bearer "` trống, chỉ ký tự vô hình, có ký tự ngoài ASCII / khoảng trắng / xuống dòng ở giữa, kiểu số / object / mảng) → Sun **không** gọi MES và **không** dùng token dịch vụ thay: `/analyze` trả `error: "no_permission"`, `/files/mes` với `X-Mes-Token` hỏng trả `403` (B62, 19/10/2026). Nhiều khoá / nhiều header `X-Mes-Token` thì giá trị hợp lệ đầu tiên được dùng. `"Bearer xyz"`, `"bearer xyz"`, `"Bearer Bearer xyz"` đều được hiểu là `xyz`.

> ⚠️ **Cần bên MES backend xử lý:** kiểm tra ngày 16/09/2026 trên TMS production, **2 API trả dữ liệu thật dù không có token nào**: `/productionOrder/search` và `/stock-movement/search-adjustment`. Chưa vá thì phân quyền theo token **không có tác dụng** với sản lượng và chi tiết tồn kho.

---

## 8. Bảo mật

1. **API key MES đang nằm trong mã FE** → ai mở DevTools cũng thấy. Chấp nhận được trong giai đoạn thử nghiệm nội bộ. Khi mở rộng, nên chuyển sang gọi **qua backend MES** (backend MES giữ key, gắn `userId`/`mesToken` từ phiên đăng nhập, rồi chuyển tiếp tới Sun) — người dùng không tự khai `userId` giả được.
2. `userId` **dùng để tính phí** → lấy từ phiên đăng nhập MES, không lấy từ ô nhập liệu.
3. Không lưu `mesToken` vào `localStorage`.
4. Hiển thị Markdown **không** bật HTML thô (mục 4.1).

---

## 9. Mã mẫu React

### 9.1 Gọi Sun

```jsx
const SUN_BASE = "http://113.161.32.179:18081";

export async function askSun(input, context, apiKey, signal) {
  const res = await fetch(`${SUN_BASE}/analyze`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${apiKey}` },
    body: JSON.stringify({ input, context }),
    signal, // AbortController với timeout 180s
  });
  if (!res.ok) throw new Error(`Sun HTTP ${res.status}`);
  return res.json();
}
```

### 9.2 Vẽ khối

```jsx
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

export function SunMessage({ payload, isLatest, onSend, onResendWith }) {
  if (payload?.response_version !== 2) {
    return <ReactMarkdown remarkPlugins={[remarkGfm]}>{payload?.chat_text || ""}</ReactMarkdown>;
  }
  const tables = Object.fromEntries(
    payload.blocks.filter((b) => b.type === "table").map((b) => [b.id, b])
  );
  // Quy tắc 6: khối text mà một khối FE vẽ được đã thay (text_ref) thì không vẽ lại.
  // Chỉ ghi vào VE_DUOC loại khối FE này thực sự vẽ — chưa vẽ clarify thì bỏ "clarify" khỏi đây.
  const VE_DUOC = new Set(["clarify", "notice"]);
  const thay = new Set(
    payload.blocks.filter((b) => b.text_ref && VE_DUOC.has(b.type)).map((b) => b.text_ref)
  );
  return payload.blocks.map((b, i) => {
    switch (b.type) {
      case "text":        return b.id && thay.has(b.id) ? null : <ReactMarkdown key={i} remarkPlugins={[remarkGfm]}>{b.content}</ReactMarkdown>;
      case "table":       return <SunTable key={i} block={b} />;
      case "chart":       return tables[b.data_ref] ? <SunChart key={i} block={b} table={tables[b.data_ref]} /> : null;
      case "kpi":         return <SunKpi key={i} items={b.items} />;
      case "notice":      return <SunNotice key={i} block={b} />;
      case "clarify":     return <SunClarify key={i} block={b} onPick={(v) => onResendWith({ [b.field]: v })} />;
      case "suggestions": return isLatest ? <SunChips key={i} items={b.items} onPick={onSend} /> : null;
      case "file":        return isLatest ? <SunFileButton key={i} block={b} /> : null;
      case "source":      return <SunSource key={i} block={b} />;
      case "gantt":       return tables[b.data_ref] ? <SunGantt key={i} block={b} table={tables[b.data_ref]} /> : null;
      case "timeline":    return tables[b.data_ref] ? <SunTimeline key={i} block={b} table={tables[b.data_ref]} /> : null;
      case "heatmap":     return tables[b.data_ref] ? <SunHeatmap key={i} block={b} table={tables[b.data_ref]} /> : null;
      case "link":        return <SunLinks key={i} items={b.items} />; // navigate(item.path) bằng router MES
      case "ui_command":  return null; // xử lý ở tầng danh sách tin nhắn: áp lên bảng gần nhất
      default:            return null; // loại khối chưa hỗ trợ: bỏ qua
    }
  });
}
```

### 9.3 Định dạng ô bảng

```jsx
const nf = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 2 });

export function formatCell(value, col) {
  if (value === null || value === undefined || value === "") return "—";
  switch (col.type) {
    case "number":  return nf.format(value);
    case "percent": return `${nf.format(value)}%`;
    case "date":    return value.slice(0, 10).split("-").reverse().join("/");
    case "datetime": return new Date(value).toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh",
                       day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
    case "file":    return <SunFileCell file={value} />; // fetch + Authorization (+ X-Mes-Token), mở PDF tab mới
    case "month":   { const [y, m] = value.split("-"); return `${m}/${y}`; }
    case "list":    return Array.isArray(value) ? value.join(", ") : String(value);
    case "boolean": return value ? "✓" : "—";
    case "status":  return <span className={`sun-status sun-status--${col.status_map?.[value] || "neutral"}`}>{value}</span>;
    default:        return String(value);
  }
}
```

---

## 10. Danh sách kiểm tra & câu hỏi thử

### Kiểm tra trước khi bàn giao

- [ ] Gửi đủ `session_id`, `locale`, `factoryCode`, `userId` (email), `userName`
- [ ] `session_id` giữ nguyên trong một cuộc trò chuyện, đổi khi bấm "cuộc trò chuyện mới"
- [ ] Vẽ theo `blocks`, bỏ qua `type` chưa biết
- [ ] Khối `text` có `id` mà khối `clarify` / `notice` FE vẽ được trỏ tới (`text_ref`) thì không vẽ lại; chỉ vẽ `text` vẫn đủ ý (B106)
- [ ] Markdown có bảng, không bật HTML thô
- [ ] Bảng: định dạng đủ 10 kiểu cột (thêm `datetime`, `file`), ẩn cột `hidden`, cuộn ngang, phân trang/cuộn ảo khi >50 dòng
- [ ] Biểu đồ lấy dữ liệu từ `data_ref`, trục theo `value_type`, vẫn hiện bảng
- [ ] `gantt` / `timeline` / `heatmap` lấy dữ liệu từ `data_ref`; heatmap đảo màu khi `lower_is_better`
- [ ] `link` điều hướng bằng router MES theo `path`
- [ ] Ô `file` tải bằng `fetch` + `Authorization`, PDF mở tab mới
- [ ] `clarify` gửi lại câu cũ kèm lựa chọn, không gửi lựa chọn như tin nhắn mới
- [ ] `suggestions` và `file` chỉ ở tin mới nhất
- [ ] Tải file bằng `fetch` + header `Authorization`
- [ ] Chờ tối đa 180s, khóa ô nhập khi đang chờ, không tự thử lại
- [ ] Hiện `request_id` để người dùng báo lỗi
- [ ] Lịch sử: danh sách, mở lại (vẽ bằng cùng bộ vẽ khối, ẩn `suggestions`/`file`), hỏi tiếp trong cuộc cũ, xóa có xác nhận
- [ ] Nút 👍 / 👎 dưới mỗi câu trả lời gọi `POST /feedback` với `request_id` của tin đó; ô lý do tuỳ chọn ≤ 500 ký tự; bấm lại thì ghi đè; mở lại lịch sử thì tô theo `feedback`; `404` → ẩn nút

### Câu hỏi thử cho từng loại khối

| Gõ vào Sun | Kỳ vọng |
|---|---|
| `Hello` | chỉ `text`, tiếng Việt |
| `sản lượng tháng 8 theo line` | `text` + `table` + `file` + `source` + `suggestions` |
| *(tiếp)* `vẽ biểu đồ cột dựa theo dữ liệu trên` | có `chart` (`value_type: number`) |
| *(tiếp)* `vẽ biểu đồ tỷ lệ đạt theo line` | có `chart` (`value_type: percent`) |
| `với lượng hàng còn lại thì tháng 9 có đủ hay không` | `kpi` + `text` + `table` có cột `status` |
| `sản lượng hôm nay` (**không** gửi `factoryCode`) | `text` (câu hỏi + 4 nhà máy bằng chữ) + `clarify` với 4 nút, `text_ref` trỏ khối text |
| `bỏ cột Tên line đi` | `text` mô tả lệnh + `ui_command` |
| `ngoài sản lượng bạn còn cung cấp được gì` | `text` liệt kê các loại dữ liệu |
| `tồn kho tháng 9` | `text` + `table` (tồn kho / trên line / ở NCC theo vật tư) |
| gửi `mesToken` sai + hỏi `tồn kho tháng 9` | `text` + `notice` với `code: no_permission` (`text_ref`) |
| `lịch sản xuất tuần này` | `table` (cột `datetime`, `status`) + `gantt` + `link` → `PP01010101` |
| `hàng đang về` | `table` + `timeline` (theo `ETA`) + `link` → `MM01010601` |
| `lịch bảo trì tháng 7` | `table` + `timeline` (theo `planned_date`) + `link` → `PP04040102` |
| `biên bản kiểm tra IQC tháng 6` | `table` có cột `file` — bấm mở được PDF |
| `OEE theo line theo ngày tháng 8` | `table` + `heatmap` (`x: date`, `y: line`, `value: oee_pct`) |
| `top 5 lỗi tháng 8` | `table` + `link` → `PP03020304` |

Các câu trên đã chạy thật trên TMS ngày 17/09/2026 và cho đúng các khối như mô tả.
