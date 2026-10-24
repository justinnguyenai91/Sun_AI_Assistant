"""B65-3b luot 2 — NGUONG GIA DINH theo hoi thoai (H53 / H50 / H51 / H52 / H54, chu SP 16-17/10/2026).

Nguoi dung noi "dat target OEE 95%", "neu target OEE la 95% thi bao nhieu line fail", "target loi 1.5%", "bo nguong"
-> MA tach lenh (regex, khong LLM), kiem so nguong theo SO CHI SO (config/danh_gia.yaml muc `chi_so`), luu vao
session_contexts.nguong_gia_dinh cua DUNG hoi thoai do (app.py), ap cho moi nha may trong hoi thoai.

Vi sao khong de LLM doc so nguong: LLM tung tu doc "95" thanh 0,95 / tu dem line fail tren bang nha may cu (ca 7384).
Khong ro chi so / don vi / so -> HOI LAI, khong luu gi (khong doan). Cau tra loi tren bang do MA dem
(nhan_dinh.dem_theo_nguong), LLM khong tham gia.
Chi dung stdlib. Dau vao rac khong nem loi.
"""
from __future__ import annotations

import logging
import math
import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

from app.ai import khung_tra_loi as ktl
from app.ai import nhan_dinh as N
from app.planner import chi_so
from app.planner import time_expressions as _te

logger = logging.getLogger(__name__)

CAU_TOI_DA = 400  # cau dai hon khong phai lenh dat nguong (ReDoS / dan ca bang vao) -> bo qua

# ------------------------------------------------------------------ chuan hoa
_KHONG_RONG = dict.fromkeys(map(ord, "​‌‍⁠﻿"), None)


def _chuan(s: Any) -> str:
    """Thuong, bo dau tieng Viet tung ky tu (giu nguyen Hangul), NFKC (so / % full-width), bo ky tu rong."""
    s = unicodedata.normalize("NFKC", str(s or "")).translate(_KHONG_RONG).lower()
    out = []
    for ch in s:
        if "가" <= ch <= "힣":
            out.append(ch)
            continue
        if ch == "đ":
            out.append("d")
            continue
        if ch.isspace():
            out.append(" ")
            continue
        out.append("".join(c for c in unicodedata.normalize("NFD", ch) if not unicodedata.combining(c)) or ch)
    return "".join(out)


# ------------------------------------------------------------------ ten chi so
# (bi danh da chuan hoa, chi so, loai). loai: "" = ro; "mo_loi" = "loi"/"defect" tron (ty le hay so luong do don vi
# quyet); "can_pt" = chi nhan khi co "%" ("ke hoach 5000" la so KH, khong phai ty le dat).
_BI_DANH_TAY: List[Tuple[str, str, str]] = [
    ("ty le dat ke hoach", "plan_attainment", ""), ("ti le dat ke hoach", "plan_attainment", ""),
    ("dat ke hoach", "plan_attainment", ""), ("plan attainment", "plan_attainment", ""),
    ("attainment", "plan_attainment", ""), ("계획 달성률", "plan_attainment", ""), ("계획달성률", "plan_attainment", ""),
    ("달성률", "plan_attainment", ""), ("ke hoach", "plan_attainment", "can_pt"), ("plan", "plan_attainment", "can_pt"),
    ("ty le loi", "defect", ""), ("ti le loi", "defect", ""), ("defect rate", "defect", ""), ("불량률", "defect", ""),
    ("so loi", "so_loi", ""), ("so luong loi", "so_loi", ""), ("defect count", "so_loi", ""),
    ("number of defects", "so_loi", ""), ("불량 수", "so_loi", ""), ("불량수", "so_loi", ""),
    ("loi", "defect", "mo_loi"), ("defects", "defect", "mo_loi"), ("defect", "defect", "mo_loi"),
    ("불량", "defect", "mo_loi"), ("ppm", "defect_ppm", ""),
    ("yield", "yield", ""), ("ty le hang tot", "yield", ""), ("수율", "yield", ""),
    ("oee", "oee", ""), ("availability", "oa", ""), ("oa", "oa", ""), ("가동률", "oa", ""),
    ("performance", "op", ""), ("hieu suat", "op", ""), ("op", "op", ""), ("quality rate", "oq", ""), ("oq", "oq", ""),
    ("san luong", "san_luong", ""), ("output", "san_luong", ""), ("생산량", "san_luong", ""),
    ("nang suat", "nang_suat", ""), ("productivity", "nang_suat", ""), ("생산성", "nang_suat", ""),
    ("cycle time", "cycle", ""), ("cycle", "cycle", ""), ("사이클 타임", "cycle", ""),
    ("tact time", "tact", ""), ("takt time", "tact", ""), ("tact", "tact", ""), ("takt", "tact", ""),
    ("thoi gian dung", "phut_dung", ""), ("phut dung", "phut_dung", ""), ("dung may", "phut_dung", ""),
    ("downtime", "phut_dung", ""), ("비가동", "phut_dung", ""), ("so lan dung", "so_lan_dung", ""),
    ("ton kho", "ton_kho", ""), ("inventory", "ton_kho", ""), ("stock", "ton_kho", ""), ("재고", "ton_kho", ""),
    ("pass rate", "pass_rate", ""), ("phe pham", "scrap", ""), ("scrap", "scrap", ""),
    ("tien do", "tien_do_po", ""), ("ty le dap ung", "fulfillment", ""), ("fulfillment", "fulfillment", ""),
]


def _bi_danh() -> List[Tuple[str, str, str]]:
    """Bi danh tay + ten_vi / ten_en / khoa cua moi chi so trong so (chi so moi them vao YAML tu nhan duoc ten).
    Chi so tay tro toi khong con trong so -> bo (so la nguon duy nhat)."""
    so_ = chi_so.SO
    out: Dict[str, Tuple[str, str, str]] = {}
    for b, k, loai in _BI_DANH_TAY:
        if k in so_:
            out.setdefault(b, (b, k, loai))
    for k, m in so_.items():
        for ten in (m.get("ten_vi"), m.get("ten_en"), k.replace("_", " ")):
            b = _chuan(ten).strip()
            if len(b) >= 3:
                out.setdefault(b, (b, k, ""))
    # Dai truoc: "ty le loi" phai thang "loi", "so loi" thang "loi"
    return sorted(out.values(), key=lambda x: -len(x[0]))


def _ranh(b: str) -> str:
    # Chu Latin can ranh gioi tu ("op" trong "shop" khong phai OP); Hangul khong (tro tu dinh lien sau)
    e = re.escape(b)
    return e if re.search(r"[가-힣]", b) else r"(?<![a-z0-9])" + e + r"(?![a-z0-9])"


def _tim_chi_so(s: str) -> List[Dict[str, Any]]:
    """Moi lan nhac ten chi so (vi tri, chi so, loai), khong chong lan (ten dai thang)."""
    da: List[Tuple[int, int]] = []
    out = []
    for b, k, loai in _bi_danh():
        for m in re.finditer(_ranh(b), s):
            a, z = m.span()
            if any(a < z2 and a2 < z for a2, z2 in da):
                continue
            da.append((a, z))
            out.append({"dau": a, "cuoi": z, "chi_so": k, "loai": loai, "bi_danh": b})
    return sorted(out, key=lambda x: x["dau"])


# ------------------------------------------------------------------ tu khoa
_KW = r"(?:target|nguong|muc tieu|chi tieu|threshold|goal|kpi|목표|기준)"
_KW_RE = re.compile(r"(?<![a-z])(?:target|nguong|muc tieu|chi tieu|threshold|goal|kpi)s?(?![a-z])|목표|기준")
_FAIL_RE = re.compile(r"(?<![a-z])(?:fail(?:ed|s)?|khong dat|pass(?:ed)?|truot)(?![a-z])|미달|불합격")
_DAT_RE = re.compile(r"(?<![a-z])(?:dat|set|doi|chinh|sua|lay|change|update)(?![a-z])|설정|변경")
# Lenh ghi (dat / doi / bo) bi phu dinh -> KHONG thi hanh (khong luu / xoa nguoc y nguoi dung).
# Kiem tren chuoi CON DAU: bo dau thi "khong đạt" (fail) trung "khong đặt" (khong dat lenh).
_DONG_TU_GHI_CO_DAU = r"(?:đặt|đổi|chỉnh|sửa|lưu|bỏ|xoá|xóa|huỷ|hủy|gỡ|set|thiết lập)"
_PHU_DINH_CO_DAU_RE = re.compile(
    r"(?<![^\W\d_])(?:không|chưa|đừng|chớ|chẳng|ko|hông|khỏi)\s+(?:(?:cần|muốn|nên|phải|hãy|được|có|"
    r"bao giờ|thèm|từng|nghĩ|nghĩ là|thấy|cho là|là)\s+)*" + _DONG_TU_GHI_CO_DAU + r"(?![^\W\d_])")
# Ban khong dau: dong tu khong nhap nhang (doi / sua / luu / bo / xoa...) hoac co chu dem (khong CAN dat)
_PHU_DINH_RE = re.compile(
    r"(?<![a-z])(?:khong|chua|dung|cho|chang|ko|hong|khoi)\s+(?:(?:can|muon|nen|phai|hay|duoc|co|bao gio|them|tung|nghi|"
    r"nghi la|thay|cho la)\s+)+"
    r"(?:dat|doi|chinh|sua|luu|bo|xoa|huy|go|set)(?![a-z])"
    r"|(?<![a-z])(?:khong|chua|dung|cho|chang|ko|hong|khoi)\s+(?:doi|chinh|sua|luu|bo|xoa|huy|go|set)(?![a-z])"
    r"|(?<![a-z])dung\s+(?:co\s+)?dat(?![a-z])"
    r"|(?:\bnot|n'?t|\bnever|\bno need to)\s+(?:be\s+|to\s+|ever\s+|been\s+)?(?:set|saved?|change[ds]?|"
    r"updated?|removed?|clear(?:ed)?|reset|deleted?|drop(?:ped)?|cancel(?:led|ed)?|forget|unset)(?![a-z])"
    r"|설정하지|하지\s*마|말아|마세요|마라|안\s*(?:해|함|하|돼|설정|바꿔|바꾸|변경|삭제|지워|지우|없애|해제)"
    r"|(?:삭제|해제|변경|지우|없애|취소)\S*지\s*(?:마|않)")
# Ke lai qua khu ("hom qua toi da dat...", "I have set...", "설정했어") -> khong phai lenh
_QUA_KHU_RE = re.compile(
    r"(?<![^\W\d_])(?:đã|vừa|từng|lỡ)\s+(?:(?:từng|mới|lỡ|có)\s+)*" + _DONG_TU_GHI_CO_DAU + r"(?![^\W\d_])"
    r"|\b(?:have|has|had|already)\s+(?:already\s+|just\s+|ever\s+)?(?:set|saved|changed|updated|removed|cleared|"
    r"deleted)\b|\b(?:was|were)\s+(?:already\s+)?set\b"
    r"|(?:설정|삭제|해제|변경)(?:했|한\s*적|하였)")
# Cau XIN Y KIEN ve chinh lenh ghi ("co nen dat ... khong?", "should I set ...?", "설정할까요?") -> khong thi hanh.
# Khac cau dieu kien / dem (H53 "neu ... thi bao nhieu line fail?" van luu) va menh lenh ro ("hay dat", "dat giup").
_HOI_RE = re.compile(
    r"\?\s*$|(?<![^\W\d_])(?:không|ko|chưa|nhỉ|hả|chứ|hông)\s*[.!]*\s*$"
    r"|(?<![^\W\d_])(?:có nên|nên không|hợp lý|được không|ổn không)(?![^\W\d_])"
    r"|^\s*(?:should|shall|can|could|would|do|does|is|are|will|may)\s|\b(?:should|shall|can|could|may)\s+(?:i|we)\b"
    r"|\bis\s+it\b|\bdo\s+you\s+think\b|까요|나요|할까|을까|괜찮|맞나")
_DIEU_KIEN_RE = re.compile(
    r"(?<![^\W\d_])(?:nếu|neu|giả sử|if|thì|thi|then|bao nhiêu|bao nhieu|mấy|may line|how many|which|nào|nao|"
    r"fail\w*|pass\w*|đạt|không đạt|khong dat|trượt)(?![^\W\d_])|면|몇|어느|미달|불합격")
_MENH_LENH_RE = re.compile(r"(?<![^\W\d_])(?:hãy|giúp|giùm|dùm|please|pls)(?![^\W\d_])|\bset\s+it\b"
                           # \uc8fc = "ju" (주세요 = xin hay); viet escape de grep B64-0 khong nham voi "tuan"
                           r"|해\s*줘|\uc8fc세요|하세요|해라")
# Dong tu dat ro trong cau co ten chi so + so ("đặt kế hoạch đạt 95%"): la lenh du thieu "target / nguong"
_DAT_RO_RE = re.compile(r"(?<![^\W\d_])(?:đặt|thiết lập|set)(?![^\W\d_])|설정")
# "khong dat target OEE 95%" go khong dau: khong đặt (khong lenh) hay khong đạt (fail)? -> khong doan
_NHAP_NHANG_RE = re.compile(r"(?<![^\W\d_])(?:không|khong|chưa|chua|ko)\s+dat\s+(?=\S)")
_BO_RE = re.compile(
    r"(?<![a-z])(?:bo|xoa|huy|go|go bo|thoi|khong dung|ngung dung)\s+(?:het\s+|ca\s+|cac\s+|moi\s+)?"
    r"(?:nguong|target|muc tieu|chi tieu)(?![a-z])"
    r"|(?<![a-z])(?:remove|clear|reset|delete|drop|cancel|forget|unset)\s+(?:the\s+|my\s+|all\s+|all\s+the\s+)?"
    r"(?:thresholds?|targets?)(?![a-z])"
    r"|(?:목표|기준)\S*\s*(?:해제|삭제|취소|없애|지워|초기화)")
_XEM_RE = re.compile(r"(?<![a-z])(?:nguong|threshold)s?(?![a-z]).{0,30}(?<![a-z])(?:dang|hien tai|hien|nao|gi|"
                     r"bao nhieu|what|current|which|la sao)(?![a-z])|기준.{0,10}(?:뭐|무엇|현재|어떻게)"
                     r"|(?:what|which|current)\s+(?:is\s+)?(?:the\s+|my\s+)?thresholds?")
# Cau neu nha may rieng -> la cau du lieu moi (planner truy van), khong tra tren bang cu.
# Ky/moc thoi gian doc bang time_expressions (B64-0: khong regex thoi gian ngoai trung tam).
_NHA_MAY_RE = re.compile(r"(?<![a-z0-9])(?:tms|djvn1?|fac01)(?![a-z0-9])")

# So: 95 | 95% | 95,5% | 0.95 | 1.200 pcs | -5. Khong lay so dinh vao '/' ':' (ngay, gio).
_SO_RE = re.compile(r"(?<![\d/:.,])(-?\s?\d+(?:[.,]\d+)*)(?![\d/:])\s*(%|phan tram|percent|pcs|cai|chiec|ea|ppm|units?|kg|개|"
                    r"phut|minutes?|mins?|gio|hours?|giay|seconds?|lan|times)?(?![a-z])")
# Chu dem giua ten chi so va so: "OEE la 95%", "OEE target to 95%", "OEE 목표를 95%로"
_NOI_RE = re.compile(r"^(?:[\s:=≥≤<>]|" + _KW + r"|(?:la|o muc|muc|of|at|is|to|be|bang|toi thieu|toi da|it nhat|"
                     r"tren|duoi|cho|dat|set|min|max|minimum|maximum|khoang|chung|tam|around|about)(?![a-z])"
                     r"|을|를|로|은|는|이|가|으로|에|의)*")

_DV_CHU = {"%": "%", "phan tram": "%", "percent": "%", "pcs": "pcs", "cai": "pcs", "chiec": "pcs", "ea": "pcs",
           "unit": "pcs", "units": "pcs", "개": "pcs", "ppm": "ppm", "kg": "kg"}
_DV_DEM = ("pcs", "kg")
# Dong tu dat RO (tren chuoi con dau: "dat" khong dau co the la "đạt")
_DONG_TU_RO_RE = re.compile(r"(?<![^\W\d_])(?:đặt|đổi|chỉnh|sửa|lấy|set|change|update|use)(?![^\W\d_])|설정|변경|으로\s*하")


def _so_dem_tuyet_doi(m: Dict[str, Any]) -> bool:
    """"ke hoach target 5000 pcs": so dem (pcs / kg / EA / 개) hoac so lon khong kem % -> so KH / san luong tuyet doi
    trong cau hoi thuong, khong phai lenh dat nguong ty le. Chi so tuyet doi go ro ("target san luong 1.000.000 pcs",
    "so loi 50 pcs") van la nguong nguoi dung dat (H50) -> khong ap."""
    if m["loai"] == "mo_loi":
        return False
    if m["loai"] != "can_pt" and ((chi_so.SO.get(m["chi_so"]) or {}).get("don_vi") or "") != "%":
        return False
    so_txt, dv_txt = m["so"]
    dv = _DV_CHU.get(dv_txt or "", dv_txt)
    if dv == "%":
        return False
    if dv in _DV_DEM:
        return True
    v = _doc_so(so_txt, False) if so_txt != _SO_BAN else None
    return dv is None and v is not None and abs(v) >= 1000


def _doc_so(txt: str, phan_tram: bool) -> Optional[float]:
    """'95,5' -> 95.5; '1.200' (ty le khong co nhom nghin) -> 1.2 voi %, 1200 voi pcs. Khong ro -> None."""
    t = txt.replace(" ", "")
    if not phan_tram and re.fullmatch(r"-?\d{1,3}(?:[.,]\d{3})+", t):
        t = t.replace(".", "").replace(",", "")
    elif t.count(".") + t.count(",") > 1:
        return None  # "1.2.3" / "1,200.5": khong doan
    else:
        t = t.replace(",", ".")
    try:
        v = float(t)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


# Doan "giong so" ngay sau ten chi so; so ban = mu, hai dau cham lien, so cach so, khoang "90-95"
_TOK_SO_RE = re.compile(r"-?\s?\d[\d.,e+\-\s]*")
_SO_BAN_RE = re.compile(r"\d[.,]{2,}\d|\d(?:[.,]\d+)?e[+\-]?\d|\d\s+\d|\d\s*[+\-]\s*\d")
_SO_BAN = "?"  # _doc_so tra None -> _kiem hoi lai ly_do gia_tri


def _so_sau(s: str, z: int, gioi_han: int) -> Optional[Tuple[str, Optional[str]]]:
    """So ngay sau ten chi so (chi qua chu dem, khong qua chu khac) -> (chuoi so, don vi).
    So phai bat dau truoc ten chi so ke tiep; don vi duoc vuot qua ("loi 500 ppm": "ppm" vua la don vi vua la ten)."""
    doan = s[z:]
    m = _NOI_RE.match(doan[:max(0, gioi_han - z)])
    k = m.end() if m else 0
    ms = _SO_RE.match(doan, k)
    if not ms or z + ms.start(1) >= gioi_han:
        bd = _TOK_SO_RE.match(doan, k)
        if bd and z + k < gioi_han and _SO_BAN_RE.search(bd.group()):
            return _SO_BAN, None  # "9..5%" (regex khong khop tu dau so) -> hoi lai, khong bo qua am tham
        return None
    # So khong sach ("9.5e1%", "9 5%", "9..5%", "90-95%"): regex chi lay duoc mau "9" -> KHONG luu, hoi lai
    bd = _TOK_SO_RE.match(doan, k)
    if bd and _SO_BAN_RE.search(bd.group()):
        return _SO_BAN, None
    return ms.group(1), (ms.group(2) or None)


_HAY_RE = re.compile(r"(?<![a-z])(?:hay|hoac|or)(?![a-z])|또는|아니면")


def _hai_so(s: str, z: int, gioi_han: int) -> bool:
    # "OEE 90% hay 95%": hai so trong cung doan chi so, noi bang "hay / or" -> khong ro y, hoi lai
    doan = s[z:gioi_han]
    return len(list(_SO_RE.finditer(doan))) >= 2 and bool(_HAY_RE.search(doan))


def _so_truoc(s: str, a: int, tu: int) -> Optional[Tuple[str, Optional[str]]]:
    # "a 95% OEE target" / "95% cho OEE": chi nhan khi co "%" (so dung truoc ten de nham ngay / so line)
    m = re.search(r"(?<![\d/:.,])(\d+(?:[.,]\d+)?)\s*%\s*(?:cho\s+|for\s+|of\s+)?$", s[tu:a])
    return (m.group(1), "%") if m else None


# ------------------------------------------------------------------ phan tich lenh
def phan_tich(cau: Any) -> Optional[Dict[str, Any]]:
    """Lenh nguong trong cau, hoac None (khong phai lenh -> app.py di tiep nhu cu).

    {"loai": "dat", "muc": [{"chi_so", "nguong": {min|max}, "gia_tri", "don_vi"}], "du_lieu": bool}
    {"loai": "bo", "chi_so": [..] | None (= tat ca)}
    {"loai": "xem"}
    {"loai": "hoi_lai", "ly_do": ..., "chi_so": .., "gia_tri": ..}  (khong luu gi)
    {"loai": "khong_cham", "chi_so": ..}
    du_lieu = cau co ky / nha may rieng -> planner truy van moi; khong -> tra tren bang vua xem.
    """
    try:
        if isinstance(cau, str) and _mo_ho_khong_dau(cau):
            return None  # B84 s3: ghep khong dau, "dat" mo ho -> khong chac thi khong luu
        ghep = _bo_menh_ket_qua(cau) if isinstance(cau, str) else None
        if ghep:
            cau = ghep  # B84 s2: cau ghep -> chi phan lenh, so ket qua khong bao gio luu (lenh da tach, khong xet "ket qua" nua)
        r = _phan_tich(cau)
        if r and r.get("loai") in ("dat", "bo") and _xin_y_kien(cau):
            return None  # hoi y kien, khong ra lenh -> planner / chat tra loi, KHONG ghi ngu canh
        if r and r.get("loai") in ("dat", "hoi_lai") and not ghep and _cau_ket_qua(cau):
            return None  # B84: "line 2 đạt target OEE 90%" = ke ket qua, khong phai lenh dat nguong
        return r
    except Exception as e:  # noqa: BLE001 — nhan dien lenh hong thi coi nhu khong phai lenh
        logger.warning("nguong_gia_dinh.phan_tich loi (%s)", type(e).__name__)
        return None


def _xin_y_kien(cau: str) -> bool:
    a = unicodedata.normalize("NFKC", cau).translate(_KHONG_RONG).lower().strip()
    return bool(_HOI_RE.search(a)) and not _DIEU_KIEN_RE.search(a) and not _MENH_LENH_RE.search(a)


# B84: "đạt" (CON DAU) la dong tu KET QUA ("line 2 đạt / đã đạt / chưa đạt / không đạt target OEE 90%", "... đạt target 90%
# không?") -> cau ke / hoi ket qua, KHONG phai lenh dat nguong. Sau _chuan "đạt" = "đặt" = "dat" nen chi xet chuoi con dau;
# cau go khong dau ca cau ("line 2 dat target 90%") khong phan biet duoc -> giu hanh vi cu. Tru: ten chi so "đạt kế hoạch" /
# "tỷ lệ đạt"; cau co dong tu lenh ro (đặt / set / hãy / giúp ...); cau hoi DEM / LIET KE / DIEU KIEN dung nguong de cham
# ("không đạt target OEE 95% có mấy line", "theo ngưỡng OEE 90% thì line nào đạt") — lop H53 / 7383, van la "dat".
_DAT_KET_QUA_RE = re.compile(r"(?<![^\W\d_])(?<!tỷ lệ )(?<!tỉ lệ )(?<!ty le )đạt(?![^\W\d_])(?!\s*(?:được\s+)?(?:kế hoạch|kh)(?![^\W\d_]))"
                             # cung lop en / ko: "line 2 achieved / met / reached the OEE target 90%", "OEE 목표 90% 달성"
                             r"|(?<![^\W\d_])(?:achieved|achieves|met|meets|reached|reaches|exceeded|exceeds|missed|hit|hits|surpassed|surpasses|beat|beats)(?![^\W\d_])|달성(?!률)"
                             # B84 s3: "vuot" / 초과 cung la dong tu ket qua (gom tap dong tu ket qua o day, mot cho)
                             r"|(?<![^\W\d_])vượt(?![^\W\d_])|초과")
_CHAM_NHIEU_RE = re.compile(r"(?<![^\W\d_])(?:mấy|bao nhiêu|nào|những|liệt kê|đếm|nếu|giả sử|thì|how many|which|list|"
                            r"count|if)(?![^\W\d_])|몇|어느")


def _cau_ket_qua(cau: str) -> bool:
    a = unicodedata.normalize("NFKC", cau).translate(_KHONG_RONG).lower()
    if not _DAT_KET_QUA_RE.search(a):
        return False
    return not (_DONG_TU_RO_RE.search(a) or _MENH_LENH_RE.search(a) or _CHAM_NHIEU_RE.search(a))


# B84 s2: cau GHEP "line 2 reached OEE target 90%, set it to 95%": menh ket qua (co dong tu ket qua, KHONG co dong tu lenh)
# + menh lenh (co dong tu lenh + so). So KET QUA khong bao gio la nguong -> bo so o menh ket qua, chi phan tich phan lenh.
# Menh = tach theo , ; | truoc "set / please / hay / gio / now" | sau lien tu ko (-으니 / -니까 / -지만 ...).
# Khong co so o menh lenh ("đã đạt 90% rồi, chốt target 95%": "chốt / nâng" khong phai dong tu lenh ro) -> khong ap dung
# (van la cau ke -> None, khong luu). [NEN] hoi lai thay vi im lang: duong hoi lai chua co cho cau ke, de sau.
# B84 s3: tap dong tu LENH (mot cho): dong tu ro + nang / ha. Menh ket qua KET THUC o dong tu lenh dau tien, bat ke co dau
# cau / tu noi hay khong ("da dat OEE 90% roi dat target 95%", "da vuot OEE 90% nang target len 95%").
_LENH_RE = re.compile(r"(?<![^\W\d_])(?:nâng|hạ)(?![^\W\d_])")
_TU_NOI = r"rồi|roi|thì|thi|nên|nen|vậy|vay|và|va|nhưng|nhung|and|so|then|but"
_MENH_TACH_RE = re.compile(r"[,;]|(?=(?<![^\W\d_])(?:set|please|pls|hãy|giờ|now|đặt|nâng|hạ|" + _TU_NOI + r")(?![^\W\d_]))"
                           r"|(?<=으니)\s|(?<=니까)\s|(?<=지만)\s|(?<=는데)\s|(?<=고)\s|(?<=서)\s")
# go khong dau ca cau, hai menh "dat <so>" noi bang tu noi: "dat" la ket qua hay lenh khong phan biet duoc -> khong luu
# Theo LOP: "da dat <so>" roi mot dong tu lenh khong dau (khong bi , ; ngan) la du, bat ke tu noi o giua; cua so gioi han (ReDoS)
# B84b v2: so tren ban DA BO DAU + gop khoang trang (_mo_ho_khong_dau) -> menh lenh co dau ("sau đó tăng / đổi ...") va
# khoang trang thua cung mot lop; chi xet khi nguoi dung GO "da dat" khong dau (cau co dau "đã đạt" giu luong B84 s2).
_LENH_KHONG_DAU = r"dat|chot|tang|giam|nang|ha|set|doi|chinh"
_MO_HO_KHONG_DAU_RE = re.compile(r"(?<![a-z])da dat\b[^,;]{0,60}?\d[^,;]{0,60}?(?<![a-z])(?:" + _LENH_KHONG_DAU + r")\b[^,;]{0,60}\d")
# cau don "da dat <tu nguong> ... <so>" go khong dau: "đã đạt" (ket qua) hay "đã đặt" (da lam truoc do) — khong phai lenh moi
_DA_DAT_NGUONG_RE = re.compile(r"(?<![a-z])da dat (?:" + _KW + r")\b[^,;]{0,60}?\d")
# B84b v3: "đa dat" / "da đat" (chi go dau chu đ) van la go khong dau; "đat" dung mot minh khong tinh
_DA_DAT_GO_KHONG_DAU_RE = re.compile(r"(?<![^\W\d_])[dđ]a\s+[dđ]at(?![^\W\d_])")


def _mo_ho_khong_dau(cau: str) -> bool:
    a = unicodedata.normalize("NFKC", cau).translate(_KHONG_RONG).lower()
    if not _DA_DAT_GO_KHONG_DAU_RE.search(a):
        return False
    s = re.sub(r"\s+", " ", _chuan(cau))
    return bool(_MO_HO_KHONG_DAU_RE.search(s) or _DA_DAT_NGUONG_RE.search(s))
_SO_DON_VI_RE = re.compile(r"\d+(?:[.,]\d+)?\s*%?")
_SO_PCT_RE = re.compile(r"\d+(?:[.,]\d+)?\s*%")


def _bo_menh_ket_qua(cau: str) -> Optional[str]:
    """Cau ghep ket qua + lenh -> cau chi con phan lenh (kem ten chi so cua menh ket qua); khong ghep -> None."""
    a = unicodedata.normalize("NFKC", cau).translate(_KHONG_RONG).lower()
    if not _DAT_KET_QUA_RE.search(a):
        return None
    menh = [m.strip() for m in _MENH_TACH_RE.split(a) if m and m.strip()]
    la_lenh = lambda m: bool(_DONG_TU_RO_RE.search(m) or _MENH_LENH_RE.search(m) or _LENH_RE.search(m))  # noqa: E731
    kq = [m for m in menh if _DAT_KET_QUA_RE.search(m) and not la_lenh(m)]
    lenh = [m for m in menh if m not in kq and la_lenh(m) and _SO_DON_VI_RE.search(m)]
    if not kq or not lenh:
        return None
    lt = " ".join(lenh)
    try:
        r = _phan_tich(lt)
    except Exception:  # noqa: BLE001
        r = None
    if r and (r.get("loai") in ("dat", "bo") or (r.get("loai") == "hoi_lai" and r.get("ly_do") != "chi_so")):
        return lt  # menh lenh tu co ten chi so ("hay dat availability 95%, line 2 da dat OEE 90%") -> chi no
    # Menh lenh khong ten chi so ("set it to 95%"): chi so lay tu menh ket qua; THAY so ket qua bang so lenh (ten chi so
    # giu nguyen thu tu cau goc nen parser doc nhu cau thuong). So lay SAU dong tu lenh, khong bao gio so ket qua.
    so = _SO_PCT_RE.findall(lt) or _SO_DON_VI_RE.findall(lt)
    so = so[-1].strip()
    k = re.sub("달성[가-힣]*", " ", kq[0])  # duoi ko (-했으니) lam parser khong nhan ra cau thuong
    sub = _SO_PCT_RE.sub(so, k, count=1) if _SO_PCT_RE.search(k) else k + " " + so
    # thu lan luot: (1) cau ket qua voi so lenh; (2) ten chi so cua menh ket qua + menh lenh ("oee 목표 95%로 설정해줘");
    # (3) hoi lai neu (1) thieu chi so; (4) chi menh lenh. Khong cai nao nhan so ket qua.
    ghep_2 = _SO_DON_VI_RE.sub(" ", _DAT_KET_QUA_RE.sub(" ", re.sub("달성[가-힣]*", " ", kq[0]))) + " " + lt
    r1 = r2 = None
    try:
        r1, r2 = _phan_tich(sub), _phan_tich(ghep_2)
    except Exception:  # noqa: BLE001
        pass
    if r1 and r1.get("loai") == "dat":
        return sub
    if r2 and r2.get("loai") == "dat":
        return ghep_2
    if r1 and r1.get("loai") == "hoi_lai":
        return sub
    return lt


def _co_ky(cau: str) -> bool:
    try:
        return bool(_te.co_thoi_gian(cau))
    except Exception as e:  # noqa: BLE001 — doc ky hong thi coi nhu khong neu ky (tra tren bang cu / hoi lai)
        logger.warning("nguong_gia_dinh._co_ky loi (%s)", type(e).__name__)
        return False


def _nhap_nhang(co_dau: str, s: str, cs: List[Dict[str, Any]]) -> bool:
    """'khong dat' go khong dau, ngay truoc tu khoa nguong / ten chi so ("khong dat target OEE 95%")."""
    if not _NHAP_NHANG_RE.search(co_dau):
        return False
    dau_cs = {c["dau"] for c in cs}
    for m in re.finditer(r"(?<![a-z])(?:khong|chua|ko)\s+dat\s+", s):
        if m.end() in dau_cs or _KW_RE.match(s, m.end()):
            return True
    return False


def _phan_tich(cau: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(cau, str) or not cau.strip() or len(cau) > CAU_TOI_DA:
        return None
    s = _chuan(cau)
    cs = _tim_chi_so(s)
    co_dau = unicodedata.normalize("NFKC", cau).translate(_KHONG_RONG).lower()
    # Phu dinh truoc moi lenh ghi ("khong bo nguong" khong duoc xoa)
    if _PHU_DINH_CO_DAU_RE.search(co_dau) or _PHU_DINH_RE.search(s) or _QUA_KHU_RE.search(co_dau):
        return None
    if _BO_RE.search(s):
        ten = [c["chi_so"] for c in cs if c["loai"] != "can_pt"]
        return {"loai": "bo", "chi_so": sorted(set(ten)) or None}
    if _nhap_nhang(co_dau, s, cs):
        return None
    co_kw = bool(_KW_RE.search(s))
    co_fail = bool(_FAIL_RE.search(s))
    if not (co_kw or co_fail or (cs and _DAT_RO_RE.search(co_dau))):
        return None
    du_lieu = bool(_NHA_MAY_RE.search(s)) or _co_ky(cau)
    # Moi ten chi so + so lien sau (hoac "95% OEE"), khong vuot sang ten chi so ke tiep
    muc: List[Dict[str, Any]] = []
    for i, c in enumerate(cs):
        sau = cs[i + 1]["dau"] if i + 1 < len(cs) else len(s)
        truoc = cs[i - 1]["cuoi"] if i > 0 else 0
        p = _so_sau(s, c["cuoi"], sau) or _so_truoc(s, c["dau"], truoc)
        if p and _hai_so(s, c["cuoi"], sau):
            return {"loai": "hoi_lai", "ly_do": "hai_so", "chi_so": c["chi_so"]}
        muc.append(dict(c, so=p))
    co_so = [m for m in muc if m["so"]]
    so_le = [m for m in _SO_RE.finditer(s)]
    if not co_so:
        if not co_kw:
            return None
        if _XEM_RE.search(s) and not so_le:
            return {"loai": "xem"}
        if not cs:
            # "neu target la 95% thi bao nhieu line fail": co nguong, thieu chi so -> hoi; "target 5000" tron
            # (target = so KH trong tieng xuong) khong co % / dong tu dat / chu fail -> khong phai lenh
            pt = any(x.group(2) and _DV_CHU.get(x.group(2)) == "%" for x in so_le)
            if so_le and (pt or co_fail or _DAT_RE.search(s)) and not du_lieu:
                return {"loai": "hoi_lai", "ly_do": "chi_so"}
            return None
        if _DAT_RE.search(s) and not du_lieu and not so_le and cs[0]["loai"] != "can_pt":
            return _kiem_cham({"loai": "hoi_lai", "ly_do": "gia_tri", "chi_so": cs[0]["chi_so"]}, cs[0]["chi_so"])
        return None
    # Cau hoi thuong ve so tuyet doi ("ke hoach target 5000 pcs hom nay", "plan target 5000 units"): khong dong tu
    # dat ro, khong hoi fail -> khong phai lenh (planner tra loi nhu cu), khong hoi lai
    if not co_fail and not _DONG_TU_RO_RE.search(co_dau) and any(_so_dem_tuyet_doi(m) for m in co_so):
        return None
    ra: List[Dict[str, Any]] = []
    for m in co_so:
        kq = _kiem(m)
        if kq.get("loai") != "dat":
            return kq  # mot muc khong ro -> hoi lai, KHONG luu muc nao (khong lam khi khong chac)
        ra.append(kq["muc"])
    # Hai lan cung chi so khac so ("OEE 90% hay 95%") -> khong ro
    gom: Dict[str, Dict[str, Any]] = {}
    for x in ra:
        if x["chi_so"] in gom and gom[x["chi_so"]]["nguong"] != x["nguong"]:
            return {"loai": "hoi_lai", "ly_do": "hai_so", "chi_so": x["chi_so"]}
        gom[x["chi_so"]] = x
    return {"loai": "dat", "muc": list(gom.values()), "du_lieu": du_lieu}


def _kiem_cham(kq: Dict[str, Any], t: str) -> Dict[str, Any]:
    m = chi_so.SO.get(t) or {}
    if m.get("chieu") in (None, "khong_cham", "khoang"):
        return {"loai": "khong_cham", "chi_so": t}
    return kq


def _kiem(m: Dict[str, Any]) -> Dict[str, Any]:
    t, loai = m["chi_so"], m["loai"]
    so_txt, dv_txt = m["so"]
    dv = _DV_CHU.get(dv_txt or "", dv_txt)
    if loai == "mo_loi":
        # "loi 1.5%" = ty le loi; "loi 500 ppm" = ppm; "loi 50 pcs" = so loi; "loi 50" -> hoi (ty le hay so luong)
        t = {"%": "defect", "ppm": "defect_ppm", "pcs": "so_loi"}.get(dv or "")
        if t is None or t not in chi_so.SO:
            return {"loai": "hoi_lai", "ly_do": "don_vi_loi", "chi_so": "defect", "gia_tri": so_txt}
    elif loai == "can_pt" and dv != "%":
        return {"loai": "hoi_lai", "ly_do": "chi_so"}
    if dv == "ppm" and t == "defect":
        t = "defect_ppm"
    so_m = chi_so.SO.get(t)
    if not so_m:
        return {"loai": "hoi_lai", "ly_do": "chi_so"}
    if so_m.get("chieu") in ("khong_cham", "khoang"):
        return {"loai": "khong_cham", "chi_so": t}  # H49 / H50: ton kho, tact, chenh KH khong cham
    don_vi = so_m.get("don_vi") or ""
    phan_tram = don_vi == "%"
    v = _doc_so(so_txt, phan_tram)
    if v is None:
        return {"loai": "hoi_lai", "ly_do": "gia_tri", "chi_so": t}
    if phan_tram and dv not in (None, "%"):
        return {"loai": "hoi_lai", "ly_do": "don_vi_lech", "chi_so": t, "gia_tri": v, "don_vi": dv}
    if not phan_tram and dv == "%":
        return {"loai": "hoi_lai", "ly_do": "don_vi_lech", "chi_so": t, "gia_tri": v, "don_vi": dv}
    if phan_tram and dv is None and 0 < v <= 1:
        # "OEE 0.95": 0,95% hay 95%? -> hoi, khong tu nhan 100
        return {"loai": "hoi_lai", "ly_do": "phan_so", "chi_so": t, "gia_tri": v}
    if v < 0:
        return {"loai": "hoi_lai", "ly_do": "am", "chi_so": t, "gia_tri": v}
    if v == 0 and so_m["chieu"] == "cao_tot":
        return {"loai": "hoi_lai", "ly_do": "bang_0", "chi_so": t, "gia_tri": v}
    if phan_tram and v > 100 and not so_m.get("vuot_100_dat"):
        # OEE / OA / yield / ty le loi... khong the > 100; dat KH / tien do PO / dap ung thi duoc (H54)
        return {"loai": "hoi_lai", "ly_do": "tren_100", "chi_so": t, "gia_tri": v}
    nguong = {"min": v} if so_m["chieu"] == "cao_tot" else {"max": v}
    return {"loai": "dat", "muc": {"chi_so": t, "nguong": nguong, "gia_tri": v, "don_vi": don_vi}}


# ------------------------------------------------------------------ luu
def chuan_luu(gd: Any) -> Dict[str, Dict[str, float]]:
    """Doc lai gia tri luu trong session_contexts (JSON tu DB / cache): bo muc rac, chi so khong con trong so."""
    out: Dict[str, Dict[str, float]] = {}
    if not isinstance(gd, dict):
        return out
    for k, n in gd.items():
        t = N._ten_chi_so(k)
        c = N._chuan_nguong(n, t) if t else None
        if c is not None and _hop_le_luu(t, c):
            out[t] = c
    return out


def _hop_le_luu(t: str, n: Dict[str, Any]) -> bool:
    """Gia tri doc tu DB / cache phai qua cung luat nhu luc nhan lenh (_kiem): DB hong / sua tay -> bo, khong cham."""
    so_m = chi_so.SO.get(t) or {}
    if so_m.get("chieu") not in ("cao_tot", "thap_tot"):
        return False
    pt = (so_m.get("don_vi") or "") == "%"
    for v in n.values():
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) or v < 0:
            return False
        if so_m["chieu"] == "cao_tot" and (v == 0 or (pt and v <= 1)):
            return False  # OEE >= 0,95: gan nhu chac lech don vi (0,95 = 95%) -> khong cham bang so sai
        if pt and v > 100 and not so_m.get("vuot_100_dat"):
            return False
    return True


def ap_dung(cu: Any, lenh: Any) -> Dict[str, Dict[str, float]]:
    """Nguong moi cua hoi thoai sau lenh dat / bo (cu khong doi tai cho)."""
    moi = chuan_luu(cu)
    if not isinstance(lenh, dict):
        return moi
    if lenh.get("loai") == "dat":
        for x in lenh.get("muc") or []:
            moi[x["chi_so"]] = dict(x["nguong"])
    elif lenh.get("loai") == "bo":
        ds = lenh.get("chi_so")
        if not ds:
            return {}
        for t in ds:
            moi.pop(t, None)
    return moi


# ------------------------------------------------------------------ loi noi (code dung, khong LLM)
# BAI 56: moi cau nam o khung_tra_loi (ng_*, vi/en/ko). `locale` o day nhan chuoi ngon ngu HOAC co is_vi cu
# (True = vi, False = en). Cac manh con (ten chi so, so kem don vi, "can them N diem") lay tu nhan_dinh vi/en; ko dung
# ten/so cua khung_tra_loi neu co, con "can them" va nhan cot nhan_dinh chua co ban ko -> dung ban en (ngoai le ghi
# trong tests/test_bai56.py).
def _vi(locale: Any) -> bool:
    return ktl.ngon_ngu(locale) == 0


def _ten(t: str, locale: Any) -> str:
    ng = ktl.ngon_ngu(locale)
    if ng == 2:
        ko = ktl._ten(t, "ko")
        if ko:
            return ko
    m = chi_so.SO.get(t) or {}
    return m.get("ten_vi" if ng == 0 else "ten_en") or t


def _gt(v: Any, t: str, locale: Any) -> str:
    if ktl.ngon_ngu(locale) == 2:
        ko = ktl._gia_tri(v, t, "ko")
        if ko:
            return ko
    return N._gt(v, t, _vi(locale), True)


def _nguong_so(n: Dict[str, Any], t: str, locale: Any) -> str:
    if ktl.ngon_ngu(locale) != 2:
        return N._nguong_txt(n, t, _vi(locale))
    if not isinstance(n, dict):
        return "?"
    if "min" in n and "max" in n:
        return "%s..%s" % (_gt(n["min"], t, locale), _gt(n["max"], t, locale))
    return ("≥ " + _gt(n["min"], t, locale)) if "min" in n else ("≤ " + _gt(n.get("max"), t, locale))


def _nguong_txt(t: str, n: Dict[str, Any], locale: Any) -> str:
    return "%s %s" % (_ten(t, locale), _nguong_so(n, t, locale))


def _ds_nguong(gd: Dict[str, Any], locale: Any) -> str:
    return ", ".join(_nguong_txt(t, n, locale) for t, n in gd.items())


def _nhan_nguong(n: Any, locale: Any) -> str:
    if ktl.ngon_ngu(locale) == 2:
        return ktl._NHAN_NGUON["ko"][0 if isinstance(n, dict) and n.get("nguon") == N.NGUON_GIA_DINH else 1]
    return N._nhan_nguong(n, _vi(locale))


def xac_nhan(lenh: Dict[str, Any], cu: Any, moi: Any, vi: Any, da_luu: bool = True) -> str:
    """Cau xac nhan da luu / da bo (ghi ro cach bo — H53, chu SP 17/10: cau "neu ... thi" cung luu).
    da_luu=False (DB tat / khong phien / loi): noi that la chua luu, nguong chi ap cho cau nay."""
    locale = vi
    cu, moi = chuan_luu(cu), chuan_luu(moi)
    loai = lenh.get("loai")
    if not da_luu:
        if loai == "dat":
            ds = _ds_nguong({x["chi_so"]: moi.get(x["chi_so"], x["nguong"]) for x in lenh.get("muc") or []}, locale)
            return ktl.cau("ng_chua_luu_dat", locale, ds=ds)
        if loai == "bo":
            return ktl.cau("ng_chua_bo", locale)
    if loai == "dat":
        bits = []
        for x in lenh.get("muc") or []:
            t = x["chi_so"]
            if t in cu and cu[t] != moi.get(t):
                bits.append(ktl.cau("ng_doi_tu", locale, ten=_ten(t, locale), cu=_nguong_so(cu[t], t, locale),
                                    moi=_nguong_so(moi[t], t, locale)))
            else:
                bits.append(_nguong_txt(t, moi.get(t, x["nguong"]), locale))
        doi = any(x["chi_so"] in cu and cu[x["chi_so"]] != moi.get(x["chi_so"]) for x in lenh.get("muc") or [])
        return ktl.cau("ng_da_luu", locale, hanh=ktl.cau("ng_hanh_doi" if doi else "ng_hanh_luu", locale),
                       bits="; ".join(bits))
    if loai == "bo":
        bo = {t: n for t, n in cu.items() if t not in moi}
        if not bo:
            cho = ktl.cau("ng_cho", locale, ds=", ".join(_ten(t, locale) for t in lenh["chi_so"])) \
                if lenh.get("chi_so") else ""
            return ktl.cau("ng_khong_co", locale, cho=cho)
        con = ktl.cau("ng_con_giu", locale, ds=_ds_nguong(moi, locale)) if moi else ""
        return ktl.cau("ng_da_bo", locale, bo=_ds_nguong(bo, locale), con=con)
    return ""


def xem(gd: Any, vi: Any) -> str:
    locale = vi
    gd = chuan_luu(gd)
    if not gd:
        return ktl.cau("ng_xem_trong", locale)
    return ktl.cau("ng_xem", locale, ds=_ds_nguong(gd, locale))


def cau_hoi_lai(lenh: Dict[str, Any], vi: Any) -> str:
    locale = vi
    ly_do = lenh.get("ly_do")
    t = lenh.get("chi_so")
    ten = _ten(t, locale) if t else ""
    v = lenh.get("gia_tri")
    vs = N._fmt(v, _vi(locale), True) if isinstance(v, (int, float)) else str(v or "")
    if lenh.get("loai") == "khong_cham":
        return ktl.cau("ng_khong_cham", locale, ten=ten)
    if ly_do == "chi_so":
        return ktl.cau("ng_hl_chi_so", locale)
    if ly_do == "gia_tri":
        dv = (chi_so.SO.get(t) or {}).get("don_vi") or ""
        # vi: "... la bao nhieu <dv>?" (don vi % -> " %"); en/ko: "(dv)" trong ngoac
        if _vi(locale):
            dv_txt = (" " + dv) if dv and dv != "%" else " %"
        else:
            dv_txt = (" (" + dv + ")") if dv else ""
        return ktl.cau("ng_hl_gia_tri", locale, ten=ten, dv=dv_txt)
    if ly_do == "don_vi_loi":
        return ktl.cau("ng_don_vi_loi", locale, vs=vs)
    if ly_do == "don_vi_lech":
        dv = (chi_so.SO.get(t) or {}).get("don_vi") or ""
        return ktl.cau("ng_don_vi_lech", locale, ten=ten, dv=dv, ghi=lenh.get("don_vi"))
    if ly_do == "phan_so":
        # Khong tu quy doi sang % (0,95 -> ?): nguoi dung ghi lai kem dau %
        return ktl.cau("ng_phan_so", locale, ten=ten, vs=vs)
    if ly_do == "am":
        return ktl.cau("ng_am", locale, ten=ten, vs=vs)
    if ly_do == "bang_0":
        return ktl.cau("ng_bang_0", locale, ten=ten)
    if ly_do == "tren_100":
        return ktl.cau("ng_tren_100", locale, ten=ten, vs=vs)
    if ly_do == "hai_so":
        return ktl.cau("ng_hai_so", locale, ten=ten)
    return ktl.cau("ng_khong_ro", locale)


def _can_them(x: Dict[str, Any], t: str, locale: Any) -> str:
    """'cần thêm 15 điểm % (thêm 10 pcs)' — cung y nhan_dinh._can_them (khong ten), moi ngon ngu o khung_tra_loi."""
    kc = chi_so.so(x.get("khoang_cach"))
    if kc is None or kc == 0:
        return ""
    dv = (chi_so.SO.get(t) or {}).get("don_vi", "")
    so_kc = N._fmt(abs(kc), _vi(locale), True) + (ktl.cau("ng_diem", locale) if dv == "%" else (" " + dv if dv else ""))
    txt = ktl.cau("ng_can_tang" if kc > 0 else "ng_can_giam", locale, so=so_kc)
    if x.get("them_pcs"):
        txt += ktl.cau("ng_them_pcs", locale, n=N._fmt(x["them_pcs"], _vi(locale)))
    return txt


def _dong(t: str, k: Dict[str, Any], vi: Any, ky_mo: bool, ky_ro: bool) -> List[str]:
    locale = vi
    n = k["nguong"]
    nhan = _nhan_nguong(n, locale)
    duoi = k.get("duoi") or []
    so_dat = k.get("so_dat") or 0
    dv = k.get("don_vi_dem") or "dòng"
    dv_n, dv_d = ktl.dv_hang(dv, locale, len(duoi)), ktl.dv_hang(dv, locale, so_dat)
    if "min" in n:
        moc = ktl.cau("ng_moc_duoi", locale, g=_gt(n["min"], t, locale))
    else:
        moc = ktl.cau("ng_moc_tren", locale, g=_gt(n.get("max"), t, locale))
    ds = "; ".join("%s %s%s" % (x["ten"], _gt(x["gia_tri"], t, locale),
                                (" (" + _can_them(x, t, locale) + ")") if _can_them(x, t, locale) else "")
                   for x in duoi[:8]) + (" …" if len(duoi) > 8 else "")
    dau = ktl.cau("ng_dau_dong", locale, ten=_ten(t, locale), nhan=nhan, nguong=_nguong_so(n, t, locale))
    ds_txt = (" — " + ds) if ds else ""
    if ky_mo or not ky_ro:
        # H51: ky dang mo (hoac chua ro ky) -> KHONG goi la khong dat; chi "den gio co N line duoi X"
        out = [ktl.cau("ng_dong_mo", locale, dau=dau,
                       den=ktl.cau("ng_den_gio" if ky_mo else "ng_bang_vua_xem", locale), n=len(duoi), dv_n=dv_n,
                       moc=moc, ds=ds_txt, dat=so_dat, dv_d=dv_d)]
        out.append(ktl.cau("ng_dong_mo_ky_mo" if ky_mo else "ng_dong_mo_ky_la", locale))
    else:
        out = [ktl.cau("ng_dong_chot", locale, dau=dau, n=len(duoi), dv_n=dv_n, ds=ds_txt, dat=so_dat, dv_d=dv_d)]
    rieng = []
    bt = k.get("bat_thuong") or []
    if bt:
        rieng.append(ktl.cau("ng_bat_thuong", locale)
                     + ", ".join("%s (%s)" % (b["ten"], ", ".join(
                         "%s %s" % ((chi_so.SO.get(c) or {}).get("ky_hieu") or _ten(c, locale), _gt(v, c, locale))
                         for c, v in b["chi_so"])) for b in bt[:8]))
    if k.get("khong_san_luong"):
        rieng.append(ktl.cau("ng_khong_sl", locale) + ", ".join(k["khong_san_luong"][:8]))
    if k.get("khong_gia_tri"):
        rieng.append(ktl.cau("ng_khong_so", locale, ten=_ten(t, locale)) + ", ".join(k["khong_gia_tri"][:8]))
    if rieng:
        out.append(ktl.cau("ng_rieng", locale) + "; ".join(rieng) + ".")
    return out


def tra_loi_bang(rows: Any, nd: Any, cac_chi_so: Any, vi: Any, bang_cat: bool = False) -> str:
    """Cau tra loi do MA dem tren bang (vua xem hoac vua truy van) theo nguong cua cac chi so trong lenh.
    nd = ban nhan dinh cua CHINH bang do (da tinh voi nguong gia dinh). Khong co gi de noi -> ""."""
    try:
        return _tra_loi_bang(rows, nd, cac_chi_so, vi, bang_cat)
    except Exception as e:  # noqa: BLE001
        logger.warning("nguong_gia_dinh.tra_loi_bang loi (%s)", type(e).__name__)
        return ""


def _tra_loi_bang(rows: Any, nd: Any, cac_chi_so: Any, vi: Any, bang_cat: bool) -> str:
    locale = vi
    if not isinstance(nd, dict) or not isinstance(rows, list) or not rows:
        return ""
    d_from, d_to = (nd.get("ky") or ("", ""))[:2] if isinstance(nd.get("ky"), (list, tuple)) else ("", "")
    ky_mo = bool(nd.get("ky_mo"))
    ky_ro = bool(d_to)
    out: List[str] = []
    nm = nd.get("nha_may")
    if ky_mo:
        out.append(ktl.cau("ng_ky_mo", locale, den=nd.get("tinh_den"), ngay=nd.get("ngay"),
                           nm=(", " + str(nm)) if nm else ""))
    elif ky_ro:
        out.append(ktl.cau("ng_bang", locale, nm=(str(nm) + ", ") if nm else "", f=d_from, t=d_to))
    thieu = []
    for t in cac_chi_so or []:
        k = N.dem_theo_nguong(rows, nd, t)
        if k is None:
            thieu.append(t)
            continue
        out.extend(_dong(t, k, locale, ky_mo, ky_ro))
        vk = [x for x in nd.get("vuot_ke_hoach") or [] if x.get("chi_so") == t]
        if vk:
            # H48 / H54: vuot ke hoach — dat chi khi nguong <= 100 (nhan_dinh da cham)
            out.append(ktl.cau("ng_vuot_dau", locale) + "; ".join(
                ktl.cau("ng_vuot_muc", locale, ten=x["ten"], gt=_gt(x["gia_tri"], t, locale),
                        vuot=N._fmt(x["vuot"], _vi(locale), True),
                        dat=ktl.cau("ng_van_dat", locale) if x.get("dat") else "")
                for x in vk[:6]) + ".")
    if thieu:
        out.append(ktl.cau("ng_thieu_so", locale, ds=", ".join(_ten(t, locale) for t in thieu)))
    if not any(t not in thieu for t in cac_chi_so or []):
        return ""
    if bang_cat:
        out.append(ktl.cau("ng_bang_cat", locale, n=len(rows)))
    return "\n".join(out)


def goi_y_hoi_so(cac_chi_so: Any, vi: Any, co_bang: bool) -> str:
    """Da luu nguong nhung khong co bang mang chi so do -> hoi nha may / ky (khong tu chon thay nguoi dung)."""
    locale = vi
    ten = ", ".join(_ten(t, locale) for t in cac_chi_so or [])
    return ktl.cau("ng_goi_y", locale, ten=ten,
                   co_bang=ktl.cau("ng_goi_y_bang", locale, ten=ten) if co_bang else "")


def co_chi_so(rows: Any, cac_chi_so: Any) -> bool:
    """Bang co mang it nhat mot chi so trong lenh khong (co thi tra tren bang, khong thi planner truy van)."""
    ds = [r for r in (rows if isinstance(rows, list) else []) if isinstance(r, dict)]
    return bool(ds) and any(N._co_chi_so(ds, t) for t in cac_chi_so or [])
