# -*- coding: utf-8 -*-
"""B104 — bo cham eval gan co 'thieu ban ghi' / 'proxy chan' tu truong co cau truc, proxy ghi chan.log.

Goc (BAI 47 G1): run_eval.run_one gan missing khi `"599" in resp.error`; tu B93 error = "mes_http_error" (ma o
`mes_status`) -> khong bao gio dung. 4 luot H437.3 / H1859.3 / .6 / .7 la POST /api/rest/v1/report bi proxy CHAN
(599) — proxy khong ghi dong nao, nen eval khong co dau vet.

Khong goi Sun / Groq / MES: phan hoi Sun gia (patch run_eval.ask), proxy chay that tren 127.0.0.1 cong ngau nhien,
snapshots / log trong mkdtemp, xoa o cuoi.
Chay: python tests/test_b104_co_thieu.py (tu thu muc Backend).
"""
import io
import json
import os
import shutil
import sys
import tempfile

import httpx

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(BACKEND, "tests", "eval"))

sys.path.insert(0, BACKEND)
from app.adapters import errors as ERR  # noqa: E402  (ma loi MES: MOT nguon)
import run_eval  # noqa: E402
import mes_recorder as mr  # noqa: E402

fails = 0
cases = 0


def check(name, cond):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name)
    else:
        print("DUNG", name)


P599 = {"error": ERR.MES_HTTP_ERROR, "mes_status": 599, "chat_text": "MES chưa trả được dữ liệu (lỗi 599)"}

# ------------------------------------------------------------ 1. ham thuan
pl = run_eval.phan_loai_thieu
check("1a mes_http_error 599, khong log -> thieu", pl(P599, [], [])["missing"] is True)
check("1b mes_http_error 599 + dong chan -> proxy_chan, KHONG thieu",
      pl(P599, [], ["TMS POST /api/rest/v1/report?"]) == {
          "missing": False, "proxy_chan": True, "mes_loi": {"error": ERR.MES_HTTP_ERROR, "mes_status": 599}})
check("1c dong missing.log -> thieu (du payload binh thuong)", pl({}, ["TMS GET /api/x?"], [])["missing"] is True)
check("1d mes_http_error 404 -> khong thieu (MES that tra 404), van ghi mes_loi",
      pl({"error": ERR.MES_HTTP_ERROR, "mes_status": 404}, [], []) == {
          "missing": False, "proxy_chan": False, "mes_loi": {"error": ERR.MES_HTTP_ERROR, "mes_status": 404}})
check("1e mes_unreachable -> khong thieu, mes_loi khong co ma",
      pl({"error": ERR.MES_UNREACHABLE}, [], [])["mes_loi"] == {"error": ERR.MES_UNREACHABLE, "mes_status": None}
      and pl({"error": ERR.MES_UNREACHABLE}, [], [])["missing"] is False)
# khong do chuoi chat_text: chi chat_text co 599 ma khong co truong co cau truc -> khong thieu
check("1f chi chat_text co '599' -> khong thieu",
      pl({"chat_text": "lỗi 599", "error": None}, [], [])["missing"] is False)
check("1g error khac (no_permission) -> khong phai loi MES", run_eval.loi_mes({"error": "no_permission"}) is None)
check("1h mes_status khong phai so -> None",
      run_eval.loi_mes({"error": ERR.MES_HTTP_ERROR, "mes_status": "599"})["mes_status"] is None)
check("1i _raw giu mes_status de cham lai offline",
      run_eval._raw(P599).get("mes_status") == 599)

# ------------------------------------------------------------ 2. proxy that: CHAN ghi chan.log, THIEU ghi missing.log
TMP = tempfile.mkdtemp(prefix="b104_")
_orig = (mr.SNAP_DIR, run_eval.MISSING_LOG, run_eval.CHAN_LOG, run_eval.ask)
srv = None
try:
    snap = os.path.join(TMP, "snapshots")
    os.makedirs(snap)
    mr.SNAP_DIR = snap
    run_eval.MISSING_LOG = os.path.join(snap, "missing.log")
    run_eval.CHAN_LOG = os.path.join(snap, "chan.log")
    srv = mr.serve(0, "TMS", "http://127.0.0.1:9", "replay", bind="127.0.0.1")
    base = "http://127.0.0.1:%d" % srv.server_address[1]

    def goi(method, path):
        r = httpx.request(method, base + path, content=b"{}" if method == "POST" else None, timeout=10)
        return {"error": ERR.MES_HTTP_ERROR, "mes_status": r.status_code}

    # 2a: Sun goi POST /report (B47 G1) -> proxy chan
    run_eval.ask = lambda *a, **k: goi("POST", "/api/rest/v1/report")
    case = {"id": "X.1", "question": "Thống kê theo model đi", "expect": {"entity": "production"}}
    r = run_eval.run_one("http://gia", "k", case, 5)
    check("2a POST /report -> proxy_chan, khong thieu", r["proxy_chan"] is True and r["missing"] is False)
    check("2a chan_paths dung duong", r["chan_paths"] == ["TMS POST /api/rest/v1/report?"])
    check("2a chan khong ghi missing.log", not os.path.exists(run_eval.MISSING_LOG))
    check("2a mes_loi co ma 599", r["mes_loi"] == {"error": ERR.MES_HTTP_ERROR, "mes_status": 599})

    # 2b: GET chua co ban ghi -> missing.log -> thieu
    run_eval.ask = lambda *a, **k: goi("GET", "/api/rest/v1/productionOrder/search?from=2026-10-22")
    r = run_eval.run_one("http://gia", "k", dict(case, id="X.2"), 5)
    check("2b GET thieu ban ghi -> missing, khong chan", r["missing"] is True and r["proxy_chan"] is False)
    check("2b missing_paths", r["missing_paths"] == ["TMS GET /api/rest/v1/productionOrder/search?from=2026-10-22"])

    # 2c: duong co .. -> chan (truoc moi viec), ghi chan.log
    n0 = run_eval._chan_size()
    httpx.get(base + "/api/%2e%2e/pools", timeout=10)
    check("2c duong ma hoa dau cham -> them dong chan.log", run_eval._chan_size() > n0)

    # 2d: luot binh thuong -> khong co co nao
    run_eval.ask = lambda *a, **k: {"decision": {"entity": "production"}, "planner_result": {"data": []},
                                    "blocks": [], "chat_text": "ok"}
    r = run_eval.run_one("http://gia", "k", dict(case, id="X.3"), 5)
    check("2d luot binh thuong", (r["missing"], r["proxy_chan"], r["mes_loi"]) == (False, False, None))

    # 2e: score_chains dem rieng proxy_chan
    sc = run_eval.score_chains([{"id": "C", "turns": [{"ok": False, "proxy_chan": True}, {"ok": True}]}])
    check("2e score_chains proxy_chan=1, missing=0", (sc["proxy_chan"], sc["missing"]) == (1, 0))
finally:
    if srv is not None:
        srv.shutdown()
    mr.SNAP_DIR, run_eval.MISSING_LOG, run_eval.CHAN_LOG, run_eval.ask = _orig
    shutil.rmtree(TMP, ignore_errors=True)

print("%d/%d ca dung" % (cases - fails, cases))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
