# -*- coding: utf-8 -*-
"""B65-1 luot 2 — ban nhan dinh chung (app/ai/nhan_dinh.py): danh gia do MA tinh, LLM chi dien dat.

  A. nhan_dinh: bang ca — ky dong, ky mo (gia gio_vn.bay_gio), OP 100,004 va 130, so am, thieu nguong (YAML that
     `nguong: {}`), nguong YAML tiem gia, bang vat tu / lich (khong co chi so), bang 1 line, bang nhieu dong / line,
     dau vao rac (rong, None, chuoi, cot thieu, > 100) -> khong nem loi; thu tu trang thai
     bat thuong > ky dang mo > khong co nguong > dat / khong dat; xep hang chi khi >= 2 line, moi line 1 dong.
  B. van_ban <= 1500 ky tu ca voi bang 500 dong toan bat thuong; co so tong Σ/Σ; ky mo -> "tinh den", khong "uoc tinh".
  C. Nam duong ra CUNG so: generate_analysis (gia has_keys + _groq_call, bat messages), answer_about_result,
     chi_ra_top.tra_loi, khung_tra_loi.cau_du_phong (BAI 49), generate_insights. Prompt khong "Muc tieu KPI", "khuyen nghi", "8D",
     "tinh toan khi can"; co tong Σ/Σ.
  D. Grep gac: 0 DEFAULT_KPI_TARGETS / KPI_TARGETS_JSON / get_kpi_targets trong app/.

0 luot MES / Groq. Chay: python tests/test_nhan_dinh_chung.py (tu Backend).
"""
import asyncio
import datetime as dt
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

# app.app can bien moi truong toi thieu de nap (khong mo ket noi nao: Redis / DB tat)
ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-b65", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
       "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "false", "DW_READ_ENABLED": "false",
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
       "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b65:x@127.0.0.1:1/khong_co"}
for _k, _v in ENV.items():
    os.environ.setdefault(_k, _v)

from app.dw import gio_vn  # noqa: E402
from app.ai import kiem_so as K_  # noqa: E402
from app.ai import nhan_dinh as N  # noqa: E402
from app.ai import synthesis as S  # noqa: E402
from app.ai import chi_ra_top as CRT  # noqa: E402
from app.planner import chi_so as C  # noqa: E402
from app.planner.metrics_insights import InsightsGenerator, MetricsComputer  # noqa: E402

fails = 0
n_ca = 0
_ORIG = gio_vn.bay_gio


def check(name, cond, got=None):
    global fails, n_ca
    n_ca += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def dat_gio(y, m, d, hh, mm):
    moc = dt.datetime(y, m, d, hh, mm, tzinfo=gio_vn.VN)
    gio_vn.bay_gio = lambda now=None: _ORIG(now if now is not None else moc)


def tt(nd, ten, cs):
    return [s["trang_thai"] for s in nd["trang_thai"] if s["ten"] == ten and s["chi_so"] == cs]


dat_gio(2026, 10, 14, 10, 15)   # hom nay VN = 14/10
KY_DONG = ("2026-09-01", "2026-09-30")
KY_MO = ("2026-10-01", "2026-10-14")

# Bang theo line, moi line 1 dong; so le de trung binh cong % khac Σ/Σ
LINE = MetricsComputer.enrich_rows([
    {"lineCode": "L1", "totalPlanQty": 200, "totalActualQty": 190, "totalDefectQty": 19},
    {"lineCode": "L2", "totalPlanQty": 1000, "totalActualQty": 500, "totalDefectQty": 5},
    {"lineCode": "L3", "totalPlanQty": 300, "totalActualQty": 330, "totalDefectQty": 0},
])
TONG_DAT = round(1020 / 1500 * 100, 2)   # 68.0 — trung binh cong % la (95 + 50 + 110) / 3 = 85

# ------------------------------------------------------------------ A. nhan_dinh
nd = N.nhan_dinh([dict(r) for r in LINE], "production", ky=KY_DONG)
check("A ky dong: khong ky mo", nd["ky_mo"] is False and nd["tinh_den"] is None, nd)
check("A tong ty le dat = Σ/Σ", nd["tong"]["plan_attainment"]["gop"]
      and nd["tong"]["plan_attainment"]["gia_tri"] == TONG_DAT, nd["tong"].get("plan_attainment"))
check("A tong KHAC trung binh cong %", TONG_DAT != round((95 + 50 + 110) / 3, 2))
check("A YAML that nguong {} -> moi trang thai 'khong co nguong'",
      nd["trang_thai"] and all(s["trang_thai"] == N.TT_KHONG_NGUONG for s in nd["trang_thai"]), nd["trang_thai"][:3])
check("A nap_nguong that = {}", N.nap_nguong() == {})
xh = {x["chi_so"]: x for x in nd["xep_hang"]}
check("A xep hang ty le dat: cao L3 110, thap L2 50",
      xh.get("plan_attainment", {}).get("cao_nhat") == [("L3", 110.0)]
      and xh["plan_attainment"]["thap_nhat"] == [("L2", 50.0)], xh.get("plan_attainment"))

# Ky mo: trang thai "ky dang mo", tinh den 10:15, khong xu huong
nd_mo = N.nhan_dinh([dict(r) for r in LINE], "production", ky=KY_MO)
check("A ky mo: co, tinh den 10:15 ngay 2026-10-14",
      nd_mo["ky_mo"] and nd_mo["tinh_den"] == "10:15" and nd_mo["ngay"] == "2026-10-14", nd_mo)
check("A ky mo: moi trang thai 'ky dang mo'", all(s["trang_thai"] == N.TT_KY_MO for s in nd_mo["trang_thai"]))
check("A ky mo: van tinh tong (tien do)", nd_mo["tong"]["plan_attainment"]["gia_tri"] == TONG_DAT)
nd_mo2 = N.nhan_dinh([dict(r) for r in LINE], "production", nguon={"from": "2026-10-14", "to": "2026-10-14"})
check("A ky mo lay tu nguon khi khong co ky", nd_mo2["ky_mo"] is True)

# OP 100,004 (tron = 100 -> khong bat thuong) va 130 (bat thuong), so am; ky mo van thua bat thuong
OEE = [
    {"line": "L1", "op_pct": 100.004, "oee_pct": 80, "oa_pct": 90, "oq_pct": 99},
    {"line": "L2", "op_pct": 130, "oee_pct": 101.5, "oa_pct": 90, "oq_pct": 99},
    {"line": "L3", "op_pct": "95,5", "oee_pct": -3, "oa_pct": 90, "oq_pct": 99},
]
for ky_, ten_ky, tt_thuong in ((KY_DONG, "dong", N.TT_KHONG_NGUONG), (KY_MO, "mo", N.TT_KY_MO)):
    o = N.nhan_dinh([dict(r) for r in OEE], "oee", ky=ky_)
    check("A %s OP 100,004 -> %s" % (ten_ky, tt_thuong), tt(o, "L1", "op") == [tt_thuong], tt(o, "L1", "op"))
    check("A %s OP 130 -> bat thuong" % ten_ky, tt(o, "L2", "op") == [N.TT_BAT_THUONG])
    check("A %s OEE 101,5 -> bat thuong" % ten_ky, tt(o, "L2", "oee") == [N.TT_BAT_THUONG])
    check("A %s OEE am -> bat thuong" % ten_ky, tt(o, "L3", "oee") == [N.TT_BAT_THUONG])
    check("A %s OP chuoi '95,5' doc duoc" % ten_ky, tt(o, "L3", "op") == [tt_thuong])
    xo = {x["chi_so"]: x for x in o["xep_hang"]}
    check("A %s xep hang OP bo gia tri bat thuong (khong co L2 130)" % ten_ky,
          "L2" not in [n for n, _ in xo.get("op", {}).get("cao_nhat", [])], xo.get("op"))
    check("A %s OEE chi co cot %% -> khong gop, khong trung binh" % ten_ky,
          o["tong"]["oee"]["gop"] is False and o["tong"]["oee"]["gia_tri"] is None, o["tong"].get("oee"))

# Nguong YAML tiem gia: dat / khong dat; nha may rieng thang '*'; nguong sai kieu -> khong co nguong
NG = {"*": {"plan_attainment": {"min": 95}}, "FAC01": {"plan_attainment": {"min": 60}},
      "DJVN1": {"plan_attainment": {"min": "abc"}, "defect": {"min": 1, "max": 2}}}
o = N.nhan_dinh([dict(r) for r in LINE], "production", ky=KY_DONG, nha_may="TMS", nguong=NG)
check("A nguong '*' 95: L1 95 dat, L2 50 khong dat, L3 110 dat",
      (tt(o, "L1", "plan_attainment"), tt(o, "L2", "plan_attainment"), tt(o, "L3", "plan_attainment"))
      == ([N.TT_DAT], [N.TT_KHONG_DAT], [N.TT_DAT]) and o["co_nguong"])
check("A nguong: chi so khong co nguong van 'khong co nguong'", tt(o, "L1", "defect") == [N.TT_KHONG_NGUONG])
o = N.nhan_dinh([dict(r) for r in LINE], "production", ky=KY_DONG, nguon={"factory": "FAC01"}, nguong=NG)
check("A nguong rieng FAC01 60 thang '*'", tt(o, "L2", "plan_attainment") == [N.TT_KHONG_DAT]
      and tt(o, "L1", "plan_attainment") == [N.TT_DAT])
o = N.nhan_dinh([dict(r) for r in LINE], "production", ky=KY_DONG, nha_may="DJVN1", nguong=NG)
check("A nguong DJVN1 rac (chuoi / ca min lan max) -> khong co nguong (khong lui '*' sai)",
      tt(o, "L2", "defect") == [N.TT_KHONG_NGUONG], tt(o, "L2", "defect"))
o = N.nhan_dinh([dict(r) for r in LINE], "production", ky=KY_MO, nha_may="TMS", nguong=NG)
check("A ky mo thang nguong", all(s["trang_thai"] == N.TT_KY_MO for s in o["trang_thai"]))
o = N.nhan_dinh([dict(r) for r in OEE], "oee", ky=KY_DONG, nguong={"*": {"op": {"min": 90}}})
check("A bat thuong thang nguong", tt(o, "L2", "op") == [N.TT_BAT_THUONG] and tt(o, "L1", "op") == [N.TT_DAT])

# Bang vat tu / lich: khong chi so -> rong, van_ban ""
VT = [{"material_code": "A1", "required_qty": 10, "available_qty": 4, "shortage_qty": 6, "Đủ %": 40}]
LICH = [{"po_no": "WO1", "planned_start": "2026-10-01 08:00", "po_progress_percent": 50}]
for ten, b in (("vat tu", VT), ("lich", LICH)):
    o = N.nhan_dinh(b, "supply", ky=KY_DONG)
    check("A bang %s: khong tong, khong trang thai, van_ban rong" % ten,
          not o["tong"] and not o["trang_thai"] and N.van_ban(o, True) == "", o)

# Bang 1 line; bang nhieu dong / line -> khong xep hang
o = N.nhan_dinh([dict(LINE[0])], "production", ky=KY_DONG)
check("A 1 line: khong xep hang, van co tong", not o["xep_hang"] and o["tong"]["plan_attainment"]["gia_tri"] == 95.0)
NHIEU = MetricsComputer.enrich_rows([
    {"lineCode": "L1", "date": "2026-09-01", "totalPlanQty": 200, "totalActualQty": 190},
    {"lineCode": "L1", "date": "2026-09-02", "totalPlanQty": 1000, "totalActualQty": 500},
    {"lineCode": "L2", "date": "2026-09-01", "totalPlanQty": 300, "totalActualQty": 330},
    {"lineCode": "L2", "date": "2026-09-02", "totalPlanQty": 7, "totalActualQty": 3},
])
o = N.nhan_dinh([dict(r) for r in NHIEU], "production", ky=KY_DONG)
check("A nhieu dong / line: khong xep hang", not o["xep_hang"] and o["khoa_xep_hang"] is None)
o = N.nhan_dinh([{"model": "M1", "totalPlanQty": 10, "totalActualQty": 9},
                 {"model": "M2", "totalPlanQty": 10, "totalActualQty": 4}], "production", ky=KY_DONG)
check("A xep hang theo model (moi model 1 dong)", o["xep_hang"] and o["xep_hang"][0]["khoa"] == "model"
      and o["xep_hang"][0]["cao_nhat"] == [("M1", 90.0)], o["xep_hang"])

# Xu huong: theo ngay, Σ/Σ moi nua; chu "tang / giam / di ngang", khong "cai thien"
XU = MetricsComputer.enrich_rows([
    {"date": "2026-09-0%d" % d, "totalPlanQty": 100, "totalActualQty": a} for d, a in ((1, 90), (2, 92), (3, 60), (4, 58))])
o = N.nhan_dinh([dict(r) for r in XU], "production", ky=KY_DONG)
check("A xu huong giam 91 -> 59", o["xu_huong"] and o["xu_huong"]["huong"] == "giảm"
      and o["xu_huong"]["dau"] == 91.0 and o["xu_huong"]["cuoi"] == 59.0, o["xu_huong"])
o = N.nhan_dinh([dict(r) for r in XU], "production", ky=KY_MO)
check("A xu huong: ky mo -> khong noi", o["xu_huong"] is None)
o = N.nhan_dinh([{"date": "2026-09-0%d" % d, "plan_attainment_percent": v} for d, v in ((1, 90), (2, 80), (3, 70))],
                "production", ky=KY_DONG)
check("A xu huong: chi cot % -> khong gop -> khong noi", o["xu_huong"] is None)

# Dau vao rac: khong nem loi
RAC = [None, [], "abc", 5, [None, 1, "x"], [{}], [{"lineCode": None}],
       [{"lineCode": "L1", "totalPlanQty": "abc", "totalActualQty": None, "plan_attainment_percent": "x"}],
       [{"lineCode": "L1", "plan_attainment_percent": 250}, {"lineCode": "L2", "plan_attainment_percent": -5}],
       [{"lineCode": "L1", "totalPlanQty": float("nan"), "totalActualQty": float("inf"), "oee_pct": float("nan")}],
       [{"lineCode": {"x": 1}, "op_pct": [1]}, {"lineCode": "L2", "op_pct": True}]]
for i, b in enumerate(RAC):
    try:
        o = N.nhan_dinh(b, None, ky=("x", None), nguon="rac", nguong="rac")
        # tran VAN_BAN_TOI_DA ap cho TUNG ban (vi / en), khong cho tong hai ban (BAI 56 v5b: hau to theo thanh phan)
        vs = (N.van_ban(o, True), N.van_ban(o, False))
        ok = isinstance(o, dict) and all(isinstance(v, str) and len(v) <= N.VAN_BAN_TOI_DA for v in vs)
    except Exception as e:  # noqa: BLE001
        ok, o = False, "LOI %r" % e
    check("A rac #%d khong nem loi" % i, ok, o)
o = N.nhan_dinh([{"lineCode": "L1", "plan_attainment_percent": 250}, {"lineCode": "L2", "plan_attainment_percent": -5}],
                "production", ky=KY_DONG)
check("A ty le dat 250 khong bat thuong (vuot ke hoach that), -5 bat thuong",
      tt(o, "L1", "plan_attainment") == [N.TT_KHONG_NGUONG] and tt(o, "L2", "plan_attainment") == [N.TT_BAT_THUONG])
check("A van_ban(None) / van_ban(rac) -> ''", N.van_ban(None) == "" and N.van_ban("x", False) == "")

# Ca bien (docs/ca-bien-thuong-gap.md): ten truoc NaN roi qua ten sau; Decimal la so; int qua lon; ranh UTC/VN
from decimal import Decimal  # noqa: E402
o = N.nhan_dinh([{"line": "L1", "oa_pct": float("nan"), "availability_pct": 88},
                 {"line": "L2", "oa_pct": "rac", "availability_pct": Decimal("91.5")}], "oee", ky=KY_DONG)
check("A oa_pct NaN/rac roi qua availability_pct (ke ca Decimal)",
      [s["gia_tri"] for s in o["trang_thai"] if s["chi_so"] == "oa"] == [88.0, 91.5], o["trang_thai"])
o = N.nhan_dinh([{"lineCode": "L1", "totalPlanQty": Decimal("200"), "totalActualQty": Decimal("190")},
                 {"lineCode": "L2", "totalPlanQty": 10 ** 400, "totalActualQty": 5}], "production", ky=KY_DONG)
check("A int 10**400 -> khong gop (khong nem loi), L1 Decimal 95",
      o["tong"]["plan_attainment"]["gop"] is False and tt(o, "L1", "plan_attainment") == [N.TT_KHONG_NGUONG]
      and [s["gia_tri"] for s in o["trang_thai"] if s["ten"] == "L1"] == [95.0], o)
for utc_h, mo in ((16, True), (17, True), (22, True), (23, False)):
    # 16:59 UTC = 23:59 VN 30/09 (mo); 17:00 UTC = 00:00 VN 01/10 va 22:00 UTC = 05:00 VN: ngay SX 30/09 con chay
    # toi 06:00 (B65-3d L2 vong 2) -> van MO; 23:00 UTC = 06:00 VN 01/10 -> ky thang 9 da dong
    moc = dt.datetime(2026, 9, 30, utc_h, 59 if utc_h == 16 else 0, tzinfo=dt.timezone.utc)
    gio_vn.bay_gio = lambda now=None, m=moc: _ORIG(now if now is not None else m)
    o = N.nhan_dinh([dict(r) for r in LINE], "production", ky=("2026-09-01", "2026-09-30"))
    check("A ranh UTC %02d:xx 30/09 -> ky thang 9 mo=%s" % (utc_h, mo), o["ky_mo"] is mo, o["ky_mo"])
dat_gio(2026, 10, 14, 10, 15)

# ------------------------------------------------------------------ B. van_ban
SO_VN = "68"   # 1020/1500 = 68 tron
vb = N.van_ban(N.nhan_dinh([dict(r) for r in LINE], "production", ky=KY_DONG), True)
check("B co tong Σ/Σ (Σthực tế 1.020 ÷ Σkế hoạch 1.500 = 68%)", "Σthực tế 1.020 ÷ Σkế hoạch 1.500 = 68%" in vb, vb)
check("B khong co nguong -> noi 'không có ngưỡng', khong 'đạt KPI'", "không có ngưỡng" in vb and "đạt KPI" not in vb)
check("B khong chu 'trung bình', 'cải thiện', 'khuyến nghị'",
      not any(w in vb.lower() for w in ("trung bình", "cải thiện", "khuyến nghị")), vb)
vb_mo = N.van_ban(N.nhan_dinh([dict(r) for r in LINE], "production", ky=KY_MO), True)
check("B ky mo: 'tính đến 10:15 ngày 2026-10-14', khong 'ước tính'",
      "tính đến 10:15 ngày 2026-10-14" in vb_mo and "ước tính" not in vb_mo and "kỳ đang mở" in vb_mo, vb_mo)
vb_en = N.van_ban(N.nhan_dinh([dict(r) for r in LINE], "production", ky=KY_MO), False)
check("B en: 'up to 10:15 on 2026-10-14', Σactual 1,020", "up to 10:15 on 2026-10-14" in vb_en
      and "Σactual 1,020 ÷ Σplan 1,500 = 68%" in vb_en, vb_en)
LON = [{"lineCode": "LINE-%03d" % i, "op_pct": 150 + i, "oee_pct": -i - 1, "plan_attainment_percent": i,
        "totalPlanQty": 100, "totalActualQty": i} for i in range(500)]
for vi in (True, False):
    for ky_ in (KY_DONG, KY_MO):
        for ng in (None, {"*": {"plan_attainment": {"min": 95}}}):
            v = N.van_ban(N.nhan_dinh([dict(r) for r in LON], "production", ky=ky_, nguong=ng), vi)
            check("B 500 dong bat thuong vi=%s ky=%s nguong=%s: <= 1500 ky tu (%d)" % (vi, ky_[1], bool(ng), len(v)),
                  0 < len(v) <= 1500, len(v))
v = N.van_ban(N.nhan_dinh([dict(r) for r in LINE], "production", ky=KY_DONG, nha_may="TMS", nguong=NG), True)
check("B nguong tiem: '1 dòng không đạt (L2 50%)'", "1 dòng không đạt (L2 50%)" in v, v)

# ------------------------------------------------------------------ C. nam duong cung so
MSGS = []


async def gia_groq(messages, max_tokens=None):
    MSGS.append(messages)
    return "nhan xet gia"

S.groq_keys.has_keys = lambda: True
S._groq_call = gia_groq
S.SYNTHESIS_ENABLED = True

CAM = ("Mục tiêu KPI", "KPI targets", "khuyến nghị", "8D", "5-Why", "tính toán khi cần", "compute when needed",
       "ước tính", "uoc tinh", "likely finish", "2-3 khuyến nghị", "(TB)")


def prompt_sach(tag, msgs, can_co, bo_qua=()):
    # QA: muc mo phong "TINH TOAN ... roi moi khuyen nghi" giu lai co TODO B65-3 (chi khi nguoi dung hoi mo phong)
    full = "\n".join(m["content"] for m in msgs)
    co_cam = [w for w in CAM if w in full and w not in bo_qua]
    check("C %s: prompt khong %s" % (tag, co_cam), not co_cam, co_cam)
    for w in can_co:
        check("C %s: prompt co %r" % (tag, w), w in full, full[-1500:])


for ky_, tag in ((KY_DONG, "dong"), (KY_MO, "mo")):
    for loc in ("vi", "en"):
        MSGS.clear()
        src = {"factory": "FAC01", "from": ky_[0], "to": ky_[1], "entity": "production"}
        r = asyncio.run(S.generate_analysis("tình hình sản xuất", [dict(x) for x in LINE], "production", loc,
                                            source=src))
        can = ["Σthực tế 1.020 ÷ Σkế hoạch 1.500 = 68%"] if loc == "vi" else ["Σactual 1,020 ÷ Σplan 1,500 = 68%"]
        if ky_ is KY_MO:
            can.append("tính đến 10:15 ngày 2026-10-14" if loc == "vi" else "up to 10:15 on 2026-10-14")
        check("C generate_analysis %s %s goi LLM 1 lan" % (tag, loc), r == "nhan xet gia" and len(MSGS) == 1)
        if MSGS:
            prompt_sach("generate_analysis %s %s" % (tag, loc), MSGS[0], can)
        # Ban nhan dinh app.py da tinh duoc dung lai, khong tinh lai
        MSGS.clear()
        asyncio.run(S.generate_analysis("x", [dict(x) for x in LINE], "production", loc, source=src,
                                        nhan_dinh=N.nhan_dinh([dict(x) for x in LINE], "production", ky=ky_)))
        if MSGS:
            check("C generate_analysis %s %s: nhan_dinh truyen vao duoc dung" % (tag, loc),
                  all(w in MSGS[0][1]["content"] for w in can))
        MSGS.clear()
        r = asyncio.run(S.answer_about_result("sao vậy?", [dict(x) for x in LINE], loc, source=src))
        check("C answer_about_result %s %s goi LLM" % (tag, loc), r == "nhan xet gia" and len(MSGS) == 1)
        if MSGS:
            prompt_sach("answer_about_result %s %s" % (tag, loc), MSGS[0], can, bo_qua=("khuyến nghị",))
            check("C answer_about_result %s %s: user message khong 'khuyến nghị'" % (tag, loc),
                  "khuyến nghị" not in MSGS[0][1]["content"])
# System prompt: ba gach phan cu da bo
for p in (S.SYSTEM_PROMPT_VI, S.SYSTEM_PROMPT_EN):
    check("C system prompt khong 'đạt/không đạt' / 'passes/fails' / 'recommendations'",
          not any(w in p for w in ("đạt/không đạt", "passes/fails", "recommendations", "tốt nhất, kém nhất")), p[:300])
check("C system prompt VI co 'BẢN NHẬN ĐỊNH'", "BẢN NHẬN ĐỊNH" in S.SYSTEM_PROMPT_VI)
check("C QA prompt khong 8D / tinh toan khi can",
      not any(w in S.QA_SYSTEM_PROMPT_VI + S.QA_SYSTEM_PROMPT_EN for w in ("8D", "5-Why", "tính toán khi cần",
                                                                           "compute when needed")))
# Ghi chu ky mo giu chuoi B61, bo du bao
n = S._open_period_note({"from": "2026-10-01", "to": "2026-10-31"}, True) or ""
check("C _open_period_note: giu 'tinh den 10:15 ngay 2026-10-14', bo 'uoc tinh'",
      "tinh den 10:15 ngay 2026-10-14" in n and "uoc tinh" not in n, n)
n = S._open_period_note({"from": "2026-10-01", "to": "2026-10-31"}, False) or ""
check("C _open_period_note en: bo 'likely finish'", "up to 10:15 on 2026-10-14" in n and "likely finish" not in n, n)
# Bat thuong (8): khong con "van cham dat/khong dat"; so tren so tron 2
notes = "\n".join(S._column_notes([dict(r) for r in OEE], True))
check("C (8) bat thuong: co L2 op_pct=130, khong L1 100,004, khong 'van cham dat/khong dat'",
      "L2: OP %=130" in notes and  # B65-4d: chu giai goi cot bang ten hien thi (op_pct -> OP %)
      "100.004" not in notes and "van cham dat" not in notes, notes[:400])
# _summarize_by_line: cot % gop Σ/Σ, khong (TB)
sm = {r["lineCode"]: r for r in S._summarize_by_line([dict(r) for r in NHIEU])}
check("C _summarize_by_line: khong (TB), co Σ/Σ = gop", all(not any("(TB)" in k for k in r) for r in sm.values())
      and sm["L1"].get("plan_attainment_percent__gop") == C.gop(NHIEU[:2], "plan_attainment")["gia_tri"], sm["L1"])
# Bang bien ban: ty le NG qua chi_so, SL lo 0 -> khong in 0%
BB = [{"report_file": {"name": "a.pdf", "url": "u"}, "receipt_no": "P1", "lot_qty": 0, "ng_qty": 0, "ng_percent": None,
       "result": "PASS"}]
notes = "\n".join(S._column_notes(BB, True))
check("C bien ban SL lo 0 -> 'chua tinh duoc', khong 0.000%", "chưa tính được" in notes and "0.000%" not in notes,
      notes[:300])
BB[0].update({"lot_qty": 2000, "ng_qty": 3})
check("C bien ban NG 3/2000 = 0.150%", "tỷ lệ NG chung 0.150%" in "\n".join(S._column_notes(BB, True)))

# chi_ra_top.tra_loi: line cao nhat + so == xep hang cua nhan_dinh
nd_l = N.nhan_dinh([dict(r) for r in LINE], "production", ky=KY_DONG)
xh = {x["chi_so"]: x for x in nd_l["xep_hang"]}["plan_attainment"]
for order, (ln, v) in (("desc", xh["cao_nhat"][0]), ("asc", xh["thap_nhat"][0])):
    ra = []
    txt = CRT.tra_loi({"kind": "line", "order": order, "metric": "dat_ke_hoach"}, [dict(r) for r in LINE],
                      locale="vi", _ra=ra)
    pct = CRT._fmt(v, True, 2) + "%"
    check("C chi_ra_top %s = nhan_dinh %s %s" % (order, ln, pct), ra == [ln] and txt and pct in txt, (txt, ra))

# cau_du_phong (BAI 49: MOT bo dung voi chan_so.cau_mau): so dong + tong cot so luong + ty le toan bang tu nd, KHONG cong cot %
os.environ.setdefault("BACKEND", "groq")
from app import app as appmod  # noqa: E402
from app.ai.khung_tra_loi import cau_du_phong  # noqa: E402

for nd_, ky_ in ((nd_l, KY_DONG), (N.nhan_dinh([dict(r) for r in LINE], "production", ky=KY_MO), KY_MO)):
    t = cau_du_phong([dict(r) for r in LINE], nd_, "vi")
    check("C cau_du_phong %s: 3 dong, toan bang 68%%, khong cong cot %%" % ky_[1],
          t.startswith("Đã lấy 3 dòng") and "Tỷ lệ đạt kế hoạch toàn bảng: 68%" in t
          and "plan_attainment_percent" not in t and "defect_percent" not in t
          and "Thực tế = 1.020" in t and "totalActualQty" not in t, t)  # B95: nhan cot, khong khoa tho
    if ky_ is KY_MO:
        check("C cau_du_phong ky mo: 'tính đến 10:15'", "tính đến 10:15" in t, t)
t = cau_du_phong([dict(r) for r in LINE], None, "en")
check("C cau_du_phong nd None: khong nem loi, en", t.startswith("Fetched 3 rows") and "68" not in t, t)
t = cau_du_phong([{"qty": 10 ** 400}, {"qty": 5}, {"qty": float("inf")}, {"big": 1e308}, {"big": 1e308}],
                 None, "vi")
check("C cau_du_phong int 10**400 / inf / tran tong: khong nem loi, qty = 5, khong in tong tran",
      "qty = 5" in t and "big" not in t, t)
for rac in (None, [], [None], [{"a": True, "b": float("nan")}], "x"):
    try:
        cau_du_phong(rac, {"tong": "rac"}, None)
        ok = True
    except Exception as e:  # noqa: BLE001
        ok = "LOI %r" % e
    check("C cau_du_phong rac %r" % (rac,), ok is True, ok)
src_app = open(appmod.__file__, encoding="utf-8").read()
check("C app.py truyen nhan_dinh=_nd vao generate_analysis", "nhan_dinh=_nd," in src_app)
check("C app.py du phong goi cau_du_phong", "cau_du_phong(result, _nd, locale)" in src_app
      and "_tom_tat_du_phong" not in src_app)

# generate_insights: vo goi nhan_dinh — khong suggestions, khong TB, nhan cao nhat / thap nhat
ins = InsightsGenerator.generate_insights([dict(r) for r in LINE], locale="vi")
msgs = [i["message"] for i in ins["insights"]]
check("C generate_insights: suggestions rong", ins["suggestions"] == [], ins)
check("C generate_insights: cao nhat L3, thap nhat L2, tong 68.0%",
      "Tỷ lệ đạt cao nhất: L3" in msgs and "Tỷ lệ đạt thấp nhất: L2" in msgs
      and any("68.0%" in m for m in msgs), msgs)
check("C generate_insights: khong 'trung bình', 'tốt nhất', 'cải thiện', 'Hiệu suất'",
      not any(w in m for m in msgs for w in ("trung bình", "tốt nhất", "cải thiện", "Hiệu suất")), msgs)
Z = [{"lineCode": "L%d" % i, "plan_attainment_percent": v} for i, v in enumerate([90, 91, 92, 90, 91, 92, 90, 20])]
msgs = [i["message"] for i in InsightsGenerator.generate_insights(Z, locale="vi")["insights"]]
check("C generate_insights lech z: 'Tỷ lệ đạt lệch bất thường (z='", any("Tỷ lệ đạt lệch bất thường (z=" in m
                                                                          for m in msgs), msgs)
check("C generate_insights rong / rac", InsightsGenerator.generate_insights([], locale="vi") == {"insights": [], "suggestions": []}
      and isinstance(InsightsGenerator.generate_insights([None, "x"], locale="en"), dict))

# ------------------------------------------------------------------ B65-3d L2. moc noi tai trong nhan_dinh / van_ban
dat_gio(2026, 10, 14, 10, 15)
nd_m = N.nhan_dinh([dict(r) for r in LINE], "production", ky=KY_MO, nguon={"factory": "FAC01"})
vb_m = N.van_ban(nd_m, True)
check("L2 ky mo: nd['moc'] co ke hoach + ngang hang, nhip None (khong co lich)",
      isinstance(nd_m.get("moc"), dict) and nd_m["moc"]["ke_hoach"]["co"] and nd_m["moc"]["nhip"] is not None
      and nd_m["moc"]["nhip"]["co"] is False, nd_m.get("moc"))
check("L2 ky mo: van_ban co cau 'chưa đánh giá cuối ngày' + khoi MOC NOI TAI sau cac dong 'toàn bảng'",
      "chưa đánh giá cuối ngày" in vb_m and "MỐC NỘI TẠI" in vb_m
      and next(i for i, d in enumerate(vb_m.split("\n")) if d.startswith("MỐC"))
      > max(i for i, d in enumerate(vb_m.split("\n")) if "toàn bảng" in d), vb_m)
nd_d = N.nhan_dinh([dict(r) for r in LINE], "production", ky=KY_DONG, nguon={"factory": "FAC01"})
vb_d = N.van_ban(nd_d, True)
check("L2 ky dong: khong nhip, khong cau 'chưa đánh giá cuối ngày', co moc ke hoach",
      nd_d["moc"]["nhip"] is None and "chưa đánh giá cuối ngày" not in vb_d and "Kế hoạch" in vb_d, vb_d)
nd_j = N.nhan_dinh([dict(r) for r in LINE], "production", ky=KY_MO, nguon={"factory": "DJVN1"})
check("L2 DJVN ky mo: nhip bo + ghi chu 'DJVN chưa có lịch ca sạch'",
      nd_j["moc"]["nhip"]["co"] is False and "DJVN chưa có lịch ca sạch" in N.van_ban(nd_j, True))
big = [{"lineCode": "X%03d" % i, "totalPlanQty": 1000 + i, "totalActualQty": 100 + 7 * i, "totalDefectQty": i}
       for i in range(300)]
vb_b = N.van_ban(N.nhan_dinh(big, "production", ky=KY_MO, nguon={"factory": "FAC01"}), True)
check("L2 bang 300 line: <= 1500 va khoi MOC NOI TAI con (cat phan sau)", len(vb_b) <= 1500 and "MỐC NỘI TẠI" in vb_b, vb_b)
check("L2 moi so van_ban ky mo ⊂ tap_hop_le({'nhan_dinh': [nd]})",
      not K_.kiem(vb_m, None, {"nhan_dinh": [nd_m]})["so_la"], K_.kiem(vb_m, None, {"nhan_dinh": [nd_m]})["so_la"])
check("L2 khong 'không đạt' do moc (chua nguong)", "không đạt" not in vb_m, vb_m)
dat_gio(2026, 10, 14, 10, 15)

# ------------------------------------------------------------------ D. grep gac
APP = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app"))
la = []
for goc, _, files in os.walk(APP):
    if "__pycache__" in goc:
        continue
    for f in files:
        if not f.endswith((".py", ".yaml", ".yml")):
            continue
        with open(os.path.join(goc, f), encoding="utf-8") as fh:
            for i, dong in enumerate(fh, 1):
                if re.search(r"DEFAULT_KPI_TARGETS|KPI_TARGETS_JSON|get_kpi_targets", dong):
                    la.append("%s:%d" % (os.path.relpath(os.path.join(goc, f), APP), i))
check("D 0 DEFAULT_KPI_TARGETS / KPI_TARGETS_JSON / get_kpi_targets trong app/", not la, la)

gio_vn.bay_gio = _ORIG
print("%d/%d ca dung" % (n_ca - fails, n_ca))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
