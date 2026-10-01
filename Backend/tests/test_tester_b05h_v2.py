# -*- coding: utf-8 -*-
"""B05h vong 2 — kiem thu doc lap: co pha ban sua (def/threadpool, S_ISREG, mask truoc cat 1000, _job_secrets).

Chi thu muc mkdtemp (xoa bang bien do). Khong Docker, khong MES, khong Groq. Chay tu thu muc Backend.
"""
import datetime as dt
import inspect
import io
import json
import logging
import os
import shutil
import sys
import tempfile
import threading
import time

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import admin_api  # noqa: E402
from app.dw import chup_api  # noqa: E402
from app.dw import job_dem as jd  # noqa: E402

fails = 0
n = 0


def check(name, cond, extra=""):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name, extra)


KEY = "khoa-tester-b05h-v2"
app = FastAPI()
app.include_router(admin_api.router)
client = TestClient(app, raise_server_exceptions=False)
H = {"X-Admin-Key": KEY}
ENV_KEYS = ("ADMIN_API_KEY", "JOB_DEM_DIR", "EXTERNAL_API_TOKEN", "MES_API_TOKEN", "EXTERNAL_API_FEATURE_CODE")
_env_cu = {k: os.environ.get(k) for k in ENV_KEYS}
tmp = tempfile.mkdtemp(prefix="sun_tester_b05h_v2_")


def st_of(kq, gio_truoc=1, **kw):
    bd = (dt.datetime.now(jd.VN) - dt.timedelta(hours=gio_truoc)).isoformat(timespec="seconds")
    st = {"ngay": bd[:10], "bat_dau": bd, "ket_qua": kq, "buoc_dang": None, "buoc_hong": None,
          "thong_diep": None, "commit": "abc1234", "backup_moi": ["x"]}
    st.update(kw)
    return st


def mk(name, st=None):
    d = os.path.join(tmp, name)
    os.makedirs(d, exist_ok=True)
    if st is not None:
        with open(os.path.join(d, jd.STATUS_NAME), "w", encoding="utf-8") as f:
            f.write(json.dumps(st, ensure_ascii=False))
    return d


def get_timed(d, limit=3.0):
    """Goi endpoint trong luong rieng; (response | None neu treo, giay)."""
    os.environ["JOB_DEM_DIR"] = d
    box = {}

    def run():
        box["r"] = client.get("/admin/api/job-status", headers=H)

    t = threading.Thread(target=run, daemon=True)
    t0 = time.time()
    t.start()
    t.join(limit)
    return box.get("r"), time.time() - t0, t


def unblock(fifo):
    try:
        os.close(os.open(fifo, os.O_WRONLY | os.O_NONBLOCK))
    except OSError:
        pass


def set_env(**kw):
    for k in ("EXTERNAL_API_TOKEN", "MES_API_TOKEN", "EXTERNAL_API_FEATURE_CODE"):
        os.environ.pop(k, None)
    for k, v in kw.items():
        os.environ[k] = v


try:
    os.environ["ADMIN_API_KEY"] = KEY
    set_env()

    # ------------------------------------------------------------------ 1. symlink -> FIFO, symlink -> /dev/zero
    d = mk("sym_fifo")
    fifo = os.path.join(tmp, "that_fifo")
    os.mkfifo(fifo)
    os.symlink(fifo, os.path.join(d, jd.STATUS_NAME))
    r, s, t = get_timed(d)
    if r is None:
        unblock(fifo)
        t.join(2)
    check("symlink->FIFO: khong treo (%.2fs)" % s, r is not None)
    check("symlink->FIFO: 200 vang ma 5", r is not None and r.status_code == 200 and r.json()["muc"] == "vang"
          and r.json()["ma"] == jd.EXIT_NO_STATUS, r.text if r is not None else "")

    if os.path.exists("/dev/zero"):
        d = mk("sym_zero")
        os.symlink("/dev/zero", os.path.join(d, jd.STATUS_NAME))
        r, s, t = get_timed(d)
        check("symlink->/dev/zero: khong doc vo han (%.2fs)" % s, r is not None and r.json()["muc"] == "vang")

    # JOB_DEM_DIR chinh la mot FIFO (mount sai): stat -> ENOTDIR -> trang_thai -> vang, khong treo
    fd = os.path.join(tmp, "dir_la_fifo")
    os.mkfifo(fd)
    r, s, t = get_timed(fd)
    check("JOB_DEM_DIR la FIFO: vang khong treo", r is not None and r.json()["muc"] == "vang", str(s))
    # JOB_DEM_DIR la file thuong
    ff = os.path.join(tmp, "dir_la_file")
    open(ff, "w").close()
    r, s, t = get_timed(ff)
    check("JOB_DEM_DIR la file: vang", r is not None and r.status_code == 200 and r.json()["muc"] == "vang")
    # Khoa (job_dem.lock) la FIFO trong luc DANG CHAY: _age chi stat -> khong treo
    d = mk("lock_fifo", st_of(jd.KQ_RUN, gio_truoc=0.1, buoc_dang="2 tai"))
    os.mkfifo(os.path.join(d, jd.LOCK_NAME))
    r, s, t = get_timed(d)
    check("lock la FIFO: khong treo", r is not None and r.status_code == 200, str(s))

    # ------------------------------------------------------------------ 2. TOCTOU: stat thay file thuong, open gap FIFO
    d = mk("toctou")
    fifo2 = os.path.join(d, jd.STATUS_NAME)
    os.mkfifo(fifo2)
    reg = os.path.join(tmp, "thuong")
    open(reg, "w").close()
    real_os = admin_api.os

    class _OsProxy:
        def __getattr__(self, k):
            return getattr(real_os, k)

        @staticmethod
        def stat(p, *a, **kw):
            return real_os.stat(reg) if p == fifo2 else real_os.stat(p, *a, **kw)

    admin_api.os = _OsProxy()
    try:
        r, s, t = get_timed(d, limit=1.5)
    finally:
        admin_api.os = real_os
    toctou_treo = r is None
    if toctou_treo:
        unblock(fifo2)
        t.join(3)
    # Sau khi co nguoi ghi (hoac khong treo): van phai ra vang, khong 500
    r2 = r if r is not None else None
    print("GHI NHAN TOCTOU: doi file thanh FIFO giua stat va open -> luong threadpool %s"
          % ("TREO toi khi co nguoi ghi" if toctou_treo else "khong treo"))
    check("TOCTOU: luong duoc giai phong sau khi co nguoi ghi", not t.is_alive())

    # ------------------------------------------------------------------ 3. _job_secrets: env rong / khoang trang
    set_env(EXTERNAL_API_TOKEN="")
    check("token rong -> khong bi mat", admin_api._job_secrets(chup_api) == [])
    set_env(EXTERNAL_API_TOKEN="   \t ")
    check("token toan khoang trang -> [] (khong co '' de mask thay moi vi tri)",
          admin_api._job_secrets(chup_api) == [])
    set_env(EXTERNAL_API_TOKEN="  tokABC123456  ")
    sc = admin_api._job_secrets(chup_api)
    check("token co khoang trang dau/cuoi -> strip", "tokABC123456" in sc and all(x == x.strip() for x in sc), str(sc))
    check("khong co chuoi rong trong secrets", "" not in sc)
    set_env(EXTERNAL_API_TOKEN="bearer    tokXYZ98765")
    sc = admin_api._job_secrets(chup_api)
    check("'bearer   tok' -> co ca raw va 'Bearer raw'", "tokXYZ98765" in sc and "Bearer tokXYZ98765" in sc, str(sc))
    set_env(EXTERNAL_API_TOKEN="Bearer ")
    sc = admin_api._job_secrets(chup_api)
    check("'Bearer ' -> khong rong, khong nem", "" not in sc)
    set_env(MES_API_TOKEN="  mesTOK55555  ")
    check("chi MES_API_TOKEN -> dung no", "mesTOK55555" in admin_api._job_secrets(chup_api))
    set_env(EXTERNAL_API_TOKEN="tokFEAT0001", EXTERNAL_API_FEATURE_CODE="  AB  ")
    check("feature ngan (<MIN_SECRET) -> khong che", "AB" not in admin_api._job_secrets(chup_api))
    set_env(EXTERNAL_API_TOKEN="tokFEAT0001", EXTERNAL_API_FEATURE_CODE="  FEATCODE99  ")
    check("feature dai co khoang trang -> strip va che", "FEATCODE99" in admin_api._job_secrets(chup_api))

    # Cung bo voi chup_api.config (job dung config): moi to hop env, secrets cua backend == secrets cua job
    base_env = {"MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes.local:9082", "DJVN": "http://mes.local:9083"})}
    for env_tok in ({"EXTERNAL_API_TOKEN": "  tokCFG1234 "}, {"EXTERNAL_API_TOKEN": "Bearer tokCFG1234"},
                    {"MES_API_TOKEN": "tokCFG1234"},
                    {"EXTERNAL_API_TOKEN": "tokCFG1234", "EXTERNAL_API_FEATURE_CODE": "FEATCFG99"}):
        set_env(**env_tok)
        try:
            cfg = chup_api.config(dict(os.environ, **base_env))
        except Exception as e:  # noqa: BLE001
            cfg = None
            check("chup_api.config chay voi env gia %s" % list(env_tok), False, repr(e)[:200])
        if cfg is not None:
            check("_job_secrets == chup_api.config secrets %s" % list(env_tok),
                  set(admin_api._job_secrets(chup_api)) == set(cfg["secrets"]),
                  "%s vs %s" % (admin_api._job_secrets(chup_api), cfg["secrets"]))

    # ------------------------------------------------------------------ 4. token qua endpoint: whitespace / bien the
    tok = "tokLEAK7777abcdef"
    set_env(EXTERNAL_API_TOKEN="  " + tok + "  ")
    d = mk("leak_ws", st_of(jd.KQ_HONG, buoc_hong="7 chup_api",
                             thong_diep="url ?t=%s | json {\"a\":\"Bearer %s\"} | %s" % (tok, tok, tok)))
    r, s, t = get_timed(d)
    check("env token co khoang trang: van che trong dong", r is not None and tok not in r.text, r.text if r else "")
    # token nam vat qua moc 1000: che truoc khi cat -> khong con mau token nao >= 6 ky tu
    pad = "x" * (1000 - len("HONG — 7 chup_api: ") - 5)
    d = mk("leak_cut", st_of(jd.KQ_HONG, buoc_hong="7 chup_api", thong_diep=pad + tok + " duoi"))
    r, s, t = get_timed(d)
    dong = r.json()["dong"] if r is not None else ""
    check("token vat moc 1000: khong lo dau token", tok[:6] not in dong and tok[-6:] not in dong, dong[-40:])
    check("dong <= 1000", len(dong) <= 1000, str(len(dong)))
    # dong tieng Han / tieng Viet dai: cat theo ky tu, khong nem
    set_env()
    d = mk("han", st_of(jd.KQ_HONG, buoc_hong="3 build_core", thong_diep="생산 실적 오류 " * 500 + "Lỗi đường dẫn"))
    r, s, t = get_timed(d)
    check("tieng Han 5000+ ky tu: 200, <=1000", r is not None and r.status_code == 200
          and len(r.json()["dong"]) <= 1000 and r.json()["dong"].startswith("HONG — 3 build_core: 생산"))
    # dong dung 1000 ky tu: giu nguyen
    body = "y" * (1000 - len("HONG — b: "))
    d = mk("dung1000", st_of(jd.KQ_HONG, buoc_hong="b", thong_diep=body, commit=None))
    lines = []
    jd.trang_thai(d, out=lines.append)
    r, s, t = get_timed(d)
    check("dong tom tat > 1000 vi co phan 'dem ... commit' -> van cat dung 1000",
          r is not None and len(r.json()["dong"]) == min(1000, len(lines[-1])))

    # ------------------------------------------------------------------ 5. mask cham voi dong dai
    tok = "tokSLOW1234567"
    set_env(EXTERNAL_API_TOKEN=tok, EXTERNAL_API_FEATURE_CODE="FEATSLOW99")
    # 8 MB: lap lai tien to token (khop mot phan) + token that rai rac
    big = ("tokSLOW123456 " * 200 + tok + " ") * 2700
    d = mk("big", st_of(jd.KQ_HONG, buoc_hong="7 chup_api", thong_diep=big))
    r, s, t = get_timed(d, limit=15)
    check("8 MB thong_diep: tra trong < 5 s (%.2fs)" % s, r is not None and s < 5)
    check("8 MB: khong lo token", r is not None and tok not in r.text)
    t0 = time.time()
    chup_api.mask("a" * 5_000_000, admin_api._job_secrets(chup_api))
    check("mask 5 MB khong khop: < 1 s", time.time() - t0 < 1, "%.2f" % (time.time() - t0))

    # ------------------------------------------------------------------ 6. bi mat khong ra log / stdout
    tok = "tokLOG24680abc"
    set_env(EXTERNAL_API_TOKEN=tok, EXTERNAL_API_FEATURE_CODE="FEATLOG777")
    buf = io.StringIO()
    hdl = logging.StreamHandler(buf)
    root_log = logging.getLogger()
    old_level = root_log.level
    root_log.addHandler(hdl)
    root_log.setLevel(logging.DEBUG)
    old_out, old_err = sys.stdout, sys.stderr
    cap = io.StringIO()
    sys.stdout = sys.stderr = cap
    try:
        admin_api._job_secrets(chup_api)
        d = mk("log", st_of(jd.KQ_HONG, buoc_hong="7", thong_diep="Bearer " + tok + " FEATLOG777"))
        os.environ["JOB_DEM_DIR"] = d
        rr = client.get("/admin/api/job-status", headers=H)
        os.environ["JOB_DEM_DIR"] = os.path.join(tmp, "khong_co")
        client.get("/admin/api/job-status", headers=H)
    finally:
        sys.stdout, sys.stderr = old_out, old_err
        root_log.removeHandler(hdl)
        root_log.setLevel(old_level)
    check("khong lo token ra log", tok not in buf.getvalue() and "FEATLOG777" not in buf.getvalue())
    check("khong lo token ra stdout/stderr", tok not in cap.getvalue() and "FEATLOG777" not in cap.getvalue())
    check("khong lo token/feature trong response", tok not in rr.text and "FEATLOG777" not in rr.text, rr.text)
    src = inspect.getsource(admin_api._job_secrets)
    check("_job_secrets khong print/log", "print(" not in src and "log" not in src.replace("logic", ""))

    # ------------------------------------------------------------------ 7. threadpool: ghi nhan rui ro
    import anyio.to_thread as _tt
    try:
        lim = _tt.current_default_thread_limiter  # can event loop; chi doc ten
        print("GHI NHAN threadpool: anyio mac dinh 40 luong; moi request treo (chi khi TOCTOU/mount mang treo) giu 1")
    except Exception:
        pass
    check("endpoint la def (threadpool)", not inspect.iscoroutinefunction(admin_api.job_status))
finally:
    for k, v in _env_cu.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    shutil.rmtree(tmp, ignore_errors=True)

print("%d/%d ca dung" % (n - fails, n))
print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
