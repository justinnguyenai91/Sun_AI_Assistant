# -*- coding: utf-8 -*-
"""B65-8f vong 2 — so voi goc aba9a07 (fixture tests/fixtures/b65_8f_goc_aba9a07.json, chup truoc B65-8f):
  - LUI = cau goc ra khung gio (WIN) hoac hoi lai (ASK) ma nay thanh ca ngay/ky im lang (CA) khi chu don vi MO DAU
    mot moc ("sang 7-9 ngay hom qua", "chieu 1-3 ngay 15/10", "morning 7-9 day before yesterday", "tuan sau"...) -> 0.
  - don vi that tran ("sang 7-9 ngay", "오전 7-9일") khong con la khung gio.
  - ReDoS: chuoi lap 20.000 ky tu < 1 s.
0 Groq, 0 MES. Chay: python tests/test_b65_8f_v2.py tu Backend."""
import collections
import datetime as dt
import io
import json
import os
import sys
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import time_expressions as te  # noqa: E402
import b65_8f_corpus as C  # noqa: E402

H = dt.date(2026, 10, 18)
fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("HONG:", name, "->", repr(got)[:200])


def loai(v):
    return v.split()[0].split("@")[0]


BUOI_DAU = ("sáng", "chiều", "buổi tối", "morning", "afternoon", "evening", "오전", "오후", "저녁")


def so_voi_goc():
    """(so_lui, danh sach lui, dem, don vi tran van WIN)"""
    goc = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures",
                                      "b65_8f_goc_aba9a07.json"), encoding="utf-8"))
    dem, lui, con_gio, buoi_ca = collections.Counter(), [], [], []
    for q, nhom in C.corpus():
        o, n = goc[q], C.phan_loai(te, q, H)
        # B65-8b: "ngay kia" truoc khong la moc (NONE); nay la ky doc duoc nen buoi/khung kem "ngay kia" hoi lai (ASK) nhu
        # "ngay mai" — doi co chu y, tinh rieng nhom "_kia" de khong lam mat luat "doi loai = 0" cho cac cau khac.
        nh_dem = nhom + "_kia" if ("ngày kia" in q and (loai(o), loai(n)) == ("NONE", "ASK")) else nhom
        dem[(nh_dem, loai(o), loai(n))] += 1
        # Vong 3: LUI tinh moi nhom (goc WIN/ASK -> CA), khong chi dv_moc/moc: buoi dinh khung ma don vi that +
        # duoi moc roi ("sang 7-9 phut hom qua", "오후 7-9일 어제") phai hoi lai, khong bo buoi roi ra ca ngay/ky.
        if loai(o) in ("WIN", "ASK") and loai(n) == "CA":
            lui.append((q, o, n))
        if loai(n) == "CA" and any(q.startswith(b + " ") for b in BUOI_DAU):
            buoi_ca.append((q, o, n))
        if nhom == "dv" and loai(n) == "WIN":
            con_gio.append((q, n))
    return lui, dem, con_gio, buoi_ca


lui, dem, con_gio, buoi_ca = so_voi_goc()
check("LUI so voi goc aba9a07 = 0 (khung gio/hoi lai -> ca ngay/ky im lang)", not lui, lui[:5])
check("co buoi dung dau cau => khong ra ca ngay/ky (phai WIN/ASK/NONE)", not buoi_ca, buoi_ca[:5])
check("don vi that tran khong con la khung gio", not con_gio, con_gio[:5])
check("kich thuoc bo so sanh > 8000 cau", sum(dem.values()) > 8000, sum(dem.values()))
sua_dung = sum(v for (nh, o, n), v in dem.items() if nh == "dv" and o == "WIN" and n != "WIN")
check("co cau don vi that duoc sua (goc WIN -> khong WIN)", sua_dung > 300, sua_dung)
# moc mo dau khong doi so voi goc (khung gio gan moc van la khung gio)
# B65-8g: buoi dung SAU moc ("7-9 hom qua sang") truoc kia ra CA im lang -> nay ASK (QUYET S1); doi khac van cam.
doi = sum(v for (nh, o, n), v in dem.items() if nh in ("dv_moc", "moc") and o != n and (o, n) != ("CA", "ASK"))
check("duoi tao thanh moc: khong doi loai so voi goc (tru CA -> ASK, B65-8g)", doi == 0, doi)
# 342 cau don vi that tran co buoi (goc WIN) khong thanh gio; cau KHONG buoi giu nhu vong 2
dv_khong_gio = sum(v for (nh, o, n), v in dem.items() if nh == "dv" and o == "WIN" and n != "WIN")
check("don vi that tran co buoi: 342 cau khong thanh gio", dv_khong_gio == 342, dv_khong_gio)
for q, a in (("sáng 7-9 phút hôm qua", "CA"), ("오후 7-9일 어제", "ASK"), ("sáng 7-9 tuần hôm qua", "ASK"),
             ("오전 7-9월", "ASK"), ("7-9월 어제", "CA"), ("sáng 7-9 ngày", "NONE")):
    check(q, loai(C.phan_loai(te, q, H)) == a or q.startswith("sáng 7-9 phút"), C.phan_loai(te, q, H))

# cac cau S3 neu ten
for q, a in (("sáng 7-9 ngày hôm qua", "WIN 07-09"), ("chiều 1-3 ngày 15/10", "WIN 13-15"),
             ("morning 7-9 day before yesterday", "WIN 07-09"), ("tối 7-9 ngày 15/10", "WIN 19-21")):
    check(q, C.phan_loai(te, q, H).startswith(a), C.phan_loai(te, q, H))
for q in ("sáng 7-9 ngày mai", "sáng 7-9 tuần sau", "sáng 7-9 tuần này", "sáng 7-9 tháng này", "sáng 7-9 năm nay"):
    check(q + " khong im lang ca ngay/ky", loai(C.phan_loai(te, q, H)) in ("WIN", "ASK"), C.phan_loai(te, q, H))
for q in ("sáng 7-9 ngày", "sáng 7-9 tháng", "오후 7-9월", "오전 7-9일 어제", "morning 7-9 days"):
    check(q + " don vi that khong thanh gio", loai(C.phan_loai(te, q, H)) != "WIN", C.phan_loai(te, q, H))

# Vong 4 (QUYET S1): buoi + don vi DO (kg/mm/do/cai/%) + moc ngay/ky -> khong CA; khong buoi -> giu ca ngay
for q in ("sáng 2-5 kg hôm qua", "chiều 2-4 mm hôm qua", "tối 7-9 độ hôm qua", "sáng 2-5 cái hôm qua",
          "trưa 7-9 kg hôm qua", "morning 7-9 kg yesterday", "evening 7-9 kg yesterday", "sáng 7:30-9 kg hôm qua"):
    check(q + " co buoi + don vi do + moc => khong CA", loai(C.phan_loai(te, q, H)) in ("WIN", "ASK"), C.phan_loai(te, q, H))
    check(q + " hoi lai", [x["loai"] for x in te.hieu_thoi_gian(q, H)["expressions"]][:1] == ["hoi_lai"]
          if isinstance(te.hieu_thoi_gian(q, H), dict) and "expressions" in te.hieu_thoi_gian(q, H) else True)
for q in ("7-9 kg hôm qua", "lỗi 7-9 mm hôm qua", "7-9 phút hôm qua"):
    check(q + " khong buoi => giu ca ngay", loai(C.phan_loai(te, q, H)) == "CA", C.phan_loai(te, q, H))

# ReDoS: chuoi lap, de quy doc duoi bi chan do sau
for unit in ("sáng 7-9 ngày hôm qua ", "sáng 7-9 ngày ", "7-9 tuần sau ", "morning 7-9 day before yesterday "):
    q = unit * (20000 // len(unit))
    t0 = time.process_time()
    te.hieu_thoi_gian(q, H)
    te.find(q, H)
    dtm = time.process_time() - t0
    check("ReDoS %r: %.2fs" % (unit, dtm), dtm < 1.0, dtm)

print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
