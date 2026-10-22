# -*- coding: utf-8 -*-
"""B05j — Drive het quota tai (dem 27/09: DJVN_backup_2026-09-26_2230.sql tra trang "Google Drive - Quota exceeded")
khong duoc lam hong ca dem.

(A) drive_fetch (httpx.MockTransport, KHONG goi Drive that, KHONG ngu that — tiem sleep/clock):
    trang quota (200 / 403) -> DriveQuotaError + manifest loi=quota, khac trang HTML chung; quota -> cho 30 phut ->
    thu lai -> du; quota mai -> dung truoc han chot 05:30 VN, loi ghi ro; khong thu lai loi khac quota; --khong-thu-lai;
    bat dau sau han chot -> khong cho; ma thoat 6 (mot phan) / 1 (hong het) + dong KET QUA.
(B) job_dem (buoc gia nhu test_job_dem, don_dep THAT): DJVN hong TMS du -> load_raw chi --source TMS, du 12 buoc,
    trang thai HONG (mot phan) kem ly do + nguon tung nha may, bao-cao.md ghi DJVN ban cu, don_dep xoa file TMS da
    nap, KHONG xoa file DJVN; ma 6 ma last_run cu / hong het -> dung o buoc 1; mot phan + buoc sau hong -> ca hai ly do.

Moi thu muc la mkdtemp (xoa qua dung bien do). Khong Docker, khong sun_dw, khong MES, khong Groq.
Chay: python tests/test_b05j.py (tu thu muc Backend).
"""
import contextlib
import io
import json
import logging
import os
import shutil
import sys
import tempfile
from datetime import datetime, timedelta

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx  # noqa: E402

from app.dw import drive_fetch as df  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.dw import job_dem as jd  # noqa: E402

logging.basicConfig(level=logging.CRITICAL)
fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


VN = gio_vn.VN

# ============================================================================ (A) drive_fetch
ROOT = df.ROOT_ID_DEFAULT
DJVN_DIR = "1DjvnFolderIdXXXXXXXXXXXXXXXX"
TMS_ID = "1TmsNew000000000000000000000"
DJ_ID = "1DjNew0000000000000000000000"
DATA = {TMS_ID: b"TMS" * 50000, DJ_ID: b"DJVN" * 40000}
QUOTA_HTML = ("<html><head><title>Google Drive - Quota exceeded</title></head><body><p>Sorry, you can't view or "
              "download this file at this time.</p><p>Too many users have viewed or downloaded this file recently. "
              "Please try accessing the file again later.</p></body></html>")


def _row(fid, label):
    return '<div data-id="%s" data-tooltip="%s"></div>' % (fid, label)


# quota[id] = so lan con tra trang quota (-1 = mai mai); mode[id] = "quota" / "quota403" / "html" / "500"
S = {"quota": {}, "mode": {}, "hits": {}}


def handler(request):
    url = str(request.url)
    if url.startswith("https://drive.google.com/drive/folders/"):
        fid = url.rsplit("/", 1)[1]
        body = ""
        if fid == ROOT:
            body = _row(TMS_ID, "backup_2026-09-26_2210.sql SQL") + _row(DJVN_DIR, "Djvn Shared folder")
        elif fid == DJVN_DIR:
            body = _row(DJ_ID, "backup_2026-09-26_2230.sql SQL")
        return httpx.Response(200, text="<html>%s</html>" % body, headers={"Content-Type": "text/html"})
    fid = request.url.params.get("id")
    S["hits"][fid] = S["hits"].get(fid, 0) + 1
    left = S["quota"].get(fid, 0)
    mode = S["mode"].get(fid, "quota")
    if left:
        if left > 0:
            S["quota"][fid] = left - 1
        if mode == "quota":
            return httpx.Response(200, text=QUOTA_HTML, headers={"Content-Type": "text/html; charset=utf-8"})
        if mode == "quota403":
            return httpx.Response(403, text=QUOTA_HTML, headers={"Content-Type": "text/html; charset=utf-8"})
        if mode == "html":
            return httpx.Response(200, text="<html>Google Drive can't scan this file for viruses</html>",
                                  headers={"Content-Type": "text/html"})
        return httpx.Response(500, text="oops")
    return httpx.Response(200, content=DATA[fid], headers={"Content-Type": "application/octet-stream"})


client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)


class Clock:
    """Dong ho gia: sleep() cong thoi gian vao dong ho, khong ngu that."""

    def __init__(self, start):
        self.t = start
        self.slept = []

    def now(self):
        return self.t

    def sleep(self, secs):
        self.slept.append(secs)
        self.t = self.t + timedelta(seconds=secs)


def fetch(quota=None, mode=None, start=datetime(2026, 9, 28, 1, 40, tzinfo=VN), **kw):
    S.update(quota=dict(quota or {}), mode=dict(mode or {}), hits={})
    t = tempfile.mkdtemp(prefix="sun_test_b05j_df_")
    c = Clock(start)
    kq = {}
    try:
        ok = df.run(t, client=client, ket_qua=kq, sleep=c.sleep, clock=c.now, **kw)
        man = df.read_manifest(t)
        parts = sorted(os.listdir(t))
    finally:
        shutil.rmtree(t, ignore_errors=True)
    return ok, kq, man, c, parts


# (A1) Nhan dien trang quota khac trang HTML chung
for mode in ("quota", "quota403"):
    ok, kq, man, c, _ = fetch({DJ_ID: -1}, {DJ_ID: mode}, cho_quota=())
    e = man["files"].get("DJVN", {})
    check("A1 %s: DJVN trang thai quota (%s)" % (mode, kq.get("DJVN")), kq.get("DJVN", ("",))[0] == df.ST_QUOTA)
    check("A1 %s: manifest DJVN loi=quota, error noi 'quota exceeded' + cach xu ly (%s)" % (mode, e.get("error")),
          e.get("loi") == "quota" and "quota exceeded" in (e.get("error") or "").lower()
          and "tao ban sao" in (e.get("error") or "") and e.get("complete") is False)
    check("A1 %s: TMS van tai du, run False" % mode,
          ok is False and man["files"]["TMS"].get("complete") is True and kq["TMS"][0] == "tai_xong")
    check("A1 %s: last_run ghi trang thai + loi tung nguon" % mode,
          man.get("last_run", {}).get("sources") == {"TMS": "tai_xong", "DJVN": "quota"}
          and "DJVN" in man["last_run"].get("errors", {}) and "TMS" not in man["last_run"]["errors"])
ok, kq, man, c, _ = fetch({DJ_ID: -1}, {DJ_ID: "html"})
check("A1 trang HTML khong phai quota -> loi chung, khong thu lai (%s, ngu %s)" % (kq.get("DJVN"), c.slept),
      kq["DJVN"][0] == df.ST_LOI and "quota" not in kq["DJVN"][1].lower() and c.slept == []
      and man["files"]["DJVN"].get("loi") == "loi")
ok, kq, man, c, _ = fetch({DJ_ID: -1}, {DJ_ID: "500"})
check("A1 HTTP 500 -> loi chung, khong cho (%s)" % c.slept, kq["DJVN"][0] == df.ST_LOI and c.slept == [])
check("A1 DriveQuotaError la DriveError (cho bat cu van bat duoc)", issubclass(df.DriveQuotaError, df.DriveError))

# (A2) quota -> cho 30 phut -> thu lai -> du
ok, kq, man, c, parts = fetch({DJ_ID: 1})
check("A2 quota mot lan -> cho 30 phut roi du (%s, ngu %s)" % (kq, c.slept),
      ok is True and c.slept == [1800] and kq["DJVN"][0] == "tai_xong")
check("A2 DJVN complete, error None, dung byte", man["files"]["DJVN"].get("complete") is True
      and man["files"]["DJVN"].get("error") is None and man["files"]["DJVN"].get("size") == len(DATA[DJ_ID]))
check("A2 chi thu lai nguon bi quota: TMS tai 1 lan, DJVN 2 lan (%s)" % S["hits"],
      S["hits"] == {TMS_ID: 1, DJ_ID: 2})
check("A2 last_run thu_lai=1", man["last_run"].get("thu_lai") == 1 and man["last_run"]["sources"]["DJVN"] == "tai_xong")
check("A2 khong con .part", not [p for p in parts if p.endswith(".part")])
ok, kq, man, c, _ = fetch({DJ_ID: 2})
check("A2 quota hai lan -> cho 30 roi 60 phut (%s)" % c.slept, ok is True and c.slept == [1800, 3600])

# (A3) quota mai -> han chot. 01:40 VN: 30 (02:10), 60 (03:10), 120 (05:10) deu truoc 05:30 -> 3 lan roi het luot
ok, kq, man, c, _ = fetch({DJ_ID: -1})
check("A3 quota mai tu 01:40 -> cho du 30/60/120 phut, het luot (%s)" % c.slept,
      ok is False and c.slept == [1800, 3600, 7200] and S["hits"][DJ_ID] == 4)
check("A3 loi ghi so lan thu lai + ly do dung (%s)" % kq["DJVN"][1],
      "da thu lai 3 lan" in kq["DJVN"][1] and "het 3 lan thu lai" in kq["DJVN"][1]
      and man["files"]["DJVN"]["error"] == kq["DJVN"][1] and man["last_run"]["errors"]["DJVN"] == kq["DJVN"][1])
# 03:00 VN: 30 -> 03:30, 60 -> 04:30, 120 -> 06:30 > 05:30 -> dung sau 2 lan
ok, kq, man, c, _ = fetch({DJ_ID: -1}, start=datetime(2026, 9, 28, 3, 0, tzinfo=VN))
check("A3 bat dau 03:00 VN -> cho 30, 60 roi dung vi 120 phut vuot 05:30 (%s)" % c.slept,
      c.slept == [1800, 3600] and kq["DJVN"][0] == df.ST_QUOTA)
check("A3 loi noi ro han chot 05:30 gio VN (%s)" % kq["DJVN"][1],
      "vuot han chot 05:30 gio VN" in kq["DJVN"][1] and "da thu lai 2 lan" in kq["DJVN"][1])
check("A3 dong ho khong vuot han chot", c.t <= datetime(2026, 9, 28, 5, 30, tzinfo=VN))
# Dong ho UTC (113 chay UTC): 22:30 UTC = 05:30 VN hom sau -> 30 phut da vuot
ok, kq, man, c, _ = fetch({DJ_ID: -1}, start=datetime(2026, 9, 27, 22, 10, tzinfo=gio_vn.dt.timezone.utc))
check("A3 22:10 UTC = 05:10 VN -> khong cho (30 phut vuot 05:30) (%s)" % c.slept,
      c.slept == [] and "vuot han chot" in kq["DJVN"][1])
ok, kq, man, c, _ = fetch({DJ_ID: -1}, start=datetime(2026, 9, 28, 10, 0, tzinfo=VN))
check("A3 chay tay 10:00 VN (qua han chot hom nay) -> khong cho (%s)" % c.slept, c.slept == [] and ok is False)
ok, kq, man, c, _ = fetch({DJ_ID: -1}, cho_quota=())
check("A3 tat thu lai -> khong cho, loi noi ro (%s)" % kq["DJVN"][1],
      c.slept == [] and "khong thu lai" in kq["DJVN"][1])
ok, kq, man, c, _ = fetch({DJ_ID: -1}, start=datetime(2026, 9, 28, 10, 0, tzinfo=VN), han_chot=None,
                          cho_quota=(1, 2))
check("A3 han_chot None -> khong gioi han, cho theo danh sach (%s)" % c.slept, c.slept == [60, 120])
ok, kq, man, c, _ = fetch({DJ_ID: -1, TMS_ID: -1}, cho_quota=(5,))
check("A3 ca hai quota -> thu lai ca hai sau MOT lan cho (%s, %s)" % (c.slept, S["hits"]),
      c.slept == [300] and S["hits"] == {TMS_ID: 2, DJ_ID: 2})
check("A3 dry-run khong cho", fetch({DJ_ID: -1}, dry_run=True)[3].slept == [])

# (A4) Ma thoat + KET QUA
rc, line = df.summary(("TMS", "DJVN"), {"TMS": ("tai_xong", None), "DJVN": (df.ST_QUOTA, "tai x: Drive quota exceeded")},
                      False)
check("A4 mot phan -> ma 6, KET QUA noi du/hong + QUOTA DRIVE (%s)" % line,
      rc == df.EXIT_MOT_PHAN == 6 and "mot phan" in line and "du: TMS" in line and "DJVN (QUOTA DRIVE)" in line)
rc, line = df.summary(("TMS", "DJVN"), {"TMS": ("loi", "HTTP 500"), "DJVN": (df.ST_QUOTA, "q")}, False)
check("A4 hong het -> ma 1 (%s)" % line, rc == 1 and line.startswith("THIEU FILE — ") and "mot phan" not in line)
check("A4 du -> ma 0", df.summary(("TMS",), {"TMS": ("co_san", None)}, True) == (0, "DU"))
check("A4 da_nap / co_san tinh la du", df.summary(("TMS", "DJVN"), {"TMS": ("da_nap", None),
                                                                    "DJVN": ("loi", "x")}, False)[0] == 6)


class Grab(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


g = Grab()
df.log.addHandler(g)
old_lv, old_prop = df.log.level, df.log.propagate
df.log.setLevel(logging.INFO)
df.log.propagate = False  # khong in log INFO ra stdout cua bo test
t = tempfile.mkdtemp(prefix="sun_test_b05j_main_")
try:
    S.update(quota={DJ_ID: -1}, mode={}, hits={})
    rc = df.main(["--dest", t, "--khong-thu-lai"], client=client)
    kqline = [x for x in g.lines if x.startswith("KET QUA:")]
    check("A4 main --khong-thu-lai, DJVN quota -> ma 6, KET QUA mot phan (%s, %s)" % (rc, kqline[-1:]),
          rc == 6 and kqline and "mot phan" in kqline[-1] and "QUOTA DRIVE" in kqline[-1])
    S.update(quota={}, mode={}, hits={})
    check("A4 main chay lai khi het quota -> ma 0", df.main(["--dest", t, "--khong-thu-lai"], client=client) == 0)
    for bad in (["--han-chot", "25:99"], ["--cho-quota", "a,b"], ["--han-chot", "abc"]):
        try:
            with contextlib.redirect_stderr(io.StringIO()):  # argparse in usage ra stderr: khong lam ban log test
                df.main(["--dest", t] + bad, client=client)
            check("A4 %s -> bao loi tham so" % bad, False)
        except SystemExit as ex:
            check("A4 %s -> bao loi tham so (ma 2)" % bad, ex.code == 2)
finally:
    df.log.removeHandler(g)
    df.log.setLevel(old_lv)
    df.log.propagate = old_prop
    shutil.rmtree(t, ignore_errors=True)

# ============================================================================ (B) job_dem
FAKE = r'''
import json, os, sys
from datetime import datetime
mod = sys.argv[2].rsplit(".", 1)[-1]
name = mod + ("_check" if "--check" in sys.argv[3:] else "") + ("_facts" if "facts" in sys.argv[3:] else "")
cfg = json.loads(os.environ["JOB_GIA_B05J"])
with open(cfg["vet"], "a", encoding="utf-8") as f:
    f.write(json.dumps({"buoc": name, "args": sys.argv[3:]}) + "\n")
if name == "don_dep":
    os.execv(sys.executable, [sys.executable, "-m", "app.dw.don_dep"] + sys.argv[3:])
dest = os.environ["DW_BACKUP_DIR"]
now = datetime.now().isoformat(timespec="seconds")
if name == "drive_fetch" and cfg.get("drive"):
    m = cfg["drive"]
    if m.get("last_run") is not None:
        m["last_run"]["at"] = m["last_run"].get("at") or now
    with open(os.path.join(dest, "drive_manifest.json"), "w") as f:
        json.dump(m, f)
if name == "load_raw" and cfg.get("lm"):
    m = cfg["lm"]
    m["last_run"]["at"] = now
    with open(os.path.join(dest, "load_manifest.json"), "w") as f:
        json.dump(m, f)
print("2026-09-28 INFO %s %s" % ("KIEM:" if name.endswith("_check") else "KET QUA:", cfg.get("dong", {}).get(name, "gia " + name)))
sys.exit(cfg.get("ma", {}).get(name, 0))
'''
ALL = ["drive_fetch", "load_raw", "load_raw_check", "build_core", "build_core_check", "build_sun_core",
       "build_sun_core_check", "chup_api", "check_api", "check_api_facts", "load_eq", "load_eq_check", "bat_thuong",
       "quet_luoc_do", "don_dep"]  # B12b: + bat_thuong --canh-bao (tuy chon) truoc don_dep; MHM-P0: + quet_luoc_do
T_NEW = "TMS_backup_2026-09-27_2210.sql"
T_OLD = "TMS_backup_2026-09-25_2210.sql"
D_NEW = "DJVN_backup_2026-09-26_2230.sql"
D_OLD = "DJVN_backup_2026-09-25_2230.sql"
QERR = ("tai 1Dj: Drive quota exceeded (HTTP 200, \"Too many users have viewed or downloaded this file recently\") — "
        "thu lai sau / tao ban sao file tren Drive | da thu lai 3 lan, dung: het 3 lan thu lai")
DRIVE = {"files": {"TMS": {"name": T_NEW, "id": "id-t-new", "size": 10, "complete": True, "error": None},
                   "DJVN": {"name": D_NEW, "id": "id-d-new", "size": None, "complete": False, "error": QERR,
                            "loi": "quota"}},
         "last_run": {"at": None, "thu_lai": 3, "sources": {"TMS": "tai_xong", "DJVN": "quota"},
                      "errors": {"DJVN": QERR}}}
# load_raw --source TMS: nap TMS moi; DJVN giu DB cu 20260925 (last_run chi co TMS)
LM = {"dbs": {"raw_tms_20260927": {"status": "ok", "file": T_NEW, "id": "id-t-new"},
              "raw_tms_20260925": {"status": "ok", "file": T_OLD, "id": "id-t-old"},
              "raw_djvn_20260925": {"status": "ok", "file": D_OLD, "id": "id-d-old"},
              "raw_djvn_20260924": {"status": "ok", "file": "DJVN_backup_2026-09-24_2230.sql", "id": "x"}},
      "last_run": {"at": None, "ok": True, "sources": {"TMS": "nap_xong"}, "reloaded": [], "dropped": []}}
CN = datetime(2026, 9, 28, 1, 30, tzinfo=VN)  # thu Hai


class Env:
    def __init__(self):
        self.root = tempfile.mkdtemp(prefix="sun_test_b05j_job_")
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
        for name in (T_NEW, T_OLD, D_OLD, D_NEW + ".part"):
            with open(os.path.join(self.dest, name), "w") as f:
                f.write("x" * 10)
        # Trang thai truoc dem: TMS ban 25 va DJVN ban 25 da nap OK (file cu con tren dia)
        with open(os.path.join(self.dest, "drive_manifest.json"), "w") as f:
            json.dump({"files": {"TMS": {"name": T_OLD, "id": "id-t-old", "complete": True},
                                 "DJVN": {"name": D_OLD, "id": "id-d-old", "complete": True}}}, f)

    def run(self, ma=None, drive=DRIVE, lm=LM, dong=None):
        os.environ["JOB_GIA_B05J"] = json.dumps({"vet": self.vet, "ma": ma or {}, "drive": drive, "lm": lm,
                                                 "dong": dong or {}})
        old = os.environ.get("DW_API_SNAPSHOTS")
        os.environ["DW_API_SNAPSHOTS"] = self.snap  # don_dep that khong bao gio nhin snapshot that
        lines = []
        try:
            rc = jd.run(self.logs, self.dest, False, os.path.join(self.root, "khong_co_env"), python=self.py,
                        out=lines.append, now=CN)
        finally:
            if old is None:
                os.environ.pop("DW_API_SNAPSHOTS", None)
            else:
                os.environ["DW_API_SNAPSHOTS"] = old
        return rc, lines

    def traces(self):
        if not os.path.exists(self.vet):
            return []
        with open(self.vet, encoding="utf-8") as f:
            return [json.loads(x) for x in f if x.strip()]

    def jsonl(self):
        out = []
        for name in sorted(os.listdir(self.logs)):
            if name.endswith(".jsonl"):
                with open(os.path.join(self.logs, name), encoding="utf-8") as f:
                    out += [json.loads(x) for x in f if x.strip().startswith("{")]
        return out

    def close(self):
        shutil.rmtree(self.root, ignore_errors=True)


def drive_rc(rc):
    return {"drive_fetch": rc}


# (B1) DJVN quota, TMS du -> TMS nap/dung, DJVN ban cu, HONG mot phan, don_dep khong xoa DJVN
e = Env()
try:
    rc, lines = e.run(ma=drive_rc(6), dong={"drive_fetch": "THIEU FILE (mot phan) — du: TMS; hong: DJVN (QUOTA DRIVE)"})
    tr = e.traces()
    names = [t["buoc"] for t in tr]
    check("B1 mot phan -> chay tiep du 14 buoc (bo chup) (%s)" % names, names == [x for x in ALL if x != "chup_api"])
    la = [t["args"] for t in tr if t["buoc"] == "load_raw"]
    check("B1 load_raw chi --source TMS (%s)" % la, la == [["--source", "TMS"]])
    # B30c: load_eq cung chi nha may tai du; --check kiem ca hai (nha may hong giu eq cu cung ngay DB raw cu)
    la = [t["args"] for t in tr if t["buoc"] in ("load_eq", "load_eq_check")]
    check("B1 load_eq chi --source TMS, load_eq --check ca hai (%s)" % la, la == [["--source", "TMS"], ["--check"]])
    lc = [t["args"] for t in tr if t["buoc"] in ("load_raw_check", "build_core", "build_sun_core")]
    check("B1 load_raw --check / build_core / build_sun_core chay ca hai nha may (khong --source) (%s)" % lc,
          lc == [["--check"], [], []])
    check("B1 job ma 1 (HONG) (%s)" % lines[-1:], rc == 1 and lines[-1].startswith("KET QUA: HONG MOT PHAN — "))
    check("B1 KET QUA noi DJVN quota + nguon (%s)" % lines[-1:],
          "DJVN" in lines[-1] and "quota" in lines[-1].lower() and "raw_djvn_20260925" in lines[-1]
          and "raw_tms_20260927" in lines[-1])
    st = jd.read_status(e.logs)
    check("B1 trang-thai: HONG, buoc_hong '1 drive_fetch (mot phan)' (%s)" % {k: st.get(k) for k in
                                                                              ("ket_qua", "buoc_hong", "ma")},
          st["ket_qua"] == "HONG" and st["buoc_hong"] == "1 drive_fetch (mot phan)" and st["ma"] == 1)
    check("B1 trang-thai: thong_diep co DJVN + quota exceeded (%s)" % st.get("thong_diep"),
          "DJVN" in st["thong_diep"] and "quota exceeded" in st["thong_diep"].lower())
    ng = st.get("nguon") or {}
    check("B1 trang-thai: nguon TMS moi / DJVN cu kem ly do (%s)" % ng,
          ng.get("TMS", {}).get("db") == "raw_tms_20260927" and ng["TMS"].get("ban") == "moi nhat"
          and ng.get("DJVN", {}).get("db") == "raw_djvn_20260925" and ng["DJVN"].get("ban") == "cu"
          and "quota" in (ng["DJVN"].get("ly_do") or "").lower())
    out = []
    check("B1 --trang-thai -> ma 1, dong HONG mot phan", jd.trang_thai(e.logs, now=CN, out=out.append) == 1
          and out and out[0].startswith("HONG — 1 drive_fetch (mot phan):"))
    rep = open(os.path.join(e.logs, "bao-cao.md"), encoding="utf-8").read()
    check("B1 bao-cao.md: dong dau HONG mot phan, nguon DJVN BẢN CŨ (%s)" % rep.splitlines()[:1],
          rep.startswith("HONG — 1 drive_fetch (mot phan)") and "Nguồn từng nhà máy: TMS raw_tms_20260927" in rep
          and "DJVN raw_djvn_20260925 (BẢN CŨ — tải hỏng:" in rep and "HỎNG ở drive_fetch (mot phan)" in rep)
    js = e.jsonl()
    tot = [r for r in js if r["buoc"] == "(tong)"][-1]
    f1 = [r for r in js if r["buoc"] == "drive_fetch"][-1]
    check("B1 jsonl: drive_fetch ma 6 + mot_phan; (tong) ma 1, hong drive_fetch (mot phan), nguon (%s)" % tot,
          f1["ma"] == 6 and f1.get("mot_phan", {}).get("du") == ["TMS"] and tot["ma"] == 1
          and tot["hong"] == "drive_fetch (mot phan)" and tot.get("nguon", {}).get("DJVN", {}).get("ban") == "cu")
    left = sorted(os.listdir(e.dest))
    # B05m (27/09): TMS vua nap T_NEW giu toi dem sau, chi xoa T_OLD
    check("B1 don_dep: xoa TMS cu, giu TMS vua nap, GIU DJVN cu + .part DJVN moi (%s)" % left,
          T_NEW in left and T_OLD not in left and D_OLD in left and D_NEW + ".part" in left)
    dd = [r for r in js if r["buoc"] == "don_dep"][-1]
    check("B1 don_dep DAT, xoa 1 file (%s)" % dd["ket_qua"], dd["ma"] == 0 and "xoa 1 file" in dd["ket_qua"])
    lg = open(os.path.join(e.logs, "2026-09-28.log"), encoding="utf-8").read()
    check("B1 log don_dep: DJVN BO QUA", "DJVN: BO QUA" in lg)
finally:
    e.close()

# (B2) DJVN khong liet ke duoc (manifest DJVN van la ban cu da nap) -> don_dep van giu DJVN (last_run khong co DJVN)
e = Env()
try:
    drive = json.loads(json.dumps(DRIVE))
    drive["files"]["DJVN"] = {"name": D_OLD, "id": "id-d-old", "complete": True, "error": None}
    drive["last_run"]["sources"]["DJVN"] = "loi"
    drive["last_run"]["errors"] = {"DJVN": "list thu muc Djvn: HTTP 500"}
    rc, lines = e.run(ma=drive_rc(6), drive=drive)
    left = sorted(os.listdir(e.dest))
    check("B2 DJVN hong lan liet ke -> don_dep giu file DJVN (%s)" % left, D_OLD in left and T_NEW in left
          and T_OLD not in left)
    st = jd.read_status(e.logs)
    check("B2 trang-thai HONG mot phan, ly do HTTP 500 (%s)" % st.get("thong_diep"),
          rc == 1 and st["buoc_hong"] == "1 drive_fetch (mot phan)" and "HTTP 500" in st["thong_diep"])
finally:
    e.close()

# (B3) ma 6 nhung last_run khong phai cua lan nay / khong co nguon du / ma 1 -> dung o buoc 1, khong xoa gi
cases = []
stale = json.loads(json.dumps(DRIVE))
stale["last_run"]["at"] = "2000-01-01T00:00:00"
cases.append(("last_run cu", 6, stale))
none_ok = json.loads(json.dumps(DRIVE))
none_ok["last_run"]["sources"] = {"TMS": "loi", "DJVN": "quota"}
cases.append(("khong nguon nao du", 6, none_ok))
nolr = json.loads(json.dumps(DRIVE))
nolr.pop("last_run")
cases.append(("khong co last_run", 6, nolr))
cases.append(("hong het (ma 1)", 1, DRIVE))
for label, code, drive in cases:
    e = Env()
    try:
        before = sorted(os.listdir(e.dest))
        rc, lines = e.run(ma=drive_rc(code), drive=drive)
        names = [t["buoc"] for t in e.traces()]
        check("B3 %s -> dung o buoc 1 (%s, %s)" % (label, names, lines[-1:]),
              rc == 1 and names == ["drive_fetch"] and lines[-1].startswith("KET QUA: HONG o buoc 1 drive_fetch"))
        check("B3 %s -> khong xoa gi" % label, set(os.listdir(e.dest)) == set(before))
        st = jd.read_status(e.logs)
        check("B3 %s -> buoc_hong 1 drive_fetch (%s)" % (label, st.get("buoc_hong")), st["buoc_hong"] == "1 drive_fetch")
    finally:
        e.close()

# (B4) mot phan + buoc sau hong (build_core) -> dung o build_core, thong_diep co CA HAI ly do, khong don
e = Env()
try:
    before = set(os.listdir(e.dest))
    rc, lines = e.run(ma={"drive_fetch": 6, "build_core": 1})
    names = [t["buoc"] for t in e.traces()]
    check("B4 mot phan + build_core hong -> dung o buoc 4 (%s)" % names, rc == 1 and names == ALL[:4])
    st = jd.read_status(e.logs)
    check("B4 buoc_hong = 4 build_core, thong_diep co mot phan DJVN (%s)" % st.get("thong_diep"),
          st["buoc_hong"] == "4 build_core" and "mot phan" in st["thong_diep"] and "DJVN" in st["thong_diep"])
    check("B4 KET QUA co ca hai (%s)" % lines[-1:], "HONG o buoc 4 build_core" in lines[-1] and "mot phan" in lines[-1])
    check("B4 don_dep khong chay -> khong xoa file nao (chi them load_manifest.json cua load_raw gia)",
          set(os.listdir(e.dest)) == before | {"load_manifest.json"})
finally:
    e.close()

# (B5) drive_fetch duoc them thoi gian cho quota; buoc khac giu STEP_TIMEOUT
check("B5 gio toi da buoc drive_fetch >= tong cac lan cho quota mac dinh + 2 gio tai",
      jd.STEP_TIMEOUT + jd.FETCH_TIMEOUT_THEM >= sum(df.CHO_QUOTA_PHUT) * 60 + 2 * 3600)
check("B5 EXIT_MOT_PHAN chung giua job_dem va drive_fetch", jd.EXIT_MOT_PHAN == df.EXIT_MOT_PHAN == 6)
os.environ.pop("JOB_GIA_B05J", None)

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
