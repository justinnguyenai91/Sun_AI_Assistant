# -*- coding: utf-8 -*-
"""Mo duong tu may chay test toi MES nha may (qua server 113).

MES nha may chi nghe tren 172.17.0.1:19083/19084 ben trong server 113 (tunnel
tu may B). May dev khong voi toi duoc, nen script nay mo 2 cong local:

    127.0.0.1:19083  ->  113:172.17.0.1:19083  (TMS)
    127.0.0.1:19084  ->  113:172.17.0.1:19084  (DJVN)

Chi can khi GHI du lieu cho bo eval. Luc phat lai thi khong can.

Thong tin dang nhap lay tu bien moi truong, KHONG ghi trong ma nguon:
    SUN_SSH_HOST (mac dinh 113.161.32.179) · SUN_SSH_USER · SUN_SSH_PASSWORD
"""
from __future__ import annotations

import os
import select
import socket
import socketserver
import sys
import threading

import paramiko

HOST = os.getenv("SUN_SSH_HOST", "113.161.32.179")
USER = os.getenv("SUN_SSH_USER", "dthaus_server")
PASSWORD = os.getenv("SUN_SSH_PASSWORD", "")
PORTS = [19083, 19084]
REMOTE_HOST = "172.17.0.1"


_CLIENT = None
_LOCK = threading.Lock()


def _transport() -> paramiko.Transport:
    """Lay phien SSH dang song; mat mang thi tu noi lai (da dinh 18/09)."""
    global _CLIENT
    with _LOCK:
        t = _CLIENT.get_transport() if _CLIENT else None
        if t is not None and t.is_active():
            return t
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        client.connect(HOST, username=USER, password=PASSWORD, timeout=25)
        t = client.get_transport()
        t.set_keepalive(20)
        _CLIENT = client
        print("  (da noi lai phien SSH toi %s)" % HOST)
        return t


class _Handler(socketserver.BaseRequestHandler):
    remote_port: int

    def handle(self):
        try:
            chan = _transport().open_channel(
                "direct-tcpip", (REMOTE_HOST, self.remote_port), self.request.getpeername())
        except Exception as e:
            print("  khong mo duoc kenh toi %s:%d — %s" % (REMOTE_HOST, self.remote_port, e))
            return
        if chan is None:
            return
        try:
            while True:
                r, _, _ = select.select([self.request, chan], [], [], 60)
                if self.request in r:
                    data = self.request.recv(32768)
                    if not data:
                        break
                    chan.sendall(data)
                if chan in r:
                    data = chan.recv(32768)
                    if not data:
                        break
                    self.request.sendall(data)
        except (OSError, socket.error):
            pass
        finally:
            try:
                chan.close()
            except Exception:
                pass


class _Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


def start() -> list:
    if not PASSWORD:
        print("Thieu SUN_SSH_PASSWORD (bien moi truong).")
        return []
    _transport()
    servers = []
    for port in PORTS:
        cls = type("H%d" % port, (_Handler,), {"remote_port": port})
        srv = _Server(("127.0.0.1", port), cls)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        servers.append(srv)
        print("127.0.0.1:%d -> %s:%s:%d" % (port, HOST, REMOTE_HOST, port))
    return servers


def main() -> int:
    if not start():
        return 1
    print("Dang mo. Ctrl+C de dung.")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        print("\ndung.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
