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


def _phieu(phrase, frm, to, tool="san_luong", y_dinh=None):
    """The tool_plan a ticket converts to (E158): the period phrase lives in
    khung.thoi_gian.nguyen_van, the resolved range in args.from/to. Ranges
    below are hand-written from the question wording (and, where the suite's
    own time parser resolves the phrase, from te.find)."""
    khung = {"thoi_gian": {"nguyen_van": phrase}}
    if y_dinh:
        khung["y_dinh"] = y_dinh
    return {"kind": "data", "tool": tool, "args": {"from": frm, "to": to}, "khung": khung}


def tl(plan, loc=None):
    # E158: _cau_ky_tuong_lai reads only the ticket (tool_plan); the raw
    # question is never read, so there is no text argument any more. "Today"
    # comes from the pinned clock (gia_gio) when today is None.
    return appmod._cau_ky_tuong_lai(loc, None, plan)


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

# ---------------------------------------------------------------- 3. ky tuong lai (phieu mang ky)
# E158: each case below is the ticket a correct selector would emit for the
# question (period phrase + resolved range); the sentence is the same one
# the user used to see. (question, phrase, from, to, tool, locale)
_TUONG_LAI = [
    ("sản lượng tháng 12 năm 2026", "tháng 12 năm 2026", "2026-12-01", "2026-12-31", "san_luong", "vi"),
    ("sản lượng năm sau", "năm sau", "2027-01-01", "2027-12-31", "san_luong", "vi"),
    ("sản lượng quý 1 năm 2027", "quý 1 năm 2027", "2027-01-01", "2027-03-31", "san_luong", "vi"),
    ("sản lượng 01/01/2027", "01/01/2027", "2027-01-01", "2027-01-01", "san_luong", "vi"),
    ("sản lượng 31/12/2026", "31/12/2026", "2026-12-31", "2026-12-31", "san_luong", "vi"),
    ("tồn kho tháng 12 năm 2026", "tháng 12 năm 2026", "2026-12-01", "2026-12-31", "ton_kho", "vi"),
    ("Q1 2027 output", "Q1 2027", "2027-01-01", "2027-03-31", "san_luong", "en"),
    ("output in december 2026", "december 2026", "2026-12-01", "2026-12-31", "san_luong", "en"),
    ("output next year", "next year", "2027-01-01", "2027-12-31", "san_luong", "en"),
    ("내년 생산량", "내년", "2027-01-01", "2027-12-31", "san_luong", "ko"),
    ("2027년 생산량", "2027년", "2027-01-01", "2027-12-31", "san_luong", None),
    ("sản lượng năm sau", "năm sau", "2027-01-01", "2027-12-31", "san_luong", "vi"),
]
for q, phrase, frm, to, tool, loc in _TUONG_LAI:
    check("chua toi: " + q, bool(tl(_phieu(phrase, frm, to, tool), loc)), tl(_phieu(phrase, frm, to, tool), loc))
check("en tra loi tieng Anh",
      "has not started" in (tl(_phieu("next year", "2027-01-01", "2027-12-31"), "en") or ""),
      tl(_phieu("next year", "2027-01-01", "2027-12-31"), "en"))
check("ko tra loi tieng Han", "아직" in (tl(_phieu("내년", "2027-01-01", "2027-12-31"), "ko") or ""),
      tl(_phieu("내년", "2027-01-01", "2027-12-31"), "ko"))
# Periods that are not wholly in the future (bare "thang 12" = the most
# recent December, 2025-12, per the suite's own time parser).
_KHONG_TUONG_LAI = [
    ("sản lượng tháng này", "tháng này", "2026-10-01", "2026-10-31"),
    ("sản lượng năm nay", "năm nay", "2026-01-01", "2026-12-31"),
    ("this year output", "this year", "2026-01-01", "2026-12-31"),
    ("output this month", "this month", "2026-10-01", "2026-10-31"),
    ("sản lượng quý 4 năm nay", "quý 4 năm nay", "2026-10-01", "2026-12-31"),
    ("sản lượng tháng 10", "tháng 10", "2026-10-01", "2026-10-31"),
    ("sản lượng tháng 12", "tháng 12", "2025-12-01", "2025-12-31"),
    ("sản lượng 18/10/2026", "18/10/2026", "2026-10-18", "2026-10-18"),
    ("sản lượng hôm nay", "hôm nay", "2026-10-18", "2026-10-18"),
    ("sản lượng nay", "nay", "2026-10-18", "2026-10-18"),
    ("sản lượng từ tháng 10 đến tháng 12 năm 2026", "từ tháng 10 đến tháng 12 năm 2026", "2026-10-01", "2026-12-31"),
    ("sản lượng 2026", "2026", "2026-01-01", "2026-12-31"),
    ("sản lượng 18/10/2026 đến 31/12/2026", "18/10/2026 đến 31/12/2026", "2026-10-18", "2026-12-31"),
    ("sản lượng hôm qua", "hôm qua", "2026-10-17", "2026-10-17"),
]
for q, phrase, frm, to in _KHONG_TUONG_LAI:
    check("KHONG bao chua toi: " + q, tl(_phieu(phrase, frm, to)) is None, tl(_phieu(phrase, frm, to)))
# No ticket at all -> no future-period verdict (E158).
for q in ("", "   ", "sản lượng"):
    check("KHONG bao chua toi (khong phieu): " + repr(q), tl(None) is None, tl(None))
# Plan questions go on: their ticket names the plan tool (lich_san_xuat).
_KE_HOACH = [
    ("kế hoạch tháng 12 năm 2026 là bao nhiêu", "tháng 12 năm 2026", "2026-12-01", "2026-12-31"),
    ("ke hoach thang 1 nam 2027", "tháng 1 năm 2027", "2027-01-01", "2027-01-31"),
    ("năm sau kế hoạch", "năm sau", "2027-01-01", "2027-12-31"),
    ("production plan for next year", "next year", "2027-01-01", "2027-12-31"),
    ("2027년 계획", "2027년", "2027-01-01", "2027-12-31"),
    ("năm 2027 có kế hoạch gì không", "năm 2027", "2027-01-01", "2027-12-31"),
]
for q, phrase, frm, to in _KE_HOACH:
    check("ke hoach di tiep: " + q, tl(_phieu(phrase, frm, to, "lich_san_xuat")) is None,
          tl(_phieu(phrase, frm, to, "lich_san_xuat")))
# E182 V2: each future-oriented question is modelled by the ticket the
# correct selector would emit for it (tool + y_dinh from tools.yaml).
# The first three (du kien / du bao / forecast) have no tool describing
# them (no forecast tool in tools.yaml) -> plain san_luong ticket, blocked
# like any future period (S2 accepted in V1). The other six name the tool
# whose contract describes the question, so they are NOT blocked:
# - muc tieu san luong: san_luong ("how the production plan ... stands")
#   + y_dinh kiem_tra_ke_hoach (plan-cluster noun, cf. _HOI_KE_HOACH).
# - don hang giao / lich giao hang / han giao hang: nhu_cau ("when it is
#   due to ship", "expected delivery plan") + y_dinh kiem_tra_ke_hoach.
# - PO due: hang_dang_ve ("which purchase orders are still on the way,
#   or when they arrive") — the tool alone exempts (app.py:3112).
# - production schedule: lich_san_xuat ("which orders run on a line and
#   when they start or finish") — the tool alone exempts.
# (question, phrase, from, to, tool, y_dinh, locale, blocked?)
_TUONG_LAI_HUONG = [
    ("dự kiến sản lượng năm 2027", "năm 2027", "2027-01-01", "2027-12-31", "san_luong", None, "vi", True),
    ("dự báo sản lượng năm sau", "năm sau", "2027-01-01", "2027-12-31", "san_luong", None, "vi", True),
    ("forecast output next year", "next year", "2027-01-01", "2027-12-31", "san_luong", None, "en", True),
    ("mục tiêu sản lượng năm sau", "năm sau", "2027-01-01", "2027-12-31", "san_luong", "kiem_tra_ke_hoach", "vi", False),
    ("đơn hàng giao tháng 1 năm 2027", "tháng 1 năm 2027", "2027-01-01", "2027-01-31", "nhu_cau", "kiem_tra_ke_hoach", "vi", False),
    ("PO due in January 2027", "January 2027", "2027-01-01", "2027-01-31", "hang_dang_ve", None, "en", False),
    ("lịch giao hàng tháng 1 năm 2027", "tháng 1 năm 2027", "2027-01-01", "2027-01-31", "nhu_cau", "kiem_tra_ke_hoach", "vi", False),
    ("production schedule for next year", "next year", "2027-01-01", "2027-12-31", "lich_san_xuat", None, "en", False),
    ("hạn giao hàng năm sau", "năm sau", "2027-01-01", "2027-12-31", "nhu_cau", "kiem_tra_ke_hoach", "vi", False),
]
for q, phrase, frm, to, tool, y_dinh, loc, blocked in _TUONG_LAI_HUONG:
    _tl = tl(_phieu(phrase, frm, to, tool, y_dinh), loc)
    check("[E182 V2] cau huong ve tuong lai (%s): %s" % ("bi chan" if blocked else "khong bi chan", q),
          (_tl is None) == (not blocked), _tl)
# Mixed past + future range is not wholly future -> no block (D1b rule).
check("[LOI] 'nam sau va nam nay' khong chan ca cau",
      tl(_phieu("năm sau và năm nay", "2026-01-01", "2027-12-31")) is None,
      tl(_phieu("năm sau và năm nay", "2026-01-01", "2027-12-31")))
# muoi gio VN quanh 00:00 31/12 -> 01/01
gia_gio(23, 59, dt.date(2026, 12, 31))
check("31/12 23:59: hom nay 31/12 khong chua toi",
      tl(_phieu("31/12/2026", "2026-12-31", "2026-12-31")) is None, tl(_phieu("31/12/2026", "2026-12-31", "2026-12-31")))
check("31/12 23:59: 01/01/2027 chua toi", bool(tl(_phieu("01/01/2027", "2027-01-01", "2027-01-01"))),
      tl(_phieu("01/01/2027", "2027-01-01", "2027-01-01")))
check("31/12 23:59: nam nay khong chua toi", tl(_phieu("năm nay", "2026-01-01", "2026-12-31")) is None,
      tl(_phieu("năm nay", "2026-01-01", "2026-12-31")))
check("31/12 23:59: nam sau chua toi", bool(tl(_phieu("năm sau", "2027-01-01", "2027-12-31"))),
      tl(_phieu("năm sau", "2027-01-01", "2027-12-31")))
gia_gio(0, 1, dt.date(2027, 1, 1))
check("01/01 00:01: nam 2027 khong chua toi", tl(_phieu("năm 2027", "2027-01-01", "2027-12-31")) is None,
      tl(_phieu("năm 2027", "2027-01-01", "2027-12-31")))
check("01/01 00:01: nam nay khong chua toi", tl(_phieu("năm nay", "2027-01-01", "2027-12-31")) is None,
      tl(_phieu("năm nay", "2027-01-01", "2027-12-31")))
check("01/01 00:01: nam 2028 chua toi", bool(tl(_phieu("năm 2028", "2028-01-01", "2028-12-31"))),
      tl(_phieu("năm 2028", "2028-01-01", "2028-12-31")))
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
