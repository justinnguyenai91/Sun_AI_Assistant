# -*- coding: utf-8 -*-
"""B05a — kiem thu doc lap (sun-tester): don_dep / job_dem / chup_api voi dau vao co tinh lam hong.

Moi file/thu muc nam trong MOT thu muc tempfile.mkdtemp() (bien ROOT), xoa qua dung bien do o cuoi.
Khong Docker, khong sun_dw, khong MES that (httpx.MockTransport), khong Groq, khong dung toi _data/ that.
Chay: python tests/test_tester_b05.py (tu thu muc Backend).
"""
import datetime as dt
import io
import json
import os
import shutil
import stat
import sys
import tempfile
import threading
import time

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx  # noqa: E402

from app.dw import chup_api as cu  # noqa: E402
from app.dw import check_api as ca  # noqa: E402
from app.dw import don_dep as dd  # noqa: E402
from app.dw import job_dem as jd  # noqa: E402

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


ROOT = tempfile.mkdtemp(prefix="sun_test_tester_b05_")
_seq = [0]


def fresh(tag):
    _seq[0] += 1
    p = os.path.join(ROOT, "%02d_%s" % (_seq[0], tag))
    os.makedirs(p)
    return p


def touch(d, name, size=7):
    with open(os.path.join(d, name), "w") as f:
        f.write("x" * size)


def manifests(d, drive=None, dbs=None, raw_drive=None, raw_load=None, last="nap_xong"):
    # last: load_raw last_run.sources cua moi nha may trong drive (vong 3: don_dep chi xoa khi lan nap gan nhat OK)
    with open(os.path.join(d, "drive_manifest.json"), "w") as f:
        if raw_drive is not None:
            f.write(raw_drive)
        else:
            json.dump({"files": {k: {"name": v, "complete": True} for k, v in (drive or {}).items()}}, f)
    with open(os.path.join(d, "load_manifest.json"), "w") as f:
        if raw_load is not None:
            f.write(raw_load)
        else:
            json.dump({"dbs": {"db_%d" % i: {"status": st, "file": fn} for i, (fn, st) in enumerate(dbs or [])},
                       "last_run": {"ok": True, "sources": {k: last for k in (drive or {})}}}, f)


def quiet(_):
    pass


T = ["TMS_backup_2026-09-%02d_2210.sql" % d for d in (18, 20, 24, 25)]
D = ["DJVN_backup_2026-09-%02d_2230.sql" % d for d in (19, 20, 25)]

try:
    # ======================================================================== don_dep
    # (1) ranh gioi nam: 31 dem truoc 01/01 bi xoa, 30 dem giu; ngay khong co that (29/02 nam thuong) khong dung
    logs = fresh("log_nam")
    names = ["2026-12-01.log", "2026-12-02.log", "2026-12-31.log", "2027-01-01.log", "2027-02-29.log",
             "2025-02-29.log", "2024-02-29.log"]
    for x in names:
        touch(logs, x)
    got = sorted(os.path.basename(p) for p in dd.pick_logs(logs, dt.date(2027, 1, 1)))
    check("log ranh gioi nam 01/01/2027: xoa 2026-12-01 + 2024-02-29, giu 12-02/12-31/01-01, bo ngay ao (%s)" % got,
          got == ["2024-02-29.log", "2026-12-01.log"])

    # (2) ten log gan dung + symlink tro ra ngoai + thu muc trung ten: khong bao gio xoa, dich symlink nguyen ven
    logs = fresh("log_la")
    outside = fresh("ngoai_log")
    touch(outside, "quan_trong.txt")
    near = ["2026-08-01.LOG", "2026-08-01.log.gz", "2026-08-01.log.1", " 2026-08-01.log", "2026-08-01.log ",
            "2026-08-01.jsonl", "2026-8-01.log", "2026-08-0１.log", "bao-cao.md", "job_dem.lock", "x2026-08-01.log"]
    for x in near:
        touch(logs, x)
    os.makedirs(os.path.join(logs, "2026-07-01.log"))
    os.symlink(os.path.join(outside, "quan_trong.txt"), os.path.join(logs, "2026-07-02.log"))
    before = sorted(os.listdir(logs))
    rc = dd.run(fresh("dest_rong"), logs, dt.date(2026, 9, 26), out=quiet)
    check("log ten gan dung / .jsonl / thu muc / symlink khong bi xoa (rc %s)" % rc,
          rc == 0 and sorted(os.listdir(logs)) == before and os.path.exists(os.path.join(outside, "quan_trong.txt")))

    # (3) backup: symlink ten dung mau tro toi backup that o thu muc KHAC -> ca symlink lan dich deu con
    dest = fresh("bk_symlink")
    other = fresh("bk_ngoai")
    touch(other, "TMS_backup_2026-01-01_0000.sql")
    for x in T:
        touch(dest, x)
    os.symlink(os.path.join(other, "TMS_backup_2026-01-01_0000.sql"), os.path.join(dest, "TMS_backup_2026-01-01_0000.sql"))
    manifests(dest, drive={"TMS": T[3]}, dbs=[(T[3], "ok")])
    rc = dd.run(dest, fresh("l"), dt.date(2026, 9, 26), out=quiet)
    left = set(os.listdir(dest))
    check("symlink trung mau khong bi xoa, dich ngoai dest nguyen; xoa moi TMS da nap (%s)" % sorted(left),
          rc == 0 and "TMS_backup_2026-01-01_0000.sql" in left
          and os.path.exists(os.path.join(other, "TMS_backup_2026-01-01_0000.sql")) and not set(T) & left)

    # (4) ten gan dung: .sql.gz, nha may khac (FAC01/DJVN1/djvn), gio 2400 / 2260 -> khong dung
    dest = fresh("bk_gan_dung")
    near = ["TMS_backup_2026-09-01_2210.sql.gz", "FAC01_backup_2026-09-01_2210.sql", "DJVN1_backup_2026-09-01_2230.sql",
            "djvn_backup_2026-09-01_2230.sql", "Djvn_backup_2026-09-01_2230.sql", "TMS_backup_2026-09-01_2400.sql",
            "TMS_backup_2026-09-01_2260.sql", "TMS_backup_2026-09-01_2210.sql.part", "TMS_Backup_2026-09-01_2210.sql",
            "TMS_backup_2026-09-01_2210_copy.sql", "TMS_backup_2026-09-01_2210 (1).sql"]
    for x in near + T:
        touch(dest, x)
    manifests(dest, drive={"TMS": T[3]}, dbs=[(T[3], "ok")])
    rc = dd.run(dest, fresh("l"), dt.date(2026, 9, 26), out=quiet)
    left = set(os.listdir(dest))
    check("ten gan dung (.gz, FAC01, DJVN1, djvn, 2400, 2260, (1)) khong bi xoa (%s)" % sorted(set(near) - left),
          rc == 0 and set(near) <= left)

    # (5) ngay trong ten lech mtime: chon theo TEN, khong theo mtime
    dest = fresh("bk_mtime")
    for i, x in enumerate(T):
        touch(dest, x)
        # file ten moi nhat co mtime cu nhat
        t0 = time.time() - (i + 1) * 86400 * 10
        os.utime(os.path.join(dest, x), (t0, t0))
    manifests(dest, drive={"TMS": T[1]}, dbs=[(T[1], "ok")])
    got = sorted(os.path.basename(p) for p in dd.pick_backups(dest, out=quiet))
    check("mtime nguoc voi ten -> xoa <= ban da nap THEO TEN, giu 2 ban moi hon (%s)" % got, got == [T[0], T[1]])

    # (6) manifest hong: JSON loi / la thu muc / name kieu list -> khong xoa gi, khong crash
    for tag, kw in (("json_loi", {"raw_drive": "{khong phai json", "raw_load": "[1,2"}),
                    ("drive_null", {"raw_drive": "null", "raw_load": "null"}),
                    ("chi_load_hong", {"drive": {"TMS": T[3]}, "raw_load": "{\"dbs\": [1]}"})):
        dest = fresh("bk_" + tag)
        for x in T:
            touch(dest, x)
        manifests(dest, **kw)
        before = sorted(os.listdir(dest))
        rc = dd.run(dest, fresh("l"), dt.date(2026, 9, 26), out=quiet)
        check("manifest hong (%s) -> khong xoa gi, ma 0" % tag, rc == 0 and sorted(os.listdir(dest)) == before)
    dest = fresh("bk_manifest_dir")
    for x in T:
        touch(dest, x)
    os.makedirs(os.path.join(dest, "drive_manifest.json"))
    os.makedirs(os.path.join(dest, "load_manifest.json"))
    before = sorted(os.listdir(dest))
    try:
        rc = dd.run(dest, fresh("l"), dt.date(2026, 9, 26), out=quiet)
        crash = None
    except Exception as e:  # noqa: BLE001
        rc, crash = None, e
    check("manifest la thu muc -> khong xoa gi (rc %s, loi %r)" % (rc, crash), sorted(os.listdir(dest)) == before)

    dest = fresh("bk_name_list")
    for x in T:
        touch(dest, x)
    with open(os.path.join(dest, "drive_manifest.json"), "w") as f:
        json.dump({"files": {"TMS": {"name": [T[3]], "complete": True}}}, f)
    with open(os.path.join(dest, "load_manifest.json"), "w") as f:
        json.dump({"dbs": {"a": {"status": "ok", "file": T[3]}}}, f)
    before = sorted(os.listdir(dest))
    try:
        rc = dd.run(dest, fresh("l"), dt.date(2026, 9, 26), out=quiet)
        crash = None
    except Exception as e:  # noqa: BLE001
        rc, crash = None, e
    check("drive_manifest name la list -> khong xoa gi (rc %s, loi %r)" % (rc, crash),
          sorted(os.listdir(dest)) == before)
    check("drive_manifest name la list -> khong nem ngoai le (ma != 0 van chap nhan duoc) (%r)" % crash, crash is None)

    # (6b) name kieu so / dict o TMS -> bo qua TMS kem CANH BAO; DJVN hop le van duoc don
    for bad in (123, {"x": 1}):
        dest = fresh("bk_name_la")
        for x in T + D:
            touch(dest, x)
        with open(os.path.join(dest, "drive_manifest.json"), "w") as f:
            json.dump({"files": {"TMS": {"name": bad, "complete": True}, "DJVN": {"name": D[2], "complete": True}}}, f)
        with open(os.path.join(dest, "load_manifest.json"), "w") as f:
            json.dump({"dbs": {"a": {"status": "ok", "file": T[3]}, "b": {"status": "ok", "file": D[2]}},
                       "last_run": {"sources": {"TMS": "nap_xong", "DJVN": "nap_xong"}}}, f)
        lines = []
        try:
            rc = dd.run(dest, fresh("l"), dt.date(2026, 9, 26), out=lines.append)
            crash = None
        except Exception as e:  # noqa: BLE001
            rc, crash = None, e
        left = set(os.listdir(dest))
        check("drive_manifest TMS name=%r -> giu het TMS + CANH BAO, DJVN xoa het (rc %s, loi %r, %s)"
              % (bad, rc, crash, sorted(left)),
              crash is None and rc == 0 and set(T) <= left and not set(D) & left
              and any("CANH BAO" in x and "TMS" in x for x in lines))

    # (7) ban moi nhat chua nap OK (status loi / cu_bo_qua / khong co) -> khong xoa gi cua nha may do; nha may kia van don
    for st in ("loi", "dang_nap", None):
        dest = fresh("bk_chua_nap")
        for x in T + D:
            touch(dest, x)
        dbs = [(T[2], "ok"), (D[2], "ok")] + ([(T[3], st)] if st else [])
        manifests(dest, drive={"TMS": T[3], "DJVN": D[2]}, dbs=dbs)
        rc = dd.run(dest, fresh("l"), dt.date(2026, 9, 26), out=quiet)
        left = set(os.listdir(dest))
        check("TMS moi nhat status=%s -> giu moi TMS; DJVN van xoa het (%s)" % (st, sorted(left)),
              rc == 0 and set(T) <= left and not set(D) & left)

    # (8) drive_manifest khong co nha may (chi DJVN) -> TMS giu het
    dest = fresh("bk_thieu_nm")
    for x in T + D:
        touch(dest, x)
    manifests(dest, drive={"DJVN": D[2]}, dbs=[(D[2], "ok"), (T[3], "ok")])
    rc = dd.run(dest, fresh("l"), dt.date(2026, 9, 26), out=quiet)
    left = set(os.listdir(dest))
    check("drive_manifest thieu TMS -> giu het TMS (%s)" % sorted(left), rc == 0 and set(T) <= left
          and not set(D) & left)

    # (9) vong 3 (bo keep): ban moi hon ban da nap (dat tay / chua nap) khong bao gio bi chon
    dest = fresh("bk_moi_hon")
    for x in T:
        touch(dest, x)
    manifests(dest, drive={"TMS": T[2]}, dbs=[(T[2], "ok")])
    got = sorted(os.path.basename(p) for p in dd.pick_backups(dest, out=quiet))
    check("ban moi hon ban da nap -> giu (%s)" % got, got == sorted(T[:3]))

    # (10) file khong xoa duoc (thu muc chi doc) -> ma 1, dong KET QUA CO LOI, file con nguyen
    dest = fresh("bk_ro")
    for x in T:
        touch(dest, x)
    manifests(dest, drive={"TMS": T[3]}, dbs=[(T[3], "ok")])
    os.chmod(dest, stat.S_IRUSR | stat.S_IXUSR)
    lines = []
    try:
        rc = dd.run(dest, fresh("l"), dt.date(2026, 9, 26), out=lines.append)
    finally:
        os.chmod(dest, stat.S_IRWXU)
    left = set(os.listdir(dest))
    if os.geteuid() != 0:
        check("thu muc chi doc -> ma 1 + KET QUA CO LOI, file con (%s)" % lines[-1:],
              rc == 1 and "CO LOI" in lines[-1] and set(T) <= left)

    # (11) dest tuong doi -> giong tuyet doi; dest '/' chi liet ke (pick, khong xoa) -> khong chon gi
    dest = fresh("bk_tuong_doi")
    for x in T:
        touch(dest, x)
    manifests(dest, drive={"TMS": T[3]}, dbs=[(T[3], "ok")])
    cwd = os.getcwd()
    os.chdir(os.path.dirname(dest))
    try:
        drop = dd.pick_backups(os.path.basename(dest), out=quiet)
    finally:
        os.chdir(cwd)
    got = sorted(os.path.basename(p) for p in drop)
    check("dest tuong doi -> chon moi TMS, duong dan tuyet doi (%s)" % got, got == sorted(T)
          and all(os.path.isabs(p) and os.path.dirname(p) == dest for p in drop))
    got = dd.pick_backups("/", out=quiet)
    check("dest '/' -> khong chon file nao (%s)" % got, got == [])

    # (12) vong 3 (chu san pham 26/09): load_manifest giu DW_KEEP=3 DB tro 3 file -> van xoa ca 3 file (DB con)
    dest = fresh("bk_dwkeep3")
    for x in T:
        touch(dest, x)
    manifests(dest, drive={"TMS": T[3]}, dbs=[(T[1], "ok"), (T[2], "ok"), (T[3], "ok")])
    got = sorted(os.path.basename(p) for p in dd.pick_backups(dest, out=quiet))
    check("DW_KEEP=3: file load_manifest tro toi van bi xoa (khong giu backup) (%s)" % got, got == sorted(T))

    # ======================================================================== job_dem
    # (13) .env.dw_reader chua DW_BACKUP_DIR (tuong doi / '/') khong duoc de len DW_BACKUP_DIR tuyet doi cua job
    d = fresh("env_reader")
    reader = os.path.join(d, "env_dw_reader")
    with open(reader, "w") as f:
        f.write("DW_READER_PASSWORD=abc\nDW_BACKUP_DIR=/\n")
    saved = os.environ.pop("DW_BACKUP_DIR", None)
    try:
        env = jd.step_env(os.path.join(d, "backups"), reader, out=quiet)
    finally:
        if saved is not None:
            os.environ["DW_BACKUP_DIR"] = saved
    check("step_env: DW_BACKUP_DIR trong .env.dw_reader khong de len dest tuyet doi cua job (%r)"
          % env.get("DW_BACKUP_DIR"), env.get("DW_BACKUP_DIR") == os.path.abspath(os.path.join(d, "backups")))

    # (13b) file reader chi duoc cap DW_READER_PASSWORD: khoa khac bo qua, log ghi TEN khong ghi gia tri
    with open(reader, "w") as f:
        f.write("DW_READER_PASSWORD=mk-bi-mat\nDW_PG_EXEC=rm-gia-tri-bi-mat\nPATH=/khong\n")
    saved = {k: os.environ.pop(k, None) for k in ("DW_READER_PASSWORD", "DW_PG_EXEC")}
    lines = []
    try:
        env = jd.step_env(os.path.join(d, "backups"), reader, out=lines.append)
    finally:
        for k, v in saved.items():
            if v is not None:
                os.environ[k] = v
    txt = "\n".join(lines)
    check("step_env: chi nap DW_READER_PASSWORD, bo DW_PG_EXEC/PATH (%r)" % lines,
          env.get("DW_READER_PASSWORD") == "mk-bi-mat" and "DW_PG_EXEC" not in env
          and env.get("PATH") == os.environ.get("PATH"))
    check("step_env: log ghi ten khoa bi bo, khong ghi gia tri (%r)" % lines,
          "DW_PG_EXEC" in txt and "PATH" in txt and "CANH BAO" in txt
          and "rm-gia-tri-bi-mat" not in txt and "mk-bi-mat" not in txt)

    # Script buoc gia: don_dep = module that; cac buoc khac ngu/thoat theo cau hinh
    FAKE = r'''
import json, os, sys, time
mod = sys.argv[2].rsplit(".", 1)[-1]
name = mod + ("_check" if "--check" in sys.argv[3:] else "")
cfg = json.loads(os.environ["JOB_GIA_B05T"])
with open(cfg["vet"], "a") as f:
    f.write(name + "\n")
if name == "don_dep" and cfg.get("don_that"):
    os.execv(sys.executable, [sys.executable, "-m", "app.dw.don_dep"] + sys.argv[3:])
time.sleep(cfg.get("ngu", {}).get(name, 0))
if name in cfg.get("tu_giet", []):
    os.kill(os.getpid(), 9)
print("KET QUA: gia " + name)
sys.exit(cfg.get("ma", {}).get(name, 0))
'''

    class Job:
        def __init__(self, tag):
            self.root = fresh(tag)
            self.dest = os.path.join(self.root, "backups")
            self.logs = os.path.join(self.root, "job_dem")
            os.makedirs(self.dest)
            fake = os.path.join(self.root, "gia.py")
            with open(fake, "w") as f:
                f.write(FAKE)
            self.py = os.path.join(self.root, "python_gia")
            with open(self.py, "w") as f:
                f.write("#!/bin/sh\nexec %s %s \"$@\"\n" % (sys.executable, fake))
            os.chmod(self.py, 0o755)
            self.vet = os.path.join(self.root, "vet.txt")
            self.reader = os.path.join(self.root, "khong_co_reader")

        def run(self, now=dt.datetime(2026, 9, 26, 1, 30, tzinfo=jd.VN), chup=None, **cfg):
            cfg["vet"] = self.vet
            os.environ["JOB_GIA_B05T"] = json.dumps(cfg)
            lines = []
            rc = jd.run(self.logs, self.dest, chup, self.reader, python=self.py, out=lines.append, now=now)
            return rc, lines

        def steps(self):
            if not os.path.exists(self.vet):
                return []
            with open(self.vet) as f:
                return [x.strip() for x in f if x.strip()]

    def seed(dest):
        for x in T + D:
            touch(dest, x)
        manifests(dest, drive={"TMS": T[3], "DJVN": D[2]}, dbs=[(T[3], "ok"), (D[2], "ok")])

    # (14) don_dep hong (dest chi doc) -> job dung o don_dep, ma 1, chup_api/check_api khong chay
    j = Job("job_don_hong")
    seed(j.dest)
    os.chmod(j.dest, stat.S_IRUSR | stat.S_IXUSR)
    try:
        rc, lines = j.run(chup=True, don_that=True)
    finally:
        os.chmod(j.dest, stat.S_IRWXU)
    if os.geteuid() != 0:
        st = j.steps()
        check("don_dep khong xoa duoc -> job ma 1, dung, khong chup/check_api (%s | %s)" % (st[-2:], lines[-1:]),
              rc == 1 and st[-1] == "don_dep" and "chup_api" not in st and "check_api" not in st
              and "HONG" in lines[-1])

    # (15) buoc bi giet bang tin hieu (ma am) -> job dung, don_dep khong chay, khong file nao mat
    j = Job("job_tu_giet")
    seed(j.dest)
    before = sorted(os.listdir(j.dest))
    rc, lines = j.run(chup=True, don_that=True, tu_giet=["build_sun_core_check"])
    st = j.steps()
    check("build_sun_core --check bi SIGKILL -> ma 1, don_dep khong chay, khong xoa (%s | %s)" % (st[-1:], lines[-1:]),
          rc == 1 and "don_dep" not in st and sorted(os.listdir(j.dest)) == before)

    # (16) quá gio buoc (STEP_TIMEOUT) -> giet buoc, dung, khong don
    j = Job("job_qua_gio")
    seed(j.dest)
    before = sorted(os.listdir(j.dest))
    old = (jd.HEARTBEAT, jd.STEP_TIMEOUT)
    jd.HEARTBEAT, jd.STEP_TIMEOUT = 0.3, 1
    try:
        t0 = time.time()
        rc, lines = j.run(chup=True, don_that=True, ngu={"build_core": 30})
        took = time.time() - t0
    finally:
        jd.HEARTBEAT, jd.STEP_TIMEOUT = old
    st = j.steps()
    check("buoc treo qua STEP_TIMEOUT -> bi giet (%.1f s), ma 1, don_dep khong chay, khong xoa (%s)" % (took, lines[-1:]),
          rc == 1 and took < 20 and "don_dep" not in st and sorted(os.listdir(j.dest)) == before)

    # (17) heartbeat: buoc dai hon LOCK_STALE_SECS van giu khoa moi -> job thu hai ma 3, khong chiem
    j = Job("job_heartbeat")
    old = (jd.HEARTBEAT, jd.LOCK_STALE_SECS)
    jd.HEARTBEAT, jd.LOCK_STALE_SECS = 0.3, 2
    res = {}
    try:
        th = threading.Thread(target=lambda: res.update(first=j.run(chup=False, ngu={"build_core": 5})))
        th.start()
        time.sleep(3.5)  # > LOCK_STALE_SECS ke tu luc tao khoa
        lines2 = []
        rc2 = jd.run(j.logs, j.dest, False, j.reader, python=j.py, out=lines2.append,
                     now=dt.datetime(2026, 9, 26, 1, 30, tzinfo=jd.VN))
        th.join(60)
    finally:
        jd.HEARTBEAT, jd.LOCK_STALE_SECS = old
    check("heartbeat giu khoa moi khi buoc > LOCK_STALE -> job 2 ma 3 (%s), job 1 ma 0 (%s)"
          % (rc2, res.get("first", (None,))[0]), rc2 == jd.EXIT_LOCKED and res.get("first", (None,))[0] == 0)
    check("sau job: khoa da go", not os.path.exists(os.path.join(j.logs, jd.LOCK_NAME)))

    # (18) khoa cua ben khac mo coi (mtime cu) nhung noi dung rong -> chiem duoc, chay du
    j = Job("job_khoa_rong")
    os.makedirs(j.logs)
    lock = os.path.join(j.logs, jd.LOCK_NAME)
    open(lock, "w").close()
    t_old = time.time() - jd.LOCK_STALE_SECS - 5
    os.utime(lock, (t_old, t_old))
    rc, lines = j.run(chup=False)
    check("khoa rong mo coi -> chiem, du (%s)" % lines[-1:], rc == 0 and not os.path.exists(lock))

    # (19) ranh gioi Chu nhat gio VN: Thu Bay 23:59 VN khong chup; Thu Bay 17:00 UTC (= CN 00:00 VN) chup
    for now, want in ((dt.datetime(2026, 9, 26, 23, 59, tzinfo=jd.VN), False),
                      (dt.datetime(2026, 9, 26, 17, 0, tzinfo=dt.timezone.utc), True),
                      (dt.datetime(2026, 9, 27, 16, 59, tzinfo=dt.timezone.utc), True),
                      (dt.datetime(2026, 9, 27, 17, 0, tzinfo=dt.timezone.utc), False)):
        j = Job("job_cn")
        rc, lines = j.run(now=now, chup=None)
        check("now=%s -> chup %s (%s)" % (now.isoformat(), want, j.steps()),
              rc == 0 and ("chup_api" in j.steps()) == want)

    # (20) log job theo ngay VN: 31/12 18:30 UTC = 01/01 01:30 VN -> 2027-01-01.log, don_dep --hom-nay 2027-01-01
    j = Job("job_nam_moi")
    rc, lines = j.run(now=dt.datetime(2026, 12, 31, 18, 30, tzinfo=dt.timezone.utc), chup=False)
    check("31/12 18:30 UTC -> log 2027-01-01.log (%s)" % sorted(os.listdir(j.logs)),
          rc == 0 and "2027-01-01.log" in os.listdir(j.logs) and "2027-01-01.jsonl" in os.listdir(j.logs))

    # ======================================================================== chup_api
    ENV = {"MES_FACTORY_BASE_URLS": json.dumps({"FAC01": "http://mes-tms.gia:9082", "DJVN1": "http://mes-djvn.gia:9083"}),
           "EXTERNAL_API_TOKEN": "tok-gia"}
    NOW = dt.datetime(2026, 9, 27, 1, 30)

    def mk_client(pages_for=None, fail=None):
        calls = []

        def handler(req):
            calls.append(str(req.url))
            page = int(req.url.params.get("page", "0"))
            if fail and fail(req, page):
                return httpx.Response(500, text="loi gia")
            tp = (pages_for or (lambda r: 1))(req)
            return httpx.Response(200, json={"data": {"content": [], "number": page, "totalPages": tp}})
        return httpx.Client(transport=httpx.MockTransport(handler)), calls

    def dirs(root):
        out = {}
        for f in ca.FOLDERS:
            p = os.path.join(root, f)
            out[f] = sorted(os.listdir(p)) if os.path.isdir(p) else []
        return out

    # (21) tran 0 / am -> khong goi luot nao, khong doi ten, ma 1
    for tran in (0, -5):
        root = fresh("chup_tran")
        c, calls = mk_client()
        rc = cu.run(root, client=c, env=ENV, now=NOW, max_calls=tran, out=quiet)
        ds = dirs(root)
        check("--tran %d -> 0 luot, ma 1, khong co thu muc ngay (%s)" % (tran, ds),
              rc == 1 and not calls and not any(x == "2026-09-27" for v in ds.values() for x in v))

    # (22) vua dung tran (nang tran len 25 khong duoc) -> du; mot luot hon -> TMS/DJVN khong doi ten
    n_req = len(ca.YEU_CAU_CHUP)
    extra = cu.MAX_CALLS - n_req  # trang them cho yeu cau dau tien
    root = fresh("chup_vua_tran")
    first = ca.YEU_CAU_CHUP[0]
    c, calls = mk_client(pages_for=lambda r: (1 + extra) if r.url.path.endswith(first.path) and "mes-tms" in str(r.url)
                         else 1)
    rc = cu.run(root, client=c, env=ENV, now=NOW, max_calls=999, out=quiet)
    check("dung %d luot = tran -> ma 0 (%d luot)" % (cu.MAX_CALLS, len(calls)), rc == 0 and len(calls) == cu.MAX_CALLS)
    root = fresh("chup_qua_tran")
    c, calls = mk_client(pages_for=lambda r: (2 + extra) if r.url.path.endswith(first.path) and "mes-tms" in str(r.url)
                         else 1)
    rc = cu.run(root, client=c, env=ENV, now=NOW, max_calls=999, out=quiet)
    ds = dirs(root)
    # TMS = 13 + 9 = 22 luot (du, doi ten); DJVN luot thu 4 vuot tran -> khong doi ten
    check("tran + 1 -> ma 1, dung o %d luot, TMS du doi ten, DJVN chi .tmp (%s)" % (len(calls), ds),
          rc == 1 and len(calls) == cu.MAX_CALLS and ds["TMS"] == ["2026-09-27"]
          and all(x.startswith(".") for x in ds["DJVN"]))

    # (23) trang cuoi cua yeu cau cuoi DJVN loi -> DJVN khong doi ten, TMS doi ten; check_api doc chi TMS
    root = fresh("chup_loi_cuoi")
    last = [y for y in ca.YEU_CAU_CHUP if y.folder == "DJVN"][-1]
    c, calls = mk_client(pages_for=lambda r: 2 if r.url.path.endswith(last.path) and "mes-djvn" in str(r.url) else 1,
                         fail=lambda r, p: p == 1 and r.url.path.endswith(last.path) and "mes-djvn" in str(r.url))
    rc = cu.run(root, client=c, env=ENV, now=NOW, out=quiet)
    ds = dirs(root)
    check("trang cuoi DJVN loi -> ma 1, TMS=2026-09-27, DJVN chi co .tmp (%s)" % ds,
          rc == 1 and ds["TMS"] == ["2026-09-27"] and len(ds["DJVN"]) == 1 and ds["DJVN"][0].startswith(".2026-09-27.")
          and ds["DJVN"][0].endswith(".tmp"))

    # (25) <ngay> da ton tai dang FILE (khong phai thu muc) -> khong de len, dung <ngay>T<HHMM>
    root = fresh("chup_ngay_la_file")
    os.makedirs(os.path.join(root, "TMS"))
    touch(os.path.join(root, "TMS"), "2026-09-27")
    c, calls = mk_client()
    rc = cu.run(root, client=c, env=ENV, now=NOW, out=quiet)
    ds = dirs(root)
    check("<ngay> la file -> TMS doi ten 2026-09-27T0130, file cu nguyen (%s)" % ds,
          rc == 0 and "2026-09-27T0130" in ds["TMS"] and os.path.isfile(os.path.join(root, "TMS", "2026-09-27")))

    # (26) ten thu muc theo ngay VN: 26/09 18:30 UTC (may 113) = 27/09 01:30 VN -> 2026-09-27, khop log job_dem
    root = fresh("chup_gio_vn")
    c, calls = mk_client()
    rc = cu.run(root, client=c, env=ENV, now=dt.datetime(2026, 9, 26, 18, 30, tzinfo=dt.timezone.utc), out=quiet)
    ds = dirs(root)
    check("now 26/09 18:30 UTC -> thu muc 2026-09-27 (%s)" % ds,
          rc == 0 and ds["TMS"] == ["2026-09-27"] and ds["DJVN"] == ["2026-09-27"])
    # now=None: gio mac dinh phai co mui gio VN (khong phai gio may)
    got = []
    real_final = cu._final_dir
    cu._final_dir = lambda parent, now: got.append(now) or real_final(parent, now)
    try:
        c, calls = mk_client()
        rc = cu.run(fresh("chup_gio_mac_dinh"), client=c, env=ENV, out=quiet)
    finally:
        cu._final_dir = real_final
    want = dt.datetime.now(dt.timezone(dt.timedelta(hours=7))).date()
    check("now=None -> datetime co mui gio +07 (%s)" % got[:1],
          rc == 0 and got and got[0].utcoffset() == dt.timedelta(hours=7)
          and abs((got[0].date() - want).days) <= 1)

    # (27) base URL thieu scheme / scheme la -> ma 2 thieu cau hinh, 0 luot, khong traceback, khong tao thu muc
    for bad in ("mes-tms.gia:9082", "//mes-tms.gia:9082", "ftp://mes-tms.gia", "http://", "mes-tms.gia"):
        root = fresh("chup_url_la")
        c, calls = mk_client()
        lines = []
        try:
            rc = cu.run(root, client=c, env={"MES_FACTORY_BASE_URLS": json.dumps(
                {"FAC01": bad, "DJVN1": "http://mes-djvn.gia:9083"}), "EXTERNAL_API_TOKEN": "tok-gia"},
                now=NOW, out=lines.append)
            crash = None
        except Exception as e:  # noqa: BLE001
            rc, crash = None, e
        check("URL %r -> ma 2, 0 luot, KHONG CHUP (rc %s, loi %r, %s)" % (bad, rc, crash, lines[-1:]),
              crash is None and rc == cu.EXIT_CONFIG and not calls and "KHONG CHUP" in lines[-1]
              and "tok-gia" not in lines[-1] and not os.listdir(root))
    # ======================================================================== vong 2 (tester): hoi quy quanh cho sua
    # (28) cong la: 'abc' / 99999 la URL hong nhu thieu scheme -> ma 2, 0 luot, khong de thu muc tam, khong doi DJVN
    for bad in ("http://mes-tms.gia:abc", "http://mes-tms.gia:99999"):
        root = fresh("chup_cong_la")
        c, calls = mk_client()
        lines = []
        try:
            rc = cu.run(root, client=c, env={"MES_FACTORY_BASE_URLS": json.dumps(
                {"FAC01": bad, "DJVN1": "http://mes-djvn.gia:9083"}), "EXTERNAL_API_TOKEN": "tok-gia"},
                now=NOW, out=lines.append)
            crash = None
        except Exception as e:  # noqa: BLE001
            rc, crash = None, e
        check("URL cong la %r -> ma 2, 0 luot (rc %s, %d luot, loi %r, %s)" % (bad, rc, len(calls), crash, lines[-1:]),
              crash is None and rc == cu.EXIT_CONFIG and not calls and not os.listdir(root))

    # (28b) URL hop le nhung la: co path, scheme HOA, khoang trang quanh -> van chup, goi dung host/path
    for good, want in (("http://mes-tms.gia:9082/goc/", "http://mes-tms.gia:9082/goc/"),
                       ("HTTPS://MES-TMS.GIA", "https://mes-tms.gia/"), ("  http://mes-tms.gia:9082  ", "http://mes-tms.gia:9082/")):
        root = fresh("chup_url_hop_le")
        c, calls = mk_client()
        rc = cu.run(root, client=c, env={"MES_FACTORY_BASE_URLS": json.dumps(
            {"FAC01": good, "DJVN1": "http://mes-djvn.gia:9083"}), "EXTERNAL_API_TOKEN": "tok-gia"}, now=NOW, out=quiet)
        tms = [u for u in calls if "FAC01" in u]
        check("URL hop le %r -> ma 0, goi %s (%s)" % (good, want, tms[:1]),
              rc == 0 and tms and all(u.startswith(want) for u in tms))

    # (29) now naive = gio VN giu nguyen; aware doi sang VN; ranh gioi 31/12-01/01
    for now, want in ((dt.datetime(2026, 12, 31, 23, 59), "2026-12-31"),
                      (dt.datetime(2027, 1, 1, 0, 0), "2027-01-01"),
                      (dt.datetime(2026, 12, 31, 17, 0, tzinfo=dt.timezone.utc), "2027-01-01"),
                      (dt.datetime(2026, 12, 31, 16, 59, 59, tzinfo=dt.timezone.utc), "2026-12-31"),
                      (dt.datetime(2027, 1, 1, 1, 0, tzinfo=dt.timezone(dt.timedelta(hours=9))), "2026-12-31")):
        root = fresh("chup_now")
        c, calls = mk_client()
        rc = cu.run(root, client=c, env=ENV, now=now, out=quiet)
        ds = dirs(root)
        check("now=%s -> thu muc %s (%s)" % (now.isoformat(), want, ds),
              rc == 0 and ds["TMS"] == [want] and ds["DJVN"] == [want])

    # (30) InvalidURL bat them khong nuot loi khac: loi transport la (RuntimeError) van noi ra; ConnectError -> ma 1
    def boom(req):
        raise RuntimeError("loi-la-gia")
    root = fresh("chup_loi_la")
    try:
        cu.run(root, client=httpx.Client(transport=httpx.MockTransport(boom)), env=ENV, now=NOW, out=quiet)
        got = None
    except RuntimeError as e:
        got = e
    check("RuntimeError trong client.get khong bi bien thanh ChupError (%r)" % got, isinstance(got, RuntimeError))

    def conn(req):
        raise httpx.ConnectError("tu choi gia", request=req)
    root = fresh("chup_connect")
    lines = []
    rc = cu.run(root, client=httpx.Client(transport=httpx.MockTransport(conn)), env=ENV, now=NOW, out=lines.append)
    check("ConnectError -> ma 1 CO LOI, khong doi ten (%s, %s)" % (rc, dirs(root)),
          rc == cu.EXIT_PART and "CO LOI" in lines[-1]
          and all(all(x.endswith(".tmp") for x in v) for v in dirs(root).values()))

    # (31) step_env: khoa hop le nhung rong / trung / chu thuong / file rong / moi truong uu tien
    d = fresh("env_reader2")
    reader = os.path.join(d, "env_dw_reader")
    saved = os.environ.pop("DW_READER_PASSWORD", None)
    try:
        # vong 3: mat khau rong -> bo qua (khong dat bien) + CANH BAO "rong — bo qua", khong bao "nap"
        for content, want_pw, want_warn in (("DW_READER_PASSWORD=\n", None, True),
                                            ("dw_reader_password=abc\n", None, True),
                                            ("DW_READER_PASSWORD=a\nDW_READER_PASSWORD='b=#c'\n", "b=#c", False),
                                            ("", None, False),
                                            ("# chi chu thich\nkhong co dau bang\n", None, False)):
            with open(reader, "w") as f:
                f.write(content)
            lines = []
            env = jd.step_env(os.path.join(d, "backups"), reader, out=lines.append)
            txt = "\n".join(lines)
            check("step_env %r -> pw %r, canh bao %s (%r)" % (content, want_pw, want_warn, lines),
                  env.get("DW_READER_PASSWORD") == want_pw and ("CANH BAO" in txt) == want_warn
                  and "abc" not in txt and "b=#c" not in txt)
        with open(reader, "w") as f:
            f.write("DW_READER_PASSWORD=tu-file\n")
        os.environ["DW_READER_PASSWORD"] = "tu-moi-truong"
        env = jd.step_env(os.path.join(d, "backups"), reader, out=quiet)
        check("step_env: bien moi truong thang file (%r)" % env.get("DW_READER_PASSWORD"),
              env.get("DW_READER_PASSWORD") == "tu-moi-truong")
    finally:
        os.environ.pop("DW_READER_PASSWORD", None)
        if saved is not None:
            os.environ["DW_READER_PASSWORD"] = saved

    # (32) don_dep: name sai kieu (bool/int/float/dict) -> giu het + CANH BAO; name "" -> BO QUA thuong, khong xoa
    for nm, warn in ((True, True), (0, True), (1.5, True), ({"a": 1}, True), ("", False)):
        d = fresh("don_ten_sai_kieu")
        for x in T:
            touch(d, x)
        with open(os.path.join(d, "drive_manifest.json"), "w") as f:
            json.dump({"files": {"TMS": {"name": nm}}}, f)
        with open(os.path.join(d, "load_manifest.json"), "w") as f:
            json.dump({"dbs": {"a": {"status": "ok", "file": T[-1]}}}, f)
        lines = []
        try:
            drop = dd.pick_backups(d, out=lines.append)
            crash = None
        except Exception as e:  # noqa: BLE001
            drop, crash = None, e
        check("don_dep name=%r -> khong xoa, CANH BAO=%s (%r, %r)" % (nm, warn, crash, lines),
              crash is None and drop == [] and ("CANH BAO" in "\n".join(lines)) == warn)
finally:
    for dp, dn, fn in os.walk(ROOT):
        os.chmod(dp, stat.S_IRWXU)
    shutil.rmtree(ROOT, ignore_errors=True)

print("KET QUA: %d/%d ca dung" % (n - fails, n))
sys.exit(1 if fails else 0)
