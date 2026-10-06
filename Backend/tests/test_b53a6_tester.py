# -*- coding: utf-8 -*-
"""B53a6 — kiem thu doc lap (tester): co tinh lam hong bo loc KHONG_PK_DUOC, loc Cc, liet ke, _save "xt",
SUN_GHI_CHI_200, is_unscored.

Khong goi Sun / Groq / MES: upstream la server http GIA tren 127.0.0.1. Moi file nam trong tempfile.mkdtemp(),
xoa dung bien do o cuoi. Chay: python tests/test_b53a6_tester.py (tu thu muc Backend).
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
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(BACKEND, "tests", "eval"))

for _k in ("SUN_MES_HOST", "SUN_PROXY_BIND", "SUN_GHI_CHI_200", "SUN_MES_GHI_TOI_DA"):
    os.environ.pop(_k, None)
import httpx  # noqa: E402
import run_eval  # noqa: E402
import mes_recorder as mr  # noqa: E402
import nap_thieu as nap  # noqa: E402

BIMAT = ("Bearer", "eyJ", "gsk_")
PO = "/api/rest/v1/productionOrder/search"
Q46 = "from=2026-08-01&to=2026-08-31&featureCode=user.create"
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


TMP = tempfile.mkdtemp(prefix="b53a6t_")
_orig_snap = mr.SNAP_DIR
_orig_tran = mr.GHI_TOI_DA
srvs = []
try:
    snap = os.path.join(TMP, "snap")
    os.makedirs(os.path.join(snap, "TMS"))
    os.makedirs(os.path.join(snap, "DJVN"))
    mr.SNAP_DIR = snap

    # ===== T1. KHONG_PK_DUOC: bien the duong khong duoc lot =====
    bien_the = [
        "/api/rest/v1/productionOrder%2Fsearch",      # %2F
        "/api/rest/v1/productionOrder%2fsearch",      # %2f
        "/api/rest/v1//productionOrder/search",       # // giua
        "//api/rest/v1/productionOrder/search",       # // dau
        "/api/rest/v1/productionOrder/search/",       # / cuoi
        "/API/rest/v1/productionOrder/search",        # hoa
        "/api/rest/v1/PRODUCTIONORDER/SEARCH",
        "/api/rest/v1/productionOrder/search%20",
        "/api/rest/v1/productionOrder/./search",
        "/api/rest/v1/productionOrder/search;x",
        "/api/rest/v1/productionOrder/searchX",
        "/api/rest/v1/productionOrder",
    ]
    kq = nap.loc(["DJVN GET %s?%s" % (d, Q46) for d in bien_the], snap)
    check("T1.1 %d bien the duong productionOrder khong pk -> 0 can (%s)" % (len(bien_the), kq["bo"]),
          not kq["can"] and sum(kq["bo"].values()) == len(bien_the))

    # Query cung tham so khac thu tu / lap -> mot khoa
    q_dao = ["from=2026-08-01&to=2026-08-31&featureCode=user.create",
             "to=2026-08-31&from=2026-08-01&featureCode=user.create",
             "featureCode=user.create&to=2026-08-31&from=2026-08-01"]
    kq = nap.loc(["DJVN GET %s?%s" % (PO, q) for q in q_dao], snap)
    check("T1.2 query dao thu tu -> 1 can (%d)" % len(kq["can"]), len(kq["can"]) == 1)
    k_dao = mr._key("DJVN", PO, parse_qsl(q_dao[1], keep_blank_values=True), "GET", b"")
    check("T1.3 khoa query dao = khoa proxy se tinh luc phat lai", kq["can"] and kq["can"][0]["key"] == k_dao)

    # Gia tri ngay khac nhau -> hai khoa (khong khu trung qua tay)
    kq = nap.loc(["DJVN GET %s?from=2026-12-31&to=2027-01-01" % PO, "DJVN GET %s?from=2026-12-31&to=2026-12-31" % PO],
                 snap)
    check("T1.4 ranh gioi 31/12-01/01: hai khoang ngay -> 2 can", len(kq["can"]) == 2)

    # ===== T2. Nha may theo tien to log =====
    kq = nap.loc(["DJVN GET %s?%s" % (PO, Q46), "TMS GET %s?%s" % (PO, Q46)], snap)
    fs = sorted(it["factory"] for it in kq["can"])
    check("T2.1 DJVN + TMS cung query -> 2 can, moi nha may 1 (%s)" % fs, fs == ["DJVN", "TMS"])
    dj = [it for it in kq["can"] if it["factory"] == "DJVN"]
    check("T2.2 khoa dong DJVN = _key('DJVN'), khac _key('TMS')",
          dj and dj[0]["key"] == mr._key("DJVN", PO, parse_qsl(Q46, keep_blank_values=True))
          and dj[0]["key"] != mr._key("TMS", PO, parse_qsl(Q46, keep_blank_values=True)))
    # tham so trong query noi nha may kia khong lam doi nha may
    kq = nap.loc(["DJVN GET %s?%s&factoryCode=FAC01&plant=TMS" % (PO, Q46)], snap)
    check("T2.3 dong DJVN co factoryCode=FAC01 trong query -> van DJVN",
          len(kq["can"]) == 1 and kq["can"][0]["factory"] == "DJVN")
    kq = nap.loc(["djvn GET %s?%s" % (PO, Q46), "DJVN1 GET %s?%s" % (PO, Q46), "FAC01 GET %s?%s" % (PO, Q46),
                  "GET %s?%s" % (PO, Q46), "%s?%s" % (PO, Q46)], snap)
    check("T2.4 tien to la (djvn/DJVN1/FAC01/thieu) -> bo, khong gan TMS (%s)" % kq["bo"], not kq["can"])
    # ban ghi TMS san co khong che dong DJVN
    k_tms = mr._key("TMS", PO, parse_qsl(Q46, keep_blank_values=True))
    with gzip.open(os.path.join(snap, "TMS", k_tms + ".json.gz"), "wt", encoding="utf-8") as f:
        json.dump({"status": 200, "body": "[]"}, f)
    kq = nap.loc(["DJVN GET %s?%s" % (PO, Q46)], snap)
    check("T2.5 ban ghi TMS cung query khong che dong DJVN (can %d, da_co %d)" % (len(kq["can"]), kq["da_co"]),
          len(kq["can"]) == 1 and kq["da_co"] == 0)

    # ===== T3. Loc Cc: tab/CR giu, cac Cc 'khoang trang' khac =====
    base = "DJVN GET /api/rest/v1/inspection/search?factoryPks=DJVN1-13&from=2026-08-01"
    kq = nap.loc([base + "\r", "\t" + base, base.replace(" ", "\t")], snap)
    check("T3.1 tab/CR o bien / giua truong -> van 1 can", len(kq["can"]) == 1)
    # Ky tu Cc nhung isspace (VT, FF, FS..US, NEL) CHEN GIUA DUONG -> dong hong, khong duoc vao 'can'
    hong = {}
    for c in ("\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x1f", "\x85", "\t", "\r", "\n"):
        ln = "DJVN GET /api/rest/v1/inspec%stion/search?factoryPks=DJVN1-13&from=2026-08-01" % c
        k = nap.loc([ln], snap)
        if k["can"]:
            hong[repr(c)] = k["can"][0]["path"]
    check("T3.2 Cc/khoang trang chen GIUA duong -> khong vao 'can' (lot: %s)" % hong, not hong)
    hong = {}
    for c in ("\x0b", "\x1c", "\x85", "\t"):
        ln = "DJVN GET %s?from=2026-08-01%s&to=2026-08-31" % (PO, c)
        k = nap.loc([ln], snap)
        if k["can"]:
            hong[repr(c)] = k["can"][0]["query"]
    check("T3.3 Cc/khoang trang chen GIUA query -> khong vao 'can' (lot: %s)" % hong, not hong)
    kq = nap.loc(["DJVN GET %s?%s\x00" % (PO, Q46), "\x7fDJVN GET %s?%s" % (PO, Q46), "DJVN GET %s?%s\x1b[0m" % (PO, Q46)],
                 snap)
    check("T3.4 NUL cuoi / DEL dau / ESC mau -> bo 'ky tu dieu khien' 3 (%s)" % kq["bo"],
          kq["bo"].get("ky tu dieu khien") == 3 and not kq["can"])
    kq = nap.loc([], snap)
    check("T3.5 log rong -> 0 can, 0 bo", not kq["can"] and not kq["bo"] and not kq["post"])

    # ===== T4. Liet ke khong lo query / token =====
    lo = [
        "DJVN GET %s?from=2026-08-01&to=2026-08-31&access_token=eyJhbGciOiJIUzI1NiJ9.x.y" % PO,
        "DJVN GET %s?from=2026-08-01&to=2026-08-31&apiKey=gsk_ABCDEF" % PO,
        "DJVN GET %s?from=2026-08-01&to=2026-08-31&auth=Bearer%%20eyJabc" % PO,
        "TMS POST /api/rest/v1/process-defect/search-v2?factoryPks=FAC01-6&token=eyJpost",
    ]
    log = os.path.join(TMP, "lo.log")
    with open(log, "w", encoding="utf-8") as f:
        f.write("\n".join(lo) + "\n")
    rc, out = chay(nap.main, ["--log", log, "--snap-dir", snap])
    check("T4.1 liet ke: token o GIA TRI tham so khong in (rc %s)" % rc,
          rc == 0 and not any(x in out for x in BIMAT) and "ABCDEF" not in out)
    check("T4.2 liet ke van co 3 GET + 1 POST", "GET can nap: 3" in out and "POST (bo, khong co body): 1" in out)
    # Token nam o TEN tham so (query tran khong '=') -> ten bi in
    log2 = os.path.join(TMP, "lo2.log")
    with open(log2, "w", encoding="utf-8") as f:
        f.write("DJVN GET %s?from=2026-08-01&eyJhbGciOiJIUzI1NiJ9xyz\n" % PO)
        f.write("DJVN GET %s?from=2026-08-02&to=Bearer_eyJto\n" % PO)
    rc, out = chay(nap.main, ["--log", log2, "--snap-dir", snap])
    check("T4.3 token o TEN tham so / trong from-to -> khong in (%r)" % [l for l in out.splitlines() if "GET " in l],
          not any(x in out for x in BIMAT))

    # ===== T5. --ghi: proxy trung, bien the =====
    goi = []
    _orig_ghi = nap.ghi
    _orig_auth = nap._auth_header
    nap.ghi = lambda *a, **k: (goi.append(1), {"ghi": 0, "canh_bao": 0, "bo_qua_tran": 0})[1]
    nap._auth_header = lambda: "Bearer x"
    log3 = os.path.join(TMP, "g.log")
    with open(log3, "w", encoding="utf-8") as f:
        f.write("DJVN GET %s?%s\n" % (PO, Q46))
    try:
        for a, b in (("http://172.17.0.1:8094", "HTTP://172.17.0.1:8094/"),
                     (" http://172.17.0.1:8094 ", "http://172.17.0.1:8094//")):
            goi.clear()
            rc, out = chay(nap.main, ["--log", log3, "--snap-dir", snap, "--ghi", "--proxy-tms", a, "--proxy-djvn", b])
            check("T5.1 proxy trung bien the (%r, %r) -> rc 2, khong goi" % (a, b), rc == 2 and not goi)
    finally:
        nap.ghi = _orig_ghi
        nap._auth_header = _orig_auth

    # ===== T6. SUN_GHI_CHI_200 + proxy record song song (_save "xt") =====
    seen = []
    cham = threading.Event()

    class Up(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            seen.append(self.path)
            if "song=1" in self.path:
                time.sleep(0.3)                     # de hai luot cung khoa cung qua _load None
                st, body = 200, json.dumps({"n": len(seen)}).encode()
            else:
                st, body = 500, b'{"loi":1}'
            self.send_response(st)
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
    bang = ((" 1 ", False), ("TRUE", False), ("YES", False), ("\t1\n", False), ("True", False),
            (" 0 ", True), ("False", True), ("NO", True), ("2", True), ("on", True), ("1 1", True), ("y", True))
    sai = []
    for i, (val, luu) in enumerate(bang):
        os.environ["SUN_GHI_CHI_200"] = val
        q = "factoryPk=DJVN1-13&j=%d" % i
        chay(httpx.get, U + PO + "?" + q, timeout=10)
        co = os.path.exists(os.path.join(snap2, "DJVN", mr._key("DJVN", PO, parse_qsl(q), "GET", b"") + ".json.gz"))
        if co != luu:
            sai.append((val, co))
    os.environ.pop("SUN_GHI_CHI_200", None)
    check("T6.1 SUN_GHI_CHI_200 %d bien the (khoang trang/hoa/2/on/y) dung bang (sai: %s)" % (len(bang), sai), not sai)

    # Hai luot cung khoa song song qua proxy record
    q = "factoryPk=DJVN1-13&song=1"
    kq_t = []

    def goi_proxy():
        try:
            kq_t.append(httpx.get(U + PO + "?" + q, timeout=10).status_code)
        except Exception as e:  # noqa: BLE001
            kq_t.append(e.__class__.__name__)

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        ts = [threading.Thread(target=goi_proxy) for _ in range(3)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
    p_song = os.path.join(snap2, "DJVN", mr._key("DJVN", PO, parse_qsl(q), "GET", b"") + ".json.gz")
    try:
        with gzip.open(p_song, "rt", encoding="utf-8") as f:
            r_song = json.load(f)
        doc_duoc = r_song.get("status") == 200 and "n" in json.loads(r_song["body"])
    except Exception:  # noqa: BLE001
        doc_duoc = False
    check("T6.2 3 luot song song cung khoa: ca 3 nhan 200, file doc duoc nguyen ven (%s)" % kq_t,
          kq_t == [200, 200, 200] and doc_duoc)
    check("T6.3 song song: luot thua in 'da co, khong ghi de', khong traceback",
          "da co, khong ghi de" in buf.getvalue() or len([s for s in seen if "song=1" in s]) == 1)
    # _save truc tiep tu nhieu luong cung luc -> 1 file, khong loi
    k_mt = "khoa_song_song"
    loi_t = []

    def luu(i):
        try:
            mr._save("DJVN", k_mt, {"status": 200, "body": "x" * 200000 + str(i)})
        except Exception as e:  # noqa: BLE001
            loi_t.append(e.__class__.__name__)

    with contextlib.redirect_stdout(io.StringIO()) as b2:
        ts = [threading.Thread(target=luu, args=(i,)) for i in range(8)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
    r_mt = mr._load("DJVN", k_mt)
    check("T6.4 8 luong _save cung khoa: 0 loi, 7 'da co', file nguyen ven (%s)" % loi_t,
          not loi_t and b2.getvalue().count("da co, khong ghi de") == 7 and len(r_mt["body"]) == 200001)

    # ===== T7. is_unscored =====
    U_ = run_eval.UNSCORED_TAG
    check("T7.1 ok thieu + unscored=True -> True (luot chua co ok coi nhu SAI)",
          run_eval.is_unscored({"unscored": True, "errors": []}) is True)
    check("T7.2 ok=True + loi deu [chua co dap an] -> False",
          run_eval.is_unscored({"ok": True, "errors": [U_ + " x"]}) is False)
    check("T7.3 ok=False + errors rong + khong co co -> False", run_eval.is_unscored({"ok": False, "errors": []}) is False)
    check("T7.4 ok=False + loi tron -> False",
          run_eval.is_unscored({"ok": False, "errors": [U_ + " x", "sai so"]}) is False)
    check("T7.5 unscored=False + ok=False + loi deu chua cham -> True (suy tu errors)",
          run_eval.is_unscored({"ok": False, "unscored": False, "errors": [U_ + " a", U_ + " b"]}) is True)
    check("T7.6 errors=None, ok=True, unscored=True -> False",
          run_eval.is_unscored({"ok": True, "unscored": True, "errors": None}) is False)
finally:
    for s in srvs:
        s.shutdown()
        s.server_close()
    mr.SNAP_DIR = _orig_snap
    mr.GHI_TOI_DA = _orig_tran
    os.environ.pop("SUN_GHI_CHI_200", None)
    shutil.rmtree(TMP, ignore_errors=True)

print("%d/%d ca dung" % (cases - fails, cases))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
