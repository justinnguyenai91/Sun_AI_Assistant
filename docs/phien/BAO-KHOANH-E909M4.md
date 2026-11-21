# BAO-KHOANH-E909M4 — Kho lay gio mo ngay SX o dau, va i_scan_date co theo Factory Start Hour khong

Lane M4, vong 1, KHOANH chi doc. Goc 98c9e602b8ae (commit a60273a). Khong sua Backend/, khong goi MES/LLM/DB, khong doc chat that, khong doc `.env.docker`, khong in gia tri khoa. Chi doc code + tai lieu trong snapshot + grep.

Tai lieu doc: `docs/kho-du-lieu-MES.md`, `docs/phien/BAO-KHOANH-E901M4.md`, `docs/phien/BAO-KHOANH-E904M4.md`, `docs/phien/DE-E902-M2-NGAY-SX-CAU-HINH.txt`. Khong co `BAO-KHOANH-E900*.md` trong snapshot (chi co E901M4, E904M4).

## 0. Ket luan ngan

- Kho (job dem `build_core`, `job_dem.py:150` goi khong tham so gio) neo cung **06:00** o moi cho truc ngay SX. Khong cho nao doc Factory Configuration.
- Duong song doc Factory Configuration (`/factory-configuration/search`, ma `ST00000001`, `paramValue` dang `06:00:00`) qua `dem_serial_service.factory_day_start` (`:476`), roi ve yaml `gio_mac_dinh` = `06:00`, roi ve hang `GIO_SANG_MAC_DINH` = `06:00`. Hien ca ba tang deu 06:00; ca hai nha may do 02/11 deu `06:00:00`.
- `fact_production_scan.date` = `i_scan_date` cua MES (`core_20:83`), khong lay ngay cua `i_scan_time`. Ve ranh gio cua `i_scan_date`: **chua co bang chung trong repo** phan biet 06:00 / 00:00 / Factory Start Hour. Chi co bang chung ranh khong phai 00:00 (ca dem lech 106k dong TMS) va khang dinh cua kho (ca dem qua nua dem van tinh ngay truoc).
- Neu nha may doi 07:00: lech **1 gio** moi ngay — cua so 06:00-07:00 VN bi gan sai ngay (lech 1 ngay) giua cac nhanh cua kho va giua kho voi duong song; xem muc 4.

## 1. Moi cho neo gio mo ngay SX trong Backend/app/dw/

Lop: (a) truc ngay SX; (b) khung ca chuan / sua lich cua mot lich cu the; (c) chi la chu thich (ghi lai luat, khong anh huong chay). Duong dan rut gon: `Backend/app/dw/` + `build_core.py` / `sql/<file>`.

### 1a. Truc ngay SX — code

| File:dong | Nguyen van (rut gon) | Vai tro |
|---|---|---|
| `sql/core_50_calendar.sql:262` | `... WHEN c0.vs < time '06:00' THEN interval '1 day' ... AS fixed_start_at` | Doan bat dau truoc 06:00 thi +1 ngay |
| `sql/core_50_calendar.sql:244-245` | `c3.date + CASE WHEN c3.shift IN ('D001005','D001002') THEN time '18:00' ELSE time '06:00' END AS moc` | Moc khung chuan: ca ngay 06:00, ca dem 18:00 |
| `sql/core_55_line_minutes.sql:52` | `(s.scan_time + interval '1 hour')::date AS date` | Ngay SX suy tu gio quet (UTC+1h = VN-6h) |
| `sql/core_55_line_minutes.sql:56` | `(s.scan_time + interval '7 hours')::time < time '06:00'` | Quet truoc 06:00 VN la quet dem |
| `sql/core_55_line_minutes.sql:60` | `fixed_start_at < date + time '06:00' + interval '1 day' AND fixed_end_at > date + time '18:00'` | Lich co phu khung dem [18:00, 06:00+1d) |
| `build_core.py:3329` | `mod(extract(epoch FROM w4.vst) + 64800, 86400) AS p` | `p` = giay ke tu 06:00 (64800 = 18h) |
| `build_core.py:3335,3337` | `w5.d + time '06:00' + make_interval(secs => w5.p...)` | `fixed_start_at` / `fixed_end_at` doan khong sua |
| `build_core.py:3392` | `fixed_end_at > date + time '06:00' + interval '1 day' AS vuot` | --check: doan vuot 06:00 hom sau |
| `build_core.py:3402` | `errs.append("%s %d ca da sua con doan vuot 06:00 hom sau" ...)` | --check: bao loi ca da sua vuot moc |
| `build_core.py:3427` | `log.warning(" ... ca co doan vuot 06:00 hom sau, ...")` | --check: canh bao ca chua sua vuot moc |
| `build_core.py:3467` | `(sc.vn - interval '6 hours')::date AS d` | --check: ngay SX = gio VN - 6 gio |
| `build_core.py:3471` | `NOT (sc.vn::time >= time '06:00' AND sc.vn::time < time '18:00')` | --check: quet dem = ngoai [06:00,18:00) |
| `build_core.py:3473` | `tsrange(j.d + time '18:00', j.d + time '06:00' + interval '1 day')` | --check: mien phu dem [18:00, 06:00+1d) |
| `build_core.py:3596` | `(scan_time + interval '7 hours')::time BETWEEN time '06:00' AND time '17:59:59.999999'` | --check: anh xa nguoc cua khung dem |
| `build_core.py:3603` | `log.warning(" ... quet dem 18:00-06:00 khong co lich dem ...")` | --check: canh bao quet dem khong lich |

### 1b. Khung ca chuan / sua lich cua mot lich cu the — code

| File:dong | Nguyen van (rut gon) | Vai tro |
|---|---|---|
| `sql/core_50_calendar.sql:231` | `(time '22:30', time '06:00')` trong tap `(14:45,22:30),(18:00,14:45),(22:30,06:00)` | Nhan dang 3 doan sai form 11 TMS 2024 |
| `build_core.py:3319` | `= '14:45-22:30|18:00-14:45|22:30-06:00'` | Anh xa --check cua mau 3 doan sai TMS 2024 |
| `build_core.py:3326` | `w3.d + CASE WHEN w3.sh IN ('D001002','D001005') THEN interval '18 hours' ELSE interval '6 hours' END AS goc` | Goc slot chuan: ca dem 18:00, ca ngay 06:00 |
| `build_core.py:3334,3336` | `w5.goc + make_interval(mins => w5.a)` / `... w5.b` | Doan da sua neo vao `goc` (slot chuan) |

### 1c. Chi la chu thich

| File:dong | Nguyen van (rut gon) | Ghi luat gi |
|---|---|---|
| `sql/core_50_calendar.sql:37-38` | `Ngay san xuat = 06:00 hom nay -> 06:00 hom sau, GIO VN...` | Dinh nghia truc (a) bang loi |
| `sql/core_50_calendar.sql:58-64` | `tms_d001005_2024` (form 11 TMS 2024) va `djvn_khung_0000` (khung chuan 12 gio 06:00-18:00 / 18:00-06:00) | Ghi luat sua lich (b) bang loi |
| `sql/core_55_line_minutes.sql:23` | `truc ngay san xuat 06:00 -> 06:00 hom sau, gio VN` | Dinh nghia truc cho overlap |
| `sql/core_55_line_minutes.sql:26` | `doan vuot 06:00 hom sau thi --check bao rieng` | Ghi luat vuot moc |
| `sql/core_55_line_minutes.sql:28-30` | `luot quet 18:00-06:00 gio VN ... ngay san xuat = gio VN - 6 gio` | Ghi luat quet dem |
| `build_core.py:251` | `3 doan sai cua form 11 (TMS 2024) dung lai 18:00-06:00` | Ghi luat (b) bang loi |
| `build_core.py:3174-3175` | `ca da sua con doan vuot 06:00 hom sau hoac con chong gio` | Ghi muc dich --check truc |
| `build_core.py:3365,3367` | `ca da sua ... con doan ... vuot 06:00 / chong gio` | Ghi muc dich dem --check |
| `build_core.py:3390` | `Truc ngay san xuat: doan dung duoc phai ket thuc truoc 06:00 hom sau` | Ghi luat --check truc |
| `build_core.py:3463` | `Quet dem: gio VN ngoai [06:00, 18:00), ngay san xuat = gio VN - 6 gio` | Ghi luat --check quet dem |
| `dw/truy_vet_serial.py:139` | `day_start, the (hour, source) pair of dem_serial_service.factory_day_start` | Docstring duong truy vet song, khong phai build kho |

Ket luan muc 1: moi cho neo gio mo ngay trong kho deu cung 06:00 (chu, so 64800, hoac `-6 hours`). Khong co cho nao doc gio tu cau hinh hay tham so. Hai cho (b) chi sua lich cu the (TMS 2024, khung 00:00-00:00) — khong phai truc chung.

## 2. Ngay cua fact_production_scan: i_scan_date co theo Factory Start Hour khong?

### 2a. Code lay ngay the nao

- `sql/core_20_production.sql:83`: `s.i_scan_date::date AS date` — ngay cua fact la ngay MES ghi, khong phai ngay cua `i_scan_time` (`:87` giu `s.i_scan_time AS scan_time`).
- `sql/core_20_production.sql:60-61` (comment): `date = i_scan_date (ngay san xuat MES ghi), KHONG lay ngay cua i_scan_time: ca dem qua nua dem van tinh cho ngay truoc.`
- `build_core.py:328`: `"fact_production_scan": "s.i_scan_date::date"` (anh xa cot date); `:420`: moc go-live cung loc theo `i_scan_date::date`; `:1668`: `i_scan_date`/`i_plan_date` la chuoi, `::date` doc theo DateStyle cua server.
- `build_core.py:3465`: --check quet dem van giu `i_scan_date AS sdd` nhung tinh ngay SX doc lap tu gio quet (`:3467` `(sc.vn - interval '6 hours')::date`) — khong so `sdd` voi ngay suy ra.
- `sql/core_98_kg_n1.sql:7`: `first_date = last_date = ngay quet (cot date cua fact = i_scan_date, ca dem sau 0h tinh ngay truoc)`.
- `sql/core_98_facts_daily.sql:6-7`: `Ngay = ngay cua CHINH dong nguon (scan i_scan_date, ...) KHONG quy doi sang ngay khac: ca dem qua nua dem van thuoc ngay san xuat MES ghi.`; `:132`: `out_qty = san luong quet theo NGAY QUET (fact_production_scan.date = i_scan_date)`.
- Quyet dinh GS E167 (`docs/phien/GS-QUYET-0411.md:2070`): `i_scan_date là ngày sản xuất; truy vết dùng i_scan_time +7h.` — quyet dinh, khong phai phep do.

### 2b. Bang chung do da co — va cai con thieu

- Co bang chung ranh KHONG phai 00:00: `docs/kho-du-lieu-MES.md:920`: `ngày = i_scan_date (ngày sản xuất, không phải giờ quét — ca đêm lệch 106k dòng TMS)`. 106k dong quet ca dem TMS co `i_scan_date` khac ngay lich cua gio quet — neu ranh la 00:00 thi khong co dong nao lech.
- Khong co bang chung phan biet 06:00 voi Factory Start Hour: khang dinh `ca dem qua nua dem van tinh cho ngay truoc` (`core_20:60-61`) dung voi moi ranh trong (00:00, 06:00] — 07:00 cung cho ket qua giong het o cua so 00:00-06:00. Muon phan biet phai dem rieng cua so 06:00-07:00.
- Phep do gan nhat (GS E759, `kho-du-lieu-MES.md:180-183`, do tren ban sao kho 18/11, gio VN = cot UTC +7) chi do `lossDate` va `defectDate`, KHONG do `i_scan_date`:
  - `lossDate` = ngay lam viec: ban ghi bat dau 00:00-05:59 thi 781/799 = 97,7% mang ngay truoc (TMS).
  - `defectDate` = ngay lich cua luc ghi nhan: 8049/8320 = 96,7% mang ngay lich (TMS).
  - Hai cot ngay cua MES khong thong nhat ranh — khong the suy `i_scan_date` tu `lossDate`.
- Test kho: chi co 1 cho ghi `06:00` la fixture ca (`tests/test_tester_b08_v2.py:68`, `start_time='06:00'`); khong co test nao do ranh gio cua `i_scan_date`. Bao cao E901/E904: 0 lan nhac `i_scan_date`. Khong co `BAO-KHOANH-E900*.md` trong snapshot.
- **Ket luan muc 2: chua co bang chung trong repo ve viec MES dat `i_scan_date` theo ranh 06:00, ranh 00:00, hay theo Factory Start Hour.**

### 2c. Cach do de xuat (S2 chay tren BAN SAO kho ngoai tuyen, khong chay o day)

SQL mau — dem theo gio VN cua `i_scan_time` (UTC +7), so `i_scan_date` voi ngay lich va ngay truoc:

```sql
SELECT (s.i_scan_time + interval '7 hours')::time AS gio_vn,
       count(*) AS n,
       count(*) FILTER (WHERE s.i_scan_date::date = (s.i_scan_time + interval '7 hours')::date) AS cung_ngay_lich,
       count(*) FILTER (WHERE s.i_scan_date::date = (s.i_scan_time + interval '7 hours')::date - 1) AS ngay_truoc
FROM public.t_production_scan s
WHERE s.final_yn = 'Y' AND s.i_state <> 'DELETED' AND s.i_cancel_time IS NULL AND s.i_reflect = 'Y'
GROUP BY 1 ORDER BY 1;
```

Doc: gio H la ranh cua MES neu cac dong truoc H gan nhu 100% `ngay_truoc` va sau H gan nhu 100% `cung_ngay_lich`. So H voi `ST00000001` (hien 06:00:00 ca hai nha may) va voi 06:00/00:00. Chay rieng tung nha may, chi lay dong tu moc go-live tro di de tranh lich cu; luu y `i_scan_date` la varchar `YYYY-MM-DD` va `::date` doc theo DateStyle (`build_core.py:1668`).

## 3. Kho co doc Factory Configuration khong? Khong.

- Grep `ST00000001|factory-configuration|factory_day_start` trong `Backend/app/dw/`: chi co 2 cho, deu khong phai doc gia tri cau hinh:
  - `dw/truy_vet_serial.py:139` — docstring cua duong truy vet song (nhan `day_start` tu caller), khong phai build kho.
  - `dw/danh_muc_man_hinh.py:102` — chuoi `'factory-configuration'` trong danh muc ten man hinh MES, khong phai doc gia tri.
- Nguoi doc cau hinh duy nhat la duong song, qua `dem_serial_service.factory_day_start` (`Backend/app/adapters/dem_serial_service.py:476-518`): `(hour 'HH:MM', source)`; `source='factory_config'` khi doc duoc tu Factory Configuration cua nha may (doc 1 lan/nha may, cache tren service), khong thi `'mac_dinh'`.
  - Nguon doc: `FACTORY_CONFIG_PATH = '/factory-configuration/search'` (`:440`); ma `FACTORY_START_CODE = 'ST00000001'` (`:441`, 'Factory Start Hour of Day'); `parse_factory_start_hour` (`:450-460`): dong co `code` = ST00000001, lay `paramValue` dang `'06:00:00'` -> `'HH:MM'`; thieu dong hoac doc loi -> `None` -> roi ve mac dinh.
  - `OeeService.factory_start_hour` (`adapters/oee_service.py:612-643`) tu doc cung endpoint/dong, cache theo nha may; loi hoac thieu dong -> `None` -> caller roi ve mac dinh.
  - Chuoi roi ve mac dinh (`:464-473`, `:515`): yaml `thoi_gian_ghep.gio_mac_dinh()` (`Backend/app/config/thoi_gian_ghep.yaml`: `gio_mac_dinh: '06:00'`) -> hang `GIO_SANG_MAC_DINH = '06:00'` (`dem_serial_service.py:218`).
  - Gia tri da do (`kho-du-lieu-MES.md:142`, do 02/11): TMS `06:00:00`, DJVN `06:00:00`, remark '1 Day start from D 06:00 ~ D+1 05:59' — khong dat cung 06:00 trong code. Chu y: phieu E909 noi DJVN chua do duoc (mac dinh) theo E905; tai lieu nay ghi DJVN da do 06:00:00 — xem CAN-S2 (1).
- Cho no co the thay hang 06:00 cua kho: truc ngay SX (`core_50:37-38, :262`), khung dem (`core_55:52, :56, :60`) va cac anh xa --check trong `build_core.py` (`:3329, :3335, :3337, :3467, :3471, :3473, :3392, :3596`). Nhung build kho chi doc bang `mes_raw` (khong goi API MES song) va `job_dem.py:150` goi `build_core` khong tham so gio — muon thay phai nap cau hinh vao raw (bang moi) hoac truyen gio mo ngay lam tham so build; xem muc 5.
- Duong song da noi gio mo ngay vao dau: co che chung `ai/day_start.py` (E902, M2) doc o `lich_ca` / `shift_frame` / `scan_count`; viec goi `set_day_start` trong `app.py` `_analyze_impl` la vong M3, chua xong (DE-E902:16) — hien prod van 06:00. `shift_frame.law_c_k1_start` (`planner/shift_frame.py:439-471`) chi ap dung khi `source` = `factory_config`. `scan_count_service.production_day_window` dung nhung 0 caller truyen gio (DE-E902:5). Duong `doi_moc` chua doc gio mo ngay (`kieu_thoi_gian._GIO_MAC_DINH = '06:00'`, E904:116-119).

## 4. Tac dong neu nha may doi 07:00 (lech 1 gio)

Gia thiet: `ST00000001` doi 06:00 -> 07:00. Hai truong hop cho `i_scan_date` (chua co bang chung — muc 2): (A) MES theo 07:00; (B) MES giu 06:00. Cua so lech la 06:00-07:00 VN moi ngay; cac dong trong cua so nay bi gan sai ngay (lech 1 ngay). So luong dong khong do duoc tu code (can du lieu that).

| Cau hoi | Kho (06:00 cung) vs duong song (07:00) | Lech |
|---|---|---|
| San luong ngay | (A) `facts_daily_output` gop theo `i_scan_date` (`core_98_facts_daily.sql:20-30`): neu MES theo 07:00, san luong cua so 06:00-07:00 doi sang ngay truoc o ca kho va song — hai ben van khop nhau. (B) Neu MES giu 06:00: kho giu ngay cu, song doi sang ngay truoc — lech 1 ngay o cua so 1 gio nay. | 1 gio/ngay; ngay gan lech 1 ngay |
| Ca dem | `core_55:52, :56` + `build_core.py:3467, :3471`: kho coi [06:00,18:00) la ngay, ngoai la dem, ngay SX = VN-6h. Voi truc 07:00, gio 06:00-07:00 thuoc ngay SX truoc nhung kho gan vao ngay hien tai va khong dem la quet dem; `night_scan_no_calendar` (`core_55:28-30, :60-61`) mang `date` theo truc 06:00 nen khong khop voi `date` = `i_scan_date` cua fact o cua so nay. | 1 gio/ngay/line |
| Phut line | `fact_line_work_minutes` thua huong truc 06:00 (`core_55:39-44` <- `fact_work_calendar`, `core_50:37-38, :262`): doan bat dau 06:00-07:00 bi dat vao ngay hien tai thay vi ngay truoc; ca dem 19:00-07:00 that se bi --check bao `vuot 06:00 hom sau` (`build_core.py:3390-3402`) du no hop le tren truc 07:00. Khung chuan du phong `djvn_khung_0000` 06:00-18:00/18:00-06:00 (`core_50:62-64`) cung lech 1 gio. | 1 gio/ngay/line; bao `vuot` sai |
| facts_daily / OEE ngay | `facts_daily_line_oee` gop `UNION ALL` theo `(line_id, date)` (`core_98_facts_daily.sql:153-197`): nhanh `work_minutes` lay `date` cua lich (truc 06:00), nhanh `out_qty` lay `date` = `i_scan_date`. Truong hop (A): tu so (san luong) doi ngay nhung mau so (phut lich) khong doi — OEE cua ca hai ngay lien ke deu sai o dung cua so 06:00-07:00. Truong hop (B): trong kho hai nhanh van khop, nhung kho (06:00) lech voi song (07:00) o cung cua so. | 1 gio/ngay/line; tu va mau lech nhau 1 ngay |
| Loi theo ngay (them) | `fact_defect.date` = `defect_date` = ngay lich (E759: 96,7%), trong khi `out_qty` theo ngay SX. Cua so lech hien tai 00:00-06:00 (6 gio); neu ranh SX doi 07:00 thi cua so lech loi/san luong rong thanh 00:00-07:00 (7 gio). (`core_98_facts_daily.sql:144`; `kho-du-lieu-MES.md:180-183`) | Rong them 1 gio |

## 5. Bang de xuat vong sua (chi mo ta)

| # | Cho sua | File so huu | Uoc luong | Rui ro | Can chu SP quyet? |
|---|---|---|---|---|---|
| 1 | Truc ngay SX: thay hang '06:00' bang gio mo ngay doc duoc (tham so build / gia tri nap tu cau hinh) | `Backend/app/dw/sql/core_50_calendar.sql` (:37-38, :262, :244-245) | Nho (them 1 tham so + vai dong) | Cao — truc cham moi doan lich; sai gio thi sai toan bo ngay | Co — chon nguon gio (nap cau hinh vao raw hay tham so build) va ap dung theo tung nha may hay chung |
| 2 | Khung dem + ngay SX suy tu gio quet: cung tham so gio | `Backend/app/dw/sql/core_55_line_minutes.sql` (:52, :56, :60) | Nho | Trung binh — co `night_scan_no_calendar` sai | Khong — theo quyet dinh dong 1 |
| 3 | Anh xa --check trong `build_core.py` phai dung CUNG gio voi SQL (`:3329, :3335, :3337, :3392, :3467, :3471, :3473, :3596` + canh bao `:3402, :3427, :3603`) | `Backend/app/dw/build_core.py` | Trung binh (nhieu diem) | Trung binh — SQL va --check lech nhau thi --check bao sai | Khong — theo quyet dinh dong 1 |
| 4 | Khung chuan du phong `djvn_khung_0000` 06:00-18:00/18:00-06:00 doi theo gio mo ngay | `sql/core_50_calendar.sql:62-64` + `build_core.py:3322, :3326` (`CAL_STD_SLOTS`) | Nho | Trung binh — chi anh lich khung 00:00-00:00 | Co — xac nhan khung chuan moi khi doi gio |
| 5 | `tms_d001005_2024` (TMS 2024, 2024-07-30..12-17): GIU NGUYEN, khong doi theo gio moi (du lieu lich su) | — (khong sua) | 0 | Khong neu khong dung toi | Khong |
| 6 | `facts_daily`: khong sua, chi kiem lai sau dong 1-3 (no thua huong ngay cua fact) | `sql/core_98_facts_daily.sql` | 0 (kiem tra) | Thap | Khong |
| 7 | Do `i_scan_date` bang SQL muc 2c (S2 chay tren ban sao kho) truoc khi sua; neu MES giu 06:00 trong khi song doi 07:00 thi quyet xem kho giu `i_scan_date` hay tinh lai ngay tu `i_scan_time` theo gio cau hinh | SQL mau muc 2c (khong commit) | Nho | Cao — quyet dinh huong du lieu ngay cua kho | Co — quyet sau khi co so do |
| 8 | Dua gia tri cau hinh vao buoc build: nap Factory Configuration vao `mes_raw` (bang moi trong `CORE_TABLES`) hoac truyen gio mo ngay lam tham so `build_core` (`job_dem.py:150` hien goi khong tham so) | `Backend/app/dw/job_dem.py` + `load_raw` / `build_core.py` | Trung binh | Cao — them phu thuoc MES vao job dem; ban sao cu gay lech im lang | Co — chu SP/ops chon co che |
| — | Ngoai pham vi kho (chi ghi de khoi sot): duong `doi_moc` chua doc gio mo ngay (`kieu_thoi_gian._GIO_MAC_DINH`, E904); `scan_count` 0 caller truyen gio (DE-E902:5); noi `set_day_start` o `app.py` (M3) | Lan M1/M2/M3 | — | — | — |

## 6. CAN-S2

1. `kho-du-lieu-MES.md:142` ghi do 02/11 ca TMS va DJVN deu `06:00:00`, trong khi phieu E909 (theo E905) noi DJVN chua do duoc (mac dinh). Cai nao la hien tai — DJVN da do roi hay van mac dinh? (Anh huong muc 3: neu DJVN da do 06:00:00 thi hien tai khong co lech nao giua kho va song o ca hai nha may.)
2. Sau khi co so do muc 2c: neu MES giu `i_scan_date` theo 06:00 trong khi nha may doi Factory Start Hour sang 07:00, kho giu nguyen `i_scan_date` hay tinh lai ngay tu `i_scan_time` theo gio cau hinh? (Quyet dinh nay doi huong cua dong 7 muc 5.)
3. Co che dua gio mo ngay vao build kho: nap Factory Configuration vao `mes_raw` hay truyen tham so cho `build_core`? (Dong 8 muc 5; can ops xac nhan job dem co doc duoc API MES luc build khong.)
4. `BAO-KHOANH-E900*.md` khong co trong snapshot (chi co E901M4, E904M4) — co can doc E900 de doi chieu khong, hay bo qua?

## 7. Repro (lenh da chay, chi doc)

```sh
pwd; ls; git log --oneline -3
grep -rn '06:00\|factory_day_start\|Factory Start\|factory_start' Backend/app/dw/ | head -80
grep -rn 'factory_day_start' Backend/app/ --include='*.py' | head -40
grep -rn 'i_scan_date' Backend/app/dw/ | head -40
grep -rn 'ST00000001\|factory-configuration\|factory_day_start' Backend/app/dw/ | head -20
grep -rn 'i_scan_date' docs/ | head -20
```





