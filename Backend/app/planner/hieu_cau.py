"""B65-5 (tang 1) — lam sach yeu cau co cau truc ma LLM tra ve trong MOT luot bo chon.

LLM chi duoc HIEU cau (loai cau, chu the, cong cu, chi so / chieu dang noi toi, cum ky va nha may nguyen van).
Moi thu no tra ve deu la de nghi: ham nay giu lai phan kiem duoc tu cau nguoi dung + danh muc san co, con lai bo.

Luat (chu SP H39=c, H41=b, H44=b; CLAUDE.md quy tac 5 "so lieu luon tu du lieu"):
  - kind ngoai {data, about_result, gop_y, chat}, JSON hong, khong phai dict -> None: noi goi giu DUONG CU
    (khong doan mot kind thay LLM).
  - chu_the ngoai {san_xuat, he_thong, xa_giao, khong_ro} hoac sai kieu -> "khong_ro" (= hanh vi cu, khong ep
    huong nao).
  - cum_ky_nguyen_van / nha_may_nguyen_van phai la CHUOI CON cua cau (NFC, bo ky tu an, khong phan biet
    hoa/thuong; so ca ban co dau lan ban bo dau vi nguoi dung hay go khong dau con LLM tra co dau), dai >= 3 ky tu
    va dung tren ranh tu (dau / cuoi cum la Latin / so thi ky tu ke ben trong cau khong duoc la chu / so: "ang nay"
    trong "thang nay" khong tinh). Dau / cuoi la chu Han / Han Quoc thi khong xet ranh (tieng Han dinh tro tu,
    "지난달의"). Khong dat -> bo truong: LLM bia cum ky la nguon sai ky kho thay nhat. Chi mang theo nguyen van; doc ky la viec cua
    time_expressions / B65-8.
  - chi_so[] / chieu[]: moi phan tu phai la khoa metrics / dimensions cua ontology.yaml (doc qua domain_registry,
    khong danh sach cung o day). Ngoai ontology -> bo phan tu.
  - KHONG NHAN SO NAO TU LLM. Cu the:
      * args chi giu khoa duoc phep (_KHOA_ARGS); khoa khac (vd "gia_tri": 50153) bo het.
      * Ma line / model / equipment chi toan chu so (sau khi bo dau cach, dau cham, phay, gach) -> bo: do la
        mot con so LLM chen vao, khong phai ma.
      * top va phep_tinh.muc_tieu chi giu khi CHINH so do co trong cau nguoi dung ("top 5", "muc tieu 95%").
      * from / to tu LLM bo HAN: B65-8 la chu doc ky (tu cau), LLM chi mang cum_ky_nguyen_van.
      * factory chi giu khi cau neu dung nha may do (ten / ma, co / khong dau — thuc_the.nha_may_trong_cau) hoac
        trung nha may ngu canh (ctx factory_code); LLM tu dien nha may khac -> bo.
      * Truong chuoi khac (tool, chu_the...) la ten trong danh muc -> so le khong bao gio khop.
  - Kieu sai (list thay chuoi, None, bool, so) -> bo truong do, khong nem loi. Truong thua bo qua.

Ket qua (dict): kind, chu_the, args{}, va khi kiem duoc: tool, chi_so[], chieu[], cum_ky_nguyen_van,
nha_may_nguyen_van, phep_tinh{}, tham_chieu_cau_truoc. Truong bi bo thi VANG MAT (khong de None) de noi goi
chi can `"x" in kq`.

Chi dung stdlib + module san co. Ham thuan (doc ontology / tools.yaml qua bo nho dem cua module do).
"""
import json
import logging
import re
import unicodedata
from typing import Any, Dict, List, Optional, Set

from app.planner import chi_so as _cs

logger = logging.getLogger(__name__)

KIND = ("data", "about_result", "gop_y", "chat")
CHU_THE = ("san_xuat", "he_thong", "xa_giao", "khong_ro")
_KHOA_ARGS = ("factory", "group_by", "line", "model", "equipment", "top", "detail", "chi_so")
# Ma that (CAS01-110, STATOR, MD-2201...) ngan hon nhieu; dai hon la van ban rac
_MA_TOI_DA = 80
_CUM_TOI_DA = 200
# Cum 1-2 ky tu ("t", "th") gan nhu cau nao cung chua -> khong chung minh duoc LLM doc tu cau
_CUM_TOI_THIEU = 3
# Chu Han / kana / Hangul: viet dinh tro tu, khong co ranh tu bang dau cach -> khong xet ranh o dau / cuoi do
_KHONG_CACH = re.compile("[ᄀ-ᇿ぀-ヿ㄰-㆏㐀-鿿가-힯]")
_TOP_TOI_DA = 100
# Ky tu an hay lot vao cau dan tu Excel / web / Zalo: bo han (ZWSP...) hoac doi thanh dau cach (NBSP...)
_AN_BO = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff"), None)
_AN_CACH = {ord(c): " " for c in "\u00a0\u202f\u2009\u2007\t\r\n"}
_KHOANG = re.compile(r"\s+")
# Ma toan so: chu so cung dau ngan cach / gach, khong co chu cai
_TOAN_SO = re.compile(r"^[\d\s.,\-_/+%]+$")
# Cum so trong cau: bat dau bang chu so, toi da 40 ky tu so / ngan cach (co tran -> khong ReDoS)
_CUM_SO = re.compile(r"\d[\d.,% ]{0,40}")


# ------------------------------------------------------------------ chuan hoa chuoi
def _chuan(s: str) -> str:
    """NFC, bo ky tu an, chu thuong, gop khoang trang — dang so khop chuoi con."""
    t = unicodedata.normalize("NFC", s).translate(_AN_BO).translate(_AN_CACH)
    return _KHOANG.sub(" ", t.lower()).strip()


def _bo_dau(s: str) -> str:
    """Ban bo dau cua _chuan (d gach -> d). Dung chung luat voi domain_registry._bo_dau."""
    t = unicodedata.normalize("NFD", s.replace("đ", "d"))
    t = "".join(c for c in t if not unicodedata.combining(c))
    # NFC lai: Hangul bi NFD tach thanh jamo, ghep lai de hai phia giong nhau
    return unicodedata.normalize("NFC", t)


def _la_chuoi_con(gia_tri: Any, cau_chuan: str, cau_bo_dau: str) -> Optional[str]:
    """Gia tri LLM tra -> chinh no (da strip) neu la chuoi con cua cau; khong -> None."""
    if not isinstance(gia_tri, str):
        return None
    g = _chuan(gia_tri)
    if len(g) < _CUM_TOI_THIEU or len(g) > _CUM_TOI_DA:
        return None
    if _khop_ranh_tu(g, cau_chuan) or _khop_ranh_tu(_bo_dau(g), cau_bo_dau):
        return gia_tri.strip()
    return None


def _khop_ranh_tu(g: str, cau: str) -> bool:
    """g nam trong cau tren ranh tu. Mot regex (chuoi da escape + lookaround) -> tuyen tinh, khong lap find."""
    trai = "" if _KHONG_CACH.match(g[0]) else r"(?<!\w)"
    phai = "" if _KHONG_CACH.match(g[-1]) else r"(?!\w)"
    return re.search(trai + re.escape(g) + phai, cau) is not None


def _so_trong_cau(cau_chuan: str) -> Set[float]:
    """Moi con so nguoi dung go: tung manh va moi doan manh lien nhau ("50 153" -> 50, 153, 50153)."""
    out: Set[float] = set()
    for m in _CUM_SO.finditer(cau_chuan):
        manh = [x.strip(".,") for x in m.group(0).split(" ") if x.strip(".,%")]
        manh = manh[:8]
        for i in range(len(manh)):
            for j in range(i + 1, len(manh) + 1):
                v = _cs.so("".join(manh[i:j]))
                if v is not None:
                    out.add(v)
    return out


def _co_so(v: Any, so_cau: Set[float]) -> Optional[float]:
    if isinstance(v, bool):
        return None
    f = _cs.so(v)
    if f is None:
        return None
    return f if any(abs(f - x) < 1e-9 for x in so_cau) else None


# ------------------------------------------------------------------ danh muc san co
def _khoa_ontology(nhom: str) -> Set[str]:
    """Khoa metrics / dimensions cua ontology.yaml qua registry dang dung (mot nguon voi parse_metrics)."""
    try:
        from .domain_registry import get_registry

        doc = getattr(get_registry(), "_doc", None) or {}
        muc = doc.get(nhom) or {}
        return {str(k) for k in muc} if isinstance(muc, dict) else set()
    except Exception:
        logger.exception("[HieuCau] khong doc duoc ontology.%s", nhom)
        return set()


def _loc_danh_sach(v: Any, cho_phep: Set[str]) -> Optional[List[str]]:
    """List chuoi -> phan tu co trong danh muc (giu thu tu, bo trung). Khong phai list -> None (bo truong)."""
    if not isinstance(v, list):
        return None
    thap = {k.lower(): k for k in cho_phep}
    out: List[str] = []
    for x in v[:20]:
        if not isinstance(x, str):
            continue
        k = thap.get(x.strip().lower())
        if k and k not in out:
            out.append(k)
    return out


def _ma(v: Any) -> Optional[str]:
    if not isinstance(v, str):
        return None
    # Bo ky tu an TRUOC khi kiem: "5<ZWSP>0153" van la mot con so LLM chen, khong phai ma
    s = v.translate(_AN_BO).translate(_AN_CACH).strip()
    # Ma that luon co chu cai; khong co chu nao ("50153", "(12)", "#5") = so LLM chen
    if not s or len(s) > _MA_TOI_DA or _TOAN_SO.match(s) or not any(c.isalpha() for c in s):
        return None
    return s.upper()


def _nha_may_duoc_phep(cau: str, ctx: dict) -> Set[str]:
    """Ma API nha may ma cau neu (ten / ma, co / khong dau) + nha may ngu canh. Loi doc -> chi ngu canh."""
    from .factory_registry import api_code

    out: Set[str] = set()
    try:
        from .thuc_the import nha_may_trong_cau

        out |= {str(x).upper() for x in (nha_may_trong_cau(cau).get("ma") or [])}
    except Exception:  # noqa: BLE001 — registry hong: khong co bang chung tu cau -> chi tin ngu canh
        logger.exception("[HieuCau] khong doc duoc nha may trong cau")
    fc = ctx.get("factory_code") if isinstance(ctx, dict) else None
    if isinstance(fc, str) and fc.strip():
        out.add(api_code(fc).upper())
    return out


def _args(v: Any, so_cau: Set[float], chieu_ok: Set[str], cau: str = "", ctx: Optional[dict] = None) -> Dict[str, Any]:
    from .factory_registry import api_code
    from .scope_filters import is_factory_code
    from .tool_selector import HOI_SAU_CHI_SO

    out: Dict[str, Any] = {}
    if not isinstance(v, dict):
        return out
    fac = v.get("factory")
    if isinstance(fac, str) and is_factory_code(fac):
        f = fac.strip().upper()
        # LLM hay tu dien nha may (mac dinh FAC01 / nha may cau truoc) -> chi giu khi cau / ngu canh co dung no
        if api_code(f).upper() in _nha_may_duoc_phep(cau, ctx or {}):
            out["factory"] = f
        else:
            logger.info("[HieuCau] bo factory %s: cau / ngu canh khong neu", f)
    # from / to: khong doc (B65-8 doc ky tu cau); co trong v thi roi vao nhanh "bo khoa ngoai danh muc" duoi
    gb = v.get("group_by")
    gb = [gb] if isinstance(gb, str) else gb
    gb = _loc_danh_sach(gb, chieu_ok)
    if gb:
        out["group_by"] = gb[:2]   # template chi ho tro toi da 2 chieu (nhu tool_selector._validate)
    for k in ("line", "model", "equipment"):
        m = _ma(v.get(k))
        if m:
            out[k] = m
    top = _co_so(v.get("top"), so_cau)
    if top is not None and top == int(top) and 0 < top <= _TOP_TOI_DA:
        out["top"] = int(top)
    det = v.get("detail")
    if det is True or (isinstance(det, str) and det.strip().lower() in ("true", "1", "yes")):
        out["detail"] = True
    cs = v.get("chi_so")
    if isinstance(cs, str) and cs.strip().lower() in HOI_SAU_CHI_SO:
        out["chi_so"] = cs.strip().lower()
    bo = [k for k in v if k not in _KHOA_ARGS]
    if bo:
        logger.info("[HieuCau] bo khoa args ngoai danh muc: %s", ", ".join(str(k)[:40] for k in bo[:10]))
    return out


def _phep_tinh(v: Any, so_cau: Set[float]) -> Optional[dict]:
    from .tool_selector import _spec_phep_tinh

    if not isinstance(v, dict):
        return None
    spec = _spec_phep_tinh(v)
    if spec and "muc_tieu" in spec and _co_so(spec["muc_tieu"], so_cau) is None:
        # muc tieu LLM tu dat (khong co trong cau) la so bia -> bo ca spec nhu kiem_spec bo khi sai mot truong
        logger.info("[HieuCau] bo phep tinh: muc_tieu khong co trong cau")
        return None
    return spec


# ------------------------------------------------------------------ cua vao
def kiem_yeu_cau(obj: Any, cau: Any, ctx: Optional[dict] = None) -> Optional[Dict[str, Any]]:
    """JSON LLM (dict hoac chuoi JSON) + cau nguoi dung -> yeu cau da lam sach, hoac None (giu duong cu).

    ctx: ngu canh phien; chi doc factory_code (nha may ngu canh duoc phep giu trong args.factory). Bu nha may /
    ky ngu canh van la viec cua tool_selector._validate. Khong bao gio nem loi voi dau vao rac.
    """
    try:
        return _kiem(obj, cau, ctx or {})
    except Exception:
        logger.exception("[HieuCau] loi khi lam sach -> giu duong cu")
        return None


def _kiem(obj: Any, cau: Any, ctx: dict) -> Optional[Dict[str, Any]]:
    if isinstance(obj, (str, bytes)):
        try:
            obj = json.loads(obj)
        except (ValueError, TypeError):
            return None
    if not isinstance(obj, dict):
        return None
    kind = obj.get("kind")
    if not isinstance(kind, str) or kind.strip().lower() not in KIND:
        return None
    kind = kind.strip().lower()
    ct = obj.get("chu_the")
    ct = ct.strip().lower() if isinstance(ct, str) else ""
    out: Dict[str, Any] = {"kind": kind, "chu_the": ct if ct in CHU_THE else "khong_ro"}

    cau_s = cau if isinstance(cau, str) else ""
    cau_chuan = _chuan(cau_s)
    cau_bo_dau = _bo_dau(cau_chuan)
    so_cau = _so_trong_cau(cau_chuan)
    metric_ok, chieu_ok = _khoa_ontology("metrics"), _khoa_ontology("dimensions")

    tool = obj.get("tool")
    if isinstance(tool, str) and tool.strip():
        from .tool_selector import tool_by_name

        t = tool_by_name(tool)
        if t:
            out["tool"] = t["name"]
    out["args"] = _args(obj.get("args"), so_cau, chieu_ok, cau_s, ctx)
    for k, ok in (("chi_so", metric_ok), ("chieu", chieu_ok)):
        ds = _loc_danh_sach(obj.get(k), ok)
        if ds is not None:
            out[k] = ds
    for k in ("cum_ky_nguyen_van", "nha_may_nguyen_van"):
        g = _la_chuoi_con(obj.get(k), cau_chuan, cau_bo_dau)
        if g:
            out[k] = g
        elif obj.get(k) not in (None, ""):
            logger.info("[HieuCau] bo %s: khong phai chuoi con cua cau", k)
    if kind != "chat":
        spec = _phep_tinh(obj.get("phep_tinh"), so_cau)
        if spec:
            out["phep_tinh"] = spec
    tc = obj.get("tham_chieu_cau_truoc")
    if isinstance(tc, bool):
        out["tham_chieu_cau_truoc"] = tc
    return out
