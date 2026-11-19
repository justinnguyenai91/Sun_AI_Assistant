# E742 — NOI DOC SPAN thoi gian ngoai hieu_cau (GS E742, tiep E721)

## Chuoi goi (goc bfe48799427a)

- Duong ticket: `tool_selector.py:3394` (`is_ticket` -> `to_legacy_obj`) -> `ticket_adapter._legacy_thoi_gian` -> `tool_selector.py:3411` `kiem_khung` -> `hieu_cau.py:2709` `_check_time_frame` -> `hieu_cau.py:2457` `_e721_decide_frame` -> `tool_selector.py:4538` `reconcile_with_text` -> `kieu_thoi_gian.doi_moc`.
- Duong legacy: JSON truc tiep -> `kiem_khung` (khong qua `ticket_adapter`).
- Q19 (docs/kho-du-lieu-MES.md:425-435): truong la -> bo dung truong; khung con lai giu neu cung do chi tiet; bo truong lam khung rong hon (mat ngay -> ca thang, mat gio -> ca ngay) -> `khong_ro`; `ngay_ten` khong giai duoc -> `khong_ro` moi ca.

## Tong ket

- **K1 = 32, K2 = 3, K3 = 0.** Ca 3 K2 deu chay TRUOC E721, trong `ticket_adapter._legacy_thoi_gian`, va deu co ca tai hien trong `Backend/tests/test_e742_e721_noi_doc_span.py` (ky vong = hanh vi hien tai, xanh tren goc).
- Sau E721, khong con noi nao doc lai truong da bo hay suy lai tu cau tho de quyet khac Q19: moi noi chi doc khung da sach, chi de hien thi/prompt, hoac chu dong hoi lai.

## Bang: moi cho doc span thoi gian ngoai hieu_cau.py

| file:dong | doc truong nao | truoc/sau E721 | khi E721 bo truong thi cho nay lam gi | loai |
|---|---|---|---|---|
| ticket_adapter.py:448 | `thoi_gian` (flat comprehension, chi giu gia tri str) | TRUOC (to_legacy_obj -> _legacy_thoi_gian) | E721 chua chay: sub-frame `ngay` (dict) cua `ky_lich` bien mat truoc khi E721 thay -> giu ca thang 10 thay vi `khong_ro` | K2 |
| ticket_adapter.py:459 | `_TIME_COPY_FIELDS` flat (`ngay/thang/nam_nguyen_van`...) | TRUOC | E721 chua chay: loc owned-fields bo field ngay tren `ky_lich` (ky_lich chi so huu don_vi/vi_tri/ngay_tuan/nguyen_van) -> giu ca thang 10 thay vi `khong_ro` | K2 |
| ticket_adapter.py:353 | `gio_bat_dau_nguyen_van` trong `_morning_start` | TRUOC | E721 chua chay: span 'sang' (khong co trong cau) bi pop, `bat_dau` doi thanh `dau_ca`, khong kiem span -> giu 06:00-17:00 thay vi `khong_ro` (E721 (6)) | K2 |
| ticket_adapter.py:359 | `gio_*_nguyen_van` trong `_hour_marks` | TRUOC | Chi dat moc `bat_dau/ket_thuc='gio'`; E721 van kiem span sau do (gio co so la -> `khong_ro`, da co ca K1) | K1 |
| ticket_adapter.py:378 | `nguyen_van`, `ngay`, `bat_dau` trong `_until_now_today` | TRUOC | Chi them `ngay={vi_tri:'nay'}` khi khung da co cum + moc bat_dau; E721 kiem `nguyen_van` sau do | K1 |
| ticket_adapter.py:395 | `nguyen_van`, `ngay.vi_tri` trong `_day_span_default` | TRUOC | Chi them `dau_ngay_lam_viec -> bay_gio` cho khung ngay nay khong moc; E721 kiem `nguyen_van` sau do | K1 |
| ticket_adapter.py:156 | `tu/den_nguyen_van` trong `_parse_time_span` | TRUOC | Sub-frame chi duoc dung khi engine doc tron span va tai tao dung khoang; `nguyen_van` cua sub-frame van bi kiem/E721 kiem sau do | K1 |
| ticket_adapter.py:200 | `nguyen_van` + descriptor trong `_moc_subframe` | TRUOC | Moc chi duoc dung khi engine tim duoc span trong chinh cum `nguyen_van` cua ticket, trung moc bat dau cua descriptor; sub-frame van bi kiem sau do | K1 |
| ticket_adapter.py:264 | `nguyen_van`, `tu_nguyen_van` trong `_khoang_moc_subframe` | TRUOC | Nhu tren, engine kiem chung 2 buoc; sub-frame van bi kiem sau do | K1 |
| ticket_adapter.py:693 | `thoi_gian.nguyen_van` -> `cum_ky_nguyen_van` (`_build_frame`) | TRUOC | Chi chep cum; E721 neo cum bang `_la_chuoi_con`, cum gia -> None, khong hoi sinh truong da bo | K1 |
| kieu_thoi_gian.py:1930 | Toan bo `*_nguyen_van` cua khung trong `doi_moc` | SAU (qua reconcile :2767 / _khung_period / dem_serial) | Chi doc truong con song trong khung sach; `khong_ro` -> `HoiLai`, khung giu nguyen do chi tiet | K1 |
| kieu_thoi_gian.py:1705 | `gio_bat_dau_nguyen_van` trong `_doi_trong_ngay` | SAU (qua doi_moc) | Chi doi cum buoi sang (khong doc duoc gio) thanh `dau_ca` khi span da neo qua E721; truc tiep goi doi_moc deu nhan khung sach | K1 |
| kieu_thoi_gian.py:1966 | `nguyen_van` trong `doi_moc` (ky_lich -> trong_ngay/gan_day) | SAU (qua doi_moc) | Chi doc cum con song: cum buoi sang -> trong_ngay, span dem duoc -> gan_day; khong doc lai truong da bo | K1 |
| kieu_thoi_gian.py:2067 | `nguyen_van` trong `doi_moc` (latest_day_with_data) | SAU (qua doi_moc) | Huong ve hoi lai: cum la don vi ky + 'gan nhat' thi hoi lai thay vi tra cua so 90 ngay | K1 |
| kieu_thoi_gian.py:2117 | `gio_*_nguyen_van`, `bat_dau` trong `day_so_far_args` / `current_shift_args` (:2157) | SAU (dem_serial :1298, tren plan.khung) | Chi tra `dau_ca` khi khung dung la hom nay va khong co gio doc duoc; `khong_ro` -> None | K1 |
| tool_selector.py:2740 | `thoi_gian.kieu == 'khong_ro'` trong `reconcile_with_text` | SAU (ngay sau kiem_khung) | `tg=None`, `time_result={hoi_lai:'khong_ro'}`; khong co ky nao duoc dien | K1 |
| tool_selector.py:2893 | `time_result` (`_khong_ky`) trong `reconcile_with_text` | SAU | Chi ke thua ky cau truoc khi turn nay KHONG neu ky (`khong_co`/khong co time_result); `khong_ro`/loi khong bao gio ke thua (KH13) | K1 |
| tool_selector.py:2943 | `time_result.hoi_lai` trong `reconcile_with_text` | SAU | Khong ghi `time_window` khi `doi_moc` that bai voi ly do nguoi dung (`hoi_lai`); cong hoi lai, khong tra loi tu cua so nua voi | K1 |
| tool_selector.py:2958 | `args.from/to` trong `reconcile_with_text` (gate F) | SAU | Chi guong ky da giai vao khung luot khi khung khong co verdict `thoi_gian` nao; verdict `khong_co`/`khong_ro` ro rang khong bao gio bi ghi de | K1 |
| tool_selector.py:3192 | `thoi_gian` trong `_khung_period` | SAU (hoi_sau, khung tu plan/khung_luot da sach) | `khong_co`/`khong_ro`/`loi` -> None, roi ve bang tren man hinh; cau tho khong bao gio duoc doc lai de lay ky | K1 |
| tool_selector.py:4552 | `_tg2.nguyen_van` (phrase cua moc hoi lai) | SAU | Chi dat `phrase` hien thi trong moc `hoi_lai='khong_ro'`; khong doi quyet dinh ky | K1 |
| tool_selector.py:4300 | `thoi_gian.kieu` (khung rong hay khong) | SAU | Khung chi co `khong_ro`/`khong_co` duoc coi la khong neu ky; bat ky khung nao khac cung duoc coi la da neu ky -> di ve phia hoi lai | K1 |
| tool_selector.py:2733 | `thoi_gian` trong `note_frame` (reconcile; ca :4490 rule-plan) | SAU | Chi luu khung da sach vao turn record; lich su chi thay khung da qua kiem | K1 |
| dem_serial_service.py:1211 | `gio_*_nguyen_van` trong `_phieu_co_gio_ro` | SAU (tren plan.khung) | Chi phan biet 'gio nguoi hoi dat ten' voi 'gio bo giai tu tong hop'; `khong_ro` -> None o :1231 | K1 |
| dem_serial_service.py:1234 | `thoi_gian` trong `khung_tu_phieu` (qua `doi_moc`) | SAU | `khong_ro` -> None; ngay qua khu don le khong gio dem tron ngay la luat chu H-2 tren khung ngay tran, khong phai truong E721 da bo | K1 |
| dem_serial_service.py:1298 | `thoi_gian` trong `day_so_far_args` (tren plan.khung) | SAU | Ten bien `_khung_llm` nhung gia tri la plan.khung da sach; `khong_ro` -> None | K1 |
| future_period.py:66 | `gio_bat_dau_nguyen_van`, `nguyen_van` trong `future_start_hour` (ca :95 `future_start`) | SAU (tren tool_plan) | Gio tu `time_result`/`args` uu tien; chi doc khung khi `kieu='trong_ngay'`; `khong_ro` -> None | K1 |
| app.py:495 | `cum_ky_nguyen_van` / `thoi_gian.nguyen_van` trong `_chan_bang_cu_vi_tu_ky` | SAU | Chi CHAN tra loi tu bang cu khi ky khong giai duoc; khong bao gio cap ky moi | K1 |
| app.py:2482 | `time_result.phrase/nguyen_van` (ca :3187) | SAU | Chi lay cum hien thi cho cau tra loi; khong doi quyet dinh ky | K1 |
| app.py:5966 | `args.from/to` (multi-metric) | SAU | Chi tong hop `thoi_gian` ky_lich tu from/to selector da giai; khung khong duoc hoi lai lan nua | K1 |
| prompt_build.py:227 | Toan bo field khung thoi gian (flatten cho prompt) | SAU | Chi chep field con song vao prompt hien thi; khong doc cau tho, khong doi quyet dinh | K1 |
| turn_record.py:22 | `_FRAME_KEYS` (field khung thoi gian luu vao record) | SAU | Chi luu truong cua khung da kiem (validated frame only, span-checked by kiem_khung) | K1 |
| cho_bo_sung.py:98 | `khung.thoi_gian.from/to`, `args.from/to` trong `_ticket_window` | SAU (sau selector) | Chi doc cua so DA GIAI; ticket `khong_ro` khong co from/to -> None, khong ghep | K1 |
| select_schema.py:201 | `cum_ky_nguyen_van`, `nha_may_nguyen_van` (schema) | - (khai bao schema) | Chi dinh nghia kieu chuoi; khong doc runtime | K1 |
| ticket_schema.py:32 | Danh sach flat field `thoi_gian` (schema ticket) | - (khai bao schema) | Chi dinh nghia field; luu y: danh sach phang cho phep dien `ngay_nguyen_van` tren moi kind, nen ca K2 o :459 di duoc tren duong that | K1 |

## Chi tiet 3 ca K2 (deu co ca test, ky vong = hanh vi hien tai)

| ca | file:dong | cau / khung ticket | hanh vi hien tai | dung theo Q19 phai la |
|---|---|---|---|---|
| B | ticket_adapter.py:459 | 'loi ngay 21/10 thang truoc', ticket `ky_lich` + `ngay_nguyen_van='21'`, `thang_nguyen_van='10'` | Giu `ky_lich`, moc 2026-10-01..2026-10-31 (ca thang 10) | `khong_ro` (bo ngay lam khung rong thanh ca thang) |
| C | ticket_adapter.py:448 | Cung cau, ticket `ky_lich` + sub-frame `ngay={ngay_ten, 'ngay 21/10'}` | Giu `ky_lich`, moc 2026-10-01..2026-10-31 | `khong_ro` (giong ca (g) cua E721 tren duong legacy) |
| D | ticket_adapter.py:353 | 'san luong hom nay', ticket `trong_ngay` + `gio_bat_dau_nguyen_van='sang'` (khong co trong cau) | Doi thanh `bat_dau='dau_ca'`, moc 2026-11-17 06:00-17:00 | `khong_ro` (E721 (6): gio la trong khung trong_ngay thi hoi lai) |

Doi chung: cung khung tren duong legacy truc tiep (khong qua ticket) thi E721 cho `khong_ro` ca 3 truong hop (test_e721 ca (g); test_e742 ca K1 doi chung). Ca K1 doi chung them: gio co so la ('8 gio sang') qua ticket van ra `khong_ro` vi `_morning_start` tra som khi `_parse_gio` doc duoc gio.

## Thuoc E736 (khong lap ca)

- `kieu_thoi_gian.py:1844` `_doi_ca` va `kieu_thoi_gian.py:1676` `_het_ca_gio` voi ca vuot moc — thuoc E736 (M3 dang doc).

## Ngoai pham vi (khong phai span thoi gian)

- `nguyen_van` cua doi tuong/danh muc: `node_resolver.py`, `node_filters.py`, `multi_metric.py:387`, `ticket_args.py` (doi_tuong), `station_scope.py`, `danh_muc_service.py`, `scan_count_service.py`, `ask_back_reply.py` (chua_hieu), `context_manager.py` (nha_may span) — khong thuoc vong nay.
- Trong `hieu_cau.py` (ngoai bang): `_chuan_hoa_khung_that` (:1850) chi thu hep / ha xuong `khong_ro`, khong bao gio noi rong; `hour_range_in_text` chi duoc goi tu `hieu_cau.py:1917`.
- Prompt instruction (`tool_selector.py:458,539-549`) chi day LLM chep dung chu trong cau; viec thuc thi la `kiem_khung`/E721.

## Phuong phap

- Grep `nguyen_van` tren `Backend/app` (257 dong, tru `hieu_cau.py`), doc tung file theo chuoi goi truoc/sau `_e721_decide_frame` (`tool_selector.py:3411` -> `hieu_cau.py:2709` -> `:2457`).
- Moi K2 tai hien qua duong that (ticket -> `to_legacy_obj` -> `kiem_khung` -> `doi_moc`, ngay co dinh 2026-11-17), khong goi LLM/mang/MES/DB.
- Test: `Backend/tests/test_e742_e721_noi_doc_span.py` — 10 ca (3 K2 + 7 K1 doi chung), DAT 0 loi / 10 ca tren goc.
