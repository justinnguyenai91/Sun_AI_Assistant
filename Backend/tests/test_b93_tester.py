# -*- coding: utf-8 -*-
"""B93 tester (S1T, doc lap voi test_b93_mes_loi_http.py) — MES tra loi HTTP khong phai quyen -> /analyze 200 + cau
than thien, khong 500 + traceback.

Phan A (trong tien trinh, cay hien tai): CachedResponse.raise_for_status (ma, request/response, str(e), URL khong
query), mes_gateway.request that qua httpx.MockTransport, supply._token_ok (truy_vet), dem_serial.chay voi MES
404/503/KeyError.
Phan B (subprocess, cay hien tai + 02cfdfa giai nen vao mkdtemp): /analyze that qua TestClient, MES gia
(monkeypatch mes_gateway.request) tren 7 duong planner (nhap kho, IQC, bao tri, hang ve, ton, OEE, san luong) x ma
HTTP / quyen / 200 / loi khong phai httpx x vi/en/ko x token nguoi dung/dich vu. So voi 02cfdfa: nhanh quyen, 200,
KeyError/ValueError phai Y HET; nhanh ma HTTP: hoac 200 + cau than thien, hoac y het 02cfdfa (khong lam xau di).
MES 200 + than HTML (jsonhong, tu BAI 46 / B93c): 200 + mes_du_lieu_hong + cau "khong doc duoc"; 02cfdfa chi tai hien.
Phan C: dot bien trong mkdtemp (ban sao Backend) -> bo kiem phai bat.

0 Groq, 0 MES, 0 DB. Chay tu Backend: ../.venv/bin/python tests/test_b93_tester.py
Che do noi bo: test_b93_tester.py --probe <thu_muc_Backend> [ten_ca,...]  (in 1 dong JSON).
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

def _dv_run(coro):
    """BAI 54 v5+: goi THANG mes_gateway (khong qua cua vao) phai khai quyen dich vu nhu cac bo khac."""
    from app.adapters import auth_plan as _ap
    with _ap.dich_vu("kiem_thu: test_b93: goi thang mes_gateway"):
        return asyncio.run(coro)


HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
REPO = os.path.abspath(os.path.join(BACKEND, ".."))
GOC = os.environ.get("B93T_GOC", "02cfdfa")

SVC = "SVC-b93t-token-dich-vu-bi-mat"
TOK = "USR-b93t-token-nguoi-hoi-bi-mat"
API_KEY = "khoa-api-b93t-khong-phai-mes"
HOST = "mes-b93t.invalid"

Q = {
    "nhap": {"vi": "nhập kho mua hàng TMS tháng 9/2026", "en": "show the purchase goods receipt at TMS in September 2026",
             "ko": "TMS 2026년 9월 goods receipt 보여줘"},
    "iqc": {"vi": "kiểm tra chất lượng đầu vào TMS tháng 9/2026"},
    "baotri": {"vi": "bảo trì TMS tháng 9/2026"},
    "hangve": {"vi": "hàng đang về TMS tháng 9/2026"},
    "ton": {"vi": "tồn kho TMS tháng 9/2026"},
    "oee": {"vi": "OEE TMS tháng 9/2026"},
    "sl": {"vi": "sản lượng TMS tháng 9/2026"},
}
MA_HTTP = [302, 400, 404, 429, 500, 503, 599]
MODES = [("h%d" % m, "http", m) for m in MA_HTTP] + [
    ("q401", "quyen", (401, "unauthorized_invalid_token")), ("q403", "quyen", (403, "forbidden")),
    ("q601", "quyen", (601, "unauthorized_missing_feature_code")),
    ("ok", "ok", None), ("keyerr", "exc", "KeyError"), ("valerr", "exc", "ValueError"),
    ("jsonhong", "rac", None),
    # S1T 22/10 (BAI 47 G2 / B102): loi MES nem ra TRUOC khi planner chot ke hoach (decision phase) -> khong luu gi
    ("truocchot", "truoc", 599)]


from _khai_auth import chay_khai, hai_ca_v5  # noqa: E402 — BAI 54 v5: khai nguoi hoi TUONG MINH, khong doc frame


def tat_ca_ca():
    out = []
    for dg, qs in Q.items():
        for loc in qs:
            for mten, kieu, gt in MODES:
                if loc != "vi" and kieu not in ("http", "quyen", "truoc"):
                    continue
                for tok in (True, False):
                    out.append(("%s_%s_%s_%s" % (dg, loc, mten, "u" if tok else "s"), dg, loc, kieu, gt, tok))
    return out


# =============================================================== probe (subprocess, khong import o phan test)
def _env_probe():
    for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
            "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN"]:
        os.environ.pop(_k, None)
    os.environ.update({
        "EXTERNAL_API_BASE_URL": "http://%s" % HOST,
        "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://%s" % HOST, "FAC01": "http://%s" % HOST,
                                             "DJVN": "http://b-%s" % HOST, "DJVN1": "http://b-%s" % HOST}),
        "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC,
        "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
        "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
        "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
        "DATABASE_URL": "postgresql://b93t:x@127.0.0.1:1/khong_co",
    })


# Fixture quantities of the MES 200 body (_body_ok); G3-FIX N2 total = their sum, computed here from the fixture.
FIXTURE_QTY = [7 * (i + 1) for i in range(3)]
FIXTURE_TOTAL = float(sum(FIXTURE_QTY))


def probe(backend, chon):
    _env_probe()
    sys.path.insert(0, backend)
    # 1B gate F: the current tree has one brain (every question is understood by one selector call, faked below); the old
    # GOC tree has no turn_record.py and keeps the legacy path (selector off)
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
    from app.cache import redis_cache

    MODE = [("ok", None)]
    GOI, SETLR = [], []

    def _body_ok():
        rows = [{"grDate": "2026-09-0%d" % (i + 1), "giDate": "2026-09-0%d" % (i + 1),
                 "material": {"code": "MAT-%d" % i, "name": "VT %d" % i},
                 "supplier": {"code": "SUP-%d" % i, "name": "NCC %d" % i},
                 "qty": FIXTURE_QTY[i], "quantity": FIXTURE_QTY[i], "grQty": FIXTURE_QTY[i]} for i in range(3)]
        return json.dumps({"data": {"content": rows, "totalPages": 1, "totalElements": 3}})

    def _resp(code, body, url):
        try:
            return mes_gateway.CachedResponse(code, body, url=url)
        except TypeError:  # 02cfdfa
            return mes_gateway.CachedResponse(code, body)

    async def _req(method, url, *, params=None, json_body=None, headers=None, timeout=60, verify=True,
                   retries=3, cacheable=True):
        GOI.append(str(url))
        kieu, gt = MODE[0]
        if kieu == "http":
            return _resp(gt, json.dumps({"statusCode": "loi_%d" % gt, "message": "x"}), url)
        if kieu == "quyen":
            return _resp(gt[0], json.dumps({"statusCode": gt[1]}), url)
        if kieu == "exc":
            raise {"KeyError": KeyError, "ValueError": ValueError}[gt]("b93t_khong_phai_httpx")
        if kieu == "rac":
            return _resp(200, "<html>khong phai json</html>", url)
        return _resp(200, _body_ok(), url)

    mes_gateway.request = _req

    # S1T 22/10 (B102): kieu "truoc" = MES loi ngay o decision phase (truoc khi chot ke hoach)
    from app.planner import planner as _pl
    _goc_dec = _pl.Planner._decision_phase

    def _dec(self, sp):
        if MODE[0][0] == "truoc":
            _rq = httpx.Request("GET", "http://%s/truoc-chot" % HOST)
            raise httpx.HTTPStatusError("b93t truoc chot", request=_rq,
                                        response=httpx.Response(MODE[0][1], request=_rq))
        return _goc_dec(self, sp)

    _pl.Planner._decision_phase = _dec

    class _Ctx:
        def __init__(self):
            self.luu, self.ctx_upd, self.ctx_luu, self.upd_dicts = [], [], None, []

        async def get_or_create_conversation(self, **kw):
            return None

        async def save_message(self, **kw):
            self.luu.append({"role": kw.get("role"), "content": kw.get("content")})

        async def get_context(self, s):
            return {}

        async def update_context(self, *a, **kw):
            self.ctx_upd.append("update")
            self.upd_dicts.append(dict(a[1]) if len(a) > 1 and isinstance(a[1], dict) else None)

        async def merge_context_with_request(self, s, r):
            return r

        async def extract_and_save_context(self, sid, sp, ep, *a, **kw):
            # S1T 22/10 (B102): ghi them co chua_co_so + ngu canh THAT ma ContextManager rut tu ke hoach (ky, nha may,
            # chu de) de kiem luot loi sau khi chot luu dung ngu canh; duong thanh cong van la "extract" nhu cu.
            self.ctx_upd.append("extract")  # B102b: dau chua co so la mac dinh cua extract_and_save_context
            cap = {}
            try:
                from app.planner import context_manager as _cm

                class _Cap(_cm.ContextManager):
                    async def update_context(self2, s2, u):
                        cap.update(dict(u or {}))
                        return True
                await _cm.ContextManager.extract_and_save_context(_Cap(), sid, sp, ep)
            except Exception as _e:  # noqa: BLE001
                cap = {"_loi": type(_e).__name__}
            self.ctx_luu = {k: cap.get(k) for k in ("factory_code", "last_time_from", "last_time_to", "last_entity",
                                                    "_loi")}

        async def recent_messages(self, *a, **kw):
            return []

    async def _cam(*a, **k):
        if a and fs.is_selector_call(a[0]):
            print("UNPLANNED selector question: %r" % fs.question_of(a[0]), file=sys.stderr)
        raise RuntimeError("b93t: khong goi Groq")

    # the plan a correct LLM returns per question of Q (verbatim frame substrings)
    _p, _nm = mp.plan, mp.named
    PLANS = {
        Q["nhap"]["vi"]: _p("nhap_kho", "TMS", _nm("tháng 9/2026"), nm="TMS",
                            pham_vi={"loai_nhap": {"gia_tri": "mua", "nguyen_van": "mua hàng"}}),
        Q["nhap"]["en"]: _p("nhap_kho", "TMS", _nm("September 2026"), nm="TMS",
                            pham_vi={"loai_nhap": {"gia_tri": "mua", "nguyen_van": "purchase"}}),
        Q["nhap"]["ko"]: _p("nhap_kho", "TMS", _nm("2026년 9월"), nm="TMS"),
        Q["iqc"]["vi"]: _p("kiem_tra", "TMS", _nm("tháng 9/2026"), nm="TMS",
                           pham_vi={"loai_kiem_tra": {"gia_tri": "iqc", "nguyen_van": "đầu vào"}}),
        Q["baotri"]["vi"]: _p("bao_tri", "TMS", _nm("tháng 9/2026"), nm="TMS"),
        Q["hangve"]["vi"]: _p("hang_dang_ve", "TMS", _nm("tháng 9/2026"), nm="TMS"),
        Q["ton"]["vi"]: _p("ton_kho", "TMS", _nm("tháng 9/2026"), nm="TMS"),
        Q["oee"]["vi"]: _p("oee", "TMS", _nm("tháng 9/2026"), nm="TMS"),
        Q["sl"]["vi"]: _p("san_luong", "TMS", _nm("tháng 9/2026"), nm="TMS"),
    }

    async def _intent(q):
        return {"intent": "statistic", "source": "b93t"}

    async def _rong(**kw):
        return None

    async def _pt(**kw):
        return "nhan xet gia"

    async def _setlr(sid, rows):
        SETLR.append(len(rows or []))

    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = _cam
    if ONE_BRAIN:
        fs.install(lambda q: PLANS.get(q))
    appmod.intent_parser.parse = _intent
    synthesis.generate_analysis = _pt
    ctxm = _Ctx()
    appmod.context_manager = ctxm
    # 1B.4: the single save point (turn_record) reads the module-level singleton, not app.context_manager
    import app.planner.context_manager as _cm_mod
    _cm_mod.context_manager = ctxm
    history.record_exchange = _rong
    llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
    try:
        redis_cache.cache.set_last_result = _setlr
    except Exception:  # noqa: BLE001
        pass

    client = TestClient(appmod.app, raise_server_exceptions=False)
    kq = {}
    for ten, dg, loc, kieu, gt, tok in tat_ca_ca():
        if chon and ten not in chon:
            continue
        mes_gateway._mem_cache.clear()
        mes_gateway._flight_locks.clear()
        mes_gateway._semaphore = None
        try:
            supply_service._token_cache.clear()
        except Exception:  # noqa: BLE001
            pass
        if kieu == "rac":
            # S1T 22/10 (BAI 46): OeeService giu cache rieng (dong da doc o ca "ok" truoc) -> ca than hong cua OEE
            # khong goi MES ma tra lai ket qua cu (hanh vi cache dung, nhung khong do duoc than hong). Chi ca "rac"
            # xoa cache OEE de MES that su tra than hong; cac ca khac giu nguyen nhu truoc (so voi 02cfdfa).
            try:
                from app.adapters import oee_service as _oee
                _oee._service = None
            except Exception:  # noqa: BLE001
                pass
        GOI.clear()
        SETLR.clear()
        ctxm.luu.clear()
        ctxm.ctx_upd.clear()
        ctxm.ctx_luu = None
        ctxm.upd_dicts.clear()
        MODE[0] = (kieu, gt)
        ctx = {"locale": loc, "factoryCode": "TMS"}
        if tok:
            ctx["mesToken"] = TOK
        try:
            # B111-t1: ca "_s" (truoc: che do dich vu) -> helper gop token test; 02cfdfa cung chay qua helper
            r = goi_analyze(client, "/analyze", json={"input": Q[dg][loc], "context": ctx, "session_id": "b93t-" + ten},
                            headers={"Authorization": "Bearer " + API_KEY})
        finally:
            MODE[0] = ("ok", None)
        try:
            b = r.json()
        except Exception:  # noqa: BLE001
            b = {}
        kq[ten] = {"http": r.status_code, "raw": r.text, "error": b.get("error") if isinstance(b, dict) else None,
                   "chat_text": (b.get("chat_text") if isinstance(b, dict) else "") or "",
                   "goi": sorted(set(GOI)), "luu": [x["content"] for x in ctxm.luu if x["role"] == "assistant"],
                   "ctx_upd": [x for x in ctxm.ctx_upd if x == "extract"],  # 1B.4: "update" = previous_question note, not the guarded context save
                   "ctx_upd_all": list(ctxm.ctx_upd), "setlr": list(SETLR), "ctx_luu": ctxm.ctx_luu,
                   "upd_dicts": list(ctxm.upd_dicts)}
    return kq


def _probe_main():
    backend = os.path.abspath(sys.argv[2])
    chon = set(x for x in (sys.argv[3].split(",") if len(sys.argv) > 3 else []) if x)
    _log = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(_log):
        import logging
        logging.basicConfig(stream=_log, level=logging.INFO, force=True)
        out = probe(backend, chon)
    print(json.dumps({"kq": out, "log": _log.getvalue()[-400000:]}, ensure_ascii=False))


if __name__ == "__main__" and len(sys.argv) > 2 and sys.argv[1] == "--probe":
    _probe_main()
    sys.exit(0)

# =============================================================== kiem
fails = total = 0


def check(name, cond, extra=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, ("| " + str(extra)[:600]) if extra else "")


def chay_probe(backend, chon=None):
    args = [sys.executable, os.path.abspath(__file__), "--probe", backend] + ([",".join(sorted(chon))] if chon else [])
    r = subprocess.run(args, cwd=backend, capture_output=True, text=True, timeout=1500)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:  # noqa: BLE001
        print("GHI CHU probe %s loi: %s" % (backend, (r.stderr or "")[-3000:]))
        return {"kq": {}, "log": ""}


# B98+B101 (sau 02cfdfa, co chu y): moi cau co du lieu mo dau bang dong KHUNG -> so voi 02cfdfa thi bo doan khung
# dau; phan con lai phai y het. Dung chung voi test_b93_mes_loi_http (tests/_khung_chung.py).
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _khung_chung import bo_khoi_text_b106, loi_khoi_text_b106, bo_khung, bo_nhan_v5, loi_nhan_v5  # noqa: E402
from _khung_chung import cu_sang_moi_c34  # noqa: E402  gop-2610-fix: MUSE-C34 tong thieu -> None
from _khung_chung import old_to_new_g3_total  # noqa: E402  G3-FIX N2: planner total sums source fields
from _khung_chung import old_to_new_unreceived_docs  # noqa: E402  GS E264: warehouse table gained the docs_not_received column
from _khung_chung import old_to_new_h64_line  # noqa: E402  H64: aggregate questions are split by line (oee / production templates)
from _khung_chung import strip_answer_locale  # noqa: E402  B112: top-level locale, checked per case
from _khung_chung import sign_in_sentence, swap_sentence  # noqa: E402  HF-B1: intentional sign-in sentence
from _khung_chung import drop_new_info_lines  # noqa: E402  B10 phan B V2 (DEM5-V2): dong ℹ️ moi (quet ngoai ky, lenh thieu KH, dung khong HL)


def chuan(raw):
    try:
        d = json.loads(raw)
    except Exception:  # noqa: BLE001
        return raw
    # HOA-e470fff: bo DUNG khoi text + text_ref do B106 them (xem _khung_chung.bo_khoi_text_b106); co kiem rieng ben duoi
    d, _ = bo_khoi_text_b106(d)
    d, _ = strip_answer_locale(d)
    # 1B: the one understanding call adds intent.entity and decision.metrics (additive labels the old build never sent);
    # dropped on both sides, every number / block / error code / sentence is still compared
    if isinstance(d, dict):
        for _blk, _key in (("intent", "entity"), ("decision", "metrics")):
            if isinstance(d.get(_blk), dict):
                d[_blk] = {k: v for k, v in d[_blk].items() if k != _key}
        # 1B (intended): one named month is a filter, not a grouping (N9-B93C) - 02cfdfa's decision.group_by ['month']
        # came from reading the vi words; without it the warehouse receipt / inspection tables lead with their type
        # column (same rows, same numbers). Label and that column are dropped on both sides; every number is compared.
        # B10 phan B V2 (DEM5-V2): decision.group_by duoc ghi sau 02cfdfa cho moi cua (line cho sl/oee, month cho
        # nhap/ton...); ban chup khong co group_by -> bo o ca hai ben; so luong / block / ma loi van so y het.
        if isinstance(d.get("decision"), dict) and "group_by" in d["decision"]:
            d["decision"] = {k: v for k, v in d["decision"].items() if k != "group_by"}
        # B10 phan B (DEM5, GS E113/E136 viec 5): scope frame + group_by duoc ghi vao decision sau 02cfdfa
        # (1B-G6b / B102): decision.filters._scope chi co o ban moi; bo o ca hai ben, phan con lai van so y het.
        _flt = (d.get("decision") or {}).get("filters") if isinstance(d.get("decision"), dict) else None
        if isinstance(_flt, dict) and "_scope" in _flt:
            d["decision"]["filters"] = {k: v for k, v in _flt.items() if k != "_scope"}
        for _b in d.get("blocks") or []:
            if isinstance(_b, dict) and _b.get("type") == "table" and (_b.get("columns") or [{}])[0].get("key") in ("type", "qc_type"):
                _tk = _b["columns"][0]["key"]
                _b["columns"] = _b["columns"][1:]
                _b["rows"] = [{k: v for k, v in r.items() if k != _tk} if isinstance(r, dict) else r for r in _b.get("rows") or []]
                _pr = d.get("planner_result")
                if isinstance(_pr, dict) and isinstance(_pr.get("data"), list):
                    _pr["data"] = [{k: v for k, v in r.items() if k != _tk} if isinstance(r, dict) else r for r in _pr["data"]]

    def _bo(x):
        if isinstance(x, str):
            return drop_new_info_lines(bo_khung(x))  # B10 phan B V2 (DEM5-V2): dong ℹ️ moi sau ban chup
        if isinstance(x, dict):
            return {k: _bo(v) for k, v in x.items() if k not in ("session_id", "request_id")}
        if isinstance(x, list):
            return [_bo(v) for v in x]
        return x
    # Bang ton gom tu 3 lenh song song: dong bang so luong (0) doi thu tu giua hai lan chay CUNG mot cay -> so
    # planner_result.data / blocks[].rows khong theo thu tu dong
    def _xep(x):
        if isinstance(x, dict):
            return {k: (sorted(map(_xep, v), key=lambda r: json.dumps(r, sort_keys=True, ensure_ascii=False))
                        if k in ("data", "rows") and isinstance(v, list) and all(isinstance(r, dict) for r in v)
                        else _xep(v)) for k, v in x.items()}
        if isinstance(x, list):
            return [_xep(v) for v in x]
        return x
    # BAI 56 v5 (tester sua, nhu test_b93_mes_loi_http): khoa cot ky thuat + nhan theo ngon ngu -> bo `label` roi so y het
    # 02cfdfa; nhan kiem rieng (loi_nhan_v5) o ca 200
    return _xep(bo_nhan_v5(_bo(d)))


def _khoa_cu_sang_moi(goc, moi):
    """BAI56 v5 (tester sua, chi doi ten khoa): khoa cot cua bang trong body 02cfdfa la chu Viet; ban moi phat khoa ky thuat.
    Dich KHOA (columns[*].key, khoa cua rows[*]) cua tung khoi table ban goc sang khoa ban moi CUNG VI TRI ma nhan vi
    (columns.nhan) == khoa cu. Khong khop duoc 1-1 thi giu nguyen (de phep so bao loi)."""
    import copy
    from app import columns
    g = copy.deepcopy(goc)
    if not (isinstance(g, dict) and isinstance(moi, dict)):
        return g
    tat_ca = {}
    for bg, bm in zip(g.get("blocks") or [], moi.get("blocks") or []):
        if not (isinstance(bg, dict) and isinstance(bm, dict) and bg.get("type") == "table" == bm.get("type")):
            continue
        ds = {}
        for cg, cm in zip(bg.get("columns") or [], bm.get("columns") or []):
            if columns.nhan(cm.get("key"), "vi") == cg.get("key") and cg.get("key") not in ds:
                ds[cg["key"]] = cm["key"]
        tat_ca.update(ds)
        for cg in bg.get("columns") or []:
            cg["key"] = ds.get(cg.get("key"), cg.get("key"))
        bg["rows"] = [{ds.get(k, k): v for k, v in r.items()} if isinstance(r, dict) else r for r in bg.get("rows") or []]
    pr = g.get("planner_result")
    if isinstance(pr, dict) and isinstance(pr.get("data"), list):  # cung bang, cung khoa (planner_result.data)
        pr["data"] = [{tat_ca.get(k, k): v for k, v in r.items()} if isinstance(r, dict) else r for r in pr["data"]]
    return g


def _goc_sang_moi(g_raw, m_raw):
    """Body 02cfdfa da chuan, dich sang ban moi o hai doi CO CHU Y: khoa cot (BAI56 v5) va tong thieu -> None (MUSE-C34)."""
    m = chuan(m_raw)
    # G3-FIX N2 (5.1, intentional): old total 0.0 -> fixture sum (old_to_new_g3_total)
    # GS E264 (intentional): the warehouse table gained the docs_not_received column
    # (old_to_new_unreceived_docs derives each old value from the old row itself).
    return old_to_new_h64_line(old_to_new_unreceived_docs(
        old_to_new_g3_total(cu_sang_moi_c34(_khoa_cu_sang_moi(chuan(g_raw), m), m), m, FIXTURE_TOTAL), m), m)


def _dif(a, b, path=""):
    """Cho thay cho khac dau tien giua hai body da chuan (chan doan; BAI56 v5)."""
    if type(a) != type(b):
        return (path, repr(a)[:120], repr(b)[:120])
    if isinstance(a, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                return (path + "/" + k, "thieu" if k not in a else "co", "thieu" if k not in b else "co")
            r = _dif(a[k], b[k], path + "/" + k)
            if r:
                return r
        return None
    if isinstance(a, list):
        if len(a) != len(b):
            return (path, "len %d" % len(a), "len %d" % len(b))
        for i, (x, y) in enumerate(zip(a, b)):
            r = _dif(x, y, "%s[%d]" % (path, i))
            if r:
                return r
        return None
    return None if a == b else (path, repr(a)[:120], repr(b)[:120])


def _template_line(tool_name, metric0):
    """The H64 line template of a tool, read from config (E172 pattern, as in test_b93b): the tool's
    default dimension is [line] when tools.yaml allows line grouping; among templates.yaml entries
    with the tool's entity and that group_by, the first in file order (no order_by) providing the
    ticket metric."""
    import yaml
    cfg = os.path.join(BACKEND, "app", "config")
    tools = yaml.safe_load(open(os.path.join(cfg, "tools.yaml"), encoding="utf-8"))["tools"]
    tool = next(t for t in tools if t.get("name") == tool_name)
    dims = ["line"] if "line" in (tool.get("group_by") or []) else []
    tpls = yaml.safe_load(open(os.path.join(cfg, "templates.yaml"), encoding="utf-8"))["templates"]
    cand = [t for t in tpls if t.get("entity") == tool.get("entity")
            and ([t["group_by"]] if isinstance(t.get("group_by"), str) else list(t.get("group_by") or [])) == dims
            and metric0 in (t.get("provides") or []) and not t.get("order_by")]
    return cand[0] if cand else {}


def _drop_table_and_data(d):
    """Drop the parts _check_sl_ok checks explicitly (table blocks, planner data / labels, and an
    empty data_warnings list the old build did not send); everything else is compared as before."""
    import copy
    out = copy.deepcopy(d)
    if isinstance(out, dict):
        if out.get("data_warnings") == []:
            out.pop("data_warnings")
        out["blocks"] = [b for b in (out.get("blocks") or [])
                         if not (isinstance(b, dict) and b.get("type") == "table")]
        if isinstance(out.get("planner_result"), dict):
            out["planner_result"] = {k: v for k, v in out["planner_result"].items()
                                     if k not in ("data", "column_labels", "derived_column_labels")}
    return out


def _check_sl_ok(nhan, ten, m, g):
    """Production ok case (H64, E172 pattern): the old month-grouped table cannot be re-based onto
    the new line-grouped table value by value (the line view carries adapter detail columns the
    month view never had), so the table and the planner data are pinned explicitly here and
    dropped from the byte comparison; the rest of the body is compared exactly as before."""
    tpl = _template_line("san_luong", "actual_production_qty")
    nb = chuan(m["raw"])
    dec = nb.get("decision") or {}
    check("%s%s H64 line template read from config (%s)" % (nhan, ten, tpl.get("id")), bool(tpl))
    check("%s%s H64 decision.template_id = line template" % (nhan, ten),
          dec.get("template_id") == tpl.get("id"), dec.get("template_id"))
    check("%s%s H64 decision.provides = line template provides" % (nhan, ten),
          dec.get("provides") == tpl.get("provides"), dec.get("provides"))
    pr = nb.get("planner_result") or {}
    rows = pr.get("data") or []
    tabs = [b for b in (nb.get("blocks") or []) if isinstance(b, dict) and b.get("type") == "table"]
    check("%s%s H64 one table, totals = fixture (actual %s, orders %d)" % (nhan, ten, FIXTURE_TOTAL, len(FIXTURE_QTY)),
          len(tabs) == 1
          and sum(r.get("totalActualQty") or 0 for r in rows) == FIXTURE_TOTAL
          and sum(r.get("orderCount") or 0 for r in rows) == len(FIXTURE_QTY)
          and sum(r.get("totalActualQty") or 0 for r in (tabs[0].get("rows") or [])) == FIXTURE_TOTAL
          and sum(r.get("orderCount") or 0 for r in (tabs[0].get("rows") or [])) == len(FIXTURE_QTY),
          (len(tabs), pr.get("count")))
    cols = [c.get("key") for c in (tabs[0].get("columns") or []) if isinstance(c, dict)] if tabs else []
    check("%s%s H64 table carries the grouping and measure columns" % (nhan, ten),
          {"lineCode", "orderCount", "totalPlanQty", "totalActualQty"} <= set(cols)
          and all(set(r) == set(cols) for r in (tabs[0].get("rows") or [])), cols)
    check("%s%s H64 rest of body = 02cfdfa" % (nhan, ten),
          (m["http"], _drop_table_and_data(chuan(m["raw"])),
           [bo_khung(x) if isinstance(x, str) else x for x in m["luu"]], m["ctx_upd"], m["setlr"]) ==
          (g["http"], _drop_table_and_data(_goc_sang_moi(g["raw"], m["raw"])), g["luu"], g["ctx_upd"], g["setlr"]),
          (_dif(_drop_table_and_data(chuan(m["raw"])), _drop_table_and_data(_goc_sang_moi(g["raw"], m["raw"]))),
           _dif(m["setlr"], g["setlr"]), _dif(m["luu"], g["luu"])))


def _check_iqc_ok(nhan, ten, m, g):
    """Inspection ok case: the fixture rows carry no goodReceiptPlan, so under the current
    inspection model (wh_service._norm_inspection derives qc_type from the GR plan type /
    material type, and the ontology loai_kiem_tra map turns the asked iqc scope into IQC)
    none of them is an IQC row, and the IQC question correctly returns no rows; 02cfdfa
    grouped the untyped rows into one row instead. The data-bearing parts are pinned
    explicitly here; http / error / decision / context are still compared."""
    nb = chuan(m["raw"])
    gb = chuan(g["raw"])
    dec = nb.get("decision") or {}
    dec_g = gb.get("decision") or {} if isinstance(gb, dict) else {}
    pr = nb.get("planner_result") or {}

    def _row_count_of(luu):
        # The saved history line of a data answer carries the row count ("Retrieved N records");
        # read the number back instead of copying the sentence.
        mm = re.match(r"Retrieved (\d+) records$", (luu or [""])[0]) if luu else None
        return int(mm.group(1)) if mm else None

    check("%s%s inspection: new body has no IQC rows (fixture rows carry no GR plan)" % (nhan, ten),
          pr.get("data") == [] and pr.get("count") == 0 and _row_count_of(m["luu"]) == 0
          and not [b for b in (nb.get("blocks") or []) if isinstance(b, dict) and b.get("type") == "table"],
          (pr.get("count"), m["luu"]))
    check("%s%s inspection: decision unchanged on both sides (wh.inspection.default, qty/ng_qty)" % (nhan, ten),
          dec.get("template_id") == "wh.inspection.default" and dec.get("provides") == ["qty", "ng_qty"]
          and dec_g.get("template_id") == "wh.inspection.default", (dec.get("template_id"), dec_g.get("template_id")))
    check("%s%s inspection: old body had the grouped row (saved count 1)" % (nhan, ten),
          _row_count_of(g["luu"]) == 1, g["luu"])
    check("%s%s inspection: http / error / context = 02cfdfa" % (nhan, ten),
          (m["http"], m["error"], m["ctx_upd"]) == (g["http"], g["error"], g["ctx_upd"]),
          (m["http"], m["error"], g["http"], g["error"]))


SO = re.compile(r"\d+")
DAU = {"vi": "MES chưa trả được dữ liệu", "en": "The MES did not return", "ko": "잠시 후 다시 시도해 주세요"}


def la_than_thien(v, loc, ma):
    """Cau B93: dung khuon ngon ngu, so DUY NHAT la ma HTTP, khong token / host / query / duong dan API."""
    t = v["chat_text"]
    so = SO.findall(t)
    return (v["http"] == 200 and v["error"] == "mes_http_error" and t.startswith(DAU[loc]) if loc != "ko"
            else v["http"] == 200 and v["error"] == "mes_http_error" and DAU["ko"] in t) and so == [str(ma)]


def kiem_lo(name, text):
    for bm in (TOK, SVC, API_KEY, HOST, "page=", "size=", "factoryCode=", "/api/rest", "Traceback", "http://"):
        check("%s: khong lo %r" % (name, bm), bm not in text, text[:300])


# ---------------------------------------------------------------- Phan A: trong tien trinh
def phan_a():
    sys.path.insert(0, BACKEND)
    os.environ.setdefault("DW_READ_ENABLED", "0")
    os.environ.setdefault("REDIS_ENABLED", "false")
    import httpx
    from app.adapters import mes_gateway

    url = "http://%s/api/rest/v1/gr/purchase/search" % HOST
    # A1: raise_for_status — moi ma ngoai 2xx nem HTTPStatusError, str(e) giu y het ban cu ("status N")
    for ma in (100, 199, 300, 302, 400, 404, 429, 500, 503, 599, 600, 999):
        for u in (url, None):
            r = mes_gateway.CachedResponse(ma, '{"x":1}', url=u)
            try:
                r.raise_for_status()
                check("A1 %d nem loi" % ma, False)
                continue
            except httpx.HTTPStatusError as e:
                check("A1 %d/%s str(e) y het cu" % (ma, bool(u)), str(e) == "status %d" % ma, str(e))
                check("A1 %d/%s response.status_code" % (ma, bool(u)), e.response.status_code == ma)
                if u:
                    check("A1 %d request.url = url, khong query" % ma,
                          str(e.request.url) == url and not e.request.url.query)
                else:
                    try:
                        e.request
                        check("A1 %d url None -> request chua gan (nhu cu)" % ma, False)
                    except RuntimeError:
                        check("A1 %d url None -> RuntimeError nhu cu" % ma, True)
            except Exception as e:  # noqa: BLE001
                check("A1 %d/%s nem dung lop" % (ma, bool(u)), False, type(e).__name__)
    for ma in (200, 201, 204, 299):
        try:
            mes_gateway.CachedResponse(ma, "{}", url=url).raise_for_status()
            check("A1 %d khong nem" % ma, True)
        except Exception as e:  # noqa: BLE001
            check("A1 %d khong nem" % ma, False, e)
    check("A1 CachedResponse(200, body) van chay khong url (cache hit)",
          mes_gateway.CachedResponse(200, "[1]").json() == [1] and mes_gateway.CachedResponse(200, "x").url is None)

    # A2: mes_gateway.request that qua MockTransport: url gan vao khong kem params/token
    thay = {}

    def _h(req):
        thay["url"] = str(req.url)
        thay["auth"] = req.headers.get("authorization")
        return httpx.Response(int(thay.get("ma", 503)), text='{"statusCode":"x"}')

    _AC = httpx.AsyncClient

    class _Mock(_AC):
        def __init__(self, *a, **kw):
            kw.pop("verify", None)
            super().__init__(*a, transport=httpx.MockTransport(_h), **kw)

    mes_gateway.httpx.AsyncClient = _Mock
    try:
        for ma in (404, 503, 599, 200):
            thay["ma"] = ma
            mes_gateway._mem_cache.clear()
            mes_gateway._flight_locks.clear()
            mes_gateway._semaphore = None
            resp = _dv_run(mes_gateway.request("GET", url, params={"page": 0, "token": TOK},
                                                   headers={"Authorization": "Bearer " + TOK}, retries=1))
            check("A2 %d gui params that" % ma, "page=0" in thay["url"])
            check("A2 %d status" % ma, resp.status_code == ma)
            check("A2 %d resp.url = url goc khong query" % ma, resp.url == url, resp.url)
            if ma != 200:
                try:
                    resp.raise_for_status()
                    check("A2 %d nem" % ma, False)
                except httpx.HTTPStatusError as e:
                    check("A2 %d e.request khong query/token" % ma,
                          TOK not in str(e.request.url) and "page" not in str(e.request.url)
                          and e.request.url.path == "/api/rest/v1/gr/purchase/search")
                    check("A2 %d e.request khong header token" % ma, TOK not in str(dict(e.request.headers)))
                    check("A2 %d str/repr khong lo" % ma, TOK not in str(e) + repr(e) and HOST not in str(e))
            else:
                # 200 -> cache; lan 2 tu cache: CachedResponse khong url, khong goi MES
                thay.pop("url", None)
                r2 = _dv_run(mes_gateway.request("GET", url, params={"page": 0, "token": TOK},
                                                     headers={"Authorization": "Bearer " + TOK}, retries=1))
                check("A2 200 lan 2 tu cache", "url" not in thay and r2.status_code == 200 and r2.text == resp.text)
    finally:
        mes_gateway.httpx.AsyncClient = _AC

    # A3: truy_vet: supply._token_ok voi MES 404/503 -> False (khong raise_for_status, khong 500); 401 -> MesAuthError
    os.environ["MES_FACTORY_BASE_URLS"] = json.dumps({"TMS": "http://%s" % HOST})
    from app.adapters import supply_service
    from app.adapters.errors import MesAuthError
    svc = supply_service.SupplyService() if hasattr(supply_service, "SupplyService") else supply_service.get_supply_service()
    svc._base_urls = {"TMS": "http://%s" % HOST}
    _goc = mes_gateway.request
    for ma in (404, 500, 503, 599, 401):
        async def _rq(method, u, **kw):
            return mes_gateway.CachedResponse(ma, '{"statusCode":"x"}', url=u)
        mes_gateway.request = _rq
        supply_service._token_cache.clear()
        try:
            kq = chay_khai(svc._token_ok("TMS", TOK, "2026-09"), token=TOK)  # BAI 54 v4: khai nguoi hoi TOK
            check("A3 token_ok %d -> False" % ma, ma != 401 and kq is False, kq)
        except MesAuthError:
            check("A3 token_ok 401 -> MesAuthError", ma == 401)
        except Exception as e:  # noqa: BLE001
            check("A3 token_ok %d khong nem lop la" % ma, False, type(e).__name__)
    mes_gateway.request = _goc

    # A4: dem_serial.chay: MES 404 (raise_for_status) / 503 (ConnectError) -> cau co dinh, 0 so; KeyError adapter
    # cung bi nuot o day (nhu 02cfdfa — except Exception co tu truoc B93)
    from datetime import date
    from app.adapters import dem_serial_service as dss
    from app.adapters import oee_service
    dss.kiem_ngay_args = lambda a: None
    dss.doc_khung_gio = lambda t, a=None: (date(2026, 9, 1), "08:00", "10:00")

    async def _gm(text, fac, token=None):
        return {"ma": "M01", "ten": "May 1", "so_may": 1, "process_id": "P1"}
    dss.giai_may = _gm
    for kieu in (404, 503, 599, "KeyError"):
        async def _rq(method, u, _k=kieu, **kw):
            if _k == "KeyError":
                raise KeyError("x")
            return mes_gateway.CachedResponse(_k, "{}", url=u)
        mes_gateway.request = _rq
        try:
            out = chay_khai(dss.chay({"filters": {"factoryCode": "TMS"}, "args": {}, "text": "x", "locale": "vi",
                                        "auth": {"mes_token": TOK}}), token=TOK)
            check("A4 dem_serial %s -> cau co dinh khong so" % kieu,
                  out["rows"] == [] and "Không lấy được dữ liệu từ MES" in out["chat_text"]
                  and not SO.search(out["chat_text"]), out)
        except Exception as e:  # noqa: BLE001
            check("A4 dem_serial %s khong 500" % kieu, False, type(e).__name__)
    mes_gateway.request = _goc


# ---------------------------------------------------------------- Phan B: /analyze, so voi 02cfdfa
def giai_nen_goc(tmp):
    p1 = subprocess.Popen(["git", "-C", REPO, "archive", GOC, "Backend"], stdout=subprocess.PIPE)
    subprocess.run(["tar", "-x", "-C", tmp], stdin=p1.stdout, check=True)
    p1.wait()
    return os.path.join(tmp, "Backend")


KET_QUA_500 = []


def kiem_b102(ten, m):
    """S1T 22/10 (B102): luot MES loi SAU khi chot ke hoach: extract dung 1 lan (qua _luu_ngu_canh_luot, B102b), ngu canh rut ra
    dung ky thang 9/2026 + nha may TMS + co chu de; KHONG ghi bang. (Cau hoi o day deu 'TMS thang 9/2026'.)"""
    c = m.get("ctx_luu") or {}
    check("%s B102: extract 1 lan, co dau chua co so; khong ghi bang" % ten,
          m["ctx_upd"].count("extract") == 1 and m["setlr"] == [], (m["ctx_upd"], m["setlr"]))  # 1B.4: the single save also writes previous_question via update
    check("%s B102: ngu canh luot loi dung ky / nha may / chu de" % ten,
          c.get("factory_code") == "TMS" and c.get("last_time_from") == "2026-09-01"
          and c.get("last_time_to") == "2026-09-30" and bool(c.get("last_entity")) and not c.get("_loi"), c)


def danh_gia(kq_moi, kq_goc, log_moi, nhan="", in_500=False):
    """Tra so ca da kiem. nhan = tien to ten (dot bien)."""
    for ten, dg, loc, kieu, gt, tok in tat_ca_ca():
        m, g = kq_moi.get(ten), kq_goc.get(ten)
        if m is None or g is None:
            check("%s%s co ket qua ca hai ban" % (nhan, ten), False)
            continue
        try:
            _got_loc = strip_answer_locale(json.loads(m["raw"]))[1]
        except Exception:  # noqa: BLE001
            _got_loc = None
        check("%s%s B112 locale = %s (got %r)" % (nhan, ten, loc, _got_loc), _got_loc == loc)
        if kieu == "http":
            if m["http"] == 200 and m["error"] == "mes_http_error":
                check("%s%s cau than thien (chi ma %d)" % (nhan, ten, gt), la_than_thien(m, loc, gt), m["chat_text"])
                kiem_lo(nhan + ten, m["raw"])
                check("%s%s luu 1 tin assistant = chat_text" % (nhan, ten), m["luu"] == [m["chat_text"]], m["luu"])
                # S1T 22/10: ghim cu "khong luu ngu canh" (ctx_upd == []) doi theo B102 (BAI 47 G2, S1 duyet): loi MES
                # SAU khi chot ke hoach -> luu ngu canh da hieu (ky / nha may / chu de) MOT lan voi dau "chua co so";
                # bang (set_last_result) van KHONG ghi -> luot sau khong dung bang cu lam so cua ky nay.
                kiem_b102(nhan + ten, m)
                check("%s%s planner_result rong" % (nhan, ten), '"planner_result":{"data":[],"count":0}' in
                      m["raw"].replace(" ", ""))
            else:
                # khong vao nhanh B93 -> khong duoc xau hon / khac 02cfdfa
                check("%s%s ngoai nhanh B93 thi y het 02cfdfa" % (nhan, ten),
                      (m["http"], chuan(m["raw"])) == (g["http"], chuan(g["raw"])),
                      (m["http"], _dif(chuan(m["raw"]), chuan(g["raw"])), g["http"]))
                if m["http"] == 200 and '"blocks"' in m["raw"]:
                    _ln = loi_nhan_v5(m["raw"], loc)
                    check("%s%s nhan cot / link theo %s (BAI 56 v5) %s" % (nhan, ten, loc, _ln[:3]), not _ln, _ln[:3])
                if in_500 and m["http"] >= 500:
                    KET_QUA_500.append(ten)
            check("%s%s khong 500 khi 02cfdfa da 200" % (nhan, ten), not (g["http"] == 200 and m["http"] != 200))
        elif kieu == "rac":
            # S1T 22/10 (BAI 46 / B93c): MES 200 + than HTML truoc day ghim "y het 02cfdfa" (500 / nuot thanh rong).
            # BAI 46 sua dung loi do -> ghim hanh vi MOI; 02cfdfa chi con de tai hien loi cu.
            t = m["chat_text"]
            check("%s%s 200 + mes_du_lieu_hong (duoc %s / %s)" % (nhan, ten, m["http"], m["error"]),
                  m["http"] == 200 and m["error"] == "mes_du_lieu_hong", t[:200])
            check("%s%s cau 'khong doc duoc', khong so" % (nhan, ten),
                  t.startswith("MES đã trả lời nhưng dữ liệu") and "không đọc được" in t and not SO.findall(t), t[:200])
            kiem_lo(nhan + ten, m["raw"])
            check("%s%s luu 1 tin assistant = chat_text" % (nhan, ten), m["luu"] == [t], m["luu"])
            check("%s%s planner_result rong" % (nhan, ten), '"planner_result":{"data":[],"count":0}' in
                  m["raw"].replace(" ", ""))
            check("%s%s ban %s tai hien loi cu (khong co mes_du_lieu_hong)" % (nhan, ten, GOC),
                  "mes_du_lieu_hong" not in g["raw"], g["raw"][:200])
        elif kieu == "truoc":
            # S1T 22/10 (B102): loi TRUOC khi chot ke hoach -> khong co ke hoach nao de luu: ngu canh / bang rong
            check("%s%s 200 + mes_http_error (duoc %s / %s)" % (nhan, ten, m["http"], m["error"]),
                  m["http"] == 200 and m["error"] == "mes_http_error", m["raw"][:200])
            check("%s%s loi truoc khi chot: khong luu ngu canh / bang" % (nhan, ten),
                  m["ctx_upd"].count("extract") <= 1 and m["setlr"] == [], (m["ctx_upd"], m["setlr"]))  # 1B.4: the one save point stores the failed question's own context
            kiem_lo(nhan + ten, m["raw"])
        elif kieu == "quyen":
            # S1T 22/10 (B102): quyen 401/403/601 la MesAuthError SAU khi chot ke hoach -> cau tra loi / tin luu / bang
            # Y HET 02cfdfa; rieng ngu canh nay luu theo B102 (truoc: ghim ctx_upd y het 02cfdfa = rong).
            # HOA-e470fff: bo DUNG khoi text + text_ref do B106 them (chuan), roi kiem rieng phan do co mat va dung
            check("%s%s khoi text B106 ton tai, text_ref dung, cau = message" % (nhan, ten),
                  not loi_khoi_text_b106(m["raw"]), loi_khoi_text_b106(m["raw"]))
            if "_ko_" in ten:
                # BAI56 (yeu cau "day du vi/en/ko", gom no_permission ko): 02cfdfa tra cau ko bang TIENG ANH (khuyet
                # ban dich); nay ra tieng Han. vi/en van y het 02cfdfa. Ca ko: http / bang cuoi y het, cau la tieng Han,
                # luu 1 tin = chat_text, body cung khoa.
                _han = re.search("[\uac00-\ud7a3]", m["chat_text"]) is not None
                check("%s%s ko: cau tieng Han, luu = chat_text, http / bang nhu 02cfdfa (BAI56)" % (nhan, ten),
                      _han and m["luu"] == [m["chat_text"]] and m["http"] == g["http"] and m["setlr"] == g["setlr"],
                      (m["http"], m["raw"][:300], g["http"], g["raw"][:300]))
            else:
                if gt[0] == 401:
                    # HF-B1 (owner 31/10, intentional): MES 401 to the user token -> fixed sign-in sentence; swap it back
                    # to 02cfdfa's sentence so everything else must still be identical
                    _new = sign_in_sentence(loc)
                    check("%s%s sign-in sentence (HF-B1)" % (nhan, ten), bo_khung(m["chat_text"]) == _new,
                          m["chat_text"][:200])
                    m = swap_sentence(m, _new, g["chat_text"])
                check("%s%s y het 02cfdfa (%s)" % (nhan, ten, kieu),
                      (m["http"], chuan(m["raw"]), [bo_khung(x) if isinstance(x, str) else x for x in m["luu"]],
                       m["setlr"]) ==
                      (g["http"], chuan(g["raw"]), g["luu"], g["setlr"]),
                      (_dif(chuan(m["raw"]), _khoa_cu_sang_moi(chuan(g["raw"]), chuan(m["raw"]))), _dif(m["setlr"], g["setlr"]),
                   _dif(m["luu"], g["luu"])))
            # mes_unauthorized (token dich vu / featureCode) va no_permission (token nguoi dung bi tu choi) deu la
            # MesAuthError nem ra o data phase (sau khi chot) -> B102 luu ngu canh
            if m["error"] in ("mes_unauthorized", "no_permission"):
                kiem_b102(nhan + ten, m)
            else:
                check("%s%s ngu canh y het 02cfdfa (khong vao nhanh quyen)" % (nhan, ten),
                      m["ctx_upd"].count("extract") == g["ctx_upd"].count("extract"), (m["ctx_upd"], g["ctx_upd"]))  # 1B.4: update = previous_question
        elif kieu == "exc" and dg == "sl":
            # BAI 55 (co chu y): KeyError/ValueError tu client o san luong khong con bi nuot thanh "Chua co du lieu"
            # (02cfdfa: 200 noi doi) -> NOI ra nhu nhap / ton / OEE: ghim DONG NHAT voi ca nhap cung loi.
            r = kq_moi.get("nhap" + ten[2:])
            check("%s%s dong nhat voi %s (loi khong phai MES noi ra, khong noi doi 'chua co du lieu')"
                  % (nhan, ten, "nhap" + ten[2:]), r is not None and
                  (m["http"], m["error"], [bo_khung(x) if isinstance(x, str) else x for x in m["luu"]],
                   m["ctx_upd"], m["setlr"]) ==
                  (r["http"], r["error"], [bo_khung(x) if isinstance(x, str) else x for x in r["luu"]],
                   r["ctx_upd"], r["setlr"]), (m["http"], m["raw"][:200], r and r["raw"][:200]))
            check("%s%s khong con 200 'chua co du lieu' nhu %s" % (nhan, ten, GOC), m["http"] != 200,
                  m["raw"][:200])
            check("%s%s loi khong phai httpx khong bi doi thanh mes_http_error" % (nhan, ten),
                  m["error"] != "mes_http_error")
        else:
            if kieu == "ok" and dg == "iqc":
                _check_iqc_ok(nhan, ten, m, g)
            elif kieu == "ok" and dg == "sl":
                _check_sl_ok(nhan, ten, m, g)
            else:
                check("%s%s y het 02cfdfa (%s)" % (nhan, ten, kieu),
                      (m["http"], chuan(m["raw"]), [bo_khung(x) if isinstance(x, str) else x for x in m["luu"]],
                       m["ctx_upd"], m["setlr"]) ==
                      # B102b: loi la sau khi chot ke hoach cung luu ngu canh (1 diem, finally): "exc" = ["extract"], 02cfdfa = []
                      # gop-2610-fix: MUSE-C34 (co chu y, luat chu SP 24/10): tong thieu 0.0 -> None (xem cu_sang_moi_c34)
                      (g["http"], _goc_sang_moi(g["raw"], m["raw"]), g["luu"],
                       ["extract"] if kieu == "exc" else g["ctx_upd"], g["setlr"]),
                      (_dif(chuan(m["raw"]), _goc_sang_moi(g["raw"], m["raw"])), _dif(m["setlr"], g["setlr"]),
                       _dif(m["luu"], g["luu"])))
            if dg == "oee" and kieu in ("ok", "exc"):
                # H64 pin on the NEW body itself: the decision must name the line template read
                # from config. A template renamed to anything else fails here, not only in the
                # old-vs-new comparison (where the translated old body would match again).
                _tpl_oee = _template_line("oee", "oee")
                _dec_oee = chuan(m["raw"]).get("decision") or {}
                check("%s%s H64 new decision.template_id = oee line template (%s)" % (nhan, ten, _tpl_oee.get("id")),
                      bool(_tpl_oee) and _dec_oee.get("template_id") == _tpl_oee.get("id")
                      and _dec_oee.get("provides") == _tpl_oee.get("provides"), _dec_oee.get("template_id"))
            if kieu == "exc":
                check("%s%s loi khong phai httpx khong bi doi thanh mes_http_error" % (nhan, ten),
                      m["error"] != "mes_http_error")
            if kieu == "ok" and dg == "nhap":
                # GS E264 pin on the NEW body itself: the warehouse table must carry the
                # docs_not_received column, and each value must equal the count the E264 rule
                # derives from that same row (the document count, when the group's actual_qty
                # is None or 0; the fixture rows carry no received quantity, so every group
                # qualifies). Dropping or renumbering the column fails here, not only in the
                # old-vs-new comparison above.
                _nb = chuan(m["raw"])
                _tabs = [b for b in (_nb.get("blocks") or []) if isinstance(b, dict) and b.get("type") == "table"] if isinstance(_nb, dict) else []
                _pin = bool(_tabs) and all(
                    "docs_not_received" in [c.get("key") for c in (t.get("columns") or []) if isinstance(c, dict)]
                    and all(isinstance(r, dict) and r.get("docs_not_received") == r.get("docs")
                            for r in (t.get("rows") or []))
                    for t in _tabs)
                check("%s%s new warehouse table carries docs_not_received with the E264 value (GS E264)" % (nhan, ten), _pin)
                # GS E264 pin, same style, one level up: the new decision must list the
                # unreceived_docs metric in its provides (the wh.gr template provides it).
                # Dropping it from the new provides fails here, not only in the old-vs-new
                # comparison (where the translated old body would otherwise match again).
                _prov = _nb.get("decision", {}).get("provides") if isinstance(_nb.get("decision"), dict) else None
                check("%s%s new decision.provides carries unreceived_docs (GS E264)" % (nhan, ten),
                      isinstance(_prov, list) and "unreceived_docs" in _prov, _prov)
    # log: dong B93 khong lo token / host / query
    for ln in log_moi.splitlines():
        if "MES tra loi HTTP" in ln:
            for bm in (TOK, SVC, HOST, "page=", "?"):
                if bm == "?" and "HTTP ? " in ln:
                    continue
                check("%slog B93 khong lo %r" % (nhan, bm), bm not in ln.split("MES tra loi HTTP", 1)[1], ln)


def phan_b(goc_dir):
    out_moi = chay_probe(BACKEND)
    out_goc = chay_probe(goc_dir)
    km, kg = out_moi.get("kq") or {}, out_goc.get("kq") or {}
    check("B probe moi du ca (%d/%d)" % (len(km), len(tat_ca_ca())), len(km) == len(tat_ca_ca()))
    check("B probe goc du ca (%d/%d)" % (len(kg), len(tat_ca_ca())), len(kg) == len(tat_ca_ca()))
    danh_gia(km, kg, out_moi.get("log") or "", in_500=True)
    # Duong chac chan vao nhanh B93 (raise_for_status o supply/wh/views): moi ma HTTP phai than thien
    for ten, dg, loc, kieu, gt, tok in tat_ca_ca():
        if kieu == "http" and dg in ("nhap", "iqc", "baotri", "hangve", "ton") and ten in km:
            check("B %s phai vao nhanh B93" % ten, km[ten]["error"] == "mes_http_error", km[ten]["raw"][:200])
        if kieu == "http" and ten in kg and ten in km:
            check("B %s 02cfdfa 500 -> nay khong 500 (duong raise_for_status)" % ten,
                  not (kg[ten]["http"] >= 500 and km[ten]["http"] >= 500 and dg in ("nhap", "iqc", "baotri",
                                                                                    "hangve", "ton")))
    # nhan duong dung endpoint (khong doan)
    nhan = {"nhap": "nhập kho", "iqc": "kiểm tra chất lượng", "baotri": "bảo trì", "hangve": "hàng đang về",
            "ton": "tồn"}
    for dg, n in nhan.items():
        t = km.get("%s_vi_h503_u" % dg, {}).get("chat_text", "")
        check("B nhan endpoint %s" % dg, n in t, t)
    t = km.get("nhap_en_h404_s", {}).get("chat_text", "")
    check("B en nhan + ma", "purchase goods receipt" in t and "(error 404)" in t, t)
    t = km.get("nhap_ko_h599_u", {}).get("chat_text", "")
    check("B ko ma", "(오류 599)" in t, t)
    return km, kg


# ---------------------------------------------------------------- Phan C: dot bien
DOT_BIEN = [
    ("bo_except_HTTPStatusError", "app/app.py",
     "            except httpx.HTTPStatusError as e:\n                # B93: MES 404/5xx/599... (khong phai quyen) -> cau than thien, khong 500 + traceback\n                return await _tra_loi_mes_http(e)\n",
     ""),
    ("bat_rong_Exception", "app/app.py", "            except httpx.HTTPStatusError as e:\n                # B93",
     "            except Exception as e:\n                # B93"),
    # S1T 22/10 (BAI 46 / B93c): app.py nay tra "error": "mes_du_lieu_hong" if _hong else "mes_http_error" -> moc cu
    # ("error": "mes_http_error" lien sau save_message) khong con. Doi moc theo ma moi, y nghia dot bien giu nguyen;
    # Phan C van tu kiem moi dot bien lam do ca hanh vi (bat > 0).
    ("lo_url_vao_cau", "app/app.py", "            await context_manager.save_message(session_id=session_id, role=\"assistant\", content=msg)\n            return {\"session_id\": session_id, \"chat_text\": msg, \"planner_result\": {\"data\": [], \"count\": 0},\n                    \"rewritten_input\": effective_input if effective_input != user_input else None,\n                    \"error\": errors.MES_DU_LIEU_HONG if _hong else errors.MES_HTTP_ERROR",
     "            msg = msg + \" \" + str(e.request.url)\n            await context_manager.save_message(session_id=session_id, role=\"assistant\", content=msg)\n            return {\"session_id\": session_id, \"chat_text\": msg, \"planner_result\": {\"data\": [], \"count\": 0},\n                    \"rewritten_input\": effective_input if effective_input != user_input else None,\n                    \"error\": errors.MES_DU_LIEU_HONG if _hong else errors.MES_HTTP_ERROR"),
    ("khong_luu_tin", "app/app.py", "            await context_manager.save_message(session_id=session_id, role=\"assistant\", content=msg)\n            return {\"session_id\": session_id, \"chat_text\": msg, \"planner_result\": {\"data\": [], \"count\": 0},\n                    \"rewritten_input\": effective_input if effective_input != user_input else None,\n                    \"error\": errors.MES_DU_LIEU_HONG if _hong else errors.MES_HTTP_ERROR",
     "            return {\"session_id\": session_id, \"chat_text\": msg, \"planner_result\": {\"data\": [], \"count\": 0},\n                    \"rewritten_input\": effective_input if effective_input != user_input else None,\n                    \"error\": errors.MES_DU_LIEU_HONG if _hong else errors.MES_HTTP_ERROR"),
    # BAI56: cau them_so_la nay nam o khung_tra_loi (mot noi dung cau), khong con trong app.py.
    ("them_so_la", "app/ai/khung_tra_loi.py", "\"MES chưa trả được dữ liệu%s%s, bạn thử lại sau ít phút.\"",
     "\"MES chưa trả được dữ liệu%s%s, bạn thử lại sau 5 phút.\""),
    ("gateway_bo_url", "app/adapters/mes_gateway.py", "resp = CachedResponse(r.status_code, r.text, url=url)",
     "resp = CachedResponse(r.status_code, r.text)"),
    # B93b: dung loi chuyen vao mes_gateway.loi_http (dung chung moi adapter) -> moc theo ma moi (y nghia giu)
    # S1T 22/10 (BAI 46 / B93c): loi_khong_doc_duoc cung co dong "response=httpx.Response(status_code, request=req),"
    # -> moc cu xuat hien 2 lan. Moc kem dong thong_diep cua loi_http (duy nhat) de van danh vao loi_http (A2: 503).
    ("gateway_response_None", "app/adapters/mes_gateway.py",
     "        thong_diep or f\"status {status_code}\", request=req,  # type: ignore[arg-type]\n"
     "        response=httpx.Response(status_code, request=req),",
     "        thong_diep or f\"status {status_code}\", request=req,  # type: ignore[arg-type]\n        response=None,"),
    ("quyen_thanh_http", "app/adapters/wh_service.py", "            if resp.status_code in (401, 403, 601):",
     "            if resp.status_code in (401, 601):"),
]


# Dot bien can sua them cho thu hai (cung file)
THEM = {"bat_rong_Exception": [("            except RuntimeError:  # HTTPStatusError khong gan request",
                                "            except Exception:  # HTTPStatusError khong gan request")]}


def phan_c(kg):
    # Dot bien gateway_bo_url chi lo ra khi di qua mes_gateway.request THAT -> kiem bang Phan A2 tren ban sao
    chon = ["nhap_vi_h503_u", "nhap_vi_h404_s", "nhap_en_h404_s", "nhap_ko_h599_u", "iqc_vi_h500_u",
            "baotri_vi_h503_u", "hangve_vi_h503_u", "ton_vi_h503_u", "nhap_vi_keyerr_u", "nhap_vi_valerr_s",
            "nhap_vi_q403_u", "nhap_vi_q401_s", "nhap_vi_ok_u", "nhap_ko_q403_u",
            "nhap_vi_jsonhong_u", "sl_vi_jsonhong_s"]  # S1T 22/10: them ca than hong (BAI 46)
    tmp = tempfile.mkdtemp(prefix="b93t_dotbien_")
    try:
        for ten_db, f, cu, moi in DOT_BIEN:
            d = os.path.join(tmp, ten_db)
            shutil.copytree(BACKEND, d, ignore=shutil.ignore_patterns("tests", "__pycache__", "*.pyc", "docs"))
            p = os.path.join(d, f)
            src = open(p, encoding="utf-8").read()
            if src.count(cu) != 1:
                check("C %s: tim thay cho sua dung 1 lan" % ten_db, False, src.count(cu))
                continue
            src = src.replace(cu, moi)
            for cu2, moi2 in THEM.get(ten_db, []):
                check("C %s: cho sua them dung 1 lan" % ten_db, src.count(cu2) == 1)
                src = src.replace(cu2, moi2)
            open(p, "w", encoding="utf-8").write(src)
            global fails, total
            f0, t0 = fails, total
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                if ten_db == "gateway_bo_url" or ten_db == "gateway_response_None":
                    r = subprocess.run([sys.executable, "-c", _A_CON, d], capture_output=True, text=True, timeout=300)
                    check("C a2", r.returncode == 0, r.stdout + r.stderr[-500:])
                else:
                    o = chay_probe(d, set(chon))
                    km = o.get("kq") or {}
                    sub = {k: v for k, v in km.items()}
                    # danh gia chi tren cac ca da chay
                    _goc_tat = tat_ca_ca

                    def _loc():
                        return [c for c in _goc_tat() if c[0] in sub]
                    globals()["tat_ca_ca"] = _loc
                    try:
                        danh_gia(sub, kg, o.get("log") or "", nhan="[%s] " % ten_db)
                        for c in chon:
                            if c.split("_")[2].startswith("h") and c in sub:
                                check("[%s] %s vao nhanh B93" % (ten_db, c), sub[c]["error"] == "mes_http_error")
                    finally:
                        globals()["tat_ca_ca"] = _goc_tat
            bat = fails - f0
            fails, total = f0, t0 + 1
            if bat == 0:
                fails += 1
                print("SAI  C dot bien %s KHONG bi bat" % ten_db)
            else:
                print("ok   C dot bien %s bi bat (%d kiem sai)" % (ten_db, bat))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# A2 rut gon chay tren ban sao dot bien (subprocess): exit 1 neu e.request / e.response / resp.url sai
_A_CON = r'''
import sys, os, asyncio
sys.path.insert(0, sys.argv[1]); os.environ["REDIS_ENABLED"] = "false"
import httpx
from app.adapters import mes_gateway
url = "http://mes-b93t.invalid/api/rest/v1/gr/purchase/search"
_AC = httpx.AsyncClient
class _M(_AC):
    def __init__(self, *a, **kw):
        kw.pop("verify", None)
        super().__init__(*a, transport=httpx.MockTransport(lambda r: httpx.Response(503, text="{}")), **kw)
mes_gateway.httpx.AsyncClient = _M
resp = _dv_run(mes_gateway.request("GET", url, params={"page": 0}, retries=1))
ok = getattr(resp, "url", None) == url
try:
    resp.raise_for_status()
    ok = False
except httpx.HTTPStatusError as e:
    try:
        ok = ok and e.request.url.path == "/api/rest/v1/gr/purchase/search" and e.response.status_code == 503
    except Exception:
        ok = False
sys.exit(0 if ok else 1)
'''


def main():
    phan_a()
    tmp = tempfile.mkdtemp(prefix="b93t_goc_")
    try:
        goc_dir = giai_nen_goc(tmp)
        km, kg = phan_b(goc_dir)
        phan_c(kg)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if KET_QUA_500:
        print("GHI CHU (NEN, khong do B93): ma HTTP van ra 5xx y het 02cfdfa o: %s" % ", ".join(sorted(KET_QUA_500)))
    # BAI 54 v5: hai ca bat buoc cua bo (khai A + plan/tham so khong mang A -> MES nhan A; tham so B -> Tron)
    for _t, _ok, _info in hai_ca_v5('supply', 'oee'):
        check(_t, _ok)
    print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
