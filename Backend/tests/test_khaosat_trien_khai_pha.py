# -*- coding: utf-8 -*-
"""B47 — thu pha (sun-tester): ca co tinh lam hong cho phan B47 cua Khaosat (db.che B45d, BoQueryLog, mount giao
dien, quan_tri). Khong can Docker, khong can DB (quan_tri chi thu argparse).

F1 hoi quy B45d-1: truoc B47 (db.py 12f06cd) cac SDT dinh chu CO dau tach deu bi che; nhanh (?<![A-Za-z]) moi
   lam chung lot vi nhanh dinh chu chi nhan day so LIEN.
F2 khong che nham ma lo / ma lenh / tien.
F3 rong / None / tieng Han / tieng Viet.
F4 BoQueryLog voi ban ghi la (args ngan, dict, khong phai chuoi, nhieu '?').
F5 dist la (rong, la file, env khoang trang) + file tinh trung ten route API.
F6 quan_tri doi so la -> argparse ma 2.

Chay: python tests/test_khaosat_trien_khai_pha.py (tu thu muc Backend).
"""
import contextlib
import io
import logging
import os
import secrets
import shutil
import sys
import tempfile

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(BACKEND)
sys.path.insert(0, ROOT)
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from fastapi.testclient import TestClient  # noqa: E402

_ENVS = ("KHAOSAT_DATABASE_URL", "KHAOSAT_ADMIN_TOKEN", "KHAOSAT_RATE_LIMIT", "KHAOSAT_DIST")
_SAVED = {k: os.environ.get(k) for k in _ENVS}
for _k in _ENVS:
    os.environ.pop(_k, None)

from Khaosat import api  # noqa: E402
from Khaosat import db  # noqa: E402
from Khaosat import quan_tri  # noqa: E402

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


TOK = "3f1c0000-aaaa-bbbb-cccc-%s" % secrets.token_hex(6)
HTML = "<!doctype html><html><body>KHAOSAT-PHA-%s</body></html>" % secrets.token_hex(4)

# F1
for _s in ("Zalo0912 345 678", "sdt0912.345.678", "Hotline0912-345-678", "Kakao010 1234 5678"):
    check("F1 che: SDT dinh chu co dau tach van che (%r -> %r)" % (_s, db.che(_s)), "[so-dien-thoai]" in db.che(_s))

# F2
for _s in ("FAC01-2025-0012", "DJVN1-2025-0012", "WO-20251231-0001", "lot20251231123", "OT840000 gio",
           "FAC01 2025 0012", "don 1.200.000 d", "Line0101"):
    check("F2 che: khong che nham %r (%r)" % (_s, db.che(_s)), db.che(_s) == _s)

# F3
check("F3 che: '' -> ''", db.che("") == "")
check("F3 che: None -> None", db.che(None) is None)
check("F3 che: tieng Han '번호01012345678' van che", db.che("번호01012345678") == "번호[so-dien-thoai]")
check("F3 che: tieng Viet 'số0912345678' van che", db.che("số0912345678") == "số[so-dien-thoai]")

# F4
for _args in (("a", "GET"), {"x": 1}, ("a", "GET", 5, "1.1", 200), ("a", "GET", "/?", "1.1", 200),
              ("a", "GET", "/p?x=1?token=" + TOK, "1.1", 200)):
    _r = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, "m", None, None)
    _r.args = _args
    try:
        _ok = api.BoQueryLog().filter(_r) is True
    except Exception as _e:  # noqa: BLE001
        _ok = False
        print("   loi", repr(_e))
    check("F4 BoQueryLog khong vo voi args %r" % (_args,), _ok and TOK not in repr(_r.args))

# F5
t = tempfile.mkdtemp(prefix="ks_dist_pha_")
try:
    _c = TestClient(api.tao_app(dist=t, rate_limit=100000))
    check("F5 dist rong: / 404 (khong 500)", _c.get("/").status_code == 404)
    check("F5 dist rong: /health van 200", _c.get("/health").status_code == 200)
    _f = os.path.join(t, "la-file")
    with open(_f, "w", encoding="utf-8") as f:
        f.write("x")
    _c = TestClient(api.tao_app(dist=_f, rate_limit=100000))
    check("F5 dist la file: khong mount, /health 200", _c.get("/health").status_code == 200)
    for _ten in ("cau-hoi", "health", "xuat.csv"):
        with open(os.path.join(t, _ten), "w", encoding="utf-8") as f:
            f.write("FILE-TINH-" + _ten)
    with open(os.path.join(t, "index.html"), "w", encoding="utf-8") as f:
        f.write(HTML)
    _c = TestClient(api.tao_app(dist=t, rate_limit=100000))
    check("F5 file tinh 'health' trong dist khong nuot route /health", "FILE-TINH" not in _c.get("/health").text)
    check("F5 file tinh 'xuat.csv' khong lo ra thay route quan tri", _c.get("/xuat.csv").status_code == 503)
    check("F5 /..%2f..%2fetc%2fpasswd khong lot", "root:" not in _c.get("/..%2f..%2fetc%2fpasswd").text)
    check("F5 / van ra index.html", HTML in _c.get("/").text)
    os.environ["KHAOSAT_DIST"] = "   "
    try:
        _a = api.tao_app(rate_limit=100000)
        check("F5 KHAOSAT_DIST chi khoang trang -> app van len", _a is not None)
    finally:
        os.environ.pop("KHAOSAT_DIST", None)
finally:
    shutil.rmtree(t)

# F6
for _argv in (["dong-vong", "abc"], [], ["lenh-la"]):
    _e = io.StringIO()
    try:
        with contextlib.redirect_stderr(_e):
            quan_tri.main(_argv, conn=object())
        _rc = 0
    except SystemExit as _x:
        _rc = _x.code
    check("F6 quan_tri %r -> argparse ma 2 (%r)" % (_argv, _rc), _rc == 2)

for k, v in _SAVED.items():
    if v is None:
        os.environ.pop(k, None)
    else:
        os.environ[k] = v
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
