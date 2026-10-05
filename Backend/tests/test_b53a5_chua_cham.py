# -*- coding: utf-8 -*-
"""B53a5 — luot "chua cham" ([chua co dap an]) bi loai khoi moi mau so cua eval lop H, va nap_thieu.py.

Khong goi Sun / Groq / MES: phan hoi Sun gia (patch run_eval.ask), upstream MES la server http GIA tren 127.0.0.1.
Bao cao / ban ghi / log viet vao thu muc tam (tempfile.mkdtemp), xoa dung bien do o cuoi.
Chay: python tests/test_b53a5_chua_cham.py (tu thu muc Backend).
"""
import contextlib
import io
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
EVAL_DIR = os.path.join(BACKEND, "tests", "eval")
sys.path.insert(0, EVAL_DIR)

os.environ.pop("SUN_MES_HOST", None)
os.environ.pop("SUN_PROXY_BIND", None)
os.environ.pop("SUN_GHI_CHI_200", None)
import run_eval  # noqa: E402
import expected as exp  # noqa: E402
import mes_recorder as mr  # noqa: E402
import nap_thieu as nap  # noqa: E402

TAG = run_eval.UNSCORED_TAG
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


UN = [TAG + " chi_ra_top khong co fn — khong cham dung sai", TAG + " khong chi ra line nao"]


def cho_cong():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


TMP = tempfile.mkdtemp(prefix="b53a5_")
_orig_report_dir = run_eval.REPORT_DIR
_orig_missing = run_eval.MISSING_LOG
_orig_names = exp.names
_orig_ask = run_eval.ask
_orig_snap = mr.SNAP_DIR
_orig_tran = mr.GHI_TOI_DA
srvs = []
try:
    run_eval.REPORT_DIR = os.path.join(TMP, "reports")
    os.makedirs(run_eval.REPORT_DIR)
    run_eval.MISSING_LOG = os.path.join(TMP, "missing_eval.log")

    # --- 1. is_unscored ---
    check("1.1 chi loi [chua co dap an] -> chua cham", run_eval.is_unscored(t(False, UN)))
    check("1.2 kem loi so that -> KHONG chua cham (van SAI)",
          not run_eval.is_unscored(t(False, UN + ["so 12 lech dap an 15"])))
    check("1.3 luot dat -> khong chua cham", not run_eval.is_unscored(t(True, [])))
    check("1.4 SAI khong loi (bao cao hong) -> khong chua cham", not run_eval.is_unscored(t(False, [])))
    check("1.5 tien to o giua chuoi khong tinh", not run_eval.is_unscored(t(False, ["loi x " + TAG])))
    check("1.6 co unscored=True (bao cao moi) -> chua cham", run_eval.is_unscored(t(False, ["x"], unscored=True)))

    # --- 2. chi_ra_top khong fn: moi thong bao deu mang tien to ---
    def _rl(rows, text):
        return {"decision": {"entity": "defect", "filters": {}, "group_by": ["line"]},
                "planner_result": {"data": rows}, "blocks": [], "chat_text": text}
    exp.names = lambda f, k: {"CA01": "CASE ASS'Y - A", "MO01": "MOTOR ASS'Y - A", "RA01": "ROTOR ASS'Y - A"}
    for ten, text in (("rong", ""), ("chi ra 1", "MO01 nhieu nhat")):
        e = run_eval.Checker({"factory": "TMS"}, _rl([], text)).chi_ra_top({"kind": "line"})
        check("2 khong fn (%s) -> moi loi co tien to (%s)" % (ten, e), e and all(x.startswith(TAG) for x in e))
    # Dieu phoi chon b: liet ke qua max_others la loi THAT -> SAI, khong phai "chua cham"
    e = run_eval.Checker({"factory": "TMS"}, _rl([], "CA01, MO01, RA01")).chi_ra_top({"kind": "line"})
    check("2.3 khong fn + liet ke 3 line -> SAI that, khong chua cham (%s)" % e,
          e and not run_eval.is_unscored(t(False, e)) and any(x.startswith("liet ke 3 line") for x in e))
    # H12.2: Sun tra lai ca bang OEE 5 line (BA00..SA01) cho "line nao thap nhat?"
    _n5 = {"BA00": "BA00 LINE", "CA01": "CASE ASS'Y - A", "MO01": "MOTOR ASS'Y - A", "RA01": "ROTOR ASS'Y - A",
           "SA01": "SA01 LINE"}
    exp.names = lambda f, k: _n5
    rows5 = [{"line": c, "oee_pct": 50 + i} for i, c in enumerate(_n5)]
    e = run_eval.score_resp({"id": "H12.2", "factory": "TMS", "expect": {"chi_ra_top": {"kind": "line"}}},
                            _rl(rows5, "OEE theo line: BA00, CA01, MO01, RA01, SA01"))
    r12 = t(False, e, id="H12.2")
    sc = run_eval.score_chains([{"id": "H12", "turns": [t(), r12]}])
    check("2.5 H12.2 liet ke 5 line -> SAI, khong chua cham; chuoi 0/1, luot 1/2 (%s)" % e,
          not run_eval.is_unscored(r12) and sc["turns_total"] == 2 and sc["chains_passed"] == 0
          and sc["unscored"] == 0)
    exp.names = lambda f, k: {"CA01": "CASE ASS'Y - A", "MO01": "MOTOR ASS'Y - A", "RA01": "ROTOR ASS'Y - A"}
    # min_rows hong cung luot -> loi that -> SAI
    e = run_eval.score_resp({"factory": "TMS", "expect": {"chi_ra_top": {"kind": "line"}, "min_rows": 3}},
                            _rl([{"line": "MO01"}], "MO01"))
    check("2.4 chi_ra_top khong fn + min_rows hong -> khong chua cham (%s)" % e,
          not run_eval.is_unscored(t(False, e)))

    # --- 3. score_chains ---
    sc = run_eval.score_chains([{"id": "H1", "turns": [t(False, UN), t(False, UN)]}])
    check("3.1 moi luot chua cham -> mau 0, diem 0, khong chia 0 (%s)" % sc,
          sc["turns_total"] == 0 and sc["turn_score"] == 0.0 and sc["later_total"] == 0
          and sc["chains_total"] == 0 and sc["chain_score"] == 0.0 and sc["unscored"] == 2
          and sc["chains_unscored"] == 1)
    sc = run_eval.score_chains([{"id": "H1", "turns": [t(), t(False, UN), t(False, ["so lech"]), t()]}])
    check("3.2 tu/mau cung tap: luot 2/3, luot 2-4 1/2, chuoi 0/1 (%s)" % sc,
          (sc["turns_passed"], sc["turns_total"], sc["later_passed"], sc["later_total"],
           sc["chains_passed"], sc["chains_total"], sc["unscored"]) == (2, 3, 1, 2, 0, 1, 1))
    sc = run_eval.score_chains([{"id": "H1", "turns": [t(), t(False, UN)]},
                                {"id": "H2", "turns": [t(False, UN)]}])
    check("3.3 chuoi dat khi moi luot da cham dat; chuoi toan chua cham bi loai (%s)" % sc,
          sc["chains_passed"] == 1 and sc["chains_total"] == 1 and sc["chain_score"] == 100.0)
    check("3.4 chain_ok: [] -> False, toan chua cham -> False, dat + chua cham -> True",
          not run_eval.chain_ok([]) and not run_eval.chain_ok([t(False, UN)])
          and run_eval.chain_ok([t(), t(False, UN)]))
    sc = run_eval.score_chains([{"id": "H1", "turns": [
        t(False, UN, missing=True), t(False, ["so lech"], missing=True), t(True, missing=True),
        t(False, ["loi goi Sun: 429"], rate_limited=True), t(False, UN, rate_limited=True)]}])
    check("3.5 chua cham + thieu ban ghi / 429 dem dung (%s)" % sc,
          sc["missing"] == 3 and sc["missing_blocking"] == 1 and sc["missing_minor"] == 1
          and sc["missing_unscored"] == 1 and sc["rate_limited"] == 2 and sc["unscored"] == 2
          and sc["turns_total"] == 3)

    # --- 4. _report: DIEM tren mau da tru, in "chua cham N", bang chuoi + bang cau ---
    res = [t(id="H1.1"), t(False, UN, id="H1.2"), t(False, UN, id="H2.1")]
    chs = [{"id": "H1", "turns": res[:2], "ok": True}, {"id": "H2", "turns": res[2:], "ok": False}]
    score, out = chay(run_eval._report, "s1", "x", res, chs)
    md = open(os.path.join(run_eval.REPORT_DIR, "eval_s1.md"), encoding="utf-8").read()
    js = json.load(open(os.path.join(run_eval.REPORT_DIR, "eval_s1.json"), encoding="utf-8"))
    check("4.1 DIEM 1/1 = 100, chua cham 2 (%r)" % out.splitlines()[1:2],
          score == 100.0 and "DIEM: 1/1 = 100.0% · chua cham 2" in out)
    check("4.2 dong HOI THOAI in chua cham", "chua cham 2 luot, 1 chuoi" in out)
    check("4.3 md: dong tong + bang chuoi + bang cau co 'chua cham'",
          "chua cham 2" in md and "| H1 |  | dat (chua cham 1) |" in md and "| H2 |  | chua cham |" in md
          and "| H1.2 | q | chua cham |" in md)
    check("4.4 json: total = mau da tru, unscored rieng", js["total"] == 1 and js["unscored"] == 2)
    score, out = chay(run_eval._report, "s2", "x", [t(False, UN)], [])
    check("4.5 moi cau chua cham -> DIEM 0/0, khong ZeroDivisionError", score == 0.0 and "DIEM: 0/0" in out)
    score, out = chay(run_eval._report, "s3", "x", [], [])
    check("4.6 results rong -> khong chia 0", score == 0.0)

    # --- 5. rescore bao cao cu khong co raw (truoc B53a5, khong co truong unscored) ---
    old = {"results": [t(True, [], id="H1.1"), t(False, UN, id="H1.2"),
                       t(False, UN, id="H1.3", missing=True, missing_blocking=True)]}
    p_old = os.path.join(TMP, "eval_cu.json")
    json.dump(old, open(p_old, "w", encoding="utf-8"))
    chains = [{"id": "H1", "topic": "", "turns": [{"id": "H1.%d" % i, "question": "q%d" % i, "expect": {}}
                                                 for i in (1, 2, 3)]}]
    rc, out = chay(run_eval.rescore, p_old, [], chains)
    check("5.1 rescore khong raw: luot 1/1, chua cham 2 (%r)" % [ln for ln in out.splitlines() if "HOI" in ln],
          rc == 0 and "luot 1/1" in out and "chua cham 2 luot" in out)
    check("5.2 rescore: luot chua cham + thieu ban ghi khong con 'chan'", "chan: sai + thieu 0" in out
          and "chua cham 1)" in out)

    # --- 6. --min-score tinh tren mau da tru (main, Sun gia) ---
    yml = os.path.join(TMP, "cases_x.yaml")
    with open(yml, "w", encoding="utf-8") as f:
        f.write("meta: {factory: TMS}\nchains:\n  - id: HZ\n    turns:\n"
                "      - question: a\n        expect: {min_rows: 1}\n"
                "      - question: b\n        expect: {chi_ra_top: {kind: line}}\n")
    run_eval.ask = lambda *a, **k: _rl([{"line": "CA01"}], "CA01 nhieu nhat")
    old_argv = sys.argv
    try:
        sys.argv = ["run_eval", "--cases", yml, "--api-key", "k", "--min-score", "90"]
        rc, out = chay(run_eval.main)
        check("6.1 --min-score 90: 1 dat + 1 chua cham -> 100%% -> ma 0 (rc=%s)" % rc, rc == 0)
        sys.argv = ["run_eval", "--cases", yml, "--api-key", "k", "--min-score", "100.1"]
        rc, _ = chay(run_eval.main)
        check("6.2 --min-score tren 100 -> ma 1", rc == 1)
        js = sorted(f for f in os.listdir(run_eval.REPORT_DIR)
                    if f.endswith(".json") and f[5:7] == "20" and "rescore" not in f)
        last = json.load(open(os.path.join(run_eval.REPORT_DIR, js[-1]), encoding="utf-8"))
        r2 = [r for r in last["results"] if r["id"] == "HZ.2"][0]
        check("6.3 run_one gan co unscored + chuoi ok", r2["unscored"] is True and r2["missing_blocking"] is False
              and last["chains"]["results"][0]["ok"] is True)
        run_eval.ask = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("Sun sap"))
        rc, out = chay(run_eval.main)
        check("6.4 goi Sun loi -> SAI that, khong chua cham", "chua cham 0" in out and rc == 1)
    finally:
        sys.argv = old_argv
        run_eval.ask = _orig_ask

    # --- 7. dot bien: bo dong loai chua cham -> test phai bat ---
    _real = run_eval.is_unscored
    run_eval.is_unscored = lambda r: False
    try:
        sc = run_eval.score_chains([{"id": "H1", "turns": [t(), t(False, UN)]}])
        bat = not (sc["turns_total"] == 1 and sc["chains_passed"] == 1)
    finally:
        run_eval.is_unscored = _real
    check("7.1 dot bien (khong loai chua cham) bi phat hien", bat)
    # 7.2 dot bien: gan lai tien to cho loi "liet ke qua max_others" -> ca 2.5 phai bat (luot thanh chua cham)
    _real_cr = run_eval.Checker.chi_ra_top
    run_eval.Checker.chi_ra_top = lambda self, spec: [
        x if x.startswith(TAG) else TAG + " " + x for x in _real_cr(self, spec)]
    try:
        exp.names = lambda f, k: _n5
        e = run_eval.score_resp({"id": "H12.2", "factory": "TMS", "expect": {"chi_ra_top": {"kind": "line"}}},
                                _rl(rows5, "OEE theo line: BA00, CA01, MO01, RA01, SA01"))
        bat = run_eval.is_unscored(t(False, e))
    finally:
        run_eval.Checker.chi_ra_top = _real_cr
    check("7.2 dot bien (tien to cho 'liet ke qua') bi phat hien: H12.2 thanh chua cham", bat)

    # --- 8. nap_thieu: loc missing.log ---
    snap = os.path.join(TMP, "snap")
    os.makedirs(os.path.join(snap, "TMS"))
    G = "TMS GET /api/rest/v1/inspection/search?factoryCode=FAC01&factoryPks=FAC01-6&from=2026-09-01&to=2026-09-30"
    D = "DJVN GET /api/rest/v1/production/search-v2?factoryCode=DJVN1&factoryPks=DJVN1-13&from=2026-08-01"
    PO = "DJVN GET /api/rest/v1/productionOrder/search?from=2026-08-01&factoryPk=DJVN1-13&featureCode=user.create"
    CO = "TMS GET /api/rest/v1/loss-time/machine/search-v2?factoryCode=FAC01&factoryPks=FAC01-6&from=2026-08-01"
    lines = [G, G, "  " + G + "  ", G.replace(" ", " ", 2), "", "   ", " ",
             D, PO,
             "DJVN GET /api/rest/v1/production/search-v2?factoryCode=DJVN1&factoryPks=DJVN1-6&from=2026-08-01",
             "TMS GET /pools/default/buckets?x=1",
             "TMS GET /api/../pools?factoryPks=FAC01-6",
             "TMS GET /api/rest/v1/a/..;/x?factoryPks=FAC01-6",
             "TMS GET /api/rest/v1/a;x=1/b?factoryPks=FAC01-6",
             "TMS GET /api/rest/v1/inspection/search?factoryCode=FAC01&from=2026-09-01",
             "DJVN POST /api/rest/v1/process-defect/search-v2?from=2026-08-01&factoryPks=DJVN1-13",
             "TMS POST /api/rest/v1/process-defect/search-v2?from=2026-08-01",
             "DJVN POST /api/rest/v1/process-defect/search-v2?from=2026-08-01&factoryPks=DJVN1-6",
             "XYZ GET /api/rest/v1/a?factoryPks=FAC01-6", "TMS DELETE /api/rest/v1/a?factoryPks=FAC01-6",
             CO]
    # CO da co ban ghi khop _key
    from urllib.parse import parse_qsl as _pq
    _f, _m, _p, _q = nap.phan_tich(CO)
    k_co = mr._key("TMS", _p, _pq(_q, keep_blank_values=True), "GET", b"")
    open(os.path.join(snap, "TMS", k_co + ".json.gz"), "wb").close()
    kq = nap.loc(lines, snap)
    can = ["%s %s" % (i["factory"], i["path"]) for i in kq["can"]]
    check("8.1 trung / khoang trang / NBSP -> mot dong (%s)" % can,
          can.count("TMS /api/rest/v1/inspection/search") == 1)
    check("8.2 giu DJVN1-13 (factoryPks va factoryPk), bo DJVN1-6",
          len(kq["can"]) == 3 and any(i["path"].endswith("productionOrder/search") for i in kq["can"])
          and not any("DJVN1-6" in i["query"] for i in kq["can"] + kq["post"]))
    check("8.3 POST bao rieng (2: DJVN1-13 + TMS khong pk), POST DJVN1-6 bo",
          len(kq["post"]) == 2 and all(i["method"] == "POST" for i in kq["post"]))
    check("8.4 da co ban ghi -> bo (%d)" % kq["da_co"], kq["da_co"] == 1 and not any("loss-time" in c for c in can))
    check("8.5 /pools/ -> ngoai /api/", kq["bo"].get("ngoai /api/") == 1)
    check("8.6 .. va ; -> duong xau (%s)" % kq["bo"], kq["bo"].get("duong xau (.. ; ma hoa)") == 3)
    check("8.7 dong rong / NBSP / factory la -> sai dang", kq["bo"].get("dong rong / sai dang") == 4)
    check("8.8 GET khong pk -> bo", kq["bo"].get("pk khong hien hanh") == 3)
    check("8.9 method khac -> bo", kq["bo"].get("method khac") == 1)
    check("8.10 key cua GET khop _key cua proxy",
          all(i["key"] == mr._key(i["factory"], i["path"], _pq(i["query"], keep_blank_values=True), "GET", b"")
              for i in kq["can"]))

    log1 = os.path.join(TMP, "m1.log")
    log2 = os.path.join(TMP, "m2.log")
    open(log1, "w", encoding="utf-8").write("\n".join(lines[:9]) + "\n")
    open(log2, "w", encoding="utf-8").write("\n".join(lines[9:]) + "\n" + G + "\n")
    rc, out = chay(nap.main, ["--log", log1, "--log", log2, "--log", os.path.join(TMP, "khong_co.log"),
                              "--snap-dir", snap])
    check("8.11 che do liet ke: nhieu log, khu trung qua log, log thieu chi canh bao (%r)" % out.splitlines()[:2],
          rc == 0 and "GET can nap: 3 · POST (bo, khong co body): 2 · da co ban ghi: 1" in out)

    # --- 9. nap_thieu --ghi qua proxy GIA: status != 200 canh bao, tran, khong lo token ---
    seen = []

    class Up(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            seen.append((self.path, self.headers.get("Authorization")))
            st = 403 if "production/search-v2" in self.path else 200
            body = b'{"ok":1}'
            self.send_response(st)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    up_port = cho_cong()
    up = ThreadingHTTPServer(("127.0.0.1", up_port), Up)
    threading.Thread(target=up.serve_forever, daemon=True).start()
    srvs.append(up)
    # proxy ghi that (mes_recorder) tro vao upstream gia, luu vao snap tam
    mr.SNAP_DIR = snap
    mr.GHI_TOI_DA = 0
    os.environ["SUN_GHI_CHI_200"] = "1"
    px_port = cho_cong()
    srvs.append(mr.serve(px_port, "TMS", "http://127.0.0.1:%d" % up_port, "record", bind="127.0.0.1"))
    px2_port = cho_cong()
    srvs.append(mr.serve(px2_port, "DJVN", "http://127.0.0.1:%d" % up_port, "record", bind="127.0.0.1"))
    TOK = "eyJhbGciOiJIUzI1NiJ9.gsk_bimat.xyz"
    nap._auth_header = lambda: "Bearer " + TOK
    os.environ["SUN_MES_GHI_TOI_DA"] = "20"
    args = ["--log", log1, "--log", log2, "--snap-dir", snap, "--ghi",
            "--proxy-tms", "http://127.0.0.1:%d" % px_port, "--proxy-djvn", "http://127.0.0.1:%d" % px2_port]
    rc, out = chay(nap.main, args)
    check("9.1 --ghi: 2 ghi + 1 canh bao 403, ma 1 (%r)" % out.splitlines()[-1:],
          "ghi 2 · canh bao 1" in out and rc == 1 and "403, khong luu" in out)
    check("9.2 stdout khong chua Bearer / eyJ / gsk_", not any(s in out for s in ("Bearer", "eyJ", "gsk_")))
    check("9.3 Authorization toi upstream dung token", seen and all(a == "Bearer " + TOK for _, a in seen))
    rc, out = chay(nap.main, args[:6])
    check("9.4 chay lai liet ke: con 1 GET (cai 403 khong luu) (%r)" % out.splitlines()[:1],
          "GET can nap: 1 ·" in out and "production/search-v2" in out)
    check("9.5 POST khong bao gio duoc gui", not any("process-defect" in p for p, _ in seen))
    n0 = len(seen)
    os.environ["SUN_MES_GHI_TOI_DA"] = "1"
    extra = os.path.join(TMP, "m3.log")
    open(extra, "w", encoding="utf-8").write(
        "TMS GET /api/rest/v1/a?factoryPks=FAC01-6\nTMS GET /api/rest/v1/b?factoryPks=FAC01-6\n")
    rc, out = chay(nap.main, ["--log", extra, "--snap-dir", snap, "--ghi",
                              "--proxy-tms", "http://127.0.0.1:%d" % px_port])
    check("9.6 tran 1 -> chi 1 lan goi, 1 bo qua vi tran (%r)" % out.splitlines()[-1:],
          len(seen) - n0 == 1 and "bo qua vi tran 1" in out)
    nap._auth_header = lambda: "Bearer "
    n0 = len(seen)
    rc, out = chay(nap.main, ["--log", extra, "--snap-dir", snap, "--ghi",
                              "--proxy-tms", "http://127.0.0.1:%d" % px_port])
    check("9.7 khong token -> dung, ma 2, khong goi", rc == 2 and len(seen) == n0)
    rc, out = chay(nap.main, ["--log", extra, "--snap-dir", snap])
    check("9.8 khong --ghi -> khong goi gi", len(seen) == n0 and rc == 0)

    # --- 10. proxy: khong SUN_GHI_CHI_200 -> giu hanh vi cu (luu ca 4xx) ---
    os.environ.pop("SUN_GHI_CHI_200", None)
    import httpx
    r = httpx.get("http://127.0.0.1:%d/api/rest/v1/production/search-v2?factoryPks=X" % px_port, timeout=10)
    k4 = mr._key("TMS", "/api/rest/v1/production/search-v2", [("factoryPks", "X")], "GET", b"")
    check("10.1 khong dat co -> 403 van luu nhu truoc (B53a3)", r.status_code == 403
          and os.path.exists(os.path.join(snap, "TMS", k4 + ".json.gz")))
finally:
    for s in srvs:
        s.shutdown()
        s.server_close()
    run_eval.REPORT_DIR = _orig_report_dir
    run_eval.MISSING_LOG = _orig_missing
    exp.names = _orig_names
    mr.SNAP_DIR = _orig_snap
    mr.GHI_TOI_DA = _orig_tran
    shutil.rmtree(TMP, ignore_errors=True)

print("%d/%d ca dung" % (cases - fails, cases))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
