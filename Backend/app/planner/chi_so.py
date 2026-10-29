"""B65-1 (tang 2a) — MOT nguon cho moi phep tinh chi so ty le cua Sun.

Truoc day moi duong (enrich_rows, chi_ra_top, oee_service, synthesis...) tu chia lay %, moi cho mot kieu
lam tron / mot kieu bat mau 0 -> cung mot bang ra hai so khac nhau. Tu nay moi duong goi ham o day.

Luat chu SP:
  - H40 a: "hieu suat" / performance = OP cua OEE (khong phai thuc te / ke hoach).
  - H42 b: gop nhieu dong = TONG tu / TONG mau. KHONG BAO GIO lay trung binh cong cac %.
    Bang thieu cot tu / mau (vd chi co cot "OEE %") -> tra "khong gop" kem ly do, khong doan.
  - Luat 21/09 (kho-du-lieu-MES.md): OEE line lay lich process cuoi; trung binh OEE chi danh cho OEE MAY
    (oee_trung_binh_may), hien chua noi nao goi.

Chi dung stdlib. Moi ham khong nem loi voi dau vao rac (chuoi, None, NaN, inf, am, mau 0): khong chac -> None.
"""
import json
import logging
import math
import os
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

# Ky tu vo hinh hay lot vao so dan tu Excel / web: ZWSP, ZWNJ, ZWJ, BOM, NBSP, NNBSP, thin space
_KY_TU_AN = dict.fromkeys(map(ord, "​‌‍⁠﻿    \t\r\n"), None)
_SO_NGUYEN = re.compile(r"^\d+$")
_PHAY_THAP_PHAN = re.compile(r"^\d+,\d+$")
# Nhom nghin (1.234.567 / 1,234,567): chi nhan khi moi nhom sau dung 3 chu so; lech -> khong chac -> None
_NGHIN = {".": re.compile(r"^\d{1,3}(?:\.\d{3})+$"), ",": re.compile(r"^\d{1,3}(?:,\d{3})+$")}
# "1,234" mo ho: nhom nghin EN hay thap phan VN. Nhom nghin khong bao gio mo dau bang 0 -> "0,125" khong khop.
_NGHIN_EN_MO_HO = re.compile(r"^[1-9]\d{0,2},\d{3}$")

logger = logging.getLogger(__name__)


def so(v: Any) -> Optional[float]:
    """So thuc huu han tu so hoac chuoi; khong chac la so nao -> None.

    So lieu API MES / kho theo kieu EN, nen luat giu nguyen moi chuoi float() doc duoc truoc day:
      - khong co dau phay, toi da mot dau cham -> float() ("1.234" = 1.234, "1e5" = 100000 nhu cu);
      - chi co dau phay: mot dau + dung 3 chu so sau, khong mo dau 0 -> nghin EN ("1,234" = 1234, Sun tu in
        "{:,}"); mot dau con lai -> thap phan VN ("95,5", "0,125", "12,50"); nhieu dau -> nhom nghin;
      - nhieu dau cham, khong phay -> nhom nghin ("1.234.567");
      - co ca cham lan phay -> dau xuat hien SAU CUNG la dau thap phan ("1.234,5" / "1,234.5");
      - nhom nghin lech 3 chu so, lap dau thap phan... -> khong chac -> None.
    Doc them "95%", ZWSP / NBSP / dau tru unicode. bool khong phai so lieu MES -> None.
    """
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        try:
            f = float(v)
        except (OverflowError, ValueError):
            return None
        return f if math.isfinite(f) else None
    if not isinstance(v, str):
        # Decimal / numpy scalar: doc qua float neu duoc; kieu la (dict, list...) -> None
        try:
            f = float(v)  # type: ignore[arg-type]
        except (TypeError, ValueError, OverflowError):
            return None
        return f if math.isfinite(f) else None
    t = v.translate(_KY_TU_AN).replace("−", "-")
    if t.endswith("%"):
        t = t[:-1]
    if not t:
        return None
    if "," not in t and t.count(".") <= 1:
        # Duong cu (float) — giu y het de khong doi so cua chuoi EN nao dang doc dung
        try:
            f = float(t)
        except (ValueError, OverflowError):
            return None
        return f if math.isfinite(f) else None
    dau = 1.0
    if t[:1] in ("-", "+"):
        dau = -1.0 if t[0] == "-" else 1.0
        t = t[1:]
    co_cham, co_phay = "." in t, "," in t
    if co_cham and co_phay:
        tp = "." if t.rfind(".") > t.rfind(",") else ","
        nguyen, _, le = t.rpartition(tp)
        nghin = "," if tp == "." else "."
        # Phan nguyen phai la nhom nghin dung kieu cua dau con lai, phan le chi chu so
        if not _NGHIN[nghin].match(nguyen) or not _SO_NGUYEN.match(le):
            return None
        f = float(nguyen.replace(nghin, "") + "." + le)
    elif co_phay and t.count(",") == 1:
        if _NGHIN_EN_MO_HO.match(t):
            # "1,234" mo ho: Sun tu in so bang "{:,}" -> doc la nghin EN. Truoc day so() doc 1.234 con so_bang
            # doc 1234 -> cung mot o ra hai so (enrich_rows "1,000"/"500" ra 50000%). Gio chi mot luat.
            f = float(t.replace(",", ""))
        elif not _PHAY_THAP_PHAN.match(t):
            return None
        else:
            f = float(t.replace(",", "."))
    else:
        sep = "," if co_phay else "."
        if not _NGHIN[sep].match(t):
            return None
        f = float(t.replace(sep, ""))
    f *= dau
    return f if math.isfinite(f) else None


# Ten cu giu lam alias: so() da gom luat "1,200" = 1200 -> moi duong doc so cung mot ket qua.
so_bang = so


def ty_le(tu: Any, mau: Any) -> Optional[float]:
    """tu / mau x 100, CHUA lam tron. Mau <= 0, tu / mau khong doc duoc hay khong huu han -> None."""
    t, m = so(tu), so(mau)
    if t is None or m is None or m <= 0:
        return None
    try:
        v = (t / m) * 100
    except (OverflowError, ZeroDivisionError):
        return None
    return v if math.isfinite(v) else None


def _tron(v: Optional[float], le: int = 2) -> Optional[float]:
    return None if v is None else round(v, le)


def ty_le_dat(thuc_te: Any, ke_hoach: Any) -> Optional[float]:
    """Ty le dat ke hoach % (lam tron 2). Thuc te am van ra so (am that la du lieu can bao, khong giau)."""
    return _tron(ty_le(thuc_te, ke_hoach))


def can_them_de_dat(thuc_te: Any, ke_hoach: Any, muc_pct: Any) -> Optional[int]:
    """H52: so luong con thieu de ty le dat ke hoach cham muc_pct (lam tron len, so nguyen). Da dat / ke hoach <= 0 /
    khong doc duoc -> None."""
    t, k, m = so(thuc_te), so(ke_hoach), so(muc_pct)
    if t is None or k is None or m is None or k <= 0:
        return None
    try:
        x = m / 100 * k - t
    except OverflowError:
        return None
    if not math.isfinite(x) or x <= 0:
        return None
    # round truoc ceil: 95% x 1000 = 950.0000000001 khong duoc thanh 951
    return int(math.ceil(round(x, 6)))


def ty_le_loi(loi: Any, thuc_te: Any) -> Optional[float]:
    """Ty le loi % tren san luong thuc te (lam tron 2)."""
    return _tron(ty_le(loi, thuc_te))


def yield_(thuc_te: Any, loi: Any) -> Optional[float]:
    """Ty le hang tot % = (thuc te - loi) / thuc te (lam tron 2)."""
    a, d = so(thuc_te), so(loi)
    if a is None or d is None:
        return None
    return _tron(ty_le(a - d, a))


def ppm(loi: Any, tong: Any) -> Optional[float]:
    """So loi tren mot trieu (lam tron 2)."""
    v = ty_le(loi, tong)
    return None if v is None else round(v * 10000, 2)


def _ty_le_ca_am(tu: float, mau: float) -> Optional[float]:
    """Nhu ty_le nhung mau am van chia (luat 5: so vo ly van hien roi binh luan). Chi mau 0 -> None.
    Dung cho OA / OQ cua TUNG dong; gop nhieu dong (ty_le) van chan mau <= 0."""
    if mau == 0:
        return None
    try:
        v = (tu / mau) * 100
    except (OverflowError, ZeroDivisionError):
        return None
    return v if math.isfinite(v) else None


def oa(work_minutes: Any, loss_minutes: Any) -> Optional[float]:
    """OA % = (phut lich - phut dung) / phut lich, CHUA lam tron (OEE nhan tiep tren so chua tron).
    Lich am / phut dung am van ra so (giong 12273de) — nguoi goi gan ghi chu "bat thuong"."""
    w, l = so(work_minutes), so(loss_minutes)
    if w is None or l is None:
        return None
    return _ty_le_ca_am(w - l, w)


def op(ideal_minutes: Any, operating_minutes: Any) -> Optional[float]:
    """OP % (H40: day chinh la "hieu suat") = phut ly thuyet / phut van hanh, CHUA lam tron."""
    return ty_le(ideal_minutes, operating_minutes)


def oq(actual_qty: Any, defect_qty: Any) -> Optional[float]:
    """OQ % = (san luong - loi) / san luong, CHUA lam tron. San luong am van ra so (bat thuong), 0 -> None."""
    a, d = so(actual_qty), so(defect_qty)
    if a is None or d is None:
        return None
    return _ty_le_ca_am(a - d, a)


def oee(oa_pct: Any, op_pct: Any, oq_pct: Any) -> Optional[float]:
    """OEE % = OA x OP x OQ / 10000, CHUA lam tron. Thieu mot thanh phan -> None (khong gia dinh 100)."""
    a, p, q = so(oa_pct), so(op_pct), so(oq_pct)
    if a is None or p is None or q is None:
        return None
    try:
        v = a * p * q / 10000
    except OverflowError:
        return None
    return v if math.isfinite(v) else None


# ------------------------------------------------------------------ gop nhieu dong (H42 b)
# Moi chi so: (cot tu, cot mau). Cot liet ke theo thu tu uu tien — ten tong hop truoc ten tung lenh, nhu
# enrich_rows. "_hieu" = tu tinh bang cot dau tru cot sau (yield / OQ / OA).
_SL = ("totalActualQty", "actualQty", "actual_qty")
_KH = ("totalPlanQty", "planQty", "plan_qty")
_LOI = ("totalDefectQty", "defectQty", "defect_count", "defect_qty")
_WORK = ("work_minutes",)
_LOSS = ("loss_minutes",)
_OPER = ("operating_minutes",)
_IDEAL = ("ideal_minutes",)

# Cong thuc gop (H42 b) theo ten cong thuc trong so (truong `gop`), KHONG theo ten chi so: yield va OQ cung
# cong thuc "hang_tot". Phan "_hieu" = tu tinh bang cot dau tru cot sau.
_CONG_THUC = {
    "dat_ke_hoach": {"tu": _SL, "mau": _KH},
    "loi": {"tu": _LOI, "mau": _SL},
    "hang_tot": {"sl": _SL, "loi": _LOI},
    "kha_dung": {"work": _WORK, "loss": _LOSS},
    "hieu_suat": {"ideal": _IDEAL, "oper": _OPER},
}


# ------------------------------------------------------------------ ten cot kho -> ten chuan (B65-3d L3b)
# Dong oee_range cua kho (sun_dw) dung ten cot kho; duong API dung ten chuan o tren. MOT bang anh xa o day de so kho
# di qua CUNG gop() / oa / op / oq nhu API, khong tu chia o noi khac. Cot khong co trong bang giu nguyen ten.
COT_KHO_ANH_XA = {
    "line_loss_minutes": "loss_minutes",
    "out_qty": "actual_qty",
    "defect_qty_manual": "defect_qty",
}


def chuan_kho(rows: Iterable[Any]) -> List[Any]:
    """Doi ten cot dong kho sang ten chuan + them operating_minutes = work - loss (kho khong luu cot nay; API co).
    Thieu / rac / None o work hoac loss -> operating_minutes None (KHONG 0), de gop() bao khong gop thay vi doan."""
    out: List[Any] = []
    for r in rows or []:
        if not isinstance(r, dict):
            out.append(r)
            continue
        d = {COT_KHO_ANH_XA.get(k, k): v for k, v in r.items()}
        w, lo = so(d.get("work_minutes")), so(d.get("loss_minutes"))
        d["operating_minutes"] = None if w is None or lo is None else w - lo
        out.append(d)
    return out


# ------------------------------------------------------------------ so chi so (B65-3b)
# MOT nguon cho ten goi / chieu tot / tran 100 / cach gop cua moi chi so: muc `chi_so` trong config/danh_gia.yaml.
# Truoc day nhan_dinh, chi_so, response_blocks moi noi giu mot danh sach rieng (7 chi so cung, regex
# "defect|loss" cho chieu heatmap) -> them chi so moi phai sua 3 cho, de lech nhau.
_DUONG_DAN_SO = os.path.join(os.path.dirname(__file__), "..", "config", "danh_gia.yaml")
CHIEU = ("cao_tot", "thap_tot", "khoang", "khong_cham")
CHAM = ("luon", "khi_co_nguong", "gia_dinh")
GOP = tuple(_CONG_THUC) + ("nhan_thanh_phan", "khong")


def _ds_chuoi(v: Any) -> Optional[List[str]]:
    if v is None:
        return []
    if not isinstance(v, list) or not all(isinstance(x, str) and x.strip() for x in v):
        return None
    return [x.strip() for x in v]


def _chuan_muc(ten: str, m: Any) -> Optional[Dict[str, Any]]:
    """Mot muc so da kiem; sai kieu / gia tri la -> None (bo muc do, khong doan nghia)."""
    if not isinstance(m, dict):
        return None
    chieu = m.get("chieu")
    if chieu not in CHIEU or not isinstance(m.get("ten_vi"), str) or not isinstance(m.get("ten_en"), str):
        return None
    cham = m.get("cham", "luon" if chieu != "khong_cham" else None)
    if chieu != "khong_cham" and cham not in CHAM:
        return None
    gop_ = m.get("gop", "khong")
    if gop_ not in GOP:
        return None
    ds = {k: _ds_chuoi(m.get(k)) for k in ("cot", "ten_goi", "thanh_phan", "nhan_dien_cot", "mau_cot")}
    if any(v is None for v in ds.values()):
        return None
    out = dict(ds)
    out.update({"ten": ten, "ten_vi": m["ten_vi"].strip(), "ten_en": m["ten_en"].strip(),
                "ky_hieu": str(m.get("ky_hieu") or m["ten_vi"]).strip(), "don_vi": str(m.get("don_vi") or ""),
                "chieu": chieu, "cham": cham, "gop": gop_,
                "tran_100": m.get("tran_100") is True, "vuot_100_dat": m.get("vuot_100_dat") is True,
                "tinh_tu_dong": m.get("tinh_tu_dong") is True, "heatmap_uu_tien": m.get("heatmap_uu_tien") is True,
                "thanh_phan_cua": m.get("thanh_phan_cua") if isinstance(m.get("thanh_phan_cua"), str) else None})
    for k in ("tu_vi", "mau_vi", "tu_en", "mau_en"):
        out[k] = str(m.get(k) or "Σ")
    return out


def so_chi_so(path: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
    """Metric definitions {name: entry} in YAML order. Missing file or a
    non-dict `chi_so` section -> {} (no scoring, logged); a syntax error or
    duplicate key raises YamlChatLoi. Bad entries are dropped individually.
    Reloaded on every call — use the cached `SO` when no reload is needed."""
    try:
        from app.yaml_chat import nap_chat

        with open(path or _DUONG_DAN_SO, encoding="utf-8") as fh:
            data = nap_chat(fh) or {}
    except OSError as e:  # noqa: BLE001 — missing file must not break the answer
        logger.warning("Khong doc duoc so chi so (%s) -> so rong, khong cham", type(e).__name__)
        return {}
    raw = data.get("chi_so") if isinstance(data, dict) else None
    if not isinstance(raw, dict):
        logger.warning("danh_gia.yaml khong co muc chi_so hop le -> so rong, khong cham")
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    for ten, m in raw.items():
        muc = _chuan_muc(str(ten), m) if isinstance(ten, str) else None
        if muc is None:
            logger.warning("So chi so: bo muc %r (sai kieu / gia tri)", ten)
            continue
        out[str(ten)] = muc
    # Thanh phan tro toi chi so khong co trong so -> muc cha khong gop duoc, bo thanh phan (khong doan)
    for muc in out.values():
        if muc["thanh_phan"] and not all(t in out for t in muc["thanh_phan"]):
            logger.warning("So chi so: %s co thanh phan la -> bo", muc["ten"])
            muc["thanh_phan"] = []
    return out


def _tao_ten(so_: Dict[str, Dict[str, Any]]) -> Dict[str, str]:
    """Ten goi -> ten chi so (ten chuan + ten_goi). Hai chi so cung mot ten goi -> ten do bi bo (mo ho)."""
    ten: Dict[str, str] = {}
    mo_ho = set()
    for k, m in so_.items():
        for t in [k] + m["ten_goi"]:
            if t in ten and ten[t] != k:
                mo_ho.add(t)
            ten.setdefault(t, k)
    for t in mo_ho:
        logger.warning("So chi so: ten goi %r thuoc nhieu chi so -> bo", t)
        ten.pop(t, None)
    return ten


def _tao_cot(so_: Dict[str, Dict[str, Any]]) -> Dict[str, str]:
    """Cot trong bang -> ten chi so (cot dau tien khai bao thang)."""
    cot: Dict[str, str] = {}
    for k, m in so_.items():
        for c in m["cot"]:
            cot.setdefault(c, k)
    return cot


SO = so_chi_so()
_TEN = _tao_ten(SO)
_COT_SO = _tao_cot(SO)


def _khong_hoa(d: dict) -> dict:
    """Tra cuu casefold (B80/b3): ten cot API co the hoa/thuong khac so (OEE / oee / Oee). Hai khoa roi cung ten casefold
    ma ra chi so KHAC nhau -> bo han khoa do (khong chac thi khong doan)."""
    ra: dict = {}
    mo: set = set()
    for k, v in d.items():
        c = str(k).casefold()
        if c in ra and ra[c] != v:
            mo.add(c)
        ra.setdefault(c, v)
    for c in mo:
        ra.pop(c, None)
    return ra


_COT_SO_CF = _khong_hoa(_COT_SO)
_TEN_CF = _khong_hoa(_TEN)


def chi_so_cua_cot(cot: Any) -> Optional[str]:
    """Ten chi so cua cot bang (hoac ten goi). Khong co trong so -> None. Khop chinh xac truoc, roi casefold."""
    k = str(cot or "").strip()
    if k in _COT_SO or k in _TEN:
        return _COT_SO.get(k) or _TEN.get(k)
    c = k.casefold()
    return _COT_SO_CF.get(c) or _TEN_CF.get(c)


def chieu_cot(cot: Any) -> Optional[str]:
    """Chieu tot cua cot (cao_tot / thap_tot / khoang / khong_cham) theo so; cot la -> None (khong doan)."""
    t = chi_so_cua_cot(cot)
    return SO[t]["chieu"] if t in SO else None


# BAI 56 v5: ly do / cach gop la MA + tham so tho, KHONG phai cau. Cau theo ngon ngu dung o khung_tra_loi
# (ly_do_gop / cach_gop); ma khai o khung_tra_loi.LY_DO_GOP_MA / CACH_GOP_MA.
TI_SO = {"ma": "ti_so"}
KHONG_GOP = {"ma": "khong"}


def _cot(r: dict, cots: Sequence[str]) -> Tuple[Optional[str], Optional[float]]:
    """(ten cot, so) cua cot dau tien DOC DUOC theo thu tu uu tien. Ten truoc co mat ma hong (NaN / rac — migrate
    giua ky con sot ten cu) thi roi qua ten sau; khong ten nao doc duoc -> (ten co mat dau tien, None)."""
    co_mat = None
    for c in cots:
        if c in r and r.get(c) not in (None, ""):
            v = so(r.get(c))
            if v is not None:
                return c, v
            co_mat = co_mat or c
    return co_mat, None


def _khong_gop(ten: str, ly_do_ma: List[Dict[str, Any]], n: int) -> Dict[str, Any]:
    return {"chi_so": ten, "gop": False, "cach_gop_ma": dict(KHONG_GOP), "ly_do_ma": ly_do_ma,
            "tu": None, "mau": None, "gia_tri": None, "so_dong": n}


def _o_tho(v: Any) -> Dict[str, Any]:
    """Tham so gia_tri cua o khong doc duoc: giu THO khi la gia tri JSON hop le; NaN / inf / Decimal / ngay... thi
    giu repr() kem co gia_tri_repr (ly_do_ma di vao nhan_dinh / moc lich su -> phai JSON duoc, moi so huu han)."""
    try:
        json.dumps(v, allow_nan=False)
        return {"gia_tri": v}
    except (TypeError, ValueError):
        return {"gia_tri": repr(v), "gia_tri_repr": True}


def _tong(rows: List[dict], ten: str, phan: Dict[str, Sequence[str]]
          ) -> Tuple[Optional[Dict[str, float]], Optional[Dict[str, Any]]]:
    """Cong tung phan qua moi dong. Dong thieu / so khong doc duoc / so am -> (None, ma ly do + tham so tho)."""
    tong = {k: 0.0 for k in phan}
    for i, r in enumerate(rows, 1):
        for k, cots in phan.items():
            c, v = _cot(r, cots)
            if c is None:
                return None, {"ma": "thieu_cot", "dong": i, "cot": list(cots)}
            if v is None:
                return None, dict({"ma": "khong_doc_so", "dong": i, "cot": c}, **_o_tho(r.get(c)))
            if v < 0:
                return None, {"ma": "am", "dong": i, "cot": c, "gia_tri": v}
            tong[k] += v
    for k, v in tong.items():
        if not math.isfinite(v):
            return None, {"ma": "tong_khong_huu_han", "phan": k}
    return tong, None


def _co_cot_pct(rows: List[dict]) -> bool:
    # Bang co cot ty le da tinh san (oee_pct, plan_attainment_percent, "OEE %") -> ly do phai noi ro vi sao
    # khong lay trung binh cac cot do
    def la_pct(k: Any) -> bool:
        k = str(k)
        return "%" in k or k.endswith("_pct") or k.endswith("_percent")
    return any(isinstance(r, dict) and any(la_pct(k) for k in r) for r in rows)


def _tu_mau(ct: str, tong: Dict[str, float]) -> Tuple[float, float]:
    """(tu, mau) tu cac tong theo cong thuc."""
    if ct == "hang_tot":
        return tong["sl"] - tong["loi"], tong["sl"]
    if ct == "kha_dung":
        return tong["work"] - tong["loss"], tong["work"]
    if ct == "hieu_suat":
        return tong["ideal"], tong["oper"]
    return tong["tu"], tong["mau"]


def tinh_dong(r: Any, ten: str) -> Optional[float]:
    """Gia tri chi so cua MOT dong tinh tu cot tu / mau (bang chua qua enrich_rows), cung ham voi enrich_rows
    (ty_le_dat / ty_le_loi / yield_) -> cung so. Chi cho chi so `tinh_tu_dong` trong so; khong chac -> None."""
    m = SO.get(ten)
    if not isinstance(r, dict) or not m or not m["tinh_tu_dong"]:
        return None
    phan = _CONG_THUC.get(m["gop"])
    if phan is None:
        return None
    gt = {}
    for k, cots in phan.items():
        c, v = _cot(r, cots)
        if c is None:
            return None
        gt[k] = v
    if m["gop"] == "dat_ke_hoach":
        return ty_le_dat(gt["tu"], gt["mau"])
    if m["gop"] == "loi":
        return ty_le_loi(gt["tu"], gt["mau"])
    if m["gop"] == "hang_tot":
        return yield_(gt["sl"], gt["loi"])
    return None


def _gop_mot(rows: List[dict], ten: str) -> Dict[str, Any]:
    n = len(rows)
    ct = (SO.get(ten) or {}).get("gop")
    phan = _CONG_THUC.get(ct or "")
    if phan is None:
        return _khong_gop(ten, [{"ma": "khong_cach_gop"}], n)
    tong, ly_do = _tong(rows, ten, phan)
    if tong is None:
        ds = [ly_do]
        if ly_do["ma"] == "thieu_cot" and _co_cot_pct(rows):
            ds.append({"ma": "chi_co_pct"})
        return _khong_gop(ten, ds, n)
    tu, mau = _tu_mau(ct, tong)
    v = ty_le(tu, mau)
    if v is None:
        return _khong_gop(ten, [{"ma": "mau_le_0", "mau": mau}], n)
    return {"chi_so": ten, "gop": True, "cach_gop_ma": dict(TI_SO), "ly_do_ma": [],
            "tu": tu, "mau": mau, "gia_tri": round(v, 2), "so_dong": n}


def gop(rows: Iterable[Any], chi_so: str) -> Dict[str, Any]:
    """Gop nhieu dong thanh MOT so theo H42 b: Σtu ÷ Σmau x 100.

    Tra ve dict {chi_so, gop, cach_gop_ma, ly_do_ma, tu, mau, gia_tri, so_dong}; gop False -> gia_tri None + ly_do_ma
    (list ma + tham so tho, BAI 56 v5 — cau theo ngon ngu: khung_tra_loi.ly_do_gop / cach_gop).
    OEE: gop OA / OP / OQ tu Σ phut (work / loss / operating / ideal) va Σ san luong / loi roi nhan — them
    khoa "thanh_phan". Bang chi co cot % -> khong gop (KHONG lay trung binh cong %).
    """
    ten = _TEN.get(str(chi_so or "").strip(), str(chi_so or "").strip())
    try:
        ds = [r for r in (rows or []) if isinstance(r, dict)]
    except TypeError:
        ds = []
    if not ds:
        return _khong_gop(ten, [{"ma": "khong_dong"}], 0)
    m = SO.get(ten) or {}
    if m.get("gop") != "nhan_thanh_phan":
        return _gop_mot(ds, ten)
    thanh_phan = m.get("thanh_phan") or []
    if len(thanh_phan) != 3:
        return _khong_gop(ten, [{"ma": "thieu_thanh_phan"}], len(ds))
    ky = [SO[k]["ky_hieu"] for k in thanh_phan]
    tp = {k: _gop_mot(ds, k) for k in thanh_phan}
    hong = [k for k, g in tp.items() if not g["gop"]]
    if hong:
        out = _khong_gop(ten, [{"ma": "thanh_phan", "ky_hieu": SO[k]["ky_hieu"], "ly_do_ma": tp[k]["ly_do_ma"]}
                               for k in hong], len(ds))
        out["thanh_phan"] = tp
        return out
    # Nhan tren so CHUA lam tron nhu oee_service._view_oee, roi moi tron
    v = oee(*[ty_le(tp[k]["tu"], tp[k]["mau"]) for k in thanh_phan])
    if v is None:
        out = _khong_gop(ten, [{"ma": "tich_khong_huu_han", "ky": ky}], len(ds))
        out["thanh_phan"] = tp
        return out
    return {"chi_so": ten, "gop": True, "cach_gop_ma": {"ma": "tich", "ky": ky}, "ly_do_ma": [],
            "tu": None, "mau": None, "gia_tri": round(v, 2), "so_dong": len(ds), "thanh_phan": tp}


def oee_trung_binh_may(gia_tri_may: Iterable[Any]) -> Optional[float]:
    """Trung binh OEE cac MAY (luat 21/09) — ngoai le duy nhat duoc lay trung binh cong. Chi dung cho OEE may,
    khong dung cho line / nha may (H42 b). Co gia tri khong doc duoc -> None, khong bo qua am tham."""
    try:
        ds = list(gia_tri_may or [])
    except TypeError:
        return None
    vals = [so(v) for v in ds]
    if not vals or any(v is None for v in vals):
        return None
    return round(sum(vals) / len(vals), 2)
