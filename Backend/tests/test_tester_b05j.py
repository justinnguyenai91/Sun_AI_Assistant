# -*- coding: utf-8 -*-
"""Kiem thu doc lap B05j (tester): co tinh lam hong drive_fetch (quota / thu lai / han chot / tham so CLI) va nhanh
"mot phan" cua job_dem (nguon tung nha may trong bao cao, heartbeat khoa khi buoc con cho lau, timeout buoc).

Khong goi Drive that (httpx.MockTransport), khong ngu that (tiem sleep/clock), khong Docker, khong sun_dw, khong MES,
khong Groq. Moi thu muc la mkdtemp (xoa qua dung bien do). Chay: python tests/test_tester_b05j.py (tu Backend).
"""
import contextlib
import io
import json
import logging
import os
import shutil
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx  # noqa: E402

from app.dw import drive_fetch as df  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.dw import job_dem as jd  # noqa: E402

logging.basicConfig(level=logging.CRITICAL)
df.log.propagate = False
fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


VN = gio_vn.VN
ROOT = df.ROOT_ID_DEFAULT
DJVN_DIR = "1DjvnFolderIdTesterXXXXXXXXXX"
TMS_ID = "1TmsTester000000000000000000"
DJ_ID = "1DjTester0000000000000000000"
DATA = {TMS_ID: b"T" * 70000, DJ_ID: b"D" * 50000}
QUOTA_HTML = ("<html><head><title>Google Drive - QUOTA EXCEEDED</title></head><body>Too many users have viewed or "
              "downloaded this file recently.</body></html>")

# quota[id]: so lan con tra quota (-1 mai); kind[id]: "q200" / "q429" / "connect" / "timeout"; list_fail: so lan
# liet ke Djvn da OK truoc khi bat dau tra 500
S = {}


def reset(**kw):
    S.clear()
    S.update(quota={}, kind={}, hits={}, list_ok=None, list_n=0)
    S.update(kw)


def _row(fid, label):
    return '<div data-id="%s" data-tooltip="%s"></div>' % (fid, label)


def handler(request):
    url = str(request.url)
    if url.startswith("https://drive.google.com/drive/folders/"):
        fid = url.rsplit("/", 1)[1]
        body = ""
        if fid == ROOT:
            body = _row(TMS_ID, "backup_2026-09-27_2210.sql SQL") + _row(DJVN_DIR, "Djvn Shared folder")
        elif fid == DJVN_DIR:
            S["list_n"] += 1
            if S["list_ok"] is not None and S["list_n"] > S["list_ok"]:
                return httpx.Response(500, text="err")
            body = _row(DJ_ID, "backup_2026-09-26_2230.sql SQL")
        return httpx.Response(200, text="<html>%s</html>" % body, headers={"Content-Type": "text/html"})
    fid = request.url.params.get("id")
    S["hits"][fid] = S["hits"].get(fid, 0) + 1
    left = S["quota"].get(fid, 0)
    if left:
        if left > 0:
            S["quota"][fid] = left - 1
        kind = S["kind"].get(fid, "q200")
        if kind == "q200":
            return httpx.Response(200, text=QUOTA_HTML, headers={"Content-Type": "text/html; charset=UTF-8"})
        if kind == "q429":
            return httpx.Response(429, text=QUOTA_HTML, headers={"Content-Type": "text/html"})
        if kind == "connect":
            raise httpx.ConnectError("mang dut", request=request)
        if kind == "timeout":
            raise httpx.ReadTimeout("het gio", request=request)
    return httpx.Response(200, content=DATA[fid], headers={"Content-Type": "application/octet-stream"})


client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)


class Clock:
    def __init__(self, start, back=None):
        self.t = start
        self.slept = []
        self.back = back  # dong ho lui: moi lan sleep dong ho LUI `back`

    def now(self):
        return self.t

    def sleep(self, secs):
        self.slept.append(secs)
        self.t = self.t - self.back if self.back else self.t + timedelta(seconds=secs)


def fetch(start=datetime(2026, 9, 28, 1, 35, tzinfo=VN), back=None, **kw):
    t = tempfile.mkdtemp(prefix="sun_test_tester_b05j_")
    c = Clock(start, back)
    kq = {}
    try:
        ok = df.run(t, client=client, ket_qua=kq, sleep=c.sleep, clock=c.now, **kw)
        man = df.read_manifest(t)
    finally:
        shutil.rmtree(t, ignore_errors=True)
    return ok, kq, man, c


# ---- T1 quota 429 + chu HOA -> van la quota
reset(quota={DJ_ID: 1}, kind={DJ_ID: "q429"})
ok, kq, man, c = fetch()
check("T1 quota HTTP 429 chu HOA -> nhan la quota, cho 30 roi du (%s %s)" % (kq.get("DJVN"), c.slept),
      ok is True and c.slept == [1800])

# ---- T2/T3 loi mang khac -> KHONG thu lai
for kind in ("connect", "timeout"):
    reset(quota={DJ_ID: -1}, kind={DJ_ID: kind})
    ok, kq, man, c = fetch()
    check("T2 %s -> loi thuong, khong ngu (%s %s)" % (kind, kq.get("DJVN"), c.slept),
          ok is False and kq["DJVN"][0] == df.ST_LOI and c.slept == [] and kq["TMS"][0] == "tai_xong")

# ---- T4 ca hai quota, TMS het sau 1 lan, DJVN sau 2 lan
reset(quota={DJ_ID: 2, TMS_ID: 1})
ok, kq, man, c = fetch()
check("T4 ca hai quota -> 30, 60 phut; TMS 2 lan, DJVN 3 lan, du (%s %s)" % (c.slept, S["hits"]),
      ok is True and c.slept == [1800, 3600] and S["hits"] == {TMS_ID: 2, DJ_ID: 3})

# ---- T5 dong ho lui sau moi lan ngu -> van toi da 3 lan cho
reset(quota={DJ_ID: -1})
ok, kq, man, c = fetch(back=timedelta(hours=1))
check("T5 dong ho lui -> van dung sau 3 lan (%s)" % c.slept, len(c.slept) == 3 and ok is False)

# ---- T6 qua nua dem / ranh gioi han chot
reset(quota={DJ_ID: -1})
ok, kq, man, c = fetch(start=datetime(2026, 9, 27, 23, 50, tzinfo=VN))
check("T6 23:50 VN -> han chot 05:30 cung ngay VN da qua -> khong cho (%s)" % c.slept, c.slept == [])
reset(quota={DJ_ID: -1})
ok, kq, man, c = fetch(start=datetime(2026, 9, 28, 0, 5, tzinfo=VN))
check("T6 00:05 VN -> cho 30/60/120 (%s)" % c.slept, c.slept == [1800, 3600, 7200])
reset(quota={DJ_ID: -1})
ok, kq, man, c = fetch(start=datetime(2026, 9, 28, 5, 0, tzinfo=VN))
check("T6 05:00 VN -> 30 phut ket thuc dung 05:30 -> cho duoc 1 lan (%s)" % c.slept, c.slept == [1800])
reset(quota={DJ_ID: -1})
ok, kq, man, c = fetch(start=datetime(2026, 9, 28, 5, 1, tzinfo=VN))
check("T6 05:01 VN -> khong cho (%s)" % c.slept, c.slept == [])
reset(quota={DJ_ID: -1})
# Gio UTC ngay 31/12 -> ngay VN 01/01: han chot tinh theo ngay VN
ok, kq, man, c = fetch(start=datetime(2026, 12, 31, 18, 40, tzinfo=timezone.utc))
check("T6 31/12 18:40 UTC = 01/01 01:40 VN -> cho du 3 lan (%s)" % c.slept, c.slept == [1800, 3600, 7200])
reset(quota={DJ_ID: -1})
ok, kq, man, c = fetch(start=datetime(2026, 9, 28, 1, 40))  # dong ho khong mui gio = gio VN
check("T6 dong ho khong mui gio coi la VN (%s)" % c.slept, c.slept == [1800, 3600, 7200])

# ---- T7 moi gio bat dau 00:00..05:30 (10 phut): lan thu lai cuoi khong bao gio bat dau sau 05:30 VN
worst = None
for m in range(0, 331, 10):
    reset(quota={DJ_ID: -1, TMS_ID: -1})
    st = datetime(2026, 9, 28, 0, 0, tzinfo=VN) + timedelta(minutes=m)
    ok, kq, man, c = fetch(start=st)
    worst = max(worst or c.t, c.t)
check("T7 lan thu lai cuoi <= 05:30 VN voi moi gio bat dau (muon nhat %s)" % worst,
      worst <= datetime(2026, 9, 28, 5, 30, tzinfo=VN))

# ---- T8 lan thu lai: liet ke Djvn hong (500) -> loi thuong, dung thu lai
reset(quota={DJ_ID: -1}, list_ok=1)
ok, kq, man, c = fetch()
check("T8 quota roi liet ke Djvn HTTP 500 -> ST_LOI, khong cho them (%s %s)" % (kq.get("DJVN"), c.slept),
      kq["DJVN"][0] == df.ST_LOI and c.slept == [1800] and man["last_run"]["sources"]["DJVN"] == df.ST_LOI)

# ---- T9 thu muc goc hong -> last_run ghi loi ca hai, ma 1
reset()
t = tempfile.mkdtemp(prefix="sun_test_tester_b05j_")
try:
    bad = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500, text="x")))
    kq = {}
    ok = df.run(t, client=bad, ket_qua=kq, sleep=lambda s: None)
    man = df.read_manifest(t)
    check("T9 goc hong -> last_run loi ca hai, summary ma 1 (%s)" % man.get("last_run"),
          ok is False and man["last_run"]["sources"] == {"TMS": "loi", "DJVN": "loi"}
          and df.summary(("TMS", "DJVN"), kq, ok)[0] == 1)
finally:
    shutil.rmtree(t, ignore_errors=True)

# ---- T10 tham so CLI xau: phai la loi tham so (ma 2), khong traceback / khong ngu vo han
for bad in (["--cho-quota", "-5"], ["--cho-quota", "nan"], ["--cho-quota", "inf"], ["--han-chot", "24:00"],
            ["--han-chot", "-1:00"]):
    reset(quota={DJ_ID: -1})
    t = tempfile.mkdtemp(prefix="sun_test_tester_b05j_")
    got = None
    try:
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            # sleep that khong duoc goi: patch time.sleep cua module (run dung default sleep=time.sleep luc dinh nghia)
            got = ("rc", df.main(["--dest", t, "--han-chot", "23:59"] + bad if "--cho-quota" in bad
                                 else ["--dest", t, "--cho-quota", "1"] + bad, client=client))
    except SystemExit as ex:
        got = ("exit", ex.code)
    except Exception as ex:  # noqa: BLE001
        got = ("traceback", "%s: %s" % (type(ex).__name__, ex))
    finally:
        shutil.rmtree(t, ignore_errors=True)
    check("T10 %s -> loi tham so ma 2, khong traceback (%s)" % (bad, got), got == ("exit", 2))

# ============================================================================ job_dem
FAKE = r'''
import json, os, sys
mod = sys.argv[2].rsplit(".", 1)[-1]
name = mod + ("_check" if "--check" in sys.argv[3:] else "")
cfg = json.loads(os.environ["JOB_GIA_TB05J"])
with open(cfg["vet"], "a", encoding="utf-8") as f:
    f.write(json.dumps({"buoc": name, "args": sys.argv[3:]}) + "\n")
if name == "don_dep":
    os.execv(sys.executable, [sys.executable, "-m", "app.dw.don_dep"] + sys.argv[3:])
dest = os.environ["DW_BACKUP_DIR"]
from datetime import datetime
now = datetime.now().isoformat(timespec="seconds")
if name == "drive_fetch" and cfg.get("drive"):
    m = cfg["drive"]
    if m.get("last_run") is not None:
        m["last_run"]["at"] = now
    json.dump(m, open(os.path.join(dest, "drive_manifest.json"), "w"))
if name == "load_raw" and cfg.get("lm"):
    m = cfg["lm"]
    m["last_run"]["at"] = now
    json.dump(m, open(os.path.join(dest, "load_manifest.json"), "w"))
print("KET QUA: gia " + name)
sys.exit(cfg.get("ma", {}).get(name, 0))
'''
T_NEW = "TMS_backup_2026-09-27_2210.sql"
T_OLD = "TMS_backup_2026-09-25_2210.sql"
D_NEW = "DJVN_backup_2026-09-26_2230.sql"
D_OLD = "DJVN_backup_2026-09-25_2230.sql"
Q = "tai x: Drive quota exceeded"
LM_OLD = {"dbs": {"raw_tms_20260925": {"status": "ok", "file": T_OLD, "id": "id-t-old"},
                  "raw_djvn_20260925": {"status": "ok", "file": D_OLD, "id": "id-d-old"}},
          "last_run": {"at": None, "ok": True, "sources": {}, "reloaded": [], "dropped": []}}


class Env:
    def __init__(self):
        self.root = tempfile.mkdtemp(prefix="sun_test_tester_b05j_job_")
        self.dest = os.path.join(self.root, "backups")
        self.logs = os.path.join(self.root, "job_dem")
        self.snap = os.path.join(self.root, "snap")
        os.makedirs(self.dest)
        os.makedirs(self.snap)
        fake = os.path.join(self.root, "python_gia.py")
        with open(fake, "w", encoding="utf-8") as f:
            f.write(FAKE)
        self.py = os.path.join(self.root, "python_gia")
        with open(self.py, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\nexec %s %s \"$@\"\n" % (sys.executable, fake))
        os.chmod(self.py, 0o755)
        self.vet = os.path.join(self.root, "vet.jsonl")
        for name in (T_OLD, D_OLD, T_NEW + ".part", D_NEW):
            with open(os.path.join(self.dest, name), "w") as f:
                f.write("x" * 10)
        with open(os.path.join(self.dest, "drive_manifest.json"), "w") as f:
            json.dump({"files": {"TMS": {"name": T_OLD, "id": "id-t-old", "complete": True},
                                 "DJVN": {"name": D_OLD, "id": "id-d-old", "complete": True}}}, f)
        with open(os.path.join(self.dest, "load_manifest.json"), "w") as f:
            json.dump(LM_OLD, f)

    def run(self, ma, drive, lm=None):
        os.environ["JOB_GIA_TB05J"] = json.dumps({"vet": self.vet, "ma": ma, "drive": drive, "lm": lm})
        old = os.environ.get("DW_API_SNAPSHOTS")
        os.environ["DW_API_SNAPSHOTS"] = self.snap
        lines = []
        try:
            rc = jd.run(self.logs, self.dest, False, os.path.join(self.root, "khong_co_env"), python=self.py,
                        out=lines.append, now=datetime(2026, 9, 28, 1, 30, tzinfo=VN))
        finally:
            if old is None:
                os.environ.pop("DW_API_SNAPSHOTS", None)
            else:
                os.environ["DW_API_SNAPSHOTS"] = old
        return rc, lines

    def steps(self):
        if not os.path.exists(self.vet):
            return []
        with open(self.vet, encoding="utf-8") as f:
            return [json.loads(x) for x in f if x.strip()]

    def report(self):
        with open(os.path.join(self.logs, "bao-cao.md"), encoding="utf-8") as f:
            return f.read()

    def close(self):
        shutil.rmtree(self.root, ignore_errors=True)


def _nguon_line(rep):
    return next((ln for ln in rep.splitlines() if ln.startswith("- Nguồn từng nhà máy")), "")


# ---- J1 dem 27/09 lap lai: CA HAI quota (ma 1) -> job dung buoc 1; bao cao KHONG duoc noi DB cu la "ban moi nhat"
e = Env()
try:
    drive = {"files": {"TMS": {"name": T_NEW, "id": "id-t-new", "complete": False, "error": Q, "loi": "quota"},
                       "DJVN": {"name": D_NEW, "id": "id-d-new", "complete": False, "error": Q, "loi": "quota"}},
             "last_run": {"sources": {"TMS": "quota", "DJVN": "quota"}, "errors": {"TMS": Q, "DJVN": Q}}}
    rc, lines = e.run({"drive_fetch": 1}, drive)
    line = _nguon_line(e.report())
    check("J1 hong het -> dung buoc 1 (%s)" % [s["buoc"] for s in e.steps()],
          rc == 1 and [s["buoc"] for s in e.steps()] == ["drive_fetch"])
    check("J1 bao-cao khong ghi DB raw 25/09 la 'bản mới nhất Drive' khi Drive co ban 26-27/09 tai hong (%s)" % line,
          "bản mới nhất Drive" not in line)
    st = jd.read_status(e.logs)
    check("J1 trang-thai nguon khong ghi 'moi nhat' cho DB cu (%s)" % st.get("nguon"),
          all(v.get("ban") != "moi nhat" for v in (st.get("nguon") or {}).values()))
finally:
    e.close()

# ---- J2 mot phan (DJVN hong) + load_raw TMS hong -> TMS dung DB cu, bao cao khong duoc noi TMS "ban moi nhat"
e = Env()
try:
    drive = {"files": {"TMS": {"name": T_NEW, "id": "id-t-new", "size": 10, "complete": True, "error": None},
                       "DJVN": {"name": D_NEW, "id": "id-d-new", "complete": False, "error": Q, "loi": "quota"}},
             "last_run": {"sources": {"TMS": "tai_xong", "DJVN": "quota"}, "errors": {"DJVN": Q}}}
    lm = json.loads(json.dumps(LM_OLD))
    lm["last_run"]["sources"] = {"TMS": "loi"}
    rc, lines = e.run({"drive_fetch": 6, "load_raw": 1}, drive, lm)
    line = _nguon_line(e.report())
    check("J2 mot phan + load_raw hong -> dung buoc 2 (%s)" % [s["buoc"] for s in e.steps()],
          rc == 1 and [s["buoc"] for s in e.steps()] == ["drive_fetch", "load_raw"])
    check("J2 bao-cao: TMS raw_tms_20260925 KHONG duoc ghi 'bản mới nhất Drive' (nap ban 27/09 hong) (%s)" % line,
          "TMS raw_tms_20260925 (bản mới nhất Drive)" not in line)
finally:
    e.close()

# ---- J3 dao chieu: TMS hong, DJVN du -> load_raw --source DJVN; don_dep giu MOI file TMS (ca ban cu + .part)
e = Env()
try:
    drive = {"files": {"TMS": {"name": T_NEW, "id": "id-t-new", "complete": False, "error": Q, "loi": "quota"},
                       "DJVN": {"name": D_NEW, "id": "id-d-new", "size": 10, "complete": True, "error": None}},
             "last_run": {"sources": {"TMS": "quota", "DJVN": "tai_xong"}, "errors": {"TMS": Q}}}
    lm = json.loads(json.dumps(LM_OLD))
    lm["dbs"]["raw_djvn_20260926"] = {"status": "ok", "file": D_NEW, "id": "id-d-new"}
    lm["last_run"]["sources"] = {"DJVN": "nap_xong"}
    rc, lines = e.run({"drive_fetch": 6}, drive, lm)
    la = [s["args"] for s in e.steps() if s["buoc"] == "load_raw"]
    left = sorted(os.listdir(e.dest))
    check("J3 load_raw chi --source DJVN (%s)" % la, la == [["--source", "DJVN"]])
    # B05m (27/09): DJVN vua nap D_NEW giu toi dem sau, chi xoa D_OLD
    check("J3 don_dep giu TMS cu + .part TMS, xoa DJVN cu, giu DJVN vua nap (%s)" % left,
          T_OLD in left and T_NEW + ".part" in left and D_NEW in left and D_OLD not in left)
    st = jd.read_status(e.logs)
    check("J3 HONG mot phan, TMS ban cu (%s)" % st.get("buoc_hong"),
          rc == 1 and st["buoc_hong"] == "1 drive_fetch (mot phan)"
          and st["nguon"]["TMS"]["ban"] == "cu" and st["nguon"]["DJVN"]["db"] == "raw_djvn_20260926")
    out = []
    check("J3 --trang-thai ma 1", jd.trang_thai(e.logs, now=datetime(2026, 9, 28, 3, 0, tzinfo=VN),
                                                out=out.append) == 1 and out[0].startswith("HONG"))
finally:
    e.close()

# ---- J4 ma 6 nhung last_run noi ca hai du (mau thuan) -> khong coi la mot phan, dung buoc 1
e = Env()
try:
    drive = {"files": {"TMS": {"name": T_OLD, "id": "id-t-old", "complete": True},
                       "DJVN": {"name": D_OLD, "id": "id-d-old", "complete": True}},
             "last_run": {"sources": {"TMS": "co_san", "DJVN": "co_san", "ABC": "loi"}, "errors": {"ABC": "x"}}}
    rc, lines = e.run({"drive_fetch": 6}, drive)
    check("J4 ma 6 mau thuan -> dung buoc 1 (%s)" % [s["buoc"] for s in e.steps()],
          rc == 1 and [s["buoc"] for s in e.steps()] == ["drive_fetch"])
finally:
    e.close()

# ---- J5 heartbeat: buoc con cho lau -> khoa van duoc lam moi, job khac khong chiem duoc; timeout rieng tung buoc
root = tempfile.mkdtemp(prefix="sun_test_tester_b05j_hb_")
old_hb = jd.HEARTBEAT
try:
    lock = os.path.join(root, "job_dem.lock")
    token = jd.acquire_lock(lock, out=lambda s: None)
    old_t = time.time() - 3 * 3600
    os.utime(lock, (old_t, old_t))  # gia lap: khoa da 3 gio khong lam moi truoc khi buoc bat dau
    jd.HEARTBEAT = 0.2
    log_path = os.path.join(root, "x.log")
    rc, _ = jd.run_step([sys.executable, "-c", "import time; time.sleep(1.2); print('KET QUA: xong')"],
                        dict(os.environ), log_path, lock, token)
    age = time.time() - os.path.getmtime(lock)
    check("J5 buoc con ngu -> khoa duoc lam moi (tuoi %.1f s)" % age, rc == 0 and age < 5)
    check("J5 job khac khong chiem duoc khoa dang lam moi", jd.acquire_lock(lock, out=lambda s: None) is None)
    t0 = time.time()
    rc, line = jd.run_step([sys.executable, "-c", "import time; time.sleep(30)"], dict(os.environ), log_path, lock,
                           token, timeout=0.5)
    with open(log_path, encoding="utf-8") as f:
        txt = f.read()
    check("J5 timeout rieng cua buoc -> giet sau ~0.5 s (%.1f s, rc %s)" % (time.time() - t0, rc),
          time.time() - t0 < 10 and rc != 0 and "QUA GIO" in txt)
    jd.release_lock(lock, token)
finally:
    jd.HEARTBEAT = old_hb
    shutil.rmtree(root, ignore_errors=True)

# ---- J6 gio toi da cua buoc drive_fetch du cho truong hop xau nhat: 01:30 -> lan thu lai cuoi 05:30 + tai 2 gio
check("J6 STEP_TIMEOUT + FETCH_TIMEOUT_THEM >= 4 gio cho + 2 gio tai",
      jd.STEP_TIMEOUT + jd.FETCH_TIMEOUT_THEM >= 4 * 3600 + 2 * 3600)
check("J6 LOCK_STALE ngan hon buoc drive_fetch -> can heartbeat (da kiem J5)",
      jd.LOCK_STALE_SECS < jd.STEP_TIMEOUT + jd.FETCH_TIMEOUT_THEM)
os.environ.pop("JOB_GIA_TB05J", None)

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
