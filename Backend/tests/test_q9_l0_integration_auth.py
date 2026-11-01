# -*- coding: utf-8 -*-
"""Q9 round 2: the L0 report splits integration/auth turns out.

The report under test is hoi_quy_chat_that.bao_cao_that, driven by the
synthetic fixture tests/fixtures/l0_synthetic.yaml. No real chat data
is used anywhere here. Run: python tests/test_q9_l0_integration_auth.py
(from the Backend directory).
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

import hoi_quy_chat_that as hq  # noqa: E402
import integration_auth as ia  # noqa: E402
from app.adapters import errors as ERR  # noqa: E402

fails = 0
cases = 0
FIXTURE = os.path.join(TESTS_DIR, "fixtures", "l0_synthetic.yaml")


def check(name, cond):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name)
    else:
        print("DUNG", name)


def report(luot):
    lines = []
    tong = hq.bao_cao_that(luot, ra=lines.append)
    return "\n".join(lines), tong


# 1. Synthetic fixture: legacy 4/9, understanding 4/7, section of 2.
text, tong = report(hq.doc_fixture(FIXTURE))
check("1 legacy manual score is 4/9", (tong["legacy_tay_dung"], tong["legacy_tay_total"]) == (4, 9))
check("1 legacy auto score is 4/9", (tong["legacy_auto_passed"], tong["legacy_auto_total"]) == (4, 9))
check("1 understanding manual score is 4/7",
      (tong["understanding_tay_dung"], tong["understanding_tay_total"]) == (4, 7))
check("1 understanding auto score is 4/7",
      (tong["understanding_auto_passed"], tong["understanding_auto_total"]) == (4, 7))
check("1 section lists exactly the 2 failed auth turns in order",
      tong["integration_auth"] == [{"id": "SYN-AUTH-SAI-1", "reason": ERR.MES_CAN_DANG_NHAP},
                                   {"id": "SYN-AUTH-SAI-2", "reason": ERR.MES_UNAUTHORIZED}])
check("1 section and understanding partition all 9 turns",
      tong["understanding_auto_total"] + tong["integration_auth_count"] == 9)

# 2. The printed report carries old and new scores for both measures.
check("2 report prints legacy manual line", "TAY DUNG / (day_du - CHUA_RO) : 4/9" in text)
check("2 report prints legacy auto line", "TU DONG dat, toan bo        : 4/9" in text)
check("2 report prints new manual line", "TAY DUNG / (day_du - CHUA_RO) (moi) : 4/7" in text)
check("2 report prints new auto line", "TU DONG dat, toan bo (moi)        : 4/7" in text)
check("2 report prints section with ids and codes",
      "INTEGRATION_AUTH = 2: SYN-AUTH-SAI-1=mes_login_required, SYN-AUTH-SAI-2=mes_unauthorized" in text)
check("2 BASELINE keeps the old line", "dung_tay (day_du, bo CHUA_RO): 4/9" in text)
check("2 BASELINE carries the new comprehension line",
      "dung_tay_hieu_cau (day_du, bo CHUA_RO) : 4/7" in text)
check("2 BASELINE carries the section count line", "integration_auth = 2" in text)

# 3. Passing, unknown-code, and no-code turns stay in understanding.
ids_in_section = {e["id"] for e in tong["integration_auth"]}
check("3 DUNG turn with auth code stays", "SYN-AUTH-DUNG" not in ids_in_section)
check("3 SAI turn with unknown code stays", "SYN-UNKNOWN-SAI" not in ids_in_section)
check("3 SAI turn without code stays", "SYN-NOCODE-SAI" not in ids_in_section)

# 4. Pre-scored (--chay) turns classify from _cham, not the old verdict.
def cham_turn(turn_id, passed, code=None):
    that = {"loai": "chat", "tra_loi": "synthetic answer"}
    if code is not None:
        that["error_code"] = code
    return {"id": turn_id, "cau": "synthetic question", "cham": "day_du", "that": that, "_cham": (passed, [])}


_, tong2 = report([cham_turn("A", False, ERR.MES_CAN_DANG_NHAP),
                    cham_turn("B", True, ERR.MES_CAN_DANG_NHAP),
                    cham_turn("C", False, "internal_error")])
check("4 pre-scored failed auth turn is in the section",
      tong2["integration_auth"] == [{"id": "A", "reason": ERR.MES_CAN_DANG_NHAP}])
check("4 pre-scored understanding auto is 1/2",
      (tong2["understanding_auto_passed"], tong2["understanding_auto_total"]) == (1, 2))

# 5. --chay mapping reads the structured error field, never chat text.
resp = {"error": ERR.MES_CAN_DANG_NHAP, "chat_text": "synthetic answer",
        "intent": {"source": "data"}, "decision": {"mode": "data", "entity": None}}
check("5 phan_hoi_sang_that copies the structured error field",
      hq.phan_hoi_sang_that(resp)["error_code"] == ERR.MES_CAN_DANG_NHAP)
resp_text_only = {"chat_text": "mes_login_required mentioned here",
                   "intent": {"source": "data"}, "decision": {"mode": "data", "entity": None}}
check("5 code only in chat text does not become error_code",
      hq.phan_hoi_sang_that(resp_text_only)["error_code"] is None)
check("5 non-string error field does not become error_code",
      hq.phan_hoi_sang_that(dict(resp, error=123))["error_code"] is None)

# 6. The separate gate on the L0 count.
check("6 gate: equal to prod passes", ia.integration_gate_ok(2, 2))
check("6 gate: above prod fails", not ia.integration_gate_ok(3, 2))
check("6 gate: below prod passes", ia.integration_gate_ok(1, 2))

# 7. The three required mutations must all turn red on the L0 path.
def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def l0_core_failures(mod):
    lines = []
    try:
        t = mod.bao_cao_that(mod.doc_fixture(FIXTURE), ra=lines.append)
    except Exception:
        return 1
    bad = 0
    if t["integration_auth_count"] != 2:
        bad += 1
    if t["understanding_tay_total"] != 7 or t["understanding_auto_total"] != 7:
        bad += 1
    return bad


HQ_SRC = open(os.path.join(TESTS_DIR, "hoi_quy_chat_that.py"), encoding="utf-8").read()
HQ_MUTATIONS = [
    ("7a hard-coded id list", "reason = integration_auth.l0_integration_auth_reason(l, auto_pass=dat)",
     "reason = integration_auth.l0_integration_auth_reason(l, auto_pass=dat) if l[\"id\"] == \"SYN-AUTH-SAI-1\" else None"),
    ("7b auth failures merged back into understanding", "non_auth = [r for r in dong if id(r[0]) not in auth_obj]",
     "non_auth = list(dong)"),
]
TMP3 = tempfile.mkdtemp()
try:
    check("7 original L0 module passes all core checks", l0_core_failures(hq) == 0)
    for label, old, new in HQ_MUTATIONS:
        assert old in HQ_SRC, label
        path = os.path.join(TMP3, "mut_hoi_quy_chat_that.py")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(HQ_SRC.replace(old, new, 1))
        mod = load_module(path, "mut_hoi_quy_chat_that")
        check(label + " turns a core check red", l0_core_failures(mod) > 0)
    IA_SRC = open(os.path.join(TESTS_DIR, "integration_auth.py"), encoding="utf-8").read()
    old_gate = "    return prod_count is None or count <= prod_count"
    assert old_gate in IA_SRC, "7c gate"
    path = os.path.join(TMP3, "mut_integration_auth_gate.py")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(IA_SRC.replace(old_gate, "    return True", 1))
    mod_gate = load_module(path, "mut_integration_auth_gate")
    check("7c separate gate dropped turns a core check red", mod_gate.integration_gate_ok(3, 2))
finally:
    import shutil as _shutil
    _shutil.rmtree(TMP3, ignore_errors=True)

print("%d/%d cases passed" % (cases - fails, cases))
print("DAT \u2014 %d loi / %d ca" % (fails, cases) if not fails else "CO LOI \u2014 %d loi / %d ca" % (fails, cases))
sys.exit(1 if fails else 0)

