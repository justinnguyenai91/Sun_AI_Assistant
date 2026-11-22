# -*- coding: utf-8 -*-
"""B53c — OEE: MES tra 5xx/599 -> TransportError (app.py bao "khong ket noi duoc MES", khong HTTP 500);
B93b (S3, de bai 43 muc 2): 5xx/599 doi thanh HTTPStatusError co ma (app.py tra cau B93 "MES chua tra duoc du lieu
(loi N)"), "khong ket noi duoc" chi con cho loi mang / timeout that — cac check "TransportError/ConnectError" duoi day
doi theo, phan con lai (ma trong cau, khong lo bi mat, khong cache loi, khong tra nua bang) giu nguyen.
OP/OEE > 100% giu nguyen so + mot dong ghi chu co dinh (so ngay lich, phut lich, so ngay quet).

0 luot MES / Groq: mes_gateway.request va _fetch_all deu bi thay. Chay: python tests/test_oee_b53c.py (tu Backend).
"""
import contextlib
import asyncio
import io
import logging
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

# Bi mat gia: phai khong bao gio lot vao cau loi / log
os.environ["OEE_API_TOKEN"] = "BIMATTOKEN123"
os.environ["EXTERNAL_API_BASE_URL"] = "http://10.9.8.7:9999"
os.environ.pop("MES_FACTORY_BASE_URLS", None)

import httpx  # noqa: E402

from app.adapters import data_notes, mes_gateway  # noqa: E402
from app.adapters.errors import MesAuthError  # noqa: E402
from app.adapters.oee_service import OeeService, SCAN_PATH, _Rows  # noqa: E402

fails = 0


# BAI 54 v3 — ly do khai o file nay: run()/cac ca goi thang OeeService.execute, plan khong token
def _dich_vu(ly_do):
    """BAI 54 v3: goi THANG adapter / Planner (khong qua cua vao yeu cau /analyze) phai KHAI che do chay; plan khong
    token -> token dich vu TUONG MINH (truoc: lui im lang khi chua khai). Cay cu chua co auth_plan.dich_vu -> khong khai."""
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        return contextlib.nullcontext()
    f = getattr(_ap, "dich_vu", None)
    return f("kiem_thu: " + ly_do) if f else contextlib.nullcontext()


def _chay_dich_vu(coro):
    """asyncio.run trong khai dich vu (asyncio.run chep ngu canh luc goi -> moi luot MES ben trong thay khai bao)."""
    with _dich_vu(os.path.basename(__file__) + ": goi thang adapter"):
        return asyncio.run(coro)


def check(name, cond, got=None):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


# ------------------------------------------------------------------ (1) _fetch_all 5xx
class Resp:
    def __init__(self, status, body=None):
        self.status_code, self._b = status, body
        self.text = "" if body is not None else "<html>Bad Gateway</html>"

    def json(self):
        if self._b is None:
            raise ValueError("khong phai JSON")
        return self._b

    def raise_for_status(self):
        if not (200 <= self.status_code < 300):
            raise httpx.HTTPStatusError("status %d" % self.status_code, request=None, response=None)


class Grab(logging.Handler):
    def __init__(self):
        super().__init__()
        self.msgs = []

    def emit(self, record):
        self.msgs.append(record.getMessage())


def with_gateway(responder, coro_fn):
    """Thay mes_gateway.request; responder(page, calls) -> Resp. Tra (ket qua, loi, so lan goi, log)."""
    calls = []

    async def req(method, url, *, params=None, json_body=None, headers=None, timeout=60, verify=True, retries=3, cacheable=True, nhi_phan=False):
        calls.append((url, dict(params or {}), dict(headers or {}), cacheable))
        return responder(int((params or {}).get("page", 0)), len(calls))

    old = mes_gateway.request
    mes_gateway.request = req
    grab = Grab()
    lg = logging.getLogger("app.adapters.oee_service")
    lg.addHandler(grab)
    try:
        async def go():
            data_notes.begin()
            return await coro_fn()
        try:
            return _chay_dich_vu(go()), None, calls, grab.msgs
        except Exception as e:  # noqa: BLE001 — test can thay loai loi
            return None, e, calls, grab.msgs
    finally:
        lg.removeHandler(grab)
        mes_gateway.request = old


def fetch(responder, svc=None, tag="x"):
    svc = svc or OeeService()
    return with_gateway(responder, lambda: svc._fetch_all("FAC01", "/production/search-v2", {"t": tag}))


SECRETS = ("BIMATTOKEN123", "Bearer", "10.9.8.7", "http://", "9999")
PAGE_OK = {"data": {"content": [{"a": 1}], "totalPages": 1}}

for st in (599, 500, 502, 503, 504):
    _, err, calls, logs = fetch(lambda p, n, st=st: Resp(st), tag="s%d" % st)
    check("%d trang 0 -> HTTPStatusError (B93b)" % st, isinstance(err, httpx.HTTPStatusError), err)
    check("%d -> ma %d giu trong response, khong phai TransportError (B93b)" % (st, st),
          getattr(getattr(err, "response", None), "status_code", None) == st
          and not isinstance(err, httpx.TransportError), type(err))
    msg = str(err)
    check("%d: cau loi co ma" % st, str(st) in msg, msg)
    check("%d: cau loi khong lo bi mat" % st, not any(s in msg for s in SECRETS), msg)
    check("%d: log khong lo bi mat" % st, not any(s in m for m in logs for s in SECRETS), logs)
    check("%d: goi dung 1 lan" % st, len(calls) == 1, len(calls))
# Bi mat that su co trong header (tuc la test khong rong): token gia di qua header
_, err, calls, _ = fetch(lambda p, n: Resp(599), tag="hdr")
check("token gia co trong header (test khong rong)",
      calls and "BIMATTOKEN123" in calls[0][2].get("Authorization", ""), calls[:1])


# Trang 1 loi (totalPages=2) -> van nem, khong tra nua bang
def two_pages(p, n):
    if p == 0:
        return Resp(200, {"data": {"content": [{"a": 1}], "totalPages": 2}})
    return Resp(599)


items, err, calls, _ = fetch(two_pages, tag="p2")
check("599 trang 1 -> nem loi (B93b: HTTPStatusError)", isinstance(err, httpx.HTTPStatusError), (items, err))
check("599 trang 1 -> khong tra nua bang", items is None, items)
check("599 trang 1 -> da goi 2 trang", len(calls) == 2, len(calls))

# 401/403/601 van la MesAuthError (xet truoc nhanh 5xx)
for st in (401, 403, 601):
    _, err, _, _ = fetch(lambda p, n, st=st: Resp(st, {"statusCode": "AUTH"}), tag="a%d" % st)
    check("%d -> MesAuthError" % st, isinstance(err, MesAuthError), err)
    check("%d -> khong phai TransportError" % st, not isinstance(err, httpx.TransportError), err)

# 200 khong bi anh huong
items, err, _, _ = fetch(lambda p, n: Resp(200, PAGE_OK), tag="ok")
check("200 -> du lieu", err is None and items == [{"a": 1}], (items, err))
# 4xx khac giu duong cu (HTTPStatusError, ngoai pham vi B53c)
_, err, _, _ = fetch(lambda p, n: Resp(404, {}), tag="404")
check("404 -> HTTPStatusError nhu cu", isinstance(err, httpx.HTTPStatusError), err)

# Loi 5xx khong ghi vao cache: lan sau MES song lai thi phai goi lai va ra du lieu
svc = OeeService()
_, err, _, _ = fetch(lambda p, n: Resp(599), svc=svc, tag="cache")
check("cache: lan 1 loi (B93b: HTTPStatusError)", isinstance(err, httpx.HTTPStatusError), err)
check("cache: khong co muc nao", not svc._cache, list(svc._cache))
items, err, calls, _ = fetch(lambda p, n: Resp(200, PAGE_OK), svc=svc, tag="cache")
check("cache: lan 2 goi lai MES", len(calls) == 1, len(calls))
check("cache: lan 2 ra du lieu", err is None and items == [{"a": 1}], (items, err))

# Qua execute(): loi khong bi nuot (asyncio.gather day loi len)
PLAN = {"filters": {"factoryCode": "FAC01", "from": "2026-08-01", "to": "2026-08-31"},
        "group_by": ["line"], "fixed_params": {"view": "oee"}}
rows, err, calls, _ = with_gateway(lambda p, n: Resp(599), lambda: OeeService().execute(dict(PLAN)))
check("execute 599 -> HTTPStatusError (B93b)", isinstance(err, httpx.HTTPStatusError), (rows, err))
check("execute 599 -> khong lo bi mat", not any(s in str(err) for s in SECRETS), str(err))


# Chi mot endpoint 503, cac endpoint khac 200 -> van nem (khong tra bang thieu)
def one_bad(p, n):
    return Resp(503) if n == 3 else Resp(200, {"data": []})


rows, err, _, _ = with_gateway(one_bad, lambda: OeeService().execute(dict(PLAN)))
check("execute 1 endpoint 503 -> nem (B93b: HTTPStatusError)", isinstance(err, httpx.HTTPStatusError), (rows, err))
rows, err, _, _ = with_gateway(lambda p, n: Resp(200, {"data": []}), lambda: OeeService().execute(dict(PLAN)))
check("execute toan 200 rong -> khong loi", err is None and rows == [], (rows, err))


# ------------------------------------------------------------------ (2) OP/OEE > 100%
def cal(line, proc, day, shift, minutes):
    return {"workCalendarSummaryItem": [{"process": {"code": proc, "line": {"code": line}}, "workDate": day,
                                         "shift": {"name": shift}, "workTime": minutes}]}


def scan(no, line, day, qty, tact):
    return {"prodOrderNo": no, "lineCode": line, "actualDate": day, "serialQty": qty, "tactTime": tact,
            "finalYn": "Y", "reflect": "Y"}


def make(data):
    svc = OeeService()

    async def fake(factory, path, params, token=None):
        return _Rows(data.get(path, []))

    svc._fetch_all = fake
    return svc


def run(data, group_by, factory="FAC01", d_from="2026-08-01", d_to="2026-08-31"):
    async def go():
        data_notes.begin()
        rows = await make(data).execute({"filters": {"factoryCode": factory, "from": d_from, "to": d_to},
                                         "group_by": list(group_by), "fixed_params": {"view": "oee"}})
        return rows, data_notes.snapshot()
    return _chay_dich_vu(go())


def over_notes(snap):
    return [(vi, en) for vi, en in snap["notes"] if vi.startswith("Số vô lý")]


DAYS7 = ["2026-08-01", "2026-08-03", "2026-08-06", "2026-08-10", "2026-08-14", "2026-08-20", "2026-08-24"]


def ba00(qtys, tact=60, line="BA00", proc="BA00-P1", minutes=450, cal_day="2026-08-14", days=DAYS7):
    """Lich 1 ngay, quet o cac ngay `days`; tact 60 s -> ideal phut = so luong."""
    return {
        "/work-calendar/search": [cal(line, proc, cal_day, "SHIFT 1", minutes)],
        SCAN_PATH: [scan("PO-%s" % line, line, d, q, tact) for d, q in zip(days, qtys)],
    }


# 2a) Kich ban BA00 T8: 1 ngay lich 450 phut, quet 7 ngay, ideal 2074,32 phut -> OP 460,96
Q7 = [300, 300, 300, 300, 300, 300, 274.32]
rows, snap = run(ba00(Q7), ("line", "month"))
r = rows[0] if rows else {}
check("BA00: 1 dong", len(rows) == 1, rows)
check("BA00: op giu nguyen 460.96 (khong cat ve 100)", r.get("op_pct") == 460.96, r)
check("BA00: oee giu nguyen > 100", r.get("oee_pct") is not None and r["oee_pct"] > 100, r)
check("BA00: work_days 1", r.get("work_days") == 1, r)
ov = over_notes(snap)
check("BA00: dung 1 ghi chu", len(ov) == 1, snap["notes"])
vi, en = ov[0] if ov else ("", "")
check("BA00: ghi chu dung mau", vi.startswith(
    "Số vô lý: BA00 / 2026-08 OP 460,96% > 100%") and
    "lịch làm việc MES có 1 ngày (450 phút) nhưng lượt quét có ở 7 ngày" in vi and
    vi.endswith("kiểm tra lịch làm việc."), vi)
check("BA00: OP vuot thi khong nhac OEE (OEE theo OP)", "OEE" not in vi, vi)
check("BA00: ban en", "OP 460.96% > 100%" in en and "1 day(s) (450 min) but scans on 7 day(s)" in en, en)

# 2b) Phut le: 450,5 phut -> "450,5" (vi) / "450.5" (en)
rows, snap = run(ba00(Q7, minutes=450.5), ("line", "month"))
ov = over_notes(snap)
check("phut le: vi dau phay", ov and "(450,5 phút)" in ov[0][0], ov)
check("phut le: en dau cham", ov and "(450.5 min)" in ov[0][1], ov)

# 2c) OP dung 100,0 -> khong ghi chu
rows, snap = run(ba00([450], days=["2026-08-14"]), ("line", "month"))
check("OP 100: op_pct 100.0", rows and rows[0]["op_pct"] == 100.0, rows)
check("OP 100: khong ghi chu", not over_notes(snap), snap["notes"])
# B53c2(1): 100,004 -> dong hien 100.0 -> so sanh tren so da lam tron -> KHONG ghi chu "100,00% > 100%"
rows, snap = run(ba00([450.018], days=["2026-08-14"]), ("line", "month"))
check("OP 100.004: op_pct 100.0", rows and rows[0]["op_pct"] == 100.0, rows)
check("OP 100.004: khong ghi chu (so tron 100,00 khong vuot)", not over_notes(snap), snap["notes"])
# 100,006 -> tron 100.01 > 100 -> co ghi chu, so trong ghi chu = so tren dong; cung ngay -> khong 'nhưng'
rows, snap = run(ba00([450.027], days=["2026-08-14"]), ("line", "month"))
check("OP 100.006: op_pct 100.01", rows and rows[0]["op_pct"] == 100.01, rows)
check("OP 100.006: so ghi chu = so dong", over_notes(snap) and "OP 100,01%" in over_notes(snap)[0][0],
      over_notes(snap))
check("OP 100.006: cung ngay -> khong 'nhưng'", over_notes(snap) and "nhưng" not in over_notes(snap)[0][0]
      and "(450 phút), lượt quét có ở 1 ngày" in over_notes(snap)[0][0], over_notes(snap))

# 2d) op None: thieu tact -> khong ghi chu OP vuot (du so luong rat lon)
rows, snap = run(ba00([99999], tact=None, days=["2026-08-14"]), ("line", "month"))
check("thieu tact: op None", rows and rows[0]["op_pct"] is None, rows)
check("thieu tact: khong ghi chu vuot", not over_notes(snap), snap["notes"])
# no_scan: khong luot quet -> khong ghi chu vuot
d = ba00(Q7)
d[SCAN_PATH] = []
rows, snap = run(d, ("line", "month"))
check("no_scan: khong ghi chu vuot", not over_notes(snap), snap["notes"])

# 2e) Theo ca -> OP None -> khong ghi chu OP
rows, snap = run(ba00(Q7), ("line", "shift"))
check("theo ca: op None", rows and all(x["op_pct"] is None for x in rows), rows)
check("theo ca: khong ghi chu vuot", not over_notes(snap), snap["notes"])

# 2f) Nhieu nhom -> mot dong, toi da 5 nhom
d = {"/work-calendar/search": [], SCAN_PATH: []}
for i in range(7):
    ln = "L%d" % i
    x = ba00(Q7, line=ln, proc=ln + "-P")
    d["/work-calendar/search"] += x["/work-calendar/search"]
    d[SCAN_PATH] += x[SCAN_PATH]
rows, snap = run(d, ("line",))
ov = over_notes(snap)
check("nhieu nhom: 7 dong deu giu so", len(rows) == 7 and all(x["op_pct"] == 460.96 for x in rows), rows)
check("nhieu nhom: dung 1 ghi chu", len(ov) == 1, snap["notes"])
check("nhieu nhom: 5 nhom + phan con lai", ov and ov[0][0].count("> 100%") == 5 and "(+2 nhóm)" in ov[0][0], ov)
check("nhieu nhom: en", ov and ov[0][1].count("> 100%") == 5 and "(+2 groups)" in ov[0][1], ov)
# Dung 5 nhom -> khong co phan "+"
d5 = {k: [x for x in v if (x.get("lineCode") or
                           x["workCalendarSummaryItem"][0]["process"]["line"]["code"]) in
           ("L0", "L1", "L2", "L3", "L4")] for k, v in d.items()}
rows, snap = run(d5, ("line",))
ov = over_notes(snap)
check("5 nhom: khong '+'", ov and ov[0][0].count("> 100%") == 5 and "+" not in ov[0][0], ov)

# 2g) DJVN1 mot ca
rows, snap = run(ba00(Q7, line="DJ01", proc="DJ01-P"), ("line",), factory="DJVN1")
check("DJVN1: op giu nguyen", rows and rows[0]["op_pct"] == 460.96, rows)
check("DJVN1: co ghi chu", len(over_notes(snap)) == 1 and "DJ01 OP 460,96%" in over_notes(snap)[0][0],
      snap["notes"])
check("DJVN1: factoryCode dong", rows and rows[0].get("factoryCode") == "DJVN1", rows)

# 2h) Tu va mau cung tap: ngay quet cua line khac khong dem vao BA00
d = ba00(Q7)
d[SCAN_PATH] += [scan("PO-X", "BA01", dd, 1, 60) for dd in ("2026-08-02", "2026-08-04", "2026-08-05")]
rows, snap = run(d, ("line", "month"))
ov = over_notes(snap)
check("cung tap: BA00 van 7 ngay quet", ov and "BA00 / 2026-08 OP 460,96%" in ov[0][0]
      and "có ở 7 ngày" in ov[0][0], ov)
check("cung tap: BA01 khong lich -> op None, khong vao ghi chu", ov and "BA01" not in ov[0][0], ov)

# 2i) Theo ngay: ngay quet tinh dung theo nhom ngay
rows, snap = run(ba00([900], days=["2026-08-14"]), ("line", "date"))
ov = over_notes(snap)
check("theo ngay: 1 ngay lich / 1 ngay quet", ov and "BA00 / 2026-08-14 OP 200,00%" in ov[0][0]
      and "1 ngày (450 phút), lượt quét có ở 1 ngày" in ov[0][0], ov)

# 2j) Ca bien so: ideal tran float -> op None, khong 'inf' lot ra; oper <= 0 -> op None
rows, snap = run(ba00([1e10], tact=1e308, days=["2026-08-14"]), ("line", "month"))
check("inf: op None", rows and rows[0]["op_pct"] is None, rows)
check("inf: oee None", rows and rows[0]["oee_pct"] is None, rows)
check("inf: khong ghi chu vuot", not over_notes(snap), snap["notes"])
check("inf: khong chu inf trong ghi chu", not any("inf" in vi.lower() for vi, _ in snap["notes"]), snap["notes"])
d = ba00(Q7)
d["/production/search-v2"] = [{"workStation": {"process": {"code": "BA00-P1", "line": {"code": "BA00"}}},
                               "lossDate": "2026-08-14", "shift": {"name": "SHIFT 1"}, "lossTime": 450 * 60,
                               "lossCause": {}}]
rows, snap = run(d, ("line", "month"))
check("oper 0: op None", rows and rows[0]["op_pct"] is None, rows)
check("oper 0: khong ghi chu vuot", not over_notes(snap), snap["notes"])
# OEE > 100 khi OP <= 100 (loss am -> OA 200%): giu so, ghi chu neu OEE
d = ba00([900], days=["2026-08-14"])
d["/production/search-v2"] = [{"workStation": {"process": {"code": "BA00-P1", "line": {"code": "BA00"}}},
                               "lossDate": "2026-08-14", "shift": {"name": "SHIFT 1"}, "lossTime": -450 * 60,
                               "lossCause": {}}]
rows, snap = run(d, ("line", "month"))
ov = over_notes(snap)
# B09d3b: doan dung am bi loai (luat chu SP 20/09) -> OA 100 (khong con 200), gio chay 450 chu khong 900 nen OP
# 200 / OEE 200 va ghi chu chuyen sang OP; co ghi chu "Đã loại 1 đoạn dừng không hợp lệ". Ca "OEE > 100 khi
# OP <= 100" khong con dung duoc qua API (OA <= 100 khi moi doan dung >= 0).
check("OEE vuot: doan am bi loai -> oa 100, op 200", rows and rows[0]["oa_pct"] == 100.0
      and rows[0]["op_pct"] == 200.0 and rows[0]["oee_pct"] == 200.0, rows)
check("OEE vuot: ghi chu OP (khong con OEE), co ghi chu loai doan am",
      ov and "BA00 / 2026-08 OP 200,00% > 100%" in ov[0][0]
      and any("Đã loại 1 đoạn dừng không hợp lệ" in vi and "-450 phút" in vi for vi, _ in snap["notes"]),
      snap["notes"])
# Bang rong -> khong ghi chu, khong loi
rows, snap = run({}, ("line",))
check("rong: 0 dong, khong ghi chu", rows == [] and not over_notes(snap), (rows, snap["notes"]))
# OP < 100 binh thuong -> khong ghi chu
rows, snap = run(ba00([300], days=["2026-08-14"]), ("line", "month"))
check("OP 66,67: khong ghi chu", rows and rows[0]["op_pct"] == 66.67 and not over_notes(snap), (rows, snap))

print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
