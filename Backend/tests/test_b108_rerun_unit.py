# -*- coding: utf-8 -*-
"""MUSE-B108 unit tests: rerun pure module (no /analyze, no MES).

Expectations are hand-written from the assignment, never copied from product
tables or regexes. Dates are fixed so period cases are deterministic.
"""
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.dw import gio_vn
from app.planner import rerun as rr

fails = []
total = 0


def chk(name, got, want):
    global total
    total += 1
    if got != want:
        fails.append(name)
        print("SAI %s: got=%r want=%r" % (name, got, want))


NOW = datetime(2026, 8, 15, 12, 0, tzinfo=gio_vn.VN)
OLD = "2020-01-01T00:00:00+07:00"

# record / expiry / target
entry = rr.record("san luong line BA01 thang 8/2026", NOW)
chk("record-question", entry["question"], "san luong line BA01 thang 8/2026")
chk("record-time", entry["recorded_at"], NOW.isoformat())
chk("target-from-previous-question", rr.target_question({"previous_question": entry}, None, NOW),
    "san luong line BA01 thang 8/2026")
chk("target-expired", rr.target_question({"previous_question": {"question": "x", "recorded_at": OLD}}, None, NOW), None)
chk("target-malformed", rr.target_question({"previous_question": {"question": "", "recorded_at": NOW.isoformat()}}, None, NOW), None)
chk("target-pending-first", rr.target_question(
    {"previous_question": entry},
    {"cau_goc": "cau cho", "luc": NOW.isoformat()}, NOW), "cau cho")
chk("target-pending-expired-falls-back-to-previous", rr.target_question(
    {"previous_question": entry}, {"cau_goc": "cau cho", "luc": OLD}, NOW),
    "san luong line BA01 thang 8/2026")

# retry closed set
for t in ["thử lại", "Thử lại đi", "  làm lại  ", "try again", "TRY AGAIN", "retry", "다시 해줘", "다시 해주세요",
          # E137-B: polite wrap is now a retry (was not a retry before E137-B)
          "thử lại nhé", "retry please"]:
    chk("rerun-%s" % t, rr.is_rerun(t), True)
for t in ["", "thử lại câu kia", "thử lại cho tôi câu trước", "cảm ơn"]:
    chk("not-rerun-%s" % t, rr.is_rerun(t), False)

# corrections (today = 2026-08-15, so "thang 9" = 2026-09)
Q = "sản lượng line BA01 tháng 8/2026 của TMS"
chk("correct-factory", rr.correct_question(Q, "ý tôi là DJVN", NOW),
    "sản lượng line BA01 tháng 8/2026 của DJVN")
chk("correct-period", rr.correct_question(Q, "không, tháng 9", NOW),
    "sản lượng line BA01 tháng 9 của TMS")
chk("correct-line", rr.correct_question(Q, "I meant line BA02", NOW),
    "sản lượng line BA02 tháng 8/2026 của TMS")
chk("correct-factory-when-previous-has-none", rr.correct_question(
    "sản lượng line BA01 tháng 8/2026", "ý tôi là DJVN", NOW),
    "sản lượng line BA01 tháng 8/2026 DJVN")
chk("correct-vague", rr.correct_question(Q, "không phải", NOW), None)
chk("correct-multiple-factories", rr.correct_question(Q, "DJVN và TMS", NOW), None)
chk("correct-no-change", rr.correct_question(Q, "ý tôi là TMS", NOW), None)
chk("correct-rerun-phrase", rr.correct_question(Q, "thử lại", NOW), None)
chk("correct-full-question", rr.correct_question(Q, "sản lượng line BA01 tháng 8/2026", NOW), None)

# English-name ratchet (MUSE-B108 round 3): every identifier this patch adds
# must be English. The shared-reader names below pre-date B108 (rerun.py only
# reads them) and are therefore allowed; string literals are not identifiers,
# so user phrases and pre-existing catalogue keys do not trip this check.
import ast as _ast
import re as _re
_FORBIDDEN = ("thu_lai", "cau_truoc", "het_han", "sua_cau", "ghi", "moc_", "nha_may", "chuan", "ngay_", "luc", "cau", "sua", "cho")
_ALLOWED = {"nha_may_trong_cau", "ten_nha_may_go", "hieu_thoi_gian", "_ma_line_trong_cau", "_ma_line_chu_va_so", "tat_ca"}
_root = Path(__file__).resolve().parents[1]
_tree = _ast.parse((_root / "app" / "planner" / "rerun.py").read_text(encoding="utf-8"))
_names = set()
for _node in _ast.walk(_tree):
    if isinstance(_node, (_ast.FunctionDef, _ast.AsyncFunctionDef, _ast.ClassDef)):
        _names.add(_node.name)
    elif isinstance(_node, _ast.arg):
        _names.add(_node.arg)
    elif isinstance(_node, _ast.Name):
        _names.add(_node.id)
    elif isinstance(_node, _ast.Attribute):
        _names.add(_node.attr)
    elif isinstance(_node, _ast.alias):
        _names.add(_node.asname or _node.name)
_bad = sorted(n for n in _names - _ALLOWED if any(w in n for w in _FORBIDDEN))
chk("ratchet-rerun-identifiers-english", _bad, [])
_yaml_keys = [m.group(1) for line in (_root / "app" / "config" / "rerun.yaml").read_text(encoding="utf-8").splitlines() for m in [_re.match(r"^([A-Za-z_][A-Za-z0-9_]*):", line)] if m]
chk("ratchet-rerun-yaml-keys", _yaml_keys, ["expiry_minutes", "phrases", "polite_prefixes", "polite_suffixes", "fuzzy_ratio_threshold"])
for _rel in ("app/app.py", "app/planner/context_manager.py", "app/ai/khung_tra_loi.py"):
    _text = (_root / _rel).read_text(encoding="utf-8")
    _found = [w for w in ("thu_lai", "cau_truoc", "thu_lai_chay_lai") if w in _text]
    chk("ratchet-no-old-names-" + _rel, _found, [])
_onto = (_root / "app" / "config" / "ontology.yaml").read_text(encoding="utf-8")
chk("ratchet-ontology-rerun-key", [] if ("rerun_previous:" in _onto and "thu_lai_chay_lai" not in _onto) else ["ontology-key"], [])

print("DAT — 0 loi / %d ca" % total if not fails else "CO LOI — %d loi / %d ca" % (len(fails), total))
sys.exit(1 if fails else 0)