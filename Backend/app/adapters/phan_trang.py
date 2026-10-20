"""Luat phan trang MES dung chung (C20; C21 noi wh/supply sau).

Chi stdlib (math, re). KHONG I/O, KHONG log, KHONG import app khac.
Khong bao gio nem.
"""
import math
import re
from typing import Optional

TRAN_MAC_DINH = 40
TRAN_TOI_DA = 1000

_TRAN_RE = re.compile(r"[0-9]{1,6}")
_TONG_RE = re.compile(r"[0-9]{1,9}(\.[0-9]+)?")


def doc_tran_trang(raw) -> int:
    """Doc tran so trang tu gia tri env (str/None/kieu khac)."""
    if not isinstance(raw, str):
        return TRAN_MAC_DINH
    s = raw.strip()
    if not _TRAN_RE.fullmatch(s):
        return TRAN_MAC_DINH
    try:
        v = int(s, 10)
    except (ValueError, OverflowError):
        return TRAN_MAC_DINH
    if v < 1:
        return TRAN_MAC_DINH
    return v if v <= TRAN_TOI_DA else TRAN_TOI_DA


def doc_tong_trang(v) -> Optional[int]:
    """Doc totalPages; None = khong biet tong trang. Khong bao gio nem."""
    try:
        if isinstance(v, bool):
            return None
        if isinstance(v, int):
            return v if v >= 1 else None
        if isinstance(v, float):
            if not math.isfinite(v) or v <= 0:
                return None
            return int(math.ceil(v))
        if isinstance(v, str):
            s = v.strip()
            if not _TONG_RE.fullmatch(s):
                return None
            try:
                f = float(s)
            except (ValueError, OverflowError):
                return None
            if not math.isfinite(f) or f <= 0:
                return None
            return int(math.ceil(f))
        return None
    except Exception:
        return None


def buoc_tiep(page, tong, so_dong, tran, kich_thuoc) -> str:
    """Quyet dinh trang ke sau khi da nhan trang `page` (dem tu 0)."""
    try:
        if so_dong == 0:
            # B72: trang rong NHUNG da biet con trang sau (page+1 < tong) -> khong phai het du lieu ma la
            # MES tra trang hong giua chung; tra "khong_ro" de nguoi goi cat + danh dau, khong noi la du
            if tong is not None and page + 1 < tong:
                return "khong_ro"
            return "het"
        if tong is None:
            return "khong_ro" if so_dong >= kich_thuoc else "het"
        if page + 1 >= tong:
            return "het"
        if page + 1 >= tran:
            return "tran"
        return "tiep"
    except Exception:
        return "het"


def doc_tong_nho(tong_nho, data) -> Optional[int]:
    """B72b: tong trang LON NHAT da doc duoc o cac trang truoc va trang nay (None = chua tung doc duoc).
    Lay lon nhat: tong tang giua chung thi tin so moi; trang vo khong co totalPages thi dung so da nho."""
    try:
        tp = doc_tong_trang(data.get("totalPages")) if isinstance(data, dict) else None
        cu = tong_nho if isinstance(tong_nho, int) and not isinstance(tong_nho, bool) and tong_nho >= 1 else None
        if tp is None:
            return cu
        return tp if cu is None else max(cu, tp)
    except Exception:
        return None


def cat_giua(page, data, tong_nho=None) -> bool:
    """B72: True khi trang `page` la vo (khong co content dang list) nhung tong trang biet duoc va con trang sau.
    B72b: tong lay tu trang nay hoac tu `tong_nho` (tong lon nhat o trang truoc) vi trang vo co the khong mang
    totalPages. Nguoi goi phai mark_truncated(REASON_UNREADABLE) roi dung; tong chua tung biet -> False (luat C20)."""
    try:
        tp = doc_tong_nho(tong_nho, data)
        return tp is not None and page + 1 < tp
    except Exception:
        return False


KHOA_VO = frozenset((
    "content", "totalPages", "totalElements", "number", "size",
    "numberOfElements", "first", "last", "empty", "pageable", "sort",
    "status", "statusCode", "message", "error", "timestamp", "path",
))


def la_vo_trang(x) -> bool:
    """True khi x la dict vo trang (C21 dung; C20 chi dinh nghia + test)."""
    if not isinstance(x, dict):
        return False
    for k in x:
        if k not in KHOA_VO:
            return False
    c = x.get("content")
    if isinstance(c, list) and len(c) > 0:
        return False
    return True
