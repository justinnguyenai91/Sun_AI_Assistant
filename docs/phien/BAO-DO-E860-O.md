# BAO-DO-E860-O — Khoanh cum O (ontology / chi so / ngon ngu)

- Goc: e2f2e3299a19 (HEAD c7a59e7, cay gop dot13 f7aa8802 + merge -s ours M4-TICHHOP).
- Ngay chay: 2026-11-20 ~18:30 UTC, tren may 113, `cd Backend && python3 tests/<bo>.py`, tung bo, timeout 900s/bo.
- Moi truong: Python 3.12.3, khong co .venv trong ws. `groq_keys.py` thieu trong snapshot (chua tung commit); stub tam ngoai patch da dung de chay lai 4 bo roi xoa.
- Ket qua truoc stub (9 bo): 1 xanh (mm_variance 24/24), 8 do. Sau stub: bai56_v5 DAT 955/955; bai59 DAT 237/238; g4 van HONG 1/57 (PROMPT chay duoc, chars=12393); bai56 van crash nhu cu.
- Luu y chung: snapshot chi co 1 commit (`git log` = 1, khong shallow) nen `git log -S` / blame khong truy duoc commit gay cho bat ky ca nao — cot nguon commit ghi `chua truy`. Phan loai M/P dua tren danh sach `*` cua S2 (bo co `*` = do moi tren cay gop).
- Tong: 21 muc (19 SAI + 2 crash). Theo loai: **M 3, P 3, E 15**.
- Khong sua code/test/prompt/yaml. Khong chay tang1/run_all. Khong goi MES/DB/LLM that. 0$.

## Bang ket qua

| bo | ca | loai | nguyen nhan file:dong | nguon commit | de xuat |
|---|---|---|---|---|---|
| test_1b_frame_metrics_scope | A6 got ['defect_ppm'] want None | P | `Backend/app/planner/decision_engine.py:402-416`: `_metric_belongs_to_entity('defect_ppm','production')` True vi formula cua defect_ppm phu thuoc `actual_production_qty` (`Backend/app/config/ontology.yaml:1013-1025`, entity defect, formula `(defect_count / actual_production_qty) * 1000000`); template `kpi.defect_ppm.daily` (`Backend/app/config/templates.yaml:642`) provides defect_ppm. Test ghim None voi ly do "no production template provides it" (`Backend/tests/test_1b_frame_metrics_scope.py:14,51`) | chua truy | sua ghim test (vong code rieng, can S2 duyet pin): cap nhat A6 -> `['defect_ppm']` vi metric nay tra loi duoc qua computed template |
| test_multi_metric_ratchet | module has no non-ASCII bytes (no Hangul / Vietnamese in the file at all, comments included) | M | `Backend/app/planner/multi_metric.py:553,556`: dau gach em-dash trong comment GS E439 / SUA-V2 ("exempt — the metric", "period_optional) — needs"); check file-level `Backend/tests/test_multi_metric_ratchet.py:144` dem moi byte non-ASCII ke ca comment | chua truy | sua code (vong code rieng): thay dau gach em-dash bang `-` o 2 dong comment tren |
| test_g4_metric_tool_align | config every known key has a tool -> `['loss_count']` | P (DO-DA-BIET-DOT13) | `_known` = ontology.metrics + khung.chi_so_them (`Backend/tests/test_g4_metric_tool_align.py:123,127`); `loss_count` co trong `Backend/app/config/ontology.yaml:1132` va `Backend/app/config/mo_hinh_mien.yaml:85` nhung khong tool nao trong `Backend/app/config/tools.yaml` khai (grep 0 hit). Comment `Backend/app/planner/hieu_cau.py:2694-2695` noi ontology "chua co loss_count" da loi thoi | da biet DOT13 | ghi DO-DA-BIET, het khi tools.yaml co tool khai `loss_count` |
| test_bai56 | D0 (0 ca) + D8 x5 + D9 x5 + D10 = 12 SAI | E | probe `Backend/tests/_bai56_hanh_vi.py:91` `import httpx` -> `ModuleNotFoundError` vi probe chay bang `python3 -I` (`Backend/tests/test_bai56.py:32,251`, PY=sys.executable; `-I` an user site); httpx 0.27.2 chi co o `~/.local`, khong co .venv trong ws | — | CAN-S2: quyet cach chay probe (lap .venv co httpx, hoac bo `-I` o `chay_probe`) |
| test_bai56 | crash D8b `KeyError: 'chanso_fr'` (`test_bai56.py:308`, dung `kq[...]` truc tiep) | E | he qua cua muc tren: probe loi -> `kq={}` nen thieu moi `chanso_*`. Muc C sau do can `git archive` ban goc `BAI56_GOC=552ba3f3` (`test_bai56.py:33,310`) — commit nay cung vang trong snapshot 1 commit | — | cung CAN-S2 tren |
| test_bai56_v5 | (khong stub: ImportError toan bo; co stub: DAT 955/955, rc=0) | E | `Backend/app/ai/call_llm_online.py:3` `from app.ai import groq_keys` (qua `llm_router.py:17`); groq_keys.py thieu trong snapshot | — | da xong voi stub tam ngoai patch (da xoa); khong can sua |

| test_bai59_chap_nhan | (khong stub: ImportError toan bo; co stub: DAT 237/238) | E | nhu tren (groq_keys thieu) | — | nhu tren |
| test_bai59_chap_nhan | ratchet khong them hang Hangul ngoai nguon chung (>=24 chuoi, 3 file) | P | chuoi Han moi so voi `BASELINE_RATCHET` (`Backend/tests/test_bai59_chap_nhan.py:1197`, bo sung B102C1 o :706): `adapters/scan_count_service.py` 1 chuoi (cau bao thiet bi ko co trong MES), `adapters/views_service.py` 1 chuoi (bao cao IQC), `ai/khung_tra_loi.py` >=22 chuoi (nhan tieng Han: san luong, hop ke, serial, cau mo man hinh...; log dong 260 bi cat ngang) | chua truy | CAN-S2: xac nhan cac chuoi Han moi la du lieu hop le o nguon chung (khung_tra_loi / 2 adapter) roi vong sau bo sung baseline; khong de xuat xoa test |
| test_luoc_do | metric production_date in no chi_so.*.metrics and not unmapped | M | `production_date` co trong `ontology.yaml:846-860` va tool `bien_ban_kiem_tra` khai `metrics: [production_date]` (`tools.yaml:112`), nhung `mo_hinh_mien.yaml` khong chi_so nao map va khong co trong `unmapped` (check36 `Backend/tests/test_luoc_do.py:322`, doc tu ontology.yaml + mo_hinh_mien.yaml:341) | chua truy | CAN-S2: chot chu so huu — them production_date vao chi_so nao, hay vao `unmapped` (no la dimension ngay cua bien ban kiem tra, khong phai metric tinh toan) |
| test_luoc_do | 3.6-2 every metric is in exactly one chi_so.*.metrics or unmapped | M | cung nguyen nhan tren (check tong `test_luoc_do.py:349`) | chua truy | cung CAN-S2 tren |
| test_mhm_p1_tester | git show b10e6904:build_core.py duoc `fatal: invalid object name 'b10e6904'` | E | snapshot 1 commit nen khong co object cu (`Backend/tests/test_mhm_p1_tester.py:36,70-72`, COMMIT_CU=b10e6904) | — | ghi DO-DA-BIET, het khi chay tren cay co lich su day du chua b10e6904 |
| test_mhm_p1_tester | crash `AttributeError: module 'build_core_cu' has no attribute 'KG_TREE'` (`test_mhm_p1_tester.py:79`) | E | he qua muc tren: `git show` that -> ghi file rong -> import module rong, khong co KG_TREE | — | cung DO-DA-BIET tren |
| test_mm_variance | DAT 24/24 | — | — | — | khong co viec |

## Tom tat theo loai

- **M (do moi do cay gop, 3)**: multi_metric_ratchet 1 (em-dash o comment), luoc_do 2 (production_date khong chi_so nao map). Ca 2 bo deu co `*` trong phieu S2.
- **P (do san co tu prod, 3)**: 1b A6 (defect_ppm tra loi duoc qua computed template), g4 loss_count (DO-DA-BIET-DOT13, thieu tool), bai59 ratchet (Hangul moi ngoai baseline).
- **E (moi truong, 15)**: bai56 13 (probe thieu httpx duoi `python3 -I` + crash D8b keo theo), mhm 2 (snapshot 1 commit, thieu b10e6904 + crash KG_TREE keo theo). Ngoai ra 3 bo chi do vi thieu groq_keys truoc stub (bai56_v5, bai59 import, g4 1 ca PROMPT bi bo qua) — da chay lai duoc voi stub tam.

## CAN GS (can chot)

1. **luoc_do**: production_date thuoc chi_so nao, hay vao `unmapped` cua mo_hinh_mien.yaml?
2. **bai59 ratchet**: cac chuoi Han moi o khung_tra_loi.py / scan_count_service.py / views_service.py co phai du lieu hop le o nguon chung khong (de bo sung baseline)?
3. **bai56**: chay probe bang cach nao (.venv co httpx, hay bo `-I`)? Va muc C can ban goc 552ba3f3 — chay tren cay co lich su hay bo qua muc C tren snapshot?

## Len repro

```
cd Backend
python3 tests/test_1b_frame_metrics_scope.py   # HONG 1/12
python3 tests/test_multi_metric_ratchet.py     # HONG 1/367
python3 tests/test_mm_variance.py              # DAT 24/24
python3 tests/test_g4_metric_tool_align.py     # HONG 1/57 (truoc stub: 1 ca PROMPT bi bo qua)
python3 tests/test_bai56.py                    # crash KeyError chanso_fr (probe thieu httpx)
python3 tests/test_bai56_v5.py                 # ImportError groq_keys (khong stub) / DAT 955/955 (co stub)
python3 tests/test_bai59_chap_nhan.py          # ImportError groq_keys (khong stub) / HONG 1/238 (co stub)
python3 tests/test_luoc_do.py                  # HONG 2/24
python3 tests/test_mhm_p1_tester.py            # git show b10e6904 that + crash KG_TREE
```

Stub tam da dung (ngoai patch, da xoa sau khi chay): `Backend/app/ai/groq_keys.py` toi thieu (`GROQ_URL`, `has_keys()->False`, `chat_sync`/`chat_async` raise, `txt=""`, `keys_overview`, `status`, `soonest_wait`) — khong commit, khong co khoa that.
