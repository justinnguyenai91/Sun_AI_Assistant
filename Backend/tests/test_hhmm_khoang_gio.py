# -*- coding: utf-8 -*-
"""KHOAN-HHMM-KHOANG-GIO-V1: khoang gio trong ngay ('19h04'/'20h04').

Ticket khoang ma hai dau la gio trong ngay phai thanh khung trong_ngay
19:04-20:04 hom nay, bang khung cua phieu trong_ngay tuong ung. May thoi
gian chi doc gio khi ca cum la mot khung (mot dau le khong doc duoc), nen
adapter doc cum ghep 'tu <tu> den <den>' bang may thoi gian chung, khong
regex rieng. Dong ho duoc ghim (gio_vn.bay_gio) vi may danh dau khung hom
nay chua toi theo gio that. Ky vong viet tu de bai, khong lay tu code.
Chay: python tests/test_hhmm_khoang_gio.py (tu thu muc Backend).
"""
import io
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import gio_vn  # noqa: E402
from app.planner import hieu_cau  # noqa: E402
from app.planner import kieu_thoi_gian as KT  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402

VN = timezone(timedelta(hours=7))
DAY = date(2026, 11, 13)
fails = 0
total = 0


def check(name, cond, extra=""):
    global fails, total
    total += 1
    if cond:
        print("DUNG", name)
    else:
        fails += 1
        print("SAI ", name, extra)


def at(hhmm, day=DAY):
    return datetime(day.year, day.month, day.day, int(hhmm[:2]), int(hhmm[3:]), tzinfo=VN)


_real_now = gio_vn.bay_gio


def pin(hhmm, day=DAY):
    gio_vn.bay_gio = lambda now=None: at(hhmm, day) if now is None else _real_now(now)


pin("21:30")


def ticket(**tg_over):
    tk = {
        "loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["actual_production_qty"],
        "y_dinh": "", "nha_may": "TMS", "nha_may_nguyen_van": "TMS",
        "thoi_gian": {"kieu": "khong_co", "nguyen_van": "", "don_vi": "", "vi_tri": "",
                      "so_nguyen_van": "", "ngay_nguyen_van": "", "thang_nguyen_van": "",
                      "nam_nguyen_van": "", "bat_dau": "", "ket_thuc": "",
                      "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "",
                      "ca_nguyen_van": "", "tu_nguyen_van": "", "den_nguyen_van": ""},
        "doi_tuong": [{"loai": "line", "nguyen_van": "CA01"}], "pham_vi": [], "chia_theo": [],
        "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
        "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
        "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
        "tham_chieu": "khong", "thieu": [], "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": [],
    }
    tk["thoi_gian"].update(tg_over)
    return tk


def khoang(nguyen_van, tu, den, **over):
    return ticket(kieu="khoang", nguyen_van=nguyen_van, tu_nguyen_van=tu, den_nguyen_van=den, **over)


def trong_ngay(nguyen_van, tu, den, vi_tri="nay"):
    return ticket(kieu="trong_ngay", nguyen_van=nguyen_van, vi_tri=vi_tri, bat_dau="gio",
                  gio_bat_dau_nguyen_van=tu, ket_thuc="gio", gio_ket_thuc_nguyen_van=den)


def frame(tk):
    return (ta.to_legacy_obj(tk).get("khung") or {}).get("thoi_gian") or {}


def plan(fr, hhmm="21:30", day=DAY):
    return KT.doi_moc(fr, day, at(hhmm, day), "san_xuat")


# --- (A) ca chinh: '19h04'/'20h04' -> trong_ngay, bang phieu trong_ngay
_f = frame(khoang("t\u1eeb l\u00fac 19h04 \u0111\u1ebfn 20h04", "19h04", "20h04"))
_t = frame(trong_ngay("t\u1eeb l\u00fac 19h04 \u0111\u1ebfn 20h04", "19h04", "20h04"))
check("khoang 19h04-20h04 thanh trong_ngay 19:04-20:04 hom nay",
      _f.get("kieu") == "trong_ngay" and _f.get("ngay") == {"vi_tri": "nay"}
      and _f.get("bat_dau") == "gio" and _f.get("gio_bat_dau_nguyen_van") == "19h04"
      and _f.get("ket_thuc") == "gio" and _f.get("gio_ket_thuc_nguyen_van") == "20h04", _f)
check("khoang 19h04-20h04 bang khung phieu trong_ngay tuong ung", _f == _t, (_f, _t))
check("ke hoach khoang = ke hoach trong_ngay",
      plan(_f) == plan(_t) == {"from": "2026-11-13", "to": "2026-11-13",
      "do_chi_tiet": "trong_ngay:gio", "nguon": "khung", "gio_tu": "19:04", "gio_den": "20:04"},
      (plan(_f), plan(_t)))

# --- bien the '19:04', '19h'
for _nv, _tu, _den, _gt, _gd in [
        ("t\u1eeb 19:04 \u0111\u1ebfn 20:04", "19:04", "20:04", "19:04", "20:04"),
        ("t\u1eeb 19h \u0111\u1ebfn 20h", "19h", "20h", "19:00", "20:00")]:
    _f = frame(khoang(_nv, _tu, _den))
    check("khoang %s-%s thanh trong_ngay" % (_tu, _den),
          _f.get("kieu") == "trong_ngay" and _f.get("ngay") == {"vi_tri": "nay"}, _f)
    _r = plan(_f)
    check("ke hoach khoang %s-%s" % (_tu, _den),
          isinstance(_r, dict) and _r.get("gio_tu") == _gt and _r.get("gio_den") == _gd, _r)

# --- ngay: hom qua, va khong cum + vi_tri
_f = frame(khoang("h\u00f4m qua t\u1eeb 19h04 \u0111\u1ebfn 20h04", "19h04", "20h04"))
check("khoang hom qua 19h04-20h04 thanh trong_ngay hom qua",
      _f.get("kieu") == "trong_ngay" and _f.get("ngay") == {"vi_tri": "truoc"}, _f)
check("ke hoach khoang hom qua",
      plan(_f) == {"from": "2026-11-12", "to": "2026-11-12", "do_chi_tiet": "trong_ngay:gio",
                   "nguon": "khung", "gio_tu": "19:04", "gio_den": "20:04"}, plan(_f))
_f = frame(khoang("", "19h04", "20h04", vi_tri="truoc"))
check("khoang khong cum + vi_tri truoc thanh trong_ngay hom qua",
      _f.get("kieu") == "trong_ngay" and _f.get("ngay") == {"vi_tri": "truoc"}
      and _f.get("nguyen_van") == "tu 19h04 den 20h04", _f)

# --- gio tuong lai -> hoi lai nhu trong_ngay (ghim 10:00)
pin("10:00")
_f = frame(khoang("h\u00f4m nay t\u1eeb 19h04 \u0111\u1ebfn 20h04", "19h04", "20h04"))
_t = frame(trong_ngay("h\u00f4m nay t\u1eeb 19h04 \u0111\u1ebfn 20h04", "19h04", "20h04"))
check("gio tuong lai co 'hom nay': khoang van thanh trong_ngay", _f.get("kieu") == "trong_ngay", _f)
_r, _rt = plan(_f, "10:00"), plan(_t, "10:00")
check("gio tuong lai co 'hom nay': hoi lai nhu trong_ngay",
      isinstance(_r, KT.HoiLai) and _r.ly_do == "tuong_lai"
      and isinstance(_rt, KT.HoiLai) and _rt.ly_do == "tuong_lai", (_r, _rt))
_f2 = frame(khoang("t\u1eeb l\u00fac 19h04 \u0111\u1ebfn 20h04", "19h04", "20h04"))
_t2 = frame(trong_ngay("t\u1eeb l\u00fac 19h04 \u0111\u1ebfn 20h04", "19h04", "20h04"))
check("gio tuong lai khong ten ngay: ke hoach bang trong_ngay",
      plan(_f2, "10:00") == plan(_t2, "10:00"), (plan(_f2, "10:00"), plan(_t2, "10:00")))
pin("21:30")

# --- (B) cac dau van khong doc duoc -> giu khoang, hoi lai
for _nv, _tu, _den in [
        ("t\u1eeb 7h t\u1ed1i \u0111\u1ebfn 8h t\u1ed1i", "7h t\u1ed1i", "8h t\u1ed1i"),
        ("t\u1eeb gi\u1edd \u0111\u1ebfn 20h04", "t\u1eeb gi\u1edd", "20h04"),
        ("t\u1eeb 19h04 \u0111\u1ebfn cu\u1ed1i th\u00e1ng", "19h04", "cu\u1ed1i th\u00e1ng"),
        ("t\u1eeb 20h04 \u0111\u1ebfn 19h04", "20h04", "19h04")]:
    _f = frame(khoang(_nv, _tu, _den))
    check("khoang %s-%s van hoi lai (giu khoang)" % (_tu, _den),
          _f.get("kieu") == "khoang" and "tu" not in _f and "den" not in _f, _f)

# --- khoang qua nua dem: hoi lai, khong lech ngay am tham
_f = frame(khoang("t\u1eeb 22h \u0111\u1ebfn 2h", "22h", "2h"))
check("khoang qua nua dem 22h-2h van hoi lai",
      _f.get("kieu") == "khoang" and "tu" not in _f and "den" not in _f, _f)
_r = plan(_f)
check("khoang qua nua dem hoi lai khoang_la",
      isinstance(_r, KT.HoiLai) and _r.ly_do == "khoang_la", _r)

# --- khoang ngay / thang / tuan khong doi
_f = frame(khoang("t\u1eeb 01/11 \u0111\u1ebfn 07/11", "01/11", "07/11"))
check("khoang ngay 01/11-07/11 khong doi",
      (_f.get("tu") or {}).get("ngay_nguyen_van") == "01/11"
      and (_f.get("den") or {}).get("ngay_nguyen_van") == "07/11", _f)
_f = frame(khoang("t\u1eeb th\u00e1ng 9 \u0111\u1ebfn th\u00e1ng 10", "th\u00e1ng 9", "th\u00e1ng 10"))
check("khoang thang 9-10 khong doi",
      (_f.get("tu") or {}).get("thang_nguyen_van") == "th\u00e1ng 9"
      and (_f.get("den") or {}).get("thang_nguyen_van") == "th\u00e1ng 10", _f)
_f = frame(khoang("t\u1eeb tu\u1ea7n tr\u01b0\u1edbc \u0111\u1ebfn tu\u1ea7n n\u00e0y", "tu\u1ea7n tr\u01b0\u1edbc", "tu\u1ea7n n\u00e0y"))
check("khoang tuan truoc-nay khong doi",
      (_f.get("tu") or {}).get("kieu") == "ky_lich"
      and (_f.get("den") or {}).get("kieu") == "ky_lich", _f)

# --- kiem_khung giu khung da chuyen
_kh = hieu_cau.kiem_khung(
    ta.to_legacy_obj(khoang("t\u1eeb l\u00fac 19h04 \u0111\u1ebfn 20h04", "19h04", "20h04")),
    "s\u1ea3n l\u01b0\u1ee3ng m\u00e1y airleak test 1 t\u1eeb l\u00fac 19h04 \u0111\u1ebfn 20h04", {})
check("kiem_khung giu khung trong_ngay da chuyen",
      isinstance(_kh, dict) and (_kh.get("thoi_gian") or {}).get("kieu") == "trong_ngay", _kh)

gio_vn.bay_gio = _real_now
print("%s \u2014 %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
