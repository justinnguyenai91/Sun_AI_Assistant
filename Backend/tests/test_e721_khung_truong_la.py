# -*- coding: utf-8 -*-
"""KHOAN-E721 (GS E721): a strange time frame never silently widens the period.

Frames go through the real path kiem_khung -> _check_time_frame -> doi_moc.
Today is fixed: 2026-11-17. Expectations are hand-written from the E721 law,
not from code output. 0 LLM / MES / DB / Redis.

(a) valid day + bad weekday label -> drop the label, keep the day.
(b) bad day, month left -> NEVER the whole month, ask back (khong_ro).
(c) bad hour, day left -> NEVER the whole day, ask back (khong_ro).
(d) ky_lich + bad shift span -> keep by the remaining detail.
(e) unresolvable named date, no inherited period -> ask back.
(f) as (e) WITH an inherited period -> still ask back.
(g) 'loi ngay 21/10 thang truoc' (vi/en/ko) -> never October as a month.
(h) a fully valid frame is unchanged (control).

Chay: python tests/test_e721_khung_truong_la.py (tu Backend, python3)."""
import copy
import datetime as _dt
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false"})

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:300])


from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import kieu_thoi_gian as kt  # noqa: E402

_HN = _dt.date(2026, 11, 17)
_BG = _dt.datetime(2026, 11, 17, 10, 0, tzinfo=_dt.timezone.utc)
_KY = {"kieu": "ky_lich", "nguyen_van": "thang truoc", "don_vi": "thang", "vi_tri": "truoc"}
_NG = {"kieu": "ngay_ten", "nguyen_van": "ngay 21/10", "ngay_nguyen_van": "21", "thang_nguyen_van": "10"}


def _kk(cau, tg, cum=None, khung_truoc=None):
    k = {"loai_cau": "data", "chi_so": ["oee"]}
    if cum is not None:
        k["cum_ky_nguyen_van"] = cum
    k["thoi_gian"] = tg
    return hc.kiem_khung(copy.deepcopy({"kind": "data", "khung": k}), cau, {}, khung_truoc)


def _fr(cau, tg, cum=None, khung_truoc=None):
    r = _kk(cau, tg, cum, khung_truoc)
    return r.get("thoi_gian") if r else None


def _moc(fr):
    return kt.doi_moc(fr, _HN, _BG, "san_xuat") if isinstance(fr, dict) else None


def _giu(ten, cau, tg, cum, kieu, ky, bo_truong=None):
    fr = _fr(cau, tg, cum)
    ok = isinstance(fr, dict) and fr.get("kieu") == kieu
    if bo_truong is not None:
        ok = ok and bo_truong not in fr
    moc = _moc(fr)
    ok = ok and isinstance(moc, dict) and (moc.get("from"), moc.get("to")) == ky
    check(ten, ok, (fr, moc))


def _hoi_lai(ten, cau, tg, cum, khung_truoc=None):
    fr = _fr(cau, tg, cum, khung_truoc)
    moc = _moc(fr)
    check(ten, isinstance(fr, dict) and fr.get("kieu") == "khong_ro" and isinstance(moc, kt.HoiLai), (fr, moc))


# (a) E721: valid day + bad weekday label -> drop the label, keep the day.
_giu("(a) ngay hop le + nhan thu la -> bo nhan, giu ngay 21/10",
     "loi ngay 21/10", dict(_NG, thu_nguyen_van="thu ba"), "ngay 21/10",
     "ngay_ten", ("2026-10-21", "2026-10-21"), bo_truong="thu_nguyen_van")
# (b) E721: bad day, month left -> NEVER the whole month, ask back.
_hoi_lai("(b) ngay la, con thang -> khong_ro, khong bao gio ca thang 10",
         "loi thang 10", {"kieu": "ngay_ten", "nguyen_van": "thang 10", "ngay_nguyen_van": "21",
                           "thang_nguyen_van": "thang 10"}, "thang 10")
# (c) E721: bad hour, day left -> NEVER the whole day, ask back.
_hoi_lai("(c) gio la, con ngay -> khong_ro, khong bao gio ca ngay",
         "san luong hom nay", {"kieu": "trong_ngay", "nguyen_van": "hom nay", "ngay": {"vi_tri": "nay"},
                                "bat_dau": "gio", "gio_bat_dau_nguyen_van": "8 gio sang",
                                "ket_thuc": "bay_gio"}, "hom nay")
# (d) E721: ky_lich + shift span not in the sentence -> keep by the remaining detail.
_giu("(d) ky_lich + ca_nguyen_van la -> giu ky_lich, ky = thang truoc",
     "loi thang truoc", dict(_KY, ca_nguyen_van="ca 2"), "thang truoc",
     "ky_lich", ("2026-10-01", "2026-10-31"), bo_truong="ca_nguyen_van")
# (e) E721: unresolvable named date, no inherited period -> ask back.
_hoi_lai("(e) ngay_ten khong giai duoc, khong co ky ke thua -> khong_ro",
         "loi ngay 21/10", {"kieu": "ngay_ten", "nguyen_van": "ngay 32/10", "ngay_nguyen_van": "32",
                             "thang_nguyen_van": "10"}, "ngay 21/10")
# (f) E721: as (e) WITH an inherited period -> still ask back.
_hoi_lai("(f) ngay_ten khong giai duoc, CO ky ke thua -> van khong_ro",
         "loi ngay 21/10", {"kieu": "ngay_ten", "nguyen_van": "ngay 32/10", "ngay_nguyen_van": "32",
                             "thang_nguyen_van": "10"}, "ngay 21/10",
         khung_truoc={"thoi_gian": dict(_KY)})
# (g) E721: 'loi ngay 21/10 thang truoc' -> never October as a month (vi/en/ko).
_hoi_lai("(g) vi: ngay 21/10 thang truoc -> khong_ro, khong bao gio ca thang 10",
         "loi ngay 21/10 thang truoc", dict(_KY, ngay=dict(_NG)), "thang truoc")
_hoi_lai("(g) en: 21/10 last month -> khong_ro, never the whole of October",
         "output on 21/10 last month",
         {"kieu": "ky_lich", "nguyen_van": "last month", "don_vi": "thang", "vi_tri": "truoc",
          "ngay": {"kieu": "ngay_ten", "nguyen_van": "on 21/10", "ngay_nguyen_van": "21",
                    "thang_nguyen_van": "10"}}, "last month")
_hoi_lai("(g) ko: 10\uc6d4 21\uc77c \uc9c0\ub09c\ub2ec -> khong_ro",
         "10\uc6d4 21\uc77c \uc9c0\ub09c\ub2ec \ubd88\ub7c9",
         {"kieu": "ky_lich", "nguyen_van": "\uc9c0\ub09c\ub2ec", "don_vi": "thang", "vi_tri": "truoc",
          "ngay": {"kieu": "ngay_ten", "nguyen_van": "10\uc6d4 21\uc77c", "ngay_nguyen_van": "21\uc77c",
                    "thang_nguyen_van": "10\uc6d4"}}, "\uc9c0\ub09c\ub2ec")
# (h) E721 control: a fully valid frame is unchanged.
_tg_h = {"kieu": "trong_ngay", "nguyen_van": "sang gio", "ngay": {"vi_tri": "nay"},
          "bat_dau": "dau_ca", "ket_thuc": "bay_gio"}
_fr_h = _fr("san luong sang gio", _tg_h, "sang gio")
_moc_h = _moc(_fr_h)
check("(h) khung hop le day du -> khong doi", _fr_h == _tg_h and isinstance(_moc_h, dict)
      and (_moc_h.get("from"), _moc_h.get("to")) == ("2026-11-17", "2026-11-17"), (_fr_h, _moc_h))

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))  # result line for run_all (_SCORE_RES)
sys.exit(1 if fails else 0)

