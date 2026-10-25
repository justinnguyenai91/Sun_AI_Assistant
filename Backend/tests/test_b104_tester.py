# -*- coding: utf-8 -*-
"""B104 — kiem thu doc lap: co `missing` / `proxy_chan` tu truong co cau truc, chan.log cua proxy.

T1 moi dang payload loi Sun that tra (app.py: mes_http_error +/- mes_status, mes_unreachable) phan loai dung.
T2 luot 200 binh thuong khong gan co; chat_text chua "599" khong anh huong.
T3 proxy that (127.0.0.1 cong ngau nhien, snapshots trong mkdtemp): chan + thieu cung mot luot.
T4 chan.log khong lot vao nap_thieu.py (doc missing.log mac dinh).
T5 bao cao hoi thoai dem proxy_chan rieng (score_chains, stdout, file .md).
T6 dot bien (ban sao trong mkdtemp) — moi dot bien phai lam do it nhat mot ca.
Khong goi Sun / Groq / MES. Chay: python tests/test_b104_tester.py (tu thu muc Backend).
"""
import ast
import contextlib
import importlib.util
import io
import os
import re
import shutil
import sys
import tempfile

import httpx

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
EVAL = os.path.join(BACKEND, "tests", "eval")
sys.path.insert(0, EVAL)
sys.path.insert(0, BACKEND)

import nap_thieu  # noqa: E402
from app.adapters import errors as _ERR  # noqa: E402  (ma loi MES: MOT nguon, khong viet chuoi tho)

APP_SRC = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()


def nap(path, ten):
    spec = importlib.util.spec_from_file_location(ten, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# Dang payload Sun that tra (doi chieu nguon app.py ben duoi, T1.0)
P_HTTP_599 = {"error": _ERR.MES_HTTP_ERROR, "mes_status": 599, "chat_text": "MES chưa trả được dữ liệu (lỗi 599)",
              "planner_result": {"data": [], "count": 0}}
P_HTTP_404 = {"error": _ERR.MES_HTTP_ERROR, "mes_status": 404, "chat_text": "MES chưa trả được dữ liệu (lỗi 404)",
              "planner_result": {"data": [], "count": 0}}
P_HTTP_502 = dict(P_HTTP_404, mes_status=502)
P_HTTP_KHONG_MA = {"error": _ERR.MES_HTTP_ERROR, "chat_text": "MES chưa trả được dữ liệu, bạn thử lại sau ít phút.",
                   "planner_result": {"data": [], "count": 0}}
P_UNREACH = {"error": _ERR.MES_UNREACHABLE, "chat_text": "Không kết nối được tới hệ thống MES lúc này.",
             "planner_result": {"data": [], "count": 0}}
P_OK = {"decision": {"entity": "production"}, "planner_result": {"data": [{"a": 1}], "count": 1}, "blocks": [],
        "chat_text": "Có 1 lệnh"}
P_OK_599 = dict(P_OK, chat_text="Mã lỗi 599 là gì? Lệnh SX-599 có 599 cái")


def bo_kiem(re_mod, mr_mod, tmp):
    """Chay toan bo ca tren cap module (goc hoac dot bien). Tra list (ten, dung)."""
    kq = []

    def check(ten, cond):
        kq.append((ten, bool(cond)))

    pl = re_mod.phan_loai_thieu
    # ---------------- T1 dang payload loi
    check("T1.1 mes_http_error 599, khong log -> missing", pl(P_HTTP_599, [], []) == {
        "missing": True, "proxy_chan": False, "mes_loi": {"error": _ERR.MES_HTTP_ERROR, "mes_status": 599}})
    check("T1.2 mes_http_error 404 -> khong missing, mes_loi giu ma", pl(P_HTTP_404, [], []) == {
        "missing": False, "proxy_chan": False, "mes_loi": {"error": _ERR.MES_HTTP_ERROR, "mes_status": 404}})
    check("T1.3 mes_http_error 502 -> khong missing", pl(P_HTTP_502, [], [])["missing"] is False)
    check("T1.4 mes_http_error khong mes_status -> mes_loi ma None, khong missing", pl(P_HTTP_KHONG_MA, [], []) == {
        "missing": False, "proxy_chan": False, "mes_loi": {"error": _ERR.MES_HTTP_ERROR, "mes_status": None}})
    check("T1.5 mes_unreachable -> khong missing", pl(P_UNREACH, [], []) == {
        "missing": False, "proxy_chan": False, "mes_loi": {"error": _ERR.MES_UNREACHABLE, "mes_status": None}})
    check("T1.6 mes_unreachable + dong missing.log -> missing", pl(P_UNREACH, ["TMS GET /api/x?"], [])["missing"])
    check("T1.7 no_permission / mes_unauthorized khong phai loi MES",
          re_mod.loi_mes({"error": "no_permission"}) is None and re_mod.loi_mes({"error": "mes_unauthorized"}) is None
          and re_mod.loi_mes({"error": "mes_missing_access_token"}) is None)
    check("T1.8 mes_status bool True khong bi coi la so", pl({"error": _ERR.MES_HTTP_ERROR, "mes_status": True}, [], [])
          ["missing"] is False)
    check("T1.9 resp None khong no", pl(None, [], []) == {"missing": False, "proxy_chan": False, "mes_loi": None})
    # ---------------- T2 luot binh thuong / chat_text
    check("T2.1 luot 200 binh thuong -> khong co nao", pl(P_OK, [], []) == {
        "missing": False, "proxy_chan": False, "mes_loi": None})
    check("T2.2 chat_text chua 599 -> khong co nao", pl(P_OK_599, [], []) == {
        "missing": False, "proxy_chan": False, "mes_loi": None})
    check("T2.3 error=None + chat_text 599 -> khong missing",
          pl({"error": None, "chat_text": "lỗi 599"}, [], [])["missing"] is False)
    check("T2.4 error chuoi chua 599 (dang cu truoc B93) khong con duoc doc",
          pl({"error": "HTTP 599 proxy"}, [], [])["missing"] is False)

    # ---------------- T3..T5 proxy that
    snap = os.path.join(tmp, "snapshots")
    os.makedirs(snap)
    _orig = (mr_mod.SNAP_DIR, re_mod.MISSING_LOG, re_mod.CHAN_LOG, re_mod.ask, re_mod.REPORT_DIR)
    mr_mod.SNAP_DIR = snap
    re_mod.MISSING_LOG = os.path.join(snap, "missing.log")
    re_mod.CHAN_LOG = os.path.join(snap, "chan.log")
    re_mod.REPORT_DIR = tmp
    srv = None
    try:
        srv = mr_mod.serve(0, "TMS", "http://127.0.0.1:9", "replay", bind="127.0.0.1")
        base = "http://127.0.0.1:%d" % srv.server_address[1]
        case = {"id": "T.1", "question": "Thống kê theo model", "expect": {"entity": "production"}}

        def ca_hai(*a, **k):
            r1 = httpx.post(base + "/api/rest/v1/report", content=b"{}", timeout=10)
            r2 = httpx.get(base + "/api/rest/v1/productionOrder/search?from=2026-10-22", timeout=10)
            assert (r1.status_code, r2.status_code) == (599, 599)
            return dict(P_HTTP_599)

        re_mod.ask = ca_hai
        r = re_mod.run_one("http://gia", "k", case, 5)
        check("T3.1 chan + thieu cung luot -> ca hai co", r["missing"] is True and r["proxy_chan"] is True)
        check("T3.2 chan_paths chi co POST report",
              r["chan_paths"] == ["TMS POST /api/rest/v1/report?"])
        check("T3.3 missing_paths chi co GET thieu",
              r["missing_paths"] == ["TMS GET /api/rest/v1/productionOrder/search?from=2026-10-22"])

        # Chi chan, Sun bao 599 -> proxy_chan, KHONG missing
        re_mod.ask = lambda *a, **k: (httpx.post(base + "/api/rest/v1/report", content=b"{}", timeout=10),
                                      dict(P_HTTP_599))[1]
        r = re_mod.run_one("http://gia", "k", dict(case, id="T.2"), 5)
        check("T3.4 chi chan -> proxy_chan, khong missing", (r["missing"], r["proxy_chan"]) == (False, True))

        # Luot 200 binh thuong ngay sau (log cu khong lan sang)
        re_mod.ask = lambda *a, **k: dict(P_OK_599)
        r = re_mod.run_one("http://gia", "k", dict(case, id="T.3"), 5)
        check("T3.5 luot sau binh thuong, chat_text co 599 -> khong co",
              (r["missing"], r["proxy_chan"], r["mes_loi"], r["missing_paths"], r["chan_paths"])
              == (False, False, None, [], []))

        # T4 nap_thieu chi thay GET thieu, khong thay POST report bi chan
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            nap_thieu.main(["--snap-dir", snap])
        txt = out.getvalue()
        check("T4.1 missing.log khong chua dong chan",
              "report" not in open(re_mod.MISSING_LOG, encoding="utf-8").read())
        lc = nap_thieu.loc(nap_thieu.doc_log([os.path.join(snap, "missing.log")]), snap)
        check("T4.2 nap_thieu (log mac dinh) khong thay POST report, chi 1 dong GET",
              "report" not in txt and lc["post"] == [] and len(lc["can"]) + sum(lc["bo"].values()) == 1)
        check("T4.3 chan.log co dong report", os.path.exists(re_mod.CHAN_LOG) and "TMS POST /api/rest/v1/report"
              in open(re_mod.CHAN_LOG, encoding="utf-8").read())

        # T5 bao cao hoi thoai
        turns = [{"id": "C.1", "question": "q", "ok": False, "errors": ["x"], "proxy_chan": True, "missing": False},
                 {"id": "C.2", "question": "q", "ok": True, "errors": [], "missing": False}]
        sc = re_mod.score_chains([{"id": "C", "turns": turns}])
        check("T5.1 score_chains proxy_chan=1, missing=0", (sc.get("proxy_chan"), sc["missing"]) == (1, 0))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            re_mod._report("t5", "gia", [dict(turns[0], seconds=1)],
                           [{"id": "C", "topic": "", "turns": turns, "ok": False}])
        check("T5.2 stdout dem proxy chan rieng",
              re.search(r"thieu ban ghi[^\n]*: 0 [^\n]*proxy chan request: 1", out.getvalue()))
        md = open(os.path.join(tmp, "eval_t5.md"), encoding="utf-8").read()
        check("T5.3 dong cau co (proxy chan)", "(proxy chan)" in md)
        hoi_thoai = [ln for ln in md.splitlines() if ln.startswith("**Hoi thoai:**")]
        check("T5.4 file .md dong Hoi thoai dem proxy chan rieng",
              hoi_thoai and re.search(r"proxy chan\D*1", hoi_thoai[0]))
    finally:
        if srv is not None:
            srv.shutdown()
            srv.server_close()
        mr_mod.SNAP_DIR, re_mod.MISSING_LOG, re_mod.CHAN_LOG, re_mod.ask, re_mod.REPORT_DIR = _orig
    return kq


fails = 0


def bao(ten, ok):
    global fails
    print(("DUNG " if ok else "SAI  ") + ten)
    fails += 0 if ok else 1


# T1.0 doi chieu dang payload voi nguon app.py (khong co dang nao ngoai danh sach tren)
# HOA-e470fff: B93c (5fcc948c) them ma `mes_du_lieu_hong` (MES tra 200 nhung du lieu hong) o cung cau lenh tra
# mes_http_error; tap ma "MES khong tra duoc du lieu" nay gio khai MOT cho (app/adapters/errors.py) va app.py tra bang
# hang do. Yeu cau moi lam bang chung: BACKLOG B93c + B104 (diem khong tinh luot loi MES) — luot gap MES hong du lieu
# cung la loi moi truong. T1.0 doc cac ma `error` app.py tra (chuoi tho HOAC hang errors.X) va doi chieu voi tap do.


def _ma_error_app():
    """Moi gia tri co dang mes_* cua khoa "error" trong app.py: chuoi tho + hang errors.X (resolve qua errors.py)."""
    ma = set()
    for n in ast.walk(ast.parse(APP_SRC)):
        if isinstance(n, ast.Dict):
            for k, v in zip(n.keys, n.values):
                if isinstance(k, ast.Constant) and k.value == "error":
                    for x in ast.walk(v):
                        if isinstance(x, ast.Constant) and isinstance(x.value, str) and x.value.startswith("mes_"):
                            ma.add(x.value)
                        elif (isinstance(x, ast.Attribute) and isinstance(x.value, ast.Name) and x.value.id == "errors"
                              and str(getattr(_ERR, x.attr, "")).startswith("mes_")):
                            ma.add(getattr(_ERR, x.attr))
    return ma


_MA_APP = _ma_error_app()
bao("T1.0 app.py tra mes_http_error + mes_status khi co ma",
    "errors.MES_HTTP_ERROR, **({\"mes_status\": _ma} if _ma else {})" in APP_SRC
    and _ERR.MES_HTTP_ERROR in _MA_APP)
bao("T1.0 app.py tra mes_du_lieu_hong (B93c) cung cau lenh", "errors.MES_DU_LIEU_HONG if _hong else" in APP_SRC
    and _ERR.MES_DU_LIEU_HONG in _MA_APP)
bao("T1.0 app.py tra mes_unreachable", _ERR.MES_UNREACHABLE in _MA_APP)
# Gop BAI55 vao sun/job 23/10: BAI55 them `mes_chua_co_api` (Sun chua co API — KHONG phai loi moi truong, eval phai
# cham) bang chuoi tho; danh sach "khong phai loi moi truong" truoc day viet tay o day -> nay khai MOT cho errors.py.
bao("T1.0 app.py khong con dang error khac chua mes_ (moi ma nam trong mot trong hai tap cua errors.py)",
    _MA_APP <= set(_ERR.MA_MES_KHONG_TRA_DU_LIEU) | set(_ERR.MA_MES_KHONG_PHAI_LOI_MOI_TRUONG))
bao("T1.0 hai tap ma mes_* cua errors.py khong giao nhau",
    not (set(_ERR.MA_MES_KHONG_TRA_DU_LIEU) & set(_ERR.MA_MES_KHONG_PHAI_LOI_MOI_TRUONG)))
# CT3 (chu SP 25/10 "khong noi luat"): noi phat ma khai o errors.py (MA_MES_CHI_JOB_DICH_VU / MA_MES_PAYLOAD_ANALYZE),
# test chi doc khai bao do - khong con mien tru viet tay. Doi chieu HAI chieu: app.py tra dung tap payload /analyze
# (khong thieu, khong khai thua), ma "chi job dich_vu" KHONG xuat hien o app.py va THAT SU duoc phat (raise) o module
# app khac app.py (khong khai suong).
_CHI_JOB = getattr(_ERR, "MA_MES_CHI_JOB_DICH_VU", None)
_PAYLOAD = getattr(_ERR, "MA_MES_PAYLOAD_ANALYZE", None)
bao("T1.0 errors.py khai noi phat: MA_MES_CHI_JOB_DICH_VU + MA_MES_PAYLOAD_ANALYZE (frozenset)",
    isinstance(_CHI_JOB, frozenset) and isinstance(_PAYLOAD, frozenset))
_CHI_JOB = set(_CHI_JOB or ())
_PAYLOAD = set(_PAYLOAD or ())
bao("T1.0 tap payload /analyze = hai tap phan loai tru tap chi job dich_vu (mot nguon, khong dung lai)",
    _PAYLOAD == (set(_ERR.MA_MES_KHONG_TRA_DU_LIEU) | set(_ERR.MA_MES_KHONG_PHAI_LOI_MOI_TRUONG)) - _CHI_JOB)
bao("T1.0 ma chi job dich_vu van duoc phan loai (thuoc mot trong hai tap)",
    _CHI_JOB <= set(_ERR.MA_MES_KHONG_TRA_DU_LIEU) | set(_ERR.MA_MES_KHONG_PHAI_LOI_MOI_TRUONG))
bao("T1.0 app.py tra DUNG tap payload /analyze (khong thieu ma nao, khong khai thua)  [khai_thua=%s khai_thieu=%s]"
    % (sorted(_PAYLOAD - _MA_APP), sorted(_MA_APP - _PAYLOAD)), bool(_PAYLOAD) and _MA_APP == _PAYLOAD)
bao("T1.0 app.py KHONG tra ma khai 'chi job dich_vu'", not (_CHI_JOB & _MA_APP))


def _ma_raise_ngoai_app():
    """Ma mes_* duoc NEM (raise ...) o cac module app/** tru app.py: hang errors.X (ten tran hoac errors.X) hoac chuoi
    tho bat dau bang ma. Chi xet trong cau raise -> khoa CAU_THEO_MA o khung_tra_loi khong tinh la 'phat'."""
    ten_ma = {k: v for k, v in vars(_ERR).items() if isinstance(v, str) and v.startswith("mes_")}
    phat = set()
    goc = os.path.join(BACKEND, "app")
    for d, _, fs in os.walk(goc):
        for f in fs:
            p = os.path.join(d, f)
            if not f.endswith(".py") or os.path.abspath(p) == os.path.abspath(os.path.join(goc, "app.py")):
                continue
            for r in ast.walk(ast.parse(open(p, encoding="utf-8").read())):
                if not isinstance(r, ast.Raise):
                    continue
                for x in ast.walk(r):
                    if isinstance(x, ast.Name) and x.id in ten_ma:
                        phat.add(ten_ma[x.id])
                    elif isinstance(x, ast.Attribute) and x.attr in ten_ma:
                        phat.add(ten_ma[x.attr])
                    elif isinstance(x, ast.Constant) and isinstance(x.value, str):
                        phat |= {m for m in ten_ma.values() if x.value.startswith(m + ":")}
    return phat


bao("T1.0 moi ma 'chi job dich_vu' that su duoc nem o module ngoai app.py (khong khai suong)  [khong ai nem=%s]"
    % sorted(_CHI_JOB - _ma_raise_ngoai_app()), _CHI_JOB <= _ma_raise_ngoai_app())
bao("T1.0 B111: luot khong token tra mes_login_required qua app.py", _ERR.MES_CAN_DANG_NHAP in _MA_APP)
bao("T1.0 mes_chua_co_api (BAI55) KHONG bi bo cham loai nhu loi moi truong",
    _ERR.MES_CHUA_CO_API not in _ERR.MA_MES_KHONG_TRA_DU_LIEU)
bao("T1.0 moi ma 'MES khong tra duoc du lieu' app.py tra deu nam trong MES_LOI cua bo cham (khong hut ma nao)",
    set(_ERR.MA_MES_KHONG_TRA_DU_LIEU) <= _MA_APP and _ERR.MA_MES_KHONG_TRA_DU_LIEU
    == {_ERR.MES_HTTP_ERROR, _ERR.MES_UNREACHABLE, _ERR.MES_DU_LIEU_HONG})

ROOT = tempfile.mkdtemp(prefix="b104t_")
try:
    goc_re = nap(os.path.join(EVAL, "run_eval.py"), "re_goc")
    goc_mr = nap(os.path.join(EVAL, "mes_recorder.py"), "mr_goc")
    d = os.path.join(ROOT, "goc")
    os.makedirs(d)
    goc_dung = set()
    for ten, ok in bo_kiem(goc_re, goc_mr, d):
        bao(ten, ok)
        if ok:
            goc_dung.add(ten)

    RE_SRC = open(os.path.join(EVAL, "run_eval.py"), encoding="utf-8").read()
    MR_SRC = open(os.path.join(EVAL, "mes_recorder.py"), encoding="utf-8").read()
    DOT_BIEN = [
        ("D1 quay ve '599' in error", "re",
         'return {"missing": bool(miss_paths) or (ma_proxy and not chan)',
         'return {"missing": bool(miss_paths) or "599" in str((resp or {}).get("error") or "")'),
        ("D2 bo co proxy_chan", "re", "chan = bool(chan_paths)", "chan = False"),
        ("D3 chan cung tinh la thieu", "re", "(ma_proxy and not chan)", "(ma_proxy)"),
        ("D4 doc chat_text", "re", 'err = (resp or {}).get("error")',
         'err = ERR.MES_HTTP_ERROR if "599" in str((resp or {}).get("chat_text")) else (resp or {}).get("error")'),
        ("D5 proxy ghi chan vao missing.log", "mr", 'os.path.join(SNAP_DIR, "chan.log")',
         'os.path.join(SNAP_DIR, "missing.log")'),
        ("D6 score_chains khong dem proxy_chan", "re",
         '"proxy_chan": sum(1 for t in all_turns if t.get("proxy_chan")),', ""),
        ("D7 bo kiem ma 599 (moi mes_http_error la thieu)", "re",
         'and lm["mes_status"] == MA_PROXY_KHONG_PHUC_VU', ""),
    ]
    for i, (ten, dich, cu, moi) in enumerate(DOT_BIEN):
        src = RE_SRC if dich == "re" else MR_SRC
        if src.count(cu) != 1:
            bao("%s: chuoi goc phai xuat hien dung 1 lan" % ten, False)
            continue
        d = os.path.join(ROOT, "d%d" % i)
        os.makedirs(d)
        p = os.path.join(d, "mod.py")
        with open(p, "w", encoding="utf-8") as f:
            f.write(src.replace(cu, moi))
        m = nap(p, "dotbien_%d" % i)
        re_m, mr_m = (m, goc_mr) if dich == "re" else (goc_re, m)
        try:
            # chi tinh ca DUNG tren ban goc: ca von do (loi that) khong duoc che dot bien song
            do = [t for t, ok in bo_kiem(re_m, mr_m, d) if not ok and t in goc_dung]
        except Exception as e:  # no cung la do
            do = ["no %s" % e.__class__.__name__]
        bao("%s -> do (%s)" % (ten, ", ".join(do[:3]) or "KHONG CA NAO DO"), bool(do))
finally:
    shutil.rmtree(ROOT, ignore_errors=True)

print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
