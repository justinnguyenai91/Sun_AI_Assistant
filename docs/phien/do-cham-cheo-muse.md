# Đo chấm chéo Muse (chủ SP 25/10)

Luật: làn code xong thì làn kia chấm (REVIEW.md, mỗi lỗi một test đỏ). Tester Claude chỉ vào sau khi chấm chéo báo "không còn lỗi".

| bài | làn code | làn chấm | giờ giao (VN) | số lỗi Muse bắt | số lỗi tester Claude bắt | token tester | phút S2 |
|---|---|---|---|---|---|---|---|
| MUSE-B102c1M2 (gói chấm MUSE-R-B102c1M2; nhánh muse/MUSE-B102c1M2 @ a295c096) | M2 | M1 | 25/10 23:28 | 4 (đỏ thật 4/4; 15 ca đỏ) | chờ | chờ | chờ |
| MUSE-B112 (gói chấm MUSE-R-B112; nhánh muse/MUSE-B112 @ 0ffd70c4; bộ chấp nhận DAT 0/820, --nhanh 77 đạt 0 sai) | M2 | M1 | 26/10 00:13 (M2 nộp 00:11) | 1 (đỏ thật 1/1; 16 ca đỏ, 18 xanh; trả vòng 2) | chờ | chờ | chờ |
| MUSE-B110 (nhánh sun/B110-cn @ 4ac054eb; bộ chấp nhận DAT 1481 / SAI 423 trên gốc) | M1 | M2 | 26/10 00:35 | chờ | chờ | chờ | chờ |

## MUSE-B102c1v7 (vòng 3 của hướng khớp danh mục; nhánh nhận muse/MUSE-B102c1v7-nhan @ cd86b455, gốc e7c941cb) — điều phối nhận 26/10

- Patch chỉ sửa ten_goi_map.py + thêm test_b102c1v7_coder.py, không sửa/xoá test cũ; quét bí mật SẠCH.
- test_rv_b102c1v6_that: gốc DAT 2 LOI 12 -> sau DAT 14 LOI 0. test_b102c1v7_coder DAT 16 LOI 0.
- ATDD test_b102c1_v5_chap_nhan, 4 seed (11, 4242, 90210, 31337): mỗi seed DAT 269 SAI 0. test_ten_goi_map_tester: gốc 3 lỗi -> sau 0 lỗi.
- 147 bộ liên quan (ten_goi/hieu_cau/scope/time): chạy lẻ so gốc, không lỗi mới (các HONG b65_5_schema_tester2, b65_7c_tester, b65_8_l2_tester2/3 giống hệt ở gốc; chênh lệch khi chạy song song chỉ do timeout tải, chạy lại tuần tự thì bằng nhau).
- "motor line in August", "모터 라인 생산량": không báo khong_thay (đạt). "line zqxkj tháng 8", "라인 XYZ9Q 생산량", "line Foobar yesterday": báo (đạt).
- Lỗi mới vs gốc (THẬT, tái hiện bằng câu người dùng): tên lạ ngắn (<=4 ký tự) đứng ngay trước mốc thời gian cuối câu KHÔNG còn báo: "line foo yesterday", "line abc today", "line abcd last week", "line xyz2 yesterday", "라인 포바 어제" (gốc báo cả 5). "line foo tháng 8" vẫn báo (không nhất quán theo kiểu mốc).
- Thiết kế: bám đề ở phần chính (bỏ _GIOI_TU/regex, hỏi ontology/lookup/chỉ số/thời gian/danh mục, không danh sách viết tay mới). Lệch ở "token trước mốc <=4 ký tự": hằng số ngưỡng tự đặt, là vá cho bộ giới từ (độ dài thay cho "là giới từ"), gây lỗi trên; đề nghị gốc đúng: coi token trước mốc là bộ ngữ thời gian chỉ khi token đó nằm trong từ vựng đã biết (in/from/on đã có trong _DAU_DEM), không dùng độ dài.

## MUSE-R-BAI59v4 (chấm chéo M2 -> MUSE-BAI59v4; nhánh nhận muse/MUSE-R-BAI59v4-nhan @ bac25fff, gốc 6e44ad2f) — điều phối nhận 26/10

- Patch chỉ thêm test_rv4_bai59.py; quét bí mật SẠCH. .venv trên 6e44ad2f: RV4-BAI59 DAT 56 LOI 46 (102 ca), đúng số M2.
- 7 lỗi REVIEW (THẬT = câu hỏi tự nhiên tái hiện với ontology thật; còn lại GIẢ ĐỊNH): #1 THẬT `포장재 수급`, `소모품 수급`, `철강 수급`, `소재 수급` -> None (12 ca); #2 THẬT `원재료 수급`, `완제품 수급`, `원재료의 수급` -> None, dính liền vẫn giữ (10 ca); #3 THẬT `지난주 수급`, `올해 수급`, `오늘 수급`, `분기 수급` -> None, trong khi `지난달 수급` giữ (12 ca); #4 GIẢ ĐỊNH dấu nháy/ngoặc/phẩy chen giữa; #5 GIẢ ĐỊNH Hanja/Kana/NFD lọt gate; #6 GIẢ ĐỊNH `LA01수급` (có sẵn trước v4); #7 GIẢ ĐỊNH chuỗi 220k ký tự 3,58s.
- Gốc chung #1-#3: gate là allowlist 6 từ + so ký tự, không phải lớp nghĩa. Đánh giá: NỬA.

## MUSE-R-B112v4 (chấm chéo M2 -> MUSE-B112v4; nhánh nhận muse/MUSE-R-B112v4-nhan @ 48fb6ae6, gốc 5101bafd) — điều phối nhận 26/10

- Patch chỉ thêm test_rv4_b112.py; quét bí mật SẠCH. .venv trên 5101bafd: RV4-B112 DAT 10 LOI 8, đúng số M2.
- LOI1 slash (3 ca) `buy/sell orders`, `input/output stock`, `read/write data` -> vi (cần en): THẬT, tái hiện bằng effective_locale(text,'vi','vi'); câu dài hơn ("show input/output stock of line A") vẫn en nên chỉ hỏng với cụm ngắn thuần Anh.
- LOI2 đuôi dài (3 ca) `xem shop.museum`, `mo app.config`, `xem report.technology` -> en (cần vi; `xem shop.xlsx` đúng vi): GIẢ ĐỊNH (tên tệp/miền lạ trong câu Việt không dấu; chưa thấy trong dữ liệu thật; `.config` là ca gần thật nhất).
- LOI3 ReDoS (2 ca) `a`+`!`*400000+`://example.com` / `@example.com` 5,8-5,9s > 2s: GIẢ ĐỊNH (chuỗi bệnh lý).
- Gốc chung: cả 3 nằm ở một chỗ, bộ phân loại token trung tính theo hình dạng (_loai_token_trung_tinh / locale_detect.py), luật hình dạng + ngưỡng tay (đuôi <=4, khối `/` >=2 đoạn, cắt đuôi từng ký tự); mỗi vòng vá một hình dạng, vòng sau lòi hình dạng khác. Đây là cùng một thiết kế (heuristic hình dạng), không phải rải rác; THẬT chỉ có LOI1.
