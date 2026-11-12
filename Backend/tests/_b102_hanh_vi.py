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
# test_b102 unpacks to reproduce the bug has no turn_record.py: it keeps the legacy path (selector off).
ONE_BRAIN = os.path.exists(os.path.join(BACKEND, "app", "planner", "turn_record.py"))
if not ONE_BRAIN:
    os.environ["TOOL_SCHEMA_ENABLED"] = "false"
import _fake_selector as fs  # noqa: E402
import _ticket_plan as _tp  # noqa: E402  (E158: fake selector answers tickets, like prod)

# MES tung luot: ("ok", None) | ("http", ma) | ("loi", ten lop httpx) | ("quyen", (ma, statusCode))
OK, H599, H404, H500 = ("ok", None), ("http", 599), ("http", 404), ("http", 500)
CT, Q401 = ("loi", "ConnectTimeout"), ("quyen", (401, "unauthorized_invalid_token"))
# B102b: loi KHAC 3 loai httpx + MES tra 200 nhung rong / hong
PHA_RT, PHA_VE = ("pha", "RuntimeError"), ("pha", "ValueError")  # loi thoat khoi buoc doc du lieu cua planner
RT, ATO, HONG, RONG = ("ngoai_le", "RuntimeError"), ("ngoai_le", "TimeoutError"), ("hong", None), ("rong", None)
# B102b-loi (a): loi KHAI BAO nguoi hoi sau khi chot ke hoach (token hong tran / boc trong loi khac)
TKH, TKH_BOC = ("khai_bao", "tran"), ("khai_bao", "boc")

# Chuoi: (ten, locale, [(cau, mes)]). Cau eval goc (H1859 / H7383) + bien the vi/en/ko KHONG co trong eval.
CHUOI = [
    # --- eval goc H1859.1 -> .3 / .5 (lan nay luot 1 MES 599, luot sau MES tra loi)
    ("h1859_dj", "vi", [("Bạn thấy sản lượng TMS nay thế nào ?", H599), ("Thế còn DJVN thì sao ?", OK)]),
    ("h1859_tl", "vi", [("Bạn thấy sản lượng TMS nay thế nào ?", H599),
                        ("Tốt lắm thế còn tỉ lệ defect theo từng line thì sao ?", OK)]),
    # --- eval goc H1859.9 -> .10 (sau mot luot thanh cong ky khac)
    ("h1859_hq", "vi", [("tỷ lệ lỗi theo line TMS tháng 8/2026", OK), ("thế hôm qua ?", H599),
                        ("chi tiết là lỗi gì thế ?", OK)]),
    # --- eval goc H7383.5: OEE DJVN hom nay loi sau luot T7 thanh cong
    ("h7383", "vi", [("OEE theo line của DJVN tháng 7/2026", OK), ("OEE theo line của DJVN hôm nay", H599),
                     ("sản lượng theo line thì sao?", OK)]),
    # --- bien the (khong co trong eval): ma loi khac, ky khac, ngon ngu khac
    ("vi_404_tuan", "vi", [("sản lượng TMS tuần này", H404), ("còn DJVN?", OK)]),
    ("vi_500_t9", "vi", [("tổng sản lượng tháng 9/2026 của TMS", H500), ("chia theo line thì sao?", OK)]),
    ("vi_ct_homqua", "vi", [("thời gian dừng máy TMS hôm qua", CT), ("còn DJVN thì sao?", OK)]),
    ("vi_401_t8", "vi", [("sản lượng DJVN tháng 8/2026", Q401), ("theo line thì sao?", OK)]),
    ("en_599", "en", [("show the production output at TMS for September 2026", H599),
                      ("what about DJVN?", OK)]),
    ("ko_599", "ko", [("TMS 2026년 9월 생산량 보여줘", H599), ("DJVN은요?", OK)]),
    # --- B102b: loi KHAC 3 loai httpx, MES tra rong / hong, ngon ngu khac, doi ky "con tuan truoc?"
    ("b_runtime", "vi", [("sản lượng TMS tháng 9/2026", RT), ("thế còn DJVN?", OK)]),
    ("b_timeout_asyncio", "vi", [("sản lượng TMS hôm nay", ATO), ("thế còn DJVN?", OK)]),
    ("b_pha_runtime", "vi", [("sản lượng TMS tháng 9/2026", PHA_RT), ("thế còn DJVN?", OK)]),
    ("b_pha_value_en", "en", [("show the production output at TMS for September 2026", PHA_VE), ("what about DJVN?", OK)]),
    ("b_pha_doi_ky", "vi", [("sản lượng TMS tuần này", OK), ("còn tuần trước?", PHA_VE), ("thế còn DJVN?", OK)]),
    ("b_hong", "vi", [("sản lượng TMS tháng 9/2026", HONG), ("thế còn DJVN?", OK)]),
    ("b_rong", "vi", [("sản lượng TMS tháng 9/2026", RONG), ("thế còn DJVN?", OK)]),
    ("b_en_runtime", "en", [("show the production output at TMS for September 2026", RT), ("what about DJVN?", OK)]),
    ("b_ko_rong", "ko", [("TMS 2026년 9월 생산량 보여줘", RONG), ("DJVN은요?", OK)]),
    ("b_doi_ky", "vi", [("sản lượng TMS tuần này", OK), ("còn tuần trước?", RT), ("thế còn DJVN?", OK)]),
    # B102b-loi (a): luot 2 token hong (tran / boc) -> ngu canh + dau + chu phien giu nguyen nhu sau luot 1
    ("b_kb_tran", "vi", [("sản lượng TMS tháng 9/2026", OK), ("thế còn DJVN tuần này?", TKH)]),
    ("b_kb_boc", "en", [("show the production output at TMS for September 2026", OK),
                        ("what about DJVN this week?", TKH_BOC)]),
    ("b_rong_bd", "vi", [("sản lượng theo line TMS tháng 9/2026", OK), ("sản lượng theo line TMS hôm nay", RONG),
                         ("vẽ biểu đồ cột", OK)]),
    ("b_doi_ky_rong", "vi", [("sản lượng theo line TMS tháng 9/2026", OK), ("sản lượng theo line TMS hôm nay", RONG),
                             ("line nào cao nhất?", OK)]),
    # --- doi chung: luot 1 thanh cong (hanh vi cu phai giu)
    ("dc_ok", "vi", [("sản lượng TMS tháng 9/2026", OK), ("còn DJVN thì sao?", OK)]),
    # --- luot loi tu ke thua ky luot truoc: ngu canh giu nguyen (khong xoa, khong ghi rac)
    ("loi_ke_thua", "vi", [("sản lượng TMS tháng 9/2026", OK), ("sản lượng", H599)]),
    # --- "chua co so" (S1 07:58): sau luot loi, bang vua xem con la so ky CU -> cau hoi tren bang khong duoc tra so cu
    ("so_cu_vi", "vi", [("sản lượng theo line DJVN tháng 7/2026", OK), ("sản lượng theo line DJVN hôm nay", H599),
                        ("line nào cao nhất?", OK)]),
    ("so_cu_bd_en", "en", [("production by line at DJVN for July 2026", OK), ("production by line at DJVN today", H599),
                        ("draw a bar chart", OK)]),
    ("so_cu_ko", "ko", [("DJVN 2026년 7월 라인별 생산량", OK), ("DJVN 오늘 라인별 생산량", H599),
                        ("어느 라인이 가장 높아?", OK)]),
    ("so_cu_bd", "vi", [("sản lượng theo line TMS tháng 9/2026", OK), ("sản lượng theo line TMS hôm nay", H599),
                        ("vẽ biểu đồ cột", OK)]),
    # --- bang moi sau luot loi -> het dau "chua co so", hoi tren bang moi nhu thuong
    ("so_moi", "vi", [("sản lượng theo line TMS tháng 9/2026", OK), ("sản lượng theo line TMS hôm nay", H599),
                      ("sản lượng theo line TMS tháng 8/2026", OK), ("vẽ biểu đồ cột", OK)]),
]


# ---- the plan a correct LLM returns for each question of the chains (verbatim frame substrings) ----
import _mig_plan as mp  # noqa: E402

_p, _named, _cal = mp.plan, mp.named, mp.cal


_BAR = {"hien_thi": {"bieu_do": "bar"}}
PLANS = {
    "Bạn thấy sản lượng TMS nay thế nào ?": _p("san_luong", "TMS", _cal("nay", "ngay", "nay"), nm="TMS"),
    "Thế còn DJVN thì sao ?": _p("san_luong", "DJVN", follow=True, nm="DJVN"),
    "Tốt lắm thế còn tỉ lệ defect theo từng line thì sao ?": _p("loi", gb="line", follow=True, cs=["defect_percent"]),
    "tỷ lệ lỗi theo line TMS tháng 8/2026": _p("loi", "TMS", _named("tháng 8/2026"), "line", nm="TMS",
                                                  cs=["defect_percent"]),
    "thế hôm qua ?": _p("loi", None, _cal("hôm qua", "ngay", "truoc"), "line", follow=True, cs=["defect_percent"]),
    "chi tiết là lỗi gì thế ?": _p("loi", gb="symptom", follow=True),
    "OEE theo line của DJVN tháng 7/2026": _p("oee", "DJVN", _named("tháng 7/2026"), "line", nm="DJVN"),
    "OEE theo line của DJVN hôm nay": _p("oee", "DJVN", _cal("hôm nay", "ngay", "nay"), "line", nm="DJVN"),
    "sản lượng theo line thì sao?": _p("san_luong", gb="line", follow=True),
    "sản lượng TMS tuần này": _p("san_luong", "TMS", _cal("tuần này", "tuan", "nay"), nm="TMS"),
    "còn DJVN?": _p("san_luong", "DJVN", follow=True, nm="DJVN"),
    "tổng sản lượng tháng 9/2026 của TMS": _p("san_luong", "TMS", _named("tháng 9/2026"), nm="TMS"),
    "chia theo line thì sao?": _p("san_luong", gb="line", follow=True),
    "thời gian dừng máy TMS hôm qua": _p("dung_may", "TMS", _cal("hôm qua", "ngay", "truoc"), nm="TMS"),
    "còn DJVN thì sao?": _p("san_luong", "DJVN", follow=True, nm="DJVN"),
    "sản lượng DJVN tháng 8/2026": _p("san_luong", "DJVN", _named("tháng 8/2026"), nm="DJVN"),
    "theo line thì sao?": _p("san_luong", gb="line", follow=True),
    "show the production output at TMS for September 2026": _p(
        "san_luong", "TMS", _named("September 2026"), nm="TMS"),
    "what about DJVN?": _p("san_luong", "DJVN", follow=True, nm="DJVN"),
    "TMS 2026년 9월 생산량 보여줘": _p("san_luong", "TMS", _named("2026년 9월"), nm="TMS"),
    "DJVN은요?": _p("san_luong", "DJVN", follow=True, nm="DJVN"),
    "sản lượng TMS tháng 9/2026": _p("san_luong", "TMS", _named("tháng 9/2026"), nm="TMS"),
    "sản lượng TMS hôm nay": _p("san_luong", "TMS", _cal("hôm nay", "ngay", "nay"), nm="TMS"),
    "thế còn DJVN?": _p("san_luong", "DJVN", follow=True, nm="DJVN"),
    "còn tuần trước?": _p("san_luong", None, _cal("tuần trước", "tuan", "truoc"), follow=True),
    "thế còn DJVN tuần này?": _p("san_luong", "DJVN", _cal("tuần này", "tuan", "nay"), follow=True, nm="DJVN"),
    "what about DJVN this week?": _p("san_luong", "DJVN", _cal("this week", "tuan", "nay"), follow=True, nm="DJVN"),
    "sản lượng theo line TMS tháng 9/2026": _p("san_luong", "TMS", _named("tháng 9/2026"), "line", nm="TMS"),
    "sản lượng theo line TMS hôm nay": _p("san_luong", "TMS", _cal("hôm nay", "ngay", "nay"), "line", nm="TMS"),
    "sản lượng theo line TMS tháng 8/2026": _p("san_luong", "TMS", _named("tháng 8/2026"), "line", nm="TMS"),
    # MUSE-N9-B93C round 3 chain g_rong (_n9_b93c_v3_b102_chains.py)
    "sản lượng theo line TMS tháng 7/2026": _p("san_luong", "TMS", _named("tháng 7/2026"), "line", nm="TMS"),
    "sản lượng theo line TMS tháng 5/2026": _p("san_luong", "TMS", _named("tháng 5/2026"), "line", nm="TMS"),
    "vẽ biểu đồ cột": mp.about(**_BAR),
    "draw a bar chart": mp.about(**_BAR),
    "line nào cao nhất?": _p("san_luong", gb="line", follow=True, sap_xep={"chieu": "giam", "nguyen_van": "cao nhất"}),
    "어느 라인이 가장 높아?": _p("san_luong", gb="line", follow=True, sap_xep={"chieu": "giam", "nguyen_van": "가장 높아"}),
    "sản lượng theo line DJVN tháng 7/2026": _p("san_luong", "DJVN", _named("tháng 7/2026"), "line", nm="DJVN"),
    "sản lượng theo line DJVN hôm nay": _p("san_luong", "DJVN", _cal("hôm nay", "ngay", "nay"), "line", nm="DJVN"),
    "production by line at DJVN for July 2026": _p(
        "san_luong", "DJVN", _named("July 2026"), "line", nm="DJVN"),
    "production by line at DJVN today": _p("san_luong", "DJVN", _cal("today", "ngay", "nay"), "line", nm="DJVN"),
    "DJVN 2026년 7월 라인별 생산량": _p("san_luong", "DJVN", _named("2026년 7월"), "line", nm="DJVN"),
    "DJVN 오늘 라인별 생산량": _p("san_luong", "DJVN", _cal("오늘", "ngay", "nay"), "line", nm="DJVN"),
    "sản lượng": _p("san_luong", follow=True),
    # B108 rerun/correction: app.py rewrites "still DJVN?" / "yesterday?" into a full question BEFORE the selector,
    # so the selector sees (and a correct LLM plans) the rewritten full text
    "Bạn thấy sản lượng DJVN nay thế nào ?": _p("san_luong", "DJVN", _cal("nay", "ngay", "nay"), nm="DJVN"),
    "DJVN 2026년 9월 생산량 보여줘": _p("san_luong", "DJVN", _named("2026년 9월"), nm="DJVN"),
    "show the production output at DJVN for September 2026": _p("san_luong", "DJVN", _named("September 2026"), nm="DJVN"),
    "show the production output at DJVN for this week": _p("san_luong", "DJVN", _cal("this week", "tuan", "nay"), nm="DJVN"),
    "sản lượng DJVN hôm nay": _p("san_luong", "DJVN", _cal("hôm nay", "ngay", "nay"), nm="DJVN"),
    "sản lượng DJVN tháng 9/2026": _p("san_luong", "DJVN", _named("tháng 9/2026"), nm="DJVN"),
    "sản lượng DJVN tuần này": _p("san_luong", "DJVN", _cal("tuần này", "tuan", "nay"), nm="DJVN"),
    "sản lượng DJVN tuần trước": _p("san_luong", "DJVN", _cal("tuần trước", "tuan", "truoc"), nm="DJVN"),
    "sản lượng TMS tuần trước": _p("san_luong", "TMS", _cal("tuần trước", "tuan", "truoc"), nm="TMS"),
    "thời gian dừng máy DJVN hôm qua": _p("dung_may", "DJVN", _cal("hôm qua", "ngay", "truoc"), nm="DJVN"),
    "tỷ lệ lỗi theo line TMS hôm qua": _p("loi", "TMS", _cal("hôm qua", "ngay", "truoc"), "line", nm="TMS",
                                         cs=["defect_percent"]),
}


# the same follow-up text means another tool when the chain before it was about another topic
CHAIN_PLANS = {("vi_ct_homqua", "còn DJVN thì sao?"): _p("dung_may", "DJVN", follow=True, nm="DJVN")}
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

    def _body_ok(url):
        rows = [{"lineCode": "L%d" % i, "planQty": 100, "actualQty": 90 + i, "defectQty": i,
                 "date": "2026-09-0%d" % (i + 1), "workDate": "2026-09-0%d" % (i + 1)} for i in range(3)]
        return json.dumps({"data": {"content": rows, "totalPages": 1, "totalElements": len(rows)}})

    def _resp(code, body, url):
        try:
            return mes_gateway.CachedResponse(code, body, url=url)
        except TypeError:
            return mes_gateway.CachedResponse(code, body)

    async def _req_gia(method, url, *, params=None, json_body=None, headers=None, timeout=60, verify=True,
                       retries=3, cacheable=True):
        u = str(url)
        host = "TMS" if "mes-a" in u else ("DJVN" if "mes-b" in u else "?")
        p = dict(params or {}) if isinstance(params, dict) else {}
        if isinstance(json_body, dict):
            p.update({k: v for k, v in json_body.items() if isinstance(v, (str, int))})
        GOI.append([host, u.split("?", 1)[0].split(".invalid", 1)[-1], str(p.get("from") or p.get("startDate") or ""),
                    str(p.get("to") or p.get("endDate") or "")])
        kieu, gt = MODE[0]
        if kieu == "http":
            return _resp(gt, json.dumps({"statusCode": "loi_gia_%d" % gt}), url)
        if kieu == "loi":
            raise getattr(httpx, gt)("b102 gia lap %s" % gt)
        if kieu == "quyen":
            return _resp(gt[0], json.dumps({"statusCode": gt[1]}), url)
        if kieu == "khai_bao":
            from app.adapters import mes_token as _mt_kb
            if gt == "tran":
                raise _mt_kb.TokenHong()
            try:
                raise _mt_kb.TokenHong()
            except _mt_kb.TokenHong as _e_kb:
                raise RuntimeError("b102b gia lap loi boc token hong") from _e_kb
        if kieu == "ngoai_le":
            if gt == "TimeoutError":
                raise TimeoutError("b102b gia lap timeout asyncio")
            raise RuntimeError("mes_missing_access_token")
        if kieu == "hong":
            return _resp(200, "<<<khong phai json>>>", url)
        if kieu == "rong":
            return _resp(200, json.dumps({"data": {"content": [], "totalPages": 1, "totalElements": 0}}), url)
        return _resp(200, _body_ok(url), url)

    mes_gateway.request = _req_gia

    from app.planner import planner as _pl_mod
    _data_that = _pl_mod.Planner._data_phase

    async def _data_pha(self, execution_plan):
        if MODE[0][0] == "pha":
            raise (RuntimeError if MODE[0][1] == "RuntimeError" else ValueError)("b102b gia lap loi adapter")
        if os.environ.get("B102_TRACE"):
            print("TRACE data_phase plan=%r" % (str(execution_plan)[:600],), file=sys.stderr)
        _r = await _data_that(self, execution_plan)
        if os.environ.get("B102_TRACE"):
            print("TRACE data_phase result=%r" % (str(_r)[:300],), file=sys.stderr)
        return _r

    _pl_mod.Planner._data_phase = _data_pha
    if os.environ.get("B102_TRACE"):
        import traceback
        _ex_that = _pl_mod.Planner.execute

        async def _ex_trace(self, req):
            try:
                return await _ex_that(self, req)
            except BaseException:
                print("TRACE execute raised:\n" + traceback.format_exc(), file=sys.stderr)
                raise

        _pl_mod.Planner.execute = _ex_trace
        from app.planner import turn_record as _trm
        _save_that = _trm.save

        async def _save_trace(payload, **kw):
            h = _trm._holder()
            print("TRACE save payload=%r holder=%r" % (str(payload)[:150], str(h)[:500]), file=sys.stderr)
            return await _save_that(payload, **kw)

        _trm.save = _save_trace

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
            self.luu.append({"role": kw.get("role"), "content": kw.get("content")})
            return None

        async def recent_messages(self, *a, **kw):
            return []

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
    appmod.intent_parser.parse = _intent
    synthesis.generate_analysis = _pt
    ctxm = _CtxBoNho()
    appmod.context_manager = ctxm
    cm_mod.context_manager = ctxm
    history.record_exchange = _rong

    async def _chu_phien(*a, **k):
        return True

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
        for cau, mes in luot:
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
            for _k in [k for k in RG.d if not k.startswith("session:")]:
                RG.d.pop(_k, None)  # cache du lieu MES / LLM: moi luot goi MES gia that
            GOI.clear()
            MODE[0] = mes
            try:
                r = goi_analyze(client, "/analyze", json={"input": cau, "context": {"mesToken": "token-test-b111-gia", "locale": loc, "factoryCode": "TMS",
                                                                     "session_id": sid}},
                                headers={"Authorization": "Bearer " + key})
            finally:
                MODE[0] = OK
            try:
                b = r.json()
            except Exception:
                b = {}
            c = KHO.get(sid) or {}
            kq[ten].append({"cau": cau, "http": r.status_code, "error": b.get("error"),
                            "chat_text": (b.get("chat_text") or "")[:400], "resp": ({k: v for k, v in b.items() if k in ("intent", "decision", "planner_result", "error", "message", "detail")} if os.environ.get("B102_RESP") else None),
                            "goi": [list(x) for x in dict.fromkeys(tuple(g) for g in GOI)],
                            "bang": "session:%s:last_result" % sid in RG.d,
                            "chu": "session:%s:chu" % sid in RG.d,
                            "hop_le": _hop_le(sid),
                            "chua_co_so": json.loads(RG.d.get("session:%s:chua_co_so" % sid) or "null"),
                            "chart": bool((b.get("decision") or {}).get("chart_spec")) if isinstance(b.get("decision"), dict) else False,
                            "ctx": {k: c.get(k) for k in ("factory_code", "last_time_from", "last_time_to",
                                                          "last_entity", "last_group_by")}})
    return kq


if __name__ == "__main__":
    _chon = set(x for x in (sys.argv[2].split(",") if len(sys.argv) > 2 else []) if x)
    _log = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(_log):
        import logging
        logging.basicConfig(stream=_log, level=getattr(logging, os.environ.get("B102_LOG", "WARNING")), force=True)
        out = main(_chon)
    print(json.dumps({"kq": out, "log": _log.getvalue()[-100000:]}, ensure_ascii=False))
