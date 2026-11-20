# BAO-KHOANH-E842 — G4: loss_count + group_by dem_serial (M4, KHOANH, khong sua code)

Goc: snapshot 1 commit `995bc50` (goc f7971661dfdd). Repo ws chi co 1 commit nen
`git log -S/-L` khong tim duoc commit them/xoa nao truoc do; cac commit prod
`5a134879`, `c0faee0c`, dot13 `6a5f4eea` deu khong co trong repo (`fatal: Not a
valid object name`) -> muc (i) cua ca B ghi `khong kiem duoc` theo de.

## Bang truoc (tai hien, test le, python3, stub groq_keys tam — xem cuoi)

`cd Backend && python3 tests/test_g4_metric_tool_align.py` -> **HONG 2/57**:

- A: `config every known key has a tool` -> thieu `['loss_count']`.
- B: `align san_luong+so_serial -> dem_serial, group_by dropped` -> thuc te
  `{'tool': 'dem_serial', 'entity': 'serial_count', 'args': {'group_by': ['line']}}`.

## Ca A — loss_count: metric that, tool khong nhan

### (i) Ai them loss_count vao ontology / mo_hinh_mien?

- `Backend/app/config/ontology.yaml:1131-1143`: `loss_count` — "Count of loss
events", `entity: loss_time`, synonyms `so lan dung / so lan dung / loss count /
number of stops / stop count`, `unit: count`, `rollup: count`.
- `Backend/app/config/mo_hinh_mien.yaml:82-87` (`dung_may_dung_line`):
  `metrics: [loss_minutes, loss_count, downtime_hours]`, `nguon: fact_loss_time / API`.
- `git log -S loss_count` (ca repo va 2 file config) chi tra `995bc50 goc
  f7971661dfdd` — snapshot 1 commit nen **khong xac dinh duoc commit them**, va
  `docs/phien/GS-QUYET-0411.md` khong co chuoi `loss_count` nao (grep 0 ket qua);
  `E838` cung chi xuat hien trong `docs/phien/DE-E842-M4-KHOANH-G4.txt:1`
  (chinh phieu nay), khong co trong GS-QUYET-0411. -> **CAN GS**: xac nhan nguon
  goc/duyet cua loss_count neu can truy vet ngoai snapshot.

### (ii) Tool hien co nao tra duoc 'so lan dung / loss'?

- `dung_may` (`Backend/app/config/tools.yaml:65-70`): `entity: loss_time`,
  `metrics: [loss_minutes, downtime_hours]` — **thieu loss_count**, NHUNG `desc`
  (d68) noi "so lan dung" va `contract` (d69) noi "returns loss minutes,
  downtime hours **and the number of stops**". Desc/contract tu mo ta dung
  loss_count nhung danh sach metrics khong khai.
- Service tra loss_count THAT: `Backend/app/adapters/oee_service.py:1211`
  (`_view_loss_line`: `"loss_count": cnt.get(k, 0)`, `cnt[k] += r.get("count", 1)`
  tren `data["line_loss"]`, comment d1199-1200: ban ghi kho = nhom da gop, `count`
  = so doan that; ban ghi API = 1 doan) va `:1253` (`_view_loss_machine`:
  `"loss_count": cnt[k]`). Day la so doan loss, khong phai so phut.
- Cac noi khac doc loss_count nhu field that: `Backend/app/ai/chi_ra_top.py:374,
  389` (map `loss_count`); `Backend/app/columns.py:136` (nhan "So lan dung");
  `Backend/app/ai/phep_tinh.py:40` (don vi "lan"); DW `test_dw_month_b09d3.py:
  316-319` (loss_count = 3 doan that). Fixture chat-that `:2225` tong ket
  `loss_count = 62` cung di kem `loss_minutes`.
- He qua hien tai: khong tool nao khai loss_count nen `_tool_for_metric`
  (multi_metric, chon theo tools.yaml) tra `None` nhu key la (`test_g4...:95`);
  `_align` khong chuyen frame `[loss_count]` sang tool nao. Rieng `hieu_cau.py:
  2694-2703` co ngoai le giu loss_count cho tool `dung_may` (comment noi
  "ontology metrics has no loss_count entry yet (CAN-S2...)" — **comment da loi
  thoi**: ontology hien CO entry o :1132; ngoai le van can vi tools.yaml chua
  khai, khong phai vi ontology thieu).
### (iii) Phuong an

| # | Phuong an | He qua |
|---|-----------|--------|
| P1 | Them `loss_count` vao `metrics` cua `dung_may` trong tools.yaml (1 dong) | Khop ontology (:1132, entity loss_time) + mo_hinh_mien (:85) + desc/contract dung_may + rows service tra ve. `_align` se chuyen frame loss_count sang dung_may; `_tool_for_metric(loss_count)` -> dung_may. Cau nguoi dung doi: "may nao dung nhieu lan nhat", "so lan dung" (chi_ra_top da doc loss_count). Test doi: G4 ca A DAT; cac bo doc tools.yaml metrics can guard lai (prompt tool lines giau metrics — test :135 — nen prompt khong doi). Can GS duyet vi tools.yaml la hop dong prompt. |
| P2 | Bo `loss_count` khoi ontology metrics + nhom mo_hinh_mien | Gay hong cau that "so lan dung / dung nhieu lan nhat"; chi_ra_top, hieu_cau:2694-2703, DW test_b09d3, columns.py:136 mat co so; fixture chat-that :2225 vo nghia. Khong de xuat. |
| P3 | Ghim ngoai le trong test G4 (cho phep loss_count khong co tool) | Gia dau vet thuong: metric that van khong co duong route (plan_metrics/_tool_for_metric van None); cau "so lan dung" van khong duoc dap qua multi_metric. Khong de xuat. |

**DE XUAT: P1.** Ly do: moi lop tru tools.yaml deu dong y loss_count thuoc
`dung_may`/`loss_time` va service da tra field nay; chi danh sach metrics trong
tools.yaml lech. **CAN GS** (tools.yaml la hop dong prompt; vong SUA moi sua).

## Ca B — group_by line giu lai khi switch sang dem_serial

### (i) Hanh vi tren prod 5a134879 / c0faee0c?

**Khong kiem duoc**: 2 commit khong co trong repo ws (chi co `995bc50`, 1 commit).

### (ii) Dong code nao giu group_by?

- `Backend/app/planner/tool_selector.py:3518-3568` `_align_tool_with_frame_metrics`:
  docstring `:3526-3527` noi "A switch also drops group_by dimensions the new
  tool does not allow", NHUNG code `:3557-3566` (nhan **E158-D-V2**) lam nguoc:
  giu dimension neu thuoc `allowed` CUA TOOL MOI **hoac** thuoc `_known` (hop
  group_by cua MOI tool + `processType`/`process`). `line` thuoc `_known` (nhieu
  tool cho line) nen duoc giu du `dem_serial` co `allowed = []`.
- Cung luat ap dung o `_validate`, `:1818-1840` (E158-D-V2): "a dimension the user
  asked for but this tool does not offer must reach QueryBuilder (its diagnose
  decides unsupported, B105), not be silently dropped here: keep every dimension
  of the known vocabulary". Thu tu trong `select()`: validate -> align ->
  `_rule_tool_params` (test :202-207 kiem tra wiring nay).
- Lich su commit cua E158-D-V2 cung khong truy duoc (`git log -S E158-D-V2`
  chi tra `995bc50`).

### (iii) group_by line voi dem_serial dung hay sai theo contract?

- `tools.yaml:175-184` (`dem_serial`): `entity: serial_count`,
  `metrics: [so_serial, so_luot_quet, actual_production_qty]`, **`group_by: []`**,
  `requires_one: [may]`, contract: "count of serials recorded for **one machine
  or station** in a time window". Vay `group_by: [line]` **sai theo contract**:
  dem_serial khong tach theo line.
- Nhung giu lai khong lam sai ket qua hien thi: `dem_serial_service.chay`
  (`:1567`) nhan `args` nhung toan file service chi nhac `group_by` 1 lan o
  comment `:1360` (`giai_may`: "A whole-factory / group_by-line ticket is decided
  upstream (_validate, H64) ... it reaches this point with no phrases and no
  machine word, so it asks back exactly as before" — HoiLai `hoi_may`). Service
  khong doc `group_by`, khong tach theo line; cau "theo tung line" + dem_serial
  di vao hoi-lai may chu khong ra bang theo line. `group_by` giu lai la chieu
  chet trong plan, khong phai chieu duoc ho tro.
- Ket luan: **test cu ky vong doi co chu dich, app giu dung luat E158-D-V2**.
  Test (`test_g4...:75-76`, ten ca "group_by dropped") va docstring `_align`
  `:3526-3527` cung mo ta hanh vi cu (bo), trong khi ca `_validate` lan `_align`
  deu co tinh giu chieu known de QueryBuilder diagnose (B105) phan unsupported
  thay vi lang le bo chieu nguoi dung hoi. Neu `_align` bo thi luat E158-D-V2 o
  `_validate` (chay truoc) bi dao nguoc ngay sau do — pipeline mau thuan.
### Phuong an

| # | Phuong an | He qua |
|---|-----------|--------|
| Q1 | Sua test G4: ky vong giu `group_by: ['line']` khi switch sang dem_serial + sua docstring `_align` :3526-3527 theo luat E158-D-V2 | Khop hanh vi co tinh hien tai o ca 2 cua; khong doi duong chay that (service van bo qua group_by, hoi-lai may nhu H64). Test doi: chi test G4 ca B. **CAN GS** (doi ky vong test). |
| Q2 | Sua app: `_align` (va `_validate`) bo moi chieu tool moi khong cho phep | Khoi phuc dung docstring/test cu, nhung pha luat E158-D-V2 (mat co hoi QueryBuilder diagnose B105; chieu nguoi dung hoi bi lang le bo o ca 2 cua); pham vi rong hon ca B (doi `_validate` anh huong moi tool). Can GS quyet co bo E158-D-V2 khong. |
| Q3 | Them `group_by: [line]` cho dem_serial trong tools.yaml | SAI: noi doi LLM rang dem_serial tach theo line trong khi contract "MOT may/tram" va service khong co tach line; cau "theo tung line" se duoc tra loi nhu the co bang theo line. Khong de xuat. |

**DE XUAT: Q1.** Ly do: giu group_by la hanh vi co tinh, nhat quan o 2 cua
(validate + align), co co che ha nguon (QueryBuilder diagnose B105; service
hoi-lai may H64); chi test + docstring la loi thoi so voi luat E158-D-V2.
**CAN GS** (doi ky vong test + docstring).

## Ket qua

| Ca | Nguyen nhan | Commit | Phuong an | De xuat |
|----|-------------|--------|-----------|---------|
| A loss_count | tools.yaml `dung_may.metrics` thieu loss_count; moi lop khac (ontology:1132, mo_hinh_mien:85, desc/contract tools.yaml:68-69, oee_service:1211/1253) deu co | Khong xac dinh (snapshot 1 commit 995bc50; GS-QUYET-0411 khong co loss_count/E838) | P1 them loss_count vao dung_may.metrics; P2 bo khoi ontology; P3 ghim ngoai le test | **P1 — CAN GS** |
| B group_by | `_align` :3557-3566 + `_validate` :1818-1840 (E158-D-V2) co tinh giu chieu known (`line`) de QueryBuilder diagnose; trai test :75-76 + docstring :3526-3527 | Khong kiem duoc (prod 5a134879/c0faee0c khong co trong repo) | Q1 sua test + docstring theo luat; Q2 sua app bo chieu; Q3 them group_by cho dem_serial | **Q1 — CAN GS** |

## Ghi chu mo truong

- `Backend/app/ai/groq_keys.py` thieu trong snapshot (untracked): stub tam tu
  viet (GROQ_URL/has_keys/chat_async/chat_sync/soonest_wait, khong key that),
  chi de chay test le, **khong commit**, da xoa sau khi do.
- Khong sua file nao trong Backend/; khong chay tang1/run_all; khong goi MES/DB/LLM.



## V2 (20/11, vong tiep theo de-bai) — VIEC 1 lam + VIEC 2 duong that

### VIEC 1 (test-only, da lam)

- `Backend/tests/test_g4_metric_tool_align.py:74-79`: doi ten ca thanh
  "align san_luong+so_serial -> dem_serial, group_by kept ['line']",
  ky vong moi `tool == 'dem_serial'`, `entity == 'serial_count'`,
  `args.group_by == ['line']`; comment "GS E838(3)/E842: aa580c13
  (E158-M3-D-V2, B105)". Khong xoa ca nao. Docstring app `_align`
  `:3526-3527` KHONG sua theo de (chi ghi CAN-S2 duoi day neu lech).
- Do lai: `cd Backend && python3 tests/test_g4_metric_tool_align.py`
  -> **HONG 1/57** (chi con ca A `loss_count`), dung ky vong de-bai.
- Dot bien (tam cho `_align` bo group_by -> ca B do lai; khoi phuc bang
  `git checkout`): **HONG 2/57** (ca B do lai + ca A), khoi phuc xong
  lai **HONG 1/57**; `git diff --stat` chi con 1 file test.

### VIEC 2 (KHOANH) — duong that phieu dem_serial + group_by ['line']

Duong di: `tool_selector.select()` (validate -> `_align` :3557-3566 giu
`group_by: ['line']`) -> `app.py:5515` re `dem_serial` thang toi
`_dss.chay({...args nhu cu...})` (`:5553-5555`, khong loc group_by)
-> `dem_serial_service.chay` (`:1567`). `chay` KHONG doc
`args.group_by` (grep: toan file chi nhac `group_by` o comment
`:1360`); `dem()` (`:949`) chi tach theo `line_windows` tu
`khung_sang.per_line` (cua so ca theo line), khong phai group_by.

Chay bang ham THAT, du lieu gia lap (stub token + `_fetch_all` tra 5
scan: L1 = S1, S2; L2 = S3, S4, S5; khong goi MES that), probe
`/tmp/probe_e842.py` (ngoai repo, khong commit):

- (A) Phieu nhu cau that "theo tung line", khong co may
  (`khung` khong co `doi_tuong`): `giai_may` THAT (`:1349-1365`,
  khong co phrase -> `HoiLai('hoi_may')` ngay, 0 luot MES) ->
  `chay` nem `HoiLai ly_do=hoi_may ma=ds_hoi_may`; `app.py:5562-5564`
  tra cau hoi-lai may. Khong co tong, khong co cau B105. Day la
  nhan H64 ma V1 da ghi — nhung CHI dung khi chua ro may.
- (B) May da ro (stub `giai_may` -> TMS-029-0001, process P1) +
  `group_by: ['line']`: `chay` THAT tra **1 dong TONG im lang**:
  `rows=[{'may': 'TMS-029-0001', ..., 'so_serial': 5, ...}]`
  (L1=2 + L2=3 gop lai), `chat_text` chi noi "Co **5** serial ...
  tren may **Air Leak Test 1 (TMS-029-0001)** ...", khong tach theo
  line, khong mot chu nao noi "chua tach theo line".

Ket luan VIEC 2 — **(a) tra TONG im lang** (khi may da ro):
`group_by: ['line']` duoc giu qua validate + align, roi chet lang
trong `chay`. Ly do B105 khong cuu duoc phieu nay: `dem_serial` di
duong rieng o `app.py:5515`, khong qua `planner.execute` /
`QueryBuilder`; `diagnose()` chi duoc goi trong
`query_builder.py:198` khi khong co template, va `mismatch` chi
duoc doc o `app.py:6536` trong nhanh `MesChuaCoApi` (phieu khong
route) — phieu dem_serial co route nen khong bao gio vao do.
`adapters/errors.py:91` (`MesChuaCoApi.__init__`, truong `mismatch`)
chi la noi mang ly do, khong phai noi sinh cau cho phieu nay.

**CAN GS (a):** phieu dem_serial + group_by ['line'] khi may da ro
tra tong im lang thay vi noi ro "chua tach theo line". Lua chon
thuoc GS (vi du: service tu choi chieu khong ho tro bang cau B105
truoc khi dem; hoac QueryBuilder diagnose cho ca dem_serial; hoac
chap nhan tong im lang). Vong nay KHONG sua code theo de.

**CAN-S2 (docstring lech):** docstring `_align` `:3526-3527` van noi
"A switch also drops group_by dimensions the new tool does not
allow" trong khi code `:3557-3566` giu chieu known (E158-D-V2).
De V2 cam sua docstring app — ghi lai day de S2 quyet o vong SUA.

### Bang KET QUA (V2)

| Ca | Cu (20/11 22:5x, dot13 6a5f4eea) | Moi (V2) | Nguon + muc VIEC 2 |
|----|-------------------------------|----------|--------------------|
| A loss_count | HONG (thieu tool) | HONG (khong doi; P1 CAN GS tu V1) | `test_g4...:124`; `tools.yaml dung_may.metrics` chua co — VONG NAY KHONG DUNG ca A |
| B group_by | HONG (ky vong bo) | DAT (ky vong giu `['line']`) | VIEC 1: `test_g4...:74-79`; VIEC 2: duong that `tool_selector.py:3557-3566` -> `app.py:5515,5553` -> `dem_serial_service.py:1567,949,975` — (a) tong im lang khi may da ro, CAN GS |

Tong: **HONG 1/57** (chi con A), dung ky vong de-bai.

## Ghi chu mo truong (V2)

- `Backend/app/ai/groq_keys.py` van thieu trong snapshot: stub tam nhu
  V1 (khong key that), chi de chay test le, **khong commit**, da xoa
  sau khi do xong (`git status` sach ve file nay).
- Probe VIEC 2 o `/tmp/probe_e842.py` (ngoai repo, khong commit);
  stub chi token + `_fetch_all` + `giai_may` (ca B); ca A dung
  `giai_may` THAT. Khong goi MES/DB/LLM that; khong chay tang1/run_all.

