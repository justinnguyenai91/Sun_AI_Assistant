# BAO-KHOANH-E885B — khoang thieu nam o dau tu (M1, KHOANH, KHONG sua code)

Goc: `9871a967567d` (ban luu 1 commit `defa708` trong ws). Chi doc code, chay probe tam `/tmp/probe_e885b.py` (nam ngoai patch, khong commit); KHONG patch file nao trong `Backend/`. `groq_keys.py` thieu trong snapshot nhung probe chay thang, khong can stub. Tien: 0$.

Probe: phieu tay `loai_cau=du_lieu, cong_cu=san_luong, chi_so=[actual_production_qty], thoi_gian={kieu: khoang, tu_nguyen_van, den_nguyen_van}` -> `to_legacy_obj(question=cau)` -> `kiem_khung` -> `doi_moc(frame, 21/11/2026, 12:00 Asia/Ho_Chi_Minh, "san_xuat")`; doi chieu cum nguyen cau qua `time_expressions.hieu_thoi_gian(cum, 21/11/2026)`. `kiem_khung` giu nguyen frame o 20/20 ca (ca chi verbatim cung giu verbatim); hoi lai xay ra o `doi_moc`, khong phai o kiem.

Chinh sua so voi E880B: E880B ghi V1 -> `doi_moc` HoiLai `khoang_la`; tren goc nay V1 tra `khung_dao` (ca hai dau deu doc duoc; tu suy nam 2026 > den 9/2025). Nhanh hoi lai that la `khung_dao`, khong phai `khoang_la`.

## Bang KET QUA (20 ca, hom_nay 21/11/2026)

| ca | cau (tu -> den) | doi_moc duong khoang | cum nguyen cau (`hieu_thoi_gian`) | ket luan |
|---|---|---|---|---|
| V1 | vi `tu thang 7 den thang 9/2025` | HoiLai `khung_dao` (tu 7/2026 > den 9/2025) | `month_span` 2025-07-01..2025-09-30 | HUT: ke thua nam den |
| V2 | vi `tu 15/7 den 20/9/2025` | HoiLai `khung_dao` | `date_range` 2025-07-15..2025-09-20 | HUT: ke thua nam den |
| V3 | en `from July to September 2025` | HoiLai `khung_dao` | `month_span` 2025-07-01..2025-09-30 | HUT: ke thua nam den |
| V4 | ko `7월부터 9월 2025까지` (thieu `년`) | HoiLai `khoang_la` (den `9월 2025` khong doc duoc, chi con `den_nguyen_van`) | `month_span` 2026-07-01..2026-09-30 — SAI nam (bo qua 2025) | HUT + cum nguyen cau cung sai |
| V5 | vi `tu thang 11 den thang 2/2026` (vat nam) | HoiLai `khung_dao` (tu 11/2026 > den 2/2026) | `month_span` 2025-11-01..2026-02-28 | HUT: vat nam, tu phai la 11/2025 |
| V6 | vi doi chieu `tu thang 11/2025 den thang 2/2026` | OK 2025-11-01..2026-02-28 | giong khoang | DUNG |
| V7 | vi `tu quy 1 den quy 3/2025` | HoiLai `khoang_la` (ca hai dau chi verbatim, khong slot quy) | `month_span` 2025-01-01..2025-09-30 | HUT rieng quy |
| V8 | vi `tu quy 1 den quy 3 nam 2025` | HoiLai `khoang_la` (nhu V7) | `month_span` 2025-01-01..2025-09-30 | HUT rieng quy |
| V9 | vi `nam 2025 va 2026` (E882B) | HoiLai `khoang_la` (den `2026` tran khong doc duoc) | `year` 2025-01-01..2025-12-31 — SAI (chi doc nam dau) | HUT rieng so tran; cum nguyen cau cung sai |
| V10 | vi doi chieu `tu nam 2025 den nam 2026` | OK 2025-01-01..2026-11-21 | `year_range` 2025-01-01..2026-12-31 | DUNG (cuoi cat o hom nay theo luat ky mo, `_ngay_ten_range:905-907` + `_cat_mo`, khong phai loi) |
| V11 | vi khong nam `tu thang 7 den thang 9` | OK 2026-07-01..2026-09-30 | giong khoang | DUNG (`nam_thieu=qua_khu_gan_nhat`) |
| V12 | vi khong nam `tu 20/12 den 5/1` (vat nam) | OK 2025-12-20..2026-01-05 | giong khoang | DUNG (vat nam tu dung nho `nam_thieu` rieng tung dau) |
| V13 | vi `tu thang 9 den thang 7/2026` (dao chieu dai) | HoiLai `khung_dao` | `month_span` (None, None) = HOI_LAI | GIU hoi lai (dao 11 thang: viet nguoc hay vat nam, mo ho) |
| V14 | en `from January to March 2026` | OK 2026-01-01..2026-03-31 | giong khoang | DUNG |
| V15 | ko `1월부터 3월 2026까지` (thieu `년`) | HoiLai `khoang_la` (den khong doc duoc) | `month_span` 2026-01-01..2026-03-31 (trung nam tinh co) | HUT (dang ko thieu `년`) |
| V16 | vi `tu thang 2 den thang 2/2026` (cung thang) | OK 2026-02-01..2026-02-28 (1 thang) | `month_span` (None, None) = HOI_LAI | LECH: khoang im lang chon 1 thang, luat `month_span` hoi lai (1 hay 13 thang) -> CAN-S2 #2 |
| V17 | en `from November to February 2026` (vat nam) | HoiLai `khung_dao` | `month_span` 2025-11-01..2026-02-28 | HUT: vat nam, tu phai la 11/2025 |
| V18 | ko `7월부터 2025년 9월까지` | HoiLai `khung_dao` | `month_span` 2025-07-01..2025-09-30 | HUT: ke thua nam den |
| V19 | ko `2025년 7월부터 9월까지` (nam dung truoc ca hai) | OK NHUNG SAI 2026-07-01..2026-09-30 (nam `2025년` dau cum bi mat) | `month_span` 2025-07-01..2025-09-30 | SAI IM LANG, ngoai pham vi toi thieu -> CAN-S2 #3 |
| V20 | en `from July 2025 to September` (nam o dau tu) | OK NHUNG SAI 2025-07-01..2026-09-30 (15 thang; den lay `nam_thieu`) | `month_span` 2025-07-01..2025-09-30 | SAI IM LANG, doi xung: den can ke thua nam tu -> CAN-S2 #3 |

Tong: HUT hoi lai 12 ca (V1, V2, V3, V4, V5, V7, V8, V9, V13-giu, V15, V17, V18); DUNG 5 ca (V6, V10, V11, V12, V14); SAI im lang 2 ca (V19, V20); LECH 1 ca (V16).

## Noi duy nhat nen ke thua nam + luat vat nam

Chuoi that tren goc: `_legacy_thoi_gian` (`Backend/app/planner/ticket_adapter.py:876`, nhanh khoang :958-971) goi `_parse_time_span` (`ticket_adapter.py:182`) RIENG tung dau qua `time_expressions.hieu_thoi_gian`, chi nhan neu engine doc tron dau va `_frame_range` khop; sau do `kiem_khung` giu nguyen; `doi_moc` nhanh khoang (`Backend/app/planner/kieu_thoi_gian.py:2430-2460`) giai RIENG tung dau qua `_range_cua_khung` -> `_ngay_ten_range` -> `_suy_nam_thieu` (`kieu_thoi_gian.py:529`, `nam_thieu=qua_khu_gan_nhat` cho `san_xuat`, `Backend/app/config/ontology.yaml:1655`), roi chi so sanh tu > den -> `khung_dao`. Khong cho nao nhin ca hai dau cung luc — do la lo hong duy nhat. `_period_list_frame` (`ticket_adapter.py:743`) khong cuu duoc: docstring ghi ro khoang khong bao gio toi ham nay (chi `ngay_ten`/`ky_lich`).

Luat san-co (chi cho cum NGUYEN cau, khong cho khoang tach dau), trong `time_expressions.py`: `range` :505-530 (thieu nam: vat neu `(m1,d1) > (m2,d2)`; `y1 = y2 - vat` / `y2 = y1 + vat`; > 183 ngay -> HOI_LAI; du hai nam ma dau > cuoi -> HOI_LAI) va `month_span` :562-582 (`m1 > m2` ma dai > 6 thang -> HOI_LAI; `y1 = y2 - 1` neu vat; `m1 == m2` mot nam -> HOI_LAI; nam dung truoc :546-555) va `quarter_span` :585-604. Cum nguyen cau khop luat nay o 17/20 ca (tru V4/V9/V15 dang nam khong chuan, no doc sai im lang).

`docs/kho-du-lieu-MES.md` (984 dong): grep `nam_thieu` / `vat nam` / `thang 11 den thang 2` / `thang 7 den thang 9` = 0 hit -> khong co luat viet ve vat nam -> G (GS chot luat truoc khi sua, hoac chap nhan luat code `time_expressions.py` lam nguon).

Noi duy nhat de xuat: `kieu_thoi_gian.doi_moc`, nhanh khoang (:2430-2460). Ly do: moi luong khoang deu qua `doi_moc` (`tool_selector.py:2793`, `dem_serial_service.py:1638`); no da co ca hai range + `hom_nay` + `nam_thieu` + nhanh `khung_dao`; sua bang so hoc tren range (khong parse lai cau, khong regex moi tren cau, khong doi phieu/adapter, doc lap ngon ngu). Dieu kien nhan biet "tu thieu nam": sub-frame tu khong chua nam hien (truong `thang_nguyen_van`/`ngay_nguyen_van` cua no khong co so nam — doc tu truong cua sub-frame, khong phai cau hoi); den co nam hien thi `nam_den` = nam cua `rg_den`.

Phuong an nho nhat (trong `doi_moc`, sau khi ca hai `rg` co): (1) tu thieu nam, den co nam hien: ung vien tu' = cung (thang, ngay) cua `rg_tu` dat vao `nam_den` (thang: dau thang; ngay: dung ngay; 29/2 khong co -> giu hoi lai). (2) tu' <= cuoi den: dung tu'. (3) tu' > cuoi den: lui 1 nam; chi dung neu khoang (tu'-1nam .. cuoi den) <= 6 thang (thang) / <= 183 ngay (ngay) theo luat `month_span`/`range` hien co; qua nguong -> giu `khung_dao` (V13). (4) `m1 == m2` (V16): tu' == den -> dung 1 thang theo hanh vi khoang hien tai, HOAC hoi lai theo luat `month_span` -> CAN-S2 #2. Du kien: V1/V2/V3/V5/V17/V18 -> dung; V13 giu hoi lai; V6/V10/V11/V12/V14 khong doi.

Khong chon: `ticket_adapter._legacy_thoi_gian` / `_parse_time_span` — phai che verbatim (noi them nam vao chuoi theo tung ngon ngu: `"July"+"2025"` khac `"7월"+"2025년"`), va khong co slot quy (V7/V8) hay so tran (V9); `time_expressions.find` tren cum nguyen cau — da dung 17/20 ca nhung V4/V9 no doc sai im lang va V19/V20 can nam truoc/nam tu — dung lam nguon tham chieu, khong phai noi sua chinh cho khoang.

## Phan loai

| nhom | phan loai | file:dong + phuong an nho nhat |
|---|---|---|
| V1/V2/V3/V5/V17/V18 (+ V13 giu) | CODE | `Backend/app/planner/kieu_thoi_gian.py:2430-2460` (`doi_moc` nhanh khoang), theo phuong an tren; khong regex moi tren cau. File nay khong nam trong danh sach chong ghi M2/M3/M4 o de -> S2 xep lich giao M1 duoc. |
| V7/V8 quy | CODE | `ticket_adapter.py:182` (`_parse_time_span`, docstring ghi ro khong co slot cho quy co ten) can them slot ngu phap cho quy; neu phuong an can `time_expressions.py` (M2, E884) -> ghi ro de S2 xep SAU E884. |
| V9 so nam tran `2026` | CODE | `ticket_adapter.py:182` (`_parse_time_span` tra None cho nam tran); kiem tra `_frame_range` vs engine cho nam tran (nghi do cat nam o hom nay khac engine tra ca nam — chua ket luan). |
| V4/V15 ko `N월 YYYY` thieu `년` | G | GS chot co ho tro dang nay khong; neu co thi CODE o `time_expressions.py` (M2, SAU E884), vi ca cum nguyen cau cung bo qua nam. |
| V16 cung thang | G | GS chot 1 thang (hanh vi khoang hien tai) hay hoi lai theo luat `month_span`. |
| V19/V20 sai im lang | CODE (mo rong) + G | GS chot co mo rong pham vi sang nam-dung-truoc (chi adapter moi thay, qua `nguyen_van`) va den-ke-thua-nam-tu (doi xung, cung cho `doi_moc`) trong cung phieu sua hay tach phieu sau; neu khong mo, 2 ca nay van sai im lang. |
| Luat vat nam trong `kho-du-lieu-MES.md` | G | Khong co (xem tren) -> GS chot. |

FILE SO HUU hien tai (theo de): `time_expressions.py` = M2 (E884); `khung_tra_loi.py` = M3 (`Backend/app/ai/khung_tra_loi.py`); `database.py` = M4 (`Backend/app/models/database.py`). Phuong an chinh (doi_moc) KHONG can file nao trong ba file nay.

## CAN-S2

1. Chot luat vat nam (tu > den sau ke thua -> lui 1 nam neu <= 6 thang / 183 ngay, khong thi hoi lai). Nguon hien chi co code `time_expressions.py`; `kho-du-lieu-MES.md` khong co.
2. V16 cung thang: giu 1 thang hay hoi lai theo luat `month_span`?
3. Co mo rong pham vi sang V19 (nam dung truoc) + V20 (den ke thua nam tu) trong cung phieu sua, hay tach phieu sau?
4. V7/V8 quy + V9 so tran: giao phieu sua nao; co can `time_expressions.py` (M2 E884 — xep sau E884) khong?
5. V4/V15 ko `N월 YYYY`: co ho tro khong, hay chi nhan dang co `년`?

## Bang chung (lenh repro)

`cd /home/muse_dev/ws/M1/KHOAN-E885B-M1-KHOANH-THIEU-NAM-V1 && python3 /tmp/probe_e885b.py` (rc=0, 20 ca; probe tam nam ngoai patch). Khong chay test (vong KHOANH chi doc; S2 chay tang1/run_all). Khong stub `groq_keys.py`. Tien: 0$.
