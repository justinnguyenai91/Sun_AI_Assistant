# -*- coding: utf-8 -*-
"""B89L — bảng nhập/xuất kho hiện TÊN đối tác, không chỉ mã.

_chỉnh_sửa_: _norm_gr / _norm_gi thêm partner_name; _view_grgi thêm cột partner_name
khi `partner` có trong dims (lấy tên nhiều nhất, hoà → thứ tự chữ cái).

Chạy:  cd Backend && python3 tests/test_b89_ten_doi_tac_muse.py  (từ thư mục Backend).
Không gọi Groq / MES. Dữ liệu giả (dict tự dựng). Stdlib only.
"""
import copy
import io
import os
import random
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import wh_service as WH  # noqa: E402

W = WH.WhService
w = W.__new__(W)

HONG: list = []
N = 0


def ck(ten, ok):
    global N
    N += 1
    if not ok:
        HONG.append(ten)
        print("HONG:", ten)


# ============================================================ OLD (pre-B89) impls for comparison
def _old_norm_gr(raw, gr_kind):
    """Ban cu: khong co partner_name."""
    out = []
    for r in raw:
        mat = r.get("material") or {}
        sup = r.get("supplier") or {}
        out.append({
            "type": gr_kind,
            "plan_id": r.get("planId") or "",
            "doc_no": r.get("grNo") or "",
            "material": mat.get("code") or "",
            "material_name": mat.get("name") or "",
            "partner": sup.get("code") or "",
            "partner_type": WH._code_name((sup.get("type") or {})),
            "plan_date": str(r.get("planDate") or ""),
            "plan_qty": WH._so(r.get("planQty")),
            "actual_qty": WH._so(r.get("actualQty")),
            "status": WH._code_name(r.get("grStatus")),
        })
    return out


def _old_norm_gi(raw):
    """Ban cu: khong co partner_name."""
    out = []
    for r in raw:
        mat = r.get("material") or {}
        sup = r.get("supplier") or {}
        out.append({
            "plan_id": r.get("planId") or "",
            "doc_no": r.get("giNo") or "",
            "material": mat.get("code") or "",
            "material_name": mat.get("name") or "",
            "partner": sup.get("code") or "",
            "partner_type": WH._code_name((sup.get("type") or {})) or "?",
            "plan_date": str(r.get("planDate") or ""),
            "plan_qty": WH._so(r.get("planQty")),
            "actual_qty": WH._so(r.get("actualQty")),
            "status": WH._code_name(r.get("giStatus")),
        })
    return out


def _old_view_grgi(rows, dims, allowed, bucket_fn):
    """Ban cu: khong them partner_name."""
    dims = [d for d in dims if d in allowed] or [d for d in ("type", "partner_type") if d in allowed][:1] or ["month"]
    if "month" not in dims and "date" not in dims:
        dims = dims + ["month"]
    out = []
    for k, g in sorted(bucket_fn(rows, dims).items()):
        plan, act = WH._tong(g, "plan_qty"), WH._tong(g, "actual_qty")
        both = [x for x in g if x["plan_qty"] is not None and x["actual_qty"] is not None]
        bp, ba = sum(x["plan_qty"] for x in both), sum(x["actual_qty"] for x in both)
        row = dict(zip(dims, k))
        row.update({
            "docs": len(g),
            "plan_qty": None if plan is None else round(plan, 1),
            "actual_qty": None if act is None else round(act, 1),
            "fulfillment_pct": round(ba / bp * 100, 2) if bp else None,
        })
        out.append(row)
    return out


def strip_pn(d):
    """Loai bo partner_name de so voi ban cu."""
    return {k: v for k, v in d.items() if k != "partner_name"}


# KHOAN-WH-COT-CHUANHAP-V1 (GS E264 / luat I.Q14, doc lap voi san pham):
# cot moi docs_not_received LUON co trong moi dong _view_grgi (thiet ke 3258:
# payload cu chi khac cot moi) nen phep so voi ban cu phai bo cot nay ra,
# roi kiem cot moi RIENG bang luat: actual None/0 va status khong phai
# CANCELLED (ma D019006 trong lookup.yaml prod_status).
_HUY = {"D019006", "CANCELLED"}


def _chua_nhan(row):
    a = row.get("actual_qty")
    if a is not None and a != 0:
        return False
    return str(row.get("status") or "").strip().upper() not in _HUY


def _bo_cot_moi(rows):
    return [{k: v for k, v in r.items() if k != "docs_not_received"} for r in rows]


def _bo_cot_moi_1(row):
    return {k: v for k, v in row.items() if k not in ("partner_name", "docs_not_received")}


def _cot_moi_dung(rows_in, moi, cu):
    """Moi dong ket qua: docs_not_received = so dong vao cung nhom chua nhan.
    Khoa nhom lay tu dong ban cu (chinh la dims hieu dung); month/date suy tu plan_date."""
    cot_so = {"docs", "plan_qty", "actual_qty", "fulfillment_pct"}
    for out, old in zip(moi, cu):
        dims = [k for k in old if k not in cot_so]
        dem = 0
        for r in rows_in:
            ok = True
            for d in dims:
                if d == "month":
                    gv = str(r.get("plan_date") or "")[:7]
                elif d == "date":
                    gv = r.get("plan_date")
                else:
                    gv = r.get(d, "")
                if gv != out[d]:
                    ok = False
                    break
            if ok and _chua_nhan(r):
                dem += 1
        if out.get("docs_not_received") != dem:
            return False
    return True


def ngr(code, name, plan_qty=100, actual_qty=50, material="M1", date="2026-12-31"):
    """Tao mot hang da chuan hoa (giuong output cua _norm_gr) de test _view_grgi."""
    return {
        "type": "PURCHASE", "plan_id": "P", "doc_no": "G", "material": material,
        "material_name": "Mat", "partner": code, "partner_name": name,
        "partner_type": "VENDOR", "plan_date": date, "plan_qty": plan_qty,
        "actual_qty": actual_qty, "status": "DONE",
    }


ALLOWED = ["type", "month", "date", "material", "partner", "partner_type", "status"]

# ============================================================ Part 1: supplier name edge cases
print("=== Part 1: supplier name edge cases (_norm_gr / _norm_gi) ===")

# (supplier_value, expected_partner_code, expected_partner_name)
CASES = [
    ({"code": "S001", "name": "ABC Corp"}, "S001", "ABC Corp"),
    ({"code": "S002"}, "S002", ""),
    ({"code": "S003", "name": None}, "S003", ""),
    ({"code": "S004", "name": 42}, "S004", ""),
    ({"code": "S005", "name": 3.14}, "S005", ""),
    ({"code": "S006", "name": {"k": "v"}}, "S006", ""),
    ({"code": "S007", "name": "  Trim  "}, "S007", "Trim"),
    ({"code": "S008", "name": "  "}, "S008", ""),
    ({"code": "S009", "name": "한국거래처"}, "S009", "한국거래처"),
    ({"code": "S010", "name": "Đối tác Việt"}, "S010", "Đối tác Việt"),
    ({"code": "S011", "name": True}, "S011", ""),
    ({"code": "S012", "name": ""}, "S012", ""),
    ({"code": "", "name": "NoCode"}, "", "NoCode"),
    ({"name": "NoCode2"}, "", "NoCode2"),
    (None, "", ""),
]

for i, (sup_val, exp_code, exp_name) in enumerate(CASES):
    raw_gr = {"planId": "P", "grNo": "G", "material": {"code": "M"},
              "planDate": "2026-12-31", "supplier": sup_val}
    out_gr = W._norm_gr([raw_gr], "PURCHASE")[0]
    ck("norm_gr[%d] partner=%r (exp %r)" % (i, out_gr["partner"], exp_code),
       out_gr["partner"] == exp_code)
    ck("norm_gr[%d] partner_name=%r (exp %r)" % (i, out_gr["partner_name"], exp_name),
       out_gr["partner_name"] == exp_name)

    raw_gi = {"planId": "P", "giNo": "G", "material": {"code": "M"},
              "planDate": "2026-12-31", "supplier": sup_val}
    out_gi = W._norm_gi([raw_gi])[0]
    ck("norm_gi[%d] partner=%r (exp %r)" % (i, out_gi["partner"], exp_code),
       out_gi["partner"] == exp_code)
    ck("norm_gi[%d] partner_name=%r (exp %r)" % (i, out_gi["partner_name"], exp_name),
       out_gi["partner_name"] == exp_name)

# supplier thiếu hẳn (không có key)
raw_no_sup = {"planId": "P", "grNo": "G", "material": {"code": "M"}, "planDate": "2026-12-31"}
out = W._norm_gr([raw_no_sup], "PURCHASE")[0]
ck("norm_gr supplier-thieu-hang partner=''", out["partner"] == "")
ck("norm_gr supplier-thieu-hang partner_name=''", out["partner_name"] == "")

# Mutation (a): partner phải là code, KHÔNG phải name
sup_diff = {"code": "CODE_A", "name": "NAME_B"}
raw_a = {"planId": "P", "grNo": "G", "material": {"code": "M"}, "planDate": "2026-12-31", "supplier": sup_diff}
out_a = W._norm_gr([raw_a], "PURCHASE")[0]
ck("mutation-a: partner=code (CODE_A), khong phai name (NAME_B)",
   out_a["partner"] == "CODE_A" and out_a["partner"] != "NAME_B")

# ============================================================ Part 2: gom theo partner
print("=== Part 2: gom theo partner (_view_grgi) ===")

# 1 mã 1 tên
rows = [ngr("P1", "Alpha"), ngr("P1", "Alpha"), ngr("P1", "Alpha")]
res = w._view_grgi(copy.deepcopy(rows), ["partner"], ALLOWED)[0]
ck("1 ma 1 ten: partner_name=Alpha", res.get("partner_name") == "Alpha")

# 1 mã nhiều tên: lấy nhiều nhất (3A 1B -> A)
rows = [ngr("P2", "Alpha"), ngr("P2", "Alpha"), ngr("P2", "Alpha"), ngr("P2", "Beta")]
res = w._view_grgi(copy.deepcopy(rows), ["partner"], ALLOWED)[0]
ck("1 ma nhieu ten: 3 Alpha 1 Beta -> Alpha", res.get("partner_name") == "Alpha")

# 1 mã nhiều tên: tie -> thứ tự chữ cái (2A 2C -> A)
rows = [ngr("P3", "C"), ngr("P3", "A"), ngr("P3", "C"), ngr("P3", "A")]
res = w._view_grgi(copy.deepcopy(rows), ["partner"], ALLOWED)[0]
ck("1 ma nhieu ten: 2A 2C tie -> A (alphabetical)", res.get("partner_name") == "A")

# Mutation (b): phải lấy nhiều nhất, KHÔNG phải tên cuối
# 3A 1B 1C -> most freq = A, last = C
rows = [ngr("P4", "A"), ngr("P4", "B"), ngr("P4", "A"), ngr("P4", "C"), ngr("P4", "A")]
res = w._view_grgi(copy.deepcopy(rows), ["partner"], ALLOWED)[0]
ck("mutation-b: 3A 1B 1C -> A (most freq, last=C)", res.get("partner_name") == "A")

# 2A 2B 2C -> tie -> A (alphabetical), last = C
rows = [ngr("P5", "C"), ngr("P5", "A"), ngr("P5", "B"), ngr("P5", "A"), ngr("P5", "B"), ngr("P5", "C")]
res = w._view_grgi(copy.deepcopy(rows), ["partner"], ALLOWED)[0]
ck("mutation-b: 2A 2B 2C tie -> A (alphabetical, last=C)", res.get("partner_name") == "A")

# mã rỗng (code="") nhưng có tên
rows = [ngr("", "NoCode"), ngr("", "NoCode")]
res = w._view_grgi(copy.deepcopy(rows), ["partner"], ALLOWED)[0]
ck("ma rong co ten: partner=''", res.get("partner") == "")
ck("ma rong co ten: partner_name=NoCode", res.get("partner_name") == "NoCode")

# không có tên -> partner_name=""
rows = [ngr("P6", ""), ngr("P6", "")]
res = w._view_grgi(copy.deepcopy(rows), ["partner"], ALLOWED)[0]
ck("khong co ten: partner_name=''", res.get("partner_name") == "")

# Nhiều nhóm (2 mã khác nhau)
rows = [ngr("P7", "Alpha"), ngr("P7", "Alpha"), ngr("P8", "Beta"), ngr("P8", "Beta")]
res = w._view_grgi(copy.deepcopy(rows), ["partner"], ALLOWED)
ck("nhieu nhom: 2 dong", len(res) == 2)
p7 = [r for r in res if r["partner"] == "P7"]
ck("nhieu nhom: co nhom P7", len(p7) == 1 and p7[0].get("partner_name") == "Alpha")
p8 = [r for r in res if r["partner"] == "P8"]
ck("nhieu nhom: co nhom P8", len(p8) == 1 and p8[0].get("partner_name") == "Beta")

# ============================================================ Part 3: không gom theo partner
print("=== Part 3: khong gom theo partner (khong co cot partner_name) ===")

rows = [ngr("P1", "Alpha"), ngr("P2", "Beta")]
# partner không có trong dims -> không thêm partner_name
res = w._view_grgi(copy.deepcopy(rows), ["type"], ALLOWED)
ck("mutation-c: khong gom partner -> khong co cot partner_name",
   all("partner_name" not in r for r in res))

# Cũng thử với dims khác không có partner
res2 = w._view_grgi(copy.deepcopy(rows), ["material"], ALLOWED)
ck("mutation-c: khong gom partner (dims=material) -> khong co cot partner_name",
   all("partner_name" not in r for r in res2))

# ============================================================ Part 4: so sanh voi ban cu (260+ dong ngau nhien)
print("=== Part 4: so sanh voi ban cu (260+ dong ngau nhien, seed 8989) ===")

rnd = random.Random(8989)
CODES = ["C001", "C002", "C003", "C004", "C005", "", "C006"]
NAMES = ["Alpha", "Beta", "Gamma", "Delta", "  Spaced  ", "한국", "Việt Nam", "", "Zeta"]

raw_data = []
for i in range(260):
    sup = {"code": rnd.choice(CODES), "name": rnd.choice(NAMES)}
    raw_data.append({
        "planId": "P%d" % i,
        "grNo": "G%d" % i,
        "material": {"code": "M%d" % (i % 3), "name": "Mat%d" % i},
        "planDate": rnd.choice(["2026-12-31", "2027-01-01", "2026-02-28"]),
        "planQty": rnd.choice([0, 1, 7, 12.5, None, "5", "12.5", ""]),
        "actualQty": rnd.choice([0, 1, 7, -1, None, "3", 100, ""]),
        "supplier": sup,
    })

# --- _norm_gr comparison ---
n_gr = W._norm_gr(raw_data, "PURCHASE")
o_gr = _old_norm_gr(raw_data, "PURCHASE")
ck("norm_gr: 260 dong", len(n_gr) == 260)
ck("norm_gr: moi cot chi khac partner_name",
   all(set(nk) - set(ok) == {"partner_name"} for nk, ok in zip(n_gr, o_gr)))
ck("norm_gr: cot khac partner_name y ban cu",
   all(strip_pn(nk) == ok for nk, ok in zip(n_gr, o_gr)))

# --- _norm_gi comparison ---
n_gi = W._norm_gi(raw_data)
o_gi = _old_norm_gi(raw_data)
ck("norm_gi: moi cot chi khac partner_name",
   all(set(nk) - set(ok) == {"partner_name"} for nk, ok in zip(n_gi, o_gi)))
ck("norm_gi: cot khac partner_name y ban cu",
   all(strip_pn(nk) == ok for nk, ok in zip(n_gi, o_gi)))

# --- _view_grgi comparison (co partner trong dims) ---
dims_wp = ["type", "partner", "month"]
n_res = w._view_grgi(copy.deepcopy(n_gr), dims_wp, ALLOWED)
o_res = _old_view_grgi(copy.deepcopy(o_gr), dims_wp, ALLOWED, w._bucket)
ck("view_grgi(partner): so dong y ban cu", len(n_res) == len(o_res))
ck("view_grgi(partner): moi co partner_name", all("partner_name" in r for r in n_res))
ck("view_grgi(partner): cu khong co partner_name", all("partner_name" not in r for r in o_res))
ck("view_grgi(partner): cot cu y ban cu",
   all(_bo_cot_moi_1(nr) == orow for nr, orow in zip(n_res, o_res)))
ck("view_grgi(partner): docs_not_received dung luat",
   _cot_moi_dung(n_gr, n_res, o_res))

# --- _view_grgi comparison (khong co partner trong dims) ---
dims_np = ["type", "material", "month"]
n_res2 = w._view_grgi(copy.deepcopy(n_gr), dims_np, ALLOWED)
o_res2 = _old_view_grgi(copy.deepcopy(o_gr), dims_np, ALLOWED, w._bucket)
ck("view_grgi(khong partner): so dong y ban cu", len(n_res2) == len(o_res2))
ck("view_grgi(khong partner): khong co partner_name", all("partner_name" not in r for r in n_res2))
ck("view_grgi(khong partner): cot cu y ban cu", _bo_cot_moi(n_res2) == o_res2)
ck("view_grgi(khong partner): docs_not_received dung luat",
   _cot_moi_dung(n_gr, n_res2, o_res2))

# --- so sanh thu tu dong (order) ---
ck("view_grgi(partner): thu tu dong y ban cu",
   [tuple(sorted(_bo_cot_moi_1(r).items())) for r in n_res] ==
   [tuple(sorted(_bo_cot_moi_1(r).items())) for r in o_res])

# ============================================================ Final
print("DAT — 0 loi / %d ca" % N if not HONG else "HONG — %d loi / %d ca" % (len(HONG), N))
sys.exit(1 if HONG else 0)