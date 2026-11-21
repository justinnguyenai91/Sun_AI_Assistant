# BAO-KHOANH-E880B — Noi tiep sau ghi chu cat_pham_vi: he thong tu goi y cach hoi minh khong hieu (M3, KHOANH, KHONG sua code)

Goc: `a2c7c512014f` (ban luu 1 commit `6d31189` trong ws). Chi doc code, chay probe tam o `/tmp` (da xoa); KHONG patch file nao trong `Backend/`. Stub groq: `tests/_groq_keys_fallback.install_if_missing()` chi cai trong bo nho luc probe, khong tao `app/ai/groq_keys.py` tren dia (da kiem `ls` + `git status`: khong file Backend nao doi). Tien: 0$. Ngay probe ghim 2026-11-21 10:00 VN (`gio_vn.bay_gio`), dung ngay de yeu cau.

## 1) Tai hien tren goc

### Luot 1 — 'loss time nam 2025 va 2026' co ghi chu cat (tai hien duoc)

- Phieu tay dang khoang co nam o hai dau (`tu_nguyen_van='thang 1/2025'`, `den_nguyen_van='thang 12/2026'`) qua `to_legacy_obj -> kiem_khung`: khung giu nguyen, `doi_moc` = **2025-01-01..2026-12-31**.
- `DecisionEngine.decide` (entity `loss_time`, `RANGE_LIMIT_MONTHS_JSON={"loss_time": 3}` nhu test_e854): cat ky mo truoc (E854) roi clamp — filters **2026-09-01..2026-11-21**, `range_clamped={requested_from: 2025-01-01, applied_from: 2026-09-01, months: 3, applied_to: 2026-11-21}` (decision_engine.py:194-197, 246-279).
- Ghi chu in o `app.py:7009-7011` tu `range_clamped`, mau `cat_pham_vi` o `khung_tra_loi.py:932-938`. Nguyen van probe in ra: VI '...mình lấy dữ liệu từ 2026-09-01 đến 2026-11-21 thay vì 2025-01-01. Cần xa hơn, bạn hỏi theo từng giai đoạn nhé.' / EN '...Ask per-period for older history.' / KO '...더 이전 기록은 기간별로 질문해 주세요.'

### Luot 2 — noi tiep dung theo goi y (ca 3 ngon ngu deu HOI LAI MOC)

Phieu tay mo phong LLM (theo de: khung thoi_gian rong / `nguyen_van='xa hon'`), qua `to_legacy_obj -> kiem_khung -> doi_moc`:

| phieu luot 2 | legacy `khung.thoi_gian` | kiem_khung | doi_moc |
|---|---|---|---|
| `{}` (rong) | vang mat (`_legacy_thoi_gian` ticket_adapter.py:900-902: khong `kieu` -> `{}`) | khong co `thoi_gian` | — |
| `{nguyen_van: 'xa hon'}` (khong kieu) | vang mat (nhu tren) | khong co `thoi_gian` | — |
| `{kieu: khong_ro, nguyen_van: 'xa hon'}` — 'xa hon, theo tung giai doan' | `{kieu: khong_ro, nguyen_van: 'xa hon'}` nguyen ven | giu nguyen `{kieu: khong_ro, nguyen_van: 'xa hon'}` | `HoiLai 'kieu_la'` |
| nhu tren — 'lay xa hon, chia tung giai doan' | nhu tren | nhu tren | `HoiLai 'kieu_la'` |
| EN `{kieu: khong_ro, nguyen_van: 'further back'}` — 'further back, per period' | nhu tren | nhu tren | `HoiLai 'kieu_la'` |
| KO `{kieu: khong_ro, nguyen_van: '더 이전'}` | nhu tren | nhu tren | `HoiLai 'kieu_la'` |
| khong_ro + `tham_chieu='cau_truoc'` | nhu tren | nhu tren | `HoiLai 'kieu_la'` |
| khong_ro + `khung_truoc` scope-only (dang that o duong song) | nhu tren | nhu tren | `HoiLai 'kieu_la'` |
| khong_ro + `khung_truoc` GIA DINH co ca `thoi_gian` luot 1 | nhu tren | nhu tren | `HoiLai 'kieu_la'` |
| `{kieu: khong_co}` (nhanh prompt bao LLM dung khi cau khong neu ky) | `{kieu: khong_co}` | giu nguyen `khong_co` | (khong doi_moc o tang nay — xem duoi) |

### Nhanh nao quyet hoi lai moc

1. `tool_selector.py:2766-2769` (trong `to_semantic_plan`, che do thoi gian 'bat'): khung `kieu == 'khong_ro'` -> `time_result = {hoi_lai: 'khong_ro', nguyen_van: phrase}` — nhanh nay chay TRUOC va THAY `doi_moc`, nen `HoiLai 'kieu_la'` o probe chi la bang chung cung chieu o tang doi_moc, khong phai noi quyet.
2. He qua: `_tr_period` = None (:2916-2919, moi `hoi_lai` khac `tuong_lai` deu bi loai) -> `args` bi pop `from/to` (:2931-2933), ky de trong -> cong ky o app hoi lai.
3. Cau hoi lai nguoi dung thay: `app.py:2547-2558` (`_hoi_ky`) map ly_do `khong_ro` qua bang `thoi_gian_hoi_lai` (ontology.yaml:1687 `khong_ro: hoi_ky_khong_ro`) -> mau `hoi_ky_khong_ro` kem phrase cua nguoi dung ('xa hon') — dung cau 'chua hieu moc xa hon' trong de.

### Ngu canh luot truoc co duoc dua vao khong — KHONG (ca ky da cat lan ky yeu cau)

- `khung_truoc` o duong song chi la scope frame: `tool_selector.py:3504` truyen `_scope_frame_with_history_display(ctx)` = `ctx.last_scope_frame` + `hien_thi`; `last_scope_frame` do `context_manager.next_scope_frame` (context_manager.py:196-228) ghi tu `slim_frame_for_inheritance` (:157-179) — chi giu `pham_vi` + `hien_thi`, **khong bao gio chua `thoi_gian`**, khong chua `requested_from`/`applied_from` cua `range_clamped`.
- Trong `kiem_khung`, `khung_truoc` chi dung cho `pham_vi`/`hien_thi` va co `co_ky_ke_thua` (hieu_cau.py:2768-2773: chi la co 'luot truoc CO ky', khong doc ky cu the). Probe T2f/T2g xac nhan: co hay khong co khung truoc (ke ca gia dinh co thoi_gian) ket qua khong_ro khong doi.
- Ke thua ky luu (`ctx.last_time_from/to`) co that o `tool_selector.py:2936-2957` NHUNG chi khi `_khong_ky` (khong co khung ky, hoac `khong_co`). Gap `khong_ro` thi `_khong_ky=False` — luat KH13 ghi ngay o comment :2937-2945: ky da neu ma khong giai duoc thi KHONG ke thua ky cu (se tra loi sai ky), de trong va hoi lai. Day la luat dung cho cau MOI neu ky hong; no cung chan luon cau noi tiep nay vi phieu khong phan biet duoc hai loai.
- Ke ca neu ke thua chay: ky luu la ky DA AP dung sau cat+clamp (context_manager.py:898-903 lay `execution_plan/filters.from/to` = 2026-09-01..2026-11-21), khong phai ky yeu cau 2025-01-01..2026-12-31. `requested_from` chi song trong `range_clamped` cua chinh luot 1 (app.py:7011 in ra roi het), khong luu vao ngu canh o bat cu dau. Va nhanh `khong_co` (prompt `_ONE_BRAIN_RULES`, tool_selector.py:680-682) neu LLM chon thi giu dung ky da cat do — chay lai ky cu, khong lui xa hon.
- Goc van de: 'hoi theo tung giai doan' la yeu cau CHIA NHO + LUI TIEP — he thong khong co kieu khung 'giai doan ke tiep', khong co ngu canh ky yeu cau de tu tinh giai doan ke, va khong co nhanh nao doc cum 'xa hon'/'per period' thanh mot moc. Sun goi y mot hanh dong khong ton tai trong he thong.

## 2) Cac cau goi y khac trong khung_tra_loi.py — lam theo thi hieu khong

Grep theo de ('hoi theo', 'ban co the hoi', 'Ask ...', 'You can ...' va tuong duong VI 'Ban co the', 'hoi tiep', 'vi du'). Voi moi cau: 1 cau lam DUNG theo goi y, chay cung duong probe (phieu tay -> to_legacy_obj -> kiem_khung -> doi_moc) tru khi ghi 'doc code' (khac loai_cau, khong qua duong du_lieu nay).

| khoa (khung_tra_loi.py) | cau lam theo goi y | ket qua |
|---|---|---|
| `cat_pham_vi` :932 | 'xa hon, theo tung giai doan' / EN / KO (muc 1) | **KHONG HIEU** — hoi lai moc ca 3 ngon ngu; duy nhat trong bang |
| `ky_tuong_lai` :914 ('xem ky da qua, vi du *nam nay*, *thang truoc*; hoac hoi ke hoach') | 'loss time thang truoc'; 'loss time nam nay' | HIEU — doi_moc 2026-10-01..10-31; 2026-01-01..2026-11-21. Nhanh ke hoach: doc code tool_selector.py:2880-2886 (span tuong_lai giu cho luot ke hoach) |
| `ky_tuong_lai_hour` :921 ('xem *tu %(hour)s hom qua*') | 'san luong tu 15h hom qua' | HIEU CO DIEU KIEN — khung giu nguyen; neu LLM chon ket_thuc=`het_ca`: doi_moc HoiLai `het_ca_la` = ly do phu thuoc lich (ontology.yaml:1708) -> tang 4 giai bang lich ca, khong hoi lai moc; neu chon ket_thuc=`bay_gio`: HoiLai `khung_nhieu_ngay` (hoi lai). Goi y khong neu ket thuc nen ket qua phu thuoc phieu |
| `ky_tuong_lai_day` :925 ('hoi ke hoach san xuat cho ngay nay') | (doc code) | HIEU — cung nhanh ke hoach tuong_lai tool_selector.py:2880-2886 |
| `ve_bieu_do_chua_co_bang` :862 ('hoi so lieu truoc, vi du *san luong hom nay theo line*') | 'san luong hom nay theo line' | HIEU — doi_moc 2026-11-21..11-21, chia_theo line giu |
| `truy_vet_thieu_ma` :900 (vi du co ma: *truy vet nhan ABC123*) | (doc code) | HIEU — cau mau dien ma cu the; duong truy vet doc ma tu phieu, khong doc moc |
| `tv_goi_y_xuoi` :1158 / `tv_goi_y_nguoc` :1162 ('Ban co the hoi: *nhan VT %(ma)s dung vao dau*') | (doc code) | HIEU — cau mau dien san MA THAT `%(ma)s` cua chinh luot, nguoi dung lap lai nguyen van |
| `hoi_sau_thieu_line` :910 (vi du *vi sao loi line FC01 thang 9/2026 tang*) | nguyen van vi du | HIEU — doi_moc 2026-09-01..09-30, doi_tuong line FC01 giu |
| `goi_y_ky` :1014 ('ghi ro, vi du *thang 8/2026*') | 'loss time thang 10/2026' (cung dang) | HIEU — ngay_ten doi_moc 2026-10-01..10-31 |
| `ng_xem_trong` :1411 ('vi du "dat target OEE 95%"; "bo nguong"') | (doc code) | HIEU — lenh_nguong la loai_cau co duong kiem rieng (hieu_cau.py:2747), khong qua moc |
| `cap_duoi` :1692 ('hoi tiep: vi sao thap, nen lam gi, can bao nhieu moi ngay...') | (doc code) | HIEU — hoi tiep ve bang la loai ve_ket_qua/hoi_sau co duong rieng (tham_chieu bang tren man), khong can moc moi |
| `tk_ky_mo` :1779 ('hoi theo chi so cu the (san luong, loi, dung may...)') | 'dung may hom nay' | HIEU — doi_moc 2026-11-21..11-21 voi cong cu dung_may |
| `tk_tach_ky` :1777 ('hoi tach: toi het thang %(hm)s/%(hy)s, phan sau hoi rieng') | 'toi het thang 10/2026' (moc dien san trong cau) | HIEU CO DIEU KIEN — moc cu the co dang ngay_ten `chot: cuoi` (ontology.yaml:1729); nhung nua 'phan sau hoi rieng' khong kem moc: neu nguoi dung chi noi 'phan sau' thi lap lai bay khong_ro cua muc 1 |
| `dh_huong_dan` :1919 / `dh_khung_gio` :1934 (vi du *san luong theo ca hom qua*, *output by shift yesterday*) | 'output by shift yesterday' | HIEU — doi_moc 2026-11-20..11-20, chia_theo ca giu |
| `sp_nc_chua_duyet` :2706 (cau mau nguyen van 'du hang de giao cho khach thang nay khong') | nguyen van cau mau | HIEU (muc khung) — doi_moc 2026-11-01..11-21 |

Mau chung: moi cau goi y HIEU deu dien san vao cau mau mot moc / ma / chi so CU THE (thang-nam, ma nhan that, ten chi so). `cat_pham_vi` la cau duy nhat goi y bang khai niem tru tuong ('tung giai doan' / 'per-period' / '기간별') khong kem moc nao — va la cau duy nhat nguoi dung lam theo ma he thong khong hieu. `ky_tuong_lai_hour` va nua sau cua `tk_tach_ky` la hai cho yeu hon (thieu ket thuc / thieu moc), ghi CAN-S2.

## 3) Phuong an KHONG phu thuoc G2 (chu SP chua chon cach chia giai doan)

| # | phan loai | file:dong | phuong an nho nhat |
|---|---|---|---|
| A (de xuat chinh) | CODE — chu hien thi thuan, 1 file | khung_tra_loi.py:932-938 (ca 3 ngon ngu) | Bo cau 'hoi theo tung giai doan / Ask per-period'. Thay bang huong dan kem KHUNG MAU co moc nguoi dung tu dien tu chinh so da in trong ghi chu: vi du VI 'Can xa hon, ban hoi tung khoang toi da %(thang)s thang truoc %(tu)s, ghi ro thang/nam o ca hai dau moc.' Bang chung probe: khoang ghi ro thang/nam hai dau giai duoc ngay (C1b/C1c: 2025-07-01..2025-09-30); khoang thieu nam o dau moc thi roi `khoang_la` (C1) — nen cau moi PHAI nhac ghi ca nam. Khong regex moi, khong doc cau nguoi dung, khong dung hieu_cau.py |
| B | CODE — dien san ky ke tiep | khung_tra_loi.py:932-938 + app.py:7011 (noi goi) | Noi goi tinh khoang ke tiep tu `applied_from` lui `months` thang (vd applied_from 2026-09-01, 3 thang -> mau in 'tu 2026-06-01 den 2026-08-31') va truyen them 2 tham so vao `ktl.cau(...)`; chu moi in nguyen khoang do de nguoi dung lap lai nguyen van. Chi la MOT khoang hoi lai thu cong, khong tu chia giai doan nen khong can G2. Luu y FILE: app.py khong thuoc M3 (cac phien truoc do M2 cham) — phieu sua can S2 dieu phoi |
| C | G (khong lam vong nay) | hieu_cau.py (M1 E873) + context_manager.py + quyet G2 | Hieu 'xa hon / giai doan ke tiep' o tang phieu: can kieu khung moi + luu `range_clamped.requested_from` vao ngu canh (hien khong luu o dau) + quyet dinh cach chia giai doan — dung phan chu SP chua chon. Ghi CAN-S2, khong tu lam |
| — | san-co | — | Khong co: khong kieu khung, khong khoa ngu canh, khong nhanh selector nao chua san ky yeu cau hay khai niem 'giai doan ke tiep' |

FILE SO HUU: bao cao nay `docs/phien/BAO-KHOANH-E880B.md` = M3 (file moi, duy nhat trong commit). `hieu_cau.py` = M1 (E873, theo de) — phuong an A/B khong dung toi. `BAO-KHOANH-E880A` = M2. `khung_tra_loi.py` chua co chu trong de — A chi dung file nay, B dung them app.py:7011; ca hai can S2 giao phieu sua rieng, M3 khong tu sua o vong khoanh.

## Bang chung (probe, goc a2c7c512014f, 2026-11-21)

| kiem | ket qua |
|---|---|
| Luot 1: khoang 1/2025–12/2026 qua kiem_khung + doi_moc | khung giu, 2025-01-01..2026-12-31 |
| Luot 1: DecisionEngine loss_time 2025-01-01..2026-12-31 (gioi han 3 thang) | filters 2026-09-01..2026-11-21; range_clamped requested 2025-01-01 -> applied 2026-09-01..2026-11-21; ghi chu cat_pham_vi in dung 3 ngon ngu |
| Luot 2 khong_ro VI/EN/KO + tham_chieu + khung_truoc (that va gia dinh) | ca 8 bien the: kiem giu `khong_ro`, doi_moc HoiLai `kieu_la` — hoi lai moc |
| Luot 2 khung rong / chi nguyen_van | legacy khong co thoi_gian (ticket_adapter.py:900-902) |
| Luot 2 khong_co | kiem giu `khong_co`; duong ke thua chi giu ky DA CAT (doc code tool_selector.py:2747-2755, 2949-2957) |
| Doi chung khoang cu the 'tu thang 7/2025 den thang 9/2025' va 'tu 1/7/2025 den 30/9/2025' | doi_moc 2025-07-01..2025-09-30 ca hai |
| Doi chung khoang thieu nam 'tu thang 7 den thang 9/2025' | legacy giu `tu_nguyen_van/den_nguyen_van` tho (E687), doi_moc HoiLai `khoang_la` |
| Doi chung ky don: thang truoc / thang 10/2026 / nam nay / thang nay / hom nay / yesterday theo ca | doi_moc giai dung tung ca (so o bang muc 2) |
| `ky_tuong_lai_hour`: 'tu 15h hom qua' | khung giu; ket_thuc het_ca -> HoiLai `het_ca_la` (phu thuoc lich, tang 4); ket_thuc bay_gio -> HoiLai `khung_nhieu_ngay` |

Lenh repro: `cd Backend && python3 /tmp/probe_e880b.py` va `python3 /tmp/probe2.py` (probe tam ngoai repo, da xoa sau khi ghi bao cao; noi dung probe mo ta day du o muc 1–2 de S2 dung lai). Khong chay tang1/run_all (S2 chay). Tien: 0$.

## CAN-S2

1. Chot phuong an A (thuan chu, 1 file khung_tra_loi.py:932-938) hay B (dien san ky ke tiep, them app.py:7011 — file ngoai M3, can dieu phoi nhu E866) cho phieu sua E880B tiep theo; ca hai khong phu thuoc G2.
2. `ky_tuong_lai_hour` (khung_tra_loi.py:921-924): goi y 'tu %(hour)s hom qua' khong neu ket thuc — LLM chon ket_thuc=`bay_gio` thi roi `khung_nhieu_ngay`. GS xet co gom vao phieu sua chu (them ket thuc vao cau mau, vd 'den het ca hom qua') hay de rieng.
3. Nua sau `tk_tach_ky` (:1777) 'phan sau hoi rieng' khong kem moc — cung bay khong_ro; xet dien moc cho nua sau nhu B khi sua tk_* (ngoai pham vi de nay, chi ghi nhan).
4. Neu sau nay lam phuong an C: can quyet G2 (cach chia giai doan) + luu `range_clamped.requested_from/applied_*` vao ngu canh (hien khong luu o dau ca) + phieu dung hieu_cau.py cua M1 (E873).
5. Ngoai pham vi, ghi nhan: phieu khoang chi-nam-o-hai-dau (`tu/den_nguyen_van='nam 2025'/'nam 2026'`, legacy co tu/den ngay_ten) bi kiem_khung bo khung (thoi_gian null) trong khi dang thang/nam (T1b) qua duoc; nguyen nhan chua khoanh tiep — S2 xet co mo khoanh rieng khong.
