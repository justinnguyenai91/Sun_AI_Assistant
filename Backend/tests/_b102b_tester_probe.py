# -*- coding: utf-8 -*-
"""B102 (BAI 47 G2) — probe cua test_b102.py: chay /analyze that (TestClient) NHIEU LUOT trong cung mot phien, MES gia
qua monkeypatch mes_gateway.request (theo luot: 599/404/500/ConnectTimeout/401 hay 200), ContextManager THAT
(extract_and_save_context / merge_context_with_request / _drop_if_stale) chi thay kho luu bang dict trong bo nho.
0 Groq / MES / DB. In 1 dong JSON: moi chuoi -> moi luot {http, error, chat_text, goi:[(host, path, from, to)], ctx}.

Doi so 1 = thu muc Backend can chay (cay hien tai, ban goc giai nen, ban dot bien trong mkdtemp); doi so 2 (tuy chon)
= ten chuoi, cach nhau dau phay.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import contextlib
import io
import json
import os
import sys

BACKEND = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else \
    os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SVC = "TOK-OK-b102-dich-vu-hop-le"

for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + ["MES_FACTORY_ROUTES",
                                                                              "MES_FACTORY_API_CODES",
                                                                              "MES_API_TOKEN"]:
    os.environ.pop(_k, None)
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC,
    "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": "khoa-api-sun-b102-khong-phai-mes", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b102:x@127.0.0.1:1/khong_co",
})
sys.path.insert(0, BACKEND)
# 1B gate F: current tree = one brain (one selector call per question, faked below). The old commit that
# test_b102b_tester unpacks has no turn_record.py: it keeps the legacy path (selector off).
ONE_BRAIN = os.path.exists(os.path.join(BACKEND, "app", "planner", "turn_record.py"))
if not ONE_BRAIN:
    os.environ["TOOL_SCHEMA_ENABLED"] = "false"
import _fake_selector as fs  # noqa: E402
import _mig_plan as mp  # noqa: E402
import _ticket_plan as _tp  # noqa: E402  (E158: fake selector answers tickets, like prod)

# MES tung luot: ("ok", None) | ("http", ma) | ("loi", ten lop httpx) | ("quyen", (ma, statusCode))
OK, H599, H404, H500 = ("ok", None), ("http", 599), ("http", 404), ("http", 500)
CT, Q401 = ("loi", "ConnectTimeout"), ("quyen", (401, "unauthorized_invalid_token"))
# B102b: loi KHAC 3 loai httpx + MES tra 200 nhung rong / hong
PHA_RT, PHA_VE = ("pha", "RuntimeError"), ("pha", "ValueError")  # loi thoat khoi buoc doc du lieu cua planner
RT, ATO, HONG, RONG = ("ngoai_le", "RuntimeError"), ("ngoai_le", "TimeoutError"), ("hong", None), ("rong", None)

# Chuoi: (ten, locale, [(cau, mes)]). Cau eval goc (H1859 / H7383) + bien the vi/en/ko KHONG co trong eval.
HOST = lambda tms, dj: ("host", {"TMS": tms, "DJVN": dj})
CHUOI = [
    # (ten, locale, [(cau, mes[, opts])]); opts: sid (phien rieng), uid (userId), fc (factoryCode ngu canh)
    # (1) luot 1 bi hoi lai ky, luot 2 tra loi "thang 9"
    ("t_hoi_ky", "vi", [("sản lượng TMS", OK), ("tháng 9", OK)]),
    ("t_hoi_ky_loi", "vi", [("sản lượng TMS", H599), ("tháng 9/2026", OK)]),
    # (2) nhieu nha may, mot nua loi
    ("t_nn_dj_loi", "vi", [("sản lượng TMS và DJVN tháng 9/2026", HOST(OK, H599)), ("theo line thì sao?", OK)]),
    ("t_nn_tms_loi", "vi", [("sản lượng TMS và DJVN tháng 9/2026", HOST(H599, OK)), ("theo line thì sao?", OK)]),
    ("t_nn_ca_hai_loi", "vi", [("sản lượng TMS và DJVN tháng 9/2026", HOST(H599, H599)), ("thế còn DJVN?", OK)]),
    ("t_nn_ok", "vi", [("sản lượng TMS và DJVN tháng 9/2026", OK), ("theo line thì sao?", OK)]),
    # (3) 401 roi cung phien: cung user / user khac
    ("t_401_cung", "vi", [("sản lượng TMS tháng 9/2026", Q401, {"uid": "u1"}), ("thế còn DJVN?", OK, {"uid": "u1"})]),
    ("t_401_khac", "vi", [("sản lượng TMS tháng 9/2026", Q401, {"uid": "u1"}), ("thế còn DJVN?", OK, {"uid": "u2"})]),
    # (4) abstain / hoi lai giua chuoi khong lam hong ngu canh
    ("t_abstain_giua", "vi", [("sản lượng TMS tháng 9/2026", H599), ("bạn có thể đặt vé máy bay giúp tôi không?", OK),
                              ("thế còn DJVN?", OK)]),
    ("t_hoi_lai_hq", "vi", [("sản lượng TMS", OK), ("hôm qua", OK)]),
    ("t_loi_roi_hq", "vi", [("sản lượng TMS tháng 9/2026", H599), ("hôm qua thì sao?", OK)]),
    # (5) loi roi loi: luot 2 loi o ky khac, luot 3 phai ke thua luot 2
    ("t_loi_loi", "vi", [("sản lượng TMS tháng 9/2026", H599), ("thế còn DJVN tháng 8/2026?", H404), ("còn DJVN thì sao?", OK)]),
    # (2b) nhieu nha may that: context.factoryCodes
    ("t_mf_tms_loi", "vi", [("sản lượng tháng 9/2026", HOST(H599, OK), {"fcs": ["TMS", "DJVN"]}), ("theo line thì sao?", OK)]),
    ("t_mf_dj_loi", "vi", [("sản lượng tháng 9/2026", HOST(OK, H599), {"fcs": ["TMS", "DJVN"]}), ("theo line thì sao?", OK)]),
    ("t_mf_hai_loi", "vi", [("sản lượng tháng 9/2026", HOST(H599, H599), {"fcs": ["TMS", "DJVN"]}), ("theo line thì sao?", OK)]),
    ("t_mf_hai_loi_dj", "vi", [("sản lượng tháng 9/2026", HOST(H599, H404), {"fcs": ["DJVN", "TMS"]}), ("thế còn TMS?", OK)]),
    ("t_mf_ok", "vi", [("sản lượng tháng 9/2026", OK, {"fcs": ["TMS", "DJVN"]}), ("theo line thì sao?", OK)]),
    # (4b) cong hoi lai ky / nha may o giua chuoi
    ("t_hoi_ky_dj", "vi", [("sản lượng DJVN", OK), ("tháng 9", OK)]),
    ("t_gate_giua", "vi", [("sản lượng DJVN tháng 9/2026", OK), ("sản lượng", OK), ("hôm qua", OK)]),
    ("t_gate_giua_loi", "vi", [("sản lượng DJVN tháng 9/2026", H599), ("sản lượng", OK), ("hôm qua", OK)]),
    ("t_tuong_lai", "vi", [("sản lượng DJVN tháng 9/2026", OK), ("sản lượng DJVN ngày mai", OK), ("hôm qua", OK)]),
    ("t_rong_bd", "vi", [("sản lượng theo line TMS tháng 9/2026", OK), ("sản lượng theo line TMS hôm nay", RONG), ("vẽ biểu đồ cột", OK)]),
    ("t_rong_bang", "vi", [("sản lượng theo line TMS tháng 9/2026", OK), ("sản lượng theo line TMS hôm nay", RONG), ("line nào cao nhất?", OK)]),
    ("t_thieu_nm", "vi", [("sản lượng tháng 9/2026", OK, {"fc": ""}), ("TMS", OK, {"fc": ""})]),
    ("t_thieu_nm2", "vi", [("sản lượng tháng 9/2026", OK, {"fc": ""}), ("hôm qua", OK, {"fc": ""})]),
    # (6) loi la sau thanh cong khac nha may
    ("t_ok_loi_dj", "vi", [("sản lượng TMS tháng 9/2026", OK), ("thế còn DJVN?", H599), ("theo line?", OK)]),
]


# ---- the plan a correct LLM returns for each question of the chains (verbatim frame substrings) ----
_p, _named, _cal = mp.plan, mp.named, mp.cal
PLANS = {
    "sản lượng DJVN hôm qua": _p("san_luong", "DJVN", _cal("hôm qua", "ngay", "truoc"), nm="DJVN"),
    "sản lượng TMS hôm qua": _p("san_luong", "TMS", _cal("hôm qua", "ngay", "truoc"), nm="TMS"),
    "sản lượng TMS hôm nay": _p("san_luong", "TMS", _cal("hôm nay", "ngay", "nay"), nm="TMS"),
    "sản lượng hôm qua": _p("san_luong", per=_cal("hôm qua", "ngay", "truoc")),
    "sản lượng DJVN tháng 9": _p("san_luong", "DJVN", _named("tháng 9"), nm="DJVN"),
    "sản lượng TMS tháng 9": _p("san_luong", "TMS", _named("tháng 9"), nm="TMS"),
    "sản lượng TMS tháng 8/2026": _p("san_luong", "TMS", _named("tháng 8/2026"), nm="TMS"),
    "sản lượng DJVN tuần này": _p("san_luong", "DJVN", _cal("tuần này", "tuan", "nay"), nm="DJVN"),
    "sản lượng tháng 9/2026 TMS": _p("san_luong", "TMS", _named("tháng 9/2026"), nm="TMS"),
    "sản lượng TMS và DJVN tháng 9/2026": _p("san_luong", None, _named("tháng 9/2026"), nm=["TMS", "DJVN"]),
    "sản lượng TMS": _p("san_luong", "TMS", nm="TMS"),
    "sản lượng DJVN": _p("san_luong", "DJVN", nm="DJVN"),
    "tháng 9": _p("san_luong", per=_named("tháng 9"), follow=True),
    "tháng 9/2026": _p("san_luong", per=_named("tháng 9/2026"), follow=True),
    "hôm qua": _p("san_luong", per=_cal("hôm qua", "ngay", "truoc"), follow=True),
    "hôm qua thì sao?": _p("san_luong", per=_cal("hôm qua", "ngay", "truoc"), follow=True),
    "sản lượng TMS tháng 9/2026": _p("san_luong", "TMS", _named("tháng 9/2026"), nm="TMS"),
    "sản lượng DJVN tháng 9/2026": _p("san_luong", "DJVN", _named("tháng 9/2026"), nm="DJVN"),
    "sản lượng tháng 9/2026": _p("san_luong", per=_named("tháng 9/2026")),
    "sản lượng TMS tuần này": _p("san_luong", "TMS", _cal("tuần này", "tuan", "nay"), nm="TMS"),
    "sản lượng DJVN tháng 8/2026": _p("san_luong", "DJVN", _named("tháng 8/2026"), nm="DJVN"),
    "sản lượng DJVN hôm nay": _p("san_luong", "DJVN", _cal("hôm nay", "ngay", "nay"), nm="DJVN"),
    "sản lượng DJVN ngày mai": _p("san_luong", "DJVN", {"kieu": "khong_ro", "nguyen_van": "ngày mai"}, nm="DJVN"),
    "thế còn DJVN?": _p("san_luong", "DJVN", follow=True, nm="DJVN"),
    "thế còn TMS?": _p("san_luong", "TMS", follow=True, nm="TMS"),
    "thế còn DJVN tháng 8/2026?": _p("san_luong", "DJVN", _named("tháng 8/2026"), follow=True, nm="DJVN"),
    "còn DJVN thì sao?": _p("san_luong", "DJVN", follow=True, nm="DJVN"),
    "theo line thì sao?": _p("san_luong", gb="line", follow=True),
    "theo line?": _p("san_luong", gb="line", follow=True),
    "TMS": _p("san_luong", "TMS", follow=True, nm="TMS"),
    "sản lượng": _p("san_luong", follow=True),
    "sản lượng theo line TMS tháng 9/2026": _p("san_luong", "TMS", _named("tháng 9/2026"), "line", nm="TMS"),
    "sản lượng theo line TMS hôm nay": _p("san_luong", "TMS", _cal("hôm nay", "ngay", "nay"), "line", nm="TMS"),
    "vẽ biểu đồ cột": mp.about(hien_thi={"bieu_do": "bar"}),
    "line nào cao nhất?": _p("san_luong", gb="line", follow=True, sap_xep={"chieu": "giam", "nguyen_van": "cao nhất"}),
    "bạn có thể đặt vé máy bay giúp tôi không?": mp.chat(chu_the="khong_ro"),
}
CHAIN_PLANS = {}
# E138-R1 V2 (c): the fake selector answers like a real LLM reading its
# history window — the ask-back turn plus the short answer merge into one plan.
CHAIN_PLANS.update({
    ("t_hoi_ky_dj", "tháng 9"): _p("san_luong", "DJVN", _named("tháng 9"), follow=True, nm="DJVN"),
})
CUR = [""]


def main(chon):
    import httpx
    from fastapi.testclient import TestClient

    from app.adapters import mes_gateway, supply_service
    from app import app as appmod
    from app import history
    from app.ai import groq_keys, llm_router, synthesis
    from app.planner import context_manager as cm_mod

    MODE = [OK]
    GOI = []

    def _body_ok(url, params=None):
        rows = [{"lineCode": "L%d" % i, "planQty": 100, "actualQty": 90 + i, "defectQty": i,
                 "date": "2026-09-0%d" % (i + 1), "workDate": "2026-09-0%d" % (i + 1)} for i in range(3)]
        if isinstance(params, dict):
            tu = str(params.get("from") or params.get("startDate") or "")
            den = str(params.get("to") or params.get("endDate") or "")
            if tu or den:
                rows = [r for r in rows if (not tu or r["date"] >= tu)
                        and (not den or r["date"] <= den)]
        return json.dumps({"data": {"content": rows, "totalPages": 1, "totalElements": len(rows)}})

    def _resp(code, body, url):
        try:
            return mes_gateway.CachedResponse(code, body, url=url)
        except TypeError:
            return mes_gateway.CachedResponse(code, body)

    async def _req_gia(method, url, *, params=None, json_body=None, headers=None, timeout=60, verify=True,
                       retries=3, cacheable=True):
        import asyncio as _aio
        await _aio.sleep(0.02)
        u = str(url)
        host = "TMS" if "mes-a" in u else ("DJVN" if "mes-b" in u else "?")
        p = dict(params or {}) if isinstance(params, dict) else {}
        if isinstance(json_body, dict):
            p.update({k: v for k, v in json_body.items() if isinstance(v, (str, int))})
        GOI.append([host, u.split("?", 1)[0].split(".invalid", 1)[-1], str(p.get("from") or p.get("startDate") or ""),
                    str(p.get("to") or p.get("endDate") or "")])
        kieu, gt = MODE[0]
        if kieu == "host":
            kieu, gt = gt.get(host, OK)
        if kieu == "http":
            return _resp(gt, json.dumps({"statusCode": "loi_gia_%d" % gt}), url)
        if kieu == "loi":
            raise getattr(httpx, gt)("b102 gia lap %s" % gt)
        if kieu == "quyen":
            return _resp(gt[0], json.dumps({"statusCode": gt[1]}), url)
        if kieu == "ngoai_le":
            if gt == "TimeoutError":
                raise TimeoutError("b102b gia lap timeout asyncio")
            raise RuntimeError("mes_missing_access_token")
        if kieu == "hong":
            return _resp(200, "<<<khong phai json>>>", url)
        if kieu == "rong":
            return _resp(200, json.dumps({"data": {"content": [], "totalPages": 1, "totalElements": 0}}), url)
        try:
            _chain = CUR[0]
        except Exception:
            _chain = ""
        return _resp(200, _body_ok(url, p if _chain == "t_rong_bang" else None), url)

    mes_gateway.request = _req_gia

    from app.planner import planner as _pl_mod
    _data_that = _pl_mod.Planner._data_phase

    async def _data_pha(self, execution_plan):
        if MODE[0][0] == "pha":
            raise (RuntimeError if MODE[0][1] == "RuntimeError" else ValueError)("b102b gia lap loi adapter")
        return await _data_that(self, execution_plan)

    _pl_mod.Planner._data_phase = _data_pha

    class _RedisGia:
        """Redis trong bo nho (get/setex/set nx/delete/exists/expire) — bang vua xem + dau "chua co so" song qua luot."""

        def __init__(self):
            self.d = {}

        async def get(self, k):
            return self.d.get(k)

        async def setex(self, k, ttl, v):
            self.d[k] = v

        async def set(self, k, v, nx=False, ex=None):
            if nx and k in self.d:
                return False
            self.d[k] = v
            return True

        async def delete(self, k):
            self.d.pop(k, None)

        async def exists(self, k):
            return int(k in self.d)

        async def expire(self, k, t):
            return True

    from app.cache import redis_cache as rc_mod
    RG = _RedisGia()
    rc_mod.cache.enabled = True
    rc_mod.cache.redis_client = RG

    KHO = {}

    def _hop_le(sid):
        """B102b: phien_hop_le THAT (nhanh Redis, DB bat, chua co cuoc) sau luot: ngu canh co ma khong chu -> False."""
        import asyncio
        try:
            return asyncio.run(history._phien_redis_hop_le(sid, None, True))
        except Exception:
            return None

    class _CtxBoNho(cm_mod.ContextManager):
        """ContextManager THAT (extract_and_save_context, merge_context_with_request), kho luu = dict."""

        def __init__(self):
            super().__init__()
            self.luu = []

        async def get_or_create_conversation(self, **kw):
            return None

        async def save_message(self, **kw):
            self.luu.append({"session_id": kw.get("session_id"), "role": kw.get("role"),
                               "content": kw.get("content")})
            return None

        async def recent_messages(self, *a, **kw):
            return []

        async def recent_turns(self, session_id, user_id=None, limit=3, exclude_request_id=None):
            # DB is off in this probe, so the real window would be empty;
            # rebuild it from the in-memory messages saved above, oldest first.
            turns = []
            for m in self.luu:
                if m.get("session_id") != session_id:
                    continue
                if m.get("role") == "user":
                    turns.append({"question": m.get("content"), "answer": None})
                elif m.get("role") == "assistant" and turns and turns[-1]["answer"] is None:
                    turns[-1]["answer"] = {"query_type": None, "entity": None,
                                            "execution_plan": None, "result_rows": None}
            return turns[-int(limit):] if int(limit) > 0 else []

        async def get_context(self, session_id):
            return dict(KHO.get(session_id) or {})

        async def update_context(self, session_id, updates):
            KHO.setdefault(session_id, {}).update(dict(updates or {}))
            return True

    async def _cam(*a, **k):
        if a and fs.is_selector_call(a[0]):
            print("UNPLANNED selector question: %r" % fs.question_of(a[0]), file=sys.stderr)
        raise RuntimeError("b102: khong duoc goi Groq")

    async def _intent(query):
        return {"intent": "statistic", "source": "b102"}

    async def _rong(**kw):
        return None

    async def _pt(**kw):
        return "nhan xet gia"

    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = _cam
    if ONE_BRAIN:
        fs.install(lambda q: _tp.to_ticket(CHAIN_PLANS.get((CUR[0], q)) or PLANS.get(q)))
    # Record every selector call: the exact question it was asked and the full
    # user prompt (NGU CANH + HISTORY window + CAU HOI), for the (a)/(b) checks.
    SEL_PROMPTS = []
    _chat_goc = groq_keys.chat_async

    async def _ghi_nhan(payload, timeout=None, *a, **k):
        if fs.is_selector_call(payload):
            _usr = str((payload.get("messages") or [{}, {}])[-1].get("content") or "")
            SEL_PROMPTS.append((fs.question_of(payload), _usr))
        return await _chat_goc(payload, timeout, *a, **k)

    groq_keys.chat_async = _ghi_nhan
    appmod.intent_parser.parse = _intent
    synthesis.generate_analysis = _pt
    ctxm = _CtxBoNho()
    appmod.context_manager = ctxm
    cm_mod.context_manager = ctxm
    history.record_exchange = _rong

    async def _chu_phien(*a, **k):
        return True

    if os.environ.get("B102B_STUB_PHIEN") == "1":
        history.phien_hop_le = _chu_phien
    llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"

    client = TestClient(appmod.app, raise_server_exceptions=False)
    key = os.environ["API_KEYS"]
    kq = {}
    for ten, loc, luot in CHUOI:
        if chon and ten not in chon:
            continue
        sid = "b102-" + ten
        CUR[0] = ten
        KHO.pop(sid, None)
        for _k in [k for k in RG.d if k.startswith("session:%s" % sid)]:
            RG.d.pop(_k, None)
        kq[ten] = []
        for _lt in luot:
            cau, mes = _lt[0], _lt[1]
            _op = _lt[2] if len(_lt) > 2 else {}
            mes_gateway._mem_cache.clear()
            mes_gateway._flight_locks.clear()
            mes_gateway._semaphore = None
            try:
                supply_service._token_cache.clear()
            except Exception:
                pass
            try:
                from app.adapters import oee_service
                oee_service._service = None
            except Exception:
                pass
            for _k in [k for k in RG.d if not k.startswith(("session:", "cho_ky", "ngu_canh"))]:
                RG.d.pop(_k, None)  # cache du lieu MES / LLM: moi luot goi MES gia that
            GOI.clear()
            MODE[0] = mes
            n_nhan = len(SEL_PROMPTS)
            try:
                r = goi_analyze(client, "/analyze", json={"input": cau, "context": dict({"mesToken": "token-test-b111-gia", "locale": loc, "factoryCode": _op.get("fc", "TMS"),
                                                                     "session_id": sid}, **({"userId": _op["uid"]} if "uid" in _op else {}), **({"factoryCodes": _op["fcs"]} if "fcs" in _op else {}))},
                                headers={"Authorization": "Bearer " + key})
            finally:
                MODE[0] = OK
            try:
                b = r.json()
            except Exception:
                b = {}
            c = KHO.get(sid) or {}
            kq[ten].append({"cau": cau, "http": r.status_code, "error": b.get("error"),
                            "chat_text": (b.get("chat_text") or "")[:400],
                            "goi": [list(x) for x in dict.fromkeys(tuple(g) for g in GOI)],
                            "bang": "session:%s:last_result" % sid in RG.d,
                            "chu": "session:%s:chu" % sid in RG.d,
                            "sid_tra": b.get("session_id") == sid,
                            "hop_le": _hop_le(sid),
                            "chua_co_so": json.loads(RG.d.get("session:%s:chua_co_so" % sid) or "null"),
                            "chart": bool((b.get("decision") or {}).get("chart_spec")) if isinstance(b.get("decision"), dict) else False,
                            "ctx": {k: c.get(k) for k in ("factory_code", "factory_codes", "last_time_from", "last_time_to",
                                                          "last_entity", "last_group_by")},
                            "chon": [q for q, _ in SEL_PROMPTS[n_nhan:]],
                            "nhan": [p for _, p in SEL_PROMPTS[n_nhan:]]})
    if (not chon) or ("par" in chon):
        import asyncio
        import httpx as _hx

        async def _song_song():
            tr = _hx.ASGITransport(app=appmod.app)
            out = {}
            async with _hx.AsyncClient(transport=tr, base_url="http://t") as ac:
                H = {"Authorization": "Bearer " + key}

                async def goi(sid, cau, fc="TMS"):
                    r = await goi_analyze(ac, "/analyze", json={"input": cau, "context": {"mesToken": "token-test-b111-gia", "locale": "vi", "factoryCode": fc,
                                                                                  "session_id": sid}}, headers=H)
                    return r.json()
                for sid in ("par-A", "par-B", "par-C", "par-D"):
                    KHO.pop(sid, None)
                mes_gateway._mem_cache.clear()
                MODE[0] = ("host", {"TMS": H599, "DJVN": OK})
                # 4 phien dong thoi: A loi TMS thang 9, B OK DJVN thang 8, C loi TMS tuan nay, D OK DJVN hom nay
                await asyncio.gather(goi("par-A", "sản lượng TMS tháng 9/2026"), goi("par-B", "sản lượng DJVN tháng 8/2026"),
                                     goi("par-C", "sản lượng TMS tuần này"), goi("par-D", "sản lượng DJVN hôm nay"))
                out["lt1"] = {k: {x: (KHO.get(k) or {}).get(x) for x in ("factory_code", "last_time_from", "last_time_to")}
                              for k in ("par-A", "par-B", "par-C", "par-D")}
                MODE[0] = OK
                GOI.clear()
                rs = await asyncio.gather(goi("par-A", "thế còn DJVN?"), goi("par-B", "thế còn TMS?"),
                                          goi("par-C", "thế còn DJVN?"), goi("par-D", "thế còn TMS?"))
                out["lt2"] = {k: {x: (KHO.get(k) or {}).get(x) for x in ("factory_code", "last_time_from", "last_time_to")}
                              for k in ("par-A", "par-B", "par-C", "par-D")}
                out["lt2_sid"] = [r.get("session_id") for r in rs]
                out["lt2_text"] = [(r.get("chat_text") or "")[:70] for r in rs]
            return out
        kq["par"] = asyncio.run(_song_song())
    return kq


if __name__ == "__main__":
    _chon = set(x for x in (sys.argv[2].split(",") if len(sys.argv) > 2 else []) if x)
    _log = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(_log):
        import logging
        logging.basicConfig(stream=_log, level=getattr(logging, os.environ.get("B102_LOG", "WARNING")), force=True)
        out = main(_chon)
    print(json.dumps({"kq": out, "log": _log.getvalue()[-100000:]}, ensure_ascii=False))
