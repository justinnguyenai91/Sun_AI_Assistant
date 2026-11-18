# -*- coding: utf-8 -*-
"""KHOAN-LIET-KE-SERIAL-SUA-V1 — liet_ke() in dem_serial_service: the detail listing behind
args.detail=true of the dem_serial tool (no new tool, no new arg).

Checks (hand-written stub rows, 0 MES / 0 LLM):
  * liet_ke shares dem()'s filter: DISTINCT by normalized label keeping the FIRST (earliest)
    scan; sorted by VN scan time, ties by label; a label-less scan is its own row; when no
    row carries a label every scan is listed (rows == so_luot); MANUAL rows stay out;
    out-of-window / unreadable time / unreadable qty stay out; per-line windows apply.
  * Invariant: len(liet_ke(...)) == dem(...)['so_serial'] on the same rows.
  * Whitelist columns only (serial, scan_time, model, po, line, station): a raw row carrying
    commonCodeShift with an email never leaks into a detail row.
  * chay() with args.detail is True: detail rows from the SAME fetched items (exactly one
    MES call, the asker's token), chat_text is the unchanged count summary, cap 1000 rows
    with bi_cat_chi_tiet=True; without detail (or detail not exactly True) the result is the
    old summary shape, byte for byte.
  * /analyze with a dem_serial ticket carrying detail=true: planner_result.data holds the
    detail rows and chat_text still reports the count.
Run: python tests/test_liet_ke_serial.py (from Backend).
"""
import asyncio
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
# NOTE: no sys.stdout re-wrap here — the /analyze harness (test_dinh_tuyen_chung head)
# installs its own wrapper, and a second wrapper over the same buffer gets closed by it.

from app.adapters import dem_serial_service as D  # noqa: E402
from app.adapters.oee_service import _Rows, get_oee_service  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import thuc_the, time_expressions  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


VN = timezone(timedelta(hours=7))
HOM_NAY = date(2026, 10, 19)
BAY_GIO = datetime(2026, 10, 19, 21, 0, tzinfo=VN)


def row(utc, qty=1, serial=None, **kw):
    r = {"factoryCode": "FAC01", "process": "AIRLEAK1", "serialQty": qty, "productionTime": utc,
         "actualDate": "2026-10-19", "modelCode": "M1", "prodOrderNo": "PO1", "lineCode": "CA01",
         "workstation": "WS1"}
    if serial is not None:
        r["serialNo"] = serial
    r.update(kw)
    return r


# Window 19:04-20:04 VN == 12:04-13:04 UTC.
# 1. DISTINCT keeps the earliest scan; sorted by VN time; scan_time is VN, not UTC.
rows1 = [row("2026-10-19T12:20:00Z", serial="S1", modelCode="M-LATE"),
         row("2026-10-19T12:15:00Z", serial="S2"),
         row("2026-10-19T12:10:00Z", serial="S1", modelCode="M-EARLY")]
lk1 = D.liet_ke(rows1, HOM_NAY, "19:04", "20:04")
check("1 DISTINCT: 2 rows for S1 x2 + S2", len(lk1) == 2, lk1)
check("1 earliest scan kept (19:10 VN, fields of the early row)",
      lk1[0]["serial"] == "S1" and lk1[0]["scan_time"] == "19:10:00" and lk1[0]["model"] == "M-EARLY", lk1)
check("1 sorted ascending by VN scan time", [x["scan_time"] for x in lk1] == ["19:10:00", "19:15:00"], lk1)
check("1 invariant rows == dem so_serial", len(lk1) == D.dem(rows1, HOM_NAY, "19:04", "20:04")["so_serial"])

# 2. Tie at the same scan time -> by label.
rows2 = [row("2026-10-19T12:30:00Z", serial="B2"), row("2026-10-19T12:30:00Z", serial="A1")]
lk2 = D.liet_ke(rows2, HOM_NAY, "19:04", "20:04")
check("2 tie broken by label", [x["serial"] for x in lk2] == ["A1", "B2"], lk2)

# 3. Label-less scan is its own row; invariant still holds.
rows3 = [row("2026-10-19T12:05:00Z", serial="S1"), row("2026-10-19T12:06:00Z"),
         row("2026-10-19T12:07:00Z", serial="S1")]
lk3 = D.liet_ke(rows3, HOM_NAY, "19:04", "20:04")
d3 = D.dem(rows3, HOM_NAY, "19:04", "20:04")
check("3 label-less row listed with empty serial", len(lk3) == 2 and lk3[1]["serial"] == "" and lk3[1]["scan_time"] == "19:06:00", lk3)
check("3 invariant rows == so_serial (2)", len(lk3) == d3["so_serial"] == 2, (lk3, d3))

# 4. No label anywhere -> every scan listed (rows == so_luot).
rows4 = [row("2026-10-19T12:0%d:00Z" % m) for m in (5, 6, 7)]
lk4 = D.liet_ke(rows4, HOM_NAY, "19:04", "20:04")
d4 = D.dem(rows4, HOM_NAY, "19:04", "20:04")
check("4 no-label branch: rows == so_luot == so_serial", len(lk4) == d4["so_luot"] == d4["so_serial"] == 3, (lk4, d4))

# 5. MANUAL stays out; out-of-window / bad time / bad qty stay out.
rows5 = [row("2026-10-19T12:10:00Z", serial="S1"),
         row("2026-10-19T12:11:00Z", qty=40, serial="MAN"),
         row("2026-10-19T13:04:00Z", serial="OUT"),
         row("hong", serial="BADTIME"),
         row("2026-10-19T12:12:00Z", qty=0, serial="BADQTY"),
         row("2026-10-19T12:13:00Z", qty="x", serial="BADQTY2")]
lk5 = D.liet_ke(rows5, HOM_NAY, "19:04", "20:04")
d5 = D.dem(rows5, HOM_NAY, "19:04", "20:04")
check("5 only S1 listed", [x["serial"] for x in lk5] == ["S1"], lk5)
check("5 dem agrees (manual 1, bo_dong 3)", d5["manual_dong"] == 1 and d5["bo_dong"] == 3 and len(lk5) == d5["so_serial"], d5)

# 6. Per-line window: CA02 runs 19:30-20:04, so its 19:10 scan is out; CA01 keeps the shared window.
win = {"CA02": (datetime(2026, 10, 19, 19, 30, tzinfo=VN), datetime(2026, 10, 19, 20, 4, tzinfo=VN))}
rows6 = [row("2026-10-19T12:10:00Z", serial="L1"), row("2026-10-19T12:10:00Z", serial="L2", lineCode="CA02"),
         row("2026-10-19T12:40:00Z", serial="L3", lineCode="CA02")]
lk6 = D.liet_ke(rows6, HOM_NAY, "19:04", "20:04", win)
d6 = D.dem(rows6, HOM_NAY, "19:04", "20:04", win)
check("6 per-line window applied", [x["serial"] for x in lk6] == ["L1", "L3"] and len(lk6) == d6["so_serial"], (lk6, d6))

# 7. Whitelist: no raw-row dump; commonCodeShift email never leaks; station falls back to process.
rows7 = [row("2026-10-19T12:10:00Z", serial="S1", workstation="",
             commonCodeShift={"code": "NV1", "name": "a@b.example"}, finalYn="Y", status=None, boxLabel="BL1")]
lk7 = D.liet_ke(rows7, HOM_NAY, "19:04", "20:04")
check("7 keys are exactly the whitelist", len(lk7) == 1 and set(lk7[0].keys()) == set(D.CHI_TIET_KEYS), lk7)
check("7 no email / raw field leaks", "a@b.example" not in str(lk7) and "commonCodeShift" not in str(lk7), lk7)
check("7 station falls back to process, po/line/model mapped",
      lk7[0]["station"] == "AIRLEAK1" and lk7[0]["po"] == "PO1" and lk7[0]["line"] == "CA01" and lk7[0]["model"] == "M1", lk7)
check("7 station prefers workstation", D.liet_ke(rows1, HOM_NAY, "19:04", "20:04")[0]["station"] == "WS1")


# ---- chay(): stub every external point like test_b66_dem_serial's Env ----
DM = [{"equipment_code": "TMS-029-0001", "equipment_name": "CAS01-110 (Air Leak Test)",
       "equipment_class_name": "Air Leak Tester", "line_id": 1, "state": "RUNNING"}]
CAU = "may airleak test 1 tu luc 19h04 den 20h04 co bao nhieu so serial len he thong"


class Env:
    def __init__(self, data):
        self.data, self.calls = data, []

    async def fetch(self, factory, path, params, token=None):
        self.calls.append((factory, path, dict(params), token))
        return _Rows(self.data)

    async def cong_doan(self, fac, ma):
        return {"process_id": 77, "so_may": 1}

    async def nap(self, fac):
        return [dict(x, factory="FAC01") for x in DM]

    async def co_quyen(self, fac, args=None):
        return []

    def run(self, args=None, token="tok-gia"):
        svc = get_oee_service()
        sv = (svc._fetch_all, D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen,
              gio_vn.bay_gio, time_expressions.find)
        svc._fetch_all, D._cong_doan = self.fetch, self.cong_doan
        thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen = self.nap, self.co_quyen
        gio_vn.bay_gio = lambda now=None: BAY_GIO if now is None else sv[4](now)
        time_expressions.find = lambda t, today=None: {"from": "2026-10-19", "to": "2026-10-19", "key": "time_window",
                                                       "gio_tu": "19:04", "gio_den": "20:04"}
        try:
            # E300 (V2): the window arrives through args, not the find stub;
            # an ask-back is returned as a result dict instead of escaping.
            a = {"gio_tu": "19:04", "gio_den": "20:04", "ngay": "2026-10-19"}
            a.update(args or {})
            # E300 (E312): the ticket frame carries the machine the question
            # names; the service never reads it from the text.
            plan = {"filters": {"factoryCode": "TMS"}, "args": a, "text": CAU, "locale": "vi",
                    "khung": {"doi_tuong": [{"nguyen_van": "airleak test 1", "loai": "may"}]}} 
            from app.adapters import auth_plan as _ap
            khai = _ap.nguoi_hoi({"mes_token": token})
            with khai:
                try:
                    return asyncio.run(D.chay(plan))
                except D.HoiLai as e:
                    return {"loi": e, "chat_text": e.text("vi"), "rows": []}
        finally:
            (svc._fetch_all, D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen,
             gio_vn.bay_gio, time_expressions.find) = sv


DATA = [row("2026-10-19T12:20:00Z", serial="S1"), row("2026-10-19T12:10:00Z", serial="S2"),
        row("2026-10-19T12:15:00Z", serial="S1")]
# 8. detail=True: detail rows, ONE MES call with the asker's token, chat_text = count summary.
e8 = Env(DATA)
r8d = e8.run(args={"detail": True})
r8n = Env(DATA).run()
check("8 detail rows are the listing (2 distinct, sorted)",
      [x["serial"] for x in r8d["rows"]] == ["S2", "S1"], r8d["rows"])
check("8 detail made exactly 1 MES call with the asker token", len(e8.calls) == 1 and e8.calls[0][3] == "tok-gia", e8.calls)
check("8 chat_text unchanged vs the count run", r8d["chat_text"] == r8n["chat_text"], r8d["chat_text"])
check("8 not flagged as cut", r8d.get("bi_cat_chi_tiet") is False, list(r8d.keys()))

# 9. No detail / detail not exactly True -> the old summary result, byte for byte.
for ten, a9 in (("absent", {}), ("False", {"detail": False}), ("string 'true'", {"detail": "true"})):
    r9 = Env(DATA).run(args=a9)
    check("9 detail %s -> summary shape only" % ten,
          set(r9.keys()) == {"chat_text", "rows"} and r9["rows"] == [{"may": "TMS-029-0001", "ngay": "2026-10-19",
          "gio_tu": "19:04", "gio_den": "20:04", "so_serial": 2, "so_luot": 3, "manual_dong": 0, "manual_qty": 0}], r9)

# 10. Cap: 1005 distinct serials -> 1000 rows (first by time) + bi_cat_chi_tiet True.
big = []
for i in range(1005):
    phut, giay = divmod(i, 60)
    big.append(row("2026-10-19T12:%02d:%02dZ" % (4 + phut % 56, giay), serial="S%04d" % i))
r10 = Env(big).run(args={"detail": True})
check("10 capped at 1000 rows with the cut flag", len(r10["rows"]) == 1000 and r10.get("bi_cat_chi_tiet") is True,
      (len(r10["rows"]), r10.get("bi_cat_chi_tiet")))
check("10 cap keeps the earliest scans first", r10["rows"][0]["scan_time"] == "19:04:00", r10["rows"][:1])


# ---- 11. /analyze: a dem_serial ticket with detail=true (harness of test_b66_noi) ----
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
SRC = open(os.path.join(HERE, "test_dinh_tuyen_chung.py"), encoding="utf-8").read()
CUT = SRC.index("logging.disable(logging.NOTSET)")
NS = {"__name__": "dtc11", "__file__": os.path.join(HERE, "test_dinh_tuyen_chung.py")}
exec(compile(SRC[:CUT], "test_dinh_tuyen_chung(phan dau)", "exec"), NS)  # noqa: S102
import _fake_selector as fs  # noqa: E402

install11, restore11, ask11 = NS["install"], NS["restore"], NS["ask"]
TestClient11, appmod11 = NS["TestClient"], NS["appmod"]
# E300 (V2): the ticket also carries the window as a frame with explicit
# hours (the service no longer reads the window from the question text).
# E300 (E312): the ticket also carries the machine the question names.
DS_DETAIL = fs.data("dem_serial", {"detail": True}, period={
    "kieu": "trong_ngay", "nguyen_van": "tu luc 19h04 den 20h04",
    "ngay": {"vi_tri": "nay"},
    "bat_dau": "gio", "gio_bat_dau_nguyen_van": "19h04",
    "ket_thuc": "gio", "gio_ket_thuc_nguyen_van": "20h04"},
    doi_tuong=[{"nguyen_van": "airleak test 1", "loai": "may"}])
MES11 = {"goi": 0}
DATA11 = [row("2026-10-19T12:10:00Z", serial="S1"), row("2026-10-19T12:20:00Z", serial="S2"),
          row("2026-10-19T12:15:00Z", serial="S1")]


async def fetch11(self_or_f, *a, **k):
    MES11["goi"] += 1
    return _Rows(DATA11)


async def cong_doan11(fac, ma):
    return {"process_id": 77, "so_may": 1}


async def nap11(fac):
    return [dict(x, factory="FAC01") for x in DM]


async def co_quyen11(fac, args=None):
    return []


def chay11():
    import logging
    logging.disable(logging.CRITICAL)
    install11()
    svc = get_oee_service()
    sv = (svc._fetch_all, D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen, gio_vn.bay_gio)
    svc._fetch_all = lambda *a, **k: fetch11(None, *a, **k)
    D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen = cong_doan11, nap11, co_quyen11
    gio_vn.bay_gio = lambda now=None: BAY_GIO if now is None else sv[4](now)
    cau11 = "máy airleak test 1 từ lúc 19h04 đến 20h04 có bao nhiêu số serial lên hệ thống"
    try:
        fs.install(lambda q: DS_DETAIL if q == cau11 else None)
        client = TestClient11(appmod11.app, raise_server_exceptions=False)
        ctx = appmod11.context_manager
        goc_luu = ctx.save_message

        async def luu(**kw):
            return None

        ctx.save_message = luu
        try:
            code, b = ask11(client, cau11, None, "lk11")
        finally:
            ctx.save_message = goc_luu
        data11 = (b.get("planner_result") or {}).get("data") or []
        txt11 = str(b.get("chat_text") or "")
        check("11 /analyze detail: planner_result.data holds the 2 detail rows, sorted",
              code == 200 and [x.get("serial") for x in data11] == ["S1", "S2"], (code, data11))
        check("11 /analyze detail: chat_text still reports the count 2", "**2**" in txt11, txt11[:200])
        check("11 /analyze detail: MES called, source is dem_serial",
              MES11["goi"] >= 1 and str((b.get("intent") or {}).get("source") or "") == "dem_serial",
              (MES11, (b.get("intent") or {})))
    finally:
        svc._fetch_all, D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen, gio_vn.bay_gio = sv
        restore11()


chay11()

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)

