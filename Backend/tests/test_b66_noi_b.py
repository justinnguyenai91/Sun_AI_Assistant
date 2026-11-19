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


# GS E158 (KHOAN-M1-39 V3): case 5b's ticket carries the hours the question
# names (19:00-20:00) instead of an empty ticket; assertions unchanged.
# KHOAN-E631-C: real ticket (adapter + kiem_khung) with the machine phrase --
# without doi_tuong the service asks back for the machine (E138-R3 / E312).
DS_7PM = N.phieu_dem_serial("how many serials did air leak test 1 record between 7pm and 8pm",
                            N._khung_gio("between 7pm and 8pm", "7pm", "8pm"), "air leak test 1")


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def khung(cau, args=None):
    # E300 (V2): windows arrive through args (gio_tu/gio_den/ngay), as in
    # production; the question text is no longer re-parsed for the window.
    # Ask-back cases keep args=None. Expected outputs are unchanged.
    try:
        return D.doc_khung_gio(cau, args)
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
        r = khung(cau, {"gio_tu": tu, "gio_den": den})
        check("1 %r -> %r" % (cau[-32:], r), r == (hn, tu, den))
    # khong chac -> hoi lai, khong doan
    for cau in ("serials between 19:04 and 20:04 and 21:00 to 22:00",   # hai khung
                "serials between 13pm and 14pm",                          # pm sai
                "serials between 19:04 and 25:00",                        # gio sai
                "serials between 19 and 20",                              # khong don vi
                "air leak test 1 serials today"):
        r = khung(cau)
        check("1h %r phai hoi lai (%r)" % (cau, r), r == "thieu_khung")
    # B66-noi-b v2: dem_serial KHONG con bo doc gio rieng -> gio dao / d/m tran do bo doc chung (time_expressions) quyet;
    # no hoi lai chung (thieu_khung) thay vi ly do rieng (khung_dao / ngay_hong). Ky vong "hoi lai, khong ra so" giu nguyen.
    r = khung("serials between 20:04 and 19:04", {"gio_tu": "20:04", "gio_den": "19:04"})
    check("1d giua 20:04 va 19:04 -> hoi lai, khong ra khung (%r)" % (r,), r in ("khung_dao", "thieu_khung"))

    # (2) ngay d/m tran: bo doc chung (B65-8b) chi doc "ngay 31/12"; "31/12" tran sau khung -> hoi lai, khong doan
    cau = "máy airleak test 1 từ 19h04 đến 20h04 31/12 có bao nhiêu serial"
    r = khung(cau)
    check("2a 31/12 tran -> hoi lai NGAY, khong doan ngay (%r)" % (r,), r in ("ngay_hong", "thieu_khung"))
    r = khung("airleak test 1 serials between 19:04 and 20:04 31/12")
    check("2c en between + 31/12 tran -> hoi lai (%r)" % (r,), r in ("ngay_hong", "thieu_khung"))
    r = khung("airleak test 1 serials between 19:04 and 20:04 on 31/12/2025",
              {"gio_tu": "19:04", "gio_den": "20:04", "ngay": "2025-12-31"})
    check("2b en between + ngay day du -> 19:04-20:04 ngay 31/12/2025 (%r)" % (r,), r == (date(2025, 12, 31), "19:04", "20:04"))
    r = khung("serials 31/12 between 8:00 and 9:00")
    check("2d 31/12 khong thanh gio: hoi lai, khong ra khung 31:12 (%r)" % (r,), r in ("ngay_hong", "thieu_khung"))
    check("2e '31/12' khong co khung -> khong khung (%r)" % (khung("airleak test 1 serials 31/12"),),
          khung("airleak test 1 serials 31/12") == "thieu_khung")
    check("2f 'ngay 31/12' (bo doc chung doc duoc) van dung",
           isinstance(khung("máy airleak test 1 từ 19h04 đến 20h04 ngày 31/12", {"gio_tu": "19:04", "gio_den": "20:04", "ngay": "2026-12-31"}), tuple))
    # (2g) mau between/giua o bo doc chung: moi ve phai co don vi; khoang ngay / so luong khong bi doc nham thanh gio
    hn_s = hn
    for cau in ("between 7 and 9 lines", "giữa 7 và 9 máy", "from 7 to 9 October", "từ 7 đến 9/10", "từ tháng 9 tới hôm nay",
                "between 25:00 and 26:00", "between 19:04 and 19:70", "giữa 25h và 26h", "between 7 and 9 pieces yesterday"):
        f = time_expressions.find(cau, hn_s)
        check("2g %r khong phai khung gio (%r)" % (cau, f), not (isinstance(f, dict) and f.get("key") == "time_window"))
    f = time_expressions.find("between 19:04 and 20:04", hn_s)
    check("2h find doc between -> gio_tu/gio_den", isinstance(f, dict) and (f.get("gio_tu"), f.get("gio_den")) == ("19:04", "20:04"))
    src = open(os.path.join(HERE, "..", "app", "adapters", "dem_serial_service.py"), encoding="utf-8").read()
    check("2i dem_serial_service khong con bo doc gio rieng", "_khung_du_phong" not in src and "_KHUNG_DP_RE" not in src)

    # (3) ko: retired 1B: 3 / 3c asserted ts.tra_loi_chua_co_cong_cu (the pre-LLM "no tool yet" gate, no caller any more);
    # the ko serial question now reaches dem_serial by the LLM pick (e2e case 7 below).
    # HAM-CHET V2 (GS E516): dem_serial_plan removed, no production caller
    # doi chung san luong between: B70a van chan
    for cau in ("sản lượng line CA01 between 19:04 and 20:04 hôm nay", "output of line CA01 between 19:04 and 20:04 today"):
        r = N.appmod._ly_do_chan_ca(cau, None, {})
        check("4 san luong %r van bi cong B70a chan/hoi lai (%r)" % (cau[:30], r), r is not None)


def _ghim(gio):
    """B74: ghim gio VN cho phan don_vi (truoc day chi chay_nhom ghim -> ket qua phu thuoc gio chay: 22:xx DAT, 00:4x
    HONG vi khung 19:04 hom nay chua toi). Tra ham goc de tra lai."""
    from app.dw import gio_vn
    goc = gio_vn.bay_gio
    gio_vn.bay_gio = lambda now=None: gio if now is None else goc(now)
    return goc


def chua_toi():
    """B74: 00:30 -> khung 19:04-20:04 hom nay CHUA TOI, cau khong neu ngay -> hoi lai NGAY (khong 'thieu khung gio');
    khung da qua (00:05-00:20) -> hom nay nhu cu."""
    from datetime import datetime
    from app.dw import gio_vn
    goc = _ghim(datetime(2026, 10, 19, 0, 30, tzinfo=gio_vn.VN))
    try:
        hn = gio_vn.hom_nay()
        for cau in ("How many serials did air leak test 1 record between 19:04 and 20:04",
                    "how many serials did air leak test 1 record from 19:04 to 20:04",
                    "air leak test 1 serials between 7pm and 8pm", "air leak test 1 serials from 7pm to 8pm",
                    "máy airleak test 1 giữa 19h04 và 20h04 có bao nhiêu serial",
                    "máy airleak test 1 từ 19h04 đến 20h04 có bao nhiêu serial"):
            try:
                D.doc_khung_gio(cau)
                e = None
            except D.HoiLai as x:
                e = x
            check("B74 00:30 %r -> hoi NGAY (%r)" % (cau[-30:], getattr(e, "ly_do", e)),
                  e is not None and e.ly_do == "hoi_ngay")
            vi = getattr(e, "vi", "") or str(e)
            check("B74 00:30 %r: cau hoi lai noi NGAY, khong 'cho minh khung gio'" % cau[-30:],
                  "ngày nào" in vi and "Cho mình khung giờ" not in vi)
        for cau, tu, den in (("air leak test 1 serials between 00:05 and 00:20", "00:05", "00:20"),
                             ("máy airleak test 1 từ 0h05 đến 0h20 có bao nhiêu serial", "00:05", "00:20")):
            check("B74 00:30 khung DA QUA %r -> hom nay" % cau[-24:], khung(cau, {"gio_tu": tu, "gio_den": den}) == (hn, tu, den))
    finally:
        gio_vn.bay_gio = goc


def kiem(client):
    hoi = N.hoi
    # KHOAN-E631-C: each sentence gets its own real ticket (period + machine).
    ca = [
        ("How many serials did air leak test 1 record between 19:04 and 20:04", "e1",
         N.phieu_dem_serial("How many serials did air leak test 1 record between 19:04 and 20:04",
                            N._khung_gio("between 19:04 and 20:04", "19:04", "20:04"), "air leak test 1")),
        ("how many serials did air leak test 1 record between 7pm and 8pm", "e2", DS_7PM),
        ("máy airleak test 1 giữa 19h04 và 20h04 có bao nhiêu serial", "e3",
         N.phieu_dem_serial("máy airleak test 1 giữa 19h04 và 20h04 có bao nhiêu serial",
                            N._khung_gio("giữa 19h04 và 20h04", "19h04", "20h04"), "airleak test 1")),
    ]
    for cau, sid, plan in ca:
        code, b, txt, src = hoi(client, cau, sid, plan)
        check("5 %r vao dem_serial, dem ra, khong hoi lai (%s %s %.70s)" % (cau[-30:], code, src, txt),
              code == 200 and src == "dem_serial" and (b.get("intent") or {}).get("intent") != "clarify"
              and N.MES["goi"] >= 1 and N.SEL["calls"] == 1 and not N.Planner.requests)
        if "7pm" in cau:
            check("5b 7pm-8pm: khung 19:00-20:00 khong dem du 3 dong 19:04-20:04 la sai (%.70s)" % txt, "19:00" in txt)
    # ngay d/m tran chua doc duoc -> hoi lai ngay, 0 MES
    code, b, txt, src = hoi(client, "máy airleak test 1 từ 19h04 đến 20h04 31/12 có bao nhiêu serial", "d1")
    check("6 31/12 chua doc duoc -> hoi lai, 0 MES (%s %s %.70s)" % (code, src, txt),
          code == 200 and src == "dem_serial" and (b.get("intent") or {}).get("intent") == "clarify" and N.MES["goi"] == 0)
    # ko without a machine: LLM picks dem_serial -> service asks back, no number, 0 MES, 0 planner
    # (retired 1B: the fixed "chua_co_cong_cu" answer of the removed rule gate)
    code, b, txt, src = hoi(client, "오늘 시리얼 몇 개", "k1")
    check("7 ko khong may -> hoi lai, khong so (%s %s %.70s)" % (code, src, txt),
          code == 200 and src == "dem_serial" and (b.get("intent") or {}).get("intent") == "clarify"
          and not N.Planner.requests and N.MES["goi"] == 0 and N.SEL["calls"] == 1)
    # doi chung san luong between: khong ra so, khong vao dem_serial
    code, b, txt, src = hoi(client, "sản lượng line CA01 between 19:04 and 20:04 hôm nay", "s1", N.SL_HOM_NAY)
    check("8 san luong between van bi chan/hoi lai (%s %s %.60s)" % (code, src, txt),
          code == 200 and src != "dem_serial" and not (b.get("planner_result") or {}).get("data")
          and not N.Planner.requests and N.MES["goi"] == 0)


if __name__ == "__main__":
    import logging

    logging.disable(logging.CRITICAL)
    N.install()
    try:
        from app.dw import gio_vn as _gv
        _goc = _ghim(N.BAY_GIO)                   # B74: don_vi chay o 21:30 VN co dinh (khong phu thuoc gio chay)
        try:
            don_vi()
        finally:
            _gv.bay_gio = _goc
        chua_toi()
        N.kiem = kiem
        N.fs.install(lambda q: N.PLAN.get(q))
        N.chay_nhom()
    finally:
        N.restore()
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)
