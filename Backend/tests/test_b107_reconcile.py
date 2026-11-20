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

print("TONG: %d kiem, %d sai" % (cases, fails))
print("DAT — 0 loi / %d ca" % cases if fails == 0 else "HONG — %d loi / %d ca" % (fails, cases))
sys.exit(1 if fails else 0)
