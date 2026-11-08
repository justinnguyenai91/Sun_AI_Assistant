# -*- coding: utf-8 -*-
"""B65-3b luot 2 — nguong gia dinh theo hoi thoai (H53) + ca 7383 (OEE 95% bao nhieu line fail), chu SP 16-17/10.

  A. phan_tich (vi / en / ko, co / khong dau, ZWSP, full-width): dat / doi / bo / xem; so nguong do MA doc
     ("95,5%", "1.200 pcs"); khong ro -> hoi lai, khong luu: 0 / am / NaN / "0.95" / OEE > 100 / "loi 50" / hai so /
     thieu chi so; dat KH 150% nhan (H54); ton kho / tact khong cham (H49 / H50); cau du lieu thuong -> None.
  B. ap_dung / chuan_luu: luu, doi, bo het, bo mot, rac trong DB, phien moi rong.
  C. Ca 7383 voi du lieu 7384 (ARMC OEE 26,6%; ARMA KH 0 TT 0 OEE null; PR01 OP 2319,91% bat thuong) x ky mo / dong /
     chua ro ky x FAC01 / DJVN1 x vi / en: ky mo khong "khong dat", "den gio co 1 line duoi 95%", 68,4 diem %,
     PR01 / ARMA neu rieng; ky dong "1 line khong dat"; moi so trong loi ⊂ kiem_so.tap_hop_le (khong tu dang ky loi).
  D. H54: nguong dat KH 150%, line 120% -> khong dat + khoang cach 30; nguong 95, line 110% -> dat + vuot 10;
     H52 them pcs; ty le loi thap_tot <= 1,5.
  E. contextvar nguong cua luot (dat_nguong_luot) + doi nha may (H53: ap moi nha may).
  F. /analyze THAT (fake ngu canh / bang cu / Groq nem loi): cau 7383 tra tren bang vua xem, 0 Groq, khong lap bang,
     luu nguong; ky dong; bo nguong; OEE 120% hoi lai khong luu; en / ko; bang khong co OEE -> hoi nha may / ky.
  G. Noi day: cot DB + ALTER, context_manager doc / ghi / giu khi ngu canh cu, analyze reset contextvar.
  H. Dot bien (ban sao trong mkdtemp) >= 5: bo H54, bo chan > 100, ky mo goi "khong dat", dem dong khong SL, nhan 0.95.

0 luot MES / Groq / DB / Redis. Chay: python tests/test_nguong_gia_dinh.py (tu Backend).
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import datetime as dt
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-b65-3b"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "false", "DW_READ_ENABLED": "false",
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tok-b65-3b", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b653b:x@127.0.0.1:1/khong_co",
}
SAVED_ENV = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

from app.dw import gio_vn  # noqa: E402
from app.ai import kiem_so as K  # noqa: E402
from app.ai import nhan_dinh as N  # noqa: E402
from app.ai import nguong_gia_dinh as G  # noqa: E402

fails = 0
n_ca = 0
_gom = None  # chay dot bien: gom ten ca sai thay vi in
_ORIG = gio_vn.bay_gio


def check(name, cond, got=None):
    global fails, n_ca
    if _gom is not None:
        if not cond:
            _gom.append(name)
        return
    n_ca += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def dat_gio(y, m, d, hh, mm):
    moc = dt.datetime(y, m, d, hh, mm, tzinfo=gio_vn.VN)
    gio_vn.bay_gio = lambda now=None: _ORIG(now if now is not None else moc)


dat_gio(2026, 10, 15, 14, 0)
KY_MO = ("2026-10-15", "2026-10-15")
KY_DONG = ("2026-09-01", "2026-09-30")

R7384 = [
    {"lineCode": "ARMA", "plan_qty": 0, "actual_qty": 0, "defect_qty": 0, "work_minutes": 0, "loss_minutes": 0,
     "operating_minutes": 0, "ideal_minutes": 0, "oa_pct": None, "op_pct": None, "oq_pct": None, "oee_pct": None},
    {"lineCode": "ARMC", "plan_qty": 1000, "actual_qty": 790, "defect_qty": 0, "work_minutes": 1980,
     "loss_minutes": 0, "operating_minutes": 1980, "ideal_minutes": 526.7, "oa_pct": 100.0, "op_pct": 26.6,
     "oq_pct": 100.0, "oee_pct": 26.6},
    {"lineCode": "PR01", "plan_qty": 500, "actual_qty": 4000, "defect_qty": 0, "work_minutes": 480,
     "loss_minutes": 0, "operating_minutes": 480, "ideal_minutes": 11135.57, "oa_pct": 100.0, "op_pct": 2319.91,
     "oq_pct": 100.0, "oee_pct": 2319.91},
]
LINE = [{"lineCode": "L1", "totalPlanQty": 200, "totalActualQty": 190, "totalDefectQty": 1},
        {"lineCode": "L2", "totalPlanQty": 1000, "totalActualQty": 500, "totalDefectQty": 15},
        {"lineCode": "L3", "totalPlanQty": 300, "totalActualQty": 360, "totalDefectQty": 0}]


def rows7384():
    return [dict(r) for r in R7384]


def so_la(text, cau, rows, nd):
    """So trong loi khong co nguon (rows + ban nhan dinh + cau hoi) — loi KHONG tu dang ky chinh no."""
    return K.kiem(text, cau, {"rows": [rows], "nhan_dinh": [nd]})["so_la"]


# ============================================================== A + B + C + D + E (chay lai duoc cho dot bien)
def chay(G, N):
    P = G.phan_tich

    def dat(c, t, n):
        k = P(c)
        return bool(k) and k.get("loai") == "dat" and any(x["chi_so"] == t and x["nguong"] == n for x in k["muc"])

    def hoi(c, ly_do=None):
        k = P(c)
        return bool(k) and k.get("loai") == "hoi_lai" and (ly_do is None or k.get("ly_do") == ly_do)

    # ---- A. lenh dat (vi / en / ko, co / khong dau)
    for c in ("đặt target OEE 95%", "nếu target OEE là 95% thì bao nhiêu line fail",
              "nếu đặt target cho OEE là 95% thì có bao nhiêu line bị fail ?", "dat target oee 95%",
              "OEE 95% có bao nhiêu line fail", "ngưỡng OEE 95", "set OEE target to 95%",
              "if the OEE target is 95%, how many lines fail?", "a 95% OEE target, how many lines fail?",
              "OEE 목표를 95%로 설정", "OEE 기준 95%면 몇 라인이 미달?", "đặt target​ OEE ９５％",
              "đặt target OEE 95 %"):
        check("A dat oee>=95: %r" % c, dat(c, "oee", {"min": 95.0}), P(c))
    check("A 'không đạt' (fail) khong bi coi la phu dinh 'không đặt'",
          dat("không đạt target OEE 95% có mấy line", "oee", {"min": 95.0})
          and dat("chưa đạt target OEE 95% có mấy line", "oee", {"min": 95.0}))
    check("A 'target lỗi 1.5%' -> defect <= 1,5", dat("target lỗi 1.5%", "defect", {"max": 1.5}), P("target lỗi 1.5%"))
    check("A 'target tỷ lệ lỗi 1,5' (ty le ro, khong %) -> defect <= 1,5",
          dat("target tỷ lệ lỗi 1,5", "defect", {"max": 1.5}))
    check("A '95,5%' -> 95,5", dat("target OEE 95,5%", "oee", {"min": 95.5}))
    check("A 'đặt target sản lượng 1.200 pcs' -> 1200 (H50)", dat("đặt target sản lượng 1.200 pcs", "san_luong",
                                                                 {"min": 1200.0}))
    check("A 'set the output target to 1200 pcs' / '1200개로 설정' -> luu",
          dat("set the output target to 1200 pcs", "san_luong", {"min": 1200.0})
          and dat("sản lượng 목표 1200개로 설정", "san_luong", {"min": 1200.0}))
    # So dem / so lon khong %, khong dong tu dat ro, khong hoi fail = cau hoi thuong ve so tuyet doi -> None (khong hoi)
    for c in ("kế hoạch target 5000 pcs hôm nay", "plan target 5000 units today", "계획 목표 5000개 오늘",
              "kế hoạch target 5000", "plan target 1200 EA", "OEE target 5000 pcs"):
        check("A so tuyet doi khong dong tu -> None: %r" % c, P(c) is None, P(c))
    # Chi so tuyet doi go ro van la nguong nguoi dung dat (H50), khong can dong tu
    check("A 'target sản lượng 1.200 pcs' -> 1200 (H50)", dat("target sản lượng 1.200 pcs", "san_luong", {"min": 1200.0}))
    check("A 'số lỗi target 50 pcs' -> max 50", dat("số lỗi target 50 pcs", "so_loi", {"max": 50.0}))
    check("A so dem + hoi fail van la cau cham", (P("target sản lượng 300 pcs thì bao nhiêu line fail") or {})
          .get("loai") == "dat")
    check("A 'target lỗi 500 ppm' -> defect_ppm <= 500", dat("target lỗi 500 ppm", "defect_ppm", {"max": 500.0}),
          P("target lỗi 500 ppm"))
    check("A 'target số lỗi 50' -> so_loi <= 50", dat("target số lỗi 50", "so_loi", {"max": 50.0}))
    check("A 'target cycle time 40 giây' -> cycle <= 40", dat("target cycle time 40 giây", "cycle", {"max": 40.0}))
    check("A H54 'target đạt kế hoạch 150%' nhan", dat("target đạt kế hoạch 150%", "plan_attainment", {"min": 150.0}))
    check("A 'target lỗi 0%' (thap_tot, 0 loi) nhan", dat("target lỗi 0%", "defect", {"max": 0.0}))
    k = P("đặt target OEE 95% và tỷ lệ lỗi 1,5%")
    check("A hai chi so mot cau", bool(k) and k["loai"] == "dat" and len(k["muc"]) == 2, k)
    check("A du_lieu: cau co nha may / ky", (P("target OEE 95% thì DJVN hôm qua bao nhiêu line fail") or {})
          .get("du_lieu") is True and (P("đặt target OEE 95%") or {}).get("du_lieu") is False)
    # B64-0: ky doc qua time_expressions (khong regex thoi gian rieng) — en/ko/vi deu nhan
    for c, mong in (("OEE target 95% this week", True), ("OEE 목표 95% 9월", True),
                    ("OEE 95% ngày 12/10 bao nhiêu line fail", True), ("OEE 95% bao nhiêu line fail", False)):
        check("A du_lieu qua time_expressions: %s" % c, (P(c) or {}).get("du_lieu") is mong)
    _src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "ai", "nguong_gia_dinh.py"), encoding="utf-8").read()
    check("A du_lieu goi time_expressions.co_thoi_gian", "_te.co_thoi_gian(" in _src)
    # ---- A. hoi lai, khong luu
    check("A OEE 0 -> hoi (bang_0)", hoi("target OEE 0%", "bang_0"))
    check("A OEE am -> hoi", hoi("target OEE -5%", "am"))
    check("A OEE 120% -> hoi (tren_100)", hoi("target OEE 120%", "tren_100"))
    check("A yield 101% -> hoi (tren_100)", hoi("target yield 101%", "tren_100"))
    check("A '0.95' khong % -> hoi (phan_so)", hoi("OEE target 0.95", "phan_so"))
    check("A 'lỗi 50' -> hoi don vi", hoi("target lỗi 50", "don_vi_loi"))
    check("A '% cho sản lượng' -> hoi don vi lech", hoi("target sản lượng 95%", "don_vi_lech"))
    check("A 'OEE 90% hay 95%' -> hoi", hoi("target OEE 90% hay 95%", "hai_so"), P("target OEE 90% hay 95%"))
    check("A thieu chi so -> hoi", hoi("nếu target là 95% thì bao nhiêu line fail", "chi_so"))
    check("A 'đặt ngưỡng OEE' thieu so -> hoi", hoi("đặt ngưỡng OEE", "gia_tri"))
    check("A NaN -> khong phai lenh dat", (P("target OEE nan") or {}).get("loai") != "dat")
    check("A '1.2.3%' -> khong doan", (P("target OEE 1.2.3%") or {}).get("loai") != "dat")
    check("A ton kho -> khong cham (H49)", (P("target tồn kho 500") or {}).get("loai") == "khong_cham")
    check("A tact -> khong cham (H50)", (P("target tact time 40") or {}).get("loai") == "khong_cham")
    # ---- A. bo / xem
    check("A bo het (vi/en/ko/khong dau)", all((P(c) or {}) == {"loai": "bo", "chi_so": None}
                                               for c in ("bỏ ngưỡng", "bo nguong", "xóa hết ngưỡng", "remove the threshold",
                                                         "clear targets", "기준 해제", "목표 삭제")))
    check("A bo mot chi so", (P("bỏ ngưỡng OEE") or {}) == {"loai": "bo", "chi_so": ["oee"]})
    check("A xem", (P("ngưỡng đang đặt là gì") or {}).get("loai") == "xem"
          and (P("what is the current threshold") or {}).get("loai") == "xem")
    # ---- A. cau du lieu thuong -> None (khong chan duong planner)
    for c in ("tổng sản lượng tháng 8/2026 của TMS", "line nào đạt kế hoạch thấp nhất?", "OEE DJVN hôm nay",
              "target sản lượng hôm nay bao nhiêu", "sản lượng so với target 5000 thế nào",
              "tỷ lệ lỗi theo line tháng 7/2026", "chia theo line thì sao?", "OEE line ARMC ngày 15/10 là 95% à",
              "", None, 12345, {"a": 1}, "target", "đừng đặt target OEE 95%", "don't set the OEE target to 95%",
              "OEE 목표를 95%로 설정하지 마"):
        check("A khong phai lenh: %r" % (c,), P(c) is None, P(c))
    # So khong sach (mu, cach, hai dau cham, khoang) -> hoi lai gia tri, khong luu so cat cut
    for c in ("target OEE 1e400%", "target OEE 9.5e1%", "target OEE 9 5%", "target OEE 9..5%", "target OEE 90-95%"):
        check("A so ban -> hoi lai: %r" % c, (P(c) or {}).get("ly_do") == "gia_tri", P(c))
    # Phu dinh lenh ghi (vi co dau / khong dau / en / ko) -> khong luu, khong xoa
    for c in ("không đặt target OEE 95%", "chưa đổi ngưỡng OEE 90%", "khong can dat target OEE 95%",
              "không bỏ ngưỡng", "chua xoa nguong", "don't remove the threshold", "OEE target should not be changed",
              "OEE 기준 삭제하지 마", "OEE 기준 95% 안 해", "khong dat target OEE 95%"):
        check("A phu dinh / nhap nhang -> None: %r" % c, P(c) is None, P(c))
    # Xin y kien ve chinh lenh ghi (vi/en/ko) -> None, khong luu / xoa
    for c in ("có nên đặt target OEE 95% không?", "OEE target 95% có hợp lý không", "should I set OEE target 95%?",
              "can we set the OEE target to 95%?", "목표 95% 설정할까요?", "bỏ ngưỡng không?", "có nên bỏ ngưỡng không",
              "tôi không nghĩ nên bỏ ngưỡng", "đặt target OEE 95% được không"):
        check("A xin y kien -> None: %r" % c, (P(c) or {}).get("loai") not in ("dat", "bo")
              and (P(c) is None or c.startswith("목표")), P(c))  # "목표 95%..." thieu chi so -> hoi lai (khong luu)
    # Ke lai qua khu -> None
    for c in ("tôi chưa từng đặt target OEE 95%", "hôm qua tôi đã đặt target OEE 95%", "I never set the OEE target to 95%",
              "I have already set OEE target 95%", "어제 OEE 목표 95%로 설정했어"):
        check("A qua khu -> None: %r" % c, P(c) is None, P(c))
    # Van la lenh: cau dieu kien / dem co dau hoi (H53), menh lenh lich su co dau hoi, dong tu dat ro thieu "target"
    for c in ("nếu đặt target cho OEE là 95% thì có bao nhiêu line bị fail ?", "OEE 기준 95%면 몇 라인이 미달?",
              "if the OEE target is 95%, how many lines fail?", "đặt giúp target OEE 95% được không?",
              "could you please set the OEE target to 95%?", "đặt kế hoạch đạt 95%", "OEE 목표 95%로 설정해 주세요"):
        check("A van la lenh dat: %r" % c, (P(c) or {}).get("loai") == "dat", P(c))
    check("A 'bỏ ngưỡng nhé' van bo", (P("bỏ ngưỡng nhé") or {}).get("loai") == "bo")
    check("A 'ngưỡng đang đặt là gì?' van xem", (P("ngưỡng đang đặt là gì?") or {}).get("loai") == "xem",
          P("ngưỡng đang đặt là gì?"))
    # Khong phu dinh nham: "không đạt" (fail) co dau / cuoi cau khong dau van la cau cham
    for c in ("target OEE 95% thì bao nhiêu line không đạt", "target OEE 95% thi bao nhieu line khong dat"):
        check("A fail khong bi coi la phu dinh: %r" % c, (P(c) or {}).get("loai") == "dat", P(c))
    t0 = time.process_time()
    check("A 20.000 ky tu -> None", P("target OEE 95% " * 1300) is None)
    P(("target OEE " + "9" * 300 + "% ")[:399])
    P("đặt target " + "OEE " * 95 + "95%")
    check("A cau dai / lap < 1 s", time.process_time() - t0 < 1.0, time.process_time() - t0)

    # ---- B. ap_dung / chuan_luu
    l95 = P("đặt target OEE 95%")
    moi = G.ap_dung({}, l95)
    check("B luu", moi == {"oee": {"min": 95.0}}, moi)
    moi2 = G.ap_dung(moi, P("target OEE 90%"))
    check("B doi", moi2 == {"oee": {"min": 90.0}}, moi2)
    x = G.xac_nhan(P("target OEE 90%"), moi, moi2, True)
    check("B xac nhan doi: 'Đã đổi', 'từ ≥ 95% thành ≥ 90%', 'bỏ ngưỡng'",
          "Đã đổi" in x and "từ ≥ 95% thành ≥ 90%" in x and "bỏ ngưỡng" in x, x)
    x = G.xac_nhan(l95, {}, moi, True)
    check("B xac nhan luu: 'Đã lưu ngưỡng anh đặt', 'mọi nhà máy', 'bỏ ngưỡng'",
          all(w in x for w in ("Đã lưu ngưỡng anh đặt", "OEE ≥ 95%", "mọi nhà máy", "“bỏ ngưỡng”")), x)
    hai = G.ap_dung(moi, P("target tỷ lệ lỗi 1,5%"))
    check("B bo mot", G.ap_dung(hai, P("bỏ ngưỡng OEE")) == {"defect": {"max": 1.5}})
    check("B bo het", G.ap_dung(hai, P("bỏ ngưỡng")) == {})
    x = G.xac_nhan(P("bỏ ngưỡng"), {}, {}, True)
    check("B bo khi chua co", "chưa có ngưỡng anh đặt" in x, x)
    check("B chuan_luu rac", G.chuan_luu({"oee": {"max": 5}, "xyz": {"min": 1}, "defect": "1.5", "oee_pct": None,
                                          "yield": {"min": "abc"}, 3: {"min": 1}}) == {})
    check("B chuan_luu ten cot -> ten chuan", G.chuan_luu({"oee_pct": {"min": 95}}) == {"oee": {"min": 95.0}})
    # DB hong / sua tay: cung luat nhu luc nhan lenh (H54 >100, lech don vi 0,95, am) -> bo
    for v in (150, 0.95, -5, 0, float("nan"), True):
        check("B chuan_luu bo OEE min %r" % (v,), G.chuan_luu({"oee": {"min": v}}) == {}, G.chuan_luu({"oee": {"min": v}}))
    check("B chuan_luu giu ty le loi 0,5% / dat KH 110%", G.chuan_luu({"defect": {"max": 0.5}}) == {"defect": {"max": 0.5}}
          and G.chuan_luu({"plan_attainment": {"min": 110}}) == {"plan_attainment": {"min": 110.0}},
          (G.chuan_luu({"defect": {"max": 0.5}}), G.chuan_luu({"plan_attainment": {"min": 110}})))
    check("B phien moi (None / {} / list) -> rong", all(G.chuan_luu(v) == {} for v in (None, {}, [], "x")))
    check("B lenh rac khong doi", G.ap_dung(moi, None) == moi and G.ap_dung(moi, {"loai": "la"}) == moi)
    check("B cau hoi lai co chu so cua nguoi dung", "120%" in G.cau_hoi_lai(P("target OEE 120%"), True)
          and "0,95" in G.cau_hoi_lai(P("OEE target 0.95"), True))

    # ---- C. ca 7383
    GD = {"oee": {"min": 95.0}}
    cau = "nếu đặt target cho OEE là 95% thì có bao nhiêu line bị fail ?"
    for nm in ("DJVN1", "FAC01"):
        rows = rows7384()
        nd = N.nhan_dinh(rows, "oee", ky=KY_MO, nha_may=nm, nguong={}, nguong_gia_dinh=GD)
        v = G.tra_loi_bang(rows, nd, ["oee"], True)
        check("C 7383 ky mo %s vi: noi dung" % nm,
              all(w in v for w in ("Kỳ đang mở", "ngưỡng anh đặt", "đến giờ có 1 line dưới 95%", "ARMC 26,6%",
                                   "cần thêm 68,4 điểm %", "Nêu riêng, không đếm", "PR01 (OEE 2.319,91%, OP 2.319,91%)",
                                   "không có sản lượng — ARMA", nm)), v)
        check("C 7383 ky mo %s: khong 'không đạt' / 'fail'" % nm, "không đạt" not in v and "fail" not in v.lower(), v)
        check("C 7383 ky mo %s: so ⊂ kiem_so" % nm, so_la(v, cau, rows, nd) == [], so_la(v, cau, rows, nd))
        ve = G.tra_loi_bang(rows, nd, ["oee"], False)
        check("C 7383 ky mo %s en" % nm,
              all(w in ve for w in ("so far 1 line below 95%", "68.4 pct points", "the threshold you set",
                                    "no output — ARMA")) and "fail" not in ve.lower(), ve)
        check("C 7383 ky mo %s en: so ⊂ kiem_so" % nm, so_la(ve, cau, rows, nd) == [])
        nd = N.nhan_dinh(rows, "oee", ky=KY_DONG, nha_may=nm, nguong={}, nguong_gia_dinh=GD)
        v = G.tra_loi_bang(rows, nd, ["oee"], True)
        check("C 7383 ky dong %s: '1 line không đạt', '0 line đạt', PR01 / ARMA rieng" % nm,
              all(w in v for w in ("1 line không đạt", "0 line đạt", "ARMC 26,6% (cần thêm 68,4 điểm %)",
                                   "PR01", "không có sản lượng — ARMA", "2026-09-01..2026-09-30")), v)
        check("C 7383 ky dong %s: so ⊂ kiem_so" % nm, so_la(v, cau, rows, nd) == [], so_la(v, cau, rows, nd))
        ve = G.tra_loi_bang(rows, nd, ["oee"], False)
        check("C 7383 ky dong %s en: '1 line fail'" % nm, "1 line fail" in ve and "0 lines pass" in ve, ve)
    rows = rows7384()
    nd = N.nhan_dinh(rows, "oee", ky=("", ""), nguong={}, nguong_gia_dinh=GD)
    v = G.tra_loi_bang(rows, nd, ["oee"], True)
    check("C chua ro ky: khong cham, chi 'dưới 95%'", "dưới 95%" in v and "không đạt" not in v
          and "Chưa rõ kỳ" in v, v)
    v = G.tra_loi_bang(rows, nd, ["oee"], True, bang_cat=True)
    check("C bang bi cat -> ghi chu 3 dong", "đã bị cắt bớt" in v and "3 dòng" in v, v)
    check("C bang khong co chi so -> ''", G.tra_loi_bang(LINE, N.nhan_dinh(LINE, "production", ky=KY_DONG,
                                                                           nguong={}, nguong_gia_dinh=GD),
                                                       ["oee"], True) == "")
    check("C nd cua bang khac -> khong dem", N.dem_theo_nguong(rows[:2], nd, "oee") is None)
    check("C rac khong nem", G.tra_loi_bang(None, None, None, True) == "" and G.tra_loi_bang([1, "x"], {}, ["oee"], True) == "")
    check("C co_chi_so", G.co_chi_so(R7384, ["oee"]) and not G.co_chi_so(LINE, ["oee"]) and not G.co_chi_so(None, ["oee"]))

    # ---- D. H54 / H48 / H52 / thap_tot
    rows = [dict(r) for r in LINE]
    nd = N.nhan_dinh(rows, "production", ky=KY_DONG, nguong={}, nguong_gia_dinh={"plan_attainment": {"min": 150}})
    l3 = next(s for s in nd["trang_thai"] if s["ten"] == "L3" and s["chi_so"] == "plan_attainment")
    check("D H54 nguong 150, L3 120% -> khong dat, khoang cach 30",
          l3["trang_thai"] == N.TT_KHONG_DAT and l3["khoang_cach"] == 30.0, l3)
    v = G.tra_loi_bang(rows, nd, ["plan_attainment"], True)
    check("D H54 loi: '3 line không đạt', 'L3 120% (cần thêm 30 điểm %', khong 'vẫn tính là đạt'",
          "3 line không đạt" in v and "L3 120% (cần thêm 30 điểm %" in v and "vẫn tính là đạt" not in v, v)
    check("D H54 so ⊂ kiem_so", so_la(v, "target đạt kế hoạch 150%", rows, nd) == [], so_la(v, "", rows, nd))
    nd = N.nhan_dinh(rows, "production", ky=KY_DONG, nguong={}, nguong_gia_dinh={"plan_attainment": {"min": 95}})
    v = G.tra_loi_bang(rows, nd, ["plan_attainment"], True)
    check("D H48 nguong 95: L3 120% dat + 'vượt kế hoạch 20% (vẫn tính là đạt)'; L1 95% dat; L2 them pcs",
          "1 line không đạt" in v and "2 line đạt" in v and "vượt kế hoạch 20% (vẫn tính là đạt)" in v
          and "thêm 450 pcs" in v, v)
    check("D H48 so ⊂ kiem_so", so_la(v, "target đạt kế hoạch 95%", rows, nd) == [], so_la(v, "", rows, nd))
    nd = N.nhan_dinh(rows, "production", ky=KY_DONG, nguong={}, nguong_gia_dinh={"defect": {"max": 1.5}})
    v = G.tra_loi_bang(rows, nd, ["defect"], True)
    check("D thap_tot loi <= 1,5: L2 3% khong dat, 'cần giảm 1,5 điểm %'",
          "1 line không đạt" in v and "L2 3% (cần giảm 1,5 điểm %)" in v and "trên" not in v.split("\n")[0][:0], v)
    nd = N.nhan_dinh(rows, "production", ky=KY_DONG, nguong={}, nguong_gia_dinh={"san_luong": {"min": 300}})
    v = G.tra_loi_bang(rows, nd, ["san_luong"], True)
    check("D H50 san luong >= 300 pcs: L1 khong dat, can them 110 pcs", "1 line không đạt — L1 190 pcs (cần thêm 110 pcs)"
          in v and "2 line đạt" in v, v)

    # ---- E. contextvar + doi nha may
    N.dat_nguong_luot({"oee": {"min": 95}})
    nd = N.nhan_dinh(rows7384(), "oee", ky=KY_DONG, nha_may="FAC01", nguong={})
    check("E contextvar ap khi khong truyen", any(s.get("nguong", {}) and s["nguong"].get("nguon") == N.NGUON_GIA_DINH
                                               for s in nd["trang_thai"]))
    nd2 = N.nhan_dinh(rows7384(), "oee", ky=KY_DONG, nha_may="DJVN1", nguong={})
    check("E H53 doi nha may: cung nguong anh dat", N.dem_theo_nguong(R7384, nd2, "oee")["nguong"]["min"] == 95)
    nd3 = N.nhan_dinh(rows7384(), "oee", ky=KY_DONG, nguong={}, nguong_gia_dinh={})
    check("E {} tuong minh -> khong dung nguong luot", not nd3["co_nguong"])
    N.dat_nguong_luot(None)
    nd = N.nhan_dinh(rows7384(), "oee", ky=KY_DONG, nguong={})
    check("E reset -> phien moi khong mang nguong", not nd["co_nguong"] and N.nguong_luot() is None)
    N.dat_nguong_luot("rac")
    check("E rac -> None", N.nguong_luot() is None)


chay(G, N)

# ============================================================== F. /analyze THAT
from fastapi.testclient import TestClient  # noqa: E402
from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache.redis_cache import cache as RC  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402


class Ctx:
    saved = {}
    updates = []
    luu_ok = True       # False = DB tat / khong phien / loi (update_context tra False)

    async def get_or_create_conversation(self, **kw):
        return 1

    async def save_message(self, **kw):
        return None

    async def get_context(self, session_id):
        return json.loads(json.dumps(Ctx.saved))

    async def update_context(self, session_id, updates):
        Ctx.updates.append(dict(updates))
        if not Ctx.luu_ok:
            return False
        Ctx.saved.update(json.loads(json.dumps(updates)))
        return True

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


class Groq:
    calls = 0

    @staticmethod
    async def chat_async(payload, timeout):
        Groq.calls += 1
        raise RuntimeError("b65-3b: khong duoc goi Groq")


MES_URLS = []


async def fake_req(method, url, *a, **kw):
    MES_URLS.append(url)
    return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


BANG = {"rows": None, "cat": False}


async def fake_last(session_id):
    return json.loads(json.dumps(BANG["rows"])) if BANG["rows"] is not None else None


async def fake_get(key):
    return BANG["cat"] if key.endswith(":last_result_cat") else None


REAL = {"has_keys": groq_keys.has_keys, "chat_async": groq_keys.chat_async, "ctx": appmod.context_manager,
        "record": history.record_exchange, "route": llm_router.route_llm, "last": RC.get_last_result,
        "get": RC.get, "req": mes_gateway.request}


async def _none(**kw):
    return None


def ask(text, saved, rows, cat=False, locale="vi"):
    Ctx.saved = json.loads(json.dumps(saved))
    Ctx.updates = []
    BANG["rows"], BANG["cat"] = rows, cat
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", "locale": locale, "session_id": "b653b"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


SV_MO = {"factory_code": "DJVN1", "last_time_from": KY_MO[0], "last_time_to": KY_MO[1], "last_entity": "oee"}
SV_DONG = dict(SV_MO, last_time_from=KY_DONG[0], last_time_to=KY_DONG[1])
try:
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    appmod.context_manager = Ctx()
    history.record_exchange = _none
    llm_router.route_llm = lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("khong duoc goi LLM"))
    RC.get_last_result = fake_last
    RC.get = fake_get
    mes_gateway.request = fake_req
    client = TestClient(appmod.app, raise_server_exceptions=False)

    cau = "nếu đặt target cho OEE là 95% thì có bao nhiêu line bị fail ?"
    code, b = ask(cau, SV_MO, R7384)
    txt = b.get("chat_text") or ""
    check("F 7383 HTTP 200", code == 200, code)
    check("F 7383: tra tren bang vua xem, khong lap bang, 0 Groq, 0 MES",
          b.get("planner_result", {}).get("data") == [] and Groq.calls == 0 and MES_URLS == []
          and (b.get("intent") or {}).get("source") == "nguong_gia_dinh", (b.get("intent"), Groq.calls, MES_URLS))
    check("F 7383: luu nguong vao ngu canh", Ctx.saved.get("nguong_gia_dinh") == {"oee": {"min": 95.0}}, Ctx.saved)
    check("F 7383 loi: da luu + dem do ma",
          all(w in txt for w in ("Đã lưu ngưỡng anh đặt", "bỏ ngưỡng", "đến giờ có 1 line dưới 95%", "ARMC 26,6%",
                                 "68,4 điểm %", "không có sản lượng — ARMA", "PR01")) and "không đạt" not in txt, txt)
    k = (b.get("kiem_so") or b.get("_kiem_so"))
    code, b = ask("đặt target OEE 95%", SV_DONG, R7384)
    txt = b.get("chat_text") or ""
    check("F ky dong: '1 line không đạt'", "1 line không đạt" in txt and Groq.calls == 0, txt)
    code, b = ask("target OEE 90%", dict(SV_DONG, nguong_gia_dinh={"oee": {"min": 95}}), R7384)
    txt = b.get("chat_text") or ""
    check("F doi nguong: 'Đã đổi', luu 90", "Đã đổi" in txt and Ctx.saved["nguong_gia_dinh"] == {"oee": {"min": 90.0}},
          (txt, Ctx.saved))
    code, b = ask("bỏ ngưỡng", dict(SV_DONG, nguong_gia_dinh={"oee": {"min": 95}}), R7384)
    check("F bo nguong: luu rong, 'Đã bỏ'", Ctx.updates == [{"nguong_gia_dinh": {}}]
          and "Đã bỏ ngưỡng anh đặt" in (b.get("chat_text") or ""), (Ctx.updates, b.get("chat_text")))
    code, b = ask("target OEE 120%", dict(SV_DONG, nguong_gia_dinh={"oee": {"min": 95}}), R7384)
    check("F OEE 120%: hoi lai, khong ghi ngu canh", Ctx.updates == [] and (b.get("decision") or {}).get("mode")
          == "clarify" and "100%" in (b.get("chat_text") or ""), (Ctx.updates, b.get("chat_text")))
    code, b = ask("if the OEE target is 95%, how many lines fail?", SV_MO, R7384, locale="en")
    txt = b.get("chat_text") or ""
    check("F en: 'Saved the threshold', 'so far 1 line below 95%'",
          "Saved the threshold you set" in txt and "so far 1 line below 95%" in txt, txt)
    code, b = ask("OEE 기준 95%면 몇 라인이 미달?", SV_MO, R7384, locale="ko")
    # BAI56 (yeu cau "day du vi/en/ko"): cau dem do ma o ko nay la tieng Han (truoc: tieng Anh).
    check("F ko: dem do ma", "95% 미만 line 1개" in (b.get("chat_text") or "")
          and Ctx.saved.get("nguong_gia_dinh") == {"oee": {"min": 95.0}}, b.get("chat_text"))
    code, b = ask("đặt target OEE 95%", dict(SV_DONG, last_entity="production"), LINE)
    txt = b.get("chat_text") or ""
    check("F bang khong co OEE: luu + hoi nha may / ky, khong doan",
          "Đã lưu" in txt and "không có số OEE" in txt and "nhà máy nào" in txt and MES_URLS == [], txt)
    code, b = ask("đặt target OEE 95%", {}, None)
    txt = b.get("chat_text") or ""
    check("F phien moi khong bang: luu + hoi", "Đã lưu" in txt and "nhà máy nào" in txt, txt)
    # H53: DB khong luu duoc -> noi that "chua luu", nguong chi ap cho cau nay (van dem do ma)
    Ctx.luu_ok = False
    code, b = ask(cau, SV_MO, R7384)
    txt = b.get("chat_text") or ""
    check("F DB loi: 'Chưa lưu được', khong 'Đã lưu', van dem",
          "Chưa lưu được ngưỡng" in txt and "Đã lưu" not in txt and "đến giờ có 1 line dưới 95%" in txt, txt)
    code, b = ask("bỏ ngưỡng", dict(SV_DONG, nguong_gia_dinh={"oee": {"min": 95}}), R7384)
    txt = b.get("chat_text") or ""
    check("F DB loi bo: 'Chưa bỏ được', khong 'Đã bỏ'", "Chưa bỏ được" in txt and "Đã bỏ" not in txt, txt)
    code, b = ask("if the OEE target is 95%, how many lines fail?", SV_MO, R7384, locale="en")
    txt = b.get("chat_text") or ""
    check("F DB loi en: 'Could not save'", "Could not save the threshold" in txt and "Saved" not in txt, txt)
    Ctx.luu_ok = True
    code, b = ask(cau, SV_MO, R7384, cat=True)
    check("F bang bi cat: ghi chu", "đã bị cắt bớt" in (b.get("chat_text") or ""), b.get("chat_text"))
    code, b = ask("ngưỡng đang đặt là gì", dict(SV_DONG, nguong_gia_dinh={"oee": {"min": 95}}), R7384)
    check("F xem", "OEE ≥ 95%" in (b.get("chat_text") or ""), b.get("chat_text"))
    check("F khong Groq / MES suot F", Groq.calls == 0 and MES_URLS == [], (Groq.calls, MES_URLS))
finally:
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    appmod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    llm_router.route_llm = REAL["route"]
    RC.get_last_result = REAL["last"]
    RC.get = REAL["get"]
    mes_gateway.request = REAL["req"]

# ============================================================== G. noi day
BE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def doc(p):
    with open(os.path.join(BE, p), encoding="utf-8") as fh:
        return fh.read()


src_app = doc("app/app.py")
check("G app: tach lenh truoc 'Chat-only path'",
      0 < src_app.find("_ngd.phan_tich(user_input)") < src_app.find("# Chat-only path: do NOT call MES"))
check("G app: analyze reset contextvar", "_nd_luot.dat_nguong_luot(None)" in src_app
      and src_app.find("_nd_luot.dat_nguong_luot(None)") < src_app.find("raw = await _analyze_impl"))
check("G app: duong planner noi xac nhan + phan dem", "_ngd2.tra_loi_bang(result, _nd" in src_app)
check("G DB: ALTER an toan", "ALTER TABLE session_contexts ADD COLUMN IF NOT EXISTS nguong_gia_dinh JSON"
      in doc("app/models/database.py"))
check("G model: cot JSON", "nguong_gia_dinh = Column(JSON, nullable=True)" in doc("app/models/conversation.py"))
from app.planner import context_manager as CM  # noqa: E402
src_cm = doc("app/planner/context_manager.py")
check("G context_manager: doc 2 cho + ghi", src_cm.count('"nguong_gia_dinh": ctx.nguong_gia_dinh or {}') == 2
      and 'ctx.nguong_gia_dinh = updates["nguong_gia_dinh"] or None' in src_cm)
# KHOAN-NHOM-0811-V7 (S2 verdict 08/11 20:35): updated_at comes from the
# SAME mocked clock as "now" (15/10 14:00 VN): 15/10 01:00 VN stored as
# UTC naive — 13h old, SAME VN day. The old expectation is unchanged.
def _upd(hours_ago):
    return (gio_vn.bay_gio() - dt.timedelta(hours=hours_ago)).astimezone(dt.timezone.utc).replace(tzinfo=None).isoformat()


cu = {"factory_code": "DJVN1", "last_entity": "oee", "nguong_gia_dinh": {"oee": {"min": 95}},
      "updated_at": _upd(CM.CONTEXT_STALE_HOURS + 5)}
con = CM._drop_if_stale(cu)
check("G ngu canh cu: giu nha may + nguong, bo chu de", con == {"factory_code": "DJVN1",
                                                               "nguong_gia_dinh": {"oee": {"min": 95}}}, con)
# Fresh same-day context (< stale hours) is kept whole. This case also
# catches the age clock: read from the raw machine clock instead of
# gio_vn.bay_gio, the mocked 15/10 stamps look ancient and it goes red.
moi = dict(cu, updated_at=_upd(1))
check("G ngu canh moi cung ngay: giu nguyen", CM._drop_if_stale(dict(moi)) == moi, CM._drop_if_stale(dict(moi)))
# Different VN day (14/10): only the threshold survives (owner rule Q5 02/11).
khac_ngay = dict(cu, updated_at=_upd(24 + CM.CONTEXT_STALE_HOURS + 5))
check("G ngu canh khac ngay VN: chi con nguong", CM._drop_if_stale(dict(khac_ngay)) == {
    "nguong_gia_dinh": {"oee": {"min": 95}}}, CM._drop_if_stale(dict(khac_ngay)))
# update_context that: DB tat -> False (app noi "chua luu"); nguoi goi cu khong doi (chi them gia tri tra ve)
import contextlib  # noqa: E402


@contextlib.asynccontextmanager
async def _db_none():
    yield None


@contextlib.asynccontextmanager
async def _db_loi():
    raise RuntimeError("db sap")
    yield None  # noqa


_goc_db = CM.get_db_session
try:
    CM.get_db_session = _db_none
    r1 = asyncio.run(CM.ContextManager().update_context("x", {"nguong_gia_dinh": {"oee": {"min": 95}}}))
    CM.get_db_session = _db_loi
    r2 = asyncio.run(CM.ContextManager().update_context("x", {"nguong_gia_dinh": {"oee": {"min": 95}}}))
finally:
    CM.get_db_session = _goc_db
check("G update_context DB tat / loi -> False", r1 is False and r2 is False, (r1, r2))
check("G update_context commit -> True", "da_luu = True" in src_cm and "return da_luu" in src_cm)
check("G nguong_gia_dinh.py chi stdlib + noi bo", all(
    l.split()[1].split(".")[0] in ("__future__", "logging", "math", "re", "unicodedata", "typing", "app")
    for l in doc("app/ai/nguong_gia_dinh.py").splitlines() if l.startswith(("import ", "from "))))
check("G eval co chuoi H7383", "id: H7383" in doc("tests/eval/cases_hoithoai.yaml"))

# ============================================================== H. dot bien
DOT_BIEN = [
    ("bo H54", N, "muc[\"dat_nguong\"] = _dat(v, n)\n",
     "muc[\"dat_nguong\"] = _dat(v, n) or bool(muc.get(\"vuot\"))\n", ("D H54",)),
    ("dem dong khong san luong", N, "        if _san_luong_0(r):\n            khong_sl.append",
     "        if False:\n            khong_sl.append", ("C 7383 ky mo",)),
    ("bo chan > 100", G, "if phan_tram and v > 100 and not so_m.get(\"vuot_100_dat\"):", "if False:",
     ("A OEE 120%",)),
    ("ky mo goi khong dat", G, "if ky_mo or not ky_ro:", "if not ky_ro:", ("C 7383 ky mo",)),
    ("nhan 0.95", G, "if phan_tram and dv is None and 0 < v <= 1:", "if False:", ("A '0.95'",)),
    ("bo hai so", G, "        if p and _hai_so(s, c[\"cuoi\"], sau):", "        if False:", ("A 'OEE 90% hay 95%'",)),
    ("bo phu dinh co dau", G, "    if _PHU_DINH_CO_DAU_RE.search(co_dau) or _PHU_DINH_RE.search(s) or",
     "    if _PHU_DINH_RE.search(s) or", ("A phu dinh / nhap nhang -> None: 'không đặt target OEE 95%'",)),
    ("bo kiem so ban", G, "    if bd and _SO_BAN_RE.search(bd.group()):\n        return _SO_BAN, None\n    return ms",
     "    return ms", ("A so ban -> hoi lai: 'target OEE 9.5e1%'",)),
    ("bo chan xin y kien", G, "        if r and r.get(\"loai\") in (\"dat\", \"bo\") and _xin_y_kien(cau):",
     "        if False:", ("A xin y kien -> None: 'có nên đặt target OEE 95% không?'",)),
    ("bo chan qua khu", G, " or _QUA_KHU_RE.search(co_dau):", ":", ("A qua khu -> None: 'hôm qua tôi đã đặt target OEE 95%'",)),
    ("chuan_luu khong kiem khoang", G, "        if c is not None and _hop_le_luu(t, c):",
     "        if c is not None:", ("B chuan_luu bo OEE min 150",)),
]


def phan_h():
    global _gom
    t = tempfile.mkdtemp(prefix="b65_3b_ng_")
    try:
        for i, (ten, mod, cu_, moi_, phai) in enumerate(DOT_BIEN):
            with open(mod.__file__, encoding="utf-8") as fh:
                goc = fh.read()
            check("H0 %s: mau co trong nguon" % ten, cu_ in goc)
            p = os.path.join(t, "db_%d.py" % i)
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(goc.replace(cu_, moi_, 1))
            spec = importlib.util.spec_from_file_location("b653b_db_%d" % i, p)
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            if mod is N:
                spec2 = importlib.util.spec_from_file_location("b653b_g_%d" % i, G.__file__)
                g2 = importlib.util.module_from_spec(spec2)
                spec2.loader.exec_module(g2)
                g2.N = m
                cap = (g2, m)
            else:
                cap = (m, N)
            _gom = []
            try:
                chay(*cap)
            finally:
                sai, _gom = _gom, None
            check("H %s -> bo kiem HONG (%s)" % (ten, "/".join(phai)),
                  all(any(s.startswith(x) for s in sai) for x in phai), sai[:6])
    finally:
        shutil.rmtree(t)
    _gom_goc = []
    globals()["_gom"] = _gom_goc
    try:
        chay(G, N)
    finally:
        globals()["_gom"] = None
    check("H9 ban goc sach", not _gom_goc, _gom_goc[:5])


phan_h()
gio_vn.bay_gio = _ORIG
for k_, v_ in SAVED_ENV.items():
    if v_ is None:
        os.environ.pop(k_, None)
    else:
        os.environ[k_] = v_
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, n_ca))
sys.exit(1 if fails else 0)
