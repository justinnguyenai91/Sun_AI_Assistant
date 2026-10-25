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
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.ai import khung_tra_loi as ktl
from app.ai import phep_tinh
from app.dw import gio_vn
from app.planner import chi_so

logger = logging.getLogger(__name__)

# Ky mo nhieu ngay (tuan nay / thang nay): bo nhip (de xuat a cua planner, cho chu SP chon a/b/c) — doi o day.
NHIP_CHI_NGAY_DANG_CHAY = True
# B75: ghi chu khi KHONG LAY DUOC lich ca (khac "khong co lich ca ngay SX nay" = lich rong that)
GHI_CHU_LICH_LOI = {"mes": "chưa lấy được lịch ca từ MES (MES lỗi) — chưa so nhịp",
                    "quyen": "chưa lấy được lịch ca từ MES (thiếu quyền) — chưa so nhịp",
                    # B77: token nguoi hoi het han / hong (401/601, TokenHong) — khong phai thieu quyen
                    "token": "phiên đăng nhập MES hết hạn — chưa lấy được lịch ca, chưa so nhịp"}
GHI_CHU_LICH_LOI_EN = {"mes": "shift calendar not available from MES (MES error) — pace not compared",
                       "quyen": "shift calendar not available from MES (no permission) — pace not compared",
                       "token": "MES login session expired — shift calendar not available, pace not compared"}
_GHI_CHU_LICH_LOI_EN = {GHI_CHU_LICH_LOI[k]: GHI_CHU_LICH_LOI_EN[k] for k in GHI_CHU_LICH_LOI}
VAN_BAN_MOC_TOI_DA = 900
MAX_LINE_NHIP = 4
MAX_CHI_SO_NGANG_HANG = 3
MAX_LINE_LICH_SU = 4
MAX_CHI_SO_LICH_SU = 3

CHIEU_RO = ("cao_tot", "thap_tot")
NHIP_NHANH, NHIP_CHAM, NHIP_DUNG = "nhanh", "chậm", "đúng nhịp"

_KHOA_LINE = ("lineCode", "line", "lineName", "lineId")
_KHOA_MODEL = ("model", "modelCode", "modelName", "itemCode")
_AN = dict.fromkeys(map(ord, "​‌‍⁠﻿­"), None)
_AN.update({0xa0: " ", 0x202f: " ", 0x2007: " "})


# ------------------------------------------------------------------ tien ich
def _ds(rows: Any) -> List[dict]:
    # Loc giong nhan_dinh.nhan_dinh de chi so dong (nd["bat_thuong"][i]["dong"]) khop dung dong
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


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
    # B75: ben goi lay lich ca LOI (MES loi / thieu quyen) truyen {"_loi": "mes"|"quyen"} -> noi dung ly do, khong
    # gop chung voi "khong co lich ca ngay SX nay" (lich that su rong).
    if isinstance(nhip_line, dict) and nhip_line.get("_loi"):
        out["ghi_chu"].append(GHI_CHU_LICH_LOI.get(str(nhip_line.get("_loi")), GHI_CHU_LICH_LOI["mes"]))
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


def _cap_xh(xs: Any) -> List[Tuple[str, float]]:
    """[(ten, gia tri)] tu cao_nhat / thap_nhat cua nd["xep_hang"]; phan tu rac / so khong doc duoc -> bo."""
    out: List[Tuple[str, float]] = []
    for x in xs if isinstance(xs, (list, tuple)) else []:
        if isinstance(x, (list, tuple)) and len(x) >= 2:
            v = chi_so.so(x[1])
            if v is not None:
                out.append((str(x[0]), v))
    return out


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
    # Cao / thap nhat lay tu nd["xep_hang"] khi co (nhan_dinh da xep, khong tinh lai -> hai doan khong lech nhau);
    # trang_thai chi dung dem so dong tren / duoi muc chung. nd cu chua co xep_hang -> tu xep tu trang_thai.
    nguon: List[Tuple[str, List[Tuple[str, float]], List[Tuple[str, float]]]] = []
    xh = [x for x in nd.get("xep_hang") or [] if isinstance(x, dict) and isinstance(x.get("chi_so"), str)]
    if xh:
        for x in xh:
            nguon.append((x["chi_so"], _cap_xh(x.get("cao_nhat")), _cap_xh(x.get("thap_nhat"))))
    else:
        for t, vals in theo.items():
            if len(vals) < 2:
                continue
            cao, thap = max(v for _, v in vals), min(v for _, v in vals)
            nguon.append((t, [(n, v) for n, v in vals if v == cao], [(n, v) for n, v in vals if v == thap]))
    for t, cao_ds, thap_ds in nguon:
        if len(out["chi_so"]) >= MAX_CHI_SO_NGANG_HANG:
            break
        if not cao_ds or not thap_ds or cao_ds[0][1] == thap_ds[0][1]:
            continue
        muc = _muc_chung(nd, t)
        vals = theo.get(t) or []

        def kem(v: float) -> Tuple[Optional[float]]:
            return (None if muc is None else round(v - muc, 2),)

        cn = [(n, v) + kem(v) for n, v in cao_ds][:3]
        tn = [(n, v) + kem(v) for n, v in thap_ds][:3]
        e: Dict[str, Any] = {"chi_so": t, "chieu": _chieu(t) or "chua_ro", "muc_chung": muc,
                             "so_dong": len(vals) or None, "cao_nhat": cn, "thap_nhat": tn}
        # Khong co gia tri tung dong (trang_thai) -> khong dem tren / duoi, khong in "0 tren 0 duoi" sai
        if muc is not None and len(vals) >= 2:
            e["tren"] = sum(1 for _, v in vals if v > muc)
            e["duoi"] = sum(1 for _, v in vals if v < muc)
        if e["chieu"] == "cao_tot":
            e["tot_nhat"], e["kem_nhat"] = cn, tn
        elif e["chieu"] == "thap_tot":
            e["tot_nhat"], e["kem_nhat"] = tn, cn
        out["chi_so"].append(e)
    out["co"] = bool(out["chi_so"])
    return out


# ------------------------------------------------------------------ ky so (lich su)
_SO = "0123456789"


def _gio_ok(b: str) -> bool:
    """Gio sau 'T' phai la HH:MM / HH:MM:SS / HH:MM:SS.mmm / HH:MM:SS.ffffff (so ASCII).
    Khong dau hai cham (HH, HHMM, HHMMSS) -> False de khong le thuoc ban Python.
    Phan thap phan chi dung 3 hoac 6 chu so (3.10 chi nhan 3/6, 3.11+ nhan moi so)."""
    n = len(b)
    if n < 5 or b[2] != ":":
        return False
    if b[0] not in _SO or b[1] not in _SO or b[3] not in _SO or b[4] not in _SO:
        return False
    if int(b[0:2]) > 23 or int(b[3:5]) > 59:
        return False
    if n == 5:
        return True
    if n < 8 or b[5] != ":":
        return False
    if b[6] not in _SO or b[7] not in _SO or int(b[6:8]) > 59:
        return False
    if n == 8:
        return True
    if b[8] != ".":
        return False
    f = b[9:]
    if len(f) not in (3, 6):
        return False
    for c in f:
        if c not in _SO:
            return False
    return True


def _ngay(v: Any) -> Optional[date]:
    """date tu date / datetime / chuoi 'YYYY-MM-DD...'; khong chac -> None (khong doan dinh dang dd/mm)."""
    if isinstance(v, bool):
        return None
    if isinstance(v, datetime):
        try:
            return v.date() if v.tzinfo is None else v.astimezone(gio_vn.VN).date()
        except Exception:
            return None
    if isinstance(v, date):
        try:
            date(v.year, v.month, v.day)
            return v
        except Exception:
            return None
    if not isinstance(v, str):
        return None
    try:
        s = v.translate(_AN).strip()
    except Exception:
        return None
    if len(s) < 10 or s[4] != "-" or s[7] != "-":
        return None
    p = s[:10]
    for i in (0, 1, 2, 3, 5, 6, 8, 9):
        if p[i] not in _SO:
            return None
    try:
        base = date(int(p[0:4]), int(p[5:7]), int(p[8:10]))
    except Exception:
        return None
    rest = s[10:]
    if not rest:
        return base
    if rest[0] not in ("T", "t", " "):
        return None
    tail = rest[1:]
    if not tail or tail[0] in " \t\n\r\x0b\x0c" or tail[0] in "Zz+-":
        return None
    tz_s, body = None, tail
    if body[-1] in "Zz":
        tz_s, body = "+00:00", body[:-1]
    else:
        k = max(body.rfind("+"), body.rfind("-"))
        if k >= 0:
            cand = body[k:]
            ok = (len(cand) == 6 and cand[3] == ":" and cand[1] in _SO and cand[2] in _SO
                  and cand[4] in _SO and cand[5] in _SO and int(cand[1:3]) <= 23 and int(cand[4:6]) <= 59)
            if not ok:
                return None
            tz_s, body = cand, body[:k]
    if tz_s is not None and (not body or body[-1] in " \t"):
        return None
    if not _gio_ok(body):
        return None
    try:
        if tz_s is not None:
            return datetime.fromisoformat(p + "T" + body + tz_s).astimezone(gio_vn.VN).date()
        dt = datetime.fromisoformat(p + "T" + body)
        if dt.tzinfo is not None:
            return dt.astimezone(gio_vn.VN).date()
        return dt.date()
    except Exception:
        return None


def _cuoi_thang(y: int, m: int) -> int:
    # Ngay 1 thang sau lui 1 ngay, khong monthrange (B64-8 gac grep: chi vai cho duoc tu tinh bien thang).
    # 12/9999 -> ValueError, ben goi bat -> None.
    y2, m2 = _lui_thang(y, m, -1)
    return (date(y2, m2, 1) - timedelta(days=1)).day


def _lui_thang(y: int, m: int, k: int) -> Tuple[int, int]:
    i = y * 12 + (m - 1) - k
    return i // 12, i % 12 + 1


def ky_truoc(d_from: Any, d_to: Any) -> Optional[Tuple[date, date]]:
    """Ky lien truoc cung do dai. Ky tron thang lich (thang / quy / nam: from ngay 1, to ngay cuoi thang) -> dung
    so thang lich lien truoc (09/2026 -> 08/2026, khong phai 30 ngay 02/08–31/08); con lai -> cung so ngay lien
    truoc. Dau vao rac / to < from / tran nam 1 -> None."""
    a, b = _ngay(d_from), _ngay(d_to)
    if a is None or b is None or b < a:
        return None
    try:
        if a.day == 1 and b.day == _cuoi_thang(b.year, b.month):
            k = (b.year * 12 + b.month) - (a.year * 12 + a.month) + 1
            y, m = _lui_thang(a.year, a.month, k)
            y2, m2 = _lui_thang(a.year, a.month, 1)
            return date(y, m, 1), date(y2, m2, _cuoi_thang(y2, m2))
        n = (b - a).days + 1
        tr = a - timedelta(days=1)
        return tr - timedelta(days=n - 1), tr
    except (ValueError, OverflowError):
        return None


def ba_thang_truoc(d_from: Any) -> Optional[Tuple[date, date]]:
    """3 thang lich tron truoc thang cua from (15/09/2026 -> 01/06/2026–31/08/2026): moc nen tu ky da dong,
    khong lay phan thang dang xet."""
    a = _ngay(d_from)
    if a is None:
        return None
    try:
        y, m = _lui_thang(a.year, a.month, 3)
        y2, m2 = _lui_thang(a.year, a.month, 1)
        return date(y, m, 1), date(y2, m2, _cuoi_thang(y2, m2))
    except (ValueError, OverflowError):
        return None


def nhan_ky(ky: Any) -> Optional[str]:
    """'dd/mm/yyyy–dd/mm/yyyy' cho ghi chu ky so (ben goi truyen vao lich_su qua nhan_ky_truoc / nhan_3thang)."""
    if not isinstance(ky, (tuple, list)) or len(ky) != 2:
        return None
    try:
        a, b = _ngay(ky[0]), _ngay(ky[1])
    except Exception:
        return None
    if a is None or b is None:
        return None
    try:
        if a > b:
            return None
    except Exception:
        return None
    try:
        sa = "%02d/%02d/%04d" % (a.day, a.month, a.year)
        sb = "%02d/%02d/%04d" % (b.day, b.month, b.year)
    except Exception:
        return None
    return "%s–%s" % (sa, sb)


# ------------------------------------------------------------------ lich su ky dong
# Bang MES dung lineCode / lineName, kho sun_dw dung line_code / model_code -> them ten cot kho vao nhom khoa
_KHOA_LS = (("line", _KHOA_LINE + ("line_code",)), ("model", _KHOA_MODEL + ("model_code",)))
PHIA_KY_TRUOC, PHIA_BA_THANG = "ky_truoc", "ba_thang"
_TEN_PHIA = {PHIA_KY_TRUOC: ("kỳ trước", "previous period"), PHIA_BA_THANG: ("3 tháng trước", "previous 3 months")}
LS_TOT, LS_KEM = "tốt hơn", "kém hơn"
LS_CAO, LS_THAP, LS_BANG = "cao hơn", "thấp hơn", "bằng"
GHI_CHU_KY_MO = "kỳ đang mở, không so lịch sử"


_KHOA_LINE_KHO = ("line_code", "lineCode", "line", "lineName", "lineId")


def dong_oee_kho(rows: Any) -> List[dict]:
    """Gop cac dong OEE kho (line x ngay) thanh MOT dong moi line de chi_so.gop doc duoc.

    work_minutes: tong cac ngay co lich (bo ngay None); loss_minutes: tong line_loss_minutes;
    operating_minutes = work - loss; ideal_minutes: tong ideal_minutes (chi giu khi MOI ngay doc duoc
    no_tact_qty == 0; thieu khoa / None / khong doc duoc / > 0 -> bo); actual_qty: tong out_qty;
    defect_count: tong defect_qty_manual.
    Ngay khong lich van cong san luong vao tu OP (H15=a). Khong lam tron, khong doan.
    """
    try:
        if rows is None or isinstance(rows, dict) or isinstance(rows, (str, bytes)):
            items: List[Any] = []
        else:
            try:
                items = list(rows)  # type: ignore[arg-type]
            except TypeError:
                items = []
        gom: Dict[Any, dict] = {}
        thu_tu: List[Any] = []
        for r in items:
            if not isinstance(r, dict):
                continue
            khoa: Any = None
            nhan: Optional[str] = None
            for kc in _KHOA_LINE_KHO:
                if kc in r:
                    c = _chuan(r.get(kc))
                    if c is not None:
                        khoa = c
                        try:
                            nhan = str(r.get(kc)).translate(_AN).strip() or None
                        except Exception:  # noqa: BLE001
                            nhan = None
                        break
            if khoa not in gom:
                gom[khoa] = {"nhan": nhan, "work": 0.0, "co_work": False, "thay_work": False,
                             "hong_work": False,
                             "loss": 0.0, "hong_loss": False, "ideal": 0.0, "hong_ideal": False,
                             "bo_ideal": False, "sl": 0.0, "hong_sl": False,
                             "loi": 0.0, "hong_loi": False}
                thu_tu.append(khoa)
            g = gom[khoa]
            if g["nhan"] is None and nhan is not None:
                g["nhan"] = nhan
            if "work_minutes" in r:
                g["thay_work"] = True
            w = r.get("work_minutes")
            if w is not None:
                v = chi_so.so(w)
                if v is None:
                    g["hong_work"] = True
                else:
                    g["work"] += v
                    g["co_work"] = True
            lo = r.get("line_loss_minutes")
            if lo is None:
                g["hong_loss"] = True
            else:
                v = chi_so.so(lo)
                if v is None:
                    g["hong_loss"] = True
                else:
                    g["loss"] += v
            im = r.get("ideal_minutes")
            if im is None:
                g["hong_ideal"] = True
            else:
                v = chi_so.so(im)
                if v is None:
                    g["hong_ideal"] = True
                else:
                    g["ideal"] += v
            v_nt = chi_so.so(r.get("no_tact_qty"))
            if v_nt is None or v_nt > 0:
                g["bo_ideal"] = True
            oq = r.get("out_qty")
            if oq is None:
                g["hong_sl"] = True
            else:
                v = chi_so.so(oq)
                if v is None:
                    g["hong_sl"] = True
                else:
                    g["sl"] += v
            dq = r.get("defect_qty_manual")
            if dq is None:
                g["hong_loi"] = True
            else:
                v = chi_so.so(dq)
                if v is None:
                    g["hong_loi"] = True
                else:
                    g["loi"] += v
        out: List[dict] = []
        for k in sorted([x for x in thu_tu if x is not None]) + ([None] if None in gom else []):
            g = gom[k]
            d: Dict[str, Any] = {}
            if g["nhan"] is not None:
                d["line_code"] = g["nhan"]
            if g["co_work"] and not g["hong_work"] and math.isfinite(g["work"]):
                d["work_minutes"] = g["work"]
            if not g["hong_loss"] and math.isfinite(g["loss"]) and (g["co_work"] or not g["thay_work"]):
                d["loss_minutes"] = g["loss"]
            if ("work_minutes" in d and "loss_minutes" in d
                    and math.isfinite(d["work_minutes"] - d["loss_minutes"])):
                d["operating_minutes"] = d["work_minutes"] - d["loss_minutes"]
            if not g["bo_ideal"] and not g["hong_ideal"] and math.isfinite(g["ideal"]):
                d["ideal_minutes"] = g["ideal"]
            if not g["hong_sl"] and math.isfinite(g["sl"]):
                d["actual_qty"] = g["sl"]
            if not g["hong_loi"] and math.isfinite(g["loi"]):
                d["defect_count"] = g["loi"]
            out.append(d)
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("dong_oee_kho loi (%s) -> tra []", type(e).__name__)
        return []


def _gop_ls(rows: List[dict], t: str) -> Tuple[Optional[float], List[Dict[str, Any]]]:
    """(gia tri Σtu ÷ Σmau cua chi_so.gop, ly_do_ma khi khong gop). Tach rieng de test dot bien TB cong % bat duoc.
    BAI 56 v5: ly do la MA cua chi_so (cau dung luc hien thi theo ngon ngu: ktl.ly_do_gop)."""
    g = chi_so.gop(rows, t)
    if not g.get("gop"):
        return None, list(g.get("ly_do_ma") or [])
    return chi_so.so(g.get("gia_tri")), []


def _huong_ls(chenh: float, chieu: Optional[str]) -> Tuple[str, Optional[str]]:
    """(cao hon / thap hon / bang, tot hon / kem hon hoac None). Chieu chua ro -> chi cao / thap, khong tot / kem."""
    if chenh == 0:
        return LS_BANG, None
    huong = LS_CAO if chenh > 0 else LS_THAP
    if chieu == "cao_tot":
        return huong, LS_TOT if chenh > 0 else LS_KEM
    if chieu == "thap_tot":
        return huong, LS_TOT if chenh < 0 else LS_KEM
    return huong, None


def _nhom_khoa(ds: List[dict], cots: Sequence[str]) -> Tuple[Dict[str, List[dict]], Dict[str, str]]:
    nhom: Dict[str, List[dict]] = {}
    ten: Dict[str, str] = {}
    for r in ds:
        k, n = _nhan(r, cots)
        if k is None:
            continue
        nhom.setdefault(k, []).append(r)
        ten.setdefault(k, n)
    return nhom, ten


def _nhan_str(v: Any) -> Optional[str]:
    if not isinstance(v, str):
        return None
    s = v.translate(_AN).strip()[:40]
    return s or None


def lich_su(ds_hien: Any, ds_ky_truoc: Any, ds_3thang: Any, t: Any, ky_mo: Any = False,
            nhan_ky_truoc: Any = None, nhan_3thang: Any = None) -> Dict[str, Any]:
    """So chi so t cua bang hien voi ky truoc va 3 thang truoc (du lieu ky dong tu kho, ben goi lay roi dua vao).

    Moi phia gop bang chi_so.gop (Σtu ÷ Σmau, H42 b — khong TB cong %). Theo line (roi model) khi khoa chuan hoa
    cua bang hien co mat o phia cu; khong khop khoa nao -> chi ca bang + ghi chu. Chenh = hien − cu (diem % / don
    vi), huong theo chieu chi so. ky_mo -> khong so (ky dang mo so voi ky dong la khap khieng). Phia None (kho
    chua co / snapshot thieu) hoac 0 dong -> bo phia do + ghi chu, KHONG lap 0. Khong nem loi."""
    out: Dict[str, Any] = {"co": False, "chi_so": None, "chieu": "chua_ro", "theo": None, "khoa": None,
                           "hien": None, "so": [], "line": [], "con_lai": 0, "bo": [], "ghi_chu": []}
    try:
        return _lich_su(out, ds_hien, ds_ky_truoc, ds_3thang, t, ky_mo, nhan_ky_truoc, nhan_3thang)
    except Exception as e:  # noqa: BLE001
        logger.warning("lich_su loi (%s) -> bo", type(e).__name__)
        return {"co": False, "so": [], "line": [], "bo": [], "ghi_chu": []}


def _bo_ls(out: Dict[str, Any], phia: Optional[str], ly_do: str, nhan: Optional[str], vi: str, so: int = 0,
           ly_do_ma: Optional[List[Dict[str, Any]]] = None) -> None:
    b = {"phia": phia, "ly_do": ly_do, "nhan": nhan, "so": so}
    if ly_do_ma:
        b["ly_do_ma"] = ly_do_ma  # ly do cua chi_so.gop (ma + tham so tho) — ban en dung cau tu day
    out["bo"].append(b)
    out["ghi_chu"].append(vi)


def _lich_su(out: Dict[str, Any], ds_hien: Any, ds_ky_truoc: Any, ds_3thang: Any, t: Any, ky_mo: Any,
             nhan_ky_truoc: Any, nhan_3thang: Any) -> Dict[str, Any]:
    # Gia tri la (chuoi, NaN) cung coi la mo: khong chac thi khong so voi ky dong
    if ky_mo:
        out["ky_mo"] = True
        _bo_ls(out, None, "ky_mo", None, GHI_CHU_KY_MO)
        return out
    ten_t = str(t or "").strip()
    ten_t = chi_so._TEN.get(ten_t, ten_t)
    if ten_t not in chi_so.SO:
        _bo_ls(out, None, "chi_so_la", None, "chỉ số %r không có trong sổ — chưa so lịch sử" % ten_t[:30])
        return out
    out["chi_so"] = ten_t
    out["chieu"] = _chieu(ten_t) or "chua_ro"
    hien = _ds(ds_hien)
    if not hien:
        _bo_ls(out, None, "hien_rong", None, "bảng hiện tại không có dòng — chưa so lịch sử")
        return out
    v_hien, ly_do = _gop_ls(hien, ten_t)
    if v_hien is None:
        _bo_ls(out, None, "hien_khong_gop", None, "bảng hiện tại không gộp được (%s) — chưa so lịch sử"
               % ktl.ly_do_gop(ly_do, "vi"), ly_do_ma=ly_do)
        return out
    out["hien"] = {"gia_tri": v_hien, "so_dong": len(hien)}

    phia_ds: List[Tuple[str, Optional[str], List[dict]]] = []
    for phia, ds_cu, nhan in ((PHIA_KY_TRUOC, ds_ky_truoc, nhan_ky_truoc), (PHIA_BA_THANG, ds_3thang, nhan_3thang)):
        nhan = _nhan_str(nhan)
        ten_vi = _TEN_PHIA[phia][0] + (" (%s)" % nhan if nhan else "")
        if not isinstance(ds_cu, list):
            _bo_ls(out, phia, "thieu", nhan, "%s: kho chưa có dữ liệu kỳ đóng — bỏ so" % ten_vi)
            continue
        cu = _ds(ds_cu)
        if not cu:
            _bo_ls(out, phia, "0_dong", nhan, "%s: 0 dòng — bỏ so" % ten_vi)
            continue
        v_cu, ly_do = _gop_ls(cu, ten_t)
        if v_cu is None:
            _bo_ls(out, phia, "khong_gop", nhan, "%s: không gộp được (%s) — bỏ so" % (ten_vi, ktl.ly_do_gop(ly_do, "vi")),
                   ly_do_ma=ly_do)
            continue
        chenh = round(v_hien - v_cu, 2)
        huong, danh_gia = _huong_ls(chenh, _chieu(ten_t))
        out["so"].append({"phia": phia, "nhan": nhan, "gia_tri": v_cu, "so_dong": len(cu), "chenh": chenh,
                          "huong": huong, "danh_gia": danh_gia})
        if phia == PHIA_BA_THANG:
            out["so"][-1]["so_thang"] = 3  # chu "3 tháng trước" trong loi co nguon cho tang 7 kiem_so
        phia_ds.append((phia, nhan, cu))
    if not out["so"]:
        return out
    out["co"] = True

    # Theo line / model: nhom khoa dau tien bang hien co; chi lay khoa co mat o it nhat mot phia cu
    for loai, cots in _KHOA_LS:
        nhom_h, ten_h = _nhom_khoa(hien, cots)
        if not nhom_h:
            continue
        out["khoa"] = loai
        nhom_cu = {phia: _nhom_khoa(cu, cots)[0] for phia, _n, cu in phia_ds}
        khop = [k for k in nhom_h if any(k in g for g in nhom_cu.values())]
        if not khop:
            _bo_ls(out, None, "khoa_khong_khop", None, "%s bảng hiện tại không khớp %s kỳ so — chỉ so cả bảng"
                   % (loai, loai))
            break
        if len(nhom_h) < 2:
            break  # mot line: dong ca bang da la line do
        out["theo"] = loai
        khong_gop = 0
        for k in nhom_h:
            v_l, _ly = _gop_ls(nhom_h[k], ten_t)
            if v_l is None:
                if k in khop:
                    khong_gop += 1
                continue
            e: Dict[str, Any] = {"ten": ten_h[k], "gia_tri": v_l, "so": []}
            for phia, nhan, _cu in phia_ds:
                g = nhom_cu[phia].get(k)
                v_c = _gop_ls(g, ten_t)[0] if g else None
                if v_c is None:
                    continue
                c = round(v_l - v_c, 2)
                h, dg = _huong_ls(c, _chieu(ten_t))
                e["so"].append({"phia": phia, "gia_tri": v_c, "chenh": c, "huong": h, "danh_gia": dg})
            if e["so"]:
                out["line"].append(e)
            elif k in khop:
                khong_gop += 1
        if khong_gop:
            _bo_ls(out, None, "line_khong_gop", None,
                   "%d %s khớp kỳ so nhưng không gộp được — không so theo %s" % (khong_gop, loai, loai), khong_gop)
        thieu = len(nhom_h) - len(khop)
        if thieu:
            _bo_ls(out, None, "line_thieu", None, "%d %s không có ở kỳ so" % (thieu, loai), thieu)
        break
    out["con_lai"] = max(0, len(out["line"]) - MAX_LINE_LICH_SU)
    return out


# ------------------------------------------------------------------ goi y nguong (cho B65-3b luot 2)
def _so_huu_han(v: Any) -> Optional[Any]:
    """int/float that (khong bool), huu han -> giu NGUYEN gia tri; khac -> None. Khong ep kieu chuoi."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    try:
        ok = math.isfinite(v)
    except (TypeError, ValueError, OverflowError):
        return None
    return v if ok else None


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
        for e in nh.get("chi_so") if isinstance(nh.get("chi_so"), list) else []:
            try:
                t = e.get("chi_so") if isinstance(e, dict) else None
                if not isinstance(t, str) or _chieu(t) is None:
                    continue
                da.add(t)
                if e.get("muc_chung") is not None:
                    m = _so_huu_han(e.get("muc_chung"))
                    if m is not None:
                        out.append({"loai": "muc_chung", "chi_so": t, "gia_tri": m})
                if e.get("tot_nhat"):
                    tn = e.get("tot_nhat")
                    if isinstance(tn, (list, tuple)) and len(tn) >= 1:
                        o0 = tn[0]
                        if isinstance(o0, (list, tuple)) and len(o0) >= 2:
                            ten, vv = o0[0], o0[1]
                            v = _so_huu_han(vv)
                            if isinstance(ten, str) and ten != "" and v is not None:
                                out.append({"loai": "tot_nhat", "chi_so": t, "gia_tri": v, "ten": ten,
                                            "don_vi_dem": nh.get("don_vi_dem")})
            except Exception as ex:  # noqa: BLE001 -- phan tu rac: bo rieng, giu phan tu tot khac
                # debug + chi ten loi: de lan dau vet khi can, khong lo gia tri vao log, khong on warning
                logger.debug("goi_y_nguong bo phan tu (%s)", type(ex).__name__)
                continue
        # Bang khong xep hang duoc (nhieu dong / line) van co muc chung bang
        # tong khong phai dict (nd hong / ban cu) -> khong co muc chung, khong lap qua so nguyen (TypeError)
        for t in (nd.get("tong") if isinstance(nd.get("tong"), dict) else {}):
            if t in da or _chieu(t) is None or not isinstance(nd.get("so_dong"), int) or nd["so_dong"] < 2:
                continue
            m = _muc_chung(nd, t)
            if _so_huu_han(m) is not None:
                out.append({"loai": "muc_chung", "chi_so": t, "gia_tri": m})
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("goi_y_nguong loi (%s)", type(e).__name__)
        return []


# ------------------------------------------------------------------ gom
def tinh_moc(rows: Any, nd: Any, nhip_line: Any = None, lich_su: Any = None) -> Dict[str, Any]:
    """Moc noi tai cua bang theo ban nhan dinh nd (ky_mo, nha_may, ky, tinh_den lay tu nd). Nhip chi khi ky dang mo;
    lich_su (ket qua ham lich_su, dict hoac list dict) chi khi ky dong — ky mo thi thay bang ghi chu "khong so".
    Khong bao gio nem loi: hong -> {} (cau tra loi van di, chi mat dong moc)."""
    try:
        ds = _ds(rows)
        nd_ = nd if isinstance(nd, dict) else {}
        moc: Dict[str, Any] = {"ky_mo": bool(nd_.get("ky_mo")), "ke_hoach": ke_hoach(ds, nd_),
                               "ngang_hang": ngang_hang(ds, nd_), "nhip": None, "lich_su": None}
        if moc["ky_mo"]:
            moc["nhip"] = nhip(ds, nhip_line, nd_.get("nha_may"), nd_, nd_.get("ky"), nd_.get("tinh_den"))
        if lich_su is not None:
            ls = [x for x in (lich_su if isinstance(lich_su, list) else [lich_su]) if isinstance(x, dict)]
            # Ben goi lo truyen lich su cho ky mo -> khong in so ky dong, chi ghi chu (luat ky mo khong so lich su)
            moc["lich_su"] = ([{"co": False, "so": [], "line": [], "bo": [{"phia": None, "ly_do": "ky_mo",
                                                                             "nhan": None}],
                                "ghi_chu": [GHI_CHU_KY_MO]}] if moc["ky_mo"] else ls[:MAX_CHI_SO_LICH_SU])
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


_NHIP_EN = {NHIP_NHANH: "ahead of pace by %s pts", NHIP_CHAM: "behind pace by %s pts", NHIP_DUNG: "on pace"}
_NHIP_VI = {NHIP_NHANH: "nhanh hơn nhịp %s điểm", NHIP_CHAM: "chậm hơn nhịp %s điểm", NHIP_DUNG: "đúng nhịp"}
_BO_EN = {"không có lịch ca": "no shift calendar", "ngoài ca": "outside shift", "chưa có phút làm":
          "no working minutes yet", "KH không dùng được": "plan unusable"}


def _cau_nhip(x: Dict[str, Any], vi: bool) -> str:
    mau = (_NHIP_VI if vi else _NHIP_EN).get(x.get("nhip"), "")
    return mau % _fmt(abs(x["chenh"]), vi) if "%s" in mau else mau


_LS_EN = {LS_CAO: "higher", LS_THAP: "lower", LS_BANG: "same", LS_TOT: "better", LS_KEM: "worse"}
_BO_LS_EN = {"ky_mo": "period still running — no comparison with closed periods",
             "thieu": "%s: no closed-period data in the warehouse — skipped",
             "0_dong": "%s: 0 rows — skipped", "khong_gop": "%s: cannot be aggregated%s — skipped",
             "hien_rong": "current table has no rows — history not compared",
             "hien_khong_gop": "current table cannot be aggregated%s — history not compared",
             "chi_so_la": "unknown metric — history not compared",
             "khoa_khong_khop": "%s keys do not match the comparison periods — whole table only",
             "line_thieu": "%d %s(s) not present in the comparison periods",
             "line_khong_gop": "%d %s(s) match the comparison periods but cannot be aggregated"}


def _chenh_ls(x: Dict[str, Any], t: str, vi: bool) -> str:
    """'cao hơn 2,1 điểm (tốt hơn)' — gia tri tuyet doi + chu huong, khong dau +/− (huong da noi bang chu)."""
    c = chi_so.so(x.get("chenh"))
    if c is None:
        return ""
    h = x.get("huong")
    if h == LS_BANG or c == 0:
        return "bằng" if vi else "same"
    dv = (chi_so.SO.get(t) or {}).get("don_vi", "")
    don = (" điểm" if vi else " pts") if dv == "%" else (" " + dv if dv else "")
    s = (h if vi else _LS_EN.get(h, h)) + " " + ("" if vi else "by ") + _fmt(abs(c), vi) + don
    dg = x.get("danh_gia")
    if dg in (LS_TOT, LS_KEM):
        s += " (%s)" % (dg if vi else _LS_EN[dg])
    return s


def _dong_lich_su(ls: Dict[str, Any], vi: bool) -> Tuple[List[str], List[str]]:
    """(dong van ban, ghi chu) cua mot ket qua lich_su. Ghi chu ban en dung tu ma ly do (bo), khong in tieng Viet."""
    ghi: List[str] = []
    if vi:
        ghi.extend(g for g in ls.get("ghi_chu") or [] if isinstance(g, str))
    else:
        for b in ls.get("bo") or []:
            if not isinstance(b, dict) or b.get("ly_do") not in _BO_LS_EN:
                continue
            mau, ld = _BO_LS_EN[b["ly_do"]], b["ly_do"]
            # BAI 56 v5: ly do cua chi_so.gop dung cau ban en tu ma (truoc day ban en bo mat ly do)
            vi_sao = " (%s)" % ktl.ly_do_gop(b["ly_do_ma"], "en") if b.get("ly_do_ma") else ""
            if ld in ("thieu", "0_dong", "khong_gop"):
                ten = _TEN_PHIA.get(b.get("phia"), ("", "?"))[1] + (" (%s)" % b["nhan"] if b.get("nhan") else "")
                ghi.append(mau % (ten, vi_sao) if ld == "khong_gop" else mau % ten)
            elif ld == "hien_khong_gop":
                ghi.append(mau % vi_sao)
            elif ld == "khoa_khong_khop":
                ghi.append(mau % (ls.get("khoa") or "line").capitalize())
            elif ld in ("line_thieu", "line_khong_gop"):
                ghi.append(mau % (b.get("so") or 0, ls.get("khoa") or "line"))
            else:
                ghi.append(mau)
    t = ls.get("chi_so")
    hien = ls.get("hien") if isinstance(ls.get("hien"), dict) else {}
    if not ls.get("co") or t not in chi_so.SO or hien.get("gia_tri") is None:
        return [], ghi
    m = chi_so.SO[t]
    ten = m.get("ten_vi" if vi else "ten_en", t)
    phan = []
    for x in ls.get("so") or []:
        if not isinstance(x, dict) or x.get("phia") not in _TEN_PHIA:
            continue
        nhan = x.get("nhan")
        ten_p = _TEN_PHIA[x["phia"]][0 if vi else 1] + ((" " + nhan) if isinstance(nhan, str) and nhan else "")
        phan.append("%s: %s → %s" % (ten_p, _gt(x.get("gia_tri"), t, vi), _chenh_ls(x, t, vi)))
    if not phan:
        return [], ghi
    dong = [("- Lịch sử kỳ đóng — %s (Σ/Σ) kỳ này %s; " if vi else
             "- Closed-period history — %s (Σ/Σ) this period %s; ") % (ten, _gt(hien["gia_tri"], t, vi))
            + "; ".join(phan) + "."]
    lines = [e for e in ls.get("line") or [] if isinstance(e, dict)]
    if lines:
        loai = ls.get("theo") or "line"
        tung = []
        for e in lines[:MAX_LINE_LICH_SU]:
            ss = ", ".join("%s %s → %s" % ("so " + _TEN_PHIA[x["phia"]][0] if vi else "vs " + _TEN_PHIA[x["phia"]][1],
                                            _gt(x.get("gia_tri"), t, vi), _chenh_ls(x, t, vi))
                           for x in e.get("so") or [] if isinstance(x, dict) and x.get("phia") in _TEN_PHIA)
            tung.append("%s %s (%s)" % (e.get("ten"), _gt(e.get("gia_tri"), t, vi), ss))
        if ls.get("con_lai"):
            tung.append(("các %s khác (%d) không liệt kê" if vi else "%d other %ss not listed")
                        % ((loai, ls["con_lai"]) if vi else (ls["con_lai"], loai)))
        dong.append(("- Lịch sử theo %s: " if vi else "- History by %s: ") % loai + "; ".join(tung) + ".")
    return dong, ghi


def van_ban_moc(moc: Any, vi: Any = True) -> str:
    """Doan MOC NOI TAI cho prompt (<= VAN_BAN_MOC_TOI_DA ky tu, cat theo dong). Khong co moc nao -> ""."""
    try:
        return _van_ban_moc(moc, ktl.ngon_ngu(vi) == 0)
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

    ls_ds = moc.get("lich_su")
    for ls in (ls_ds if isinstance(ls_ds, list) else [ls_ds] if isinstance(ls_ds, dict) else [])[:MAX_CHI_SO_LICH_SU]:
        if isinstance(ls, dict):
            d, g = _dong_lich_su(ls, vi)
            dong.extend(d)
            ghi_chu.extend(g)

    nh = moc.get("nhip") if isinstance(moc.get("nhip"), dict) else {}
    ghi_chu.extend((g if vi else _GHI_CHU_LICH_LOI_EN.get(g, g)) for g in nh.get("ghi_chu") or [] if isinstance(g, str))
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
            # Muc chung = nd["tong"] Σ/Σ tren MOI dong (ke ca dong bat thuong bi loai khoi xep hang) -> noi ro
            s = ("- Ngang hàng — %s (mức chung bảng %s, gồm mọi dòng): " if vi else
                 "- Peers — %s (table-wide level %s, all rows included): ") % (ten, _gt(e["muc_chung"], t, vi))
            if isinstance(e.get("tren"), int) and isinstance(e.get("duoi"), int):
                s += ("%d %s trên, %d %s dưới mức chung; " if vi else "%d %s above, %d %s below it; ") % (
                    e["tren"], dv, e["duoi"], dv)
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
