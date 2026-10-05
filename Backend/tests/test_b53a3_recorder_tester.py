# -*- coding: utf-8 -*-
"""Tester B53a3 — co tinh pha proxy ghi MES (tests/eval/mes_recorder.py) va record_and_eval.py.

Khong cham MES that: upstream la server http GIA nghe 127.0.0.1 cong ngau nhien; proxy cung bind 127.0.0.1.
Ban ghi luu vao thu muc tam (tempfile.mkdtemp), xoa dung bien do o cuoi.
Chay: python tests/test_b53a3_recorder_tester.py (tu thu muc Backend).
"""
import io
import os
import re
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
os.environ["SUN_MES_GHI_TOI_DA"] = "0"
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


# ---------------------------------------------------------------- upstream gia
SEEN = []
SEEN_LOCK = threading.Lock()


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _h(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else b""
        with SEEN_LOCK:
            SEEN.append((self.command, self.path, self.headers.get("Host"), body))
        out = b'{"ok":true}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    do_GET = _h
    do_POST = _h


fake = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=fake.serve_forever, daemon=True).start()
FAKE_PORT = fake.server_address[1]
UP = "http://127.0.0.1:%d" % FAKE_PORT

TMP = tempfile.mkdtemp(prefix="b53a3_tester_")
mr.SNAP_DIR = TMP


def raw(port, request_line, extra=b""):
    """Gui request tho (de giu nguyen ../, //host, URL tuyet doi)."""
    s = socket.create_connection(("127.0.0.1", port), timeout=10)
    s.sendall(request_line.encode("latin-1") + b"\r\nHost: x\r\nConnection: close\r\n" + extra + b"\r\n")
    data = b""
    while True:
        c = s.recv(65536)
        if not c:
            break
        data += c
    s.close()
    m = re.match(rb"HTTP/1\.[01] (\d+)", data)
    return int(m.group(1)) if m else -1


def fresh_proxy(cap=0):
    mr.GHI_TOI_DA = cap
    mr._DA_GHI["n"] = 0
    srv = mr.serve(0, "TMS", UP, "record", bind="127.0.0.1")
    return srv, srv.server_address[1]


def seen_paths():
    with SEEN_LOCK:
        return [p for _, p, _, _ in SEEN]


try:
    srv, P = fresh_proxy()
    check("R0 proxy bind 127.0.0.1 khi truyen bind", srv.server_address[0] == "127.0.0.1")

    # R1 duong hop le
    SEEN.clear()
    st = raw(P, "GET /api/rest/v1/ok?a=1 HTTP/1.1")
    check("R1 /api/ hop le -> chuyen tiep 200", st == 200 and seen_paths() == ["/api/rest/v1/ok?a=1"])

    # R2 ngoai /api/
    SEEN.clear()
    st = raw(P, "GET /pools/default/buckets HTTP/1.1")
    check("R2 /pools/... -> 599, upstream khong nhan gi", st == 599 and seen_paths() == [])
    SEEN.clear()
    st = raw(P, "GET /api HTTP/1.1")
    check("R2b /api (khong / cuoi) -> chan", st == 599 and seen_paths() == [])
    SEEN.clear()
    st = raw(P, "GET /API/rest/v1/x HTTP/1.1")
    check("R2c /API/ chu hoa -> chan", st == 599 and seen_paths() == [])
    SEEN.clear()
    st = raw(P, "POST /actuator/shutdown HTTP/1.1", b"Content-Length: 0\r\n")
    # body gui sau header
    check("R2d POST ngoai /api/ -> chan", st in (599, -1) and seen_paths() == [])

    # R3 ../ thoat khoi /api/
    SEEN.clear()
    st = raw(P, "GET /api/../pools/default HTTP/1.1")
    got = seen_paths()
    check("R3 /api/../pools -> upstream KHONG duoc nhan duong ngoai /api/ (nhan %s, status %d)" % (got, st),
          all(p.startswith("/api/") and "/../" not in p for p in got) and not any(p.startswith("/pools") for p in got))
    SEEN.clear()
    st = raw(P, "GET /api/rest/../../actuator/env HTTP/1.1")
    got = seen_paths()
    check("R3b /api/rest/../../actuator/env -> khong toi /actuator (nhan %s)" % got,
          not any(p.startswith("/actuator") for p in got))
    SEEN.clear()
    st = raw(P, "GET /api/%2e%2e/pools HTTP/1.1")
    got = seen_paths()
    check("R3c /api/%%2e%%2e/pools -> upstream khong nhan /pools da giai ma (nhan %s)" % got,
          not any(p.startswith("/pools") for p in got))
    SEEN.clear()
    st = raw(P, "GET /api/./../pools HTTP/1.1")
    got = seen_paths()
    check("R3d /api/./../pools -> khong toi /pools (nhan %s)" % got, not any(p.startswith("/pools") for p in got))

    # R4 //host va URL tuyet doi: khong duoc doi host dich
    SEEN.clear()
    st = raw(P, "GET //evil.example/api/rest/v1/x HTTP/1.1")
    got = SEEN[:]
    check("R4 //evil.example/api/... -> neu chuyen tiep thi chi toi upstream gia (nhan %s)" % [g[1] for g in got],
          all(g[2] == "127.0.0.1:%d" % FAKE_PORT for g in got))
    SEEN.clear()
    st = raw(P, "GET http://evil.example/api/rest/v1/y HTTP/1.1")
    got = SEEN[:]
    check("R4b URL tuyet doi http://evil/api -> khong doi host (host nhan %s)" % [g[2] for g in got],
          all(g[2] == "127.0.0.1:%d" % FAKE_PORT for g in got))
    SEEN.clear()
    st = raw(P, "GET http://evil.example/pools HTTP/1.1")
    check("R4c URL tuyet doi ngoai /api/ -> chan", st == 599 and SEEN == [])

    # R5 query la
    SEEN.clear()
    st = raw(P, "GET /api/rest/v1/q?next=../../pools&url=http://evil.example/&a=%00 HTTP/1.1")
    got = seen_paths()
    check("R5 /api/ voi query la -> path upstream van /api/rest/v1/q (nhan %s)" % got,
          len(got) == 1 and got[0].split("?")[0] == "/api/rest/v1/q")
    srv.shutdown()
    srv.server_close()

    # R6 tran ghi
    srv, P = fresh_proxy(cap=2)
    SEEN.clear()
    s1 = raw(P, "GET /api/c/1 HTTP/1.1")
    s2 = raw(P, "GET /api/c/2 HTTP/1.1")
    s3 = raw(P, "GET /api/c/3 HTTP/1.1")
    check("R6 tran 2: 2 lan dau 200, lan 3 -> 599", (s1, s2, s3) == (200, 200, 599) and len(SEEN) == 2)
    s1b = raw(P, "GET /api/c/1 HTTP/1.1")
    check("R6b het tran nhung request DA ghi van phat lai tu ban ghi (khong goi upstream)",
          s1b == 200 and len(SEEN) == 2)
    s_bad = raw(P, "GET /pools/x HTTP/1.1")
    check("R6c request bi chan khong tru tran (dem van 2)", s_bad == 599 and mr._DA_GHI["n"] == 2)
    srv.shutdown()
    srv.server_close()

    # R7 vuot tran giua chung: 12 luong song song, tran 3
    srv, P = fresh_proxy(cap=3)
    SEEN.clear()
    res = []
    ths = [threading.Thread(target=lambda i=i: res.append(raw(P, "GET /api/par/%d HTTP/1.1" % i)))
           for i in range(12)]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    check("R7 song song 12 request, tran 3 -> dung 3 lan toi upstream (%d), 3x200 (%d)"
          % (len(SEEN), res.count(200)), len(SEEN) == 3 and res.count(200) == 3 and res.count(599) == 9)
    srv.shutdown()
    srv.server_close()

    # R8 tran am / rong = khong gioi han (dung theo tai lieu "0 = khong gioi han")
    srv, P = fresh_proxy(cap=-5)
    SEEN.clear()
    check("R8 tran am -> coi nhu khong gioi han", raw(P, "GET /api/neg/1 HTTP/1.1") == 200)
    srv.shutdown()
    srv.server_close()

    # R9 replay mode khong bao gio goi upstream
    mr.GHI_TOI_DA = 0
    rs = mr.serve(0, "TMS", UP, "replay", bind="127.0.0.1")
    SEEN.clear()
    st = raw(rs.server_address[1], "GET /api/khong/co/ban/ghi HTTP/1.1")
    check("R9 replay request chua ghi -> 599, upstream khong nhan", st == 599 and SEEN == [])
    rs.shutdown()
    rs.server_close()

    # B1 bind mac dinh: khong duoc mo 0.0.0.0 (proxy chuyen tiep MES that, kem Authorization cua nguoi goi)
    captured = {}
    real_cls = mr.ThreadingHTTPServer

    class Spy:
        def __init__(self, addr, cls):
            captured["addr"] = addr

        def serve_forever(self):
            pass

    mr.ThreadingHTTPServer = Spy
    try:
        mr.serve(18091, "TMS", UP, "record")
    finally:
        mr.ThreadingHTTPServer = real_cls
    check("B1 bind mac dinh (khong dat SUN_PROXY_BIND) khong phai 0.0.0.0 (dang la %r)" % (captured.get("addr"),),
          captured.get("addr", ("0.0.0.0",))[0] in ("127.0.0.1", "172.17.0.1"))
    # B2 (coder vong 1) luat bind va tran ghi doc tu env
    check("B2 upstream 172.17.0.1 -> bind 172.17.0.1", mr.bind_mac_dinh("http://172.17.0.1:19083") == "172.17.0.1")
    check("B2b upstream 127.0.0.1 -> bind 127.0.0.1", mr.bind_mac_dinh(UP) == "127.0.0.1")
    os.environ["SUN_PROXY_BIND"] = "0.0.0.0"
    check("B2c dat tay SUN_PROXY_BIND=0.0.0.0 -> 0.0.0.0", mr.bind_mac_dinh(UP) == "0.0.0.0")
    os.environ.pop("SUN_PROXY_BIND", None)
    check("B3 tran env: khong dat / rong / 0 / am / sai -> 20; 50 -> 50",
          [mr._doc_tran(v) for v in (None, "", "0", "-3", "abc", "50")] == [20, 20, 20, 20, 20, 50])
    # B4 duong bi chan khong tru tran, khong ghi ban ghi
    srv, P = fresh_proxy(cap=5)
    SEEN.clear()
    nfile = sum(len(fs) for _, _, fs in os.walk(TMP))
    for bad in ("/api/../pools", "/api/%2E%2E/x", "/api/a%2fb", "/api/a\\b", "/api/./x"):
        raw(P, "GET %s HTTP/1.1" % bad)
    check("B4 5 duong xau -> upstream 0, tran van 0, khong them ban ghi (SEEN %d, dem %d)"
          % (len(SEEN), mr._DA_GHI["n"]), SEEN == [] and mr._DA_GHI["n"] == 0
          and nfile == sum(len(fs) for _, _, fs in os.walk(TMP)))
    st = raw(P, "GET /api/rest/v1/ok2?next=../x HTTP/1.1")
    check("B4b duong sach + query co ../ -> van chuyen tiep, path giu nguyen",
          st == 200 and [p.split("?")[0] for p in seen_paths()] == ["/api/rest/v1/ok2"])
    srv.shutdown()
    srv.server_close()

    # U chon_upstream (chi mo TCP)
    saved_f = dict(mr.FACTORIES)
    saved_ports = dict(mr.MES_PORTS)
    saved_host, saved_113 = mr.MES_HOST, mr._MES_HOST_113
    lst2 = socket.socket()
    lst2.bind(("127.0.0.1", 0))
    lst2.listen(5)
    p2 = lst2.getsockname()[1]
    dead = socket.socket()
    dead.bind(("127.0.0.1", 0))
    dead_port = dead.getsockname()[1]
    dead.close()
    try:
        mr.MES_PORTS.update({"TMS": FAKE_PORT, "DJVN": p2})
        mr.MES_HOST = "127.0.0.1"
        mr._MES_HOST_113 = "127.0.0.2"
        check("U1 ca hai cong song o 127.0.0.1 -> True, FACTORIES tro 127.0.0.1",
              mr.chon_upstream() and mr.FACTORIES[8091][1] == "http://127.0.0.1:%d" % FAKE_PORT
              and mr.FACTORIES[8092][1] == "http://127.0.0.1:%d" % p2)
        mr.FACTORIES.clear()
        mr.FACTORIES.update(saved_f)
        mr.MES_PORTS.update({"TMS": FAKE_PORT, "DJVN": dead_port})
        check("U2 mot cong chet -> False, FACTORIES khong doi", (not mr.chon_upstream()) and mr.FACTORIES == saved_f)
        os.environ["SUN_MES_HOST"] = "127.0.0.1"
        mr.MES_PORTS.update({"TMS": dead_port, "DJVN": dead_port})
        mr._MES_HOST_113 = "127.0.0.1"
        check("U3 SUN_MES_HOST dat tay + khong voi toi -> False, khong thu host khac",
              (not mr.chon_upstream()) and mr.FACTORIES == saved_f)
        os.environ.pop("SUN_MES_HOST", None)
        # U4 MES_HOST 127.0.0.1 chet, host du phong song -> chon du phong
        mr.MES_HOST = "127.0.0.3"
        mr._MES_HOST_113 = "127.0.0.1"
        mr.MES_PORTS.update({"TMS": FAKE_PORT, "DJVN": p2})
        check("U4 host chinh chet, du phong song -> True, FACTORIES tro du phong",
              mr.chon_upstream() and mr.FACTORIES[8092][1] == "http://127.0.0.1:%d" % p2)
    finally:
        os.environ.pop("SUN_MES_HOST", None)
        mr.FACTORIES.clear()
        mr.FACTORIES.update(saved_f)
        mr.MES_PORTS.clear()
        mr.MES_PORTS.update(saved_ports)
        mr.MES_HOST, mr._MES_HOST_113 = saved_host, saved_113
        lst2.close()

    # S record_and_eval.py: khong import ssh_forward o dau, khong doc mat khau, khong in khoa
    src = open(os.path.join(EVAL_DIR, "record_and_eval.py"), encoding="utf-8").read()
    top = src.split("if a.mode == \"record\":")[0]
    check("S1 record_and_eval khong import ssh_forward o dau file", "ssh_forward" not in top)
    check("S2 record_and_eval khong doc PASSWORD/getpass", not re.search(r"PASSWORD|getpass|SSH_PASS", src))
    rsrc = open(os.path.join(EVAL_DIR, "mes_recorder.py"), encoding="utf-8").read()
    prints = re.findall(r"print\((.*)\)", rsrc)
    check("S3 mes_recorder khong in header/Authorization", not any(re.search(r"header|author", p, re.I) for p in prints))
    # S4 ban ghi khong luu header (khong luu Authorization)
    import glob
    import gzip
    import json
    keys_ok = True
    for p in glob.glob(os.path.join(TMP, "*", "*.json.gz")):
        rec = json.load(gzip.open(p, "rt", encoding="utf-8"))
        if set(rec) != {"status", "body", "path", "method", "params", "recorded_at"}:
            keys_ok = False
    check("S4 ban ghi tam chi co status/body/path/method/params/recorded_at (khong header)", keys_ok)
    srv2, P2 = fresh_proxy()
    SEEN.clear()
    raw(P2, "GET /api/auth/x HTTP/1.1", b"Authorization: Bearer SIEU_BI_MAT_123\r\n")
    leak = False
    for p in glob.glob(os.path.join(TMP, "*", "*.json.gz")):
        if "SIEU_BI_MAT" in gzip.open(p, "rt", encoding="utf-8").read():
            leak = True
    check("S5 Authorization chuyen tiep nhung KHONG nam trong ban ghi", not leak and len(SEEN) == 1)
    srv2.shutdown()
    srv2.server_close()

    # M _mentioned/_singled sau khi ep khoa ve str (af4cdca)
    sys.path.insert(0, BACKEND)
    import expected as exp  # noqa: E402
    import run_eval  # noqa: E402
    _c, _n = exp.compute, exp.names

    def _resp(rows, text):
        return {"decision": {"entity": "loss_time", "filters": {}, "group_by": []},
                "planner_result": {"data": rows}, "blocks": [], "chat_text": text}
    spec1 = {"fn": "loss_by_machine", "args": {}, "key_col": "equipment",
             "map": {"minutes": "loss_minutes"}, "tolerance": 1, "top": 1}
    try:
        exp.names = lambda f, k: {}
        exp.compute = lambda fn, f, a: {7: {"minutes": 90.0}, "E2": {"minutes": 10.0}, "E3": {"minutes": 5.0}}
        ck = run_eval.Checker({"factory": "FNY"}, _resp([{"equipment": 7, "loss_minutes": 90}], "May 7 dung lau nhat"))
        e = ck.numbers(spec1)
        check("M1 top int 7, cau tra loi chi nhac 7 -> DAT, khong tu tinh 7 la 'doi tuong khac' (%s)" % e, e == [])
        ck = run_eval.Checker({"factory": "FNY"}, _resp([{"equipment": 7, "loss_minutes": 90},
                                                          {"equipment": "E2", "loss_minutes": 10},
                                                          {"equipment": "E3", "loss_minutes": 5}],
                                                         "May 7 90 phut, E2 10 phut, E3 5 phut"))
        e = ck.numbers(spec1)
        check("M2 top int 7 + tra lai ca bang E2,E3 (vuot max_others=1) -> phai SAI (%s)" % e, e != [])
        exp.compute = lambda fn, f, a: {}
        ck = run_eval.Checker({"factory": "FNY"}, _resp([], ""))
        try:
            e = ck.numbers(spec1)
            # GHI CHU (co tu truoc B53a3): dap an rong -> numbers() DAT trong; test_b53a da chan snapshot rong
            check("M3 dap an rong + bang rong -> khong crash", True)
            print("GHI CHU M3: dap an rong -> numbers() tra %s (DAT trong)" % e)
        except Exception as ex:  # noqa: BLE001
            check("M3 dap an rong + bang rong -> khong crash (%r)" % ex, False)
        exp.compute = lambda fn, f, a: {"E1": {"minutes": 90.0}, "E2": {"minutes": 10.0}}
        ck = run_eval.Checker({"factory": "FNY"}, _resp([{"equipment": "E1", "loss_minutes": 90}, "rac"], "E1"))
        try:
            ck.numbers(spec1)
            check("M4 dong khong phai dict trong bang -> khong crash", True)
        except Exception as ex:  # noqa: BLE001
            # GHI CHU (co tu truoc): Sun luon tra dong dict; chi ghi nhan
            print("GHI CHU M4: dong khong phai dict -> %r" % ex)
    finally:
        exp.compute, exp.names = _c, _n

    # ------------------------------------------------ V2 (tester vong 2, sau e894829)
    srv, P = fresh_proxy(cap=1000)

    def _qua(line, extra=b""):
        SEEN.clear()
        d0 = mr._DA_GHI["n"]
        st = raw(P, line, extra)
        return st, seen_paths(), mr._DA_GHI["n"] - d0

    st, sp, dn = _qua("GET /api//..//x HTTP/1.1")
    check("V1 /api//..//x -> 599, upstream 0, khong tru tran", st == 599 and sp == [] and dn == 0)
    st, sp, dn = _qua("GET /api/x/. HTTP/1.1")
    check("V2 /api/x/. (dau cham cuoi) -> 599", st == 599 and sp == [] and dn == 0)
    st, sp, dn = _qua("GET /api/%252e%252e/pools HTTP/1.1")
    check("V3 %%252e (ma hoa kep) -> neu chuyen tiep thi gui NGUYEN %%252e, khong giai 2 lan (%s %s)" % (st, sp),
          st == 599 or sp == ["/api/%252e%252e/pools"])
    st, sp, dn = _qua("GET /api/x%00/y HTTP/1.1")
    check("V4 %%00 -> proxy khong chet, khong rut gon ra ngoai /api/ (%s %s)" % (st, sp),
          st in (200, 599) and all(p.startswith("/api/") for p in sp))
    st, sp, dn = _qua("GET /api/\xef\xbc\x8e\xef\xbc\x8e/pools HTTP/1.1")
    check("V5 dau cham fullwidth (byte tho) -> khong thanh /pools (%s %s)" % (st, sp),
          all(p.startswith("/api/") for p in sp))
    st, sp, dn = _qua("GET /api/%EF%BC%8E%EF%BC%8E/pools HTTP/1.1")
    check("V6 dau cham fullwidth (%%EF%%BC%%8E) -> giu nguyen trong /api/ (%s)" % sp,
          st == 599 or sp == ["/api/%EF%BC%8E%EF%BC%8E/pools"])
    st, sp, dn = _qua("GET /api/" + "a" * 20000 + " HTTP/1.1")
    check("V7 duong 20000 ky tu -> khong crash (%s)" % st, st in (200, 414, 599))
    for m in ("HEAD", "PUT", "DELETE", "PATCH", "OPTIONS"):
        st, sp, dn = _qua("%s /api/rest/v1/x HTTP/1.1" % m)
        check("V8 %s qua proxy -> 501, upstream 0, khong tru tran (%s)" % (m, st), st == 501 and sp == [] and dn == 0)
    # Tomcat/Spring coi "..;" la ".." (path parameter) -> /api/..;/pools = /pools phia upstream Java
    st, sp, dn = _qua("GET /api/..;/pools HTTP/1.1")
    check("V9 /api/..;/pools (dot-segment kieu Tomcat) -> 599, upstream 0 (%s %s)" % (st, sp),
          st == 599 and sp == [] and dn == 0)
    st, sp, dn = _qua("GET /api/rest/v1/a/..;jsessionid=1/x HTTP/1.1")
    check("V9b ..;jsessionid=1 -> 599 (%s %s)" % (st, sp), st == 599 and sp == [])
    st, sp, dn = _qua("GET /api/a//b HTTP/1.1")
    check("V10 /api/a//b -> gui dung duong da kiem (%s)" % sp, st == 200 and sp == ["/api/a//b"])
    st, sp, dn = _qua("POST /api/rest/v1/production/save HTTP/1.1", b"Content-Length: 0\r\n")
    check("V11 POST production/save (ngoai danh sach POST doc) -> 599, upstream 0, khong tru tran (%s %s)"
          % (st, sp), st == 599 and sp == [] and dn == 0)
    st, sp, dn = _qua("POST /api/rest/v1/process-defect/search-v2 HTTP/1.1", b"Content-Length: 0\r\n")
    check("V11b POST process-defect/search-v2 (trong danh sach) -> di qua (%s %s)" % (st, sp),
          st == 200 and sp == ["/api/rest/v1/process-defect/search-v2"] and dn == 1)
    st, sp, dn = _qua("POST /api/rest/v1/process-defect/search-v2/../save HTTP/1.1", b"Content-Length: 0\r\n")
    check("V11c POST danh sach + ../ -> van 599", st == 599 and sp == [] and dn == 0)
    check("V11d danh sach POST doc la hang so co process-defect/search-v2",
          mr.post_duoc_phep("/api/rest/v1/process-defect/search-v2") and not mr.post_duoc_phep("/api/rest/v1/x"))
    st0 = raw(P, "GET /api/rest/v1/ok HTTP/1.1")
    check("V12 sau cac ca tren proxy van song", st0 == 200)
    srv.shutdown()
    srv.server_close()

    # V13 che do phat lai: duong xau -> 599, khong ghi missing.log
    rp = mr.serve(0, "TMS", UP, "replay", bind="127.0.0.1")
    miss = os.path.join(TMP, "missing.log")
    m0 = os.path.getsize(miss) if os.path.exists(miss) else 0
    SEEN.clear()
    st = raw(rp.server_address[1], "GET /api/%2e%2e/pools HTTP/1.1")
    check("V13 phat lai + %%2e%%2e -> 599, upstream 0, missing.log khong them",
          st == 599 and SEEN == [] and (os.path.getsize(miss) if os.path.exists(miss) else 0) == m0)
    rp.shutdown()
    rp.server_close()

    # V14 tran / bind bien
    check("V14 _doc_tran ' 30 '->30, '1e3'->20, '30.5'->20, '0x10'->20",
          [mr._doc_tran(v) for v in (" 30 ", "1e3", "30.5", "0x10")] == [30, 20, 20, 20])
    check("V14b upstream 172.17.0.1.evil -> 127.0.0.1", mr.bind_mac_dinh("http://172.17.0.1.evil:1") == "127.0.0.1")
    os.environ["SUN_PROXY_BIND"] = ""
    check("V14c SUN_PROXY_BIND rong -> mac dinh 127.0.0.1", mr.bind_mac_dinh(UP) == "127.0.0.1")
    os.environ.pop("SUN_PROXY_BIND", None)

    # V15 H11.2 chi_ra_top {kind: line} khong co fn
    try:
        def _rl(rows, text):
            return {"decision": {"entity": "defect", "filters": {}, "group_by": ["line"]},
                    "planner_result": {"data": rows}, "blocks": [], "chat_text": text}
        exp.names = lambda f, k: {}
        e = run_eval.Checker({"factory": "TMS"}, _rl([{"line": "CA01"}], "CA01 nhieu nhat")).chi_ra_top({"kind": "line"})
        check("V15 khong fn + khong co ten line -> SAI ro rang, khong crash (%s)" % e, e != [])
        exp.names = lambda f, k: {"CA01": "CASE ASS'Y - A", "MO01": "MOTOR ASS'Y - A", "RA01": "ROTOR ASS'Y - A"}
        e = run_eval.Checker({"factory": "TMS"}, _rl([], "")).chi_ra_top({"kind": "line"})
        check("V15b khong fn + tra loi rong -> SAI (%s)" % e, e != [])
        e = run_eval.Checker({"factory": "TMS"}, _rl([], "CA01, MO01, RA01")).chi_ra_top({"kind": "line"})
        check("V15c khong fn + liet ke 3 line -> SAI (%s)" % e, e != [])
        e = run_eval.Checker({"factory": "TMS"}, _rl([{"line": "MO01"}], "MO01 nhieu nhat")).chi_ra_top({"kind": "line"})
        check("V15d khong fn + chi ra mot line -> SAI kem '[chua co dap an]' (%s)" % e,
              len(e) == 1 and e[0].startswith("[chua co dap an]") and "MO01" in e[0])
        e = run_eval.Checker({"factory": "TMS"}, _rl([], "CA01, MO01, RA01")).chi_ra_top({"kind": "line"})
        check("V15e khong fn + loi khac -> van co ghi chu '[chua co dap an]' dau danh sach",
              len(e) == 2 and e[0].startswith("[chua co dap an]"))
    finally:
        exp.compute, exp.names = _c, _n

    # ------------------------------------------------ V3 (tester vong 3, sau 66d3759): pha danh sach trang POST
    srv, P = fresh_proxy(cap=1000)
    CL0 = b"Content-Length: 0\r\n"
    W = "/api/rest/v1/process-defect/search-v2"
    st, sp, dn = _qua("POST %s?factoryPks=1&x=%%2F HTTP/1.1" % W, CL0)
    check("W1 POST search-v2 kem query -> di qua, giu query (%s %s)" % (st, sp),
          st == 200 and len(sp) == 1 and sp[0].split("?")[0] == W and dn == 1)
    for bad, ten in ((W + "/", "gach cuoi"), (W.replace("process-defect/search-v2", "Process-Defect/Search-V2"), "hoa/thuong"),
                     ("/API/rest/v1/process-defect/search-v2", "/API hoa"),
                     ("/api/rest/v1/process-defect%2Fsearch-v2", "%2F"), ("/api/rest/v1/process-defect%2fsearch-v2", "%2f"),
                     ("/api/rest/v1/process%2Ddefect/search-v2", "%2D"), ("/api/rest/v1/process-defect/search-v2%00", "%00"),
                     ("/api//rest/v1/process-defect/search-v2", "// giua"),
                     ("/api/rest/v1/process-defect/search-v2/.", "/. cuoi"), ("/api/rest/v1/process-defect/./search-v2", "/./"),
                     ("/api/rest/v1/x/../process-defect/search-v2", "../ ve danh sach"),
                     ("/api/rest/v1/process-defect;a=1/search-v2", "; giua"), ("/api/rest/v1/process-defect/search-v2.json", ".json")):
        st, sp, dn = _qua("POST %s HTTP/1.1" % bad, CL0)
        check("W2 POST %s (%r) -> 599, upstream 0, khong tru tran (%s %s)" % (ten, bad, st, sp),
              st in (599, 400, -1) and sp == [] and dn == 0)
    # Cac dang http.server/urlparse chuan hoa ve dung W ("//" dau, dau cach thua, ";" doan cuoi, URL tuyet doi):
    # chap nhan neu upstream chi nhan dung W (hoac 0 lan khi da co ban ghi cung khoa -> tra tu ban ghi).
    for bad, ten in (("/" + W, "// dau"), (W + " ", "dau cach")):
        st, sp, dn = _qua("POST %s HTTP/1.1" % bad, CL0)
        check("W2b POST %s -> chi toi dung W hoac 599 (%s %s)" % (ten, st, sp), sp in ([], [W]) and dn <= 1)
    # ";" o doan CUOI: urlparse tach thanh params -> duong da kiem khong con ";" -> chi chap nhan neu
    # upstream nhan DUNG duong sach (khong co ";" va phan sau no).
    st, sp, dn = _qua("POST %s;..;x HTTP/1.1" % W, CL0)
    check("W3 POST search-v2;..;x -> 599 HOAC upstream nhan dung duong sach (%s %s)" % (st, sp),
          sp in ([], [W]))
    if st != 599:
        print("GHI CHU W3: ';' o doan cuoi bi urlparse cat bo (status %s, upstream nhan %s) — khong lot, "
              "nhung khong phai 599 nhu mo ta" % (st, sp))
    st, sp, dn = _qua("POST http://evil.example%s HTTP/1.1" % W, CL0)
    check("W4 POST URL tuyet doi host la -> khong bao gio toi host la (upstream nhan %s, %s)" % (sp, st),
          sp in ([], [W]))
    st, sp, dn = _qua("GET %s HTTP/1.1" % W)
    check("W5 GET search-v2 -> van chuyen tiep (GET khong bi danh sach POST chan) (%s)" % st, st == 200 and sp == [W])
    st, sp, dn = _qua("POST /api/rest/v1/productionOrder/search HTTP/1.1", CL0)
    check("W6 POST productionOrder/search (Sun goi GET) -> 599 (%s)" % st, st == 599 and sp == [] and dn == 0)
    check("W7 post_duoc_phep: chuoi rong / None-an-toan / co query -> False",
          not mr.post_duoc_phep("") and not mr.post_duoc_phep(W + "?a=1") and not mr.post_duoc_phep(W.upper()))
    check("W8 POST_DOC_DUOC_PHEP la frozenset (khong sua duoc luc chay)", isinstance(mr.POST_DOC_DUOC_PHEP, frozenset))
    srv.shutdown()
    srv.server_close()

    # W9 phat lai: POST ghi -> 599, upstream 0, missing.log khong them
    rp = mr.serve(0, "TMS", UP, "replay", bind="127.0.0.1")
    miss = os.path.join(TMP, "missing.log")
    m0 = os.path.getsize(miss) if os.path.exists(miss) else 0
    SEEN.clear()
    st = raw(rp.server_address[1], "POST /api/rest/v1/production/save HTTP/1.1", CL0)
    st2 = raw(rp.server_address[1], "POST %s/ HTTP/1.1" % W, CL0)
    check("W9 phat lai POST production/save va search-v2/ -> 599, upstream 0, missing.log khong them (%s %s)" % (st, st2),
          st == 599 and st2 == 599 and SEEN == [] and (os.path.getsize(miss) if os.path.exists(miss) else 0) == m0)
    rp.shutdown()
    rp.server_close()

    # W10 danh sach trang khop dung duong Sun gui: EXTERNAL_API_PREFIX + endpoint POST trong templates.yaml
    import yaml
    tpl = yaml.safe_load(open(os.path.join(BACKEND, "app", "config", "templates.yaml"), encoding="utf-8"))
    tpl = tpl.get("templates", tpl) if isinstance(tpl, dict) else tpl
    post_eps = sorted({t.get("endpoint") for t in tpl if isinstance(t, dict) and str(t.get("method", "")).upper() == "POST"})
    check("W10 moi endpoint POST trong templates.yaml nam trong danh sach trang (/api/rest/v1 + ep) (%s)" % post_eps,
          post_eps and all(mr.post_duoc_phep("/api/rest/v1" + e) for e in post_eps))

    # W11 cham diem: B53a5 loai luot chi_ra_top khong fn ([chua co dap an]) khoi mau so -> luot 1/1, chuoi 1/1
    _ch = [{"id": "HX", "turns": [{"ok": True}, {"ok": False, "errors": ["[chua co dap an] x"]}], "ok": False}]
    _sc = run_eval.score_chains(_ch)
    print("GHI CHU W11: 1 luot dat + 1 luot [chua co dap an] -> luot %s/%s, chuoi %s/%s, chua cham %s"
          % (_sc["turns_passed"], _sc["turns_total"], _sc["chains_passed"], _sc["chains_total"], _sc["unscored"]))
    check("W11 luot [chua co dap an] bi loai khoi mau so",
          _sc["turns_total"] == 1 and _sc["turns_passed"] == 1 and _sc["unscored"] == 1
          and _sc["chains_passed"] == 1 and _sc["chains_total"] == 1)

    # Q requirements
    req = open(os.path.join(BACKEND, "requirements.txt"), encoding="utf-8").read().lower()
    dev = open(os.path.join(BACKEND, "requirements-dev.txt"), encoding="utf-8").read().lower()
    check("Q1 requirements.txt (image) khong co paramiko", "paramiko" not in req)
    check("Q2 requirements-dev.txt co paramiko", "paramiko" in dev)
finally:
    fake.shutdown()
    fake.server_close()
    shutil.rmtree(TMP, ignore_errors=True)

print("%d/%d ca dung" % (cases - fails, cases))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
