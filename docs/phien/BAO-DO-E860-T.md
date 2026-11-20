# BAO-DO-E860-T (M3, cum T: thoi gian / serial) — KHOANH, chi doc, 0$

Ngay do: 2026-11-20. Lenh repro (tung bo, tu Backend, timeout 900s/bo):
`python3 tests/<bo>.py` voi stub groq_keys tam (xem muc E). KHONG chay run_all/tang1.

## Luu y goc do (CAN-S2 so 1)

Goi giao cho M3 co goc la snapshot 1 commit `c8535389f730` (muse/M3-TICHHOP, commit ws f3f82c8),
KHONG phai cay gop f7aa8802 ma S2 chay tang 1. Moi ket qua duoi day do tren c8535389.
Snapshot chi co 1 commit nen `git log -S`/blame khong truy duoc commit gay loi: cot nguon ghi
'chua truy (snapshot 1 commit)' cho moi ca, tru cac ca luat moi co ghi ngay trong code.
Phan loai M/P theo dau * cua de: bo co * = do moi tren cay gop (prod c0faee0c xanh);
bo khong * = da do o prod (P) hoac ghim cu (G).

## Bang ket qua

| bo | ca | loai | nguyen nhan file:dong | nguon commit | de xuat |
|---|---|---|---|---|---|
| test_koen_serial_window (13/121 SAI) | 10 ca QS 'window is today' (vi/ko/en, may va khong may, co/khong gio) | G | Ky vong lay window tu chu cau hoi; luat E312/E405: ky chi lay tu khung ve, khong doc chu cau (tool_selector.py:2881 comment E312-TS-S2; _rule_tool_params tool_selector.py:4153-4167, GS E405/E293; dem_serial_plan da xoa GS E516). Ve gia trong test khong co khung thoi_gian nao | chua truy (snapshot 1 commit) | sua ghim test: dung ve co khung thoi_gian; CAN GS chot |
| test_koen_serial_window | (a) fabricated machine keeps stated day | P | Ve CO khung.thoi_gian (ky_lich) nhung reconcile_with_text chon tg chi tu contextvar khung_luot()/thoi_gian_luot() (tool_selector.py:2741-2744), khong doc plan['khung'] (chi _stated_period o :2717-2719 co doc) -> khong co from/to | chua truy | sua code (vong rieng): tg fallback plan['khung']['thoi_gian'] khi contextvar rong |
| test_koen_serial_window | (c) stated time keeps window | P | nhu (a): khung trong_ngay trong plan['khung'] bi bo qua | chua truy | sua code, cung vong voi (a) |
| test_koen_serial_window | (d) no object no period keeps stated day | P | nhu (a) | chua truy | sua code / CAN-S2 neu (d) thuoc nhom G |
| test_b64_5c (2/1123 SAI) | ReDoS '3 September ' x20013 -> 15.724s CPU | P | te.find + te.hieu_thoi_gian (test_b64_5c.py:345-356) cham tren mau ngay ten thang Anh; mau o config/time_expressions.yaml:191-192, doc boi time_expressions.py | chua truy | sua code (vong rieng): giam backtracking mau ngay Anh |
| test_b64_5c | ReDoS 'September 3 ' x20013 -> 15.472s CPU | P | nhu tren (chieu thang-ngay) | chua truy | sua code, cung vong |
| test_b70a_tester2 (1/33 SAI) | R2b chieu ngay LLM them van bi bo (got ['shift','day']) | G | Ghim cu theo hanh vi doc chu cau; 1B.5 bo override bang chu (comment 'retired 1B' ngay trong test_b70a_tester2.py r2); reconcile giu nguyen group_by cua ve, cat toi da 2 (tool_selector.py:3061-3072) nen 'line' bi cat boi gioi han 2, 'day' duoc giu | luat 1B.5 (ghi trong code/test) | sua ghim test R2b theo 1B.5 |
| test_b65_8f_v2 (1/50 check; 9 ca corpus) | 'duoi tao thanh moc' doi loai = 9: '7-9/1-3/10-11 + hom nay(ko) + buoi(ko)' goc CA -> nay NONE | P | time_expressions.py find/hieu_thoi_gian: khung gio kem moc 'hom nay' + buoi tieng Han khong ra khung nao (probe tai lap: 9 ca deu nhom moc) | chua truy | sua code (vong rieng): duong buoi Han + moc hom nay trong time_expressions |
| test_b65_8g (crash, 0 ca chay duoc) | Traceback CalledProcessError git archive 91ea6ae rc=128 | E | test_b65_8g.py:122 chay `git archive 91ea6ae` de nap goc so sanh; commit 91ea6ae khong co trong snapshot rut gon 1 commit | - | DO-DA-BIET tren snapshot rut gon; het khi chay tren cay day du lich su. Tren cay gop S2 thay HONG: CAN-S2 do lai o do |
| test_k3_monthrange_hub* (0/15, DAT o goc nay) | khong ca SAI nao tai lap tren c8535389 | M | Bo co * (do moi tren f7aa8802) nhung DAT 0/15 tren goc goi c8535389 -> loi chi co tren cay gop (dot13/E836), khong nam trong noi dung M3-TICHHOP | chua truy (khong co cay gop tai day) | CAN-S2: truy tren cay day du, file nghi ngo kieu_thoi_gian.py (_ngay_cuoi_thang) / time_expressions.py (_month_range) |
| test_e159_b1* (1/55 SAI) | tw end het_ca -> None (got {'bat_dau':'dau_ca','ket_thuc':'het_ca'}) | G | Ghim E159-B1 (het_ca -> None) bi GS E828 (C) thay the: _window_end giu het_ca la ky hieu cuoi tang 1 (thoi_gian_ghep.py:186-200; khung_tu_args :205-227) | GS E828 (ghi trong code) | sua ghim test theo E828 |
| test_31b_ask_back_keeps_tool* (5/25 SAI) | VI L2 asks back listing 4 machines (got cau hoi may chung, khong liet ke PLASMA-1A..D) | M | dem_serial ket thuc bang HoiLai 'hoi_may' (van ban khung_tra_loi.py:2593) thay vi 'nhieu_may' kem danh sach ung vien (dem_serial_service.py:1478-1490); diem nem hoi_may: :1427 (khong cum doi_tuong), :1535 hoac :1552 — diem chinh xac chua truy (can chay co do dau vet) | chua truy | sua code (vong rieng) duong giai_may dem_serial_service.py:1411-1552; CAN-S2 diem nem |
| test_31b_ask_back_keeps_tool* | EN L2 asks back listing 4 machines | M | nhu VI L2 | chua truy | nhu tren |
| test_31b_ask_back_keeps_tool* | KO L2 asks back listing 4 machines | M | nhu VI L2 | chua truy | nhu tren |
| test_31b_ask_back_keeps_tool* | MAY machine reply counts that machine (got []) | M | He qua cua L2: khong co candidates ghi vao turn record (app.py:5600-5606 chi ghi khi ly_do='nhieu_may') nen tra loi 'Plasma 1B' khong duoc giai quyet thanh may | chua truy | sua code, cung vong L2 |
| test_31b_ask_back_keeps_tool* | MAY machine reply keeps rerun title naming L2 | M | He qua cua L2 (luot hoi lai khong duoc ghi nhu cau hoi lai nhieu_may nen rerun_question khong duoc dat) | chua truy | nhu tren |
| test_e138r3_tham_so (3/44 SAI) | g: san_luong keeps group_by path (got ['work_station','line'], ky vong ['line']) | G | Ghim thoi E151/V4 (loc work_station khoi group_by cong cu khac) bi E158-D-V2 thay the: ticket_adapter giu MOI chieu chia_theo cho cong cu khac danh_muc (ticket_adapter.py:779-794) | E158-D-V2 (ghi trong code) | sua ghim test (g) theo E158-D-V2 |
| test_e138r3_tham_so | g: dem_serial plan unchanged by work_station (got group_by ['work_station']) | G | nhu tren | E158-D-V2 | sua ghim |
| test_e138r3_tham_so | g: loi keeps group_by path (got ['work_station','line']) | G | nhu tren | E158-D-V2 | sua ghim |
| test_32r_v4 (4/360 SAI) | R1 real frame: ko '2025-09 defect' -> got ca nam 2025 (ngay_ten, khung) thay vi thang 9/2025 | P | KT.doi_moc nhanh ky_lich (kieu_thoi_gian.py:2258) / hc.kiem_khung_thoi_gian (hieu_cau.py:1949): khung thang ko bi doc thanh nam | chua truy | sua code (vong rieng) |
| test_32r_v4 | R1 zero silent-wrong (ko) -> sai_lang=1 | P | He qua truc tiep cua ca R1 tren (cung 1 ca sai lang) | chua truy | nhu tren |
| test_32r_v4 | R3 counted span keeps unit word: 'the last 2 weeks' got from 2026-10-08 thay vi 2026-10-07 | P | KT.doi_moc nhanh gan_day (kieu_thoi_gian.py:2258): so_nguyen_van '2 weeks' (so kem don vi) doc lech 1 ngay | chua truy | sua code (vong rieng) |
| test_32r_v4 | R7 rejected frame asks back: 'output since the start of the month' got window tu_moc_den_nay thay vi HoiLai kieu_la | P | hc.kiem_khung_thoi_gian (hieu_cau.py:1949) khong loai khung co moc.nguyen_van 'start of month' bi dien giai (khong khop cau) nen doi_moc giai luon; ky vong E158 ghi trong test_32r_v4.py:476-483 | chua truy | sua code (vong rieng) kiem_khung |

## Tom tat so ca theo loai

- M (do moi cay gop): 5 ca (test_31b x5). Them 1 bo M khong tai lap duoc o goc goi: test_k3_monthrange_hub (0 ca tai day).
- P (do san co tu prod): 8 check / 17 ca con (koen x3, b64_5c x2, b65_8f_v2 1 check = 9 ca corpus, 32r_v4 x4).
- G (ghim cu bi luat moi thay the): 15 ca (koen QS x10 — luat E312/E405/E516; b70a x1 — 1B.5; e159 x1 — GS E828; e138r3 x3 — E158-D-V2).
- E (moi truong): 1 bo (test_b65_8g, git archive thieu commit goc trong snapshot).
- Tong: 30 check SAI tren 9/10 bo; 1 bo DAT (k3); 1 bo crash moi truong (b65_8g).

## Moi truong (E chung)

- Backend/app/ai/groq_keys.py thieu trong snapshot (ls xac nhan). Khong co stub:
  test_31b crash ngay khi import (test_31b.py:35 -> llm_router -> call_llm_online -> groq_keys).
  Da tao stub tam (has_keys=False, chat_* nem loi, GROQ_URL/status/keys_overview/soonest_wait/
  PROVIDER_COUNTS/_is_claude_provider) de chay ca 10 bo; stub da XOA truoc commit, KHONG nam trong patch.
  Ket qua truoc/sau stub cua 31b: crash import -> chay duoc 5/25 SAI (nhu bang).
- Cac bo con lai khong import groq_keys truc tiep; ket qua do voi stub hien dien.

## CAN GS / CAN-S2

1. CAN-S2: goc goi c8535389 != cay gop f7aa8802. K3 xanh o day nhung do o cay gop; b65_8g khong
   chay duoc o day. Hai bo nay can do lai/truy tren cay day du lich su.
2. CAN GS: 10 ca QS cua koen — sua ghim theo luat E312 (ve phai co khung) hay sua code doc lai chu cau?
   De xuat M3: sua ghim (luat E312 da chot nhieu vong).
3. CAN-S2: 31b — diem nem HoiLai hoi_may chinh xac (dem_serial_service :1427/:1535/:1552) can 1 luot
   chay co do dau vet o vong code; ca MAY la he qua, khong tach vong rieng.
4. CAN GS: b70a R2b va e138 (g) va e159 het_ca — 3 ghim cu da co luat moi ghi trong code (1B.5,
   E158-D-V2, E828); de xuat sua ghim tap trung 1 vong test.
