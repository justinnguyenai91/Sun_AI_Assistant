# -*- coding: utf-8 -*-
"""1B gate F: a named month / date copied by the selector resolves to the right period (wrong period = wrong numbers).

Found 04/11: under one brain the selector frame is the only time path, and '9/2026' was read as day 9 + month 20
(prefix of the year) -> 'tháng 9/2026' became 09/09/2026; 'tháng 9 năm 2026' read the 9 before 'năm' as the year.
Zero Groq / MES / DB / Redis: the selector call is faked with tests/_fake_selector.py, everything after it is real.
Cases:
  P  _parse_truong on every month/year shape (vi/en/ko, d/m, d/m/yyyy, m/yyyy, spaces, leading zero)
  S  select(): the real ticket frame for a named month, built by _khung_that (ticket_adapter -> kiem_khung,
     GS E312) from a ticket carrying its month/year *_nguyen_van fields -> full month. (GS E628: shapes that
     carried nguyen_van alone were the old raw-text expectation; kiem_khung drops such a frame by design.)
  N  non-month shapes keep working (named day, d/m without year, relative day)
  M  mutations: old d/m regex / year from the number before 'nam' -> named cases go red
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
from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import kieu_thoi_gian as ktg  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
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


def _khung_that(tg, text):
    """Real frame (GS E312, same pattern as test_ton_khong_ky._khung_that):
    ticket_adapter.to_legacy_obj on an LLM-shaped ticket, then
    hieu_cau.kiem_khung on that legacy obj; returns the kept thoi_gian.
    A ngay_ten ticket must carry its month/year *_nguyen_van fields: a frame
    with nguyen_van alone is dropped by kiem_khung, never read from raw text."""
    obj = ta.to_legacy_obj({"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["x"], "thoi_gian": tg})
    khung = hc.kiem_khung(obj, text, {}) or {}
    return khung.get("thoi_gian") or {}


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
# Each entry is the thoi_gian of the ticket the selector LLM sends for that
# question (its own words, split into the *_nguyen_van fields); _khung_that
# turns it into the real frame before select() runs. A named month/year is a
# ngay_ten ticket: the old "theo line" ky_lich shape carried no vi_tri and
# its year lived only in nguyen_van, which the E312 frame contract rejects.
_TG_9_2026 = {"kieu": "ngay_ten", "nguyen_van": "tháng 9/2026", "thang_nguyen_van": "tháng 9", "nam_nguyen_van": "2026"}
_TG_9_NAM_2026 = {"kieu": "ngay_ten", "nguyen_van": "tháng 9 năm 2026", "thang_nguyen_van": "tháng 9", "nam_nguyen_van": "năm 2026"}
SHAPES = [
    ("sản lượng TMS tháng 9/2026", _TG_9_2026),
    ("sản lượng TMS tháng 9/2026 nhé", _TG_9_2026),
    ("sản lượng TMS tháng 9/2026 ạ", {"kieu": "ngay_ten", "nguyen_van": "tháng 9/2026", "thang_nguyen_van": "tháng 9/2026"}),
    ("sản lượng TMS tháng 9 năm 2026", _TG_9_NAM_2026),
    ("sản lượng TMS tháng 9 năm 2026 nhé", _TG_9_NAM_2026),
    ("sản lượng TMS tháng 9/2026 theo line", _TG_9_2026),
    ("production TMS september 2026", {"kieu": "ngay_ten", "nguyen_van": "september 2026", "thang_nguyen_van": "september", "nam_nguyen_van": "2026"}),
    ("TMS 2026\ub144 9\uc6d4 \uc0dd\uc0b0\ub7c9", {"kieu": "ngay_ten", "nguyen_van": "2026\ub144 9\uc6d4", "thang_nguyen_van": "9\uc6d4", "nam_nguyen_van": "2026\ub144"}),
]
for q, f in SHAPES:
    check("S %s %s" % (q, sorted(f)), resolved(q, _khung_that(f, q)) == SEPT, str(resolved(q, _khung_that(f, q))))

_Q_ND = "sản lượng TMS ngày 3/4/2026"
check("N named day", resolved(_Q_ND, _khung_that({"kieu": "ngay_ten", "nguyen_van": "ngày 3/4/2026", "ngay_nguyen_van": "ngày 3"}, _Q_ND)) == ("2026-04-03", "2026-04-03"))
_y = resolved("sản lượng TMS hôm qua", fs.calendar("hôm qua", "ngay", "truoc"))
check("N relative day", _y[0] is not None and _y[0] == _y[1], str(_y))
check("N one selector call per question", all(isinstance(r, dict) for _q, r in fs.CALLS) and len(fs.CALLS) >= len(SHAPES))

# M: mutations of _parse_truong (function source, run in the module namespace)
import inspect  # noqa: E402

src = inspect.getsource(ktg._parse_truong)
_m = []
for old, new in (
        (r'm = re.search(r"(?<!\d)(\d{1,2})\s*/\s*(\d{1,2})(?:\s*/\s*(\d{4}))?(?!\d)", t)',
         r'm = re.search(r"(\d{1,2})/(\d{1,2})(?:/(\d{4}))?", t)'),
        ('    if years:\n        out["nam"] = years[0]', '    if years:\n        out.setdefault("nam", years[0])')):
    _m.append(src.count(old) == 1)
    ns = dict(vars(ktg))
    exec(compile(src.replace(old, new, 1), "mutant", "exec"), ns)
    # Third probe (GS E628): the setdefault mutant is invisible on the two
    # phrases above (the unit reading already yields 2026, and '9/2026'
    # returns through the slash branch before the years line). It shows only
    # when a short digit follows an earlier year word and the stated 4-digit
    # year must override it (rule: a 4-digit number is the year).
    _m.append(ns["_parse_truong"]("tháng 9/2026", None) != {"thang": 9, "nam": 2026}
              or ns["_parse_truong"]("tháng 9 năm 2026", None) != {"thang": 9, "nam": 2026}
              or ns["_parse_truong"]("năm 3 tháng 9 năm 2026", None) != {"thang": 9, "nam": 2026})
check("M_mutations_caught", all(_m), str(_m))

print("DAT — 0 loi / %d ca" % CA[0] if not LOI else "CO LOI — %d loi / %d ca" % (len(LOI), CA[0]))
sys.exit(1 if LOI else 0)
