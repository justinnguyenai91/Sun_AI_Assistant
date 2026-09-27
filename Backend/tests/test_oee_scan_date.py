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

print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
