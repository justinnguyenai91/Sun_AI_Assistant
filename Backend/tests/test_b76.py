# -*- coding: utf-8 -*-
"""B76 — (1) ko "19:04부터 20:04까지" (gio:phut kieu so) bo doc chung ra 2 cum hoi lai mot dau -> dem serial hoi thieu
khung moi gio: them mau ko trong time_expressions.yaml (mot bo doc). (2) "19:04-20:04 ngay mai" / "22:00-02:00" tung
noi "Cho minh khung gio" du da co khung -> bo doc danh dau tuong_lai / qua_nua_dem, dem_serial hoi lai DUNG ly do.
(3) cong B70a/B65-8c cau san luong: khung chua toi -> noi ro "khung chua toi" truoc cau chung (van khong so).
Gio VN ghim (21:30 / 00:30) — khong phu thuoc gio chay. 0 Groq, 0 MES, 0 file. Chay: python tests/test_b76.py.
"""
import logging
import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
os.environ.setdefault("BACKEND", "groq")
logging.disable(logging.CRITICAL)

from app.adapters import dem_serial_service as D  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import dau_hieu_ca as DH  # noqa: E402
from app.planner import time_expressions as TE  # noqa: E402

fails = total = 0
_GOC = gio_vn.bay_gio


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:220])


def ghim(h, m):
    gio = datetime(2026, 10, 20, h, m, tzinfo=gio_vn.VN)
    gio_vn.bay_gio = lambda now=None: gio if now is None else _GOC(now)
    return gio.date()


def ly_do(cau, args=None):
    # E300 (V2): a resolved window arrives through args, as in production;
    # ask-back cases keep args=None (their reasons are read from the text,
    # unchanged). Expected outputs are unchanged.
    try:
        return D.doc_khung_gio(cau, args), None
    except D.HoiLai as e:
        return None, e


try:
    # 1. ko HH:MM부터 HH:MM까지
    hn = ghim(21, 30)
    for cau, tu, den in (("19:04부터 20:04까지", "19:04", "20:04"),
                         ("airleak test 1 19:04부터 20:04까지 시리얼 몇 개", "19:04", "20:04"),
                         ("19:04에서 20:04까지 시리얼", "19:04", "20:04"),
                         ("오후 7:04부터 오후 8:04까지", "19:04", "20:04"),
                         ("7:30부터 9:15까지", "07:30", "09:15"),
                         ("19:04부터 20:04 시리얼", "19:04", "20:04")):
        r, e = ly_do(cau, {"gio_tu": tu, "gio_den": den})
        check("1 ko %r -> %s-%s hom nay (%s / %s)" % (cau, tu, den, r, getattr(e, "ly_do", None)), r == (hn, tu, den))
    f = TE.find("어제 19:04부터 20:04까지", hn)
    check("1 ko '어제 19:04부터 20:04까지' -> 19/10 19:04-20:04 (%s)" % f,
          isinstance(f, dict) and f.get("from") == "2026-10-19" and f.get("gio_tu") == "19:04")
    for cau in ("19:04부터", "20:04까지", "19:04부터 25:00까지", "2026:10부터 2026:11까지"):
        f = TE.find(cau, hn)
        check("1 ko %r khong thanh khung gio dung (%s)" % (cau, f),
              not (isinstance(f, dict) and f.get("key") == "time_window"))

    # 2. ly do rieng (21:30): ngay mai -> khung_tuong_lai; vat nua dem -> khung_qua_nua_dem
    for cau, ld, chu in (("airleak test 1 19:04-20:04 ngày mai có bao nhiêu serial", "khung_tuong_lai", "ngày chưa tới"),
                         ("airleak test 1 from 19:04 to 20:04 tomorrow serials", "khung_tuong_lai", "ngày chưa tới"),
                         ("airleak test 1 22:00–02:00 có bao nhiêu serial", "khung_qua_nua_dem", "vắt qua nửa đêm"),
                         ("máy airleak test 1 từ 22h đến 2h hôm qua bao nhiêu serial", "khung_qua_nua_dem",
                          "vắt qua nửa đêm")):
        r, e = ly_do(cau)
        check("2 %r -> %s (%s)" % (cau[-34:], ld, getattr(e, "ly_do", r)), e is not None and e.ly_do == ld)
        check("2 %r: cau hoi lai noi '%s', khong 'Cho mình khung giờ'" % (cau[-34:], chu),
              e is not None and chu in e.vi and "Cho mình khung giờ" not in e.vi, getattr(e, "vi", None))
    # gio DAO (khong phai qua dem): "20:04 -> 19:04", "9h-7h" -> khung_dao, khong noi "vat nua dem"
    for cau in ("airleak test 1 serials between 20:04 and 19:04", "máy airleak test 1 từ 9h đến 7h hôm qua serial"):
        r, e = ly_do(cau)
        check("2 dao %r -> khung_dao (%s)" % (cau[-30:], getattr(e, "ly_do", r)), e is not None and e.ly_do == "khung_dao")
    # B74 giu nguyen: 00:30 khung hom nay chua toi -> hoi_ngay
    ghim(0, 30)
    r, e = ly_do("airleak test 1 serials from 19:04 to 20:04")
    check("2 B74 00:30 chua_toi -> hoi_ngay (%s)" % getattr(e, "ly_do", r), e is not None and e.ly_do == "hoi_ngay")
    # khong co khung -> van thieu_khung
    r, e = ly_do("airleak test 1 có bao nhiêu serial")
    check("2 khong khung -> thieu_khung (%s)" % getattr(e, "ly_do", r), e is not None and e.ly_do == "thieu_khung")

    # 3. cong B70a: cau san luong co khung chua toi -> cau noi ro
    ghim(0, 30)
    for loc, chu in (("vi", "hôm nay chưa tới"), ("en", "has not happened yet today"), ("ko", "아직 오지 않아")):
        c = DH.cau_khung_chua_toi("sản lượng TMS từ 8h đến 10h", loc)
        check("3 00:30 %s 'tu 8h den 10h' -> '%s' (%s)" % (loc, chu, c), bool(c) and chu in c)
    c = DH.cau_khung_chua_toi("sản lượng TMS ngày mai từ 8h đến 10h", "vi")
    check("3 ngay mai -> 'ngày chưa tới' (%s)" % c, bool(c) and "ngày chưa tới" in c)
    ghim(21, 30)
    for cau in ("sản lượng TMS từ 8h đến 10h hôm nay", "sản lượng TMS hôm qua", "sản lượng TMS ca 1 hôm qua"):
        c = DH.cau_khung_chua_toi(cau, "vi")
        check("3 21:30 %r: khung da qua / khong khung -> None (%s)" % (cau, c), c is None)
    src = open(os.path.join(HERE, "..", "app", "app.py"), encoding="utf-8").read()
    # KHOAN-B76-HELPER-V1 (class H): the two fixed-phrase branches that existed when the helper was
    # introduced (the B70a gate and the early no-tool branch) are now ONE shared responder, _tra_chan_ca
    # (its intent source is still "chua_co_cong_cu" for window questions), and both of its call sites
    # (threshold-on-old-table, main gate) go through it. The helper therefore has exactly ONE call site
    # by design, inside _tra_chan_ca; the old ">= 2 call sites" count pinned the pre-consolidation shape,
    # not the behavior. Behavior is pinned by test_b76_tester section 5 (/analyze: exactly one not-yet
    # sentence per fixed-phrase question at 00:30, none for a past window) and by the cau_khung_chua_toi
    # unit checks in this section.
    _i_fn = src.find("async def _tra_chan_ca")
    _i_call = src.find("_them_khung_chua_toi(_msg_c")
    _i_next = src.find("# B55a", _i_fn)
    check("3 app: helper delegates to cau_khung_chua_toi, single call inside shared _tra_chan_ca, both _tra_chan_ca call sites present",
          "dau_hieu_ca.cau_khung_chua_toi(text, locale)" in src
          and src.count("_them_khung_chua_toi(") == 2
          and 0 <= _i_fn < _i_call < _i_next
          and src.count("await _tra_chan_ca(") == 2,
          (src.count("_them_khung_chua_toi("), src.count("await _tra_chan_ca("), _i_fn, _i_call, _i_next))
finally:
    gio_vn.bay_gio = _GOC

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
