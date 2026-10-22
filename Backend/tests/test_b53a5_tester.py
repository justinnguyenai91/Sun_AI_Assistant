# -*- coding: utf-8 -*-
"""B53a5 — ca tester co tinh lam hong: cham diem "chua cham", nap_thieu, mes_recorder SUN_GHI_CHI_200.

Khong goi Sun / Groq / MES: upstream MES la server http GIA tren 127.0.0.1, ham get gia cho nap_thieu.ghi.
Moi file (bao cao, snapshot, log) nam trong tempfile.mkdtemp(), xoa dung bien do o cuoi.
Chay: python tests/test_b53a5_tester.py (tu thu muc Backend).
"""
import contextlib
import io
import json
import os
import random
import shutil
import socket
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
EVAL_DIR = os.path.join(BACKEND, "tests", "eval")
sys.path.insert(0, EVAL_DIR)

os.environ.pop("SUN_MES_HOST", None)
os.environ.pop("SUN_PROXY_BIND", None)
os.environ.pop("SUN_GHI_CHI_200", None)
os.environ.pop("SUN_MES_GHI_TOI_DA", None)
import run_eval  # noqa: E402
import mes_recorder as mr  # noqa: E402
import nap_thieu as nap  # noqa: E402

TAG = run_eval.UNSCORED_TAG
UN = [TAG + " chi_ra_top khong co fn — khong cham dung sai", TAG + " khong chi ra line nao"]
BIMAT = ("Bearer", "eyJ", "gsk_")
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


def chay(fn, *a, **kw):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rv = fn(*a, **kw)
    return rv, buf.getvalue()


def t(ok=True, errs=None, **kw):
    d = {"id": kw.pop("id", "X"), "question": "q", "ok": ok, "errors": errs or [], "seconds": 1.0}
    d.update(kw)
    return d


def cho_cong():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Resp:
    def __init__(self, st):
        self.status_code = st


TMP = tempfile.mkdtemp(prefix="b53a5t_")
_orig_report_dir = run_eval.REPORT_DIR
_orig_snap = mr.SNAP_DIR
_orig_tran = mr.GHI_TOI_DA
_orig_auth = nap._auth_header
_orig_ghi = nap.ghi
srvs = []
try:
    run_eval.REPORT_DIR = os.path.join(TMP, "reports")
    os.makedirs(run_eval.REPORT_DIR)

    # ===== T1. cham diem: tu va mau cung tap (doi chieu doc lap, ngau nhien) =====
    rng = random.Random(53)
    loi_tron = 0
    for vong in range(300):
        chs = []
        for ci in range(rng.randint(0, 4)):
            turns = []
            for ti in range(rng.randint(1, 6)):
                kind = rng.choice(["dat", "sai", "chua", "tron"])
                errs = {"dat": [], "sai": ["so 12 lech 15"], "chua": list(UN),
                        "tron": UN[:1] + ["min_rows 0 < 1"]}[kind]
                turns.append(t(kind == "dat", errs, id="H%d.%d" % (ci, ti),
                               missing=rng.random() < 0.3, rate_limited=rng.random() < 0.2))
            chs.append({"id": "H%d" % ci, "turns": turns})
        sc = run_eval.score_chains(chs)
        alls = [x for c in chs for x in c["turns"]]
        da = [x for x in alls if not (not x["ok"] and x["errors"] and all(e.startswith(TAG) for e in x["errors"]))]
        sau = [x for c in chs for i, x in enumerate(c["turns"]) if 1 <= i <= 3 and x in da]
        ch_da = [c for c in chs if any(x in da for x in c["turns"])]
        ch_dat = [c for c in ch_da if all(x["ok"] for x in c["turns"] if x in da)]
        mong = (sum(x["ok"] for x in da), len(da), sum(x["ok"] for x in sau), len(sau), len(ch_dat), len(ch_da),
                len(alls) - len(da), len(chs) - len(ch_da))
        co = (sc["turns_passed"], sc["turns_total"], sc["later_passed"], sc["later_total"], sc["chains_passed"],
              sc["chains_total"], sc["unscored"], sc["chains_unscored"])
        bat_bien = (sc["missing_blocking"] + sc["missing_minor"] + sc["missing_unscored"] == sc["missing"]
                    and sc["turns_passed"] <= sc["turns_total"] and sc["chains_passed"] <= sc["chains_total"]
                    and (sc["turns_total"] or sc["turn_score"] == 0.0))
        if mong != co or not bat_bien:
            loi_tron += 1
            if loi_tron == 1:
                print("  vi du lech:", mong, co, sc)
    check("T1.1 300 bo ngau nhien: tu/mau (luot, luot 2-4, chuoi) khop dem doc lap; chan+phu+chua cham = thieu",
          loi_tron == 0)

    # T1.2 luot co ca note lan loi that -> SAI, chuoi sai, nam trong mau
    sc = run_eval.score_chains([{"id": "H", "turns": [t(), t(False, UN[:1] + ["min_rows 0 < 1"])]}])
    check("T1.2 note + loi that: luot 1/2, chuoi 0/1, chua cham 0 (%s)" % sc,
          (sc["turns_passed"], sc["turns_total"], sc["chains_passed"], sc["chains_total"], sc["unscored"])
          == (1, 2, 0, 1, 0))
    # T1.3 chuoi toan chua cham + chuoi khac SAI: chuoi toan chua cham khong vao mau, khong tinh 'dat'
    sc = run_eval.score_chains([{"id": "A", "turns": [t(False, UN), t(False, UN)]},
                                {"id": "B", "turns": [t(False, ["x"])]}])
    check("T1.3 chuoi toan chua cham bi loai, chuoi SAI giu: chuoi 0/1, chuoi chua cham 1 (%s)" % sc,
          sc["chains_total"] == 1 and sc["chains_passed"] == 0 and sc["chains_unscored"] == 1
          and sc["later_total"] == 0 and sc["later_score"] == 0.0)
    # T1.4 mau rong (khong chuoi) -> moi ti le 0, khong chia 0
    sc = run_eval.score_chains([])
    check("T1.4 score_chains([]) -> 0/0 moi muc", sc["turns_total"] == sc["chains_total"] == sc["later_total"] == 0
          and sc["turn_score"] == sc["chain_score"] == sc["later_score"] == 0.0)
    # T1.5 luot 5+ chua cham khong anh huong mau luot 2-4
    sc = run_eval.score_chains([{"id": "A", "turns": [t(), t(), t(), t(), t(False, UN), t(False, ["x"])]}])
    check("T1.5 luot 5-6 khong vao luot 2-4; luot 4/5 (%s)" % sc,
          sc["later_total"] == 3 and sc["later_passed"] == 3 and sc["turns_total"] == 5 and sc["turns_passed"] == 4)
    # T1.6 loi khong phai chuoi (None / so) khong lam vo is_unscored va khong bi coi la chua cham
    check("T1.6 errors co None / so -> khong chua cham, khong vo",
          not run_eval.is_unscored(t(False, [None, 5])) and not run_eval.is_unscored(t(False, UN + [None])))
    # T1.7 tien to co khoang trang dau -> khong phai chua cham (tien to phai dung o dau)
    check("T1.7 ' [chua co dap an]...' (khoang trang dau) -> van SAI",
          not run_eval.is_unscored(t(False, [" " + UN[0]])))

    # ===== T2. _report / --min-score: DIEM tren mau da tru =====
    res = [t(False, UN, id="A1"), t(False, UN, id="A2")]
    score, out = chay(run_eval._report, "t2a", "x", res, [{"id": "A", "turns": res, "ok": False}])
    md = open(os.path.join(run_eval.REPORT_DIR, "eval_t2a.md"), encoding="utf-8").read()
    check("T2.1 toan chua cham (co chuoi): DIEM 0/0, chuoi 0/0, bang chuoi 'chua cham' (%r)"
          % [ln for ln in out.splitlines() if ln.startswith(("DIEM", "HOI"))],
          score == 0.0 and "DIEM: 0/0" in out and "chuoi dat het 0/0" in out and "| A |  | chua cham |" in md)
    res = [t(id="B1"), t(False, ["so lech"], id="B2"), t(False, UN, id="B3"), t(False, UN + ["x"], id="B4")]
    score, out = chay(run_eval._report, "t2b", "x", res, [])
    js = json.load(open(os.path.join(run_eval.REPORT_DIR, "eval_t2b.json"), encoding="utf-8"))
    check("T2.2 DIEM 1/3 (note+loi that van trong mau), chua cham 1; json passed/total khop score",
          "DIEM: 1/3 = 33.3% · chua cham 1" in out and js["total"] == 3 and js["passed"] == 1
          and js["unscored"] == 1 and abs(js["score"] - js["passed"] / js["total"] * 100) < 1e-9)

    # ===== T3. rescore bao cao cu =====
    # bao cao cu: co unscored=True nhung errors nay la loi that (vd bo cham doi) -> rescore phai tinh lai = SAI
    old = {"results": [t(False, ["so 3 lech 4"], id="R1.1", unscored=True, missing=True),
                       t(True, [], id="R1.2", unscored=True)]}
    p_old = os.path.join(TMP, "eval_cu_t3.json")
    json.dump(old, open(p_old, "w", encoding="utf-8"))
    chains = [{"id": "R1", "topic": "", "turns": [{"id": "R1.%d" % i, "question": "q", "expect": {}} for i in (1, 2)]}]
    rc, out = chay(run_eval.rescore, p_old, [], chains)
    check("T3.1 rescore: co unscored cu sai bi bo, tinh lai tu errors -> luot 1/2, chan 1 (%r)"
          % [ln for ln in out.splitlines() if "HOI" in ln or "thieu" in ln],
          "luot 1/2" in out and "chua cham 0 luot" in out and "chan: sai + thieu 1" in out)
    # bao cao cu toan chua cham -> rescore khong vo, DIEM 0/0
    old = {"results": [t(False, UN, id="R1.1"), t(False, UN, id="R1.2")]}
    json.dump(old, open(p_old, "w", encoding="utf-8"))
    rc, out = chay(run_eval.rescore, p_old, [], chains)
    check("T3.2 rescore toan chua cham -> DIEM 0/0, chuoi 0/0, khong vo", "DIEM: 0/0" in out
          and "chuoi dat het 0/0" in out and "chua cham 2 luot, 1 chuoi" in out)

    # ===== T4. nap_thieu loc: duong / ky tu xau =====
    snap = os.path.join(TMP, "snap")
    os.makedirs(os.path.join(snap, "TMS"))
    os.makedirs(os.path.join(snap, "DJVN"))
    base = "TMS GET /api/rest/v1/inspection/search?factoryPks=FAC01-6&from=2026-12-31&to=2027-01-01"
    xau = ["TMS GET /api/%2e%2e/pools?factoryPks=FAC01-6",
           "TMS GET /api/rest/%2E%2E/x?factoryPks=FAC01-6",
           "TMS GET /api/rest/v1/a/..;/x?factoryPks=FAC01-6",
           "TMS GET /api/rest/v1/a%3B/x?factoryPks=FAC01-6",
           "TMS GET /api/rest/v1/./x?factoryPks=FAC01-6",
           "TMS GET /api/rest/v1/a%2fb?factoryPks=FAC01-6",
           "TMS GET /api\\..\\pools?factoryPks=FAC01-6"]
    kq = nap.loc(xau, snap)
    check("T4.1 %%2e / %%2E / ..; / %%3B / . / %%2f / \\ -> deu bo, 0 dong can (%s)" % kq["bo"],
          not kq["can"] and not kq["post"] and sum(kq["bo"].values()) == len(xau)
          and kq["bo"].get("duong xau (.. ; ma hoa)") == len(xau) - 1)
    nul = "TMS GET /api/rest/v1/x\x00y?factoryPks=FAC01-6"
    kq = nap.loc([nul, "TMS GET /api/rest/v1/z\x00?factoryPks=FAC01-6"], snap)
    # VAT (tester B53a5): NUL lot vao danh sach 'can' (dem sai so dong can nap). Khong goi mang duoc vi httpx
    # nem InvalidURL truoc khi ket noi -> chi kiem tinh chat an toan: 0 lan toi upstream, chi ten loi, an 1 o tran.
    n_nul = []
    import httpx as _hx
    _real_send = _hx.Client.send
    _hx.Client.send = lambda *a, **k: n_nul.append(1) or Resp(200)
    try:
        r_nul, o_nul = chay(nap.ghi, kq["can"], {"TMS": "http://127.0.0.1:9"}, 20, "Bearer eyJx")
    finally:
        _hx.Client.send = _real_send
    # B53a6: dong NUL bi bo ngay o loc() (ly do "ky tu dieu khien") -> khong vao 'can', khong an o tran
    check("T4.2 dong co NUL -> bo o loc, 0 dong can, 0 lan gui, khong lo token (%r)" % kq["bo"],
          not n_nul and not kq["can"] and kq["bo"].get("ky tu dieu khien") == 2 and r_nul["canh_bao"] == 0
          and not any(x in o_nul for x in BIMAT))
    # NBSP / BOM / zero-width o dau dong, giua cac truong, cuoi dong -> mot dong
    v = ["\ufeff" + base, base.replace(" ", "\u00a0"), base.replace(" ", "\u200b ") + "\u00a0", base + "\r", "\t" + base]
    kq = nap.loc(v, snap)
    check("T4.3 BOM / NBSP / ZW / CR / tab quanh truong -> 1 dong can (%s)" % len(kq["can"]),
          len(kq["can"]) == 1 and kq["can"][0]["query"].endswith("to=2027-01-01"))
    # trung khac thu tu tham so / chi khac _t -> 1 dong (khoa _key sap xep, bo _t)
    kq = nap.loc([base, "TMS GET /api/rest/v1/inspection/search?to=2027-01-01&from=2026-12-31&factoryPks=FAC01-6",
                  base + "&_t=123", base + "&timestamp=9"], snap)
    check("T4.4 trung khac thu tu / chi khac _t, timestamp -> 1 dong (%d)" % len(kq["can"]), len(kq["can"]) == 1)
    # pk: rong, chu thuong, hai pk, pk nha may kia, pk cu
    pk = ["TMS GET /api/rest/v1/a?factoryPks=", "TMS GET /api/rest/v1/a?factoryPks=fac01-6",
          "TMS GET /api/rest/v1/a?factoryPks=FAC01-6&factoryPks=DJVN1-13",
          "TMS GET /api/rest/v1/a?factoryPks=DJVN1-13", "DJVN GET /api/rest/v1/a?factoryPks=FAC01-6",
          "DJVN GET /api/rest/v1/a?factoryPks=DJVN1-6", "DJVN GET /api/rest/v1/a?factoryPk=DJVN1-6",
          "TMS GET /api/rest/v1/a?factoryPks=FAC01-6,FAC01-7", "DJVN GET /api/rest/v1/a?factorypks=DJVN1-13"]
    kq = nap.loc(pk, snap)
    check("T4.5 pk rong / chu thuong / 2 pk / nha may kia / DJVN1-6 / danh sach / sai hoa-thuong ten -> bo het (%s)"
          % [i["query"] for i in kq["can"]], not kq["can"] and kq["bo"].get("pk khong hien hanh") == len(pk))
    # factory chu thuong / nha may la -> sai dang
    kq = nap.loc(["tms GET /api/rest/v1/a?factoryPks=FAC01-6", "FAC01 GET /api/rest/v1/a?factoryPks=FAC01-6"], snap)
    check("T4.6 factory 'tms' / 'FAC01' -> sai dang", kq["bo"].get("dong rong / sai dang") == 2 and not kq["can"])
    # POST ngoai danh sach POST doc cua proxy -> khong duoc lot vao 'can' (GET) hay bi gui
    kq = nap.loc(["TMS POST /api/rest/v1/production/save?factoryPks=FAC01-6",
                  "TMS post /api/rest/v1/process-defect/search-v2?factoryPks=FAC01-6"], snap)
    check("T4.7 POST (ke ca 'post' thuong) chi o muc bao rieng, khong o 'can'",
          not kq["can"] and len(kq["post"]) == 2)
    # dong ghi do proxy (u.query) co ky tu ma hoa -> khoa nap_thieu khop khoa proxy
    q = "TMS GET /api/rest/v1/a?factoryPks=FAC01-6&name=ROTOR%20ASS%27Y&k=%EA%B0%80"
    kq = nap.loc([q], snap)
    it = kq["can"][0]
    check("T4.8 query ma hoa (%%20, %%27, tieng Han) -> khoa = _key proxy",
          it["key"] == mr._key("TMS", "/api/rest/v1/a", parse_qsl("factoryPks=FAC01-6&name=ROTOR%20ASS%27Y&k=%EA%B0%80",
                                                                   keep_blank_values=True), "GET", b""))

    # ===== T5. nap_thieu main / ghi: 0 mang khi liet ke, tran 20, khong lo bi mat =====
    goi = []
    nap.ghi = lambda *a, **k: goi.append("ghi") or {"ghi": 0, "canh_bao": 0, "bo_qua_tran": 0}
    nap._auth_header = lambda: goi.append("auth") or "Bearer x"
    log = os.path.join(TMP, "m.log")
    leak = "TMS GET /api/rest/v1/a?factoryPks=FAC01-6&from=2026-01-01"
    open(log, "w", encoding="utf-8").write(base + "\n" + leak + "\n")
    import httpx
    _orig_httpx_get = httpx.get
    httpx.get = lambda *a, **k: goi.append("httpx") or Resp(200)
    try:
        rc, out = chay(nap.main, ["--log", log, "--snap-dir", snap])
    finally:
        httpx.get = _orig_httpx_get
    check("T5.1 mac dinh (khong --ghi): 0 lan ghi / auth / httpx, ma 0 (%s)" % goi, goi == [] and rc == 0)
    nap.ghi = _orig_ghi
    nap._auth_header = _orig_auth

    items = [{"factory": "TMS", "path": "/api/rest/v1/p%d" % i, "query": "factoryPks=FAC01-6", "key": str(i)}
             for i in range(25)]
    for env in (None, "", "0", "-3", "abc", "20"):
        if env is None:
            os.environ.pop("SUN_MES_GHI_TOI_DA", None)
        else:
            os.environ["SUN_MES_GHI_TOI_DA"] = env
        n = []
        tran = mr._doc_tran(os.getenv("SUN_MES_GHI_TOI_DA"))
        kq, _ = chay(nap.ghi, items, {"TMS": "http://127.0.0.1:9"}, tran, "Bearer x",
                     get=lambda u, **k: n.append(u) or Resp(200))
        check("T5.2 SUN_MES_GHI_TOI_DA=%r -> tran 20: 20 lan goi, 5 bo qua (%d)" % (env, len(n)),
              len(n) == 20 and kq["bo_qua_tran"] == 5)
    os.environ.pop("SUN_MES_GHI_TOI_DA", None)
    # canh bao (403 / loi mang) cung an tran -> 25 dong toan loi van chi 20 lan
    n = []
    kq, _ = chay(nap.ghi, items, {"TMS": "http://127.0.0.1:9"}, 20, "Bearer x",
                 get=lambda u, **k: n.append(u) or Resp(403))
    check("T5.3 toan 403 -> van dung o 20 lan goi", len(n) == 20 and kq["canh_bao"] == 20)

    TOK = "eyJhbGciOiJIUzI1NiJ9.gsk_bimat.xyz"

    def _no(u, **k):
        raise RuntimeError("401 for url %s headers {'Authorization': 'Bearer %s'}" % (u, TOK))
    kq, out = chay(nap.ghi, items[:2], {"TMS": "http://127.0.0.1:9"}, 20, "Bearer " + TOK, get=_no)
    check("T5.4 ngoai le chua token -> stdout chi ten loi, khong Bearer / eyJ / gsk_ (%r)" % out.splitlines()[:1],
          kq["canh_bao"] == 2 and not any(s in out for s in BIMAT) and "RuntimeError" in out)
    # main --ghi voi token dung nhung stdout khong lo (ham get gia qua ghi that)
    nap._auth_header = lambda: "Bearer " + TOK
    _g = nap.ghi
    nap.ghi = lambda it, px, tr, au, get=None: _g(it, px, tr, au, get=lambda u, **k: Resp(200))
    rc, out = chay(nap.main, ["--log", log, "--snap-dir", snap, "--ghi"])
    nap.ghi = _orig_ghi
    nap._auth_header = _orig_auth
    check("T5.5 main --ghi: stdout khong Bearer / eyJ / gsk_, ghi 2 (%r)" % out.splitlines()[-1:],
          not any(s in out for s in BIMAT) and "ghi 2 ·" in out and rc == 0)
    # token chi khoang trang / 'Bearer' tran -> dung (auth.strip() == 'Bearer')
    for au in ("Bearer ", "Bearer", "Bearer   "):
        nap._auth_header = lambda au=au: au
        nap.ghi = lambda *a, **k: goi.append("ghi2")
        rc, out = chay(nap.main, ["--log", log, "--snap-dir", snap, "--ghi"])
        check("T5.6 auth=%r -> dung ma 2, khong goi" % au, rc == 2 and "ghi2" not in goi)
    nap.ghi = _orig_ghi
    nap._auth_header = _orig_auth

    # ===== T6. mes_recorder SUN_GHI_CHI_200 =====
    seen = []

    class Up(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _do(self):
            seen.append(self.path)
            st = int(self.path.split("/st")[1].split("?")[0]) if "/st" in self.path else 200
            body = b'{"ok":1}'
            self.send_response(st)
            if st == 302:
                self.send_header("Location", "http://127.0.0.1:9/login")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = _do
        do_POST = _do

    up_port = cho_cong()
    up = ThreadingHTTPServer(("127.0.0.1", up_port), Up)
    threading.Thread(target=up.serve_forever, daemon=True).start()
    srvs.append(up)
    snap2 = os.path.join(TMP, "snap2")
    os.makedirs(snap2)
    mr.SNAP_DIR = snap2
    mr.GHI_TOI_DA = 0
    px = cho_cong()
    srvs.append(mr.serve(px, "TMS", "http://127.0.0.1:%d" % up_port, "record", bind="127.0.0.1"))
    U = "http://127.0.0.1:%d" % px

    def files():
        out = []
        for d, _, fs in os.walk(snap2):
            out += [os.path.relpath(os.path.join(d, f), snap2) for f in fs]
        return sorted(out)

    def key(path, q):
        return mr._key("TMS", path, parse_qsl(q, keep_blank_values=True), "GET", b"")

    # bat: 500 / 404 / 302 khong luu, van tra nguyen status; 200 luu
    os.environ["SUN_GHI_CHI_200"] = "1"
    sts = {}
    for st in (500, 404, 302, 200):
        r = httpx.get(U + "/api/rest/v1/st%d?factoryPks=FAC01-6" % st, timeout=10, follow_redirects=False)
        sts[st] = r.status_code
    luu = files()
    check("T6.1 bat: 500/404/302 tra nguyen status cho ben goi (%s)" % sts,
          sts == {500: 500, 404: 404, 302: 302, 200: 200})
    check("T6.2 bat: chi luu ban 200, khong file nao khac (ke ca missing.log) (%s)" % luu,
          luu == [os.path.join("TMS", key("/api/rest/v1/st200", "factoryPks=FAC01-6") + ".json.gz")])
    # goi lai 500: khong co ban ghi -> goi upstream lan nua (khong phat lai loi)
    n0 = len(seen)
    httpx.get(U + "/api/rest/v1/st500?factoryPks=FAC01-6", timeout=10)
    check("T6.3 bat: 500 lan 2 van goi upstream (khong luu loi de phat lai)", len(seen) == n0 + 1)
    # bat: duong xau / POST ngoai danh sach / ngoai /api/ van bi chan, khong goi upstream, khong ghi
    n0 = len(seen)
    f0 = files()
    r1 = httpx.get(U + "/api/rest/v1/a/..;/st500?factoryPks=FAC01-6", timeout=10)
    r2 = httpx.post(U + "/api/rest/v1/production/save", content=b"{}", timeout=10)
    r3 = httpx.get(U + "/pools/default", timeout=10)
    # B104: request bi chan ghi vao chan.log (log, khong phai ban ghi) -> loai khoi "file moi" nhu missing.log
    check("T6.4 bat: ..; / POST ghi / ngoai /api/ -> 599, 0 lan upstream, 0 file moi ngoai missing.log / chan.log",
          (r1.status_code, r2.status_code, r3.status_code) == (599, 599, 599) and len(seen) == n0
          and [f for f in files() if f not in f0 and f not in ("missing.log", "chan.log")] == [])
    # tran van tinh cho phan hoi khong luu (khong goi MES vo han khi MES tra loi)
    mr.GHI_TOI_DA = 2
    mr._DA_GHI["n"] = 0
    n0 = len(seen)
    for i in range(4):
        httpx.get(U + "/api/rest/v1/st500?factoryPks=FAC01-6&i=%d" % i, timeout=10)
    check("T6.5 bat + tran 2: 4 lan 500 -> chi 2 lan toi upstream (%d)" % (len(seen) - n0), len(seen) - n0 == 2)
    mr.GHI_TOI_DA = 0
    # mac dinh (khong dat / rong) -> 500 van luu nhu truoc
    for val in (None, ""):
        if val is None:
            os.environ.pop("SUN_GHI_CHI_200", None)
        else:
            os.environ["SUN_GHI_CHI_200"] = val
        q = "factoryPks=FAC01-6&v=%r" % val
        httpx.get(U + "/api/rest/v1/st500?" + q, timeout=10)
        check("T6.6 SUN_GHI_CHI_200=%r -> 500 van luu (hanh vi cu)" % (val,),
              os.path.exists(os.path.join(snap2, "TMS", key("/api/rest/v1/st500", q) + ".json.gz")))
    os.environ.pop("SUN_GHI_CHI_200", None)
    # file ghi khong chua Authorization (header khong vao ban ghi)
    httpx.get(U + "/api/rest/v1/st200?factoryPks=FAC01-6&z=1", headers={"Authorization": "Bearer " + TOK},
              timeout=10)
    import gzip
    noi = ""
    for f in files():
        if f.endswith(".gz"):
            noi += gzip.open(os.path.join(snap2, f), "rt", encoding="utf-8").read()
    check("T6.7 ban ghi khong chua token (Bearer / eyJ / gsk_)", not any(s in noi for s in BIMAT))
finally:
    for s in srvs:
        s.shutdown()
        s.server_close()
    run_eval.REPORT_DIR = _orig_report_dir
    mr.SNAP_DIR = _orig_snap
    mr.GHI_TOI_DA = _orig_tran
    nap._auth_header = _orig_auth
    nap.ghi = _orig_ghi
    os.environ.pop("SUN_GHI_CHI_200", None)
    os.environ.pop("SUN_MES_GHI_TOI_DA", None)
    shutil.rmtree(TMP, ignore_errors=True)

print("%d/%d ca dung" % (cases - fails, cases))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
