# -*- coding: utf-8 -*-
"""B68b vong 2: khoa chong gui dup phai gom MOI dau vao lam doi ket qua; notice dang_xu_ly dung hop dong v2.

0 Groq / MES / DB / Redis that: Redis gia trong bo nho (mot event loop -> thao tac nguyen tu nhu Redis that),
/analyze THAT (lop boc analyze + chong_gui_dup), _analyze_chinh thay bang ban gia co tre de hai luot chong nhau.
Dot bien chay ngay trong bo (bo factoryCode khoi van tay, bo response_version khoi notice) -> phai DO.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import io
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-b68b-kc"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "false", "DW_READ_ENABLED": "false",
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tok-b68b-kc", "DATABASE_ENABLED": "false",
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
_gom = None  # dot bien: gom ten ca sai thay vi in


def check(name, cond, got=None):
    global fails, n_ca
    if _gom is not None:
        if not cond:
            _gom.append(name)
        return
    n_ca += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "| %r" % (got,))


class FakeRedis:
    """Du cac lenh chong_gui_dup dung. Bo qua TTL (moi ca dung sid rieng)."""

    def __init__(self):
        self.kv = {}

    async def set(self, k, v, nx=False, ex=None):
        if nx and k in self.kv:
            return None
        self.kv[k] = v
        return True

    async def get(self, k):
        return self.kv.get(k)

    async def exists(self, k):
        return 1 if k in self.kv else 0

    async def expire(self, k, s):
        return k in self.kv

    async def delete(self, *ks):
        for k in ks:
            self.kv.pop(k, None)


R = FakeRedis()
CALLS = []
DELAY = {}
RID = [0]


async def fake_chinh(request, authorization=None):
    body = await request.json()
    ctx = body.get("context") or {}
    q = body["input"]
    tok = ctx.get("mesToken") or request.headers.get("x-mes-token")
    CALLS.append((q, ctx.get("factoryCode"), ctx.get("locale"), tok))
    await asyncio.sleep(DELAY.get(q, 0.6))
    RID[0] += 1
    if q.startswith("CU "):  # nhanh cu tra payload khong phai v2
        return JSONResponse(status_code=200, content={"chat_text": "cu", "f": ctx.get("factoryCode")})
    tl = "tra loi %s | f=%s | l=%s | t=%s | g=%s" % (q, ctx.get("factoryCode"), ctx.get("locale"), tok,
                                                    ctx.get("ten_goi"))
    return JSONResponse(status_code=200, content={
        "response_version": 2, "request_id": "rid%06d" % RID[0], "session_id": ctx.get("session_id"),
        "blocks": [{"type": "text", "format": "markdown", "content": tl}], "usage": {}, "chat_text": tl})


H = {"Authorization": "Bearer " + API_KEY}


def post(c, q, sid, user="nguoi.a@dongjin.vn", fac="TMS", loc="vi", tok=None, hdr_tok=None, them=None):
    ctx = {"session_id": sid, "locale": loc}
    if user:
        ctx["userId"] = user
    if fac:
        ctx["factoryCode"] = fac
    if tok:
        ctx["mesToken"] = tok
    ctx.update(them or {})
    h = dict(H)
    if hdr_tok:
        h["x-mes-token"] = hdr_tok
    r = goi_analyze(c, "/analyze", khong_token=not tok, json={"input": q, "context": ctx}, headers=h)
    try:
        return r.status_code, r.json()
    except Exception:  # noqa: BLE001
        return r.status_code, {}


def doi(*jobs):
    """jobs: (tre, kwargs) -> hai/ba luot chong nhau."""
    def boc(j):
        time.sleep(j[0])
        return post(**j[1])
    with ThreadPoolExecutor(len(jobs)) as ex:
        return [f.result() for f in [ex.submit(boc, j) for j in jobs]]


def ca_don_vi():
    vt = CD.van_tay_ngu_canh
    base = {"session_id": "s", "userId": "u", "locale": "vi", "factoryCode": "TMS", "mesToken": "tokA"}
    v0 = vt(base, "vi", None, "Bearer k")
    for ten, doi_ in [("factoryCode", {"factoryCode": "DJVN"}), ("locale ctx", {"locale": "en"}),
                      ("mesToken", {"mesToken": "tokB"}), ("mes_token them", {"mes_token": "tokA"}),
                      ("token", {"token": "x"}), ("ten_goi", {"ten_goi": ["T695201-PB1-A"]}),
                      ("debug", {"debug": True}), ("truong la FE them", {"plantArea": "A"})]:
        check("van tay doi theo %s" % ten, vt(dict(base, **doi_), "vi", None, "Bearer k") != v0, ten)
    check("van tay doi theo locale chuan hoa", vt(base, "en", None, "Bearer k") != v0)
    check("van tay doi theo header x-mes-token", vt(base, "vi", "tokH", "Bearer k") != v0)
    check("van tay doi theo Authorization", vt(base, "vi", None, "Bearer k2") != v0)
    dao = dict(reversed(list(base.items())))
    check("van tay khong phu thuoc thu tu khoa", vt(dao, "vi", None, "Bearer k") == v0)
    check("van tay on dinh", vt(dict(base), "vi", None, "Bearer k") == v0)
    # context la / gia tri khong dump duoc -> khong no, van khac nhau
    check("context khong phai dict khong no", isinstance(vt(None, "vi"), str) and isinstance(vt("x"), str))
    check("gia tri la (set/bytes) khong no", isinstance(vt({"a": {1, 2}, "b": b"\xff"}, "vi"), str))
    k = CD.khoa_dup("s", "u", "ton kho", v0)
    check("khoa_dup khong mang token tho", "tokA" not in k and "Bearer" not in k, k)
    check("khoa_dup khac khi khac ngu canh", k != CD.khoa_dup("s", "u", "ton kho", vt(base, "en")))
    check("khoa_dup 3 tham so van dung (goi cu)", CD.khoa_dup("s", "u", "x").startswith("sun:dup:"))
    check("khoa_dup gop hoa/thuong/khoang trang",
          CD.khoa_dup("s", "u", " Ton  KHO ", v0) == CD.khoa_dup("s", "u", "ton kho", v0))


def ca_notice():
    for loc, chu in (("en", "working"), ("ko", "처리"), ("vi", "đang xử lý"), ("en-US", "working"),
                     ("fr", "working"), (None, "đang xử lý")):
        p = CD._notice_payload(loc, "rid-cu", "sid-1")
        # B106: [text (chu cua notice), notice] -> lay notice theo loai
        bl = [x for x in p.get("blocks") or [] if x.get("type") == "notice"] or [{}]
        check("notice %s: response_version 2" % loc, p.get("response_version") == 2, sorted(p))
        check("notice %s: chat_text = message" % loc, p.get("chat_text") and p.get("chat_text") == bl[0].get("message")
              and chu in p["chat_text"], p.get("chat_text"))
        check("notice %s: request_id moi, khac luot dang chay" % loc,
              bool(p.get("request_id")) and p.get("request_id") != "rid-cu", p.get("request_id"))
        check("notice %s: du khoa v2 (session_id, blocks, usage)" % loc,
              p.get("session_id") == "sid-1" and bl[0].get("type") == "notice" and bl[0].get("code") == "dang_xu_ly"
              and isinstance(p.get("usage"), dict), p)
    a, b = CD._notice_payload("vi", None, "s"), CD._notice_payload("vi", None, "s")
    check("notice: hai lan hai request_id", a["request_id"] != b["request_id"])


def ca_api(c):
    import secrets
    sid = lambda t: "b68bkc-%s-%s" % (t, secrets.token_hex(3))  # noqa: E731

    s = sid("dup")
    n0 = len(CALLS)
    (s1, b1), (s2, b2) = doi((0, dict(c=c, q="san luong hom nay", sid=s)),
                             (0.2, dict(c=c, q="san luong hom nay", sid=s)))
    check("API cung moi truong: 1 lan chay, cung request_id", len(CALLS) - n0 == 1 and s1 == s2 == 200
          and b1.get("request_id") == b2.get("request_id"), (len(CALLS) - n0, b1.get("request_id"), b2.get("request_id")))

    cases = [
        ("factoryCode", dict(fac="TMS"), dict(fac="DJVN"), "f=DJVN"),
        ("locale", dict(loc="vi"), dict(loc="en"), "l=en"),
        ("mesToken cung user", dict(tok="tokA"), dict(tok="tokB"), "t=tokB"),
        ("mesToken khong userId", dict(user=None, tok="tokX"), dict(user=None, tok="tokY"), "t=tokY"),
        ("header x-mes-token", dict(hdr_tok="hX"), dict(hdr_tok="hY"), "t=hY"),
        ("ten_goi", dict(them={"ten_goi": ["A1"]}), dict(them={"ten_goi": ["B2"]}), "g=['B2']"),
    ]
    for ten, k1, k2, mong in cases:
        s = sid("k")
        q = "cau %s" % ten
        n0 = len(CALLS)
        (_, b1), (st2, b2) = doi((0, dict(c=c, q=q, sid=s, **k1)), (0.2, dict(c=c, q=q, sid=s, **k2)))
        check("API khac %s: chay 2 lan, luot 2 nhan ket qua cua chinh no" % ten,
              len(CALLS) - n0 == 2 and st2 == 200 and mong in str(b2.get("chat_text")),
              (len(CALLS) - n0, b2.get("chat_text")))

    # payload khong dung hop dong v2 -> khong phat lai cho luot dup (luot dup chay that)
    s = sid("cu")
    n0 = len(CALLS)
    doi((0, dict(c=c, q="CU a", sid=s)), (0.2, dict(c=c, q="CU a", sid=s)))
    check("payload khong v2 khong duoc luu de phat lai", len(CALLS) - n0 == 2, len(CALLS) - n0)

    # moi gia tri phat lai tu Redis deu la v2
    xau = [v for k, v in R.kv.items() if k.endswith(":kq") and json.loads(v).get("response_version") != 2]
    check("moi payload luu trong Redis la v2", not xau, xau[:1])
    tho = [k for k, v in R.kv.items() if any(t in k or t in str(v) for t in ("tokA", "tokB", "tokX", "tokY",
                                                                            "hX", "hY", API_KEY))]
    # chat_text cua ban gia co in token (gia lap nhanh lo) — chi kiem KHOA va gia tri khoa chinh (rid), khong kiem :kq
    tho = [k for k in tho if not k.endswith(":kq")]
    check("Redis: khoa / gia tri khoa chinh khong mang token tho", not tho, tho[:1])

    # notice qua API: luot 1 cham hon cua so cho
    real = CD.CHO_TOI_DA
    CD.CHO_TOI_DA = 0.5
    try:
        s = sid("nt")
        DELAY["what is output today"] = 1.5
        (s1, b1), (s2, b2) = doi((0, dict(c=c, q="what is output today", sid=s, loc="en")),
                                 (0.2, dict(c=c, q="what is output today", sid=s, loc="en")))
    finally:
        CD.CHO_TOI_DA = real
    bl = [x for x in b2.get("blocks") or [] if x.get("type") == "notice"] or [{}]
    check("API notice: v2 + chat_text + request_id moi", s2 == 200 and bl[0].get("code") == "dang_xu_ly"
          and b2.get("response_version") == 2 and "working" in str(b2.get("chat_text"))
          and b2.get("request_id") and b2.get("request_id") != b1.get("request_id"), b2)


def dot_bien(c):
    global _gom
    real_vt, real_np = CD.van_tay_ngu_canh, CD._notice_payload

    def vt_bo_fac(context, *a):
        if isinstance(context, dict):
            context = {k: v for k, v in context.items() if k != "factoryCode"}
        return real_vt(context, *a)

    def np_bo_rv(*a):
        p = real_np(*a)
        p.pop("response_version", None)
        return p

    for ten, attr, fn, chay in (("bo factoryCode khoi van tay", "van_tay_ngu_canh", vt_bo_fac, lambda: ca_api(c)),
                                ("bo response_version khoi notice", "_notice_payload", np_bo_rv, ca_notice)):
        _gom = []
        setattr(CD, attr, fn)
        try:
            chay()
        finally:
            setattr(CD, attr, real_vt if attr == "van_tay_ngu_canh" else real_np)
            g, _gom = _gom, None
        check("DOT BIEN '%s' lam DO" % ten, bool(g), g)


real_redis, real_chinh = CD._redis, appmod._analyze_chinh
try:
    CD._redis = lambda: R
    appmod._analyze_chinh = fake_chinh
    ca_don_vi()
    ca_notice()
    with TestClient(appmod.app, raise_server_exceptions=False) as c:
        ca_api(c)
        dot_bien(c)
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
