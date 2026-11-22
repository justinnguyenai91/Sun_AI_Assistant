# -*- coding: utf-8 -*-
"""E882 (GS E882, phuong an A cua BAO-KHOANH-E880B): the cat_pham_vi hint
names a concrete next range the user can retype.

Before: the hint was a generic 'ask per-period' sentence; following it
literally ('xa hon, theo tung giai doan') made the system ask back for
the period (the only one of the 14 hints the system itself did not
understand). Now cau('cat_pham_vi', ...) computes, inside khung_tra_loi
from the params it already gets (tu=applied_from, yeu_cau=requested_from,
thang=months), the immediately preceding range of the same length,
never going before yeu_cau, and phrases it with month/year at both ends.
Missing data (empty / unparsable yeu_cau) keeps the old hint sentence.
No new state, no app.py / tool_selector / hieu_cau change.

(a) khoang_ke_tiep table (hand-computed expectations).
(b) Retype: the hint vi/en/ko -> fake LLM ticket (khoang with
    tu_nguyen_van / den_nguyen_van = the exact strings in the hint)
    -> ticket_adapter.to_legacy_obj -> hieu_cau.kiem_khung ->
    kieu_thoi_gian.doi_moc (today 2026-11-21) gives exactly the next
    range, no ask-back. >= 2 cases per language.
(c) Every other _CAU entry is unchanged (sha256 pin of the root).
Mutation: restoring the old generic hint makes (b) red (no dated phrase
in the note). 0 LLM / MES / DB.
Run: python3 tests/test_e882_cut_hint_dated.py (from Backend).
"""
import copy
import hashlib
import io
import os
import sys
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false"})

from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.planner import kieu_thoi_gian as KT  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

VN = timezone(timedelta(hours=7))
DAY = date(2026, 11, 21)
NOW = datetime(2026, 11, 21, 10, 0, tzinfo=VN)

LOI = []
CA = [0]


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


# ---------------------------------------------------------------- (a) bang ham
_BANG = [
    # (tu_ap, yeu_cau, thang, mong doi) — tinh tay tu luat de bai
    ("2026-09-01", "2025-01-01", 3, (date(2026, 6, 1), date(2026, 8, 31))),    # vi du de: 3 thang giua nam
    ("2026-01-01", "2025-01-01", 3, (date(2025, 10, 1), date(2025, 12, 31))),  # vat nam 2025 -> 2026
    ("2026-03-01", "2026-01-01", 3, (date(2026, 1, 1), date(2026, 2, 28))),    # cham yeu_cau: cat tai yeu_cau
    ("2026-03-01", "2026-01-15", 3, (date(2026, 1, 15), date(2026, 2, 28))),   # cham yeu_cau giua thang
    ("2026-09-01", "2025-01-01", 1, (date(2026, 8, 1), date(2026, 8, 31))),    # months = 1
    ("2026-09-01", "2025-01-01", 12, (date(2025, 9, 1), date(2026, 8, 31))),   # months = 12
    ("2026-09-01", "", 3, None),                                              # yeu_cau rong -> None (cau cu)
    ("2026-09-01", "khong-phai-ngay", 3, None),                               # yeu_cau khong parse -> None
    ("2026-09-01", "2026-09-01", 3, None),                                    # khong con khoang truoc -> None
]
for _i, (_tu, _yc, _th, _want) in enumerate(_BANG):
    _got = ktl.khoang_ke_tiep(_tu, _yc, _th)
    check("a%d khoang_ke_tiep(%s,%s,%s)" % (_i, _tu, _yc, _th), _got == _want, _got)

# cau() roi ve cau cu khi thieu du lieu, cau co moc khi du du lieu
check("a cau cu vi", "theo từng giai đoạn" in ktl.cau("cat_pham_vi", "vi", thang=3, tu="2026-09-01", den="2026-11-21", yeu_cau=""))
check("a cau cu en", "Ask per-period" in ktl.cau("cat_pham_vi", "en", thang=3, tu="2026-09-01", den="2026-11-21", yeu_cau=""))
check("a cau cu ko", "기간별로" in ktl.cau("cat_pham_vi", "ko", thang=3, tu="2026-09-01", den="2026-11-21", yeu_cau=""))
check("a cau moi vi co moc", "tháng 6/2026" in ktl.cau("cat_pham_vi", "vi", thang=3, tu="2026-09-01", den="2026-11-21", yeu_cau="2025-01-01"))
check("a mau cat_pham_vi co %(goi_y)s x3", all("%(goi_y)s" in _s for _s in ktl._CAU["cat_pham_vi"]))

# ---------------------------------------------------------------- (b) go lai cau goi y
def _tg(**kw):
    base = {"kieu": "khong_co", "nguyen_van": "", "don_vi": "", "vi_tri": "",
            "so_nguyen_van": "", "ngay_nguyen_van": "", "thang_nguyen_van": "",
            "nam_nguyen_van": "", "bat_dau": "", "ket_thuc": "",
            "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "",
            "ca_nguyen_van": "", "tu_nguyen_van": "", "den_nguyen_van": ""}
    base.update(kw)
    return base


def _tk(**kw):
    base = {"loai_cau": "du_lieu", "cong_cu": "", "chi_so": [], "y_dinh": "",
            "nha_may": "", "nha_may_nguyen_van": "", "thoi_gian": _tg(),
            "doi_tuong": [], "pham_vi": [], "chia_theo": [],
            "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
            "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
            "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
            "tham_chieu": "khong", "thieu": [],
            "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": []}
    base.update(kw)
    return base


def _go_lai(note, cum, tu_van, den_van):
    """Chuoi trong goi y -> phieu gia -> legacy -> kiem_khung -> doi_moc."""
    tk = _tk(cong_cu="dem_serial", chi_so=["so_serial"],
             thoi_gian=_tg(kieu="khoang", nguyen_van=cum, tu_nguyen_van=tu_van, den_nguyen_van=den_van))
    fr = kiem_khung(ta.to_legacy_obj(copy.deepcopy(tk)), note, {})
    if not isinstance(fr, dict) or not isinstance(fr.get("thoi_gian"), dict):
        return ("khong_co_khung", fr)
    r = KT.doi_moc(fr["thoi_gian"], DAY, NOW, "san_xuat")
    if isinstance(r, dict):
        return (r.get("from"), r.get("to"))
    return ("hoi_lai", getattr(r, "ly_do", r))


# (locale, thang, tu_ap, den_ap, yeu_cau, cum goi y, tu_van, den_van, khoang mong doi)
_GO_LAI = [
    ("vi", 3, "2026-09-01", "2026-11-21", "2025-01-01", "từ tháng 6/2026 đến tháng 8/2026", "tháng 6/2026", "tháng 8/2026", ("2026-06-01", "2026-08-31")),
    ("vi", 3, "2026-02-01", "2026-04-30", "2025-01-01", "từ tháng 11/2025 đến tháng 1/2026", "tháng 11/2025", "tháng 1/2026", ("2025-11-01", "2026-01-31")),
    ("vi", 3, "2026-03-01", "2026-05-31", "2026-01-15", "từ 15/01/2026 đến 28/02/2026", "15/01/2026", "28/02/2026", ("2026-01-15", "2026-02-28")),
    ("en", 3, "2026-09-01", "2026-11-21", "2025-01-01", "from June 2026 to August 2026", "June 2026", "August 2026", ("2026-06-01", "2026-08-31")),
    ("en", 3, "2026-02-01", "2026-04-30", "2025-01-01", "from November 2025 to January 2026", "November 2025", "January 2026", ("2025-11-01", "2026-01-31")),
    ("en", 3, "2026-03-01", "2026-05-31", "2026-01-15", "from 2026-01-15 to 2026-02-28", "2026-01-15", "2026-02-28", ("2026-01-15", "2026-02-28")),
    ("ko", 3, "2026-09-01", "2026-11-21", "2025-01-01", "2026년 6월부터 2026년 8월까지", "2026년 6월", "2026년 8월", ("2026-06-01", "2026-08-31")),
    ("ko", 3, "2026-02-01", "2026-04-30", "2025-01-01", "2025년 11월부터 2026년 1월까지", "2025년 11월", "2026년 1월", ("2025-11-01", "2026-01-31")),
    ("ko", 3, "2026-03-01", "2026-05-31", "2026-01-15", "2026년 1월 15일부터 2026년 2월 28일까지", "2026년 1월 15일", "2026년 2월 28일", ("2026-01-15", "2026-02-28")),
]
for _i, (_loc, _th, _tu, _den, _yc, _cum, _tv, _dv, _want) in enumerate(_GO_LAI):
    _note = ktl.cau("cat_pham_vi", _loc, thang=_th, tu=_tu, den=_den, yeu_cau=_yc)
    check("b%d %s goi y chua dung cum moc" % (_i, _loc), _cum in _note and _tv in _note and _dv in _note, _note)
    _got = _go_lai(_note, _cum, _tv, _dv)
    check("b%d %s go lai ra dung khoang ke tiep" % (_i, _loc), _got == _want, _got)

# ---------------------------------------------------------------- (c) cac khoa khac giu nguyen
_khac = sorted((k, v) for k, v in ktl._CAU.items() if k != "cat_pham_vi")
_hash = hashlib.sha256(repr(_khac).encode("utf-8")).hexdigest()
# dot18 (ung18): 790 -> 798. 8 new keys: lech_chua_chia (E920);
# ds_outside_shift_label, ds_shift_split_no_calendar, ds_shift_rows_overlap
# (E935 V2); ds_tl_station, ds_station_overlap (E937 V2); sc_equipment_found,
# vw_iqc_no_report (KHOAN-E864). Hash re-measured on this tree (GS E983).
check("c so khoa khac = 798", len(_khac) == 798, len(_khac))
check("c hash cac khoa khac = dot18 c4e01d8f", _hash == "c4e01d8f587ef70ebc969d4535d2267e54f872e9b023217eb3c5d054e0d00750", _hash)

print("HONG - %d loi / %d ca: %s" % (len(LOI), CA[0], LOI) if LOI else "DAT - 0 loi / %d ca" % CA[0])
sys.exit(1 if LOI else 0)

