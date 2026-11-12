# -*- coding: utf-8 -*-
"""B62c — phan biet token nguoi dung HET HAN (MES 401/601) voi thieu quyen that (403).

Tiep B62b: error_code = "no_permission:token_het_han" khi MES tra 401/601 cho token NGUOI DUNG (khong phai
loi FeatureCode, khong phai TokenHong). 403 / status khong ro -> "no_permission" tron. Khoa noi bo error_ly_do
KHONG lot ra body / cache chong gui dup. /files/mes chi them mot dong log van hanh, HTTP + body khong doi.
MesAuthError mang .status tu 5 cho nem (mes_api_adapter, oee, wh, supply x2).

Dot bien (ban sao mkdtemp) m1..m6 phai lam test nay DO. Khong Groq / MES / DB that.
Chay: python tests/test_b62c_het_han.py (tu Backend).
"""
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

    def _selector_reply(q):  # moi cau hoi deu la CAU + hau to (" d"*n, " gd", " ab", " cd")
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
        # a: 401 + token nguoi dung -> het han
        b = _hoi(TOK_OK, 401)
        check("a ca1 401 token nguoi dung -> no_permission:token_het_han (duoc %s)" % _codes(),
              _codes() == ["no_permission:token_het_han"] and b.get("error") == "no_permission" and bool(CAP), "a")
        check("a ca1 body khong co error_ly_do", "error_ly_do" not in b and "error_ly_do" not in RESP[-1], "a")
        # b: 601 invalid_token
        b = _hoi(TOK_OK, 601)
        check("b ca2 601 invalid_token -> het_han (duoc %s)" % _codes(),
              _codes() == ["no_permission:token_het_han"] and b.get("error") == "no_permission", "b")
        # c: 403 tron
        b = _hoi(TOK_OK, 403)
        check("c ca3 403 -> no_permission tron (duoc %s)" % _codes(),
              _codes() == ["no_permission"] and b.get("error") == "no_permission", "c")
        # d: status None -> tron (adapter ne status)
        # B93d: loi quyen tu tra loi MES dung o MOT cho (mes_gateway.loi_quyen) -> ve gia o do + cac adapter con lai
        _ms = [mes_gateway, mes_api_adapter, oee_service, wh_service, supply_service]
        _cu = [m.MesAuthError for m in _ms]
        for m in _ms:
            m.MesAuthError = lambda ep, d="", status=None, **_kw: errors.MesAuthError(ep, d)
        try:
            # HF-B1: a wire 401 to the user token now ends the turn as token_het_han whatever the exception carries;
            # wire 403 keeps this case about an exception without status
            b = _hoi(TOK_OK, 403)
        finally:
            for m, c in zip(_ms, _cu):
                m.MesAuthError = c
        check("d ca4 status None -> no_permission tron (duoc %s)" % _codes(),
              _codes() == ["no_permission"] and b.get("error") == "no_permission", "d")
        # e: khong token nguoi dung + 401 -> B111 (doi ky vong, chu SP 25/10): het che do dich vu tren luot hoi ->
        # mes_login_required, 0 luot MES (truoc: chay token dich vu, MES 401 -> mes_unauthorized)
        b = _hoi(None, 401)
        check("e ca5 khong token nguoi dung -> mes_login_required, 0 luot MES (duoc %s, %d luot)" % (_codes(), len(CAP)),
              _codes() == ["mes_login_required"] and b.get("error") == "mes_login_required" and not CAP, "e")
        # f: 601 FeatureCode + token nguoi dung -> mes_unauthorized
        b = _hoi(TOK_OK, 601, body={"code": "unauthorized_missing_feature_code", "message": "gia"})
        check("f ca6 601 FeatureCode + token nguoi dung -> mes_unauthorized (duoc %s)" % _codes(),
              _codes() == ["mes_unauthorized"] and b.get("error") == "mes_unauthorized", "f")
        # g: gui dup cung cau
        b1 = _hoi(TOK_OK, 401, hau=" gd")
        n1 = len(FINISH)
        b2 = _hoi(TOK_OK, 401, hau=" gd", lap=True)
        check("g ca7 lan 2 payload sach, khong lot error_ly_do (%s)" % list(b2)[:0],
              "error_ly_do" not in b2 and "error_ly_do" not in RESP[-1] and "error_ly_do" not in RESP[-2], "g")
        check("g ca7 moi luot toi da 1 dong request_log (%d, %d)" % (n1, len(FINISH)),
              n1 == 1 and len(FINISH) <= 1, "g")

        # h: tung adapter mang dung .status
        from app.adapters import auth_plan as _ap  # BAI 54 v4: token nguoi hoi qua KHAI bao (nguon duy nhat)
        # HF-B1: a 401/601 marks the declaration rejected for the rest of the turn -> one declaration per status
        async def _adapter(dv_goi):
            kq = {}
            for st in (401, 403, 601):
                STATUS[0] = st
                BODY[0] = {"code": "x"}
                mes_gateway._mem_cache.clear()
                mes_gateway._flight_locks.clear()
                try:
                    with _ap.nguoi_hoi({"mes_token": TOK_OK}):
                        await dv_goi()
                    kq[st] = "khong-nem"
                except errors.MesAuthError as e:
                    kq[st] = getattr(e, "status", "thieu")
                except Exception as e:  # noqa: BLE001
                    kq[st] = type(e).__name__
                finally:
                    STATUS[0] = 200
            return kq

        oee, wh, sup = oee_service.OeeService(), wh_service.WhService(), supply_service.SupplyService()
        goi = {
            "oee": lambda: oee._fetch_all("TMS", "/x", {}, TOK_OK),
            "wh": lambda: wh._fetch("TMS", "/x", {}, TOK_OK),
            "supply_fetch": lambda: sup._fetch("TMS", "/x", {}, TOK_OK),
        }
        for ten, f in goi.items():
            kq = asyncio.run(_adapter(f))
            check("h %s mang status 401/403/601 (%s)" % (ten, kq), kq == {401: 401, 403: 403, 601: 601}, "h")

        async def _tok():
            supply_service._token_cache.clear()
            return await sup._token_ok("TMS", TOK_OK, "2026-10")
        kq = asyncio.run(_adapter(_tok))
        check("h supply_token_ok mang status (%s)" % kq, kq == {401: 401, 403: 403, 601: 601}, "h")

        async def _api():
            for st in (401, 403, 601):
                resp = httpx.Response(st, json={"statusCode": "x"})
                try:
                    mes_api_adapter._raise_if_auth(resp, "http://mes-a.invalid/api/rest/v1/x")
                    yield st, "khong-nem"
                except errors.MesAuthError as e:
                    yield st, getattr(e, "status", "thieu")

        async def _gom():
            return {k: v async for k, v in _api()}
        kq = asyncio.run(_gom())
        check("h mes_api_adapter mang status (%s)" % kq, kq == {401: 401, 403: 403, 601: 601}, "h")
        check("h tuong thich nguoc: MesAuthError(ep) status None, TokenHong status None",
              errors.MesAuthError("/x").status is None
              and getattr(__import__("app.adapters.mes_token", fromlist=["x"]).TokenHong(), "status", "thieu") is None, "h")

        # i: /files/mes
        def _file(st, tok=None, hdr_tok=None):
            nhat_ky.seek(0, 2)
            mark = nhat_ky.tell()
            STATUS[0] = st
            hd = {"Authorization": "Bearer " + KEY}
            if hdr_tok is not None:
                hd["X-Mes-Token"] = hdr_tok
            try:
                r = client.get("/files/mes", params={"factory": "TMS", "path": "uploads/a/b.pdf"}, headers=hd)
            finally:
                STATUS[0] = 200
            RESP.append(r.text)
            return r, nhat_ky.getvalue()[mark:]

        r, lg = _file(401, hdr_tok=TOK_OK)
        check("i 401 + token nguoi dung -> 403 + log token_het_han (%s, %s)" % (r.status_code, lg.strip()[:80]),
              r.status_code == 403 and "[FILES] mes_403 ly_do=token_het_han status=401" in lg, "i")
        check("i body 403 khong doi", "không có quyền tải file" in r.text, "i")
        r, lg = _file(601, hdr_tok=TOK_OK)
        check("i 601 + token -> token_het_han", r.status_code == 403 and "ly_do=token_het_han status=601" in lg, "i")
        r, lg = _file(403, hdr_tok=TOK_OK)
        check("i 403 -> log tron no_permission", r.status_code == 403 and "ly_do=no_permission status=403" in lg, "i")
        CAP.clear()
        r, lg = _file(401)
        # B111 (doi ky vong): khong token -> 401 can dang nhap, 0 luot MES (truoc: token dich vu -> 403 no_permission)
        check("i khong token nguoi dung -> 401 can dang nhap, 0 luot MES (%s, %d luot)" % (r.status_code, len(CAP)),
              r.status_code == 401 and "ly_do=can_dang_nhap" in lg and not CAP, "i")
        r, lg = _file(200, hdr_tok=TOK_HONG)
        check("i token rac: 403 + log", r.status_code == 403 and "ly_do=token_hong" in lg, "i")

    kho = {
        "log": nhat_ky.getvalue(), "stdout": out_buf.getvalue(), "stderr": err_buf.getvalue(),
        "response": "\n".join(RESP), "request_log": json.dumps(FINISH, default=str, ensure_ascii=False),
        "messages": json.dumps(LUU, ensure_ascii=False),
    }
    for ten, noi_dung in kho.items():
        for manh in ("TOK-GIA-b62c", TOK_HONG):
            check("j %s khong chua '%s'" % (ten, manh), manh not in noi_dung, "j")
    # token hop le chi duoc xuat hien trong header gui MES (CAP), khong o log/body
    check("j log khong chua token hop le", TOK_OK not in kho["log"] and TOK_OK not in kho["response"], "j")

    httpx.AsyncClient = _goc
    meter.finish_request = _fin_goc


MUT = {
    "m1 bo status o mes_gateway.loi_quyen (B93d: cho dung loi quyen chung)": (
        # HF-B1: a wire 401 now ends the turn as het_han at the gateway whatever the exception carries -> this mutation
        # shows at h (adapters carry .status), no longer at a
        [("app/adapters/mes_gateway.py", "str(status), status=status,", "str(status),")], "h"),
    # BAI 54 v5b: nhanh TokenHong roi _tra_loi_mes_auth (sang _tra_loi_loi_khai_bao) -> dieu kien gop mot dong
    # B111: m2 "bo dieu kien _user_token" bo khoi danh sach — thanh dot bien TUONG DUONG: luot hoi khong token bi
    # chan o auth_plan (CanDangNhapMes) truoc moi luot MES, nen MesAuthError chi con xay ra khi CO token nguoi hoi
    # (_user_token luon True o _tra_loi_mes_auth). Muc e nay kiem "khong token -> mes_login_required, 0 luot".
    "m3 coi 403 la het_han": ([("app/adapters/errors.py", "in (401, 601)", "in (401, 403, 601)")], "c"),
    "m4 bo pop": ([("app/app.py", '_ly_do = payload.pop("error_ly_do", None)',
                    '_ly_do = payload.get("error_ly_do")')], "a"),
    "m5 in token vao log /files/mes": (
        [("app/app.py", '"token_het_han" if (_user_tok and r.status_code in (401, 601)) else errors.NO_PERMISSION, r.status_code)',
          '"token_het_han" if (_user_tok and r.status_code in (401, 601)) else errors.NO_PERMISSION, r.status_code)\n'
          '        logger.info("tok %s", _user_tok)')], "j"),
    "m6 bo not _cfg_err": ([("app/app.py", "if _user_token and not _cfg_err and la_loi_token(e):",
                             "if _user_token and la_loi_token(e):")], "f"),
}


def _dot_bien(ds):
    tmp = tempfile.mkdtemp(prefix="b62c_mut_")
    try:
        for d in ("app", "models", "semantic"):
            shutil.copytree(os.path.join(BACKEND, d), os.path.join(tmp, "Backend", d),
                            ignore=shutil.ignore_patterns("__pycache__"))
        os.makedirs(os.path.join(tmp, "Backend", "tests"))
        shutil.copy(os.path.abspath(__file__), os.path.join(tmp, "Backend", "tests"))
        # B111-t1: test nay import helper _goi_analyze -> ban sao dot bien can co helper
        shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)), "_goi_analyze.py"),
                    os.path.join(tmp, "Backend", "tests"))
        # E158: test nay import _fake_selector + _mig_plan (phieu 1B gate F) -> chep kem
        shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)), "_fake_selector.py"),
                    os.path.join(tmp, "Backend", "tests"))
        shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)), "_mig_plan.py"),
                    os.path.join(tmp, "Backend", "tests"))
        for rel, old, new in ds:
            p = os.path.join(tmp, "Backend", rel)
            with open(p, encoding="utf-8") as f:
                s = f.read()
            if old not in s:
                return None, "khong tim thay mau trong %s" % rel
            with open(p, "w", encoding="utf-8") as f:
                f.write(s.replace(old, new))
        env = dict(os.environ, B62C_MUT="1")
        r = subprocess.run([sys.executable, os.path.join(tmp, "Backend", "tests", os.path.basename(__file__))],
                           cwd=os.path.join(tmp, "Backend"), capture_output=True, timeout=900, env=env)
        out = r.stdout.decode("utf-8", "replace")
        return (r.returncode, re.findall(r"^SAI\s+(\w)", out, re.M)), out[-200:]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    _chay_chinh()
    if os.environ.get("B62C_MUT") != "1":
        kq, ghi = _dot_bien([])
        check("doi chung: ban sao nguyen ven DAT (%s)" % (kq and kq[0]), kq is not None and kq[0] == 0, "z")
        for nhan, (ds, muc) in MUT.items():
            kq, ghi = _dot_bien(ds)
            if kq is None:
                check("%s: %s" % (nhan, ghi), False, "z")
            else:
                check("%s -> DO o muc %s (ma thoat %s, muc SAI %s)" % (nhan, muc, kq[0], sorted(set(kq[1]))),
                      kq[0] != 0 and muc in kq[1], "z")
    for m, t in SAI:
        print("SAI %s %s" % (m, t))
    print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
    sys.exit(1 if fails else 0)
