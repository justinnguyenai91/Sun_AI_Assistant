# -*- coding: utf-8 -*-
"""E937B — dem_serial counts ALL machines of a machine-class group (GS E937B).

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
absent, so the chay-level cases fail here with KeyError exactly like
test_e937 does on this base.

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


def row(hhmm, proc, serial=None, line="L1", ngay=NGAY):
    r = {"factoryCode": "FAC01", "process": proc, "serialQty": 1,
         "productionTime": _vn_dt(ngay, hhmm).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
         "actualDate": ngay.isoformat(), "modelCode": "M1", "prodOrderNo": "PO1",
         "lineCode": line}
    if serial is not None:
        r["serialNo"] = serial
    return r


PROC = {"CLS-901-0001": 301, "CLS-901-0002": 302, "CLS-901-0003": 303,
        "CLS-902-0001": 311, "CLS-902-0002": 312,
        "CLS-903-0001": 321, "CLS-903-0002": 322,
        "STN-501-0001": 401, "STN-501-0002": 402}

def _node(node_type, node_id, code, name):
    return {"node_type": node_type, "node_id": node_id, "code": code, "name": name}


def _kg_index(stations, classes, dup_edges=()):
    nodes, edges, by_code = [], [], {}
    nid = [0]

    def _next():
        nid[0] += 1
        return nid[0]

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
        ("CLS-903-0002", "CLS-903-0002")])])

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


class Env:
    """Fake MES / KG / catalogue / clock for D.chay(), as in test_e935.
    The fake fetch returns only the rows of the requested processPks
    (one process per fetch) and records every requested processPk.
    With resolve_nodes set, kg_station_resolver.resolve is stubbed to
    return those nodes as a single (the class single M1's round will
    produce); equipment_codes / equipment_of stay the real functions."""

    def __init__(self, data, lich=None, index=None, resolve_nodes=None):
        self.data = data
        self.lich = lich
        self.index = index
        self.resolve_nodes = resolve_nodes
        self.fetch_calls = 0
        self.fetch_pks = []
        self.lich_calls = 0

    async def fetch(self, factory, path, params, token=None):
        self.fetch_calls += 1
        self.fetch_pks.append(params.get("processPks"))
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


# (c) one machine node -> old answer, byte for byte (expected text captured
# by running this fixture on the base commit).
EXPECTED_C = ("Khung đã dùng: từ 06:00 (đầu ca đầu tiên hôm nay — Ca 1 theo lịch MES) đến 21:00.\n"
              "Có **2** serial lên hệ thống trên máy **CLS-901-0001 (CLS-901-0001)**, từ 06:00 đến 21:00 ngày 19/10/2026 (không tính đúng 21:00).\n"
              "Cách đếm: số nhãn serial khác nhau\n"
              "Lấy từ MES lúc 21:00 (bộ nhớ đệm tối đa vài phút).\n"
              "Nguồn: theo kết quả sản xuất ghi nhận (có thể lệch số máy đếm).")
_env = Env(DATA, LICH_2CA, KG)
_r = _env.run({"bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
              doi_tuong=[{"nguyen_van": "CLS-901-0001", "loai": "may"}], text=CAU_MAY)
check("c single machine: byte for byte as on the base", _r["chat_text"] == EXPECTED_C, _r["chat_text"])
check("c single machine: 1 fetch", _env.fetch_calls == 1, _env.fetch_calls)

# (a) class CLS-901, 3 machines, S1 through two machines.
_cls901 = _node_by_code(KG, "CLS-901")
_env = Env(DATA, LICH_2CA, KG, resolve_nodes=[_cls901])
_gm = _env.giai_may(CAU_CLASS, ["CLS-901"])
check("a giai_may: class counts all 3 machines", sorted(m["ma"] for m in (_gm.get("may_ds") or [])) == ["CLS-901-0001", "CLS-901-0002", "CLS-901-0003"], _gm)
check("a giai_may: so_may is 3", _gm["so_may"] == 3, _gm)
check("a giai_may: group marker nhom is set", _gm.get("nhom") is True, _gm)
_r = _env.run({"bat_dau": "dau_ca", "ket_thuc": "bay_gio"})
check("a total: DISTINCT union is 3, not the row sum 4",
      "**3** serial" in _r["chat_text"], _r["chat_text"])
check("a detail: one row per machine (2, 2, 0)",
      _detail(_r["chat_text"]) == {"CLS-901-0001": 2, "CLS-901-0002": 2, "CLS-901-0003": 0},
      _detail(_r["chat_text"]))
check("a total line names the class (name + code + machine count)",
      "Fictional cleaning class 9" in _total_line(_r["chat_text"])
      and "CLS-901" in _total_line(_r["chat_text"]) and "3" in _total_line(_r["chat_text"]),
      _total_line(_r["chat_text"]))
check("a total line is not 'may <class name>'",
      "máy Fictional cleaning class 9" not in _total_line(_r["chat_text"]),
      _total_line(_r["chat_text"]))
check("a total line carries no raw placeholder", "%(" not in _r["chat_text"], _r["chat_text"])
check("a fetches: 3, one per distinct process", _env.fetch_calls == 3, _env.fetch_calls)

# (b) class CLS-902, shared code -> the machine counts once.
_cls902 = _node_by_code(KG, "CLS-902")
_env = Env(DATA_DUP, LICH_2CA, KG, resolve_nodes=[_cls902])
_gm = _env.giai_may("may CLS-902 hom nay co bao nhieu so serial len he thong", ["CLS-902"])
check("b giai_may: shared code counts the machine once",
      sorted(m["ma"] for m in (_gm.get("may_ds") or [])) == ["CLS-902-0001", "CLS-902-0002"], _gm)
_r = _env.run({"bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
              doi_tuong=[{"nguyen_van": "CLS-902", "loai": "nhom"}],
              text="may CLS-902 hom nay co bao nhieu so serial len he thong")
check("b total: DISTINCT union is 3", "**3** serial" in _r["chat_text"], _r["chat_text"])
check("b detail: one row per distinct machine (2, 1)",
      _detail(_r["chat_text"]) == {"CLS-902-0001": 2, "CLS-902-0002": 1},
      _detail(_r["chat_text"]))
check("b fetches: 2, not 3", _env.fetch_calls == 2, _env.fetch_calls)

# (e) class CLS-903: the machine with no scans is still listed, with 0.
_cls903 = _node_by_code(KG, "CLS-903")
_env = Env(DATA_E, LICH_2CA, KG, resolve_nodes=[_cls903])
_r = _env.run({"bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
              doi_tuong=[{"nguyen_van": "CLS-903", "loai": "nhom"}],
              text="may CLS-903 hom nay co bao nhieu so serial len he thong")
check("e total: 1 serial", "**1** serial" in _r["chat_text"], _r["chat_text"])
check("e detail: scan-less machine listed with 0",
      _detail(_r["chat_text"]) == {"CLS-903-0001": 1, "CLS-903-0002": 0},
      _detail(_r["chat_text"]))
check("e fetches: 2, one per distinct process", _env.fetch_calls == 2, _env.fetch_calls)

# (d) station STN-501 -> as E937, and no "nhom" marker on a station.
_env = Env(DATA, LICH_2CA, KG)
_gm = _env.giai_may(CAU_TRAM, ["STN-501"])
check("d giai_may: station counts both machines", sorted(m["ma"] for m in (_gm.get("may_ds") or [])) == ["STN-501-0001", "STN-501-0002"], _gm)
check("d giai_may: station carries no nhom marker", _gm.get("nhom") is None, _gm)
_r = _env.run({"bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
              doi_tuong=[{"nguyen_van": "STN-501", "loai": "tram"}], text=CAU_TRAM)
check("d total: DISTINCT union is 2", "**2** serial" in _r["chat_text"], _r["chat_text"])
check("d detail: one row per machine (1, 1)",
      _detail(_r["chat_text"]) == {"STN-501-0001": 1, "STN-501-0002": 1},
      _detail(_r["chat_text"]))
check("d fetches: 2, one per distinct process", _env.fetch_calls == 2, _env.fetch_calls)

if fails:
    print("SAI %d/%d" % (fails, total))
else:
    print("DAT %d/%d" % (total, total))
print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)

