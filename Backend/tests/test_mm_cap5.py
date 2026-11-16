# -*- coding: utf-8 -*-
"""KHOAN-MM-TRAN5-V1: the per-question metric cap (khung.max_metrics_per_question)
raised from 3 to 5 through ONE shared reader.

Law under test (brief KHOAN-MM-TRAN5-V1, owner decision E290 + GS E294):
  - The cap value lives only in ontology.khung.max_metrics_per_question. This
    suite never edits ontology.yaml: it sets the cap on deep copies of the
    ontology (plan level) or on the registry document in memory (app level),
    and restores everything it touches.
  - planner.multi_metric.frame_metric_limit is the single reader of the cap:
    plan_metrics enforces the value it returns and app._validate_frame_config
    validates the same value through it. No constant may stand in for the cap.
  - At cap 5, frames of 4 and 5 counted metrics run (vi/en/ko; same-tool,
    two-tool and computed variance / attainment combos); at cap 4 the same
    5-metric frames clarify again; 6 counted metrics at cap 5 still get the
    existing fixed too-many-metrics sentence, and run at cap 6.
  - Every number in an answer equals a number recomputed here from the
    hand-written fixture rows below (the fake MES), never a pinned literal
    copied from product output. Attainment is recomputed as
    actual / plan * 100 from the fixture rows, rounded the way a reader
    rounds a percentage to two decimals.
  - Readability: one table per metric run, in run order; the column carrying
    a metric's value bears a human label (not the raw API field name), and
    that label differs across vi/en/ko for the same metric.
  - 1-3 metric answers are byte-pinned to the root behaviour (chat_text
    measured on the root commit with this same harness; the workflow also
    diffed the full root vs patch responses and found them identical
    apart from the per-request id).

Canary mutations (each must turn this suite red):
  MA set the temp cap back to 3 -> every 4/5 case goes red.
  MB drop one metric from the merged runs -> the PLANS / table-count /
     per-table value checks go red.
  MC set the temp cap to 6 -> the 6-metric too-many cases go red.
  MD replace one cap-reading site with the constant 3 (the shared reader,
     or the startup check bypassing it) -> the 4/5 cases through that site
     go red (plan/e2e for the reader, the FRAME_CONFIG code cases for
     the startup check).

Run (from Backend): python3 tests/test_mm_cap5.py (the app-level part needs
the usual groq_keys stub of the cut package, same as test_mm_chosen_tool.py).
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


# ---------------------------------------------------------------- plan level
try:
    from app.planner import tool_selector as _ts
    from app.planner.domain_registry import get_registry
    from app.planner.multi_metric import frame_metric_limit, plan_metrics
    ONTOLOGY = copy.deepcopy(get_registry()._doc)
    TOOLS = [dict(t) for t in _ts.tools()]
    _PLAN_ERR = None
except Exception as e:  # noqa: BLE001
    ONTOLOGY, TOOLS, frame_metric_limit, plan_metrics = {}, [], None, None
    _PLAN_ERR = repr(e)
check("plan setup: registry, tools and the shared reader import", _PLAN_ERR is None and frame_metric_limit is not None, _PLAN_ERR)


def onto_with_limit(n):
    o = copy.deepcopy(ONTOLOGY)
    o.setdefault("khung", {})["max_metrics_per_question"] = n
    return o


def frame(keys):
    return {"chi_so": list(keys),
            "thoi_gian": {"kieu": "ky_lich", "nguyen_van": "hom nay", "don_vi": "ngay", "vi_tri": "nay"}}


def runs_of(res):
    return [(r.get("metric"), r.get("tool")) for r in (res or {}).get("runs") or []]


if plan_metrics is not None:
    # --- the shared reader returns the configured value, never a constant
    check("reader: returns the value written in the ontology copy",
          frame_metric_limit(ONTOLOGY) == ONTOLOGY["khung"]["max_metrics_per_question"],
          frame_metric_limit(ONTOLOGY))
    for n in (4, 5, 6):
        check("reader: copy with cap %d reads back %d" % (n, n), frame_metric_limit(onto_with_limit(n)) == n)
    for name, bad in (("missing khung", {}), ("khung not a dict", {"khung": None}),
                      ("missing key", {"khung": {}}), ("bool value", {"khung": {"max_metrics_per_question": True}}),
                      ("zero value", {"khung": {"max_metrics_per_question": 0}}),
                      ("negative value", {"khung": {"max_metrics_per_question": -1}}),
                      ("string value", {"khung": {"max_metrics_per_question": "5"}})):
        try:
            frame_metric_limit(bad)
            check("reader: %s is a ValueError" % name, False, "no error raised")
        except ValueError:
            check("reader: %s is a ValueError" % name, True)
    # --- combos: (keys, expected runs) -- expectations from tools.yaml routing
    SAME5 = (["plan_qty", "actual_production_qty", "good_qty", "avg_cycle_time", "takt_time"],
             [("plan_qty", "san_luong"), ("actual_production_qty", "san_luong"), ("good_qty", "san_luong"),
              ("avg_cycle_time", "san_luong"), ("takt_time", "san_luong")])
    SAME4 = (SAME5[0][:4], SAME5[1][:4])
    TWO5 = (["plan_qty", "actual_production_qty", "defect_count", "scrap_qty", "loss_minutes"],
            [("plan_qty", "san_luong"), ("actual_production_qty", "san_luong"), ("defect_count", "loi"),
             ("scrap_qty", "loi"), ("loss_minutes", "dung_may")])
    TWO4 = (["defect_count", "scrap_qty", "loss_minutes", "downtime_hours"],
            [("defect_count", "loi"), ("scrap_qty", "loi"), ("loss_minutes", "dung_may"),
             ("downtime_hours", "dung_may")])
    # variance_qty and plan_attainment_percent are computed from plan_qty and
    # actual_production_qty on the same tool/period, so under GS E282 L1 they
    # do not count: VAR5 counts 3, VAR7 counts 5.
    VAR5 = (["plan_qty", "actual_production_qty", "variance_qty", "plan_attainment_percent", "defect_count"],
            [("plan_qty", "san_luong"), ("actual_production_qty", "san_luong"), ("variance_qty", "san_luong"),
             ("plan_attainment_percent", "san_luong"), ("defect_count", "loi")])
    VAR7 = (VAR5[0] + ["loss_minutes", "oee"], VAR5[1] + [("loss_minutes", "dung_may"), ("oee", "oee")])
    SIX = (TWO5[0] + ["oee"], TWO5[1] + [("oee", "oee")])

    def plan(keys, limit):
        return plan_metrics(frame(keys), onto_with_limit(limit), TOOLS)

    for name, (keys, want) in (("same-tool 5", SAME5), ("two-tool 5", TWO5), ("variance 5 keys", VAR5),
                               ("variance 7 keys / 5 counted", VAR7), ("same-tool 4", SAME4), ("two-tool 4", TWO4)):
        r = plan(keys, 5)
        check("cap 5: %s runs in full" % name, runs_of(r) == want and r.get("clarify") is None, r)
    for name, (keys, want) in (("same-tool 4", SAME4), ("two-tool 4", TWO4), ("variance 5 keys (3 counted)", VAR5)):
        r = plan(keys, 4)
        check("cap 4: %s still runs" % name, runs_of(r) == want and r.get("clarify") is None, r)
    for name, (keys, _want) in (("same-tool 5", SAME5), ("two-tool 5", TWO5), ("variance 7 keys / 5 counted", VAR7)):
        r = plan(keys, 4)
        check("cap 4: %s clarifies too_many_metrics" % name,
              r.get("clarify") == "too_many_metrics" and r.get("runs") == [], r)
        r = plan(keys, 3)
        check("cap 3: %s clarifies too_many_metrics" % name,
              r.get("clarify") == "too_many_metrics" and r.get("runs") == [], r)
    r = plan(VAR5[0], 3)
    check("cap 3: variance 5 keys (3 counted, E282 L1) still runs as on the root",
          runs_of(r) == VAR5[1] and r.get("clarify") is None, r)
    r = plan(SIX[0], 5)
    check("cap 5: 6 counted metrics clarify too_many_metrics",
          r.get("clarify") == "too_many_metrics" and r.get("runs") == [], r)
    r = plan(SIX[0], 6)
    check("cap 6: the same 6 counted metrics run (the limit follows the config)",
          runs_of(r) == SIX[1] and r.get("clarify") is None, r)

# ---------------------------------------------------------------- app level
try:
    from _mhm_p4p5_lib import LLM, appmod, hoi as _hoi_lib
    _E2E_ERR = None
except Exception as e:  # noqa: BLE001
    _E2E_ERR = repr(e)
check("e2e setup: harness imports", _E2E_ERR is None, _E2E_ERR)

if _E2E_ERR is None:
    from app.ai import khung_tra_loi as _ktl
    from app.planner.domain_registry import get_registry as _greg

    _reg = _greg()
    _orig_khung = copy.deepcopy(_reg._doc.get("khung") or {})
    _validate = getattr(appmod, "_validate_frame_config", None)
    check("startup check exists on the app module", _validate is not None)

    def expect_validate(name, khung, want_code=None):
        _reg._doc["khung"] = copy.deepcopy(khung)
        try:
            _validate()
            check(name, want_code is None, "no error raised")
        except ValueError as e:
            check(name, want_code is not None and str(e) == want_code, str(e))
        finally:
            _reg._doc["khung"] = copy.deepcopy(_orig_khung)

    if _validate is not None:
        expect_validate("startup: the shipped config passes", _orig_khung)
        _k5 = copy.deepcopy(_orig_khung)
        _k5["max_metrics_per_question"] = 5
        expect_validate("startup: cap 5 in the config passes the shared reader", _k5)
        _kbad = copy.deepcopy(_orig_khung)
        _kbad.pop("max_metrics_per_question", None)
        expect_validate("startup: missing cap is the MISSING code", _kbad,
                        "FRAME_CONFIG_MISSING:KEY=khung.max_metrics_per_question")
        _kbad = copy.deepcopy(_orig_khung)
        _kbad["max_metrics_per_question"] = 0
        expect_validate("startup: cap 0 is the INVALID code", _kbad,
                        "FRAME_CONFIG_INVALID:KEY=khung.max_metrics_per_question:VALUE=0")
        _kbad = copy.deepcopy(_orig_khung)
        _kbad["max_metrics_per_question"] = "5"
        expect_validate("startup: cap as text is the INVALID code", _kbad,
                        "FRAME_CONFIG_INVALID:KEY=khung.max_metrics_per_question:VALUE='5'")
    # --- fake MES fixture (hand-written rows); every expected number below is
    # recomputed from these rows, never copied from an answer.
    ROWS = {
        "production": [{"actualQty": 5843, "totalActualQty": 5843, "planQty": 6000, "totalPlanQty": 6000}],
        "defect": [{"defectQty": 7317, "totalDefectQty": 7317}],
        "loss_time": [{"lossMinutes": 4129, "totalLossMinutes": 4129}],
        "oee": [{"oee": 66.12, "oa": 80.0, "op": 90.0, "oq": 92.0}],
    }
    EXP = {
        "actual_production_qty": ROWS["production"][0]["totalActualQty"],
        "plan_qty": ROWS["production"][0]["totalPlanQty"],
        "defect_count": ROWS["defect"][0]["totalDefectQty"],
        "loss_minutes": ROWS["loss_time"][0]["totalLossMinutes"],
        "oee": ROWS["oee"][0]["oee"],
    }
    EXP_ATT = round(EXP["actual_production_qty"] / EXP["plan_qty"] * 100, 2)
    FIELD_OF = {"actual_production_qty": "totalActualQty", "plan_qty": "totalPlanQty",
                "defect_count": "totalDefectQty", "loss_minutes": "lossMinutes", "oee": "oee"}
    ENTITY_OF = {"actual_production_qty": "production", "plan_qty": "production", "defect_count": "defect",
                 "loss_minutes": "loss_time", "oee": "oee"}
    PLANS = []
    _hoi_lib("khoi tao")

    async def fake_adapter(plan):
        PLANS.append(str(plan.get("entity")))
        return [dict(r) for r in ROWS.get(str(plan.get("entity")), [])]

    appmod.planner.data_adapter.execute = fake_adapter

    def period(text, unit="ngay"):
        return {"kieu": "ky_lich", "nguyen_van": text, "don_vi": unit, "vi_tri": "nay"}

    def scripted(tool, metrics, ky_text):
        return {"kind": "data", "tool": tool, "args": {},
                "khung": {"loai_cau": "data", "chi_so": list(metrics), "cum_ky_nguyen_van": ky_text,
                          "thoi_gian": period(ky_text)}}

    def ask(tag, cau, tool, metrics, ky_text, loc="vi"):
        LLM.xoa()
        LLM.dat(ky_text, scripted(tool, metrics, ky_text))
        del PLANS[:]
        return _hoi_lib(cau, loc=loc, fac="TMS", khung="bat", sid="cap5-" + tag)

    def tables(res):
        return [b for b in (res["body"].get("blocks") or []) if isinstance(b, dict) and b.get("type") == "table"]

    def table_values(tab):
        out = []
        for row in tab.get("rows") or []:
            out.extend(v for v in row.values() if isinstance(v, (int, float)))
        return out

    def value_label(tab, field):
        for c in tab.get("columns") or []:
            if c.get("key") == field:
                return c.get("label")
        return None

    def expect_answer(tag, res, metrics):
        check(tag + ": status 200", res["status"] == 200, res["status"])
        check(tag + ": one tool run per metric, in frame order",
              PLANS == [ENTITY_OF[m] for m in metrics], PLANS)
        tabs = tables(res)
        check(tag + ": one table per metric", len(tabs) == len(metrics), len(tabs))
        labels = {}
        for i, m in enumerate(metrics):
            if i >= len(tabs):
                break
            check("%s: table %d carries the %s number from the fixture" % (tag, i + 1, m),
                  EXP[m] in table_values(tabs[i]), table_values(tabs[i]))
            labels[m] = value_label(tabs[i], FIELD_OF[m])
            if m != "oee":  # the oee template labels its column with the field name itself
                check("%s: %s value column has a human label, not the field name" % (tag, m),
                      isinstance(labels[m], str) and bool(labels[m]) and labels[m] != FIELD_OF[m], labels[m])
        return labels
    # the whole e2e part runs with the cap raised to 5 on the registry
    # document in memory (the temp config copy); the file is never touched.
    _reg._doc["khung"] = copy.deepcopy(_orig_khung)
    _reg._doc["khung"]["max_metrics_per_question"] = 5
    try:
        lab_vi = expect_answer("E5 vi 5 metrics, 4 tools",
                               ask("e5vi", "san luong, ke hoach, loi, dung may, oee hom nay", "san_luong",
                                   ["actual_production_qty", "plan_qty", "defect_count", "loss_minutes", "oee"], "hom nay"),
                               ["actual_production_qty", "plan_qty", "defect_count", "loss_minutes", "oee"])
        r = ask("e5vi-att", "san luong va ke hoach hom nay", "san_luong",
                ["actual_production_qty", "plan_qty"], "hom nay")
        _tabs = tables(r)
        check("E5 vi: attainment recomputed from the fixture rows appears in the production tables",
              len(_tabs) == 2 and all(EXP_ATT in table_values(t) for t in _tabs),
              [table_values(t) for t in _tabs])
        lab_en = expect_answer("E4 en 4 metrics, 4 tools",
                               ask("e4en", "defects, downtime, oee and output today", "loi",
                                   ["defect_count", "loss_minutes", "oee", "actual_production_qty"], "today", loc="en"),
                               ["defect_count", "loss_minutes", "oee", "actual_production_qty"])
        lab_ko = expect_answer("E4 ko 4 metrics, 4 tools",
                               ask("e4ko", "불량, 가동 중지, oee와 생산 오늘", "loi",
                                   ["defect_count", "loss_minutes", "oee", "actual_production_qty"], "오늘", loc="ko"),
                               ["defect_count", "loss_minutes", "oee", "actual_production_qty"])
        for m in ("defect_count", "loss_minutes", "actual_production_qty"):
            check("labels for %s differ across vi/en/ko (label follows the question language)" % m,
                  len({lab_vi.get(m), lab_en.get(m), lab_ko.get(m)}) == 3,
                  (lab_vi.get(m), lab_en.get(m), lab_ko.get(m)))
        # 6 counted metrics at cap 5: the existing fixed too-many sentence, no runs
        for loc, cau, ky in (("vi", "san luong ke hoach loi phe pham dung may oee hom nay", "hom nay"),
                             ("en", "output plan defects scrap downtime oee today", "today")):
            r = ask("e6" + loc, cau, "san_luong",
                    ["actual_production_qty", "plan_qty", "defect_count", "scrap_qty", "loss_minutes", "oee"], ky, loc=loc)
            check("E6 %s: 6 metrics at cap 5 -> no tool run, no table" % loc,
                  PLANS == [] and tables(r) == [], (PLANS, len(tables(r))))
            check("E6 %s: answer is the existing too-many-metrics sentence" % loc,
                  (r["body"].get("chat_text") or "") == _ktl.cau("multi_clarify_too_many_metrics", loc),
                  r["body"].get("chat_text"))
        # 1-3 metrics: byte-pinned chat_text measured on the root commit
        PIN_LOI = "**Lỗi** · TMS · hôm nay 21/10/2026, tính đến 15:20 — kỳ đang mở\n\nnhan xet gia"
        PIN_SL = "**Sản lượng** · TMS · hôm nay 21/10/2026, tính đến 15:20 — kỳ đang mở\n\nnhan xet gia"
        for tag, cau, tool, metrics, pin in (
                ("m1", "loi hom nay", "loi", ["defect_count"], PIN_LOI),
                ("m2", "loi va dung may hom nay", "loi", ["defect_count", "loss_minutes"], PIN_LOI),
                ("m3", "loi dung may oee hom nay", "loi", ["defect_count", "loss_minutes", "oee"], PIN_LOI),
                ("m3b", "san luong ke hoach loi hom nay", "san_luong",
                 ["actual_production_qty", "plan_qty", "defect_count"], PIN_SL)):
            r = ask(tag, cau, tool, metrics, "hom nay")
            check("%s: chat_text byte-identical to the root" % tag,
                  (r["body"].get("chat_text") or "") == pin, r["body"].get("chat_text"))
            check("%s: runs and tables unchanged" % tag,
                  PLANS == [ENTITY_OF[m] for m in metrics] and len(tables(r)) == len(metrics),
                  (PLANS, len(tables(r))))
            check("%s: every metric number present" % tag,
                  all(any(EXP[m] in table_values(t) for t in tables(r)) for m in metrics),
                  [table_values(t) for t in tables(r)])
    finally:
        _reg._doc["khung"] = copy.deepcopy(_orig_khung)

print("KHOAN-MM-TRAN5-V1 test_mm_cap5: %d/%d DAT" % (total - fails, total) if fails == 0
      else "KHOAN-MM-TRAN5-V1 test_mm_cap5: HONG %d/%d" % (fails, total))
sys.exit(1 if fails else 0)
