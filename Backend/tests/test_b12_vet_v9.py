# -*- coding: utf-8 -*-
"""B12-VET-V9 (GS E121) — R4.3 neo vao CHU DE DU LIEU cua hoi thoai.

Goc loi (bang chung viec 1 cua de, do gs-b166-l3-e120 tren cay V6): o luot
SR10-B166, bang tren man hinh la bang danh_muc cua luot SR12-B163 (hai luot
lien truoc la chat CT06-B164 va huong_dan CT02-B165, khong ghi bang), con
chu de du lieu that cua hoi thoai (doi tuong + cong cu dem_serial cua cac
luot du lieu truoc) chi con trong data_topic phia code va cac dong HISTORY
type=data truoc B163. Cau R4.3 cu (GS E112) neo "quantity on screen / object
on screen" nen tro vao bang danh_muc — cong cu danh_muc khong mo ta dai
luong do — va LLM co lap xep luot la khai_niem -> chat.

Ky vong de bai (E121): R4.3 neo vao chu de du lieu cua hoi thoai, dinh nghia
la doi tuong + cong cu cua luot du lieu gan nhat, thay vi "tren man hinh";
giu mat am: khong co chu de du lieu thi khong phai cau du lieu. Chi sua mot
cau R4.3; khong nang tran nao (history_askback giu 700, sentence_kind giu
3072/3080); khong nhanh code.

Ky vong viet tu de bai; neo la cac khai niem cua luat (data topic / latest
data turn / object / tool / no data topic), khong chep nguyen cau san pham.
Chay: python tests/test_b12_vet_v9.py (tu Backend). Phai DO tren goc (cau cu
neo "on screen", khong co "latest data turn").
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
secs = {s["name"]: s for s in pb.spec_sections()}
hist_rules = secs.get("history_askback", {}).get("rules") or []
r43 = [r for r in hist_rules if str(r.get("id")) == "R4.3"]
check("history_askback co dung mot rule R4.3", len(r43) == 1, [r.get("id") for r in hist_rules])
rule_text = str(r43[0].get("text") or "") if r43 else ""
check("R4.3 nam trong prompt da render", bool(rule_text) and rule_text in pb.build_system_prompt())

# --- 1. Neo moi: chu de du lieu cua hoi thoai ----------------------------------
check("mat 1: follow-up hoi kha nang ho tro van la cau du lieu",
      "follow-up" in rule_text and "supported" in rule_text and "asks for data" in rule_text,
      rule_text)
check("mat 1: neo la data topic (khong con neo man hinh)",
      "data topic" in rule_text and "on screen" not in rule_text, rule_text)
check("mat 1: data topic = doi tuong + cong cu cua luot du lieu gan nhat",
      "latest data turn" in rule_text and "object" in rule_text and "tool" in rule_text,
      rule_text)
check("mat 1: chi khi cong cu mo ta dai luong", "a tool describes it" in rule_text, rule_text)
check("mat 2: khong co chu de du lieu thi khong phai cau du lieu",
      "no data topic" in rule_text and "does not" in rule_text, rule_text)
check("R4.3 ngan (<= 200 ky tu, vua tran san co)", 0 < len(rule_text) <= 200, len(rule_text))

# --- 2. Khong nang tran nao; chi mot cau doi ------------------------------------
check("history_askback budget 1027 (GS E257, XACNHAN-V4 R4.4)", stats["history_askback"]["budget_chars"] == 1027,
      stats["history_askback"])
check("history_askback khong vuot budget", not stats["history_askback"]["over_budget"],
      stats["history_askback"])
# GS E758: ceiling raised 3245 -> 3416 for rule 4206 (was GS E677/E637 3245); the section may be shorter
# after the E514 prompt cut, so chars is bounded by the budget instead of pinned to it.
check("sentence_kind <= 3416 budget (GS E758, GS E126 R2.6 + GS E239 R2.10, GS E677/E637)",
      stats["sentence_kind"]["budget_chars"] == 3416
      and stats["sentence_kind"]["chars"] <= stats["sentence_kind"]["budget_chars"], stats["sentence_kind"])
check("khong muc nao vuot budget", not any(s["over_budget"] for s in stats.values()),
      {k: v for k, v in stats.items() if v["over_budget"]})
# 3.1(b): R4.2 was rewritten on purpose (an ask-back follow-up carrying only a
# period / factory / filter continues the asked question); the pin follows the
# new text, still guarding R4.1 and R4.2 against silent edits.
# E788 #5: R4.1 -24 (206 -> 182); R4.2 giu 282.
check("R4.1 va R4.2 giu nguyen do dai (182/282)",
      [len(str(r.get("text") or "")) for r in hist_rules if str(r.get("id")) in ("R4.1", "R4.2")] == [182, 282],
      [(r.get("id"), len(str(r.get("text") or ""))) for r in hist_rules])

print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
