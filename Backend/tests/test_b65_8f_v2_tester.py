# -*- coding: utf-8 -*-
"""B65-8f v2 — tester S3: QUYET S1 20/10 07:40 — cau co BUOI ma ket qua cuoi la CA NGAY/KY co moc = bo buoi im lang
-> phai HOI LAI. Cau khong buoi giu nhu coder. 0 Groq, 0 MES, 0 file. Gia hom nay 18/10/2026.
[LOI PHAI SUA 8f] = truoc 8f (aba9a07) la khung gio / hoi lai, nay ca ngay; [LOI PHAI SUA cu] = da ca ngay tu truoc, cung lop."""
import datetime as dt
import os
import sys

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
        return "WIN"
    if ks and all(x.get("loai") == "hoi_lai" for x in ks):
        return "ASK"
    return "CA %s" % ((r or {}).get("key"),)


BUOI = {"vi": ["sáng", "trưa", "chiều", "tối"], "en": ["morning", "afternoon", "evening"], "ko": ["오전", "오후", "저녁"]}
SO = ["7-9", "1-3", "8-10", "7:30-9"]
# don vi that + moc ROI (8f: 'tuan'/'ngay,' nay bo buoi -> ca ngay; 'phut'/'kg' da ca ngay tu truoc)
DUOI_8F = {"vi": ["tuần hôm qua", "ngày, hôm qua", "tháng hôm qua"], "en": [], "ko": ["월"]}
DUOI_CU = {"vi": ["phút hôm qua", "kg hôm qua"], "en": ["minutes yesterday", "kg yesterday"], "ko": ["분 어제", "시간 어제"]}

for nhan, BANG in (("[LOI PHAI SUA 8f]", DUOI_8F), ("[LOI PHAI SUA cu]", DUOI_CU)):
    for lang, ds in BANG.items():
        for b in BUOI[lang]:
            for s in SO:
                for d in ds:
                    for q in ("%s %s %s" % (b, s, d), "%s %s %s" % (s, b, d)):
                        c = cls(q)
                        check("%s co buoi khong duoc ra ca ngay/ky im lang (WIN dung hoac ASK): %r" % (nhan, q),
                              c in ("WIN", "ASK") or c == "CA None", c)

ghi_nhan = []


def ghi(name, cond, got=None):
    """QUYET S1 20/10 11:30: lop thap phan ha xuong NEN SUA SAU (B65-8g) -> GHI NHAN, khong lam file do."""
    if not cond:
        ghi_nhan.append(name)


# v4 (S3 20/10): dai so do THAP PHAN + buoi + moc — cung lop "buoi + don vi do + moc -> hoi lai" cua vong 4
SO_TP = ["0.5-1.5", "2.5-3", "0.25-8", "1-2.5", "7,5-9", "0.85-0.90"]
DUOI_TP = {"vi": ["kg hôm qua", "mm hôm qua", "độ hôm qua", "% hôm qua"], "en": ["kg yesterday", "mm yesterday"],
           "ko": ["kg 어제", "mm 어제"]}
for lang, ds in DUOI_TP.items():
    for b in BUOI[lang]:
        for s in SO_TP:
            for d in ds:
                for q in ("%s %s %s" % (b, s, d), "%s %s %s" % (s, b, d)):
                    c = cls(q)
                    ghi("[nen sua sau B65-8g thap phan] co buoi khong duoc ra ca ngay/ky im lang: %r" % q,
                        c in ("WIN", "ASK") or c == "CA None", c)

# doi chung: khong buoi -> giu nhu coder (ca ngay hop le); co buoi + moc mo dau -> giu khung / hoi lai
for q in ("7-9 phút hôm qua", "lỗi 7-9 mm hôm qua", "7-9 kg yesterday"):
    check("khong buoi giu ca ngay: %r" % q, cls(q).startswith("CA") and cls(q) != "CA None", cls(q))
for q, ex in (("sáng 7-9 ngày hôm qua", "WIN"), ("chiều 1-3 ngày 15/10", "WIN"), ("sáng 7-9 tuần trước", "ASK")):
    check("buoi + moc mo dau: %r" % q, cls(q) == ex, cls(q))

if ghi_nhan:
    print("GHI NHAN %d ca nen sua sau (B65-8g, thap phan; khong tinh loi) — vd %s" % (len(ghi_nhan), ghi_nhan[0][-60:]))
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
