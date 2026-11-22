# BAO DO SAN CO — E956 (GS E956 (4))

Goc 6386af57f4b8 (muse/M1-TICHHOP, snapshot 1 commit); prod c7350e97 (deploy-20261121-1048). Chay 2026-11-21 UTC, moi bo timeout 600s (`cd Backend && python3 tests/<bo>`). Chi do, khong sua `app/` hay `tests/`.

Moi truong: `groq_keys.py` vang trong snapshot nen dung stub tam (has_keys False, chat_* nem loi), KHONG commit; khong bo nao do CHI vi thieu file nay. Khong bo nao can docker/`_fact_base` (chi chu thich o `test_bai54_v7.py:148`, `test_b106_tester.py:15,41`).

Ket qua: 46 bo — 32 DAT, 14 HONG (13 do + 1 timeout). Them smoke `test_31a_empty_hour_mark.py` DAT 0/8 (chay rieng).

## DAT (32 bo)

| bo | prod (dong cuoi) |
|---|---|
| test_31a_day_part_unreadable.py | DAT 0/46 |
| test_31a_hour_ahead.py | DAT 0/23 |
| test_31a_joined_period_phrase.py | DAT 0/11 |
| test_31c_station_not_found.py | DAT 0/128 |
| test_bai54_v5b_tester.py | DAT 0/370 |
| test_bai54_v7.py | DAT 0/117 |
| test_bai54_v7_tester.py | DAT 0/19 |
| test_bai54_v7_chap_nhan.py | DAT 0/22 |
| test_bai54_v7_host_tester.py | DAT 0/12 |
| test_1b4_turn_record.py | DAT 0/26 |
| test_b102b_tester.py | DAT 0/33 |
| test_b106.py | Passed: 671/671 |
| test_b106_tester3.py | DAT 0/2420 |
| test_e201_5_ask_back_slot.py | DAT 0/13 |
| test_e201_5b_ask_back_period.py | DAT 0/19 |
| test_e201_ask_back_context.py | DAT 0/24 |
| test_e201_future_hour.py | DAT 0/23 |
| test_e201_shift_frame.py | DAT 0/32 |
| test_e201_station_suggest.py | DAT 0/47 |
| test_source_block_b54a1_integration.py | DAT 0 loi |
| test_b09e_kho_nguon.py | DAT 0/314 |
| test_scrub_b54s.py | DAT 0 loi |
| test_khoan_nhom1.py | DAT 0/44 |
| test_b110_chap_nhan.py | DAT 0/1904 |
| test_b110_them.py | DAT 0/22 |
| test_b110_v3b.py | DAT 0/7 |
| test_b65_2b_l1.py | DAT 0/80 |
| test_b65_2b_l1_tester.py | DAT 0/44 |
| test_b65_2b_l1b_tester.py | DAT 0/155 |
| test_b65_2b_l2.py | DAT 0/218 |
| test_b65_2b_l2_tester.py | DAT 0/365 |
| test_b65_2b_l2_tester2.py | DAT 0/11241 |

## HONG (14 bo)

| bo | prod (dong cuoi) | loai | file:line loi dau | de xuat |
|---|---|---|---|---|
| test_bai54_v7_luat_tester.py | rc=124 timeout 600s, log 0 byte | (e) | test_bai54_v7_luat_tester.py:119-120,158 | Loai khoi run_all 600s; chay rieng budget lon hon / chia nho dot bien. Luat van xanh (test_bai54_v7.py DAT 0/117). |
| test_b102b.py | HONG 1/219 | (a) | test_b102b.py:213 | Chay tren clone du lich su hoac dat B102B_GOC = commit co san (git archive 04530792 vang). |
| test_b102b_v2.py | HONG 1/26 | (a) | test_b102b_v2.py:162 | Nhu tren (B102B_V2_GOC, git archive 61f4bd48 vang). |
| test_b102b_chu_phien_e2e.py | HONG 24 sai | (d) | test_b102b_chu_phien_e2e.py:214-219 | Sua test: fake bo chon dung cua 'one brain' (hien route_llm tra 'TRA LOI GIA', dinh_tuyen None, moi luot ve clarify, 0 MES, khong khoa chu; kiem tra dot bien do vo nghia khi chu=None san). |
| test_b106_tester.py | HONG 1/2992 | (a) | test_b106_tester.py:497 | Chay tren clone du (git show 1bf3ef3 vang). |
| test_b106_tester2.py | HONG 1/1438 | (a) | test_b106_tester2.py:678-680 | Nhu tren (git show 55c7489 vang). |
| test_b93_tester.py | rc=1, tar crash | (a) | test_b93_tester.py:722 | Nhu tren (git archive 02cfdfa vang -> tar nhan khong phai archive). |
| test_hieu_cau_thoi_gian.py | HONG 1/24 | (c) B | test_hieu_cau_thoi_gian.py:266 | Lane code: can khop cua so '3 thang gan day' giua reconcile (08-23..11-21, 90 ngay) va doi_moc truc tiep (08-22..11-21). |
| test_b64_5_tester.py | HONG 2/836 | (b)+(d) | test_b64_5_tester.py:206,447-448 | (b) chay lai trong gio VN ban ngay (today_vn 11-22 vs resolver 11-21, lech mui gio); (d) sua test: ghi cau-cho cho_ky da bi bo o 1B.5 p3 (app/app.py:1444), luot 2 van chay dung. |
| test_b65_8_l2_tester2.py | HONG 3/114 | (c) A | test_b65_8_l2_tester2.py:162 | Lane code: 'nam A va B' chi giu nam dau, bo lang nam sau -> tra thieu du lieu lang le. |
| test_b65_8_l2_tester3.py | HONG 6/66 | (c) A | test_b65_8_l2_tester3.py:49,92,94 | Lane code: 'hom qua + khung gio' tra ca ngay; chuoi 3 moc nuot '11h'; 'toi' khong dau -> 07-09 thay vi hoi lai/19-21. |
| test_bai59_dong_e2e.py | E2E-DONG DAT=6 SAI=5 | (c) B | test_bai59_dong_e2e.py:195 | Lane code: LLM hong -> tra llm_busy cho moi cau thay vi du phong tu khoa ve material_coverage (5 cau Han ve vat tu). |
| test_b93c.py | HONG 2/314 | (a) | test_b93c.py:134; tests/_fake_selector.py:16 | Sua probe: chay voi cwd=Backend (import app) + clone du (15fb58b vang). |
| test_b93c_tester.py | HONG 1/1356 | (a) | test_b93c_tester.py:635 | Chay tren clone du (git archive 16eff9e vang). |

## Ghi chu

- `test_b106.py`: log chi co WARNING, dong cuoi `Passed: 671/671` nen tinh DAT.
- `test_b93c_tester.py`: 1 loi duy nhat la git archive; cac dong GHI NHAN / HANH VI trang 2 HTML chi la ghi nhan, khong phai loi.
- `test_bai54_v7_luat_tester.py`: chay trong (timeout 900) dai hon timeout ngoai (600) va quet dot bien bang cach chay lai toan bo `test_bai54_v7.py` moi dot bien (3 luong song song) nen khong the xong trong 600s.

## CAN-S2

1. Chot luat '3 thang gan day': 90 ngay hay 3 thang lich (hieu_cau)?
2. 'nam A va B' / 'hom qua + khung gio' co mo lane code (c) A khong?
3. `test_b102b_chu_phien_e2e`: sua fake theo one-brain hay khoi phuc duong selector cu?
