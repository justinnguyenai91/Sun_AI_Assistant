# -*- coding: utf-8 -*-
"""B66-noi tester S1T: cố phá — dương tính giả, đầu-cuối /analyze (MES giả, lỗi 401/500), tương tác B70a (ca).
Dùng khung của test_b66_noi (MES/danh mục/giờ giả, 0 Groq, 0 MES thật). Chạy: python tests/test_b66_noi_tester.py"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
import test_b66_noi as N  # noqa: E402

ts, appmod, Groq, Planner, MES = N.ts, N.appmod, N.Groq, N.Planner, N.MES
check = N.check
KHONG_SO = r"(?:\*\*\d+\*\*|\bcó \d+ serial)"


def don_vi_them():
    f = ts.tra_loi_chua_co_cong_cu
    chan = appmod._ly_do_chan_ca
    # D1 câu sản lượng/lỗi/OEE có "máy" + khung giờ + "bao nhiêu" KHÔNG khớp dem_serial_plan -> vẫn bị chặn cả hai cổng
    for c in ("máy ép 3 từ 19h đến 20h sản lượng bao nhiêu", "line A máy 2 7h-9h có bao nhiêu lỗi",
              "máy ép 3 từ 19h đến 20h có bao nhiêu sản phẩm", "máy airleak test 1 từ 19h đến 20h OEE bao nhiêu",
              "máy airleak test 1 từ 19h đến 20h sản lượng bao nhiêu serial",
              "máy airleak test 1 từ 19h đến 20h có bao nhiêu serial lỗi",
              "máy 3 từ 8h đến 9h tỉ lệ lỗi bao nhiêu"):
        check("D1 %r khong khop dem_serial_plan" % c, ts.dem_serial_plan(c, {}) is None)
        r = f(c)
        check("D1 %r cong tool_selector van chan (%r)" % (c, r and r[0]), r is not None)
        check("D1 %r cong B70a van chan" % c, chan(c, None, {}) == "chua_co_cong_cu:khung_gio")
    # D2 rác không ném, không miễn
    for rac in (None, "", "   ", 123, ["serial"], "\ud800 máy airleak bao nhiêu serial", "a" * 30000):
        try:
            f(rac)
            chan(rac if isinstance(rac, str) else "x", None, {})
            check("D2 rac %r khong nem" % (str(rac)[:10],), True)
        except Exception as e:  # noqa: BLE001
            check("D2 rac %r nem %s" % (str(rac)[:10], e), False)
    # D3 serial KHÔNG máy + khung giờ vẫn chặn (ko/vi không dấu)
    for c in ("bao nhieu serial tu 8h den 9h", "how many serials from 8h to 9h"):
        r = f(c, "vi")
        check("D3 %r: dem_serial_plan=%r chan=%r" % (c, ts.dem_serial_plan(c, {}) is not None, r and r[0]),
              (ts.dem_serial_plan(c, {}) is not None) or r is not None)


def kiem(client):
    P = "máy airleak test 1 "
    # E1 biến thể: phải vào dem_serial (số hoặc hỏi lại), không "chưa hỗ trợ", 0 Groq/planner, không số cả ngày
    ca = [P + "từ 19h04 đến 20h04 ngày 15/10/2026 có bao nhiêu số serial",
          "MAY AIRLEAK TEST 1 TU 19H04 DEN 20H04 CO BAO NHIEU SERIAL",
          "airleak test 1 설비 19:04~20:04 시리얼 몇 개 올라갔어?",
          "에어리크 테스트 1 설비 19:04부터 20:04까지 시리얼 몇 개 올라갔어",
          P + "từ 23h đến 1h sáng có bao nhiêu serial",
          P + "từ 20h đến 19h có bao nhiêu serial",
          P + "từ 25h đến 26h có bao nhiêu serial"]
    for i, c in enumerate(ca):
        code, b, txt, src = N.hoi(client, c, "t%d" % i)
        check("E1.%d %r vao dem_serial, 200, khong 'chua ho tro' (%s %s %.70s)" % (i, c[:28], code, src, txt),
              code == 200 and src == "dem_serial" and "chưa hỗ trợ" not in txt and "not support" not in txt
              and Groq.goi == 0 and not Planner.requests)
    # E1k tiếng Hàn: đếm 3 (dữ liệu giả có 3 dòng 19:04-20:04 ngày 19/10)
    code, b, txt, src = N.hoi(client, ca[2], "tk")
    check("E1k ko dem ra 3 (%.80s)" % txt, "**3**" in txt)
    # E2 khung vắt ngày / ngược / ngoài khoảng KHÔNG ra số (hỏi lại)
    for i, c in enumerate(ca[4:]):
        code, b, txt, src = N.hoi(client, c, "tv%d" % i)
        check("E2.%d %r khong ra so (%.70s)" % (i, c[:30], txt), re.search(KHONG_SO, txt) is None)
    # E3 tương tác B70a: câu nêu ca -> không ra số cả ngày (ca_chua_tach clarify / chặn)
    for i, c in enumerate(("ca đêm máy airleak test 1 bao nhiêu serial", "ca sáng máy airleak test 1 có bao nhiêu serial",
                           P + "từ 19h đến 20h ca đêm có bao nhiêu serial",
                           "số lượng serial của máy airleak test 1 trong ca đêm qua")):
        code, b, txt, src = N.hoi(client, c, "tc%d" % i)
        check("E3.%d %r khong ra so ca ngay (%s %s %.70s)" % (i, c[:30], code, src, txt),
              code == 200 and re.search(KHONG_SO, txt) is None and MES["goi"] == 0)
    # E4 đối chứng: sản lượng/lỗi có máy + khung giờ + bao nhiêu -> chặn, không số, không planner
    for i, c in enumerate(("máy ép 3 từ 19h đến 20h sản lượng bao nhiêu", "line A máy 2 7h-9h có bao nhiêu lỗi",
                           P + "từ 19h đến 20h có bao nhiêu serial lỗi")):
        code, b, txt, src = N.hoi(client, c, "tf%d" % i)
        check("E4.%d %r van chan (%s %s %.60s)" % (i, c[:30], code, src, txt),
              code == 200 and src == "chua_co_cong_cu" and not Planner.requests and MES["goi"] == 0
              and not (b.get("planner_result") or {}).get("data"))
    # E5 máy lạ -> không số
    code, b, txt, src = N.hoi(client, "máy xyz lạ 77 từ 19h đến 20h có bao nhiêu serial", "tl")
    check("E5 may la khong ra so (%s %.70s)" % (src, txt), code == 200 and re.search(KHONG_SO, txt) is None)
    # E6 MES lỗi 401/500 -> không 500, không bịa số
    goc = N.fetch
    for ma in (401, 500):
        async def hong(self_or_f, *a, **k):
            MES["goi"] += 1
            raise RuntimeError("HTTP %d" % ma)
        N.fetch = hong
        code, b, txt, src = N.hoi(client, "máy airleak test 1 từ lúc 19h04 đến 20h04 có bao nhiêu số serial lên hệ thống",
                                  "te%d" % ma)
        check("E6 MES %d -> khong 500, khong so (%s %s %.70s)" % (ma, code, src, txt),
              code == 200 and re.search(KHONG_SO, txt) is None and "chưa hỗ trợ" not in txt)
        check("E6 MES %d that su duoc goi (loi that)" % ma, MES["goi"] >= 1)
    N.fetch = goc


if __name__ == "__main__":
    import logging

    logging.disable(logging.CRITICAL)
    N.install()
    try:
        don_vi_them()
        N.kiem = kiem
        N.chay_nhom()
    finally:
        N.restore()
    print("%s — %d loi / %d ca" % ("DAT" if not N.fails else "HONG", N.fails, N.total))
    sys.exit(1 if N.fails else 0)
