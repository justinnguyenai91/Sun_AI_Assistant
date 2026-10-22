# -*- coding: utf-8 -*-
"""Ghi lai va phat lai phan hoi cua MES — nen cua bo eval.

Vi sao can:
  - Bo eval phai cho KET QUA GIONG NHAU moi lan chay, neu khong thi diem tut
    khong biet do sua code hay do du lieu MES doi.
  - Tunnel toi MES nha may hay dut (17/09 dut ca ngay) -> khong the phu thuoc
    vao no moi lan chay test.

Cach dung:
  1. Ghi (can tunnel):   python mes_recorder.py record
     Sun tro vao proxy nay -> moi cau tra loi cua MES duoc luu xuong dia.
  2. Phat lai (offline): python mes_recorder.py replay
     Proxy tra lai dung phan hoi da luu, khong cham vao MES.

Khoa luu tru = nha may + duong dan + tham so (da sap xep). Request chua tung
ghi -> tra 599 va ghi vao missing.log de biet con thieu gi.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import posixpath
import sys
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, unquote, urlparse

import httpx

HERE = os.path.dirname(os.path.abspath(__file__))
SNAP_DIR = os.path.join(HERE, "snapshots")

# Cong cua proxy tren may chay test -> nha may + dia chi MES that (qua tunnel).
# May dev: 127.0.0.1 (ssh_forward mo cong). Tren chinh server 113: MES nghe o
# 172.17.0.1 -> dat SUN_MES_HOST hoac de chon_upstream() tu do (B53a3).
MES_HOST = os.getenv("SUN_MES_HOST", "127.0.0.1")
MES_PORTS = {"TMS": 19083, "DJVN": 19084}
# Dia chi thu khi MES_HOST khong voi toi: cong MES ben trong 113.
_MES_HOST_113 = "172.17.0.1"
FACTORIES = {
    8091: ("TMS", "http://%s:%d" % (MES_HOST, MES_PORTS["TMS"])),
    8092: ("DJVN", "http://%s:%d" % (MES_HOST, MES_PORTS["DJVN"])),
}

# Tran so lan goi MES that trong mot lan ghi. Moi lan thu chi duoc ~20 luot MES
# -> chan cung o proxy thay vi dem tay. Khong dat / rong / 0 / am / sai -> 20:
# truoc day 0 = khong gioi han, quen dat la goi MES vo han (tester B53a3).
# Muon hon 20 phai dat tay so cu the.
_TRAN_MAC_DINH = 20


def _doc_tran(v) -> int:
    try:
        n = int(v)
    except (TypeError, ValueError):
        return _TRAN_MAC_DINH
    return n if n > 0 else _TRAN_MAC_DINH


GHI_TOI_DA = _doc_tran(os.getenv("SUN_MES_GHI_TOI_DA"))
_DA_GHI = {"n": 0}
_GHI_LOCK = threading.Lock()


def _reachable(host: str, port: int, timeout: float = 3.0) -> bool:
    import socket
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def chon_upstream() -> bool:
    """True khi voi toi MES truc tiep (khong can ssh_forward).

    SUN_MES_HOST dat tay -> chi thu host do. Khong dat -> thu 127.0.0.1 roi
    172.17.0.1 (chay tren 113); host nao du ca hai cong thi sua FACTORIES theo.
    Chi mo TCP, khong gui request -> khong ton luot MES.
    """
    hosts = [MES_HOST] if os.getenv("SUN_MES_HOST") else [MES_HOST, _MES_HOST_113]
    for h in hosts:
        if all(_reachable(h, p) for p in MES_PORTS.values()):
            for port, (factory, _) in list(FACTORIES.items()):
                FACTORIES[port] = (factory, "http://%s:%d" % (h, MES_PORTS[factory]))
            return True
    return False

# Tham so khong anh huong noi dung tra ve nhung hay doi -> bo khoi khoa luu tru.
_IGNORED_PARAMS = {"_t", "timestamp"}


def _key(factory: str, path: str, params: list, method: str = "GET", body: bytes = b"") -> str:
    items = sorted((k, str(v)) for k, v in params if k not in _IGNORED_PARAMS)
    raw = "%s|%s|%s|%s|%s" % (method, factory, path, "&".join("%s=%s" % kv for kv in items),
                              hashlib.sha1(body).hexdigest() if body else "")
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]


def _snap_path(factory: str, key: str) -> str:
    # Nen lai: mot lan goi productionOrder co the nang vai MB.
    return os.path.join(SNAP_DIR, factory, key + ".json.gz")


def _load(factory: str, key: str):
    p = _snap_path(factory, key)
    if not os.path.exists(p):
        return None
    with gzip.open(p, "rt", encoding="utf-8") as f:
        return json.load(f)


def _save(factory: str, key: str, rec: dict) -> None:
    p = _snap_path(factory, key)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    # "xt": ban ghi cu la nen cua eval -> khong bao gio ghi de, ke ca khi hai luot ghi cung khoa chay song song
    try:
        with gzip.open(p, "xt", encoding="utf-8") as f:
            json.dump(rec, f, ensure_ascii=False)
    except FileExistsError:
        print("  %s/%s da co, khong ghi de" % (factory, key))


def _log_missing(line: str) -> None:
    with open(os.path.join(SNAP_DIR, "missing.log"), "a", encoding="utf-8") as f:
        f.write(line + "\n")


def _log_chan(line: str) -> None:
    """B104: request proxy CHAN (tra 599, khong goi upstream) ghi rieng vao chan.log, cung dinh dang missing.log.
    Truoc day chi in ra man hinh -> Sun nhan 599 giong het 'thieu ban ghi' ma run_eval khong co dau vet nao de phan
    biet (BAI 47 G1: 4 luot POST /api/rest/v1/report bi chan). Chan KHONG phai thieu ban ghi: ghi them ban ghi cung
    khong chua duoc, nen khong ghi vao missing.log (nap_thieu.py doc missing.log)."""
    # Chan xay ra truoc moi viec (ke ca khi chua co ban ghi nao) -> thu muc co the chua co; ghi log khong duoc
    # lam do request (Sun phai van nhan 599 nhu cu).
    os.makedirs(SNAP_DIR, exist_ok=True)
    with open(os.path.join(SNAP_DIR, "chan.log"), "a", encoding="utf-8") as f:
        f.write(line + "\n")


def duong_an_toan(path: str):
    """Tra duong da kiem (gui nguyen cho upstream) hoac None neu phai chan.

    Proxy kiem startswith("/api/") tren duong tho, nhung httpx rut gon dau cham
    truoc khi gui -> /api/../pools lot ra ngoai /api/ (tester B53a3). Duong hop le
    cua MES khong bao gio co doan "." / ".." hay ky tu ma hoa dau cham, gach cheo
    -> chan han thay vi co doan ket qua sau khi rut gon.
    """
    thap = path.lower()
    if "\\" in path or any(m in thap for m in ("%2e", "%2f", "%5c")):
        return None
    giai = unquote(path)
    # Tomcat/Spring doc "..;x" la ".." (tham so path) -> /api/..;/pools ra ngoai /api/.
    # Endpoint MES khong dung ";" -> chan han thay vi tach tham so roi doan.
    if ";" in giai:
        return None
    if any(d in (".", "..") for d in giai.split("/")):
        return None
    return path


# POST duy nhat Sun goi toi MES: tra loi chat luong (templates.yaml quality.process_defect.*,
# method POST). Moi POST khac co the la ghi (vd production/save) -> proxy ghi khong duoc
# chuyen sang MES that. Sun them POST doc moi thi phai them vao day (va README).
POST_DOC_DUOC_PHEP = frozenset({
    "/api/rest/v1/process-defect/search-v2",
})


def post_duoc_phep(path: str) -> bool:
    return path in POST_DOC_DUOC_PHEP


def trong_api(path: str) -> bool:
    # Kiem ca duong tho lan duong da giai ma + chuan hoa: hai cach doc phai cung
    # nam trong /api/ thi moi chuyen tiep.
    return path.startswith("/api/") and posixpath.normpath(unquote(path)).startswith("/api/")


class Handler(BaseHTTPRequestHandler):
    mode = "replay"
    factory = "TMS"
    upstream = ""

    def log_message(self, *a):  # tat log mac dinh cua http.server
        pass

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def _handle(self, method: str):
        u = urlparse(self.path)
        params = parse_qsl(u.query, keep_blank_values=True)
        n = int(self.headers.get("Content-Length") or 0)
        body_in = self.rfile.read(n) if n else b""
        duong = duong_an_toan(u.path)
        if duong is None:
            # Chan truoc moi viec: khong goi upstream, khong tru tran, khong ghi ban ghi.
            print("  CHAN %s %s (doan . / .. / ky tu ma hoa trong duong dan)" % (self.factory, method))
            _log_chan("%s %s %s" % (self.factory, method, self.path))
            self.send_response(599)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": "proxy chan: duong dan co doan . / .. hoac ky tu ma hoa"}).encode())
            return
        if method == "POST" and not post_duoc_phep(duong):
            # Cung muc chan voi duong xau: khong goi upstream, khong tru tran, khong ghi.
            print("  CHAN %s POST %s (ngoai danh sach POST doc)" % (self.factory, duong))
            _log_chan("%s %s %s?%s" % (self.factory, method, duong, u.query))
            self.send_response(599)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": "proxy chan: POST ngoai danh sach POST doc"}).encode())
            return
        key = _key(self.factory, duong, params, method, body_in)
        rec = _load(self.factory, key)

        if rec is None and self.mode == "record":
            # May quet goi /pools/... ; khong duoc chuyen tiep nhung request do sang
            # MES that, va khong vuot tran luot ghi. Tran <= 0 chi dat duoc tu ma
            # (test), env luon ra so duong (_doc_tran).
            with _GHI_LOCK:
                cho_phep = trong_api(duong) and (GHI_TOI_DA <= 0 or _DA_GHI["n"] < GHI_TOI_DA)
                if cho_phep:
                    _DA_GHI["n"] += 1
            if not cho_phep:
                print("  CHAN %s %s %s (ngoai /api/ hoac het tran %d)" % (self.factory, method, duong, GHI_TOI_DA))
                _log_chan("%s %s %s?%s" % (self.factory, method, duong, u.query))
                self.send_response(599)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"error": "proxy chan: ngoai /api/ hoac het tran ghi"}).encode())
                return
            try:
                headers = {k: v for k, v in self.headers.items()
                           if k.lower() in ("authorization", "screenid", "featurecode", "feature-code",
                                            "x-feature-code", "accept", "user-agent", "content-type")}
                r = httpx.request(method, self.upstream + duong, params=params, headers=headers,
                                  content=body_in or None, timeout=120)
                rec = {"status": r.status_code, "body": r.text, "path": duong, "method": method,
                       "params": params, "recorded_at": datetime.utcnow().isoformat() + "Z"}
                # Chi bat voi gia tri ro rang: "0"/"false" truoc day bi coi la bat vi chuoi khac rong
                bat_chi_200 = os.getenv("SUN_GHI_CHI_200", "").strip().lower() in ("1", "true", "yes")
                if r.status_code != 200 and bat_chi_200:
                    # B53a5 nap_thieu: 4xx (vd thieu featureCode / token het han) khong phai du lieu -> tra nguyen
                    # cho ben goi nhung khong luu, de lan sau con thu lai duoc thay vi phat lai mai loi.
                    print("  CANH BAO %s %s %s -> %d, khong luu" % (self.factory, method, duong, r.status_code))
                else:
                    _save(self.factory, key, rec)
                    print("  ghi  %s %s %s (%d byte)" % (self.factory, method, duong, len(r.text)))
            except Exception as e:
                self.send_response(599)
                self.end_headers()
                self.wfile.write(("proxy loi: %s" % e).encode())
                return

        if rec is None:
            line = "%s %s %s?%s" % (self.factory, method, duong, u.query)
            _log_missing(line)
            print("  THIEU %s" % line)
            self.send_response(599)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": "chua ghi request nay", "key": key}).encode())
            return

        body = rec["body"].encode("utf-8")
        self.send_response(rec["status"])
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def bind_mac_dinh(upstream: str) -> str:
    """Dia chi nghe cua proxy khi khong truyen bind.

    Proxy ghi chuyen tiep sang MES that kem Authorization -> khong mo 0.0.0.0 tru
    khi dat tay SUN_PROXY_BIND. Upstream 172.17.0.1 = dang chay tren 113, container
    eval goi qua host-gateway -> nghe 172.17.0.1 (chi container cung may toi duoc).
    Con lai 127.0.0.1.
    """
    tay = os.getenv("SUN_PROXY_BIND")
    if tay:
        return tay
    host = urlparse(upstream).hostname or ""
    return _MES_HOST_113 if host == _MES_HOST_113 else "127.0.0.1"


def serve(port: int, factory: str, upstream: str, mode: str, bind: str = "") -> ThreadingHTTPServer:
    cls = type("H_%s" % factory, (Handler,), {"mode": mode, "factory": factory, "upstream": upstream})
    srv = ThreadingHTTPServer((bind or bind_mac_dinh(upstream), port), cls)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def stats() -> str:
    out = []
    for _, (factory, _) in FACTORIES.items():
        d = os.path.join(SNAP_DIR, factory)
        n = len([f for f in os.listdir(d)]) if os.path.isdir(d) else 0
        out.append("%s: %d ban ghi" % (factory, n))
    return " · ".join(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["record", "replay", "stats"])
    args = ap.parse_args()
    os.makedirs(SNAP_DIR, exist_ok=True)

    if args.mode == "stats":
        print(stats())
        return 0

    if args.mode == "record" and not chon_upstream():
        print("canh bao: chua voi toi MES truc tiep — tren may dev can mo ssh_forward truoc")
    for port, (factory, upstream) in FACTORIES.items():
        bind = bind_mac_dinh(upstream)
        serve(port, factory, upstream, args.mode, bind=bind)
        print("cong %s:%d -> %s (%s)" % (bind, port, factory,
                                        "ghi tu " + upstream if args.mode == "record" else "phat lai"))
    print("da luu: " + stats())
    print("Ctrl+C de dung.")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        print("\ndung. " + stats())
    return 0


if __name__ == "__main__":
    sys.exit(main())
