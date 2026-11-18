# -*- coding: utf-8 -*-
"""B65-2b luot 1 (L1) — giam bao nham tang 7 (kiem_so) truoc khi bat chan.

A. kiem_so: dem theo nhan ("25 may qua han"), tong theo nhan ("CA01: 11 566,8 phut") co tran; KHONG co hieu / ty le
   giua hai o; cot % khong cong theo nhan; "13 giờ 15 phút" che nhu gio; "≈ + so tron" chi khop TONG cot / nhan;
   dau vao rac khong vo; bang lon van nhanh.
B. Nguon con thieu: chi_ra_top.tra_loi / tra_loi_chi_so ghi cau tat dinh; synthesis.generate_analysis /
   answer_about_result ghi ban nhan dinh + ghi chu "Chi gui duoc N/M dong" cua lan gui that.
C. 35 so / 13 cau bi co o eval 9869 (ks_9869.csv), nguon tai dung tu eval_*.json 5b54a8c + snapshots MES
   (cung du lieu ky da dong): NHAM -> het co, DUNG (so la that) -> van co; dot bien (±1, ×10, doi chu so) cua
   moi so NHAM >= 100 van bi co. Thieu file -> bo qua C (in BO QUA).
D. kiem_so_chay_lai tren 5b54a8c (co log): cau con co sau sua la tap con cua truoc; so la that cu (A12 74, A19 hieu,
   H06.2 30 %, A01 80 %) van co.

Chay:  python tests/test_b65_2b_l1.py   (tu Backend). 0 Groq / MES / Redis / DB.
"""
import asyncio
import glob
import gzip
import io
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-b65-2b", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
       "PORT": "8000", "REDIS_ENABLED": "false", "DW_READ_ENABLED": "false", "DATABASE_ENABLED": "false",
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_TOKEN": "tok-b65-2b",
       "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://127.0.0.1:1"})}
for _k, _v in ENV.items():
    os.environ.setdefault(_k, _v)

import logging  # noqa: E402

logging.disable(logging.WARNING)

from app.ai import chi_ra_top as crt  # noqa: E402
from app.planner import hieu_cau as _hc  # noqa: E402

_TOOL = {"production": "san_luong", "loss_time": "dung_may", "defect": "loi", "oee": "oee"}


def _khung(cau, chi_so, chieu=None, nguyen_van=None, entity="production"):
    # Frame as the LLM would fill it for this question, validated by kiem_khung (E574).
    khung = {"loai_cau": "data"}
    if chi_so:
        khung["chi_so"] = list(chi_so)
    if chieu:
        khung["sap_xep"] = {"chieu": chieu, "nguyen_van": nguyen_van}
    return _hc.kiem_khung({"kind": "data", "tool": _TOOL.get(entity, "san_luong"), "args": {},
                           "khung": khung}, cau, {}) or {}


def _spec(mod, cau, chi_so, chieu, nguyen_van, entity="production", group_by=None):
    plan = {"khung": _khung(cau, chi_so, chieu, nguyen_van, entity)}
    if group_by:
        plan["args"] = {"group_by": list(group_by)}
    return mod.nhan_dien_tu_phieu(plan, entity)
from app.ai import groq_keys  # noqa: E402
from app.ai import kiem_so as K  # noqa: E402
from app.ai import synthesis  # noqa: E402

fails = 0
n_ca = 0


def check(name, cond, got=None):
    global fails, n_ca
    n_ca += 1
    if not cond:
        fails += 1
        print("  SAI  %s%s" % (name, ("  -> %r" % (got,))[:400] if got is not None else ""))


def la(text, nguon, q="q"):
    return [x["gia_tri"] for x in K.kiem(text, q, nguon)["so_la"]]


def co(text, gia_tri, nguon, q="q"):
    """gia_tri (dang kiem_so in ra) co nam trong so la cua text khong."""
    return gia_tri in la(text, nguon, q)


# ------------------------------------------------------------------ A. kiem_so
print("A. dem / tong theo nhan, che gio, xap xi")
pm = ([{"planned_date": "2026-07-%02d" % (1 + i % 28), "status": "Quá hạn chưa làm", "equipment": "TMS-%03d-0001" % i,
        "pm_type": "PM"} for i in range(25)]
      + [{"planned_date": "2026-07-%02d" % (1 + i % 28), "status": "Đúng hạn", "equipment": "TMS-%03d-0001" % (100 + i),
          "pm_type": "PM" if i < 35 else "BM"} for i in range(39)])
N_PM = {"rows": [pm]}
check("A1 dem theo nhan 25 / 39 khong co",
      la("Quá hạn chưa làm: **25** máy; Đúng hạn: **39** máy", N_PM) == [], la("25 máy; 39 máy", N_PM))
for bia in ("26", "24", "250", "52", "93", "390"):
    check("A1 dot bien %s van co" % bia, co("Quá hạn chưa làm: **%s** máy" % bia, bia, N_PM))

loss = []
for m, line, a, b in (("TMS-024-0001", "CA01", 1119.5, 947.1), ("TMS-022-0001", "CA01", 894.0, 485.8),
                      ("TMS-036-0001", "RA01", 977.4, 727.8), ("TMS-009-0001", "MO01", 965.1, 405.0)):
    loss.append({"equipment": m, "month": "2026-07", "lineCode": line, "loss_minutes": a, "availability_pct": 92.5})
    loss.append({"equipment": m, "month": "2026-08", "lineCode": line, "loss_minutes": b, "availability_pct": 95.25})
N_LOSS = {"rows": [loss]}
# CA01 = 1119,5 + 947,1 + 894 + 485,8 = 3446,4 ; thang 7 = 3956,0
check("A2 tong theo nhan (line) khong co", la("CA01: 3 446,4 phút; tháng 7: 3 956,0 phút", N_LOSS) == [],
      la("CA01: 3 446,4 phút; tháng 7: 3 956,0 phút", N_LOSS))
for bia in ("3 447,4", "3 445,4", "34 464", "4 346,4", "3 446,9"):
    check("A2 dot bien %s van co" % bia, co("CA01: %s phút" % bia, bia, N_LOSS))
# hieu giua hai o / hai nhan: KHONG them (to hop cap lam tap khop moi thu)
check("A3 hieu hai o (1119,5 - 947,1 = 172,4) van co", co("giảm 172,4 phút", "172,4", N_LOSS))
check("A3 hieu hai nhan CA01 - RA01 (1741,2) van co", co("hơn 1 741,2 phút", "1 741,2", N_LOSS))
check("A3 ty le hai nhan (CA01 / RA01 = 1,98) van co", co("gấp 1,98 lần", "1,98", N_LOSS))
# cot % khong cong theo nhan: Σ availability_pct cua CA01 = 375,5
check("A4 cot %% khong cong theo nhan (375,5 van co)", co("tổng 375,5", "375,5", N_LOSS))
check("A4 _cot_khong_cong", K._cot_khong_cong("availability_pct") and K._cot_khong_cong("Tỷ lệ đạt %")
      and K._cot_khong_cong("avgTactTime") and not K._cot_khong_cong("loss_minutes")
      and not K._cot_khong_cong("stock_qty"))
# cot nhan: > MAX_NHAN_COT gia tri khac nhau hoac moi dong mot gia tri (ma) -> khong dem / cong
nhieu = [{"Mã": "M%02d" % (i % 40), "Nhóm": "G%d" % (i % 3), "Số": 1000.0 * (i + 1) + 0.25} for i in range(80)]
s_g0 = sum(1000.0 * (i + 1) + 0.25 for i in range(80) if i % 3 == 0)
g0 = ("%.2f" % s_g0).replace(".", ",")
check("A5 nhan 3 gia tri -> tong theo nhan khong co", not co("G0: %s" % g0, g0, {"rows": [nhieu]}), g0)
# M00 o dong 0 va 40: 1000,25 + 41000,25 = 42000,5 — cot 40 gia tri khac nhau khong la nhan
check("A5 cot 40 gia tri khong la nhan (42000,5 van co)", co("M00: 42000,5", "42000,5", {"rows": [nhieu]}))
# so % khong khop dem / tong theo nhan (A19: "44 %" trung Σ loi RA01 = 44)
r44 = [{"lineCode": "RA01", "totalDefectQty": 33.0}, {"lineCode": "RA01", "totalDefectQty": 11.0},
       {"lineCode": "CA01", "totalDefectQty": 15.0}, {"lineCode": "CA01", "totalDefectQty": 8.0}]
check("A5 '44 %' khong khop Σ nhan 44 (van co)", co("giảm tới 44 %", "44%", {"rows": [r44]}))
check("A5 '44 lỗi' khop Σ nhan 44 (khong co)", not co("RA01: 44 lỗi", "44", {"rows": [r44]}))
check("A5 tap_hop_le gom ca tong theo nhan", 44.0 in K.tap_hop_le({"rows": [r44]}))
check("A5 MAX_NHAN_COT / MAX_TONG_NHAN", K.MAX_NHAN_COT == 30 and K.MAX_TONG_NHAN == 3000)

# che gio "HH giờ MM phút"
check("A6 13 giờ 15 phút khong co", la("Bắt đầu thực tế 13 giờ 15 phút ngày 13/10/2026", {"rows": []}) == [],
      la("Bắt đầu thực tế 13 giờ 15 phút ngày 13/10/2026", {"rows": []}))
check("A6 0 giờ 5 phút / 23 gio 59 khong co", la("lúc 0 giờ 5 phút và 23 gio 59", {"rows": []}) == [])
check("A6 giờ 25 (khong hop le) van co", co("lúc 25 giờ 15 phút", "25", {"rows": []}))
check("A6 phut 75 (khong hop le) van co", co("lúc 13 giờ 75 phút", "75", {"rows": []}))
check("A6 so luong truoc 'giờ' khong kem phut van co", co("dừng 135 giờ", "135", {"rows": []}))
check("A6 '1.234 giờ 15' khong bi che mot phan", co("dừng 1.234 giờ 15 phút", "1.234", {"rows": []}))

# xap xi + so tron: chi khop TONG cot / tong theo nhan
ton = [{"material_code": "V%03d" % i, "stock_qty": v} for i, v in enumerate([600000.0, 300000.0, 119894.26])]
N_TON = {"rows": [ton]}  # tong 1 019 894,26
check("A7 ≈ 1 020 000 (tong 1 019 894) khong co", la("tổng ≈ **1 020 000** (đơn vị)", N_TON) == [],
      la("tổng ≈ **1 020 000**", N_TON))
check("A7 khoảng 1 020 000 khong co", la("khoảng 1 020 000", N_TON) == [])
check("A7 ≈ 1 019 000 (cat chu so, lech 894 > 500) van co", co("≈ **1 019 000**", "1 019 000", N_TON))
check("A7 1 020 000 KHONG co ≈ van co", co("tổng 1 020 000", "1 020 000", N_TON))
check("A7 ≈ 1 030 000 van co", co("≈ 1 030 000", "1 030 000", N_TON))
check("A7 ≈ 10 200 000 (×10) van co", co("≈ 10 200 000", "10 200 000", N_TON))
# ≈ + so tron gan MOT O (khong phai tong) -> van co
check("A7 ≈ 300 100 gan o 300 000 (khong phai tong) van co", co("≈ 300 100", "300 100", N_TON))
check("A7 ≈ 600 000 bang dung o -> khop o (khong co)", la("≈ 600 000", N_TON) == [])
# L1b: sai so = min(nua don vi, 5 % v); >= 2 chu so co nghia khi v > 10 000
check("A7b ≈ 1 000 000 (1 chu so co nghia) van co", co("≈ 1 000 000", "1 000 000", N_TON))
check("A7b ≈ 1 100 000 (lech 80 106 > 50 000) van co", co("≈ 1 100 000", "1 100 000", N_TON))
n_nho = {"rows": [[{"Mã": "A", "Số": 3900.0}, {"Mã": "B", "Số": 580.0}]]}  # tong 4 480
check("A7b ≈ 4 500 (tong 4 480) khong co", la("khoảng 4 500", n_nho) == [], la("khoảng 4 500", n_nho))
check("A7b ≈ 4 000 (5 % v = 200 < 480) van co", co("khoảng 4 000", "4 000", n_nho))
check("A7b _tron_khop_tong sai 5 %", not K._tron_khop_tong([4480.0], 4000.0) and K._tron_khop_tong([4480.0], 4500.0))
# L1b: chi cum xap xi dung NGAY truoc so, co dau; "tâm"/"chung" khong phai xap xi
for cum in ("chừng", "tầm", "xấp xỉ", "xap xi", "khoang", "gần", "약", "about", "approximately", "around"):
    check("A7c '%s 1 020 000' khong co" % cum, la("%s 1 020 000" % cum, N_TON) == [], la("%s 1 020 000" % cum, N_TON))
check("A7c '1 020 000 정도' khong co", la("1 020 000 정도", N_TON) == [])
for cum in ("tâm", "chung", "chúng", "tam", "khoảng thời gian là", "gần đây có", "tầmxa"):
    check("A7c '%s 1 020 000' van co" % cum, co("%s 1 020 000" % cum, "1 020 000", N_TON))
check("A7 _tron_khop_tong bien", not K._tron_khop_tong([], 1000.0) and not K._tron_khop_tong([1000.0], 99.0)
      and not K._tron_khop_tong([1234.0], 1234.0 + 0.5) and K._tron_khop_tong([1234.0], 1200.0)
      and not K._tron_khop_tong([1234.0], 1300.0) and not K._tron_khop_tong([1234.0], 1234.0))

# dau vao rac / bang lon
rac = [{"a": None, "b": float("nan"), "c": float("inf"), "d": "x" * 5000, "e": {"z": [1, 2]}, "f": True},
       {"a": "L1", "b": "1.234", "c": -5, "d": "", "e": [], "f": None}, "khong-phai-dict", None, 7]
try:
    r = K.kiem("Số 5 và 1.234 và 999 777", "q", {"rows": [rac, None, "x", [None]], "nhan_dinh": [None], "van_ban": [None]})
    check("A8 rac khong vo, 999 777 van co", "999 777" in [x["gia_tri"] for x in r["so_la"]], r)
except Exception as e:  # noqa: BLE001
    check("A8 rac khong nem loi", False, repr(e))
lon = [{"L%d" % j: "N%d" % ((i + j) % 25) for j in range(8)} for i in range(2000)]
for i, r in enumerate(lon):
    r.update({"S%d" % j: float((i * 7 + j) % 1000) for j in range(25)})
t0 = time.time()
r = K.kiem("Tổng 1234,56 là bịa", "q", {"rows": [lon]})
dt = time.time() - t0
check("A9 bang 2000 dong × 8 cot nhan × 25 cot so < 3 s (%.2f s)" % dt, dt < 3.0, dt)
check("A9 so bia van co tren bang lon", "1234,56" in [x["gia_tri"] for x in r["so_la"]], r)

# ------------------------------------------------------------------ B. nguon con thieu
print("B. chi_ra_top / synthesis ghi nguon")
rows_line = [
    {"lineCode": "CA01", "lineName": "CASE", "month": "2026-07", "totalPlanQty": 15897.0, "totalActualQty": 15893.0},
    {"lineCode": "CA01", "lineName": "CASE", "month": "2026-08", "totalPlanQty": 12354.0, "totalActualQty": 10160.0},
    {"lineCode": "BA00", "lineName": "BASE", "month": "2026-07", "totalPlanQty": 28940.0, "totalActualQty": 27534.0},
    {"lineCode": "BA00", "lineName": "BASE", "month": "2026-08", "totalPlanQty": 6800.0, "totalActualQty": 6776.0},
]
K.begin()
sp = _spec(crt, "line nào giảm nhiều nhất?", ["variance_qty"], "giam", "nhiều nhất")
txt = crt.tra_loi(sp, rows_line, "vi", ky=("2026-07-01", "2026-08-31"))
check("B1 chi_ra_top tra cau co 20.758", isinstance(txt, str) and "20.758" in txt, txt)
n = K.nguon_hien_tai()
check("B1 cau tat dinh nam trong nguon van_ban", txt in n["van_ban"], n["van_ban"])
check("B1 so giam 20.758 khong co sau ghi nguon", not co(txt, "20.758", {"rows": [rows_line], **{k: n[k] for k in
                                                                             ("nhan_dinh", "van_ban")}}))
K.begin()
crt.doi_tuong_top(sp, rows_line, ky=("2026-07-01", "2026-08-31"))
check("B2 doi_tuong_top (ban noi bo 'vi') khong ghi nguon", K.nguon_hien_tai()["van_ban"] == [])
K.begin()
check("B3 tra_loi None -> khong ghi", crt.tra_loi(None, rows_line) is None and K.nguon_hien_tai()["van_ban"] == [])
sp2 = _spec(crt, "line nào bị lỗi nhiều nhất?", ["defect_count"], "giam", "nhiều nhất", "defect")
rows_loi = [{"lineCode": "MO01", "symptom": "A", "defect_count": 200}, {"lineCode": "MO01", "symptom": "B", "defect_count": 113},
            {"lineCode": "CA01", "symptom": "A", "defect_count": 15}]
txt2 = crt.tra_loi_chi_so(sp2, rows_loi, "vi") if sp2 else None
check("B4 tra_loi_chi_so ghi nguon", isinstance(txt2, str) and txt2 in K.nguon_hien_tai()["van_ban"], (sp2, txt2))
K._state.set(None)
check("B5 chua begin -> tra_loi khong vo", isinstance(crt.tra_loi(sp, rows_line, "vi", ky=("2026-07-01", "2026-08-31")),
                                                     str))

cap = {}


async def _gia(messages, max_tokens=None):
    cap["user"] = messages[-1]["content"]
    return "ok"


_goc_call, _goc_has = synthesis._groq_call, groq_keys.has_keys
synthesis._groq_call = _gia
groq_keys.has_keys = lambda: True
try:
    big = [{"material_code": "VT%05d-%s" % (i, "x" * 40), "material_name": "Vật tư số %d %s" % (i, "y" * 60),
            "stock_qty": float(100000 - i * 7), "line_stock_qty": float(i % 13), "supplier_stock_qty": float(i % 5),
            "factoryCode": "TMS"} for i in range(400)]
    K.begin()
    asyncio.run(synthesis.generate_analysis("tồn kho tháng 8/2026", big, entity="inventory",
                                            source={"factory": "TMS", "from": "2026-08-01", "to": "2026-08-31",
                                                    "entity": "inventory"}))
    m = re.search(r"Chỉ gửi được (\d+)/(\d+) dòng", cap.get("user", ""))
    check("B6 prompt bi cat (co ghi chu N/M)", bool(m), cap.get("user", "")[:200])
    if m:
        nn = K.nguon_hien_tai()
        nguon = {"rows": [big], "nhan_dinh": nn["nhan_dinh"], "van_ban": nn["van_ban"]}
        check("B6 '%s mặt hàng được hiển thị' khong co" % m.group(1),
              not co("chỉ dựa trên %s mặt hàng được hiển thị" % m.group(1), m.group(1), nguon))
        check("B6 ghi chu cua lan gui CUOI (1 ghi chu)", sum(1 for v in nn["van_ban"] if "Chỉ gửi được" in v) == 1,
              [v[:60] for v in nn["van_ban"]])
    # ghi chu N/M <= 31/12 bi che thanh ngay -> them N, M dang so
    K.begin()
    synthesis._ghi_nguon_prompt(None, "Chỉ gửi được 7/12 dòng đầu vì giới hạn độ dài", True)
    nn = K.nguon_hien_tai()
    check("B7 '7 dòng' khi ghi chu 7/12 (bi che ngay) khong co",
          not co("chỉ có 7 dòng được gửi", "7", {"rows": [], "nhan_dinh": nn["nhan_dinh"], "van_ban": nn["van_ban"]}),
          nn)
    # answer_about_result: ban nhan dinh synthesis tu tinh (z) -> nguon
    zr = [{"lineCode": "L%02d" % i, "totalPlanQty": 1000.0, "totalActualQty": 950.0 + (i % 3)} for i in range(14)]
    zr += [{"lineCode": "PR01", "totalPlanQty": 1000.0, "totalActualQty": 284.2}]
    K.begin()
    asyncio.run(synthesis.answer_about_result("tại sao đạt kế hoạch thấp vậy?", zr,
                                              source={"factory": "DJVN", "from": "2026-07-01", "to": "2026-07-31",
                                                      "entity": "production"}))
    nn = K.nguon_hien_tai()
    zm = re.search(r"z=(\d+,\d+)", " ".join(nn["van_ban"]))
    check("B8 ban nhan dinh (co z) nam trong nguon", bool(zm) and len(nn["nhan_dinh"]) >= 1, nn["van_ban"][-1:])
    if zm:
        check("B8 z = %s khong co" % zm.group(1), not co("PR01 (z = %s)" % zm.group(1), zm.group(1),
                                                        {"rows": [zr], **{k: nn[k] for k in ("nhan_dinh", "van_ban")}}))
    # Groq loi -> van khong vo, None
    async def _loi(messages, max_tokens=None):
        raise RuntimeError("groq chet")
    synthesis._groq_call = _loi
    K.begin()
    kq = asyncio.run(synthesis.generate_analysis("q", big[:5], entity="inventory"))
    check("B9 Groq loi -> None, khong vo", kq is None)
    check("B9 tieng Anh khong vo", asyncio.run(synthesis.answer_about_result("why?", big[:5], locale="en")) is None)
finally:
    synthesis._groq_call, groq_keys.has_keys = _goc_call, _goc_has

# ------------------------------------------------------------------ C. 35 so eval 9869
print("C. 35 so / 13 cau eval 9869 (nguon tai dung)")
D5 = "/home/sun_agent/sun/_data/bao_cao/deploy-5b54a8c-eval"
SNAPS = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "eval", "snapshots"),
         "/home/sun_agent/sun/Backend/tests/eval/snapshots"]
SNAP = next((p for p in SNAPS if os.path.isdir(os.path.join(p, "TMS"))), None)
EV = {}
for f in sorted(glob.glob(os.path.join(D5, "eval_*.json"))):
    try:
        for r in json.load(open(f, encoding="utf-8")).get("results") or []:
            EV[r.get("id")] = r
    except (OSError, ValueError):
        pass


def _rows(cid):
    return list(((EV.get(cid) or {}).get("raw") or {}).get("planner_result", {}).get("data") or [])


def _snap(path, query):
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "eval"))
    import mes_recorder as mr
    from urllib.parse import parse_qsl
    # Worktree co the co bo snapshots RIENG nhung thieu (sun/job: 41/77 file TMS) -> thu lan luot moi thu muc,
    # khong dung o thu muc dau tien co TMS/ (lan gop ddacdd5: thieu 6 so DT04/DT08)
    rec = None
    for d in SNAPS:
        if rec is None and os.path.isdir(os.path.join(d, "TMS")):
            mr.SNAP_DIR = d
            rec = mr._load("TMS", mr._key("TMS", path, parse_qsl(query, keep_blank_values=True)))
    if rec is None:
        return None
    d = json.loads(rec["body"])
    d = d.get("data", d) if isinstance(d, dict) else d
    return d if isinstance(d, list) else (d.get("content") or [])


def _src(fac, a, b, ent):
    return {"factory": fac, "from": a, "to": b, "entity": ent}


def _nguon(rows):
    n = K.nguon_hien_tai()
    return {"rows": [rows] + n["rows"], "nhan_dinh": n["nhan_dinh"], "van_ban": n["van_ban"]}


def _fmt(v, d, nghin=" ", tp=","):
    s = ("%." + str(d) + "f") % v
    a, _, b = s.partition(".")
    neg = a.startswith("-")
    a = a.lstrip("-")
    g = []
    while len(a) > 3:
        g.insert(0, a[-3:])
        a = a[:-3]
    g.insert(0, a)
    return ("-" if neg else "") + nghin.join(g) + (tp + b if b else "")


def _dot_bien(v, d, nghin=" ", tp=","):
    # Viet LIEN (khong tach nhom nghin): "46 820,0" bi luat tung-nhom cua B65-2a nhan vi 46 va 820,0 deu co trong bang
    # (luat cu, ngoai pham vi) — dot bien o day do phan B65-2b them (dem / tong theo nhan, xap xi).
    nghin = ""
    out = {_fmt(v + 1, d, nghin, tp), _fmt(v - 1, d, nghin, tp), _fmt(v * 10, d, nghin, tp)}
    ds = list(str(int(round(v * 10 ** d))))
    for i in range(len(ds) - 1):
        if ds[i] != ds[i + 1]:
            ds[i], ds[i + 1] = ds[i + 1], ds[i]
            out.add(_fmt(int("".join(ds)) / 10 ** d, d, nghin, tp))
            break
    return out


ket_qua = []  # (stt, gia_tri, ky_vong_co, co_that)


def ca(stt, gia_tri, doan, nguon, ky_vong_co, q="q", dot_bien=None):
    """dot_bien = (gia tri so, so le, sep nghin, sep thap phan) cho so NHAM >= 100."""
    got = co(doan, gia_tri, nguon, q)
    ket_qua.append((stt, gia_tri, ky_vong_co, got))
    check("C %s '%s' %s" % (stt, gia_tri, "van co (so la that)" if ky_vong_co else "het co (bao nham)"),
          got == ky_vong_co, la(doan, nguon, q))
    if dot_bien and not ky_vong_co:
        v, d, ng, tp = dot_bien
        for mb in sorted(_dot_bien(v, d, ng, tp)):
            check("C %s dot bien %s van co" % (stt, mb), co(doan.replace(gia_tri, mb), mb, nguon, q), la(doan.replace(
                gia_tri, mb), nguon, q))


async def _gia2(messages, max_tokens=None):
    cap["user"] = messages[-1]["content"]
    return "ok"


if len(EV) < 50 or SNAP is None:
    print("  (C) thieu eval_*.json 5b54a8c hoac snapshots -> BO QUA")
else:
    synthesis._groq_call = _gia2
    groq_keys.has_keys = lambda: True
    # B98: tai dung prompt 5b54a8c (luc cau LLM duoc ghi) — dong nhan ky + loi dan ky cua B98 lam prompt dai hon nen
    # ngan sach dong giam (73 -> 70/138) va so "73" cua cau ghi lai thanh so la that. Tat dong nhan ky de prompt
    # dung kich thuoc cu (5b54a8c khong co dong ky nao khi goi khong co `period`).
    synthesis.nhan_ky = lambda *a, **k: None
    try:
        # 11 A11 ton kho thang 8 (synthesis, bang 138 dong cat con 73)
        r11 = _rows("A11")
        K.begin()
        asyncio.run(synthesis.generate_analysis("tồn kho tháng 8/2026", r11, entity="inventory",
                                                source=_src("TMS", "2026-08-01", "2026-08-31", "inventory")))
        n11 = _nguon(r11)
        check("C 11 ghi chu 73/138 (tai dung prompt)", "Chỉ gửi được 73/138" in " ".join(n11["van_ban"]))
        ca(11, "73", "u hiện có - 73 mặt hàng được h", n11, False)
        ca(11, "73", "hỉ dựa trên 73 mặt hàng được h", n11, False)
        ca(11, "1 019 000", "ng bảng ≈ **1 019 000** (đơn v", n11, True)  # Σ 73 dong dau 1 019 894 (LLM tu cong)
        ca(11, "660 000", " tồn kho (≈ 660 000) thuộc về ", n11, True)
        # 13 A11d NXT (cat con 47/120)
        r13 = _rows("A11d")
        K.begin()
        asyncio.run(synthesis.generate_analysis("NXT tháng 8/2026", r13, entity="inventory",
                                                source=_src("TMS", "2026-08-01", "2026-08-31", "inventory")))
        ca(13, "47", ".   - Trong 47 mặt hàng được h", _nguon(r13), False)
        # 15 A12 can doi vat tu: nhan "Thiếu" = 73 (KPI), dong co Thiếu > 0 = 74 (LLM tu dem, goi sai la "đánh dấu")
        r15 = _rows("A12")
        K.begin()
        n15 = _nguon(r15)
        ca(15, "74", " trong đó **74** mã được đánh ", n15, True)
        ca(15, "74", "u”. - Trong 74 mã thiếu, **73*", n15, True)
        ca(15, "73", "mã thiếu, **73** mã vẫn còn th", n15, False)
        ca(15, "73", "cho ít nhất 73 mã còn thiếu để", n15, False)
        # 19 A16 lich bao tri: dem theo Tinh trang
        r19 = _rows("A16")
        K.begin()
        n19 = _nguon(r19)
        ca(19, "25", " chưa làm” (25 máy)**    - **T", n19, False)
        ca(19, "39", "ng hạn**: **39** máy   - Trạng", n19, False)
        ca(19, "25", "ưa làm**: **25** máy    Các má", n19, False)
        # 22 A19 so sanh thang 7 / 8: hieu va ty le LLM tu tinh (H57 a: van co)
        r22 = _rows("A19")
        from app.ai import nhan_dinh as _nd
        K.begin()
        K.ghi_nguon(nhan_dinh=_nd.nhan_dinh(r22, "production", nguon=_src("TMS", "2026-07-01", "2026-08-31",
                                                                          "production")))
        n22 = _nguon(r22)
        for g, dn in (("5 733", "** | giảm **5 733** | | **MOTO"), ("6 873", "** | giảm **6 873** | | **STAT"),
                      ("8 406", "** | giảm **8 406** | | **BASE"), ("20 758", "** | giảm **20 758** |  **Nhận"),
                      ("25%", "òn khoảng **25 %** so với thán"), ("44%", "CA01) tới **44 %** (SA01) so v")):
            ca(22, g, dn, n22, True)
        # 46 DT04 ton kho hien tai (snapshot thang 10): 145 dong, LLM chep N dong da gui + tu cong N dong
        wh = _snap("/api/rest/v1/stock-closing-report/search",
                   "factoryCode=FAC01&factoryPks=FAC01-6&month=2026-10&page=0&size=500")
        ln = _snap("/api/rest/v1/line-stock-report/search",
                   "factoryCode=FAC01&factoryPks=FAC01-6&month=2026-10&searchType=line&page=0&size=500")
        spp = _snap("/api/rest/v1/supplier-stock-report/search",
                    "factoryCode=FAC01&factoryPks=FAC01-6&month=2026-10&searchType=&page=0&size=500")
        if wh is None or ln is None or spp is None:
            print("  (C 46) thieu snapshot thang 10 -> BO QUA")
        else:
            from app.adapters.supply_service import SupplyService
            r46 = SupplyService()._view_stock(wh, ln, spp, "TMS", "tồn kho hiện tại")
            check("C 46 tai dung 145 dong", len(r46) == 145, len(r46))
            check("C 46 Σ Tồn kho 70 dong dau = 1 921 142 (so LLM viet)",
                  round(sum(r["stock_qty"] for r in r46[:70])) == 1921142)
            K.begin()
            asyncio.run(synthesis.generate_analysis("tồn kho hiện tại", r46, entity="inventory",
                                                    source=_src("TMS", "2026-10-17", "2026-10-17", "inventory")))
            mk = re.search(r"Chỉ gửi được (\d+)/145", cap.get("user", ""))
            n46 = _nguon(r46)
            # Luc eval prompt dai hon (ky mo, gio) -> N = 70; o day N theo prompt tai dung. Cung mot duong ghi chu.
            nk = mk.group(1) if mk else "70"
            ca(46, nk, "n kho** của %s mặt hàng được h" % nk, n46, False)
            ca(46, nk, "chỉ bao gồm %s dòng đầu tiên t" % nk, n46, False)
            ca(46, "1 921 142", "iển thị ≈ **1 921 142** (đơn v", n46, True)
        # 50 DT08 PO ngay 13/10 (snapshot): gio bat dau 13:15:11 + dem nhan "Hoàn thành" = 3
        po = _snap("/api/rest/v1/productionOrder/search",
                   "factoryCode=FAC01&factoryPks=FAC01-6&factoryPk=FAC01-6&from=2026-10-13&to=2026-10-13&page=0&size=500")
        if po is None:
            print("  (C 50) thieu snapshot PO 13/10 -> BO QUA")
        else:
            from app.adapters import views_service as _vs
            svc = _vs.ViewsService()

            async def _f(*a, **k):
                return po
            svc._fetch = _f
            r50 = asyncio.run(svc._schedule("TMS", {"factoryCode": "FAC01", "factoryPks": "FAC01-6"}, "2026-10-13",
                                            "2026-10-13", "Liệt kê PO đang chạy ngày 13/10/2026"))
            check("C 50 co lenh bat dau 13:15", any("T13:15" in str(r.get("actual_start")) for r in r50))
            K.begin()
            n50 = _nguon(r50)
            ca(50, "13", "đầu thực tế 13 giờ 15 phút ngà", n50, False)
            ca(50, "15", "c tế 13 giờ 15 phút ngày 13/10", n50, False)
            ca(50, "3", "àn thành: **3**   - Trễ so với", n50, False)
        # 91 H03.3 ChiRaTop "giam nhieu nhat" (cau tat dinh)
        r91 = _rows("H03.3")
        K.begin()
        t91 = crt.tra_loi(_spec(crt, "line nào giảm nhiều nhất?", ["variance_qty"], "giam", "nhiều nhất"),
                           r91, "vi", ky=("2026-07-01", "2026-08-31"))
        check("C 91 ChiRaTop tra 20.758", isinstance(t91, str) and "20.758" in t91, t91)
        ca(91, "20.758", "6.776, giảm 20.758.", _nguon(r91), False, dot_bien=(20758, 0, ".", ","))
        # 97 H10.1 dung may theo line (tong theo nhan lineCode qua 2 thang)
        r97 = _rows("H10.1")
        K.begin()
        n97 = _nguon(r97)
        for g, v, dn in (("11 566,8", 11566.8, "- **CA01**: 11 566,8 phút   - "),
                         ("4 669,8", 4669.8, "- **RA01**: 4 669,8 phút   - *"),
                         ("4 682,0", 4682.0, "- **MO01**: 4 682,0 phút   - *"),
                         ("2 912,6", 2912.6, "- **SA01**: 2 912,6 phút    Dữ")):
            ca(97, g, dn, n97, False, dot_bien=(v, 1, " ", ","))
        # 106 H06.2 nguong LLM tu dat (danh_gia.yaml rong)
        r106 = _rows("H06.2")
        K.begin()
        K.ghi_nguon(nhan_dinh=_nd.nhan_dinh(r106, "production", nguon=_src("DJVN", "2026-07-01", "2026-07-31",
                                                                           "production")))
        n106 = _nguon(r106)
        ca(106, "30%", "lệ đạt dưới 30 % (PR01) hoặc t", n106, True)
        ca(106, "95%", ") hoặc trên 95 % (ARMD, ARMA…)", n106, True)
        # 112 H14.4 "tai sao dat ke hoach thap" — answer_about_result tu tinh nhan dinh (z)
        r112 = _rows("H14.3")
        K.begin()
        asyncio.run(synthesis.answer_about_result("tại sao đạt kế hoạch thấp vậy?", r112,
                                                  source=_src("DJVN", "2026-07-01", "2026-07-31", "production")))
        n112 = _nguon(r112)
        ca(112, "2,30", "8,42 % (z = 2,30), là mức thấp", n112, False, dot_bien=(2.30, 2, "", ","))
        ca(112, "2,15", "1,98 % (z = 2,15).    Các dòng", n112, False)
        # 126 H11.2 ChiRaTop chi so "loi nhieu nhat"
        r126 = _rows("H11.2")
        K.begin()
        t126 = crt.tra_loi_chi_so(_spec(crt, "line nào bị lỗi nhiều nhất?", ["defect_count"], "giam", "nhiều nhất", "defect"),
                                  r126, "vi")
        check("C 126 ChiRaTop tra 313", isinstance(t126, str) and "313" in t126, t126)
        ca(126, "313", "ất là MO01: 313 lỗi.", _nguon(r126), False, dot_bien=(313, 0, " ", ","))
        # 134 H13.2 "tren 80 %" nguong LLM tu dat
        r134 = _rows("H13.2")
        K.begin()
        K.ghi_nguon(nhan_dinh=_nd.nhan_dinh(r134, "production", nguon=_src("TMS", "2026-08-01", "2026-08-31",
                                                                           "production")))
        ca(134, "80%", "ều đạt trên 80 % kế hoạch, tro", _nguon(r134), True)
    finally:
        synthesis._groq_call, groq_keys.has_keys = _goc_call, _goc_has
    nham = [k for k in ket_qua if not k[2]]
    dung = [k for k in ket_qua if k[2]]
    cau_nham = sorted({k[0] for k in nham if k[3]})
    print("  (C) %d so: %d NHAM (con co: %d), %d DUNG (con co: %d); cau con bao nham: %s"
          % (len(ket_qua), len(nham), sum(1 for k in nham if k[3]), len(dung), sum(1 for k in dung if k[3]), cau_nham))
    check("C du 35 so (thieu snapshot -> it hon)", len(ket_qua) == 35 or SNAP is None, len(ket_qua))
    check("C cau bao nham <= 5 / 105", len(cau_nham) <= 5, cau_nham)

# ------------------------------------------------------------------ D. kiem_so_chay_lai 5b54a8c
print("D. kiem_so_chay_lai tren 5b54a8c (truoc / sau)")
logs = sorted(glob.glob(os.path.join(D5, "log_evalbk*.txt")))
if len(EV) < 50 or not logs:
    print("  (D) thieu eval / log 5b54a8c -> BO QUA")
else:
    import subprocess
    import tempfile
    import shutil
    BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    tmp = tempfile.mkdtemp(prefix="b652b_")
    try:
        src = subprocess.run(["git", "-C", BACKEND, "show", "7a3948d:Backend/app/ai/kiem_so.py"], capture_output=True,
                             text=True, timeout=30)
        if src.returncode != 0:
            print("  (D) khong lay duoc kiem_so goc 7a3948d -> BO QUA")
        else:
            goc = os.path.join(tmp, "kiem_so_goc.py")
            with open(goc, "w", encoding="utf-8") as f:
                f.write(src.stdout)
            sys.path.insert(0, os.path.join(BACKEND, "tests", "eval"))
            import kiem_so_chay_lai as kcl
            cau = kcl.doc_cau(sorted(glob.glob(os.path.join(D5, "eval_*.json"))))
            mod_goc = kcl._nap(goc)
            from kiem_so_tong_hop import doc_log
            dong = []
            for p in logs:
                with open(p, encoding="utf-8", errors="replace") as f:
                    dong.extend(f)
            kcl.noi_log(mod_goc, cau, doc_log(dong)[0])
            truoc = {i: set(s) for i, _q, s in kcl.cham(mod_goc, cau)["chi_tiet"]}
            sau = {i: set(s) for i, _q, s in kcl.cham(K, cau)["chi_tiet"]}
            print("  (D) TRUOC %d cau co so la, SAU %d: bo %s" % (len(truoc), len(sau), sorted(set(truoc) - set(sau))))
            check("D sau la tap con cua truoc", all(i in truoc and s <= truoc[i] for i, s in sau.items()), sau)
            for i, g in (("A12", "74"), ("A19", "5 733"), ("A19", "20 758"), ("H06.2", "30%"), ("A01", "80%")):
                check("D so la that cu %s %s van co" % (i, g), g in sau.get(i, set()), sau.get(i))
            check("D bo dung cac cau NHAM da xac minh (A16, H10.1, H11.2)",
                  set(truoc) - set(sau) == {"A16", "H10.1", "H11.2"}, sorted(set(truoc) - set(sau)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "HONG", fails, n_ca))
sys.exit(1 if fails else 0)
