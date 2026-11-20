# TIEN-DO KHOAN-B107-M3-DOI-CHIEU-V2 (M3)

Vong 2 cua B107 (GS E817). Goc fae8db54c71c (V1 dc3a3cb da trong goc), test_b107 nen 31/31.
Lam xong:
- planner.py: _doi_chieu_luot boc try/except Exception -> logger.warning, khong nem ra, khong doi data.
- test_b107: +7 kiem DUONG THAT qua Planner._execute_single (S1/S2/S3/thieu-may, data list va computed dict) + AN TOAN (khung doi_tuong scalar 5, khung list/str, rows la, thieu time_result). Tong 38/38 DAT.
- Dot bien A (dong goi -> pass): HONG 4/38 (dung 4 ca DUONG THAT). Dot bien B (bo try = ban goc): HONG 1/38 (ca AN TOAN scalar crash TypeError). Khoi phuc: 38/38.
- Kiem khoa: khung/args/time_result/filters/factoryCode|factory/range_clamped/time_defaulted/rows — tat ca CO THAT (file:dong trong XONG.txt). reconcile.py khong can sua.
- Muc 4: note dau=False -> warnings_phan 'ghi_chu' (app.py:7041-7046) -> lap() dat ghi_chu SAU cau chinh nhung TRUOC khoi 'cuoi' -> CAN-S2, khong sua app.py.
- Muc 5: _req_mm (app.py:6173) -> _execute_tra_kho_chon_lai (5914 planner.execute) -> _execute_single: CO di qua.
- Guard: test_data_notes DAT 0 loi; py_compile OK. 0$. Khong can groq stub (test khong import groq_keys).
