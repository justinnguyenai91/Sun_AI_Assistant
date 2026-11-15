# -*- coding: utf-8 -*-
"""B89L tester (doc lap) — partner_name trong _norm_gr/_norm_gi/_view_grgi.

Kiem:
1. ten kieu la / strip / tieng Viet, tieng Han; supplier None / thieu / khong co name.
2. gom theo partner: ten nhieu nhat, hoa -> chu cai; ten rong khong dem; khong phu thuoc thu tu dong; ma rong.
3. khong gom theo partner -> KHONG co cot partner_name (ca gr lan gi, ca dims mac dinh).
4. 300 bo du lieu ngau nhien (seed co dinh, dims ngau nhien) so voi ban cu 727b16a CHEP NGUYEN VAN
   (helper + _norm_gr/_norm_gi/_bucket/_view_grgi): moi so, thu tu dong, cot cu va thu tu cot cu y het;
   partner_name co dung khi va chi khi gom theo partner, gia tri = tinh doc lap.
5. Chu ky ham khong doi.
Neu chay trong git repo co 727b16a: kiem them ban chep la NGUYEN VAN (tung khoi la chuoi con cua ban goc).

Chay: cd Backend && ../.venv/bin/python tests/test_b89l_tester.py
"""
import copy
import inspect
import io
import os
import random
import subprocess
import sys
from collections import Counter
from typing import Any, Dict, List, Optional

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import wh_service as WH  # noqa: E402
from app.planner import chi_so as _cs  # noqa: E402,F401  (ban cu dung _cs.so)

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


def _vo(et, ev, tb):
    """Ma moi nem loi giua chung (vd KeyError partner_name) -> van in dong cuoi HONG, exit 1."""
    import traceback
    traceback.print_exception(et, ev, tb)
    sys.stdout.flush()
    print("HONG — %d loi / %d ca (vo giua chung: %s: %s)" % (len(HONG) + 1, N + 1, et.__name__, ev))
    sys.stdout.flush()
    os._exit(1)


sys.excepthook = _vo


# ------------------------------------------------------------------ ban cu 727b16a, chep NGUYEN VAN
OLD_HELPERS = '''def _month(d: str) -> str:
    return str(d or "")[:7]


def _so(v: Any) -> Optional[float]:
    """B71b: o THIEU (None / rong) = 0 nhu cu; o CO ma rac / NaN / inf -> None (khong bia 0, khong van ca bang).
    Chuoi VN/EN ("1.234,5", "1,234.5") doc qua chi_so.so — cung luat views_service (MUSE-C22)."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return 0.0
    return _cs.so(v)


def _tong(g: List[dict], k: str) -> Optional[float]:
    """Tong cot k bo qua o None; moi o deu None (va co dong) -> None, khong tra 0 gia."""
    xs = [x[k] for x in g if x[k] is not None]
    return sum(xs) if xs else (None if g else 0.0)


def _code_name(obj: Any) -> str:
    if isinstance(obj, dict):
        return str(obj.get("name") or obj.get("code") or "")
    return str(obj or "")
'''

OLD_NORM = '''    @staticmethod
    def _norm_gr(raw: List[dict], gr_kind: str) -> List[dict]:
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
                "partner_type": _code_name((sup.get("type") or {})),
                "plan_date": str(r.get("planDate") or ""),
                "plan_qty": _so(r.get("planQty")),
                "actual_qty": _so(r.get("actualQty")),
                "status": _code_name(r.get("grStatus")),
            })
        return out

    @staticmethod
    def _norm_gi(raw: List[dict]) -> List[dict]:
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
                "partner_type": _code_name((sup.get("type") or {})) or "?",
                "plan_date": str(r.get("planDate") or ""),
                "plan_qty": _so(r.get("planQty")),
                "actual_qty": _so(r.get("actualQty")),
                "status": _code_name(r.get("giStatus")),
            })
        return out
'''

OLD_VIEW = '''    @staticmethod
    def _bucket(rows: List[dict], dims: List[str]) -> Dict[tuple, List[dict]]:
        for r in rows:
            r["month"] = _month(r.get("plan_date"))
            r["date"] = r.get("plan_date")
        groups: Dict[tuple, List[dict]] = {}
        for r in rows:
            groups.setdefault(tuple(r.get(d, "") for d in dims), []).append(r)
        return groups

    def _view_grgi(self, rows: List[dict], dims: List[str], allowed: List[str]) -> List[dict]:
        dims = [d for d in dims if d in allowed] or [d for d in ("type", "partner_type") if d in allowed][:1] or ["month"]
        if "month" not in dims and "date" not in dims:
            dims = dims + ["month"]
        out = []
        for k, g in sorted(self._bucket(rows, dims).items()):
            plan, act = _tong(g, "plan_qty"), _tong(g, "actual_qty")
            # Ty le: tu va mau cung tap dong (dong thieu mot ve khong tham gia)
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
'''

_ns: Dict[str, Any] = {"Any": Any, "Optional": Optional, "List": List, "Dict": Dict, "_cs": _cs}
exec(compile(OLD_HELPERS + "\n\nclass OldWh:\n" + OLD_NORM + "\n" + OLD_VIEW, "<ban-cu-727b16a>", "exec"), _ns)
Old = _ns["OldWh"]
old = Old()

# Ban chep co dung NGUYEN VAN 727b16a khong (chi khi co git + commit goc)
try:
    _goc = subprocess.run(["git", "show", "727b16a:Backend/app/adapters/wh_service.py"], capture_output=True,
                          text=True, cwd=os.path.dirname(os.path.abspath(__file__)), timeout=30)
    _goc = _goc.stdout if _goc.returncode == 0 else ""
except Exception:
    _goc = ""
if _goc:
    ck("chep nguyen van: helper", OLD_HELPERS in _goc)
    ck("chep nguyen van: _norm_gr/_norm_gi", OLD_NORM in _goc)
    ck("chep nguyen van: _bucket/_view_grgi", OLD_VIEW in _goc)
else:
    print("GHI NHAN: khong co git/727b16a -> bo qua kiem nguyen van (ban chep van dung de so)")

GR_ALLOWED = ["type", "month", "date", "material", "partner", "partner_type", "status"]
GI_ALLOWED = ["partner_type", "partner", "month", "date", "material", "status"]


def raw(sup=..., i=0, plan=10, act=5, date="2026-09-15"):
    r = {"planId": "P%d" % i, "grNo": "G%d" % i, "giNo": "I%d" % i, "material": {"code": "M1", "name": "Mat"},
         "planDate": date, "planQty": plan, "actualQty": act, "grStatus": {"name": "DONE"}, "giStatus": "D019001"}
    if sup is not ...:
        r["supplier"] = sup
    return r


def ten(sup):
    r1 = W._norm_gr([raw(sup)], "PURCHASE")[0]
    r2 = W._norm_gi([raw(sup)])[0]
    return r1, r2


# ------------------------------------------------------------------ 1. kieu la / strip / vi-ko
print("=== 1. ten kieu la / strip / vi-ko ===")
CA1 = [
    ("co name", {"code": "S1", "name": "Cong ty A"}, "S1", "Cong ty A"),
    ("khong co name", {"code": "S2"}, "S2", ""),
    ("name None", {"code": "S3", "name": None}, "S3", ""),
    ("name int", {"code": "S4", "name": 123}, "S4", ""),
    ("name 0", {"code": "S4b", "name": 0}, "S4b", ""),
    ("name float", {"code": "S5", "name": 1.5}, "S5", ""),
    ("name bool", {"code": "S6", "name": True}, "S6", ""),
    ("name dict", {"code": "S7", "name": {"vi": "X"}}, "S7", ""),
    ("name list", {"code": "S8", "name": ["X"]}, "S8", ""),
    ("name bytes", {"code": "S9", "name": b"X"}, "S9", ""),
    ("strip 2 dau", {"code": "S10", "name": "  Dongjin  "}, "S10", "Dongjin"),
    ("strip tab/xuong dong", {"code": "S11", "name": "\t\nDongjin VN \r\n"}, "S11", "Dongjin VN"),
    ("chi khoang trang", {"code": "S12", "name": " \t "}, "S12", ""),
    ("giu khoang trang giua", {"code": "S13", "name": " A  B "}, "S13", "A  B"),
    ("tieng Viet", {"code": "S14", "name": " Công ty TNHH Đông Á "}, "S14", "Công ty TNHH Đông Á"),
    ("tieng Han", {"code": "S15", "name": "동진 전자"}, "S15", "동진 전자"),
    ("supplier None", None, "", ""),
    ("supplier {}", {}, "", ""),
    ("ma rong co ten", {"code": "", "name": "Ten"}, "", "Ten"),
    ("ma None co ten", {"code": None, "name": "Ten"}, "", "Ten"),
]
for nhan, sup, ma, tn in CA1:
    for ham, r in zip(("gr", "gi"), ten(sup)):
        ck("%s %s: partner=%r (mong %r)" % (ham, nhan, r["partner"], ma), r["partner"] == ma)
        ck("%s %s: partner_name=%r (mong %r)" % (ham, nhan, r.get("partner_name"), tn), r.get("partner_name") == tn)
        ck("%s %s: partner_name la str" % (ham, nhan), isinstance(r.get("partner_name"), str))
for ham, r in zip(("gr", "gi"), ten(...)):
    ck("%s supplier thieu han: partner=''" % ham, r["partner"] == "")
    ck("%s supplier thieu han: partner_name=''" % ham, r.get("partner_name") == "")
# partner van la MA ke ca khi name khac
for ham, r in zip(("gr", "gi"), ten({"code": "MA1", "name": "TEN1"})):
    ck("%s partner van la ma, khong phai ten" % ham, r["partner"] == "MA1" and r["partner_name"] == "TEN1")


# ------------------------------------------------------------------ 2. gom theo partner
print("=== 2. gom theo partner ===")


def gom(sups, dims=("partner",), ham="gr"):
    raws = [raw(s, i) for i, s in enumerate(sups)]
    if ham == "gr":
        return w._view_grgi(W._norm_gr(raws, "PURCHASE"), list(dims), GR_ALLOWED)
    return w._view_grgi(W._norm_gi(raws), list(dims), GI_ALLOWED)


def s(code, name):
    return {"code": code, "name": name}


CA2 = [
    ("1 ma 1 ten", [s("A", "X")] * 3, "X"),
    ("nhieu nhat 2-1 (nhieu nhat dung cuoi)", [s("A", "Y"), s("A", "X"), s("A", "X")], "X"),
    ("nhieu nhat 2-1 (nhieu nhat dung dau)", [s("A", "X"), s("A", "X"), s("A", "Y")], "X"),
    ("nhieu nhat khac thu tu chu cai", [s("A", "Zeta"), s("A", "Alpha"), s("A", "Zeta")], "Zeta"),
    ("hoa 1-1 -> chu cai (B truoc A trong dong)", [s("A", "Beta"), s("A", "Alpha")], "Alpha"),
    ("hoa 1-1 -> chu cai (A truoc B)", [s("A", "Alpha"), s("A", "Beta")], "Alpha"),
    ("hoa 2-2-1", [s("A", "C"), s("A", "B"), s("A", "C"), s("A", "B"), s("A", "A")], "B"),
    ("ten rong khong dem (3 rong 1 X)", [s("A", ""), s("A", None), s("A", 5), s("A", "X")], "X"),
    ("strip roi moi dem ('X ' + ' X' + 'Y')", [s("A", "X "), s("A", " X"), s("A", "Y")], "X"),
    ("toan rong -> ''", [s("A", ""), s("A", None), {"code": "A"}], ""),
    ("tieng Viet/Han hoa -> chu cai", [s("A", "동진"), s("A", "Đông Á")], min("동진", "Đông Á")),
]
for ham in ("gr", "gi"):
    for nhan, sups, mong in CA2:
        kq = gom(sups, ham=ham)
        ck("%s %s: 1 dong" % (ham, nhan), len(kq) == 1)
        ck("%s %s: partner_name=%r (mong %r)" % (ham, nhan, kq[0].get("partner_name"), mong),
           kq[0].get("partner_name") == mong)
        # doi thu tu dong -> ket qua khong doi
        for seed in range(5):
            sh = list(sups)
            random.Random(seed).shuffle(sh)
            ck("%s %s: khong phu thuoc thu tu (seed %d)" % (ham, nhan, seed),
               gom(sh, ham=ham)[0].get("partner_name") == mong)

    # ma rong: gom thanh 1 nhom rieng, van lay ten
    kq = gom([s("", "Le"), s("", "Le"), s("", "Khac"), s("B", "Bee")], ham=ham)
    d = {r["partner"]: r for r in kq}
    ck("%s ma rong: 2 nhom" % ham, sorted(d) == ["", "B"])
    ck("%s ma rong: ten nhieu nhat" % ham, d.get("", {}).get("partner_name") == "Le")
    ck("%s ma rong: nhom B" % ham, d.get("B", {}).get("partner_name") == "Bee")
    kq = gom([None, {}, s("", "")], ham=ham)
    ck("%s ma rong khong ten: ''" % ham, len(kq) == 1 and kq[0].get("partner_name") == "")
    # cung ten, khac ma -> khong tron nhom
    kq = gom([s("A", "Chung"), s("B", "Chung")], ham=ham)
    ck("%s cung ten khac ma: 2 dong, gom theo MA" % ham,
       [r["partner"] for r in kq] == ["A", "B"] and all(r["partner_name"] == "Chung" for r in kq))
    # gom partner + material/month: ten theo tung nhom con
    raws = [raw(s("A", "X"), 0, date="2026-08-01"), raw(s("A", "Y"), 1, date="2026-09-01"),
            raw(s("A", "Y"), 2, date="2026-09-02")]
    norm = W._norm_gr(raws, "PURCHASE") if ham == "gr" else W._norm_gi(raws)
    kq = w._view_grgi(norm, ["partner", "month"], GR_ALLOWED if ham == "gr" else GI_ALLOWED)
    ck("%s partner+month: ten theo tung nhom (X, Y)" % ham, [r.get("partner_name") for r in kq] == ["X", "Y"])


# ------------------------------------------------------------------ 3. khong gom theo partner
print("=== 3. khong gom theo partner ===")
SUPS = [s("A", "X"), s("B", "Y"), None]
for ham, allowed in (("gr", GR_ALLOWED), ("gi", GI_ALLOWED)):
    for dims in (["type"], ["partner_type"], ["material"], ["month"], ["date"], ["status"], [],
                 ["partner_name"], ["material", "status"], ["khong_co"]):
        kq = gom(SUPS, dims, ham)
        ck("%s dims=%s: khong co cot partner_name" % (ham, dims), kq and all("partner_name" not in r for r in kq))


# ------------------------------------------------------------------ 4. doi chung ngau nhien voi ban cu
print("=== 4. 300 bo du lieu ngau nhien so voi ban cu 727b16a ===")
rnd = random.Random(20261021)
MA = ["N01", "N02", "N03", "", None, "K-9"]
TEN = ["Alpha", "Beta", " Alpha ", "", None, 7, {"x": 1}, "Đông Á", "동진", "  ", ["z"], "Zeta"]
QTY = [0, 1, 2.5, 7, -3, 1000000, None, "", "  ", "12", "1.234,5", "1,234.5", "abc", 0.04, 0.05, 1e-9]
TYPE = [{"code": "VENDOR", "name": "VENDOR"}, {"name": "CUSTOMER"}, {"code": "INTERNAL"}, None, "LA", {}]
DATE = ["2026-08-31", "2026-09-01", "2026-09-30", "2026-10-01", "", None, "2026-9-5"]


def sinh_sup():
    k = rnd.random()
    if k < 0.08:
        return ...
    if k < 0.14:
        return None
    sup = {}
    if rnd.random() < 0.9:
        sup["code"] = rnd.choice(MA)
    if rnd.random() < 0.85:
        sup["name"] = rnd.choice(TEN)
    if rnd.random() < 0.8:
        sup["type"] = rnd.choice(TYPE)
    return sup


def sinh_raw(i):
    r = {"planId": rnd.choice(["P%d" % i, "", None]), "grNo": "G%d" % i, "giNo": "I%d" % i,
         "material": rnd.choice([{"code": "M%d" % rnd.randint(1, 4), "name": "Mat"}, {"code": "M1"}, None]),
         "planDate": rnd.choice(DATE), "planQty": rnd.choice(QTY), "actualQty": rnd.choice(QTY),
         "grStatus": rnd.choice([{"name": "DONE"}, "D019001", None]), "giStatus": rnd.choice([{"code": "X"}, None])}
    sup = sinh_sup()
    if sup is not ...:
        r["supplier"] = sup
    return r


def ten_raw(r):
    sup = r.get("supplier") or {}
    nm = sup.get("name")
    return nm.strip() if isinstance(nm, str) else ""


def ten_mong(raws, nrows, row, dims_eff):
    """Tinh doc lap cho 1 dong ket qua: cac dong vao cung khoa nhom -> dem ten strip khac rong;
    nhieu nhat, hoa -> chu cai; khong co -> ''."""
    c = Counter()
    for r, x in zip(raws, nrows):
        x = dict(x, month=str(x.get("plan_date") or "")[:7], date=x.get("plan_date"))
        if all(x.get(d, "") == row[d] for d in dims_eff) and ten_raw(r):
            c[ten_raw(r)] += 1
    return min(c, key=lambda t: (-c[t], t)) if c else ""


def bo_pn(d):
    return {k: v for k, v in d.items() if k != "partner_name"}


def bo_moi(d):
    return {k: v for k, v in d.items() if k not in ("partner_name", "docs_not_received")}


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


so_bo = 0
loi_bo = []
for b in range(300):
    raws = [sinh_raw(i) for i in range(rnd.randint(0, 40))]
    gr_kind = rnd.choice(["PURCHASE", "PRODUCTION"])
    for ham, allowed in (("gr", GR_ALLOWED), ("gi", GI_ALLOWED)):
        so_bo += 1
        if ham == "gr":
            n, o = W._norm_gr(copy.deepcopy(raws), gr_kind), Old._norm_gr(copy.deepcopy(raws), gr_kind)
        else:
            n, o = W._norm_gi(copy.deepcopy(raws)), Old._norm_gi(copy.deepcopy(raws))
        if [bo_pn(x) for x in n] != o:
            loi_bo.append("bo %d %s: norm khac ban cu (cot cu/so)" % (b, ham))
            continue
        if any([k for k in x if k != "partner_name"] != list(y) for x, y in zip(n, o)):
            loi_bo.append("bo %d %s: thu tu cot norm khac ban cu" % (b, ham))
        if not all(isinstance(x.get("partner_name"), str) for x in n):
            loi_bo.append("bo %d %s: norm thieu partner_name/khong phai str" % (b, ham))
        pool = allowed + ["partner_name", "khong_co"]
        for lan in range(3):
            dims = rnd.sample(pool, rnd.randint(0, 3))
            if lan == 0 and "partner" not in dims:
                dims.insert(rnd.randint(0, len(dims)), "partner")
            kn = w._view_grgi(copy.deepcopy(n), list(dims), list(allowed))
            ko = old._view_grgi(copy.deepcopy(o), list(dims), list(allowed))
            if [bo_moi(x) for x in kn] != ko:
                loi_bo.append("bo %d %s dims=%s: view khac ban cu (so/thu tu dong/cot)" % (b, ham, dims))
                continue
            if any([k for k in x if k not in ("partner_name", "docs_not_received")] != list(y) for x, y in zip(kn, ko)):
                loi_bo.append("bo %d %s dims=%s: thu tu cot view khac ban cu" % (b, ham, dims))
            if not _cot_moi_dung(n, kn, ko):
                loi_bo.append("bo %d %s dims=%s: docs_not_received sai luat" % (b, ham, dims))
            co_partner = all("partner" in y for y in ko) and bool(ko) and "partner" in ko[0]
            if not ko:
                continue
            if co_partner:
                dims_eff = [k for k in ko[0] if k not in ("docs", "plan_qty", "actual_qty", "fulfillment_pct")]
                for x in kn:
                    tm = ten_mong(raws, n, x, dims_eff)
                    if x.get("partner_name") != tm:
                        loi_bo.append("bo %d %s dims=%s: partner_name %r != %r (ma %r)"
                                      % (b, ham, dims, x.get("partner_name"), tm, x["partner"]))
                        break
            elif any("partner_name" in x for x in kn):
                loi_bo.append("bo %d %s dims=%s: co partner_name khi khong gom partner" % (b, ham, dims))
for e in loi_bo[:10]:
    print("  ", e)
ck("ngau nhien: %d bo (gr+gi) x 3 dims y ban cu + partner_name dung + docs_not_received dung luat (%d loi)" % (so_bo, len(loi_bo)), not loi_bo)
ck("ngau nhien: du >= 200 bo", so_bo >= 200)

# ------------------------------------------------------------------ 5. chu ky ham
print("=== 5. chu ky ham ===")
for ten_ham in ("_norm_gr", "_norm_gi", "_view_grgi", "_bucket"):
    ck("chu ky %s khong doi (ten tham so)" % ten_ham,
       list(inspect.signature(getattr(W, ten_ham)).parameters) == list(inspect.signature(getattr(Old, ten_ham)).parameters))
ck("_norm_gr/_norm_gi van la staticmethod",
   isinstance(inspect.getattr_static(W, "_norm_gr"), staticmethod)
   and isinstance(inspect.getattr_static(W, "_norm_gi"), staticmethod))

print("DAT — 0 loi / %d ca" % N if not HONG else "HONG — %d loi / %d ca" % (len(HONG), N))
sys.exit(1 if HONG else 0)
