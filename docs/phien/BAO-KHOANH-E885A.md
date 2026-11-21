# BAO-KHOANH-E885A — Goi y ky_tuong_lai_hour 'tu %(hour)s hom qua': moi ket_thuc hop le deu hoi lai (M3, KHOANH, KHONG sua code)

Goc: `a43b7c211c87` (ban luu 1 commit `35e6081` trong ws). Chi doc code, chay probe tam o `/tmp` (da xoa); KHONG patch file nao trong `Backend/`. Stub groq: `tests/_groq_keys_fallback.install_if_missing()` chi cai trong bo nho luc probe, khong tao `app/ai/groq_keys.py` tren dia. Tien: 0$. Ngay probe ghim 2026-11-21 10:00 VN, dung ngay de yeu cau.

## Ket luan nhanh

Goi y o `Backend/app/ai/khung_tra_loi.py:990-993` (`ky_tuong_lai_hour`, phat o `Backend/app/app.py:3263`): VI 'xem *tu %(hour)s hom qua*'. Voi khung `trong_ngay, bat_dau=gio, ngay=truoc` ma cau nay tao ra, **ca 4 gia tri `ket_thuc` schema cho phep deu khong ra so** (bang muc 1): rong -> khung bi kiem bo; `bay_gio` -> HoiLai `khung_nhieu_ngay`; `het_ca` -> HoiLai `het_ca_la` (tru khi lich co doan bat dau DUNG gio do); `gio` -> chi dung khi cau co gio ket thuc that (cau khac). Va **chua co bang chung LLM that chon gia tri nao** (muc 2) vi prompt/ontology khong day dang cau nay. Hoi lai `khung_nhieu_ngay` la DUNG theo luat hien hanh (khung gio chi trong mot ngay san xuat); viec 'tu 15h hom qua' co nghia la den bay gio hay den het ngay hom qua la **G — luat khong noi** (muc 3).

## 1) Bang KET QUA — phieu tay qua to_legacy_obj -> kiem_khung -> doi_moc

Phieu: `loai_cau=du_lieu, cong_cu=san_luong, chi_so=[actual_production_qty]`, `thoi_gian={kieu: trong_ngay, nguyen_van, vi_tri: truoc, bat_dau: gio, gio_bat_dau_nguyen_van}`. Cac gia tri `ket_thuc` liet ke tu ontology `Backend/app/config/ontology.yaml:1749` (`trong_ngay.ket_thuc: [bay_gio, het_ca, gio]`) + o rong (truong cua schema, LLM co the de trong; `ticket_schema.py:134-135` lay enum tu ontology). Schema/prompt khong con gia tri nao khac cho `ket_thuc`.

| cau (tu dat) | ket_thuc | kiem_khung | doi_moc (21/11/2026 10:00 VN) | nhanh (file:dong) |
|---|---|---|---|---|
| VI 'san luong tu 15h hom qua' / EN 'output from 3pm yesterday' / KO 'eoje ohue 3si-buteo saengsanryang' | (rong) | BO thoi_gian: plan tra ve khong con `thoi_gian` (ca 3 ngon ngu) | goi thang tren khung legacy: HoiLai `khung_nhieu_ngay` | thieu truong -> `_check_time_frame` tra None (`hieu_cau.py:1622-1624`); nhanh kt rong o `kieu_thoi_gian.py:1935-1938` |
| nhu tren | `bay_gio` | giu nguyen khung | HoiLai `khung_nhieu_ngay` (ca 3) | `kieu_thoi_gian.py:1935-1938`: bd=gio, kt bay_gio/rong, `ngay != hom_nay` -> hoi lai |
| nhu tren | `het_ca` | giu nguyen khung | HoiLai `het_ca_la` khi khong lich, va ca khi lich 20/11 co doan 06:00-14:00 + 14:00-22:00 (khong doan nao bat dau 15:00) | `kieu_thoi_gian.py:1948-1957` + `_het_ca_gio` (`:1825`): chi giai khi co doan bat dau DUNG gio_tu trong entry ngay do |
| VI nhu tren | `het_ca` + lich 20/11 co doan bat dau 15:00 (15:00-23:00) | giu nguyen khung | **RA SO: 2026-11-20, gio 15:00-23:00** — ngoai le duy nhat, phu thuoc lich trung khop | `kieu_thoi_gian.py:1948-1957` (het[1] in (ngay, ngay+1), GS E747) |
| VI 'tu 15h hom qua' | `gio`, khong gio_ket_thuc_nguyen_van | BO thoi_gian (nhu hang rong) | — | `hieu_cau.py:1653-1655`: kt=gio bat buoc co verbatim |
| VI 'tu 15h den 22h hom qua' / EN 'from 3pm to 10pm yesterday' / KO tuong duong (cau DOI CHUNG co moc den) | `gio` + `gio_ket_thuc_nguyen_van` that trong cau | giu nguyen khung | **RA SO: 2026-11-20, 15:00-22:00** (ca 3) | `kieu_thoi_gian.py:1939-1947` nhanh kt=gio |

Luu y: hang `gio` voi verbatim '22h' khong co trong cau 'tu 15h hom qua' bi kiem doi thanh `khong_ro` -> HoiLai `kieu_la`: dung luat verbatim phai la chu cua nguoi hoi, khong phai loi.

## 2) LLM that chon ket_thuc gi? — CHUA CO BANG CHUNG

Da tim, khong goi LLM:

- `Backend/tests/du_lieu/frames_real_llm_20261101.json` (120 khung LLM that 01/11) + ban Groq/Muse cung 120 cau (`frames_groq_c87799f7_20261102.json`, `frames_muse_c87799f7_20261102.json`) + `cau_kieu_thoi_gian.yaml`: cau gio-hom-qua CHI co dang KHEP — 'output from 8am to 10am yesterday' (EN/KO) voi `ket_thuc=gio` ca hai dau. Khong cau nao dang 'tu <gio> hom qua' khong moc den.
- `Backend/tests/fixtures/hoi_quy_chat_that.yaml` (bo chat that): 0 cau chua 'hom qua'/'yesterday' dang nay. `kho_cau_thoi_gian_16eff9e.json`: cac cau 'from ... yesterday' deu co gio den ('from 10pm yesterday until 6am this morning', 'from 7 to 9 yesterday'...).
- Test viet san (test_32r*, test_kieu_thoi_gian.py:110-112): khung gio hom qua deu `ket_thuc=gio` hai dau ('tu 6 gio den 9 gio hom qua' -> 06:00-09:00 ngay truoc, DAT).
- Nguyen nhan co cau truc: ontology examples cua `trong_ngay` (`ontology.yaml:1753-1776`) day `bay_gio` CHI voi `ngay=nay` ('tu 8 gio sang toi gio'), `het_ca` CHI voi `bat_dau=current_shift` + ngay truoc; khong vi du nao `bat_dau=gio + ngay=truoc + khong gio den`. Mo ta truong chi la 'End of an intraday period.' (`ontology.yaml:1449`). Dang mo-duy-nhat con lai, `tu_moc_den_nay`, khung con chi [ky_lich, ngay_ten] (`ontology.yaml:1795-1796`) — khong mang duoc moc gio.

Ket luan muc 2: LLM khong co dang duoc day cho cau goi y; no tu chon trong {rong, bay_gio, het_ca, gio} va theo bang muc 1 ca 4 deu hoi lai (tru ngoai le lich trung). BAO-KHOANH-E880B muc 2 ghi 'khung giu' la cho nhanh `bay_gio`/`het_ca` o tang kiem — dung, nhung doi_moc van hoi lai.

## 3) Hanh vi dung theo luat — G (can chu SP)

- Luat co that: khung gio trong ngay chi tinh trong MOT ngay san xuat — cau hoi lai chinh thuc `hoi_ky_khung_nhieu_ngay` (`khung_tra_loi.py:1107-1109`): 'Khung gio trong ngay chi tinh trong mot ngay san xuat — ban muon xem ngay nao?'. Ngay lam viec = 06:00 -> 06:00 hom sau theo Factory Configuration (`docs/kho-du-lieu-MES.md:143`, H59). Voi luat nay, doc 'tu 15:00 hom qua DEN BAY GIO' (15:00 20/11 -> 10:00 21/11) la khung nhieu ngay -> hoi lai la DUNG luat, khong phai loi nhanh doi_moc.
- Luat KHONG noi: 'tu <gio> hom qua' khong moc den thi moc den la gi. Ba cach doc deu co ly va cho so khac nhau: (a) den bay gio (nhieu ngay — bi luat tren chan); (b) den het ngay lam viec hom qua (06:00 21/11, tuc khung 15:00->06:00 qua dem); (c) den het ca chua 15:00 hom qua theo lich. `kho-du-lieu-MES.md` va ontology khong co cau nao chot mot trong ba. => **G**: chu SP chot nghia truoc; chua chot thi khong sua nhanh doi_moc theo (a).
- Rieng `het_ca_la` khi khong co doan bat dau dung 15:00: dung co che GS E744/E747 (het ca chi giai tu chuoi doan bat dau dung gio_tu); khong phai loi.

## 4) Phuong an

| PA | noi dung | phan loai | file:dong / FILE SO HUU |
|---|---|---|---|
| A | Doi chu goi y `ky_tuong_lai_hour` thanh cau KHEP he thong da chung minh hieu: mau co moc den gio that, vd VI '*tu %(hour)s den %(end)s hom qua*' — nhung gio den phai co nguon: cau tra loi tuong lai chi co `hour` tu `future_start` (`app.py:3259-3263`), khong co gio den; chon gio den co dinh la tu dat -> can GS chot quy uoc gio den, hoac doi mau sang dang ca ('tu dau ca hom qua toi cuoi ca' — dang ontology da day, `ontology.yaml:1754`) thi mat y 'cung gio hom qua' | CODE (sau khi GS chot quy uoc) | CHI `khung_tra_loi.py:990-993` = M3 (E882 vua xong). Probe doi chung: dang khep 15:00-22:00 ra so ca 3 ngon ngu |
| B | Sua nhanh doi_moc: bd=gio + ngay truoc + kt rong/bay_gio -> giai den moc den da chot o muc 3 (b) hoac (c) thay vi `khung_nhieu_ngay` | CODE + G (cho nghia o muc 3) | `kieu_thoi_gian.py:1935-1938` (nhanh bd=gio trong `_doi_trong_ngay`); FILE SO HUU chua ghi trong de (de chi neu time_expressions.py=M2 E884, database.py=M4, khung_tra_loi=M3) -> CAN-S2 xac nhan chu file truoc khi giao sua |
| — | san-co dung luat | Khong co: khong dang khung, khong vi du prompt, khong nhanh doi_moc nao chua san nghia 'tu gio hom qua' mo | — |

De xuat thu tu: GS/chu SP chot nghia (muc 3) -> neu chot (b)/(c) thi phieu B; trong luc cho, phieu A dang ca la sua re nhat va khong doi nghia so lieu (chi doi cau goi y).


## Bang chung (probe, goc a43b7c211c87, 2026-11-21 10:00 VN)

| kiem | ket qua |
|---|---|
| kt rong, VI/EN/KO | kiem bo thoi_gian ca 3; doi_moc thang: HoiLai khung_nhieu_ngay |
| kt bay_gio, VI/EN/KO | kiem giu; HoiLai khung_nhieu_ngay ca 3 |
| kt het_ca, khong lich / lich khong doan 15:00 | kiem giu; HoiLai het_ca_la |
| kt het_ca, lich co doan 15:00-23:00 ngay 20/11 | RA SO 2026-11-20 15:00-23:00 |
| kt gio + verbatim den that (15h-22h), VI/EN/KO | RA SO 2026-11-20 15:00-22:00 ca 3 |
| khung LLM that dang 'tu gio hom qua' | khong co trong 120 khung that x2 ban ghi, yaml, fixture chat that (muc 2) |

Lenh repro: `cd Backend && python3 /tmp/probe_e885a.py` + `python3 /tmp/probe2.py` (probe tam ngoai repo, da xoa sau khi ghi bao cao; noi dung probe mo ta day du o muc 1 de S2 dung lai). Khong chay tang1/run_all (S2 chay). Tien: 0$.

## CAN-S2

1. Chu SP/GS chot nghia 'tu <gio> hom qua' khong moc den: (a) den bay gio [hien bi luat mot-ngay chan], (b) den het ngay lam viec hom qua 06:00, hay (c) den het ca chua gio do — luat hien khong noi (muc 3, G). Chot xong moi co phieu sua B (`kieu_thoi_gian.py:1935-1938`); xac nhan chu file kieu_thoi_gian.py (de khong ghi).
2. Trong luc cho chot nghia: xet phieu A som — doi goi y `ky_tuong_lai_hour` (`khung_tra_loi.py:990-993`, M3) sang dang he thong hieu chac; neu giu dang gio thi GS phai chot ca quy uoc gio den (cau tuong lai chi co gio bat dau).
3. Ghi nhan: ngoai le het_ca — neu lich hom qua co doan bat dau dung gio goi y, cau 'tu 15h hom qua' voi kt=het_ca RA SO im lang 15:00-den het chuoi ca; nghia nay khac (a)/(b) — khi chot nghia o muc 3 can noi ro co giu ngoai le nay khong.

