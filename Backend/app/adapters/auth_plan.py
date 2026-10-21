"""B62x: mot cua lay token MES cua nguoi hoi tu plan cho moi adapter.

Truoc day moi adapter tu doc plan["auth"] mot kieu -> auth la chuoi/list/so, hoac token la so/dict/surrogate le, lam
van AttributeError / UnicodeEncodeError ca cau tra loi (goi noi bo / thu nghiem). Ham o day thuan, chi stdlib, KHONG
BAO GIO nem loi, va khong ghi log gia tri token."""
import hashlib
from typing import Any, Callable, Optional, Tuple

_KHOA = ("mes_token", "token")  # dung thu tu cu: mes_token rong / hong -> token


def _hop_le(v: Any) -> Optional[str]:
    """Chuoi token da bo khoang trang hai dau, hoac None (khong phai str, rong, co ky tu dieu khien Cc / surrogate le).
    Giu NGUYEN phan con lai (ke ca tien to "Bearer " — mes_token.bearer lo)."""
    if not isinstance(v, str):
        return None
    s = v.strip()
    if not s:
        return None
    for c in s:
        o = ord(c)
        if o < 32 or 127 <= o < 160 or 0xD800 <= o <= 0xDFFF:
            return None
    return s


def token_tu_plan(plan: Any, sach: Optional[Callable[[str], Any]] = None) -> Optional[str]:
    """Token nguoi hoi trong plan["auth"] (mes_token, roi token), hoac None.

    sach (tuy chon, vd mes_token.clean): ham lam sach thay luat rieng cho tung ung vien chuoi, xet TRUOC ung vien sau
    — giu dung hanh vi cu cua cac adapter `clean(mes_token) or clean(token)` (mes_token chi co "Bearer " -> lay token;
    "bearer\tX" -> "X"). Ket qua cua sach van phai qua luat rieng (khong dieu khien / surrogate)."""
    try:
        if not isinstance(plan, dict):
            return None
        auth = plan.get("auth")
        if not isinstance(auth, dict):
            return None
        for k in _KHOA:
            v = auth.get(k)
            if sach is not None:
                v = _hop_le(sach(v)) if isinstance(v, str) else None
            else:
                v = _hop_le(v)
            if v:
                return v
        return None
    except Exception:  # noqa: BLE001 — dict con co get la / sach nem: coi nhu khong co token
        return None


def co_token_hong(plan: Any, sach: Optional[Callable[[str], Any]] = None) -> bool:
    """True khi plan["auth"] CO gui token (khac rong) ma khong co gia tri hop le nao (so, dict, ky tu dieu khien...).

    B62 (chu SP 19/10): token hong phai bi tu choi (TokenHong), KHONG duoc xuong token dich vu. token_tu_plan tra None
    cho ca "khong gui" lan "gui hong" -> adapter dat _REQ_TOKEN goi ham nay de phan biet. Gia tri falsy (None, "",
    0, {}) va chuoi chi khoang trang = khong gui (nhu `mes_token or token` cu). Khong nem loi.
    sach (vd mes_token.clean): ung vien chi hop le khi qua sach — dung cung luat voi token_tu_plan(plan, sach)
    ("Bearer " tron, ky tu vo hinh -> hong). auth khong phai dict = khong gui (test_b62_token_gia muc 2, giu)."""
    try:
        if not isinstance(plan, dict):
            return False
        auth = plan.get("auth")
        if not isinstance(auth, dict):
            return False
        hong = False
        for k in _KHOA:
            v = auth.get(k)
            if not v or (isinstance(v, str) and not v.strip()):
                continue
            if _hop_le(v) if sach is None else (isinstance(v, str) and _hop_le(sach(v))):
                return False
            hong = True
        return hong
    except Exception:  # noqa: BLE001
        return False


def token_va_hong(plan: Any, sach: Optional[Callable[[str], Any]] = None) -> Tuple[Optional[str], bool]:
    """(token cho _REQ_TOKEN, co gui token ma hong). Token theo luat token_tu_plan (giu nguyen "Bearer x"); khong co thi
    thu lai voi sach (vd "bearer\tX" ma mes_token.clean nhan). Hong=True -> adapter phai tu choi (TokenHong), khong
    duoc xuong token dich vu (B62). Khong nem loi."""
    tok = token_tu_plan(plan)
    if tok is None and sach is not None:
        tok = token_tu_plan(plan, sach)
    return tok, tok is None and co_token_hong(plan)


def khoa_token(token: Any) -> str:
    """Khoa cache theo token: 12 ky tu dau sha256 cua token hop le (da strip), "-" neu khong hop le / None."""
    try:
        s = _hop_le(token)
        return hashlib.sha256(s.encode("utf-8")).hexdigest()[:12] if s else "-"
    except Exception:  # noqa: BLE001
        return "-"
