# -*- coding: utf-8 -*-
"""B53a6 — nap_thieu cho qua GET productionOrder/search khong pk (cau TG46) + 4 loi vat B53a5v.

Khong goi Sun / Groq / MES: upstream MES la server http GIA tren 127.0.0.1, ham get gia cho nap_thieu.ghi.
Moi file (snapshot, log) nam trong tempfile.mkdtemp(), xoa dung bien do o cuoi.
Chay: python tests/test_b53a6_nap_khong_pk.py (tu thu muc Backend).
"""
import contextlib
import gzip
import io
import json
import os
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

for _k in ("SUN_MES_HOST", "SUN_PROXY_BIND", "SUN_GHI_CHI_200", "SUN_MES_GHI_TOI_DA"):
    os.environ.pop(_k, None)
import httpx  # noqa: E402
import run_eval  # noqa: E402
import mes_recorder as mr  # noqa: E402
import nap_thieu as nap  # noqa: E402

BIMAT = ("Bearer", "eyJ", "gsk_")
PO = "/api/rest/v1/productionOrder/search"
Q46 = "from=2026-08-01&to=2026-08-31&featureCode=user.create"
TG46 = "DJVN GET %s?%s" % (PO, Q46)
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


def cho_cong():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Resp:
    def __init__(self, st):
        self.status_code = st


TMP = tempfile.mkdtemp(prefix="b53a6_")
_orig_snap = mr.SNAP_DIR
_orig_tran = mr.GHI_TOI_DA
_orig_auth = nap._auth_header
_orig_ghi = nap.ghi
_orig_kpk = nap.KHONG_PK_DUOC
srvs = []
try:
    snap = os.path.join(TMP, "snap")
    os.makedirs(os.path.join(snap, "TMS"))
    os.makedirs(os.path.join(snap, "DJVN"))
    mr.SNAP_DIR = snap
    p46 = parse_qsl(Q46, keep_blank_values=True)

    # ===== 1. loc: GET productionOrder khong pk =====
    kq = nap.loc([TG46], snap)
    it = kq["can"][0] if kq["can"] else {}
    check("1.1 TG46 vao 'can', nha may DJVN, key = _key('DJVN', ...) (%s)" % kq["bo"],
          len(kq["can"]) == 1 and it.get("factory") == "DJVN" and it.get("method") == "GET"
          and it.get("key") == mr._key("DJVN", PO, p46, "GET", b""))
    kt = nap.loc(["TMS GET %s?%s" % (PO, Q46)], snap)
    it_t = kt["can"][0] if kt["can"] else {}
    check("1.2 cung dong voi tien to TMS -> nha may TMS, key khac DJVN",
          len(kt["can"]) == 1 and it_t.get("factory") == "TMS" and it_t.get("key") != it.get("key")
          and it_t.get("key") == mr._key("TMS", PO, p46, "GET", b""))
    # 15 dong trung (14 deploy + 1 B53a5) + bien the khoang trang -> 1 dong
    kq = nap.loc([TG46] * 15 + ["﻿" + TG46, TG46 + "\r", "\t" + TG46.replace(" ", " ")], snap)
    check("1.3 15 dong trung + BOM/CR/tab/NBSP -> 1 dong can (%d, %s)" % (len(kq["can"]), kq["bo"]),
          len(kq["can"]) == 1 and not kq["bo"])
    # da co ban ghi -> da_co, khong vao can
    with gzip.open(os.path.join(snap, "DJVN", mr._key("DJVN", PO, p46, "GET", b"") + ".json.gz"), "wt", encoding="utf-8") as f:
        json.dump({"status": 200, "body": "[]"}, f)
    kq = nap.loc([TG46], snap)
    check("1.4 da co ban ghi DJVN -> da_co 1, can 0", kq["da_co"] == 1 and not kq["can"])
    kq = nap.loc(["TMS GET %s?%s" % (PO, Q46)], snap)
    check("1.5 ban ghi DJVN khong che dong TMS (van can 1)", len(kq["can"]) == 1)
    os.remove(os.path.join(snap, "DJVN", mr._key("DJVN", PO, p46, "GET", b"") + ".json.gz"))

    # ===== 2. duong khac khong pk van bo; POST van vao nhom post =====
    kq = nap.loc(["TMS GET /api/rest/v1/inspection/search?from=2026-09-01&to=2026-09-30",
                  "DJVN GET /api/rest/v1/productionOrder/search-v2?from=2026-08-01&to=2026-08-31",
                  "DJVN GET /api/rest/v1/productionOrder/search/../x?from=2026-08-01",
                  "DJVN GET /api/rest/v1/productionorder/search?from=2026-08-01"], snap)
    check("2.1 inspection / search-v2 / ..  / sai hoa-thuong khong pk -> bo het (%s)" % kq["bo"],
          not kq["can"] and kq["bo"].get("pk khong hien hanh") == 3 and kq["bo"].get("duong xau (.. ; ma hoa)") == 1)
    kq = nap.loc(["DJVN GET %s?from=2026-08-01&to=2026-08-31&factoryPk=DJVN1-6" % PO,
                  "DJVN GET %s?from=2026-08-01&to=2026-08-31&factoryPk=" % PO,
                  "TMS GET %s?from=2026-08-01&to=2026-08-31&factoryPk=DJVN1-13" % PO], snap)
    check("2.2 productionOrder CO pk sai (DJVN1-6 / rong / nha may kia) van bo (%s)" % kq["bo"],
          not kq["can"] and kq["bo"].get("pk khong hien hanh") == 3)
    kq = nap.loc(["DJVN POST %s?from=2026-08-01&to=2026-08-31" % PO], snap)
    check("2.3 POST productionOrder khong pk -> nhom post", len(kq["post"]) == 1 and not kq["can"])

    # ===== 3. dong co ky tu dieu khien bi bo, khong chiem o tran =====
    nul = ["DJVN GET %s?from=2026-08-01\x00&to=2026-08-31" % PO, "DJVN GET %s\x07?%s" % (PO, Q46),
           "\x1bDJVN GET %s?%s" % (PO, Q46)]
    kq = nap.loc(nul + [TG46], snap)
    check("3.1 NUL / BEL / ESC -> bo 'ky tu dieu khien' 3, can 1 (%s)" % kq["bo"],
          kq["bo"].get("ky tu dieu khien") == 3 and len(kq["can"]) == 1 and kq["can"][0]["query"] == Q46)
    goi = []
    r, out = chay(nap.ghi, kq["can"], {"TMS": "http://t", "DJVN": "http://d"}, 1, "Bearer eyJx",
                  get=lambda url, **k: goi.append(url) or Resp(200))
    check("3.2 tran 1: dong NUL khong an o -> TG46 duoc goi, ghi 1, bo qua 0 (%s)" % r,
          r == {"ghi": 1, "canh_bao": 0, "bo_qua_tran": 0} and goi == ["http://d%s?%s" % (PO, Q46)])
    check("3.3 ghi in khong lo token / featureCode", not any(x in out for x in BIMAT) and "user.create" not in out)

    # ===== 4. che do liet ke khong in nguyen query =====
    log = os.path.join(TMP, "missing.log")
    with open(log, "w", encoding="utf-8") as f:
        f.write(TG46 + "&token=eyJhbGciOi&key=gsk_abc\n")
        f.write("DJVN POST /api/rest/v1/process-defect/search-v2?from=2026-08-01&to=2026-08-31"
                "&factoryPks=DJVN1-13&featureCode=user.create&auth=Bearer%20x\n")
    rc, out = chay(nap.main, ["--log", log, "--snap-dir", snap])
    check("4.1 liet ke: rc 0, khong in featureCode=user.create / Bearer / eyJ / gsk_ (%r)" % out.splitlines()[1:],
          rc == 0 and "featureCode=user.create" not in out and "user.create" not in out
          and not any(x in out for x in BIMAT))
    check("4.2 liet ke van in duong, ten tham so, from/to/pk",
          "DJVN %s [from,to,featureCode,token,key] from=2026-08-01 to=2026-08-31" % PO in out
          and "factoryPks=DJVN1-13" in out and "GET can nap: 1" in out)

    # ===== 5. --ghi dung khi proxy_tms == proxy_djvn =====
    goi = []
    nap._auth_header = lambda: "Bearer eyJx"
    nap.ghi = lambda *a, **k: goi.append(1) or {"ghi": 0, "canh_bao": 0, "bo_qua_tran": 0}
    for a, b in (("http://172.17.0.1:8093", "http://172.17.0.1:8093"),
                 ("http://172.17.0.1:8093/", " HTTP://172.17.0.1:8093")):
        rc, out = chay(nap.main, ["--log", log, "--snap-dir", snap, "--ghi", "--proxy-tms", a, "--proxy-djvn", b])
        check("5.1 proxy trung (%r, %r) -> rc 2, khong goi" % (a, b), rc == 2 and not goi and "DUNG" in out)
    rc, out = chay(nap.main, ["--log", log, "--snap-dir", snap, "--ghi"])
    check("5.2 proxy mac dinh khac nhau -> van goi ghi", rc == 0 and goi == [1])
    nap.ghi = _orig_ghi
    nap._auth_header = _orig_auth

    # ===== 6. dot bien: bo KHONG_PK_DUOC -> TG46 phai bi bo =====
    nap.KHONG_PK_DUOC = set()
    kq = nap.loc([TG46], snap)
    nap.KHONG_PK_DUOC = _orig_kpk
    check("6.1 dot bien KHONG_PK_DUOC rong -> TG46 bi bo (test 1.1 phu thuoc that)",
          not kq["can"] and kq["bo"].get("pk khong hien hanh") == 1)

    # ===== 7. mes_recorder: SUN_GHI_CHI_200 chi bat voi 1/true/yes; _save khong ghi de =====
    seen = []

    class Up(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            seen.append(self.path)
            body = b'{"loi":1}'
            self.send_response(500)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    up_port = cho_cong()
    up = ThreadingHTTPServer(("127.0.0.1", up_port), Up)
    threading.Thread(target=up.serve_forever, daemon=True).start()
    srvs.append(up)
    snap2 = os.path.join(TMP, "snap2")
    os.makedirs(snap2)
    mr.SNAP_DIR = snap2
    mr.GHI_TOI_DA = 0
    px = cho_cong()
    srvs.append(mr.serve(px, "DJVN", "http://127.0.0.1:%d" % up_port, "record", bind="127.0.0.1"))
    U = "http://127.0.0.1:%d" % px
    for i, (val, luu) in enumerate((("0", True), ("", True), ("false", True), ("no", True), (None, True),
                                    ("1", False), ("true", False), (" TRUE ", False), ("yes", False))):
        if val is None:
            os.environ.pop("SUN_GHI_CHI_200", None)
        else:
            os.environ["SUN_GHI_CHI_200"] = val
        q = "factoryPk=DJVN1-13&i=%d" % i
        _, _ = chay(httpx.get, U + PO + "?" + q, timeout=10)
        co = os.path.exists(os.path.join(snap2, "DJVN", mr._key("DJVN", PO, parse_qsl(q), "GET", b"") + ".json.gz"))
        check("7.%d SUN_GHI_CHI_200=%r, MES 500 -> %s" % (i + 1, val, "luu" if luu else "khong luu"), co == luu)
    os.environ.pop("SUN_GHI_CHI_200", None)

    # _save khi file da co: giu nguyen tung byte, khong nem loi
    k0 = mr._key("DJVN", PO, p46, "GET", b"")
    p0 = os.path.join(snap2, "DJVN", k0 + ".json.gz")
    mr._save("DJVN", k0, {"status": 200, "body": "[1,2,3]"})
    truoc = open(p0, "rb").read()
    _, out = chay(mr._save, "DJVN", k0, {"status": 200, "body": "[]"})
    check("7.10 _save file da co -> giu nguyen tung byte, in 'da co, khong ghi de'",
          open(p0, "rb").read() == truoc and "da co, khong ghi de" in out
          and json.loads(gzip.open(p0, "rt", encoding="utf-8").read())["body"] == "[1,2,3]")

    # ===== 8. is_unscored: co cu chi tin khi luot SAI =====
    def t(ok, errs, **kw):
        d = {"id": "X", "question": "q", "ok": ok, "errors": errs, "seconds": 1.0}
        d.update(kw)
        return d
    check("8.1 unscored=True, ok=True -> False", run_eval.is_unscored(t(True, [], unscored=True)) is False)
    check("8.2 unscored=True, ok=False -> True", run_eval.is_unscored(t(False, ["x"], unscored=True)) is True)
    sc = run_eval.score_chains([{"id": "A", "turns": [t(True, [], unscored=True), t(False, ["x"])]}])
    check("8.3 luot dat mang co unscored van vao mau: luot 1/2 (%s/%s)" % (sc["turns_passed"], sc["turns_total"]),
          (sc["turns_passed"], sc["turns_total"], sc["unscored"]) == (1, 2, 0))
finally:
    for s in srvs:
        s.shutdown()
        s.server_close()
    mr.SNAP_DIR = _orig_snap
    mr.GHI_TOI_DA = _orig_tran
    nap._auth_header = _orig_auth
    nap.ghi = _orig_ghi
    nap.KHONG_PK_DUOC = _orig_kpk
    os.environ.pop("SUN_GHI_CHI_200", None)
    shutil.rmtree(TMP, ignore_errors=True)

print("%d/%d ca dung" % (cases - fails, cases))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
