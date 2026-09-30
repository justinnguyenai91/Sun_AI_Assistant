# -*- coding: utf-8 -*-
"""Kiem thu doc lap B05g + B05i (sun-tester): dau vao co tinh lam hong cho phan XOA moi cua don_dep, che bi mat
trong than loi HTTP cua chup_api, chu ky bang cua drive_fetch._loaded_db, gio_vn.

Chi thu muc mkdtemp (xoa bang dung bien do). Khong Docker, khong sun_dw, khong MES, khong Drive, khong Groq.
Chay: python tests/test_tester_b05g.py (tu thu muc Backend).
"""
import datetime as dt
import io
import json
import os
import shutil
import stat
import sys
import tempfile

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx  # noqa: E402

from app.dw import check_api as ca  # noqa: E402
from app.dw import chup_api as cu  # noqa: E402
from app.dw import don_dep as dd  # noqa: E402
from app.dw import drive_fetch as df  # noqa: E402
from app.dw import gio_vn  # noqa: E402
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


def touch(path, size=5):
    with open(path, "w") as f:
        f.write("x" * size)


def quiet(_):
    pass


def rong(base):
    """Thu muc backup rong ben trong mkdtemp `base`."""
    d = os.path.join(base, "rong")
    os.makedirs(d, exist_ok=True)
    return d


F = "0123456789abcdef0123.json.gz"
G = "fedcba9876543210fedc.json.gz"

# ============================================================================ gio_vn ranh gioi
utc = dt.timezone.utc
check("31/12 16:59:59 UTC -> VN 31/12", gio_vn.hom_nay(dt.datetime(2026, 12, 31, 16, 59, 59, tzinfo=utc))
      == dt.date(2026, 12, 31))
check("31/12 17:00:00 UTC -> VN 01/01", gio_vn.hom_nay(dt.datetime(2026, 12, 31, 17, 0, 0, tzinfo=utc))
      == dt.date(2027, 1, 1))
kst = dt.timezone(dt.timedelta(hours=9))
check("gio Han (+09) 01/01 01:00 -> VN 31/12 23:00", gio_vn.bay_gio(dt.datetime(2027, 1, 1, 1, 0, tzinfo=kst))
      == dt.datetime(2026, 12, 31, 23, 0, tzinfo=gio_vn.VN))
check("29/02 nam nhuan UTC 17:00 28/02 -> VN 29/02", gio_vn.hom_nay(dt.datetime(2028, 2, 28, 17, 0, tzinfo=utc))
      == dt.date(2028, 2, 29))

# ============================================================================ don_dep: thu muc tam — ca hong
t = tempfile.mkdtemp(prefix="sun_test_tb05g_")
try:
    snap = os.path.join(t, "snap")
    for fo in ("TMS", "DJVN"):
        os.makedirs(os.path.join(snap, fo))

    def tmpdir(folder, name, files=(F, G), size=10):
        d = os.path.join(snap, folder, name)
        os.makedirs(d)
        for x in files:
            touch(os.path.join(d, x), size)
        return d

    def picked(today, **kw):
        return sorted(os.path.relpath(d, snap) for d, _ in dd.pick_snap_tmps(snap, today, out=quiet, **kw))

    # Ranh gioi nam: hom nay VN 02/01/2027, moc 7 ngay = 26/12 -> 25/12 xoa, 26/12 giu
    a = tmpdir("TMS", ".2026-12-25.aaaaaaaa.tmp")
    b = tmpdir("TMS", ".2026-12-26.bbbbbbbb.tmp")
    c = tmpdir("DJVN", ".2026-12-31.cccccccc.tmp")
    fut = tmpdir("DJVN", ".2027-06-01.ffffffff.tmp")          # ngay tuong lai
    today_d = tmpdir("DJVN", ".2027-01-02.dddddddd.tmp")      # chup dang ghi hom nay
    m13 = tmpdir("TMS", ".2026-13-01.mmmmmmmm.tmp")           # thang 13
    nl = tmpdir("TMS", ".2026-01-01.nnnnnnnn.tmp\n")          # xuong dong cuoi ten
    sp = tmpdir("TMS", ".2026-01-01.nnnn nnn.tmp")            # dau cach trong 8 ky tu
    nine = tmpdir("TMS", ".2026-01-01.nnnnnnnnn.tmp")         # 9 ky tu
    D = dt.date(2027, 1, 2)
    got = picked(D)
    check("ranh nam: chi TMS/.2026-12-25 (%s)" % got, got == [os.path.join("TMS", ".2026-12-25.aaaaaaaa.tmp")])
    # keep_days 0 / am -> coi nhu 1: thu muc cua HOM NAY (chup dang ghi) khong bao gio bi nhat
    for k in (0, -5):
        got = picked(D, keep_days=k)
        check("keep_days=%d: khong nhat thu muc hom nay / tuong lai (%s)" % (k, got),
              os.path.join("DJVN", ".2027-01-02.dddddddd.tmp") not in got
              and os.path.join("DJVN", ".2027-06-01.ffffffff.tmp") not in got)
    got = picked(D, keep_days=1)
    check("keep_days=1: 31/12 xoa (2 ngay), hom nay giu", os.path.join("DJVN", ".2026-12-31.cccccccc.tmp") in got
          and os.path.join("DJVN", ".2027-01-02.dddddddd.tmp") not in got)
    check("ten gan dung (thang 13, xuong dong, dau cach, 9 ky tu) khong bao gio nhat",
          all(os.path.relpath(x, snap) not in picked(D, keep_days=1) for x in (m13, nl, sp, nine)))
    shutil.rmtree(snap)  # nam trong t (mkdtemp)

    # Ben trong co thu la -> giu ca thu muc
    for fo in ("TMS", "DJVN"):
        os.makedirs(os.path.join(snap, fo))
    hid = tmpdir("TMS", ".2026-09-01.hid00001.tmp", files=(F, ".an"))
    up = tmpdir("TMS", ".2026-09-01.upc00001.tmp", files=("0123456789ABCDEF0123.json.gz",))
    part = tmpdir("TMS", ".2026-09-01.prt00001.tmp", files=(F, F + ".part"))
    fifo = tmpdir("DJVN", ".2026-09-01.ffo00001.tmp", files=(F,))
    os.mkfifo(os.path.join(fifo, G))
    dl = tmpdir("DJVN", ".2026-09-01.dln00001.tmp", files=(F,))
    os.makedirs(os.path.join(t, "ngoai_dir"))
    touch(os.path.join(t, "ngoai_dir", "quy.txt"))
    os.symlink(os.path.join(t, "ngoai_dir"), os.path.join(dl, G))    # symlink thu muc ten dung mau file
    ok1 = tmpdir("DJVN", ".2026-09-01.okk00001.tmp")
    lines = []
    got = sorted(d for d, _ in dd.pick_snap_tmps(snap, dt.date(2026, 9, 26), out=lines.append))
    check("file an / chu hoa / .part / FIFO / symlink-thu-muc ben trong -> giu (%s)" % got, got == [ok1])
    check("CANH BAO 5 thu muc", sum(1 for x in lines if x.startswith("CANH BAO")) == 5)
    rc = dd.run(rong(t), os.path.join(t, "log_khong_co"), dt.date(2026, 9, 26),
                out=quiet, snap=snap)
    check("run: xoa ok1, giu 5 thu muc + dich symlink", rc == 0 and not os.path.exists(ok1)
          and all(os.path.isdir(x) for x in (hid, up, part, fifo, dl))
          and os.path.exists(os.path.join(t, "ngoai_dir", "quy.txt")) and os.path.islink(os.path.join(dl, G)))

    # snap root la / tuong doi / file / rong
    check("snap='' -> rong", dd.pick_snap_tmps("", dt.date(2026, 9, 26), out=quiet) == [])
    check("snap la file -> rong", (touch(os.path.join(t, "f")) or True)
          and dd.pick_snap_tmps(os.path.join(t, "f"), dt.date(2026, 9, 26), out=quiet) == [])
    # '/' : /TMS, /DJVN khong ton tai tren may test -> rong; neu ton tai thi van chi nhat thu muc dung mau
    r = dd.pick_snap_tmps("/", dt.date(2026, 9, 26), out=quiet)
    check("snap='/' -> chi thu muc dung mau duoi /TMS|/DJVN (%s)" % r,
          all(dd.TMP_DIR_RX.fullmatch(os.path.basename(d)) for d, _ in r))
    ok2 = tmpdir("TMS", ".2026-09-01.rel00001.tmp")
    cwd = os.getcwd()
    os.chdir(t)
    try:
        rel = dd.pick_snap_tmps("snap", dt.date(2026, 9, 26), out=quiet)
    finally:
        os.chdir(cwd)
    check("snap tuong doi -> cung ket qua", [os.path.basename(d) for d, _ in rel] == [os.path.basename(ok2)])
    # Nha may la FILE (khong phai thu muc) -> bo qua, khong loi
    shutil.rmtree(os.path.join(snap, "DJVN"))
    touch(os.path.join(snap, "DJVN"))
    check("DJVN la file -> khong loi", [os.path.basename(d) for d, _ in dd.pick_snap_tmps(snap, dt.date(2026, 9, 26),
                                                                                          out=quiet)]
          == [os.path.basename(ok2)])
    shutil.rmtree(snap)

    # Chup dang ghi vao thu muc CU giua luc nhat va luc xoa -> rmdir hong, file moi con, ma 1
    for fo in ("TMS", "DJVN"):
        os.makedirs(os.path.join(snap, fo))
    race = tmpdir("TMS", ".2026-09-01.race0001.tmp")
    goc = dd.pick_snap_tmps

    def pick_roi_ghi(*a, **kw):
        r = goc(*a, **kw)
        touch(os.path.join(race, "aaaaaaaaaaaaaaaaaaaa.json.gz"))
        return r
    dd.pick_snap_tmps = pick_roi_ghi
    try:
        lines = []
        rc = dd.run(rong(t), os.path.join(t, "log_khong_co"), dt.date(2026, 9, 26),
                    out=lines.append, snap=snap)
    finally:
        dd.pick_snap_tmps = goc
    check("file moi lot vao giua chung: khong xoa file moi, ma 1, CO LOI (%s)" % lines[-1:],
          rc == 1 and os.path.exists(os.path.join(race, "aaaaaaaaaaaaaaaaaaaa.json.gz")) and "CO LOI" in lines[-1])

    # Khong xoa duoc (thu muc chi doc) -> ma 1, file con nguyen
    ro = tmpdir("DJVN", ".2026-09-01.ro000001.tmp")
    os.chmod(ro, stat.S_IRUSR | stat.S_IXUSR)
    try:
        lines = []
        rc = dd.run(rong(t), os.path.join(t, "log_khong_co"), dt.date(2026, 9, 26),
                    out=lines.append, snap=snap)
        con = sorted(os.listdir(ro))
    finally:
        os.chmod(ro, stat.S_IRWXU)
    if os.geteuid() != 0:
        check("thu muc chi doc -> ma 1, 2 file con (%s)" % con, rc == 1 and con == sorted([F, G]))

    # jsonl ranh 30 dem qua nam: hom nay 01/01/2027 -> moc 02/12: 01/12 xoa, 02/12 giu
    logs = os.path.join(t, "log")
    os.makedirs(logs)
    for x in ("2026-12-01.jsonl", "2026-12-02.jsonl", "2026-12-01.log", "2026-12-01.jsonl.gz", ".2026-01-01.jsonl"):
        touch(os.path.join(logs, x))
    got = sorted(os.path.basename(p) for p in dd.pick_jsonl(logs, dt.date(2027, 1, 1)))
    check("jsonl ranh nam: chi 2026-12-01.jsonl (%s)" % got, got == ["2026-12-01.jsonl"])
    check("keep_nights=0 -> coi nhu 1, jsonl hom nay giu",
          "2027-01-01.jsonl" not in [os.path.basename(p) for p in dd.pick_jsonl(logs, dt.date(2027, 1, 1), 0)])
finally:
    shutil.rmtree(t, ignore_errors=True)

# ============================================================================ chup_api: che bi mat
BASE = {"MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-tms.gia:9082", "DJVN": "http://mes-djvn.gia:9083"})}


def loi_http(env, text, status=401):
    cfg = cu.config(env)
    client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(status, text=text)))
    yc = next(y for y in ca.YEU_CAU_CHUP if y.folder == "TMS")
    d = tempfile.mkdtemp(prefix="sun_test_tb05g_")
    try:
        cu.chup_one(client, cfg, yc, d, cu.Budget(5))
    except cu.ChupError as e:
        return str(e)
    finally:
        client.close()
        shutil.rmtree(d, ignore_errors=True)
    return ""


def lot(tok, msg, k=6):
    """Co doan con dai >= k cua tok trong msg khong."""
    return any(tok[i:i + k] in msg for i in range(len(tok) - k + 1))


JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJzdW4ifQ.Qx-9_zZ"   # kieu token that (chi ky tu an toan URL)
env = dict(BASE, EXTERNAL_API_TOKEN=JWT, EXTERNAL_API_FEATURE_CODE="FEAT_SUN")
bad = [p for p in range(120, 175) if lot(JWT, loi_http(env, "x" * p + JWT + "y" * 80, status=500))]
check("token vat moc 160 o moi vi tri 120..174 -> khong lot doan >= 6 ky tu (%s)" % bad[:5], bad == [])
msg = loi_http(env, "token=%s&ft=%s" % (JWT, "FEAT_SUN"))
check("token + feature kieu query -> che (%s)" % msg, JWT not in msg and "FEAT_SUN" not in msg)
# Feature code la chuoi con cua token: token dai che truoc, khong con nua token. B05k: feature < 6 ky tu khong con
# che -> dung feature 6 ky tu de giu y ca nay
env2 = dict(BASE, EXTERNAL_API_TOKEN="abcFEATUPxyz123456", EXTERNAL_API_FEATURE_CODE="FEATUP")
msg = loi_http(env2, "Bearer abcFEATUPxyz123456 | FEATUP")
check("feature la chuoi con cua token -> che het (%s)" % msg, "abc" not in msg and "xyz" not in msg
      and "FEAT" not in msg)
# Feature chi dau cach -> khong vao secrets (khong che chuoi rong / dau cach)
env3 = dict(BASE, EXTERNAL_API_TOKEN="tokRiengBiet999", EXTERNAL_API_FEATURE_CODE="   ")
cfg3 = cu.config(env3)
check("feature '   ' -> secrets khong co chuoi rong/dau cach (%s)" % cfg3["secrets"],
      all(s.strip() for s in cfg3["secrets"]))
msg = loi_http(env3, "a b  c   d")
check("feature '   ' -> than loi giu nguyen dau cach", msg.endswith("HTTP 401 a b  c   d"))
# 'BEARER' viet hoa + nhieu dau cach trong env
env4 = dict(BASE, EXTERNAL_API_TOKEN="BEARER    tokHoaThuong77")
msg = loi_http(env4, "echo tokHoaThuong77 / Bearer tokHoaThuong77")
check("env 'BEARER    tok' -> che dang tran (%s)" % msg, "tokHoaThuong77" not in msg)
# Than rong / chi xuong dong
check("than loi rong -> khong vo", loi_http(env, "", status=503).endswith("HTTP 503 "))
msg = loi_http(env, "a\n%s\nb" % JWT, status=500)
check("token giua hai dong -> che, xuong dong thanh dau cach (%s)" % msg, JWT not in msg and "\n" not in msg)
check("mask voi secrets co chuoi rong -> khong vo / khong nhan ***", cu.mask("abc", ["", None]) == "abc")

# ============================================================================ drive_fetch._loaded_db
SIG = lr.tables_sig(lr.CORE_TABLES)
t = tempfile.mkdtemp(prefix="sun_test_tb05g_")
try:
    def lm(dbs):
        with open(os.path.join(t, df.LOAD_MANIFEST_NAME), "w", encoding="utf-8") as f:
            json.dump({"dbs": dbs}, f)
    NAME, FID = "TMS_backup_2026-09-25_2210.sql", "1Abc"
    ok = {"status": "ok", "file": NAME, "id": FID, "tables_sig": SIG}
    for tag, rec, want in (("dung het", ok, "raw_x"),
                           ("sig la so", dict(ok, tables_sig=123), None),
                           ("sig None", dict(ok, tables_sig=None), None),
                           ("sig chu hoa", dict(ok, tables_sig=SIG.upper()), None if SIG != SIG.upper() else "raw_x"),
                           ("status OK hoa", dict(ok, status="OK"), None),
                           ("status loading", dict(ok, status="loading"), None),
                           ("file khac", dict(ok, file=NAME + ".bak"), None),
                           ("id khac", dict(ok, id="1Abd"), None)):
        lm({"raw_x": rec})
        check("_loaded_db %s -> %r" % (tag, want), df._loaded_db(t, NAME, FID) == want)
    # Hai DB: ban cu sig lech, ban moi sig dung -> tra ban dung
    lm({"raw_cu": dict(ok, tables_sig="0" * 16), "raw_moi": ok})
    check("_loaded_db hai ban ghi, chi mot sig dung -> raw_moi", df._loaded_db(t, NAME, FID) == "raw_moi")
    lm({"raw_cu": dict(ok, tables_sig="0" * 16)})
    check("_loaded_db chi ban sig lech -> None", df._loaded_db(t, NAME, FID) is None)
    with open(os.path.join(t, df.LOAD_MANIFEST_NAME), "w") as f:
        f.write('{"dbs": null}')
    check("_loaded_db dbs null -> None", df._loaded_db(t, NAME, FID) is None)
    os.remove(os.path.join(t, df.LOAD_MANIFEST_NAME))  # file do chinh test tao trong mkdtemp
    check("_loaded_db khong co manifest -> None", df._loaded_db(t, NAME, FID) is None)
    check("chu ky khong phu thuoc thu tu/trung (load_raw ghi = drive_fetch doi)",
          lr.tables_sig(list(reversed(sorted(lr.CORE_TABLES))) + list(lr.CORE_TABLES)[:3]) == SIG)
finally:
    shutil.rmtree(t, ignore_errors=True)

# ============================================================================ job_dem._json_dict ca la
for raw in ('﻿{"a":1}', '{"a":1} ', "'{}'", '{"":1}', "'{\"a\":1}", "{\"a\":1}'"):
    check("_json_dict(%r) khop chup_api" % raw, jd._json_dict(raw) == bool(cu._json_env({"k": raw}, "k")))

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
