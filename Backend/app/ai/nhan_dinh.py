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

import logging
import math
import os
import statistics
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.dw import gio_vn
from app.planner import chi_so

logger = logging.getLogger(__name__)

TT_BAT_THUONG = "bất thường"
TT_KY_MO = "kỳ đang mở"
TT_KHONG_NGUONG = "không có ngưỡng"
TT_DAT = "đạt"
TT_KHONG_DAT = "không đạt"

VAN_BAN_TOI_DA = 1500

# (cot ty le trong bang, ten chi so chuan cua chi_so). Thu tu = uu tien khi mot dong co hai ten cho mot chi so.
_COT = (
    ("plan_attainment_percent", "plan_attainment"),
    ("defect_percent", "defect"),
    ("yield_percent", "yield"),
    ("oa_pct", "oa"), ("availability_pct", "oa"),
    ("op_pct", "op"), ("OP %", "op"),
    ("oq_pct", "oq"),
    ("oee_pct", "oee"), ("OEE %", "oee"),
)
_THU_TU = ("plan_attainment", "defect", "yield", "oee", "oa", "op", "oq")
# OP / OEE > 100 la vo ly ve dinh nghia (B53c2); OA > 100 chi khi phut dung am, OQ > 100 chi khi loi am -> cung vo
# ly (B65-1 vong sua). Cac chi so khac > 100 co the that (vd vuot ke hoach)
_TRAN_100 = ("op", "oee", "oa", "oq")
# Mau cua OA / OQ am (lich am, san luong am): % van hien (luat 5) nhung du nam trong 0..100 cung la bat thuong
_MAU = {"oa": ("work_minutes",), "oq": ("totalActualQty", "actualQty", "actual_qty")}
_LY_DO_EN = {"âm": "negative", "> 100": "> 100", "mẫu âm": "negative denominator"}

_TEN_VI = {"plan_attainment": "Tỷ lệ đạt kế hoạch", "defect": "Tỷ lệ lỗi", "yield": "Chất lượng (yield)",
           "oa": "OA", "op": "OP (hiệu suất)", "oq": "OQ", "oee": "OEE"}
_TEN_EN = {"plan_attainment": "Plan attainment", "defect": "Defect rate", "yield": "Yield",
           "oa": "OA", "op": "OP (performance)", "oq": "OQ", "oee": "OEE"}
# Ten tu / mau de ghi "Σthuc te 1.023 ÷ Σke hoach 1.507"
_TU_MAU_VI = {"plan_attainment": ("Σthực tế", "Σkế hoạch"), "defect": ("Σlỗi", "Σthực tế"),
              "yield": ("Σ(thực tế − lỗi)", "Σthực tế")}
_TU_MAU_EN = {"plan_attainment": ("Σactual", "Σplan"), "defect": ("Σdefects", "Σactual"),
              "yield": ("Σ(actual − defects)", "Σactual")}

_KHOA_LINE = ("lineCode", "line", "lineName", "lineId")
_KHOA_MODEL = ("model", "modelCode", "modelName", "itemCode")
_KHOA_THOI_GIAN = ("date", "month", "week")

_DUONG_DAN_NGUONG = os.path.join(os.path.dirname(__file__), "..", "config", "danh_gia.yaml")


# ------------------------------------------------------------------ nguong
def nap_nguong(path: Optional[str] = None) -> Dict[str, Any]:
    """Doc `nguong` trong danh_gia.yaml. Thieu file / YAML hong / sai kieu -> {} (= khong co nguong, khong cham)."""
    try:
        import yaml
        with open(path or _DUONG_DAN_NGUONG, encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
        ng = data.get("nguong") if isinstance(data, dict) else None
        return ng if isinstance(ng, dict) else {}
    except Exception as e:  # noqa: BLE001 — thieu nguong khong duoc lam hong cau tra loi
        logger.warning("Khong doc duoc danh_gia.yaml (%s) -> coi nhu khong co nguong", type(e).__name__)
        return {}


def _nguong_cua(nguong: Dict[str, Any], nha_may: Optional[str], ten: str) -> Optional[Tuple[str, float]]:
    """('min'|'max', so) cho chi so `ten` cua nha may; nguong rieng nha may thang '*'. Sai kieu -> None."""
    for k in ((str(nha_may).strip() if nha_may else None), "*"):
        if not k:
            continue
        theo_nm = nguong.get(k)
        if not isinstance(theo_nm, dict):
            continue
        n = theo_nm.get(ten)
        if not isinstance(n, dict):
            continue
        # Chi nhan dung MOT chieu: vua min vua max la nguong chua ro y -> bo, khong doan
        co = [(c, chi_so.so(n.get(c))) for c in ("min", "max") if c in n]
        if len(co) == 1 and co[0][1] is not None:
            return co[0][0], co[0][1]
    return None


# ------------------------------------------------------------------ tien ich
def _gia_tri(r: dict, ten: str) -> Tuple[Optional[str], Optional[float]]:
    """(cot, so) cua chi so `ten` trong dong; cot co mat ma khong doc duoc so -> (cot, None)."""
    co_mat = None
    for cot, t in _COT:
        if t != ten or cot not in r or r.get(cot) in (None, ""):
            continue
        v = chi_so.so(r.get(cot))
        if v is not None:
            return cot, v
        co_mat = co_mat or cot
    if co_mat is None and ten in ("plan_attainment", "defect", "yield"):
        # Bang chua qua enrich_rows (vd thong ke theo model tu kho): tinh tu cot tu / mau qua chi_so, cung cong
        # thuc enrich_rows -> cung so
        _c1, sl = chi_so._cot(r, chi_so._SL)
        if ten == "plan_attainment":
            _c2, kh = chi_so._cot(r, chi_so._KH)
            v = chi_so.ty_le_dat(sl, kh) if _c1 and _c2 else None
        else:
            _c2, loi = chi_so._cot(r, chi_so._LOI)
            v = (chi_so.ty_le_loi(loi, sl) if ten == "defect" else chi_so.yield_(sl, loi)) if _c1 and _c2 else None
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
    keys = set()
    for r in rows:
        keys.update(r.keys())
    if any(t == ten and c in keys for c, t in _COT):
        return True
    co = lambda cots: any(c in keys for c in cots)  # noqa: E731
    if ten == "plan_attainment":
        return co(chi_so._SL) and co(chi_so._KH)
    if ten in ("defect", "yield"):
        return co(chi_so._SL) and co(chi_so._LOI)
    if ten == "oee":
        return co(("work_minutes", "operating_minutes", "ideal_minutes"))
    return False


def _rong(entity: Any, n: int) -> Dict[str, Any]:
    return {"entity": entity, "so_dong": n, "ky": ("", ""), "nha_may": None, "ky_mo": False, "tinh_den": None,
            "ngay": None, "tong": {}, "trang_thai": [], "bat_thuong": [], "lech": [], "xep_hang": [],
            "xu_huong": None, "co_nguong": False, "khoa_xep_hang": None}


# ------------------------------------------------------------------ nhan dinh
def nhan_dinh(rows: Any, entity: Any = "production", ky: Any = None, nguon: Any = None,
              nha_may: Any = None, nguong: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Ban nhan dinh tat dinh cho bang `rows`. ky = (from, to); nguon = _src_plan cua app.py (factory/from/to).

    nguong=None -> doc danh_gia.yaml (test tiem dict gia vao day). Khong bao gio nem loi.
    """
    try:
        ds = [r for r in (rows if isinstance(rows, list) else []) if isinstance(r, dict)]
    except Exception:  # noqa: BLE001
        ds = []
    try:
        return _nhan_dinh(ds, entity, ky, nguon, nha_may, nguong)
    except Exception as e:  # noqa: BLE001 — ban nhan dinh hong thi bo, cau tra loi van di (khong cham gi)
        logger.warning("nhan_dinh loi (%s) -> ban rong", type(e).__name__)
        return _rong(entity, len(ds))


def _nhan_dinh(ds: List[dict], entity: Any, ky: Any, nguon: Any, nha_may: Any,
               nguong: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    nd = _rong(entity, len(ds))
    d_from, d_to = _ky(ky, nguon)
    nd["ky"] = (d_from, d_to)
    nm = nha_may or (nguon.get("factory") if isinstance(nguon, dict) else None)
    nd["nha_may"] = nm
    now = gio_vn.bay_gio()
    if d_to and gio_vn.ky_con_chay(d_to, now.date()):
        nd["ky_mo"] = True
        nd["tinh_den"] = now.strftime("%H:%M")
        nd["ngay"] = now.date().isoformat()
    if not ds:
        return nd
    ng = nap_nguong() if nguong is None else (nguong if isinstance(nguong, dict) else {})

    co = [t for t in _THU_TU if _co_chi_so(ds, t)]
    # Tong toan bang: H42 b. oa / op / oq nam trong "thanh_phan" cua oee
    for t in co:
        if t in ("oa", "op", "oq"):
            continue
        nd["tong"][t] = chi_so.gop(ds, t)

    # Trang thai tung dong x chi so
    for i, r in enumerate(ds):
        for t in co:
            cot, v = _gia_tri(r, t)
            if cot is None:
                continue
            if v is None:
                continue  # cot co mat ma khong doc duoc -> khong cham, khong doan
            mau_am = t in _MAU and (chi_so._cot(r, _MAU[t])[1] or 0) < 0
            if v < 0 or (t in _TRAN_100 and round(v, 2) > 100) or mau_am:
                tt = TT_BAT_THUONG
                nd["bat_thuong"].append({"dong": i, "ten": _nhan_dong(r), "chi_so": t, "cot": cot, "gia_tri": v,
                                         "ly_do": "mẫu âm" if mau_am else ("âm" if v < 0 else "> 100")})
            elif nd["ky_mo"]:
                tt = TT_KY_MO
            else:
                n = _nguong_cua(ng, nm, t)
                if n is None:
                    tt = TT_KHONG_NGUONG
                else:
                    nd["co_nguong"] = True
                    tt = TT_DAT if ((v >= n[1]) if n[0] == "min" else (v <= n[1])) else TT_KHONG_DAT
            nd["trang_thai"].append({"dong": i, "ten": _nhan_dong(r), "chi_so": t, "gia_tri": v,
                                     "trang_thai": tt, "nguong": _nguong_cua(ng, nm, t)})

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
def _fmt(x: Any, vi: bool) -> str:
    v = chi_so.so(x)
    if v is None:
        return str(x)
    s = "{:,.0f}".format(v) if abs(v - round(v)) < 1e-9 else "{:,.2f}".format(v)
    return s.replace(",", "\x00").replace(".", ",").replace("\x00", ".") if vi else s


_HUONG_EN = {"tăng": "up", "giảm": "down", "đi ngang": "flat"}


def _nhan_cot(khoa: Any, vi: bool) -> str:
    """B65-4d: ten cot trong ban nhan dinh = ten hien thi cua giao dien (response_blocks.column_label), cung ten voi
    du lieu gui LLM; khong thi LLM chep "lineCode" ra cau tra loi."""
    try:
        from app.response_blocks import column_label

        return column_label(str(khoa), "vi" if vi else "en")
    except Exception:  # noqa: BLE001
        return str(khoa)


def van_ban(nd: Any, is_vi: bool = True) -> str:
    """Doan BAN NHAN DINH dua vao prompt (<= 1500 ky tu). Bang khong co chi so nao -> "" (khong them gi)."""
    try:
        return _van_ban(nd, bool(is_vi))
    except Exception as e:  # noqa: BLE001
        logger.warning("van_ban nhan dinh loi (%s)", type(e).__name__)
        return ""


def _van_ban(nd: Any, vi: bool) -> str:
    if not isinstance(nd, dict) or not (nd.get("tong") or nd.get("trang_thai")):
        return ""
    ten = _TEN_VI if vi else _TEN_EN
    f = lambda x: _fmt(x, vi)  # noqa: E731
    dong: List[str] = []
    dong.append(
        "BẢN NHẬN ĐỊNH (hệ thống đã tính sẵn từ dữ liệu — chỉ diễn đạt lại, không tự chấm, không tự tính, "
        "không tự gộp %):" if vi else
        "ASSESSMENT SHEET (pre-computed by the system from the data — only restate it; do not score, compute or "
        "combine percentages yourself):")
    if nd.get("ky_mo"):
        dong.append(
            "- Kỳ đang mở: số liệu tính đến %s ngày %s — đây là TIẾN ĐỘ đến giờ; trạng thái mọi chỉ số là "
            "\"kỳ đang mở\"." % (nd.get("tinh_den"), nd.get("ngay")) if vi else
            "- Period still running: figures up to %s on %s — this is PROGRESS so far; every metric's status is "
            "\"period running\"." % (nd.get("tinh_den"), nd.get("ngay")))
    for t, g in (nd.get("tong") or {}).items():
        if not isinstance(g, dict):
            continue
        if not g.get("gop"):
            dong.append(("- %s toàn bảng: không gộp (%s)." if vi else "- %s, whole table: not combined (%s).")
                        % (ten.get(t, t), g.get("ly_do")))
        elif t == "oee":
            tp = g.get("thanh_phan") or {}
            dong.append(("- OEE toàn bảng = OA %s%% × OP %s%% × OQ %s%% = %s%% (mỗi phần Σtử ÷ Σmẫu, %d dòng)."
                         if vi else
                         "- OEE, whole table = OA %s%% × OP %s%% × OQ %s%% = %s%% (each part Σnum ÷ Σden, %d rows).")
                        % (f(tp.get("oa", {}).get("gia_tri")), f(tp.get("op", {}).get("gia_tri")),
                           f(tp.get("oq", {}).get("gia_tri")), f(g.get("gia_tri")), g.get("so_dong") or 0))
        else:
            tu, mau = (_TU_MAU_VI if vi else _TU_MAU_EN).get(t, ("Σ", "Σ"))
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
                nguong_txt = ("≥ " if n and n[0] == "min" else "≤ ") + f(n[1]) if n else "?"
                kd = ", ".join("%s %s%%" % (s["ten"], f(s["gia_tri"])) for s in d[TT_KHONG_DAT][:6])
                dong.append(("- %s theo ngưỡng đã duyệt (%s): %d dòng đạt, %d dòng không đạt%s." if vi else
                             "- %s against the approved threshold (%s): %d rows pass, %d rows fail%s.")
                            % (ten.get(t, t), nguong_txt, len(d[TT_DAT]), len(d[TT_KHONG_DAT]),
                               (" (" + kd + ")") if kd else ""))
        if any(s.get("trang_thai") == TT_KHONG_NGUONG for s in nd.get("trang_thai") or []):
            dong.append(
                "- Chưa có ngưỡng đánh giá được duyệt cho các chỉ số còn lại → trạng thái \"không có ngưỡng\": "
                "chỉ nêu số, không kết luận tốt/xấu." if vi else
                "- No approved threshold for the remaining metrics → status \"no threshold\": state the figures "
                "only, draw no good/bad conclusion.")
    bt = nd.get("bat_thuong") or []
    if bt:
        dong.append(("- Bất thường (không chấm, cần kiểm tra dữ liệu): " if vi else
                     "- Anomalies (not scored, data needs checking): ")
                    + "; ".join("%s: %s %s%% (%s)" % (b["ten"], ten.get(b["chi_so"], b["chi_so"]), f(b["gia_tri"]),
                                                      b["ly_do"] if vi else _LY_DO_EN.get(b["ly_do"], b["ly_do"]))
                                for b in bt[:8])
                    + (" … (+%d)" % (len(bt) - 8) if len(bt) > 8 else "") + ".")
    for l_ in (nd.get("lech") or [])[:2]:
        dong.append(("- %s: %s lệch bất thường (z=%s), %s%%." if vi else "- %s: %s deviates unusually (z=%s), %s%%.")
                    % (l_["ten"], ten.get(l_["chi_so"], l_["chi_so"]), f(l_["z"]), f(l_["gia_tri"])))
    for x in (nd.get("xep_hang") or [])[:3]:
        cn = ", ".join("%s (%s%%)" % (n, f(v)) for n, v in x["cao_nhat"][:3])
        tn = ", ".join("%s (%s%%)" % (n, f(v)) for n, v in x["thap_nhat"][:3])
        dong.append(("- Xếp hạng %s (mỗi %s một dòng): cao nhất %s; thấp nhất %s." if vi else
                     "- Ranking by %s (one row per %s): highest %s; lowest %s.")
                    % (ten.get(x["chi_so"], x["chi_so"]), _nhan_cot(x["khoa"], vi), cn, tn))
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
    return "\n".join(out)[:VAN_BAN_TOI_DA]
