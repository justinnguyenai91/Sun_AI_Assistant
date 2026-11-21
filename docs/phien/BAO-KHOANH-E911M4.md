# BAO-KHOANH-E911M4 — KHOANH 17 bo tier-1 con HONG (dot14 -> dot17)

- Nhiem vu: KHOANH chi doc, 0$. Goc: dot17 = 512b96b073f7 (1 commit 42040a1 'goc 512b96b073f7'). Ngay: 2026-11-21. Lane: M4.
- Nguon dot14: docs/phien/T1-DOT14-HONG-E911.md (S2 trich 21/11: tier-1 tren cay dot14 cbe1e441 co 22 HONG/937; 5 da xu ly — 3x E881A, B65-4b D5, 1 bo ha tang postgres — con 17 bo duoi day).
- Ghi chu: groq_keys.py thieu trong snapshot (ca Backend/tests/ va Backend/app/); 1 ca ghim o G4 bo qua theo GS E60. app.py hien 7898 dong, tool_selector.py 5035 dong.

## Bang 17 bo

| # | Bo | File test | Loi dot14/goc | Lop | Goc file:dong | Cau hoi nguoi dung (lop A) | File so huu de xuat | Tieu chi |
|---|---|---|---|---|---|---|---|---|
| 1 | KOEN-SERIAL-GIO-V4 | tests/test_koen_serial_window.py | 3 / 3 | A | dem_serial giu phieu LLM; buoi dung mot minh la hom nay; span bia may/gio bi bo (GS E293/E296); file:dong cu the chua xac minh, can grep dem_serial | May tu bia (FAC01) van giu ngay da noi thay vi ngay cua may? | app/planner/tool_selector.py (nghi ngo) | May bia khong giu ngay da noi; 121/121 |
| 2 | B64-5c | tests/test_b64_5c.py | 2 / 2 | C | ReDoS: '3 September ' x20013 <1s -> 5.256s, 'September 3 ' x20013 <1s -> 5.267s (1123 ca); ham phan tich ngay chua xac minh | - | (ham phan tich ngay) | 2 ca ReDoS ve <1s |
| 3 | Tester B10s2b2e | tests/test_b10s2b2e_tester.py | 1 / 1 | A | tra_kho khong group_by (moi thay tren goc); mo ta B10s2b2e: san_luong = san pham, khong dem luot quet | tra_kho dem luot quet hay san luong? | (mo ta cong cu B10s2b2e) | tra_kho group_by dung; 94/94 |
| 4 | B93 tester | tests/test_b93_tester.py | 2 / crash | B | crash truoc khi so sanh: git archive 02cfdfa -> fatal: not a valid object name: 02cfdfa; giai_nen_goc (test_b93_tester.py:722) tar exit 2; 2 loi dot14 chua kiem chung duoc | - | tests/test_b93_tester.py (ghim) | Khoi phuc 02cfdfa hoac cap nhat ghim |
| 5 | B102 tester S1T | tests/test_b102_tester.py | 5 / 42 loi (76 ca) | A | 42 SAI ve ngu canh luot loi/danh dau/bang moi (a_truoc/b_nhom/h_vi_oee/h_en_dt/h_ko_def) + dot bien luot rong bi bat; khac han 5 ghim 16eff9e o dot14 | Ngu canh sau luot loi co dung nhu cu? | (module ngu canh luot loi, chua xac minh) | 76/76 (ngu canh luot loi dung nhu ky vong) |
| 6 | B12-VET-V3 | tests/test_b12_vet_v3.py | 2 / 2 | B | ghim so dong cu: tool_selector 5010->5035, app.py 7837->7898 | - | tests/test_b12_vet_v3.py (ghim) | Cap nhat ghim so dong; 16/16 |
| 7 | B12-VET-V4 | tests/test_b12_vet_v4.py | 2 / 2 | B | nhu #6 (cung 1 nguyen nhan) | - | tests/test_b12_vet_v4.py | Cap nhat ghim; 42/42 |
| 8 | B12-VET-V11 | tests/test_b12_vet_v11.py | 2 / 2 | B | nhu #6 | - | tests/test_b12_vet_v11.py | Cap nhat ghim; 16/16 |
| 9 | B12-VET-V13 | tests/test_b12_vet_v13.py | 2 / 2 | B | nhu #6 | - | tests/test_b12_vet_v13.py | Cap nhat ghim; 17/17 |
| 10 | Chay toan bo — qua gio/song song | tests/test_run_all.py | 3 / S2 chay | C | meta: E808, E811/E797, E828 'khong in dong ket qua _SCORE_RES nhan' | - | tests/run_all.py | Moi bo in dong ket qua |
| 11 | Chay toan bo — moi bo in dong ket qua | tests/test_tester_b05o.py | 1 / S2 chay | C | meta-check chi liet ke 2/3 dong SAI cua #10 (cung nguyen nhan #10) | - | tests/test_tester_b05o.py | Liet ke du 3 dong |
| 12 | B65-5 schema tester 5 (S1t5) | tests/test_b65_5_schema_tester5.py | 1 / S2 chay | B | moc dot bien 'tro tu: bo nhanh tro_tu_han' khong duy nhat (2 khop) | - | tests/test_b65_5_schema_tester5.py | Moc dot bien duy nhat; S2 chay (128s) |
| 13 | BAI 54 v5 | tests/test_bai54_v5.py | QUA GIO 301s / S2 chay | C | bo qua gio 301s (khong co dong SAI trong tai lieu dot14) | - | tests/test_bai54_v5.py | Chay xong <300s; S2 chay |
| 14 | MUSE-1B-G4 | tests/test_g4_metric_tool_align.py | 1 / 1 | A/B | config every known key has a tool -> 'loss_count' (thieu tool hoac khoa config cu) | (neu A: chi so loss_count khong co tool) | (config/tools.yaml, chua xac minh) | Moi khoa deu co tool; 57/57 |
| 15 | BAI 56 | tests/test_bai56.py | 2 / 12 loi (+ crash) | A | 12 SAI: D0 probe chay du ca (0); D8/D9 chan so (vi/en/ko/fr/ja) khong dung cau co dinh; D10 ca 3 ma MES; roi crash KeyError 'chanso_fr' o D8b; khac 2 loi I1/I2 o dot14 | So la co bi chan khoi cau tra loi o moi ngon ngu? | app/models/database.py (I1/I2 dot14) + (chan so, chua xac minh) | Chan so dung moi ngon ngu; vi/en y het 552ba3f3 |
| 16 | BAI 56 v5 | tests/test_bai56_v5.py | 6 / crash (0 ca) | A | crash khi import: from app.ai import groq_keys -> ImportError (groq_keys.py thieu trong snapshot); 6 loi dot14 chua kiem chung duoc; can stub tam (ngoai patch) de chay | Doi ten khoa lam doi ket qua tra ve? | app/ai/call_llm_online.py (import groq_keys) + (module supply, chua xac minh) | Chay duoc bo; doi khoa khong doi rows/nhan_dinh |
| 17 | MHM-P1 tester | tests/test_mhm_p1_tester.py | 1 / 1 | B | git show b10e6904:build_core.py -> fatal: invalid object name 'b10e6904' (commit ghim khong co trong cay nay); 1 loi dot14 chua kiem chung duoc | - | tests/test_mhm_p1_tester.py (ghim) | Khoi phuc b10e6904 hoac cap nhat ghim |

## Nhom nguyen nhan chung

- B12-VET x4 (#6–9): cung 1 nguyen nhan — ghim so dong cu (tool_selector 5010->5035, app.py 7837->7898).
- #10+#11: cung 1 nguyen nhan — meta run_all khong in/liet ke du dong ket qua.
- #4/#5/#17: cung mau 'ghim theo commit cu' (02cfdfa / 16eff9e / b10e6904).

## CAN-S2

- groq_keys.py thieu trong snapshot — stub tam ngoai patch (khong commit) duoc phep neu bo nao chi loi import; ghi chu trong XONG.
- S2 chay: #10, #11 (meta/run_all, docker), #12 (128s), #13 (301s qua gio). Lo nen 6 bo (#2, #4, #5, #15, #16, #17) da chay xong tren goc (KET THUC rc=0).
- Ghim commit thieu trong cay: 02cfdfa (#4), b10e6904 (#17) — can khoi phuc commit hoac cap nhat ghim. groq_keys.py thieu (#16) — can stub tam (ngoai patch) de chay.
- Quyet dinh can S2: (1) B12 ghim so dong — cap nhat ghim hay bo ghim? (2) ghim commit cu #4/#5/#17 — cap nhat ghim theo hanh vi moi hay khoi phuc hanh vi cu? (3) loss_count (#14) — them tool hay bo khoa config? (4) chuoi database.py (#15) co phai chuoi nguoi dung khong? (5) Uu tien sua lop A: #1, #3, #15, #16.
- Phuong phap: chi doc, khong sua code/test; 7 bo chay rieng + lo nen 6 bo tren goc; 4 bo (#10, #11, #12, #13) ghi 'S2 chay'.
