# -*- coding: utf-8 -*-
"""B08d — OEE cua Sun theo NGAY QUET (production-result/details/search), khong con theo planDate cua lenh.

Kiem: lenh ke hoach 30/08 quet 02/09 + 03/09 roi dung ngay quet; quet 01:00 VN thuoc ngay SX hom truoc theo
actualDate (khong theo gio quet); lenh ngoai khoang ke hoach lay tact trong dong quet; luot quet khong co tact
-> OP trong kem ghi chu; bi cat -> OP/OQ trong; loi theo defectDate; ke hoach theo planDate; view loss khong tai
luot quet; _fetch_all nhan list (MES bo qua page/size) -> mot luot, khong cat; vong 2 (28/09): MES loc actualDate
voi displayType=actual -> goi dung ky, dong actualDate ngoai ky bi dem va loai; fixture that (tham do 27/09) doc dung.

0 luot MES / Groq: _fetch_all va mes_gateway.request deu bi thay. Chay: python tests/test_oee_scan_date.py (tu Backend).
"""
import contextlib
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


# BAI 54 v3 — ly do khai o file nay: goi thang OeeService.execute/_load (ca bo, khong qua /analyze), plan khong token
def _dich_vu(ly_do):
    """BAI 54 v3: goi THANG adapter / Planner (khong qua cua vao yeu cau /analyze) phai KHAI che do chay; plan khong
    token -> token dich vu TUONG MINH (truoc: lui im lang khi chua khai). Cay cu chua co auth_plan.dich_vu -> khong khai."""
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        return contextlib.nullcontext()
    f = getattr(_ap, "dich_vu", None)
    return f(ly_do) if f else contextlib.nullcontext()


def _khai_theo_loi_goi(coro):
    """BAI 54 v4: plan["auth"] / tham so token KHONG con la nguon token nguoi hoi (chi khai bao). Ca goi thang adapter
    voi plan mang token (hoac tham so token=) = nguoi hoi CO token -> KHAI nguoi hoi nhu cua vao that, tu auth cua plan
    / tham so ma ca truyen vao coroutine (doc doi so da gan: cr_frame.f_locals truoc lan chay dau). Khong token ->
    khai dich vu nhu v3. Cay truoc v4 (plan con la nguon) -> giu khai dich vu."""
    ly_do = os.path.basename(__file__) + ": goi thang adapter"
    try:
        from app.adapters import auth_plan as _ap, mes_token as _mt
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        return contextlib.nullcontext()
    if not hasattr(_ap, "authorization"):
        return _dich_vu(ly_do)
    loc = getattr(getattr(coro, "cr_frame", None), "f_locals", None) or {}
    pl = loc.get("plan", loc.get("execution_plan"))
    a = pl.get("auth") if isinstance(pl, dict) else None
    ctx = {}
    if isinstance(a, dict):
        if "mes_token" in a:
            ctx["mes_token"] = a.get("mes_token")
        if "token" in a:
            ctx["externalApiToken"] = a.get("token")
    if not ctx and loc.get("token") is not None:
        ctx["mes_token"] = loc.get("token")
    if all(_mt.rong(v) for v in ctx.values()):
        return _dich_vu(ly_do)
    return _ap.nguoi_hoi(ctx)


def _chay_dich_vu(coro):
    """asyncio.run trong khai bao cua ca (asyncio.run chep ngu canh luc goi -> moi luot MES ben trong thay khai bao)."""
    with _khai_theo_loi_goi(coro):
        return asyncio.run(coro)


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
    return _chay_dich_vu(go())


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
check("vong 2: bo ghi chu pham vi 'co the thieu'", not any("có thể thiếu" in n for n in notes), notes)
check("ghi chu thieu tact gop 1 dong", len([n for n in notes if "tact" in n]) == 1, notes)
check("khong co canh bao cat", snap["truncated"] == [], snap["truncated"])

# 5. Tham so goi (vong 2, MES loc actualDate tu 28/09): from/to DUNG ky hoi, displayType=actual
sc = [c for c in calls if c[0] == SCAN_PATH]
check("goi luot quet dung 1 lan", len(sc) == 1, len(sc))
if sc:
    p = sc[0][1]
    check("from/to = dung ky hoi", (p.get("from"), p.get("to")) == ("2026-09-01", "2026-09-03"), p)
    check("state=RUNNING (khop man hinh MES, luot dieu phoi kiem 28/09)", p.get("state") == "RUNNING", p)
    check("displayType=actual, finalYn=Y, reflect=Y",
          (p.get("displayType"), p.get("finalYn"), p.get("reflect")) == ("actual", "Y", "Y"), p)
    check("factoryCode MES", p.get("factoryCode") == "FAC01", p.get("factoryCode"))
po_call = [c for c in calls if c[0] == "/productionOrder/search"]
check("productionOrder van theo ky", po_call and po_call[0][1].get("from") == "2026-09-01", po_call)
check("SCREEN_IDS co path", oee_service.SCREEN_IDS.get(SCAN_PATH) == "PP01010101")
# BAI 54 v4: header MES dung qua auth_plan.authorization (doc khai bao) -> goi thang _headers phai khai che do chay
with _dich_vu("test_oee_scan_date: goi thang _headers"):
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
check("loss_line khong ghi chu", snap["notes"] == [], snap["notes"])

# 8b. Khong luot quet (B08e1): khong phan biet duoc thieu quyen PP01010101 voi chua quet -> OP trong + ghi chu,
# khong ra 0% gia (truoc B08e1 test nay doi OP = 0)
svc, _ = make({"/work-calendar/search": BASE["/work-calendar/search"]})
rows, snap = run(svc, "2026-09-01", "2026-09-03")
check("khong luot quet: OP trong", rows and all(r["op_pct"] is None for r in rows), rows)
check("khong luot quet: ghi chu", any("PP01010101" in vi for vi, _ in snap["notes"]), snap["notes"])

# 8c. Vong 2: MES tra dong actualDate ngoai ky (vd MES quay ve loc planDate) -> bo, dem vao data
svc, _ = make(BASE)
data8 = _chay_dich_vu(svc._load("FAC01", "2026-09-01", "2026-09-03"))
check("dong actualDate ngoai ky bi dem (31/08)", data8.get("scan_off_range") == 1, data8.get("scan_off_range"))
check("dong ngoai ky khong vao san luong", not any(x["date"] == "2026-08-31" for x in data8["scans"]), data8["scans"])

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
        items, snap = _chay_dich_vu(go())
    finally:
        mes_gateway.request = old
    return items, snap, sent


for n in (500, 4295):
    items, snap, sent = fetch(n)
    check("list %d dong: du, 1 luot, khong cat" % n,
          len(items) == n and items.truncated == 0 and snap["truncated"] == [] and len(sent) == 1, (len(items), sent))


# 11b. Bang san luong ghep OEE (planner): gan so, vong 2 khong con ghi chu pham vi
def attach(prod_rows, oee_rows):
    from app.planner import planner as pl

    class Svc:
        async def execute(self, plan):
            check("planner khong gui co defer (vong 2)", "defer_scope_note" not in plan, plan)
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
        return _chay_dich_vu(go())
    finally:
        osv.get_oee_service = old_get


resp, snap = attach([{"lineCode": "L1", "actual": 5}], [{"line": "L1", "oa_pct": 90.0, "op_pct": 50.0,
                                                          "oq_pct": 99.0, "oee_pct": 44.55}])
check("ghep: co cot OEE", resp["data"][0].get("OEE %") == 44.55, resp["data"][0])
check("ghep: khong ghi chu pham vi", not any("có thể thiếu" in vi for vi, _ in snap["notes"]), snap["notes"])
resp, snap = attach([{"lineCode": "L9", "actual": 5}], [{"line": "L1", "oa_pct": 90.0, "op_pct": 50.0,
                                                          "oq_pct": 99.0, "oee_pct": 44.55}])
check("ghep khong khop dong nao -> khong cot OEE", "OEE %" not in resp["data"][0], resp["data"][0])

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
check("T1 ranh gioi nam: from/to = 2026-12-31 (dung ky)", (p["from"], p["to"]) == ("2026-12-31", "2026-12-31"), p)

# T2. Hoi 1 ngay 01/01/2027: dong 31/12 (neu MES tra lan) bi loai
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
check("T2 from/to = 2027-01-01", (p["from"], p["to"]) == ("2027-01-01", "2027-01-01"), p)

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
for frm, to, want in (("2026-09-02", "2026-09-02", ("2026-09-02", "2026-09-02")),
                      ("2026-08-01", "2026-08-31", ("2026-08-01", "2026-08-31"))):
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

# T11. Ghi chu EN (vong 2: khong con ghi chu pham vi) + mark_note ngoai begin() khong vo
svc, _ = make(BASE)
_, snap = run(svc, "2026-09-01", "2026-09-03")
en = [e for _, e in snap["notes"]]
check("T11 EN khong con 'may be missing'", not any("may be missing" in x for x in en), en)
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
    a12, b12, snap12 = _chay_dich_vu(_two())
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

# ================= Ca tester them (B08d vong 2: MES loc actualDate tu 28/09) =================
import logging  # noqa: E402

import httpx  # noqa: E402


class _LogCap(logging.Handler):
    def __init__(self):
        super().__init__(logging.WARNING)
        self.msgs = []

    def emit(self, rec):
        self.msgs.append(rec.getMessage())


def _with_log(fn):
    h = _LogCap()
    lg = logging.getLogger(oee_service.__name__)
    lg.addHandler(h)
    try:
        out = fn()
    finally:
        lg.removeHandler(h)
    return out, h.msgs


def _scan_params(calls):
    return [c[1] for c in calls if c[0] == SCAN_PATH]


# V1. Ky qua nam 30/12..02/01, MES tra lan dong 29/12 va 03/01 -> loai, dem 2, warning; tham so dung ky
svc, calls = make({
    "/work-calendar/search": [cal_day("L1", d) for d in ("2026-12-30", "2026-12-31", "2027-01-01", "2027-01-02")],
    SCAN_PATH: [scan("Y", "L1", "2026-12-29", 1000, 60, "2026-12-29"),
                scan("Y", "L1", "2026-12-30", 1, 60, "2026-12-29"),
                scan("Y", "L1", "2026-12-31", 2, 60, "2026-12-29"),
                scan("Y", "L1", "2027-01-01", 3, 60, "2027-01-05"),
                scan("Y", "L1", "2027-01-02", 4, 60, "2027-01-05"),
                scan("Y", "L1", "2027-01-03", 5000, 60, "2027-01-05")],
})
(rows, snap), logs = _with_log(lambda: run(svc, "2026-12-30", "2027-01-02"))
got = {r["date"]: r["actual_qty"] for r in rows}
check("V1 qua nam: 30/12=1, 31/12=2, 01/01=3, 02/01=4, khong 29/12/03/01",
      got == {"2026-12-30": 1, "2026-12-31": 2, "2027-01-01": 3, "2027-01-02": 4}, got)
p = _scan_params(calls)
check("V1 1 luot, from/to = 2026-12-30..2027-01-02 (khong lui/tien ngay)",
      len(p) == 1 and (p[0]["from"], p[0]["to"]) == ("2026-12-30", "2027-01-02"), p)
check("V1 warning 2/6 dong ngoai ky", any("2/6" in m for m in logs), logs)
check("V1 khong ghi chu nguoi dung ve pham vi", not any("thiếu" in vi for vi, _ in snap["notes"]), snap["notes"])
rows, _ = run(svc, "2026-12-30", "2027-01-02", group_by=("line", "month"))
got = {r["month"]: r["actual_qty"] for r in rows}
check("V1 gom thang qua nam: 2026-12=3, 2027-01=7", got == {"2026-12": 3, "2027-01": 7}, got)

# V2. Ky qua thang 31/08..01/09, dong actualDate co gio + dong lan 30/08 va 02/09
svc, calls = make({
    "/work-calendar/search": [cal_day("L1", "2026-08-31"), cal_day("L1", "2026-09-01")],
    SCAN_PATH: [scan("M", "L1", "2026-08-30", 50, 60, "2026-08-30"),
                scan("M", "L1", "2026-08-31T00:00:00", 7, 60, "2026-08-30"),
                scan("M", "L1", "2026-09-01", 9, 60, "2026-09-02"),
                scan("M", "L1", "2026-09-02", 60, 60, "2026-09-02")],
})
data = _chay_dich_vu(svc._load("FAC01", "2026-08-31", "2026-09-01"))
check("V2 qua thang: dem 2 dong lech, san luong 16",
      data["scan_off_range"] == 2 and sum(x["qty"] for x in data["scans"]) == 16, (data["scan_off_range"], data["scans"]))
p = _scan_params(calls)
check("V2 from/to 2026-08-31..2026-09-01", p and (p[0]["from"], p[0]["to"]) == ("2026-08-31", "2026-09-01"), p)

# V3. Ky 1 ngay, MES tra TOAN dong lech (vd quay ve loc planDate) -> san luong 0, dem het, warning; khong doan
svc, _ = make({"/work-calendar/search": [cal_day("L1", "2026-09-02")],
               SCAN_PATH: [scan("Z", "L1", "2026-09-%02d" % d, 10, 60, "2026-09-02") for d in (3, 4, 5)]})
(rows, snap), logs = _with_log(lambda: run(svc, "2026-09-02", "2026-09-02"))
r = by(rows).get(("L1", "2026-09-02"))
check("V3 toan dong lech: san luong 0, OP 0 (so that, khong doan)", r and r["actual_qty"] == 0 and r["op_pct"] == 0, r)
check("V3 warning 3/3", any("3/3" in m for m in logs), logs)

# V4. from/to co gio (planner co the gui 'YYYY-MM-DDT..'): tham so quet cat 10 ky tu, loc van dung
svc, calls = make({"/work-calendar/search": [cal_day("L1", "2026-09-02")],
                   SCAN_PATH: [scan("H", "L1", "2026-09-02", 3, 60, "2026-09-02")]})
rows, _ = run(svc, "2026-09-02T00:00:00", "2026-09-02T23:59:59")
p = _scan_params(calls)
check("V4 from/to co gio -> quet goi YYYY-MM-DD", p and (p[0]["from"], p[0]["to"]) == ("2026-09-02", "2026-09-02"), p)
check("V4 san luong 3", by(rows).get(("L1", "2026-09-02"), {}).get("actual_qty") == 3, rows)

# V5. finalYn thieu han (khong co khoa) -> dem; finalYn N / huy ngoai ky khong bi dem vao off_range
_nf = scan("F", "L1", "2026-09-02", 2, 60, "2026-09-02")
del _nf["finalYn"]
svc, _ = make({"/work-calendar/search": [cal_day("L1", "2026-09-02")],
               SCAN_PATH: [_nf, scan("F", "L1", "2026-09-09", 9, 60, "2026-09-02", finalYn="N"),
                           scan("F", "L1", "2026-09-09", 9, 60, "2026-09-02", cancelReason="x")]})
data = _chay_dich_vu(svc._load("FAC01", "2026-09-02", "2026-09-02"))
check("V5 finalYn thieu khoa -> dem 2", sum(x["qty"] for x in data["scans"]) == 2, data["scans"])
check("V5 finalYn N / huy khong tinh vao off_range", data["scan_off_range"] == 0, data["scan_off_range"])

# V6. Response rong: moi endpoint [] -> [] khong vo, khong warning; chi quet rong -> OP 0
svc, _ = make({})
(rows, snap), logs = _with_log(lambda: run(svc, "2026-09-02", "2026-09-02"))
check("V6 moi endpoint rong -> [] khong vo", rows == [], rows)
check("V6 rong -> khong warning ngoai ky", not logs, logs)


# V7. MES tra 500 cho luot quet -> khong so doan: view oee nem loi; planner tra bang khong cot OEE; khong cache loi
class _R:
    def __init__(self, code, body):
        self.status_code, self._b, self.text = code, body, str(body)

    def json(self):
        return self._b

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("HTTP %d" % self.status_code, request=httpx.Request("GET", "http://x"),
                                        response=httpx.Response(self.status_code))


_hits = {"scan": 0}


async def _req500(method, url, params=None, headers=None, timeout=None):
    if url.endswith(SCAN_PATH):
        _hits["scan"] += 1
        return _R(500, {"statusCode": "INTERNAL_SERVER_ERROR"})
    if url.endswith("/work-calendar/search"):
        return _R(200, {"data": [cal_day("L1", "2026-09-02")]})
    return _R(200, {"data": []})


_old = mes_gateway.request
mes_gateway.request = _req500
try:
    s7 = OeeService()

    async def _go7():
        data_notes.begin()
        return await s7.execute({"filters": {"factoryCode": "FAC01", "from": "2026-09-02", "to": "2026-09-02"},
                                 "group_by": ["line", "date"], "fixed_params": {"view": "oee"}})
    for _ in range(2):
        try:
            _chay_dich_vu(_go7())
            check("V7 500 -> khong duoc tra so", False, "khong nem loi")
        except httpx.HTTPStatusError:
            pass  # B93b: 5xx -> HTTPStatusError co ma (app.py tra cau B93); B53c tung doi thanh ConnectError
    check("V7 500 khong bi cache (lan 2 goi lai MES)", _hits["scan"] == 2, _hits)

    import app.adapters.oee_service as _osv
    from app.planner import planner as _pl
    _og = _osv.get_oee_service
    _osv.get_oee_service = lambda: s7
    try:
        async def _go7b():
            data_notes.begin()
            resp = {"data": [{"lineCode": "L1", "actual": 5}]}
            await _pl.Planner._attach_real_oee(None, resp, {"entity": "production", "raw_query": "san luong OEE",
                                                             "filters": {"factoryCode": "FAC01", "from": "2026-09-02",
                                                                         "to": "2026-09-02"}})
            return resp
        resp7 = _chay_dich_vu(_go7b())
        check("V7 planner: 500 -> bang giu nguyen, khong cot OEE doan", "OEE %" not in resp7["data"][0]
              and resp7["data"][0]["actual"] == 5, resp7)
    finally:
        _osv.get_oee_service = _og
finally:
    mes_gateway.request = _old

# V8. Nha may la (khoa khong co trong registry) -> khong vo, factoryCode tra lai
svc, calls = make(BASE)
try:
    rows, _ = run(svc, "2026-09-01", "2026-09-03")  # FAC01
    svc2, calls2 = make(BASE)

    async def _g8():
        data_notes.begin()
        return await svc2.execute({"filters": {"factoryCode": "XYZ9", "from": "2026-09-01", "to": "2026-09-03"},
                                   "group_by": ["line"], "fixed_params": {"view": "oee"}})
    rows8 = _chay_dich_vu(_g8())
    check("V8 nha may la: khong vo, factoryCode = XYZ9", all(r["factoryCode"] == "XYZ9" for r in rows8), rows8)
except Exception as e:  # noqa: BLE001
    check("V8 nha may la khong vo", False, repr(e))

# V9. Ky dao nguoc (from > to): khong dong nao duoc tinh, khong vo
svc, _ = make(BASE)
data = _chay_dich_vu(svc._load("FAC01", "2026-09-03", "2026-09-01"))
check("V9 ky dao nguoc: 0 luot quet tinh", data["scans"] == [], data["scans"])

# --- Ghi nhan (loi cu / ngoai pham vi vong 2, KHONG tinh la loi bo test) ---
# R2 (review 1): serialQty chuoi so doi duoc; bool / rac / rong -> khong tinh, dem va ghi chu (khong lang le 0)
svc, _ = make({"/work-calendar/search": [cal_day("L1", "2026-09-02")],
               SCAN_PATH: [scan("S", "L1", "2026-09-02", "5", 60, "2026-09-02"),
                           scan("S", "L1", "2026-09-02", " 5 ", 60, "2026-09-02"),
                           scan("S", "L1", "2026-09-02", "5.0", 60, "2026-09-02"),
                           scan("S", "L1", "2026-09-02", True, 60, "2026-09-02"),
                           scan("S", "L1", "2026-09-02", "abc", 60, "2026-09-02"),
                           scan("S", "L1", "2026-09-02", "", 60, "2026-09-02"),
                           scan("S", "L1", "2026-09-02", "nan", 60, "2026-09-02")]})
rows, snap = run(svc, "2026-09-02", "2026-09-02")
_r = by(rows)[("L1", "2026-09-02")]
check("R2 chuoi '5', ' 5 ', '5.0' -> 15", _r["actual_qty"] == 15.0, _r)
check("R2 ideal chi tinh 15 sp", _r["ideal_minutes"] == 15.0, _r)
_bq = [vi for vi, _ in snap["notes"] if "không đọc được" in vi]
check("R2 ghi chu 4 luot so luong khong doc duoc (bool/rac/rong/nan), co ten nha may",
      len(_bq) == 1 and _bq[0].startswith("FAC01 (Cloud/Test): 4 "), snap["notes"])

# R1 (review 1): dong ngay quet ngoai ky -> ghi chu co so, khong chi log
svc, _ = make(BASE)
_, snap = run(svc, "2026-09-01", "2026-09-03")
_or = [vi for vi, _ in snap["notes"] if "ngoài kỳ hỏi" in vi]
# mau so = dong hop le (9 dong - 1 finalYn=N - 1 huy = 7), co ten nha may
check("R1 ghi chu 'FAC01 (Cloud/Test): Da bo 1/7 luot quet ... ngoai ky hoi'",
      len(_or) == 1 and _or[0].startswith("FAC01 (Cloud/Test): Đã bỏ 1/7 "), snap["notes"])
svc, _ = make({"/work-calendar/search": [cal_day("L1", "2026-09-02")],
               SCAN_PATH: [scan("S", "L1", "2026-09-02", 1, 60, "2026-09-02")]})
_, snap = run(svc, "2026-09-02", "2026-09-02")
check("R1 khong dong lech -> khong ghi chu", not any("ngoài kỳ" in vi for vi, _ in snap["notes"]), snap["notes"])
_cal2 = {"workCalendarSummaryItem": [
    {"process": {"code": "P1", "line": {"code": "L1"}}, "workDate": "2026-09-02", "shift": {"name": sh}, "workTime": 480}
    for sh in ("SHIFT 1", "SHIFT 2")]}
svc, _ = make({"/work-calendar/search": [_cal2], SCAN_PATH: [scan("S", "L1", "2026-09-02", 10, 60, "2026-09-02")]})
rows, _ = run(svc, "2026-09-02", "2026-09-02", group_by=("line", "shift"))
_l1 = [r for r in rows if r["line"] == "L1"]
if len(_l1) > 1 and len({r["actual_qty"] for r in _l1}) == 1 and _l1[0]["actual_qty"]:
    print("GHI NHAN line+shift: actual_qty ca line lap lai o moi ca (%d dong x %s)" % (len(_l1), _l1[0]["actual_qty"]))

# ================= Ca tester them (B08d review 1) =================
from app.adapters.oee_service import _qty  # noqa: E402

# W1. _qty truc tiep: doc duoc / khong doc duoc, khong doan
check("W1 '1,5' (dau phay) -> None, khong doan 1.5 hay 15", _qty("1,5") is None, _qty("1,5"))
check("W1 '1.000,5' -> None", _qty("1.000,5") is None, _qty("1.000,5"))
check("W1 '-5' chuoi am -> -5 (nhu so am, cong nguyen so MES)", _qty("-5") == -5.0, _qty("-5"))
check("W1 ' -5.0 ' -> -5", _qty(" -5.0 ") == -5.0, _qty(" -5.0 "))
check("W1 -5 so -> -5", _qty(-5) == -5.0)
check("W1 0 / '0' -> 0 (doc duoc, khong phai None)", _qty(0) == 0.0 and _qty("0") == 0.0)
for _bad in (None, True, False, "", "   ", "abc", "nan", "NaN", "inf", "-inf", "Infinity",
             float("nan"), float("inf"), [], {}, [5], {"v": 5}, "5 sp", "0x10"):
    check("W1 %r -> None" % (_bad,), _qty(_bad) is None, _qty(_bad))
try:
    _big = _qty(10 ** 400)
    check("W1 so nguyen khong lo 10**400 -> None, khong vo", _big is None, _big)
except Exception as _e:  # noqa: BLE001
    check("W1 so nguyen khong lo 10**400 -> khong nem loi", False, repr(_e))
# Tester sau review: chi nhan thap phan ASCII tron -> ky phap khoa hoc / gach duoi / chu so Unicode = None
for _odd in ("1e3", "1_000", "\u0665", "+5.", ".5", "5.", "1 000", "５"):
    check("W1 %r -> None (khong doan)" % (_odd,), _qty(_odd) is None, _qty(_odd))
check("W1 '+5' -> 5", _qty("+5") == 5.0, _qty("+5"))

# W2. Mot request, execute 3 lan cung nha may, cung ky -> moi ghi chu chi 1 dong
_W = {"/work-calendar/search": [cal_day("L1", "2026-09-02")],
      SCAN_PATH: [scan("S", "L1", "2026-09-02", 5, 60, "2026-09-02"),
                  scan("S", "L1", "2026-09-01", 5, 60, "2026-09-01"),
                  scan("S", "L1", "2026-09-02", "1,5", 60, "2026-09-02")]}
svc, _ = make(_W)


async def _twice(svc, facs):
    data_notes.begin()
    for f in facs:
        await svc.execute({"filters": {"factoryCode": f, "from": "2026-09-02", "to": "2026-09-02"},
                           "group_by": ["line", "date"], "fixed_params": {"view": "oee"}})
    return data_notes.snapshot()

snap = _chay_dich_vu(_twice(svc, ["FAC01", "FAC01", "FAC01"]))
_or = [vi for vi, _ in snap["notes"] if "ngoài kỳ" in vi]
_bq = [vi for vi, _ in snap["notes"] if "không đọc được" in vi]
check("W2 3 lan execute cung nha may: 1 ghi chu ngoai ky", len(_or) == 1 and "1/3" in _or[0], snap["notes"])
check("W2 3 lan execute cung nha may: 1 ghi chu so luong ('1,5')", len(_bq) == 1 and ": 1 lượt" in _bq[0],
      snap["notes"])

# W3. Hai nha may trong mot request, cung so lieu -> van 1 dong (khong lap)
svc, _ = make(_W)
snap = _chay_dich_vu(_twice(svc, ["FAC01", "DJVN1"]))
_or = [vi for vi, _ in snap["notes"] if "ngoài kỳ" in vi]
check("W3 2 nha may cung so: 2 dong, moi dong neu ten nha may",
      len(_or) == 2 and _or[0].startswith("FAC01") and _or[1].startswith("DJVN1"), snap["notes"])
# 2 nha may khac so -> 2 dong khac nhau; ghi nhan neu khong neu ten nha may (nguoi doc khong biet cua ai)
_W2 = {"/work-calendar/search": _W["/work-calendar/search"], SCAN_PATH: _W[SCAN_PATH][:2]}
_svc_a, _ = make(_W)
_svc_b, _ = make({"/work-calendar/search": _W["/work-calendar/search"],
                  SCAN_PATH: _W[SCAN_PATH][:1] + [scan("S", "L1", "2026-09-05", 5, 60, "2026-09-05"),
                                                 scan("S", "L1", "2026-09-06", 5, 60, "2026-09-06")]})


async def _two_fac():
    data_notes.begin()
    await _svc_a.execute({"filters": {"factoryCode": "FAC01", "from": "2026-09-02", "to": "2026-09-02"},
                          "group_by": ["line"], "fixed_params": {"view": "oee"}})
    await _svc_b.execute({"filters": {"factoryCode": "DJVN1", "from": "2026-09-02", "to": "2026-09-02"},
                          "group_by": ["line"], "fixed_params": {"view": "oee"}})
    return data_notes.snapshot()

snap = _chay_dich_vu(_two_fac())
_or = [vi for vi, _ in snap["notes"] if "ngoài kỳ" in vi]
check("W3 2 nha may khac so: 2 dong (1/3, 2/3), khong vo", len(_or) == 2, snap["notes"])
check("W3 2 nha may khac so: neu ten nha may", all(("FAC01" in x or "DJVN1" in x) for x in _or), _or)

# W4. Cache that cua _fetch_all: request 2 lay tu cache van co ghi chu (ghi chu tinh o _load, khong mat khi cache)
_payload = {SCAN_PATH: _W[SCAN_PATH], "/work-calendar/search": _W["/work-calendar/search"]}
_nreq = [0]


async def _req(method, url, params=None, headers=None, timeout=None):
    _nreq[0] += 1
    path = next((p for p in _payload if url.endswith(p)), None)
    return Resp({"data": _payload.get(path, [])})

_old = mes_gateway.request
mes_gateway.request = _req
try:
    svc = OeeService()
    snaps = []
    for _ in range(2):
        rows, s = run(svc, "2026-09-02", "2026-09-02")
        snaps.append((rows, s))
finally:
    mes_gateway.request = _old
_n1 = _nreq[0]
for i, (rows, s) in enumerate(snaps):
    _or = [vi for vi, _ in s["notes"] if "ngoài kỳ" in vi]
    _bq = [vi for vi, _ in s["notes"] if "không đọc được" in vi]
    check("W4 request %d (cache): 1 ghi chu ngoai ky + 1 ghi chu so luong" % (i + 1),
          len(_or) == 1 and len(_bq) == 1, s["notes"])
    _r = by(rows).get(("L1", "2026-09-02"))
    check("W4 request %d: san luong 5" % (i + 1), _r and _r["actual_qty"] == 5.0, rows)
check("W4 request 2 dung cache (khong goi them MES)", _n1 == 7, _n1)

# W5. Thu tu loc: dong finalYn=N / huy / ngoai ky co qty rac -> KHONG dem la 'khong doc duoc'
svc, _ = make({"/work-calendar/search": [cal_day("L1", "2026-09-02")],
               SCAN_PATH: [scan("S", "L1", "2026-09-02", 2, 60, "2026-09-02"),
                           scan("S", "L1", "2026-09-02", "abc", 60, "2026-09-02", finalYn="N"),
                           scan("S", "L1", "2026-09-02", "abc", 60, "2026-09-02", cancelReason="X"),
                           scan("S", "L1", "2026-08-31", "abc", 60, "2026-08-31")]})
rows, snap = run(svc, "2026-09-02", "2026-09-02")
check("W5 khong ghi chu 'khong doc duoc' cho dong da bi loai truoc",
      not any("không đọc được" in vi for vi, _ in snap["notes"]), snap["notes"])
check("W5 ngoai ky dem 1", any("Đã bỏ 1/" in vi for vi, _ in snap["notes"]), snap["notes"])
check("W5 san luong 2", by(rows)[("L1", "2026-09-02")]["actual_qty"] == 2.0, rows)
_den = [vi for vi, _ in snap["notes"] if "Đã bỏ 1/" in vi]
check("W5 mau so = dong hop le (1/2, khong tinh finalYn=N / huy)", _den and "1/2" in _den[0], _den)

# W6. Chuoi so am, null trong tong san luong + ghi chu tieng Anh co so
svc, _ = make({"/work-calendar/search": [cal_day("L1", "2026-09-02")],
               SCAN_PATH: [scan("S", "L1", "2026-09-02", "10", 60, "2026-09-02"),
                           scan("S", "L1", "2026-09-02", "-3", 60, "2026-09-02"),
                           scan("S", "L1", "2026-09-02", None, 60, "2026-09-02"),
                           scan("S", "L1", "2026-09-02", "1,5", 60, "2026-09-02")]})
rows, snap = run(svc, "2026-09-02", "2026-09-02")
_r = by(rows)[("L1", "2026-09-02")]
check("W6 '10' + '-3' = 7 (am dang chuoi nhu am dang so)", _r["actual_qty"] == 7.0, _r)
_bq = [(vi, en) for vi, en in snap["notes"] if "không đọc được" in vi]
check("W6 null + '1,5' -> 2 luot khong doc duoc", len(_bq) == 1 and ": 2 lượt" in _bq[0][0], snap["notes"])
check("W6 ban tieng Anh co so 2", len(_bq) == 1 and ": 2 scans" in _bq[0][1], snap["notes"])

# W7. Moi luot quet deu khong doc duoc -> khong vo, khong san luong, co ghi chu
svc, _ = make({"/work-calendar/search": [cal_day("L1", "2026-09-02")],
               SCAN_PATH: [scan("S", "L1", "2026-09-02", "x", 60, "2026-09-02")]})
rows, snap = run(svc, "2026-09-02", "2026-09-02")
check("W7 tat ca rac: co ghi chu 1 luot", any(": 1 lượt quét" in vi for vi, _ in snap["notes"]), snap["notes"])

# X1. Ten nha may production trong ghi chu: TMS / DJVN (routing key production)
svc, _ = make({"/work-calendar/search": [cal_day("L1", "2026-09-02")],
               SCAN_PATH: [scan("S", "L1", "2026-09-01", 1, 60, "2026-09-01"),
                           scan("S", "L1", "2026-09-02", 1, 60, "2026-09-02")]})


async def _tms():
    data_notes.begin()
    await svc.execute({"filters": {"factoryCode": "TMS", "from": "2026-09-02", "to": "2026-09-02"},
                       "group_by": ["line"], "fixed_params": {"view": "oee"}})
    return data_notes.snapshot()

_n = [vi for vi, _ in _chay_dich_vu(_tms())["notes"] if "ngoài kỳ" in vi]
check("X1 TMS: 'TMS: Da bo 1/2 ...'", _n == ["TMS: Đã bỏ 1/2 lượt quét có ngày quét ngoài kỳ hỏi "
                                            "(MES có thể không lọc theo ngày quét)."], _n)
check("W7 tat ca rac: khong vo, khong san luong", all(not r.get("actual_qty") for r in rows), rows)

# Y. B08c — tinh: chu thich kho (core_98 muc 6) va oee_service cung noi mot dieu "tu so OQ = san luong theo ngay
# quet". Truoc B08c chu thich van ghi "khac oee_service / actualQty theo planDate" sau khi B08d da doi -> nguoi doc
# so kho tuong hai ben lech nguon. Ham tra danh sach loi de thu dot bien bang chinh ham nay.
import inspect  # noqa: E402
import re  # noqa: E402

SQL98 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "dw", "sql", "core_98_facts_daily.sql")
# Cau cu: chuan hoa (bo '--', gop khoang trang, chu thuong) nen cau bi xuong dong van bi bat
OLD_PHRASES = ("khac oee_service", "khác oee_service", "differs from", "actualqty theo plandate",
               "actual_qty cua lenh theo plan_date")


def oee_comment(sql):
    m = re.search(r"^-- 6\. OEE.*?(?=^CREATE TABLE mes_core_new\.facts_daily_line_oee)", sql, re.S | re.M)
    if not m:
        return None
    return " ".join(ln.strip().lstrip("-").strip() for ln in m.group(0).splitlines()).lower()


def scan_date_errs(sql, load_src, view_src, scan_path):
    errs = []
    c = oee_comment(sql)
    if c is None:
        return ["khong tim thay khoi chu thich muc 6 (OEE) trong core_98"]
    errs += ["chu thich core_98 con cau cu %r" % p for p in OLD_PHRASES if p in c]
    # i_scan_date phai nam tren chinh gach "* out_qty": nam o gach khac thi van co the out_qty khong noi ngay nao
    m = re.search(r"\* out_qty(.*?)(?= \* |$)", c)
    if not m or "i_scan_date" not in m.group(1) or "oee_service" not in m.group(1):
        errs.append("gach '* out_qty' cua core_98 khong ghi i_scan_date cung ngay quet voi oee_service")
    # B08e2 (chu SP 30/09): kho da loc reflect nhu API -> chu thich phai noi dung luat moi, khong con "cho chu SP"
    if "kho loc i_reflect='y' nhu api" not in c:
        errs.append("chu thich core_98 khong ghi kho loc i_reflect='Y' nhu API")
    if "khong loc i_reflect" in c or "cho chu san pham" in c:
        errs.append("chu thich core_98 con cau cu 'khong loc i_reflect' / 'cho chu san pham'")
    if scan_path != "/production-result/details/search":
        errs.append("SCAN_PATH doi: %r" % scan_path)
    if "SCAN_PATH" not in load_src or 'r.get("actualDate")' not in load_src:
        errs.append("oee_service._load khong con lay luot quet theo actualDate")
    if 'data["scans"]' not in view_src or 'actual[k] += r["qty"]' not in view_src:
        errs.append("oee_service._view_oee: tu so OQ khong con tu luot quet")
    return errs


with open(SQL98, encoding="utf-8") as f:
    _sql98 = f.read()
_load_src = inspect.getsource(OeeService._load)
_view_src = inspect.getsource(OeeService._view_oee)
_e = scan_date_errs(_sql98, _load_src, _view_src, SCAN_PATH)
check("Y1 chu thich core_98 + oee_service cung ngay quet", not _e, _e)
# Dot bien: chep lai cau cu vao chu thich / tro tu so ve lenh -> ca Y phai do (khong thi Y1 xanh vo nghia)
_old = _sql98.replace("--  * defect_qty_manual", "--  * out_qty khac oee_service (actualQty theo planDate)\n"
                      "--  * defect_qty_manual", 1)
check("Y2 dot bien: cau 'khac oee_service' trong chu thich -> do",
      _old != _sql98 and scan_date_errs(_old, _load_src, _view_src, SCAN_PATH))
_old2 = _sql98.replace("i_scan_date", "plan_date")
check("Y3 dot bien: chu thich bo i_scan_date -> do", scan_date_errs(_old2, _load_src, _view_src, SCAN_PATH))
_mv = _sql98.replace("(fact_production_scan.date = i_scan_date)", "(fact_production_scan)", 1).replace(
    "--  * defect_qty_manual =", "--  * defect_qty_manual (khong theo i_scan_date) =", 1)
check("Y3b dot bien: i_scan_date roi khoi gach '* out_qty' (van con o gach khac) -> do",
      _mv != _sql98 and "i_scan_date" in (oee_comment(_mv) or "")
      and scan_date_errs(_mv, _load_src, _view_src, SCAN_PATH))
_en = _sql98.replace("--  * defect_qty_manual", "--  * out_qty differs from the API\n--  * defect_qty_manual", 1)
check("Y3c dot bien: cau 'differs from' -> do", _en != _sql98 and scan_date_errs(_en, _load_src, _view_src, SCAN_PATH))
_nr = _sql98.replace("i_reflect", "i_xxx")
check("Y3d dot bien: bo cau kho loc i_reflect -> do", scan_date_errs(_nr, _load_src, _view_src, SCAN_PATH))
# Dot bien 2: tra lai cau cu "KHONG loc i_reflect ... cho chu san pham (B08e2)" (van giu cau moi) -> do
_cu = _sql98.replace("--  * defect_qty_manual", "--  * KHONG loc i_reflect: cho\n--      chu san pham (B08e2)\n"
                     "--  * defect_qty_manual", 1)
check("Y3d dot bien: cau cu 'khong loc i_reflect / cho chu san pham' -> do",
      _cu != _sql98 and scan_date_errs(_cu, _load_src, _view_src, SCAN_PATH))
check("Y4 dot bien: SCAN_PATH khac -> do", scan_date_errs(_sql98, _load_src, _view_src, "/productionOrder/search"))
check("Y5 dot bien: tu so tu lenh (data['po']) -> do",
      scan_date_errs(_sql98, _load_src, _view_src.replace('data["scans"]', 'data["po"]'), SCAN_PATH))

print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
