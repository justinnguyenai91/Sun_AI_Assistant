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
from app.dw import load_raw as lr  # noqa: E402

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
            json.dump({"files": {k: {"name": v, "id": "id-" + str(v), "complete": True} for k, v in (drive or {}).items()}}, f)
    with open(os.path.join(d, "load_manifest.json"), "w") as f:
        if raw_load is not None:
            f.write(raw_load)
        else:
            json.dump({"dbs": {"db_%d" % i: {"status": st, "file": fn, "id": "id-" + str(fn)} for i, (fn, st) in enumerate(dbs or [])},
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
            "2026-08-01.jsonl.1", "2026-08-01.JSONL", "2026-8-01.log", "2026-08-0１.log", "bao-cao.md", "job_dem.lock",
            "x2026-08-01.log"]
    for x in near:
        touch(logs, x)
    os.makedirs(os.path.join(logs, "2026-07-01.log"))
    os.symlink(os.path.join(outside, "quan_trong.txt"), os.path.join(logs, "2026-07-02.log"))
    before = sorted(os.listdir(logs))
    rc = dd.run(fresh("dest_rong"), logs, dt.date(2026, 9, 26), out=quiet)
    # B05g: <ngay>.jsonl > 30 dem nay bi xoa nhu .log (chu san pham duyet) -> chi con ten jsonl GAN dung trong danh sach
    check("log ten gan dung / .jsonl gan dung / thu muc / symlink khong bi xoa (rc %s)" % rc,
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
    # B05m (27/09): ban vua nap T[3] giu toi dem sau, chi xoa ban cu hon
    check("symlink trung mau khong bi xoa, dich ngoai dest nguyen; xoa TMS cu hon ban da nap (%s)" % sorted(left),
          rc == 0 and "TMS_backup_2026-01-01_0000.sql" in left
          and os.path.exists(os.path.join(other, "TMS_backup_2026-01-01_0000.sql")) and not set(T[:3]) & left
          and T[3] in left)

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
    check("mtime nguoc voi ten -> xoa < ban da nap THEO TEN, giu ban da nap + 2 ban moi hon (%s)" % got, got == [T[0]])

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
            json.dump({"files": {"TMS": {"name": bad, "complete": True}, "DJVN": {"name": D[2], "id": "id-d", "complete": True}}}, f)
        with open(os.path.join(dest, "load_manifest.json"), "w") as f:
            json.dump({"dbs": {"a": {"status": "ok", "file": T[3]}, "b": {"status": "ok", "file": D[2], "id": "id-d"}},
                       "last_run": {"sources": {"TMS": "nap_xong", "DJVN": "nap_xong"}}}, f)
        lines = []
        try:
            rc = dd.run(dest, fresh("l"), dt.date(2026, 9, 26), out=lines.append)
            crash = None
        except Exception as e:  # noqa: BLE001
            rc, crash = None, e
        left = set(os.listdir(dest))
        check("drive_manifest TMS name=%r -> giu het TMS + CANH BAO, DJVN xoa ban cu, giu D[2] (rc %s, loi %r, %s)"
              % (bad, rc, crash, sorted(left)),
              crash is None and rc == 0 and set(T) <= left and not set(D[:2]) & left and D[2] in left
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
        check("TMS moi nhat status=%s -> giu moi TMS; DJVN van xoa ban cu (%s)" % (st, sorted(left)),
              rc == 0 and set(T) <= left and not set(D[:2]) & left and D[2] in left)

    # (8) drive_manifest khong co nha may (chi DJVN) -> TMS giu het
    dest = fresh("bk_thieu_nm")
    for x in T + D:
        touch(dest, x)
    manifests(dest, drive={"DJVN": D[2]}, dbs=[(D[2], "ok"), (T[3], "ok")])
    rc = dd.run(dest, fresh("l"), dt.date(2026, 9, 26), out=quiet)
    left = set(os.listdir(dest))
    check("drive_manifest thieu TMS -> giu het TMS (%s)" % sorted(left), rc == 0 and set(T) <= left
          and not set(D[:2]) & left and D[2] in left)

    # (9) vong 3 (bo keep): ban moi hon ban da nap (dat tay / chua nap) khong bao gio bi chon
    dest = fresh("bk_moi_hon")
    for x in T:
        touch(dest, x)
    manifests(dest, drive={"TMS": T[2]}, dbs=[(T[2], "ok")])
    got = sorted(os.path.basename(p) for p in dd.pick_backups(dest, out=quiet))
    check("ban moi hon ban da nap -> giu, ban da nap cung giu (%s)" % got, got == sorted(T[:2]))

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
    check("dest tuong doi -> chon TMS cu hon ban da nap, duong dan tuyet doi (%s)" % got, got == sorted(T[:3])
          and all(os.path.isabs(p) and os.path.dirname(p) == dest for p in drop))
    got = dd.pick_backups("/", out=quiet)
    check("dest '/' -> khong chon file nao (%s)" % got, got == [])

    # (12) vong 3: load_manifest giu DW_KEEP=3 DB tro 3 file -> file cu hon ban moi nhat van xoa (DB con);
    # B05m (27/09): chi ban moi nhat da nap T[3] duoc giu
    dest = fresh("bk_dwkeep3")
    for x in T:
        touch(dest, x)
    manifests(dest, drive={"TMS": T[3]}, dbs=[(T[1], "ok"), (T[2], "ok"), (T[3], "ok")])
    got = sorted(os.path.basename(p) for p in dd.pick_backups(dest, out=quiet))
    check("DW_KEEP=3: file load_manifest tro toi (cu hon ban moi nhat) van bi xoa, giu T[3] (%s)" % got,
          got == sorted(T[:3]))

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

    # (14) don_dep hong (dest chi doc) -> job HONG o don_dep, ma 1. B30c: don_dep la buoc CUOI -> chup_api/check_api/
    # load_eq da chay truoc no
    j = Job("job_don_hong")
    seed(j.dest)
    os.chmod(j.dest, stat.S_IRUSR | stat.S_IXUSR)
    try:
        rc, lines = j.run(chup=True, don_that=True)
    finally:
        os.chmod(j.dest, stat.S_IRWXU)
    if os.geteuid() != 0:
        st = j.steps()
        check("don_dep khong xoa duoc -> job ma 1, HONG o buoc cuoi don_dep (%s | %s)" % (st[-2:], lines[-1:]),
              rc == 1 and st[-1] == "don_dep" and "chup_api" in st and "check_api" in st
              and st.index("check_api") < st.index("don_dep") and "HONG o buoc 14 don_dep" in lines[-1])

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
    ENV = {"MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-tms.gia:9082", "DJVN": "http://mes-djvn.gia:9083"}),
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
                {"TMS": bad, "DJVN": "http://mes-djvn.gia:9083"}), "EXTERNAL_API_TOKEN": "tok-gia"},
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
                {"TMS": bad, "DJVN": "http://mes-djvn.gia:9083"}), "EXTERNAL_API_TOKEN": "tok-gia"},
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
            {"TMS": good, "DJVN": "http://mes-djvn.gia:9083"}), "EXTERNAL_API_TOKEN": "tok-gia"}, now=NOW, out=quiet)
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
    # ======================================================================== VONG 3 (tester): luat khong giu backup
    from app.dw import drive_fetch as df3  # noqa: E402

    def man3(d, drive, dbs, last):
        # drive: {fac: (name, id)}; dbs: [(file, status, id)]; last: dict | object (ghi nguyen) cho last_run
        with open(os.path.join(d, "drive_manifest.json"), "w") as f:
            json.dump({"files": {k: {"name": v[0], "id": v[1], "complete": True} for k, v in drive.items()}}, f)
        with open(os.path.join(d, "load_manifest.json"), "w") as f:
            json.dump({"dbs": {"db_%d" % i: {"status": st, "file": fn, "id": fid}
                               for i, (fn, st, fid) in enumerate(dbs)}, "last_run": last}, f)

    def left(d):
        return sorted(os.listdir(d))

    # (33) drive_manifest tro ten X nhung id Drive MOI; load_manifest chi co X voi id CU -> noi dung moi chua nap,
    # khong duoc xoa (last_run cu con bao da_co)
    d = fresh("v3_id_lech")
    for x in T:
        touch(d, x)
    man3(d, {"TMS": (T[-1], "1IdMoi")}, [(T[-1], "ok", "1IdCu")], {"sources": {"TMS": "da_co"}})
    drop = dd.pick_backups(d, out=quiet)
    check("v3 don_dep: manifest ten X id moi, DB nap X id cu -> khong xoa X (%r)" % [os.path.basename(p) for p in drop],
          os.path.join(d, T[-1]) not in drop)

    # (34) last_run cu tu dem truoc (nap_xong) nhung ban moi nhat chua co trong load_manifest -> khong xoa gi
    d = fresh("v3_last_cu")
    for x in T:
        touch(d, x)
    man3(d, {"TMS": (T[-1], "1b")}, [(T[-2], "ok", "1a")], {"sources": {"TMS": "nap_xong"}})
    check("v3 don_dep: last_run cu + ban moi nhat chua nap -> khong xoa", dd.pick_backups(d, out=quiet) == [])

    # (35) TMS nap_xong, DJVN loi -> xoa TMS, giu het DJVN
    d = fresh("v3_mot_nha_may")
    for x in T + D:
        touch(d, x)
    man3(d, {"TMS": (T[-1], "1t"), "DJVN": (D[-1], "1d")}, [(T[-1], "ok", "1t"), (D[-1], "ok", "1d")],
         {"sources": {"TMS": "nap_xong", "DJVN": "loi"}})
    rc = dd.run(d, os.path.join(d, "khong_co_log"), today=dt.date(2026, 9, 26), out=quiet)
    check("v3 don_dep: TMS nap_xong + DJVN loi -> chi xoa TMS cu, giu TMS vua nap (%r)" % left(d),
          rc == 0 and all(x not in left(d) for x in T[:-1]) and T[-1] in left(d) and all(x in left(d) for x in D))

    # (36) moi trang thai last_run khong phai nap_xong/da_co, last_run sai hinh -> khong xoa
    for last in ({"sources": {"TMS": "cu_bo_qua"}}, {"sources": {"TMS": "bo_qua"}}, {"sources": {"TMS": "loi"}},
                 {"sources": {"TMS": None}}, {"sources": {"TMS": ["nap_xong"]}}, {"sources": {"tms": "nap_xong"}},
                 {"sources": ["TMS"]}, {"sources": "nap_xong"}, "nap_xong", None, [], {"sources": {}}, {}):
        d = fresh("v3_last_sai")
        for x in T:
            touch(d, x)
        man3(d, {"TMS": (T[-1], "1t")}, [(T[-1], "ok", "1t")], last)
        try:
            drop, crash = dd.pick_backups(d, out=quiet), None
        except Exception as e:  # noqa: BLE001
            drop, crash = None, e
        check("v3 don_dep: last_run=%r -> khong xoa, khong crash (%r)" % (last, crash), crash is None and drop == [])

    # (37) status khong phai ok (loading/error/OK hoa) -> khong xoa
    for stt in ("loading", "error", "OK", None, True):
        d = fresh("v3_status")
        for x in T:
            touch(d, x)
        man3(d, {"TMS": (T[-1], "1t")}, [(T[-1], stt, "1t")], {"sources": {"TMS": "nap_xong"}})
        check("v3 don_dep: status=%r -> khong xoa" % (stt,), dd.pick_backups(d, out=quiet) == [])

    # (38) file khong duoc dong: .part, moi hon, symlink, thu muc, chu hoa/thuong, chu so Unicode, ngay khong co that
    d = fresh("v3_khong_dong")
    keep = ["TMS_backup_2026-09-25_2210.sql.part", "TMS_backup_2026-09-26_0100.sql", "TMS_backup_2026-09-26_0100.sql"
            ".part", "tms_backup_2026-09-01_2210.sql", "TMS_backup_2026-09-0١_2210.sql",
            "TMS_backup_2026-02-30_2210.sql", "TMS_backup_2026-09-01_2460.sql", "TMS_backup_2026-09-01_2210.SQL",
            "TMS_backup_2026-09-01_2210.sql.bak", "x_TMS_backup_2026-09-01_2210.sql", "drive_manifest.json",
            "load_manifest.json", "load_raw.lock"]
    for x in keep:
        if not x.endswith("manifest.json"):
            touch(d, x)
    old = "TMS_backup_2026-09-24_2210.sql"
    newest = "TMS_backup_2026-09-25_2210.sql"
    touch(d, newest)
    touch(d, old)
    os.makedirs(os.path.join(d, "TMS_backup_2026-09-02_2210.sql"))
    outside = fresh("v3_ngoai")
    touch(outside, "that.sql")
    os.symlink(os.path.join(outside, "that.sql"), os.path.join(d, "TMS_backup_2026-09-03_2210.sql"))
    man3(d, {"TMS": (newest, "1t")}, [(newest, "ok", "1t")], {"sources": {"TMS": "da_co"}})
    rc = dd.run(d, os.path.join(d, "log"), today=dt.date(2026, 9, 26), out=quiet)
    now_left = left(d)
    check("v3 don_dep: xoa ban cu hon, giu ban da nap (%r)" % now_left,
          rc == 0 and newest in now_left and old not in now_left)
    check("v3 don_dep: .part/moi hon/ten la/ngay sai/thu muc/symlink giu nguyen (%r)" % now_left,
          all(x in now_left for x in keep) and os.path.isdir(os.path.join(d, "TMS_backup_2026-09-02_2210.sql"))
          and os.path.islink(os.path.join(d, "TMS_backup_2026-09-03_2210.sql"))
          and os.path.exists(os.path.join(outside, "that.sql")))

    # (39) ranh gioi nam 31/12 -> 01/01, cung ngay khac gio
    d = fresh("v3_nam_moi")
    names = ["TMS_backup_2026-12-31_2358.sql", "TMS_backup_2026-12-31_2359.sql", "TMS_backup_2027-01-01_0000.sql",
             "TMS_backup_2027-01-01_0001.sql", "TMS_backup_2025-12-31_2359.sql"]
    for x in names:
        touch(d, x)
    man3(d, {"TMS": (names[1], "1t")}, [(names[1], "ok", "1t")], {"sources": {"TMS": "nap_xong"}})
    got = sorted(os.path.basename(p) for p in dd.pick_backups(d, out=quiet))
    check("v3 don_dep: nap 2026-12-31_2359 -> xoa < moc, giu moc + 2027-01-01 (%r)" % got,
          got == sorted([names[0], names[4]]))

    # (40) muc TMS tro file DJVN (sua tay) + DB OK -> khong xoa gi cua TMS lan DJVN
    d = fresh("v3_tro_nha_may_khac")
    for x in T + D:
        touch(d, x)
    man3(d, {"TMS": (D[-1], "1d")}, [(D[-1], "ok", "1d")], {"sources": {"TMS": "nap_xong", "DJVN": "nap_xong"}})
    check("v3 don_dep: TMS tro file DJVN -> khong xoa", dd.pick_backups(d, out=quiet) == [])

    # (41) chu trinh 3 dem: tai -> nap OK -> don -> dem sau Drive van ban cu -> 0 luot tai, don khong loi;
    # dem thu 3 Drive co ban moi -> tai dung 1 lan
    ROOT_ID3 = df3.ROOT_ID_DEFAULT
    DJ3 = "1DjvnDir3333333333333333333"
    F_T1, F_T2, F_D1 = "1T1_33333333333333333333333", "1T2_33333333333333333333333", "1D1_33333333333333333333333"
    BODY = {F_T1: b"T1" * 3000, F_T2: b"T2" * 3000, F_D1: b"D1" * 3000}
    CUR = {"tms": (F_T1, "backup_2026-09-25_2210.sql")}
    DL3 = []

    def h3(req):
        url = str(req.url)
        if url.startswith("https://drive.google.com/drive/folders/"):
            fid = url.rsplit("/", 1)[1]
            if fid == ROOT_ID3:
                html = ('<div data-id="%s" data-tooltip="%s SQL"></div>' % (CUR["tms"][0], CUR["tms"][1])
                        + '<div data-id="%s" data-tooltip="Djvn Shared folder"></div>' % DJ3)
            elif fid == DJ3:
                html = '<div data-id="%s" data-tooltip="backup_2026-09-25_2230.sql SQL"></div>' % F_D1
            else:
                html = ""
            return httpx.Response(200, text="<html>%s</html>" % html, headers={"Content-Type": "text/html"})
        if "usercontent" in url:
            DL3.append(req.url.params.get("id"))
            return httpx.Response(200, content=BODY[req.url.params.get("id")],
                                  headers={"Content-Type": "application/octet-stream"})
        return httpx.Response(404)

    c3 = httpx.Client(transport=httpx.MockTransport(h3), follow_redirects=True)

    def fake_load(dest, status_by_src):
        # gia load_raw: ghi load_manifest nhu load_raw that (file + id tu drive_manifest, last_run.sources)
        man = df3.read_manifest(dest)["files"]
        lmp = os.path.join(dest, "load_manifest.json")
        lm = json.load(open(lmp)) if os.path.exists(lmp) else {"dbs": {}}
        for s, stt in status_by_src.items():
            e = man[s]
            if stt == "nap_xong":
                # tables_sig: load_raw that ghi moi lan nap; drive_fetch chi bo qua tai khi chu ky = CORE_TABLES (B05g)
                lm["dbs"]["raw_%s_%s" % (s.lower(), e["name"][-19:-9])] = {
                    "status": "ok", "file": e["name"], "id": e["id"], "tables_sig": lr.tables_sig(lr.CORE_TABLES)}
        lm["last_run"] = {"sources": dict(status_by_src)}
        with open(lmp, "w") as f:
            json.dump(lm, f)

    d = fresh("v3_chu_trinh")
    logs = os.path.join(d, "_log")
    DL3.clear()
    ok1 = df3.run(d, client=c3)
    fake_load(d, {"TMS": "nap_xong", "DJVN": "nap_xong"})
    rc1 = dd.run(d, logs, today=dt.date(2026, 9, 26), out=quiet)
    left1 = [x for x in left(d) if x.endswith(".sql")]
    DL3.clear()
    ok2 = df3.run(d, client=c3)
    fake_load(d, {"TMS": "da_co", "DJVN": "da_co"})
    rc2 = dd.run(d, logs, today=dt.date(2026, 9, 27), out=quiet)
    dl2 = list(DL3)
    left2 = [x for x in left(d) if x.endswith(".sql")]
    # B05m (27/09): ban vua nap giu toi dem sau -> dem 1 con dung 2 file vua nap
    both = ["DJVN_backup_2026-09-25_2230.sql", "TMS_backup_2026-09-25_2210.sql"]
    check("v3 chu trinh: dem 1 tai + nap + don -> giu ban vua nap (%r, %s %s)" % (left1, ok1, rc1),
          ok1 and rc1 == 0 and left1 == both)
    check("v3 chu trinh: dem 2 Drive van ban cu, file con -> 0 luot tai 8 GB (%r, ok=%s)" % (dl2, ok2),
          ok2 and dl2 == [])
    check("v3 chu trinh: dem 2 don_dep khong xoa gi, ma 0 (%r)" % left2, rc2 == 0 and left2 == both)
    CUR["tms"] = (F_T2, "backup_2026-09-26_2210.sql")
    try:
        DL3.clear()
        ok3 = df3.run(d, client=c3)
        dl3 = list(DL3)
        # nap TMS hong dem 3 -> don_dep khong xoa ban moi
        fake_load(d, {"TMS": "loi", "DJVN": "da_co"})
        dd.run(d, logs, today=dt.date(2026, 9, 28), out=quiet)
        left3 = left(d)
        DL3.clear()
        ok4 = df3.run(d, client=c3)
        dl4 = list(DL3)
        # dem 5 nap TMS moi OK -> xoa TMS 25/09, giu TMS 26/09 + DJVN 25/09 (van la ban moi nhat da nap)
        fake_load(d, {"TMS": "nap_xong", "DJVN": "da_co"})
        rc5 = dd.run(d, logs, today=dt.date(2026, 9, 29), out=quiet)
        left5 = [x for x in left(d) if x.endswith(".sql")]
    finally:
        CUR["tms"] = (F_T1, "backup_2026-09-25_2210.sql")
    check("v3 chu trinh: dem 3 ban moi -> tai dung 1 lan TMS (%r)" % dl3, ok3 and dl3 == [F_T2])
    check("v3 chu trinh: dem 3 nap TMS loi -> giu ban moi (%r)" % left3, "TMS_backup_2026-09-26_2210.sql" in left3)
    check("v3 chu trinh: dem 4 file con -> khong tai lai (%r)" % dl4, ok4 and dl4 == [])
    check("v3 chu trinh: dem 5 nap TMS moi OK -> xoa TMS cu, giu ban moi nhat moi nha may (%r)" % left5,
          rc5 == 0 and left5 == ["DJVN_backup_2026-09-25_2230.sql", "TMS_backup_2026-09-26_2210.sql"])

    # (42) --trang-thai khi trang-thai.json hong / thieu truong / sai kieu -> khong crash, ma trong {1,4,5}
    NOW3 = dt.datetime(2026, 9, 26, 8, 0, tzinfo=jd.VN)
    for tag, raw, want in (
            ("rong", "", 5), ("nhi phan", "\xff\xfe\x00", 5), ("list", "[1,2]", 5), ("null", "null", 5),
            ("thieu bat_dau", json.dumps({"ket_qua": "DAT"}), 5),
            ("bat_dau so", json.dumps({"ket_qua": "DAT", "bat_dau": 123}), 5),
            ("bat_dau list", json.dumps({"ket_qua": "DAT", "bat_dau": [1]}), 5),
            ("ket_qua list", json.dumps({"ket_qua": ["DAT"], "bat_dau": "2026-09-26T01:30:00+07:00"}), 5),
            ("ket_qua thuong", json.dumps({"ket_qua": "dat", "bat_dau": "2026-09-26T01:30:00+07:00"}), 5),
            ("nam 0001", json.dumps({"ket_qua": "DAT", "bat_dau": "0001-01-01T00:00:00"}), 4),
            ("nam 9999", json.dumps({"ket_qua": "HONG", "bat_dau": "9999-12-31T23:59:59"}), 1),
            ("HONG thieu buoc", json.dumps({"ket_qua": "HONG", "bat_dau": "2026-09-26T01:30:00+07:00"}), 1),
            ("DAT thieu backup_moi", json.dumps({"ket_qua": "DAT", "bat_dau": "2026-09-26T01:30:00+07:00"}), 0),
            ("DANG CHAY khong khoa", json.dumps({"ket_qua": "DANG CHAY", "bat_dau": "2026-09-26T01:30:00+07:00"}), 1),
            ("bat_dau Z", json.dumps({"ket_qua": "DAT", "bat_dau": "2026-09-25T18:30:00Z", "backup_moi": True}), 0),
            ("NaN", '{"ket_qua": "DAT", "bat_dau": "2026-09-26T01:30:00+07:00", "thong_diep": NaN}', 0)):
        d = fresh("v3_tt")
        with open(os.path.join(d, jd.STATUS_NAME), "w", encoding="latin-1") as f:
            f.write(raw)
        lines = []
        try:
            r, crash = jd.trang_thai(d, now=NOW3, out=lines.append), None
        except Exception as e:  # noqa: BLE001
            r, crash = None, e
        check("v3 --trang-thai %s -> ma %s (%r, %r, %r)" % (tag, want, r, crash, lines),
              crash is None and r == want and len(lines) == 1 and "\n" not in lines[0])

    # (43) job_dem voi don_dep THAT: buoc nao 2..7 hong -> backup giu nguyen; tat ca DAT -> don dung ban da nap
    FAKE3 = (
        "import json, os, subprocess, sys\n"
        "mod = sys.argv[2].rsplit('.', 1)[-1]\n"
        "name = mod + ('_check' if '--check' in sys.argv[3:] else '')\n"
        "cfg = json.loads(os.environ['JOB_GIA_T3'])\n"
        "if name == 'don_dep':\n"
        "    sys.exit(subprocess.call([sys.executable] + sys.argv[1:]))\n"
        "print('KET QUA: gia ' + name)\n"
        "sys.exit(1 if name == cfg.get('hong') else 0)\n")
    for hong in ("load_raw", "load_raw_check", "build_core", "build_core_check", "build_sun_core",
                 "build_sun_core_check", None):
        r3 = fresh("v3_job")
        dest3 = os.path.join(r3, "backups")
        logs3 = os.path.join(r3, "job_dem")
        os.makedirs(dest3)
        for x in T + D:
            touch(dest3, x)
        man3(dest3, {"TMS": (T[-1], "1t"), "DJVN": (D[-1], "1d")}, [(T[-1], "ok", "1t"), (D[-1], "ok", "1d")],
             {"sources": {"TMS": "nap_xong", "DJVN": "nap_xong"}})
        fk = os.path.join(r3, "gia.py")
        with open(fk, "w") as f:
            f.write(FAKE3)
        py3 = os.path.join(r3, "py")
        with open(py3, "w") as f:
            f.write("#!/bin/sh\nexec %s %s \"$@\"\n" % (sys.executable, fk))
        os.chmod(py3, 0o755)
        os.environ["JOB_GIA_T3"] = json.dumps({"hong": hong})
        try:
            rc = jd.run(logs3, dest3, False, os.path.join(r3, "khong_co"), python=py3, out=quiet,
                        now=dt.datetime(2026, 9, 26, 1, 30, tzinfo=jd.VN))
        finally:
            os.environ.pop("JOB_GIA_T3", None)
        sql = [x for x in left(dest3) if x.endswith(".sql")]
        if hong:
            check("v3 job: %s hong -> ma 1, khong xoa backup nao (%r)" % (hong, sql),
                  rc == 1 and sorted(sql) == sorted(T + D))
        else:
            check("v3 job: moi buoc DAT -> don_dep that xoa ban cu, giu ban vua nap (%r, ma %s)" % (sql, rc),
                  rc == 0 and sorted(sql) == sorted([T[-1], D[-1]]))
finally:
    for dp, dn, fn in os.walk(ROOT):
        os.chmod(dp, stat.S_IRWXU)
    shutil.rmtree(ROOT, ignore_errors=True)

print("KET QUA: %d/%d ca dung" % (n - fails, n))
sys.exit(1 if fails else 0)
