# ROADMAP — Sun (AI chatbox cho MES Dongjin)

**Lập ngày:** 18/09/2026 · **Người làm:** Claude (backend Sun) · **Chủ sản phẩm:** Tuấn Anh
**Gắn với:** `21_CHATBOX_TINH_NANG_VA_LO_TRINH_VERSION.md` (bản đồ tổng), `20_PRD_COPILOT_V1.md` (hợp đồng v1)

> File này chỉ gồm **việc trong hệ thống Sun**. Giấy tờ, sponsor, champion, hợp đồng LLM, đo baseline với người dùng thật: chủ sản phẩm tự xử lý, sẽ báo khi tới lúc.

---

## 0. Nguyên tắc cố định (chốt 18/09/2026)

1. **Không bao giờ nối vào DB MES đang chạy.** Số *hiện tại* và mọi câu cần đúng quyền từng người đi qua API MES. *(Sửa 19/09/2026, chủ sản phẩm chốt:)* Sun **được** dùng **bản sao ngoại tuyến** (backup hằng ngày) nạp vào kho riêng của Sun, chỉ đọc, để xây tri thức và trả lời câu hỏi lịch sử / phân tích.
2. **Phân quyền thuộc về MES.** Với API: dùng token MES của người dùng, MES không trả dữ liệu thì Sun nói "không có quyền". Với kho ngoại tuyến *(chốt 19/09/2026)*: **lọc theo nhà máy** của người dùng do MES truyền sang; nâng lên theo nhóm màn hình khi cần (mục 7.2).
3. **Mọi con số đến từ API, không từ LLM.** LLM hiểu câu, chọn công cụ, trình bày, nhận xét.
4. **Giai đoạn đầu vẫn dùng Groq** để người dùng hình thành thói quen và để đo lượng token thật. Việc chọn nhà cung cấp trả phí sẽ quyết bằng số từ trang báo cáo chi phí.
5. **Mỗi loại câu dùng model tương xứng:** câu tra số dùng model rẻ, câu phân tích/suy luận dùng model mạnh. Không dùng một model cho mọi việc.
6. **AI đề xuất, người quyết.** Không ghi vào MES.

---

## 1. Hai quyết định kỹ thuật (chủ sản phẩm giao mình quyết)

### 1.1 Cách chấm chất lượng câu trả lời — eval 3 lớp

Người dùng hỏi 2 dạng: **dữ liệu mới/realtime** (chiếm đa số) và **tra cứu kỳ cũ**. Một bộ eval không phục vụ được cả hai, nên tách:

| Lớp | Dùng cho | Đáp án lấy ở đâu | Chạy khi nào |
|---|---|---|---|
| **A. Số cố định** (~25 câu) | Kỳ **đã đóng sổ** (tháng 6/7/8), số không đổi nữa | Gọi API MES **một lần**, lưu nguyên văn phản hồi vào `Backend/tests/eval/snapshots/`. Đáp án tính bằng **script độc lập**, không dùng lại mã của Sun | Mỗi lần sửa code. Chạy **offline**, không cần tunnel, < 1 phút |
| **B. Dữ liệu sống** (~15 câu) | Hôm nay, tuần này, máy đang chạy | Gọi API MES ngay lúc chấm, **tự tính lại bằng script độc lập** từ đúng phản hồi đó rồi so với câu trả lời của Sun | Trước mỗi lần deploy, khi có tunnel |
| **C. Ranh giới** (~15 câu) | Ngoài phạm vi, câu mơ hồ, sai nhà máy, không có quyền | Không cần số: chấm hành vi (từ chối / hỏi lại / báo không có quyền) | Cùng lớp A, offline |

**Vì sao đóng băng cho kỳ cũ:** dữ liệu tháng đã chốt không đổi, nên điểm tụt chắc chắn do code — đúng thứ cần biết. Chạy offline nên không phụ thuộc tunnel (hôm 17/09 tunnel đứt là mất luôn khả năng kiểm thử).
**Vì sao tính lại độc lập:** nếu lấy chính Sun tính đáp án thì Sun luôn đúng 100%, bộ eval vô nghĩa.

Chấm 5 mặt mỗi câu: **đúng loại dữ liệu · đúng tham số** (nhà máy, kỳ, chiều nhóm) **· số khớp · đúng ngôn ngữ · từ chối đúng lúc**. Kết quả lưu theo ngày, có lệnh chặn deploy khi tụt dưới ngưỡng.

### 1.2 Tốc độ trả lời và lưu trữ — tách theo "kỳ đã đóng sổ"

| Loại câu | Cách xử lý | Mục tiêu |
|---|---|---|
| Kỳ **đã đóng sổ** (tháng cũ) | Lưu kết quả đã tính vào Postgres + Redis, **không gọi lại MES**; xóa khi MES chốt sổ lại | Trả lời < 3 giây, 0 lượt gọi MES |
| Kỳ **đang chạy** (hôm nay, tuần này, tháng này) | Cache rất ngắn (60–120 giây) theo token người dùng | Số không cũ quá 2 phút |
| **Realtime** (máy đang chạy — API sắp có) | Không cache | Đúng thời điểm |

Mọi câu trả lời kèm **"dữ liệu lúc hh:mm"** lấy từ thời điểm gọi MES thật, để người dùng biết số tươi hay cũ. Cache tách theo token người dùng (đã làm) nên không rò dữ liệu giữa các quyền.

---

## 2. Giai đoạn

Chủ sản phẩm chọn **làm toàn bộ**, nên đây là thứ tự thực hiện, không phải cắt bớt. Mỗi giai đoạn xong mới mở giai đoạn sau, trừ G5 (phụ thuộc API bên ngoài) chạy song song khi API sẵn sàng.

### G1 — Đo được chất lượng (tuần 1–2)
*Không có lớp này thì mọi thay đổi sau đều là cảm tính.*

| # | Việc | Xong khi |
|---|---|---|
| G1.1 | Khung eval: bộ chấm 5 mặt, báo cáo theo ngày, mã thoát khác 0 khi tụt ngưỡng | Một lệnh ra báo cáo |
| G1.2 | Công cụ chụp dữ liệu MES thành snapshot (theo câu hỏi, có ghi ngày chụp) | Chụp lại được bằng một lệnh |
| G1.3 | 25 câu lớp A (kỳ đã đóng sổ) + đáp án tính độc lập | Chạy offline < 1 phút |
| G1.4 | 15 câu lớp B (dữ liệu sống) | Chạy được khi có tunnel |
| G1.5 | 15 câu lớp C (ngoài phạm vi, mơ hồ, không quyền) | Tỉ lệ hành xử đúng ≥ 90% |
| G1.6 | Giữ 76 test hình dạng hiện có làm test hồi quy, gộp vào cùng một lệnh | Chạy chung, một báo cáo |
| G1.7 | Mốc đầu tiên: chạy và ghi lại điểm hôm nay làm mốc so sánh | Có số nền |

**Ngưỡng:** vòng 1 ≥ 85%, sau G2 ≥ 90%.

**Tiến độ 18/09/2026:** G1.1–G1.3, G1.5, G1.7 **xong**. Bộ eval chạy được ngoại tuyến (không cần tunnel), dưới 1 phút cho lớp A. Điểm lần đầu: lớp A **20/20**, lớp C **15/15** (sau khi sửa 6 lỗi bên dưới). G1.4 (lớp B) đã có 10 câu, chờ chạy khi tunnel rảnh. G1.6 (gộp 76 test cũ vào một lệnh) chưa làm.

**Lỗi do bộ eval phát hiện ngay ngày đầu — đã sửa:**

| Câu hỏi | Lỗi | Nguyên nhân |
|---|---|---|
| "thời gian dừng máy tháng 8 **theo máy**" | Gom theo tháng, mất chiều máy | Từ đồng nghĩa chỉ có "theo máy", mà chỗ so khớp lại cắt bỏ chữ "theo" trước khi tìm |
| "so sánh sản lượng **tháng 7 và tháng 8**" | Chỉ ra tháng 8, không tách theo tháng | Mẫu một tháng khớp trước nên nhánh nhiều tháng không chạy |
| "production by line **in August 2026**" | Lấy tháng hiện tại | Không đọc được tên tháng tiếng Anh, và bộ viết lại câu xóa mất mốc thời gian |
| MES trả lỗi 5xx | Sun trả HTTP 500 | Lỗi phía MES bị biến thành lỗi hệ thống của Sun thay vì câu trả lời dễ hiểu |
| "lương công nhân", "dự báo tháng sau", "tạo lệnh sản xuất" | Trả về bảng sản lượng | Chưa có lớp từ chối (**G3 làm sớm**) |
| "sản lượng của nhà máy ABC123" | Lặng lẽ trả số của nhà máy khác | Không kiểm tên nhà máy lạ |

**Việc phát sinh cần làm (chưa xếp lịch):** tên cột chưa nhất quán giữa các template — cùng là line mà chỗ ghi `lineCode`, chỗ ghi `line`; tỷ lệ đạt chỗ là `plan_attainment_percent`, chỗ là `Tỷ lệ đạt`. FE phải đoán, và bộ eval phải viết kỳ vọng hai kiểu. Nên chuẩn hóa một lần trước khi FE MES dựng widget.

### G2 — Hiểu câu bằng schema thay regex (tuần 3–5)
*Gốc của phần lớn lỗi ngữ cảnh đã gặp: bộ viết lại câu tự bịa chủ đề, regex đoán sai chiều nhóm.*

| # | Việc | Xong khi |
|---|---|---|
| G2.1 | Khai báo schema cho từng loại câu: tham số bắt buộc, giá trị hợp lệ (nhà máy, line, ca, kỳ), ánh xạ sang template sẵn có | Danh sách schema đầy đủ, có bản ghi phiên bản |
| G2.2 | Vòng gọi công cụ: LLM chỉ điền tham số, **giữ nguyên bộ template hiện tại** | Eval G1 không tụt |
| G2.3 | Thiếu tham số → hỏi lại, không đoán | 5 câu mơ hồ trong lớp C đều được hỏi lại |
| G2.4 | Bỏ dần các lớp vá bằng regex sau khi schema chạy ổn | Mã gọn hơn, eval không tụt |
| G2.5 | Ngôn ngữ trả lời nhận từ chính câu hỏi, không phụ thuộc client gửi | Eval có phần đổi ngôn ngữ |

**Điều kiện đi tiếp:** eval ≥ 90% và sai tham số < 5%.

**Cách làm (18/09/2026):** thêm lớp chọn công cụ trong [tool_selector.py](../Backend/app/planner/tool_selector.py), danh mục công cụ khai báo ở [tools.yaml](../Backend/app/config/tools.yaml) — 15 công cụ, mỗi công cụ ghi rõ loại dữ liệu và các chiều nhóm được phép.

Ba lớp bảo vệ, xếp theo thứ tự:

1. **LLM chỉ được chọn tên trong danh sách và điền tham số** — không tự viết lại câu hỏi như trước, nên không thể bịa ra chủ đề.
2. **Kiểm hợp lệ**: nhà máy phải có thật, ngày phải đúng định dạng và nằm trong khoảng cho phép, chiều nhóm phải nằm trong danh sách của đúng công cụ đó. Sai một chỗ là bỏ cả kết quả.
3. **Đối chiếu lại với lời gốc**: nhà máy, mốc tháng, chiều nhóm người dùng tự gõ luôn thắng; bỏ chiều thời gian LLM tự thêm; câu liệt kê nhiều tháng thì tự thêm chiều tháng.

Hỏng ở bất kỳ đâu (Groq bận, JSON sai, tham số không hợp lệ) thì tự động quay về luồng cũ, không có câu hỏi nào bị mất. Bật/tắt bằng `TOOL_SCHEMA_ENABLED`, tắt là về luồng cũ ngay, không cần build lại.

**Đo được:** lần chạy đầu 16/20 vì LLM tự thêm chiều tháng, hiểu nhầm câu mới thành câu hỏi lại về bảng cũ, và bỏ mất chiều tháng khi so sánh hai tháng. Sau khi thêm lớp đối chiếu: **lớp A 20/20, lớp C 15/15**, bằng đúng luồng cũ.

### G3 — Từ chối đúng lúc + log ngoài phạm vi (tuần 5, làm cùng G2)

| # | Việc | Xong khi |
|---|---|---|
| G3.1 | Danh sách loại câu Sun **thật sự** trả lời được (sinh từ schema, không viết tay) | Có trong mã, dùng chung cho câu trả lời "chưa hỗ trợ" |
| G3.2 | Ngoài danh sách → "Câu này Sun chưa hỗ trợ, xem màn hình X trên MES" kèm link, **không cố đoán** | 10 câu ngoài phạm vi đều từ chối |
| G3.3 | Ghi log riêng mọi câu ngoài phạm vi (câu gốc, người hỏi, ngày) | Có bảng trong trang báo cáo |
| G3.4 | Báo "dữ liệu chưa đầy đủ" khi chạm trần 40 trang, thay vì chỉ ghi log | Test với kỳ dài |
| G3.5 | Báo "dữ liệu cũ lúc hh:mm" khi vượt ngưỡng tươi | Test giả lập |

*Log ngoài phạm vi chính là nguyên liệu chọn phạm vi v2 "vì sao".*

### G4 — Tối ưu token và tốc độ (tuần 6–7)

| # | Việc | Xong khi |
|---|---|---|
| G4.1 | Định tuyến model theo loại việc: chọn công cụ/viết lại câu → model rẻ; nhận xét, phân tích → model mạnh; hỏi đáp trên bảng đã có → model vừa | Ghi rõ model theo từng loại trong log |
| G4.2 | Cache kỳ đã đóng sổ (mục 1.2), có cơ chế xóa khi MES chốt lại | Câu hỏi tháng cũ: 0 lượt gọi MES, < 3 giây |
| G4.3 | Cache rất ngắn cho kỳ đang chạy, không cache cho realtime | Số không cũ quá 2 phút |
| G4.4 | Giảm lượng dữ liệu đưa vào LLM: bỏ cột vô nghĩa, tóm tắt trước khi gửi khi bảng lớn | Token trung bình mỗi câu giảm ≥ 30% mà eval không tụt |
| G4.5 | Tận dụng cache prompt của nhà cung cấp cho phần hướng dẫn cố định | Log thấy phần token được cache |
| G4.6 | Đo p95 thời gian trả lời, tách thời gian gọi MES và thời gian LLM | Có trong trang báo cáo |

**Mục tiêu:** token/câu giảm ≥ 30%, p95 < 10 giây, eval không giảm.

### G5 — Hai loại câu còn thiếu (TẠM GÁC)
> **Chốt 18/09/2026:** chủ sản phẩm chưa bổ sung API mới cho tới khi các tính năng hiện có hoàn thiện, vì sau đó sẽ có nhiều API tích hợp cùng lúc. Phần này chờ, không chặn các giai đoạn khác.

| # | Việc | Xong khi |
|---|---|---|
| G5.1 | Dừng máy **gom theo nguyên nhân** | Trả lời được "máy dừng vì lý do gì, bao lâu" |
| G5.2 | Tình trạng máy **ngay lúc này**, không cache | Số khớp màn hình MES trong vòng 15 phút |
| G5.3 | Bảo trì **đến hạn trong N ngày tới** (hiện mới có đã/chưa làm) | Trả lời được "tuần này máy nào tới hạn" |
| G5.4 | WIP theo công đoạn | Trả lời được "đang dở ở công đoạn nào" |
| G5.5 | Đưa tuần/quý từ "thử nghiệm" lên ổn định | Eval có câu theo tuần và quý |

### G6 — Trang báo cáo token & chi phí, đủ để chọn nhà cung cấp (tuần 7–8)

| # | Việc | Xong khi |
|---|---|---|
| G6.1 | ✅ *(đã dựng xong, chờ số)* **So sánh nhà cung cấp**: lấy token thật đã dùng, nhân bảng giá Groq / Claude / GPT / Gemini → chi phí giả định của từng bên trên cùng một kỳ | Một bảng trả lời thẳng "thuê bên nào rẻ hơn, chênh bao nhiêu" |
| G6.2 | **Tách theo loại câu**: tra số · phân tích · viết lại câu · hỏi đáp trên bảng | Thấy được loại nào ngốn token nhất |
| G6.3 | **Tổng hợp theo nhà máy, theo tháng, theo năm** (trang riêng, ngoài trang theo ngày/người đã có) | Xem được cả năm trên một trang |
| G6.4 | **Dự báo khi mở rộng**: mức dùng trung bình mỗi người × 32 / 100 người, kèm ngưỡng cảnh báo hạn mức tháng | Ra được con số để đàm phán giá |
| G6.5 | Bảng giá nhập theo từng model, theo khoảng thời gian (hiện mới có một mức giá chung) | Đổi model không làm sai chi phí đã tính |
| G6.6 | Xuất CSV cho mọi bảng trên | Mở được bằng Excel |

**Tiến độ 18/09/2026:** G6.1–G6.4 **xong** (trang báo cáo có tab "So sánh nhà cung cấp", tổng hợp theo tháng / năm / nhà máy × tháng, dự báo theo số người dùng). G4.1 một phần: đã bỏ bước viết lại câu cho câu hỏi đã đủ ý và nhớ lại kết quả viết lại trong 10 phút.

**Số đo đầu tiên (kỳ 01–18/09, gồm cả lưu lượng kiểm thử):** 1.913.871 token / 569 câu hỏi.

| Loại câu | Token | Tỷ trọng |
|---|---|---|
| Viết lại câu hỏi | 1.042.016 | 54% |
| Nhận xét / phân tích | 800.566 | 42% |
| Hỏi đáp trên bảng, trò chuyện, hiểu ý | 71.289 | 4% |

Bước viết lại câu tốn nhiều token hơn cả phần phân tích — đây là chỗ tối ưu đáng giá nhất, và cũng là lý do hết lượt Groq giữa buổi làm việc. Đã làm: bỏ bước này cho câu đã đủ ý, nhớ lại kết quả 10 phút, hạ trần token đầu ra. Còn lại trong G4: định tuyến model theo loại câu, cache theo kỳ đã đóng sổ.

### G7 — Ba ngôn ngữ, tiếng Hàn đầy đủ (LÀM SAU CÙNG)
> **Chốt 18/09/2026:** làm sau khi các tính năng khác hoàn thành.

| # | Việc | Xong khi |
|---|---|---|
| G7.1 | Nhận ngôn ngữ từ câu hỏi (Việt / Anh / Hàn) | Hỏi tiếng nào trả lời tiếng đó |
| G7.2 | Tiếng Hàn **100%**: câu trả lời, tên cột, thông báo lỗi, gợi ý câu hỏi, nhãn trạng thái | Người Hàn đọc duyệt |
| G7.3 | Bảng thuật ngữ MES ba thứ tiếng (tên line, mã lỗi, trạng thái) dùng chung cho mọi lớp | Không còn chỗ dịch tùy hứng |
| G7.4 | Bộ eval thêm phần tiếng Hàn và tiếng Anh | ≥ 85% cho mỗi ngôn ngữ |

### G8 — Hoàn thiện thẻ trả lời (rải đều, làm cùng các giai đoạn)

| # | Việc | Xong khi |
|---|---|---|
| G8.1 | "Dữ liệu lúc hh:mm" trong mọi câu trả lời có số | 100% câu có |
| G8.2 | Nút 👍/👎 và lưu phản hồi kèm câu hỏi | Có trong trang báo cáo |
| G8.3 | Câu bị 👎 tự động vào danh sách chờ thêm vào eval | Danh sách tăng theo tuần |
| G8.4 | Tỉ lệ 👍, accuracy theo ngày, số câu ngoài phạm vi hiện trên trang báo cáo | Cập nhật hằng ngày |

---

## 3. Cách đo — định nghĩa "tốt" bằng số

| Chỉ số | 18/09 (mốc nền) | **19/09** | Đích |
|---|---|---|---|
| Accuracy eval lớp A | chưa đo | **20/20** | ≥ 90% |
| Hành xử đúng ở lớp C (từ chối, hỏi lại) | chưa đo | **15/15** | ≥ 90% |
| 76 câu hồi quy (hội thoại + cách hỏi người dùng) | 75/76 | **76/76** | 100% |
| Sai tham số (nhà máy, kỳ, chiều nhóm) | chưa đo | 0/35 trong eval; 3 lỗi thật tìm thấy ở 76 câu, đã sửa | < 5% |
| Token trung bình mỗi câu (lớp A, có phân tích) | ~5.300 | **5.340** (120b) · 5.140 (20b) | giảm ≥ 30% sau G4 |
| Thời gian trả lời trung bình (lớp A) | — | **7,8 giây** | p95 < 10 giây |
| Câu hỏi kỳ cũ: số lượt gọi MES | mỗi lần hỏi đều gọi | vẫn gọi (G4.2 chưa làm) | 0 (dùng cache) |
| Chi phí mỗi người mỗi tháng | chưa có bảng giá | chưa có bảng giá (gác) | đo được theo từng nhà cung cấp |

Lớp B (dữ liệu sống, 10 câu) chưa chạy lần nào — cần tunnel MES rảnh.

---

## 3b. Tổng kết đến 19/09/2026 — đã có gì, còn gì

| Giai đoạn | Trạng thái | Ghi chú |
|---|---|---|
| G1 Đo được chất lượng | ✅ xong | Eval A/C offline, lớp B chờ tunnel, `tests/run_all.py` gộp mọi bộ kiểm thử |
| G2 Hiểu câu bằng schema | ✅ xong | 15 công cụ, lớp đối chiếu lời gốc, mốc thời gian một nguồn (vi/en/ko), trả lời theo ngôn ngữ câu hỏi, model 120b |
| G3 Từ chối + cảnh báo | ✅ xong (3.3 chỉ có log, chưa lên trang báo cáo) | Ngoài phạm vi, nhà máy lạ, hỏi lại khi thiếu kỳ, "chưa đầy đủ", "lấy lúc hh:mm" |
| G4 Token & tốc độ | ◐ một phần | Đã: bỏ viết lại câu khi đủ ý, cache viết lại 10', chọn công cụ 120b. Chưa: cache kỳ đóng sổ, giảm dữ liệu vào LLM, đo p95 tách MES/LLM |
| G5 API mới | ⏸ gác | Chờ API dừng máy có mã nguyên nhân, tình trạng máy realtime |
| G6 Báo cáo chi phí | ✅ xong, chờ số | Trang so sánh nhà cung cấp dựng xong, bảng giá gác |
| G7 Tiếng Hàn | ◐ | Hiểu mốc thời gian + trả lời tiếng Hàn khi hỏi tiếng Hàn. Nhãn cột, câu hỏi lại, thông báo từ chối còn tiếng Anh |
| G8 Thẻ trả lời | ✗ chưa | 👍/👎, danh sách chờ eval, trang báo cáo |
| Chuẩn hóa tên cột | ✅ xong 19/09 | `lineCode`, `plan_attainment_percent`… cho mọi bảng; đội FE MES cần cập nhật |

**Sun hôm nay là gì:** một chatbox tra số MES tin cậy — hỏi đúng loại dữ liệu, đúng kỳ, đúng nhà máy, số lấy từ API, biết từ chối và biết hỏi lại. **Sun chưa là gì:** chưa hiểu "vì sao", chưa nối được các loại dữ liệu với nhau (vật tư → PO → line → máy → lỗi), chưa tự phát hiện bất thường, chưa nhớ gì ngoài phiên chat.

---

## 7. GIAI ĐOẠN 2 — Từ "tra số" sang "hiểu nhà máy" (đề xuất 19/09/2026, CHƯA LÀM)

> Chủ sản phẩm nêu đích: *"một câu trả lời mà người thường phải tốn nhiều dữ liệu để nghiên cứu mới tìm ra mối liên hệ và kết luận"* — dùng cho chatbot, nghiên cứu sâu, cung cấp dữ liệu, phát hiện bất thường. Tôn chỉ: **phức tạp nhưng làm đơn giản, làm hết, đến đích.**

### 7.1 Ba nguồn dữ liệu mới và chúng cho phép làm gì

| Nguồn | Có gì | Dùng để |
|---|---|---|
| **Bản backup SQL** TMS 5,5 GB + DJVN 2,6 GB, cập nhật tới tối qua, có thể tải về mỗi ngày từ Drive | Toàn bộ lịch sử: PO, line, máy, công đoạn, model, BOM, vật tư, nhập/xuất, lỗi, dừng máy, kiểm tra, bảo trì | Nền của mọi thứ ở giai đoạn 2: kho dữ liệu, đồ thị, số liệu tổng hợp, chuỗi thời gian |
| **CSV nhật ký gọi API** 300 MB, một năm, mọi hàm CRUD | Ai làm gì, lúc nào, trên màn hình nào | (1) biết người dùng thật sự quan tâm gì → chọn phạm vi câu hỏi theo số, không theo phỏng đoán; (2) nhịp hoạt động bình thường của từng bộ phận → nền để phát hiện bất thường về *quy trình* (nhập trễ, sửa số sau chốt, bỏ bước) |
| **API MES** (đang dùng) | Số *hiện tại*, theo quyền người dùng | Vẫn là nguồn duy nhất cho câu hỏi "đang", "hôm nay", và mọi câu cần đúng quyền từng người |

### 7.2 Hai nguyên tắc phải chốt lại trước khi làm (cần chủ sản phẩm quyết)

**(a) Nguyên tắc 1 hiện ghi "không truy cập DB MES trong mọi trường hợp".** Bản backup *chính là* DB MES. Đề xuất sửa thành:
> Sun **không bao giờ nối vào DB MES đang chạy**. Sun được dùng **bản sao ngoại tuyến** (backup hằng ngày) nạp vào kho riêng của Sun, chỉ đọc, để xây tri thức và trả lời câu hỏi lịch sử/phân tích. Câu hỏi về số *hiện tại* vẫn đi qua API.

Lý do giữ ranh giới này: bản sao không thể làm chậm hay làm hỏng MES; API vẫn là nơi duy nhất có số tươi và có quyền.

**(b) Nguyên tắc 2 "phân quyền thuộc MES" không còn đủ.** Kho ngoại tuyến chứa *toàn bộ* dữ liệu của cả hai nhà máy, không gắn với token của ai. Một câu "vì sao OEE tụt" lấy dữ liệu từ 5 bảng thì MES không có chỗ nào để nói "người này không được xem". Ba cách, từ đơn giản đến đầy đủ:
1. **Theo nhà máy** — MES truyền `factoryCode` của người dùng; kho chỉ trả về dữ liệu nhà máy đó. Đơn giản, làm được ngay, **đề xuất bắt đầu bằng cách này.**
2. Theo nhà máy + nhóm màn hình được cấp (MES truyền danh sách `ScreenId` người đó có quyền; mỗi bảng trong kho gắn với một `ScreenId`). Vẫn là quyền của MES, Sun chỉ đối chiếu.
3. Theo từng dòng dữ liệu — không đáng, MES cũng không làm thế.

### 7.3 Kiến trúc — ba tầng, mỗi tầng một việc, tất cả trong Postgres

Không thêm hệ thống mới cho tới khi Postgres tỏ ra không đủ. Mọi thứ dưới đây chạy được bằng Postgres + Python đang có.

```
   Drive (backup .sql mỗi đêm)        CSV nhật ký API           API MES (đang dùng)
            │                               │                         │
            ▼                               ▼                         │
┌──────────────────────────────────────────────────────┐              │
│ TẦNG 1 · KHO  (Postgres "sun_dw", máy riêng/ổ riêng)  │              │
│  mes_raw   : bảng gốc, nạp lại mỗi đêm, không sửa     │              │
│  mes_core  : ~20 bảng sạch, khóa chuẩn, 1 dòng = 1 sự  │              │
│              kiện (PO, ca sản xuất, lỗi, dừng máy, GR, │              │
│              GI, kiểm tra, bảo trì, tồn theo ngày)     │              │
│  usage_log : nhật ký API đã chuẩn hóa (ai·gì·lúc nào)  │              │
└──────────────────────────────────────────────────────┘              │
            │                                                          │
            ▼                                                          │
┌──────────────────────────────────────────────────────┐              │
│ TẦNG 2 · TRI THỨC (tính lại mỗi đêm từ mes_core)      │              │
│  graph danh mục (G10a): nhà máy–line–công đoạn–máy–    │              │
│      model–vật tư–nhà cung cấp–PO; tên gọi quen        │              │
│  graph thực thể (G10b): nhãn SP–lô vật tư–công nhân–   │              │
│      lần lỗi/dừng/bảo trì/kiểm hàng vào, có thời gian   │              │
│      → truy xuất nguồn gốc xuôi/ngược + lan tìm nghi   │              │
│      phạm (xem 7.3b)                                   │              │
│  facts_daily : mỗi (ngày × line/máy/model/vật tư) một  │              │
│      dòng: sản lượng, lỗi, dừng, OEE, tồn, nhập, xuất  │              │
│  baseline    : mức bình thường của từng chỉ số theo    │              │
│      ca/thứ/tháng (trung bình trượt + độ lệch)         │              │
│  anomalies   : điểm lệch khỏi baseline, kèm "vì sao    │              │
│      có thể" (đi theo đồ thị tìm nhánh bất thường)     │              │
└──────────────────────────────────────────────────────┘              │
            │                                                          │
            ▼                                                          ▼
┌───────────────────────────────────────────────────────────────────────┐
│ TẦNG 3 · HỎI ĐÁP                                                      │
│  Sun chat (hiện có) + 2 công cụ mới trong tools.yaml:                  │
│   · hoi_sau  : câu "vì sao / liên quan / ảnh hưởng" → đi đồ thị, đọc  │
│                facts_daily, trả lời kèm CHUỖI BẰNG CHỨNG (bảng nào,    │
│                dòng nào, số nào)                                        │
│   · tra_kho  : câu lịch sử/tổng hợp → SQL sinh ra CHỈ trên các view    │
│                của mes_core, đọc-only, có giới hạn hàng và thời gian    │
│  Báo cáo nghiên cứu: một câu hỏi → tài liệu có mục, bảng, biểu đồ,     │
│                nguồn; xuất được                                        │
│  Cảnh báo chủ động: anomalies mới mỗi sáng → tin nhắn cho đúng người   │
└───────────────────────────────────────────────────────────────────────┘
```

**Vì sao đơn giản được:** một cơ sở dữ liệu, một job đêm, một ngôn ngữ (SQL) cho cả đồ thị lẫn số liệu. Graph danh mục có vài nghìn nút; graph thực thể (G10b) lớn hơn nhiều — ước ~3–5 triệu nút, 10–20 triệu cạnh — nên **phải đo trên dữ liệu thật** trước khi hứa tốc độ (7.3b). Postgres trước; Apache AGE (Cypher trong cùng Postgres) hay Neo4j chỉ cân nhắc khi đo thấy Postgres không đủ, và hỏi chủ sản phẩm trước. (Trên 113 có sẵn một container `neo4j` của dự án khác — không dùng chung.)

### 7.3b Graph thực thể — vì sao, làm thế nào, hiệu năng (chốt 21/09/2026)

**Vì sao cần.** Chủ sản phẩm: phân tích lỗi trước đây chỉ nhìn máy và người; không ai tự liệt kê hết yếu tố nào nối với yếu tố nào. Graph danh mục (loại nối với loại) không đủ — cần graph của **từng thực thể thật** để:
1. **Truy xuất nguồn gốc** hai chiều: ngược (sản phẩm lỗi → lô vật tư → NCC → máy → ca → người → lần dừng/bảo trì gần đó) và xuôi (lô nghi ngờ → mọi sản phẩm đã dùng → khoanh vùng).
2. **Tìm yếu tố chưa ai nghĩ tới**: từ một cụm lỗi, lan 2–4 bước, tự liệt kê mọi thực thể liên quan làm **danh sách nghi phạm**.

**Graph không tự kết luận nguyên nhân.** Chuỗi đầy đủ: *graph lan rộng/sâu → nghi phạm → chấm điểm thống kê (chênh tỉ lệ lỗi so với nền, cỡ mẫu, độ tin cậy; loại ảnh hưởng của model và sản lượng) → xếp hạng kèm bằng chứng*. Graph lo *nhìn rộng + truy vết*, thống kê lo *cái nào thật sự làm lỗi tăng* (gạt nghi phạm giả chỉ tình cờ nối vào). LLM chỉ diễn giải; kỹ sư kết luận.

**Lưu ở đâu.** Hai bảng `kg_node` (loại, khoá (nhà máy, id), thuộc tính) và `kg_edge` (nguồn, đích, loại, thời gian) trong `sun_dw`, dựng từ `mes_core` bằng `INSERT … SELECT` hàng loạt — không container mới, không đồng bộ bản sao.

**Điều kiện đầu tiên phải kiểm.** MES có ghi **nhãn sản phẩm nào dùng lô vật tư nào** không. Có → truy vết tới từng sản phẩm. Không → cạnh sản phẩm–lô chỉ suy theo thời gian (cùng line, cùng lúc lô đang dùng), yếu hơn; phải ghi rõ độ phủ và độ chắc của từng loại cạnh.

**Hiệu năng — mốc đo 113 ngày 21/09** (backup 20/09): tải 8,4 GB 13 phút, `load_raw` 8 phút (TMS 23,1 tr + DJVN 4,4 tr dòng), `build_core` 26 giây. Ước graph thực thể: dựng lại toàn bộ 2–5 phút, 2–5 GB. Cả chuỗi đêm ~25–30 phút.

**Chống chậm dần khi dữ liệu lớn:**
- **Dựng theo cửa sổ:** chỉ dựng lại 60 ngày gần nhất (MES còn sửa/ẩn/xoá/đóng sổ muộn); tháng cũ **đóng băng** thành phân vùng theo tháng, không đụng lại → thời gian mỗi đêm gần như không đổi dù lịch sử dài ra.
- **Chặn nút trung tâm:** *ca, line, model, nhà máy* nối tới hàng triệu sản phẩm — coi là **thuộc tính để chấm điểm, không phải đường để đi tiếp**; mỗi bước lan có giới hạn số nhánh. Không chặn thì lan nở cấp số nhân, truy vấn treo.
- **Đo từng khâu** trong job đêm, vượt ngưỡng thì báo.
- *(B40x, chốt 04/10 "đủ dùng")* **Lịch làm việc (N10) và người trực (N11) không thành cạnh** — là thuộc tính line × ngày, đọc thẳng `fact_work_calendar` / `fact_line_workforce` khi chấm điểm. Đã đo nếu làm cạnh: lịch ≈ +3% cạnh (3.600 / 120.000), người trực ≈ +0,6%; xem lại theo chất lượng trả lời (job rà B56).
- *(B11a)* **Chấm điểm nghi phạm** (`app/dw/hoi_sau.py`): nghi phạm lấy từ `facts_daily_*` (graph chỉ làm bằng chứng đường đi); nền 28 ngày liền trước cùng line × model; tỷ lệ = cộng tử / cộng mẫu rồi chia; chênh = tỷ lệ kỳ − nền; đủ mẫu khi cả kỳ và nền ≥ 30 sp và ≥ 5 ngày (thiếu vẫn in, xếp dưới); luôn kèm nhóm lịch / nhân lực. Chi tiết: `docs/kho-du-lieu-MES.md` mục 3 (B40x, B11a).
- *(B10b-1a, luật H16 chủ SP 08/10)* **Lớp thực thể đầu tiên: nhãn SP → PO → nhãn vật tư (có lô) → vật tư**, bảng **riêng** `kg_tt_node` / `kg_tt_edge` (layer `thuc_the`, cột giống `kg_node` / `kg_edge` + `lot_no`) để walk/nút trung tâm của graph danh mục không nở ~3 triệu nút nhãn. Cạnh nhãn SP → lô đi **qua PO**: độ chắc `qua_po` = tập lô đã xuất cho PO, **không** phải lô lắp vào đúng con hàng (chỉ xác nhận lắp ráp B10b-1b mới biết). Ước raw 08/10: ~3,4 tr nút, ~3,0 tr cạnh; độ phủ nhãn SP có PO TMS 98,3% / DJVN 45,0% (nhãn trước go-live), đi tới ≥ 1 lô TMS 93,5% / DJVN 43,8%.

**Nhịp chạy:** **hằng ngày** (Drive có backup mỗi ngày; chạy tuần thì truy vết/cảnh báo trễ tới 7 ngày). Việc nặng không cần mới từng ngày chạy **hằng tuần** (tối Chủ nhật): mức nền 12 tháng cho G12, chấm điểm lại toàn lịch sử.

**Vì sao vẫn đúng tôn chỉ "số từ dữ liệu, không từ LLM":** LLM chỉ chọn công cụ, viết SQL trên view đã khóa, và diễn giải. Mọi con số trong câu trả lời phải truy được về một dòng trong `mes_core` hoặc một phản hồi API — đây là quy tắc chấm điểm mới.

### 7.4 Các giai đoạn (tiếp nối G1–G8)

| # | Việc | Xong khi | Cần gì |
|---|---|---|---|
| **G9 Kho dữ liệu** | Tải backup từ Drive → nạp `mes_raw` → dựng `mes_core` (~20 bảng) → nạp CSV nhật ký → job đêm tự chạy, có báo lỗi | Cùng một câu hỏi lớp A, số từ `mes_core` **khớp số từ API** (đây là bài kiểm tra bắt buộc, chạy mỗi đêm) | Đĩa, cách tải Drive tự động (xem 7.6), tên các bảng MES quan trọng |
| **G10a Graph danh mục + số liệu ngày** | Graph danh mục (`kg_node/kg_edge` loại danh mục), `facts_daily`, tên gọi quen của người dùng (lấy từ CSV nhật ký: người ta gõ gì để tìm cái gì) | Sun hiểu "máy ép số 3", "chuyền lắp A" → mã đúng ≥ 95% trên 100 tên thật; `facts_daily` khớp API | G9 |
| **G10b Graph thực thể + truy vết** (7.3b) | (1) Kiểm MES có nối nhãn SP → lô vật tư không, đo độ phủ; (2) nút/cạnh thực thể có thời gian, dựng theo cửa sổ 60 ngày + đóng băng tháng cũ; (3) truy vết xuôi/ngược; (4) lan tìm nghi phạm có chặn nút trung tâm | Dựng graph < 10 phút/đêm; truy vết một nhãn đầy đủ < 1 giây; lan 3 bước từ một cụm lỗi < 5 giây; báo được % sản phẩm nối tới lô vật tư — **đo trên dữ liệu thật trên 113** | G9, G10a |
| **G11 Hỏi sâu có bằng chứng** | Công cụ `hoi_sau` (graph lan tìm nghi phạm → chấm điểm thống kê có loại ảnh hưởng model/sản lượng → xếp hạng kèm bằng chứng) + `tra_kho`; mọi câu trả lời kèm nguồn; eval lớp D: 30 câu "vì sao/liên quan" có đáp án do người duyệt | ≥ 80% câu lớp D được người duyệt chấm "đúng và đủ bằng chứng" | G10b, người duyệt phía nhà máy |
| **G12 Bất thường + cảnh báo** | `baseline`, `anomalies`, cảnh báo sáng; kiểm bằng lịch sử: chạy trên 12 tháng cũ, so với sự cố thật đã biết | Bắt được ≥ 70% sự cố đã biết, báo giả < 1 cái/ngày/nhà máy | G10, danh sách 20–30 sự cố thật trong năm qua để đối chiếu |
| **G13 Báo cáo nghiên cứu** | Một câu → tài liệu có mục, bảng, biểu đồ, nguồn; lưu và chia sẻ được | Quản lý dùng thay báo cáo tay cho 3 chủ đề đầu | G11 |
| **G14 Kho làm nguồn cho G4.2** | Câu kỳ đã đóng sổ đọc từ `facts_daily` thay vì gọi MES | 0 lượt gọi MES cho kỳ cũ, < 3 giây | G9 — làm được sớm, lợi ngay |

Thứ tự: **G9 → G10a → G14 → G10b → G11 → G12 → G13.** G14 đặt sớm vì rẻ và cho thấy giá trị của kho ngay tuần đầu.

### 7.5 Cách đo giai đoạn 2 — thêm hai lớp eval

| Lớp | Đáp án lấy ở đâu |
|---|---|
| **D. Hỏi sâu** (~30 câu) | Người nhà máy viết đáp án + bằng chứng một lần; chấm: kết luận đúng? bằng chứng đủ? số truy được về `mes_core`? |
| **E. Bất thường** | Chạy ngược trên lịch sử 12 tháng, so với danh sách sự cố thật. Không cần LLM |
| Kiểm khớp kho–API | Mỗi đêm, 20 câu lớp A tính từ `mes_core` phải bằng số API đã chụp. Lệch = job đêm hỏng hoặc hiểu sai bảng — chặn ngay |

### 7.6 Phần cứng — đo trên 113 ngày 19/09/2026

| | Hiện có | Nhận xét |
|---|---|---|
| CPU | Xeon E5-2696 v4, 44 luồng (đời 2016), tải trung bình 10/44 | Đủ cho G9–G14. Nạp 8 GB SQL mỗi đêm mất ~30–60 phút, chạy giờ thấp điểm là được |
| RAM | 62 GB, còn trống 39 GB | Đủ. Postgres kho cần 8–16 GB |
| **Đĩa** | **492 GB, còn 5,2 GB (99%)** | **CHẶN.** Không nạp nổi một bản backup. Trong đó image Docker 194 GB (364 image, chỉ 43 đang dùng), build cache 40 GB (33 GB dọn được) |
| GPU | Không có | **Không cần** chừng nào còn dùng Groq. Chỉ cần nếu muốn chạy LLM/embedding tại chỗ — không đề xuất lúc này |
| Cùng máy | 45 container của ~10 dự án khác đang chạy thật | Job nạp đêm và truy vấn phân tích sẽ giành tài nguyên với MES Test và các API khác |
| `sun_model` | Chiếm 7,8 GB RAM, chỉ phục vụ bước viết lại câu (21 lượt/ngày) | Đề xuất tắt, chuyển viết lại câu sang Groq — được lại 8 GB RAM |

**Nhu cầu giai đoạn 2 (cho 2 nhà máy, giữ 2 năm lịch sử):** đĩa 150–250 GB cho kho (raw + core + facts + 7 bản backup gần nhất), RAM 16 GB cho Postgres kho, CPU 8–16 luồng lúc nạp đêm.

**Đề xuất, theo thứ tự rẻ → chắc:**
1. **Ngay:** dọn 113 (`docker image prune`, xóa build cache) — được ~50 GB. Đủ để bắt đầu G9 với một nhà máy, không đủ để chạy thật.
2. **Nên làm:** gắn thêm **một ổ SSD 2 TB** vào 113, mount riêng cho kho Sun. Rẻ nhất, đủ cho G9–G14 trong 1–2 năm. Rủi ro còn lại: chung CPU với các dự án khác vào giờ nạp.
3. **Nếu muốn tách hẳn** (khi kho đã có người dùng thật): một máy riêng cho "Sun Data" — 16–32 luồng, 128 GB RAM, 2 TB NVMe, không GPU. Máy này cũng là nơi chạy Postgres kho, job đêm và các truy vấn phân tích; 113 chỉ còn chạy chat.
4. **Không mua GPU** cho tới khi có bài toán cụ thể mà Groq/nhà cung cấp không làm được (ví dụ phải chạy LLM tại chỗ vì dữ liệu không được ra ngoài — nếu đó là yêu cầu, nói sớm vì nó đổi cả kiến trúc).

### 7.7 Cần chủ sản phẩm quyết / cung cấp trước G9

| # | Việc | Chặn |
|---|---|---|
| 1 | ~~Chốt sửa Nguyên tắc 1 và chọn cách phân quyền cho kho (7.2)~~ — **chốt 19/09**: bản sao ngoại tuyến được phép; lọc theo nhà máy | — |
| 2 | Đĩa cho 113: danh sách dọn đã gửi, chờ xác nhận từng mục; gắn thêm SSD là việc của chủ sản phẩm | G9 |
| 3 | Tải backup từ Drive tự động — **làm được 19/09 không cần khoá, không cần thư viện**: thư mục để "ai có link" nên liệt kê được từ trang thư mục (`data-id` + tên file) và tải qua `drive.usercontent.google.com/download?id=…&confirm=t` (có tải tiếp). Job đêm G9 dùng đúng cách này. Điều kiện: thư mục giữ chế độ "ai có link"; nếu đổi sang riêng tư thì cần tài khoản dịch vụ | G9 |
| 4 | ~~Duyệt schema backup~~ — **xong 19/09**: [kho-du-lieu-MES.md](kho-du-lieu-MES.md) — 34 bảng nạp, 12 bảng `mes_core`, quy tắc lọc nhà máy sống, cột cấm, ước lượng 35 GB. Còn 3 câu hỏi ở mục 7 của file đó | G9 |
| 5 | ~~Cần lối tắt Drive~~ — không cần nữa (xem 3). CSV nhật ký API đã duyệt: 340.243 dòng, 9 cột (`i_page_id, i_widget_id, i_method, i_action_type, i_param, i_table_id, i_url`), 25.480 URL khác nhau. **Không có cột thời gian và người dùng** → chỉ dùng được để (a) biết màn hình/API nào được dùng nhiều (GI/GR nhập-xuất kho chiếm 40%), (b) lấy ví dụ tham số lọc thật; **không** dùng được cho bất thường quy trình theo thời gian. Nếu nguồn gốc có thời gian + người dùng, xin xuất lại kèm hai cột đó | G10, G12 |
| 6 | ~~Tắt `sun_model`~~ — **chốt 19/09**: 100% Groq. Đã đổi 3 chỗ (intent parser, viết lại câu, chat) sang Groq, gác bằng `LOCAL_LLM_ENABLED=false`; bỏ service `model` khỏi compose; container + image + gguf trên 113 gỡ khi deploy | RAM, đĩa |
| 6b | Dọn đĩa 113 **xong 19/09**: 99% → 54% (trống 216 GB). Đã xoá: build cache, image không dùng, backup cũ 02/2026, gemma4-31b, rocm, video-pipeline (dịch vụ đã dừng và gỡ), xtts, llama.cpp, journal/apt. Giữ: log container (c, cần bật xoay log + khởi động lại Docker vào giờ thấp điểm), `source/data` (j) | — |
| 7 | Người phía nhà máy viết đáp án cho 30 câu lớp D và danh sách sự cố thật năm qua | G11, G12 |
| 8 | **Cơ chế làm việc tự động** (planner → code → test → review) — chủ sản phẩm yêu cầu 19/09; đề xuất thiết kế gửi riêng, chờ duyệt trước khi dựng | Mọi việc từ G9 |

### 7.8 Cách làm việc từ giai đoạn 2

Chủ sản phẩm sẽ đổi cách code, review, test. Đề xuất giữ ba thói quen đã chứng minh hiệu quả ở giai đoạn 1: (1) mọi thay đổi có test không tốn quota chạy trước; (2) một lệnh chạy mọi kiểm thử; (3) không thêm công nghệ mới mà không hỏi. Chi tiết cách làm việc mới: chờ chủ sản phẩm nêu.

---

## 4. Cần chủ sản phẩm cung cấp

| # | Cần gì | Chặn việc nào |
|---|---|---|
| 1 | API dừng máy **có mã nguyên nhân** | G5.1 |
| 2 | API tình trạng máy realtime | G5.2 |
| 3 | ~~Bảng giá các nhà cung cấp~~ — **tạm gác 18/09**, trang so sánh đã sẵn, nhập số vào là chạy | — |
| 4 | Xác nhận MES sẽ truyền `userId`, `userName`, `mesToken` sang Sun | Chi phí theo người, phân quyền |
| 5 | Mã màn hình MES cho các loại dữ liệu còn thiếu (nếu phát hiện thêm) | Link sang MES |
| 6 | ~~Người đọc duyệt tiếng Hàn~~ — **lùi về cuối 18/09** | G7.2 |
| 7 | Tunnel tới MES nhà máy hoạt động khi cần chạy eval lớp B | G1.4 |

---

## 5. Mình không làm (thuộc chủ sản phẩm)

Giấy tờ và chữ ký · chọn sponsor, champion · đo baseline với người dùng thật · đàm phán hợp đồng LLM · định giá bán · đào tạo người dùng · quyết định dọn bí mật khỏi repo và đổi mật khẩu server khi chuyển sang chạy thật.

---

## 6. Nhật ký thay đổi roadmap

| Ngày | Thay đổi |
|---|---|
| 21/09/2026 | Chủ sản phẩm chốt **graph thực thể** (7.3b): ngoài graph danh mục, dựng graph từng nhãn SP/lô vật tư/người/sự kiện để truy xuất nguồn gốc xuôi/ngược và lan tìm nghi phạm; thống kê chấm điểm để kết luận. Vẫn Postgres; AGE/Neo4j chỉ khi đo thấy cần và hỏi trước. G10 tách G10a (danh mục) + G10b (thực thể, truy vết). Chạy hằng ngày, dựng theo cửa sổ 60 ngày + đóng băng tháng cũ; việc nặng hằng tuần. |
| 19/09/2026 | Chủ sản phẩm nêu đích giai đoạn 2 (hiểu mối liên hệ, nghiên cứu sâu, bất thường) và ba nguồn dữ liệu mới (backup SQL 2 nhà máy cập nhật hằng ngày, CSV nhật ký API 1 năm). Viết mục 3b (tổng kết) và mục 7 (giai đoạn 2, G9–G14, phần cứng). **Chưa làm** — chờ chốt nguyên tắc 7.2 và cách làm việc mới. |
| 19/09/2026 | Vòng đo cuối + deploy 113. Bước chọn công cụ: **120b** 23/23 lượt hợp lệ, 27.042 token; **20b** 6/23 lượt Groq trả 400 (JSON sai schema → rơi về luồng cũ), 19.823 token → giữ 120b. Kết quả: eval A 20/20, C 15/15, hội thoại 22/22, cách hỏi người dùng 54/54. Vòng đầu tụt 16/22 + 53/54, đã sửa 3 lỗi thật: "đang…" bị coi là câu mới; "lỗi nhiều nhất mỗi line" mất chiều loại lỗi; "PO đang chạy" ra bảng sản lượng. |
| 19/09/2026 | Chốt phạm vi giai đoạn này: chỉ làm hiểu câu (G2), cảnh báo dữ liệu (G3.4–G3.5), chuẩn hóa tên cột, gộp kiểm thử. Gác 👍/👎 (G8), cache/độ trễ (G4), trang báo cáo, tài liệu FE bổ sung. |
| 19/09/2026 | G2: mốc thời gian về một nguồn `config/time_expressions.yaml` (vi/en/ko, 125 ca kiểm thử), bỏ ~450 dòng regex thời gian rải ở 4 chỗ; câu không nêu mốc → hỏi lại. Trả lời theo ngôn ngữ câu hỏi (kể cả tiếng Hàn), không theo ngôn ngữ giao diện. Model chọn công cụ lên `gpt-oss-120b`. |
| 19/09/2026 | G3.4/G3.5: báo "dữ liệu chưa đầy đủ" khi chạm trần trang MES, "dữ liệu MES lấy lúc hh:mm" khi số của kỳ đang chạy cũ hơn 2 phút — gắn cố định, không qua LLM. |
| 19/09/2026 | Tên cột chuẩn (`app/columns.py`): `lineCode`, `plan_attainment_percent`, `defect_percent`, `yield_percent`, `oa_pct…oee_pct` cho mọi bảng, giá trị số; nhãn vi/en ở `blocks`. Nhờ đó phần insights tỷ lệ đạt (trước đọc cột không tồn tại) chạy lại. G1.6: `python tests/run_all.py` gộp kiểm thử đơn vị + eval + 76 câu. |
| 18/09/2026 | Chốt lại thứ tự: gác G5 (API mới) và bảng giá nhà cung cấp, bỏ việc gán nhãn key, tiếng Hàn làm sau cùng. Hàng đợi: chốt G2 → G4 → G8 → chuẩn hóa tên cột → phần còn lại của G3. |
| 18/09/2026 | G2: dựng lớp chọn công cụ bằng schema (15 công cụ, 3 lớp kiểm), eval bằng luồng cũ (A 20/20, C 15/15). Bật trên 113 sau khi chạy hết bộ hồi quy. |
| 18/09/2026 | G6 xong: trang báo cáo so sánh nhà cung cấp + tổng hợp theo tháng/năm/nhà máy + dự báo. Đo được: bước viết lại câu chiếm 54% token → bắt đầu G4. |
| 18/09/2026 | G1 chạy: dựng bộ ghi/phát lại dữ liệu MES + bộ chấm 5 mặt + 45 câu (20 lớp A, 10 lớp B, 15 lớp C). Sửa 6 lỗi do eval phát hiện, trong đó có lớp từ chối (kéo G3.1–G3.3 lên làm sớm). |
| 18/09/2026 | Lập roadmap. Chốt: chỉ dùng API, quyền thuộc MES, giai đoạn đầu dùng Groq để đo token, model theo loại câu, tiếng Hàn sau eval và làm đầy đủ 100%. Mình quyết: eval 3 lớp (đóng băng kỳ cũ + tính lại độc lập cho dữ liệu sống), tách cache theo kỳ đã đóng sổ. |
