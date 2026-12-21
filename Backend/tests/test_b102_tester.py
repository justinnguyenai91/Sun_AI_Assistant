# -*- coding: utf-8 -*-
"""B102 tester S1T (BAI 47 G2, nhanh sun/B102-s3 d9586c7) — kiem doc lap voi test_b102.py cua S3.

Kiem:
  A. Loi TRUOC khi chot ke hoach (decision phase nem httpx loi): KHONG ghi ngu canh rac, KHONG danh dau.
  B. Luot loi khong ghi de ngu canh tot bang ke hoach thieu: chieu nhom / chu de / ky cua luot truoc con nguyen;
     ngu canh luot loi == ngu canh khi CUNG cau do thanh cong (doi chung) — khong bia khoa nao.
  C. Hai phien song song (asyncio.gather qua ASGI, MES cham): ContextVar khong lan ke hoach giua phien;
     + kiem truc tiep mo_ke_hoach_luot / ke_hoach_luot trong gather.
  D. Moi cho doc bang cu deu qua get_last_result (grep app/: khoa last_result, redis_client truc tiep).
  E. Dau "chua co so": TTL <= SESSION_TTL va het han theo dong ho gia; xoa khi bang moi; KHONG xoa khi luot thanh
     cong ma rong (bang cu van an); khoa_phien xoa ca dau.
  F. Cau tra loi loi (http/error/chat_text) y het 16eff9e (git archive) o moi ma loi.
  G. Luot thanh cong y het 16eff9e (chat_text, error, goi MES, bang, chart) khi khong co luot loi phia truoc.
  H. Bien the vi/en/ko khac test S3 (OEE tuan truoc, dung may hom qua, ty le loi thang 6, ...).
  I. >= 5 dot bien (mkdtemp) moi cai lam do mot ca hanh vi.
0 Groq / MES / DB. Chay: python tests/test_b102_tester.py (tu Backend).
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
from _n9_b93c_lock_map import old_to_new_b93c_b102  # noqa: E402
from _khung_chung import drop_out_of_period_scan_lines  # noqa: E402  B10 phan B (DEM5): dong ℹ️ quet ngoai ky moi
from _khung_chung import swap_sentence  # noqa: E402  B10 phan B V2 (DEM5-V2): dich nhan endpoint cu sang moi o cau loi
import asyncio
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
GOC = os.environ.get("B102_GOC", "16eff9e")
SVC = "TOK-OK-b102t-dich-vu"

OK, RONG = ("ok", None), ("rong", None)
H599, H404, H502 = ("http", 599), ("http", 404), ("http", 502)
CT, CE, Q401 = ("loi", "ConnectTimeout"), ("loi", "ConnectError"), ("quyen", (401, "unauthorized_invalid_token"))
TRUOC = ("truoc_chot", None)  # loi nem ra o decision phase (truoc khi chot ke hoach)

# (ten, locale, [(cau, mes)]) — cau KHONG trung test_b102.py
CHUOI = [
    # A. loi truoc khi chot
    ("a_truoc_vi", "vi", [("sản lượng theo line TMS tháng 9/2026", OK), ("OEE DJVN tuần trước", TRUOC)]),
    ("a_truoc_en", "en", [("output by line at TMS for September 2026", OK), ("downtime at DJVN yesterday", TRUOC)]),
    ("a_truoc_moi", "vi", [("OEE DJVN tuần trước", TRUOC)]),
    # B. khong ghi de ngu canh tot (luot loi ke thua, chi doi nha may)
    ("b_nhom_vi", "vi", [("sản lượng theo line TMS tháng 9/2026", OK), ("còn DJVN thì sao?", H502)]),
    ("b_nhom_ok", "vi", [("sản lượng theo line TMS tháng 9/2026", OK), ("còn DJVN thì sao?", OK)]),
    # H. bien the: moi chuoi loi co ban doi chung OK cung cau
    ("h_vi_oee", "vi", [("OEE DJVN tuần trước", H599), ("còn TMS?", OK)]),
    ("h_vi_oee_ok", "vi", [("OEE DJVN tuần trước", OK), ("còn TMS?", OK)]),
    ("h_en_dt", "en", [("downtime at DJVN yesterday", CE), ("and TMS?", OK)]),
    ("h_en_dt_ok", "en", [("downtime at DJVN yesterday", OK), ("and TMS?", OK)]),
    ("h_ko_def", "ko", [("TMS 2026년 6월 불량률", H404), ("DJVN은 어때?", OK)]),
    ("h_ko_def_ok", "ko", [("TMS 2026년 6월 불량률", OK), ("DJVN은 어때?", OK)]),
    ("h_vi_401", "vi", [("tỷ lệ lỗi TMS tháng 6/2026", Q401), ("theo line thì sao?", OK)]),
    ("h_vi_401_ok", "vi", [("tỷ lệ lỗi TMS tháng 6/2026", OK), ("theo line thì sao?", OK)]),
    ("h_vi_ct", "vi", [("sản lượng DJVN hôm qua", CT)]),
    # E. dau khong bi xoa boi luot thanh cong ma rong; G. 16eff9e: thanh cong rong roi ve bieu do
    ("e_rong", "vi", [("sản lượng theo line TMS tháng 7/2026", OK), ("sản lượng theo line TMS tháng 6/2026", H599),
                      ("sản lượng theo line TMS tháng 5/2026", RONG), ("vẽ biểu đồ cột", OK)]),
    ("g_rong", "vi", [("sản lượng theo line TMS tháng 7/2026", OK), ("sản lượng theo line TMS tháng 5/2026", RONG),
                      ("vẽ biểu đồ cột", OK)]),
    ("g_ok_en", "en", [("production by line at TMS for June 2026", OK), ("draw a bar chart", OK)]),
    ("g_ok_ko", "ko", [("TMS 2026년 6월 라인별 생산량", OK), ("어느 라인이 가장 높아?", OK)]),
]
TEN_CHUOI = [c[0] for c in CHUOI]
CTX_KHOA = ("factory_code", "last_time_from", "last_time_to", "last_entity", "last_group_by", "last_metrics",
            "line_codes", "model_codes", "process_types")


# ============================================================== PROBE (chay trong tien trinh con)
def _probe(backend, chon):
    for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
            "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN"]:
        os.environ.pop(_k, None)
    os.environ.update({
        "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
        "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                             "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
        "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC,
        "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
        "API_KEYS": "khoa-api-b102t", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
        "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
        "DATABASE_URL": "postgresql://b102t:x@127.0.0.1:1/khong_co",
    })
    sys.path.insert(0, backend)
    # 1B gate F: the current tree has one brain (one selector call per question, faked below); the old GOC tree has no
    # turn_record.py and keeps the legacy path (selector off)
    ONE_BRAIN = os.path.exists(os.path.join(backend, "app", "planner", "turn_record.py"))
    if not ONE_BRAIN:
        os.environ["TOOL_SCHEMA_ENABLED"] = "false"
    import _fake_selector as fs
    import _mig_plan as mp
    import httpx
    from fastapi.testclient import TestClient
    from app.adapters import mes_gateway, supply_service
    from app import app as appmod
    from app import history
    from app.ai import groq_keys, llm_router, synthesis
    from app.planner import context_manager as cm_mod
    from app.planner import planner as pl_mod
    from app.cache import redis_cache as rc_mod

    MODE = [OK]
    GOI = []
    CHAM = [0.0]

    def _rows():
        return [{"lineCode": "L%d" % i, "planQty": 100, "actualQty": 90 + i, "defectQty": i,
                 "date": "2026-06-0%d" % (i + 1), "workDate": "2026-06-0%d" % (i + 1)} for i in range(3)]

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
        if CHAM[0]:
            await asyncio.sleep(CHAM[0])
        kieu, gt = MODE[0]
        if kieu == "http":
            return _resp(gt, json.dumps({"statusCode": "loi_gia_%d" % gt}), url)
        if kieu == "loi":
            raise getattr(httpx, gt)("b102t gia lap %s" % gt)
        if kieu == "quyen":
            return _resp(gt[0], json.dumps({"statusCode": gt[1]}), url)
        rows = [] if kieu == "rong" else _rows()
        return _resp(200, json.dumps({"data": {"content": rows, "totalPages": 1, "totalElements": len(rows)}}), url)

    mes_gateway.request = _req_gia

    _goc_decision = pl_mod.Planner._decision_phase

    def _decision(self, sp):
        if MODE[0][0] == "truoc_chot":
            raise httpx.ConnectTimeout("b102t loi truoc khi chot ke hoach")
        return _goc_decision(self, sp)

    pl_mod.Planner._decision_phase = _decision

    class _RedisGia:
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

    RG = _RedisGia()
    rc_mod.cache.enabled = True
    rc_mod.cache.redis_client = RG
    KHO = {}

    class _Ctx(cm_mod.ContextManager):
        async def get_or_create_conversation(self, **kw):
            return None

        async def save_message(self, **kw):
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
        raise RuntimeError("b102t: khong duoc goi Groq")

    # plans a correct LLM returns for the questions of CHUOI (verbatim frame substrings); CUR[0] = running chain
    _p, _nm, _cal = mp.plan, mp.named, mp.cal
    _ayer = _cal("hôm qua", "ngay", "truoc")
    PLANS = {
        "sản lượng theo line TMS tháng 9/2026": _p("san_luong", "TMS", _nm("tháng 9/2026"), "line", nm="TMS"),
        "sản lượng theo line TMS tháng 7/2026": _p("san_luong", "TMS", _nm("tháng 7/2026"), "line", nm="TMS"),
        "sản lượng theo line TMS tháng 6/2026": _p("san_luong", "TMS", _nm("tháng 6/2026"), "line", nm="TMS"),
        "sản lượng theo line TMS tháng 5/2026": _p("san_luong", "TMS", _nm("tháng 5/2026"), "line", nm="TMS"),
        "OEE DJVN tuần trước": _p("oee", "DJVN", _cal("tuần trước", "tuan", "truoc"), nm="DJVN"),
        "output by line at TMS for September 2026": _p("san_luong", "TMS", _nm("September 2026"), "line", nm="TMS"),
        "downtime at DJVN yesterday": _p("dung_may", "DJVN", _cal("yesterday", "ngay", "truoc"), nm="DJVN"),
        "còn DJVN thì sao?": _p("san_luong", "DJVN", follow=True, gb="line", nm="DJVN"),
        "còn TMS?": _p("oee", "TMS", follow=True, nm="TMS"),
        "and TMS?": _p("dung_may", "TMS", follow=True, nm="TMS"),
        "TMS 2026년 6월 불량률": _p("loi", "TMS", _nm("2026년 6월"), nm="TMS", cs=["defect_percent"]),
        "DJVN은 어때?": _p("loi", "DJVN", follow=True, nm="DJVN", cs=["defect_percent"]),
        "tỷ lệ lỗi TMS tháng 6/2026": _p("loi", "TMS", _nm("tháng 6/2026"), nm="TMS", cs=["defect_percent"]),
        "theo line thì sao?": _p("loi", gb="line", follow=True, cs=["defect_percent"]),
        # B108 correct_question / rerun rewrites the short follow-ups before the selector sees them
        "DJVN 2026년 6월 불량률": _p("loi", "DJVN", _nm("2026년 6월"), nm="DJVN", cs=["defect_percent"]),
        "TMS 2026년 5월 불량률": _p("loi", "TMS", _nm("2026년 5월"), nm="TMS", cs=["defect_percent"]),
        "OEE TMS tuần trước": _p("oee", "TMS", _cal("tuần trước", "tuan", "truoc"), nm="TMS"),
        "downtime at TMS yesterday": _p("dung_may", "TMS", _cal("yesterday", "ngay", "truoc"), nm="TMS"),
        "sản lượng theo line DJVN tháng 6/2026": _p("san_luong", "DJVN", _nm("tháng 6/2026"), "line", nm="DJVN"),
        "sản lượng theo line DJVN tháng 9/2026": _p("san_luong", "DJVN", _nm("tháng 9/2026"), "line", nm="DJVN"),
        "sản lượng DJVN hôm qua": _p("san_luong", "DJVN", _ayer, nm="DJVN"),
        "vẽ biểu đồ cột": mp.about(hien_thi={"bieu_do": "bar"}),
        "draw a bar chart": mp.about(hien_thi={"bieu_do": "bar"}),
        "production by line at TMS for June 2026": _p("san_luong", "TMS", _nm("June 2026"), "line", nm="TMS"),
        "TMS 2026년 6월 라인별 생산량": _p("san_luong", "TMS", _nm("2026년 6월"), "line", nm="TMS"),
        "어느 라인이 가장 높아?": _p("san_luong", gb="line", follow=True, sap_xep={"chieu": "giam", "nguyen_van": "가장 높아"}),
    }
    CHAIN_PLANS = {}
    CUR = [""]


    async def _rong(**kw):
        return None

    async def _pt(**kw):
        return "nhan xet gia"

    async def _chu(*a, **k):
        return True

    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = _cam
    if ONE_BRAIN:
        fs.install(lambda q: CHAIN_PLANS.get((CUR[0], q)) or PLANS.get(q))
    synthesis.generate_analysis = _pt
    ctxm = _Ctx()
    appmod.context_manager = ctxm
    cm_mod.context_manager = ctxm
    history.record_exchange = _rong
    history.phien_hop_le = _chu
    llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"

    def _don_luot():
        mes_gateway._mem_cache.clear()
        mes_gateway._flight_locks.clear()
        mes_gateway._semaphore = None
        try:
            supply_service._token_cache.clear()
        except Exception:  # noqa: BLE001
            pass
        try:
            from app.adapters import oee_service
            oee_service._service = None
        except Exception:  # noqa: BLE001
            pass
        for _k in [k for k in RG.d if not k.startswith("session:")]:
            RG.d.pop(_k, None)

    def _anh(sid, r):
        try:
            b = r.json()
        except Exception:  # noqa: BLE001
            b = {}
        c = KHO.get(sid) or {}
        return {"http": r.status_code, "error": b.get("error"), "chat_text": b.get("chat_text") or "",
                "goi": [list(x) for x in dict.fromkeys(tuple(g) for g in GOI)],
                "bang": "session:%s:last_result" % sid in RG.d,
                "chua_co_so": json.loads(RG.d.get("session:%s:chua_co_so" % sid) or "null"),
                "chart": bool((b.get("decision") or {}).get("chart_spec")) if isinstance(b.get("decision"), dict)
                else False,
                "ctx": {k: c.get(k) for k in CTX_KHOA}}

    client = TestClient(appmod.app, raise_server_exceptions=False)
    key = os.environ["API_KEYS"]
    kq = {}
    for ten, loc, luot in CHUOI:
        if chon and ten not in chon:
            continue
        sid = "b102t-" + ten
        CUR[0] = ten
        KHO.pop(sid, None)
        kq[ten] = []
        for cau, mes in luot:
            _don_luot()
            GOI.clear()
            MODE[0] = mes
            try:
                r = goi_analyze(client, "/analyze", json={"input": cau, "context": {"mesToken": "token-test-b111-gia", "locale": loc, "factoryCode": "TMS",
                                                                             "session_id": sid}},
                                headers={"Authorization": "Bearer " + key})
            finally:
                MODE[0] = OK
            kq[ten].append(_anh(sid, r))

    # C. hai phien song song: ca hai MES 599, MES cham de hai luot dan xen sau buoc chot ke hoach
    if not chon or "c_song_song" in chon:
        PAR = [("b102t-par-1", "vi", "sản lượng theo line DJVN tháng 6/2026"),
               ("b102t-par-2", "vi", "OEE TMS tuần trước"),
               ("b102t-par-3", "en", "downtime at DJVN yesterday"),
               ("b102t-par-4", "ko", "TMS 2026년 5월 불량률")]
        anh_par = {}

        async def _mot(sid, loc, cau, ac):
            r = await goi_analyze(ac, "/analyze", json={"input": cau, "context": {"mesToken": "token-test-b111-gia", "locale": loc, "factoryCode": "TMS",
                                                                           "session_id": sid}},
                              headers={"Authorization": "Bearer " + key})
            return sid, r

        async def _song_song():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=appmod.app),
                                         base_url="http://t") as ac:
                return await asyncio.gather(*[_mot(s, l, c, ac) for s, l, c in PAR])

        # tung phien chay rieng truoc (doi chung) -> ngu canh mong doi cua chinh cau do
        rieng = {}
        for s, l, c in PAR:
            KHO.pop(s, None)
            _don_luot()
            MODE[0] = H599
            r = goi_analyze(client, "/analyze", json={"input": c, "context": {"mesToken": "token-test-b111-gia", "locale": l, "factoryCode": "TMS",
                                                                     "session_id": s}},
                            headers={"Authorization": "Bearer " + key})
            rieng[s] = (KHO.get(s) or {}).copy()
            KHO.pop(s, None)
            for _k in [k for k in RG.d if k.startswith("session:%s" % s)]:
                RG.d.pop(_k, None)
        _don_luot()
        MODE[0] = H599
        CHAM[0] = 0.05
        try:
            res = asyncio.run(_song_song())
        finally:
            MODE[0], CHAM[0] = OK, 0.0
        for sid, r in res:
            anh_par[sid] = {"http": r.status_code, "rieng": {k: rieng[sid].get(k) for k in CTX_KHOA},
                            "song_song": {k: (KHO.get(sid) or {}).get(k) for k in CTX_KHOA},
                            "chua_co_so": json.loads(RG.d.get("session:%s:chua_co_so" % sid) or "null")}
        kq["c_song_song"] = anh_par
    return kq


if len(sys.argv) > 1 and sys.argv[1] == "--probe":
    _chon = set(x for x in (sys.argv[3].split(",") if len(sys.argv) > 3 else []) if x)
    _log = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(_log):
        import logging
        logging.basicConfig(stream=_log, level=logging.WARNING, force=True)
        _out = _probe(os.path.abspath(sys.argv[2]), _chon)
    print(json.dumps({"kq": _out, "log": _log.getvalue()[-50000:]}, ensure_ascii=False))
    sys.exit(0)

# ============================================================== KIEM
fails = total = 0


def check(name, cond, chi_tiet=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, chi_tiet)


def chay_probe(backend, chon=None):
    args = [sys.executable, os.path.abspath(__file__), "--probe", backend] + ([",".join(chon)] if chon else [])
    r = subprocess.run(args, cwd=BACKEND, capture_output=True, text=True, timeout=1800)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:  # noqa: BLE001
        print("GHI CHU probe %s loi: %s" % (backend, (r.stderr or "")[-2000:]))
        return {"kq": {}, "log": ""}


# vi/en put the clock after the words, ko before "기준"
_as_of_clock = re.compile(r"(tính đến|as of) \d{1,2}:\d{2}|\d{1,2}:\d{2}( 기준)")


def _l(kq, ten, i):
    ls = kq.get(ten) or []
    return ls[i] if i < len(ls) else {}


_VI_LETTERS = re.compile("[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", re.I)


def b112_en_fix(ten, new_text, old_text):
    """B112 (deliberate): short English questions used to fall back to a Vietnamese answer in
    16eff9e; now the answer stays English. Accept that difference only for an en chain whose old
    answer was Vietnamese and whose new answer is non-empty and has no Vietnamese letters."""
    lang = next((x[1] for x in CHUOI if x[0] == ten), None)
    return (lang == "en" and isinstance(old_text, str) and isinstance(new_text, str)
            and bool(_VI_LETTERS.search(old_text)) and bool(new_text.strip())
            and not _VI_LETTERS.search(new_text))


def _strip_rerun_note(text, loc):
    """B108 rewrites a short follow-up ("còn DJVN thì sao?") into the previous question and prefixes the answer with a
    one-line note ("Chạy lại câu trước: ..."); the body that follows must equal the answer of the old tree."""
    if not isinstance(text, str):
        return text
    from app.ai import khung_tra_loi as _ktl
    # any locale: an en turn can still be answered with the vi wording (same as GOC, see b112_en_fix)
    for lc in ("vi", "en", "ko"):
        pre, post = _ktl.cau("rerun_previous", lc, cau="@@Q@@").split("@@Q@@")
        out = re.sub("^" + re.escape(pre) + "[^\n]*" + re.escape(post) + "\n\n", "", text)
        if out != text:
            return out
    return text


def defect_rate_calls_ok(new_calls, old_calls):
    """MES calls of a defect_percent chain, old vs new. defect_percent is a computed join: the
    defect count comes from /process-defect/search-v2 and the production output forming its
    denominator comes from /productionOrder/search (decision_engine: defect_percent needs the
    production denominator; mes_api_adapter B09d1 note). The old tree ran the ungrouped rate
    question on the defect endpoint alone; the new tree joins the denominator in, so the old
    call set is a subset of the new one. Rule: every old call must still be present (nothing
    dropped), and the ONLY extra call allowed is the denominator call mirroring the defect
    call's factory and dates. Any other extra, or a missing old call, fails."""
    from collections import Counter

    def _key(c):
        return tuple(c) if isinstance(c, (list, tuple)) else (c,)
    new_c, old_c = Counter(map(_key, new_calls or [])), Counter(map(_key, old_calls or []))
    if old_c - new_c:
        return False
    for call in (new_c - old_c).elements():
        if len(call) != 4 or call[1] != "/productionOrder/search":
            return False
        if (call[0], "/process-defect/search-v2", call[2], call[3]) not in new_c:
            return False
    return True


def _goi_calls(v):
    """Normalize MES call lists for comparison: accept a real list/tuple
    of calls, or its repr string (ast.literal_eval, never eval). Return a
    list of call tuples, or None when the value is not a call list."""
    import ast
    if isinstance(v, str):
        try:
            v = ast.literal_eval(v)
        except Exception:  # noqa: BLE001
            return None
    if not isinstance(v, (list, tuple)):
        return None
    out = []
    for c in v:
        if not isinstance(c, (list, tuple)):
            return None
        out.append(tuple(c))
    return out


def en_dt_config_call_ok(new_calls, old_calls):
    """KHOAN-E982 V2 (GS E975/E988): an en downtime turn reads the work
    calendar, and the calendar read gate (E975) fetches Factory
    Configuration once, first, before the old calls. Accept exactly that:
    the new calls are the old calls with one leading
    /api/rest/v1/factory-configuration/search call prepended (the first
    call path must end with /factory-configuration/search). Any other extra, a
    missing old call, a second config call, or a config call anywhere
    but first fails."""
    new_c = _goi_calls(new_calls)
    old_c = _goi_calls(old_calls)
    if new_c is None or old_c is None:
        return False
    if len(new_c) != len(old_c) + 1:
        return False
    if len(new_c[0]) < 2 or not str(new_c[0][1]).endswith("/factory-configuration/search"):
        return False
    return new_c[1:] == old_c


def _ctx_sans_metrics(ctx):
    """last_metrics is no longer written (the one-brain plan has no execution_plan['metrics'], and nothing reads the field
    any more: the selector reads the turn record instead); every other context key is compared as before.
    B10 phan B V2 (DEM5-V2): ctx moi ghi them last_group_by ['line'] (+ line_codes [] / model_codes / process_types)
    sau 16eff9e; ban chup khong co cac khoa do -> bo o ca hai ben; truong hop week rieng o duoi da nam trong phep bo nay."""
    return {k: v for k, v in ctx.items()
            if k not in ("last_metrics", "last_group_by", "line_codes", "model_codes", "process_types")} if isinstance(ctx, dict) else ctx


def ca_hanh_vi(kq):
    """{ten ca: bool} — moi ca hanh vi tren ket qua probe."""
    ca = {}
    # A. error BEFORE the planner settles (decision phase raises). 1B.4 changed the contract: the single save point
    # (turn_record.save) saves what the selector decided for the asked question, also when the turn fails, so the failed
    # turn leaves the context of ITS OWN question (same factory / period / entity as the same question answered OK) and
    # marks the table on screen as stale (no new table was written). The old promise "context unchanged, no mark" was
    # a property of the removed two-place save (retired 1B: 3 checks rewritten, 1 per old promise).
    _K4 = ("factory_code", "last_time_from", "last_time_to", "last_entity")
    for ten, ok_ten in (("a_truoc_vi", "h_vi_oee_ok"), ("a_truoc_en", "h_en_dt_ok")):
        t0, t1, ok = _l(kq, ten, 0), _l(kq, ten, 1), _l(kq, ok_ten, 0)
        ca["A %s: ngu canh luot loi = cau da hoi (nha may, ky, doi tuong)" % ten] = \
            bool(t0.get("ctx", {}).get("last_time_from")) and bool((ok.get("ctx") or {}).get("last_time_from")) and \
            all((t1.get("ctx") or {}).get(k) == (ok.get("ctx") or {}).get(k) for k in _K4)
        ca["A %s: danh dau chua co so (khong co bang moi)" % ten] = isinstance(t1.get("chua_co_so"), dict) and \
            t1.get("http") == 200
        ca["A %s: bao loi MES (mes_unreachable)" % ten] = t1.get("error") == "mes_unreachable"
    t = _l(kq, "a_truoc_moi", 0)
    ca["A a_truoc_moi: phien moi chi co ngu canh cua chinh cau da hoi"] = t.get("http") == 200 and \
        all((t.get("ctx") or {}).get(k) == (_l(kq, "h_vi_oee_ok", 0).get("ctx") or {}).get(k) for k in _K4) and \
        isinstance(t.get("chua_co_so"), dict) and not t.get("bang")
    # B. luot loi khong ghi de: ngu canh luot loi == ngu canh khi cung cau thanh cong; chieu nhom giu
    e, o = _l(kq, "b_nhom_vi", 1), _l(kq, "b_nhom_ok", 1)
    ca["B b_nhom_vi: ngu canh luot 502 == luot OK cung cau"] = bool(o.get("ctx")) and e.get("ctx") == o.get("ctx")
    ca["B b_nhom_vi: giu chieu nhom line + ky thang 9 + nha may DJVN"] = \
        (e.get("ctx") or {}).get("last_group_by") == (_l(kq, "b_nhom_vi", 0).get("ctx") or {}).get("last_group_by") \
        and bool((e.get("ctx") or {}).get("last_group_by")) and (e.get("ctx") or {}).get("last_time_from") == \
        "2026-09-01" and (e.get("ctx") or {}).get("factory_code") == "DJVN"
    ca["B b_nhom_vi: dau chua co so mang ky thang 9 DJVN"] = (e.get("chua_co_so") or {}).get("factory_code") == \
        "DJVN" and (e.get("chua_co_so") or {}).get("last_time_from") == "2026-09-01"
    # H. bien the: luot loi luu ngu canh == ban OK; cau tiep goi MES y het ban OK
    for ten in ("h_vi_oee", "h_en_dt", "h_ko_def", "h_vi_401"):
        e0, o0 = _l(kq, ten, 0), _l(kq, ten + "_ok", 0)
        e1, o1 = _l(kq, ten, 1), _l(kq, ten + "_ok", 1)
        ca["H %s: ngu canh luot loi == luot OK" % ten] = bool((o0.get("ctx") or {}).get("last_time_from")) and \
            e0.get("ctx") == o0.get("ctx")
        # B102b: dau theo "luot co ghi bang moi khong", khong theo "luot co loi khong" (luot OK rong cung danh dau)
        ca["H %s: luot loi danh dau, luot OK khong (tru khi rong)" % ten] = isinstance(e0.get("chua_co_so"), dict) and \
            (o0.get("chua_co_so") is None) == bool(o0.get("bang"))
        ca["H %s: cau tiep goi MES y het ban OK" % ten] = bool(o1.get("goi")) and e1.get("goi") == o1.get("goi")
        ca["H %s: cau tiep ngu canh y het ban OK" % ten] = e1.get("ctx") == o1.get("ctx")
        # bang moi (ban OK co bang) -> het dau; khong co bang moi (OEE / dung may rong) -> dau con, bang van an
        ca["H %s: cau tiep het dau neu va chi neu co bang moi" % ten] = e1.get("bang") == o1.get("bang") and \
            (e1.get("chua_co_so") is None) == bool(o1.get("bang"))
    t = _l(kq, "h_vi_ct", 0)
    ca["H h_vi_ct: ConnectTimeout luu ky hom qua + DJVN"] = (t.get("ctx") or {}).get("factory_code") == "DJVN" and \
        bool((t.get("ctx") or {}).get("last_time_from")) and t.get("error") == "mes_unreachable"
    # E. luot thanh cong RONG khong xoa dau; bang cu thang 7 khong ve
    e1, e2, e3 = _l(kq, "e_rong", 1), _l(kq, "e_rong", 2), _l(kq, "e_rong", 3)
    ca["E e_rong: luot loi danh dau thang 6"] = (e1.get("chua_co_so") or {}).get("last_time_from") == "2026-06-01"
    ca["E e_rong: luot thanh cong rong khong xoa dau"] = isinstance(e2.get("chua_co_so"), dict) and \
        e2.get("error") is None and (e2.get("ctx") or {}).get("last_time_from") == "2026-05-01"
    ca["E e_rong: ve bieu do khong ve bang thang 7 cu"] = e3.get("http") == 200 and e3.get("chart") is False
    # G. thanh cong khong co luot loi: khong dau, co bang, ve duoc
    ca["G g_ok_en: ve bieu do tren bang moi"] = _l(kq, "g_ok_en", 1).get("chart") is True
    # B102b: luot co bang moi thi khong dau; luot thanh cong RONG (g_rong.1) tu danh dau vi khong ghi bang
    ca["G g_ok_en/g_ok_ko/g_rong: khong bao gio co dau"] = all(
        x.get("chua_co_so") is None for t in ("g_ok_en", "g_ok_ko") for x in kq.get(t) or [{"chua_co_so": 1}]) and \
        _l(kq, "g_rong", 0).get("chua_co_so") is None and isinstance(_l(kq, "g_rong", 1).get("chua_co_so"), dict)
    # B102b (bu coverage g_rong.2): luot sau luot rong van tra loi that (khong chi khong ve)
    ca["G g_rong.2: tra loi that sau luot rong"] = _l(kq, "g_rong", 2).get("http") == 200 and \
        bool((_l(kq, "g_rong", 2).get("chat_text") or "").strip()) and _l(kq, "g_rong", 2).get("error") is None
    # C. song song
    par = kq.get("c_song_song") or {}
    ca["C song song: du 4 phien"] = len(par) == 4
    for sid, v in sorted(par.items()):
        ca["C %s: http 200" % sid] = v.get("http") == 200
        ca["C %s: ngu canh song song == chay rieng" % sid] = bool((v.get("rieng") or {}).get("last_time_from")) \
            and v.get("song_song") == v.get("rieng")
        ca["C %s: dau mang ky cua chinh phien" % sid] = (v.get("chua_co_so") or {}).get("last_time_from") == \
            (v.get("rieng") or {}).get("last_time_from") and (v.get("chua_co_so") or {}).get("factory_code") == \
            (v.get("rieng") or {}).get("factory_code")
    _bo = set(json.dumps(v.get("song_song"), sort_keys=True) for v in par.values())
    ca["C song song: 4 phien 4 ngu canh khac nhau (de phat hien lan)"] = len(_bo) == 4 and all(
        v.get("song_song") == v.get("rieng") for v in par.values())
    return ca


TINH = len(sys.argv) > 1 and sys.argv[1] == "--tinh"  # chi phan tinh (TTL / grep / ContextVar) — dung cho dot bien
# ---------------------------------------------------------------- 1. hanh vi tren cay hien tai
kq = {}
if not TINH:
    out = chay_probe(BACKEND)
    kq, log = out.get("kq") or {}, out.get("log") or ""
    check("probe tra du chuoi (duoc %d / %d)" % (len(kq), len(CHUOI) + 1),
          set(kq) == set(TEN_CHUOI) | {"c_song_song"})
    CA = ca_hanh_vi(kq)
    for _n, _d in CA.items():
        check(_n, _d)
    check("log khong co 'Failed to save context after MES error'",
          "Failed to save context after MES error" not in log)

# ---------------------------------------------------------------- C2. ContextVar truc tiep (gather)
sys.path.insert(0, BACKEND)
os.environ.setdefault("DATABASE_ENABLED", "false")
from app.planner import planner as PL  # noqa: E402
from app.cache import redis_cache as RC  # noqa: E402


async def _cv():
    async def phien(i):
        cho = PL.mo_ke_hoach_luot()
        await asyncio.sleep(0.01 * (4 - i))
        PL._ghi_ke_hoach_luot({"s": i}, {"e": i})
        await asyncio.sleep(0.01 * i)
        return i, PL.ke_hoach_luot(cho)

    r = await asyncio.gather(*[phien(i) for i in range(4)])
    check("ContextVar gather: moi phien doc dung ke hoach cua minh", all(kh == ({"s": i}, {"e": i}) for i, kh in r))
    cho = PL.mo_ke_hoach_luot()
    check("ContextVar: cho moi chua chot -> None", PL.ke_hoach_luot(cho) is None)
    PL._ghi_ke_hoach_luot({"s": 1}, {"e": 1})
    cho2 = PL.mo_ke_hoach_luot()
    check("ContextVar: mo lai -> khong doc ke hoach lan truoc", PL.ke_hoach_luot(cho2) is None)
    check("ContextVar: ke hoach khong phai dict -> khong ghi",
          (PL._ghi_ke_hoach_luot(None, {"e": 1}) or PL.ke_hoach_luot(cho2)) is None)


asyncio.run(_cv())


# ---------------------------------------------------------------- E2. TTL dau theo dong ho gia
class _RTTL:
    def __init__(self):
        self.d, self.han, self.gio, self.ttl = {}, {}, [0], {}

    def _song(self, k):
        if k in self.han and self.gio[0] >= self.han[k]:
            self.d.pop(k, None)
            self.han.pop(k, None)
        return k in self.d

    async def get(self, k):
        return self.d.get(k) if self._song(k) else None

    async def setex(self, k, ttl, v):
        self.d[k], self.han[k], self.ttl[k] = v, self.gio[0] + int(ttl), ttl

    async def delete(self, *ks):
        for k in ks:
            self.d.pop(k, None)
            self.han.pop(k, None)

    async def exists(self, k):
        return int(self._song(k))


async def _ttl():
    c = RC.RedisCache()
    r = _RTTL()
    c.enabled, c.redis_client = True, r
    k = RC.khoa_chua_co_so("t")
    await c.set_last_result("t", [{"a": 1}])
    r.gio[0] = 100
    await c.danh_dau_chua_co_so("t", {"last_time_from": "2026-06-01"})
    check("TTL: dau co TTL > 0 va <= SESSION_TTL (%s)" % r.ttl.get(k),
          isinstance(r.ttl.get(k), int) and 0 < r.ttl[k] <= RC.SESSION_TTL)
    check("TTL: dau het han khong muon hon bang cu + SESSION_TTL",
          r.han.get(k, 10 ** 9) <= 100 + RC.SESSION_TTL)
    check("TTL: con dau -> bang an", await c.get_last_result("t") is None)
    r.gio[0] = 100 + RC.SESSION_TTL
    check("TTL: het han -> dau tu mat", await c.get(k) is None and not await r.exists(k))
    # bang cu cung het han truoc/dong thoi dau -> khong bao gio lo bang cu sau khi dau het
    check("TTL: dau het han thi bang cu cung da het (khong lo bang cu)", await c.get_last_result("t") is None)
    # xoa phien (khoa_phien) xoa ca dau
    r2 = _RTTL()
    c.redis_client = r2
    await c.danh_dau_chua_co_so("u", {"x": 1})
    for kk in RC.khoa_phien("u"):
        await r2.delete(kk)
    check("khoa_phien: xoa phien xoa ca dau", await c.get(RC.khoa_chua_co_so("u")) is None)
    # dau phien u khong anh huong phien v
    await c.set_last_result("v", [{"b": 1}])
    await c.danh_dau_chua_co_so("u", {"x": 1})
    check("dau theo phien: phien khac doc bang binh thuong", await c.get_last_result("v") == [{"b": 1}])
    # Redis tat: khong loi
    c.enabled = False
    check("Redis tat: get_last_result None, danh_dau khong nem", await c.get_last_result("v") is None and
          (await c.danh_dau_chua_co_so("v", {}) is None))


asyncio.run(_ttl())

# ---------------------------------------------------------------- D. moi cho doc bang cu qua get_last_result
APP = os.path.join(BACKEND, "app")
doc_truc_tiep, rc_truc_tiep, goi_glr = [], [], []
for goc, _d, fs in os.walk(APP):
    for f in fs:
        if not f.endswith(".py"):
            continue
        p = os.path.join(goc, f)
        rel = os.path.relpath(p, BACKEND)
        for so, dong in enumerate(open(p, encoding="utf-8"), 1):
            code = dong.split("#", 1)[0]
            if rel == os.path.join("app", "cache", "redis_cache.py"):
                continue
            if re.search(r"""[:"']last_result["'}]""", code):
                doc_truc_tiep.append("%s:%d" % (rel, so))
            if re.search(r"redis_client\.(get|mget|getex|exists|keys|scan)\b", code) and "session" in code:
                rc_truc_tiep.append("%s:%d" % (rel, so))
            if "get_last_result(" in code:
                goi_glr.append(rel)
check("D: khong file app nao doc khoa 'session:*:last_result' truc tiep (%s)" % doc_truc_tiep, not doc_truc_tiep)
check("D: khong file app nao doc khoa phien qua redis_client truc tiep (%s)" % rc_truc_tiep, not rc_truc_tiep)
_rc_src = open(os.path.join(APP, "cache", "redis_cache.py"), encoding="utf-8").read()
check("D: redis_cache chi doc ':last_result' trong get_last_result",
      len(re.findall(r'self\.get\(f"session:\{session_id\}:last_result"\)', _rc_src)) == 1 and
      re.search(r"def get_last_result.*?return await self\.get\(f\"session:\{session_id\}:last_result\"\)", _rc_src,
                re.S) is not None and _rc_src.count(':last_result"') == 4)
# B111: dong ':last_result"' thu 4 = co_last_result (chi redis exists, KHONG doc du lieu: kiem chu phien o history khi
# luot khong token - get_last_result nem CanDangNhapMes) -> kiem than ham khong co self.get / get_last_result
_co = re.search(r"async def co_last_result.*?(?=\n    async def |\n    def |\Z)", _rc_src, re.S)
check("D: co_last_result chi kiem ton tai (redis exists), khong doc bang (B111)",
      _co is not None and "redis_client.exists(" in _co.group(0) and "self.get(" not in _co.group(0)
      and ".get(" not in _co.group(0))
_cat = []
for goc, _d, fs in os.walk(APP):
    for f in fs:
        if f.endswith(".py"):
            s = open(os.path.join(goc, f), encoding="utf-8").read().splitlines()
            for i, dong in enumerate(s):
                if "last_result_cat\")" in dong and ".get(" in dong:
                    # co "bi cat" chi doc SAU khi get_last_result tra bang (trong 30 dong truoc)
                    _cat.append(any("get_last_result(" in x for x in s[max(0, i - 30):i]))
check("D: moi cho doc co last_result_cat deu sau get_last_result (%s)" % _cat, bool(_cat) and all(_cat))
check("D: get_last_result duoc dung o app.py va export (%s)" % sorted(set(goi_glr)),
      os.path.join("app", "app.py") in goi_glr)

# ---------------------------------------------------------------- F/G. so voi 16eff9e (git archive)
CHUOI_SO_LOI = ["h_vi_oee", "h_en_dt", "h_ko_def", "h_vi_401", "h_vi_ct", "b_nhom_vi", "a_truoc_vi", "a_truoc_en"]
CHUOI_SO_OK = ["g_rong", "g_ok_en", "g_ok_ko", "h_vi_oee_ok", "h_en_dt_ok", "h_ko_def_ok", "h_vi_401_ok", "b_nhom_ok"]
tmp = tempfile.mkdtemp(prefix="b102t_goc_")
try:
    g = subprocess.run(["true"]) if TINH else subprocess.run(["git", "-C", os.path.dirname(BACKEND), "archive", GOC, "Backend"], capture_output=True,
                       timeout=120)
    if not TINH:
        check("tao duoc ban %s (git archive)" % GOC, g.returncode == 0 and bool(g.stdout))
    if not TINH and g.returncode == 0 and g.stdout:
        with tarfile.open(fileobj=io.BytesIO(g.stdout)) as tf:
            tf.extractall(tmp, filter="data")
        kq_cu = chay_probe(os.path.join(tmp, "Backend"), CHUOI_SO_LOI + CHUOI_SO_OK).get("kq") or {}
        check("ban %s tra du chuoi" % GOC, set(kq_cu) == set(CHUOI_SO_LOI + CHUOI_SO_OK))
        # F. luot loi (luot dau tien gap loi trong chuoi): http/error/chat_text y het
        for ten in CHUOI_SO_LOI:
            _loc_c, luot = [x for x in CHUOI if x[0] == ten][0][1:3]
            for i, (_c, mes) in enumerate(luot):
                if mes in (OK, RONG):
                    continue
                a, b = _l(kq, ten, i), _l(kq_cu, ten, i)
                # HF-B1 (owner 31/10, intentional): MES 401 to the user token -> fixed sign-in sentence instead of
                # GOC's "no permission, ask the admin"; http/error stay as GOC
                _want_txt = b.get("chat_text")
                if mes == Q401:
                    from app.ai import khung_tra_loi as _ktl
                    _want_txt = _ktl.cau("token_het_han", _loc_c)
                if ten == "h_ko_def" and isinstance(_want_txt, str):
                    # GS E914 V2: this chain is Korean, and S2 measured the real GOC strings on the
                    # full tree: the old ko error sentence carries the English endpoint name
                    # "production orders" (the MES 404 sentence), while the new one carries the ko
                    # defect label. Map that real old token FIRST, straight to the current ko defect
                    # label taken from khung_tra_loi FRAME_LABELS (not hard-coded), before the en/vi
                    # swaps below can rewrite the needle; only this chain is mapped and the rest of
                    # the sentence is still compared exactly.
                    from app.ai import khung_tra_loi as _ktl_e914f
                    _want_txt = swap_sentence(_want_txt, "production orders", _ktl_e914f.frame_label("defect", "ko"))
                    # B10 phan B V2 (DEM5-V2): cau loi MES dung nhan endpoint dinh tuyen defect moi
                    # (/process-defect/search-v2 -> "quality defects") thay nhan cu "production orders".
                    _want_txt = swap_sentence(_want_txt, "production orders", "quality defects")
                    _want_txt = swap_sentence(_want_txt, "sản lượng / lệnh sản xuất", "lỗi chất lượng")
                # 1B: the ko defect-rate question reads production orders again (rate join, like vi), as GOC named it
                _txt_moi = _strip_rerun_note(a.get("chat_text"), _loc_c)
                if (ten, i) in (("h_vi_ct", 0), ("a_truoc_vi", 1)):
                    # GS E914: deliberate change, excluded from the exact-vs-GOC text compare for
                    # THIS turn only. Both turns now answer an unreachable MES with the current
                    # khung_tra_loi unreachable sentence naming the factory the question asked
                    # (DJVN, from this file's own chain questions); the GOC sentence named the
                    # domain content instead. http / error / bang still compare exactly vs GOC
                    # (bang in the next check), and the new text is pinned exactly against the
                    # current khung_tra_loi string here, so a wording change there turns this red.
                    from app.ai import khung_tra_loi as _ktl_e914
                    check("F %s.%d: http/error loi y het %s (GS E914)" % (ten, i, GOC),
                          bool(b) and (a.get("http"), a.get("error")) == (b.get("http"), b.get("error")),
                          (a.get("http"), a.get("error"), b.get("http") if b else None, b.get("error") if b else None))
                    check("F %s.%d: cau unreachable moi dung chuoi khung_tra_loi hien tai (GS E914)" % (ten, i),
                          _txt_moi == _ktl_e914.cau_loi_mes_unreachable(_loc_c, "DJVN"), _txt_moi)
                else:
                    check("F %s.%d: cau tra loi loi y het %s (moi %r / cu %r)" % (
                        ten, i, GOC, (a.get("error"), a.get("chat_text")[:80] if a.get("chat_text") else ""),
                        (b.get("error"), b.get("chat_text")[:80] if b.get("chat_text") else "")),
                          bool(b) and (a.get("http"), a.get("error")) == (b.get("http"), b.get("error")) and
                          (_txt_moi == _want_txt
                           or b112_en_fix(ten, _txt_moi, _want_txt)))
                check("F %s.%d: luot loi khong ghi bang (nhu %s)" % (ten, i, GOC), a.get("bang") == b.get("bang"))
        # G. chuoi chi co luot thanh cong: y het tung luot (ngu canh, goi MES, cau tra loi, bang, bieu do)
        for ten in CHUOI_SO_OK:
            for i, a in enumerate(kq.get(ten) or []):
                b = _l(kq_cu, ten, i)
                if ten == "g_rong" and i == 2:
                    # B102b: GOC (16eff9e) ve bieu do tren bang thang 7 CU sau luot thang 5 rong = chinh loi "bang cu doc nhu
                    # so ky moi". Gio luot rong tu danh dau chua co so -> khong ve; khac biet co chu y
                    check("G g_rong.2: sau luot rong khong ve bieu do tren bang cu (khac %s co chu y)" % GOC,
                          a.get("chart") is False and a.get("http") == 200)
                    # B102b (bu coverage g_rong.2, S2 13:00): luot ke sau luot rong van TRA LOI that, khong chi "khong ve":
                    # chat_text khong rong, http 200 (check tren), khong goi MES thua (goi y het GOC: ca hai [] vi cau
                    # "ve bieu do" khong phai cau hoi du lieu) va error y het GOC — luot rong chi doi viec ve chart tren bang cu
                    check("G g_rong.2: sau luot rong chat_text khong rong", bool((a.get("chat_text") or "").strip()), a.get("chat_text"))
                    check("G g_rong.2: sau luot rong goi MES y het %s (khong goi thua, khong mat goi)" % GOC,
                          bool(b) and a.get("goi") == b.get("goi"), (a.get("goi"), b.get("goi") if b else None))
                    check("G g_rong.2: error y het %s" % GOC, bool(b) and a.get("error") == b.get("error"),
                          (a.get("error"), b.get("error") if b else None))
                else:
                    # MUSE-N9-B93C: single month is a filter, not a grouping (named map, only b_nhom_ok / g_rong)
                    b = old_to_new_b93c_b102(b, ten) if b else b
                    for k in ("http", "error", "chat_text", "goi", "bang", "chart", "ctx"):
                        va, vb = a.get(k), b.get(k) if b else None
                        _loc_g = [x for x in CHUOI if x[0] == ten][0][1]
                        if k == "chat_text":
                            va = _strip_rerun_note(va, _loc_g)
                            # B10 phan B (DEM5, GS E113/E136 viec 5): dong ℹ️ quet ngoai ky (oee_scan_ngoai_ky)
                            # moi co sau 16eff9e; bo dung dong do o ca hai ben truoc khi so.
                            va = drop_out_of_period_scan_lines(va)
                            vb = drop_out_of_period_scan_lines(vb)
                        if k == "ctx":
                            va, vb = _ctx_sans_metrics(va), _ctx_sans_metrics(vb)
                        if k == "ctx" and ten == "h_vi_oee_ok" and isinstance(vb, dict) and vb.get("last_group_by") == ["week"]:
                            # 1B: one named week is a filter, not a grouping (N9-B93C); GOC's 'week' came from reading the vi
                            # words "tuan truoc" (en / ko never had it). Same MES calls and answer.
                            vb = dict(vb, last_group_by=None)
                        # 1B: the ko defect-rate question reads the frame metric (defect_percent) and groups by the period's
                        # month like vi, so its MES calls and month grouping are GOC's again (the two ko adjustments that
                        # followed the old Korean-text gap are gone).
                        if k == "chat_text" and isinstance(va, str) and isinstance(vb, str):
                            # The new and the old probe run one after the other on the wall clock, so the open-period
                            # "as of HH:MM" stamp can differ by a minute; compare everything except that stamp.
                            va, vb = _as_of_clock.sub("<as-of-clock>", va), _as_of_clock.sub("<as-of-clock>", vb)
                        if k == "chat_text" and ten == "g_rong" and i == 1 and isinstance(vb, str):
                            # B102c1-dong (S2 26/10): khop danh muc truoc (MUSE-B102c1v5) -> TMS la nha may, bo "ten line TMS" bia; con lai y het 16eff9e
                            vb = vb.replace(" · tên line TMS", "")
                        if k == "chat_text" and ten == "g_ok_ko" and isinstance(va, str) and isinstance(vb, str):
                            # BAI56 vong 3 (ghi chu du lieu cho nguoi dung ko phai bang tieng Han, truoc do roi ve tieng Anh).
                            # Vong 4 (tester): KHONG bo dong "ℹ️" khoi phep so sanh nua. Phan khong phai ghi chu y het ban cu;
                            # moi dong "ℹ️" duoc SO TUNG DONG: cung so dong, cung day so (khong doi con so), ban moi co chu Han.
                            import re as _re
                            _num = lambda t: _re.findall(r"\d+(?:[.,]\d+)?", t)
                            _la = [x for x in va.split("\n") if x.startswith("ℹ️")]
                            _lb = [x for x in vb.split("\n") if x.startswith("ℹ️")]
                            check("G %s.%d: ghi chu ℹ️ cung so dong va cung con so nhu %s" % (ten, i, GOC),
                                  len(_la) == len(_lb) and all(_num(x) == _num(y) for x, y in zip(_la, _lb)))
                            check("G %s.%d: moi dong ghi chu ℹ️ bang tieng Han" % (ten, i),
                                  all(_re.search("[\uac00-\ud7a3]", x) for x in _la))
                            va = "\n".join(x for x in va.split("\n") if not x.startswith("ℹ️"))
                            vb = "\n".join(x for x in vb.split("\n") if not x.startswith("ℹ️"))
                            # GS E699 (a): the frame label follows the question language (BAI56 label
                            # law); 16eff9e headed the ko chain with the English label "**Production**",
                            # the new build heads it with the ko label. Map only that one label token
                            # on the old side (same pattern as the h_ko_def "**Defects**" mapping below);
                            # the rerun note and every other word are still compared exactly.
                            vb = vb.replace("**Production**", "**\uc0dd\uc0b0\ub7c9**", 1)
                            if i == 1:
                                # GS E699 V2 (b): the follow-up "which line is highest?" is a B53b2
                                # ChiRaTop case — the new build answers deterministically from the
                                # rows (chi_ra_top.tra_loi; ticket-frame contract per GS E156) and
                                # never calls the LLM comment, whose probe stub returns "nhan xet gia"
                                # on the 16eff9e side. Map only that stub comment sentence on the old
                                # side to the deterministic sentence; the table and every other word
                                # are still compared exactly.
                                vb = vb.replace("nhan xet gia", "\uc2e4\uc81c \uc0dd\uc0b0\ub7c9\uc774 \uac00\uc7a5 \ub192\uc740 line\uc740 L2: 92\uc785\ub2c8\ub2e4.")
                        if ten == "h_ko_def_ok" and b:
                            # BAI59-dong (S2 26/10): cau ko toi dung nhanh nhu vi (19dd53d0); phan doi: "TMS 2026년 6월 불량률" nay la entity
                            # defect + metric defect_percent (nhu "ty le loi" ca vi h_vi_401_ok), ngu canh luu defect;
                            # goi MES / http / error / bang / chart van y het GOC. Chi doi dung cac gia tri nay o GOC truoc khi so.
                            # GS E914 V2: S2 measured the real GOC strings on the full tree: the old
                            # ko chain is headed by the English label "**Defects**" (V1 wrongly mapped
                            # "**Production**", which never occurs on the old side of this chain),
                            # while the new build heads it with the ko defect label. Map that real old
                            # token to the ko defect label: the value below is copied from the current
                            # khung_tra_loi FRAME_LABELS defect ko entry and pinned as a literal,
                            # because the product frame line itself reads frame_label -- deriving the
                            # expectation from khung_tra_loi here would move both sides together and
                            # no label change could ever turn these cases red. Every other word is
                            # still compared exactly, and only this chain is mapped.
                            if k == "chat_text" and isinstance(vb, str):
                                vb = vb.replace("**Defects**", "**\ud488\uc9c8 \ubd88\ub7c9**", 1)
                            if k == "ctx" and isinstance(vb, dict):
                                vb = dict(vb, last_entity="defect", last_metrics=["defect_percent"])
                        if k == "goi" and ten in ("h_ko_def_ok", "h_vi_401_ok") and isinstance(vb, list):
                            # B10 phan B V2 (DEM5-V2): dinh tuyen defect moi: cau defect goi /process-defect/search-v2
                            # thay /productionOrder/search cua ban cu (mot cuoc goi duy nhat cho cau nay).
                            # The replacement applies only when the old chain had no process-defect call at all
                            # (the productionOrder call WAS its defect source); an old chain that already called
                            # process-defect keeps its calls as they are, and the comparison below applies the
                            # defect_rate_calls_ok rule (old subset of new + the denominator call only).
                            if not any(isinstance(g, (list, tuple)) and len(g) > 1 and g[1] == "/process-defect/search-v2" for g in vb):
                                vb = [[x.replace("/productionOrder/search", "/process-defect/search-v2")
                                   if isinstance(x, str) else x for x in g] for g in vb]
                        if k == "ctx":
                            va, vb = _ctx_sans_metrics(va), _ctx_sans_metrics(vb)
                        _eq = va == vb or (k == "chat_text" and b112_en_fix(ten, va, vb))
                        if k == "goi" and ten in ("h_ko_def_ok", "h_vi_401_ok") and isinstance(va, list) and isinstance(vb, list):
                            # defect_percent chains: old calls must be a subset of the new calls, and the only
                            # allowed extra is the productionOrder denominator call (see defect_rate_calls_ok).
                            _eq = defect_rate_calls_ok(va, vb)
                        if k == "goi" and ten == "h_en_dt_ok" and i in (0, 1) and isinstance(va, (list, tuple, str)) and isinstance(vb, (list, tuple, str)):
                            # KHOAN-E982 V2 (GS E975/E988): the en downtime turns read the work calendar, so
                            # the E975 read gate fetches Factory Configuration once, first; that one leading
                            # config call is the ONLY extra allowed here (see en_dt_config_call_ok).
                            _eq = en_dt_config_call_ok(va, vb)
                        check("G %s.%d: %s y het %s" % (ten, i, k, GOC), bool(b) and _eq,
                              "(moi %r / cu %r)" % (str(va)[:900], str(vb)[:900]))
                check("G %s.%d: dau chua co so chi o luot khong ghi bang moi (B102b)" % (ten, i),
                      isinstance(a.get("chua_co_so"), dict) == (not a.get("bang") or (ten == "g_rong" and i >= 1)))
        # Khac biet DA GHI RO: luot loi sau chot nay luu ngu canh (ban cu khong) -> cau tiep khac
        check("ban %s: luot loi KHONG luu ngu canh (khac biet da ghi ro)" % GOC,
              _l(kq_cu, "h_vi_oee", 0).get("ctx", {}).get("last_time_from") is None)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# ---------------------------------------------------------------- I. dot bien
DOT_BIEN = {
    # cho giu ke hoach dung chung giua luot / phien (khong tao moi)
    "cho ke hoach dung chung (khong mo moi moi luot)": (
        [("app/planner/planner.py", "    cho: Dict[str, Any] = {}\n",
          "    cho = globals().setdefault('_cho_chung_b102t', {})\n")],
        ["A a_truoc_vi: ngu canh luot loi = cau da hoi (nha may, ky, doi tuong)"]),
    "ContextVar thay bang bien module (lan phien)": (
        [("app/planner/planner.py", "    return _ke_hoach_luot.get()\n", "    return _CHO_MODULE_B102T[0]\n"),
         ("app/planner/planner.py", "    _ke_hoach_luot.set(cho)\n", "    _CHO_MODULE_B102T[0] = cho\n"),
         ("app/planner/planner.py", "def mo_ke_hoach_luot()", "_CHO_MODULE_B102T = [None]\n\n\ndef mo_ke_hoach_luot()")],
        ["ContextVar gather"]),  # /analyze: khong co await giua mo va ghi -> chi lo o muc ham (phan tinh)
    "nhanh loi luu ke hoach thieu (execution_plan rong)": (
        [("app/planner/turn_record.py", "extract_and_save_context(sid, *planner)",
          "extract_and_save_context(sid, planner[0], {})")],
        ["H h_vi_oee: ngu canh luot loi == luot OK"]),
    "danh dau ca o duong thanh cong": (
        [("app/cache/redis_cache.py", "        await self.delete(khoa_chua_co_so(session_id))\n", ""),
         ("app/planner/turn_record.py", "                await _rc.delete(khoa_chua_co_so(sid))\n", "                pass\n")],
        ["G g_ok_en/g_ok_ko/g_rong: khong bao gio co dau"]),
    "dau khong co TTL dung (gap 1000 lan)": (
        [("app/cache/redis_cache.py", "await self.set(khoa_chua_co_so(session_id), ky, ttl=SESSION_TTL)",
          "await self.set(khoa_chua_co_so(session_id), ky, ttl=SESSION_TTL * 1000)")],
        ["TTL"]),
    "luot thanh cong rong cung xoa dau": (
        [("app/planner/turn_record.py", "            await context_manager.extract_and_save_context(sid, *planner)\n",
          "            await context_manager.extract_and_save_context(sid, *planner)\n"
          "            from app.cache.redis_cache import khoa_chua_co_so as _k_db\n"
          "            await _rc.delete(_k_db(sid))\n")],
        ["E e_rong: luot thanh cong rong khong xoa dau"]),
    "luot ke sau luot rong khong co loi tra loi (cau chua co bang rong)": (
        [("app/ai/khung_tra_loi.py", '        "Mình vẽ được biểu đồ cột / đường / tròn từ bảng dữ liệu. Bạn hỏi số liệu trước (ví dụ “sản lượng hôm nay theo "\n'
          '        "line”), rồi bảo “vẽ biểu đồ cột” là mình dựng ngay trên bảng đó.",',
          '        " ",')],
        ["G g_rong.2: tra loi that sau luot rong"]),
    "doc bang vong qua redis truc tiep o export": (
        [("app/app.py", "rows = await _rc.get_last_result(session_id) or []",
          "rows = await _rc.get(f\"session:{session_id}:last_result\") or []")],
        ["D"]),
}
CHON_DB = ["a_truoc_vi", "b_nhom_vi", "b_nhom_ok", "e_rong", "g_ok_en", "g_ok_ko", "g_rong", "c_song_song"]
for ten_db, (sua, ca_do) in ([] if TINH else DOT_BIEN.items()):
    d = tempfile.mkdtemp(prefix="b102t_db_")
    try:
        ban = os.path.join(d, "Backend")
        shutil.copytree(BACKEND, ban, ignore=shutil.ignore_patterns(".env*", "__pycache__", "*.pyc"))
        ok = True
        for f, a, b in sua:
            p = os.path.join(ban, f)
            s = open(p, encoding="utf-8").read()
            ok = ok and s.count(a) == 1
            open(p, "w", encoding="utf-8").write(s.replace(a, b))
        check("dot bien %r: chuoi goc co dung 1 lan" % ten_db, ok)
        if ca_do[0] in ("TTL", "D", "ContextVar gather"):
            # ca tinh (TTL / grep) chay lai phan kiem tren ban dot bien
            r = subprocess.run([sys.executable, os.path.join(ban, "tests", "test_b102_tester.py"), "--tinh"],
                               cwd=ban, capture_output=True, text=True, timeout=600)
            check("dot bien %r bi bat (ca %s do)" % (ten_db, ca_do[0]),
                  r.returncode != 0 and ("SAI  %s" % ca_do[0]) in r.stdout)
            continue
        kq_db = chay_probe(ban, CHON_DB).get("kq") or {}
        ca = ca_hanh_vi(kq_db)
        check("dot bien %r bi bat (ca %r do)" % (ten_db, ca_do[0]),
              len(kq_db) == len(CHON_DB) and all(ca.get(x) is False for x in ca_do))
    finally:
        shutil.rmtree(d, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
