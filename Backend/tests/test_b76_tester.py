# -*- coding: utf-8 -*-
"""B76 tester — ca co tinh lam hong: (1) ko HH:MM부터 HH:MM까지; (2) co ly do tuong_lai / qua_nua_dem / dao ->
dem_serial hoi lai dung ly do; (3) cau san luong khung chua toi -> them cau, KHONG so (qua /analyze, LLM/MES gia).
Gio VN ghim. 0 Groq, 0 MES, 0 file. Tai dung khung gia cua test_b70a_ca (doc file, khong import chay).
Chay: python tests/test_b76_tester.py (tu Backend).
"""
import json
import logging
import os
import sys
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

# khung gia /analyze (phan dau test_b70a_ca: moi truong, FakeCache, Groq/MES gia, install/restore)
_src = open(os.path.join(HERE, "test_b70a_ca.py"), encoding="utf-8").read()
NS = {"__name__": "khung_b70a", "__file__": os.path.join(HERE, "test_b70a_ca.py")}
exec(compile(_src[:_src.index("MUSE_Q3 = [")], "khung_b70a", "exec"), NS)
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
        print("SAI ", name, "->", repr(got)[:240])


def ghim(h, m):
    g = datetime(2026, 10, 20, h, m, tzinfo=gio_vn.VN)
    gio_vn.bay_gio = lambda now=None: g if now is None else _GOC(now)
    return g.date()


def dk(cau, args=None):
    # E300 (V2): a resolved window arrives through args, as in production;
    # ask-back cases keep args=None (their reasons are read from the text,
    # unchanged). Expected outputs are unchanged.
    try:
        return D.doc_khung_gio(cau, args), None
    except D.HoiLai as e:
        return None, e


def co(cau, hn):
    return [{k for k in ("chua_toi", "tuong_lai", "qua_nua_dem", "dao") if x.get(k)}
            for x in TE.hieu_thoi_gian(cau, hn) if x.get("key") == "time_window"]


NS["install"]()
try:
    hn = ghim(21, 30)
    # --- 1. ko: doc dung / khong doc nham
    for cau, tu, den in (("19:04부터 20:04까지", "19:04", "20:04"), ("19:04에서 20:04", "19:04", "20:04"),
                         ("오후 7:04부터 8:04까지", "19:04", "20:04"), ("오전 7:04부터 8:04까지", "07:04", "08:04"),
                         ("7:04부터 8:04까지", "07:04", "08:04"), ("00:00부터 23:59까지", "00:00", "23:59"),
                         ("에어리크 19:04부터 20:04까지 시리얼 몇 개", "19:04", "20:04")):
        r, e = dk(cau, {"gio_tu": tu, "gio_den": den})
        check("1 ko %r" % cau, r == (hn, tu, den), (r, getattr(e, "ly_do", None)))
    f = TE.find("10월 15일 19:04부터 20:04까지", hn)
    check("1 ko co ngay 10월 15일", isinstance(f, dict) and f.get("from") == "2026-10-15" and f.get("gio_tu") == "19:04", f)
    for cau in ("1:2부터", "버전 19.04부터", "19:04부터", "20:04까지", "119:04부터 20:04까지", "19:04:05부터 20:04:06까지",
                "25:00부터 26:00까지", "2026:10부터 2026:11까지", "19:04부터 20:4까지", "부터 까지", ""):
        ks = [x for x in TE.hieu_thoi_gian(cau, hn) if x.get("key") == "time_window" and x.get("gio_tu")]
        check("1 ko khong doc nham %r" % cau, not ks, ks)
    for cau, tu, den in (("19:04부터 19:04까지", "19:04", "19:04"), ("20:04부터 19:04까지", "20:04", "19:04")):
        r, e = dk(cau, {"gio_tu": tu, "gio_den": den})
        check("1 ko gio dao/bang %r -> khung_dao" % cau, e is not None and e.ly_do == "khung_dao", (r, getattr(e, "ly_do", None)))
    t = time.process_time()
    for s in ("19:04부터 " * 8000, "1:" * 25000 + "부터", "19:04부터 20:" * 4000, "오후 " * 20000, "1" * 50000):
        TE.find(s, hn)
    check("1 ReDoS 5 chuoi ~50k < 20s", time.process_time() - t < 20, time.process_time() - t)

    # --- 2. phan lop co
    for cau, co_mong in (("22:00–02:00", {"qua_nua_dem"}), ("23h-1h", {"qua_nua_dem"}), ("8pm to 2am", {"qua_nua_dem"}),
                         ("13:00-00:30", {"qua_nua_dem"}), ("18:00-00:00", {"qua_nua_dem"}),
                         ("between 20:04 and 19:04", {"dao"}), ("9h-7h", {"dao"}), ("12:00-12:00", {"dao"}),
                         ("0h-0h", {"dao"}), ("00:00-23:59", set()), ("11:00-12:00", set()), ("7h-9h", set())):
        c = co(cau, hn)
        check("2 co %r -> %s" % (cau, co_mong), c == [co_mong], c)
    for cau in ("22:00–02:00", "23h-1h", "between 20:04 and 19:04", "9h-7h", "12:00-12:00", "ngày mai 22:00-02:00"):
        for x in TE.hieu_thoi_gian(cau, hn):
            if x.get("key") == "time_window":
                check("2 khung chua xac dinh khong co ngay/so %r" % cau, not x.get("from") and not x.get("to"), x)
                check("2 co nhieu nhat mot co ly do chinh (tuong_lai khong kem dao) %r" % cau,
                      sum(bool(x.get(k)) for k in ("qua_nua_dem", "dao")) <= 1, x)
    ghim(0, 30)
    r, e = dk("airleak test 1 serials from 19:04 to 20:04")
    check("2 B74 00:30 chua_toi -> hoi_ngay (khong doi)", e is not None and e.ly_do == "hoi_ngay", getattr(e, "ly_do", r))
    r, e = dk("airleak test 1 serials from 19:04 to 20:04 yesterday", {"gio_tu": "19:04", "gio_den": "20:04", "ngay": "2026-10-19"})
    check("2 00:30 hom qua -> doc duoc, khong hoi", r is not None and e is None, getattr(e, "ly_do", r))
    r, e = dk("airleak test 1 serials 10/15 19:04-20:04")
    check("2 00:30 ngay qua khu 10/15 -> khong hoi chua toi", e is None or e.ly_do != "hoi_ngay", getattr(e, "ly_do", r))
    hn = ghim(21, 30)
    for cau, ld in (("airleak test 1 serial 내일 19:04부터 20:04까지", "khung_tuong_lai"),
                    ("airleak test 1 serial 오후 10시부터 오전 2시까지", "khung_qua_nua_dem"),
                    ("airleak test 1 serial 9:00부터 7:00까지", "khung_dao"),
                    ("airleak test 1 serials 22:00-02:00 tomorrow", "khung_tuong_lai")):
        r, e = dk(cau)
        check("2 ly do %r -> %s" % (cau[-26:], ld), e is not None and e.ly_do == ld, getattr(e, "ly_do", r))
        if e is not None:
            for ng in ("vi", "en", "ko"):
                v = getattr(e, ng, "")
                check("2 %s co chu cho %s" % (ng, ld), bool(v) and "Cho mình khung giờ" not in v, v)
            check("2 cau %s khong chua chu so ngoai khung" % ld, "913579" not in e.vi)
    r, e = dk("airleak test 1 có bao nhiêu serial")
    check("2 khong khung -> thieu_khung", e is not None and e.ly_do == "thieu_khung", getattr(e, "ly_do", r))
    r, e = dk("")
    check("2 rong -> thieu_khung / khong nem loi la", e is not None and e.ly_do == "thieu_khung", getattr(e, "ly_do", r))

    # --- 3. cau_khung_chua_toi don vi
    ghim(0, 30)
    for cau in ("", None, "x" * 50000, "sản lượng", "output 9h-7h", "output 22h-2h", "output hôm qua 8h-10h",
                "output 10/15 8h-10h", "output 10/15 8am to 10am"):
        c = DH.cau_khung_chua_toi(cau, "vi")
        check("3 don vi khong them %r" % (str(cau)[:24],), c is None, c)
    for loc in ("vi", "en", "ko", "xx", None):
        c = DH.cau_khung_chua_toi("output 8am to 10am", loc)
        check("3 don vi 00:30 locale %r co cau" % (loc,), bool(c) and "08:00–10:00" in c, c)
        if c:
            import re
            check("3 chi gio khung, khong so khac %r" % (loc,), sorted(re.findall(r"\d+", c)) == ["00", "00", "08", "10"], c)

    # --- 4. /analyze
    ask, P = NS["ask"], NS["P"]
    SO = str(NS["SO_MES"])
    CH = {"vi": "chưa tới", "en": "has not happened yet", "ko": "아직 오지 않"}
    ghim(0, 30)
    for cau, loc, mong in (("what was the output of TMS from 8am to 10am", "en", "has not happened yet today"),
                           ("what was the output of TMS from 8am to 10am tomorrow", "en", "on a day that has not come"),
                           ("TMS 생산량 내일 8시부터 10시까지", "ko", "아직 오지 않은 날"),
                           ("TMS 생산량 오늘 8시부터 10시까지", "ko", "아직 오지 않아")):
        code, b = ask(cau, P("san_luong"), factory="TMS", locale=loc)
        txt = b.get("chat_text") or ""
        check("4 %r co cau '%s'" % (cau[-30:], mong), code == 200 and mong in txt, txt)
        check("4 %r cau them dung truoc cau chung, khong so, khong MES" % cau[-30:],
              not NS["MES"] and SO not in json.dumps(b, ensure_ascii=False) and not (b.get("planner_result") or {}).get("data"), b)
        if mong in txt:
            check("4 %r cau them o dau" % cau[-30:], txt.index(mong) < 40, txt)
    for cau, loc in (("what was the output of TMS from 8am to 10am yesterday", "en"),
                     ("what was the output of TMS 10/15 from 8am to 10am", "en"),
                     ("TMS 생산량 어제 8시부터 10시까지", "ko"),
                     ("what was the output of TMS from 10pm to 2am", "en")):
        code, b = ask(cau, P("san_luong"), factory="TMS", locale=loc)
        txt = b.get("chat_text") or ""
        check("4 %r khong them cau chua toi" % cau[-30:], not any(v in txt for v in ("has not happened", "has not come", "아직 오지", "chưa tới")), txt)
    ghim(21, 30)
    code, b = ask("what was the output of TMS from 8am to 10am", P("san_luong"), factory="TMS", locale="en")
    txt = b.get("chat_text") or ""
    check("4 21:30 khung da qua -> khong them cau", "has not happened" not in txt and not NS["MES"], txt)
    # vi: cach noi thuong nhat — khung chua toi cung phai duoc noi ro (hoac khong thi phai bao)
    ghim(0, 30)
    for cau in ("sản lượng TMS từ 8h đến 10h", "sản lượng TMS từ 8h đến 10h ngày mai", "sản lượng TMS 8h-10h"):
        code, b = ask(cau, P("san_luong"), factory="TMS", locale="vi")
        txt = b.get("chat_text") or ""
        check("4 vi %r khung chua toi -> co cau 'chưa tới'" % cau, "chưa tới" in txt, txt[:120])

    # --- 5. (vong 2 tester) moi nhanh cau co dinh: khung chua toi -> dung MOT cau, khong so MES; khung da qua / khong khung -> khong them
    import re as _re
    CHs = ("chưa tới", "has not happened", "has not come", "아직 오지 않")
    def _dem(txt):
        return sum(txt.count(x) for x in ("Khung *", "The window *", "시간대는 아직"))
    ghim(0, 30)
    for cau, loc in (("OEE TMS từ 8h đến 10h", "vi"), ("lỗi TMS từ 8h đến 10h", "vi"), ("downtime TMS 8h-10h", "vi"),
                     ("sản lượng DJVN từ 8h đến 10h hôm nay", "vi"), ("sản lượng TMS từ 8h đến 10h ngày mai", "vi"),
                     ("TMS output between 8am and 10am", "en"), ("TMS OEE from 8am to 10am", "en"), ("TMS defects 8am-10am", "en"),
                     ("TMS 불량 8시부터 10시까지", "ko"), ("TMS OEE 8:00부터 10:00까지", "ko"),
                     ("sản lượng TMS từ 8h đến 10h", "en"), ("TMS output from 8am to 10am", "vi")):
        code, b = ask(cau, P("san_luong"), factory="TMS", locale=loc)
        txt = b.get("chat_text") or ""
        check("5 00:30 %r/%s co cau chua toi dung 1 lan" % (cau, loc), code == 200 and _dem(txt) == 1, txt[:160])
        check("5 00:30 %r/%s khong so MES" % (cau, loc), not NS["MES"] and SO not in json.dumps(b, ensure_ascii=False), txt[:100])
    ghim(21, 30)
    for cau, loc in (("sản lượng TMS từ 8h đến 10h", "vi"), ("OEE TMS từ 8h đến 10h", "vi"), ("TMS output from 8am to 10am", "en"),
                     ("TMS 생산량 8시부터 10시까지", "ko"), ("sản lượng TMS", "vi"), ("sản lượng TMS ca đêm", "vi")):
        code, b = ask(cau, P("san_luong"), factory="TMS", locale=loc)
        txt = b.get("chat_text") or ""
        check("5 21:30 %r/%s khung da qua / khong khung -> khong them" % (cau, loc), code == 200 and _dem(txt) == 0, txt[:160])
    ghim(21, 30)
    for cau, loc in (("sản lượng TMS từ 22h đến 23h", "vi"), ("sản lượng TMS từ 8h đến 10h ngày mai", "vi"),
                     ("TMS output from 11pm to 11:30pm", "en"), ("TMS 생산량 내일 8시부터 10시까지", "ko")):
        code, b = ask(cau, P("san_luong"), factory="TMS", locale=loc)
        txt = b.get("chat_text") or ""
        check("5 21:30 %r/%s khung chua toi -> dung 1 cau" % (cau, loc), code == 200 and _dem(txt) == 1 and not NS["MES"], txt[:160])
finally:
    NS["restore"]()
    gio_vn.bay_gio = _GOC

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
