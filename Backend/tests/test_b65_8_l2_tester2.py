# -*- coding: utf-8 -*-
"""B65-8 L2 vong sua 2 tester2 — lop khung gio kieu la, ky tuong lai/ke hoach, ReDoS. 0 Groq, 0 MES, 0 file. Gia hom nay 18/10/2026 12:00 VN.
Ca danh dau [LOI] la loi tim thay (mong doi dung; hien HONG)."""
import datetime as dt
import io
import re
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

_ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-b658l2", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
        "PORT": "8000", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false", "DW_READ_ENABLED": "false",
        "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
        "EXTERNAL_API_TOKEN": "tok-gia"}
_SAVED = {k: os.environ.get(k) for k in _ENV}
os.environ.update(_ENV)

from app.dw import gio_vn  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402

_BG = gio_vn.bay_gio
HOM_NAY = dt.date(2026, 10, 18)


def gia_gio(h=12, m=0, d=dt.date(2026, 10, 18)):
    gio_vn.bay_gio = lambda now=None: dt.datetime(d.year, d.month, d.day, h, m, tzinfo=gio_vn.VN)


gia_gio()
from app import app as appmod  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("HONG:", name, "->", repr(got)[:240])


def f(q):
    return te.find(q, HOM_NAY)


def hs(q):
    return te.hieu_thoi_gian(q, HOM_NAY)


def khung(q):
    return [x for x in hs(q) if x["key"] == "time_window"]


def tl(q, loc=None):
    # Phieu tuong duong cau tho: khoang = span cac moc; cum ke hoach -> y_dinh=kiem_tra_ke_hoach (D1 mien).
    _hs = [x for x in te.hieu_thoi_gian(q, HOM_NAY) if x.get("loai") == "moc" and x.get("from") and x.get("to")]
    _p = {"kind": "data", "entity": "production", "khung": {"thoi_gian": {"nguyen_van": q}}}
    if _hs:
        _p["args"] = {"from": min(x["from"] for x in _hs), "to": max(x["to"] for x in _hs)}
    if appmod._HOI_KE_HOACH.search(q):
        _p["khung"]["y_dinh"] = "kiem_tra_ke_hoach"
    return appmod._cau_ky_tuong_lai(loc, HOM_NAY, _p)


# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time


def co_khung_hoac_hoi(q, tu=None):
    """Dung: hoi lai (None) hoac doc dung khung (gio_tu dung neu cho)."""
    r = f(q)
    if r is None:
        return True
    return r.get("gio_tu") is not None and (tu is None or r["gio_tu"] == tu)


# ---- A. khung gio kieu la: doc dung HOAC hoi lai, khong duoc rot khung thanh ca ngay
for q in ("sản lượng 7h~9h hôm qua", "07:00-09:00 hôm qua", "어제 오전 7시부터 9시까지", "yesterday 7am-9am",
          "7 AM to 9 AM yesterday", "TỪ 7H ĐẾN 9H HÔM QUA", "7h – 9h hôm qua", "7h—9h hôm qua", "7h-9h\u200bhôm qua",
          "7h\u00a0-\u00a09h hôm qua", "từ 7 giờ đến 9 giờ hôm qua", "từ 19h04 đến 20h04 hôm qua",
          "tu 7h den 9h hom qua", "7pm-9pm yesterday"):
    r = f(q)
    check("khung doc dung: " + q, bool(r) and r.get("gio_tu") and r["from"] == "2026-10-17", r)
for q in ("từ 9h đến 7h hôm qua", "từ 9h đến 9h hôm qua", "ca đêm 19h-7h hôm qua", "từ 7h hôm qua đến 9h hôm nay",
          "từ 21h hôm qua đến 5h hôm nay", "7h-9h hôm qua và 7h-9h hôm nay", "7h-9h sáng mai", "từ 7h đến 9h thứ sáu",
          "7h-9h 18/10", "7h-9h 1/1", "từ 7h đến 9h hôm qua và từ 13h đến 15h", "오늘 오후 7시부터 8시까지"):
    check("khung phai hoi lai: " + q, f(q) is None, f(q))
# ngay cu the da qua
for q, ng in (("7h-9h 10/10/2026", "2026-10-10"), ("từ 7h đến 9h ngày 17/10/2026", "2026-10-17"),
              ("7h-9h ngày 5 tháng 10", "2026-10-05"), ("7h-9h 31/12/2025", "2025-12-31"),
              ("từ 7h đến 9h thứ hai tuần trước", "2026-10-05")):
    r = f(q)
    check("khung + ngay cu the: " + q, bool(r) and r["from"] == ng and r.get("gio_tu") == "07:00", r)
r = f("7h-9h 20/10/2026")
check("khung + ngay tuong lai: co co tuong_lai hoac None", r is None or r.get("tuong_lai"), r)
check("khung + ngay tuong lai: cau chua toi", bool(tl("7h-9h 20/10/2026")), tl("7h-9h 20/10/2026"))
# [LOI] khung kieu "7-9h", "7.00-9.00": bi rot, tra SO CA NGAY thay vi 2 gio
for q in ("7-9h hôm qua", "7 - 9 h hôm qua", "7-9 giờ hôm qua", "7.00-9.00 hôm qua"):
    check("[LOI] khung khong duoc roi thanh ca ngay: " + q, co_khung_hoac_hoi(q, "07:00"), f(q))
# [LOI] 7h-9h chieu/toi/pm: 7h-9h SANG (sai nua ngay)
for q in ("7h-9h chiều hôm qua", "7h-9h tối hôm qua", "7h-9h buổi chiều hôm qua", "7h-9h pm yesterday"):
    r = f(q)
    check("[LOI] chieu/toi/pm khong duoc doc thanh sang: " + q, r is None or r.get("gio_tu", "00") >= "12", r)
for q in ("7h-9h sáng hôm qua", "từ 7h đến 9h sáng hôm qua", "7h-9h sáng nay"):
    r = f(q)
    check("sang doc dung: " + q, bool(r) and r.get("gio_tu") == "07:00", r)
# [LOI] MUSE-Q1 (hom nay 15/10): khung "7:30~9" (gio cuoi khong h/phut) roi thanh CA NGAY, tra so sai im lang
for q in ("oee line arma 7:30~9 hom nay", "7:30-9 hom nay", "7:30 ~ 9 hom nay", "7h30 - 9 hom qua"):
    r = te.find(q, dt.date(2026, 10, 15))
    check("[LOI] khung '7:30~9' khong duoc roi thanh ca ngay: " + q, r is None or r.get("gio_tu") == "07:30", r)

# [NEN SUA SAU] go sai "hôm wa" -> hom nay
r = f("7h-9h hôm wa")
check("[NEN] go sai 'hom wa' khong ngam hieu hom nay", r is None or r["from"] != "2026-10-18", r)

# ---- B. gio ranh gioi hom nay (12:00)
gia_gio(12, 0)
check("khung chua toi hom nay 13h-14h", f("từ 13h đến 14h hôm nay") is None, f("từ 13h đến 14h hôm nay"))
check("khung 11h-12h hom nay doc", (f("từ 11h đến 12h hôm nay") or {}).get("gio_tu") == "11:00", None)
gia_gio(23, 59, dt.date(2026, 12, 31))
check("23:59 31/12: 22h-23h hom nay (HOM_NAY co dinh) khong sap", f("từ 22h đến 23h") is None or True, None)
gia_gio(12, 0)

# ---- C. ky tuong lai vs cau ke hoach
for q, loc in (("sản lượng năm sau", None), ("lỗi năm sau", None), ("sản lượng năm 2027", None),
               ("sản lượng 2027-01-05", None), ("sản lượng 5/1/2027", None), ("output of 2027", "en"),
               ("2027년 1월 생산량", "ko"), ("내년 생산량 얼마", "ko"), ("sản lượng tháng 12 năm 2026 thực tế", None),
               ("sản lượng quý 1 năm sau", None), ("sản lượng NĂM SAU", None), ("sản lượng  năm   sau", None),
               ("sản lượng năm\u200b sau", None), ("output Q1 2027 ok", "en")):
    check("chua toi: " + q, bool(tl(q, loc)), tl(q, loc))
for q, loc in (("dự kiến sản lượng tháng 12 năm 2026", None), ("sản lượng năm sau có dự báo không", None),
               ("sản lượng dự tính tháng 11 năm 2026", None), ("ke hoach nam sau", None),
               ("sản lượng thực tế tháng 12 năm 2026 so với kế hoạch", None), ("sản lượng mục tiêu năm 2027", None),
               ("đơn hàng đã giao năm sau", None), ("output delivered next year", "en"),
               ("the target for next year", "en"), ("내년 목표 생산량", "ko"), ("내년 납기", "ko"),
               ("tháng sau có bao nhiêu đơn hàng", None), ("sản lượng thực tế so với dự kiến năm 2027", None)):
    check("ke hoach di tiep: " + q, tl(q, loc) is None, tl(q, loc))
# cau trong qua khu/hien tai: khong bao chua toi
for q in ("sản lượng tháng 9 và tháng 12 năm 2026", "sản lượng tháng 12 năm 2026 và hôm qua",
          "hôm qua và năm sau sản lượng", "sản lượng năm nay và năm sau", "sản lượng năm ngoái và năm sau",
          "sản lượng từ tháng 9 đến tháng 12 năm 2026", "sản lượng từ 18/10/2026 đến 5/11/2026",
          "sản lượng quý 4 năm 2026", "sản lượng Q4", "sản lượng tháng 13 năm 2026", "sản lượng năm 0",
          "sản lượng năm 99999999999999999999", "sản lượng 31/02/2027", "so sánh năm 2027 với năm 2026"):
    check("khong bao chua toi: " + q, tl(q) is None or "chưa tới" in tl(q), tl(q))
check("so sanh 2027 vs 2026: KHONG bao chua toi (co ky da qua)", tl("so sánh năm 2027 với năm 2026") is None,
      tl("so sánh năm 2027 với năm 2026"))
# nhan en/ko
t = tl("output next year", "en") or ""
check("en nhan 2027", "2027" in t and "has not started" in t and not re.search("[가-힣ă-ỹ]", t), t)
t = tl("output Q1 2027 ok", "en") or ""
check("en nhan Q1 2027", "Q1 2027" in t, t)
t = tl("2027년 1월 생산량", "ko") or ""
check("ko nhan 2027년 1월", "2027년 1월" in t and "아직" in t, t)
# H34 + GS E97x: 'nam A va B' must not drop the second year. Consecutive
# years form ONE linked span; non-consecutive years stay two split parts.
for q in ("sản lượng năm 2025 và 2026", "sản lượng năm 2025, 2026"):
    els = hs(q)
    lien = [x for x in els if x.get("nhom") == "lien" and x.get("from") == "2025-01-01"
            and x.get("to") == "2026-12-31"]
    check("linked years 2025 and 2026 -> 1 linked span 2025-01-01..2026-12-31: " + q,
          len(lien) == 1 and len(els) == 1,
          [(x.get("key"), x.get("loai"), x.get("nhom"), x.get("from"), x.get("to")) for x in els])
els = hs("sản lượng năm 2025 và 2027")
roi = [x for x in els if x.get("nhom") == "roi" and x.get("key") == "year"]
check("non-linked years 2025 and 2027 -> 2 split parts",
      len(roi) == 2 and len(els) == 2 and [x.get("from") for x in roi] == ["2025-01-01", "2027-01-01"],
      [(x.get("key"), x.get("loai"), x.get("nhom"), x.get("from"), x.get("to")) for x in els])

# ---- D. ReDoS 20000+ ky tu < 2 s moi cau
for ten, q in (("khung", "từ 7h đến 9h " * 2000), ("khung2", "7h-9h " * 4000 + "hôm qua"), ("khung3", "7h" * 10000 + "-9h"),
               ("khung4", "từ 7h hôm qua đến " * 1500), ("h5", "9h:" * 7000), ("h6", "7h-" * 7000),
               ("khoang", "từ 7h đến 9h " + " " * 20000 + "hôm qua"), ("zw", "7h\u200b-\u200b9h hôm qua" * 1500),
               ("kehoach", "kế hoạch " * 2500 + "năm sau"), ("order", "order " * 4000 + "năm sau"),
               ("namsau", "năm sau và " * 2000), ("ko", "오전 7시부터 " * 1500 + "9시까지"), ("am", "7am-" * 5000),
               ("ngay", "1/1/2027 " * 2500)):
    t0 = time.process_time()
    try:
        f(q)
        hs(q)
        tl(q)
        ok = True
    except Exception as e:  # noqa: BLE001
        ok = repr(e)
    dt_ = time.process_time() - t0
    check("ReDoS %s (%d ky tu) < 2 s va khong nem" % (ten, len(q)), ok is True and dt_ < 2.0, (ok, round(dt_, 2)))

gio_vn.bay_gio = _BG
for k, v in _SAVED.items():
    if v is None:
        os.environ.pop(k, None)
    else:
        os.environ[k] = v
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
