# -*- coding: utf-8 -*-
"""Q9: failed integration/auth turns leave the understanding score.

Classification is tested through the shared module integration_auth
(run_eval.py itself is untouched by Q9 round 2). No real chat data is
used anywhere here: every turn id, question, and error list is synthetic.
Run: python tests/test_q9_integration_auth.py (from the Backend directory).
"""
import importlib.util
import io
import os
import sys
import tempfile

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TESTS_DIR)
sys.path.insert(0, BACKEND)

import integration_auth as ia  # noqa: E402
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
          ia.integration_auth_reason(failed(code)) == code)

# 2. The same codes classify when stored as the top-level error field.
for code in (ERR.MES_CAN_DANG_NHAP, ERR.MES_UNAUTHORIZED):
    check("2 top-level code %s classifies failed turn" % code,
          ia.integration_auth_reason(
              turn("F", False, top_code=code, errors=["synthetic failure"])) == code)

# 3. A passing turn never moves, even with an auth code stored.
check("3 passing turn with auth code stays in understanding",
      ia.integration_auth_reason(turn("P", True, code=ERR.MES_CAN_DANG_NHAP)) is None)

# 4. Unknown, transport, or missing codes stay in the understanding score.
for code in ("internal_error", ERR.MES_HTTP_ERROR, ERR.MES_UNREACHABLE,
             ERR.MES_CHUA_CO_API, None, ""):
    check("4 code %r stays in understanding" % (code,),
          ia.integration_auth_reason(failed(code)) is None)

# 5. No text sniffing: the code in chat text alone does not classify.
check("5 auth code only in chat text does not classify",
      ia.integration_auth_reason(
          turn("F", False, code="internal_error", errors=["synthetic failure"],
               chat_text="mes_login_required mentioned here")) is None)

# 6. Non-dict and field-less results do not classify.
check("6 non-dict result does not classify", ia.integration_auth_reason(None) is None)
check("6 field-less failed turn does not classify",
      ia.integration_auth_reason({"id": "F", "ok": False, "errors": ["x"]}) is None)

# 7. L0-shaped classification: code lives in that.error_code.
def l0_turn(turn_id, verdict, code=None):
    that = {"loai": "chat", "tra_loi": "synthetic answer"}
    if code is not None:
        that["error_code"] = code
    return {"id": turn_id, "ket_qua_that": verdict, "that": that}


check("7 L0 SAI turn with auth code classifies",
      ia.l0_integration_auth_reason(l0_turn("OTHER", "SAI", ERR.MES_CAN_DANG_NHAP)) == ERR.MES_CAN_DANG_NHAP)
check("7 L0 DUNG turn with auth code stays",
      ia.l0_integration_auth_reason(l0_turn("OTHER", "DUNG", ERR.MES_CAN_DANG_NHAP)) is None)
check("7 L0 SAI turn with unknown code stays",
      ia.l0_integration_auth_reason(l0_turn("OTHER", "SAI", "internal_error")) is None)
check("7 L0 SAI turn without code stays",
      ia.l0_integration_auth_reason(l0_turn("OTHER", "SAI")) is None)
check("7 L0 pre-scored failed turn classifies",
      ia.l0_integration_auth_reason({"id": "X", "_cham": (False, []),
                                     "that": {"error_code": ERR.MES_UNAUTHORIZED}}) == ERR.MES_UNAUTHORIZED)
check("7 L0 pre-scored passed turn stays",
      ia.l0_integration_auth_reason({"id": "X", "_cham": (True, []),
                                     "that": {"error_code": ERR.MES_UNAUTHORIZED}}) is None)

# 8. The separate gate only fails when the count rises above prod.
check("8 gate: equal to prod passes", ia.integration_gate_ok(4, 4))
check("8 gate: above prod fails", not ia.integration_gate_ok(5, 4))
check("8 gate: below prod passes", ia.integration_gate_ok(3, 4))
check("8 gate: no baseline stays open", ia.integration_gate_ok(99, None))

# 9. Section listing format.
check("9 format lists id=reason pairs",
      ia.format_integration_auth([{"id": "A", "reason": ERR.MES_CAN_DANG_NHAP}]) == "A=%s" % ERR.MES_CAN_DANG_NHAP)
check("9 format of empty section is none", ia.format_integration_auth([]) == "none")

# 10. Mutations: each one must turn at least one core check red.
def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def core_failures(mod):
    bad = 0
    try:
        if mod.integration_auth_reason(failed(ERR.MES_CAN_DANG_NHAP)) != ERR.MES_CAN_DANG_NHAP:
            bad += 1
    except Exception:
        bad += 1
    try:
        if mod.integration_auth_reason(failed(ERR.MES_UNAUTHORIZED)) != ERR.MES_UNAUTHORIZED:
            bad += 1
    except Exception:
        bad += 1
    try:
        if mod.l0_integration_auth_reason(l0_turn("OTHER", "SAI", ERR.MES_CAN_DANG_NHAP)) != ERR.MES_CAN_DANG_NHAP:
            bad += 1
    except Exception:
        bad += 1
    try:
        if mod.integration_gate_ok(5, 4):
            bad += 1
    except Exception:
        bad += 1
    return bad


check("10 original module passes all core checks", core_failures(ia) == 0)
SRC = open(os.path.join(TESTS_DIR, "integration_auth.py"), encoding="utf-8").read()
MUTATIONS = [
    ("10a hard-coded id list", "    return code if failed else None",
     "    return code if turn.get(\"id\") == \"SYN-AUTH-SAI-1\" else None"),
    ("10b separate gate dropped", "    return prod_count is None or count <= prod_count",
     "    return True"),
    ("10c auth code removed from the set", "    ERR.MES_UNAUTHORIZED,\n", ""),
]
TMP2 = tempfile.mkdtemp()
try:
    for label, old, new in MUTATIONS:
        assert old in SRC, label
        path = os.path.join(TMP2, "mut_integration_auth.py")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(SRC.replace(old, new, 1))
        mod = load_module(path, "mut_integration_auth")
        check(label + " turns a core check red", core_failures(mod) > 0)
finally:
    import shutil as _shutil
    _shutil.rmtree(TMP2, ignore_errors=True)

print("%d/%d cases passed" % (cases - fails, cases))
print("DAT \u2014 %d loi / %d ca" % (fails, cases) if not fails else "CO LOI \u2014 %d loi / %d ca" % (fails, cases))
sys.exit(1 if fails else 0)

