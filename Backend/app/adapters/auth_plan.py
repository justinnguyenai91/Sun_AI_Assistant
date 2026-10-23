"""B62x/B62y: mot cua lay token MES cua nguoi hoi tu plan cho moi adapter (luat: mes_token.chon_token + clean).

Truoc day moi adapter tu doc plan["auth"] mot kieu -> auth la chuoi/list/so, hoac token la so/dict/surrogate le, lam
van AttributeError / UnicodeEncodeError ca cau tra loi (goi noi bo / thu nghiem). Ham o day thuan, chi stdlib, KHONG
BAO GIO nem loi, va khong ghi log gia tri token."""
import contextlib
import contextvars
import hashlib
import logging
from typing import Any, Callable, Iterator, NamedTuple, Optional, Tuple

logger = logging.getLogger(__name__)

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
# truy vet chay bang token DICH VU). Moi cua vao yeu cau (app._analyze_chinh, Planner.execute) khai qua MOT helper
# nguoi_hoi(context), truoc moi giai doan; moi luot MES
# (chinh + phu) di qua token_nguoi_hoi - cua chung cua moi adapter - va xuong day khi plan khong tu mang token. Nhờ vậy
# KHONG con cho nao phai nho chep plan["auth"] sang plan con. ContextVar: yeu cau song song khong lan, tac vu con
# (asyncio.create_task) thua huong ban chup luc tao.
#
# BAI 54 v3: BA trang thai, khong trang thai nao lui im lang sang trang thai khac. Vong 2 dung None cho ca "chua gan" lan
# "nguoi hoi khong gui token" -> duong goi thang Planner.execute (khong qua _analyze_chinh) chay bang token DICH VU va
# token hong khong con TokenHong (5 bo hoi quy). Nay:
#   - None (mac dinh)          = CHUA KHAI: chua cua vao nao khai nguoi hoi -> token_nguoi_hoi nem ChuaKhaiNguoiHoi;
#   - _Khai(nguon="yeu_cau")   = khai tu context cua yeu cau (nguoi_hoi): token / khong token (che do dich vu cua FE
#                                chua dang nhap) / hong (moi luot MES -> TokenHong);
#   - _Khai(nguon="dich_vu:x") = CHU DONG chay bang quyen dich vu (dich_vu): job nen, eval, cong cu.
_NGUOI_HOI: contextvars.ContextVar = contextvars.ContextVar("sun_auth_nguoi_hoi", default=None)


class _Khai(NamedTuple):
    token: Optional[str]  # token tran da lam sach; None = khong co token nguoi hoi (dung token dich vu)
    hong: bool            # co gui token ma hong -> moi luot MES nem TokenHong
    nguon: str            # "yeu_cau" | "dich_vu:<ly do>"


class ChuaKhaiNguoiHoi(RuntimeError):
    """Luot MES chay khi chua cua vao nao khai nguoi hoi (nguoi_hoi / dich_vu). Loi cua MA (cua vao thieu khai bao),
    khong phai loi quyen: khong ke thua MesAuthError de khong bi doi thanh no_permission va giau mat."""

    def __init__(self) -> None:
        super().__init__("chua khai nguoi hoi: boc cua vao bang auth_plan.nguoi_hoi(context) "
                         "hoac auth_plan.dich_vu(ly_do)")


def gan_nguoi_hoi(context: Any) -> Optional[contextvars.Token]:
    """Khai nguoi hoi tu context cua yeu cau (token da lam sach, khong 'Bearer '); tra Token cho ha_nguoi_hoi.

    Da khai (cua vao ngoai, vd _analyze_chinh roi Planner.execute) -> KHONG doi gi, tra None: cua ngoai la cua cua
    yeu cau, cua trong khong duoc thay token (ke ca context da bot khoa token). Khong co token / context khong phai dict
    -> khai "khong token" (che do dich vu cua yeu cau). Token HONG -> khai hong: moi luot MES nem TokenHong o
    token_nguoi_hoi (MOT cho cho moi cua).

    Long trong dich_vu (job nen goi Planner.execute): context khong token -> giu dich vu; context CO token (ke ca
    hong) -> ValueError, doi xung voi dich_vu long trong yeu cau: token nguoi hoi khong bao gio bi bo im lang de chay
    bang quyen cua Sun."""
    from app.adapters import mes_token
    try:
        tok, hong = mes_token.pick_user_token(context), False
    except mes_token.TokenHong:
        tok, hong = None, True
    cur = _NGUOI_HOI.get()
    if cur is not None:
        if cur.nguon != "yeu_cau" and (tok is not None or hong):
            raise ValueError("nguoi_hoi co token long trong %s" % cur.nguon)
        return None
    return _NGUOI_HOI.set(_Khai(tok, hong, "yeu_cau"))


def ha_nguoi_hoi(token: Optional[contextvars.Token]) -> None:
    if token is not None:
        _NGUOI_HOI.reset(token)


@contextlib.contextmanager
def nguoi_hoi(context: Any) -> Iterator[None]:
    """MOT helper vao/ra cho moi cua vao yeu cau (app._analyze_chinh, Planner.execute): khai tu context, ha trong
    finally. Long nhau idempotent (xem gan_nguoi_hoi)."""
    t = gan_nguoi_hoi(context)
    try:
        yield
    finally:
        ha_nguoi_hoi(t)


@contextlib.contextmanager
def dich_vu(ly_do: str) -> Iterator[None]:
    """Chu dong chay bang token DICH VU (job nen, eval, cong cu): phai khai, khong con la duong lui khi thieu ngu canh.
    Trong mot yeu cau da khai nguoi hoi -> ValueError: khong cho nao duoc doi quyen nguoi hoi sang quyen cua Sun."""
    if not (isinstance(ly_do, str) and ly_do.strip()):
        raise ValueError("dich_vu can ly do")
    cur = _NGUOI_HOI.get()
    if cur is not None and cur.nguon == "yeu_cau":
        raise ValueError("dich_vu long trong yeu cau cua nguoi hoi")
    t = _NGUOI_HOI.set(_Khai(None, False, "dich_vu:" + ly_do.strip()))
    try:
        yield
    finally:
        _NGUOI_HOI.reset(t)


def token_nguoi_hoi(plan: Any) -> Optional[str]:
    """B62y: MOT luat token nguoi hoi cho MOI cua (4 execute, dem_serial, hoi_sau, tra_kho, truy_vet).

    Luat = mes_token.chon_token (cung luat context /analyze, pick_user_token), lam sach = mes_token.clean:
      - ung vien None / "" / chi khoang trang = khong gui, xet ung vien sau;
      - ung vien sach duoc (bo mep, bo "Bearer " lap, ASCII in duoc) -> token tran, THANG ung vien hong dung truoc
        ({"mes_token": "Bearer ", "token": TA} -> TA, nhu FE cu gui mesToken rac + mes_token that);
      - co >= 1 ung vien gui ma khong cai nao sach (so, dict, 0, False, "Bearer " tron, ky tu dieu khien...) ->
        TokenHong (B62: khong bao gio xuong token dich vu);
      - khong gui gi -> theo nguoi hoi da KHAI (BAI 54 v3): token / None (token dich vu) / TokenHong;
      - CHUA KHAI -> ChuaKhaiNguoiHoi TRUOC moi luat tren, ke ca plan co token (khong bao gio lui im lang ve token
        dich vu; ban chep token trong plan khong thay duoc cua vao da khai).
    Tra token TRAN (khong "Bearer "): mes_token.bearer ghep lai khi goi MES."""
    from app.adapters import mes_token
    k = _NGUOI_HOI.get()
    if k is None:
        # Kiem TRUOC token cua plan: plan mang token (plan builder chep tu context) khong thay duoc cua vao da khai
        # -> cua vao quen khai van chay "dung" nho ban chep, loi giau toi luot khong token (test_dw_reader_b10f (e)).
        logger.error("[MES] luot MES khi chua khai nguoi hoi -> tu choi, khong goi MES")
        raise ChuaKhaiNguoiHoi()
    tok = mes_token.chon_token(_ung_vien(plan))
    if tok is not None:
        return tok  # plan co token (ke ca hong -> da nem) thang ngu canh
    if k.hong:
        raise mes_token.TokenHong()
    return k.token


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
