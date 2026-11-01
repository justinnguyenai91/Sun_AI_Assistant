# -*- coding: utf-8 -*-
"""B65-3 luot 1 (tang 5b) — phep tinh bang ma (app/ai/phep_tinh.py) + lich ca TMS (app/ai/lich_ca.py).

  A. Lich ca: lich gia dung dung cau truc ban ghi that /work-calendar/search TMS 09/2026 (khoa doan, khoa ban
     tom tat, loi ngay ca dem cua API that). 12 h 1 ca, 8 h 2 ca, ca qua 00:00, gio nghi, OVERTIME; now truoc ca /
     giua gio nghi / sau ca / khoang trong; 00-06 VN thuoc ngay SX truoc; line >= 2 process cuoi; workTime lech;
     DELETED / khong cuoi / ngay khac / doan trung; dau vao rac.
  B. Phep tinh: loai phep x bang (san luong / loi / OEE / dung) x cot cong duoc / ty le x bang cat / du x ky mo /
     dong x VI / EN. Ca bien: bang rong, cot thieu, None / NaN / inf, chia 0, so am, chuoi "1.234" / "95,5",
     tong tran float.
  C. Du bao: chi TMS, chi ngay SX dang chay, co lich, trong ca, phut > 0; luon co chu "du bao" + phut da qua/tong.
  D. Spec LLM gia: loai la, cot khong co, muc tieu am / 0 / rac, dong rac -> bo spec.
  E. Tu khoa du phong (phep_tinh.yaml): VI co dau / khong dau / EN / hoa, "ca dem" khong phai dem, "tong hop"
     khong phai tong, yaml hong, cau dai.
  F. Gac: khong phep chia ty le (x 100) trong phep_tinh / lich_ca, khong doc nguong KPI, khong cham dat.
  G. Dot bien: bo buoc tru gio nghi / cho cong cot % -> bo kiem tuong ung phai HONG.

0 Groq, 0 MES, khong doc file .gz. Chay: python tests/test_phep_tinh_chung.py (tu Backend).
"""
import io
import math
import os
import re
import sys
import tempfile
import time
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.ai import lich_ca as L  # noqa: E402
from app.ai import phep_tinh as P  # noqa: E402
from app.yaml_chat import YamlChatLoi  # noqa: E402  # BAI58 policy (a): broken config YAML raises, it does not fall back
from app.planner import chi_so as C  # noqa: E402
from app.response_blocks import column_label  # noqa: E402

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
D = date(2026, 9, 10)
MOC = datetime(2026, 9, 9, 23, 0, tzinfo=UTC)  # 06:00 VN 10/09

# Khoa that cua mot doan va cua ban tom tat (doc tu ban ghi TMS 09/2026, 18/09; test khong doc file .gz)
KHOA_DOAN_THAT = {"version", "dteLogI", "usrLogI", "dteLogU", "usrLogU", "pk", "factoryPk", "state", "workDate",
                  "overTimeType", "startTime", "endTime", "startRestTime", "endRestTime", "startDateTime",
                  "endDateTime", "startRestDateTime", "endRestDateTime", "startShiftDateTime", "endShiftDateTime",
                  "workTime", "restTime", "overTime", "shift", "process", "group", "workForm", "type",
                  "processPks", "processes"}
KHOA_TOM_TAT_THAT = {"workTime", "restTime", "overTime", "workCalendarSummaryItem"}


def _phut(hhmm):
    h, m = hhmm.split(":")[:2]
    return int(h) * 60 + int(m)


def _dt(hhmm, cuoi=False, loi_ngay=False):
    """Gio UTC trong ngay -> chuoi ISO dat dung vao ngay SX D. loi_ngay: bat chuoc API that — moc sau 00:00 VN
    (>= 17:00 UTC cua D) bi lui mot ngay."""
    goc = (_phut(hhmm) - 23 * 60) % 1440
    if cuoi and goc == 0:
        goc = 1440
    t = MOC + timedelta(minutes=goc)
    if loi_ngay and t >= datetime(2026, 9, 10, 17, 0, tzinfo=UTC):
        t -= timedelta(days=1)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def seg(line, s, e, rs=None, re_=None, ca="D001001", ten="SHIFT 1", proc=None, final="Y", wt=None,
        loi_ngay=False, state="RUNNING", ngay="2026-09-10"):
    rs = rs or e
    re_ = re_ or e
    dai = (_phut(e) - _phut(s)) % 1440 or 1440
    nghi = (_phut(re_) - _phut(rs)) % 1440
    proc = proc or (line + "-P9")
    return {
        "version": 0, "dteLogI": "2026-09-03T04:44:41.015486Z", "usrLogI": "x@y", "dteLogU": "2026-09-03T04:44:41Z",
        "usrLogU": "x@y", "pk": {"factoryCode": "FAC01", "factoryName": "DONGJIN TMS LTD", "id": 1},
        "factoryPk": "FAC01-1", "state": state, "workDate": ngay, "overTimeType": "N",
        "startTime": s + ":00", "endTime": e + ":00", "startRestTime": rs + ":00", "endRestTime": re_ + ":00",
        "startDateTime": _dt(s, loi_ngay=loi_ngay), "endDateTime": _dt(e, True, loi_ngay),
        "startRestDateTime": _dt(rs, True, loi_ngay), "endRestDateTime": _dt(re_, True, loi_ngay),
        # API that: SHIFT 2 chep khung cua SHIFT 1 -> lich_ca khong duoc doc hai truong nay
        "startShiftDateTime": "2026-09-09T23:00:00.307Z", "endShiftDateTime": "2026-09-10T11:00:00.307Z",
        "workTime": dai - nghi if wt is None else wt, "restTime": nghi, "overTime": 0,
        "shift": {"version": 0, "code": ca, "name": ten},
        "process": {"version": 0, "pk": {"factoryCode": "FAC01", "id": 7}, "factoryPk": "FAC01-7", "state": "RUNNING",
                    "code": proc, "name": {"code": "D016005", "name": "Final"}, "workStations": [],
                    "line": {"version": 0, "code": line, "name": line + " ASSY", "processes": [],
                             "processType": {"code": "D014004", "name": "MOTOR"}},
                    "finalYn": final, "inputYn": "N", "barcodeYn": "Y"},
        "group": {"version": 0}, "workForm": {"workFormNo": "WF00012", "workFormName": "Shift 1 - 12hrs"},
        "type": {"version": 0, "code": "D045001", "name": "Breaking Time"}, "processPks": None, "processes": None,
    }


def tom_tat(*segs):
    def cong(k):
        return sum(s[k] for s in segs if isinstance(s.get(k), (int, float)) and not isinstance(s.get(k), bool))
    return {"workTime": cong("workTime"), "restTime": cong("restTime"),
            "overTime": 0, "workCalendarSummaryItem": list(segs)}


def vn(h, m=0, ngay=10):
    return datetime(2026, 9, ngay, h, m, tzinfo=VN)


# Lich mau. Gio UTC nhu API: 23:00Z = 06:00 VN.
def ca12(line="SA01", **kw):
    return [seg(line, "23:00", "03:30", "03:00", "03:30", **kw), seg(line, "03:30", "07:30", "07:00", "07:30", **kw),
            seg(line, "07:30", "11:00", **kw)]


def ca_dem(line="SA01", loi_ngay=True):
    kw = dict(ca="D001002", ten="SHIFT 2", loi_ngay=loi_ngay)
    return [seg(line, "11:00", "15:30", "15:00", "15:30", **kw), seg(line, "15:30", "19:45", "19:00", "19:45", **kw),
            seg(line, "19:45", "23:00", **kw)]


def hai_ca8(line="SA01"):
    return [seg(line, "23:00", "03:30", "03:00", "03:30"), seg(line, "03:30", "07:00"),
            seg(line, "07:00", "11:30", "11:00", "11:30", ca="D001002", ten="SHIFT 2"),
            seg(line, "11:30", "15:00", ca="D001002", ten="SHIFT 2")]


def lich(items, now, ngay=D):
    d = L.doan_tu_api(items, ngay)
    return d, L.phut_lam(d, now)


# ============================================================== A. lich ca
def phan_a():
    # A0 lich gia dung cau truc that
    s0 = ca12()[0]
    check("A0 khoa doan gia == khoa doan that", set(s0) == KHOA_DOAN_THAT, sorted(set(s0) ^ KHOA_DOAN_THAT))
    check("A0 khoa tom tat gia == that", set(tom_tat(s0)) == KHOA_TOM_TAT_THAT)
    check("A0 ca dem gia lap loi ngay that (ket thuc truoc bat dau)",
          ca_dem()[1]["endDateTime"] < ca_dem()[1]["startDateTime"], ca_dem()[1]["endDateTime"])

    # A1 12 h mot ca: 240 + 210 + 210 = 660
    items = [tom_tat(*ca12())]
    d, r = lich(items, vn(10))
    check("A1 3 doan, phut 240/210/210", [x["phut"] for x in d["doan"]] == [240, 210, 210], [x["phut"] for x in d["doan"]])
    check("A1 10:00 VN: da qua 240 / tong 660 / SHIFT 1", (r["da_qua"], r["tong"], r["ca_hien_tai"]) == (240, 660, "SHIFT 1"), r)
    check("A1 ket thuc ca 18:00 VN", r["ket_thuc_ca"] and r["ket_thuc_ca"].astimezone(VN).strftime("%H:%M") == "18:00", r)
    check("A1 workTime khop -> khong ghi chu lech", not any("workTime" in g for g in d["ghi_chu"]), d["ghi_chu"])
    _, r = lich(items, vn(10, 15))
    check("A1 giua gio nghi 10:15: da qua van 240, van trong ca", (r["da_qua"], r["ca_hien_tai"]) == (240, "SHIFT 1"), r)
    _, r = lich(items, vn(8))
    check("A1 08:00: 120 phut", r["da_qua"] == 120, r)
    _, r = lich(items, vn(14, 45))
    check("A1 14:45 (sau nghi 14:00-14:30): 240+210+15", r["da_qua"] == 465, r)
    _, r = lich(items, vn(19))
    check("A1 sau ca 19:00: ngoai ca, da qua = tong = 660",
          (r["ca_hien_tai"], r["da_qua"], r["tong"]) == (None, 660, 660), r)
    _, r = lich(items, vn(18))
    check("A1 dung 18:00 (cuoi ca) = het ca", r["ca_hien_tai"] is None and r["da_qua"] == 660, r)

    # A2 8 h hai ca
    items = [tom_tat(*hai_ca8()[:2]), tom_tat(*hai_ca8()[2:])]
    _, r = lich(items, vn(15))
    check("A2 15:00: SHIFT 2, da qua 450+60, tong 900", (r["ca_hien_tai"], r["da_qua"], r["tong"]) == ("SHIFT 2", 510, 900), r)
    _, r = lich(items, vn(13))
    check("A2 13:00: SHIFT 1, tong chi den 14:00 (450)", (r["ca_hien_tai"], r["da_qua"], r["tong"]) == ("SHIFT 1", 390, 450), r)
    _, r = lich(items, vn(23))
    check("A2 23:00 sau ca 2: ngoai ca", r["ca_hien_tai"] is None and r["da_qua"] == 900, r)

    # A3 now truoc ca (ca bat dau 07:00 VN)
    items = [tom_tat(seg("CA01", "00:00", "04:00"))]
    _, r = lich(items, vn(6, 30))
    check("A3 truoc ca: ngoai ca, 0 phut", r["ca_hien_tai"] is None and r["da_qua"] == 0 and r["tong"] == 0, r)

    # A4 ca qua 00:00 (SHIFT 2 18:00-06:00) voi loi ngay cua API that, va voi ngay dung
    for loi in (True, False):
        items = [tom_tat(*ca12()), tom_tat(*ca_dem(loi_ngay=loi))]
        d, r = lich(items, vn(2, 0, ngay=11))
        check("A4 ca dem 02:00 VN 11/09 (loi_ngay=%s): 660+240+210 / tong 660+645" % loi,
              (r["ca_hien_tai"], r["da_qua"], r["tong"]) == ("SHIFT 2", 1110, 1305), (r, d["ghi_chu"]))
        check("A4 ca dem phut 240/210/195 (loi_ngay=%s)" % loi,
              [x["phut"] for x in d["doan"] if x["ca"] == "D001002"] == [240, 210, 195], [x["phut"] for x in d["doan"]])
        check("A4 cuoi ca dem 06:00 VN", r["ket_thuc_ca"] and r["ket_thuc_ca"].astimezone(VN).strftime("%H:%M") == "06:00", r)
        check("A4 ghi chu sua ngay chi khi API lech (loi_ngay=%s)" % loi,
              any("lệch ngày SX" in g for g in d["ghi_chu"]) == loi, d["ghi_chu"])
    # 00-06 VN thuoc ngay SX truoc
    check("A5 05:59 VN 11/09 -> ngay SX 10/09", L.ngay_sx_cua(vn(5, 59, ngay=11)) == D)
    check("A5 06:00 VN 11/09 -> ngay SX 11/09", L.ngay_sx_cua(vn(6, 0, ngay=11)) == date(2026, 9, 11))
    check("A5 22:59Z 10/09 (05:59 VN 11/09) -> 10/09", L.ngay_sx_cua(datetime(2026, 9, 10, 22, 59, tzinfo=UTC)) == D)
    check("A5 now thieu mui gio -> None", L.ngay_sx_cua(datetime(2026, 9, 10, 8)) is None)
    check("A5 moc ngay SX = 23:00Z hom truoc", L.moc_ngay_sx("2026-09-10") == MOC)

    # A6 OVERTIME tinh la phut lam
    items = [tom_tat(*hai_ca8("MO01")[:2]),
             tom_tat(seg("MO01", "07:30", "11:00", ca="D001008", ten="OVERTIME"))]
    d, r = lich(items, vn(16))
    check("A6 OVERTIME 16:00: ca OVERTIME, 450+90 / 450+210", (r["ca_hien_tai"], r["da_qua"], r["tong"]) == ("OVERTIME", 540, 660), r)
    check("A6 doan OT danh dau tang_ca", [x["tang_ca"] for x in d["doan"]] == [False, False, True])
    _, r = lich(items, vn(14, 15))
    check("A6 khoang trong 14:00-14:30 giua ca va OT: ngoai ca", r["ca_hien_tai"] is None and r["da_qua"] == 450, r)

    # A7 line >= 2 process cuoi -> bo; line khong co process cuoi -> ghi chu
    items = [tom_tat(*ca12("SA01")), tom_tat(*ca12("RA01", proc="R1")), tom_tat(*ca12("RA01", proc="R2")),
             tom_tat(*ca12("CA01", final="N"))]
    d, r = lich(items, vn(10))
    check("A7 chi con SA01", {x["line"] for x in d["doan"]} == {"SA01"}, {x["line"] for x in d["doan"]})
    check("A7 ghi chu RA01 2 process cuoi", any("RA01" in g and "2 process cuối" in g for g in d["ghi_chu"]), d["ghi_chu"])
    check("A7 ghi chu CA01 khong process cuoi", any("CA01" in g and "không có process cuối" in g for g in d["ghi_chu"]), d["ghi_chu"])
    check("A7 phut chi tinh SA01", (r["da_qua"], r["tong"]) == (240, 660), r)

    # A8 hai line cung lich -> phut-line cong lai
    items = [tom_tat(*ca12("SA01")), tom_tat(*ca12("RA01"))]
    _, r = lich(items, vn(10))
    check("A8 hai line: 480 / 1320, 2/2 trong ca", (r["da_qua"], r["tong"], r["so_line_trong_ca"]) == (480, 1320, 2), r)
    # hai line khac gio ket thuc -> ghi chu
    items = [tom_tat(*ca12("SA01")), tom_tat(*hai_ca8("RA01")[:2])]
    _, r = lich(items, vn(10))
    check("A8 khac gio ket thuc -> ghi chu", any("giờ khác nhau" in g for g in r["ghi_chu"]), r["ghi_chu"])

    # A9 workTime lech -> ghi chu, dung so tinh ra
    items = [tom_tat(seg("SA01", "23:00", "03:30", "03:00", "03:30", wt=300))]
    d, r = lich(items, vn(12))
    check("A9 workTime lech: phut = 240 tinh ra", d["doan"][0]["phut"] == 240 and r["tong"] == 240, (d["doan"][0]["phut"], r))
    check("A9 ghi chu workTime API = 300", any("workTime API = 300" in g and "240" in g for g in d["ghi_chu"]), d["ghi_chu"])
    for wt in (None, "abc", float("nan"), True):
        s = seg("SA01", "23:00", "03:30", "03:00", "03:30")
        s["workTime"] = wt
        d = L.doan_tu_api([tom_tat(s)], D)
        check("A9 workTime rac %r -> van tinh 240 + ghi chu" % (wt,),
              d["doan"] and d["doan"][0]["phut"] == 240 and any("workTime" in g for g in d["ghi_chu"]), d["ghi_chu"])

    # A10 loc: DELETED, ngay khac, trung, list phang, body {'data'}
    xoa = seg("SA01", "23:00", "03:30", state="DELETED")
    khac = seg("SA01", "23:00", "03:30", ngay="2026-09-11")
    items = [tom_tat(*ca12()), tom_tat(xoa, khac), tom_tat(ca12()[0])]
    d, r = lich(items, vn(10))
    check("A10 bo DELETED / ngay khac / doan trung: van 660", r["tong"] == 660 and len(d["doan"]) == 3, (r, len(d["doan"])))
    check("A10 ghi chu doan trung", any("trùng" in g for g in d["ghi_chu"]), d["ghi_chu"])
    d2 = L.doan_tu_api(ca12(), D)
    d3 = L.doan_tu_api({"data": [tom_tat(*ca12())]}, "2026-09-10")
    check("A10 list doan phang / body {'data'} cung ket qua", len(d2["doan"]) == len(d3["doan"]) == 3)
    # doan chong gio -> bo line
    items = [tom_tat(seg("SA01", "23:00", "03:30"), seg("SA01", "03:00", "05:00"))]
    d = L.doan_tu_api(items, D)
    check("A10 doan chong gio -> bo line, ghi chu", not d["doan"] and any("chồng" in g for g in d["ghi_chu"]), d["ghi_chu"])

    # A11 dau vao rac
    for rac in (None, "abc", 5, [], [None, 1, "x", {}], {"data": None}, [{"workCalendarSummaryItem": [None, 3]}]):
        d = L.doan_tu_api(rac, D)
        r = L.phut_lam(d, vn(10))
        check("A11 rac %r -> 0 doan, ngoai ca" % (rac,), d["doan"] == [] and r["ca_hien_tai"] is None and d["ghi_chu"])
    for ng in ("2026-13-01", "", None, "10/09/2026", datetime(2026, 9, 10), "2026-09-10 ", "​2026-09-10"):
        d = L.doan_tu_api([tom_tat(*ca12())], ng)
        ok = ng in ("2026-09-10 ", "​2026-09-10")
        check("A11 ngay SX %r" % (ng,), bool(d["doan"]) == ok, d["ghi_chu"])
    d = L.doan_tu_api([tom_tat(*ca12())], D)
    r = L.phut_lam(d, datetime(2026, 9, 10, 10))
    check("A11 now thieu mui gio -> khong tinh", r["ca_hien_tai"] is None and any("múi giờ" in g for g in r["ghi_chu"]))
    r = L.phut_lam(d, vn(10, ngay=12))
    check("A11 now ngay khac -> khong tinh", r["ca_hien_tai"] is None and any("không thuộc ngày SX" in g for g in r["ghi_chu"]))
    for now in (None, "2026-09-10T03:00:00Z", 5):
        check("A11 now rac %r" % (now,), L.phut_lam(d, now)["ca_hien_tai"] is None)
    # gio hong trong ban ghi
    s = seg("SA01", "23:00", "03:30")
    s["startDateTime"] = "Invalid Date"
    s["startTime"] = "25:99:00"
    d = L.doan_tu_api([tom_tat(s, *ca12()[1:])], D)
    check("A11 gio hong -> bo doan, ghi chu", len(d["doan"]) == 2 and any("không đặt được" in g for g in d["ghi_chu"]), d["ghi_chu"])
    # Thieu startTime nhung startDateTime dung -> van doc
    s = seg("SA01", "23:00", "03:30", "03:00", "03:30")
    for k in ("startTime", "endTime", "startRestTime", "endRestTime"):
        s.pop(k)
    d = L.doan_tu_api([tom_tat(s)], D)
    check("A11 thieu *Time, co *DateTime -> 240", d["doan"] and d["doan"][0]["phut"] == 240, d)
    # Khong co gio nghi -> doan khong tru gi
    s = seg("SA01", "23:00", "03:30")
    s["startRestDateTime"] = s["endRestDateTime"] = None
    s["startRestTime"] = s["endRestTime"] = None
    d = L.doan_tu_api([tom_tat(s)], D)
    check("A11 gio nghi None -> 270", d["doan"] and d["doan"][0]["phut"] == 270, d)


# ============================================================== B. phep tinh
SX = [{"lineCode": "FC01", "totalPlanQty": 1000, "totalActualQty": 950, "plan_attainment_percent": 95.0},
      {"lineCode": "FC02", "totalPlanQty": 500, "totalActualQty": 400, "plan_attainment_percent": 80.0},
      {"lineCode": "FC03", "totalPlanQty": 100, "totalActualQty": 100, "plan_attainment_percent": 100.0}]
LOI = [{"symptom": "Short", "defect_count": 30, "totalActualQty": 10000, "defect_percent": 0.3},
       {"symptom": "Open", "defect_count": "12", "totalActualQty": 8000, "defect_percent": 0.15}]
LOI_CHI_PCT = [{"symptom": "Short", "defect_percent": 0.3}, {"symptom": "Open", "defect_percent": 0.15}]
OEE = [{"line": "L1", "oee_pct": 72.0, "work_minutes": 600, "loss_minutes": 60, "operating_minutes": 540,
        "ideal_minutes": 432, "actualQty": 1000, "defectQty": 10},
       {"line": "L2", "oee_pct": 40.0, "work_minutes": 300, "loss_minutes": 100, "operating_minutes": 200,
        "ideal_minutes": 120, "actualQty": 400, "defectQty": 40}]
DUNG = [{"line": "L1", "loss_minutes": 120}, {"line": "L2", "loss_minutes": "95,5"}]


def T(loai, rows, **kw):
    spec = {"loai": loai}
    for k in ("cot", "dong", "muc_tieu"):
        if k in kw:
            spec[k] = kw.pop(k)
    return P.tinh(spec, rows, **kw)


def gt(kq, i=0):
    try:
        return kq["ket_qua"][i]["gia_tri"]
    except (IndexError, KeyError, TypeError):
        return None


def kt(kq):
    return kq.get("khong_tinh_duoc") or ""


def phan_b():
    # tong
    r = T("tong", SX, cot="totalActualQty")
    check("B1 tong san luong 1450", gt(r) == 1450 and not kt(r) and r["cong_thuc"] == "Σ " + column_label("totalActualQty", "vi") and "totalActualQty" not in r["cong_thuc"], r)
    r = T("tong", SX, cot="plan_attainment_percent")
    check("B1 tong cot % bi tu choi vi la ty le", gt(r) is None and "tỷ lệ" in kt(r), r)
    r = T("tong", LOI_CHI_PCT, cot="defect_percent")
    check("B1 tong defect_percent tu choi", "tỷ lệ" in kt(r), r)
    r = T("tong", DUNG, cot="loss_minutes")
    check("B1 tong phut dung '95,5' = 215.5", gt(r) == 215.5 and r["ket_qua"][0]["don_vi"] == "phút", r)
    r = T("tong", DUNG)
    check("B1 tong khong cot, chi 1 cot cong duoc -> tu chon", gt(r) == 215.5, r)
    r = T("tong", SX)
    check("B1 tong khong cot, 2 cot cong duoc -> chua ro", "chưa rõ" in kt(r), r)
    r = T("tong", [{"line": "A", "loss_minutes": "1.234"}, {"line": "B", "loss_minutes": "95,5"}], cot="loss_minutes")
    check("B1 '1.234' (EN = 1.234) + '95,5' = 96.734", gt(r) is not None and abs(gt(r) - 96.734) < 1e-9, r)
    r = T("tong", [{"line": "A", "loss_minutes": "1,234"}], cot="loss_minutes")
    check("B1 '1,234' = 1234 nhu chi_so.so", gt(r) == 1234, r)
    r = T("tong", [{"line": "A", "loss_minutes": 5}, {"line": "B", "loss_minutes": None}], cot="loss_minutes")
    check("B1 None -> khong tinh (khong doc thanh 0)", "thiếu số" in kt(r) and gt(r) is None, r)
    for rac in (float("nan"), float("inf"), "abc", "1.234,5,6", "", [], {}):
        r = T("tong", [{"line": "A", "loss_minutes": 5}, {"line": "B", "loss_minutes": rac}], cot="loss_minutes")
        check("B1 gia tri rac %r -> khong tinh" % (rac,), gt(r) is None and kt(r), r)
    r = T("tong", [{"line": "A", "loss_minutes": 1e308}, {"line": "B", "loss_minutes": 1e308}], cot="loss_minutes")
    check("B1 tong tran float -> khong tinh", gt(r) is None and kt(r), r)
    r = T("tong", [{"line": "A", "loss_minutes": -30}, {"line": "B", "loss_minutes": 50}], cot="loss_minutes")
    check("B1 so am: van cong (20) + ghi chu bat thuong", gt(r) == 20 and any("âm" in g for g in r["ghi_chu"]), r)
    r = T("tong", [{"line": "A", "loss_minutes": -0.0}], cot="loss_minutes")
    check("B1 -0.0 -> 0", gt(r) == 0, r)
    r = T("tong", SX, cot="totalActualQty", bang_cat=True)
    check("B1 bang cat -> khong tinh, noi bi cat", "bị cắt" in kt(r) and gt(r) is None, r)
    r = T("tong", SX, cot="totalActualQty", dong=["FC01", "fc02 "], bang_cat=True)
    check("B1 bang cat nhung goi ten dong co mat -> 1350", gt(r) == 1350, r)
    r = T("tong", SX, cot="totalActualQty", ky_mo=True)
    check("B1 ky mo -> ghi chu tinh den luc lay", any("chưa kết thúc" in g for g in r["ghi_chu"]), r)
    r = T("tong", SX, cot="avgTactTime")
    check("B1 cot khong co trong bang -> chua tinh", gt(r) is None and "không có trong bảng" in kt(r), r)
    r = T("tong", [{"line": "A", "avgTactTime": 5}], cot="avgTactTime")
    check("B1 cot trung binh san -> khong cong", "trung bình" in kt(r), r)
    r = T("tong", [{"line": "A", "mystery": 5}], cot="mystery")
    check("B1 cot la -> khong chac, khong tinh", "chưa biết" in kt(r), r)

    # trung binh: ty le = Σtu/Σmau qua chi_so.gop, khac trung binh cong %
    r = T("trung_binh", SX, cot="plan_attainment_percent")
    g = C.gop(SX, "plan_attainment")["gia_tri"]
    tb_cong = round((95 + 80 + 100) / 3, 2)
    check("B2 TB % dat = chi_so.gop (Σ1450/Σ1600)", gt(r) == g and g == round(1450 / 1600 * 100, 2), (r, g))
    check("B2 TB % dat != trung binh cong %", gt(r) != tb_cong, (gt(r), tb_cong))
    check("B2 cong thuc Σtu ÷ Σmau", "Σ" in r["cong_thuc"] and any("không lấy trung bình cộng" in x for x in r["ghi_chu"]), r)
    r = T("trung_binh", OEE, cot="oee_pct")
    check("B2 TB OEE = chi_so.gop oee, != (72+40)/2", gt(r) == C.gop(OEE, "oee")["gia_tri"] and gt(r) != 56.0, r)
    r = T("trung_binh", LOI_CHI_PCT, cot="defect_percent")
    check("B2 bang chi co cot % -> khong gop, khong TB cong", gt(r) is None and "không gộp" in kt(r), r)
    r = T("trung_binh", LOI, cot="defect_percent")
    check("B2 TB % loi = 42/18000", gt(r) == C.gop(LOI, "defect")["gia_tri"], r)
    r = T("trung_binh", [{"line": "A", "ratio": 1}], cot="ratio")
    check("B2 cot ty le khong tu/mau -> khong tinh", "không lấy trung bình cộng" in kt(r), r)
    r = T("trung_binh", DUNG, cot="loss_minutes")
    check("B2 TB phut dung moi dong = 107.75", gt(r) == 107.75, r)
    r = T("trung_binh", SX, cot="plan_attainment_percent", bang_cat=True)
    check("B2 bang cat -> khong tinh", "bị cắt" in kt(r), r)
    r = T("trung_binh", SX, cot="plan_attainment_percent", dong=["FC01", "FC02"])
    check("B2 TB % dat 2 dong = 1350/1500", gt(r) == 90.0, r)
    r = T("trung_binh", [{"lineCode": "A", "totalPlanQty": 0, "totalActualQty": 0, "plan_attainment_percent": None}],
          cot="plan_attainment_percent")
    check("B2 dong dien 0 (KH 0) -> khong gop, khong ra 0", gt(r) is None and kt(r), r)

    # ty trong
    r = T("ty_trong", SX, cot="totalActualQty")
    check("B3 ty trong FC01 = 950/1450", gt(r) == round(950 / 1450 * 100, 2) and len(r["ket_qua"]) == 3, r)
    r = T("ty_trong", SX, cot="totalActualQty", dong=["FC03"])
    check("B3 ty trong mot dong", len(r["ket_qua"]) == 1 and gt(r) == round(100 / 1450 * 100, 2), r)
    r = T("ty_trong", [{"line": "A", "loss_minutes": 0}, {"line": "B", "loss_minutes": 0}], cot="loss_minutes")
    check("B3 tong 0 -> khong chia", gt(r) is None and "không chia" in kt(r), r)
    r = T("ty_trong", [{"line": "A", "loss_minutes": -5}, {"line": "B", "loss_minutes": 10}], cot="loss_minutes")
    check("B3 so am -> khong tinh", "âm" in kt(r), r)
    r = T("ty_trong", SX, cot="plan_attainment_percent")
    check("B3 ty trong cot % -> tu choi", "tỷ lệ" in kt(r), r)
    r = T("ty_trong", SX, cot="totalActualQty", bang_cat=True)
    check("B3 bang cat -> khong tinh", "bị cắt" in kt(r), r)

    # ppm / tren 1000
    r = T("ppm", LOI)
    check("B4 ppm tung dong + gop", [k["gia_tri"] for k in r["ket_qua"]] == [3000.0, 1500.0, C.ppm(42, 18000)], r)
    r = T("tren_1000", LOI)
    check("B4 tren 1000: 3 / 1.5 / gop 2.333", [k["gia_tri"] for k in r["ket_qua"]] == [3.0, 1.5, 2.333], r)
    r = T("ppm", LOI, dong=["open"])
    check("B4 ppm mot dong (khong phan biet hoa)", [k["gia_tri"] for k in r["ket_qua"]] == [1500.0], r)
    r = T("ppm", [{"symptom": "S", "defect_count": 3, "totalActualQty": 0}])
    check("B4 san luong 0 -> None + ghi chu", gt(r) is None and r["ghi_chu"] and not kt(r), r)
    r = T("ppm", LOI_CHI_PCT)
    check("B4 thieu cot loi/san luong -> khong tinh", "thiếu cột" in kt(r), r)
    r = T("ppm", LOI, bang_cat=True)
    check("B4 bang cat: tung dong, khong gop", len(r["ket_qua"]) == 2 and any("bị cắt" in g for g in r["ghi_chu"]), r)

    # chenh lech
    r = T("chenh_lech", SX, cot="totalActualQty", dong=["FC01", "FC02"])
    check("B5 chenh lech FC01 - FC02 = 550", gt(r) == 550, r)
    r = T("chenh_lech", SX, cot="plan_attainment_percent", dong=["FC01", "FC02"])
    check("B5 chenh lech % = 15 diem %", gt(r) == 15 and r["ket_qua"][0]["don_vi"] == "điểm %", r)
    r = T("chenh_lech", SX[:2], cot="totalActualQty")
    check("B5 bang 2 dong khong goi ten -> 550", gt(r) == 550, r)
    r = T("chenh_lech", SX, cot="totalActualQty")
    check("B5 3 dong khong goi ten -> can dung 2", "2 dòng" in kt(r), r)
    r = T("chenh_lech", SX, cot="totalActualQty", dong=["FC01", "FC09"], bang_cat=True)
    check("B5 dong khong co + bang cat -> noi bi cat", "không thấy" in kt(r) and "bị cắt" in kt(r), r)
    r = T("chenh_lech", SX + [dict(SX[0])], cot="totalActualQty", dong=["FC01", "FC02"])
    check("B5 ten khop 2 dong -> khong doan", "không đoán" in kt(r), r)
    r = T("chenh_lech", [{"line": "A", "loss_minutes": "x"}, {"line": "B", "loss_minutes": 1}], cot="loss_minutes")
    check("B5 khong doc duoc -> khong tinh", kt(r), r)

    # dem
    r = T("dem", SX)
    check("B6 dem 3 dong", gt(r) == 3, r)
    r = T("dem", SX + [dict(SX[0])], cot="lineCode")
    check("B6 dem line khac nhau (khu trung) = 3", gt(r) == 3, r)
    r = T("dem", SX, bang_cat=True)
    check("B6 bang cat -> khong dem", "bị cắt" in kt(r), r)

    # con thieu ke hoach / can moi ngay
    r = T("con_thieu_ke_hoach", SX)
    v = {k["nhan"]: k["gia_tri"] for k in r["ket_qua"]}
    check("B7 con thieu 150, dat 90.62% KH", v.get("còn thiếu") == 150 and v.get("đạt % KH") == C.ty_le_dat(1450, 1600), r)
    r = T("con_thieu_ke_hoach", SX, muc_tieu=2000)
    v = {k["nhan"]: k["gia_tri"] for k in r["ket_qua"]}
    check("B7 muc tieu nguoi dung 2000 -> thieu 550", v.get("còn thiếu") == 550 and "mục tiêu người dùng nêu" in v, r)
    r = T("con_thieu_ke_hoach", SX, dong=["FC03"])
    v = {k["nhan"]: k["gia_tri"] for k in r["ket_qua"]}
    check("B7 FC03 dat du -> vuot 0", v.get("vượt") == 0 and "còn thiếu" not in v, r)
    r = T("con_thieu_ke_hoach", SX, muc_tieu=1000)
    v = {k["nhan"]: k["gia_tri"] for k in r["ket_qua"]}
    check("B7 vuot muc tieu 450", v.get("vượt") == 450, r)
    r = T("con_thieu_ke_hoach", [{"lineCode": "A", "totalPlanQty": 0, "totalActualQty": 5}])
    check("B7 KH 0 -> khong tinh", "kế hoạch = 0" in kt(r), r)
    r = T("con_thieu_ke_hoach", DUNG)
    check("B7 bang khong san luong -> khong tinh", "thiếu cột sản lượng" in kt(r), r)
    r = T("con_thieu_ke_hoach", [{"lineCode": "A", "totalActualQty": 5}])
    check("B7 khong KH, khong muc tieu -> khong tinh", "không có cột kế hoạch" in kt(r), r)
    r = T("con_thieu_ke_hoach", SX, bang_cat=True)
    check("B7 bang cat -> khong tinh", "bị cắt" in kt(r), r)
    r = T("con_thieu_ke_hoach", SX, ky_mo=True)
    check("B7 ky mo -> ghi chu", any("chưa kết thúc" in g for g in r["ghi_chu"]), r)
    r = T("can_moi_ngay", SX, ky_mo=True, so_ngay_con_lai=4)
    check("B8 can moi ngay ceil(150/4) = 38", r["ket_qua"][-1]["gia_tri"] == 38, r)
    r = T("can_moi_ngay", SX, ky_mo=False, so_ngay_con_lai=4)
    check("B8 ky dong -> khong tinh", "đã đóng" in kt(r), r)
    for n in (None, 0, -1, 2.5, "abc", float("nan"), 10000, True):
        r = T("can_moi_ngay", SX, ky_mo=True, so_ngay_con_lai=n)
        check("B8 so ngay %r -> khong tinh" % (n,), kt(r) and gt(r) is None, r)
    r = T("can_moi_ngay", SX, ky_mo=True, so_ngay_con_lai="3", muc_tieu=1000)
    check("B8 da vuot -> khong can them", any("đã đạt" in g for g in r["ghi_chu"]), r)

    # Bang rong / rac
    for rac in ([], None, "abc", [None, 1, "x"], {"a": 1}):
        r = T("tong", rac, cot="totalActualQty")
        check("B9 bang rac %r -> khong tinh" % (rac,), gt(r) is None and kt(r), r)
    r = T("dem", [])
    check("B9 bang rong -> 'bảng rỗng'", "bảng rỗng" in kt(r), r)

    # EN
    r = T("tong", SX, cot="plan_attainment_percent", lang="en")
    check("B10 EN tu choi cot %", "rate" in kt(r) and "tỷ lệ" not in kt(r), r)
    r = T("tong", SX, cot="totalActualQty", lang="en-US")
    check("B10 EN nhan", r["ket_qua"][0]["nhan"].startswith("total"), r)
    r = T("trung_binh", SX, cot="plan_attainment_percent", lang="en")
    check("B10 EN TB % dat cung so", gt(r) == C.gop(SX, "plan_attainment")["gia_tri"], r)
    r = T("median", SX, lang="en")
    check("B10 EN phep la -> goi y", "not supported" in kt(r) and "average" in kt(r), r)

    # Khoi van ban cho QA
    r = T("con_thieu_ke_hoach", SX)
    k = P.khoi_van_ban(r)
    check("B11 khoi co so 150 va 'KẾT QUẢ PHÉP TÍNH'", "150" in k and k.startswith("KẾT QUẢ PHÉP TÍNH"), k)
    r["ghi_chu"] = ["x" * 400] * 10
    check("B11 khoi <= 1500 ky tu", len(P.khoi_van_ban(r)) <= P.GIOI_HAN_KHOI)
    check("B11 khoi rac -> ''", P.khoi_van_ban(None) == "" and P.khoi_van_ban("x") == "")
    r = T("tong", SX, cot="plan_attainment_percent")
    check("B11 khoi khi khong tinh duoc", "chưa tính được" in P.khoi_van_ban(r), P.khoi_van_ban(r))


# ============================================================== C. du bao
LICH_OK = {"da_qua": 240, "tong": 660, "ca_hien_tai": "SHIFT 1", "ghi_chu": []}
SX_HOM_NAY = [{"lineCode": "SA01", "totalPlanQty": 3000, "totalActualQty": 1000},
              {"lineCode": "RA01", "totalPlanQty": 3000, "totalActualQty": 450}]


def phan_c():
    r = T("du_bao_cuoi_ca", SX_HOM_NAY, nha_may="TMS", ky_dang_chay=True, lich=LICH_OK)
    db = round(1450 * 660 / 240)
    check("C1 du bao = 1450 x 660/240", gt(r, 1) == db and gt(r) == 1450, r)
    check("C1 nhan + cong thuc co 'dự báo (tuyến tính...)'",
          P.NHAN_DU_BAO_VI in r["ket_qua"][1]["nhan"] and P.NHAN_DU_BAO_VI in r["cong_thuc"], r)
    check("C1 cong thuc co phut da qua/tong 240/660", "240/660" in r["cong_thuc"], r["cong_thuc"])
    check("C1 khoi van ban co 'dự báo'", "dự báo" in P.khoi_van_ban(r))
    r = T("du_bao_cuoi_ca", SX_HOM_NAY, nha_may="FAC01", ky_dang_chay=True, lich=LICH_OK, dong=["SA01"])
    check("C1 FAC01 + mot line: 1000 x 660/240", gt(r, 1) == round(1000 * 660 / 240), r)
    r = T("du_bao_cuoi_ca", SX_HOM_NAY, nha_may="TMS", ky_dang_chay=True, lich=LICH_OK, lang="en")
    check("C1 EN 'forecast (linear...'", P.NHAN_DU_BAO_EN in r["cong_thuc"] and gt(r, 1) == db, r)
    # Lich that tu lich_ca
    d = L.doan_tu_api([tom_tat(*ca12()), tom_tat(*ca12("RA01"))], D)
    lc = L.phut_lam(d, vn(10))
    r = T("du_bao_cuoi_ca", SX_HOM_NAY, nha_may="TMS", ky_dang_chay=True, lich=lc)
    check("C1 noi lich_ca: 480/1320", "480/1,320" in r["cong_thuc"] and gt(r, 1) == round(1450 * 1320 / 480), r)
    # Tu choi
    for nm in ("DJVN", "DJVN1", None, "", "tms2"):
        r = T("du_bao_cuoi_ca", SX_HOM_NAY, nha_may=nm, ky_dang_chay=True, lich=LICH_OK)
        check("C2 nha may %r -> khong du bao, chi TMS" % (nm,), gt(r) is None and "TMS" in kt(r), r)
    r = T("du_bao_cuoi_ca", SX_HOM_NAY, nha_may="tms", ky_dang_chay=True, lich=LICH_OK)
    check("C2 'tms' thuong van la TMS", gt(r, 1) == db, r)
    r = T("du_bao_cuoi_ca", SX_HOM_NAY, nha_may="TMS", ky_dang_chay=False, lich=LICH_OK)
    check("C2 ky khong phai ngay SX dang chay -> khong", "ngày SX đang chạy" in kt(r), r)
    r = T("du_bao_cuoi_ca", SX_HOM_NAY, nha_may="TMS", ky_dang_chay=True, lich=None)
    check("C2 khong lich -> khong, noi MD01010203", "MD01010203" in kt(r), r)
    r = T("du_bao_cuoi_ca", SX_HOM_NAY, nha_may="TMS", ky_dang_chay=True, lich=dict(LICH_OK, ca_hien_tai=None))
    check("C2 ngoai ca -> khong", "ngoài ca" in kt(r), r)
    for dq, tg in ((0, 660), (None, 660), (240, 0), (float("nan"), 660), (-5, 660), (300, 200)):
        r = T("du_bao_cuoi_ca", SX_HOM_NAY, nha_may="TMS", ky_dang_chay=True,
              lich=dict(LICH_OK, da_qua=dq, tong=tg))
        check("C2 phut %r/%r -> khong du bao" % (dq, tg), gt(r) is None and kt(r), r)
    r = T("du_bao_cuoi_ca", SX_HOM_NAY, nha_may="TMS", ky_dang_chay=True, lich=LICH_OK, bang_cat=True)
    check("C2 bang cat -> khong", "bị cắt" in kt(r), r)
    r = T("du_bao_cuoi_ca", [{"lineCode": "A", "totalActualQty": -5}], nha_may="TMS", ky_dang_chay=True, lich=LICH_OK)
    check("C2 san luong am -> khong", "âm" in kt(r), r)
    r = T("du_bao_cuoi_ca", DUNG, nha_may="TMS", ky_dang_chay=True, lich=LICH_OK)
    check("C2 bang khong san luong -> khong", "sản lượng" in kt(r), r)
    lc = L.phut_lam(d, vn(19))
    r = T("du_bao_cuoi_ca", SX_HOM_NAY, nha_may="TMS", ky_dang_chay=True, lich=lc)
    check("C2 lich_ca sau ca -> ngoai ca", "ngoài ca" in kt(r), r)
    # Gac: moi ket qua du bao co so deu kem chu "du bao"
    for lang, chu in (("vi", "dự báo"), ("en", "forecast")):
        r = T("du_bao_cuoi_ca", SX_HOM_NAY, nha_may="TMS", ky_dang_chay=True, lich=LICH_OK, lang=lang)
        so_db = [k for k in r["ket_qua"] if k["gia_tri"] not in (None, 1450)]
        check("C3 (%s) moi so du bao co chu '%s'" % (lang, chu), so_db and all(chu in k["nhan"] for k in so_db), r)


# ============================================================== D. spec LLM gia
def phan_d():
    cot = ["lineCode", "totalActualQty", "plan_attainment_percent"]
    sach, _ = P.kiem_spec({"loai": "tong", "cot": "totalActualQty", "dong": ["FC01", 7], "muc_tieu": "1,000"}, cot)
    check("D1 spec hop le -> sach", sach == {"loai": "tong", "cot": "totalActualQty", "dong": ["FC01", "7"],
                                              "muc_tieu": 1000.0}, sach)
    sach, _ = P.kiem_spec({"loai": " trung_binh ", "cot": "​plan_attainment_percent"}, cot)
    check("D1 loai/cot co khoang trang/ZWSP -> sach", sach == {"loai": "trung_binh", "cot": "plan_attainment_percent"}, sach)
    bo = [("loai la", {"loai": "median"}), ("loai None", {"loai": None}), ("loai so", {"loai": 3}),
          ("loai hoa", {"loai": "TONG"}), ("khong dict", "tong"), ("None", None), ("list", ["tong"]),
          ("cot khong co", {"loai": "tong", "cot": "oee_pct"}), ("cot so", {"loai": "tong", "cot": 5}),
          ("muc tieu am", {"loai": "con_thieu_ke_hoach", "muc_tieu": -5}),
          ("muc tieu 0", {"loai": "con_thieu_ke_hoach", "muc_tieu": 0}),
          ("muc tieu rac", {"loai": "con_thieu_ke_hoach", "muc_tieu": "nhieu"}),
          ("muc tieu NaN", {"loai": "con_thieu_ke_hoach", "muc_tieu": float("nan")}),
          ("muc tieu bool", {"loai": "con_thieu_ke_hoach", "muc_tieu": True}),
          ("dong dict", {"loai": "tong", "dong": [{"a": 1}]}), ("dong 11", {"loai": "tong", "dong": ["a"] * 11}),
          ("dong rong", {"loai": "tong", "dong": ["​"]}), ("dong dai", {"loai": "tong", "dong": ["x" * 81]})]
    for ten, sp in bo:
        sach, ly_do = P.kiem_spec(sp, cot)
        check("D2 %s -> bo spec" % ten, sach is None and ly_do, (sach, ly_do))
    r = P.tinh({"loai": "nhan_doi"}, SX)
    check("D3 phep ngoai danh muc -> 'chưa tính được' + goi y", "chưa tính được" in kt(r) and "tổng" in kt(r)
          and "dự báo cuối ca" in kt(r) and gt(r) is None, r)
    r = P.tinh({"loai": "con_thieu_ke_hoach", "muc_tieu": -100}, SX)
    check("D3 muc tieu am qua tinh -> khong tinh", gt(r) is None and "mục tiêu" in kt(r), r)


# ============================================================== E. tu khoa du phong
def phan_e():
    ca = [("tổng sản lượng bảng trên", "tong"), ("TONG SAN LUONG", "tong"), ("total of the table", "tong"),
          ("tổng hợp lỗi tuần này", None), ("trung bình OEE mấy line này", "trung_binh"),
          ("average attainment", "trung_binh"), ("tr​ung bình", "trung_binh"),
          ("tỷ trọng lỗi Short", "ty_trong"), ("Short chiếm bao nhiêu", "ty_trong"),
          ("ppm của Open", "ppm"), ("tính trên 1 triệu", "ppm"), ("lỗi trên 1000 sản phẩm", "tren_1000"),
          ("per thousand", "tren_1000"), ("chênh lệch FC01 và FC02", "chenh_lech"), ("difference A vs B", "chenh_lech"),
          ("đếm giúp có mấy line", "dem"), ("có bao nhiêu line", "dem"), ("how many lines", "dem"),
          ("ca đêm có bao nhiêu lỗi", None), ("ca dem xem lai", None),
          ("còn thiếu bao nhiêu so với kế hoạch", "con_thieu_ke_hoach"), ("tổng còn thiếu bao nhiêu", "con_thieu_ke_hoach"),
          ("how many more to reach the plan", "con_thieu_ke_hoach"),
          ("mỗi ngày cần bao nhiêu để đạt", "can_moi_ngay"), ("needed per day", "can_moi_ngay"),
          ("đến cuối ca được bao nhiêu?", "du_bao_cuoi_ca"), ("hết ca được bao nhiêu", "du_bao_cuoi_ca"),
          ("by end of shift", "du_bao_cuoi_ca"), ("", None), (None, None), (123, None), ("xin chào", None)]
    for cau, mong in ca:
        check("E1 doan_loai(%r) = %r" % (cau, mong), P.doan_loai(cau) == mong, P.doan_loai(cau))
    t0 = time.process_time()
    for s in ("a " * 50000, "tong " * 20000, "​" * 100000, "chenh " * 30000):
        P.doan_loai(s)
    dt = time.process_time() - t0
    check("E2 cau dai 100k ky tu < 0,5 s", dt < 0.5, dt)
    t = tempfile.mkdtemp(prefix="b65_3_")
    try:
        hong = os.path.join(t, "hong.yaml")
        with open(hong, "w", encoding="utf-8") as f:
            f.write("tu_khoa: [\n  - loai: tong\n")
        # BAI58 policy (a): yaml hong khong con "-> None, khong nem" ma nem YamlChatLoi kem ten tep + dong.
        try:
            P.doan_loai("tổng", path=hong)
            err_hong = None
        except YamlChatLoi as e:
            err_hong = e
        check("E3 yaml hong -> nem YamlChatLoi kem ten tep + dong", isinstance(err_hong, YamlChatLoi) and "hong.yaml" in str(err_hong) and ("dong" in str(err_hong) or "line" in str(err_hong)), err_hong)
        sai = os.path.join(t, "sai.yaml")
        with open(sai, "w", encoding="utf-8") as f:
            f.write("tu_khoa:\n  - loai: tong\n    mau: ['(', 'tong']\n  - loai: la\n    mau: ['x']\n")
        check("E3 regex sai bi bo, regex dung van chay", P.doan_loai("tong", path=sai) == "tong")
        check("E3 file khong co -> None", P.doan_loai("tong", path=os.path.join(t, "khong.yaml")) is None)
    finally:
        import shutil
        shutil.rmtree(t)
    # Moi loai trong yaml deu thuoc LOAI, khong co nguong
    raw = open(P._DUONG_DAN_YAML, encoding="utf-8").read()
    check("E4 yaml khong co nguong/target KPI", not re.search(r"(?im)^\s*(nguong|target|kpi)\s*:", raw))
    check("E4 yaml du 10 loai", {l for l, _ in P.nap_tu_khoa()} == set(P.LOAI), {l for l, _ in P.nap_tu_khoa()})


# ============================================================== F. gac ma nguon
_PCT = re.compile(r"\*\s*100(?:\.0*)?(?![\d._])|(?<![\w.])100(?:\.0*)?\s*\*|\*\s*1_?000_?000\b|/\s*10000\b")


def phan_f():
    for mod in (P, L):
        src = open(mod.__file__, encoding="utf-8").read()
        check("F1 %s: 0 phep chia ty le x100 (di qua chi_so)" % os.path.basename(mod.__file__),
              not _PCT.search(src), _PCT.findall(src))
        check("F2 %s: khong doc nguong KPI / danh_gia.yaml" % os.path.basename(mod.__file__),
              not re.search(r"danh_gia|nap_nguong|DEFAULT_KPI|kpi_target", src))
        check("F3 %s: khong cham dat / khong dat" % os.path.basename(mod.__file__),
              not re.search(r"không đạt|chưa đạt|đạt chuẩn|failed target|below target", src))
        check("F4 %s: khong co 'TÍNH TOÁN' / 'CALCULATE'" % os.path.basename(mod.__file__),
              "TÍNH TOÁN" not in src and "CALCULATE" not in src)
        raw = open(mod.__file__, "rb").read()
        check("F5 %s: khong byte dieu khien" % os.path.basename(mod.__file__),
              all(raw.count(bytes([b])) == 0 for b in (0, 8, 11, 12, 27)))
    src = open(P.__file__, encoding="utf-8").read()
    check("F6 phep_tinh dung chi_so.gop / ty_le_dat / ppm / ty_le",
          all(("chi_so." + h) in src for h in ("gop(", "ty_le_dat(", "ppm(", "ty_le(", "so(")))
    check("F7 lich_ca khong doc startShiftDateTime/endShiftDateTime (API that chep sai)",
          "ShiftDateTime\")" not in open(L.__file__, encoding="utf-8").read())


# ============================================================== G. dot bien
def _chay_sai(ham):
    global _ghi_sai
    _ghi_sai = []
    try:
        ham()
    except Exception as e:  # noqa: BLE001 — dot bien lam nem loi cung tinh la bo test bat duoc
        _ghi_sai.append("nem %s" % type(e).__name__)
    out, _ghi_sai = _ghi_sai, None
    return out


def phan_g():
    goc = L._chong_nghi
    L._chong_nghi = lambda d, a, b: 0.0
    try:
        sai = _chay_sai(phan_a)
    finally:
        L._chong_nghi = goc
    check("G1 dot bien bo tru gio nghi -> phan A HONG", any("A1" in s for s in sai), sai[:5])
    goc_tl, goc_cong = P.la_cot_ty_le, dict(P._COT_CONG)
    P.la_cot_ty_le = lambda c: False
    P._COT_CONG["plan_attainment_percent"] = "%"
    try:
        sai = _chay_sai(phan_b)
    finally:
        P.la_cot_ty_le = goc_tl
        P._COT_CONG.clear()
        P._COT_CONG.update(goc_cong)
    check("G2 dot bien cho cong cot % -> phan B HONG (B1 tong % / B2 TB %)",
          any(s.startswith("B1 tong cot %") for s in sai) and any(s.startswith("B2 TB % dat") for s in sai), sai[:5])
    goc_gop = P.chi_so.gop

    class _ChiSoGia:
        def __getattr__(self, k):
            return getattr(C, k)

        @staticmethod
        def gop(rows, ten):
            # Dot bien: trung binh cong cac % thay vi Σtu/Σmau
            vals = [C.so(r.get("plan_attainment_percent") or r.get("oee_pct")) for r in rows]
            vals = [v for v in vals if v is not None]
            return {"gop": bool(vals), "gia_tri": round(sum(vals) / len(vals), 2) if vals else None,
                    "cach_gop": "TB", "ly_do": None if vals else "x"}
    P.chi_so = _ChiSoGia()
    try:
        sai = _chay_sai(phan_b)
    finally:
        P.chi_so = C
    check("G3 dot bien TB cong % -> phan B HONG", any(s.startswith("B2") for s in sai), sai[:5])
    check("G3 khoi phuc chi_so", P.chi_so is C and goc_gop is C.gop)
    # Sau dot bien, cac phan van DAT
    check("G4 sau khoi phuc: A + B sach", not _chay_sai(phan_a) and not _chay_sai(phan_b))


phan_a()
phan_b()
phan_c()
phan_d()
phan_e()
phan_f()
phan_g()
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, n_ca))
sys.exit(1 if fails else 0)
