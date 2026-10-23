# -*- coding: utf-8 -*-
"""B55a — ho so ca nhan: nguoi dung TU KHAI chuyen / model / nha may mac dinh (luat chu SP PM-0410-Q(4)).

  "chuyen cua toi la line rotor a"   -> luu line RA01 (TMS) vao user_profile
  "san luong chuyen toi thang 8/2026" -> loc lineCode=RA01 + ghi chu "chuyen cua ban: RA01"
  chua khai ma hoi "chuyen toi"       -> HOI LAI kem cach khai, khong doan, khong goi MES

Luat:
  * Ho so KHONG noi quyen: du lieu van lay bang mesToken cua nguoi hoi. Nha may ho so chi la mac dinh khi
    request / phien / cau deu khong co nha may.
  * Ma go thang trong cau luon thang ho so (app dua ho so vao _ten_goi bang setdefault).
  * Cum ca nhan so khop CHAT: "toi muon xem line CA01" khong phai "line cua toi". Khong chac thi khong khop —
    hoi lai an toan hon loc ngam.
  * Ma khai phai co trong ten_goi.yaml dung nha may (ma hoac ten goi da duyet tro dung 1 ma). Nhieu ma -> hoi
    lai; khong co -> tu choi. Ma that cua MES chua vao danh muc ten goi thi chua khai duoc (danh muc do chu SP duyet).
  * user_id do client gui (nhu /feedback): ho so chi doc/ghi theo dung user_id cua request.
"""
from __future__ import annotations

import asyncio
import logging
import re
import unicodedata
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

LOAI = ("line", "model", "factory")
KHOA_LOC = {"line": "lineCode", "model": "modelCode"}
COT = {"line": "line_code", "model": "model_code", "factory": "factory_code"}
USER_ID_MAX = 100
# Cau khai bao that rat ngan; doc toi da chung nay ky tu (cau dan ca bang vao khong duoc chay regex tren ca chuoi)
_CAU_MAX = 300
_X_MAX = 40
# Khong co nha may thi tim ca hai; ma API -> routing key production de luu (TMS / DJVN nguoi dung quen goi)
_API_VE_KHOA = {"FAC01": "TMS", "DJVN1": "DJVN"}
DB_TIMEOUT_S = 5.0

_TEN_LOAI = {"line": ("chuyền", "line"), "model": ("model", "model"), "factory": ("nhà máy", "factory")}


# --------------------------------------------------------------------------------------------- chuan hoa cau
def _cau(text: Any) -> str:
    """NFC + chu thuong + bo ky tu vo hinh (Cf) + gop khoang trang. Go tu Mac (NFD) hay dan tu Word van khop."""
    s = unicodedata.normalize("NFC", str(text or ""))[:_CAU_MAX * 4]
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Cf")
    s = re.sub(r"\s+", " ", s.lower()).strip()
    return s[:_CAU_MAX]


# Danh tu theo loai. "chuyền"/"chuyen" nhung KHONG "chuyển" (chuyen di): bo dau se nham hai tu nay.
_N = {
    "line": r"(?:d[âa]y\s+chuy[ềe]n|chuy[ềe]n|line)",
    "model": r"(?:m[ãa]\s+)?model",
    "factory": r"nh[àa]\s+m[áa]y",
}
# Nguoi so huu dung ngay sau danh tu. "em" chi nhan khi co "cua" ("chuyen em" qua mo ho).
_SO_HUU = r"(?P<cua>c[ủu]a\s+)?(?P<toi>tôi|toi|tui|mình|minh|em)"
# Sau "line toi" la dong tu -> "line ma toi muon xem / vua hoi", khong phai line cua toi. Khong chac -> khong khop.
_KHONG_PHAI_SO_HUU = (r"(?!\s+(?:muốn|muon|cần|can|định|dinh|hỏi|hoi|vừa|vua|nói|noi|thấy|thay|chọn|chon|nhắc|nhac|"
                      r"xem|đã|da|nêu|neu|gõ|go|ghi|tìm|tim)(?!\w))")
_CUM_RE = {loai: re.compile(r"(?<!\w)(?P<n>%s)\s+%s(?!\w)%s" % (n, _SO_HUU, _KHONG_PHAI_SO_HUU))
           for loai, n in _N.items()}
_EN_RE = re.compile(r"(?<!\w)my\s+(?:own\s+)?(?P<n>line|model|factory|plant)(?!\w)")
_EN_LOAI = {"line": "line", "model": "model", "factory": "factory", "plant": "factory"}


def _so_huu_hop_le(m: "re.Match") -> bool:
    toi = m.group("toi")
    if toi == "em" and not m.group("cua"):
        return False
    # "chuyen toi" bo dau hoan toan = co the la "chuyen toi" (chuyen toi) -> chi nhan khi co "cua"
    if m.group("n") == "chuyen" and toi in ("toi", "minh") and not m.group("cua"):
        return False
    return True


def tim_cum_ca_nhan(text: Any) -> List[str]:
    """Cac loai ho so cau nhac toi ("chuyen cua toi", "model minh", "my factory"), theo thu tu LOAI."""
    s = _cau(text)
    if not s:
        return []
    out = []
    for loai in LOAI:
        if any(_so_huu_hop_le(m) for m in _CUM_RE[loai].finditer(s)):
            out.append(loai)
    for m in _EN_RE.finditer(s):
        loai = _EN_LOAI[m.group("n")]
        if loai not in out:
            out.append(loai)
    return [l for l in LOAI if l in out]


# --------------------------------------------------------------------------------------------- cau khai bao
_N_ALL = "|".join("(?P<%s>%s)" % (loai, n) for loai, n in _N.items())
_HO_SO = r"(?P<hoso>h[ồo]\s+s[ơo](?:\s+c[áa]\s+nh[âa]n)?)"
_TOI = r"(?:c[ủu]a\s+)?(?:tôi|toi|tui|mình|minh|em)"
_KHAI_RE = [
    # chuyen cua toi la X / line minh: X
    re.compile(r"^(?:%s)\s+%s\s*(?:(?:là|la)\s+|[:=]\s*)(?P<x>.+)$" % (_N_ALL, _TOI)),
    # toi phu trach line X / toi lam o nha may X
    re.compile(r"^(?:tôi|toi|tui|mình|minh|em)\s+(?:đang\s+|dang\s+)?(?:phụ\s+trách|phu\s+trach|quản\s+lý|quan\s+ly|"
               r"làm\s+(?:ở|tại)|lam\s+(?:o|tai)|ở|thuộc|thuoc)\s+(?:%s)\s+(?P<x>.+)$" % _N_ALL),
]
_KHAI_EN = [
    re.compile(r"^my\s+(?P<n>line|model|factory|plant)\s+is\s+(?P<x>.+)$"),
    re.compile(r"^i\s+(?:work\s+(?:on|at|in)|am\s+in\s+charge\s+of|manage|run)\s+(?:the\s+)?"
               r"(?P<n>line|model|factory|plant)\s+(?P<x>.+)$"),
]
_QUEN_RE = re.compile(r"^(?:hãy\s+|hay\s+)?(?:quên|quen|xoá|xóa|xoa|bỏ|bo)\s+(?:đi\s+)?(?:%s|%s)\s+%s(?:\s+(?:đi|di))?$"
                      % (_N_ALL, _HO_SO, _TOI))
_QUEN_EN = re.compile(r"^(?:please\s+)?forget\s+my\s+(?P<n>line|model|factory|plant|profile)$")
_XEM_RE = re.compile(r"^(?:%s|%s)\s+%s(?:\s+(?:là|la))?(?:\s+(?:gì|gi|nào|nao|đâu|dau))?\s*\??$" % (_N_ALL, _HO_SO, _TOI))
_XEM_EN = re.compile(r"^(?:what(?:'s|\s+is)\s+)?my\s+(?P<n>line|model|factory|plant|profile)\s*\??$")
# Gia tri khai la cau hoi so lieu, khong phai ma: "chuyen cua toi la bao nhieu san pham thang 8" -> de luong thuong
_X_HOI = re.compile(r"(?<!\w)(?:bao\s+nhiêu|bao\s+nhieu|gì|nào|sao|mấy|what|which|how|many|much)(?!\w)|\?")
_DUOI = re.compile(r"(?:[\s.!。]|(?<!\w)(?:nhé|nhe|nha|nhá|ạ|nhé\s+sun|please|pls|thanks)(?!\w))+$")
# Duoi chi nha may: "... o TMS", "(DJVN)", "nha may TMS", "at DJVN"
_DUOI_NM = re.compile(r"\s*(?:(?<!\w)(?:ở|o|tại|tai|thuộc|thuoc|of|at|in|@)\s+)?(?:(?<!\w)nh[àa]\s+m[áa]y\s+)?"
                      r"[\(\[]?\s*(?P<fc>[a-z][a-z0-9_]{1,15})\s*[\)\]]?$")


def _loai_tu_match(m: "re.Match") -> Optional[str]:
    gd = m.groupdict()
    if gd.get("hoso"):
        return None
    if gd.get("n"):
        return _EN_LOAI.get(gd["n"])
    for loai in LOAI:
        if gd.get(loai):
            return loai
    return None


def _la_nha_may(code: str) -> bool:
    """Chi ma nha may DA CAU HINH (MES_FACTORY_BASE_URLS), thieu cau hinh thi chi ten mac dinh. Khong dung luat lui
    [A-Z]{2,6}\\d{1,4} cua is_factory_code: "RA01" (ma line) se thanh nha may va bi cat khoi gia tri khai."""
    from app.planner import thuc_the
    from app.planner.scope_filters import known_factory_codes

    # B65-7: mot cua thuc_the.la_ma_nha_may (env + registry, khong luat lui). Env co khoa thi CHI khoa env nhu cu:
    # ten registry ma env khong dinh tuyen (vd ten moi truong test tren prod) luu vao ho so thi khong doc duoc.
    c = str(code or "").strip().upper()
    known = known_factory_codes()
    # isprintable: la_ma_nha_may bo Cc/Cf truoc khi so ("tms\x00" -> TMS); ma luu vao ho so phai sach nguyen van
    return bool(c) and c.isprintable() and thuc_the.la_ma_nha_may(c) and (c in known if known else True)


def tach_khai_bao(text: Any) -> Optional[Dict[str, Any]]:
    """Cau KHAI / QUEN / XEM ho so (ca cau, khong phai mot phan cau hoi) -> dict; khong phai -> None.

    {"hanh_dong": "khai", "loai": "line", "x": "rotor a", "nha_may": "TMS" | None}
    {"hanh_dong": "quen", "loai": "line" | None (ca ho so)} ; {"hanh_dong": "xem", "loai": ... | None}
    """
    s = _cau(text)
    if not s or len(s) >= _CAU_MAX:
        return None
    s = _DUOI.sub("", s).strip()
    if not s:
        return None
    for rx in (_QUEN_RE, _QUEN_EN):
        m = rx.match(s)
        if m:
            return {"hanh_dong": "quen", "loai": _loai_tu_match(m)}
    for rx in (_XEM_RE, _XEM_EN):
        m = rx.match(s)
        if m:
            return {"hanh_dong": "xem", "loai": _loai_tu_match(m)}
    for rx in _KHAI_RE + _KHAI_EN:
        m = rx.match(s)
        if not m:
            continue
        loai = _loai_tu_match(m)
        x = m.group("x").strip()
        if not loai or not x or len(x) > _X_MAX or len(x.split()) > 6 or _X_HOI.search(x):
            return None
        # Co moc thoi gian -> la cau hoi so lieu ("tôi phụ trách line CA01 tháng 8 thế nào")
        try:
            from app.planner import time_expressions as _te

            if _te.find(x):
                return None
            # B65-8 L1: "cuoi nam 2026" (mot phan ky) va ky roi ("thang 3 va thang 7") nay la hoi_lai -> find()
            # None nhung van la noi ky -> van la cau hoi so lieu. Khong dung co_thoi_gian(): ma "Q5-Q6" cung la
            # hoi_lai, "model cua toi la Q5-Q6" van phai la cau khai.
            if any(e["key"] == "mot_phan_ky" or e.get("nhom") == "roi" for e in _te.hieu_thoi_gian(x)):
                return None
        except Exception:
            pass
        nha_may = None
        if loai == "factory":
            x = re.sub(r"^nh[àa]\s+m[áa]y\s+", "", x).strip()
            nha_may = x.upper() if _la_nha_may(x.upper()) else None
            return {"hanh_dong": "khai", "loai": loai, "x": x, "nha_may": nha_may}
        d = _DUOI_NM.search(x)
        if d and d.start() > 0 and _la_nha_may(d.group("fc").upper()):
            nha_may = d.group("fc").upper()
            x = x[:d.start()].strip()
        if not x:
            return None
        return {"hanh_dong": "khai", "loai": loai, "x": x, "nha_may": nha_may}
    return None


# --------------------------------------------------------------------------------------------- kiem ma
_TU_LOAI_DAU = {"line": re.compile(r"^(?:day chuyen|chuyen|line)\s+"), "model": re.compile(r"^(?:ma model|model)\s+")}


def _khoa_so(loai: str, v: Any) -> str:
    from app.planner.ten_goi_map import chuan

    k = chuan(v)
    rx = _TU_LOAI_DAU.get(loai)
    con = rx.sub("", k, count=1).strip() if rx else k
    return con or k


def kiem_ma(loai: str, gia_tri: Any, factory: Any = None) -> Dict[str, Any]:
    """Ma line/model khai co trong danh muc ten goi da duyet khong.

    {"ma", "factory"} dung 1 ma | {"mo_ho": [(ma, ten)], "factory"} nhieu ma cung nha may |
    {"nhieu_nha_may": [routing...]} (khong biet nha may, ca hai co) | {"nha_may_khac": [routing...]} (khong co o nha
    may dang xet nhung co o nha may khac) | {} khong co. So khop NGUYEN cum (khong tim chuoi con): "rotor a xyz" khong
    phai "line rotor a"."""
    from app.planner import ten_goi_map
    from app.planner.factory_registry import api_code

    if loai not in KHOA_LOC:
        return {}
    k = _khoa_so(loai, gia_tri)
    if not k:
        return {}
    data = ten_goi_map._load()
    fac_api = api_code(str(factory)) if factory else ""
    cac_nm = [fac_api] if fac_api else sorted(data)

    def _tim(nm: str) -> List[Tuple[str, str]]:
        hits: List[Tuple[str, str]] = []
        for _ten, muc in data.get(nm, []):
            for it in muc:
                if it["loai"] != loai or not it["ma"]:
                    continue
                if k in (_khoa_so(loai, it["ma"]), _khoa_so(loai, it["ten_goi"]), _khoa_so(loai, it["ten_danh_muc"])):
                    o = (it["ma"], it["ten_danh_muc"] or it["ten_goi"])
                    if all(o[0] != h[0] for h in hits):
                        hits.append(o)
        return hits

    theo_nm = {nm: _tim(nm) for nm in cac_nm}
    co = {nm: h for nm, h in theo_nm.items() if h}
    if not co:
        if fac_api:
            khac = [_API_VE_KHOA.get(nm, nm) for nm in sorted(data) if nm != fac_api and _tim(nm)]
            if khac:
                return {"nha_may_khac": khac}
        return {}
    if len(co) > 1:
        return {"nhieu_nha_may": [_API_VE_KHOA.get(nm, nm) for nm in sorted(co)]}
    nm, hits = next(iter(co.items()))
    fac_luu = str(factory).strip().upper() if factory else _API_VE_KHOA.get(nm, nm)
    if len(hits) > 1:
        return {"mo_ho": hits, "factory": fac_luu}
    return {"ma": hits[0][0], "factory": fac_luu}


def ma_go_thang(text: Any, loai: str, factory: Any) -> List[str]:
    """Ma line/model nguoi dung NEU RO trong cau (ma go thang, ten goi da duyet) — thang ho so."""
    from app.planner import ten_goi_map
    from app.planner.factory_registry import api_code
    from app.planner.scope_filters import extract_multi_codes

    khoa = KHOA_LOC.get(loai)
    if not khoa:
        return []
    raw = str(text or "")[:ten_goi_map.MAX_KY_TU]
    out: List[str] = []
    if loai == "line":
        out += extract_multi_codes(raw, toi_thieu=1).get("lineCode", [])
    if factory:
        try:
            out += [v for kk, v in ten_goi_map.tim_ten_goi(raw, factory).get("filters", {}).items() if kk == khoa]
        except Exception:
            pass
        s = ten_goi_map.chuan(raw)
        for _ten, muc in ten_goi_map._load().get(api_code(str(factory)), []):
            for it in muc:
                if it["loai"] == loai and it["ma"] and ten_goi_map._co_trong_cau(it["ma"], s):
                    out.append(it["ma"])
    return list(dict.fromkeys(str(x).upper() for x in out if x))


# --------------------------------------------------------------------------------------------- DB
def hop_le_user_id(u: Any) -> Optional[str]:
    """Cung luat POST /feedback: chuoi, <= 100 ky tu, khong NUL, ma hoa UTF-8 duoc, khong rong theo mat nguoi."""
    if not isinstance(u, str) or "\x00" in u or len(u) > USER_ID_MAX:
        return None
    try:
        u.encode("utf-8")
    except UnicodeEncodeError:
        return None
    if all(ch.isspace() or unicodedata.category(ch) in ("Cf", "Cc", "Zs", "Zl", "Zp") for ch in u):
        return None
    return u


async def _voi_db(fn) -> Tuple[bool, Any]:
    """(True, ket qua) | (False, None) khi DB tat / loi / cham. Ho so hong KHONG duoc lam hong cau hoi."""
    from app.models.database import get_db_session

    async def _chay():
        async with get_db_session() as db:
            if db is None:
                return False, None
            return True, await fn(db)

    try:
        return await asyncio.wait_for(_chay(), DB_TIMEOUT_S)
    except Exception as e:  # noqa: BLE001
        logger.warning("[CaNhan] khong doc/ghi duoc ho so: %s", type(e).__name__)
        return False, None


def _dict(row) -> Dict[str, Any]:
    return {"factory_code": row.factory_code, "line_code": row.line_code, "model_code": row.model_code,
            "updated_at": row.updated_at}


async def doc(user_id: str) -> Tuple[bool, Optional[Dict[str, Any]]]:
    from sqlalchemy import select
    from app.models.conversation import UserProfile

    async def _f(db):
        row = (await db.execute(select(UserProfile).where(UserProfile.user_id == user_id))).scalars().first()
        return _dict(row) if row is not None else None

    return await _voi_db(_f)


async def ghi(user_id: str, ho_so: Dict[str, Any]) -> bool:
    """Ghi de ca ba truong (upsert nguyen tu theo khoa chinh user_id)."""
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from app.models.conversation import UserProfile

    vals = {c: ho_so.get(c) for c in ("factory_code", "line_code", "model_code")}
    now = datetime.utcnow()

    async def _f(db):
        stmt = pg_insert(UserProfile).values(user_id=user_id, updated_at=now, **vals)
        stmt = stmt.on_conflict_do_update(index_elements=[UserProfile.user_id], set_=dict(vals, updated_at=now))
        await db.execute(stmt)
        return True

    ok, _ = await _voi_db(_f)
    return ok


async def xoa(user_id: str) -> bool:
    from sqlalchemy import delete
    from app.models.conversation import UserProfile

    async def _f(db):
        await db.execute(delete(UserProfile).where(UserProfile.user_id == user_id))
        return True

    ok, _ = await _voi_db(_f)
    return ok


def gop_ho_so(cu: Optional[Dict[str, Any]], loai: str, ma: Optional[str], factory: Optional[str]) -> Tuple[Dict[str, Any], List[str]]:
    """Ho so moi sau khi dat (ma=None: xoa) mot truong + danh sach truong bi bo theo.

    Line/model kiem theo nha may cua ho so: doi nha may thi bo line/model cu (thuoc nha may khac, dung tiep se loc
    ma TMS tren du lieu DJVN). Bo nha may thi bo ca line/model (khong con biet chung thuoc dau)."""
    from app.planner.factory_registry import api_code

    hs = {c: (cu or {}).get(c) for c in ("factory_code", "line_code", "model_code")}
    bo: List[str] = []
    if loai == "factory":
        doi = (ma is None) or (hs["factory_code"] and api_code(hs["factory_code"]) != api_code(ma))
        if doi:
            for l in ("line", "model"):
                if hs[COT[l]]:
                    bo.append(l)
                    hs[COT[l]] = None
        hs["factory_code"] = ma
        return hs, bo
    if ma is None:
        hs[COT[loai]] = None
        return hs, bo
    if factory and hs["factory_code"] and api_code(hs["factory_code"]) != api_code(factory):
        khac = "model" if loai == "line" else "line"
        if hs[COT[khac]]:
            bo.append(khac)
            hs[COT[khac]] = None
    if factory:
        hs["factory_code"] = factory
    hs[COT[loai]] = ma
    return hs, bo


# --------------------------------------------------------------------------------------------- cau tra loi
def _vi(locale: Any) -> bool:
    return str(locale or "vi").lower().startswith("vi")


def mo_ta_ho_so(hs: Optional[Dict[str, Any]], locale: Any) -> str:
    from app.planner.factory_registry import display_name

    hs = hs or {}
    vi = _vi(locale)
    chua = "(chưa khai)" if vi else "(not set)"
    fac = display_name(hs.get("factory_code")) if hs.get("factory_code") else chua
    if vi:
        return "nhà máy **%s** · chuyền **%s** · model **%s**" % (fac, hs.get("line_code") or chua,
                                                                  hs.get("model_code") or chua)
    return "factory **%s** · line **%s** · model **%s**" % (fac, hs.get("line_code") or chua,
                                                           hs.get("model_code") or chua)


def _vi_du_khai(loai: str, locale: Any) -> str:
    if _vi(locale):
        return {"line": "“chuyền của tôi là line rotor a” (hoặc mã, ví dụ “chuyền của tôi là RA01 ở TMS”)",
                "model": "“model của tôi là ROTOR BELL” (hoặc mã, ví dụ “model của tôi là 10101-R01 ở TMS”)",
                "factory": "“nhà máy của tôi là TMS”"}[loai]
    return {"line": "\"my line is line rotor a\" (or a code, e.g. \"my line is RA01 at TMS\")",
            "model": "\"my model is ROTOR BELL\" (or a code, e.g. \"my model is 10101-R01 at TMS\")",
            "factory": "\"my factory is TMS\""}[loai]


async def xu_ly_khai_bao(kb: Dict[str, Any], user_id: Any, nha_may_biet: Optional[str], locale: Any) -> Dict[str, Any]:
    """Cau tra loi CO DINH cho cau khai/quen/xem (khong qua LLM). {"text", "clarify": bool}.

    Quyen o nha may khac (truoc khi goi y "ten nay co o nha may X", luat chu SP 16/10) theo NGUOI HOI DA KHAI
    (thuc_the.nha_may_co_quyen doc auth_plan.token_nguoi_hoi; BAI 54 v5 bo tham so token). Khong token / khong xac
    nhan duoc -> khong neu nha may khac.

    nha_may_biet: nha may cua request / phien (app tra). Thu tu cho cau khai line/model: nha may trong cau >
    request/phien > nha may ho so > tim ca hai nha may."""
    from app.planner.factory_registry import display_name

    vi = _vi(locale)
    uid = hop_le_user_id(user_id)
    if not uid:
        return {"clarify": False, "text": (
            "Sun chưa biết bạn là ai (thiếu userId) nên chưa lưu/đọc được hồ sơ cá nhân. Bạn cứ ghi rõ mã line / "
            "model / nhà máy ngay trong câu hỏi nhé." if vi else
            "Sun does not know who you are (no userId), so it cannot save or read your profile. Please name the "
            "line / model / factory in your question.")}
    ok, cu = await doc(uid)
    if not ok:
        return {"clarify": False, "text": (
            "Sun chưa đọc/ghi được hồ sơ cá nhân lúc này. Bạn thử lại sau, hoặc ghi rõ mã line / model / nhà máy "
            "ngay trong câu hỏi." if vi else
            "Sun cannot read or save your profile right now. Try again later, or name the line / model / factory "
            "in your question.")}
    hd, loai = kb.get("hanh_dong"), kb.get("loai")
    if hd == "xem":
        return {"clarify": False, "text": ("Hồ sơ của bạn: " if vi else "Your profile: ") + mo_ta_ho_so(cu, locale)}
    if hd == "quen":
        if loai is None:
            if not await xoa(uid):
                return {"clarify": False, "text": "Sun chưa xoá được hồ sơ lúc này, bạn thử lại sau." if vi else
                        "Sun could not delete your profile right now; try again later."}
            return {"clarify": False, "text": "Đã xoá hồ sơ cá nhân của bạn." if vi else "Your profile was deleted."}
        hs, bo = gop_ho_so(cu, loai, None, None)
        if not await ghi(uid, hs):
            return {"clarify": False, "text": "Sun chưa lưu được lúc này, bạn thử lại sau." if vi else
                    "Sun could not save right now; try again later."}
        ten = _TEN_LOAI[loai][0 if vi else 1]
        msg = ("Đã quên %s của bạn." % ten) if vi else ("Forgot your %s." % ten)
        if bo:
            msg += (" Bỏ luôn %s vì thuộc nhà máy cũ." % ", ".join(_TEN_LOAI[b][0] for b in bo) if vi else
                    " Also cleared %s (it belonged to that factory)." % ", ".join(_TEN_LOAI[b][1] for b in bo))
        return {"clarify": False, "text": msg + ("\nHồ sơ hiện tại: " if vi else "\nCurrent profile: ")
                + mo_ta_ho_so(hs, locale)}

    # khai
    x = kb.get("x") or ""
    if loai == "factory":
        fac = kb.get("nha_may")
        if not fac:
            return {"clarify": True, "text": (
                "Mình không biết nhà máy “%s”. Sun đọc được TMS và DJVN (và FAC01_CLOUD, DJVN1_CLOUD). "
                "Bạn khai lại, ví dụ %s." % (x, _vi_du_khai("factory", locale)) if vi else
                "Unknown factory \"%s\". Sun covers TMS and DJVN (plus FAC01_CLOUD, DJVN1_CLOUD). Try %s."
                % (x, _vi_du_khai("factory", locale)))}
        hs, bo = gop_ho_so(cu, "factory", fac, None)
        ma = fac
    else:
        fac_goi_y = kb.get("nha_may") or nha_may_biet or (cu or {}).get("factory_code")
        r = kiem_ma(loai, x, fac_goi_y)
        if not fac_goi_y and (r.get("nhieu_nha_may") or r.get("factory")):
            # Luat chu SP 16/10: chua biet nha may nao (cau / request / phien / ho so deu khong co) ma ten tim
            # thay o nha may nao do -> chi neu / luu khi nguoi hoi CO QUYEN o do. Nhieu nha may: chi liet ke nha
            # may co quyen, con mot -> nhanh mot nha may (mo ho thi van hoi); khong con -> "khong thay", khong lo
            # ten nha may / ma.
            from app.planner import thuc_the as _tt
            from app.planner.factory_registry import api_code as _api

            duoc = set(await _tt.nha_may_co_quyen(""))
            if r.get("nhieu_nha_may"):
                con = [k for k in r["nhieu_nha_may"] if _api(k) in duoc]
                if len(con) == 1:
                    r = kiem_ma(loai, x, con[0])
                elif not con:
                    r = {}
                else:
                    r = dict(r, nhieu_nha_may=con)
            elif _api(str(r.get("factory") or "")) not in duoc:
                r = {}
        ten = _TEN_LOAI[loai][0 if vi else 1]
        if r.get("mo_ho"):
            lst = "\n".join("• **%s** — %s" % (m, t) for m, t in r["mo_ho"])
            return {"clarify": True, "text": (
                "“%s” ứng với %d mã ở %s — bạn khai lại bằng đúng mã, ví dụ “%s của tôi là %s”:\n%s"
                % (x, len(r["mo_ho"]), display_name(r["factory"]), ten, r["mo_ho"][0][0], lst) if vi else
                "\"%s\" matches %d codes at %s — declare the exact code, e.g. \"my %s is %s\":\n%s"
                % (x, len(r["mo_ho"]), display_name(r["factory"]), ten, r["mo_ho"][0][0], lst))}
        if r.get("nhieu_nha_may"):
            nm = " / ".join(r["nhieu_nha_may"])
            return {"clarify": True, "text": (
                "“%s” có ở cả %s — bạn khai kèm nhà máy, ví dụ “%s của tôi là %s ở %s”." % (
                    x, nm, ten, x, r["nhieu_nha_may"][0]) if vi else
                "\"%s\" exists at %s — add the factory, e.g. \"my %s is %s at %s\"." % (
                    x, nm, ten, x, r["nhieu_nha_may"][0]))}
        if not r.get("ma"):
            o_dau = (" ở %s" % display_name(fac_goi_y)) if (vi and fac_goi_y) else (
                (" at %s" % display_name(fac_goi_y)) if fac_goi_y else "")
            msg = ("Sun không tìm thấy %s “%s”%s trong danh mục tên gọi đã duyệt nên chưa lưu." % (ten, x, o_dau)
                   if vi else "Sun cannot find %s \"%s\"%s in the approved name list, so nothing was saved."
                   % (ten, x, o_dau))
            khac = []
            if r.get("nha_may_khac"):
                # Luat chu SP 16/10: chi neu nha may khac khi nguoi hoi CO QUYEN o do (cung co che voi
                # _kiem_ma_go); khong quyen -> chi "khong thay o nha may dang dung", khong lo ten nha may.
                from app.planner import thuc_the as _tt
                from app.planner.factory_registry import api_code as _api

                duoc = set(await _tt.nha_may_co_quyen(_api(str(fac_goi_y or ""))))
                khac = [k for k in r["nha_may_khac"] if _api(k) in duoc]
            if khac:
                r = dict(r, nha_may_khac=khac)
                msg += (" Tên này có ở %s — nếu bạn thuộc nhà máy đó, thêm “ở %s” vào câu khai." % (
                    " / ".join(r["nha_may_khac"]), r["nha_may_khac"][0]) if vi else
                    " It exists at %s — if that is your factory, add \"at %s\"." % (
                    " / ".join(r["nha_may_khac"]), r["nha_may_khac"][0]))
            return {"clarify": True, "text": msg}
        ma = r["ma"]
        hs, bo = gop_ho_so(cu, loai, ma, r["factory"])
    if not await ghi(uid, hs):
        return {"clarify": False, "text": "Sun chưa lưu được lúc này, bạn thử lại sau." if vi else
                "Sun could not save right now; try again later."}
    ten = _TEN_LOAI[loai][0 if vi else 1]
    msg = ("Đã lưu %s của bạn: **%s**." % (ten, display_name(ma) if loai == "factory" else ma) if vi else
           "Saved your %s: **%s**." % (ten, display_name(ma) if loai == "factory" else ma))
    if bo:
        msg += (" Bỏ %s cũ vì thuộc nhà máy khác." % ", ".join(_TEN_LOAI[b][0] for b in bo) if vi else
                " Cleared the old %s (other factory)." % ", ".join(_TEN_LOAI[b][1] for b in bo))
    msg += ("\nHồ sơ: " if vi else "\nProfile: ") + mo_ta_ho_so(hs, locale)
    if loai != "factory":
        msg += ("\nTừ giờ hỏi “sản lượng %s tôi tháng 8/2026” là Sun lọc theo %s. Câu nêu rõ mã khác thì Sun dùng mã "
                "trong câu." % (ten, ma) if vi else
                "\nNow \"my %s output in August 2026\" filters by %s. A code named in the question wins." % (ten, ma))
    return {"clarify": False, "text": msg}


# --------------------------------------------------------------------------------------------- dung trong cau hoi
def _hoi_lai(loai: str, ly_do: str, locale: Any, hs: Optional[Dict[str, Any]] = None,
             fac_cau: Optional[str] = None) -> Dict[str, Any]:
    from app.planner.factory_registry import display_name

    vi = _vi(locale)
    ten = _TEN_LOAI[loai][0 if vi else 1]
    vd = {"line": ("line RA01", "line RA01"), "model": ("model 10101-R01", "model 10101-R01"),
          "factory": ("TMS", "TMS")}[loai][0 if vi else 1]
    if ly_do == "khong_user":
        t = ("Sun chưa biết bạn là ai (thiếu userId) nên chưa hiểu “%s của tôi”. Bạn ghi rõ trong câu, ví dụ "
             "“sản lượng %s tháng 8/2026”." % (ten, vd) if vi else
             "Sun does not know who you are (no userId), so \"my %s\" is unknown. Name it, e.g. \"output of %s "
             "in August 2026\"." % (ten, vd))
    elif ly_do == "db":
        t = ("Sun chưa đọc được hồ sơ cá nhân lúc này nên chưa biết %s của bạn. Bạn ghi rõ trong câu, ví dụ "
             "“sản lượng %s tháng 8/2026”." % (ten, vd) if vi else
             "Sun cannot read your profile right now, so \"my %s\" is unknown. Name it, e.g. \"output of %s in "
             "August 2026\"." % (ten, vd))
    elif ly_do == "lech":
        t = ("%s của bạn (%s) thuộc nhà máy %s, còn câu đang hỏi %s. Bạn ghi rõ %s hoặc nhà máy giúp mình." % (
            ten.capitalize(), (hs or {}).get(COT[loai]), display_name((hs or {}).get("factory_code")),
            display_name(fac_cau), ten) if vi else
             "Your %s (%s) belongs to %s but the question is about %s. Please name the %s or the factory." % (
            ten, (hs or {}).get(COT[loai]), display_name((hs or {}).get("factory_code")), display_name(fac_cau), ten))
    else:
        t = ("Sun chưa biết %s của bạn. Bạn khai một lần bằng câu %s, rồi hỏi lại." % (ten, _vi_du_khai(loai, locale))
             if vi else "Sun does not know your %s yet. Declare it once with %s, then ask again."
             % (ten, _vi_du_khai(loai, locale)))
    return {"hoi_lai": t, "truong": loai}


def gop_vao_ten_goi(planner_request: Dict[str, Any], loc: Dict[str, Any]) -> None:
    """Ma ho so vao CUNG kenh ten goi (planner._merge_ten_goi). setdefault: ten goi da duyet neu trong cau ("line
    stator a") giu nguyen. _ca_nhan danh dau khoa den tu ho so de planner thay gia tri LLM tu dat ("toi")."""
    tg = dict(planner_request.get("_ten_goi") or {}) if isinstance(planner_request.get("_ten_goi"), dict) else {}
    for k, v in (loc or {}).items():
        tg.setdefault(k, v)
    planner_request["_ten_goi"] = tg
    planner_request["_ca_nhan"] = sorted(loc or {})


async def ap_dung(text: Any, user_id: Any, fc_cau: Optional[str], fc_ngu_canh: Optional[str],
                  locale: Any) -> Dict[str, Any]:
    """Ho so cho MOT cau hoi so lieu.

    {} = khong lien quan (giu nguyen hanh vi cu) | {"hoi_lai", "truong"} = hoi lai, khong goi MES |
    {"factory": F (dat vao context) hoac None, "loc": {khoa: ma}, "ghi_chu": [(vi, en)]}.
    Doc DB CHI khi cau co cum ca nhan hoac khong co nha may nao (nha may mac dinh)."""
    from app.planner.factory_registry import api_code, display_name

    loai_cau = tim_cum_ca_nhan(text)
    fac = fc_cau or fc_ngu_canh
    if not loai_cau and fac:
        return {}
    uid = hop_le_user_id(user_id)
    ok, hs = (await doc(uid)) if uid else (True, None)
    hs = hs or {}
    if not loai_cau:
        if hs.get("factory_code"):
            f = hs["factory_code"]
            return {"factory": f, "loc": {}, "ghi_chu": [(
                "Câu không nêu nhà máy — Sun dùng nhà máy mặc định trong hồ sơ của bạn: %s." % display_name(f),
                "No factory in the question — Sun used the default factory from your profile: %s." % display_name(f))]}
        return {}
    ly_do = "khong_user" if not uid else ("db" if not ok else "chua_khai")
    out: Dict[str, Any] = {"factory": None, "loc": {}, "ghi_chu": []}
    if "factory" in loai_cau and not fc_cau:
        if not hs.get("factory_code"):
            return _hoi_lai("factory", ly_do, locale)
        fac = out["factory"] = hs["factory_code"]
        out["ghi_chu"].append(("Nhà máy của bạn: %s (theo hồ sơ cá nhân)." % display_name(fac),
                               "Your factory: %s (from your profile)." % display_name(fac)))
    if not fac and hs.get("factory_code"):
        # Ca khi cau neu ma line thang ("line CA01 thay cho chuyen toi"): khong nha may nao -> mac dinh ho so
        fac = out["factory"] = hs["factory_code"]
        out["ghi_chu"].append((
            "Câu không nêu nhà máy — Sun dùng nhà máy mặc định trong hồ sơ của bạn: %s." % display_name(fac),
            "No factory in the question — Sun used the default factory from your profile: %s." % display_name(fac)))
    for loai in ("line", "model"):
        if loai not in loai_cau:
            continue
        khoa, v = KHOA_LOC[loai], hs.get(COT[loai])
        go = ma_go_thang(text, loai, fac or hs.get("factory_code"))
        if go:
            # Ma neu ro thang ho so. Van dua ma ho so xuong (cung nha may) de planner setdefault: ma trong cau giu.
            if v and go != [v]:
                out["ghi_chu"].append((
                    "Câu nêu %s %s — Sun dùng mã này, không dùng %s trong hồ sơ (%s)." % (
                        _TEN_LOAI[loai][1], ", ".join(go), _TEN_LOAI[loai][0], v),
                    "The question names %s %s — Sun used it instead of your profile %s (%s)." % (
                        _TEN_LOAI[loai][1], ", ".join(go), _TEN_LOAI[loai][1], v)))
            if v and (not fac or api_code(fac) == api_code(hs.get("factory_code"))):
                out["loc"][khoa] = v
            continue
        if not v:
            return _hoi_lai(loai, ly_do, locale)
        if fac and api_code(fac) != api_code(hs.get("factory_code")):
            return _hoi_lai(loai, "lech", locale, hs=hs, fac_cau=fac)
        if not fac:
            fac = out["factory"] = hs.get("factory_code")
        out["loc"][khoa] = v
        out["ghi_chu"].append(("%s của bạn: %s (theo hồ sơ cá nhân)." % (_TEN_LOAI[loai][0].capitalize(), v),
                               "Your %s: %s (from your profile)." % (_TEN_LOAI[loai][1], v)))
    return out
