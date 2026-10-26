# -*- coding: utf-8 -*-
"""B65-8 luot 2 tester — "nay" dung rieng, khung gio, ky tuong lai. 0 Groq, 0 MES, 0 file. Gia hom nay 18/10/2026 12:00 VN.
Ca danh dau [LOI] la loi tim thay (mong doi dung; hien HONG)."""
import datetime as dt
import io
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
    return appmod._cau_ky_tuong_lai(q, loc)


# ---------------------------------------------------------------- 1. "nay"
for q in ("sản lượng nay thế nào", "nay sản lượng bao nhiêu", "sản lượng TMS nay", "sản lượng DJVN1 nay có lỗi không",
          "sản lượng TMS​nay​thế nào", "sản lượng TMS nay?", "sản lượng TMS, nay thế nào"):
    r = f(q)
    check("nay=hom nay: " + q, bool(r) and r["from"] == r["to"] == "2026-10-18", r)
for q in ("dạo này sản lượng", "nay mai sản lượng", "lỗi từ nay", "sản lượng đến nay", "sản lượng tới nay",
          "trước nay lỗi", "xưa nay lỗi", "lâu nay lỗi", "mấy nay lỗi gì", "bấy nay lỗi gì", "ngày nay sản lượng",
          "sản lượng tính đến nay", "san luong TMS nay the nao", "may nay loi gi", "dao nay san luong",
          "nay mai sản lượng", "từ  nay", "từ​nay"):
    r = f(q)
    check("nay KHONG phai hom nay: " + q, r is None, r)
r = f("hiện nay sản lượng")
check("hien nay khong thanh ngay", not r or r["key"] != "today", r)
r = f("sản lượng bây giờ")
check("bay gio = now khong phai moc ngay > 1", not r or r["from"] == r["to"], r)
r = f("sản lượng hôm nay và nay")
check("hom nay + nay: khong hoi lai", r and r["from"] == "2026-10-18", r)
# "nay" trong ten rieng / tu ghep
for q in ("sản lượng Nayoung nhà máy", "sản lượng line nay1", "sản lượng model Nayax"):
    r = f(q)
    check("nay trong ten ghep khong bat: " + q, r is None, r)
# ReDoS
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time
t0 = time.process_time()
f("sản lượng " + "nay " * 5000)
f("ế" * 20000 + " nay")
f("từ " * 7000 + "nay")
check("ReDoS nay < 1 s", time.process_time() - t0 < 1.0, time.process_time() - t0)

# ---------------------------------------------------------------- 2. khung gio
r = f("sản lượng 7h-9h hôm qua")
check("khung 7h-9h hom qua", r and r["gio_tu"] == "07:00" and r["gio_den"] == "09:00" and r["from"] == "2026-10-17", r)
r = f("sản lượng ca ngày 7h-19h hôm qua")
check("ca ngay 7h-19h", r and r["gio_tu"] == "07:00" and r["gio_den"] == "19:00", r)
r = f("từ 0h đến 24h hôm qua")
check("24h cuoi hop le", r and r["gio_den"] == "24:00", r)
r = f("từ 7h30 đến 8h hôm nay")
check("7h30-8h", r and (r["gio_tu"], r["gio_den"]) == ("07:30", "08:00"), r)
r = f("yesterday 7:00-9:00")
check("en yesterday 7:00-9:00", r and r["from"] == "2026-10-17" and r["gio_tu"] == "07:00", r)
r = f("어제 7시-9시")
check("ko 어제 7시-9시", r and r["from"] == "2026-10-17" and r["gio_tu"] == "07:00", r)
for q in ("sản lượng 22h-2h", "từ 22h đến 2h hôm qua", "từ 7h đến 7h", "từ 25h đến 26h", "từ 8h đến 25h",
          "từ 24h30 đến 25h", "từ 19:75 đến 20:00", "from 13pm to 14pm", "từ 7h đến 8h và 9h đến 10h hôm qua",
          "7h-9h tháng 9", "7h-9h hôm qua và hôm nay", "7h-9h tuần trước", "từ 19h đến 20h hôm nay"):
    check("khung phai hoi lai: " + q, f(q) is None, f(q))
for q in ("model 7h sản lượng", "line 12h sản lượng", "sản lượng lúc 7h", "7h sáng sản lượng", "model A7-9h",
          "sản lượng 7 9", "sản lượng 20 19"):
    check("gio le/ma khong thanh khung: " + q, not khung(q), khung(q))
# [LOI] ngay theo sau bi doc thanh phut
for q, ng in (("sản lượng 7h-9h 10/10", "2026-10-10"), ("sản lượng 7h-9h 10-10", "2026-10-10"),
              ("sản lượng từ 7h đến 9h 31/12/2025", "2025-12-31"), ("sản lượng 7h-9h 10 máy", "2026-10-18")):
    k = khung(q)
    check("[LOI] khung khong nuot ngay lam phut: " + q, bool(k) and k[0].get("gio_den") == "09:00", k)
# [LOI] tu chi ngay chua doc duoc -> khung gan nham hom nay
for q in ("sản lượng 7h-9h ngày mai", "sản lượng 7h-9h thứ hai", "sản lượng 7h-9h ngày kia"):
    r = f(q)
    check("[LOI] khung + ngay chua doc khong duoc ngam hieu hom nay: " + q, r is None, r)
# [LOI] "tu 7h hom qua den 9h" bo gio, tra ca ngay
r = f("sản lượng từ 7h hôm qua đến 9h")
check("[LOI] tu 7h hom qua den 9h: khong tra ca ngay", r is None or r.get("gio_tu") == "07:00", r)
# gio tuong lai trong hom nay
gia_gio(12, 0)
check("khung chua toi 19h hom nay -> hoi lai", f("từ 19h đến 20h") is None, f("từ 19h đến 20h"))
check("khung da qua 7h-9h hom nay -> doc", (f("từ 7h đến 9h") or {}).get("gio_tu") == "07:00", f("từ 7h đến 9h"))
gia_gio(0, 5, dt.date(2026, 10, 18))
check("00:05 VN: 7h-9h hom nay chua toi", f("từ 7h đến 9h") is None, f("từ 7h đến 9h"))
check("00:05 VN: 0h-0h30 doc duoc", (f("từ 0h đến 0h04") or {}).get("gio_tu") == "00:00", f("từ 0h đến 0h04"))
gia_gio(12, 0)

# ---------------------------------------------------------------- 3. ky tuong lai (cau co dinh)
for q in ("sản lượng tháng 12 năm 2026", "sản lượng năm sau", "sản lượng quý 1 năm 2027", "sản lượng 01/01/2027",
          "sản lượng 31/12/2026", "tồn kho tháng 12 năm 2026", "Q1 2027 output", "output in december 2026"):
    check("chua toi: " + q, bool(tl(q)), tl(q))
for q, loc in (("output next year", "en"), ("내년 생산량", "ko"), ("2027년 생산량", None), ("sản lượng năm sau", "vi")):
    t = tl(q, loc)
    check("chua toi da ngu: " + q, bool(t), t)
check("en tra loi tieng Anh", "has not started" in (tl("output next year", "en") or ""), tl("output next year", "en"))
check("ko tra loi tieng Han", "아직" in (tl("내년 생산량") or ""), tl("내년 생산량"))
for q in ("sản lượng tháng này", "sản lượng năm nay", "this year output", "output this month", "sản lượng quý 4 năm nay",
          "sản lượng tháng 10", "sản lượng tháng 12", "sản lượng 18/10/2026", "sản lượng hôm nay", "sản lượng nay",
          "sản lượng từ tháng 10 đến tháng 12 năm 2026", "sản lượng 2026", "sản lượng 18/10/2026 đến 31/12/2026",
          "sản lượng hôm qua", "", "   ", "sản lượng"):
    check("KHONG bao chua toi: " + q, tl(q) is None, tl(q))
for q in ("kế hoạch tháng 12 năm 2026 là bao nhiêu", "ke hoach thang 1 nam 2027", "năm sau kế hoạch",
          "production plan for next year", "2027년 계획", "năm 2027 có kế hoạch gì không"):
    check("ke hoach di tiep: " + q, tl(q) is None, tl(q))
# [LOI] cau tuong lai hop le khac ngoai "ke hoach"
for q, loc in (("dự kiến sản lượng năm 2027", None), ("dự báo sản lượng năm sau", None),
               ("forecast output next year", "en"), ("mục tiêu sản lượng năm sau", None),
               ("đơn hàng giao tháng 1 năm 2027", None), ("PO due in January 2027", "en"),
               ("lịch giao hàng tháng 1 năm 2027", None), ("production schedule for next year", "en"),
               ("hạn giao hàng năm sau", None)):
    check("[LOI] cau huong ve tuong lai khong bi chan: " + q, tl(q, loc) is None, tl(q, loc))
# [LOI] nhieu ky: ky dau chua toi chan ca cau co ky da qua
check("[LOI] 'nam sau va nam nay' khong chan ca cau", tl("sản lượng năm sau và năm nay") is None,
      tl("sản lượng năm sau và năm nay"))
# muoi gio VN quanh 00:00 31/12 -> 01/01
gia_gio(23, 59, dt.date(2026, 12, 31))
check("31/12 23:59: hom nay 31/12 khong chua toi", tl("sản lượng 31/12/2026") is None, tl("sản lượng 31/12/2026"))
check("31/12 23:59: 01/01/2027 chua toi", bool(tl("sản lượng 01/01/2027")), tl("sản lượng 01/01/2027"))
check("31/12 23:59: nam nay khong chua toi", tl("sản lượng năm nay") is None, tl("sản lượng năm nay"))
check("31/12 23:59: nam sau chua toi", bool(tl("sản lượng năm sau")), tl("sản lượng năm sau"))
gia_gio(0, 1, dt.date(2027, 1, 1))
check("01/01 00:01: nam 2027 khong chua toi", tl("sản lượng năm 2027") is None, tl("sản lượng năm 2027"))
check("01/01 00:01: nam nay khong chua toi", tl("sản lượng năm nay") is None, tl("sản lượng năm nay"))
check("01/01 00:01: nam 2028 chua toi", bool(tl("sản lượng năm 2028")), tl("sản lượng năm 2028"))
gia_gio(12, 0)
# nhieu loi doc
check("doc loi -> None (khong nem)", tl(None) is None and tl(12345) is None, (tl(None),))
check("20000 ky tu < 1 s", (lambda t0: (tl("sản lượng " + "năm sau " * 2500), time.process_time() - t0)[1] < 1.0)(time.process_time()), None)

gio_vn.bay_gio = _BG
for k, v in _SAVED.items():
    if v is None:
        os.environ.pop(k, None)
    else:
        os.environ[k] = v
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
