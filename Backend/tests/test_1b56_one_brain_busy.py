# -*- coding: utf-8 -*-
"""1B.5 + 1B.6 (one brain): no regex gate overrides the LLM verdict; a rate-limited Groq gives "overloaded", never a
period menu.

Zero Groq / MES / DB / Redis: groq_keys.chat_async and soonest_wait are fakes.
Cases:
  R1 every key limited, soonest key free within the cap -> wait, exactly ONE retry, plan returned
  R2 soonest key beyond the cap -> no retry (1 call), select None, failure 429 with retry_in = the wait
  R3 network error -> no retry, failure code busy; JSON broken / invalid plan -> failure json_hong / invalid
  R4 LLM_BUSY_WAIT_CAP_S=0 -> never waits
  E1 /analyze under 429 (vi / en / ko, with and without a period) -> "overloaded, resend in N s", retry_in = N,
     no needs_period, no MES call, ONE LLM call, the question kept as previous_question
  E2 /analyze with an unusable plan -> ask back (needs_clarification), no period menu
  G1 chart: about_result + khung.hien_thi.bieu_do in a session WITH a stored table (get_last_result) -> chart branch;
     the same verdict in a session WITHOUT a table -> clarify topic (E51 #7); the word "biểu đồ" with an LLM chat
     verdict and no bieu_do -> no chart branch (the LLM verdict stands)
  G2 top N: direction only from the checked khung.sap_xep (tang -> asc, giam -> desc, none -> no order)
  G3 answer to an ask-back for the factory keeps the asked question's period frame (any kind); an ask-back for the
     period does not
  S1 source: the removed gates are not called on the data path any more (ep_doi_chieu, ep_khoi_chat,
     chinh_theo_bang_cu, out_of_scope, capability, no-tool, reference rewrite, E3, pre-LLM rule routes)
  S2 the ONE_BRAIN / HIEU_CAU_* flags are not read any more
  M  mutations: retry twice / show the period menu on 429 -> named cases go red
Run: python tests/test_1b56_one_brain_busy.py (from Backend, venv python). Last line "DAT - 0 loi / N ca"."""
import asyncio
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, HERE)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
        "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN", "LLM_BUSY_WAIT_CAP_S", "ONE_BRAIN"]:
    os.environ.pop(_k, None)
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false", "API_KEYS": "khoa-thu-1b56", "RATE_LIMIT": "100000",
    "ALLOW_ORIGINS": "http://localhost", "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://t:x@127.0.0.1:1/khong_co",
    "GROQ_API_KEYS": "gsk_fake_1b56",
})

from app.planner import tool_selector as ts  # noqa: E402
from app.ai import groq_keys  # noqa: E402

LOI = []
CA = [0]
CALLS = []
MODE = {"fail": None, "wait": 0.0, "ok_after": None, "reply": None}
SLEEPS = []

PLAN = {"kind": "data", "tool": "san_luong", "args": {"factory": "FAC01"},
        "khung": {"loai_cau": "data", "thoi_gian": {"kieu": "ky_lich", "don_vi": "ngay", "vi_tri": "truoc",
                                                    "nguyen_van": "hom qua"}}}


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


def _limited():
    e = RuntimeError("Toan bo 1 key Groq dang bi gioi han (key som nhat con 20s): rate limit")
    e.failure_kind = "all_limited"
    return e


async def fake_chat(payload, timeout=None):
    CALLS.append(payload)
    if MODE["ok_after"] is not None and len(CALLS) > MODE["ok_after"]:
        return {"choices": [{"message": {"content": json.dumps(PLAN)}, "finish_reason": "stop"}]}
    if MODE["reply"] is not None:
        return {"choices": [{"message": {"content": json.dumps(MODE["reply"])}, "finish_reason": "stop"}]}
    f = MODE["fail"]
    if f == "429":
        raise _limited()
    if f == "network":
        e = RuntimeError("Khong goi duoc Groq: ConnectError")
        e.failure_kind = "network"
        raise e
    if f == "json":
        return {"choices": [{"message": {"content": "not json"}, "finish_reason": "stop"}]}
    if f == "invalid":
        return {"choices": [{"message": {"content": json.dumps({"kind": "data", "tool": "khong_co_cong_cu_nay"})},
                             "finish_reason": "stop"}]}
    return {"choices": [{"message": {"content": json.dumps(PLAN)}, "finish_reason": "stop"}]}


groq_keys.chat_async = fake_chat
groq_keys.has_keys = lambda: True
groq_keys.soonest_wait = lambda: MODE["wait"]

_real_sleep = asyncio.sleep


async def fake_sleep(s, *a, **k):
    SLEEPS.append(s)
    await _real_sleep(0)


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def select(fail, wait=0.0, ok_after=None, text="san luong TMS hom qua"):
    CALLS.clear()
    SLEEPS.clear()
    MODE.update(fail=fail, wait=wait, ok_after=ok_after)
    asyncio.sleep = fake_sleep
    try:
        return run(_select_and_failure(text))
    finally:
        asyncio.sleep = _real_sleep


async def _select_and_failure(text):
    # the failure is a ContextVar of the request task: read it inside the same task
    plan = await ts.select(text, {"factory_code": "FAC01"}, "vi")
    return plan, ts.select_failure()


# R1
plan, fail = select("429", wait=3.0, ok_after=1)
check("R1_one_retry", len(CALLS) == 2, "calls=%d" % len(CALLS))
check("R1_waited_soonest", SLEEPS and 3.0 <= SLEEPS[0] <= 3.5, str(SLEEPS))
check("R1_plan", isinstance(plan, dict) and plan.get("tool") == "san_luong", str(plan)[:200])
check("R1_no_failure", fail is None, str(fail))

# R2
plan, fail = select("429", wait=20.0)
check("R2_no_retry_beyond_cap", len(CALLS) == 1 and not SLEEPS, "calls=%d sleeps=%s" % (len(CALLS), SLEEPS))
check("R2_none", plan is None, str(plan)[:200])
check("R2_failure_429", isinstance(fail, dict) and fail.get("code") == "429" and fail.get("retry_in") == 20, str(fail))
plan, fail = select("429", wait=3.0)
check("R2_still_limited_after_retry", len(CALLS) == 2 and plan is None and (fail or {}).get("code") == "429",
      "calls=%d %s" % (len(CALLS), fail))

# R3
plan, fail = select("network")
check("R3_network_busy", len(CALLS) == 1 and plan is None and (fail or {}).get("code") in ts.BUSY_CODES, str(fail))
plan, fail = select("json")
check("R3_json_hong", plan is None and (fail or {}).get("code") == "json_hong", str(fail))
plan, fail = select("invalid")
check("R3_invalid", plan is None and (fail or {}).get("code") == "invalid", str(fail))
check("R3_unclear_not_busy", "json_hong" not in ts.BUSY_CODES and "invalid" not in ts.BUSY_CODES)

# R4
os.environ["LLM_BUSY_WAIT_CAP_S"] = "0"
plan, fail = select("429", wait=1.0)
check("R4_cap_zero_no_wait", len(CALLS) == 1 and not SLEEPS, "calls=%d %s" % (len(CALLS), SLEEPS))
os.environ.pop("LLM_BUSY_WAIT_CAP_S")

# E1 / E2 through /analyze
from fastapi.testclient import TestClient  # noqa: E402
from _goi_analyze import goi_analyze  # noqa: E402
import app.app as appmod  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402

MES_CALLS = []


async def _no_mes(*a, **k):
    MES_CALLS.append(a[:2])
    raise AssertionError("MES called")


mes_gateway.request = _no_mes
client = TestClient(appmod.app)
KEY = os.environ["API_KEYS"]


def ask(text, locale="vi", session="s-1b56", token=None):
    CALLS.clear()
    _ctx_ask = {"locale": locale, "factoryCode": "TMS", "session_id": session}
    if token:
        _ctx_ask["mesToken"] = token
    r = goi_analyze(client, "/analyze", json={"input": text, "context": _ctx_ask},
                    headers={"Authorization": "Bearer " + KEY})
    try:
        return r.status_code, r.json()
    except Exception:  # noqa: BLE001
        return r.status_code, {"raw": r.text[:300]}


BUSY_WORD = {"vi": "quá tải", "en": "overloaded", "ko": "과부하"}
MODE.update(fail="429", wait=20.0, ok_after=None)
for loc, q in (("vi", "sản lượng TMS hôm qua"), ("vi", "sản lượng TMS"), ("vi", "theo từng line"),
               ("en", "show TMS output"), ("ko", "TMS 생산량")):
    code, js = ask(q, loc, session="s-1b56-" + loc)
    txt = str(js.get("chat_text") or "")
    tag = "%s:%s" % (loc, q)
    check("E1_http_200 " + tag, code == 200, "%s %s" % (code, str(js)[:300]))
    check("E1_busy_text " + tag, BUSY_WORD[loc] in txt and "20" in txt, txt[:200])
    check("E1_retry_in " + tag, js.get("retry_in") == 20, str(js.get("retry_in")))
    check("E1_no_period_menu " + tag, not js.get("needs_period") and js.get("intent", {}).get("source") == "llm_busy",
          str(js)[:300])
    check("E1_one_llm_call " + tag, len(CALLS) == 1, "calls=%d" % len(CALLS))
check("E1_no_mes", MES_CALLS == [], str(MES_CALLS))

MODE.update(fail="invalid")
code, js = ask("sản lượng TMS hôm qua", "vi", session="s-1b56-inv")
check("E2_ask_back", code == 200 and js.get("needs_clarification") is True and not js.get("needs_period")
      and js.get("intent", {}).get("source") == "llm_unclear", str(js)[:300])
check("E2_no_mes", MES_CALLS == [], str(MES_CALLS))

# G1 chart decided by the LLM frame. E51 #7: the chart session HAS a stored
# table (the app reads it through get_last_result, B102 one source); a session
# without one asks back which data to chart instead of rendering.
from app.cache.redis_cache import cache as _rc_g1  # noqa: E402
_real_last_g1 = _rc_g1.get_last_result


async def _last_g1(session_id):
    return [{"line": "L1", "oee": 50.0}] if session_id == "s-1b56-chart" else None


_rc_g1.get_last_result = _last_g1
MODE.update(fail=None, reply={"kind": "about_result", "tool": None, "args": {},
                              "khung": {"loai_cau": "about_result", "hien_thi": {"bieu_do": "bar"}}})
code, js = ask("vẽ biểu đồ cột giúp mình", "vi", session="s-1b56-chart", token="token-test-1b56")
check("G1_chart_from_llm", code == 200 and js.get("intent", {}).get("source") == "chart", str(js)[:300])
code, js = ask("vẽ biểu đồ cột giúp mình", "vi", session="s-1b56-chart-none", token="token-test-1b56")
check("G1_chart_no_table_asks_back", code == 200 and js.get("needs_clarification") is True
      and js.get("intent", {}).get("source") != "chart", str(js)[:300])
_rc_g1.get_last_result = _real_last_g1
MODE.update(reply={"kind": "chat", "tool": None, "args": {}, "khung": {"loai_cau": "chat"}})
code, js = ask("biểu đồ là gì vậy", "vi", session="s-1b56-chart2")
check("G1_no_regex_chart", js.get("intent", {}).get("source") != "chart", str(js)[:300])
check("G1_chat_gets_catalogue", "Data Sun can look up from the MES" in open(os.path.join(BACKEND, "app", "app.py"),
                                                                        encoding="utf-8").read())
MODE.update(reply=None)

# G2 top direction from khung.sap_xep
_plan_top = {"kind": "data", "tool": "loi", "entity": "defect", "args": {"top": 5}}
ts._khung_luot.set({"sap_xep": {"chieu": "tang", "nguyen_van": "it nhat"}})
check("G2_tang_asc", (ts._top_order_by(_plan_top) or {}).get("direction") == "asc")
ts._khung_luot.set({"sap_xep": {"chieu": "giam", "nguyen_van": "top"}})
check("G2_giam_desc", (ts._top_order_by(_plan_top) or {}).get("direction") == "desc")
ts._khung_luot.set({})
check("G2_none_no_order", ts._top_order_by(_plan_top) is None)
ts._khung_luot.set(None)

# G3 pending answer keeps the asked question's frame
from app.planner import turn_record as _tr  # noqa: E402
def _real_record(frame, payload):
    # E624: every record here is written by turn_record.build (the real
    # writer app.py uses), never hand-written: a real period dict always
    # carries kind / from / to, and an ask-back record always carries
    # asked_back_missing.
    _tr.begin()
    _tr.note_plan({"kind": "data", "tool": "san_luong", "args": {"factory": "FAC01"}})
    if frame is not None:
        _tr.note_frame(frame)
    return _tr.build(payload) or {}


_KY_FRAME = {"kieu": "ky_lich", "don_vi": "ngay", "vi_tri": "truoc"}
_rec_fac = _real_record(_KY_FRAME, {"decision": {"mode": "clarify"}, "missing": ["factory"]})
_ask_fac = [{"question": "san luong hom qua", "answer": {"turn_record": _rec_fac}}]
# A period ask-back whose payload and plan carry no missing rides the
# build default: asked_back_missing falls back to ["period"].
_rec_per = _real_record(_KY_FRAME, {"needs_period": True})
_ask_per = [{"question": "san luong TMS", "answer": {"turn_record": _rec_per}}]
check("G3_factory_answer_keeps_frame", (_tr.frame_from_pending(_ask_fac) or {}).get("kieu") == "ky_lich")
check("G3_period_answer_no_frame", _tr.frame_from_pending(_ask_per) is None)
_rec_data = _real_record({"kieu": "ky_lich"}, {"planner_result": {"data": [{}], "count": 1}})
check("G3_data_turn_not_pending", _tr.frame_from_pending([{"question": "q", "answer": {"turn_record": _rec_data}}]) is None)
check("G3_prompt_rule", "type=ask_back" in ts._ONE_BRAIN_RULES)

# K threshold command: recount vs command is the LLM verdict (khung.lenh_nguong.che_do), one selector call
def _sel_calls():
    return [c for c in CALLS if "\"khung\":{\"loai_cau\"" in str(c["messages"][0]["content"])]


_K_TEXT = "đặt target OEE 95%"
check("K0_parser_sees_command", (appmod.__dict__.get("_ngd") or __import__("app.ai.nguong_gia_dinh", fromlist=["x"]))
      .phan_tich(_K_TEXT) is not None)
for name, che_do, want_cmd in (("K1_recount", "ke_lai", False), ("K2_command", "ra_lenh", True)):
    MODE.update(fail=None, reply={"kind": "chat", "tool": None, "args": {},
                                  "khung": {"loai_cau": "lenh_nguong",
                                            "lenh_nguong": {"che_do": che_do, "nguyen_van": "target OEE 95%"}}})
    code, js = ask(_K_TEXT, "vi", session="s-1b56-" + name)
    src_k = js.get("intent", {}).get("source")
    check(name + "_verdict", code == 200 and (src_k == "nguong_gia_dinh") == want_cmd, "%s %s" % (src_k, str(js)[:300]))
    check(name + "_one_selector_call", len(_sel_calls()) == 1, "calls=%d" % len(_sel_calls()))
MODE.update(fail="429", wait=20.0, reply=None)
code, js = ask(_K_TEXT, "vi", session="s-1b56-K3")
check("K3_busy_not_stored", js.get("intent", {}).get("source") == "llm_busy" and len(_sel_calls()) == 1,
      "%s calls=%d" % (str(js)[:200], len(_sel_calls())))
MODE.update(fail=None, wait=0.0)

# P (E300, E554): the legacy intent parser module is removed, so the
# P1/P2 switch checks that pinned it are replaced by removal checks.
check("P1_parser_module_removed",
      not os.path.exists(os.path.join(BACKEND, "app", "intent", "llm_intent_parser.py")))
check("P2_pipeline_module_removed",
      not os.path.exists(os.path.join(BACKEND, "app", "intent", "intent_pipeline.py")))

# S1 / S2 source checks
src = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()
sel = open(os.path.join(BACKEND, "app", "planner", "tool_selector.py"), encoding="utf-8").read()
for name, needle in (("ep_doi_chieu", "tool_selector.ep_doi_chieu("), ("ep_khoi_chat", "tool_selector.ep_khoi_chat("),
                     ("chinh_theo_bang_cu", "tool_selector.chinh_theo_bang_cu("),
                     ("out_of_scope", "_out_of_scope(user_input)"), ("capability", "_is_capability_question(user_input)"),
                     ("no_tool", "_tl_cccc(user_input"), ("reference_rewrite", "_thay_tham_chieu(user_input"),
                     ("chart_regex", "_is_chart_request("), ("pending_regex_merge", "_cho_ky_ghep(session_id"),
                     ("e3", "_cdk_dt(user_input)"), ("dead_pending_write", "_cho_lam_ro_luu(")):
    check("S1_gate_removed_" + name, needle not in src)
_sel_body = sel.split("async def select(", 1)[-1].split("\n# ---", 1)[0]
for name, needle in (("truy_vet_first", "plan = truy_vet_plan(user_input"),
                     ("about_result_re", "_ABOUT_RESULT_RE.search"), ("understand_time", "understand_time(")):
    check("S1_pre_llm_rule_removed_" + name, needle not in _sel_body)
check("S1_busy_branch", "tool_selector.select_failure()" in src and "\"llm_busy\"" in src)
check("S2_flags_not_read", "os.getenv(\"ONE_BRAIN\")" not in sel and "_che_do_co(\"HIEU_CAU" not in sel)

# M: mutations
_m_ok = []
_real_retry = ts._retry_when_limited


async def _retry_twice(kq, user_input, ctx, locale):
    kq = await _real_retry(kq, user_input, ctx, locale)
    return await _real_retry(kq, user_input, ctx, locale)


ts._retry_when_limited = _retry_twice
select("429", wait=3.0)
_m_ok.append(len(CALLS) != 2)  # R2_still_limited_after_retry would go red
ts._retry_when_limited = _real_retry
_real_fail = ts.select_failure
ts.select_failure = lambda: {"code": "invalid", "retry_in": 5}  # busy turn treated as unclear
MODE.update(fail="429", wait=20.0)
_c, _js = ask("sản lượng TMS hôm qua", "vi", session="s-1b56-m")
_m_ok.append(_js.get("intent", {}).get("source") != "llm_busy")  # E1_no_period_menu would go red
ts.select_failure = _real_fail
check("M_mutations_caught", all(_m_ok), str(_m_ok))

print("DAT — 0 loi / %d ca" % CA[0] if not LOI else "CO LOI — %d loi / %d ca" % (len(LOI), CA[0]))
sys.exit(1 if LOI else 0)
