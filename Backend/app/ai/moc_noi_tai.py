"""B65-3c (tang 5) — MOC NOI TAI: chua co nguong duyet thi so voi chinh du lieu, ma tinh, LLM chi dien dat.

Chuan tra loi so lieu 15/10 (docs/kho-du-lieu-MES.md), muc 2 — khi chua co nguong, so voi:
  - ngang hang: line / model cung bang (muc chung bang = Σtu ÷ Σmau cua nhan_dinh, H42 b);
  - ke hoach co san trong MES: thuc te / KH, x% KH, pcs con thieu; vuot thi ghi "vuot ke hoach X%" (H48);
  - nhip thoi gian (ky dang mo): % KH da lam so voi % phut lam da qua theo lich ca, chi TMS (giong du bao 5b).
Luat cung:
  - moc khong phai cham nguong: khong bao gio viet chu "dat / khong dat"; nhip chi noi nhanh / cham / dung nhip
    theo DAU chenh lech, khong co nguong "cham qua nhieu";
  - chieu tot chua ro (khoang / khong_cham / la) -> chi "cao nhat / thap nhat", khong noi tot / kem;
  - dong bat thuong (co cua nhan_dinh) khong lam moc; gop moi ty le bang Σtu ÷ Σmau, khong trung binh cong %;
  - moi so in ra trong van_ban_moc deu nam trong dict moc (tang 7 kiem_so duyet dict nay).
Ham THUAN: khong I/O, khong goi MES (lich ca do nguoi goi lay roi dua vao qua lich_ca.nhip_ngay). Chi stdlib.
Dau vao rac khong nem loi: khong chac -> bo kem ghi chu.
"""
from __future__ import annotations

import logging
import math
import unicodedata
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.ai import phep_tinh
from app.planner import chi_so

logger = logging.getLogger(__name__)

# Ky mo nhieu ngay (tuan nay / thang nay): bo nhip (de xuat a cua planner, cho chu SP chon a/b/c) — doi o day.
NHIP_CHI_NGAY_DANG_CHAY = True
VAN_BAN_MOC_TOI_DA = 900
MAX_LINE_NHIP = 4
MAX_CHI_SO_NGANG_HANG = 3

CHIEU_RO = ("cao_tot", "thap_tot")
NHIP_NHANH, NHIP_CHAM, NHIP_DUNG = "nhanh", "chậm", "đúng nhịp"

_KHOA_LINE = ("lineCode", "line", "lineName", "lineId")
_KHOA_MODEL = ("model", "modelCode", "modelName", "itemCode")
_AN = dict.fromkeys(map(ord, "​‌‍⁠﻿­"), None)
_AN.update({0xa0: " ", 0x202f: " ", 0x2007: " "})


# ------------------------------------------------------------------ tien ich
def _ds(rows: Any) -> List[dict]:
    # Loc giong nhan_dinh.nhan_dinh de chi so dong (nd["bat_thuong"][i]["dong"]) khop dung dong
    try:
        return [r for r in (rows if isinstance(rows, list) else []) if isinstance(r, dict)]
    except Exception:  # noqa: BLE001
        return []


def _r1(v: Optional[float]) -> Optional[float]:
    return None if v is None else round(v, 1)


def _chuan(v: Any) -> Optional[str]:
    """Khoa line de so lich ca voi bang: NFC + bo ky tu an + casefold. Khong bo dau (khong chac -> khong doan)."""
    if v is None or isinstance(v, (bool, dict, list, tuple, set)):
        return None
    s = unicodedata.normalize("NFC", str(v)).translate(_AN).strip().casefold()
    return s or None


def _nhan(r: dict, khoa: Sequence[str]) -> Tuple[Optional[str], Optional[str]]:
    """(khoa chuan, nhan goc) cua cot dau tien co gia tri trong nhom."""
    for k in khoa:
        c = _chuan(r.get(k))
        if c is not None:
            return c, str(r.get(k)).translate(_AN).strip()
    return None, None


def _chieu(t: Any) -> Optional[str]:
    c = (chi_so.SO.get(t) or {}).get("chieu")
    return c if c in CHIEU_RO else None


def _ty_le_gop(cap: Sequence[Tuple[float, float]]) -> Optional[float]:
    """H42 b: Σtu ÷ Σmau x 100 — KHONG trung binh cong cac %. Tach rieng de test dot bien bat duoc."""
    return chi_so.ty_le(sum(t for t, _ in cap), sum(m for _, m in cap))


def _dong_bat_thuong(ds: List[dict], nd: Any) -> Tuple[set, bool]:
    """(chi so dong bat thuong theo co nd, nd co khop bang khong). nd khac so dong -> khong dung co (lech chi so)."""
    if not isinstance(nd, dict):
        return set(), False
    if nd.get("so_dong") != len(ds):
        return set(), False
    bt = set()
    for b in nd.get("bat_thuong") or []:
        if isinstance(b, dict) and isinstance(b.get("dong"), int):
            bt.add(b["dong"])
    return bt, True


def _tt_kh(r: dict) -> Tuple[Optional[float], Optional[float], str]:
    """(thuc te, KH, ly do bo). KH 0 / am / khong doc duoc (NaN, inf, chuoi rac) hay thuc te am -> bo dong."""
    c_kh, kh = chi_so._cot(r, chi_so._KH)
    c_tt, tt = chi_so._cot(r, chi_so._SL)
    if c_kh is None or c_tt is None:
        return None, None, "thiếu cột"
    if kh is None or tt is None:
        return None, None, "không đọc được"
    if kh <= 0:
        return None, None, "KH ≤ 0"
    if tt < 0:
        return None, None, "thực tế âm"
    return tt, kh, ""


def _co_cot_kh(ds: List[dict]) -> bool:
    return any(any(c in r for c in chi_so._KH) for r in ds)


def _nha_may_ten(nm: Any) -> str:
    s = str(nm or "").strip().upper()
    return "DJVN" if s.startswith("DJVN") else (s or "?")


# ------------------------------------------------------------------ ke hoach
def ke_hoach(ds: Any, nd: Any = None) -> Dict[str, Any]:
    """Thuc te / KH ca bang (Σ/Σ), x% KH, pcs con thieu hoac vuot ke hoach X% (H48). Bang khong co cot KH -> co False,
    khong ghi chu (bang khong noi ve ke hoach)."""
    ds = _ds(ds)
    out: Dict[str, Any] = {"co": False, "thuc_te": None, "ke_hoach": None, "pct": None, "con_thieu": None,
                           "vuot": None, "so_dong": 0, "so_bo": 0, "ghi_chu": []}
    if not _co_cot_kh(ds):
        return out
    bt, _khop = _dong_bat_thuong(ds, nd)
    cap: List[Tuple[float, float]] = []
    for i, r in enumerate(ds):
        if i in bt:
            out["so_bo"] += 1
            continue
        tt, kh, ly_do = _tt_kh(r)
        if ly_do:
            out["so_bo"] += 1
            continue
        cap.append((tt, kh))
    if out["so_bo"]:
        out["ghi_chu"].append("%d dòng không làm mốc kế hoạch (KH 0/âm/không đọc được, thực tế âm hoặc dòng bất "
                              "thường)" % out["so_bo"])
    if not cap:
        out["ghi_chu"].append("không dòng nào có kế hoạch dùng được — chưa so kế hoạch")
        return out
    pct = _ty_le_gop(cap)
    if pct is None:
        return out
    tt, kh = sum(t for t, _ in cap), sum(k for _, k in cap)
    out.update({"co": True, "thuc_te": tt, "ke_hoach": kh, "pct": round(pct, 2), "so_dong": len(cap)})
    if tt < kh:
        out["con_thieu"] = chi_so.can_them_de_dat(tt, kh, 100)
    elif round(pct, 2) > 100:
        out["vuot"] = round(pct - 100, 2)
    return out


# ------------------------------------------------------------------ nhip
def _huong_nhip(chenh: float) -> str:
    if chenh > 0:
        return NHIP_NHANH
    if chenh < 0:
        return NHIP_CHAM
    return NHIP_DUNG


def nhip(ds: Any, nhip_line: Any, nha_may: Any, nd: Any = None, ky: Any = None,
         tinh_den: Any = None) -> Dict[str, Any]:
    """% KH da lam so voi % phut lam da qua cua ngay SX, tung line + ca bang (Σ/Σ tren cac line so duoc).

    nhip_line = lich_ca.nhip_ngay(...). ky = (from, to): from != to -> bo (nhip chi cho ngay SX dang chay).
    Ngoai phep_tinh.NHA_MAY_DU_BAO -> bo + ghi chu. Line khong lich / ngoai ca / chua co phut nao -> bo line + ghi chu.
    """
    ds = _ds(ds)
    out: Dict[str, Any] = {"co": False, "line": [], "ca_bang": None, "tinh_den": None, "tang_ca": False,
                           "so_line_bang": 0, "so_line_khop": 0, "bo": [], "ghi_chu": []}
    if isinstance(tinh_den, str) and tinh_den.strip():
        out["tinh_den"] = tinh_den.strip()[:5]
    nm = str(nha_may or "").strip().upper()
    if nm not in phep_tinh.NHA_MAY_DU_BAO:
        out["ghi_chu"].append("%s chưa có lịch ca sạch — chưa so nhịp" % _nha_may_ten(nha_may))
        return out
    if isinstance(ky, (tuple, list)) and len(ky) == 2 and NHIP_CHI_NGAY_DANG_CHAY:
        d_from, d_to = str(ky[0] or "")[:10], str(ky[1] or "")[:10]
        if d_from and d_to and d_from != d_to:
            out["ghi_chu"].append("nhịp chỉ tính cho ngày SX đang chạy — kỳ nhiều ngày chưa so nhịp")
            return out
    if not ds or not _co_cot_kh(ds):
        return out
    bt, _khop = _dong_bat_thuong(ds, nd)
    nhom: Dict[str, Dict[str, Any]] = {}
    co_line = False
    so_bo_dong = 0
    for i, r in enumerate(ds):
        k, nhan = _nhan(r, _KHOA_LINE)
        if k is None:
            continue
        co_line = True
        g = nhom.setdefault(k, {"ten": nhan, "cap": []})
        if i in bt:
            so_bo_dong += 1
            continue
        tt, kh, ly_do = _tt_kh(r)
        if ly_do:
            so_bo_dong += 1
            continue
        g["cap"].append((tt, kh))
    if not co_line:
        out["ghi_chu"].append("bảng không có cột line — chưa so nhịp")
        return out
    lich: Dict[str, dict] = {}
    if isinstance(nhip_line, dict):
        for k, v in nhip_line.items():
            c = _chuan(k)
            if c is not None and isinstance(v, dict):
                lich[c] = v
    out["so_line_bang"] = len(nhom)
    out["so_line_khop"] = sum(1 for k in nhom if k in lich)
    logger.info("[Moc] nhip %d/%d line khớp", out["so_line_khop"], out["so_line_bang"])
    if not lich:
        out["ghi_chu"].append("không có lịch ca ngày SX này — chưa so nhịp")
        return out
    bo: Dict[str, List[str]] = {}
    cap_kh: List[Tuple[float, float]] = []
    cap_phut: List[Tuple[float, float]] = []
    for k, g in nhom.items():
        lc = lich.get(k)
        if lc is None:
            bo.setdefault("không có lịch ca", []).append(g["ten"])
            continue
        if lc.get("trong_ca") is not True:
            bo.setdefault("ngoài ca", []).append(g["ten"])
            continue
        dq, tg = chi_so.so(lc.get("da_qua")), chi_so.so(lc.get("tong_ngay"))
        if dq is None or tg is None or dq <= 0 or tg <= 0 or dq > tg:
            bo.setdefault("chưa có phút làm", []).append(g["ten"])
            continue
        if not g["cap"]:
            bo.setdefault("KH không dùng được", []).append(g["ten"])
            continue
        pct_kh, pct_phut = _r1(_ty_le_gop(g["cap"])), _r1(chi_so.ty_le(dq, tg))
        if pct_kh is None or pct_phut is None:
            bo.setdefault("KH không dùng được", []).append(g["ten"])
            continue
        chenh = _r1(pct_kh - pct_phut)
        out["line"].append({"ten": g["ten"], "thuc_te": sum(t for t, _ in g["cap"]),
                            "ke_hoach": sum(m for _, m in g["cap"]), "pct_kh": pct_kh, "pct_phut": pct_phut,
                            "chenh": chenh, "nhip": _huong_nhip(chenh), "tang_ca": bool(lc.get("tang_ca"))})
        cap_kh.extend(g["cap"])
        cap_phut.append((dq, tg))
    for ly_do, ten in bo.items():
        out["bo"].append({"ly_do": ly_do, "so": len(ten), "ten": ten[:6]})
    if so_bo_dong:
        out["ghi_chu"].append("%d dòng không làm mốc nhịp (KH 0/âm/không đọc được, thực tế âm hoặc dòng bất thường)"
                              % so_bo_dong)
    if not out["line"]:
        out["ghi_chu"].append("không line nào so được nhịp")
        return out
    out["co"] = True
    out["tang_ca"] = any(x["tang_ca"] for x in out["line"])
    if len(out["line"]) >= 2:
        pct_kh, pct_phut = _r1(_ty_le_gop(cap_kh)), _r1(_ty_le_gop(cap_phut))
        if pct_kh is not None and pct_phut is not None:
            chenh = _r1(pct_kh - pct_phut)
            out["ca_bang"] = {"thuc_te": sum(t for t, _ in cap_kh), "ke_hoach": sum(m for _, m in cap_kh),
                              "pct_kh": pct_kh, "pct_phut": pct_phut, "chenh": chenh, "nhip": _huong_nhip(chenh),
                              "so_line": len(out["line"])}
    out["con_lai"] = max(0, len(out["line"]) - MAX_LINE_NHIP)
    return out


# ------------------------------------------------------------------ ngang hang
def _muc_chung(nd: dict, t: str) -> Optional[float]:
    """Muc chung bang cua chi so t: nd["tong"][t] (Σ/Σ); thanh phan OEE lay trong thanh_phan cua chi so cha."""
    tong = nd.get("tong") if isinstance(nd.get("tong"), dict) else {}
    g = tong.get(t)
    if not isinstance(g, dict):
        cha = (chi_so.SO.get(t) or {}).get("thanh_phan_cua")
        g = ((tong.get(cha) or {}).get("thanh_phan") or {}).get(t) if cha else None
    if isinstance(g, dict) and g.get("gop"):
        return chi_so.so(g.get("gia_tri"))
    return None


def ngang_hang(ds: Any, nd: Any) -> Dict[str, Any]:
    """So line / model cung bang (>= 2, moi cai mot dong — nd["khoa_xep_hang"]): muc chung bang, so dong tren / duoi,
    cao nhat / thap nhat kem chenh diem so voi muc chung; chieu tot ro (cao_tot / thap_tot) moi them tot nhat / kem
    nhat. Dong bat thuong khong vao so sanh."""
    ds = _ds(ds)
    out: Dict[str, Any] = {"co": False, "khoa": None, "don_vi_dem": "dòng", "chi_so": [], "ghi_chu": []}
    if not isinstance(nd, dict) or not nd.get("khoa_xep_hang"):
        return out
    k = nd["khoa_xep_hang"]
    out["khoa"] = k
    out["don_vi_dem"] = "line" if k in _KHOA_LINE else ("model" if k in _KHOA_MODEL else "dòng")
    khop = bool(ds) and nd.get("so_dong") == len(ds)
    bt = {(b.get("dong"), b.get("chi_so")) for b in nd.get("bat_thuong") or [] if isinstance(b, dict)}
    theo: Dict[str, List[Tuple[str, float]]] = {}
    for s in nd.get("trang_thai") or []:
        if not isinstance(s, dict):
            continue
        t, i = s.get("chi_so"), s.get("dong")
        v = chi_so.so(s.get("gia_tri"))
        if v is None or (i, t) in bt or s.get("trang_thai") == "bất thường":
            continue
        ten = str(ds[i].get(k)) if khop and isinstance(i, int) and 0 <= i < len(ds) else str(s.get("ten"))
        theo.setdefault(t, []).append((ten, v))
    for t, vals in theo.items():
        if len(out["chi_so"]) >= MAX_CHI_SO_NGANG_HANG:
            break
        if len(vals) < 2:
            continue
        cao, thap = max(v for _, v in vals), min(v for _, v in vals)
        if cao == thap:
            continue
        muc = _muc_chung(nd, t)

        def kem(v: float) -> Tuple[Optional[float]]:
            return (None if muc is None else round(v - muc, 2),)

        cn = [(n, v) + kem(v) for n, v in vals if v == cao][:3]
        tn = [(n, v) + kem(v) for n, v in vals if v == thap][:3]
        e: Dict[str, Any] = {"chi_so": t, "chieu": _chieu(t) or "chua_ro", "muc_chung": muc,
                             "so_dong": len(vals), "cao_nhat": cn, "thap_nhat": tn}
        if muc is not None:
            e["tren"] = sum(1 for _, v in vals if v > muc)
            e["duoi"] = sum(1 for _, v in vals if v < muc)
        if e["chieu"] == "cao_tot":
            e["tot_nhat"], e["kem_nhat"] = cn, tn
        elif e["chieu"] == "thap_tot":
            e["tot_nhat"], e["kem_nhat"] = tn, cn
        out["chi_so"].append(e)
    out["co"] = bool(out["chi_so"])
    return out


# ------------------------------------------------------------------ goi y nguong (cho B65-3b luot 2)
def goi_y_nguong(nd: Any, ds: Any = None) -> List[Dict[str, Any]]:
    """Goi y nguong tu moc noi tai cho cau hoi "cham theo ...?" (Chuan 15/10 muc 4): chi "muc chung bang" va "line tot
    nhat"; chi chi so co chieu tot ro (khong ro thi "tot nhat" vo nghia). TB 3 thang them o luot 3."""
    try:
        if not isinstance(nd, dict):
            return []
        moc = nd.get("moc") if isinstance(nd.get("moc"), dict) else {}
        nh = moc.get("ngang_hang") if isinstance(moc.get("ngang_hang"), dict) else ngang_hang(ds, nd)
        out: List[Dict[str, Any]] = []
        da = set()
        for e in nh.get("chi_so") or []:
            t = e.get("chi_so")
            if _chieu(t) is None:
                continue
            da.add(t)
            if e.get("muc_chung") is not None:
                out.append({"loai": "muc_chung", "chi_so": t, "gia_tri": e["muc_chung"]})
            if e.get("tot_nhat"):
                ten, v = e["tot_nhat"][0][0], e["tot_nhat"][0][1]
                out.append({"loai": "tot_nhat", "chi_so": t, "gia_tri": v, "ten": ten,
                            "don_vi_dem": nh.get("don_vi_dem")})
        # Bang khong xep hang duoc (nhieu dong / line) van co muc chung bang
        for t in (nd.get("tong") or {}):
            if t in da or _chieu(t) is None or (nd.get("so_dong") or 0) < 2:
                continue
            m = _muc_chung(nd, t)
            if m is not None:
                out.append({"loai": "muc_chung", "chi_so": t, "gia_tri": m})
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("goi_y_nguong loi (%s)", type(e).__name__)
        return []


# ------------------------------------------------------------------ gom
def tinh_moc(rows: Any, nd: Any, nhip_line: Any = None) -> Dict[str, Any]:
    """Moc noi tai cua bang theo ban nhan dinh nd (ky_mo, nha_may, ky, tinh_den lay tu nd). Nhip chi khi ky dang mo.
    Khong bao gio nem loi: hong -> {} (cau tra loi van di, chi mat dong moc)."""
    try:
        ds = _ds(rows)
        nd_ = nd if isinstance(nd, dict) else {}
        moc: Dict[str, Any] = {"ky_mo": bool(nd_.get("ky_mo")), "ke_hoach": ke_hoach(ds, nd_),
                               "ngang_hang": ngang_hang(ds, nd_), "nhip": None}
        if moc["ky_mo"]:
            moc["nhip"] = nhip(ds, nhip_line, nd_.get("nha_may"), nd_, nd_.get("ky"), nd_.get("tinh_den"))
        return moc
    except Exception as e:  # noqa: BLE001
        logger.warning("tinh_moc loi (%s) -> bo moc", type(e).__name__)
        return {}


# ------------------------------------------------------------------ van ban
def _fmt(x: Any, vi: bool) -> str:
    v = chi_so.so(x)
    if v is None:
        return str(x)
    s = "{:,.0f}".format(v) if abs(v - round(v)) < 1e-9 else "{:,.2f}".format(v).rstrip("0").rstrip(".")
    return s.replace(",", "\x00").replace(".", ",").replace("\x00", ".") if vi else s


def _gt(v: Any, t: str, vi: bool) -> str:
    dv = (chi_so.SO.get(t) or {}).get("don_vi", "")
    s = _fmt(v, vi)
    return s + "%" if dv == "%" else (s + " " + dv if dv else s)


def _diem(c: Any, t: str, vi: bool) -> str:
    """'+1,5 điểm' / '−2 pcs' — chenh so voi muc chung, giu dau de doc huong."""
    v = chi_so.so(c)
    if v is None:
        return ""
    dv = (chi_so.SO.get(t) or {}).get("don_vi", "")
    don = (" điểm" if vi else " pts") if dv == "%" else (" " + dv if dv else "")
    return ("+" if v > 0 else ("−" if v < 0 else "±")) + _fmt(abs(v), vi) + don


def _la_vi(vi: Any) -> bool:
    if isinstance(vi, str):
        return vi.strip().lower().startswith("vi")
    return bool(vi)


_NHIP_EN = {NHIP_NHANH: "ahead of pace by %s pts", NHIP_CHAM: "behind pace by %s pts", NHIP_DUNG: "on pace"}
_NHIP_VI = {NHIP_NHANH: "nhanh hơn nhịp %s điểm", NHIP_CHAM: "chậm hơn nhịp %s điểm", NHIP_DUNG: "đúng nhịp"}
_BO_EN = {"không có lịch ca": "no shift calendar", "ngoài ca": "outside shift", "chưa có phút làm":
          "no working minutes yet", "KH không dùng được": "plan unusable"}


def _cau_nhip(x: Dict[str, Any], vi: bool) -> str:
    mau = (_NHIP_VI if vi else _NHIP_EN).get(x.get("nhip"), "")
    return mau % _fmt(abs(x["chenh"]), vi) if "%s" in mau else mau


def van_ban_moc(moc: Any, vi: Any = True) -> str:
    """Doan MOC NOI TAI cho prompt (<= VAN_BAN_MOC_TOI_DA ky tu, cat theo dong). Khong co moc nao -> ""."""
    try:
        return _van_ban_moc(moc, _la_vi(vi))
    except Exception as e:  # noqa: BLE001
        logger.warning("van_ban_moc loi (%s)", type(e).__name__)
        return ""


def _van_ban_moc(moc: Any, vi: bool) -> str:
    if not isinstance(moc, dict):
        return ""
    f = lambda x: _fmt(x, vi)  # noqa: E731
    dong: List[str] = []
    ghi_chu: List[str] = []
    ky_mo = bool(moc.get("ky_mo"))

    kh = moc.get("ke_hoach") if isinstance(moc.get("ke_hoach"), dict) else {}
    ghi_chu.extend(g for g in kh.get("ghi_chu") or [] if isinstance(g, str))
    if kh.get("co"):
        if vi:
            s = "- Kế hoạch%s (Σthực tế ÷ Σkế hoạch, %d dòng): %s/%s pcs = %s%% KH" % (
                " đến giờ" if ky_mo else "", kh["so_dong"], f(kh["thuc_te"]), f(kh["ke_hoach"]), f(kh["pct"]))
            if kh.get("con_thieu"):
                s += ", còn thiếu %s pcs" % f(kh["con_thieu"])
            if kh.get("vuot"):
                s += ", vượt kế hoạch %s%%" % f(kh["vuot"])
        else:
            s = "- Plan%s (Σactual ÷ Σplan, %d rows): %s/%s pcs = %s%% of plan" % (
                " so far" if ky_mo else "", kh["so_dong"], f(kh["thuc_te"]), f(kh["ke_hoach"]), f(kh["pct"]))
            if kh.get("con_thieu"):
                s += ", %s pcs short" % f(kh["con_thieu"])
            if kh.get("vuot"):
                s += ", %s%% above plan" % f(kh["vuot"])
        dong.append(s + ".")

    nh = moc.get("nhip") if isinstance(moc.get("nhip"), dict) else {}
    ghi_chu.extend(g for g in nh.get("ghi_chu") or [] if isinstance(g, str))
    for b in nh.get("bo") or []:
        if isinstance(b, dict) and b.get("so"):
            ld = b.get("ly_do") if vi else _BO_EN.get(b.get("ly_do"), b.get("ly_do"))
            ghi_chu.append(("%d line %s, không so nhịp (%s)" if vi else "%d line(s) %s, pace not compared (%s)")
                           % (b["so"], ld, ", ".join(str(x) for x in b.get("ten") or [])))
    if nh.get("co"):
        den = nh.get("tinh_den")
        if vi:
            dau = "- Nhịp ngày SX%s (%% KH đã làm so với %% phút làm đã qua%s): " % (
                (" đến " + den) if den else "", ", tổng phút ngày gồm tăng ca" if nh.get("tang_ca") else "")
            phan = ["%s %s/%s (%s%% KH), ca đã qua %s%% phút làm → %s"
                    % (x["ten"], f(x["thuc_te"]), f(x["ke_hoach"]), f(x["pct_kh"]), f(x["pct_phut"]), _cau_nhip(x, vi))
                    for x in nh["line"][:MAX_LINE_NHIP]]
        else:
            dau = "- Production-day pace%s (%% of plan done vs %% of working minutes elapsed%s): " % (
                (" as of " + den) if den else "", ", day total includes overtime" if nh.get("tang_ca") else "")
            phan = ["%s %s/%s (%s%% of plan), %s%% of working minutes elapsed → %s"
                    % (x["ten"], f(x["thuc_te"]), f(x["ke_hoach"]), f(x["pct_kh"]), f(x["pct_phut"]), _cau_nhip(x, vi))
                    for x in nh["line"][:MAX_LINE_NHIP]]
        if nh.get("con_lai"):
            phan.append(("các line khác (%d) không liệt kê" if vi else "%d other lines not listed") % nh["con_lai"])
        cb = nh.get("ca_bang")
        if isinstance(cb, dict):
            phan.append(("cả bảng (%d line, Σ/Σ) %s/%s (%s%% KH), đã qua %s%% phút-line → %s" if vi else
                         "whole table (%d lines, Σ/Σ) %s/%s (%s%% of plan), %s%% of line-minutes elapsed → %s")
                        % (cb["so_line"], f(cb["thuc_te"]), f(cb["ke_hoach"]), f(cb["pct_kh"]), f(cb["pct_phut"]),
                           _cau_nhip(cb, vi)))
        dong.append(dau + "; ".join(phan) + (". Kỳ đang mở nên chưa đánh giá cuối ngày." if vi else
                                             ". Period still running — no end-of-day assessment yet."))

    # Ghi chu (vi sao bo nhip / bo dong) dung truoc ngang hang: tran ky tu cat ngang hang truoc
    if ghi_chu:
        dong.append(("- Ghi chú mốc: " if vi else "- Reference notes: ") + "; ".join(ghi_chu[:4]) + ".")

    ng = moc.get("ngang_hang") if isinstance(moc.get("ngang_hang"), dict) else {}
    dv = ng.get("don_vi_dem") or "dòng"
    if not vi:
        dv = {"dòng": "rows", "line": "lines", "model": "models"}.get(dv, dv)
    for e in ng.get("chi_so") or []:
        t = e.get("chi_so")
        m = chi_so.SO.get(t) or {}
        ten = m.get("ten_vi" if vi else "ten_en", t)
        ds_ = lambda xs: ", ".join("%s %s%s" % (n, _gt(v, t, vi), (" (%s)" % _diem(c, t, vi)) if c is not None else "")  # noqa: E731
                                   for n, v, c in xs)
        if e.get("muc_chung") is not None:
            s = ("- Ngang hàng — %s (mức chung bảng %s): %d %s trên, %d %s dưới mức chung; " if vi else
                 "- Peers — %s (table-wide level %s): %d %s above, %d %s below it; ") % (
                ten, _gt(e["muc_chung"], t, vi), e.get("tren", 0), dv, e.get("duoi", 0), dv)
        else:
            s = ("- Ngang hàng — %s (không có mức chung bảng): " if vi else "- Peers — %s (no table-wide level): ") % ten
        if e.get("tot_nhat"):
            s += ("tốt nhất %s; kém nhất %s." if vi else "best %s; worst %s.") % (ds_(e["tot_nhat"]),
                                                                              ds_(e["kem_nhat"]))
        else:
            s += ("cao nhất %s; thấp nhất %s — chưa rõ chiều tốt, không nói tốt/kém." if vi else
                  "highest %s; lowest %s — direction not defined, do not call either good or bad.") % (
                ds_(e["cao_nhat"]), ds_(e["thap_nhat"]))
        dong.append(s)

    if not dong:
        return ""
    dong.insert(0, "MỐC NỘI TẠI (mốc so sánh hệ thống tính từ chính dữ liệu, không phải chấm ngưỡng):" if vi else
                "INTERNAL REFERENCE POINTS (computed by the system from the data itself, not threshold scoring):")
    out: List[str] = []
    for d in dong:
        if len("\n".join(out + [d])) <= VAN_BAN_MOC_TOI_DA:
            out.append(d)
    return "\n".join(out)
