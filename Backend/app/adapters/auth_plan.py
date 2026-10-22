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


# BAI 54: NGU CANH NGUOI HOI cua MOT yeu cau /analyze. NGUON = context cua CHINH yeu cau (mesToken / mes_token...), chon
# bang mes_token.pick_user_token - cung ham voi app._analyze_impl; KHONG lay tu semantic / decision / execution plan
# (vong 1 lay tu execution_plan["auth"]: ke hoach "noop" cua decision_engine khong mang auth nen ngu canh rong, /report
# truy vet chay bang token DICH VU). Gan MOT lan o cua vao yeu cau (app._analyze_chinh), truoc moi giai doan; moi luot MES
# (chinh + phu) di qua token_nguoi_hoi - cua chung cua moi adapter - va xuong day khi plan khong tu mang token. Nhờ vậy
# KHONG con cho nao phai nho chep plan["auth"] sang plan con. ContextVar: yeu cau song song khong lan, tac vu con
# (asyncio.create_task) thua huong ban chup luc tao.
_NGUOI_HOI: contextvars.ContextVar = contextvars.ContextVar("sun_auth_nguoi_hoi", default=None)


def gan_nguoi_hoi(context: Any) -> contextvars.Token:
    """Gan token nguoi hoi (da lam sach, khong 'Bearer ') cua context yeu cau lam ngu canh; tra Token de ha_nguoi_hoi.
    Khong co token / context khong phai dict -> ngu canh rong (che do dich vu; khong ke thua yeu cau ngoai). Token
    HONG -> ngu canh rong: cua vao yeu cau (app._analyze_impl) da tu choi no_permission truoc moi luot MES, plan nao
    tu mang token hong van nem TokenHong o token_nguoi_hoi. Khong nem loi."""
    from app.adapters import mes_token
    try:
        tok = mes_token.pick_user_token(context)
    except mes_token.TokenHong:
        tok = None
    return _NGUOI_HOI.set(tok)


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
        tok = _NGUOI_HOI.get()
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
