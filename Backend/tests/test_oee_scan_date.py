# -*- coding: utf-8 -*-
"""B08d — OEE cua Sun theo NGAY QUET (production-result/details/search), khong con theo planDate cua lenh.

Kiem: lenh ke hoach 30/08 quet 02/09 + 03/09 roi dung ngay quet; quet 01:00 VN thuoc ngay SX hom truoc theo
actualDate (khong theo gio quet); lenh ngoai khoang ke hoach lay tact trong dong quet; luot quet khong co tact
-> OP trong kem ghi chu; bi cat -> OP/OQ trong; loi theo defectDate; ke hoach theo planDate; view loss khong tai
luot quet; _fetch_all nhan list (MES bo qua page/size) -> mot luot, khong cat; ghi chu pham vi mot dong, chi khi co
so OEE (ca bang ghep OEE cua planner); fixture that (tham do 27/09) doc dung.

0 luot MES / Groq: _fetch_all va mes_gateway.request deu bi thay. Chay: python tests/test_oee_scan_date.py (tu Backend).
"""
import asyncio
import io
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, mes_gateway, oee_service  # noqa: E402
from app.adapters.oee_service import OeeService, SCAN_PATH, _Rows  # noqa: E402

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "mes_production_result_b08d.json")
fails = 0


def check(name, cond, got=None):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def cal(line, proc, day, minutes):
    return {"workCalendarSummaryItem": [{"process": {"code": proc, "line": {"code": line}}, "workDate": day,
                                         "shift": {"name": "SHIFT 1"}, "workTime": minutes}]}


def po(no, line, plan_date, plan_qty, tact):
    return {"prodOrderNo": no, "line": {"code": line}, "planDate": plan_date, "planQty": plan_qty,
            "actualQty": 99999, "tactTime": tact}


def scan(no, line, actual_date, qty, tact, plan_date, t="2026-09-02T03:00:00Z", **kw):
    r = {"prodOrderNo": no, "lineCode": line, "actualDate": actual_date, "serialQty": qty, "tactTime": tact,
         "planDate": plan_date, "productionTime": t, "finalYn": "Y", "reflect": "Y", "process": "FINAL INSPECTION"}
    r.update(kw)
    return r


def defect(line, day, qty):
    return {"processDefect": {"workStation": {"process": {"line": {"code": line}}}, "defectDate": day,
                              "defectQty": qty}}


def make(data, scan_cut=0, defect_cut=0):
    """OeeService voi _fetch_all gia: tra du lieu theo path, ghi lai moi lan goi."""
    svc = OeeService()
    calls = []

    async def fake(factory, path, params, token=None):
        calls.append((path, dict(params)))
        rows = _Rows(data.get(path, []))
        if path == SCAN_PATH:
            rows.truncated = scan_cut
        if path == "/process-defect/search-v2":
            rows.truncated = defect_cut
        return rows

    svc._fetch_all = fake
    return svc, calls


def run(svc, frm, to, group_by=("line", "date"), view="oee"):
    async def go():
        data_notes.begin()
        rows = await svc.execute({"filters": {"factoryCode": "FAC01", "from": frm, "to": to},
                                  "group_by": list(group_by), "fixed_params": {"view": view}})
        return rows, data_notes.snapshot()
    return asyncio.run(go())


def by(rows):
    return {(r["line"], r.get("date")): r for r in rows}


BASE = {
    "/work-calendar/search": [cal("L1", "P1", "2026-09-02", 600), cal("L1", "P1", "2026-09-03", 600),
                              cal("L2", "P2", "2026-09-02", 480)],
    "/productionOrder/search": [
        # PO2 ke hoach 02/09 trong khoang: tact 30 lay tu productionOrder, KHONG lay 999 cua dong quet
        po("PO2", "L1", "2026-09-02", 100, 30),
    ],
    "/process-defect/search-v2": [defect("L1", "2026-09-02", 2), defect("L1", "2026-09-10", 50)],
    SCAN_PATH: [
        # PO1 ke hoach 30/08 (ngoai khoang, khong co trong productionOrder) -> tact 60 lay tu dong quet
        scan("PO1", "L1", "2026-09-02", 10, 60, "2026-08-30"),
        scan("PO1", "L1", "2026-09-03", 5, 60, "2026-08-30"),
        # quet 01:00 VN ngay 03/09 (= 18:00Z 02/09), MES ghi actualDate 02/09 -> thuoc 02/09
        scan("PO1", "L1", "2026-09-02", 4, 60, "2026-08-30", t="2026-09-02T18:00:00Z"),
        # PO1 quet 31/08: ngoai ky -> bo
        scan("PO1", "L1", "2026-08-31", 1000, 60, "2026-08-30"),
        scan("PO2", "L1", "2026-09-03", 20, 999, "2026-09-02"),
        # PO4 ke hoach 04/09 (sau ky 1 ngay) quet truoc 03/09 -> tinh vao 03/09
        scan("PO4", "L1", "2026-09-03", 3, 60, "2026-09-04"),
        # L2: lenh khong co tact o ca hai nguon
        scan("PO3", "L2", "2026-09-02", 7, None, "2026-09-01"),
        # tram giua (finalYn N) / luot huy: khong dem
        scan("PO2", "L1", "2026-09-03", 500, 30, "2026-09-02", finalYn="N"),
        scan("PO2", "L1", "2026-09-03", 300, 30, "2026-09-02", cancelReason="X"),
    ],
}

# 1. Ngay quet, tact dung lenh, dem dem theo actualDate, ngoai ky / tram giua / huy bi bo
svc, calls = make(BASE)
rows, snap = run(svc, "2026-09-01", "2026-09-03")
t = by(rows)
r2, r3 = t.get(("L1", "2026-09-02")), t.get(("L1", "2026-09-03"))
check("co dong L1 02/09 + 03/09", r2 is not None and r3 is not None, sorted(t))
if r2 and r3:
    check("san luong 02/09 = 10 + 4 (quet 01:00 theo actualDate)", r2["actual_qty"] == 14, r2["actual_qty"])
    check("san luong 03/09 = 5 + 20 + 3 (khong tram giua, khong huy)", r3["actual_qty"] == 28, r3["actual_qty"])
    check("ideal 02/09 = 14 x 60s = 14 phut", r2["ideal_minutes"] == 14.0, r2["ideal_minutes"])
    check("ideal 03/09 = 5x60s + 20x30s (tact PO2 tu productionOrder) + 3x60s = 18 phut", r3["ideal_minutes"] == 18.0,
          r3["ideal_minutes"])
    check("OP 02/09 = 14/600", r2["op_pct"] == round(14 / 600 * 100, 2), r2["op_pct"])
    check("OP 03/09 = 18/600", r3["op_pct"] == round(18 / 600 * 100, 2), r3["op_pct"])
    # 2. Ke hoach theo planDate: PO2 planDate 02/09 du quet 03/09
    check("plan theo planDate 02/09 = 100", r2["plan_qty"] == 100, r2["plan_qty"])
    check("plan 03/09 = 0", r3["plan_qty"] == 0, r3["plan_qty"])
    # 3. Loi theo defectDate: 2 loi 02/09; loi 10/09 ngoai ky khong gan
    check("loi 02/09 = 2", r2["defect_count"] == 2, r2["defect_count"])
    check("OQ 02/09 = (14-2)/14", r2["oq_pct"] == round(12 / 14 * 100, 2), r2["oq_pct"])
    check("OQ 03/09 = 100", r3["oq_pct"] == 100.0, r3["oq_pct"])
    check("OEE 02/09 co so", r2["oee_pct"] is not None)
    check("khong con actualQty cua lenh (99999)", r2["actual_qty"] != 99999 and r3["actual_qty"] != 99999)
check("khong dong ngay 31/08", ("L1", "2026-08-31") not in t, sorted(t))

# 4. Luot quet khong co tact -> OP trong, OA/OQ van co, co ghi chu
l2 = t.get(("L2", "2026-09-02"))
check("L2 co dong", l2 is not None, sorted(t))
if l2:
    check("L2 OP None (thieu tact)", l2["op_pct"] is None, l2["op_pct"])
    check("L2 OEE None", l2["oee_pct"] is None, l2["oee_pct"])
    check("L2 OA van co", l2["oa_pct"] == 100.0, l2["oa_pct"])
    check("L2 san luong van dem", l2["actual_qty"] == 7, l2["actual_qty"])
notes = [vi for vi, _ in snap.get("notes", [])]
check("ghi chu thieu tact", any("tact" in n and "L2" in n for n in notes), notes)
scope = [n for n in notes if "2026-08-25" in n]
check("ghi chu pham vi: dung 1 dong, noi ro thieu lenh truoc 7 ngay",
      len(scope) == 1 and "có thể thiếu" in scope[0] and "7 ngày" in scope[0], notes)
check("ghi chu thieu tact gop 1 dong", len([n for n in notes if "tact" in n]) == 1, notes)
check("khong co canh bao cat", snap["truncated"] == [], snap["truncated"])

# 5. Tham so goi: lui 7 ngay theo planDate, loc finalYn/displayType, size rieng, ScreenId co path
sc = [c for c in calls if c[0] == SCAN_PATH]
check("goi luot quet dung 1 lan", len(sc) == 1, len(sc))
if sc:
    p = sc[0][1]
    check("from lui 7 ngay", p.get("from") == "2026-08-25", p.get("from"))
    check("to = cuoi ky + 1 (lenh ke hoach hom sau quet truoc)", p.get("to") == "2026-09-04", p.get("to"))
    check("displayType=actual, finalYn=Y, reflect=Y",
          (p.get("displayType"), p.get("finalYn"), p.get("reflect")) == ("actual", "Y", "Y"), p)
    check("factoryCode MES", p.get("factoryCode") == "FAC01", p.get("factoryCode"))
po_call = [c for c in calls if c[0] == "/productionOrder/search"]
check("productionOrder van theo ky", po_call and po_call[0][1].get("from") == "2026-09-01", po_call)
check("SCREEN_IDS co path", oee_service.SCREEN_IDS.get(SCAN_PATH) == "PP01010101")
check("header ScreenId", OeeService()._headers(SCAN_PATH)["ScreenId"] == "PP01010101")

# 6. Luot quet bi cat -> OP/OQ trong ca bang, OA giu, ghi chu
svc, _ = make(BASE, scan_cut=1)
rows, snap = run(svc, "2026-09-01", "2026-09-03")
check("cat quet: OP None", all(r["op_pct"] is None for r in rows), [r["op_pct"] for r in rows])
check("cat quet: OQ None", all(r["oq_pct"] is None for r in rows), [r["oq_pct"] for r in rows])
check("cat quet: OA giu", any(r["oa_pct"] is not None for r in rows))
check("cat quet: ghi chu", any("bị cắt" in vi for vi, _ in snap["notes"]), snap["notes"])

# 7. Loi bi cat -> chi OQ trong
svc, _ = make(BASE, defect_cut=1)
rows, snap = run(svc, "2026-09-01", "2026-09-03")
r2 = by(rows).get(("L1", "2026-09-02"))
check("cat loi: OQ None, OP giu", r2 and r2["oq_pct"] is None and r2["op_pct"] is not None, r2)
check("cat loi: ghi chu OQ", any(vi.startswith("OQ") for vi, _ in snap["notes"]), snap["notes"])

# 8. View loss khong tai luot quet (nang, khong can)
svc, calls = make(BASE)
_, snap = run(svc, "2026-09-01", "2026-09-03", group_by=("line",), view="loss_line")
check("loss_line khong goi luot quet", not any(c[0] == SCAN_PATH for c in calls), [c[0] for c in calls])
check("loss_line khong ghi chu pham vi", snap["notes"] == [], snap["notes"])

# 8b. Ghi chu pham vi chi khi co so OEE: khong co luot quet / lich -> khong so -> khong ghi chu
svc, _ = make({"/work-calendar/search": BASE["/work-calendar/search"]})
rows, snap = run(svc, "2026-09-01", "2026-09-03")
check("khong luot quet: OP 0 van la so", any(r["op_pct"] == 0 for r in rows), rows)
svc, _ = make({})
rows, snap = run(svc, "2026-09-01", "2026-09-03")
check("khong so OEE -> khong ghi chu pham vi", not any("có thể thiếu" in vi for vi, _ in snap["notes"]), snap["notes"])


def run_plan(svc, plan):
    async def go():
        data_notes.begin()
        rows = await svc.execute(plan)
        return rows, data_notes.snapshot()
    return asyncio.run(go())


svc, _ = make(BASE)
rows, snap = run_plan(svc, {"filters": {"factoryCode": "FAC01", "from": "2026-09-01", "to": "2026-09-03"},
                            "group_by": ["line"], "fixed_params": {"view": "oee"}, "defer_scope_note": True})
check("defer_scope_note -> service khong tu ghi", not any("có thể thiếu" in vi for vi, _ in snap["notes"]),
      snap["notes"])

# 9. Gom theo line (khong ngay): cong ca ky
svc, _ = make(BASE)
rows, _ = run(svc, "2026-09-01", "2026-09-03", group_by=("line",))
l1 = by(rows).get(("L1", None))
check("L1 ca ky = 42", l1 and l1["actual_qty"] == 42, l1)
check("L1 ca ky ideal 32 phut", l1 and l1["ideal_minutes"] == 32.0, l1)

# 10. Warnings in ghi chu (vi/en)
data_notes.begin()
data_notes.mark_note("Ghi chú A", "Note A")
data_notes.mark_note("Ghi chú A", "Note A")
check("warnings vi 1 dong", data_notes.warnings(True, False) == ["ℹ️ Ghi chú A"], data_notes.warnings(True, False))
check("warnings en", data_notes.warnings(False, False) == ["ℹ️ Note A"])


# 11. _fetch_all voi list (MES bo qua page/size, tham do 27/09): mot lan goi, khong danh dau cat
class Resp:
    def __init__(self, body):
        self.status_code, self._b, self.text = 200, body, ""

    def json(self):
        return self._b

    def raise_for_status(self):
        pass


def fetch(n):
    sent = []

    async def req(method, url, params=None, headers=None, timeout=None):
        sent.append(dict(params))
        return Resp({"data": [{"i": i} for i in range(n)]})

    old = mes_gateway.request
    mes_gateway.request = req
    try:
        async def go():
            data_notes.begin()
            items = await OeeService()._fetch_all("FAC01", SCAN_PATH, {"from": "x%d" % n})
            return items, data_notes.snapshot()
        items, snap = asyncio.run(go())
    finally:
        mes_gateway.request = old
    return items, snap, sent


for n in (500, 4295):
    items, snap, sent = fetch(n)
    check("list %d dong: du, 1 luot, khong cat" % n,
          len(items) == n and items.truncated == 0 and snap["truncated"] == [] and len(sent) == 1, (len(items), sent))


# 11b. Bang san luong ghep OEE (planner): ghi chu pham vi chi khi that su gan so
def attach(prod_rows, oee_rows):
    from app.planner import planner as pl

    class Svc:
        async def execute(self, plan):
            check("planner hoan ghi chu", plan.get("defer_scope_note") is True, plan)
            return oee_rows

    import app.adapters.oee_service as osv
    old_get = osv.get_oee_service
    osv.get_oee_service = lambda: Svc()
    try:
        async def go():
            data_notes.begin()
            resp = {"data": prod_rows}
            plan = {"entity": "production", "filters": {"factoryCode": "FAC01", "from": "2026-09-01",
                                                        "to": "2026-09-03"}, "raw_query": "san luong theo line"}
            await pl.Planner._attach_real_oee(None, resp, plan)
            return resp, data_notes.snapshot()
        return asyncio.run(go())
    finally:
        osv.get_oee_service = old_get


resp, snap = attach([{"lineCode": "L1", "actual": 5}], [{"line": "L1", "oa_pct": 90.0, "op_pct": 50.0,
                                                          "oq_pct": 99.0, "oee_pct": 44.55}])
check("ghep: co cot OEE", resp["data"][0].get("OEE %") == 44.55, resp["data"][0])
check("ghep: 1 dong ghi chu pham vi", sum("có thể thiếu" in vi for vi, _ in snap["notes"]) == 1, snap["notes"])
resp, snap = attach([{"lineCode": "L9", "actual": 5}], [{"line": "L1", "oa_pct": 90.0, "op_pct": 50.0,
                                                          "oq_pct": 99.0, "oee_pct": 44.55}])
check("ghep khong khop dong nao -> khong ghi chu", not any("có thể thiếu" in vi for vi, _ in snap["notes"]),
      snap["notes"])

# 12. Fixture that (2 luot tham do 27/09): doc dung ten truong, loc actualDate trong ky
fx = json.load(open(FIXTURE, encoding="utf-8"))
check("fixture khong co email", "@" not in json.dumps(fx, ensure_ascii=False))
for fac, frm, to in (("TMS", "2026-08-01", "2026-08-02"), ("DJVN", "2026-07-01", "2026-07-02")):
    data = fx[fac]["data"]
    want = {}
    for x in data:
        if frm <= x["actualDate"] <= to:
            k = (x["lineCode"], x["actualDate"])
            want[k] = want.get(k, 0) + x["serialQty"]
    lines = sorted({x["lineCode"] for x in data})
    svc, _ = make({SCAN_PATH: data, "/work-calendar/search": [cal(ln, "P" + ln, frm, 600) for ln in lines]})
    rows, _ = run(svc, frm, to)
    got = {(r["line"], r["date"]): r["actual_qty"] for r in rows if r["actual_qty"]}
    check("fixture %s: san luong theo line x actualDate" % fac, got == want, (got, want))
    check("fixture %s: co dong bi loai (actualDate ngoai ky)" % fac,
          sum(want.values()) < sum(x["serialQty"] for x in data))
    check("fixture %s: moi dong co tact -> khong OP None vi tact" % fac,
          all(x.get("tactTime") for x in data))

# ================= Ca tester them (B08d vong 1) =================
import contextvars  # noqa: E402
import time as _time  # noqa: E402


def cal_day(line, day, minutes=600):
    return cal(line, "P" + line, day, minutes)


# T1. Luot quet dem 00-05h VN ranh gioi nam: quet 02:30 VN 01/01/2027 (19:30Z 31/12), MES ghi actualDate 31/12
svc, calls = make({
    "/work-calendar/search": [cal_day("L1", "2026-12-31")],
    SCAN_PATH: [scan("PY", "L1", "2026-12-31", 6, 60, "2026-12-31", t="2026-12-31T19:30:00Z"),
                scan("PY", "L1", "2027-01-01", 100, 60, "2026-12-31", t="2027-01-01T03:00:00Z")],
})
rows, _ = run(svc, "2026-12-31", "2026-12-31")
r = by(rows).get(("L1", "2026-12-31"))
check("T1 quet dem 01/01 thuoc 31/12 theo actualDate, 01/01 bi loai", r and r["actual_qty"] == 6, rows)
p = [c[1] for c in calls if c[0] == SCAN_PATH][0]
check("T1 ranh gioi nam: from 2026-12-24, to 2027-01-01", (p["from"], p["to"]) == ("2026-12-24", "2027-01-01"), p)

# T2. Hoi 1 ngay 01/01/2027: lookback qua nam cu, dong 31/12 bi loai
svc, calls = make({
    "/work-calendar/search": [cal_day("L1", "2027-01-01")],
    SCAN_PATH: [scan("PY", "L1", "2026-12-31", 6, 60, "2026-12-31"),
                scan("PZ", "L1", "2027-01-01", 4, 60, "2026-12-28")],
})
rows, _ = run(svc, "2027-01-01", "2027-01-01")
t = by(rows)
check("T2 01/01: chi dem luot quet 01/01 (lenh ke hoach 28/12)",
      t.get(("L1", "2027-01-01"), {}).get("actual_qty") == 4 and ("L1", "2026-12-31") not in t, rows)
p = [c[1] for c in calls if c[0] == SCAN_PATH][0]
check("T2 from = 2026-12-25", p["from"] == "2026-12-25", p)

# T3. Lenh khong tact: tact 0 / None / chuoi rac o ca hai nguon -> OP None; PO tact 0 nhung dong quet co tact -> dung
svc, _ = make({
    "/work-calendar/search": [cal_day("L1", "2026-09-02"), cal_day("L2", "2026-09-02"), cal_day("L3", "2026-09-02")],
    "/productionOrder/search": [po("A0", "L1", "2026-09-02", 10, 0), po("B0", "L2", "2026-09-02", 10, None),
                                po("C0", "L3", "2026-09-02", 10, 0)],
    SCAN_PATH: [scan("A0", "L1", "2026-09-02", 5, 0, "2026-09-02"),
                scan("B0", "L2", "2026-09-02", 5, "abc", "2026-09-02"),
                scan("C0", "L3", "2026-09-02", 6, "30", "2026-09-02")],
})
rows, snap = run(svc, "2026-09-02", "2026-09-02")
t = by(rows)
check("T3 tact 0 hai nguon -> OP None", t[("L1", "2026-09-02")]["op_pct"] is None, t[("L1", "2026-09-02")])
check("T3 tact chuoi rac -> OP None", t[("L2", "2026-09-02")]["op_pct"] is None, t[("L2", "2026-09-02")])
check("T3 PO tact 0, dong quet tact '30' -> ideal 3 phut, OP 0.5",
      t[("L3", "2026-09-02")]["ideal_minutes"] == 3.0 and t[("L3", "2026-09-02")]["op_pct"] == 0.5,
      t[("L3", "2026-09-02")])
nt = [vi for vi, _ in snap["notes"] if "tact" in vi]
check("T3 ghi chu thieu tact: 1 dong, 2 nhom, co L1 va L2, khong L3",
      len(nt) == 1 and "2 nhóm" in nt[0] and "L1" in nt[0] and "L2" in nt[0] and "L3" not in nt[0], nt)

# T4. Cung poNo quet tren nhieu line: san luong tach theo lineCode cua dong quet, tact lay theo lenh
svc, _ = make({
    "/work-calendar/search": [cal_day("L1", "2026-09-02"), cal_day("L2", "2026-09-02")],
    "/productionOrder/search": [po("P7", "L1", "2026-09-02", 50, 60)],
    SCAN_PATH: [scan("P7", "L1", "2026-09-02", 5, 999, "2026-09-02"),
                scan("P7", "L2", "2026-09-02", 3, 999, "2026-09-02")],
})
rows, _ = run(svc, "2026-09-02", "2026-09-02")
t = by(rows)
check("T4 cung poNo: L1=5, L2=3", t[("L1", "2026-09-02")]["actual_qty"] == 5 and t[("L2", "2026-09-02")]["actual_qty"] == 3,
      rows)
check("T4 cung poNo: ideal L2 = 3x60s (tact lenh, khong 999)", t[("L2", "2026-09-02")]["ideal_minutes"] == 3.0,
      t[("L2", "2026-09-02")])
check("T4 ke hoach van theo line cua lenh (L1 50, L2 0)",
      t[("L1", "2026-09-02")]["plan_qty"] == 50 and t[("L2", "2026-09-02")]["plan_qty"] == 0, rows)

# T5. actualDate ngoai khoang / rong / co gio / sai dinh dang
svc, _ = make({
    "/work-calendar/search": [cal_day("L1", "2026-09-02")],
    SCAN_PATH: [scan("Q", "L1", "2026-09-02T00:00:00", 2, 60, "2026-09-01"),
                scan("Q", "L1", None, 100, 60, "2026-09-01"),
                scan("Q", "L1", "", 100, 60, "2026-09-01"),
                scan("Q", "L1", "02/09/2026", 100, 60, "2026-09-01"),
                scan("Q", "L1", "2026-09-01", 100, 60, "2026-09-01"),
                scan("Q", "L1", "2026-09-03", 100, 60, "2026-09-01")],
})
rows, _ = run(svc, "2026-09-02", "2026-09-02")
check("T5 chi dem dong actualDate trong ky (co gio van nhan), bo rong/sai dinh dang/ngoai ky",
      [(r["line"], r["date"], r["actual_qty"]) for r in rows] == [("L1", "2026-09-02", 2)], rows)

# T6. serialQty null / am / bool: khong vo; null = 0; am cong nguyen nhu kho
svc, _ = make({
    "/work-calendar/search": [cal_day("L1", "2026-09-02")],
    SCAN_PATH: [scan("S", "L1", "2026-09-02", None, 60, "2026-09-02"),
                scan("S", "L1", "2026-09-02", -2, 60, "2026-09-02"),
                scan("S", "L1", "2026-09-02", 5.0, 60, "2026-09-02")],
})
rows, _ = run(svc, "2026-09-02", "2026-09-02")
r = by(rows)[("L1", "2026-09-02")]
check("T6 serialQty null=0, am cong nguyen: 3", r["actual_qty"] == 3.0, r)
check("T6 ideal 3 phut", r["ideal_minutes"] == 3.0, r)
# toan bo am -> actual am: OQ khong chia cho 0 / khong vo
svc, _ = make({"/work-calendar/search": [cal_day("L1", "2026-09-02")],
               SCAN_PATH: [scan("S", "L1", "2026-09-02", -4, 60, "2026-09-02")]})
try:
    rows, _ = run(svc, "2026-09-02", "2026-09-02")
    check("T6 tong am khong vo, van tra so that", by(rows)[("L1", "2026-09-02")]["actual_qty"] == -4, rows)
except Exception as e:  # noqa: BLE001
    check("T6 tong am khong vo", False, repr(e))

# T7. dims shift: khong vo, OP trong (lich co ca, luot quet khong dung shift D001001)
svc, _ = make(BASE)
try:
    rows, _ = run(svc, "2026-09-01", "2026-09-03", group_by=("line", "shift"))
    check("T7 shift: OP None moi dong", all(r["op_pct"] is None for r in rows), [r["op_pct"] for r in rows])
    check("T7 shift: khong dong nao co shift D001001 (khong dung ca cua dong quet)",
          not any(r.get("shift") == "D001001" for r in rows), rows)
except Exception as e:  # noqa: BLE001
    check("T7 shift khong vo", False, repr(e))

# T8. Khoang 1 ngay vs 31 ngay: tham so quet dung, 1 luot goi
for frm, to, want in (("2026-09-02", "2026-09-02", ("2026-08-26", "2026-09-03")),
                      ("2026-08-01", "2026-08-31", ("2026-07-25", "2026-09-01"))):
    svc, calls = make(BASE)
    run(svc, frm, to)
    sc = [c[1] for c in calls if c[0] == SCAN_PATH]
    check("T8 %s..%s: 1 luot, from/to %s" % (frm, to, want),
          len(sc) == 1 and (sc[0]["from"], sc[0]["to"]) == want, sc)

# T8b. 31 ngay, gom theo thang: luot quet 31/08 va 01/09 tach dung thang
svc, _ = make({"/work-calendar/search": [cal_day("L1", "2026-08-31"), cal_day("L1", "2026-09-01")],
               SCAN_PATH: [scan("M", "L1", "2026-08-31", 7, 60, "2026-08-31"),
                           scan("M", "L1", "2026-09-01", 9, 60, "2026-08-31")]})
rows, _ = run(svc, "2026-08-31", "2026-09-01", group_by=("line", "month"))
got = {(r["line"], r["month"]): r["actual_qty"] for r in rows}
check("T8b gom thang tach 31/08 | 01/09", got == {("L1", "2026-08"): 7, ("L1", "2026-09"): 9}, got)

# T9. Ngay sai dinh dang: khong vo
svc, calls = make(BASE)
try:
    run(svc, "abc", "xyz")
    check("T9 ngay rac khong vo", True)
except Exception as e:  # noqa: BLE001
    check("T9 ngay rac khong vo", False, repr(e))

# T10. finalYn chu thuong / thieu -> dem; chi cancelDetail -> bo
svc, _ = make({"/work-calendar/search": [cal_day("L1", "2026-09-02")],
               SCAN_PATH: [scan("F", "L1", "2026-09-02", 1, 60, "2026-09-02", finalYn="y"),
                           scan("F", "L1", "2026-09-02", 2, 60, "2026-09-02", finalYn=None),
                           scan("F", "L1", "2026-09-02", 40, 60, "2026-09-02", cancelDetail="huy tay")]})
rows, _ = run(svc, "2026-09-02", "2026-09-02")
check("T10 finalYn y/None dem, cancelDetail bo -> 3", by(rows)[("L1", "2026-09-02")]["actual_qty"] == 3, rows)

# T11. Ghi chu pham vi tieng Anh + mark_note ngoai begin() khong vo
svc, _ = make(BASE)
_, snap = run(svc, "2026-09-01", "2026-09-03")
en = [e for _, e in snap["notes"]]
check("T11 ghi chu EN pham vi co '7 days' va 2026-08-25",
      any("7 days" in x and "2026-08-25" in x for x in en), en)
try:
    contextvars.Context().run(data_notes.mark_note, "a", "b")
    check("T11 mark_note ngoai begin khong vo", True)
except Exception as e:  # noqa: BLE001
    check("T11 mark_note ngoai begin khong vo", False, repr(e))

# T12. Cache giu co cat: lan 2 (cache) van biet bi cat -> OP/OQ van trong
os.environ["MES_MAX_PAGES"] = "2"
sent = []


async def _paged(method, url, params=None, headers=None, timeout=None):
    sent.append(params["page"])
    return Resp({"data": {"content": [{"i": params["page"]}], "totalPages": 5}})


_old = mes_gateway.request
mes_gateway.request = _paged
try:
    s12 = OeeService()

    async def _two():
        data_notes.begin()
        a = await s12._fetch_all("FAC01", SCAN_PATH, {"from": "c"})
        data_notes.begin()
        b = await s12._fetch_all("FAC01", SCAN_PATH, {"from": "c"})
        return a, b, data_notes.snapshot()
    a12, b12, snap12 = asyncio.run(_two())
    check("T12 lan 1 cat", a12.truncated == 2, a12.truncated)
    check("T12 lan 2 (cache) van co co cat + canh bao", getattr(b12, "truncated", 0) == 2 and snap12["truncated"],
          (getattr(b12, "truncated", None), snap12))
    check("T12 cache khong goi lai MES", len(sent) == 2, sent)
finally:
    mes_gateway.request = _old
    os.environ.pop("MES_MAX_PAGES", None)

# T13. Fixture: khong lo du lieu ca nhan (email / nguoi sua / serial / box label)
_fx_txt = json.dumps(fx, ensure_ascii=False)
_bad_keys = {k for fac in ("TMS", "DJVN") for x in fx[fac]["data"] for k in x
             if any(s in k.lower() for s in ("usr", "user", "email", "serial" if k != "serialQty" else "~", "box"))}
check("T13 fixture khong co truong nguoi dung / serial / box", not _bad_keys, _bad_keys)
check("T13 fixture khong co usrLog / @", "usrLog" not in _fx_txt and "@" not in _fx_txt)

# T14. Tai ~ 1 thang TMS (~84.000 luot quet): _view_oee du nhanh (khong goi MES)
_big = [scan("PO%d" % (i % 300), "L%d" % (i % 3), "2026-08-%02d" % (1 + i % 31), 1.0, 40.0, "2026-08-01")
        for i in range(84000)]
svc, _ = make({"/work-calendar/search": [cal_day("L%d" % j, "2026-08-%02d" % d) for j in range(3) for d in range(1, 32)],
               SCAN_PATH: _big})
_t0 = _time.time()
rows, _ = run(svc, "2026-08-01", "2026-08-31")
check("T14 84k luot quet < 5 giay, tong dung", _time.time() - _t0 < 5 and sum(r["actual_qty"] for r in rows) == 84000,
      (_time.time() - _t0, sum(r["actual_qty"] for r in rows)))

print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
