# BAO-KHOANH-E966 (M3, KHOANH chi doc + probe, 0$)

Goc c3f87b213f1d (git log: 1d95491 'goc c3f87b213f1d'). KHONG sua file san pham, KHONG LLM/MES that, khong DB. Phieu dung NGUYEN 13 phieu trong docs/phien/PHIEU-THAT-E966.json (khong tu viet phieu cho 13 cau nay). Probe (script in trong bao cao nay, chay o /tmp, khong commit): chuoi ticket_adapter.to_legacy_obj -> hieu_cau.kiem_khung -> tool_selector.reconcile_with_text (dat ContextVar khung_luot/thoi_gian_luot nhu select that o tool_selector.py:4686, vi reconcile doc khung tu do) -> /analyze voi ts.select tra plan vua dung, MES gia ghi (from,to,group_by) moi lan goi, tra 1 dong/ky (qty = thang*100). Hom nay ghim 2026-12-31 (gio_vn.hom_nay). groq_keys.py thieu trong snapshot: stub tam ngoai commit (nhu test_e940_c2v3). 'So luot MES' trong bang = so KHOANG (from/to) phan biet MES gia nhan duoc (= so luot chay ky), khong phai so HTTP call tho (nhieu dich vu goi nhieu endpoint/luot).

Luat chu SP (docs/kho-du-lieu-MES.md): H34 (~:131-135) 'va' lien = MOT khoang, khong hoi lai; khong lien -> rieng tung ky; khong boi canh -> chia theo DUNG don vi hoi. H66 (~:149) 'so voi' hai ky LIEN -> HAI SO RIENG. H61 (~:153) 'voi/so voi' KHONG lien = nhu 'va' -> rieng tung ky. Khong tinh chenh lech (khong co luat).

## Bang chinh (ung vien tren goc nay)

| Cau (locale, chi so) | Luat | Hanh vi ung vien (khoang, group_by, so luot, cau tra loi rut gon) | Dung/sai | File:dong |
|---|---|---|---|---|
| 0 vi san_luong 'thang 7 va thang 8' | H34 | 2026-07-01..08-31, group_by=[line], 1 luot, '**San luong** TMS 01/07-31/08' + tong theo line | SAI group_by (H34 doi thang; nhan tong 2 thang theo line) | ticket_adapter.py:1617-1623 (group chi tu chia_theo); tool_selector.py:3134 + 136-161 rule (5) default line |
| 1 vi san_luong 'thang 9 so voi thang 8' | H66 | khong khoang, group_by=[month] (tu phieu), 0 luot, hoi lai: 'Khoang thoi gian bi dao... vi du tu thang 8 den thang 9/2026' (needs_period=True) | SAI (hoi lai, 0 so; H66 doi 2 so rieng) | kieu_thoi_gian.py:2786,2809 khung_dao (tu=Sep, den=Aug theo thu tu viet) |
| 2 vi san_luong 'thang 9 so voi thang 6' | H61 | plan hai_ky dung [(06-01..06-30),(09-01..09-30)], group_by=[month]; /analyze duong khung that: CHI 1 luot 06-01..06-30, count=1, '**San luong** TMS 01/06-30/06' (mat thang 9, khong phan loi) | SAI o tang tra loi (plan dung, tra loi thieu 1 ky) | app.py:6470 (khoi multi-metric 'bat' chay truoc) + 6595-6608 (1 run -> 1 lan goi duy nhat); nhanh hai luot app.py:6898 khong toi duoc; tool_selector.py:291-293 che_do_khung luon 'bat' |
| 3 vi loi 'thang 7 va thang 8' | H34 | 2026-07-01..08-31, [line], 1 luot, '**Loi** TMS 01/07-31/08' tong theo line | SAI group_by nhu cau 0 | nhu cau 0 |
| 4 vi loi 'thang 9 so voi thang 8' | H66 | 2026-08-01..09-30, [month], 1 luot, count=2 dong thang, '**Loi** TMS 01/08-30/09' | DUNG so (2 so thang rieng nho group month), SAI hinh thuc (1 khoang gop, khong hai luot; dung duoc nho chia_theo=month cua phieu) | kieu_thoi_gian.py:2788-2818 (doi_moc khoang lay tu.start..den.end khi tu/den theo thu tu ngay) |
| 5 vi oee 'quy 2 va quy 3' | H34 | plan 2026-04-01..09-30, [line], nhung /analyze: MES chi nhan 2026-07-01..09-30 (dich vu OEE kep toi da 3 thang, cau tra loi tu ghi dieu nay), Q2 mat han | SAI group_by (doi quy) + SAI khoang tra loi (kep 3 thang) | group: nhu cau 0; kep: dich vu OEE (probe: calls chi co 07-01..09-30) |
| 6 vi oee 'thang 9 so voi thang 8' | H66 | khong khoang, [month], 0 luot, hoi lai 'Minh chua hieu ro moc thoi gian...' (needs_period=True) | SAI (0 so) | ticket_adapter.py:1381-1385 stray nam_nguyen_van tren khoang -> khong_ro; _two_period_frames (ticket_adapter.py:932-946) chi dung khi khong lien (lien -> None) |
| 7 en san_luong 'July and August' | H34 | 2026-07-01..08-31, [line], 1 luot, '**Production** TMS 01/07-31/08' | SAI group_by nhu cau 0 | nhu cau 0 |
| 8 en san_luong 'September vs August' | H66 | 2026-08-01..09-30, [month], 1 luot, count=2 dong thang | DUNG so / SAI hinh thuc nhu cau 4 | nhu cau 4 |
| 9 en loi 'September compared with June' | H61 | plan hai_ky dung [(06),(09)], [month]; /analyze duong khung that: CHI 1 luot 06, count=1, '**Defects** TMS 01/06-30/06' | SAI o tang tra loi nhu cau 2 | nhu cau 2 |
| 10 ko san_luong '7wol-gwa 8wol' (va, lien) | H34 | khong khoang, [line], 0 luot, hoi lai 'ky ... chinh xac hieu... 2026nyon 8wol' (needs_period=True) | SAI (H34 cam hoi lai cau lien) | ticket_adapter.py:1381-1385: _stray_value_field tra thang_nguyen_van (xem muc 5) |
| 11 ko san_luong '9wol daebi 8wol' (so voi, lien) | H66 | 2026-08-01..09-30, [line], 1 luot, count=1, '**Saengsanryang** TMS 01/08-30/09' tong theo line ca 2 thang | SAI (1 TONG, khong co 2 so thang; day la dang gop H66 cam) | doi_moc gop nhu cau 4 + default line tool_selector.py:136-161 rule (5) (chia_theo rong) |
| 12 ko loi '9wol-gwa 6wol bulryang bigyo' (khong lien) | H61 | khong khoang, [month], 0 luot, hoi lai nhu cau 10 (needs_period=True) | SAI (0 so; doi 2 ky rieng) | stray nam_nguyen_van ticket_adapter.py:1381-1385 + _khoang_compare_ask_back=False (muc 5) |

Tom tat: DUNG day du 0/13. Dung khoang H34: 0,3,5,7 (nhung sai group_by ca 4). Dung so H66: 4,8 (nho phieu tu mang chia_theo=month). Hai_ky dung o tang plan: 2,9 (nhung tra loi thieu ky tren duong khung that). Hoi lai sai: 1,6,10,12. Gop 1 tong sai H66: 11.

## (2) A1Q/A1Q3 co gop 'thang 9 so voi thang 8' thanh 1 khoang + 1 TONG khong?

Khong phai A1Q/A1Q3 gop. grep 'a1q3' chi co o ticket_adapter.py:1624-1634 (nhanh group_by year cua _build_args) va co-che _period_list_frame (ticket_adapter.py:1051, chi nhan kieu ngay_ten/ky_lich :1079, KHONG nhan khoang). Ca 5 cau 'so voi' lien deu la kieu=khoang nen khong qua _period_list_frame. Viec gop xay ra o doi_moc khoang (kieu_thoi_gian.py:2788-2818, file M4): frm=tu.start, to=den.end. Ket qua tuy thu tu viet cua phieu va group_by:
- Phieu viet tu/den theo thu tu ngay (cau 4 loi vi, 8 en, 11 ko): gop 08-01..09-30. Cau 4/8 co chia_theo=[month] -> 2 dong thang = 2 so rieng (khong phai 1 tong). Cau 11 chia_theo rong -> default line -> 1 TONG theo line (sai H66 day du).
- Phieu viet nguoc (cau 1: tu='thang 9', den='thang 8 nam 2026'): doi_moc nem HoiLai khung_dao (kieu_thoi_gian.py:2786,2809) -> hoi lai, khong gop.
- Cau 6: chua toi doi_moc da khong_ro o adapter (stray, muc duoi).
from/to=None xuat phat tu 3 cho: (a) _stray_value_field trong _legacy_thoi_gian (ticket_adapter.py:1381-1385) tra khong_ro khi truong gia-tri phieu mang (thang_/nam_nguyen_van) khong thuoc kieu khoang (ontology khung.thoi_gian_kieu khoang chi so huu nguyen_van/tu_/den_) ma gia tri xuat hien nguyen van trong cau hoi — cau 6 (nam), 10 (thang), 12 (nam); (b) khung_dao kieu_thoi_gian.py:2786 (cau 1, time_result hoi_lai='khung_dao' do probe ghi); (c) cau 2/9 o tang plan S2 (7462e8d4) from/to None la dung thiet ke hai_ky (base frame khong_ro + hai_ky mang 2 khoang) — tren goc nay plan hai_ky van dung, from/to cua plan chinh None nhu S2 thay.

## (3) group_by mac dinh theo don vi hoi (H34, khong boi canh)

KHONG duoc thuc thi cho thang/quy. Chi co 1 nhanh don-vi-duy-nhat: _build_args (ticket_adapter.py:1624-1634, GS E950 A1Q3) dat group_by=['year'] khi phieu liet ke NAM da gop thanh 1 khoang va chia_theo rong. Ngoai ra: group_by chi den tu chia_theo cua phieu (ticket_adapter.py:1617-1623); chia_theo rong -> reconcile goi default_dimensions (tool_selector.py:3134) ma rule (5) cua no la 'split by line when line is allowed (H64)' (tool_selector.py:136-161) — khong doc don vi ky o bat ky dau. Do do 'line' o cau 0,3,5,7,10(plan),11 den tu default_dimensions rule (5), khong phai tu phieu (chia_theo=[] da kiem trong json) va khong phai tu boi canh (ctx={} trong probe). He qua: cau 'va' lien hoi thang/quy nhan tong theo line xuyen ca 2 ky — nguoi doc khong thay tung thang/quy nhu H34 doi.

## (4) chia_theo tu phieu + hai luot: phinh va de xuat

Hien trang: (i) Hai cau hai_ky that (2,9) mang chia_theo=[month] trung don vi ky: hai_ky_single_plan (app.py:1604-1627) giu nguyen group_by cho moi luot, nen moi luot 1 thang van chia theo month (thua 1 chieu, moi luot chi co the co 1 nhom thang — khong phinh so dong trong 2 cau nay, nhung neu phieu mang 2 chieu vd [month,line] thi moi luot phinh theo line x month thua). (ii) Van de lon hon da do duoc: tren duong khung that (select dat khung_luot), khoi multi-metric chay truoc nhanh hai luot (app.py:6470 vs 6898; che_do_khung luon 'bat', tool_selector.py:291-293) va ke hoach 1-chi-so roi vao nhanh 1-run (app.py:6595-6608) nen chi chay ky dau — test_e940_c2v3_real_frame.py DAT 28/28 tren goc nay nhung harness cua no khong dat khung_luot (fake select chi tra plan), nen khong thay duoc chan nay; probe nay dat khung_luot nhu select:4686 thi lo ra. (iii) Cau gop 4,8,11: 1 luot x group month (4,8) ra dung 2 dong; group line (11) ra 1 tong.
De xuat (CHI de xuat): (a) uu tien hai_ky truoc khoi multi-metric, hoac plan_metrics tra hai_ky thanh 2 run; (b) hai_ky_single_plan bo chieu chia trung don vi ky (month/quarter/year theo ky cua luot) khoi group_by moi luot, giu cac chieu con lai; (c) cau gop 'so voi' lien: hoac hai luot nhu H61-khong-lien, hoac giu 1 khoang nhung ep group_by=don vi ky — chon 1, ghi GS.


## (5) ko: vi sao 2 cau ra None

Ca 3 cau ko deu doc duoc token thang (_listed_periods tra du 2 cap (2026,7)/(2026,8) va (2026,9)/(2026,6) — da chay), va _parse_time_span doc duoc tung dau khoang (da chay). Ra None o adapter, khong phai kiem_khung/doi_moc:
- Cau 10 (va lien): _stray_value_field tra 'thang_nguyen_van' (gia tri cua no nam nguyen van trong cau hoi) vi kieu khoang khong so huu thang_nguyen_van (ticket_adapter.py:1381-1385, _legacy_thoi_gian) -> thoi_gian=khong_ro. Sau do _period_list_frame=None (khoang khong thuoc ngay_ten/ky_lich, ticket_adapter.py:1079) va _two_period_frames=None (nhanh khoang doi _khoang_compare_ask_back=True, ticket_adapter.py:932-935; cau lien 'va' khong co dau so-sanh) -> khong hai_ky, khong khoang gop -> hoi lai. Cung co che E947-K4 (truong gia-tri thua) nhung o day tren khoang.
- Cau 12 (khong lien): _stray_value_field tra 'nam_nguyen_van' ('2026nyon') -> khong_ro nhu tren; _two_period_frames van None vi _khoang_compare_ask_back (ticket_adapter.py:1007) chi True khi nguyen_van/thang_nguyen_van mang dau so-sanh theo time_expressions.is_compare_gap — phieu ko ghi thang 9 'gwa' thang 6 (gwa = 'va'), dau so-sanh chi co trong CAU HOI, khong co trong truong phieu, ma ham nay khong doc cau hoi -> hai_ky khong dung -> hoi lai.
- Cau 11 khong bi stray (phieu khong mang thang_/nam_ rieng) nen song sot thanh khoang, bi gop + default line nhu muc (2)/(3).
Luu y pham vi: is_compare_gap nam o time_expressions.py (M4 dang so huu vong E962) — sua dau so-sanh ko o do thi 'phai doi M4 E962'.

## De xuat vong sua (1 vong)

Pham vi: (A) app.py: cho hai_ky uu tien truoc khoi multi-metric (hoac bo qua nhanh 1-run khi plan co hai_ky hop le) + hai_ky_single_plan bo chieu trung don vi ky; (B) ticket_adapter.py: _build_args them default theo don vi hoi (thang->month, quy->quarter) cho khoang gop lien khi chia_theo rong (mo rong nhanh A1Q3 nam->nam/thang/quy), va mien stray cho thang_/nam_nguyen_van tren khoang khi _listed_periods doc duoc dung 2 ky trong cac truong do (nhu mien tru A1Q2 cho listed); (C) khung_dao/doi_moc gop va is_compare_gap ko: kieu_thoi_gian.py + time_expressions.py + tool_selector.py dang thuoc M4 E962 -> 'phai doi M4 E962', vong nay khong cham.
Tieu chi: probe 13 phieu nay chay lai: 0,3,7 group=[month], 5 group=[quarter]; 2,9 /analyze 2 luot (2 khoang MES phan biet, count=2 phan); 10 co khoang 07-01..08-31; 12 hai_ky 2 ky; 1,6,11 cho toi khi M4 xong thi ghi ro phu thuoc.
Dot bien bat buoc: (1) doi thu tu uu tien hai_ky/multi-metric ve goc -> cau 2,9 do (ve 1 luot); (2) bo mien stray khoang -> cau 10,12 do (khong_ro lai); (3) bo default don vi -> cau 0,5 do (ve line); (4) bo viec bo chieu trung don vi o single_plan -> test hai_ky voi chia [month,line] do.
FILE SO HUU du kien: Backend/app/app.py, Backend/app/planner/ticket_adapter.py + test moi Backend/tests/test_e966_hai_ky_ung_vien.py (dung lai 13 phieu json, MES gia, dat khung_luot nhu select). KHONG cham time_expressions.py, kieu_thoi_gian.py, tool_selector.py (M4 E962).

## Bang chung cu chay

- Probe chuoi + /analyze (script chay o /tmp/probe_e966.py, log /tmp/e966c.log): CHAIN 13/13 va E2E 13/13 nhat bang chinh (0,3,7: 1 khoang 07-01..08-31; 2,9: chi 1 khoang 06; 4,8,11: 1 khoang 08-01..09-30; 5: MES nhan 07-01..09-30; 1,6,10,12: needs_period=True, 0 khoang).
- test_e940_c2v3_real_frame.py tren goc nay: DAT 28/28 (xac nhan hai luot chay khi khung_luot khong dat — doi chung cho chan multi-metric).
- Debug ko (/tmp/kodbg*.py): _listed_periods/_parse_time_span/_stray_value_field tra nhu muc (5) — da chay.

## Script probe (ban rut gon, chay o /tmp, khong commit)

Xem /tmp/probe_e966.py trong phien: env + stub groq_keys nhu test_e940_c2v3; hom_nay=2026-12-31; moi phieu: leg=to_legacy_obj(ticket, question); kk=kiem_khung({loai_cau,tool,args,missing,khung: leg.khung}, question, {}); dat ts._khung_luot/_thoi_gian_luot = kk; plan=reconcile_with_text({kind:'data',tool,args: leg.args,khung: kk}, question, {}); /analyze voi ts.select tra plan (dong thoi dat khung_luot nhu select:4686), mes_gateway.request gia ghi params va tra dong qty=thang*100, synthesis/llm_router gia. In CHAIN (leg_args, khung hai_ky/thoi_gian, kiem hai_ky, plan hai_ky/args/time_result) va E2E (status, needs_period, cac (from,to,group_by) MES nhan, planner count, chat_text 240 ky tu).

