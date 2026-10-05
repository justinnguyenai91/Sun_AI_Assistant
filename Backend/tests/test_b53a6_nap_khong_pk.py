# -*- coding: utf-8 -*-
"""B53a6 — nap_thieu cho qua GET productionOrder/search khong pk (cau TG46) + 4 loi vat B53a5v.

Khong goi Sun / Groq / MES: upstream MES la server http GIA tren 127.0.0.1, ham get gia cho nap_thieu.ghi.
Moi file (snapshot, log) nam trong tempfile.mkdtemp(), xoa dung bien do o cuoi.
Chay: python tests/test_b53a6_nap_khong_pk.py (tu thu muc Backend).
"""
import contextlib
import gzip
import importlib.util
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
          "DJVN %s [from,to,featureCode,***,***] from=2026-08-01 to=2026-08-31" % PO in out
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

    # ===== 9. vong sua 1 (tester B53a6): trang/Cc chen GIUA url, liet ke khong lo ten/gia tri =====
    IN = "/api/rest/v1/inspection/search"

    def kiem_giua(m):
        """Tra list loi; rong = dat. Chay tren module m (that hoac dot bien)."""
        loi = []
        # khoang trang khong phai Cc (space, NBSP, U+3000, U+2028) giua duong / query -> sai dang, khong gop
        for c in (" ", " ", "　", " "):
            for ln in ("DJVN GET /api/rest/v1/inspec%stion/search?factoryPks=DJVN1-13&from=2026-08-01" % c,
                       "DJVN GET %s?from=2026-08-01%s&to=2026-08-31" % (PO, c)):
                k = m.loc([ln], snap)
                if k["can"] or k["bo"].get("dong rong / sai dang") != 1:
                    loi.append(("trang", repr(c), k["bo"]))
        return loi

    def kiem_cc(m):
        loi = []
        # Cc giua dong (ke ca tab/CR/LF va nhung ky tu ma isspace() coi la trang) -> 'ky tu dieu khien'
        for c in ("\t", "\r", "\n", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x1f", "\x85", "\x00", "\ud800"):
            for ln in ("DJVN GET /api/rest/v1/inspec%stion/search?factoryPks=DJVN1-13" % c,
                       "DJVN GET %s?from=2026-08-01%s&to=2026-08-31" % (PO, c)):
                k = m.loc([ln], snap)
                if k["can"] or k["bo"].get("ky tu dieu khien") != 1:
                    loi.append(("cc", repr(c), k["bo"]))
        return loi

    check("9.1 trang (space/NBSP/U+3000/U+2028) chen giua duong/query -> 'dong rong / sai dang' (%s)"
          % kiem_giua(nap), not kiem_giua(nap))
    check("9.2 Cc chen giua duong/query (tab CR LF VT FF 1c-1f 85 NUL) -> 'ky tu dieu khien' (%s)" % kiem_cc(nap),
          not kiem_cc(nap))
    # tab/CR/LF o HAI DAU dong van chap nhan; TG46 hop le van vao 'can' dung khoa DJVN
    kq = nap.loc(["\t" + TG46 + "\r\n", "\r\n\t" + TG46 + "\t\t", "  " + TG46.replace(" ", "  ") + "  "], snap)
    check("9.3 TG46 + tab/CR/LF o hai dau, nhieu dau cach giua truong -> 1 'can', khoa DJVN (%s)" % kq["bo"],
          len(kq["can"]) == 1 and kq["can"][0]["key"] == mr._key("DJVN", PO, parse_qsl(Q46), "GET", b"")
          and kq["can"][0]["query"] == Q46 and not kq["bo"])
    # Tab giua cac truong: Sun ghi missing.log bang dau cach -> tab o giua la dong da bi sua tay, bo cho chac
    kq = nap.loc([TG46.replace(" ", "\t")], snap)
    check("9.3b tab giua truong -> bo 'ky tu dieu khien' (%s)" % kq["bo"],
          not kq["can"] and kq["bo"].get("ky tu dieu khien") == 1)

    def dong_in(m, query, factory="DJVN"):
        return m.tom_tat({"factory": factory, "path": PO, "query": query})

    def kiem_in(m):
        loi = []
        ok = dong_in(m, Q46)
        if ok != "DJVN %s [from,to,featureCode] from=2026-08-01 to=2026-08-31" % PO:
            loi.append(ok)
        ok2 = dong_in(m, "factoryPks=DJVN1-13&from=2026-08-01T00:00:00&to=2026-08-31 23:59:59.9")
        if ok2 != "DJVN %s [factoryPks,from,to] factoryPks=DJVN1-13 from=2026-08-01T00:00:00 to=2026-08-31 23:59:59.9" % PO:
            loi.append(ok2)
        for q in ("from=2026-08-01&eyJhbGciOiJIUzI1NiJ9xyz", "from=2026-08-02&to=Bearer_eyJto",
                  "from=2026-08-01&gsk_abc=1", "from=2026-08-01&BEARERx=1", "from=2026-08-01&bearer_tok",
                  "from=eyJ2026-08-01", "to=2026-08-31eyJx", "factoryPk=DJVN1-13,eyJx", "factoryPks=Bearer-1",
                  "from=٢٠٢٦-08-01", "a%3Db=1&from=2026-08-01", "_x=1", "%s=1" % ("a" * 42)):
            s = dong_in(m, q)
            if any(x.lower() in s.lower() for x in BIMAT) or "٢" in s or "a=b" in s or "_x" in s or "a" * 42 in s:
                loi.append(s)
        # vong 2: ten ngoai danh sach trang bi che du dung dang chu+so (token hex 40 ky tu khong tien to)
        hexten = "a3f9" + "0123456789abcdef" * 2 + "beef"
        s = dong_in(m, "from=2026-08-01&%s=1" % hexten)
        if hexten in s or "[from,***]" not in s:
            loi.append(s)
        # ten Sun that su gui van in
        s = dong_in(m, "factoryPks=DJVN1-13&lineCode=L1&page=0&size=50&grStatuses=A")
        if "[factoryPks,lineCode,page,size,grStatuses]" not in s:
            loi.append(s)
        return loi

    check("9.4 liet ke: ten tham so / gia tri from-to-pk sai dang -> '***' (%s)" % kiem_in(nap), not kiem_in(nap))

    # ===== 10. dot bien: bo tung cho sua cua vong 1 -> 9.x phai do =====
    src = open(os.path.join(EVAL_DIR, "nap_thieu.py"), encoding="utf-8").read()

    def nap_dot_bien(ten, cu, moi):
        if src.count(cu) != 1:
            return None
        p = os.path.join(TMP, "nap_db_%s.py" % ten)
        with open(p, "w", encoding="utf-8") as f:
            f.write(src.replace(cu, moi))
        spec = importlib.util.spec_from_file_location("nap_db_%s" % ten, p)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m

    m = nap_dot_bien("split", "parts = ln.split()\n", 'parts = ln.split(" ", 2)\n')
    check("10.1 dot bien phan_tich split(' ', 2) -> 9.1 do", m is not None and kiem_giua(m))
    m = nap_dot_bien("cc", 'for c in raw.strip("\\t\\r\\n")', "for c in raw if not c.isspace()")
    check("10.2 dot bien loc Cc mien isspace() -> 9.2 do", m is not None and kiem_cc(m))
    m = nap_dot_bien("cs", 'in ("Cc", "Cs") for', '== "Cc" for')
    try:
        do = bool(m is not None and kiem_cc(m))
    except UnicodeEncodeError:
        do = True
    check("10.2b dot bien bo chan surrogate le (Cs) -> 9.2 do", do)
    m = nap_dot_bien("ten", "ten = \",\".join(_ten_in(k) for", "ten = \",\".join(k for")
    check("10.3 dot bien in nguyen ten tham so -> 9.4 do", m is not None and kiem_in(m))
    m = nap_dot_bien("gt", "(k, _gia_tri_in(k, v))", "(k, v)")
    check("10.4 dot bien in nguyen gia tri from/to/pk -> 9.4 do", m is not None and kiem_in(m))
    # vong 2: danh sach trang ten -> dot bien quay ve doan theo dang (ban vong 1) phai lam 9.4 do
    m = nap_dot_bien("tiento", 'return k if k in _TEN_BIET else "***"',
                     'return k if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,40}", k) '
                     'and not k.lower().startswith(_TIEN_TO_BI_MAT) else "***"')
    check("10.5 dot bien ten theo dang thay danh sach trang -> 9.4 do (token hex lot)", m is not None and kiem_in(m))

    # ===== 11. vong sua 2 (tester v2): ky tu la trong url, mien tru khong pk phai co from+to, #frag, che duong =====
    def kiem_la(m):
        loi = []
        for c in ("‍", "‌", "⁠", "­", "‮", "‎", "�", "／", "é"):
            for ln in ("DJVN GET /api/rest/v1/inspec%stion/search?factoryPks=DJVN1-13" % c,
                       "DJVN GET %s?from=2026-08-01%s&to=2026-08-31" % (PO, c),
                       "DJVN G%sET %s?%s" % (c, PO, Q46)):
                k = m.loc([ln], snap)
                if k["can"] or k["bo"].get("ky tu la trong url") != 1:
                    loi.append((repr(c), k["bo"]))
        # NBSP/BOM/U+3000 o ranh gioi truong van chap nhan
        k = m.loc(["﻿DJVN GET　%s?%s " % (PO, Q46)], snap)
        if len(k["can"]) != 1:
            loi.append(("ranh gioi", k["bo"]))
        return loi

    def kiem_khoang(m):
        loi = []
        for q in ("", "?", "?featureCode=user.create", "?from=2026-08-01", "?to=2026-08-31",
                  "?from=&to=2026-08-31", "?from=2026-08-01&to=", "?from=abc&to=2026-08-31",
                  "?from=2026-08-01&to=2026-08-31&from=2020-01-01", "?From=2026-08-01&To=2026-08-31"):
            k = m.loc(["DJVN GET " + PO + q], snap)
            if k["can"] or k["bo"].get("pk khong hien hanh") != 1:
                loi.append((q, k["bo"]))
        k = m.loc([TG46], snap)
        if [i["key"] for i in k["can"]] != [mr._key("DJVN", PO, parse_qsl(Q46), "GET", b"")]:
            loi.append(("TG46", k["bo"]))
        return loi

    def kiem_frag(m):
        k = m.loc(["DJVN GET %s?%s#x" % (PO, Q46), "DJVN GET %s#x?%s" % (PO, Q46)], snap)
        return [] if not k["can"] and k["bo"].get("url co #") == 2 else [k["bo"]]

    TOK = "a3f90123456789abcdef0123456789abcdefbeef"

    def kiem_duong(m):
        loi = []
        s = m.tom_tat({"factory": "DJVN", "path": "/api/rest/v1/%s/search" % TOK, "query": "factoryPks=DJVN1-13"})
        if TOK in s or "/api/rest/v1/***/search" not in s:
            loi.append(s)
        for d in ("eyJhbGci", "gsk_abc", "Bearer"):
            s = m.tom_tat({"factory": "DJVN", "path": "/api/rest/v1/" + d, "query": ""})
            if d in s:
                loi.append(s)
        s = m.tom_tat({"factory": "DJVN", "path": "/api/rest/v1/supplier-stock-report/123", "query": ""})
        if s != "DJVN /api/rest/v1/supplier-stock-report/123 []":
            loi.append(s)
        _, out = chay(m.ghi, [{"factory": "DJVN", "path": "/api/rest/v1/" + TOK, "query": ""}],
                      {"TMS": "http://t", "DJVN": "http://d"}, 5, "x", get=lambda url, **k: Resp(500))
        if TOK in out or "CANH BAO" not in out:
            loi.append(out)
        return loi

    check("11.1 Cf/U+FFFD/toan khoang/e-sac giua duong-query-method -> 'ky tu la trong url' (%s)" % kiem_la(nap),
          not kiem_la(nap))
    lg = os.path.join(TMP, "hong.log")
    with open(lg, "wb") as f:
        f.write(("DJVN GET /api/rest/v1/inspec").encode() + b"\xff\xfe" + b"tion/search?factoryPks=DJVN1-13\n")
    k = nap.loc(nap.doc_log([lg]), snap)
    check("11.1b byte UTF-8 hong (doc_log replace -> U+FFFD) -> bo (%s)" % k["bo"],
          not k["can"] and k["bo"].get("ky tu la trong url") == 1)
    check("11.2 productionOrder khong pk thieu/sai from-to -> bo, TG46 van dung khoa (%s)" % kiem_khoang(nap),
          not kiem_khoang(nap))
    check("11.3 url co #frag -> 'url co #' (%s)" % kiem_frag(nap), not kiem_frag(nap))
    check("11.4 tom_tat / ghi che doan duong giong token (%s)" % kiem_duong(nap), not kiem_duong(nap))

    m = nap_dot_bien("ascii", "if not (_URL_ASCII.fullmatch(method) and _URL_ASCII.fullmatch(path + query)):",
                     "if False:")
    check("11.5 dot bien bo kiem ASCII -> 11.1 do", m is not None and kiem_la(m))
    m = nap_dot_bien("khoang", "and _co_khoang_ngay(params))", "and True)")
    check("11.6 dot bien mien tru khong bat from/to -> 11.2 do", m is not None and kiem_khoang(m))
    m = nap_dot_bien("tungay", "if len(vals) != 1 or not _NGAY.fullmatch(vals[0]):", "if not vals:")
    check("11.6b dot bien chi can co from/to (khong kiem dang, cho trung) -> 11.2 do",
          m is not None and kiem_khoang(m))
    m = nap_dot_bien("frag", 'if "#" in path or "#" in query:', "if False:")
    check("11.7 dot bien bo chan # -> 11.3 do", m is not None and kiem_frag(m))
    m = nap_dot_bien("duong", '_duong_in(it["path"]), ten, gia_tri', 'it["path"], ten, gia_tri')
    check("11.8 dot bien tom_tat in nguyen duong -> 11.4 do", m is not None and kiem_duong(m))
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
