# -*- coding: utf-8 -*-
"""B65-3d L2 — tester S3 (doc lap voi test cua coder).

  F. ~300 bang gia (ke hoach 0, thieu ke hoach, thuc te > ke hoach, nhieu line, NaN/None/chuoi, 1 line, 500 line):
     khong nem, <= 1500, moi so ⊂ tap_hop_le (kiem_so), Σthuc te ÷ Σke hoach (khong trung binh %), ky mo co cau
     "chua danh gia cuoi ngay" va KHONG cham dat/khong dat khi chua nguong, dong nguong H51 khong bi tran cat.
  G. Ca dem / gio VN: 01/01 qua nua dem, 05:59 / 06:00 ranh ngay SX; ky ngay SX dang chay phai la ky MO.
  H. _LICH_LUOT contextvar: hai luong asyncio.gather khong lan lich; loi lich khac nhau khong sap.
  I. Dot bien rieng cua tester.

0 Groq, 0 MES. Chay: python tests/test_b65_3d_l2_tester.py (tu Backend).
"""
import asyncio
import datetime as dt
import io
import math
import os
import random
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_argv = sys.argv
sys.argv = ["x"]
import test_b65_3d_l2 as T  # noqa: E402  (dat moi truong gia + ham dung chung; khong chay main)
sys.argv = _argv
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8") if not isinstance(sys.stdout, io.TextIOWrapper) \
    or sys.stdout.encoding.lower() != "utf-8" else sys.stdout

N, K, L, MOC, A, OS, gio_vn = T.N, T.K, T.L, T.MOC, T.A, T.OS, T.gio_vn

fails = 0
n_ca = 0
_ghi_sai = None


# Cau CHAM (vd "1 dòng không đạt (SA01 25%)", "rows met") — sau khi bo dong tien do ky mo co dinh cua B64-8
# ("- X, kỳ đang mở, ...; M dòng đạt. Kỳ chưa xong — không gọi là không đạt." / "period still running ... do not
# call it a fail."): dong do la mau CHO PHEP (chi noi tien do), khong phai cham.
_CHAM = re.compile(r"không đạt|dòng đạt|not met|rows? (?:met|meet)")


def _bo_canh_bao(vb):
    return "\n".join(d for d in str(vb or "").split("\n")
                     if not re.search(r"kỳ đang mở, .*Kỳ chưa xong — không gọi là không đạt\.|"
                                      r"period still running, .*Period not finished — do not call it a fail\.", d))


def check(name, cond, got=None):
    global fails, n_ca
    if _ghi_sai is not None:
        if not cond:
            _ghi_sai.append(name)
        return
    n_ca += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:400],))


NG_MO, NG_DONG = T.NG_MO, T.NG_DONG
NGAY = T.NGAY


def bang_gia(rd, kieu):
    """kieu: ten kich ban; tra ve (rows, sach) — sach = moi dong so hop le, plan > 0 (de doi chieu Σ/Σ)."""
    if kieu == "kh0":
        return [{"lineCode": "A%d" % i, "totalPlanQty": 0, "totalActualQty": rd.randint(0, 900)} for i in range(3)], False
    if kieu == "thieu_kh":
        return [{"lineCode": "A%d" % i, "totalActualQty": rd.randint(1, 900), "totalDefectQty": rd.randint(0, 9)}
                for i in range(rd.randint(1, 6))], False
    if kieu == "vuot":
        return [{"lineCode": "A%d" % i, "totalPlanQty": 100 * (i + 1), "totalActualQty": 150 * (i + 1) + rd.randint(0, 50),
                 "totalDefectQty": rd.randint(0, 20)} for i in range(rd.randint(1, 8))], True
    if kieu == "nhieu":
        n = rd.randint(2, 40)
        return [{"lineCode": "L%02d" % i, "totalPlanQty": rd.randint(50, 5000), "totalActualQty": rd.randint(0, 5000),
                 "totalDefectQty": rd.randint(0, 60)} for i in range(n)], True
    if kieu == "rac":
        gt = [None, "abc", float("nan"), "", -5, "1.200", [1], {"a": 1}, True, float("inf")]
        return [{"lineCode": rd.choice(["R1", "R2", None, 7]), "totalPlanQty": rd.choice(gt + [300, 0]),
                 "totalActualQty": rd.choice(gt + [120, 0]), "totalDefectQty": rd.choice(gt + [3])}
                for _ in range(rd.randint(1, 7))], False
    if kieu == "mot":
        return [{"lineCode": "ONLY", "totalPlanQty": rd.randint(1, 3000), "totalActualQty": rd.randint(0, 3000),
                 "totalDefectQty": rd.randint(0, 30)}], True
    if kieu == "bon_tram":
        return [{"lineCode": "M%03d" % i, "totalPlanQty": 1000 + i, "totalActualQty": 10 * i, "totalDefectQty": i % 13}
                for i in range(500)], True
    return [], False


def phan_f(nhe=False):
    rd = random.Random(20261021)
    T.dat_gio(10, 0)
    doan = T.lich()
    nl = L.nhip_ngay(doan, gio_vn.bay_gio())
    kieus = ["kh0", "thieu_kh", "vuot", "nhieu", "rac", "mot", "bon_tram", "rong"]
    ng_ngu = {"mo": (NG_MO, nl), "mo_khong_lich": (NG_MO, None), "dong": (NG_DONG, None)}
    dem = 0
    n500 = 0
    for i in range(300 if not nhe else 80):
        kieu = kieus[i % len(kieus)]
        rows, sach = bang_gia(rd, kieu)
        if kieu == "bon_tram":
            n500 += 1
            if n500 > (3 if not nhe else 1):
                rows, sach = rows[:60], True
        for tenng, (ng, nlx) in list(ng_ngu.items())[i % 3:i % 3 + 1]:
            vi = bool(i % 2 == 0)
            ten = "F%03d %s/%s/%s" % (i, kieu, tenng, "vi" if vi else "en")
            try:
                nd = N.nhan_dinh(rows, "production", ky=(ng["from"], ng["to"]), nguon=ng, nhip_line=nlx)
                vb = N.van_ban(nd, vi)
            except Exception as e:  # noqa: BLE001
                check(ten + " khong nem", False, repr(e))
                continue
            dem += 1
            check(ten + " <= 1500", len(vb) <= 1500, len(vb))
            if not vb:
                continue
            check(ten + " ky_mo dung theo nguon (mo=True, dong=False)", nd["ky_mo"] is (tenng != "dong"), nd["ky_mo"])
            # "(đã lược N ý cho gọn)" la ghi chu cat dong co san (khong thuoc L2), N khong phai so lieu -> bo khi doi chieu
            vb_k = re.sub(r"\(đã lược \d+ ý cho gọn\)|\(\d+ items? omitted[^)]*\)", "", vb)
            la = [x["gia_tri"] for x in K.kiem(vb_k, None, {"nhan_dinh": [nd]})["so_la"]]
            check(ten + " moi so ⊂ tap_hop_le (so la %s)" % la[:4], not la, la)
            if nd["ky_mo"]:
                cau = "chưa đánh giá cuối ngày" if vi else "no end-of-day assessment yet"
                check(ten + " ky mo co cau '%s'" % cau, cau in vb, vb[:300])
                check(ten + " ky mo khong cham 'không đạt'/'not met'/'dòng đạt'",
                      not _CHAM.search(_bo_canh_bao(vb)), vb)
            else:
                check(ten + " ky dong khong co cau ky mo",
                      "chưa đánh giá cuối ngày" not in vb and "no end-of-day assessment yet" not in vb, vb[:300])
            kh = (nd.get("moc") or {}).get("ke_hoach") or {}
            if kh.get("co") and sach and not kh.get("so_bo"):
                tp = sum(float(r["totalPlanQty"]) for r in rows)
                ta = sum(float(r["totalActualQty"]) for r in rows)
                check(ten + " Σthuc te ÷ Σke hoach (khong TB %%): %s/%s" % (kh.get("thuc_te"), kh.get("ke_hoach")),
                      abs(kh["thuc_te"] - ta) < 1e-6 and abs(kh["ke_hoach"] - tp) < 1e-6
                      and abs(kh["pct"] - ta / tp * 100) < 0.011, kh)
    check("F-tong: da chay ~300 ca", dem >= (290 if not nhe else 75), dem)
    if nhe:
        return

    # nguong H51 khong bi tran cat: 500 line + nguong duyet -> dong nguong van con, ky mo / dong
    rows = [{"lineCode": "M%03d" % i, "totalPlanQty": 1000 + i, "totalActualQty": 10 * i, "totalDefectQty": i % 13}
            for i in range(500)]
    for ten, ng, nlx in (("mo", NG_MO, nl), ("dong", NG_DONG, None)):
        nd = N.nhan_dinh(rows, "production", ky=(ng["from"], ng["to"]), nguon=ng, nhip_line=nlx,
                         nguong={"*": {"plan_attainment": {"min": 60}}})
        vb = N.van_ban(nd, True)
        check("F500 %s: <= 1500" % ten, len(vb) <= 1500, len(vb))
        if ten == "mo":
            check("F500 mo: dong 'chưa đánh giá cuối ngày' khong bi cat", "chưa đánh giá cuối ngày" in vb, vb[:400])
        else:
            check("F500 dong: dong ngưỡng đã duyệt (≥ 60%) khong bi MOC day mat", "ngưỡng đã duyệt" in vb, vb[:600])
        la = [x["gia_tri"] for x in K.kiem(vb, None, {"nhan_dinh": [nd]})["so_la"]]
        check("F500 %s: so ⊂ tap_hop_le" % ten, not la, la)
    # mo + nguong: dong nguong (ky mo) hoac cau ky mo khong bi mat
    nd = N.nhan_dinh(rows, "production", ky=(NG_MO["from"], NG_MO["to"]), nguon=NG_MO, nhip_line=nl,
                     nguong={"*": {"plan_attainment": {"min": 60}}})
    vb = N.van_ban(nd, True)
    check("F500 mo+nguong: co 'ngưỡng' hoac 'kỳ đang mở', <= 1500", len(vb) <= 1500 and "Kỳ đang mở" in vb, vb[:300])
    # nguong H51 + 2 dong (khong tran): moc khong day dong nguong ra khoi bang
    nd = N.nhan_dinh(T.ROWS, "production", ky=(NG_DONG["from"], NG_DONG["to"]), nguon=NG_DONG,
                     nguong={"*": {"plan_attainment": {"min": 60}}})
    vb = N.van_ban(nd, True)
    check("F2 ky dong 2 dong co nguong: dong nguong truoc khoi MOC",
          "ngưỡng đã duyệt" in vb and vb.index("ngưỡng đã duyệt") < vb.index("MỐC NỘI TẠI"), vb)
    # Σ/Σ khac TB %: 2 dong 25% va 70% (TB = 47,5) — van ban phai noi 40%, khong 47,5
    nd, vb = T.nd_van_ban(NG_MO, nl)
    check("F3 khong TB %% 47,5 trong moc", "47,5" not in vb[vb.index("MỐC"):], vb)


def phan_g():
    # ca dem: 02:00 VN ngay D=11/09 ; ngay SX = 10/09 (06:00 10/09 -> 06:00 11/09) dang CHAY
    ky_qua = {"factory": "FAC01", "from": "2026-09-10", "to": "2026-09-10", "entity": "production"}
    ky_nay = {"factory": "FAC01", "from": "2026-09-11", "to": "2026-09-11", "entity": "production"}
    for h, m, mo_ta in ((2, 0, "02:00"), (0, 0, "00:00"), (5, 59, "05:59")):
        T.dat_gio(h, m, 11)
        nd, vb = T.nd_van_ban(ky_qua, None)
        check("G1 %s hom qua = ngay SX 10/09 dang chay (toi 06:00): phai la ky MO (ky_mo=%s)" % (mo_ta, nd["ky_mo"]),
              nd["ky_mo"] is True, nd["ky_mo"])
        check("G2 %s ngay SX dang chay: co cau 'chưa đánh giá cuối ngày'" % mo_ta, "chưa đánh giá cuối ngày" in vb, vb[:200])
        nd2 = N.nhan_dinh(T.ROWS, "production", ky=("2026-09-10", "2026-09-10"), nguon=ky_qua,
                          nguong={"*": {"plan_attainment": {"min": 60}}})
        vb2 = N.van_ban(nd2, True)
        # B65-3d L2 v2: bat CAU CHAM ("1 dòng không đạt (SA01 25%)", "N dòng đạt, M dòng không đạt"), KHONG bat cau
        # canh bao ky mo co san "Kỳ chưa xong — không gọi là không đạt." (do chinh la cau dung).
        check("G3 %s ngay SX dang chay + nguong: KHONG cham 'không đạt'/'dòng đạt'" % mo_ta,
              not _CHAM.search(_bo_canh_bao(vb2)), vb2[:400])
        nd3, vb3 = T.nd_van_ban(ky_nay, None)
        check("G4 %s 'hom nay' (lich 11/09) la ky mo, khong cham" % mo_ta, nd3["ky_mo"] is True and "không đạt" not in vb3)
    # 06:00 qua ranh: ngay SX 10/09 da xong -> ky dong
    T.dat_gio(6, 0, 11)
    nd, vb = T.nd_van_ban(ky_qua, None)
    check("G5 06:00 11/09: ngay SX 10/09 da het -> ky dong", nd["ky_mo"] is False and "chưa đánh giá cuối ngày" not in vb, nd["ky_mo"])
    # ranh nam: 01/01 02:00, ky 31/12 (ngay SX 31/12 dang chay)
    moc = dt.datetime(2027, 1, 1, 2, 0, tzinfo=gio_vn.VN)
    gio_vn.bay_gio = lambda now=None: T._ORIG(now if now is not None else moc)
    ky_nam = {"factory": "FAC01", "from": "2026-12-31", "to": "2026-12-31", "entity": "production"}
    nd, vb = T.nd_van_ban(ky_nam, None)
    check("G6 01/01 02:00 ky 31/12 (ngay SX dang chay) phai la ky MO", nd["ky_mo"] is True, nd["ky_mo"])
    moc = dt.datetime(2027, 1, 1, 7, 0, tzinfo=gio_vn.VN)
    nd, vb = T.nd_van_ban(ky_nam, None)
    check("G7 01/01 07:00 ky 31/12 da dong", nd["ky_mo"] is False)
    # mui gio khac VN: 20:00 UTC 10/09 = 03:00 VN 11/09 (gio_vn doi mui gio)
    gio_vn.bay_gio = T._ORIG
    nd = N.nhan_dinh(T.ROWS, "production", ky=("2026-09-10", "2026-09-10"), nguon=ky_qua)
    check("G8 gio that khong sap", isinstance(nd, dict))
    T.dat_gio(10, 0)


def phan_h():
    doan = T.lich()
    now = dt.datetime(2026, 9, 10, 10, 0, tzinfo=gio_vn.VN)
    T.dat_gio(10, 0)
    doan2 = {"doan": [], "ghi_chu": ["x"]}

    class Gia:
        def __init__(self, ten, cho, kq=None, loi=None):
            self.ten, self.cho, self.kq, self.loi, self.goi = ten, cho, kq, loi, []

        async def lich_hom_nay(self, factory, ngay_sx, token=None):
            self.goi.append(factory)
            await asyncio.sleep(self.cho)
            if self.loi:
                raise self.loi
            return self.kq

    async def luong(gia, nguon, ngu):
        OSg = OS.get_oee_service
        OS.get_oee_service = lambda: gia
        r = await A._nhip_cho_bang(T.ROWS, nguon, token=None)
        await asyncio.sleep(ngu)  # luong kia chen vao day
        luot = A._LICH_LUOT.get()
        return r, luot

    async def hai():
        g1 = Gia("A", 0.05, kq=doan)
        g2 = Gia("B", 0.01, kq={"doan": [], "ghi_chu": ["rong"]})
        # get_oee_service la bien toan cuc: moi luong tu gan va goi ngay (khong await giua gan va goi _nhip...)
        async def l1():
            return await luong(g1, T.NG_MO, 0.1)
        async def l2():
            return await luong(g2, dict(T.NG_MO, factory="FAC01"), 0.02)
        return await asyncio.gather(l1(), l2()), g1, g2

    OSg = OS.get_oee_service
    try:
        (r1, r2), g1, g2 = asyncio.run(hai())
    finally:
        OS.get_oee_service = OSg
    # get_oee_service toan cuc bi luong 2 ghi de -> khong dung de ket luan ve lich; ket luan ve CONTEXTVAR:
    check("H1 sau gather, context goi (ngoai task) khong bi nhiem _LICH_LUOT", A._LICH_LUOT.get() is None, A._LICH_LUOT.get())

    # 2 task, moi task co dich vu rieng bang cach dat dich vu qua closure + khoa: kiem contextvar co lap that
    async def task(tag, doan_x, cho):
        A._LICH_LUOT.set({"khoa": ("FAC01", NGAY), "doan": doan_x})
        await asyncio.sleep(cho)
        return A._LICH_LUOT.get()["doan"]

    async def song():
        return await asyncio.gather(task("a", {"doan": ["A"]}, 0.05), task("b", {"doan": ["B"]}, 0.01),
                                    task("c", {"doan": ["C"]}, 0.03))
    kq = asyncio.run(song())
    check("H2 3 task song song: moi task thay lich cua minh", [k["doan"][0] for k in kq] == ["A", "B", "C"], kq)

    # _phep_tinh_cho_bang chi dung lai khi KHOA khop: dat khoa ngay khac -> goi lai
    src = __import__("inspect").getsource(A._phep_tinh_cho_bang)
    check("H3 dung lai lich chi khi khoa == (fac, ngay_sx)", '_dl.get("khoa") == (fac, ngay_sx.isoformat())' in src)

    # nhieu loai loi lich khac nhau khong sap, nhip None
    for ten, loi in (("Timeout", asyncio.TimeoutError()), ("KeyError", KeyError("x")), ("ValueError", ValueError("x")),
                     ("MesAuthError", OS.MesAuthError("x")), ("OSError", OSError("x"))):
        g = T.GiaOEE(loi=loi)
        try:
            r = T.chay_nhip(g, T.ROWS, NG_MO)
            ok = r is None
        except Exception as e:  # noqa: BLE001
            ok, r = False, repr(e)
        check("H4 loi lich %s: khong sap, nhip None" % ten, ok, r)
    # doan co phan tu rac: nhip_ngay khong nem
    for ten, kq in (("doan list rac", {"doan": [1, None, "x"]}), ("doan dict rong", {"doan": {}}), ("so", 5), ("list", [1])):
        g = T.GiaOEE(kq=kq)
        try:
            r = T.chay_nhip(g, T.ROWS, NG_MO)
            ok = r is None or isinstance(r, dict)
        except Exception as e:  # noqa: BLE001
            ok, r = False, repr(e)
        check("H5 lich rac %s: khong sap" % ten, ok, r)
    # nguon va hang: nguon lech kieu
    for nguon in ({"factory": "FAC01", "from": 20260910, "to": NGAY}, {"factory": "FAC01", "from": NGAY, "to": None},
                  {"factory": "", "from": NGAY, "to": NGAY}, {"factory": "fac01", "from": NGAY, "to": NGAY}):
        g = T.GiaOEE(kq=doan)
        try:
            r = T.chay_nhip(g, T.ROWS, nguon)
            ok = True
        except Exception as e:  # noqa: BLE001
            ok, r = False, repr(e)
        check("H6 nguon %r: khong sap" % (nguon,), ok, r)


def bo_kiem():
    phan_f()
    phan_g()
    phan_h()


def dot_bien():
    """Dot bien rieng: lam hong -> bo F/G/H phai co ca SAI."""
    global _ghi_sai
    out = []
    goc_ky = gio_vn.ky_con_chay
    goc_vb = N._van_ban_moc_dong
    goc_nhip = MOC._huong_nhip

    def chay(ten, ap, hoan, bo):
        global _ghi_sai
        _ghi_sai = []
        try:
            ap()
            bo()
        except Exception as e:  # noqa: BLE001
            _ghi_sai.append("nem " + type(e).__name__)
        finally:
            hoan()
        out.append((ten, list(_ghi_sai)))
        _ghi_sai = None

    chay("ky_con_chay luon sai (ky mo bi coi la dong)", lambda: setattr(gio_vn, "ky_con_chay", lambda *a, **k: False),
         lambda: setattr(gio_vn, "ky_con_chay", goc_ky), lambda: (phan_f(True)))
    chay("ky_con_chay luon dung (ky dong bi coi la mo)", lambda: setattr(gio_vn, "ky_con_chay", lambda *a, **k: True),
         lambda: setattr(gio_vn, "ky_con_chay", goc_ky), lambda: (phan_f(True)))
    chay("moc chen so bia vao van ban", lambda: setattr(N, "_van_ban_moc_dong", lambda nd, vi: goc_vb(nd, vi) + ["- Trung bình 47,3% KH."]),
         lambda: setattr(N, "_van_ban_moc_dong", goc_vb), lambda: (phan_f(True)))
    chay("dao dau nhip", lambda: setattr(MOC, "_huong_nhip", lambda c: MOC.NHIP_CHAM if c > 0 else (
        MOC.NHIP_NHANH if c < 0 else MOC.NHIP_DUNG)), lambda: setattr(MOC, "_huong_nhip", goc_nhip),
         lambda: (setattr(T, "_ghi_sai", _ghi_sai), T.bo_kiem()))
    T._ghi_sai = None
    return out


if __name__ == "__main__":
    bo_kiem()
    T.dat_gio(10, 0)
    ket = dot_bien()
    for ten, sai in ket:
        check("I dot bien '%s' bi bat (%d ca do)" % (ten, len(sai)), len(sai) > 0)
    gio_vn.bay_gio = T._ORIG
    print("DAT — 0 loi / %d ca" % n_ca if not fails else "HONG — %d loi / %d ca" % (fails, n_ca))
    sys.exit(1 if fails else 0)
