# -*- coding: utf-8 -*-
"""Kiem thu doc lap khoa load_raw.lock + restore_orphans (G9.2 vong 1).

Chay:  python tests/test_load_raw_lock.py   (tu thu muc Backend). Khong goi Groq / MES.
(L1)(L3) dung tien trinh Python that, DW_PG_EXEC tro toi lenh `python -c sleep` gia (khong cham DB nao).
(L2) can Docker: container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do.
"""
import io
import json
import logging
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))

from app.dw import load_raw as lr  # noqa: E402

ENV_KEYS = ("DW_PG_EXEC", "DW_PG_USER", "DW_BACKUP_DIR_IN_PG", "DW_RESTORE_JOBS", "DW_KEEP")
IMAGE = "dthausdockerhub/aichatbox:sun-postgres"
PY = sys.executable.replace("\\", "/")


def fake_exec(secs):
    # Moi lenh psql "chay" secs giay, tra rong, rc 0 -> run() giu khoa trong ~2*secs
    return '"%s" -c "import time;time.sleep(%s)"' % (PY, secs)


# ----------------------------------------------------------------------------- tien trinh con
if len(sys.argv) >= 3 and sys.argv[1] == "--child":
    logging.basicConfig(level=logging.CRITICAL)
    t0 = time.time()
    try:
        res = lr.run(sys.argv[2], sources=("TMS",))
        out = {"locked": bool(res.get("locked")), "err": None}
    except BaseException as e:  # noqa: BLE001
        out = {"locked": None, "err": "%s: %s" % (type(e).__name__, e)}
    out.update(t0=t0, t1=time.time())
    print("RESULT " + json.dumps(out))
    sys.exit(0)

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
logging.basicConfig(level=logging.CRITICAL)
fails = 0
_ENV0 = {k: os.environ.get(k) for k in ENV_KEYS}


def check(name, cond):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name)


def spawn(dest, secs):
    env = dict(os.environ, DW_PG_EXEC=fake_exec(secs), PYTHONIOENCODING="utf-8")
    return subprocess.Popen([sys.executable, os.path.abspath(__file__), "--child", dest], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                            text=True, encoding="utf-8", errors="replace")


def collect(p):
    out, _ = p.communicate(timeout=120)
    for ln in out.splitlines():
        if ln.startswith("RESULT "):
            return json.loads(ln[7:])
    return {"locked": None, "err": "khong co RESULT: " + out[-300:]}


# ----------------------------------------------------------------------------- (L1) khoa song song that
for label, stale in (("khoa trong", False), ("khoa mo coi > 6h", True)):
    tmp = tempfile.mkdtemp(prefix="sun_test_lk_")
    try:
        lock = os.path.join(tmp, lr.LOCK_NAME)
        if stale:
            with open(lock, "w", encoding="utf-8") as f:
                f.write("pid=1 at=2020-01-01T00:00:00\n")
            old = time.time() - lr.LOCK_STALE_SECS - 60
            os.utime(lock, (old, old))
        procs = [spawn(tmp, 2) for _ in range(4)]
        outs = [collect(p) for p in procs]
        errs = [o["err"] for o in outs if o["err"]]
        runners = [o for o in outs if o["locked"] is False]
        check("L1 %s: khong tien trinh nao nem loi %s" % (label, errs), not errs)
        check("L1 %s: dung 1 ben chay (%d ben chay, %s)" % (label, len(runners), outs), len(runners) == 1)
        check("L1 %s: xong thi khong con khoa" % label, not os.path.exists(lock))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

# (L1b) TOCTOU khi chiem khoa mo coi, tai hien tat dinh: B doc mtime cua khoa cu (mo coi), A chen vao
# chiem khoa truoc, roi B moi os.remove -> B xoa khoa MOI cua A va ca hai deu "giu khoa".
tmp = tempfile.mkdtemp(prefix="sun_test_lk_")
_real_getmtime = os.path.getmtime
try:
    lock = os.path.join(tmp, lr.LOCK_NAME)
    with open(lock, "w", encoding="utf-8") as f:
        f.write("pid=1 at=2020-01-01T00:00:00\n")
    old = time.time() - lr.LOCK_STALE_SECS - 60
    os.utime(lock, (old, old))
    state = {"a": None, "armed": True}

    def racing_getmtime(path):
        v = _real_getmtime(path)
        if state["armed"]:
            state["armed"] = False
            state["a"] = lr.acquire_lock(tmp)  # A chiem khoa mo coi ngay sau khi B doc mtime cu
        return v

    os.path.getmtime = racing_getmtime
    b = lr.acquire_lock(tmp)
    os.path.getmtime = _real_getmtime
    check("L1b chiem khoa mo coi dong thoi: chi 1 ben duoc giu (A=%s, B=%s)" % (state["a"], b),
          not (state["a"] and b))
finally:
    os.path.getmtime = _real_getmtime
    shutil.rmtree(tmp, ignore_errors=True)

# (L1c) Dua that do duoc tren 113 (tang1.log dong 80, hai ben nap chong ~4 s), tai hien tat dinh:
# B doc mtime khoa mo coi; A chiem khoa mo coi va tao khoa moi; B os.rename mat khoa MOI cua A;
# D tao khoa trong khe do; B thay khoa vua lay con moi -> tra lai that bai (D da tao). A mat khoa nhung
# van giu token va chay -> A va D nap cung luc. Moc chen: ngay truoc/sau lan os.rename dau tien cua B.
tmp = tempfile.mkdtemp(prefix="sun_test_lk_")
_real_rename = os.rename
try:
    lock = os.path.join(tmp, lr.LOCK_NAME)
    with open(lock, "w", encoding="utf-8") as f:
        f.write("pid=1 at=2020-01-01T00:00:00\n")
    old = time.time() - lr.LOCK_STALE_SECS - 60
    os.utime(lock, (old, old))
    st = {"armed": True, "a": None, "d": None}

    def racing_rename(src, dst, *a, **kw):
        if st["armed"] and os.path.abspath(src) == os.path.abspath(lock):
            st["armed"] = False
            st["a"] = lr.acquire_lock(tmp)      # A chen vao truoc khi B rename
            _real_rename(src, dst, *a, **kw)    # B rename (co the la khoa moi cua A)
            st["d"] = lr.acquire_lock(tmp)      # D tao khoa trong khe B vua de trong
            return None
        return _real_rename(src, dst, *a, **kw)

    os.rename = racing_rename
    b = lr.acquire_lock(tmp)
    os.rename = _real_rename
    holders = {k: v for k, v in (("A", st["a"]), ("B", b), ("D", st["d"])) if v}
    check("L1c chiem khoa mo coi + ben thu ba: toi da 1 ben giu token (%s)" % sorted(holders), len(holders) <= 1)
    check("L1c ben giu token dung la chu khoa tren dia (%s)" % sorted(holders),
          all(lr.lock_is_mine(tmp, v) for v in holders.values()))
    check("L1c khong con file gac sot", not os.path.exists(lock + ".takeover"))
finally:
    os.rename = _real_rename
    shutil.rmtree(tmp, ignore_errors=True)

# (L1d) File gac: con moi -> ben khac dang chiem, nhuong; cu > GUARD_STALE_SECS -> mo coi, chiem duoc
for label, gage, want in (("gac moi", 5, False), ("gac mo coi", lr.GUARD_STALE_SECS + 60, True)):
    tmp = tempfile.mkdtemp(prefix="sun_test_lk_")
    try:
        lock = os.path.join(tmp, lr.LOCK_NAME)
        with open(lock, "w", encoding="utf-8") as f:
            f.write("pid=1 at=2020-01-01T00:00:00\n")
        old = time.time() - lr.LOCK_STALE_SECS - 60
        os.utime(lock, (old, old))
        guard = lock + lr.GUARD_SUFFIX
        open(guard, "w").close()
        os.utime(guard, (time.time() - gage, time.time() - gage))
        tok = lr.acquire_lock(tmp)
        check("L1d %s: chiem=%s (mong %s)" % (label, bool(tok), want), bool(tok) == want)
        if want:
            check("L1d %s: khoa la cua minh, gac da tra" % label,
                  lr.lock_is_mine(tmp, tok) and not os.path.exists(guard))
        else:
            check("L1d %s: khong dung khoa mo coi, khong xoa gac cua ben kia" % label,
                  open(lock).read().startswith("pid=1 ") and os.path.exists(guard))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

# ----------------------------------------------------------------------------- (L3) khoa bi xoa giua chung
tmp = tempfile.mkdtemp(prefix="sun_test_lk_")
try:
    lock = os.path.join(tmp, lr.LOCK_NAME)
    pa = spawn(tmp, 3)                      # A giu khoa ~6s
    for _ in range(100):
        if os.path.exists(lock):
            break
        time.sleep(0.05)
    check("L3 A da tao khoa", os.path.exists(lock))
    time.sleep(0.5)
    os.remove(lock)                          # ben khac xoa khoa cua A
    pc = spawn(tmp, 6)                       # C lay duoc khoa moi, giu ~12s
    oa = collect(pa)
    check("L3 A khong crash khi khoa bi xoa: %s" % oa, oa["err"] is None and oa["locked"] is False)
    c_alive = pc.poll() is None
    check("L3 C van dang chay luc A xong", c_alive)
    check("L3 A (finally) khong duoc go khoa cua C khi C con chay", (not c_alive) or os.path.exists(lock))
    oc = collect(pc)
    check("L3 C xong khong loi: %s" % oc, oc["err"] is None and oc["locked"] is False)
    check("L3 cuoi cung khong con khoa", not os.path.exists(lock))
finally:
    shutil.rmtree(tmp, ignore_errors=True)


# ----------------------------------------------------------------------------- (L2) restore_orphans: ca <db> va <db>_old
def sh(args, **kw):
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          stdin=subprocess.DEVNULL, **kw)


def docker_ok():
    try:
        if sh(["docker", "version", "--format", "{{.Server.Version}}"], timeout=20).returncode != 0:
            return False
        return sh(["docker", "image", "inspect", IMAGE], timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def docker_l2():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_lk_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        r = sh(["docker", "run", "-d", "--name", cname, "-e", "POSTGRES_USER=sun_dw",
                "-e", "POSTGRES_PASSWORD=" + secrets.token_hex(12), "-e", "POSTGRES_DB=sun_dw", IMAGE])
        if r.returncode != 0:
            check("docker run: " + r.stderr.strip(), False)
            return
        for _ in range(60):
            if sh(["docker", "exec", cname, "pg_isready", "-h", "127.0.0.1", "-U", "sun_dw"]).returncode == 0:
                break
            time.sleep(1)
        os.environ.update({"DW_PG_EXEC": "docker exec -i " + cname, "DW_PG_USER": "sun_dw"})
        # <db> rong (hong, vd ai do tao tay / khoi phuc sai), <db>_old co du lieu that da loc
        lr.psql("CREATE DATABASE raw_tms_20260918")
        lr.psql("CREATE DATABASE raw_tms_20260918_old")
        lr.psql("CREATE TABLE t_md_line (id int, i_factory_code varchar(20)); "
                "INSERT INTO t_md_line VALUES (1,'FAC01'),(2,'FAC01'),(3,'FAC01')", "raw_tms_20260918_old")
        with open(os.path.join(tmp, "drive_manifest.json"), "w", encoding="utf-8") as f:
            json.dump({"files": {"TMS": {"name": "TMS_backup_2026-09-18_2210.sql", "id": "idX",
                                         "complete": True}}}, f)
        lr.write_load_manifest(tmp, {"dbs": {"raw_tms_20260918": {
            "status": "ok", "id": "idX", "file": "TMS_backup_2026-09-18_2210.sql", "toc_tables": ["t_md_line"]}}})
        res = lr.run(tmp, sources=("TMS",), keep=3)
        dbs = set(lr.list_dbs())
        print("  ghi nhan L2: run=%s; con DB: %s" % (res, sorted(d for d in dbs if d.startswith("raw_"))))
        check("L2 --check phat hien <db> rong/hong", lr.check(tmp, ("TMS",)) is False)
        check("L2 main --check thoat 1", lr.main(["--dest", tmp, "--check", "--source", "TMS"]) == 1)
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


def restore_env(saved):
    for k, v in saved.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


if docker_ok():
    docker_l2()
else:
    print("BO QUA L2 — khong co docker (hoac khong co image %s)" % IMAGE)

restore_env(_ENV0)
print("%s — %d loi" % ("DAT" if fails == 0 else "CO LOI", fails))
sys.exit(1 if fails else 0)
