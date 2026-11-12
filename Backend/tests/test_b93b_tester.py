# -*- coding: utf-8 -*-
"""B93b tester (S1T, doc lap voi test_b93b.py cua S3) — MES tra loi HTTP o san luong / OEE / dung may / loi chat luong.

Khac test_b93b: KHONG thay mes_gateway.request; thay httpx.AsyncClient bang httpx.MockTransport nen gateway that (cache,
single-flight, CachedResponse, retry), mes_api_adapter (phan trang) va oee_service (_fetch_all, cache rieng) deu chay.
/analyze chay that qua TestClient. 0 Groq, 0 MES, 0 DB.

Ca kiem:
  1. 404 o trang 2 khi phan trang (san luong: giu trang 1 + ghi chu "chua day du"; OEE: cau B93 loi 404);
  2. 5xx sau khi da co cache (tra so tu cache, khong goi MES, khong loi); 5xx truoc -> khong ghi cache;
  3. 429 tu MES -> cau B93 (loi 429) vi/en/ko, HTTP 200;
  4. 200 nhung body khong phai JSON -> (BAI 46 / B93c) HTTP 200 + error mes_du_lieu_hong + cau "khong doc duoc";
     ban goc 553c4d3 van phai cho thay loi cu (500 / "chua co du lieu") = tai hien;
  5. ConnectTimeout / ConnectError -> mes_unreachable;
  6. 401 / 601 -> nhanh quyen (no_permission voi token nguoi hoi, mes_unauthorized voi token dich vu);
  7. tra_kho chon lai (ky_mo -> lan 2 loi MES) -> HTTPStatusError = cau B93, ConnectError = mes_unreachable, 401 = quyen;
  8. base URL co token trong query -> cau tra loi / body / tin luu khong lo token; loi_http bo query.
Dot bien trong mkdtemp: nuot 404 thanh [], doi 5xx thanh ConnectError, bo _raise_if_auth truoc, tra_kho nuot
HTTPStatusError, loi_http giu query — moi dot bien phai bi bat.

Chay (tu Backend): ../.venv/bin/python tests/test_b93b_tester.py
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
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
SELF = os.path.abspath(__file__)
GOC = os.environ.get("B93BT_GOC", "553c4d3")
sys.path.insert(0, HERE)
from _khung_chung import bo_khung  # noqa: E402  B98+B101 (gop S1 22/10): dong khung moi, dung chung

SVC = "TOK-SVC-b93bt-dich-vu"
TOK = "TOK-USER-b93bt-nguoi-hoi-bi-mat"
QTOK = "QTOKb93btBiMatTrongQuery9f8e7d"

CAU = {
    "sl": {"vi": "sản lượng TMS tháng 9/2026", "en": "show the production output at TMS for September 2026",
           "ko": "TMS 2026년 9월 생산량 보여줘"},
    "oee": {"vi": "OEE TMS tháng 9/2026", "en": "show OEE at TMS for September 2026",
            "ko": "TMS 2026년 9월 OEE 보여줘"},
    "dung": {"vi": "loss time theo máy TMS tháng 9/2026", "en": "show machine loss time at TMS for September 2026",
             "ko": "TMS 2026년 9월 설비별 loss time 보여줘"},
    # B105 (deliberate): vehicle question re-routed, guard now refuses month+processType for production
    "loi": {"vi": "tỷ lệ lỗi theo line TMS tháng 9/2026",
            "en": "show the defect rate by line at TMS for September 2026",
            "ko": "TMS 2026년 9월 라인별 불량률 보여줘"},
}
LOAI = ("sl", "oee", "dung", "loi")
LOC = ("vi", "en", "ko")


def _lam_plans():
    # 1B gate F (E158): frame ticket thay selector gia; thang 9/2026 dat ten.
    # "ty le loi" = defect_percent (duong join); dung may nhom theo may (equipment).
    import _fake_selector as fs
    import _mig_plan as mp
    _T9 = {"vi": mp.named("tháng 9/2026"), "en": mp.named("September 2026"), "ko": mp.named("2026년 9월")}
    _PLANS = {}
    for _loai, _tool, _gb, _cs in (("sl", "san_luong", None, None), ("oee", "oee", None, None),
                                   ("dung", "dung_may", "equipment", None),
                                   ("loi", "loi", "line", ["defect_percent"])):
        for _loc in LOC:
            _kw = {"gb": _gb} if _gb else {}
            if _cs:
                _kw["cs"] = _cs
            _PLANS[CAU[_loai][_loc]] = mp.plan(_tool, "TMS", _T9[_loc], nm="TMS", **_kw)
    return fs, _PLANS


def danh_sach_ca():
    """(ten, loai, loc, kich_ban, token_nguoi_hoi, che_do). kich_ban: list cac luot MES (mot luot / mot request)."""
    ca = []
    for loai in ("sl", "oee"):
        for loc in LOC:
            ca.append(("p2_404_%s_%s" % (loai, loc), loai, loc, ["p2_404"], True, ""))
    for loai in LOAI:
        ca.append(("cache_5xx_%s" % loai, loai, "vi", ["ok", "h500"], True, ""))
        ca.append(("5xx_roi_ok_%s" % loai, loai, "vi", ["h502", "ok"], True, ""))
        for loc in LOC:
            ca.append(("h429_%s_%s" % (loai, loc), loai, loc, ["h429"], True, ""))
        ca.append(("h404_%s_vi" % loai, loai, "vi", ["h404"], True, ""))
        # B111: h504 / ce truoc day chay khong token (che do dich vu) - kich ban loi HTTP / mang khong phu thuoc token;
        # nay khong token = can dang nhap (0 luot MES) nen chay bang token nguoi hoi
        ca.append(("h504_%s_en" % loai, loai, "en", ["h504"], True, ""))
        ca.append(("html200_%s" % loai, loai, "vi", ["html200"], True, ""))
        ca.append(("ct_%s" % loai, loai, "vi", ["ConnectTimeout"], True, ""))
        ca.append(("ce_%s" % loai, loai, "en", ["ConnectError"], True, ""))
        for q in ("q401", "q601"):
            for tok in (True, False):
                ca.append(("%s_%s_%s" % (q, loai, "user" if tok else "svc"), loai, "vi", [q], tok, ""))
        for loc in LOC:
            ca.append(("tokurl_%s_%s" % (loai, loc), loai, loc, ["h503_body_tok"], True, "tokurl"))
    for loc in LOC:
        ca.append(("trakho_503_%s" % loc, "sl", loc, ["trakho:503"], True, "trakho"))
    ca.append(("trakho_404_vi", "sl", "vi", ["trakho:404"], True, "trakho"))
    ca.append(("trakho_ct_vi", "sl", "vi", ["trakho:ConnectError"], True, "trakho"))
    ca.append(("trakho_401_vi", "sl", "vi", ["trakho:401"], True, "trakho"))
    return ca


# =====================================================================================================  PROBE
def probe(backend, chon, che_do):
    for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
            "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN", "EXTERNAL_API_PREFIX", "TRA_KHO_CHAT"]:
        os.environ.pop(_k, None)
    base_a = "http://mes-a.invalid"
    if che_do == "tokurl":
        base_a = "http://mes-a.invalid/gw?access_token=%s&x=" % QTOK
    os.environ.update({
        "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
        "MES_FACTORY_BASE_URLS": json.dumps({"TMS": base_a, "FAC01": base_a, "DJVN": "http://mes-b.invalid",
                                             "DJVN1": "http://mes-b.invalid"}),
        "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC,
        "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
        "API_KEYS": "khoa-api-sun-b93bt", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
        "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
        "DATABASE_URL": "postgresql://b93bt:x@127.0.0.1:1/khong_co",
    })
    sys.path.insert(0, backend)
    import asyncio
    import httpx
    from fastapi.testclient import TestClient

    from app.adapters import mes_gateway, oee_service
    from app import app as appmod
    from app import history
    from app.ai import groq_keys, llm_router, synthesis
    from app.planner import tool_selector
    from app.adapters.tra_kho_service import TraKhoVeDuongCu

    class _AsyncioNhanh:
        """Retry cua gateway / adapter ngu 1-2-4 s: thay sleep bang 0 s (chi trong module do)."""

        def __getattr__(self, name):
            return getattr(asyncio, name)

        async def sleep(self, *_a, **_k):
            return None

    mes_gateway.asyncio = _AsyncioNhanh()
    from app.adapters import mes_api_adapter
    mes_api_adapter.asyncio = _AsyncioNhanh()

    LUOT = [None]
    GOI = []

    def _rows():
        return [{"grDate": "2026-09-0%d" % (i + 1), "lineCode": "L%d" % (i + 1), "lineName": "Line %d" % (i + 1),
                 "machineCode": "M%d" % i, "processCode": "P%d" % i, "planQty": 100 * (i + 1),
                 "actualQty": 90 * (i + 1), "defectQty": i + 1, "qty": 10 * (i + 1), "quantity": 10 * (i + 1),
                 "material": {"code": "MAT-%d" % i, "name": "Vat tu %d" % i}} for i in range(3)]

    def _handler(req):
        path = req.url.path
        GOI.append(path)
        luot = LUOT[0]
        try:
            page = int(req.url.params.get("page") or 0)
        except ValueError:
            page = 0
        if luot == "ok":
            return httpx.Response(200, json={"data": {"content": _rows(), "totalPages": 1, "totalElements": 3}})
        if luot == "p2_404":
            if page >= 1:
                return httpx.Response(404, json={"statusCode": "not_found"})
            return httpx.Response(200, json={"data": {"content": _rows(), "totalPages": 2, "totalElements": 6}})
        if luot == "html200":
            return httpx.Response(200, text="<html><body>Gateway bao tri</body></html>",
                                  headers={"content-type": "text/html"})
        if luot in ("ConnectTimeout", "ConnectError"):
            raise getattr(httpx, luot)("b93bt gia lap %s" % luot, request=req)
        if luot == "q401":
            return httpx.Response(401, json={"statusCode": "unauthorized_invalid_token"})
        if luot == "q601":
            return httpx.Response(601, json={"statusCode": "unauthorized_missing_feature_code"})
        if luot == "h503_body_tok":
            return httpx.Response(503, text="upstream loi, url=%s access_token=%s" % (str(req.url), QTOK))
        m = re.match(r"h(\d+)$", luot or "")
        if m:
            return httpx.Response(int(m.group(1)), json={"statusCode": "loi_gia_%s" % m.group(1)})
        return httpx.Response(200, json={"data": {"content": [], "totalPages": 1}})

    _goc_client = httpx.AsyncClient

    def _client_gia(*a, **kw):
        kw.pop("transport", None)
        return _goc_client(*a, transport=httpx.MockTransport(_handler), **kw)

    httpx.AsyncClient = _client_gia

    class _Ctx:
        def __init__(self):
            self.luu = []

        async def get_or_create_conversation(self, **kw):
            return None

        async def save_message(self, **kw):
            self.luu.append({"role": kw.get("role"), "content": kw.get("content")})

        async def get_context(self, session_id):
            return {}

        async def update_context(self, *a, **kw):
            return None

        async def merge_context_with_request(self, session_id, request):
            return request

        async def extract_and_save_context(self, *a, **kw):
            return None

    async def _cam(*a, **k):
        raise RuntimeError("b93bt: khong duoc goi Groq")

    async def _intent(query):
        return {"intent": "statistic", "source": "b93bt"}

    async def _rong(**kw):
        return None

    async def _pt(**kw):
        return "nhan xet gia"

    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = _cam
    _fs, _PLANS = _lam_plans()  # import sau khi backend da len sys.path (fs tu import app)
    _fs.install(lambda q: _PLANS.get(q))  # after the Groq stub: it wraps chat_async
    tool_selector.ENABLED = True
    appmod.intent_parser.parse = _intent
    synthesis.generate_analysis = _pt
    ctxm = _Ctx()
    appmod.context_manager = ctxm
    history.record_exchange = _rong
    llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"

    # ---- tra_kho: lan 1 ky_mo -> chon lai cong cu API -> lan 2 loi MES (dung loi that cua adapter)
    TK = {"loi": None, "goi": 0}
    _goc_exec = appmod.planner.execute

    async def _exec_tk(req):
        TK["goi"] += 1
        if TK["goi"] == 1:
            raise TraKhoVeDuongCu("ghi chu ky mo", "open period note", "ky_mo")
        kieu = TK["loi"]
        if kieu == "ConnectError":
            raise httpx.ConnectError("b93bt tra_kho lan 2")
        if kieu == "401":
            from app.adapters.errors import MesAuthError
            raise MesAuthError("/productionOrder/search", "unauthorized_invalid_token", status=401)
        raise mes_gateway.loi_http(int(kieu), "http://mes-a.invalid/api/rest/v1/productionOrder/search")

    _ten_api = [str(t["name"]) for t in tool_selector.tools() if str(t["name"]).lower() != "tra_kho"][:1]

    async def _select(*a, **k):
        return {"kind": "data", "tool": _ten_api[0] if _ten_api else "?", "args": {}}

    client = TestClient(appmod.app, raise_server_exceptions=False)
    key = os.environ["API_KEYS"]
    kq = {}
    for ten, loai, loc, kich_ban, tok, cd in danh_sach_ca():
        if cd != che_do or (chon and ten not in chon):
            continue
        mes_gateway._mem_cache.clear()
        mes_gateway._flight_locks.clear()
        mes_gateway._semaphore = None
        oee_service._service = None
        ctxm.luu.clear()
        if che_do == "trakho":
            os.environ["TRA_KHO_CHAT"] = "1"
            appmod.planner.execute = _exec_tk
            tool_selector.select = _select
            TK["goi"] = 0
        luot_kq = []
        for luot in kich_ban:
            GOI.clear()
            if luot.startswith("trakho:"):
                TK["loi"] = luot.split(":", 1)[1]
                LUOT[0] = "ok"
            else:
                LUOT[0] = luot
            ctx = {"locale": loc, "factoryCode": "TMS"}
            if tok:
                ctx["mesToken"] = TOK
            r = goi_analyze(client, "/analyze", khong_token=not tok, json={"input": CAU[loai][loc], "context": ctx, "session_id": "b93bt-" + ten},
                            headers={"Authorization": "Bearer " + key})
            try:
                b = r.json()
            except Exception:  # noqa: BLE001
                b = {}
            luot_kq.append({"http": r.status_code, "raw": r.text, "error": b.get("error"),
                            "chat_text": b.get("chat_text") or "", "goi": list(GOI),
                            "count": ((b.get("planner_result") or {}).get("count")),
                            "luu": [x["content"] for x in ctxm.luu if x.get("role") == "assistant"],
                            "tk_goi": TK["goi"]})
            ctxm.luu.clear()
        if che_do == "trakho":
            appmod.planner.execute = _goc_exec
            os.environ.pop("TRA_KHO_CHAT", None)
        kq[ten] = luot_kq
    httpx.AsyncClient = _goc_client
    return kq


def _chay_probe_main():
    import contextlib
    import logging
    backend, che_do = sys.argv[2], sys.argv[3]
    chon = set(x for x in (sys.argv[4].split(",") if len(sys.argv) > 4 else []) if x)
    _log = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(_log):
        logging.basicConfig(stream=_log, level=logging.WARNING, force=True)
        out = probe(backend, chon, che_do)
    print(json.dumps({"kq": out, "log": _log.getvalue()[-400000:]}, ensure_ascii=False))


# =====================================================================================================  TEST
fails = total = 0
IM = [False]  # True: dem SAI nhung khong in (dung khi chay bo kiem tren ban dot bien)


def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        if not IM[0]:
            print("SAI ", name, ("| %s" % (info,))[:600] if info != "" else "")


def chay(backend, che_do, chon=None):
    args = [sys.executable, SELF, "--probe", backend, che_do] + ([",".join(chon)] if chon else [])
    r = subprocess.run(args, cwd=BACKEND, capture_output=True, text=True, timeout=1200)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:  # noqa: BLE001
        print("GHI CHU probe %s/%s loi: %s" % (backend, che_do, (r.stderr or "")[-1500:]))
        return {"kq": {}, "log": ""}


def chay_het(backend, chon=None):
    kq, log = {}, ""
    for cd in ("", "tokurl", "trakho"):
        ten_cd = [c[0] for c in danh_sach_ca() if c[5] == cd]
        if chon is not None:
            ten_cd = [t for t in ten_cd if t in chon]
            if not ten_cd:
                continue
        o = chay(backend, cd, ten_cd if chon is not None else None)
        kq.update(o.get("kq") or {})
        log += o.get("log") or ""
    return kq, log


DAU = {"vi": "MES chưa trả được dữ liệu", "en": "The MES did not return", "ko": "잠시 후 다시 시도해 주세요"}
KHAC = {"vi": ("The MES", "잠시"), "en": ("MES chưa", "잠시"), "ko": ("MES chưa", "The MES")}


def la_cau_b93(v, loc, ma):
    t = v.get("chat_text") or ""
    return (v.get("http") == 200 and v.get("error") == "mes_http_error" and DAU[loc] in t
            and not any(k in t for k in KHAC[loc]) and set(re.findall(r"\d+", t)) == {str(ma)}
            and v.get("luu") == [t])


def kiem(kq, log, goc_kq=None, ds=None):
    """Kiem tren ket qua probe. goc_kq: ket qua ban goc (chi dung cho ca html200). ds: tap ten ca (mac dinh: het)."""
    for ten, loai, loc, kich_ban, tok, cd in danh_sach_ca():
        if ds is not None and ten not in ds:
            continue
        lk = kq.get(ten) or []
        check("%s: du %d luot (duoc %d)" % (ten, len(kich_ban), len(lk)), len(lk) == len(kich_ban))
        if len(lk) != len(kich_ban):
            continue
        for i, v in enumerate(lk):
            raw = v.get("raw") or ""
            # html200: tu BAI 46 (B93c) cung phai HTTP 200, khong traceback nhu moi ca khac
            check("%s#%d: khong HTTP 500 (duoc %s)" % (ten, i, v.get("http")), v.get("http") == 200, raw[:200])
            check("%s#%d: khong Traceback trong body" % (ten, i), "traceback" not in raw.lower())
            check("%s#%d: khong lo token" % (ten, i), TOK not in raw and SVC not in raw and QTOK not in raw
                  and not any(QTOK in x or TOK in x for x in v.get("luu") or []))
        v = lk[-1]
        if ten.startswith("p2_404_sl"):
            # mes_api_adapter (B10f): trang sau loi -> giu trang da doc + ghi chu "chua day du", khong im lang
            v0 = lk[0]
            check("%s: goi 2 trang" % ten, len(v0["goi"]) >= 2, v0["goi"])
            check("%s: khong im lang - co ghi chu du lieu chua day du hoac cau B93 (duoc %s)" % (ten, v0["error"]),
                  v0["error"] == "mes_http_error" or "⚠️" in v0["raw"] or "chưa đầy đủ" in v0["raw"]
                  or "incomplete" in v0["raw"].lower(), v0["chat_text"][:300])
            check("%s: khong 'khong co du lieu' rong (count=%s)" % (ten, v0.get("count")),
                  v0["error"] == "mes_http_error" or (v0.get("count") or 0) > 0)
        elif ten.startswith("p2_404_oee"):
            check("%s: OEE trang 2 404 -> cau B93 loi 404 (duoc %s / %s)" % (ten, v["error"], v["chat_text"][:120]),
                  la_cau_b93(v, loc, 404))
            check("%s: da doc trang 2 truoc khi loi" % ten, any(True for _ in v["goi"]) and len(v["goi"]) >= 2,
                  v["goi"])
        elif ten == "cache_5xx_loi":
            # Loi chat luong goi /process-defect/search-v2 bang POST; gateway chi cache GET (docstring mes_gateway)
            # -> luot 2 goi lai MES, gap 500 -> phai la cau B93 (khong 500, khong rong)
            a, b = lk
            check("%s: luot 1 MES 200 khong loi (duoc %s)" % (ten, a["error"]), a["error"] is None, a["chat_text"][:200])
            # B105 (deliberate): the defect vehicle question now takes the defect-rate route (defect + production
            # steps). On prod 454866e8 that route answers turn 2 from turn 1 without any MES call (measured: goi []),
            # so either outcome is accepted, nothing in between: re-call MES -> the B93 500 sentence, or no call ->
            # exactly turn 1's answer with no error.
            _recall = "/process-defect/search-v2" in b["goi"]
            check("%s: luot 2 goi lai MES -> cau B93 loi 500, hoac khong goi -> y het luot 1 (goi %s, error %s)" % (
                ten, b["goi"], b["error"]),
                  la_cau_b93(b, "vi", 500) if _recall else
                  (b["goi"] == [] and b["error"] is None and b["chat_text"] == a["chat_text"]),
                  b["chat_text"][:200])
        elif ten.startswith("cache_5xx_"):
            a, b = lk
            check("%s: luot 1 MES 200 khong loi (duoc %s)" % (ten, a["error"]), a["error"] is None, a["chat_text"][:200])
            check("%s: luot 2 MES 500 nhung co cache -> khong goi MES (goi %s)" % (ten, b["goi"]), b["goi"] == [])
            check("%s: luot 2 khong loi, cau nhu luot 1" % ten,
                  b["error"] is None and b["chat_text"] == a["chat_text"], (b["error"], b["chat_text"][:200]))
        elif ten.startswith("5xx_roi_ok_"):
            a, b = lk
            check("%s: luot 1 MES 502 -> cau B93 loi 502 (duoc %s)" % (ten, a["error"]), la_cau_b93(a, "vi", 502),
                  a["chat_text"][:200])
            check("%s: luot 2 goi lai MES (loi khong vao cache)" % ten, len(b["goi"]) >= 1)
            check("%s: luot 2 MES 200 -> khong loi (duoc %s)" % (ten, b["error"]), b["error"] is None)
        elif ten.startswith(("h404_", "h504_")):
            ma = int(ten[1:4])
            check("%s: trang 1 MES %d -> cau B93 (loi %d) dung %s (duoc %s / %s)" % (
                ten, ma, ma, loc, v["error"], v["chat_text"][:150]), la_cau_b93(v, loc, ma))
        elif ten.startswith("h429_"):
            check("%s: 429 -> cau B93 (loi 429) dung %s (duoc %s / %s)" % (ten, loc, v["error"], v["chat_text"][:150]),
                  la_cau_b93(v, loc, 429))
        elif ten.startswith("html200_"):
            # S1T 22/10 (BAI 46 / B93c): truoc day ca nay GHIM hanh vi loi cu cua 553c4d3 (OEE/dung may HTTP 500,
            # san luong/loi "chua co du lieu") vi B93b chi lo 404/5xx. BAI 46 sua dung loi do: MES tra 200 nhung than
            # khong doc duoc -> mes_gateway.MesKhongDocDuoc -> duong B93 -> HTTP 200 + error mes_du_lieu_hong + cau
            # "MES da tra loi nhung du lieu ... khong doc duoc" (khong so, khong "loi 200", khong "chua co du lieu").
            # Ghim hanh vi MOI; ban goc chi con dung de tai hien loi cu.
            t = v["chat_text"]
            check("%s: 200 HTML -> HTTP 200 + error mes_du_lieu_hong (duoc %s / %s)" % (ten, v["http"], v["error"]),
                  v["http"] == 200 and v["error"] == "mes_du_lieu_hong", t[:150])
            check("%s: 200 HTML -> cau 'khong doc duoc', khong so, khong 'chua co du lieu'" % ten,
                  t.startswith("MES đã trả lời nhưng dữ liệu") and "không đọc được" in t and not re.search(r"\d", t)
                  and "Chưa có dữ liệu" not in t and "Không có lỗi" not in t, t[:150])
            check("%s: 200 HTML -> luu tin assistant = cau tra loi" % ten, v.get("luu") == [t], v.get("luu"))
            if goc_kq is not None:
                g = (goc_kq.get(ten) or [{}])[-1]
                check("%s: ban %s tai hien loi cu (HTTP 500 hoac khong error, 'chua co du lieu') (duoc %s / %s)" % (
                    ten, GOC, g.get("http"), g.get("error")),
                    g.get("http") == 500 or (g.get("http") == 200 and g.get("error") is None), (g.get("chat_text") or "")[:120])
        elif ten.startswith(("ct_", "ce_")):
            check("%s: loi mang that -> mes_unreachable (duoc %s)" % (ten, v["error"]), v["error"] == "mes_unreachable")
            check("%s: khong cau B93" % ten, DAU[loc] not in v["chat_text"])
        elif ten.startswith(("q401_", "q601_")):
            # 401 + token nguoi hoi = quyen cua nguoi hoi; 601 (thieu FeatureCode) = loi cau hinh Sun -> mes_unauthorized
            want = "no_permission" if (ten.endswith("_user") and ten.startswith("q401")) else "mes_unauthorized"
            if ten.endswith("_svc"):  # B111: khong token -> can dang nhap MES, khong toi MES
                want = "mes_login_required"
            check("%s: nhanh quyen %s (duoc %s / %s)" % (ten, want, v["error"], v["chat_text"][:120]),
                  v["error"] == want)
            check("%s: khong cau B93" % ten, "mes_http_error" not in v["raw"] and DAU["vi"] not in v["chat_text"])
        elif ten.startswith("tokurl_"):
            check("%s: 503 + base URL co token -> cau B93 loi 503 (duoc %s / %s)" % (ten, v["error"],
                                                                                   v["chat_text"][:150]),
                  la_cau_b93(v, loc, 503))
            check("%s: cau khong chua URL / access_token" % ten,
                  "access_token" not in v["chat_text"] and "invalid" not in v["chat_text"]
                  and "http" not in v["chat_text"])
        elif ten.startswith("trakho_"):
            check("%s: tra_kho chay planner 2 lan (duoc %s)" % (ten, v["tk_goi"]), v["tk_goi"] == 2)
            if "_ct_" in ten:
                check("%s: lan 2 ConnectError -> mes_unreachable (duoc %s)" % (ten, v["error"]),
                      v["error"] == "mes_unreachable")
            elif "_401_" in ten:
                check("%s: lan 2 401 -> no_permission (duoc %s)" % (ten, v["error"]), v["error"] == "no_permission")
            else:
                ma = int(ten.split("_")[1])
                check("%s: lan 2 HTTP %d -> cau B93, khong ve duong cu (duoc %s / %s)" % (ten, ma, v["error"],
                                                                                         v["chat_text"][:150]),
                      la_cau_b93(v, loc, ma))
    check("log khong lo token nguoi hoi / dich vu", TOK not in log and SVC not in log)
    _tb = [re.search(r"^(\w[\w.]*):", k, re.M) for k in log.split("Traceback (most recent call last):")[1:]]
    check("log: khong traceback HTTPStatusError / RuntimeError mes_upstream_non_200",
          "mes_upstream_non_200" not in log and not any(m and "HTTPStatusError" in m.group(1) for m in _tb),
          sorted({m.group(1) if m else "?" for m in _tb}))


def ban_goc(dich):
    g = subprocess.run(["git", "-C", os.path.dirname(BACKEND), "archive", GOC, "Backend"], capture_output=True,
                       timeout=120)
    if g.returncode != 0 or not g.stdout:
        return None
    with tarfile.open(fileobj=io.BytesIO(g.stdout)) as tf:
        tf.extractall(dich, filter="data")
    return os.path.join(dich, "Backend")


def kiem_loi_http(mod_gateway, nhan=""):
    """Kiem truc tiep ham dung chung: bo query, giu ma + method; cau loi khong chua token."""
    import httpx
    loi = 0
    for ma, method in ((404, "GET"), (429, "GET"), (503, "POST"), (599, "GET")):
        e = mod_gateway.loi_http(ma, "http://mes-a.invalid/api/x?access_token=%s&page=2" % QTOK, method)
        ok = (isinstance(e, httpx.HTTPStatusError) and e.response.status_code == ma and e.request.method == method
              and QTOK not in str(e.request.url) and QTOK not in str(e) and "?" not in str(e.request.url))
        if nhan == "":
            check("loi_http(%d,%s): HTTPStatusError, ma, method, URL bo query/token" % (ma, method), ok, str(e))
        loi += 0 if ok else 1
    return loi


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "--probe":
    _chay_probe_main()
    sys.exit(0)

if __name__ == "__main__":
    # ---------------------------------------------------------------- 0. ham dung chung
    sys.path.insert(0, BACKEND)
    os.environ.setdefault("REDIS_ENABLED", "false")
    from app.adapters import mes_gateway as _gw  # noqa: E402
    kiem_loi_http(_gw)

    # ---------------------------------------------------------------- 1. ban goc (cho html200 + tai hien)
    HTML = [c[0] for c in danh_sach_ca() if c[0].startswith("html200_")]
    TAI_HIEN = ["h429_sl_vi", "p2_404_oee_vi", "ce_oee"]
    tmp = tempfile.mkdtemp(prefix="b93bt_goc_")
    goc_kq = None
    try:
        goc = ban_goc(tmp)
        check("tao duoc ban %s (git archive)" % GOC, goc is not None)
        if goc:
            goc_kq, _ = chay_het(goc, set(HTML + TAI_HIEN))
            # tai hien: ban goc 429 san luong -> 500 (RuntimeError mes_upstream_non_200)
            g = (goc_kq.get("h429_sl_vi") or [{}])[-1]
            check("ban %s: h429_sl_vi -> HTTP 500 (tai hien loi)" % GOC, g.get("http") == 500, g.get("http"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # ---------------------------------------------------------------- 2. cay hien tai
    KQ, LOG = chay_het(BACKEND)
    check("probe tra du %d ca (duoc %d)" % (len(danh_sach_ca()), len(KQ)), len(KQ) == len(danh_sach_ca()))
    kiem(KQ, LOG, goc_kq)
    print("GHI CHU html200 (cay hien tai): %s" % {t: ((KQ.get(t) or [{}])[-1].get("error"),
                                                       ((KQ.get(t) or [{}])[-1].get("chat_text") or "")[:60])
                                                   for t in HTML})

    # ---------------------------------------------------------------- 3. dot bien (ban sao trong mkdtemp)
    A = "app/adapters/mes_api_adapter.py"
    O = "app/adapters/oee_service.py"
    OEE_RAISE = ('                raise mes_gateway.loi_http(resp.status_code, url, "GET", "MES %s tra ma %d" % '
                 '(path, resp.status_code))')
    DOT_BIEN = {
        "nuot 404 thanh []": (
            [(A, "                _raise_http(r, url, method)\n",
              "                if r.status_code == 404:\n                    return []\n"
              "                _raise_http(r, url, method)\n"),
             (O, OEE_RAISE, "                if resp.status_code == 404:\n                    break\n" + OEE_RAISE)],
            ["h404_sl_vi", "h404_loi_vi", "h404_oee_vi", "p2_404_oee_vi"], "404"),
        "5xx thanh ConnectError": (
            [(A, '    raise mes_gateway.loi_http(resp.status_code, url, method, "MES tra ma %d" % resp.status_code)',
              '    if resp.status_code >= 500:\n        raise httpx.ConnectError("MES tra %d" % resp.status_code)\n'
              '    raise mes_gateway.loi_http(resp.status_code, url, method, "MES tra ma %d" % resp.status_code)'),
             (O, OEE_RAISE, "                if resp.status_code >= 500:\n"
                            "                    raise mes_gateway.httpx.ConnectError('MES %s' % path)\n" + OEE_RAISE)],
            ["5xx_roi_ok_sl", "5xx_roi_ok_oee", "tokurl_sl_vi", "tokurl_dung_vi"], "5xx"),
        "bo _raise_if_auth truoc": (
            [(A, "                _raise_if_auth(r, url)\n                _raise_http(r, url, method)\n",
              "                _raise_http(r, url, method)\n")],
            ["q401_sl_user", "q601_sl_user", "q401_sl_svc", "q601_loi_svc"], "quyen"),
        "tra_kho nuot HTTPStatusError": (
            [("app/app.py", "except (httpx.TransportError, httpx.HTTPStatusError, HoiSauVeDuongCu,",
              "except (httpx.TransportError, HoiSauVeDuongCu,")],
            ["trakho_503_vi", "trakho_404_vi"], "trakho"),
    }
    for ten_db, (sua, chon, _nhom) in DOT_BIEN.items():
        d = tempfile.mkdtemp(prefix="b93bt_db_")
        try:
            ban = os.path.join(d, "Backend")
            shutil.copytree(BACKEND, ban, ignore=shutil.ignore_patterns("tests", ".env*", "__pycache__", "*.pyc"))
            ok = True
            for f, a, b in sua:
                p = os.path.join(ban, f)
                s = open(p, encoding="utf-8").read()
                ok = ok and s.count(a) == 1
                open(p, "w", encoding="utf-8").write(s.replace(a, b, 1))
            check("dot bien %r: chuoi goc co dung 1 lan" % ten_db, ok)
            kq_db, log_db = chay_het(ban, set(chon))
            # chay lai DUNG bo kiem tren cac ca da chon, chi dem so SAI (khong in, khong cong vao tong)
            _f0, _t0 = fails, total
            IM[0] = True
            try:
                kiem(kq_db, "", None, set(chon))
                do = fails - _f0
            finally:
                IM[0] = False
                fails, total = _f0, _t0
            check("dot bien %r bi bat (%d kiem do tren %d ca)" % (ten_db, do, len(chon)),
                  len(kq_db) == len(chon) and do > 0, sorted(kq_db))
            print("dot bien %r: %d kiem do tren %d ca" % (ten_db, do, len(chon)))
        finally:
            shutil.rmtree(d, ignore_errors=True)

    # dot bien loi_http giu query (kiem truc tiep ham dung chung tren ban sao)
    d = tempfile.mkdtemp(prefix="b93bt_db_")
    try:
        ban = os.path.join(d, "Backend")
        shutil.copytree(BACKEND, ban, ignore=shutil.ignore_patterns("tests", ".env*", "__pycache__", "*.pyc"))
        p = os.path.join(ban, "app/adapters/mes_gateway.py")
        s = open(p, encoding="utf-8").read()
        a = 'str(url).split("?", 1)[0]'
        check("dot bien 'loi_http giu query': chuoi goc 1 lan", s.count(a) == 1)
        open(p, "w", encoding="utf-8").write(s.replace(a, "str(url)"))
        code = ("import os,sys,json;os.environ['REDIS_ENABLED']='false';sys.path.insert(0,%r);"
                "from app.adapters import mes_gateway as g;"
                "e=g.loi_http(503,'http://mes-a.invalid/x?access_token=%s','GET');"
                "print(json.dumps(%r in str(e.request.url)))" % (ban, QTOK, QTOK))
        r = subprocess.run([sys.executable, "-c", code], cwd=d, capture_output=True, text=True, timeout=120)
        check("dot bien 'loi_http giu query' bi bat (URL loi chua token)", r.stdout.strip().endswith("true"),
              r.stderr[-500:])
    finally:
        shutil.rmtree(d, ignore_errors=True)

    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)
