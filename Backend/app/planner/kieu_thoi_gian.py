# -*- coding: utf-8 -*-
"""3.2 G1 - tang 2 TAT DINH: doi "kieu thoi gian" (khung da phan loai o tang 1) thanh moc cu the.

Hop dong (test_kieu_thoi_gian_chap_nhan.py):
  doi_moc(thoi_gian, hom_nay, bay_gio, loai_so, *, lich=None) -> dict
    {from, to (ngay ISO, gom ca hai dau), gio_tu?, gio_den? ("HH:MM"), do_chi_tiet, nguon}
    hoac HoiLai(ly_do). Ham thuan, khong I/O, khong goi MES, khong doc dong ho that.
  lich: dict {date: lich_ca.doan_tu_api(items, date)}; vang / khong co ngay do thi dau_ca
    mac dinh 06:00 (B99), rieng kieu `ca` thi HoiLai (cho 4.3).
Kien truc: chi tach chu so + don vi trong cac chuoi `*_nguyen_van`; khong doc cau goc,
khong mau theo cau, khong danh sach cum tu. Don vi theo ngon ngu va ten thang lay tu
config/thoi_gian_ghep.yaml (mien ratchet bai59, nen don vi tieng Han nam o do, khong o .py
nay). Truc ngay theo loai so lay tu ontology khung.truc_ngay_loai_so.
`giai_khung` la ham cap module dung chung voi dem_serial_service: bat_dau "dau_ca"
-> dau ca dau tien theo lich (qua moc_tu_sang, lazy-import de tranh vong lap import),
bat_dau ISO/datetime -> khong goi lich; ket_thuc "bay_gio"/trong -> bay_gio.
"""
import re
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.dw import gio_vn
from . import time_expressions

VN = gio_vn.VN
_GIO_MAC_DINH = "06:00"


class HoiLai(Exception):
    """Khung khong doi duoc thanh moc -> hoi lai, khong nem ngoai le khac ra ngoai doi_moc."""

    def __init__(self, ly_do: str, khung_sang: Any = None, **tham_so: Any):
        self.ly_do = ly_do
        self.khung_sang = khung_sang
        self.tham_so = tham_so
        super().__init__(ly_do)


# ------------------------------------------------------------------ cau hinh
_TG_PATH = Path(__file__).resolve().parents[1] / "config" / "thoi_gian_ghep.yaml"
_ON_PATH = Path(__file__).resolve().parents[1] / "config" / "ontology.yaml"
_TG_CACHE: Dict[str, Any] = {"stamp": None, "doc": None}
_ON_CACHE: Dict[str, Any] = {"stamp": None, "doc": None}


def _doc_yaml(path: Path, cache: Dict[str, Any]) -> Dict[str, Any]:
    try:
        st = path.stat()
        stamp = (st.st_mtime, st.st_size)
    except OSError:
        return {}
    if cache.get("stamp") == stamp and isinstance(cache.get("doc"), dict):
        return cache["doc"]
    try:
        from app.yaml_chat import nap_chat

        with path.open("r", encoding="utf-8") as f:
            doc = nap_chat(f) or {}
    except OSError:
        doc = {}
    cache["stamp"], cache["doc"] = stamp, doc if isinstance(doc, dict) else {}
    return cache["doc"]


def _cau_hinh_gio() -> Dict[str, Any]:
    doc = _doc_yaml(_TG_PATH, _TG_CACHE)
    hau = doc.get("hau_to_gio") or {}
    truoc = doc.get("dau_buoi_truoc_gio") or {}
    don_vi_gio = doc.get("don_vi_gio") or {}
    don_vi_ngay = doc.get("don_vi_ngay") or {}
    thang_ten = {}
    for k, v in (doc.get("thang_ten") or {}).items():
        try:
            thang_ten[str(k).strip().lower()] = int(v)
        except (TypeError, ValueError):
            continue
    return {"hau": hau, "truoc": truoc, "gio": don_vi_gio, "ngay": don_vi_ngay, "thang_ten": thang_ten}


def _truc_loai_so() -> Dict[str, Any]:
    doc = _doc_yaml(_ON_PATH, _ON_CACHE)
    khung = doc.get("khung") if isinstance(doc, dict) else None
    truc = khung.get("truc_ngay_loai_so") if isinstance(khung, dict) else None
    return truc if isinstance(truc, dict) else {}


def _ints(s: Any) -> List[int]:
    if not isinstance(s, str):
        return []
    return [int(x) for x in re.findall(r"\d+", s)]


def _parse_gio(s: Any) -> Optional[str]:
    """Chuoi gio chep ("6 gio", "18h30", "6:30", "8 AM", "9pm", gio + phut theo don vi
    trong config) -> "HH:MM"; khong doc duoc / don vi la -> None. Chi dung chu so + don vi."""
    if not isinstance(s, str):
        return None
    cfg = _cau_hinh_gio()
    t = s.strip().lower()
    if not t:
        return None
    ap = None
    # Dau buoi co VI TRI trong cau hinh: got dau dung TRUOC so truoc, roi moi got
    # hau to dung SAU so; ca hai chi dat bien ap, duong chuyen am/pm o duoi dung chung.
    truoc = cfg.get("truoc") or {"am": ["am"], "pm": ["pm"]}
    for kind, vals in (("am", truoc.get("am") or ["am"]), ("pm", truoc.get("pm") or ["pm"])):
        for v in sorted((str(x).strip().lower() for x in vals if str(x).strip()), key=len, reverse=True):
            if t.startswith(v) and len(t) > len(v):
                rest = t[len(v):].strip()
                if rest and rest[0].isdigit():
                    ap, t = kind, rest
                    break
        if ap:
            break
    if ap is None:
        hau = cfg["hau"] or {"am": ["am"], "pm": ["pm"]}
        for kind, vals in (("am", hau.get("am") or ["am"]), ("pm", hau.get("pm") or ["pm"])):
            for v in sorted((str(x).strip().lower() for x in vals if str(x).strip()), key=len, reverse=True):
                tt = t.rstrip()
                if tt.endswith(v) and len(tt) > len(v):
                    ap, t = kind, tt[: -len(v)].strip()
                    break
            if ap:
                break
    if ":" in t:
        phan = t.split(":")
        if len(phan) != 2 or not phan[0].isdigit() or not phan[1].isdigit():
            return None
        gio, phut = int(phan[0]), int(phan[1])
    else:
        nums = _ints(t)
        if not nums or len(nums) > 2:
            return None
        gio, phut = nums[0], (nums[1] if len(nums) == 2 else 0)
    if phut > 59:
        return None
    if ap:
        if gio < 1 or gio > 12:
            return None
        if ap == "pm" and gio < 12:
            gio += 12
        elif ap == "am" and gio == 12:
            gio = 0
    elif gio > 23:
        return None
    con = re.sub(r"[0-9:.\s]", "", t)
    don_vi_gio = cfg.get("gio") or {}
    for don_vi in sorted(
            (str(x).strip().lower() for k in ("gio", "phut") for x in (don_vi_gio.get(k) or [])
             if str(x).strip()), key=len, reverse=True):
        con = con.replace(don_vi, "")
    # Don vi gio/phut o config gom ca dang "h"/"gio" va don vi theo ngon ngu khac; phan con
    # lai sau khi bo chu so + don vi phai rong, neu khong chuoi do khong phai gio (vd "3 ngay").
    if con.strip():
        return None
    return "%02d:%02d" % (gio, phut)

# ------------------------------------------------------------------ ngay / ky
_DT_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::\d{2}(?:\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?$")


def _doc_dt_vn(v: Any) -> Optional[datetime]:
    if isinstance(v, datetime):
        return v.astimezone(VN) if v.tzinfo is not None else v.replace(tzinfo=VN)
    if not isinstance(v, str):
        return None
    s = v.strip()
    if not _DT_RE.match(s):
        return None
    try:
        d = datetime.fromisoformat(s[:-1] + "+00:00" if s.endswith("Z") else s)
    except ValueError:
        return None
    return d.astimezone(VN) if d.tzinfo is not None else d.replace(tzinfo=VN)


def _dich_thang(nam: int, thang: int, delta: int) -> Tuple[int, int]:
    tong = (nam * 12 + (thang - 1)) + delta
    return tong // 12, tong % 12 + 1


def _thang_range(nam: int, thang: int) -> Tuple[date, date]:
    return time_expressions._month_range(nam, thang)


def _cat_mo(frm: date, to: date, hom_nay: date, cat: bool) -> Tuple[date, date]:
    if cat and frm <= hom_nay and to > hom_nay:
        return frm, hom_nay
    return frm, to


def _ky_lich_range(don_vi: Any, vi_tri: Any, hom_nay: date) -> Optional[Tuple[date, date]]:
    buoc = {"nay": 0, "truoc": 1, "truoc_nua": 2}.get(str(vi_tri or "").strip())
    if buoc is None:
        return None
    if don_vi == "ngay":
        d = hom_nay - timedelta(days=buoc)
        return d, d
    if don_vi == "tuan":
        dau = hom_nay - timedelta(days=hom_nay.weekday()) - timedelta(weeks=buoc)
        return dau, dau + timedelta(days=6)
    if don_vi == "thang":
        nam, thang = _dich_thang(hom_nay.year, hom_nay.month, -buoc)
        return _thang_range(nam, thang)
    if don_vi == "quy":
        thang_dau = ((hom_nay.month - 1) // 3) * 3 + 1
        nam, thang = _dich_thang(hom_nay.year, thang_dau, -3 * buoc)
        cuoi_nam, cuoi_thang = _dich_thang(nam, thang, 2)
        return _thang_range(nam, thang)[0], _thang_range(cuoi_nam, cuoi_thang)[1]
    if don_vi == "nam":
        nam = hom_nay.year - buoc
        return date(nam, 1, 1), date(nam, 12, 31)
    return None



def _thang_tu_ten(s: str) -> Optional[int]:
    cfg = _cau_hinh_gio()
    for ten in sorted(cfg["thang_ten"], key=len, reverse=True):
        if re.search(r"\b" + re.escape(ten) + r"\b", s):
            return cfg["thang_ten"][ten]
    return None


def _so_theo_don_vi(s: str, don_vis: List[str], truoc: bool) -> Optional[int]:
    for dv in sorted((str(x).strip().lower() for x in don_vis if str(x).strip()), key=len, reverse=True):
        m = re.search(r"(\d+)\s*" + re.escape(dv) + r"\b", s) if not truoc else re.search(r"\b" + re.escape(dv) + r"\s*(\d+)", s)
        if m:
            return int(m.group(1))
    return None


def _parse_truong(s: Any, vai_tro: Optional[str]) -> Dict[str, int]:
    if not isinstance(s, str) or not s.strip():
        return {}
    t = s.strip().lower()
    m = re.search(r"(\d{1,2})/(\d{1,2})(?:/(\d{4}))?", t)
    if m:
        out: Dict[str, int] = {"ngay": int(m.group(1)), "thang": int(m.group(2))}
        if m.group(3):
            out["nam"] = int(m.group(3))
        return out
    cfg = _cau_hinh_gio()
    don_vi = cfg["ngay"] or {}
    out = {}
    thang = _thang_tu_ten(t)
    if thang is not None:
        out["thang"] = thang
    for khoa, vai in (("thang", "thang"), ("ngay", "ngay"), ("nam", "nam")):
        v = _so_theo_don_vi(t, don_vi.get(vai) or [], False)
        if v is None:
            v = _so_theo_don_vi(t, don_vi.get(vai) or [], True)
        if v is not None:
            out.setdefault(khoa, v)
    nums = _ints(t)
    for n in nums:
        if n >= 1000:
            out.setdefault("nam", n)
    if vai_tro == "ngay" and nums and "ngay" not in out:
        out["ngay"] = nums[0]
    if vai_tro == "thang" and nums and "thang" not in out and nums[0] <= 12:
        out["thang"] = nums[0]
    if vai_tro == "nam" and nums and "nam" not in out:
        out["nam"] = nums[0]
    return out


def _khoang_cach(khoang: Tuple[date, date], hom_nay: date) -> int:
    """Khoang cach (ngay) tu hom_nay toi khoang: 0 neu hom_nay nam trong khoang."""
    frm, to = khoang
    if frm <= hom_nay <= to:
        return 0
    return (frm - hom_nay).days if frm > hom_nay else (hom_nay - to).days


def _suy_nam_thieu(lam_khoang: Any, hom_nay: date, nam_thieu: str) -> Optional[Tuple[date, date]]:
    """MOT cho suy nam thieu, dung chung cho ngay+thang, thang va 29/2.
    lam_khoang(nam) -> (from, to) hoac None (nam do khong co ngay do, vd 29/2).
    qua_khu_gan_nhat: khoang moi nhat co bat dau khong vuot hom_nay (10 nam lui).
    gan_nhat_hai_phia: so khoang qua khu gan nhat voi khoang tuong lai gan nhat
    (10 nam toi); cach deu -> HoiLai nam_mo_ho. Che do lay tu ontology
    khung.truc_ngay_loai_so.<loai_so>.nam_thieu, khong re nhanh theo ten loai so."""
    qua = None
    for y in range(hom_nay.year, hom_nay.year - 11, -1):
        rg = lam_khoang(y)
        if rg is not None and rg[0] <= hom_nay:
            qua = rg
            break
    if nam_thieu != "gan_nhat_hai_phia":
        return qua
    tuong = None
    for y in range(hom_nay.year, hom_nay.year + 11):
        rg = lam_khoang(y)
        if rg is not None and rg[0] > hom_nay:
            tuong = rg
            break
    if qua is None:
        return tuong
    if tuong is None:
        return qua
    kc_qua, kc_tuong = _khoang_cach(qua, hom_nay), _khoang_cach(tuong, hom_nay)
    if kc_tuong < kc_qua:
        return tuong
    if kc_qua < kc_tuong:
        return qua
    raise HoiLai("nam_mo_ho")


def _ngay_ten_range(frame: Any, hom_nay: date, cat: bool, nam_thieu: str = "qua_khu_gan_nhat") -> Optional[Tuple[date, date]]:
    if not isinstance(frame, dict):
        return None
    gop: Dict[str, int] = {}
    for truong, vai in (("ngay_nguyen_van", "ngay"), ("thang_nguyen_van", "thang"), ("nam_nguyen_van", "nam")):
        for k, v in _parse_truong(frame.get(truong), vai).items():
            gop.setdefault(k, v)
    for k, v in _parse_truong(frame.get("nguyen_van"), None).items():
        gop.setdefault(k, v)
    ngay, thang, nam = gop.get("ngay"), gop.get("thang"), gop.get("nam")
    if nam is not None and thang is not None and ngay is not None:
        try:
            d = date(nam, thang, ngay)
        except ValueError:
            return None
        return d, d
    if nam is not None and thang is not None:
        frm, to = _thang_range(nam, thang)
        return _cat_mo(frm, to, hom_nay, cat)
    if thang is not None and ngay is not None:
        def _lam_ngay(y: int) -> Optional[Tuple[date, date]]:
            try:
                d = date(y, thang, ngay)
            except ValueError:
                return None
            return d, d

        return _suy_nam_thieu(_lam_ngay, hom_nay, nam_thieu)
    if nam is not None and thang is None and ngay is None:
        frm, to = date(nam, 1, 1), date(nam, 12, 31)
        return _cat_mo(frm, to, hom_nay, cat)
    if thang is not None and nam is None and ngay is None:
        rg = _suy_nam_thieu(lambda y: _thang_range(y, thang), hom_nay, nam_thieu)
        if rg is None:
            return None
        return _cat_mo(rg[0], rg[1], hom_nay, cat)
    return None


def _ngay_cua(frame_ngay: Any, hom_nay: date, cat: bool, nam_thieu: str = "qua_khu_gan_nhat") -> Optional[date]:
    if not isinstance(frame_ngay, dict):
        return None
    if frame_ngay.get("kieu") == "ngay_ten" or any(k in frame_ngay for k in ("ngay_nguyen_van", "thang_nguyen_van", "nam_nguyen_van")):
        rg = _ngay_ten_range(frame_ngay, hom_nay, cat, nam_thieu)
        return rg[0] if rg and rg[0] == rg[1] else None
    vi_tri = str(frame_ngay.get("vi_tri") or "").strip()
    if vi_tri == "nay":
        return hom_nay
    if vi_tri == "truoc":
        return hom_nay - timedelta(days=1)
    if vi_tri == "truoc_nua":
        return hom_nay - timedelta(days=2)
    return None



# ------------------------------------------------------------------ giai_khung dung chung
def giai_khung(bat_dau: Any, ket_thuc: Any, bay_gio: datetime, lich: Any = None, ngay: Any = None, da_kiem_tra: bool = False):
    """Giai MOT khung thanh (ngay, gio_tu, gio_den, khung_sang). Ham cap module dung chung
    voi dem_serial_service (ban goc long trong chay()).
    bat_dau: "dau_ca" | datetime ISO | datetime; ket_thuc: "bay_gio" | trong | ISO | datetime.
    lich: ket qua lich_ca.doan_tu_api cho ngay do (hoac None / {"_loi": ...}); chi dung khi
    bat_dau = "dau_ca". ngay: ngay muc tieu (trong_ngay); vang -> ngay cua bay_gio.
    Loi -> HoiLai(khung_hong | khung_nhieu_ngay | khung_dao | chua_vao_ca)."""
    bg = bay_gio.astimezone(VN) if isinstance(bay_gio, datetime) and bay_gio.tzinfo is not None else bay_gio
    if not isinstance(bg, datetime):
        raise HoiLai("khung_hong", x=str(bay_gio)[:40])
    if ket_thuc in (None, "") or str(ket_thuc).strip().lower() == "bay_gio":
        t_den = bg
    else:
        t_den = _doc_dt_vn(ket_thuc)
        if t_den is None:
            raise HoiLai("khung_hong", x=str(ket_thuc)[:40])
    khung_sang = None
    if str(bat_dau or "").strip().lower() == "dau_ca":
        ngay_out = ngay if isinstance(ngay, date) else bg.date()
        if not da_kiem_tra and ngay_out != t_den.date():
            raise HoiLai("khung_nhieu_ngay")
        try:
            from app.adapters.dem_serial_service import moc_tu_sang as _moc
        except Exception:
            _moc = None
        if _moc is not None:
            khung_sang = _moc(lich, ngay_out, bg)
        else:
            gio_den0 = bg.strftime("%H:%M") if bg.date() == ngay_out else "23:59"
            khung_sang = {"gio_tu": _GIO_MAC_DINH, "gio_den": gio_den0, "nguon": "mac_dinh", "ten_ca": "",
                          "chua_vao_ca": bg.date() == ngay_out and gio_den0 <= _GIO_MAC_DINH,
                          "ngay": ngay_out, "rang_sang": bg.date() == ngay_out and bg.hour < 6}
        if not da_kiem_tra and khung_sang.get("chua_vao_ca"):
            raise HoiLai("chua_vao_ca", khung_sang=khung_sang)
        gio_tu = khung_sang["gio_tu"]
    else:
        t_tu = _doc_dt_vn(bat_dau)
        if t_tu is None:
            raise HoiLai("khung_hong", x=str(bat_dau)[:40])
        ngay_out, gio_tu = t_tu.date(), t_tu.strftime("%H:%M")
    if not da_kiem_tra and t_den.date() != ngay_out:
        raise HoiLai("khung_nhieu_ngay")
    gio_den = t_den.strftime("%H:%M")
    if khung_sang is not None:
        khung_sang = dict(khung_sang)
        khung_sang["gio_den"] = gio_den
    if gio_den <= gio_tu:
        raise HoiLai("khung_dao")
    return ngay_out, gio_tu, gio_den, khung_sang


_giai_khung = giai_khung



# ------------------------------------------------------------------ doi_moc: phan chung
def _ket_qua(frm: date, to: date, do_chi_tiet: str, nguon: str, gio_tu: Any = None, gio_den: Any = None) -> Dict[str, Any]:
    out: Dict[str, Any] = {"from": frm.isoformat(), "to": to.isoformat(), "do_chi_tiet": do_chi_tiet, "nguon": nguon}
    if gio_tu:
        out["gio_tu"] = gio_tu
    if gio_den:
        out["gio_den"] = gio_den
    return out


def _loai_info(loai_so: Any) -> Dict[str, Any]:
    truc = _truc_loai_so()
    if not isinstance(loai_so, str) or loai_so not in truc or not isinstance(truc[loai_so], dict):
        raise HoiLai("loai_so_la")
    return truc[loai_so]


def _lich_ngay(lich: Any, ngay: date) -> Any:
    if isinstance(lich, dict) and ngay in lich:
        return lich[ngay]
    return {"doan": [], "dau_ca_ngay_lich": []}


def _het_ca_gio(lich_entry: Any, ngay: date, gio_tu: str) -> Optional[Tuple[str, date]]:
    doan = lich_entry.get("doan") if isinstance(lich_entry, dict) else None
    if not isinstance(doan, list):
        return None
    for x in doan:
        if not isinstance(x, dict):
            continue
        bd = x.get("bat_dau")
        kt = x.get("ket_thuc")
        if isinstance(bd, datetime) and bd.tzinfo is not None and bd.astimezone(VN).date() == ngay and bd.astimezone(VN).strftime("%H:%M") == gio_tu:
            if isinstance(kt, datetime) and kt.tzinfo is not None:
                kv = kt.astimezone(VN)
                return kv.strftime("%H:%M"), kv.date()
    return None


def _doi_trong_ngay(tg: Dict[str, Any], hom_nay: date, bay_gio: datetime, lich: Any, cat: bool, nam_thieu: str = "qua_khu_gan_nhat") -> Dict[str, Any]:
    ngay = _ngay_cua(tg.get("ngay"), hom_nay, cat, nam_thieu)
    if ngay is None:
        raise HoiLai("ngay_la")
    bd = str(tg.get("bat_dau") or "").strip()
    kt = str(tg.get("ket_thuc") or "").strip()
    bg = bay_gio.astimezone(VN) if bay_gio.tzinfo is not None else bay_gio.replace(tzinfo=VN)
    gio_bay_gio = bg.strftime("%H:%M")
    if bd == "dau_ca":
        entry = _lich_ngay(lich, ngay) if isinstance(lich, dict) else {"doan": [], "dau_ca_ngay_lich": []}
        if kt == "het_ca":
            moc = None
            try:
                from app.adapters.dem_serial_service import moc_tu_sang as _moc

                moc = _moc(entry, ngay, bg)
            except Exception:
                moc = None
            if moc is None:
                raise HoiLai("het_ca_la")
            het = _het_ca_gio(entry, ngay, moc["gio_tu"])
            if het is None or het[1] != ngay:
                raise HoiLai("het_ca_la")
            if het[0] <= moc["gio_tu"]:
                raise HoiLai("khung_dao")
            return _ket_qua(ngay, ngay, "trong_ngay:dau_ca-het_ca", moc["nguon"], moc["gio_tu"], het[0])
        if kt == "gio":
            gio_den = _parse_gio(tg.get("gio_ket_thuc_nguyen_van"))
            if gio_den is None:
                raise HoiLai("gio_la")
            ket_dt = datetime(ngay.year, ngay.month, ngay.day, int(gio_den[:2]), int(gio_den[3:5]), tzinfo=VN)
        elif kt in ("", "bay_gio"):
            ket_dt = "bay_gio"
        else:
            raise HoiLai("ket_thuc_la")
        d, gio_tu, gio_den, khung = giai_khung("dau_ca", ket_dt, bg, lich=entry, ngay=ngay)
        return _ket_qua(d, d, "trong_ngay:dau_ca", (khung or {}).get("nguon") or "mac_dinh", gio_tu, gio_den)
    if bd == "dau_ngay_lam_viec":
        gio_tu = _GIO_MAC_DINH
        if kt in ("", "bay_gio"):
            if ngay != hom_nay:
                raise HoiLai("khung_nhieu_ngay")
            gio_den = gio_bay_gio
            if gio_den <= gio_tu:
                raise HoiLai("chua_vao_ca")
        elif kt == "gio":
            gio_den = _parse_gio(tg.get("gio_ket_thuc_nguyen_van"))
            if gio_den is None or gio_den <= gio_tu:
                raise HoiLai("khung_dao" if gio_den else "gio_la")
        else:
            raise HoiLai("ket_thuc_la")
        return _ket_qua(ngay, ngay, "trong_ngay:dau_ngay_lam_viec", "mac_dinh", gio_tu, gio_den)
    if bd == "gio":
        gio_tu = _parse_gio(tg.get("gio_bat_dau_nguyen_van"))
        if gio_tu is None:
            raise HoiLai("gio_la")
        if kt in ("", "bay_gio"):
            if ngay != hom_nay:
                raise HoiLai("khung_nhieu_ngay")
            gio_den = gio_bay_gio
        elif kt == "gio":
            gio_den = _parse_gio(tg.get("gio_ket_thuc_nguyen_van"))
            if gio_den is None:
                raise HoiLai("gio_la")
        elif kt == "het_ca":
            entry = _lich_ngay(lich, ngay) if isinstance(lich, dict) else None
            het = _het_ca_gio(entry, ngay, gio_tu) if entry is not None else None
            if het is None or het[1] != ngay:
                raise HoiLai("het_ca_la")
            gio_den = het[0]
        else:
            raise HoiLai("ket_thuc_la")
        if gio_den <= gio_tu:
            raise HoiLai("khung_dao")
        if ngay == hom_nay and gio_tu >= gio_bay_gio:
            raise HoiLai("tuong_lai")
        return _ket_qua(ngay, ngay, "trong_ngay:gio", "khung", gio_tu, gio_den)
    raise HoiLai("bat_dau_la")



def _doi_ca(tg: Dict[str, Any], ngay: date, lich_entry: Any, bay_gio: datetime) -> Dict[str, Any]:
    so = _ints(tg.get("ca_nguyen_van"))
    if not so:
        raise HoiLai("ca_la")
    so_ca = so[0]
    doan = lich_entry.get("doan") if isinstance(lich_entry, dict) else None
    if not isinstance(doan, list):
        raise HoiLai("ca_la")
    bg = bay_gio.astimezone(VN) if bay_gio.tzinfo is not None else bay_gio.replace(tzinfo=VN)
    ung = []
    for x in doan:
        if not isinstance(x, dict):
            continue
        bd, kt = x.get("bat_dau"), x.get("ket_thuc")
        if not (isinstance(bd, datetime) and bd.tzinfo is not None and isinstance(kt, datetime) and kt.tzinfo is not None):
            continue
        bdv, ktv = bd.astimezone(VN), kt.astimezone(VN)
        if bdv.date() != ngay:
            continue
        ung_vien = set(_ints(x.get("ten_ca")))
        ma = str(x.get("ca") or "")
        so_cuoi = re.search(r"(\d+)\s*$", ma)
        if so_cuoi:
            ung_vien.add(int(so_cuoi.group(1)) % 1000)
        if so_ca in ung_vien:
            ung.append((bdv, ktv))
    if not ung:
        raise HoiLai("ca_la")
    bat_dt, ket_dt = min(ung, key=lambda z: z[0])
    if bg < bat_dt:
        raise HoiLai("chua_vao_ca")
    ket_hieu = min(ket_dt, bg)
    return _ket_qua(bat_dt.date(), ket_hieu.date(), "ca", "lich", bat_dt.strftime("%H:%M"), ket_hieu.strftime("%H:%M"))


def _doi_gan_day(tg: Dict[str, Any], hom_nay: date, bay_gio: datetime) -> Dict[str, Any]:
    so = _ints(tg.get("so_nguyen_van"))
    if not so or so[0] < 1:
        raise HoiLai("so_la")
    n = so[0]
    don_vi = tg.get("don_vi")
    bg = bay_gio.astimezone(VN) if bay_gio.tzinfo is not None else bay_gio.replace(tzinfo=VN)
    if don_vi == "gio":
        # Tru khoang thoi gian tren moc bay_gio do caller truyen, khong phai lay gio/mui gio hien tai (khong now()).
        bat = bg - timedelta(hours=n)
        return _ket_qua(bat.date(), bg.date(), "gan_day:gio", "khung", bat.strftime("%H:%M"), bg.strftime("%H:%M"))
    if don_vi == "ngay":
        return _ket_qua(hom_nay - timedelta(days=n), hom_nay, "gan_day:ngay", "khung")
    if don_vi == "tuan":
        return _ket_qua(hom_nay - timedelta(weeks=n), hom_nay, "gan_day:tuan", "khung")
    if don_vi == "thang":
        return _ket_qua(time_expressions._shift_months(hom_nay, -n), hom_nay, "gan_day:thang", "khung")
    raise HoiLai("don_vi_la")


def _range_cua_khung(frame: Any, hom_nay: date, cat: bool, nam_thieu: str = "qua_khu_gan_nhat") -> Optional[Tuple[date, date]]:
    if not isinstance(frame, dict):
        return None
    if frame.get("kieu") == "ky_lich":
        rg = _ky_lich_range(frame.get("don_vi"), frame.get("vi_tri"), hom_nay)
        return _cat_mo(rg[0], rg[1], hom_nay, cat) if rg else None
    if frame.get("kieu") == "ngay_ten":
        return _ngay_ten_range(frame, hom_nay, cat, nam_thieu)
    return None



def doi_moc(thoi_gian: Any, hom_nay: Any, bay_gio: Any, loai_so: Any, *, lich: Any = None) -> Any:
    """Xem docstring dau file. Rac vao -> HoiLai, khong nem ngoai le, khong sua dau vao."""
    try:
        if not isinstance(thoi_gian, dict):
            return HoiLai("khung_la")
        if isinstance(hom_nay, datetime):
            hom_nay = hom_nay.date()
        if not isinstance(hom_nay, date) or not isinstance(bay_gio, datetime):
            return HoiLai("khung_la")
        bg = bay_gio.astimezone(VN) if bay_gio.tzinfo is not None else bay_gio.replace(tzinfo=VN)
        info = _loai_info(loai_so)
        cat = bool(info.get("cat_ky_mo"))
        # MOT cho doc nam_thieu: truyen xuong moi duong suy nam (ngay_ten, khoang,
        # tu_moc_den_nay, ngay cua trong_ngay/ca); gia tri la -> che do cu.
        nam_thieu = info.get("nam_thieu") if isinstance(info.get("nam_thieu"), str) else "qua_khu_gan_nhat"
        if nam_thieu not in ("qua_khu_gan_nhat", "gan_nhat_hai_phia"):
            nam_thieu = "qua_khu_gan_nhat"
        truc = info.get("truc")
        kieu = thoi_gian.get("kieu")
        if kieu == "ky_lich":
            rg = _ky_lich_range(thoi_gian.get("don_vi"), thoi_gian.get("vi_tri"), hom_nay)
            if rg is None:
                return HoiLai("ky_lich_la")
            frm, to = _cat_mo(rg[0], rg[1], hom_nay, cat)
            gio_tu = _GIO_MAC_DINH if (truc == "06:00" and thoi_gian.get("don_vi") == "ngay") else None
            return _ket_qua(frm, to, "ky_lich", "khung", gio_tu)
        if kieu == "ngay_ten":
            rg = _ngay_ten_range(thoi_gian, hom_nay, cat, nam_thieu)
            if rg is None:
                return HoiLai("ngay_ten_la")
            return _ket_qua(rg[0], rg[1], "ngay_ten", "khung")
        if kieu == "trong_ngay":
            return _doi_trong_ngay(thoi_gian, hom_nay, bg, lich, cat, nam_thieu)
        if kieu == "ca":
            ngay = _ngay_cua(thoi_gian.get("ngay"), hom_nay, cat, nam_thieu)
            if ngay is None:
                return HoiLai("ngay_la")
            if not isinstance(lich, dict) or ngay not in lich:
                return HoiLai("ca_chua_co_lich")
            return _doi_ca(thoi_gian, ngay, lich[ngay], bg)
        if kieu == "gan_day":
            return _doi_gan_day(thoi_gian, hom_nay, bg)
        if kieu == "tu_moc_den_nay":
            rg = _range_cua_khung(thoi_gian.get("moc"), hom_nay, cat, nam_thieu)
            if rg is None:
                return HoiLai("moc_la")
            if rg[0] > hom_nay:
                return HoiLai("khung_dao")
            return _ket_qua(rg[0], hom_nay, "tu_moc_den_nay", "khung")
        if kieu == "khoang":
            rg_tu = _range_cua_khung(thoi_gian.get("tu"), hom_nay, cat, nam_thieu)
            rg_den = _range_cua_khung(thoi_gian.get("den"), hom_nay, cat, nam_thieu)
            if rg_tu is None or rg_den is None:
                return HoiLai("khoang_la")
            if rg_tu[0] > rg_den[1]:
                return HoiLai("khung_dao")
            return _ket_qua(rg_tu[0], rg_den[1], "khoang", "khung")
        return HoiLai("kieu_la")
    except HoiLai as e:
        return e
    except Exception:
        return HoiLai("khong_ro")

