# -*- coding: utf-8 -*-
"""B05 — don_dep: xoa file backup da nap OK dem do (chu san pham 26/09: khong giu backup tren 113) + log job > 30 dem.
Chi thu muc mkdtemp.

Ca co tinh lam hong: ten gan giong mau (hoa/thuong, chu so Unicode, ngay khong co that, hau to .part/.bak, tien to),
thu muc / symlink trung mau, file moi hon ban da nap (dat tay), ban moi nhat chua nap OK, last_run bao loi / cu_bo_qua /
khong co, manifest hong, --thu khong xoa, log ten la.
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


def manifests(d, drive=None, loaded=None, last="nap_xong"):
    """`last`: trang thai last_run.sources cho moi nha may cua drive (str), dict rieng, hoac None = khong co last_run."""
    with open(os.path.join(d, "drive_manifest.json"), "w") as f:
        json.dump({"files": {k: {"name": v, "id": "id-" + str(v), "complete": True} for k, v in (drive or {}).items()}}, f)
    lm = {"dbs": {"db_%d" % i: {"status": st, "file": fn, "id": "id-" + fn} for i, (fn, st) in enumerate((loaded or {}).items())}}
    if last is not None:
        lm["last_run"] = {"ok": True, "sources": last if isinstance(last, dict) else {k: last for k in (drive or {})}}
    with open(os.path.join(d, "load_manifest.json"), "w") as f:
        json.dump(lm, f)


def picked(d, lines=None):
    return sorted(os.path.basename(p) for p in dd.pick_backups(d, out=(lines.append if lines is not None
                                                                       else lambda s: None)))


T = ["TMS_backup_2026-09-%02d_2210.sql" % d for d in (10, 18, 20, 24)]
D = ["DJVN_backup_2026-09-%02d_2230.sql" % d for d in (19, 20, 25)]
T_MOI = "TMS_backup_2026-09-26_0100.sql"  # moi hon ban da nap (dat tay / chua nap) -> giu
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
    for x in T + D + LA + [T_MOI]:
        touch(dest, x)
    # Thu muc + symlink trung mau: khong bao gio dung toi
    os.makedirs(os.path.join(dest, "TMS_backup_2026-08-01_2210.sql"))
    os.symlink(os.path.join(dest, T[0]), os.path.join(dest, "TMS_backup_2026-08-02_2210.sql"))
    manifests(dest, drive={"TMS": T[3], "DJVN": D[2]}, loaded={T[3]: "ok", D[2]: "ok", T[0]: "ok"},
              last={"TMS": "nap_xong", "DJVN": "da_co"})
    lines = []
    got = picked(dest, lines)
    # Ca T[0] (load_manifest tro toi) va ban vua nap T[3] / D[2]: DB da co, file khong con can
    check("chon moi backup TMS + DJVN <= ban da nap, ke ca file manifest tro toi (%s)" % got, got == sorted(T + D))
    check("file moi hon ban da nap -> giu + ghi ly do", T_MOI not in got
          and [x for x in lines if "giu %s" % T_MOI in x and "moi hon" in x])
    check("ten la / symlink / thu muc khong bao gio bi chon", not set(got) & set(LA + ["TMS_backup_2026-08-01_2210.sql",
                                                                                      "TMS_backup_2026-08-02_2210.sql"]))
    before = sorted(os.listdir(dest))
    lines = []
    rc = dd.run(dest, logs, TODAY, dry=True, out=lines.append)
    check("--thu -> khong xoa gi, liet ke (%s)" % lines[-1:], rc == 0 and sorted(os.listdir(dest)) == before
          and "se xoa 7 file" in lines[-1])
    lines = []
    rc = dd.run(dest, logs, TODAY, out=lines.append)
    left = set(os.listdir(dest))
    check("xoa that: dung 7 file, con lai nguyen (%s)" % lines[-1:],
          rc == 0 and left == set(before) - set(T + D) and "xoa 7 file" in lines[-1])
    check("moi file xoa ghi ten + dung luong", all([x for x in lines if x.startswith("DA XOA") and b in x and "5 byte" in x]
                                                   for b in T + D))
    check("symlink van la symlink (khong bi xoa, du dich da xoa)",
          os.path.islink(os.path.join(dest, "TMS_backup_2026-08-02_2210.sql")))
    check("dong DA XOA ghi duong dan tuyet doi",all(os.path.isabs(x.split(" ")[2]) for x in lines
                                                           if x.startswith("DA XOA")))
    lines = []
    check("chay lai -> xoa 0 file", dd.run(dest, logs, TODAY, out=lines.append) == 0 and "xoa 0 file" in lines[-1])
finally:
    shutil.rmtree(t, ignore_errors=True)

# Nha may chua nap OK dem nay -> khong xoa gi cua nha may do; nha may kia van xoa
t = tempfile.mkdtemp(prefix="sun_test_don_dep_")
try:
    for x in T + D:
        touch(t, x)
    manifests(t, drive={"TMS": T[3], "DJVN": D[2]}, loaded={T[3]: "error", D[2]: "ok"})
    lines = []
    got = picked(t, lines)
    check("TMS moi nhat status=error -> khong xoa TMS nao, DJVN xoa het (%s)" % got, got == sorted(D)
          and [x for x in lines if x.startswith("TMS: BO QUA")])
    for st in ("loi", "cu_bo_qua", "bo_qua", None, 1):
        manifests(t, drive={"TMS": T[3], "DJVN": D[2]}, loaded={T[3]: "ok", D[2]: "ok"},
                  last={"TMS": st, "DJVN": "nap_xong"} if st is not None else {"DJVN": "nap_xong"})
        lines = []
        got = picked(t, lines)
        check("last_run TMS=%r -> giu moi TMS, DJVN van xoa (%s)" % (st, got), got == sorted(D)
              and [x for x in lines if x.startswith("TMS: BO QUA") and "load_raw" in x])
    manifests(t, drive={"TMS": T[3], "DJVN": D[2]}, loaded={T[3]: "ok", D[2]: "ok"}, last=None)
    check("khong co last_run (load_raw cu) -> khong xoa gi", picked(t) == [])
    manifests(t, drive={"DJVN": D[2]}, loaded={D[2]: "ok", T[3]: "ok"}, last={"TMS": "nap_xong", "DJVN": "nap_xong"})
    got = picked(t)
    check("TMS khong co trong drive_manifest -> khong xoa TMS (%s)" % got, got == sorted(D))
    # drive_manifest tro ban cu hon ban da nap (Drive tra ban cu / sua tay) -> chi xoa <= ban do
    manifests(t, drive={"TMS": T[1]}, loaded={T[1]: "ok"})
    got = picked(t)
    check("drive_manifest tro TMS 18/09 -> chi xoa 10/09 + 18/09, giu 20/09 + 24/09 (%s)" % got, got == sorted(T[:2]))
    # Cung ten nhung id Drive khac / thieu id (Drive thay noi dung giu ten) -> noi dung moi chua nap, khong xoa
    for tag, drive_id, db_id in (("id Drive moi", "1IdMoi", "id-" + T[3]), ("drive thieu id", None, "id-" + T[3]),
                                 ("drive id rong", "", ""), ("DB thieu id", "id-" + T[3], None),
                                 ("id kieu so", 5, 5)):
        manifests(t, drive={"TMS": T[3], "DJVN": D[2]}, loaded={T[3]: "ok", D[2]: "ok"})
        with open(os.path.join(t, "drive_manifest.json")) as f:
            dm = json.load(f)
        dm["files"]["TMS"]["id"] = drive_id
        with open(os.path.join(t, "drive_manifest.json"), "w") as f:
            json.dump(dm, f)
        with open(os.path.join(t, "load_manifest.json")) as f:
            lmj = json.load(f)
        lmj["dbs"]["db_0"]["id"] = db_id
        with open(os.path.join(t, "load_manifest.json"), "w") as f:
            json.dump(lmj, f)
        lines = []
        got = picked(t, lines)
        check("%s -> giu moi TMS + ly do id, DJVN van xoa (%s)" % (tag, got), got == sorted(D)
              and [x for x in lines if x.startswith("TMS: BO QUA") and "id Drive khac" in x])
    # Ten ban moi nhat tro file nha may khac (sua tay) -> khong co moc, giu het
    manifests(t, drive={"TMS": D[2]}, loaded={D[2]: "ok"})
    check("drive TMS tro file DJVN -> khong xoa TMS", not [x for x in picked(t) if x.startswith("TMS")])
    # Manifest hong -> khong co gi 'nap OK' -> khong xoa
    with open(os.path.join(t, "load_manifest.json"), "w") as f:
        f.write("{hong")
    check("load_manifest hong -> khong xoa gi", picked(t) == [])
    os.remove(os.path.join(t, "load_manifest.json"))  # file cua chinh test trong mkdtemp
    check("khong co load_manifest -> khong xoa gi", picked(t) == [])
finally:
    shutil.rmtree(t, ignore_errors=True)

# Log job > 30 dem
t = tempfile.mkdtemp(prefix="sun_test_don_dep_")
try:
    names = ["2026-08-01.log", "2026-08-26.log", "2026-08-27.log", "2026-09-26.log", "2026-08-01.jsonl", "bao-cao.md",
             "job_dem.lock", "x.log", "2026-02-30.log", "2026-08-0１.log", "2026-08-01.log.1", "a2026-08-01.log",
             "trang-thai.json"]
    for x in names:
        touch(t, x)
    got = sorted(os.path.basename(p) for p in dd.pick_logs(t, TODAY, 30))
    check("log > 30 dem: chi 2026-08-01.log, 2026-08-26.log (%s)" % got, got == ["2026-08-01.log", "2026-08-26.log"])
    check("thu muc log khong co -> rong", dd.pick_logs(os.path.join(t, "khong_co"), TODAY) == [])
    # --snap tro vao thu muc rong trong mkdtemp: khong de main() quet snapshot that ($DW_API_SNAPSHOTS)
    os.makedirs(os.path.join(t, "snap_rong"))
    names.append("snap_rong")
    rc = dd.main(["--dest", t, "--log-dir", t, "--hom-nay", "2026-09-26", "--snap", os.path.join(t, "snap_rong")])
    # B05g: <ngay>.jsonl > 30 dem cung bi xoa nhu .log
    check("main: xoa dung 2 log + 1 jsonl, con lai nguyen", rc == 0 and sorted(os.listdir(t)) == sorted(
        set(names) - {"2026-08-01.log", "2026-08-26.log", "2026-08-01.jsonl"}))
finally:
    shutil.rmtree(t, ignore_errors=True)

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
