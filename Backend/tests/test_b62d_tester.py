# -*- coding: utf-8 -*-
"""B62d tester S1T — cố phá nhãn token ở tầng dịch vụ.
A. 9 chỗ dịch vụ (hoi_sau x2, truy_vet x2, tra_kho, oee x2, defect, po) + dem_serial x 8 biến thể lỗi
   {401, 601, 601 featureCode, TokenHong, 403, status chuỗi '401', status None, 500}: raise đúng khi la_loi_token,
   còn lại giữ hành vi cũ (không raise MesAuthError).
B. /analyze với truy_vet và dem_serial ném lỗi, x {token người dùng, token dịch vụ}: HTTP 200, error_code đúng,
   không traceback, không lộ token.
C. /analyze đường thật sản lượng/OEE qua MES giả (httpx MockTransport) trả 401/601/403: không 500.
D. Chỗ phụ: lịch ca với lỗi mạng / 401 không ném, trả None; ghép OEE giữ bảng cũ, không thêm số.
0 Groq / 0 MES / 0 DB thật. Chạy: python tests/test_b62d_tester.py (từ Backend)."""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import contextlib
import io
import json
import logging
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))

SVC = "TOK-OK-b62dt-dich-vu-hop-le"
TOK_OK = "TOK-GIA-b62dt-hop-le"
CAM = ("TOK-GIA-b62dt", "TOK-OK-b62dt")

for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + ["MES_FACTORY_ROUTES",
                                                                              "MES_FACTORY_API_CODES",
                                                                              "MES_API_TOKEN"]:
    os.environ.pop(_k, None)
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC,
    "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false", "TRA_KHO_CHAT": "1",
    "API_KEYS": "khoa-api-sun-b62dt-khong-phai-mes", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b62dt:x@127.0.0.1:1/khong_co",
})
sys.path.insert(0, BACKEND)

fails = 0
total = 0
SAI = []


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        SAI.append(name)


def _b66():
    """Tái dùng harness test_b66 (thay mọi điểm ra ngoài, 0 MES) — cắt phần chạy."""
    p = os.path.join(HERE, "test_b66_dem_serial.py")
    src = open(p, encoding="utf-8").read()
    src = src[:src.index("# ---- du lieu chuan")]
    src = src.replace('sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")', "")
    ns = {"__name__": "fixture_b66", "__file__": p}
    exec(compile(src, "test_b66_dem_serial.py(fixture)", "exec"), ns)
    ns["TRONG"] = [ns["row"]("2026-10-19T12:04:00.000000Z"), ns["row"]("2026-10-19T12:30:00Z")]
    return ns


def _chay_chinh():
    import httpx
    from fastapi.testclient import TestClient

    nhat_ky = io.StringIO()
    h = logging.StreamHandler(nhat_ky)
    h.setLevel(logging.DEBUG)
    logging.getLogger().addHandler(h)
    logging.getLogger().setLevel(logging.DEBUG)
    out_buf, err_buf = io.StringIO(), io.StringIO()

    from app.adapters import (dem_serial_service as dss, dw_reader, errors, mes_api_adapter, mes_gateway, mes_token,
                              oee_service, supply_service, truy_vet_service as tvs)
    from app.adapters import hoi_sau_service, tra_kho_service
    from app import app as appmod
    from app import history
    from app.ai import groq_keys, llm_router, synthesis
    from app.planner import tool_selector as ts
    import _fake_selector as fs
    import _ticket as tk
    from app.usage import meter

    MesAuthError, TokenHong = errors.MesAuthError, mes_token.TokenHong

    # (nhãn, exception, là lỗi token?)
    def bien_the():
        return [
            ("401", MesAuthError("/x", "unauthorized_invalid_token", status=401), True),
            ("601", MesAuthError("/x", "token expired", status=601), True),
            ("601 featureCode", MesAuthError("/x", "unauthorized_missing_feature_code", status=601), True),
            ("TokenHong", TokenHong(), True),
            ("403", MesAuthError("/x", "forbidden", status=403), False),
            # B62e (S1 20/10): status chuoi "401" = so 401 -> la loi token (cung duong voi 401)
            ("status chuoi '401'", MesAuthError("/x", "unauthorized", status="401"), True),
            ("status None", MesAuthError("/x", "khong ro"), False),
            ("500", MesAuthError("/x", "server", status=500), False),
        ]

    class _Svc:
        def __init__(self, tok=True, dw=None, nem_tok=None, nem_dw=None):
            self.tok, self.dw, self.nem_tok, self.nem_dw = tok, dw, nem_tok, nem_dw

        async def _token_ok(self, routing, token, thang):
            if self.nem_tok:
                raise self.nem_tok
            return self.tok

        async def _dw_checked(self, plan, routing, thang, read, period):
            if self.nem_dw:
                raise self.nem_dw
            return self.dw

    goc_get, goc_enabled = supply_service.get_supply_service, dw_reader.enabled

    def dat_svc(svc):
        supply_service.get_supply_service = lambda: svc
        dw_reader.enabled = lambda: True

    def go_svc():
        supply_service.get_supply_service = goc_get
        dw_reader.enabled = goc_enabled

    def chay(coro):
        lp = asyncio.new_event_loop()
        try:
            # BAI 54 v4: khai bao la nguon token DUY NHAT (plan["auth"] khong con thang) -> goi thang tung cho nhan loi
            # token = KHAI nguoi hoi TOK_OK (moi ke hoach o day deu mang TOK_OK nhu yeu cau co token)
            from app.adapters import auth_plan as _ap
            with _ap.nguoi_hoi({"mes_token": TOK_OK}):
                return lp.run_until_complete(coro)
        finally:
            lp.close()

    def ket(fn):
        try:
            return "ok", chay(fn())
        except MesAuthError as e:
            return "raise", e
        except Exception as e:  # noqa: BLE001
            return "khac", e

    def plan_hs():
        return {"filters": {"factoryCode": "TMS", "chiSo": "loi", "lineCode": "LINE1",
                            "from": "2026-08-01", "to": "2026-08-02"},
                "auth": {"mes_token": TOK_OK}, "locale": "vi"}

    def plan_tv():
        return {"filters": {"factoryCode": "TMS"}, "args": {"chieu": "nguoc", "ten": "label_no", "ma": "ABC123"},
                "auth": {"mes_token": TOK_OK}, "locale": "vi"}

    def plan_tk():
        return {"filters": {"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-02"},
                "auth": {"mes_token": TOK_OK}, "locale": "vi", "sql": "select 1"}

    def plan_oee():
        return {"filters": {"factoryCode": "TMS"}, "auth": {"mes_token": TOK_OK}}

    def ep(tid):
        return ({"template_id": tid, "action": "statistic", "group_by": ["line"],
                 "filters": {"factoryCode": "TMS"}, "auth": {"mes_token": TOK_OK}},
                {"from": "2026-08-01", "to": "2026-08-02"})

    with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
        adapter = mes_api_adapter.ApiDataAdapter()
        oee = oee_service.get_oee_service()

        def c_hs1(x): dat_svc(_Svc(nem_tok=x)); return ket(lambda: hoi_sau_service.chay(plan_hs()))
        def c_hs2(x): dat_svc(_Svc(nem_dw=x)); return ket(lambda: hoi_sau_service.chay(plan_hs()))
        def c_tv1(x): dat_svc(_Svc(nem_tok=x)); return ket(lambda: tvs.chay(plan_tv()))
        def c_tv2(x): dat_svc(_Svc(nem_dw=x)); return ket(lambda: tvs.chay(plan_tv()))
        def c_tk(x): dat_svc(_Svc(nem_tok=x)); return ket(lambda: tra_kho_service.chay(plan_tk()))

        def c_oee1(x):
            dat_svc(_Svc(nem_dw=x))
            return ket(lambda: oee._load_dw(plan_oee(), "TMS", "2026-08-01", "2026-08-02", "loss_machine", ["line"]))

        def c_oee2(x):
            dat_svc(_Svc(nem_dw=x))
            return ket(lambda: oee._load_dw_oee(plan_oee(), "TMS", "2026-08-01", "2026-08-02", ["line"]))

        def c_def(x):
            dat_svc(_Svc(nem_dw=x))
            p, f = ep("quality.process_defect.raw")
            return ket(lambda: adapter._defect_from_dw(p, f))

        def c_po(x):
            dat_svc(_Svc(nem_dw=x))
            p, f = ep("prod.stat.line")
            return ket(lambda: adapter._po_from_dw(p, f))

        def c_ds(x):
            ns = _b66()
            e = ns["Env"](ns["TRONG"], find=ns["tw"](), loi=x)
            try:
                return "ok", e.run()
            except MesAuthError as z:
                return "raise", z
            except Exception as z:  # noqa: BLE001
                return "khac", z

        CHO = [("hs1", c_hs1), ("hs2", c_hs2), ("tv1", c_tv1), ("tv2", c_tv2), ("tk", c_tk), ("oee1", c_oee1),
               ("oee2", c_oee2), ("def", c_def), ("po", c_po), ("ds", c_ds)]
        # ---------------- A
        for ten, fn in CHO:
            for nhan, exc, la_tok in bien_the():
                kq = fn(exc)
                go_svc()
                if nhan == "TokenHong":
                    # BAI 54 v5 (S2 muc 1 + R4): TokenHong chi sinh tu khai bao hong = loi khai bao, KHONG phai "token
                    # MES het han" -> noi len o moi cho (ke ca 4 cho duong kho co lui API), khong doi thanh None/API.
                    check("A %s TokenHong phai noi len (duoc %s %s)" % (ten, kq[0], type(kq[1]).__name__),
                          isinstance(kq[1], TokenHong))
                elif la_tok and ten in ("oee1", "oee2", "def", "po"):
                    # B62d2: 4 cho nay kiem token cho DUONG KHO va co duong lui API (luat B09d) -> None, khong raise;
                    # nhan token_het_han do API gan khi API cung nhan 401 (xem ca B2 trong test_b62d_nhan_token).
                    check("A %s %s phai lui API (None), khong raise (duoc %s %s)" % (ten, nhan, kq[0], type(kq[1]).__name__),
                          kq == ("ok", None))
                elif la_tok:
                    check("A %s %s phai raise MesAuthError (duoc %s %s)" % (ten, nhan, kq[0], type(kq[1]).__name__),
                          kq[0] == "raise")
                else:
                    check("A %s %s KHONG duoc raise MesAuthError ra ngoai (duoc %s %s)" % (ten, nhan, kq[0],
                                                                                        type(kq[1]).__name__),
                          kq[0] != "raise")
            # token hong khong bi nuot thanh "kho loi" ca khi detail la chuoi la
        # biên: TokenHong tự mang status? hoặc la_loi_token với đối tượng không có .status
        check("A la_loi_token(None)/object khong status = False",
              not errors.la_loi_token(None) and not errors.la_loi_token(object()))
        check("A la_loi_token status True/bool khong dung 401",
              not errors.la_loi_token(type("E", (), {"status": True})()) and
              not errors.la_loi_token(type("E", (), {"status": 0})()))
        check("A la_loi_cau_hinh detail None/rong = False",
              not errors.la_loi_cau_hinh(MesAuthError("/x", None, status=601))
              and not errors.la_loi_cau_hinh(MesAuthError("/x", "", status=601)))

        # ---------------- B
        LUU = []

        class _Ctx:
            async def get_or_create_conversation(self, **kw):
                return None

            async def save_message(self, **kw):
                LUU.append((kw.get("role"), kw.get("content")))

            async def get_context(self, session_id):
                return {}

            async def update_context(self, *a, **kw):
                return None

            async def merge_context_with_request(self, session_id, request):
                return request

            async def extract_and_save_context(self, *a, **kw):
                return None

        async def _cam(*a, **k):
            if a and fs.is_selector_call(a[0]):
                print("UNPLANNED selector question: %r" % fs.question_of(a[0]), file=sys.stderr)
            raise RuntimeError("b62dt: khong duoc goi Groq")

        async def _intent(query):
            return {"intent": "statistic", "source": "b62dt"}

        async def _rong(**kw):
            return None

        async def _pt(**kw):
            return "nhan xet gia"

        groq_keys.has_keys = lambda: True
        groq_keys.chat_async = _cam

        # 1B gate F: the plan a correct LLM returns per question. Block B: label trace / serial count (the services read
        # code and hours from the question). Block C / C2: a data question over an absolute date range (verbatim words
        # copied from the question; the trailing "ddd" is only a cache buster).
        def _range(tu, den):
            return tk.range_(tu, den)

        _R_OCT, _R_JUL = _range("01/10/2026", "05/10/2026"), _range("01/07/2026", "31/07/2026")
        _C_PLANS = (("sản lượng theo line TMS ", "san_luong", _R_OCT), ("OEE theo line TMS ", "oee", _R_OCT),
                    ("lỗi theo line TMS từ 01/10", "loi", _R_OCT), ("thời gian dừng máy theo line TMS ", "dung_may", _R_OCT),
                    ("lỗi theo line TMS từ 01/07", "loi", _R_JUL))

        # E158: phieu dung dang prod thay ke hoach legacy cua _mig_plan (chi_so mac dinh theo cong cu
        # nhu _mig_plan.DEFAULT_METRIC cu).
        _CS_MAC_DINH = {"san_luong": ["actual_production_qty"], "loi": ["defect_count"],
                        "oee": ["oee"], "dung_may": ["loss_minutes"]}

        def _plan_for(q):
            if q == "truy vết nhãn SP1":
                return tk.ticket("truy_vet", objects=[{"loai": "nhan", "nguyen_van": "SP1"}])
            if q.startswith("máy airleak test 1 từ lúc 19h04"):
                return tk.ticket("dem_serial", metrics=["so_serial"],
                                objects=[{"loai": "may", "nguyen_van": "airleak test 1"}])
            for prefix, tool, per in _C_PLANS:
                if q.startswith(prefix):
                    return tk.ticket(tool, metrics=_CS_MAC_DINH.get(tool, []), factory="TMS", tf=per,
                                    group_by=["line"])
            return None

        fs.install(_plan_for)
        appmod.intent_parser.parse = _intent
        synthesis.generate_analysis = _pt
        appmod.context_manager = _Ctx()
        history.record_exchange = _rong
        llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
        ts.ENABLED = True
        _kcc = ts.khoa_cong_cu_da_co  # B66-noi: tools.yaml chua co dem_serial -> va de toi nhanh dem_serial
        ts.khoa_cong_cu_da_co = lambda: set(_kcc()) | {"dem_serial", "khung_gio"}

        FINISH = []
        _fin_goc = meter.finish_request

        def _fin(**fields):
            FINISH.append(dict(fields))
            return _fin_goc(**fields)

        meter.finish_request = _fin
        client = TestClient(appmod.app, raise_server_exceptions=False)
        KEY = os.environ["API_KEYS"]
        RESP, SEQ, NEM = [], [0], [None]

        async def _nem(*a, **k):
            raise NEM[0]

        tvs_goc, dss_goc = tvs.chay, dss.chay
        tvs.chay, dss.chay = _nem, _nem

        def hoi(cau, tok, exc, loc="vi"):
            FINISH.clear()
            LUU.clear()
            NEM[0] = exc
            SEQ[0] += 1
            ctx = {"locale": loc, "factoryCode": "TMS", "session_id": "b62dt-%d" % SEQ[0]}
            if tok:
                ctx["mesToken"] = tok
            r = goi_analyze(client, "/analyze", khong_token=not tok, json={"input": cau, "context": ctx},
                            headers={"Authorization": "Bearer " + KEY})
            RESP.append(r.text)
            try:
                return r.status_code, r.json()
            except Exception:
                return r.status_code, {}

        def codes():
            return [f.get("error_code") for f in FINISH]

        CAU = {"tv": "truy vết nhãn SP1",
               "ds": "máy airleak test 1 từ lúc 19h04 đến 20h04 có bao nhiêu số serial lên hệ thống"}
        # ky vong theo (la_tok, featureCode, TokenHong)
        for k, cau in CAU.items():
            for loc in ("vi", "en"):
                for nhan, exc, la_tok in bien_the():
                    cfg = "featureCode" in nhan
                    # token nguoi dung
                    if cfg:
                        kv_u = "mes_unauthorized"
                    elif nhan == "TokenHong":
                        kv_u = "no_permission:token_hong"
                    elif la_tok:
                        kv_u = "no_permission:token_het_han"
                    else:
                        kv_u = "no_permission"
                    st, b = hoi(cau, TOK_OK, exc, loc)
                    check("B %s/%s user %s -> %s HTTP 200 (duoc %s %s)" % (k, loc, nhan, kv_u, st, codes()),
                          st == 200 and codes() == [kv_u])
                    check("B %s/%s user %s body co chat_text, khong traceback/error_ly_do" % (k, loc, nhan),
                          bool(b.get("chat_text")) and "Traceback" not in RESP[-1] and "error_ly_do" not in RESP[-1])
                    check("B %s/%s user %s da luu 1 tin tro ly" % (k, loc, nhan),
                          [r for r, _ in LUU].count("assistant") >= 1)
                    # B111 (doi ky vong): khong mesToken -> het che do dich vu -> mes_login_required, khong 500
                    # (truoc: token dich vu -> mes_unauthorized khong nhan)
                    st, b = hoi(cau, None, exc, loc)
                    check("B %s/%s khong token %s -> mes_login_required, khong 500 (duoc %s %s)" % (
                        k, loc, nhan, st, codes()), st == 200 and codes() == ["mes_login_required"])
        tvs.chay, dss.chay = tvs_goc, dss_goc

        # ---------------- C: duong that qua MES gia
        STATUS, BODY, CAP = [200], [{"code": "unauthorized_invalid_token", "message": "gia"}], []

        async def _handler(req):
            CAP.append(req.url.path)
            if STATUS[0] != 200:
                return httpx.Response(STATUS[0], json=BODY[0])
            return httpx.Response(200, json={"data": {"content": [], "totalPages": 1, "totalElements": 0}})

        _goc_ac = httpx.AsyncClient

        def _client_gia(*a, **kw):
            kw.pop("transport", None)
            return _goc_ac(*a, transport=httpx.MockTransport(_handler), **kw)

        httpx.AsyncClient = _client_gia
        # 1B gate F: blocks C / C2 keep the selector ON (one brain): the data question is understood by the faked selector
        # call and then runs the real planner / adapters against the mock MES (the old switch-off ran the removed path)
        CAU_C = [("san luong", "sản lượng theo line TMS từ 01/10/2026 đến 05/10/2026"),
                 ("OEE", "OEE theo line TMS từ 01/10/2026 đến 05/10/2026"),
                 ("loi", "lỗi theo line TMS từ 01/10/2026 đến 05/10/2026"),
                 ("dung may", "thời gian dừng máy theo line TMS từ 01/10/2026 đến 05/10/2026")]
        for ten, cau in CAU_C:
            for st_mes, kv in ((401, "no_permission:token_het_han"), (601, "no_permission:token_het_han"),
                               (403, "no_permission")):
                for tok in (TOK_OK, None):
                    mes_gateway._mem_cache.clear()
                    mes_gateway._flight_locks.clear()
                    mes_gateway._semaphore = None
                    supply_service._token_cache.clear()
                    FINISH.clear()
                    STATUS[0] = st_mes
                    SEQ[0] += 1
                    ctx = {"locale": "vi", "factoryCode": "TMS"}
                    if tok:
                        ctx["mesToken"] = tok
                    try:
                        r = goi_analyze(client, "/analyze", khong_token=not tok, json={"input": cau + " " + "d" * SEQ[0], "context": ctx},
                                        headers={"Authorization": "Bearer " + KEY})
                    finally:
                        STATUS[0] = 200
                    RESP.append(r.text)
                    cd = codes()
                    mong = kv if tok else "mes_login_required"  # B111: khong token -> can dang nhap
                    if not tok:
                        check("C %s MES %s khong token -> 0 luot MES (B111) (%d luot)" % (ten, st_mes, len(CAP)), not CAP)
                    check("C %s MES %s %s -> HTTP != 500, khong traceback (duoc %s)" % (
                        ten, st_mes, "user" if tok else "dich vu", r.status_code),
                        r.status_code != 500 and "Traceback" not in r.text)
                    if r.status_code == 200 and CAP:
                        check("C %s MES %s %s -> %s (duoc %s)" % (ten, st_mes, "user" if tok else "dich vu", mong, cd),
                              cd == [mong])
                    CAP.clear()
        # ---------------- C2 (B62d2): kiem token DUONG KHO bi 601 -> lui API; API tra 401 voi token nguoi dung
        # -> nhan token_het_han (khong nem tu cho kiem kho, khong thanh "kho loi"). Thang 7 da qua, kho bat gia.
        for st_api, kv in ((401, "no_permission:token_het_han"), (403, "no_permission")):
            mes_gateway._mem_cache.clear()
            mes_gateway._flight_locks.clear()
            mes_gateway._semaphore = None
            supply_service._token_cache.clear()
            FINISH.clear()
            CAP.clear()
            STATUS[0] = st_api
            SEQ[0] += 1
            dat_svc(_Svc(nem_dw=MesAuthError("/stock-closing-report/search", "601", status=601)))
            try:
                r = goi_analyze(client, "/analyze", json={"input": "lỗi theo line TMS từ 01/07/2026 đến 31/07/2026 " + "d" * SEQ[0],
                                                  "context": {"locale": "vi", "factoryCode": "TMS", "mesToken": TOK_OK}},
                                headers={"Authorization": "Bearer " + KEY})
            finally:
                STATUS[0] = 200
                go_svc()
            RESP.append(r.text)
            check("C2 kho kiem token 601 -> lui API, API %s -> %s (HTTP %s, ma %s, API duoc goi %s lan)" % (
                st_api, kv, r.status_code, codes(), len(CAP)),
                r.status_code == 200 and codes() == [kv] and len(CAP) >= 1)
            CAP.clear()
        httpx.AsyncClient = _goc_ac

        # ---------------- D: cho phu
        for nhan, exc in (("TransportError", httpx.ConnectError("x")),
                          ("401", MesAuthError("/x", "u", status=401)), ("TokenHong", TokenHong())):
            async def _fa(*a, **k):
                raise exc

            sv = oee._fetch_all
            oee._fetch_all = _fa
            try:
                r = chay(oee.lich_hom_nay("TMS", "2026-10-19", token=TOK_OK))
            except Exception as e:  # noqa: BLE001
                r = e
            finally:
                oee._fetch_all = sv
            if nhan == "TokenHong":  # BAI 54 v5: loi khai bao noi len, khong doi thanh "khong co lich"
                check("D lich ca TokenHong -> noi len (duoc %r)" % str(r)[:40], isinstance(r, TokenHong))
                continue
            check("D lich ca %s -> None, khong nem (duoc %r)" % (nhan, str(r)[:40]), r is None)
        from app.planner.planner import Planner
        pl = Planner.__new__(Planner)
        for nhan, exc, la_tok in bien_the():
            class _O:
                async def execute(self, plan):
                    raise exc

            sv = oee_service.get_oee_service
            oee_service.get_oee_service = lambda: _O()
            bang = {"data": [{"lineCode": "L1", "actualQty": 5}]}
            e_ = {"entity": "production", "filters": {"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-02"}}
            try:
                r = chay(pl._attach_real_oee(dict(bang), e_))
            except Exception as e:  # noqa: BLE001
                r = e
            finally:
                oee_service.get_oee_service = sv
            if nhan == "TokenHong":  # BAI 54 v5 R4: except Exception quanh luot MES de LOI_KHAI_BAO noi len truoc
                check("D ghep OEE TokenHong -> noi len (duoc %r)" % str(r)[:50], isinstance(r, TokenHong))
                continue
            check("D ghep OEE %s -> giu bang cu, khong them cot OEE (duoc %r)" % (nhan, str(r)[:50]),
                  isinstance(r, dict) and r.get("data") == bang["data"])

    log_all = nhat_ky.getvalue() + out_buf.getvalue() + err_buf.getvalue()
    body_all = "\n".join(RESP) + "\n".join(c for _, c in LUU if c)
    for t in CAM:
        check("E khong lo '%s' trong log" % t, t not in log_all)
        check("E khong lo '%s' trong body/messages" % t, t not in body_all)
    check("E log khong co Traceback chua token", not re.search(r"Traceback[\s\S]{0,400}TOK-", log_all))


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    _chay_chinh()
    for t in SAI:
        print("SAI %s" % t)
    print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
    sys.exit(1 if fails else 0)
