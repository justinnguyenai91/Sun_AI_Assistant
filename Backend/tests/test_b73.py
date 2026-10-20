# -*- coding: utf-8 -*-
"""B73 — hoi quy H1859.10 (eval deploy 40349cf): "chi tiet la loi gi the ?" (sau "the hom qua ?" loi theo line).
LLM schema chon cong cu `loi` voi group_by [line] + detail -> reconcile_with_text khong them chieu symptom (mau "hoi
LOAI loi" thieu "loi gi") va to_semantic_plan dat group_by [] + _list_detail -> tra "MO01 7 loi" thay vi liet ke
loai loi. Dung ke hoach LLM GIA y het log 40349cf, chay reconcile_with_text -> to_semantic_plan -> DecisionEngine.
Doi chung: hoi TY LE loi theo line van join defect_percent (khong them symptom). 0 Groq, 0 MES, 0 file.
Chay: python tests/test_b73.py (tu Backend).
"""
import copy
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
os.environ.setdefault("BACKEND", "groq")

from app.planner import tool_selector as TS  # noqa: E402
from app.planner.decision_engine import DecisionEngine  # noqa: E402

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:220])


CTX = {"last_entity": "defect", "last_group_by": ["line"], "factory_code": "TMS",
       "last_time_from": "2026-10-19", "last_time_to": "2026-10-19"}


def chay(text, args, entity="defect", tool="loi"):
    plan = {"kind": "data", "tool": tool, "entity": entity, "args": copy.deepcopy(args)}
    plan = TS.reconcile_with_text(plan, text, dict(CTX))
    sp = TS.to_semantic_plan(plan, text)
    ep = DecisionEngine().decide(copy.deepcopy(sp))
    gb = ep.get("group_by")
    gb = [gb] if isinstance(gb, str) else list(gb or [])
    return plan, sp, ep, gb


# 1. Ca H1859.10: ke hoach LLM y het log 40349cf
LLM = {"factory": "TMS", "group_by": ["line"], "detail": True, "from": "2026-10-19", "to": "2026-10-19"}
for q in ("chi tiết là lỗi gì thế ?", "chi tiết là lỗi gì thế", "chi tiet la loi gi the ?", "lỗi gì vậy",
          "cụ thể là lỗi gì", "chi tiết lỗi thế nào", "what defects were they ?", "what kind of defects ?",
          "어떤 불량이에요?", "무슨 불량?", "불량 유형은?", "loại lỗi gì nhiều nhất",
          "lỗi loại nào thế ?", "thế lỗi loại nào", "loi loai nao", "lỗi thuộc loại nào"):  # B74
    plan, sp, ep, gb = chay(q, LLM)
    check("1 %r: chia theo symptom (duoc %s)" % (q, gb), "symptom" in gb, ep)
    check("1 %r: giu line cua cau truoc (duoc %s)" % (q, gb), "line" in gb, ep)
    check("1 %r: khong liet ke tung dong (_list_detail / action query)" % q,
          not sp["params"].get("_list_detail") and ep.get("action") != "query", sp)
    check("1 %r: khong join defect_percent khi da chia symptom" % q,
          "defect_percent" not in (ep.get("metrics") or []), ep.get("metrics"))
    check("1 %r: giu ky 19/10" % q, sp["params"].get("time_range", {}).get("from") == "2026-10-19"
          or sp["params"].get("from") == "2026-10-19", sp["params"])

# 2. Doi chung: hoi TY LE loi theo line -> van join defect_percent, khong them symptom
for q in ("tỷ lệ lỗi theo line hôm qua", "tỉ lệ lỗi các line hôm qua", "defect rate by line yesterday",
          "lỗi theo line hôm qua thế nào"):
    plan, sp, ep, gb = chay(q, {"factory": "TMS", "group_by": ["line"], "from": "2026-10-19", "to": "2026-10-19"})
    check("2 %r: khong them symptom (duoc %s)" % (q, gb), "symptom" not in gb, ep)
    check("2 %r: join defect_percent theo line (metrics %s)" % (q, ep.get("metrics")),
          "defect_percent" in (ep.get("metrics") or []), ep)

# 3. Doi chung: nguoi dung that su muon TUNG DONG -> detail van giu
for q in ("cho xem chi tiết từng dòng dữ liệu lỗi hôm qua", "liệt kê raw data lỗi hôm qua", "show raw defect rows"):
    plan, sp, ep, gb = chay(q, {"factory": "TMS", "detail": True, "from": "2026-10-19", "to": "2026-10-19"})
    check("3 %r: van liet ke tung dong (_list_detail)" % q, bool(sp["params"].get("_list_detail")), sp)

# 4. mau hoi tiep "loi gi" khong an nham chu khac ("lỗi gia công" khong phai hoi loai)
for q, ky in (("lỗi gia công hôm qua theo line", False), ("lỗi giấy tờ", False), ("lỗi gì", True),
              ("chi tiết lỗi", True), ("chi tiết lỗi line A", True), ("what kind of defects", True),
              ("lỗi loại nào", True), ("lỗi loại nàoxyz", False), ("lỗi loạ", False)):
    check("4 _SYMPTOM_ASK_NOI %r -> %s" % (q, ky), bool(TS._SYMPTOM_ASK_NOI.search(q)) is ky)

# 5. Cau DAU PHIEN (khong co bang loi truoc): "co loi gi khong" = hoi co/khong -> KHONG tu chia symptom (B65-4d B6)
for q in ("hôm qua TMS có lỗi gì không", "TMS có lỗi gì không", "what defects did TMS have yesterday"):
    plan = TS.reconcile_with_text({"kind": "data", "tool": "loi", "entity": "defect", "args": {"factory": "TMS"}}, q, {})
    check("5 dau phien %r: khong them symptom (%s)" % (q, plan.get("args")),
          "symptom" not in (plan.get("args") or {}).get("group_by", []))
# 5b. Cau truoc la bang KHAC (san luong) -> "loi gi" khong tu chia symptom
plan = TS.reconcile_with_text({"kind": "data", "tool": "loi", "entity": "defect", "args": {"factory": "TMS"}},
                              "thế có lỗi gì không", dict(CTX, last_entity="production"))
check("5b cau truoc san luong: khong them symptom (%s)" % plan.get("args"),
      "symptom" not in (plan.get("args") or {}).get("group_by", []))

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
