# BAO-DO-E860-C — Cum C (ngu canh/gateway/ha tang chay)

Goc: `8c873faa714e` (ws commit `f23a300 goc 8c873faa714e`, ban luu 1 commit).
Cach do: chay TUNG BO tu `Backend` bang `/srv/muse/tools/tang1_muse.sh python3 tests/<bo>.py`, timeout 900 s/bo; KHONG chay `run_all`/tang 1, KHONG sua code/test. Moi bo chay 1 lan, tru `test_b102_tester` chay 2 lan (truoc/sau stub groq_keys).

Han che truy vet: ws chi co 1 commit nen `git log -S` / blame khong tim duoc commit gay cu the; cac muc M/P ghi `chua truy (ws 1 commit)` tru khi co bang chung ngoai (BAO-CAO-M2.md).

`groq_keys.py` thieu trong snapshot: da dung stub tam `Backend/app/ai/groq_keys.py` (chi co `GROQ_URL`, `has_keys()->False`, `chat_async`/`chat_sync` nem loi) ngoai patch, XOA truoc commit. Ket qua truoc/sau stub chi ghi o `test_b102_tester` (bo duy nhat bi anh huong ro).

## Ket qua tung bo

| Bo | Ket qua |
|---|---|
| test_b10s2b2e_tester | HONG 1/94 |
| test_b93_tester | crash Phan B (Phan A 0 HONG truoc crash) |
| test_b102_tester | HONG 42/76 (khong stub) -> HONG 1/88 (co stub) |
| test_b106 | HONG 1/671 |
| test_b12_vet_v3 | HONG 1/16 |
| test_b12_vet_v4 | HONG 1/42 |
| test_b12_vet_v11 | HONG 1/16 |
| test_b12_vet_v13 | HONG 1/17 |
| test_bai54_v5 | HONG 1/122 |
| test_bai54_v5b_tester | DAT 0/370 |
| test_run_all | CO LOI 25 loi (toan ca 17) |
| test_tester_b05o | CO LOI 1 loi / 4 ca (ca 5d) |
| test_b65_5_schema_tester5 | HONG 1/102 |

## Bang phan loai (37 dong)

Loai: M = do moi do cay gop; P = do san co tu prod; G = ghim cu / ky vong cu; E = moi truong.

| Bo | Ca | Loai | Nguyen nhan file:dong | Nguon commit | De xuat |
|---|---|---|---|---|---|
| test_b10s2b2e_tester | tra_kho khong group_by | P | `Backend/app/planner/tool_selector.py:1826-1848` khoi `_known_dims` (E158-D-V2) giu `group_by=["shift"]` du `tools.yaml:191` cua tra_kho la `group_by: []` (desc: "khong can group_by") | chua truy (ws 1 commit); base vong SCAN-COUNT cung HONG 1 (BAO-CAO-M2.md:1687) | sua code (vong rieng): `_validate` bo `group_by` khi cong cu co `group_by == []`, hoac CAN-S2 neu E158 co y giu de QueryBuilder chan doan |
| test_b93_tester | Phan B crash: `giai_nen_goc` | E | `Backend/tests/test_b93_tester.py:722` `git archive 02cfdfa` -> `fatal: Not a valid object name 02cfdfa`; `GOC` mac dinh `02cfdfa` (dong 42); clone 1 commit khong co object nay. Phan A chay het, 0 HONG truoc crash | — (moi truong) | ghi DO-DA-BIET: S2 do Phan B o tang 1 noi co du lich su git; khong dat `B93T_GOC` ve HEAD hien tai (se doi nghia so sanh) |
| test_b102_tester | 41 ca probe (A a_truoc_*, B b_nhom_*, H h_*, E e_rong, G g_*, C song song) + 5 dot bien | E | `Backend/tests/_fake_selector.py:16` `from app.ai import groq_keys` -> `ImportError` khi `groq_keys.py` vang; probe tra 0/19 chuoi | — (moi truong) | da xong bang stub tam: voi stub chi con 1 ca duoi; khong can sua code/test |
| test_b102_tester | tao duoc ban 16eff9e (git archive) | E | `Backend/tests/test_b102_tester.py` (probe git archive) — object `16eff9e` khong co trong clone 1 commit, giong loi b93 | — (moi truong) | ghi DO-DA-BIET: S2 do o tang 1 noi co du lich su git |
| test_b106 | C /history messages + preview cung dung _blocks_hien_thi / _chu_hien_thi | G | Chuoi ghim cu khong con khop ma hien tai: test doi `item["response"]["blocks"] = _blocks_hien_thi(m.content, m.response_json, conv.locale)` va `_chu_hien_thi(last_msg[0], last_msg[2], cv.locale)`; thuc te `Backend/app/history.py:125` la `out["blocks"] = _blocks_hien_thi(m.content, m.response_json, locale)` va dong 484-486 dung `_turn_locale(...)`. Hanh vi dung (670 ca chuc nang khac DAT, ca hai cho deu qua 2 ham) | chua truy | sua ghim test (vong rieng): cap nhat 2 chuoi ghim theo ma hien tai |
| test_b12_vet_v3 | app/planner/tool_selector.py giu nguyen 4975 dong -> 5010 | G | `Backend/tests/test_b12_vet_v3.py:94-96` ghim van tay GS E838: tool_selector 4975 dong; thuc te `wc -l` = 5010 (+35). app.py van khop 7837 | chua truy | CAN GS chot van tay moi (5010) roi sua ghim test; khong tu nang van tay |
| test_b12_vet_v4 | app/planner/tool_selector.py giu nguyen 4975 dong -> 5010 | G | Nhu tren (`test_b12_vet_v4.py`, cung ghim E838) | chua truy | CAN GS chot van tay moi (5010) roi sua ghim test |
| test_b12_vet_v11 | app/planner/tool_selector.py giu nguyen 4975 dong -> 5010 | G | Nhu tren (`test_b12_vet_v11.py`, cung ghim E838) | chua truy | CAN GS chot van tay moi (5010) roi sua ghim test |
| test_b12_vet_v13 | app/planner/tool_selector.py giu nguyen 4975 dong -> 5010 | G | Nhu tren (`test_b12_vet_v13.py`, cung ghim E838) | chua truy | CAN GS chot van tay moi (5010) roi sua ghim test |
| test_bai54_v5 | R4 except quanh luot MES de LOI_KHAI_BAO noi len truoc (ngoai le duy nhat: _warm) | M | Do thi goi AST tim 4 diem `except Exception` nuot truoc khi LOI_KHAI_BAO duoc xu ly: `Backend/app/app.py:1261` resolve_shift_for_question_async <- factory_day_start; `Backend/app/adapters/dw_reader.py:1029` truy_vet_serial <- factory_day_start; `Backend/app/adapters/mes_api_adapter.py:158` _dw_day_covered <- warehouse_day_marker; `Backend/app/adapters/dem_serial_service.py:812` giai_khung <- lich_hom_nay | chua truy (ws 1 commit) | sua code (vong rieng): hep except hoac re-raise LOI_KHAI_BAO truoc o 4 diem; neu 4 diem co y nuot thi CAN-S2 ghi ngoai le R4 |
| test_run_all | 17 KHOAN-KO-KHOANG-GIO-KIEM-PHIEU-SUA-V1 (test_ko_khoang_gio_kiem_phieu.py) | M | Bo loc tinh `_co_mau_ket_qua` o `Backend/tests/test_run_all.py:418-438` khong nhan dong in ket qua cua bo nay (xem muc goc chung duoi bang) | chua truy | sua ghim test (vong rieng): mo rong `_co_mau_ket_qua` (giai ma `\u2014`, nhan them dang ti le) — xem muc goc chung |
| test_run_all | 17 RULEONLY-V2 (B66) (test_ruleonly_dem_serial.py) | M | Nhu tren | chua truy | Nhu tren |
| test_run_all | 17 K4-E4 inherited scope (test_k4_e4_inherited_scope.py) | M | Nhu tren | chua truy | Nhu tren |
| test_run_all | 17 DW_KEEP default 1 (test_dw_keep1.py) | M | Nhu tren; dong in cuoi dang noi chuoi `("DAT" if not FAILS else "HONG") + " — %d loi"` nen bo loc khong thay the `%s` duoc | chua truy | Nhu tren |
| test_run_all | 17 Build mes_core UA-KEYS (test_build_core_ua_keys_nhanh.py) | M | Nhu tren | chua truy | Nhu tren |
| test_run_all | 17 GS E435 hotfix /history (test_history_shape_matches_analyze.py) | M | Nhu tren | chua truy | Nhu tren |
| test_run_all | 17 KHOAN-E312-ASKBACK-APP (test_e312_askback_generic.py) | M | Nhu tren | chua truy | Nhu tren |
| test_run_all | 17 KHOAN-E312-TS-S1 (test_e312_ts_s1.py) | M | Nhu tren; dong in dung `\u2014` (escape trong ma nguon) thay cho ky tu em dash nen regex `_SCORE_RES` khong khop o muc tinh | chua truy | Nhu tren |
| test_run_all | 17 KHOAN-E312-TS-S2 (test_e312_ts_s2.py) | M | Nhu tren | chua truy | Nhu tren |
| test_run_all | 17 KHOAN-E312-SEMRES-APP (test_e312_semres_app.py) | M | Nhu tren | chua truy | Nhu tren |
| test_run_all | 17 KHOAN-E622-V2 scan_count (test_e622_scan_count_no_grouping.py) | M | Nhu tren | chua truy | Nhu tren |
| test_run_all | 17 KHOAN-E622-B (test_e622_serial_pending_wiring.py) | M | Nhu tren | chua truy | Nhu tren |

| test_run_all | 17 E312-XOA (test_e312_de_xoa.py) | M | Nhu tren | chua truy | Nhu tren |
| test_run_all | 17 E312/E554 hoi_sau (test_e312_ts_hoisau_ticket.py) | M | Nhu tren | chua truy | Nhu tren |
| test_run_all | 17 K3 monthrange hub (test_k3_monthrange_hub.py) | M | Nhu tren; dong in cuoi `print("test_k3_monthrange_hub: %d/%d failed" ...)` khong co dang ti le `_score` nhan | chua truy | Nhu tren |
| test_run_all | 17 KHOAN-E655 groq_keys fallback (test_groq_keys_fallback.py) | M | Nhu tren; dong in `print("%s \u2014 %d loi / %d ca" % ("DAT" ... "HONG", ...))` — luc chay ra em dash that nen `_score` doc duoc, nhung bo loc tinh thay `\u2014` tho nen khong khop | chua truy | Nhu tren |
| test_run_all | 17 E659 khung gio mo (test_e659_khung_gio_mo_khoanh.py) | M | Nhu tren | chua truy | Nhu tren |
| test_run_all | 17 E624 gan tay phieu (test_e624_gan_tay_phieu.py) | M | Nhu tren | chua truy | Nhu tren |
| test_run_all | 17 KHOAN-GAN-DAY-PHU-LUC (test_gan_day_lich.py) | M | Nhu tren | chua truy | Nhu tren |
| test_run_all | 17 KHOAN-MM-VARIANCE-V1 (test_mm_variance.py) | M | Nhu tren; dong in cuoi `%d/%d DAT` khong co hau to `ca dung` nen regex ti le khong nhan | chua truy | Nhu tren |
| test_run_all | 17 KHOAN-MM-TRAN5-V3 (test_mm_tool_from_frame.py) | M | Nhu tren | chua truy | Nhu tren |
| test_run_all | 17 KHOAN-KO-MA-LATIN-LOP-CHAN-SUA (test_ko_ma_latin_lop_chan.py) | M | Nhu tren | chua truy | Nhu tren |
| test_run_all | 17 KHOAN-DANHMUC-TEN (test_g3_catalog_named.py) | M | Nhu tren | chua truy | Nhu tren |
| test_run_all | 17 KHOAN-LOC-CHUA-KIEM (test_g3_unchecked_filter.py) | M | Nhu tren | chua truy | Nhu tren |
| test_run_all | 17 KHOAN-LOC-CHUA-KIEM V2 (test_wh_unchecked_local_filter.py) | M | Nhu tren | chua truy | Nhu tren |
| test_tester_b05o | 5d chi 2 dong SAI (khong lam hong ca khac) | M | Cung goc ca 17: ca 5d chay `test_run_all.py` that voi 3 bo gia, cho doi dung 2 dong SAI (GIA thieu, GIA sai) nhung nhan 27 dong (25 bo that o tren + 2 bo gia). `Backend/tests/test_tester_b05o.py:58-60` | chua truy | Cung de xuat voi ca 17 (sua `_co_mau_ket_qua`); khong sua test_tester_b05o |
| test_b65_5_schema_tester5 | E dot bien 'tro tu: bo nhanh tro_tu_han': moc khong duy nhat (2) | M | Moc dot bien `    phai = r"(?=%s(?!\\w))" % tro if tro else phai` xuat hien 2 lan trong `Backend/app/planner/hieu_cau.py`: dong 377 (nhanh cum 2 ky tu Hangul, `tro = _tro_tu_han(...)`) va dong 392 (nhanh E158-B102, `tro = tro_tu_han_nhom()`). Test doi moc duy nhat (`test_b65_5_schema_tester5.py:258,276-278`) nen dot bien khong ap duoc; 12/13 dot bien khac bat duoc, NEN 0 | chua truy (ws 1 commit); nhanh 392 mang nhan E158-B102 | sua ghim test (vong rieng): lam moc duy nhat bang cach kem dong ke tren (vd ca cum `tro = _tro_tu_han(...)` + dong phai) de chi bo nhanh cum 2 ky tu; hai nhanh loai tru nhau (`if/elif`) nen bo mot nhanh van bi ca H bat |

### Goc chung cua 25 ca 17 (+ 5d)

Ca 17 (`test_run_all.py:406-477`) kiem TINH tren ma nguon: moi bo UNIT phai co dong in ma `_co_mau_ket_qua` chap nhan (doi `%s` thanh DAT/CO LOI/HONG roi `_score` phai ra duoc ca "0 lỗi" lan "2 lỗi", hoac ti le `n/n`). 25 bo tren that bai vi: (a) dong in dung `\u2014` dang escape trong ma nguon (luc chay moi thanh em dash) nen regex `_SCORE_RES` (`run_all.py:2399-2408`, doi ky tu `—`/`-` that) khong khop o muc tinh; (b) dong in dang noi chuoi thay vi `%s` (vd `test_dw_keep1.py`); (c) dang ti le la (`%d/%d DAT`, `%d/%d failed`) khong co hau to `ca dung`. Output luc chay cua cac bo nay VAN duoc `_score` doc dung (vd `test_groq_keys_fallback.py` in `DAT — 0 loi / ...` that), nen day la loi cua bo loc tinh, khong phai loi hanh vi cua 25 bo. De xuat duy nhat: sua `_co_mau_ket_qua` o `test_run_all.py` (giai ma escape `\uXXXX` truoc khi so regex, nhan them dang ti le `%d/%d DAT|failed`); phuong an doi lai la chuan hoa dong in cuoi cua 25 bo — de S2 chon neu GS muon giu bo loc chat.

## Tong: so ca theo loai

- M: 28 (R4 bai54_v5: 1; ca 17 test_run_all: 25; 5d b05o: 1; dot bien b65s5: 1)
- P: 1 (tra_kho group_by b10s2b2e)
- G: 5 (string-match b106: 1; van tay 4975->5010 o 4 bo b12_vet: 4)
- E: 3 (git archive b93 02cfdfa; git archive b102 16eff9e; 41 ca probe + 5 dot bien b102 — da het nho stub groq_keys tam, chi con ca git archive)
- Tong dong bang phan loai: 37. Khong de xuat xoa test o ca nao.

## CAN GS

1. Van tay tool_selector 4975 -> 5010 dong (GS E838): chot so moi truoc khi sua ghim 4 bo b12_vet.
2. Ca 17: chot huong sua — mo rong `_co_mau_ket_qua` (de xuat) hay chuan hoa dong in cua 25 bo.
3. R4 bai54_v5: 4 diem except co phai co y nuot loi khai bao khong, hay sua code hep except; neu co y thi ghi ngoai le R4.
4. b10s2b2e tra_kho group_by: xac nhan tren prod co do san khong (P theo bang chung base vong SCAN-COUNT); neu that ra la M thi chuyen sang sua code `_validate`.

## Lenh repro

```
cd Backend && /srv/muse/tools/tang1_muse.sh python3 tests/test_b10s2b2e_tester.py   # HONG 1/94
cd Backend && /srv/muse/tools/tang1_muse.sh python3 tests/test_b93_tester.py        # crash git archive 02cfdfa
cd Backend && /srv/muse/tools/tang1_muse.sh python3 tests/test_b102_tester.py       # can stub groq_keys tam moi chay du probe
cd Backend && /srv/muse/tools/tang1_muse.sh python3 tests/test_b106.py              # HONG 1/671
cd Backend && /srv/muse/tools/tang1_muse.sh python3 tests/test_b12_vet_v3.py        # HONG 1/16 (v4/v11/v13 tuong tu)
cd Backend && /srv/muse/tools/tang1_muse.sh python3 tests/test_bai54_v5.py          # HONG 1/122 (R4)
cd Backend && /srv/muse/tools/tang1_muse.sh python3 tests/test_bai54_v5b_tester.py  # DAT 0/370
cd Backend && /srv/muse/tools/tang1_muse.sh python3 tests/test_run_all.py           # CO LOI 25 loi (ca 17)
cd Backend && /srv/muse/tools/tang1_muse.sh python3 tests/test_tester_b05o.py       # CO LOI 1 loi / 4 ca (5d)
cd Backend && /srv/muse/tools/tang1_muse.sh python3 tests/test_b65_5_schema_tester5.py  # HONG 1/102
```

Tien: 0$. Khong goi MES/DB/LLM that. Stub groq_keys tam da xoa truoc commit (xem XONG.txt).


