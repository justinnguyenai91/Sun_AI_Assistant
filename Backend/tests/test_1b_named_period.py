# -*- coding: utf-8 -*-
"""1B gate F: a named month / date copied by the selector resolves to the right period (wrong period = wrong numbers).

Found 04/11: under one brain the selector frame is the only time path, and '9/2026' was read as day 9 + month 20
(prefix of the year) -> 'tháng 9/2026' became 09/09/2026; 'tháng 9 năm 2026' read the 9 before 'năm' as the year.
Zero Groq / MES / DB / Redis: the selector call is faked with tests/_fake_selector.py, everything after it is real.
Cases:
  P  _parse_truong on every month/year shape (vi/en/ko, d/m, d/m/yyyy, m/yyyy, spaces, leading zero)
  S  select(): each frame shape the LLM may send for a named month (+ thang / + nam, the fields a real LLM sends; a bare nguyen_van frame is rejected by _kiem_thoi_gian, hieu_cau.py:1643) -> full month
  N  non-month shapes keep working (named day, d/m without year, relative day)
  M  mutations: old d/m regex -> named cases go red (the setdefault year mutation was dropped as equivalent, see below)
Run: python tests/test_1b_named_period.py (from Backend, venv python). Last line "DAT — 0 loi / N ca"."""
import asyncio
import io
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, HERE)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"BACKEND": "groq", "API_KEYS": "k-1b-np", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
                   "DATABASE_ENABLED": "false", "DW_READ_ENABLED": "false", "GROQ_API_KEYS": "gsk_fake_1b_np"})

from app.ai import groq_keys  # noqa: E402
from app.planner import kieu_thoi_gian as ktg  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
import _fake_selector as fs  # noqa: E402

LOI = []
CA = [0]


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


async def _no_other_llm(payload, timeout=None, *a, **k):
    raise RuntimeError("only the selector call is expected")


groq_keys.chat_async = _no_other_llm
FRAME = {}
fs.install(lambda q: fs.data("san_luong", {"factory": "FAC01"}, period=FRAME[q]) if q in FRAME else None)

PARSE = [
    ("tháng 9/2026", {"thang": 9, "nam": 2026}),
    ("9/2026", {"thang": 9, "nam": 2026}),
    ("tháng 09/2026", {"thang": 9, "nam": 2026}),
    ("tháng 9 / 2026", {"thang": 9, "nam": 2026}),
    ("12/2025", {"thang": 12, "nam": 2025}),
    ("tháng 9 năm 2026", {"thang": 9, "nam": 2026}),
    ("september 2026", {"thang": 9, "nam": 2026}),
    ("2026년 9월", {"thang": 9, "nam": 2026}),
    ("3/4/2026", {"ngay": 3, "thang": 4, "nam": 2026}),
    ("ngày 3/4", {"ngay": 3, "thang": 4}),
    ("tháng 9", {"thang": 9}),
]
for s, want in PARSE:
    got = ktg._parse_truong(s, None)
    check("P %r" % s, all(got.get(k) == v for k, v in want.items()) and set(got) == set(want), str(got))


def resolved(q, frame):
    FRAME[q] = frame
    p = asyncio.new_event_loop().run_until_complete(ts.select(q, {"factory_code": "FAC01"}, "vi"))
    a = (p or {}).get("args") or {}
    return a.get("from"), a.get("to")


SEPT = ("2026-09-01", "2026-09-30")
SHAPES = [
    ("sản lượng TMS tháng 9/2026", fs.named("tháng 9/2026", month="tháng 9", year="2026")), 
    ("sản lượng TMS tháng 9/2026 nhé", fs.named("tháng 9/2026", month="tháng 9", year="2026")),
    ("sản lượng TMS tháng 9/2026 ạ", fs.named("tháng 9/2026", month="tháng 9/2026")),
    ("sản lượng TMS tháng 9 năm 2026", fs.named("tháng 9 năm 2026", month="tháng 9", year="năm 2026")),
    ("sản lượng TMS tháng 9 năm 2026 nhé", fs.named("tháng 9 năm 2026", month="tháng 9", year="năm 2026")), 
    # A named month cannot be carried by a ky_lich frame: no vi_tri expresses
    # September 2026, and adding thang/nam_nguyen_van to ky_lich still fails;
    # the LLM sends the named shape, as in the other S cases (E677).
    ("sản lượng TMS tháng 9/2026 theo line", fs.named("tháng 9/2026", month="tháng 9", year="2026")), 
    ("production TMS september 2026", fs.named("september 2026", month="september", year="2026")), 
    ("TMS 2026년 9월 생산량", fs.named("2026년 9월", month="9월", year="2026년")),
]
for q, f in SHAPES:
    check("S %s %s" % (q, sorted(f)), resolved(q, f) == SEPT, str(resolved(q, f)))

check("N named day", resolved("sản lượng TMS ngày 3/4/2026", fs.named("ngày 3/4/2026", day="ngày 3")) == ("2026-04-03", "2026-04-03"))
_y = resolved("sản lượng TMS hôm qua", fs.calendar("hôm qua", "ngay", "truoc"))
check("N relative day", _y[0] is not None and _y[0] == _y[1], str(_y))
check("N one selector call per question", all(isinstance(r, dict) for _q, r in fs.CALLS) and len(fs.CALLS) >= len(SHAPES))

# M: mutations of _parse_truong (function source, run in the module namespace)
import inspect  # noqa: E402

src = inspect.getsource(ktg._parse_truong)
_m = []
# The years[0] -> setdefault mutation was dropped (E677): it is equivalent on
# every single-year input and only differs when two conflicting 4-digit years
# appear ("2026 nam 2025": original 2026, mutant 2025, where the mutant keeps
# the year attached to "nam"). See CAN-S2.
for old, new in (
        (r'm = re.search(r"(?<!\d)(\d{1,2})\s*/\s*(\d{1,2})(?:\s*/\s*(\d{4}))?(?!\d)", t)',
         r'm = re.search(r"(\d{1,2})/(\d{1,2})(?:/(\d{4}))?", t)'),):
    _m.append(src.count(old) == 1)
    ns = dict(vars(ktg))
    exec(compile(src.replace(old, new, 1), "mutant", "exec"), ns)
    _m.append(ns["_parse_truong"]("tháng 9/2026", None) != {"thang": 9, "nam": 2026}
              or ns["_parse_truong"]("tháng 9 năm 2026", None) != {"thang": 9, "nam": 2026})
check("M_mutations_caught", all(_m), str(_m))

print("DAT — 0 loi / %d ca" % CA[0] if not LOI else "CO LOI — %d loi / %d ca" % (len(LOI), CA[0]))
sys.exit(1 if LOI else 0)
