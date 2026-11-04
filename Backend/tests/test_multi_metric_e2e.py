# -*- coding: utf-8 -*-
"""3.5 NHIEU end-to-end acceptance (design section 6, 7, 8) - written BEFORE the code; the coding lane must NOT edit it.

Path under test: chat sentence -> POST /analyze -> tool_select LLM (SCRIPTED frame, 0 Groq) -> tier-1 kiem_khung ->
plan_metrics -> N tool runs (FAKE tools) -> one answer. Everything outside is faked through tests/_mhm_p4p5_lib.py
(Groq scripted, MES server, clock) plus a fake data adapter that records every plan and returns a sentinel number per
entity, so "the number came from the tool" is observable and the answer text is never the oracle for numbers.

Contract observed (design section 6):
  - flag HIEU_CAU_KHUNG=bat, frame lists >= 2 metrics -> one tool run per metric that has a tool, same period, same filters;
    the answer has one part (table block) per run, in the LLM order, then names every unsupported item (verbatim user text)
    -> nothing is dropped silently.
  - frame with a chua_hieu "ky" (different periods) or no period and no previous turn -> ask again: ZERO tool runs.
  - bare "Dung may ?" after a "loi 20/10" turn -> inherits 20/10 from the previous frame of the same session.
  - flag tat (default) -> byte-identical to prod: a multi-metric sentence still returns ONE metric (known limit, design N1);
    flag bong -> same answer as tat.

Sentinels (fake tool output, raw row values): defect 7317 | loss_time 4129 | production 5843 | oee 66.12.
Sentences that had no period in the design list ("defect count, humidity", "dung may va loi") carry one ("today",
"hom nay") because the design (section 5) says a sentence with no period and no previous turn is asked again; the
no-period behaviour has its own case E06b.

Mutation for the grader: M1 drop unsupported -> E01..E06 red; M2 only runs[0] -> E07, E08, E10, E11 red;
M3 tool-less key in runs -> E12 (oee with its tool hidden) red.

Run (from Backend): ../.venv/bin/python tests/test_multi_metric_e2e.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _mhm_p4p5_lib import LLM, appmod, check, dat_mes, hoi, ket  # noqa: E402,F401  (ket is not used: custom last line below)
import _mhm_p4p5_lib as L  # noqa: E402

try:
    from app.planner import multi_metric as _mm  # noqa: E402,F401
    MODULE_ERR = None
except Exception as e:  # noqa: BLE001 - not written yet: the cases still run and show what the answer lacks
    MODULE_ERR = repr(e)

SENT = {"defect": 7317, "loss_time": 4129, "production": 5843, "oee": 66.12}
ROWS = {
    "defect": [{"defectQty": 7317, "totalDefectQty": 7317}],
    "loss_time": [{"lossMinutes": 4129, "totalLossMinutes": 4129}],
    "production": [{"actualQty": 5843, "totalActualQty": 5843, "planQty": 6000, "totalPlanQty": 6000}],
    "oee": [{"oee": 66.12, "oa": 80.0, "op": 90.0, "oq": 92.0}],
}
TOOL_OF = {"defect": "loi", "loss_time": "dung_may", "production": "san_luong", "oee": "oee"}
KEY_OF = {"defect": "defect_count", "loss_time": "loss_minutes", "production": "actual_production_qty", "oee": "oee"}
PLANS = []
hoi("khoi tao")   # builds the TestClient once, then the fake adapter replaces the real tools


async def fake_adapter(plan):
    PLANS.append(str(plan.get("entity")))
    return [dict(r) for r in ROWS.get(str(plan.get("entity")), [])]


def period_vi(text, unit="ngay", pos="nay"):
    return {"kieu": "ky_lich", "nguyen_van": text, "don_vi": unit, "vi_tri": pos}


def llm_frame(entities, ky, unknown=(), unclear=(), tool_entity=None):
    """Scripted tool_select JSON: the way a real LLM fills the schema (design section 2-3)."""
    ents = list(entities)
    tool = TOOL_OF[tool_entity or (ents[0] if ents else "defect")]
    khung = {"loai_cau": "data", "chi_so": [KEY_OF[e] for e in ents]}
    chua = [{"nguyen_van": t, "loai": "chi_so"} for t in unknown] + [{"nguyen_van": t, "loai": l} for t, l in unclear]
    if chua:
        khung["chua_hieu"] = chua
    if ky is not None:
        khung["cum_ky_nguyen_van"] = ky[0]
        khung["thoi_gian"] = ky[1]
    else:
        khung["thoi_gian"] = {"kieu": "khong_co"}
    return {"kind": "data", "tool": tool, "args": {}, "khung": khung}


def tables(res):
    return [b for b in (res["body"].get("blocks") or []) if isinstance(b, dict) and b.get("type") == "table"]


def table_values(res):
    out = []
    for t in tables(res):
        for row in t.get("rows") or []:
            out.extend(v for v in row.values() if isinstance(v, (int, float)))
    return out


def text_all(res):
    parts = [str(b.get("content") or "") for b in (res["body"].get("blocks") or []) if isinstance(b, dict) and b.get("type") != "table"]
    return "\n".join(parts) + "\n" + str(res["body"].get("chat_text") or "")


def sources(res):
    return [b for b in (res["body"].get("blocks") or []) if isinstance(b, dict) and b.get("type") == "source"]


def ask(cau, entities, ky, khung="bat", unknown=(), unclear=(), loc="vi", fac="TMS", sid=None, tool_entity=None):
    LLM.xoa()
    LLM.dat(cau, llm_frame(entities, ky, unknown, unclear, tool_entity))
    del PLANS[:]
    return hoi(cau, loc=loc, fac=fac, khung=khung, sid=sid)


def expect_parts(name, res, entities, unknown=()):
    """N parts with the fake tool's number, in order, each tool run exactly once, every unknown named verbatim."""
    check(name + " [200]", res["status"] == 200, res["status"])
    check(name + " [tool runs = %r in LLM order]" % (entities,), PLANS == list(entities), PLANS)
    vals = table_values(res)
    for e in entities:
        check(name + " [number from tool for %s]" % e, SENT[e] in vals, vals)
    check(name + " [one table per run]", len(tables(res)) == len(entities), len(tables(res)))
    pos = [vals.index(SENT[e]) if SENT[e] in vals else -1 for e in entities]
    check(name + " [parts in LLM order]", pos == sorted(pos) and -1 not in pos, pos)
    txt = text_all(res)
    for u in unknown:
        check(name + " [unsupported named verbatim: %s]" % u, u in txt, txt[:300])


appmod.planner.data_adapter.execute = fake_adapter
TODAY = ("hôm nay", period_vi("hôm nay"))

# ============ E01-E04 vi: the four punctuation / conjunction forms that broke V2-V4 (same frame, different surface)
for cid, cau in (("E01", "lỗi, độ ẩm hôm nay"), ("E02", "lỗi; độ ẩm hôm nay"), ("E03", "lỗi hay độ ẩm hôm nay"),
                 ("E04", "lỗi hoặc độ ẩm hôm nay")):
    r = ask(cau, ["defect"], TODAY, unknown=["độ ẩm"])
    expect_parts("%s %r" % (cid, cau), r, ["defect"], unknown=["độ ẩm"])
# ============ E05 ko, E06 en
r = ask("불량 수량과 온습도 이번 주", ["defect"], ("이번 주", period_vi("이번 주", "tuan", "nay")), unknown=["온습도"], loc="ko")
expect_parts("E05 ko 불량 수량과 온습도 이번 주", r, ["defect"], unknown=["온습도"])
r = ask("defect count, humidity today", ["defect"], ("today", period_vi("today")), unknown=["humidity"], loc="en")
expect_parts("E06 en defect count, humidity today", r, ["defect"], unknown=["humidity"])
# E06b the literal design sentence has no period: ask again, never "this month"
r = ask("defect count, humidity", ["defect"], None, unknown=["humidity"], loc="en")
check("E06b no period and no previous turn -> asked again, 0 tool runs", PLANS == [] and r["status"] == 200, PLANS)
check("E06b no invented number", not table_values(r), table_values(r))

# ============ E07-E09 two tools
r = ask("lỗi và dừng máy hôm nay", ["defect", "loss_time"], TODAY)
expect_parts("E07 lỗi và dừng máy hôm nay", r, ["defect", "loss_time"])
r = ask("dừng máy và lỗi hôm nay", ["loss_time", "defect"], TODAY)
expect_parts("E08 dừng máy và lỗi hôm nay (reverse order kept)", r, ["loss_time", "defect"])
r = ask("lỗi và dừng máy hôm nay", ["defect", "loss_time"], TODAY, fac="DJVN")
expect_parts("E09 DJVN lỗi và dừng máy hôm nay", r, ["defect", "loss_time"])
check("E09 DJVN: source blocks say DJVN", sources(r) and all(s.get("factory") == "DJVN" for s in sources(r)),
      [s.get("factory") for s in sources(r)])
r = ask("불량 수량과 가동 중지 이번 주", ["defect", "loss_time"], ("이번 주", period_vi("이번 주", "tuan", "nay")), loc="ko")
check("E09-ko two tools in ko: both numbers", {SENT["defect"], SENT["loss_time"]} <= set(table_values(r)),
      table_values(r))

# ============ E10 bare "Dung may ?" after the 20/10 defect turn: period inherited, same session
SID = "e2e-nhieu-10"
LLM.xoa()
LLM.dat("lỗi ngày 20/10", llm_frame(["defect"], ("ngày 20/10", {"kieu": "ngay_ten", "nguyen_van": "ngày 20/10", "ngay_nguyen_van": "20/10"})))
del PLANS[:]
r1 = hoi("lỗi ngày 20/10", khung="bat", sid=SID)
check("E10a first turn answers defect 20/10", SENT["defect"] in table_values(r1), table_values(r1))
# 1B: the previous period is inherited from the session context (last_time_*), written by the real system through
# extract_and_save_context (needs a DB, a no-op in the fake Ctx), so the test sets what turn 1 would have saved.
L.Ctx.gan(SID, {"last_time_from": "2026-10-20", "last_time_to": "2026-10-20", "factory_code": "FAC01", "last_entity": "defect"})
LLM.xoa()
LLM.dat("dừng máy ?", llm_frame(["loss_time"], None))
del PLANS[:]
r2 = hoi("Dừng máy ?", khung="bat", sid=SID)
check("E10b bare question runs loss_time with the number from the tool", PLANS == ["loss_time"] and SENT["loss_time"] in table_values(r2),
      (PLANS, table_values(r2)))
per = [s.get("period") for s in sources(r2)]
check("E10c inherited period = 2026-10-20", per and all(p and p.get("from") == "2026-10-20" and p.get("to") == "2026-10-20" for p in per), per)
# bare question with NO previous turn: ask, no tool, no "this month"
LLM.xoa()
LLM.dat("dừng máy ?", llm_frame(["loss_time"], None))
del PLANS[:]
r3 = hoi("Dừng máy ?", khung="bat", sid="e2e-nhieu-10-moi")
check("E10d bare question, fresh session -> asked again, 0 tool runs", PLANS == [] and not table_values(r3), (PLANS, table_values(r3)))

# ============ E11 three metrics (three tools)
r = ask("lỗi, dừng máy, oee hôm nay", ["defect", "loss_time", "oee"], TODAY)
expect_parts("E11 lỗi, dừng máy, oee hôm nay", r, ["defect", "loss_time", "oee"])

# ============ E12 a key whose tool does not exist is named, never run (tool hidden through the planner's tool list)
from app.planner import tool_selector as _ts  # noqa: E402

_tools_goc = _ts.tools
_ts.tools = lambda: [t for t in _tools_goc() if t.get("name") != "oee"]
try:
    r = ask("lỗi và oee hôm nay", ["defect", "oee"], TODAY)
    check("E12 tool-less metric is not run: only defect executed", PLANS == ["defect"], PLANS)
    check("E12 defect number present", SENT["defect"] in table_values(r), table_values(r))
    check("E12 oee is named as not supported (not silently dropped)", "oee" in text_all(r).lower(), text_all(r)[:300])
    check("E12 no invented oee number", 66.12 not in table_values(r), table_values(r))
finally:
    _ts.tools = _tools_goc

# ============ E13 different period per metric -> ask again
r = ask("lỗi hôm nay và dừng máy tuần trước", ["defect", "loss_time"], TODAY, unclear=[("tuần trước", "ky")])
check("E13 different periods -> 0 tool runs, no number", PLANS == [] and not table_values(r), (PLANS, table_values(r)))
check("E13 answer is a question (status 200, some text)", r["status"] == 200 and len(text_all(r).strip()) > 0)

# ============ E14 flags: tat and bong give the old single-metric answer
r_tat = ask("lỗi và dừng máy hôm nay", ["defect", "loss_time"], TODAY, khung=None)
# retired 1B: "flag tat -> ONE metric only (known limit N1)" and "flag bong -> same tool runs as tat" asserted the old
# default-off behaviour; HIEU_CAU_KHUNG is no longer read, so tat / bong / unset all give the multi-metric answer.
check("E14 flag tat (ignored since 1B): both metrics run, one tool run each", sorted(PLANS) == ["defect", "loss_time"], PLANS)
r_bong = ask("lỗi và dừng máy hôm nay", ["defect", "loss_time"], TODAY, khung="bong")
check("E14 flag bong (ignored since 1B): same two tool runs as tat", sorted(PLANS) == ["defect", "loss_time"], PLANS)
check("E14 flag bong: same answer text as tat", (r_bong["body"].get("chat_text") or "") == (r_tat["body"].get("chat_text") or ""),
      (r_bong["body"].get("chat_text"), r_tat["body"].get("chat_text")))
r_one = ask("lỗi hôm nay", ["defect"], TODAY, khung=None)
r_one_bat = ask("lỗi hôm nay", ["defect"], TODAY, khung="bat")
check("E14 single metric: tat and bat give the same tool run and the same number",
      table_values(r_one) == table_values(r_one_bat) and SENT["defect"] in table_values(r_one_bat), (table_values(r_one), table_values(r_one_bat)))
check("E14 single metric: tat and bat give the same answer text", (r_one["body"].get("chat_text") or "") == (r_one_bat["body"].get("chat_text") or ""),
      (r_one["body"].get("chat_text"), r_one_bat["body"].get("chat_text")))

check("module app.planner.multi_metric importable (reason for red when missing)", MODULE_ERR is None, MODULE_ERR)

print("%s — %d loi / %d ca" % ("DAT" if L.HONG == 0 else "HONG", L.HONG, L.DAT + L.HONG))
sys.exit(1 if L.HONG else 0)
