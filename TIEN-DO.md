# TIEN-DO MUSE-51-T1B
- de: 2 cho: (1) app.py:5499,5735 check _f51_note_lines_mm(locale) -> thay bang _f51_has_note() doc du lieu tho (factories>1/blocked/denied), khong dung cau. (2) node_filters.is_headquarters_name con _bo_dau(_chuan(...)) -> do truoc: 'toan cong ty'/'TOAN CONG TY'/'toàn cong ty' chi nhanh bo_dau cuu (ten_chuan=False, is_hq=True); 'company-wide'/'전사' ten_chuan da du. => GIU bo dau, dua vao mo_hinh_mien qua tham so ten_chuan(x, bo_dau=False).
- Rang buoc: test_mhm_p1_v4 dem dong 'ten_chuan(' khong co 'def ' trong mo_hinh_mien.py phai ==1 -> chi sua than ten_chuan, khong them loi goi moi trong file.
- Dang thu nghiem dot bien ktl.cau non-vi tren ma goc.
- Nen standalone goc: bai56 CRASH KeyError chanso_fr (do san), mhm_p1_tester CRASH build_core_cu.KG_TREE (do san); con lai DAT: bai56_rest 22, mhm_p1_v4 81, bai59 286, bai54_v5 122, 51_wiring 80, 51_g3_fix 58, 51_frame_scope 211, 51_frame_factory 45, luoc_do 23.
- Test moi do tren goc: mhm_p1_v4 1 SAI (thieu bo_dau), frame_factory 1 SAI (_bo_dau trong node_filters), wiring 6 SAI (chua co _f51_has_note; dem title 10 lan thay vi 8).
- Da sua: mo_hinh_mien.ten_chuan(x, bo_dau=False); node_filters.is_headquarters_name chi goi ten_chuan(..., bo_dau=True); app.py them _f51_has_note (5451) + 2 cho dung no (5506, 5741). Kiem tay: bang hanh vi HQ khop 11/11 ca do cu.
