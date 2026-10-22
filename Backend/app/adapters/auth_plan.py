"""B62x/B62y: mot cua lay token MES cua nguoi hoi tu plan cho moi adapter (luat: mes_token.chon_token + clean).

Truoc day moi adapter tu doc plan["auth"] mot kieu -> auth la chuoi/list/so, hoac token la so/dict/surrogate le, lam
van AttributeError / UnicodeEncodeError ca cau tra loi (goi noi bo / thu nghiem). Ham o day thuan, chi stdlib, KHONG
BAO GIO nem loi, va khong ghi log gia tri token."""
import hashlib
from typing import Any, Callable, Optional, Tuple

_KHOA = ("mes_token", "token")  # dung thu tu cu: mes_token rong / hong -> token


def _ung_vien(plan: Any) -> list:
    """Gia tri token nguoi hoi trong plan["auth"] theo _KHOA; plan / auth khong phai dict = khong gui (test_b62_token_gia
    muc 2). Khong nem loi."""
    try:
        if not isinstance(plan, dict):
            return []
        auth = plan.get("auth")
        if not isinstance(auth, dict):
            return []
        return [auth.get(k) for k in _KHOA]
    except Exception:  # noqa: BLE001 — dict con co get la: coi nhu khong gui
        return []


def token_nguoi_hoi(plan: Any) -> Optional[str]:
    """B62y: MOT luat token nguoi hoi cho MOI cua (4 execute, dem_serial, hoi_sau, tra_kho, truy_vet).

    Luat = mes_token.chon_token (cung luat context /analyze, pick_user_token), lam sach = mes_token.clean:
      - ung vien None / "" / chi khoang trang = khong gui, xet ung vien sau;
      - ung vien sach duoc (bo mep, bo "Bearer " lap, ASCII in duoc) -> token tran, THANG ung vien hong dung truoc
        ({"mes_token": "Bearer ", "token": TA} -> TA, nhu FE cu gui mesToken rac + mes_token that);
      - co >= 1 ung vien gui ma khong cai nao sach (so, dict, 0, False, "Bearer " tron, ky tu dieu khien...) ->
        TokenHong (B62: khong bao gio xuong token dich vu);
      - khong gui gi -> None.
    Tra token TRAN (khong "Bearer "): mes_token.bearer ghep lai khi goi MES."""
    from app.adapters import mes_token
    return mes_token.chon_token(_ung_vien(plan))


def token_va_hong(plan: Any, sach: Optional[Callable[[str], Any]] = None) -> Tuple[Optional[str], bool]:
    """(token, co gui token ma hong) theo token_nguoi_hoi, khong nem loi. `sach` giu chu ky cu, KHONG dung: luat lam
    sach chi con mes_token.clean (B62y)."""
    from app.adapters import mes_token
    try:
        return token_nguoi_hoi(plan), False
    except mes_token.TokenHong:
        return None, True


def token_tu_plan(plan: Any, sach: Optional[Callable[[str], Any]] = None) -> Optional[str]:
    """Token theo token_nguoi_hoi; hong -> None (khong nem). Xem token_va_hong ve `sach`."""
    return token_va_hong(plan)[0]


def co_token_hong(plan: Any, sach: Optional[Callable[[str], Any]] = None) -> bool:
    """True khi plan co gui token ma hong theo token_nguoi_hoi. Xem token_va_hong ve `sach`."""
    return token_va_hong(plan)[1]


def khoa_token(token: Any) -> str:
    """Khoa cache theo token: 12 ky tu dau sha256 cua token hop le (da strip), "-" neu khong hop le / None."""
    try:
        from app.adapters import mes_token
        s = mes_token.clean(token)  # B62y: cung luat lam sach voi token_nguoi_hoi
        return hashlib.sha256(s.encode("utf-8")).hexdigest()[:12] if s else "-"
    except Exception:  # noqa: BLE001
        return "-"
