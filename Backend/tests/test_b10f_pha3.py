# -*- coding: utf-8 -*-
"""B10f vong 3 — ca co tinh lam hong (tester vong 3): token JWT/base64, nhanh FeatureCode trong app,
gop truncated theo path, _token_ok cua supply_service gap 601 thieu FeatureCode.

Khong goi Groq / MES / DB. Chay: python tests/test_b10f_pha3.py (tu thu muc Backend).
Ca `known=True` = loi da biet / can chu SP quyet, in BIET, khong tinh la hong.
"""
import asyncio
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, mes_gateway  # noqa: E402
from app.adapters import mes_token as mt  # noqa: E402
from app.adapters.errors import MesAuthError  # noqa: E402

fails = 0
total = 0
KNOWN = []
HERE = os.path.dirname(os.path.abspath(__file__))


def check(name, cond, known=False):
    global fails, total
    total += 1
    if not cond:
        if known:
            KNOWN.append(name)
            print("BIET", name)
        else:
            fails += 1
            print("SAI ", name)


# 1. Token hop le phai qua nguyen ven
JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjMiLCJleHAiOjE3OTk5OTk5OTl9.aB-cD_eF-0123456789xyz"
for raw, want in [
    (JWT, JWT),
    ("Bearer " + JWT, JWT),
    ("bearer\t" + JWT + "\r\n", JWT),
    ("﻿Bearer " + JWT + "​", JWT),
    ("ab+cd/ef==", "ab+cd/ef=="),           # base64 chuan
    ("Bearer ab+cd/ef==", "ab+cd/ef=="),
    ("a~b!c#d$e%f&g*h", "a~b!c#d$e%f&g*h"),  # ASCII in duoc 33-126
    ("x" * 4096, "x" * 4096),                # token dai
    ("Bearer-abc", "Bearer-abc"),            # khong co khoang trang sau "Bearer" -> la token
]:
    got = mt.clean(raw)
    check("1 clean(%r) = %r (duoc %r)" % (raw[:40], want[:40], (got or "")[:40]), got == want)
check("1 bearer(JWT) = 'Bearer '+JWT", mt.bearer(JWT, "svc") == "Bearer " + JWT)
check("1 bearer('ab+cd/ef==')", mt.bearer("ab+cd/ef==") == "Bearer ab+cd/ef==")

# 1a'. HOA-e470fff: khoang trang / vo hinh o MEP khong lam token hong. Truoc: "abc"+U+2028 -> None (luat cu cua
# mes_token khong cat U+2028 / U+3000). Yeu cau moi lam bang chung: docs/phien/S3-viec.md BAI 45 muc 1 ("MOT ham lam
# sach mes_token.clean dung o moi cua; chon luat RONG: cat mep khong bao gio lam doi mot token dung vi token that chi
# gom ASCII in duoc", ee5fbbaa, mes_token._EDGE). Khoang trang o GIUA van hong (ca "ab cd" o 1b).
for raw, want in (("abc\u2028", "abc"), ("abc\u3000", "abc"), ("\u2029abc", "abc"), ("abc\u0085", "abc")):
    check("1a' clean(%r) = %r (duoc %r)" % (raw, want, mt.clean(raw)), mt.clean(raw) == want)
    check("1a' bearer(%r,'svc') = 'Bearer abc' (duoc %r)" % (raw, mt.bearer(raw, "svc")),
          mt.bearer(raw, "svc") == "Bearer " + want)

# 1b. Token khong hop le -> None, roi xuong ung vien sau (khong vo, khong lot ky tu la vao header)
for raw in ("ab cd", "аbc", "ab\tcd", "ab\x7fcd", "Bearer  ab cd"):
    got = mt.clean(raw)
    check("1b clean(%r) -> None (duoc %r)" % (raw, got), got is None)
    # B62 H72=b (chu SP 19/10): co gia tri ma hong -> TokenHong, KHONG roi xuong token dich vu
    try:
        h = mt.bearer(raw, "svc")
    except mt.TokenHong:
        h = "TokenHong"
    check("1b bearer(%r,'svc') -> TokenHong (duoc %r)" % (raw, h), h == "TokenHong")
# "Bearer Bearer xyz" (FE tu ghep hai lan): B62 bo het tien to lap -> 'xyz'
check("1b clean('Bearer Bearer xyz') -> 'xyz' (duoc %r)" % mt.clean("Bearer Bearer xyz"),
      mt.clean("Bearer Bearer xyz") == "xyz")


# 2. app.py nhanh MesAuthError — B62e: kiem HANH VI qua /analyze that (MES gia tra 401/403/601 + statusCode,
#    tests/_b10f_mes_auth_hanh_vi.py chay trong tien trinh rieng), khong cat ma nguon / eval bieu thuc nua.
def _hanh_vi():
    import subprocess
    r = subprocess.run([sys.executable, os.path.join(HERE, "_b10f_mes_auth_hanh_vi.py")],
                       cwd=os.path.join(HERE, ".."), capture_output=True, text=True, timeout=900)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:  # noqa: BLE001
        return {}


_HV = _hanh_vi()
check("2 chay duoc /analyze voi MES 401/403/601 (%d ca)" % len(_HV), len(_HV) >= 10)


def cfg_err(ten):
    """Co token nguoi hoi ma tra mes_unauthorized + thong bao cau hinh = app coi la loi CAU HINH FeatureCode."""
    v = _HV.get(ten) or {}
    return v.get("error") == "mes_unauthorized" and "cấu hình FeatureCode" in (v.get("chat_text") or "")


if _HV:
    check("2 'unauthorized_missing_feature_code' -> loi cau hinh", cfg_err("cfg_user_vi"))
    check("2 'UNAUTHORIZED_MISSING_FEATURE_CODE' -> loi cau hinh", cfg_err("cfg_hoa_user_vi"))
    check("2 'unauthorized_invalid_token' -> KHONG phai loi cau hinh", not cfg_err("tok601_user_vi"))
    check("2 detail rong -> KHONG", not cfg_err("rong601_user_vi"))
    check("2 detail '601' -> KHONG", not cfg_err("so601_user_vi"))
    # Detail co chu feature_code nhung la LOI QUYEN (ma gia dinh, MES chua cong bo) -> khop chuoi con nen bi coi la
    # loi cau hinh va noi voi nguoi dung "khong phai do quyen cua ban". So khop dung ma se an toan hon.
    for ten, d in (("quyen_fc_user_vi", "forbidden_feature_code_not_granted"),
                   ("quyen_fc2_user_vi", "user has no permission for featureCode user.get"),
                   ("quyen_fc3_user_vi", '<html>403 feature_code denied</html>')):
        check("2 detail %r (loi quyen) KHONG bi coi la loi cau hinh" % d, not cfg_err(ten), known=True)
    # Ma MES chua kiem: chi "unauthorized_missing_feature_code" duoc tai lieu (docs/api-mes-da-cung-cap.md:15)
    from app.adapters.errors import la_loi_cau_hinh  # noqa: E402
    check("2 so khop dung ma 'unauthorized_missing_feature_code' (khong khop chuoi con)",
          not la_loi_cau_hinh(MesAuthError("/x", "forbidden_feature_code_not_granted", status=403)), known=True)

# 2b. Thu tu: loi cau hinh xet TRUOC token nguoi hoi (co token van mes_unauthorized, khong nhan token_het_han);
#     error code dung hop dong FE
check("2b loi cau hinh + token nguoi hoi -> mes_unauthorized, khong no_permission/token_het_han (%s)"
      % (_HV.get("cfg_user_vi") or {}).get("error_code"),
      (_HV.get("cfg_user_vi") or {}).get("error_code") == ["mes_unauthorized"] and cfg_err("cfg_user_vi"))
# B111 (luat B1): khong token -> can dang nhap MES TRUOC moi luot MES (khong con "che do dich vu" gap loi cau hinh).
check("2b error = mes_unauthorized khi loi cau hinh co token; khong token -> mes_login_required (B111)",
      (_HV.get("cfg_svc_vi") or {}).get("error") == "mes_login_required"
      and (_HV.get("cfg_user_vi") or {}).get("error") == "mes_unauthorized")
_FE = open(os.path.join(HERE, "..", "..", "docs", "huong-dan-FE-tich-hop-Sun.md"), encoding="utf-8").read()
check("2b hop dong FE con no_permission + mes_unauthorized", "`no_permission`" in _FE and "`mes_unauthorized`" in _FE)


# 3. data_notes.mark_truncated gop theo path
def notes(*calls):
    data_notes.begin()
    for c in calls:
        data_notes.mark_truncated(*c)
    return data_notes.snapshot()["truncated"], data_notes.warnings(True, False), data_notes.warnings(False, False)


# 3a. thu tu nguoc: dut truoc, cham tran sau (khong xay ra trong 1 lan goi, nhung gop phai on dinh)
t, w, we = notes(("/x", 2, 100, data_notes.REASON_ERROR), ("/x", 5, 100))
check("3a error 2 roi cap 5 -> 2 trang, error (%s)" % t, len(t) == 1 and t[0]["pages"] == 2 and t[0]["reason"] == "error")
# 3b. unreadable
t, w, we = notes(("/x", 5, 100), ("/x", 3, 100, data_notes.REASON_UNREADABLE))
check("3b canh bao vi 'không đọc được', 3 / 100 (%r)" % w[:1], w and "không đọc được" in w[0] and "3 / 100" in w[0])
check("3b canh bao en 'unreadable', 3 / 100 (%r)" % we[:1], we and "unreadable" in we[0] and "3 / 100" in we[0])
# 3c. pages = 0 / total None / reason la
t, w, we = notes(("/y", 0, None, data_notes.REASON_ERROR))
check("3c 0 trang, khong total -> khong vo, khong ' / ' (%r)" % w[:1], w and "đọc 0 trang" in w[0] and " / " not in w[0])
t, w, we = notes(("/y", 3, 10, "la_lung"))
check("3c reason la -> van canh bao (%r)" % w[:1], bool(w) and "chưa đầy đủ" in w[0])
# 3d. total_pages bo sung khi muc dau khong co
t, w, we = notes(("/z", 4, None, data_notes.REASON_ERROR), ("/z", 6, 50))
check("3d total bo sung 50, pages giu 4 (%s)" % t, t[0]["pages"] == 4 and t[0]["total_pages"] == 50)
# 3e. CUNG path, KHAC query (vd so sanh thang 8 va thang 9 cung endpoint): thang 8 cham tran 40/100, thang 9 dut o
#     trang 3 / 50. Gop theo path -> mot muc "3 / 100, MES loi giua chung": 100 la cua thang 8, 3 la cua thang 9.
t, w, we = notes(("http://mes/api/rest/v1/production/search-v2", 40, 100),
                 ("http://mes/api/rest/v1/production/search-v2", 3, 50, data_notes.REASON_ERROR))
check("3e cung path khac query: canh bao khong ghep so trang cua hai truy van (%r)" % w[:1],
      not (len(t) == 1 and t[0]["pages"] == 3 and t[0]["total_pages"] == 100), known=True)
# 3f. ly do va so trang phai cung mot lan: error o trang 2, roi unreadable o trang 4 (lan khac) -> giu 2 + error
t, w, we = notes(("/p", 2, 10, data_notes.REASON_ERROR), ("/p", 4, 10, data_notes.REASON_UNREADABLE))
check("3f so trang va ly do tu cung mot lan (%s)" % t, t[0]["pages"] == 2 and t[0]["reason"] == "error", known=True)
# 3g. ngoai request (chua begin) -> khong vo
data_notes._state.set(None)
try:
    data_notes.mark_truncated("/q", 1, 2, data_notes.REASON_ERROR)
    check("3g ngoai request khong vo", True)
except Exception as e:  # noqa: BLE001
    check("3g ngoai request khong vo (%r)" % e, False)


# 4. supply_service._token_ok: 601 unauthorized_missing_feature_code -> detail chi "601" -> app noi "khong co quyen"
try:
    from app.adapters import supply_service as ss
    real_req = mes_gateway.request

    async def fake(method, url, **kw):
        return mes_gateway.CachedResponse(601, json.dumps({"statusCode": "unauthorized_missing_feature_code"}))

    async def go():
        svc = ss.SupplyService() if hasattr(ss, "SupplyService") else None
        if svc is None:
            return None
        svc._base_urls = {"TMS": "http://mes-prod.invalid"}
        ss._token_cache.clear()
        try:
            # BAI 54 v4: _token_ok kiem token cua nguoi hoi DA KHAI (khai bao la nguon duy nhat cua header)
            from _khai_auth import khai_token
            with khai_token("tok"):
                await svc._token_ok("TMS", "tok", "2026-09")
        except MesAuthError as e:
            return e
        return "khong nem"
    mes_gateway.request = fake
    try:
        o = asyncio.run(go())
    finally:
        mes_gateway.request = real_req
    if o is None:
        print("bo qua 4: khong tim thay SupplyService")
    else:
        check("4 _token_ok 601 -> MesAuthError (duoc %r)" % o, isinstance(o, MesAuthError))
        check("4 _token_ok 601 thieu FeatureCode -> detail mang statusCode (duoc %r)" % getattr(o, "detail", o),
              isinstance(o, MesAuthError) and "feature_code" in o.detail, known=True)
except Exception as e:  # noqa: BLE001
    check("4 dung duoc SupplyService (%r)" % e, False)

if KNOWN:
    print("Loi da biet (khong tinh): %d" % len(KNOWN))
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
