# -*- coding: utf-8 -*-
"""KHOAN-MM-TOOL-V1: plan_metrics must honour the tool the LLM already chose (1B.5).

Bug (real chat 13/11 #3258): the selector correctly chose nhap_kho, but plan_metrics planned
every frame metric by its ontology entity, so plan_qty ran on san_luong (production) and the
answer showed a production table for a goods-receipt question.

Rule under test (expectations written from the brief, not from the code):
  - plan_metrics(frame, ontology, tools, prior_frame=None, runnable_entities=None, chosen_tool=None).
  - The chosen-tool rule is ACTIVE only when the chosen tool declares a metrics list in
    tools.yaml AND no frame metric's ontology entity equals the chosen tool's entity (the frame
    is about the chosen tool alone; its keys were tagged from another entity's schema, as in
    #3258 where the production schema supplied _frame_metrics [plan_qty, variance_qty]).
    Active: a listed key runs on the chosen tool itself; an unlisted key is NOT rerouted to
    another entity - it becomes unsupported {reason: ask_separately}.
  - INACTIVE (some metric entity equals the chosen tool's entity = a genuine multi-object
    frame, design 3.5), chosen tool declares no metrics list, unknown chosen name, or
    chosen_tool=None: previous behaviour unchanged.

(B) branch chosen and why: the offline count over the newest real-chat turns
(luot.jsonl of s2-d4-moi3-cand-1311, 53 unique turns) found 0 turns the active rule changes,
and the existing multi-metric e2e frames (loi + dung_may + oee questions) proved genuine
multi-object frames exist whose ticket tool is only the first metric's tool. So unlisted keys
keep the old rerouting in multi-object frames, and ask_separately applies only inside the
active single-object case - #3258's variance_qty lands there.

Mutations this suite must catch:
  U2 change (KHOAN-MM-VARIANCE-SUA-V1, GS E282 L2 extends E264): the old #3258 frame
  [plan_qty, variance_qty] now follows L2: plan_qty is listed by nhap_kho
  and runs on nhap_kho, so it counts as running on the chosen tool and the
  absorbed variance_qty companion is dropped instead of reported
  ask_separately. The NEW #3258 frame, where the LLM picks the new
  unreceived_docs metric (entity goods_receipt = the chosen tool's entity,
  served only by nhap_kho), keeps the E264 law: unreceived_docs runs on nhap_kho
  and the mistagged variance_qty companion is dropped instead of reported
  ask_separately (U2b); a foreign BASE key (defect_count, no formula) is
  not absorbed, so the frame stays multi-object and keeps the old entity
  routing (U2c). (GS E282 mo rong E264.)

  M1 drop the chosen-tool priority (ignore chosen_tool): U1, U2, E2E-3258 go red.
  M2 honour the chosen tool even for keys it does not list: U2 goes red.
  M3 drop the chosen_tool argument at the app.py call sites: E2E-3258 goes red.

Run (from Backend): python3 tests/test_mm_chosen_tool.py (the app-importing part needs the
usual groq_keys stub of the cut package, same as test_multi_metric_e2e.py).
"""
import copy
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.path.insert(0, HERE)
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false"})

import logging  # noqa: E402

logging.disable(logging.CRITICAL)

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:400],))


try:
    from app.planner import tool_selector as _ts
    from app.planner.domain_registry import get_registry
    from app.planner.multi_metric import plan_metrics
    ONTOLOGY = copy.deepcopy(get_registry()._doc)
    TOOLS = [dict(t) for t in _ts.tools()]
    _ERR = None
except Exception as e:  # noqa: BLE001
    ONTOLOGY, TOOLS, plan_metrics, _ERR = {}, [], None, repr(e)

check("setup: real ontology + tools load", _ERR is None and bool(TOOLS), _ERR)


def frame(metrics):
    return {"kind": "data", "chi_so": list(metrics),
            "thoi_gian": {"kieu": "ky_lich", "nguyen_van": "thang 11", "don_vi": "thang", "vi_tri": "nay"}}



def plan(metrics, chosen="__unset__", runnable=None):
    kw = {}
    if chosen != "__unset__":
        kw["chosen_tool"] = chosen
    if runnable is not None:
        kw["runnable_entities"] = runnable
    try:
        return plan_metrics(frame(metrics), ONTOLOGY, TOOLS, **kw)
    except TypeError:
        return None

def runs_of(plan):
    return [(r.get("metric"), r.get("tool")) for r in (plan or {}).get("runs") or []]


def unsup_of(plan):
    return [(u.get("name"), u.get("reason")) for u in (plan or {}).get("unsupported") or []]

if plan_metrics is not None:
    p = plan(["plan_qty"], chosen="nhap_kho")
    check("U1 {nhap_kho,[plan_qty]} -> 1 run on nhap_kho", runs_of(p) == [("plan_qty", "nhap_kho")] and unsup_of(p) == [] and p.get("clarify") is None, p)
    p = plan(["plan_qty", "variance_qty"], chosen="nhap_kho")
    check("U2 #3258 runs: only plan_qty, on nhap_kho (GS E282 L2)", runs_of(p) == [("plan_qty", "nhap_kho")], p)
    check("U2 #3258 unsupported: variance_qty dropped, no ask_separately (GS E282 extends E264)", unsup_of(p) == [], p)
    p = plan(["unreceived_docs", "variance_qty"], chosen="nhap_kho")
    check("U2b #3258 new law runs: unreceived_docs on nhap_kho only", runs_of(p) == [("unreceived_docs", "nhap_kho")], p)
    check("U2b #3258 new law: variance_qty dropped, no ask_separately", unsup_of(p) == [], p)
    p = plan(["unreceived_docs", "defect_count"], chosen="nhap_kho")
    check("U2c unreceived + foreign base key: multi-object routing as before", runs_of(p) == [("unreceived_docs", "nhap_kho"), ("defect_count", "loi")] and unsup_of(p) == [], p)
    p = plan(["actual_production_qty", "defect_count"], chosen="san_luong")
    check("U3 {san_luong,[actual,defect]} -> as before (san_luong + loi)", runs_of(p) == [("actual_production_qty", "san_luong"), ("defect_count", "loi")] and unsup_of(p) == [], p)
    p = plan(["plan_qty"])
    check("U4 chosen None {plan_qty} -> san_luong as before", runs_of(p) == [("plan_qty", "san_luong")], p)
    p = plan(["plan_qty", "variance_qty"], chosen=None)
    check("U4 chosen None #3258 frame -> both on san_luong as before", runs_of(p) == [("plan_qty", "san_luong"), ("variance_qty", "san_luong")], p)
    p = plan(["defect_count"], chosen="hoi_sau")
    check("U5 {hoi_sau,[defect_count]} -> loi as before (no metrics list)", runs_of(p) == [("defect_count", "loi")], p)
    p = plan(["plan_qty"], chosen="tool_khong_ton_tai")
    check("U6 unknown chosen tool -> san_luong as before", runs_of(p) == [("plan_qty", "san_luong")], p)
    p = plan(["plan_qty"], chosen="nhap_kho", runnable={"production"})
    check("U7 chosen nhap_kho not runnable -> ask_separately, no run", runs_of(p) == [] and unsup_of(p) == [("plan_qty", "ask_separately")], p)
    p = plan(["defect_count", "loss_minutes"], chosen="loi")
    check("U8 {loi,[defect,loss]} -> loi + dung_may as before", runs_of(p) == [("defect_count", "loi"), ("loss_minutes", "dung_may")], p)

try:
    from _mhm_p4p5_lib import LLM, appmod, hoi as _hoi_lib
    _E2E_ERR = None
except Exception as e:  # noqa: BLE001
    _E2E_ERR = repr(e)
check("e2e setup: harness imports", _E2E_ERR is None, _E2E_ERR)

if _E2E_ERR is None:
    PLANS = []
    ROWS = {
        "goods_receipt": [{"planQty": 4321, "totalPlanQty": 4321}],
        "production": [{"actualQty": 5843, "totalActualQty": 5843, "planQty": 6000, "totalPlanQty": 6000}],
        "defect": [{"defectQty": 7317, "totalDefectQty": 7317}],
    }

    async def fake_adapter(plan):
        PLANS.append(str(plan.get("entity")))
        return [dict(r) for r in ROWS.get(str(plan.get("entity")), [])]

    _hoi_lib("khoi tao")
    appmod.planner.data_adapter.execute = fake_adapter

    def scripted(tool, metrics, ky_text="thang 11"):
        return {"kind": "data", "tool": tool, "args": {},
                "khung": {"loai_cau": "data", "chi_so": list(metrics), "cum_ky_nguyen_van": ky_text,
                          "thoi_gian": {"kieu": "ky_lich", "nguyen_van": ky_text, "don_vi": "thang", "vi_tri": "nay"}}}

    cau3258 = "Tháng 11 purchase có bao nhiêu kế hoạch chưa nhập kho lần nào thế ?"
    LLM.xoa()
    LLM.dat("kế hoạch chưa nhập kho", scripted("nhap_kho", ["plan_qty", "variance_qty"]))
    del PLANS[:]
    r = _hoi_lib(cau3258, fac="DJVN", khung="bat", sid="mm-tool-3258")
    check("E2E-3258 status 200", r["status"] == 200, r["status"])
    check("E2E-3258 runs: goods_receipt only, no production table", PLANS == ["goods_receipt"], PLANS)
    LLM.xoa()
    LLM.dat("sản lượng và lỗi hôm nay", scripted("san_luong", ["actual_production_qty", "defect_count"], "hôm nay"))
    del PLANS[:]
    r2 = _hoi_lib("sản lượng và lỗi hôm nay", fac="TMS", khung="bat", sid="mm-tool-sl")
    check("E2E-SL status 200", r2["status"] == 200, r2["status"])
    check("E2E-SL runs as before: production + defect", sorted(PLANS) == ["defect", "production"], PLANS)

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
