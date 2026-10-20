# -*- coding: utf-8 -*-
"""CORS-DEL: FE MES khong xoa duoc hoi thoai — preflight DELETE bi chan.

Hai lop cung tra preflight: RequestIDMiddleware (ngoai cung, cat ngan OPTIONS) va
CORSMiddleware (ben trong). Ca hai tung ghi cung "GET,POST,OPTIONS" -> DELETE
/history/conversations/<sid> chua tung toi backend. Test chay tren app THAT (app.app)
de bat dung lop tra loi trinh duyet, va tren app nho chi gan attach_cors de kiem lop trong.

Chay: cd Backend && ../.venv/bin/python tests/test_cors_delete.py
Khong Docker, khong mang, khong Groq/MES.
"""
import io
import os
import re
import sys

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

# settings.py doi cac bien nay khi import; chi dien gia tri gia neu moi truong chua co
# (khong ghi de cau hinh that neu nguoi chay da nap).
for _k, _v in (("BACKEND", "llama"), ("LLAMA_URL", "http://127.0.0.1:9"), ("API_KEYS", "k_test"),
               ("RATE_LIMIT", "1000"), ("ALLOW_ORIGINS", "http://172.16.1.20"), ("PORT", "8000")):
    os.environ.setdefault(_k, _v)

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.settings import settings  # noqa: E402
from app.security import attach_cors  # noqa: E402
from app.app import app as app_that  # noqa: E402

fails = 0
n = 0


def kiem(dk, ten, chi_tiet=""):
    global fails, n
    n += 1
    if dk:
        print("  OK  ", ten)
    else:
        fails += 1
        print("  SAI ", ten, chi_tiet)


def _methods(r):
    return {m.strip().upper() for m in r.headers.get("access-control-allow-methods", "").split(",") if m.strip()}


# Origin hop le: lay tu cau hinh, khong viet tay — neu ALLOW_ORIGINS rong thi thu mot origin khop regex.
ORIGIN = next((o for o in settings.ALLOW_ORIGINS if o and o != "*"), None)
if not ORIGIN and settings.ALLOW_ORIGIN_REGEX:
    for _o in ("http://172.16.1.20", "http://localhost:5173", "http://127.0.0.1:5173"):
        if re.fullmatch(settings.ALLOW_ORIGIN_REGEX, _o):
            ORIGIN = _o
            break
if not ORIGIN:
    print("HONG — khong tim duoc origin hop le trong ALLOW_ORIGINS/ALLOW_ORIGIN_REGEX")
    sys.exit(1)
EVIL = "http://evil.example"
if EVIL in settings.ALLOW_ORIGINS or (settings.ALLOW_ORIGIN_REGEX and re.fullmatch(settings.ALLOW_ORIGIN_REGEX, EVIL)):
    print("HONG — cau hinh cho phep ca %s, khong kiem duoc origin la" % EVIL)
    sys.exit(1)

SID_PATH = "/history/conversations/abc123"


def preflight(client, method, origin=ORIGIN, path=SID_PATH):
    return client.options(path, headers={
        "Origin": origin,
        "Access-Control-Request-Method": method,
        "Access-Control-Request-Headers": "authorization,content-type",
    })


print("[0] Route DELETE /history/conversations/{session_id} ton tai")
co_route = any(getattr(r, "path", "") == "/history/conversations/{session_id}"
               and "DELETE" in (getattr(r, "methods", None) or set()) for r in app_that.routes)
kiem(co_route, "route DELETE co trong app that")
if not co_route:
    print("HONG — khong co route DELETE /history/conversations/{session_id}")
    sys.exit(1)

print("[1] App that (lop RequestIDMiddleware tra preflight)")
c = TestClient(app_that, raise_server_exceptions=False)
r = preflight(c, "DELETE")
kiem(r.status_code == 200, "preflight DELETE -> 200", r.status_code)
kiem("DELETE" in _methods(r), "allow-methods chua DELETE", r.headers.get("access-control-allow-methods"))
kiem(r.headers.get("access-control-allow-origin") == ORIGIN, "allow-origin = origin hop le",
     r.headers.get("access-control-allow-origin"))
for m in ("GET", "POST", "OPTIONS"):
    kiem(m in _methods(r), "allow-methods van co %s" % m)
for m in ("PUT", "PATCH", "*"):
    kiem(m not in _methods(r), "allow-methods KHONG co %s" % m, r.headers.get("access-control-allow-methods"))
r = preflight(c, "PUT")
kiem("PUT" not in _methods(r), "preflight PUT -> khong cho PUT", r.headers.get("access-control-allow-methods"))
r = preflight(c, "DELETE", origin=EVIL)
kiem("access-control-allow-origin" not in r.headers, "origin la -> khong co allow-origin",
     r.headers.get("access-control-allow-origin"))
kiem(r.status_code != 200, "origin la -> khong 200", r.status_code)
# Preflight cho cac duong khac cua FE van chay nhu cu
r = preflight(c, "POST", path="/v1/chat/completions")
kiem(r.status_code == 200 and "POST" in _methods(r), "preflight POST /v1/chat/completions van 200 + POST")
r = preflight(c, "GET", path="/history/conversations")
kiem(r.status_code == 200 and "GET" in _methods(r), "preflight GET /history/conversations van 200 + GET")

print("[2] Lop trong: CORSMiddleware tu attach_cors (app nho)")
nho = FastAPI()
attach_cors(nho)


@nho.delete("/history/conversations/{sid}")
def _xoa(sid: str):
    return {"ok": sid}


@nho.get("/history/conversations")
def _ds():
    return []


cn = TestClient(nho, raise_server_exceptions=False)
r = preflight(cn, "DELETE")
kiem(r.status_code == 200, "CORSMiddleware preflight DELETE -> 200", r.status_code)
kiem("DELETE" in _methods(r), "CORSMiddleware allow-methods chua DELETE", r.headers.get("access-control-allow-methods"))
kiem(r.headers.get("access-control-allow-credentials") == "true", "credentials van true")
for m in ("GET", "POST"):
    kiem(m in _methods(r), "CORSMiddleware van co %s" % m)
r = preflight(cn, "PUT")
kiem(r.status_code == 400 and "PUT" not in _methods(r), "CORSMiddleware tu choi PUT", r.status_code)
r = preflight(cn, "DELETE", origin=EVIL)
kiem("access-control-allow-origin" not in r.headers, "CORSMiddleware origin la -> khong allow-origin")
r = cn.delete(SID_PATH, headers={"Origin": ORIGIN})
kiem(r.status_code == 200 and r.headers.get("access-control-allow-origin") == ORIGIN,
     "DELETE that -> 200 + allow-origin", (r.status_code, r.headers.get("access-control-allow-origin")))
r = cn.delete(SID_PATH, headers={"Origin": EVIL})
kiem("access-control-allow-origin" not in r.headers, "DELETE tu origin la -> khong allow-origin")

print("DAT — 0 loi (%d ca)" % n if fails == 0 else "HONG — %d loi / %d ca" % (fails, n))
sys.exit(1 if fails else 0)
