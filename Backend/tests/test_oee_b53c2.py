# -*- coding: utf-8 -*-
"""B53c2 — ghi chu OEE/OP '> 100%' so tren so DA lam tron, neu dung nguyen nhan.
Bat bien: dung-sai cua 'vuot 100%' (OP/OA/OEE/OQ) quyet dinh tren round(v, 2) — dung
so nguoi dung thay; nguyen nhan suy tu chi so nao vuot that (OA: loss am, OQ: loi am,
con lai: lich). Diem chan duy nhat: _op_vuot trong oee_service.py.
Lach: (1) bien lam tron 100.004/100.005/100.0049999/99.999; (2) NaN/inf/bool/chuoi/None;
(3) OA > 100 nhung OP <= 100; (4) nhieu nhom cung vuot, nguyen nhan khac nhau.
Loi ghi chu doc tu chinh dich vu (snapshot/warnings), khong tu bia chuoi.
Chay: python tests/test_oee_b53c2.py (tu Backend). Viet TRUOC code sua: phai DO tren
goc o ca 100.004 (ham _op_vuot va duong kho) va ca OA.
"""
import asyncio
import contextlib
import io
import math
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

os.environ["OEE_API_TOKEN"] = "BIMATTOKEN123"
os.environ["EXTERNAL_API_BASE_URL"] = "http://10.9.8.7:9999"
os.environ.pop("MES_FACTORY_BASE_URLS", None)

from app.adapters import data_notes  # noqa: E402
from app.adapters import oee_service as osv  # noqa: E402
from app.adapters.oee_service import OeeService, SCAN_PATH, _Rows, _op_vuot, _ghi_chu_op_line  # noqa: E402

fails = 0


def check(name, cond, got=None):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def _dich_vu(ly_do):
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:
        return contextlib.nullcontext()
    f = getattr(_ap, "dich_vu", None)
    return f("kiem_thu: " + ly_do) if f else contextlib.nullcontext()


def _chay_dich_vu(coro):
    with _dich_vu(os.path.basename(__file__) + ": goi thang adapter"):
        return asyncio.run(coro)


# ---- duong goi cong khai: execute voi du lieu gia (mau test_oee_b53c.py) ----
def cal(line, proc, day, shift, minutes):
    return {"workCalendarSummaryItem": [{"process": {"code": proc, "line": {"code": line}}, "workDate": day,
                                         "shift": {"name": shift}, "workTime": minutes}]}


def scan(no, line, day, qty, tact):
    return {"prodOrderNo": no, "lineCode": line, "actualDate": day, "serialQty": qty, "tactTime": tact,
            "finalYn": "Y", "reflect": "Y"}


def ba00(qtys, tact=60, line="BA00", proc="BA00-P1", minutes=450, cal_day="2026-08-14",
         days=("2026-08-14",)):
    return {
        "/work-calendar/search": [cal(line, proc, cal_day, "SHIFT 1", minutes)],
        SCAN_PATH: [scan("PO-%s" % line, line, d, q, tact) for d, q in zip(days, qtys)],
    }


def run(data, group_by, factory="FAC01", d_from="2026-08-01", d_to="2026-08-31"):
    async def go():
        data_notes.begin()
        svc = OeeService()

        async def fake(factory_, path, params, token=None):
            return _Rows(data.get(path, []))

        svc._fetch_all = fake
        rows = await svc.execute({"filters": {"factoryCode": factory, "from": d_from, "to": d_to},
                                 "group_by": list(group_by), "fixed_params": {"view": "oee"}})
        # ko phai doc trong cung context voi begin() (asyncio.run chep ngu canh)
        ko = "\n".join(data_notes.warnings(False, False, lang="ko"))
        return rows, data_notes.snapshot(), ko
    return _chay_dich_vu(go())


# ---- duong _view_oee truc tiep (OA > 100 khong qua duoc execute: doan dung am bi loai) ----
def vdata(groups):
    """groups: list (line, proc, w, loss, ideal, qty, defects)."""
    cal, pl, ll, sc, df = {}, {}, [], [], []
    for line, proc, w, loss, ideal, qty, defects in groups:
        cal[(proc, "2026-08-14", "SHIFT 1")] = w
        pl[proc] = line
        ll.append({"line": line, "process": proc, "date": "2026-08-14", "shift": "SHIFT 1", "minutes": loss})
        sc.append({"line": line, "date": "2026-08-14", "po": "PO", "qty": qty,
                   "ideal_minutes": ideal, "no_tact_qty": 0})
        if defects:
            df.append({"line": line, "date": "2026-08-14", "qty": defects})
    return {"cal_proc": cal, "proc_line": pl, "line_loss": ll, "mc_loss": [], "po": [],
            "defects": df, "scans": sc, "scan_rows": len(sc)}


def view(groups):
    data_notes.begin()
    rows = OeeService()._view_oee(vdata(groups), ["line", "month"])
    return rows, data_notes.snapshot()


def vuot(snap):
    """Ghi chu vuot 100% that (co '> 100%'); ghi chu am (OA/OQ am) khong co cum nay."""
    return [(vi, en) for vi, en in snap["notes"] if "> 100%" in vi]


def ko_text():
    return "\n".join(data_notes.warnings(False, False, lang="ko"))


# ------------------------------------------------------------------ A. ham quyet dinh
for v, mong in ((100.004, False), (100.005, False), (100.0049999, False), (99.999, False),
                 (100.0, False), (100.006, True), (100.01, True), (101, True),
                 (float("nan"), False), (float("inf"), False), (float("-inf"), False),
                 (True, False), (False, False), ("100.5", False), (None, False)):
    check("_op_vuot %r -> %s" % (v, mong), _op_vuot(v) is mong, _op_vuot(v))


# ------------------------------------------------------------------ B. B60 truc tiep
def b60(op):
    data_notes.begin()
    _ghi_chu_op_line([{"line": "BA00", "op_pct": op}], "FAC01")
    return data_notes.snapshot()["notes"]


for op in (100.004, 100.005, 100.0049999):
    check("B60 OP %s: khong ghi chu" % op, b60(op) == [], b60(op))
for op in (100.006, 100.01):
    n = b60(op)
    check("B60 OP %s: co ghi chu BA00 vuot" % op, any("BA00" in vi and "vượt 100" in vi for vi, _ in n), n)


# ------------------------------------------------------------------ C. duong kho truc tiep
def kho(op):
    data_notes.begin()
    OeeService._dw_oee_after([{"line": "L1", "month": "2026-08", "date": "2026-08-14", "op_pct": op}], "FAC01")
    return data_notes.snapshot()["notes"]


for op in (100.004, 100.005, 100.0049999):
    check("kho OP %s: khong ghi chu" % op, kho(op) == [], kho(op))
for op in (None, "100.5", float("nan")):
    try:
        n = kho(op)
        check("kho OP %r: khong ghi chu, khong nem" % (op,), n == [], n)
    except Exception as e:  # noqa: BLE001
        check("kho OP %r: khong nem" % (op,), False, e)
n = kho(100.006)
check("kho OP 100.006: ghi chu 100,01% (vi)", any("OP 100,01%" in vi for vi, _ in n), n)
check("kho OP 100.006: ghi chu 100.01% (en)", any("OP 100.01%" in en for _, en in n), n)


# ------------------------------------------------------------------ D. duong cong khai execute
for qty, op_hien in ((450.018, 100.0), (450.0225, 100.0), (450.0224995, 100.0), (449.9955, 100.0)):
    rows, snap, _ko = run(ba00([qty]), ("line", "month"))
    check("execute qty %s: op_pct %s" % (qty, op_hien), rows and rows[0]["op_pct"] == op_hien, rows)
    check("execute qty %s: khong ghi chu vuot" % qty, vuot(snap) == [], snap["notes"])
rows, snap, ko = run(ba00([450.027]), ("line", "month"))
check("execute qty 450.027: op_pct 100.01", rows and rows[0]["op_pct"] == 100.01, rows)
ov = vuot(snap)
check("execute 100.006: ghi chu OP 100,01% > 100% (vi)", ov and "OP 100,01% > 100%" in ov[0][0], ov)
check("execute 100.006: ghi chu OP 100.01% > 100% (en)", ov and "OP 100.01% > 100%" in ov[0][1], ov)
check("execute 100.006: ghi chu ko", "OP 100.01% > 100%" in ko, ko)


# ------------------------------------------------------------------ E. OA > 100, OP <= 100
rows, snap = view([("BA00", "P1", 450, -225, 540, 540, 0)])
check("OA: oa 150, op 80, oee 120", rows and (rows[0]["oa_pct"], rows[0]["op_pct"], rows[0]["oee_pct"]) == (150.0, 80.0, 120.0), rows)
ov = vuot(snap)
check("OA: ghi chu OA 150,00% vi tong dung am (vi)", ov and "OA 150,00% > 100% vì tổng phút dừng âm (-225 phút)" in ov[0][0], ov)
check("OA: ghi chu OA 150.00% (en)", ov and "OA 150.00% > 100% because total stop minutes are negative (-225 min)" in ov[0][1], ov)
check("OA: khong noi chung lich (vi)", ov and "lịch làm việc" not in ov[0][0], ov)
check("OA: ket luan dung may (vi)", ov and ov[0][0].endswith("kiểm tra dữ liệu dừng máy."), ov)
ko = ko_text()
check("OA: ghi chu ko", "OA 150.00% > 100%" in ko and "총 정지 시간이 음수여서" in ko and "설비 정지 데이터" in ko, ko)


# ------------------------------------------------------------------ F. OQ > 100, OP <= 100
rows, snap = view([("BA00", "P1", 450, 0, 450, 100, -50)])
check("OQ: oa 100, op 100, oq 150, oee 150", rows and (rows[0]["oa_pct"], rows[0]["op_pct"], rows[0]["oq_pct"], rows[0]["oee_pct"]) == (100.0, 100.0, 150.0, 150.0), rows)
ov = vuot(snap)
check("OQ: ghi chu OQ 150,00% vi loi am (vi)", ov and "OQ 150,00% > 100% vì số lỗi âm (-50)" in ov[0][0], ov)
check("OQ: ghi chu OQ 150.00% (en)", ov and "OQ 150.00% > 100% because the defect count is negative (-50)" in ov[0][1], ov)
check("OQ: ket luan du lieu loi (vi)", ov and ov[0][0].endswith("kiểm tra dữ liệu lỗi."), ov)
ko = ko_text()
check("OQ: ghi chu ko", "OQ 150.00% > 100%" in ko and "불량 수가 음수여서" in ko and "불량 데이터" in ko, ko)


# ------------------------------------------------------------------ G. OA bien 100.004: tron ve 100 -> khong phai nguyen nhan
rows, snap = view([("BA00", "P1", 450, -0.018, 450.018, 450.018, 0)])
check("OA bien: oa/oee hien 100.0", rows and rows[0]["oa_pct"] == 100.0 and rows[0]["oee_pct"] == 100.0, rows)
check("OA bien: khong ghi chu vuot", vuot(snap) == [], snap["notes"])


# ------------------------------------------------------------------ H. nhieu nhom, nguyen nhan khac nhau
rows, snap = view([("BA00", "P1", 450, -225, 540, 540, 0), ("BA01", "P2", 450, 0, 900, 900, 0)])
ov = vuot(snap)
check("2 nhom: 1 ghi chu gop", len(ov) == 1, ov)
check("2 nhom: ca OA lan OP (vi)", ov and "OA 150,00%" in ov[0][0] and "OP 200,00%" in ov[0][0], ov)
check("2 nhom: ket luan ca lich lan dung may (vi)", ov and ov[0][0].endswith("kiểm tra lịch làm việc và dữ liệu dừng máy."), ov)
check("2 nhom: ket luan (en)", ov and ov[0][1].endswith("check the work calendar and the stop-time data."), ov)
ko = ko_text()
check("2 nhom: ket luan (ko)", "근무 일정" in ko and "설비 정지 데이터" in ko, ko)
rows, snap = view([("BA00", "P1", 450, -225, 540, 540, 0), ("BA01", "P2", 450, 0, 900, 900, 0),
                    ("BA02", "P3", 450, 0, 450, 100, -50)])
ov = vuot(snap)
check("3 nhom: 1 ghi chu gop, du 3 muc", len(ov) == 1 and all(s in ov[0][0] for s in ("BA00 / 2026-08 OEE", "BA01 / 2026-08 OP", "BA02 / 2026-08 OEE")), ov)
check("3 nhom: ket luan du 3 nguyen nhan (vi)", ov and all(s in ov[0][0] for s in ("lịch làm việc", "dữ liệu dừng máy", "dữ liệu lỗi")), ov)
check("3 nhom: ket luan du 3 nguyen nhan (en)", ov and all(s in ov[0][1] for s in ("the work calendar", "the stop-time data", "the defect data")), ov)
ko = ko_text()
check("3 nhom: ket luan du 3 nguyen nhan (ko)", all(s in ko for s in ("근무 일정", "설비 정지 데이터", "불량 데이터")), ko)
rows, snap = view([("BA00", "P1", 450, -225, 540, 540, 0), ("BA02", "P3", 450, 0, 450, 100, -50)])
ov = vuot(snap)
check("2 nhom OA+OQ: ket luan khong lich (vi)", ov and ov[0][0].endswith("kiểm tra dữ liệu dừng máy và dữ liệu lỗi.") and "lịch làm việc" not in ov[0][0], ov)

print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
