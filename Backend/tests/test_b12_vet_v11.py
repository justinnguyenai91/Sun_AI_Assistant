# -*- coding: utf-8 -*-
"""B12-VET-V11 (GS E125/E126) — R2.6 noi voi R4.3 cho cau hoi ho tro.

Goc loi (GS E125, do LAP 3 SR10-B166 tren cay V10 c3223951): khung
hoi_lai va du_lieu cua B166 deu dat, nhung LLM xep loai_cau khai_niem cho
cau hoi Sun co ho tro mot dai luong hay khong du da co chu de du lieu.
Khong co loai cau rieng cho cau hoi ho tro; R2.6 (khai_niem) khong loai
tru cau hoi ho tro, con R4.3 (o muc history_askback) quyet cau hoi ho tro
trong luot noi tiep co chu de du lieu la cau du lieu.

Ky vong (de bai + GS E126, viet bang loi): R2.6 them MOT ve ngan noi voi
R4.3 — cau hoi mot dai luong co duoc ho tro hay khong chi la khai_niem
khi R4.3 khong ap dung (khong co chu de du lieu); R4.3 giu nguyen nen
hanh vi cau hoi kha nang khi chua co chu de giu nguyen. GS E126 duyet
nguyen van ve them va tran sentence_kind 3080 -> 3176. Khong doi code.

Chay: python tests/test_b12_vet_v11.py (tu Backend). Phai DO tren goc
(R2.6 chua co ve, sentence_kind 3072/3080).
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


# Ve them nguyen van GS E126 duyet (day la noi dung de bai giao, khong phai
# cau cua bo test).
VE = "Asking if a quantity is supported is `khai_niem` only when R4.3 does not apply (no data topic)."

texts = pb.section_texts()
stats = pb.section_stats()
secs = {s["name"]: s for s in pb.spec_sections()}
sk_rules = secs.get("sentence_kind", {}).get("rules") or []
r26 = [r for r in sk_rules if str(r.get("id")) == "R2.6"]
check("sentence_kind co dung mot rule R2.6", len(r26) == 1, [r.get("id") for r in sk_rules])
rule_text = str(r26[0].get("text") or "") if r26 else ""
check("R2.6 nam trong prompt da render", bool(rule_text) and rule_text in pb.build_system_prompt())

# --- 1. Ve moi: dung nguyen van, o cuoi R2.6, phan cu giu nguyen --------------
check("ve them dung nguyen van GS E126 o cuoi R2.6", rule_text.endswith(" " + VE), rule_text)
check("ve them xuat hien dung mot lan trong R2.6", rule_text.count(VE) == 1, rule_text)
check("phan R2.6 cu giu nguyen (93 ky tu dau)",
      rule_text[:93] == "`khai_niem`: what a term or metric means, or how two terms differ, or what a named code does.",
      rule_text[:93])
check("R2.6 dai 189 ky tu (93 cu + 1 dau cach + 95 ve)", len(rule_text) == 189, len(rule_text))
check("ve noi khai_niem voi R4.3 khi khong co chu de du lieu",
      "`khai_niem` only when" in rule_text and "R4.3 does not apply" in rule_text
      and "(no data topic)" in rule_text, rule_text)

# --- 2. R4.3 va history_askback giu nguyen -------------------------------------
hist_rules = secs.get("history_askback", {}).get("rules") or []
r43 = [r for r in hist_rules if str(r.get("id")) == "R4.3"]
check("history_askback co dung mot rule R4.3", len(r43) == 1, [r.get("id") for r in hist_rules])
r43_text = str(r43[0].get("text") or "") if r43 else ""
check("R4.3 giu nguyen do dai 173 va neo chu de du lieu",
      len(r43_text) == 173 and "data topic" in r43_text and "latest data turn" in r43_text, r43_text)
# 3.1(b): R4.2 was rewritten on purpose (same change test_b12_vet_v9 already follows); the section
# shrank 699 -> 663, the pin follows the new text and still catches a silent edit. GS E192 added
# "the asked value," (680); GS E197 removed it again (measured: it pushed BT04-B156 to an ask-back,
# and machine-only replies pass without it), so the pin is back at 663.
# E788 #5: R4.1 -24, history_askback 1027 -> 1003 (budget 1027 giu).
check("history_askback 1003/1027 (3.1b R4.2 + GS E239 R4.4 + GS E257 V4)",
      stats["history_askback"]["chars"] == 1003 and stats["history_askback"]["budget_chars"] == 1027,
      stats["history_askback"])

# --- 3. Tran sentence_kind theo GS E126; khong muc nao vuot --------------------
# GS E758: ceiling raised 3245 -> 3416 for rule 4206 (R2.1 serial detail follow-up); chars bounded by it.
check("sentence_kind <= 3416 budget (GS E758, GS E126 + GS E239 R2.10, GS E678/E637)",
      stats["sentence_kind"]["budget_chars"] == 3416
      and stats["sentence_kind"]["chars"] <= stats["sentence_kind"]["budget_chars"],
      stats["sentence_kind"])
check("khong muc nao vuot budget", not any(s["over_budget"] for s in stats.values()),
      {k: v for k, v in stats.items() if v["over_budget"]})
# E788: parameters 2407 -> 2451 (+44), priority_terms 1751 -> 1639.
# GS E838: van tay 2fdbf504d03c (cay dot13): role_context 1108 -> 932, parameters 2451 -> 3535 (exact sizes measured on this tree).
check("cac muc khac giu nguyen so ky tu",
      stats["role_context"]["chars"] == 932 and stats["parameters"]["chars"] == 3535
      and stats["priority_terms"]["chars"] == 1639,
      {k: v["chars"] for k, v in stats.items()})
# Tong prompt cap nhat o KHOAN-B12-VET-V13 (GS E129): +170 ky tu ve ranh
# gioi nhap_kho trong khoi contract (19817 + 170 = 19987).
# E788: tong prompt 19987 -> 19840 (-147).
# GS E838: van tay 2fdbf504d03c (cay dot13): tong prompt 19840 -> 24097 (exact size measured on this tree; E942 +2).
check("tong prompt 24096 (19817 cua V11 + 170 cua V13 E129 - 147 cua E788 + 2 E942 - 1 GS E957)", len(pb.build_system_prompt()) == 24096,
      len(pb.build_system_prompt()))

# --- 4. Prompt only: khong nhanh code (tran dong giu nguyen) -------------------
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

print("B12_VET_V11: %d/%d ca dung" % (total - fails, total))
print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)
