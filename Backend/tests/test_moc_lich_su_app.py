# -*- coding: utf-8 -*-
"""B65-3d luot 3 — lich su ky dong tu kho (app._lich_su_cho_bang) noi vao nhan_dinh/van_ban. dw_reader GIA.

  A. Ky mo (hom nay nam trong ky) -> None, 0 luot kho. Kho tat -> ghi chu, 0 luot kho.
  B. Ky dong thang / ngay / quy: ky truoc dung do dai (9 -> 8; 15/10 -> 14/10; quy 3 -> quy 2) + 3 thang lich truoc from.
  C. Phia thieu: calendar chua dong / DwUnavailable / loi la -> bo phia + ghi chu, khong nem, KHONG goi API thay.
  D. FAC01 / DJVN1 khong lan (kho duoc goi dung ma nha may); bang da loc line -> bo + ghi chu (khong so lech pham vi).
  E. Σ/Σ: ky truoc = Σtu / Σmau (khong trung binh %); OEE di qua dong_oee_kho; van ban mau; so ⊂ kiem_so.
  F. Dot bien (hoan nguyen): trung binh %; bo dieu kien ky dong; goi API khi kho loi -> bo kiem phai HONG.

0 Groq, 0 MES, 0 DB. Chay: python tests/test_moc_lich_su_app.py (tu Backend).
"""
import asyncio
import datetime as dt
import inspect
import io
import os
import sys
from datetime import timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-b65", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
       "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "false", "DW_READ_ENABLED": "false",
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
       "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b65:x@127.0.0.1:1/khong_co"}
for _k, _v in ENV.items():
    os.environ.setdefault(_k, _v)

from app.dw import gio_vn  # noqa: E402
from app.ai import kiem_so as K  # noqa: E402
from app.ai import moc_noi_tai as MOC  # noqa: E402
from app.ai import nhan_dinh as N  # noqa: E402
import app.app as A  # noqa: E402
from app.adapters import dw_reader as DW  # noqa: E402

fails = 0
n_ca = 0
_ghi_sai = None
VN = timezone(timedelta(hours=7))
_ORIG = gio_vn.bay_gio
D = dt.date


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


def dat_gio(y, m, d, h, mi=0):
    moc = dt.datetime(y, m, d, h, mi, tzinfo=VN)
    gio_vn.bay_gio = lambda now=None: _ORIG(now if now is not None else moc)


def dat_ngay(y, m, d):
    moc = dt.datetime(y, m, d, 10, 0, tzinfo=VN)
    gio_vn.bay_gio = lambda now=None: _ORIG(now if now is not None else moc)


class API_GIA:
    """Dem so lan 'duong API thay' bi goi (khong duoc goi bao gio)."""
    def __init__(self):
        self.n = 0

    async def goi(self):
        self.n += 1


class KhoGia:
    """dw_reader gia: ghi moi luot; che do theo ma nha may."""
    def __init__(self, enabled=True, dong=True, loi=None, po=None, oee=None):
        self.enabled, self.dong, self.loi, self.po, self.oee = enabled, dong, loi, po, oee
        self.goi = []   # (ham, ma, frm, to)

    def cai(self):
        self.goc = {n: getattr(DW, n) for n in ("enabled", "calendar_range_closed", "po_range", "oee_range")}
        DW.enabled = lambda: self.enabled

        async def cal(code, frm, to, now_vn=None):
            self.goi.append(("cal", code, frm, to))
            if isinstance(self.dong, dict):
                ok = self.dong.get((frm, to), True)
            else:
                ok = self.dong
            return {"start_vn": frm, "end_vn": to, "months": [], "snapshot": "01/10"} if ok else None

        async def po(code, frm, to):
            self.goi.append(("po", code, frm, to))
            if self.loi is not None:
                raise self.loi
            r = self.po(code, frm, to) if callable(self.po) else self.po
            return {"rows": r, "snapshot": "01/10"}

        async def oee(code, frm, to):
            self.goi.append(("oee", code, frm, to))
            if self.loi is not None:
                raise self.loi
            r = self.oee(code, frm, to) if callable(self.oee) else self.oee
            return {"rows": r, "snapshot": "01/10"}
        DW.calendar_range_closed, DW.po_range, DW.oee_range = cal, po, oee
        return self

    def tra(self):
        for n, f in self.goc.items():
            setattr(DW, n, f)

    def so_luot_kho(self):
        return len(self.goi)


def chay(kho, rows, nguon, loc=None):
    kho.cai()
    try:
        return asyncio.run(A._lich_su_cho_bang(rows, nguon, loc))
    finally:
        kho.tra()


def nguon(fac, tu, den):
    return {"factory": fac, "from": tu, "to": den, "entity": "production"}


HIEN = [{"lineCode": "SA01", "totalPlanQty": 1000, "totalActualQty": 800, "totalDefectQty": 8},
        {"lineCode": "RA01", "totalPlanQty": 1000, "totalActualQty": 600, "totalDefectQty": 6}]


def po_kho(ds):
    """ds: [(line, plan, actual, defect)] -> dong po_range."""
    return [{"plan_date": "2026-08-05", "line_code": l, "model_code": "M", "po_count": 1.0, "plan_qty": float(p),
             "actual_qty": float(a), "defect_qty": float(d), "tact_sum": 0.0, "tact_po_count": 0.0} for l, p, a, d in ds]


KY_TRUOC = [("SA01", 1000, 900, 9), ("SA01", 100, 10, 1), ("RA01", 1000, 500, 5)]
BA_THANG = [("SA01", 3000, 2400, 24), ("RA01", 3000, 1500, 15)]


def po_theo_khoang(code, frm, to):
    return po_kho(KY_TRUOC if frm == D(2026, 8, 1) and to == D(2026, 8, 31) else BA_THANG)


def la_so(nd, vi=True):
    vb = N.van_ban(nd, vi)
    return vb, [x["gia_tri"] for x in K.kiem(vb, None, {"nhan_dinh": [nd]})["so_la"]]


def bo_kiem(api):
    # --- A. ky mo / kho tat
    dat_ngay(2026, 10, 15)
    k = KhoGia(po=po_theo_khoang)
    r = chay(k, HIEN, nguon("FAC01", "2026-10-01", "2026-10-15"))
    check("A1 ky mo (to = hom nay) -> None", r is None, r)
    check("A2 ky mo -> 0 luot kho", k.so_luot_kho() == 0, k.goi)
    k = KhoGia(po=po_theo_khoang)
    r = chay(k, HIEN, nguon("FAC01", "2026-10-01", "2026-10-31"))
    check("A3 ky mo ca thang nay -> None, 0 luot kho", r is None and k.so_luot_kho() == 0, k.goi)
    k = KhoGia(enabled=False, po=po_theo_khoang)
    r = chay(k, HIEN, nguon("FAC01", "2026-09-01", "2026-09-30"))
    check("A4 kho tat -> 0 luot kho", k.so_luot_kho() == 0, k.goi)
    check("A5 kho tat -> ghi chu, khong so", isinstance(r, list) and r and not r[0]["co"] and r[0]["ghi_chu"], r)

    # --- A'. ca dem: ngay SX 06:00 -> 06:00 (ky hom qua van mo luc 00:00-05:59)
    dat_gio(2026, 10, 16, 2)
    k = KhoGia(po=po_theo_khoang)
    r = chay(k, HIEN, nguon("FAC01", "2026-10-15", "2026-10-15"))
    check("A6 02:00 hoi 'hom qua' (to = D-1) -> ky mo, None, 0 luot kho", r is None and k.so_luot_kho() == 0, (r, k.goi))
    dat_gio(2026, 10, 16, 6)
    k = KhoGia(po=po_theo_khoang)
    r = chay(k, HIEN, nguon("FAC01", "2026-10-15", "2026-10-15"))
    check("A7 06:00 hoi 'hom qua' -> ky dong, doc kho", bool(r) and r[0]["co"] and k.so_luot_kho() > 0, (r, k.goi))
    dat_gio(2027, 1, 1, 2)
    k = KhoGia(po=po_theo_khoang)
    r = chay(k, HIEN, nguon("FAC01", "2026-12-01", "2026-12-31"))
    check("A8 01/01 02:00 hoi thang 12 -> ky mo, 0 luot kho", r is None and k.so_luot_kho() == 0, (r, k.goi))
    dat_ngay(2026, 10, 15)

    # --- B. ky dong thang / ngay / quy
    k = KhoGia(po=po_theo_khoang)
    r = chay(k, HIEN, nguon("FAC01", "2026-09-01", "2026-09-30"))
    kho_po = [(g[2], g[3]) for g in k.goi if g[0] == "po"]
    check("B1 thang 9 -> doc ky truoc 01-31/08 va 3 thang 01/06-31/08",
          kho_po == [(D(2026, 8, 1), D(2026, 8, 31)), (D(2026, 6, 1), D(2026, 8, 31))], k.goi)
    check("B1b co so sanh 2 phia", bool(r) and r[0]["co"] and [x["phia"] for x in r[0]["so"]] == ["ky_truoc", "ba_thang"], r)
    k = KhoGia(po=po_theo_khoang)
    dat_ngay(2026, 10, 16)
    chay(k, HIEN, nguon("FAC01", "2026-10-15", "2026-10-15"))
    check("B2 ngay 15/10 -> ky truoc 14/10 + 3 thang 01/07-30/09",
          [(g[2], g[3]) for g in k.goi if g[0] == "po"] == [(D(2026, 10, 14), D(2026, 10, 14)), (D(2026, 7, 1), D(2026, 9, 30))],
          k.goi)
    k = KhoGia(po=po_theo_khoang)
    chay(k, HIEN, nguon("FAC01", "2026-07-01", "2026-09-30"))
    check("B3 quy 3 -> quy 2 (01/04-30/06) + 3 thang 01/04-30/06",
          [(g[2], g[3]) for g in k.goi if g[0] == "po"] == [(D(2026, 4, 1), D(2026, 6, 30))] * 2, k.goi)
    check("B3b moi khoang deu qua calendar_range_closed truoc khi doc", [g[0] for g in k.goi] == ["cal", "po", "cal", "po"], k.goi)

    # --- C. phia thieu
    dat_ngay(2026, 10, 15)
    k = KhoGia(dong={(D(2026, 8, 1), D(2026, 8, 31)): False}, po=po_theo_khoang)
    r = chay(k, HIEN, nguon("FAC01", "2026-09-01", "2026-09-30"))
    check("C1 ky truoc chua dong -> chi con phia 3 thang + ghi chu",
          r and r[0]["co"] and [x["phia"] for x in r[0]["so"]] == ["ba_thang"] and r[0]["ghi_chu"], r)
    check("C1b ky truoc chua dong -> KHONG doc po_range cua no", [(g[2], g[3]) for g in k.goi if g[0] == "po"]
          == [(D(2026, 6, 1), D(2026, 8, 31))], k.goi)
    k = KhoGia(dong=False, po=po_theo_khoang)
    r = chay(k, HIEN, nguon("FAC01", "2026-09-01", "2026-09-30"))
    check("C2 ca hai chua dong (snapshot thieu) -> khong so + ghi chu, 0 po_range",
          r and not r[0]["co"] and r[0]["ghi_chu"] and not any(g[0] == "po" for g in k.goi), r)
    for ten, loi in (("DwUnavailable", DW.DwUnavailable("hong")), ("RuntimeError", RuntimeError("la")),
                     ("KeyError", KeyError("x"))):
        k = KhoGia(loi=loi, po=po_theo_khoang)
        try:
            r = chay(k, HIEN, nguon("FAC01", "2026-09-01", "2026-09-30"))
            nem = None
        except BaseException as e:  # noqa: BLE001
            r, nem = None, e
        check("C3 %s -> khong nem" % ten, nem is None, nem)
        check("C3 %s -> ghi chu, khong so" % ten, r and not r[0]["co"] and r[0]["ghi_chu"], r)
        check("C3 %s -> khong goi API thay" % ten, api.n == 0, api.n)
    check("C4 API thay khong bi goi o bat ky ca nao", api.n == 0, api.n)

    # --- D. nha may, bang loc
    for fac, ma in (("FAC01", "FAC01"), ("DJVN1", "DJVN1")):
        k = KhoGia(po=po_theo_khoang)
        chay(k, HIEN, nguon(fac, "2026-09-01", "2026-09-30"))
        check("D1 %s: moi luot kho dung ma nha may cua cau hoi" % fac, k.goi and all(g[1] == ma for g in k.goi), k.goi)
    k = KhoGia(po=po_theo_khoang)
    r = chay(k, HIEN, nguon("FAC01", "2026-09-01", "2026-09-30"), loc={"factoryCode": "FAC01", "from": "2026-09-01",
                                                                      "to": "2026-09-30", "lineCode": "SA01"})
    check("D2 bang loc line -> 0 luot kho, ghi chu pham vi", k.so_luot_kho() == 0 and r and not r[0]["co"]
          and "lineCode" in r[0]["ghi_chu"][0], r)
    k = KhoGia(po=po_theo_khoang)
    r = chay(k, HIEN, nguon("FAC01", "2026-09-01", "2026-09-30"), loc={"factoryCode": "FAC01", "limit": 1000, "lineCode": ""})  # B80: limit < 1000 la thu hep
    check("D3 loc rong / limit trang du khong phai bo loc -> van so", r and r[0]["co"], r)

    # --- D4. bo khoa IN THAT tu QueryBuilder/tool_selector (offline, khong MES/Groq): finalYn/reflect/factoryCode/from/to
    # la khoa he thong, tuong duong kho (chu SP 30/09) -> van co lich su; chi line cua nguoi dung moi bo + ghi chu.
    f_san_luong = {"factoryCode": "TMS", "from": "2026-09-01", "to": "2026-09-30", "finalYn": "Y", "reflect": "Y"}
    f_oee = {"factoryCode": "TMS", "from": "2026-09-01", "to": "2026-09-30"}
    f_line = {"factoryCode": "TMS", "lineCode": "CA01", "from": "2026-09-01", "to": "2026-09-30"}
    for ten, f, co in (("D4a san luong TMS (finalYn+reflect mac dinh)", f_san_luong, True),
                       ("D4b OEE TMS", f_oee, True), ("D4c san luong line CA01", f_line, False)):
        k = KhoGia(po=po_theo_khoang)
        r = chay(k, HIEN, nguon("FAC01", "2026-09-01", "2026-09-30"), loc=f)
        if co:
            check(ten + ": co lich su, khong ghi chu loc", r and r[0]["co"] and "lọc" not in " ".join(r[0].get("ghi_chu") or []), r)
        else:
            check(ten + ": bo lich su + ghi chu lineCode", k.so_luot_kho() == 0 and r and not r[0]["co"]
                  and "lineCode" in r[0]["ghi_chu"][0], r)
    k = KhoGia(po=po_theo_khoang)
    r = chay(k, HIEN, nguon("FAC01", "2026-09-01", "2026-09-30"), loc=dict(f_san_luong, finalYn="N"))
    check("D4d finalYn=N thu hep khac kho -> bo + ghi chu finalYn, 0 luot kho",
          k.so_luot_kho() == 0 and r and not r[0]["co"] and "finalYn" in r[0]["ghi_chu"][0], r)
    k = KhoGia(po=po_theo_khoang)
    r = chay(k, HIEN, nguon("FAC01", "2026-09-01", "2026-09-30"), loc=dict(f_san_luong, finalYn=" y ", reflect="Y"))
    check("D4e finalYn=' y ' (strip/upper) = Y -> van so", r and r[0]["co"], r)
    k = KhoGia(po=po_theo_khoang)
    r = chay(k, HIEN, nguon("FAC01", "2026-09-01", "2026-09-30"), loc=dict(f_san_luong, reflect="N"))
    check("D4f reflect=N -> bo + ghi chu reflect", k.so_luot_kho() == 0 and r and not r[0]["co"]
          and "reflect" in r[0]["ghi_chu"][0], r)
    k = KhoGia(po=po_theo_khoang)
    r = chay(k, HIEN, nguon("FAC01", "2026-09-01", "2026-09-30"), loc=dict(f_san_luong, line_code="SA01"))
    check("D4g khoa la line_code (deny-by-default) -> bo", k.so_luot_kho() == 0 and r and not r[0]["co"]
          and "line_code" in r[0]["ghi_chu"][0], r)

    # --- D5. chieu defect: ty le loi THAP hon ky truoc = "tot hon" (thap_tot), khong phai "kem hon"
    ls_def = [{"totalActualQty": 1000, "totalDefectQty": 10}]                   # 1,00%
    k = KhoGia(po=lambda c, f, t: po_kho([("SA01", 1000, 1000, 50)]))           # ky truoc 5,00%
    r = chay(k, ls_def, nguon("FAC01", "2026-09-01", "2026-09-30"))
    x = (r or [{}])[0].get("so") or [{}]
    check("D5 defect thap hon ky truoc -> 'thấp hơn' + 'tốt hơn'", r and r[0].get("chi_so") == "defect"
          and x[0].get("huong") == "thấp hơn" and x[0].get("danh_gia") == "tốt hơn", r)

    # --- E. Σ/Σ, OEE, van ban, kiem so
    k = KhoGia(po=po_theo_khoang)
    r = chay(k, HIEN, nguon("FAC01", "2026-09-01", "2026-09-30"))
    ls = r[0]
    kt = next(x for x in ls["so"] if x["phia"] == "ky_truoc")
    sigma = round((900 + 10 + 500) / (1000 + 100 + 1000) * 100, 2)   # 67.14
    tb_pct = (900 / 1000 * 100 + 10 / 100 * 100 + 500 / 1000 * 100) / 3   # 49.99 neu TB cong % (sai)
    check("E1 ky truoc = Σtu/Σmau (%.2f), khong TB %% (%.2f)" % (sigma, tb_pct), abs(kt["gia_tri"] - sigma) < 0.01
          and abs(kt["gia_tri"] - tb_pct) > 1, kt)
    check("E2 chi so plan_attainment, hien Σ/Σ 70", ls["chi_so"] == "plan_attainment"
          and abs(ls["hien"]["gia_tri"] - 70.0) < 0.01, ls.get("hien"))
    check("E3 theo line (2 line khop khoa kho line_code <-> lineCode)", ls["theo"] == "line" and len(ls["line"]) == 2, ls["line"])
    nd = N.nhan_dinh(HIEN, "production", ky=("2026-09-01", "2026-09-30"), nguon=nguon("FAC01", "2026-09-01", "2026-09-30"),
                     lich_su=r)
    check("E4 nd['moc']['lich_su'] co du lieu (ky dong)", nd["moc"].get("lich_su") and nd["moc"]["lich_su"][0]["co"], nd["moc"])
    for vi in (True, False):
        vb, la = la_so(nd, vi)
        check("E5 %s van ban co 'Lich su ky dong'" % vi, ("Lịch sử kỳ đóng" if vi else "Closed-period history") in vb, vb)
        check("E6 %s moi so van ban ⊂ tap_hop_le (la: %s)" % (vi, la[:5]), not la, la)
        check("E7 %s khong 'dat / khong dat'" % vi, "không đạt" not in vb and "not met" not in vb.lower(), vb)
    # OEE: di qua oee_range + dong_oee_kho (ten cot kho -> ten chuan)
    oee_rows = [{"lineCode": "SA01", "work_minutes": 1000.0, "operating_minutes": 800.0, "loss_minutes": 200.0,
                 "ideal_minutes": 700.0, "actual_qty": 900.0, "defect_qty": 9.0, "no_tact_qty": 0.0}]

    def oee_kho(code, frm, to):
        return [{"date": "2026-08-%02d" % d_, "line_code": "SA01", "work_minutes": 500.0, "line_loss_minutes": 100.0,
                 "out_qty": 400.0, "defect_qty_manual": 4.0, "ideal_minutes": 300.0, "no_tact_qty": 0.0} for d_ in (1, 2)]
    k = KhoGia(oee=oee_kho)
    r = chay(k, oee_rows, nguon("FAC01", "2026-09-01", "2026-09-30"))
    check("E8 bang OEE -> doc oee_range, khong po_range", r and r[0]["chi_so"] == "oee" and any(g[0] == "oee" for g in k.goi)
          and not any(g[0] == "po" for g in k.goi), (r, k.goi))
    check("E9 OEE ky truoc co so (OA=Σwork-Σloss / Σwork ...)", r and r[0]["co"] and r[0]["so"][0]["gia_tri"] is not None, r)
    # bang khong gop duoc (chi cot %) -> None, 0 luot kho
    k = KhoGia(po=po_theo_khoang)
    r = chay(k, [{"lineCode": "SA01", "plan_attainment_percent": 80}], nguon("FAC01", "2026-09-01", "2026-09-30"))
    check("E10 bang chi co cot %% -> None, 0 luot kho", r is None and k.so_luot_kho() == 0, r)
    # rac
    for rac in (None, [], "x", [1, 2], {"a": 1}):
        k = KhoGia(po=po_theo_khoang)
        try:
            r = chay(k, rac, nguon("FAC01", "2026-09-01", "2026-09-30"))
            ok = r is None
        except BaseException:  # noqa: BLE001
            ok = False
        check("E11 rac %r -> None khong nem" % (rac,), ok)
    for ng in (None, {}, nguon("FAC01", "", ""), nguon("FAC01", "xx", "yy"), nguon("", "2026-09-01", "2026-09-30"),
               nguon("FAC01", "2026-09-30", "2026-09-01")):
        k = KhoGia(po=po_theo_khoang)
        try:
            r = chay(k, HIEN, ng)
            ok = r is None and k.so_luot_kho() == 0
        except BaseException:  # noqa: BLE001
            ok = False
        check("E12 nguon rac %r -> None, 0 luot kho" % (ng,), ok)


def dot_bien(api):
    global _ghi_sai
    src = inspect.getsource(A._lich_su_cho_bang)
    goc = A._lich_su_cho_bang
    goc_gop = MOC._gop_ls
    goc_hep = A._khoa_loc_hep
    out = []

    def chay_dot(ten, ap, hoan):
        global _ghi_sai
        _ghi_sai = []
        try:
            ap()
            bo_kiem(api)
        finally:
            hoan()
            gio_vn.bay_gio = _ORIG
        out.append((ten, _ghi_sai))
        _ghi_sai = None
        api.n = 0

    def sua(cu, moi):
        assert cu in src, cu
        ns = {}
        exec(compile(src.replace(cu, moi), "<dot_bien>", "exec"), A.__dict__, ns)
        return ns["_lich_su_cho_bang"]

    def tb_pct(rows, t):
        v = []
        for r in rows:
            p = r.get("plan_qty", r.get("totalPlanQty"))
            a = r.get("actual_qty", r.get("totalActualQty"))
            if p:
                v.append(a / p * 100)
        return (round(sum(v) / len(v), 2), "") if v else (None, "khong")
    chay_dot("trung binh % thay Σ/Σ", lambda: setattr(MOC, "_gop_ls", tb_pct), lambda: setattr(MOC, "_gop_ls", goc_gop))
    chay_dot("bo dieu kien ky dong",
             lambda: setattr(A, "_lich_su_cho_bang", sua(" or _lc.ky_con_chay_sx(k_den)", "")),
             lambda: setattr(A, "_lich_su_cho_bang", goc))
    chay_dot("ky mo theo ngay LICH (loi ca dem)",
             lambda: setattr(A, "_lich_su_cho_bang", sua("_lc.ky_con_chay_sx(k_den)",
                                                          "gio_vn.ky_con_chay(k_den, _gio_hien_tai().date())")),
             lambda: setattr(A, "_lich_su_cho_bang", goc))
    ds_goc = A._KHOA_TRUNG_LAP
    yn_goc = A._KHOA_YN
    chay_dot("danh sach trang (khoa la lot)",
             lambda: setattr(A, "_khoa_loc_hep", lambda loc: sorted(
                 str(k) for k, v in (loc.items() if isinstance(loc, dict) else [])
                 if v not in (None, "", [], {}) and k in ("lineCode", "modelCode"))),
             lambda: setattr(A, "_khoa_loc_hep", goc_hep))
    chay_dot("finalYn bat ky gia tri la trung lap",
             lambda: setattr(A, "_KHOA_YN", frozenset()) or setattr(A, "_KHOA_TRUNG_LAP", ds_goc | {"finalyn", "reflect"}),
             lambda: (setattr(A, "_KHOA_YN", yn_goc), setattr(A, "_KHOA_TRUNG_LAP", ds_goc)))
    def dao_defect():
        goc_h = MOC._huong_ls
        MOC._huong_ls = lambda c, ch: goc_h(c, {"thap_tot": "cao_tot"}.get(ch, ch))
        return goc_h
    _h = {}
    chay_dot("dao chieu defect",
             lambda: _h.update(g=dao_defect()), lambda: setattr(MOC, "_huong_ls", _h["g"]))
    A._API_GIA = api
    chay_dot("goi API thay khi kho loi",
             lambda: setattr(A, "_lich_su_cho_bang", sua('logger.info("[Moc] lich su kho bo qua (%s)", type(e).__name__)',
                                                         "await _API_GIA.goi()")),
             lambda: setattr(A, "_lich_su_cho_bang", goc))
    return out


if __name__ == "__main__":
    api = API_GIA()
    bo_kiem(api)
    ket = dot_bien(api)
    for ten, sai in ket:
        check("F dot bien '%s' bi bat (%d ca do)" % (ten, len(sai)), len(sai) > 0)
    gio_vn.bay_gio = _ORIG
    print("DAT — 0 loi / %d ca" % n_ca if not fails else "HONG — %d loi / %d ca" % (fails, n_ca))
    sys.exit(1 if fails else 0)
