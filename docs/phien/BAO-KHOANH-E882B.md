# BAO-KHOANH-E882B — Khoang chi-nam o hai dau: rot o kiem_khung, nhung chi voi dang liet ke nam (M2, KHOANH, KHONG sua code)

Goc: `bc5a0caeceaa` (ban luu 1 commit `e27d6eb` trong ws). Chi doc code, chay probe tam o `/tmp` (`probe_e882b*.py`, ngoai repo, khong trong patch); KHONG patch file nao trong `Backend/`. Khong can stub `groq_keys.py` (probe chi import `app.planner`, chay duoc ngay). Tien: 0$. Ngay probe ghim 2026-11-21 (`DAY=2026-11-21`, `NOW=10:00 VN`), dung ngay de yeu cau. Duong that: `to_legacy_obj(ticket, question=cau) -> kiem_khung(legacy, cau, {}) -> doi_moc(thoi_gian, DAY, NOW, "san_xuat")`.

## Bang KET QUA (phieu tay mo phong LLM, khoang `tu_nguyen_van`/`den_nguyen_van`)

| # | cau (nguoi dung) | dau khoang | legacy `thoi_gian` | kiem_khung | doi_moc |
|---|---|---|---|---|---|
| 1 | VI `sản lượng từ năm 2024 đến năm 2025` | `năm 2024` / `năm 2025` | khoang, tu/den `ngay_ten` | GIU nguyen | **2024-01-01..2025-12-31** |
| 2 | VI `sản lượng từ năm 2025 đến năm 2026` | `năm 2025` / `năm 2026` | khoang, tu/den `ngay_ten` | GIU nguyen | **2025-01-01..2026-11-21** (to = hom nay, cat ky mo — xem duoi) |
| 3 | KO `2024년부터 2025년까지 생산량` | `2024년` / `2025년` | khoang, tu/den `ngay_ten` | GIU nguyen | **2024-01-01..2025-12-31** |
| 4 | KO `2025년부터 2026년까지 ...` | `2025년` / `2026년` | khoang, tu/den `ngay_ten` | GIU nguyen | **2025-01-01..2026-11-21** |
| 5 | VI `sản lượng từ 2024 đến 2025` | `2024` / `2025` (tran) | khoang, chi `tu/den_nguyen_van` tho | GIU nguyen (khong bo) | `HoiLai 'khoang_la'` — hoi lai |
| 6 | EN `output from 2024 to 2025` | `2024` / `2025` (tran) | khoang, chi verbatim tho | GIU nguyen | `HoiLai 'khoang_la'` — hoi lai |
| 7 | EN `loss time from 2025 to 2026` | `2025` / `2026` (tran) | khoang, chi verbatim tho | GIU nguyen | `HoiLai 'khoang_la'` — hoi lai |
| 8 | VI `loss time nam 2025 va 2026` (dang E880B muc 5) | `năm 2025` / `năm 2026` | khoang, tu/den `ngay_ten` | **BO: `thoi_gian` vang mat** | — (khong doi_moc duoc) — hoi lai, mat moc |
| 9 | VI `sản lượng năm 2025 và 2026`, ticket `nguyen_van='năm 2025 và 2026'` | `năm 2025` / `năm 2026` | khoang, tu/den `ngay_ten` | **BO: `thoi_gian` vang mat** | — hoi lai |
| 10 | CTRL thang 2 dau `từ tháng 9 năm 2025 đến tháng 10 năm 2025` | `tháng 9 năm 2025` / `tháng 10 năm 2025` | khoang, tu/den `ngay_ten` | GIU nguyen | **2025-09-01..2025-10-31** |
| 11 | CTRL ngay 2 dau `từ 3/11 đến 9/11` | `3/11` / `9/11` | khoang, tu/den `ngay_ten` | GIU nguyen | **2026-11-03..2026-11-09** |
| 12 | doi_moc truc tiep khoang nam dang E814 (tu/den `ngay_ten` `nam_nguyen_van` `2024`/`2025`) | — | — | — | **2024-01-01..2025-12-31** |

Ket luan bang: ghi nhan cua E880B muc (5) **DUOC XAC NHAN tren goc nay, nhung HEP HON cau chu**: khoang chi-nam chi rot khi cau liet ke nam dang `nam 2025 va 2026` (nam thu hai noi tran, ca 8–9). Khi cau viet day du `từ năm ... đến năm ...` o ca hai dau (ca 1–4) hoac tieng Han co `년` o ca hai dau, khoang qua het va doi_moc dung. Dang so tran ca hai dau (ca 5–7) rot theo mot co che KHAC (xem duoi) — kiem_khung khong bo khung o dang nay.

## Duong that — hai co che, khong phai mot

### Co che 1 (ca 8–9): LLM dien chu `năm` vao dau den, C1 doi chu do co trong cau

1. Engine doc duoc `năm 2026`: `hieu_thoi_gian('năm 2026', DAY)` -> 1 moc `{key: 'year', do_chi_tiet: 'nam', from: '2026-01-01', to: '2026-12-31', span: (0, 8)}` (probe truc tiep; `năm 2024`/`tháng 9 năm 2025` tuong tu).
2. `_parse_time_span` (ticket_adapter.py:182-223) phat dau den thanh `ngay_ten {nguyen_van: 'năm 2026', nam_nguyen_van: 'năm 2026'}` (:214-219, `field` theo `don_vi='nam'`). Legacy vi the co du tu/den — dung nhu E880B ghi.
3. `_kiem_thoi_gian` (hieu_cau.py:1438-1664) kiem MOI `*_nguyen_van` phai la chuoi con cua cau (:1571-1603, `_la_chuoi_con`); ngoai le chuoi-chi-so (:1564-1570) chi ap khi gia tri TOAN chu so. Cau `loss time nam 2025 va 2026` chua `2026` nhung KHONG chua cum `năm 2026` -> khung con den tra `None`, ca khung `None` (ly_do rong — nhanh :1601-1603 tra `None` khong ghi ly do). Doi chung truc tiep: khung con den `{nguyen_van: 'năm 2026', nam_nguyen_van: 'năm 2026'}` -> `None`; cung cau, `{nguyen_van: '2026', nam_nguyen_van: '2026'}` -> GIU (probe 4).
4. `_check_time_frame` them `'rejected'` (:1723-1726); `_khong_ro_giu_lai` tra `None` (probe 4 truc tiep) -> `thoi_gian` vang mat khoi khung (hieu_cau.py:2749-2775) -> luot mat moc, hoi lai. Khong co nhanh nao giu lai `khong_ro` o day.
5. Bien doi chung (probe 3): cung ticket den `năm 2026`, chi doi cau thanh `sản lượng từ năm 2025 đến năm 2026` (cau chua cum `năm 2026`) -> GIU, doi_moc dung. Vay yeu to quyet dinh la **hinh thuc cau (nam thu hai co chu `năm` hay khong)**, khong phai nam, khong phai cong cu (doi `dung_may`/`loss_minutes` van rot o ca B/C; `san_luong` van rot o ca D/E khi cau dang liet ke), khong phai co/khong truyen `question` cho `to_legacy_obj` (ca noquestion van rot).

Goc re: adapter CHUAN HOA dau den (`2026` -> `năm 2026`) trong khi luat C1 chi chap nhan NGUYEN VAN trong cau. Hai luat dung rieng le, cham nhau dung o nam thu hai cua dang liet ke.

### Co che 2 (ca 5–7): so nam tran khong duoc engine doc, doi_moc hoi lai `khoang_la`

1. `hieu_thoi_gian('2024', DAY)` -> `[]`: so nam dung mot minh khong doc thanh moc (so tran mo ho voi ma/so luong — hanh vi co tu truoc, khong phai moi). `_parse_time_span` doi dung 1 span phu toan van (:199-203) -> `None`.
2. `_legacy_thoi_gian` (ticket_adapter.py:944-957) mang dau khong doc duoc theo dang verbatim-only (GS E687): `out['tu_nguyen_van']='2024'`, khong co khung con `tu`/`den`.
3. **Kiem_khung GIU khoang verbatim-only nay** (trai voi cach dien dat gon cua E880B muc 5 neu ap cho dang tran): `_kiem_thoi_gian` chap nhan `tu/den_nguyen_van` la chuoi con cua cau; khong co truong bat buoc nao doi khung con `tu`/`den` (ontology.yaml:1805-1807, khoang chi khai `nguyen_van_cho_phep` + `khung_con`).
4. `doi_moc` nhanh khoang (kieu_thoi_gian.py:2430-2449): `_range_cua_khung(None)` -> `None` ca hai dau; hai du phong E681 (`_la_moc_bay_gio` / `_la_cuoi_thang_nay`, :2441-2447) khong khop so nam -> `HoiLai('khoang_la')` -> hoi lai. Day la hoi lai CO TIN HIEU (ly_do ro), khong phai mat moc lang.

### Doi chung voi E814 va khoang co thang

- E814 (test_e814_nhieu_nam_den_that.py:72-73) da ghim: doi_moc tren khoang nam co tu/den `ngay_ten` -> 2024-01-01..2025-12-31 — **doi_moc tu no dung** (ca 12 tai hien dung tren goc nay). Loi khong o doi_moc.
- E814 xu ly `nam 2024, 2025` dang MOT khung `ky_lich` (nhieu nam trong mot truong, `_parse_truong` doc ca hai nam, gap thi hoi lai `khong_ro`); khoang hai dau KHONG co duong tuong duong cho nam thu hai noi tran — khoang trong khoang nay.
- Khoang co thang hai dau (ca 10) va ngay hai dau (ca 11) qua het: chi dang nam moi lo ra, vi chi nam moi co dang liet ke `nam A va B` ma dau thu hai rut gon thanh so tran.

## Phan loai

**CODE** (mot goc chung cho ca 8–9; ca 5–7 la co che 2 doc lap, cung phan loai CODE). Khong phai G: khong co luat GS/yaml nao noi cau liet ke nam phai hoi lai; E814 da chuan hoa khoang nhieu nam, va dang viet day du cung khoang do giai dung — ky vong giai dung nhat quan voi luat hien co. Khong phai sai so lang: trong ca 10 bien the, cho nao rot cung hoi lai TO (mat moc o ca 8–9, `khoang_la` o ca 5–7), cho nao qua cung ra dung khoang — **khong ca nao ra khoang sai ma khong noi**. Uu tien: duoi sai-so-lang, tren loi hinh thuc. Luu y `to` o ca 2/4 la 2026-11-21 (hom nay) chu khong phai 2026-12-31: do la cat ky mo cho so lieu thuc (luat mo ky, cung nhu clamp o E880B luot 1), khong phai loi.

Phuong an nho nhat (de GS chia lan, vong nay khong sua):

- **A (chinh, sua co che 1)** — `ticket_adapter._parse_time_span` (:214-219): khi `don_vi == 'nam'`, phat dau moc nam bang so nam tran (`nguyen_van` + `nam_nguyen_van` = `'2026'`) thay cho cum viet day du `'năm 2026'`. Dung luat C1 san co (nhanh chuoi-chi-so hieu_cau.py:1564-1570) nen qua duoc ca hai dang cau; dot bien o probe 4 chung minh dang phat nay giai dung 2025-01-01..2026-11-21 tren dung cau liet ke. Khong regex/bang chu moi; chi doi gia tri phat ra tu `do_chi_tiet`/`key` engine da tra. Can hoi quy: khoang thang/ngay (khong doi), E814, test_ticket_adapter.
- **B (rieng co che 2)** — `kieu_thoi_gian.doi_moc` nhanh khoang (:2441-2447, mau du phong E681): dau verbatim-only ma `_truong_dau_khoang` la so nam 4 chu so thi giai thanh nam do (dung lai bo doc nam san co cua E814/`_parse_truong`, khong regex moi). Sua VI/EN dang tran ca hai dau ma khong dung toi C1 hay adapter.
- **C (khong chon)** — noi long `_kiem_thoi_gian` chap cum nam khi chu so xuat hien dang digit-token: dung toi luat C1 verbatim (M1), anh huong moi `*_nguyen_van`, can GS quyet rieng; A dat cung ket qua qua luat san co.

FILE SO HUU de GS chia lan: `kieu_thoi_gian.py` = M2 (E872, theo BAO-KHOANH-E875) — phuong an B. `ticket_adapter.py` — M2 da sua truoc day (e312 dot12) nhung `_build_frame` tung bi ghi ngoai pham vi M2 o vong ton-schema — phuong an A can GS giao ro. `hieu_cau.py` = M1 (E873) — phuong an C khong de xuat, khong can dung toi. Bao cao nay `docs/phien/BAO-KHOANH-E882B.md` = M2 (file moi). Khong chong danh sach de neu: `khung_tra_loi.py` = M3 E882; `database.py` = M4 E881A; tests b80/b102 = M1 E881B.

## Bang chung (probe, goc bc5a0caeceaa, 2026-11-21)

| kiem | ket qua |
|---|---|
| probe 1: 6 bien the khoang nam + 2 doi chung (thang/ngay) | ca 1–4, 10–11 GIU + doi_moc dung; ca 5–7 GIU + `khoang_la` |
| probe 2: dang E880B 2025/2026 (tu-den / nv-va / no-question) + KO 2526 | ca 2526 viet day du GIU; ca cau liet ke `nam 2025 va 2026` BO `thoi_gian` (ca 3 bien the) |
| probe 3: tach cong cu (dung_may/loss_minutes) vs hinh thuc cau | cong cu khong doi ket qua; chi hinh thuc cau quyet dinh (A GIU, B/C/D/E BO, `ly_do=['rejected']`) |
| probe 4: khung con den truc tiep + dot bien so tran | den `năm 2026` -> `None`; den `2026` -> GIU, khoang 2025-01-01..2026-11-21; `_khong_ro_giu_lai` -> `None` (khong giu `khong_ro`) |
| doi_moc truc tiep khoang nam dang E814 | 2024-01-01..2025-12-31 (doi_moc dung) |
| `git log --all` = 1 commit; `git status` Backend/docs sach truoc khi viet bao cao | khong chay lai duoc tren prod c0faee0c, khong bisect duoc |

Lenh repro: `cd Backend && python3 /tmp/probe_e882b.py`, `python3 /tmp/probe_e882b2.py`, `python3 /tmp/probe_e882b3.py`, `python3 /tmp/probe_e882b4.py` (probe tam ngoai repo; mo ta day du o muc tren de S2 dung lai). Khong chay tang1/run_all (S2 chay). Tien: 0$.

## CAN-S2

1. Prod c0faee0c khong co trong ws (git log --all = 1): S2 chay probe tren cay prod de xac nhan dang liet ke nam BO `thoi_gian` co san tren prod, va chay `git log -S` tren `_parse_time_span` / `_la_chuoi_con` tu c0faee0c de gan dot them luat — quyet dinh 'san-co tren prod' hay 'moi tu dot gop'.
2. GS chot phuong an A (adapter, dau nam phat so tran) hay B (doi_moc, du phong nam tran kieu E681) hay ca hai — A sua dang liet ke (E880B), B sua dang tran hai dau; hai phuong an doc lap, co the giao rieng.
3. Neu chon A: GS xac nhan viec doi verbatim phat ra tu `'năm YYYY'` thanh `'YYYY'` duoc chap nhan (anh huong C1 + cac test dang ghim dang phat cua `_parse_time_span`); S2 grep cac ghim do truoc khi giao phieu sua.
4. Xac nhan `to` = hom nay (2026-11-21) cho khoang 2025..2026 la dung luat cat ky mo cho so lieu thuc (khong phai loi can sua kem).
