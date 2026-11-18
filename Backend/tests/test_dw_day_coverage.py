# -*- coding: utf-8 -*-
"""Day coverage inside a closed month (GS E536/E537): the month check only proves every
month in the range is closed; a warehouse whose rows stop on 20/10 must not answer
'October output' — the whole range goes to the MES API, never warehouse + API mixed.
The day marker (dw_reader.warehouse_day_marker) is read from data, GS E537 priority:
build snapshot date first, then the build cutoff comment (same pattern as
fact_scan_all_process), MAX(day) of the fact table only when no build marker exists
(a month ending on a Sunday with no rows then reads as missing: safe, slow).

Run: python tests/test_dw_day_coverage.py (from Backend). No Groq / MES / sun_dw.
"""
import asyncio
import io
import os
import re
import sys
from datetime import date
from decimal import Decimal

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, dw_reader, mes_api_adapter as maa  # noqa: E402
from app.adapters import station_scope, supply_service as ss  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def run(coro):
    return asyncio.run(coro)


class KhoRun:
    """dw_reader._run fake: snapshot comment / cutoff comment / MAX(day) per SQL."""

    def __init__(self):
        self.reset()

    def reset(self, snap=None, cutoff=None, max_day=None, fail=False):
        self.snap = snap
        self.cutoff = cutoff
        self.max_day = max_day
        self.fail = fail
        self.calls = []

    async def run(self, *queries):
        out = []
        for sql, args in queries:
            if sql not in dw_reader.ALL_SQL:
                raise dw_reader.DwUnavailable("cau SQL khong nam trong danh sach hang so")
            self.calls.append((sql, args))
            if self.fail:
                raise dw_reader.DwUnavailable("ConnectionRefusedError: gia")
            known = bool(args) and args[0] in ("FAC01", "DJVN1", "core_tms", "core_djvn")
            if sql == dw_reader.SQL_SNAPSHOT:
                out.append([(self.snap,)])
            elif sql == dw_reader.SQL_DAY_CUTOFF:
                out.append([{"cutoff": self.cutoff if known else None}])
            elif sql in (dw_reader.SQL_MAX_DEFECT_DAY, dw_reader.SQL_MAX_DEFECT_STATION_DAY,
                         dw_reader.SQL_MAX_PO_DAY):
                out.append([{"max_day": self.max_day if known else None}])
            else:
                out.append([])
        return out


KHO = KhoRun()
REAL_RUN = dw_reader._run


def marker(factory="FAC01", table="po"):
    dw_reader._day_marker_cache.clear()
    return run(dw_reader.warehouse_day_marker(factory, table))

def case_marker():
    dw_reader._run = KHO.run
    try:
        # (a1) snapshot wins: snap 01/11 -> marker 31/10 even though cutoff/MAX stop 20/10.
        KHO.reset(snap="raw_tms_20261101", cutoff="cutoff=2026-10-20T23:00:00+07:00",
                  max_day=date(2026, 10, 20))
        check("(a1) snapshot 01/11 thanh snapshot - 1 ngay = 31/10 (thang cutoff/MAX 20/10)",
              marker("FAC01", "po") == date(2026, 10, 31))
        check("(a1) chi doc SQL_SNAPSHOT khi co snapshot (khong doc cutoff/MAX)",
              [s for s, _a in KHO.calls] == [dw_reader.SQL_SNAPSHOT])
        # (a2) no snapshot, cutoff wins over MAX: cutoff 31/10 23:00 -> marker 31/10.
        KHO.reset(snap=None, cutoff="cutoff=2026-10-31T23:00:00+07:00", max_day=date(2026, 10, 20))
        check("(a2) khong snapshot, cutoff 31/10 -> marker 31/10 (thang MAX 20/10)",
              marker("FAC01", "po") == date(2026, 10, 31))
        # (a3) no build marker: MAX(day) is the marker, per table.
        KHO.reset(snap=None, cutoff=None, max_day=date(2026, 10, 20))
        check("(a3) khong moc build, MAX(plan_date) 20/10 -> marker 20/10 (po)",
              marker("FAC01", "po") == date(2026, 10, 20))
        check("(a3) MAX dung cau cua tung bang (po khong doc cau defect)",
              dw_reader.SQL_MAX_PO_DAY in [s for s, _a in KHO.calls]
              and dw_reader.SQL_MAX_DEFECT_DAY not in [s for s, _a in KHO.calls])
        KHO.reset(snap=None, cutoff=None, max_day=date(2026, 10, 20))
        check("(a3) khong moc build, MAX(date) 20/10 -> marker 20/10 (defect)",
              marker("FAC01", "defect") == date(2026, 10, 20))
        # (a4) no marker at all (empty tables, no comments) -> None, not a guessed date.
        KHO.reset(snap=None, cutoff=None, max_day=None)
        check("(a4) khong moc nao (MAX NULL) -> None", marker("FAC01", "po") is None)
        # (a5) unreadable marker -> None (safe: caller goes to the API), not cached.
        KHO.reset(snap="raw_tms_20261101", fail=True)
        check("(a5) loi doc moc (snapshot) -> None", marker("FAC01", "po") is None)
        KHO.reset(snap="raw_tms_20261101", fail=False)
        check("(a5) loi truoc do khong bi cache (doc lai duoc 31/10)",
              marker("FAC01", "po") == date(2026, 10, 31))
        # (a6) unknown factory -> None; unknown table -> caller error.
        KHO.reset(snap=None, cutoff=None, max_day=date(2026, 10, 20))
        check("(a6) ma la -> None", marker("XYZ9", "po") is None)
        try:
            marker("FAC01", "no_such_table")
            ok = False
        except ValueError:
            ok = True
        check("(a6) bang la -> ValueError", ok)
        # (a7) cache: second call with changed fake data still returns the cached marker.
        KHO.reset(snap="raw_tms_20261101")
        first = marker("FAC01", "po")
        KHO.reset(snap=None, cutoff=None, max_day=date(2026, 10, 20))
        check("(a7) cache 1 gio: goi 2 van 31/10 du fake doi sang MAX 20/10",
              run(dw_reader.warehouse_day_marker("FAC01", "po")) == first == date(2026, 10, 31))
    finally:
        dw_reader._run = REAL_RUN
        dw_reader._day_marker_cache.clear()



def prow(d, line, model, n, plan, actual, defect):
    return {"plan_date": d, "line_code": line, "model_code": model, "po_count": n,
            "plan_qty": Decimal(str(plan)), "actual_qty": Decimal(str(actual)),
            "defect_qty": Decimal(str(defect)), "tact_sum": Decimal("0"), "tact_po_count": 0}


def drow(d, line, model, sym, name, qty):
    return {"date": d, "line_code": line, "model_code": model, "symptom_code": sym,
            "symptom_name": name, "qty": Decimal(str(qty))}


PO_ROWS_OCT = [prow(date(2026, 10, 3), "L1", "M1", 3, 100, 90, 2),
               prow(date(2026, 10, 20), "L1", "M2", 2, 50, 50, 0),
               prow(date(2026, 10, 31), "L2", "M1", 1, 40, 44, 3)]
MAY_ROWS = [prow(date(2026, 5, 3), "L1", "M1", 3, 100, 90, 2),
            prow(date(2026, 5, 20), "L1", "M2", 2, 50, 50, 0),
            prow(date(2026, 5, 30), "L2", "M1", 1, 40, 44, 3)]
DEFECT_ROWS_OCT = [drow(date(2026, 10, 3), "MO01", "MDL1", "S1", "Tray xuoc", 5),
                   drow(date(2026, 10, 20), "MO01", "MDL2", "S1", "Tray xuoc", 7),
                   drow(date(2026, 10, 31), "CA01", "MDL1", "S1", "Tray xuoc", 2)]


class MarkerFake:
    """dw_reader.warehouse_day_marker fake: per-(factory, table) marker, or raise."""

    def __init__(self):
        self.marks = {}
        self.raise_for = set()
        self.calls = []

    async def __call__(self, factory, table="defect"):
        self.calls.append((factory, table))
        if (factory, table) in self.raise_for:
            raise dw_reader.DwUnavailable("ConnectionRefusedError: gia")
        return self.marks.get((factory, table))


MARK = MarkerFake()
REAL_MARKER = dw_reader.warehouse_day_marker
SVC = ss.get_supply_service()
REAL_DW_CHECKED = SVC._dw_checked
REAL_SCOPE = station_scope.resolve_for_plan


def stub_dw_checked(rows, code="FAC01"):
    async def fake(self, plan, factory, month, read=None, period=None):
        return code, {"snapshot": "01/11"}, {"rows": list(rows), "snapshot": "01/11"}
    return fake


async def fake_scope(plan, index_loader=None):
    return {}


def po_plan(factory="TMS", frm="2026-10-01", to="2026-10-31", raw_query=""):
    p = {"entity": "production", "action": "statistic", "group_by": ["line"],
         "filters": {"factoryCode": factory}, "template_id": "prod.stat.line"}
    if raw_query:
        p["raw_query"] = raw_query
    return p, {"from": frm, "to": to}


def defect_plan(factory="TMS", frm="2026-10-01", to="2026-10-31"):
    p = {"entity": "defect", "action": "statistic", "group_by": ["line"],
         "filters": {"factoryCode": factory}, "template_id": "quality.process_defect.raw"}
    return p, {"from": frm, "to": to}


def case_adapter_po():
    os.environ["DW_READ_ENABLED"] = "true"
    dw_reader.warehouse_day_marker = MARK
    station_scope.resolve_for_plan = fake_scope
    SVC._dw_checked = stub_dw_checked(PO_ROWS_OCT)
    try:
        # (b1) Oct rows end 20/10 -> API, same decision in three languages (no question regex).
        MARK.marks = {("FAC01", "po"): date(2026, 10, 20)}
        MARK.raise_for = set()
        for lang, q in (("vi", "san luong TMS thang 10"),
                        ("en", "October production output for TMS"),
                        ("ko", "10\u6d14 \ub370\uc774\ud130 20\uc77c\uae4c\uc9c0\ub9cc")):
            plan, eff = po_plan(raw_query=q)
            data_notes.begin()
            got = run(maa.ApiDataAdapter()._po_from_dw(plan, eff))
            check("(b1) [%s] thang 10 kho chi toi 20/10 -> API (None)" % lang, got is None)
        # (b2) warehouse full to 31/10 -> warehouse, numbers unchanged (plan 190, actual 184, 6 POs).
        MARK.marks = {("FAC01", "po"): date(2026, 10, 31)}
        plan, eff = po_plan()
        data_notes.begin()
        got = run(maa.ApiDataAdapter()._po_from_dw(plan, eff))
        check("(b2) kho du toi 31/10 -> kho, so khong doi (ke hoach 190, thuc te 184, 6 lenh)",
              got is not None and len(got) == 3 and sum(r["planQty"] for r in got) == 190
              and sum(r["actualQty"] for r in got) == 184 and sum(r["poCount"] for r in got) == 6)
        # (b3) sub-range 01-15/10 while the warehouse reaches 20/10 -> warehouse.
        MARK.marks = {("FAC01", "po"): date(2026, 10, 20)}
        plan, eff = po_plan(to="2026-10-15")
        data_notes.begin()
        got = run(maa.ApiDataAdapter()._po_from_dw(plan, eff))
        check("(b3) khoang 01-15/10 trong khi kho toi 20/10 -> kho", got is not None and len(got) == 3)
        # (b4) marker read error -> API (safe), never a crash.
        MARK.marks = {}
        MARK.raise_for = {("FAC01", "po")}
        plan, eff = po_plan()
        data_notes.begin()
        got = run(maa.ApiDataAdapter()._po_from_dw(plan, eff))
        check("(b4) moc doc loi -> API (None)", got is None)
        MARK.raise_for = set()
        # (b5) DJVN is a separate factory: its own marker decides, TMS marker does not leak.
        MARK.marks = {("FAC01", "po"): date(2026, 10, 31), ("DJVN1", "po"): date(2026, 10, 20)}
        SVC._dw_checked = stub_dw_checked(PO_ROWS_OCT, code="DJVN1")
        plan, eff = po_plan(factory="DJVN")
        data_notes.begin()
        got = run(maa.ApiDataAdapter()._po_from_dw(plan, eff))
        check("(b5) DJVN kho chi toi 20/10 -> API du TMS du 31/10", got is None)
        check("(b5) moc doc theo ma goc DJVN1, khong dung moc TMS",
              bool(MARK.calls) and MARK.calls[-1] == ("DJVN1", "po"))
        SVC._dw_checked = stub_dw_checked(PO_ROWS_OCT)
    finally:
        dw_reader.warehouse_day_marker = REAL_MARKER
        station_scope.resolve_for_plan = REAL_SCOPE
        SVC._dw_checked = REAL_DW_CHECKED



def case_adapter_defect():
    os.environ["DW_READ_ENABLED"] = "true"
    dw_reader.warehouse_day_marker = MARK
    station_scope.resolve_for_plan = fake_scope
    SVC._dw_checked = stub_dw_checked(DEFECT_ROWS_OCT)
    try:
        MARK.marks = {("FAC01", "defect"): date(2026, 10, 20)}
        MARK.raise_for = set()
        plan, eff = defect_plan()
        data_notes.begin()
        got = run(maa.ApiDataAdapter()._defect_from_dw(plan, eff))
        check("(c1) loi thang 10 kho chi toi 20/10 -> API (None)", got is None)
        MARK.marks = {("FAC01", "defect"): date(2026, 10, 31)}
        plan, eff = defect_plan()
        data_notes.begin()
        got = run(maa.ApiDataAdapter()._defect_from_dw(plan, eff))
        check("(c2) loi kho du toi 31/10 -> kho, so khong doi (tong loi 14)",
              got is not None and len(got) == 3 and sum(r["defectQty"] for r in got) == 14)
        MARK.marks = {}
        MARK.raise_for = {("FAC01", "defect")}
        plan, eff = defect_plan()
        data_notes.begin()
        got = run(maa.ApiDataAdapter()._defect_from_dw(plan, eff))
        check("(c3) loi moc doc loi -> API (None)", got is None)
        MARK.raise_for = set()
    finally:
        dw_reader.warehouse_day_marker = REAL_MARKER
        station_scope.resolve_for_plan = REAL_SCOPE
        SVC._dw_checked = REAL_DW_CHECKED


def case_sunday_month_end():
    # May 2026 ends Sunday 31/05 (no rows that day); the last row day is Saturday 30/05.
    assert date(2026, 5, 31).weekday() == 6 and date(2026, 5, 30).weekday() == 5
    dw_reader._run = KHO.run
    try:
        # (d1) build marker >= month end -> warehouse (no false missing on Sunday).
        KHO.reset(snap="raw_tms_20260601", cutoff=None, max_day=date(2026, 5, 30))
        check("(d1) thang 5 ket Chu nhat, co moc build 01/06 -> kho (khong bao thieu)",
              marker("FAC01", "po") == date(2026, 5, 31))
        # (d2) no build marker, only MAX(day) = Saturday -> API (safe but slow).
        KHO.reset(snap=None, cutoff=None, max_day=date(2026, 5, 30))
        got = marker("FAC01", "po")
        check("(d2) thang 5 ket Chu nhat, khong moc build, chi MAX=Thu bay 30/05 -> API "
              "(an toan nhung cham, khong dung MAX de ket luan du ngay)", got == date(2026, 5, 30))
        # Adapter side of (d2): marker 30/05 < 31/05 -> API.
        dw_reader._run = REAL_RUN
        dw_reader.warehouse_day_marker = MARK
        station_scope.resolve_for_plan = fake_scope
        SVC._dw_checked = stub_dw_checked(MAY_ROWS)
        try:
            MARK.marks = {("FAC01", "po"): date(2026, 5, 30)}
            MARK.raise_for = set()
            plan, eff = po_plan(frm="2026-05-01", to="2026-05-31")
            data_notes.begin()
            got = run(maa.ApiDataAdapter()._po_from_dw(plan, eff))
            check("(d2-adapter) MAX=Thu bay 30/05 < 31/05 -> API (None)", got is None)
        finally:
            dw_reader.warehouse_day_marker = REAL_MARKER
            station_scope.resolve_for_plan = REAL_SCOPE
            SVC._dw_checked = REAL_DW_CHECKED
    finally:
        dw_reader._run = REAL_RUN
        dw_reader._day_marker_cache.clear()


def case_sql():
    for name in ("SQL_DAY_CUTOFF", "SQL_MAX_DEFECT_DAY", "SQL_MAX_DEFECT_STATION_DAY", "SQL_MAX_PO_DAY"):
        s = getattr(dw_reader, name)
        check("(sql) %s trong ALL_SQL, chi SELECT, khong ';'" % name,
              s in dw_reader.ALL_SQL and s.lstrip().upper().startswith("SELECT") and ";" not in s)
    rels = []
    for name in ("SQL_MAX_DEFECT_DAY", "SQL_MAX_DEFECT_STATION_DAY", "SQL_MAX_PO_DAY"):
        rels += re.findall(r"\b(?:FROM)\s+([A-Za-z_][\w.]*)", getattr(dw_reader, name), re.I)
    check("(sql) MAX chi doc core.* %r" % rels, rels and all(r.startswith("core.") for r in rels))
    check("(sql) MAX defect dung dieu kien nhu defect_range (product + MANUAL)",
          "level = 'product'" in dw_reader.SQL_MAX_DEFECT_DAY
          and "input_type = 'MANUAL'" in dw_reader.SQL_MAX_DEFECT_DAY)
    check("(sql) MAX khong ghep chuoi (%s/{ khong co)",
          all("%" not in getattr(dw_reader, n) and "{" not in getattr(dw_reader, n)
              for n in ("SQL_MAX_DEFECT_DAY", "SQL_MAX_DEFECT_STATION_DAY", "SQL_MAX_PO_DAY")))


def main():
    os.environ["DW_READ_ENABLED"] = "true"
    os.environ["DW_READ_DSN"] = "postgresql://sun_reader@sun_dw:5432/sun_core"
    case_marker()
    case_adapter_po()
    case_adapter_defect()
    case_sunday_month_end()
    case_sql()
    print("%d/%d ca dung" % (total - fails, total))
    print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()

