# -*- coding: utf-8 -*-
"""B10f vong 2 — ca co tinh lam hong (tester): mes_token.clean/pick_user_token/bearer, 601 trong mes_api_adapter
(token dich vu vs token nguoi hoi, thieu FeatureCode), ghi chu du lieu bi cat khi phan trang dut giua chung,
cac cho con tu ghep header Authorization.

Khong goi Groq / MES / DB. Chay: python tests/test_b10f_pha2.py (tu thu muc Backend).
"""
import contextlib
import asyncio
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx  # noqa: E402

from app.adapters import data_notes, mes_gateway  # noqa: E402
from app.adapters import mes_token as mt  # noqa: E402
from app.adapters.errors import MesAuthError  # noqa: E402
from app.adapters.mes_api_adapter import ApiDataAdapter  # noqa: E402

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


def ascii_ok(s):
    try:
        s.encode("ascii")
        return True
    except UnicodeEncodeError:
        return False


# 1. clean(): bien the "bearer" tron / xuong dong / hoa thuong / unicode / khong phai chuoi
for raw, want in [
    ("bearer", None), ("Bearer", None), ("Bearer\n", None), ("BEARER \t ", None), ("  bearer  ", None),
    ("Bearer\nabc", "abc"), ("  BEARER   abc  ", "abc"), ("bearer\tabc", "abc"),
    ("Bearerabc", "Bearerabc"),  # khong co khoang trang -> la token, khong duoc cat
    ("abc.def-ghi_jk", "abc.def-ghi_jk"),
    (" Bearer abc ", "abc"),  # NBSP la khoang trang unicode
    ("", None), ("   ", None), ("\n\t", None),
    (12345, None), (b"abc", None), (None, None), (["abc"], None), ({"t": "abc"}, None), (True, None),
]:
    got = mt.clean(raw)
    check("1 clean(%r) = %r (duoc %r)" % (raw, want, got), got == want)

# 1b. bearer(): khong bao gio "Bearer Bearer"; rong (None/""/khoang trang) thi xuong ung vien sau.
# B62 H72=b (chu SP 19/10): ung vien CO gia tri ma hong -> TokenHong, khong xuong token dich vu nua.
def _bearer_kq(*c):
    try:
        return mt.bearer(*c)
    except mt.TokenHong:
        return "TokenHong"


check("1b bearer('Bearer x', 'svc') = 'Bearer x'", mt.bearer("Bearer x", "svc") == "Bearer x")
check("1b bearer('bearer', 'svc') = TokenHong", _bearer_kq("bearer", "svc") == "TokenHong")
check("1b bearer('Bearer\\n', None, 'svc') = TokenHong", _bearer_kq("Bearer\n", None, "svc") == "TokenHong")
check("1b bearer(12345, 'svc') = TokenHong", _bearer_kq(12345, "svc") == "TokenHong")
check("1b bearer('', None, '  ', 'svc') = 'Bearer svc'", mt.bearer("", None, "  ", "svc") == "Bearer svc")
for c in ("x", "Bearer x", "BEARER   x", " bearer\tx "):
    check("1b bearer(%r) khong co 'Bearer Bearer'" % c, "bearer bearer" not in mt.bearer(c).lower())

# 1c. token co ky tu vo hinh ngoai ASCII (zero-width space dan tu clipboard): header gui di phai ASCII,
#     neu khong httpx nem UnicodeEncodeError -> mes_api_adapter nuot thanh [] ("khong co du lieu").
#     Co tu truoc B10f (khong phai hoi quy); vong 3 da sua trong mes_token.clean -> kiem that.
h = mt.bearer("Bearer ​abc")
check("1c bearer('Bearer \\u200babc') ra header ASCII (duoc %r)" % h, ascii_ok(h))
# Vong 3: ky tu vo hinh o dau/cuoi bi cat; ky tu la o GIUA -> token khong hop le (None), roi xuong ung vien sau
check("1c ... va dung la 'Bearer abc' (duoc %r)" % h, h == "Bearer abc")
for raw in ("ab\u200bcd", "ab cd", "abcé", "ab\ncd", "ab\x00cd"):
    check("1c clean(%r) -> None (ky tu la o giua)" % raw, mt.clean(raw) is None)
    check("1c bearer(%r, 'svc') -> TokenHong (B62)" % raw, _bearer_kq(raw, "svc") == "TokenHong")
for raw in ("\ufeffabc", "abc\u200b", "\u2060Bearer abc\u200d"):
    check("1c clean(%r) -> 'abc' (cat vo hinh dau/cuoi)" % raw, mt.clean(raw) == "abc")

# 1d. pick_user_token
for ctx, want in [
    ({"mesToken": "bearer", "mes_token": "real"}, "real"),
    ({"mesToken": "Bearer\n", "externalApiBearer": "Bearer zz"}, "zz"),
    ({"mesToken": 123, "mes_token": None, "externalApiToken": "e"}, "e"),
    ({"token": "plain"}, None),
    ({}, None), (None, None), ([{"mesToken": "x"}], None), ("mesToken", None),
]:
    got = mt.pick_user_token(ctx)
    check("1d pick_user_token(%r) = %r (duoc %r)" % (ctx, want, got), got == want)


# 2. mes_api_adapter: 601 voi token DICH VU / token nguoi hoi / thieu FeatureCode
real_req = mes_gateway.request


class FakeMes:
    def __init__(self, codes, body=None, total_pages=2):
        self.codes = codes  # page -> status
        self.body = body or {"statusCode": "unauthorized_invalid_token"}
        self.total_pages = total_pages
        self.auth = []

    async def request(self, method, url, *, params=None, headers=None, **kw):
        self.auth.append((headers or {}).get("Authorization"))
        page = int((params or {}).get("page") or 0)
        code = self.codes.get(page, 200)
        if code == "badjson":
            return mes_gateway.CachedResponse(200, "<html>gateway</html>")
        if code == "conn":
            raise httpx.ConnectError("dut mang trang %d" % page)
        if code != 200:
            return mes_gateway.CachedResponse(code, json.dumps(self.body))
        return mes_gateway.CachedResponse(200, json.dumps(
            {"data": {"content": [{"lineCode": "L%d" % page, "qty": 1}], "totalPages": self.total_pages}}))


# BAI 54 v3 — ly do khai o file nay: goi thang ApiDataAdapter().execute (khong qua /analyze), plan khong token
def _dich_vu(ly_do):
    """BAI 54 v3: goi THANG adapter / Planner (khong qua cua vao yeu cau /analyze) phai KHAI che do chay; plan khong
    token -> token dich vu TUONG MINH (truoc: lui im lang khi chua khai). Cay cu chua co auth_plan.dich_vu -> khong khai."""
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        return contextlib.nullcontext()
    f = getattr(_ap, "dich_vu", None)
    return f("kiem_thu: " + ly_do) if f else contextlib.nullcontext()


def _chay_dich_vu(coro):
    """asyncio.run trong khai dich vu (asyncio.run chep ngu canh luc goi -> moi luot MES ben trong thay khai bao)."""
    with _dich_vu(os.path.basename(__file__) + ": goi thang adapter"):
        return asyncio.run(coro)


def _chay_khai(auth, coro):
    """BAI 54 v4: plan khong con la nguon token -> test khai nguoi hoi tu auth cu (tests/_khai_auth.py); khong auth thi
    van khai dich vu tuong minh."""
    if auth is None:
        return _chay_dich_vu(coro)
    from _khai_auth import khai_auth
    with khai_auth(auth):
        return asyncio.run(coro)


def run(codes, auth=None, body=None, total_pages=2, env=None):
    fm = FakeMes(codes, body, total_pages)
    mes_gateway.request = fm.request
    plan = {"endpoint": "/production/search-v2", "method": "GET", "entity": "production", "action": "statistic",
            "filters": {"factoryCode": "TMS", "from": "2026-12-31", "to": "2027-01-01"}}
    if auth is not None:
        plan["auth"] = auth
    old = {k: os.environ.get(k) for k in (env or {})}
    os.environ.update(env or {})

    async def go():
        data_notes.begin()
        try:
            out = await ApiDataAdapter().execute(plan)
        except BaseException as e:  # noqa: BLE001
            out = e
        return out, data_notes.snapshot(), data_notes.warnings(True, False)
    try:
        out, snap, warns = _chay_khai(auth, go())
    finally:
        mes_gateway.request = real_req
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    return out, snap, warns, fm


# 2a. Khong co token nguoi hoi, token dich vu bi 601 -> van MesAuthError (app chon mes_unauthorized vi
#     _mes_user_token rong — kiem ma nguon o 3 ben duoi). Token dich vu dang "Bearer svc" cung khong nhan doi.
_old_tok = os.environ.get("EXTERNAL_API_TOKEN")
os.environ["EXTERNAL_API_TOKEN"] = "Bearer svc-tok"
try:
    out, snap, warns, fm = run({0: 601}, auth=None)
    check("2a token dich vu bi 601 -> MesAuthError (duoc %s)" % type(out).__name__, isinstance(out, MesAuthError))
    check("2a header token dich vu = 'Bearer svc-tok' (duoc %s)" % fm.auth[:1], fm.auth[:1] == ["Bearer svc-tok"])
    # 2b. B62 H72=b (chu SP 19/10): mesToken = "bearer" tron la token CO ma hong -> TokenHong, 0 luot MES, khong
    #     roi ve token dich vu (app tra no_permission truoc khi goi planner)
    out, snap, warns, fm = run({0: 601}, auth={"mes_token": "bearer"})
    check("2b auth.mes_token='bearer' -> TokenHong, 0 luot MES (duoc %s, %s)" % (type(out).__name__, fm.auth[:1]),
          isinstance(out, mt.TokenHong) and fm.auth == [])
    try:
        mt.pick_user_token({"mesToken": "bearer"})
        _kq = "khong nem"
    except mt.TokenHong:
        _kq = "TokenHong"
    check("2b ... va pick_user_token nem TokenHong (duoc %s)" % _kq, _kq == "TokenHong")
finally:
    if _old_tok is None:
        os.environ.pop("EXTERNAL_API_TOKEN", None)
    else:
        os.environ["EXTERNAL_API_TOKEN"] = _old_tok

# 2c. 601 kem detail de app phan biet
out, snap, warns, fm = run({0: 601}, auth={"mes_token": "U"}, body={"statusCode": "unauthorized_missing_feature_code"})
check("2c 601 thieu FeatureCode -> MesAuthError mang detail (duoc %r)" % getattr(out, "detail", out),
      isinstance(out, MesAuthError) and "feature_code" in out.detail)
# 2d. body 601 la mang / rong / khong phai JSON -> van MesAuthError, khong vo
for body in ([], "", None):
    fm_body = body

    class _B(FakeMes):
        async def request(self, method, url, *, params=None, headers=None, **kw):
            return mes_gateway.CachedResponse(601, json.dumps(fm_body) if fm_body is not None else "not json")
    fmb = _B({})
    mes_gateway.request = fmb.request

    async def _go():
        try:
            return await ApiDataAdapter().execute({"endpoint": "/x", "method": "GET", "action": "statistic",
                                                    "filters": {"factoryCode": "TMS"}, "auth": {"mes_token": "U"}})
        except BaseException as e:  # noqa: BLE001
            return e
    try:
        o = _chay_khai({"mes_token": "U"}, _go())
    finally:
        mes_gateway.request = real_req
    check("2d 601 body=%r -> MesAuthError (duoc %s)" % (body, type(o).__name__), isinstance(o, MesAuthError))

# 3. app.py: nhanh MesAuthError — B62e: kiem HANH VI qua /analyze that (MES gia tra 401/403/601 + statusCode,
#    tests/_b10f_mes_auth_hanh_vi.py chay trong tien trinh rieng), khong cat ma nguon theo moc chuoi nua.
_APP = open(os.path.join(HERE, "..", "app", "app.py"), encoding="utf-8").read()


def _hanh_vi():
    import subprocess
    r = subprocess.run([sys.executable, os.path.join(HERE, "_b10f_mes_auth_hanh_vi.py")],
                       cwd=os.path.join(HERE, ".."), capture_output=True, text=True, timeout=900)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:  # noqa: BLE001
        return {}


_HV = _hanh_vi()


def _hv(ten, k="error"):
    return (_HV.get(ten) or {}).get(k)


check("3 /analyze bat MesAuthError tu MES 401/403/601 (%d ca)" % len(_HV), len(_HV) >= 10)
# B111 (luat B1): ca "_svc" (khong gui token nguoi hoi) truoc day chay che do dich vu -> MES loi = mes_unauthorized;
# nay khong token = can dang nhap MES TRUOC moi luot MES (0 luot MES) -> mes_login_required.
check("3 nhanh phan biet co / khong token nguoi hoi (403: %s / %s; 601 token: %s / %s)"
      % (_hv("q403_user_vi"), _hv("q403_svc_vi"), _hv("tok601_user_vi"), _hv("tok601_svc_vi")),
      _hv("q403_user_vi") == "no_permission" and _hv("q403_svc_vi") == "mes_login_required"
      and _hv("tok601_user_vi") == "no_permission" and _hv("tok601_svc_vi") == "mes_login_required")
# 3b. 601 unauthorized_missing_feature_code la LOI CAU HINH cua Sun (docs/api-mes-da-cung-cap.md dong 15), khong
#     phai quyen nguoi dung: khi co mesToken, app khong duoc tra no_permission "Tai khoan cua ban khong co quyen".
check("3b nhanh MesAuthError xu ly rieng detail missing_feature_code (khong do loi cho quyen nguoi dung)",
      _hv("cfg_user_vi") == "mes_unauthorized"
      and "Tài khoản của bạn không có quyền" not in (_hv("cfg_user_vi", "chat_text") or ""))

# 4. phan trang dut giua chung
out, snap, warns, fm = run({1: 500}, auth={"mes_token": "U"}, total_pages=3)
check("4a trang 2/3 bi 500 -> giu trang 1 (duoc %r)" % (out if not isinstance(out, list) else len(out)),
      isinstance(out, list) and len(out) == 1)
check("4a ... va canh bao hien cho nguoi dung (%r)" % warns[:1],
      bool(warns) and "chưa đầy đủ" in warns[0] and "1 / 3" in warns[0])
out, snap, warns, fm = run({1: 404}, auth={"mes_token": "U"}, total_pages=3)
check("4b trang 2 bi 404 -> danh dau cat (%s)" % snap.get("truncated"), bool(snap.get("truncated")))
out, snap, warns, fm = run({1: "conn"}, auth={"mes_token": "U"}, total_pages=3)
check("4c trang 2 dut mang -> TransportError, khong tra [] (duoc %s)" % type(out).__name__,
      isinstance(out, httpx.TransportError))
out, snap, warns, fm = run({2: 403}, auth={"mes_token": "U"}, total_pages=3)
check("4d trang 3 bi 403 -> MesAuthError (duoc %s)" % type(out).__name__, isinstance(out, MesAuthError))
# 4e. vua bi gioi han MES_MAX_PAGES vua dut giua chung: canh bao phai noi so trang THAT da doc (2), khong phai 5
out, snap, warns, fm = run({2: 500}, auth={"mes_token": "U"}, total_pages=100, env={"MES_MAX_PAGES": "5"})
check("4e cap 5/100 + trang 3 loi -> canh bao noi doc 2 trang (duoc %r)" % warns[:1],
      bool(warns) and re.search(r"đọc 2\b", warns[0]) is not None)
# 4f. trang 2 tra 200 nhung than khong phai JSON (gateway tra HTML) -> khong duoc mat ca trang 1 thanh [] im lang
out, snap, warns, fm = run({1: "badjson"}, auth={"mes_token": "U"}, total_pages=3)
check("4f trang 2 HTML -> khong tra [] im lang (duoc %r, canh bao %r)"
      % (out if not isinstance(out, list) else len(out), warns[:1]),
      not (isinstance(out, list) and not out and not warns))
# Vong 3: giu dung trang 1 + canh bao noi ly do that
check("4f ... giu 1 dong cua trang 1 (duoc %r)" % (out if not isinstance(out, list) else len(out)),
      isinstance(out, list) and len(out) == 1)
check("4f ... canh bao 'không đọc được', 1 / 3 trang (%r)" % warns[:1],
      bool(warns) and "không đọc được" in warns[0] and "1 / 3" in warns[0])
# 4e ly do: dut giua chung, khong phai "qua nhieu trang"
out, snap, warns, fm = run({2: 500}, auth={"mes_token": "U"}, total_pages=100, env={"MES_MAX_PAGES": "5"})
check("4e ... ly do 'MES lỗi giữa chừng', khong noi 'quá nhiều trang' (%r)" % warns[:1],
      bool(warns) and "MES lỗi giữa chừng" in warns[0] and "quá nhiều trang" not in warns[0])
check("4e ... chi mot muc truncated cho url (%s)" % snap.get("truncated"), len(snap.get("truncated") or []) == 1)
# cham tran ma khong dut -> giu canh bao cu "quá nhiều trang"
out, snap, warns, fm = run({}, auth={"mes_token": "U"}, total_pages=100, env={"MES_MAX_PAGES": "5"})
check("4g cham tran 5/100 khong dut -> 'quá nhiều trang', đọc 5 / 100 (%r)" % warns[:1],
      bool(warns) and "quá nhiều trang" in warns[0] and "5 / 100" in warns[0])

# 2c/3b app: 601 missing_feature_code -> mes_unauthorized + thong bao loi cau hinh, bat ke co token
check("3b nhanh FeatureCode tra mes_unauthorized truoc khi xet token nguoi hoi (co token: %s, %s)"
      % (_hv("cfg_user_vi"), _hv("cfg_user_vi", "error_code")),
      _hv("cfg_user_vi") == "mes_unauthorized" and _hv("cfg_user_vi", "error_code") == ["mes_unauthorized"]
      and _hv("cfg_svc_vi") == "mes_login_required")  # B111: khong token -> can dang nhap, khong toi MES
check("3b thong bao vi/en noi ro loi cau hinh FeatureCode",
      "cấu hình FeatureCode" in (_hv("cfg_user_vi", "chat_text") or "")
      and "FeatureCode configuration" in (_hv("cfg_user_en", "chat_text") or ""))

# 5. cho con tu ghep header Authorization cho MES ma khong qua mes_token.bearer
#    /files/mes: X-Mes-Token "Bearer xyz" (FE gui y nhu context.mesToken) -> "Bearer Bearer xyz"
_m = re.search(r"token = \(x_mes_token or \"\"\)\.strip\(\)", _APP)
check("5 app /files/mes lam sach X-Mes-Token qua mes_token (khong 'Bearer Bearer')", _m is None)

if KNOWN:
    print("Loi da biet (khong tinh): %d" % len(KNOWN))
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
