# -*- coding: utf-8 -*-
"""Kiem thu doc lap B05k (sun-tester): co tinh lam lo token qua ChupError / out() cua chup_api.run, ranh gioi ngay VN
cua drive_fetch, don_dep voi dest thieu / la file / symlink hong.

Chi thu muc mkdtemp (xoa bang dung bien do). Khong Docker, khong MES, khong Groq.
Chay: python tests/test_tester_b05k.py (tu thu muc Backend).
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
ghi_chu = []


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def lot(msg, tok, k=6):
    for i in range(len(tok) - k + 1):
        if tok[i:i + k] in msg:
            return tok[i:i + k]
    return None


BASE = {"MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-tms.gia:9082", "DJVN": "http://mes-djvn.gia:9083"})}


def loi_http(env, text, status=401, ctype=None):
    cfg = cu.config(env)
    hdr = {"content-type": ctype} if ctype else None
    client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(status, text=text, headers=hdr)))
    yc = next(y for y in ca.YEU_CAU_CHUP if y.folder == "TMS")
    d = tempfile.mkdtemp(prefix="sun_test_tb05k_")
    try:
        cu.chup_one(client, cfg, yc, d, cu.Budget(5))
    except cu.ChupError as e:
        return str(e)
    finally:
        client.close()
        shutil.rmtree(d, ignore_errors=True)
    return ""


# ============================================================================ (1) ky tu dac biet + / = %
TOK = "Ab+Cd/Ef=Gh%20Ij+Kl/Mn=="
env = dict(BASE, EXTERNAL_API_TOKEN=TOK, EXTERNAL_API_FEATURE_CODE="FEATURE_X")
forms = {"thuong": TOK, "quote": quote(TOK), "quote_safe": quote(TOK, safe=""), "quote_plus": quote_plus(TOK),
         "json": json.dumps(TOK)[1:-1], "bearer_quote": quote("Bearer " + TOK), "bearer_plus": quote_plus("Bearer " + TOK),
         "bearer_safe": quote("Bearer " + TOK, safe="")}
for k, f in forms.items():
    msg = loi_http(env, "invalid token '%s' denied" % f)
    check("(1) token + / = %% dang %s -> khong lot (%s)" % (k, msg), not lot(msg, TOK) and not lot(msg, f)
          and "***" in msg)
# Moc 160 voi dang urlencode: moi vi tri cat
bad = [p for p in range(110, 175) if lot(loi_http(env, "x" * p + quote(TOK, safe="") + "y" * 40), quote(TOK, safe=""))]
check("(1) dang quote(safe='') vat moc 160 moi vi tri 110..174 -> khong lot (%s)" % bad[:5], bad == [])
bad = [p for p in range(110, 175) if lot(loi_http(env, "x" * p + "Bearer%20" + quote(TOK) + "y" * 40), quote(TOK))]
check("(1) 'Bearer%%20<quote>' vat moc 160 -> khong lot (%s)" % bad[:5], bad == [])
# Token lap lai nhieu dang trong mot than
msg = loi_http(env, " | ".join(forms.values()))
check("(1) moi dang cung luc -> khong lot (%s)" % msg, not any(lot(msg, f) for f in forms.values()))

# ============================================================================ (2) token long trong requestId
JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJzdW4ifQ.S1gn4tur3_xYz-123"
envj = dict(BASE, EXTERNAL_API_TOKEN=JWT)
long_msg = "m" * 300
for where in ("goc", "data", "error"):
    doc = {"message": long_msg}
    node = {"requestId": "rid-Bearer %s-end" % JWT}
    if where == "goc":
        doc.update(node)
    else:
        doc[where] = node
    msg = loi_http(envj, json.dumps(doc))
    check("(2) requestId o %s chua 'Bearer <jwt>' -> che, giu phan con lai (%s)" % (where, msg[-60:]),
          not lot(msg, JWT) and "requestId=rid-***-end" in msg)
# requestId chua token dang \\u (than che khong khop, giai ma roi che lai)
esc = "".join("\\u%04x" % ord(c) for c in JWT)
msg = loi_http(envj, '{"message":"%s","requestId":"%s"}' % (long_msg, esc))
check("(2) requestId la token dang \\uXXXX sau moc 160 -> requestId=*** (%s)" % msg[-40:],
      "requestId=***" in msg and not lot(msg, JWT))
# requestId rat dai co token nam vat moc 80: che truoc khi cat
for p in range(60, 85):
    msg = loi_http(envj, json.dumps({"message": long_msg, "requestId": "r" * p + JWT + "z" * 30}))
    if lot(msg, JWT):
        check("(2) requestId: token vat moc 80 o vi tri %d lot (%s)" % (p, msg[-90:]), False)
        break
else:
    check("(2) requestId: token vat moc 80 o moi vi tri 60..84 -> khong lot", True)
# requestId kieu la: so qua lon (Python >= 3.11 gioi han 4300 chu so), float, bool, list, rong, xuong dong
cases = {"so_lon": '{"requestId": %s}' % ("9" * 5000), "float": '{"requestId": 1.5}', "bool": '{"requestId": true}',
         "list": '{"requestId": ["a"]}', "rong": '{"requestId": "   "}', "null": '{"requestId": null}'}
for k, body in cases.items():
    try:
        msg = loi_http(envj, body)
        ok = msg.startswith("TMS ") and "requestId=" not in msg
    except Exception as e:  # noqa: BLE001 — traceback ngoai ChupError = hong
        ok, msg = False, "%s: %s" % (type(e).__name__, e)
    check("(2) requestId kieu %s -> ChupError, khong requestId= (%s)" % (k, msg[:80]), ok)
msg = loi_http(envj, json.dumps({"requestId": "a\nb\rc\tJ"}))
check("(2) requestId co xuong dong -> mot dong (%s)" % msg, "\n" not in msg and "\r" not in msg)
# JSON long sau (RecursionError) -> khong traceback
try:
    msg = loi_http(envj, '{"a":' * 200000 + "1" + "}" * 200000)
    ok = msg.startswith("TMS ")
except Exception as e:  # noqa: BLE001
    ok, msg = False, "%s" % type(e).__name__
check("(2) than JSON long 200000 tang -> ChupError binh thuong (%s)" % msg[:40], ok)
# Than JSON la mang / chuoi -> khong requestId, khong loi
for body in ('[{"requestId":"x"}]', '"requestId"', "null"):
    msg = loi_http(envj, body)
    check("(2) than %s -> khong requestId= (%s)" % (body, msg), msg.startswith("TMS ") and "requestId=" not in msg)

# ============================================================================ (3) than khong phai JSON
html = "<html><body><pre>Authorization: Bearer %s\nFeature: x</pre></body></html>" % JWT
msg = loi_http(envj, html, status=502, ctype="text/html")
check("(3) than HTML co 'Authorization: Bearer <jwt>' -> che, mot dong (%s)" % msg, not lot(msg, JWT) and "\n" not in msg)
msg = loi_http(envj, "x" * 158 + JWT, status=500)
check("(3) than text, token bat dau o 158 -> khong lot (%s)" % msg[-20:], not lot(msg, JWT))
# Than 200 khong phai JSON: thong bao khong kem than
cfg = cu.config(envj)
client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, text="oops " + JWT)))
d = tempfile.mkdtemp(prefix="sun_test_tb05k_")
try:
    cu.chup_one(client, cfg, next(y for y in ca.YEU_CAU_CHUP if y.folder == "TMS"), d, cu.Budget(5))
    msg = ""
except cu.ChupError as e:
    msg = str(e)
finally:
    client.close()
    shutil.rmtree(d, ignore_errors=True)
check("(3) HTTP 200 than khong phai JSON chua token -> ChupError khong kem token (%s)" % msg, msg and not lot(msg, JWT))

# ============================================================================ (4) Bearer cac dang
for label, tok_env, body in [
        ("env 'Bearer <jwt>', than tran", "Bearer " + JWT, "tok=" + JWT),
        ("env 'bearer <jwt>', than 'Bearer <jwt>'", "bearer " + JWT, "Authorization: Bearer " + JWT),
        ("env tran, than 'BEARER <jwt>'", JWT, "BEARER " + JWT),
        ("env tran, than 'Bearer  <jwt>' hai cach", JWT, "Bearer  " + JWT),
        ("env 'Bearer <jwt>', than quote_plus", "Bearer " + JWT, "auth=" + quote_plus("Bearer " + JWT)),
        ("env '  Bearer <jwt>  ' co cach dau cuoi", "  Bearer " + JWT + "  ", "Bearer " + JWT)]:
    msg = loi_http(dict(BASE, EXTERNAL_API_TOKEN=tok_env), body)
    check("(4) %s -> khong lot (%s)" % (label, msg), not lot(msg, JWT))
# Header gui di dung mot 'Bearer ', khong 'Bearer Bearer'
cfg = cu.config(dict(BASE, EXTERNAL_API_TOKEN="bearer " + JWT))
check("(4) env 'bearer <jwt>' -> Authorization khong lap Bearer (%s)" % cfg["headers"]["Authorization"][:16],
      cfg["headers"]["Authorization"].lower().count("bearer") == 1)
# Token co tab -> tu choi o config (khong den httpx, khong in gia tri)
try:
    cu.config(dict(BASE, EXTERNAL_API_TOKEN="Bearer\t" + JWT))
    msg = ""
except cu.ChupError as e:
    msg = str(e)
check("(4) token 'Bearer\\t<jwt>' -> thieu cau hinh, khong in token (%s)" % msg[:60], msg and not lot(msg, JWT))

# ============================================================================ (5) out() cua run(): KET QUA khong lot
root = tempfile.mkdtemp(prefix="sun_test_tb05k_run_")
try:
    lines = []
    body = json.dumps({"message": "bad token Bearer %s" % JWT + "q" * 200, "requestId": JWT})
    client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(401, text=body)))
    rc = cu.run(root, client=client, env=envj, out=lines.append, clock=lambda: "2030-01-01T00:00:00Z")
    client.close()
    allout = "\n".join(lines)
    check("(5) run() 401 -> ma 1, moi dong out() khong lot token (%s)" % [l for l in lines if lot(l, JWT)][:1],
          rc == cu.EXIT_PART and not lot(allout, JWT) and "requestId=***" in allout)
finally:
    shutil.rmtree(root, ignore_errors=True)

# ============================================================================ (6) feature ngan / ranh 6 ky tu
cfg = cu.config(dict(BASE, EXTERNAL_API_TOKEN=JWT, EXTERNAL_API_FEATURE_CODE="ABCDE"))
check("(6) feature 5 ky tu -> khong vao secrets", "ABCDE" not in cfg["secrets"])
cfg = cu.config(dict(BASE, EXTERNAL_API_TOKEN=JWT, EXTERNAL_API_FEATURE_CODE="ABCDEF"))
check("(6) feature dung 6 ky tu -> co trong secrets", "ABCDEF" in cfg["secrets"])
cfg = cu.config(dict(BASE, EXTERNAL_API_TOKEN="ab", EXTERNAL_API_FEATURE_CODE="ABCDEF"))
check("(6) token 2 ky tu van che (token luon che)", "ab" in cfg["secrets"])
msg = loi_http(dict(BASE, EXTERNAL_API_TOKEN=JWT, EXTERNAL_API_FEATURE_CODE="  ABCDE  "), "feature ABCDE sai")
check("(6) feature '  ABCDE  ' (5 sau strip) -> khong che (%s)" % msg, "ABCDE" in msg)

# ============================================================================ (7) han che da biet: %2f chu thuong, \\uXXXX
TOKS = "Ab/Cd+Ef=Gh12345"
envs = dict(BASE, EXTERNAL_API_TOKEN=TOKS)
low = quote(TOKS, safe="").replace("%2F", "%2f").replace("%2B", "%2b").replace("%3D", "%3d")
msg = loi_http(envs, "q=" + low)
if lot(msg, low):
    ghi_chu.append("HAN CHE: %%2f chu thuong lot nguyen (%s)" % msg[-40:])
uesc = "".join("\\u%04x" % ord(c) for c in JWT[:20]) + JWT[20:]
msg = loi_http(envj, '{"message":"token %s het han"}' % uesc)
if lot(msg, JWT[20:]):
    ghi_chu.append("HAN CHE: than JSON co token dang \\uXXXX (khong o requestId) lot phan khong escape trong body[:160]")
# Gson (htmlSafe mac dinh) doi '=' -> \\u003d: token base64 co '=' bi tach
g = TOKS.replace("=", "\\u003d")
msg = loi_http(envs, '{"message":"bad %s"}' % g)
if "Ab/Cd+Ef" in msg:
    ghi_chu.append("HAN CHE: '=' dang \\u003d (Gson htmlSafe) -> phan truoc/sau '=' lot (%s)" % msg[-40:])
# httpx tu sinh %-encode chu hoa (khong bao gio %2f) khi dung params=
u = str(httpx.Request("GET", "http://x/", params={"t": TOKS}).url)
check("(7) httpx urlencode chu HOA (%s)" % u, "%2F" in u or "/" in u.split("?", 1)[1])

# ============================================================================ (8) drive_fetch ranh gioi ngay VN 31/12 -> 01/01
real_hom_nay = gio_vn.hom_nay


class Cap(logging.Handler):
    def __init__(self):
        super().__init__()
        self.msgs = []

    def emit(self, rec):
        self.msgs.append(rec.getMessage())


def warns(name, utc):
    h = Cap()
    lg = logging.getLogger("drive_fetch")
    lg.addHandler(h)
    lv = lg.level
    lg.setLevel(logging.DEBUG)
    gio_vn.hom_nay = lambda now=None: real_hom_nay(utc if now is None else now)
    try:
        df._resolve_latest(None, "TMS", [("1" + "a" * 25, name, "SQL")])
    finally:
        gio_vn.hom_nay = real_hom_nay
        lg.removeHandler(h)
        lg.setLevel(lv)
    return [m for m in h.msgs if "cu hon 2 ngay" in m]


U = dt.timezone.utc
# 17:00 UTC 31/12/2030 = 00:00 VN 01/01/2031 -> han = 30/12; backup 29/12 cu hon
check("(8) 00:00 VN 01/01 (UTC 31/12 17:00), backup 29/12 -> canh bao",
      len(warns("TMS_backup_2030-12-29_0100.sql", dt.datetime(2030, 12, 31, 17, 0, tzinfo=U))) == 1)
check("(8) 23:59 VN 31/12 (UTC 16:59), backup 29/12 -> KHONG canh bao",
      not warns("TMS_backup_2030-12-29_0100.sql", dt.datetime(2030, 12, 31, 16, 59, tzinfo=U)))
check("(8) 00:00 VN 01/01, backup 30/12 (dung 2 ngay) -> KHONG canh bao",
      not warns("TMS_backup_2030-12-30_0100.sql", dt.datetime(2030, 12, 31, 17, 0, tzinfo=U)))
check("(8) 00:30 VN 01/03/2028 (nam nhuan), backup 27/02 -> canh bao",
      len(warns("TMS_backup_2028-02-27_0100.sql", dt.datetime(2028, 2, 29, 17, 30, tzinfo=U))) == 1)
check("(8) backup ngay tuong lai (VN 01/01, backup 05/01) -> khong canh bao, khong loi",
      not warns("TMS_backup_2031-01-05_0100.sql", dt.datetime(2030, 12, 31, 17, 0, tzinfo=U)))

# ============================================================================ (9) don_dep: dest thieu / file / symlink hong
tmp = tempfile.mkdtemp(prefix="sun_test_tb05k_dd_")
try:
    logd = os.path.join(tmp, "log")
    os.makedirs(logd)
    old = os.path.join(logd, "job_dem_2020-01-01.log")
    with open(old, "w") as f:
        f.write("x")
    os.utime(old, (0, 0))
    targets = {
        "thieu": os.path.join(tmp, "khong_co"),
        "file": os.path.join(tmp, "la_file"),
        "symlink_hong": os.path.join(tmp, "link_hong"),
        "symlink_vong": os.path.join(tmp, "link_vong"),
    }
    with open(targets["file"], "w") as f:
        f.write("khong phai thu muc")
    os.symlink(os.path.join(tmp, "dich_khong_co"), targets["symlink_hong"])
    os.symlink(targets["symlink_vong"], targets["symlink_vong"])
    for k, p in targets.items():
        lines = []
        try:
            r = dd.pick_backups(p, out=lines.append)
            ok = r == [] and any("CANH BAO" in l for l in lines)
        except Exception as e:  # noqa: BLE001
            ok, lines = False, ["%s: %s" % (type(e).__name__, e)]
        check("(9) pick_backups dest %s -> [] + CANH BAO (%s)" % (k, lines), ok)
        lines = []
        try:
            rc = dd.run(p, logd, today=dt.date(2030, 1, 10), dry=True, out=lines.append)
        except Exception as e:  # noqa: BLE001
            rc, lines = "%s: %s" % (type(e).__name__, e), lines
        check("(9) don_dep.run(--thu) dest %s -> ma 0, khong traceback (%s)" % (k, rc), rc == 0)
    # Khong tao gi o dest (khong mkdir dest thieu, khong ghi vao file / dich symlink)
    check("(9) dest thieu khong bi tao ra", not os.path.exists(targets["thieu"]))
    check("(9) dich symlink hong khong bi tao ra", not os.path.exists(os.path.join(tmp, "dich_khong_co")))
    with open(targets["file"]) as f:
        check("(9) dest la file: noi dung giu nguyen", f.read() == "khong phai thu muc")
    # symlink toi thu muc that: van di theo (khong CANH BAO)
    real = os.path.join(tmp, "that")
    os.makedirs(real)
    os.symlink(real, os.path.join(tmp, "link_tot"))
    lines = []
    r = dd.pick_backups(os.path.join(tmp, "link_tot"), out=lines.append)
    check("(9) dest symlink toi thu muc rong -> [] khong CANH BAO (%s)" % lines,
          r == [] and not any("CANH BAO" in l for l in lines))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

for g in ghi_chu:
    print(g)
print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
