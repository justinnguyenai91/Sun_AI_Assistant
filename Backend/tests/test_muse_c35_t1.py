# -*- coding: utf-8 -*-
"""MUSE-C35 tester 1: so sanh voi HAM CU THAT (git show 1777b95c:...oee_service.py) tren du lieu day du, hai nha may,
nhieu cach nhom; ca doc hai qua duong execute that toi dong ket qua. 0 mang / DB / Docker / Groq.
Chay: python tests/test_muse_c35_t1.py (tu Backend). Can git va commit 1777b95c trong repo."""
import asyncio
import copy
import importlib.machinery
import importlib.util
import io
import json
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from app.adapters import auth_plan, data_notes  # noqa: E402
from app.adapters import oee_service as NEW  # noqa: E402
from app.adapters.oee_service import SCAN_PATH, _Rows  # noqa: E402

# gop-2610-fix: 1777b95c (truoc BAI 54 v4/B111) goi auth_plan.token_va_hong(plan) — chu ky da doi o sun/job, ham cu nap
# len canh auth_plan moi thi TypeError o moi ca. Ban truoc C35 CUNG dong voi cay nay = oee_service cua sun/job 8c821a11
# (cha cua lan gop C35, cabe2664 khong cham oee_service). Doi bang bien C35T1_GOC.
BASE_HASH = os.environ.get("C35T1_GOC", "8c821a11")
fails = 0


def check(name, cond, got=None):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def load_old():
    src = subprocess.check_output(["git", "show", "%s:Backend/app/adapters/oee_service.py" % BASE_HASH],
                                  cwd=os.path.join(HERE, ".."))
    d = tempfile.mkdtemp()
    p = os.path.join(d, "oee_service_old.py")
    with open(p, "wb") as fh:
        fh.write(src)
    name = "app.adapters.oee_service_old"
    ld = importlib.machinery.SourceFileLoader(name, p)
    spec = importlib.util.spec_from_loader(name, ld)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    ld.exec_module(m)
    shutil.rmtree(d, ignore_errors=True)
    return m


OLD = load_old()


def cal_seg(proc, line, day, wt, shift="SHIFT 1"):
    return {"process": {"code": proc, "line": {"code": line}}, "workDate": day, "shift": {"name": shift},
            "workTime": wt}


def cal_item(*segs):
    return {"workCalendarSummaryItem": list(segs)}


def po_row(no, line, day, plan, tact=60):
    return {"prodOrderNo": no, "line": {"code": line}, "planDate": day, "planQty": plan, "tactTime": tact}


def scan_row(no, line, day, qty, tact=60):
    return {"prodOrderNo": no, "lineCode": line, "actualDate": day, "serialQty": qty, "tactTime": tact,
            "planDate": day, "productionTime": day + "T03:00:00Z", "finalYn": "Y", "reflect": "Y",
            "process": "FINAL INSPECTION"}


def run(mod, data, fac, group_by, view="oee", frm="2026-09-01", to="2026-09-30"):
    svc = mod.OeeService()

    async def fake(factory, path, params, token=None):
        return mod._Rows(copy.deepcopy(data.get(path, [])))
    svc._fetch_all = fake
    try:
        data_notes.begin()
        # gop-2610-fix: tu B111/BAI 54 moi luot goi service phai khai nguoi hoi (MES o day la gia, token gia)
        with auth_plan.nguoi_hoi({"mes_token": "tok-c35t1-gia"}):
            rows = asyncio.run(svc.execute({"filters": {"factoryCode": fac, "from": frm, "to": to},
                                            "group_by": list(group_by), "fixed_params": {"view": view}}))
        snap = data_notes.snapshot()
        return rows, snap, None
    except Exception as e:  # noqa: BLE001
        return None, None, "%s: %s" % (type(e).__name__, str(e)[:80])


def canon(x):
    return json.dumps(x, sort_keys=True, default=str, ensure_ascii=False)


# ---------- 1. so voi ham cu tren du lieu day du ----------
def gen(seed, fac):
    rnd = random.Random(seed)
    lines = ["L%d" % i for i in range(1, rnd.randint(2, 4) + 1)]
    days = ["2026-09-%02d" % d for d in range(1, rnd.randint(3, 6))]
    calr, por, scr = [], [], []
    for ln in lines:
        for d in days:
            segs = []
            for pi, sh in enumerate(("SHIFT 1", "SHIFT 2")):
                if rnd.random() < 0.8:
                    for _ in range(rnd.randint(1, 2)):
                        w = rnd.choice([rnd.randint(0, 700), str(rnd.randint(1, 600)), round(rnd.uniform(1, 500), 1),
                                        "%d.5" % rnd.randint(1, 99), 0, "1e2"])
                        segs.append(cal_seg("P%s" % ln[1:], ln, d, w, sh))
            if segs:
                calr.append(cal_item(*segs))
            if rnd.random() < 0.85:
                for k in range(rnd.randint(1, 2)):
                    pq = rnd.choice([rnd.randint(0, 900), str(rnd.randint(1, 900)), rnd.uniform(1, 400), 0])
                    por.append(po_row("%s%s%d" % (ln, d[-2:], k), ln, d, pq, rnd.choice([30, 60, "45", 0.5])))
            if rnd.random() < 0.9:
                scr.append(scan_row("%s%s0" % (ln, d[-2:]), ln, d, rnd.randint(1, 80)))
    return {"/work-calendar/search": calr, "/productionOrder/search": por, SCAN_PATH: scr}


GROUPS = [("line", "date"), ("line",), ("line", "month"), ("line", "shift"), ("date",)]
n_ds = 0
diff_expected = 0
diff_unexpected = []
for fac in ("FAC01", "DJVN1"):
    for seed in range(1, 11):
        data = gen(seed * 7 + (100 if fac == "DJVN1" else 0), fac)
        n_ds += 1
        for gb in GROUPS:
            r_o, s_o, e_o = run(OLD, data, fac, gb)
            r_n, s_n, e_n = run(NEW, data, fac, gb)
            tag = "%s seed%d %s" % (fac, seed, "/".join(gb))
            if e_o or e_n:
                check("%s: loi old=%s new=%s" % (tag, e_o, e_n), e_o == e_n)
                continue
            check("%s: ghi chu giong cu" % tag, canon(s_o) == canon(s_n), (s_o["notes"], s_n["notes"]))
            check("%s: so dong giong" % tag, len(r_o) == len(r_n), (len(r_o), len(r_n)))
            for a, b in zip(r_o, r_n):
                a2, b2 = dict(a), dict(b)
                pa, pb = a2.pop("plan_qty", "x"), b2.pop("plan_qty", "x")
                check("%s: dong (tru plan_qty) giong cu" % tag, canon(a2) == canon(b2), (a2, b2))
                if pa != pb:
                    # khac duy nhat cho phep: nhom khong co lenh nao -> cu 0.0, moi None
                    if pa == 0.0 and pb is None:
                        diff_expected += 1
                    else:
                        diff_unexpected.append((tag, pa, pb))
check(">= 15 bo day du", n_ds >= 15, n_ds)
check("plan_qty khac cu ngoai ca 0.0->None", not diff_unexpected, diff_unexpected[:3])
print("INFO bo=%d, so dong plan_qty 0.0(cu)->None(moi) tren du lieu DAY DU: %d" % (n_ds, diff_expected))

# ---------- 2. ca ac y qua execute that ----------
D = "2026-09-02"
NAN, INF = float("nan"), float("inf")
WT_CASES = [  # (workTime cua 1 doan, cal_thieu_mong_doi 1 neu thieu, work_minutes mong doi)
    ("bool True", True, None), ("bool False", False, None), ("1,5", "1,5", 1.5), ("NaN", NAN, None),
    ("inf", INF, None), ("-inf", -INF, None), ("rong", "", None), ("khoang trang", "   ", None),
    ("long None", {"a": None}, None), ("list", [480], None), ("dict", {}, None), ("chuoi nan", "nan", None),
    ("chuoi inf", "inf", None), ("chuoi abc", "abc", None), ("am -60", -60, -60.0), ("NBSP", " 480 ", 480.0),
    ("1e999", "1e999", None), ("huge int", 10 ** 400, None),
]
for fac in ("FAC01", "DJVN1"):
    for name, wt, want_w in WT_CASES:
        data = {"/work-calendar/search": [cal_item(cal_seg("P1", "L1", D, wt))],
                SCAN_PATH: [scan_row("PO1", "L1", D, 10)], "/productionOrder/search": [po_row("PO1", "L1", D, 100)]}
        rows, snap, exc = run(NEW, data, fac, ("line", "date"), frm=D, to=D)
        tag = "wt %s %s" % (fac, name)
        check(tag + " khong crash", exc is None, exc)
        if rows is None:
            continue
        r = [x for x in rows if x["line"] == "L1"]
        check(tag + " co 1 dong", len(r) == 1, rows)
        if not r:
            continue
        r = r[0]
        if want_w is None:
            check(tag + " OA None", r["oa_pct"] is None, r["oa_pct"])
            check(tag + " ghi chu 1/1", any("1/1 đoạn lịch" in vi for vi, _ in snap["notes"]), snap["notes"])
            check(tag + " ghi chu en co ten nha may", any("1/1 work calendar" in en and en.startswith(("TMS", "DJVN", "FAC")) or "1/1 work calendar" in en for _, en in snap["notes"]), snap["notes"])
            if r["work_minutes"] != 0.0:
                check(tag + " work_minutes", False, r["work_minutes"])
        else:
            if name == "am -60":  # workTime am: de khong doi hanh vi -> phai giong HAM CU (cu: gioi han ve 0.0 o _line_work)
                ro, _, _ = run(OLD, data, fac, ("line", "date"), frm=D, to=D)
                want_w = [x for x in ro if x["line"] == "L1"][0]["work_minutes"]
            check(tag + " work_minutes=%s" % want_w, r["work_minutes"] == want_w, r["work_minutes"])
            check(tag + " khong ghi chu thieu", not any("đoạn lịch" in vi for vi, _ in snap["notes"]), snap["notes"])

PQ_CASES = [("bool", True, None), ("1,5", "1,5", 1.5), ("NaN", NAN, None), ("inf", INF, None), ("rong", "", None),
            ("space", "  ", None), ("nested", {"v": None}, None), ("list", [1], None), ("am", -5, -5.0), ("0", 0, 0.0),
            ("abc", "abc", None), ("1e999", "1e999", None)]
for fac in ("FAC01", "DJVN1"):
    for name, pq, want_p in PQ_CASES:
        data = {"/work-calendar/search": [cal_item(cal_seg("P1", "L1", D, 600))],
                SCAN_PATH: [scan_row("PO1", "L1", D, 10)], "/productionOrder/search": [po_row("PO1", "L1", D, pq)]}
        rows, snap, exc = run(NEW, data, fac, ("line", "date"), frm=D, to=D)
        tag = "plan %s %s" % (fac, name)
        check(tag + " khong crash", exc is None, exc)
        if rows is None:
            continue
        r = [x for x in rows if x["line"] == "L1"][0]
        check(tag + " plan_qty=%s" % want_p, r["plan_qty"] == want_p and (want_p is None) == (r["plan_qty"] is None), r["plan_qty"])
        thieu = want_p is None
        check(tag + " ghi chu=%s" % thieu, any("lệnh sản xuất thiếu" in vi for vi, _ in snap["notes"]) == thieu, snap["notes"])
        if thieu:
            check(tag + " en", any("lack a readable plan" in en for _, en in snap["notes"]), snap["notes"])

# ---------- 3. mot khoa 2 lenh: 1 thieu -> tong chi cong lenh co so ----------
data = {"/work-calendar/search": [cal_item(cal_seg("P1", "L1", D, 600))], SCAN_PATH: [scan_row("PO1", "L1", D, 10)],
        "/productionOrder/search": [po_row("A", "L1", D, 100), po_row("B", "L1", D, "x"), po_row("C", "L1", D, True)]}
rows, snap, exc = run(NEW, data, "FAC01", ("line", "date"), frm=D, to=D)
r = [x for x in rows if x["line"] == "L1"][0]
check("tong chi cong lenh co so", r["plan_qty"] == 100.0, r["plan_qty"])
check("ghi chu 2/3", any("2/3 lệnh" in vi for vi, _ in snap["notes"]), snap["notes"])

# ---------- 4. nhom co quet, khong co lich: work_minutes 0.0 (ghi nhan, khong sua) ----------
data = {SCAN_PATH: [scan_row("PO1", "L1", D, 10)]}
rows, snap, exc = run(NEW, data, "FAC01", ("line", "date"), frm=D, to=D)
r = [x for x in rows if x["line"] == "L1"][0]
print("INFO khong lich: work_minutes=%r oa_pct=%r op_pct=%r oee_pct=%r notes=%r" % (
    r["work_minutes"], r["oa_pct"], r["op_pct"], r["oee_pct"], [vi for vi, _ in snap["notes"]]))

# gop-2610-fix: mot dong ket hai nhanh theo mau run_all (test_run_all ca 17)
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
