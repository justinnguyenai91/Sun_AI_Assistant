# -*- coding: utf-8 -*-
"""B62b — token nguoi dung HONG: dau vet cho van hanh va thong diep dung nguoi dung.

Tiep B62 (H72=b): token hong -> no_permission, 0 luot MES. B62b them:
  - error_code trong request_log = "no_permission:token_hong" (phan biet voi MES 401/403 = "no_permission"),
    khoa noi bo error_ly_do KHONG lot ra body / cache chong gui dup
  - luot bi tu choi van luu messages (1 user cau goc + 1 assistant), truoc day mat dau vet
  - thong diep vi / en / ko
  - token DICH VU (env) hong khong lam nguoi dung bi bao sai (dich_vu_token), log loi cau hinh khong in gia tri
  - khong chuoi token (nguoi dung / dich vu) lot ra log, response, request_log, messages, stdout/stderr

Dot bien (ban sao mkdtemp, khong sua worktree) m1..m6 phai lam test nay DO. Khong Groq / MES / DB that.
Chay: python tests/test_b62b_token_hong.py (tu Backend).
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

SVC = "TOK-OK-b62b-dich-vu-hop-le"          # token dich vu hop le (cho muc a-d)
TOK_HONG = "TOK-GIA-b62b-é-nguoi-dung"   # co ky tu ngoai ASCII o giua -> hong
TOK_OK = "TOK-GIA-b62b-hop-le"
TOK_DV_HONG = "TOK-DV-b62b-é"            # token dich vu hong (muc e)
CAM = ("TOK-GIA-b62b", "TOK-DV-b62b", "-nguoi-dung", "hop-le")  # manh khong duoc lot ra moi noi (tru TOK_OK o header MES)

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
    "API_KEYS": "khoa-api-sun-b62b-khong-phai-mes", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b62b:x@127.0.0.1:1/khong_co",
})
sys.path.insert(0, BACKEND)

fails = 0
total = 0
SAI = []  # in sau cung: trong luc redirect_stdout thi print se roi vao bo dem kiem ro ri


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        SAI.append(name)


def _chay_chinh():
    import httpx
    from fastapi.testclient import TestClient

    CAP = []
    STATUS = [200]

    async def _handler(req):
        CAP.append({"path": req.url.path, "auth": req.headers.get("authorization")})
        if STATUS[0] != 200:
            return httpx.Response(STATUS[0], json={"code": "unauthorized_invalid_token", "message": "gia b62b"})
        return httpx.Response(200, json={"data": {"content": [], "totalPages": 1, "totalElements": 0}})

    _goc = httpx.AsyncClient

    def _client_gia(*a, **kw):
        kw.pop("transport", None)
        return _goc(*a, transport=httpx.MockTransport(_handler), **kw)

    httpx.AsyncClient = _client_gia

    # ghi log + stdout/stderr cua cac thao tac (khong gom dong in cua chinh test)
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

    LUU = []  # (role, content)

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
        raise RuntimeError("b62b: khong duoc goi Groq")

    async def _intent(query):
        return {"intent": "statistic", "source": "b62b"}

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
    NOI = {"vi": "sản lượng theo line TMS từ 01/10/2026 đến 05/10/2026",
           "en": "Show the production output by line at TMS for yesterday please",
           "ko": "TMS 라인별 생산량 2026-10-01 부터 2026-10-05 까지"}

    def _range(tu, den):
        return {"kieu": "khoang", "nguyen_van": "từ %s đến %s" % (tu, den),
                "tu": fs.named(tu, day=tu), "den": fs.named(den, day=den)}

    _PLANS = {
        NOI["vi"]: mp.plan("san_luong", "TMS", _range("01/10/2026", "05/10/2026"), gb="line", nm="TMS"),
        NOI["en"]: mp.plan("san_luong", "TMS", fs.calendar("yesterday", "ngay", "truoc"), gb="line", nm="TMS"),
        NOI["ko"]: mp.plan("san_luong", "TMS", {"kieu": "khoang", "nguyen_van": "2026-10-01 부터 2026-10-05 까지",
                                                "tu": fs.named("2026-10-01", day="2026-10-01"),
                                                "den": fs.named("2026-10-05", day="2026-10-05")}, gb="line", nm="TMS"),
    }

    def _selector_reply(q):  # hau to " "/" d401"/" d403": khop theo than cau
        for stem, plan in _PLANS.items():
            if q == stem or q.startswith(stem + " "):
                return plan
        return None

    fs.install(_selector_reply)  # 1B gate F (E158): phieu selector; LLM khac van _cam (nem loi)
    ts.ENABLED = True
    TXT = {
        "vi": "Token MES gửi kèm không hợp lệ nên Sun không truy vấn MES thay bạn. Bạn đăng nhập lại MES rồi hỏi lại.",
        "en": "The MES token sent with this request is invalid, so Sun did not query the MES on your behalf. "
              "Please sign in to the MES again and retry.",
        "ko": "함께 전송된 MES 토큰이 유효하지 않아 Sun은 사용자 대신 MES를 조회하지 않았습니다. "
              "MES에 다시 로그인한 후 다시 질문해 주세요.",
    }
    RESP = []  # tat ca response tho (JSON text)

    def _hoi(loc, tok, hau=""):
        mes_gateway._mem_cache.clear()
        mes_gateway._flight_locks.clear()
        mes_gateway._semaphore = None
        supply_service._token_cache.clear()
        CAP.clear()
        LUU.clear()
        FINISH.clear()
        cau = NOI[loc] + hau
        r = goi_analyze(client, "/analyze", json={"input": cau, "context": {"locale": loc, "factoryCode": "TMS",
                                                                     "mesToken": tok}},
                        headers={"Authorization": "Bearer " + KEY})
        RESP.append(r.text)
        try:
            return r.json(), cau
        except Exception:
            return {"_http": r.status_code}, cau

    with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
        # a + b + c: token nguoi dung hong, ba ngon ngu
        TOK_HONG_BEARER = "Bearer ​" + TOK_HONG
        for loc in ("vi", "en", "ko"):
            body, cau = _hoi(loc, TOK_HONG_BEARER)
            ok_a = body.get("error") == "no_permission" and body.get("chat_text") == TXT[loc] and not CAP
            check("a [%s] no_permission, chat_text dung ngon ngu, 0 luot MES (error=%s, luot=%d)"
                  % (loc, body.get("error"), len(CAP)), ok_a)
            check("b [%s] error_code == no_permission:token_hong (duoc %s)"
                  % (loc, [f.get("error_code") for f in FINISH]),
                  [f.get("error_code") for f in FINISH] == ["no_permission:token_hong"])
            check("b [%s] body khong co error_ly_do" % loc, "error_ly_do" not in body)
            check("c [%s] luu dung 1 user (cau goc) + 1 assistant theo thu tu (%s)" % (loc, [r for r, _ in LUU]),
                  LUU == [("user", cau), ("assistant", TXT[loc])])
        # trung cau lan hai (chong gui dup): body van sach
        body2, _ = _hoi("vi", TOK_HONG_BEARER, hau=" ")
        check("b payload khong lot error_ly_do ke ca luot lap", "error_ly_do" not in body2
              and "error_ly_do" not in RESP[-1])

        # d: MES 401/403 voi token hop le -> error_code khong hau to
        for st in (401, 403):
            STATUS[0] = st
            try:
                body, _ = _hoi("vi", TOK_OK, hau=" d%d" % st)
            finally:
                STATUS[0] = 200
            codes = [f.get("error_code") for f in FINISH]
            check("d MES %d token hop le: error=no_permission, error_code theo B62c (duoc %s, error=%s)"
                  % (st, codes, body.get("error")),
                  body.get("error") == "no_permission" and bool(CAP)
                  # B62c: 401 = token het han (hau to rieng); 403 = thieu quyen that (tron)
                  and codes == (["no_permission:token_het_han"] if st == 401 else ["no_permission"]))

        # e: token dich vu hong
        mes_token._DV_DA_LOG.clear()
        os.environ["OEE_API_TOKEN"] = TOK_DV_HONG
        os.environ["EXTERNAL_API_TOKEN"] = TOK_DV_HONG
        mark = nhat_ky.tell()
        try:
            dvs = {"oee": oee_service.OeeService(), "wh": wh_service.WhService(), "supply": supply_service.SupplyService()}
        finally:
            os.environ["OEE_API_TOKEN"] = SVC
            os.environ["EXTERNAL_API_TOKEN"] = SVC
        moi = nhat_ky.getvalue()[mark:]
        for ten, dv in dvs.items():
            check("e %s: log ERROR [CAU HINH] co ten adapter" % ten,
                  re.search(r"ERROR|\[CAU HINH\] token dich vu %s hong" % ten, moi) is not None
                  and ("token dich vu %s hong" % ten) in moi)
            check("e %s: _token rong sau khi token dich vu hong" % ten, dv._token == "")
            try:
                # BAI 54 v4: "khong token nguoi dung" = KHAI nguoi hoi khong token (khai bao la nguon duy nhat)
                # B111 (doi ky vong): luot hoi khong token nay CanDangNhapMes (khong con token dich vu) -> token dich
                # vu chi con o job noi bo khai dich_vu(ly_do) -> ca nay kiem token dich vu hong trong dich_vu.
                from app.adapters import auth_plan as _ap
                with _ap.dich_vu("kiem_thu: test_b62b token dich vu hong"):
                    hd = dv._headers("/x")
                loi = None
            except Exception as ex:  # noqa: BLE001
                hd, loi = {}, type(ex).__name__
            check("e %s: _headers khong token nguoi dung khong nem TokenHong (loi=%s)" % (ten, loi), loi is None)
            CAP.clear()

            async def _gui(hd=hd):
                async with httpx.AsyncClient() as c:
                    await c.get("http://mes-a.invalid/x", headers=hd)
            asyncio.run(_gui())
            check("e %s: MES thay Authorization rong 'Bearer ' (%s)" % (ten, [c["auth"] for c in CAP]),
                  [c["auth"] for c in CAP] in (["Bearer "], ["Bearer"], [None]))
        check("e log dich vu hong 1 lan moi adapter",
              moi.count("token dich vu") == 3)
        # khoi tao lai: khong log them
        mark = nhat_ky.tell()
        os.environ["OEE_API_TOKEN"] = TOK_DV_HONG
        try:
            oee_service.OeeService()
        finally:
            os.environ["OEE_API_TOKEN"] = SVC
        check("e khong log lap lan hai cung adapter", "token dich vu" not in nhat_ky.getvalue()[mark:])
        # token dich vu hop le / rong: khong log, khong doi
        check("e dich_vu_token hop le giu nguyen", mes_token.dich_vu_token("x", SVC) == SVC)
        check("e dich_vu_token rong -> ''", mes_token.dich_vu_token("x", "") == "")

    # f: khong manh token nao lot ra
    kho = {
        "log": nhat_ky.getvalue(), "stdout": out_buf.getvalue(), "stderr": err_buf.getvalue(),
        "response": "\n".join(RESP), "request_log": json.dumps(FINISH, default=str, ensure_ascii=False),
        "messages": json.dumps(LUU, ensure_ascii=False),
    }
    for ten, noi_dung in kho.items():
        for manh in ("TOK-GIA-b62b", "TOK-DV-b62b", TOK_HONG, TOK_DV_HONG):
            check("f %s khong chua '%s'" % (ten, manh), manh not in noi_dung)

    httpx.AsyncClient = _goc
    meter.finish_request = _fin_goc


# ---------------------------------------------------------------- dot bien
MUT = {
    "m1 bo save_message nhanh som": (
        # BAI 54 v5b: nhanh token hong o app._tra_loi_loi_khai_bao (cau goc truyen vao la `cau`)
        [("app/app.py", 'await context_manager.save_message(session_id=session_id, role="user", content=cau)',
          "pass")], "c"),
    "m2 bo ghep ly_do": ([("app/app.py", '+ (":" + str(_ly_do) if _ly_do else "")', '+ ""')], "b"),
    "m3 khong pop error_ly_do": ([("app/app.py", '_ly_do = payload.pop("error_ly_do", None)',
                                   '_ly_do = payload.get("error_ly_do")')], "b"),
    "m4a bo dich_vu_token oee": ([("app/adapters/oee_service.py", 'mes_token.dich_vu_token("oee", ',
                                   '(lambda _n, _r: _r)("oee", ')], "e"),
    "m4b bo dich_vu_token wh": ([("app/adapters/wh_service.py", 'mes_token.dich_vu_token("wh", ',
                                  '(lambda _n, _r: _r)("wh", ')], "e"),
    "m4c bo dich_vu_token supply": ([("app/adapters/supply_service.py", 'mes_token.dich_vu_token("supply", ',
                                      '(lambda _n, _r: _r)("supply", ')], "e"),
    "m5 log kem gia tri": ([("app/adapters/mes_token.py", '-> goi MES khong token",', '-> goi MES khong token %s",'),
                            ("app/adapters/mes_token.py", "ten_adapter, len(raw) if isinstance(raw, str) else 0)",
                             "ten_adapter, len(raw) if isinstance(raw, str) else 0, raw)")], "f"),
    "m6 bo nhanh ko": ([("app/app.py", 'msg = ktl.cau("token_hong", locale)', 'msg = ktl.cau("token_hong", "en")')], "a"),
}


def _dot_bien(ds):
    tmp = tempfile.mkdtemp(prefix="b62b_mut_")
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
        env = dict(os.environ, B62B_MUT="1")
        r = subprocess.run([sys.executable, os.path.join(tmp, "Backend", "tests", os.path.basename(__file__))],
                           cwd=os.path.join(tmp, "Backend"), capture_output=True, timeout=900, env=env)
        out = r.stdout.decode("utf-8", "replace")
        return (r.returncode, re.findall(r"^SAI\s+(\w)", out, re.M)), out[-200:]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    _chay_chinh()
    if os.environ.get("B62B_MUT") != "1":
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
        print("SAI ", _t)
    print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
    sys.exit(1 if fails else 0)
