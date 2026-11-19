# -*- coding: utf-8 -*-
"""DON1610 (chu SP 16/10): kho giu 2 ban raw, kiem cho trong truoc pg_restore, don container sun_test_* bo lai.

  (A) load_raw: DW_KEEP mac dinh 2 (keep truyen tuong minh van thang).
  (B) load_raw.check_free: disk_usage gia (du / thieu / OSError) -> nap / khong nap, thong diep co so;
      nguon thieu cho -> `loi`, ok=False, load_source khong duoc goi, dong KET QUA co ly do.
  (C) run_all.pick_stale_containers (ham thuan) + quet tinh: moi `docker rm` trong tests/app phai kem -v.

Chay:  python tests/test_don1610.py      (tu thu muc Backend). Khong docker that, khong mang, khong Groq/MES.
Thu muc tam bang tempfile.mkdtemp, xoa qua chinh bien do.
"""
import collections
import io
import json
import os
import re
import shutil
import sys
import tempfile
import time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))

from app.dw import drive_fetch, load_raw as lr  # noqa: E402
import run_all as ra  # noqa: E402

fails = 0
n = 0


def check(name, cond, got=None):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


Usage = collections.namedtuple("Usage", "total used free")
ENV = ("DW_KEEP", "DW_FREE_HE_SO", "DW_FREE_DU_GB", "DW_DISK_PATH")
saved_env = {k: os.environ.get(k) for k in ENV}
for k in ENV:
    os.environ.pop(k, None)
orig = {k: getattr(lr, k) for k in ("restore_orphans", "list_dbs", "rotate", "load_source", "touch_lock")}
orig_du = lr.shutil.disk_usage
orig_read = drive_fetch.read_manifest

GB = 10 ** 9
NAME = "TMS_backup_2026-10-15_2210.sql"


def fake_disk(free_gb=None, err=None, seen=None):
    def du(path):
        if seen is not None:
            seen.append(path)
        if err:
            raise err
        return Usage(500 * GB, 0, int(free_gb * GB))
    return du


tmp = tempfile.mkdtemp(prefix="sun_don1610_")
try:
    # Gia file backup 4 GB khong ton dia that: file thua (sparse)
    with open(os.path.join(tmp, NAME), "wb") as f:
        f.truncate(4 * GB)

    # ------------------------------------------------------------------ (A) DW_KEEP mac dinh 2
    check("A DEFAULT_KEEP = 1 (E300 owner 19/11 GS E641)", lr.DEFAULT_KEEP == 1, lr.DEFAULT_KEEP)
    kept = []
    drive_fetch.read_manifest = lambda d: {}
    lr.restore_orphans = lambda: []
    lr.list_dbs = lambda: []
    lr.rotate = lambda k: kept.append(k) or []
    lr._run_locked(tmp, (), lr.CORE_TABLES, None)
    check("A khong truyen keep, khong DW_KEEP -> xoay vong giu 1", kept == [1], kept)
    os.environ["DW_KEEP"] = "3"
    lr._run_locked(tmp, (), lr.CORE_TABLES, None)
    check("A DW_KEEP=3 van ghi de duoc", kept[-1] == 3, kept)
    os.environ["DW_KEEP"] = "abc"
    lr._run_locked(tmp, (), lr.CORE_TABLES, None)
    check("A DW_KEEP hong -> 1", kept[-1] == 1, kept)
    os.environ.pop("DW_KEEP")
    lr._run_locked(tmp, (), lr.CORE_TABLES, 5)
    check("A keep tuong minh thang mac dinh", kept[-1] == 5, kept)
    names = ["raw_tms_20261013", "raw_tms_20261014", "raw_tms_20261015", "raw_djvn_20261015"]
    check("A pick_drop keep=2 bo ban thu ba", lr.pick_drop(names, 2) == ["raw_tms_20261013"],
          lr.pick_drop(names, 2))

    # ------------------------------------------------------------------ (B) check_free thuan
    # can = 4 GB x 2.5 + 5 = 15 GB
    check("B need_free_gb 4GB", abs(lr.need_free_gb(4 * GB, 2.5, 5) - 15.0) < 1e-9)
    seen = []
    lr.shutil.disk_usage = fake_disk(15.0, seen=seen)
    try:
        lr.check_free(tmp, NAME)
        check("B du dung bang can -> nap", True)
    except lr.LoadError as e:
        check("B du dung bang can -> nap", False, str(e))
    check("B mac dinh kiem o /", seen == ["/"], seen)
    lr.shutil.disk_usage = fake_disk(14.9)
    try:
        lr.check_free(tmp, NAME)
        check("B thieu 0.1 GB -> LoadError", False)
    except lr.LoadError as e:
        msg = str(e)
        check("B thong diep co 'thieu cho trong: con 14.9 GB, can 15.0 GB'",
              "thieu cho trong: con 14.9 GB, can 15.0 GB" in msg, msg)
    lr.shutil.disk_usage = fake_disk(err=OSError(2, "khong co"))
    try:
        lr.check_free(tmp, NAME)
        check("B disk_usage loi -> coi nhu thieu", False)
    except lr.LoadError as e:
        check("B disk_usage loi -> thieu, noi can bao nhieu", "thieu cho trong" in str(e) and "15.0 GB" in str(e),
              str(e))
    lr.shutil.disk_usage = fake_disk(1.0)
    try:
        lr.check_free(tmp, "TMS_backup_2026-10-01_2210.sql")
        check("B file khong con -> bo qua kiem (pg_restore bao file thieu)", True)
    except lr.LoadError as e:
        check("B file khong con -> bo qua kiem (pg_restore bao file thieu)", False, str(e))
    # Bien moi truong: he so / du / duong dan
    seen = []
    os.environ.update(DW_FREE_HE_SO="1", DW_FREE_DU_GB="0", DW_DISK_PATH="/var/lib/docker")
    lr.shutil.disk_usage = fake_disk(4.0, seen=seen)
    try:
        lr.check_free(tmp, NAME)
        check("B DW_FREE_HE_SO=1 DU=0: can 4 GB, con 4 -> nap", True)
    except lr.LoadError as e:
        check("B DW_FREE_HE_SO=1 DU=0: can 4 GB, con 4 -> nap", False, str(e))
    check("B DW_DISK_PATH duoc dung", seen == ["/var/lib/docker"], seen)
    for bad in ("abc", "-1", "nan", "inf", ""):
        os.environ["DW_FREE_HE_SO"] = bad
        check("B DW_FREE_HE_SO=%r -> 2.5" % bad, lr.env_float("DW_FREE_HE_SO", 2.5) == 2.5,
              lr.env_float("DW_FREE_HE_SO", 2.5))
    for k in ENV:
        os.environ.pop(k, None)

    # ------------------------------------------------------------------ (B) luong _run_locked
    drive_fetch.read_manifest = lambda d: {"files": {"TMS": {"name": NAME, "id": "fid1", "complete": True}}}
    loaded = []
    lr.load_source = lambda src, entry, rec, tables=None: loaded.append(src)
    lr.touch_lock = lambda: None
    lr.rotate = lambda k: []
    lr.shutil.disk_usage = fake_disk(10.0)
    res = lr._run_locked(tmp, ("TMS",), lr.CORE_TABLES, None)
    check("B thieu cho -> khong goi pg_restore", loaded == [], loaded)
    check("B thieu cho -> nguon loi, ok False", res["ok"] is False and res["sources"] == {"TMS": "loi"}, res)
    err = (res.get("errors") or {}).get("TMS", "")
    check("B errors co so", "con 10.0 GB, can 15.0 GB" in err, err)
    with open(os.path.join(tmp, lr.LOAD_MANIFEST_NAME), encoding="utf-8") as f:
        lm = json.load(f)
    rec = lm["dbs"].get("raw_tms_20261015") or {}
    check("B manifest status error + loi thieu cho", rec.get("status") == "error"
          and "thieu cho trong" in str(rec.get("error")), rec)
    check("B last_run ok False (job_dem doc)", lm["last_run"]["ok"] is False, lm.get("last_run"))
    lr.shutil.disk_usage = fake_disk(err=PermissionError(13, "cam"))
    res = lr._run_locked(tmp, ("TMS",), lr.CORE_TABLES, None)
    check("B disk_usage loi -> khong nap, loi", loaded == [] and res["sources"] == {"TMS": "loi"}, res)
    lr.shutil.disk_usage = fake_disk(40.0)
    res = lr._run_locked(tmp, ("TMS",), lr.CORE_TABLES, None)
    check("B du cho -> nap", loaded == ["TMS"] and res["sources"] == {"TMS": "nap_xong"} and res["ok"], res)

    # main: dong KET QUA (job_dem chep vao bao-cao.md) noi ly do
    lr.shutil.disk_usage = fake_disk(10.0)
    loaded.clear()
    real_run = lr.run
    lr.run = lambda dest, sources, force=False: lr._run_locked(dest, sources, lr.CORE_TABLES, None, force)
    buf = io.StringIO()
    old_out = sys.stdout
    import logging
    for h in list(logging.root.handlers):
        logging.root.removeHandler(h)
    sys.stdout = buf
    try:
        rc = lr.main(["--dest", tmp, "--source", "TMS"])
    finally:
        sys.stdout = old_out
        lr.run = real_run
        for h in list(logging.root.handlers):
            logging.root.removeHandler(h)
    out = buf.getvalue()
    kq = [ln for ln in out.splitlines() if "KET QUA:" in ln]
    check("B main ma 1", rc == 1, rc)
    check("B dong KET QUA co 'LOI TMS: thieu cho trong: con 10.0 GB, can 15.0 GB'",
          kq and "LOI TMS: thieu cho trong: con 10.0 GB, can 15.0 GB" in kq[-1], kq)
finally:
    for k, v in orig.items():
        setattr(lr, k, v)
    lr.shutil.disk_usage = orig_du
    drive_fetch.read_manifest = orig_read
    for k, v in saved_env.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    shutil.rmtree(tmp)

# ---------------------------------------------------------------------- (C) chon container can don
now = 1_800_000_000.0
M, H = 60, 3600
rows = [
    ("sun_test_a_exited_old", "exited", now - 2 * H),
    ("sun_test_b_exited_new", "exited", now - 5 * M),
    ("sun_test_c_created_old", "created", now - 40 * M),
    ("sun_test_d_dead_old", "dead", now - 31 * M),
    ("sun_test_e_running_new", "running", now - 20 * M),
    ("sun_test_f_running_old", "running", now - 4 * H),
    ("sun_test_g_running_2h59", "running", now - (3 * H - 60)),
    ("sun_test_eval_x", "exited", now - 10 * H),
    ("sun_test_evalproxy", "running", now - 10 * H),
    ("sun_dw", "exited", now - 10 * H),
    ("sun_backend", "running", now - 10 * H),
    ("khac_sun_test_z", "exited", now - 10 * H),
    ("sun_test_h_removing", "removing", now - 10 * H),
    ("sun_test_i_khong_ro_tuoi", "exited", None),
    ("sun_test_j_paused_old", "paused", now - 5 * H),
    ("sun_test_k_restarting_old", "Restarting", now - 5 * H),
    ("sun_test_l_tuoi_bool", "exited", True),
    ("sun_test_m_tuoi_nan", "exited", float("nan")),
    ("sun_test_n_tuong_lai", "exited", now + 5 * H),
    ("thieu_cot",),
    None,
    (123, "exited", now - 10 * H),
]
got = ra.pick_stale_containers(rows, now)
want = ["sun_test_a_exited_old", "sun_test_c_created_old", "sun_test_d_dead_old", "sun_test_f_running_old",
        "sun_test_j_paused_old", "sun_test_k_restarting_old"]
check("C chon dung container can don", got == want, got)
check("C khong bao gio cham ten khong co tien to", all(x.startswith("sun_test_") for x in got), got)
check("C khong cham sun_test_eval*", not any(x.startswith("sun_test_eval") for x in got), got)
check("C rong -> rong", ra.pick_stale_containers([], now) == [])
check("C trung ten -> mot lan", ra.pick_stale_containers([rows[0], rows[0]], now) == ["sun_test_a_exited_old"])
check("C _parse_docker_time dang docker ps",
      ra._parse_docker_time("2026-10-16 08:46:00 +0700 +07") ==
      ra._parse_docker_time("2026-10-16 01:46:00 +0000 UTC"), ra._parse_docker_time("2026-10-16 08:46:00 +0700 +07"))
check("C _parse_docker_time sai dang -> None", ra._parse_docker_time("hom qua") is None)
check("C ngưỡng mac dinh 30 phut / 3 gio", (ra.DON_DUNG_PHUT, ra.DON_CHAY_GIO) == (30, 3))

# _don_container_cu: chi `docker rm -fv` dung ten da chon, khong hoi duoc Docker -> khong lam gi
calls = []
real_sp_run = ra.subprocess.run
real_rows = ra._sun_test_rows


class P:
    returncode = 0
    stdout = ""


try:
    ra._sun_test_rows = lambda: [("sun_test_q", "exited", time.time() - 2 * H),
                                 ("sun_test_r", "running", time.time() - 60), ("sun_dw", "exited", 0.0)]
    ra.subprocess.run = lambda args, **kw: calls.append(list(args)) or P()
    buf = io.StringIO()
    old_out, sys.stdout = sys.stdout, buf
    try:
        done = ra._don_container_cu()
    finally:
        sys.stdout = old_out
    check("C _don_container_cu chi rm -fv sun_test_q", calls == [["docker", "rm", "-fv", "sun_test_q"]], calls)
    check("C _don_container_cu tra ten da don", done == ["sun_test_q"], done)
    calls.clear()
    ra._sun_test_rows = lambda: None
    check("C khong hoi duoc Docker -> khong goi gi", ra._don_container_cu() == [] and calls == [], calls)
finally:
    ra.subprocess.run = real_sp_run
    ra._sun_test_rows = real_rows

# main goi don dau + cuoi luot
src_main = open(os.path.join(BACKEND, "tests", "run_all.py"), encoding="utf-8").read()
body = src_main[src_main.index("def main()"):]
check("C main don dau va cuoi luot", body.count("_don_container_cu()") == 2, body.count("_don_container_cu()"))

# Quet tinh: moi lenh `docker rm` trong code (khong tinh chu thich/docstring mo ta) phai kem -v
RM_RX = re.compile(r"""["']rm["']\s*,\s*["']-f["']\s*,\s*([^\]\n]*)""")
SHELL_RX = re.compile(r"docker rm -f(?!v)(?! -v)")
bad = []
for root in (os.path.join(BACKEND, "tests"), os.path.join(BACKEND, "app")):
    for dp, _, fs in os.walk(root):
        for fn in fs:
            if not fn.endswith(".py") or fn == "test_don1610.py":
                continue
            p = os.path.join(dp, fn)
            with open(p, encoding="utf-8", errors="replace") as f:
                s = f.read()
            for m in RM_RX.finditer(s):
                if not re.match(r"""["']-v["']""", m.group(1).strip()):
                    bad.append("%s:%d" % (os.path.relpath(p, BACKEND), s.count("\n", 0, m.start()) + 1))
            for m in SHELL_RX.finditer(s):
                bad.append("%s:%d" % (os.path.relpath(p, BACKEND), s.count("\n", 0, m.start()) + 1))
check("C moi docker rm -f trong tests/app kem -v (khong de volume an danh)", not bad, bad)

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
