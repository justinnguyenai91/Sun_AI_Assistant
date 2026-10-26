# -*- coding: utf-8 -*-
"""B65-5 schema (BAI 40 SUA) — tester S1t lan 2 doc lap cho sun/B65-5-schema-s3 @ 3754971 (tang 1, LLM gia,
0 Groq / MES / DB that).

P. Pha 5 cho da sua (ca / sap_xep / cua_toi / lenh_nguong / ma toan so) bang cau vi / en / ko + gia tri bien. Ca ghi
   "PHAI SUA" la loi con lai (HONG o 3754971); ca khac la hanh vi dung phai giu.
D. Co HIEU_CAU_KHUNG thieu / tat / la = khung TAT HAN tren chinh cay dang test (CT4e 26/10: truoc day so voi commit
   588e641 qua git archive -> do moi luot khi sun/job di tiep): luat khung khong vao prompt, max_tokens ban cu,
   khung_luot None, khong khoa cache khung, truong khung LLM vo hieu; moi gia tri la y het co thieu (find, select
   payload tung byte + plan, POST /analyze status + body + payload LLM + khoa cache); doi chung 'bat' phai khac.
E. Dot bien (ban sao Backend/app trong mkdtemp, chay lai phan P o tien trinh con) -> moi dot bien lam do >= 1 ca
   DANG DAT o ban goc.
Chay: python tests/test_b65_5_schema_tester2.py (tu Backend)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
CAY = os.environ.get("B655S1T2_CAY") or BACKEND
CON = bool(os.environ.get("B655S1T2_CAY"))
sys.path.insert(0, CAY)
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false",
                   "TRA_KHO_CHAT": ""})
os.environ.pop("HIEU_CAU_KHUNG", None)
import logging  # noqa: E402

logging.disable(logging.CRITICAL)
from app.planner import hieu_cau as hc  # noqa: E402

fails = total = 0
DAT_TEN = []


def check(name, cond, got=None):
    global fails, total
    total += 1
    if cond:
        DAT_TEN.append(name)
    else:
        fails += 1
        if not CON:
            print("SAI ", name, "->", repr(got)[:300])


def kk(khung, cau, tool="san_luong"):
    return hc.kiem_khung({"kind": "data", "tool": tool, "args": {}, "khung": khung}, cau, {}) or {}


def pv(g, nv, cau, tool="san_luong"):
    return (kk({"loai_cau": "data", "pham_vi": {"ca": {"gia_tri": g, "nguyen_van": nv}}}, cau, tool).get(
        "pham_vi") or {}).get("ca")


def sx(c, nv, cau):
    return kk({"loai_cau": "data", "sap_xep": {"chieu": c, "nguyen_van": nv}}, cau).get("sap_xep")


def dt(loai, nv, cau, tool="truy_vet", lc="data"):
    return kk({"loai_cau": lc, "doi_tuong": [{"loai": loai, "nguyen_van": nv}]}, cau, tool).get("doi_tuong") or []


def ng(cau, nv):
    r = kk({"loai_cau": "lenh_nguong", "lenh_nguong": {"che_do": "ra_lenh", "nguyen_van": cau,
                                                      "nguong": [{"nguyen_van": nv, "gia_tri": 999}]}}, cau, "oee")
    return [x.get("gia_tri") for x in (r.get("lenh_nguong") or {}).get("nguong") or []]


# ================================================================ P1. ca
for g, nv, cau, giu in (
        ("ca_2", "ca 2", "sản lượng ca 2 hôm qua", True),
        ("ca_2", "ca 2", "san luong ca 2 hom qua", True),
        ("ca_2", "shift 2", "output of shift 2 yesterday", True),
        ("ca_2", "2nd shift", "output 2nd shift yesterday", True),
        ("ca_2", "2조", "어제 2조 생산량", True),
        ("ca_1_12h", "ca 1 12 tiếng", "sản lượng ca 1 12 tiếng", True),
        ("ca_1_12h", "1조 12시간", "1조 12시간 생산량", True),
        ("ca_dem", "night shift", "output night shift yesterday", True),
        ("ca_dem", "야간", "야간 생산량", True),
        ("tang_ca", "overtime", "overtime output yesterday", True),
        ("ca_ngay", "ca ngày", "oee ca ngày tuần này", True),
        ("ca_2_12h", "ca 2", "sản lượng ca 2 hôm qua", False),
        ("ca_1", "ca 1 12 tiếng", "sản lượng ca 1 12 tiếng", False),
        ("ca_2", "shift 2 overtime", "shift 2 overtime output", False),
        ("ca_dem", "ca 3", "sản lượng ca 3", False),
        ("tang_ca", "ca đêm", "sản lượng ca đêm", False),
        ("ca_ngay", "night shift", "output night shift", False),
        ("ca_3", "line 3", "sản lượng ca 2 line 3", False),
        ("ca_2", "cả 2", "sản lượng cả 2 line", False),
        ("ca_2", "ca hai", "sản lượng ca hai", False),
        ("ca_2", "ca D001002", "sản lượng ca D001002", False),
        ("ca_1_12h", "1조", "1조 생산량", False)):
    r = pv(g, nv, cau)
    check("P1 ca %s %r trong %r -> %s" % (g, nv, cau, "giu" if giu else "bo"),
          (r is not None and r.get("gia_tri") == g) if giu else r is None, r)
# PHAI SUA: cau NOI 12h nhung LLM chon nguyen_van ngan bo phan 12h -> khoa ca 8h (ca_2 = D001002), trai A17 tester
for nv, cau in (("ca 2", "sản lượng ca 2 12h hôm qua"), ("shift 2", "shift 2 12-hour output yesterday"),
                ("2조", "2조 12시간 생산량")):
    check("P1 PHAI SUA cau %r noi 12h, nv %r + ca_2 (8h) -> bo" % (cau, nv), pv("ca_2", nv, cau) is None,
          pv("ca_2", nv, cau))
# PHAI SUA: "주간" = hang tuan (이번 주간 = tuan nay), khong phai ca ngay; "2교대" = che do 2 ca, khong phai ca 2
check("P1 PHAI SUA ko '이번 주간 생산량' (tuan nay) + ca_ngay nv '주간' -> bo",
      pv("ca_ngay", "주간", "이번 주간 생산량 보여줘") is None, pv("ca_ngay", "주간", "이번 주간 생산량 보여줘"))
check("P1 PHAI SUA ko '주간 생산량' (san luong tuan) + ca_ngay -> bo", pv("ca_ngay", "주간", "주간 생산량") is None,
      pv("ca_ngay", "주간", "주간 생산량"))
check("P1 PHAI SUA ko '2교대 생산량' (che do 2 ca) + ca_2 -> bo", pv("ca_2", "2교대", "2교대 생산량") is None,
      pv("ca_2", "2교대", "2교대 생산량"))
check("P1 PHAI SUA ko '3교대 근무' + ca_3 -> bo", pv("ca_3", "3교대", "3교대 근무 생산량") is None,
      pv("ca_3", "3교대", "3교대 근무 생산량"))

# ================================================================ P2. sap_xep
for c, nv, cau, giu in (
        ("giam", "cao nhất", "3 line OEE cao nhất tháng 9", True),
        ("giam", "cao nhat", "line oee cao nhat", True),
        ("tang", "thấp nhất", "3 line thấp nhất tháng 9", True),
        ("tang", "thấp nhất", "top 3 line thấp nhất", True),
        ("giam", "most", "which line has the most defects", True),
        ("tang", "lowest", "lowest 3 lines by OEE", True),
        ("giam", "상위", "상위 3개 라인", True),
        ("tang", "하위", "하위 3개 라인", True),
        ("giam", "Top", "Top 5 model", True),
        ("giam", "line", "3 line cao nhất", False),
        ("tang", "tháng 9", "3 line thấp nhất tháng 9", False),
        ("tang", "cao nhất", "3 line cao nhất", False),
        ("giam", "thấp nhất", "3 line thấp nhất", False),
        ("giam", "top 3 thấp nhất", "top 3 thấp nhất", False),
        ("tang", "highest", "highest 3 lines", False),
        ("giam", "가장 낮은", "가장 낮은 라인", False),
        ("giam", "best", "best line", False),
        ("tang", "giảm", "OEE giảm", False)):
    r = sx(c, nv, cau)
    check("P2 sap_xep %s %r trong %r -> %s" % (c, nv, cau, "giu" if giu else "bo"),
          (r or {}).get("chieu") == c if giu else not r, r)
# PHAI SUA: LLM chon nguyen_van "top" (trung tinh) trong cau hoi THAP nhat -> chieu giam nguoc cau
check("P2 PHAI SUA giam nv 'top' trong 'top 3 line thấp nhất' -> bo (cau noi thap nhat)",
      not sx("giam", "top", "top 3 line thấp nhất"), sx("giam", "top", "top 3 line thấp nhất"))
check("P2 PHAI SUA giam nv 'top' trong 'top 5 lowest lines' -> bo",
      not sx("giam", "top", "top 5 lowest lines"), sx("giam", "top", "top 5 lowest lines"))

# ================================================================ P3. cua_toi
for nv, cau, giu in (
        ("tôi", "tôi phụ trách line CAS01", True),
        ("của mình", "line của mình", True),
        ("của tớ", "line của tớ", True),
        ("toi", "line cua toi", True),
        ("my", "my line output", True),
        ("우리", "우리 라인 생산량", True),
        ("to", "send report to CAS01", False),
        ("to", "line to nhất", False),
        ("to nhất", "line to nhất", False),
        ("Minh", "line của anh Minh", False),
        ("anh Minh", "line của anh Minh", False),
        ("toi", "line tới CAS01", False),
        ("minh", "line mình phụ trách", True),
        ("to", "line to nhat", False),
        ("제", "제품 생산량", False),
        ("me", "show me line 3", False)):
    r = dt("cua_toi", nv, cau, "san_luong", "khai_bao")
    check("P3 cua_toi %r trong %r -> %s" % (nv, cau, "giu" if giu else "bo"), bool(r) == giu, r)

# ================================================================ P4. lenh_nguong
for cau, nv, mong in (
        ("báo khi line 2 OEE dưới 80%", "line 2 OEE dưới 80%", [80.0]),
        ("alert when line 2 OEE below 80%", "line 2 OEE below 80%", [80.0]),
        ("2라인 OEE 80% 미만이면 알려줘", "2라인 OEE 80% 미만", [80.0]),
        ("báo khi OEE dưới 95,5%", "95,5%", [95.5]),
        ("báo khi sản lượng dưới 1 500", "1 500", [1500.0]),
        ("báo khi sản lượng dưới 1.500.000", "1.500.000", [1500000.0]),
        ("báo khi sản lượng dưới 1,500,000", "1,500,000", [1500000.0]),
        ("báo khi OEE dưới 80% trong 2 ngày", "dưới 80% trong 2 ngày", [80.0]),
        ("báo khi OEE dưới 1,500", "1,500", []),
        ("báo khi OEE dưới 1.500", "1.500", []),
        ("báo khi OEE dưới 1,500%", "1,500%", []),
        ("báo khi dưới 0,500", "0,500", []),
        ("báo khi OEE 80 90", "80 90", []),
        ("báo khi OEE dưới 80 hoặc dưới 90", "dưới 80 hoặc dưới 90", []),
        ("báo khi OEE từ 80-90%", "80-90%", []),
        ("báo khi dưới 1 500,5", "1 500,5", [])):
    check("P4 nguong %r nv %r -> %s" % (cau, nv, mong), ng(cau, nv) == mong, ng(cau, nv))
# NEN: bao cao coder ghi "ca 2 dưới 1500" -> 1500, thuc te bo (an toan, khong sai so) — chi chan so sai
for cau, nv in (("báo khi ca 2 dưới 1500", "ca 2 dưới 1500"), ("báo khi line 2 dưới 80%", "line 2 dưới 80%")):
    r = ng(cau, nv)
    check("P4 %r -> khong lay 2 (gia tri dung hoac bo)" % nv, r in ([1500.0], [80.0], []), r)
# PHAI SUA: so cua line / ca lot qua khi giua tu so sanh va nguong co chu khac ("mức", "ngưỡng", "the")
for cau, nv in (("báo khi OEE line 2 dưới mức 80%", "OEE line 2 dưới mức 80%"),
                ("báo khi OEE line 2 thấp hơn ngưỡng 80%", "OEE line 2 thấp hơn ngưỡng 80%"),
                ("alert if OEE of line 2 below the 80% target", "line 2 below the 80% target"),
                ("bao khi OEE line 2 qua muc 80%", "line 2 qua muc 80%")):
    r = ng(cau, nv)
    check("P4 PHAI SUA %r -> khong lay so line 2 (80 hoac bo)" % nv, 2.0 not in r and r in ([80.0], []), r)
# PHAI SUA: nhom nghin bang khoang trang ghep so line voi nguong ("line 3 100%" -> 3100)
for cau, nv in (("báo khi OEE line 3 100% trở xuống", "line 3 100%"),
                ("báo khi line 1 100 cái trở xuống", "line 1 100 cái")):
    r = ng(cau, nv)
    check("P4 PHAI SUA %r -> khong ghep thanh 3100 / 1100" % nv, not any(x in (3100.0, 1100.0) for x in r), r)
# PHAI SUA (co tu 7db9096): don vi nhan bi bo -> so sai lang le; dau am bi mat
for cau, nv, sai in (("báo khi sản lượng dưới 2k", "2k", 2.0), ("báo khi sản lượng dưới 1.5k", "1.5k", 1.5),
                     ("báo khi sản lượng dưới 2 nghìn", "2 nghìn", 2.0), ("báo khi tồn dưới 1 triệu", "1 triệu", 1.0),
                     ("alert when output under 2 million", "2 million", 2.0),
                     ("생산량 1천 미만이면 알려줘", "1천", 1.0), ("báo khi nhiệt độ dưới -5", "-5", 5.0)):
    r = ng(cau, nv)
    check("P4 PHAI SUA %r -> khong ra %s (dung gia tri hoac bo)" % (nv, sai), sai not in r, r)

# ================================================================ P5. ma toan so
for nv, cau, giu in (
        ("24100-00012", "truy vết lô 24100-00012", True),
        ("12345", "truy vết lô 12345", True),
        ("2410210001", "lô 2410210001", True),
        ("2024-13-01", "lô 2024-13-01", True),
        ("24100", "truy vết lô 24100-00012", False),
        ("00012", "truy vết lô 24100-00012", False),
        ("12345", "truy vết lô 12345-A", False),
        ("12345", "truy vết lô A-12345", False),
        ("12345", "truy vết lô 12345_A", False),
        ("12345", "truy vết lô 1.12345", False),
        ("2024-10-21", "lô ngày 2024-10-21", False),
        ("2026-10-21", "lô 2026-10-21", False)):
    r = dt("lo", nv, cau)
    check("P5 lo %r trong %r -> %s" % (nv, cau, "giu" if giu else "bo"), bool(r) == giu, r)
for nv, cau in (("12345", "truy vết lô 12345–6"), ("12345", "truy vết lô 12345—A"),
                ("21-10-2024", "truy vết lô ngày 21-10-2024")):
    r = dt("lo", nv, cau)
    check("P5 PHAI SUA lo %r trong %r -> bo (gach dai / ngay dd-mm-yyyy)" % (nv, cau), not r, r)

if CON:
    print(json.dumps(DAT_TEN, ensure_ascii=False))
    sys.exit(0)

# ================================================================ D. co thieu / tat / la = khung TAT HAN (hanh vi)
CAU_FIND = ["sản lượng ca 2 hôm qua", "OEE tuần này", "tháng 9", "từ 01/10 đến 07/10/2026", "2024-10-21",
            "lô ngày 2024-10-21", "21-10-2024", "last week", "yesterday output", "어제 2조 생산량", "이번 주간 생산량",
            "q3 2026", "3 tháng gần nhất", "hôm nay 8h-12h", "tuần trước nữa", "October 25", "10월 25일",
            "báo khi OEE dưới 80% trong 2 ngày", "năm ngoái", "", "ca đêm qua"]
CAU_SEL = ["sản lượng ca 2 hôm qua line CAS01", "3 line thấp nhất tháng 9", "báo khi OEE line 2 dưới mức 80%",
           "truy vết lô 12345–6", "이번 주간 생산량", "top 3 line thấp nhất", "báo khi sản lượng dưới 2k"]
LLM_SEL = [
    {"kind": "data", "tool": "san_luong", "args": {"line": "CAS01"},
     "khung": {"loai_cau": "data", "pham_vi": {"ca": {"gia_tri": "ca_2", "nguyen_van": "ca 2"}}}},
    {"kind": "data", "tool": "san_luong", "args": {"group_by": "line", "top": 3},
     "khung": {"loai_cau": "data", "sap_xep": {"chieu": "tang", "nguyen_van": "thấp nhất"}}},
    {"kind": "data", "tool": "oee", "args": {}, "khung": {"loai_cau": "lenh_nguong", "lenh_nguong": {
        "che_do": "ra_lenh", "nguyen_van": "OEE line 2 dưới mức 80%", "nguong": [{"nguyen_van": "OEE line 2 dưới mức 80%"}]}}},
    {"kind": "data", "tool": "truy_vet", "args": {}, "khung": {"loai_cau": "data", "doi_tuong": [
        {"loai": "lo", "nguyen_van": "12345"}]}},
    {"kind": "data", "tool": "san_luong", "args": {}, "khung": {"loai_cau": "data", "pham_vi": {
        "ca": {"gia_tri": "ca_ngay", "nguyen_van": "주간"}}}},
    {"kind": "data", "tool": "san_luong", "args": {"group_by": "line", "top": 3},
     "khung": {"loai_cau": "data", "sap_xep": {"chieu": "giam", "nguyen_van": "top"}}},
    {"kind": "chat", "khung": {"loai_cau": "lenh_nguong", "lenh_nguong": {"che_do": "ra_lenh", "nguyen_van": "2k",
                                                                          "nguong": [{"nguyen_van": "2k"}]}}}]
PROBE = r'''
import asyncio, copy, hashlib, json, os, sys, logging
from datetime import date
logging.disable(logging.CRITICAL)
sys.path.insert(0, os.getcwd())
inp = json.load(sys.stdin)
os.environ.update({"BACKEND": "groq", "API_KEYS": "khoa-s1t2", "RATE_LIMIT": "100000",
    "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DW_READ_ENABLED": "false", "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://127.0.0.1:1"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tok-s1t2", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://s1t2:x@127.0.0.1:1/khong_co", "TRA_KHO_CHAT": ""})
from app.planner import time_expressions as te
FIND = [te.find(c, date(2026, 10, 21)) for c in inp["find"]]
from fastapi.testclient import TestClient
from app import app as appmod
from app import history
from app.adapters import mes_gateway
from app.ai import groq_keys, llm_router, synthesis
from app.cache import redis_cache
from app.planner import tool_selector as ts
PAY = []
LLM = inp["llm"]
async def fake(payload, timeout=None):
    PAY.append(payload)
    m = payload.get("messages") or []
    if m and "CONG CU:" in str(m[0].get("content")):
        k = sum(1 for p in PAY if "CONG CU:" in str((p.get("messages") or [{}])[0].get("content")))
        tl = dict(LLM[(k - 1) % len(LLM)])
        if inp.get("bo_khung"):
            # CT4e: cung tra loi LLM nhung KHONG co truong khung -> so voi ban co khung: co tat thi khung vo hieu
            tl.pop("khung", None)
        return {"choices": [{"message": {"content": json.dumps(tl, ensure_ascii=False)},
                             "finish_reason": "stop"}]}
    return {"choices": [{"message": {"content": "TRA LOI GIA"}, "finish_reason": "stop"}]}
groq_keys.chat_async = fake
groq_keys.has_keys = lambda: True
ctx = {"factory_code": "TMS", "last_entity": "production", "last_time_from": "2026-09-01"}
SEL = []
KL = []
async def sel1(c, loc):
    # khung_luot la ContextVar: doc TRONG cung task (asyncio.run khong tra ContextVar ra ngoai)
    r = await ts.select(c, dict(ctx), loc)
    return r, ts.khung_luot()
for c in inp["sel"]:
    for loc in ("vi", "en"):
        r, kl = asyncio.run(sel1(c, loc))
        SEL.append(r)
        KL.append(kl)
sel_sha = hashlib.sha256(json.dumps(PAY, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
# CT4e: luat khung co lot vao prompt khong (dong dau _RULES_KHUNG lay tu san pham, khong viet tay) + max_tokens
_dau_khung = ts._RULES_KHUNG.split("\n")[0]
khung_prompt = any(_dau_khung in str(mm.get("content")) for p in PAY for mm in (p.get("messages") or []))
max_tok = sorted({p.get("max_tokens") for p in PAY}, key=str)
PAY.clear()
STORE = {}
async def cget(k): return STORE.get(k)
async def cset(k, v, ttl=3600): STORE[k] = json.loads(json.dumps(v, ensure_ascii=False, default=str))
async def cdel(k): STORE.pop(k, None)
RC = redis_cache.cache
RC.get, RC.set, RC.delete = cget, cset, cdel
MES = []
async def freq(method, url, **kw):
    MES.append(str(url)); return mes_gateway.CachedResponse(200, json.dumps({"data": []}))
mes_gateway.request = freq
ROWS = [{"lineCode": "CA01", "actual_production_qty": 10160.0, "plan_qty": 12354.0, "factoryCode": "TMS"},
        {"lineCode": "MO01", "actual_production_qty": 10897.0, "plan_qty": 13064.0, "factoryCode": "TMS"}]
class Planner:
    @staticmethod
    async def execute(request):
        dec = {"type": "simple", "entity": "production",
               "filters": {"factoryCode": "TMS", "from": "2026-09-01", "to": "2026-09-30"}}
        # B102b (loi2-t1): planner gia GHI ke hoach da chot nhu planner that (_execute_single) -> D6 phan anh dung cho
        # luu chu phien / ngu canh tai diem chot; cay sun/job (khong co _ghi_ke_hoach_luot) chay nhu truoc
        from app.planner import planner as _pl_mod
        _ghi = getattr(_pl_mod, "_ghi_ke_hoach_luot", None)
        if _ghi:
            _ghi({"intent": "statistic", "params": {}}, dec)
        return {"data": copy.deepcopy(ROWS), "count": len(ROWS), "_execution_plan": dec,
                "_semantic_plan": None, "_req": json.loads(json.dumps(request, default=str))}
class Ctx:
    async def get_or_create_conversation(self, **kw): return None
    async def save_message(self, **kw): return None
    async def get_context(self, sid): return dict(ctx)
    async def update_context(self, *a, **kw): return None
    async def merge_context_with_request(self, sid, request): return request
    async def extract_and_save_context(self, *a, **kw): return None
async def fnone(*a, **kw): return None
async def fintent(q): return {"intent": "statistic", "source": "s1t2"}
async def fana(**kw): return "nhan xet gia"
async def fabout(*a, **kw): return "tra loi gia"
appmod.intent_parser.parse = fintent
appmod.context_manager = Ctx()
history.record_exchange = fnone
llm_router.route_llm = lambda *a, **kw: "TRA LOI GIA"
synthesis.generate_analysis = fana
synthesis.answer_about_result = fabout
appmod.planner = Planner
ts.ENABLED = True
cl = TestClient(appmod.app, raise_server_exceptions=False)
AN = []
for i, c in enumerate(inp["sel"]):
    r = cl.post("/analyze", json={"input": c, "context": {"mesToken": "token-test-b111-gia", "locale": "vi", "session_id": "s1t2-%d" % i,
                                                       "factoryCode": "TMS"}},
                headers={"Authorization": "Bearer khoa-s1t2"})
    try:
        b = r.json()
    except Exception:
        b = r.text
    AN.append([r.status_code, b])
s = json.dumps(PAY, ensure_ascii=False, sort_keys=True)
an_n = len(PAY)
keys = sorted(STORE)
# CT4e D10: doi co giua hai lan hoi CUNG cau, CUNG cache -> lan sau phai goi LLM lai (ke hoach nho luc bat khong tra
# cho luc tat va nguoc lai). Chay sau /analyze de khong doi so do o tren.
TRON = []
if inp.get("tron_co"):
    for truoc, sau in (("bat", None), (None, "bat"), ("bat", "bat"), (None, None)):
        STORE.clear()
        for co_x in (truoc, sau):
            if co_x is None:
                os.environ.pop("HIEU_CAU_KHUNG", None)
            else:
                os.environ["HIEU_CAU_KHUNG"] = co_x
            n0 = len(PAY)
            asyncio.run(ts.select(inp["sel"][0], dict(ctx), "vi"))
            TRON.append(len(PAY) - n0)
    os.environ.pop("HIEU_CAU_KHUNG", None)
print(json.dumps({"find": FIND, "sel_sha": sel_sha, "sel": SEL, "an": AN, "an_n": an_n, "tron": TRON,
                  "khung_prompt": khung_prompt, "max_tok": max_tok, "kl": KL,
                  "an_sha": hashlib.sha256(s.encode()).hexdigest(), "keys": keys, "mes": MES},
                 ensure_ascii=False, default=str, sort_keys=True))
'''


def chay_probe(cay, co, bo_khung=False, tron_co=False):
    env = dict(os.environ)
    env.pop("HIEU_CAU_KHUNG", None)
    if co is not None:
        env["HIEU_CAU_KHUNG"] = co
    r = subprocess.run([sys.executable, "-c", PROBE], cwd=cay, capture_output=True, text=True, timeout=900, env=env,
                       input=json.dumps({"find": CAU_FIND, "sel": CAU_SEL, "llm": LLM_SEL, "bo_khung": bo_khung,
                                         "tron_co": tron_co}, ensure_ascii=False))
    if r.returncode != 0 or not r.stdout.strip():
        print("probe loi (%s, %r): %s" % (cay, co, r.stderr[-800:]))
        return {}
    return json.loads(r.stdout.strip().splitlines()[-1])


def _sach(an):
    # session_id / ts / thoi gian chay: khac giua hai lan chay, khong phai hanh vi
    def bo(x):
        if isinstance(x, dict):
            return {k: bo(v) for k, v in x.items() if k not in ("ts", "elapsed", "elapsed_ms", "duration_ms",
                                                                 "took_ms", "request_id", "timestamp")}
        if isinstance(x, list):
            return [bo(v) for v in x]
        return x
    return bo(an)


# CT4e (26/10): ban cu so cay GOP (588e641 + file nhanh) voi sun/job 588e641 bang git archive -> bam commit, do
# o MOI luot sau khi sun/job di tiep (D0 doi git diff rong, D4 doi body y het ban 21/10). Bat bien that D canh
# la "co thieu / tat / la = khung TAT HAN": prompt khong co luat khung, khong doc / ghi khung, truong khung LLM tra
# ve vo hieu, va moi gia tri la y het co thieu. Kiem tren CHINH cay dang test, khong can commit cu.
goc = chay_probe(BACKEND, None, tron_co=True)
tron = goc.get("tron") or []
check("D10 doi co bat -> thieu / thieu -> bat, cung cau cung cache: lan sau van goi LLM (khong lan ke hoach)",
      len(tron) == 8 and all(n >= 1 for n in tron[:4]), tron)
check("D10 doi chung: cung co hai lan -> lan sau dung cache, 0 luot LLM (probe thay duoc cache)",
      len(tron) == 8 and tron[4] >= 1 and tron[5] == 0 and tron[6] >= 1 and tron[7] == 0, tron)
check("D0 probe chay (find %d, select %d, /analyze %d)" % (
    len(goc.get("find") or []), len(goc.get("sel") or []), len(goc.get("an") or [])),
    len(goc.get("an") or []) == len(CAU_SEL) and goc.get("an_n", 0) > 0, goc.get("an_n"))
check("D0 /analyze khong goi MES that", goc.get("mes") == [], goc.get("mes"))
check("D0 /analyze 200 o moi cau", all(a[0] == 200 for a in goc.get("an") or [[0]]),
      [a[0] for a in goc.get("an") or []])
# D8: co thieu = TAT: luat khung khong vao prompt, max_tokens ban cu, khong khung luot, khong khoa cache khung
check("D8 co thieu: prompt tool_select khong co luat khung", goc.get("khung_prompt") is False,
      goc.get("khung_prompt"))
check("D8 co thieu: max_tokens tool_select chi 512 (ban khong khung)", 1024 not in (goc.get("max_tok") or [1024]),
      goc.get("max_tok"))
check("D8 co thieu: khung_luot None sau moi select", bool(goc.get("kl")) and all(k is None for k in goc["kl"]),
      goc.get("kl"))
check("D8 co thieu: khong doc / ghi khoa cache khung:", not any(str(k).startswith("khung:")
                                                               for k in goc.get("keys") or []), goc.get("keys"))
# D9: co thieu: LLM tra khung hay khong tra -> ke hoach + /analyze y het (khung vo hieu khi tat)
bo = chay_probe(BACKEND, None, bo_khung=True)
check("D9 co thieu: select plan y het khi LLM bo truong khung", bool(bo.get("sel")) and bo.get("sel") == goc.get("sel"),
      [(a, b) for a, b in zip(bo.get("sel") or [], goc.get("sel") or []) if a != b][:1])
check("D9 co thieu: /analyze status + body y het khi LLM bo truong khung",
      bool(bo.get("an")) and _sach(bo.get("an")) == _sach(goc.get("an")),
      [(a, b) for a, b in zip(_sach(bo.get("an") or []), _sach(goc.get("an") or [])) if a != b][:1])
for co in ("tat", "", "0", "off", "TAT", " tat ", "bat_", "bong_", "true", "1"):
    moi = chay_probe(BACKEND, co)
    check("D1 co %r: find() giong co thieu" % co, bool(moi) and moi.get("find") == goc.get("find"))
    check("D2 co %r: select payload giong tung byte co thieu" % co, moi.get("sel_sha") == goc.get("sel_sha")
          and moi.get("sel_sha"), (moi.get("sel_sha"), goc.get("sel_sha")))
    check("D3 co %r: select plan y het co thieu" % co, moi.get("sel") == goc.get("sel"))
    check("D4 co %r: /analyze status + body y het co thieu" % co,
          bool(moi.get("an")) and _sach(moi.get("an")) == _sach(goc.get("an")),
          [(a, b) for a, b in zip(_sach(moi.get("an") or []), _sach(goc.get("an") or [])) if a != b][:1])
    check("D5 co %r: /analyze payload LLM giong tung byte co thieu (%s luot)" % (co, goc.get("an_n")),
          moi.get("an_sha") == goc.get("an_sha") and moi.get("an_n") == goc.get("an_n"))
    check("D6 co %r: khoa cache doc/ghi y het co thieu" % co, moi.get("keys") == goc.get("keys"))
# doi chung: co bat thi payload PHAI khac va luat khung PHAI vao prompt (probe nhay voi co)
for co in ("bat", " BAT "):
    bat = chay_probe(BACKEND, co)
    check("D7 doi chung: co %r -> payload select khac (probe thay duoc khac biet)" % co,
          bool(bat.get("sel_sha")) and bat.get("sel_sha") != goc.get("sel_sha"))
    check("D7 doi chung: co %r -> luat khung vao prompt" % co, bat.get("khung_prompt") is True, bat.get("khung_prompt"))

# ================================================================ E. dot bien
HC = "app/planner/hieu_cau.py"
ONT = "app/config/ontology.yaml"
DOT_BIEN = [
    ("ca: bo kiem 12h", HC, 'return g.endswith("_12h") == noi_12h', "return True"),
    ("ca: bo kiem cum rieng o khoa danh so", HC, "if any(_co_cum(p, c) for k in rieng for p",
     "if False and any(_co_cum(p, c) for k in rieng for p"),
    ("ca: bo kiem chu ca", HC, 'if not any(_co_cum(p, c) for p in _chuoi_list(cfg.get("tu_ca"))):', "if False:"),
    ("ca: bo goi _ca_khop", HC, 'if nv and khoa == "ca" and not _ca_khop(g, nv, ca_cfg):', "if False:"),
    ("sap_xep: bo kiem chieu nguoc", HC, "return not any(_co_cum(p, n) for k in tu if k != c",
     "return True or not any(_co_cum(p, n) for k in tu if k != c"),
    ("sap_xep: bo goi _dung_huong", HC, "if nv and not _dung_huong(", "if False and not _dung_huong("),
    ("cua_toi: so ban bo dau ca khi cau co dau", HC, "if not cau_co_dau and b != t and len(b) > 2",
     "if b != t and len(b) > 2"),
    ("cua_toi: cho ban bo dau 2 ky tu", HC, "if not cau_co_dau and b != t and len(b) > 2",
     "if not cau_co_dau and b != t and len(b) > 1"),
    ("nguong: '1,500' khong con mo ho", HC, r'_SO_MO_HO = re.compile(r"\d{1,3}[.,]\d{3}")',
     r'_SO_MO_HO = re.compile(r"\d{1,3}\.\d{3}")'),
    # BAI 40 SUA 4 (S3): moc theo ma moi, y nghia dot bien giu nguyen
    ("nguong: nhieu cum lay cum cuoi", HC, 'return _so_cum(cum[0]) if len(cum) == 1 else ""',
     'return _so_cum(cum[-1]) if cum else ""'),
    ("nguong: nhieu cum lay cum dau", HC, 'return _so_cum(cum[0]) if len(cum) == 1 else ""',
     'return _so_cum(cum[0]) if cum else ""'),
    ("nguong: bo tu so sanh 'dưới'", ONT, "so_sanh: [dưới, duoi,", "so_sanh: [duoi,"),
    # BAI 40 SUA 4 (S3): moc theo ma moi, y nghia dot bien giu nguyen
    # BAI 45 NEN (S1 01:10 22/10): moc chi cham ranh MA; bo "-" khoi _GACH cung tat luon dau am ("-5") -> khong
    # biet dot bien bi bat vi ranh ma hay vi so am
    ("ma so: '-' khong la ranh", HC, '_DAU_RANH_MA = _GACH + "/:"', '_DAU_RANH_MA = _GACH.replace("-", "") + "/:"'),
    ("ma so: bo kiem ngay", HC, "return not _la_ngay(nv)", "return True"),
    ("ontology: bo '12 tiếng' khoi tu_12h", ONT, "12 tiếng, ", ""),
    ("ontology: bo '하위' khoi sap_xep_tu.tang", ONT, '"적은 순", "하위"]', '"적은 순"]'),
]
GOC = set(DAT_TEN)
tmp = tempfile.mkdtemp(prefix="sun_b655s1t2_db_")
try:
    for ten, f, cu, moi in DOT_BIEN:
        d = os.path.join(tmp, "c")
        if os.path.exists(d):
            shutil.rmtree(d)
        shutil.copytree(os.path.join(BACKEND, "app"), os.path.join(d, "app"))
        p = os.path.join(d, f)
        with open(p, encoding="utf-8") as fh:
            s = fh.read()
        if s.count(cu) < 1:
            check("E dot bien %r: khong tim thay moc" % ten, False, cu)
            continue
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(s.replace(cu, moi, 1))
        env = dict(os.environ, B655S1T2_CAY=d)
        r = subprocess.run([sys.executable, os.path.abspath(__file__)], cwd=d, capture_output=True, text=True,
                           timeout=300, env=env)
        try:
            dat = set(json.loads(r.stdout.strip().splitlines()[-1]))
        except Exception:
            dat = set()
        do = sorted(GOC - dat)
        check("E dot bien %r bi bat (%d ca do)" % (ten, len(do)), len(do) >= 1, r.stderr[-300:])
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("GHI CHU  D (co tat = khung tat han) dat %d ca, E dot bien bi bat %d/%d" % (
    sum(1 for t in DAT_TEN if t.startswith("D")), sum(1 for t in DAT_TEN if t.startswith("E dot bien")),
    len(DOT_BIEN)))
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
