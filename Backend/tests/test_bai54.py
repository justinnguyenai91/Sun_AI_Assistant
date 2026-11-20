# -*- coding: utf-8 -*-
"""BAI 54 — ghep cot OEE (luot MES phu) phai goi MES bang token NGUOI HOI, khong phai token dich vu.

  A  Dau-cuoi: cau chat -> /analyze (TestClient) -> planner + OeeService THAT -> MES gia (httpx.MockTransport ghi header
     Authorization tung luot). 2 cau co ghep cot OEE ("total loss quantity by line", "san luong theo line") x 3 ngu canh
     (mesToken, mes_token "Bearer x", che do dich vu): phai CO luot ghep OEE, va MOI luot (chinh + phu) mang dung token.
  B  MES tu choi (403) luot phu voi token nguoi hoi: bang chinh giu nguyen (HTTP 200, co du lieu, khong cot OEE),
     co ghi chu "Khong ghep duoc OEE ... quyen", va KHONG co luot nao lui ve token dich vu (sau luot bi tu choi).
     HF-B1: 401 (token rejected) on the side call ends the whole turn -> sign-in sentence, no rows.
  C  Don vi auth_plan: gan / ha ngu canh, plan co token thang ngu canh, token hong khong xuong ngu canh, yeu cau song
     song khong lan, tac vu con (create_task) thua huong, het yeu cau thi sach.
  D  Dot bien (ban chep app/ trong mkdtemp, chay lai file nay o tien trinh con) — moi cai phai HONG.
Token trong test la chuoi GIA. Chay: cd Backend && ../.venv/bin/python tests/test_bai54.py
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import contextvars
import io
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
CAY = os.environ.get("BAI54_CAY") or BACKEND
CON = bool(os.environ.get("BAI54_CAY"))

USER = "NGUOIHOI-gia-bai54-a1b2c3d4e5"
SVC = "DICHVU-gia-bai54-f6e7d8c9b0"
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC, "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": "khoa-api-sun-bai54", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",  # E158: TOOL_SCHEMA=true (prod che do phieu)
    "DATABASE_URL": "postgresql://bai54:x@127.0.0.1:1/khong_co", "EXTERNAL_API_RETRIES": "1",
})
for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
        "MES_API_TOKEN", "EXTERNAL_API_FEATURE_CODE", "EXTERNAL_API_PREFIX", "MES_MAX_CONCURRENCY"]:
    os.environ.pop(_k, None)
sys.path.insert(0, CAY)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import auth_plan, mes_gateway, mes_token  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.planner import planner as _planner_mod  # noqa: E402

fails = 0
total = 0


def check(name, cond, info=None):
    global fails, total
    total += 1
    if cond:
        print("ok  ", name)
    else:
        fails += 1
        print("SAI ", name, "" if info is None else "| %s" % (str(info)[:400],))


CAP = []
TU_GHEP_OEE = contextvars.ContextVar("bai54_ghep_oee", default=False)
KICH = {"tu_choi_ghep": None}  # None | 401 | 403: MES tu choi MOI luot phat ra trong ghep cot OEE
ROW = {"modelId": "M1", "poNo": "PO1", "poCode": "PO1", "lineCode": "FC01", "totalActualQty": 7, "defectQty": 1}


async def _handler(req):
    ghep = TU_GHEP_OEE.get()
    CAP.append({"method": req.method, "path": req.url.path, "auth": req.headers.get("authorization"),
                "ghep_oee": ghep})
    if ghep and KICH["tu_choi_ghep"]:
        return httpx.Response(KICH["tu_choi_ghep"], json={"statusCode": KICH["tu_choi_ghep"], "message": "forbidden"})
    return httpx.Response(200, json={"data": [dict(ROW)]})


_Goc = httpx.AsyncClient
httpx.AsyncClient = lambda *a, **kw: _Goc(*a, **{**{k: v for k, v in kw.items() if k != "transport"},
                                                 "transport": httpx.MockTransport(_handler)})

_goc_ghep = _planner_mod.Planner._attach_real_oee


async def _spy_ghep(self, response, execution_plan):
    t = TU_GHEP_OEE.set(True)
    try:
        return await _goc_ghep(self, response, execution_plan)
    finally:
        TU_GHEP_OEE.reset(t)


_planner_mod.Planner._attach_real_oee = _spy_ghep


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
    raise RuntimeError("bai54: khong Groq")




async def _none(**kw):
    return None


async def _pt(**kw):
    return "nhan xet gia"


groq_keys.has_keys = lambda: True
groq_keys.chat_async = _cam
# E158: phieu cho 2 cau du lieu cua bo (truoc day duong legacy khong phieu); cac cuoc goi LLM khac giu _cam.
import _fake_selector as _fs54  # noqa: E402
import _ticket as _tk54  # noqa: E402
_YD = _tk54.yesterday("hôm qua")
_fs54.install(lambda q: {
    "production quantity by line TMS yesterday": _tk54.ticket(
        "san_luong", metrics=["actual_production_qty"], factory="TMS", tf=_tk54.yesterday("yesterday"),
        group_by=["line"]),
    "sản lượng theo line TMS hôm qua": _tk54.ticket(
        "san_luong", metrics=["actual_production_qty"], factory="TMS", tf=_YD, group_by=["line"]),
    "lỗi theo line TMS hôm qua": _tk54.ticket(
        "loi", metrics=["defect_count"], factory="TMS", tf=_YD, group_by=["line"]),
    "tồn kho TMS hôm nay": _tk54.ticket("ton_kho", factory="TMS", tf=_tk54.today()),
    # E759 (GS E555/E312-A1): the bare receipt question states no receipt type, so the
    # ticket carries it like b93c (purchase rows are what this suite expects at /gr/purchase/search).
    "nhập kho TMS hôm qua": _tk54.ticket("nhap_kho", factory="TMS", tf=_YD,
        scope=[{"khoa": "loai_nhap", "gia_tri": "mua", "nguyen_van": "nhập kho"}]),
    # E759 gate: same door, no scope -> the product gate must ask back before any MES fetch.
    "nhập kho TMS hôm nay": _tk54.ticket("nhap_kho", factory="TMS", tf=_tk54.today()),
    "dừng máy theo line TMS hôm qua": _tk54.ticket(
        "dung_may", metrics=["loss_minutes"], factory="TMS", tf=_YD, group_by=["line"]),
    "OEE theo line TMS hôm qua": _tk54.ticket(
        "oee", metrics=["oee"], factory="TMS", tf=_YD, group_by=["line"]),
    "truy vết serial ABC123 TMS": _tk54.ticket(
        "truy_vet", objects=[{"loai": "serial", "nguyen_van": "ABC123"}]),
    "lot ABC123 đi qua công đoạn nào TMS": _tk54.ticket(
        "truy_vet", objects=[{"loai": "lo", "nguyen_van": "ABC123"}]),
    "total loss quantity by line TMS yesterday": _tk54.ticket(
        "loi", metrics=["total_loss_qty"], factory="TMS", tf=_tk54.yesterday("yesterday"), group_by=["line"]),
}.get(q))
synthesis.generate_analysis = _pt
appmod.context_manager = _Ctx()
history.record_exchange = _none
llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
client = TestClient(appmod.app, raise_server_exceptions=False)
API_KEY = os.environ["API_KEYS"]

# E166 (GS): "total loss quantity by line" tren duong phieu la cau loi thuong (/process-defect), ghim o A3-TL;
# cau en ghep OEE thay bang cau san luong theo line di template that /productionOrder/search.
CAU = [("production quantity by line TMS yesterday", "en"), ("sản lượng theo line TMS hôm qua", "vi")]
NGU_CANH = [("mesToken", {"mesToken": USER}, USER),
            ("mes_token 'Bearer x'", {"mes_token": "Bearer " + USER}, USER),
            ("khong token", {}, "DANG_NHAP")]
# B111 (doi ky vong, chu SP 25/10): ngu canh "dich vu" cu (context khong token -> token dich vu) da het: luot hoi khong
# token -> mes_login_required, 0 luot MES. Token dich vu chi con o job noi bo khai dich_vu (doi chung o muc E).
DN = "DANG_NHAP"


def kiem_dang_nhap(nhan, code, b, cap):
    check(nhan + ": B111 khong token -> 200 + mes_login_required, 0 luot MES",
          code == 200 and isinstance(b, dict) and b.get("error") == "mes_login_required" and not cap,
          (code, b.get("error") if isinstance(b, dict) else b, tom(cap)))


def reset_gw():
    mes_gateway._mem_cache.clear()
    mes_gateway._flight_locks.clear()
    mes_gateway._semaphore = None
    from app.adapters import oee_service as _oee
    if _oee._service is not None:
        _oee._service._cache.clear()  # cache OeeService theo token: moi cau phai thuc su goi MES


def hoi(cau, locale, ctx_them):
    reset_gw()
    CAP.clear()
    ctx = {"locale": locale, "factoryCode": "TMS"}
    ctx.update(ctx_them)
    # B111-t1: token do noi goi dat trong ctx_them; ctx_them rong = co y khong token
    r = goi_analyze(client, "/analyze", khong_token=True, json={"input": cau, "context": ctx}, headers={"Authorization": "Bearer " + API_KEY})
    try:
        b = r.json()
    except Exception:  # noqa: BLE001
        b = {"_http": r.status_code}
    return r.status_code, b


def tom(cap):
    return sorted(set((c["path"].rsplit("/api/rest/v1", 1)[-1], (c["auth"] or "")[:14]) for c in cap))


# ================================================================ A. dau-cuoi, 3 ngu canh
for cau, loc in CAU:
    for ten, ctx, mong in NGU_CANH:
        nhan = "A %s | %s" % (cau[:26], ten)
        KICH["tu_choi_ghep"] = None
        code, b = hoi(cau, loc, ctx)
        cap = list(CAP)
        if mong == DN:
            kiem_dang_nhap(nhan, code, b, cap)
            continue
        ghep = [c for c in cap if c["ghep_oee"]]
        check(nhan + ": /analyze 200", code == 200, (code, b.get("error")))
        check(nhan + ": CO luot MES ghep cot OEE (equipment-id / loss-time / work-calendar)",
              any("/equipment-id/" in c["path"] or "/loss-time/" in c["path"] or "/work-calendar/" in c["path"]
                  for c in ghep), tom(cap))
        check(nhan + ": MOI luot ghep OEE mang Bearer <dung token>", ghep and all(
            c["auth"] == "Bearer " + mong for c in ghep), tom(ghep))
        check(nhan + ": MOI luot MES (chinh + phu) mang Bearer <dung token>", cap and all(
            c["auth"] == "Bearer " + mong for c in cap), tom(cap))
        if mong == USER:
            check(nhan + ": KHONG co luot nao mang token dich vu", not any(SVC in (c["auth"] or "") for c in cap),
                  tom(cap))

# ================================================================ A2. cau khac (luot MES phu khac loai): token di dung
# E166 (GS): cau loi KHONG con ky vong luot GET /productionOrder/search (chi duong legacy ghep line moi can);
# ky vong moi: >= 1 luot MES o endpoint loi (/process-defect) va MOI luot mang dung Bearer (danh sach rong -> DO).
CAU_KHAC = [("lỗi theo line TMS hôm qua", "vi", "loi (process-defect)", "/process-defect/search"),
            ("tồn kho TMS hôm nay", "vi", "kho", "/line-stock-report/search"),
            ("nhập kho TMS hôm qua", "vi", "nhap kho", "/gr/purchase/search"),
            ("dừng máy theo line TMS hôm qua", "vi", "dung may (loss-time)", "/loss-time/"),
            ("OEE theo line TMS hôm qua", "vi", "OEE", "/production/search-v2")]
for cau, loc, mota, duong in CAU_KHAC:
    for ten, ctx, mong in NGU_CANH:
        nhan = "A2 %s | %s" % (cau[:24], ten)
        KICH["tu_choi_ghep"] = None
        code, b = hoi(cau, loc, ctx)
        cap = list(CAP)
        if mong == DN:
            kiem_dang_nhap(nhan, code, b, cap)
            continue
        check(nhan + ": /analyze 200 + toi luot %s" % mota, code == 200 and any(duong in c["path"] for c in cap),
              (code, tom(cap)))
        check(nhan + ": MOI luot MES mang Bearer <dung token>" + (" va KHONG token dich vu" if mong == USER else ""),
              cap and all(c["auth"] == "Bearer " + mong for c in cap), tom(cap))

# E759 gate (GS E555/E312-A1): a receipt plan with no receipt type asks back
# (wh_hoi_loai) and never reaches MES, even though MES would answer 200.
code, b = hoi("nhập kho TMS hôm nay", "vi", {"mesToken": USER})
_cap_gate = list(CAP)
check("E759 gate nhap khong loai: HTTP 200", code == 200, (code, b.get("error")))
check("E759 gate nhap khong loai: hoi lai loai (wh_hoi_loai)",
      "Chưa rõ loại nhập / xuất kho" in str(b.get("chat_text") or ""), str(b.get("chat_text") or "")[:200])
check("E759 gate nhap khong loai: khong goi MES", not _cap_gate, tom(_cap_gate))

# ================================================================ B. MES tu choi luot phu
for ma in (403, 401):
    for ten, ctx, mong in NGU_CANH[:2]:
        nhan = "B %d | %s" % (ma, ten)
        KICH["tu_choi_ghep"] = ma
        code, b = hoi("sản lượng theo line TMS hôm qua", "vi", ctx)
        cap = list(CAP)
        ghep = [c for c in cap if c["ghep_oee"]]
        pr = b.get("planner_result") if isinstance(b, dict) else None
        rows = (pr or {}).get("data") if isinstance(pr, dict) else None
        txt = json.dumps(b, ensure_ascii=False)
        if ma == 401:
            # HF-B1 (owner 31/10): MES rejecting the asker's token on a side call ends the whole turn -> sign-in
            # sentence, no rows (before: main table kept + "Khong ghep duoc OEE" note, i.e. data on a rejected token)
            from app.ai import khung_tra_loi as _ktl
            check(nhan + ": /analyze 200 + no_permission + sign-in sentence, no rows (HF-B1)",
                  code == 200 and b.get("error") == "no_permission" and b.get("chat_text") == _ktl.cau("token_het_han", "vi")
                  and not rows, (code, b.get("error"), str(pr)[:200]))
            check(nhan + ": CO luot ghep OEE bi tu choi (de test co nghia)", bool(ghep), tom(cap))
            check(nhan + ": MOI luot mang token nguoi hoi, KHONG lui ve token dich vu",
                  cap and all(c["auth"] == "Bearer " + mong for c in cap), tom(cap))
            check(nhan + ": response KHONG chua token", USER not in txt and SVC not in txt)
            continue
        check(nhan + ": /analyze 200, bang chinh con nguyen (co dong, co lineCode)",
              code == 200 and isinstance(rows, list) and rows and "lineCode" in rows[0], (code, str(pr)[:200]))
        check(nhan + ": khong cot OEE (oee_pct / oa_pct) trong bang",
              isinstance(rows, list) and not any(k in r for r in rows if isinstance(r, dict)
                                                 for k in ("oee_pct", "oa_pct", "op_pct", "oq_pct")), rows)
        check(nhan + ": CO luot ghep OEE bi tu choi (de test co nghia)", bool(ghep), tom(cap))
        check(nhan + ": MOI luot (ke ca sau luot bi tu choi) mang token nguoi hoi, KHONG lui ve token dich vu",
              cap and all(c["auth"] == "Bearer " + mong for c in cap), tom(cap))
        check(nhan + ": ghi chu 'Khong ghep duoc OEE' nen ly do " + ("quyen" if ma == 403 else "token"),
              "Không ghép được OEE" in txt and (("không có quyền" in txt) if ma == 403 else ("token MES" in txt)),
              [m for m in [txt[i:i + 160] for i in range(len(txt)) if txt.startswith("Không ghép", i)]][:1])
        check(nhan + ": ghi chu / response KHONG chua token", USER not in txt and SVC not in txt)
KICH["tu_choi_ghep"] = None

# ================================================================ A3. truy vet khi DW tat (E166: duong phieu prod)
# E166 (GS): tren duong phieu, truy vet khi DW tat (bo nay dat DW_READ_ENABLED=0) KHONG tra mes_chua_co_api:
# truy_vet_service nem TruyVetVeDuongCu (ly do kho_tat) -> app.py tra cau GHI CHU KHO co dinh (intent chat,
# source truy_vet_ve_duong_cu, khong loi, 0 dong) va 0 luot ra ngoai. Token hong -> khong luot nao.
CAU_NOOP = [("truy vết serial ABC123 TMS", "vi"), ("lot ABC123 đi qua công đoạn nào TMS", "vi")]
for cau, loc in CAU_NOOP:
    for ten, ctx, mong in NGU_CANH + [("token hong", {"mesToken": 12345}, None)]:
        nhan = "A3 %s | %s" % (cau[:24], ten)
        KICH["tu_choi_ghep"] = None
        code, b = hoi(cau, loc, ctx)
        cap = list(CAP)
        if mong == DN:
            kiem_dang_nhap(nhan, code, b, cap)
            continue
        if mong is None:
            check(nhan + ": /analyze 200 + no_permission token_hong, 0 luot MES",
                  code == 200 and b.get("error") == "no_permission" and not cap, (code, b.get("error"), tom(cap)))
            continue
        s = json.dumps(b, ensure_ascii=False)
        check(nhan + ": /analyze 200 + ghi chu kho (khong loi, source truy_vet_ve_duong_cu, 0 dong)",
              code == 200 and b.get("error") is None
              and (b.get("intent") or {}).get("source") == "truy_vet_ve_duong_cu"
              and bool(b.get("chat_text")) and not ((b.get("planner_result") or {}).get("data")),
              (code, b.get("error"), b.get("intent")))
        check(nhan + ": 0 luot MES / ra ngoai (ke ca token dich vu)", not cap, tom(cap))
        check(nhan + ": response khong lo token", USER not in s and SVC not in s)

# A3-TL. total loss tren duong phieu (E166): cau loi thuong qua /process-defect, khong con la noop.
for cau, loc in [("total loss quantity by line TMS yesterday", "en")]:
    for ten, ctx, mong in NGU_CANH + [("token hong", {"mesToken": 12345}, None)]:
        nhan = "A3-TL %s | %s" % (cau[:24], ten)
        KICH["tu_choi_ghep"] = None
        code, b = hoi(cau, loc, ctx)
        cap = list(CAP)
        if mong == DN:
            kiem_dang_nhap(nhan, code, b, cap)
            continue
        if mong is None:
            check(nhan + ": /analyze 200 + no_permission token_hong, 0 luot MES",
                  code == 200 and b.get("error") == "no_permission" and not cap, (code, b.get("error"), tom(cap)))
            continue
        # S2 merge (GS E166 point 2): total_loss_qty = defect_count + scrap_qty and scrap_qty has no MES source, so
        # the M2 decision_engine rule answers mes_chua_co_api (rule 5: no partial number), never a defect table.
        check(nhan + ": /analyze 200 + mes_chua_co_api, 0 luot /report",
              code == 200 and b.get("error") == "mes_chua_co_api" and not any("/report" in c["path"] for c in cap),
              (code, b.get("error"), tom(cap)))
        check(nhan + ": MOI luot MES mang Bearer <dung token>", all(
            c["auth"] == "Bearer " + mong for c in cap), tom(cap))
        check(nhan + ": response khong lo token", USER not in json.dumps(b, ensure_ascii=False), "")

# ================================================================ C. auth_plan: nguon = context cua YEU CAU
auth_plan._NGUOI_HOI.set(None)
def _chua_khai():
    try:
        auth_plan.token_nguoi_hoi()
        return False
    except auth_plan.ChuaKhaiNguoiHoi:
        return True


# BAI 54 v3: ngoai yeu cau = CHUA KHAI -> loi ro (vong 2: None = token dich vu, lui im lang)
check("C1 ngoai yeu cau: plan khong auth -> ChuaKhaiNguoiHoi (khong lui ve token dich vu)", _chua_khai())
tk = auth_plan.gan_nguoi_hoi({"mes_token": "Bearer " + USER})
check("C2 gan tu CONTEXT yeu cau: plan KHONG auth -> token nguoi hoi (da bo 'Bearer ')",
      auth_plan.token_nguoi_hoi() == USER, auth_plan.token_nguoi_hoi())
check("C2b plan auth rong {} cung lay tu ngu canh", auth_plan.token_nguoi_hoi() == USER)
check("C2c token_va_hong / token_tu_plan dung cung luat",
      auth_plan.token_va_hong() == (USER, False) and auth_plan.token_va_hong()[0] == USER)
# BAI 54 v4 (S2 16:20 23/10, F-T4 cua test_bai54_v3_tester): khai bao la nguon DUY NHAT -> "hop dong plan" (token
# trong plan thang khai bao) da BO. Doi ky vong C3/C4: plan mang token khac / hong KHONG doi token nguoi hoi.
check("C3 plan co token RIENG KHONG thang khai bao (v4: khai bao la nguon duy nhat)",
      auth_plan.token_nguoi_hoi() == USER)
try:
    _c4 = auth_plan.token_nguoi_hoi()
    loi = None
except mes_token.TokenHong as e:
    _c4, loi = None, e
check("C4 plan mang token HONG khong doi khai bao (v4): van token nguoi hoi, khong TokenHong",
      loi is None and _c4 == USER, (_c4, loi))
auth_plan.ha_nguoi_hoi(tk)
check("C5 ha_nguoi_hoi: het yeu cau thi het khai", _chua_khai())
for ten, ctx in (("khong phai dict", "la"), ("None", None), ("rong", {}), ("token rong", {"mesToken": "  "})):
    tk = auth_plan.gan_nguoi_hoi(ctx)
    # B111 (doi ky vong): khai khong token -> token_nguoi_hoi nem CanDangNhapMes (truoc: None = che do dich vu);
    # token_neu_co (buoc khong goi MES) van None
    try:
        auth_plan.token_nguoi_hoi()
        _c6 = "khong nem"
    except auth_plan.CanDangNhapMes:
        _c6 = "CanDangNhapMes"
    check("C6 context %s -> khai khong token: token_nguoi_hoi nem CanDangNhapMes, token_neu_co None" % ten,
          _c6 == "CanDangNhapMes" and auth_plan.token_neu_co() is None, _c6)
    auth_plan.ha_nguoi_hoi(tk)
for ten, ctx in (("token HONG (so)", {"mesToken": 12345}), ("token HONG (ky tu la)", {"mesToken": "ab\u200bcd"})):
    tk = auth_plan.gan_nguoi_hoi(ctx)
    try:
        auth_plan.token_nguoi_hoi()
        _th = False
    except mes_token.TokenHong:
        _th = True
    check("C6 context %s -> moi luot TokenHong (v3: khong con che do dich vu)" % ten, _th)
    auth_plan.ha_nguoi_hoi(tk)
tk = auth_plan.gan_nguoi_hoi({"mesToken": USER})
tk2 = auth_plan.gan_nguoi_hoi({})
# v3: long (Planner.execute trong /analyze) -> cua ngoai (yeu cau) thang, cua trong khong doi khai
check("C6b khai long: cua ngoai thang, cua trong khong doi token", auth_plan.token_nguoi_hoi() == USER)
auth_plan.ha_nguoi_hoi(tk2)
auth_plan.ha_nguoi_hoi(tk)
tk = auth_plan.gan_nguoi_hoi({"externalApiToken": "X-" + USER, "mesToken": USER})
check("C6c thu tu khoa theo pick_user_token (mesToken truoc externalApiToken)", auth_plan.token_nguoi_hoi() == USER)
auth_plan.ha_nguoi_hoi(tk)


def _tok():
    """B111: luot hoi khong token -> CanDangNhapMes; ghi thanh nhan de so sanh."""
    try:
        return auth_plan.token_nguoi_hoi()
    except auth_plan.CanDangNhapMes:
        return "CAN_DANG_NHAP"


async def _song_song():
    ra = {}

    async def mot(ten, ctx):
        t = auth_plan.gan_nguoi_hoi(ctx)
        try:
            await asyncio.sleep(0.01)
            ra[ten] = _tok()
            await asyncio.sleep(0.01)
            con = asyncio.ensure_future(asyncio.sleep(0, result=_tok()))
            ra[ten + "_con"] = await con
        finally:
            auth_plan.ha_nguoi_hoi(t)

    await asyncio.gather(mot("a", {"mesToken": "AAAA-gia-12345"}), mot("b", {"mes_token": "BBBB-gia-12345"}),
                         mot("dv", {}))
    ra["sau"] = None if _chua_khai() else "CON KHAI"
    return ra


ra = asyncio.run(_song_song())
check("C7 3 yeu cau song song (2 co token + 1 khong token) khong lan, tac vu con thua huong, het thi sach",
      ra == {"a": "AAAA-gia-12345", "a_con": "AAAA-gia-12345", "b": "BBBB-gia-12345", "b_con": "BBBB-gia-12345",
             "dv": "CAN_DANG_NHAP", "dv_con": "CAN_DANG_NHAP", "sau": None}, ra)


class _FakeReq:
    def __init__(self, body):
        self._b = body

    async def json(self):
        return self._b


async def _cua_vao(loi, ctx):
    """Chay app._analyze_chinh that (cua vao yeu cau) voi _analyze_impl gia: do token trong yeu cau, token sau khi ra."""
    thay = {}
    goc = appmod._analyze_impl

    async def _impl(request, authorization):
        thay["trong"] = _tok()  # plan KHONG auth
        if loi == "http":
            raise appmod.HTTPException(400, "gia")
        if loi == "khac":
            raise RuntimeError("gia")
        return {"chat_text": "x"}
    appmod._analyze_impl = _impl
    try:
        try:
            await appmod._analyze_chinh(_FakeReq({"input": "x", "context": ctx}), None)
        except (appmod.HTTPException, RuntimeError):
            pass
        except Exception:  # noqa: BLE001 — hau xu ly payload gia co the loi: ta chi do ngu canh
            pass
    finally:
        appmod._analyze_impl = goc
    return thay.get("trong"), (None if _chua_khai() else "CON KHAI")


for loi in ("khong", "http", "khac"):
    for ten, ctx, mong in (("mesToken", {"mesToken": USER}, USER), ("mes_token Bearer", {"mes_token": "Bearer " + USER}, USER),
                           ("khong token", {}, "CAN_DANG_NHAP")):  # B111: truoc la None (dich vu)
        trong, sau = asyncio.run(_cua_vao(loi, ctx))
        check("C9 cua vao app._analyze_chinh (%s, %s): trong yeu cau lay token tu context, ra khoi (ke ca loi) thi sach"
              % (loi, ten), trong == mong and sau is None, (trong, sau))
check("C8 Sau cac yeu cau dau-cuoi + 401/403: ngu canh cua tien trinh test van sach",
      auth_plan._NGUOI_HOI.get() is None)

# ================================================================ E. MOI nhanh cua decision_engine, plan KHONG auth
# Nguon la context yeu cau chu khong phai plan: ke hoach noop (khong entity) va moi action/entity deu phai ra token
# nguoi hoi o luot MES, du plan khong mang auth. Doi chung: ngoai yeu cau (ngu canh rong) -> token dich vu.
from app.adapters import mes_api_adapter  # noqa: E402
from app.planner.decision_engine import DecisionEngine  # noqa: E402

SEM = [
    ("noop (khong entity)", {"raw_query": "truy vet serial ABC123", "params": {"factoryCode": "TMS"}}),
    ("noop rong", {"raw_query": "", "params": {"factoryCode": "TMS", "from": "2026-10-21", "to": "2026-10-21"}}),
    ("san luong theo line", {"raw_query": "sản lượng theo line TMS hôm qua", "entity": "production",
                             "params": {"factoryCode": "TMS", "from": "2026-10-21", "to": "2026-10-21",
                                        "group_by": ["line"]}}),
    ("loi theo line", {"raw_query": "lỗi theo line TMS hôm qua", "entity": "defect",
                       "params": {"factoryCode": "TMS", "from": "2026-10-21", "to": "2026-10-21", "group_by": ["line"]}}),
    ("loi theo cong doan", {"raw_query": "lỗi công đoạn theo ngày TMS", "entity": "defect",
                            "params": {"factoryCode": "TMS", "from": "2026-10-14", "to": "2026-10-21",
                                       "group_by": ["date"]}}),
    ("metrics defect_percent", {"raw_query": "tỷ lệ lỗi theo line TMS", "entity": "defect",
                                "params": {"factoryCode": "TMS", "from": "2026-10-21", "to": "2026-10-21",
                                           "group_by": ["line"], "metrics": ["defect_percent"]}}),
]
DE = DecisionEngine()
adapter = mes_api_adapter.ApiDataAdapter()
# E138-C0 V2: a decide() plan asking for a computed metric (defect_percent)
# has no single template any more; the real flow turns it into the computed
# join before fetching (Planner._execute_single step 2.5). Run the same two
# steps here so the token checks exercise the real fetch path, not the
# retired raw-template claim. Expectations below are unchanged.
_PL_E = _planner_mod.Planner(None, None, adapter)
for ten, sp in SEM:
    plan = DE.decide(dict(sp))
    check("E %s: decision_engine ra plan KHONG auth (nguon token khong nam o plan)" % ten, "auth" not in plan, plan.get("action"))
    noop = ten.startswith("noop")
    # B111: ({}, DN) = yeu cau khong token -> CanDangNhapMes, 0 luot; ("DV", SVC) = doi chung job noi bo dich_vu
    for ctx_e, mong in (({"mesToken": USER}, USER), ({}, DN), ("DV", SVC), ({"mesToken": 12345}, None)):
        reset_gw()
        CAP.clear()
        loi = None
        khai = (auth_plan.dich_vu("kiem_thu: bai54 E doi chung job noi bo") if ctx_e == "DV"
                else auth_plan.nguoi_hoi(ctx_e))
        try:
            with khai:
                asyncio.run(_PL_E._data_phase(_PL_E._maybe_build_dynamic_computed_plan(dict(plan))))
        except Exception as e:  # noqa: BLE001 — do header cua luot MES da phat + loai loi
            loi = type(e).__name__
        nhan = "E %s (%s)" % (ten, {USER: "ngu canh co token", SVC: "job dich_vu", None: "token hong",
                                    DN: "khong token"}[mong])
        if mong == DN:
            check(nhan + ": B111 CanDangNhapMes, 0 luot MES", loi == "CanDangNhapMes" and not CAP, (loi, tom(CAP)))
        elif mong is None:
            # luat token chay TRUOC moi nhanh (ke ca ke hoach chua co API): hong -> TokenHong, 0 luot
            check(nhan + ": TokenHong, 0 luot MES", loi == "TokenHong" and not CAP, (loi, tom(CAP)))
        elif noop:
            # BAI 55 (co chu y, B105): ke hoach noop khong endpoint -> MesChuaCoApi, khong goi MES (truoc: POST /report)
            check(nhan + ": MesChuaCoApi, 0 luot MES", loi == "MesChuaCoApi" and not CAP, (loi, tom(CAP)))
        else:
            check(nhan + ": co luot MES, MOI luot Bearer <dung token>",
                  CAP and all(c["auth"] == "Bearer " + mong for c in CAP), tom(CAP))

# ================================================================ F. AST: khong chep auth sang plan con trong app/planner
import ast  # noqa: E402

# Chi cac NHA SAN XUAT plan GOC duoc ghi khoa "auth": moi cho dung auth tu CHINH context yeu cau (pick_user_token) cho
# plan goc (hop dong cua plan khi goi adapter truc tiep va khi plan di qua tool_selector -> resolver -> decision). KHONG
# cho nao chep auth tu plan nay sang plan con - viec do thuoc ve auth_plan.token_nguoi_hoi + ngu canh yeu cau.
CHO_PHEP = {"semantic_resolver.py", "tool_selector.py", "decision_engine.py"}
vi_pham = []
pl_dir = os.path.join(CAY, "app", "planner")
for fn in sorted(os.listdir(pl_dir)):
    if not fn.endswith(".py"):
        continue
    with open(os.path.join(pl_dir, fn), encoding="utf-8") as fh:
        cay_ast = ast.parse(fh.read())
    for nut in ast.walk(cay_ast):
        goi = None
        if isinstance(nut, ast.Subscript) and isinstance(nut.ctx, ast.Store) and isinstance(nut.slice, ast.Constant) \
                and nut.slice.value == "auth":
            goi = "[\"auth\"] = ..."
        elif isinstance(nut, ast.Dict) and any(isinstance(k, ast.Constant) and k.value == "auth" for k in nut.keys):
            goi = "{\"auth\": ...}"
        elif isinstance(nut, ast.Call) and isinstance(nut.func, ast.Attribute) and nut.func.attr in (
                "setdefault", "update") and any(isinstance(a, ast.Constant) and a.value == "auth" for a in nut.args):
            goi = ".%s(\"auth\", ...)" % nut.func.attr
        elif isinstance(nut, ast.keyword) and nut.arg == "auth":
            goi = "auth=..."
        if goi and fn not in CHO_PHEP:
            vi_pham.append("%s:%d %s" % (fn, nut.lineno, goi))
check("F1 app/planner: khong file nao ngoai nha san xuat plan goc (%s) ghi khoa 'auth' vao plan" % sorted(CHO_PHEP),
      not vi_pham, vi_pham)
with open(os.path.join(pl_dir, "planner.py"), encoding="utf-8") as fh:
    _pl_src = fh.read()
check("F2 planner.py: khong con doc execution_plan.get('auth') / plan.get('auth') de chuyen token",
      "execution_plan.get(\"auth\")" not in _pl_src and "plan.get(\"auth\")" not in _pl_src)
with open(os.path.join(CAY, "app", "app.py"), encoding="utf-8") as fh:
    _app_src = fh.read()
check("F3 app._analyze_chinh khai nguoi hoi tu context qua helper vao/ra auth_plan.nguoi_hoi",
      _app_src.count("auth_plan as _auth_plan_nh") == 1 and "with _auth_plan_nh.nguoi_hoi(_ctx_nh):" in _app_src)
# v3: cua vao thu hai (Planner.execute) khai qua CUNG helper; gan_/ha_nguoi_hoi chi con trong auth_plan
check("F4 khong noi nao ngoai auth_plan goi gan_nguoi_hoi (cua vao dung nguoi_hoi)", sum(
    open(os.path.join(dp, f), encoding="utf-8").read().count("gan_nguoi_hoi(") for dp, _, fs in os.walk(os.path.join(CAY, "app"))
    for f in fs if f.endswith(".py") and f != "auth_plan.py") == 0)

print()
print("%s: %d/%d check HONG" % ("DAT" if fails == 0 else "KHONG DAT", fails, total))


# ================================================================ D. dot bien (chi tien trinh me)
AD = "app/adapters/"
PL = "app/planner/planner.py"
APP = "app/app.py"
DOT_BIEN = [
    ("M1 cua vao _analyze_chinh khong gan ngu canh",
     [(APP, "with _auth_plan_nh.nguoi_hoi(_ctx_nh):", "if True:")]),
    ("M2 cua vao gan tu NGUON SAI (auth cua plan thay vi context yeu cau)",
     [(APP, "with _auth_plan_nh.nguoi_hoi(_ctx_nh):", "with _auth_plan_nh.nguoi_hoi({}):")]),
    ("M3 cua vao khong ha ngu canh (ro sang yeu cau sau)",
     [(AD + "auth_plan.py", "    finally:\n        ha_nguoi_hoi(t)\n", "    finally:\n        pass\n")]),
    ("M4 token_nguoi_hoi bo xuong ngu canh",
     [(AD + "auth_plan.py", "    return k.token\n", "    return None\n")]),
    ("M5 OeeService._headers bo ngu canh _REQ_TOKEN va token tham so (luon token dich vu)",
     [(AD + "oee_service.py", "auth_plan.authorization(self._token, token)",  # BAI 54 v4: neo = MOT ham header
       "mes_token.bearer(self._token)")]),
    ("M6 ghep OEE bi tu choi: bo ghi chu quyen / token",
     [(PL, "if _llch(e):\n                    pass", "if True:\n                    pass")]),
    ("M7 ghep OEE bi tu choi: lui ve token dich vu (thu lai luot phu voi ngu canh rong)",
     [(PL, "                if not _llch(e):\n                    return response\n",
       "                from app.adapters import auth_plan as _ap7\n"
       "                _t0 = _ap7.gan_nguoi_hoi({})\n"
       "                try:\n"
       "                    await get_oee_service().execute({\"filters\": {\"factoryCode\": factory, \"from\": date_from, "
       "\"to\": date_to}, \"group_by\": dims, \"fixed_params\": {\"view\": \"oee\"}})\n"
       "                except Exception:\n"
       "                    pass\n"
       "                _ap7.ha_nguoi_hoi(_t0)\n"
       "                return response\n")]),
    ("M9 chep tay auth sang plan con trong planner (cach cu) -> AST bat",
     [(PL, "            ctx = request.get(\"context\") or {}\n            if not isinstance(ctx, dict):\n                ctx = {}  # Planner co the bi goi thang", "            ctx = request.get(\"context\") or {}\n            request['auth'] = ctx\n            if not isinstance(ctx, dict):\n                ctx = {}  # Planner co the bi goi thang")]),
    ("M10 decision_engine noop mat token: adapter bo ngu canh (token_nguoi_hoi chi doc plan)",
     # BAI 54 v7: gan_nguoi_hoi dem yeu cau dang phuc vu -> dong set doi thanh "t = ..." (cung nghia dot bien)
     [(AD + "auth_plan.py", "    t = _NGUOI_HOI.set(_Khai(tok, hong, \"yeu_cau\"))",
       "    t = _NGUOI_HOI.set(_Khai(None, hong, \"yeu_cau\"))")]),
]


def chay_con(cay):
    env = dict(os.environ, BAI54_CAY=cay)
    try:
        p = subprocess.run([sys.executable, os.path.abspath(__file__)], cwd=cay, env=env, capture_output=True,
                           text=True, timeout=900)
        out = p.stdout
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"").decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        out += "\nQUA GIO"
    dong = [x for x in out.splitlines() if x.startswith("SAI ")]
    return dong, (out.strip().splitlines() or [""])[-1]


def ap(tmp, ds):
    for f, cu, moi in ds:
        fp = os.path.join(tmp, f.replace("app/", "app/", 1))
        with open(fp, encoding="utf-8") as fh:
            s = fh.read()
        if s.count(cu) != 1:
            return "moc %r xuat hien %d lan trong %s" % (cu[:60], s.count(cu), f)
        with open(fp, "w", encoding="utf-8") as fh:
            fh.write(s.replace(cu, moi))
    return None


if not CON and not os.environ.get("BAI54_KHONG_DOT_BIEN"):
    for ten, ds in DOT_BIEN:
        tmp = tempfile.mkdtemp(prefix="bai54_")
        try:
            for thu_muc in ("app", "models", "semantic"):
                if os.path.isdir(os.path.join(CAY, thu_muc)):
                    shutil.copytree(os.path.join(CAY, thu_muc), os.path.join(tmp, thu_muc),
                                    ignore=shutil.ignore_patterns("__pycache__"))
            loi = ap(tmp, ds)
            check("D dot bien '%s' ap duoc" % ten, loi is None, loi)
            if loi:
                continue
            dong, cuoi = chay_con(tmp)
            check("D dot bien '%s' bi bat (>=1 SAI)" % ten, len(dong) >= 1, cuoi)
            for d in dong[:2]:
                print("      ->", d[:170])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print()
    print("TONG (ke ca dot bien): %s, %d/%d check HONG" % ("DAT" if fails == 0 else "KHONG DAT", fails, total))
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
