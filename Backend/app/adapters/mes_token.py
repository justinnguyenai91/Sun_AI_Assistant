# -*- coding: utf-8 -*-
"""Token MES cua nguoi hoi: MOT cho duy nhat chon va lam sach token (B10f vong 2).

Truoc day planner (duong schema), semantic_resolver (duong regex), app._mes_user_token va tung adapter moi noi
tu doc context / tu ghep "Bearer ..." theo cach rieng -> cung mot request ma hai duong mang token khac nhau
(mesToken="   " + mes_token=that: duong regex mat token), va "Bearer xyz" thanh "Bearer Bearer xyz".
Moi noi phai di qua day.
"""
import logging
import os
import re
from typing import Any, Optional

from app.adapters.errors import MesAuthError

logger = logging.getLogger(__name__)

# Thu tu uu tien. Khoa `token` tron KHONG nam o day: frontend khong gui (docs/huong-dan-FE-tich-hop-Sun.md chi
# co context.mesToken), va resolver / app chua bao gio coi no la token nguoi dung.
# HOTFIX 26/10: FE MES Production gui `messToken` (thua chu s) -> nhan them de tuong thich; tai lieu FE van ghi mesToken.
# MOT nguon cho moi noi doc ten khoa token nguoi hoi (pick_user_token, chong_gui_dup, app._request_secrets): so theo
# ten CHUAN HOA (chuan_khoa: ha thuong, bo - _ va khoang trang), nen MessToken / mess-token / mes-token cung duoc nhan.
USER_TOKEN_KEYS = ("mesToken", "mes_token", "externalApiToken", "external_api_token", "externalApiBearer") + (
    "messToken", "mess_token")  # bien the chinh ta cua FE: dung SAU cac khoa chuan


def chuan_khoa(k: Any) -> str:
    """Ten khoa chuan hoa: ha chu thuong, bo '-', '_' va khoang trang (mesToken, mes_token, Mes-Token cung mot dang)."""
    return re.sub(r"[-_\s]", "", str(k)).lower()


_USER_KEYS_CHUAN = frozenset(chuan_khoa(k) for k in USER_TOKEN_KEYS)


def gia_tri_token_ctx(ctx: Any) -> list:
    """Gia tri token nguoi hoi trong context theo thu tu uu tien USER_TOKEN_KEYS (ten dung truoc), roi cac bien the
    chuan hoa (MessToken, mes-token...) theo vi tri cua khoa chuan hoa tuong ung. Khong phai dict -> []."""
    if not isinstance(ctx, dict):
        return []
    out = [ctx.get(k) for k in USER_TOKEN_KEYS]
    thu = sorted((k for k in ctx if k not in USER_TOKEN_KEYS and chuan_khoa(k) in _USER_KEYS_CHUAN),
                 key=lambda k: [chuan_khoa(x) for x in USER_TOKEN_KEYS].index(chuan_khoa(k)))
    return out + [ctx[k] for k in thu]


def la_khoa_token_nguoi_hoi(k: Any) -> bool:
    """Ten khoa (bat ky bien the viet) la khoa token nguoi hoi trong USER_TOKEN_KEYS (khong gom 'token' tron)."""
    return chuan_khoa(k) in _USER_KEYS_CHUAN

# (\s+|$): "Bearer   " sau strip con "Bearer" -> phai thanh rong, khong duoc gui "Bearer Bearer"
_BEARER_RE = re.compile(r"^bearer(\s+|$)", re.IGNORECASE)

# Cat o dau/cuoi: MOI khoang trang Unicode (dung tap str.strip(): ASCII, NBSP, NEL U+0085, U+2028/2029, U+3000 cua
# bo go CJK...) + ky tu vo hinh hay dinh khi dan tu clipboard (zero-width, word joiner, BOM — str.strip() khong cat).
# B62y: MOT luat mep cho moi cua (truoc day auth_plan dung str.strip() con day khong cat NEL/U+2028/U+3000 -> cung mot
# token, 4 execute coi la tot ma _fetch_all / dem_serial ra TokenHong). Chon luat RONG: token that chi gom ASCII in
# duoc (clean kiem 33..126), nen cat khoang trang / vo hinh o mep khong bao gio lam doi mot token dung; con giu lai
# thi token dan kem U+3000 bi tu choi oan.
_EDGE = "".join(chr(i) for i in range(0x3001) if chr(i).isspace()) + "\u200b\u200c\u200d\u2060\ufeff"


def clean(value: Any) -> Optional[str]:
    """Chuoi token tran (khong tien to "Bearer ", khong khoang trang dau-cuoi) hoac None.

    Khong phai chuoi (so, dict...) -> None: str(12345) khong phai token ma la du lieu hong tu client."""
    if not isinstance(value, str):
        return None
    s = value.strip(_EDGE)
    # B62: FE ghep hai lan ("Bearer Bearer xyz") -> bo het tien to lap, khong de khoang trang giua bien token thanh hong
    while True:
        s2 = _BEARER_RE.sub("", s, count=1).strip(_EDGE)
        if s2 == s:
            break
        s = s2
    if not s or s.lower() in _CHU_RONG:  # B111: "Bearer null" khong phai token -> khong goi MES voi "Bearer null"
        return None
    # B10f vong 3: header HTTP chi nhan ASCII. Token co ky tu la o GIUA (vo hinh / unicode / khoang trang) -> httpx
    # nem UnicodeEncodeError va adapter nuot thanh "khong co du lieu". Coi la khong co token (ghi log, khong ghi token).
    if not all(33 <= ord(c) <= 126 for c in s):
        logger.warning("[MES] token co ky tu khong phai ASCII in duoc (dai %d) -> bo qua", len(s))
        return None
    return s


class TokenHong(MesAuthError):
    """B62 (H72=b, chu SP 19/10): co gui token MES nhung gia tri hong -> tu choi (no_permission / 403).

    Truoc day token hong bi coi nhu "khong co token" -> Sun goi MES bang token DICH VU: nguoi gui token rac duoc
    xem du lieu bang quyen cua Sun. Con MesAuthError de moi cho dang bat loi quyen MES cung bat duoc loi nay."""

    def __init__(self, noi: str = "token"):
        super().__init__(noi, "token_hong")


_CHU_RONG = frozenset({"null", "undefined"})


def rong(value: Any) -> bool:
    """Khong gui token: None / chuoi rong / chi khoang trang / chu "null" "undefined" (FE ghep bien JS chua co gia tri).
    B111 (luat B1): khong gui token = luot KHONG co quyen MES (can dang nhap), khong con "che do dich vu".

    Chi ky tu vo hinh (zero-width, BOM) KHONG tinh la rong: str.strip() khong cat chung -> coi la token hong."""
    return value is None or (isinstance(value, str) and (not value.strip() or value.strip().lower() in _CHU_RONG))


def chon_token(values: Any) -> Optional[str]:
    """Token sach dau tien trong cac gia tri ung vien cua NGUOI DUNG. Gia tri hop le thang gia tri hong (FE cu gui
    mesToken rac + mes_token that van chay). Khong co cai hop le ma co >=1 cai hong -> TokenHong. Tat ca rong -> None."""
    hong = False
    for v in values:
        if rong(v):
            continue
        t = clean(v)
        if t:
            return t
        hong = True
    if hong:
        raise TokenHong()
    return None


def pick_user_token(ctx: Any) -> Optional[str]:
    """Token nguoi hoi tu context cua /analyze theo USER_TOKEN_KEYS (xem chon_token). Nem TokenHong khi co khoa ma hong."""
    if not isinstance(ctx, dict):
        return None
    return chon_token(gia_tri_token_ctx(ctx))


_DV_DA_LOG: set = set()


def dich_vu_token(ten_adapter: str, raw: Any) -> str:
    """Token DICH VU (env) cho adapter. Khong rong ma hong (khong phai ASCII in duoc...) -> "" + log loi 1 lan/adapter.

    Neu giu nguyen, bearer() nem TokenHong khi chi token dich vu hong -> nguoi dung bi bao "token cua ban hong" sai
    (B62b). Loi cau hinh la loi cua van hanh: ghi log (dai, khong ghi gia tri), goi MES khong token."""
    if rong(raw):
        return raw if isinstance(raw, str) else ""
    if clean(raw):
        return raw
    if ten_adapter not in _DV_DA_LOG:
        _DV_DA_LOG.add(ten_adapter)
        logger.error("[CAU HINH] token dich vu %s hong (dai %d, khong phai ASCII in duoc) -> goi MES khong token",
                     ten_adapter, len(raw) if isinstance(raw, str) else 0)
    return ""


def bearer(*candidates: Any) -> str:
    """Gia tri header Authorization tu ung vien dau tien dung duoc (token tham so / token request / token dich vu).

    Lam sach ca o day vi token dich vu (env) va token goi noi bo khong di qua pick_user_token. Ung vien rong -> xuong
    ung vien sau; ung vien CO gia tri ma hong -> TokenHong, khong bao gio xuong token dich vu dung sau no (B62)."""
    for c in candidates:
        if rong(c):
            continue
        t = clean(c)
        if t:
            return "Bearer " + t
        raise TokenHong()
    return "Bearer "


# ---------------------------------------------------------------------------
# B54s: response /analyze va ban luu DB khong duoc mang bi mat.
# Truoc day decision.auth.mes_token echo nguyen token nguoi hoi ra body -> ai xem devtools, anh chup ho tro,
# log reverse-proxy, bang messages.execution_plan deu thay. Loc o MOT cho, theo ca ten khoa lan gia tri.
# ---------------------------------------------------------------------------
# Ten khoa so sau khi ha chu thuong va bo "-"/"_" (mesToken, mes_token, X-Mes-Token cung mot dang).
# "auth" KHONG nam day: khoi file dung "auth": "bearer" (chuoi goi y cach tai) — chi bo khi gia tri la dict.
_SECRET_KEYS = frozenset({
    "token", "mestoken", "messtoken", "accesstoken", "refreshtoken", "idtoken", "bearer",
    "authorization", "xmestoken", "cookie", "setcookie",
    "apikey", "apikeys", "xapikey", "groqapikey", "groqapikeys",
    "externalapitoken", "externalapibearer", "oeeapitoken", "mesapitoken",
    "password", "passwd", "secret", "clientsecret",
})
# Bi mat nam trong chuoi (loi httpx kem URL, ghi chu): token trong query/fragment, header Bearer, khoa Groq/OpenAI/
# GitHub, JWT. Gia tri thay = "***" de con biet la co bi mat bi che (khong xoa im lang).
_QUERY_SECRET_RE = re.compile(
    r"([?&#;](?:token|access_token|mestoken|mes_token|api_key|apikey|key|auth|password)=)[^&#\s\"'<>]+",
    re.IGNORECASE)
_BEARER_TXT_RE = re.compile(r"(\bbearer\s+)[A-Za-z0-9._~+/=\-]{6,}", re.IGNORECASE)
_KEY_TXT_RE = re.compile(r"\b(?:gsk_|sk-|ghp_|github_pat_)[A-Za-z0-9_\-]{12,}")
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_\-]{6,}\.[A-Za-z0-9_\-]{6,}\.[A-Za-z0-9_\-]{6,}")
MASK = "***"
# Gia tri ngan hon nguong nay khong thay theo gia tri: "abc" co the la ma line / chu that trong cau tra loi.
_MIN_SECRET_LEN = 8


_norm_key = chuan_khoa  # ten cu giu cho cho da import


def la_khoa_bi_mat(k: Any) -> bool:
    """Khoa ten bi mat: ten chuan hoa nam trong _SECRET_KEYS (tap DONG).
    KHONG che theo 'chua token': scrub_secrets chay ca tren body/params gui MES (mes_gateway), khoa du lieu nhu
    tokenCount phai giu (BAI 53 tester B2, dot bien M6). Ten FE moi -> them vao USER_TOKEN_KEYS + _SECRET_KEYS."""
    return chuan_khoa(k) in _SECRET_KEYS


DICH_VU_TOKEN_ENV = ("EXTERNAL_API_TOKEN", "OEE_API_TOKEN", "MES_API_TOKEN")
"""BAI 55: ten env cua token DICH VU (Sun goi MES) — MOT cho; bo che bi mat (gateway, app._request_secrets) doc tu day."""


def bi_mat_luot(headers: Any = None) -> list:
    """BAI 55: gia tri bi mat cua MOT luot goi MES: token trong header bi mat cua chinh luot (Authorization = token
    nguoi hoi khi co, B62 khong bao gio xuong token dich vu; hoac token dich vu) + moi token dich vu trong env.
    Gateway che theo gia tri nay trong body / tham so: token nam duoi khoa la (khong co trong _SECRET_KEYS) hoac
    lap lai trong chuoi khong co dang Bearer/JWT van bi che. Doc env tai cho, khong giu lai."""
    cands: list = []
    if isinstance(headers, dict):
        for k, v in headers.items():
            if _norm_key(k) in _SECRET_KEYS:
                cands.append(v)  # secret_values -> clean bo tien to "Bearer "
    cands += [os.getenv(n) for n in DICH_VU_TOKEN_ENV]
    return secret_values(*cands)


def secret_values(*candidates: Any) -> list:
    """Danh sach gia tri bi mat (da lam sach, du dai) de che theo gia tri. Bo trung, dai truoc ngan sau
    (token A la chuoi con cua token B thi phai thay B truoc, khong de lai duoi cua B)."""
    out: set = set()
    for c in candidates:
        if not isinstance(c, str):
            continue
        for v in (clean(c), c.strip(_EDGE)):
            if isinstance(v, str) and len(v) >= _MIN_SECRET_LEN:
                out.add(v)
    return sorted(out, key=len, reverse=True)


def _scrub_str(s: str, secrets: list) -> str:
    for v in secrets:
        if v in s:
            s = s.replace(v, MASK)
    # Loc nhanh: chi chay regex khi co dau hieu, vi bang ket qua co the toi hang nghin o chu.
    low = s.lower()
    if "=" in s:
        s = _QUERY_SECRET_RE.sub(lambda m: m.group(1) + MASK, s)
    if "bearer" in low:
        s = _BEARER_TXT_RE.sub(lambda m: m.group(1) + MASK, s)
    if "sk-" in s or "gsk_" in s or "ghp_" in s or "github_pat_" in s:
        s = _KEY_TXT_RE.sub(MASK, s)
    if "eyJ" in s:
        s = _JWT_RE.sub(MASK, s)
    return s


def scrub_secrets(obj: Any, secrets: Optional[list] = None, _depth: int = 0) -> Any:
    """Ban sao da che bi mat cua obj (dict/list/chuoi long nhau). Khong sua obj goc: payload con dung tiep o noi khac.

    - Khoa ten bi mat (xem _SECRET_KEYS) -> bo han khoa.
    - Khoa "auth" co gia tri dict (decision.auth = {mes_token, ...}) -> bo han; "auth": "bearer" giu nguyen.
    - Chuoi -> thay gia tri bi mat da biet + mau token trong URL/Bearer/khoa API/JWT bang "***"."""
    secrets = secrets or []
    if _depth > 40:  # cau truc vong / qua sau: khong de tran stack, tra rong con hon lo
        return None
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            nk = _norm_key(k)
            if nk in _SECRET_KEYS or (nk == "auth" and isinstance(v, dict)):
                continue
            out[k] = scrub_secrets(v, secrets, _depth + 1)
        return out
    if isinstance(obj, (list, tuple)):
        return [scrub_secrets(v, secrets, _depth + 1) for v in obj]
    if isinstance(obj, str):
        return _scrub_str(obj, secrets)
    return obj
