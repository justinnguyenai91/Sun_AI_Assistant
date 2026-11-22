# -*- coding: utf-8 -*-
"""KHOAN-E970-M3-HAI-KY-ADAPTER-V1 (GS E970 / GS E971): the adapter half
of the two-period work (report docs/phien/BAO-KHOANH-E966.md, part (B)).

Drives the REAL chain on the 13 real LLM tickets of
docs/phien/PHIEU-THAT-E966.json (loaded as-is, never rewritten):
ticket_adapter.to_legacy_obj -> hieu_cau.kiem_khung -> reconcile_with_text
with the ContextVars khung_luot / thoi_gian_luot set exactly as
tool_selector.select sets them (tool_selector.py:4686), plus /analyze
runs whose plan comes from that chain and whose fake MES records every
(from, to) it receives; the split itself is checked in the answer rows
(group_by travels in the planner params, not the HTTP params). No real
LLM / MES. Today is fixed at
2026-12-31 through the gio_vn.hom_nay hook.

Expected, by hand from H34 / H61 / H66 and GS E971:
- cases 0, 3, 7 (two linked months, empty chia_theo): one range
  2026-07-01..08-31 split by month, not by line;
- case 5 (two linked quarters, empty chia_theo): one range
  2026-04-01..09-30 split by quarter;
- case 10 (Korean linked months in a khoang ticket whose month field
  restates the cluster): one range 2026-07-01..08-31 split by month;
- case 12 (Korean disjoint months 9 and 6, month field / year field
  restating the cluster): plan hai_ky with the 2 single months;
- cases 2, 9 keep their root hai_ky; cases 4, 8 keep their root merged
  range split by month (the ticket itself carries chia_theo=[month]);
- cases 1, 6, 11 depend on M4 E962 (khung_dao / doi_moc /
  is_compare_gap): their current state is PRINTED, not pinned.
Self-written tickets (marked as such where they appear): the ky_lich
listed-years pair of brief item (3), a single-period ticket, a merged
ticket carrying its own chia_theo, and a true-stray ticket.
Hangul reaches this file only through the loaded JSON; Vietnamese text
below uses unicode escapes.

Run: python tests/test_e970_hai_ky_adapter.py (from Backend).
"""
import copy
import datetime as _dt
import io
import json
import os
import sys
import types as _types

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-e970", "RATE_LIMIT": "100000",
       "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
       "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
       "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083"}),
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
       "EXTERNAL_API_TOKEN": "tok-e970", "DATABASE_ENABLED": "false",
       "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/khong_co"}
os.environ.update(ENV)
_stub = _types.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: False


async def _nope(*a, **k):
    raise RuntimeError("e970: Groq must not be called")


def _nope_sync(*a, **k):
    raise RuntimeError("e970: Groq must not be called")


_stub.chat_async = _nope
_stub.chat_sync = _nope_sync
_stub.soonest_wait = lambda: 0.0
_stub.status = lambda: {}
_stub.keys_overview = lambda: []
sys.modules["app.ai.groq_keys"] = _stub

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:300])


from app import app as appmod  # noqa: E402
from app.dw import gio_vn as _gv  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

_HN = _dt.date(2026, 12, 31)
_gv.hom_nay = lambda now=None: _HN

_JSON_PATH = os.path.join(BACKEND, "..", "docs", "phien", "PHIEU-THAT-E966.json")
_CASES = json.load(open(_JSON_PATH, encoding="utf-8"))


def _chain(ticket, cau):
    leg = ta.to_legacy_obj(copy.deepcopy(ticket), question=cau)
    kk = kiem_khung({"loai_cau": leg.get("loai_cau"), "tool": leg.get("tool"),
                     "args": leg.get("args"), "missing": leg.get("missing"),
                     "khung": copy.deepcopy(leg.get("khung") or {})}, cau, {})
    ts._khung_luot.set(kk)
    ts._thoi_gian_luot.set((kk or {}).get("thoi_gian"))
    plan = {"kind": "data", "tool": leg.get("tool"),
            "args": copy.deepcopy(leg.get("args") or {}),
            "khung": copy.deepcopy(kk)}
    plan = ts.reconcile_with_text(plan, cau, {})
    return leg, kk, plan


def _hk_ranges(plan):
    hk = plan.get("hai_ky") if isinstance(plan, dict) else None
    return [(r.get("from"), r.get("to")) for r in hk] if isinstance(hk, list) else None


_PLANS = {}
for _i, _e in enumerate(_CASES):
    _PLANS[_i] = _chain(_e["ticket"], _e["question"])

_MERGED_78 = ("2026-07-01", "2026-08-31")
for _i in (0, 3, 7):
    _leg, _kk, _p = _PLANS[_i]
    _a = _p.get("args") or {}
    check("case %d: merged Jul+Aug range" % _i,
          (_a.get("from"), _a.get("to")) == _MERGED_78, (_a.get("from"), _a.get("to")))
    check("case %d: split by month (H34), not line" % _i,
          _a.get("group_by") == ["month"], _a.get("group_by"))
    check("case %d: adapter args already carry month" % _i,
          (_leg.get("args") or {}).get("group_by") == ["month"],
          (_leg.get("args") or {}).get("group_by"))

_leg, _kk, _p = _PLANS[5]
_a = _p.get("args") or {}
check("case 5: merged Q2+Q3 range", (_a.get("from"), _a.get("to")) == ("2026-04-01", "2026-09-30"),
      (_a.get("from"), _a.get("to")))
check("case 5: split by quarter (H34), not line", _a.get("group_by") == ["quarter"], _a.get("group_by"))

_leg, _kk, _p = _PLANS[10]
_a = _p.get("args") or {}
check("case 10: month field of the cluster is not stray (frame is a khoang)",
      ((_kk or {}).get("thoi_gian") or {}).get("kieu") == "khoang", (_kk or {}).get("thoi_gian"))
check("case 10: merged Jul+Aug range", (_a.get("from"), _a.get("to")) == _MERGED_78,
      (_a.get("from"), _a.get("to")))
check("case 10: split by month", _a.get("group_by") == ["month"], _a.get("group_by"))

_leg, _kk, _p = _PLANS[12]
check("case 12: adapter carries hai_ky with 2 elements",
      len(((_leg.get("khung") or {}).get("hai_ky")) or []) == 2, (_leg.get("khung") or {}).get("hai_ky"))
check("case 12: plan hai_ky is Jun + Sep 2026",
      _hk_ranges(_p) == [("2026-06-01", "2026-06-30"), ("2026-09-01", "2026-09-30")], _hk_ranges(_p))

for _i in (2, 9):
    check("case %d: root hai_ky kept" % _i,
          _hk_ranges(_PLANS[_i][2]) == [("2026-06-01", "2026-06-30"), ("2026-09-01", "2026-09-30")],
          _hk_ranges(_PLANS[_i][2]))
for _i in (4, 8):
    _a = _PLANS[_i][2].get("args") or {}
    check("case %d: root merged Aug+Sep range split by month kept" % _i,
          (_a.get("from"), _a.get("to"), _a.get("group_by")) == ("2026-08-01", "2026-09-30", ["month"]),
          (_a.get("from"), _a.get("to"), _a.get("group_by")))

for _i in (1, 6, 11):
    _leg, _kk, _p = _PLANS[_i]
    _a = _p.get("args") or {}
    print("TRANG THAI case %d (M4 E962, not pinned): leg_tg=%s plan from=%s to=%s group_by=%s hai_ky=%s time_result=%s"
          % (_i, ((_leg.get("khung") or {}).get("thoi_gian") or {}).get("kieu"),
             _a.get("from"), _a.get("to"), _a.get("group_by"), _hk_ranges(_p),
             str(_p.get("time_result"))[:80]))
check("cases 1, 6, 11: the chain produces a plan for each (state recorded above)",
      all(isinstance(_PLANS[_i][2], dict) for _i in (1, 6, 11)))

# --- self-written tickets: ky_lich listed years (brief item (3)) -------
_THANG = "th\u00e1ng"
_NAM = "n\u0103m"
_SAN = "s\u1ea3n l\u01b0\u1ee3ng"


def _self_ticket(tg, chia=None):
    t = copy.deepcopy(_CASES[0]["ticket"])
    t["thoi_gian"] = tg
    t["chia_theo"] = chia or []
    t["y_dinh"] = ""
    return t


_KL_Q = _SAN + " %s nh\u00e0 m\u00e1y TMS"
_leg, _kk, _p = _chain(_self_ticket({"kieu": "ky_lich", "nguyen_van": "2025 v\u00e0 2026"}),
                       _KL_Q % "2025 v\u00e0 2026")
_a = _p.get("args") or {}
_tg = (_leg.get("khung") or {}).get("thoi_gian") or {}
check("ky_lich '2025 and 2026': adapter merges into one khoang 2025 -> 2026",
      _tg.get("kieu") == "khoang" and (_tg.get("tu") or {}).get("nguyen_van") == "2025"
      and (_tg.get("den") or {}).get("nguyen_van") == "2026", _tg)
check("ky_lich '2025 and 2026': plan starts 2025-01-01, ends inside 2026 (open year cut, brief '<cat>')",
      _a.get("from") == "2025-01-01" and str(_a.get("to") or "").startswith("2026-"),
      (_a.get("from"), _a.get("to")))
check("ky_lich '2025 and 2026': split by year", _a.get("group_by") == ["year"], _a.get("group_by"))

_leg, _kk, _p = _chain(_self_ticket({"kieu": "ky_lich", "nguyen_van": "2025 v\u00e0 2027"}),
                       _KL_Q % "2025 v\u00e0 2027")
check("ky_lich '2025 and 2027': adapter hai_ky carries the future 2027 element",
      len(((_leg.get("khung") or {}).get("hai_ky")) or []) == 2, (_leg.get("khung") or {}).get("hai_ky"))
check("ky_lich '2025 and 2027': plan hai_ky is 2025 + 2027",
      _hk_ranges(_p) == [("2025-01-01", "2025-12-31"), ("2027-01-01", "2027-12-31")], _hk_ranges(_p))

# --- self-written tickets: byte-as-root pins ---------------------------
_leg1 = ta.to_legacy_obj(_self_ticket(
    {"kieu": "ngay_ten", "nguyen_van": _THANG + " 8 " + _NAM + " 2026",
     "thang_nguyen_van": _THANG + " 8", "nam_nguyen_van": _NAM + " 2026"}),
    question=_SAN + " " + _THANG + " 8 " + _NAM + " 2026 nh\u00e0 m\u00e1y TMS")
check("single period: no group_by is added (byte as root)",
      "group_by" not in (_leg1.get("args") or {}), _leg1.get("args"))
check("single period: frame byte as root",
      (_leg1.get("khung") or {}).get("thoi_gian") ==
      {"kieu": "ngay_ten", "nguyen_van": _THANG + " 8 " + _NAM + " 2026",
       "thang_nguyen_van": _THANG + " 8", "nam_nguyen_van": _NAM + " 2026"},
      (_leg1.get("khung") or {}).get("thoi_gian"))

_leg2 = ta.to_legacy_obj(_self_ticket(
    {"kieu": "ngay_ten", "nguyen_van": _THANG + " 7 v\u00e0 " + _THANG + " 8 " + _NAM + " 2026",
     "thang_nguyen_van": _THANG + " 7 v\u00e0 " + _THANG + " 8", "nam_nguyen_van": _NAM + " 2026"},
    chia=["line"]),
    question=_SAN + " " + _THANG + " 7 v\u00e0 " + _THANG + " 8 " + _NAM + " 2026 nh\u00e0 m\u00e1y TMS")
check("own chia_theo kept untouched: group_by stays [line]",
      (_leg2.get("args") or {}).get("group_by") == ["line"], (_leg2.get("args") or {}).get("group_by"))

_leg3 = ta.to_legacy_obj(_self_ticket(
    {"kieu": "khoang", "nguyen_van": _THANG + " 9 so v\u1edbi " + _THANG + " 8 " + _NAM + " 2026",
     "thang_nguyen_van": _THANG + " 7", "tu_nguyen_van": _THANG + " 8 " + _NAM + " 2026",
     "den_nguyen_van": _THANG + " 9"}),
    question=_SAN + " " + _THANG + " 7, " + _THANG + " 9 so v\u1edbi " + _THANG + " 8 " + _NAM + " 2026 nh\u00e0 m\u00e1y TMS")
check("true stray: a month outside the cluster still asks back",
      ((_leg3.get("khung") or {}).get("thoi_gian") or {}).get("kieu") == "khong_ro",
      (_leg3.get("khung") or {}).get("thoi_gian"))

# --- /analyze with a fake MES recording the (from, to) it receives -----
sys.path.insert(0, HERE)
from fastapi.testclient import TestClient  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import llm_router, synthesis  # noqa: E402
from app.planner import turn_record as _tr_e2e  # noqa: E402
from _goi_analyze import goi_analyze  # noqa: E402

_E2E = {"plan": None, "kk": None, "calls": []}


async def _fake_select_e2e(user_input, ctx, locale):
    ts._khung_luot.set(copy.deepcopy(_E2E["kk"]))
    ts._thoi_gian_luot.set(copy.deepcopy((_E2E["kk"] or {}).get("thoi_gian")))
    return copy.deepcopy(_E2E["plan"])


async def _fake_mes_e2e(method, url, *a, **kw):
    params = kw.get("params") or {}
    _E2E["calls"].append((str(url).split("?")[0], dict(params)))
    frm = str(params.get("from") or "")
    to = str(params.get("to") or "")
    # One row per month inside the received range, on the same line:
    # split by month the answer keeps 2 rows (111 then 222), split by
    # line it collapses into 1 total row -- the H34 difference is
    # visible in the answer, since group_by travels in planner params,
    # not in the MES HTTP params.
    months = []
    if len(frm) >= 7 and len(to) >= 7:
        y, m = int(frm[:4]), int(frm[5:7])
        end = (int(to[:4]), int(to[5:7]))
        while (y, m) <= end:
            months.append("%04d-%02d-01" % (y, m))
            m += 1
            if m > 12:
                y, m = y + 1, 1
    rows = []
    for d in months or [frm]:
        qty = 111 if d[5:7] in ("06", "07") else 222
        rows.append({"lineCode": "L1", "lineName": "Line 1", "qty": qty, "goodQty": qty,
                     "productionQty": qty, "actualQty": qty, "defectQty": qty, "ngQty": qty,
                     "totalQty": qty, "date": d, "productionDate": d})
    return mes_gateway.CachedResponse(200, json.dumps({"data": {"content": rows, "totalPages": 1, "totalElements": len(rows)}}), url=str(url))


class _CtxE2E:
    async def get_or_create_conversation(self, **kw): return None
    async def save_message(self, **kw): return None
    async def get_context(self, session_id): return {}
    async def update_context(self, *a, **kw): return None
    async def merge_context_with_request(self, session_id, request): return request
    async def extract_and_save_context(self, *a, **kw): return None
    async def recent_turns(self, *a, **kw): return []


async def _rong_e2e(**kw): return None
async def _pt_e2e(**kw): return "nhan xet gia"
async def _prior_e2e(session_id, token): return False


def _seen(calls):
    out = []
    for _u, p in calls:
        r = (p.get("from"), p.get("to"))
        if r[0] and r[1] and r not in out:
            out.append(r)
    return out


def _tables(body):
    return [b for b in (body.get("blocks") or []) if isinstance(b, dict) and b.get("type") == "table"]


def _totals(body):
    out = []
    for t in _tables(body):
        for row in t.get("rows") or []:
            if isinstance(row, dict) and row.get("totalActualQty") is not None:
                out.append(row.get("totalActualQty"))
    return out


_REAL = {"select": ts.select, "req": mes_gateway.request, "ctx": appmod.context_manager,
         "record": history.record_exchange, "route": llm_router.route_llm,
         "analysis": synthesis.generate_analysis, "prior": _tr_e2e.has_prior_table}
try:
    ts.select = _fake_select_e2e
    mes_gateway.request = _fake_mes_e2e
    appmod.context_manager = _CtxE2E()
    history.record_exchange = _rong_e2e
    llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
    synthesis.generate_analysis = _pt_e2e
    _tr_e2e.has_prior_table = _prior_e2e
    _CLIENT = TestClient(appmod.app, raise_server_exceptions=False)
    for _i, _want in ((0, [("2026-07-01", "2026-08-31")]),
                      (10, [("2026-07-01", "2026-08-31")]),
                      (12, [("2026-06-01", "2026-06-30"),
                            ("2026-09-01", "2026-09-30")])):
        _leg, _kk, _plan = _PLANS[_i]
        _plan = copy.deepcopy(_plan)
        _plan["entity"] = (ts.tool_by_name(_plan.get("tool")) or {}).get("entity")
        _E2E["plan"], _E2E["kk"], _E2E["calls"] = _plan, _kk, []
        _e = _CASES[_i]
        _r = goi_analyze(_CLIENT, "/analyze", json={"input": _e["question"],
                         "context": {"locale": _e["locale"], "factoryCode": "TMS", "mesToken": "TOK-USER-e970"},
                         "session_id": "e970-%d" % _i},
                         headers={"Authorization": "Bearer khoa-thu-e970"})
        _body = {}
        try:
            _body = _r.json()
        except Exception:
            pass
        check("e2e case %d: HTTP 200, no period ask-back" % _i,
              _r.status_code == 200 and not _body.get("needs_period"),
              (_r.status_code, str(_body.get("chat_text"))[:120]))
        if _i in (0, 10):
            check("e2e case %d: fake MES received exactly the wanted ranges" % _i,
                  _seen(_E2E["calls"]) == _want, _seen(_E2E["calls"]))
            check("e2e case %d: answer splits by month (Jul 111, Aug 222), not one line total" % _i,
                  _totals(_body) == [111.0, 222.0], _totals(_body))
        else:
            # Case 12 e2e state (not pinned): on the real frame path the
            # app.py multi-metric block runs only the first hai_ky run
            # (E966 finding (ii), part (A) of that proposal, app.py --
            # another lane's round, not this adapter round). This
            # round's criterion for case 12 is the plan hai_ky above.
            print("TRANG THAI e2e case 12 (app.py part (A), not pinned): ranges=%s count=%s"
                  % (_seen(_E2E["calls"]), (_body.get("planner_result") or {}).get("count")))
            check("e2e case 12: the first period reaches the fake MES",
                  _seen(_E2E["calls"])[:1] == _want[:1], _seen(_E2E["calls"]))
finally:
    ts.select = _REAL["select"]; mes_gateway.request = _REAL["req"]
    appmod.context_manager = _REAL["ctx"]; history.record_exchange = _REAL["record"]
    llm_router.route_llm = _REAL["route"]; synthesis.generate_analysis = _REAL["analysis"]
    _tr_e2e.has_prior_table = _REAL["prior"]

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT - 0 loi / %d ca" % total if fails == 0 else "HONG - %d loi / %d ca" % (fails, total))
print("Passed: %d/%d" % (total - fails, total))
