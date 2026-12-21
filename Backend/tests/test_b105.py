# -*- coding: utf-8 -*-
"""MUSE-B105 (3.7): the 'not supported' sentence names the part that really mismatches.

Old behaviour (measured on the origin commit): a question whose metric has no
template was answered with the generic mes_chua_co_api sentence, and an older
variant guessed the reason from the dimensions (line + month) even when the real
mismatch was the metric (takt_time). The fix: QueryBuilder.diagnose decides the
mismatch kind (action / metric / dimension) with the same tiers as template
selection, records it on the plan, and the single builder planner/unsupported_reason.py
reads only that list to pick a sentence whose labels come only from ontology
(labels / khung.cau_chung). A missing label falls back to a generic phrase,
never to a technical key; an unknown reason falls back to the generic sentence.

Coverage (all through the real /analyze with fake MES / LLM, 0 real data):
  A. 3 mismatch kinds x vi/en/ko through /analyze, plus controls that DO have a
     route and must return data. action is not reachable from plain question
     text (ontology actions are only report/statistic/query), so it is covered
     at the diagnose / unsupported_reason layer (section C).
  B. Every template entity and every template group_by has a label in all locales.
  C. Unit layer: diagnose kinds, action sentences, missing_metric sentence,
     unknown reason -> None (caller uses the generic sentence).
  D. No sentence contains a technical key or a digit.
  E. 3 mutations on a copy of unsupported_reason.py must be caught.
  F. English-name ratchet (round 2): AST scan of the new module, exact
     round-1 names in the other touched files, ontology labels block, and the
     khung.thoi_gian_loai_so entries the round-1 insertion had swallowed;
     a mutation re-adding a Vietnamese name must be caught.
  G. Guard scope table (round 2): static enumeration of templates.yaml x
     statistic metrics x 1- and 2-dimension label combinations (443 rows,
     fingerprint-locked), every row losing its template through build(), and
     the 19 representable combinations keeping theirs.
  H. Round 3: no getattr in unsupported_reason, dict input works, and
     production by month and process in September 2026 is locked as unsupported
     (dimension, production route not called, no digit) in vi/en/ko.
Run from Backend: python tests/test_b105.py
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import importlib.util
import json
import os
import re
import sys
import tempfile

import yaml  # noqa: E402

USER = "token-mes-test-b105-gia"
API_KEY = "khoa-api-sun-b105"
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid"}),
    "EXTERNAL_API_TOKEN": "dich-vu-gia-b105", "OEE_API_TOKEN": "dich-vu-gia-b105",
    "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false", "API_KEYS": API_KEY,
    "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost", "BACKEND": "groq",
    "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b105:x@127.0.0.1:1/khong_co", "EXTERNAL_API_RETRIES": "1",
})
for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + ["MES_API_TOKEN"]:
    os.environ.pop(_k, None)
HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)

import httpx  # noqa: E402

CAP = []


async def _handler(req):
    CAP.append({"method": req.method, "path": req.url.path})
    return httpx.Response(200, json={"data": [{"lineCode": "BA01", "totalPlanQty": 100, "totalActualQty": 90},
                                              {"lineCode": "BA02", "totalPlanQty": 80, "totalActualQty": 85}]})


_Goc = httpx.AsyncClient
httpx.AsyncClient = lambda *a, **kw: _Goc(*a, **{**{k: v for k, v in kw.items() if k != "transport"},
                                                 "transport": httpx.MockTransport(_handler)})

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.adapters.errors import MesChuaCoApi  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.planner import unsupported_reason as ur  # noqa: E402
from app.planner.query_builder import QueryBuilder  # noqa: E402

fails = total = 0


def check(name, cond, info=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if info is None else repr(info)[:600])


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
    raise RuntimeError("b105: no Groq")




async def _none(**kw):
    return None


async def _pt(**kw):
    return "fake comment"


groq_keys.has_keys = lambda: True
groq_keys.chat_async = _cam
# E158 (GS E165): fake selector answers a production-shaped ticket per question;
# the real ticket_adapter -> _validate -> plan path runs unchanged after it.
import _fake_selector as _fs105  # noqa: E402
import _ticket as _tk105  # noqa: E402
_T8_105 = {"vi": _tk105.named_day("tháng 8/2026", month="tháng 8", year="2026"), "en": _tk105.named_day("August 2026", month="August", year="2026"), "ko": _tk105.named_day("2026년 8월", month="8월", year="2026년")}
_T9_105 = {"vi": _tk105.named_day("tháng 9/2026", month="tháng 9", year="2026"), "en": _tk105.named_day("September 2026", month="September", year="2026"), "ko": _tk105.named_day("2026년 9월", month="9월", year="2026년")}
def _loc105(q):
    if any(ord(c) > 0x3000 for c in q):
        return "ko"
    if any(w in q for w in ("show", "takt time by", "defect rate")):
        return "en"
    return "vi"
def _m105(q):
    loc = _loc105(q)
    t8 = _T8_105[loc]
    t9 = _T9_105[loc]
    if "takt" in q:
        return _tk105.ticket("san_luong", metrics=["takt_time"], factory="TMS", tf=t8, group_by=["line"])
    if "theo công đoạn TMS tháng 9/2026" in q:
        return _tk105.ticket("loi", metrics=["defect_percent"], factory="TMS", tf=t9, group_by=["process"])
    if "month and process" in q or "월별 공정별" in q:
        return _tk105.ticket("san_luong", metrics=["defect_percent"], factory="TMS", tf=t9, group_by=["month", "process"])
    if "생산상태별" in q:
        return _tk105.ticket("loi", metrics=["defect_percent"], factory="TMS", tf=t8, group_by=["prodStatus"])
    if "모델별 공정별" in q:
        return _tk105.ticket("loi", metrics=["defect_percent"], factory="TMS", tf=t8, group_by=["model", "process"])
    if "máy và model" in q or "machine and model" in q:
        return _tk105.ticket("loi", metrics=["defect_percent"], factory="TMS", tf=t8, group_by=["equipment", "model"])
    if "theo máy" in q or "by machine" in q:
        return _tk105.ticket("loi", metrics=["defect_percent"], factory="TMS", tf=t8, group_by=["equipment"])
    if "sản lượng" in q or "production output" in q or "생산량" in q:
        return _tk105.ticket("san_luong", metrics=["actual_production_qty"], factory="TMS", tf=t8, group_by=["line"])
    if "lỗi" in q or "defect" in q or "불량률" in q:
        return _tk105.ticket("loi", metrics=["defect_percent"], factory="TMS", tf=t8, group_by=["line"])
    return None
_fs105.install(_m105)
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
                    json={"input": question, "context": {"mesToken": USER, "locale": locale, "factoryCode": "TMS",
                                                     "session_id": "s-b105-%s" % locale, "userId": "u@b105"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        b = r.json()
    except Exception:  # noqa: BLE001
        b = {"_http": r.status_code}
    return r.status_code, b


# ------------------------------------------------------------------ A. /analyze
LOC = ("vi", "en", "ko")
LBL = {"vi": {"production": "sản lượng", "defect": "lỗi chất lượng"},
       "en": {"production": "production output", "defect": "quality defects"},
       "ko": {"production": "생산량", "defect": "품질 불량"}}
MARK = {"vi": {"metric": "chỉ tiêu bạn hỏi", "dimension": "theo", "available": "hiện xem được"},
        "en": {"metric": "requested figure", "dimension": "by", "available": "Available breakdowns"},
        "ko": {"metric": "요청하신 지표", "dimension": "기준으로", "available": "현재 다음"}}
QUESTIONS = {
    "vi": {"metric": "takt time theo line TMS tháng 8/2026",
           "dimension": "tỷ lệ lỗi theo máy TMS tháng 8/2026",
           "combo": "tỷ lệ lỗi theo máy và model TMS tháng 8/2026",
           "control": "sản lượng theo line TMS tháng 8/2026",
           "control2": "tỷ lệ lỗi theo line TMS tháng 8/2026"},
    "en": {"metric": "show takt time by line at TMS in August 2026",
           "dimension": "show defect rate by machine at TMS in August 2026",
           "combo": "show defect rate by machine and model at TMS in August 2026",
           "control": "show production output by line at TMS in August 2026",
           "control2": "show defect rate by line at TMS in August 2026"},
    "ko": {"metric": "TMS 2026년 8월 라인별 takt time 보여줘",
           "dimension": "TMS 2026년 8월 생산상태별 불량률 보여줘",
           "combo": "TMS 2026년 8월 모델별 공정별 불량률 보여줘",
           "control": "TMS 2026년 8월 라인별 생산량 보여줘",
           "control2": "TMS 2026년 8월 라인별 불량률 보여줘"},
}
# Requested dimensions per kind per locale (ko has no equipment synonym, so its
# single-dimension case uses order status, and its combined case uses model+process).
DIMS_BY_KIND = {"metric": {"vi": ("line", "month"), "en": ("line", "month"), "ko": ("line", "month")},
             "dimension": {"vi": ("equipment",), "en": ("equipment",), "ko": ("prodStatus",)},
             "combo": {"vi": ("equipment", "model"), "en": ("equipment", "model"),
                        "ko": ("model", "processType")}}
KEYS = ["takt_time", "warehouse_query", "defect_ppm", "plan_qty", "defect_percent",
        "MesChuaCoApi", "mismatch", "template_id"]
DIM = {"vi": {"line": "line", "month": "tháng", "model": "model", "processType": "công đoạn",
             "equipment": "máy", "prodStatus": "trạng thái lệnh"},
       "en": {"line": "line", "month": "month", "model": "model", "processType": "process",
             "equipment": "machine", "prodStatus": "order status"},
       "ko": {"line": "라인", "month": "월", "model": "모델", "processType": "공정",
             "equipment": "설비", "prodStatus": "지시 상태"}}

for locale in LOC:
    for kind in ("metric", "dimension", "combo"):
        dims = DIMS_BY_KIND[kind][locale]
        code, b = ask(QUESTIONS[locale][kind], locale)
        text = b.get("chat_text") or ""
        head = text.split(MARK[locale]["available"])[0]
        # 'ty le loi' resolves to production's defect_percent in this product, so the
        # dimension cases below are production cases; metric makes no MES call at
        # all, while the dimension cases may still call the defect join during
        # planning — the requested figure's own route (/productionOrder/search)
        # must never be called.
        mes_ok = (not CAP) if kind == "metric" else not any(c["path"] == "/productionOrder/search" for c in CAP)
        check("A %s %s: 200 + error mes_chua_co_api + requested route not called" % (locale, kind),
              code == 200 and b.get("error") == "mes_chua_co_api" and mes_ok, (code, b.get("error"), CAP))
        check("A %s %s: names the entity label" % (locale, kind), LBL[locale]["production"] in text, text)
        if kind == "metric":
            check("A %s metric: kind marker, and the unsupported part names NO dimension" % locale,
                  MARK[locale]["metric"] in head and all(DIM[locale][d] not in head for d in dims), head)
        else:
            check("A %s %s: names the requested dimensions in the unsupported part" % (locale, kind),
                  MARK[locale]["dimension"] in head and all(DIM[locale][d] in head for d in dims), head)
        check("A %s %s: states what IS viewable" % (locale, kind), MARK[locale]["available"] in text, text)
        check("A %s %s: no technical key, no digit" % (locale, kind),
              not any(k in text for k in KEYS) and not re.search(r"\d", text), text)
    code, b = ask(QUESTIONS[locale]["control"], locale)
    check("A %s control: a question with a route still returns data" % locale,
          code == 200 and b.get("error") is None and (b.get("planner_result") or {}).get("count", 0) > 0,
          (code, b.get("error"), b.get("planner_result")))
    # control2 (defect rate by line): the fake rows carry no defect fields, so the
    # route proof here is no error + MES actually called, not a row count.
    code, b = ask(QUESTIONS[locale]["control2"], locale)
    check("A %s control2: a question with a route is not told unsupported" % locale,
          code == 200 and b.get("error") is None and bool(CAP),
          (code, b.get("error"), CAP))


# ------------------------------------------------------------------ B. labels
with open(os.path.join(BACKEND, "app", "config", "templates.yaml"), encoding="utf-8") as fh:
    tpl_doc = yaml.safe_load(fh)
ents, gbs = set(), set()
for t in tpl_doc.get("templates") or []:
    if isinstance(t, dict):
        if t.get("entity"):
            ents.add(str(t["entity"]))
        gb = t.get("group_by")
        if isinstance(gb, list):
            gbs.update(str(x) for x in gb)
        elif isinstance(gb, str) and gb.strip():
            gbs.add(gb.strip())
for e in sorted(ents):
    check("B entity %s has a label in all 3 locales" % e, all(ur.label("metric", e, i) for i in range(3)), e)
for g in sorted(gbs):
    check("B dimension %s has a label in all 3 locales" % g, all(ur.label("dimension", g, i) for i in range(3)), g)


# ------------------------------------------------------------------ C. unit layer
qb = QueryBuilder()
check("C diagnose action", qb.diagnose("defect", ["no_such_action"], ["line"], None) == ["action"])
check("C diagnose metric", qb.diagnose("production", ["statistic"], ["line", "month"], ["takt_time"]) == ["metric"])
check("C diagnose dimension", qb.diagnose("defect", ["statistic"], ["model"], ["defect_ppm"]) == ["dimension"])
check("C diagnose order-insensitive", qb.diagnose("production", ["statistic"], ["month", "line"], None) == [])
WH_LBL = {"vi": "tra cứu kho", "en": "warehouse lookup", "ko": "창고 조회"}
for locale in LOC:
    s = ur.answer_text(MesChuaCoApi("warehouse_query", None, mismatch=["action"]), locale)
    check("C action %s: warehouse label, no key, no digit" % locale,
          bool(s) and WH_LBL[locale] in s and "warehouse_query" not in s and not re.search(r"\d", s), s)
    check("C unknown reason %s -> None (caller uses the generic sentence)" % locale,
          ur.answer_text(MesChuaCoApi("production", None), locale) is None)
    s = ur.answer_text({"reason": "missing_metric"}, locale)
    check("C missing_metric %s: asks for the metric with examples" % locale,
          bool(s) and LBL[locale]["production"] in s, s)


# ------------------------------------------------------------------ E. mutations
def _load_mut(name, pairs):
    d = tempfile.mkdtemp(prefix="b105mut_")
    src = open(os.path.join(BACKEND, "app", "planner", "unsupported_reason.py"), encoding="utf-8").read()
    for old, new in pairs:
        assert old in src, old
        src = src.replace(old, new, 1)
    p = os.path.join(d, "ur_mut.py")
    open(p, "w", encoding="utf-8").write(src)
    spec = importlib.util.spec_from_file_location("ur_mut_" + name, p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m._doc = ur._ontology()  # the copy lives outside the app tree, so reuse the real ontology
    return m


TAKT = MesChuaCoApi("production", ["takt_time"], mismatch=["metric"], dimensions=["line", "month"])
DIMENSION_CASE = MesChuaCoApi("defect", ["defect_ppm"], mismatch=["dimension"], dimensions=["model"])
try:
    m1 = _load_mut("old_way", [("if \"dimension\" in kinds and dimensions:", "if dimensions:")])
    s1 = m1.answer_text(TAKT, "vi") or ""
    check("E mutation old-way (reason from non-empty dimension) is caught",
          "theo line" in s1.split("hiện xem được")[0] and s1 != ur.answer_text(TAKT, "vi"), s1)
except AssertionError as e:
    check("E mutation old-way applied", False, e)
try:
    m2 = _load_mut("no_label", [("return str(text) if text and str(text).strip() else None",
                                 "return None if str(key) == \"model\" else (str(text) if text and str(text).strip() else None)")])
    s2 = m2.answer_text(DIMENSION_CASE, "vi") or ""
    check("E mutation missing dimension label is caught (generic phrase, no key)",
          "cách nhóm này" in s2 and "theo model" not in s2 and "model" not in s2.split("hiện xem được")[0], s2)
except AssertionError as e:
    check("E mutation no-label applied", False, e)
try:
    m3 = _load_mut("swap", [("if \"dimension\" in kinds and dimensions:", "if \"metric\" in kinds:"),
                            ("elif \"metric\" in kinds:", "elif \"dimension\" in kinds and dimensions:")])
    s3a = m3.answer_text(TAKT, "vi") or ""
    s3b = m3.answer_text(DIMENSION_CASE, "vi") or ""
    check("E mutation swapped metric/dimension is caught",
          "theo line" in s3a.split("hiện xem được")[0] and "chỉ tiêu bạn hỏi" in s3b, (s3a, s3b))
except AssertionError as e:
    check("E mutation swap applied", False, e)


# ------------------------------------------------------------------ F. English-name ratchet
# Round 2: every identifier the round-1 patch added must be English. The
# ratchet scans (a) the whole new module (it is entirely new, so any
# Vietnamese token in an identifier is new by construction) and (b) the other
# files the patch touches, for the exact round-1 B105 names. Old names that
# already existed on the origin (MesChuaCoApi, khung, cau_chung, _mau, ...) are
# kept and are NOT flagged: the token scan is not run over app.py, whose old
# code legitimately contains such tokens. Token matching splits on '_', so
# English words like "sentence" do not trip the "ten" token.
import ast as _ast_mod

_FORBIDDEN_TOKENS = ("chieu", "khong", "cau", "nhan", "tuyen", "duoc", "ten")
_FORBIDDEN_SUBSTRINGS = ("chi_tieu", "hanh_dong", "goi_y")
_OLD_B105_NAMES = ("chan_doan", "cau_tra_loi", "chieu_co_tuyen", "khong_tuyen",
                   "khong_khop", "b105_chieu", "b105_chi_tieu", "b105_hanh_dong",
                   "b105_duoc", "b105_thieu_chi_so", "b105_chi_so_chung",
                   "b105_chieu_chung", "thieu_chi_so", "_bang_nhan", "_cau_chung",
                   "_chieu_txt", "_chieu_co_the_gop_lai", "_metrics_hoi")


def _name_tokens(name):
    parts = []
    for chunk in str(name).split("_"):
        parts.extend(p.lower() for p in re.findall(r"[A-Z]?[a-z]+", chunk) if p)
    return parts


def _name_is_forbidden(name):
    if any(s in str(name) for s in _FORBIDDEN_SUBSTRINGS):
        return True
    return any(t in _FORBIDDEN_TOKENS for t in _name_tokens(name))


def _ast_names(source):
    names = []
    for node in _ast_mod.walk(_ast_mod.parse(source)):
        if isinstance(node, (_ast_mod.FunctionDef, _ast_mod.AsyncFunctionDef, _ast_mod.ClassDef)):
            names.append(node.name)
        elif isinstance(node, _ast_mod.arg):
            names.append(node.arg)
        elif isinstance(node, _ast_mod.Name):
            names.append(node.id)
        elif isinstance(node, _ast_mod.Attribute):
            names.append(node.attr)
        elif isinstance(node, _ast_mod.keyword):
            names.append(node.arg)
    return names


def _ratchet_new_module(source):
    return sorted(set(n for n in _ast_names(source) if _name_is_forbidden(n)))


_new_module_path = os.path.join(BACKEND, "app", "planner", "unsupported_reason.py")
_new_module_source = open(_new_module_path, encoding="utf-8").read()
check("F new module has no Vietnamese identifier token", not _ratchet_new_module(_new_module_source),
      _ratchet_new_module(_new_module_source))
check("F old module file is gone", not os.path.exists(os.path.join(BACKEND, "app", "planner", "khong_tuyen.py")))
for _rel in ("app/planner/query_builder.py", "app/adapters/errors.py",
             "app/adapters/mes_api_adapter.py", "app/app.py"):
    _text = open(os.path.join(BACKEND, _rel), encoding="utf-8").read()
    _found = [n for n in _OLD_B105_NAMES if re.search(r"\b" + re.escape(n) + r"\b", _text)]
    check("F no round-1 B105 name left in %s" % _rel, not _found, _found)
_ont_doc = yaml.safe_load(open(os.path.join(BACKEND, "app", "config", "ontology.yaml"), encoding="utf-8"))
check("F ontology has labels, not the round-1 top-level block", "labels" in _ont_doc and "nhan" not in _ont_doc,
      list(_ont_doc.keys()))
check("F ontology labels are dicts with vi/en/ko only",
      all(isinstance(v, dict) and set(v.keys()) == {"vi", "en", "ko"}
          for group in (_ont_doc["labels"].values()) for v in group.values()),
      _ont_doc["labels"].keys())
check("F ontology cau_chung has no round-1 b105 key",
      not any(k.startswith("b105_") for k in _ont_doc["khung"]["cau_chung"]),
      [k for k in _ont_doc["khung"]["cau_chung"] if k.startswith("b105_")])
check("F ontology time-type table kept its last three entries (round-1 insertion bug)",
      _ont_doc["khung"]["thoi_gian_loai_so"].get("inbound_delivery") == "mua_hang"
      and _ont_doc["khung"]["thoi_gian_loai_so"].get("production_schedule") == "ke_hoach"
      and _ont_doc["khung"]["thoi_gian_loai_so"].get("maintenance_schedule") == "bao_tri",  # H60/GS E100: maintenance takes the NEXT occurrence (own axis), production_schedule keeps ke_hoach
      _ont_doc["khung"]["thoi_gian_loai_so"])
try:
    _mut_source = _new_module_source + chr(10) + "def nhan_moi():" + chr(10) + "    return None" + chr(10)
    check("F mutation re-adding a Vietnamese name is caught",
          "nhan_moi" in _ratchet_new_module(_mut_source), _ratchet_new_module(_mut_source))
except Exception as _e:
    check("F mutation ratchet runs", False, _e)



# ------------------------------------------------------------------ H. round 3
# BAI 54: unsupported_reason must not use dynamic getattr; it reads a dict
# by key or an error object through fixed attributes only. B105 guard lock:
# production by month and process in September 2026 (group month+processType) must
# answer unsupported for the dimension, never call the production route
# (the defect join may still call MES during planning, as in section A),
# and carry no digit in en/ko (the question's own digits are not repeated).
# N9-B93C exception: the Vietnamese question only names September 2026 as a
# time filter, not as a grouping, so it reaches the defect branch instead.
_src_ur = open(os.path.join(BACKEND, "app", "planner", "unsupported_reason.py"), encoding="utf-8").read()
check("H no getattr in unsupported_reason", "getattr(" not in _src_ur, [l for l in _src_ur.splitlines() if "getattr(" in l])
check("H no _get helper left", "def _get(" not in _src_ur)
_s_dict = ur.answer_text({"entity": "defect", "mismatch": ["dimension"], "dimensions": ["model"]}, "vi") or ""
check("H dict input reads fixed fields", "model" in _s_dict and "defect" not in _s_dict, _s_dict)
_GUARD_Q = {"vi": "tỷ lệ lỗi theo công đoạn TMS tháng 9/2026",
             "en": "show defect rate by month and process at TMS for September 2026",
             "ko": "TMS 2026년 9월 월별 공정별 불량률 보여줘"}
for _loc in LOC:
    _code, _b = ask(_GUARD_Q[_loc], _loc)
    _text = _b.get("chat_text") or ""
    _head = _text.split(MARK[_loc]["available"])[0] if MARK[_loc]["available"] in _text else _text
    # N9-B93C: the Vietnamese question does NOT request grouping by month:
    # 'thang 9/2026' is only the time filter, so it now reaches the defect
    # branch (see test_n9_b93c.py). The English/Korean questions DO request
    # grouping by month ('by month', '월별'), so their lock stays.
    if _loc == "vi":
        check("H guard vi: defect branch, not unsupported",
              _code == 200 and _b.get("error") is None and "**Lỗi**" in _text and any(c["path"] == "/productionOrder/search" for c in CAP), (_code, _b.get("error"), CAP, _text[:160]))
        continue
    check("H guard %s: 200 + mes_chua_co_api + production route not called" % _loc,
          _code == 200 and _b.get("error") == "mes_chua_co_api" and not any(c["path"] == "/productionOrder/search" for c in CAP), (_code, _b.get("error"), CAP))
    check("H guard %s: names month + process dimensions" % _loc,
          DIM[_loc]["month"] in _head and DIM[_loc]["processType"] in _head, _head)
    check("H guard %s: mismatch is dimension" % _loc,
          (_b.get("unsupported") or {}).get("mismatch") == ["dimension"], _b.get("unsupported"))
    check("H guard %s: no digit, no technical key" % _loc,
          not re.search(r"\d", _text) and not any(k in _text for k in KEYS), _text)


# ------------------------------------------------------------------ G. guard scope table
# Round 2: the tier-3 guard (build() drops a differently-grouped fallback
# template) changes routing only for the rows below. Static enumeration:
# templates.yaml x statistic action x every metric the entity provides x every
# 1- and 2-dimension combination from labels.dimension (10 dimensions). A row
# enters the table only when the OLD selection (exact, then generic, then any
# template) returned a template, that template is not generic, its group_by
# differs from the request, and it cannot represent the request (its own
# group_by, its dimension_fields, a date grain, or the process/processType
# alias). Every row in the table must then, through the real build(), lose
# its template and diagnose as dimension. The 19 combinations that CAN be
# represented (dimension_fields date, or a daily template regrouped to a
# coarser date grain) are NOT in the table and must keep their template.
# Only production and defect appear: every other entity has a generic
# template, which the old selection picks first and the guard keeps.
# E138-C0 V2: defect templates no longer claim defect_percent, so the
# defect rows are defect_ppm only (400 rows, 11 representable). The
# fingerprint locks the whole table: any guard change that adds or removes
# a row changes it and fails this section.
import hashlib as _hashlib
import itertools as _itertools


def _normalize(value):
    return QueryBuilder._normalize_gb(value)


def _old_select(entity, metric, requested):
    candidates = [t for t in _all_tpl if t.get("entity") == entity and t.get("action") == "statistic"]
    for template in candidates:
        group = _normalize(template.get("group_by"))
        if group is not None and group == tuple(sorted(requested)) and QueryBuilder._provides(template, [metric]):
            return template
    for template in candidates:
        if _normalize(template.get("group_by")) is None and QueryBuilder._provides(template, [metric]):
            return template
    for template in candidates:
        if QueryBuilder._provides(template, [metric]):
            return template
    return None


_all_tpl = [t for t in (tpl_doc.get("templates") or []) if isinstance(t, dict)]
_allowed_dims = sorted(k for k, v in (_ont_doc["labels"]["dimension"]).items() if isinstance(v, dict))
_guard_table = []
_representable = []
for _entity in sorted(set(str(t.get("entity")) for t in _all_tpl)):
    _metrics = sorted(set(m for t in _all_tpl if t.get("entity") == _entity for m in (t.get("provides") or [])))
    for _metric in _metrics:
        for _n in (1, 2):
            for _combo in _itertools.combinations(_allowed_dims, _n):
                _old = _old_select(_entity, _metric, _combo)
                if _old is None:
                    continue
                _old_gb = _normalize(_old.get("group_by"))
                if _old_gb is None or _old_gb == tuple(sorted(_combo)):
                    continue
                if qb._can_represent_dimensions(_old, tuple(sorted(_combo))):
                    _representable.append((_entity, _metric, "+".join(_combo), _old.get("id")))
                    continue
                _guard_table.append((_entity, _metric, "+".join(_combo), _old.get("id"), "+".join(_old_gb), ("dimension",)))
_fingerprint = _hashlib.sha256(chr(10).join(repr(r) for r in _guard_table).encode("utf-8")).hexdigest()
# 488 = 400 rows before ung19 + 88 work_station rows (E993B adds labels.dimension.work_station
# for the ask-back; no template groups by station, so every new row is a dimension mismatch).
_guard_old = [r for r in _guard_table if "work_station" not in r[2]]
check("G guard table has 488 rows", len(_guard_table) == 488, len(_guard_table))
check("G guard table fingerprint is unchanged", _fingerprint == "1d18cf973e56db46a142127f84c7b23b79bf0f16d3194128d537d93c433740c4", _fingerprint)
check("G the 400 rows without work_station are byte-identical to before ung19",
      _hashlib.sha256(chr(10).join(repr(r) for r in _guard_old).encode("utf-8")).hexdigest()
      == "ffef4cc3649f2ea82c9a023c146d3e85a02cb0ba535a9a7ffe030a2da87e3eb6", len(_guard_old))
check("G guard table covers only production and defect",
      set(r[0] for r in _guard_table) == {"production", "defect"}, set(r[0] for r in _guard_table))
check("G 11 representable combinations are kept out of the table", len(_representable) == 11, _representable)
for _spot in (("defect", "defect_ppm", "equipment", "kpi.defect_ppm.daily", "date", ("dimension",)),
               ("production", "plan_qty", "equipment", "prod.plan.daily", "date", ("dimension",)),
               ("production", "plan_qty", "date+equipment", "prod.plan.daily", "date", ("dimension",))):
    check("G spot row in table: %s" % (_spot,), _spot in _guard_table)
_bad_build = []
for (_entity, _metric, _gb, _old_id, _old_gb, _diag) in _guard_table:
    _plan = {"entity": _entity, "action": "statistic", "group_by": _gb.split("+"), "metrics": [_metric]}
    _out = QueryBuilder().build(dict(_plan))
    if _out.get("template_id") is not None or _out.get("mismatch") != ["dimension"]:
        _bad_build.append((_entity, _metric, _gb, _out.get("template_id"), _out.get("mismatch")))
check("G every table row loses its template through build() with dimension mismatch", not _bad_build, _bad_build[:5])
for (_entity, _metric, _gb, _old_id) in (("production", "defect_percent", "model", "prod.compare.models"),
                                     ("defect", "defect_ppm", "month", "kpi.defect_ppm.daily"),
                                     ("production", "plan_qty", "date+month", "prod.plan.daily")):
    _plan = {"entity": _entity, "action": "statistic", "group_by": _gb.split("+"), "metrics": [_metric]}
    _out = QueryBuilder().build(dict(_plan))
    check("G representable case keeps its template: %s %s %s" % (_entity, _metric, _gb),
          _out.get("template_id") == _old_id, _out.get("template_id"))


print("DAT — 0 loi / %d ca" % total if not fails else "CO LOI — %d loi / %d ca" % (fails, total))
raise SystemExit(1 if fails else 0)
