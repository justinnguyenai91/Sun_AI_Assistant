"""KHOAN-PHAMVI-PHRASE-V1 (M2): an LLM scope value written as a phrase resolves to its code.

(A) gia_tri is a phrase of its OWN key (ontology pham_vi.<key>.phrases) -> the code of that phrase,
    then the existing checks still apply (tool, nguyen_van substring, _so_khop).
(B) gia_tri is neither a code nor a phrase of its own key -> dropped, plus a warning on the planner
    warning channel (data_notes, rendered in the answer; the data_warnings field itself only carries
    truncated pages, app.py:6381).
(C) ca keeps its own branch: derived from nguyen_van, unaffected.
(D) a key without phrases drops the same way as (B).

Phrases used below are the real ontology phrases of loai_nhap (mua / san_xuat). Bare "sản xuất" is NOT
an ontology phrase (only "nhập sản xuất" is), so it is dropped with a warning, not resolved.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app.adapters import data_notes  # noqa: E402
from app.planner import hieu_cau  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

errors = []
total = 0


def check(name, ok):
    global total
    total += 1
    if not ok:
        errors.append(name)
        print("SAI:", name)


def frame(question, tool="nhap_kho", pham_vi=None, chua_hieu=None):
    obj = {"kind": "data", "tool": tool, "args": {}, "missing": [],
           "khung": {"loai_cau": "data", "chu_the": "he_thong", "pham_vi": pham_vi or {},
                     "chua_hieu": chua_hieu or [], "tham_chieu_cau_truoc": False}}
    return kiem_khung(obj, question, {}) or {}


def scope(k):
    return (k.get("pham_vi") or {}).get("loai_nhap")


def notes():
    return [vi for vi, _en in data_notes.snapshot().get("notes") or []]


from app.ai import khung_tra_loi as ktl  # noqa: E402

WARN_VI = ktl.cau("scope_value_dropped", "vi")

# (A) the reported bug: bct-KH07-B112 "Thế còn tháng này tình hình mua hàng và nhập hàng thế nào?"
k = frame("Thế còn tháng này tình hình mua hàng và nhập hàng thế nào?",
          pham_vi={"loai_nhap": {"gia_tri": "mua hàng", "nguyen_van": "mua hàng"}})
check("bug_mua_hang", (scope(k) or {}).get("gia_tri") == "mua")
# (A) san_xuat via its real ontology phrase "nhập sản xuất" (bare "sản xuất" is not a phrase, see below)
k = frame("nhập sản xuất tháng này thế nào?",
          pham_vi={"loai_nhap": {"gia_tri": "nhập sản xuất", "nguyen_van": "nhập sản xuất"}})
check("nhap_san_xuat", (scope(k) or {}).get("gia_tri") == "san_xuat")
# (A) English / Korean phrases of the same key
k = frame("purchase receipts this month",
          pham_vi={"loai_nhap": {"gia_tri": "purchase", "nguyen_van": "purchase"}})
check("purchase_en", (scope(k) or {}).get("gia_tri") == "mua")
k = frame("이번 달 구매 입고",
          pham_vi={"loai_nhap": {"gia_tri": "구매", "nguyen_van": "구매"}})
check("guemae_ko", (scope(k) or {}).get("gia_tri") == "mua")
# (A) accent-free spelling of a phrase matches the accented phrase
k = frame("tình hình mua hang tháng này",
          pham_vi={"loai_nhap": {"gia_tri": "mua hang", "nguyen_van": "mua hang"}})
check("mua_hang_khong_dau", (scope(k) or {}).get("gia_tri") == "mua")
# valid code, as before, and no warning
data_notes.begin()
k = frame("tình hình mua hàng tháng này",
          pham_vi={"loai_nhap": {"gia_tri": "mua", "nguyen_van": "mua hàng"}})
check("code_mua_kept", (scope(k) or {}).get("gia_tri") == "mua")
check("code_mua_no_warning", WARN_VI not in notes())
# (B) gibberish -> dropped + warning
data_notes.begin()
k = frame("tình hình nhập kho tháng này",
          pham_vi={"loai_nhap": {"gia_tri": "abc", "nguyen_van": "abc"}})
check("abc_dropped", scope(k) is None)
check("abc_warned", WARN_VI in notes())
# (B) "xuất kho" is not a loai_nhap code or phrase -> dropped + warning
data_notes.begin()
k = frame("xuất kho tháng này thế nào?",
          pham_vi={"loai_nhap": {"gia_tri": "xuất kho", "nguyen_van": "xuất kho"}})
check("xuat_kho_dropped", scope(k) is None)
check("xuat_kho_warned", WARN_VI in notes())
# (A) a phrase of ANOTHER key does not resolve this key ("xuất hàng" is a giao_hang phrase, not loai_nhap)
data_notes.begin()
k = frame("xuất hàng tháng này thế nào?",
          pham_vi={"loai_nhap": {"gia_tri": "xuất hàng", "nguyen_van": "xuất hàng"}})
check("other_key_phrase_dropped", scope(k) is None)
check("other_key_phrase_warned", WARN_VI in notes())
# bare "sản xuất" is not an ontology phrase -> dropped + warning (only "nhập sản xuất" resolves)
data_notes.begin()
k = frame("nhập kho sản xuất tháng này",
          pham_vi={"loai_nhap": {"gia_tri": "sản xuất", "nguyen_van": "sản xuất"}})
check("bare_san_xuat_dropped", scope(k) is None)
check("bare_san_xuat_warned", WARN_VI in notes())
# tool outside cong_cu -> dropped as before, no phrase warning (the drop happens before the value is read)
data_notes.begin()
k = frame("xuất kho mua hàng tháng 10", tool="xuat_kho",
          pham_vi={"loai_nhap": {"gia_tri": "mua hàng", "nguyen_van": "mua hàng"}})
check("wrong_tool_dropped", scope(k) is None)
check("wrong_tool_no_warning", WARN_VI not in notes())
# (C) ca unaffected: derived from nguyen_van as before
k = frame("sản lượng ca 2 hôm qua", tool="san_luong",
          pham_vi={"ca": {"gia_tri": "ca_2", "nguyen_van": "ca 2"}})
check("ca_kept", ((k.get("pham_vi") or {}).get("ca") or {}).get("gia_tri") == "ca_2")
# (C) ca given as a non-code value stays on its own branch: no phrase lookup, no dropped-scope warning
data_notes.begin()
k = frame("sản lượng ca 2 hôm qua", tool="san_luong",
          pham_vi={"ca": {"gia_tri": "ca hai", "nguyen_van": "ca 2"}})
check("ca_non_code_no_warning", WARN_VI not in notes())
# (A) >1 code: no real ontology key shares one phrase between two codes (checked against ontology.yaml),
# so the rule is checked on the helper with a hand-written phrases table, not product data.
check("two_codes_unresolved",
      hieu_cau._phrase_scope_value("x", {"a": ["x"], "b": ["x"]}, {"a", "b"}) is None)
check("helper_one_code",
      hieu_cau._phrase_scope_value("x", {"a": ["x"], "b": ["y"]}, {"a", "b"}) == "a")
check("helper_no_phrases",
      hieu_cau._phrase_scope_value("x", None, {"a"}) is None)

print("DAT — 0 loi / %d ca" % total if not errors else "HONG — %d loi / %d ca" % (len(errors), total))
sys.exit(1 if errors else 0)
