# -*- coding: utf-8 -*-
"""B05g + B05i — vun cua reviewer B05a/B05f.

B05g (1) mot mui gio VN dung chung (gio_vn.VN) cho job_dem / chup_api / check_api; gio_vn.hom_nay doi UTC -> VN.
     (2) don_dep chay tay khong --hom-nay: moc "hom nay" la ngay VN (gio_vn), khong phai date.today() cua may.
     (3) xoay vong `<ngay>.jsonl` > 30 dem (cung moc .log) va thu muc tam chup hong `<snap>/<TMS|DJVN>/.<ngay>.*.tmp`
         > 7 ngay: CHI dung mau ten, khong symlink (thu muc tam / thu muc nha may / file ben trong), ben trong co gi
         la -> giu ca thu muc; --thu khong xoa; ghi tung thu da xoa + dung luong.
B05i (1) read_env_file GIU ma tu viet (dotenv khong bao ten khoa nhay khong dong) — da co 61+32+37 ca o bo khac.
     (2) job_dem._json_dict = chup_api._json_env (cung ket qua tren cac dang kho).
     (3) chup_api HTTP != 200: token (tran / 'Bearer ...') va EXTERNAL_API_FEATURE_CODE bi che o MOI lan xuat hien,
         ke ca token nam vat qua moc cat 160 ky tu.

Chi thu muc mkdtemp (xoa bang bien do). Khong Docker, khong sun_dw, khong MES, khong Groq.
Chay: python tests/test_b05g.py (tu thu muc Backend).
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

import httpx  # noqa: E402

from app.dw import check_api as ca  # noqa: E402
from app.dw import chup_api as cu  # noqa: E402
from app.dw import don_dep as dd  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.dw import job_dem as jd  # noqa: E402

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


# ============================================================================ B05g (1) mui gio chung
check("job_dem / chup_api / check_api dung chung gio_vn.VN", jd.VN is gio_vn.VN and cu.VN is gio_vn.VN
      and ca.VN is gio_vn.VN)
check("VN = +07", gio_vn.VN.utcoffset(None) == dt.timedelta(hours=7))
utc = dt.timezone.utc
check("18:30 UTC 26/09 -> ngay VN 27/09", gio_vn.hom_nay(dt.datetime(2026, 9, 26, 18, 30, tzinfo=utc))
      == dt.date(2026, 9, 27))
check("16:59 UTC 26/09 -> ngay VN 26/09", gio_vn.hom_nay(dt.datetime(2026, 9, 26, 16, 59, tzinfo=utc))
      == dt.date(2026, 9, 26))
check("31/12 17:00 UTC -> 01/01 nam sau", gio_vn.hom_nay(dt.datetime(2026, 12, 31, 17, 0, tzinfo=utc))
      == dt.date(2027, 1, 1))
check("now khong mui gio = da la gio VN", gio_vn.hom_nay(dt.datetime(2026, 9, 26, 23, 59)) == dt.date(2026, 9, 26))
now = gio_vn.bay_gio()
check("bay_gio() co mui gio +07", now.utcoffset() == dt.timedelta(hours=7))

# ============================================================================ B05g (2) don_dep: hom nay = ngay VN
t = tempfile.mkdtemp(prefix="sun_test_b05g_")
try:
    logs = os.path.join(t, "log")
    os.makedirs(logs)
    # Hom nay VN 27/09 (may UTC con 26/09): moc 30 dem = 28/08 -> 2026-08-27 xoa; neu lay ngay may thi giu
    for x in ("2026-08-27.log", "2026-08-28.log", "2026-08-27.jsonl"):
        touch(os.path.join(logs, x))
    goc = gio_vn.hom_nay
    gio_vn.hom_nay = lambda now=None: goc(dt.datetime(2026, 9, 26, 18, 30, tzinfo=utc))
    try:
        lines = []
        os.makedirs(os.path.join(t, "rong"))
        rc = dd.run(os.path.join(t, "rong"), logs, None, out=lines.append)
    finally:
        gio_vn.hom_nay = goc
    left = sorted(os.listdir(logs))
    check("don_dep khong truyen ngay -> dung ngay VN 27/09 (xoa 08-27 log+jsonl, giu 08-28) (%s)" % left,
          rc == 0 and left == ["2026-08-28.log"])
finally:
    shutil.rmtree(t, ignore_errors=True)

# ============================================================================ B05g (3) xoay vong jsonl + thu muc tam
TODAY = dt.date(2026, 9, 26)
t = tempfile.mkdtemp(prefix="sun_test_b05g_")
try:
    logs = os.path.join(t, "log")
    os.makedirs(logs)
    names = ["2026-08-26.jsonl", "2026-08-27.jsonl", "2026-09-26.jsonl", "2026-02-30.jsonl", "2026-08-01.jsonl.1",
             "2026-08-01.JSONL", "x2026-08-01.jsonl", "2026-08-0１.jsonl", "bao-cao.md"]
    for x in names:
        touch(os.path.join(logs, x))
    os.makedirs(os.path.join(logs, "2026-07-01.jsonl"))  # thu muc trung mau
    ngoai = os.path.join(t, "ngoai")
    os.makedirs(ngoai)
    touch(os.path.join(ngoai, "quan_trong.txt"))
    os.symlink(os.path.join(ngoai, "quan_trong.txt"), os.path.join(logs, "2026-07-02.jsonl"))
    got = sorted(os.path.basename(p) for p in dd.pick_jsonl(logs, TODAY))
    check("jsonl > 30 dem: chi 2026-08-26.jsonl (%s)" % got, got == ["2026-08-26.jsonl"])
    check("pick_logs khong nhat .jsonl", dd.pick_logs(logs, TODAY) == [])

    # --- thu muc tam chup
    snap = os.path.join(t, "snap")
    F = "0123456789abcdef0123.json.gz"
    G = "fedcba9876543210fedc.json.gz"

    def tmpdir(folder, name, files=(F, G), size=1000):
        d = os.path.join(snap, folder, name)
        os.makedirs(d)
        for x in files:
            touch(os.path.join(d, x), size)
        return d

    cu_tms = tmpdir("TMS", ".2026-09-18.abcd_123.tmp")        # 8 ngay -> xoa
    ranh = tmpdir("TMS", ".2026-09-19.abcd_124.tmp")          # dung 7 ngay -> giu
    cu_djvn = tmpdir("DJVN", ".2026-08-01.zzzzzzzz.tmp", files=())  # rong (hong o luot dau) -> xoa
    la = [tmpdir("TMS", x) for x in (".2026-09-01.ABCD1234.tmp",  # chu hoa: mkdtemp khong sinh
                                     ".2026-09-01.abc.tmp",       # ngan
                                     "2026-09-01.abcd1234.tmp",   # thieu dau cham
                                     ".2026-09-01.abcd1234.tmp.1",
                                     ".2026-02-30.abcd1234.tmp",  # ngay ao
                                     ".2026-09-0１.abcd1234.tmp")]
    ngoai_nm = tmpdir("KHAC", ".2026-09-01.abcd1234.tmp")      # khong phai thu muc nha may
    goc_snap = tmpdir("", ".2026-09-01.abcd1234.tmp")         # ngay tai goc snap
    # Ben trong co file la / thu muc con / symlink -> giu nguyen ca thu muc
    odd1 = tmpdir("TMS", ".2026-09-01.odd00001.tmp", files=(F, "ghi_chu.txt"))
    odd2 = tmpdir("TMS", ".2026-09-01.odd00002.tmp")
    os.makedirs(os.path.join(odd2, "con"))
    odd3 = tmpdir("DJVN", ".2026-09-01.odd00003.tmp", files=(F,))
    os.symlink(os.path.join(ngoai, "quan_trong.txt"), os.path.join(odd3, G))
    # Thu muc tam la symlink tro ra ngoai -> khong dong, dich nguyen
    dich = os.path.join(t, "dich_tmp")
    os.makedirs(dich)
    touch(os.path.join(dich, F))
    os.symlink(dich, os.path.join(snap, "DJVN", ".2026-09-01.link0001.tmp"))
    # File (khong phai thu muc) trung mau -> khong dong
    touch(os.path.join(snap, "DJVN", ".2026-09-01.file0001.tmp"))
    # Thu muc chup da doi ten (snapshot that) -> khong bao gio dong
    that = tmpdir("TMS", "2026-09-01")

    lines = []
    got = sorted(d for d, _ in dd.pick_snap_tmps(snap, TODAY, out=lines.append))
    check("tmp > 7 ngay: chi TMS 09-18 + DJVN 08-01 rong (%s)" % [os.path.relpath(x, snap) for x in got],
          got == sorted([cu_tms, cu_djvn]))
    check("CANH BAO cho 3 thu muc co thu la (%d)" % sum(1 for x in lines if x.startswith("CANH BAO")),
          sum(1 for x in lines if x.startswith("CANH BAO")) == 3)

    # Thu muc nha may la symlink -> bo qua ca nha may
    snap2 = os.path.join(t, "snap2")
    os.makedirs(snap2)
    os.symlink(os.path.join(snap, "TMS"), os.path.join(snap2, "TMS"))
    check("thu muc nha may la symlink -> khong nhat gi", dd.pick_snap_tmps(snap2, TODAY, out=quiet) == [])
    check("snap khong ton tai / None -> rong", dd.pick_snap_tmps(os.path.join(t, "khong_co"), TODAY) == []
          and dd.pick_snap_tmps(None, TODAY) == [])

    def snapshot_tree():
        out = []
        for root, dirs, files in os.walk(t):
            for x in dirs + files:
                p = os.path.join(root, x)
                out.append((os.path.relpath(p, t), os.path.islink(p)))
        return sorted(out)

    # --thu: khong xoa gi
    os.makedirs(os.path.join(t, "rong"))
    before = snapshot_tree()
    lines = []
    rc =dd.run(os.path.join(t, "rong"), logs, TODAY, dry=True, out=lines.append, snap=snap)
    check("--thu: khong xoa gi, liet ke 2 thu muc tam", rc == 0 and snapshot_tree() == before
          and sum(1 for x in lines if x.startswith("SE XOA thu muc tam")) == 2
          and "1 file, 2 thu muc tam" in lines[-1])

    # snap=None (goi run truc tiep, nhu cac test cu) -> khong dong toi thu muc tam
    lines = []
    rc = dd.run(os.path.join(t, "rong"), logs, TODAY, dry=True, out=lines.append)
    check("run(snap=None) -> khong xoay vong thu muc tam", rc == 0 and "0 thu muc tam" in lines[-1])

    # That
    lines = []
    rc = dd.run(os.path.join(t, "rong"), logs, TODAY, out=lines.append, snap=snap)
    check("xoa: ma 0, KET QUA 1 file + 2 thu muc tam (%s)" % lines[-1:],
          rc == 0 and lines[-1].startswith("KET QUA: DU xoa 1 file, 2 thu muc tam"))
    check("thu muc tam cu da mat, cac thu khac con", not os.path.exists(cu_tms) and not os.path.exists(cu_djvn)
          and os.path.isdir(ranh) and all(os.path.isdir(x) for x in la + [ngoai_nm, goc_snap, odd1, odd2, odd3, that]))
    check("file ben trong thu muc giu nguyen", os.path.exists(os.path.join(odd1, F))
          and os.path.exists(os.path.join(ranh, F)) and os.path.exists(os.path.join(that, G)))
    check("symlink thu muc tam + dich nguyen", os.path.islink(os.path.join(snap, "DJVN", ".2026-09-01.link0001.tmp"))
          and os.path.exists(os.path.join(dich, F)) and os.path.exists(os.path.join(ngoai, "quan_trong.txt")))
    check("file trung mau .tmp con", os.path.isfile(os.path.join(snap, "DJVN", ".2026-09-01.file0001.tmp")))
    dong = [x for x in lines if x.startswith("DA XOA thu muc tam")]
    check("ghi tung thu muc da xoa + dung luong (%s)" % dong,
          len(dong) == 2 and any(cu_tms in x and "2 file, 2000 byte" in x for x in dong)
          and any(cu_djvn in x and "0 file, 0 byte" in x for x in dong))
    check("KET QUA cong dung luong thu muc tam", "0.00 GB" in lines[-1])
    check("jsonl: 08-26 xoa, 08-27 / ten la / symlink con",
          not os.path.exists(os.path.join(logs, "2026-08-26.jsonl"))
          and all(os.path.lexists(os.path.join(logs, x)) for x in names if x != "2026-08-26.jsonl")
          and os.path.islink(os.path.join(logs, "2026-07-02.jsonl")))
    lines = []
    rc = dd.run(os.path.join(t, "rong"), logs, TODAY, out=lines.append, snap=snap)
    check("chay lai -> 0 file, 0 thu muc", rc == 0 and "xoa 0 file, 0 thu muc tam" in lines[-1])

    # main() mac dinh --snap = check_api.snap_root() ($DW_API_SNAPSHOTS) nhu chup_api
    old = os.environ.get(ca.SNAP_ENV)
    os.environ[ca.SNAP_ENV] = snap
    try:
        check("snap_root doc $DW_API_SNAPSHOTS", ca.snap_root() == snap)
        moi = tmpdir("DJVN", ".2026-09-02.mainmain.tmp")
        rc = dd.main(["--dest", os.path.join(t, "rong"), "--log-dir", logs, "--hom-nay", "2026-09-26"])
        check("main() khong --snap -> dung $DW_API_SNAPSHOTS, xoa thu muc tam cu", rc == 0 and not os.path.exists(moi))
    finally:
        if old is None:
            os.environ.pop(ca.SNAP_ENV, None)
        else:
            os.environ[ca.SNAP_ENV] = old
    check("snap_root khong env -> DEFAULT_SNAP", old is not None or ca.snap_root() == ca.DEFAULT_SNAP)
finally:
    shutil.rmtree(t, ignore_errors=True)

# ============================================================================ B05i (2) _json_dict = chup_api._json_env
for raw in ('{"TMS": "http://a"}', "'{\"TMS\": \"http://a\"}'", '"{}"', "{}", "[1]", "", "  ", "{hong", '"{"a":1}"',
            "null", '{"a": 1}', "'  {\"a\": 1}  '", "\"'{\"a\":1}'\""):
    check("_json_dict(%r) khop chup_api" % raw, jd._json_dict(raw) == bool(cu._json_env({"k": raw}, "k")))

# ============================================================================ B05i (3) che token trong than loi HTTP
TOKEN = "tokBIMAT123456"
FEAT = "feat.bimat"
BASE = {"MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-tms.gia:9082", "DJVN": "http://mes-djvn.gia:9083"})}


def loi_http(env, text, status=401):
    cfg = cu.config(env)
    client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(status, text=text)))
    yc = next(y for y in ca.YEU_CAU_CHUP if y.folder == "TMS")
    d = tempfile.mkdtemp(prefix="sun_test_b05g_")
    try:
        cu.chup_one(client, cfg, yc, d, cu.Budget(5))
    except cu.ChupError as e:
        return str(e)
    finally:
        client.close()
        shutil.rmtree(d, ignore_errors=True)
    return ""


env = dict(BASE, EXTERNAL_API_TOKEN=TOKEN, EXTERNAL_API_FEATURE_CODE=FEAT)
msg = loi_http(env, "sai token %s; header Authorization: Bearer %s; feature=%s; lai %s" % (TOKEN, TOKEN, FEAT, TOKEN))
check("401: khong con token / feature trong thong diep (%s)" % msg,
      msg and TOKEN not in msg and FEAT not in msg and "HTTP 401" in msg and cu.MASK in msg)
check("401: con lai phan khong bi mat", "sai token" in msg and "feature=" in msg)
# Token vat qua moc 160: che truoc khi cat -> khong lot nua dau
msg = loi_http(env, "x" * 150 + TOKEN + "y" * 50, status=500)
check("token nam vat moc 160 ky tu: khong lot tien to (%s)" % msg[-40:], TOKEN[:8] not in msg and "HTTP 500" in msg)
# Token co san 'Bearer ' trong env: che ca dang tran lan dang co Bearer
env2 = dict(BASE, EXTERNAL_API_TOKEN="Bearer " + TOKEN)
msg = loi_http(env2, "tran=%s co_bearer=Bearer %s" % (TOKEN, TOKEN), status=403)
check("token env 'Bearer ...': che ca hai dang (%s)" % msg, TOKEN not in msg and "Bearer tok" not in msg)
# MES_API_TOKEN thay EXTERNAL_API_TOKEN cung bi che
env3 = dict(BASE, MES_API_TOKEN=TOKEN)
msg = loi_http(env3, "echo %s" % TOKEN, status=502)
check("MES_API_TOKEN cung bi che (%s)" % msg, TOKEN not in msg and "HTTP 502" in msg)
# Khong co feature code: khong che chuoi rong (than loi giu nguyen)
msg = loi_http(env3, "abc def", status=404)
check("khong feature: than loi giu nguyen (%s)" % msg, msg.endswith("HTTP 404 abc def"))
check("mask(): che moi lan, chuoi dai truoc", cu.mask("a Bearer T b T", ["Bearer T", "T"]) == "a *** b ***")
check("mask(): khong secrets -> nguyen", cu.mask("abc", None) == "abc" and cu.mask("abc", []) == "abc")
check("config() tra secrets co token + feature", set(cu.config(env)["secrets"]) >= {TOKEN, FEAT})

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
