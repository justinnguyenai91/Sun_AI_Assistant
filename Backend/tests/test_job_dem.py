# -*- coding: utf-8 -*-
"""B05a — job_dem: dieu phoi 14 buoc (B08: + check_api --nguon facts; B30c: + load_eq, load_eq --check, don_dep cuoi;
B12b: + bat_thuong --canh-bao tuy chon truoc don_dep), khoa
rieng, log JSONL + bao-cao.md. KHONG chay buoc that: `python` cua job thay bang script gia (doc `-m app.dw.<buoc>
[--check]`, in dong KET QUA, thoat ma chon truoc).

(1) Du 14 buoc -> ma 0, dung thu tu, moi buoc 1 dong JSONL + dong (tong), bao-cao.md co commit / dia trong.
(2) Hong o buoc dung kho 1 / 4 -> dung dung cho (khong chay buoc sau); hong o buoc 9 (check_api) / 10 (facts) / 11
    (load_eq) / 14 (don_dep) -> cac buoc con lai VAN chay (B30c); ma 1, KET QUA ghi buoc hong dau tien + `cung hong`.
(3) --bo-chup -> khong goi chup_api (dong JSONL bo_qua); mac dinh chi chup Chu nhat gio VN; --chup ep chup.
(3b) don_dep THAT (script gia chuyen sang app.dw.don_dep): job hong truoc don_dep -> khong xoa gi; du -> xoa backup da
     nap OK (chu san pham 26/09: khong giu file backup tren 113).
(4) Khoa: dang giu (khoa moi / job khac dang chay that) -> lan 2 thoat ma 3, khong chay buoc nao; khoa mo coi -> chiem
    lai; chay lai sau hong an toan (khoa da go, log noi tiep).
(5) Moi truong buoc: DW_BACKUP_DIR tuyet doi, .env.dw_reader duoc nap (gia tri khong bao gio in ra), python tuyet doi,
    cwd = Backend; load_raw: analyze_secs + reloaded doc tu load_manifest.json; drive_fetch tai moi -> ghi ten file.
(6) Khong xoa file nao trong thu muc backup / log ngoai don_dep.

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

from datetime import datetime  # noqa: E402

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
name = mod + ("_check" if "--check" in sys.argv[3:] else "") + ("_facts" if "facts" in sys.argv[3:] else "")
cfg = json.loads(os.environ["JOB_GIA"])
with open(cfg["vet"], "a", encoding="utf-8") as f:
    f.write(json.dumps({"buoc": name, "cwd": os.getcwd(), "dest": os.environ.get("DW_BACKUP_DIR"),
                        "mk": os.environ.get("DW_READER_PASSWORD") == cfg["mk"], "argv0": sys.argv[0],
                        "m": sys.argv[1]}) + "\n")
if name == "don_dep" and cfg.get("don_that"):
    os.execv(sys.executable, [sys.executable, "-m", "app.dw.don_dep"] + sys.argv[3:])
with open(cfg["vet"] + ".argv", "a", encoding="utf-8") as f:
    f.write(json.dumps({"buoc": name, "args": sys.argv[3:]}) + "\n")
time.sleep(cfg.get("ngu", {}).get(name, 0))
dest = os.environ.get("DW_BACKUP_DIR")
if name == "drive_fetch" and cfg.get("tai"):
    with open(os.path.join(dest, "drive_manifest.json"), "w") as f:
        json.dump({"files": {"TMS": {"name": cfg["tai"], "complete": True}}}, f)
if name == "load_eq" and cfg.get("eq"):
    with open(os.path.join(dest, "eq_manifest.json"), "w") as f:
        json.dump({"sources": {}, "last_run": {"sources": cfg["eq"]}}, f)
if name == "load_raw" and cfg.get("lm"):
    from datetime import datetime
    now = datetime.now().isoformat(timespec="seconds")
    with open(os.path.join(dest, "load_manifest.json"), "w") as f:
        json.dump({"dbs": {"raw_tms_20260926": {"status": "ok", "analyze_secs": 12.5, "finished_at": now},
                           "raw_djvn_20260920": {"status": "ok", "analyze_secs": 99, "finished_at": "2026-09-23T16:56:07"}},
                   "last_run": {"at": now, "reloaded": ["raw_tms_20260926"], "sources": {"TMS": "nap_xong"}}}, f)
if name == "bat_thuong" and cfg.get("cb", "") is not None:
    # B12b: mac dinh mot dong CANH_BAO_SANG hop le (tong 0); "cb" = dong tu chon, None = khong in
    sys.stdout.flush()
    sys.stdout.buffer.write((cfg.get("cb") or ("CANH_BAO_SANG: " + json.dumps(
        {"ngay": "2026-09-25", "nguong": "5", "bo_chi_so": [], "tong": 0,
         "nha_may": {"FAC01": {"so": 0, "muc": [], "thong_diep": "không có cảnh báo"},
                     "DJVN1": {"so": 0, "muc": [], "thong_diep": "không có cảnh báo"}}}))).encode("utf-8") + b"\n")
    sys.stdout.buffer.flush()
print("dong rac truoc")
print("2026-09-26 INFO %s: %s gia %s" % (name, "KIEM:" if name.endswith("_check") else "KET QUA:", name))
sys.exit(cfg.get("ma", {}).get(name, 0))
'''
ALL = ["drive_fetch", "load_raw", "load_raw_check", "build_core", "build_core_check", "build_sun_core",
       "build_sun_core_check", "chup_api", "check_api", "check_api_facts", "load_eq", "load_eq_check", "bat_thuong",
       "quet_luoc_do", "don_dep"]
VN = jd.VN
THU_BAY = datetime(2026, 9, 26, 1, 30, tzinfo=VN)
CHU_NHAT = datetime(2026, 9, 27, 1, 30, tzinfo=VN)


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

    def run(self, ma=None, ngu=None, chup=True, tai=None, lm=False, reader=True, now=THU_BAY, don_that=False, eq=None,
            **them):
        # them: khoa cau hinh rieng cua script gia (vd cb = dong CANH_BAO_SANG cua buoc bat_thuong, B12b)
        os.environ["JOB_GIA"] = json.dumps(dict({"vet": self.vet, "mk": self.secret, "ma": ma or {}, "ngu": ngu or {},
                                                 "tai": tai, "lm": lm, "don_that": don_that, "eq": eq}, **them))
        lines = []
        rc = jd.run(self.logs, self.dest, chup, self.reader if reader else os.path.join(self.root, "khong_co"),
                    python=self.py, out=lines.append, now=now)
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
                    out += [json.loads(x) for x in f if x.strip().startswith("{")]
        return out

    def close(self):
        shutil.rmtree(self.root, ignore_errors=True)


def all_text(e):
    out = ""
    for name in os.listdir(e.logs):
        with open(os.path.join(e.logs, name), encoding="utf-8", errors="replace") as f:
            out += f.read()
    return out


# ============================================================================ (1) du 14 buoc
e = Env()
try:
    rc, lines = e.run(tai="TMS_backup_2026-09-26_2210.sql", lm=True)
    tr = e.traces()
    check("du 14 buoc -> ma 0 (%s, %s)" % (rc, lines[-1:]), rc == 0 and lines[-1].startswith("KET QUA: DU 15 buoc"))
    with open(e.vet + ".argv", encoding="utf-8") as f:
        argv = [json.loads(x) for x in f if x.strip()]
    keep = [a["args"] for a in argv if a["buoc"] == "load_raw" and a["args"] == ["--keep-newest-only"]]
    check("dung thu tu 15 buoc + keep load_raw --keep-newest-only (%s)" % [t["buoc"] for t in tr],
          [t["buoc"] for t in tr] == ALL + ["load_raw"] and len(keep) == 1)
    check("moi buoc: python -m app.dw.<buoc>, cwd = Backend", all(t["m"] == "-m" and t["cwd"] == jd.BACKEND for t in tr))
    check("DW_BACKUP_DIR tuyet doi = dest", all(t["dest"] == os.path.abspath(e.dest) and os.path.isabs(t["dest"])
                                               for t in tr))
    check("DW_READER_PASSWORD nap tu file (ky tu dac biet giu nguyen)", all(t["mk"] for t in tr))
    js = e.jsonl()
    keep = [r for r in js if r["buoc"] == "load_raw --keep-newest-only"]
    steps = [r for r in js if r["buoc"] != "(tong)" and r["buoc"] != "load_raw --keep-newest-only"]
    tot = [r for r in js if r["buoc"] == "(tong)"]
    check("15 dong JSONL buoc + 1 dong keep + 1 dong (tong) (%d, %d, %d)" % (len(steps), len(keep), len(tot)),
          len(steps) == 15 and len(keep) == 1 and len(tot) == 1
          and set(keep[0]) == {"run", "commit", "buoc", "ket_thuc", "ma", "ket_qua"} and keep[0]["ma"] == 0)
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
    check("bao-cao.md: commit, dia trong, 14 buoc, NAP LAI", "Commit:" in rep and "Đĩa trống" in rep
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

# ============================================================================ (2) hong o buoc 1 / 4 / 9 / 10 / 11 / 14
# (so buoc, ten buoc gia, ten buoc cua job_dem). Buoc dung kho (1..7) hong -> dung; sau do (B30c) moi buoc van chay
for idx, fake, name in ((1, "drive_fetch", "drive_fetch"), (4, "build_core", "build_core"),
                        (9, "check_api", "check_api"), (10, "check_api_facts", "check_api --nguon facts"),
                        (11, "load_eq", "load_eq"), (15, "don_dep", "don_dep")):
    e = Env()
    try:
        rc, lines = e.run(ma={fake: 2 if fake.startswith("check_api") else 1})
        tr = [t["buoc"] for t in e.traces()]
        ran = ALL[:idx] if name in jd.BUOC_KHO else ALL
        check("hong buoc %d %s -> %s (%s)" % (idx, name, "dung dung cho" if name in jd.BUOC_KHO else "chay het",
                                               tr), tr == ran)
        check("hong buoc %d -> ma 1, KET QUA HONG o buoc %d (%s)" % (idx, idx, lines[-1:]),
              rc == 1 and lines[-1].startswith("KET QUA: HONG o buoc %d %s" % (idx, name)))
        js = e.jsonl()
        tot = [r for r in js if r["buoc"] == "(tong)"][0]
        check("hong buoc %d -> JSONL %d buoc, (tong) hong=%s" % (idx, len(ran), tot["hong"]),
              len([r for r in js if r["buoc"] != "(tong)"]) == len(ran) and tot["hong"] == name and tot["ma"] == 1)
        rep = open(os.path.join(e.logs, "bao-cao.md"), encoding="utf-8").read()
        check("hong buoc %d -> bao-cao.md ghi HỎNG" % idx, "HỎNG ở %s" % name in rep)
        check("hong buoc %d -> khoa da go" % idx, not os.path.exists(os.path.join(e.logs, jd.LOCK_NAME)))
        # (4) chay lai sau hong an toan: du 14 buoc
        e.reset_trace()
        rc, lines = e.run()
        check("chay lai sau hong buoc %d -> du 14 buoc + keep (%s)" % (idx, lines[-1:]),
              rc == 0 and [t["buoc"] for t in e.traces()] == ALL + ["load_raw"])
    finally:
        e.close()

# B30c: check_api + load_eq cung hong -> HONG o buoc hong DAU TIEN, buoc kia ghi `cung hong`; don_dep van chay
e = Env()
try:
    rc, lines = e.run(ma={"check_api": 2, "load_eq": 1})
    tr = [t["buoc"] for t in e.traces()]
    check("check_api + load_eq hong -> chay het 14 buoc (%s)" % tr, tr == ALL)
    check("-> HONG o buoc 9 check_api, cung hong 11 load_eq (%s)" % lines[-1:],
          rc == 1 and lines[-1].startswith("KET QUA: HONG o buoc 9 check_api") and "cung hong: 11 load_eq" in lines[-1])
    tot = [r for r in e.jsonl() if r["buoc"] == "(tong)"][0]
    check("-> (tong) hong=check_api, hong_them=[11 load_eq] (%s)" % tot.get("hong_them"),
          tot["hong"] == "check_api" and tot.get("hong_them") == ["11 load_eq"])
    st = jd.read_status(e.logs)
    check("-> trang-thai buoc_hong '9 check_api', thong_diep co cung hong (%s)" % st.get("thong_diep"),
          st["buoc_hong"] == "9 check_api" and "cung hong: 11 load_eq" in st["thong_diep"])
    # load_eq hong -> load_eq --check van chay (kiem ban cu con nguyen), don_dep chay cuoi
    e.reset_trace()
    rc, lines = e.run(ma={"load_eq": 1})
    tr = [t["buoc"] for t in e.traces()]
    check("load_eq hong -> check_api truoc no da chay, --check + don_dep sau no van chay (%s)" % tr,
          rc == 1 and tr == ALL and lines[-1].startswith("KET QUA: HONG o buoc 11 load_eq"))
finally:
    e.close()

# (5) ghim keep: BUOC_KHO hong -> dem KHONG DU -> keep KHONG chay, don_dep KHONG chay
e = Env()
try:
    rc, lines = e.run(ma={"build_core": 1})
    tr = [t["buoc"] for t in e.traces()]
    check("BUOC_KHO hong -> dem KHONG DU, khong keep, khong don_dep (%s)" % tr,
          rc == 1 and "don_dep" not in tr and tr.count("load_raw") == 1
          and not [r for r in e.jsonl() if r["buoc"] == "load_raw --keep-newest-only"]
          and "keep_newest_only" not in " ".join(lines))
finally:
    e.close()

# ============================================================================ (3) lich chup
e = Env()
try:
    rc, lines = e.run(chup=False)
    tr = [t["buoc"] for t in e.traces()]
    check("--bo-chup -> khong goi chup_api, 14 buoc + keep (%s)" % tr, rc == 0 and tr == [x for x in ALL if x != "chup_api"] + ["load_raw"])
    skip = [r for r in e.jsonl() if r["buoc"] == "chup_api"]
    check("--bo-chup -> dong JSONL chup_api bo_qua", len(skip) == 1 and skip[0].get("bo_qua") is True)
    check("--bo-chup -> KET QUA ghi (bo chup)", "(bo chup)" in lines[-1])
    # Mac dinh (chup=None): thu Bay gio VN -> bo chup; Chu nhat -> chup
    e.reset_trace()
    rc, lines = e.run(chup=None, now=THU_BAY)
    check("mac dinh, thu Bay VN -> bo chup_api (%s)" % [x for x in lines if "chup_api" in x],
          rc == 0 and "chup_api" not in [t["buoc"] for t in e.traces()]
          and [x for x in lines if "chup_api: BO QUA (khong phai Chu nhat" in x])
    e.reset_trace()
    rc, lines = e.run(chup=None, now=CHU_NHAT)
    check("mac dinh, Chu nhat VN -> chup_api + keep", rc == 0 and [t["buoc"] for t in e.traces()] == ALL + ["load_raw"])
    # 20:00 UTC thu Bay = 03:00 Chu nhat gio VN -> van la Chu nhat (lich theo gio VN, khong theo gio may)
    e.reset_trace()
    rc, lines = e.run(chup=None, now=datetime(2026, 9, 26, 20, 0, tzinfo=jd.dt.timezone.utc))
    check("20:00 UTC thu Bay = Chu nhat VN -> chup", "chup_api" in [t["buoc"] for t in e.traces()])
    check("ten log theo ngay VN (2026-09-27.log)", os.path.exists(os.path.join(e.logs, "2026-09-27.log")))
    e.reset_trace()
    rc, lines = e.run(chup=True, now=THU_BAY)
    check("--chup thu Bay -> chup", "chup_api" in [t["buoc"] for t in e.traces()])
    with open(e.vet + ".argv", encoding="utf-8") as f:
        argv = [json.loads(x) for x in f if x.strip()]
    dd = [a["args"] for a in argv if a["buoc"] == "don_dep"][-1]
    check("don_dep nhan --log-dir tuyet doi + --hom-nay ngay VN (%s)" % dd,
          dd == ["--log-dir", os.path.abspath(e.logs), "--hom-nay", "2026-09-26"])
finally:
    e.close()

# ============================================================================ (3b) don_dep that trong job
B = ["TMS_backup_2026-09-%02d_2210.sql" % d for d in (18, 20, 24, 25)] + ["DJVN_backup_2026-09-20_2230.sql"]


def seed_backups(e):
    for name in B + ["ghi_chu.sql", "TMS_backup_2026-09-01_2210.sql.part"]:
        with open(os.path.join(e.dest, name), "w") as f:
            f.write("x" * 10)
    with open(os.path.join(e.dest, "drive_manifest.json"), "w") as f:
        json.dump({"files": {"TMS": {"name": B[3], "id": "id-t", "complete": True},
                             "DJVN": {"name": B[4], "id": "id-d", "complete": True}}}, f)
    with open(os.path.join(e.dest, "load_manifest.json"), "w") as f:
        json.dump({"dbs": {"raw_tms_20260925": {"status": "ok", "file": B[3], "id": "id-t"},
                           "raw_djvn_20260920": {"status": "ok", "file": B[4], "id": "id-d"}},
                   "last_run": {"ok": True, "sources": {"TMS": "nap_xong", "DJVN": "da_co"}}}, f)


for fail in ("load_raw", "build_core_check", "build_sun_core"):
    e = Env()
    try:
        seed_backups(e)
        before = sorted(os.listdir(e.dest))
        rc, lines = e.run(ma={fail: 1}, don_that=True)
        check("job hong o %s -> don_dep khong chay, khong xoa file nao (%s)" % (fail, lines[-1:]),
              rc == 1 and sorted(os.listdir(e.dest)) == before)
    finally:
        e.close()
# B30c: load_eq hong cho TMS (eq_manifest last_run TMS = loi) -> job HONG nhung don_dep VAN chay (buoc cuoi) va giu moi
# backup TMS; DJVN (eq nap_xong) don binh thuong
e = Env()
try:
    seed_backups(e)
    with open(os.path.join(e.dest, "DJVN_backup_2026-09-19_2230.sql"), "w") as f:
        f.write("x" * 10)
    rc, lines = e.run(ma={"load_eq": 1}, don_that=True, eq={"TMS": "loi", "DJVN": "nap_xong"})
    left = sorted(os.listdir(e.dest))
    check("load_eq hong TMS -> job ma 1, don_dep chay, giu moi backup TMS, xoa DJVN cu (%s)" % left,
          rc == 1 and set(B[:4]) <= set(left) and "DJVN_backup_2026-09-19_2230.sql" not in left and B[4] in left)
    check("load_eq hong TMS -> log noi ly do giu TMS", "lan load_eq gan nhat bao TMS = 'loi'" in all_text(e))
finally:
    e.close()
# Tester B30c: load_eq chet (SIGKILL / qua gio / ngoai le khong bat) KHONG ghi last_run -> eq_manifest con last_run cu
# (nap_xong dem truoc). don_dep chi doc last_run -> van don ban cu; dieu KHONG duoc mat: ban vua nap (B[3] TMS, B[4]
# DJVN) phai con de load_eq dem sau nap lai tu dia, khong phai tai lai tu Drive.
e = Env()
try:
    seed_backups(e)
    with open(os.path.join(e.dest, "eq_manifest.json"), "w") as f:
        json.dump({"sources": {}, "last_run": {"at": "2026-09-25T01:40:00", "sources": {"TMS": "nap_xong",
                                                                                         "DJVN": "nap_xong"}}}, f)
    rc, lines = e.run(ma={"load_eq": 137}, don_that=True)
    left = sorted(os.listdir(e.dest))
    check("load_eq chet khong ghi last_run -> job ma 1, ban vua nap TMS/DJVN van con (%s)" % left,
          rc == 1 and B[3] in left and B[4] in left and lines[-1].startswith("KET QUA: HONG o buoc 11 load_eq"))
    tr = [t["buoc"] for t in e.traces()]
    check("load_eq chet -> load_eq --check + canh bao + don_dep van chay (%s)" % tr,
          tr[-5:] == ["load_eq", "load_eq_check", "bat_thuong", "quet_luoc_do", "don_dep"])
finally:
    e.close()
# Tester B30c: chi load_eq --check hong (nap bao nap_xong) -> dem HONG o buoc 12, don_dep van chay
e = Env()
try:
    seed_backups(e)
    rc, lines = e.run(ma={"load_eq_check": 1}, don_that=True, eq={"TMS": "nap_xong", "DJVN": "da_co"})
    check("chi load_eq --check hong -> HONG o buoc 12, don_dep chay (%s)" % lines[-1:],
          rc == 1 and lines[-1].startswith("KET QUA: HONG o buoc 12 load_eq --check")
          and [t["buoc"] for t in e.traces()][-1] == "don_dep")
finally:
    e.close()
e = Env()
try:
    seed_backups(e)
    os.makedirs(e.logs)
    for name in ("2026-08-01.log", "2026-08-26.log", "2026-08-27.log", "2026-08-01.jsonl", "2026-08-27.jsonl", "x.log"):
        with open(os.path.join(e.logs, name), "w") as f:
            f.write("x")
    # B05g: don_dep that doc DW_API_SNAPSHOTS nhu chup_api -> tro vao mkdtemp cua test, khong bao gio snapshot that
    snap = os.path.join(e.root, "snap")
    tmp_cu = os.path.join(snap, "TMS", ".2026-09-10.ab12cd_9.tmp")
    tmp_moi = os.path.join(snap, "DJVN", ".2026-09-20.zz99yy_0.tmp")
    for d in (tmp_cu, tmp_moi):
        os.makedirs(d)
        with open(os.path.join(d, "0123456789abcdef0123.json.gz"), "w") as f:
            f.write("x")
    old_snap = os.environ.get("DW_API_SNAPSHOTS")
    os.environ["DW_API_SNAPSHOTS"] = snap
    try:
        rc, lines = e.run(don_that=True)
    finally:
        if old_snap is None:
            os.environ.pop("DW_API_SNAPSHOTS", None)
        else:
            os.environ["DW_API_SNAPSHOTS"] = old_snap
    check("job du + don_dep that -> ma 0 (%s)" % lines[-1:], rc == 0)
    left = sorted(os.listdir(e.dest))
    # Chu san pham 27/09 (B05m): xoa ban cu hon ban da nap OK, giu ban vua nap (B[3] TMS, B[4] DJVN) toi dem sau
    check("don_dep: xoa backup cu hon ban da nap, giu ban vua nap + ten la / .part / manifest (%s)" % left,
          not set(B[:3]) & set(left) and B[3] in left and B[4] in left
          and "ghi_chu.sql" in left and "TMS_backup_2026-09-01_2210.sql.part" in left
          and "drive_manifest.json" in left and "load_manifest.json" in left)
    logs = sorted(os.listdir(e.logs))
    check("don_dep: xoa log + jsonl > 30 dem (2026-08-01, 2026-08-26), giu 2026-08-27 / x.log (%s)" % logs,
          "2026-08-01.log" not in logs and "2026-08-26.log" not in logs and "2026-08-27.log" in logs
          and "2026-08-01.jsonl" not in logs and "2026-08-27.jsonl" in logs and "x.log" in logs)
    check("don_dep: xoa thu muc tam chup > 7 ngay (09-10), giu 09-20",
          not os.path.exists(tmp_cu) and os.path.isdir(tmp_moi))
    dd = [r for r in e.jsonl() if r["buoc"] == "don_dep"][-1]
    check("don_dep: KET QUA ghi so file xoa (%s)" % dd["ket_qua"],
          dd["ket_qua"].startswith("KET QUA: DU xoa 6 file, 1 thu muc tam"))
    check("don_dep: log ghi tung file da xoa", all(("DA XOA %s" % os.path.join(e.dest, b)) in all_text(e)
                                                   for b in B[:3]))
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
    check("khoa mo coi -> chiem lai, du 15 buoc + keep (%s)" % lines[-1:], rc == 0 and len(e.traces()) == 16)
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
            "sys.exit(jd.run(%r, %r, True, %r, python=%r, out=lambda s: None))"
            % (BACKEND, e.logs, e.dest, e.reader, e.py))
    p = subprocess.Popen([sys.executable, "-c", code], cwd=BACKEND)
    lock = os.path.join(e.logs, jd.LOCK_NAME)
    for _ in range(100):
        if os.path.exists(lock):
            break
        time.sleep(0.05)
    os.environ["JOB_GIA"] = json.dumps({"vet": e.vet + ".2", "mk": e.secret})
    lines = []
    rc2 = jd.run(e.logs, e.dest, True, e.reader, python=e.py, out=lines.append)
    rc1 = p.wait(timeout=120)
    check("job 2 khi job 1 dang chay -> ma 3 (%s, %s)" % (rc2, lines[-1:]), rc2 == jd.EXIT_LOCKED)
    check("job 2 khong chay buoc nao", not os.path.exists(e.vet + ".2"))
    check("job 1 van du 15 buoc + keep (ma %s)" % rc1, rc1 == 0 and len(e.traces()) == 16)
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
check("buoc: 14, check sau moi buoc dung, chup truoc check_api, facts sau check_api, eq SAU check_api, canh bao truoc"
      " don_dep, don_dep CUOI",
      [s.name for s in jd.STEPS] == ["drive_fetch", "load_raw", "load_raw --check", "build_core", "build_core --check",
                                     "build_sun_core", "build_sun_core --check", "chup_api", "check_api",
                                     "check_api --nguon facts", "load_eq", "load_eq --check", "bat_thuong --canh-bao",
                                     "quet_luoc_do", "don_dep"]
      and jd.STEPS[13] == jd.Buoc("quet_luoc_do", "quet_luoc_do", ("--json", "{log_dir}/luoc_do_mes.json", "--so-sanh"))
      and jd.STEPS[12] == jd.Buoc("bat_thuong --canh-bao", "bat_thuong", ("--canh-bao",))
      and jd.STEPS[9].args == ("--nguon", "facts") and jd.STEPS[-1].module == "don_dep")
check("BUOC_KHO = 7 buoc dau (dung kho)", jd.BUOC_KHO == {s.name for s in jd.STEPS[:7]})

# ============================================================================ (7) B12b: canh bao sang (buoc tuy chon)
from app.dw import bat_thuong as bt  # noqa: E402

check("canh bao: tuy chon, khong thuoc BUOC_KHO, han rieng 900 s (khong dung STEP_TIMEOUT)",
      jd.BUOC_TUY_CHON == {"bat_thuong --canh-bao", "quet_luoc_do"} and not (jd.BUOC_TUY_CHON & jd.BUOC_KHO)
      and jd.CANH_BAO_TIMEOUT == 900 and jd.CANH_BAO_TIMEOUT < jd.STEP_TIMEOUT)
check("CANH_BAO_TAG = chuoi bat_thuong in", jd.CANH_BAO_TAG == "CANH_BAO_SANG:"
      and 'print("CANH_BAO_SANG: "' in open(os.path.join(BACKEND, "app", "dw", "bat_thuong.py"), encoding="utf-8").read())

NGAY_CB = "2026-10-12"


def uv(fac, line, cs, x, med, diem, ghi_chu=""):
    return {"nha_may": fac, "ngay": NGAY_CB, "line_code": line, "chi_so": cs, "don_vi": bt.DON_VI[cs], "gia_tri": x,
            "trung_vi_nen": med, "diem": diem, "huong": "tăng" if not diem.startswith("-") else "giảm",
            "ghi_chu": ghi_chu}


def cb_line(kq):
    # Dung dung chuoi bat_thuong.main in (sort_keys, ensure_ascii=False)
    return "CANH_BAO_SANG: " + json.dumps(kq, ensure_ascii=False, sort_keys=True)


def run_cb(e, **kw):
    e.reset_trace()
    rc, lines = e.run(**kw)
    js = e.jsonl()
    tot = [r for r in js if r["buoc"] == "(tong)"][-1]
    # cung ngay -> cung file jsonl: chi lay dong cua lan chay nay
    rec = [r for r in js if r["buoc"] == "bat_thuong --canh-bao" and r["run"] == tot["run"]]
    rep = open(os.path.join(e.logs, "bao-cao.md"), encoding="utf-8").read()
    # Bao cao: chi muc cua lan chay moi nhat (dau tien) — moi lan chay mot muc "## "
    rep1 = rep.split("\n## ")[1] if "\n## " in rep else rep
    return rc, lines, (rec[-1] if rec else None), tot, rep1, [t["buoc"] for t in e.traces()]


# Hai nha may, du hai loai, ghi chu co "|" va xuong dong; so la chuoi da lam tron cua bat_thuong (chep nguyen)
KQ2 = bt.canh_bao([uv("FAC01", "L|01", "dung_may_phut", "1234.5", "30", "12.35", "may A | may B\ndong 2"),
                   uv("FAC01", "L02", "san_luong", "10", "800.25", "-7.10"),
                   uv("DJVN1", "D7", "loi_lk_lan", "9", "1", "5", "nhap tay")], NGAY_CB, co_du_lieu={"FAC01", "DJVN1"})
e = Env()
try:
    rc, lines, rec, tot, rep, tr = run_cb(e, cb=cb_line(KQ2))
    check("cb 2 nha may: dem DU 15 buoc, khong canh bao 'canh bao sang' (%s)" % lines[-1:],
          rc == 0 and lines[-1].startswith("KET QUA: DU 15 buoc") and not [w for w in tot["canh_bao"]
                                                                            if "canh bao sang" in w])
    check("cb: JSONL luu nguyen dict (%s)" % (rec or {}).get("canh_bao_sang", {}).get("tong"),
          rec and rec.get("canh_bao_sang") == json.loads(json.dumps(KQ2)) and "canh_bao_sang_loi" not in rec)
    check("cb: tieu de ngay + nguong", "### Cảnh báo sáng — 2026-10-12 (ngưỡng 5)" in rep)
    check("cb: moi nha may mot dong so", "- FAC01: 2 cảnh báo" in rep and "- DJVN1: 1 cảnh báo" in rep)
    check("cb: so chep nguyen (1234.5 / 30, 12.35, -7.10, 800.25)",
          "| FAC01 | L/01 | dung_may_phut | 1234.5 phút / 30 phút | 12.35 (tăng) | sự cố thật |" in rep
          and "| 10 sp / 800.25 sp | -7.10 (giảm) | bất thường số liệu |" in rep)
    check("cb: '|' trong ghi chu -> '/', xuong dong khong pha bang", "may A / may B dong 2 |" in rep
          and "L|01" not in rep)
    check("cb: ghi chu loai (H22) moi loai mot lan", rep.count("*sự cố thật*:") == 1
          and rep.count("*bất thường số liệu*:") == 1 and "Luật chủ SP 07/10" in rep)
    check("cb: don_dep van la buoc cuoi CUA STEPS, keep cuoi dem", tr[-4:] == ["bat_thuong", "quet_luoc_do", "don_dep", "load_raw"])

    # tong 0
    kq0 = bt.canh_bao([], NGAY_CB, co_du_lieu={"FAC01", "DJVN1"})
    rc, lines, rec, tot, rep, tr = run_cb(e, cb=cb_line(kq0))
    check("cb tong 0 -> 'không có cảnh báo' moi nha may", rc == 0 and "- FAC01: không có cảnh báo" in rep
          and "- DJVN1: không có cảnh báo" in rep and "Không có số đo" not in rep.split("Cảnh báo sáng")[1])

    # Mot nha may khong co du lieu -> ghi ro, khong ghi 0
    kq1 = bt.canh_bao([uv("FAC01", "L02", "dung_line_phut", "300", "20", "9")], NGAY_CB, co_du_lieu={"FAC01"})
    rc, lines, rec, tot, rep, tr = run_cb(e, cb=cb_line(kq1))
    check("cb DJVN1 khong co du lieu -> 'không có dữ liệu ngày này', khong '0 cảnh báo'",
          "- DJVN1: không có dữ liệu ngày này" in rep and "DJVN1: 0" not in rep and "- FAC01: 1 cảnh báo" in rep)

    # ngay None (kho rong) — dung dang chay_canh_bao in
    kqn = bt.chay_canh_bao(lambda sql: [{"ngay": None}], hom_nay=datetime(2026, 10, 13).date())
    rc, lines, rec, tot, rep, tr = run_cb(e, cb=cb_line(kqn))
    check("cb ngay None -> 'chưa có ngày dữ liệu' + 'kho chưa có dữ liệu', khong ghi 0 (%s)" % kqn,
          rc == 0 and "### Cảnh báo sáng — chưa có ngày dữ liệu (ngưỡng 5)" in rep and "kho chưa có dữ liệu" in rep
          and "- FAC01: không có dữ liệu ngày này" in rep and "0 cảnh báo" not in rep)

    # Buoc tra ma 1 (ke ca co dong tag hop le) -> dem DU, don_dep chay, canh bao + "Không có số đo"
    rc, lines, rec, tot, rep, tr = run_cb(e, cb=cb_line(KQ2), ma={"bat_thuong": 1})
    check("cb ma 1 -> dem DU 13 buoc (buoc tuy chon khong tinh xong) (%s)" % lines[-1:],
          rc == 0 and lines[-1].startswith("KET QUA: DU 14 buoc") and "canh bao sang: ma 1" in lines[-1])
    check("cb ma 1 -> don_dep van chay (cuoi STEPS), keep cuoi dem", tr[-4:] == ["bat_thuong", "quet_luoc_do", "don_dep", "load_raw"])
    check("cb ma 1 -> (tong) ma 0, hong None, canh_bao co dong (%s)" % tot["canh_bao"],
          tot["ma"] == 0 and tot["hong"] is None and [w for w in tot["canh_bao"] if w.startswith("canh bao sang: ma 1")])
    check("cb ma 1 -> khong tin dong tag (khong luu canh_bao_sang)", "canh_bao_sang" not in rec)
    check("cb ma 1 -> bao cao 'Không có số đo', dem ĐỦ", "Không có số đo (ma 1" in rep and "— ĐỦ" in rep
          and "- FAC01: 2" not in rep)
    st = jd.read_status(e.logs)
    check("cb ma 1 -> trang-thai DAT, thong_diep co canh bao sang (%s)" % st.get("thong_diep"),
          st["ket_qua"] == jd.KQ_DAT and "canh bao sang" in st["thong_diep"])

    # Tag hong / thieu / sai dang -> canh bao noi ro ly do, dem van DU
    sai_so = json.loads(json.dumps(KQ2))
    sai_so["nha_may"]["FAC01"]["so"] = 5  # so khong khop danh sach -> khong in so mau thuan
    for cb, why in (("CANH_BAO_SANG: {hong", "khong phai JSON"), (None, "khong co dong CANH_BAO_SANG:"),
                    ("CANH_BAO_SANG: " + "[" * 100000, "khong phai JSON"), (cb_line(sai_so), "sai dang"),
                    ('CANH_BAO_SANG: {"ngay": "x", "nguong": "5", "tong": NaN, "nha_may": {}}', "sai dang"),
                    ("CANH_BAO_SANG: []", "sai dang")):
        rc, lines, rec, tot, rep, tr = run_cb(e, cb=cb)
        check("cb tag %r -> DU, canh bao '%s', don_dep chay (cuoi STEPS), keep cuoi dem (%s)" % ((cb or "")[:30], why, tot["canh_bao"]),
              rc == 0 and [w for w in tot["canh_bao"] if w.startswith("canh bao sang: ") and why in w]
              and tr[-2:] == ["don_dep", "load_raw"] and "Không có số đo" in rep and "canh_bao_sang" not in rec)

    # Qua gio: han rieng (khong doi 4 gio), khong treo, dem DU, don_dep chay
    saved = (jd.CANH_BAO_TIMEOUT, jd.HEARTBEAT)
    jd.CANH_BAO_TIMEOUT, jd.HEARTBEAT = 1, 0.2
    try:
        t0 = time.time()
        rc, lines, rec, tot, rep, tr = run_cb(e, ngu={"bat_thuong": 60})
        dt_s = time.time() - t0
    finally:
        jd.CANH_BAO_TIMEOUT, jd.HEARTBEAT = saved
    check("cb qua gio -> dung sau ~1 s (%.1f s), dem DU, don_dep chay (cuoi STEPS), keep cuoi dem" % dt_s,
          dt_s < 30 and rc == 0 and tr[-2:] == ["don_dep", "load_raw"])
    check("cb qua gio -> canh bao 'qua gio' (%s)" % tot["canh_bao"],
          [w for w in tot["canh_bao"] if w.startswith("canh bao sang: qua gio")])

    # Buoc dung kho hong -> khong chay canh bao, bao cao khong co muc
    rc, lines, rec, tot, rep, tr = run_cb(e, cb=cb_line(KQ2), ma={"build_core": 1})
    check("BUOC_KHO hong -> khong chay bat_thuong, khong muc Cảnh báo sáng (%s)" % tr,
          rc == 1 and "bat_thuong" not in tr and rec is None and "Cảnh báo sáng" not in rep)
finally:
    e.close()

# Bao cao doc JSONL cu / bi sua tay: khong bao gio nem
for bad in ({"buoc": "x"}, {"canh_bao_sang": {"tong": "x"}}, {"canh_bao_sang": KQ2, "canh_bao_sang_loi": None},
            {"canh_bao_sang": {"ngay": None, "nguong": "5", "tong": 1, "nha_may": {}}}):
    try:
        out_l = jd._canh_bao_lines(bad)
        ok = isinstance(out_l, list) and out_l[0].startswith("### Cảnh báo sáng")
    except Exception as ex:  # noqa: BLE001
        ok, out_l = False, ex
    check("_canh_bao_lines(%s) khong nem (%s)" % (str(bad)[:40], str(out_l)[:80]), ok)
check("_canh_bao_lines: dict sai dang -> 'Không có số đo'",
      "Không có số đo" in "\n".join(jd._canh_bao_lines({"canh_bao_sang": {"tong": "x"}})))
saved_raw = jd._canh_bao_lines_raw
jd._canh_bao_lines_raw = lambda rec: 1 / 0
try:
    check("_canh_bao_lines: loi bat ky -> 'Không có số đo'", "Không có số đo" in "\n".join(jd._canh_bao_lines({})))
finally:
    jd._canh_bao_lines_raw = saved_raw
thieu = json.loads(json.dumps(KQ2))
thieu["tong"] -= thieu["nha_may"].pop("DJVN1")["so"]
rep_t = "\n".join(jd._canh_bao_lines({"canh_bao_sang": thieu}))
check("JSON thieu han DJVN1 -> 'không có số đo' cho DJVN1, khong '0' (%s)" % rep_t[:120],
      "- DJVN1: không có số đo" in rep_t and "DJVN1: 0" not in rep_t and "- FAC01: 2 cảnh báo" in rep_t)
check("_canh_bao: lay dong tag cuoi", jd._canh_bao("CANH_BAO_SANG: {}\nx CANH_BAO_SANG: " + json.dumps(KQ2))[0] == KQ2)

# MHM-P0: quet_luoc_do tuy chon — luoc do doi (ma 6) chi thanh canh bao, dem van DU, don_dep van chay
e = Env()
try:
    rc, lines, rec, tot, rep, tr = run_cb(e, cb=cb_line(KQ2), ma={"quet_luoc_do": 6})
    check("quet_luoc_do ma 6 (luoc do doi) -> DU 14 buoc + canh bao sang, don_dep cuoi STEPS + keep (%s)" % lines[-1:],
          rc == 0 and lines[-1].startswith("KET QUA: DU 14 buoc") and "canh bao sang: ma 6" in lines[-1]
          and tr[-2:] == ["don_dep", "load_raw"] and tot["hong"] is None)
    rc, lines, rec, tot, rep, tr = run_cb(e, cb=cb_line(KQ2))
    check("quet_luoc_do ma 0 -> khong canh bao, DU 15 buoc (%s)" % lines[-1:],
          rc == 0 and lines[-1].startswith("KET QUA: DU 15 buoc") and not [w for w in tot["canh_bao"]
                                                                           if "canh bao sang" in w])
    args = [a["args"] for a in [json.loads(x) for x in open(e.vet + ".argv", encoding="utf-8")]
            if a["buoc"] == "quet_luoc_do"][-1]
    check("quet_luoc_do nhan --json <log-dir>/luoc_do_mes.json --so-sanh (%s)" % args,
          args == ["--json", os.path.join(e.logs, "luoc_do_mes.json"), "--so-sanh"])
finally:
    e.close()
os.environ.pop("JOB_GIA", None)

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
