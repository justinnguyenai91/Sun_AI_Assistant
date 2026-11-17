# -*- coding: utf-8 -*-
"""BO-FIND-SEMANTIC (B5): the semantic resolver reads its period from the
turn frame (khung_luot) via doi_moc, never from time_expressions.find.

Cases (fixed today 2026-10-13, no LLM / MES / DB):
  B1 frame August -> Aug; B2 frame August + rewritten 'today' -> still Aug;
  B3 frame September + original with no period -> Sep; no frame + a period
  is needed -> ask-back (time_result.hoi_lai); frame khong_co keeps the
  context passthrough / saved-context inheritance; frame khong_ro and an
  unresolvable frame ask back too; a chat turn asks nothing. find() is
  banned (raises) in every case. group_by: frame chieu ['month'] keeps /
  adds 'month'; a frame without chieu adds nothing.
Run from Backend: python tests/test_bo_find_semantic.py
"""
import io
import os
import sys
from datetime import date, datetime

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.setdefault("DW_READ_ENABLED", "0")
os.environ.setdefault("REDIS_ENABLED", "false")
os.environ.setdefault("DATABASE_ENABLED", "false")

from app.dw import gio_vn  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.semantic_resolver import SemanticResolver  # noqa: E402

D = date(2026, 10, 13)
gio_vn.hom_nay = lambda now=None: D
gio_vn.bay_gio = lambda: datetime(2026, 10, 13, 10, 0, 0, tzinfo=gio_vn.VN)

_orig_find = te.find


def _banned_find(*args, **kwargs):
    raise AssertionError("time_expressions.find is banned in the resolver")


te.find = _banned_find

AUG = {"from": "2026-08-01", "to": "2026-08-31"}
SEP = {"from": "2026-09-01", "to": "2026-09-30"}
AUG_FRAME = {"kieu": "ngay_ten", "thang_nguyen_van": "8", "nam_nguyen_van": "2026"}
SEP_FRAME = {"kieu": "ngay_ten", "thang_nguyen_van": "9", "nam_nguyen_van": "2026"}
JUL_AUG_FRAME = {"kieu": "khoang",
                 "tu": {"kieu": "ngay_ten", "thang_nguyen_van": "7", "nam_nguyen_van": "2026"},
                 "den": {"kieu": "ngay_ten", "thang_nguyen_van": "8", "nam_nguyen_van": "2026"}}

R = SemanticResolver()
fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("FAIL ", name, "" if got is None else repr(got)[:300])


def _run(raw, orig, frame, saved=None, ctx=None, intent=None):
    ts._khung_luot.set(frame)
    try:
        req = {"intent": intent or {"intent": "statistic", "entity": "defect", "raw_query": raw},
               "user_input": raw, "original_input": orig,
               "context": dict({"factoryCode": "TMS"}, **(ctx or {}))}
        if saved is not None:
            req["_saved_context"] = saved
        return R.resolve(req)
    except Exception as e:  # noqa: BLE001 - report, do not abort the file
        return {"_exc": "%s: %s" % (type(e).__name__, e)}
    finally:
        ts._khung_luot.set(None)


def _params(out):
    return out.get("params") or {} if isinstance(out, dict) else {}


def _tr(out):
    return _params(out).get("time_range")


def _hoi(out):
    tr = out.get("time_result") if isinstance(out, dict) else None
    return tr.get("hoi_lai") if isinstance(tr, dict) else None


def _gb(out):
    return _params(out).get("group_by") or []


# B1: frame August, rewritten text names no period -> Aug.
out = _run("lỗi", "lỗi tháng 8", {"thoi_gian": AUG_FRAME})
check("B1 frame Aug -> Aug", _tr(out) == AUG, out)
# B2: frame August, rewritten text says 'today' -> still Aug (frame wins).
out = _run("lỗi hôm nay", "lỗi tháng 8", {"thoi_gian": AUG_FRAME})
check("B2 frame Aug + rewritten today -> Aug", _tr(out) == AUG, out)
# B3: frame September, original names no period -> Sep.
out = _run("lỗi line 2", "lỗi line 2", {"thoi_gian": SEP_FRAME})
check("B3 frame Sep + period-less original -> Sep", _tr(out) == SEP, out)
# No frame + a period is needed -> ask back, no silent period.
out = _run("lỗi tháng 8", "lỗi tháng 8", None)
check("no frame + period needed -> no time_range", _tr(out) is None, out)
check("no frame + period needed -> hoi_lai", _hoi(out) is not None, out)
# Frame khong_co keeps the saved-context inheritance (passthrough rule).
_saved = {"last_time_from": "2026-09-01", "last_time_to": "2026-09-30", "last_entity": "defect"}
out = _run("theo model đi", "theo model đi", {"thoi_gian": {"kieu": "khong_co"}}, saved=_saved)
check("khong_co + saved -> inherit Sep", _tr(out) == SEP, out)
check("khong_co + saved -> no hoi_lai", _hoi(out) is None, out)
# Frame khong_co with nothing to inherit -> ask back.
out = _run("lỗi tháng 8", "lỗi tháng 8", {"thoi_gian": {"kieu": "khong_co"}})
check("khong_co + nothing to inherit -> no time_range", _tr(out) is None, out)
check("khong_co + nothing to inherit -> hoi_lai", _hoi(out) is not None, out)
# Frame khong_ro -> ask back.
out = _run("lỗi", "lỗi", {"thoi_gian": {"kieu": "khong_ro", "nguyen_van": "tháng 8 hay 9"}})
check("khong_ro -> no time_range", _tr(out) is None, out)
check("khong_ro -> hoi_lai", _hoi(out) is not None, out)
# Frame doi_moc cannot resolve (bad calendar month shape) -> ask back.
out = _run("lỗi", "lỗi", {"thoi_gian": {"kieu": "ky_lich", "thang_nguyen_van": "8",
                                        "nam_nguyen_van": "2026"}})
check("unresolvable frame -> no time_range", _tr(out) is None, out)
check("unresolvable frame -> hoi_lai", _hoi(out) is not None, out)
# Context from/to passthrough is kept, no ask-back.
out = _run("lỗi", "lỗi", {"thoi_gian": {"kieu": "khong_co"}},
            ctx={"from": "2026-08-01", "to": "2026-08-31"})
check("khong_co + ctx passthrough kept", _params(out).get("from") == "2026-08-01"
      and _params(out).get("to") == "2026-08-31", out)
check("khong_co + ctx passthrough -> no hoi_lai", _hoi(out) is None, out)
# A chat turn needs no period -> no ask-back.
out = _run("xin chào", "xin chào", None,
            intent={"intent": "chat", "entity": "", "raw_query": "xin chào"})
check("chat turn -> no time_range", _tr(out) is None, out)
check("chat turn -> no hoi_lai", _hoi(out) is None, out)
# group_by: frame chieu ['month'] keeps the month dimension (single bucket).
out = _run("lỗi tháng 8", "lỗi tháng 8", {"thoi_gian": AUG_FRAME, "chieu": ["month"]})
check("group_by frame chieu month keeps month", "month" in _gb(out), out)
# group_by: frame chieu [] drops the month dimension (single bucket).
out = _run("lỗi tháng 8", "lỗi tháng 8", {"thoi_gian": AUG_FRAME, "chieu": []})
check("group_by frame chieu empty drops month", "month" not in _gb(out), out)
# group_by: frame chieu ['month'] adds month over a two-month range.
out = _run("defects July and August", "lỗi tháng 7 và tháng 8",
            {"thoi_gian": JUL_AUG_FRAME, "chieu": ["month"]})
check("group_by frame chieu month adds month", "month" in _gb(out), out)
# group_by: frame without chieu adds nothing, even when the original lists months.
out = _run("defects July and August", "lỗi tháng 7 và tháng 8",
            {"thoi_gian": JUL_AUG_FRAME})
check("group_by frame without chieu adds no month", "month" not in _gb(out), out)
# Hint follows do_chi_tiet (pure helper, range-based, no text read).
try:
    from app.planner.semantic_resolver import _hint_for_frame_result as _hint  # noqa: E402
    check("hint full month -> month",
          _hint({"do_chi_tiet": "ngay_ten", "from": "2026-08-01", "to": "2026-08-31"}) == "month")
    check("hint single day -> date",
          _hint({"do_chi_tiet": "gan_day:ngay", "from": "2026-10-13", "to": "2026-10-13"}) == "date")
    check("hint multi-month span -> None",
          _hint({"do_chi_tiet": "khoang", "from": "2026-07-01", "to": "2026-08-31"}) is None)
    check("hint full year -> year",
          _hint({"do_chi_tiet": "ky_lich", "from": "2026-01-01", "to": "2026-12-31"}) == "year")
except ImportError:
    check("hint helper exists", False, "_hint_for_frame_result missing")

print("bo_find_semantic: %d/%d failed" % (fails, total))
raise SystemExit(1 if fails else 0)
