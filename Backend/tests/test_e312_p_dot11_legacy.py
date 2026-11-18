# -*- coding: utf-8 -*-
"""DOT11 legacy prompt (GS E590/E591): CAT11 items 10-12 removed from the
legacy selector prompt, plus P02 / P13 / P03 additions.

Expectations come from docs/phien/E312-CAT11.md items 10-12 and
docs/phien/P-DOT11-NAP.md (P02 = 150 chars, P13 = 160 chars, P03 = 10 chars),
not from the product code: the root legacy prompt measured 11865 chars on
this root (the CAT11 figure), the three cuts remove 322 + 300 + 203 = 825
chars, P02 adds 132 chars of rule plus 18 chars in the generated DANH MUC
line, and P13 adds 141 chars, so the shipped legacy prompt is 11331 chars.
The example phrases in the new rules (lot ORION42, line VQ38 milling
station) were grep-checked to occur nowhere in Backend/tests.

Run: python tests/test_e312_p_dot11_legacy.py (from the Backend directory).
"""
import copy
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(TESTS_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import prompt_build as pb  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.domain_registry import get_registry  # noqa: E402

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


prompt = ts._build_messages("san luong hom nay?", {}, "vi", khung=True, thoi_gian=True)[0]["content"]

# --- CAT11 items 10-12: the duplicated lines are gone -----------------------
check("legacy length is 11865 - 825 + 150 + 141 = 11331", len(prompt) == 11331, str(len(prompt)))
for name, frag in [
    ("item10 chu_the=cach_dung line", "chu_the=cach_dung: hoi cach dung"),
    ("item10 pham_vi BAT BUOC line", "BAT BUOC ghi pham_vi"),
    ("item10 doi_tuong verbatim-code line", "ma chep NGUYEN VAN tu cau"),
    ("item10 keep line/model codes line", "Giu nguyen ma line/may/model"),
    ("item11 group_by listing rule", "group_by: chi dung cac chieu"),
    ("item11 bare-metric / xem-lai line", "xem lai cau hoi truoc"),
    ("item12 factory-name follow-up line", "Cau tiep noi chi neu ten nha may"),
    ("item12 sap_xep direction clause", "sap_xep: tang = thap nhat truoc"),
]:
    check("cut: " + name, frag not in prompt)
# Neighbours of the cuts that are NOT duplicates stay.
check("kept: an_cot clause of the old sap_xep line",
      "- hien_thi.an_cot: cot nguoi dung bao bo / an." in prompt)
check("kept: generic follow-up rule in _RULES",
      "Cau tiep noi chi doi mot thu" in prompt)
check("kept: no-factory-name fallback of the factory rule",
      "Khong co ten nha may nao trong cau" in prompt)
check("kept: data-kind line above the item11 cut", "Xin XEM so lieu cua doi tuong co cong cu" in prompt)

# --- P02 / P13: one English sentence each, legacy only ----------------------
P02 = "- pham_vi.loai_kiem_tra: for bien_ban_kiem_tra too, fill it from the check type the user names (e.g. 'OQC report for lot ORION42')."
P13 = "- One span naming both a line and a station (e.g. 'line VQ38 milling station') becomes two doi_tuong items, one loai line and one loai tram."
check("P02 sentence appears exactly once in legacy prompt", prompt.count(P02) == 1, str(prompt.count(P02)))
check("P13 sentence appears exactly once in legacy prompt", prompt.count(P13) == 1, str(prompt.count(P13)))
check("P02/P13 stay out of the spec prompt",
      P02 not in pb.build_system_prompt() and P13 not in pb.build_system_prompt())
check("DANH MUC lists bien_ban_kiem_tra under loai_kiem_tra",
      "loai_kiem_tra[kiem_tra,bien_ban_kiem_tra]=iqc/pqc/oqc" in prompt)

# --- P02 behaviour: the frame validator keeps the scope for the report tool -
CAU = "bien ban kiem tra OQC cua lo ORION42 thang nay"


def pham_vi_for(tool):
    obj = {"kind": "data", "tool": tool,
           "khung": {"loai_cau": "data",
                     "pham_vi": {"loai_kiem_tra": {"gia_tri": "oqc", "nguyen_van": "OQC"}}}}
    frame = hc.kiem_khung(copy.deepcopy(obj), CAU)
    return (frame or {}).get("pham_vi") or {}


check("P02: bien_ban_kiem_tra frame keeps loai_kiem_tra=oqc",
      pham_vi_for("bien_ban_kiem_tra").get("loai_kiem_tra", {}).get("gia_tri") == "oqc",
      str(pham_vi_for("bien_ban_kiem_tra")))
check("P02 control: kiem_tra frame still keeps loai_kiem_tra=oqc",
      pham_vi_for("kiem_tra").get("loai_kiem_tra", {}).get("gia_tri") == "oqc")
check("P02 control: an unrelated tool still drops loai_kiem_tra",
      "loai_kiem_tra" not in pham_vi_for("san_luong"))

# --- P03: bare 'tact' resolves to takt_time ---------------------------------
reg = get_registry()
check("P03: bare tact resolves to takt_time",
      "takt_time" in reg.parse_metrics("What is the tact for line VQ38 today?"),
      str(reg.parse_metrics("What is the tact for line VQ38 today?")))
check("P03 control: tact time still resolves to takt_time",
      "takt_time" in reg.parse_metrics("tact time for line VQ38"))
check("P03 control: tactics does not resolve to takt_time",
      "takt_time" not in reg.parse_metrics("show the tactics board"))

print("DAT — 0 loi / %d ca" % cases if not fails else "HONG — %d loi / %d ca" % (fails, cases))
sys.exit(1 if fails else 0)
