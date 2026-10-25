# -*- coding: utf-8 -*-
"""B2 (chu SP 25/10): token nguoi hoi CHI di trong header Authorization, CHI toi host MES da cau hinh.

Di qua POST /analyze that (TestClient); gia o tang httpx.AsyncClient (giu mes_gateway.request that) va chup MOI yeu cau
toi host MES: method, URL, params, json, data, content, header. Voi moi yeu cau:
  (1) token nguoi hoi o 9 dang KHONG co trong URL / query / body;
  (2) token chi xuat hien trong header Authorization (Bearer <token>), khong o header khac;
  (3) host la host MES da cau hinh (mes-b2.invalid), khong host nao khac.
6 loai cau (san luong, loi, dung may, OEE, ton kho, nhanh loi MES: ConnectError roi 500 kem token -> thu lai).
Dot bien tren BAN SAO mkdtemp (tien trinh con, B2T_ROOT): Q token vao query ?token=, B token vao JSON body,
H token vao header khac, X doi host khac. Moi dot bien phai lam test DO that (exit=1, co dong SAI, khong traceback).
Chay: cd Backend && ../.venv/bin/python tests/test_b2_header_only.py   In DAT=.. SAI=.., thoat !=0 neu SAI.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import base64
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import quote, quote_plus, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
ROOT = os.environ.get("B2T_ROOT") or BACKEND
CHILD = os.environ.get("B2T_CHILD") == "1"

USER_TOK = "tokB2U-Nguoi/Hoi+9=zQ7k2mXw"
SVC_TOK = "tokB2S-DichVu/77+bb=aa11Zq"
API_KEY = "khoaApiSun-b2-xx91"
MES_HOST = "mes-b2.invalid"

_tmp_keys = tempfile.mkdtemp(prefix="b2t_keys_")
BASES = {"TMS": "http://%s" % MES_HOST, "FAC01": "http://%s" % MES_HOST, "FAC01_PROD": "http://%s" % MES_HOST}
os.environ.update({
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps(BASES),
    "EXTERNAL_API_BASE_URL": "http://%s" % MES_HOST, "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": SVC_TOK, "OEE_API_TOKEN": SVC_TOK,
    "GROQ_API_KEY": "gsk_" + "B2fakeGroqKey0123456789abcdefXYZ", "GROQ_KEYS_FILE": os.path.join(_tmp_keys, "khong_co.txt"),
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b2:x@127.0.0.1:1/khong_co",
})
for _k in ("MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "DW_READ_TIMEOUT_S"):
    os.environ.pop(_k, None)

sys.path.insert(0, ROOT)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import logging  # noqa: E402

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402

logging.getLogger().setLevel(logging.CRITICAL)

MES_REQS = []
ERR = {"on": False, "n": 0}
CUR = {"q": ""}


class _Resp:
    def __init__(self, code, body):
        self.status_code = code
        self.text = body if isinstance(body, str) else json.dumps(body)
        self.headers = {}
        self.content = self.text.encode()

    def json(self):
        return json.loads(self.text)


def _rows():
    return {"data": [{"lineCode": "L1", "line": {"code": "L1", "name": "Line 1"}, "quantity": 120, "planQty": 150,
                      "actualQty": 120, "defectQty": 3, "ngQty": 3, "oee": 0.81, "downtime": 12, "stopMinutes": 12,
                      "currentQty": 40, "material": {"code": "M1", "name": "Vat tu 1"}, "date": "2026-08-10",
                      "workDate": "2026-08-10"}], "totalPages": 1, "totalElements": 1, "number": 0}


def _llm_reply(payload):
    text = json.dumps((payload or {}).get("messages") or [], ensure_ascii=False)
    if "bo dinh tuyen" in text:
        q = CUR["q"].lower()
        tool = "san_luong"
        for key, t in (("oee", "oee"), ("ton kho", "ton_kho"), ("dung may", "dung_may"), ("loi", "loi")):
            if key in q:
                tool = t
                break
        return json.dumps({"kind": "data", "tool": tool, "args": {"factory": "TMS"}})
    return "Nhan xet gia."


class _FakeClient:
    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def _mes(self, method, url, params, headers, extra):
        MES_REQS.append({"method": method, "url": url, "params": params, "headers": dict(headers or {}),
                         "extra": extra})
        if ERR["on"]:
            ERR["n"] += 1
            if ERR["n"] == 1:
                raise httpx.ConnectError("gia lap mat ket noi")  # nhanh thu lai cua mes_gateway
            return _Resp(500, "Loi tai %s?access_token=%s auth=Bearer %s" % (url, USER_TOK, USER_TOK))
        return _Resp(200, _rows())

    async def get(self, url, params=None, headers=None, **k):
        return await self._mes("GET", url, params, headers, k)

    async def post(self, url, params=None, json=None, headers=None, **k):
        if "api.groq.com" in url:
            return _Resp(200, {"choices": [{"message": {"content": _llm_reply(json)}, "finish_reason": "stop"}],
                               "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})
        k = dict(k, json=json)
        return await self._mes("POST", url, params, headers, k)


class _Ctx:
    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        return None

    async def get_context(self, session_id):
        return {}

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


async def _fake_record(**kw):
    return None


def forms(s):
    b = s.encode()
    return {"tho": s, "quote": quote(s, safe=""), "quote_safe": quote(s), "quote_plus": quote_plus(s),
            "json": json.dumps(s)[1:-1], "HOA": s.upper(), "thuong": s.lower(),
            "b64": base64.b64encode(b).decode(), "b64url": base64.urlsafe_b64encode(b).decode()}


FORMS = forms(USER_TOK)


def co_token(x):
    s = x if isinstance(x, str) else json.dumps(x, ensure_ascii=False, default=str) + repr(x)
    return [n for n, v in FORMS.items() if v and v in s]


QUESTIONS = [
    ("san luong", "san luong hom qua cua nha may TMS la bao nhieu", False),
    ("loi", "ty le loi cua line L1 nha may TMS thang 8/2026", False),
    ("dung may", "thoi gian dung may line L1 nha may TMS thang 8/2026", False),
    ("OEE", "OEE nha may TMS thang 8/2026", False),
    ("ton kho", "ton kho vat tu nha may TMS thang 8/2026", False),
    ("loi MES 500 + thu lai", "san luong nha may TMS thang 8/2026", True),
]

fails = []
total = [0]


def check(name, cond, detail=""):
    total[0] += 1
    if not cond:
        fails.append(name)
        print("SAI  " + name + (" | " + detail if detail else ""))
    else:
        print("ok   " + name)


def run_scenario():
    real = (mes_gateway.httpx.AsyncClient, appmod.context_manager, history.record_exchange)
    mes_gateway.httpx.AsyncClient = _FakeClient
    appmod.context_manager = _Ctx()
    history.record_exchange = _fake_record
    client = TestClient(appmod.app, raise_server_exceptions=False)
    try:
        for i, (ten, q, loi) in enumerate(QUESTIONS):
            MES_REQS.clear()
            ERR["on"], ERR["n"] = loi, 0
            CUR["q"] = q
            try:
                mes_gateway._mem_cache.clear()
            except Exception:
                pass
            ctx = {"factoryCode": "TMS", "locale": "vi", "session_id": "b2-%d" % i, "userId": "nguoi@dongjin.vn",
                   "mesToken": USER_TOK}
            r = goi_analyze(client, "/analyze", json={"input": q, "context": ctx}, headers={"Authorization": "Bearer " + API_KEY})
            check("[%s] /analyze tra phan hoi (%s)" % (ten, r.status_code), r.status_code in (200, 400, 422, 500, 502))
            n = len(MES_REQS)
            check("[%s] co >=1 yeu cau toi MES (%d)" % (ten, n), n >= 1)
            if loi:
                check("[%s] nhanh thu lai: >=2 yeu cau (%d)" % (ten, n), n >= 2)
            bad1, bad2, bad3, bad4 = [], [], [], []
            for j, rq in enumerate(MES_REQS):
                sp = urlsplit(rq["url"])
                if co_token(rq["url"]) or co_token(sp.query):
                    bad1.append("#%d url" % j)
                if co_token(rq["params"] or {}):
                    bad1.append("#%d query" % j)
                if co_token(rq["extra"]):
                    bad1.append("#%d body" % j)
                for hk, hv in rq["headers"].items():
                    if hk.lower() != "authorization" and co_token(hk + "=" + str(hv)):
                        bad2.append("#%d header %s" % (j, hk))
                au = {k.lower(): v for k, v in rq["headers"].items()}.get("authorization", "")
                if au != "Bearer " + USER_TOK:
                    bad2.append("#%d Authorization khong phai Bearer token nguoi hoi" % j)
                if sp.hostname != MES_HOST:
                    bad3.append("#%d host %s" % (j, sp.hostname))
            check("[%s] (1) token 9 dang khong o URL/query/body cua %d yeu cau" % (ten, n), not bad1, ", ".join(bad1[:5]))
            check("[%s] (2) token chi o header Authorization" % ten, not bad2, ", ".join(bad2[:5]))
            check("[%s] (3) moi yeu cau toi dung host MES cau hinh" % ten, not bad3, ", ".join(bad3[:5]))
        ERR["on"] = False
    finally:
        mes_gateway.httpx.AsyncClient, appmod.context_manager, history.record_exchange = real


def _mutate(mid):
    d = tempfile.mkdtemp(prefix="b2t_mut_")
    shutil.copytree(BACKEND, d, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__", "tests", "groq_keys.txt", ".env*"))
    p = os.path.join(d, "app", "adapters", "mes_gateway.py")
    t = open(p, encoding="utf-8").read()
    post_old = "r = await client.post(url, params=params, json=json_body, headers=headers)"
    get_old = "r = await client.get(url, params=params, headers=headers)"
    au = "(headers or {}).get('Authorization', '')"
    if mid == "Q":
        new = {post_old: "r = await client.post(url, params=dict(params or {}, token=%s), json=json_body, headers=headers)" % au,
               get_old: "r = await client.get(url, params=dict(params or {}, token=%s), headers=headers)" % au}
    elif mid == "B":
        new = {post_old: "r = await client.post(url, params=params, json=dict(json_body or {}, auth=%s), headers=headers)" % au,
               get_old: "r = await client.get(url, params=params, headers=headers, content=%s)" % au}
    elif mid == "H":
        new = {post_old: "r = await client.post(url, params=params, json=json_body, headers=dict(headers or {}, **{'X-Debug': %s}))" % au,
               get_old: "r = await client.get(url, params=params, headers=dict(headers or {}, **{'X-Debug': %s}))" % au}
    else:  # X: host khac
        new = {post_old: "r = await client.post(url.replace('%s', 'evil.invalid'), params=params, json=json_body, headers=headers)" % MES_HOST,
               get_old: "r = await client.get(url.replace('%s', 'evil.invalid'), params=params, headers=headers)" % MES_HOST}
    ok = all(o in t for o in new)
    for o, n in new.items():
        t = t.replace(o, n, 1)
    open(p, "w", encoding="utf-8").write(t)
    return d, ok


def run_mutations():
    for mid, mo_ta in (("Q", "token vao query ?token="), ("B", "token vao body JSON / content"),
                       ("H", "token vao header khac"), ("X", "gui toi host khac")):
        d, ok = _mutate(mid)
        try:
            if not ok:
                check("dot bien %s (%s): ap duoc len ban sao" % (mid, mo_ta), False)
                continue
            env = dict(os.environ, B2T_ROOT=d, B2T_CHILD="1")
            p = subprocess.run([sys.executable, os.path.abspath(__file__)], env=env, cwd=BACKEND,
                               capture_output=True, text=True, timeout=600)
            do_that = p.returncode == 1 and "SAI  " in p.stdout and "Traceback" not in p.stderr
            check("dot bien %s (%s): test PHAI do vi ro ri (exit=%s)" % (mid, mo_ta, p.returncode), do_that,
                  (p.stdout + p.stderr)[-300:])
        finally:
            shutil.rmtree(d, ignore_errors=True)


def main():
    try:
        run_scenario()
        if not CHILD:
            run_mutations()
    finally:
        shutil.rmtree(_tmp_keys, ignore_errors=True)
    print("\nDAT=%d SAI=%d" % (total[0] - len(fails), len(fails)))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
