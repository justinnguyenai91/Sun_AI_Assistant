# -*- coding: utf-8 -*-
"""B05h — bang canh bao job dem tren /admin/usage: GET /admin/api/job-status.

Ket luan lay tu job_dem.trang_thai (khong viet lai): ma 0 -> xanh, 1/4 -> do, 5 -> vang. Thu muc khong co -> vang,
khong 500. Can admin key (thieu ADMIN_API_KEY -> 503, sai/thieu key -> 403). Chi tra dong tom tat.
Vong 2: endpoint la def (threadpool, khong treo event loop); trang-thai.json khong phai file thuong (FIFO, thu muc)
-> vang ma khong mo, <= 2 s; dong che token MES bang chup_api.mask roi cat <= 1000 ky tu.
Kiem them: docker-compose mount CA THU MUC (khong mount file — os.replace doi inode), trang HTML dung textContent.

TestClient tren FastAPI nho chi gan admin_api.router. Chi thu muc mkdtemp (xoa bang bien do). Khong Docker, khong
MES, khong Groq. Chay: python tests/test_b05h.py (tu thu muc Backend).
"""
import datetime as dt
import inspect
import io
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from urllib.parse import quote

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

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


KEY = "khoa-thu-b05h"
app = FastAPI()
app.include_router(admin_api.router)
client = TestClient(app, raise_server_exceptions=False)
H = {"X-Admin-Key": KEY}

_TOK_ENV = ("EXTERNAL_API_TOKEN", "MES_API_TOKEN", "EXTERNAL_API_FEATURE_CODE")
_env_cu = {k: os.environ.get(k) for k in ("ADMIN_API_KEY", "JOB_DEM_DIR") + _TOK_ENV}
# Token MES cua shell (neu co) se bi che trong dong -> so dong voi trang_thai lech gia; ca che token tu dat env
for _k in _TOK_ENV:
    os.environ.pop(_k, None)
t = tempfile.mkdtemp(prefix="sun_b05h_")


def write_status(d, st, raw=None):
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, jd.STATUS_NAME), "w", encoding="utf-8") as f:
        f.write(raw if raw is not None else json.dumps(st, ensure_ascii=False))


def st_of(kq, gio_truoc=1, **kw):
    bd = (dt.datetime.now(jd.VN) - dt.timedelta(hours=gio_truoc)).isoformat(timespec="seconds")
    st = {"ngay": bd[:10], "bat_dau": bd, "ket_thuc": None, "ket_qua": kq, "buoc_dang": None, "buoc_hong": None,
          "thong_diep": None, "ma": None, "commit": "abc1234", "backup_moi": ["raw_tms_x.backup"], "file_moi": [],
          "run": None}
    st.update(kw)
    return st


def lock(d, tuoi_giay):
    p = os.path.join(d, jd.LOCK_NAME)
    with open(p, "w") as f:
        f.write("pid=1 token=x ")
    m = time.time() - tuoi_giay
    os.utime(p, (m, m))


def get(d):
    os.environ["JOB_DEM_DIR"] = d
    return client.get("/admin/api/job-status", headers=H)


def ca(name, d, ma, muc, chua=None):
    r = get(d)
    check("%s: HTTP 200 (duoc %s)" % (name, r.status_code), r.status_code == 200)
    if r.status_code != 200:
        return
    j = r.json()
    check("%s: chi 3 truong ma/muc/dong (duoc %s)" % (name, sorted(j)), sorted(j) == ["dong", "ma", "muc"])
    check("%s: ma %s (duoc %s)" % (name, ma, j.get("ma")), j.get("ma") == ma)
    check("%s: muc %s (duoc %s)" % (name, muc, j.get("muc")), j.get("muc") == muc)
    check("%s: dong la mot dong chu khong rong" % name, isinstance(j.get("dong"), str) and j["dong"]
          and "\n" not in j["dong"])
    if chua:
        check("%s: dong chua %r (duoc %r)" % (name, chua, j.get("dong")), chua in (j.get("dong") or ""))
    # cung ket luan voi --trang-thai cua job (khong viet lai logic)
    lines = []
    check("%s: trung ma job_dem.trang_thai" % name, jd.trang_thai(d, out=lines.append) == j.get("ma")
          and lines and lines[-1] == j.get("dong"))
    return j


try:
    os.environ["ADMIN_API_KEY"] = KEY

    # ---------------------------------------------------------------- DAT / HONG / qua 26 gio
    d = os.path.join(t, "dat")
    write_status(d, st_of(jd.KQ_DAT))
    ca("DAT", d, 0, "xanh", "DAT")

    d = os.path.join(t, "hong")
    write_status(d, st_of(jd.KQ_HONG, buoc_hong="2 load_raw", thong_diep="pg_restore loi <b>x</b>"))
    j = ca("HONG", d, 1, "do", "HONG — 2 load_raw")
    check("HONG: khong lo truong khac cua trang-thai.json (commit chi nam trong dong)",
          j is not None and "backup_moi" not in json.dumps(j))

    d = os.path.join(t, "cu")
    write_status(d, st_of(jd.KQ_DAT, gio_truoc=27))
    ca("bat_dau 27 gio truoc", d, 4, "do", "QUA 26 GIO")

    # ---------------------------------------------------------------- DANG CHAY: khoa moi / khoa chet
    d = os.path.join(t, "chay")
    write_status(d, st_of(jd.KQ_RUN, gio_truoc=0.5, buoc_dang="2 load_raw"))
    lock(d, 10)
    ca("DANG CHAY khoa moi", d, 0, "xanh", "DANG CHAY")

    d = os.path.join(t, "chet")
    write_status(d, st_of(jd.KQ_RUN, gio_truoc=0.5, buoc_dang="4 build_core"))
    lock(d, 301)
    ca("DANG CHAY khoa cu 301 s", d, 1, "do", "chet giua chung")

    d = os.path.join(t, "chet_khong_khoa")
    write_status(d, st_of(jd.KQ_RUN, gio_truoc=0.5))
    ca("DANG CHAY khong co khoa", d, 1, "do", "chet giua chung")

    # ---------------------------------------------------------------- vang: thieu / hong / la / khong co thu muc
    d = os.path.join(t, "rong")
    os.makedirs(d)
    ca("thieu trang-thai.json", d, 5, "vang", "KHONG CO TRANG THAI")

    d = os.path.join(t, "json_hong")
    write_status(d, None, raw='{"ket_qua": "DAT", "bat_')
    ca("JSON hong", d, 5, "vang", "KHONG CO TRANG THAI")

    d = os.path.join(t, "kq_la")
    write_status(d, st_of("XONG ROI"))
    ca("ket_qua la", d, 5, "vang")

    d = os.path.join(t, "khong_phai_dict")
    write_status(d, None, raw="[1, 2]")
    ca("JSON la mang", d, 5, "vang")

    d = os.path.join(t, "bat_dau_hong")
    write_status(d, st_of(jd.KQ_DAT, bat_dau="hom qua"))
    ca("bat_dau khong phai ISO", d, 5, "vang")

    ca("thu muc khong ton tai", os.path.join(t, "khong_co", "job_dem"), 5, "vang")

    # JOB_DEM_DIR la mot FILE (mount nham) -> van vang, khong 500
    f = os.path.join(t, "la_file")
    with open(f, "w") as fh:
        fh.write("x")
    ca("JOB_DEM_DIR la file", f, 5, "vang")

    # ---------------------------------------------------------------- job thay file bang os.replace
    # (giong _write_atomic cua job: inode moi) -> endpoint doc ban moi ngay, khong ket o ban cu
    d = os.path.join(t, "thay")
    write_status(d, st_of(jd.KQ_HONG, buoc_hong="1 drive_fetch", thong_diep="quota"))
    ca("truoc os.replace", d, 1, "do")
    ino = os.stat(os.path.join(d, jd.STATUS_NAME)).st_ino
    jd._write_atomic(os.path.join(d, jd.STATUS_NAME), json.dumps(st_of(jd.KQ_DAT)))
    check("os.replace doi inode (dung kich ban mount)", os.stat(os.path.join(d, jd.STATUS_NAME)).st_ino != ino)
    ca("sau os.replace", d, 0, "xanh", "DAT")

    # ---------------------------------------------------------------- vong 2: FIFO, cat dong, che token, threadpool
    check("job_status la def (FastAPI chay trong threadpool), khong async",
          not inspect.iscoroutinefunction(admin_api.job_status))

    # trang-thai.json la FIFO: open() se cho nguoi ghi mai mai -> endpoint phai tra vang ma khong mo
    d = os.path.join(t, "fifo")
    os.makedirs(d)
    fifo = os.path.join(d, jd.STATUS_NAME)
    os.mkfifo(fifo)
    kq = {}
    th = threading.Thread(target=lambda: kq.update(r=get(d)), daemon=True)
    t0 = time.time()
    th.start()
    th.join(2)
    treo = th.is_alive()
    check("FIFO: tra ve trong <= 2 s (mat %.2f s)" % (time.time() - t0), not treo)
    if treo:
        # go treo: mo dau ghi khong chan roi dong -> ben doc nhan EOF, luong ket thuc
        try:
            os.close(os.open(fifo, os.O_WRONLY | os.O_NONBLOCK))
        except OSError:
            pass
        th.join(5)
    r = kq.get("r")
    check("FIFO: 200 vang ma 5", r is not None and r.status_code == 200 and r.json().get("muc") == "vang"
          and r.json().get("ma") == 5 and "khong phai file thuong" in r.json().get("dong", ""))
    # thu muc ten trang-thai.json cung khong phai file thuong
    d = os.path.join(t, "status_dir")
    os.makedirs(os.path.join(d, jd.STATUS_NAME))
    r = get(d)
    check("trang-thai.json la thu muc: vang", r.status_code == 200 and r.json().get("muc") == "vang")

    # dong cat toi da 1000 ky tu (thong_diep stderr dai)
    d = os.path.join(t, "dai")
    write_status(d, st_of(jd.KQ_HONG, buoc_hong="3 build_core", thong_diep="E" * 50000))
    r = get(d)
    check("dong <= 1000 ky tu (duoc %d)" % len(r.json().get("dong", "")),
          r.status_code == 200 and r.json()["muc"] == "do" and len(r.json()["dong"]) == 1000)

    # token MES trong thong_diep -> che bang chup_api.mask, ca dang tran / urlencode / Bearer
    tok = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJzdW4ifQ.Q2hhdS1raG9uZy1sby10b2tlbg"
    feat = "FEATURE-B05H-XYZ"
    os.environ["EXTERNAL_API_TOKEN"] = "Bearer " + tok
    os.environ["EXTERNAL_API_FEATURE_CODE"] = feat
    d = os.path.join(t, "token")
    write_status(d, st_of(jd.KQ_HONG, buoc_hong="7 chup_api", thong_diep="GET https://mes/api?token=%s&f=%s %s"
                          % (tok, feat, quote(tok, safe=""))))
    r = get(d)
    dong = r.json().get("dong", "")
    check("token: khong con token trong dong", r.status_code == 200 and tok not in dong and tok[:20] not in dong
          and feat not in dong, dong)
    check("token: con dau vet ?token=*** de nguoi doc biet bi che", "?token=***" in dong)
    # token nam vat qua moc 1000: che truoc khi cat -> khong lot nua token
    write_status(d, st_of(jd.KQ_HONG, buoc_hong="7 chup_api", thong_diep="x" * 950 + "?token=" + tok))
    r = get(d)
    check("token vat moc 1000: khong lot mau nao", tok[:12] not in r.json().get("dong", ""))
    os.environ["EXTERNAL_API_TOKEN"] = tok  # dang tran, khong 'Bearer '
    os.environ.pop("EXTERNAL_API_FEATURE_CODE", None)
    write_status(d, st_of(jd.KQ_HONG, buoc_hong="7 chup_api", thong_diep="Authorization: Bearer " + tok))
    r = get(d)
    check("token tran: che", tok not in r.json().get("dong", "") and "***" in r.json().get("dong", ""))
    for _k in _TOK_ENV:
        os.environ.pop(_k, None)

    # ---------------------------------------------------------------- admin key
    os.environ["JOB_DEM_DIR"] = os.path.join(t, "dat")
    r = client.get("/admin/api/job-status")
    check("thieu key -> 403 (duoc %s)" % r.status_code, r.status_code == 403)
    r = client.get("/admin/api/job-status", headers={"X-Admin-Key": "sai"})
    check("sai key -> 403 (duoc %s)" % r.status_code, r.status_code == 403)
    r = client.get("/admin/api/job-status", headers={"Authorization": "Bearer " + KEY})
    check("Bearer dung key -> 200 (duoc %s)" % r.status_code, r.status_code == 200)
    os.environ.pop("ADMIN_API_KEY", None)
    r = client.get("/admin/api/job-status", headers=H)
    check("chua cau hinh ADMIN_API_KEY -> 503 (duoc %s)" % r.status_code, r.status_code == 503)
    check("503 khong lo trang thai", "ma" not in r.text and "DAT" not in r.text)
    os.environ["ADMIN_API_KEY"] = KEY

    # khong dat JOB_DEM_DIR -> mac dinh /job_dem (khong co tren may test -> vang; co thi van 200)
    os.environ.pop("JOB_DEM_DIR", None)
    r = client.get("/admin/api/job-status", headers=H)
    check("mac dinh /job_dem: 200 (duoc %s)" % r.status_code, r.status_code == 200)
    if r.status_code == 200 and not os.path.isdir("/job_dem"):
        check("mac dinh /job_dem khong co -> vang", r.json().get("muc") == "vang" and "/job_dem" in r.json()["dong"])

    # ---------------------------------------------------------------- tinh: compose + HTML
    repo = os.path.dirname(BACKEND)
    with open(os.path.join(repo, "docker-compose.yml"), encoding="utf-8") as fh:
        comp = fh.read()
    m = re.search(r"\n  backend:\n(.*?)\n  [a-z_]+:\n", comp, re.S)
    be = m.group(1) if m else ""
    check("compose backend mount ca thu muc job_dem :ro",
          "- ${SUN_JOB_DEM_DIR:-./_data/job_dem}:/job_dem:ro" in be)
    check("compose backend JOB_DEM_DIR=/job_dem", "- JOB_DEM_DIR=/job_dem" in be)
    check("compose khong mount rieng file vao /job_dem/", not re.search(r"^\s*-\s*\S+:/job_dem/", comp, re.M))

    with open(os.path.join(BACKEND, "app", "static", "usage_report.html"), encoding="utf-8") as fh:
        html = fh.read()
    fn = re.search(r"async function loadJob\(\)(.*?)\n  }\n", html, re.S)
    body = fn.group(1) if fn else ""
    check("HTML co bang jobBanner an mac dinh", 'id="jobBanner" class="jobban hide"' in html)
    check("loadJob goi /admin/api/job-status", "/admin/api/job-status" in body)
    check("loadJob dung textContent, khong innerHTML", "textContent" in body and "innerHTML" not in body)
    check("loadJob: xanh -> an bang", 'd.muc === "xanh"' in body and 'classList.add("hide")' in body)
    check("loadJob chi chay khi co key", "if (!key)" in body)
    check("loadJob goi khi luu key va khi mo trang", html.count("loadJob(); loadUsers(); loadAll();") == 2)
finally:
    for k, v in _env_cu.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    shutil.rmtree(t)

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
