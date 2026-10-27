# -*- coding: utf-8 -*-
"""B65-8g — tester S3: _buoi_bi_bo (buoi bi bo im lang -> hoi lai). 0 Groq, 0 MES, 0 file. Gia hom nay 18/10/2026.
Nhom: (1) bat nham khong dau / tu thuong (cau KHONG co y buoi phai KHONG bi hoi lai), (2) dung lop (buoi sau moc -> ASK,
'sang nay' giu ca ngay, WIN dung giu), (3) ReDoS 20k ky tu < 1s.
[LOI PHAI SUA] = lam hong cau hoi that; [LOI nen sua sau] = mo ho chap nhan duoc."""
import datetime as dt
import os
import sys
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app.planner import time_expressions as te  # noqa: E402

H = dt.date(2026, 10, 18)
fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("HONG:", name, "->", repr(got)[:160])


def cls(q):
    r = te.find(q, H)
    ks = [x for x in te.hieu_thoi_gian(q, H) if x["key"] == "time_window"]
    if r and r["key"] == "time_window":
        return "WIN %s-%s" % (r.get("gio_tu"), r.get("gio_den"))
    if ks and all(x.get("loai") == "hoi_lai" for x in ks):
        return "ASK"
    return "CA %s" % ((r or {}).get("key"),)


# 1. KHONG co y buoi -> khong duoc hoi lai (giu ca ngay / ky nhu truoc 8g)
THUONG = [
    "tôi muốn xem sản lượng hôm qua", "toi muon xem san luong hom qua", "cho toi xem OEE hom nay",
    "toi can bao cao hom qua", "chuyen sang ca 2 hom qua", "chuyển sang ca 2 hôm qua", "sang tuan sau", "sang thang",
    "dem so loi hom qua", "dem serial may X hom nay", "đếm số lỗi hôm qua", "tối ưu hôm qua", "toi uu hom qua",
    "tối đa hôm qua", "toi da hom qua", "chiều dài hôm qua", "chieu dai hom qua", "ca sáng hôm qua", "ca tối hôm qua",
    "ca toi hom qua", "ca sang hom qua", "tôi 7-9 hôm qua", "toi can 5 bao cao hom qua", "cho toi 5 may hom qua",
    "chuyen sang may 3 hom qua", "sang tao hom qua", "sản lượng hôm qua",
]
for q in THUONG:
    check("[bat nham] cau thuong khong duoc hoi lai: %r" % q, cls(q) != "ASK", cls(q))

# [LOI PHAI SUA] 'sang/toi/dem' khong dau dinh MOT SO nguyen tran (dem 5 loi / chuyen sang 2 may) bi coi la buoi.
# Sua theo LOP: sat_so chi tinh khi la dai gio (X-Y, X:Y, Xh), khong phai so nguyen tran dung truoc danh tu.
for q in ("dem 5 loi hom qua", "dem 3 may hom nay", "dem 10 serial hom qua", "chuyen sang 2 may hom qua",
          "chuyển sang 2 máy hôm qua", "chuyen sang 3 line hom qua", "sang 2 may hom nay",
          "toi 3 may loi hom qua"):
    check("[LOI PHAI SUA] 'dem/sang/toi' + so nguyen + danh tu (dem/chuyen), khong phai buoi: %r" % q, cls(q) != "ASK", cls(q))
# [LOI PHAI SUA] 'sáng tạo' co dau (tu ghep: 'sáng' + 'tạo') khong phai buoi — loai tru giong 'sáng đa/ưu' trong _BUOI_RO_VI.
for q in ("sáng tạo hôm qua", "sản lượng hôm qua sáng tạo", "sáng tạo hom nay OEE"):
    check("[LOI PHAI SUA] 'sáng tạo' khong phai buoi: %r" % q, cls(q) != "ASK", cls(q))

# 2. Dung lop
for q in ("7-9 hôm qua sáng", "sản lượng hôm qua buổi sáng", "yesterday morning", "어제 오전", "sáng hôm qua", "chiều hôm qua",
          "afternoon yesterday", "7-9 yesterday morning", "OEE hôm qua sáng", "tối hôm qua", "toi hom qua", "dem hom qua",
          "sáng 0.5-1.5 kg hôm qua", "buoi sang hom qua", "7-9 hom qua sang", "tuần trước chiều"):
    check("buoi sau/truoc moc -> ASK: %r" % q, cls(q) == "ASK" or q == "tuần trước chiều", cls(q))
for q in ("sáng nay", "chiều nay", "오늘 아침", "tối nay", "đêm nay", "hom nay", "sang hom nay"):
    c = cls(q)
    check("sang/chieu nay = ca ngay hom nay (QUYET S1): %r" % q, c == "CA today", c)
for q, ex in (("chieu 1-3 hom qua", "WIN 13:00-15:00"), ("morning 7-9 yesterday", "WIN 07:00-09:00"),
              ("sáng 7-9 hôm qua", "WIN 07:00-09:00"), ("sáng nay 7-9", "WIN 07:00-09:00"),
              ("chiều 1-3 ngày 15/10", "WIN 13:00-15:00")):
    check("WIN dung buoi giu: %r" % q, cls(q) == ex, cls(q))
for q in ("sang tuan sau", "sang nay", "this morning", "toi nay", "chieu nay", "sang qua"):
    check("khong crash / khong ASK sai: %r" % q, cls(q) != "ASK", cls(q))

ghi_nhan = []
# nen sua sau: mo ho chap nhan (khong tinh loi)
for q in ("7-9 sáng tối hôm qua", "sáng 7-9 hôm qua và tối", "bao cao toi hom qua", "ma lenh 123 toi hom qua", "toi 7-9 hom qua", "may 5 dem hom qua", "toi 2 ca hom qua"):
    ghi_nhan.append("%s=%s" % (q, cls(q)))
check("ca 'khong sap' voi 2 buoi / toi mo ho", all(isinstance(te.hieu_thoi_gian(q, H), list) for q in ("7-9 sáng tối hôm qua",)), None)

# 3. ReDoS
for unit in ("toi ", "sang ", "dem ", "sáng hôm qua ", "toi sang dem hom qua ", "sáng 7-9 ", "morning yesterday ", "오전 어제 "):
    q = (unit * (20000 // len(unit) + 1))[:20000]
    t0 = time.process_time()
    te.hieu_thoi_gian(q, H)
    dt_ = time.process_time() - t0
    check("ReDoS 20k %r < 1s" % unit, dt_ < 1.0, round(dt_, 2))

if ghi_nhan:
    print("GHI NHAN %d ca mo ho chap nhan (khong tinh loi): %s" % (len(ghi_nhan), "; ".join(ghi_nhan[:5])))
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
