# -*- coding: utf-8 -*-
"""E926 — dem_serial group_by [line] (GS E926, branch (a)).

The config now declares what the service really splits by: tools.yaml
dem_serial group_by [line] (was []). The service splits by line only
(dem_serial_service.py:1786-1799, _dem_theo_line :1047); any other
requested dimension reaches the service but is never split there.

Cases (flat ticket -> ticket_adapter.to_legacy_obj -> hieu_cau.kiem_khung
-> tool_selector._validate; real chay() with stubbed _fetch_all, 0 MES /
0 LLM; reconcile.find_mismatches on the rows the service returned):
(1) config declares [line]; (2) chia_theo ['line'] -> validated
args.group_by == ['line'], frame chieu ['line']; (3) ['shift'] ->
_validate KEEPS ['shift'] (see note below), frame chieu ['shift'];
(4) ['line', 'shift'] -> _validate keeps both, frame chieu both;
(5) no chia_theo -> no group_by in validated args, no frame chieu;
(6) prompt dem_serial line reads 'group_by: line'; (7) service with
validated ['line'] args on 2-line rows -> rows L1=2, L2=3 with a line
field; (8) E935: service with validated ['shift'] args no longer drops
the split: it tries to split by shift from the calendar read in the
turn, but this fixture has no calendar (explicit hours, no lich stub),
so it falls back to 1 total row of 5, no line/shift key, plus the
no-calendar statement (ds_shift_split_no_calendar, V2); the real split
is pinned in test_e935 (a);
(9) mixed validated args -> service still splits by line only here
(no calendar, so the shift half falls back); (10) reconcile shift-only: frame chieu ['shift'], the grouping
the service really performed ([]) and total rows -> exactly one s4
for 'shift'; (11) reconcile mixed: frame chieu ['line', 'shift'],
service grouping ['line'], line rows -> exactly one s4 for 'shift',
none for 'line'; (12) reconcile line-only -> no mismatch.

NOTE (deviation from the ticket wording, CAN-S2): the ticket says
"['shift'] -> group_by is dropped" and "['line','shift'] -> keep
['line']" at _validate. That is not what _validate does: E158-D-V2
(tool_selector.py:1837-1855) keeps every dimension of the known
vocabulary (the union of all tools.yaml group_by lists), and only an
empty declared list drops group_by (E916). Dropping 'shift' inside
_validate would need a tool_selector.py change, which this ticket
forbids. E935 changed the service half of that outcome: the service now
tries the shift split from the calendar read in the turn and falls back
to one total row plus the no-calendar sentence when there is no calendar
(case (8) pins the fallback; test_e935 pins the real split). Cases
(3)/(4) pin the real _validate behaviour; cases (10)/(11) pin the
fallback grouping ([]) for this no-calendar fixture.

Run: python tests/test_e926_dem_serial_line.py (from Backend).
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
from app.adapters.oee_service import _Rows, get_oee_service  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import (  # noqa: E402
    reconcile as rc,
    thuc_the,
    ticket_adapter as ta,
    time_expressions,
    tool_selector as ts,
)
from app.planner.hieu_cau import kiem_khung as kk  # noqa: E402
from app.planner import prompt_build as pb  # noqa: E402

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
TG = {"kieu": "trong_ngay", "nguyen_van": "tu luc 19h04 den 20h04", "vi_tri": "nay",
      "bat_dau": "gio", "gio_bat_dau_nguyen_van": "19h04",
      "ket_thuc": "gio", "gio_ket_thuc_nguyen_van": "20h04"}


def row(utc, line=None):
    r = {"factoryCode": "FAC01", "process": "AIRLEAK1", "serialQty": 1, "productionTime": utc,
         "actualDate": "2026-10-19", "modelCode": "M1", "prodOrderNo": "PO1"}
    if line is not None:
        r["lineCode"] = line
    return r


# 5 scans inside 19:04-20:04 VN (= 12:04-13:04 UTC): L1 x2, L2 x3.
DATA = [row("2026-10-19T12:10:00Z", line="L1"), row("2026-10-19T12:20:00Z", line="L1"),
        row("2026-10-19T12:30:00Z", line="L2"), row("2026-10-19T12:40:00Z", line="L2"),
        row("2026-10-19T12:50:00Z", line="L2")]


class Env:
    """Fake MES / catalogue / clock for D.chay(), as in test_e846."""

    def __init__(self, data):
        self.data = data

    async def fetch(self, factory, path, params, token=None):
        return _Rows(self.data)

    async def cong_doan(self, fac, ma):
        return {"process_id": 77, "so_may": 1}

    async def nap(self, fac):
        return [dict(x, factory="FAC01") for x in DM]

    async def co_quyen(self, fac, args=None):
        return []

    def run(self, args):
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
            khung = {"doi_tuong": [{"nguyen_van": "airleak test 1", "loai": "may"}]}
            plan = {"filters": {"factoryCode": "TMS"}, "args": _args, "text": CAU,
                    "locale": "vi", "khung": khung}
            from app.adapters import auth_plan as _ap
            khai = _ap.nguoi_hoi({"mes_token": "tok-gia"})
            with khai:
                return asyncio.run(D.chay(plan))
        finally:
            (svc._fetch_all, D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen,
             gio_vn.bay_gio, time_expressions.find) = sv


def flow(chia):
    """Flat ticket -> legacy obj -> checked frame -> validated plan."""
    ticket = {"loai_cau": "du_lieu", "cong_cu": "dem_serial", "chi_so": [], "nha_may": "TMS",
              "thoi_gian": TG, "doi_tuong": [{"nguyen_van": "airleak test 1", "loai": "may"}]}
    if chia is not None:
        ticket["chia_theo"] = chia
    obj = ta.to_legacy_obj(ticket, question=CAU)
    khung = kk(obj, CAU, {}) or {}
    plan = {"kind": "data", "tool": "dem_serial", "args": dict(obj.get("args") or {}), "khung": khung}
    validated = ts._validate(plan, {}, khung, CAU)
    return obj, khung, validated


def _eff_group_by(rows):
    """The grouping the service really performed, read off its rows: the
    service splits by line only, so rows carrying a line key mean a
    line split happened, otherwise no split happened."""
    return ["line"] if any(isinstance(r, dict) and "line" in r for r in rows) else []


def _s4s(mismatches):
    return [m for m in mismatches if m.get("loai") == "s4"]


# (1) The config declares what the service really splits by.
# E935 (4): tools.yaml dem_serial group_by [line] -> [line, shift].
check("config dem_serial group_by is [line, shift]",
      ts.tool_by_name("dem_serial").get("group_by") == ["line", "shift"],
      ts.tool_by_name("dem_serial").get("group_by"))

# (2) chia_theo ['line'] survives the whole ticket path.
_obj, _khung, _v = flow(["line"])
check("line: validated args.group_by == ['line']",
      _v is not None and _v.get("args", {}).get("group_by") == ["line"],
      None if _v is None else _v.get("args"))
check("line: frame chieu == ['line']", _khung.get("chieu") == ["line"], _khung.get("chieu"))

# (3) chia_theo ['shift']: _validate keeps it (E158-D-V2 keeps every known
# dimension); the service tries the split and falls back without a calendar,
# see case (8).
_obj, _khung_s, _v = flow(["shift"])
check("shift: _validate keeps ['shift'] (E158-D-V2 known dim)",
      _v is not None and _v.get("args", {}).get("group_by") == ["shift"],
      None if _v is None else _v.get("args"))
check("shift: frame chieu == ['shift']", _khung_s.get("chieu") == ["shift"], _khung_s.get("chieu"))

# (4) chia_theo ['line', 'shift']: _validate keeps both known dims.
_obj, _khung_m, _v = flow(["line", "shift"])
check("mixed: _validate keeps ['line', 'shift']",
      _v is not None and _v.get("args", {}).get("group_by") == ["line", "shift"],
      None if _v is None else _v.get("args"))
check("mixed: frame chieu == ['line', 'shift']",
      _khung_m.get("chieu") == ["line", "shift"], _khung_m.get("chieu"))

# (5) No chia_theo -> no group_by anywhere.
_obj, _khung_n, _v = flow(None)
check("none: no group_by in validated args",
      _v is not None and "group_by" not in _v.get("args", {}),
      None if _v is None else _v.get("args"))
check("none: no frame chieu", _khung_n.get("chieu") is None, _khung_n.get("chieu"))

# (6) The prompt fingerprint line for dem_serial now lists line.
_prompt_lines = [ln for ln in pb.build_system_prompt().splitlines()
                 if ln.startswith("- dem_serial:")]
check("prompt dem_serial line lists group_by: line",
      len(_prompt_lines) == 1 and "group_by: line" in _prompt_lines[0], _prompt_lines)

# (7) Service with validated ['line'] args splits the rows by line.
_obj, _khung, _v = flow(["line"])
_r = Env(DATA).run(_v.get("args") or {})
check("service line: rows split L1=2 L2=3 with line field",
      [(x.get("line"), x["so_serial"]) for x in _r["rows"]] == [("L1", 2), ("L2", 3)], _r["rows"])

# (8) E935: service with validated ['shift'] args no longer drops the split:
# it tries to split by shift from the calendar read in the turn. This
# fixture has no calendar (explicit hours, no lich stub; V2 reads the
# calendar once on this path and the read returns no usable calendar), so
# it falls back to one total row plus the no-calendar statement
# (ds_shift_split_no_calendar, V2 (2)), with no line/shift key on the row.
# The real split is pinned in test_e935 (a): 2 shifts -> 2 rows with the
# right counts.
_obj, _khung_s, _v = flow(["shift"])
_r = Env(DATA).run(_v.get("args") or {})
check("service shift: 1 total row of 5, no split key, no-calendar note",
      len(_r["rows"]) == 1 and _r["rows"][0]["so_serial"] == 5
      and "line" not in _r["rows"][0] and "shift" not in _r["rows"][0]
      and "Chưa chia theo ca được vì không có lịch ca cho ngày này." in _r["chat_text"]
      and "Ca này chưa có lịch ca" not in _r["chat_text"], _r["rows"])

# (9) Service with mixed validated args still splits by line only.
_obj, _khung_m, _v = flow(["line", "shift"])
_r = Env(DATA).run(_v.get("args") or {})
check("service mixed: rows split by line only",
      [(x.get("line"), x["so_serial"]) for x in _r["rows"]] == [("L1", 2), ("L2", 3)], _r["rows"])

# (10) Reconcile shift-only: the service performed no split, the frame
# asked for shift -> exactly one s4 for 'shift'.
_obj, _khung_s, _v = flow(["shift"])
_r = Env(DATA).run(_v.get("args") or {})
_mm = rc.find_mismatches(_khung_s, {"args": {"group_by": _eff_group_by(_r["rows"])}}, _r["rows"])
check("reconcile shift: exactly one s4 for shift",
      _s4s(_mm) == [{"loai": "s4", "truong": "chieu", "yeu_cau": "shift"}], _mm)

# (11) Reconcile mixed: line is split, shift is not -> one s4 for shift only.
_obj, _khung_m, _v = flow(["line", "shift"])
_r = Env(DATA).run(_v.get("args") or {})
_mm = rc.find_mismatches(_khung_m, {"args": {"group_by": _eff_group_by(_r["rows"])}}, _r["rows"])
check("reconcile mixed: exactly one s4, for shift not line",
      _s4s(_mm) == [{"loai": "s4", "truong": "chieu", "yeu_cau": "shift"}], _mm)

# (12) Reconcile line-only: the asked split is the performed split -> silent.
_obj, _khung, _v = flow(["line"])
_r = Env(DATA).run(_v.get("args") or {})
_mm = rc.find_mismatches(_khung, {"args": {"group_by": _eff_group_by(_r["rows"])}}, _r["rows"])
check("reconcile line: no mismatch", _mm == [], _mm)

if fails:
    print("SAI %d/%d" % (fails, total))
else:
    print("DAT %d/%d" % (total, total))
print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)

