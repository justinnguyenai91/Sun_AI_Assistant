# -*- coding: utf-8 -*-
"""Kiem thu doc lap B05m (tester): luat xoa moi (chu san pham 27/09) — moi nha may GIU ban moi nhat da nap OK, chi xoa
ban CU HON; drive_fetch `co_san` khi file con tren dia khop manifest.

Mo phong nhieu dem lien tiep: Drive gia (httpx.MockTransport) -> drive_fetch.run -> "load_raw" gia (ghi
load_manifest.json nhu load_raw that: dbs + last_run.sources + tables_sig) -> don_dep.run xoa THAT trong mkdtemp.
Ca co tinh lam hong: nap mot phan (B05j), last_run cu, id Drive lech, hai ban cung ngay khac gio, ban moi hon tai do
(.part), ranh gioi 31/12 -> 01/01, ban da nap bi xoa tay, file con tren dia bi cat / noi them / id khac manifest.
Khong Docker, khong sun_dw, khong Drive/MES that, khong Groq. Moi thu muc la mkdtemp (xoa qua dung bien do).
Chay: python tests/test_tester_b05m.py (tu Backend).
"""
import datetime as dt
import io
import json
import logging
import os
import shutil
import sys
import tempfile

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx  # noqa: E402

from app.dw import don_dep as dd  # noqa: E402
from app.dw import drive_fetch as df  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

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


ROOT = df.ROOT_ID_DEFAULT
DJVN_DIR = "1DjvnFolderIdB05mXXXXXXXXXXXX"
SIG = lr.tables_sig(lr.CORE_TABLES)

# Trang thai Drive gia: latest[src] = (id, ten Drive); data[id] = bytes; quota = tap id tra trang quota; hits[id]
S = {"latest": {}, "data": {}, "quota": set(), "hits": {}}
QUOTA_HTML = ("<html><head><title>Google Drive - Quota exceeded</title></head><body>Too many users have viewed or "
              "downloaded this file recently.</body></html>")


def _row(fid, label):
    return '<div data-id="%s" data-tooltip="%s"></div>' % (fid, label)


def handler(request):
    url = str(request.url)
    if url.startswith("https://drive.google.com/drive/folders/"):
        fid = url.rsplit("/", 1)[1]
        body = ""
        if fid == ROOT:
            i, nm = S["latest"]["TMS"]
            body = _row(i, nm + " SQL") + _row(DJVN_DIR, "Djvn Shared folder")
        elif fid == DJVN_DIR:
            i, nm = S["latest"]["DJVN"]
            body = _row(i, nm + " SQL")
        return httpx.Response(200, text="<html>%s</html>" % body, headers={"Content-Type": "text/html"})
    fid = request.url.params.get("id")
    S["hits"][fid] = S["hits"].get(fid, 0) + 1
    if fid in S["quota"]:
        return httpx.Response(200, text=QUOTA_HTML, headers={"Content-Type": "text/html; charset=UTF-8"})
    return httpx.Response(200, content=S["data"][fid], headers={"Content-Type": "application/octet-stream"})


client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)


def drive(tms, djvn):
    """tms/djvn = (id, ngay, gio) — dat ban moi nhat tren Drive."""
    for src, (fid, day, hm) in (("TMS", tms), ("DJVN", djvn)):
        S["latest"][src] = (fid, "backup_%s_%s.sql" % (day, hm))
        S["data"].setdefault(fid, (src[0] + fid[-2:]).encode() * 1000)


def fetch(dest):
    kq = {}
    df.run(dest, client=client, ket_qua=kq, cho_quota=(), han_chot=None, sleep=lambda s: None)
    return kq


def load(dest, facs, status=None):
    """Nhu load_raw: nap ban moi nhat cua drive_manifest cho `facs`; last_run.sources chi co `facs`."""
    status = status or {}
    lm = lr.read_load_manifest(dest)
    drv = df.read_manifest(dest)["files"]
    srcs = {}
    for f in facs:
        e = drv[f]
        st = status.get(f, "nap_xong")
        srcs[f] = st
        if st == "nap_xong":
            lm["dbs"]["raw_%s_%s" % (f.lower(), e["name"][-19:-4].replace("-", ""))] = {
                "status": "ok", "file": e["name"], "id": e["id"], "tables_sig": SIG}
    lm["last_run"] = {"ok": True, "sources": srcs}
    with open(os.path.join(dest, "load_manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(lm, fh)


def clean(dest, logs):
    lines = []
    rc = dd.run(dest, logs, today=dt.date(2026, 9, 28), out=lines.append)
    return rc, lines


def backups(dest):
    return sorted(x for x in os.listdir(dest) if x.startswith(("TMS_backup", "DJVN_backup")))


def T(day, hm="2210"):
    return "TMS_backup_%s_%s.sql" % (day, hm)


def D(day, hm="2230"):
    return "DJVN_backup_%s_%s.sql" % (day, hm)


t = tempfile.mkdtemp(prefix="sun_test_tester_b05m_")
try:
    # ---------------------------------------------------------------- 1. chu ky nhieu dem, ca duong mot phan
    dest, logs = os.path.join(t, "cyc"), os.path.join(t, "cyc_log")
    os.makedirs(logs)
    drive(("1T000000000000000000000000001", "2026-09-26", "2210"), ("1D000000000000000000000000001", "2026-09-26", "2230"))
    kq = fetch(dest)
    check("dem1 tai xong ca hai", kq["TMS"][0] == "tai_xong" and kq["DJVN"][0] == "tai_xong")
    load(dest, ["TMS", "DJVN"])
    rc, lines = clean(dest, logs)
    check("dem1 don_dep rc 0", rc == 0)
    check("dem1 GIU ban vua nap (khong xoa ngay)", backups(dest) == [D("2026-09-26"), T("2026-09-26")])
    check("dem1 noi dung ban giu con nguyen", open(os.path.join(dest, T("2026-09-26")), "rb").read()
          == S["data"]["1T000000000000000000000000001"])

    # dem 2: Drive khong co ban moi -> co_san, khong tai lai (khong ton quota), khong xoa gi
    S["hits"].clear()
    kq = fetch(dest)
    check("dem2 khong ban moi -> co_san ca hai", kq["TMS"][0] == "co_san" and kq["DJVN"][0] == "co_san")
    check("dem2 khong goi tai lan nao", S["hits"] == {})
    load(dest, ["TMS", "DJVN"], {"TMS": "da_co", "DJVN": "da_co"})
    clean(dest, logs)
    check("dem2 da_co van giu dung 1 ban/nha may", backups(dest) == [D("2026-09-26"), T("2026-09-26")])

    # dem 3: ca hai co ban moi, nap OK -> xoa ban dem truoc, con dung 1 ban/nha may
    drive(("1T000000000000000000000000003", "2026-09-27", "2210"), ("1D000000000000000000000000003", "2026-09-27", "2230"))
    fetch(dest)
    check("dem3 luc dang tai toi da 2 ban/nha may", len(backups(dest)) == 4)
    load(dest, ["TMS", "DJVN"])
    clean(dest, logs)
    check("dem3 sau don_dep con dung 1 ban moi nhat/nha may", backups(dest) == [D("2026-09-27"), T("2026-09-27")])

    # dem 4: TMS moi OK, DJVN quota (mot phan B05j) -> load_raw --source TMS
    drive(("1T000000000000000000000000004", "2026-09-28", "2210"), ("1D000000000000000000000000004", "2026-09-28", "2230"))
    S["quota"].add("1D000000000000000000000000004")
    kq = fetch(dest)
    check("dem4 DJVN quota", kq["DJVN"][0] == df.ST_QUOTA and kq["TMS"][0] == "tai_xong")
    load(dest, ["TMS"])
    rc, lines = clean(dest, logs)
    check("dem4 TMS xoa ban cu, giu ban moi; DJVN nap hong giu ban cu (ban moi nhat da nap)",
          backups(dest) == [D("2026-09-27"), T("2026-09-28")])
    check("dem4 log DJVN BO QUA", any("DJVN: BO QUA" in x for x in lines))

    # dem 5: DJVN het quota, nap OK -> xoa ban DJVN dem 3; TMS da_co
    S["quota"].clear()
    kq = fetch(dest)
    check("dem5 TMS co_san, DJVN tai_xong", kq["TMS"][0] == "co_san" and kq["DJVN"][0] == "tai_xong")
    load(dest, ["TMS", "DJVN"], {"TMS": "da_co"})
    clean(dest, logs)
    check("dem5 con dung 1 ban/nha may", backups(dest) == [D("2026-09-28"), T("2026-09-28")])

    # dem 6: TMS tai xong nhung load_raw TMS hong (job dung truoc don_dep -> neu don_dep lo chay tay: last_run loi)
    drive(("1T000000000000000000000000006", "2026-09-29", "2210"), ("1D000000000000000000000000004", "2026-09-28", "2230"))
    fetch(dest)
    load(dest, ["TMS", "DJVN"], {"TMS": "loi", "DJVN": "da_co"})
    clean(dest, logs)
    check("dem6 TMS nap hong -> giu ca ban da nap + ban moi chua nap",
          backups(dest) == [D("2026-09-28"), T("2026-09-28"), T("2026-09-29")])

    # ---------------------------------------------------------------- 2. pick_backups: duong bien tung ca
    def case(name, files, drv, loaded, last, parts=()):
        d = os.path.join(t, name)
        os.makedirs(d)
        for x in files:
            with open(os.path.join(d, x), "w") as fh:
                fh.write("x")
        for x in parts:
            with open(os.path.join(d, x), "w") as fh:
                fh.write("p")
        with open(os.path.join(d, "drive_manifest.json"), "w") as fh:
            json.dump({"files": {k: {"name": v[0], "id": v[1], "complete": v[2]} for k, v in drv.items()}}, fh)
        with open(os.path.join(d, "load_manifest.json"), "w") as fh:
            json.dump({"dbs": {"db%d" % i: {"status": "ok", "file": f, "id": i_} for i, (f, i_) in enumerate(loaded)},
                       "last_run": {"sources": last} if last is not None else None}, fh)
        lines = []
        got = sorted(os.path.basename(p) for p in dd.pick_backups(d, out=lines.append))
        return got, lines

    # hai ban cung ngay khac gio
    got, _ = case("cungngay", [T("2026-09-27", "0000"), T("2026-09-27", "0100"), T("2026-09-27", "1300")],
                  {"TMS": (T("2026-09-27", "0100"), "idA", True)}, [(T("2026-09-27", "0100"), "idA")], {"TMS": "nap_xong"})
    check("cung ngay: chi xoa 0000, giu 0100 (da nap) + 1300 (moi hon)", got == [T("2026-09-27", "0000")])

    # ranh gioi nam
    got, _ = case("nam", [T("2026-12-30"), T("2026-12-31"), T("2027-01-01", "0100")],
                  {"TMS": (T("2026-12-31"), "idB", True)}, [(T("2026-12-31"), "idB")], {"TMS": "da_co"})
    check("31/12 da nap: xoa 30/12, giu 31/12 + 01/01 moi hon", got == [T("2026-12-30")])
    got, _ = case("nam2", [T("2026-12-30"), T("2026-12-31"), T("2027-01-01", "0100")],
                  {"TMS": (T("2027-01-01", "0100"), "idC", True)}, [(T("2027-01-01", "0100"), "idC")], {"TMS": "nap_xong"})
    check("01/01 da nap: xoa 30/12 + 31/12", got == [T("2026-12-30"), T("2026-12-31")])

    # id Drive lech (Drive thay noi dung giu ten) -> giu het
    got, lines = case("idlech", [T("2026-09-26"), T("2026-09-27")],
                      {"TMS": (T("2026-09-27"), "idMOI", True)}, [(T("2026-09-27"), "idCU")], {"TMS": "nap_xong"})
    check("id Drive lech -> khong xoa gi", got == [] and any("id Drive khac" in x for x in lines))

    # last_run cu: load_manifest co ban ghi ok, nhung lan load_raw gan nhat khong co nha may nay
    got, _ = case("lastcu", [D("2026-09-26"), D("2026-09-27")],
                  {"DJVN": (D("2026-09-27"), "idD", True)}, [(D("2026-09-27"), "idD")], {"TMS": "nap_xong"})
    check("last_run khong co DJVN -> giu het DJVN", got == [])
    got, _ = case("lastnone", [D("2026-09-26"), D("2026-09-27")],
                  {"DJVN": (D("2026-09-27"), "idD", True)}, [(D("2026-09-27"), "idD")], None)
    check("last_run null -> giu het", got == [])
    for bad in ("cu_bo_qua", "loi", "NAP_XONG", "", None, 1, ["nap_xong"]):
        got, _ = case("last_%s" % abs(hash(str(bad))), [D("2026-09-26"), D("2026-09-27")],
                      {"DJVN": (D("2026-09-27"), "idD", True)}, [(D("2026-09-27"), "idD")], {"DJVN": bad})
        check("last_run DJVN=%r -> giu het" % (bad,), got == [])

    # ban moi hon dang tai do (.part), manifest da tro ban moi (complete False) -> giu het ke ca .part
    got, lines = case("partmoi", [T("2026-09-26"), T("2026-09-27")],
                      {"TMS": (T("2026-09-28"), "idN", False)}, [(T("2026-09-27"), "idM")], {"TMS": "nap_xong"},
                      parts=[T("2026-09-28") + ".part"])
    check(".part ban moi, manifest chua nap -> khong xoa gi", got == [])
    # .part dat tay, manifest van la ban da nap -> xoa ban cu hon, giu ban da nap, khong dung .part
    got, _ = case("partlech", [T("2026-09-26"), T("2026-09-27")],
                  {"TMS": (T("2026-09-27"), "idM", True)}, [(T("2026-09-27"), "idM")], {"TMS": "nap_xong"},
                  parts=[T("2026-09-28") + ".part", T("2026-09-25") + ".part"])
    check(".part khong bao gio vao danh sach xoa", got == [T("2026-09-26")])

    # ban da nap khong con tren dia (xoa tay) -> van xoa ban cu hon (DB da co), khong loi
    got, _ = case("mat", [T("2026-09-25"), T("2026-09-26")],
                  {"TMS": (T("2026-09-27"), "idM", True)}, [(T("2026-09-27"), "idM")], {"TMS": "nap_xong"})
    check("ban da nap mat khoi dia -> xoa ban cu hon", got == [T("2026-09-25"), T("2026-09-26")])

    # manifest TMS tro file DJVN (sua tay) -> giu het
    got, _ = case("chéo", [T("2026-09-26"), D("2026-09-26")],
                  {"TMS": (D("2026-09-27"), "idX", True)}, [(D("2026-09-27"), "idX")], {"TMS": "nap_xong"})
    check("TMS tro ten DJVN -> khong xoa gi", got == [])

    # id rong / None ca hai phia -> khong coi la da nap
    got, _ = case("idrong", [T("2026-09-26"), T("2026-09-27")],
                  {"TMS": (T("2026-09-27"), "", True)}, [(T("2026-09-27"), "")], {"TMS": "nap_xong"})
    check("id rong -> khong xoa", got == [])
    got, _ = case("idnone", [T("2026-09-26"), T("2026-09-27")],
                  {"TMS": (T("2026-09-27"), None, True)}, [(T("2026-09-27"), None)], {"TMS": "nap_xong"})
    check("id None -> khong xoa", got == [])

    # ban da nap tren dia la symlink / thu muc -> khong dong toi (khong xoa, khong crash)
    d = os.path.join(t, "sym")
    os.makedirs(d)
    target = os.path.join(t, "ngoai_dest.sql")
    with open(target, "w") as fh:
        fh.write("NGOAI")
    os.symlink(target, os.path.join(d, T("2026-09-26")))
    os.makedirs(os.path.join(d, T("2026-09-25")))
    with open(os.path.join(d, T("2026-09-27")), "w") as fh:
        fh.write("x")
    with open(os.path.join(d, "drive_manifest.json"), "w") as fh:
        json.dump({"files": {"TMS": {"name": T("2026-09-27"), "id": "i", "complete": True}}}, fh)
    with open(os.path.join(d, "load_manifest.json"), "w") as fh:
        json.dump({"dbs": {"a": {"status": "ok", "file": T("2026-09-27"), "id": "i"}},
                   "last_run": {"sources": {"TMS": "nap_xong"}}}, fh)
    rc = dd.run(d, logs, today=dt.date(2026, 9, 28), out=lambda s: None)
    check("symlink/thu muc cu hon khong bi xoa", os.path.islink(os.path.join(d, T("2026-09-26")))
          and os.path.isdir(os.path.join(d, T("2026-09-25"))) and open(target).read() == "NGOAI")
    check("ban da nap con sau run", os.path.isfile(os.path.join(d, T("2026-09-27"))))

    # --thu khong xoa, va bao dung so file cu hon
    d = os.path.join(t, "thu")
    os.makedirs(d)
    for x in (T("2026-09-25"), T("2026-09-26"), T("2026-09-27")):
        with open(os.path.join(d, x), "w") as fh:
            fh.write("x")
    with open(os.path.join(d, "drive_manifest.json"), "w") as fh:
        json.dump({"files": {"TMS": {"name": T("2026-09-27"), "id": "i", "complete": True}}}, fh)
    with open(os.path.join(d, "load_manifest.json"), "w") as fh:
        json.dump({"dbs": {"a": {"status": "ok", "file": T("2026-09-27"), "id": "i"}},
                   "last_run": {"sources": {"TMS": "nap_xong"}}}, fh)
    lines = []
    dd.run(d, logs, today=dt.date(2026, 9, 28), dry=True, out=lines.append)
    check("--thu khong xoa", len(backups(d)) == 3)
    check("log bao xoa 2 file cu hon", any("xoa 2 file backup cu hon" in x for x in lines))
    lines = []
    dd.run(d, logs, today=dt.date(2026, 9, 28), out=lines.append)
    check("run that xoa 2, giu ban da nap", backups(d) == [T("2026-09-27")])
    lines = []
    dd.run(d, logs, today=dt.date(2026, 9, 28), out=lines.append)
    check("chay lai lan 2 idempotent, van giu ban da nap", backups(d) == [T("2026-09-27")]
          and any("xoa 0 file backup cu hon" in x for x in lines))

    # ---------------------------------------------------------------- 3. drive_fetch co_san / tai lai khi file lech
    def df_case(name, mutate, entry_patch=None):
        d = os.path.join(t, "df_" + name)
        drive(("1TDF00000000000000000000000" + name[:2], "2026-09-27", "2210"),
              ("1DDF00000000000000000000000" + name[:2], "2026-09-27", "2230"))
        fetch(d)
        tid = S["latest"]["TMS"][0]
        p = os.path.join(d, T("2026-09-27"))
        load(d, ["TMS", "DJVN"])
        mutate(p)
        if entry_patch:
            m = df.read_manifest(d)
            m["files"]["TMS"].update(entry_patch)
            df.write_manifest(d, m)
        S["hits"].clear()
        kq = fetch(d)
        return kq, p, tid

    def cut(p):
        with open(p, "r+b") as fh:
            fh.truncate(100)

    kq, p, tid = df_case("cat", cut)
    check("file bi cat -> tai lai (khong co_san)", kq["TMS"][0] == "tai_xong" and S["hits"].get(tid) == 1)
    check("file bi cat -> noi dung dung sau tai lai", open(p, "rb").read() == S["data"][tid])

    def grow(p):
        with open(p, "ab") as fh:
            fh.write(b"RAC")

    kq, p, tid = df_case("noi", grow)
    check("file bi noi them -> tai lai", kq["TMS"][0] == "tai_xong" and open(p, "rb").read() == S["data"][tid])

    kq, p, tid = df_case("id", lambda p: None, {"id": "1KhacIdCuTrongManifest0000000"})
    check("manifest id khac Drive (file cung ten con) -> tai lai", kq["TMS"][0] == "tai_xong"
          and S["hits"].get(tid) == 1 and open(p, "rb").read() == S["data"][tid])

    kq, p, tid = df_case("sz", lambda p: None, {"size": True})
    check("manifest size=true -> khong tin, tai lai", kq["TMS"][0] == "tai_xong" and open(p, "rb").read() == S["data"][tid])

    kq, p, tid = df_case("ok", lambda p: None)
    check("file nguyen ven khop manifest -> co_san, 0 lan tai", kq["TMS"][0] == "co_san" and S["hits"] == {})

    kq, p, tid = df_case("xo", os.remove)
    check("file da nap bi xoa tay -> da_nap, khong tai", kq["TMS"][0] == "da_nap" and S["hits"] == {})

    kq, p, tid = df_case("in", lambda p: None, {"complete": False})
    check("manifest chua complete + file du -> tai tiep, noi dung dung", kq["TMS"][0] == "tai_xong"
          and open(p, "rb").read() == S["data"][tid])

    # file con, sai kich thuoc, Drive quota -> file cu (ban da nap) KHONG bi mat
    def cut_and_quota(p):
        cut(p)
        S["quota"].add(S["latest"]["TMS"][0])

    kq, p, tid = df_case("qt", cut_and_quota)
    S["quota"].clear()
    check("file lech + quota -> loi quota, file tren dia khong bi xoa", kq["TMS"][0] == df.ST_QUOTA and os.path.exists(p))
finally:
    shutil.rmtree(t)

print("KET QUA: %s (%d/%d)" % ("DAT" if fails == 0 else "HONG", n - fails, n))
sys.exit(1 if fails else 0)
