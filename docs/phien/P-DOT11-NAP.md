# Nạp gói P đợt 11 (GS E591(3))

Chỗ trống = CAT11 bỏ mục 8, 9.
- **spec:** dư sẵn 147 + cắt 1154 (1484 − 185 − 145) = **1301**.
- **legacy:** cắt 825 (mục 10–12) = **825**.
- Tổng 2126; GS tính 2309 − (8, 9) = 1979 chưa gồm 147 dư sẵn.

Ký tự lấy theo ước lượng UNG-VIEN-P-DOT11 (câu luật + mô tả ontology). Thứ tự nạp: E590 trước, sau đó các mục P còn lại theo số thứ tự.

| thứ tự | mục | ký tự | nơi luật thuộc về | đợt | còn spec / legacy |
|---|---|---|---|---|---|
| 1 | P01 nha_may_nguyen_van | 0 (đã có, prompt_spec:88) | — | 11 | 1301 / 825 |
| 2 | chiều đi sâu ở câu hỏi tiếp (4420/4421: giữ group_by cũ + thêm chiều con; gộp P10 ke_thua_line) | ~230 (P10 190 + vế đi sâu, S2 ước) | spec (trường phiếu) | 11 | 1071 / 825 |
| 3 | P02 loai_kiem_tra + công cụ bien_ban_kiem_tra | 150 | legacy (hợp đồng chọn tool) | 11 | 1071 / 675 |
| 4 | P07 phep_tinh cot/dong (muc_tieu đã có) | 220 | spec | 11 | 851 / 675 |
| 5 | P09 lenh_nguong chi_so/huong | 240 | spec | 11 | 611 / 675 |
| 6 | P08 phep_tinh.phu_dinh | 170 | spec | 11 | 441 / 675 |
| 7 | P03 tact (từ đồng nghĩa ontology; bien_ban đã ở P02) | 10 | ontology/legacy | 11 | 441 / 665 |
| 8 | P04 y_dinh do_moi | 180 | spec | 11 | 261 / 665 |
| 9 | P11 doi_tuong.ten_goi_nguyen_van | 210 | spec | 11 | 51 / 665 |
| 10 | P13 tách span line + trạm thành 2 doi_tuong | 160 | legacy (luật doi_tuong L:580) | 11 | 51 / 505 |
| — | P12 doi_tuong.go_thang | 170 | spec | **12** (spec hết chỗ) | |
| — | P15 thieu loai_so_lieu | 170 | spec | **12** | |
| — | P16 loai_cau tra_loi_lai / hoi_sau_mo | 150 | spec (sentence_kind) | **12** | |
| — | P17 thieu may | 150 | spec | **12** | |
| — | P05 is_rerun | 160 | — | **bỏ** (DE-KHOANH: is_rerun = G, 13 cụm config ngoại lệ B108) | |
| — | P06 pham_vi.ca | 0 (đã có) | — | — | |

## Kết quả

- **Đợt 11:** cả 7 mục ưu tiên của E590, cộng P04, P11, P13. Dùng spec 1250/1301, legacy 320/825.
- **Đợt 12:** P12, P15, P16, P17 (640 ký tự spec). Legacy còn 505, nhưng không mục nào trong số này thuộc về legacy nên không dồn sang.
- **Số đo lại:** đây là ước lượng. Khi viết gói thật phải đo lại bằng test_pr_prompt_build. Vượt trần thì bỏ từ mục 10 ngược lên, không nâng trần.
