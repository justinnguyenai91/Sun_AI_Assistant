# -*- coding: utf-8 -*-
"""B66-noi-b — ba loi con lai cua dem_serial (H1860 lan 3):
 (1) en "between 19:04 and 20:04" bi hoi lai khung gio: bo doc khung gio cua dem_serial thieu "between ... and ...";
 (2) vi "... tu 19h04 den 20h04 31/12 ..." (d/m tran, khong chu "ngay") bi hoi lai: ngay lay tu bo doc chung tren phan
     con lai cua cau; chua doc ra thi HOI LAI ngay (khong doan), khong bao gio doc "31/12" thanh gio;
 (3) ko "오늘 시리얼 몇 개" (khong may) chua bi lop chua_co_cong_cu chan nhu vi/en.
Doi chung: cau SAN LUONG "between 19:04 and 20:04" van bi cong B70a/B65-8c hoi lai / chan.
0 Groq, 0 MES that. Chay: python tests/test_b66_noi_b.py (tu Backend).
"""
import os
import re
import sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
import test_b66_noi as N  # noqa: E402  (dung lai khung /analyze gia: danh muc may, MES gia, gio gia)

from app.adapters import dem_serial_service as D  # noqa: E402
from app.planner import time_expressions  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def khung(cau):
    try:
        return D.doc_khung_gio(cau)
    except D.HoiLai as e:
        return e.ly_do


def don_vi():
    hn = D.gio_vn.hom_nay()
    # (1) between / from-to / am-pm / vi giua-va -> dung khung
    for cau, tu, den in (
        ("How many serials did air leak test 1 record between 19:04 and 20:04", "19:04", "20:04"),
        ("how many serials did air leak test 1 record from 19:04 to 20:04", "19:04", "20:04"),
        ("air leak test 1 serials between 7pm and 8pm", "19:00", "20:00"),
        ("air leak test 1 serials from 7pm to 8pm", "19:00", "20:00"),
        ("air leak test 1 serials 7pm-8pm", "19:00", "20:00"),
        ("máy airleak test 1 giữa 19h04 và 20h04 có bao nhiêu serial", "19:04", "20:04"),
        ("air leak test 1 serials between 7:30 pm and 8:15 pm", "19:30", "20:15"),
    ):
        r = khung(cau)
        check("1 %r -> %r" % (cau[-32:], r), r == (hn, tu, den))
    # khong chac -> hoi lai, khong doan
    for cau in ("serials between 19:04 and 20:04 and 21:00 to 22:00",   # hai khung
                "serials between 13pm and 14pm",                          # pm sai
                "serials between 19:04 and 25:00",                        # gio sai
                "serials between 19 and 20",                              # khong don vi
                "air leak test 1 serials today"):
        r = khung(cau)
        check("1h %r phai hoi lai (%r)" % (cau, r), r == "thieu_khung")
    check("1d giua 20:04 va 19:04 -> khung_dao", khung("serials between 20:04 and 19:04") == "khung_dao")

    # (2) ngay d/m tran
    cau = "máy airleak test 1 từ 19h04 đến 20h04 31/12 có bao nhiêu serial"
    check("2a chua co bo doc ngay chung: hoi lai NGAY, khong doan (%r)" % (khung(cau),),
          khung(cau) == "ngay_hong" or isinstance(khung(cau), tuple))
    goc = time_expressions.find

    def gia(text, today=None):
        # giong B65-8b: doc "31/12" tran thanh ngay 31/12; cau co khung gio thi de bo doc that lo (tra None nhu hien nay)
        if re.search(r"\d\s?(?:h|:)\d", text):
            return goc(text, today)
        if "31/12" in text:
            return {"from": "2026-12-31", "to": "2026-12-31", "key": "ngay_thang", "lang": "vi", "text": "31/12"}
        return goc(text, today)

    time_expressions.find = gia
    try:
        r = khung(cau)
        check("2b bo doc chung tra 31/12 -> dung ngay do (%r)" % (r,), r == (date(2026, 12, 31), "19:04", "20:04"))
        r = khung("airleak test 1 serials between 19:04 and 20:04 31/12")
        check("2c en between + 31/12 -> 19:04-20:04 ngay 31/12 (%r)" % (r,), r == (date(2026, 12, 31), "19:04", "20:04"))
    finally:
        time_expressions.find = goc
    r = khung("serials 31/12 between 8:00 and 9:00")
    check("2d 31/12 khong thanh gio: hoi ngay, khong ra khung 31:12 (%r)" % (r,), r == "ngay_hong")
    check("2e '31/12' khong co khung -> khong khung (%r)" % (khung("airleak test 1 serials 31/12"),),
          khung("airleak test 1 serials 31/12") == "thieu_khung")
    check("2f 'ngay 31/12' (bo doc chung doc duoc) van dung",
          isinstance(khung("máy airleak test 1 từ 19h04 đến 20h04 ngày 31/12"), tuple))

    # (3) ontology ko
    f = N.ts.tra_loi_chua_co_cong_cu
    for cau, lc in (("오늘 시리얼 몇 개", "ko"), ("일련번호 몇 개야", "ko"), ("시리얼 개수 알려줘", "ko"),
                    ("어제 몇 개 시리얼이야", "ko")):
        r = f(cau, lc)
        check("3 ko khong may bi chan: %r -> %r" % (cau, r and r[0]), r is not None and r[0] == "dem_serial")
    check("3b ko co may (설비) duoc mien boi dem_serial_plan",
          N.ts.dem_serial_plan("설비 CAS01-110 오늘 시리얼 몇 개") is not None
          and f("설비 CAS01-110 오늘 시리얼 몇 개", "ko") is None)
    check("3c ko khong lien quan serial khong bi chan", f("오늘 생산량 몇 개", "ko") is None)
    # doi chung san luong between: B70a van chan
    for cau in ("sản lượng line CA01 between 19:04 and 20:04 hôm nay", "output of line CA01 between 19:04 and 20:04 today"):
        r = N.appmod._ly_do_chan_ca(cau, None, {})
        check("4 san luong %r van bi cong B70a chan/hoi lai (%r)" % (cau[:30], r), r is not None)


def kiem(client):
    hoi = N.hoi
    ca = [
        ("How many serials did air leak test 1 record between 19:04 and 20:04", "e1"),
        ("how many serials did air leak test 1 record between 7pm and 8pm", "e2"),
        ("máy airleak test 1 giữa 19h04 và 20h04 có bao nhiêu serial", "e3"),
    ]
    for cau, sid in ca:
        code, b, txt, src = hoi(client, cau, sid)
        check("5 %r vao dem_serial, dem ra, khong hoi lai (%s %s %.70s)" % (cau[-30:], code, src, txt),
              code == 200 and src == "dem_serial" and (b.get("intent") or {}).get("intent") != "clarify"
              and N.MES["goi"] >= 1 and N.Groq.goi == 0 and not N.Planner.requests)
        if "7pm" in cau:
            check("5b 7pm-8pm: khung 19:00-20:00 khong dem du 3 dong 19:04-20:04 la sai (%.70s)" % txt, "19:00" in txt)
    # ngay d/m tran chua doc duoc -> hoi lai ngay, 0 MES
    code, b, txt, src = hoi(client, "máy airleak test 1 từ 19h04 đến 20h04 31/12 có bao nhiêu serial", "d1")
    check("6 31/12 chua doc duoc -> hoi lai, 0 MES (%s %s %.70s)" % (code, src, txt),
          code == 200 and src == "dem_serial" and (b.get("intent") or {}).get("intent") == "clarify" and N.MES["goi"] == 0)
    # ko khong may -> chua ho tro, 0 MES, 0 planner
    code, b, txt, src = hoi(client, "오늘 시리얼 몇 개", "k1")
    check("7 ko khong may -> chua_co_cong_cu (%s %s)" % (code, src),
          code == 200 and src == "chua_co_cong_cu" and not N.Planner.requests and N.MES["goi"] == 0 and N.Groq.goi == 0)
    # doi chung san luong between: khong ra so, khong vao dem_serial
    code, b, txt, src = hoi(client, "sản lượng line CA01 between 19:04 and 20:04 hôm nay", "s1")
    check("8 san luong between van bi chan/hoi lai (%s %s %.60s)" % (code, src, txt),
          code == 200 and src != "dem_serial" and not (b.get("planner_result") or {}).get("data")
          and not N.Planner.requests and N.MES["goi"] == 0)


if __name__ == "__main__":
    import logging

    logging.disable(logging.CRITICAL)
    N.install()
    try:
        don_vi()
        N.kiem = kiem
        N.chay_nhom()
    finally:
        N.restore()
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)
