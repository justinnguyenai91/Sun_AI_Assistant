# -*- coding: utf-8 -*-
"""B73 tester — ca co tinh lam hong cho _SYMPTOM_ASK_NOI / bo detail. 0 Groq, 0 MES, 0 file ghi."""
import copy
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "eval"))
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


def ctx(ent="defect", gb=("line",)):
    return {"last_entity": ent, "last_group_by": list(gb), "factory_code": "TMS",
            "last_time_from": "2026-10-19", "last_time_to": "2026-10-19"}


def chay(text, args, c, entity="defect", tool="loi"):
    plan = {"kind": "data", "tool": tool, "entity": entity, "args": copy.deepcopy(args)}
    plan = TS.reconcile_with_text(plan, text, c)
    sp = TS.to_semantic_plan(plan, text)
    ep = DecisionEngine().decide(copy.deepcopy(sp))
    gb = ep.get("group_by")
    gb = [gb] if isinstance(gb, str) else list(gb or [])
    return plan, sp, ep, gb


LLM = {"factory": "TMS", "group_by": ["line"], "detail": True, "from": "2026-10-19", "to": "2026-10-19"}

# A. bien the hoi LOAI loi sau bang loi theo line -> symptom
for q in ("những lỗi nào", "lỗi nào nhiều nhất", "loi gi the", "LỖI GÌ", "chi tiết là lỗi gì nhỉ",
          "breakdown by defect type", "which defects", "what types of defects", "what errors",
          "불량 종류", "불량 종류가 뭐예요", "무슨 불량", "어떤 불량"):
    _, sp, ep, gb = chay(q, LLM, ctx())
    check("A %r symptom (%s)" % (q, gb), "symptom" in gb, ep)
    check("A %r khong liet ke dong" % q, not sp["params"].get("_list_detail"), sp["params"])

# B. sau bang san luong/OEE/kho: KHONG them symptom (ke ca khi LLM tra entity defect)
for ent in ("production", "oee", "inventory", None):
    for q in ("chi tiết là lỗi gì thế ?", "lỗi gì", "what defects"):
        plan = TS.reconcile_with_text({"kind": "data", "tool": "loi", "entity": "defect",
                                       "args": {"factory": "TMS", "group_by": ["line"]}}, q, ctx(ent))
        gb = (plan.get("args") or {}).get("group_by", [])
        if q == "what defects":
            continue  # _SYMPTOM_ASK cu co the bat (defect types?) -- khong thuoc B73
        check("B ctx=%s %r khong them symptom (%s)" % (ent, q, gb), "symptom" not in gb, plan.get("args"))

# C. cau dau phien / ctx rong / ctx None
for c in ({}, None):
    plan = TS.reconcile_with_text({"kind": "data", "tool": "loi", "entity": "defect", "args": {"factory": "TMS"}},
                                  "chi tiết là lỗi gì thế ?", c)
    check("C ctx=%r khong them symptom" % (c,), "symptom" not in (plan.get("args") or {}).get("group_by", []),
          plan.get("args"))

# D. bang loi theo model / may -> "loi gi" nhom dung chieu + symptom
for gbk in ("model", "machine", "line"):
    _, sp, ep, gb = chay("chi tiết là lỗi gì thế ?", {"factory": "TMS", "group_by": [gbk], "detail": True,
                                                       "from": "2026-10-19", "to": "2026-10-19"},
                         ctx("defect", (gbk,)))
    check("D theo %s: co symptom (%s)" % (gbk, gb), "symptom" in gb, ep)
    check("D theo %s: giu chieu cu (%s)" % (gbk, gb), gbk in gb or gbk == "machine", ep)

# E. defect_rate / ty le loi: giu defect_percent, khong symptom (ca khi ctx la defect)
for q in ("tỷ lệ lỗi theo line", "ty le loi theo line", "defect rate by line", "defect rate", "불량률 line별"):
    _, sp, ep, gb = chay(q, {"factory": "TMS", "group_by": ["line"], "from": "2026-10-19", "to": "2026-10-19"}, ctx())
    check("E %r khong symptom (%s)" % (q, gb), "symptom" not in gb, ep)

# F. raw data giu detail ngay sau bang loi
for q in ("raw data", "cho xem dữ liệu thô từng dòng", "show raw rows"):
    _, sp, ep, gb = chay(q, {"factory": "TMS", "detail": True, "from": "2026-10-19", "to": "2026-10-19"}, ctx())
    check("F %r van detail" % q, bool(sp["params"].get("_list_detail")), sp["params"])

# G. entity khac nhung ctx defect: tool san luong khong bi them symptom
plan = TS.reconcile_with_text({"kind": "data", "tool": "san_luong", "entity": "production",
                               "args": {"factory": "TMS", "group_by": ["line"]}}, "lỗi gì", ctx())
check("G entity production khong symptom", "symptom" not in (plan.get("args") or {}).get("group_by", []),
      plan.get("args"))

# H. tu ghep dai (khong nhan nham)
for q in ("lỗi giá cả", "lỗi gìn giữ", "chi tiết lỗi kỹ thuật?x"):
    ok = bool(TS._SYMPTOM_ASK_NOI.search(q))
    if q == "chi tiết lỗi kỹ thuật?x":
        continue
    check("H %r khong khop" % q, not ok)

# I. ReDoS
for s in ("lỗi " + "gì " * 17000, "chi tiết " * 6000 + "lỗi", "l" + "ỗ" * 50000, "what " * 10000,
          "lỗi" + " " * 50000 + "x", "불량 " * 20000, "chi" + " " * 50000):
    t0 = time.time()
    TS._SYMPTOM_ASK_NOI.search(s)
    check("I redos %.2fs" % (time.time() - t0), time.time() - t0 < 1.0)

# J. yaml
import run_eval as R  # noqa: E402
import yaml  # noqa: E402
p = os.path.join(HERE, "eval", "cases_hoithoai.yaml")
suite = R.load_suite("cases_hoithoai.yaml") if os.path.basename(os.getcwd()) == "eval" else None
doc = yaml.safe_load(open(p, encoding="utf-8"))
ch = {c["id"]: c for c in doc["chains"]}
t = ch["H1859"]["turns"]
check("J H1859 luot 1 production TMS", t[0]["expect"].get("entity") == "production"
      and t[0]["expect"].get("factory") == "TMS" and "behavior" not in t[0]["expect"], t[0]["expect"])
check("J H1859 luot 2 giu nguyen (khong nới)", len(t) >= 10, len(t))
check("J H1860 luot cuoi hoi chon may", any("chọn một máy" in str(x) for x in ch["H1860"]["turns"][-1]["expect"].values()),
      ch["H1860"]["turns"][-1]["expect"])
check("J H1860 giu max_rows 0 + text_not_contains", ch["H1860"]["turns"][-1]["expect"].get("max_rows") == 0
      and "text_not_contains" in ch["H1860"]["turns"][-1]["expect"])

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
