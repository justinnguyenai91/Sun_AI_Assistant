# -*- coding: utf-8 -*-
"""B93c (BAI 46) — MES tra 200 nhung than khong doc duoc (HTML proxy / JSON cut / rong) + che log MES.

A. Don vi: mes_gateway.doc_json / loi_khong_doc_duoc / log_an_toan; CachedResponse.json dung doc_json.
B. /analyze that qua _b93c_hanh_vi.py (MES gia o tang httpx, gateway + cache + adapter chay that, 0 Groq / MES / DB):
   san luong / OEE / dung may / loi x vi/en/ko x (html, cut, rong) -> HTTP 200, error mes_du_lieu_hong, cau "khong doc
   duoc" (khong so, khong "chua co du lieu", khong "loi 200"), luu tin assistant; MES 500 van cau B93 "loi 500";
   MES 200 JSON rong van "chua co du lieu"; than hong KHONG vao cache (cau sau MES lai goi lai MES).
C. Log: than / URL / tham so MES khong lot token (proxy lap lai token + query) o moi muc log, ke ca DEBUG.
D. Tai hien tren 15fb58b (git archive vao mkdtemp): OEE / dung may -> HTTP 500; san luong / loi -> "chua co du lieu";
   token lot vao log.
E. Dot bien (ban sao Backend trong mkdtemp): moi dot bien phai lam bo nay do.
Chay:  python tests/test_b93c.py   (tu thu muc Backend).
"""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
CAY = os.environ.get("B93C_CAY") or BACKEND
DOT_BIEN_CON = bool(os.environ.get("B93C_CAY"))
sys.path.insert(0, CAY)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
PY = sys.executable
GOC = "15fb58b"
PROBE = os.path.join(BACKEND, "tests", "_b93c_hanh_vi.py")
TOK, SVC = "TOK-USER-b93c-nguoi-hoi-bi-mat", "TOK-SVC-b93c-dich-vu-bi-mat"

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:400])


# ================================================================ A. don vi
import httpx  # noqa: E402

from app.adapters import mes_gateway as mg  # noqa: E402

for than in ("<html>x</html>", '{"data": [1', "", "   "):
    for r in (mg.CachedResponse(200, than, url="http://a.invalid/api/x?token=" + TOK),
              httpx.Response(200, text=than)):
        try:
            if isinstance(r, mg.CachedResponse):
                r.json()
            else:
                mg.doc_json(r, "http://a.invalid/api/x?token=" + TOK)
            check("A %r: phai nem MesKhongDocDuoc" % than, False, type(r).__name__)
        except mg.MesKhongDocDuoc as e:
            check("A %r: la HTTPStatusError (di duong B93)" % than, isinstance(e, httpx.HTTPStatusError))
            check("A %r: URL loi bo query" % than, str(e.request.url) == "http://a.invalid/api/x", str(e.request.url))
            check("A %r: thong diep khong token" % than, TOK not in str(e), str(e))
        except Exception as e:  # noqa: BLE001
            check("A %r: nem loi tho" % than, False, type(e).__name__)
check("A JSON hop le doc binh thuong", mg.CachedResponse(200, '{"data": []}').json() == {"data": []})
check("A JSON list doc binh thuong", mg.doc_json(httpx.Response(200, text="[1, 2]")) == [1, 2])
s = mg.log_an_toan("http://a.invalid/api/x?token=%s&from=1#f" % TOK, "<html>%s</html>" % SVC,
                   {"token": TOK, "from": "2026-09-01"})
check("A log_an_toan: khong token / than", TOK not in s and SVC not in s and "<html>" not in s, s)
check("A log_an_toan: giu path, do dai than, ten khoa", s == "url=http://a.invalid/api/x | than=%d ky tu | "
      "tham_so=['from', 'token']" % len("<html>%s</html>" % SVC), s)
check("A log_an_toan: chi url", mg.log_an_toan("http://a.invalid/p?x=1") == "url=http://a.invalid/p")


# ================================================================ B/C. /analyze
def probe(cay):
    r = subprocess.run([PY, PROBE, cay], cwd=cay, capture_output=True, text=True, timeout=900)
    m = re.search(r"^KQ=(.*)$", r.stdout, re.M)
    if not m:
        print("PROBE HONG", r.returncode, r.stdout[-600:], r.stderr[-1500:])
        return None
    return json.loads(m.group(1))


CAU_HONG = {"vi": "MES đã trả lời nhưng dữ liệu", "en": "The MES responded but the", "ko": "MES가 응답했지만"}
KHONG_DL = ("Chưa có dữ liệu", "No production data", "No OEE data", "Không có", "No defects", "No downtime",
            "데이터가 아직 없습니다", "기록이 없습니다")  # BAI56: ko day du (truoc: ko ra cau tieng Anh)
kq = probe(CAY)
check("B probe chay duoc", kq is not None)
if kq:
    K = kq["kq"]
    for ten, v in sorted(K.items()):
        if ten.startswith("cache_"):
            continue
        loai, loc, kieu = ten.split("_")
        t = v["chat_text"]
        if kieu in ("html", "cut", "rong"):
            check("B %s: HTTP 200" % ten, v["http"] == 200, v["http"])
            check("B %s: error mes_du_lieu_hong" % ten, v["error"] == "mes_du_lieu_hong", v["error"])
            check("B %s: cau khong doc duoc" % ten, t.startswith(CAU_HONG[loc]), t)
            check("B %s: khong so / khong 'loi 200' / khong 'chua co du lieu'" % ten,
                  not re.search(r"\d", t) and not any(x in t for x in KHONG_DL), t)
            check("B %s: luu tin assistant = cau tra loi" % ten, v["luu"] == [t], v["luu"])
        elif kieu == "h500":
            check("B %s: MES 500 van cau B93 co ma" % ten, v["error"] == "mes_http_error" and "500" in t, (v["error"], t))
        else:
            check("B %s: MES 200 JSON rong van 'chua co du lieu'" % ten,
                  v["http"] == 200 and v["error"] is None and any(x in t for x in KHONG_DL), t[:160])
        check("B %s: co goi MES" % ten, v["goi"] >= 1, v["goi"])
    for loai in ("sl", "oee", "dung", "loi"):
        v = K.get("cache_" + loai) or {}
        check("B cache_%s: lan 1 hong, lan 2 MES lai goi MES lai (than hong khong cache)" % loai,
              v.get("lan1", {}).get("error") == "mes_du_lieu_hong" and v.get("goi2", 0) >= v.get("goi1", 1)
              and v.get("lan2", {}).get("error") is None, {k: v.get(k) for k in ("goi1", "goi2")})
    L = kq["log"]
    check("C log co noi dung (muc DEBUG da bat)", "MES" in L and len(L) > 1000, len(L))
    check("C log khong token nguoi hoi", TOK not in L, [x[:200] for x in L.splitlines() if TOK in x][:3])
    check("C log khong token dich vu", SVC not in L, [x[:200] for x in L.splitlines() if SVC in x][:3])
    check("C log khong than HTML", "502 Bad Gateway" not in L, [x[:200] for x in L.splitlines() if "Bad Gateway" in x][:3])
    check("C body tra client khong token", not any(TOK in v.get("raw", "") or SVC in v.get("raw", "")
                                                  for v in K.values() if "raw" in v))

# ================================================================ D. tai hien tren 15fb58b
if not DOT_BIEN_CON:
    tmp = tempfile.mkdtemp(prefix="sun_b93c_goc_")
    try:
        cay_goc = os.path.join(tmp, "Backend")
        os.mkdir(cay_goc)
        ar = subprocess.run("git -C %s archive %s:Backend | tar -x -C %s" % (os.path.dirname(BACKEND), GOC, cay_goc),
                            shell=True, capture_output=True, text=True)
        check("D git archive %s" % GOC, ar.returncode == 0 and os.path.isdir(os.path.join(cay_goc, "app")), ar.stderr)
        g = probe(cay_goc)
        check("D probe chay duoc tren %s" % GOC, g is not None)
        if g:
            G = g["kq"]
            for loc in ("vi", "en", "ko"):
                for loai in ("oee", "dung"):
                    check("D %s %s_%s_html -> HTTP 500 (tai hien)" % (GOC, loai, loc), G["%s_%s_html" % (loai, loc)]["http"] == 500,
                          G["%s_%s_html" % (loai, loc)]["http"])
                for loai in ("sl", "loi"):
                    t = G["%s_%s_html" % (loai, loc)]["chat_text"]
                    check("D %s %s_%s_html -> 'chua co du lieu' (tai hien)" % (GOC, loai, loc),
                          any(x in t for x in KHONG_DL), t[:160])
            check("D %s: token lot vao log (tai hien)" % GOC, TOK in g["log"] or SVC in g["log"])
            check("D %s: cache giu than HTML (tai hien)" % GOC, G["cache_sl"]["goi2"] == 0, G["cache_sl"]["goi2"])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

# ================================================================ E. dot bien
if not DOT_BIEN_CON:
    GW, AD, APP = "app/adapters/mes_gateway.py", "app/adapters/mes_api_adapter.py", "app/app.py"
    DOT_BIEN = {
        "doc_json nuot thanh []": (GW, "        raise loi_khong_doc_duoc(url or getattr(resp, \"url\", None), method,\n"
                                       "                                 getattr(resp, \"status_code\", 200)) from None",
                                   "        return []"),
        "doc_json nem tho": (GW, "        raise loi_khong_doc_duoc(url or getattr(resp, \"url\", None), method,\n"
                                 "                                 getattr(resp, \"status_code\", 200)) from None",
                             "        raise"),
        # BAI 55 (co chu y): bo khoi try/except Exception -> []; trang 1 doc qua r.json() (doc_json) va NOI
        # MesKhongDocDuoc. Dot bien tuong duong: boc lai cho doc trang 1 va nuot loi thanh [].
        "adapter nuot loi trang 1": (AD, "            data = r.json()\n",
                                     "            try:\n                data = r.json()\n"
                                     "            except mes_gateway.MesKhongDocDuoc:\n                data = []\n"),
        "CachedResponse.json khong qua doc_json": (GW, "        return doc_json(self, self.url)", "        return json.loads(self.text)"),
        "log URL co query": (GW, '        phan.append("url=%s" % _bo_query(url))', '        phan.append("url=%s" % url)'),
        "bo query sai o mot cho dung chung": (GW, '    return str(url).split("?", 1)[0].split("#", 1)[0]', "    return str(url)"),
        "log nguyen than": (GW, '        phan.append("than=%d ky tu" % len(body if isinstance(body, (str, bytes)) else str(body)))',
                            '        phan.append("than=%s" % body)'),
        "cache than hong": (GW, "if use_cache and r.status_code == 200 and _la_json(r.text):",
                            "if use_cache and r.status_code == 200:"),
        "cau tra loi khong phan biet": (APP, "            _hong = isinstance(e, mes_gateway.MesKhongDocDuoc)",
                                        "            _hong = False"),
    }
    for ten, (f, a, b) in DOT_BIEN.items():
        d = tempfile.mkdtemp(prefix="sun_b93c_db_")
        try:
            shutil.copytree(BACKEND, d, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("docs", "__pycache__", ".env*"))
            p = os.path.join(d, f)
            src = open(p, encoding="utf-8").read()
            if src.count(a) != 1:
                check("E dot bien %s: chuoi goc co dung 1 lan" % ten, False, src.count(a))
                continue
            open(p, "w", encoding="utf-8").write(src.replace(a, b))
            r = subprocess.run([PY, os.path.join(d, "tests", "test_b93c.py")], cwd=d, env=dict(os.environ, B93C_CAY=d),
                               capture_output=True, text=True, timeout=900)
            check("E dot bien %s -> test do" % ten, r.returncode != 0 and "SAI " in r.stdout,
                  (r.returncode, r.stdout[-300:], r.stderr[-300:]))
        finally:
            shutil.rmtree(d, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
