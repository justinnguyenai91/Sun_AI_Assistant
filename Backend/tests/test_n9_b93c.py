# -*- coding: utf-8 -*-
"""MUSE-N9-B93C: a defect-rate question for a single month must reach the
defect branch, even when the month word follows the dimension in Vietnamese.

Root cause (see semantic_resolver.py): Vietnamese 'thang' matches the month
synonym, so 'ty le loi theo cong doan ... thang 9/2026' parsed as
[month, processType], while the English/Korean equivalents parsed as
[processType] only. The production join for defect_percent then looked for
a [month, processType] production template, found none, and the whole
defect question fell back to the unsupported-production sentence
(error mes_chua_co_api). The fix drops a time dimension that is only a
single-bucket time filter when it is combined with a spatial dimension
and was not explicitly requested as a grouping.

Coverage, all through the real /analyze with fake MES / LLM, 0 real data:
  A. defect rate by process / line / model x vi / en / ko -> defect branch.
  B. defect rate explicitly by month and process x vi / en / ko -> still
     unsupported (mismatch dimension, dimensions month + processType).
  C. defect rate by machine x vi / en -> unsupported by equipment only
     (no month in the dimensions; no production-by-machine template
     exists, so B105 locks this case as unsupported, exactly like English).
  D. defect by process / model without the word 'rate', and the Korean
     machine wording (Korean has no equipment synonym) -> defect branch.
  E. cache case: HTML first, then normal MES for the same Vietnamese
     process question -> the second call is still the defect branch.

Run from Backend: python tests/test_n9_b93c.py
"""
import os as _os_ga, sys as _sys_ga
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import json
import os
import sys

USER = "token-mes-test-n9-b93c"
API_KEY = "khoa-api-sun-n9-b93c"
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid"}),
    "EXTERNAL_API_TOKEN": "dich-vu-gia-n9-b93c", "OEE_API_TOKEN": "dich-vu-gia-n9-b93c",
    "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false", "API_KEYS": API_KEY,
    "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost", "BACKEND": "groq",
    "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://n9b93c:x@127.0.0.1:1/khong_co", "EXTERNAL_API_RETRIES": "1",
})
for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + ["MES_API_TOKEN"]:
    os.environ.pop(_k, None)
HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)

import httpx  # noqa: E402

CAP = []
MODE = ["ok"]
HTML = "<html><head><title>502 Bad Gateway</title></head><body>upstream</body></html>"


async def _handler(req):
    CAP.append(req.url.path)
    if MODE[0] == "html":
        return httpx.Response(200, text=HTML, headers={"content-type": "text/html"})
    return httpx.Response(200, json={"data": [{"processDefect": {"defectQty": 5, "workStation": {"process": {"code": "P1", "line": {"code": "L1"}}}}, "lineCode": "L1"}]})


_Goc = httpx.AsyncClient
httpx.AsyncClient = lambda *a, **kw: _Goc(*a, **{**{k: v for k, v in kw.items() if k != "transport"}, "transport": httpx.MockTransport(_handler)})
from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402

fails = total = 0


def check(name, cond, info=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("FAIL ", name, "" if info is None else repr(info)[:600])


class _Ctx:
    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        return None

    async def get_context(self, session_id):
        return {}

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


async def _cam(payload, timeout):
    raise RuntimeError("n9-b93c: no Groq")


async def _intent(query):
    return {"intent": "statistic", "source": "n9-b93c"}


async def _none(**kw):
    return None


async def _pt(**kw):
    return "fake comment"


groq_keys.has_keys = lambda: True
groq_keys.chat_async = _cam
# E158 (GS E165): fake selector answers a production-shaped ticket per question;
# the real ticket_adapter -> _validate -> plan path runs unchanged after it.
import _fake_selector as _fs9  # noqa: E402
import _ticket as _tk9  # noqa: E402
_T9_9 = {"vi": _tk9.named_day("tháng 9/2026", month="tháng 9", year="2026"),
         "en": _tk9.named_day("September 2026", month="September", year="2026"),
         "ko": _tk9.named_day("2026년 9월", month="9월", year="2026년")}
def _p9(q, loc, gb):
    return _tk9.ticket("loi", metrics=["defect_percent"], factory="TMS", tf=_T9_9[loc], group_by=gb)
_PLANS9 = {
    "tỷ lệ lỗi theo công đoạn TMS tháng 9/2026": _p9(0, "vi", ["process"]),
    "tỷ lệ lỗi theo line TMS tháng 9/2026": _p9(0, "vi", ["line"]),
    "tỷ lệ lỗi theo model TMS tháng 9/2026": _p9(0, "vi", ["model"]),
    "show the defect rate by process at TMS for September 2026": _p9(0, "en", ["process"]),
    "show the defect rate by line at TMS for September 2026": _p9(0, "en", ["line"]),
    "show the defect rate by model at TMS for September 2026": _p9(0, "en", ["model"]),
    "TMS 2026년 9월 공정별 불량률 보여줘": _p9(0, "ko", ["process"]),
    "TMS 2026년 9월 라인별 불량률 보여줘": _p9(0, "ko", ["line"]),
    "TMS 2026년 9월 모델별 불량률 보여줘": _p9(0, "ko", ["model"]),
    "tỷ lệ lỗi theo tháng và công đoạn TMS tháng 9/2026": _p9(0, "vi", ["month", "process"]),
    "show defect rate by month and process at TMS for September 2026": _p9(0, "en", ["month", "process"]),
    "TMS 2026년 9월 월별 공정별 불량률 보여줘": _p9(0, "ko", ["month", "process"]),
    "tỷ lệ lỗi theo máy TMS tháng 9/2026": _p9(0, "vi", ["equipment"]),
    "show the defect rate by machine at TMS for September 2026": _p9(0, "en", ["equipment"]),
    "lỗi theo công đoạn TMS tháng 9/2026": _p9(0, "vi", ["process"]),
    "lỗi theo model TMS tháng 9/2026": _p9(0, "vi", ["model"]),
    # The selector LLM emits group_by from the enum in any language, so the
    # faithful ticket for the Korean machine wording carries equipment.
    "TMS 2026년 9월 설비별 불량률 보여줘": _p9(0, "ko", ["equipment"]),
    "lỗi hàng tháng theo công đoạn TMS tháng 9/2026": _p9(0, "vi", ["month", "process"]),
    "show monthly defect rate by line at TMS for September 2026": _p9(0, "en", ["month", "line"]),
    "lỗi hàng tháng theo line TMS tháng 9/2026": _p9(0, "vi", ["month", "line"]),
}
_fs9.install(lambda q: _PLANS9.get(q))
appmod.intent_parser.parse = _intent
synthesis.generate_analysis = _pt
appmod.context_manager = _Ctx()
history.record_exchange = _none
llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
client = TestClient(appmod.app, raise_server_exceptions=False)


def ask(question, locale):
    mes_gateway._mem_cache.clear()
    mes_gateway._flight_locks.clear()
    mes_gateway._semaphore = None
    CAP.clear()
    r = goi_analyze(client, "/analyze", khong_token=True,
                    json={"input": question, "context": {"mesToken": USER, "locale": locale, "factoryCode": "TMS", "session_id": "s-n9-b93c-%s" % locale}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        b = r.json()
    except Exception:  # noqa: BLE001
        b = {}
    return r.status_code, b, list(CAP)


FRAME = {"vi": "**Lỗi**", "en": "**Defects**", "ko": "**Defects**"}


def defect_branch(name, question, locale):
    code, b, cap = ask(question, locale)
    text = b.get("chat_text") or ""
    check(name, code == 200 and b.get("error") is None and FRAME[locale] in text and "/process-defect/search-v2" in cap and "/productionOrder/search" in cap, (code, b.get("error"), cap, text[:160]))

# A. defect rate by dimension x locale -> defect branch
QUESTIONS = {
    "vi": {"process": "tỷ lệ lỗi theo công đoạn TMS tháng 9/2026", "line": "tỷ lệ lỗi theo line TMS tháng 9/2026", "model": "tỷ lệ lỗi theo model TMS tháng 9/2026"},
    "en": {"process": "show the defect rate by process at TMS for September 2026", "line": "show the defect rate by line at TMS for September 2026", "model": "show the defect rate by model at TMS for September 2026"},
    "ko": {"process": "TMS 2026년 9월 공정별 불량률 보여줘", "line": "TMS 2026년 9월 라인별 불량률 보여줘", "model": "TMS 2026년 9월 모델별 불량률 보여줘"},
}
for _loc in ("vi", "en", "ko"):
    for _dim in ("process", "line", "model"):
        defect_branch("A defect %s %s" % (_loc, _dim), QUESTIONS[_loc][_dim], _loc)

# B. explicitly by month and process -> still unsupported
EXPLICIT = {
    "vi": "tỷ lệ lỗi theo tháng và công đoạn TMS tháng 9/2026",
    "en": "show defect rate by month and process at TMS for September 2026",
    "ko": "TMS 2026년 9월 월별 공정별 불량률 보여줘",
}
for _loc in ("vi", "en", "ko"):
    _code, _b, _cap = ask(EXPLICIT[_loc], _loc)
    _uns = _b.get("unsupported") or {}
    check("B explicit month+process %s still unsupported" % _loc,
          _code == 200 and _b.get("error") == "mes_chua_co_api" and _uns.get("mismatch") == ["dimension"] and set(_uns.get("dimensions") or []) == {"month", "processType"} and "/productionOrder/search" not in _cap, (_code, _b.get("error"), _uns, _cap))

# C. by machine x vi / en -> unsupported by equipment only (no month)
for _loc, _q in (("vi", "tỷ lệ lỗi theo máy TMS tháng 9/2026"), ("en", "show the defect rate by machine at TMS for September 2026")):
    _code, _b, _cap = ask(_q, _loc)
    _uns = _b.get("unsupported") or {}
    check("C machine %s unsupported by equipment only" % _loc,
          _code == 200 and _b.get("error") == "mes_chua_co_api" and _uns.get("mismatch") == ["dimension"] and list(_uns.get("dimensions") or []) == ["equipment"], (_code, _b.get("error"), _uns))

# D. no rate word, and Korean machine wording
defect_branch("D defect process no rate word vi", "lỗi theo công đoạn TMS tháng 9/2026", "vi")
defect_branch("D defect model no rate word vi", "lỗi theo model TMS tháng 9/2026", "vi")
# S2 12/11 (GS E171 note, B105): the old expectation (defect totals for the
# Korean machine wording) came from the raw-text parser lacking a Korean
# equipment synonym. On the ticket path the dimension arrives, so the answer
# is the same unsupported-by-equipment as vi / en (section C), never totals.
_code, _b, _cap = ask("TMS 2026년 9월 설비별 불량률 보여줘", "ko")
_uns = _b.get("unsupported") or {}
check("D machine wording ko unsupported by equipment only",
      _code == 200 and _b.get("error") == "mes_chua_co_api" and _uns.get("mismatch") == ["dimension"] and list(_uns.get("dimensions") or []) == ["equipment"], (_code, _b.get("error"), _uns))

# E. cache case: HTML first, then normal MES -> still defect branch
MODE[0] = "html"
ask("tỷ lệ lỗi theo công đoạn TMS tháng 9/2026", "vi")
MODE[0] = "ok"
defect_branch("E cache second call vi process", "tỷ lệ lỗi theo công đoạn TMS tháng 9/2026", "vi")

# F. round 2: new time_expressions grouping clusters. Each standalone
# frequency word must yield exactly one chia_nhom with the right key,
# so the semantic layer keeps it instead of dropping it as a bare
# filter; a bare month filter must yield no chia_nhom at all.
from app.planner import time_expressions as _te  # noqa: E402
_F_GROUPS = [
    ("monthly defects by line", "month"), ("weekly defects by line", "week"),
    ("daily defects by line", "day"), ("quarterly defects by line", "quarter"),
    ("yearly defects by line", "year"),
    ("loi hang thang theo line", "month"), ("lỗi hàng tháng theo line", "month"),
    ("lỗi hàng tuần theo line", "week"), ("lỗi hàng ngày theo line", "day"),
    ("lỗi hàng quý theo line", "quarter"), ("lỗi hàng năm theo line", "year"),
    # Korean: no new standalone word is added (see the YAML note: the
    # BAI59 ratchet forbids new Hangul outside the common source, and
    # Korean questions parse to a single spatial dimension anyway).
    # The pre-existing suffix grouping still yields chia_nhom:
    ("TMS 2026년 9월 월별 공정별 불량률 보여줘", "month"),
    ("lỗi cho tháng và công đoạn", "month"), ("defects by date and line", "day"), 
]
for _q, _k in _F_GROUPS:
    _chia = [(x.get("loai"), x.get("key")) for x in _te.hieu_thoi_gian(_q)]
    check("F time grouping %r -> %s" % (_q, _k), ("chia_nhom", _k) in _chia, _chia)
_chia_bare = [x for x in _te.hieu_thoi_gian("tỷ lệ lỗi theo công đoạn tháng 9/2026")
              if x.get("loai") == "chia_nhom"]
check("F bare month filter has no grouping", _chia_bare == [], _chia_bare)

# G. round 2: an explicitly monthly grouping is kept, not dropped.
# Vietnamese 'hang thang' + process parses as [month, processType], so
# keeping month must stay unsupported (no [month, processType] template);
# dropping it would wrongly reach the defect branch. Monthly by line
# keeps [month, line] and stays on the defect branch in both cases,
# so it is only a sanity check here; F proves the grouping is kept.
_code, _b, _cap = ask("lỗi hàng tháng theo công đoạn TMS tháng 9/2026", "vi")
_uns = _b.get("unsupported") or {}
check("G hang thang by process vi still unsupported",
      _code == 200 and _b.get("error") == "mes_chua_co_api" and _uns.get("mismatch") == ["dimension"] and set(_uns.get("dimensions") or []) == {"month", "processType"} and "/productionOrder/search" not in _cap, (_code, _b.get("error"), _uns, _cap))
defect_branch("G monthly by line en", "show monthly defect rate by line at TMS for September 2026", "en")
defect_branch("G hang thang by line vi", "lỗi hàng tháng theo line TMS tháng 9/2026", "vi")

print("%d/%d ca dung" % (total - fails, total))
raise SystemExit(1 if fails else 0)
