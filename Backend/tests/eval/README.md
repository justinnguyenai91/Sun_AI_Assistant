# Bo eval cua Sun

Do CHAT LUONG cau tra loi bang so, thay vi cam tinh. Nam lop:

| Lop | File | Du lieu | Chay khi nao |
|---|---|---|---|
| A — so co dinh | `cases_a.yaml` | Ky DA DONG SO (thang 6/7/8). Dap an tinh doc lap trong `expected.py` tu du lieu MES da ghi | Moi lan sua code. **Khong can tunnel** |
| B — du lieu song | `cases_b.yaml` | Hom nay / tuan nay. Dap an tinh lai ngay luc cham tu chinh du lieu vua lay | Truoc khi deploy, khi co tunnel |
| C — ranh gioi | `cases_c.yaml` | Khong can du lieu: cau ngoai pham vi phai tu choi, cau mo ho phai hoi lai | Moi lan sua code. **Khong can tunnel** |
| H — hoi thoai (B53a) | `cases_hoithoai.yaml` | Chuoi 4 luot tren ky da dong (TMS T6/7/8, DJVN T7), cung `session_id`: "the con thang 8?", "line nao?", "tai sao?", ten goi mo ho -> chon ma, doi nha may giua chung, tieng Anh | Truoc deploy (ton quota Groq) |
| D — theo vai tro (B11c) | `cases_d.yaml` → `docs/eval-lop-d/lop-d-B11c.csv` | 30 cau that cua 7 vai tro (`docs/cau-hoi-theo-vai-tro.md`), ky 2026-08 da dong. Dap an tinh bang SQL chi doc tren `sun_core` (`core.fact_*`/`core.dim_*`, sun_reader), cot `nguon_kho` ghi ban sao. Dung: `python tests/eval/dung_lop_d.py`; kiem lai: `--kiem-lai` (ma 1 = lech so cung ban kho, 2 = ban kho khac) | Sau moi lan dung lai kho; cham Sun voi CSV khi chu SP da duyet |

## Chay

```bash
# 1) Sun chay o che do eval (moi lenh goi MES di qua bo ghi/phat lai)
docker compose -f docker-compose.yml -f docker-compose.eval.yml up -d backend

# 2a) Chay offline tu ban ghi da co (nhanh, on dinh)
python record_and_eval.py --mode replay --cases cases_a.yaml
python record_and_eval.py --mode replay --cases cases_c.yaml

# 2b) Ghi lai du lieu that (can tunnel MES song) roi cham luon
set SUN_SSH_PASSWORD=...
python record_and_eval.py --cases cases_a.yaml
python record_and_eval.py --cases cases_b.yaml     # lop B luon chay o che do ghi
# Tren chinh server 113 (B53a3): MES nghe o 172.17.0.1:19083/19084 -> record_and_eval tu thay, BO QUA ssh_forward
# (hoac dat SUN_MES_HOST). SUN_MES_GHI_TOI_DA: tran luot goi MES that, mac dinh 20 (khong dat / 0 / am deu = 20;
# muon hon phai dat tay so cu the). Bind mac dinh: 172.17.0.1 khi MES o 172.17.0.1 (113, container eval goi qua
# host-gateway), con lai 127.0.0.1; 0.0.0.0 chi khi dat tay SUN_PROXY_BIND. Replay tren 113 (MES khong voi toi
# hoac upstream 127.0.0.1) can SUN_PROXY_BIND=172.17.0.1 de container toi duoc proxy.
# Proxy ghi chi chuyen tiep duong /api/; duong co doan . / .. hoac %2e %2f %5c \ bi chan (599, khong goi MES,
# khong tru tran, khong ghi ban ghi); duong co ";" (Tomcat doc "..;" la "..") cung bi chan nhu vay.
# POST chi cho qua cac duong trong POST_DOC_DUOC_PHEP (mes_recorder.py) — hien chi
# /api/rest/v1/process-defect/search-v2; POST khac (vd production/save) -> 599 nhu tren.
# Sun them POST doc moi thi them vao hang so do. paramiko: requirements-dev.txt.
```

**Token MES cua eval (B111):** `/analyze` khong con che do dich vu - luot khong `mesToken` tra "can dang nhap MES"
(`mes_login_required`), 0 luot MES. `run_eval.py` (va `tests/hoi_quy_chat_that.py`, `tests/run_chat_tests.py`) gui
`context.mesToken` = `SUN_EVAL_MES_TOKEN` (env), mac dinh token GIA `token-mes-test-eval-gia`. Replay khong khop theo
Authorization nen token gia du cho `--mode replay`; che do GHI (chuyen tiep sang MES that) can dat
`SUN_EVAL_MES_TOKEN` = token MES that cua tai khoan test (khong ghi token that vao file / log). Ca yaml co the dat
`mes_token` rieng cho tung luot.

### Lop H — hoi thoai nhieu luot

```bash
python record_and_eval.py --mode replay --cases cases_hoithoai.yaml        # ca 14 chuoi
python run_eval.py --cases cases_hoithoai.yaml --only H03                  # mot chuoi (luon chay het chuoi)
```

- Khung YAML: `meta.factory` + `chains: [{id, topic, factory?, locale?, turns: [{question, context_extra?, expect}]}]`.
  `expect` dung chung Checker voi lop A/C. `context_extra` tron vao `context` nhu FE gui (vd `ten_goi: [ma]` sau
  khi bam nut o khoi hoi lai). `numbers.factory` = dap an theo nha may khac nha may cua chuoi.
- Moi chuoi mot `session_id` rieng; luot sai van chay tiep luot sau.
- Bao cao: diem theo luot, diem luot 2-4 (can nho ngu canh), diem theo chuoi (moi luot dat), va DEM RIENG luot
  "thieu ban ghi" (MES phat lai tra 599 / them dong vao `snapshots/missing.log`) va luot loi 429 — hai loai nay la
  loi moi truong do, doc diem phai tru ra.
- Khoa API: `SUN_API_KEY` (hoac `--api-key`) phai la mot khoa trong `API_KEYS` cua backend dang cham. Khong con
  khoa mac dinh; thieu khoa -> ma thoat 2; 401/403 o luot dau -> dung ca loat (khong ton luot hoi).
- "Thieu ban ghi" chi tinh dong `/api/...` ghi them vao `missing.log` trong luc luot chay (bo may quet goi cong
  proxy), tach **chan** (luot sai + co thieu) voi **phu** (luot van dat, vd OEE ghep them bi 599).
- Luot "line / may nao ...nhat?": `chi_ra_top` (dap an tinh tu snapshot, nhan ma HOAC ten tu `expected.names`,
  SAI khi liet ke qua `max_others` doi tuong khac). Khong co `fn` (vd H11.2, H12.2) -> moi loi cua nhanh nay
  mang tien to `[chua co dap an]` (khong biet Sun chi dung hay chi bat ky). `numbers` voi `top: 1` cung kiem nhu
  vay. `numbers` cong cac dong trung khoa (bang may x thang). `so_trong_tra_loi`: so dap an phai co trong loi van
  hoac bang.
- **Luat "chua cham" (B53a5):** luot ma MOI loi deu bat dau bang `[chua co dap an]` = chua cham (co `unscored`
  trong json, cot Ket qua ghi "chua cham"). Luot nay bi loai khoi CA tu lan mau: DIEM, luot, luot 2-4, chuoi, va
  `--min-score` tinh tren mau da tru. Luot co them loi that (vd so lech, min_rows) van tinh SAI. Chuoi "dat" khi
  moi luot da cham deu dat va co it nhat 1 luot da cham; chuoi toan luot chua cham ra khoi mau chuoi. Dong tong,
  bang chuoi va bang cau deu in "chua cham N". Luot chua cham + thieu ban ghi khong tinh "chan" (dem rieng).
  `--rescore` bao cao cu (ke ca khong co `raw`) suy lai co tu cot loi.
- **Nap ban ghi thieu (`nap_thieu.py`, B53a5):** doc mot hay nhieu `missing.log` (`--log`, lap lai duoc), khu
  trung, chi giu GET duoi `/api/` co `factoryPks`/`factoryPk` hien hanh (FAC01-6, DJVN1-13), bo duong co `..`/`;`/
  ky tu ma hoa, bo dong da co ban ghi khop `_key`. POST chi liet ke rieng (log khong co body -> khong tao lai khoa;
  chi thu duoc khi Sun goi lai). Mac dinh chi liet ke, khong goi gi. `--ghi`: goi tung GET qua proxy ghi
  (`--proxy-tms/--proxy-djvn`, mac dinh 172.17.0.1:8093/8094), Authorization lay qua `mes_token.bearer` tu env
  cua container (khong in token), tran `SUN_MES_GHI_TOI_DA` (mac dinh 20). Proxy chay voi `SUN_GHI_CHI_200=1` de
  khong luu phan hoi khac 200 (thieu featureCode -> 4xx); khong dat co thi proxy luu ca 4xx nhu truoc.
  Chay `--ghi` trong container tam tu anh prod (co env MES), mount `tests/eval` chi-doc, vd:
  `docker exec -w /app sun_test_x python /eval/nap_thieu.py --ghi --log /eval/snapshots/missing.log`.
- **B53a6:** `nap_thieu` cho qua GET `productionOrder/search` khong pk (nha may theo tien to dong log), bo dong co
  ky tu dieu khien, liet ke chi in duong + ten tham so + from/to/pk (khong in nguyen query), `--ghi` dung khi
  `--proxy-tms` trung `--proxy-djvn`; `SUN_GHI_CHI_200` chi bat voi 1/true/yes; `_save` khong ghi de ban ghi da co.
- Bao cao json luu `raw` (phan hoi Sun) tung luot -> `--rescore reports/eval_<ngay_gio>.json` cham lai offline
  khi sua bo cham, khong goi Sun / Groq.
- Bo hien co 14 chuoi. H11 (loi), H12 (OEE), H14 (DJVN dung may T7) bo o B53a vong 1 vi thieu ban ghi, **B53a3
  dua lai** sau khi ghi them tren 113 (04/10: production-result/details TMS T8 + DJVN T7 — 2 ban ghi moi, chep
  vao snapshots/ cua repo chinh).
- Kiem offline (khong goi Sun): `python tests/test_b53a_hoithoai.py` (trong tang 1).
- Lo con lai: "ca truoc", "lenh nay" chua co ban ghi; so loi theo trieu chung / line chua co ham dap an doc duoc
  ban ghi hien tai.

Bao cao ra `reports/eval_<ngay_gio>.md` va `.json`. Tham so `--min-score 90` lam
ma thoat khac 0 khi diem tut -> dung de chan release.

## Nguyen tac

1. **Dap an KHONG duoc lay tu ma cua Sun.** `expected.py` tinh lai tu du lieu MES
   tho theo cong thuc trong `docs/api-mes-da-cung-cap.md`. Lay Sun cham Sun thi
   luon 100% va bo eval vo nghia.
2. **Chi goi API MES, khong dung DB.**
3. Ky da dong so thi **dong bang** ban ghi: diem tut chac chan la do code, khong
   phai do du lieu doi.
4. Cham 5 mat: dung loai du lieu · dung tham so · so khop · dung ngon ngu ·
   tu choi/hoi lai dung luc.

## File

- `mes_recorder.py` — proxy ghi/phat lai phan hoi MES (`snapshots/`, da nen).
- `ssh_forward.py` — mo duong tu may dev toi MES nha may qua server 113 (chi khi ghi).
- `expected.py` — dap an chuan, tinh doc lap.
- `run_eval.py` — bo cham + bao cao.
- `record_and_eval.py` — chay ca chuoi bang mot lenh.
