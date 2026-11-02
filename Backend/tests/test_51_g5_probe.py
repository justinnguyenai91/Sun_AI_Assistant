# -*- coding: utf-8 -*-
"""MUSE-51-G5-CHAM2 probe: independent review of S2's G5 code (cross-factory
total only from >= 2 contributing factories; a factory that was asked for but
did not contribute is named in a note with the reason: MES error or no data).

Reuses the test_51_wiring harness prefix (scripted LLM frame, fake KG index,
fake data adapter) by executing it up to its first case, then runs its own
cases. Expectations come from the G5 rule in de-bai.md, not from product code.
Cases P1/P5/P6/P9/P10 are controls (expected to pass on S2's code); P2/P3/P7/P8
are the suspected defects. Run (from Backend): python3 tests/test_51_g5_probe.py
"""
import copy
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_SRC = open(os.path.join(HERE, "test_51_wiring.py"), encoding="utf-8").read()
_PREFIX = _SRC.split("# ------------------------------------------------------------------ A21")[0]
exec(compile(_PREFIX, "test_51_wiring_prefix", "exec"), globals())

import httpx  # noqa: E402

_REQ = httpx.Request("GET", "http://mes.invalid/x")
E500 = httpx.HTTPStatusError("boom", request=_REQ, response=httpx.Response(500, request=_REQ))
ETIMEOUT = httpx.ReadTimeout("slow", request=_REQ)
ROWS = {"FAC01": [{"lineCode": "L1", "planQty": 200, "actualQty": 100, "factoryCode": "FAC01"}],
        "DJVN1": [{"lineCode": "L1", "planQty": 250, "actualQty": 200, "factoryCode": "DJVN1"}]}
Q2 = "san luong TMS va DJVN hom nay"


def appmod_nhan(metric):
    from app.columns import nhan
    return nhan(metric, "vi")


def miss(fac, why):
    return _cau("frame_51_total_missing", "vi", factory=fac, reason=_cau("frame_51_total_missing_" + why, "vi"))


def ask2(rows=None, fail=None):
    FAIL_BY_FACTORY[0] = fail
    try:
        return ask(Q2, "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat",
                   factories=["TMS", "DJVN"], rows=rows)
    finally:
        FAIL_BY_FACTORY[0] = None


# P1 control: one factory empty, the other contributes (S2's own case shape)
try:
    RIGHTS[0] = ["DJVN1"]
    res = ask2(rows={"FAC01": ROWS["FAC01"], "DJVN1": []})
    txt = text_all(res)
    check("P1 control empty DJVN prints no total", total_rows_of(res) == [], total_rows_of(res))
    check("P1 control empty DJVN is named with the empty reason", bool(miss("DJVN", "empty")) and miss("DJVN", "empty") in txt, txt[:500])
except Exception as ex:
    check("P1 control", False, "%s: %s" % (type(ex).__name__, ex))

# P2 both factories empty: both must be named with the empty reason, no total
try:
    RIGHTS[0] = ["DJVN1"]
    res = ask2(rows={"FAC01": [], "DJVN1": []})
    txt = text_all(res)
    check("P2 both empty prints no total", total_rows_of(res) == [], total_rows_of(res))
    check("P2 both empty names TMS with the empty reason", bool(miss("TMS", "empty")) and miss("TMS", "empty") in txt, txt[:600])
    check("P2 both empty names DJVN with the empty reason", bool(miss("DJVN", "empty")) and miss("DJVN", "empty") in txt, txt[:600])
except Exception as ex:
    check("P2 both empty", False, "%s: %s" % (type(ex).__name__, ex))

# P3 mixed reasons across factories: TMS error (timeout), DJVN empty
try:
    RIGHTS[0] = ["DJVN1"]
    res = ask2(rows={"FAC01": ROWS["FAC01"], "DJVN1": []}, fail={"FAC01": ETIMEOUT})
    txt = text_all(res)
    check("P3 mixed prints no total", total_rows_of(res) == [], total_rows_of(res))
    check("P3 mixed names TMS with the error reason", bool(miss("TMS", "error")) and miss("TMS", "error") in txt, txt[:600])
    check("P3 mixed names DJVN with the empty reason", bool(miss("DJVN", "empty")) and miss("DJVN", "empty") in txt, txt[:600])
except Exception as ex:
    check("P3 mixed", False, "%s: %s" % (type(ex).__name__, ex))

# P4 both factories error: no total; each factory named with its MES error
try:
    RIGHTS[0] = ["DJVN1"]
    res = ask2(rows=ROWS, fail={"FAC01": E500, "DJVN1": E500})
    txt = text_all(res)
    check("P4 both error prints no total", total_rows_of(res) == [], total_rows_of(res))
    check("P4 both error names TMS and DJVN with the MES 500 error",
          "(TMS)" in txt and "(DJVN)" in txt and "500" in txt, txt[:600])
except Exception as ex:
    check("P4 both error", False, "%s: %s" % (type(ex).__name__, ex))

# P5 denied factory: permission note present, and NOT also a total-missing note
try:
    RIGHTS[0] = []
    res = ask(Q2, "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat",
              factories=["TMS", "DJVN"], rows={"TMS": [{"lineCode": "L1", "planQty": 200, "actualQty": 100, "factoryCode": "TMS"}]})
    txt = text_all(res)
    check("P5 denied DJVN prints no total", total_rows_of(res) == [], total_rows_of(res))
    check("P5 denied DJVN is named by the permission note",
          bool(_cau("frame_51_no_permission", "vi", factory="DJVN")) and _cau("frame_51_no_permission", "vi", factory="DJVN") in txt, txt[:500])
    check("P5 denied DJVN gets no total-missing note on top",
          miss("DJVN", "empty") not in txt and miss("DJVN", "error") not in txt, txt[:500])
except Exception as ex:
    check("P5 denied", False, "%s: %s" % (type(ex).__name__, ex))

# P6 single factory asked: no total row, no total-missing note
try:
    RIGHTS[0] = []
    res = ask("san luong hom nay", "san luong", "san_luong", ["actual_production_qty"], [], "hom nay", "bat")
    txt = text_all(res)
    check("P6 single factory prints no total", total_rows_of(res) == [], total_rows_of(res))
    check("P6 single factory has no total-missing note", "không có trong dòng tổng" not in txt, txt[:400])
except Exception as ex:
    check("P6 single factory", False, "%s: %s" % (type(ex).__name__, ex))

# P7 a row with no summable number does not contribute a number: DJVN returns
# one row carrying no quantity column, TMS contributes real rows. The total
# must not be printed as a cross-factory total, or DJVN must be noted missing.
try:
    RIGHTS[0] = ["DJVN1"]
    res = ask2(rows={"FAC01": ROWS["FAC01"], "DJVN1": [{"lineCode": "L1", "factoryCode": "DJVN1"}]})
    txt = text_all(res)
    tot = total_rows_of(res)
    check("P7 DJVN row without numbers is not silently counted as contributing",
          tot == [] or miss("DJVN", "empty") in txt or miss("DJVN", "error") in txt, tot)
    check("P7 DJVN is named with the no-numbers reason",
          _cau("frame_51_total_missing", "vi", factory="DJVN", reason=_cau("frame_51_total_missing_no_numbers", "vi")) in txt, txt[:600])
    check("P7 any printed total is not the TMS-only figure 100",
          all(r.get("totalActualQty") != 100 for r in tot), tot)
except Exception as ex:
    check("P7 row without numbers", False, "%s: %s" % (type(ex).__name__, ex))

# P8 many metrics: DJVN fails the production run but returns defect rows.
# Contribution is per metric feeding the total, so DJVN must be noted missing
# (or no production total may be printed from TMS alone).
async def _adapter_partial(plan):
    PLANS.append(copy.deepcopy(plan))
    filters = plan.get("filters") if isinstance(plan, dict) else {}
    fac = str((filters or {}).get("factoryCode") or (filters or {}).get("factory") or "?")
    ent = str(plan.get("entity") or "")
    if fac == "DJVN1" and ent == "production":
        raise E500
    if ent == "defect":
        return [{"lineCode": "L1", "defectCount": 7, "factoryCode": fac}]
    return copy.deepcopy(ROWS.get(fac) or [])

try:
    RIGHTS[0] = ["DJVN1"]
    appmod.planner.data_adapter.execute = _adapter_partial
    try:
        res = ask("san luong va loi TMS va DJVN hom nay", "tms", "san_luong",
                  ["actual_production_qty", "defect_count"], [], "hom nay", "bat", factories=["TMS", "DJVN"])
    finally:
        appmod.planner.data_adapter.execute = _fake_adapter
    txt = text_all(res)
    tot = total_rows_of(res)
    _prod_tot = [r for r in tot if r.get("totalActualQty") is not None]
    # S2 (G5 v2): with several metrics the note names the metric total DJVN is missing from.
    _miss_metric = _cau("frame_51_total_missing_metric", "vi", factory="DJVN", metric=appmod_nhan("actual_production_qty"),
                        reason=_cau("frame_51_total_missing_error", "vi"))
    check("P8 DJVN failed production run is noted missing from the total",
          _miss_metric in txt and miss("DJVN", "error") not in txt, txt[:600])
    check("P8 no production total is printed from TMS alone",
          all(r.get("totalActualQty") != 100 for r in _prod_tot), tot)
except Exception as ex:
    check("P8 partial metric failure", False, "%s: %s" % (type(ex).__name__, ex))

# P9 control reversed: TMS empty, DJVN contributes
try:
    RIGHTS[0] = ["DJVN1"]
    res = ask2(rows={"FAC01": [], "DJVN1": ROWS["DJVN1"]})
    txt = text_all(res)
    check("P9 control empty TMS prints no total", total_rows_of(res) == [], total_rows_of(res))
    check("P9 control empty TMS is named with the empty reason", bool(miss("TMS", "empty")) and miss("TMS", "empty") in txt, txt[:500])
except Exception as ex:
    check("P9 control reversed", False, "%s: %s" % (type(ex).__name__, ex))

# P10 control: both factories contribute -> total 300, no missing note
try:
    RIGHTS[0] = ["DJVN1"]
    res = ask2(rows=ROWS)
    txt = text_all(res)
    tot = total_rows_of(res)
    check("P10 both contribute prints the 300 total", any(r.get("totalActualQty") == 300 for r in tot), tot)
    check("P10 both contribute has no missing note", miss("DJVN", "empty") not in txt and miss("TMS", "empty") not in txt, txt[:400])
except Exception as ex:
    check("P10 both contribute", False, "%s: %s" % (type(ex).__name__, ex))

print("%s - %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
