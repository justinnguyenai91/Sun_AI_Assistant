# -*- coding: utf-8 -*-
"""E937B — dem_serial counts ALL machines of a machine-class group (GS E937B).

V2 (E937B-V2) adds: (f) a LINE node counts DISTINCT serials over the whole
line from ONE line-wide MES fetch, with one detail row per STATION (never
per machine); (g) a PROCESS node counts DISTINCT serials over its machines
like E937, with one detail row per machine; (h) one serial through two
stations of a line counts once in the total and once in each station row;
(i) a station of the line with no scans is still listed, with 0.

V3 (E937B-V3) adds: (j) a process shared by two stations of a line is
placed by the row's workstation (code); (k) the same shared process
with NO workstation on the row is unplaceable (total + unattributed);
(l) workstation by station NAME still matches; (m) a line with no
station in the KG keeps the 1-fetch line path (total only, 0 rows).

V4 (E937B-V4) adds: (n) a row WITH a workstation that names no station
of the line is never placed through its process, even when that process
belongs to exactly one station; (o) a workstation matching TWO stations
(same name) is likewise unplaceable, never guessed through its process;
(p) a line with no station in the KG renders NO unattributed sentence:
the counter still reports every label unattributed (m), but soan_tra_loi
must not ask for ds_line_unattributed when tram_ds is empty — checked by
recording the sentence keys soan_tra_loi requests, which works on this
base where the line keys are absent (CAN-S2), plus a positive control
with stations where the key IS requested.

The line / process total sentences come from the new keys (ds_tl_line /
ds_line_tram_row / ds_line_overlap / ds_line_unattributed, ds_tl_process /
ds_process_overlap, CAN-S2: S2 adds them at merge, GS E946). On this base
those keys are absent, so a chay() call for a line / process / class case
raises KeyError naming the missing key — exactly like the V1 class cases
and test_e937 on this base. The test therefore runs chay() through
_run_text(): when the key is missing it checks the KeyError names the
expected key and the MES call counts, and the numbers themselves are
checked directly through the shared pure counters (D.dem and
D._dem_theo_tram_line) on the same fake rows; when the key exists (after
S2 adds it) the chat-text assertions run as written.

Follow-up of E937: a KG single node that is NOT a station but whose
KG equipment_codes hold >= 2 machines (a machine-class / equipment_class
node — the M1 resolver round returns such a single when the phrase is a
class name) must count DISTINCT serials over every machine of the group,
not just the first one, and must not silently drop the other machines.
The counting reuses the E937 station path (one fetch per distinct
process, DISTINCT union total, one detail row per machine).

The fake KG follows the real TMS shape from the ticket (fake codes, no
real data). The class resolver behaviour is M1-owned and still in
progress on this base (base resolve() only matches station / equipment
names), so the class cases stub kg_station_resolver.resolve to return
the single class node M1's round will produce; equipment_codes and
equipment_of stay the real functions on the fake index. The single
machine and station cases use the real resolver.

Cases (real chay() with stubbed MES/KG, 0 MES / 0 LLM; expectations are
hand-written from the ticket):
(a) class CLS-901, 3 machines, serial S1 through two machines -> total
    DISTINCT 3, 3 detail rows (2, 2, 0), 3 fetches;
(b) class CLS-902, two machines share one code -> 2 fetches (not 3), 2 detail rows,
    total 3, no machine counted twice;
(c) machine node CLS-901-0001 -> old answer, byte for byte (the expected
    text was captured by running this fixture on the base commit);
(d) station STN-501 -> as E937 (2 machines, total 2, 2 detail rows,
    2 fetches) and its giai_may result carries no "nhom" marker;
(e) class CLS-903 with a machine that has no scans -> still listed
    with 0 (the way E937 lists a scan-less station machine).

The class total / overlap sentences come from the class keys
(ds_tl_class / ds_class_overlap, CAN-S2: S2 adds them at merge, GS E946)
and the station ones from the E937 keys; on this base both key sets are
absent, so the chay-level cases record the expected KeyError (naming the
missing key) through _run_text() instead of crashing the file, exactly
like test_e937 does on this base.

Run: python tests/test_e937b_class_multi_machine.py (from Backend).
"""
import asyncio
import io
import os
import sys
import types
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

# groq_keys.py is absent from this tree: stub it in sys.modules first.
_stub = types.ModuleType("app.ai.groq_keys")
_stub.has_keys = lambda: False


async def _stub_chat_async(payload, timeout=None):
    raise RuntimeError("groq_keys stub: no LLM in this test")


def _stub_chat_sync(payload, timeout=None):
    raise RuntimeError("groq_keys stub: no LLM in this test")


_stub.chat_async = _stub_chat_async
_stub.chat_sync = _stub_chat_sync
_stub.soonest_wait = lambda: 0.0
_stub.keys_overview = lambda: {"items": []}
_stub.status = lambda: {"keys": 0}
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat"
_stub.GROQ_MODELS = []
sys.modules.setdefault("app.ai.groq_keys", _stub)

from app.adapters import dem_serial_service as D  # noqa: E402
from app.adapters import dw_reader as _dw  # noqa: E402
from app.adapters.oee_service import _Rows, get_oee_service  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import kg_station_resolver as _kgmod  # noqa: E402
from app.planner import thuc_the, time_expressions  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


VN = timezone(timedelta(hours=7))
NGAY = date(2026, 10, 19)
BAY_GIO = datetime(2026, 10, 19, 21, 0, tzinfo=VN)
CAU_CLASS = "may CLS-901 hom nay co bao nhieu so serial len he thong"
CAU_MAY = "may CLS-901-0001 hom nay co bao nhieu so serial len he thong"
CAU_TRAM = "tram STN-501 hom nay co bao nhieu so serial len he thong"


def _vn_dt(ngay, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(ngay.year, ngay.month, ngay.day, h, m, tzinfo=VN)


def seg(line, ten_ca, tu, den, ngay=NGAY):
    """One calendar segment (VN hours -> aware UTC datetimes, as MES sends)."""
    a = _vn_dt(ngay, tu).astimezone(timezone.utc)
    b = _vn_dt(ngay, den).astimezone(timezone.utc)
    if b <= a:
        b += timedelta(days=1)
    return {"line": line, "ten_ca": ten_ca, "bat_dau": a, "ket_thuc": b}


def lich_entry(ngay, segs):
    """One doan_tu_api-shaped calendar entry for `ngay`."""
    return {"ngay_sx": ngay, "doan": list(segs),
            "dau_ca_ngay_lich": [{"line": s["line"], "ten_ca": s["ten_ca"], "bat_dau": s["bat_dau"]}
                                 for s in segs],
            "ket_ca_ngay_lich": [{"line": s["line"], "ten_ca": s["ten_ca"], "bat_dau": s["bat_dau"],
                                  "ket_thuc": s["ket_thuc"]} for s in segs]}


LICH_2CA = lich_entry(NGAY, [seg("L1", "Ca 1", "06:00", "14:00"),
                            seg("L1", "Ca 2", "14:00", "22:00")])


def row(hhmm, proc, serial=None, line="L1", ngay=NGAY, workstation=None):
    r = {"factoryCode": "FAC01", "process": proc, "serialQty": 1,
         "productionTime": _vn_dt(ngay, hhmm).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
         "actualDate": ngay.isoformat(), "modelCode": "M1", "prodOrderNo": "PO1",
         "lineCode": line}
    if serial is not None:
        r["serialNo"] = serial
    if workstation is not None:
        r["workstation"] = workstation
    return r


PROC = {"CLS-901-0001": 301, "CLS-901-0002": 302, "CLS-901-0003": 303,
        "CLS-902-0001": 311, "CLS-902-0002": 312,
        "CLS-903-0001": 321, "CLS-903-0002": 322,
        "STN-501-0001": 401, "STN-501-0002": 402,
        "PRC-701-0001": 701, "PRC-701-0002": 702, "PRC-701-0003": 703}

def _node(node_type, node_id, code, name):
    return {"node_type": node_type, "node_id": node_id, "code": code, "name": name}


def _kg_index(stations, classes, dup_edges=(), lines=(), processes=()):
    # lines: [(line_code, line_name, [(proc_code, proc_name, station_code,
    #   station_name, [(machine_code, machine_name), ...]), ...])] — the
    # real KG tree line -> process -> workstation -> machine.
    # processes: [(proc_code, proc_name, [(machine_code, machine_name), ...])]
    # — a bare process node whose machines hang straight off it.
    nodes, edges, by_code = [], [], {}
    nid = [0]

    def _next():
        nid[0] += 1
        return nid[0]

    for lcode, lname, lstations in lines:
        lid = _next()
        nodes.append(_node("line", lid, lcode, lname))
        by_code[lcode] = ("line", lid)
        for pcode, pname, scode, sname, machines in lstations:
            pid = _next()
            nodes.append(_node("process", pid, pcode, pname))
            by_code[pcode] = ("process", pid)
            edges.append({"rel": "chua", "src_type": "line", "src_id": lid,
                          "dst_type": "process", "dst_id": pid})
            sid = _next()
            nodes.append(_node("work_station", sid, scode, sname))
            by_code[scode] = ("work_station", sid)
            edges.append({"rel": "chua", "src_type": "process", "src_id": pid,
                          "dst_type": "work_station", "dst_id": sid})
            for mcode, mname in machines:
                mid = _next()
                nodes.append(_node("equipment", mid, mcode, mname))
                by_code[mcode] = ("equipment", mid)
                edges.append({"rel": "chua", "src_type": "work_station", "src_id": sid,
                              "dst_type": "equipment", "dst_id": mid})
    for pcode, pname, machines in processes:
        pid = _next()
        nodes.append(_node("process", pid, pcode, pname))
        by_code[pcode] = ("process", pid)
        for mcode, mname in machines:
            mid = _next()
            nodes.append(_node("equipment", mid, mcode, mname))
            by_code[mcode] = ("equipment", mid)
            edges.append({"rel": "chua", "src_type": "process", "src_id": pid,
                          "dst_type": "equipment", "dst_id": mid})

    for code, name, machines in stations:
        sid = _next()
        nodes.append(_node("work_station", sid, code, name))
        by_code[code] = ("work_station", sid)
        for mcode, mname in machines:
            mid = _next()
            nodes.append(_node("equipment", mid, mcode, mname))
            by_code[mcode] = ("equipment", mid)
            edges.append({"rel": "chua", "src_type": "work_station", "src_id": sid,
                          "dst_type": "equipment", "dst_id": mid})
    for code, name, machines in classes:
        cid = _next()
        nodes.append(_node("equipment_class", cid, code, name))
        by_code[code] = ("equipment_class", cid)
        for mcode, mname in machines:
            mid = _next()
            nodes.append(_node("equipment", mid, mcode, mname))
            by_code[mcode] = ("equipment", mid)
            edges.append({"rel": "chua", "src_type": "equipment_class", "src_id": cid,
                          "dst_type": "equipment", "dst_id": mid})
    for scode, mcode in dup_edges:
        stype, sid = by_code[scode]
        mtype, mid = by_code[mcode]
        edges.append({"rel": "chua", "src_type": stype, "src_id": sid,
                      "dst_type": mtype, "dst_id": mid})
    return {"nodes": nodes, "edges": edges}


def _node_by_code(index, code):
    for n in index["nodes"]:
        if str(n.get("code") or "") == code:
            return n
    raise KeyError(code)


KG = _kg_index(
    [("STN-501", "Fictional station 5", [
        ("STN-501-0001", "STN-501-0001"),
        ("STN-501-0002", "STN-501-0002")])],
    [("CLS-901", "Fictional cleaning class 9", [
        ("CLS-901-0001", "CLS-901-0001"),
        ("CLS-901-0002", "CLS-901-0002"),
        ("CLS-901-0003", "CLS-901-0003")]),
     ("CLS-902", "Fictional cleaning class 8", [
        ("CLS-902-0001", "CLS-902-0001"),
        ("CLS-902-0001", "CLS-902-0001"),
        ("CLS-902-0002", "CLS-902-0002")]),
     ("CLS-903", "Fictional cleaning class 7", [
        ("CLS-903-0001", "CLS-903-0001"),
        ("CLS-903-0002", "CLS-903-0002")])],
    lines=[("LINE-901", "Fictional line 9", [
        ("PROC-501", "Fictional process 501", "STN-901-A", "Fictional station 9A", [
            ("LINE-901-0001", "LINE-901-0001"), ("LINE-901-0002", "LINE-901-0002")]),
        ("PROC-502", "Fictional process 502", "STN-901-B", "Fictional station 9B", [
            ("LINE-901-0003", "LINE-901-0003"), ("LINE-901-0004", "LINE-901-0004")]),
        ("PROC-503", "Fictional process 503", "STN-901-C", "Fictional station 9C", [
            ("LINE-901-0005", "LINE-901-0005"), ("LINE-901-0006", "LINE-901-0006")])]),
        ("LINE-902", "Fictional line 8", [
        ("PROC-504", "Fictional process 504", "STN-902-D", "Fictional station 8D", [
            ("LINE-902-0001", "LINE-902-0001")]),
        ("PROC-505", "Fictional process 505", "STN-902-E", "Fictional station 8E", [
            ("LINE-902-0002", "LINE-902-0002")])])],
    processes=[("PROC-701", "Fictional process 701", [
        ("PRC-701-0001", "PRC-701-0001"),
        ("PRC-701-0002", "PRC-701-0002"),
        ("PRC-701-0003", "PRC-701-0003")])])

# (a) CLS-901: S1 passes through two machines; CLS-901-0003 has no scans.
DATA = {301: [row("07:10", "PROC-301", "S1"), row("09:20", "PROC-301", "S2")],
        302: [row("15:10", "PROC-302", "S1"), row("17:40", "PROC-302", "S3")],
        303: [],
        401: [row("07:10", "PROC-401", "U1")],
        402: [row("08:30", "PROC-402", "U2")]}

# (b) CLS-902: two machines share code CLS-902-0001; it counts once.
DATA_DUP = {311: [row("07:10", "PROC-311", "T1"), row("09:20", "PROC-311", "T2")],
            312: [row("08:30", "PROC-312", "T3")]}

# (e) CLS-903: CLS-903-0002 has a process but no scans.
DATA_E = {321: [row("07:10", "PROC-321", "V1")],
          322: []}

# (f) LINE-901, 6 machines / 3 stations, no overlap: A: S1, S2; B: S3, S4;
# C: no scans. The line-wide fetch also returns one row of the OTHER line
# (LINE-902, X1) — it must not count toward LINE-901.
DATA_LINE_F = [row("07:10", "PROC-501", "S1", line="LINE-901"),
               row("09:20", "PROC-501", "S2", line="LINE-901"),
               row("15:10", "PROC-502", "S3", line="LINE-901"),
               row("17:40", "PROC-502", "S4", line="LINE-901"),
               row("07:10", "PROC-504", "X1", line="LINE-902")]

# (h) LINE-901 with one serial through two stations: S1 in A and in B.
DATA_LINE_H = [row("07:10", "PROC-501", "S1", line="LINE-901"),
               row("09:20", "PROC-501", "S2", line="LINE-901"),
               row("15:10", "PROC-502", "S1", line="LINE-901"),
               row("17:40", "PROC-502", "S3", line="LINE-901")]

# (i) LINE-902: station D has one serial, station E has none.
DATA_LINE_I = [row("07:10", "PROC-504", "Y1", line="LINE-902")]

# (g) PROC-701, 3 machines, S1 through two machines; PRC-701-0003: no scans.
DATA_G = {701: [row("07:10", "PROC-701", "S1"), row("09:20", "PROC-701", "S2")],
          702: [row("15:10", "PROC-702", "S1"), row("17:40", "PROC-702", "S3")],
          703: []}

# V3: LINE-903 has ONE process (PROC-501) shared by two stations A and B
# of the line (the same process code under both stations in the KG), so
# process alone cannot place a scan: only its workstation can.
KG_JK = _kg_index([], [], lines=[("LINE-903", "Fictional line 7", [
    ("PROC-501", "Fictional process 501", "STN-903-A", "Fictional station 7A", [
        ("LINE-903-0001", "LINE-903-0001"), ("LINE-903-0002", "LINE-903-0002")]),
    ("PROC-501", "Fictional process 501", "STN-903-B", "Fictional station 7B", [
        ("LINE-903-0003", "LINE-903-0003"), ("LINE-903-0004", "LINE-903-0004")])])])

# V3: LINE-904 has 2 machines hanging straight off the line node, with no
# workstation descendant at all in the KG.
KG_NOSTATION = {"nodes": [_node("line", 1, "LINE-904", "Fictional line 6"),
                          _node("equipment", 2, "LINE-904-0001", "LINE-904-0001"),
                          _node("equipment", 3, "LINE-904-0002", "LINE-904-0002")],
                "edges": [{"rel": "chua", "src_type": "line", "src_id": 1,
                           "dst_type": "equipment", "dst_id": 2},
                          {"rel": "chua", "src_type": "line", "src_id": 1,
                           "dst_type": "equipment", "dst_id": 3}]}

# (j) LINE-903, shared PROC-501, rows carry workstation = station CODE.
DATA_LINE_J = [row("07:10", "PROC-501", "S1", line="LINE-903", workstation="STN-903-A"),
               row("09:20", "PROC-501", "S2", line="LINE-903", workstation="STN-903-A"),
               row("15:10", "PROC-501", "S3", line="LINE-903", workstation="STN-903-B")]

# (k) LINE-903, shared PROC-501, rows carry NO workstation: unplaceable.
DATA_LINE_K = [row("07:10", "PROC-501", "S1", line="LINE-903"),
               row("09:20", "PROC-501", "S2", line="LINE-903")]

# (l) LINE-903, shared PROC-501, rows carry workstation = station NAME.
DATA_LINE_L = [row("07:10", "PROC-501", "S1", line="LINE-903", workstation="Fictional station 7A"),
               row("09:20", "PROC-501", "S2", line="LINE-903", workstation="Fictional station 7B")]

# (m) LINE-904, no stations in the KG: two serials, one shared process.
DATA_LINE_M = [row("07:10", "PROC-506", "Z1", line="LINE-904"),
               row("09:20", "PROC-506", "Z2", line="LINE-904")]

# (n) LINE-901, process PROC-501 belongs to exactly ONE station (A), but
# the row's workstation names no station of the line: never placed via
# its process.
DATA_LINE_N = [row("07:10", "PROC-501", "S1", line="LINE-901", workstation="WS-LA")]

# (o) LINE-905: two stations share ONE name, with distinct processes, so
# a workstation carrying that name matches two stations at once.
KG_LINE905 = _kg_index([], [], lines=[("LINE-905", "Fictional line 5", [
    ("PROC-507", "Fictional process 507", "STN-905-A", "Fictional station 9", [
        ("LINE-905-0001", "LINE-905-0001")]),
    ("PROC-508", "Fictional process 508", "STN-905-B", "Fictional station 9", [
        ("LINE-905-0002", "LINE-905-0002")])])])
DATA_LINE_O = [row("07:10", "PROC-507", "S1", line="LINE-905", workstation="Fictional station 9")]

CAU_LINE_903 = "line LINE-903 hom nay co bao nhieu so serial len he thong"
CAU_LINE_904 = "line LINE-904 hom nay co bao nhieu so serial len he thong"
CAU_LINE_905 = "line LINE-905 hom nay co bao nhieu so serial len he thong"


class Env:
    """Fake MES / KG / catalogue / clock for D.chay(), as in test_e935.
    The fake fetch returns only the rows of the requested processPks
    (one process per fetch) and records every requested processPk.
    With resolve_nodes set, kg_station_resolver.resolve is stubbed to
    return those nodes as a single (the class single M1's round will
    produce); equipment_codes / equipment_of stay the real functions."""

    def __init__(self, data, lich=None, index=None, resolve_nodes=None, line_data=None):
        self.data = data
        self.lich = lich
        self.index = index
        self.resolve_nodes = resolve_nodes
        self.line_data = line_data
        self.fetch_calls = 0
        self.fetch_pks = []
        self.lich_calls = 0
        self.cong_doan_calls = 0

    async def fetch(self, factory, path, params, token=None):
        self.fetch_calls += 1
        self.fetch_pks.append(params.get("processPks"))
        if not params.get("processPks"):
            # A line-wide fetch carries no processPks: the whole (fake)
            # factory day comes back; the service keeps its own line.
            return _Rows(list(self.line_data or []))
        pid = str(params.get("processPks") or "").rsplit("-", 1)[-1]
        try:
            rows = self.data[int(pid)]
        except (ValueError, KeyError):
            rows = []
        return _Rows(rows)

    async def lich_hom_nay(self, factory, ngay_sx, token=None, bao_loi=False):
        self.lich_calls += 1
        return self.lich

    async def cong_doan(self, fac, ma):
        self.cong_doan_calls += 1
        return {"process_id": PROC[ma], "so_may": 1}

    async def kg_index(self, fac, node_types=None, **kw):
        return self.index

    async def nap(self, fac):
        return []

    async def co_quyen(self, fac, args=None):
        return []

    def _resolve(self, index, text, **kw):
        if self.resolve_nodes is not None:
            return {"status": "single", "nodes": list(self.resolve_nodes),
                    "stations": [], "equipment": [], "suggestions": [],
                    "parent": None, "query": text}
        # Delegate to the real resolver saved before _patch overwrote it;
        # calling _kgmod.resolve here would recurse into this stub.
        return self._orig_resolve(index, text, **kw)

    def _patch(self):
        svc = get_oee_service()
        sv = (svc._fetch_all, svc.lich_hom_nay, D._cong_doan, _dw.kg_index,
              thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen, gio_vn.bay_gio,
              time_expressions.find, _kgmod.resolve)
        svc._fetch_all, svc.lich_hom_nay, D._cong_doan = self.fetch, self.lich_hom_nay, self.cong_doan
        _dw.kg_index = self.kg_index
        thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen = self.nap, self.co_quyen
        gio_vn.bay_gio = lambda now=None: BAY_GIO if now is None else sv[6](now)
        time_expressions.find = lambda t, today=None: {"from": "2026-10-19", "to": "2026-10-19",
                                                        "key": "time_window", "gio_tu": "19:04", "gio_den": "20:04"}
        self._orig_resolve = _kgmod.resolve
        _kgmod.resolve = self._resolve
        return svc, sv

    def _unpatch(self, svc, sv):
        (svc._fetch_all, svc.lich_hom_nay, D._cong_doan, _dw.kg_index,
         thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen, gio_vn.bay_gio,
         time_expressions.find, _kgmod.resolve) = sv

    def run(self, args, locale="vi", doi_tuong=None, text=None):
        svc, sv = self._patch()
        try:
            khung = {"doi_tuong": doi_tuong or [{"nguyen_van": "CLS-901", "loai": "nhom"}]}
            plan = {"filters": {"factoryCode": "TMS"}, "args": dict(args or {}), "text": text or CAU_CLASS,
                    "locale": locale, "khung": khung}
            from app.adapters import auth_plan as _ap
            khai = _ap.nguoi_hoi({"mes_token": "tok-gia"})
            with khai:
                return asyncio.run(D.chay(plan))
        finally:
            self._unpatch(svc, sv)

    def giai_may(self, text, phrases):
        svc, sv = self._patch()
        try:
            return asyncio.run(D.giai_may(text, "TMS", list(phrases)))
        finally:
            self._unpatch(svc, sv)


def _detail(chat):
    """Machine detail rows of the answer as {code: count}."""
    out = {}
    for ln in chat.splitlines():
        if ln.startswith("\u2022 ") and ": " in ln and "serial" in ln:
            code, rest = ln[2:].split(": ", 1)
            out[code.strip()] = int(rest.split()[0])
    return out


def _total_line(chat):
    # The total sentence is the first line mentioning serials.
    for ln in chat.splitlines():
        if "serial" in ln or "시리얼" in ln:
            return ln
    return ""


def _run_text(env, args, doi_tuong, text):
    """Run chay() and return (chat_text, missing_key): (text, None) when
    the answer renders, (None, key) when soan_tra_loi raises KeyError for
    a sentence key S2 has not added yet on this base. Any other exception
    propagates: it is a real failure, not a missing key."""
    try:
        _r = env.run(args, doi_tuong=doi_tuong, text=text)
        return _r["chat_text"], None
    except KeyError as e:
        return None, str(e).strip("'")


def _tram_ds_of_line(env, text, phrases):
    """The line choice's stations (with process keys) from giai_may."""
    return env.giai_may(text, phrases).get("tram_ds") or []


CAU_LINE_901 = "line LINE-901 hom nay co bao nhieu so serial len he thong"
CAU_LINE_902 = "line LINE-902 hom nay co bao nhieu so serial len he thong"
CAU_PROCESS = "cong doan PROC-701 hom nay co bao nhieu so serial len he thong"


# (c) one machine node -> old answer, byte for byte (expected text captured
# by running this fixture on the base commit).
EXPECTED_C = ("Khung đã dùng: từ 06:00 (đầu ca đầu tiên hôm nay — Ca 1 theo lịch MES) đến 21:00.\n"
              "Có **2** serial lên hệ thống trên máy **CLS-901-0001 (CLS-901-0001)**, từ 06:00 đến 21:00 ngày 19/10/2026 (không tính đúng 21:00).\n"
              "Cách đếm: số nhãn serial khác nhau\n"
              "Lấy từ MES lúc 21:00 (bộ nhớ đệm tối đa vài phút).\n"
              "Nguồn: theo kết quả sản xuất ghi nhận (có thể lệch số máy đếm).")
_env = Env(DATA, LICH_2CA, KG)
_txt_c, _missing_c = _run_text(_env, {"bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
                             [{"nguyen_van": "CLS-901-0001", "loai": "may"}], CAU_MAY)
check("c single machine: renders (this path needs no new key)", _txt_c is not None, _missing_c)
if _txt_c is not None:
    check("c single machine: byte for byte as on the base", _txt_c == EXPECTED_C, _txt_c)
check("c single machine: 1 fetch", _env.fetch_calls == 1, _env.fetch_calls)

# (a) class CLS-901, 3 machines, S1 through two machines.
_cls901 = _node_by_code(KG, "CLS-901")
_env = Env(DATA, LICH_2CA, KG, resolve_nodes=[_cls901])
_gm = _env.giai_may(CAU_CLASS, ["CLS-901"])
check("a giai_may: class counts all 3 machines", sorted(m["ma"] for m in (_gm.get("may_ds") or [])) == ["CLS-901-0001", "CLS-901-0002", "CLS-901-0003"], _gm)
check("a giai_may: so_may is 3", _gm["so_may"] == 3, _gm)
check("a giai_may: group marker nhom is set", _gm.get("nhom") is True, _gm)
_txt_a, _missing_a = _run_text(_env, {"bat_dau": "dau_ca", "ket_thuc": "bay_gio"}, None, CAU_CLASS)
check("a chay: renders, or the missing key is a class key (CAN-S2)",
      _txt_a is not None or _missing_a in {"ds_tl_class", "ds_class_overlap"}, _missing_a)
if _txt_a is not None:
    check("a total: DISTINCT union is 3, not the row sum 4",
          "**3** serial" in _txt_a, _txt_a)
    check("a detail: one row per machine (2, 2, 0)",
          _detail(_txt_a) == {"CLS-901-0001": 2, "CLS-901-0002": 2, "CLS-901-0003": 0},
          _detail(_txt_a))
    check("a total line names the class (name + code + machine count)",
          "Fictional cleaning class 9" in _total_line(_txt_a)
          and "CLS-901" in _total_line(_txt_a) and "3" in _total_line(_txt_a),
          _total_line(_txt_a))
    check("a total line is not 'may <class name>'",
          "máy Fictional cleaning class 9" not in _total_line(_txt_a),
          _total_line(_txt_a))
    check("a total line carries no raw placeholder", "%(" not in _txt_a, _txt_a)
# The numbers themselves, through the shared pure counter on the same rows.
check("a count: DISTINCT union over the 3 machines is 3",
      D.dem(DATA[301] + DATA[302] + DATA[303], NGAY, "06:00", "21:00")["so_serial"] == 3,
      D.dem(DATA[301] + DATA[302] + DATA[303], NGAY, "06:00", "21:00"))
check("a count: per-machine counts are (2, 2, 0)",
      [D.dem(DATA[p], NGAY, "06:00", "21:00")["so_serial"] for p in (301, 302, 303)] == [2, 2, 0])
check("a fetches: 3, one per distinct process", _env.fetch_calls == 3, _env.fetch_calls)

# (b) class CLS-902, shared code -> the machine counts once.
_cls902 = _node_by_code(KG, "CLS-902")
_env = Env(DATA_DUP, LICH_2CA, KG, resolve_nodes=[_cls902])
_gm = _env.giai_may("may CLS-902 hom nay co bao nhieu so serial len he thong", ["CLS-902"])
check("b giai_may: shared code counts the machine once",
      sorted(m["ma"] for m in (_gm.get("may_ds") or [])) == ["CLS-902-0001", "CLS-902-0002"], _gm)
_txt_b, _missing_b = _run_text(_env, {"bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
                             [{"nguyen_van": "CLS-902", "loai": "nhom"}],
                             "may CLS-902 hom nay co bao nhieu so serial len he thong")
check("b chay: renders, or the missing key is ds_tl_class (CAN-S2)",
      _txt_b is not None or _missing_b == "ds_tl_class", _missing_b)
if _txt_b is not None:
    check("b total: DISTINCT union is 3", "**3** serial" in _txt_b, _txt_b)
    check("b detail: one row per distinct machine (2, 1)",
          _detail(_txt_b) == {"CLS-902-0001": 2, "CLS-902-0002": 1},
          _detail(_txt_b))
check("b count: DISTINCT union over the 2 machines is 3",
      D.dem(DATA_DUP[311] + DATA_DUP[312], NGAY, "06:00", "21:00")["so_serial"] == 3)
check("b fetches: 2, not 3", _env.fetch_calls == 2, _env.fetch_calls)

# (e) class CLS-903: the machine with no scans is still listed, with 0.
_cls903 = _node_by_code(KG, "CLS-903")
_env = Env(DATA_E, LICH_2CA, KG, resolve_nodes=[_cls903])
_txt_e, _missing_e = _run_text(_env, {"bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
                             [{"nguyen_van": "CLS-903", "loai": "nhom"}],
                             "may CLS-903 hom nay co bao nhieu so serial len he thong")
check("e chay: renders, or the missing key is ds_tl_class (CAN-S2)",
      _txt_e is not None or _missing_e == "ds_tl_class", _missing_e)
if _txt_e is not None:
    check("e total: 1 serial", "**1** serial" in _txt_e, _txt_e)
    check("e detail: scan-less machine listed with 0",
          _detail(_txt_e) == {"CLS-903-0001": 1, "CLS-903-0002": 0},
          _detail(_txt_e))
check("e count: total over the 2 machines is 1, scan-less machine is 0",
      D.dem(DATA_E[321] + DATA_E[322], NGAY, "06:00", "21:00")["so_serial"] == 1
      and D.dem(DATA_E[322], NGAY, "06:00", "21:00")["so_serial"] == 0)
check("e fetches: 2, one per distinct process", _env.fetch_calls == 2, _env.fetch_calls)

# (d) station STN-501 -> as E937, and no "nhom" marker on a station.
_env = Env(DATA, LICH_2CA, KG)
_gm = _env.giai_may(CAU_TRAM, ["STN-501"])
check("d giai_may: station counts both machines", sorted(m["ma"] for m in (_gm.get("may_ds") or [])) == ["STN-501-0001", "STN-501-0002"], _gm)
check("d giai_may: station carries no nhom marker", _gm.get("nhom") is None, _gm)
_txt_d, _missing_d = _run_text(_env, {"bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
                             [{"nguyen_van": "STN-501", "loai": "tram"}], CAU_TRAM)
check("d chay: renders, or the missing key is ds_tl_station (CAN-S2)",
      _txt_d is not None or _missing_d == "ds_tl_station", _missing_d)
if _txt_d is not None:
    check("d total: DISTINCT union is 2", "**2** serial" in _txt_d, _txt_d)
    check("d detail: one row per machine (1, 1)",
          _detail(_txt_d) == {"STN-501-0001": 1, "STN-501-0002": 1},
          _detail(_txt_d))
check("d count: DISTINCT union over the 2 machines is 2",
      D.dem(DATA[401] + DATA[402], NGAY, "06:00", "21:00")["so_serial"] == 2)
check("d fetches: 2, one per distinct process", _env.fetch_calls == 2, _env.fetch_calls)

# (f) line LINE-901, 6 machines / 3 stations, no overlap.
_LINE_KEYS = {"ds_tl_line", "ds_line_tram_row", "ds_line_overlap", "ds_line_unattributed"}
_line901 = _node_by_code(KG, "LINE-901")
_env = Env({}, LICH_2CA, KG, resolve_nodes=[_line901], line_data=DATA_LINE_F)
_gm = _env.giai_may(CAU_LINE_901, ["LINE-901"])
check("f giai_may: line flag is set, not tram", _gm.get("line") is True and _gm.get("tram") is None, _gm)
check("f giai_may: so_may is 6", _gm["so_may"] == 6, _gm)
check("f giai_may: 3 stations in code order",
      [t["ma"] for t in (_gm.get("tram_ds") or [])] == ["STN-901-A", "STN-901-B", "STN-901-C"], _gm)
check("f giai_may: station A process keys hold PROC-501",
      "PROC-501" in (_gm["tram_ds"][0].get("process_keys") or []), _gm)
check("f giai_may: station A machines are the 2 of A",
      sorted(m["ma"] for m in _gm["tram_ds"][0]["may_ds"]) == ["LINE-901-0001", "LINE-901-0002"], _gm)
_rows_f = [r for r in DATA_LINE_F if r.get("lineCode") == "LINE-901"]
check("f count: DISTINCT total over the line is 4 (other line excluded)",
      D.dem(_rows_f, NGAY, "06:00", "21:00")["so_serial"] == 4)
_chi_f, _ov_f, _kp_f = D._dem_theo_tram_line(_rows_f, _gm["tram_ds"], NGAY, "06:00", "21:00")
check("f count: 3 station rows (2, 2, 0), 0 machine rows",
      {c["ma"]: c["so_serial"] for c in _chi_f} == {"STN-901-A": 2, "STN-901-B": 2, "STN-901-C": 0}
      and len(_chi_f) == 3, _chi_f)
check("f count: no overlap, nothing unattributed", _ov_f == 0 and _kp_f == 0, (_ov_f, _kp_f))
_txt_f, _missing_f = _run_text(_env, {"bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
                             [{"nguyen_van": "LINE-901", "loai": "line"}], CAU_LINE_901)
check("f chay: renders, or the missing key is a line key (CAN-S2)",
      _txt_f is not None or _missing_f in _LINE_KEYS, _missing_f)
if _txt_f is not None:
    check("f total: **4** serial in the total line", "**4** serial" in _txt_f, _txt_f)
    check("f total line names the line (name + code)",
          "Fictional line 9" in _total_line(_txt_f) and "LINE-901" in _total_line(_txt_f),
          _total_line(_txt_f))
    check("f total line does not call the line a station",
          "trạm Fictional line 9" not in _total_line(_txt_f), _total_line(_txt_f))
check("f fetches: 1 line-wide detail fetch, no processPks",
      _env.fetch_calls == 1 and _env.fetch_pks == [None], (_env.fetch_calls, _env.fetch_pks))
check("f cong_doan: 0 calls (no per-machine process lookup)", _env.cong_doan_calls == 0, _env.cong_doan_calls)

# (g) process PROC-701, 3 machines, S1 through two machines.
_prc701 = _node_by_code(KG, "PROC-701")
_env = Env(DATA_G, LICH_2CA, KG, resolve_nodes=[_prc701])
_gm = _env.giai_may(CAU_PROCESS, ["PROC-701"])
check("g giai_may: process counts all 3 machines",
      sorted(m["ma"] for m in (_gm.get("may_ds") or [])) == ["PRC-701-0001", "PRC-701-0002", "PRC-701-0003"], _gm)
check("g giai_may: so_may is 3", _gm["so_may"] == 3, _gm)
# "tram" here is the E937 multi-machine counting-path flag (chay() branches
# on it), not "this is a station": a process group carries tram=True plus
# nhom=True and loai_nhom="process"; a real station carries no nhom marker.
check("g giai_may: nhom is set", _gm.get("nhom") is True, _gm)
check("g giai_may: loai_nhom is process, not class", _gm.get("loai_nhom") == "process", _gm)
check("g count: DISTINCT union over the 3 machines is 3",
      D.dem(DATA_G[701] + DATA_G[702] + DATA_G[703], NGAY, "06:00", "21:00")["so_serial"] == 3)
check("g count: per-machine counts are (2, 2, 0)",
      [D.dem(DATA_G[p], NGAY, "06:00", "21:00")["so_serial"] for p in (701, 702, 703)] == [2, 2, 0])
_txt_g, _missing_g = _run_text(_env, {"bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
                             [{"nguyen_van": "PROC-701", "loai": "nhom"}], CAU_PROCESS)
check("g chay: renders, or the missing key is a process key (CAN-S2)",
      _txt_g is not None or _missing_g in {"ds_tl_process", "ds_process_overlap"}, _missing_g)
if _txt_g is not None:
    check("g total: DISTINCT union is 3", "**3** serial" in _txt_g, _txt_g)
    check("g detail: one row per machine (2, 2, 0)",
          _detail(_txt_g) == {"PRC-701-0001": 2, "PRC-701-0002": 2, "PRC-701-0003": 0},
          _detail(_txt_g))
    check("g total line names the process (name + code)",
          "Fictional process 701" in _total_line(_txt_g) and "PROC-701" in _total_line(_txt_g),
          _total_line(_txt_g))
check("g fetches: 3, one per distinct process", _env.fetch_calls == 3, _env.fetch_calls)
check("g cong_doan: 3 calls (one per machine, DB lookups)", _env.cong_doan_calls == 3, _env.cong_doan_calls)

# (h) line LINE-901, one serial through two stations.
_env = Env({}, LICH_2CA, KG, resolve_nodes=[_line901], line_data=DATA_LINE_H)
_gm = _env.giai_may(CAU_LINE_901, ["LINE-901"])
_rows_h = [r for r in DATA_LINE_H if r.get("lineCode") == "LINE-901"]
check("h count: DISTINCT total is 3 (S1 once)",
      D.dem(_rows_h, NGAY, "06:00", "21:00")["so_serial"] == 3)
_chi_h, _ov_h, _kp_h = D._dem_theo_tram_line(_rows_h, _gm["tram_ds"], NGAY, "06:00", "21:00")
check("h count: station rows are A:2, B:2, C:0 (S1 in both)",
      {c["ma"]: c["so_serial"] for c in _chi_h} == {"STN-901-A": 2, "STN-901-B": 2, "STN-901-C": 0}, _chi_h)
check("h count: overlap is 1", _ov_h == 1, _ov_h)
check("h count: nothing unattributed", _kp_h == 0, _kp_h)
_txt_h, _missing_h = _run_text(_env, {"bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
                             [{"nguyen_van": "LINE-901", "loai": "line"}], CAU_LINE_901)
check("h chay: renders, or the missing key is a line key (CAN-S2)",
      _txt_h is not None or _missing_h in _LINE_KEYS, _missing_h)
if _txt_h is not None:
    check("h total: **3** serial in the total line", "**3** serial" in _txt_h, _txt_h)
check("h fetches: 1 line-wide detail fetch, no processPks",
      _env.fetch_calls == 1 and _env.fetch_pks == [None], (_env.fetch_calls, _env.fetch_pks))
check("h cong_doan: 0 calls", _env.cong_doan_calls == 0, _env.cong_doan_calls)

# (i) line LINE-902: station D has one serial, station E has none.
_line902 = _node_by_code(KG, "LINE-902")
_env = Env({}, LICH_2CA, KG, resolve_nodes=[_line902], line_data=DATA_LINE_I)
_gm = _env.giai_may(CAU_LINE_902, ["LINE-902"])
check("i giai_may: line flag is set, so_may is 2", _gm.get("line") is True and _gm["so_may"] == 2, _gm)
check("i giai_may: 2 stations in code order",
      [t["ma"] for t in (_gm.get("tram_ds") or [])] == ["STN-902-D", "STN-902-E"], _gm)
check("i count: DISTINCT total is 1", D.dem(DATA_LINE_I, NGAY, "06:00", "21:00")["so_serial"] == 1)
_chi_i, _ov_i, _kp_i = D._dem_theo_tram_line(DATA_LINE_I, _gm["tram_ds"], NGAY, "06:00", "21:00")
check("i count: station rows are D:1, E:0",
      {c["ma"]: c["so_serial"] for c in _chi_i} == {"STN-902-D": 1, "STN-902-E": 0}, _chi_i)
check("i count: no overlap, nothing unattributed", _ov_i == 0 and _kp_i == 0, (_ov_i, _kp_i))
_txt_i, _missing_i = _run_text(_env, {"bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
                             [{"nguyen_van": "LINE-902", "loai": "line"}], CAU_LINE_902)
check("i chay: renders, or the missing key is a line key (CAN-S2)",
      _txt_i is not None or _missing_i in _LINE_KEYS, _missing_i)
if _txt_i is not None:
    check("i total: **1** serial in the total line", "**1** serial" in _txt_i, _txt_i)
check("i fetches: 1 line-wide detail fetch, no processPks",
      _env.fetch_calls == 1 and _env.fetch_pks == [None], (_env.fetch_calls, _env.fetch_pks))
check("i cong_doan: 0 calls", _env.cong_doan_calls == 0, _env.cong_doan_calls)

# (j) line LINE-903, process PROC-501 shared by stations A and B; rows carry
# workstation = station CODE, so each row goes to its workstation's station.
_line903 = _node_by_code(KG_JK, "LINE-903")
_env = Env({}, LICH_2CA, KG_JK, resolve_nodes=[_line903], line_data=DATA_LINE_J)
_gm = _env.giai_may(CAU_LINE_903, ["LINE-903"])
check("j giai_may: line flag is set, so_may is 4", _gm.get("line") is True and _gm["so_may"] == 4, _gm)
check("j giai_may: 2 stations in code order",
      [t["ma"] for t in (_gm.get("tram_ds") or [])] == ["STN-903-A", "STN-903-B"], _gm)
check("j giai_may: both stations share PROC-501 in process keys",
      "PROC-501" in (_gm["tram_ds"][0].get("process_keys") or [])
      and "PROC-501" in (_gm["tram_ds"][1].get("process_keys") or []), _gm)
check("j count: DISTINCT total is 3", D.dem(DATA_LINE_J, NGAY, "06:00", "21:00")["so_serial"] == 3)
_chi_j, _ov_j, _kp_j = D._dem_theo_tram_line(DATA_LINE_J, _gm["tram_ds"], NGAY, "06:00", "21:00")
check("j count: station rows are A:2, B:1 (workstation places the shared process)",
      {c["ma"]: c["so_serial"] for c in _chi_j} == {"STN-903-A": 2, "STN-903-B": 1}, _chi_j)
check("j count: no overlap, nothing unattributed", _ov_j == 0 and _kp_j == 0, (_ov_j, _kp_j))
_txt_j, _missing_j = _run_text(_env, {"bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
                             [{"nguyen_van": "LINE-903", "loai": "line"}], CAU_LINE_903)
check("j chay: renders, or the missing key is a line key (CAN-S2)",
      _txt_j is not None or _missing_j in _LINE_KEYS, _missing_j)
if _txt_j is not None:
    check("j total: **3** serial in the total line", "**3** serial" in _txt_j, _txt_j)
check("j fetches: 1 line-wide detail fetch, no processPks",
      _env.fetch_calls == 1 and _env.fetch_pks == [None], (_env.fetch_calls, _env.fetch_pks))
check("j cong_doan: 0 calls", _env.cong_doan_calls == 0, _env.cong_doan_calls)

# (k) same shared process, rows carry NO workstation: nothing can be placed.
_env = Env({}, LICH_2CA, KG_JK, resolve_nodes=[_line903], line_data=DATA_LINE_K)
_gm = _env.giai_may(CAU_LINE_903, ["LINE-903"])
check("k count: DISTINCT total is 2", D.dem(DATA_LINE_K, NGAY, "06:00", "21:00")["so_serial"] == 2)
_chi_k, _ov_k, _kp_k = D._dem_theo_tram_line(DATA_LINE_K, _gm["tram_ds"], NGAY, "06:00", "21:00")
check("k count: station rows are A:0, B:0 (no workstation, shared process unplaceable)",
      {c["ma"]: c["so_serial"] for c in _chi_k} == {"STN-903-A": 0, "STN-903-B": 0}, _chi_k)
check("k count: no overlap, both serials unattributed", _ov_k == 0 and _kp_k == 2, (_ov_k, _kp_k))
_txt_k, _missing_k = _run_text(_env, {"bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
                             [{"nguyen_van": "LINE-903", "loai": "line"}], CAU_LINE_903)
check("k chay: renders, or the missing key is a line key (CAN-S2)",
      _txt_k is not None or _missing_k in _LINE_KEYS, _missing_k)
if _txt_k is not None:
    check("k total: **2** serial in the total line", "**2** serial" in _txt_k, _txt_k)
check("k fetches: 1 line-wide detail fetch, no processPks",
      _env.fetch_calls == 1 and _env.fetch_pks == [None], (_env.fetch_calls, _env.fetch_pks))
check("k cong_doan: 0 calls", _env.cong_doan_calls == 0, _env.cong_doan_calls)

# (l) same shared process, rows carry workstation = station NAME.
_env = Env({}, LICH_2CA, KG_JK, resolve_nodes=[_line903], line_data=DATA_LINE_L)
_gm = _env.giai_may(CAU_LINE_903, ["LINE-903"])
check("l count: DISTINCT total is 2", D.dem(DATA_LINE_L, NGAY, "06:00", "21:00")["so_serial"] == 2)
_chi_l, _ov_l, _kp_l = D._dem_theo_tram_line(DATA_LINE_L, _gm["tram_ds"], NGAY, "06:00", "21:00")
check("l count: station rows are A:1, B:1 (workstation by NAME places them)",
      {c["ma"]: c["so_serial"] for c in _chi_l} == {"STN-903-A": 1, "STN-903-B": 1}, _chi_l)
check("l count: no overlap, nothing unattributed", _ov_l == 0 and _kp_l == 0, (_ov_l, _kp_l))
_txt_l, _missing_l = _run_text(_env, {"bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
                             [{"nguyen_van": "LINE-903", "loai": "line"}], CAU_LINE_903)
check("l chay: renders, or the missing key is a line key (CAN-S2)",
      _txt_l is not None or _missing_l in _LINE_KEYS, _missing_l)
if _txt_l is not None:
    check("l total: **2** serial in the total line", "**2** serial" in _txt_l, _txt_l)
check("l fetches: 1 line-wide detail fetch, no processPks",
      _env.fetch_calls == 1 and _env.fetch_pks == [None], (_env.fetch_calls, _env.fetch_pks))
check("l cong_doan: 0 calls", _env.cong_doan_calls == 0, _env.cong_doan_calls)

# (m) line LINE-904 with NO station in the KG: still 1 line-wide fetch,
# DISTINCT total, 0 station rows — never a per-process fallback.
_line904 = _node_by_code(KG_NOSTATION, "LINE-904")
_env = Env({}, LICH_2CA, KG_NOSTATION, resolve_nodes=[_line904], line_data=DATA_LINE_M)
_gm = _env.giai_may(CAU_LINE_904, ["LINE-904"])
check("m giai_may: line flag is set, so_may is 2", _gm.get("line") is True and _gm["so_may"] == 2, _gm)
check("m giai_may: no stations in the KG", _gm.get("tram_ds") == [], _gm)
check("m count: DISTINCT total is 2", D.dem(DATA_LINE_M, NGAY, "06:00", "21:00")["so_serial"] == 2)
_chi_m, _ov_m, _kp_m = D._dem_theo_tram_line(DATA_LINE_M, _gm["tram_ds"], NGAY, "06:00", "21:00")
check("m count: 0 station rows", _chi_m == [], _chi_m)
check("m count: no overlap", _ov_m == 0, _ov_m)
check("m count: every label unattributed (no station exists to place it in)", _kp_m == 2, _kp_m)
_txt_m, _missing_m = _run_text(_env, {"bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
                             [{"nguyen_van": "LINE-904", "loai": "line"}], CAU_LINE_904)
check("m chay: renders, or the missing key is a line key (CAN-S2)",
      _txt_m is not None or _missing_m in _LINE_KEYS, _missing_m)
if _txt_m is not None:
    check("m total: **2** serial in the total line", "**2** serial" in _txt_m, _txt_m)
check("m fetches: 1 line-wide detail fetch, no processPks",
      _env.fetch_calls == 1 and _env.fetch_pks == [None], (_env.fetch_calls, _env.fetch_pks))
check("m cong_doan: 0 calls", _env.cong_doan_calls == 0, _env.cong_doan_calls)

# (n) V4: row WITH a workstation naming no station (WS-LA), process
# PROC-501 belongs to exactly ONE station (A) — still unplaceable, never
# placed in A through its process. A row falling through to process_keys
# (the V4 mutation) would put S1 in A and report 0 unattributed.
_env = Env({}, LICH_2CA, KG, resolve_nodes=[_line901], line_data=DATA_LINE_N)
_gm = _env.giai_may(CAU_LINE_901, ["LINE-901"])
check("n count: DISTINCT total is 1", D.dem(DATA_LINE_N, NGAY, "06:00", "21:00")["so_serial"] == 1)
_chi_n, _ov_n, _kp_n = D._dem_theo_tram_line(DATA_LINE_N, _gm["tram_ds"], NGAY, "06:00", "21:00")
check("n count: station rows are A:0, B:0, C:0 (foreign workstation places nothing)",
      {c["ma"]: c["so_serial"] for c in _chi_n} == {"STN-901-A": 0, "STN-901-B": 0, "STN-901-C": 0}, _chi_n)
check("n count: no overlap, 1 unattributed", _ov_n == 0 and _kp_n == 1, (_ov_n, _kp_n))
_txt_n, _missing_n = _run_text(_env, {"bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
                              [{"nguyen_van": "LINE-901", "loai": "line"}], CAU_LINE_901)
check("n chay: renders, or the missing key is a line key (CAN-S2)",
      _txt_n is not None or _missing_n in _LINE_KEYS, _missing_n)
if _txt_n is not None:
    check("n total: **1** serial in the total line", "**1** serial" in _txt_n, _txt_n)
check("n fetches: 1 line-wide detail fetch, no processPks",
      _env.fetch_calls == 1 and _env.fetch_pks == [None], (_env.fetch_calls, _env.fetch_pks))
check("n cong_doan: 0 calls", _env.cong_doan_calls == 0, _env.cong_doan_calls)

# (o) V4: workstation matches TWO stations (same name), process PROC-507
# belongs to exactly ONE of them (A) — still unplaceable, never guessed
# into A through its process.
_line905 = _node_by_code(KG_LINE905, "LINE-905")
_env = Env({}, LICH_2CA, KG_LINE905, resolve_nodes=[_line905], line_data=DATA_LINE_O)
_gm = _env.giai_may(CAU_LINE_905, ["LINE-905"])
check("o giai_may: 2 stations in code order",
      [t["ma"] for t in (_gm.get("tram_ds") or [])] == ["STN-905-A", "STN-905-B"], _gm)
check("o giai_may: station A process keys hold PROC-507 only",
      "PROC-507" in (_gm["tram_ds"][0].get("process_keys") or [])
      and "PROC-508" not in (_gm["tram_ds"][0].get("process_keys") or []), _gm)
check("o count: DISTINCT total is 1", D.dem(DATA_LINE_O, NGAY, "06:00", "21:00")["so_serial"] == 1)
_chi_o, _ov_o, _kp_o = D._dem_theo_tram_line(DATA_LINE_O, _gm["tram_ds"], NGAY, "06:00", "21:00")
check("o count: station rows are A:0, B:0 (shared workstation name places nothing)",
      {c["ma"]: c["so_serial"] for c in _chi_o} == {"STN-905-A": 0, "STN-905-B": 0}, _chi_o)
check("o count: no overlap, 1 unattributed", _ov_o == 0 and _kp_o == 1, (_ov_o, _kp_o))
_txt_o, _missing_o = _run_text(_env, {"bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
                              [{"nguyen_van": "LINE-905", "loai": "line"}], CAU_LINE_905)
check("o chay: renders, or the missing key is a line key (CAN-S2)",
      _txt_o is not None or _missing_o in _LINE_KEYS, _missing_o)
if _txt_o is not None:
    check("o total: **1** serial in the total line", "**1** serial" in _txt_o, _txt_o)
check("o fetches: 1 line-wide detail fetch, no processPks",
      _env.fetch_calls == 1 and _env.fetch_pks == [None], (_env.fetch_calls, _env.fetch_pks))
check("o cong_doan: 0 calls", _env.cong_doan_calls == 0, _env.cong_doan_calls)

# (p) V4: a line with NO station in the KG renders no unattributed
# sentence, even though the counter reports every label unattributed
# (m: _kp_m == 2). soan_tra_loi is checked directly by recording the
# sentence keys it requests: on this base the line keys are absent, so
# a chay() call can only report the first missing key, never whether
# the unattributed sentence would be emitted. The positive control
# (a line WITH stations and unattributed serials) must still request it.
_keys_p = []
_orig_cau = D.ktl.cau


def _ghi_khoa_p(key, lang, **kw):
    _keys_p.append(key)
    return "[%s]" % key


D.ktl.cau = _ghi_khoa_p
try:
    _txt_p = D.soan_tra_loi({"so_serial": 2, "ngay": NGAY, "gio_tu": "06:00", "gio_den": "21:00",
                             "may_ma": "LINE-904", "co_nhan": False, "manual_dong": 0,
                             "manual_qty": 0, "lay_luc": "20:04",
                             "line": {"ma": "LINE-904", "ten": "Fictional line 6", "tram_ds": [],
                                      "may_ds": [{"ma": "LINE-904-0001"}, {"ma": "LINE-904-0002"}],
                                      "overlap": 0, "khong_phan_tram": 2}})
finally:
    D.ktl.cau = _orig_cau
check("p soan: total key is requested", "ds_tl_line" in _keys_p, _keys_p)
check("p soan: no unattributed key for a station-less line", "ds_line_unattributed" not in _keys_p, _keys_p)
check("p soan: no unattributed line in the text", "[ds_line_unattributed]" not in _txt_p, _txt_p)
_keys_p2 = []


def _ghi_khoa_p2(key, lang, **kw):
    _keys_p2.append(key)
    return "[%s]" % key


D.ktl.cau = _ghi_khoa_p2
try:
    D.soan_tra_loi({"so_serial": 2, "ngay": NGAY, "gio_tu": "06:00", "gio_den": "21:00",
                    "may_ma": "LINE-903", "co_nhan": False, "manual_dong": 0,
                    "manual_qty": 0, "lay_luc": "20:04",
                    "line": {"ma": "LINE-903", "ten": "Fictional line 7",
                             "tram_ds": [{"ma": "STN-903-A", "ten": "Fictional station 7A", "so_serial": 0},
                                         {"ma": "STN-903-B", "ten": "Fictional station 7B", "so_serial": 0}],
                             "may_ds": [], "overlap": 0, "khong_phan_tram": 2}})
finally:
    D.ktl.cau = _orig_cau
check("p control: unattributed key IS requested when the line has stations",
      "ds_line_unattributed" in _keys_p2, _keys_p2)
_env = Env({}, LICH_2CA, KG_NOSTATION, resolve_nodes=[_node_by_code(KG_NOSTATION, "LINE-904")],
           line_data=DATA_LINE_M)
_txt_p2, _missing_p2 = _run_text(_env, {"bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
                                [{"nguyen_van": "LINE-904", "loai": "line"}], CAU_LINE_904)
check("p chay: renders, or the missing key is a line key but never the unattributed one",
      _txt_p2 is not None or (_missing_p2 in _LINE_KEYS and _missing_p2 != "ds_line_unattributed"),
      _missing_p2)
if _txt_p2 is not None:
    check("p total: **2** serial in the total line", "**2** serial" in _txt_p2, _txt_p2)
check("p fetches: 1 line-wide detail fetch, no processPks",
      _env.fetch_calls == 1 and _env.fetch_pks == [None], (_env.fetch_calls, _env.fetch_pks))
check("p cong_doan: 0 calls", _env.cong_doan_calls == 0, _env.cong_doan_calls)

if fails:
    print("SAI %d/%d" % (fails, total))
else:
    print("DAT %d/%d" % (total, total))
print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)

