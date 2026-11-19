# -*- coding: utf-8 -*-
"""B66-noi — noi dem_serial vao /analyze (H1860 lan 2): cong "chua co cong cu" (B65-4d luot 4) chay TRUOC bo chon nen
chan cau dem serial ("Sun chua ho tro dem serial") va nhanh dem_serial khong bao gio toi.

Sua: tools.yaml dem_serial co ho_tro [dem_serial]; khoa khung_gio bi mien CHI khi tool_selector.dem_serial_plan khop.
Kiem dau-cuoi qua /analyze (0 Groq, MES / danh muc may / gio gia): 4 cach hoi cau 1860 vao nhanh dem_serial (co dong
nguon "ket qua san xuat"), KHONG "chua ho tro"; doi chung "san luong 19h-20h" van bi chan, khong ra so ca ngay;
truy vet khong vao dem_serial; dem serial 'hom nay' khong gio -> dem tu dau ca (H-2, GS-QUYET V3).
Chay: python tests/test_b66_noi.py (tu Backend).
"""
import asyncio
import io
import os
import re
import sys
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.path.insert(0, HERE)
SRC = open(os.path.join(HERE, "test_dinh_tuyen_chung.py"), encoding="utf-8").read()
CUT = SRC.index("logging.disable(logging.NOTSET)")
NS = {"__name__": "dtc", "__file__": os.path.join(HERE, "test_dinh_tuyen_chung.py")}
exec(compile(SRC[:CUT], "test_dinh_tuyen_chung(phan dau)", "exec"), NS)  # noqa: S102

import _fake_selector as fs  # noqa: E402  (1B gate F: the ONE selector call is faked, the rest stays real)

install, restore, ask = NS["install"], NS["restore"], NS["ask"]
TestClient, appmod, Planner, Dem, Groq = NS["TestClient"], NS["appmod"], NS["Planner"], NS["Dem"], NS["Groq"]
ts = NS["ts"]

from app.adapters import dem_serial_service as D  # noqa: E402
from app.adapters.oee_service import _Rows, get_oee_service  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import thuc_the  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


VN = timezone(timedelta(hours=7))
BAY_GIO = datetime(2026, 10, 19, 21, 30, tzinfo=VN)
DM = [{"equipment_code": "TMS-029-0001", "equipment_name": "CAS01-110 (Air Leak Test)",
       "equipment_class_name": "Air Leak Tester", "line_id": 1, "state": "RUNNING"}]
MES = {"goi": 0}
SEL = {"calls": 0}  # selector calls of the last turn (one per data question)
SL_HOM_NAY = fs.data("san_luong", {"factory": "TMS"}, period=fs.calendar("hôm nay", "ngay", "nay"))
DS = fs.data("dem_serial", {})  # LLM picks the serial-count tool; hours / machine are read by the service from the text


# KHOAN-E631-C (GS E312 / E138-R3 / B4): a real ticket -- the period and the machine
# come only from the ticket, never from the sentence. Build the selector plan the way
# test_ton_khong_ky._khung_that does: ticket -> adapter -> kiem_khung.
def phieu_dem_serial(cau, tg, may):
    from app.planner import ticket_adapter as _ta
    from app.planner.hieu_cau import kiem_khung as _kk
    obj = _ta.to_legacy_obj({"loai_cau": "du_lieu", "cong_cu": "dem_serial", "chi_so": [],
                             "thoi_gian": tg, "doi_tuong": [{"nguyen_van": may, "loai": "may"}]})
    khung = _kk(obj, cau, {}) or {}
    # KHOAN-E631-C: the checked frame carries "kind", but the second
    # kiem_khung check on the selector plan reads "loai_cau" from the
    # khung (old shape, exactly like every fs.data plan); without it the
    # whole frame is dropped and the service asks back for the window.
    if khung:
        khung["loai_cau"] = "data"
    return {"kind": "data", "tool": "dem_serial", "args": {"factory": "TMS"}, "khung": khung}


def _khung_gio(nv, bd, kt):
    return {"kieu": "trong_ngay", "nguyen_van": nv, "vi_tri": "nay",
            "bat_dau": "gio", "gio_bat_dau_nguyen_van": bd,
            "ket_thuc": "gio", "gio_ket_thuc_nguyen_van": kt}


TG_19H04_VI = _khung_gio("từ lúc 19h04 đến 20h04", "19h04", "20h04")
TG_19H04_KODAU = _khung_gio("tu luc 19h04 den 20h04", "19h04", "20h04")
TG_1904_EN = _khung_gio("from 19:04 to 20:04", "19:04", "20:04")
# KHOAN-E631-C: the day-part word rides the span itself: _gio_khung
# (kieu_thoi_gian.py:1263) returns None for a bare "7h" standing next to
# a dropped "tối" in the phrase, so the ticket must carry "7h tối".
TG_7H8H_VI = _khung_gio("từ 7h đến 8h tối nay", "7h tối", "8h tối")
TG_1904_KO = _khung_gio("19:04~20:04", "19:04", "20:04")
TG_HOMNAY = {"kieu": "trong_ngay", "nguyen_van": "hôm nay", "vi_tri": "nay"}

# GS-QUYET (KHOAN-M1-39 V3): 'hom nay' without hours counts per H-2, so the
# ticket for case 4 carries a trong_ngay 'hom nay' frame with no hours.
# KHOAN-E631-C: the flat ticket (vi_tri at top level) is what the LLM returns; the
# adapter normalises it to ngay + dau_ngay_lam_viec..bay_gio. A hand-written legacy
# frame with vi_tri at root is dropped by kiem_khung.
DS_HOM_NAY = phieu_dem_serial("máy airleak test 1 hôm nay có bao nhiêu số serial lên hệ thống",
                              TG_HOMNAY, "airleak test 1")


def row(utc):
    return {"factoryCode": "FAC01", "process": "AIRLEAK1", "serialQty": 1, "productionTime": utc,
            "actualDate": "2026-10-19"}


# 3 dong trong 19:04-20:04 VN (= 12:04-13:04 UTC)
DATA = [row("2026-10-19T12:10:00Z"), row("2026-10-19T12:30:00Z"), row("2026-10-19T13:00:00Z")]


async def fetch(self_or_f, *a, **k):
    MES["goi"] += 1
    MES["token"] = a[3] if len(a) > 3 else k.get("token")
    return _Rows(DATA)


async def cong_doan(fac, ma):
    return {"process_id": 77, "so_may": 1}


async def nap(fac):
    return [dict(x, factory="FAC01") for x in DM]


async def co_quyen(fac, args=None):
    return []


def chay_nhom():
    svc = get_oee_service()
    sv = (svc._fetch_all, D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen, gio_vn.bay_gio)
    svc._fetch_all = lambda *a, **k: fetch(None, *a, **k)
    D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen = cong_doan, nap, co_quyen
    gio_vn.bay_gio = lambda now=None: BAY_GIO if now is None else sv[4](now)
    try:
        client = TestClient(appmod.app, raise_server_exceptions=False)
        ctx = appmod.context_manager
        goc_luu = ctx.save_message

        async def luu(**kw):
            return None

        ctx.save_message = luu
        try:
            kiem(client)
        finally:
            ctx.save_message = goc_luu
    finally:
        svc._fetch_all, D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen, gio_vn.bay_gio = sv


PLAN = {}  # question -> selector plan a correct LLM returns


def hoi(client, cau, sid, plan=None):
    plan = plan or DS  # default: the LLM picks the serial-count tool
    MES["goi"] = 0
    n0 = len(fs.CALLS)
    PLAN[cau] = plan
    code, b = ask(client, cau, None, sid)
    SEL["calls"] = len(fs.CALLS) - n0
    return code, b, str(b.get("chat_text") or ""), str((b.get("intent") or {}).get("source") or "")


def kiem(client):
    cau_vi = "máy airleak test 1 từ lúc 19h04 đến 20h04 có bao nhiêu số serial lên hệ thống"
    ca = [
        cau_vi,
        "may airleak test 1 tu luc 19h04 den 20h04 co bao nhieu so serial len he thong",
        "how many serial numbers did air leak test 1 record from 19:04 to 20:04",
        "đếm serial máy airleak test 1 từ 7h đến 8h tối nay",
    ]
    # KHOAN-E631-C: each sentence gets its own real ticket (period + machine),
    # built from the ticket the LLM would return for that sentence.
    phieu_1x = (phieu_dem_serial(ca[0], TG_19H04_VI, "airleak test 1"),
                phieu_dem_serial(ca[1], TG_19H04_KODAU, "airleak test 1"),
                phieu_dem_serial(ca[2], TG_1904_EN, "air leak test 1"),
                phieu_dem_serial(ca[3], TG_7H8H_VI, "airleak test 1"))
    for i, cau in enumerate(ca):
        code, b, txt, src = hoi(client, cau, "bn%d" % i, phieu_1x[i])
        check("1.%d %r vao nhanh dem_serial, khong 'chua ho tro' (%s %s %.80s)" % (i, cau[:30], code, src, txt),
              code == 200 and src == "dem_serial" and "chưa hỗ trợ" not in txt and "not support" not in txt
              and not str((b.get("abstain") or {}).get("reason", "")).startswith("chua_co_cong_cu"))
        check("1.%d co dong nguon ket qua san xuat" % i,
              re.search(r"kết quả sản xuất|production results?|production-result", txt, re.I) is not None)
        check("1.%d cho cau 1860 / 7h-8h: dem ra 3 hoac hoi lai, khong bia (%.60s)" % (i, txt),
              i != 0 or "3" in txt)
        check("1.%d one selector call, 0 planner" % i, SEL["calls"] == 1 and not Planner.requests)

    # doi chung: san luong theo khung gio van bi chan, khong ra so ca ngay, khong vao dem_serial
    for i, cau in enumerate(("sản lượng line CA01 từ 19h đến 20h hôm nay", "sản lượng line CA01 từ 8:00 - 17:30 hôm nay")):
        code, b, txt, src = hoi(client, cau, "bnd%d" % i, SL_HOM_NAY)
        check("2.%d %r van bi chan khung gio (%s %s %.60s)" % (i, cau[:25], code, src, txt),
              code == 200 and src == "chua_co_cong_cu" and src != "dem_serial"
              and not (b.get("planner_result") or {}).get("data") and not Planner.requests and MES["goi"] == 0)

    # serial without a machine: the LLM verdict (dem_serial) is final; the service must ask back (no number, no day-total
    # fallback to san_luong, 0 planner, 0 MES). retired 1B: the "chua ho tro" fixed answer came from the removed rule gate.
    for i, cau in enumerate(("bao nhiêu serial hôm nay", "how many serial numbers today")):
        code, b, txt, src = hoi(client, cau, "bnk%d" % i, DS)
        check("2k.%d serial without machine -> ask back, no number (%s %s %.150s)" % (i, code, src, txt),
              code == 200 and src == "dem_serial" and (b.get("intent") or {}).get("intent") == "clarify"
              and not (b.get("planner_result") or {}).get("data") and not Planner.requests and MES["goi"] == 0)

    # truy vet khong vao dem_serial
    code, b, txt, src = hoi(client, "truy vết serial SN-0001", "bnt", fs.data("truy_vet", {"ma": "SN-0001"}))
    check("3 truy vet serial khong vao dem_serial (%s %s)" % (code, src), code == 200 and src != "dem_serial")

    # GS-QUYET (KHOAN-M1-39 V3): 'hom nay' without hours counts per H-2
    # (docs/kho-du-lieu-MES.md H-2): from the first shift start today to now.
    # No calendar is served here, so the first shift start falls back to 06:00;
    # the 3 fake rows (19:04-20:04) all fall inside 06:00-21:30.
    code, b, txt, src = hoi(client, "máy airleak test 1 hôm nay có bao nhiêu số serial lên hệ thống", "bnh", DS_HOM_NAY)
    _rows = (b.get("planner_result") or {}).get("data") or []
    check("4 hom nay khong gio -> dem theo H-2 tu dau ca, >=1 MES Bearer, cau neu 06:00 (%s %s %.80s %r)" % (code, src, txt, _rows),
          code == 200 and src == "dem_serial" and (b.get("intent") or {}).get("intent") != "clarify"
          and MES["goi"] >= 1 and MES.get("token") == "token-test-b111-gia"
          and "06:00" in txt and len(_rows) >= 1 and _rows[0].get("so_serial") == 3)


def don_vi():
    cau = "máy airleak test 1 từ lúc 19h04 đến 20h04 có bao nhiêu số serial lên hệ thống"
    # retired 1B: U1 / U3 / U4 / U7 asserted ts.tra_loi_chua_co_cong_cu, the pre-LLM "no tool yet" gate no caller uses
    # any more (the e2e cases above and the B70a gate U5 / U6 below guard the same property on the live path).
    # cong B70a (_ly_do_chan_ca): cau dem serial khong bi chan khung gio; san luong vat ngay van bi chan
    # GS E326 (E300, behaviour confirmed E322): with no ticket (tool_plan=None, threshold/chart path) the
    # time-window gate no longer exempts a serial question by a sentence rule; only a dem_serial ticket does.
    check("U5 B70a chan cau 1860 khi khong co phieu dem_serial",
          appmod._ly_do_chan_ca(cau, None, {}) == "chua_co_cong_cu:khung_gio")
    check("U6 B70a van chan san luong khung gio", appmod._ly_do_chan_ca("sản lượng từ 19h đến 20h hôm nay", None, {})
          == "chua_co_cong_cu:khung_gio")
    check("U8 khoa dem_serial KHONG nam trong khoa da co (khong ho_tro toan cuc)", "dem_serial" not in ts.khoa_cong_cu_da_co())
    # HAM-CHET V2 (GS E516): dem_serial_plan removed, no production caller


if __name__ == "__main__":
    import logging

    logging.disable(logging.CRITICAL)
    install()
    try:
        fs.install(lambda q: PLAN.get(q))
        don_vi()
        chay_nhom()
    finally:
        restore()
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)
