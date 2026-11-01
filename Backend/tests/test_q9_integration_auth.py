# -*- coding: utf-8 -*-
"""Q9: failed integration/auth turns leave the understanding score.

Classification reads only the structured ``error`` field of the stored
answer (see run_eval.integration_auth_reason). No real chat data is used
anywhere here: every turn id, question, and error list is synthetic.
Run: python tests/test_q9_integration_auth.py (from the Backend directory).
"""
import contextlib
import importlib.util
import io
import os
import sys
import tempfile

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
EVAL_DIR = os.path.join(BACKEND, "tests", "eval")
sys.path.insert(0, EVAL_DIR)
sys.path.insert(0, BACKEND)

import run_eval  # noqa: E402
from app.adapters import errors as ERR  # noqa: E402

fails = 0
cases = 0


def check(name, cond):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name)
    else:
        print("DUNG", name)


def turn(turn_id, ok, code=None, top_code=None, errors=None, chat_text=""):
    result = {"id": turn_id, "question": "synthetic question",
              "ok": ok, "errors": errors or [], "seconds": 0.1,
              "raw": {"error": code} if code is not None else {}}
    if top_code is not None:
        result["error"] = top_code
    if chat_text:
        result["raw"]["chat_text"] = chat_text
    return result


def failed(code):
    return turn("F", False, code=code, errors=["synthetic failure"])


# 1. Every integration/auth code classifies a failed turn, from raw.
for code in (ERR.MES_CAN_DANG_NHAP, ERR.MES_UNAUTHORIZED,
             ERR.MES_MISSING_ACCESS_TOKEN, ERR.NO_PERMISSION):
    check("1 raw code %s classifies failed turn" % code,
          run_eval.integration_auth_reason(failed(code)) == code)

# 2. The same codes classify when stored as the top-level error field.
for code in (ERR.MES_CAN_DANG_NHAP, ERR.MES_UNAUTHORIZED):
    check("2 top-level code %s classifies failed turn" % code,
          run_eval.integration_auth_reason(
              turn("F", False, top_code=code, errors=["synthetic failure"])) == code)

# 3. A passing turn never moves, even with an auth code stored.
check("3 passing turn with auth code stays in understanding",
      run_eval.integration_auth_reason(turn("P", True, code=ERR.MES_CAN_DANG_NHAP)) is None)

# 4. Unknown, transport, or missing codes stay in the understanding score.
for code in ("internal_error", ERR.MES_HTTP_ERROR, ERR.MES_UNREACHABLE,
             ERR.MES_CHUA_CO_API, None, ""):
    check("4 code %r stays in understanding" % (code,),
          run_eval.integration_auth_reason(failed(code)) is None)

# 5. No text sniffing: the code in chat text alone does not classify.
check("5 auth code only in chat text does not classify",
      run_eval.integration_auth_reason(
          turn("F", False, code="internal_error", errors=["synthetic failure"],
               chat_text="mes_login_required mentioned here")) is None)

# 6. Non-dict and field-less results do not classify.
check("6 non-dict result does not classify", run_eval.integration_auth_reason(None) is None)
check("6 field-less failed turn does not classify",
      run_eval.integration_auth_reason({"id": "F", "ok": False, "errors": ["x"]}) is None)

# 7. L0-shaped synthetic report: 115 turns, 64 passes, 4 auth failures.
results = [turn("PASS-%02d" % i, True) for i in range(64)]
results += [turn("AUTH-%d" % i, False, code=ERR.MES_CAN_DANG_NHAP,
                 errors=["synthetic failure"]) for i in range(4)]
results += [turn("FAIL-%02d" % i, False, errors=["synthetic failure"]) for i in range(47)]
summary = run_eval.summarize_scores(results)
check("7 legacy score is 64/115 = 55.7",
      (summary["legacy_passed"], summary["legacy_total"], round(summary["legacy_score"], 1)) == (64, 115, 55.7))
check("7 understanding score is 64/111 = 57.7",
      (summary["understanding_passed"], summary["understanding_total"],
       round(summary["understanding_score"], 1)) == (64, 111, 57.7))
check("7 integration section lists the 4 auth turns in order",
      summary["integration_auth"] == [{"id": "AUTH-%d" % i, "reason": ERR.MES_CAN_DANG_NHAP}
                                     for i in range(4)])
check("7 buckets partition all 115 turns",
      summary["understanding_total"] + len(summary["integration_auth"]) + summary["unscored"] == 115)

# 8. Unscored turns stay unscored unless they are auth failures.
results = [turn("P1", True), turn("P2", True),
           turn("AUTH", False, code=ERR.MES_CAN_DANG_NHAP, errors=["synthetic failure"]),
           turn("FAIL", False, errors=["synthetic failure"]),
           turn("UN", False, errors=[run_eval.UNSCORED_TAG + " synthetic"]),
           turn("AUTH-UN", False, code=ERR.MES_CAN_DANG_NHAP,
                errors=[run_eval.UNSCORED_TAG + " synthetic"])]
summary = run_eval.summarize_scores(results)
check("8 auth turns (including unscored one) are listed, unscored is 1",
      len(summary["integration_auth"]) == 2 and summary["unscored"] == 1)
check("8 understanding total is 3 and buckets partition 6 turns",
      summary["understanding_total"] == 3
      and summary["understanding_total"] + len(summary["integration_auth"]) + summary["unscored"] == 6)

# 9. The report prints both scores, lists the section, and returns the
#    understanding score; the md/json reports carry the same numbers.
TMP = tempfile.mkdtemp()
_orig_report_dir = run_eval.REPORT_DIR
try:
    run_eval.REPORT_DIR = TMP
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        returned = run_eval._report("Q9TEST", "test://q9", results[:4], [])
    out = buf.getvalue()
    check("9 _report returns the understanding score",
          abs(returned - run_eval.summarize_scores(results[:4])["understanding_score"]) < 1e-9)
    check("9 stdout prints legacy, understanding, and section lines",
          "DIEM:" in out and "UNDERSTANDING:" in out and "INTEGRATION_AUTH:" in out
          and "AUTH=%s" % ERR.MES_CAN_DANG_NHAP in out)
    md_text = open(os.path.join(TMP, "eval_Q9TEST.md"), encoding="utf-8").read()
    check("9 md report has understanding line and section flag",
          "Understanding:" in md_text and "integration_auth: %s" % ERR.MES_CAN_DANG_NHAP in md_text)
    import json as _json
    rep = _json.load(open(os.path.join(TMP, "eval_Q9TEST.json"), encoding="utf-8"))
    check("9 json report has understanding keys and section list",
          rep["understanding_total"] == 3 and rep["integration_auth"] == [{"id": "AUTH", "reason": ERR.MES_CAN_DANG_NHAP}])
finally:
    run_eval.REPORT_DIR = _orig_report_dir
    import shutil as _shutil
    _shutil.rmtree(TMP, ignore_errors=True)

# 10. The separate gate only fails when the count rises above prod.
check("10 gate: equal to prod passes", run_eval.integration_gate_ok(4, 4))
check("10 gate: above prod fails", not run_eval.integration_gate_ok(5, 4))
check("10 gate: below prod passes", run_eval.integration_gate_ok(3, 4))
check("10 gate: no baseline stays open", run_eval.integration_gate_ok(99, None))

# 11. Mutations: each one must turn at least one core check red.
def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def core_failures(mod):
    bad = 0
    if mod.integration_auth_reason(turn("AUTH-2", False, code=ERR.MES_CAN_DANG_NHAP,
                                        errors=["synthetic failure"])) != ERR.MES_CAN_DANG_NHAP:
        bad += 1
    s115 = mod.summarize_scores(
        [turn("PASS-%02d" % i, True) for i in range(64)]
        + [turn("AUTH-%d" % i, False, code=ERR.MES_CAN_DANG_NHAP, errors=["synthetic failure"]) for i in range(4)]
        + [turn("FAIL-%02d" % i, False, errors=["synthetic failure"]) for i in range(47)])
    if s115["understanding_total"] != 111 or round(s115["understanding_score"], 1) != 57.7:
        bad += 1
    if mod.integration_gate_ok(5, 4):
        bad += 1
    return bad


check("11 original module passes all core checks", core_failures(run_eval) == 0)
SRC = open(os.path.join(EVAL_DIR, "run_eval.py"), encoding="utf-8").read()
MUTATIONS = [
    ("11a hard-coded id list", "    return code if code in INTEGRATION_AUTH_ERRORS else None",
     "    return code if result.get(\"id\") in (\"AUTH-1\",) else None"),
    ("11b auth failures merged back into understanding", "    understanding = [r for r in legacy if id(r) not in auth_ids]",
     "    understanding = list(legacy)"),
    ("11c separate gate dropped", "    return prod_count is None or count <= prod_count",
     "    return True"),
]
TMP2 = tempfile.mkdtemp()
try:
    for label, old, new in MUTATIONS:
        assert old in SRC, label
        path = os.path.join(TMP2, "mut_run_eval.py")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(SRC.replace(old, new, 1))
        mod = load_module(path, "mut_run_eval")
        check(label + " turns a core check red", core_failures(mod) > 0)
finally:
    import shutil as _shutil2
    _shutil2.rmtree(TMP2, ignore_errors=True)

print("%d/%d cases passed" % (cases - fails, cases))
print("DAT — %d loi / %d ca" % (fails, cases) if not fails else "CO LOI — %d loi / %d ca" % (fails, cases))
sys.exit(1 if fails else 0)
