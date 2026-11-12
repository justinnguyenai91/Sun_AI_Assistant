# -*- coding: utf-8 -*-
"""HOTFIX messToken (26/10) - bo chap nhan ATDD, viet TRUOC. Hanh vi qua /analyze, khong rang cach sua.

FE MES Production gui context.messToken (thua chu s). Sun phai coi no nhu mesToken:
  1. messToken hop le (ke ca bien the khoa chuan hoa MessToken / mess_token) -> MES gia nhan dung 'Bearer <gia tri>',
     khong mes_login_required;
  2. messToken rong / "null" / 0 / "Bearer " -> khong token (mes_login_required) hoac token hong; 0 luot MES;
  3. co ca mesToken lan messToken -> luat chon_token (gia tri hop le dau tien thang; hop le thang hong);
  4. gia tri messToken (canary dang JWT gia) khong xuat hien trong log, payload LLM, lich su chat luu, cau tra loi;
     ham che bi mat che khoa messToken (ca canary KHONG dang JWT de khong dua vao regex JWT);
  5. van tay cache ngu canh / chong_gui_dup / nguoi_hoi coi messToken nhu mesToken.
MES gia = httpx.MockTransport ghi Authorization. 0 Groq, 0 MES that, DB/Redis tat.
In dong ket "DAT — 0 loi / n ca" hoac "HONG — n loi / m ca". Ma thoat 1 khi co loi.
Chay: ../.venv/bin/python tests/test_hotfix_messtoken_chap_nhan.py (tu thu muc Backend)."""
import asyncio
import io
import json
import logging
import os
import sys

SVC = "SVC-hotfix-messtoken-dich-vu-khong-duoc-dung"
API_KEY = "khoa-api-sun-hotfix-messtoken"
CANARY = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJjYW5hcnkifQ.canaryCHUKYsig123"   # dang JWT gia
CANARY_B = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJjYW5hcnk2In0.canaryB-sig4567"
THO = "MESSCANARY-opaque-khong-dang-jwt-9f3a1c"                          # khong dang JWT: chi che theo khoa
for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + ["MES_FACTORY_ROUTES",
                                                                              "MES_FACTORY_API_CODES"]:
    os.environ.pop(_k, None)
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid"}),
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC, "MES_API_TOKEN": SVC,
    "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://hf:x@127.0.0.1:1/khong_co",
})
BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx  # noqa: E402

CAP = []


async def _handler(req: httpx.Request) -> httpx.Response:
    CAP.append({"host": req.url.host, "path": req.url.path, "auth": req.headers.get("authorization")})
    return httpx.Response(200, json={"data": {"content": [
        {"lineCode": "L1", "planQty": 100, "prodQty": 90, "factoryCode": "FAC01"}], "totalPages": 1,
        "totalElements": 1}})


_AsyncClientGoc = httpx.AsyncClient


def _client_gia(*a, **kw):
    kw.pop("transport", None)
    return _AsyncClientGoc(*a, transport=httpx.MockTransport(_handler), **kw)


httpx.AsyncClient = _client_gia

from fastapi.testclient import TestClient  # noqa: E402
from _goi_analyze import goi_analyze  # noqa: E402

from app import app as appmod  # noqa: E402
from app import chong_gui_dup, history  # noqa: E402
from app.adapters import auth_plan, errors, mes_gateway, mes_token  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
import _fake_selector as fs  # noqa: E402  (1B gate F)
import _mig_plan as mp  # noqa: E402  (1B gate F)
from app.cache import redis_cache  # noqa: E402

DAT = 0
SAI = 0


def check(name, cond, info=""):
    global DAT, SAI
    if cond:
        DAT += 1
        print("DAT  " + name)
    else:
        SAI += 1
        print("SAI  " + name + (("  | " + str(info)[:300]) if info != "" else ""))


def _xoa_cache():
    mes_gateway._mem_cache.clear()
    mes_gateway._flight_locks.clear()
    mes_gateway._semaphore = None


# ---- gia lap: moi thu di toi LLM / lich su duoc GHI LAI de tim canary
GHI = []   # (noi, repr)


class _Ctx:
    async def get_or_create_conversation(self, **kw):
        GHI.append(("get_or_create_conversation", repr(kw)))

    async def save_message(self, *a, **kw):
        GHI.append(("save_message", repr((a, kw))))

    async def get_context(self, session_id):
        return {}

    async def update_context(self, *a, **kw):
        GHI.append(("update_context", repr((a, kw))))

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        GHI.append(("extract_and_save_context", repr((a, kw))))

    async def recent_messages(self, *a, **kw):
        return []


async def _groq_ghi(*a, **kw):
    GHI.append(("groq.chat_async", repr((a, kw))))
    raise RuntimeError("hotfix: khong duoc goi Groq")


async def _intent_gia(query):
    return {"intent": "statistic", "source": "hotfix"}


async def _record_gia(*a, **kw):
    GHI.append(("history.record_exchange", repr((a, kw))))


async def _phan_tich_gia(*a, **kw):
    GHI.append(("synthesis.generate_analysis", repr((a, kw))))
    return "nhan xet gia"


def _route_gia(*a, **kw):
    GHI.append(("llm_router.route_llm", repr((a, kw))))
    return "SUN-CHAT-GIA-HOTFIX"


groq_keys.has_keys = lambda: True
groq_keys.chat_async = _groq_ghi
appmod.intent_parser.parse = _intent_gia
synthesis.generate_analysis = _phan_tich_gia
appmod.context_manager = _Ctx()
history.record_exchange = _record_gia
llm_router.route_llm = _route_gia
_get_goc = redis_cache.cache.get


async def _get_gia(key):
    return None


redis_cache.cache.get = _get_gia


class _GhiLog(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.dong = []

    def emit(self, record):
        try:
            self.dong.append(self.format(record))
        except Exception:  # noqa: BLE001
            self.dong.append(repr(record.msg) + repr(record.args))


LOG = _GhiLog()
_root = logging.getLogger()
_root.addHandler(LOG)
_root.setLevel(logging.DEBUG)

client = TestClient(appmod.app, raise_server_exceptions=False)
CAU_SO = "sản lượng theo line TMS từ 01/10/2026 đến 05/10/2026"


def _range(tu, den):
    return {"kieu": "khoang", "nguyen_van": "từ %s đến %s" % (tu, den),
            "tu": fs.named(tu, day=tu), "den": fs.named(den, day=den)}


# 1B gate F (E158): chi cau so lieu co phieu; cau chao roi ve _groq_ghi (ghi + nem loi) nhu mau b111.
_PLANS = {CAU_SO: mp.plan("san_luong", "TMS", _range("01/10/2026", "05/10/2026"), gb="line", nm="TMS")}
fs.install(lambda q: _PLANS.get(q))  # after the Groq stub: it wraps chat_async
ts.ENABLED = True


def hoi(ctx_them, cau=CAU_SO, xoa=True):
    if xoa:
        _xoa_cache()
    CAP.clear()
    GHI.clear()
    LOG.dong.clear()
    ctx = {"locale": "vi", "factoryCode": "TMS", "userId": "hotfix@x.invalid"}
    ctx.update(ctx_them)
    # khong_token=True: this file deliberately controls the token keys itself, including
    # normalized variants (MessToken, mess-token, ...) that the helper only matches by
    # exact USER_TOKEN_KEYS name; injecting mesToken here would outrank the variant
    # under test and change the case, so the body must pass through unchanged.
    r = goi_analyze(client, "/analyze", khong_token=True, json={"input": cau, "context": ctx},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        b = r.json()
    except Exception:  # noqa: BLE001
        b = {}
    return r.status_code, b, list(CAP), r.text


def khong_svc(cap, text):
    return all(SVC not in str(c.get("auth")) for c in cap) and SVC not in text


# ------------------------------------------------------------ 1. messToken hop le -> MES nhan dung token
for khoa in ("messToken", "MessToken", "mess_token", "mess-token", "MESS_TOKEN"):
    code, b, cap, text = hoi({khoa: "TOK-M-hotfix"})
    check("1 [%s] hop le: co luot MES, moi luot 'Bearer TOK-M-hotfix'" % khoa,
          bool(cap) and all(c["auth"] == "Bearer TOK-M-hotfix" for c in cap), (code, b.get("error"), cap[:2]))
    check("1 [%s] hop le: khong mes_login_required, khong no_permission, khong token dich vu" % khoa,
          b.get("error") not in (errors.MES_CAN_DANG_NHAP, errors.NO_PERMISSION) and khong_svc(cap, text),
          b.get("error"))
code, b, cap, text = hoi({"messToken": "Bearer TOK-M-hotfix"})
check("1 messToken co tien to 'Bearer ': gui 'Bearer TOK-M-hotfix' (khong 'Bearer Bearer')",
      bool(cap) and all(c["auth"] == "Bearer TOK-M-hotfix" for c in cap), cap[:2])
# token khac nhau, KHONG xoa cache gateway giua hai luot: B khong an du lieu cache cua A
code, b, cap_a, _ = hoi({"messToken": "TOK-A-hotfix"})
code, b, cap_b, _ = hoi({"messToken": "TOK-B-hotfix"}, xoa=False)
check("1 hai nguoi messToken khac nhau (giu cache gateway): luot B goi MES bang token B",
      bool(cap_a) and all(c["auth"] == "Bearer TOK-A-hotfix" for c in cap_a)
      and bool(cap_b) and all(c["auth"] == "Bearer TOK-B-hotfix" for c in cap_b), (cap_a[:1], cap_b[:1]))

# ------------------------------------------------------------ 2. messToken rong / null / 0 / "Bearer "
for nhan, gt in (("''", ""), ("'   '", "   "), ("None", None), ("'null'", "null"), ("'undefined'", "undefined")):
    code, b, cap, text = hoi({"messToken": gt})
    check("2 messToken=%s: mes_login_required, 0 luot MES" % nhan,
          not cap and b.get("error") == errors.MES_CAN_DANG_NHAP, (b.get("error"), cap))
for nhan, gt in (("'Bearer '", "Bearer "), ("0", 0), ("False", False), ("'Bearer null'", "Bearer null")):
    code, b, cap, text = hoi({"messToken": gt})
    check("2 messToken=%s: tu choi (mes_login_required hoac no_permission), 0 luot MES, khong token dich vu" % nhan,
          not cap and b.get("error") in (errors.MES_CAN_DANG_NHAP, errors.NO_PERMISSION) and khong_svc(cap, text),
          (b.get("error"), cap))

# ------------------------------------------------------------ 3. co ca mesToken lan messToken
code, b, cap, _ = hoi({"mesToken": "TOK-STD", "messToken": "TOK-TYPO"})
check("3 ca hai hop le: mot token duy nhat cho moi luot, la mesToken (khoa chuan)",
      bool(cap) and all(c["auth"] == "Bearer TOK-STD" for c in cap), cap[:2])
code, b, cap, _ = hoi({"mesToken": "", "messToken": "TOK-TYPO"})
check("3 mesToken rong + messToken hop le: dung messToken",
      bool(cap) and all(c["auth"] == "Bearer TOK-TYPO" for c in cap), (b.get("error"), cap[:2]))
code, b, cap, _ = hoi({"mesToken": "Bearer ", "messToken": "TOK-TYPO"})
check("3 mesToken hong + messToken hop le: hop le thang hong (luat chon_token), dung messToken",
      bool(cap) and all(c["auth"] == "Bearer TOK-TYPO" for c in cap), (b.get("error"), cap[:2]))
code, b, cap, _ = hoi({"mesToken": "TOK-STD", "messToken": "Bearer "})
check("3 mesToken hop le + messToken hong: dung mesToken",
      bool(cap) and all(c["auth"] == "Bearer TOK-STD" for c in cap), (b.get("error"), cap[:2]))
code, b, cap, _ = hoi({"mesToken": "Bearer ", "messToken": 0})
check("3 ca hai hong: tu choi, 0 luot MES", not cap and b.get("error") in (errors.MES_CAN_DANG_NHAP, errors.NO_PERMISSION),
      (b.get("error"), cap))
check("3 pick_user_token: messToken hop le -> token tran",
      mes_token.pick_user_token({"messToken": "Bearer " + THO}) == THO, mes_token.pick_user_token({"messToken": THO}))
try:
    mes_token.pick_user_token({"messToken": "Bearer "})
    check("3 pick_user_token: messToken='Bearer ' khong duoc im lang thanh token", False)
except mes_token.TokenHong:
    check("3 pick_user_token: messToken='Bearer ' -> TokenHong (nhu mesToken)", True)
except Exception as e:  # noqa: BLE001
    check("3 pick_user_token: messToken='Bearer ' -> TokenHong", False, repr(e))

# ------------------------------------------------------------ 4. canary khong lot ra ngoai
def _tim(noi_dung):
    return CANARY in noi_dung or CANARY_B in noi_dung or "canaryCHUKYsig123" in noi_dung


for nhan, cau in (("cau so lieu", CAU_SO), ("cau chao", "xin chào")):
    code, b, cap, text = hoi({"messToken": CANARY}, cau=cau)
    ro = [n for n, v in GHI if _tim(v)]
    check("4 [%s] canary khong nam trong cau tra loi (body)" % nhan, CANARY not in text, text[:120])
    check("4 [%s] canary khong nam trong log" % nhan, not any(_tim(d) for d in LOG.dong),
          [d[:80] for d in LOG.dong if _tim(d)][:2])
    check("4 [%s] canary khong nam trong payload LLM / lich su chat luu (noi ro: %s)" % (nhan, ro), not ro, ro)
code, b, cap, text = hoi({"messToken": CANARY})
check("4 co messToken hop le + cau so lieu van duoc MES goi bang chinh canary (bo test khong nhay)",
      bool(cap) and all(c["auth"] == "Bearer " + CANARY for c in cap), cap[:2])
# token hong: thong bao loi / log khong duoc nhac gia tri
code, b, cap, text = hoi({"messToken": CANARY + " x y"})
check("4 messToken hong co canary: body + log khong chua canary",
      CANARY not in text and not any(_tim(d) for d in LOG.dong) and not [n for n, v in GHI if _tim(v)], text[:100])

# ham che bi mat: khoa messToken (gia tri KHONG dang JWT de khong nho regex JWT)
for khoa in ("messToken", "MessToken", "mess_token", "mess-token"):
    out = mes_token.scrub_secrets({"context": {khoa: THO, "factoryCode": "TMS"}, "a": [{khoa: THO}]})
    check("4 scrub_secrets che khoa %s (gia tri khong dang JWT)" % khoa, THO not in json.dumps(out), out)
check("4 scrub_secrets: khoa khac van giu (khong che lan)",
      mes_token.scrub_secrets({"messToken": THO, "factoryCode": "TMS"}).get("factoryCode") == "TMS")
check("4 _request_secrets: gia tri messToken nam trong danh sach bi mat (che theo gia tri)",
      THO in appmod._request_secrets(None, None, {"messToken": THO}), "")
check("4 bi_mat_luot: header messToken/X-Mess-Token nam trong bi mat",
      THO in mes_token.bi_mat_luot({"X-Mess-Token": THO}) or THO in mes_token.bi_mat_luot({"messToken": THO}), "")

# ------------------------------------------------------------ 5. van tay / chong_gui_dup / nguoi_hoi
_bam_goc = chong_gui_dup._bam
DA_BAM = []
chong_gui_dup._bam = lambda v: (DA_BAM.append(str(v)), _bam_goc(v))[1]
try:
    DA_BAM.clear()
    vt_a = chong_gui_dup.van_tay_ngu_canh({"messToken": CANARY, "factoryCode": "TMS"}, "vi")
    vt_b = chong_gui_dup.van_tay_ngu_canh({"messToken": CANARY_B, "factoryCode": "TMS"}, "vi")
    vt_a_std = chong_gui_dup.van_tay_ngu_canh({"mesToken": CANARY, "factoryCode": "TMS"}, "vi")
    chuoi_trung_gian = list(DA_BAM)
finally:
    chong_gui_dup._bam = _bam_goc
check("5 van tay: hai nguoi messToken khac nhau -> van tay khac nhau (khong dung chung cache/dup)", vt_a != vt_b)
# HOTFIX (S2 26/10): gia tri tho PHAI vao _bam mot minh de bam rieng (mesToken chuan cung vay);
# loi that la token tho nam trong chuoi trung gian (chuoi JSON ghep context) -> chi cam truong hop do.
check("5 van tay: messToken duoc bam rieng nhu mesToken (chuoi trung gian khong mang token tho)",
      not any((CANARY in s and s != CANARY) or (CANARY_B in s and s != CANARY_B) for s in chuoi_trung_gian),
      [s[:60] for s in chuoi_trung_gian][:3])
check("5 van tay: _khoa_token cua chong_gui_dup co mat khoa messToken", "messToken" in chong_gui_dup._khoa_token()
      or any(mes_token._norm_key(k) == "messtoken" for k in chong_gui_dup._khoa_token()), chong_gui_dup._khoa_token())
# cung sid + cung cau + cung ngu canh khac messToken: chong dup khong gop (khoa_dup khac)
check("5 khoa_dup: sid + cau giong nhau, messToken khac nhau -> khoa khac nhau",
      chong_gui_dup.khoa_dup("s1", "u", "cau", vt_a) != chong_gui_dup.khoa_dup("s1", "u", "cau", vt_b))

for nhan, ctx, mong in (("messToken hop le", {"messToken": THO}, THO),
                        ("messToken co Bearer", {"messToken": "Bearer " + THO}, THO),
                        ("mesToken", {"mesToken": THO}, THO)):
    try:
        with auth_plan.nguoi_hoi(ctx):
            tk = auth_plan.token_nguoi_hoi()
        check("5 nguoi_hoi: %s -> token_nguoi_hoi() = token tran" % nhan, tk == mong, tk)
    except Exception as e:  # noqa: BLE001
        check("5 nguoi_hoi: %s -> token_nguoi_hoi() = token tran" % nhan, False, repr(e))
for nhan, ctx in (("messToken rong", {"messToken": ""}), ("messToken null", {"messToken": "null"})):
    try:
        with auth_plan.nguoi_hoi(ctx):
            auth_plan.token_nguoi_hoi()
        check("5 nguoi_hoi: %s -> CanDangNhapMes (nhu mesToken rong)" % nhan, False)
    except Exception as e:  # noqa: BLE001
        check("5 nguoi_hoi: %s -> CanDangNhapMes (nhu mesToken rong)" % nhan,
              type(e).__name__ == "CanDangNhapMes", type(e).__name__)
try:
    with auth_plan.nguoi_hoi({"messToken": "Bearer "}):
        auth_plan.token_nguoi_hoi()
    check("5 nguoi_hoi: messToken='Bearer ' -> TokenHong", False)
except Exception as e:  # noqa: BLE001
    check("5 nguoi_hoi: messToken='Bearer ' -> TokenHong", isinstance(e, mes_token.TokenHong), type(e).__name__)

redis_cache.cache.get = _get_goc
httpx.AsyncClient = _AsyncClientGoc
print("ghi chu: ca 3 'ca hai hop le' gia dinh mesToken (khoa chuan) thang messToken")
print(("DAT — 0 loi / %d ca" % DAT) if not SAI else ("HONG — %d loi / %d ca" % (SAI, DAT + SAI)))
sys.exit(1 if SAI else 0)
