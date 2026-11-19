# -*- coding: utf-8 -*-
"""E730 — shift rows belong to the registered workday (H59/E728/E730).

_shift_rows_by_line used the segment start's calendar day as the row date,
so a night shift registered on day D whose second segment starts after
midnight was split into a D row and a D+1 row: asking for the running shift
at 01:00 on D+1 returned the second segment (00:30) instead of the shift
start (20:00 on D), and asking for the shift by code on day D missed the
part after midnight. The fix takes the row date (and group key) from the
entry's registered day (entry["ngay_sx"]); an entry without one keeps the
old start-date behaviour. The dau_ca_ngay_lich merge branch follows the
same rule for a calendar-day start after midnight.

Real path throughout: fake /work-calendar/search items ->
lich_ca.doan_tu_api -> dem_serial._shift_rows_by_line ->
current_shift_start / shift_frame.resolve_shift_frame.

Upstream note: on the E730 root, lich_ca dropped a segment whose end
fell outside the 06:00 production-day window, so a shift ending at
08:00 on D+1, or starting at 05:00 on D, had no `doan` segment at all.
GS E736 superseded that: doan_tu_api now keeps both segments at their
real times, so the A-merge and B rows below are CLOSED at the E711 real
end instead of open-ended (expectations updated, E711 real end + E736).

Run: python tests/test_e730_dem_serial_ngay_dang_ky.py (from Backend).
E730_BACKEND=<copy> runs the checks against that copy (mutations).
0 Groq / 0 MES / 0 DB.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND_GOC = os.path.abspath(os.path.join(HERE, ".."))
BACKEND = os.environ.get("E730_BACKEND") or BACKEND_GOC
LA_BAN_SAO = bool(os.environ.get("E730_BACKEND"))
sys.path.insert(0, BACKEND)

from app.adapters import dem_serial_service as D  # noqa: E402
from app.ai import lich_ca  # noqa: E402
from app.planner import shift_frame as sf  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


VN = timezone(timedelta(hours=7))
UTC = timezone.utc
D0 = date(2026, 10, 21)
D1 = D0 + timedelta(days=1)
D2 = D0 + timedelta(days=2)


def _utc(ngay, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(ngay.year, ngay.month, ngay.day, h, m, tzinfo=VN).astimezone(UTC)


def seg(line, ca_ma, ca_ten, tu, den, ngay=D0, work_date=None):
    """One fake /work-calendar/search segment (VN hours -> UTC, as MES sends)."""
    a, b = _utc(ngay, tu), _utc(ngay, den)
    if b <= a:
        b += timedelta(days=1)
    return {"workDate": (work_date or ngay).isoformat(), "state": "RUNNING",
            "process": {"code": "P-" + line, "finalYn": "Y", "line": {"code": line}},
            "shift": {"code": ca_ma, "name": ca_ten},
            "startDateTime": a.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "endDateTime": b.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "startTime": a.strftime("%H:%M:%S"), "endTime": b.strftime("%H:%M:%S"),
            "workTime": (b - a).total_seconds() / 60}


def rows_of(entry, line="L1"):
    return D._shift_rows_by_line(D._calendar_entries(entry)).get(line) or []


def row_for(rows, shift):
    return [r for r in rows if r["shift"] == shift]


def flat(rows):
    return [r for v in rows.values() for r in v]

# ------------------------------------------------------------------ (A) split night shift
items_a = [seg("L1", "K1", "K1", "08:00", "20:00"),
           seg("L1", "K2", "K2", "20:00", "00:00"),
           seg("L1", "K2", "K2", "00:30", "06:00", ngay=D1, work_date=D0)]
ea = lich_ca.doan_tu_api(items_a, D0)
ra = D._shift_rows_by_line(D._calendar_entries(ea))
k2 = row_for(ra.get("L1") or [], "K2")
check("A one K2 row dated D", len(k2) == 1 and k2[0]["date"] == "2026-10-21", k2)
check("A K2 row spans 20:00 D to 06:00 D+1",
      len(k2) == 1 and k2[0]["fixed_start_at"] == datetime(2026, 10, 21, 20, 0)
      and k2[0]["fixed_end_at"] == datetime(2026, 10, 22, 6, 0), k2)
m = D.current_shift_start(ea, D0, datetime(2026, 10, 22, 1, 0, tzinfo=VN))
check("A running shift at 01:00 D+1 is K2 from 20:00 on D",
      (m["ten_ca"], m["gio_tu"], m["ngay"]) == ("K2", "20:00", D0)
      and m["ket_thuc_dt"] == datetime(2026, 10, 22, 6, 0, tzinfo=VN), m)
res = sf.resolve_shift_frame(flat(ra), work_date=D0, selector={"kind": "code", "value": "K2"})
check("A resolve K2 on day D is ok 20:00 D to 06:00 D+1",
      res.get("status") == "ok" and res.get("start") == datetime(2026, 10, 21, 20, 0)
      and res.get("end") == datetime(2026, 10, 22, 6, 0), res)

# (A2) shift whose only segment starts after midnight, registered on D
items_k3 = [seg("L1", "K1", "K1", "08:00", "20:00"),
            seg("L1", "K3", "K3", "00:30", "06:00", ngay=D1, work_date=D0)]
ek3 = lich_ca.doan_tu_api(items_k3, D0)
rk3 = row_for(rows_of(ek3), "K3")
check("A2 K3 row dated D, not D+1",
      len(rk3) == 1 and rk3[0]["date"] == "2026-10-21"
      and rk3[0]["fixed_start_at"] == datetime(2026, 10, 22, 0, 30), rk3)
res = sf.resolve_shift_frame(flat(D._shift_rows_by_line(D._calendar_entries(ek3))),
                             work_date=D0, selector={"kind": "code", "value": "K3"})
check("A2 resolve K3 on day D is ok 00:30 to 06:00 D+1",
      res.get("status") == "ok" and res.get("start") == datetime(2026, 10, 22, 0, 30)
      and res.get("end") == datetime(2026, 10, 22, 6, 0), res)
m = D.current_shift_start(ek3, D0, datetime(2026, 10, 22, 1, 0, tzinfo=VN))
check("A2 running shift at 01:00 D+1 is K3 from 00:30", (m["ten_ca"], m["gio_tu"]) == ("K3", "00:30"), m)

# (A-merge) start after midnight: the merge branch uses the registered
# day too. On the E730 root the 00:30-08:00 segment was dropped upstream,
# so the row came from the merge branch and was open-ended; with E736 the
# segment is kept, so the row is closed at the real end — dated D either way.
items_am = [seg("L1", "K1", "K1", "08:00", "20:00"),
            seg("L1", "K3", "K3", "00:30", "08:00", ngay=D1, work_date=D0)]
eam = lich_ca.doan_tu_api(items_am, D0)
check("A-merge E736: the segment ending 08:00 D+1 is kept in doan",
      [x["ten_ca"] for x in eam["doan"]] == ["K1", "K3"], eam["doan"])
ram = row_for(rows_of(eam), "K3")
check("A-merge closed K3 row dated D (E711 real end + E736)",
      len(ram) == 1 and ram[0]["date"] == "2026-10-21"
      and ram[0]["fixed_start_at"] == datetime(2026, 10, 22, 0, 30)
      and ram[0].get("fixed_end_at") == datetime(2026, 10, 22, 8, 0)
      and not ram[0].get("open_end"), ram)

# ------------------------------------------------------------------ (B) 05:00 shift
items_b = [seg("L1", "K1", "K1", "05:00", "13:00")]
eb = lich_ca.doan_tu_api(items_b, D0)
check("B E736: the 05:00 segment is kept in doan, dau_ca keeps it too",
      [(x["tu"], x["den"]) for x in eb["doan"]] == [(-60.0, 420.0)]
      and [(x["ten_ca"], x["bat_dau"].astimezone(VN).strftime("%H:%M"))
           for x in eb.get("dau_ca_ngay_lich") or []] == [("K1", "05:00")], eb)
rb = row_for(rows_of(eb), "K1")
check("B closed K1 row dated D from 05:00 (E711 real end + E736)",
      len(rb) == 1 and rb[0]["date"] == "2026-10-21"
      and rb[0]["fixed_start_at"] == datetime(2026, 10, 21, 5, 0)
      and rb[0].get("fixed_end_at") == datetime(2026, 10, 21, 13, 0), rb)
m = D.current_shift_start(eb, D0, datetime(2026, 10, 21, 10, 0, tzinfo=VN))
check("B shift at 10:00 starts 05:00 K1", (m["ten_ca"], m["gio_tu"]) == ("K1", "05:00"), m)
items_b3 = [seg("L1", "K1", "K1", "05:00", "13:00"),
            seg("L1", "K2", "K2", "13:00", "21:00"),
            seg("L1", "K3", "K3", "21:00", "05:00")]
eb3 = lich_ca.doan_tu_api(items_b3, D0)
rb3 = row_for(rows_of(eb3), "K1")
check("B3 with later shifts, K1 row closes 05:00-13:00 on D",
      len(rb3) == 1 and rb3[0]["date"] == "2026-10-21"
      and rb3[0]["fixed_start_at"] == datetime(2026, 10, 21, 5, 0)
      and rb3[0]["fixed_end_at"] == datetime(2026, 10, 21, 13, 0), rb3)


# ------------------------------------------------------------------ (C) control 06:00/18:00
items_c = [seg("L1", "K1", "K1", "06:00", "18:00"), seg("L1", "K2", "K2", "18:00", "06:00")]
ec = lich_ca.doan_tu_api(items_c, D0)
rc = D._shift_rows_by_line(D._calendar_entries(ec))
k2c = row_for(rc.get("L1") or [], "K2")
check("C control K2 row dated D 18:00-06:00",
      len(k2c) == 1 and k2c[0]["date"] == "2026-10-21"
      and k2c[0]["fixed_start_at"] == datetime(2026, 10, 21, 18, 0)
      and k2c[0]["fixed_end_at"] == datetime(2026, 10, 22, 6, 0), k2c)
m = D.current_shift_start(ec, D0, datetime(2026, 10, 22, 1, 0, tzinfo=VN))
check("C control running shift at 01:00 D+1 is K2 from 18:00 on D",
      (m["ten_ca"], m["gio_tu"], m["ngay"]) == ("K2", "18:00", D0), m)
res = sf.resolve_shift_frame(flat(rc), work_date=D0, selector={"kind": "code", "value": "K2"})
check("C control resolve K2 on day D is ok 18:00-06:00",
      res.get("status") == "ok" and res.get("start") == datetime(2026, 10, 21, 18, 0)
      and res.get("end") == datetime(2026, 10, 22, 6, 0), res)

# ------------------------------------------------------------------ (D) entry without a date
entry_d = {"doan": [{"line": "L1", "ten_ca": "K2",
                     "bat_dau": datetime(2026, 10, 22, 0, 30, tzinfo=UTC),
                     "ket_thuc": datetime(2026, 10, 22, 6, 0, tzinfo=UTC)}]}
rd = row_for(D._shift_rows_by_line([entry_d]).get("L1") or [], "K2")
check("D entry without a date keeps the old start-date behaviour",
      len(rd) == 1 and rd[0]["date"] == "2026-10-22", rd)
entry_dau = {"dau_ca_ngay_lich": [{"line": "L1", "ten_ca": "K3",
                                  "bat_dau": datetime(2026, 10, 22, 0, 30, tzinfo=UTC)}]}
rdau = row_for(D._shift_rows_by_line([entry_dau]).get("L1") or [], "K3")
check("D dau_ca entry without a date keeps the old start-date behaviour",
      len(rdau) == 1 and rdau[0]["date"] == "2026-10-22", rdau)
# E736: a shift that exists ONLY in dau_ca_ngay_lich (no `doan`, no
# ket_ca_ngay_lich) still belongs to its registered day. The K3 rows
# above now come from the kept `doan` branch, so they no longer catch
# the F mutation bo_luat_dau_ca; this dau_ca-only entry catches it on
# the dau_ca branch again (dropping the registered day dates it D+1).
entry_dau_reg = {"ngay_sx": D0,
                 "dau_ca_ngay_lich": [{"line": "L1", "ten_ca": "K3",
                                       "bat_dau": datetime(2026, 10, 21, 17, 30, tzinfo=UTC)}]}  # 00:30 VN on D+1
rdau_reg = row_for(D._shift_rows_by_line([entry_dau_reg]).get("L1") or [], "K3")
check("D dau_ca-only entry dated by registered day D (E736)",
      len(rdau_reg) == 1 and rdau_reg[0]["date"] == "2026-10-21"
      and rdau_reg[0]["fixed_start_at"] == datetime(2026, 10, 22, 0, 30), rdau_reg)
entry_str = dict(entry_d, ngay_sx="2026-10-21")
rstr = row_for(D._shift_rows_by_line([entry_str]).get("L1") or [], "K2")
check("D registered day given as text is honoured",
      len(rstr) == 1 and rstr[0]["date"] == "2026-10-21", rstr)

# ------------------------------------------------------------------ (E) two consecutive days
ed1 = lich_ca.doan_tu_api([seg("L1", "K1", "K1", "08:00", "20:00", ngay=D1),
                           seg("L1", "K2", "K2", "20:00", "06:00", ngay=D1)], D1)
re_ = D._shift_rows_by_line(D._calendar_entries({D0: ea, D1: ed1}))
k2e = row_for(re_.get("L1") or [], "K2")
check("E each day keeps its own K2 row",
      len(k2e) == 2
      and sorted((r["date"], r["fixed_start_at"]) for r in k2e)
      == [("2026-10-21", datetime(2026, 10, 21, 20, 0)),
          ("2026-10-22", datetime(2026, 10, 22, 20, 0))], k2e)
m = D.current_shift_start({D0: ea, D1: ed1}, D1, datetime(2026, 10, 23, 1, 0, tzinfo=VN))
check("E running shift at 01:00 D+2 is K2 from 20:00 on D+1",
      (m["ten_ca"], m["gio_tu"], m["ngay"]) == ("K2", "20:00", D1), m)
m = D.current_shift_start({D0: ea, D1: ed1}, D0, datetime(2026, 10, 22, 1, 0, tzinfo=VN))
check("E running shift at 01:00 D+1 is still K2 from 20:00 on D",
      (m["ten_ca"], m["gio_tu"], m["ngay"]) == ("K2", "20:00", D0), m)


# ------------------------------------------------------------------ mutations (mkdtemp copies)
F = "app/adapters/dem_serial_service.py"
DOT_BIEN = [
    ("tra_bdv_date", [("            d = reg if reg is not None else bdv.date()",
                        "            d = bdv.date()")]),
    ("bo_nhanh_thieu_ngay", [("            d = reg if reg is not None else bdv.date()",
                              "            d = reg")]),
    ("bo_luat_dau_ca", [("                 reg if reg is not None else bdv.date()))",
                       "                 bdv.date()))")]),
]


def phan_f():
    tmp = tempfile.mkdtemp(prefix="e730_dotbien_")
    try:
        for ten, sua in DOT_BIEN:
            d = os.path.join(tmp, ten)
            shutil.copytree(BACKEND_GOC, d, ignore=shutil.ignore_patterns(
                "tests", "__pycache__", "*.pyc", "docs", ".env*", "groq_keys.txt"))
            p = os.path.join(d, F)
            with open(p, encoding="utf-8") as fh:
                src = fh.read()
            ok = True
            for cu, moi in sua:
                if src.count(cu) != 1:
                    check("F %s: edit site occurs exactly once" % ten, False, src.count(cu))
                    ok = False
                    break
                src = src.replace(cu, moi)
            if not ok:
                continue
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(src)
            env = dict(os.environ, E730_BACKEND=d)
            kq = subprocess.run([sys.executable, os.path.abspath(__file__)], capture_output=True,
                                 text=True, timeout=300, env=env, cwd=d)
            dong = (kq.stdout.strip().splitlines() or [""])[-1]
            hong = kq.returncode != 0 and not dong.startswith("DAT")
            check("F mutation %s must fail" % ten, hong, dong)
            print("%s F mutation %s -> %s" % ("ok  " if hong else "SAI ", ten, dong))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if not LA_BAN_SAO:
    phan_f()

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)

