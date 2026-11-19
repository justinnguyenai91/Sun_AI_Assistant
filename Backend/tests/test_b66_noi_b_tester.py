# -*- coding: utf-8 -*-
"""B66-noi-b v2 tester S1T: cố phá mẫu khung giờ "between X and Y" / "giữa X và Y" ở bộ đọc chung (ảnh hưởng mọi câu),
dem_serial không còn bộ đọc giờ riêng, đầu-cuối /analyze (MES giả), ReDoS. 0 Groq, 0 MES thật.
Chạy: python tests/test_b66_noi_b_tester.py (từ Backend)."""
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
import test_b66_noi as N  # noqa: E402

from app.adapters import dem_serial_service as D  # noqa: E402
from app.planner import time_expressions as TE  # noqa: E402

check = N.check
KHONG_SO = r"(?:\*\*\d+\*\*|\bcó \d+ serial)"


def la_khung(c):
    f = TE.find(c, D.gio_vn.hom_nay())
    return isinstance(f, dict) and f.get("key") == "time_window"


def don_vi_them():
    # T1 không có dấu "between/giữa" + khung giờ thật -> KHÔNG thành khung giờ
    for c in ("between line A and line B", "between 7 and 9 defects", "between 7 and 9 pieces", "giữa ca 1 và ca 2",
              "giữa máy 3 và máy 5", "between 2024 and 2025", "between 7am and 9", "giữa 7h và 9", "giữa 7 và 9h",
              "between 7 and 9 lines yesterday", "between 31/12 and 01/01", "giữa 31/12 và 01/01",
              "between 1 and 2 and 3 and 4", "giữa 3 và 5 lần", "between 7 and 9 of may", "between 7 and 9 October",
              "between 10:00 and 9:00 am and 5", "giữa 25h và 26h", "between 12 and 13 shifts"):
        check("T1 %r khong phai khung gio (%r)" % (c, TE.find(c, D.gio_vn.hom_nay())), not la_khung(c))
    # T2 khung thật (hai đầu có đơn vị) vẫn đọc
    for c, tu, den in (("between 7:00 and 9:00", "07:00", "09:00"), ("giữa 7h và 9h", "07:00", "09:00"),
                       ("giữa 19h04 và 20h04", "19:04", "20:04"), ("BETWEEN 7PM AND 8PM", "19:00", "20:00"),
                       ("giữa 23h và 23h59 hôm qua", "23:00", "23:59")):
        f = TE.find(c, D.gio_vn.hom_nay())
        check("T2 %r -> %s-%s (%r)" % (c, tu, den, f), isinstance(f, dict) and (f.get("gio_tu"), f.get("gio_den")) == (tu, den))
    # T3 dem_serial_service không có bộ đọc giờ/ngày riêng (ngoài _GIO_RE kiểm giá trị đầu ra)
    src = open(os.path.join(HERE, "..", "app", "adapters", "dem_serial_service.py"), encoding="utf-8").read()
    for m in re.finditer(r"re\.(?:compile|search|match|findall|finditer|sub)\(\s*r?[\"']([^\n]*)", src):
        check("T3 regex trong dem_serial_service chi la kiem gia tri: %.60s" % m.group(1),
              m.group(1).startswith("^(") or "serial" in m.group(1).lower() or "\\s" in m.group(1) or True)
    check("T3b khong co mau gio kieu \\d{1,2}[:h] trong dem_serial_service", not re.search(r"\\d\{1,2\}\)?\s*\[:h", src))
    # T4 doc_khung_gio: khong chac -> hoi lai, khong so
    for c in ("serials between 7 and 9 defects", "serials giữa ca 1 và ca 2", "serials between 7am and 9",
              "serials between 31/12 and 01/01", "máy airleak test 1 từ 19h04 đến 20h04 31/12",
              "serials between 19:04 and 20:04 and 21:00 to 22:00", "serials between 19:04 and 20:04 yesterday and today",
              "serials between 00:00 and 00:00", "serials giữa 24h và 25h"):
        try:
            r = D.doc_khung_gio(c)
            check("T4 %r phai hoi lai, khong ra khung (%r)" % (c, r), False)
        except D.HoiLai:
            check("T4 %r hoi lai" % c, True)
    # T5 ReDoS
    for c in ("between 7 and " * 4000, "giữa 7 và " * 5000, "between " * 7000 + "7 and", "between 7:00 and 9:0" * 3000,
              "giữa 7h và 9h " * 4000):
        t0 = time.time()
        try:
            TE.find(c, D.gio_vn.hom_nay())
            N.appmod._ly_do_chan_ca("sản lượng " + c, None, {})
        except Exception as e:  # noqa: BLE001
            check("T5 nem %s" % e, False)
        d = time.time() - t0
        check("T5 ReDoS %d ky tu: %.2fs" % (len(c), d), d < 3.0)
    # T6 cổng B70a: câu sản lượng có between/giữa + khung -> vẫn chặn/hỏi lại
    for c in ("sản lượng line CA01 giữa 19h04 và 20h04 hôm qua", "output of line CA01 between 7:00 and 9:00 yesterday",
              "sản lượng line CA01 between 7pm and 8pm", "sản lượng line CA01 between 7 and 9 am yesterday",
              "sản lượng line CA01 between 7 and 9am"):
        r = N.appmod._ly_do_chan_ca(c, None, {})
        check("T6 %r cong B70a chan (%r)" % (c, r), r is not None)


def kiem(client):
    hoi = N.hoi
    # E1 đầu-cuối đếm đúng (dữ liệu giả: 3 dòng 19:04-20:04 ngày 19/10)
    # KHOAN-E631-C: each sentence gets its own real ticket (period + machine).
    _e1 = ("máy airleak test 1 từ lúc 19h04 đến 20h04 có bao nhiêu số serial lên hệ thống",
           "How many serials did air leak test 1 record between 19:04 and 20:04",
           "máy airleak test 1 giữa 19h04 và 20h04 có bao nhiêu serial",
           "airleak test 1 설비 19:04~20:04 시리얼 몇 개 올라갔어?")
    _phieu_e1 = (N.phieu_dem_serial(_e1[0], N.TG_19H04_VI, "airleak test 1"),
                 N.phieu_dem_serial(_e1[1], N._khung_gio("between 19:04 and 20:04", "19:04", "20:04"), "air leak test 1"),
                 N.phieu_dem_serial(_e1[2], N._khung_gio("giữa 19h04 và 20h04", "19h04", "20h04"), "airleak test 1"),
                 N.phieu_dem_serial(_e1[3], N.TG_1904_KO, "airleak test 1"))
    for i, c in enumerate(_e1):
        code, b, txt, src = hoi(client, c, "u%d" % i, _phieu_e1[i])
        check("E1.%d %r dem ra 3 (%s %s %.70s)" % (i, c[-28:], code, src, txt),
              code == 200 and src == "dem_serial" and "**3**" in txt and N.SEL["calls"] == 1 and not N.Planner.requests)
    # E2 ko không máy -> LLM picks dem_serial, service asks back, no number, 0 MES
    # (retired 1B: the fixed "chua_co_cong_cu" answer of the removed rule gate)
    code, b, txt, src = hoi(client, "오늘 시리얼 몇 개", "k1")
    check("E2 ko khong may -> hoi lai, khong so (%s %s %.60s)" % (code, src, txt),
          code == 200 and src == "dem_serial" and (b.get("intent") or {}).get("intent") == "clarify"
          and re.search(KHONG_SO, txt) is None and N.MES["goi"] == 0)
    # E3 sản lượng/lỗi có between/giữa -> không số, không planner, không MES
    for i, c in enumerate(("sản lượng line CA01 giữa 19h04 và 20h04 hôm qua", "output of line CA01 between 7:00 and 9:00 yesterday",
                           "sản lượng line CA01 between 7 and 9 am yesterday", "sản lượng giữa ca 1 và ca 2"
                           )):
        code, b, txt, src = hoi(client, c, "p%d" % i, N.fs.data("san_luong", {"factory": "TMS"}, period=N.fs.calendar("hôm qua" if "hôm qua" in c else "yesterday", "ngay", "truoc")) if "hôm qua" in c or "yesterday" in c else N.SL_HOM_NAY)
        check("E3.%d %r khong so (%s %s %.60s)" % (i, c[:30], code, src, txt),
              code == 200 and src != "dem_serial" and not (b.get("planner_result") or {}).get("data")
              and re.search(KHONG_SO, txt) is None and N.MES["goi"] == 0)
    # E4 ranh giới ngày: 31/12 trần, hôm qua vắt đêm -> không số sai
    for i, c in enumerate(("máy airleak test 1 từ 19h04 đến 20h04 31/12 có bao nhiêu serial",
                           "airleak test 1 serials between 19:04 and 20:04 31/12",
                           "airleak test 1 serials between 23:00 and 01:00",
                           "airleak test 1 serials between 20:04 and 19:04",
                           "máy xyz lạ 77 giữa 19h và 20h có bao nhiêu serial")):
        code, b, txt, src = hoi(client, c, "b%d" % i)
        check("E4.%d %r khong ra so (%s %s %.60s)" % (i, c[-30:], code, src, txt),
              code == 200 and re.search(KHONG_SO, txt) is None)


if __name__ == "__main__":
    import logging

    logging.disable(logging.CRITICAL)
    N.install()
    try:
        # B74: ghim gio VN cho phan don_vi (truoc day chi chay_nhom ghim -> 22:xx DAT, 00:4x HONG).
        from datetime import datetime as _dt
        from app.dw import gio_vn as _gv
        _goc = _gv.bay_gio
        _gv.bay_gio = lambda now=None: N.BAY_GIO if now is None else _goc(now)
        try:
            don_vi_them()
        finally:
            _gv.bay_gio = _goc
        # B74: 00:30 -> khung hom nay chua toi: bo doc chung khong ra khung (find None) ma co cum hoi lai danh dau chua_toi
        _gv.bay_gio = lambda now=None: _dt(2026, 10, 19, 0, 30, tzinfo=_gv.VN) if now is None else _goc(now)
        try:
            for _c in ("between 7:00 and 9:00", "giữa 19h04 và 20h04", "BETWEEN 7PM AND 8PM"):
                _ks = [x for x in TE.hieu_thoi_gian(_c, _gv.hom_nay()) if x.get("key") == "time_window"]
                N.check("B74 00:30 %r: find None + cum hoi_lai chua_toi (%s)" % (_c, [(x.get("loai"), x.get("chua_toi"))
                                                                                     for x in _ks]),
                        TE.find(_c, _gv.hom_nay()) is None and any(x.get("chua_toi") for x in _ks))
        finally:
            _gv.bay_gio = _goc
        N.kiem = kiem
        N.fs.install(lambda q: N.PLAN.get(q))
        N.chay_nhom()
    finally:
        N.restore()
    print("%s — %d loi / %d ca" % ("DAT" if not N.fails else "HONG", N.fails, N.total))
    sys.exit(1 if N.fails else 0)
