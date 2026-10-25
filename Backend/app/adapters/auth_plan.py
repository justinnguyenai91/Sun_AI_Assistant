"""B62x/B62y/BAI 54: mot cua lay token MES cua nguoi hoi cho moi adapter. BAI 54 v4: nguon duy nhat = khai bao nguoi
hoi cua yeu cau (nguoi_hoi / dich_vu), header Authorization MES dung o MOT ham (authorization).

Truoc day moi adapter tu doc plan["auth"] mot kieu -> auth la chuoi/list/so, hoac token la so/dict/surrogate le, lam
van AttributeError / UnicodeEncodeError ca cau tra loi (goi noi bo / thu nghiem). Chi stdlib; loi chi la ChuaKhaiNguoiHoi /
TokenHong / ValueError (tron quyen), khong ghi log gia tri token.

BAI 54 v7 - CHOT va GIOI HAN (ghi ro, khong ngam):
  1. mes_gateway.request dong dau goi kiem_luot_mes(headers): chot CHINH, truoc cache / semaphore / mang.
  2. Chot tang mang (luoi an toan, _cai_chot_mang luc nap module): boc httpx.AsyncHTTPTransport / HTTPTransport va
     requests.adapters.HTTPAdapter.send bang kiem_luot_mang. Dich MES = (host chuan, cong) tu mes_cau_hinh (cung ham
     tach URL voi mes_api_adapter). Trong tien trinh phuc vu, luot toi dich MES hoac mang token dich vu phai khop khai.
  Gioi han cua chot tang mang (giu bang luat tinh MANG_OK cua tests/test_bai54_v7.py X3s, khong phai runtime):
     - socket tho / asyncio.open_connection (chi app/mes_tunnel.py: do TCP, khong gui HTTP / token);
     - lop con transport httpx ghi de handle_request khong goi lai lop goc, transport tu viet, thu vien mang khac;
     - goi MES bang IP thay cho ten da cau hinh (khong phan giai ten) - nhanh theo token dich vu van chan.
     - tien trinh phuc vu khong co duong MES nao ngoai khai bao: health-check MES bang httpx trong lifespan se bi chan.
  3. dang_phuc_vu(): khoa lifespan HOAC bo dem yeu cau dang chay -> dich_vu() / job MES thang bi chan, ke ca Context()
     rong. Context() rong + nguoi_hoi({}) = "nguoi hoi khong token" (luat san pham) -> chi luat tinh X7 (KHAI_OK) giu."""
import contextlib
import contextvars
import hashlib
import logging
import os
import threading
from typing import Any, Dict, Iterator, NamedTuple, Optional, Tuple

from app.adapters import mes_token as _mt

logger = logging.getLogger(__name__)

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


class _KhaiGoc(NamedTuple):
    token: Optional[str]  # token tran da lam sach; None = khong co token nguoi hoi (dung token dich vu)
    hong: bool            # co gui token ma hong -> moi luot MES nem TokenHong
    nguon: str            # "yeu_cau" | "dich_vu:<ly do>"


class _Khai(_KhaiGoc):
    """BAI 54 v7: khai bao + SO LOI cua chinh luot. Moi loi khai bao (TokenHong / TronNguoiHoi) nem ra trong luot duoc
    ghi vao `loi` cua CHINH doi tuong khai bao (tac vu con thua huong cung doi tuong) -> cua ra (app._analyze_chinh)
    doc lai: loi bi ma nao nuot (except Exception, duong doc nao cung vay) van thanh cau tra loi loi khai bao. Diem
    chan nam o DU LIEU cua luot, khong phu thuoc ma goi doc theo cach nao."""

    def __new__(cls, *a: Any, **k: Any) -> "_Khai":
        o = super().__new__(cls, *a, **k)
        o.loi = []
        o.da_tra_loi = False
        return o


def _ghi(k: Any, e: BaseException) -> BaseException:
    """Ghi loi khai bao vao so loi cua khai bao k (None = chua khai: khong co luot de ghi), tra lai e de `raise`."""
    if isinstance(k, _Khai):
        k.loi.append(e)
    return e


# BAI 54 v7: tien trinh PHUC VU yeu cau (app lifespan goi khoa_dich_vu) khong bao gio chay bang quyen dich vu: job nen /
# eval / cong cu chay o tien trinh rieng. Mot chieu (khong co ham mo lai).
_DV_KHOA = False
# So yeu cau nguoi hoi DANG chay trong tien trinh (gan_nguoi_hoi moi -> +1, ha -> -1): tien trinh dang phuc vu yeu cau
# ke ca khi khong qua lifespan (TestClient khong `with`, nhung app nap tay) -> quyen dich vu va duong mang cung bi khoa.
# Dem o muc TIEN TRINH, khong o ContextVar: Context() rong / luong moi khong xoa duoc trang thai nay.
_DANG_PHUC_VU = 0
_KHOA_DEM = threading.Lock()


def khoa_dich_vu() -> None:
    global _DV_KHOA
    _DV_KHOA = True


def dang_phuc_vu() -> bool:
    """Tien trinh dang la tien trinh phuc vu yeu cau (lifespan da khoa, hoac co yeu cau nguoi hoi dang chay)."""
    return _DV_KHOA or _DANG_PHUC_VU > 0


def chi_ngoai_tien_trinh_phuc_vu(viec: str) -> None:
    """Viec chay bang quyen dich vu NGOAI mes_gateway (job kho chup_api / doi_chieu_ky goi MES thang): tien trinh phuc
    vu yeu cau -> TronNguoiHoi (khong co duong MES nao cua tien trinh nay vong qua chot khai bao)."""
    if dang_phuc_vu():
        raise TronNguoiHoi("%s (quyen dich vu, goi MES thang) trong tien trinh phuc vu yeu cau" % viec)


class ChuaKhaiNguoiHoi(RuntimeError):
    """Luot MES chay khi chua cua vao nao khai nguoi hoi (nguoi_hoi / dich_vu). Loi cua MA (cua vao thieu khai bao),
    khong phai loi quyen: khong ke thua MesAuthError de khong bi doi thanh no_permission va giau mat."""

    def __init__(self) -> None:
        super().__init__("chua khai nguoi hoi: boc cua vao bang auth_plan.nguoi_hoi(context) "
                         "hoac auth_plan.dich_vu(ly_do)")


class TronNguoiHoi(ValueError):
    """Hai quyen trong mot luot (token nguoi hoi long dich vu, dich vu long yeu cau, token tham so khac khai bao). Loi cua
    MA; ke thua ValueError (chu ky cu cua nguoi_hoi / dich_vu)."""


# BAI 54 v4: loi KHAI BAO (loi cua ma, khong phai loi MES / quyen). Luong phu (lich ca, ghep OEE, kiem token doc kho)
# bat `except Exception` de bo qua loi MES; cac loi nay phai noi len, khong doi thanh "MES loi" / "khong quyen".
# BAI 54 v5: + TokenHong. TokenHong CHI sinh tu khai bao (token_nguoi_hoi khi nguoi hoi gui token hong; MES that tra
# 401/403/601 chu khong bao gio tra TokenHong) -> la su that cua khai bao, khong phai ket qua cua mot luot MES. Truoc v5
# no la MesAuthError nen luong phu (lich_hom_nay, _attach_real_oee, kiem quyen nha may) doi thanh "het han / khong
# quyen" roi chay tiep. mes_token khong import auth_plan -> import cap module an toan.
LOI_KHAI_BAO = (ChuaKhaiNguoiHoi, TronNguoiHoi, _mt.TokenHong)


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
            raise _ghi(cur, TronNguoiHoi("nguoi_hoi co token long trong %s" % cur.nguon))
        return None
    global _DANG_PHUC_VU
    t = _NGUOI_HOI.set(_Khai(tok, hong, "yeu_cau"))
    with _KHOA_DEM:
        _DANG_PHUC_VU += 1
    return t


def ha_nguoi_hoi(token: Optional[contextvars.Token]) -> None:
    global _DANG_PHUC_VU
    if token is not None:
        # bo dem giam trong finally: reset nem ValueError (token tu Context khac) khong duoc de bo dem ket >= 1
        try:
            _NGUOI_HOI.reset(token)
        finally:
            with _KHOA_DEM:
                _DANG_PHUC_VU = max(0, _DANG_PHUC_VU - 1)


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
    if dang_phuc_vu():  # v7: tien trinh phuc vu yeu cau -> khong co quyen dich vu (ke ca trong Context rong)
        raise TronNguoiHoi("dich_vu trong tien trinh phuc vu yeu cau")
    cur = _NGUOI_HOI.get()
    if cur is not None and cur.nguon == "yeu_cau":
        raise _ghi(cur, TronNguoiHoi("dich_vu long trong yeu cau cua nguoi hoi"))
    t = _NGUOI_HOI.set(_Khai(None, False, "dich_vu:" + ly_do.strip()))
    try:
        yield
    finally:
        _NGUOI_HOI.reset(t)


def token_nguoi_hoi() -> Optional[str]:
    """MOT luat token nguoi hoi cho MOI cua (execute, dem_serial, hoi_sau, tra_kho, truy_vet, header MES).

    BAI 54 v4: NGUON DUY NHAT = nguoi hoi da KHAI (nguoi_hoi(context) / dich_vu(ly_do)). `plan` KHONG con la nguon:
    vong 3 de token chep trong plan["auth"] thang khai bao (khai B ma plan mang A -> A; khai hong ma plan sach -> token
    plan; khai "khong token" ma plan co token -> token plan) = hai duong cho mot su that. Ban chep auth trong plan
    builder (tool_selector / semantic_resolver / decision_engine / app truy_vet, dem_serial) da bo. BAI 54 v5: bo luon
    tham so `plan` (gia tri da bi bo qua tu v4; giu chu ky chi lam nguoi goi tuong plan con la nguon).
      - CHUA KHAI -> ChuaKhaiNguoiHoi (khong bao gio lui im lang ve token dich vu);
      - khai token hong -> TokenHong (moi luot MES);
      - khai token -> token TRAN (da lam sach o gan_nguoi_hoi, khong "Bearer ");
      - khai khong token (che do dich vu cua yeu cau) / dich_vu -> None = token dich vu."""
    from app.adapters import mes_token
    k = _NGUOI_HOI.get()
    if k is None:
        logger.error("[MES] luot MES khi chua khai nguoi hoi -> tu choi, khong goi MES")
        raise ChuaKhaiNguoiHoi()
    if k.hong:
        raise _ghi(k, mes_token.TokenHong())
    return k.token


def authorization(token_dich_vu: Any, token: Any = None) -> str:
    """BAI 54 v4: MOT ham dung gia tri header Authorization cho MOI luot MES cua app/adapters (ApiDataAdapter, OEE,
    kho, cung ung, kiem token doc kho). Truoc day oee/wh/supply tu dung header bang
    mes_token.bearer(token, _REQ_TOKEN, dich_vu) -> cua phu (lich_hom_nay, _fetch_all, _token_ok) goi MES bang token
    DICH VU khi chua khai / khai hong / khai USER ma goi token=None. Nay ai dang hoi CHI lay tu token_nguoi_hoi.

    `token_dich_vu`: token dich vu (env) cua adapter, chi dung khi nguoi hoi da khai "khong token" / dich_vu(...).
    `token`: tham so cu cua cac cua (lich_hom_nay, _token_ok...), KHONG phai nguon: rong -> bo qua; co gia tri thi phai
    trung token da khai, khac -> TronNguoiHoi (loi cua MA: hai nguoi hoi trong mot luot), khong goi MES.
    Token dich vu hong (cau hinh sai) = KHONG co token dich vu (luat dich_vu_token): khong bao gio nem TokenHong vi day
    la loi cau hinh cua Sun, khong phai token cua nguoi hoi (truoc v4 ApiDataAdapter tu chan bang clean(self.bearer)).
    Ratchet: test_bai54_v4 (AST) cam dung header Authorization MES ngoai ham nay."""
    from app.adapters import mes_token
    tok = token_nguoi_hoi()
    if not mes_token.rong(token) and mes_token.clean(token) != tok:
        raise _ghi(_NGUOI_HOI.get(), TronNguoiHoi("token tham so khac nguoi hoi da khai"))
    return mes_token.bearer(tok, mes_token.clean(token_dich_vu))


def kiem_luot_mes(headers: Any) -> None:
    """BAI 54 v7: CHOT o NOI DUNG gia tri - dong dau mes_gateway.request (cua HTTP duy nhat toi MES cua app/), truoc
    cache va truoc khi gui. Moi luot MES phai KHOP khai bao cua luot, du ma goi da doc / nuot khai bao bang duong nao:
      - chua khai -> ChuaKhaiNguoiHoi; khai token hong -> TokenHong (khong co luot MES nao "xuong token dich vu");
      - khai token nguoi A -> header phai dung Bearer A (token dich vu / token khac / khong header -> TronNguoiHoi);
      - khai dich_vu trong tien trinh phuc vu yeu cau (khoa_dich_vu) -> TronNguoiHoi.
    Moi loi ghi vao so loi cua khai bao (xem _Khai) -> nuot o tang tren van thanh cau tra loi loi khai bao."""
    from app.adapters import mes_token
    k = _NGUOI_HOI.get()
    tok = token_nguoi_hoi()
    if dang_phuc_vu() and k.nguon != "yeu_cau":
        raise _ghi(k, TronNguoiHoi("luot MES bang quyen dich vu trong tien trinh phuc vu yeu cau"))
    if tok is not None and mes_token.clean(doc_header(headers)) != tok:
        raise _ghi(k, TronNguoiHoi("header MES khac token nguoi hoi da khai"))


_KHOA_ENV_MES = ("EXTERNAL_API_BASE_URL", "EXTERNAL_API_PREFIX", "MES_TEST_URL", "MES_FACTORY_BASE_URLS",
                 "MES_FACTORY_ROUTES", "EXTERNAL_API_TOKEN", "OEE_API_TOKEN", "MES_API_TOKEN")
_DICH_CACHE: Dict[Any, Tuple[frozenset, frozenset]] = {}


def _dich_va_token() -> Tuple[frozenset, frozenset]:
    """(tap (host, cong) MES, tap token dich vu). Dich lay tu mes_cau_hinh - CUNG ham tach URL voi mes_api_adapter (khong
    co bo parser thu hai). Cache theo GIA TRI env (doi env luc chay -> khoa moi), khong json.loads moi request."""
    env = os.environ
    khoa = tuple((k, env.get(k)) for k in _KHOA_ENV_MES) + tuple(
        sorted((k, v) for k, v in env.items() if k.startswith("MES_FACTORY_BASE_URL_")))
    kq = _DICH_CACHE.get(khoa)
    if kq is None:
        from app.adapters import mes_cau_hinh
        tok = frozenset(t for t in (_mt.clean(env.get(k)) for k in ("EXTERNAL_API_TOKEN", "OEE_API_TOKEN",
                                                                     "MES_API_TOKEN")) if t)
        kq = (mes_cau_hinh.dich_mes(env), tok)
        if len(_DICH_CACHE) > 64:  # env doi lien tuc (test) khong lam phinh bo nho
            _DICH_CACHE.clear()
        _DICH_CACHE[khoa] = kq
    return kq


def kiem_luot_mang(host: Any, headers: Any, port: Optional[int] = None, scheme: Optional[str] = None) -> None:
    """BAI 54 v7: CHOT o TANG MANG (luoi an toan duoi chot gateway). Trong tien trinh phuc vu, request toi DICH MES
    (host chuan + cong, cung nguon voi adapter) hoac mang token dich vu toi bat ky dich nao phai khop khai bao cua luot
    (kiem_luot_mes). Tien trinh job (khong phuc vu yeu cau) khong bi dung: chup_api / doi_chieu_ky chay o day.
    port=None (goi tay, khong biet cong) -> so theo host. Dich vu khac cung host nhung khac cong khong bi chan oan."""
    if not dang_phuc_vu():
        return
    from app.adapters import mes_cau_hinh
    dich, tok_dv = _dich_va_token()
    h = mes_cau_hinh.chuan_host(host)
    if port is None and scheme is None:
        la_mes = any(h == dh for dh, _ in dich)
    else:
        c = port if port is not None else {"https": 443}.get(str(scheme or "http").lower(), 80)
        la_mes = (h, int(c)) in dich
    if la_mes or _mt.clean(doc_header(headers)) in tok_dv:
        kiem_luot_mes(headers)


def _cai_chot_mang() -> None:
    """Boc transport THAP NHAT cua httpx (moi AsyncClient / Client mac dinh di qua) bang kiem_luot_mang. Boc ham dang
    co (khong thay): transport gia cua test van chay sau chot. Idempotent."""
    try:
        import httpx
    except ImportError:  # pragma: no cover - httpx la phu thuoc cua app
        return
    A, S = httpx.AsyncHTTPTransport, httpx.HTTPTransport
    if getattr(A.handle_async_request, "_b54_chot", False):
        return
    goc_a, goc_s = A.handle_async_request, S.handle_request

    async def handle_async_request(self: Any, request: Any) -> Any:
        u = request.url
        kiem_luot_mang(u.host, request.headers, u.port, u.scheme)
        return await goc_a(self, request)

    def handle_request(self: Any, request: Any) -> Any:
        u = request.url
        kiem_luot_mang(u.host, request.headers, u.port, u.scheme)
        return goc_s(self, request)
    handle_async_request._b54_chot = True  # type: ignore[attr-defined]
    handle_request._b54_chot = True  # type: ignore[attr-defined]
    A.handle_async_request = handle_async_request  # type: ignore[method-assign]
    S.handle_request = handle_request  # type: ignore[method-assign]
    _cai_chot_requests()


def _cai_chot_requests() -> None:
    """requests (call_llm, groq_keys.chat_sync) khong qua transport httpx: boc HTTPAdapter.send - cua chung moi
    Session / requests.post. Idempotent."""
    try:
        from requests.adapters import HTTPAdapter
    except ImportError:  # requests chi la phu thuoc cua duong LLM
        return
    if getattr(HTTPAdapter.send, "_b54_chot", False):
        return
    goc = HTTPAdapter.send

    def send(self: Any, request: Any, *a: Any, **k: Any) -> Any:
        from urllib.parse import urlsplit as _us
        p = _us(request.url)
        kiem_luot_mang(p.hostname, request.headers, p.port, p.scheme)
        return goc(self, request, *a, **k)
    send._b54_chot = True  # type: ignore[attr-defined]
    HTTPAdapter.send = send  # type: ignore[method-assign]


def loi_khai_bao_bi_nuot() -> Optional[BaseException]:
    """Loi khai bao dau tien da nem trong luot ma CHUA thanh cau tra loi (bi nuot o dau do), None neu khong co."""
    k = _NGUOI_HOI.get()
    if isinstance(k, _Khai) and k.loi and not k.da_tra_loi:
        return k.loi[0]
    return None


def da_tra_loi_khai_bao() -> None:
    """Cho duy nhat anh xa loi khai bao (app._tra_loi_loi_khai_bao) bao: loi khai bao cua luot da thanh cau tra loi."""
    k = _NGUOI_HOI.get()
    if isinstance(k, _Khai):
        k.da_tra_loi = True


def nguoi_hoi_gui_token() -> bool:
    """BAI 54 v5b: nguoi hoi da khai CO gui token rieng (hop le hay hong)? Khong nem (chua khai / dich_vu -> False).
    Chi cho ham anh xa loi khai bao (app._tra_loi_loi_khai_bao): TokenHong trong luot co token nguoi dung = loi cua
    nguoi dung (no_permission); trong luot che do dich vu (khong ai gui token) = token tich hop (mes_unauthorized), noi
    nguoi dung "token gui kem hong" la sai."""
    k = _NGUOI_HOI.get()
    return bool(k is not None and k.nguon == "yeu_cau" and (k.hong or k.token))


def token_va_hong() -> Tuple[Optional[str], bool]:
    """(token, co gui token ma hong) theo token_nguoi_hoi. CHI cho cua vao (app._analyze_impl) can biet "hong" de tra
    loi no_permission TRUOC moi luot MES; chua khai / tron van nem.

    BAI 54 v5: token_tu_plan / co_token_hong da XOA. token_tu_plan nuot TokenHong thanh None -> supply._dw_checked coi
    "token hong" nhu "khong token" va lui ve duong API im lang (loi khong noi len o tang khai bao). Luong MES phai goi
    token_nguoi_hoi() de TokenHong noi len."""
    try:
        return token_nguoi_hoi(), False
    except _mt.TokenHong:
        return None, True


# BAI 54 v5: MOT cho biet ten header MES va cach che no. Truoc day mes_api_adapter tu so "Bearer " / tu che
# "Bearer ***" o 4 cho log, mes_gateway tu doc "Authorization"/"authorization" -> ratchet R1 (test_bai54_v5) cam hang
# Authorization / Bearer ngoai file nay.
_HDR = "Authorization"


def che_header(headers: Any) -> Dict[Any, Any]:
    """Ban sao headers de ghi log: gia tri Authorization (moi kieu chu) co gia tri -> "Bearer ***"."""
    return {k: ("Bearer ***" if (str(k).lower() == _HDR.lower() and v) else v) for k, v in (headers or {}).items()}


def doc_header(headers: Any) -> str:
    """Gia tri Authorization cua headers (ca ten viet thuong), "" khi khong co."""
    h = headers or {}
    return h.get(_HDR) or h.get(_HDR.lower()) or ""


def bo_header_rong(headers: Dict[str, Any]) -> bool:
    """Xoa header Authorization rong ("Bearer " = khong token nguoi hoi va khong token dich vu); True khi khong con
    token nao de gui (nguoi goi fail fast, khong goi MES khong token)."""
    if headers.get(_HDR) == "Bearer ":
        del headers[_HDR]
    return _HDR not in headers


def khoa_token(token: Any) -> str:
    """Khoa cache theo token: 12 ky tu dau sha256 cua token hop le (da strip), "-" neu khong hop le / None."""
    try:
        from app.adapters import mes_token
        s = mes_token.clean(token)  # B62y: cung luat lam sach voi token_nguoi_hoi
        return hashlib.sha256(s.encode("utf-8")).hexdigest()[:12] if s else "-"
    except Exception:  # noqa: BLE001
        return "-"


# BAI 54 v7: chot tang mang cai khi nap module (moi cua MES cua app/ deu nap auth_plan truoc khi goi)
_cai_chot_mang()
