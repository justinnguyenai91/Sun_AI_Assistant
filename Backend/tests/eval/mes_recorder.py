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
import sys
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlparse

import httpx

HERE = os.path.dirname(os.path.abspath(__file__))
SNAP_DIR = os.path.join(HERE, "snapshots")

# Cong cua proxy tren may chay test -> nha may + dia chi MES that (qua tunnel).
FACTORIES = {
    8091: ("TMS", "http://127.0.0.1:19083"),
    8092: ("DJVN", "http://127.0.0.1:19084"),
}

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
    with gzip.open(p, "wt", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False)


def _log_missing(line: str) -> None:
    with open(os.path.join(SNAP_DIR, "missing.log"), "a", encoding="utf-8") as f:
        f.write(line + "\n")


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
        key = _key(self.factory, u.path, params, method, body_in)
        rec = _load(self.factory, key)

        if rec is None and self.mode == "record":
            try:
                headers = {k: v for k, v in self.headers.items()
                           if k.lower() in ("authorization", "screenid", "featurecode", "feature-code",
                                            "x-feature-code", "accept", "user-agent", "content-type")}
                r = httpx.request(method, self.upstream + u.path, params=params, headers=headers,
                                  content=body_in or None, timeout=120)
                rec = {"status": r.status_code, "body": r.text, "path": u.path, "method": method,
                       "params": params, "recorded_at": datetime.utcnow().isoformat() + "Z"}
                _save(self.factory, key, rec)
                print("  ghi  %s %s %s (%d byte)" % (self.factory, method, u.path, len(r.text)))
            except Exception as e:
                self.send_response(599)
                self.end_headers()
                self.wfile.write(("proxy loi: %s" % e).encode())
                return

        if rec is None:
            line = "%s %s %s?%s" % (self.factory, method, u.path, u.query)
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


def serve(port: int, factory: str, upstream: str, mode: str) -> ThreadingHTTPServer:
    cls = type("H_%s" % factory, (Handler,), {"mode": mode, "factory": factory, "upstream": upstream})
    srv = ThreadingHTTPServer(("0.0.0.0", port), cls)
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

    for port, (factory, upstream) in FACTORIES.items():
        serve(port, factory, upstream, args.mode)
        print("cong %d -> %s (%s)" % (port, factory, "ghi tu " + upstream if args.mode == "record" else "phat lai"))
    print("da luu: " + stats())
    print("Ctrl+C de dung.")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        print("\ndung. " + stats())
    return 0


if __name__ == "__main__":
    sys.exit(main())
