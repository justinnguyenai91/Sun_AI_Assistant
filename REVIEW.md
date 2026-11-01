# MUSE-R-32R-b: CHAM CHEO MUSE-32R-b (tang 4, production_intraday)

Ban cham: patch M2 ap sach len nhanh cham (commit 361533f, tu goc 6e7613c = sun/job 3d9b4c0b), 3 file, 306 dong them, khong sua test cu.
Ket luan: 2 loi THAY, 0 loi GIA DINH. Khong phai "khong con loi".

## Loi 1 (THAY): end=het_ca crash, khong bao gio tra duoc so

Mo ta: `run()` goi ham async `_shift_end()` ma khong `await`, roi goi `.isoformat()` tren coroutine, nem `AttributeError`. Nhanh app.py khong bat `AttributeError`, nen duong /analyze se hong thay vi tra cau tra loi.
File:dong: `Backend/app/adapters/production_intraday.py:181-183` (goi), `:124` (`async def _shift_end`).
Test do (chay tren code cua bai, tu thu muc Backend):
`python3 tests/test_rv_32R_b.py`
Ket qua tren code cua bai: `SAI het_ca daytime: no crash, total 30, end 14:00 in text ('raise', 'AttributeError')`; toan bo file: 9 kiem, 4 sai.
Ky vong dung: hop dong muc 3 cho phep `end=het_ca`; nguoi dung noi "tu dau ca toi het ca" la cau that. Voi lich 05:00-14:00 (L1) va 07:00-15:00 (L2), quet 06:00=10 va 08:00=20, luc 10:30, ket qua phai la total 30 va cau chua 14:00.

## Loi 2 (THAY): 3 dong ngan tieng Han tra bang tieng Anh

Mo ta: voi locale=ko, 3 khoa tra ban tieng Anh thay vi tieng Han: dong "dang chay", dong "du lieu bi cat", cau hoi "chi tach theo line/model". Cau chinh pi_window thi co tieng Han (dung mau ds_khung_lich), nen loi nay chi hien o cac dong phu.
File:dong: `Backend/app/ai/khung_tra_loi.py:2169` (pi_window_running), `:2170` (pi_window_truncated), `:2171` (ds_pi_chi_line_model).
Test do (cung lenh tren): 3 dong `SAI ko running line is Korean`, `SAI ko truncated line is Korean`, `SAI ko line/model question is Korean`.
Ky vong dung: de bai yeu cau cau tra loi vi/en/ko; phan cua S2 trong de cham cung phan: nguoi dung ko nhan cau tieng Anh thay cau ko = loi THAY. Ghi chu: M2 khong the viet literal tieng Han moi trong .py do ratchet bai59 va ontology.yaml ngoai file duoc sua, nen cach sua thuoc ve khoi moc bo sung cua S2 khi gop hoac mo rong file duoc sua; nhung ban patch dung mot minh van hien tieng Anh cho nguoi ko.

## Bang kiem T1-T6

- T1 (chap nhan): truoc (goc, tu chay): 144 kiem, 120 sai; G6 25 sai. Sau (code bai): 144 kiem, 95 sai; G6 0 sai. Cac nhom khac y het: G1 17, G2 23, G3 2, G4 8, G5 15, G7 0, G8 30 (G7 xanh san ca truoc lan sau, khong phai do nhu mo ta tom tat trong de cham).
- T2 (hoi quy, truoc/sau giong het): b66_dem_serial DAT 0 loi; b66_noi DAT 0/32; b66_noi_b DAT 0/59; b99 DAT 0/117 (kem 2 dot bien noi bo do dung); khaosat_yaml DAT 0/457; oee_b08e DAT 0; bai59 DAT 286 SAI 0; bai56 rc=1 ca truoc lan sau, cung KeyError chanso_fr (do san, khong phai hoi quy cua bai).
- T3 (lop that, >=5 cau, ngoai G6): da thu va DAT: group_by model (M1 10, M2 20), group_by line+model (L1/M1 10, L2/M2 20), token quet 401 noi len MesAuthError, cua so ISO ngay hom truoc 08:00-12:00 = 7, dau_ca ngay hom truoc hoi lai khung_nhieu_ngay; G6 da bao lich loi, chua vao ca, nua mo, MANUAL >1, finalYn, MES 5xx, bi cat. Chi het_ca (loi 1) va dong ko ngan (loi 2) do.
- T4 (dot bien cua nguoi cham, tren ban sao mktemp, code sau): (a) sum_window dong bien cuoi (<= thay <): chap nhan 95 -> 109 sai, G6-8 va G6-21 do; (b) group_by model lay lineCode thay modelCode: test nguoi cham 4 -> 6 sai (2 doi chung model do); (c) bo from = ngay - 1 khi dau ca < 06:00: chap nhan 95 -> 98 sai, G6-4 do. Ca 3 deu bi bat.
- T5 (pham vi): chi 3 file duoc phep; khong sua assertion test cu; khong thu vien moi; module moi 100% ASCII (khong chu Viet trong code); khong them regex doc cau nguoi dung o duong moi (re trong app.py la code cu, khong thuoc diff).
- T6 (tieng Han): cau chinh ko co Hangul va khac ban en (G6-18 xanh); 3 dong ngan ko dung ban en (loi 2, nhan THAY theo phan S2).

## Y KIEN rieng (bat buoc)

Dung tang: co, tang 4 dung module rieng, dung lai giai_khung, nhanh san_luong chi khi co time_window, so chi in lai tu sum_window.
Tan goc: chua. Duong het_ca (gia tri hop dong) chua bao gio chay duoc do thieu await, va cau ko chua tron ven. Cac lop khac da dung.
Phan de lai: `production_intraday.py:181-183` (them await); `khung_tra_loi.py:2169-2171` (dang ko cho 3 khoa ngan, can khoi moc S2 hoac file duoc sua mo rong).
Chua chac (khong tinh loi): sau khi sua await, het_ca cua ca dem ket thuc sang hom sau co the roi vao khung_nhieu_ngay o giai_khung (ket thuc khac ngay dau ca); truong hop nay chua duoc thu bang test do vi loi crash che mat no, can M2/S2 xac nhan hanh vi mong muon cho ca qua dem.

## GIA DINH

Khong co.
