"""B65-1 (tang 5) — BAN NHAN DINH: moi phan "danh gia" cua Sun do MA tinh, LLM chi dien dat lai.

Truoc day LLM nhan nguong KPI cung (95 / 1,5 / 98 / 75...) chua ai duyet, tu cham dat/khong dat, tu lay
trung binh cong %, tu khuyen nghi — cung mot bang moi lan ra mot ket luan, ky dang chay van bi cham "khong dat".
Tu nay:
  - tong toan bang = chi_so.gop (H42 b: Σtu ÷ Σmau), khong bao gio trung binh cong %;
  - trang thai tung dong x chi so theo thu tu uu tien: bat thuong > ky dang mo > khong co nguong > dat / khong dat;
  - nguong chi lay tu config/danh_gia.yaml (H36 c: hien rong -> moi trang thai la "khong co nguong");
  - xep hang chi khi bang co >= 2 line/model khac nhau, moi cai dung 1 dong (bang nhieu dong / line thi xep
    tung dong la so sanh khap khieng);
  - xu huong chi noi "tang / giam / di ngang" kem so, khong dung chu "cai thien".
Chi dung stdlib (+ yaml da co san trong du an). Dau vao rac khong nem loi: khong chac -> khong ket luan.
"""
from __future__ import annotations

import contextvars
import logging
import math
import os
import statistics
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.ai import lich_ca
from app.dw import gio_vn
from app.planner import chi_so

logger = logging.getLogger(__name__)

TT_BAT_THUONG = "bất thường"
TT_KY_MO = "kỳ đang mở"
TT_KHONG_NGUONG = "không có ngưỡng"
TT_DAT = "đạt"
TT_KHONG_DAT = "không đạt"

VAN_BAN_TOI_DA = 1500

# B65-3b: ten goi, chieu tot, tran 100, mau, tu / mau... cua moi chi so lay tu SO CHI SO (muc `chi_so` trong
# config/danh_gia.yaml, nap o chi_so.SO) — khong con danh sach chi so cung o day. Doc chi_so.SO moi lan goi (khong
# chep ra bien rieng) de chi co mot ban.
_LY_DO_EN = {"âm": "negative", "> 100": "> 100", "mẫu âm": "negative denominator"}

# Ten chi so vi / en theo so chi so — sinh tu so luc nap module
_TEN_VI = {k: m["ten_vi"] for k, m in chi_so.SO.items()}
_TEN_EN = {k: m["ten_en"] for k, m in chi_so.SO.items()}

NGUON_CHINH_THUC = "chinh_thuc"
NGUON_GIA_DINH = "gia_dinh"

_KHOA_LINE = ("lineCode", "line", "lineName", "lineId")
_KHOA_MODEL = ("model", "modelCode", "modelName", "itemCode")
_KHOA_THOI_GIAN = ("date", "month", "week")

_DUONG_DAN_NGUONG = os.path.join(os.path.dirname(__file__), "..", "config", "danh_gia.yaml")

# B65-3b luot 2 (H53): nguong nguoi dung dat trong hoi thoai, app.py dat MOT lan dau moi luot (doc session_contexts).
# Dung contextvar (nhu kiem_so) vi nhan_dinh duoc goi o nhieu cho (planner, hoi bang cu, synthesis, du phong) —
# truyen tay qua tung tang de sot mot cho la cham theo nguong khac nhau trong cung mot cau tra loi.
_NGUONG_LUOT: contextvars.ContextVar[Optional[Dict[str, Any]]] = contextvars.ContextVar(
    "sun_nguong_gia_dinh", default=None)


def dat_nguong_luot(gd: Any) -> None:
    """Goi dau moi luot: gd = {chi_so: {min|max}} cua hoi thoai (rong / sai kieu -> khong co)."""
    _NGUONG_LUOT.set(dict(gd) if isinstance(gd, dict) and gd else None)


def nguong_luot() -> Optional[Dict[str, Any]]:
    return _NGUONG_LUOT.get()


# ------------------------------------------------------------------ nguong
def nap_nguong(path: Optional[str] = None) -> Dict[str, Any]:
    """Read the `nguong` section of danh_gia.yaml. Missing file or a
    non-dict section -> {} (= no thresholds, no scoring); a syntax error
    or duplicate key raises YamlChatLoi."""
    try:
        from app.yaml_chat import nap_chat

        with open(path or _DUONG_DAN_NGUONG, encoding="utf-8") as fh:
            data = nap_chat(fh) or {}
    except OSError as e:  # noqa: BLE001 — missing thresholds must not break the answer
        logger.warning("Khong doc duoc danh_gia.yaml (%s) -> coi nhu khong co nguong", type(e).__name__)
        return {}
    ng = data.get("nguong") if isinstance(data, dict) else None
    return ng if isinstance(ng, dict) else {}


def _chuan_nguong(n: Any, ten: str) -> Optional[Dict[str, float]]:
    """Nguong hop le voi chieu tot trong so: cao_tot chi {min}, thap_tot chi {max}, khoang ca hai (min <= max).
    Lech chieu (vd OEE {max}) / sai kieu / chi so khong cham -> None: nguong chua ro y, khong doan."""
    m = chi_so.SO.get(ten)
    if not isinstance(n, dict) or not m:
        return None
    co = {c: chi_so.so(n.get(c)) for c in ("min", "max") if c in n}
    if any(v is None for v in co.values()):
        return None
    can = {"cao_tot": {"min"}, "thap_tot": {"max"}, "khoang": {"min", "max"}}.get(m["chieu"])
    if not can or set(co) != can:
        return None
    if len(co) == 2 and co["min"] > co["max"]:
        return None
    return co


def _ten_chi_so(k: Any) -> Optional[str]:
    """Khoa nguong co the la ten chuan, ten goi hoac ten cot ("oee_pct") -> ten chuan trong so."""
    k = str(k or "").strip()
    return k if k in chi_so.SO else chi_so.chi_so_cua_cot(k)


def _nguong_cua(nguong: Dict[str, Any], nha_may: Optional[str], ten: str,
                gia_dinh: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Nguong cho chi so `ten`: {min|max..., "nguon"}. Thu tu: nguong nguoi dung dat (H53: ap moi nha may, thang
    nguong chinh thuc vi do la dieu nguoi dung dang hoi) > nguong rieng nha may > '*'. Sai kieu -> None.
    Chi so `gia_dinh` (H50: so tuyet doi) chi nhan nguong nguoi dung dat."""
    m = chi_so.SO.get(ten)
    if not m or m["chieu"] == "khong_cham":
        return None
    if isinstance(gia_dinh, dict):
        for k, n in gia_dinh.items():
            if _ten_chi_so(k) == ten:
                c = _chuan_nguong(n, ten)
                if c is not None:
                    return dict(c, nguon=NGUON_GIA_DINH)
    if m["cham"] == "gia_dinh" or not isinstance(nguong, dict):
        return None
    for k in ((str(nha_may).strip() if nha_may else None), "*"):
        if not k:
            continue
        theo_nm = nguong.get(k)
        if not isinstance(theo_nm, dict):
            continue
        c = _chuan_nguong(theo_nm.get(ten), ten)
        if c is not None:
            return dict(c, nguon=NGUON_CHINH_THUC)
    return None


def _dat(v: float, n: Dict[str, Any]) -> bool:
    return ("min" not in n or v >= n["min"]) and ("max" not in n or v <= n["max"])


def _khoang_cach(v: float, n: Dict[str, Any]) -> float:
    """Khoang cach toi nguong theo don vi cua chi so (ty le: diem %, H52); dat -> 0. Duong = can them, am = can giam."""
    if "min" in n and v < n["min"]:
        return round(n["min"] - v, 2)
    if "max" in n and v > n["max"]:
        return round(n["max"] - v, 2)
    return 0.0


def _them_pcs(r: dict, ten: str, n: Dict[str, Any]) -> Optional[int]:
    """H52: chi so dat ke hoach — so pcs con thieu de cham nguong min (ceil(min% x KH − TT)). Khong tinh duoc -> None."""
    m = chi_so.SO.get(ten) or {}
    if m.get("gop") != "dat_ke_hoach" or "min" not in n:
        return None
    phan = chi_so._CONG_THUC["dat_ke_hoach"]
    _c1, tt = chi_so._cot(r, phan["tu"])
    _c2, kh = chi_so._cot(r, phan["mau"])
    return chi_so.can_them_de_dat(tt, kh, n["min"])


# ------------------------------------------------------------------ tien ich
def _gia_tri(r: dict, ten: str) -> Tuple[Optional[str], Optional[float]]:
    """(cot, so) cua chi so `ten` trong dong; cot co mat ma khong doc duoc so -> (cot, None)."""
    co_mat = None
    for cot in (chi_so.SO.get(ten) or {}).get("cot") or []:
        if cot not in r or r.get(cot) in (None, ""):
            continue
        v = chi_so.so(r.get(cot))
        if v is not None:
            return cot, v
        co_mat = co_mat or cot
    if co_mat is None:
        # Bang chua qua enrich_rows (vd thong ke theo model tu kho): tinh tu cot tu / mau qua chi_so, cung cong
        # thuc enrich_rows -> cung so (chi chi so `tinh_tu_dong` trong so)
        v = chi_so.tinh_dong(r, ten)
        if v is not None:
            return "Σ", v
    return co_mat, None


def _nhan_dong(r: dict) -> str:
    # Moi nhom lay MOT cot dau tien co gia tri (ma line thang ten line) de nhan ngan ma van phan biet duoc dong
    bits = []
    for nhom in (_KHOA_LINE, _KHOA_MODEL, _KHOA_THOI_GIAN, ("shift",)):
        v = next((r.get(k) for k in nhom if r.get(k) not in (None, "") and not isinstance(r.get(k), (dict, list))), None)
        if v is not None:
            bits.append(str(v))
    return " ".join(bits) or "?"


def _khoa_xep_hang(rows: List[dict]) -> Optional[str]:
    """Cot dinh danh (line, roi model) ma moi dong co gia tri rieng: >= 2 gia tri, khong trung. Khong co -> None."""
    for nhom in (_KHOA_LINE, _KHOA_MODEL):
        k = next((c for c in nhom if all(isinstance(r, dict) and r.get(c) not in (None, "") for r in rows)), None)
        if k is None:
            continue
        ds = [str(r.get(k)) for r in rows]
        if len(set(ds)) >= 2 and len(set(ds)) == len(ds):
            return k
        return None  # co cot line nhung trung dong -> khong xep (khong lui sang model, de khoi xep khap khieng)
    return None


def _ky(ky: Any, nguon: Any) -> Tuple[str, str]:
    d_from = d_to = ""
    if isinstance(ky, (tuple, list)) and len(ky) == 2:
        d_from, d_to = str(ky[0] or "")[:10], str(ky[1] or "")[:10]
    if not d_to and isinstance(nguon, dict):
        d_from, d_to = str(nguon.get("from") or "")[:10], str(nguon.get("to") or "")[:10]
    return d_from, d_to


def _co_chi_so(rows: List[dict], ten: str) -> bool:
    """Bang co mang chi so nay (cot % hoac cot tu / mau) — chi khi do moi dua vao tong."""
    m = chi_so.SO.get(ten)
    if not m:
        return False
    keys = set()
    for r in rows:
        keys.update(r.keys())
    co = lambda cots: any(c in keys for c in cots)  # noqa: E731
    if co(m["cot"]) or co(m["nhan_dien_cot"]):
        return True
    phan = chi_so._CONG_THUC.get(m["gop"]) if m["tinh_tu_dong"] else None
    return bool(phan) and all(co(cots) for cots in phan.values())


def _rong(entity: Any, n: int) -> Dict[str, Any]:
    return {"entity": entity, "so_dong": n, "ky": ("", ""), "nha_may": None, "ky_mo": False, "tinh_den": None,
            "ngay": None, "tong": {}, "trang_thai": [], "bat_thuong": [], "lech": [], "xep_hang": [],
            "xu_huong": None, "co_nguong": False, "khoa_xep_hang": None, "vuot_ke_hoach": [], "ky_mo_nguong": {},
            "moc": {}}


# ------------------------------------------------------------------ nhan dinh
def nhan_dinh(rows: Any, entity: Any = "production", ky: Any = None, nguon: Any = None,
              nha_may: Any = None, nguong: Optional[Dict[str, Any]] = None,
              nguong_gia_dinh: Optional[Dict[str, Any]] = None, nhip_line: Any = None,
              lich_su: Any = None) -> Dict[str, Any]:
    """Ban nhan dinh tat dinh cho bang `rows`. ky = (from, to); nguon = _src_plan cua app.py (factory/from/to).

    nguong=None -> doc danh_gia.yaml (test tiem dict gia vao day). nguong_gia_dinh = nguong nguoi dung dat trong hoi
    thoai {chi_so: {min|max}} (H50/H53: ap moi nha may); None -> nguong cua luot (dat_nguong_luot), {} -> khong
    dung nguong nguoi dung. nhip_line = lich_ca.nhip_ngay (app.py chi lay khi ky mo 1 ngay TMS) -> nd["moc"]["nhip"].
    lich_su = ket qua moc_noi_tai.lich_su (app.py chi lay tu kho khi ky DONG) -> nd["moc"]["lich_su"].
    Khong bao gio nem loi.
    """
    try:
        ds = [r for r in (rows if isinstance(rows, list) else []) if isinstance(r, dict)]
    except Exception:  # noqa: BLE001
        ds = []
    if nguong_gia_dinh is None:
        nguong_gia_dinh = _NGUONG_LUOT.get()
    try:
        return _nhan_dinh(ds, entity, ky, nguon, nha_may, nguong, nguong_gia_dinh, nhip_line, lich_su)
    except Exception as e:  # noqa: BLE001 — ban nhan dinh hong thi bo, cau tra loi van di (khong cham gi)
        logger.warning("nhan_dinh loi (%s) -> ban rong", type(e).__name__)
        return _rong(entity, len(ds))


def _duoc_cham(ds: List[dict], t: str, ng: Dict[str, Any], nm: Any, gd: Optional[Dict[str, Any]]) -> bool:
    """Chi so co vao ban nhan dinh khong: ty le (`luon`) co mat la vao; so tuyet doi chi khi co nguong (H47 / H50) —
    khong thi bang san luong nao cung keo theo "không có ngưỡng" cho cot SL, khong giup gi."""
    m = chi_so.SO.get(t)
    if not m or m["chieu"] == "khong_cham" or not _co_chi_so(ds, t):
        return False
    if m["cham"] == "luon":
        return True
    return _nguong_cua(ng, nm, t, gd) is not None


def _san_luong_0(r: dict) -> bool:
    """H51: dong khong co san luong (cot thuc te doc duoc va = 0) — neu rieng, khong dem vao N."""
    _c, v = chi_so._cot(r, chi_so._SL)
    return v is not None and v == 0


def _ky_mo_nguong(ds: List[dict], nd: Dict[str, Any], co: Sequence[str], ng: Dict[str, Any], nm: Any,
                  gd: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """H51: ky dang mo ma co nguong -> KHONG goi la khong dat; dem "den gio co N line duoi X" kem khoang cach.
    Dong bat thuong (bat ky chi so nao cua dong) va dong khong san luong neu rieng, khong dem vao N."""
    out: Dict[str, Any] = {}
    for t in co:
        n = _nguong_cua(ng, nm, t, gd)
        if n is not None:
            out[t] = _dem_mot(ds, nd, t, n)
    return out


def _dem_mot(ds: List[dict], nd: Dict[str, Any], t: str, n: Dict[str, Any]) -> Dict[str, Any]:
    dong_bt: Dict[int, Dict[str, Any]] = {}
    for b in nd["bat_thuong"]:
        x = dong_bt.setdefault(b["dong"], {"ten": b["ten"], "chi_so": [], "ly_do": []})
        x["chi_so"].append((b["chi_so"], b["gia_tri"]))
        x["ly_do"].append(b["ly_do"])
    la_line = any(all(r.get(k) not in (None, "") for r in ds) for k in _KHOA_LINE)
    tt_t = {s["dong"]: s for s in nd["trang_thai"] if s["chi_so"] == t}
    bt, khong_sl, khong_so, duoi, dat = [], [], [], [], 0
    for i, r in enumerate(ds):
        if i in dong_bt:
            bt.append(dong_bt[i])
            continue
        if _san_luong_0(r):
            khong_sl.append(_nhan_dong(r))
            continue
        s = tt_t.get(i)
        if s is None:
            khong_so.append(_nhan_dong(r))  # dong khong co gia tri chi so nay -> khong dem, khong doan
            continue
        if s.get("dat_nguong"):
            dat += 1
        else:
            duoi.append({"ten": s["ten"], "gia_tri": s["gia_tri"], "khoang_cach": s.get("khoang_cach"),
                         "them_pcs": s.get("them_pcs")})
    return {"nguong": n, "duoi": duoi, "so_dat": dat, "bat_thuong": bt, "khong_san_luong": khong_sl,
            "khong_gia_tri": khong_so, "don_vi_dem": "line" if la_line else "dòng"}


def dem_theo_nguong(rows: Any, nd: Any, t: str) -> Optional[Dict[str, Any]]:
    """Dem theo nguong cho chi so `t` tren bang `rows` va ban nhan dinh `nd` cua chinh bang do — dung cho ca ky
    dong (cau tra loi "bao nhieu line khong dat" do MA dem). Cung luat H51: dong bat thuong / khong san luong neu
    rieng, khong dem. Chi so khong co nguong / khong co trong bang -> None."""
    try:
        ds = [r for r in (rows if isinstance(rows, list) else []) if isinstance(r, dict)]
        if not isinstance(nd, dict) or nd.get("so_dong") != len(ds):
            return None  # nd khong phai cua bang nay -> chi so dong lech, khong dem
        n = next((s.get("nguong") for s in nd.get("trang_thai") or []
                  if s.get("chi_so") == t and isinstance(s.get("nguong"), dict)), None)
        if n is None:
            return None
        return _dem_mot(ds, nd, t, n)
    except Exception as e:  # noqa: BLE001
        logger.warning("dem_theo_nguong loi (%s)", type(e).__name__)
        return None


def _nhan_dinh(ds: List[dict], entity: Any, ky: Any, nguon: Any, nha_may: Any,
               nguong: Optional[Dict[str, Any]], gia_dinh: Optional[Dict[str, Any]] = None,
               nhip_line: Any = None, lich_su: Any = None) -> Dict[str, Any]:
    nd = _rong(entity, len(ds))
    d_from, d_to = _ky(ky, nguon)
    nd["ky"] = (d_from, d_to)
    nm = nha_may or (nguon.get("factory") if isinstance(nguon, dict) else None)
    nd["nha_may"] = nm
    now = gio_vn.bay_gio()
    # Theo ngay SX (06:00): 00:00-05:59 ngay D thi ngay SX D-1 con chay -> ky mo, khong cham dat/khong dat
    if d_to and lich_ca.ky_con_chay_sx(d_to, now):
        nd["ky_mo"] = True
        nd["tinh_den"] = now.strftime("%H:%M")
        nd["ngay"] = now.date().isoformat()
    if not ds:
        return nd
    ng = nap_nguong() if nguong is None else (nguong if isinstance(nguong, dict) else {})
    gd = gia_dinh if isinstance(gia_dinh, dict) else None
    so_ = chi_so.SO

    co = [t for t in so_ if _duoc_cham(ds, t, ng, nm, gd)]
    # Tong toan bang: H42 b. Thanh phan (OA / OP / OQ) nam trong "thanh_phan" cua chi so cha
    for t in co:
        if so_[t]["thanh_phan_cua"] or so_[t]["gop"] == "khong":
            continue
        nd["tong"][t] = chi_so.gop(ds, t)

    # Trang thai tung dong x chi so
    for i, r in enumerate(ds):
        for t in co:
            m = so_[t]
            cot, v = _gia_tri(r, t)
            if cot is None:
                continue
            if v is None:
                continue  # cot co mat ma khong doc duoc -> khong cham, khong doan
            # Mau am (lich am, san luong am): % van hien (luat 5) nhung du nam trong 0..100 cung la bat thuong
            mau_am = bool(m["mau_cot"]) and (chi_so._cot(r, m["mau_cot"])[1] or 0) < 0
            n = _nguong_cua(ng, nm, t, gd)
            muc = {"dong": i, "ten": _nhan_dong(r), "chi_so": t, "gia_tri": v, "nguong": n}
            if v < 0 or (m["tran_100"] and round(v, 2) > 100) or mau_am:
                tt = TT_BAT_THUONG
                nd["bat_thuong"].append({"dong": i, "ten": muc["ten"], "chi_so": t, "cot": cot, "gia_tri": v,
                                         "ly_do": "mẫu âm" if mau_am else ("âm" if v < 0 else "> 100")})
            else:
                if m["vuot_100_dat"] and round(v, 2) > 100:
                    # H48: > 100 van la dat, kem ghi chu "vuot ke hoach X%"
                    muc["vuot"] = round(v - 100, 2)
                    nd["vuot_ke_hoach"].append({"dong": i, "ten": muc["ten"], "chi_so": t, "gia_tri": v,
                                                "vuot": muc["vuot"]})
                if n is not None:
                    muc["khoang_cach"] = _khoang_cach(v, n)
                    # H54 (17/10): "vuot 100 van dat" (H48) chi dung khi nguong <= 100 — khi do _dat da dung san.
                    # Nguong > 100 (150%, line 120%) -> khong dat, neu so + khoang cach; khong cong them `vuot`.
                    muc["dat_nguong"] = _dat(v, n)
                    pcs = _them_pcs(r, t, n) if not muc["dat_nguong"] else None
                    if pcs is not None:
                        muc["them_pcs"] = pcs
                if nd["ky_mo"]:
                    tt = TT_KY_MO
                elif n is None:
                    tt = TT_KHONG_NGUONG
                else:
                    nd["co_nguong"] = True
                    tt = TT_DAT if muc["dat_nguong"] else TT_KHONG_DAT
                if "vuot" in muc:
                    # H36=c: "van tinh la dat" chi khi da cham dat theo nguong; khong nguong / ky mo -> chi neu su that
                    nd["vuot_ke_hoach"][-1]["dat"] = tt == TT_DAT
            muc["trang_thai"] = tt
            nd["trang_thai"].append(muc)

    if nd["ky_mo"]:
        nd["ky_mo_nguong"] = _ky_mo_nguong(ds, nd, co, ng, nm, gd)

    # Xep hang: >= 2 line/model khac nhau, moi cai 1 dong; gia tri bat thuong khong vao bang xep
    k = _khoa_xep_hang(ds)
    nd["khoa_xep_hang"] = k
    if k:
        bt = {(b["dong"], b["chi_so"]) for b in nd["bat_thuong"]}
        for t in co:
            vals = []
            for i, r in enumerate(ds):
                _c, v = _gia_tri(r, t)
                if v is not None and (i, t) not in bt:
                    vals.append((str(r.get(k)), v))
            if len(vals) < 2:
                continue
            cao, thap = max(v for _, v in vals), min(v for _, v in vals)
            if cao == thap:
                continue  # bang nhau het -> khong co cao nhat / thap nhat
            nd["xep_hang"].append({"chi_so": t, "khoa": k,
                                   "cao_nhat": [(n, v) for n, v in vals if v == cao],
                                   "thap_nhat": [(n, v) for n, v in vals if v == thap]})

    tkey = next((c for c in _KHOA_THOI_GIAN if any(c in r for r in ds)), None)
    # Lech z > 2 (B65-1 KHONG CHAC c: van do ma tinh): chi bang khong co truc thoi gian, >= 5 dong
    if tkey is None and len(ds) >= 5:
        nd["lech"] = _lech_z(ds, "plan_attainment")
    # Xu huong: ky dang mo thi ky cuoi chua xong -> so sanh khap khieng, khong noi
    if tkey and not nd["ky_mo"]:
        nd["xu_huong"] = _xu_huong(ds, tkey, "plan_attainment")
    # B65-3c: chua co nguong duyet thi so voi chinh du lieu (ngang hang / ke hoach / nhip). Tinh SAU khi nd xong vi
    # moc doc nd (dong bat thuong, muc chung). Nam trong nd nen tap_hop_le({"nhan_dinh": nd}) tu co so moc.
    from app.ai import moc_noi_tai
    nd["moc"] = moc_noi_tai.tinh_moc(ds, nd, nhip_line, lich_su)
    return nd


def _lech_z(ds: List[dict], t: str, nguong_z: float = 2.0) -> List[Dict[str, Any]]:
    vals = []
    for r in ds:
        _c, v = _gia_tri(r, t)
        if v is not None:
            vals.append((r, v))
    if len(vals) < 5:
        return []
    so_ = [v for _, v in vals]
    tb, lc = statistics.mean(so_), statistics.stdev(so_)
    if not lc or not math.isfinite(lc):
        return []
    out = []
    for r, v in vals:
        z = abs(v - tb) / lc
        if z > nguong_z:
            out.append({"ten": _nhan_dong(r), "chi_so": t, "gia_tri": v, "z": round(z, 2),
                        "chieu": "cao" if v > tb else "thấp"})
    return out


def _xu_huong(ds: List[dict], tkey: str, t: str) -> Optional[Dict[str, Any]]:
    ky_ = sorted({str(r.get(tkey)) for r in ds if r.get(tkey) not in (None, "")})
    if len(ky_) < 3:
        return None
    mid = len(ky_) // 2
    dau_k, cuoi_k = set(ky_[:mid]), set(ky_[mid:])
    g1 = chi_so.gop([r for r in ds if str(r.get(tkey)) in dau_k], t)
    g2 = chi_so.gop([r for r in ds if str(r.get(tkey)) in cuoi_k], t)
    if not (g1["gop"] and g2["gop"]):
        return None  # chi co cot % -> khong gop -> khong noi xu huong (khong lay trung binh)
    dau, cuoi = g1["gia_tri"], g2["gia_tri"]
    lech_tuong_doi = chi_so.ty_le(abs(cuoi - dau), dau)
    if lech_tuong_doi is None:
        return None
    # 5 % chi de mo ta "di ngang" (KHONG CHAC b), khong cham
    huong = "đi ngang" if lech_tuong_doi < 5 else ("tăng" if cuoi > dau else "giảm")
    return {"chi_so": t, "huong": huong, "dau": dau, "cuoi": cuoi, "tu": ky_[0], "giua_truoc": ky_[mid - 1],
            "giua": ky_[mid], "den": ky_[-1], "so_ky": len(ky_)}


# ------------------------------------------------------------------ van ban cho prompt
def _fmt(x: Any, vi: bool, gon: bool = False) -> str:
    """gon=True bo so 0 thua sau dau thap phan (26,6 thay vi 26,60) — chi cho cac dong B65-3b moi, dong cu giu
    nguyen dinh dang de khong doi chuoi da kiem."""
    v = chi_so.so(x)
    if v is None:
        return str(x)
    s = "{:,.0f}".format(v) if abs(v - round(v)) < 1e-9 else "{:,.2f}".format(v)
    if gon and "." in s:
        s = s.rstrip("0").rstrip(".")
    return s.replace(",", "\x00").replace(".", ",").replace("\x00", ".") if vi else s


_HUONG_EN = {"tăng": "up", "giảm": "down", "đi ngang": "flat"}


def _nhan_cot(khoa: Any, vi: bool, lang: Any = None) -> str:
    """B65-4d: ten cot trong ban nhan dinh = ten hien thi cua giao dien (response_blocks.column_label), cung ten voi
    du lieu gui LLM; khong thi LLM chep "lineCode" ra cau tra loi. BAI 56 v5: `lang` = locale nguoi hoi (ko co nhan
    ko); None -> theo co vi."""
    try:
        from app.response_blocks import column_label

        return column_label(str(khoa), vi if lang is None else lang)
    except Exception:  # noqa: BLE001
        return str(khoa)


def _gt(v: Any, t: str, vi: bool, gon: bool = False) -> str:
    """So kem don vi cua chi so trong so ("26,6%", "1.200 pcs"); chi so la -> chi so."""
    dv = (chi_so.SO.get(t) or {}).get("don_vi", "")
    s = _fmt(v, vi, gon)
    return s + "%" if dv == "%" else (s + " " + dv if dv else s)


def _nhan_nguong(n: Any, vi: bool) -> str:
    # H53: nguong nguoi dung dat ghi ro "nguong anh dat" de khong lan voi nguong da duyet
    if isinstance(n, dict) and n.get("nguon") == NGUON_GIA_DINH:
        return "ngưỡng anh đặt" if vi else "the threshold you set"
    return "ngưỡng đã duyệt" if vi else "the approved threshold"


def _nguong_txt(n: Any, t: str, vi: bool) -> str:
    if not isinstance(n, dict):
        return "?"
    if "min" in n and "max" in n:
        return "%s..%s" % (_gt(n["min"], t, vi, True), _gt(n["max"], t, vi, True))
    return ("≥ " + _gt(n["min"], t, vi, True)) if "min" in n else ("≤ " + _gt(n.get("max"), t, vi, True))


def _can_them(s: Dict[str, Any], t: str, vi: bool, co_ten: bool = True) -> str:
    """'ARMC cần thêm 68,4 điểm %' (H52: ty le tinh bang diem %; dat ke hoach them so pcs)."""
    kc = chi_so.so(s.get("khoang_cach"))
    if kc is None or kc == 0:
        return ""
    dv = (chi_so.SO.get(t) or {}).get("don_vi", "")
    so_kc = _fmt(abs(kc), vi, True) + ((" điểm %" if vi else " pct points") if dv == "%" else (" " + dv if dv else ""))
    txt = ("cần %s %s" if vi else "needs %s %s") % (
        ("thêm" if kc > 0 else "giảm") if vi else ("+" if kc > 0 else "−"), so_kc)
    if co_ten:
        txt = "%s %s" % (s.get("ten"), txt)
    if s.get("them_pcs"):
        txt += (" (thêm %s pcs)" if vi else " (+%s pcs)") % _fmt(s["them_pcs"], vi)
    return txt


def _dong_ky_mo(t: str, k: Any, ten: Dict[str, str], vi: bool) -> List[str]:
    """H51: "ky dang mo, den gio co N line duoi X" + danh sach, khoang cach; bat thuong / khong san luong neu rieng."""
    if not isinstance(k, dict) or not isinstance(k.get("nguong"), dict):
        return []
    n = k["nguong"]
    dv_dem = dv_dat = k.get("don_vi_dem") or "dòng"
    duoi = k.get("duoi") or []
    so_dat = k.get("so_dat") or 0
    if not vi:
        goc = "line" if dv_dem == "line" else "row"
        dv_dem, dv_dat = goc + ("" if len(duoi) == 1 else "s"), goc + ("" if so_dat == 1 else "s")
    if "min" in n and "max" in n:
        moc = ("ngoài khoảng %s" if vi else "outside %s") % _nguong_txt(n, t, vi)
    elif "min" in n:
        moc = ("dưới %s" if vi else "below %s") % _gt(n["min"], t, vi, True)
    else:
        moc = ("trên %s" if vi else "above %s") % _gt(n.get("max"), t, vi, True)
    ds = "; ".join("%s %s%s" % (x["ten"], _gt(x["gia_tri"], t, vi, True),
                                (", " + _can_them(x, t, vi, False)) if _can_them(x, t, vi, False) else "")
                   for x in duoi[:6])
    out = [("- %s, kỳ đang mở, %s %s: đến giờ có %d %s %s%s; %d %s đạt. Kỳ chưa xong — không gọi là không đạt."
            if vi else
            "- %s, period still running, %s %s: so far %d %s %s%s; %d %s meet it. Period not finished — do not call "
            "it a fail.")
           % (ten.get(t, t), _nhan_nguong(n, vi), _nguong_txt(n, t, vi), len(duoi), dv_dem, moc,
              (" (" + ds + (" …" if len(duoi) > 6 else "") + ")") if ds else "", so_dat, dv_dat)]
    rieng = []
    bt = k.get("bat_thuong") or []
    if bt:
        rieng.append(("bất thường — " if vi else "anomalous — ") + ", ".join(
            "%s (%s)" % (b["ten"], ", ".join(
                "%s %s" % ((chi_so.SO.get(c) or {}).get("ky_hieu", c), _gt(v, c, vi, True)) for c, v in b["chi_so"]))
            for b in bt[:6]))
    ksl = k.get("khong_san_luong") or []
    if ksl:
        rieng.append(("không có sản lượng — " if vi else "no output — ") + ", ".join(str(x) for x in ksl[:6]))
    if rieng:
        out.append(("  Nêu riêng, không đếm vào số trên: " if vi else "  Listed separately, not counted above: ")
                   + "; ".join(rieng) + ".")
    return out


def van_ban(nd: Any, is_vi: bool = True, lang: Any = None) -> str:
    """Doan BAN NHAN DINH dua vao prompt (<= 1500 ky tu). Bang khong co chi so nao -> "" (khong them gi).
    `lang`: locale cho nhan cot (vi / en / ko); None -> theo is_vi."""
    try:
        return _van_ban(nd, bool(is_vi), lang)
    except Exception as e:  # noqa: BLE001
        logger.warning("van_ban nhan dinh loi (%s)", type(e).__name__)
        return ""


def _van_ban_moc_dong(nd: Any, vi: bool) -> List[str]:
    """Cac dong cua van_ban_moc (tach tung dong de bo cat theo dong cua _van_ban giu duoc dong dau, bo dong cuoi)."""
    try:
        from app.ai import moc_noi_tai
        vb = moc_noi_tai.van_ban_moc(nd.get("moc"), vi)
    except Exception as e:  # noqa: BLE001
        logger.warning("van_ban moc loi (%s)", type(e).__name__)
        return []
    return vb.split("\n") if vb else []


def _van_ban(nd: Any, vi: bool, lang: Any = None) -> str:
    if not isinstance(nd, dict) or not (nd.get("tong") or nd.get("trang_thai")):
        return ""
    so_ = chi_so.SO
    ten = {k: m["ten_vi" if vi else "ten_en"] for k, m in so_.items()}
    f = lambda x: _fmt(x, vi)  # noqa: E731
    g_ = lambda v, t: _gt(v, t, vi)  # noqa: E731
    dong: List[str] = []
    dong.append(
        "BẢN NHẬN ĐỊNH (hệ thống đã tính sẵn từ dữ liệu — chỉ diễn đạt lại, không tự chấm, không tự tính, "
        "không tự gộp %):" if vi else
        "ASSESSMENT SHEET (pre-computed by the system from the data — only restate it; do not score, compute or "
        "combine percentages yourself):")
    if nd.get("ky_mo"):
        dong.append(
            "- Kỳ đang mở: số liệu tính đến %s ngày %s — đây là TIẾN ĐỘ đến giờ; trạng thái mọi chỉ số là "
            "\"kỳ đang mở\". Kỳ/giữa ca chưa xong nên chưa đánh giá cuối ngày."
            % (nd.get("tinh_den"), nd.get("ngay")) if vi else
            "- Period still running: figures up to %s on %s — this is PROGRESS so far; every metric's status is "
            "\"period running\". Period/shift not finished, so no end-of-day assessment yet."
            % (nd.get("tinh_den"), nd.get("ngay")))
    for t, g in (nd.get("tong") or {}).items():
        if not isinstance(g, dict):
            continue
        if not g.get("gop"):
            # BAI 56 v5: ly do theo ngon ngu cua ban (truoc day cau tieng Viet cua chi_so lot vao ca ban en)
            from app.ai import khung_tra_loi as ktl  # tre: ktl -> columns -> response_blocks

            dong.append(("- %s toàn bảng: không gộp (%s)." if vi else "- %s, whole table: not combined (%s).")
                        % (ten.get(t, t), ktl.ly_do_gop(g.get("ly_do_ma"), "vi" if vi else "en")))
        elif (so_.get(t) or {}).get("thanh_phan"):
            tp = g.get("thanh_phan") or {}
            nhan = " × ".join("%s %s%%" % (so_[k]["ky_hieu"], f((tp.get(k) or {}).get("gia_tri")))
                              for k in so_[t]["thanh_phan"] if k in so_)
            dong.append(("- %s toàn bảng = %s = %s%% (mỗi phần Σtử ÷ Σmẫu, %d dòng)." if vi else
                         "- %s, whole table = %s = %s%% (each part Σnum ÷ Σden, %d rows).")
                        % (so_[t]["ky_hieu"], nhan, f(g.get("gia_tri")), g.get("so_dong") or 0))
        else:
            m = so_.get(t) or {}
            tu, mau = (m.get("tu_vi", "Σ"), m.get("mau_vi", "Σ")) if vi else (m.get("tu_en", "Σ"), m.get("mau_en", "Σ"))
            dong.append(("- %s toàn bảng = %s %s ÷ %s %s = %s%% (%d dòng)." if vi else
                         "- %s, whole table = %s %s ÷ %s %s = %s%% (%d rows).")
                        % (ten.get(t, t), tu, f(g.get("tu")), mau, f(g.get("mau")), f(g.get("gia_tri")),
                           g.get("so_dong") or 0))
    if not nd.get("ky_mo"):
        if nd.get("co_nguong"):
            dem: Dict[str, Dict[str, list]] = {}
            for s in nd.get("trang_thai") or []:
                if s.get("trang_thai") in (TT_DAT, TT_KHONG_DAT):
                    dem.setdefault(s["chi_so"], {TT_DAT: [], TT_KHONG_DAT: []})[s["trang_thai"]].append(s)
            for t, d in dem.items():
                n = next((s.get("nguong") for s in d[TT_DAT] + d[TT_KHONG_DAT] if s.get("nguong")), None)
                kd = ", ".join("%s %s" % (s["ten"], g_(s["gia_tri"], t)) for s in d[TT_KHONG_DAT][:6])
                dong.append(("- %s theo %s (%s): %d dòng đạt, %d dòng không đạt%s." if vi else
                             "- %s against %s (%s): %d rows pass, %d rows fail%s.")
                            % (ten.get(t, t), _nhan_nguong(n, vi), _nguong_txt(n, t, vi), len(d[TT_DAT]),
                               len(d[TT_KHONG_DAT]), (" (" + kd + ")") if kd else ""))
                kc = "; ".join(_can_them(s, t, vi) for s in d[TT_KHONG_DAT][:6])
                if kc:
                    dong.append(("- Khoảng cách tới ngưỡng %s: %s." if vi else "- Gap to threshold, %s: %s.")
                                % (ten.get(t, t), kc))
        if any(s.get("trang_thai") == TT_KHONG_NGUONG for s in nd.get("trang_thai") or []):
            dong.append(
                "- Chưa có ngưỡng đánh giá được duyệt cho các chỉ số còn lại → trạng thái \"không có ngưỡng\": "
                "chỉ nêu số, không kết luận tốt/xấu." if vi else
                "- No approved threshold for the remaining metrics → status \"no threshold\": state the figures "
                "only, draw no good/bad conclusion.")
    else:
        for t, k in (nd.get("ky_mo_nguong") or {}).items():
            dong.extend(_dong_ky_mo(t, k, ten, vi))
    vk_all = nd.get("vuot_ke_hoach") or []
    # Tach hai nhom: chi nhom da cham dat theo nguong moi duoc noi "dat" (H36=c, chuan 15/10)
    for vk, dau in (([x for x in vk_all if x.get("dat")],
                     "- Vượt kế hoạch (vẫn tính là đạt): " if vi else "- Above plan (still counted as met): "),
                    ([x for x in vk_all if not x.get("dat")],
                     "- Vượt kế hoạch: " if vi else "- Above plan: ")):
        if not vk:
            continue
        dong.append(dau
                    + "; ".join(("%s %s %s — vượt kế hoạch %s%%" if vi else "%s %s %s — %s%% above plan")
                                % (x["ten"], ten.get(x["chi_so"], x["chi_so"]), _gt(x["gia_tri"], x["chi_so"], vi, True),
                                   _fmt(x["vuot"], vi, True)) for x in vk[:6])
                    + (" … (+%d)" % (len(vk) - 6) if len(vk) > 6 else "") + ".")
    bt = nd.get("bat_thuong") or []
    if bt:
        dong.append(("- Bất thường (không chấm, cần kiểm tra dữ liệu): " if vi else
                     "- Anomalies (not scored, data needs checking): ")
                    + "; ".join("%s: %s %s (%s)" % (b["ten"], ten.get(b["chi_so"], b["chi_so"]),
                                                    g_(b["gia_tri"], b["chi_so"]),
                                                    b["ly_do"] if vi else _LY_DO_EN.get(b["ly_do"], b["ly_do"]))
                                for b in bt[:8])
                    + (" … (+%d)" % (len(bt) - 8) if len(bt) > 8 else "") + ".")
    # Moc noi tai dat SAU dong ket luan chinh thuc (nguong, vuot ke hoach, bat thuong) va TRUOC lech / xep hang / xu
    # huong: tran 1500 cat tu duoi len nen dong nguong duyet khong bi moc day mat, con moc song lau hon xep hang
    # (ngang hang cua moc da gom xep hang).
    dong.extend(_van_ban_moc_dong(nd, vi))
    for l_ in (nd.get("lech") or [])[:2]:
        dong.append(("- %s: %s lệch bất thường (z=%s), %s%%." if vi else "- %s: %s deviates unusually (z=%s), %s%%.")
                    % (l_["ten"], ten.get(l_["chi_so"], l_["chi_so"]), f(l_["z"]), f(l_["gia_tri"])))
    for x in (nd.get("xep_hang") or [])[:3]:
        cn = ", ".join("%s (%s)" % (n, g_(v, x["chi_so"])) for n, v in x["cao_nhat"][:3])
        tn = ", ".join("%s (%s)" % (n, g_(v, x["chi_so"])) for n, v in x["thap_nhat"][:3])
        dong.append(("- Xếp hạng %s (mỗi %s một dòng): cao nhất %s; thấp nhất %s." if vi else
                     "- Ranking by %s (one row per %s): highest %s; lowest %s.")
                    % (ten.get(x["chi_so"], x["chi_so"]), _nhan_cot(x["khoa"], vi, lang), cn, tn))
    xh = nd.get("xu_huong")
    if isinstance(xh, dict):
        dong.append(("- Xu hướng %s: %s..%s là %s%%, %s..%s là %s%% → %s." if vi else
                     "- Trend of %s: %s..%s at %s%%, %s..%s at %s%% → %s.")
                    % (ten.get(xh["chi_so"], xh["chi_so"]), xh["tu"], xh["giua_truoc"], f(xh["dau"]), xh["giua"], xh["den"],
                       f(xh["cuoi"]), xh["huong"] if vi else _HUONG_EN.get(xh["huong"], xh["huong"])))
    # Cat theo dong (khong cat giua so): dong dau + ky mo luon giu, dong sau khong vua thi bo
    out: List[str] = []
    bo = 0
    for d in dong:
        if len("\n".join(out + [d])) <= VAN_BAN_TOI_DA - 40:
            out.append(d)
        else:
            bo += 1
    if bo:
        out.append("- (đã lược %d ý cho gọn)" % bo if vi else "- (%d items omitted for length)" % bo)
        # B75: N trong ghi chu cat dong la so DEM tu chinh ban nhan dinh nay -> ghi vao nd de kiem_so (tap_hop_le duyet
        # moi so cua nd) nhan N co nguon; khong bo qua bang regex. Moi ngon ngu co the cat khac nhau -> giu ca hai.
        _l = nd.get("so_y_luoc") if isinstance(nd.get("so_y_luoc"), list) else []
        if bo not in _l:
            nd["so_y_luoc"] = _l + [bo]
    return "\n".join(out)[:VAN_BAN_TOI_DA]
