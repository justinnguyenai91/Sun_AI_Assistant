"""BAI 54 v7 TESTER (vong 2): khop host MES cua chot mang + kenh ngoai httpx + client gia. Khong dang ky run_all.
Cong lai cac ca do cua reviewer (b54v7_probe.py H2/H3/H4/H6/H7/C1/F5-M4) thanh test lap lai, CHI may chu loopback 127.0.0.1.
Them BAT BIEN cap lop (muc I): tap host ma chot nhan ra la MES == tap host ma ApiDataAdapter THUC SU goi, voi MOI dang cau hinh
env (itertools.product: khoa BASE_URLS / ROUTES / BASE_URL_<MA> / EXTERNAL_API_BASE_URL, boc nhay don/kep/khong, hoa/thuong,
cham cuoi, co/khong cong). Mot bo tach URL thu hai (nguyen nhan H2/H3) vi pham bat bien o day du lech o dau.
Chay: cd Backend && ../.venv/bin/python tests/test_bai54_v7_host_tester.py   (BAI54V7H_CAY=<Backend> doi cay)"""
import itertools
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
CAY = os.environ.get("BAI54V7H_CAY") or os.path.abspath(os.path.join(HERE, ".."))
sys.dont_write_bytecode = True
sys.path.insert(0, CAY)
os.chdir(CAY)
for k in list(os.environ):
    if k.startswith(("MES_", "EXTERNAL_API", "OEE_API")):
        del os.environ[k]
os.environ.update({"REDIS_ENABLED": "false", "DATABASE_ENABLED": "false", "API_KEYS": "k"})

fails = 0
total = 0


def check(name, cond, info=None):
    global fails, total
    total += 1
    if cond:
        print("ok  ", name)
    else:
        fails += 1
        print("SAI ", name, "" if info is None else "| %s" % (str(info)[:300],))


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")
    log_message = lambda *a: None  # noqa: E731


def srv():
    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s.server_address[1]


P1, P2 = srv(), srv()
import httpx  # noqa: E402
from app.adapters import auth_plan as ap  # noqa: E402

SVC = "DICHVU-svc-token-1234567890"
A = "NGUOIA-token-1234567890"
B = "NGUOIB-token-1234567890"
os.environ["EXTERNAL_API_TOKEN"] = SVC
ap.khoa_dich_vu()  # nhu lifespan cua tien trinh phuc vu


def cfg(**kw):
    for k in list(os.environ):
        if k.startswith(("MES_", "OEE_API", "EXTERNAL_API_BASE", "EXTERNAL_API_PREFIX")):
            del os.environ[k]
    os.environ["EXTERNAL_API_TOKEN"] = SVC
    os.environ.update(kw)


def go(url, hdr=None, ctx=A):
    h = {"Authorization": "Bearer " + hdr} if hdr else {}
    try:
        with ap.nguoi_hoi({"mesToken": ctx}) if ctx else __import__("contextlib").nullcontext():
            httpx.get(url, headers=h, timeout=3)
        return "PASS"
    except ap.LOI_KHAI_BAO as e:
        return "BLOCKED(%s)" % type(e).__name__
    except Exception as e:  # noqa: BLE001
        return "ERR(%s)" % type(e).__name__


def j(d):
    return json.dumps(d)


# ------------------------------------------------------------- H: khop host (token user B toi host MES: phai bi nhan ra)
cfg(MES_FACTORY_BASE_URLS=j({"TMS": "http://127.0.0.1:%d" % P1}))
check("H1 JSON dung, 127.0.0.1 -> nhan ra MES", go("http://127.0.0.1:%d/x" % P1, B).startswith("BLOCKED"))
cfg(MES_FACTORY_BASE_URLS='"' + j({"TMS": "http://127.0.0.1:%d" % P1}) + '"')  # .env: nhay ngoai, JSON nguyen ben trong
r = go("http://127.0.0.1:%d/x" % P1, B)
check("H2 MES_FACTORY_BASE_URLS boc nhay (adapter ho tro .env) -> nhan ra MES", r.startswith("BLOCKED"), r)
cfg(MES_FACTORY_ROUTES=j({"TMS": "http://127.0.0.1:%d" % P1}))
r = go("http://127.0.0.1:%d/x" % P1, B)
check("H3 chi MES_FACTORY_ROUTES (adapter doc) -> nhan ra MES", r.startswith("BLOCKED"), r)
cfg(MES_FACTORY_BASE_URLS=j({"TMS": "http://localhost:%d" % P1}))
r = go("http://localhost.:%d/x" % P1, B)
check("H4 cau hinh 'localhost', goi 'localhost.' (cham cuoi) -> nhan ra MES", r.startswith("BLOCKED"), r)
check("H4b cau hinh 'localhost', goi 'LOCALHOST' -> nhan ra MES", go("http://LOCALHOST:%d/x" % P1, B).startswith("BLOCKED"))
cfg(MES_FACTORY_BASE_URLS=j({"TMS": "http://LOCALHOST.:%d" % P1}))
r = go("http://localhost:%d/x" % P1, B)
check("H6 cau hinh 'LOCALHOST.' goi 'localhost' -> nhan ra MES", r.startswith("BLOCKED"), r)
cfg(MES_FACTORY_BASE_URLS=j({"TMS": "http://127.0.0.1:%d" % P1}))
r = go("http://127.0.0.1:%d/x" % P2, "gsk_groqgia123456789")
check("H7 dich vu KHAC cong cung host, token khong phai MES/user -> khong chan oan (PASS)", r == "PASS", r)

# ------------------------------------------------------------- C: kenh ngoai httpx
import requests  # noqa: E402

cfg(MES_FACTORY_BASE_URLS=j({"TMS": "http://127.0.0.1:%d" % P1}))
try:
    with ap.nguoi_hoi({"mesToken": A}):
        requests.get("http://127.0.0.1:%d/x" % P1, headers={"Authorization": "Bearer " + SVC}, timeout=3)
    c1 = "PASS"
except ap.LOI_KHAI_BAO:
    c1 = "BLOCKED"
except Exception as e:  # noqa: BLE001
    c1 = "ERR(%s)" % type(e).__name__
check("C1 requests.get toi host MES bang TOKEN DICH VU trong yeu cau -> bi chan", c1 == "BLOCKED", c1)
try:
    with ap.nguoi_hoi({"mesToken": A}):
        requests.get("http://127.0.0.1:%d/x" % P1, headers={"Authorization": "Bearer " + B}, timeout=3)
    c1b = "PASS"
except ap.LOI_KHAI_BAO:
    c1b = "BLOCKED"
except Exception as e:  # noqa: BLE001
    c1b = "ERR(%s)" % type(e).__name__
check("C1b requests.get toi host MES bang token nguoi KHAC (B) -> bi chan", c1b == "BLOCKED", c1b)

# ------------------------------------------------------------- F: client gia (M4) — job nhan client gia khong bi chan oan
from app.dw import chup_api  # noqa: E402

try:
    ap.chi_ngoai_tien_trinh_phuc_vu("chup_api")
    f5 = "MO"
except ap.LOI_KHAI_BAO:
    f5 = "BLOCKED"
check("F5 chi_ngoai_tien_trinh_phuc_vu (tien trinh da khoa) van chan KHI KHONG co client gia (gia tri hien tai)", f5 == "BLOCKED", f5)


class Gia:
    def get(self, *a, **k):
        raise RuntimeError("client gia")

    def close(self):
        pass


try:
    chup_api.run(tempdir := __import__("tempfile").mkdtemp(prefix="sun_b54v7h_"), client=Gia(), env={
        "MES_FACTORY_BASE_URLS": j({"TMS": "http://127.0.0.1:%d" % P1, "DJVN": "http://127.0.0.1:%d" % P2}),
        "EXTERNAL_API_TOKEN": SVC})
    f6 = "CHAY"
    if f6 == "CHAY":
        f6 = "CHAY(xong)"
except ap.LOI_KHAI_BAO as e:
    f6 = "BLOCKED(%s)" % type(e).__name__
except Exception as e:  # noqa: BLE001
    f6 = "CHAY(%s)" % type(e).__name__
finally:
    __import__("shutil").rmtree(tempdir, ignore_errors=True)
check("F6 chup_api.run(client=gia) trong tien trinh da khoa: khong bi chan oan (chi chan khi client is None)",
      f6.startswith("CHAY"), f6)

# ------------------------------------------------------------- I: bat bien cap lop — tap host chot nhan ra == tap host adapter goi
from app.adapters.mes_api_adapter import ApiDataAdapter  # noqa: E402
from urllib.parse import urlsplit  # noqa: E402


def host_adapter():
    """Moi host ma ApiDataAdapter THUC SU goi theo env hien tai (chuan: ha chu, bo cham cuoi)."""
    a = ApiDataAdapter()
    us = [a.base_url] + list(a._factory_base_urls.values())
    hs = set()
    for u in us:
        h = urlsplit(str(u)).hostname
        if h:
            hs.add(h.lower().rstrip("."))
    return hs


def chot_nhan(host_goi):
    """Chot co nhan ra host_goi la MES khong (header = token nguoi KHAC; BLOCKED = nhan ra)."""
    try:
        with ap.nguoi_hoi({"mesToken": A}):
            ap.kiem_luot_mang(host_goi, {"Authorization": "Bearer " + B})
        return False
    except ap.LOI_KHAI_BAO:
        return True


def to_hop(url, cach_boc):
    s = j({"TMS": url})
    if cach_boc == "kep":
        return '"' + s + '"'
    if cach_boc == "don":
        return "'" + s + "'"
    return s


bad = []
n = 0
HOSTS = ["mes-a.example", "10.1.2.3"]
for khoa, boc, hoa, cham, cong, host in itertools.product(
        ["BASE_URLS", "ROUTES", "BASE_URL_TMS", "EXTERNAL_API_BASE_URL"], ["khong", "kep", "don"], [False, True],
        [False, True], [False, True], HOSTS):
    if khoa in ("BASE_URL_TMS", "EXTERNAL_API_BASE_URL") and boc != "khong":
        continue  # hai khoa nay khong phai JSON: nay khong co "boc"
    hh = (host.upper() if hoa else host) + ("." if cham else "")
    url = "http://%s%s" % (hh, ":8080" if cong else "")
    if khoa == "BASE_URLS":
        cfg(MES_FACTORY_BASE_URLS=to_hop(url, boc))
    elif khoa == "ROUTES":
        cfg(MES_FACTORY_ROUTES=to_hop(url, boc))
    elif khoa == "BASE_URL_TMS":
        cfg(MES_FACTORY_BASE_URL_TMS=url)
    else:
        cfg(EXTERNAL_API_BASE_URL=url)
    try:
        goi = host_adapter()
    except Exception as e:  # noqa: BLE001
        bad.append(("adapter loi", khoa, boc, url, type(e).__name__))
        continue
    n += 1
    # host that su co trong cau hinh phai nam trong tap adapter goi (neu khong, ca ca nay vo nghia)
    if host.lower() not in goi:
        # adapter khong ra host nay: bo qua (khong phai loi chot), nhung ghi de khong am tham
        bad.append(("adapter KHONG ra host cua khoa nay (kiem tra ca)", khoa, boc, url, sorted(goi)))
        continue
    # kiem MOI cach viet cua host ma kenh ben ngoai co the dung de toi cung dich do
    for biendang in {host, host.upper(), host + ".", host.upper() + "."}:
        if not chot_nhan(biendang):
            bad.append(("chot KHONG nhan ra", khoa, boc, url, biendang))
cfg()
check("I1 bat bien cap lop: %d cau hinh x 4 cach viet host — host adapter goi deu duoc chot nhan ra" % n, not bad, bad[:4])
dem = {}
for x in bad:
    dem[(x[0], x[1], x[2])] = dem.get((x[0], x[1], x[2]), 0) + 1
if bad:
    print("   (nhom loi: %s)" % sorted(dem.items())[:8])
    print("   vd:", bad[0])

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
