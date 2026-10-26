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
