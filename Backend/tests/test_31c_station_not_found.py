# -*- coding: utf-8 -*-
"""KHOAN-31C-TRAM-KHONG-MAY-V1 (GS E188): a named station/machine phrase that
neither the KG resolver nor the catalogue resolves -> the ask-back names the
phrase and lists the factory's real stations (code - station (equipment)),
capped like nhieu_may. No machine is guessed, no MES call is made.

V2: one line per station, from the loaded catalogue (workstation_name):
station - N: first 3 codes by code, stations sorted by similarity (E201),
machines without a station on their own last line(s) labelled by equipment
name; at most 10 station lines, more -> a more-stations line (vi/en/ko).

Real chain 12/11 (TMS): a serial count through a leadwire welding station
was answered with the generic "which machine?" question although the user
had already named the station. Fixture names are made up (E54).

Run (from Backend): python tests/test_31c_station_not_found.py
"""
import asyncio
import os
import sys

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))

from app.adapters import dem_serial_service as dss  # noqa: E402
from app.adapters import dw_reader  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.planner import kg_station_resolver as kg  # noqa: E402
from app.planner import thuc_the as tt  # noqa: E402

_FAILS = []
_COUNT = [0]


def check(name, ok, detail=""):
    _COUNT[0] += 1
    print(("DAT  " if ok else "SAI  ") + name + ("" if ok else " -> %r" % (detail,)))
    if not ok:
        _FAILS.append(name)


def _is_config_call(call):
    """True when a recorded MES call is the day-start Factory Configuration read (E904)."""
    path = call[1] if isinstance(call, (list, tuple)) and len(call) > 1 else None
    return isinstance(path, str) and path.endswith(dss.FACTORY_CONFIG_PATH)


def _mes_data_calls(calls):
    """Recorded MES calls except the day-start Factory Configuration read."""
    return [c for c in calls if not _is_config_call(c)]


def _mes_config_calls(calls):
    """Day-start Factory Configuration reads within the recorded calls (E913: at most one per turn)."""
    return [c for c in calls if _is_config_call(c)]


def _row(code, name, station):
    return {"factory": "FAC01", "equipment_code": code, "equipment_name": name,
            "equipment_class_name": "Cleaner", "line_id": 1, "state": "RUNNING",
            "workstation_name": station}


_DM = [
    _row("ZZ-701-0001", "QX02-010", "Welding M/C"),
    _row("ZZ-702-0001", "QX02-020", "Welding M/C"),
    _row("ZZ-703-0001", "QX02-030", "Foam wash M/C"),
    _row("ZZ-704-0001", "QX02-040", None),
]

_DM12 = [_row("ZZ-71%02d-0001" % i, "QX03-%03d" % i,
              "Welding M/C" if i % 2 else "Foam wash M/C") for i in range(12)]

# V2 fixtures (made-up names/codes, E54).
_DM_V2_12_4 = [
    _row("ZZ-%03d-0001" % code, "QX04-%03d" % n, station)
    for n, (code, station) in enumerate([
        (801, "Welding M/C"), (802, "Welding M/C"), (803, "Welding M/C"),
        (804, "Welding M/C"), (805, "Welding M/C"), (806, "Welding M/C"),
        (807, "Foam wash M/C"), (808, "Foam wash M/C"), (809, "Foam wash M/C"),
        (810, "Assembly"), (811, "Assembly"), (812, "Packing"),
    ], start=1)
]

_DM_V2_13 = [
    _row("ZZ-9%02d-0001" % i, "QX05-%03d" % i, "Station %02d" % i)
    for i in range(1, 14)
]

_DM_V2_NONAME = [
    _row("ZZ-821-0001", "QX06-001", "Welding M/C"),
    _row("ZZ-822-0001", "QX06-002", None),
    _row("ZZ-823-0001", "QX06-003", None),
    _row("ZZ-824-0001", "", None),
]

PHRASE = "trạm hàn dây đồng"


# --- unit harness (KG off / on, catalogue stubbed like test_31e) ----------------

_DM_HOLDER = {"dm": list(_DM)}
_MES = {"cong_doan": 0}


async def _no_kg(fac):
    raise RuntimeError("kg off in this test")


async def _nap(fac):
    return list(_DM_HOLDER["dm"])


async def _quyen(fac_api):
    return []


def _tim_empty(text, fac, dm, nha_may_co_quyen=None):
    return {"chon": None, "mo_ho": [], "nhieu": [], "khong_thay": False, "goi_y_nha_may": []}


def _tim_one(text, fac, dm, nha_may_co_quyen=None):
    return {"chon": {"ma": "ZZ-701-0001", "ten": "QX02-010"}, "mo_ho": [], "nhieu": [],
            "khong_thay": False, "goi_y_nha_may": []}


def _tim_many(text, fac, dm, nha_may_co_quyen=None):
    return {"chon": None, "mo_ho": tt._lua_chon(dm, list(range(len(dm)))), "nhieu": [],
            "khong_thay": False, "goi_y_nha_may": []}


def _tim_not_found(text, fac, dm, nha_may_co_quyen=None):
    return {"chon": None, "mo_ho": [], "nhieu": [], "khong_thay": True, "goi_y_nha_may": []}


async def _cong_doan_spy(fac, ma):
    _MES["cong_doan"] += 1
    return {"process_id": 77, "so_may": 1}


# Fake live MES catalogue (V2 rule 3): found maps (node_type, code) to a
# name; error_types raise RuntimeError like a failed catalogue call;
# anything else answers 'not found' (catalogue reached, no such code).
_MES_MODE = {"found": {}, "error_types": set()}


def _install_mes():
    from app.adapters import mes_catalog
    orig = mes_catalog.MesCatalogAdapter.lookup_code

    async def _lookup(self, factory, code):
        if self.node_type in _MES_MODE["error_types"]:
            raise RuntimeError("catalogue: fake connection failure")
        hit = _MES_MODE["found"].get((self.node_type, str(code)))
        return {"code": str(code), "name": hit} if hit is not None else None

    mes_catalog.MesCatalogAdapter.lookup_code = _lookup
    return orig


def _restore_mes(orig):
    from app.adapters import mes_catalog
    mes_catalog.MesCatalogAdapter.lookup_code = orig


def _set_mes(found=None, error_types=()):
    _MES_MODE["found"] = dict(found or {})
    _MES_MODE["error_types"] = set(error_types)


def _texts(e):
    # e.text() resolves callable params (the overflow suffix) per language,
    # the same path app.py uses for the live answer.
    return {lang: e.text(lang) for lang in ("vi", "en", "ko")}


_OLD_GENERIC = {"vi": "cho máy nào", "en": "Which machine do you want",
                "ko": "어느 설비의 시리얼을 집계할까요"}


def _check_station_list(name, e):
    txts = _texts(e)
    for lang in ("vi", "en", "ko"):
        txt = txts[lang]
        check("%s %s names the phrase" % (name, lang), PHRASE in txt, txt)
        check("%s %s lists the welding station" % (name, lang), "Welding M/C" in txt, txt)
        check("%s %s lists the wash station" % (name, lang), "Foam wash M/C" in txt, txt)
        check("%s %s lists one line per station with count + codes" % (name, lang),
              "• Welding M/C — 2: ZZ-701-0001, ZZ-702-0001" in txt, txt)
        check("%s %s lists the wash station count" % (name, lang),
              "• Foam wash M/C — 1: ZZ-703-0001" in txt, txt)
        check("%s %s keeps the no-station machine on its own last line" % (name, lang),
              "• QX02-040 — 1: ZZ-704-0001" in txt, txt)
        # E201 (C): stations are ordered by name similarity to the phrase (difflib), no longer A-Z
        check("%s %s sorts stations by similarity, unnamed last" % (name, lang),
              txt.index("Welding M/C") < txt.index("Foam wash M/C") < txt.index("QX02-040"), txt)
        check("%s %s has no generic which-machine question" % (name, lang),
              _OLD_GENERIC[lang] not in txt, txt)
        check("%s %s has no V1 machine lines" % (name, lang), "• **" not in txt, txt)


QUESTION = "trạm hàn dây đồng hôm nay có bao nhiêu serial"


def _patch_unit(kg_fn, tim_fn):
    orig = (dw_reader.kg_index, tt.nap_danh_muc_may, tt.tim_may, tt.nha_may_co_quyen, dss._cong_doan)
    dw_reader.kg_index, tt.nap_danh_muc_may, tt.tim_may, tt.nha_may_co_quyen, dss._cong_doan = (
        kg_fn, _nap, tim_fn, _quyen, _cong_doan_spy)
    return orig


def _unpatch_unit(orig):
    (dw_reader.kg_index, tt.nap_danh_muc_may, tt.tim_may, tt.nha_may_co_quyen,
     dss._cong_doan) = orig


def _case_kg_off():
    _DM_HOLDER["dm"] = list(_DM)
    _MES["cong_doan"] = 0
    orig = _patch_unit(_no_kg, _tim_empty)
    try:
        try:
            asyncio.run(dss.giai_may(QUESTION, "FAC01", [PHRASE]))
            check("KG off: unknown station phrase -> HoiLai", False, "no exception")
        except dss.HoiLai as e:
            check("KG off: unknown station phrase -> HoiLai tram_khong_thay",
                  e.ly_do == "tram_khong_thay", e.ly_do)
            check("KG off: ask-back still reports the missing machine slot",
                  getattr(e, "missing", None) == "may", getattr(e, "missing", None))
            _check_station_list("KG off", e)
        check("KG off: 0 MES process reads", _MES["cong_doan"] == 0, _MES)
        _DM_HOLDER["dm"] = list(_DM12)
        try:
            asyncio.run(dss.giai_may(QUESTION, "FAC01", [PHRASE]))
            check("KG off: 12-machine factory -> HoiLai", False, "no exception")
        except dss.HoiLai as e:
            txt = e.text("vi")
            lines = [ln for ln in txt.splitlines() if ln.startswith("• ")]
            check("KG off: 12 machines / 2 stations -> 2 station lines", len(lines) == 2, txt)
            check("KG off: welding station shows 6 machines, first 3 codes",
                  "• Welding M/C — 6: ZZ-7101-0001, ZZ-7103-0001, ZZ-7105-0001" in txt, txt)
            check("KG off: wash station shows 6 machines, first 3 codes",
                  "• Foam wash M/C — 6: ZZ-7100-0001, ZZ-7102-0001, ZZ-7104-0001" in txt, txt)
    finally:
        _unpatch_unit(orig)


def _kg_node(node_type, node_id, code, name):
    return {"node_type": node_type, "node_id": node_id, "code": code, "name": name,
            "state": "RUNNING", "aliases": []}


_KG_INDEX = {"factory": "FAC01", "version": "31c-test", "nodes": [
    _kg_node("work_station", 100, "WS-WELD-1", "Welding M/C"),
    _kg_node("work_station", 101, "WS-WASH-1", "Foam wash M/C"),
    _kg_node("equipment_id", 200, "ZZ-701-0001", "QX02-010"),
    _kg_node("equipment_id", 201, "ZZ-703-0001", "QX02-030"),
], "edges": [
    {"src_type": "work_station", "src_id": 100, "rel": "chua",
     "dst_type": "equipment_id", "dst_id": 200},
    {"src_type": "work_station", "src_id": 101, "rel": "chua",
     "dst_type": "equipment_id", "dst_id": 201},
]}


async def _kg_on(fac):
    return _KG_INDEX


def _case_kg_on():
    _DM_HOLDER["dm"] = list(_DM)
    _MES["cong_doan"] = 0
    check("KG on: real resolver does not resolve the phrase",
          kg.resolve(_KG_INDEX, PHRASE)["status"] != "single",
          kg.resolve(_KG_INDEX, PHRASE))
    orig = _patch_unit(_kg_on, _tim_empty)
    try:
        try:
            asyncio.run(dss.giai_may(QUESTION, "FAC01", [PHRASE]))
            check("KG on: unresolved phrase -> HoiLai", False, "no exception")
        except dss.HoiLai as e:
            check("KG on: unresolved phrase -> HoiLai tram_khong_thay",
                  e.ly_do == "tram_khong_thay", e.ly_do)
            _check_station_list("KG on", e)
        check("KG on: 0 MES process reads", _MES["cong_doan"] == 0, _MES)
    finally:
        _unpatch_unit(orig)


def _case_controls():
    _DM_HOLDER["dm"] = list(_DM)
    orig = _patch_unit(_no_kg, _tim_empty)
    try:
        try:
            asyncio.run(dss.giai_may("hôm nay có bao nhiêu serial", "FAC01"))
            check("control: no phrase -> HoiLai", False, "no exception")
        except dss.HoiLai as e:
            check("control: no phrase -> hoi_may as before", e.ly_do == "hoi_may", e.ly_do)
        try:
            asyncio.run(dss.giai_may("hôm nay có bao nhiêu serial", "FAC01", []))
            check("control: empty doi_tuong -> HoiLai", False, "no exception")
        except dss.HoiLai as e:
            check("control: empty doi_tuong -> hoi_may as before", e.ly_do == "hoi_may", e.ly_do)
        _MES["cong_doan"] = 0
        tt.tim_may = _tim_one
        got = asyncio.run(dss.giai_may(QUESTION, "FAC01", [PHRASE]))
        check("control: phrase matches one machine -> chosen",
              got.get("ma") == "ZZ-701-0001" and got.get("process_id") == 77, got)
        check("control: chosen machine reads its process once", _MES["cong_doan"] == 1, _MES)
        tt.tim_may = _tim_many
        try:
            asyncio.run(dss.giai_may(QUESTION, "FAC01", [PHRASE]))
            check("control: phrase matches many -> HoiLai", False, "no exception")
        except dss.HoiLai as e:
            check("control: phrase matches many -> nhieu_may as before",
                  e.ly_do == "nhieu_may", e.ly_do)
        tt.tim_may = _tim_not_found
        try:
            asyncio.run(dss.giai_may(QUESTION, "FAC01", [PHRASE]))
            check("control: khong_thay -> KhongThay", False, "no exception")
        except dss.KhongThay as e:
            check("control: khong_thay -> khong_thay_may as before",
                  e.ly_do == "khong_thay_may", e.ly_do)
        except dss.HoiLai as e:
            check("control: khong_thay -> khong_thay_may as before", False, "HoiLai " + e.ly_do)
    finally:
        _unpatch_unit(orig)


def _v2_ask(dm):
    _DM_HOLDER["dm"] = list(dm)
    _MES["cong_doan"] = 0
    orig = _patch_unit(_no_kg, _tim_empty)
    try:
        try:
            asyncio.run(dss.giai_may(QUESTION, "FAC01", [PHRASE]))
            return None
        except dss.HoiLai as e:
            return e
    finally:
        _unpatch_unit(orig)


def _case_v2_station_lines():
    e = _v2_ask(_DM_V2_12_4)
    check("V2 12/4: unknown phrase -> HoiLai tram_khong_thay",
          e is not None and e.ly_do == "tram_khong_thay", e.ly_do if e else "no exception")
    if e is not None:
        txts = _texts(e)
        txt = txts["vi"]
        lines = [ln for ln in txt.splitlines() if ln.startswith("• ")]
        check("V2 12/4: exactly 4 station lines", len(lines) == 4, txt)
        check("V2 12/4: welding line has 6 machines, first 3 codes",
              "• Welding M/C — 6: ZZ-801-0001, ZZ-802-0001, ZZ-803-0001" in txt, txt)
        check("V2 12/4: foam line has 3 machines",
              "• Foam wash M/C — 3: ZZ-807-0001, ZZ-808-0001, ZZ-809-0001" in txt, txt)
        check("V2 12/4: assembly line has 2 machines",
              "• Assembly — 2: ZZ-810-0001, ZZ-811-0001" in txt, txt)
        check("V2 12/4: fourth station is listed (V1 showed only the first 10 machines)",
              "• Packing — 1: ZZ-812-0001" in txt, txt)
        # E201 (C): order = name similarity to the phrase (difflib), ties by name
        check("V2 12/4: stations sorted by similarity",
              [ln.split(" — ")[0] for ln in lines] == ["• Packing", "• Welding M/C", "• Assembly", "• Foam wash M/C"], lines)
        check("V2 12/4: no overflow line when 4 stations",
              "trạm khác" not in txts["vi"] and "more stations" not in txts["en"], txts)
    e = _v2_ask(_DM_V2_13)
    check("V2 13 stations: unknown phrase -> HoiLai tram_khong_thay",
          e is not None and e.ly_do == "tram_khong_thay", e.ly_do if e else "no exception")
    if e is not None:
        txts = _texts(e)
        lines = [ln for ln in txts["vi"].splitlines() if ln.startswith("• ")]
        check("V2 13 stations: capped at 10 station lines", len(lines) == 10, txts["vi"])
        check("V2 13 stations: 11th station is not listed", "Station 11" not in txts["vi"], txts["vi"])
        check("V2 13 stations: vi overflow says 3 more stations", "Còn 3 trạm khác." in txts["vi"], txts["vi"])
        check("V2 13 stations: en overflow says 3 more stations", "There are 3 more stations." in txts["en"], txts["en"])
        check("V2 13 stations: ko overflow says 3 more stations", "스테이션이 3개 더 있습니다." in txts["ko"], txts["ko"])
    e = _v2_ask(_DM_V2_NONAME)
    check("V2 unnamed: unknown phrase -> HoiLai tram_khong_thay",
          e is not None and e.ly_do == "tram_khong_thay", e.ly_do if e else "no exception")
    if e is not None:
        txt = _texts(e)["vi"]
        lines = [ln for ln in txt.splitlines() if ln.startswith("• ")]
        check("V2 unnamed: named station first, unnamed last",
              [ln.split(" — ")[0] for ln in lines] == ["• Welding M/C", "• QX06-002", "• QX06-003", "• ZZ-824-0001"], lines)
        check("V2 unnamed: machine without a name falls back to its code",
              "• ZZ-824-0001 — 1: ZZ-824-0001" in txt, txt)
    e = _v2_ask([
        _row("ZZ-831-0001", "QX07-001", "Welding M/C"),
        _row("ZZ-831-0001", "QX07-001", "Welding M/C"),
        _row("ZZ-832-0001", "QX07-002", "Welding M/C"),
    ])
    check("V2 duplicate code: unknown phrase -> HoiLai tram_khong_thay",
          e is not None and e.ly_do == "tram_khong_thay", e.ly_do if e else "no exception")
    if e is not None:
        txt = _texts(e)["vi"]
        lines = [ln for ln in txt.splitlines() if ln.startswith("• ")]
        check("V2 duplicate code: one station line", len(lines) == 1, txt)
        check("V2 duplicate code: a duplicated code is counted once",
              "• Welding M/C — 2: ZZ-831-0001, ZZ-832-0001" in txt, txt)


# --- end to end through POST /analyze (fake selector ticket, real plan path) -----

def _case_mes_error():
    # V2 rule 1: catalogue error -> one source-error line, then the old
    # station list, never instead of it.
    _DM_HOLDER["dm"] = list(_DM)
    _set_mes(error_types={"work_station", "equipment_id", "line", "process"})
    orig = _patch_unit(_no_kg, _tim_empty)
    try:
        try:
            asyncio.run(dss.giai_may(QUESTION, "FAC01", [PHRASE]))
            check("MES loi: unknown station phrase -> HoiLai", False, "no exception")
        except dss.HoiLai as e:
            check("MES loi: _MesUnreachableHoiLai", isinstance(e, dss._MesUnreachableHoiLai),
                  type(e).__name__)
            check("MES loi: dong loi mo dau",
                  e.text("vi").startswith(ktl.cau_loi_mes_unreachable("vi", tt.ten_hien_thi("FAC01"))),
                  e.text("vi"))
            _check_station_list("MES loi", e)
        check("MES loi: 0 MES process reads", _MES["cong_doan"] == 0, _MES)
    finally:
        _unpatch_unit(orig)
        _set_mes()


def _case_mes_found():
    # V2 rule 3: a machine hit on the live catalogue is picked directly.
    _DM_HOLDER["dm"] = list(_DM)
    _set_mes({("equipment_id", "EQ99"): "Machine 99"})
    orig = _patch_unit(_no_kg, _tim_empty)
    try:
        got = asyncio.run(dss.giai_may("EQ99", "FAC01", ["EQ99"]))
        check("MES tim thay: EQ99 -> may duoc chon, khong hoi lai",
              got.get("ma") == "EQ99" and got.get("process_id") == 77, got)
    finally:
        _unpatch_unit(orig)
        _set_mes()


def _case_e2e():
    import copy as _copy  # noqa: F401  (ask() deep-copies saved context itself)
    from datetime import datetime as _dt, timedelta as _td, timezone as _tz

    HERE = os.path.dirname(os.path.abspath(__file__))
    SRC = open(os.path.join(HERE, "test_dinh_tuyen_chung.py"), encoding="utf-8").read()
    CUT = SRC.index("logging.disable(logging.NOTSET)")
    NS = {"__name__": "dtc", "__file__": os.path.join(HERE, "test_dinh_tuyen_chung.py")}
    sys.stdout.flush()  # the dtc head replaces sys.stdout: flush unit prints first
    exec(compile(SRC[:CUT], "test_dinh_tuyen_chung(head)", "exec"), NS)  # noqa: S102
    import _fake_selector as fs  # noqa: E402
    install, restore, ask = NS["install"], NS["restore"], NS["ask"]
    TestClient, appmod = NS["TestClient"], NS["appmod"]
    from app.adapters.oee_service import _Rows, get_oee_service  # noqa: E402
    from app.dw import gio_vn  # noqa: E402

    VN = _tz(_td(hours=7))
    NOW = _dt(2026, 11, 12, 10, 0, tzinfo=VN)

    def ticket():
        tg = {"kieu": "ky_lich", "nguyen_van": "hôm nay", "don_vi": "ngay", "vi_tri": "nay",
              "so_nguyen_van": "", "ngay_nguyen_van": "", "thang_nguyen_van": "",
              "nam_nguyen_van": "", "bat_dau": "", "ket_thuc": "",
              "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "",
              "ca_nguyen_van": "", "tu_nguyen_van": "", "den_nguyen_van": ""}
        return {"loai_cau": "du_lieu", "cong_cu": "dem_serial", "chi_so": [], "y_dinh": "",
                "nha_may": "TMS", "nha_may_nguyen_van": "", "thoi_gian": tg,
                "doi_tuong": [{"loai": "may", "nguyen_van": PHRASE}], "pham_vi": [],
                "chia_theo": [], "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
                "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
                "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
                "tham_chieu": "khong", "thieu": [],
                "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": []}

    fetch_calls = []
    svc = get_oee_service()
    real_now = gio_vn.bay_gio

    async def fetch_spy(factory, path, params, token=None, *a, **k):
        fetch_calls.append((factory, path))
        out = _Rows([])
        out.truncated = 0
        return out

    saved = (svc._fetch_all, dss._cong_doan, tt.nap_danh_muc_may, tt.nha_may_co_quyen,
             dw_reader.kg_index, gio_vn.bay_gio)
    svc._fetch_all, dss._cong_doan = fetch_spy, _cong_doan_spy
    tt.nap_danh_muc_may, tt.nha_may_co_quyen = _nap, _quyen
    dw_reader.kg_index = _no_kg
    gio_vn.bay_gio = lambda now=None: NOW if now is None else real_now(now)
    _DM_HOLDER["dm"] = list(_DM)
    _MES["cong_doan"] = 0
    install()
    ctx = appmod.context_manager
    real_save = ctx.save_message

    async def no_save(**kw):
        return None

    ctx.save_message = no_save
    try:
        fs.install(lambda q: ticket())
        n0 = len(fs.CALLS)
        code, b = ask(TestClient(appmod.app, raise_server_exceptions=False),
                      QUESTION, None, "31c-e2e")
        txt = str(b.get("chat_text") or "")
        check("e2e: 200 via clarify", code == 200 and
              (b.get("intent") or {}).get("intent") == "clarify",
              (code, b.get("intent"), txt[:120]))
        check("e2e: chat_text names the phrase", PHRASE in txt, txt)
        check("e2e: chat_text lists a real station line with its machine count",
              "• Welding M/C — 2: ZZ-701-0001, ZZ-702-0001" in txt, txt)
        check("e2e: chat_text has no V1 machine lines", "• **" not in txt, txt)
        check("e2e: chat_text has no generic which-machine question",
              "cho máy nào" not in txt, txt)
        check("e2e: one selector call", len(fs.CALLS) - n0 == 1, len(fs.CALLS) - n0)
        check("e2e: 0 MES scan fetches", not _mes_data_calls(fetch_calls), fetch_calls)
        check("e2e: at most 1 factory config read", len(_mes_config_calls(fetch_calls)) <= 1, fetch_calls)
        check("e2e: 0 MES process reads", _MES["cong_doan"] == 0, _MES)
    finally:
        ctx.save_message = real_save
        (svc._fetch_all, dss._cong_doan, tt.nap_danh_muc_may, tt.nha_may_co_quyen,
         dw_reader.kg_index, gio_vn.bay_gio) = saved
        restore()


if __name__ == "__main__":
    import logging

    logging.disable(logging.CRITICAL)
    # The fake catalogue answers 'not found' by default, so the old 97
    # checks run against the V2 harness, not the real MES endpoint.
    _orig_mes = _install_mes()
    try:
        _case_kg_off()
        _case_kg_on()
        _case_controls()
        _case_v2_station_lines()
        _case_mes_error()
        _case_mes_found()
        _case_e2e()
    finally:
        _restore_mes(_orig_mes)
    print("%s — %d loi / %d ca" % ("HONG" if _FAILS else "DAT", len(_FAILS), _COUNT[0]))
    print("Passed: %d/%d" % (_COUNT[0] - len(_FAILS), _COUNT[0]))
    if _FAILS:
        sys.exit(1)
