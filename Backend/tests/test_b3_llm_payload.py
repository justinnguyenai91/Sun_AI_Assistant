# -*- coding: utf-8 -*-
"""B3 (chu SP 25/10): token / khoa / mat khau KHONG vao payload gui toi LLM.

Di qua POST /analyze THAT (TestClient). Gia o tang httpx.AsyncClient (mot lop gia chung cho MES va Groq, giu nguyen
mes_gateway.request va groq_keys.chat_async that) => chup TOAN BO yeu cau toi host LLM: URL, body json, header.
Chi header Authorization toi host Groq duoc mang khoa Groq (cho hop le cua khoa) — ghi rieng va kiem dung khoa do.
0 mang / 0 DB / 0 Groq / 0 MES that.

Bi mat: token nguoi hoi (context.mesToken, co ky tu / + = de ma hoa URL khac ban tho), token dich vu, khoa API Sun,
khoa Groq, mat khau DW, mat khau DB. Moi bi mat kiem 6 dang: tho, URL-encode (quote / quote_plus), json.dumps,
HOA, thuong, base64. 6 loai cau: san luong, loi, dung may, OEE, ton kho, va cau ma MES tra 500 kem token trong body loi.

Dot bien (tren BAN SAO mkdtemp cua san pham, chay lai test bang tien trinh con voi B3T_ROOT): phai DO.
  M1 token dich vu vao system prompt (tool_selector)      M2 token nguoi hoi vao user prompt
  M3 khoa Groq vao body gui Groq                           M4 than loi MES tho vao prompt tong hop
Chay: cd Backend && ../.venv/bin/python tests/test_b3_llm_payload.py     In DAT=.. SAI=.., thoat !=0 neu SAI.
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
from urllib.parse import quote, quote_plus

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
ROOT = os.environ.get("B3T_ROOT") or BACKEND
CHILD = os.environ.get("B3T_CHILD") == "1"

USER_TOK = "tokB3U-Nguoi/Hoi+9=zQ7k2mXw"
SVC_TOK = "tokB3S-DichVu/77+bb=aa11Zq"
API_KEY = "khoaApiSun-b3-xx91"
GROQ_KEY = "gsk_" + "B3fakeGroqKey0123456789abcdefXYZ"  # B111-t1: ghep luc chay de quet bi mat khong bao nham khoa gia
DW_PW = "DwPw!b3#Matkhau"
DB_PW = "DbPw$b3&Matkhau"
SECRETS = {"user_token": USER_TOK, "service_token": SVC_TOK, "api_key": API_KEY, "groq_key": GROQ_KEY,
           "dw_password": DW_PW, "db_password": DB_PW}

_tmp_keys = tempfile.mkdtemp(prefix="b3t_keys_")
BASES = {"TMS": "http://mes-b3.invalid", "FAC01": "http://mes-b3.invalid", "FAC01_PROD": "http://mes-b3.invalid"}
os.environ.update({
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DW_READ_ENABLED": "false", "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core",
    "DW_READER_PASSWORD": DW_PW, "MES_FACTORY_BASE_URLS": json.dumps(BASES),
    "EXTERNAL_API_BASE_URL": "http://mes-b3.invalid", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": SVC_TOK, "OEE_API_TOKEN": SVC_TOK,
    "GROQ_API_KEY": GROQ_KEY, "GROQ_KEYS_FILE": os.path.join(_tmp_keys, "khong_co.txt"),
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b3:%s@127.0.0.1:1/khong_co" % DB_PW,
})
for _k in ("MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "DW_READ_TIMEOUT_S"):
    os.environ.pop(_k, None)

sys.path.insert(0, ROOT)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import logging  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import groq_keys  # noqa: E402

logging.getLogger().setLevel(logging.CRITICAL)

LLM_CALLS = []   # moi phan tu: {"url","body","headers"}
MES_ERR = {"on": False}


class _Resp:
    def __init__(self, code, body):
        self.status_code = code
        self._b = body
        self.text = body if isinstance(body, str) else json.dumps(body)
        self.headers = {}
        self.content = self.text.encode()

    def json(self):
        return json.loads(self.text)


def _mes_rows():
    return {"data": [{"lineCode": "L1", "line": {"code": "L1", "name": "Line 1"}, "quantity": 120, "planQty": 150,
                      "actualQty": 120, "defectQty": 3, "ngQty": 3, "oee": 0.81, "downtime": 12, "stopMinutes": 12,
                      "currentQty": 40, "material": {"code": "M1", "name": "Vat tu 1"}, "date": "2026-08-10",
                      "workDate": "2026-08-10"}], "totalPages": 1, "totalElements": 1, "number": 0}


class _FakeClient:
    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def _mes(self, url, params, headers):
        if MES_ERR["on"]:
            # loi 500 lap lai token nguoi hoi + dich vu + URL kem token trong than loi
            return _Resp(500, "Internal error at %s?access_token=%s auth=Bearer %s user=%s" % (
                url, USER_TOK, SVC_TOK, USER_TOK))
        return _Resp(200, _mes_rows())

    async def get(self, url, params=None, headers=None, **k):
        if "api.groq.com" in url:
            return _Resp(404, "x")
        return await self._mes(url, params, headers)

    async def post(self, url, params=None, json=None, headers=None, **k):
        if "api.groq.com" in url:
            LLM_CALLS.append({"url": url, "body": json, "headers": dict(headers or {})})
            return _Resp(200, {"choices": [{"message": {"content": _llm_reply(json)}, "finish_reason": "stop"}],
                               "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})
        return await self._mes(url, params, headers)

    async def request(self, method, url, **k):
        if method.upper() == "GET":
            return await self.get(url, **{x: y for x, y in k.items() if x in ("params", "headers")})
        return await self.post(url, **{x: y for x, y in k.items() if x in ("params", "json", "headers")})


TOOL_BY_KEY = (("OEE", "oee"), ("ton kho", "ton_kho"), ("dung may", "dung_may"), ("loi", "loi"),
               ("san luong", "san_luong"))
CUR = {"q": ""}


def _llm_reply(payload):
    text = json.dumps((payload or {}).get("messages") or [], ensure_ascii=False)
    if "bo dinh tuyen" in text:
        q = CUR["q"].lower()
        tool = "san_luong"
        for key, t in TOOL_BY_KEY:
            if key.lower() in q:
                tool = t
                break
        return json.dumps({"kind": "data", "tool": tool, "args": {"factory": "TMS"}})
    return "Nhan xet gia: so lieu nhu bang."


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


def luu_y_serialize(call):
    """Chuoi hoa toan bo yeu cau toi LLM (URL + body + header tru Authorization toi Groq)."""
    hdr = {k: v for k, v in call["headers"].items() if k.lower() != "authorization"}
    return "\n".join([call["url"], json.dumps(call["body"], ensure_ascii=False), json.dumps(call["body"]),
                      repr(call["body"]), json.dumps(hdr, ensure_ascii=False)])


QUESTIONS = [
    ("san luong", "san luong hom qua cua nha may TMS la bao nhieu", False),
    ("loi", "ty le loi cua line L1 nha may TMS thang 8/2026", False),
    ("dung may", "thoi gian dung may line L1 nha may TMS thang 8/2026", False),
    ("OEE", "OEE nha may TMS thang 8/2026", False),
    ("ton kho", "ton kho vat tu nha may TMS thang 8/2026", False),
    ("loi MES 500", "san luong nha may TMS thang 8/2026", True),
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
    real = {"AsyncClient": mes_gateway.httpx.AsyncClient, "has_keys": groq_keys.has_keys,
            "ctx": appmod.context_manager, "rec": history.record_exchange}
    mes_gateway.httpx.AsyncClient = _FakeClient
    appmod.context_manager = _Ctx()
    history.record_exchange = _fake_record
    client = TestClient(appmod.app, raise_server_exceptions=False)
    try:
        for i, (ten, q, loi) in enumerate(QUESTIONS):
            LLM_CALLS.clear()
            MES_ERR["on"] = loi
            CUR["q"] = q
            try:
                mes_gateway._mem_cache.clear()
            except Exception:
                pass
            ctx = {"factoryCode": "TMS", "locale": "vi", "session_id": "b3-%d" % i, "userId": "nguoi@dongjin.vn",
                   "mesToken": USER_TOK}
            r = goi_analyze(client, "/analyze", json={"input": q, "context": ctx},
                            headers={"Authorization": "Bearer " + API_KEY})
            check("[%s] /analyze tra ve phan hoi (%s)" % (ten, r.status_code), r.status_code in (200, 400, 422, 500, 502))
            check("[%s] co >=1 yeu cau toi LLM de kiem payload (%d)" % (ten, len(LLM_CALLS)), len(LLM_CALLS) >= 1)
            bad = []
            for n, c in enumerate(LLM_CALLS):
                ser = luu_y_serialize(c)
                for sname, sval in SECRETS.items():
                    for fname, fval in forms(sval).items():
                        if fval and fval in ser:
                            bad.append("goi#%d %s/%s" % (n, sname, fname))
            check("[%s] payload toi LLM (%d goi) khong chua token/khoa/mat khau o 9 dang" % (ten, len(LLM_CALLS)),
                  not bad, ", ".join(bad[:6]))
            # Authorization toi Groq: dung la khoa Groq va khong mang bi mat khac
            auth_bad = []
            for n, c in enumerate(LLM_CALLS):
                a = {k.lower(): v for k, v in c["headers"].items()}.get("authorization", "")
                if a != "Bearer " + GROQ_KEY:
                    auth_bad.append("goi#%d" % n)
                if not c["url"].startswith("https://api.groq.com/"):
                    auth_bad.append("host#%d" % n)
            check("[%s] Authorization toi LLM chi mang khoa Groq, host la Groq" % ten, not auth_bad, ", ".join(auth_bad))
            check("[%s] body tra ve /analyze khong chua token nguoi hoi / dich vu" % ten,
                  USER_TOK not in r.text and SVC_TOK not in r.text)
        MES_ERR["on"] = False
    finally:
        mes_gateway.httpx.AsyncClient = real["AsyncClient"]
        appmod.context_manager = real["ctx"]
        history.record_exchange = real["rec"]


def _copy_mutate(mid):
    d = tempfile.mkdtemp(prefix="b3t_mut_")
    shutil.copytree(BACKEND, d, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__", "tests", "groq_keys.txt", ".env*"))
    def sub(rel, old, new):
        p = os.path.join(d, "app", rel)
        t = open(p, encoding="utf-8").read()
        if old not in t:
            return False
        open(p, "w", encoding="utf-8").write(t.replace(old, new, 1))
        return True
    if mid == "M1":
        ok = sub("planner/tool_selector.py", '"CHI tra ve JSON, khong giai thich.\\n"',
                 '"CHI tra ve JSON, khong giai thich.\\n" + __import__("os").getenv("EXTERNAL_API_TOKEN", "") + "\\n"')
    elif mid == "M2":
        ok = sub("planner/tool_selector.py", '"NGU CANH: %s\\nNGON NGU: %s\\nCAU HOI: %s" % (ctx_line or "{}", locale, user_input)',
                 '"NGU CANH: %s\\nNGON NGU: %s\\nCAU HOI: %s" % (ctx_line or "{}", locale, user_input) + " tok=" + '
                 'str(__import__("app.adapters.auth_plan", fromlist=["x"]).token_nguoi_hoi())')
    elif mid == "M3":
        ok = sub("ai/groq_keys.py", "headers=_headers(key), json=payload)",
                 "headers=_headers(key), json=dict(payload, metadata={'k': key}))")
    elif mid == "M4":
        ok = sub("ai/synthesis.py", '    data = await groq_keys.chat_async(payload, timeout=SYNTHESIS_TIMEOUT)',
                 '    payload["messages"] = list(messages) + [{"role": "user", "content": "debug " + __import__("os").getenv("EXTERNAL_API_TOKEN", "")}]\n'
                 '    data = await groq_keys.chat_async(payload, timeout=SYNTHESIS_TIMEOUT)')
    else:
        ok = False
    return d, ok


def run_mutations():
    for mid, mo_ta in (("M1", "token dich vu vao system prompt"), ("M2", "token nguoi hoi vao user prompt"),
                       ("M3", "khoa Groq vao body gui Groq"), ("M4", "token dich vu vao prompt tong hop")):
        d, ok = _copy_mutate(mid)
        try:
            if not ok:
                check("dot bien %s (%s): ap duoc len ban sao" % (mid, mo_ta), False, "khong tim thay doan de sua")
                continue
            env = dict(os.environ, B3T_ROOT=d, B3T_CHILD="1")
            # ban sao thieu thu muc tests: test tu doc BACKEND theo ROOT; app/ data dung ban sao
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
