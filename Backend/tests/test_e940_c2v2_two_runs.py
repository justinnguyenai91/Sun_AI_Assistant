# -*- coding: utf-8 -*-
"""KHOAN-E940-C2-V2-HAI-LUOT-V1 (GS E940 C2 V2 + GS E958 (h)(i)): a plan
carrying plan['hai_ky'] (V1: two non-contiguous periods) runs the tool
TWICE, once per period, instead of asking the period back.

Law (docs/kho-du-lieu-MES.md): H34 (two periods joined by 'va' that are
not contiguous are taken separately, one by one), H61 ('voi / so voi'
behaves like 'va'). The run point is app.hai_ky_run_two in Backend/app/
app.py, wired at the period ask-back gate of _analyze_chinh_body (the
_needs_period_question call site): a plan whose hai_ky pair validates
and whose tool is a one-period figure tool does not ask back; the first
element runs the existing one-period path and the second element runs
it again at the generic execution site. This test drives the real path
up to that run point with no LLM / MES: hand-written flat tickets ->
ticket_adapter.to_legacy_obj -> hieu_cau.kiem_khung ->
tool_selector.reconcile_with_text (plan['hai_ky']) -> app.hai_ky_run_two
with a fake single-period run that records the from/to of every run and
answers with a sentence naming its own period, factory and metric plus
one source line (the (h) choice of this round: the source block rides
once per run, identical wording, so the two sentences never contradict
each other). Today is fixed at 2026-12-31 through the gio_vn.hom_nay
hook, as in test_e940_c2v1. Hangul is written as unicode escapes.
Expected dates are written from the law by hand; the no-year
expectations are taken from doi_moc on a single-period ticket.

Run: python tests/test_e940_c2v2_two_runs.py (from Backend).
"""
import asyncio
import copy
import datetime as _dt
import io
import json
import os
import sys
import types as _types

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-e940c2v2", "RATE_LIMIT": "100000",
       "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
       "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
       "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083"}),
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
       "EXTERNAL_API_TOKEN": "tok-e940c2v2", "DATABASE_ENABLED": "false",
       "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/khong_co"}
os.environ.update(ENV)
_stub = _types.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: False


async def _nope(*a, **k):
    raise RuntimeError("e940c2v2: Groq must not be called")


def _nope_sync(*a, **k):
    raise RuntimeError("e940c2v2: Groq must not be called")


_stub.chat_async = _nope
_stub.chat_sync = _nope_sync
_stub.soonest_wait = lambda: 0.0
_stub.status = lambda: {}
_stub.keys_overview = lambda: []
sys.modules["app.ai.groq_keys"] = _stub

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:300])


from app import app as appmod  # noqa: E402
from app.dw import gio_vn as _gv  # noqa: E402
from app.planner import kieu_thoi_gian as kt  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

_HN = _dt.date(2026, 12, 31)
_BG = _dt.datetime(2026, 12, 31, 10, 0, tzinfo=_dt.timezone.utc)
_gv.hom_nay = lambda now=None: _HN
def _ticket(tg):
    return {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["san_luong"],
            "thoi_gian": tg}


def _leg_khung(cau, tg):
    leg = ta.to_legacy_obj(copy.deepcopy(_ticket(tg)), question=cau)
    return leg.get("khung") or {}


def _plan(cau, khung, factory="TMS"):
    plan = {"kind": "data", "tool": "san_luong", "args": {},
            "khung": copy.deepcopy(khung)}
    plan = ts.reconcile_with_text(plan, cau, {})
    plan["args"]["factory"] = factory
    return plan


def _moc(fr):
    return kt.doi_moc(fr, _HN, _BG, "san_xuat") if isinstance(fr, dict) else None


def _single_range(cau, tg):
    m = _moc(_leg_khung(cau, tg).get("thoi_gian"))
    return (m.get("from"), m.get("to")) if isinstance(m, dict) else None


def _khoang(tu, den, nv):
    return {"kieu": "khoang", "nguyen_van": nv,
            "tu_nguyen_van": tu, "den_nguyen_van": den}


class FakeMesError(Exception):
    pass


CALLS = []
FAIL_FROM = [None]


async def fake_run_one(single):
    """The fake single-period run: records its from/to, answers with a
    sentence naming its own period, the plan's factory and metric, plus
    the one source line every run carries ((h) choice)."""
    args = single.get("args") or {}
    CALLS.append((args.get("from"), args.get("to")))
    if FAIL_FROM[0] is not None and args.get("from") == FAIL_FROM[0]:
        raise FakeMesError("fake MES failure")
    khung = single.get("khung") or {}
    metric = (khung.get("chi_so") or ["?"])[0]
    return "%s %s %s %s..%s value=42\nSource: MES" % (
        single.get("tool"), args.get("factory"), metric, args.get("from"), args.get("to"))


def fake_error_text(exc, single):
    """The sentence the same failure produces when the period is asked
    alone: built only from the failing run's own plan."""
    args = single.get("args") or {}
    return "MES error for %s..%s" % (args.get("from"), args.get("to"))


def run_two(plan):
    CALLS.clear()
    return asyncio.run(appmod.hai_ky_run_two(plan, fake_run_one, fake_error_text))


def one_text(plan, period_range):
    single = appmod.hai_ky_single_plan(plan, period_range)
    return asyncio.run(fake_run_one(single))


# --- (a)+(g)+(h) comparison months with a stated year, vi/en/ko -------
_A = [("2026-06-01", "2026-06-30"), ("2026-09-01", "2026-09-30")]
for _name, _cau, _tg in (
    ("a vi", "san luong thang 9 so voi thang 6 nam 2026",
     _khoang("thang 6 nam 2026", "thang 9 nam 2026", "thang 9 so voi thang 6 nam 2026")),
    ("a en", "output September versus June 2026",
     _khoang("June 2026", "September 2026", "September versus June 2026")),
    ("a ko", "9\uc6d4 \ub300\ube44 6\uc6d4",
     _khoang("6\uc6d4", "9\uc6d4", "9\uc6d4 \ub300\ube44 6\uc6d4")),
):
    _kh = _leg_khung(_cau, _tg)
    _kk = kiem_khung({"loai_cau": "du_lieu", "tool": "san_luong", "args": None,
                      "missing": [], "khung": copy.deepcopy(_kh)}, _cau, {})
    check(_name + ": kiem_khung still carries the base ask-back frame",
          isinstance(_moc(_kk.get("thoi_gian")), kt.HoiLai), _kk.get("thoi_gian"))
    _p = _plan(_cau, _kh)
    check(_name + ": root behaviour asks the period back",
          appmod._needs_period_question(_p, {}, time_result=_p.get("time_result")), _p.get("time_result"))
    _txt = run_two(_p)
    check(_name + ": exactly 2 runs", len(CALLS) == 2, CALLS)
    check(_name + ": run ranges in period order", CALLS == _A, CALLS)
    _t1 = one_text(_p, {"from": _A[0][0], "to": _A[0][1]})
    _t2 = one_text(_p, {"from": _A[1][0], "to": _A[1][1]})
    check(_name + ": answer is the two single answers joined by one blank line",
          _txt == _t1 + "\n\n" + _t2, _txt)
    check(_name + ": no ask-back in the answer", _txt is not None and "hoi" not in str(_p.get("time_result")), _txt)
    check(_name + ": (h) both sentences keep factory, metric and their own period",
          _txt is not None and _txt.count("TMS") == 2 and _txt.count("san_luong") >= 2
          and _A[0][0] in _txt and _A[1][0] in _txt, _txt)
    check(_name + ": (h) source block once per run, identical, never contradictory",
          _txt is not None and _txt.count("Source: MES") == 2 and "warehouse" not in _txt, _txt)
    check(_name + ": gate single plan of run 1 needs no period question",
          not appmod._needs_period_question(appmod.hai_ky_single_plan(_p, {"from": _A[0][0], "to": _A[0][1]}), {}))
# --- (b) Q1 and Q3 2026, vi/en -----------------------------------------
_B = [("2026-01-01", "2026-03-31"), ("2026-07-01", "2026-09-30")]
for _name, _cau, _tg in (
    ("b vi ky_lich", "loi Q1 va Q3 2026", {"kieu": "ky_lich", "don_vi": "quy", "nguyen_van": "Q1 va Q3 2026"}),
    ("b vi ngay_ten", "loi Q1 va Q3 2026", {"kieu": "ngay_ten", "nguyen_van": "Q1 va Q3 2026"}),
    ("b en ngay_ten", "output Q1 and Q3 2026", {"kieu": "ngay_ten", "nguyen_van": "Q1 and Q3 2026"}),
):
    _p = _plan(_cau, _leg_khung(_cau, _tg))
    _txt = run_two(_p)
    check(_name + ": 2 runs Q1 then Q3", CALLS == _B and _txt is not None, (CALLS, _txt))

# --- (c) no year stated, vi/en/ko: ranges are doi_moc of each single ---
for _name, _cau, _tg, _s1, _s2 in (
    ("c vi", "san luong thang 9 so voi thang 6",
     _khoang("thang 6", "thang 9", "thang 9 so voi thang 6"),
     ("san luong thang 6", {"kieu": "ngay_ten", "nguyen_van": "thang 6"}),
     ("san luong thang 9", {"kieu": "ngay_ten", "nguyen_van": "thang 9"})),
    ("c en", "output September versus June",
     _khoang("June", "September", "September versus June"),
     ("output June", {"kieu": "ngay_ten", "nguyen_van": "June"}),
     ("output September", {"kieu": "ngay_ten", "nguyen_van": "September"})),
    ("c ko", "9\uc6d4 \ub300\ube44 6\uc6d4",
     _khoang("6\uc6d4", "9\uc6d4", "9\uc6d4 \ub300\ube44 6\uc6d4"),
     ("6\uc6d4", {"kieu": "ngay_ten", "nguyen_van": "6\uc6d4"}),
     ("9\uc6d4", {"kieu": "ngay_ten", "nguyen_van": "9\uc6d4"})),
):
    _want = [_single_range(*_s1), _single_range(*_s2)]
    _p = _plan(_cau, _leg_khung(_cau, _tg))
    _txt = run_two(_p)
    check(_name + ": 2 runs with the single-period doi_moc ranges",
          CALLS == _want and all(_want) and _txt is not None, (CALLS, _want))

# --- (d) run 2 raises a fake MES error ---------------------------------
_p = _plan("san luong thang 9 so voi thang 6 nam 2026",
           _leg_khung("san luong thang 9 so voi thang 6 nam 2026",
                      _khoang("thang 6 nam 2026", "thang 9 nam 2026", "thang 9 so voi thang 6 nam 2026")))
FAIL_FROM[0] = "2026-09-01"
_txt = run_two(_p)
FAIL_FROM[0] = None
_t1 = one_text(_p, {"from": _A[0][0], "to": _A[0][1]})
check("d: run 1 answer intact plus run 2 error sentence as asked alone",
      _txt == _t1 + "\n\n" + "MES error for 2026-09-01..2026-09-30", _txt)
check("d: still exactly 2 runs attempted", len(CALLS) >= 2, CALLS)

# --- (e) contiguous / single / three / one-element pair: byte as root --
for _name, _cau, _tg in (
    ("e contiguous months", "san luong thang 7 va thang 8 nam 2026",
     {"kieu": "ngay_ten", "nguyen_van": "thang 7 va thang 8 nam 2026"}),
    ("e single period", "san luong thang 6 nam 2026",
     {"kieu": "ngay_ten", "nguyen_van": "thang 6 nam 2026"}),
    ("e three periods", "san luong thang 6 va thang 9 va thang 12 nam 2026",
     {"kieu": "ngay_ten", "nguyen_van": "thang 6 va thang 9 va thang 12 nam 2026"}),
):
    _p = _plan(_cau, _leg_khung(_cau, _tg))
    _txt = run_two(_p)
    check(_name + ": no two-run, no fake call (base behaviour kept)", _txt is None and CALLS == [], (CALLS, _txt))
_p1 = _plan("san luong thang 9 so voi thang 6 nam 2026",
            _leg_khung("san luong thang 9 so voi thang 6 nam 2026",
                       _khoang("thang 6 nam 2026", "thang 9 nam 2026", "thang 9 so voi thang 6 nam 2026")))
_p1["hai_ky"] = [{"from": "2026-06-01", "to": "2026-06-30"}]
_txt = run_two(_p1)
check("e one-element hai_ky: no two-run", _txt is None and CALLS == [], (CALLS, _txt))
_p1["hai_ky"] = [{"from": "2026-09-30", "to": "2026-09-01"}, {"from": "2026-06-01", "to": "2026-06-30"}]
_txt = run_two(_p1)
check("e reversed range hai_ky: no two-run", _txt is None and CALLS == [], (CALLS, _txt))

# --- (f) a tool with no period: byte as root ----------------------------
for _name, _tool, _khung in (
    ("f catalogue", "danh_muc", {"chi_so": []}),
    ("f period-optional stock", "ton_kho", {"chi_so": []}),
):
    _pf = {"kind": "data", "tool": _tool, "args": {}, "khung": _khung,
           "hai_ky": [{"from": a, "to": b} for a, b in _A]}
    _txt = run_two(_pf)
    check(_name + ": no two-run for a no-period tool", _txt is None and CALLS == [], (CALLS, _txt))

# --- (i) the turn record keeps both pairs; a July follow-up inherits ---
_p = _plan("san luong thang 9 so voi thang 6 nam 2026",
           _leg_khung("san luong thang 9 so voi thang 6 nam 2026",
                      _khoang("thang 6 nam 2026", "thang 9 nam 2026", "thang 9 so voi thang 6 nam 2026")))
_ranges = appmod.hai_ky_applies(_p)
_upd = appmod.hai_ky_context_updates(_p, _ranges)
check("i: context updates carry both period pairs",
      _upd.get("last_hai_ky") == [{"from": a, "to": b} for a, b in _A], _upd)
check("i: last_frame carries the pair for the next turn's window",
      isinstance(_upd.get("last_frame"), dict) and _upd["last_frame"].get("hai_ky") == [{"from": a, "to": b} for a, b in _A], _upd)
for _name, _cau7 in (("i vi", "con thang 7?"), ("i en", "and July?"), ("i ko", "7\uc6d4\uc740?")):
    _follow = appmod.hai_ky_single_plan(_p, {"from": "2026-07-01", "to": "2026-07-31"})
    check(_name + ": follow-up keeps tool, factory and metric, takes July alone",
          _follow.get("tool") == "san_luong" and _follow["args"].get("factory") == "TMS"
          and (_follow.get("khung") or {}).get("chi_so") == ["san_luong"]
          and _follow["args"].get("from") == "2026-07-01" and _follow["args"].get("to") == "2026-07-31"
          and "hai_ky" not in _follow, _follow)

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT - 0 loi / %d ca" % total if fails == 0 else "HONG - %d loi / %d ca" % (fails, total))
print("Passed: %d/%d" % (total - fails, total))
