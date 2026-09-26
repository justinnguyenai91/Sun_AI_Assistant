# -*- coding: utf-8 -*-
"""B05a — job_dem: dieu phoi 9 buoc, khoa rieng, log JSONL + bao-cao.md. KHONG chay buoc that: `python` cua job
thay bang script gia (doc `-m app.dw.<buoc> [--check]`, in dong KET QUA, thoat ma chon truoc).

(1) Du 9 buoc -> ma 0, dung thu tu, moi buoc 1 dong JSONL + dong (tong), bao-cao.md co commit / dia trong.
(2) Hong o buoc 1 / 4 / 9 -> dung dung cho (khong chay buoc sau), ma 1, KET QUA ghi buoc hong.
(3) --bo-chup -> khong goi chup_api (dong JSONL bo_qua).
(4) Khoa: dang giu (khoa moi / job khac dang chay that) -> lan 2 thoat ma 3, khong chay buoc nao; khoa mo coi -> chiem
    lai; chay lai sau hong an toan (khoa da go, log noi tiep).
(5) Moi truong buoc: DW_BACKUP_DIR tuyet doi, .env.dw_reader duoc nap (gia tri khong bao gio in ra), python tuyet doi,
    cwd = Backend; load_raw: analyze_secs + reloaded doc tu load_manifest.json; drive_fetch tai moi -> ghi ten file.
(6) Khong xoa file nao trong thu muc backup / log.

Thu muc mkdtemp (xoa qua dung bien do). Khong Docker, khong sun_dw, khong MES, khong Groq.
Chay: python tests/test_job_dem.py (tu thu muc Backend).
"""
import io
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import time

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import job_dem as jd  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

logging.basicConfig(level=logging.CRITICAL)
fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


SECRET = "mk-BI-MAT-$(rm -rf x)'\"-khong-duoc-in"
# Buoc gia: ten = module (+ _check). Ghi vet (ten, cwd, DW_BACKUP_DIR, co mat khau, argv0) roi thoat ma chon truoc.
FAKE = r'''
import json, os, sys, time
mod = sys.argv[2].rsplit(".", 1)[-1]
name = mod + ("_check" if "--check" in sys.argv[3:] else "")
cfg = json.loads(os.environ["JOB_GIA"])
with open(cfg["vet"], "a", encoding="utf-8") as f:
    f.write(json.dumps({"buoc": name, "cwd": os.getcwd(), "dest": os.environ.get("DW_BACKUP_DIR"),
                        "mk": os.environ.get("DW_READER_PASSWORD") == cfg["mk"], "argv0": sys.argv[0],
                        "m": sys.argv[1]}) + "\n")
time.sleep(cfg.get("ngu", {}).get(name, 0))
dest = os.environ.get("DW_BACKUP_DIR")
if name == "drive_fetch" and cfg.get("tai"):
    with open(os.path.join(dest, "drive_manifest.json"), "w") as f:
        json.dump({"files": {"TMS": {"name": cfg["tai"], "complete": True}}}, f)
if name == "load_raw" and cfg.get("lm"):
    from datetime import datetime
    now = datetime.now().isoformat(timespec="seconds")
    with open(os.path.join(dest, "load_manifest.json"), "w") as f:
        json.dump({"dbs": {"raw_tms_20260926": {"status": "ok", "analyze_secs": 12.5, "finished_at": now},
                           "raw_djvn_20260920": {"status": "ok", "analyze_secs": 99, "finished_at": "2026-09-23T16:56:07"}},
                   "last_run": {"at": now, "reloaded": ["raw_tms_20260926"], "sources": {"TMS": "nap_xong"}}}, f)
print("dong rac truoc")
print("2026-09-26 INFO %s: %s gia %s" % (name, "KIEM:" if name.endswith("_check") else "KET QUA:", name))
sys.exit(cfg.get("ma", {}).get(name, 0))
'''
ALL = ["drive_fetch", "load_raw", "load_raw_check", "build_core", "build_core_check", "build_sun_core",
       "build_sun_core_check", "chup_api", "check_api"]


class Env:
    """Thu muc tam: backup, log, script gia, file .env.dw_reader gia."""

    def __init__(self):
        self.root = tempfile.mkdtemp(prefix="sun_test_job_dem_")
        self.dest = os.path.join(self.root, "backups")
        self.logs = os.path.join(self.root, "job_dem")
        os.makedirs(self.dest)
        self.fake = os.path.join(self.root, "python_gia.py")
        with open(self.fake, "w", encoding="utf-8") as f:
            f.write(FAKE)
        # Script gia goi bang chinh python dang chay test: `python` cua job = mot file wrapper tuyet doi
        self.py = os.path.join(self.root, "python_gia")
        with open(self.py, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\nexec %s %s \"$@\"\n" % (sys.executable, self.fake))
        os.chmod(self.py, 0o755)
        self.reader = os.path.join(self.root, "env_dw_reader")
        with open(self.reader, "w", encoding="utf-8") as f:
            f.write("# mat khau gia\nDW_READER_PASSWORD='%s'\n" % SECRET.replace("'", ""))
        self.secret = SECRET.replace("'", "")
        self.vet = os.path.join(self.root, "vet.jsonl")

    def run(self, ma=None, ngu=None, bo_chup=False, tai=None, lm=False, reader=True):
        os.environ["JOB_GIA"] = json.dumps({"vet": self.vet, "mk": self.secret, "ma": ma or {}, "ngu": ngu or {},
                                            "tai": tai, "lm": lm})
        lines = []
        rc = jd.run(self.logs, self.dest, bo_chup, self.reader if reader else os.path.join(self.root, "khong_co"),
                    python=self.py, out=lines.append)
        return rc, lines

    def traces(self):
        if not os.path.exists(self.vet):
            return []
        with open(self.vet, encoding="utf-8") as f:
            return [json.loads(x) for x in f if x.strip()]

    def reset_trace(self):
        if os.path.exists(self.vet):
            os.remove(self.vet)  # file cua chinh test trong mkdtemp

    def jsonl(self):
        out = []
        for name in sorted(os.listdir(self.logs)):
            if name.endswith(".jsonl"):
                with open(os.path.join(self.logs, name), encoding="utf-8") as f:
                    out += [json.loads(x) for x in f if x.strip()]
        return out

    def close(self):
        shutil.rmtree(self.root, ignore_errors=True)


def all_text(e):
    out = ""
    for name in os.listdir(e.logs):
        with open(os.path.join(e.logs, name), encoding="utf-8", errors="replace") as f:
            out += f.read()
    return out


# ============================================================================ (1) du 9 buoc
e = Env()
try:
    rc, lines = e.run(tai="TMS_backup_2026-09-26_2210.sql", lm=True)
    tr = e.traces()
    check("du 9 buoc -> ma 0 (%s, %s)" % (rc, lines[-1:]), rc == 0 and lines[-1].startswith("KET QUA: DU 9 buoc"))
    check("dung thu tu 9 buoc (%s)" % [t["buoc"] for t in tr], [t["buoc"] for t in tr] == ALL)
    check("moi buoc: python -m app.dw.<buoc>, cwd = Backend", all(t["m"] == "-m" and t["cwd"] == jd.BACKEND for t in tr))
    check("DW_BACKUP_DIR tuyet doi = dest", all(t["dest"] == os.path.abspath(e.dest) and os.path.isabs(t["dest"])
                                               for t in tr))
    check("DW_READER_PASSWORD nap tu file (ky tu dac biet giu nguyen)", all(t["mk"] for t in tr))
    js = e.jsonl()
    steps = [r for r in js if r["buoc"] != "(tong)"]
    tot = [r for r in js if r["buoc"] == "(tong)"]
    check("9 dong JSONL + 1 dong (tong) (%d, %d)" % (len(steps), len(tot)), len(steps) == 9 and len(tot) == 1)
    keys = {"run", "commit", "so", "buoc", "bat_dau", "ket_thuc", "giay", "ma", "ket_qua"}
    check("dong JSONL du truong %s" % (keys - set(steps[0])), all(keys <= set(r) for r in steps))
    check("ket_qua = dong KET QUA / KIEM cuoi (%s | %s)" % (steps[1]["ket_qua"], steps[2]["ket_qua"]),
          steps[1]["ket_qua"] == "KET QUA: gia load_raw" and steps[2]["ket_qua"] == "KIEM: gia load_raw_check")
    lrr = steps[1]
    check("load_raw: analyze_secs chi DB nap lan nay + reloaded (%s, %s)" % (lrr.get("analyze_secs"), lrr.get("reloaded")),
          lrr.get("analyze_secs") == {"raw_tms_20260926": 12.5} and lrr.get("reloaded") == ["raw_tms_20260926"])
    check("drive_fetch: ghi file tai moi (%s)" % steps[0].get("tai_moi"),
          steps[0].get("tai_moi") == ["TMS_backup_2026-09-26_2210.sql"])
    check("(tong): backup moi, dia trong, khong canh bao backup (%s)" % tot[0],
          tot[0]["backup_moi"] == ["TMS_backup_2026-09-26_2210.sql"] and isinstance(tot[0]["dia_trong_gb"], float)
          and not [w for w in tot[0]["canh_bao"] if "backup" in w] and tot[0]["ma"] == 0)
    rep = open(os.path.join(e.logs, "bao-cao.md"), encoding="utf-8").read()
    check("bao-cao.md: commit, dia trong, 9 buoc, NAP LAI", "Commit:" in rep and "Đĩa trống" in rep
          and rep.count("| gia") == 0 and "KET QUA: gia check_api" in rep and "NẠP LẠI" in rep and "— ĐỦ" in rep)
    check("mat khau khong xuat hien trong log / jsonl / bao cao / stdout",
          e.secret not in all_text(e) and not [x for x in lines if e.secret in x])
    check("log co dong rac cua buoc (stdout noi vao log)", "dong rac truoc" in all_text(e))
    check("khoa da go sau khi xong", not os.path.exists(os.path.join(e.logs, jd.LOCK_NAME)))

    # Lan 2 cung ngay, khong backup moi -> CANH BAO, bao cao co 2 lan chay, log noi tiep
    e.reset_trace()
    rc, lines = e.run()
    tot = [r for r in e.jsonl() if r["buoc"] == "(tong)"]
    check("khong co backup moi -> CANH BAO trong KET QUA va (tong) (%s)" % lines[-1:],
          rc == 0 and "khong co backup moi" in lines[-1] and "khong co backup moi" in " ".join(tot[-1]["canh_bao"]))
    rep = open(os.path.join(e.logs, "bao-cao.md"), encoding="utf-8").read()
    check("bao-cao.md co 2 lan chay + CANH BAO", rep.count("\n## ") == 2 and "**CANH BAO**" in rep)
    # Dia trong < nguong -> CANH BAO
    saved = jd.DISK_WARN_GB
    jd.DISK_WARN_GB = 10 ** 9
    try:
        rc, lines = e.run()
    finally:
        jd.DISK_WARN_GB = saved
    check("dia trong < nguong -> CANH BAO (%s)" % lines[-1:], "dia trong" in lines[-1] and rc == 0)
    # .env.dw_reader thieu -> van chay, co CANH BAO, buoc khong co mat khau
    e.reset_trace()
    rc, lines = e.run(reader=False)
    check("thieu .env.dw_reader -> CANH BAO, van chay", rc == 0 and [x for x in lines if "CANH BAO: khong co" in x]
          and not any(t["mk"] for t in e.traces()))
finally:
    e.close()

# ============================================================================ (2) hong o buoc 1 / 4 / 9
for idx, name in ((1, "drive_fetch"), (4, "build_core"), (9, "check_api")):
    e = Env()
    try:
        rc, lines = e.run(ma={name: 2 if name == "check_api" else 1})
        tr = [t["buoc"] for t in e.traces()]
        check("hong buoc %d %s -> dung dung cho (%s)" % (idx, name, tr), tr == ALL[:idx])
        check("hong buoc %d -> ma 1, KET QUA HONG o buoc %d (%s)" % (idx, idx, lines[-1:]),
              rc == 1 and lines[-1].startswith("KET QUA: HONG o buoc %d %s" % (idx, name)))
        js = e.jsonl()
        tot = [r for r in js if r["buoc"] == "(tong)"][0]
        check("hong buoc %d -> JSONL %d buoc, (tong) hong=%s" % (idx, idx, tot["hong"]),
              len([r for r in js if r["buoc"] != "(tong)"]) == idx and tot["hong"] == name and tot["ma"] == 1)
        rep = open(os.path.join(e.logs, "bao-cao.md"), encoding="utf-8").read()
        check("hong buoc %d -> bao-cao.md ghi HỎNG" % idx, "HỎNG ở %s" % name in rep)
        check("hong buoc %d -> khoa da go" % idx, not os.path.exists(os.path.join(e.logs, jd.LOCK_NAME)))
        # (4) chay lai sau hong an toan: du 9 buoc
        e.reset_trace()
        rc, lines = e.run()
        check("chay lai sau hong buoc %d -> du 9 buoc (%s)" % (idx, lines[-1:]),
              rc == 0 and [t["buoc"] for t in e.traces()] == ALL)
    finally:
        e.close()

# ============================================================================ (3) --bo-chup
e = Env()
try:
    rc, lines = e.run(bo_chup=True)
    tr = [t["buoc"] for t in e.traces()]
    check("--bo-chup -> khong goi chup_api, 8 buoc (%s)" % tr, rc == 0 and tr == [x for x in ALL if x != "chup_api"])
    skip = [r for r in e.jsonl() if r["buoc"] == "chup_api"]
    check("--bo-chup -> dong JSONL chup_api bo_qua", len(skip) == 1 and skip[0].get("bo_qua") is True)
    check("--bo-chup -> KET QUA ghi (bo chup)", "(bo chup)" in lines[-1])
finally:
    e.close()

# ============================================================================ (4) khoa
e = Env()
try:
    os.makedirs(e.logs)
    lock = os.path.join(e.logs, jd.LOCK_NAME)
    with open(lock, "w") as f:
        f.write("token=khac pid=1 at=x\n")
    rc, lines = e.run()
    check("khoa dang giu (moi) -> ma 3, khong chay buoc nao (%s)" % lines[-1:],
          rc == jd.EXIT_LOCKED and not e.traces() and "KHONG CHAY" in lines[-1])
    check("khoa cua ben khac van con nguyen", open(lock).read().startswith("token=khac"))
    old = time.time() - jd.LOCK_STALE_SECS - 60
    os.utime(lock, (old, old))
    rc, lines = e.run()
    check("khoa mo coi -> chiem lai, du 9 buoc (%s)" % lines[-1:], rc == 0 and len(e.traces()) == 9)
    check("khoa mo coi -> go khoa cua minh sau khi xong", not os.path.exists(lock))
    # Gac chiem khoa dang bi ben khac giu (moi) -> nhuong
    with open(lock, "w") as f:
        f.write("token=khac pid=1 at=x\n")
    os.utime(lock, (old, old))
    open(lock + lr.GUARD_SUFFIX, "w").close()
    e.reset_trace()
    rc, lines = e.run()
    check("khoa mo coi nhung ben khac dang giu gac -> nhuong, ma 3", rc == jd.EXIT_LOCKED and not e.traces())
    os.remove(lock + lr.GUARD_SUFFIX)  # file cua chinh test trong mkdtemp
    os.remove(lock)
finally:
    e.close()

# Hai job that chong nhau: job 1 (tien trinh con) dang o buoc ngu 4 s -> job 2 thoat ma 3; job 1 van du
e = Env()
try:
    os.environ["JOB_GIA"] = json.dumps({"vet": e.vet, "mk": e.secret, "ma": {}, "ngu": {"drive_fetch": 4}})
    code = ("import sys; sys.path.insert(0, %r); from app.dw import job_dem as jd; "
            "sys.exit(jd.run(%r, %r, False, %r, python=%r, out=lambda s: None))"
            % (BACKEND, e.logs, e.dest, e.reader, e.py))
    p = subprocess.Popen([sys.executable, "-c", code], cwd=BACKEND)
    lock = os.path.join(e.logs, jd.LOCK_NAME)
    for _ in range(100):
        if os.path.exists(lock):
            break
        time.sleep(0.05)
    os.environ["JOB_GIA"] = json.dumps({"vet": e.vet + ".2", "mk": e.secret})
    lines = []
    rc2 = jd.run(e.logs, e.dest, False, e.reader, python=e.py, out=lines.append)
    rc1 = p.wait(timeout=120)
    check("job 2 khi job 1 dang chay -> ma 3 (%s, %s)" % (rc2, lines[-1:]), rc2 == jd.EXIT_LOCKED)
    check("job 2 khong chay buoc nao", not os.path.exists(e.vet + ".2"))
    check("job 1 van du 9 buoc (ma %s)" % rc1, rc1 == 0 and len(e.traces()) == 9)
finally:
    e.close()

# ============================================================================ (5)(6) linh tinh
e = Env()
try:
    # Khong xoa file nao: file la trong thu muc backup / log con nguyen sau ca lan chay hong
    for d in (e.dest, e.logs):
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "file_la.sql"), "w") as f:
            f.write("x")
    before = {d: sorted(os.listdir(d)) for d in (e.dest,)}
    e.run(ma={"load_raw": 1})
    check("khong xoa file nao trong thu muc backup", sorted(os.listdir(e.dest)) == before[e.dest])
    check("khong xoa file la trong thu muc log", os.path.exists(os.path.join(e.logs, "file_la.sql")))
finally:
    e.close()
check("_last_result: lay dong KET QUA cuoi, cat tien to log",
      jd._last_result("x\n2026 INFO KET QUA: a\nKIEM: b\n2026 INFO KET QUA: c | d\nzzz") == "KET QUA: c | d")
check("_last_result: khong co -> ''", jd._last_result("abc\n") == "")
t = tempfile.mkdtemp(prefix="sun_test_job_dem_")
try:
    p = os.path.join(t, "env")
    with open(p, "w", encoding="utf-8") as f:
        f.write("# c\n\nexport A=1\nB=\"x=y\"\nC='z'\nrac\nD= \n")
    check("read_env_file: export, nhay, dau = trong gia tri", jd.read_env_file(p) == {"A": "1", "B": "x=y", "C": "z",
                                                                                      "D": ""})
finally:
    shutil.rmtree(t, ignore_errors=True)
check("buoc: 9, check sau moi buoc dung, chup truoc check_api", [s.name for s in jd.STEPS] == [
    "drive_fetch", "load_raw", "load_raw --check", "build_core", "build_core --check", "build_sun_core",
    "build_sun_core --check", "chup_api", "check_api"])
os.environ.pop("JOB_GIA", None)

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
