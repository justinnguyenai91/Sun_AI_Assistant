# Bo eval cua Sun

Do CHAT LUONG cau tra loi bang so, thay vi cam tinh. Bon lop:

| Lop | File | Du lieu | Chay khi nao |
|---|---|---|---|
| A — so co dinh | `cases_a.yaml` | Ky DA DONG SO (thang 6/7/8). Dap an tinh doc lap trong `expected.py` tu du lieu MES da ghi | Moi lan sua code. **Khong can tunnel** |
| B — du lieu song | `cases_b.yaml` | Hom nay / tuan nay. Dap an tinh lai ngay luc cham tu chinh du lieu vua lay | Truoc khi deploy, khi co tunnel |
| C — ranh gioi | `cases_c.yaml` | Khong can du lieu: cau ngoai pham vi phai tu choi, cau mo ho phai hoi lai | Moi lan sua code. **Khong can tunnel** |
| H — hoi thoai (B53a) | `cases_hoithoai.yaml` | Chuoi 4 luot tren ky da dong (TMS T6/7/8, DJVN T7), cung `session_id`: "the con thang 8?", "line nao?", "tai sao?", ten goi mo ho -> chon ma, doi nha may giua chung, tieng Anh | Truoc deploy (ton quota Groq) |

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
```

### Lop H — hoi thoai nhieu luot

```bash
python record_and_eval.py --mode replay --cases cases_hoithoai.yaml        # ca 11 chuoi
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
  SAI khi liet ke qua `max_others` doi tuong khac). `numbers` voi `top: 1` cung kiem nhu vay. `numbers` cong
  cac dong trung khoa (bang may x thang). `so_trong_tra_loi`: so dap an phai co trong loi van hoac bang.
- Bao cao json luu `raw` (phan hoi Sun) tung luot -> `--rescore reports/eval_<ngay_gio>.json` cham lai offline
  khi sua bo cham, khong goi Sun / Groq.
- Bo hien co 11 chuoi. **H11 (loi), H12 (OEE), H14 (DJVN dung may T7) da bo** (chu SP duyet H2 04/10): MES
  phat lai thieu ban ghi (process-defect T8, production-result/details T8, loss-time/work-calendar DJVN T7).
  De danh cho **B53a3**: ghi them ban ghi qua may dev roi dua ba chuoi tro lai.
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
