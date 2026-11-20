# -*- coding: utf-8 -*-
"""B107 reconcile step (GS E816 / E817): the answer must carry exactly the
ticket's object set / period / factory; a mismatch is stated once, in one
short line, and a mismatch an existing note already states is not repeated.

Expectations are written from the brief by hand: fake frames / plans / MES
rows below are invented for this test (no real chat sentence, no product
table copied). S1 = stated object silently dropped, S2 = open period cut
back to today, S3 = ticket factory differs from the factory of the figures.

Run: python tests/test_b107_reconcile.py (from the Backend directory).
"""
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(TESTS_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.adapters import data_notes  # noqa: E402
from app.planner import reconcile as rc  # noqa: E402

fails = 0
cases = 0


def check(name, cond, extra=""):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name, extra)
    else:
        print("DUNG", name)


def run(frame, plan, rows, covered=(), texts=()):
    data_notes.begin()
    got = rc.reconcile_turn(frame, plan, rows, covered=covered, note_texts=texts)
    return got, data_notes.snapshot()["notes"]


# ---- shared fake turns -------------------------------------------------
S1_FRAME = {"doi_tuong": [{"nguyen_van": "ZZ-999", "loai": "line"}]}
S1_PLAN = {"args": {"line": "CA01"}}
S1_ROWS = [{"lineCode": "CA01", "qty": 5}, {"lineCode": "CA02", "qty": 3}]

S2_FRAME = {"thoi_gian": {"kieu": "khoang"}}
S2_PLAN = {"time_result": {"from": "2026-11-01", "to": "2026-12-31"},
           "args": {"from": "2026-11-01", "to": "2026-11-20"}}
S2_ROWS = [{"lineCode": "CA01", "qty": 5}]

S3_FRAME = {"nha_may_nguyen_van": "nhà máy DJVN"}
S3_PLAN = {"session_factory": "FAC01", "filters": {"factoryCode": "FAC01"}}
S3_ROWS = [{"factoryCode": "FAC01", "qty": 5}]

THIEU_FRAME = {"doi_tuong": [{"nguyen_van": "EQ-01", "loai": "may"},
                             {"nguyen_van": "EQ-02", "loai": "may"},
                             {"nguyen_van": "EQ-03", "loai": "may"}]}
THIEU_PLAN = {"args": {"equipment": ["EQ-01", "EQ-02", "EQ-03"]}}
THIEU_ROWS = [{"equipmentCode": "EQ-01", "qty": 5}, {"equipmentCode": "EQ-02", "qty": 3}]

# ---- 10 DUNG: no mismatch, nothing said --------------------------------
got, notes = run({"doi_tuong": [{"nguyen_van": "CA01", "loai": "line"}]},
                 {"args": {"line": "CA01"}}, S1_ROWS)
check("DUNG 1 object present in rows", got == [] and notes == [], str(got))

got, notes = run(S2_FRAME, {"time_result": {"from": "2026-11-01", "to": "2026-12-31"},
                            "args": {"from": "2026-11-01", "to": "2026-12-31"}}, S2_ROWS)
check("DUNG 2 period executed in full", got == [] and notes == [], str(got))

got, notes = run(S3_FRAME, {"filters": {"factoryCode": "DJVN1"}}, S3_ROWS)
check("DUNG 3 factory matches ticket", got == [] and notes == [], str(got))

got, notes = run(None, S1_PLAN, S1_ROWS)
check("DUNG 4 no frame -> silent", got == [] and notes == [], str(got))

got, notes = run({"chi_so": ["san_luong"]}, S2_PLAN, S1_ROWS)
check("DUNG 5 frame without the fields -> silent", got == [] and notes == [], str(got))

got, notes = run(THIEU_FRAME, THIEU_PLAN, [])
check("DUNG 6 empty rows -> no object speech", got == [] and notes == [], str(got))

got, notes = run(THIEU_FRAME, THIEU_PLAN, S1_ROWS)
check("DUNG 7 rows lack the dimension -> cannot judge", got == [] and notes == [], str(got))

got, notes = run({"doi_tuong": [{"nguyen_van": "tram final", "loai": "tram"}]},
                 {}, [{"processCode": "P01", "qty": 1}])
check("DUNG 8 code-less phrase -> no guessing", got == [] and notes == [], str(got))

got, notes = run({"doi_tuong": [{"nguyen_van": "CA01", "loai": "line"}]}, S2_PLAN, S1_ROWS)
check("DUNG 9 no frame period -> period not judged from plan alone", got == [] and notes == [], str(got))

got, notes = run({"nha_may_nguyen_van": "nhà máy XYZ"}, S3_PLAN, S3_ROWS)
check("DUNG 10 unresolvable factory name -> silent", got == [] and notes == [], str(got))

# ---- SAI of the E816 probe, now stated ----------------------------------
got, notes = run(S1_FRAME, S1_PLAN, S1_ROWS)
check("SAI S1 dropped object found", len(got) == 1 and got[0]["loai"] == "s1"
      and got[0]["truong"] == "doi_tuong" and got[0]["yeu_cau"] == "ZZ-999", str(got))
check("SAI S1 one note, vi+en name the code", len(notes) == 1
      and "Không có dữ liệu cho ZZ-999" in notes[0][0]
      and "data for ZZ-999" in notes[0][1], str(notes))

got, notes = run(S2_FRAME, S2_PLAN, S2_ROWS)
check("SAI S2 cut open period found", len(got) == 1 and got[0]["loai"] == "s2"
      and got[0]["yeu_cau"] == "2026-12-31" and got[0]["nhan"] == "2026-11-20", str(got))
check("SAI S2 neutral wording vi", len(notes) == 1
      and "số thực tế tính đến 20/11" in notes[0][0].lower()
      and "cắt" not in notes[0][0].lower() and "thiếu" not in notes[0][0].lower(), str(notes))
check("SAI S2 wording en+ko", len(got) == 1 and "through 20/11" in notes[0][1]
      and "20/11" in rc.fragment(got[0], "ko"), str(notes))

got, notes = run(S3_FRAME, S3_PLAN, S3_ROWS)
check("SAI S3 factory mismatch found", len(got) == 1 and got[0]["loai"] == "s3"
      and got[0]["nhan"] == "TMS", str(got))
check("SAI S3 note names both factories, plan untouched", len(notes) == 1
      and "TMS" in notes[0][0] and "DJVN" in notes[0][0]
      and S3_PLAN["filters"]["factoryCode"] == "FAC01", str(notes))

got, notes = run(THIEU_FRAME, THIEU_PLAN, THIEU_ROWS)
check("SAI missing machine: asked 3, MES returned 2", len(got) == 1
      and got[0]["loai"] == "thieu" and got[0]["yeu_cau"] == "EQ-03", str(got))
check("SAI missing machine note vi", len(notes) == 1
      and "dữ liệu cho EQ-03" in notes[0][0], str(notes))
check("SAI missing machine fragments en+ko", len(got) == 1
      and rc.fragment(got[0], "en") == "no data for EQ-03"
      and "EQ-03" in rc.fragment(got[0], "ko"), str(got))

BOTH_FRAME = dict(S1_FRAME, thoi_gian={"kieu": "khoang"})
BOTH_PLAN = dict(S2_PLAN, args={"from": "2026-11-01", "to": "2026-11-20", "line": "CA01"})
got, notes = run(BOTH_FRAME, BOTH_PLAN, S1_ROWS)
check("SAI two mismatches -> still ONE line (GS E817)", len(got) == 2 and len(notes) == 1
      and "ZZ-999" in notes[0][0] and "20/11" in notes[0][0], str(notes))

# ---- never said twice: one pinned pair per existing note ----------------
for code in ("nl_khong_dong", "nlc_khong_ma", "nlc_ngoai_dm"):
    got, notes = run(S1_FRAME, S1_PLAN, S1_ROWS, covered=(code,))
    check("DEDUP %s covers S1" % code, got == [] and notes == [], str(got))
for code in ("sf_khong_dong", "multi_unsupported", "wh_unreceived_docs"):
    got, notes = run(THIEU_FRAME, THIEU_PLAN, THIEU_ROWS, covered=(code,))
    check("DEDUP %s covers missing object" % code, got == [] and notes == [], str(got))
for code in ("cat_pham_vi", "mac_dinh_ky"):
    got, notes = run(S2_FRAME, S2_PLAN, S2_ROWS, covered=(code,))
    check("DEDUP %s covers S2" % code, got == [] and notes == [], str(got))
got, notes = run(THIEU_FRAME, THIEU_PLAN, THIEU_ROWS,
                 texts=("Không có dòng nào mang mã EQ-03 trong dữ liệu trả về",))
check("DEDUP note text naming the code covers it", got == [] and notes == [], str(got))
got, notes = run(S2_FRAME, S2_PLAN, S2_ROWS,
                 texts=("Pham vi truy van: lay tu 01/11 den 20/11",))
check("DEDUP note text naming the real end covers S2", got == [] and notes == [], str(got))

# ---- V2: the REAL path through Planner._execute_single -------------------
# V1 called reconcile_turn directly, so replacing the _doi_chieu_luot call
# in planner.py with pass kept every check green (S2 mutation). These cases
# build the request exactly as app.py does (app/app.py:5649 and :6150 set
# planner_request["_tool_plan"] = tool_plan; the plan itself carries khung
# from tool_selector._plan_with_frame, args and time_result from
# tool_selector._validate) and stub only the phases around the data phase:
# _data_phase returns rows in its real shapes (planner.py _data_phase: a
# list for a normal plan, {alias: {"rows": [...]}} for a computed plan).
import asyncio  # noqa: E402

from app.planner.planner import Planner  # noqa: E402


def run_planner(tool_plan, exec_plan, data, context=None):
    data_notes.begin()
    p = Planner(None, None, None)
    p._semantic_phase = lambda req: {}
    p._decision_phase = lambda sp: exec_plan
    p._maybe_build_dynamic_computed_plan = lambda ep: ep

    async def _dp(ep):
        return data
    p._data_phase = _dp

    def _rp(d, ep=None):
        if isinstance(d, list):
            rows = list(d)
        else:
            rows = [r for v in d.values() if isinstance(v, dict)
                    for r in (v.get("rows") or [])]
        return {"data": rows, "count": len(rows)}
    p._response_phase = _rp
    p._fill_missing_periods = lambda resp, ep=None: resp

    async def _oee(resp, ep):
        return resp
    p._attach_real_oee = _oee
    req = {"user_input": "x", "context": context or {}, "_tool_plan": tool_plan}
    resp = asyncio.run(p._execute_single(req))
    return resp, data_notes.snapshot()["notes"]


def tp_of(frame, args, time_result=None):
    tp = {"kind": "data", "tool": "san_luong", "khung": frame, "args": args}
    if time_result is not None:
        tp["time_result"] = time_result
    return tp


resp, notes = run_planner(tp_of(S1_FRAME, dict(S1_PLAN["args"])), {"filters": {}}, list(S1_ROWS))
check("DUONG THAT S1 doi tuong la: dung 1 dong lech_doi_chieu", len(notes) == 1
      and "ZZ-999" in notes[0][0] and resp["count"] == 2, str(notes))

resp, notes = run_planner(tp_of(S2_FRAME, {"from": "2026-11-01", "to": "2026-11-20"},
                                time_result={"from": "2026-11-01", "to": "2026-12-31"}),
                          {"filters": {}}, list(S2_ROWS))
check("DUONG THAT S2 ky mo: dung 1 dong lech_doi_chieu", len(notes) == 1
      and "20/11" in notes[0][0], str(notes))

resp, notes = run_planner(tp_of(S3_FRAME, {}), {"filters": {"factoryCode": "FAC01"}},
                          list(S3_ROWS), context={"factoryCode": "FAC01"})
check("DUONG THAT S3 nha may: dung 1 dong lech_doi_chieu", len(notes) == 1
      and "TMS" in notes[0][0] and "DJVN" in notes[0][0], str(notes))

resp, notes = run_planner(tp_of(THIEU_FRAME, dict(THIEU_PLAN["args"])), {"filters": {}},
                          {"buoc1": {"rows": list(THIEU_ROWS), "plan": {}}})
check("DUONG THAT thieu may (data dang computed dict): dung 1 dong", len(notes) == 1
      and "EQ-03" in notes[0][0] and resp["count"] == 2, str(notes))

# ---- V3: the result must depend on execution_plan itself -----------------
# S2 mutation of V2: planner.py passing {} instead of execution_plan kept
# 38/38, because every real-path case above ran with {"filters": {}} or with
# filters equal to the session factory, so dropping the plan changed
# nothing. The pairs below share ONE tool_plan and differ ONLY in the
# execution_plan the decision phase returns (real shapes:
# decision_engine.py range_clamped / time_defaulted are dicts on the plan
# next to plan["filters"]), so each pair pins one plan -> reconcile link:
# range_clamped -> covered cat_pham_vi, time_defaulted -> covered
# mac_dinh_ky, and plan.filters (not the session) as the factory that ran.
S2_TP = tp_of(S2_FRAME, {"from": "2026-11-01", "to": "2026-11-20"},
              time_result={"from": "2026-11-01", "to": "2026-12-31"})
S2_FILTERS = {"from": "2026-11-01", "to": "2026-11-20"}

resp, notes = run_planner(S2_TP, {"filters": dict(S2_FILTERS),
                                  "range_clamped": {"requested_from": "2025-06-01",
                                                     "applied_from": "2026-11-01",
                                                     "months": 12}},
                          list(S2_ROWS))
check("DUONG THAT V3 1a range_clamped tren exec_plan: cat_pham_vi da noi, 0 dong lech",
      notes == [], str(notes))

resp, notes = run_planner(S2_TP, {"filters": dict(S2_FILTERS)}, list(S2_ROWS))
check("DUONG THAT V3 1a khong range_clamped: dung 1 dong lech ky mo",
      len(notes) == 1 and "20/11" in notes[0][0], str(notes))

resp, notes = run_planner(S2_TP, {"filters": dict(S2_FILTERS),
                                  "time_defaulted": {"from": "2026-11-01",
                                                      "to": "2026-11-20"}},
                          list(S2_ROWS))
check("DUONG THAT V3 1b time_defaulted tren exec_plan: mac_dinh_ky da noi, 0 dong lech",
      notes == [], str(notes))

resp, notes = run_planner(S2_TP, {"filters": {}}, list(S2_ROWS))
check("DUONG THAT V3 1b khong time_defaulted: dung 1 dong lech ky mo",
      len(notes) == 1 and "20/11" in notes[0][0], str(notes))

# Ticket factory = the session factory (TMS/FAC01); the tool plan carries
# no factory, so only exec_plan filters can move the executed factory.
V3_S3_FRAME = {"nha_may_nguyen_van": "nhà máy TMS"}
resp, notes = run_planner(tp_of(V3_S3_FRAME, {}),
                          {"filters": {"factoryCode": "DJVN1"}},
                          [{"factoryCode": "DJVN1", "qty": 5}],
                          context={"factoryCode": "FAC01"})
check("DUONG THAT V3 1c filters DJVN1 khac session FAC01: dung 1 dong lech nha may",
      len(notes) == 1 and "DJVN" in notes[0][0] and "TMS" in notes[0][0], str(notes))

resp, notes = run_planner(tp_of(V3_S3_FRAME, {}),
                          {"filters": {"factoryCode": "FAC01"}},
                          [{"factoryCode": "FAC01", "qty": 5}],
                          context={"factoryCode": "FAC01"})
check("DUONG THAT V3 1c filters FAC01 trung ticket/session: 0 dong lech",
      notes == [], str(notes))

# ---- V2 safety: a malformed inner shape must not break the answer --------
# khung doi_tuong as a bare scalar makes find_mismatches raise TypeError
# ('int' object is not iterable) on the unwrapped path; rows also carry
# non-dict items and the plan has no time_result at all.
LA_ROWS = [{"lineCode": "CA01", "qty": 5}, "dong la", 7, None, ["x"]]
try:
    resp, notes = run_planner(tp_of({"doi_tuong": 5}, {}), {"filters": {}}, list(LA_ROWS))
    _vo = False
except Exception:
    resp, notes, _vo = None, None, True
check("AN TOAN khung la dang + rows la + thieu time_result: khong vo, khong note, data nguyen",
      not _vo and notes == [] and resp["count"] == len(LA_ROWS), str(notes))

for _khung_la in ([1, 2], "khung la"):
    try:
        resp, notes = run_planner(tp_of(_khung_la, {}), {"filters": {}}, list(S1_ROWS))
        _vo = False
    except Exception:
        resp, notes, _vo = None, None, True
    check("AN TOAN khung=%s: khong vo, khong note" % type(_khung_la).__name__,
          not _vo and notes == [], str(notes))

print("TONG: %d kiem, %d sai" % (cases, fails))
print("DAT — 0 loi / %d ca" % cases if fails == 0 else "HONG — %d loi / %d ca" % (fails, cases))
sys.exit(1 if fails else 0)
