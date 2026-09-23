# Bo eval cua Sun

Do CHAT LUONG cau tra loi bang so, thay vi cam tinh. Ba lop:

| Lop | File | Du lieu | Chay khi nao |
|---|---|---|---|
| A — so co dinh | `cases_a.yaml` | Ky DA DONG SO (thang 6/7/8). Dap an tinh doc lap trong `expected.py` tu du lieu MES da ghi | Moi lan sua code. **Khong can tunnel** |
| B — du lieu song | `cases_b.yaml` | Hom nay / tuan nay. Dap an tinh lai ngay luc cham tu chinh du lieu vua lay | Truoc khi deploy, khi co tunnel |
| C — ranh gioi | `cases_c.yaml` | Khong can du lieu: cau ngoai pham vi phai tu choi, cau mo ho phai hoi lai | Moi lan sua code. **Khong can tunnel** |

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
