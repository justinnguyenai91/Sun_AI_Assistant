# -*- coding: utf-8 -*-
"""B05a — chup_api: chup snapshot API MES cho check_api. KHONG goi MES that: httpx.MockTransport tra loi gia.

(1) Tinh: YEU_CAU_CHUP phu moi (nha may, duong dan, ky/thang) ma 23 cau cua check_api doi (chay tung cau tren mot
    snapshot gia ghi lai loi goi), va khong co yeu cau thua (luot MES that phai tiet kiem).
(2) Lat trang tuan tu 3 trang -> du, doi ten <ngay>/, check_api doc dung MOT lan chup (nhan dir:<ngay>), 23 cau chay
    het khong CantCheck; dinh dang recorder (ten file = bam cua mes_recorder._key).
(3) Trang 2 loi -> nha may do KHONG doi ten, thu muc tam '.<ngay>.*.tmp' con nguyen va check_api bo qua no; nha may
    kia van du.
(4) Vuot tran -> dung ngay, khong goi them luot nao, khong doi ten.
(5) Chay lai cung ngay -> <ngay>T<HHMM>; thieu cau hinh -> ma 2, 0 luot; token khong bao gio xuat hien trong output.

Thu muc mkdtemp (xoa qua dung bien do). Khong Docker, khong sun_dw, khong MES, khong Groq.
Chay: python tests/test_chup_api.py (tu thu muc Backend).
"""
import gzip
import io
import json
import logging
import os
import shutil
import sys
import tempfile
from datetime import datetime

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests", "eval"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx  # noqa: E402

from app.dw import chup_api as cu  # noqa: E402
from app.dw import check_api as ca  # noqa: E402

logging.basicConfig(level=logging.CRITICAL)
fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


TOKEN = "tok-BI-MAT-khong-duoc-in-123"
ENV = {"MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-tms.gia:9082", "DJVN": "http://mes-djvn.gia:9083"}),
       "MES_FACTORY_DEFAULT_PARAMS": json.dumps({"TMS": {"factoryPks": "FAC01-6"}, "DJVN": {"factoryPks": "DJVN1-13"}}),
       "EXTERNAL_API_PREFIX": "/api/rest/v1", "EXTERNAL_API_TOKEN": TOKEN, "EXTERNAL_API_FEATURE_CODE": "user.create"}
NOW = datetime(2026, 9, 26, 1, 30)


# ============================================================================ (1) tinh: YEU_CAU_CHUP phu 23 cau
class GhiLoiGoi:
    """Snapshot gia: ghi moi loi goi period/month cua cac cau, tra rong."""

    def __init__(self):
        self.calls, self.used, self.used_at, self.origin = [], [], [], {}

    def period(self, fac, path, frm, to):
        self.calls.append((fac, path, "period", frm, to))
        return []

    def month(self, fac, path, month):
        self.calls.append((fac, path, "month", month, None))
        return []

    def where(self, r):
        return "?"


def covers(yc, call) -> bool:
    fac, path, kind, a, b = call
    prm = dict(yc.params)
    if ca.FOLDERS[yc.folder] != fac or yc.path != path:
        return False
    if kind == "period":
        return "from" in prm and "to" in prm and prm["from"] <= a and prm["to"] >= b
    return prm.get("month") == a


real_reader = ca.reader_sql
try:
    ca.reader_sql = lambda sql: ["0|0|0|0"]
    g = GhiLoiGoi()
    for c in ca.CAU:
        c.run(g, c.period)
finally:
    ca.reader_sql = real_reader
check("23 cau goi snapshot (%d loi goi)" % len(g.calls), len(g.calls) >= 20)
miss = sorted({c for c in g.calls if not any(covers(y, c) for y in ca.YEU_CAU_CHUP)})
check("moi (nha may, duong dan, ky) cua 23 cau duoc YEU_CAU_CHUP phu: thieu %s" % miss, not miss)
spare = [y for y in ca.YEU_CAU_CHUP if not any(covers(y, c) for c in g.calls)]
check("khong co yeu cau thua (ton luot MES): %s" % spare, not spare)
# B09c2b2: K21 them DJVN 07 -> mot yeu cau ton kho DJVN thang 07, va K21 thuc su goi no
_k21_dj = ("DJVN1", ca.STOCK_PATHS["warehouse"][0], "month", ca.DJVN07.frm[:7], None)
check("K21 DJVN 07: YEU_CAU_CHUP co /stock-closing-report month=2026-07 cho DJVN va K21 goi no",
      ca.YeuCau("DJVN", "/stock-closing-report/search", (("month", "2026-07"),)) in ca.YEU_CAU_CHUP
      and _k21_dj in g.calls)
check("17 yeu cau hay it hon, TMS/DJVN (%d: TMS %d, DJVN %d)" % (
    len(ca.YEU_CAU_CHUP), sum(y.folder == "TMS" for y in ca.YEU_CAU_CHUP),
    sum(y.folder == "DJVN" for y in ca.YEU_CAU_CHUP)),
    len(ca.YEU_CAU_CHUP) <= 17 and {y.folder for y in ca.YEU_CAU_CHUP} == {"TMS", "DJVN"})
check("khong trung yeu cau", len({(y.folder, y.path, y.params) for y in ca.YEU_CAU_CHUP}) == len(ca.YEU_CAU_CHUP))
check("so yeu cau nam duoi tran", len(ca.YEU_CAU_CHUP) < cu.MAX_CALLS)
# Thang/ky la hang so cua check_api: doi ky cau thi YEU_CAU_CHUP doi theo (khong chep tay chuoi ngay)
check("ky TMS 07..08 lay tu hang so", ("from", ca.TMS07.frm) in ca.YEU_CAU_CHUP[1].params
      and ("to", ca.TMS08.to) in ca.YEU_CAU_CHUP[1].params)

# Ten file giong het mes_recorder._key (bo snapshot cu va moi dung chung mot ham bam)
try:
    import mes_recorder  # noqa: E402
    prm = [("factoryCode", "FAC01"), ("from", "2026-08-01"), ("page", "0"), ("_t", "1")]
    check("rec_key == mes_recorder._key", cu.rec_key("TMS", "/api/rest/v1/x", prm) ==
          mes_recorder._key("TMS", "/api/rest/v1/x", prm, "GET", b""))
except ImportError as e:
    check("import mes_recorder (%s)" % e, False)


# ============================================================================ MES gia
def mes_gia(pages=None, fail=None, total_shift=None):
    """Handler MockTransport. `pages[(folder, duong dan)]` = so trang (mac dinh: search-v2 -> 1 trang, khac -> list).
    `fail` = (folder, duong dan, trang) tra 500; `total_shift` = (folder, duong dan, trang) doi totalPages."""
    pages = pages or {}
    log = []

    def handler(req):
        folder = "TMS" if "mes-tms" in req.url.host else "DJVN"
        path = req.url.path[len("/api/rest/v1"):]
        q = dict(req.url.params.multi_items())
        page = int(q.get("page", "0"))
        log.append((folder, path, page, req.headers.get("authorization"), q))
        if fail == (folder, path, page):
            return httpx.Response(500, text="loi gia")
        fac = ca.FOLDERS[folder]
        n_pages = pages.get((folder, path))
        if n_pages is None and "search-v2" not in path:
            data = [{"pk": {"id": "%s-%s-%d" % (folder, path, i)}} for i in range(2)]
        else:
            n_pages = n_pages or 1
            tp = n_pages + 1 if total_shift == (folder, path, page) else n_pages
            data = {"content": [{"pk": {"id": "%s%s-%d-%d" % (fac, path, page, i)}} for i in range(2)],
                    "number": page, "totalPages": tp, "totalElements": 2 * n_pages}
        return httpx.Response(200, text=json.dumps({"statusCode": "success", "data": data}))
    return handler, log


def run_mock(root, handler, **kw):
    lines = []
    client = httpx.Client(transport=httpx.MockTransport(handler))
    try:
        rc = cu.run(root, client=client, env=kw.pop("env", ENV), now=kw.pop("now", NOW), out=lines.append, **kw)
    finally:
        client.close()
    return rc, lines


def listing(root, folder):
    d = os.path.join(root, folder)
    return sorted(os.listdir(d)) if os.path.isdir(d) else []


DEFECT = "/process-defect/search-v2"
N_REQ = len(ca.YEU_CAU_CHUP)

# ============================================================================ (2) du 3 trang
t = tempfile.mkdtemp(prefix="sun_test_chup_api_")
try:
    h, log = mes_gia(pages={("TMS", DEFECT): 3})
    rc, lines = run_mock(t, h)
    check("3 trang -> ma 0, KET QUA DU (%s, %s)" % (rc, lines[-1:]), rc == 0 and lines[-1].startswith("KET QUA: DU"))
    check("so luot = so yeu cau + 2 trang them (%d)" % len(log), len(log) == N_REQ + 2)
    pg = [p for f, pth, p, _, _ in log if (f, pth) == ("TMS", DEFECT)]
    check("lat trang tuan tu 0,1,2 (%s)" % pg, pg == [0, 1, 2])
    check("doi ten TMS/2026-09-26, DJVN/2026-09-26, khong con .tmp (%s, %s)" % (listing(t, "TMS"), listing(t, "DJVN")),
          listing(t, "TMS") == ["2026-09-26"] and listing(t, "DJVN") == ["2026-09-26"])
    check("header Bearer + feature code", all(a == "Bearer " + TOKEN for _, _, _, a, _ in log))
    q0 = log[0][4]
    check("tham so factoryCode/factoryPks/factoryPk thay {pks} (%s)" % q0,
          q0.get("factoryCode") == "FAC01" and q0.get("factoryPks") == "FAC01-6" and q0.get("factoryPk") == "FAC01-6"
          and q0.get("size") == "500")
    check("token khong xuat hien trong output", not [x for x in lines if TOKEN in x])
    files = listing(os.path.join(t, "TMS"), "2026-09-26")
    check("TMS: %d file = 12 yeu cau + 2 trang" % len(files), len(files) == 14)
    with gzip.open(os.path.join(t, "TMS", "2026-09-26", files[0]), "rt", encoding="utf-8") as f:
        rec = json.load(f)
    check("dinh dang recorder (status/body/path/method/params/recorded_at)",
          set(rec) == {"status", "body", "path", "method", "params", "recorded_at"} and rec["status"] == 200
          and rec["path"].startswith("/api/rest/v1/") and rec["recorded_at"].endswith("Z")
          and files[0] == cu.rec_key("TMS", rec["path"], rec["params"]) + ".json.gz")
    s = ca.Snapshots(t)
    caps = {k[-1] for k in s.groups}
    check("check_api: dung MOT lan chup dir:2026-09-26 (%s)" % caps, caps == {"dir:2026-09-26"})
    check("check_api: %d file" % s.files, s.files == N_REQ + 2)
    rows = ca.api_defect(s, "FAC01", "2026-08-01", "2026-08-31")
    check("check_api: nhom loi TMS du 3 trang, dung (khong CantCheck)", "2026-09-26" in s.used[-1])
    # 23 cau chay het tren snapshot vua chup (kho gia) -> khong cau nao KHONG KIEM DUOC
    try:
        ca.reader_sql = lambda sql: ["0|0|0|0"]
        bad = []
        for c in ca.CAU:
            try:
                c.run(s, c.period)
            except ca.CantCheck as e:
                bad.append("%s: %s" % (c.code, e))
    finally:
        ca.reader_sql = real_reader
    check("23 cau dung duoc snapshot vua chup: %s" % bad[:3], not bad)

    # (5) chay lai cung ngay -> <ngay>T<HHMM>, lan chup moi duoc chon
    h2, log2 = mes_gia()
    rc, lines = run_mock(t, h2, now=datetime(2026, 9, 26, 23, 5))
    check("chay lai cung ngay -> 2026-09-26T2305 (%s)" % listing(t, "TMS"),
          rc == 0 and listing(t, "TMS") == ["2026-09-26", "2026-09-26T2305"])
    s = ca.Snapshots(t)
    ca.api_defect(s, "FAC01", "2026-08-01", "2026-08-31")
    check("check_api chon lan chup moi hon (%s)" % s.used[-1:], "2026-09-26T2305" in s.used[-1])
finally:
    ca.reader_sql = real_reader
    shutil.rmtree(t, ignore_errors=True)

# ============================================================================ (3) trang 2 loi
for kind, kw in (("HTTP 500 trang 2", {"fail": ("TMS", DEFECT, 2)}),
                 ("totalPages doi o trang 2", {"total_shift": ("TMS", DEFECT, 2)})):
    t = tempfile.mkdtemp(prefix="sun_test_chup_api_")
    try:
        h, log = mes_gia(pages={("TMS", DEFECT): 3}, **kw)
        rc, lines = run_mock(t, h)
        tms = listing(t, "TMS")
        check("%s -> ma 1, KET QUA CO LOI (%s, %s)" % (kind, rc, lines[-1:]),
              rc == 1 and lines[-1].startswith("KET QUA: CO LOI"))
        check("%s -> TMS khong doi ten, chi con .2026-09-26.*.tmp (%s)" % (kind, tms),
              len(tms) == 1 and tms[0].startswith(".2026-09-26.") and tms[0].endswith(".tmp"))
        check("%s -> dung ngay sau trang hong (khong goi yeu cau TMS nao sau loi)" % kind,
              [x[:3] for x in log if x[0] == "TMS"][-1] == ("TMS", DEFECT, 2))
        check("%s -> DJVN van du, doi ten (%s)" % (kind, listing(t, "DJVN")), listing(t, "DJVN") == ["2026-09-26"])
        s = ca.Snapshots(t)
        check("%s -> check_api bo qua .tmp: chi doc DJVN (%d file)" % (kind, s.files),
              s.files == sum(y.folder == "DJVN" for y in ca.YEU_CAU_CHUP) == 5
              and not [k for k in s.groups if k[0] == "FAC01"])
    finally:
        shutil.rmtree(t, ignore_errors=True)

# Trang 2 loi khi da co lan chup du tu dem truoc -> check_api van dung dem truoc, khong ma 2
t = tempfile.mkdtemp(prefix="sun_test_chup_api_")
try:
    h, _ = mes_gia(pages={("TMS", DEFECT): 3})
    run_mock(t, h, now=datetime(2026, 9, 25, 1, 30))
    h, _ = mes_gia(pages={("TMS", DEFECT): 3}, fail=("TMS", DEFECT, 2))
    rc, _ = run_mock(t, h)
    s = ca.Snapshots(t)
    try:
        ca.api_defect(s, "FAC01", "2026-08-01", "2026-08-31")
        check("dem nay hong -> check_api dung dem 25/09 (%s)" % s.used[-1:], rc == 1 and "2026-09-25" in s.used[-1])
    except ca.CantCheck as e:
        check("dem nay hong khong duoc gay ma 2: %s" % e, False)
finally:
    shutil.rmtree(t, ignore_errors=True)

# ============================================================================ (4) vuot tran
t = tempfile.mkdtemp(prefix="sun_test_chup_api_")
try:
    h, log = mes_gia(pages={("TMS", DEFECT): 3})
    rc, lines = run_mock(t, h, max_calls=5)
    check("tran 5 -> dung dung 5 luot (%d)" % len(log), len(log) == 5)
    check("tran 5 -> ma 1, KET QUA ghi vuot tran (%s)" % lines[-1:], rc == 1 and "vuot tran 5" in lines[-1])
    check("tran 5 -> khong goi DJVN, khong doi ten", not [x for x in log if x[0] == "DJVN"]
          and not [x for x in listing(t, "TMS") if not x.startswith(".")] and listing(t, "DJVN") == [])
    # Trang phinh vo han (totalPages 1000) van bi tran cung chan
    h, log = mes_gia(pages={("TMS", DEFECT): 1000})
    rc, lines = run_mock(t, h, max_calls=999)
    check("totalPages 1000, --tran 999 -> van chi %d luot (tran cung)" % cu.MAX_CALLS,
          len(log) == cu.MAX_CALLS and rc == 1)
finally:
    shutil.rmtree(t, ignore_errors=True)

# ============================================================================ (5) cau hinh
t = tempfile.mkdtemp(prefix="sun_test_chup_api_")
try:
    for name, env in (("thieu token", {k: v for k, v in ENV.items() if k != "EXTERNAL_API_TOKEN"}),
                      ("thieu URL DJVN", dict(ENV, MES_FACTORY_BASE_URLS=json.dumps({"TMS": "http://mes-tms.gia"}))),
                      ("URL JSON hong", dict(ENV, MES_FACTORY_BASE_URLS="{khong phai json"))):
        h, log = mes_gia()
        rc, lines = run_mock(t, h, env=env)
        check("%s -> ma 2, 0 luot, khong tao thu muc (%s, %s)" % (name, rc, lines[-1:]),
              rc == 2 and not log and lines[-1].startswith("KET QUA: KHONG CHUP") and not os.listdir(t))
        check("%s -> khong in token" % name, not [x for x in lines if TOKEN in x])
    # Khoa TMS/DJVN (kieu .env.docker 113) + dau nhay bao quanh JSON + token co san 'Bearer '
    cfg = cu.config({"MES_FACTORY_BASE_URLS": "'%s'" % json.dumps({"TMS": "http://a:1/", "DJVN": "http://b:2"}),
                     "MES_API_TOKEN": "Bearer xyz"})
    check("khoa TMS/DJVN, nhay bao, Bearer co san, prefix mac dinh (%s)" % {k: cfg[k] for k in ("prefix",)},
          cfg["facs"]["TMS"]["base"] == "http://a:1" and cfg["facs"]["DJVN"]["pks"] == "DJVN1-13"
          and cfg["headers"]["Authorization"] == "Bearer xyz" and cfg["prefix"] == "/api/rest/v1")
    # B05f: chi khoa PRODUCTION. Tren 113 FAC01/DJVN1 (= _CLOUD/_TEST) la MES TEST, TMS/DJVN = FAC01_PROD/DJVN1_PROD
    test_keys = {"FAC01": "http://test-tms:9082", "DJVN1": "http://test-djvn:9083", "FAC01_CLOUD": "http://c1",
                 "DJVN1_CLOUD": "http://c2", "FAC01_TEST": "http://t1", "DJVN1_TEST": "http://t2"}
    cfg = cu.config(dict(ENV, MES_FACTORY_BASE_URLS=json.dumps(dict(test_keys, TMS="http://tunnel:19083",
                                                                    DJVN="http://tunnel:19084"))))
    check("co ca FAC01 va TMS -> dung TMS (production)", cfg["facs"]["TMS"]["base"] == "http://tunnel:19083"
          and cfg["facs"]["DJVN"]["base"] == "http://tunnel:19084")
    h, log = mes_gia()
    rc, lines = run_mock(t, h, env=dict(ENV, MES_FACTORY_BASE_URLS=json.dumps(test_keys)))
    check("chi co FAC01/DJVN1/_CLOUD/_TEST -> ma 2, 0 luot, khong tao thu muc (%s, %s)" % (rc, lines[-1:]),
          rc == 2 and not log and "URL production TMS" in lines[-1] and "URL production DJVN" in lines[-1]
          and not os.listdir(t))
    cfg = cu.config(dict(ENV, MES_FACTORY_BASE_URLS=json.dumps(dict(test_keys, FAC01_PROD="http://p1:19083",
                                                                    DJVN1_PROD="http://p2:19084"))))
    check("co FAC01_PROD/DJVN1_PROD -> dung chung", cfg["facs"]["TMS"]["base"] == "http://p1:19083"
          and cfg["facs"]["DJVN"]["base"] == "http://p2:19084")
    cfg = cu.config(dict(ENV, MES_FACTORY_BASE_URLS=json.dumps({"TMS": "http://a", "FAC01_PROD": "http://b",
                                                                "DJVN": "http://c"})))
    check("TMS truoc FAC01_PROD", cfg["facs"]["TMS"]["base"] == "http://a")
    # Bien roi: chi _TMS/_DJVN hoac _<ma>_PROD; _FAC01/_DJVN1 = routing key MES TEST cua mes_api_adapter
    cfg = cu.config({"MES_FACTORY_BASE_URLS": json.dumps({"FAC01": "http://test", "DJVN": "http://c"}),
                     "MES_FACTORY_BASE_URL_FAC01": "http://test2", "MES_FACTORY_BASE_URL_TMS": "http://rieng:1",
                     "EXTERNAL_API_TOKEN": "x"})
    check("bien roi MES_FACTORY_BASE_URL_TMS dung, khong dung _FAC01 / khoa FAC01",
          cfg["facs"]["TMS"]["base"] == "http://rieng:1")
    cfg = cu.config({"MES_FACTORY_BASE_URLS": json.dumps({"DJVN": "http://c"}),
                     "MES_FACTORY_BASE_URL_FAC01_PROD": "http://rieng:2", "EXTERNAL_API_TOKEN": "x"})
    check("bien roi MES_FACTORY_BASE_URL_FAC01_PROD dung", cfg["facs"]["TMS"]["base"] == "http://rieng:2")
    try:
        cu.config({"MES_FACTORY_BASE_URLS": json.dumps({"DJVN": "http://c"}),
                   "MES_FACTORY_BASE_URL_FAC01": "http://test2", "EXTERNAL_API_TOKEN": "x"})
        chi_fac01 = False
    except cu.ChupError as e:
        chi_fac01 = "URL production TMS" in str(e)
    check("chi bien MES_FACTORY_BASE_URL_FAC01 -> thieu cau hinh", chi_fac01)
    # factoryPks cung thu tu: tham so khoa TEST khong lan vao
    urls = json.dumps({"TMS": "http://a", "DJVN": "http://c"})
    cfg = cu.config(dict(ENV, MES_FACTORY_BASE_URLS=urls, MES_FACTORY_DEFAULT_PARAMS=json.dumps(
        {"FAC01": {"factoryPks": "TEST-1"}, "DJVN1": {"factoryPks": "TEST-2"}, "TMS": {"factoryPks": "P-TMS"},
         "DJVN1_PROD": {"factoryPks": "P-DJ"}})))
    check("factoryPks: TMS roi DJVN1_PROD, bo FAC01/DJVN1", cfg["facs"]["TMS"]["pks"] == "P-TMS"
          and cfg["facs"]["DJVN"]["pks"] == "P-DJ")
    cfg = cu.config(dict(ENV, MES_FACTORY_BASE_URLS=urls, MES_FACTORY_DEFAULT_PARAMS=json.dumps(
        {"FAC01": {"factoryPks": "TEST-1"}, "DJVN1": {"factoryPks": "TEST-2"}})))
    check("factoryPks: chi khoa TEST -> mac dinh FAC01-6 / DJVN1-13", cfg["facs"]["TMS"]["pks"] == "FAC01-6"
          and cfg["facs"]["DJVN"]["pks"] == "DJVN1-13")
finally:
    shutil.rmtree(t, ignore_errors=True)

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
