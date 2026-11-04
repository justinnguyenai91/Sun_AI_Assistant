# -*- coding: utf-8 -*-
"""B05h — kiem thu doc lap: co pha GET /admin/api/job-status + bang #jobBanner + compose.

Chi thu muc mkdtemp (xoa bang bien do). Khong Docker, khong MES, khong Groq. Chay tu thu muc Backend.
"""
import datetime as dt
import inspect
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import yaml  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import admin_api  # noqa: E402
from app.dw import job_dem as jd  # noqa: E402

fails = 0
n = 0


def check(name, cond, extra=""):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name, extra)


KEY = "khoa-tester-b05h"
app = FastAPI()
app.include_router(admin_api.router)
client = TestClient(app, raise_server_exceptions=False)
H = {"X-Admin-Key": KEY}
_env_cu = {k: os.environ.get(k) for k in ("ADMIN_API_KEY", "JOB_DEM_DIR", "EXTERNAL_API_TOKEN", "MES_API_TOKEN",
                                          "EXTERNAL_API_FEATURE_CODE")}
tmp = tempfile.mkdtemp(prefix="sun_tester_b05h_")


def st_of(kq, gio_truoc=1, **kw):
    bd = (dt.datetime.now(jd.VN) - dt.timedelta(hours=gio_truoc)).isoformat(timespec="seconds")
    st = {"ngay": bd[:10], "bat_dau": bd, "ket_qua": kq, "buoc_dang": None, "buoc_hong": None,
          "thong_diep": None, "commit": "abc1234", "backup_moi": ["x"]}
    st.update(kw)
    return st


def mk(name, st=None, raw=None):
    d = os.path.join(tmp, name)
    os.makedirs(d, exist_ok=True)
    if st is not None or raw is not None:
        with open(os.path.join(d, jd.STATUS_NAME), "w", encoding="utf-8") as f:
            f.write(raw if raw is not None else json.dumps(st, ensure_ascii=False))
    return d


def get(d, headers=H):
    os.environ["JOB_DEM_DIR"] = d
    return client.get("/admin/api/job-status", headers=headers)


try:
    os.environ["ADMIN_API_KEY"] = KEY

    # 1. HTML / script trong thong_diep: JSON tra nguyen van (bang dung textContent), khong xuong dong
    d = mk("html", st_of("HONG", buoc_hong="3 build_core", thong_diep='<img src=x onerror=alert(1)>\n<script>x</script>'))
    r = get(d)
    j = r.json()
    check("html: 200 + do", r.status_code == 200 and j["muc"] == "do", r.text)
    check("html: dong mot dong", "\n" not in j["dong"] and "\r" not in j["dong"])
    check("html: Content-Type JSON (khong render HTML)", r.headers.get("content-type", "").startswith("application/json"))

    # 2. Trang HTML: dong chi vao textContent, khong innerHTML/insertAdjacentHTML trong loadJob
    html = open(os.path.join(BACKEND, "app/static/usage_report.html"), encoding="utf-8").read()
    m = re.search(r"async function loadJob\(\)\s*\{(.*?)\n  \}\n", html, re.S)
    body = m.group(1) if m else ""
    check("banner: tim thay loadJob", bool(body))
    check("banner: khong innerHTML/outerHTML/insertAdjacentHTML", not re.search(r"innerHTML|outerHTML|insertAdjacent", body))
    check("banner: textContent", "textContent" in body)
    check("banner: khong co key thi khong goi API", re.search(r"if \(!key\)", body) is not None)
    check("banner: jobBanner mac dinh an", re.search(r'id="jobBanner"[^>]*class="[^"]*\bhide\b', html) is not None)

    # 3. Path traversal / duong dan la qua env: khong 500, khong doc file khac ten trang-thai.json
    for name, p in [("traversal", os.path.join(tmp, "html", "..", "..", "..", "etc")), ("rong", ""),
                    ("khong ton tai", os.path.join(tmp, "khong_co"))]:
        r = get(p)
        check("env %s: 200 vang" % name, r.status_code == 200 and r.json().get("muc") == "vang", r.text[:200])

    # 4. JOB_DEM_DIR la file
    f = os.path.join(tmp, "la_file")
    open(f, "w").close()
    r = get(f)
    check("dir la file: vang", r.status_code == 200 and r.json()["muc"] == "vang", r.text)

    # 5. trang-thai.json la thu muc
    d = os.path.join(tmp, "status_dir")
    os.makedirs(os.path.join(d, jd.STATUS_NAME))
    r = get(d)
    check("status la thu muc: vang", r.status_code == 200 and r.json()["muc"] == "vang", r.text)

    # 6. Quyen doc bi tu choi (file va thu muc)
    if os.geteuid() != 0:
        d = mk("perm_file", st_of("HONG", thong_diep="x"))
        os.chmod(os.path.join(d, jd.STATUS_NAME), 0)
        r = get(d)
        check("file 000: vang", r.status_code == 200 and r.json()["muc"] == "vang", r.text)
        os.chmod(os.path.join(d, jd.STATUS_NAME), 0o600)
        d2 = mk("perm_dir", st_of("HONG", thong_diep="x"))
        os.chmod(d2, 0)
        r = get(d2)
        check("dir 000: vang", r.status_code == 200 and r.json()["muc"] == "vang", r.text)
        os.chmod(d2, 0o700)

    # 7. Symlink: trang-thai.json -> file ngoai; symlink vong; symlink treo
    real = mk("sym_target", st_of("HONG", thong_diep="qua symlink"))
    d = mk("sym")
    os.symlink(os.path.join(real, jd.STATUS_NAME), os.path.join(d, jd.STATUS_NAME))
    r = get(d)
    check("symlink file: van doc (do)", r.status_code == 200 and r.json()["muc"] == "do", r.text)
    d = mk("sym_loop")
    os.symlink(os.path.join(d, jd.STATUS_NAME), os.path.join(d, jd.STATUS_NAME))
    r = get(d)
    check("symlink vong: vang", r.status_code == 200 and r.json()["muc"] == "vang", r.text)
    d = mk("sym_treo")
    os.symlink(os.path.join(tmp, "khong_co_dau"), os.path.join(d, jd.STATUS_NAME))
    r = get(d)
    check("symlink treo: vang", r.status_code == 200 and r.json()["muc"] == "vang", r.text)

    # 8. JSON lon (5 MB thong_diep), JSON long sau, ky tu la
    big = "A" * (5 * 1024 * 1024)
    d = mk("big", st_of("HONG", thong_diep=big))
    t0 = time.time()
    r = get(d)
    check("json 5MB: 200 do", r.status_code == 200 and r.json()["muc"] == "do")
    check("json 5MB: < 3 s", time.time() - t0 < 3)
    dong_len = len(r.json()["dong"])
    # vong 2: endpoint cat dong <= 1000 ky tu
    check("json 5MB: dong cat <= 1000 ky tu", dong_len <= 1000, str(dong_len))
    d = mk("deep", raw="[" * 200000 + "]" * 200000)
    r = get(d)
    check("json long sau 200k: vang, khong 500", r.status_code == 200 and r.json()["muc"] == "vang", r.text[:200])
    d = mk("deepdict", raw='{"ket_qua": "HONG", "bat_dau": "2026-01-01", "x": ' + "[" * 100000 + "]" * 100000 + "}")
    r = get(d)
    check("dict chua long sau: vang", r.status_code == 200 and r.json()["muc"] == "vang", r.text[:200])
    d = mk("bom", raw="﻿" + json.dumps(st_of("DAT")))
    r = get(d)
    check("BOM: 200 khong 500", r.status_code == 200, r.text)
    d = mk("latin", raw=None)
    with open(os.path.join(d, jd.STATUS_NAME), "wb") as fb:
        fb.write(b'{"ket_qua": "HONG", "thong_diep": "\xff\xfe"}')
    r = get(d)
    check("byte khong UTF-8: vang", r.status_code == 200 and r.json()["muc"] == "vang", r.text)

    # 9. Gia tri sai kieu / ngay ranh gioi
    cases = [
        ("ket_qua list", st_of("HONG", ket_qua=["HONG"]), "vang"),
        ("ket_qua dict", st_of("HONG", ket_qua={"a": 1}), "vang"),
        ("bat_dau so", st_of("HONG", bat_dau=12345), "vang"),
        ("bat_dau null", st_of("HONG", bat_dau=None), "vang"),
        ("bat_dau nam 1", st_of("HONG", bat_dau="0001-01-01T00:00:00"), None),
        ("bat_dau nam 9999", st_of("HONG", bat_dau="9999-12-31T23:59:59+07:00"), "do"),
        ("bat_dau 31/12 -> 01/01 (qua 26h)", st_of("DAT", bat_dau="2025-12-31T23:59:59+07:00"), "do"),
        ("thong_diep so", st_of("HONG", thong_diep=123), "do"),
        ("buoc_hong dict", st_of("HONG", buoc_hong={"a": "<b>"}), "do"),
        ("ket_qua tieng Anh", st_of("FAILED"), "vang"),
        ("ket_qua chu thuong", st_of("hong"), "vang"),
        ("JSON la list", None, "vang"),
        ("JSON null", None, "vang"),
    ]
    for i, (name, st, want) in enumerate(cases):
        raw = None
        if name == "JSON la list":
            raw = "[1,2]"
        elif name == "JSON null":
            raw = "null"
        d = mk("kieu%d" % i, st, raw)
        r = get(d)
        ok = r.status_code == 200 and (want is None or r.json().get("muc") == want)
        check("kieu %s -> %s" % (name, want or "khong 500"), ok, r.text[:200])

    # 10. DANG CHAY + khoa: khoa la thu muc, khoa tuong lai (mtime > now)
    d = mk("run_lockdir", st_of("DANG CHAY", buoc_dang="2 load_raw"))
    os.makedirs(os.path.join(d, jd.LOCK_NAME))
    r = get(d)
    check("khoa la thu muc: khong 500", r.status_code == 200, r.text)
    d = mk("run_future", st_of("DANG CHAY", buoc_dang="2 load_raw"))
    p = os.path.join(d, jd.LOCK_NAME)
    open(p, "w").close()
    fut = time.time() + 86400
    os.utime(p, (fut, fut))
    r = get(d)
    check("khoa mtime tuong lai: xanh (job song)", r.status_code == 200 and r.json()["muc"] == "xanh", r.text)

    # 11. Token MES trong thong_diep: vong 2 endpoint che bang chup_api.mask (token cua env backend)
    tok = "eyJhbGciOiJIUzI1NiJ9.SECRETTOKEN123"
    os.environ["EXTERNAL_API_TOKEN"] = tok
    d = mk("tok", st_of("HONG", buoc_hong="7 chup_api", thong_diep="loi goi https://mes/api?token=%s" % tok))
    r = get(d)
    leak_tok = tok in r.json().get("dong", "")
    check("token trong thong_diep bi che", not leak_tok and "?token=***" in r.json().get("dong", ""), r.text[:300])
    os.environ.pop("EXTERNAL_API_TOKEN", None)
    # Duong dan backup / thong tin khac khong nam trong dong ngoai thong_diep
    d = mk("extra", st_of("HONG", thong_diep="x", file_moi=["/home/sun_agent/secret_path.sql"], nguon={"a": "b"}))
    r = get(d)
    check("khong tra truong ngoai {ma,muc,dong}", set(r.json()) == {"ma", "muc", "dong"})
    check("khong lo file_moi", "secret_path" not in r.text)

    # 12. Xac thuc
    os.environ["JOB_DEM_DIR"] = mk("auth", st_of("DAT"))
    c = lambda h: client.get("/admin/api/job-status", headers=h).status_code  # noqa: E731
    check("khong key 403", c({}) == 403)
    check("sai key 403", c({"X-Admin-Key": KEY + "x"}) == 403)
    check("prefix key 403", c({"X-Admin-Key": KEY[:-1]}) == 403)
    check("Bearer dung 200", c({"Authorization": "Bearer " + KEY}) == 200)
    check("Bearer sai 403", c({"Authorization": "Bearer nope"}) == 403)
    check("key co khoang trang 200", c({"X-Admin-Key": "  " + KEY + " "}) == 200)
    check("POST 405", client.post("/admin/api/job-status", headers=H).status_code == 405)
    os.environ["ADMIN_API_KEY"] = ""
    check("khong cau hinh ADMIN_API_KEY -> 503", c(H) == 503)
    os.environ["ADMIN_API_KEY"] = KEY
    # 403 khong lo trang thai
    r = client.get("/admin/api/job-status", headers={"X-Admin-Key": "sai"})
    check("403 khong lo dong", "dem " not in r.text and "commit" not in r.text)

    # 13. So sanh key: cung cach voi API admin khac (ghi lai: khong phai hang thoi gian)
    src = inspect.getsource(admin_api._require_admin)
    const_time = "compare_digest" in src
    src_ep = inspect.getsource(admin_api.job_status)
    check("endpoint dung _require_admin chung", "_require_admin(" in src_ep)

    # 14. Endpoint async goi IO dong bo (FIFO / mount treo chan event loop)
    blocking = inspect.iscoroutinefunction(admin_api.job_status) and "run_in_threadpool" not in src_ep \
        and "to_thread" not in src_ep
    # vong 2: endpoint la def -> FastAPI chay trong threadpool
    check("endpoint khong chan event loop (def, khong async)", not blocking)

    # 15. compose: chi backend doi, mount :ro, env dung
    root = os.path.dirname(BACKEND)
    new = yaml.safe_load(open(os.path.join(root, "docker-compose.yml"), encoding="utf-8"))
    base = subprocess.run(["git", "-C", root, "show", "1b72edc:docker-compose.yml"], capture_output=True, text=True)
    if base.returncode == 0:
        old = yaml.safe_load(base.stdout)
        # B94 (chu SP 09/10, 113 mat dien): moi service restart: unless-stopped — cho phep dung gia tri nay
        for s, sv in list(new["services"].items()):
            check("compose: %s restart unless-stopped" % s, sv.get("restart") == "unless-stopped", str(sv.get("restart")))
            new["services"][s] = {k: v for k, v in sv.items() if k != "restart"}
            if s in old["services"] and old["services"][s].get("restart") == "unless-stopped":
                old["services"][s] = {k: v for k, v in old["services"][s].items() if k != "restart"}
        for s in set(old["services"]) | set(new["services"]):
            if s == "backend":
                continue
            os_, ns_ = old["services"].get(s), new["services"].get(s)
            if s in ("postgres", "redis") and os_ and ns_:
                # B56q (chu SP duyet 04/10): cong chi nghe 127.0.0.1 — cho phep doi dung ports sang 127.0.0.1:
                check("compose: %s ports chi 127.0.0.1" % s,
                      all(str(p).startswith("127.0.0.1:") for p in ns_.get("ports", [])))
                os_, ns_ = dict(os_), dict(ns_)
                os_.pop("ports", None)
                ns_.pop("ports", None)
            if s == "khaosat" and os_ and ns_:
                # B50c (chu SP 08/10): dong cong 18082 ra ngoai — chi dung ports 172.18.0.1:18082:18082
                check("compose: khaosat ports chi 172.18.0.1:18082:18082 (%s)" % ns_.get("ports"),
                      ns_.get("ports") == ["172.18.0.1:18082:18082"])
                os_, ns_ = dict(os_), dict(ns_)
                os_.pop("ports", None)
                ns_.pop("ports", None)
            check("compose: service %s khong doi" % s, os_ == ns_)
        ob, nb = dict(old["services"]["backend"]), dict(new["services"]["backend"])
        for k in ("volumes", "environment"):
            ob.pop(k, None)
            nb.pop(k, None)
        check("compose backend: chi them volumes+environment", ob == nb)
        check("compose: top-level khong doi", {k: v for k, v in old.items() if k != "services"} ==
              {k: v for k, v in new.items() if k != "services"})
    vols = new["services"]["backend"].get("volumes") or []
    # LUAT 1.13 rule 10 (owner 04/11): the Anthropic key file is the only other mount, read-only
    check("compose: only the job_dem mount + the read-only Anthropic key mount", len(vols) == 2 and
          vols[1].endswith(":/run/secrets/anthropic.key:ro"), str(vols))
    check("compose: mount :ro vao /job_dem", vols and vols[0].endswith(":/job_dem:ro"), str(vols))
    check("compose: env JOB_DEM_DIR=/job_dem", "JOB_DEM_DIR=/job_dem" in (new["services"]["backend"].get("environment") or []))
    ev = os.path.join(root, "docker-compose.eval.yml")
    if os.path.exists(ev):
        e = yaml.safe_load(open(ev, encoding="utf-8")) or {}
        eb = (e.get("services") or {}).get("backend") or {}
        envs = eb.get("environment")
        # eval override dung dict/list environment -> compose gop; kiem khong ghi de JOB_DEM_DIR thanh rong
        check("compose eval: khong ghi de JOB_DEM_DIR", "JOB_DEM_DIR" not in json.dumps(envs or {}))
    gi = subprocess.run(["git", "-C", root, "diff", "--name-only", "1b72edc", "b2f802a"], capture_output=True, text=True)
    check("khong dung app/columns.py", "Backend/app/columns.py" not in gi.stdout)

    # 16. Trang thai that (chi doc)
    real_dir = "/home/sun_agent/sun/_data/job_dem"
    if os.path.isdir(real_dir):
        lines = []
        ma = jd.trang_thai(real_dir, out=lines.append)
        print("TRANG THAI THAT:", ma, lines[-1] if lines else "")
        check("that: ma trong {0,1,4,5}", ma in (0, 1, 4, 5))

    print("GHI NHAN: _require_admin so sanh hang thoi gian: %s (co tu truoc B05h, dung chung moi API admin)" % const_time)
finally:
    for k, v in _env_cu.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    for root_, dirs, _ in os.walk(tmp):
        for x in dirs:
            try:
                os.chmod(os.path.join(root_, x), 0o700)
            except OSError:
                pass
    shutil.rmtree(tmp, ignore_errors=True)

print("%d/%d ca dung" % (n - fails, n))
print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
