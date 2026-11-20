# -*- coding: utf-8 -*-
"""E846 — dem_serial split by line (GS E846, branch (i) SPLIT).
Evidence: every scan record carries its own line — liet_ke maps
r.get("lineCode") to 'line' (:945), _loc_dong filters per row on
r.get("lineCode") (:889), detail test fixture has lineCode CA01.
Cases (real chay() with stubbed _fetch_all, 0 MES / 0 LLM):
(A) group_by ['line'], 5 scans L1=2 L2=3 -> 2 rows; (B) no group_by ->
1 total row of 5; (C) record without lineCode -> own group with empty
line key in rows, label only in chat_text via khung_tra_loi (vi/en/ko);
(D) no machine -> HoiLai hoi_may; (A3) plan-level group_by splits.
Run: python tests/test_e846_dem_serial_theo_line.py (from Backend).
"""
import asyncio
import io
import os
import sys
import types
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

# groq_keys.py is absent from this tree: stub it in sys.modules first.
_stub = types.ModuleType("app.ai.groq_keys")
_stub.has_keys = lambda: False


async def _stub_chat_async(payload, timeout=None):
    raise RuntimeError("groq_keys stub: no LLM in this test")


def _stub_chat_sync(payload, timeout=None):
    raise RuntimeError("groq_keys stub: no LLM in this test")


_stub.chat_async = _stub_chat_async
_stub.chat_sync = _stub_chat_sync
_stub.soonest_wait = lambda: 0.0
_stub.keys_overview = lambda: {"items": []}
_stub.status = lambda: {"keys": 0}
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
sys.modules.setdefault("app.ai.groq_keys", _stub)

from app.adapters import dem_serial_service as D  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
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
CAU = "may airleak test 1 tu luc 19h04 den 20h04 co bao nhieu so serial len he thong"
DM = [{"equipment_code": "TMS-029-0001", "equipment_name": "CAS01-110 (Air Leak Test)",
       "equipment_class_name": "Air Leak Tester", "line_id": 1, "state": "RUNNING"}]


def row(utc, line=None, serial=None):
    r = {"factoryCode": "FAC01", "process": "AIRLEAK1", "serialQty": 1, "productionTime": utc,
         "actualDate": "2026-10-19", "modelCode": "M1", "prodOrderNo": "PO1"}
    if line is not None:
        r["lineCode"] = line
    if serial is not None:
        r["serialNo"] = serial
    return r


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

    def run(self, args=None, may="airleak test 1", plan_group_by=None, locale="vi"):
        svc = get_oee_service()
        sv = (svc._fetch_all, D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen,
              gio_vn.bay_gio, time_expressions.find)
        svc._fetch_all, D._cong_doan = self.fetch, self.cong_doan
        thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen = self.nap, self.co_quyen
        gio_vn.bay_gio = lambda now=None: BAY_GIO if now is None else sv[4](now)
        time_expressions.find = lambda t, today=None: {"from": "2026-10-19", "to": "2026-10-19",
                                                        "key": "time_window", "gio_tu": "19:04", "gio_den": "20:04"}
        try:
            _args = {"gio_tu": "19:04", "gio_den": "20:04", "ngay": "2026-10-19"}
            _args.update(args or {})
            khung = {"doi_tuong": [{"nguyen_van": may, "loai": "may"}]} if may is not None else {"doi_tuong": []}
            plan = {"filters": {"factoryCode": "TMS"}, "args": _args, "text": CAU, "locale": locale, "khung": khung}
            if plan_group_by is not None:
                plan["group_by"] = plan_group_by
            from app.adapters import auth_plan as _ap
            khai = _ap.nguoi_hoi({"mes_token": "tok-gia"})
            try:
                with khai:
                    return asyncio.run(D.chay(plan))
            except D._CauCoDinh as e:
                return {"loi": e, "chat_text": e.text("vi"), "rows": []}
        finally:
            (svc._fetch_all, D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen,
             gio_vn.bay_gio, time_expressions.find) = sv


# 5 scans inside 19:04-20:04 VN (= 12:04-13:04 UTC): L1 x2, L2 x3.
DATA_A = [row("2026-10-19T12:10:00Z", line="L1"), row("2026-10-19T12:20:00Z", line="L1"),
          row("2026-10-19T12:30:00Z", line="L2"), row("2026-10-19T12:40:00Z", line="L2"),
          row("2026-10-19T12:50:00Z", line="L2")]

# (A) direct helper: counts come from each line's own records.
theo = D._dem_theo_line(DATA_A, HOM_NAY, "19:04", "20:04")
check("A helper splits L1=2 L2=3", theo == [{"line": "L1", "so_serial": 2, "so_luot": 2, "manual_dong": 0, "manual_qty": 0},
                                        {"line": "L2", "so_serial": 3, "so_luot": 3, "manual_dong": 0, "manual_qty": 0}], theo)

# (A) real chay() with group_by ['line'] in args.
r = Env(DATA_A).run(args={"group_by": ["line"]})
check("A 2 rows, L1=2 L2=3", r["rows"] and [(x.get("line"), x["so_serial"]) for x in r["rows"]] == [("L1", 2), ("L2", 3)], r["rows"])
check("A rows sum to the total 5", r["rows"] and sum(x["so_serial"] for x in r["rows"]) == 5, r["rows"])
check("A chat lists both lines", "L1: 2" in r["chat_text"] and "L2: 3" in r["chat_text"], r["chat_text"])
check("A chat keeps the total", "5" in r["chat_text"], r["chat_text"])
check("A rows keep may/ngay/window", r["rows"] and all(x.get("may") == "TMS-029-0001" and x.get("ngay") == "2026-10-19" for x in r["rows"]), r["rows"])

# (A-en) known lines in English: each row must be the exact ktl line for "en"
# (compared against ktl, never a hardcoded sentence) and must not be the vi
# row for the same line. Compare whole lines: the vi row is a prefix of the
# en row, so a substring check would pass even when the vi row leaks in.
r_en_a = Env(DATA_A).run(args={"group_by": ["line"]}, locale="en")
_en_lines = r_en_a["chat_text"].splitlines()
check("A-en L1 row is the en ktl line", ktl.cau("ds_line_row", "en", line="L1", so=2) in _en_lines, r_en_a["chat_text"])
check("A-en L1 row is not the vi ktl line", ktl.cau("ds_line_row", "vi", line="L1", so=2) not in _en_lines, r_en_a["chat_text"])
check("A-en L2 row is the en ktl line", ktl.cau("ds_line_row", "en", line="L2", so=3) in _en_lines, r_en_a["chat_text"])
check("A-en L2 row is not the vi ktl line", ktl.cau("ds_line_row", "vi", line="L2", so=3) not in _en_lines, r_en_a["chat_text"])

# (A-ko) known lines in Korean: each row must be the exact ktl line for "ko"
# and must be neither the vi nor the en row for the same line (whole lines,
# as above).
r_ko_a = Env(DATA_A).run(args={"group_by": ["line"]}, locale="ko")
_ko_lines = r_ko_a["chat_text"].splitlines()
check("A-ko L1 row is the ko ktl line", ktl.cau("ds_line_row", "ko", line="L1", so=2) in _ko_lines, r_ko_a["chat_text"])
check("A-ko L1 row is not the vi ktl line", ktl.cau("ds_line_row", "vi", line="L1", so=2) not in _ko_lines, r_ko_a["chat_text"])
check("A-ko L1 row is not the en ktl line", ktl.cau("ds_line_row", "en", line="L1", so=2) not in _ko_lines, r_ko_a["chat_text"])
check("A-ko L2 row is the ko ktl line", ktl.cau("ds_line_row", "ko", line="L2", so=3) in _ko_lines, r_ko_a["chat_text"])
check("A-ko L2 row is not the vi ktl line", ktl.cau("ds_line_row", "vi", line="L2", so=3) not in _ko_lines, r_ko_a["chat_text"])
check("A-ko L2 row is not the en ktl line", ktl.cau("ds_line_row", "en", line="L2", so=3) not in _ko_lines, r_ko_a["chat_text"])

# (A3) group_by at plan level also splits.
r3 = Env(DATA_A).run(plan_group_by=["line"])
check("A3 plan-level group_by splits", r3["rows"] and [(x.get("line"), x["so_serial"]) for x in r3["rows"]] == [("L1", 2), ("L2", 3)], r3["rows"])

# (B) no group_by: one total row, unchanged shape, no per-line lines.
r = Env(DATA_A).run()
check("B 1 total row of 5", r["rows"] and len(r["rows"]) == 1 and r["rows"][0]["so_serial"] == 5, r["rows"])
check("B total row has no line key", r["rows"] and "line" not in r["rows"][0], r["rows"])
check("B chat has no per-line lines", "L1: 2" not in r["chat_text"] and "L2: 3" not in r["chat_text"], r["chat_text"])

# (C) a record without lineCode: its own group, labelled, not split, not dropped.
DATA_C = [row("2026-10-19T12:10:00Z", line="L1"), row("2026-10-19T12:20:00Z"), row("2026-10-19T12:30:00Z"),
          row("2026-10-19T12:40:00Z", line="L2")]
r = Env(DATA_C).run(args={"group_by": ["line"]})
check("C 3 rows incl unknown group", r["rows"] and {x.get("line"): x["so_serial"] for x in r["rows"]} == {"L1": 1, "L2": 1, "": 2}, r["rows"])
check("C chat names the unknown group (vi)", "Kh\u00f4ng r\u00f5 line: 2" in r["chat_text"], r["chat_text"])
check("C chat has no unaccented literal", "khong ro line" not in r["chat_text"], r["chat_text"])
check("C chat lists known lines", "L1: 1" in r["chat_text"] and "L2: 1" in r["chat_text"], r["chat_text"])
check("C rows sum to the total 4", r["rows"] and sum(x["so_serial"] for x in r["rows"]) == 4, r["rows"])

# (C-en) same groups in English: rows keep the raw line code (""), chat uses the en label.
r_en = Env(DATA_C).run(args={"group_by": ["line"]}, locale="en")
check("C-en rows keep empty line key", r_en["rows"] and {x.get("line"): x["so_serial"] for x in r_en["rows"]} == {"L1": 1, "L2": 1, "": 2}, r_en["rows"])
check("C-en chat names the unknown group", "Unknown line: 2" in r_en["chat_text"] and "L1: 1" in r_en["chat_text"], r_en["chat_text"])
check("C-en chat has no unaccented literal", "khong ro line" not in r_en["chat_text"], r_en["chat_text"])

# (C-ko) same groups in Korean: rows keep the raw line code (""), chat uses the ko label (Hangul).
r_ko = Env(DATA_C).run(args={"group_by": ["line"]}, locale="ko")
check("C-ko rows keep empty line key", r_ko["rows"] and {x.get("line"): x["so_serial"] for x in r_ko["rows"]} == {"L1": 1, "L2": 1, "": 2}, r_ko["rows"])
check("C-ko chat names the unknown group", "\uC54C \uC218 \uC5C6\uB294 \uB77C\uC778: 2" in r_ko["chat_text"] and "L1: 1" in r_ko["chat_text"], r_ko["chat_text"])
check("C-ko chat has Hangul", any("\uAC00" <= ch <= "\uD7A3" for ch in r_ko["chat_text"]), r_ko["chat_text"])
check("C-ko chat has no unaccented literal", "khong ro line" not in r_ko["chat_text"], r_ko["chat_text"])

# (D) no machine: still asks back for the machine.
r = Env(DATA_A).run(may=None)
check("D no machine -> HoiLai hoi_may", "loi" in r and getattr(r["loi"], "ly_do", "") == "hoi_may", r.get("loi"))

if fails:
    print("SAI %d/%d" % (fails, total))
else:
    print("DAT %d/%d" % (total, total))
print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)
