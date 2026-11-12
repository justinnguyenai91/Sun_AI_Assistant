# -*- coding: utf-8 -*-
"""B62b — tester S3: ca pha token hong (nguoi dung / dich vu), khong lo token, chong gui dup B68b, dot bien.

Khong Groq / MES that / DB that / Redis. Dot bien chay tren ban sao mkdtemp (khong sua worktree).
Chay: python tests/test_b62b_s3_tester.py (tu Backend).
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

MARK = "TOKEN-GIA-XYZ123"
SVC = "SVC-OK-s3-dich-vu-hop-le"
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC,
    "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": "khoa-api-sun-s3-khong-phai-mes", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://s3:x@127.0.0.1:1/khong_co",
})
for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + ["MES_FACTORY_ROUTES",
                                                                              "MES_FACTORY_API_CODES", "MES_API_TOKEN"]:
    os.environ.pop(_k, None)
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


# token nguoi dung hong (khong rong, khong sach); moi cai deu mang MARK de bat ro ri
HONG = {
    "unicode": MARK + "é",
    "khoang-giua": MARK + " abc",
    "zero-width-giua": MARK + "\u200bxyz",
    "tab-giua": MARK + "\tabc",
    "dau-xuong-dong-giua": MARK + "\nabc",
    "jwt2-ky-tu-la": "aaaa." + MARK + "ñ",
    "rat-dai": (MARK + "-") * 400 + "é",
    "han": MARK + "토큰",
    "emoji": MARK + "\U0001F600",
    "nul": MARK + "\x00x",
    "bearer-kep-hong": "Bearer Bearer " + MARK + "é",
    "bearer-thuong": "bearer " + MARK + " dd",
}
HONG_KHONG_CHUOI = {"so": 12345, "list": [MARK], "dict": {"t": MARK}, "true": True}
LOC = ("vi", "en", "ko", "fr")
CAU = {"vi": "sản lượng theo line TMS từ 01/10/2026 đến 05/10/2026",
       "en": "What is the production by line at TMS for yesterday please?",
       "ko": "TMS 라인별 생산량 2026-10-01 부터 2026-10-05 까지",
       "fr": "sản lượng theo line TMS từ 01/10/2026 đến 05/10/2026"}
TXT = {
    "vi": "Token MES gửi kèm không hợp lệ nên Sun không truy vấn MES thay bạn. Bạn đăng nhập lại MES rồi hỏi lại.",
    "en": "The MES token sent with this request is invalid, so Sun did not query the MES on your behalf. "
          "Please sign in to the MES again and retry.",
    "ko": "함께 전송된 MES 토큰이 유효하지 않아 Sun은 사용자 대신 MES를 조회하지 않았습니다. "
          "MES에 다시 로그인한 후 다시 질문해 주세요.",
}


def _chay():
    import httpx
    from fastapi.testclient import TestClient

    CAP = []
    STATUS = [200]

    async def _handler(req):
        CAP.append({"path": req.url.path, "auth": req.headers.get("authorization")})
        if STATUS[0] != 200:
            return httpx.Response(STATUS[0], json={"code": "unauthorized_invalid_token", "message": "gia s3"})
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

    from app.adapters import mes_gateway, mes_token, oee_service, supply_service, wh_service
    from app import app as appmod
    from app import history
    from app.ai import groq_keys, llm_router, synthesis
    from app.planner import tool_selector as ts
    import _fake_selector as fs  # 1B gate F
    import _mig_plan as mp  # 1B gate F
    from app.usage import meter

    LUU = []
    HU = {"save": False, "conv": False}

    class _Ctx:
        async def get_or_create_conversation(self, **kw):
            if HU["conv"]:
                raise RuntimeError("DB hong gia (conv) " + MARK)
            return None

        async def save_message(self, **kw):
            if HU["save"]:
                raise RuntimeError("DB hong gia (save) " + MARK)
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
        raise RuntimeError("s3: khong duoc goi Groq")

    async def _intent(query):
        return {"intent": "statistic", "source": "s3"}

    async def _rong(**kw):
        return None

    async def _pt(**kw):
        return "nhan xet gia"

    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = _cam

    def _range(tu, den):
        return {"kieu": "khoang", "nguyen_van": "từ %s đến %s" % (tu, den),
                "tu": fs.named(tu, day=tu), "den": fs.named(den, day=den)}

    _PLANS = {
        CAU["vi"]: mp.plan("san_luong", "TMS", _range("01/10/2026", "05/10/2026"), gb="line", nm="TMS"),
        CAU["fr"]: mp.plan("san_luong", "TMS", _range("01/10/2026", "05/10/2026"), gb="line", nm="TMS"),
        CAU["en"]: mp.plan("san_luong", "TMS", fs.calendar("yesterday", "ngay", "truoc"), gb="line", nm="TMS"),
        CAU["ko"]: mp.plan("san_luong", "TMS", {"kieu": "khoang", "nguyen_van": "2026-10-01 부터 2026-10-05 까지",
                                                "tu": fs.named("2026-10-01", day="2026-10-01"),
                                                "den": fs.named("2026-10-05", day="2026-10-05")}, gb="line", nm="TMS"),
        CAU["vi"].replace("TMS", "DJVN"): mp.plan("san_luong", "DJVN", _range("01/10/2026", "05/10/2026"), gb="line", nm="DJVN"),
    }

    def _selector_reply(q):  # hau to " g1"/" dup"/...: khop theo than cau
        for stem, plan in _PLANS.items():
            if q == stem or q.startswith(stem + " "):
                return plan
        return None

    fs.install(_selector_reply)  # 1B gate F (E158): phieu selector; LLM khac van _cam (nem loi)
    ts.ENABLED = True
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
    RESP = []

    def hoi(loc, tok, sid=None, cau=None, them=None, dat_token=True, nha_may="TMS"):
        mes_gateway._mem_cache.clear()
        mes_gateway._flight_locks.clear()
        mes_gateway._semaphore = None
        supply_service._token_cache.clear()
        CAP.clear()
        LUU.clear()
        FINISH.clear()
        c = {"locale": loc, "factoryCode": nha_may}
        if dat_token:
            c["mesToken"] = tok
        if sid:
            c["session_id"] = sid
        if them:
            c.update(them)
        q = cau or CAU[loc]
        r = goi_analyze(client, "/analyze", khong_token=not dat_token, json={"input": q, "context": c}, headers={"Authorization": "Bearer " + KEY})
        RESP.append(r.text)
        try:
            return r.json(), q, r.status_code
        except Exception:
            return {}, q, r.status_code

    with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
        # ---- A. don vi mes_token
        for ten, v in list(HONG.items()) + list(HONG_KHONG_CHUOI.items()):
            raised = False
            try:
                mes_token.chon_token([v])
            except mes_token.TokenHong:
                raised = True
            check("A chon_token(%s) nem TokenHong" % ten, raised)
            raised = False
            try:
                mes_token.bearer(v, SVC)
            except mes_token.TokenHong:
                raised = True
            check("A bearer(%s, svc) nem TokenHong, khong roi xuong token dich vu" % ten, raised)
        for v in (None, "", "   ", "\t\n"):
            check("A rong(%r) -> chon_token None" % v, mes_token.chon_token([v]) is None)
            check("A bearer(%r, svc) dung token dich vu" % v, mes_token.bearer(v, SVC) == "Bearer " + SVC)
        # hop le thang hong (FE cu)
        check("A hong + hop le -> hop le", mes_token.chon_token(["é", "good-tok"]) == "good-tok")
        check("A 'Bearer good' -> good", mes_token.chon_token(["Bearer good"]) == "good")
        check("A BEARER  tab good", mes_token.chon_token(["BEARER \tgood"]) == "good")

        # ---- B. dich_vu_token don vi
        mes_token._DV_DA_LOG.clear()
        mark = nhat_ky.tell()
        for ten, v, ky in (("a1", MARK + "é", ""), ("a2", MARK + " x", ""), ("a3", (MARK + "é") * 50, ""),
                           ("a4", 12345, ""), ("a5", [MARK], ""), ("a6", {"k": MARK}, "")):
            r = mes_token.dich_vu_token(ten, v)
            check("B dich_vu_token(%s=%.12r) -> '' (duoc %r)" % (ten, v, r if len(str(r)) < 30 else "dai"), r == "")
        moi = nhat_ky.getvalue()[mark:]
        check("B moi adapter log dung 1 dong [CAU HINH]", moi.count("[CAU HINH]") == 6)
        check("B log khong chua MARK", MARK not in moi and "TOKEN-GIA" not in moi)
        mark = nhat_ky.tell()
        for _ in range(20):
            mes_token.dich_vu_token("a1", MARK + "é")
            mes_token.dich_vu_token("a2", MARK + "é")
        check("B goi lap 20 lan khong spam log", nhat_ky.getvalue()[mark:].count("[CAU HINH]") == 0)
        mark = nhat_ky.tell()
        for v in (None, "", "   ", SVC, "tok-hop-le"):
            r = mes_token.dich_vu_token("b" + str(len(str(v))), v)
            check("B dich_vu_token(%r) khong log, giu/rong" % v, r == (v if isinstance(v, str) and v.strip() else "") or r == v)
        check("B hop le/rong khong log", "[CAU HINH]" not in nhat_ky.getvalue()[mark:])
        check("B 'Bearer hop-le' -> giu nguyen (khong hong)", mes_token.dich_vu_token("c1", "Bearer abc") == "Bearer abc")
        # log ghi do dai dung
        mes_token._DV_DA_LOG.clear()
        mark = nhat_ky.tell()
        mes_token.dich_vu_token("dd", "abcé")
        check("B log do dai 4", "dai 4" in nhat_ky.getvalue()[mark:])

        # ---- C. adapter that voi token dich vu hong
        for bien in ("OEE_API_TOKEN", "EXTERNAL_API_TOKEN"):
            for xau in (MARK + "é", " " + MARK + " x", MARK + "\u200b1"):
                mes_token._DV_DA_LOG.clear()
                luu_env = {k: os.environ.get(k) for k in ("OEE_API_TOKEN", "EXTERNAL_API_TOKEN")}
                os.environ["OEE_API_TOKEN"] = xau if bien == "OEE_API_TOKEN" else ""
                os.environ["EXTERNAL_API_TOKEN"] = xau if bien == "EXTERNAL_API_TOKEN" else ""
                mark = nhat_ky.tell()
                try:
                    dvs = [oee_service.OeeService(), wh_service.WhService(), supply_service.SupplyService()]
                    dvs += [oee_service.OeeService(), wh_service.WhService(), supply_service.SupplyService()]
                finally:
                    for k, v in luu_env.items():
                        os.environ[k] = v
                moi = nhat_ky.getvalue()[mark:]
                check("C %s %r: 3 adapter, moi adapter log 1 lan (duoc %d)" % (bien, xau[:6], moi.count("[CAU HINH]")),
                      moi.count("[CAU HINH]") == 3)
                check("C %s: log khong chua MARK" % bien, "TOKEN-GIA" not in moi)
                check("C %s: _token rong" % bien, all(d._token == "" for d in dvs))

        # ---- D. nhanh som: token hong x locale x co/khong session
        for ten, v in list(HONG.items()) + list(HONG_KHONG_CHUOI.items()):
            for loc in LOC:
                for sid in (None, "sid-s3-co-san"):
                    dem0 = len(FINISH)
                    body, q, st = hoi(loc, v, sid=sid)
                    nhan = "D %s/%s/%s" % (ten, loc, "sid" if sid else "nosid")
                    mong = TXT.get(loc, TXT["en"] if loc != "fr" else None)
                    if loc == "fr":
                        ok_txt = body.get("chat_text") in TXT.values()
                    else:
                        ok_txt = body.get("chat_text") == mong
                    check(nhan + " error=no_permission chat_text dung, 0 luot MES",
                          body.get("error") == "no_permission" and ok_txt and not CAP and st == 200)
                    check(nhan + " body khong co error_ly_do", "error_ly_do" not in body and "error_ly_do" not in RESP[-1])
                    check(nhan + " error_code == no_permission:token_hong (%s)" % [f.get("error_code") for f in FINISH],
                          [f.get("error_code") for f in FINISH] == ["no_permission:token_hong"])
                    check(nhan + " luu 1 user + 1 assistant (%s)" % [r for r, _ in LUU],
                          [r for r, _ in LUU] == ["user", "assistant"] and LUU[0][1] == q)
                    check(nhan + " response khong lo MARK", "TOKEN-GIA" not in RESP[-1] and MARK not in RESP[-1])
        # token o khoa khac cua context
        for khoa in ("mes_token", "externalApiToken", "external_api_token", "externalApiBearer"):
            body, q, st = hoi("vi", None, dat_token=False, them={khoa: MARK + "é"})
            check("D khoa %s hong -> token_hong" % khoa,
                  body.get("error") == "no_permission" and [f.get("error_code") for f in FINISH] == ["no_permission:token_hong"]
                  and not CAP)
        # mesToken hong + mes_token hop le: van chay
        body, q, st = hoi("vi", MARK + "é", them={"mes_token": "tok-hop-le-s3"})
        check("D mesToken hong + mes_token hop le -> khong bi tu choi, MES nhan token hop le",
              body.get("error") != "no_permission" and bool(CAP) and all(c["auth"] == "Bearer tok-hop-le-s3" for c in CAP))

        # ---- E. doi chung: rong -> che do dich vu; hop le; MES 401/403
        for ten, v in (("rong", ""), ("space", "   "), ("none", None)):
            body, q, st = hoi("vi", v)
            codes = [f.get("error_code") for f in FINISH]
            check("E token %s khong bi nhan token_hong (%s)" % (ten, codes), "no_permission:token_hong" not in codes
                  and body.get("chat_text") != TXT["vi"])
        body, q, st = hoi("vi", None, dat_token=False)
        check("E khong khoa token: khong token_hong", "no_permission:token_hong" not in [f.get("error_code") for f in FINISH])
        for st_mes in (401, 403):
            for loc in ("vi", "en", "ko"):
                STATUS[0] = st_mes
                try:
                    body, q, st = hoi(loc, "tok-hop-le-s3", sid=None, cau=CAU[loc] + " ")
                finally:
                    STATUS[0] = 200
                codes = [f.get("error_code") for f in FINISH]
                # B62c (QUYET S1 20/10 12:09): token dung dinh dang ma MES 401 -> nhan "no_permission:token_het_han";
                # 403 (khong co quyen) van "no_permission" tron. Khong bao gio "token_hong" (do la sai dinh dang).
                mong = ["no_permission:token_het_han"] if st_mes == 401 else ["no_permission"]
                check("E MES %d/%s token hop le: error_code == %s (%s, %s)" % (st_mes, loc, mong, codes, body.get("error")),
                      body.get("error") == "no_permission" and codes == mong and bool(CAP))
                check("E MES %d/%s khong dung thong diep token hong" % (st_mes, loc), body.get("chat_text") not in TXT.values())
        body, q, st = hoi("vi", "tok-hop-le-s3", cau=CAU["vi"] + "  ok")
        check("E token hop le: MES nhan dung Bearer, khong no_permission",
              body.get("error") != "no_permission" and bool(CAP) and CAP[0]["auth"] == "Bearer tok-hop-le-s3")

        # ---- F. luu hoi thoai loi -> khong sap
        for che in ("save", "conv"):
            HU[che] = True
            try:
                for loc in ("vi", "en", "ko"):
                    body, q, st = hoi(loc, MARK + "é", cau=CAU[loc] + " luu-loi")
                    check("F DB %s loi/%s: van 200 + thong diep + no_permission" % (che, loc),
                          st == 200 and body.get("chat_text") == TXT[loc] and body.get("error") == "no_permission")
                    check("F DB %s loi/%s: error_code token_hong" % (che, loc),
                          [f.get("error_code") for f in FINISH] == ["no_permission:token_hong"])
                    check("F DB %s loi/%s: response khong lo MARK" % (che, loc), "TOKEN-GIA" not in RESP[-1])
            finally:
                HU[che] = False

        # ---- G. token dich vu hong + luot nguoi dung that
        mes_token._DV_DA_LOG.clear()
        os.environ["OEE_API_TOKEN"] = MARK + "é"
        os.environ["EXTERNAL_API_TOKEN"] = MARK + "é"
        try:
            oee_service.OeeService(), wh_service.WhService(), supply_service.SupplyService()
            body, q, st = hoi("vi", "tok-hop-le-s3", cau=CAU["vi"] + " g1")
            check("G dv hong + token nguoi dung hop le: khong bi bao token hong",
                  body.get("chat_text") != TXT["vi"] and "no_permission:token_hong" not in [f.get("error_code") for f in FINISH])
            body, q, st = hoi("vi", None, dat_token=False, cau=CAU["vi"] + " g2")
            check("G dv hong + khong token nguoi dung: KHONG bi bao 'token cua ban hong'",
                  body.get("chat_text") != TXT["vi"] and "no_permission:token_hong" not in [f.get("error_code") for f in FINISH])
            body, q, st = hoi("vi", MARK + "é", cau=CAU["vi"] + " g3")
            check("G dv hong + token nguoi dung hong: van token_hong",
                  [f.get("error_code") for f in FINISH] == ["no_permission:token_hong"])
        finally:
            os.environ["OEE_API_TOKEN"] = SVC
            os.environ["EXTERNAL_API_TOKEN"] = SVC

        # ---- H. chong gui dup B68b
        sid = "sid-s3-dup"
        b1, q, _ = hoi("vi", MARK + "é", sid=sid, cau=CAU["vi"] + " dup")
        hong1 = b1.get("error") == "no_permission"
        # cung sid/cau, token hop le ngay sau
        mes_gateway._mem_cache.clear()
        CAP.clear()
        r2 = goi_analyze(client, "/analyze", json={"input": q, "context": {"locale": "vi", "factoryCode": "TMS",
                                                                    "session_id": sid, "mesToken": "tok-hop-le-s3"}},
                         headers={"Authorization": "Bearer " + KEY})
        RESP.append(r2.text)
        b2 = r2.json()
        check("H gui dup: luot token hop le ngay sau token hong KHONG nhan ket qua token_hong",
              hong1 and b2.get("chat_text") != TXT["vi"] and b2.get("error") != "no_permission" and bool(CAP))
        # nguoc lai: token hong ngay sau luot hop le (cung sid/cau)
        sid2 = "sid-s3-dup2"
        b3, q3, _ = hoi("vi", "tok-hop-le-s3", sid=sid2, cau=CAU["vi"] + " dup2")
        r4 = goi_analyze(client, "/analyze", json={"input": q3, "context": {"locale": "vi", "factoryCode": "TMS",
                                                                     "session_id": sid2, "mesToken": MARK + "é"}},
                         headers={"Authorization": "Bearer " + KEY})
        RESP.append(r4.text)
        b4 = r4.json()
        check("H luot token hong ngay sau luot hop le KHONG nhan lai du lieu luot truoc (khong cap quyen)",
              b4.get("error") == "no_permission" and b4.get("chat_text") == TXT["vi"])
        # hai luot token hong giong het: luot hai nhan payload sach
        b5, q5, _ = hoi("en", MARK + "é", sid="sid-s3-dup3", cau=CAU["en"] + " dup3")
        r6 = goi_analyze(client, "/analyze", json={"input": q5, "context": {"locale": "en", "factoryCode": "TMS",
                                                                     "session_id": "sid-s3-dup3", "mesToken": MARK + "é"}},
                         headers={"Authorization": "Bearer " + KEY})
        RESP.append(r6.text)
        b6 = r6.json()
        check("H hai luot hong giong het: luot 2 van no_permission, khong error_ly_do, khong MARK",
              b6.get("error") == "no_permission" and "error_ly_do" not in b6 and "TOKEN-GIA" not in r6.text)
        # nha may khac, cung token hong
        b7, _, _ = hoi("vi", MARK + "é", nha_may="DJVN1", cau=CAU["vi"].replace("TMS", "DJVN"))
        check("H nha may DJVN1 token hong: token_hong", [f.get("error_code") for f in FINISH] == ["no_permission:token_hong"])
        b8, _, st8 = hoi("vi", MARK + "é", nha_may="ZZZ")
        check("H nha may la: van token_hong, khong sap", st8 == 200 and b8.get("error") == "no_permission")

    kho = {"log": nhat_ky.getvalue(), "stdout": out_buf.getvalue(), "stderr": err_buf.getvalue(),
           "response": "\n".join(RESP)}
    for ten, nd in kho.items():
        check("Z %s khong chua TOKEN-GIA-XYZ123" % ten, "TOKEN-GIA-XYZ123" not in nd)
        for gd in ("\u200bxyz", "ñ", "토큰"):
            pass
    httpx.AsyncClient = _goc
    meter.finish_request = _fin_goc
    return FINISH


MUT = {
    "m1 khong pop error_ly_do": ([("app/app.py", '_ly_do = payload.pop("error_ly_do", None)',
                                   '_ly_do = payload.get("error_ly_do")')], "D"),
    "m2 payload error = token_hong": ([("app/app.py", '"error": errors.NO_PERMISSION, "error_ly_do": "token_hong"',
                                        '"error": "token_hong", "error_ly_do": "token_hong"')], "D"),
    "m3 log dv in gia tri": ([("app/adapters/mes_token.py", "ten_adapter, len(raw) if isinstance(raw, str) else 0)",
                              "ten_adapter, raw)")], "B"),
    "m4 log nguoi dung in token": ([("app/app.py", 'logger.info("[MES] token nguoi dung hong -> no_permission, khong goi MES")',
                                     'logger.info("[MES] token nguoi dung hong -> no_permission, khong goi MES %s", context.get("mesToken"))')], "Z"),
    "m5 dich_vu_token log moi lan": ([("app/adapters/mes_token.py", "_DV_DA_LOG.add(ten_adapter)", "pass")], "B"),
    "m6 bo save_message assistant": ([("app/app.py", 'await context_manager.save_message(session_id=session_id, role="assistant", content=msg)', "pass")], "D"),
    # BAI 54 v5b: nhanh token hong chuyen vao app._tra_loi_loi_khai_bao (MOT chu anh xa) -> neo theo cho moi, cung dot bien
    "m7 persist khong bat loi": ([("app/app.py", 'except Exception as e2:\n            logger.warning("Persist luot token hong that bai: %s", _err_kind(e2))',
                                   'except KeyboardInterrupt as e2:\n            logger.warning("Persist luot token hong that bai: %s", _err_kind(e2))')], "F"),
}


def _dot_bien(ds):
    tmp = tempfile.mkdtemp(prefix="b62b_s3_mut_")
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
        env = dict(os.environ, B62B_S3_MUT="1")
        r = subprocess.run([sys.executable, os.path.join(tmp, "Backend", "tests", os.path.basename(__file__))],
                           cwd=os.path.join(tmp, "Backend"), capture_output=True, timeout=900, env=env)
        out = r.stdout.decode("utf-8", "replace")
        return (r.returncode, re.findall(r"^SAI\s+(\w)", out, re.M)), out[-200:]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    _chay()
    if os.environ.get("B62B_S3_MUT") != "1":
        kq, ghi = _dot_bien([])
        check("doi chung: ban sao nguyen ven DAT (%s)" % (kq and kq[0]), kq is not None and kq[0] == 0)
        for nhan, (ds, muc) in MUT.items():
            kq, ghi = _dot_bien(ds)
            if kq is None:
                check("%s: %s" % (nhan, ghi), False)
            else:
                check("%s -> DO o muc %s (ma thoat %s, muc SAI %s)" % (nhan, muc, kq[0], sorted(set(kq[1]))),
                      kq[0] != 0 and muc in kq[1])
    for _t in SAI:
        print("SAI ", _t[:230])
    print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
    sys.exit(1 if fails else 0)
