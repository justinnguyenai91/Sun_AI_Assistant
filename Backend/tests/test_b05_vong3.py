# -*- coding: utf-8 -*-
"""B05a vong 3 — quyet dinh chu san pham 26/09 + loi nhe tester vong 2.

(A) chup_api.config: token / feature code ngoai ASCII in duoc, base URL co ? / # -> ma 2, 0 luot, khong tao thu muc,
    khong in token; step_env: DW_READER_PASSWORD rong -> "rong — bo qua", khong dat bien.
(B) drive_fetch: file da bi don_dep xoa ma Drive van la ban da nap OK -> bo qua (0 luot tai); --tai-lai ep tai;
    load_manifest hong / status loi / id khac / ban moi tren Drive -> van tai.
(C) load_raw: manifest tro file da xoa, DB da nap OK -> `da_co`, khong loi; phai nap lai ma file khong con -> loi kem
    cach tai lai.
(D) job_dem trang-thai.json + dong dau bao-cao.md: DAT / KHONG CO BACKUP MOI / HONG o buoc 1-4-9 / buoc con SIGKILL /
    bi khoa (ma 3) / loi Python giua chung / tien trinh job bi SIGKILL; --trang-thai ma 0/1/4/5.

Moi file trong tempfile.mkdtemp() (xoa qua dung bien do). Khong Docker, khong sun_dw, khong MES, khong Drive that,
khong Groq. Chay: python tests/test_b05_vong3.py (tu thu muc Backend).
"""
import datetime as dt
import io
import json
import logging
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx  # noqa: E402

from app.dw import chup_api as cu  # noqa: E402
from app.dw import drive_fetch as df  # noqa: E402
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


def quiet(_):
    pass


ROOT = tempfile.mkdtemp(prefix="sun_test_b05_vong3_")
_seq = [0]


def fresh(tag):
    _seq[0] += 1
    p = os.path.join(ROOT, "%02d_%s" % (_seq[0], tag))
    os.makedirs(p)
    return p


try:
    # ======================================================================== (A) chup_api / step_env
    def mk_client():
        calls = []

        def handler(req):
            calls.append(str(req.url))
            return httpx.Response(200, json={"data": {"content": [], "number": 0, "totalPages": 1}})
        return httpx.Client(transport=httpx.MockTransport(handler)), calls

    URLS = json.dumps({"TMS": "http://mes-tms.gia:9082", "DJVN": "http://mes-djvn.gia:9083"})
    NOW = dt.datetime(2026, 9, 27, 1, 30)
    for tag, env, leak in (
            ("token co dau", {"EXTERNAL_API_TOKEN": "tök-bí-mật"}, "tök-bí-mật"),
            ("token ky tu dieu khien", {"EXTERNAL_API_TOKEN": "tok\x01bimat"}, "bimat"),
            ("token xuong dong giua", {"MES_API_TOKEN": "tok\nbimat"}, "bimat"),
            ("feature code co dau", {"EXTERNAL_API_TOKEN": "tok-gia", "EXTERNAL_API_FEATURE_CODE": "mã"}, "tok-gia"),
            ("base co query", {"EXTERNAL_API_TOKEN": "tok-gia", "MES_FACTORY_BASE_URLS": json.dumps(
                {"TMS": "http://mes-tms.gia:9082?x=1", "DJVN": "http://mes-djvn.gia:9083"})}, "tok-gia"),
            ("base co ? rong", {"EXTERNAL_API_TOKEN": "tok-gia", "MES_FACTORY_BASE_URLS": json.dumps(
                {"TMS": "http://mes-tms.gia:9082?", "DJVN": "http://mes-djvn.gia:9083"})}, "tok-gia"),
            ("base co fragment", {"EXTERNAL_API_TOKEN": "tok-gia", "MES_FACTORY_BASE_URLS": json.dumps(
                {"TMS": "http://mes-tms.gia:9082", "DJVN": "http://mes-djvn.gia:9083/#a"})}, "tok-gia"),
            ("cong la", {"EXTERNAL_API_TOKEN": "tok-gia", "MES_FACTORY_BASE_URLS": json.dumps(
                {"TMS": "http://mes-tms.gia:65536", "DJVN": "http://mes-djvn.gia:9083"})}, "tok-gia")):
        env = dict({"MES_FACTORY_BASE_URLS": URLS}, **env)
        root = fresh("chup_cfg")
        c, calls = mk_client()
        lines = []
        try:
            rc = cu.run(root, client=c, env=env, now=NOW, out=lines.append)
            crash = None
        except Exception as e:  # noqa: BLE001
            rc, crash = None, e
        txt = "\n".join(lines)
        check("chup_api %s -> ma 2, 0 luot, khong thu muc, khong in token (rc %s, loi %r, %s)"
              % (tag, rc, crash, lines[-1:]),
              crash is None and rc == cu.EXIT_CONFIG and not calls and not os.listdir(root)
              and "KHONG CHUP" in lines[-1] and leak not in txt)
    # Doi chung: token ASCII co dau cach ("Bearer x"), cong 65535, feature ASCII -> van chup du
    root = fresh("chup_cfg_ok")
    c, calls = mk_client()
    rc = cu.run(root, client=c, env={"MES_FACTORY_BASE_URLS": json.dumps(
        {"TMS": "http://mes-tms.gia:65535", "DJVN": "http://mes-djvn.gia:9083"}),
        "EXTERNAL_API_TOKEN": "Bearer tok-gia", "EXTERNAL_API_FEATURE_CODE": "SUN_01"}, now=NOW, out=quiet)
    check("doi chung: 'Bearer tok', cong 65535, feature ASCII -> ma 0 (%s, %d luot)" % (rc, len(calls)),
          rc == 0 and calls)

    d = fresh("env_rong")
    reader = os.path.join(d, "env_dw_reader")
    saved = os.environ.pop("DW_READER_PASSWORD", None)
    try:
        for content in ("DW_READER_PASSWORD=\n", "DW_READER_PASSWORD=''\n", "export DW_READER_PASSWORD=   \n"):
            with open(reader, "w") as f:
                f.write(content)
            lines = []
            env = jd.step_env(os.path.join(d, "b"), reader, out=lines.append)
            check("step_env %r -> khong dat bien, log 'rong — bo qua', dong nap khong ke ten (%r)" % (content, lines),
                  "DW_READER_PASSWORD" not in env and any("rong — bo qua" in x for x in lines)
                  and any(x.startswith("nap ") and x.endswith("(rong)") for x in lines))
    finally:
        if saved is not None:
            os.environ["DW_READER_PASSWORD"] = saved

    # ======================================================================== (B) drive_fetch bo qua ban da nap OK
    ROOT_ID = df.ROOT_ID_DEFAULT
    DJ_DIR = "1DjvnDir00000000000000000000"
    TMS_A, TMS_B, DJ_A = "1TmsA0000000000000000000000", "1TmsB0000000000000000000000", "1DjA00000000000000000000000"
    DATA = {TMS_A: b"TMSA" * 5000, TMS_B: b"TMSB" * 5000, DJ_A: b"DJA_" * 5000}
    DRIVE = {"tms": (TMS_A, "backup_2026-09-25_2210.sql")}

    def row(fid, label):
        return '<div data-id="%s" data-tooltip="%s"></div>' % (fid, label)

    def dhandler(req):
        url = str(req.url)
        if url.startswith("https://drive.google.com/drive/folders/"):
            fid = url.rsplit("/", 1)[1]
            if fid == ROOT_ID:
                html = row(DRIVE["tms"][0], DRIVE["tms"][1] + " SQL") + row(DJ_DIR, "Djvn Shared folder")
            elif fid == DJ_DIR:
                html = row(DJ_A, "backup_2026-09-25_2230.sql SQL")
            else:
                html = ""
            return httpx.Response(200, text="<html>%s</html>" % html, headers={"Content-Type": "text/html"})
        if "usercontent" in url:
            DL.append(req.url.params.get("id"))
            return httpx.Response(200, content=DATA[req.url.params.get("id")],
                                  headers={"Content-Type": "application/octet-stream"})
        return httpx.Response(404)

    DL = []
    dclient = httpx.Client(transport=httpx.MockTransport(dhandler), follow_redirects=True)
    TN, DN = "TMS_backup_2026-09-25_2210.sql", "DJVN_backup_2026-09-25_2230.sql"

    # B05g: "da nap OK" con doi chu ky danh sach bang = CORE_TABLES hien tai (load_raw ghi tables_sig moi lan nap)
    SIG_NAY = lr.tables_sig(lr.CORE_TABLES)

    def loaded(dest, tms=("ok", TMS_A), dj=("ok", DJ_A), raw=None, sig=SIG_NAY):
        with open(os.path.join(dest, "load_manifest.json"), "w") as f:
            if raw is not None:
                f.write(raw)
                return
            recs = {"raw_tms_20260925": {"status": tms[0], "file": TN, "id": tms[1]},
                    "raw_djvn_20260925": {"status": dj[0], "file": DN, "id": dj[1]}}
            for r in recs.values():
                if sig is not None:
                    r["tables_sig"] = sig
            json.dump({"dbs": recs}, f)

    def don(dest, *names):
        for x in names:
            os.remove(os.path.join(dest, x))  # file do chinh test tai vao thu muc mkdtemp

    dest = fresh("drive_bo_qua")
    DL.clear()
    ok = df.run(dest, client=dclient)
    check("drive_fetch lan dau: tai 2 file", ok and sorted(DL) == sorted([TMS_A, DJ_A]))
    loaded(dest)
    don(dest, TN, DN)
    man_before = df.read_manifest(dest)["files"]
    DL.clear()
    ok = df.run(dest, client=dclient)
    man_after = df.read_manifest(dest)["files"]
    check("file da don + da nap OK + Drive van ban do -> 0 luot tai, ok (%s, %s)" % (ok, DL), ok is True and DL == [])
    check("bo qua: manifest giu complete + ten + id (load_raw thay da_co)",
          all(man_after[s].get(k) == man_before[s].get(k) for s in ("TMS", "DJVN") for k in ("name", "id", "complete",
                                                                                               "size")))
    check("bo qua: khong tao lai file / .part", not os.path.exists(os.path.join(dest, TN))
          and not os.path.exists(os.path.join(dest, TN + ".part")))
    DL.clear()
    ok = df.run(dest, client=dclient, sources=("TMS",), tai_lai=True)
    check("--tai-lai -> tai lai TMS (1 luot), file du byte (%s)" % DL,
          ok and DL == [TMS_A] and os.path.getsize(os.path.join(dest, TN)) == len(DATA[TMS_A]))
    DL.clear()
    rc = df.main(["--dest", dest, "--tai-lai"], client=dclient)
    check("main --tai-lai: TMS con file -> khong tai lai; DJVN da don -> tai (%s)" % DL, rc == 0 and DL == [DJ_A])
    # Cac truong hop KHONG duoc bo qua
    for tag, kw in (("status loi", {"tms": ("error", TMS_A)}), ("id khac", {"tms": ("ok", "1IdKhac")}),
                    ("load_manifest hong", {"raw": "{hong"}), ("load_manifest la list", {"raw": "[1]"}),
                    # Doi CORE_TABLES (vd 89 -> 93): load_raw se nap lai ma file da xoa -> drive_fetch phai tai lai
                    ("chu ky danh sach bang lech", {"sig": "0000000000000000"}),
                    ("chu ky tinh tren danh sach bot 1 bang", {"sig": lr.tables_sig(sorted(lr.CORE_TABLES)[1:])}),
                    ("manifest cu chua co chu ky", {"sig": None})):
        dest = fresh("drive_tai")
        df.run(dest, client=dclient)
        loaded(dest, **kw)
        don(dest, TN)
        DL.clear()
        ok = df.run(dest, client=dclient, sources=("TMS",))
        check("%s -> van tai TMS (%s)" % (tag, DL), ok and DL == [TMS_A])
    # Ban moi tren Drive (id khac) -> tai ban moi du ban cu da nap OK
    dest = fresh("drive_ban_moi")
    df.run(dest, client=dclient)
    loaded(dest)
    don(dest, TN)
    DRIVE["tms"] = (TMS_B, "backup_2026-09-26_2210.sql")
    try:
        DL.clear()
        ok = df.run(dest, client=dclient, sources=("TMS",))
    finally:
        DRIVE["tms"] = (TMS_A, "backup_2026-09-25_2210.sql")
    check("Drive co ban moi -> tai ban moi (%s)" % DL, ok and DL == [TMS_B]
          and os.path.exists(os.path.join(dest, "TMS_backup_2026-09-26_2210.sql")))
    # --dry-run khong tai ban da nap OK
    dest = fresh("drive_dry")
    df.run(dest, client=dclient)
    loaded(dest)
    don(dest, TN)
    DL.clear()
    check("--dry-run + ban da nap OK -> 0 luot", df.run(dest, client=dclient, dry_run=True) is True and DL == [])

    # ======================================================================== (C) load_raw khi file da bi xoa
    class _P:
        returncode, stdout, stderr = 0, "", ""

    def fpsql(sql, db="postgres"):
        return ["raw_tms_20260925"] if sql.startswith("SELECT datname") else []

    def frun(args, check=True):
        if args[0] == "pg_restore":
            raise lr.LoadError("pg_restore thoat 1: pg_restore: error: could not open input file: No such file")
        return _P()

    SIG = lr.tables_sig(lr.CORE_TABLES)
    GOOD = {"name": TN, "id": TMS_A, "size": 10, "complete": True}
    saved = (lr.psql, lr._run)
    lr.psql, lr._run = fpsql, frun
    try:
        for tag, old, force, want in (("da nap OK, file da xoa", {"status": "ok", "id": TMS_A, "tables_sig": SIG,
                                                                   "file": TN}, False, "da_co"),
                                      ("--force, file da xoa", {"status": "ok", "id": TMS_A, "tables_sig": SIG,
                                                                "file": TN}, True, "loi"),
                                      ("chu ky lech, file da xoa", {"status": "ok", "id": TMS_A, "tables_sig": "0",
                                                                    "file": TN}, False, "loi")):
            t = fresh("lr_file_xoa")
            with open(os.path.join(t, df.MANIFEST_NAME), "w") as f:
                json.dump({"files": {"TMS": GOOD}}, f)
            lr.write_load_manifest(t, {"dbs": {"raw_tms_20260925": old}})
            res = lr.run(t, sources=("TMS",), keep=3, force=force)
            rec = lr.read_load_manifest(t)["dbs"].get("raw_tms_20260925") or {}
            check("load_raw %s -> %s (%s, ok=%s)" % (tag, want, res["sources"], res["ok"]),
                  res["sources"].get("TMS") == want and res["ok"] == (want == "da_co"))
            if want == "loi":
                check("load_raw %s -> loi ghi cach tai lai --tai-lai (%r)" % (tag, rec.get("last_error")),
                      "--tai-lai" in str(rec.get("last_error")) and rec.get("status") == "ok")
    finally:
        lr.psql, lr._run = saved

    # ======================================================================== (D) job_dem trang thai
    FAKE = r'''
import json, os, sys, time
mod = sys.argv[2].rsplit(".", 1)[-1]
name = mod + ("_check" if "--check" in sys.argv[3:] else "")
cfg = json.loads(os.environ["JOB_GIA_V3"])
with open(cfg["vet"], "a") as f:
    f.write(name + "\n")
dest = os.environ["DW_BACKUP_DIR"]
if name == "drive_fetch" and cfg.get("tai"):
    with open(os.path.join(dest, "drive_manifest.json"), "w") as f:
        json.dump({"files": {"TMS": {"name": cfg["tai"], "complete": True}}}, f)
time.sleep(cfg.get("ngu", {}).get(name, 0))
if name in cfg.get("tu_giet", []):
    os.kill(os.getpid(), 9)
print("KET QUA: gia " + name + " | chi tiet")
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

        def env(self, **cfg):
            cfg["vet"] = self.vet
            os.environ["JOB_GIA_V3"] = json.dumps(cfg)

        def run(self, chup=True, **cfg):
            self.env(**cfg)
            lines = []
            rc = jd.run(self.logs, self.dest, chup, self.reader, python=self.py, out=lines.append,
                        now=dt.datetime(2026, 9, 26, 1, 30, tzinfo=jd.VN))
            return rc, lines

        def status(self):
            with open(os.path.join(self.logs, jd.STATUS_NAME), encoding="utf-8") as f:
                return json.load(f)

        def head(self):
            with open(os.path.join(self.logs, jd.REPORT_NAME), encoding="utf-8") as f:
                return f.readline().rstrip("\n")

        def tt(self, now=None):
            lines = []
            rc = jd.trang_thai(self.logs, now=now, out=lines.append)
            return rc, lines

        def tmp_left(self):
            return [x for x in os.listdir(self.logs) if x.endswith(".tmp")]

    KEYS = {"ngay", "bat_dau", "ket_thuc", "ket_qua", "buoc_hong", "thong_diep", "commit", "backup_moi"}

    # (D1) DAT + backup moi
    j = Job("job_dat")
    rc, lines = j.run(tai="TMS_backup_2026-09-26_2210.sql")
    st = j.status()
    check("DAT: trang-thai du truong %s" % sorted(KEYS - set(st)), KEYS <= set(st))
    check("DAT: ket_qua DAT, ngay VN, backup_moi, ma 0 (%s)" % {k: st.get(k) for k in ("ket_qua", "ngay", "backup_moi")},
          rc == 0 and st["ket_qua"] == "DAT" and st["ngay"] == "2026-09-26" and st["backup_moi"] is True
          and st["file_moi"] == ["TMS_backup_2026-09-26_2210.sql"] and st["buoc_hong"] is None and st["ma"] == 0)
    check("DAT: bat_dau/ket_thuc co mui gio +07:00", st["bat_dau"].endswith("+07:00") and st["ket_thuc"].endswith("+07:00")
          and st["ket_thuc"] >= st["bat_dau"])
    js = [json.loads(x) for x in open(os.path.join(j.logs, "2026-09-26.jsonl"), encoding="utf-8") if x.strip()]
    check("DAT: commit + run giong dong JSONL (%s)" % st["commit"],
          st["commit"] and all(r["commit"] == st["commit"] and r["run"] == st["run"] for r in js))
    check("DAT: dong dau bao-cao.md = 'DAT' (%r)" % j.head(), j.head() == "DAT")
    r, ls = j.tt()
    check("--trang-thai DAT -> ma 0, mot dong bat dau DAT (%s)" % ls, r == 0 and len(ls) == 1 and ls[0].startswith("DAT |"))
    check("khong de lai file .tmp (%s)" % j.tmp_left(), not j.tmp_left())
    # (D2) lan 2 khong co backup moi
    rc, lines = j.run()
    st = j.status()
    check("khong backup moi: DAT, backup_moi False, dong dau 'KHONG CO BACKUP MOI' (%r)" % j.head(),
          rc == 0 and st["ket_qua"] == "DAT" and st["backup_moi"] is False and j.head() == "KHONG CO BACKUP MOI")
    r, ls = j.tt()
    check("--trang-thai khong backup moi -> ma 0, dong KHONG CO BACKUP MOI (%s)" % ls,
          r == 0 and ls[0].startswith("KHONG CO BACKUP MOI"))
    rc = jd.main(["--trang-thai", "--log-dir", j.logs])
    check("main --trang-thai -> ma 0", rc == 0)

    # (D3) hong o buoc 1 / 4 / 8 (B30c: don_dep thanh buoc cuoi -> chup_api la buoc 8)
    for idx, name, key in ((1, "drive_fetch", "drive_fetch"), (4, "build_core", "build_core"),
                           (8, "chup_api", "chup_api")):
        j = Job("job_hong_%d" % idx)
        rc, lines = j.run(ma={key: 2})
        st = j.status()
        check("hong buoc %d: trang thai HONG, buoc_hong '%d %s', thong diep co ma + KET QUA (%s)"
              % (idx, idx, name, {k: st.get(k) for k in ("ket_qua", "buoc_hong", "thong_diep")}),
              rc == 1 and st["ket_qua"] == "HONG" and st["buoc_hong"] == "%d %s" % (idx, name)
              and st["thong_diep"].startswith("ma 2 — KET QUA: gia %s" % key) and st["ma"] == 1)
        check("hong buoc %d: dong dau bao-cao 'HONG — %d %s: ...' (%r)" % (idx, idx, name, j.head()),
              j.head().startswith("HONG — %d %s: ma 2" % (idx, name)))
        r, ls = j.tt()
        check("hong buoc %d: --trang-thai ma 1 (%s)" % (idx, ls), r == 1 and ls[0].startswith("HONG — %d %s" % (idx, name)))
        rc = jd.main(["--trang-thai", "--log-dir", j.logs])
        check("hong buoc %d: main --trang-thai ma 1" % idx, rc == 1)

    # (D4) buoc con bi SIGKILL
    j = Job("job_sigkill_con")
    rc, lines = j.run(tu_giet=["build_sun_core"])
    st = j.status()
    check("buoc con SIGKILL -> HONG o '6 build_sun_core', ma -9 (%s)" % st.get("thong_diep"),
          rc == 1 and st["ket_qua"] == "HONG" and st["buoc_hong"] == "6 build_sun_core" and "ma -9" in st["thong_diep"])
    check("buoc con SIGKILL -> dong dau bao-cao HONG (%r)" % j.head(), j.head().startswith("HONG — 6 build_sun_core"))

    # (D5) bi khoa (ma 3): KHONG ghi de trang thai / bao cao cua job dang giu khoa, chi ghi lan-bi-khoa.json + log
    j = Job("job_khoa")
    os.makedirs(j.logs)
    with open(os.path.join(j.logs, jd.LOCK_NAME), "w") as f:
        f.write("token=khac pid=1 at=x\n")
    dang = {"ngay": "2026-09-26", "bat_dau": dt.datetime.now(jd.VN).isoformat(timespec="seconds"),
            "ket_qua": "DANG CHAY", "buoc_dang": "2 load_raw", "commit": "abc"}
    with open(os.path.join(j.logs, jd.STATUS_NAME), "w", encoding="utf-8") as f:
        json.dump(dang, f)
    with open(os.path.join(j.logs, jd.REPORT_NAME), "w", encoding="utf-8") as f:
        f.write("bao cao cua job dang chay\n")
    rc, lines = j.run()
    check("bi khoa -> ma 3, trang-thai.json giu nguyen DANG CHAY cua job dang chay (%s)" % j.status(),
          rc == jd.EXIT_LOCKED and j.status() == dang)
    check("bi khoa -> bao-cao.md khong bi viet lai (%r)" % j.head(), j.head() == "bao cao cua job dang chay")
    with open(os.path.join(j.logs, jd.LOCKED_NAME), encoding="utf-8") as f:
        lk = json.load(f)
    check("bi khoa -> lan-bi-khoa.json co luc/ma 3/thong diep (%s)" % lk,
          lk.get("ma") == 3 and "KHONG CHAY" in lk.get("thong_diep", "") and lk.get("luc", "").endswith("+07:00"))
    with open(os.path.join(j.logs, "2026-09-26.log"), encoding="utf-8") as f:
        check("bi khoa -> mot dong BI KHOA trong log ngay", "BI KHOA" in f.read())
    check("bi khoa -> khong chay buoc nao, khoa ben khac con nguyen, khong de .tmp", not os.path.exists(j.vet)
          and open(os.path.join(j.logs, jd.LOCK_NAME)).read().startswith("token=khac") and not j.tmp_left())
    r, ls = j.tt()
    check("bi khoa, khoa moi -> --trang-thai 0 DANG CHAY (khong HONG gia) (%s)" % ls,
          r == 0 and ls[0].startswith("DANG CHAY"))
    # Chua co trang thai nao (job giu khoa chua kip ghi) -> lan bi khoa van khong tao trang-thai.json
    j = Job("job_khoa_trong")
    os.makedirs(j.logs)
    with open(os.path.join(j.logs, jd.LOCK_NAME), "w") as f:
        f.write("token=khac pid=1 at=x\n")
    rc, lines = j.run()
    check("bi khoa, chua co trang thai -> khong tao trang-thai.json / bao-cao.md",
          rc == 3 and not os.path.exists(os.path.join(j.logs, jd.STATUS_NAME))
          and not os.path.exists(os.path.join(j.logs, jd.REPORT_NAME)))
    # Khoa mo coi -> chiem lai, chay binh thuong, trang thai DAT
    old = time.time() - jd.LOCK_STALE_SECS - 60
    os.utime(os.path.join(j.logs, jd.LOCK_NAME), (old, old))
    rc, lines = j.run()
    check("khoa mo coi -> chiem lai, DAT (%s)" % lines[-1:], rc == 0 and j.status()["ket_qua"] == "DAT")

    # (D6) loi Python giua chung (try/finally): run_step nem o buoc 3; step_env nem truoc buoc dau
    j = Job("job_loi_python")
    real = jd.run_step
    seen = []

    def boom(cmd, *a, **kw):
        seen.append(cmd[-1])
        if "--check" in cmd and cmd[2] == "app.dw.load_raw":
            raise OSError("dia day gia")
        return real(cmd, *a, **kw)
    jd.run_step = boom
    try:
        try:
            j.run()
            got = None
        except OSError as e:
            got = e
    finally:
        jd.run_step = real
    st = j.status()
    check("loi Python o buoc 3 -> van ghi HONG '3 load_raw --check' + ten loi (%s | %r)" % (st.get("buoc_hong"), got),
          got is not None and st["ket_qua"] == "HONG" and st["buoc_hong"] == "3 load_raw --check"
          and "OSError" in st["thong_diep"] and "dia day gia" in st["thong_diep"] and st["ket_thuc"])
    check("loi Python -> khoa da go, dong dau bao-cao HONG (%r)" % j.head(),
          not os.path.exists(os.path.join(j.logs, jd.LOCK_NAME)) and j.head().startswith("HONG — 3 load_raw --check"))
    j = Job("job_loi_khoi_dong")
    real_env = jd.step_env
    jd.step_env = lambda *a, **kw: (_ for _ in ()).throw(UnicodeDecodeError("utf-8", b"\xff", 0, 1, "gia"))
    try:
        try:
            j.run()
        except UnicodeDecodeError:
            pass
    finally:
        jd.step_env = real_env
    st = j.status()
    check("loi truoc buoc dau -> HONG buoc 'khoi dong' (%s)" % st.get("buoc_hong"),
          st["ket_qua"] == "HONG" and st["buoc_hong"] == "khoi dong" and "UnicodeDecodeError" in st["thong_diep"])

    # (D7) dang chay: trang thai DANG CHAY + buoc dang chay; --trang-thai ma 0 khi khoa con moi
    j = Job("job_dang_chay")
    j.env(ngu={"load_raw": 3})
    res = {}
    th = threading.Thread(target=lambda: res.update(rc=jd.run(j.logs, j.dest, True, j.reader, python=j.py, out=quiet)))
    th.start()
    mid = None
    for _ in range(100):
        time.sleep(0.1)
        try:
            s = j.status()
        except (OSError, ValueError):
            continue
        if s.get("buoc_dang") == "2 load_raw":
            mid = s
            break
    r, ls = j.tt()
    th.join(60)
    check("dang chay: trang thai DANG CHAY o '2 load_raw' (%s)" % (mid and mid.get("ket_qua")),
          mid is not None and mid["ket_qua"] == "DANG CHAY")
    check("dang chay: --trang-thai ma 0 DANG CHAY (%s)" % ls, r == 0 and ls[0].startswith("DANG CHAY"))
    check("dang chay xong -> DAT", res.get("rc") == 0 and j.status()["ket_qua"] == "DAT")

    # (D8) tien trinh job bi SIGKILL (finally khong chay): con DANG CHAY -> khoa dung yen -> HONG
    j = Job("job_sigkill_job")
    j.env(ngu={"load_raw": 2})
    code = ("import sys; sys.path.insert(0, %r); from app.dw import job_dem as jd; "
            "sys.exit(jd.run(%r, %r, True, %r, python=%r, out=lambda s: None))"
            % (BACKEND, j.logs, j.dest, j.reader, j.py))
    p = subprocess.Popen([sys.executable, "-c", code], cwd=BACKEND)
    for _ in range(150):
        time.sleep(0.1)
        try:
            if j.status().get("buoc_dang") == "2 load_raw":
                break
        except (OSError, ValueError):
            pass
    p.send_signal(signal.SIGKILL)
    p.wait(30)
    time.sleep(2.5)  # buoc con (ngu 2 s) tu thoat, khong ghi gi them vao trang thai
    st = j.status()
    lock = os.path.join(j.logs, jd.LOCK_NAME)
    check("job bi SIGKILL -> trang thai con DANG CHAY, khoa con (%s)" % st.get("ket_qua"),
          st["ket_qua"] == "DANG CHAY" and os.path.exists(lock))
    r, ls = j.tt()
    check("khoa con moi -> --trang-thai 0 DANG CHAY (%s)" % ls, r == 0)
    old = time.time() - jd.DEAD_BEATS * jd.HEARTBEAT - 5
    os.utime(lock, (old, old))
    r, ls = j.tt()
    check("khoa dung yen > %d nhip -> --trang-thai 1 'job chet giua chung' (%s)" % (jd.DEAD_BEATS, ls),
          r == 1 and "chet giua chung" in ls[0] and "2 load_raw" in ls[0])

    # (D9) --trang-thai: ma 4 / 5
    d = fresh("tt")
    lines = []
    check("khong co trang-thai.json -> ma 5", jd.trang_thai(d, out=lines.append) == 5 and "KHONG CO TRANG THAI" in lines[0])
    check("thu muc khong ton tai -> ma 5", jd.trang_thai(os.path.join(d, "khong_co"), out=quiet) == 5)
    check("main --trang-thai khong co file -> ma 5", jd.main(["--trang-thai", "--log-dir", d]) == 5)
    now = dt.datetime(2026, 9, 27, 12, 0, tzinfo=jd.VN)
    path = os.path.join(d, jd.STATUS_NAME)
    for raw, want, tag in (("{hong", 5, "JSON hong"), ("[]", 5, "khong phai object"),
                           (json.dumps({"ket_qua": "LA", "bat_dau": "2026-09-27T01:30:00+07:00"}), 5, "ket_qua la"),
                           (json.dumps({"ket_qua": "DAT", "bat_dau": "khong-phai-gio"}), 5, "bat_dau hong"),
                           (json.dumps({"ket_qua": "DAT", "bat_dau": "2026-09-27T01:30:00+07:00", "backup_moi": True}),
                            0, "DAT 10,5 gio truoc"),
                           (json.dumps({"ket_qua": "DAT", "bat_dau": "2026-09-26T10:01:00+07:00", "backup_moi": True}),
                            0, "DAT 25 gio 59 phut truoc"),
                           (json.dumps({"ket_qua": "DAT", "bat_dau": "2026-09-26T09:59:00+07:00", "backup_moi": True}),
                            4, "DAT 26 gio 1 phut truoc"),
                           (json.dumps({"ket_qua": "HONG", "bat_dau": "2026-09-25T01:30:00+07:00",
                                        "buoc_hong": "1 drive_fetch"}), 4, "HONG 2 ngay truoc -> ma 4"),
                           (json.dumps({"ket_qua": "HONG", "bat_dau": "2026-09-26T18:30:00Z", "buoc_hong": "x"}),
                            1, "HONG, gio UTC (Z)"),
                           (json.dumps({"ket_qua": "DAT", "bat_dau": "2026-09-27T01:30:00", "backup_moi": False}),
                            0, "DAT gio khong mui (coi la VN)"),
                           (json.dumps({"ket_qua": "DANG CHAY", "bat_dau": "2026-09-27T01:30:00+07:00"}), 1,
                            "DANG CHAY khong co khoa"),
                           (json.dumps({"ket_qua": "DANG CHAY", "bat_dau": "2026-09-25T01:30:00+07:00"}), 4,
                            "DANG CHAY 2 ngay, khong khoa")):
        with open(path, "w") as f:
            f.write(raw)
        lines = []
        r = jd.trang_thai(d, now=now, out=lines.append)
        check("--trang-thai %s -> ma %d (%s, %s)" % (tag, want, r, lines), r == want and len(lines) == 1
              and "\n" not in lines[0])
    # thong diep nhieu dong -> van mot dong
    with open(path, "w") as f:
        json.dump({"ket_qua": "HONG", "bat_dau": "2026-09-27T01:30:00+07:00", "buoc_hong": "4 build_core",
                   "thong_diep": "dong 1\ndong 2"}, f)
    lines = []
    r = jd.trang_thai(d, now=now, out=lines.append)
    check("thong diep nhieu dong -> mot dong (%r)" % lines, r == 1 and "\n" not in lines[0]
          and lines[0].startswith("HONG — 4 build_core: dong 1 dong 2"))
finally:
    os.environ.pop("JOB_GIA_V3", None)
    shutil.rmtree(ROOT, ignore_errors=True)

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
