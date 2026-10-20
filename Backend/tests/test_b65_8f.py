# -*- coding: utf-8 -*-
"""B65-8f — hai ve tran + buoi + DON VI NGAY/THANG/THOI LUONG ngay sau ("오후 7-9월 어제", "sang 7-9 ngay",
"chieu 1-3 thang 10") KHONG phai khung gio (nhu truoc B65-8e). Moi don vi trong bang time_window_don_vi_sau x
(vi co/khong dau, en, ko) x (co/khong buoi). "7-9시", "7-9h", "7h-9h" co buoi van la gio. night 9-11 -> hoi lai.
0 Groq, 0 MES. Chay: python tests/test_b65_8f.py tu Backend."""
import datetime as dt
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import time_expressions as te  # noqa: E402

H = dt.date(2026, 10, 18)
fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("HONG:", name, "->", repr(got)[:240])


def khung(q):
    return [x for x in te.hieu_thoi_gian(q, H) if x["key"] == "time_window"]


def khung_gio(q):
    """Chi khung gio doc duoc (loai moc). Vong 3: don vi that + buoi + moc ngay/ky ("sang 7-9 tuan hom qua") la
    hoi lai (buoi khong bo im lang) -> khong tinh la khung gio."""
    return [x for x in khung(q) if x["loai"] == "moc"]


def gio(q):
    r = te.find(q, H)
    return r.get("gio_tu") if r and r.get("key") == "time_window" else None


# (buoi, don vi) theo ngon ngu; moi don vi trong bang phai co mat o day
VI_DV = ["ngày", "ngay", "tháng", "thang", "tuần", "tuan", "năm", "nam", "quý", "quy", "tiếng", "tieng",
         "phút", "phut", "giây", "giay"]
EN_DV = ["day", "days", "month", "months", "week", "weeks", "year", "years", "yr", "hour", "hours", "hr", "hrs",
         "minute", "minutes", "min", "mins", "second", "seconds", "sec", "secs"]
KO_DV = ["일", "월", "주", "년", "시간", "분", "초", "개월"]
MO_MOC = {" hôm qua": ("ngày", "ngay"), " 10": ("ngày", "ngay", "tháng", "thang", "tuần", "tuan", "quý", "quy")}
for dv in VI_DV:
    for buoi in ("", "sáng ", "chiều ", "buổi tối ", "sang ", "toi "):
        for sau in ("", " hôm qua", " 10"):
            q = "%s7-9 %s%s" % (buoi, dv, sau)
            if buoi in ("sáng ", "chiều ", "buổi tối ") and sau and dv in MO_MOC.get(sau, ()):
                # vong 2: chu don vi MO DAU mot moc ("ngay hom qua", "ngay 10", "thang 10") -> khung gio gan moc /
                # hoi lai nhu truoc B65-8f (buoi khong dau 'sang/toi' mo ho, khong xet), khong duoc roi ve ca ngay/ky im lang (khung hoac hoi lai phai con)
                hs = te.hieu_thoi_gian(q, H)
                check("vi don vi mo dau moc van giu khung/hoi lai " + q,
                      any(x["key"] == "time_window" or x["loai"] == "hoi_lai" for x in hs), hs)
                continue
            check("vi khong thanh khung " + q, not khung_gio(q) and (not khung(q) or buoi.strip() in ("sáng", "chiều", "buổi tối")), khung(q))
for dv in EN_DV:
    for buoi in ("", "morning ", "evening ", "afternoon "):
        for sau in ("", " yesterday"):
            q = "%s7-9 %s%s" % (buoi, dv, sau)
            check("en khong thanh khung " + q, not khung_gio(q) and (not khung(q) or buoi), khung(q))
for dv in KO_DV:
    for buoi in ("", "오전 ", "오후 ", "저녁 ", "아침 "):
        for sau in ("", " 어제"):
            for sep in ("", " "):
                q = "%s7-9%s%s%s" % (buoi, sep, dv, sau)
                check("ko khong thanh khung " + q, not khung_gio(q) and (not khung(q) or buoi), khung(q))
# dau '7-9月' kieu dinh lien + buoi truoc: ca da co trong tester; them dang cach chu
check("ko '오후 7-9월 어제' khong gio", gio("오후 7-9월 어제") is None, gio("오후 7-9월 어제"))

# van la gio
GIO = [("오전 7-9시", "07:00"), ("저녁 7-9시", "19:00"), ("오후 7-9시", "19:00"), ("sáng 7-9h", "07:00"),
       ("tối 7-9h", "19:00"), ("chiều 1h-3h", "13:00"), ("sáng 7h-9h hôm qua", "07:00"), ("sáng 7-9", "07:00"),
       ("tối 7-9", "19:00"), ("chiều 1-3", "13:00"), ("7-9 tối", "19:00"), ("7-9 in the morning", "07:00"),
       ("sáng 7-9 hôm qua", "07:00"), ("chiều 7h-9h ngày 10/10", "19:00")]
for q, tu in GIO:
    check("van la gio " + q, gio(q) == tu or any(x["gio_tu"] == tu for x in khung(q)), (gio(q), khung(q)))
# ranh gioi tu: "ngayf" / "months" dinh chu khac khong phai don vi -> giu nhu B65-8e (doc gio)
check("ranh gioi 'sáng 7-9 ngayx' van la gio", bool(khung("sáng 7-9 ngayx")), khung("sáng 7-9 ngayx"))
# dem: khong bao gio gio sai / ca ngay im lang
for q in ("night 9-11 yesterday", "at night 9-11", "night 9-11"):
    x = khung(q)
    check("night " + q, len(x) == 1 and x[0]["loai"] == "hoi_lai", x)

print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
