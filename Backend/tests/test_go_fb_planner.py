# -*- coding: utf-8 -*-
"""GO-FB-PLANNER (E564/E565): Planner._semantic_phase without _tool_plan.

Before: a request without _tool_plan fell through to the regex fallback
(SemanticResolver.resolve) and could silently answer from a guessed plan.
After: the phase raises CauLoi.tu_ma("llm_unclear") — the catalog entry
that already means "question not understood, ask back" (vi/en/ko) — and
the resolver is never consulted. A request WITH _tool_plan (the schema
path) keeps the identical plan: 13 real tickets below cover production
and defect tickets, several factories, lines, a model, a process,
equipment, group_by, top-N and a ticket without a period.

Run: python tests/test_go_fb_planner.py (from Backend). No Groq / MES / DB.
Last line "DAT — 0 loi / N ca".
"""
import io
import logging
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes  # noqa: E402
from app.ai.khung_tra_loi import CauLoi  # noqa: E402
from app.planner import scope_filters as sf  # noqa: E402
from app.planner.planner import Planner  # noqa: E402
from app.planner.semantic_resolver import SemanticResolver  # noqa: E402

fails = 0
cases = 0


def check(name, cond):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# No MES_FACTORY_BASE_URLS here: pin the known factory codes like test_b07f.
_kfc = sf.known_factory_codes
sf.known_factory_codes = lambda: {"FAC01", "DJVN1", "TMS", "DJVN"}
logging.disable(logging.CRITICAL)


class _RecordingResolver:
    """Stand-in resolver: records resolve() calls instead of answering."""

    def __init__(self):
        self.calls = []

    def resolve(self, request):
        self.calls.append(request)
        return {"entity": "production", "params": {}}


_STUB = _RecordingResolver()
P = Planner(_STUB, None, None)
P_REAL = Planner(SemanticResolver(), None, None)
_MISSING = object()
FROM = "2026-08-01"
TO = "2026-08-31"
TR = {"from": FROM, "to": TO}


def _phase(planner, req):
    data_notes.begin()
    return planner._semantic_phase(req)


def _fallback_ok(label, planner, req):
    try:
        out = _phase(planner, req)
    except CauLoi as exc:
        check(label + " raises CauLoi llm_unclear",
              exc.ly_do == "no_tool_plan"
              and "chưa hiểu rõ" in exc.vi
              and "did not quite understand" in exc.en
              and "\uc9c8\ubb38" in exc.ko)
        return
    check(label + " raises CauLoi llm_unclear (got plan %r)" % (out,), False)


def _req_no_plan(q, fac=None, tool_plan=_MISSING):
    req = {"context": {}, "user_input": q, "original_input": q}
    if fac:
        req["context"] = {"factoryCode": fac}
    if tool_plan is not _MISSING:
        req["_tool_plan"] = tool_plan
    return req


for _label, _q, _fac, _tp in (
        ("no_tool_plan_key", "sản lượng hôm nay", None, _MISSING),
        ("tool_plan_none", "lỗi line CA01 tháng 8/2026", None, None),
        ("tool_plan_empty", "sản lượng nhà máy TMS tháng 8/2026", None, {}),
        ("tool_plan_no_entity", "OEE line MO01 hôm qua", None, {"entity": ""}),
        ("tool_plan_not_dict", "defect count by line in August 2026", None, "data"),
        ("english_question", "output by line in August 2026", None, _MISSING),
        ("two_line_compare", "so sánh sản lượng line CA01 và line MO01 tháng 8/2026", None, _MISSING),
        ("factory_in_context", "sản lượng tháng 8/2026", "TMS", _MISSING)):
    _fallback_ok(_label, P, _req_no_plan(_q, _fac, _tp))
_fallback_ok("real_resolver_not_called", P_REAL,
             _req_no_plan("sản lượng line CA01 tháng 8/2026"))
check("resolver_never_called", _STUB.calls == [])

def _ticket(entity, args, q, fac):
    tp = {"entity": entity, "tool": "san_luong", "args": args}
    req = {"_tool_plan": tp, "context": {"factoryCode": fac}, "user_input": q,
           "original_input": q, "_ten_goi_bo": {}}
    return _phase(P, req)


def _invariant_ok(label, entity, args, q, fac, want, absent=()):
    plan = _ticket(entity, args, q, fac)
    params = plan.get("params") or {}
    check(label,
          plan.get("entity") == entity and plan.get("_from_schema") is True
          and plan.get("intent") == "statistic"
          and all(params.get(k) == v for k, v in want.items())
          and all(k not in params for k in absent))


_A = {"from": FROM, "to": TO, "factory": "TMS", "line": "CA01"}
_invariant_ok("prod_line", "production", _A,
              "sản lượng line CA01 tháng 8/2026", "TMS",
              {"factoryCode": "TMS", "lineCode": "CA01", "time_range": TR})
_invariant_ok("prod_group_date", "production",
              {"from": FROM, "to": TO, "factory": "FAC01", "group_by": ["date"]},
              "sản lượng nhà máy FAC01 tháng 8/2026", "FAC01",
              {"factoryCode": "FAC01", "group_by": ["date"], "time_range": TR})
_invariant_ok("prod_group_line", "production",
              {"from": FROM, "to": TO, "factory": "DJVN", "line": "MO01", "group_by": ["line"]},
              "sản lượng line MO01 tháng 8/2026", "DJVN",
              {"factoryCode": "DJVN", "lineCode": "MO01", "group_by": ["line"], "time_range": TR})
_invariant_ok("prod_model", "production",
              {"from": FROM, "to": TO, "factory": "TMS", "model": "ROTOR BELL"},
              "sản lượng model ROTOR BELL tháng 8/2026", "TMS",
              {"factoryCode": "TMS", "modelCode": "ROTOR BELL", "time_range": TR})
_invariant_ok("prod_process", "production",
              {"from": FROM, "to": TO, "factory": "TMS", "process": "SH01"},
              "sản lượng công đoạn SH01 tháng 8/2026", "TMS",
              {"factoryCode": "TMS", "processCode": "SH01", "time_range": TR})
_invariant_ok("prod_top", "production",
              {"from": FROM, "to": TO, "factory": "TMS", "top": 3},
              "top 3 line sản lượng tháng 8/2026", "TMS",
              {"factoryCode": "TMS", "limit": 3, "time_range": TR})
_invariant_ok("prod_ctx_factory", "production", {"from": FROM, "to": TO},
              "sản lượng tháng 8/2026", "FAC01",
              {"factoryCode": "FAC01", "time_range": TR})
_invariant_ok("prod_no_period", "production", {"factory": "DJVN"},
              "sản lượng nhà máy DJVN", "DJVN", {"factoryCode": "DJVN"}, ("time_range",))
_invariant_ok("defect_symptom", "defect",
              {"from": FROM, "to": TO, "factory": "TMS", "group_by": ["symptom"]},
              "lỗi theo symptom tháng 8/2026", "TMS",
              {"factoryCode": "TMS", "group_by": ["symptom"], "time_range": TR})
_invariant_ok("defect_line", "defect",
              {"from": FROM, "to": TO, "factory": "TMS", "line": "CA01"},
              "lỗi line CA01 tháng 8/2026", "TMS",
              {"factoryCode": "TMS", "lineCode": "CA01", "time_range": TR})
_invariant_ok("prod_equipment", "production",
              {"from": FROM, "to": TO, "factory": "TMS", "equipment": "TMS-013-0001"},
              "máy TMS-013-0001 lỗi bao nhiêu tháng 8/2026", "TMS",
              {"factoryCode": "TMS", "equipmentCode": "TMS-013-0001", "time_range": TR})
_invariant_ok("prod_group_date_line", "production",
              {"from": FROM, "to": TO, "factory": "TMS", "line": "RA01",
               "group_by": ["date", "line"]},
              "sản lượng line RA01 theo ngày tháng 8/2026", "TMS",
              {"factoryCode": "TMS", "lineCode": "RA01", "group_by": ["date", "line"],
               "time_range": TR})
_invariant_ok("prod_entity_only", "production", {}, "sản lượng", "TMS",
              {"factoryCode": "TMS"})

_SRC = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app",
                         "planner", "planner.py"), encoding="utf-8").read()
check("semantic_phase_does_not_call_resolver", "self.semantic_resolver.resolve(" not in _SRC)
check("semantic_phase_raises_llm_unclear", 'CauLoi.tu_ma("llm_unclear"' in _SRC)

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, cases))
sys.exit(1 if fails else 0)
