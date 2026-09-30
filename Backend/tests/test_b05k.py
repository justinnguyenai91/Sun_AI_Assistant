# -*- coding: utf-8 -*-
"""B05k — vun cua reviewer B05g.

(1) chup_api.mask che token / feature code o dang thuong, urlencode (quote, quote_plus) va JSON-escape (\\" , \\/),
    ke ca 'Bearer <tok>' da urlencode; khong con chuoi con >= 8 ky tu cua token.
(2) feature code < 6 ky tu khong vao danh sach che; token luon che du ngan.
(3) don_dep.pick_backups voi dest khong ton tai -> [] + CANH BAO; don_dep.main thoat 0.
(4) drive_fetch._resolve_latest so "cu hon 2 ngay" theo gio_vn.hom_nay().
(5) HTTP loi co requestId (goc / data / error) -> ChupError giu "requestId=<da che>", ke ca sau moc 160 ky tu.

Chi thu muc mkdtemp (xoa bang bien do). Khong Docker, khong MES, khong Groq.
Chay: python tests/test_b05k.py (tu thu muc Backend).
"""
import datetime as dt
import io
import json
import logging
import os
import shutil
import sys
import tempfile
from urllib.parse import quote, quote_plus

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx  # noqa: E402

from app.dw import check_api as ca  # noqa: E402
from app.dw import chup_api as cu  # noqa: E402
from app.dw import don_dep as dd  # noqa: E402
from app.dw import drive_fetch as df  # noqa: E402
from app.dw import gio_vn  # noqa: E402

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def leak(msg, tok, k=8):
    """Chuoi con dai k dau tien cua `tok` con nam trong msg (None = khong lot)."""
    for i in range(len(tok) - k + 1):
        if tok[i:i + k] in msg:
            return tok[i:i + k]
    return None


BASE = {"MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-tms.gia:9082", "DJVN": "http://mes-djvn.gia:9083"})}


def loi_http(env, text, status=401):
    cfg = cu.config(env)
    client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(status, text=text)))
    yc = next(y for y in ca.YEU_CAU_CHUP if y.folder == "TMS")
    d = tempfile.mkdtemp(prefix="sun_test_b05k_")
    try:
        cu.chup_one(client, cfg, yc, d, cu.Budget(5))
    except cu.ChupError as e:
        return str(e)
    finally:
        client.close()
        shutil.rmtree(d, ignore_errors=True)
    return ""


# ============================================================================ (1) che moi dang
# Co '/', '"', '+', '=' va dau cach: moi cach ma hoa cho ra chuoi khac nhau
TOKEN = 'ab/cd"ef+gh=ij 12345XYZ'
FEAT = "feat/bi mat+9"
env = dict(BASE, EXTERNAL_API_TOKEN=TOKEN, EXTERNAL_API_FEATURE_CODE=FEAT)
js = json.dumps(TOKEN)[1:-1]
forms = {
    "thuong": TOKEN,
    "quote": quote(TOKEN),
    "quote safe=''": quote(TOKEN, safe=""),
    "quote_plus": quote_plus(TOKEN),
    'JSON \\"': js,
    "JSON \\/": js.replace("/", "\\/"),
    "Bearer quote": quote("Bearer " + TOKEN, safe=""),
    "Bearer quote_plus": quote_plus("Bearer " + TOKEN),
    "Bearer JSON \\/": json.dumps("Bearer " + TOKEN)[1:-1].replace("/", "\\/"),
}
for name, f in forms.items():
    msg = loi_http(env, "loi: [%s] het" % f)
    bad = leak(msg, TOKEN) or leak(msg, f)
    check("(1) token dang %s bi che (%s)" % (name, msg), not bad and cu.MASK in msg and "HTTP 401" in msg)
    check("(1) token dang %s: khong con nua 'Bearer' ma hoa (%s)" % (name, msg),
          "Bearer%20" not in msg and "Bearer+" not in msg)
# Ca than JSON that (json.dumps tu escape '"'; mot so gateway escape them '/')
body = json.dumps({"message": "sai token %s" % TOKEN, "header": "Bearer " + TOKEN}).replace("/", "\\/")
msg = loi_http(env, body)
check("(1) than JSON thuc te: khong lot token (%s)" % msg, not leak(msg, TOKEN) and not leak(msg, js))
# Feature code cung o moi dang
for f in (FEAT, quote(FEAT, safe=""), quote_plus(FEAT), json.dumps(FEAT)[1:-1].replace("/", "\\/")):
    msg = loi_http(env, "feature=%s." % f)
    check("(1) feature dang %r bi che (%s)" % (f, msg), f not in msg and msg.endswith("feature=***."))
check("(1) mask: dai truoc — 'Bearer%20T' khong con nua 'Bearer%20'",
      cu.mask("x Bearer%20tokDAIxx y", ["Bearer tokDAIxx", "tokDAIxx"]) == "x *** y")

# ============================================================================ (2) nguong 6 ky tu
env_ab = dict(BASE, EXTERNAL_API_TOKEN="tokBIMAT123456", EXTERNAL_API_FEATURE_CODE="AB")
check("(2) feature 'AB' khong vao secrets", "AB" not in cu.config(env_ab)["secrets"])
msg = loi_http(env_ab, "ABC loi")
check("(2) feature 'AB' khong bien 'ABC' thanh '***C' (%s)" % msg, msg.endswith("HTTP 401 ABC loi"))
env_6 = dict(BASE, EXTERNAL_API_TOKEN="tokBIMAT123456", EXTERNAL_API_FEATURE_CODE="ABCDEF")
check("(2) feature 'ABCDEF' (6 ky tu) vao secrets", "ABCDEF" in cu.config(env_6)["secrets"])
msg = loi_http(env_6, "f=ABCDEF.")
check("(2) feature 'ABCDEF' bi che (%s)" % msg, msg.endswith("f=***."))
env_s = dict(BASE, EXTERNAL_API_TOKEN="abc")
sec = cu.config(env_s)["secrets"]
check("(2) token ngan 'abc' van trong secrets (%s)" % sec, "abc" in sec and "Bearer abc" in sec)
msg = loi_http(env_s, "tok=abc; h=Bearer%20abc")
check("(2) token ngan 'abc' bi che ca dang urlencode (%s)" % msg,
      "abc" not in msg and msg.endswith("tok=***; h=***"))
env_sb = dict(BASE, EXTERNAL_API_TOKEN="Bearer abc")
msg = loi_http(env_sb, "tok=abc")
check("(2) token 'Bearer abc' trong env: 'abc' tran van bi che (%s)" % msg, msg.endswith("tok=***"))

# ============================================================================ (5) requestId
TK = "tokBIMAT123456"
env_r = dict(BASE, EXTERNAL_API_TOKEN=TK)
msg = loi_http(env_r, json.dumps({"message": "loi", "requestId": "req-1"}), status=500)
check("(5) requestId o goc (%s)" % msg, msg.endswith(" requestId=req-1") and "HTTP 500" in msg)
msg = loi_http(env_r, json.dumps({"data": {"requestId": 4711}}), status=500)
check("(5) requestId so trong data (%s)" % msg, msg.endswith(" requestId=4711"))
msg = loi_http(env_r, json.dumps({"error": {"requestId": "e-9"}}), status=502)
check("(5) requestId trong error (%s)" % msg, msg.endswith(" requestId=e-9"))
body = json.dumps({"message": "x" * 250, "requestId": "req-sau-200"})
check("(5) du lieu test: requestId nam sau ky tu 200", body.index("req-sau-200") > 200)
msg = loi_http(env_r, body, status=500)
check("(5) requestId sau moc 160 van giu (%s)" % msg[-40:], msg.endswith(" requestId=req-sau-200"))
msg = loi_http(env_r, json.dumps({"requestId": {"a": 1}, "m": "z"}), status=500)
check("(5) requestId la dict -> bo qua (%s)" % msg, "requestId=" not in msg)
msg = loi_http(env_r, json.dumps({"requestId": True}), status=500)
check("(5) requestId bool -> bo qua (%s)" % msg, not msg.endswith("requestId=True"))
msg = loi_http(env_r, json.dumps({"message": "y" * 300, "requestId": "r-%s-z" % TK}), status=500)
check("(5) requestId chua token -> che truoc khi noi (%s)" % msg[-40:],
      TK not in msg and not leak(msg, TK) and msg.endswith(" requestId=r-***-z"))
msg = loi_http(env_r, json.dumps({"requestId": "Q" * 300}), status=500)
RIDM = getattr(cu, "RID_MAX", 80)
check("(5) requestId dai cat %d ky tu" % RIDM, msg.endswith(" requestId=" + "Q" * RIDM))
msg = loi_http(env_r, "khong phai json requestId=abc", status=500)
check("(5) than khong JSON: khong them requestId (%s)" % msg, msg.endswith("HTTP 500 khong phai json requestId=abc"))
msg = loi_http(env_r, json.dumps([{"requestId": "r"}]), status=500)
check("(5) than JSON la list: khong them (%s)" % msg, msg.count("requestId=") == 0)

# ============================================================================ (3) dest thieu
t = tempfile.mkdtemp(prefix="sun_test_b05k_")
try:
    missing = os.path.join(t, "khong_co")
    lines = []
    try:
        got = dd.pick_backups(missing, lines.append)
        err = None
    except Exception as e:  # noqa: BLE001
        got, err = None, e
    check("(3) pick_backups dest thieu -> [] khong nem (%r)" % err, got == [] and err is None)
    check("(3) pick_backups in CANH BAO ... khong ton tai (%s)" % lines,
          any(x.startswith("CANH BAO:") and "khong ton tai" in x for x in lines))
    logd = os.path.join(t, "log")
    os.makedirs(logd)
    old = sys.stdout
    sys.stdout = io.StringIO()
    try:
        rc = dd.main(["--dest", missing, "--log-dir", logd, "--snap", os.path.join(t, "snap_khong_co")])
    except BaseException as e:  # noqa: BLE001
        rc = e
    finally:
        cap = sys.stdout.getvalue()
        sys.stdout = old
    check("(3) don_dep.main --dest thieu thoat 0 (%r)" % rc, rc == 0)
    check("(3) main in CANH BAO + KET QUA (%s)" % cap.strip()[-120:],
          "khong ton tai" in cap and "KET QUA:" in cap)
finally:
    shutil.rmtree(t)

# ============================================================================ (4) drive_fetch ngay VN
# 00:30 VN ngay 10/01/2030 = 17:30 UTC ngay 09/01: nam xa ngay may that de date.today() cho ket qua khac
real_hom_nay = gio_vn.hom_nay


def fake_hom_nay(now=None):
    return real_hom_nay(dt.datetime(2030, 1, 9, 17, 30, tzinfo=dt.timezone.utc) if now is None else now)


class Cap(logging.Handler):
    def __init__(self):
        super().__init__()
        self.msgs = []

    def emit(self, rec):
        self.msgs.append(rec.getMessage())


def warns(name):
    h = Cap()
    lg = logging.getLogger("drive_fetch")
    lg.addHandler(h)
    lv = lg.level
    lg.setLevel(logging.DEBUG)
    try:
        df._resolve_latest(None, "TMS", [("1" + "a" * 25, name, "SQL")])
    finally:
        lg.removeHandler(h)
        lg.setLevel(lv)
    return [m for m in h.msgs if "cu hon 2 ngay" in m]


gio_vn.hom_nay = fake_hom_nay
try:
    check("(4) gia gio: hom nay VN = 2030-01-10", gio_vn.hom_nay() == dt.date(2030, 1, 10))
    w = warns("TMS_backup_2030-01-07_0100.sql")
    check("(4) backup 07/01, hom nay VN 10/01 (UTC con 09/01): CO canh bao (%s)" % w, len(w) == 1)
    w = warns("TMS_backup_2030-01-08_0100.sql")
    check("(4) backup 08/01 (dung 2 ngay VN): KHONG canh bao (%s)" % w, not w)
finally:
    gio_vn.hom_nay = real_hom_nay

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
