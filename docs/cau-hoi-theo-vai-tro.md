# Câu hỏi theo vai trò — bản đồ từ người dùng thật xuống bảng MES

Bản nháp 27/09/2026 · viết theo yêu cầu chủ sản phẩm ("rà bảng theo đối tượng sử dụng, không theo loại dữ liệu") · **cần người thật trong nhà máy sửa lại mục 2 trước khi dùng để chốt thứ tự nạp bảng**.

---

## 0. Tài liệu này để làm gì

Trước đây chọn bảng để nạp vào kho theo chiều **dưới lên**: nhìn danh sách bảng trong backup rồi hỏi "bảng này có nạp không". Cách đó đã sai một lần: chọn bảng ngày 19/09 theo mục tiêu lúc đó (sản lượng / lỗi / dừng / tồn), tới 21/09 chốt graph thực thể mà **không rà lại**, nên tới lúc dựng graph mới phát hiện thiếu `t_label` (B26).

Tài liệu này đi chiều ngược lại:

```
vai trò  →  câu hỏi thật họ hỏi  →  đường đi trên graph  →  cạnh cần có  →  bảng + cột khoá
```

Bảng nào không nằm trên đường đi của câu hỏi nào thì **không nạp**, và ghi rõ vì sao — để sau này đổi mục tiêu thì biết chỗ mà rà lại.

**Đầu ra dùng để:** chốt thứ tự B27 → B30, và chốt danh sách cạnh của `kg_edge` trong G10b.

---

## 1. Cách đọc

**Trạng thái mỗi cạnh:**

| Ký hiệu | Nghĩa |
|---|---|
| ✅ | Bảng **đã nạp** vào kho, chỉ còn việc dựng cạnh trong `kg_edge` |
| 🔶 | Bảng đã nạp nhưng **khoá nối yếu hoặc phủ thấp** — phải ghi rõ độ chắc |
| ❌ | **Chưa nạp bảng** — nằm ở B27 / B28 / B29 / B30 |
| ❓ | Chưa biết MES có ghi hay không — nằm trong 318 bảng chưa xét (B26) |

**Graph hiện có đúng 5 loại cạnh** (đo trên `sun_core` ngày 27/09/2026, 17.050 nút / 24.271 cạnh):

| Mã | Cạnh | Số cạnh | Có thời gian |
|---|---|---:|---|
| E1 | tổ chức `chứa` tổ chức (nhà máy→xưởng→tổ→nhóm→bộ phận→chuyền→công đoạn→trạm→máy) | 631 | không |
| E2 | vật tư `bom_con` vật tư | 6.093 | không |
| E3 | lệnh SX `po_tren_line` chuyền | 8.099 | không |
| E4 | lệnh SX `po_lam_model` vật tư | 8.102 | không |
| E5 | đối tác `ncc_da_nhap` vật tư | 1.000 | có |

**95,9% số cạnh không gắn mốc thời gian** và **không có cạnh nào chạm tới lỗi, dừng máy, con hàng, lô, hay người.** Nói cho đúng: cái đang có là **sơ đồ danh mục**, chưa phải graph truy vết.

Các mã cạnh mới (N1–N31) được định nghĩa ở **mục 3**.

---

## 2. Bảy vai trò

Thứ tự theo mức độ cần graph. Vai trò 1–5 là nhóm chính chủ sản phẩm nêu (SX, kế hoạch, mua hàng) cộng hai nhóm dùng truy vết nhiều nhất (chất lượng, bảo trì).

---

### 2.1 Tổ trưởng chuyền / Quản đốc sản xuất

> **Người thật:** người đứng chuyền, trả lời trước giao ban đầu ca. Hỏi về **ca này, chuyền này, hôm qua**. Cần câu trả lời trong vài giây, không cần lịch sử dài.

| # | Câu hỏi | Đường đi trên graph | Cạnh cần | Tình trạng |
|---|---|---|---|---|
| SX-01 | Ca này chuyền CA01 ra được bao nhiêu, so kế hoạch thiếu bao nhiêu? | chuyền → lượt quét (ca, ngày) · lệnh SX → số kế hoạch | N1, E3 | ✅ dựng được ngay |
| SX-02 | Sao ca 2 hôm qua chuyền MO01 tụt 20% so với ca 1? | chuyền → lượt quét theo ca → so nền; rẽ sang dừng máy, lỗi, người trực | N1, N3, N2, N11 | ✅ trừ N11 🔶 |
| SX-03 | Chuyền tôi đang chạy lệnh nào, còn bao nhiêu con nữa xong? | chuyền → lệnh SX đang mở → đã quét / kế hoạch | E3, N1 | ✅ |
| SX-04 | Công đoạn nào đang là nút thắt của chuyền hôm nay? | chuyền → công đoạn → lượt quét theo giờ; so tact time chuẩn | N1, E1, N12 | ✅ |
| SX-05 | Máy nào trên chuyền tôi dừng nhiều nhất tuần này, tổng bao nhiêu phút, lý do gì? | chuyền → trạm → máy → lần dừng → nguyên nhân | E1, N3 | ✅ TMS · 🔶 DJVN (gần như không ghi dừng máy) |
| SX-06 | Hôm nay chuyền tôi lỗi nhiều nhất là hiện tượng gì, ở công đoạn nào? | chuyền → công đoạn → lỗi → hiện tượng | N2 | ✅ TMS · DJVN chỉ có lỗi cấp linh kiện |
| SX-07 | Ca hôm nay thiếu người ở công đoạn nào so với định biên? | chuyền × ngày × ca → người trực | N11 | 🔶 khớp 6,2% TMS / 0% DJVN — ca 12h vs ca 8h chưa có luật quy đổi (B27c) |
| SX-08 | Model này còn chuyền nào chạy được (để chuyển lệnh)? | model → lệnh SX cũ → chuyền; hoặc model → quy trình chuẩn → chuyền | E4, E3, N19 | ✅ theo lịch sử · ❌ theo quy trình chuẩn (B28) |
| SX-09 | Vật tư cho lệnh đang chạy còn đủ tới hết ca không? | lệnh → model → BOM → vật tư → tồn line | E4, E2, N5 | ✅ |
| SX-10 | Tuần này chuyền tôi so tuần trước: sản lượng, tỷ lệ lỗi, thời gian dừng? | chuyền → lượt quét / lỗi / dừng, gom tuần | N1, N2, N3 | ✅ |
| SX-11 | Đơn hàng gấp này chạy chuyền tôi mất bao lâu? | model → tact time × số lượng; đối chiếu tact thực tế | N12, N23, N1 | ✅ chuẩn · ❌ tact biến thể (B28) |
| SX-12 | Con hàng vừa quét bị báo lỗi — trước đó nó đi qua trạm nào? | serial → lượt quét theo trạm, theo thời gian | **N15, N1** | ❌ **cần nhãn (B27)** |

---

### 2.2 Nhân viên kế hoạch sản xuất

> **Người thật:** người lên và điều chỉnh lệnh SX, chịu trách nhiệm giao hàng đúng hạn. Hỏi về **tuần này và 4 tuần tới**, và luôn hỏi tiếp câu "**vì sao**".

| # | Câu hỏi | Đường đi trên graph | Cạnh cần | Tình trạng |
|---|---|---|---|---|
| KH-01 | Lệnh SX nào đang trễ so với kế hoạch, trễ mấy ngày? | lệnh SX → ngày kế hoạch vs lượt quét cuối | E3, N1 | ✅ |
| KH-02 | **Lệnh này trễ vì gì** — thiếu vật tư, máy hỏng, thiếu người, hay lỗi phải làm lại? | lệnh → chuyền → (dừng máy ∪ lỗi ∪ người trực ∪ xuất kho thiếu) trong đúng khoảng ngày chạy lệnh | N1, N2, N3, N5, N11 + **mọi cạnh phải có thời gian** | ✅ dữ liệu có · ❌ cạnh chưa có thời gian |
| KH-03 | Tuần tới chuyền nào còn trống công suất? | chuyền → lịch làm việc (giờ khả dụng) − lệnh đã xếp | N10, E3, N12 | ✅ |
| KH-04 | Chèn đơn gấp model X vào tuần này thì đụng lệnh nào? | model → chuyền chạy được → lệnh đang xếp trên chuyền đó | E4, E3, N19 | ✅ theo lịch sử · ❌ quy trình chuẩn (B28) |
| KH-05 | Model này chạy chuyền nào nhanh nhất — tact thực tế so chuẩn? | model × chuyền → lượt quét → nhịp thực tế; so `t_md_tact_time` | N1, N12 | ✅ |
| KH-06 | Nhu cầu vật tư cho kế hoạch 4 tuần tới, cái nào sẽ thiếu? | kế hoạch → model → BOM nhiều cấp → vật tư → tồn + hàng đang về | E2, E4, N5, N9 | ✅ thô · ❌ MRP thật (B29) |
| KH-07 | Lệnh này làm được bao nhiêu, hỏng bao nhiêu, còn nợ bao nhiêu? | lệnh → lượt quét · lệnh → lỗi | N1, N2 | ✅ |
| KH-08 | Tháng này tỷ lệ hoàn thành kế hoạch từng chuyền? | chuyền → lệnh → kế hoạch vs thực tế, gom tháng | E3, N1 | ✅ |
| KH-09 | Lô giao khách ngày X gồm những lệnh nào, xong chưa? | kế hoạch xuất bán → lệnh → lượt quét | N5, E3, N26 | 🔶 · ❌ `t_delivery_info` (B29) |
| KH-10 | Model này cần vật tư gì, tổng nhu cầu cho 1.000 con? | model → BOM nhiều cấp → vật tư × hệ số | E2 | ✅ (`t_md_flatting_bom` đã nạp) |
| KH-11 | Dự báo khách cho model này 3 tháng tới, so năng lực chuyền? | dự báo → model → chuyền → công suất | **N25** | ❌ (B29) |
| KH-12 | Lệnh này đang nằm ở công đoạn nào, bao nhiêu % qua từng công đoạn? | lệnh → lượt quét theo công đoạn | N1, E1 | ✅ |

---

### 2.3 Nhân viên mua hàng / vật tư

> **Người thật:** đặt hàng NCC, theo hàng về, xử lý khi hàng lỗi. Câu quan trọng nhất của vai trò này là câu **thu hồi** (MH-03) — và đó đúng là câu graph hiện tại **không trả lời được**.

| # | Câu hỏi | Đường đi trên graph | Cạnh cần | Tình trạng |
|---|---|---|---|---|
| MH-01 | NCC nào giao trễ nhiều nhất 6 tháng qua? | NCC → PO mua → ngày hẹn vs ngày nhập thật | N9, N4 | ✅ |
| MH-02 | Lô của NCC X có tỷ lệ kiểm nhập không đạt bao nhiêu, so NCC khác cùng mặt hàng? | NCC → lô nhập → kết quả kiểm nhập | N4, N6 | 🔶 nối được tới **phiếu nhập**, chưa tới **từng lô** |
| MH-03 | **Lô vật tư này đã vào những sản phẩm nào rồi? Đã xuất cho khách chưa?** | lô → nhãn → xuất cho chuyền → lệnh SX → con hàng (serial) → phiếu xuất bán | **N16, N15, N5** | ❌ **cần nhãn (B27) — câu chặn nặng nhất của vai trò này** |
| MH-04 | Vật tư nào sắp hết, còn đủ mấy ngày sản xuất? | vật tư → tồn → tốc độ tiêu thụ (xuất kho theo ngày) → hàng đang về | N5, N9 | ✅ |
| MH-05 | PO mua nào chưa về, dự kiến khi nào, có chặn lệnh SX nào không? | PO mua → vật tư → BOM ngược → model → lệnh đang xếp | N9, E2, E4 | ✅ |
| MH-06 | Vật tư này mua từ mấy NCC, tỷ trọng và giá từng NCC? | vật tư → NCC → lượng nhập; giá | E5, N4, **N27** | ✅ lượng · ❌ giá (B29, **có cột nhạy cảm — chủ sản phẩm phải duyệt**) |
| MH-07 | Tháng này về bao nhiêu lô, bị trả bao nhiêu? | phiếu nhập → kết quả kiểm → quyết định | N4, N6 | ✅ |
| MH-08 | Lỗi ngoài thị trường của model Y có dính lô vật tư nào không? | khiếu nại → model → serial → lô vật tư → NCC | N7, **N15, N16**, E5 | ❌ **đứt ở serial → lô (B27)** |
| MH-09 | Tồn gia công ở NCC là bao nhiêu, khớp số họ báo không? | NCC → tồn gia công cuối kỳ | ✅ `t_supplier_stock_report_closing` | ✅ |
| MH-10 | Vật tư nào tồn lâu không dùng? | vật tư → lần xuất gần nhất vs tồn hiện tại | N5 | ✅ |
| MH-11 | Đổi sang NCC khác cho mã này thì rủi ro gì — họ từng giao lỗi chưa? | NCC → lịch sử kiểm nhập + lỗi sản xuất truy ngược về lô của NCC đó | N4, N6, **N16** | 🔶 tới mức NCC · ❌ tới mức lô |
| MH-12 | Giá mã này biến động thế nào 12 tháng qua? | vật tư → giá theo kỳ → tỷ giá | **N27** | ❌ (B29, cần duyệt) |

---

### 2.4 QC / QA (IQC – PQC – OQC)

> **Người thật:** người phải trả lời khách hàng và phải ra quyết định thu hồi. Đây là vai trò **cần graph nhất** — mọi câu đều là truy vết, và hiện **không câu nào trả lời đủ được**.

| # | Câu hỏi | Đường đi trên graph | Cạnh cần | Tình trạng |
|---|---|---|---|---|
| QA-01 | **Con hàng serial này dùng lô vật tư nào, chạy máy nào, ca nào, ai trực?** | serial → lệnh SX → lượt quét (trạm, máy, ca, giờ) → người trực; serial → nhãn vật tư → lô → NCC | **N15, N16**, N1, N11, E5 | ❌ **câu chủ lực, 0/5 cạnh có** |
| QA-02 | Lô nghi ngờ này đã vào serial nào, đã xuất cho khách chưa? | = MH-03 chiều xuôi | **N16, N15**, N5 | ❌ (B27) |
| QA-03 | Tỷ lệ lỗi hiện tượng Z tuần này tăng — tăng ở chuyền / máy / ca / lô nào? | lỗi → hiện tượng → (chuyền, công đoạn, máy, ca) → so nền; rẽ sang lô vật tư | N2, E1, **N16** | 🔶 tới máy/ca · ❌ tới lô |
| QA-04 | Lỗi này lần trước xảy ra khi nào, nguyên nhân gốc là gì, đã làm gì? | hiện tượng → các lần xảy ra (thời gian) → nguyên nhân → hành động khắc phục | N2, **N21, N22** | 🔶 · ❌ nguyên nhân + hành động (B28) |
| QA-05 | Khiếu nại model Y: các con hàng đó có điểm chung gì? | khiếu nại → serial → lan 2–3 bước (máy, ca, người, lô, NCC) → chấm điểm thống kê | N7, **N15**, N1, N11, **N16** | ❌ — đây chính là "lan tìm nghi phạm" của G11 |
| QA-06 | Kiểm nhập lô này kết quả ra sao, ai quyết cho vào? | lô → phiếu kiểm nhập → mẫu → quyết định | N6, **N20** | 🔶 · ❌ mẫu + quyết định (B28) |
| QA-07 | **Thông số máy lúc chạy con hàng lỗi này có bất thường không so với con hàng đạt?** | serial → thông số máy (`t_equipment_raw_data.serial` → `.value`) → so phân bố của serial đạt | **N28, N29** | ❌ **(B30) — chủ sản phẩm 27/09 đánh dấu ưu tiên** |
| QA-08 | Công đoạn nào sinh lỗi, trôi tới công đoạn nào mới phát hiện? | lỗi → công đoạn phát hiện; serial → lượt quét → công đoạn đã qua | N2, **N15**, N1 | ❌ |
| QA-09 | Tỷ lệ lỗi theo ca / theo người có khác nhau không? | lỗi → ca / người trực → so nền, loại ảnh hưởng model và sản lượng | N2, N11 | 🔶 (N11 phủ 6,2%) |
| QA-10 | Sau khi đổi NCC / đổi máy / đổi quy trình ngày X, tỷ lệ lỗi có đổi không? | mốc thời gian → so hai khoảng, cùng model cùng chuyền | N2 + **mọi cạnh có thời gian** | ❌ 95,9% cạnh chưa có thời gian |
| QA-11 | Model này lỗi nào hay gặp nhất 12 tháng, xu hướng tăng hay giảm? | model → lỗi → hiện tượng, gom tháng | N2, E4 | ✅ |
| QA-12 | Hiện tượng này thường do nguyên nhân nào (theo bảng ánh xạ của nhà máy)? | hiện tượng → nguyên nhân | **N21** | ❌ `t_factory_symptom_cause_mapping` (B28) |

---

### 2.5 Kỹ thuật / Bảo trì thiết bị

> **Người thật:** giữ máy chạy, muốn biết trước khi hỏng. Đây là vai trò mà `t_equipment_raw_data` quyết định gần như toàn bộ giá trị.

| # | Câu hỏi | Đường đi trên graph | Cạnh cần | Tình trạng |
|---|---|---|---|---|
| BT-01 | Máy này tháng này dừng mấy lần, tổng bao lâu, nguyên nhân gì? | máy → lần dừng → nguyên nhân | N3 | ✅ TMS · 🔶 DJVN |
| BT-02 | **Trước khi máy hỏng lần trước, thông số có dấu hiệu gì?** | máy → thông số theo thời gian → cửa sổ trước lần dừng | **N28, N29, N30** | ❌ (B30) |
| BT-03 | Máy nào sắp tới hạn bảo trì mà chưa làm? | máy → lịch bảo trì → kết quả bảo trì gần nhất | N8 | ✅ |
| BT-04 | Sau lần bảo trì gần nhất, máy này chạy ổn hơn không? | máy → mốc bảo trì → so dừng / lỗi / thông số trước–sau | N8, N3, N2, **N28** | 🔶 · ❌ thông số |
| BT-05 | Máy nào gây lỗi sản phẩm nhiều nhất? | máy → trạm → lỗi tại trạm đó; chuẩn hoá theo sản lượng | E1, N2, N1 | ✅ |
| BT-06 | Phụ tùng nào thay nhiều nhất, tồn bảo trì còn không? | bảo trì → phụ tùng → tồn kho bảo trì | N8 | 🔶 `t_maintenance_stock_closing_report_closing_qty` đã nạp, cạnh chưa dựng |
| BT-07 | Rung của máy ép số 3 có xu hướng tăng không? | máy → rung theo thời gian | **N30** | ❌ `t_vibration` (B30) |
| BT-08 | Dừng loại nào do kỹ thuật, loại nào do tổ chức sản xuất? | lần dừng → nguyên nhân → phân loại (luật hai loại dừng đã chốt 20/09) | N3 | ✅ |
| BT-09 | Máy này chạy bao nhiêu giờ từ lần đại tu gần nhất? | máy → lịch làm việc chuyền + lượt quét → giờ chạy; mốc bảo trì | N8, N10, N1 | ✅ |
| BT-10 | Hai máy cùng loại, máy nào hay hỏng hơn, khác nhau chỗ nào? | nhóm máy → các máy → dừng / lỗi / thông số | E1, N3, N2, **N28** | 🔶 · ❌ thông số |

---

### 2.6 Thủ kho / Quản lý kho

> **Người thật:** nhập, xuất, kiểm kê. Phần lớn câu đã trả lời được, trừ câu theo **nhãn**.

| # | Câu hỏi | Cạnh cần | Tình trạng |
|---|---|---|---|
| KO-01 | Hôm nay phải xuất gì, cho chuyền nào? | N5 | ✅ (`t_md_good_issue_plan` đã nạp) |
| KO-02 | Tồn sổ và tồn thực lệch ở mã nào? | N4, N5 | ✅ |
| KO-03 | **Nhãn này đang ở đâu, còn bao nhiêu, đã đi qua những bước nào?** | **N16, N17** | ❌ (B27) |
| KO-04 | Vật tư nào tồn lâu / quá hạn? | N5 | ✅ |
| KO-05 | Vị trí bin nào đang trống? | ✅ `t_md_bin` | ✅ |
| KO-06 | Tháng này nhập bao nhiêu, xuất bao nhiêu, chênh tồn có khớp không? | N4, N5 | ✅ |

---

### 2.7 Giám đốc nhà máy / Ban giám đốc

> **Người thật:** không hỏi chi tiết, hỏi **tổng hợp và so sánh**. Phần lớn đã có; giá trị thêm của graph là câu "**vì sao**" phía sau mỗi con số.

| # | Câu hỏi | Cạnh cần | Tình trạng |
|---|---|---|---|
| GD-01 | OEE từng chuyền tháng này so tháng trước? | N1, N3, N10, N2 | ✅ |
| GD-02 | Ba nguyên nhân mất thời gian lớn nhất, chiếm bao nhiêu %? | N3 | ✅ TMS · 🔶 DJVN |
| GD-03 | Chi phí do lỗi (scrap) tháng này? | N2, **N27** | 🔶 số lượng ✅ · ❌ quy ra tiền (cần duyệt) |
| GD-04 | Tỷ lệ giao hàng đúng hạn? | **N26**, E3, N1 | ❌ (B29) |
| GD-05 | TMS và DJVN khác nhau chỗ nào đáng chú ý tháng này? | tổng hợp hai nhà máy | ✅ |
| GD-06 | Sản lượng tụt tháng này — vì sao? | lan từ chỉ số xuống nguyên nhân | toàn bộ N1–N3, N11 **có thời gian** | ❌ |

---

## 3. Kho cạnh — tổng hợp

### 3.1 Cạnh dựng được ngay từ bảng ĐÃ nạp (không cần nạp thêm gì)

| Mã | Cạnh | Bảng nguồn (đã nạp) | Số câu hỏi cần nó |
|---|---|---|---|
| N1 | lệnh SX / chuyền / công đoạn / trạm ↔ **lượt quét** (ngày, ca, giờ) | `t_production_scan` | **21** |
| N2 | lỗi ↔ lệnh, chuyền, công đoạn, trạm, hiện tượng, ngày | `t_process_defect`, `t_part_defect` | **16** |
| N3 | lần dừng ↔ máy, chuyền, lệnh, nguyên nhân, ngày | `t_loss_time`, `t_machine_loss`, `t_production_loss` | **11** |
| N4 | phiếu nhập ↔ vật tư, NCC, ngày | `t_good_receipt_result` | 7 |
| N5 | phiếu xuất ↔ vật tư, chuyền, lệnh, ngày | `t_good_issue_result`, `t_stock_movement` | 12 |
| N6 | kiểm nhập ↔ phiếu nhập, kết quả | `t_inspection_gr_result`, `t_inspection_gr_plan_result` | 4 |
| N7 | khiếu nại thị trường ↔ model | `t_market_defect` | 2 |
| N8 | bảo trì ↔ máy, ngày | `t_pm_schedule`, `t_pm_result`, `t_maintenance_equipment` | 4 |
| N9 | PO mua ↔ NCC, vật tư, ngày hẹn / ngày về | `t_md_purchase_order(_detail)`, `t_inbound_delivery` | 4 |
| N10 | lịch làm việc ↔ chuyền, ngày, ca | `t_md_work_calendar(_summary)` | 3 |
| N11 | người trực ↔ chuyền × ngày × ca | `t_md_daily_workforce_info` | 7 — 🔶 **phủ 6,2% TMS / 0% DJVN** |
| N12 | tact time chuẩn ↔ model × công đoạn | `t_md_tact_time` | 4 |

> **Đây là phần đáng làm trước nhất.** Dữ liệu đã nằm trong kho, chỉ thiếu việc dựng cạnh. Riêng N1+N2+N3 đã chạm **34/70 câu hỏi** (48 lượt dùng).

### 3.2 Cạnh cần nạp thêm bảng

| Mã | Cạnh | Bảng | Việc | Số câu chặn |
|---|---|---|---|---|
| **N15** | **con hàng (serial) ↔ lệnh SX, trạm, thời gian** | `t_serial_label`, `t_serial_label_detail`, `t_serial_label_construction` | B27 | **7** |
| **N16** | **nhãn ↔ vật tư ↔ lô ↔ phiếu nhập** | `t_label`, `t_label_detail` | B27 | **8** |
| N17 | thùng ↔ nhãn con | `t_box_label*`, `t_intertrade_label*` | B27 | 1 |
| N18 | người ↔ tổ / bộ phận | `t_hr_employee`, `t_hr_department`, `t_md_employee*` | B27 | 0 trực tiếp — cần để **gọi tên** người trong N11 |
| N19 | model ↔ quy trình chuẩn ↔ công đoạn | `t_bill_of_process(_detail,_component)`, `t_work_instruction` | B28 | 2 |
| N20 | mẫu kiểm ↔ kết quả ↔ quyết định | `t_inspection_sample_data(_detail,_decision)` | B28 | 1 |
| **N21** | **hiện tượng lỗi ↔ nguyên nhân** | `t_factory_symptom_cause_mapping`, `t_md_defect_symptom_class`, `t_md_defect_cause_class` | B28 | 2 |
| N22 | hành động khắc phục theo thời gian | `t_iqc_defect_action_timeline`, `t_pqc_defect_action_timeline` | B28 | 1 |
| N23 | tact biến thể / cycle time | `t_md_cycle_time`, `t_md_tact_time_variant` | B28 | 1 |
| N24 | nhu cầu vật tư (MRP) | `t_material_requirement_planning`, `t_mrp_*` | B29 | 1 (KH-06 hiện đang dùng cách thô) |
| N25 | dự báo nhu cầu / giao hàng | `t_demand_forecast*`, `t_shipping_forecast*`, `t_supplying_forecast*` | B29 | 1 |
| N26 | giao hàng thật ↔ lệnh ↔ khách | `t_delivery_info` | B29 | 2 |
| N27 | giá / tỷ giá / phí gia công | `t_material_costing`, `t_key_material_price`, `t_md_exchange_rate`, `t_subcontract_fee` | B29 | 3 — **cần chủ sản phẩm duyệt (dữ liệu giá)** |
| **N28** | **thông số máy ↔ con hàng (`serial`) ↔ thời gian** | `t_equipment_raw_data` (~40 bảng tháng) | B30 | **4** |
| N29 | tên thông số | `t_equipment_parameter`, `t_equipment_data_parameter_name_mapping` | B30 | 2 |
| N30 | rung ↔ máy ↔ thời gian | `t_vibration` | B30 | 2 |
| N31 | nhật ký giao dịch máy | `t_machine_transaction_log` | B30 | ❓ chưa có câu hỏi nào cần — **ứng viên KHÔNG nạp** |

### 3.3 Điều kiện phải kiểm trước khi hứa (7.3b)

1. **MES có nối nhãn sản phẩm → lô vật tư không?** Nếu **có** → truy vết tới từng con hàng (N15+N16 đủ). Nếu **không** → cạnh serial–lô chỉ suy theo thời gian (cùng chuyền, cùng lúc lô đang dùng), **độ chắc thấp, phải ghi rõ độ phủ**. Đây là điều kiện đã ghi trong ROADMAP 7.3b và **vẫn chưa kiểm**.
2. **`t_equipment_raw_data.serial` có khớp serial của nhãn không**, hay là mã riêng của máy? Nếu không khớp thì N28 mất gần hết giá trị. **Đo trước khi nạp 40 bảng.**
3. **Dung lượng `t_equipment_raw_data` từng tháng** (B30 bước 1) — gần như chắc là nhóm nặng nhất trong backup.
4. **Luật quy đổi ca 12h ↔ ca 8h** (B27c) — chưa có thì N11 đứng ở 6,2%.

### 3.4 Bảng ứng viên KHÔNG nạp (ghi để sau này khỏi rà lại)

`*_history` · `email_record` · `data_directory_error_log` · `t_interface_data*` · `qrtz_*` (lịch chạy job) · `document_*` · HR lương (`t_hr_overtime`) · `t_machine_transaction_log` (N31 — chưa câu hỏi nào cần).

---

## 4. Thứ tự đề xuất

| Đợt | Làm gì | Vì sao trước | Mở khoá |
|---|---|---|---|
| **0** | Dựng N1, N2, N3 + **gắn thời gian cho mọi cạnh** từ bảng đã nạp | Không tốn nạp gì thêm, dữ liệu đã có trong kho | **34/70 câu hỏi**; sửa lỗi "95,9% cạnh không có thời gian" |
| **1** | B27 — nhãn (N15, N16) | Câu chủ lực của QA và mua hàng đều đứng ở đây | **10 câu**: QA-01, QA-02, QA-03, QA-05, QA-08, MH-03, MH-08, MH-11, SX-12, KO-03 |
| **2** | B30 — `t_equipment_raw_data` (N28, N29) *sau khi đo dung lượng và kiểm khớp `serial`* | Chủ sản phẩm 27/09 đánh dấu ưu tiên; là nền của chẩn đoán/dự đoán | **5 câu**: QA-07, BT-02, BT-04, BT-07, BT-10 |
| **3** | B28 — nguyên nhân lỗi (N21, N22, N20) | Biến "có lỗi" thành "vì sao lỗi" | **4 câu**: QA-04, QA-06, QA-12, SX-08 |
| **4** | B29 — kế hoạch / giao hàng (N24–N26); **N27 chờ duyệt riêng** | Phục vụ kế hoạch và BGĐ, không chặn truy vết | **4 câu**: KH-06, KH-09, KH-11, GD-04 |

Còn lại N4–N12, N17–N19, N23 dựng kèm theo đợt gần nhất có bảng tương ứng.

---

## 5. Cần người thật xác nhận

Mục 2 là **bản nháp do Sun viết**, chưa phải câu của người dùng thật. Trước khi dùng nó để chốt thứ tự nạp bảng, xin người trong nhà máy làm ba việc:

1. **Gạch câu không ai hỏi** — thà ít mà đúng.
2. **Thêm câu đang phải làm tay** — đặc biệt câu phải mở nhiều màn hình MES mới trả lời được; đó là chỗ graph có giá trị nhất.
3. **Chấm 3 câu quan trọng nhất của vai trò mình** — dùng để xếp lại thứ tự mục 4.

Vai trò 2.2 (kế hoạch) và 2.3 (mua hàng) là hai chỗ Sun đoán nhiều nhất, cần sửa kỹ nhất.

---

## 6. Nhật ký

| Ngày | Thay đổi |
|---|---|
| 27/09/2026 | Tạo bản nháp. Chủ sản phẩm duyệt cách làm "rà bảng theo vai trò" thay cho cách chia nhóm ①–⑦ của B26. Số liệu graph đo trên `sun_core` cùng ngày (17.050 nút / 24.271 cạnh / 5 loại quan hệ / 95,9% cạnh không có thời gian). |
