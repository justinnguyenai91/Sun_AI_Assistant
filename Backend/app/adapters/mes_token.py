# -*- coding: utf-8 -*-
"""Token MES cua nguoi hoi: MOT cho duy nhat chon va lam sach token (B10f vong 2).

Truoc day planner (duong schema), semantic_resolver (duong regex), app._mes_user_token va tung adapter moi noi
tu doc context / tu ghep "Bearer ..." theo cach rieng -> cung mot request ma hai duong mang token khac nhau
(mesToken="   " + mes_token=that: duong regex mat token), va "Bearer xyz" thanh "Bearer Bearer xyz".
Moi noi phai di qua day.
"""
import re
from typing import Any, Optional

# Thu tu uu tien. Khoa `token` tron KHONG nam o day: frontend khong gui (docs/huong-dan-FE-tich-hop-Sun.md chi
# co context.mesToken), va resolver / app chua bao gio coi no la token nguoi dung.
USER_TOKEN_KEYS = ("mesToken", "mes_token", "externalApiToken", "external_api_token", "externalApiBearer")

# (\s+|$): "Bearer   " sau strip con "Bearer" -> phai thanh rong, khong duoc gui "Bearer Bearer"
_BEARER_RE = re.compile(r"^bearer(\s+|$)", re.IGNORECASE)


def clean(value: Any) -> Optional[str]:
    """Chuoi token tran (khong tien to "Bearer ", khong khoang trang dau-cuoi) hoac None.

    Khong phai chuoi (so, dict...) -> None: str(12345) khong phai token ma la du lieu hong tu client."""
    if not isinstance(value, str):
        return None
    s = value.strip()
    s = _BEARER_RE.sub("", s, count=1).strip()
    return s or None


def pick_user_token(ctx: Any) -> Optional[str]:
    """Token nguoi hoi tu context cua /analyze: khoa dau tien co gia tri dung duoc (bo qua rong / khong phai chuoi)."""
    if not isinstance(ctx, dict):
        return None
    for k in USER_TOKEN_KEYS:
        t = clean(ctx.get(k))
        if t:
            return t
    return None


def bearer(*candidates: Any) -> str:
    """Gia tri header Authorization tu ung vien dau tien dung duoc (token tham so / token request / token dich vu).

    Lam sach ca o day vi token dich vu (env) va token goi noi bo khong di qua pick_user_token."""
    for c in candidates:
        t = clean(c)
        if t:
            return "Bearer " + t
    return "Bearer "
