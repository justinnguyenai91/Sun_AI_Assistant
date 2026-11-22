# BAO-KHOANH-E935K2 (M3, KHOANH — chỉ đọc, không sửa code, GS E933)

Gốc: `ad4778fb55a5` (git log trong ws: `22d1aa7 goc ad4778fb55a5`). Nguồn commit ghi theo git log trong ws.
Cách làm: trích 9 phiếu JSON thật từ `docs/phien/PHIEU-THAT-E933.md`, chạy thuần
`ticket_adapter.to_legacy_obj(ticket, question)` → `hieu_cau.kiem_khung(legacy, cau, {})` →
`kieu_thoi_gian.doi_moc(khung.thoi_gian, hom_nay=date(2026-11-21), bay_gio=2026-11-21 10:00 VN, loai_so='san_xuat')`.
Không gọi LLM, không gọi MES. Không cần stub groq_keys (ba module trên không import nó; chỉ `tool_selector.py:3448` mới import khi gọi LLM).

## (1) Bảng 9 phiếu

| # | Phiếu (kiểu / nguyên_văn / từ–đến) | Khung sau kiem_khung | doi_moc ra | File:dòng quyết định |
|---|---|---|---|---|
| 1 | vi, `ky_lich`, nv=`quý 1 và quý 2 năm nay`, don_vi=`quy`, nam=`năm nay`, tu/den rỗng | `thoi_gian={kieu: khong_ro, nguyen_van: 'quý 1 và quý 2 năm nay'}` (adapter đã khong_ro, kiem_khung giữ nguyên) | HoiLai `kieu_la` | `ticket_adapter.py:858-859` (`_period_list_frame`: `len(listed)>1 or kieu=='ky_lich'` → `_ask_back_frame`); `doi_moc` gặp khong_ro tại `kieu_thoi_gian.py:2819` |
| 2 | en, `khoang`, nv=`Q1 and Q2 this year`, tu=`Q1 this year`, den=`Q2 this year`, chia_theo=[quarter] | adapter ra khoang đúng (tu/den = ngay_ten `Q1 this year`/`Q2 this year`); **kiem_khung BỎ thoi_gian** (`khung.thoi_gian = null`; `kiem_khung_thoi_gian` → `{kieu: khong_ro}` không kèm cụm) — khớp phiếu prod: plan.time_result=null, args không from/to | không chạy được (không còn thoi_gian) | `hieu_cau.py:2092-2094`: khung con ngay_ten không có `ngay/thang/nam_nguyen_van` nào → `_kiem_thoi_gian` trả None; cửa tách năm `hieu_cau.py:1444,1473` (`_split_composed_endpoint` đòi `_DUOI_NAM_KY` = năm bằng SỐ; `Q1 this year` là năm tương đối nên trả None) |
| 3 | ko, `ky_lich`, nv=`올해 1분기와 2분기`, don_vi=`quy`, nam rỗng | như #1: `{kieu: khong_ro, nguyen_van: '올해 1분기와 2분기'}` | HoiLai `kieu_la` | `ticket_adapter.py:858-859` như #1 (trước đó `_listed_periods` đếm được 2 quý) |
| 4 | vi, `khoang`, nv=`tháng 9 so với tháng 6`, tu=`tháng 6`, den=`tháng 9`, y_dinh=`so_sanh`, chia=[month] | khoang giữ nguyên qua kiem_khung; khung vẫn mang `y_dinh=so_sanh`, `chieu=[month]` | Moc `{from: 2026-06-01, to: 2026-09-30, do_chi_tiet: khoang, nguon: khung}` — GỘP cả tháng 7, 8 | `kieu_thoi_gian.py:2788-2818` (nhánh khoang: `frm=rg_tu[0], to=rg_den[1]`) |
| 5 | en, `khoang`, nv=`September versus June`, tu=`June`, den=`September`, y_dinh=`so_sanh`, chia=[month] | như #4 | Moc `2026-06-01..2026-09-30` — gộp | `kieu_thoi_gian.py:2788-2818` như #4 |
| 6 | ko, `khoang`, nv=`9월 대비 6월`, tu=`6월`, den=`9월`, y_dinh=`so_sanh`, chia=[] | như #4 (chieu=None) | Moc `2026-06-01..2026-09-30` — gộp | `kieu_thoi_gian.py:2788-2818` như #4 |
| 7 | vi, `ky_lich`, nv=`Q1 và Q3 2026`, don_vi=`quy`, nam=`2026`, y_dinh=`so_sanh` | `{kieu: khong_ro, nguyen_van: 'Q1 và Q3 2026'}` (y_dinh=so_sanh vẫn ở khung) | HoiLai `kieu_la` | `ticket_adapter.py:858-859` như #1 |
| 8 | en, `ky_lich`, nv=`Q1 and Q3 2026`, don_vi=`quy`, nam=`2026` | như #7 (không y_dinh) | HoiLai `kieu_la` | `ticket_adapter.py:858-859` như #1 |
| 9 | ko, `ngay_ten`, nv=`2026년 1분기와 3분기`, nam=`2026년`, kèm chua_hieu=[1분기, 3분기 loai=ky] | `{kieu: khong_ro, nguyen_van: '2026년 1분기와 3분기'}` | HoiLai `kieu_la` | `ticket_adapter.py:897-898` (`_period_list_frame`: hai kỳ không `_ke_tiep` → `_ask_back_frame`) |

Đối chứng bằng hàm thuần (cùng ngày cố định), để tách lỗi từng tầng:

- Quý ĐƠN qua doi_moc TỐT cả 3 ngôn ngữ: `ky_lich don_vi=quy 'quý 1 năm nay'` → `2026-01-01..2026-03-31`; `'Q1 this year'` → cùng khoảng; `'Q3 2026'` → `2026-07-01..2026-09-30`. Tức doi_moc CÓ đọc quý trong khoảng; `time_expressions.hieu_thoi_gian` cũng đọc quý đủ vi/en/ko (key `quarter_year`, do_chi_tiet `quy`).
- Khung khoang tay `{tu: ngay_ten 'Q1 this year', den: ngay_ten 'Q2 this year'}` qua THẲNG doi_moc (bỏ qua kiem_khung) → `2026-01-01..2026-06-30` đúng H34. Vậy #2 hỏng DUY NHẤT ở kiem_khung, không ở adapter, không ở doi_moc.
- `is_compare_gap(nguyen_van)` = True cho #4/#5/#6, False cho mọi phiếu 'và/and/와' — helper E917A NHẬN ĐÚNG cụm so sánh, chỉ là không được gọi cho kiểu khoang (xem (3)).
- `_listed_periods` đếm đúng 2 kỳ cho cả 9 phiếu (quý: #1,2,3,7,8,9; tháng: #4,5,6) — tầng đếm kỳ không hỏng.

## (2) Quý LIỀN KỀ (Q1+Q2)

Luật mong đợi — `docs/kho-du-lieu-MES.md:132` (H34=a, nguyên văn): «"Q3 và Q4 năm 2026", "quý 3 và quý 4", "tháng 7 và tháng 8"… là **một khoảng thời gian liền** (Q3..Q4 = 01/07–31/12/2026), dùng để chọn dữ liệu. Không tách thành hai kỳ so sánh, không hỏi lại.» Và `:134`: không có bối cảnh thì mặc định chia theo đúng đơn vị đang hỏi (hỏi quý → chia theo quý). Kỳ vọng đúng cho #1–#3: MỘT khoảng `2026-01-01..2026-06-30`, chia theo quý, KHÔNG hỏi lại. Hiện cả 3 đều hỏi lại (hàng A, trái H34).

Hỏng theo từng kiểu phiếu:

- **`ky_lich` don_vi=`quy`, nguyên_văn liệt kê 2 quý (#1, #3)** — hỏng ở ADAPTER. `_legacy_thoi_gian` gọi `_period_list_frame` (`ticket_adapter.py:983`), hàm này tại `:858-859` trả `_ask_back_frame` cho MỌI phiếu ky_lich có ≥2 kỳ, kể cả liền kề, trước khi xét gộp. Lý do gốc ở `:913-921` (chú thích E856 V2): đầu mút quý KHÔNG dựng lại được thành khung con liên tục cho kiem_khung — token quý trần + năm đọc thành CẢ NĂM (hoặc thành tháng khi ghi vào thang_nguyen_van; `_contiguous_endpoint` `ticket_adapter.py:688-719` không ghi thang_nguyen_van cho quý), nên chọn hỏi lại thay vì trả sai kỳ. Không phải kiem_khung bỏ (nó giữ khong_ro nguyên trạng), không phải doi_moc thiếu quý (đối chứng ở (1)).
- **`khoang` với tu/den là TÊN QUÝ (#2)** — hỏng ở KIEM_KHUNG. Adapter dựng khoang đúng; doi_moc đọc được đúng (đối chứng). Nhưng khung con `ngay_ten {nguyen_van: 'Q1 this year'}` không có trường `ngay/thang/nam_nguyen_van` riêng, và cửa cứu E863 (`_split_composed_endpoint`, `hieu_cau.py:1444`) chỉ tách khi năm là SỐ (`_DUOI_NAM_KY` tại `:1473`); 'this year' là năm tương đối → không tách → `_kiem_thoi_gian` bác tại `:2092-2094` → cả khoang bị bác (`hieu_cau.py:1898-1903`: khung con None thì khung cha None) → `_kiem_khung` bỏ hẳn thoi_gian. Hệ quả prod: plan không from/to, time_result=null — tệ hơn hỏi lại có cụm: mất cả cụm kỳ.
- **`ngay_ten`** — với ngay_ten LIỀN kề (không có trong 9 phiếu) đường đi là nhánh gộp `_period_list_frame` `:884-940`, nhưng đầu mút quý vẫn vấp cùng rào `_contiguous_endpoint` `:913-921` → hỏi lại. Tức ngay_ten cũng hỏng ở adapter cho quý, cùng gốc với ky_lich.

## (3) Kỳ KHÔNG liền kề (T9 vs T6; Q1 vs Q3)

Luật mong đợi (nguyên văn):

- `docs/kho-du-lieu-MES.md:133` (H34): «Hai kỳ **không liền nhau** ("Q1 và Q3") không gom được: lấy **riêng từng kỳ** (Q1 riêng, Q3 riêng), không lấy khoảng Q1..Q3.»
- `:152` (H61=a): «hai kỳ không liền nối bằng "với", "so với" xử lý như "và" — lấy riêng từng kỳ.»
- `:148` (H66=a): «"tháng 9 so với tháng 8" (hai kỳ liền, có "so với") → **hai số riêng** để so, không gộp như luật "và"».

Tức kỳ vọng KHÔNG phải hỏi lại: hai kỳ → HAI SỐ RIÊNG để so. (Hỏi lại chỉ là phương án dự phòng an toàn khi chưa có đường hai-kỳ — xem (4).)

Hiện trạng:

- **Q1 vs Q3 (#7, #8, #9):** adapter hỏi lại (an toàn, không trả sai) — #7/#8 tại `ticket_adapter.py:858-859`, #9 tại `:897-898`. Chưa đạt luật (thiếu hai số riêng) nhưng không sai số.
- **T9 vs T6 (#4, #5, #6): SAI SỐ.** Điểm gộp: phiếu LLM đã tự ghi kiểu `khoang` với tu=kỳ sớm, den=kỳ muộn; adapter chép nguyên (nhánh khoang của `_legacy_thoi_gian`, sau `:983`); kiem_khung giữ nguyên; **doi_moc `kieu_thoi_gian.py:2788-2818`** lấy `frm = đầu kỳ tu`, `to = cuối kỳ den` → một khoảng `06-01..09-30` nuốt cả tháng 7, 8; group_by month/line chỉ chia nhỏ khoảng đã gộp, không tách được hai kỳ. `y_dinh=so_sanh` có mặt trong khung (#4, #5, #6) nhưng không tầng nào đọc nó để tách kỳ: `ticket_args.py:171-175` `_route_y_dinh` là no-op («no tool argument is built from it»).
- **Vì sao E917A không áp cho tháng/quý:** E917A nằm trong `_period_list_frame` (`ticket_adapter.py:825-841`, gọi `time_expressions.is_compare_gap` `time_expressions.py:2341`), nhưng hàm này **trả None ngay tại `ticket_adapter.py:823-824` khi kieu không thuộc (ngay_ten, ky_lich)** — phiếu so sánh tháng của LLM lại mang kieu=`khoang`, nên không bao giờ tới được helper, dù `is_compare_gap` nhận đúng 'so với/versus/대비' (đo ở (1)). Với quý: #7 mang y_dinh=so_sanh + ky_lich nên E917A CÓ chạy nhưng cụm nối là 'và' (không phải từ so sánh) → False, rồi rơi xuống `:858` hỏi lại theo E856. E917A theo thiết kế chỉ phủ (a) cụm SO SÁNH ghi trong phiếu ngay_ten/ky_lich và (b) danh sách NGÀY rời — không phủ phiếu khoang, cũng không phủ 'và' không liền kề cho tháng/quý.


## (4) Đề xuất nơi sửa (KHÔNG viết patch; ưu tiên không đổi prompt)

Nhóm A — quý liền kề ky_lich/ngay_ten (#1, #3; và ngay_ten liền kề):

- A1 (adapter, ưu tiên): nới `_period_list_frame` cho trường hợp LIỀN KỀ đơn vị quý: thay vì dựng đầu mút từ token trần (đọc thành cả năm), dựng khung con `ngay_ten` với nguyên_văn là CỤM CON LIÊN TỤC của cụm phiếu (theo đúng vị trí token trong cụm, như cách tháng đang làm ở `_contiguous_endpoint`) rồi giữ nguyên cổng kiểm «khung dựng lại phải tính ra đúng khoảng đã kiểm» `:922-933`. File: `ticket_adapter.py:858-859, 900-940`. Rủi ro hồi quy: `test_e856_disjoint_periods.py` (pin hỏi lại cho kỳ rời — phải giữ nguyên), `test_e903_named_periods.py`, `test_1b_named_period.py`. Tháng liền kề ky_lich cũng đang hỏi lại ở cùng dòng `:858` — nới chung cho tháng+quý hay chỉ quý là quyết định GS.
- A2 (phiếu/prompt, dự phòng): dạy LLM ghi quý liền kề thành `khoang` tu/den như #2 — NHƯNG chỉ có tác dụng khi Nhóm B xong, và đổi prompt cần duyệt vân tay; không ưu tiên.

Nhóm B — khoang tu/den là tên quý (#2):

- B1 (kiem_khung, ưu tiên): mở rộng `_split_composed_endpoint` (`hieu_cau.py:1444`) cho năm TƯƠNG ĐỐI: khi giá trị đầu mút đọc được bằng `time_expressions` thành đúng MỘT kỳ quý có năm suy ra được (key `quarter_year` gồm cả dạng 'this year'), cho phép khung con ngay_ten mang nguyên_văn nguyên cụm con đó mà không đòi `nam_nguyen_van` số — hoặc ghi năm đã suy ra vào nam_nguyen_van. Giữ nguyên các cổng (a)/(b)/(c) cho trường hợp năm số. File: `hieu_cau.py:1444-1560, 1996-2019, 2092-2094`. Rủi ro: `test_e863_c1_composed_endpoint.py` (pin tách năm số + rào quý tách chỉ giữ Q1-tu/Q4-den — rào đó là cho quý TÁCH RỜI khỏi năm, khác quý nguyên cụm ở đây; phải phân biệt rõ khi sửa), `test_e917a_compare_disjoint_day.py`, các bộ khung 32r_v4 / b65.
- B2 (adapter, thay thế): adapter tự chuẩn hoá đầu mút quý của khoang thành khung con có nam_nguyen_van = năm suy từ cụm (đọc bằng engine chung). Kém hơn B1 vì nhân đôi logic tách năm ở hai tầng.

Nhóm C — kỳ không liền kề / so sánh dạng khoang (#4–#6) và hai số riêng cho #7–#9:

- C1 (adapter, ngăn sai số ngay, ưu tiên làm trước): cho `_legacy_thoi_gian` áp cổng E917A cho cả kieu=`khoang`: nếu nguyên_văn của phiếu khoang qua `is_compare_gap` (helper sẵn có, `time_expressions.py:2341`) VÀ hai đầu mút là hai kỳ đơn vị tháng/quý KHÔNG liền nhau (kiểm bằng `_range_cua_khung` trên hai đầu mút) → `_ask_back_frame`. File: `ticket_adapter.py:945-990`. Biến sai số thành hỏi lại (đúng tinh thần E917A, chưa phải hai số riêng). Rủi ro: khoang tháng/quý LIỀN kề thật ('từ tháng 6 đến tháng 9' không có từ so sánh) không được đụng — cổng chỉ chạy khi có từ so sánh; bộ liên quan `test_e917a_compare_disjoint_day.py`, `test_e863_c1_composed_endpoint.py`.
- C2 (đường hai-kỳ thật, việc lớn — nối tiếp khoanh E917/E919): khung hai kỳ + chạy 2 lượt plan, trả 2 số + chênh (tái dùng `phep_tinh._chenh_ky` `app/ai/phep_tinh.py:476` trên bảng đã có cột kỳ). Đụng adapter/tool_selector/decision_engine/app; phần khung hai kỳ cần duyệt prompt. Đây là nơi duy nhất đạt trọn H34:133 + H61 + H66 cho cả #4–#9. Đề xuất tách phiếu riêng, không gộp vào vòng sửa A/B.

CAN-S2: (i) Nhóm A nới cho cả tháng hay chỉ quý; (ii) B1: chấp nhận năm suy ra cho khung con ngay_ten-quý hay giữ rào E863; (iii) C1 hỏi lại tạm thời có được chấp nhận trước khi C2 có đường hai-kỳ.

