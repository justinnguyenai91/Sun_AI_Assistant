# -*- coding: utf-8 -*-
"""B66 (chu SP H73 = c) — dem so serial cua mot may trong khung gio, theo ket qua san xuat (production-result).

Kiem: dung so voi bien [tu, den) (19:03:59 / 20:04:00 ngoai), may khac / ngay khac khong lot vao, UTC -> VN (+7h), ca
dem (gio_tu < 06:00 -> from lui 1 ngay), DISTINCT theo nhan, MANUAL tach rieng, tim may (airleak test 1 / air leak
test 1), mo ho -> hoi lai, khong thay, may nha may khac khong lo ten khi khong quyen, thieu khung gio / mot dau /
find() khong co gio -> hoi lai 0 luot MES, khung tuong lai khong goi MES, nha may khong ro, MES loi / cat trang,
dong nguon vi/en/ko, dem_serial_plan 3 ngon ngu (khong bat san luong / truy vet), so trong chat_text == ham dem.

0 Groq / 0 MES: danh muc may, doc cong doan, _fetch_all, gio hien tai, time_expressions.find deu bi thay.
Chay: python tests/test_b66_dem_serial.py (tu Backend).
"""
import asyncio
import contextlib
import copy
import io
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import dem_serial_service as D  # noqa: E402
from app.adapters.errors import MesAuthError  # noqa: E402
from app.adapters.oee_service import SCAN_PATH, _Rows, get_oee_service  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import thuc_the, time_expressions, tool_selector  # noqa: E402
from app.planner.hieu_cau import kiem_khung as _kiem_khung  # noqa: E402
from app.planner.ticket_adapter import to_legacy_obj  # noqa: E402

fails = 0


def check(name, cond, got=None):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


VN = timezone(timedelta(hours=7))
HOM_NAY = date(2026, 10, 19)
BAY_GIO = datetime(2026, 10, 19, 21, 0, tzinfo=VN)
CAU_KO_KHUNG = "máy airleak test 1 có bao nhiêu số serial lên hệ thống"
CAU = "máy airleak test 1 từ lúc 19h04 đến 20h04 có bao nhiêu số serial lên hệ thống"
DM = [
    {"equipment_code": "TMS-029-0001", "equipment_name": "CAS01-110 (Air Leak Test)", "equipment_class_name": "Air Leak Tester",
     "line_id": 1, "state": "RUNNING"},
    {"equipment_code": "TMS-030-0001", "equipment_name": "CAS01-110 (Air leak test 2)", "equipment_class_name": "Air Leak Tester",
     "line_id": 1, "state": "RUNNING"},
]
CONG_DOAN = {"TMS-029-0001": {"process_id": 77, "so_may": 1}, "TMS-030-0001": {"process_id": 78, "so_may": 1}}
PROC_THEO_PK = {"FAC01-77": "AIRLEAK1", "FAC01-78": "AIRLEAK2"}


def row(utc, qty=1, serial=None, proc="AIRLEAK1", actual="2026-10-19"):
    r = {"factoryCode": "FAC01", "process": proc, "serialQty": qty, "productionTime": utc, "actualDate": actual}
    if serial is not None:
        r["serialNo"] = serial
    return r


def tw(gio_tu="19:04", gio_den="20:04", d1="2026-10-19", d2="2026-10-19"):
    return {"from": d1, "to": d2, "key": "time_window", "gio_tu": gio_tu, "gio_den": gio_den}


class Env:
    """Thay moi diem ra ngoai; ghi lai luot MES. data = list dong tho cua ca nhieu cong doan / ngay."""

    def __init__(self, data, find=None, now=BAY_GIO, dm=DM, loi=None, cat=0, quyen=(), cd=None):
        self.data, self.find, self.now, self.dm, self.loi, self.cat, self.quyen = data, find, now, dm, loi, cat, quyen
        self.cd = CONG_DOAN if cd is None else cd
        self.calls = []

    async def fetch(self, factory, path, params, token=None):
        self.calls.append((factory, path, dict(params), token))
        if self.loi:
            raise self.loi
        proc = PROC_THEO_PK.get(params.get("processPks"))
        # MES that loc theo processPks + actualDate; thieu processPks (loi) -> tra CA cac cong doan
        out = _Rows(r for r in self.data
                    if (proc is None or r["process"] == proc) and params["from"] <= r["actualDate"] <= params["to"])
        out.truncated = self.cat
        return out

    async def cong_doan(self, fac, ma):
        return self.cd.get(ma)

    async def nap(self, fac):
        return [dict(x, factory="FAC01") for x in self.dm]

    async def co_quyen(self, fac, args=None):
        return list(self.quyen)

    def run(self, text=CAU, fac="TMS", locale="vi", args=None, token="tok-gia", khung=None, may="airleak test 1"):
        # E300 (V2): the window the old find stub used to supply now arrives
        # through args (a valid single-day time_window stub -> gio_tu/gio_den/
        # ngay), or through an explicit ticket frame (khung). Outputs unchanged.
        if args is None and khung is None and isinstance(self.find, dict) and self.find.get("key") == "time_window" \
                and self.find.get("gio_tu") and self.find.get("gio_den") and self.find.get("from") == self.find.get("to"):
            args = {"gio_tu": self.find["gio_tu"], "gio_den": self.find["gio_den"], "ngay": self.find["from"]}
        # E300 (E312): the machine the question names now arrives the same way,
        # as khung.doi_tuong — the service never reads it from the text.
        # `may` is the ticket's own phrase for this turn, written out by the
        # case that wrote the question; None means the ticket names no machine.
        # (After the V2 migration above, which still needs khung is None.)
        if may is not None:
            khung = dict(khung or {}, doi_tuong=[{"nguyen_van": may, "loai": "may"}])
        svc = get_oee_service()
        sv = (svc._fetch_all, D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen,
              gio_vn.bay_gio, time_expressions.find)
        svc._fetch_all, D._cong_doan = self.fetch, self.cong_doan
        thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen = self.nap, self.co_quyen
        gio_vn.bay_gio = lambda now=None: self.now if now is None else sv[4](now)
        time_expressions.find = lambda t, today=None: self.find
        try:
            plan = {"filters": {"factoryCode": fac}, "args": args or {}, "text": text, "locale": locale,
                    "auth": {"mes_token": token}}
            if khung is not None:
                plan["khung"] = khung
            # BAI 54 v3: Env.run goi thang dem_serial_service.chay(plan) (ngoai /analyze; test_b62d_* dung lai lam
            # fixture) -> khai dich vu, token trong plan van thang. Cay cu chua co dich_vu -> khong khai.
            try:
                from app.adapters import auth_plan as _ap
            except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
                _ap = None
            _dv = getattr(_ap, "dich_vu", None)
            if _ap is not None and hasattr(_ap, "authorization"):
                # BAI 54 v4: plan["auth"] khong con la nguon -> khai nguoi hoi tu token cua ca (khong token = che do
                # dich vu cua yeu cau), nhu cua vao that.
                khai = _ap.nguoi_hoi({"mes_token": token})
            elif _dv:
                khai = _dv("kiem_thu: test_b66_dem_serial Env.run: goi thang dem_serial")
            else:
                khai = contextlib.nullcontext()
            try:
                with khai:
                    return asyncio.run(D.chay(plan))
            except D._CauCoDinh as e:
                return {"loi": e, "chat_text": e.text(locale), "rows": []}
        finally:
            (svc._fetch_all, D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen,
             gio_vn.bay_gio, time_expressions.find) = sv


# ---- du lieu chuan: khung 19:04-20:04 VN = 12:04-13:04 UTC
TRONG = [row("2026-10-19T12:04:00.000000Z"), row("2026-10-19T12:30:00Z"), row("2026-10-19T13:03:59.999999Z")]
NGOAI = [row("2026-10-19T12:03:59.999999Z"), row("2026-10-19T13:04:00Z"),
         row("2026-10-18T12:30:00Z", actual="2026-10-18"),                 # ngay khac
         row("2026-10-19T12:30:00Z", proc="AIRLEAK2")]                      # may khac
DATA = TRONG + NGOAI

# 1. cau 1860: dung so, bien [tu, den), may khac / ngay khac khong lot vao
e = Env(DATA, find=tw())
r = e.run()
check("1 co ket qua, khong hoi lai", "loi" not in r, r.get("chat_text"))
check("1 so serial = 3 (bien [tu, den))", r["rows"] and r["rows"][0]["so_serial"] == 3, r["rows"])
check("1 dung 1 luot MES, dung SCAN_PATH", len(e.calls) == 1 and e.calls[0][1] == SCAN_PATH, e.calls)
p = e.calls[0][2]
check("1 processPks cua may (chong bo loc may)", p.get("processPks") == "FAC01-77", p)
check("1 displayType=actual, KHONG finalYn / reflect (cong doan giua)",
      p.get("displayType") == "actual" and "finalYn" not in p and "reflect" not in p, p)
# S2 02/11: scan fetch starts one day before the window day
check("1 from = hom qua, to = hom nay", p["from"] == "2026-10-18" and p["to"] == "2026-10-19", p)
check("1 token nguoi dung duoc chuyen", e.calls[0][3] == "tok-gia", e.calls[0][3])
check("1 chat_text co may + khung", "TMS-029-0001" in r["chat_text"] and "19:04" in r["chat_text"] and "20:04" in r["chat_text"])
d = D.dem(DATA, HOM_NAY, "19:04", "20:04")
check("1 dem thuan tren du lieu tho cung gia tri (loc theo gio)", d["so_serial"] == 3 + 1, d)   # +1 dong may khac, cung ngay/gio
check("1 bien: dung 19:04:00 tinh, 20:04:00 khong",
      D.dem([row("2026-10-19T12:04:00Z"), row("2026-10-19T13:04:00Z")], HOM_NAY, "19:04", "20:04")["so_serial"] == 1)

# 2. DISTINCT + MANUAL
rows2 = [row("2026-10-19T12:10:00Z", serial="S1"), row("2026-10-19T12:11:00Z", serial="S1"),
         row("2026-10-19T12:12:00Z", serial="S2"), row("2026-10-19T12:13:00Z", qty=40),
         row("2026-10-19T12:14:00Z", qty=10)]
d2 = D.dem(rows2, HOM_NAY, "19:04", "20:04")
check("2 trung nhan -> DISTINCT (2), khong 3", d2["so_serial"] == 2 and d2["so_luot"] == 3 and d2["trung"] == 1 and d2["co_nhan"], d2)
check("2 MANUAL tach rieng, khong cong vao serial", d2["manual_dong"] == 2 and d2["manual_qty"] == 50, d2)
r2 = Env(rows2, find=tw()).run()
check("2 chat_text noi MANUAL + trung nhan", "MANUAL" in r2["chat_text"] and "50" in r2["chat_text"], r2["chat_text"])
d2b = D.dem(TRONG + [row("2026-10-19T12:20:00Z", qty=0), row("hong"), {"x": 1}], HOM_NAY, "19:04", "20:04")
check("2 serialQty 0 / gio hong bi bo, khong tinh", d2b["so_serial"] == 3 and d2b["bo_dong"] == 3, d2b)

# 3. UTC -> VN; ca dem
check("3 12:30Z = 19:30 VN trong khung", D.dem([row("2026-10-19T12:30:00Z")], HOM_NAY, "19:00", "20:00")["so_serial"] == 1)
check("3 12:30Z KHONG nam trong 12:00-13:00 VN (chong bo +7h)",
      D.dem([row("2026-10-19T12:30:00Z")], HOM_NAY, "12:00", "13:00")["so_serial"] == 0)
check("3 productionTime khong mui gio coi la UTC",
      D.dem([row("2026-10-19T12:30:00")], HOM_NAY, "19:00", "20:00")["so_serial"] == 1)
dem_ = [row("2026-10-18T19:30:00Z", actual="2026-10-18"), row("2026-10-18T10:00:00Z", actual="2026-10-18")]
e3 = Env(dem_, find=tw("02:00", "03:00"))
r3 = e3.run()
check("3 ca dem: from lui 1 ngay, to = ngay", e3.calls and e3.calls[0][2]["from"] == "2026-10-18" and e3.calls[0][2]["to"] == "2026-10-19", e3.calls)
check("3 ca dem: dem dung 1 (02:30 VN)", r3["rows"] and r3["rows"][0]["so_serial"] == 1, r3)
e3b = Env(DATA, find=tw("06:00", "07:00"))
e3b.run()
check("3 gio_tu = 06:00 from = hom qua", e3b.calls and e3b.calls[0][2]["from"] == "2026-10-18", e3b.calls)

# 4. tim may
for cau, may in (("máy airleak test 1 bao nhiêu serial", "airleak test 1"),
                 ("máy air leak test 1 bao nhiêu serial", "air leak test 1")):
    e4 = Env(DATA, find=tw())
    r4 = e4.run(text=cau, may=may)
    check("4 '%s' -> TMS-029-0001" % cau, "loi" not in r4 and "TMS-029-0001" in r4["chat_text"], r4["chat_text"])
e4 = Env(DATA, find=tw())
r4 = e4.run(text="airleak test bao nhiêu serial", may="airleak test")
check("4 hai may -> hoi lai liet ke, 0 luot MES", isinstance(r4.get("loi"), D.HoiLai) and "TMS-030-0001" in r4["chat_text"]
      and not e4.calls, r4["chat_text"])
# E811 (E797 V2, GS E810/E809): case 4 ('abc xyz 99', in neither the KG
# nor the machine catalogue) now runs WITHOUT the old SKIP: the live MES
# catalogue is stubbed at MesCatalogAdapter.lookup_code (the test_e795
# pattern, so the real catalog_fallback runs; no real MES call) and each
# catalogue answer takes its E797 branch. The old E201 station list of
# the DM fixture is built from the shared khung_tra_loi source, never
# written out by hand.
from app.adapters import mes_catalog as _mes_cat  # noqa: E402
from app.ai import khung_tra_loi as _ktl  # noqa: E402

_CAT4 = {"found": {}, "err": set(), "calls": []}
_ORIG_LOOKUP4 = _mes_cat.MesCatalogAdapter.lookup_code


async def _fake_lookup4(self, factory, code):
    _CAT4["calls"].append((self.node_type, str(code)))
    if self.node_type in _CAT4["err"]:
        raise RuntimeError("catalogue: fake connection failure")
    _nm = _CAT4["found"].get((self.node_type, str(code)))
    return None if _nm is None else {"code": str(code), "name": _nm}


def _set_cat4(found=None, err=()):
    _CAT4["found"] = dict(found or {})
    _CAT4["err"] = set(err)
    _CAT4["calls"] = []
    _mes_cat.MesCatalogAdapter.lookup_code = _fake_lookup4


_OLD_LIST4 = ("• CAS01-110 (Air Leak Test) — 1: TMS-029-0001\n"
              "• CAS01-110 (Air leak test 2) — 1: TMS-030-0001")


def _old_text4():
    return _ktl.cau("ds_tram_khong_thay", "vi", cum="abc xyz 99",
                    nha_may=thuc_the.ten_hien_thi("TMS"), ten=_OLD_LIST4)


try:
    _set_cat4({})
    e4 = Env(DATA, find=tw())
    r4 = e4.run(text="máy abc xyz 99 bao nhiêu serial", may="abc xyz 99")
    check("4 E797 khong co trong MES -> M9 + list cu, 0 luot MES",
          isinstance(r4.get("loi"), D._M9HoiLai)
          and r4["chat_text"] == _ktl.cau("kg_not_in_catalog", "vi") + "\n" + _old_text4()
          and not e4.calls, r4.get("chat_text"))
    check("4 E797 khong co: danh muc goi dung 2 loai, 1 lan moi loai",
          _CAT4["calls"] == [("work_station", "abc xyz 99"), ("equipment_id", "abc xyz 99")], _CAT4["calls"])
    _set_cat4({}, err={"work_station", "equipment_id"})
    e4 = Env(DATA, find=tw())
    r4 = e4.run(text="máy abc xyz 99 bao nhiêu serial", may="abc xyz 99")
    check("4 E797 MES khong toi duoc -> 1 dong loi nguon + list cu",
          isinstance(r4.get("loi"), D._MesUnreachableHoiLai)
          and r4["chat_text"] == _ktl.cau_loi_mes_unreachable("vi", thuc_the.ten_hien_thi("TMS")) + "\n" + _old_text4()
          and _ktl.cau("kg_not_in_catalog", "vi") not in r4["chat_text"]
          and not e4.calls, r4.get("chat_text"))
    _set_cat4({("equipment_id", "abc xyz 99"): "May 99"})
    _cd4 = dict(CONG_DOAN)
    _cd4["abc xyz 99"] = {"process_id": 77, "so_may": 1}
    e4 = Env(DATA, find=tw(), cd=_cd4)
    r4 = e4.run(text="máy abc xyz 99 bao nhiêu serial", may="abc xyz 99")
    check("4 E797 MES co may -> dem tiep dung so 3, 1 luot MES",
          "loi" not in r4 and r4["rows"] and r4["rows"][0]["so_serial"] == 3 and len(e4.calls) == 1,
          r4.get("chat_text"))
    check("4 E797 co may: danh muc dung o equipment_id",
          _CAT4["calls"] == [("work_station", "abc xyz 99"), ("equipment_id", "abc xyz 99")], _CAT4["calls"])
finally:
    _mes_cat.MesCatalogAdapter.lookup_code = _ORIG_LOOKUP4
e4 = Env(DATA, find=tw(), dm=[])
r4 = e4.run()
check("4 danh muc rong -> khong doan", isinstance(r4.get("loi"), D.KhongThay) and not e4.calls)
e4 = Env(DATA, find=tw(), cd={})
r4 = e4.run()
check("4 may khong co process_id -> bao chua noi duoc, khong goi MES",
      isinstance(r4.get("loi"), D.KhongThay) and "công đoạn" in r4["chat_text"] and not e4.calls, r4["chat_text"])
# may chi co o nha may khac: ten chi lo khi co quyen
DM_TMS = [dict(x, factory="TMS") for x in DM]


def tim_khac(quyen):
    # May chi co o TMS, nguoi hoi dang o ngu canh DJVN1
    return thuc_the.tim_may("máy airleak test 1", "DJVN1", DM_TMS, nha_may_co_quyen=quyen)


check("4 khong quyen: khong thay + khong lo ten nha may khac",
      tim_khac([])["khong_thay"] and tim_khac([])["goi_y_nha_may"] == [], tim_khac([]))
check("4 co quyen: moi goi y nha may khac", tim_khac(["TMS", "DJVN1"])["goi_y_nha_may"] == ["TMS"], tim_khac(["TMS", "DJVN1"]))
e4 = Env(DATA, find=tw(), dm=[], quyen=[])


async def nap_djvn(fac):
    return [dict(x, factory="TMS") for x in DM]


e4.nap = nap_djvn
r4 = e4.run(fac="DJVN1")
check("4 chay(): may chi o nha may khac, khong quyen -> khong lo ten nha may",
      isinstance(r4.get("loi"), D.KhongThay) and "TMS" not in r4["chat_text"] and not e4.calls, r4["chat_text"])
e4 = Env(DATA, find=tw(), quyen=["TMS"])
e4.nap = nap_djvn
r4 = e4.run(fac="DJVN1")
check("4 chay(): co quyen -> goi y nha may TMS", isinstance(r4.get("loi"), D.KhongThay) and "TMS" in r4["chat_text"], r4["chat_text"])

# 5. khung gio — E300 (V2): malformed windows now arrive malformed through
# args / the ticket frame, not through a find stub. Outputs unchanged.
KHUNG_5_NHIEU_NGAY = {"thoi_gian": {"kieu": "gan_day", "nguyen_van": "2 ngay gan day", "don_vi": "ngay", "so_nguyen_van": "2"}}
for ten, args, khung5 in (("khong co khung", None, None), ("khung khong phai time_window", {}, None),
                          ("thieu gio_tu", {"gio_den": "20:04"}, None),
                          ("thieu gio_den", {"gio_tu": "19:04"}, None),
                          ("khung khac ngay", None, KHUNG_5_NHIEU_NGAY),
                          ("gio dao nguoc", {"gio_tu": "20:04", "gio_den": "19:04"}, None),
                          ("args chi co gio_tu", {"gio_tu": "19:04"}, None),
                          ("gio rac", {"gio_tu": "25:99", "gio_den": "26:00"}, None)):
    e5 = Env(DATA, find=None)
    r5 = e5.run(text=CAU_KO_KHUNG, args=args, khung=khung5)
    check("5 %s -> HoiLai, 0 luot MES" % ten, isinstance(r5.get("loi"), D.HoiLai) and not e5.calls, r5.get("chat_text"))
e5 = Env(DATA, find=None)
r5 = e5.run(args={"gio_tu": "19:04", "gio_den": "20:04"})
check("5 args gio_tu/gio_den (khong can find) dung ngay hom nay", "loi" not in r5 and r5["rows"][0]["so_serial"] == 3, r5)
r5 = Env(DATA, find=None).run(args={"gio_tu": "19:04", "gio_den": "20:04", "ngay": "2026-10-18"})
check("5 args.ngay duoc dung", "loi" not in r5 and r5["rows"][0]["ngay"] == "2026-10-18", r5)
check("5 khong doan gio khi thieu khung (chong tu doan)", "19:04" not in Env(DATA, find=None).run(text=CAU_KO_KHUNG)["chat_text"])

# 6. tuong lai
e6 = Env(DATA, find=tw("22:00", "23:00"))
r6 = e6.run()
check("6 khung tuong lai -> chua co du lieu, 0 luot MES", isinstance(r6.get("loi"), D.KhongThay) and not e6.calls, r6["chat_text"])
e6 = Env(DATA, find=tw("20:30", "22:00"))
r6 = e6.run()
check("6 khung dang chay -> co so + ghi chua ket thuc", "loi" not in r6 and "chưa kết thúc" in r6["chat_text"], r6["chat_text"])

# 7. nha may khong ro
e7 = Env(DATA, find=tw())
r7 = e7.run(fac="")
check("7 thieu nha may -> hoi lai, 0 luot MES", isinstance(r7.get("loi"), D.HoiLai) and not e7.calls)

# 8. loi MES, cat trang
import httpx  # noqa: E402

for ten, ex in (("5xx", httpx.ConnectError("MES tra ma 500")), ("401", MesAuthError(SCAN_PATH, "601"))):
    r8 = Env(DATA, find=tw(), loi=ex).run()
    check("8 MES %s -> rows rong, khong 'Có N serial'" % ten, r8["rows"] == [] and "Có" not in r8["chat_text"][:3], r8["chat_text"])
r8 = Env(DATA, find=tw(), cat=40).run()
check("8 cat trang -> 'Ít nhất' + canh bao", "Ít nhất" in r8["chat_text"] and "cắt" in r8["chat_text"], r8["chat_text"])
r8 = Env(DATA + [row("2026-10-19T12:30:00Z", proc="AIRLEAK2")], find=tw()).run()
check("8 co ca khoang khung cua cong doan khac cung ngay van chi lay cong doan cua may", bool(r8["rows"]) and r8["rows"][0]["so_serial"] == 3, r8["rows"])


class _TraNhieuCongDoan(Env):
    async def fetch(self, factory, path, params, token=None):
        self.calls.append((factory, path, dict(params), token))
        return _Rows(self.data)


e8 = _TraNhieuCongDoan(DATA + [row("2026-10-19T12:30:00Z", proc="AIRLEAK2")], find=tw())
r8 = e8.run()
check("8 MES khong loc duoc cong doan -> khong dua so", r8["rows"] == [], r8)
r8 = Env(DATA, find=tw(), cd={"TMS-029-0001": {"process_id": 77, "so_may": 3}}).run()
check("8 cong doan nhieu may -> noi ro la cua ca cong doan", "3 máy" in r8["chat_text"], r8["chat_text"])

# 9. dong nguon vi / en / ko
for lc, mau in (("vi", "theo kết quả sản xuất ghi nhận (có thể lệch số máy đếm)"),
                ("en", "per recorded production results (may differ from the machine's own count)"), ("ko", "생산 실적")):
    r9 = Env(DATA, find=tw()).run(locale=lc)
    check("9 dong nguon %s" % lc, mau in r9["chat_text"], r9["chat_text"])
r9 = Env(DATA, find=tw()).run(locale="en")
check("9 en: khong lan tieng Viet", "Có" not in r9["chat_text"] and "serials registered" in r9["chat_text"], r9["chat_text"])

# HAM-CHET V2 (GS E516): dem_serial_plan removed, no production caller.
# E810 G3 (GS E516/E809): the old '0 LLM' rule-path expectation is NOT
# restored. Routing goes through the LLM path, faked here: the stub
# replaces goi_tool_select and returns the ticket the LLM would choose;
# select() still runs the real frame check + validation, so the plan
# (tool + args) is what is asserted.
def _llm_ticket(tool, nguyen_van, loai, chi_so):
    return {"loai_cau": "du_lieu", "cong_cu": tool, "chi_so": chi_so,
            "doi_tuong": [{"nguyen_van": nguyen_van, "loai": loai}], "tham_chieu": "khong", "thieu": []}


def _select_with_fake_llm(ticket, q, ctx):
    async def fake_goi(user_input, c, locale="vi"):
        legacy = to_legacy_obj(copy.deepcopy(ticket))
        kh = _kiem_khung(legacy, user_input, dict(c) if isinstance(c, dict) else {})
        out = {"obj": legacy, "loi": None}
        if kh:
            out["khung"] = kh
        return out

    real_goi = tool_selector.goi_tool_select
    tool_selector.goi_tool_select = fake_goi
    try:
        return asyncio.run(tool_selector.select(q, dict(ctx), "vi"))
    finally:
        tool_selector.goi_tool_select = real_goi


tool_selector.ENABLED = True
CTX10 = {"factory_code": "TMS"}
sel = _select_with_fake_llm(_llm_ticket("dem_serial", "airleak test 1", "may", ["so_serial"]), CAU, CTX10)
check("10 select(fake LLM) tra dem_serial", isinstance(sel, dict) and sel.get("tool") == "dem_serial", sel)
check("10 select(fake LLM) dem_serial args dung: equipment + factory",
      isinstance(sel, dict) and (sel.get("args") or {}).get("equipment") == "AIRLEAK TEST 1" and (sel.get("args") or {}).get("factory") == "TMS", sel)
sel = _select_with_fake_llm(_llm_ticket("truy_vet", "ABC123", "nhan", ["truy_vet"]), "truy vết nhãn ABC123", CTX10)
check("10 select(fake LLM) 'truy vết nhãn' van la truy_vet", isinstance(sel, dict) and sel.get("tool") == "truy_vet", sel)
check("10 dem_serial co trong _TOOL_LUAT va tools.yaml", "dem_serial" in tool_selector._TOOL_LUAT
      and tool_selector.tool_by_name("dem_serial") is not None)
# No key and no stub: the real goi_tool_select reports khong_key and
# select() returns None, as designed.
try:
    from app.ai import groq_keys as _gk
    _has_keys_real = _gk.has_keys
    _gk.has_keys = lambda: False
except Exception:  # noqa: BLE001 - module absent in the stripped snapshot; the temp stub there already reports no keys
    _gk = None
try:
    kq10 = asyncio.run(tool_selector.goi_tool_select(CAU, dict(CTX10), "vi"))
    check("10 khong key + khong stub -> loi khong_key", kq10.get("loi") == "khong_key", kq10)
    check("10 khong key + khong stub -> select None", asyncio.run(tool_selector.select(CAU, dict(CTX10), "vi")) is None)
finally:
    if _gk is not None:
        _gk.has_keys = _has_keys_real

# 11. so trong chat_text == so ham dem
rows11 = [row("2026-10-19T12:%02d:00Z" % m, serial="S%d" % (m % 7)) for m in range(5, 50)]
d11 = D.dem([x for x in rows11], HOM_NAY, "19:04", "20:04")
r11 = Env(rows11, find=tw()).run()
m11 = re.search(r"\*\*(\d+)\*\*", r11["chat_text"])
check("11 so in ra == so ham dem", m11 and int(m11.group(1)) == d11["so_serial"] == 7 and bool(r11["rows"]) and r11["rows"][0]["so_serial"] == 7,
      (r11["chat_text"], d11))

print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
