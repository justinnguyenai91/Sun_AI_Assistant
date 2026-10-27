# -*- coding: utf-8 -*-
"""B65-8 L2 vong sua 3 — khung gio theo LOP: dau noi x dang gio dau x dang gio cuoi x buoi x ngay.
Bat bien: cau co cum "gio <noi> gio" (it nhat mot ve co don vi) + tu ngay KHONG BAO GIO ra ca ngay; hoac doc dung
khung (buoi ap cho ca hai ve) hoac hoi lai. 0 Groq, 0 MES, 0 file. Gia gio 18/10/2026 23:00 VN (khung khong o tuong
lai). Chay: python tests/test_b65_8_l2.py tu Backend."""
import datetime as dt
import io
import itertools
import os
import sys
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import gio_vn  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402

HOM_NAY = dt.date(2026, 10, 18)
gio_vn.bay_gio = lambda now=None: dt.datetime(2026, 10, 18, 23, 0, tzinfo=gio_vn.VN)

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        if fails <= 40:
            print("HONG:", name, "->", got)


def khung(cau):
    """('doc', gio_tu, gio_den, from) | ('hoi',) | ('ca_ngay', find)."""
    f = te.find(cau, HOM_NAY)
    hs = te.hieu_thoi_gian(cau, HOM_NAY)
    if f is None:
        return ("hoi",) if any(x["loai"] == "hoi_lai" for x in hs) else ("ca_ngay", None)
    if f.get("key") == "time_window":
        return ("doc", f["gio_tu"], f["gio_den"], f["from"])
    return ("ca_ngay", f)


# ---------------------------------------------------------------- 1. to hop lop
NOI = ["-", " - ", "~", " ~ ", "–", "—", " đến ", " tới ", " den ", " to "]
# (chuoi, gio, phut, co_don_vi)
DAU = [("7", 7, 0, False), ("7h", 7, 0, True), ("7h30", 7, 30, True), ("7:30", 7, 30, True),
       ("7 giờ", 7, 0, True), ("7g", 7, 0, True), ("7.00", 7, 0, True), ("7 h", 7, 0, True)]
CUOI = [("9", 9, 0, False), ("9h", 9, 0, True), ("9h30", 9, 30, True), ("9:00", 9, 0, True),
        ("9 giờ", 9, 0, True), ("9 h", 9, 0, True), ("9.00", 9, 0, True), ("9g", 9, 0, True)]
# (truoc, sau, cong gio; None = phai hoi lai)
BUOI = [("", "", 0), ("", " chiều", 12), ("", " tối", 12), ("", " buổi chiều", 12), ("", " pm", 12),
        ("", " sáng", 0), ("", " trưa", None), ("", " đêm", None), ("chiều ", "", 12), ("buổi tối ", "", 12),
        ("sáng ", "", 0)]
NGAY = [("hôm nay", "2026-10-18"), ("hôm qua", "2026-10-17"), ("hom qua", "2026-10-17"),
        ("ngày 15/10", "2026-10-15"), ("today", "2026-10-18"), ("yesterday", "2026-10-17")]

t0 = time.process_time()
dem = {"doc": 0, "hoi": 0}
for i, (noi, d, c, b) in enumerate(itertools.product(NOI, DAU, CUOI, BUOI)):
    if not d[3] and not c[3]:
        continue                                  # "7-9": ca hai ve tran, khong phai khung gio (co the la line)
    ngay, iso = NGAY[i % len(NGAY)]
    cau = "oee line arma %s%s%s%s%s %s" % (b[0], d[0], noi, c[0], b[1], ngay)
    kq = khung(cau)
    check("[LOP] khong bao gio ra ca ngay: " + cau, kq[0] != "ca_ngay", kq)
    if kq[0] == "ca_ngay":
        continue
    dem[kq[0]] += 1
    chu_tran = noi.strip() in ("đến", "tới", "den", "to") and not (d[3] and c[3])
    if b[2] is not None and not chu_tran:
        # ro rang (dau noi ky hieu hoac ca hai ve co don vi, buoi khong mo ho) -> phai DOC, khong hoi lai tran lan
        check("[LOP] ro rang thi doc duoc: " + cau, kq[0] == "doc", kq)
    if kq[0] == "doc":
        if b[2] is None:
            check("[LOP] buoi mo ho phai hoi lai: " + cau, False, kq)
            continue
        mong = ("%02d:%02d" % (d[1] + b[2], d[2]), "%02d:%02d" % (c[1] + b[2], c[2]), iso)
        check("[LOP] doc dung khung + buoi + ngay: " + cau, kq[1:] == mong, (kq, mong))
check("[LOP] da so to hop doc duoc (khong hoi lai tran lan)", dem["doc"] > dem["hoi"], dem)
print("to hop: doc %d, hoi lai %d, %.1f s" % (dem["doc"], dem["hoi"], time.process_time() - t0))

# ---------------------------------------------------------------- 2. ca dac biet / am tinh
CA = [
    # cau, mong doi: ("doc", tu, den) | "hoi" | ("ca_ngay", key)
    ("oee line arma 7:30~9 hom nay", ("doc", "07:30", "09:00")),
    ("7h30 - 9 hom qua", ("doc", "07:30", "09:00")),
    ("7-9h hôm qua", ("doc", "07:00", "09:00")),
    ("7.00-9.00 hôm qua", ("doc", "07:00", "09:00")),
    ("7h-9h chiều hôm qua", ("doc", "19:00", "21:00")),
    ("7h-9h pm yesterday", ("doc", "19:00", "21:00")),
    ("12h-14h trưa hôm qua", ("doc", "12:00", "14:00")),
    ("1h-2h trưa hôm qua", ("doc", "13:00", "14:00")),
    ("chieu nay 7h-9h", ("doc", "19:00", "21:00")),
    ("저녁 7시~9시 어제", ("doc", "19:00", "21:00")),
    ("7pm-9pm tối hôm qua", ("doc", "19:00", "21:00")),
    ("13h-15h chiều hôm qua", ("doc", "13:00", "15:00")),
    # "toi" khong dau truoc khung = toi/minh; "toi da" khong phai buoi
    ("cho toi 7h-9h hom qua", ("doc", "07:00", "09:00")),
    ("7h-9h tối đa hôm qua", ("doc", "07:00", "09:00")),
    # hoi lai: buoi ngoai cum, buoi trai am/pm, dem, 12h toi, buoi + qua, ngay dd.mm, ve tran noi chu
    ("tối hôm qua 7h-9h", "hoi"),
    ("buổi chiều hôm qua từ 7h-9h", "hoi"),
    ("7am-9am chiều hôm qua", "hoi"),
    ("7h-9h đêm qua", "hoi"),
    ("10h-12h tối hôm qua", "hoi"),
    ("13h-15h sáng hôm qua", "hoi"),
    ("7h-9h toi qua", "hoi"),
    ("sáng 7h-9h tối hôm qua", "hoi"),
    ("7 den 9h hom qua", "hoi"),
    # khong phai khung gio -> giu ky cu
    ("line 7-9 hom qua", ("ca_ngay", "yesterday")),
    ("oee 0.85-0.90 hom qua", ("ca_ngay", "yesterday")),
    ("19.04-20.04 hom qua", ("ca_ngay", "yesterday")),            # dd.mm, khong phai gio (test_b65_8 M_KHONG)
    ("khoi luong 50-60g hom qua", ("ca_ngay", "yesterday")),
]
for cau, mong in CA:
    kq = khung(cau)
    if mong == "hoi":
        check("[CA] hoi lai: " + cau, kq == ("hoi",), kq)
    elif mong[0] == "doc":
        check("[CA] doc: " + cau, kq[0] == "doc" and kq[1:3] == mong[1:], kq)
    else:
        check("[CA] khong phai khung gio: " + cau, kq[0] == "ca_ngay" and kq[1] and kq[1]["key"] == mong[1], kq)

# ca bien: ky tu trang la (NBSP, ZWSP), hoa/thuong, moi bien the gach noi (viet bang escape — quy tac 8)
for cau, mong in [("7:30​~​9 hom nay", ("07:30", "09:00")), ("7:30\xa0-\xa09 hom nay", ("07:30", "09:00")),
                  ("7H-9H CHIỀU HÔM QUA", ("19:00", "21:00")), ("7-9H Hom Qua", ("07:00", "09:00")),
                  ("7‒9h hom qua", ("07:00", "09:00")), ("7―9h hom qua", ("07:00", "09:00")),
                  ("7−9h hom qua", ("07:00", "09:00")), ("7‐9h hom qua", ("07:00", "09:00")),
                  ("7:30～9 hom nay", ("07:30", "09:00"))]:
    kq = khung(cau)
    check("[BIEN] doc: %r" % cau, kq[0] == "doc" and kq[1:3] == mong, kq)

# ---------------------------------------------------------------- 3. ReDoS / cau dai
for cau in ["7-" * 5000 + "9h hom qua", "7:30 " * 4000 + "~9 hom nay", "chiều " * 4000 + "7h-9h",
            "7h-9h" + " tối" * 4000, "1" * 20000 + "h-9 hom qua"]:
    t1 = time.process_time()
    te.find(cau, HOM_NAY)
    te.hieu_thoi_gian(cau, HOM_NAY)
    dt_s = time.process_time() - t1
    check("[REDOS] < 2 s: %r..." % cau[:20], dt_s < 2, round(dt_s, 2))

# Mot dong in hai nhanh: test_run_all ca 17 can thay mau ket qua co ca nhanh hong (co so loi)
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
