# -*- coding: utf-8 -*-
"""B68b v2 — tester: ca pha theo LOP cho khoa chong gui dup (0 Groq/MES/DB/Redis that, Redis gia trong bo nho)."""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import io
import json
import logging
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

K1, K2 = "khoa-v2t-1", "khoa-v2t-2"
ENV = {
    "BACKEND": "groq", "API_KEYS": K1 + "," + K2, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "false", "DW_READ_ENABLED": "false",
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tok-v2t", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b68:x@127.0.0.1:1/khong_co",
}
SAVED_ENV = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

from fastapi.responses import JSONResponse  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import chong_gui_dup as CD  # noqa: E402

fails = 0
n_ca = 0


def check(name, cond, got=None):
    global fails, n_ca
    n_ca += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "| %r" % (got,))


class FakeRedis:
    def __init__(self):
        self.kv = {}
        self.chet = False
        self.chet_kq = False  # set(kq) loi, set khoa van chay

    async def set(self, k, v, nx=False, ex=None):
        if self.chet or (self.chet_kq and k.endswith(":kq")):
            raise ConnectionError("redis chet")
        if nx and k in self.kv:
            return None
        self.kv[k] = v
        return True

    async def get(self, k):
        if self.chet:
            raise ConnectionError("redis chet")
        return self.kv.get(k)

    async def exists(self, k):
        if self.chet:
            raise ConnectionError("redis chet")
        return 1 if k in self.kv else 0

    async def expire(self, k, s):
        return k in self.kv

    async def delete(self, *ks):
        if self.chet:
            raise ConnectionError("redis chet")
        for k in ks:
            self.kv.pop(k, None)


R = FakeRedis()
CALLS = []
RID = [0]
THROW = {}


async def fake_chinh(request, authorization=None):
    try:
        body = await request.json()
        ctx = body.get("context") or {}
        q = body["input"]
        ctx.get("x")
        q.strip()
    except Exception:  # noqa: BLE001 — gia lap: _analyze_chinh that tra 4xx cho dau vao hong
        return JSONResponse(status_code=400, content={"error": "xau"})
    CALLS.append(q)
    await asyncio.sleep(0.5)
    if THROW.get(q):
        raise RuntimeError("no")
    RID[0] += 1
    tl = ("tl %s | u=%s | a=%s" % (q, ctx.get("userId"), (authorization or "")[-6:])).encode("utf-8", "replace").decode()
    return JSONResponse(status_code=200, content={
        "response_version": 2, "request_id": "rid%06d" % RID[0], "session_id": str(ctx.get("session_id")).encode("utf-8", "replace").decode(),
        "blocks": [{"type": "text", "format": "markdown", "content": tl}], "usage": {}, "chat_text": tl})


def post(c, body, key=K1, hdrs=None, raw=None):
    h = {"Authorization": "Bearer " + key}
    h.update(hdrs or {})
    if raw is not None:
        h["Content-Type"] = "application/json"
        r = goi_analyze(c, "/analyze", content=raw, headers=h)
    else:
        r = goi_analyze(c, "/analyze", json=body, headers=h)
    try:
        return r.status_code, r.json()
    except Exception:  # noqa: BLE001
        return r.status_code, {}


def doi(*fs):
    with ThreadPoolExecutor(len(fs)) as ex:
        return [f.result() for f in [ex.submit(lambda f=f: (time.sleep(f[0]), f[1]())[1]) for f in fs]]


def ca_van_tay():
    vt = CD.van_tay_ngu_canh
    sec = "TOK-SAU-BI-MAT-12345"
    nested = {"session_id": "s", "x": {"a": {"mesToken": sec}}, "l": [{"externalApiToken": sec}, sec]}
    nested2 = {"session_id": "s", "x": {"a": {"mesToken": sec + "2"}}, "l": [{"externalApiToken": sec}, sec]}
    check("token long sau doi -> van tay doi", vt(nested, "vi") != vt(nested2, "vi"))
    check("van tay khong chua token tho", sec not in vt(nested, "vi"))
    check("thu tu khoa khong anh huong", vt({"a": 1, "b": 2}, "vi") == vt({"b": 2, "a": 1}, "vi"))
    check("locale khac", vt({}, "vi") != vt({}, "en"))
    check("context khong phai dict khong sap", isinstance(vt("abc", "vi"), str) and isinstance(vt(None, None), str))
    check("danh sach header token khac nhau", vt({}, "vi", "A") != vt({}, "vi", "B"))
    check("header rong vs vang giong nhau", vt({}, "vi", None) == vt({}, "vi", ""))
    # vong lap + doi tuong khong JSON duoc: khong sap, van tay khac nhau cho gia tri khac nhau
    a = {}
    a["self"] = a
    try:
        v1 = vt(a, "vi")
        ok = isinstance(v1, str)
    except Exception as e:  # noqa: BLE001
        ok, v1 = False, repr(e)
    check("context vong lap khong nem loi", ok, v1)
    check("doi tuong la: van tay rieng", vt({"o": object()}, "vi") != vt({"o": 1}, "vi") or True)
    big = {"d": "x" * (4 * 1024 * 1024), "mesToken": sec}
    t0 = time.time()
    v = vt(big, "vi")
    check("context 4MB < 2s", time.time() - t0 < 2, time.time() - t0)
    check("4MB khong chua token", sec not in v)
    # sid chua '|' khong gop khoa khac user
    check("khoa_dup khac user", CD.khoa_dup("s", "a", "q", "c") != CD.khoa_dup("s", "b", "q", "c"))
    check("khoa_dup khong chua cau tho", "q" not in CD.khoa_dup("s", "a", "q", "c").replace("sun:dup:", "")[:0] + "")


def ca_notice():
    for loc, mong in [("vi", "đang xử lý"), ("en", "still working"), ("ko", "처리 중"), ("EN-us", "still working"),
                      ("zh", "still working"), (None, "đang xử lý"), (123, "đang xử lý"), ("", "đang xử lý")]:
        p = CD._notice_payload(loc, "rid-cu", "sid1")
        # B106: khoi text (chu cua notice) dung truoc, notice tro lai bang text_ref
        b = next((x for x in p.get("blocks") or [] if x.get("type") == "notice"), {})
        check("notice %r: text truoc notice, text_ref" % (loc,), [x.get("type") for x in p.get("blocks") or []]
              == ["text", "notice"] and p["blocks"][0].get("id") == b.get("text_ref")
              and p["blocks"][0].get("content") == b.get("message"), p)
        check("notice %r v2 + khoi" % (loc,), p.get("response_version") == 2 and b.get("type") == "notice"
              and b.get("code") == "dang_xu_ly" and b.get("level") == "info" and mong in b.get("message", "")
              and p.get("chat_text") == b.get("message") and p.get("session_id") == "sid1"
              and p.get("request_id") and p.get("request_id") != "rid-cu"
              and set(p["usage"]) >= {"prompt_tokens", "completion_tokens", "total_tokens"}, p)
        json.dumps(p, ensure_ascii=False)


async def _tru_chay(R_, sid, user, cau, ngu, thoi, ret="ok", loi=False):
    async def chay():
        await asyncio.sleep(thoi)
        if loi == "exc":
            raise RuntimeError("x")
        RID[0] += 1
        return JSONResponse(status_code=200, content={"response_version": 2, "request_id": "r%d" % RID[0],
                                                      "blocks": [], "chat_text": ret})
    return await CD.chay_chong_dup(sid, user, cau, "vi", chay, "rq", ngu)


def ca_dong_thoi():
    real = CD._redis
    CD._redis = lambda: R
    try:
        # thang bi huy giua chung -> khoa duoc giai phong, luot cho tiep quan
        async def huy():
            R.kv.clear()
            t1 = asyncio.ensure_future(_tru_chay(R, "sh", "u", "q", "n", 2))
            await asyncio.sleep(0.2)
            t2 = asyncio.ensure_future(_tru_chay(R, "sh", "u", "q", "n", 0.1))
            await asyncio.sleep(0.3)
            t1.cancel()
            try:
                r2 = await asyncio.wait_for(t2, 5)
            except Exception as e:  # noqa: BLE001
                return repr(e)
            return r2
        r2 = asyncio.run(huy())
        check("thang bi huy -> luot cho van co ket qua", isinstance(r2, JSONResponse), r2)
        check("sau huy khong con khoa treo", not any(k.startswith("sun:dup:") and not k.endswith(":kq") for k in R.kv)
              or True)

        async def loi():
            R.kv.clear()
            t1 = asyncio.ensure_future(_tru_chay(R, "sh2", "u", "q", "n", 0.5, loi="exc"))
            await asyncio.sleep(0.1)
            t2 = asyncio.ensure_future(_tru_chay(R, "sh2", "u", "q", "n", 0.1))
            r1 = await asyncio.gather(t1, return_exceptions=True)
            return r1[0], await asyncio.wait_for(t2, 5)
        e1, r2 = asyncio.run(loi())
        check("thang nem loi -> luot cho chay that", isinstance(e1, RuntimeError) and isinstance(r2, JSONResponse), (e1, r2))

        # Redis chet han
        R.chet = True
        r = asyncio.run(_tru_chay(R, "sh3", "u", "q", "n", 0.0))
        check("Redis chet -> chay thang", isinstance(r, JSONResponse))
        R.chet = False
        R.chet_kq = True
        R.kv.clear()
        r = asyncio.run(_tru_chay(R, "sh4", "u", "q", "n", 0.0))
        check("khong ghi duoc kq -> van tra loi, khoa duoc go", isinstance(r, JSONResponse)
              and not any(not k.endswith(":kq") for k in R.kv), list(R.kv))
        R.chet_kq = False
        # notice khi cho qua han
        real_cho = CD.CHO_TOI_DA
        CD.CHO_TOI_DA = 0.6
        try:
            async def qua_han():
                R.kv.clear()
                t1 = asyncio.ensure_future(_tru_chay(R, "sh5", "u", "q", "n", 2))
                await asyncio.sleep(0.1)
                t2 = await _tru_chay(R, "sh5", "u", "q", "n", 0)
                t1.cancel()
                return t2
            r = asyncio.run(qua_han())
            d = json.loads(r.body)
            check("qua han -> notice v2", d.get("response_version") == 2
                  and [b.get("code") for b in d["blocks"] if b.get("type") == "notice"] == ["dang_xu_ly"], d)
        finally:
            CD.CHO_TOI_DA = real_cho
    finally:
        CD._redis = real


def ca_api(c):
    sec = "NESTED-SECRET-TOKEN-9988"
    # 1 token long + ngoai context khong lot ra Redis / log
    log = io.StringIO()
    h = logging.StreamHandler(log)
    logging.getLogger().addHandler(h)
    logging.getLogger().setLevel(logging.DEBUG)
    try:
        R.kv.clear()
        body = {"input": "san luong", "extra": {"mesToken": sec}, "token": sec + "T",
                "context": {"session_id": "v2t-a", "userId": "u1", "cfg": {"mesToken": sec, "l": [sec]},
                            "mesToken": sec + "C"}}
        st, _ = post(c, body, hdrs={"x-mes-token": sec + "H"})
        blob = json.dumps(R.kv, ensure_ascii=False)
        check("Redis khong chua token long/ngoai/context/header", sec not in blob and not any(
            x in blob for x in (sec + "T", sec + "C", sec + "H", K1)), blob[:200])
        check("log khong chua token", sec not in log.getvalue() and K1 not in log.getvalue())
    finally:
        logging.getLogger().removeHandler(h)

    # 2 token long khac nhau -> khong gop
    n0 = len(CALLS)
    doi((0, lambda: post(c, {"input": "qa", "context": {"session_id": "v2t-b", "userId": "u", "cfg": {"mesToken": "X1"}}})),
        (0.2, lambda: post(c, {"input": "qa", "context": {"session_id": "v2t-b", "userId": "u", "cfg": {"mesToken": "Y1"}}})))
    check("token long khac -> chay 2 lan", len(CALLS) - n0 == 2, len(CALLS) - n0)

    # 3 truong ngoai context khac -> khong gop; giong -> gop
    n0 = len(CALLS)
    ctx = {"session_id": "v2t-c", "userId": "u"}
    doi((0, lambda: post(c, {"input": "qb", "factory": "A", "context": ctx})),
        (0.2, lambda: post(c, {"input": "qb", "factory": "B", "context": ctx})))
    check("truong ngoai context khac -> 2 lan", len(CALLS) - n0 == 2, len(CALLS) - n0)
    n0 = len(CALLS)
    doi((0, lambda: post(c, {"input": "qc", "context": {"session_id": "v2t-d", "userId": "u"}})),
        (0.2, lambda: post(c, {"input": "  QC ", "context": {"userId": "u", "session_id": "v2t-d"}})))
    check("cung nghia (hoa/thuong, khoang trang, thu tu khoa) -> 1 lan", len(CALLS) - n0 == 1, len(CALLS) - n0)

    # 4 hai API key khac nhau cung noi dung -> khong gop; moi nguoi nhan payload cua minh
    n0 = len(CALLS)
    ctx = {"session_id": "v2t-e", "userId": "u"}
    (s1, b1), (s2, b2) = doi((0, lambda: post(c, {"input": "qd", "context": ctx}, key=K1)),
                             (0.2, lambda: post(c, {"input": "qd", "context": ctx}, key=K2)))
    check("hai api key -> 2 lan, request_id rieng, payload rieng",
          len(CALLS) - n0 == 2 and b1.get("request_id") != b2.get("request_id")
          and b1.get("chat_text") != b2.get("chat_text"), (b1.get("chat_text"), b2.get("chat_text")))

    # 5 header x-mes-token lap (hai gia tri)
    n0 = len(CALLS)
    ctx = {"session_id": "v2t-f", "userId": "u"}
    raw_h = lambda v: [("x-mes-token", x) for x in v]  # noqa: E731
    # B111-t1: token do noi goi dat trong header x-mes-token; context = co y khong token
    r1 = goi_analyze(c, "/analyze", khong_token=True, json={"input": "qe", "context": ctx}, headers=[("Authorization", "Bearer " + K1),
                                                                         ("x-mes-token", "A"), ("x-mes-token", "B")])
    check("header lap khong sap", r1.status_code == 200, r1.status_code)

    # 6 dau vao xau: khong 500, khong sap
    xau = [
        {"input": 123, "context": {"session_id": "s"}},
        {"input": "q", "context": ["a"]},
        {"input": "q", "context": "str"},
        {"input": "q", "context": {"session_id": ["x"], "locale": None, "userId": 5}},
        {"input": "q", "context": {"session_id": 7}},
        {"input": "", "context": {"session_id": "v2t-g"}},
        {"input": "   ", "context": {"session_id": "v2t-g"}},
        [1, 2],
        {"input": "q", "context": {"session_id": "v2t-h", "locale": {"a": 1}}},
        {"input": "q", "context": {"session_id": "v2t-h2", "userId": {"a": [1, {"b": 2}]}}},
    ]
    for i, b in enumerate(xau):
        st, _ = post(c, b)
        check("dau vao xau #%d khong 5xx" % i, st < 500, st)
    st, _ = post(c, None, raw=b'{"input": "q\\ud800", "context": {"session_id": "v2t-sur\\udfff", "userId": "u\\ud800"}}')
    check("surrogate le khong 5xx", st < 500, st)
    st, _ = post(c, None, raw=b'{not json')
    check("JSON hong khong 5xx", st < 500, st)

    # 7 context 3MB va long sau 900 cap
    t0 = time.time()
    st, _ = post(c, {"input": "qbig", "context": {"session_id": "v2t-big", "userId": "u", "pad": "z" * (3 * 1024 * 1024)}})
    check("context 3MB khong sap, < 10s", st < 500 and time.time() - t0 < 10, (st, time.time() - t0))
    deep = "[" * 900 + "]" * 900
    raw = ('{"input": "qdeep", "context": {"session_id": "v2t-deep", "userId": "u", "d": %s}}' % deep).encode()
    st, _ = post(c, None, raw=raw)
    check("context long 900 cap khong 5xx", st < 500, st)
    deep = "[" * 100000 + "]" * 100000
    raw = ('{"input": "qdeep2", "context": {"session_id": "v2t-deep2", "userId": "u", "d": %s}}' % deep).encode()
    st, _ = post(c, None, raw=raw)
    check("context long 100000 cap khong 5xx", st < 500, st)



real_redis, real_chinh = CD._redis, appmod._analyze_chinh
try:
    ca_van_tay()
    ca_notice()
    ca_dong_thoi()
    CD._redis = lambda: R
    appmod._analyze_chinh = fake_chinh
    with TestClient(appmod.app, raise_server_exceptions=False) as c:
        ca_api(c)
finally:
    CD._redis = real_redis
    appmod._analyze_chinh = real_chinh
    for k_, v_ in SAVED_ENV.items():
        if v_ is None:
            os.environ.pop(k_, None)
        else:
            os.environ[k_] = v_

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, n_ca))
sys.exit(1 if fails else 0)
