"""B62x/B62y: mot cua lay token MES cua nguoi hoi tu plan cho moi adapter (luat: mes_token.chon_token + clean).

Truoc day moi adapter tu doc plan["auth"] mot kieu -> auth la chuoi/list/so, hoac token la so/dict/surrogate le, lam
van AttributeError / UnicodeEncodeError ca cau tra loi (goi noi bo / thu nghiem). Ham o day thuan, chi stdlib, KHONG
BAO GIO nem loi, va khong ghi log gia tri token."""
import contextvars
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


# BAI 54: NGU CANH NGUOI HOI cua MOT yeu cau (auth cua ke hoach goc). Truoc day moi cho dung ke hoach con (ghep cot OEE,
# ghep line, buoc tinh KPI...) phai tu chep plan["auth"]; cho nao quen (Planner._attach_real_oee) thi luot MES phu chay
# bang token DICH VU = nguoi khong co quyen OEE van thay cot OEE. Nay Planner gan auth goc o day mot lan cho ca yeu cau
# (gan_nguoi_hoi); token_nguoi_hoi - cua chung cua moi adapter - xuong day khi ke hoach con khong mang token. ContextVar
# nen yeu cau song song khong lan, va tac vu con (asyncio.create_task) thua huong ban chup luc tao.
_NGUOI_HOI: contextvars.ContextVar = contextvars.ContextVar("sun_auth_nguoi_hoi", default=None)


def gan_nguoi_hoi(plan: Any) -> contextvars.Token:
    """Gan plan["auth"] (dict) lam ngu canh nguoi hoi cua yeu cau hien tai; tra Token de ha_nguoi_hoi. plan khong co
    auth dict -> ngu canh rong (khong ke thua gia tri cua yeu cau ngoai). Khong nem loi."""
    auth = plan.get("auth") if isinstance(plan, dict) else None
    return _NGUOI_HOI.set(auth if isinstance(auth, dict) else None)


def ha_nguoi_hoi(token: contextvars.Token) -> None:
    _NGUOI_HOI.reset(token)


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
    tok = mes_token.chon_token(_ung_vien(plan))
    if tok is None:
        # BAI 54: ke hoach nay khong mang token -> lay token nguoi hoi cua CA YEU CAU (neu co). Che do dich vu: ngu
        # canh rong -> None -> token dich vu nhu cu. Plan co token (ke ca hong) van thang ngu canh.
        tok = mes_token.chon_token(_ung_vien({"auth": _NGUOI_HOI.get()}))
    return tok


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
