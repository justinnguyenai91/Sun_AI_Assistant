# -*- coding: utf-8 -*-
"""E935 — dem_serial group_by [shift] (GS E935 (2), choice (A)).

The service now splits by shift when the ticket asks for it: group_by
['shift'] -> one row per shift (calendar shift name + its hours + serial
count), group_by ['line', 'shift'] -> per line then per shift inside it.
The windows come ONLY from the calendar entries giai_khung already read
in this turn (khung_sang["calendar_entries"], via _shift_rows_by_line);
no hour is computed, no constant shift hour is used, and the split reuses
dem() on the same items already fetched, so it makes no extra MES call.
No usable calendar -> one total row plus the no-calendar note. Scans
inside the counting window but outside every shift window form one
'outside shift' group, never dropped, so the group counts always add up
to the total. The total sentence (soan_tra_loi) always stays above the
split rows. tools.yaml dem_serial group_by is now [line, shift].

Cases (real chay() with stubbed MES, 0 MES / 0 LLM; expectations are
hand-written from the ticket, serial labels distinct per shift so the
group counts add up to the total):
(a) ['shift'], 2 shifts in the day -> 2 rows with the right counts,
    hours on the rows, total sentence above, sum == total;
(b) a scan outside every shift -> an 'outside shift' row (plain label
    ds_outside_shift_label, never the pt_71 forecast sentence), sum matches;
(c) no calendar (dau_ca with lich None, and explicit hours) -> 1 total
    row + the no-calendar statement ds_shift_split_no_calendar, no shift row;
(d) ['line', 'shift'] -> per line per shift, sum matches;
(e) ['line'] adds exactly the per-line rows to the no-split answer and
    no group_by leaves the answer unchanged;
(f) night shift over midnight (E722 window) -> scans after 00:00 fall in
    the night shift (helper level, two-day calendar entries);
(g) en/ko shift rows go through khung_tra_loi, no raw '%(' placeholder;
(h) MES call counts (scan fetch + calendar read) are identical with and
    without the shift split on the dau_ca path; on the ticket-frame path
    the split costs exactly one extra calendar read (the no-split ticket
    turn reads no calendar at all).
(i) is covered in test_e926_dem_serial_line.py case (8), updated there.
(j) V2: a ky_lich 'hom qua' ticket + group_by ['shift'] through the real
    khung_tu_phieu path (no giai_khung) -> shift rows from the one calendar
    read for the counted day.
(k) V2: one serial passing in two shifts -> counted in both shift rows,
    once in the total, plus the ds_shift_rows_overlap note; with no
    overlap the note is absent.

Run: python tests/test_e935_dem_serial_shift.py (from Backend).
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
NGAY = date(2026, 10, 19)
BAY_GIO = datetime(2026, 10, 19, 21, 0, tzinfo=VN)
CAU = "may airleak test 1 hom nay chia theo ca co bao nhieu so serial len he thong"
DM = [{"equipment_code": "TMS-029-0001", "equipment_name": "CAS01-110 (Air Leak Test)",
       "equipment_class_name": "Air Leak Tester", "line_id": 1, "state": "RUNNING"}]


def _vn_dt(ngay, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(ngay.year, ngay.month, ngay.day, h, m, tzinfo=VN)


def seg(line, ten_ca, tu, den, ngay=NGAY):
    """One calendar segment (VN hours -> aware UTC datetimes, as MES sends)."""
    a = _vn_dt(ngay, tu).astimezone(timezone.utc)
    b = _vn_dt(ngay, den).astimezone(timezone.utc)
    if b <= a:
        b += timedelta(days=1)
    return {"line": line, "ten_ca": ten_ca, "bat_dau": a, "ket_thuc": b}


def lich_entry(ngay, segs):
    """One doan_tu_api-shaped calendar entry for `ngay`."""
    return {"ngay_sx": ngay, "doan": list(segs),
            "dau_ca_ngay_lich": [{"line": s["line"], "ten_ca": s["ten_ca"], "bat_dau": s["bat_dau"]}
                                 for s in segs],
            "ket_ca_ngay_lich": [{"line": s["line"], "ten_ca": s["ten_ca"], "bat_dau": s["bat_dau"],
                                  "ket_thuc": s["ket_thuc"]} for s in segs]}


def row(hhmm, line="L1", serial=None, ngay=NGAY):
    r = {"factoryCode": "FAC01", "process": "AIRLEAK1", "serialQty": 1,
         "productionTime": _vn_dt(ngay, hhmm).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
         "actualDate": ngay.isoformat(), "modelCode": "M1", "prodOrderNo": "PO1",
         "lineCode": line}
    if serial is not None:
        r["serialNo"] = serial
    return r


def row_utc(utc, line=None):
    r = {"factoryCode": "FAC01", "process": "AIRLEAK1", "serialQty": 1, "productionTime": utc,
         "actualDate": "2026-10-19", "modelCode": "M1", "prodOrderNo": "PO1"}
    if line is not None:
        r["lineCode"] = line
    return r


LICH_2CA = lich_entry(NGAY, [seg("L1", "Ca 1", "06:00", "14:00"),
                            seg("L1", "Ca 2", "14:00", "22:00")])
LICH_GAP = lich_entry(NGAY, [seg("L1", "Ca 1", "06:00", "13:00"),
                            seg("L1", "Ca 2", "14:00", "22:00")])
LICH_2LINE = lich_entry(NGAY, [seg("L1", "Ca 1", "06:00", "14:00"),
                               seg("L1", "Ca 2", "14:00", "22:00"),
                               seg("L2", "Ca 1", "06:00", "14:00"),
                               seg("L2", "Ca 2", "14:00", "22:00")])
# (j) 'hom qua' = the day before the fake now (2026-10-18): same shape as
# DATA_A / LICH_2CA, dated that day, plus the ky_lich ticket frame.
HOMQUA = NGAY - timedelta(days=1)
LICH_HOMQUA = lich_entry(HOMQUA, [seg("L1", "Ca 1", "06:00", "14:00", HOMQUA),
                                  seg("L1", "Ca 2", "14:00", "22:00", HOMQUA)])
DATA_HOMQUA = [row("07:10", "L1", "S1", ngay=HOMQUA), row("09:20", "L1", "S2", ngay=HOMQUA),
               row("15:10", "L1", "S3", ngay=HOMQUA), row("17:40", "L1", "S4", ngay=HOMQUA),
               row("20:05", "L1", "S5", ngay=HOMQUA)]
KHUNG_HOMQUA = {"kieu": "ky_lich", "don_vi": "ngay", "vi_tri": "truoc", "nguyen_van": "hom qua"}
# (k) serial S passes in both shifts (07:10 Ca 1, 15:10 Ca 2); the other two
# serials are distinct per shift.
DATA_TRUNG = [row("07:10", "L1", "S"), row("09:20", "L1", "S2"),
              row("15:10", "L1", "S"), row("17:40", "L1", "S4")]

# 5 scans inside 06:00-21:00 VN: Ca 1 x2, Ca 2 x3 (distinct labels).
DATA_A = [row("07:10", "L1", "S1"), row("09:20", "L1", "S2"), row("15:10", "L1", "S3"),
          row("17:40", "L1", "S4"), row("20:05", "L1", "S5")]
# Same, but the 13:30 scan falls in the 13:00-14:00 gap between shifts.
DATA_GAP = [row("07:10", "L1", "S1"), row("09:20", "L1", "S2"), row("13:30", "L1", "S3"),
            row("15:10", "L1", "S4"), row("20:05", "L1", "S5")]
# 6 scans on two lines: L1 Ca 1 x2 / Ca 2 x1, L2 Ca 1 x1 / Ca 2 x2.
DATA_2LINE = [row("07:10", "L1", "S1"), row("09:20", "L1", "S2"), row("15:10", "L1", "S3"),
              row("08:00", "L2", "S4"), row("16:00", "L2", "S5"), row("19:00", "L2", "S6")]
# 5 scans inside 19:04-20:04 VN (= 12:04-13:04 UTC), no serial labels: L1 x2, L2 x3.
DATA_LINE = [row_utc("2026-10-19T12:10:00Z", line="L1"), row_utc("2026-10-19T12:20:00Z", line="L1"),
             row_utc("2026-10-19T12:30:00Z", line="L2"), row_utc("2026-10-19T12:40:00Z", line="L2"),
             row_utc("2026-10-19T12:50:00Z", line="L2")]


class Env:
    """Fake MES / catalogue / clock for D.chay(), as in test_e926, plus a
    stubbed calendar read (lich_hom_nay) with call counts."""

    def __init__(self, data, lich=None):
        self.data = data
        self.lich = lich
        self.fetch_calls = 0
        self.lich_calls = 0

    async def fetch(self, factory, path, params, token=None):
        self.fetch_calls += 1
        return _Rows(self.data)

    async def lich_hom_nay(self, factory, ngay_sx, token=None, bao_loi=False):
        self.lich_calls += 1
        return self.lich

    async def cong_doan(self, fac, ma):
        return {"process_id": 77, "so_may": 1}

    async def nap(self, fac):
        return [dict(x, factory="FAC01") for x in DM]

    async def co_quyen(self, fac, args=None):
        return []

    def run(self, args, locale="vi", khung_tg=None):
        svc = get_oee_service()
        sv = (svc._fetch_all, svc.lich_hom_nay, D._cong_doan, thuc_the.nap_danh_muc_may,
              thuc_the.nha_may_co_quyen, gio_vn.bay_gio, time_expressions.find)
        svc._fetch_all, svc.lich_hom_nay, D._cong_doan = self.fetch, self.lich_hom_nay, self.cong_doan
        thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen = self.nap, self.co_quyen
        gio_vn.bay_gio = lambda now=None: BAY_GIO if now is None else sv[5](now)
        time_expressions.find = lambda t, today=None: {"from": "2026-10-19", "to": "2026-10-19",
                                                        "key": "time_window", "gio_tu": "19:04", "gio_den": "20:04"}
        try:
            khung = {"doi_tuong": [{"nguyen_van": "airleak test 1", "loai": "may"}]}
            if khung_tg is not None:
                khung["thoi_gian"] = khung_tg
            plan = {"filters": {"factoryCode": "TMS"}, "args": dict(args or {}), "text": CAU,
                    "locale": locale, "khung": khung}
            from app.adapters import auth_plan as _ap
            khai = _ap.nguoi_hoi({"mes_token": "tok-gia"})
            with khai:
                return asyncio.run(D.chay(plan))
        finally:
            (svc._fetch_all, svc.lich_hom_nay, D._cong_doan, thuc_the.nap_danh_muc_may,
             thuc_the.nha_may_co_quyen, gio_vn.bay_gio, time_expressions.find) = sv


def _total_before_shift(chat, label, n):
    """True when the total sentence ('**n** serial') sits above the first
    bullet row naming `label` (the frame sentence also names shifts, but
    it is not a bullet row)."""
    lines = chat.splitlines()
    total_at = next((i for i, ln in enumerate(lines) if ("**%d** serial" % n) in ln), None)
    shift_at = next((i for i, ln in enumerate(lines) if ln.startswith("\u2022") and label in ln), None)
    return total_at is not None and shift_at is not None and total_at < shift_at


# (a) ['shift'], 2 shifts in the day.
_r = Env(DATA_A, LICH_2CA).run({"bat_dau": "dau_ca", "ket_thuc": "bay_gio", "group_by": ["shift"]})
check("a shift: rows Ca 1=2 Ca 2=3 with shift key",
      [(x.get("shift"), x["so_serial"]) for x in _r["rows"]] == [("Ca 1", 2), ("Ca 2", 3)], _r["rows"])
check("a shift: group counts add up to the total",
      sum(x["so_serial"] for x in _r["rows"]) == 5, _r["rows"])
check("a shift: rows carry the shift hours",
      [(x["gio_tu"], x["gio_den"]) for x in _r["rows"]] == [("06:00", "14:00"), ("14:00", "22:00")],
      _r["rows"])
check("a shift: total sentence stays above the shift rows",
      _total_before_shift(_r["chat_text"], "Ca 1", 5), _r["chat_text"])

# (b) A scan outside every shift window forms its own group, never dropped.
_r = Env(DATA_GAP, LICH_GAP).run({"bat_dau": "dau_ca", "ket_thuc": "bay_gio", "group_by": ["shift"]})
check("b outside: rows Ca 1=2 Ca 2=2 outside=1",
      [(x.get("shift"), x.get("ngoai_ca", False), x["so_serial"]) for x in _r["rows"]]
      == [("Ca 1", False, 2), ("Ca 2", False, 2), ("", True, 1)], _r["rows"])
check("b outside: group counts add up to the total",
      sum(x["so_serial"] for x in _r["rows"]) == 5, _r["rows"])
check("b outside: chat names the outside-shift group with the plain label",
      "Ngoài ca" in _r["chat_text"], _r["chat_text"])
check("b outside: no pt_71 forecast sentence is used for the label",
      "đang ngoài ca" not in _r["chat_text"] and "không dự báo" not in _r["chat_text"],
      _r["chat_text"])
for _loc, _word in (("en", "Outside shift"), ("ko", "교대 외")):
    _rb = Env(DATA_GAP, LICH_GAP).run({"bat_dau": "dau_ca", "ket_thuc": "bay_gio",
                                       "group_by": ["shift"]}, locale=_loc)
    check("b outside %s: label renders in the turn locale" % _loc,
          _word in _rb["chat_text"], _rb["chat_text"])

# (c) No calendar: one total row plus the no-calendar sentence, no shift row.
_r = Env(DATA_A, None).run({"bat_dau": "dau_ca", "ket_thuc": "bay_gio", "group_by": ["shift"]})
check("c no calendar: 1 total row of 5, no shift key",
      len(_r["rows"]) == 1 and _r["rows"][0]["so_serial"] == 5 and "shift" not in _r["rows"][0],
      _r["rows"])
check("c no calendar: chat says the shift split was not possible",
      "Chưa chia theo ca được vì không có lịch ca cho ngày này." in _r["chat_text"],
      _r["chat_text"])
check("c no calendar: no ask-back sentence follows the answer",
      "Ca này chưa có lịch ca" not in _r["chat_text"], _r["chat_text"])
check("c no calendar: total sentence stays", "**5** serial" in _r["chat_text"], _r["chat_text"])
_r = Env(DATA_A, None).run({"gio_tu": "06:00", "gio_den": "21:00", "ngay": "2026-10-19",
                            "group_by": ["shift"]})
check("c explicit hours: 1 total row of 5, no shift key",
      len(_r["rows"]) == 1 and _r["rows"][0]["so_serial"] == 5 and "shift" not in _r["rows"][0],
      _r["rows"])
check("c explicit hours: chat says the shift split was not possible",
      "Chưa chia theo ca được vì không có lịch ca cho ngày này." in _r["chat_text"],
      _r["chat_text"])
check("c unit: _dem_theo_ca with no entries is None",
      D._dem_theo_ca(DATA_A, NGAY, "06:00", "21:00", None) is None)

# (d) ['line', 'shift']: per line, then per shift inside the line.
_r = Env(DATA_2LINE, LICH_2LINE).run({"bat_dau": "dau_ca", "ket_thuc": "bay_gio",
                                      "group_by": ["line", "shift"]})
check("d line+shift: rows L1 Ca1=2 L2 Ca1=1 L1 Ca2=1 L2 Ca2=2",
      [(x.get("line"), x.get("shift"), x["so_serial"]) for x in _r["rows"]]
      == [("L1", "Ca 1", 2), ("L2", "Ca 1", 1), ("L1", "Ca 2", 1), ("L2", "Ca 2", 2)], _r["rows"])
check("d line+shift: group counts add up to the total",
      sum(x["so_serial"] for x in _r["rows"]) == 6, _r["rows"])
check("d line+shift: total sentence stays above the shift rows",
      _total_before_shift(_r["chat_text"], "L1 Ca 1", 6), _r["chat_text"])

# (e) ['line'] adds exactly the per-line rows to the no-split answer;
# no group_by leaves the answer unchanged.
_r0 = Env(DATA_LINE, None).run({"gio_tu": "19:04", "gio_den": "20:04", "ngay": "2026-10-19"})
_r1 = Env(DATA_LINE, None).run({"gio_tu": "19:04", "gio_den": "20:04", "ngay": "2026-10-19",
                                "group_by": ["line"]})
check("e line: rows split L1=2 L2=3",
      [(x.get("line"), x["so_serial"]) for x in _r1["rows"]] == [("L1", 2), ("L2", 3)], _r1["rows"])
check("e line: chat is the total chat plus exactly the line rows",
      _r1["chat_text"] == _r0["chat_text"] + "\n\u2022 L1: 2 serial\n\u2022 L2: 3 serial",
      _r1["chat_text"])
check("e line: no shift key anywhere", all("shift" not in x for x in _r1["rows"]), _r1["rows"])
check("e none: 1 total row of 5",
      len(_r0["rows"]) == 1 and _r0["rows"][0]["so_serial"] == 5, _r0["rows"])
check("e none: chat has no split row",
      "\u2022 L1:" not in _r0["chat_text"] and "Ca 1" not in _r0["chat_text"], _r0["chat_text"])

# (f) Night shift over midnight (E722 window), helper level.
_dem = [seg("L1", "Ca ngày", "06:00", "22:00"), seg("L1", "Ca đêm", "22:00", "06:00")]
_lich_dem = lich_entry(NGAY, _dem)
_items = [row("20:00", "L1", "N1"), row("23:00", "L1", "N2"),
          row("01:00", "L1", "N3", ngay=NGAY + timedelta(days=1))]
_got = D._dem_theo_ca(_items, NGAY, "18:00", "02:00", [_lich_dem])
check("f night: scans after midnight fall in the night shift",
      [(x.get("shift"), x["so_serial"]) for x in _got] == [("Ca ngày", 1), ("Ca đêm", 2)], _got)
check("f night: night window keeps its real end after midnight",
      [(x["gio_tu"], x["gio_den"]) for x in D._shift_windows([_lich_dem], NGAY, "18:00", "02:00")
       if x["shift"] == "Ca đêm"] == [("22:00", "06:00")])
check("f night: group counts add up to the total",
      sum(x["so_serial"] for x in _got) == 3, _got)

# (g) en/ko shift rows go through khung_tra_loi, no raw '%(' placeholder.
for _loc, _word in (("en", "serials"), ("ko", "\uac1c \uc2dc\ub9ac\uc5bc")):
    _r = Env(DATA_A, LICH_2CA).run({"bat_dau": "dau_ca", "ket_thuc": "bay_gio",
                                    "group_by": ["shift"]}, locale=_loc)
    check("g %s: shift rows render through khung_tra_loi, no raw placeholder" % _loc,
          len(_r["rows"]) == 2 and "Ca 1" in _r["chat_text"] and _word in _r["chat_text"]
          and "%(" not in _r["chat_text"], _r["chat_text"])
check("g vi: no raw placeholder",
      "%(" not in Env(DATA_A, LICH_2CA).run({"bat_dau": "dau_ca", "ket_thuc": "bay_gio",
                                             "group_by": ["shift"]})["chat_text"])

# (h) MES call counts are identical with and without the shift split.
_env_s = Env(DATA_A, LICH_2CA)
_env_s.run({"bat_dau": "dau_ca", "ket_thuc": "bay_gio", "group_by": ["shift"]})
_env_n = Env(DATA_A, LICH_2CA)
_env_n.run({"bat_dau": "dau_ca", "ket_thuc": "bay_gio"})
check("h MES calls: splitting by shift makes no extra MES call",
      (_env_s.fetch_calls, _env_s.lich_calls) == (_env_n.fetch_calls, _env_n.lich_calls) == (1, 1),
      (_env_s.fetch_calls, _env_s.lich_calls, _env_n.fetch_calls, _env_n.lich_calls))
# (h) ticket-frame path: the no-split turn reads no calendar at all, the
# split turn reads it exactly once (V2 (1)).
_env_js = Env(DATA_HOMQUA, LICH_HOMQUA)
_env_js.run({"group_by": ["shift"]}, khung_tg=KHUNG_HOMQUA)
_env_jn = Env(DATA_HOMQUA, LICH_HOMQUA)
_env_jn.run({}, khung_tg=KHUNG_HOMQUA)
check("h ticket path: split = no-split + exactly 1 calendar read",
      (_env_js.fetch_calls, _env_js.lich_calls) == (1, 1)
      and (_env_jn.fetch_calls, _env_jn.lich_calls) == (1, 0),
      (_env_js.fetch_calls, _env_js.lich_calls, _env_jn.fetch_calls, _env_jn.lich_calls))
check("h ticket path: no group_by shift reads no calendar",
      _env_jn.lich_calls == 0, _env_jn.lich_calls)

# (j) V2: ky_lich 'hom qua' ticket + group_by ['shift'] through the real
# khung_tu_phieu path (no giai_khung, no args hours) -> shift rows.
_r = Env(DATA_HOMQUA, LICH_HOMQUA).run({"group_by": ["shift"]}, khung_tg=KHUNG_HOMQUA)
check("j ticket path: rows Ca 1=2 Ca 2=3 with shift key",
      [(x.get("shift"), x["so_serial"]) for x in _r["rows"]] == [("Ca 1", 2), ("Ca 2", 3)], _r["rows"])
check("j ticket path: group counts add up to the total",
      sum(x["so_serial"] for x in _r["rows"]) == 5, _r["rows"])
check("j ticket path: total sentence stays above the shift rows",
      _total_before_shift(_r["chat_text"], "Ca 1", 5), _r["chat_text"])
check("j ticket path: counted day is yesterday, not today",
      "18/10/2026" in _r["chat_text"], _r["chat_text"])

# (k) V2: one serial in two shifts -> both rows count it, total counts it
# once, and the overlap note appears; with no overlap there is no note.
_r = Env(DATA_TRUNG, LICH_2CA).run({"bat_dau": "dau_ca", "ket_thuc": "bay_gio",
                                    "group_by": ["shift"]})
check("k overlap: rows Ca 1=2 Ca 2=2, serial S in both",
      [(x.get("shift"), x["so_serial"]) for x in _r["rows"]] == [("Ca 1", 2), ("Ca 2", 2)], _r["rows"])
check("k overlap: total counts the shared serial once (3, not 4)",
      "**3** serial" in _r["chat_text"], _r["chat_text"])
check("k overlap: rows add up to more than the total",
      sum(x["so_serial"] for x in _r["rows"]) == 4, _r["rows"])
check("k overlap: the overlap note is present",
      "Một số serial đi qua nhiều ca nên cộng các dòng lớn hơn tổng." in _r["chat_text"],
      _r["chat_text"])
_r = Env(DATA_A, LICH_2CA).run({"bat_dau": "dau_ca", "ket_thuc": "bay_gio",
                                "group_by": ["shift"]})
check("k no overlap: the overlap note is absent",
      "cộng các dòng lớn hơn tổng" not in _r["chat_text"], _r["chat_text"])

if fails:
    print("SAI %d/%d" % (fails, total))
else:
    print("DAT %d/%d" % (total, total))
print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)
