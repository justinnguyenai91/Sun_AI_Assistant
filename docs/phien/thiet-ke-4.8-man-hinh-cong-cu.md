# Thiết kế 4.8 — 7.3-D trên một bộ não: màn hình MES = một công cụ trong tools.yaml

S2 13/11, chờ GS duyệt (GS E226 (2)). Code ở 4.11 (M3), sau khi GS duyệt thiết kế này, 4.6 được chủ SP duyệt và 4.10 (b) đã gộp.

## 1. Nguyên tắc (theo E226 + kế hoạch mục 7)

- **Một bộ não:** câu hỏi về màn hình đi cùng đường với mọi câu khác: phiếu → bộ chọn LLM chọn công cụ → `_validate` → bộ thực thi → khung trả lời. **Không** thêm regex hay cổng định tuyến trước bộ chọn, **không** thêm nhánh riêng trong app.py.
- **Sau cờ `HOI_MAN_HINH`** (mặc định tắt). Khi cờ tắt, prompt LLM nhận phải **trùng từng byte** với hiện nay. Kiểm bằng `gs_van_tay_prompt.sh` (vân tay không đổi). Khi bật cờ thì prompt đổi, nên phải có dòng DUYET PROMPT (E41) trước khi bật ở bất kỳ đâu, kể cả container nghiệm thu 7.3-N.
- **Chỉ đọc:** đi qua `read_client.read_screen_api` sẵn có: chỉ GET, danh sách trắng 7.1, chặn đường ghi, tối đa 3 lời gọi mỗi lượt, quét bí mật, nhật ký không giá trị. Dùng token người hỏi. Có cổng role từ 4.10 (b).
- **Số từ dữ liệu**, thiếu dữ kiện thì hỏi lại (luật 5, 6). Không đặt mặc định ngầm, kể cả "hôm nay".

## 2. Công cụ mới trong tools.yaml

```yaml
  - name: man_hinh            # screen read
    entity: mes_screen
    requires_flag: HOI_MAN_HINH
    metrics: []
    desc: "..."
    contract: "It reads the data a named MES screen shows, for the asking user's role. Use it only when the question names a MES screen (screen code such as PP01010101, the menu name, or 'on the screen ...'). Do not use it for questions that do not name a screen; the domain tools answer those."
    args:
      screen: "Screen name or code exactly as the user wrote it (verbatim span, no translation)"
    group_by: []
```

- Khoá mới `requires_flag`: bộ nạp tools.yaml dùng chung (prompt_build, tool_selector `_validate`, domain_registry) **bỏ hẳn** công cụ khi cờ tắt. Không vào prompt, không vào enum schema, `_validate` từ chối tên đó. Chỉ một hàm lọc dùng chung, không lọc lại ở từng nơi.
- `screen` là đoạn nguyên văn. Các tham số thời gian, nhà máy, model, line dùng `common_args` sẵn có. Không có trường nào để LLM điền mã API hay tên tham số MES.
- Contract quyết định ranh giới với công cụ miền. Câu không nêu màn hình thì công cụ miền vẫn trả lời như cũ. Đo bằng bộ CHAT_THAT / LOI / CHUA_THAY khi cờ BẬT: không câu nào đang đúng chuyển sang `man_hinh`.

## 3. Bộ thực thi `screen_service` (adapter mới, cùng chỗ điều phối với các công cụ khác)

1. **Quyền:** gọi `role_screens.get_role_screens(factory, user_id, headers)` (4.10 (b)) **lần đầu cần** trong phiên. Câu không dùng `man_hinh` không bao giờ gọi `/user/email`. Gặp `RoleUnknown` thì trả câu cố định "chưa xác minh được quyền", không đoán.
2. **Tìm màn hình:** dùng `screen_lookup.find_screens` (7.3-A, mang từ `sun/7.2-c2`, không viết lại). Chỉ tìm trong `role_screens.screens`. Không thấy thì hỏi lại kèm gợi ý gần nhất trong số màn hình có quyền. Hạng đầu bị trùng thì hỏi lại kèm danh sách (`pick_screen`). Màn hình có trong danh mục nhưng ngoài quyền thì trả câu cố định "bạn không có quyền xem màn hình X" (không gọi MES).
3. **Kế hoạch gọi:** dùng `screen_plan.plan_screen_read` (7.3-B/C, mang từ `sun/7.2-c2`).
   - Tham số lấy từ phiếu: kỳ đã giải → tham số ngày theo `kind` trong danh mục; nhà máy → factoryCode / factoryPks tự điền (7.2-D).
   - Thiếu `required_candidate` thì hỏi lại qua payload clarify sẵn có (`missing`), có gợi ý. Đi chung đường hỏi lại / chạy lại (E214), không mở kênh mới.
   - `blocked` (không có API đọc được / API dữ liệu còn bị che) thì trả câu cố định nêu lý do.
4. **Gọi:** `read_screen_api(..., role_screens=...)`. Bộ đếm 3 lời gọi được **reset ở đầu mỗi lượt**. Phải có lại test E180: lượt sau không ăn hạn mức của lượt trước.
5. **Trả lời (7.3-E mức trường / tham số):**
   - bảng dòng qua khung bảng sẵn có, nhãn cột lấy từ B109c / ontology;
   - khối nguồn B54: mã + tên màn hình, path_template (không host), tên và giá trị tham số đã gửi, khung thời gian VN;
   - "vì sao" chỉ ở mức trường / tham số; mức công thức làm cùng 7.4 (cuối GĐ1).
   - Mọi chữ hiện cho người dùng đặt ở khung_tra_loi, đủ vi / en / ko.

## 4. Cắt lát cho 4.11 (M3, mỗi lát một vòng, FILE SỞ HỮU rời nhau)

| Lát | Nội dung | Cổng |
|---|---|---|
| A | `requires_flag` + hàm lọc dùng chung + mục `man_hinh` trong tools.yaml; test: cờ tắt thì prompt và schema trùng byte với gốc; cờ bật thì có `man_hinh` + `_validate` nhận | Vân tay cờ tắt = gốc (S2 đo); vân tay cờ bật → DUYET PROMPT của GS |
| B | mang `screen_lookup` + `screen_plan` từ `sun/7.2-c2` lên đỉnh, nối `screen_service` (quyền → tìm → kế hoạch → gọi), payload hỏi lại sẵn có; test MES giả 7.0b | test_70 MES giả xanh, 0 lời gọi khác GET |
| C | khung trả lời + khối nguồn + giải thích trường / tham số; vi / en / ko | 29 câu 4.6 trên MES giả |
| N | 7.3-N: bật cờ trên container thử, 29 câu qua aidev cả hai nhà máy | số khớp gọi thẳng API 100 %, xin chủ SP bật prod |

## 5. Rủi ro và cách chặn

- **Công cụ mới hút câu miền** (LLM chọn `man_hinh` cho câu không nêu màn hình): contract hẹp + `screen` phải là đoạn nguyên văn có trong câu (`_validate` kiểm span như các trường nguyên văn khác, không có thì bỏ công cụ). Đo hồi quy bằng bộ câu chat thật khi cờ bật.
- **Prompt dài thêm:** một mục công cụ, không liệt kê 433 màn hình. Danh mục màn hình chỉ dùng trong code.
- **Quyền giả** (user_id do client gửi): cổng role chỉ là bộ lọc trải nghiệm. MES vẫn tự kiểm quyền thật bằng token người hỏi ở mọi lời gọi màn hình. Cache khoá theo băm token nên token khác không dùng lại kết quả.
- **Câu về màn hình khi cờ tắt:** đi đường hiện nay (chua_co_tri_thuc / hỏi lại), không đổi hành vi prod.
