# -*- coding: utf-8 -*-
"""KHOAN-KHUNG-GIO-SERIAL-V1 (hand-applied as KHOAN-E751-M2-SERIAL-E681-V1):
an explicit hour window in the question must reach the serial count.

Chain under test (no real MES, no real LLM):
  ticket frame latest_day_with_data quoting the window phrase (real prod
  adapter ticket_adapter.to_legacy_obj) -> turn slot -> doi_moc (real),
  which resolves the quoted phrase to a period whose detail is
  "time_window" (kieu_thoi_gian.py:2261-2265) -> tool_selector.
  reconcile_with_text (real) carries its gio_tu/gio_den into
  args["time_window"] for dem_serial only -> dem_serial_service.chay
  (real) with a fake MES scan fetch and a fake machine resolver.
  The clock is pinned to 2026-10-21 14:37 VN, the same instant the
  b98 T1c cases use.

Hand-apply changes vs the 90f0bc33 (V2) file, and why (no case dropped):
  - reconcile() no longer builds a plan with NO khung and lets the
    text be read: on the current tree reconcile_with_text never reads
    the raw text (E312/E554 ticket-first), so that shape yields args
    {} on this tree (probed; S2 ran 90f0bc33 on this base -> DO).
    It now builds the ticket frame above, the same shape
    test_b98_t1c_hour_window uses for trong_ngay.
  - The trong_ngay hour frame already reaches dem_serial on this tree
    (test_b98_t1c_hour_window DAT 0/2 on the base; probe: detail
    "trong_ngay:gio"); the fix does not duplicate that path, it only
    carries the time_window period doi_moc returns for the latest
    frame kind, which _time_window_for_frame never builds.

Expected values are written by hand from the sentences and the scan fixture
below, never copied from product tables:
  - The count window is [from, to): a scan exactly at the start hour counts,
    a scan exactly at the end hour does not (the service's standing boundary
    rule, also pinned by test_b66_dem_serial).
  - Scope (V2): the carry is dem_serial only. The same explicit-window
    question reconciled for san_luong keeps its root args exactly (dates
    only, no time_window key); the standing production behaviour for clock
    windows stays pinned by test_b76_tester, outside this file.
  - A question with no hours keeps the E159-B1 day-so-far frame
    (first shift start -> now); this file pins that the fallback still fires
    there and stays off for explicit windows.
  - An overnight window ("22:00 yesterday to 02:00 today") is not read by
    find() at all on this tree (probed in vi and en), so reconcile leaves the
    args untouched; where a multi-day frame does reach the service, the
    standing law asks back (khung_nhieu_ngay in giai_khung / doc_khung_gio).
    The fix changes neither behaviour.
  - Korean: find() reads the ko window and the dem_serial chain counts it
    (checked here at chain level). At the /analyze level the ko sentence is
    routed away from dem_serial by a pre-existing gate, as recorded in
    test_b98_tester T1c; that gate is outside this ticket.

Run: python tests/test_serial_explicit_window.py (from Backend).
"""
import asyncio
import io
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import _ticket as _tk  # noqa: E402
from app.adapters import dem_serial_service as D  # noqa: E402
from app.adapters.oee_service import _Rows, get_oee_service  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import kieu_thoi_gian, thoi_gian_ghep, ticket_adapter, time_expressions, tool_selector  # noqa: E402

fails = 0


def check(name, cond, got=None):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


VN = timezone(timedelta(hours=7))
UTC = timezone.utc
TODAY = date(2026, 10, 21)
YDAY = date(2026, 10, 20)
NOW = datetime(2026, 10, 21, 14, 37, 12, tzinfo=VN)
MACHINE = {"ma": "TMS-050-0001", "ten": "EOLE 1", "process_id": 90, "so_may": 1}


def _scan(day, hhmm, serial):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    t = datetime(day.year, day.month, day.day, h, m, tzinfo=VN).astimezone(UTC)
    return {"factoryCode": "FAC01", "process": "EOLE1", "serialQty": 1, "serialNo": serial,
            "productionTime": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "actualDate": day.isoformat()}


# Hand-written scan fixture. Window expectations (distinct serials, [from, to)):
#   today 08:00-10:00 -> {S0800, S0805, S0959} = 3 (the 09:10 row repeats S0805)
#   today 07:00-09:00 -> {S0700, S0730, S0759, S0800, S0805} = 5
#   today day-so-far 06:00-14:37 -> every today serial = 9
#   yesterday 08:00-10:00 -> {Y0800, Y0959} = 2
#   2026-10-20 13:00-15:00 -> {Y1300, Y1330, Y1459} = 3
SCANS = [
    _scan(TODAY, "06:59", "S0659"), _scan(TODAY, "07:00", "S0700"),
    _scan(TODAY, "07:30", "S0730"), _scan(TODAY, "07:59", "S0759"),
    _scan(TODAY, "08:00", "S0800"), _scan(TODAY, "08:05", "S0805"),
    _scan(TODAY, "09:10", "S0805"), _scan(TODAY, "09:59", "S0959"),
    _scan(TODAY, "10:00", "S1000"), _scan(TODAY, "10:01", "S1001"),
    _scan(YDAY, "07:59", "Y0759"), _scan(YDAY, "08:00", "Y0800"),
    _scan(YDAY, "09:59", "Y0959"), _scan(YDAY, "10:00", "Y1000"),
    _scan(YDAY, "12:59", "Y1259"), _scan(YDAY, "13:00", "Y1300"),
    _scan(YDAY, "13:30", "Y1330"), _scan(YDAY, "14:59", "Y1459"),
    _scan(YDAY, "15:00", "Y1500"),
]

Q_TODAY = {
    "vi": "Đếm số serial đi qua máy EOLE 1 từ 8 giờ đến 10 giờ hôm nay",
    "en": "How many serials passed machine EOLE 1 from 8:00 to 10:00 today",
    "ko": "\uc624\ub298 8\uc2dc\ubd80\ud130 10\uc2dc\uae4c\uc9c0 EOLE 1 \uae30\uacc4\ub97c \uc9c0\ub098\uac04 \uc2dc\ub9ac\uc5bc \uc218",
}
Q_YDAY = {
    "vi": "Đếm số serial đi qua máy EOLE 1 từ 8 giờ đến 10 giờ hôm qua",
    "en": "How many serials passed machine EOLE 1 from 8:00 to 10:00 yesterday",
}
Q_DATED = {
    "vi": "Đếm số serial đi qua máy EOLE 1 ngày 20/10 từ 13 giờ đến 15 giờ",
    "en": "How many serials passed machine EOLE 1 from 13:00 to 15:00 on 20/10",
}
Q_MORNING = {
    "vi": "Đếm số serial đi qua máy EOLE 1 sáng nay từ 7 giờ đến 9 giờ",
    "en": "How many serials passed machine EOLE 1 from 7:00 to 9:00 in the morning today",
}
Q_NO_HOUR = {
    "vi": "Đếm số serial đi qua máy EOLE 1 hôm nay",
    "en": "How many serials passed machine EOLE 1 today",
}
Q_OVERNIGHT = "Đếm số serial đi qua máy EOLE 1 từ 22 giờ hôm qua đến 2 giờ sáng nay"

# The ticket frame's quoted time phrase (nguyen_van) for each question, in
# the B98 style: only the time phrase, not the whole sentence. Each phrase
# was probed through time_expressions.find on this tree: window phrases
# read as key time_window with the dates/hours the checks expect, the
# no-hour phrases read as key today, the overnight phrase reads as None.
PHRASE = {
    Q_TODAY["vi"]: "từ 8 giờ đến 10 giờ hôm nay",
    Q_TODAY["en"]: "from 8:00 to 10:00 today",
    Q_TODAY["ko"]: "\uc624\ub298 8\uc2dc\ubd80\ud130 10\uc2dc\uae4c\uc9c0",
    Q_YDAY["vi"]: "từ 8 giờ đến 10 giờ hôm qua",
    Q_YDAY["en"]: "from 8:00 to 10:00 yesterday",
    Q_DATED["vi"]: "ngày 20/10 từ 13 giờ đến 15 giờ",
    Q_DATED["en"]: "from 13:00 to 15:00 on 20/10",
    Q_MORNING["vi"]: "sáng nay từ 7 giờ đến 9 giờ",
    Q_MORNING["en"]: "from 7:00 to 9:00 in the morning today",
    Q_NO_HOUR["vi"]: "hôm nay",
    Q_NO_HOUR["en"]: "today",
    Q_OVERNIGHT: "từ 22 giờ hôm qua đến 2 giờ sáng nay",
}


def reconcile(text, tool="dem_serial"):
    """The resolved-period path (KHOAN-E751 hand-apply): the ticket frame
    is latest_day_with_data quoting the window phrase; the prod adapter
    turns it into the legacy frame and the turn slot carries it into
    reconcile_with_text, the same shape test_b98_t1c_hour_window uses
    for trong_ngay. reconcile itself never reads the raw text (E312).
    Plan args stay {} as in V1 so the scope checks compare exactly
    what reconcile writes; only the frame comes from the ticket."""
    tf = _tk.time_frame(kieu="latest_day_with_data", nguyen_van=PHRASE[text])
    legacy = ticket_adapter.to_legacy_obj(_tk.ticket(tool, tf=tf, factory="TMS"))
    plan = {"kind": "data", "tool": tool, "entity": "serial_count",
            "args": {}, "khung": legacy.get("khung")}
    tool_selector._khung_luot.set(legacy.get("khung"))
    return tool_selector.reconcile_with_text(plan, text, {})


def check_window(name, args, day, start, end):
    w = args.get("time_window")
    check(name + " window carried", isinstance(w, dict), args)
    if not isinstance(w, dict):
        return
    want_start = "%sT%s+07:00" % (day.isoformat(), start)
    want_end = "%sT%s+07:00" % (day.isoformat(), end)
    check(name + " window start", w.get("start") == want_start, w)
    check(name + " window end", w.get("end") == want_end, w)
    check(name + " window day", w.get("day") == day.isoformat(), w)
    check(name + " window detail", w.get("detail") == "time_window", w)
    check(name + " window phrase is the read span", isinstance(w.get("phrase"), str) and bool(w["phrase"]), w)
    check(name + " dates from the same read", (args.get("from"), args.get("to")) == (day.isoformat(), day.isoformat()), args)
    check(name + " shared layer reads the window",
          thoi_gian_ghep.khung_tu_args(args) == {"bat_dau": want_start, "ket_thuc": want_end},
          thoi_gian_ghep.khung_tu_args(args))
    check(name + " day-so-far fallback stays off",
          kieu_thoi_gian.day_so_far_from_args(args, TODAY) is None,
          kieu_thoi_gian.day_so_far_from_args(args, TODAY))


# ------------------------------------------------------------------ fake MES run
async def _giai_may_fake(text, routing, cum=None):
    return dict(MACHINE)


async def _lich_fake(routing, ngay, token, bao_loi=False):
    start = datetime(ngay.year, ngay.month, ngay.day, 6, 0, tzinfo=VN)
    return {"dau_ca_ngay_lich": [{"bat_dau": start, "ten_ca": "Ca 1"}]}


def run_count(text, args, locale):
    svc = get_oee_service()
    saved = (svc._fetch_all, svc.lich_hom_nay, D.giai_may, gio_vn.bay_gio)

    async def fetch_fake(factory, path, params, token=None):
        out = _Rows([r for r in SCANS if params.get("from", "") <= r["actualDate"] <= params.get("to", "9")])
        out.truncated = 0
        return out

    svc._fetch_all, svc.lich_hom_nay, D.giai_may = fetch_fake, _lich_fake, _giai_may_fake
    gio_vn.bay_gio = lambda now=None: NOW if now is None else saved[3](now)
    try:
        from app.adapters import auth_plan as _ap
        plan = {"filters": {"factoryCode": "TMS"}, "args": args, "text": text, "locale": locale}
        with _ap.nguoi_hoi({"mes_token": "test-token"}):
            return asyncio.run(D.chay(plan))
    finally:
        svc._fetch_all, svc.lich_hom_nay, D.giai_may, gio_vn.bay_gio = saved


def check_count(name, text, locale, day, start, end, count):
    out = reconcile(text)
    r = run_count(text, out["args"], locale)
    rows = r.get("rows") or []
    check(name + " one result row", len(rows) == 1, r.get("chat_text"))
    if rows:
        row = rows[0]
        check(name + " counted frame", (row.get("ngay"), row.get("gio_tu"), row.get("gio_den")) == (day.isoformat(), start, end), row)
        check(name + " count", row.get("so_serial") == count, row)
    txt = str(r.get("chat_text") or "")
    check(name + " printed frame shows the hours", start in txt and end in txt, txt[:200])


def main():
    saved_clock = gio_vn.bay_gio
    gio_vn.bay_gio = lambda now=None: NOW if now is None else saved_clock(now)
    try:
        # ---- Part A: reconcile carries the explicit window (frame null)
        for loc, q in Q_TODAY.items():
            check_window("today " + loc, reconcile(q)["args"], TODAY, "08:00", "10:00")
        for loc, q in Q_YDAY.items():
            check_window("yesterday " + loc, reconcile(q)["args"], YDAY, "08:00", "10:00")
        for loc, q in Q_DATED.items():
            check_window("dated " + loc, reconcile(q)["args"], YDAY, "13:00", "15:00")
        for loc, q in Q_MORNING.items():
            check_window("morning " + loc, reconcile(q)["args"], TODAY, "07:00", "09:00")

        # ---- Scope (V2): the carry is dem_serial only. For the same
        # explicit-window question, san_luong args stay exactly as on the
        # pre-V1 root: the resolved dates plus reconcile's standing default
        # dimension for production (group_by line) and NO time_window key.
        for loc in ("vi", "en"):
            args_prod = reconcile(Q_TODAY[loc], tool="san_luong")["args"]
            check("scope san_luong " + loc + " no window key", "time_window" not in args_prod, args_prod)
            check("scope san_luong " + loc + " args equal root",
                  args_prod == {"from": "2026-10-21", "to": "2026-10-21", "group_by": ["line"]}, args_prod)
        args_stock = reconcile(Q_TODAY["en"], tool="ton_kho")["args"]
        check("scope ton_kho args byte-identical", args_stock == {"from": "2026-10-21", "to": "2026-10-21"}, args_stock)

        # ---- Key guard: a non-time_window period never carries hours, even
        # when the reader result is hand-made to carry gio_tu / gio_den.
        saved_find = time_expressions.find
        time_expressions.find = lambda t, today=None: {
            "from": "2026-10-21", "to": "2026-10-21", "key": "today", "lang": "vi",
            "text": "hôm nay", "gio_tu": "08:00", "gio_den": "10:00"}
        try:
            args_key = reconcile(Q_TODAY["vi"])["args"]
        finally:
            time_expressions.find = saved_find
        check("key guard: no window for a non-time_window key", "time_window" not in args_key, args_key)
        check("key guard: dates still resolve", (args_key.get("from"), args_key.get("to")) == ("2026-10-21", "2026-10-21"), args_key)

        # ---- No hours in the question: E159-B1 day-so-far is untouched
        for loc, q in Q_NO_HOUR.items():
            args = reconcile(q)["args"]
            check("no-hour " + loc + " no window key", "time_window" not in args, args)
            check("no-hour " + loc + " dates", args == {"from": "2026-10-21", "to": "2026-10-21"}, args)
            check("no-hour " + loc + " day-so-far frame kept",
                  kieu_thoi_gian.day_so_far_from_args(args, TODAY) == {"bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
                  kieu_thoi_gian.day_so_far_from_args(args, TODAY))
            check("no-hour " + loc + " shared layer has no window", thoi_gian_ghep.khung_tu_args(args) is None)

        # ---- Overnight: the reader does not read it; args stay untouched
        args_over = reconcile(Q_OVERNIGHT)["args"]
        check("overnight no window carried", "time_window" not in args_over, args_over)
        check("overnight no dates invented", "from" not in args_over and "to" not in args_over, args_over)

        # ---- Part B: the count itself, through the real service
        for loc, q in Q_TODAY.items():
            check_count("count today " + loc, q, loc, TODAY, "08:00", "10:00", 3)
        for loc, q in Q_YDAY.items():
            check_count("count yesterday " + loc, q, loc, YDAY, "08:00", "10:00", 2)
        for loc, q in Q_DATED.items():
            check_count("count dated " + loc, q, loc, YDAY, "13:00", "15:00", 3)
        for loc, q in Q_MORNING.items():
            check_count("count morning " + loc, q, loc, TODAY, "07:00", "09:00", 5)
        # No-hour question still counts the whole day so far (06:00 -> 14:37).
        out = reconcile(Q_NO_HOUR["vi"])
        r = run_count(Q_NO_HOUR["vi"], out["args"], "vi")
        rows = r.get("rows") or []
        check("count no-hour one row", len(rows) == 1, r.get("chat_text"))
        if rows:
            check("count no-hour day-so-far frame", (rows[0].get("gio_tu"), rows[0].get("gio_den")) == ("06:00", "14:37"), rows[0])
            check("count no-hour day-so-far count", rows[0].get("so_serial") == 9, rows[0])
    finally:
        gio_vn.bay_gio = saved_clock
        tool_selector._khung_luot.set(None)
    print("test_serial_explicit_window:", "DAT" if fails == 0 else "HONG %d" % fails)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
