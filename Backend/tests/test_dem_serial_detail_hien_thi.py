# -*- coding: utf-8 -*-
"""KHOAN-LIET-KE-SERIAL-P2-SUA-V1 — dem_serial detail display: schema, labels,
cut sentence, JSON flag and the frame date (0 LLM / MES / DB).

Checks (hand-written stub rows, 0 MES / 0 LLM):
  * tools.yaml: dem_serial carries extra.detail (same style as san_luong) and
    its contract still has 3-4 sentences, the 4th naming the detail flag.
  * select_schema: the dem_serial branch of the single-kind schema has
    detail boolean|null; the select schema branch has detail boolean.
  * _validate keeps a hand-written detail=true/"true"/"yes"/"1" and drops
    detail=false/None.
  * columns: the six detail keys (serial, scan_time, model, po, line,
    station) have labels in vi/en/ko; nhan_cot maps them all.
  * soan_tra_loi adds the existing tk_bi_cat sentence (n=TRAN_CHI_TIET)
    iff kq carries bi_cat_chi_tiet, in all three locales; without the flag
    the text is byte-identical to the old count summary.
  * chay() with detail=true and more rows than TRAN_CHI_TIET: 1000 rows,
    bi_cat_chi_tiet True, chat_text carries the tk_bi_cat sentence with
    n=TRAN_CHI_TIET; monkeypatching TRAN_CHI_TIET=3 moves the sentence to
    n=3 (a hard-coded 1000 fails this case).
  * build_blocks on the detail rows has a table block whose columns carry
    the six labels; history._blocks_hien_thi replays the stored blocks
    with the same table block (columns + rows).
  * /analyze with a dem_serial ticket carrying detail=true: the JSON
    carries planner_result.truncated_detail only when cut, and the
    chat_text frame header still carries the counted date (2026-10-19)
    when the rows are detail rows (the header is where lap_payload folds
    _phan_tl); without detail the JSON is the old summary shape with no
    truncated flag and the chat still reports the count.
Run: python tests/test_dem_serial_detail_hien_thi.py (from Backend).
"""
import asyncio
import json
import os
import re
import sys
import types
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
# NOTE: no sys.stdout re-wrap here — the /analyze harness (test_dinh_tuyen_chung head)
# installs its own wrapper, and a second wrapper over the same buffer gets closed by it.

# groq_keys.py is absent from this tree (no key is ever copied here): stub
# the module in sys.modules before any app import touches it.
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
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
sys.modules.setdefault("app.ai.groq_keys", _stub)

import yaml  # noqa: E402

from app import columns  # noqa: E402
from app import history  # noqa: E402
from app.adapters import dem_serial_service as D  # noqa: E402
from app.adapters.oee_service import _Rows, get_oee_service  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import select_schema as ss  # noqa: E402
from app.planner import thuc_the, time_expressions  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.response_blocks import build_blocks  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


VN = timezone(timedelta(hours=7))
HOM_NAY = date(2026, 10, 19)
BAY_GIO = datetime(2026, 10, 19, 21, 0, tzinfo=VN)


def row(utc, qty=1, serial=None, **kw):
    r = {"factoryCode": "FAC01", "process": "AIRLEAK1", "serialQty": qty, "productionTime": utc,
         "actualDate": "2026-10-19", "modelCode": "M1", "prodOrderNo": "PO1", "lineCode": "CA01",
         "workstation": "WS1"}
    if serial is not None:
        r["serialNo"] = serial
    r.update(kw)
    return r


DM = [{"equipment_code": "TMS-029-0001", "equipment_name": "CAS01-110 (Air Leak Test)",
       "equipment_class_name": "Air Leak Tester", "line_id": 1, "state": "RUNNING"}]
CAU = "may airleak test 1 tu luc 19h04 den 20h04 co bao nhieu so serial len he thong"


class Env:
    def __init__(self, data):
        self.data, self.calls = data, []

    async def fetch(self, factory, path, params, token=None):
        self.calls.append((factory, path, dict(params), token))
        return _Rows(self.data)

    async def cong_doan(self, fac, ma):
        return {"process_id": 77, "so_may": 1}

    async def nap(self, fac):
        return [dict(x, factory="FAC01") for x in DM]

    async def co_quyen(self, fac, args=None):
        return []

    def run(self, args=None, token="tok-gia"):
        svc = get_oee_service()
        sv = (svc._fetch_all, D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen,
              gio_vn.bay_gio, time_expressions.find)
        svc._fetch_all, D._cong_doan = self.fetch, self.cong_doan
        thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen = self.nap, self.co_quyen
        gio_vn.bay_gio = lambda now=None: BAY_GIO if now is None else sv[4](now)
        time_expressions.find = lambda t, today=None: {"from": "2026-10-19", "to": "2026-10-19", "key": "time_window",
                                                       "gio_tu": "19:04", "gio_den": "20:04"}
        try:
            # E300: the window and the machine now arrive as a real ticket (args +
            # khung.doi_tuong), not through the time_expressions.find stub (B4
            # removed that fallback) or by scanning the question text (DEM-SERIAL
            # removed that path). Expectations below are unchanged.
            _args = {"gio_tu": "19:04", "gio_den": "20:04", "ngay": "2026-10-19"}
            _args.update(args or {})
            plan = {"filters": {"factoryCode": "TMS"}, "args": _args, "text": CAU, "locale": "vi",
                    "khung": {"doi_tuong": [{"nguyen_van": "airleak test 1", "loai": "may"}]}}
            from app.adapters import auth_plan as _ap
            khai = _ap.nguoi_hoi({"mes_token": token})
            with khai:
                return asyncio.run(D.chay(plan))
        finally:
            (svc._fetch_all, D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen,
             gio_vn.bay_gio, time_expressions.find) = sv


DATA = [row("2026-10-19T12:20:00Z", serial="S1"), row("2026-10-19T12:10:00Z", serial="S2"),
        row("2026-10-19T12:15:00Z", serial="S1")]

# ---- 1. tools.yaml: extra.detail + contract ----
HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
DOC = yaml.safe_load(open(os.path.join(BACKEND, "app", "config", "tools.yaml"), encoding="utf-8"))
DEM = [t for t in DOC["tools"] if t["name"] == "dem_serial"][0]
check("1 dem_serial carries extra.detail", isinstance(DEM.get("extra"), dict) and "detail" in DEM["extra"],
      DEM.get("extra"))
_sent = [s.strip() for s in re.split(r"(?<=[.!?])\s+", DEM["contract"].strip()) if s.strip()]
check("1 contract still has 3-4 sentences", 3 <= len(_sent) <= 4, len(_sent))
check("1 fourth sentence names the detail flag", "detail" in _sent[3].lower(), _sent[3][:80])
check("1 contract names the 1000-row cap", "1000" in DEM["contract"], DEM["contract"][-120:])
print("contract block: full-doc %d chars, default %d chars" % (len(ts.tool_contract_block(DOC)), len(ts.tool_contract_block())))
print("dem_serial contract: %d chars (base 438)" % len(DEM["contract"]))


def _find_detail(node):
    if isinstance(node, dict):
        props = node.get("properties")
        if isinstance(props, dict) and "detail" in props:
            return props["detail"]
        for v in node.values():
            r = _find_detail(v)
            if r is not None:
                return r
    elif isinstance(node, list):
        for v in node:
            r = _find_detail(v)
            if r is not None:
                return r
    return None


# ---- 2. schema: dem_serial branch carries detail ----
_doc1 = {"tools": [DEM], "common_args": DOC.get("common_args") or {}}
_sk = ss.build_single_kind_schema(_doc1)
_det = _find_detail(_sk)
_types = sorted(t.get("type") for t in ((_det or {}).get("anyOf") or []) if isinstance(t, dict))
check("2 single-kind dem_serial schema: detail boolean|null", _det is not None and _types == ["boolean", "null"], _det)
_sel = ss.build_select_schema(_doc1)
check("2 select schema dem_serial branch: detail boolean", _find_detail(_sel) == {"type": "boolean"},
      _find_detail(_sel))
print("single-kind schema chars (dem_serial only): %d" % len(json.dumps(_sk, ensure_ascii=False)))

# ---- 3. _validate: hand-written detail kept / dropped ----
CTX = {"factory_code": "FAC01"}
for _val, _want in ((True, True), ("true", True), ("yes", True), ("1", True), (False, None), (None, None)):
    _p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01", "detail": _val},
                       "missing": ["may"]}, CTX, {"doi_tuong": []}) or {}
    check("3 _validate detail %r -> %r" % (_val, _want), (_p.get("args") or {}).get("detail") is _want,
          _p.get("args"))

# ---- 4. labels: six detail keys x three locales ----
EXPECTED = {
    "serial": ("Serial", "Serial", "\uC2DC\uB9AC\uC5BC"),
    "scan_time": ("Gi\u1EDD qu\u00E9t", "Scan time", "\uC2A4\uCE94 \uC2DC\uAC04"),
    "po": ("PO", "PO", "PO"),
    "station": ("Tr\u1EA1m", "Station", "\uC2A4\uD14C\uC774\uC158"),
    "model": ("Model", "Model", "\uBAA8\uB378"),
    "line": ("Line", "Line", "\uB77C\uC778"),
}
DETAIL_ROWS = [{"serial": "S1", "scan_time": "19:10:00", "model": "M1", "po": "PO1", "line": "CA01",
                "station": "WS1"}]
for _lc, _i in (("vi", 0), ("en", 1), ("ko", 2)):
    for _k, _v in EXPECTED.items():
        check("4 label %s/%s" % (_k, _lc), columns.nhan(_k, _lc) == _v[_i], columns.nhan(_k, _lc))
    _nc = columns.nhan_cot(DETAIL_ROWS, _lc)
    check("4 nhan_cot covers the six detail keys (%s)" % _lc, set(_nc) == set(EXPECTED), _nc)

# ---- 5. soan_tra_loi: tk_bi_cat iff bi_cat_chi_tiet ----
BASE_KQ = dict(so_serial=5, so_luot=5, co_nhan=False, trung=0, khong_nhan=0, manual_dong=0, manual_qty=0,
                bo_dong=0, ngay=date(2026, 12, 31), gio_tu="19:04", gio_den="20:04", may_ma="TMS-029-0001",
                may_ten="CAS01-110", so_may=1, bi_cat=False, chua_het_khung=False, lay_luc="21:00")
for _lc in ("vi", "en", "ko"):
    _plain = D.soan_tra_loi(dict(BASE_KQ), _lc)
    _cut = D.soan_tra_loi(dict(BASE_KQ, bi_cat_chi_tiet=True), _lc)
    _want = ktl.cau("tk_bi_cat", _lc, n=D.TRAN_CHI_TIET)
    check("5 soan adds tk_bi_cat when cut (%s)" % _lc, _want in _cut, _cut)
    check("5 soan without the flag is the old text (%s)" % _lc,
          _want not in _plain and _cut.replace("\n" + _want, "", 1) == _plain, (_plain, _cut))
check("5 tk_bi_cat sentence uses TRAN_CHI_TIET, not a hard-coded 1000",
      "1000" not in ktl.cau("tk_bi_cat", "vi", n=3) and "3" in ktl.cau("tk_bi_cat", "vi", n=3))


# ---- 6. chay(): cut sentence follows TRAN_CHI_TIET; no-detail identity ----
_big = []
for _i in range(1005):
    _phut, _giay = divmod(_i, 60)
    _big.append(row("2026-10-19T12:%02d:%02dZ" % (4 + _phut % 56, _giay), serial="S%04d" % _i))
_r10 = Env(_big).run(args={"detail": True})
check("6 cut: 1000 rows + flag", len(_r10["rows"]) == 1000 and _r10.get("bi_cat_chi_tiet") is True,
      (len(_r10["rows"]), _r10.get("bi_cat_chi_tiet")))
check("6 cut: chat_text carries tk_bi_cat n=1000",
      ktl.cau("tk_bi_cat", "vi", n=1000) in _r10["chat_text"], _r10["chat_text"][-200:])
check("6 cut: detail result carries the counted date", _r10.get("ngay") == "2026-10-19", _r10.get("ngay"))
_small5 = [row("2026-10-19T12:%02d:00Z" % (10 + _i), serial="T%d" % _i) for _i in range(5)]
_old_cap = D.TRAN_CHI_TIET
try:
    D.TRAN_CHI_TIET = 3
    _r3 = Env(_small5).run(args={"detail": True})
    check("6 TRAN_CHI_TIET=3: 3 rows + flag", len(_r3["rows"]) == 3 and _r3.get("bi_cat_chi_tiet") is True,
          (len(_r3["rows"]), _r3.get("bi_cat_chi_tiet")))
    check("6 TRAN_CHI_TIET=3: sentence says 3, not 1000",
          ktl.cau("tk_bi_cat", "vi", n=3) in _r3["chat_text"]
          and ktl.cau("tk_bi_cat", "vi", n=1000) not in _r3["chat_text"], _r3["chat_text"][-200:])
finally:
    D.TRAN_CHI_TIET = _old_cap
check("6 cap restored", D.TRAN_CHI_TIET == _old_cap, D.TRAN_CHI_TIET)
_r8d = Env(DATA).run(args={"detail": True})
_r8n = Env(DATA).run()
check("6 uncut detail: chat_text equals the count run", _r8d["chat_text"] == _r8n["chat_text"], _r8d["chat_text"])
check("6 uncut detail: no cut sentence", ktl.cau("tk_bi_cat", "vi", n=D.TRAN_CHI_TIET) not in _r8d["chat_text"])
check("6 no detail: summary shape only", set(_r8n.keys()) == {"chat_text", "rows"} and _r8n["rows"][0].get("ngay") == "2026-10-19", _r8n)

# ---- 7. build_blocks + history replay ----
DETAIL2 = [{"serial": "S2", "scan_time": "19:10:00", "model": "M1", "po": "PO1", "line": "CA01", "station": "WS1"},
            {"serial": "S1", "scan_time": "19:15:00", "model": "M1", "po": "PO1", "line": "CA01", "station": "WS1"}]
for _lc, _i in (("vi", 0), ("en", 1), ("ko", 2)):
    _resp = {"decision": {"mode": "table", "viz": "table", "target": None, "entity": "serial_count",
                          "filters": {"factoryCode": "TMS"}},
             "planner_result": {"data": DETAIL2, "count": 2}, "chat_text": "count 2", "session_id": "sid-gia"}
    _blocks = build_blocks(_resp, _lc)
    _tables = [b for b in _blocks if b.get("type") == "table"]
    check("7 build_blocks has one table block (%s)" % _lc, len(_tables) == 1, [b.get("type") for b in _blocks])
    if len(_tables) == 1:
        _cols = {c["key"]: c["label"] for c in _tables[0]["columns"]}
        check("7 table columns carry the six labels (%s)" % _lc,
              _cols == {k: EXPECTED[k][_i] for k in EXPECTED}, _cols)
        check("7 table rows are the detail rows (%s)" % _lc, _tables[0]["rows"] == DETAIL2, _tables[0]["rows"])
        _replayed = history._blocks_hien_thi("count 2", {"blocks": _blocks}, _lc)
        _rt = [b for b in _replayed if b.get("type") == "table"]
        check("7 history replay keeps the table block (%s)" % _lc,
              len(_rt) == 1 and _rt[0] == _tables[0], _rt)


# ---- 8. /analyze: JSON flag + frame date (DTC harness, like test_liet_ke_serial 11) ----
HERE_T = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE_T)
SRC = open(os.path.join(HERE_T, "test_dinh_tuyen_chung.py"), encoding="utf-8").read()
CUT = SRC.index("logging.disable(logging.NOTSET)")
NS = {"__name__": "dtc_detail", "__file__": os.path.join(HERE_T, "test_dinh_tuyen_chung.py")}
exec(compile(SRC[:CUT], "test_dinh_tuyen_chung(phan dau)", "exec"), NS)  # noqa: S102
import _fake_selector as fs  # noqa: E402

install8, restore8, ask8 = NS["install"], NS["restore"], NS["ask"]
TestClient8, appmod8 = NS["TestClient"], NS["appmod"]
# The accented question, as in test_liet_ke_serial section 11: the /analyze
# frame is derived from the question text, so the accented form is used here.
CAU8 = "m\u00E1y airleak test 1 t\u1EEB l\u00FAc 19h04 \u0111\u1EBFn 20h04 c\u00F3 bao nhi\u00EAu s\u1ED1 serial l\u00EAn h\u1EC7 th\u1ED1ng"


# NOTE (section 8): is_factory_code("TMS") is False on this machine (the
# configured factory codes include FAC01, not TMS), so the request context
# factoryCode TMS is dropped and the turn would ask the factory back. The
# saved context carries factory_code FAC01 instead, which the turn gate
# and the dem_serial branch both resolve through _resolve_turn_factory.
def analyze(plan_data, data_rows, sid, saved=None):
    import logging
    logging.disable(logging.CRITICAL)
    install8()
    svc = get_oee_service()
    sv = (svc._fetch_all, D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen, gio_vn.bay_gio)

    async def fetch8(self_or_f, *a, **k):
        return _Rows(data_rows)

    async def cong_doan8(fac, ma):
        return {"process_id": 77, "so_may": 1}

    async def nap8(fac):
        return [dict(x, factory="FAC01") for x in DM]

    async def co_quyen8(fac, args=None):
        return []

    svc._fetch_all = lambda *a, **k: fetch8(None, *a, **k)
    D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen = cong_doan8, nap8, co_quyen8
    gio_vn.bay_gio = lambda now=None: BAY_GIO if now is None else sv[4](now)
    try:
        fs.install(lambda q: plan_data if q == CAU8 else None)
        client = TestClient8(appmod8.app, raise_server_exceptions=False)
        ctx = appmod8.context_manager
        goc_luu = ctx.save_message

        async def luu(**kw):
            return None

        ctx.save_message = luu
        try:
            return ask8(client, CAU8, None, sid, saved=saved)
        finally:
            ctx.save_message = goc_luu
    finally:
        svc._fetch_all, D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen, gio_vn.bay_gio = sv
        restore8()


# E300 (E312): the canned ticket carries the window as a trong_ngay frame
# and the machine as khung.doi_tuong, like test_liet_ke_serial section 11;
# the service no longer reads either from the question text.
def _plan8(args):
    return fs.data("dem_serial", args, period={
        "kieu": "trong_ngay", "nguyen_van": "tu luc 19h04 den 20h04",
        "ngay": {"vi_tri": "nay"},
        "bat_dau": "gio", "gio_bat_dau_nguyen_van": "19h04",
        "ket_thuc": "gio", "gio_ket_thuc_nguyen_van": "20h04"},
        doi_tuong=[{"nguyen_van": "airleak test 1", "loai": "may"}])



_code_c, _b_c = analyze(_plan8({"detail": True}), _big, "dt-cut", {"factory_code": "FAC01"})
_pr_c = _b_c.get("planner_result") or {}
check("8 /analyze cut: 200 + 1000 detail rows", _code_c == 200 and len(_pr_c.get("data") or []) == 1000,
      (_code_c, len(_pr_c.get("data") or [])))
check("8 /analyze cut: planner_result.truncated_detail is True", _pr_c.get("truncated_detail") is True, _pr_c)
check("8 /analyze cut: chat_text carries tk_bi_cat n=1000",
      ktl.cau("tk_bi_cat", "vi", n=1000) in str(_b_c.get("chat_text") or ""), str(_b_c.get("chat_text") or "")[-200:])
# _phan_tl is folded into the chat_text frame header by lap_payload, so the
# counted date is checked in the chat text. This is a parity check (the date
# is also in the service text on base); the _ngay_ds fix itself is pinned
# at service level in section 6, where the detail result gains "ngay".
_txt_c = str(_b_c.get("chat_text") or "")
check("8 /analyze cut: chat_text frame header carries the counted date",
      "2026-10-19" in _txt_c or "19/10/2026" in _txt_c, _txt_c[:200])
_code_u, _b_u = analyze(_plan8({"detail": True}), DATA, "dt-uncut", {"factory_code": "FAC01"})
_pr_u = _b_u.get("planner_result") or {}
check("8 /analyze uncut detail: 2 rows, no truncated flag", _code_u == 200 and len(_pr_u.get("data") or []) == 2
      and "truncated_detail" not in _pr_u, (_code_u, _pr_u))
_code_n, _b_n = analyze(_plan8({}), DATA, "dt-nodetail", {"factory_code": "FAC01"})
_pr_n = _b_n.get("planner_result") or {}
# The canned plan carries the trong_ngay period (19:04-20:04 today), so the
# /analyze frame and the summary row's window follow it; the window itself is
# also covered by the service-level checks in section 6.
_row_n = (_pr_n.get("data") or [{}])[0] if isinstance(_pr_n.get("data"), list) else {}
check("8 /analyze no detail: summary row only, no truncated flag",
      _code_n == 200 and len(_pr_n.get("data") or []) == 1 and _row_n.get("may") == "TMS-029-0001"
      and _row_n.get("ngay") == "2026-10-19" and _row_n.get("so_serial") == 2 and _row_n.get("so_luot") == 3
      and _row_n.get("manual_dong") == 0 and _row_n.get("manual_qty") == 0 and "truncated_detail" not in _pr_n,
      (_code_n, _pr_n))
_txt_n = str(_b_n.get("chat_text") or "")
check("8 /analyze no detail: chat_text still reports the count 2", "**2**" in _txt_n, _txt_n[:200])
check("8 /analyze no detail: chat_text frame header carries the date",
      "2026-10-19" in _txt_n or "19/10/2026" in _txt_n, _txt_n[:200])

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)

