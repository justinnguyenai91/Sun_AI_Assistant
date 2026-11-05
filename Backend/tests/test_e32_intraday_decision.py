# -*- coding: utf-8 -*-
"""1B-E32 (GS-QUYET E32): the intraday production branch of /analyze returns a decision whose filters carry the
period the service used (from/to = the rows' day) next to the factoryCode it already had. The decision is the one
source for the log, the replay record and the next turn's context.

Zero Groq / MES / DB / Redis: tool_selector.select and production_intraday.run are fakes.
Cases: rows with a day -> from/to = that day, factoryCode kept, mode table; no rows (ask-back) -> no from/to;
the period computation itself is unchanged (the day comes from the rows only).
Run: python tests/test_e32_intraday_decision.py (from Backend, venv python). Last line "DAT - 0 loi / N ca"."""
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, HERE)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
        "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN"]:
    os.environ.pop(_k, None)
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false", "API_KEYS": "khoa-thu-e32", "RATE_LIMIT": "100000",
    "ALLOW_ORIGINS": "http://localhost", "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://t:x@127.0.0.1:1/khong_co",
    "GROQ_API_KEYS": "gsk_fake_e32",
})

from fastapi.testclient import TestClient  # noqa: E402
from _goi_analyze import goi_analyze  # noqa: E402
import app.app as appmod  # noqa: E402
from app.adapters import dem_serial_service as dss  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.adapters import production_intraday as pi  # noqa: E402
from app.ai import groq_keys  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

LOI = []
CA = [0]


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


DAY = "2026-11-05"
WINDOW = {"start": "dau_ca", "end": "bay_gio", "day": DAY, "detail": "trong_ngay:dau_ca", "phrase": "sang gio"}
PLAN = {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS", "time_window": WINDOW}}
MODE = {"rows": [{"day": DAY, "line": "CA01", "qty": 21}], "ask": False}
PI_CALLS = []


async def fake_select(user_input, ctx, locale="vi", *a, **k):
    return json.loads(json.dumps(PLAN))


async def fake_run(plan):
    PI_CALLS.append(plan)
    if MODE["ask"]:
        raise dss.HoiLai("hoi_may", vi="may nao?", en="which machine?", ko="?")
    return {"chat_text": "san luong 21", "rows": list(MODE["rows"])}


async def _no_mes(*a, **k):
    raise AssertionError("MES called")


ts.select = fake_select
pi.run = fake_run
mes_gateway.request = _no_mes
groq_keys.has_keys = lambda: True
client = TestClient(appmod.app)
KEY = os.environ["API_KEYS"]


def ask(text, session):
    PI_CALLS.clear()
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"locale": "vi", "factoryCode": "TMS",
                                                                          "session_id": session}},
                    headers={"Authorization": "Bearer " + KEY})
    try:
        return r.status_code, r.json()
    except Exception:  # noqa: BLE001
        return r.status_code, {"raw": r.text[:300]}


# D1: rows with a day -> decision filters carry from/to = that day and keep factoryCode
code, js = ask("sang gio TMS san xuat bao nhieu", "s-e32-1")
dec = js.get("decision") or {}
flt = dec.get("filters") or {}
check("D1_reached_intraday", code == 200 and len(PI_CALLS) == 1, "%s %s" % (code, str(js)[:300]))
check("D1_factory_kept", flt.get("factoryCode") == "TMS", str(flt))
check("D1_from_to_is_rows_day", flt.get("from") == DAY and flt.get("to") == DAY, str(flt))
check("D1_mode_table_entity_production", dec.get("mode") == "table" and dec.get("entity") == "production", str(dec))
check("D1_only_from_to_added", set(flt) == {"factoryCode", "from", "to"}, str(flt))

# D2: the day comes from the rows only (another day in the rows -> that day)
MODE["rows"] = [{"day": "2026-11-04", "line": "CA01", "qty": 5}]
code, js = ask("sang gio TMS san xuat bao nhieu", "s-e32-2")
flt = (js.get("decision") or {}).get("filters") or {}
check("D2_day_from_rows", flt.get("from") == "2026-11-04" and flt.get("to") == "2026-11-04", str(flt))

# D3: ask-back (no rows) -> no period in the decision, factoryCode kept
MODE["ask"] = True
code, js = ask("sang gio may nao san xuat bao nhieu", "s-e32-3")
dec = js.get("decision") or {}
flt = dec.get("filters") or {}
check("D3_reached_intraday", code == 200 and len(PI_CALLS) == 1, "%s %s" % (code, str(js)[:300]))
check("D3_no_period_without_rows", "from" not in flt and "to" not in flt and flt.get("factoryCode") == "TMS", str(flt))
check("D3_mode_clarify", dec.get("mode") == "clarify", str(dec))

print("DAT — 0 loi / %d ca" % CA[0] if not LOI else "HONG — %d loi / %d ca: %s" % (len(LOI), CA[0], ", ".join(LOI)))
sys.exit(1 if LOI else 0)
