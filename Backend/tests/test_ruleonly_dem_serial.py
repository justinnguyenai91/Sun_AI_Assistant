# -*- coding: utf-8 -*-
"""RULEONLY-V2 — the time-window gate exempts a serial-count question ONLY when the
ticket says the serving tool is dem_serial (E320 (1)).

(a) ticket tool=dem_serial + time-window serial question -> not blocked.
(b) ticket tool=san_luong (or loi) + same question -> blocked as before.
(c) tool_plan=None + time-window serial question -> blocked. INTENTIONAL new
    behaviour (E320 (1)): threshold/chart answers come from the table on
    screen, not from the dem_serial service, so they must not be exempt.
(d) pin: app.py no longer calls dem_serial_plan anywhere (grep the source).

Run:  python tests/test_ruleonly_dem_serial.py   (from Backend). No live
Groq / MES / Redis / DB.
"""
import io
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-ruleonly"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokRuleonly-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://ruleonly:x@127.0.0.1:1/khong_co",
}
os.environ.update(ENV)

from app.app import _ly_do_chan_ca  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


BLOCK = "chua_co_cong_cu:khung_gio"

Q1 = "bao nhiêu serial qua máy plasma 1 từ 8h đến 10h hôm nay"
Q2 = "máy airleak test 1 từ lúc 19h04 đến 20h04 có bao nhiêu số serial lên hệ thống"
Q_NOWINDOW = "bao nhiêu serial qua máy plasma 1 hôm nay"

PLAN_DS = {"kind": "data", "tool": "dem_serial", "entity": "serial_count", "args": {}}
PLAN_SL = {"kind": "data", "tool": "san_luong", "entity": "san_luong", "args": {}}
PLAN_LOI = {"kind": "data", "tool": "loi", "entity": "loi", "args": {}}

# (a) ticket says dem_serial serves it -> not blocked.
check("a1 dem_serial ticket + window Q1 -> None", _ly_do_chan_ca(Q1, PLAN_DS, {}) is None)
check("a2 dem_serial ticket + window Q2 -> None", _ly_do_chan_ca(Q2, PLAN_DS, {}) is None)

# (b) ticket says another tool serves it -> blocked as before.
check("b1 san_luong ticket + window Q1 -> blocked", _ly_do_chan_ca(Q1, PLAN_SL, {}) == BLOCK)
check("b2 loi ticket + window Q1 -> blocked", _ly_do_chan_ca(Q1, PLAN_LOI, {}) == BLOCK)
check("b3 san_luong ticket + window Q2 -> blocked", _ly_do_chan_ca(Q2, PLAN_SL, {}) == BLOCK)

# (c) no ticket (threshold/chart answer from the table on screen) -> blocked.
# INTENTIONAL new behaviour, E320 (1): never served by dem_serial here.
check("c1 None ticket + window Q1 -> blocked", _ly_do_chan_ca(Q1, None, {}) == BLOCK)
check("c2 None ticket + window Q2 -> blocked", _ly_do_chan_ca(Q2, None, {}) == BLOCK)

# Guard: a serial question WITHOUT a time window is not blocked by this gate.
check("g1 no-window Q + san_luong ticket -> None", _ly_do_chan_ca(Q_NOWINDOW, PLAN_SL, {}) is None)
check("g2 no-window Q + None ticket -> None", _ly_do_chan_ca(Q_NOWINDOW, None, {}) is None)

# (d) pin: no regex exemption left in app.py.
_src = os.path.join(os.path.dirname(__file__), "..", "app", "app.py")
with open(_src, encoding="utf-8") as _f:
    _src_text = _f.read()
check("d1 app.py never calls dem_serial_plan", "dem_serial_plan" not in _src_text)
check("d2 app.py has no _ts_ds import alias left", "_ts_ds" not in _src_text)

if fails:
    print(f"HONG — {fails} loi / {total} ca")
    sys.exit(1)
print(f"DAT — 0 loi / {total} ca")
