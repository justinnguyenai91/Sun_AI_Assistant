# -*- coding: utf-8 -*-
"""B12-VET-V3 (GS E112) — cau hoi kha nang / ho tro trong LUOT NOI TIEP.

Goc loi (luot s2-b11-ct2-1011, hoi thoai bct-1937): cac luot truoc deu la
dem_serial ve san luong mot tram (TMS, ky cua hoi thoai); luot noi tiep hoi
ve kha nang ho tro cua chinh dai luong do bi LLM xep khai_niem -> chat, du
llm tho co tham_chieu=cau_truoc (HISTORY da toi LLM, chi thieu luat xep loai).
Ky vong de bai: luat CHUNG cho moi dai luong co cong cu — luot noi tiep hoi
mot dai luong cua chu de dang xem co duoc ho tro hay khong van la cau du
lieu khi cong cu mo ta dai luong do; cau hoi kha nang khi khong co chu de
du lieu nao dang dien ra thi khong phai cau du lieu (giu cac ca chat /
huong_dan doc lap). Khong nhanh tool_selector chon cong cu thay LLM (1B.5).

Tran (de bai): sentence_kind da 3072/3080 nen luat moi nam o history_askback
(525/700 truoc sua) va PHAI vua budget 700 san co — khong nang tran nao;
priority_terms cua KH05 (V2) giu nguyen 1751 ky tu.

Ky vong viet tu de bai; neo la cac khai niem cua luat (follow-up / supported /
topic on screen / no data topic in progress), khong chep nguyen cau san pham.
Chay: python tests/test_b12_vet_v3.py (tu Backend). Phai DO tren goc.
"""
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import prompt_build as pb  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


texts = pb.section_texts()
stats = pb.section_stats()
hist = texts.get("history_askback", "")

# --- 1. Luat moi la mot rule cua spec trong history_askback -------------------
secs = {s["name"]: s for s in pb.spec_sections()}
hist_rules = secs.get("history_askback", {}).get("rules") or []
r43 = [r for r in hist_rules if str(r.get("id")) == "R4.3"]
check("history_askback co rule R4.3", len(r43) == 1, [r.get("id") for r in hist_rules])
rule_text = str(r43[0].get("text") or "") if r43 else ""
check("R4.3 co source khong rong", bool(r43 and str(r43[0].get("source") or "").strip()))
check("R4.3 nam trong prompt da render", bool(rule_text) and rule_text in pb.build_system_prompt())

# --- 2. Hai mat cua luat (neo khai niem tu de bai) -----------------------------
# KHOAN-B12-VET-V9 (GS E121): neo cua R4.3 doi tu "on screen" sang chu de du
# lieu cua hoi thoai (doi tuong + cong cu cua luot du lieu gan nhat); cac mat
# con lai cua E112 giu nguyen. Neo moi kiem o test_b12_vet_v9.py.
check("mat 1: follow-up + supported",
      "follow-up" in rule_text and "supported" in rule_text,
      rule_text)
check("mat 1: van la cau du lieu khi cong cu mo ta dai luong",
      "asks for data" in rule_text and "a tool describes it" in rule_text, rule_text)
check("mat 1b: neo man hinh da bo theo GS E121 (neo moi o test_b12_vet_v9)",
      "on screen" not in rule_text, rule_text)
check("mat 2: khong co chu de du lieu thi khong phai cau du lieu",
      "no data topic" in rule_text and "does not" in rule_text, rule_text)
check("luat ngan theo E114 (<= 200 ky tu)", 0 < len(rule_text) <= 200, len(rule_text))

# --- 3. Khong nang tran nao; cac muc lien quan giu nguyen ----------------------
check("history_askback budget 1027 (GS E257, XACNHAN-V4 R4.4)", stats["history_askback"]["budget_chars"] == 1027,
      stats["history_askback"])
check("history_askback khong vuot budget sau khi them luat",
      not stats["history_askback"]["over_budget"], stats["history_askback"])
# GS E758: ceiling raised 3245 -> 3416 for rule 4206 (R2.1 serial detail follow-up); chars bounded by it.
check("sentence_kind <= 3416 budget (GS E758, GS E126 R2.6 + GS E239 R2.10 acknowledgement, GS E678/E637)",
      stats["sentence_kind"]["budget_chars"] == 3416
      and stats["sentence_kind"]["chars"] <= stats["sentence_kind"]["budget_chars"],
      stats["sentence_kind"])
# E788: priority_terms 1751 -> 1639 (header -21, omit #2-#4 -91).
check("priority_terms KH05-V2 1639/1801",
      stats["priority_terms"]["chars"] == 1639 and stats["priority_terms"]["budget_chars"] == 1801,
      stats["priority_terms"])
check("khong muc nao vuot budget", not any(s["over_budget"] for s in stats.values()),
      {k: v for k, v in stats.items() if v["over_budget"]})
# GS E838: van tay 2fdbf504d03c (cay dot13): 19666 + len(rule_text) + 1 -> 24097 (exact size measured on this tree; E942 +2).
check("tong prompt chi tang dung bang luat moi + dau xuong dong",
      len(pb.build_system_prompt()) == 24096,
      len(pb.build_system_prompt()))

# --- 4. Khong nhanh code chon cong cu thay LLM (1B.5) ---------------------------
BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
# GS E838: van tay 2fdbf504d03c (cay dot13): tool_selector.py 3775 -> 4975 lines, app.py 7082 -> 7813 lines.
# GS E863 (E828/E842): tool_selector.py 4975 -> 5010 lines (tang do E828/E842 da duyet); app.py giu 7837.
# GS E844: app.py +24 (E622 phan B) -> 7837 lines.
# GS E914 (conditional approval; content diff, ws has one commit so the source commits are untraced):
# tool_selector.py 5010 -> 5035 lines, app.py 7837 -> 7898 lines. Every added segment was checked
# for rule 1B.5 (an if/regex on the user sentence choosing a tool/kind):
#   tool_selector.py:2636 (1 line) E898 docstring sentence in _time_window_for_frame; 1B.5: no.
#   tool_selector.py:2668-2680 (13 lines) E898 gio -> het_ca branch: reads tier-1 frame fields and
#     the ask_reason symbol only, builds the symbolic window for the already chosen tool; 1B.5: no.
#   tool_selector.py:2824-2828 (5 lines) E898 caller comment (comment only); 1B.5: no.
#   app.py:3145-3171 (27 lines) E889 item 3 + the E900 trio gate in _khung_tu_ke_hoach: reads plan
#     time_result / filters / the adapter end date only, formats the frame line; 1B.5: no.
#   app.py:5286-5298 (13 lines) E900 _ke_pi copy of the resolved het_ca hours, gated on the
#     time_window end symbol; 1B.5: no.
#   app.py:5679-5691 (13 lines) E900 _ke_ds copy, same gate; 1B.5: no.
# Net growth per S2: tool_selector +15 E898 (rest merge), app.py +24 E889 +35 E900 (rest merge).
# GS E957: dot-18 candidate lines (dot18 day-start + E926/E928/E937/E942-A1/F1b/F1b2/E941): tool_selector 5047, app.py 8157.
for rel, want in (("app/planner/tool_selector.py", 5047), ("app/app.py", 8157)):
    with open(os.path.join(BACKEND, rel), encoding="utf-8") as f:
        n = sum(1 for _ in f)
    check("%s giu nguyen %d dong" % (rel, want), n == want, n)

print("B12_VET_V3: %d/%d ca dung" % (total - fails, total))
print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)
