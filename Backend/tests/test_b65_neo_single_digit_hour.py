# -*- coding: utf-8 -*-
"""B65-KO-BUOI (GS E394 option A): a one-digit hour anchors only inside a
real hour-range token '<n>-<m>' in the question.

`hieu_cau._neo` used to reject every value shorter than _CUM_TOI_THIEU=2,
so the hour marks '7', '9', '1', '3' of '7-9 오늘 오후', '1-3 시간 오늘 오전'
could never anchor: _kiem_thoi_gian dropped the whole frame and the turn
asked back. A one-digit hour now anchors when it is exactly one endpoint
of a range token really present in the question, at that digit's own
position. Every other lone digit ('7 cai', 'line 3', '3') stays rejected.

0 LLM / 0 MES: planner-only imports. Run: python3 tests/test_b65_neo_single_digit_hour.py
"""
# V2 (GS E394 vong sua): two refusals — a PM/evening marker anywhere, or a
# duration unit right after the range, leaves the digit unanchored (ask back).
# Units/markers come from config/thoi_gian_ghep.yaml, never from this file.
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)

from app.planner import hieu_cau as H  # noqa: E402

MUT_ONLY = os.environ.get("NEO1_CON") == "1"

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def _frame(nv, a, b):
    # No top-level 'vi_tri': ontology trong_ngay has none (only
    # bat_dau / ket_thuc / ngay); an extra key drops the frame.
    return {"kieu": "trong_ngay", "nguyen_van": nv, "ngay": {"vi_tri": "nay"},
            "bat_dau": "gio", "gio_bat_dau_nguyen_van": a,
            "ket_thuc": "gio", "gio_ket_thuc_nguyen_van": b}


# (question, frame nguyen_van, start mark, end mark). V2 splits the 13
# B65 cases: 9 still anchor (morning + the two-digit 10-11 ranges, whose
# marks anchor as substrings outside _neo_gio_mot_chu_so) and 8 refuse
# (PM/evening marker anywhere, or a duration unit after the range).
# Four new AM cases (en am, vi sang, ko hour marker, en am 1-3) anchor.
NEO_CASES = []
for _rng in ("7-9", "1-3", "10-11"):
    _nv = "%s 오늘 오전" % _rng
    NEO_CASES.append((_nv + " 생산량 얼마야", _nv, _rng.split("-")[0], _rng.split("-")[1]))
for _part in ("오후", "저녁"):
    _nv = "10-11 오늘 %s" % _part
    NEO_CASES.append((_nv + " 생산량 얼마야", _nv, "10", "11"))
NEO_CASES.append(("production 7-9 am today, how much", "7-9 am today", "7", "9"))
NEO_CASES.append(("sản lượng 7-9h sáng nay bao nhiêu", "7-9h sáng nay", "7", "9h"))
NEO_CASES.append(("7-9시 오늘 오전 생산량 얼마야", "7-9시 오늘 오전", "7", "9"))
NEO_CASES.append(("production 1-3 am today, how much", "1-3 am today", "1", "3"))

NO_NEO_CASES = []
for _rng in ("7-9", "1-3"):
    for _part in ("오후", "저녁"):
        _nv = "%s 오늘 %s" % (_rng, _part)
        NO_NEO_CASES.append((_nv + " 생산량 얼마야", _nv, _rng.split("-")[0], _rng.split("-")[1]))
NO_NEO_CASES.append(("1-3 분 오늘 오후 생산량 얼마야", "1-3 분 오늘 오후", "1", "3"))
NO_NEO_CASES.append(("1-3 시간 오늘 오전 생산량 얼마야", "1-3 시간 오늘 오전", "1", "3"))
NO_NEO_CASES.append(("sản lượng 7-9h chiều nay bao nhiêu", "7-9h chiều nay", "7", "9h"))
NO_NEO_CASES.append(("production 7-9 pm today, how much", "7-9 pm today", "7", "9"))

for q, nv, a, b in NEO_CASES:
    c = H._chuan(q)
    cb = H._bo_dau(c)
    rng = nv.split()[0]
    tok = c.index(rng)
    span_a = (tok, tok + len(a))
    span_b = (tok + len(a) + 1, tok + len(a) + 1 + len(b))
    na = H._neo(a, c, cb)
    nb = H._neo(b, c, cb)
    check("neo start %s in %s" % (a, q), na is not None and na.nv == a and span_a in na.vi_tri, na)
    check("neo end %s in %s" % (b, q), nb is not None and nb.nv == b and span_b in nb.vi_tri, nb)
    fr = H.kiem_khung_thoi_gian(_frame(nv, a, b), q)
    check("frame keeps hours %s in %s" % (rng, q),
          fr.get("kieu") == "trong_ngay" and fr.get("gio_bat_dau_nguyen_van") == a
          and fr.get("gio_ket_thuc_nguyen_van") == b, fr)

for q, nv, a, b in NO_NEO_CASES:
    c = H._chuan(q)
    cb = H._bo_dau(c)
    check("neo refuses start %s in %s" % (a, q), H._neo(a, c, cb) is None, H._neo(a, c, cb))
    if len(b) == 1:
        check("neo refuses end %s in %s" % (b, q), H._neo(b, c, cb) is None, H._neo(b, c, cb))
    fr = H.kiem_khung_thoi_gian(_frame(nv, a, b), q)
    check("frame refuses hours in %s" % q, fr.get("kieu") == "khong_ro", fr)

# The '9' of a suffixed end mark ('7-9h') anchors on its own too.
_q = "sản lượng 7-9h sáng nay bao nhiêu"
_c = H._chuan(_q)
_n9 = H._neo("9", _c, H._bo_dau(_c))
check("neo bare 9 in 7-9h", _n9 is not None and _n9.nv == "9" and (12, 13) in _n9.vi_tri, _n9)

# Lone digits outside a range token stay rejected (frame drops as well).
for val, q in (("7", "7 cai Plasma hom nay san luong bao nhieu"),
               ("3", "line 3 hom nay san luong bao nhieu"),
               ("3", "3"),
               ("1", "san luong 1-31/08/2026"),
               ("9", "9-7 오늘 오후 생산량 얼마야")):
    _c = H._chuan(q)
    check("neo rejects lone %s in %s" % (val, q), H._neo(val, _c, H._bo_dau(_c)) is None,
          H._neo(val, _c, H._bo_dau(_c)))
check("frame drops lone-digit marks",
      H.kiem_khung_thoi_gian(_frame("7 cai Plasma", "7", "8"),
                             "7 cai Plasma hom nay san luong bao nhieu") == {"kieu": "khong_ro"},
      H.kiem_khung_thoi_gian(_frame("7 cai Plasma", "7", "8"),
                             "7 cai Plasma hom nay san luong bao nhieu"))

# Mutations (copy-tree, like test_b98_tester.py T9): dropping any one
# guard must turn this file HONG.
def _mutation_hong(old, new, label):
    tmp = tempfile.mkdtemp(prefix="neo1_")
    try:
        ban = os.path.join(tmp, "Backend")
        shutil.copytree(BACKEND, ban, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".venv"))
        p = os.path.join(ban, "app", "planner", "hieu_cau.py")
        src = open(p, encoding="utf-8").read()
        if old not in src:
            check("mutation applies (%s)" % label, False, "pattern not found")
            return
        open(p, "w", encoding="utf-8").write(src.replace(old, new))
        env = dict(os.environ, NEO1_CON="1", PYTHONDONTWRITEBYTECODE="1")
        r = subprocess.run([sys.executable, os.path.join(ban, "tests", "test_b65_neo_single_digit_hour.py")],
                           cwd=ban, env=env, capture_output=True, text=True, timeout=600)
        last = (r.stdout.strip().splitlines() or [""])[-1]
        check("mutation (%s) -> copy HONG" % label,
              r.returncode != 0 and last.startswith("HONG"),
              (r.returncode, last, r.stdout[-400:], r.stderr[-400:]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if not MUT_ONLY:
    _mutation_hong("return _neo_gio_mot_chu_so(g, cau_chuan, cau_bo_dau)", "return None",
                   "drop range-token condition")
    _mutation_hong("_co_dau_buoi_pm(cau_chuan, cau_bo_dau, pm)", "False",
                   "drop PM refusal (a)")
    _mutation_hong("_sau_khoang_la_thoi_luong(cau, m.end(), duration)", "False",
                   "drop duration refusal (b)")

print(("DAT" if fails == 0 else "HONG") + " - %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
