# -*- coding: utf-8 -*-
"""Two-factory serial trace: parallel search + total budget (P2 / P5 / P5b).

Fake service + fake warehouse read/period (hand-written, no DB / MES / LLM).
The timeout is patched down to 0.6 s in the timeout cases only, so a hung
read simulates the 15 s budget without waiting 15 s; the constant itself
stays TRACE_TOTAL_TIMEOUT_S = 15.0 in the product code.

Run:  python tests/test_trace_two_factories_parallel.py   (from Backend).
"""
import asyncio
import os
import sys
import time
from contextlib import contextmanager
from datetime import date

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)

from app.adapters import truy_vet_service as tvs  # noqa: E402
from app.adapters.errors import MesAuthError  # noqa: E402

fails = 0
total = 0


def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, info)


def _ket_qua(code, status="ok"):
    return (code, {"start_vn": date(2026, 11, 16)},
            {"status": status, "serial_no": "S-1",
             "header": {"line_code": "CA01", "po_code": "PO1", "model_code": "M1", "lot_no": "L1"},
             "steps": []})


async def _read(code, month):
    return {}


async def _period(code, month):
    return {"start_vn": date(2026, 11, 16), "end_vn": date(2026, 11, 16)}


class _Svc:
    """Fake supply service: per routing key, token delay / verdict / raise
    and warehouse delay / result / hang. One _dw_checked call stands for
    one warehouse read (the real one invokes read/period), so a refused
    token must leave it at 0 calls."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.token_calls = {}
        self.dw_calls = {}

    async def _token_ok(self, routing, token, thang):
        self.token_calls[routing] = self.token_calls.get(routing, 0) + 1
        c = self.cfg.get(routing, {})
        if c.get("token_raise") is not None:
            raise c["token_raise"]
        await asyncio.sleep(c.get("token_delay", 0))
        return c.get("token_ok", True)

    async def _dw_checked(self, plan, routing, thang, read, period):
        # NOTE: the real _dw_checked invokes read/period, so one call here
        # stands for one warehouse read; this fake does NOT call them, so
        # the chay() cases never touch the real warehouse through the
        # closures chay() passes in.
        self.dw_calls[routing] = self.dw_calls.get(routing, 0) + 1
        c = self.cfg.get(routing, {})
        await asyncio.sleep(c.get("dw_delay", 0))
        if c.get("dw_hang"):
            await asyncio.sleep(3600)
        return c.get("dw_result")


async def _goi(coro):
    """Run a coroutine, then report live tasks left behind (must be none)."""
    try:
        out = await coro
        kind, val = "ok", out
    except Exception as e:  # noqa: BLE001 — the caller asserts on the kind
        kind, val = "raise", e
    await asyncio.sleep(0)
    live = [t for t in asyncio.all_tasks() if t is not asyncio.current_task() and not t.done()]
    return kind, val, live


def _run(coro):
    return asyncio.run(_goi(coro))


@contextmanager
def _timeout_ngan(giay=0.6):
    goc = tvs.TRACE_TOTAL_TIMEOUT_S
    tvs.TRACE_TOTAL_TIMEOUT_S = giay
    try:
        yield
    finally:
        tvs.TRACE_TOTAL_TIMEOUT_S = goc


def _tim(svc):
    return tvs._tim_serial_ca_hai_nha_may(
        svc, {"args": {}}, "2026-11", _read, _period, "serial_no", "S-1", "tok")


# (a) both factories slow: total ~ max, not ~ sum (0.5 token + 0.5 read
# per factory: parallel ~1.0 s, sequential ~2.0 s).
svc = _Svc({"TMS": {"token_delay": 0.5, "dw_delay": 0.5, "dw_result": _ket_qua("FAC01")},
            "DJVN": {"token_delay": 0.5, "dw_delay": 0.5, "dw_result": _ket_qua("DJVN1", "not_found")}})
t0 = time.monotonic()
kind, out, _live = _run(_tim(svc))
dt = time.monotonic() - t0
check("(a) parallel: found FAC01, unchecked empty", kind == "ok" and out[0] == "FAC01" and out[3] == (), (kind, out))
check("(a) parallel: ~max not ~sum (%.2fs)" % dt, 0.8 <= dt < 1.6, dt)

# (b) token refused at DJVN: 0 read/period for DJVN, TMS still read.
svc = _Svc({"TMS": {"dw_result": _ket_qua("FAC01")},
            "DJVN": {"token_ok": False}})
kind, out, _live = _run(_tim(svc))
check("(b) token refused one factory: found the other", kind == "ok" and out[0] == "FAC01", (kind, out))
check("(b) refused factory: 0 warehouse reads", svc.dw_calls.get("DJVN", 0) == 0
      and svc.dw_calls.get("TMS", 0) == 1, svc.dw_calls)

# (c) token refused at both: tv_token_tu_choi, 0 SQL.
svc = _Svc({"TMS": {"token_ok": False}, "DJVN": {"token_ok": False}})
kind, out, _live = _run(_tim(svc))
check("(c) token refused both: tv_token_tu_choi", kind == "raise" and isinstance(out, tvs.TruyVetVeDuongCu)
      and out.ly_do == "token_chua_xac_nhan" and "MES không xác nhận" in out.cau("vi"), (kind, out))
check("(c) token refused both: 0 dw calls", not svc.dw_calls, svc.dw_calls)

# (d) one factory warehouse error: tv_kho_loi as before.
svc = _Svc({"TMS": {"dw_result": None}, "DJVN": {"dw_result": _ket_qua("DJVN1", "not_found")}})
kind, out, _live = _run(_tim(svc))
check("(d) one warehouse error: tv_kho_loi", kind == "raise" and isinstance(out, tvs.TruyVetVeDuongCu)
      and out.ly_do == "kho_loi" and "Không đọc được kho" in out.cau("vi"), (kind, out))

# (e) found in both: ask back which factory.
svc = _Svc({"TMS": {"dw_result": _ket_qua("FAC01")}, "DJVN": {"dw_result": _ket_qua("DJVN1")}})
kind, out, _live = _run(_tim(svc))
check("(e) found in both: tvs_nhieu_nha_may", kind == "raise" and isinstance(out, tvs.TruyVetTraLoi)
      and out.ly_do == "nhieu_nha_may" and "S-1" in out.cau("vi"), (kind, out))

# (f) both factories hang: total budget -> tv_kho_cham, ly_do kho_loi,
# no task left running.
with _timeout_ngan():
    svc = _Svc({"TMS": {"dw_hang": True}, "DJVN": {"dw_hang": True}})
    t0 = time.monotonic()
    kind, out, live = _run(_tim(svc))
    dt = time.monotonic() - t0
check("(f) timeout both: tv_kho_cham + kho_loi", kind == "raise" and isinstance(out, tvs.TruyVetVeDuongCu)
      and out.ly_do == "kho_loi" and "phản hồi chậm" in out.cau("vi"), (kind, out))
check("(f) timeout both: fast (%.2fs) and no task left" % dt, dt < 5 and live == [], (dt, live))

# (g) real token error (401) in one branch: it propagates, the other
# branch (hung) is cancelled cleanly.
svc = _Svc({"TMS": {"token_raise": MesAuthError("/x", "unauthorized", status=401)},
            "DJVN": {"dw_hang": True}})
t0 = time.monotonic()
kind, out, live = _run(_tim(svc))
dt = time.monotonic() - t0
check("(g) real token error propagates", kind == "raise" and isinstance(out, MesAuthError)
      and out.status == 401, (kind, out))
check("(g) other branch cancelled, no task left (%.2fs)" % dt, dt < 5 and live == [], (dt, live))

# (h) one factory via chay(): token 403 -> 0 SQL (as before); hung read
# -> tv_kho_cham. Patches the supply service + dw_reader.enabled + the
# asker's token declaration, as test_b62d_tester.py does.
from app.adapters import auth_plan as _ap  # noqa: E402
from app.adapters import dw_reader, supply_service  # noqa: E402


def _chay_mot_nha_may(svc, factory_code="TMS"):
    goc_get, goc_enabled = supply_service.get_supply_service, dw_reader.enabled
    supply_service.get_supply_service = lambda: svc
    dw_reader.enabled = lambda: True
    plan = {"filters": {"factoryCode": factory_code},
            "args": {"chieu": "serial", "ten": "serial_no", "ma": "S-1"}, "locale": "vi"}
    try:
        with _ap.nguoi_hoi({"mes_token": "tok-x"}):
            return _run(tvs.chay(plan))
    finally:
        supply_service.get_supply_service = goc_get
        dw_reader.enabled = goc_enabled


svc = _Svc({"TMS": {"token_raise": MesAuthError("/x", "forbidden", status=403)}})
kind, out, live = _chay_mot_nha_may(svc)
check("(h) one factory token 403: tv_token_tu_choi, 0 SQL", kind == "raise"
      and isinstance(out, tvs.TruyVetVeDuongCu) and out.ly_do == "token_tu_choi"
      and svc.dw_calls.get("TMS", 0) == 0, (kind, out, svc.dw_calls))
with _timeout_ngan():
    svc = _Svc({"TMS": {"dw_hang": True}})
    t0 = time.monotonic()
    kind, out, live = _chay_mot_nha_may(svc)
    dt = time.monotonic() - t0
check("(h) one factory timeout: tv_kho_cham", kind == "raise" and isinstance(out, tvs.TruyVetVeDuongCu)
      and out.ly_do == "kho_loi" and "phản hồi chậm" in out.cau("vi"), (kind, out))
check("(h) one factory timeout: fast and no task left (%.2fs)" % dt, dt < 5 and live == [], (dt, live))

# (i) P5b via chay(): TMS finds the serial fast, DJVN hangs past the
# budget -> the TMS result answers, with a note naming DJVN, NOT tv_kho_cham.
with _timeout_ngan():
    svc = _Svc({"TMS": {"dw_result": _ket_qua("FAC01")}, "DJVN": {"dw_hang": True}})
    goc_get, goc_enabled = supply_service.get_supply_service, dw_reader.enabled
    supply_service.get_supply_service = lambda: svc
    dw_reader.enabled = lambda: True
    plan = {"filters": {}, "args": {"chieu": "serial", "ten": "serial_no", "ma": "S-1"}, "locale": "vi"}
    try:
        with _ap.nguoi_hoi({"mes_token": "tok-x"}):
            t0 = time.monotonic()
            kind, out, live = _run(tvs.chay(plan))
            dt = time.monotonic() - t0
    finally:
        supply_service.get_supply_service = goc_get
        dw_reader.enabled = goc_enabled
check("(i) P5b: found factory answers, not tv_kho_cham", kind == "ok" and out.get("factory") == "FAC01"
      and "S-1" in out.get("chat_text", ""), (kind, out))
check("(i) P5b: note names the unchecked factory", kind == "ok"
      and "DJVN" in out.get("chat_text", "") and "chưa kiểm được" in out.get("chat_text", ""),
      out.get("chat_text", "") if kind == "ok" else out)
check("(i) P5b: fast and no task left (%.2fs)" % dt, dt < 5 and live == [], (dt, live))

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
if fails == 0:
    print("DAT — 0 loi")

