# -*- coding: utf-8 -*-
"""E937 — dem_serial counts a station's ALL machines (GS E937 (a)).

A station question (KG single, node work_station) counts DISTINCT serials
over every machine of the station (a duplicated KG edge counts its machine
once), with one detail row per machine (code + its own DISTINCT count).
The station total is the DISTINCT union, not the sum of the detail rows.
A question about one machine node keeps the old behaviour byte for byte.

The fake KG follows the real TMS shape from the ticket (fake codes, no
real data): TMS-026 'Dispense thermal paste 1' has 4 machines; TMS-021
has 5 edges but 4 distinct machines (TMS-013-0002 twice). Each machine
maps to its own process (fake _cong_doan), and the fake MES fetch returns
only the rows of the requested processPks, so one fetch per distinct
process is needed: scan rows carry no equipment code, only a process.

Cases (real chay() with stubbed MES/KG, 0 MES / 0 LLM; expectations are
hand-written from the ticket):
(a) station TMS-026, 4 machines, serial S1 through 2 machines -> total
    DISTINCT 4, 4 detail rows (2, 2, 1, 0), 4 fetches;
(b) station TMS-021, duplicated edge -> 4 fetches (not 5), 4 detail rows,
    total 4, no machine counted twice;
(c) station TMS-099, 1 machine -> total equals the same machine asked
    about directly;
(d) machine node TMS-026-0001 -> old answer, byte for byte (the expected
    text was captured by running this fixture on the base commit);
(e) fetch counts are asserted in (a)-(d) (one fetch per distinct process);
(f) vi/en/ko answers name the station (name + code + machine count),
    carry no raw '%(' placeholder and no single machine code in the
    total sentence;
(g) group_by ['line'] and ['shift'] on the station -> each group counts
    DISTINCT over all the station's machines; the total still counts a
    serial shared by two groups once.
(h) V2: total 4 vs row sum 5 -> the overlap note appears (m = 1 serial
    through 2+ machines); a 1-machine station has no overlap note;
    the ko answer carries no Latin word 'station'.

Run: python tests/test_e937_station_multi_machine.py (from Backend).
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
CAU_TRAM = "tram TMS-026 hom nay co bao nhieu so serial len he thong"
CAU_MAY = "may TMS-026-0001 hom nay co bao nhieu so serial len he thong"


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


PROC = {"ENV-CASE-0001-0002": 101, "ENV-CASE-0002-0001": 102, "TMS-026-0001": 103,
        "TMS-042-0002": 104, "TMS-099-0001": 105, "TMS-013-0002": 201,
        "TMS-021-0001": 202, "TMS-021-0002": 203, "TMS-021-0003": 204}


def _node(node_type, node_id, code, name):
    return {"node_type": node_type, "node_id": node_id, "code": code, "name": name}


def _kg_index(stations, dup_edges=()):
    nodes, edges, by_code = [], [], {}
    sid = 1
    for code, name, machines in stations:
        nodes.append(_node("work_station", sid, code, name))
        by_code[code] = sid
        for j, (mcode, mname) in enumerate(machines):
            mid = sid * 100 + j + 1
            nodes.append(_node("equipment", mid, mcode, mname))
            by_code[mcode] = mid
            edges.append({"rel": "chua", "src_type": "work_station", "src_id": sid,
                          "dst_type": "equipment", "dst_id": mid})
        sid += 1
    for scode, mcode in dup_edges:
        edges.append({"rel": "chua", "src_type": "work_station", "src_id": by_code[scode],
                      "dst_type": "equipment", "dst_id": by_code[mcode]})
    return {"nodes": nodes, "edges": edges}


KG = _kg_index([
    ("TMS-026", "Dispense thermal paste 1", [
        ("ENV-CASE-0001-0002", "ENV-CASE-0001-0002"),
        ("ENV-CASE-0002-0001", "ENV-CASE-0002-0001"),
        ("TMS-026-0001", "TMS-026-0001"),
        ("TMS-042-0002", "TMS-042-0002")]),
    ("TMS-021", "TMS-021", [
        ("TMS-013-0002", "TMS-013-0002"),
        ("TMS-021-0001", "TMS-021-0001"),
        ("TMS-021-0002", "TMS-021-0002"),
        ("TMS-021-0003", "TMS-021-0003")]),
    ("TMS-099", "TMS-099", [("TMS-099-0001", "TMS-099-0001")]),
], dup_edges=[("TMS-021", "TMS-013-0002")])

# (a) TMS-026: S1 passes through two machines; TMS-042-0002 has no scans.
DATA = {101: [row("07:10", "PROC-101", "S1"), row("09:20", "PROC-101", "S2")],
        102: [row("15:10", "PROC-102", "S1"), row("17:40", "PROC-102", "S3")],
        103: [row("08:00", "PROC-103", "S4")],
        104: [],
        201: [row("07:30", "PROC-201", "T1")],
        202: [row("08:30", "PROC-202", "T2")],
        203: [row("09:30", "PROC-203", "T3")],
        204: [row("10:30", "PROC-204", "T4")],
        105: [row("07:10", "PROC-105", "S1"), row("09:20", "PROC-105", "S2")]}

# (g) same serials as (a), spread over two lines and two shifts.
DATA_G = {101: [row("07:10", "PROC-101", "S1", "L1"), row("09:20", "PROC-101", "S2", "L1")],
          102: [row("15:10", "PROC-102", "S1", "L2"), row("17:40", "PROC-102", "S3", "L2")],
          103: [row("08:00", "PROC-103", "S4", "L1")],
          104: []}


class Env:
    """Fake MES / KG / catalogue / clock for D.chay(), as in test_e935.
    The fake fetch returns only the rows of the requested processPks
    (one process per fetch) and records every requested processPk."""

    def __init__(self, data, lich=None, index=None):
        self.data = data
        self.lich = lich
        self.index = index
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

    def run(self, args, locale="vi", doi_tuong=None, text=None):
        svc = get_oee_service()
        sv = (svc._fetch_all, svc.lich_hom_nay, D._cong_doan, _dw.kg_index,
              thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen, gio_vn.bay_gio,
              time_expressions.find)
        svc._fetch_all, svc.lich_hom_nay, D._cong_doan = self.fetch, self.lich_hom_nay, self.cong_doan
        _dw.kg_index = self.kg_index
        thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen = self.nap, self.co_quyen
        gio_vn.bay_gio = lambda now=None: BAY_GIO if now is None else sv[6](now)
        time_expressions.find = lambda t, today=None: {"from": "2026-10-19", "to": "2026-10-19",
                                                        "key": "time_window", "gio_tu": "19:04", "gio_den": "20:04"}
        try:
            khung = {"doi_tuong": doi_tuong or [{"nguyen_van": "TMS-026", "loai": "tram"}]}
            plan = {"filters": {"factoryCode": "TMS"}, "args": dict(args or {}), "text": text or CAU_TRAM,
                    "locale": locale, "khung": khung}
            from app.adapters import auth_plan as _ap
            khai = _ap.nguoi_hoi({"mes_token": "tok-gia"})
            with khai:
                return asyncio.run(D.chay(plan))
        finally:
            (svc._fetch_all, svc.lich_hom_nay, D._cong_doan, _dw.kg_index,
             thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen, gio_vn.bay_gio,
             time_expressions.find) = sv


def _detail(chat):
    """Machine detail rows of the answer as {code: count}."""
    out = {}
    for ln in chat.splitlines():
        if ln.startswith("\u2022 ") and ": " in ln and "serial" in ln:
            code, rest = ln[2:].split(": ", 1)
            out[code.strip()] = int(rest.split()[0])
    return out


def _total_line(chat):
    # The first line is the frame sentence (mo_ta_khung_sang); the total
    # sentence is the first line mentioning serials.
    for ln in chat.splitlines():
        if "serial" in ln or "시리얼" in ln:
            return ln
    return ""


# (a) station TMS-026, 4 machines, S1 through two machines.
_env = Env(DATA, LICH_2CA, KG)
_r = _env.run({"bat_dau": "dau_ca", "ket_thuc": "bay_gio"})
check("a total: DISTINCT union is 4, not the row sum 5",
      _r["rows"][0]["so_serial"] == 4, _r["rows"])
check("a total: rows carry the station code, not one machine",
      _r["rows"][0]["may"] == "TMS-026", _r["rows"])
check("a detail: 4 rows (2, 2, 1, 0)",
      _detail(_r["chat_text"]) == {"ENV-CASE-0001-0002": 2, "ENV-CASE-0002-0001": 2,
                                  "TMS-026-0001": 1, "TMS-042-0002": 0}, _r["chat_text"])
check("a detail: exactly 4 detail rows (a duplicated machine would add one)",
      sum(1 for ln in _r["chat_text"].splitlines() if ln.startswith("\u2022 ")) == 4, _r["chat_text"])
check("a fetches: one per distinct process (4)",
      _env.fetch_calls == 4, _env.fetch_calls)
check("a fetches: all four processes requested",
      set(_env.fetch_pks) == {"FAC01-101", "FAC01-102", "FAC01-103", "FAC01-104"}, _env.fetch_pks)
check("a sentence: station name, code and machine count in the total line",
      "Dispense thermal paste 1" in _total_line(_r["chat_text"])
      and "TMS-026" in _total_line(_r["chat_text"]) and "4 máy" in _total_line(_r["chat_text"]),
      _total_line(_r["chat_text"]))
check("a sentence: no machine code in the total line",
      all(code not in _total_line(_r["chat_text"]) for code in
          ["ENV-CASE-0001-0002", "ENV-CASE-0002-0001", "TMS-026-0001", "TMS-042-0002"]),
      _total_line(_r["chat_text"]))
check("a sentence: total counts the shared serial once",
      "**4** serial" in _r["chat_text"], _r["chat_text"])
check("h vi: overlap note appears when total 4 < row sum 5",
      "(Trong đó 1 serial qua >=2 máy của trạm, chỉ tính 1 lần.)" in _r["chat_text"], _r["chat_text"])

# (b) station TMS-021, one edge duplicated in the KG.
_env = Env(DATA, LICH_2CA, KG)
_r = _env.run({"bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
              doi_tuong=[{"nguyen_van": "TMS-021", "loai": "tram"}],
              text="tram TMS-021 hom nay co bao nhieu so serial len he thong")
check("b total: 4 distinct serials", _r["rows"][0]["so_serial"] == 4, _r["rows"])
check("b fetches: duplicated edge fetches its machine once (4, not 5)",
      _env.fetch_calls == 4, _env.fetch_calls)
check("b detail: 4 rows, one per distinct machine",
      _detail(_r["chat_text"]) == {"TMS-013-0002": 1, "TMS-021-0001": 1,
                                  "TMS-021-0002": 1, "TMS-021-0003": 1}, _r["chat_text"])
check("b detail: exactly 4 detail rows (a duplicated edge would add one)",
      sum(1 for ln in _r["chat_text"].splitlines() if ln.startswith("\u2022 ")) == 4, _r["chat_text"])

# (b2) same machine code under TWO node ids: the resolver dedupes by
# (type, id), so both nodes reach _eq — only giai_may's own dedupe
# by code keeps the machine from counting twice.
def _kg_with_dup_node():
    import copy
    kg2 = copy.deepcopy(KG)
    kg2["nodes"].append(_node("equipment", 299, "TMS-013-0002", "TMS-013-0002"))
    kg2["edges"].append({"rel": "chua", "src_type": "work_station", "src_id": 2,
                         "dst_type": "equipment", "dst_id": 299})
    return kg2


_env = Env(DATA, LICH_2CA, _kg_with_dup_node())
_r = _env.run({"bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
              doi_tuong=[{"nguyen_van": "TMS-021", "loai": "tram"}],
              text="tram TMS-021 hom nay co bao nhieu so serial len he thong")
check("b2 total: 4 distinct serials", _r["rows"][0]["so_serial"] == 4, _r["rows"])
check("b2 fetches: duplicated node fetches its machine once (4, not 5)",
      _env.fetch_calls == 4, _env.fetch_calls)
check("b2 detail: 4 rows, one per distinct machine",
      _detail(_r["chat_text"]) == {"TMS-013-0002": 1, "TMS-021-0001": 1,
                                  "TMS-021-0002": 1, "TMS-021-0003": 1}, _r["chat_text"])
check("b2 detail: exactly 4 detail rows (a duplicated node would add one)",
      sum(1 for ln in _r["chat_text"].splitlines() if ln.startswith("\u2022 ")) == 4, _r["chat_text"])

# (c) station TMS-099, 1 machine: same total as the machine asked directly.
_env = Env(DATA, LICH_2CA, KG)
_r = _env.run({"bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
              doi_tuong=[{"nguyen_van": "TMS-099", "loai": "tram"}],
              text="tram TMS-099 hom nay co bao nhieu so serial len he thong")
check("c station total equals the single machine total (2)",
      _r["rows"][0]["so_serial"] == 2, _r["rows"])
check("c station: 1 fetch", _env.fetch_calls == 1, _env.fetch_calls)
check("c station: total line names the station, not the machine",
      "trạm **TMS-099 (TMS-099, 1 máy)**" in _total_line(_r["chat_text"]), _total_line(_r["chat_text"]))
check("h station 1 machine: no overlap note",
      "qua >=2 máy" not in _r["chat_text"], _r["chat_text"])
_env = Env(DATA, LICH_2CA, KG)
_rm = _env.run({"bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
               doi_tuong=[{"nguyen_van": "TMS-099-0001", "loai": "may"}],
               text="may TMS-099-0001 hom nay co bao nhieu so serial len he thong")
check("c machine total equals the station total (2)",
      _rm["rows"][0]["so_serial"] == _r["rows"][0]["so_serial"], _rm["rows"])
check("c machine: 1 fetch", _env.fetch_calls == 1, _env.fetch_calls)

# (d) base answer for one machine node, captured on base commit
# 6bdce17d5ba1 (service patch stashed, /tmp/probe_e937_d.py).
BASE_D_CHAT = ('Khung đã dùng: từ 06:00 (đầu ca đầu tiên hôm nay — Ca 1 theo lịch MES) đến 21:00.\n'
               'Có **1** serial lên hệ thống trên máy **TMS-026-0001 (TMS-026-0001)**, từ 06:00 đến 21:00 ngày 19/10/2026 (không tính đúng 21:00).\n'
               'Cách đếm: số nhãn serial khác nhau\n'
               'Lấy từ MES lúc 21:00 (bộ nhớ đệm tối đa vài phút).\n'
               'Nguồn: theo kết quả sản xuất ghi nhận (có thể lệch số máy đếm).')
BASE_D_ROWS = [{'may': 'TMS-026-0001', 'ngay': '2026-10-19', 'gio_tu': '06:00',
                'gio_den': '21:00', 'so_serial': 1, 'so_luot': 1, 'manual_dong': 0, 'manual_qty': 0}]


# (d) one machine node: the old answer, byte for byte.
_env = Env(DATA, LICH_2CA, KG)
_r = _env.run({"bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
              doi_tuong=[{"nguyen_van": "TMS-026-0001", "loai": "may"}], text=CAU_MAY)
check("d machine total is 1 (only its own scans)",
      _r["rows"][0]["so_serial"] == 1, _r["rows"])
check("d machine: rows carry the machine code",
      _r["rows"][0]["may"] == "TMS-026-0001", _r["rows"])
check("d machine: 1 fetch for its own process",
      _env.fetch_calls == 1 and _env.fetch_pks == ["FAC01-103"], _env.fetch_pks)
check("d machine: total line names the machine as before",
      "trên máy **TMS-026-0001 (TMS-026-0001)**" in _total_line(_r["chat_text"]),
      _total_line(_r["chat_text"]))
check("d machine: no station detail rows",
      _detail(_r["chat_text"]) == {}, _r["chat_text"])
check("d machine: chat byte-identical to base",
      _r["chat_text"] == BASE_D_CHAT, _r["chat_text"])
check("d machine: rows byte-identical to base",
      _r["rows"] == BASE_D_ROWS, _r["rows"])

# (f) the station answer in vi/en/ko: station named, no raw placeholder,
# total line is never 'machine <station name>'.
_env = Env(DATA, LICH_2CA, KG)
_r = _env.run({"bat_dau": "dau_ca", "ket_thuc": "bay_gio"})
check("f vi: no raw placeholder", "%(" not in _r["chat_text"], _r["chat_text"])
check("f vi: total line is not 'máy <station name>'",
      "máy TMS-026" not in _r["chat_text"], _total_line(_r["chat_text"]))
for _loc in ("en", "ko"):
    _env = Env(DATA, LICH_2CA, KG)
    _r = _env.run({"bat_dau": "dau_ca", "ket_thuc": "bay_gio"}, locale=_loc)
    check("f %s: station named in the total line" % _loc,
          "Dispense thermal paste 1" in _total_line(_r["chat_text"])
          and "TMS-026" in _total_line(_r["chat_text"]), _total_line(_r["chat_text"]))
    check("f %s: no raw placeholder" % _loc,
          "%(" not in _r["chat_text"], _r["chat_text"])
    check("f %s: total line is not 'machine <station name>'" % _loc,
          "machine TMS-026" not in _r["chat_text"] and "설비 TMS-026" not in _r["chat_text"],
          _total_line(_r["chat_text"]))
    check("f %s: no machine code in the total line" % _loc,
          all(code not in _total_line(_r["chat_text"]) for code in
              ["ENV-CASE-0001-0002", "ENV-CASE-0002-0001", "TMS-026-0001", "TMS-042-0002"]),
          _total_line(_r["chat_text"]))
    _overlap = {"en": "(Of these, 1 serials passed through 2+ machines of the station and are counted once.)",
                "ko": "(이 중 1개 시리얼은 스테이션 내 2대 이상 설비를 거쳐 한 번만 집계되었습니다.)"}[_loc]
    check("h %s: overlap note appears" % _loc,
          _overlap in _r["chat_text"], _r["chat_text"])
    if _loc == "ko":
        check("f ko: no Latin 'station' in the answer",
              "station" not in _r["chat_text"], _r["chat_text"])

# (g) group_by on the station: each group counts DISTINCT over ALL machines.
LICH_2LINE = lich_entry(NGAY, [seg("L1", "Ca 1", "06:00", "14:00"),
                               seg("L1", "Ca 2", "14:00", "22:00"),
                               seg("L2", "Ca 1", "06:00", "14:00"),
                               seg("L2", "Ca 2", "14:00", "22:00")])
_env = Env(DATA_G, LICH_2LINE, KG)
_r = _env.run({"bat_dau": "dau_ca", "ket_thuc": "bay_gio", "group_by": ["line"]})
check("g line: rows L1=3 L2=2 over all machines",
      sorted((x["line"], x["so_serial"]) for x in _r["rows"]) == [("L1", 3), ("L2", 2)], _r["rows"])
check("g line: total still counts S1 once (4)",
      "**4** serial" in _r["chat_text"], _r["chat_text"])
check("g line: 4 fetches", _env.fetch_calls == 4, _env.fetch_calls)
_env = Env(DATA_G, LICH_2LINE, KG)
_r = _env.run({"bat_dau": "dau_ca", "ket_thuc": "bay_gio", "group_by": ["shift"]})
check("g shift: rows Ca 1=3 Ca 2=2 over all machines",
      sorted((x.get("shift"), x["so_serial"]) for x in _r["rows"]) == [("Ca 1", 3), ("Ca 2", 2)], _r["rows"])
check("g shift: total still counts S1 once (4)",
      "**4** serial" in _r["chat_text"], _r["chat_text"])
check("g shift: rows add up to more than the total (shared S1)",
      sum(x["so_serial"] for x in _r["rows"]) == 5, _r["rows"])
check("g shift: 4 fetches, 1 calendar read",
      _env.fetch_calls == 4 and _env.lich_calls == 1, (_env.fetch_calls, _env.lich_calls))
_env = Env(DATA_G, LICH_2LINE, KG)
_r = _env.run({"bat_dau": "dau_ca", "ket_thuc": "bay_gio", "group_by": ["line", "shift"]})
check("g line+shift: rows per line per shift",
      sorted((x.get("line"), x.get("shift"), x["so_serial"]) for x in _r["rows"])
      == [("L1", "Ca 1", 3), ("L2", "Ca 2", 2)], _r["rows"])
check("g line+shift: total still counts S1 once (4)",
      "**4** serial" in _r["chat_text"], _r["chat_text"])

if fails:
    print("SAI %d/%d" % (fails, total))
else:
    print("DAT %d/%d" % (total, total))
print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)
