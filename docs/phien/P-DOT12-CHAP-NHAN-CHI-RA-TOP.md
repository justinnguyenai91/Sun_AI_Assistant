# Đợt 12 — tiêu chí chấp nhận 23 ca CHI-RA-TOP trên đường SỐNG (GS E596)

Nguồn: CAN-S2 của KHOAN-E312-CHI-RA-TOP-E300-V1 (/srv/muse/cau_noi/CAN-S2.txt dòng 131+). Kỳ vọng giữ nguyên (E583, không xfail im lặng).

Đường sống = khung LLM → `kiem_khung` → `nhan_dien_tu_phieu` (app/ai/chi_ra_top.py:412).

Điều kiện xoá 2 hàm `nhan_dien` / `nhan_dien_chi_so` và AP E300 của CHI-RA-TOP-XOA: đợt 12 đã vào **và** cả 23 ca xanh trên đường sống.

| nhóm | ca (số thứ tự CAN-S2) | ý người dùng | trường phiếu mang ý | mục P đợt 12 | phần code (M4) |
|---|---|---|---|---|---|
| top-N / số nhiều | 1, 11, 20, 12 | "top 3…", "những máy nào…" → không trả top-1 | `sap_xep.so_luong_nguyen_van` (đã có trong schema) | P-TOPN: LLM điền số lượng / "những" vào `so_luong_nguyen_van` | `nhan_dien_tu_phieu`: `so_luong_nguyen_van` khác rỗng → None |
| phủ định | 2, 3, 10, 15, 16, 17, 22, 23 | "chưa / không / never … nhiều nhất" → không trả top-1 đảo nghĩa | `phep_tinh.phu_dinh` (SPEC đợt 11 thêm luật; adapter đang bỏ — CAN-S2 SPEC mục 4/5), hoặc chiều đảo theo R3.10 | P-PHU-DINH: luật R3.10 + `phu_dinh` | adapter giữ `phu_dinh`; `nhan_dien_tu_phieu`: `phu_dinh` → None |
| giới hạn (triệu chứng / nguyên nhân / line / ca) | 6, 7, 8, 9, 18, 19 | "lỗi trầy dây", "vì hỏng khuôn", "của line CA01", "ca đêm" | `pham_vi` / `doi_tuong` | P-PHAM-VI: lọc trong câu "nào nhiều nhất" vào `pham_vi` / `doi_tuong` | `nhan_dien_tu_phieu`: `pham_vi` hoặc `doi_tuong` khác rỗng → None |
| số lần dừng | 4, 5, 14 | "dừng nhiều lần nhất" → (equipment, desc, loss_count); H14 trả "Fusing B 16 lần" | `chi_so: [loss_count]` | P-LOSS-COUNT: mô tả chỉ số loss_count cho loss_time | `kiem_khung` giữ loss_count cho loss_time; `_METRIC_TU_KHUNG` += loss_count |
| hai chỉ số | 13, 21 | "lâu nhất và nhiều lần nhất" → không trả top-1 | `chi_so: [loss_minutes, loss_count]` | (cùng P-LOSS-COUNT) | khi giữ loss_count thì chi_so có 2 → None (luật sẵn có) |

Đo chấp nhận:
- (a) test khung thật qua `kiem_khung` cho cả 23 ca → kỳ vọng cũ, chạy trên cây có code đợt 12;
- (b) DO đợt 12 (BIEN_THE, câu khác khuôn, mỗi nhóm vi/en/ko) để chứng minh LLM điền đúng trường;
- (c) 23 ca trong 3 file test (b53b5_cot_computed, b53e1_chi_so_nhat, b53e1_tester) xanh trên đường sống.
