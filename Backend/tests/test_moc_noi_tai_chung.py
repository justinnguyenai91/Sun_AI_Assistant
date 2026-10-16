# -*- coding: utf-8 -*-
"""B65-3c luot 1 — moc noi tai (app/ai/moc_noi_tai.py) + lich_ca.nhip_ngay.

  A. lich_ca.nhip_ngay: lich toi thieu nhung trong test (ca ngay + ca dem qua 00:00 bi API lui ngay + OVERTIME);
     now giua ca / dung bien 18:00 / 02:00 hom sau (thuoc ngay SX truoc) / 06:00 hom sau (ngoai ca) / 07:00 hom
     sau (ngoai ngay SX) / thieu mui gio / rac; OT tinh vao tong (hang so) va bo OT. Lich that (snapshot TMS 09/2026,
     gitignored) — khong co file thi SKIP ro rang.
  B. ke_hoach: Σ/Σ (KH lech nhau de TB cong ra so khac), con thieu, vuot ke hoach (H48), KH 0 / am / NaN / inf /
     chuoi rac / None, thuc te am, bang khong cot KH, 1 dong, dong bat thuong (OP > 100) khong lam moc.
  C. nhip: TMS / FAC01 co nhip; DJVN1 bo + ghi chu; ky nhieu ngay bo + ghi chu; khong lich; line lich khong khop
     line bang (log "[Moc] nhip 0/N line khop"); ngoai ca; chua co phut; nhanh / cham / dung nhip theo dau; nhieu
     dong / line va ca bang gop Σ/Σ; khoa line chu thuong / ZWSP.
  D. ngang_hang: chieu cao_tot / thap_tot -> tot nhat / kem nhat dung phia; chieu chua ro -> chi cao / thap nhat;
     muc chung bang = Σ/Σ cua nhan_dinh; dong bat thuong khong xep; 1 dong -> khong so.
  E. van_ban_moc: vi / en / ko / co-khong dau x ky mo / dong x FAC01 / DJVN1 x co / khong lich: moi so in ra nam
     trong kiem_so.tap_hop_le({"nhan_dinh": [moc]}); khong chu "dat / khong dat" (pass / fail); ky dong khong co
     nhip; <= tran ky tu; dau vao rac khong nem loi.
  F. goi_y_nguong: chi "muc chung" + "tot nhat", chi chi so co chieu ro.
  G. 20.000 dong < 1 s.
  H. Dot bien (ban sao trong mkdtemp): dao dau nhip / bo chieu / TB cong % thay Σ/Σ -> bo kiem phai HONG.

0 Groq, 0 MES. Chay: python tests/test_moc_noi_tai_chung.py (tu Backend).
"""
import gzip
import importlib.util
import io
import json
import logging
import os
import re
import shutil
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.ai import kiem_so as K  # noqa: E402
from app.ai import lich_ca as L  # noqa: E402
from app.ai import moc_noi_tai as MOC  # noqa: E402
from app.ai import nhan_dinh as N  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import chi_so as C  # noqa: E402

fails = 0
n_ca = 0
_ghi_sai = None  # khi chay dot bien: gom ten ca sai thay vi in


def check(name, cond, got=None):
    global fails, n_ca
    if _ghi_sai is not None:
        if not cond:
            _ghi_sai.append(name)
        return
    n_ca += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


UTC = timezone.utc
VN = timezone(timedelta(hours=7))
SNAP = "/home/sun_agent/sun/Backend/tests/eval/snapshots/TMS/7a60ec684c86c95c45de.json.gz"
HOM_NAY = gio_vn.hom_nay().isoformat()
HOM_KIA = (gio_vn.hom_nay() - timedelta(days=3)).isoformat()
KY_MO = (HOM_NAY, HOM_NAY)
KY_DONG = ("2026-09-01", "2026-09-30") if HOM_NAY > "2026-10-01" else ("2025-09-01", "2025-09-30")
KY_MO_NHIEU = (HOM_KIA, HOM_NAY)


# ============================================================== lich toi thieu (dung cau truc ban ghi that)
def _seg(line, s, e, rs=None, re_=None, ca="D001001", ten="SHIFT 1", ot="N", lui=False):
    """Doan lich ngay SX 2026-09-10 (06:00 VN = 23:00Z 09/09). Gio UTC 'HH:MM'. lui: bat chuoc API that — moc
    tu 17:00Z ngay 10/09 tro di (sau 00:00 VN) bi lui mot ngay trong startDateTime / endDateTime."""
    goc = datetime(2026, 9, 9, 23, 0, tzinfo=UTC)

    def dt(hhmm, cuoi=False):
        h, m = map(int, hhmm.split(":"))
        x = (h * 60 + m - 23 * 60) % 1440
        if cuoi and x == 0:
            x = 1440
        t = goc + timedelta(minutes=x)
        if lui and t >= datetime(2026, 9, 10, 17, 0, tzinfo=UTC):
            t -= timedelta(days=1)
        return t.strftime("%Y-%m-%dT%H:%M:%SZ")
    rs, re_ = rs or e, re_ or e
    return {"state": "RUNNING", "workDate": "2026-09-10", "overTimeType": ot,
            "startTime": s + ":00", "endTime": e + ":00", "startRestTime": rs + ":00", "endRestTime": re_ + ":00",
            "startDateTime": dt(s), "endDateTime": dt(e, True), "startRestDateTime": dt(rs, True),
            "endRestDateTime": dt(re_, True), "workTime": None,
            "shift": {"code": ca, "name": ten},
            "process": {"code": line + "-P9", "finalYn": "Y", "line": {"code": line}}}


def lich_mau():
    # SA01: ca ngay 660 phut (2 nghi 30), ca dem 645 phut (nghi 30 + 45), ca dem qua 00:00 VN bi lui ngay
    ca2 = dict(ca="D001002", ten="SHIFT 2", lui=True)
    segs = [_seg("SA01", "23:00", "03:30", "03:00", "03:30"), _seg("SA01", "03:30", "11:00", "07:00", "07:30"),
            _seg("SA01", "11:00", "15:30", "15:00", "15:30", **ca2), _seg("SA01", "15:30", "23:00", "19:00", "19:45", **ca2),
            # MO01: chi tang ca 14:30 -> 18:00 VN
            _seg("MO01", "07:30", "11:00", ca="D001008", ten="OVERTIME", ot="Y")]
    return {"data": [{"workCalendarSummaryItem": segs}]}


def vn(h, m=0, ngay=10):
    return datetime(2026, 9, ngay, h, m, tzinfo=VN)


# ============================================================== A. nhip_ngay
def phan_a(M):
    doan = L.doan_tu_api(lich_mau(), "2026-09-10")
    check("A0 lich mau dung duoc (2 line, ca dem lui ngay da sua)",
          {x["line"] for x in doan["doan"]} == {"SA01", "MO01"} and any("lệch ngày" in g for g in doan["ghi_chu"]),
          doan["ghi_chu"])
    r = L.nhip_ngay(doan, vn(10))
    check("A1 10:00 VN: SA01 240/1305 trong ca", r.get("SA01") == {"da_qua": 240.0, "tong_ngay": 1305.0,
                                                                    "trong_ca": True, "tang_ca": False}, r)
    check("A2 10:00 VN: MO01 (chi OT) 0/210 ngoai ca, tang_ca",
          r.get("MO01") == {"da_qua": 0.0, "tong_ngay": 210.0, "trong_ca": False, "tang_ca": True}, r)
    r = L.nhip_ngay(doan, vn(18))
    check("A3 18:00 dung bien ca dem -> trong ca, 660 da qua", r["SA01"]["trong_ca"] and r["SA01"]["da_qua"] == 660, r)
    r = L.nhip_ngay(doan, vn(2, 0, 11))
    check("A4 02:00 VN 11/09 thuoc ngay SX 10/09, ca dem lui ngay: 1110/1305",
          r.get("SA01", {}).get("da_qua") == 1110 and r["SA01"]["tong_ngay"] == 1305 and r["SA01"]["trong_ca"], r)
    r = L.nhip_ngay(doan, vn(6, 0, 11))
    check("A5 06:00 VN 11/09: het ngay SX -> ngoai ca, da qua = tong",
          r.get("SA01") == {"da_qua": 1305.0, "tong_ngay": 1305.0, "trong_ca": False, "tang_ca": False}, r)
    check("A6 07:00 VN 11/09: ngoai ngay SX cua lich -> {}", L.nhip_ngay(doan, vn(7, 0, 11)) == {})
    check("A7 now thieu mui gio -> {}", L.nhip_ngay(doan, datetime(2026, 9, 10, 10)) == {})
    for rac in (None, "", [], {}, {"doan": "x"}, [1, "a", None], {"doan": [{"line": "A"}]}):
        try:
            ok = L.nhip_ngay(rac, vn(10)) == {}
        except Exception:  # noqa: BLE001
            ok = False
        check("A8 lich rac %r -> {}" % (rac,), ok)
    check("A9 now rac -> {}", L.nhip_ngay(doan, "10:00") == {} and L.nhip_ngay(doan, None) == {})
    r = L.nhip_ngay(doan, vn(15), gom_tang_ca=False)
    check("A10 bo OT -> MO01 khong co", "MO01" not in r and "SA01" in r, r)
    check("A11 hang so mac dinh gom OT", L.NHIP_GOM_TANG_CA is True and L.nhip_ngay(doan, vn(15))["MO01"]["trong_ca"])
    p = L.phut_lam(doan, vn(10))
    check("A12 phut_lam khong doi: 10:00 da qua 240, tong den cuoi ca ngay 660", (p["da_qua"], p["tong"]) == (240.0, 660.0),
          p)
    # Lich that
    if not os.path.exists(SNAP):
        if M is MOC:
            print("SKIP A13 lich that: khong co %s (snapshot gitignored)" % SNAP)
        return
    with gzip.open(SNAP) as fh:
        body = json.loads(json.load(fh)["body"])
    doan = L.doan_tu_api(body, "2026-09-10")
    r = L.nhip_ngay(doan, vn(2, 0, 11))
    check("A13 lich that 10/09 luc 02:00 VN 11/09: RA01/SA01 1110/1305 trong ca, CA01 het ca 450/450",
          r.get("RA01") == {"da_qua": 1110.0, "tong_ngay": 1305.0, "trong_ca": True, "tang_ca": False}
          and r.get("SA01", {}).get("da_qua") == 1110
          and r.get("CA01") == {"da_qua": 450.0, "tong_ngay": 450.0, "trong_ca": False, "tang_ca": False}, r)
    check("A14 lich that: MO01 chi OT, tang_ca", (r.get("MO01") or {}).get("tang_ca") is True, r)
    rows = [{"lineCode": "RA01", "totalPlanQty": 2000, "totalActualQty": 1500},
            {"lineCode": "SA01", "totalPlanQty": 2000, "totalActualQty": 1800}]
    x = M.nhip(rows, r, "FAC01")
    check("A15 lich that -> nhip: RA01 75% vs 85,1% -> cham 10,1",
          x["co"] and x["line"][0]["pct_phut"] == 85.1 and x["line"][0]["chenh"] == -10.1
          and x["line"][0]["nhip"] == M.NHIP_CHAM, x)


# ============================================================== B. ke_hoach
def phan_b(M):
    rows = [{"lineCode": "A", "totalPlanQty": 1000, "totalActualQty": 100},
            {"lineCode": "B", "totalPlanQty": 100, "totalActualQty": 90}]
    k = M.ke_hoach(rows)
    check("B1 Σ/Σ 190/1100 = 17,27% (TB cong la 50%)", k["co"] and k["pct"] == 17.27 and k["thuc_te"] == 190
          and k["ke_hoach"] == 1100, k)
    check("B2 con thieu 910 pcs", k["con_thieu"] == 910 and k["vuot"] is None, k)
    k = M.ke_hoach([{"lineCode": "A", "totalPlanQty": 1000, "totalActualQty": 1100}])
    check("B3 1 dong vuot 10% (H48), khong con thieu", k["co"] and k["vuot"] == 10 and k["con_thieu"] is None, k)
    rac = [None, 0, -5, float("nan"), float("inf"), "abc", "", "1,500"]
    rows = [{"lineCode": "L%d" % i, "totalPlanQty": v, "totalActualQty": 10} for i, v in enumerate(rac)]
    k = M.ke_hoach(rows)
    check("B4 KH None/0/am/NaN/inf/chuoi rac bo, '1,500' doc 1500 (luat chi_so.so)", k["co"] and k["ke_hoach"] == 1500
          and k["so_dong"] == 1 and k["so_bo"] == 7, k)
    k = M.ke_hoach([{"lineCode": "A", "totalPlanQty": 0, "totalActualQty": 5}])
    check("B5 moi KH = 0 -> co False + ghi chu", not k["co"] and k["ghi_chu"], k)
    k = M.ke_hoach([{"lineCode": "A", "totalPlanQty": 10, "totalActualQty": -5}])
    check("B6 thuc te am -> bo", not k["co"] and k["so_bo"] == 1, k)
    k = M.ke_hoach([{"lineCode": "A", "totalActualQty": 5}, {"lineCode": "B", "totalActualQty": 7}])
    check("B7 bang khong cot KH -> co False, khong ghi chu", not k["co"] and not k["ghi_chu"], k)
    rows = [{"lineCode": "A", "totalPlanQty": 100, "totalActualQty": 50, "op_pct": 120},
            {"lineCode": "B", "totalPlanQty": 100, "totalActualQty": 80, "op_pct": 90}]
    nd = N.nhan_dinh(rows, ky=KY_DONG, nha_may="FAC01", nguong={})
    k = M.ke_hoach(rows, nd)
    check("B8 dong OP 120% (bat thuong) khong lam moc", any(b["dong"] == 0 for b in nd["bat_thuong"])
          and k["thuc_te"] == 80 and k["ke_hoach"] == 100 and k["so_bo"] == 1, k)
    k = M.ke_hoach([{"lineCode": "A", "totalPlanQty": 1e308, "totalActualQty": 1e308},
                    {"lineCode": "B", "totalPlanQty": 1e308, "totalActualQty": 1e308}])
    check("B10 tong tran float -> khong co moc, khong nem", not k["co"], k)
    k = M.ke_hoach([{"lineCode": "A", "totalPlanQty": 10, "totalActualQty": -0.0}])
    check("B11 thuc te -0.0 -> 0% KH, con thieu 10", k["co"] and k["pct"] == 0 and k["con_thieu"] == 10, k)
    for rac in (None, "x", 5, [None, 1], {"a": 1}):
        try:
            k = M.ke_hoach(rac, rac)
            ok = isinstance(k, dict) and not k["co"]
        except Exception:  # noqa: BLE001
            ok = False
        check("B9 ke_hoach rac %r khong nem" % (rac,), ok)


# ============================================================== C. nhip
NL = {"SA01": {"da_qua": 600, "tong_ngay": 1305, "trong_ca": True, "tang_ca": False},
      "RA01": {"da_qua": 600, "tong_ngay": 1305, "trong_ca": True, "tang_ca": True},
      "CA01": {"da_qua": 450, "tong_ngay": 450, "trong_ca": False, "tang_ca": False},
      "MO01": {"da_qua": 0, "tong_ngay": 210, "trong_ca": True, "tang_ca": True},
      "DU01": {"da_qua": 600, "tong_ngay": 1305, "trong_ca": True, "tang_ca": False}}
SX = [{"lineCode": "SA01", "totalPlanQty": 1500, "totalActualQty": 1200, "totalDefectQty": 12},
      {"lineCode": "RA01", "totalPlanQty": 500, "totalActualQty": 100, "totalDefectQty": 5},
      {"lineCode": "CA01", "totalPlanQty": 1000, "totalActualQty": 1100, "totalDefectQty": 1}]


class _BatLog(logging.Handler):
    def __init__(self):
        super().__init__()
        self.ds = []

    def emit(self, rec):
        self.ds.append(rec.getMessage())


def phan_c(M):
    x = M.nhip(SX, NL, "FAC01", tinh_den="10:15")
    by = {l_["ten"]: l_ for l_ in x["line"]}
    check("C1 SA01 80% KH vs 46% phut -> nhanh 34", by.get("SA01", {}).get("pct_kh") == 80
          and by["SA01"]["pct_phut"] == 46 and by["SA01"]["chenh"] == 34 and by["SA01"]["nhip"] == M.NHIP_NHANH, x)
    check("C2 RA01 20% vs 46% -> cham 26", by.get("RA01", {}).get("chenh") == -26
          and by["RA01"]["nhip"] == M.NHIP_CHAM, x)
    check("C3 CA01 ngoai ca -> bo + ghi ly do", "CA01" not in by
          and any(b["ly_do"] == "ngoài ca" and "CA01" in b["ten"] for b in x["bo"]), x["bo"])
    check("C4 ca bang Σ/Σ 1300/2000 = 65% vs 46% (phut-line) -> nhanh 19",
          x["ca_bang"] and x["ca_bang"]["pct_kh"] == 65 and x["ca_bang"]["pct_phut"] == 46
          and x["ca_bang"]["chenh"] == 19, x["ca_bang"])
    check("C5 RA01 gom OT -> tang_ca", x["tang_ca"] is True and x["tinh_den"] == "10:15")
    x = M.nhip([{"lineCode": "SA01", "totalPlanQty": 1000, "totalActualQty": 460}], NL, "TMS")
    check("C6 dung nhip khi chenh = 0 (46,0 vs 46,0), 1 dong khong co ca bang",
          x["line"] and x["line"][0]["nhip"] == M.NHIP_DUNG and x["ca_bang"] is None, x)
    x = M.nhip([{"lineCode": "SA01", "totalPlanQty": 1000, "totalActualQty": 100},
                {"lineCode": "SA01", "totalPlanQty": 100, "totalActualQty": 90}], NL, "FAC01")
    check("C7 nhieu dong / line gop Σ/Σ 17,3% (TB cong 50%)", x["line"] and x["line"][0]["pct_kh"] == 17.3
          and x["line"][0]["nhip"] == M.NHIP_CHAM, x)
    x = M.nhip([{"lineCode": "SA01", "totalPlanQty": 1000, "totalActualQty": 100},
                {"lineCode": "DU01", "totalPlanQty": 100, "totalActualQty": 90}], NL, "FAC01")
    check("C8 ca bang Σ/Σ 190/1100 = 17,3% (TB cong 50%)", x["ca_bang"] and x["ca_bang"]["pct_kh"] == 17.3, x)
    for nm in ("DJVN1", "DJVN", "djvn1", None, "", "XYZ"):
        x = M.nhip(SX, NL, nm)
        check("C9 %r -> khong nhip + ghi chu" % (nm,), not x["co"] and x["ghi_chu"] and not x["line"], x)
    check("C10 DJVN1 ghi chu dung", "DJVN chưa có lịch ca sạch — chưa so nhịp" in M.nhip(SX, NL, "DJVN1")["ghi_chu"])
    x = M.nhip(SX, NL, "FAC01", ky=KY_MO_NHIEU)
    check("C11 ky mo nhieu ngay -> bo nhip + ghi chu", not x["co"]
          and any("ngày SX đang chạy" in g for g in x["ghi_chu"]), x)
    check("C12 hang so ky nhieu ngay", M.NHIP_CHI_NGAY_DANG_CHAY is True)
    for nl in (None, {}, "x", [1], {"SA01": "x"}):
        x = M.nhip(SX, nl, "FAC01")
        check("C13 khong lich %r -> khong nhip + ghi chu" % (nl,), not x["co"] and x["ghi_chu"], x)
    h = _BatLog()
    lg = logging.getLogger(M.__name__)
    lg.addHandler(h)
    lv = lg.level
    lg.setLevel(logging.INFO)
    try:
        x = M.nhip(SX, {"XX01": NL["SA01"], "YY": NL["RA01"]}, "FAC01")
    finally:
        lg.removeHandler(h)
        lg.setLevel(lv)
    check("C14 line lich khong khop -> log '[Moc] nhip 0/3 line khớp' + bo ca 3",
          "[Moc] nhip 0/3 line khớp" in h.ds and not x["co"]
          and sum(b["so"] for b in x["bo"] if b["ly_do"] == "không có lịch ca") == 3, (h.ds, x["bo"]))
    x = M.nhip([{"lineCode": " sa01​", "totalPlanQty": 100, "totalActualQty": 50}], NL, "FAC01")
    check("C15 khoa line chu thuong / ZWSP / cach van khop", x["co"] and x["so_line_khop"] == 1, x)
    x = M.nhip([{"lineCode": "MO01", "totalPlanQty": 100, "totalActualQty": 0}], NL, "FAC01")
    check("C16 chua co phut lam -> bo", not x["co"] and x["bo"][0]["ly_do"] == "chưa có phút làm", x)
    x = M.nhip([{"model": "M1", "totalPlanQty": 100, "totalActualQty": 50}], NL, "FAC01")
    check("C17 bang khong co cot line -> ghi chu", not x["co"] and any("cột line" in g for g in x["ghi_chu"]), x)
    rows = SX + [{"lineCode": "DU01", "totalPlanQty": 100, "totalActualQty": 50, "op_pct": 130}]
    nd = N.nhan_dinh(rows, ky=KY_MO, nha_may="FAC01", nguong={})
    x = M.nhip(rows, NL, "FAC01", nd)
    check("C18 dong OP 130% khong lam moc nhip", "DU01" not in {l_["ten"] for l_ in x["line"]}
          and any("dòng không làm mốc nhịp" in g for g in x["ghi_chu"]), x)
    x = M.nhip([{"lineCode": "SA01", "totalPlanQty": 100, "totalActualQty": 50}],
               {"SA01": {"da_qua": 900, "tong_ngay": 600, "trong_ca": True}}, "FAC01")
    check("C19 da qua > tong (lich la) -> bo", not x["co"], x)


# ============================================================== D. ngang hang
def _nd(rows, ky=KY_DONG, nm="FAC01"):
    return N.nhan_dinh(rows, ky=ky, nha_may=nm, nguong={})


def phan_d(M):
    nd = _nd(SX)
    g = M.ngang_hang(SX, nd)
    e = {x["chi_so"]: x for x in g["chi_so"]}
    check("D1 plan_attainment cao_tot: tot nhat CA01 110, kem nhat RA01 20",
          e.get("plan_attainment", {}).get("tot_nhat", [[None]])[0][0] == "CA01"
          and e["plan_attainment"]["kem_nhat"][0][0] == "RA01", e.get("plan_attainment"))
    check("D2 defect thap_tot: tot nhat = thap nhat CA01, kem nhat RA01",
          e.get("defect", {}).get("tot_nhat", [[None]])[0][0] == "CA01"
          and e["defect"]["kem_nhat"][0][0] == "RA01", e.get("defect"))
    check("D3 muc chung = Σ/Σ cua nhan_dinh (18/2400 = 0,75%)", e["defect"]["muc_chung"] == 0.75
          and e["defect"]["muc_chung"] == nd["tong"]["defect"]["gia_tri"], e["defect"])
    check("D4 tren / duoi muc chung: defect 2 tren, 1 duoi", e["defect"]["tren"] == 2 and e["defect"]["duoi"] == 1)
    check("D5 chenh diem so muc chung (RA01 5% -> +4,25)", e["defect"]["kem_nhat"][0][2] == 4.25, e["defect"])
    check("D6 1 dong -> khong so ngang hang", not M.ngang_hang(SX[:1], _nd(SX[:1]))["co"])
    rows = SX + [{"lineCode": "BT01", "totalPlanQty": 100, "totalActualQty": 50, "op_pct": 150}]
    g = M.ngang_hang(rows, _nd(rows))
    check("D7 dong bat thuong khong vao so sanh op", all(x["chi_so"] != "op" for x in g["chi_so"]), g)
    goc = C.SO["defect"]["chieu"]
    C.SO["defect"]["chieu"] = "khoang"
    try:
        g = M.ngang_hang(SX, _nd(SX))
        t = M.van_ban_moc({"ngang_hang": g}, True)
    finally:
        C.SO["defect"]["chieu"] = goc
    e = {x["chi_so"]: x for x in g["chi_so"]}
    check("D8 chieu chua ro: khong tot_nhat / kem_nhat", e.get("defect", {}).get("chieu") == "chua_ro"
          and "tot_nhat" not in e["defect"], e.get("defect"))
    dong_loi = [d for d in t.split("\n") if "Tỷ lệ lỗi" in d]
    check("D9 van ban chieu chua ro: 'cao nhất' + khong 'tốt nhất/kém nhất'",
          dong_loi and "cao nhất" in dong_loi[0] and "tốt nhất" not in dong_loi[0] and "kém nhất" not in dong_loi[0],
          dong_loi)
    nd = {"khoa_xep_hang": "lineCode", "so_dong": 2, "tong": {},
          "trang_thai": [{"dong": 0, "ten": "A", "chi_so": "la_xyz", "gia_tri": 5},
                         {"dong": 1, "ten": "B", "chi_so": "la_xyz", "gia_tri": 7}]}
    g = M.ngang_hang([{"lineCode": "A"}, {"lineCode": "B"}], nd)
    check("D10 chi so la -> chua_ro, khong muc chung", g["co"] and g["chi_so"][0]["chieu"] == "chua_ro"
          and g["chi_so"][0]["muc_chung"] is None, g)
    for rac in (None, {}, {"khoa_xep_hang": "lineCode", "trang_thai": "x"}, {"khoa_xep_hang": "x", "trang_thai": [1]}):
        try:
            ok = not M.ngang_hang(SX, rac)["co"]
        except Exception:  # noqa: BLE001
            ok = False
        check("D11 nd rac %r khong nem" % (rac,), ok)


# ============================================================== E. van ban
_DAT_VI = re.compile(r"(?<!\w)(?:không\s+)?đạt(?!\w)", re.I)
_DAT_EN = re.compile(r"\b(?:pass(?:es|ed)?|fail(?:s|ed)?|met|meets?)\b", re.I)


def _bo_ten_chi_so(t):
    # Ten chi so "Tỷ lệ đạt kế hoạch" la ten goi, khong phai loi cham — bo truoc khi tim chu "đạt"
    for m in C.SO.values():
        t = t.replace(m["ten_vi"], "").replace(m["ten_en"], "")
    return t


def _so_la(t, moc):
    return K.kiem(t, nguon={"nhan_dinh": [moc]})["so_la"]


def phan_e(M):
    bang = {"SX": SX, "1 dong": SX[:1],
            "co dau / Han": [{"lineCode": "Lắp ráp 1", "totalPlanQty": 2000, "totalActualQty": 1234.5},
                             {"lineCode": "라인A", "totalPlanQty": 300, "totalActualQty": 299}],
            "khong dau": [{"lineCode": "Lap rap 1", "totalPlanQty": 2000, "totalActualQty": 1234},
                          {"lineCode": "SA01", "totalPlanQty": 3, "totalActualQty": 7}],
            "OP > 100": SX + [{"lineCode": "DU01", "totalPlanQty": 100, "totalActualQty": 50, "op_pct": 130}]}
    nl_ = dict(NL, **{"Lắp ráp 1": NL["SA01"], "lap rap 1": NL["RA01"], "라인a": NL["SA01"]})
    for tb, rows in bang.items():
        for ky_ten, ky in (("mo", KY_MO), ("dong", KY_DONG), ("mo nhieu", KY_MO_NHIEU)):
            for nm in ("FAC01", "DJVN1"):
                for co_lich in (True, False):
                    nd = _nd(rows, ky, nm)
                    moc = M.tinh_moc(rows, nd, nl_ if co_lich else None)
                    for ng in (True, False, "vi", "en", "ko", "vi-VN"):
                        t = M.van_ban_moc(moc, ng)
                        ten = "E %s/%s/%s/lich=%s/%s" % (tb, ky_ten, nm, co_lich, ng)
                        sl = _so_la(t, moc)
                        check(ten + ": moi so co nguon", t and not sl, (sl, t))
                        vi = ng in (True, "vi", "vi-VN")
                        check(ten + ": khong dat/khong dat (pass/fail)",
                              not (_DAT_VI if vi else _DAT_EN).search(_bo_ten_chi_so(t)), t)
                        check(ten + ": <= tran", len(t) <= M.VAN_BAN_MOC_TOI_DA, len(t))
                        check(ten + ": ngon ngu", ("MỐC NỘI TẠI" in t) == vi, t[:40])
                    co_nhip = "Nhịp ngày SX" in M.van_ban_moc(moc, True)
                    if ky_ten == "dong":
                        check("E %s/%s/%s: ky dong khong nhip, khong 'đến giờ'" % (tb, nm, co_lich),
                              moc["nhip"] is None and not co_nhip and "đến giờ" not in M.van_ban_moc(moc, True))
                    elif nm == "DJVN1":
                        check("E %s/%s DJVN1: khong nhip + ghi chu" % (tb, ky_ten),
                              not co_nhip and "DJVN chưa có lịch ca sạch" in M.van_ban_moc(moc, True))
                    elif ky_ten == "mo nhieu":
                        check("E %s ky nhieu ngay: khong nhip + ghi chu" % tb,
                              not co_nhip and "ngày SX đang chạy" in M.van_ban_moc(moc, True))
                    elif co_lich:
                        check("E %s ky mo FAC01 co lich: co nhip" % tb, co_nhip, M.van_ban_moc(moc, True))
    moc = M.tinh_moc(SX, _nd(SX, KY_MO), NL)
    t = M.van_ban_moc(moc, True)
    check("E1 chuoi H437: 'SA01 1.200/1.500 (80% KH), ca đã qua 46% phút làm → nhanh hơn nhịp 34 điểm'",
          "SA01 1.200/1.500 (80% KH), ca đã qua 46% phút làm → nhanh hơn nhịp 34 điểm" in t, t)
    check("E2 'chậm hơn nhịp 26 điểm', 'gồm tăng ca', 'chưa đánh giá cuối ngày', 'không phải chấm ngưỡng'",
          all(s in t for s in ("chậm hơn nhịp 26 điểm", "gồm tăng ca", "chưa đánh giá cuối ngày",
                               "không phải chấm ngưỡng")), t)
    check("E3 ke hoach: '2.400/3.000 pcs = 80% KH, còn thiếu 600 pcs'", "2.400/3.000 pcs = 80% KH, còn thiếu 600 pcs"
          in t, t)
    te = M.van_ban_moc(moc, False)
    check("E4 en: 'ahead of pace by 34 pts' + 'behind pace by 26 pts'",
          "ahead of pace by 34 pts" in te and "behind pace by 26 pts" in te, te)
    moc = M.tinh_moc([{"lineCode": "A", "totalPlanQty": 1000, "totalActualQty": 1100}], _nd([]), None)
    t = M.van_ban_moc(moc, True)
    check("E7 vuot KH: 'vượt kế hoạch 10%', khong chu 'đạt', so co nguong",
          "vượt kế hoạch 10%" in t and not _DAT_VI.search(_bo_ten_chi_so(t)) and not _so_la(t, moc), t)
    rows = [{"lineCode": "X\ud800" + "Y" * 3000, "totalPlanQty": 5, "totalActualQty": 1},
            {"lineCode": "\x00", "totalPlanQty": 5, "totalActualQty": 2}]
    try:
        t = M.van_ban_moc(M.tinh_moc(rows, _nd(rows, KY_MO), {"\x00": NL["SA01"]}), True)
        ok = isinstance(t, str) and len(t) <= M.VAN_BAN_MOC_TOI_DA
    except Exception:  # noqa: BLE001
        ok = False
    check("E8 ten line surrogate / NUL / 3000 ky tu khong nem, van <= tran", ok)
    for rac in (None, "", 5, [], {}, {"nhip": "x", "ke_hoach": 3, "ngang_hang": [1]},
                {"nhip": {"co": True, "line": [{"ten": "A"}]}}, {"ke_hoach": {"co": True}}):
        try:
            ok = isinstance(M.van_ban_moc(rac, True), str)
        except Exception:  # noqa: BLE001
            ok = False
        check("E5 van_ban_moc rac %r khong nem" % (rac,), ok)
    for rac in (None, "x", 5, [None]):
        try:
            ok = isinstance(M.tinh_moc(rac, rac, rac), dict)
        except Exception:  # noqa: BLE001
            ok = False
        check("E6 tinh_moc rac %r khong nem" % (rac,), ok)


# ============================================================== F. goi y nguong
def phan_f(M):
    nd = _nd(SX)
    gy = M.goi_y_nguong(nd, SX)
    check("F1 chi muc_chung / tot_nhat", gy and {x["loai"] for x in gy} == {"muc_chung", "tot_nhat"}, gy)
    check("F2 defect tot nhat = CA01 0,09 (thap la tot)",
          any(x["loai"] == "tot_nhat" and x["chi_so"] == "defect" and x["ten"] == "CA01" for x in gy), gy)
    check("F3 muc chung defect 0,75", any(x["loai"] == "muc_chung" and x["chi_so"] == "defect"
                                          and x["gia_tri"] == 0.75 for x in gy), gy)
    nd2 = dict(nd, moc={"ngang_hang": {"chi_so": [], "don_vi_dem": "line"}})
    check("F4 dung nd['moc'] neu co (khong tinh lai)",
          all(x["loai"] == "muc_chung" for x in M.goi_y_nguong(nd2)), M.goi_y_nguong(nd2))
    goc = C.SO["defect"]["chieu"]
    C.SO["defect"]["chieu"] = "khoang"
    try:
        gy = M.goi_y_nguong(_nd(SX), SX)
    finally:
        C.SO["defect"]["chieu"] = goc
    check("F5 chieu chua ro -> khong goi y", all(x["chi_so"] != "defect" for x in gy), gy)
    for rac in (None, "x", [], {"tong": "x"}, {"moc": 5}):
        try:
            ok = M.goi_y_nguong(rac) == []
        except Exception:  # noqa: BLE001
            ok = False
        check("F6 goi_y rac %r -> []" % (rac,), ok)


# ============================================================== G. hieu nang
def phan_g(M):
    n = 20000
    rows = [{"lineCode": "L%05d" % i, "totalPlanQty": 1000 + i % 7, "totalActualQty": 500 + i % 13,
             "totalDefectQty": i % 5} for i in range(n)]
    nl = {"L%05d" % i: {"da_qua": 300 + i % 3, "tong_ngay": 1305, "trong_ca": True} for i in range(n)}
    nd = _nd(rows, KY_MO)
    t0 = time.time()
    moc = M.tinh_moc(rows, nd, nl)
    t = M.van_ban_moc(moc, True)
    dt_ = time.time() - t0
    check("G1 20.000 dong: tinh_moc + van_ban < 1 s (%.2f s)" % dt_, dt_ < 1.0 and moc.get("nhip", {}).get("co"))
    check("G2 20.000 dong: van ban <= tran, ghi line khac", len(t) <= M.VAN_BAN_MOC_TOI_DA and "line khác" in t, t[-200:])


# ============================================================== H. dot bien
def _chay_sai(M):
    global _ghi_sai
    _ghi_sai = []
    try:
        for p in (phan_a, phan_b, phan_c, phan_d, phan_e, phan_f):
            p(M)
    except Exception as e:  # noqa: BLE001
        _ghi_sai.append("nem %s" % type(e).__name__)
    out, _ghi_sai = _ghi_sai, None
    return out


DOT_BIEN = [
    ("dao dau nhip",
     "if chenh > 0:\n        return NHIP_NHANH\n    if chenh < 0:\n        return NHIP_CHAM",
     "if chenh < 0:\n        return NHIP_NHANH\n    if chenh > 0:\n        return NHIP_CHAM", ("C1", "C2", "E1")),
    ("bo chieu", "return c if c in CHIEU_RO else None", "return \"cao_tot\"", ("D2", "D8")),
    ("TB cong % thay Σ/Σ", "return chi_so.ty_le(sum(t for t, _ in cap), sum(m for _, m in cap))",
     "return sum(chi_so.ty_le(t, m) for t, m in cap) / len(cap)", ("B1", "C7", "C8")),
]


def phan_h():
    with open(MOC.__file__, encoding="utf-8") as fh:
        goc = fh.read()
    t = tempfile.mkdtemp(prefix="b65_3c_")
    try:
        for i, (ten, cu, moi, phai) in enumerate(DOT_BIEN):
            check("H0 %s: mau co trong nguon" % ten, cu in goc)
            p = os.path.join(t, "moc_dot_bien_%d.py" % i)
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(goc.replace(cu, moi, 1))
            spec = importlib.util.spec_from_file_location("moc_dot_bien_%d" % i, p)
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            sai = _chay_sai(m)
            check("H %s -> bo kiem HONG (%s)" % (ten, "/".join(phai)),
                  all(any(s.startswith(x + " ") for s in sai) for x in phai), sai[:6])
    finally:
        shutil.rmtree(t)
    check("H9 ban goc sach", not _chay_sai(MOC), _chay_sai(MOC)[:5])


phan_a(MOC)
phan_b(MOC)
phan_c(MOC)
phan_d(MOC)
phan_e(MOC)
phan_f(MOC)
phan_g(MOC)
phan_h()
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, n_ca))
sys.exit(1 if fails else 0)
