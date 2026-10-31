# -*- coding: utf-8 -*-
"""MUSE-B105 (3.7): the 'not supported' sentence names the part that really mismatches.

Old behaviour (measured on the origin commit): a question whose metric has no
template was answered with the generic mes_chua_co_api sentence, and an older
variant guessed the reason from the dimensions (line + month) even when the real
mismatch was the metric (takt_time). The fix: QueryBuilder.chan_doan decides the
mismatch kind (hanh_dong / chi_tieu / chieu) with the same tiers as template
selection, records it on the plan, and the single builder planner/khong_tuyen.py
reads only that list to pick a sentence whose labels come only from ontology
(nhan / khung.cau_chung). A missing label falls back to a generic phrase,
never to a technical key; an unknown reason falls back to the generic sentence.

Coverage (all through the real /analyze with fake MES / LLM, 0 real data):
  A. 3 mismatch kinds x vi/en/ko through /analyze, plus controls that DO have a
     route and must return data. hanh_dong is not reachable from plain question
     text (ontology actions are only report/statistic/query), so it is covered
     at the chan_doan / khong_tuyen layer (section C).
  B. Every template entity and every template group_by has a label in all locales.
  C. Unit layer: chan_doan kinds, hanh_dong sentences, thieu_chi_so sentence,
     unknown reason -> None (caller uses the generic sentence).
  D. No sentence contains a technical key or a digit.
  E. 3 mutations on a copy of khong_tuyen.py must be caught.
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
    "PORT": "8000", "TOOL_SCHEMA_ENABLED": "false", "DATABASE_ENABLED": "false",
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
from app.planner import khong_tuyen as kt  # noqa: E402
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


async def _intent(query):
    return {"intent": "statistic", "source": "b105"}


async def _none(**kw):
    return None


async def _pt(**kw):
    return "nhan xet gia"


groq_keys.has_keys = lambda: True
groq_keys.chat_async = _cam
appmod.intent_parser.parse = _intent
synthesis.generate_analysis = _pt
appmod.context_manager = _Ctx()
history.record_exchange = _none
llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
client = TestClient(appmod.app, raise_server_exceptions=False)


def hoi(cau, loc):
    mes_gateway._mem_cache.clear()
    mes_gateway._flight_locks.clear()
    mes_gateway._semaphore = None
    CAP.clear()
    r = goi_analyze(client, "/analyze", khong_token=True,
                    json={"input": cau, "context": {"mesToken": USER, "locale": loc, "factoryCode": "TMS",
                                                     "session_id": "s-b105-%s" % loc, "userId": "u@b105"}},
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
MARK = {"vi": {"chi_tieu": "chỉ tiêu bạn hỏi", "chieu": "theo", "duoc": "hiện xem được"},
        "en": {"chi_tieu": "requested figure", "chieu": "by", "duoc": "Available breakdowns"},
        "ko": {"chi_tieu": "요청하신 지표", "chieu": "기준으로", "duoc": "현재 다음"}}
CAU = {
    "vi": {"chi_tieu": "takt time theo line TMS tháng 8/2026",
           "chieu": "tỷ lệ lỗi theo máy TMS tháng 8/2026",
           "ket_hop": "tỷ lệ lỗi theo máy và model TMS tháng 8/2026",
           "control": "sản lượng theo line TMS tháng 8/2026",
           "control2": "tỷ lệ lỗi theo line TMS tháng 8/2026"},
    "en": {"chi_tieu": "show takt time by line at TMS in August 2026",
           "chieu": "show defect rate by machine at TMS in August 2026",
           "ket_hop": "show defect rate by machine and model at TMS in August 2026",
           "control": "show production output by line at TMS in August 2026",
           "control2": "show defect rate by line at TMS in August 2026"},
    "ko": {"chi_tieu": "TMS 2026년 8월 라인별 takt time 보여줘",
           "chieu": "TMS 2026년 8월 생산상태별 불량률 보여줘",
           "ket_hop": "TMS 2026년 8월 모델별 공정별 불량률 보여줘",
           "control": "TMS 2026년 8월 라인별 생산량 보여줘",
           "control2": "TMS 2026년 8월 라인별 불량률 보여줘"},
}
# Requested dimensions per kind per locale (ko has no equipment synonym, so its
# single-dimension case uses order status, and its combined case uses model+process).
DIMS_KIND = {"chi_tieu": {"vi": ("line", "month"), "en": ("line", "month"), "ko": ("line", "month")},
             "chieu": {"vi": ("equipment",), "en": ("equipment",), "ko": ("prodStatus",)},
             "ket_hop": {"vi": ("equipment", "model"), "en": ("equipment", "model"),
                        "ko": ("model", "process")}}
KEYS = ["takt_time", "warehouse_query", "defect_ppm", "plan_qty", "defect_percent",
        "MesChuaCoApi", "khong_khop", "template_id"]
DIM = {"vi": {"line": "line", "month": "tháng", "model": "model", "process": "công đoạn",
             "equipment": "máy", "prodStatus": "trạng thái lệnh"},
       "en": {"line": "line", "month": "month", "model": "model", "process": "process",
             "equipment": "machine", "prodStatus": "order status"},
       "ko": {"line": "라인", "month": "월", "model": "모델", "process": "공정",
             "equipment": "설비", "prodStatus": "지시 상태"}}

for loc in LOC:
    for kind in ("chi_tieu", "chieu", "ket_hop"):
        dims = DIMS_KIND[kind][loc]
        code, b = hoi(CAU[loc][kind], loc)
        txt = b.get("chat_text") or ""
        head = txt.split(MARK[loc]["duoc"])[0]
        # 'ty le loi' resolves to production's defect_percent in this product, so the
        # dimension cases below are production cases; chi_tieu makes no MES call at
        # all, while the dimension cases may still call the defect join during
        # planning — the requested figure's own route (/productionOrder/search)
        # must never be called.
        mes_ok = (not CAP) if kind == "chi_tieu" else not any(c["path"] == "/productionOrder/search" for c in CAP)
        check("A %s %s: 200 + error mes_chua_co_api + requested route not called" % (loc, kind),
              code == 200 and b.get("error") == "mes_chua_co_api" and mes_ok, (code, b.get("error"), CAP))
        check("A %s %s: names the entity label" % (loc, kind), LBL[loc]["production"] in txt, txt)
        if kind == "chi_tieu":
            check("A %s chi_tieu: kind marker, and the unsupported part names NO dimension" % loc,
                  MARK[loc]["chi_tieu"] in head and all(DIM[loc][d] not in head for d in dims), head)
        else:
            check("A %s %s: names the requested dimensions in the unsupported part" % (loc, kind),
                  MARK[loc]["chieu"] in head and all(DIM[loc][d] in head for d in dims), head)
        check("A %s %s: states what IS viewable" % (loc, kind), MARK[loc]["duoc"] in txt, txt)
        check("A %s %s: no technical key, no digit" % (loc, kind),
              not any(k in txt for k in KEYS) and not re.search(r"\d", txt), txt)
    code, b = hoi(CAU[loc]["control"], loc)
    check("A %s control: a question with a route still returns data" % loc,
          code == 200 and b.get("error") is None and (b.get("planner_result") or {}).get("count", 0) > 0,
          (code, b.get("error"), b.get("planner_result")))
    # control2 (defect rate by line): the fake rows carry no defect fields, so the
    # route proof here is no error + MES actually called, not a row count.
    code, b = hoi(CAU[loc]["control2"], loc)
    check("A %s control2: a question with a route is not told unsupported" % loc,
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
    check("B entity %s has a label in all 3 locales" % e, all(kt.nhan("chi_so", e, i) for i in range(3)), e)
for g in sorted(gbs):
    check("B dimension %s has a label in all 3 locales" % g, all(kt.nhan("chieu", g, i) for i in range(3)), g)


# ------------------------------------------------------------------ C. unit layer
qb = QueryBuilder()
check("C chan_doan hanh_dong", qb.chan_doan("defect", ["khong_co_hanh_dong"], ["line"], None) == ["hanh_dong"])
check("C chan_doan chi_tieu", qb.chan_doan("production", ["statistic"], ["line", "month"], ["takt_time"]) == ["chi_tieu"])
check("C chan_doan chieu", qb.chan_doan("defect", ["statistic"], ["model"], ["defect_ppm"]) == ["chieu"])
check("C chan_doan order-insensitive", qb.chan_doan("production", ["statistic"], ["month", "line"], None) == [])
WH_LBL = {"vi": "tra cứu kho", "en": "warehouse lookup", "ko": "창고 조회"}
for loc in LOC:
    s = kt.cau_tra_loi(MesChuaCoApi("warehouse_query", None, khong_khop=["hanh_dong"]), loc)
    check("C hanh_dong %s: warehouse label, no key, no digit" % loc,
          bool(s) and WH_LBL[loc] in s and "warehouse_query" not in s and not re.search(r"\d", s), s)
    check("C unknown reason %s -> None (caller uses the generic sentence)" % loc,
          kt.cau_tra_loi(MesChuaCoApi("production", None), loc) is None)
    s = kt.cau_tra_loi({"ly_do": "thieu_chi_so"}, loc)
    check("C thieu_chi_so %s: asks for the metric with examples" % loc,
          bool(s) and LBL[loc]["production"] in s, s)


# ------------------------------------------------------------------ E. mutations
def _load_mut(name, pairs):
    d = tempfile.mkdtemp(prefix="b105mut_")
    src = open(os.path.join(BACKEND, "app", "planner", "khong_tuyen.py"), encoding="utf-8").read()
    for old, new in pairs:
        assert old in src, old
        src = src.replace(old, new, 1)
    p = os.path.join(d, "kt_mut.py")
    open(p, "w", encoding="utf-8").write(src)
    spec = importlib.util.spec_from_file_location("kt_mut_" + name, p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m._doc = kt._ontology()  # the copy lives outside the app tree, so reuse the real ontology
    return m


TAKT = MesChuaCoApi("production", ["takt_time"], khong_khop=["chi_tieu"], chieu=["line", "month"])
CHIEU = MesChuaCoApi("defect", ["defect_ppm"], khong_khop=["chieu"], chieu=["model"])
try:
    m1 = _load_mut("old_way", [("if \"chieu\" in kk and chieu:", "if chieu:")])
    s1 = m1.cau_tra_loi(TAKT, "vi") or ""
    check("E mutation old-way (reason from non-empty dimension) is caught",
          "theo line" in s1.split("hiện xem được")[0] and s1 != kt.cau_tra_loi(TAKT, "vi"), s1)
except AssertionError as e:
    check("E mutation old-way applied", False, e)
try:
    m2 = _load_mut("no_label", [("return str(t) if t and str(t).strip() else None",
                                 "return None if str(khoa) == \"model\" else (str(t) if t and str(t).strip() else None)")])
    s2 = m2.cau_tra_loi(CHIEU, "vi") or ""
    check("E mutation missing dimension label is caught (generic phrase, no key)",
          "cách nhóm này" in s2 and "theo model" not in s2 and "model" not in s2.split("hiện xem được")[0], s2)
except AssertionError as e:
    check("E mutation no-label applied", False, e)
try:
    m3 = _load_mut("swap", [("if \"chieu\" in kk and chieu:", "if \"chi_tieu\" in kk:"),
                            ("elif \"chi_tieu\" in kk:", "elif \"chieu\" in kk and chieu:")])
    s3a = m3.cau_tra_loi(TAKT, "vi") or ""
    s3b = m3.cau_tra_loi(CHIEU, "vi") or ""
    check("E mutation swapped chi_tieu/chieu is caught",
          "theo line" in s3a.split("hiện xem được")[0] and "chỉ tiêu bạn hỏi" in s3b, (s3a, s3b))
except AssertionError as e:
    check("E mutation swap applied", False, e)

print("DAT — 0 loi / %d ca" % total if not fails else "CO LOI — %d loi / %d ca" % (fails, total))
raise SystemExit(1 if fails else 0)
