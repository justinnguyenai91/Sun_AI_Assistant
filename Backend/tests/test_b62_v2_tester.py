# -*- coding: utf-8 -*-
"""B62-v2 tester — ca pha them cho luat H72=b (token MES hong -> no_permission, khong bao gio token dich vu).

Qua /analyze that (TestClient) + httpx.MockTransport (host .invalid): 0 Groq, 0 MES that.
  1 phien nhieu luot: luot 1 token dung, luot 2 hong -> no_permission; luot 3 khong token -> B111: mes_login_required,
    0 luot MES (truoc: DV) (khong giu token cu)
  2 cache gateway: token A roi token B / DV / hong khong nhan du lieu hoac header cua A
  3 hai request song song token dung / hong
  4 header X-Mes-Token hoa/thuong khac nhau; token 64KB; chuoi "null"/"undefined"/"None"; JWT co . _ - =
  5 loai cau hoi (chao hoi, hoi sau, truy vet, ton kho, tieng Anh/Han) + token hong -> no_permission, 0 luot MES
  6 thong diep no_permission khong lo token, vi/en/ko
Chay tu Backend: python tests/test_b62_v2_tester.py
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import io
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

SVC = "SVC-dich-vu-b62v2-khong-phai-nguoi-hoi"
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC, "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": "khoa-api-sun-b62v2", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "false", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b62:x@127.0.0.1:1/khong_co",
})
for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + ["MES_API_TOKEN"]:
    os.environ.pop(_k, None)
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx  # noqa: E402

CAP = []
fails = 0
total = 0


def mau(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
    print(("XANH " if cond else "DO   ") + name[:230])


async def _handler(req):
    await asyncio.sleep(0.002)
    CAP.append({"path": req.url.path, "auth": req.headers.get("authorization")})
    return httpx.Response(200, json={"data": {"content": [{"lineCode": "L1", "orderQty": 7}], "totalPages": 1,
                                              "totalElements": 1}})


_Goc = httpx.AsyncClient
httpx.AsyncClient = lambda *a, **kw: _Goc(*a, **{**{k: v for k, v in kw.items() if k != "transport"},
                                                 "transport": httpx.MockTransport(_handler)})

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway, mes_token, oee_service, supply_service  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402

API_KEY = os.environ["API_KEYS"]
DV = "Bearer " + SVC
CAU = "sản lượng theo line TMS từ 01/10/2026 đến 05/10/2026"
INTENT = ["statistic"]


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


async def _cam(payload, timeout):
    raise RuntimeError("b62v2: khong Groq")


async def _intent(query):
    return {"intent": INTENT[0], "source": "b62v2"}


async def _none(**kw):
    return None


async def _pt(**kw):
    return "nhan xet gia"


PL = []
_goc_exec = appmod.planner.execute


async def _spy(req):
    PL.append(1)
    return await _goc_exec(req)


groq_keys.has_keys = lambda: True
groq_keys.chat_async = _cam
appmod.intent_parser.parse = _intent
synthesis.generate_analysis = _pt
appmod.context_manager = _Ctx()
history.record_exchange = _none
llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
appmod.planner.execute = _spy
client = TestClient(appmod.app, raise_server_exceptions=False)


def xoa():
    mes_gateway._mem_cache.clear()
    mes_gateway._flight_locks.clear()
    mes_gateway._semaphore = None
    supply_service._token_cache.clear()
    if oee_service._service is not None:
        oee_service._service._cache.clear()


def hoi(ctx_tok=None, cau=CAU, sid=None, locale="vi", giu_cache=False, intent="statistic"):
    if not giu_cache:
        xoa()
    CAP.clear()
    PL.clear()
    INTENT[0] = intent
    ctx = {"locale": locale, "factoryCode": "TMS"}
    ctx.update(ctx_tok or {})
    body = {"input": cau, "context": ctx}
    if sid:
        body["session_id"] = sid
    # B111-t1: token do noi goi dat trong ctx_tok; ctx_tok rong = co y khong token
    r = goi_analyze(client, "/analyze", khong_token=True, json=body, headers={"Authorization": "Bearer " + API_KEY})
    try:
        b = r.json()
    except Exception:  # noqa: BLE001
        b = {"_http": r.status_code}
    return r.status_code, b, list(CAP), bool(PL), r.text


PO = "/productionOrder/search"


def auths(cap):
    """Chi luot san luong cua nguoi hoi. OEE ghep (_attach_real_oee) dung token DV la co y (chu SP 11/10) nen bo qua."""
    return sorted({str(c["auth"]) for c in cap if c["path"] == PO})


def auths_all(cap):
    return sorted({str(c["auth"]) for c in cap})


def hong_ok(nhan, ctx_tok, **kw):
    code, b, cap, chay, raw = hoi(ctx_tok, **kw)
    mau("%s: no_permission, 0 luot MES, planner khong chay (http=%s err=%s luot=%d %s)"
        % (nhan, code, b.get("error"), len(cap), auths(cap)),
        code == 200 and b.get("error") == "no_permission" and not cap and not chay)
    return b, raw


# ---------------------------------------------------------------- 1. phien nhieu luot
SID = "b62v2-phien-1"
code, b, cap, chay, _ = hoi({"mesToken": "TOK-A-luot1"}, sid=SID)
mau("1 luot 1 token dung: luot MES mang Bearer TOK-A-luot1 (%s)" % auths(cap), auths(cap) == ["Bearer TOK-A-luot1"])
b, _ = hong_ok("1 luot 2 (cung phien) token hong", {"mesToken": "TOK abc"}, sid=SID, giu_cache=True)
code, b, cap, chay, _ = hoi({}, sid=SID, giu_cache=True)
# B111 (doi ky vong, chu SP 25/10): khong token -> mes_login_required, 0 luot MES (truoc: chi token DV)
mau("1 luot 3 khong token (cung phien, giu cache): mes_login_required, 0 luot MES, khong TOK-A (err=%s %s)"
    % (b.get("error"), auths_all(cap)), b.get("error") == "mes_login_required" and not cap)
code, b, cap, chay, _ = hoi({"mesToken": "TOK-B-luot4"}, sid=SID, giu_cache=True)
mau("1 luot 4 token B: chi Bearer TOK-B-luot4 (%s)" % auths(cap), auths(cap) == ["Bearer TOK-B-luot4"])
hong_ok("1 luot 5 hong dang mes_token (snake) sau token dung", {"mes_token": 123456}, sid=SID, giu_cache=True)

# ---------------------------------------------------------------- 2. cache gateway giua cac token
hoi({"mesToken": "TOK-A-cache"})
code, b, cap, chay, _ = hoi({"mesToken": "TOK-B-cache"}, giu_cache=True)
mau("2 cache: A roi B (khong xoa cache) -> B goi MES bang token B, khong an cache cua A (%s)" % auths(cap),
    bool(cap) and auths(cap) == ["Bearer TOK-B-cache"])
code, b, cap, chay, _ = hoi({}, giu_cache=True)
# B111 (doi ky vong): khong token -> 0 luot MES, khong du lieu cache A/B (truoc: DV goi MES that)
mau("2 cache: A,B roi khong token -> mes_login_required, 0 luot, khong so lieu (err=%s %s)" % (b.get("error"), auths_all(cap)),
    b.get("error") == "mes_login_required" and not cap and not (b.get("planner_result") or {}).get("data"))
code, b, cap, chay, _ = hoi({"mesToken": "TOK-A-cache"}, giu_cache=True)
mau("2 cache: A hop le lan hai co/khong cache deu khong hien token khac (%s)" % auths(cap),
    all(a in ("Bearer TOK-A-cache",) for a in auths(cap)))
hoi({"mesToken": "TOK-A-cache"})
hong_ok("2 cache day (token A), token hong -> khong tra du lieu cache A", {"mesToken": "TOK​abc"}, giu_cache=True)

# ---------------------------------------------------------------- 3. song song
hoi({"mesToken": "warm"})
CAP.clear()
GOOD = ["PAR-%02d" % i for i in range(12)]
BAD = ["BAD %02d" % i for i in range(12)]


def _gui(i):
    tok = GOOD[i // 2] if i % 2 == 0 else BAD[i // 2]
    ctx = {"locale": "vi", "factoryCode": "TMS", "mesToken": tok}
    r = goi_analyze(client, "/analyze", json={"input": CAU, "context": ctx}, headers={"Authorization": "Bearer " + API_KEY})
    return i, r.status_code, r.json()


xoa()
CAP.clear()
with ThreadPoolExecutor(8) as ex:
    kq = list(ex.map(_gui, range(24)))
tat_ca = {str(c["auth"]) for c in CAP if c["path"] == PO}
mau("3 song song: moi yeu cau hong -> no_permission (%d/12)" % sum(1 for i, c, b in kq if i % 2 and b.get("error") == "no_permission"),
    all(b.get("error") == "no_permission" for i, c, b in kq if i % 2))
mau("3 song song: yeu cau dung khong bi no_permission", all(b.get("error") != "no_permission" for i, c, b in kq if not i % 2))
mau("3 song song: khong luot nao mang token DV hay token hong (%s)" % sorted(tat_ca)[:4],
    DV not in tat_ca and not any("BAD" in a for a in tat_ca))
mau("3 song song: moi token dung deu co luot cua minh", all(("Bearer " + g) in tat_ca for g in GOOD))

# ---------------------------------------------------------------- 4. header, 64KB, chuoi FE, JWT
def tai(headers):
    xoa()
    CAP.clear()
    h = [("Authorization", "Bearer " + API_KEY)] + headers
    r = client.get("/files/mes", params={"factory": "TMS", "path": "uploads/b62v2/x.pdf"}, headers=h)
    return r.status_code, list(CAP)


for ten in ("x-mes-token", "X-MES-TOKEN", "X-mEs-ToKeN"):
    c, cap = tai([(ten, "TOK-hdr")])
    mau("4 /files/mes header %s dung -> Bearer TOK-hdr (%s %s)" % (ten, c, auths_all(cap)),
        c == 200 and auths_all(cap) == ["Bearer TOK-hdr"])
    c, cap = tai([(ten, "TOK hdr")])
    mau("4 /files/mes header %s hong -> 403, 0 luot (%s %d)" % (ten, c, len(cap)), c == 403 and not cap)
c, cap = tai([("x-mes-token", "TOK-1"), ("X-Mes-Token", "TOK 2")])
mau("4 /files/mes hai header khac hoa/thuong, 1 dung 1 hong -> dung (%s %s)" % (c, auths_all(cap)),
    c == 200 and auths_all(cap) == ["Bearer TOK-1"])

TO = "A" * 65536
c, cap = tai([("X-Mes-Token", TO)])
mau("4 64KB hop le /files/mes: khong sap (http=%s, luot=%d)" % (c, len(cap)), c in (200, 400, 403, 431, 502))
mau("4 64KB hop le /files/mes: neu gui MES thi bang chinh no, khong DV", DV not in auths_all(cap))
code, b, cap, chay, raw = hoi({"mesToken": TO})
mau("4 64KB hop le /analyze: khong sap, khong DV, khong echo 64KB (http=%s luot=%s resp=%d ky tu)"
    % (code, [a[:12] for a in auths(cap)], len(raw)), code == 200 and DV not in auths(cap) and len(raw) < 20000)
code, b, cap, chay, raw = hoi({"mesToken": "A" * 32768 + " " + "B" * 32768})
mau("4 64KB co khoang trang giua /analyze: no_permission, 0 luot (err=%s luot=%d)" % (b.get("error"), len(cap)),
    b.get("error") == "no_permission" and not cap)

for s in ("null", "undefined", "None", "NaN", "false", "[object Object]"):
    code, b, cap, chay, raw = hoi({"mesToken": s})
    desc = "chuoi %r -> %s" % (s, "token hop le gui MES (%s)" % auths(cap) if cap else "no_permission/khong luot (err=%s)" % b.get("error"))
    print("GHI NHAN 4 " + desc)
    mau("4 chuoi %r: khong bao gio token DV, khong sap (http=%s)" % (s, code), code == 200 and DV not in auths(cap))

JWTS = ["eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk",
        "eyJhbGciOiJub25lIn0.eyJhIjoiYiJ9.", "abc.def_ghi-jkl==", "a+b/c=", "Bearer eyJh.b_c-d==", "aGVsbG8=.d29ybGQ=.e"]
for j in JWTS:
    mong = "Bearer " + (j[7:] if j.startswith("Bearer ") else j)
    mau("4 clean(%r) khong bi coi hong" % j[:30], mes_token.clean(j) == mong[7:])
    code, b, cap, chay, raw = hoi({"mesToken": j})
    mau("4 /analyze JWT %r -> %s (%s)" % (j[:24], mong[:30], auths(cap)), auths(cap) == [mong])
    c, cap = tai([("X-Mes-Token", j)])
    mau("4 /files/mes JWT %r -> %s (%s)" % (j[:24], mong[:30], c), c == 200 and auths_all(cap) == [mong])

# ---------------------------------------------------------------- 5. loai cau hoi + token hong
LOAI = [
    ("chao vi", "xin chào Sun", "chat"), ("chao en", "hello there", "chat"), ("chao ko", "안녕하세요", "chat"),
    ("hoi sau", "vì sao OEE tháng 9 của TMS thấp", "statistic"),
    ("truy vet", "truy vết lô LOT-0001 đi qua những line nào", "query"),
    ("ton kho", "tồn kho vật tư TMS hôm nay", "query"),
    ("nhap kho en", "goods receipt of TMS last week", "report"),
    ("han", "TMS 지난주 생산량", "statistic"), ("rong-ish", "?", "chat"),
]
HONGS = [("ZWSP giua", "TOK​abc"), ("Bearer trong", "Bearer "), ("so", 42), ("list", ["x"])]
for ten, cau, it in LOAI:
    for th, v in HONGS:
        hong_ok("5 %s + %s" % (ten, th), {"mesToken": v}, cau=cau, intent=it)
    code, b, cap, chay, _ = hoi({"mesToken": "TOK-ok"}, cau=cau, intent=it)
    mau("5 %s + token dung: khong no_permission gia (err=%s)" % (ten, b.get("error")), b.get("error") != "no_permission")
hong_ok("5 Han locale ko + hong", {"mesToken": "TOK abc"}, locale="ko")

# ---------------------------------------------------------------- 6. thong diep
CAU_LOC = {"vi": CAU, "en": "production by line for TMS from 2026-10-01 to 2026-10-05", "ko": "TMS 2026-10-01부터 2026-10-05까지 라인별 생산량"}
SECRET = "BI-MAT-TOKEN-b62v2"
for loc in ("vi", "en", "ko"):
    v = SECRET + " " + "x"  # khoang trang giua -> hong
    code, b, cap, chay, raw = hoi({"mesToken": v, "locale": loc}, cau=CAU_LOC[loc], locale=loc)
    txt = b.get("chat_text") or ""
    mau("6 locale %s: thong diep khong lo token (%r)" % (loc, txt[:60]), SECRET not in raw and txt)
    # B62b: ko co thong diep tieng Han rieng (truoc do roi ve tieng Anh)
    mau("6 locale %s: dung ngon ngu (vi co dau / en tieng Anh / ko tieng Han) (%r)" % (loc, txt[:40]),
        {"vi": "Token MES" in txt, "en": "MES token" in txt, "ko": "MES 토큰" in txt}[loc])
    mau("6 locale %s: co khoi notice no_permission" % loc,
        any(isinstance(x, dict) and x.get("type") == "notice" and x.get("code") == "no_permission"
            for x in b.get("blocks") or []))
    mau("6 locale %s: khong echo token trong decision/planner_result" % loc, SECRET not in json.dumps(b, ensure_ascii=False))

httpx.AsyncClient = _Goc
appmod.planner.execute = _goc_exec
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
