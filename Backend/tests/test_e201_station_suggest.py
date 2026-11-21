# -*- coding: utf-8 -*-
"""KHOAN-E201-4-GOI-Y-TRAM-V1 (GS E201 + E208): a named phrase that neither
the KG resolver nor the machine matcher resolves is resolved against the
catalogue STATIONS (dem_serial_service station block):

- (A) the phrase's type names are stripped by the ontology type names
  (ticket_adapter._dm_parent_name, the E138-R3-V5 rule) — 'tram leadwire'
  behaves like 'leadwire';
- (B) word match (casefold, no diacritics, every phrase word present in
  the station name): >= 2 stations -> ask between those stations only
  (one line per station); exactly 1 -> that station's first machine runs
  the existing single-machine flow;
- (C) 0 stations -> the not-found list is ordered by difflib similarity
  to the phrase, ties by name, still at most 10 lines + a more-stations
  line;
- a machine-name phrase ('plasma cutter') keeps the existing machine
  behaviour (nhieu_may) — the station logic never preempts it;
- a phrase similar to nothing still gets the list and guesses nothing.

Fixture names/codes are made up (E54). Run (from Backend):
python tests/test_e201_station_suggest.py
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
    _row("ZZ-101-0001", "QX10-010", "Leadwire Assy 10106"),
    _row("ZZ-102-0001", "QX10-020", "Leadwire Assy 10109"),
    _row("ZZ-103-0001", "QX10-030", "Leadwire Assy 10112"),
    _row("ZZ-104-0001", "QX10-040", "30.6 Assemble Leadwire"),
    _row("ZZ-105-0001", "QX10-050", "Alpha Press"),
    _row("ZZ-106-0001", "QX10-060", "Beta Cure"),
    _row("ZZ-107-0001", "QX10-070", "Gamma Wash"),
    _row("ZZ-108-0001", "QX10-080", "Delta Pack"),
    _row("ZZ-109-0001", "QX10-090", "Echo Test"),
    _row("ZZ-110-0001", "QX10-100", "Foam wash M/C"),
    _row("ZZ-111-0001", "QX10-110", "Welding M/C"),
    _row("ZZ-112-0001", "QX10-120", "Zulu Final"),
    _row("ZZ-113-0001", "Plasma Cutter", "Plasma Cut"),
    _row("ZZ-114-0001", "Plasma Cutter", "Plasma Cut"),
]

_LEADWIRE_LINES = {
    "• 30.6 Assemble Leadwire — 1: ZZ-104-0001",
    "• Leadwire Assy 10106 — 1: ZZ-101-0001",
    "• Leadwire Assy 10109 — 1: ZZ-102-0001",
    "• Leadwire Assy 10112 — 1: ZZ-103-0001",
}

_MES = {"cong_doan": 0}


async def _no_kg(fac):
    raise RuntimeError("kg off in this test")


async def _nap(fac):
    return list(_DM)


async def _quyen(fac_api):
    return []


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


def _ask(phrase):
    """giai_may with the phrase as its own frame object phrase.
    Returns (result_dict | None, HoiLai | KhongThay | None)."""
    try:
        return asyncio.run(dss.giai_may(phrase, "FAC01", [phrase])), None
    except (dss.HoiLai, dss.KhongThay) as e:
        return None, e


def _lines(e, lang="vi"):
    return [ln for ln in e.text(lang).splitlines() if ln.startswith("• ")]


def _case_strip():
    strip = getattr(dss, "_strip_type_names", None)
    check("strip: the type-name strip helper exists", strip is not None)
    if strip is not None:
        check("strip: 'tram leadwire' -> 'leadwire'", strip("tram leadwire") == "leadwire",
              strip("tram leadwire"))
        check("strip: 'station leadwire' -> 'leadwire'", strip("station leadwire") == "leadwire",
              strip("station leadwire"))
        check("strip: accented type name drops, the rest keeps its spelling",
              strip("trạm hàn leadwire") == "hàn leadwire", strip("trạm hàn leadwire"))
        check("strip: a bare name is unchanged", strip("leadwire") == "leadwire", strip("leadwire"))
        check("strip: a phrase that is only a type name becomes empty",
              strip("tram") == "", strip("tram"))
    for lang in ("vi", "en", "ko"):
        try:
            txt = ktl.cau("ds_multiple_stations", lang, ten="X")
        except Exception:  # noqa: BLE001 - key missing on the root tree
            txt = ""
        check("frame key ds_multiple_stations renders in %s" % lang, "X" in txt, txt)


def _case_leadwire():
    _MES["cong_doan"] = 0
    _r, e = _ask("leadwire")
    check("'leadwire' -> HoiLai multiple_stations", e is not None and isinstance(e, dss.HoiLai)
          and e.ly_do == "multiple_stations", getattr(e, "ly_do", None))
    if e is None:
        return
    check("'leadwire' ask-back reports the missing machine slot", e.missing == "may", e.missing)
    for lang in ("vi", "en", "ko"):
        check("'leadwire' %s asks between exactly the 4 Leadwire stations" % lang,
              set(_lines(e, lang)) == _LEADWIRE_LINES, _lines(e, lang))
    check("'leadwire': 0 MES process reads", _MES["cong_doan"] == 0, _MES)


def _case_leadwir():
    _MES["cong_doan"] = 0
    _r, e = _ask("leadwir")
    check("'leadwir' (typo) -> HoiLai tram_khong_thay, no station picked",
          e is not None and isinstance(e, dss.HoiLai) and e.ly_do == "tram_khong_thay",
          getattr(e, "ly_do", None))
    if e is None:
        return
    lines = _lines(e)
    check("'leadwir': the 4 Leadwire stations head the suggestions",
          set(lines[:4]) == _LEADWIRE_LINES, lines)
    check("'leadwir': list still capped at 10 lines", len(lines) == 10, lines)
    check("'leadwir': vi overflow line counts the 3 remaining stations",
          "Còn 3 trạm khác." in e.text("vi"), e.text("vi"))
    check("'leadwir': 0 MES process reads", _MES["cong_doan"] == 0, _MES)


def _case_tram_han_leadwire():
    # The real GS E208 phrase: the type name drops, then the Leadwire
    # stations head the suggestions (no station holds every word).
    _r, e = _ask("tram han leadwire")
    check("'tram han leadwire' -> an ask-back, nothing picked",
          e is not None and isinstance(e, dss.HoiLai)
          and e.ly_do in ("multiple_stations", "tram_khong_thay"), getattr(e, "ly_do", None))
    if e is None:
        return
    check("'tram han leadwire': the 4 Leadwire stations come first",
          set(_lines(e)[:4]) == _LEADWIRE_LINES, _lines(e))


def _case_tram_leadwire():
    for phrase in ("tram leadwire", "trạm leadwire"):
        _r, e = _ask(phrase)
        check("%r (type name stripped) -> HoiLai multiple_stations" % phrase,
              e is not None and isinstance(e, dss.HoiLai) and e.ly_do == "multiple_stations",
              getattr(e, "ly_do", None))
        if e is not None:
            check("%r asks between exactly the 4 Leadwire stations" % phrase,
                  set(_lines(e)) == _LEADWIRE_LINES, _lines(e))


def _case_one_station():
    _MES["cong_doan"] = 0
    r, e = _ask("zulu final")
    check("'zulu final' -> the single matching station is used, no ask-back",
          e is None and r is not None and r.get("ma") == "ZZ-112-0001"
          and r.get("process_id") == 77, (r, getattr(e, "ly_do", None)))
    check("'zulu final': exactly one MES process read", _MES["cong_doan"] == 1, _MES)


def _case_plasma():
    _MES["cong_doan"] = 0
    _r, e = _ask("plasma cutter")
    check("'plasma cutter' (machine name) -> HoiLai nhieu_may as before",
          e is not None and isinstance(e, dss.HoiLai) and e.ly_do == "nhieu_may",
          getattr(e, "ly_do", None))
    if e is None:
        return
    txt = e.text("vi")
    check("'plasma cutter': both machines listed with their station",
          "• **ZZ-113-0001** — Plasma Cut (Plasma Cutter)" in txt
          and "• **ZZ-114-0001** — Plasma Cut (Plasma Cutter)" in txt, txt)
    check("'plasma cutter': 0 MES process reads", _MES["cong_doan"] == 0, _MES)


def _case_partial_word():
    _r, e = _ask("assy 1010")
    check("'assy 1010' (partial word) -> no word match, suggestions only",
          e is not None and isinstance(e, dss.HoiLai) and e.ly_do == "tram_khong_thay",
          getattr(e, "ly_do", None))
    if e is None:
        return
    check("'assy 1010': a Leadwire Assy station heads the suggestions",
          _lines(e) and "Leadwire Assy" in _lines(e)[0], _lines(e))


def _case_no_similarity():
    _MES["cong_doan"] = 0
    _r, e = _ask("xyzqq nopq")
    check("'xyzqq nopq' -> HoiLai tram_khong_thay, nothing guessed",
          e is not None and isinstance(e, dss.HoiLai) and e.ly_do == "tram_khong_thay",
          getattr(e, "ly_do", None))
    if e is None:
        return
    check("'xyzqq nopq': the station list is still there (10 lines)",
          len(_lines(e)) == 10, _lines(e))
    check("'xyzqq nopq': 0 MES process reads", _MES["cong_doan"] == 0, _MES)


def _case_mes_error():
    # V2 rule 1: catalogue error -> one source-error line, then the old
    # E201 suggestion list (10 lines + overflow), never instead of it.
    _set_mes(error_types={"work_station", "equipment_id", "line", "process"})
    try:
        _MES["cong_doan"] = 0
        _r, e = _ask("leadwir")
        check("'leadwir' + MES loi -> _MesUnreachableHoiLai",
              e is not None and isinstance(e, dss._MesUnreachableHoiLai),
              type(e).__name__ if e else None)
        if e is None:
            return
        check("'leadwir' + MES loi: dong loi mo dau",
              e.text("vi").startswith(ktl.cau_loi_mes_unreachable("vi", tt.ten_hien_thi("FAC01"))),
              e.text("vi"))
        check("'leadwir' + MES loi: 10 dong goi y van con", len(_lines(e)) == 10, _lines(e))
        check("'leadwir' + MES loi: dong tran van con", "C\u00f2n 3 tr\u1ea1m kh\u00e1c." in e.text("vi"), e.text("vi"))
        check("'leadwir' + MES loi: 0 MES process reads", _MES["cong_doan"] == 0, _MES)
    finally:
        _set_mes()


def _case_mes_found():
    # V2 rule 3: a machine hit on the live catalogue is picked directly.
    _set_mes({("equipment_id", "EQ99"): "Machine 99"})
    try:
        _MES["cong_doan"] = 0
        r, e = _ask("EQ99")
        check("'EQ99' tim thay tren MES -> may duoc chon, khong hoi lai",
              e is None and r is not None and r.get("ma") == "EQ99" and r.get("process_id") == 77,
              (r, getattr(e, "ly_do", None)))
    finally:
        _set_mes()


def _case_units():
    orig = (dw_reader.kg_index, tt.nap_danh_muc_may, tt.nha_may_co_quyen, dss._cong_doan)
    dw_reader.kg_index, tt.nap_danh_muc_may, tt.nha_may_co_quyen, dss._cong_doan = (
        _no_kg, _nap, _quyen, _cong_doan_spy)
    try:
        _case_leadwire()
        _case_leadwir()
        _case_tram_han_leadwire()
        _case_tram_leadwire()
        _case_one_station()
        _case_plasma()
        _case_partial_word()
        _case_no_similarity()
        _case_mes_error()
        _case_mes_found()
        _case_strip()
    finally:
        (dw_reader.kg_index, tt.nap_danh_muc_may, tt.nha_may_co_quyen, dss._cong_doan) = orig


# --- end to end through POST /analyze (fake selector ticket, real plan path) -----

_QUESTION = "leadwire hôm nay có bao nhiêu serial"


def _case_e2e():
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
                "doi_tuong": [{"loai": "may", "nguyen_van": "leadwire"}], "pham_vi": [],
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
                      _QUESTION, None, "e201-e2e")
        txt = str(b.get("chat_text") or "")
        lines = {ln for ln in txt.splitlines() if ln.startswith("• ")}
        check("e2e: 200 via clarify", code == 200 and
              (b.get("intent") or {}).get("intent") == "clarify",
              (code, b.get("intent"), txt[:120]))
        check("e2e: chat_text asks between exactly the 4 Leadwire stations",
              lines == _LEADWIRE_LINES, txt)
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
    # The fake catalogue answers 'not found' by default, so the old 41
    # checks run against the V2 harness, not the real MES endpoint.
    _orig_mes = _install_mes()
    try:
        _case_units()
        _case_e2e()
    finally:
        _restore_mes(_orig_mes)
    print("%s — %d loi / %d ca" % ("HONG" if _FAILS else "DAT", len(_FAILS), _COUNT[0]))
    print("Passed: %d/%d" % (_COUNT[0] - len(_FAILS), _COUNT[0]))
    if _FAILS:
        sys.exit(1)
