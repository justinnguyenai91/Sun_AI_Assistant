# -*- coding: utf-8 -*-
"""B05 — don_dep: xoa backup cu (giu 2 ban moi nhat moi nha may) + log job > 30 dem. Chi thu muc mkdtemp.

Ca co tinh lam hong: ten gan giong mau (hoa/thuong, chu so Unicode, ngay khong co that, hau to .part/.bak, tien to),
thu muc / symlink trung mau, file manifest tro toi, ban moi nhat chua nap OK, --thu khong xoa, log ten la.
Khong Docker, khong sun_dw, khong MES, khong Groq. Chay: python tests/test_don_dep.py (tu thu muc Backend).
"""
import datetime as dt
import io
import json
import os
import shutil
import sys
import tempfile

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import don_dep as dd  # noqa: E402

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def touch(d, name, size=5):
    with open(os.path.join(d, name), "w") as f:
        f.write("x" * size)


def manifests(d, drive=None, loaded=None):
    with open(os.path.join(d, "drive_manifest.json"), "w") as f:
        json.dump({"files": {k: {"name": v, "complete": True} for k, v in (drive or {}).items()}}, f)
    with open(os.path.join(d, "load_manifest.json"), "w") as f:
        json.dump({"dbs": {"db_%d" % i: {"status": st, "file": fn} for i, (fn, st) in enumerate((loaded or {}).items())}},
                  f)


T = ["TMS_backup_2026-09-%02d_2210.sql" % d for d in (10, 18, 20, 24)]
D = ["DJVN_backup_2026-09-%02d_2230.sql" % d for d in (19, 20, 25)]
LA = ["tms_backup_2026-09-01_2210.sql", "TMS_backup_2026-09-0１_2210.sql", "TMS_backup_2026-13-40_2210.sql",
      "TMS_backup_2026-09-01_2210.sql.part", "TMS_backup_2026-09-01_2210.sql.bak", "x_TMS_backup_2026-09-01_2210.sql",
      "TMS_backup_2026-09-01_2210.SQL", "FAC02_backup_2026-09-01_2210.sql", "TMS_backup_2026-09-01_221.sql",
      "TMS_backup_2026-09-01_2210.sql ", "ghi_chu.txt", "drive_manifest.json.tmp"]
TODAY = dt.date(2026, 9, 26)

t = tempfile.mkdtemp(prefix="sun_test_don_dep_")
try:
    dest, logs = os.path.join(t, "b"), os.path.join(t, "l")
    os.makedirs(dest)
    os.makedirs(logs)
    for x in T + D + LA:
        touch(dest, x)
    # Thu muc + symlink trung mau: khong bao gio dung toi
    os.makedirs(os.path.join(dest, "TMS_backup_2026-08-01_2210.sql"))
    os.symlink(os.path.join(dest, T[0]), os.path.join(dest, "TMS_backup_2026-08-02_2210.sql"))
    manifests(dest, drive={"TMS": T[3], "DJVN": D[2]}, loaded={T[3]: "ok", D[2]: "ok", T[0]: "ok"})
    got = sorted(os.path.basename(p) for p in dd.pick_backups(dest, 2, out=lambda s: None))
    # T[0] (10/09) cu nhat nhung load_manifest tro toi -> giu; T[1] 18/09 xoa; D 19/09 xoa
    check("chon dung: TMS 18/09 + DJVN 19/09 (%s)" % got, got == sorted([T[1], D[0]]))
    check("ten la / symlink / thu muc khong bao gio bi chon", not set(got) & set(LA + ["TMS_backup_2026-08-01_2210.sql",
                                                                                      "TMS_backup_2026-08-02_2210.sql"]))
    before = sorted(os.listdir(dest))
    lines = []
    rc = dd.run(dest, logs, TODAY, dry=True, out=lines.append)
    check("--thu -> khong xoa gi, liet ke (%s)" % lines[-1:], rc == 0 and sorted(os.listdir(dest)) == before
          and "se xoa 2 file" in lines[-1])
    lines = []
    rc = dd.run(dest, logs, TODAY, out=lines.append)
    left = set(os.listdir(dest))
    check("xoa that: dung 2 file, con lai nguyen (%s)" % lines[-1:],
          rc == 0 and left == set(before) - {T[1], D[0]} and "xoa 2 file" in lines[-1])
    check("moi file xoa ghi ten + dung luong", [x for x in lines if x.startswith("DA XOA") and T[1] in x and "5 byte" in x])
    check("symlink van tro file that (T[0] con)", os.path.exists(os.path.join(dest, "TMS_backup_2026-08-02_2210.sql")))
    # Chay lai: khong con gi de xoa
    lines = []
    check("chay lai -> xoa 0 file", dd.run(dest, logs, TODAY, out=lines.append) == 0 and "xoa 0 file" in lines[-1])
finally:
    shutil.rmtree(t, ignore_errors=True)

# Ban moi nhat chua nap OK (load_raw hong / chua chay) -> khong xoa gi cua nha may do
t = tempfile.mkdtemp(prefix="sun_test_don_dep_")
try:
    for x in T + D:
        touch(t, x)
    manifests(t, drive={"TMS": T[3], "DJVN": D[2]}, loaded={T[3]: "error", D[2]: "ok"})
    lines = []
    got = sorted(os.path.basename(p) for p in dd.pick_backups(t, 2, out=lines.append))
    check("TMS moi nhat status=error -> khong xoa TMS nao, DJVN van xoa (%s)" % got, got == [D[0]]
          and [x for x in lines if x.startswith("TMS: BO QUA")])
    manifests(t, drive={"DJVN": D[2]}, loaded={D[2]: "ok"})
    got = sorted(os.path.basename(p) for p in dd.pick_backups(t, 2, out=lambda s: None))
    check("TMS khong co trong drive_manifest -> khong xoa TMS (%s)" % got, got == [D[0]])
    # Manifest hong -> khong co gi 'nap OK' -> khong xoa
    with open(os.path.join(t, "load_manifest.json"), "w") as f:
        f.write("{hong")
    check("load_manifest hong -> khong xoa gi", dd.pick_backups(t, 2, out=lambda s: None) == [])
    os.remove(os.path.join(t, "load_manifest.json"))  # file cua chinh test trong mkdtemp
    check("khong co load_manifest -> khong xoa gi", dd.pick_backups(t, 2, out=lambda s: None) == [])
    # drive_manifest tro file cu (sua tay) -> file do duoc giu
    manifests(t, drive={"TMS": T[3], "DJVN": D[2]}, loaded={T[3]: "ok", D[2]: "ok"})
    with open(os.path.join(t, "drive_manifest.json"), "w") as f:
        json.dump({"files": {"TMS": {"name": T[3]}, "DJVN": {"name": D[2]}, "X": {"name": T[1]}}}, f)
    got = sorted(os.path.basename(p) for p in dd.pick_backups(t, 2, out=lambda s: None))
    check("file drive_manifest tro toi duoc giu (%s)" % got, T[1] not in got and T[0] in got)
    check("keep=0 van giu it nhat 1", len(dd.pick_backups(t, 0, out=lambda s: None)) <= len(T) + len(D) - 2)
finally:
    shutil.rmtree(t, ignore_errors=True)

# Log job > 30 dem
t = tempfile.mkdtemp(prefix="sun_test_don_dep_")
try:
    names = ["2026-08-01.log", "2026-08-26.log", "2026-08-27.log", "2026-09-26.log", "2026-08-01.jsonl", "bao-cao.md",
             "job_dem.lock", "x.log", "2026-02-30.log", "2026-08-0１.log", "2026-08-01.log.1", "a2026-08-01.log"]
    for x in names:
        touch(t, x)
    got = sorted(os.path.basename(p) for p in dd.pick_logs(t, TODAY, 30))
    check("log > 30 dem: chi 2026-08-01.log, 2026-08-26.log (%s)" % got, got == ["2026-08-01.log", "2026-08-26.log"])
    check("thu muc log khong co -> rong", dd.pick_logs(os.path.join(t, "khong_co"), TODAY) == [])
    rc = dd.main(["--dest", t, "--log-dir", t, "--hom-nay", "2026-09-26"])
    check("main: xoa dung 2 log, con lai nguyen", rc == 0 and sorted(os.listdir(t)) == sorted(
        set(names) - {"2026-08-01.log", "2026-08-26.log"}))
finally:
    shutil.rmtree(t, ignore_errors=True)

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
