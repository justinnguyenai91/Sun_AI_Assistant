# -*- coding: utf-8 -*-
"""M9 law (GS E796): live MES catalogue fallback for KG-missing nodes (E797, M4).

The warehouse KG is last night's snapshot, so a node it misses gets ONE
shared live-catalogue check (dw_reader.catalog_fallback) with the ticket's
own span before the M9 sentence. The fake sits at
MesCatalogAdapter.lookup_code, so the REAL lookup_catalog_element error
mapping and the REAL catalog_fallback run; only the MES HTTP call is faked
(no real MES, no LLM, no DB). Checks are on sentence KEYS, counts and
fields, never on verbatim text. Fixture codes (WS99 / EQ99 / WS98) are
made up (E54); the KG fixture below holds only line CA01, station WS1
(code "WS1", name "Final") and machine TMS-012-0001 (name "M1").

Cases per path: (a) KG lacks + API has -> the count / answer proceeds;
(b) API lacks -> M9 sentence kg_not_in_catalog, verbatim key; (c) API
error -> source-error sentence cau_loi_mes_unreachable, never "khong co"
and never M9; (d) ticket has no doi_tuong span -> NO catalogue call.
Plus a KG-hit control per path (0 catalogue calls) and unit cases for
the shared helper itself.
"""
import asyncio
import sys
import types
from pathlib import Path

HERE = Path(__file__).resolve()
BACKEND = HERE.parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

try:
    import app.ai.groq_keys as _groq_keys  # noqa: F401  (real file, if present)
except Exception:
    _stub = types.ModuleType("app.ai.groq_keys")
    _stub.GROQ_URL = "http://khong-duoc-dung:1"
    _stub.has_keys = lambda: True

    async def _chat_async(*args, **kwargs):
        raise RuntimeError("khong co key groq trong test")

    def _chat_sync(*args, **kwargs):
        raise RuntimeError("khong co key groq trong test")

    _stub.chat_async = _chat_async
    _stub.chat_sync = _chat_sync
    _stub.soonest_wait = lambda: 0.0
    _stub.status = lambda: {}
    _stub.keys_overview = lambda: []
    sys.modules["app.ai.groq_keys"] = _stub

from app.adapters import danh_muc_service as dms  # noqa: E402
from app.adapters import data_notes  # noqa: E402
from app.adapters import dem_serial_service as dss  # noqa: E402
from app.adapters import dw_reader  # noqa: E402
from app.adapters import mes_catalog  # noqa: E402
from app.adapters import scan_count_service as scs  # noqa: E402
from app.adapters import station_scope as ss  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.planner import thuc_the as tt  # noqa: E402

FAILS = []
COUNT = [0]


def check(name, got, want):
    COUNT[0] += 1
    if got != want:
        FAILS.append("%s: got %r want %r" % (name, got, want))
        print("SAI ", name, "got", repr(got), "want", repr(want))
    else:
        print("DAT ", name)


def check_true(name, cond, extra=""):
    COUNT[0] += 1
    if not cond:
        FAILS.append(name + " " + str(extra))
        print("SAI ", name, extra)
    else:
        print("DAT ", name)


INDEX = {
    "factory": "FAC01", "version": 1,
    "nodes": [
        {"node_type": "line", "node_id": 1, "code": "CA01", "name": "CA01"},
        {"node_type": "work_station", "node_id": 3, "code": "WS1", "name": "Final"},
        {"node_type": "equipment", "node_id": 10, "code": "TMS-012-0001", "name": "M1"},
    ],
    "edges": [
        {"rel": "chua", "src_type": "line", "src_id": 1, "dst_type": "work_station", "dst_id": 3},
        {"rel": "chua", "src_type": "work_station", "src_id": 3, "dst_type": "equipment", "dst_id": 10},
    ],
}


async def _fake_index(factory):
    return INDEX


class _Fake:
    def __init__(self, found=None, error_types=()):
        self.found = dict(found or {})
        self.error_types = set(error_types)
        self.calls = []


def _install(found=None, error_types=()):
    fake = _Fake(found, error_types)
    orig = mes_catalog.MesCatalogAdapter.lookup_code

    async def _lookup(self, factory, code):
        fake.calls.append((self.node_type, str(code)))
        if self.node_type in fake.error_types:
            raise RuntimeError("catalogue: unexpected status 500")
        name = fake.found.get((self.node_type, str(code)))
        return None if name is None else {"code": str(code), "name": name}

    mes_catalog.MesCatalogAdapter.lookup_code = _lookup
    return fake, orig


def _restore(orig):
    mes_catalog.MesCatalogAdapter.lookup_code = orig


def _m9(lg):
    return ktl.cau("kg_not_in_catalog", lg)


def _unreach(lg):
    return ktl.cau_loi_mes_unreachable(lg)


# Pre-E797 dem_serial ask-back for a phrase the catalogues miss: the
# ds_tram_khong_thay sentence with the station lines of the hand-written
# _DM fixture below (Welding 2, Foam wash 1, unnamed QX02-040 1). V2
# rule 1 keeps this output after the M9 sentence / source-error line.
_SERIAL_LINES = ("\u2022 Welding M/C \u2014 2: ZZ-701-0001, ZZ-702-0001\n"
                 "\u2022 Foam wash M/C \u2014 1: ZZ-703-0001\n"
                 "\u2022 QX02-040 \u2014 1: ZZ-704-0001")


def _old_serial(lg, phrase):
    return ktl.cau("ds_tram_khong_thay", lg, cum=phrase,
                   nha_may=tt.ten_hien_thi("FAC01"), ten=_SERIAL_LINES)


# ---------------------------------------------------------------- helper
async def test_helper():
    fake, orig = _install({("work_station", "WS99"): "Station 99"})
    try:
        res = await dw_reader.catalog_fallback("FAC01", "WS99", "work_station")
        check("helper found", (res.get("found"), res.get("node_type"), res.get("name")),
              (True, "work_station", "Station 99"))
        check("helper found calls", fake.calls, [("work_station", "WS99")])
    finally:
        _restore(orig)
    fake, orig = _install({})
    try:
        res = await dw_reader.catalog_fallback("FAC01", "WS98")
        check("helper absent", (res.get("found"), res.get("available")), (False, True))
        check("helper absent tries all types", fake.calls,
              [("work_station", "WS98"), ("equipment_id", "WS98"), ("line", "WS98"), ("process", "WS98")])
    finally:
        _restore(orig)
    fake, orig = _install({}, error_types={"work_station"})
    try:
        res = await dw_reader.catalog_fallback("FAC01", "WS99", "work_station")
        check("helper error", (res.get("found"), res.get("available"), res.get("reason")),
              (False, False, "RuntimeError"))
    finally:
        _restore(orig)
    fake, orig = _install({("equipment_id", "EQ99"): "Machine 99"})
    try:
        res = await dw_reader.catalog_fallback("FAC01", "EQ99", ("work_station", "equipment_id"))
        check("helper order", (res.get("found"), res.get("node_type")), (True, "equipment_id"))
        check("helper order calls", fake.calls, [("work_station", "EQ99"), ("equipment_id", "EQ99")])
    finally:
        _restore(orig)
    fake, orig = _install({})
    try:
        res = await dw_reader.catalog_fallback("FAC01", "", "work_station")
        check("helper empty code", (res.get("found"), res.get("available"), res.get("reason")),
              (False, False, "empty_code"))
        check("helper empty code calls", fake.calls, [])
        res = await dw_reader.catalog_fallback("FAC01", "WS99", "model")
        check("helper no endpoint", (res.get("found"), res.get("available")), (False, False))
        check("helper no endpoint calls", fake.calls, [])
    finally:
        _restore(orig)


# -------------------------------------------------------------- scan_count
SCAN = {}


async def _fake_scan_all(factory, codes, a, b):
    SCAN["stations"] = list(codes)
    return {"serials": 50, "unlabeled": 0, "manual_rows": 0, "manual_qty": 0,
            "dropped_rows": 0, "cutoff": b, "snapshot": "x"}


async def _fake_raw(factory, ids, a, b):
    SCAN["equipment"] = list(ids)
    return {"serials": 20, "unlabeled": 0, "manual_rows": 0, "manual_qty": 0,
            "dropped_rows": 0, "cutoff": b, "snapshot": "x"}


def _scan_plan(phrase=None, locale="vi", loai="tram", args=None):
    khung = {"thoi_gian": {"from": "2026-10-01", "to": "2026-10-01"}}
    if phrase is not None:
        khung["doi_tuong"] = [{"nguyen_van": phrase, "loai": loai}]
    return {"filters": {"factoryCode": "FAC01"}, "args": args or {},
            "khung": khung, "locale": locale}


async def test_scan():
    orig_scan, orig_raw = dw_reader.scan_all_serials, dw_reader.raw_serials
    dw_reader.scan_all_serials, dw_reader.raw_serials = _fake_scan_all, _fake_raw
    try:
        fake, orig = _install({("work_station", "WS99"): "Station 99"})
        try:
            SCAN.clear()
            res = await scs.chay(_scan_plan("WS99", "vi"), index_loader=_fake_index)
            row = res["rows"][0]
            check("scan (a) vi station code", row.get("node", {}).get("code"), "WS99")
            check("scan (a) vi serials", (row.get("source1") or {}).get("serials"), 50)
            check("scan (a) vi dw stations", SCAN.get("stations"), ["WS99"])
            check("scan (a) vi catalogue calls", fake.calls, [("work_station", "WS99")])
            SCAN.clear()
            res = await scs.chay(_scan_plan("WS99", "en"), index_loader=_fake_index)
            check("scan (a) en station code", res["rows"][0].get("node", {}).get("code"), "WS99")
            check("scan (a) en serials", (res["rows"][0].get("source1") or {}).get("serials"), 50)
        finally:
            _restore(orig)
        fake, orig = _install({("work_station", "WS99"): "Station 99"})
        try:
            SCAN.clear()
            res = await scs.chay(_scan_plan("WS99", "vi", args={"node_code": "WS99"}),
                                 index_loader=_fake_index)
            check("scan (a) code-arg station code", res["rows"][0].get("node", {}).get("code"), "WS99")
            check("scan (a) code-arg calls", fake.calls, [("work_station", "WS99")])
        finally:
            _restore(orig)
        for lg in ("vi", "en", "ko"):
            fake, orig = _install({})
            try:
                try:
                    await scs.chay(_scan_plan("WS98", lg), index_loader=_fake_index)
                    check_true("scan (b) %s raises" % lg, False)
                except scs.ScanClarify as e:
                    check("scan (b) %s text" % lg, e.text(lg), _m9(lg))
                    check("scan (b) %s calls" % lg, fake.calls, [("work_station", "WS98")])
            finally:
                _restore(orig)
        for lg in ("vi", "en", "ko"):
            fake, orig = _install({}, error_types={"work_station"})
            try:
                try:
                    await scs.chay(_scan_plan("WS99", lg), index_loader=_fake_index)
                    check_true("scan (c) %s raises" % lg, False)
                except scs.ScanClarify as e:
                    # V2 rule 1: one source-error line, then the old M9 output.
                    check("scan (c) %s text" % lg, e.text(lg), _unreach(lg) + "\n" + _m9(lg))
                    check_true("scan (c) %s keeps old M9" % lg, _m9(lg) in e.text(lg))
                    check_true("scan (c) %s not M9 alone" % lg, e.text(lg) != _m9(lg))
            finally:
                _restore(orig)
        fake, orig = _install({("work_station", "WS99"): "Station 99"})
        try:
            try:
                await scs.chay(_scan_plan(None, "vi"), index_loader=_fake_index)
                check_true("scan (d) raises", False)
            except scs.ScanClarify as e:
                check("scan (d) text", e.text("vi"), _m9("vi"))
            check("scan (d) calls", fake.calls, [])
        finally:
            _restore(orig)
        fake, orig = _install({("work_station", "WS99"): "Station 99"})
        try:
            SCAN.clear()
            res = await scs.chay(_scan_plan("Final", "vi"), index_loader=_fake_index)
            # The KG hit counts the station WS1 (the row node is its line
            # parent CA01, pre-existing render behaviour, not the count).
            check("scan kg-hit dw stations", SCAN.get("stations"), ["WS1"])
            check("scan kg-hit serials", (res["rows"][0].get("source1") or {}).get("serials"), 50)
            check("scan kg-hit calls", fake.calls, [])
        finally:
            _restore(orig)
        # V2 rule 2: an equipment hit is in the MES catalogue (code, name,
        # machine type), so it is never called missing; with no DW station
        # code to count from it asks back for the station / line instead.
        _eq_found = {
            "vi": "M\u00e1y EQ99 (Machine 99) c\u00f3 trong danh m\u1ee5c MES, nh\u01b0ng m\u00ecnh ch\u01b0a c\u00f3 s\u1ed1 qu\u00e9t theo tr\u1ea1m cho m\u00e1y n\u00e0y. B\u1ea1n cho m\u00ecnh bi\u1ebft tr\u1ea1m ho\u1eb7c line c\u1ee7a m\u00e1y nh\u00e9.",
            "en": "Machine EQ99 (Machine 99) is in the MES catalogue, but I have no per-station scan count for this machine. Please tell me its station or line.",
            "ko": "\uc124\ube44 EQ99 (Machine 99)\uc740(\ub294) MES \ubaa9\ub85d\uc5d0 \uc788\uc2b5\ub2c8\ub2e4. \uc774 \uc124\ube44\uc5d0 \ub300\ud55c \uc2a4\ud14c\uc774\uc158\ubcc4 \uc2a4\uce94 \uc218\ub294 \uc544\uc9c1 \uc5c6\uc2b5\ub2c8\ub2e4. \uc2a4\ud14c\uc774\uc158 \ub610\ub294 \ub77c\uc778\uc744 \uc54c\ub824 \uc8fc\uc138\uc694.",
        }
        for lg in ("vi", "en", "ko"):
            fake, orig = _install({("equipment_id", "EQ99"): "Machine 99"})
            try:
                try:
                    await scs.chay(_scan_plan("EQ99", lg, loai="may"), index_loader=_fake_index)
                    check_true("scan eq-found %s raises" % lg, False)
                except scs.ScanClarify as e:
                    check("scan eq-found %s reason" % lg, e.reason, "node_no_station_count")
                    check("scan eq-found %s text" % lg, e.text(lg), _eq_found[lg])
                    check_true("scan eq-found %s names code and name" % lg,
                               "EQ99" in e.text(lg) and "Machine 99" in e.text(lg))
                    check_true("scan eq-found %s not M9" % lg, e.text(lg) != _m9(lg))
                check("scan eq-found %s calls" % lg, fake.calls, [("equipment_id", "EQ99")])
            finally:
                _restore(orig)
    finally:
        dw_reader.scan_all_serials, dw_reader.raw_serials = orig_scan, orig_raw


# ---------------------------------------------------------------- danh_muc
def _dm_plan(phrase=None, locale="vi", args=None):
    plan = {"filters": {"factoryCode": "FAC01"}, "args": args or {}, "locale": locale}
    if phrase is not None:
        plan["khung"] = {"doi_tuong": [{"nguyen_van": phrase, "loai": "tram"}]}
    return plan


async def test_danh_muc():
    fake, orig = _install({("work_station", "WS99"): "Station 99"})
    try:
        res = await dms.chay(_dm_plan("WS99", "vi"), index_loader=_fake_index)
        check("dm (a) vi row code", [r.get("code") for r in res["rows"]], ["WS99"])
        check_true("dm (a) vi text names code", "WS99" in res["chat_text"], res["chat_text"])
        check("dm (a) vi calls", fake.calls, [("work_station", "WS99")])
    finally:
        _restore(orig)
    fake, orig = _install({("work_station", "WS99"): "Station 99"})
    try:
        res = await dms.chay(_dm_plan("WS99", "vi", args={"node_code": "WS99"}),
                             index_loader=_fake_index)
        check("dm (a) code-arg row code", [r.get("code") for r in res["rows"]], ["WS99"])
        check("dm (a) code-arg calls", fake.calls, [("work_station", "WS99")])
    finally:
        _restore(orig)
    for lg in ("vi", "en", "ko"):
        fake, orig = _install({})
        try:
            try:
                await dms.chay(_dm_plan("WS98", lg), index_loader=_fake_index)
                check_true("dm (b) %s raises" % lg, False)
            except dms.DmClarify as e:
                check("dm (b) %s text" % lg, e.text(lg), _m9(lg))
                check("dm (b) %s calls" % lg, len(fake.calls), 4)
        finally:
            _restore(orig)
    for lg in ("vi", "en", "ko"):
        fake, orig = _install({}, error_types={"work_station", "equipment_id", "line", "process"})
        try:
            try:
                await dms.chay(_dm_plan("WS99", lg), index_loader=_fake_index)
                check_true("dm (c) %s raises" % lg, False)
            except dms.DmClarify as e:
                # V2 rule 1: one source-error line, then the old M9 output.
                check("dm (c) %s text" % lg, e.text(lg), _unreach(lg) + "\n" + _m9(lg))
                check_true("dm (c) %s keeps old M9" % lg, _m9(lg) in e.text(lg))
                check_true("dm (c) %s not M9 alone" % lg, e.text(lg) != _m9(lg))
        finally:
            _restore(orig)
    fake, orig = _install({("work_station", "WS99"): "Station 99"})
    try:
        try:
            await dms.chay(_dm_plan(None, "vi"), index_loader=_fake_index)
            check_true("dm (d) raises", False)
        except dms.DmClarify as e:
            check("dm (d) reason", e.reason, "missing_object")
        check("dm (d) calls", fake.calls, [])
    finally:
        _restore(orig)
    fake, orig = _install({("work_station", "WS99"): "Station 99"})
    try:
        res = await dms.chay(_dm_plan("Final", "vi"), index_loader=_fake_index)
        check("dm kg-hit row code", [r.get("code") for r in res["rows"]], ["WS1"])
        check("dm kg-hit calls", fake.calls, [])
    finally:
        _restore(orig)


# ------------------------------------------------------------- station_scope
def _scope_plan(args=None, locale="vi"):
    return {"filters": {"factoryCode": "FAC01"}, "args": args or {}, "locale": locale}


async def test_scope():
    fake, orig = _install({("work_station", "WS99"): "Station 99"})
    try:
        scope = await ss.resolve_for_plan(_scope_plan({"node_code": "WS99"}, "vi"),
                                          index_loader=_fake_index)
        check("scope (a) vi kind", scope.get("kind"), "scope")
        check("scope (a) vi station codes", scope.get("station_codes"), ["WS99"])
        check("scope (a) vi calls", fake.calls, [("work_station", "WS99")])
    finally:
        _restore(orig)
    fake, orig = _install({("equipment_id", "EQ99"): "Machine 99"})
    try:
        scope = await ss.resolve_for_plan(_scope_plan({"node_code": "EQ99"}, "vi"),
                                          index_loader=_fake_index)
        check("scope (a) eq kind", scope.get("kind"), "scope")
        check("scope (a) eq equipment codes", scope.get("equipment_codes"), ["EQ99"])
        check("scope (a) eq calls", fake.calls, [("work_station", "EQ99"), ("equipment_id", "EQ99")])
    finally:
        _restore(orig)
    for lg in ("vi", "en", "ko"):
        fake, orig = _install({})
        try:
            scope = await ss.resolve_for_plan(_scope_plan({"node_code": "WS98"}, lg),
                                              index_loader=_fake_index)
            check("scope (b) %s kind" % lg, scope.get("kind"), "clarify")
            check("scope (b) %s reason" % lg, scope.get("reason"), "not_found")
            check("scope (b) %s text" % lg, scope.get("text"), _m9(lg))
            data_notes.begin()
            ss.note_clarify(scope)
            check_true("scope (b) %s note is M9" % lg,
                       _m9("vi") in str(data_notes.snapshot()))
        finally:
            _restore(orig)
    for lg in ("vi", "en", "ko"):
        fake, orig = _install({}, error_types={"work_station", "equipment_id"})
        try:
            scope = await ss.resolve_for_plan(_scope_plan({"node_code": "WS99"}, lg),
                                              index_loader=_fake_index)
            check("scope (c) %s kind" % lg, scope.get("kind"), "clarify")
            check("scope (c) %s reason" % lg, scope.get("reason"), "mes_unreachable")
            # V2 rule 1: one source-error line, then the old M9 output.
            check("scope (c) %s text" % lg, scope.get("text"), _unreach(lg) + "\n" + _m9(lg))
            check_true("scope (c) %s keeps old M9" % lg, _m9(lg) in scope.get("text"))
            check_true("scope (c) %s not M9 alone" % lg, scope.get("text") != _m9(lg))
            data_notes.begin()
            ss.note_clarify(scope)
            check_true("scope (c) %s note is source error" % lg,
                       _unreach("vi") in str(data_notes.snapshot()))
            check_true("scope (c) %s note keeps old M9" % lg,
                       _m9("vi") in str(data_notes.snapshot()))
        finally:
            _restore(orig)
    fake, orig = _install({("work_station", "WS99"): "Station 99"})
    try:
        scope = await ss.resolve_for_plan(_scope_plan({}, "vi"), index_loader=_fake_index)
        check("scope (d) no span", scope, None)
        check("scope (d) calls", fake.calls, [])
    finally:
        _restore(orig)
    fake, orig = _install({("work_station", "WS99"): "Station 99"})
    try:
        scope = await ss.resolve_for_plan(_scope_plan({"node_code": "WS1"}, "vi"),
                                          index_loader=_fake_index)
        check("scope kg-hit kind", scope.get("kind"), "scope")
        check("scope kg-hit station codes", scope.get("station_codes"), ["WS1"])
        check("scope kg-hit calls", fake.calls, [])
    finally:
        _restore(orig)


# -------------------------------------------------------------- dem_serial
def _dm_row(code, name, station):
    return {"factory": "FAC01", "equipment_code": code, "equipment_name": name,
            "equipment_class_name": "Cleaner", "line_id": 1, "state": "RUNNING",
            "workstation_name": station}


_DM = [
    _dm_row("ZZ-701-0001", "QX02-010", "Welding M/C"),
    _dm_row("ZZ-702-0001", "QX02-020", "Welding M/C"),
    _dm_row("ZZ-703-0001", "QX02-030", "Foam wash M/C"),
    _dm_row("ZZ-704-0001", "QX02-040", None),
]
_DM_ONE = [_dm_row("ZZ-701-0001", "QX02-010", "Welding M/C")]
_DM_HOLDER = {"dm": list(_DM)}
_MES = {"cong_doan": 0}


async def _nap(fac):
    return list(_DM_HOLDER["dm"])


async def _quyen(fac_api):
    return []


def _tim_empty(text, fac, dm, nha_may_co_quyen=None):
    return {"chon": None, "mo_ho": [], "nhieu": [], "khong_thay": False, "goi_y_nha_may": []}


async def _cong_doan_spy(fac, ma):
    _MES["cong_doan"] += 1
    return {"process_id": 77, "so_may": 1}


def _patch_serial():
    orig = (dw_reader.kg_index, tt.nap_danh_muc_may, tt.tim_may, tt.nha_may_co_quyen, dss._cong_doan)
    dw_reader.kg_index, tt.nap_danh_muc_may, tt.tim_may, tt.nha_may_co_quyen, dss._cong_doan = (
        _fake_index, _nap, _tim_empty, _quyen, _cong_doan_spy)
    return orig


def _unpatch_serial(orig):
    (dw_reader.kg_index, tt.nap_danh_muc_may, tt.tim_may, tt.nha_may_co_quyen,
     dss._cong_doan) = orig


async def test_serial():
    fake, orig = _install({("equipment_id", "EQ99"): "Machine 99"})
    porig = _patch_serial()
    try:
        _DM_HOLDER["dm"] = list(_DM)
        _MES["cong_doan"] = 0
        res = await dss.giai_may("hom nay co bao nhieu serial", "FAC01", ["EQ99"])
        check("serial (a) eq code", res.get("ma"), "EQ99")
        check("serial (a) eq name", res.get("ten"), "Machine 99")
        check("serial (a) eq process", res.get("process_id"), 77)
        check("serial (a) eq cong_doan calls", _MES["cong_doan"], 1)
        check("serial (a) eq catalogue calls", fake.calls,
              [("work_station", "EQ99"), ("equipment_id", "EQ99")])
    finally:
        _restore(orig)
        _unpatch_serial(porig)
    fake, orig = _install({("work_station", "WS99"): "Welding M/C"})
    porig = _patch_serial()
    try:
        _DM_HOLDER["dm"] = list(_DM_ONE)
        _MES["cong_doan"] = 0
        res = await dss.giai_may("hom nay co bao nhieu serial", "FAC01", ["WS99"])
        check("serial (a) ws first machine", res.get("ma"), "ZZ-701-0001")
        check("serial (a) ws process", res.get("process_id"), 77)
        check("serial (a) ws calls", fake.calls, [("work_station", "WS99")])
    finally:
        _restore(orig)
        _unpatch_serial(porig)
    for lg in ("vi", "en", "ko"):
        fake, orig = _install({})
        porig = _patch_serial()
        try:
            _DM_HOLDER["dm"] = list(_DM)
            try:
                await dss.giai_may("hom nay co bao nhieu serial", "FAC01", ["EQ98"])
                check_true("serial (b) %s raises" % lg, False)
            except dss.HoiLai as e:
                check_true("serial (b) %s is M9" % lg, isinstance(e, dss._M9HoiLai), type(e).__name__)
                check("serial (b) %s missing" % lg, e.missing, "may")
                # V2 rule 1 case (1): the M9 sentence verbatim, then the
                # old E201 station list, on every language.
                check("serial (b) %s text" % lg, e.text(lg), _m9(lg) + "\n" + _old_serial(lg, "EQ98"))
                check_true("serial (b) %s keeps station list" % lg,
                           "Welding M/C" in e.text(lg) and "Foam wash M/C" in e.text(lg)
                           and "QX02-040" in e.text(lg))
        finally:
            _restore(orig)
            _unpatch_serial(porig)
    for lg in ("vi", "en", "ko"):
        fake, orig = _install({}, error_types={"work_station", "equipment_id"})
        porig = _patch_serial()
        try:
            _DM_HOLDER["dm"] = list(_DM)
            try:
                await dss.giai_may("hom nay co bao nhieu serial", "FAC01", ["EQ99"])
                check_true("serial (c) %s raises" % lg, False)
            except dss.HoiLai as e:
                check_true("serial (c) %s is source error" % lg,
                           isinstance(e, dss._MesUnreachableHoiLai), type(e).__name__)
                # V2 rule 1: one source-error line, then the old E201 list.
                check("serial (c) %s text" % lg, e.text(lg),
                      ktl.cau_loi_mes_unreachable(lg, tt.ten_hien_thi("FAC01"))
                      + "\n" + _old_serial(lg, "EQ99"))
                check_true("serial (c) %s keeps station list" % lg,
                           "Welding M/C" in e.text(lg) and "Foam wash M/C" in e.text(lg))
                check_true("serial (c) %s not M9" % lg, e.text(lg) != _m9(lg))
        finally:
            _restore(orig)
            _unpatch_serial(porig)
    fake, orig = _install({("equipment_id", "EQ99"): "Machine 99"})
    porig = _patch_serial()
    try:
        try:
            await dss.giai_may("hom nay co bao nhieu serial", "FAC01", None)
            check_true("serial (d) raises", False)
        except dss.HoiLai as e:
            check("serial (d) reason", e.ly_do, "hoi_may")
        check("serial (d) calls", fake.calls, [])
    finally:
        _restore(orig)
        _unpatch_serial(porig)
    fake, orig = _install({("equipment_id", "EQ99"): "Machine 99"})
    porig = _patch_serial()
    try:
        _DM_HOLDER["dm"] = list(_DM)
        _MES["cong_doan"] = 0
        res = await dss.giai_may("hom nay co bao nhieu serial", "FAC01", ["M1"])
        check("serial kg-hit code", res.get("ma"), "TMS-012-0001")
        check("serial kg-hit calls", fake.calls, [])
    finally:
        _restore(orig)
        _unpatch_serial(porig)


async def main():
    await test_helper()
    await test_scan()
    await test_danh_muc()
    await test_scope()
    await test_serial()
    if FAILS:
        print("HONG — %d loi / %d ca" % (len(FAILS), COUNT[0]))
        for f in FAILS:
            print("SAI ", f)
        sys.exit(1)
    print("DAT — 0 loi / %d ca" % COUNT[0])


if __name__ == "__main__":
    asyncio.run(main())
