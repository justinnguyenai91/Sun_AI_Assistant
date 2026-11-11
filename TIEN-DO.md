# TIEN-DO MUSE-51-T1B
- de: 2 cho: (1) app.py:5499,5735 check _f51_note_lines_mm(locale) -> thay bang _f51_has_note() doc du lieu tho (factories>1/blocked/denied), khong dung cau. (2) node_filters.is_headquarters_name con _bo_dau(_chuan(...)) -> do truoc: 'toan cong ty'/'TOAN CONG TY'/'toàn cong ty' chi nhanh bo_dau cuu (ten_chuan=False, is_hq=True); 'company-wide'/'전사' ten_chuan da du. => GIU bo dau, dua vao mo_hinh_mien qua tham so ten_chuan(x, bo_dau=False).
- Rang buoc: test_mhm_p1_v4 dem dong 'ten_chuan(' khong co 'def ' trong mo_hinh_mien.py phai ==1 -> chi sua than ten_chuan, khong them loi goi moi trong file.
- Dang thu nghiem dot bien ktl.cau non-vi tren ma goc.
- Nen standalone goc: bai56 CRASH KeyError chanso_fr (do san), mhm_p1_tester CRASH build_core_cu.KG_TREE (do san); con lai DAT: bai56_rest 22, mhm_p1_v4 81, bai59 286, bai54_v5 122, 51_wiring 80, 51_g3_fix 58, 51_frame_scope 211, 51_frame_factory 45, luoc_do 23.
- Test moi do tren goc: mhm_p1_v4 1 SAI (thieu bo_dau), frame_factory 1 SAI (_bo_dau trong node_filters), wiring 6 SAI (chua co _f51_has_note; dem title 10 lan thay vi 8).
- Da sua: mo_hinh_mien.ten_chuan(x, bo_dau=False); node_filters.is_headquarters_name chi goi ten_chuan(..., bo_dau=True); app.py them _f51_has_note (5451) + 2 cho dung no (5506, 5741). Kiem tay: bang hanh vi HQ khop 11/11 ca do cu.

# TIEN-DO KHOAN-E138-R1-CAU-GOC-V1 (M1, vong 1)
- De: E138-R1 — bo MOI gan lai user_input trong khoi rerun app.py (~3801-3840); bo chon luon nhan dung cau go. Giu ghi chu rerun_previous, tin hieu tu PHIEU (khung.tham_chieu_cau_truoc / kind) + cau truoc trong lich su, khong tu so khop cau tho. Khong dung _ghep_cho, rerun.yaml, prompt/tools.yaml/schema (van tay = 88cbf057cf16).
- Commit 1 xong: d5e44ac "Bring tree to 94822179" (18 files, +1035/-290; reverse-check OK; app.py 7084, tool_selector 3775).
- Tim hieu: tham_chieu_cau_truoc la boolean trong khung (select_schema:203, hieu_cau:383-385, ticket_adapter:500); tool_plan co "khung" ngay sau _selector_turn (app.py:4165, dung o 4195). Planner co _scope_follow_up (hieu_cau:1509) va ke thua pham_vi/hien_thi tu khung_truoc; thoi_gian chi tu k.get("thoi_gian") (hieu_cau:1867-1871).
- Rui ro chinh: test_b108_rerun.py ky vong bo chon nhan cau da sua (R2/R5/F1/S1-S6/C1-C3/K1/K5/V1-V5). Fake LLM chi doc cau text, khong giai tu lich su nhu LLM that.
- Nen: test_b108_rerun_unit DAT 0 loi / 36 ca tren d5e44ac. groq_keys.py VANG trong goi nen test_b108_rerun tich hop co the loi import do san.
- Thiet ke chot (Design 1): xoa khoi rerun truoc routing (app.py 3801-3840); ghi chu quyet SAU _selector_turn tu phieu (khung.tham_chieu_cau_truoc) HOAC is_rerun (du phong, chi ghi chu, kem CAN-S2 vi tuong duong phieu chua chung minh duoc cuc bo — can DO 47 ca tren cau noi). Xoa correct_question + helper rieng (khong con ai goi); giu is_rerun/target_question/record. Luu previous_question = _rerun_question hoac user_input.
- Nen: unit DAT 0/36; test_b108_rerun tich hop loi import groq_keys do san (rc=1) — S2 chay tren tang 1.
- Da lam: xoa khoi rerun (app.py 7084 -> 7082, GIAM); rerun.py 261 -> 141 (xoa correct_question + 6 helper); test_b108_rerun_unit cap nhat 28 ca (bo 9 check correct_*, them correct_question-removed) + sua ratchet cho phep ten truong phieu tham_chieu_cau_truoc (co tu truoc B108); run_all.py:1637-1639 mo ta 28 ca + dang ky test moi 13 ca.
- Test moi test_e138r1_cau_goc.py DAT 0 loi / 13 ca (bo chon gia, khong cau chat that): A1/A2/A5/A6/A7/A8, B1/B3, C1/C2, D1/D2.
- Unit DAT 0 loi / 28 ca sau sua ratchet.
- Dot bien: M1 khoi phuc user_input = _rerun_target truoc bo chon -> 5 loi / 13 ca (A1, A5, A6, A7, B1); M2 mo phong correct_question (noi cau truoc + ma nha may khi khong phai rerun) -> 4 loi / 13 ca (A1, A5, A6, B1; A7 xanh). Ca hai da go khoi app.py.
- Gioi han test gia: sau luot 1, ngu canh gia chi co previous_question (khong co data_topic/last_scope_frame — turn_record ghi qua context_manager that, khong qua Ctx gia); nen luot chay lai/bo sung tra mode clarify cuc bo. A3 (MES goi lai) va B2 (filters DJVN) da bo khoi test moi; duong du lieu day du do bang DO 47 ca tren cau noi.
- Con lai: sua khoa B12-VET app.py 7084 -> 7082 (4 file); chay e138r2, b106_tester3, B12-VET qua --chi; commit 2; CAN-S2.txt; AP_PATCH (HEAD~2) -> VAN_TAY -> DO LAP 1 (47 ca); XONG.txt + BAO-CAO-M1.md; submit.
- --chi 8 bo (tang1_muse.sh): DAT 7/8 — e138r2 89 ca, B12-VET v3/v4/v11/v13 (khoa app.py da sua 7084 -> 7082), unit 28 ca, test moi 13 ca. HONG 1: test_b106_tester3, loi import groq_keys (do san, xem duoi).
- test_ca_nhan (--chi, docker co san): HONG cung loi import groq_keys sau 61s. groq_keys.py khong co trong git ls-files cua goi -> test_b108_rerun, test_b106_tester3, test_ca_nhan deu loi import tren moi checkout cua goi nay; can S2 chay tren tang 1. Khong phai hoi quy R1 (loi truoc moi logic test).
- Con lai: CAN-S2.txt; commit 2; AP_PATCH (HEAD~2) -> VAN_TAY (= 88cbf057cf16) -> DO LAP 1 (47 ca); XONG.txt + BAO-CAO-M1.md; submit.
