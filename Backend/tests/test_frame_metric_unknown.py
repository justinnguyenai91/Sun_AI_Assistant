# -*- coding: utf-8 -*-
"""3.5 tier-1 acceptance (design section 3, 8): hieu_cau.kiem_khung must accept chua_hieu items of the NEW kind "chi_so".

Rules under test:
  - loai "chi_so" is a valid chua_hieu kind; the set of kinds is read from ontology.khung.chua_hieu_loai (not hard-coded
    in hieu_cau.py), so removing "chi_so" there removes the kind (proves the source of truth).
  - nguyen_van must be a substring of the sentence (hieu_cau._la_chuoi_con), so Sun never invents the displayed name.
  - unknown kinds and non-substring texts are dropped; the other chua_hieu kinds keep working.
Red on the base because _LOAI_CHUA_HIEU = ("ky", "doi_tuong", "pham_vi", "khac") (hieu_cau.py:395).

Run (from Backend): ../.venv/bin/python tests/test_frame_metric_unknown.py
"""
import copy
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false"})
os.environ.pop("HIEU_CAU_KHUNG", None)

import logging  # noqa: E402

logging.disable(logging.CRITICAL)
from app.planner import hieu_cau as hc  # noqa: E402

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:300],))


def kk(chua_hieu, cau, chi_so=None):
    khung = {"loai_cau": "data", "chua_hieu": chua_hieu}
    if chi_so is not None:
        khung["chi_so"] = chi_so
    return hc.kiem_khung({"kind": "data", "khung": khung}, cau)


def ch(r):
    return (r or {}).get("chua_hieu")


# ---- valid: three languages, verbatim substring kept
cases = [
    ("vi", "lỗi, độ ẩm hôm nay", "độ ẩm"),
    ("ko", "불량 수량과 온습도 이번 주", "온습도"),
    ("en", "defect count, humidity today", "humidity"),
    ("vi", "nhiệt độ lò hôm nay thế nào", "nhiệt độ lò"),
    ("en", "show OEE and oven temperature", "oven temperature"),
]
for lang, cau, ten in cases:
    r = kk([{"nguyen_van": ten, "loai": "chi_so"}], cau)
    check("T1 %s chi_so substring kept: %r" % (lang, ten), ch(r) == [{"nguyen_van": ten, "loai": "chi_so"}], r)

# ---- case / spacing tolerance comes from the shared substring check (same as the other kinds)
r = kk([{"nguyen_van": "  Độ Ẩm ", "loai": "  CHI_SO "}], "lỗi, độ ẩm hôm nay")
check("T2 loai is normalised (strip/lower) like other kinds", ch(r) is not None and ch(r)[0]["loai"] == "chi_so", r)

# ---- dropped: not a substring (LLM invented the name)
for lang, cau, ten in [("vi", "lỗi hôm nay", "độ ẩm"), ("ko", "불량 수량 이번 주", "온습도"), ("en", "defect count today", "humidity")]:
    r = kk([{"nguyen_van": ten, "loai": "chi_so"}], cau)
    check("T3 %s chi_so NOT a substring -> dropped: %r" % (lang, ten), not ch(r), r)

# ---- dropped: unknown kind
for loai in ("metric", "chi_so_la", "", None, 5, ["chi_so"]):
    r = kk([{"nguyen_van": "độ ẩm", "loai": loai}], "lỗi, độ ẩm hôm nay")
    check("T4 unknown loai %r -> dropped" % (loai,), not ch(r), r)

# ---- mixed list: only valid items survive, order kept, other kinds unharmed
r = kk([{"nguyen_van": "độ ẩm", "loai": "chi_so"}, {"nguyen_van": "tuần trước", "loai": "ky"},
        {"nguyen_van": "không có trong câu", "loai": "chi_so"}, {"nguyen_van": "EOLE", "loai": "bia"}],
       "lỗi hôm nay, độ ẩm tuần trước EOLE")
check("T5 mixed list keeps valid, drops invalid, order kept",
      ch(r) == [{"nguyen_van": "độ ẩm", "loai": "chi_so"}, {"nguyen_van": "tuần trước", "loai": "ky"}], r)

# ---- the kind set is read from the ontology, not hard-coded in the module
doc = hc._khung_ontology()
check("T6 ontology.khung.chua_hieu_loai exists and lists chi_so", "chi_so" in (doc.get("chua_hieu_loai") or []),
      doc.get("chua_hieu_loai"))
_goc = hc._khung_ontology
try:
    d2 = copy.deepcopy(doc)
    d2["chua_hieu_loai"] = [x for x in (doc.get("chua_hieu_loai") or []) if x != "chi_so"] or ["ky", "doi_tuong", "pham_vi", "khac"]
    hc._khung_ontology = lambda: d2
    r = kk([{"nguyen_van": "độ ẩm", "loai": "chi_so"}], "lỗi, độ ẩm hôm nay")
    check("T7 chi_so removed from ontology.khung.chua_hieu_loai -> item dropped (single source of truth)", not ch(r), r)
    d3 = copy.deepcopy(doc)
    d3["chua_hieu_loai"] = list(d2["chua_hieu_loai"]) + ["chi_so"]
    hc._khung_ontology = lambda: d3
    r = kk([{"nguyen_van": "độ ẩm", "loai": "chi_so"}], "lỗi, độ ẩm hôm nay")
    check("T8 chi_so present in ontology.khung.chua_hieu_loai -> item kept", ch(r) == [{"nguyen_van": "độ ẩm", "loai": "chi_so"}], r)
finally:
    hc._khung_ontology = _goc

# ---- known keys in chi_so still come through next to the unknown item (tier 1 keeps both)
r = kk([{"nguyen_van": "độ ẩm", "loai": "chi_so"}], "lỗi, độ ẩm hôm nay", chi_so=["defect_count"])
check("T9 chi_so list and chua_hieu chi_so coexist", (r or {}).get("chi_so") == ["defect_count"] and ch(r) is not None, r)

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
