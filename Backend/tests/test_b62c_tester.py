# -*- coding: utf-8 -*-
"""B62c tester S1T - ca pha: chu ky MesAuthError, status la/chuoi, token rong/dich vu, locale, files/mes, ro ri token.
Khong Groq / MES / DB that. Chay: python tests/test_b62c_tester.py (tu Backend)."""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import re
import shutil
import subprocess
import tempfile
import copy
import pickle
import sys
import os
import logging
import contextlib
import io
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))

SVC = "TOK-OK-b62c-dich-vu-hop-le"
TOK_OK = "TOK-GIA-b62c-hop-le"
TOK_HONG = "TOK-GIA-b62c hong-nguoi-dung"   # khoang trang o giua -> hong, van la ASCII nen di duoc qua header
CAM = ("TOK-GIA-b62c", "TOK-OK-b62c")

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
    "API_KEYS": "khoa-api-sun-b62c-khong-phai-mes", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b62c:x@127.0.0.1:1/khong_co",
})
sys.path.insert(0, BACKEND)

fails = 0
total = 0
SAI = []


def check(name, cond, muc=None):
    """muc = chu cai nhom (a..j) de dot bien biet ca nao do."""
    global fails, total
    total += 1
    if not cond:
        fails += 1
        SAI.append((muc or name.split()[0], name))


def _chay_chinh():
    import httpx
    from fastapi.testclient import TestClient

    CAP = []
    STATUS = [200]
    BODY = [{"code": "unauthorized_invalid_token", "message": "gia b62c"}]

    async def _handler(req):
        CAP.append({"path": req.url.path, "auth": req.headers.get("authorization")})
        if req.url.path.endswith("/file-storage/static/download"):
            if STATUS[0] != 200:
                return httpx.Response(STATUS[0], json=BODY[0])
            return httpx.Response(200, content=b"%PDF-gia", headers={"content-type": "application/pdf"})
        if STATUS[0] != 200:
            return httpx.Response(STATUS[0], json=BODY[0])
        return httpx.Response(200, json={"data": {"content": [], "totalPages": 1, "totalElements": 0}})

    _goc = httpx.AsyncClient

    def _client_gia(*a, **kw):
        kw.pop("transport", None)
        return _goc(*a, transport=httpx.MockTransport(_handler), **kw)

    httpx.AsyncClient = _client_gia

    nhat_ky = io.StringIO()
    h = logging.StreamHandler(nhat_ky)
    h.setLevel(logging.DEBUG)
    logging.getLogger().addHandler(h)
    logging.getLogger().setLevel(logging.DEBUG)
    out_buf, err_buf = io.StringIO(), io.StringIO()

    from app.adapters import errors, mes_api_adapter, mes_gateway, oee_service, supply_service, wh_service
    from app import app as appmod
    from app import history
    from app.ai import groq_keys, llm_router, synthesis
    from app.planner import tool_selector as ts
    import _fake_selector as fs  # 1B gate F
    import _mig_plan as mp  # 1B gate F
    from app.usage import meter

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
        raise RuntimeError("b62c: khong duoc goi Groq")

    async def _intent(query):
        return {"intent": "statistic", "source": "b62c"}

    async def _rong(**kw):
        return None

    async def _pt(**kw):
        return "nhan xet gia"

    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = _cam
    appmod.intent_parser.parse = _intent
    synthesis.generate_analysis = _pt
    appmod.context_manager = _Ctx()
    history.record_exchange = _rong
    llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"

    FINISH = []
    _fin_goc = meter.finish_request

    def _fin(**fields):
        FINISH.append(dict(fields))
        return _fin_goc(**fields)

    meter.finish_request = _fin
    client = TestClient(appmod.app, raise_server_exceptions=False)
    KEY = os.environ["API_KEYS"]
    CAU = "sản lượng theo line TMS từ 01/10/2026 đến 05/10/2026"

    def _range(tu, den):
        return {"kieu": "khoang", "nguyen_van": "từ %s đến %s" % (tu, den),
                "tu": fs.named(tu, day=tu), "den": fs.named(den, day=den)}

    _PLAN = mp.plan("san_luong", "TMS", _range("01/10/2026", "05/10/2026"), gb="line", nm="TMS")

    def _selector_reply(q):  # moi cau hoi deu la CAU + hau to (" d"*n, " gd", " ab", " cd", " L"+"q"*n)
        if q == CAU or q.startswith(CAU + " "):
            return _PLAN
        return None

    fs.install(_selector_reply)  # 1B gate F (E158): phieu selector; LLM khac van _cam (nem loi)
    ts.ENABLED = True
    RESP = []
    SEQ = [0]

    def _reset():
        mes_gateway._mem_cache.clear()
        mes_gateway._flight_locks.clear()
        mes_gateway._semaphore = None
        supply_service._token_cache.clear()
        CAP.clear()
        LUU.clear()
        FINISH.clear()

    def _hoi(tok, st, body=None, hau=None, lap=False):
        _reset() if not lap else (CAP.clear(), LUU.clear(), FINISH.clear())
        STATUS[0] = st
        BODY[0] = body or {"code": "unauthorized_invalid_token", "message": "gia b62c"}
        if hau is None:
            SEQ[0] += 1
            hau = " " + "d" * SEQ[0]
        ctx = {"locale": "vi", "factoryCode": "TMS"}
        if tok:
            ctx["mesToken"] = tok
        try:
            r = goi_analyze(client, "/analyze", khong_token=not tok, json={"input": CAU + hau, "context": ctx},
                            headers={"Authorization": "Bearer " + KEY})
        finally:
            STATUS[0] = 200
        RESP.append(r.text)
        try:
            return r.json()
        except Exception:
            return {"_http": r.status_code}

    def _codes():
        return [f.get("error_code") for f in FINISH]

    with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):

        import copy as _copy
        TOKA = "TOK-GIA-b62c-nguoi-A-hop-le"
        # --- chu ky MesAuthError (positional / status la)
        E = errors.MesAuthError
        e1, e2, e3 = E("/x"), E("/x", "d"), E("/x", "d", 401)
        check("t1 chu ky positional 1/2/3 doi so (%s %s %s)" % (e1.status, e2.status, e3.status),
              (e1.status, e2.status, e3.status) == (None, None, 401) and e1.detail == "unauthorized", "t1")
        check("t1 copy.copy / pickle giu status", _copy.copy(e3).status == 401 and pickle.loads(pickle.dumps(e3)).endpoint is not None, "t1")
        mt_mod = __import__("app.adapters.mes_token", fromlist=["x"])
        th = mt_mod.TokenHong("tok")
        check("t1 TokenHong la MesAuthError, status None, detail token_hong", isinstance(th, E) and th.status is None
              and th.detail == "token_hong", "t1")

        # --- status la: 0/None khong phai het han. B62e (S1 20/10): status chuoi "401" = so 401 -> het han.
        class _Gia(E):
            pass
        for nhan, st, mong in (("chuoi '401'", "401", ["no_permission:token_het_han"]), ("0", 0, ["no_permission"]),
                               ("403 int", 403, ["no_permission"]), ("600", 600, ["no_permission"]),
                               ("601 int", 601, ["no_permission:token_het_han"])):
            # B93d: loi quyen nay dung o MOT cho (mes_gateway.loi_quyen, ten MesAuthError cua mes_gateway, them kw
            # cau_hinh) -> moc phai thay ca o mes_gateway va nhan **kw; giu 4 adapter cho duong cu (vd supply token check).
            _ms = [mes_gateway, mes_api_adapter, oee_service, wh_service, supply_service]
            _cu = [m.MesAuthError for m in _ms]
            for m in _ms:
                m.MesAuthError = (lambda s: (lambda ep, d="", status=None, **kw: errors.MesAuthError(ep, d, s, **kw)))(st)
            try:
                # HF-B1: a wire 401 to the user token now ends the turn as token_het_han whatever the exception carries;
                # wire 403 keeps this case about mapping the exception's status
                b = _hoi(TOK_OK, 403)
            finally:
                for m, c in zip(_ms, _cu):
                    m.MesAuthError = c
            check("t2 status %s -> %s (duoc %s)" % (nhan, mong, _codes()), _codes() == mong, "t2")

        # --- token rong / chi khoang trang -> KHONG co token nguoi dung. B111 (doi ky vong, chu SP 25/10): het che do
        # dich vu tren luot hoi -> mes_login_required, 0 luot MES (truoc: token dich vu -> 401 -> mes_unauthorized)
        for nhan, tk in (("rong", ""), ("khoang trang", "   "), ("None", None)):
            b = _hoi(tk, 401)
            check("t3 token %s -> mes_login_required, 0 luot MES, khong het_han (duoc %s, %d luot)" % (nhan, _codes(), len(CAP)),
                  _codes() == ["mes_login_required"] and b.get("error") == "mes_login_required" and not CAP, "t3")
        b = _hoi("Bearer " + TOK_OK, 401)
        check("t3 'Bearer <tok>' 401 -> het_han (duoc %s)" % _codes(), _codes() == ["no_permission:token_het_han"], "t3")
        b = _hoi(TOK_HONG, 401)
        check("t3 token hong (khoang trang giua) -> no_permission:token_hong, KHONG het_han (duoc %s)" % _codes(),
              _codes() == ["no_permission:token_hong"], "t3")

        # --- locale khac: error_code khong phu thuoc locale
        for loc in ("en", "ko", "zz", ""):
            _reset()
            STATUS[0] = 401
            SEQ[0] += 1
            try:
                r = goi_analyze(client, "/analyze", json={"input": CAU + " L" + "q" * SEQ[0],
                                "context": {"locale": loc, "factoryCode": "TMS", "mesToken": TOK_OK}},
                                headers={"Authorization": "Bearer " + KEY})
            finally:
                STATUS[0] = 200
            RESP.append(r.text)
            check("t4 locale %r 401 -> het_han, HTTP 200, error no_permission (duoc %s, %s)" % (loc, _codes(), r.status_code),
                  _codes() == ["no_permission:token_het_han"] and r.status_code == 200
                  and r.json().get("error") == "no_permission" and "error_ly_do" not in r.text, "t4")

        # --- body 401 khong phai JSON / chuoi tieng Han / rong
        for nhan, body in (("mang", [1, 2]), ("han", {"message": "토큰 만료"}), ("rong", {}), ("chuoi", "het han")):
            b = _hoi(TOK_OK, 401, body=body)
            check("t5 body 401 %s -> het_han (duoc %s)" % (nhan, _codes()),
                  _codes() == ["no_permission:token_het_han"] and b.get("error") == "no_permission", "t5")
        # 601 voi detail chua FeatureCode viet hoa/khac kieu van la cau hinh
        for dt in ("UNAUTHORIZED_MISSING_FEATURE_CODE", "FeatureCode sai"):
            b = _hoi(TOK_OK, 601, body={"code": dt})
            check("t5 601 detail %r -> mes_unauthorized (duoc %s)" % (dt, _codes()), _codes() == ["mes_unauthorized"], "t5")

        # --- chuoi hai token khac nhau cung cau: A het han roi B hop le (cache khong nhiem nhan)
        b = _hoi(TOKA, 401, hau=" ab")
        check("t6 A het han", _codes() == ["no_permission:token_het_han"], "t6")
        b = _hoi(TOK_OK, 200, hau=" ab")
        check("t6 B hop le cung cau -> khong error, error_code khong het_han (duoc %s, error=%s)" % (_codes(), b.get("error")),
              not b.get("error") and all("het_han" not in str(c) for c in _codes()), "t6")
        # B111 (doi ky vong): khong token cung cau sau A/B -> mes_login_required, 0 luot MES (khong muon token A/B, khong
        # cache cua A/B; truoc: token dich vu -> mes_unauthorized)
        b = _hoi(None, 401, hau=" ab")
        check("t6 khong token cung cau -> mes_login_required, 0 luot (duoc %s, %d luot)" % (_codes(), len(CAP)),
              _codes() == ["mes_login_required"] and not CAP, "t6")
        b = _hoi(None, 601, hau=" cd")
        check("t6 khong token + 601 -> mes_login_required, 0 luot (duoc %s, %d luot)" % (_codes(), len(CAP)),
              _codes() == ["mes_login_required"] and not CAP, "t6")

        # --- /files/mes
        def _file(st, hdr_toks=(), pth="uploads/a/b.pdf", fac="TMS"):
            nhat_ky.seek(0, 2)
            mark = nhat_ky.tell()
            STATUS[0] = st
            hd = [("Authorization", "Bearer " + KEY)] + [("X-Mes-Token", t) for t in hdr_toks]
            try:
                r = client.get("/files/mes", params={"factory": fac, "path": pth}, headers=hd)
            finally:
                STATUS[0] = 200
            RESP.append(r.text)
            return r, nhat_ky.getvalue()[mark:]

        r, lg = _file(401, (TOK_OK, TOKA))
        check("t7 hai header hop le + 401 -> het_han, token khong vao log", r.status_code == 403
              and "ly_do=token_het_han status=401" in lg and TOK_OK not in lg and TOKA not in lg, "t7")
        CAP.clear()
        r, lg = _file(401, ("", "  "))
        # B111 (doi ky vong): header rong -> 401 can dang nhap, 0 luot MES (truoc: token dich vu -> 403)
        check("t7 header rong -> 401 can dang nhap, 0 luot (%s, %d luot)" % (r.status_code, len(CAP)),
              r.status_code == 401 and "ly_do=can_dang_nhap" in lg and not CAP, "t7")
        r, lg = _file(500, (TOK_OK,))
        check("t7 500 -> 502, khong dong mes_403 (%s)" % r.status_code, r.status_code == 502 and "mes_403" not in lg, "t7")
        r, lg = _file(404, (TOK_OK,))
        check("t7 404 -> 404, khong dong mes_403", r.status_code == 404 and "mes_403" not in lg, "t7")
        r, lg = _file(401, (TOK_OK,), fac="ZZZ")
        check("t7 nha may la -> 400, khong mes_403", r.status_code == 400 and "mes_403" not in lg, "t7")
        r, lg = _file(401, (TOK_OK,), pth="../etc/passwd")
        check("t7 path traversal -> 400, khong mes_403, duong dan khong vao log", r.status_code == 400 and "mes_403" not in lg, "t7")
        r, lg = _file(401, (TOK_OK,), pth="uploads/b%C3%AD-m%E1%BA%ADt.pdf")
        _dong = [l for l in lg.splitlines() if "mes_403" in l]
        check("t7 dong mes_403 dung 1 dong, khong chua duong dan (%s)" % _dong,
              len(_dong) == 1 and "uploads" not in _dong[0] and "pdf" not in _dong[0], "t7")
        r, lg = _file(601, (TOK_HONG,))
        check("t7 token hong + 601: token_hong, khong het_han", "ly_do=token_hong" in lg and "het_han" not in lg, "t7")

    kho = {"log": nhat_ky.getvalue(), "stdout": out_buf.getvalue(), "stderr": err_buf.getvalue(),
           "response": "\n".join(RESP), "request_log": json.dumps(FINISH, default=str, ensure_ascii=False),
           "messages": json.dumps(LUU, ensure_ascii=False)}
    for ten, nd in kho.items():
        for manh in ("TOK-GIA-b62c", TOK_HONG, TOKA_G):
            check("z %s khong chua '%s'" % (ten, manh), manh not in nd, "z")
    httpx.AsyncClient = _goc
    meter.finish_request = _fin_goc


TOKA_G = "TOK-GIA-b62c-nguoi-A"

if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    _chay_chinh()
    for m, t in SAI:
        print("SAI %s %s" % (m, t))
    print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
    sys.exit(1 if fails else 0)
