# -*- coding: utf-8 -*-
"""B65-3d luot 2 — noi moc noi tai vao nhan_dinh + app.py (_nhip_cho_bang), oee_service gia.

  A. Moc trong nhan_dinh/van_ban: ky mo 1 ngay TMS co "nhip" / "ca đã qua" / "% KH"; ky dong khong nhip; DJVN
     bo nhip + ghi chu; ky nhieu ngay bo + ghi chu; cau "chua danh gia cuoi ngay" co o ky mo; khong "đạt / không đạt".
  B. Tran 1500 ky tu: dong moc con, dong sau (xep hang) bi cat truoc; moi so van_ban ⊂ kiem_so.tap_hop_le.
  C. app._nhip_cho_bang voi lich_hom_nay gia: TMS ky mo 1 ngay goi dung 1 lan; nhieu ngay / DJVN / ky dong khong goi;
     MES loi, MesAuthError, None, doan rong -> khong nem, nhip None.
  D. Dot bien (hoan nguyen): bo dieu kien ky mo, dao dau nhip, bo cau "chua danh gia cuoi ngay" -> bo kiem phai HONG.

0 Groq, 0 MES. Chay: python tests/test_b65_3d_l2.py (tu Backend).
"""
import asyncio
import datetime as dt
import inspect
import io
import os
import re
import sys
from datetime import datetime, timedelta, timezone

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
from app.ai import lich_ca as L  # noqa: E402
from app.ai import moc_noi_tai as MOC  # noqa: E402
from app.ai import nhan_dinh as N  # noqa: E402
from app.ai import synthesis as S  # noqa: E402
import app.app as A  # noqa: E402
import app.adapters.oee_service as OS  # noqa: E402

fails = 0
n_ca = 0
_ghi_sai = None  # khi chay dot bien: gom ten ca sai thay vi in
UTC = timezone.utc
VN = timezone(timedelta(hours=7))
_ORIG = gio_vn.bay_gio
NGAY = "2026-09-10"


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


def dat_gio(h, m=0, ngay=10):
    moc = dt.datetime(2026, 9, ngay, h, m, tzinfo=gio_vn.VN)
    gio_vn.bay_gio = lambda now=None: _ORIG(now if now is not None else moc)


def _seg(line, s, e, rs=None, re_=None, ca="D001001", ten="SHIFT 1", lui=False):
    """Doan lich ngay SX 2026-09-10 (06:00 VN = 23:00Z 09/09), gio UTC 'HH:MM' (nhu test_moc_noi_tai_chung)."""
    goc = datetime(2026, 9, 9, 23, 0, tzinfo=UTC)

    def d(hhmm, cuoi=False):
        h, mi = map(int, hhmm.split(":"))
        x = (h * 60 + mi - 23 * 60) % 1440
        if cuoi and x == 0:
            x = 1440
        t = goc + timedelta(minutes=x)
        if lui and t >= datetime(2026, 9, 10, 17, 0, tzinfo=UTC):
            t -= timedelta(days=1)
        return t.strftime("%Y-%m-%dT%H:%M:%SZ")
    rs, re_ = rs or e, re_ or e
    return {"state": "RUNNING", "workDate": NGAY, "overTimeType": "N",
            "startTime": s + ":00", "endTime": e + ":00", "startRestTime": rs + ":00", "endRestTime": re_ + ":00",
            "startDateTime": d(s), "endDateTime": d(e, True), "startRestDateTime": d(rs, True),
            "endRestDateTime": d(re_, True), "workTime": None, "shift": {"code": ca, "name": ten},
            "process": {"code": line + "-P9", "finalYn": "Y", "line": {"code": line}}}


def lich():
    ca2 = dict(ca="D001002", ten="SHIFT 2", lui=True)
    segs = [_seg("SA01", "23:00", "03:30", "03:00", "03:30"), _seg("SA01", "03:30", "11:00", "07:00", "07:30"),
            _seg("SA01", "11:00", "15:30", "15:00", "15:30", **ca2), _seg("SA01", "15:30", "23:00", "19:00", "19:45", **ca2)]
    return L.doan_tu_api({"data": [{"workCalendarSummaryItem": segs}]}, NGAY)


class GiaOEE:
    """oee_service gia: dem so lan lich_hom_nay; che do tra ve / nem loi."""

    def __init__(self, kq=None, loi=None):
        self.kq, self.loi, self.goi = kq, loi, []

    async def lich_hom_nay(self, factory, ngay_sx, token=None, bao_loi=False):
        self.goi.append((factory, str(ngay_sx)))
        if self.loi is not None:
            raise self.loi
        return self.kq


def chay_nhip(gia, rows, nguon):
    OS_goc = OS.get_oee_service
    OS.get_oee_service = lambda: gia
    try:
        return asyncio.run(A._nhip_cho_bang(rows, nguon))
    finally:
        OS.get_oee_service = OS_goc


ROWS = [{"lineCode": "SA01", "totalPlanQty": 2000, "totalActualQty": 500, "totalDefectQty": 5},
        {"lineCode": "RA01", "totalPlanQty": 1000, "totalActualQty": 700, "totalDefectQty": 3}]
NG_MO = {"factory": "FAC01", "from": NGAY, "to": NGAY, "entity": "production"}
NG_NHIEU = {"factory": "FAC01", "from": "2026-09-08", "to": NGAY, "entity": "production"}
NG_DJVN = {"factory": "DJVN1", "from": NGAY, "to": NGAY, "entity": "production"}
NG_DONG = {"factory": "FAC01", "from": "2026-09-01", "to": "2026-09-09", "entity": "production"}


def chay_nhip_that(loi, rows, nguon, ket=None):
    """oee_service THAT (lich_hom_nay that) voi _fetch_all gia nem `loi` hoac tra `ket`; tra (nhip, doan trong _LICH_LUOT).
    Doc _LICH_LUOT trong cung coroutine vi asyncio.run chay trong ban sao contextvar."""
    sv = OS.OeeService()

    async def _f(factory, path, params, token=None):
        if loi is not None:
            raise loi
        return ket
    sv._fetch_all = _f
    OS_goc = OS.get_oee_service
    OS.get_oee_service = lambda: sv

    async def _chay():
        r = await A._nhip_cho_bang(rows, nguon)
        luot = A._LICH_LUOT.get()
        return r, (luot or {}).get("doan", "khong-set")
    try:
        return asyncio.run(_chay())
    finally:
        OS.get_oee_service = OS_goc


def nd_van_ban(nguon, nhip_line, rows=ROWS, vi=True):
    nd = N.nhan_dinh(rows, "production", ky=(nguon["from"], nguon["to"]), nguon=nguon, nhip_line=nhip_line)
    return nd, N.van_ban(nd, vi)


def bo_kiem():
    """Toan bo ca A–C (dot bien goi lai ham nay voi ma bi sua)."""
    dat_gio(10, 0)
    doan = lich()
    nl = L.nhip_ngay(doan, gio_vn.bay_gio())
    check("A0 lich mau 10:00: SA01 trong ca", nl.get("SA01", {}).get("trong_ca") is True, nl)

    # --- A. mo 1 ngay TMS
    nd, vb = nd_van_ban(NG_MO, nl)
    check("A1 nd co moc, ky_mo", nd["ky_mo"] is True and isinstance(nd.get("moc"), dict) and nd["moc"], nd.get("moc"))
    check("A2 TMS ky mo: nhip co", nd["moc"]["nhip"]["co"] is True, nd["moc"].get("nhip"))
    check("A3 van_ban co 'nhịp', 'ca đã qua', '% KH'", all(k in vb for k in ("nhịp", "ca đã qua", "% KH")), vb)
    check("A4 ky mo: 'chưa đánh giá cuối ngày'", "chưa đánh giá cuối ngày" in vb, vb)
    chenh = nd["moc"]["nhip"]["line"][0]
    check("A5 SA01 25% KH vs 18,4% phut -> nhanh (dau +)", chenh["ten"] == "SA01" and chenh["nhip"] == MOC.NHIP_NHANH
          and chenh["chenh"] > 0, chenh)
    check("A6 'nhanh' trong van_ban, khong 'chậm' cho SA01", "nhanh" in vb, vb)
    ng = vb.split("\n")
    i_tb = max(i for i, d in enumerate(ng) if "toàn bảng" in d)
    i_moc = next(i for i, d in enumerate(ng) if d.startswith("MỐC NỘI TẠI"))
    check("A7 khoi moc sau dong 'toan bang' (khong co nguong/bat thuong nen lien ngay)", i_moc == i_tb + 1, ng)
    i_moc_s = vb.index("MỐC NỘI TẠI")  # chi xet khoi moc: loi dan "diễn đạt" o dong dau chua chu "đạt"
    check("A8 khong 'đạt / không đạt' do moc (chua nguong)", not re.search(r"không đạt|\bđạt\b", vb[i_moc_s:].replace("Tỷ lệ đạt", "")), vb)
    vb_en = N.van_ban(nd, False)
    check("A9 en: 'no end-of-day assessment yet', pace", "no end-of-day assessment yet" in vb_en and "pace" in vb_en, vb_en)

    # --- A. ky dong
    nd, vb = nd_van_ban(NG_DONG, None)
    check("A10 ky dong: khong nhip, khong cau 'chưa đánh giá cuối ngày'",
          nd["ky_mo"] is False and nd["moc"].get("nhip") is None and "chưa đánh giá cuối ngày" not in vb
          and "Nhịp" not in vb, vb)
    check("A11 ky dong van co moc ke hoach", "Kế hoạch" in vb, vb)
    # --- A. DJVN / nhieu ngay (du co lich cung bo) / khong lich
    nd, vb = nd_van_ban(dict(NG_DJVN), nl)
    check("A12 DJVN: bo nhip + ghi chu", nd["moc"]["nhip"]["co"] is False and "DJVN chưa có lịch ca sạch" in vb, vb)
    nd, vb = nd_van_ban(NG_NHIEU, nl)
    check("A13 ky nhieu ngay: bo nhip + ghi chu", nd["moc"]["nhip"]["co"] is False
          and "nhịp chỉ tính cho ngày SX đang chạy" in vb, vb)
    nd, vb = nd_van_ban(NG_MO, None)
    check("A14 TMS mo, khong lich: nhip khong + ghi chu, khong nem",
          nd["moc"]["nhip"]["co"] is False and "không có lịch ca" in vb and "chưa đánh giá cuối ngày" in vb, vb)

    # --- B. tran 1500, so ⊂ tap_hop_le
    check("B1 van_ban <= 1500", len(N.van_ban(*(nd_van_ban(NG_MO, nl)[:1]))) <= 1500)
    to = [{"lineCode": "SA01", "totalPlanQty": 2000, "totalActualQty": 500, "totalDefectQty": 5}]
    to += [{"lineCode": "X%02d" % i, "totalPlanQty": 1000 + i, "totalActualQty": 100 + 7 * i, "totalDefectQty": i}
           for i in range(60)]
    nd, vb = nd_van_ban(NG_MO, nl, rows=to)
    check("B2 bang 61 line: <= 1500, con tieu de + dong 'MỐC NỘI TẠI' + nhip",
          len(vb) <= 1500 and "MỐC NỘI TẠI" in vb and "Nhịp ngày SX" in vb, (len(vb), vb[-300:]))
    ng = vb.split("\n")
    check("B3 cat phan sau truoc: dong xep hang/tong ket co the bi luoc, dong moc khong", "Nhịp ngày SX" in vb
          and (not any("Xếp hạng" in d for d in ng) or len(vb) <= 1500), vb)
    for ten, nguon, nlx, rows in (("mo", NG_MO, nl, ROWS), ("mo61", NG_MO, nl, to), ("dong", NG_DONG, None, ROWS),
                                  ("djvn", NG_DJVN, nl, ROWS), ("nhieu", NG_NHIEU, nl, ROWS)):
        for vi in (True, False):
            nd, vb = nd_van_ban(nguon, nlx, rows=rows, vi=vi)
            # Dung chinh bo kiem so cua prod (KIEM_SO_CHAN): so la trong van_ban so voi nguon {"nhan_dinh": nd}
            la = [x["gia_tri"] for x in K.kiem(vb, None, {"nhan_dinh": [nd]})["so_la"]]
            check("B4b %s/%s: tap_hop_le khong rong" % (ten, "vi" if vi else "en"), bool(K.tap_hop_le({"nhan_dinh": [nd]})))
            check("B4 %s/%s: moi so van_ban ⊂ tap_hop_le (so la: %s)" % (ten, "vi" if vi else "en", la[:5]), not la, la)

    # --- C. app._nhip_cho_bang voi oee_service gia
    gia = GiaOEE(kq=doan)
    r = chay_nhip(gia, ROWS, NG_MO)
    check("C1 TMS ky mo 1 ngay: lich_hom_nay goi dung 1 lan, ra nhip", len(gia.goi) == 1 and gia.goi[0] == ("FAC01", NGAY)
          and isinstance(r, dict) and r.get("SA01", {}).get("trong_ca") is True, (gia.goi, r))
    gia = GiaOEE(kq=doan)
    r = chay_nhip(gia, ROWS, NG_NHIEU)
    check("C2 ky nhieu ngay: khong goi lich, None", gia.goi == [] and r is None, (gia.goi, r))
    gia = GiaOEE(kq=doan)
    r = chay_nhip(gia, ROWS, NG_DJVN)
    check("C3 DJVN: khong goi lich, None", gia.goi == [] and r is None, (gia.goi, r))
    gia = GiaOEE(kq=doan)
    r = chay_nhip(gia, ROWS, NG_DONG)
    check("C4 ky dong: khong goi lich, None", gia.goi == [] and r is None, (gia.goi, r))
    for ten, g in (("None", GiaOEE(kq=None)), ("doan rong", GiaOEE(kq={"doan": [], "ghi_chu": ["x"]})),
                   ("rac", GiaOEE(kq="rac"))):
        try:
            r = chay_nhip(g, ROWS, NG_MO)
            ok = r is None and len(g.goi) == 1
        except Exception as e:  # noqa: BLE001
            ok, r = False, repr(e)
        check("C5 MES %s: khong nem, nhip None" % ten, ok, r)
        nd, vb = nd_van_ban(NG_MO, r)
        check("C6 MES %s: van_ban co ghi chu 'chưa so nhịp', van tra loi" % ten,
              "chưa so nhịp" in vb and nd["moc"]["nhip"]["co"] is False, vb)
    # B75: lich that + _fetch_all gia: MES loi / MesAuthError -> dau hieu _loi di vao nhip (van ban ghi ly do cu the),
    # con du bao cuoi ca (_LICH_LUOT) coi nhu KHONG co lich (None), khong de dict _loi lot vao lich_ca.phut_lam
    for ten, loi, mong, cau in (("RuntimeError", RuntimeError("x"), "mes", "MES lỗi"),
                                ("MesAuthError", OS.MesAuthError("p", "x"), "quyen", "thiếu quyền")):
        r, luot = chay_nhip_that(loi, ROWS, NG_MO)
        check("C9 %s: nhip_line == {'_loi': '%s'}" % (ten, mong), r == {"_loi": mong}, r)
        check("C9b %s: _LICH_LUOT.doan None (du bao coi nhu khong lich)" % ten, luot is None, luot)
        nd, vb = nd_van_ban(NG_MO, r)
        check("C9c %s: van ban ghi '%s' + 'chưa so nhịp'" % (ten, cau), cau in vb and "chưa so nhịp" in vb
              and nd["moc"]["nhip"]["co"] is False, vb)
    r, luot = chay_nhip_that(None, ROWS, NG_MO, ket=[])
    check("C9d lich rong that (MES tra 0 dong) -> None, khong phai _loi", r is None, r)
    r, luot = chay_nhip_that(None, ROWS, NG_MO, ket={"data": [{"workCalendarSummaryItem": []}]})
    check("C9e lich rong that (khong doan) -> None", r is None, r)
    gia = GiaOEE(kq=doan)
    check("C7 bang rong / nguon rac: khong goi, None",
          chay_nhip(gia, [], NG_MO) is None and chay_nhip(gia, ROWS, None) is None and gia.goi == [], gia.goi)
    # 02:00 VN sang 11/09 van thuoc ngay SX 10/09 (con chay toi 06:00): ky 10/09 la ky mo -> goi lich 1 lan
    dat_gio(2, 0, 11)
    gia = GiaOEE(kq=doan)
    r = chay_nhip(gia, ROWS, NG_MO)
    check("C8 02:00 sang hom sau: ngay SX hom qua con chay -> ky mo, goi lich 1 lan", len(gia.goi) == 1, gia.goi)
    # L2 v3: prompt LLM cung luat ngay SX voi nhan_dinh (truoc day synthesis dung ngay LICH -> thieu cau "ky chua ket thuc")
    ghi = S._open_period_note({"from": NGAY, "to": NGAY}, True) or ""
    check("E1 02:00 hoi 'hom qua' (ky 10/09, ngay SX 10/09 dang chay): co 'CHUA KET THUC'", "CHUA KET THUC" in ghi, ghi)
    ghi_en = S._open_period_note({"from": NGAY, "to": NGAY}, False) or ""
    check("E1b ban EN cung co ghi chu ky mo", ghi_en != "", ghi_en)
    nd_e = N.nhan_dinh(ROWS, "production", ky=(NGAY, NGAY), nguon=NG_MO)
    check("E1c nhan_dinh ky_mo True cung luc (mot luat)", nd_e["ky_mo"] is True, nd_e["ky_mo"])
    dat_gio(6, 0, 11)
    check("E2 06:00 sang 11/09: ky 10/09 da dong -> khong ghi chu ky mo",
          S._open_period_note({"from": NGAY, "to": NGAY}, True) is None)
    dat_gio(10, 0)


def dot_bien():
    """Moi dot bien sua ma trong bo nho, chay bo_kiem, hoan nguyen; phai co it nhat 1 ca SAI."""
    global _ghi_sai
    out = []
    src_nhip = inspect.getsource(A._nhip_cho_bang)
    src_vb = inspect.getsource(N._van_ban)
    goc_nhip, goc_vb, goc_huong = A._nhip_cho_bang, N._van_ban, MOC._huong_nhip

    def chay(ten, ap, hoan):
        global _ghi_sai
        _ghi_sai = []
        try:
            ap()
            bo_kiem()
        except Exception as e:  # noqa: BLE001
            _ghi_sai.append("nem " + type(e).__name__)
        finally:
            hoan()
        out.append((ten, list(_ghi_sai)))
        _ghi_sai = None

    def sua(ham_src, cu, moi, mod):
        assert cu in ham_src, cu
        ns = {}
        exec(compile(ham_src.replace(cu, moi), "<dot_bien>", "exec"), mod.__dict__, ns)
        return ns[list(ns)[0]]

    # Dieu kien ky mo chi con y nghia o ranh ngay SX (from == to == ngay SX da loai ky dong khac): doi sang ngay LICH
    # la chinh loi ca dem (02:00 hom sau coi ky da dong -> khong goi lich)
    chay("ky mo theo ngay LICH thay vi ngay SX (loi ca dem)",
         lambda: setattr(A, "_nhip_cho_bang", sua(src_nhip, "if not (k_den and _lc.ky_con_chay_sx(k_den, now)):",
                                                  "if not (k_den and gio_vn.ky_con_chay(k_den, now.date())):", A)),
         lambda: setattr(A, "_nhip_cho_bang", goc_nhip))

    def dao_dau():
        MOC._huong_nhip = lambda c: MOC.NHIP_CHAM if c > 0 else (MOC.NHIP_NHANH if c < 0 else MOC.NHIP_DUNG)
    chay("dao dau nhip", dao_dau, lambda: setattr(MOC, "_huong_nhip", goc_huong))
    chay("bo cau 'chua danh gia cuoi ngay'",
         lambda: setattr(N, "_van_ban", sua(src_vb, " Kỳ/giữa ca chưa xong nên chưa đánh giá cuối ngày.", "", N)),
         lambda: setattr(N, "_van_ban", goc_vb))
    src_note = inspect.getsource(S._open_period_note)
    goc_note = S._open_period_note
    chay("synthesis dung lai ngay LICH (ky_con_chay)",
         lambda: setattr(S, "_open_period_note", sua(src_note, "_lich_ca.ky_con_chay_sx(d_to, now)",
                                                      "gio_vn.ky_con_chay(d_to, now.date())", S)),
         lambda: setattr(S, "_open_period_note", goc_note))
    chay("_nhip_cho_bang tra None khi MES loi",
         lambda: setattr(A, "_nhip_cho_bang", sua(src_nhip, '            return {"_loi": "quyen" if doan.get("_loi") == "quyen" else "mes"}',
                                                  "            return None", A)),
         lambda: setattr(A, "_nhip_cho_bang", goc_nhip))
    return out


if __name__ == "__main__":
    bo_kiem()
    ket = dot_bien()
    for ten, sai in ket:
        check("D dot bien '%s' bi bat (%d ca do)" % (ten, len(sai)), len(sai) > 0)
    gio_vn.bay_gio = _ORIG
    print("DAT — 0 loi / %d ca" % n_ca if not fails else "HONG — %d loi / %d ca" % (fails, n_ca))
    sys.exit(1 if fails else 0)
