# -*- coding: utf-8 -*-
"""Kiem thu job tai backup tu Drive (G9.1): parse HTML, chon file moi nhat, tai co Range, manifest.

Chay:  python tests/test_drive_fetch.py      (tu thu muc Backend). Khong goi Drive / LLM / MES —
toan bo HTTP qua httpx.MockTransport.
"""
import io
import os
import re
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx  # noqa: E402

from app.dw import drive_fetch as df  # noqa: E402

fails = 0


def check(name, cond):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name)


# --------------------------------------------------------------------------- Drive gia
ROOT = df.ROOT_ID_DEFAULT
DJVN_DIR = "1DjvnFolderIdXXXXXXXXXXXXXXXX"
TMS_OLD = "1TmsOld000000000000000000000"
TMS_NEW = "1TmsNew000000000000000000000"
TMS_MID = "1TmsMid000000000000000000000"
TMS_NEWER = "1TmsNewer00000000000000000000"
DJ_OLD = "1DjOld0000000000000000000000"
DJ_NEW = "1DjNew0000000000000000000000"

# ~200 KB moi file, noi dung khac nhau de bat nham file
FILES = {
    TMS_OLD: (b"TMSOLD" + bytes(range(256))) * 780,
    TMS_MID: (b"TMSMID" + bytes(range(256))) * 780,
    TMS_NEW: (b"TMSNEW" + bytes(range(256))) * 790,
    TMS_NEWER: (b"TMSNEWER" + bytes(range(256))) * 770,
    DJ_OLD: (b"DJOLD" + bytes(range(256))) * 780,
    DJ_NEW: (b"DJNEW" + bytes(range(256))) * 800,
}


def _row(fid, label):
    return '<div class="x" data-id="%s" tabindex="0" data-tooltip="%s" role="row"><span>%s</span></div>' % (fid, label, label)


def root_html():
    # Thu tu co y lon xon: file moi nhat khong dung dau, thu muc chen giua, lap lai 1 muc
    rows = [
        _row(TMS_MID, "backup_2026-09-17_0200.sql SQL"),
    ] + ([] if STATE.get("hide_djvn") else [_row(DJVN_DIR, "Djvn Shared folder")]) + [
        _row(TMS_NEW, "backup_2026-09-18_0200.sql SQL"),
        _row(TMS_OLD, "backup_2026-09-16_0200.sql SQL"),
        _row(TMS_NEW, "backup_2026-09-18_0200.sql SQL"),
    ] + [_row(fid, label) for fid, label in STATE["root_extra"]]
    return "<html><body>" + "\n".join(rows) + "</body></html>"


def djvn_html():
    return "<html><body>%s%s</body></html>" % (
        _row(DJ_NEW, "backup_2026-09-18_0300.sql SQL"), _row(DJ_OLD, "backup_2026-09-17_0300.sql SQL"))


STATE = {"root_extra": [], "fail": None, "log": [], "hide_djvn": False}


def handler(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    STATE["log"].append(request)
    if url.startswith("https://drive.google.com/drive/folders/"):
        fid = url.rsplit("/", 1)[1]
        if fid == ROOT:
            return httpx.Response(200, text=root_html(), headers={"Content-Type": "text/html"})
        if fid == DJVN_DIR:
            return httpx.Response(200, text=djvn_html(), headers={"Content-Type": "text/html"})
        # id la: Drive van tra 200 nhung trang khong co muc nao (markup doi / het chia se)
        return httpx.Response(200, text="<html><body>no items</body></html>", headers={"Content-Type": "text/html"})
    if url.startswith("https://drive.usercontent.google.com/download"):
        if STATE["fail"] == "500":
            return httpx.Response(500, text="oops")
        if STATE["fail"] == "html":
            return httpx.Response(200, text="<html>virus scan</html>", headers={"Content-Type": "text/html"})
        if STATE["fail"] == "empty":
            # Drive tra 200 nhung than rong (Content-Length: 0)
            return httpx.Response(200, content=b"", headers={"Content-Type": "application/octet-stream", "Content-Length": "0"})
        if STATE["fail"] == "always_416":
            # server hong: moi request deu 416, ke ca khi khong gui Range
            return httpx.Response(416, headers={"Content-Range": "bytes */1"})
        fid = request.url.params.get("id")
        data = FILES[fid]
        rng = request.headers.get("Range")
        if STATE["fail"] == "ignore_range":
            # server bo qua Range, tra ca file voi 200
            return httpx.Response(200, content=data, headers={"Content-Type": "application/octet-stream"})
        if rng:
            start = int(rng.split("=")[1].split("-")[0])
            if STATE["fail"] == "bad_range":
                # 206 nhung Content-Range bat dau tu 0 (khong khop offset da xin) va gui ca file
                return httpx.Response(206, content=data, headers={
                    "Content-Type": "application/octet-stream",
                    "Content-Range": "bytes 0-%d/%d" % (len(data) - 1, len(data))})
            if start >= len(data):
                return httpx.Response(416, headers={"Content-Range": "bytes */%d" % len(data)})
            return httpx.Response(206, content=data[start:], headers={
                "Content-Type": "application/octet-stream",
                "Content-Range": "bytes %d-%d/%d" % (start, len(data) - 1, len(data))})
        return httpx.Response(200, content=data, headers={"Content-Type": "application/octet-stream"})
    return httpx.Response(404)


client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)


def downloads():
    return [r for r in STATE["log"] if "usercontent" in str(r.url)]


def reset_log():
    STATE["log"] = []


def read(path):
    with open(path, "rb") as f:
        return f.read()


# --------------------------------------------------------------------------- 1. parse
entries = df.parse_folder_html(root_html())
check("parse so muc (bo trung)", len(entries) == 4)
check("parse id/ten/loai", (DJVN_DIR, "Djvn", "Shared folder") in entries)
check("parse file sql", (TMS_NEW, "backup_2026-09-18_0200.sql", "SQL") in entries)
check("tim thu muc con", df.find_folder(entries, "Djvn") == DJVN_DIR)
check("parse rong", df.parse_folder_html("<html></html>") == [])

# --------------------------------------------------------------------------- 2. chon moi nhat
check("moi nhat theo ten", df.pick_latest(entries) == (TMS_NEW, "backup_2026-09-18_0200.sql"))
check("gio trong ten quyet dinh", df.pick_latest([
    ("1a" + "0" * 26, "backup_2026-09-18_0900.sql", "SQL"),
    ("1b" + "0" * 26, "backup_2026-09-18_2300.sql", "SQL"),
])[1] == "backup_2026-09-18_2300.sql")
check("bo qua thu muc + file la", df.pick_latest([(DJVN_DIR, "Djvn", "Shared folder"), ("1c" + "0" * 26, "notes.txt", "Text")]) is None)

# --------------------------------------------------------------------------- 3. tai 2 file
tmp = tempfile.mkdtemp(prefix="sun_drive_")
try:
    reset_log()
    ok = df.run(tmp, client=client)
    tms_path = os.path.join(tmp, "TMS_backup_2026-09-18_0200.sql")
    dj_path = os.path.join(tmp, "DJVN_backup_2026-09-18_0300.sql")
    check("run ok", ok is True)
    check("tai 2 file, 2 request download", len(downloads()) == 2)
    check("TMS bytes khop", os.path.exists(tms_path) and read(tms_path) == FILES[TMS_NEW])
    check("DJVN bytes khop", os.path.exists(dj_path) and read(dj_path) == FILES[DJ_NEW])
    check("khong con .part", not [f for f in os.listdir(tmp) if f.endswith(".part")])
    m = df.read_manifest(tmp)
    e = m["files"].get("TMS", {})
    check("manifest du truong", all(k in e for k in ("name", "id", "size", "fetched_at", "complete")))
    check("manifest TMS dung", e.get("id") == TMS_NEW and e.get("size") == len(FILES[TMS_NEW]) and e.get("complete") is True)
    check("manifest DJVN dung", m["files"].get("DJVN", {}).get("id") == DJ_NEW and m["files"]["DJVN"]["complete"] is True)
    check("manifest co updated_at", "updated_at" in m)

    # ----------------------------------------------------------------------- 4. chay lai -> khong tai
    reset_log()
    ok = df.run(tmp, client=client)
    check("chay lai ok", ok is True)
    check("chay lai: 0 request download", len(downloads()) == 0)
    check("chay lai: van liet ke", len(STATE["log"]) >= 1)
    check("chay lai: file nguyen", read(tms_path) == FILES[TMS_NEW])

    # ----------------------------------------------------------------------- 5. tai tiep bang Range
    cut = len(FILES[TMS_NEW]) // 3
    with open(tms_path, "r+b") as f:
        f.truncate(cut)
    m = df.read_manifest(tmp)
    m["files"]["TMS"]["complete"] = False
    df.write_manifest(tmp, m)
    reset_log()
    ok = df.run(tmp, client=client)
    dl = downloads()
    check("resume ok", ok is True)
    check("resume: 1 request download (chi TMS)", len(dl) == 1)
    check("resume: co Range dung vi tri", dl and dl[0].headers.get("Range") == "bytes=%d-" % cut)
    check("resume: file du bytes", read(tms_path) == FILES[TMS_NEW])
    check("resume: manifest complete", df.read_manifest(tmp)["files"]["TMS"]["complete"] is True)

    # .part do dang (tien trinh bi giet giua chung) cung tai tiep
    part = tms_path + ".part"
    os.replace(tms_path, part)
    with open(part, "r+b") as f:
        f.truncate(cut * 2)
    m = df.read_manifest(tmp)
    m["files"]["TMS"]["complete"] = False
    df.write_manifest(tmp, m)
    reset_log()
    ok = df.run(tmp, client=client)
    dl = downloads()
    check("resume .part: Range", ok and len(dl) == 1 and dl[0].headers.get("Range") == "bytes=%d-" % (cut * 2))
    check("resume .part: file du", os.path.exists(tms_path) and read(tms_path) == FILES[TMS_NEW])

    # .part da du byte nhung chua doi ten -> server 416 -> coi la du
    os.replace(tms_path, part)
    m = df.read_manifest(tmp)
    m["files"]["TMS"]["complete"] = False
    df.write_manifest(tmp, m)
    reset_log()
    ok = df.run(tmp, client=client)
    check("416 -> du", ok and os.path.exists(tms_path) and read(tms_path) == FILES[TMS_NEW])

    # Rui ro (c): .part thuoc id cu, Drive da co file moi hon -> tai lai tu dau, khong noi tiep
    STATE["root_extra"] = [(TMS_NEWER, "backup_2026-09-19_0200.sql SQL")]
    os.replace(tms_path, part)
    with open(part, "r+b") as f:
        f.truncate(cut)
    m = df.read_manifest(tmp)
    m["files"]["TMS"]["complete"] = False
    df.write_manifest(tmp, m)
    reset_log()
    ok = df.run(tmp, client=client, sources=("TMS",))
    dl = downloads()
    newer_path = os.path.join(tmp, "TMS_backup_2026-09-19_0200.sql")
    check("id doi: tai lai tu dau", ok and len(dl) == 1 and "Range" not in dl[0].headers)
    check("id doi: file moi dung bytes", os.path.exists(newer_path) and read(newer_path) == FILES[TMS_NEWER])
    check("id doi: .part cu bi bo", not os.path.exists(part))

    # ----------------------------------------------------------------------- 6. server hong
    STATE["root_extra"] = [(TMS_NEWER, "backup_2026-09-19_0200.sql SQL"),
                           ("1TmsBad00000000000000000000000", "backup_2026-09-20_0200.sql SQL")]
    for mode in ("500", "html"):
        STATE["fail"] = mode
        reset_log()
        ok = df.run(tmp, client=client, sources=("TMS",))
        e = df.read_manifest(tmp)["files"]["TMS"]
        check("%s: run False" % mode, ok is False)
        check("%s: manifest ghi loi" % mode, e.get("complete") is False and e.get("error") and e.get("name") == "TMS_backup_2026-09-20_0200.sql")
        check("%s: file cu khong bi xoa" % mode, os.path.exists(newer_path) and read(newer_path) == FILES[TMS_NEWER])
        check("%s: DJVN khong bi dung" % mode, read(dj_path) == FILES[DJ_NEW])
    check("main() thoat 1 khi thieu file", df.main(["--dest", tmp, "--source", "TMS"], client=client) == 1)
    STATE["fail"] = None
    STATE["root_extra"] = []

    # Drive doi markup -> 0 muc -> that bai ro rang, khong nem exception
    orig = df.FOLDER_URL
    df.FOLDER_URL = "https://drive.google.com/drive/folders/khong-co-%s"
    check("0 muc -> False", df.run(tmp, client=client) is False)
    df.FOLDER_URL = orig

    # dry-run: khong tai, khong ghi manifest
    tmp2 = tempfile.mkdtemp(prefix="sun_drive_dry_")
    try:
        reset_log()
        check("dry-run ok", df.run(tmp2, client=client, dry_run=True) is True)
        check("dry-run: 0 download", len(downloads()) == 0)
        check("dry-run: khong ghi gi", os.listdir(tmp2) == [])
    finally:
        shutil.rmtree(tmp2, ignore_errors=True)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

os.environ["DW_BACKUP_DIR"] = "/x/y"
check("mac dinh dest tu env", df.default_dest() == "/x/y")
os.environ.pop("DW_BACKUP_DIR", None)
check("mac dinh dest khong env -> trong repo", df.default_dest().replace("\\", "/").endswith(("_data/backups", "/data/backups")))


# =========================================================================== 7. ca co tinh lam hong
# (sun-tester) Moi ca duoi day mo phong mot tinh huong xau ma job cron co the gap ngoai doi.

def _attempt(fn, *a, **kw):
    """Chay fn, tra (ket_qua, None) hoac (None, exception) — de kiem 'khong crash'."""
    try:
        return fn(*a, **kw), None
    except Exception as e:  # noqa: BLE001
        return None, e


# 7a. Ten file la trong thu muc: khong crash, khong bi chon nham
W = lambda i: "1w%d" % i + "0" * 25  # noqa: E731
weird = [
    (W(1), "backup_2026-13-40_9999.sql", "SQL"),          # ngay/gio khong ton tai
    (W(2), "backup_2026-09-18_2210.sql.bak", "BAK"),      # duoi .bak — khong phai backup
    (W(3), "ghi chu backup_2026-09-18_0100.sql", "SQL"),  # ten co khoang trang
    (W(4), "backup_2026-09-18_0200.sql", "SQL"),          # file dung, moi nhat hop le
    (W(5), "", ""),                                       # tooltip rong
    (W(6), "backup_.sql", "SQL"),                         # thieu ngay
    (W(7), "BACKUP_2026-09-18_0300.SQL", "SQL"),          # viet hoa — khong theo mau, bo qua
]
got, err = _attempt(df.pick_latest, weird)
check("7a ten la: pick_latest khong crash", err is None)
check("7a ten la: .bak khong duoc chon", not (got and got[1].endswith(".bak")))
check("7a ten la: ngay khong ton tai (2026-13-40) KHONG duoc chon lam moi nhat", got is not None and got[1] != "backup_2026-13-40_9999.sql")
check("7a ten la: chon dung file hop le moi nhat", got == (W(4), "backup_2026-09-18_0200.sql"))
# parse HTML voi tooltip khong co loai / co khoang trang / co ky tu HTML
html_weird = "<html>%s%s%s</html>" % (
    _row(W(3), "ghi chu backup_2026-09-18_0100.sql SQL"),
    _row(W(4), "backup_2026-09-18_0200.sql"),
    _row(W(8), "b&amp;c.sql SQL"))
pe, err = _attempt(df.parse_folder_html, html_weird)
check("7a parse tooltip la: khong crash", err is None)
check("7a parse: ten co khoang trang giu nguyen", pe and (W(3), "ghi chu backup_2026-09-18_0100.sql", "SQL") in pe)
check("7a parse: tooltip khong co loai -> ten = tooltip", pe and (W(4), "backup_2026-09-18_0200.sql", "") in pe)

# 7b. Ranh gioi nam 31/12 -> 01/01 va cung ngay khac gio
check("7b ranh gioi nam: 2027-01-01_0000 > 2026-12-31_2359", df.pick_latest([
    (W(1), "backup_2026-12-31_2359.sql", "SQL"),
    (W(2), "backup_2027-01-01_0000.sql", "SQL"),
    (W(3), "backup_2026-12-31_0200.sql", "SQL"),
])[1] == "backup_2027-01-01_0000.sql")
check("7b cung ngay: gio lon hon thang (0930 vs 2359)", df.pick_latest([
    (W(1), "backup_2026-09-18_2359.sql", "SQL"),
    (W(2), "backup_2026-09-18_0930.sql", "SQL"),
])[1] == "backup_2026-09-18_2359.sql")

# 7c. Manifest hong: JSON sai / rong / dung kieu sai -> khong crash, coi nhu chua co, va run van tai duoc
for label, content in (("json sai", "{not json"), ("rong", ""), ("list", "[]"), ("null", "null"),
                       ("files=null", '{"files": null}'), ("entry la chuoi", '{"files": {"TMS": "x", "DJVN": 5}}')):
    t = tempfile.mkdtemp(prefix="sun_drive_mf_")
    try:
        with open(os.path.join(t, df.MANIFEST_NAME), "w", encoding="utf-8") as f:
            f.write(content)
        m, err = _attempt(df.read_manifest, t)
        check("7c manifest %s: read_manifest khong crash" % label, err is None)
        check("7c manifest %s: tra dict co 'files' la dict" % label, isinstance(m, dict) and isinstance(m.get("files"), dict))
        reset_log()
        ok, err = _attempt(df.run, t, client=client)
        check("7c manifest %s: run khong crash (%s)" % (label, err), err is None)
        check("7c manifest %s: run tai du 2 file" % label, ok is True and len(downloads()) == 2)
        m2, err = _attempt(df.read_manifest, t)
        m2 = m2 if isinstance(m2, dict) else {}
        f2 = m2.get("files") if isinstance(m2.get("files"), dict) else {}
        check("7c manifest %s: manifest duoc ghi lai hop le" % label,
              all(isinstance(f2.get(s_), dict) and f2[s_].get("complete") is True for s_ in ("TMS", "DJVN")))
    finally:
        shutil.rmtree(t, ignore_errors=True)

# 7d. Server tra 200 nhung than rong (Content-Length: 0) -> KHONG duoc ghi nhan la file day du
t = tempfile.mkdtemp(prefix="sun_drive_empty_")
try:
    STATE["fail"] = "empty"
    reset_log()
    ok, err = _attempt(df.run, t, client=client, sources=("TMS",))
    e = df.read_manifest(t)["files"].get("TMS", {})
    check("7d than rong: khong crash", err is None)
    check("7d than rong: run tra False (file 0 byte khong phai backup)", ok is False)
    check("7d than rong: manifest KHONG complete", e.get("complete") is not True)
    check("7d than rong: khong de lai file .sql 0 byte", not os.path.exists(os.path.join(t, "TMS_backup_2026-09-18_0200.sql")))
finally:
    STATE["fail"] = None
    shutil.rmtree(t, ignore_errors=True)

# 7e. 206 nhung Content-Range khong khop offset da xin (server gui lai tu byte 0) -> khong duoc noi tiep mu
t = tempfile.mkdtemp(prefix="sun_drive_badrange_")
try:
    tp = os.path.join(t, "TMS_backup_2026-09-18_0200.sql")
    cut = len(FILES[TMS_NEW]) // 3
    with open(tp + ".part", "wb") as f:
        f.write(FILES[TMS_NEW][:cut])
    # trang thai sau lan tai dau bi dut giua chung: id da biet, size chua biet
    df.write_manifest(t, {"files": {"TMS": {"name": os.path.basename(tp), "id": TMS_NEW, "size": None,
                                             "complete": False, "fetched_at": "", "error": "dut mang"}}})
    STATE["fail"] = "bad_range"
    reset_log()
    ok1, err = _attempt(df.run, t, client=client, sources=("TMS",))
    check("7e Content-Range lech: khong crash", err is None)
    check("7e Content-Range lech: khong ghi nhan complete", df.read_manifest(t)["files"]["TMS"].get("complete") is not True)
    part_sz = os.path.getsize(tp + ".part") if os.path.exists(tp + ".part") else 0
    check("7e Content-Range lech: .part khong phinh qua kich thuoc that (%d > %d)" % (part_sz, len(FILES[TMS_NEW])), part_sz <= len(FILES[TMS_NEW]))
    # lan chay sau server binh thuong -> phai ra file dung, khong duoc "416 -> coi la du" tren .part rac
    STATE["fail"] = None
    reset_log()
    ok2, err = _attempt(df.run, t, client=client, sources=("TMS",))
    ok3, _ = _attempt(df.run, t, client=client, sources=("TMS",))
    e = df.read_manifest(t)["files"]["TMS"]
    check("7e sau do server binh thuong: run True", ok2 is True or ok3 is True)
    check("7e sau do: file cuoi dung bytes (khong phai .part rac doi ten)", os.path.exists(tp) and read(tp) == FILES[TMS_NEW])
    check("7e sau do: manifest complete + size dung", e.get("complete") is True and e.get("size") == len(FILES[TMS_NEW]))
finally:
    STATE["fail"] = None
    shutil.rmtree(t, ignore_errors=True)

# 7f. File tren dia LON HON kich thuoc mong doi (Drive thay ban nho hon cung id / dia bi ghi them)
#     -> phai tai lai tu dau, khong ket vong lap 416 moi lan cron chay
t = tempfile.mkdtemp(prefix="sun_drive_bigger_")
try:
    reset_log()
    df.run(t, client=client, sources=("TMS",))
    tp = os.path.join(t, "TMS_backup_2026-09-18_0200.sql")
    with open(tp, "ab") as f:
        f.write(b"RAC" * 100)  # file tren dia dai hon manifest.size
    reset_log()
    ok1, err1 = _attempt(df.run, t, client=client, sources=("TMS",))
    ok2, err2 = _attempt(df.run, t, client=client, sources=("TMS",))
    e = df.read_manifest(t)["files"]["TMS"]
    check("7f file lon hon: khong crash", err1 is None and err2 is None)
    check("7f file lon hon: sau 2 lan chay phai co file dung (khong ket 416)", os.path.exists(tp) and read(tp) == FILES[TMS_NEW])
    check("7f file lon hon: run True sau khi tai lai", ok2 is True)
    check("7f file lon hon: manifest complete, size dung", e.get("complete") is True and e.get("size") == len(FILES[TMS_NEW]))
    check("7f file lon hon: khong con .part", not os.path.exists(tp + ".part"))
finally:
    shutil.rmtree(t, ignore_errors=True)

# 7g + 7i. Thu muc dich chua ton tai, long nhau, co dau tieng Viet + khoang trang (Windows)
base = tempfile.mkdtemp(prefix="sun_drive_vn_")
try:
    dest = os.path.join(base, "thư mục backup", "Sao lưu 2026")
    reset_log()
    ok, err = _attempt(df.run, dest, client=client)
    check("7g dest chua ton tai (long 2 cap): khong crash (%s)" % err, err is None)
    check("7g dest tu tao", os.path.isdir(dest))
    check("7i dest tieng Viet + khoang trang: tai du 2 file", ok is True and
          os.path.exists(os.path.join(dest, "TMS_backup_2026-09-18_0200.sql")) and
          os.path.exists(os.path.join(dest, "DJVN_backup_2026-09-18_0300.sql")))
    check("7i manifest nam trong dest tieng Viet", os.path.exists(os.path.join(dest, df.MANIFEST_NAME)))
    check("7i main() --dest tieng Viet chay lai -> 0 (bo qua file da co)", df.main(["--dest", dest], client=client) == 0)
finally:
    shutil.rmtree(base, ignore_errors=True)

# 7h. --source sai ten -> thoat ma != 0, khong traceback
code = None
try:
    df.main(["--source", "ABC", "--dry-run"], client=client)
except SystemExit as ex:
    code = ex.code
except Exception as ex:  # noqa: BLE001
    code = "crash:%r" % ex
check("7h --source sai: SystemExit ma khac 0 (%r)" % code, isinstance(code, int) and code != 0)

# 7j. Server bo qua Range (tra 200 ca file du co .part) -> file van dung
t = tempfile.mkdtemp(prefix="sun_drive_norange_")
try:
    tp = os.path.join(t, "TMS_backup_2026-09-18_0200.sql")
    with open(tp + ".part", "wb") as f:
        f.write(b"XXXX" * 1000)  # .part rac tu lan truoc
    df.write_manifest(t, {"files": {"TMS": {"name": os.path.basename(tp), "id": TMS_NEW, "size": len(FILES[TMS_NEW]),
                                             "complete": False, "fetched_at": "", "error": None}}})
    STATE["fail"] = "ignore_range"
    reset_log()
    ok, err = _attempt(df.run, t, client=client, sources=("TMS",))
    check("7j server bo qua Range: khong crash", err is None)
    check("7j server bo qua Range: file dung bytes (ghi lai tu dau)", ok is True and os.path.exists(tp) and read(tp) == FILES[TMS_NEW])
finally:
    STATE["fail"] = None
    shutil.rmtree(t, ignore_errors=True)

# 7k. Thu muc goc khong co thu muc con Djvn -> DJVN bao loi ro, TMS van tai
t = tempfile.mkdtemp(prefix="sun_drive_nodjvn_")
try:
    STATE["hide_djvn"] = True
    reset_log()
    ok, err = _attempt(df.run, t, client=client)
    m = df.read_manifest(t)
    check("7k thieu thu muc Djvn: khong crash", err is None)
    check("7k thieu thu muc Djvn: run False", ok is False)
    check("7k thieu thu muc Djvn: TMS van tai du", m["files"].get("TMS", {}).get("complete") is True)
    check("7k thieu thu muc Djvn: khong tao muc DJVN complete", m["files"].get("DJVN", {}).get("complete") is not True)
finally:
    STATE["hide_djvn"] = False
    shutil.rmtree(t, ignore_errors=True)

# 7l. Hop dong: khong import thu vien ngoai requirements, khong import app.settings; manifest du truong
src = open(df.__file__, "r", encoding="utf-8").read()
mods = set()
for line in src.splitlines():
    mm = re.match(r"^(?:import|from)\s+([\w.]+)", line)
    if mm and not line.startswith(("from app.dw import gio_vn",
                                   "from app.planner.factory_registry import LIVE_MAP")):
        mods.add(mm.group(1).split(".")[0])
STDLIB = {"argparse", "datetime", "json", "logging", "os", "re", "sys", "time"}
check("7l import chi stdlib + httpx (%s)" % sorted(mods - STDLIB - {"httpx"}), mods <= STDLIB | {"httpx"})
# B05g: ngoai le la load_raw (trong _loaded_db, lay chu ky CORE_TABLES) — load_raw chi can stdlib + module
# nay, nen drive_fetch van chay duoc voi rieng httpx; moi import app.* khac (app.settings...) van cam.
# B05j: them gio_vn (han chot thu lai quota theo gio VN) — chi import datetime
# MUSE-N9-DRIVE option (b), measured 2026-11-01: factory_registry top-level imports are only
# json/os/typing (app/planner/factory_registry.py:22-26); app and app.planner are namespace packages
# (no __init__.py runs on import); importing drive_fetch + load_raw in an empty tree holding only
# app/dw + app/planner/factory_registry.py loaded no app.settings and no key/network module, and
# LIVE_MAP was the same object in both. Only LIVE_MAP is used here; routing_key_bat_buoc (the one
# function lazily importing app.adapters.errors) is never called by drive_fetch/load_raw.
app_imp = re.findall(r"^\s*((?:from|import)\s+app\b.*)$", src, re.M)
check("7l khong import app.settings / app. (tru gio_vn, load_raw, factory_registry) (%s)" % app_imp,
      [x.strip() for x in app_imp] == ["from app.dw import gio_vn",
                                       "from app.planner.factory_registry import LIVE_MAP  # MUSE-BAI57: nguon duy nhat (khong vong: planner chi stdlib)",
                                       "from app.dw import load_raw as lr"])
# Guard for the option-(b) exemption above: the full dotted app.* module set of drive_fetch must stay
# exactly these two; any other app.* import (app.settings, another app.planner module, ...) fails here.
df_app_mods = {m.group(1) for m in re.finditer(r"^\s*(?:from|import)\s+(app(?:\.[\w]+)*)", src, re.M)}
check("7l guard drive_fetch app modules exact (%s)" % sorted(df_app_mods),
      df_app_mods == {"app.dw", "app.planner.factory_registry"})
gv_src = open(os.path.join(os.path.dirname(df.__file__), "gio_vn.py"), "r", encoding="utf-8").read()
check("7l gio_vn chi import datetime",
      re.findall(r"^\s*((?:from|import)\s+\S+)", gv_src, re.M) == ["import datetime"])
lr_src = open(os.path.join(os.path.dirname(df.__file__), "load_raw.py"), "r", encoding="utf-8").read()
lr_mods = {m.group(1) for m in re.finditer(r"^(?:import|from)\s+([\w.]+)", lr_src, re.M)}
check("7l load_raw chi import stdlib + app.dw.drive_fetch + app.planner.factory_registry (%s)" % sorted(lr_mods),
      {m for m in lr_mods if m.split(".")[0] not in STDLIB | {"hashlib", "secrets", "shlex", "shutil", "subprocess"}}
      == {"app.dw", "app.planner.factory_registry"}
      and re.findall(r"^from app\.dw import (\w+)", lr_src, re.M) == ["drive_fetch"]
      and re.findall(r"^from app\.planner\.factory_registry import (.*)$", lr_src, re.M)
      == ["LIVE_MAP as LIVE  # MUSE-BAI57: alias nguon duy nhat, khong khai lai"])
# Guard: load_raw may not import any other app.* module; the exact dotted set fails on app.settings etc.
lr_app_mods = {m for m in lr_mods if m == "app" or m.startswith("app.")}
check("7l guard load_raw app modules exact (%s)" % sorted(lr_app_mods),
      lr_app_mods == {"app.dw", "app.planner.factory_registry"})
t = tempfile.mkdtemp(prefix="sun_drive_ct_")
try:
    df.run(t, client=client)
    for s in ("TMS", "DJVN"):
        e = df.read_manifest(t)["files"][s]
        check("7l manifest %s du truong name/id/size/fetched_at/complete" % s,
              {"name", "id", "size", "fetched_at", "complete"} <= set(e))
        check("7l manifest %s: kieu du lieu" % s, isinstance(e["name"], str) and isinstance(e["id"], str)
              and isinstance(e["size"], int) and isinstance(e["complete"], bool) and re.match(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$", e["fetched_at"] or ""))
finally:
    shutil.rmtree(t, ignore_errors=True)

# =========================================================================== 8. ca hong cho ban sua vong 2
TP_NAME = "TMS_backup_2026-09-18_0200.sql"

# 8a. Server 416 moi lan (ke ca khong co Range) -> phai dung sau so lan huu han, khong lap vo han
t = tempfile.mkdtemp(prefix="sun_drive_416_")
try:
    with open(os.path.join(t, TP_NAME + ".part"), "wb") as f:
        f.write(b"Z" * 5000)
    df.write_manifest(t, {"files": {"TMS": {"name": TP_NAME, "id": TMS_NEW, "size": 999999,
                                             "complete": False, "fetched_at": "", "error": None}}})
    STATE["fail"] = "always_416"
    reset_log()
    ok, err = _attempt(df.run, t, client=client, sources=("TMS",))
    n = len(downloads())
    e = df.read_manifest(t)["files"]["TMS"]
    check("8a 416 lien tuc: khong crash (%s)" % err, err is None)
    check("8a 416 lien tuc: run False", ok is False)
    check("8a 416 lien tuc: so request huu han (<=3, thuc te %d)" % n, 1 <= n <= 3)
    check("8a 416 lien tuc: manifest ghi error, khong complete", e.get("complete") is False and e.get("error"))
    check("8a 416 lien tuc: khong tao file dich", not os.path.exists(os.path.join(t, TP_NAME)))
finally:
    STATE["fail"] = None
    shutil.rmtree(t, ignore_errors=True)

# 8b. 206 lech offset lan 1 -> lan 2 server binh thuong (200 khong Range) -> du byte, complete
t = tempfile.mkdtemp(prefix="sun_drive_206then200_")
try:
    tp = os.path.join(t, TP_NAME)
    with open(tp + ".part", "wb") as f:
        f.write(FILES[TMS_NEW][:5000])
    df.write_manifest(t, {"files": {"TMS": {"name": TP_NAME, "id": TMS_NEW, "size": len(FILES[TMS_NEW]),
                                             "complete": False, "fetched_at": "", "error": None}}})
    STATE["fail"] = "bad_range"
    ok1, err1 = _attempt(df.run, t, client=client, sources=("TMS",))
    check("8b lan 1 (206 lech): False, khong crash", err1 is None and ok1 is False)
    check("8b lan 1: .part rac bi bo", not os.path.exists(tp + ".part"))
    check("8b lan 1: khong co file dich rac", not os.path.exists(tp))
    STATE["fail"] = None
    reset_log()
    ok2, err2 = _attempt(df.run, t, client=client, sources=("TMS",))
    dl = downloads()
    e = df.read_manifest(t)["files"]["TMS"]
    check("8b lan 2: True", err2 is None and ok2 is True)
    check("8b lan 2: 1 request, KHONG co Range", len(dl) == 1 and "Range" not in dl[0].headers)
    check("8b lan 2: bytes dung", os.path.exists(tp) and read(tp) == FILES[TMS_NEW])
    check("8b lan 2: manifest complete + size dung + error None",
          e.get("complete") is True and e.get("size") == len(FILES[TMS_NEW]) and e.get("error") is None)
finally:
    STATE["fail"] = None
    shutil.rmtree(t, ignore_errors=True)

# 8c. Manifest complete=true nhung thieu id/size (sua tay / ban cu) + file dich rac da co -> KHONG duoc bo qua
for label, ent in (("thieu id+size", {"complete": True}),
                   ("thieu size", {"complete": True, "id": TMS_NEW, "name": TP_NAME}),
                   ("size la chuoi", {"complete": True, "id": TMS_NEW, "name": TP_NAME, "size": "206980"})):
    t = tempfile.mkdtemp(prefix="sun_drive_mfmiss_")
    try:
        tp = os.path.join(t, TP_NAME)
        with open(tp, "wb") as f:
            f.write(b"RAC" * 10)
        df.write_manifest(t, {"files": {"TMS": ent}})
        reset_log()
        ok, err = _attempt(df.run, t, client=client, sources=("TMS",))
        e = df.read_manifest(t)["files"]["TMS"]
        check("8c %s: khong crash (%s)" % (label, err), err is None)
        check("8c %s: co tai (khong bo qua)" % label, len(downloads()) >= 1)
        check("8c %s: file dung bytes" % label, ok is True and read(tp) == FILES[TMS_NEW])
        check("8c %s: manifest du id/size" % label, e.get("id") == TMS_NEW and e.get("size") == len(FILES[TMS_NEW]) and e.get("complete") is True)
    finally:
        shutil.rmtree(t, ignore_errors=True)

# 8d. Manifest entry dung dict nhung truong sai kieu (name so, id so) -> khong crash job
for label, ent in (("name la so", {"id": "1Cu" + "0" * 25, "name": 5, "complete": False}),
                   ("name la list", {"id": "1Cu" + "0" * 25, "name": ["x"], "complete": False}),
                   ("id la so", {"id": 123, "name": TP_NAME, "size": 10, "complete": True})):
    t = tempfile.mkdtemp(prefix="sun_drive_mftype_")
    try:
        df.write_manifest(t, {"files": {"TMS": ent}})
        reset_log()
        ok, err = _attempt(df.run, t, client=client, sources=("TMS",))
        check("8d %s: run khong crash (%r)" % (label, err), err is None)
        check("8d %s: tai du file" % label, ok is True and os.path.exists(os.path.join(t, TP_NAME))
              and read(os.path.join(t, TP_NAME)) == FILES[TMS_NEW])
    finally:
        shutil.rmtree(t, ignore_errors=True)

# 8e. backup_key: ranh gioi hop le/khong hop le cua strptime
check("8e 29/02 nam nhuan hop le", df.backup_key("backup_2028-02-29_0000.sql") == ("2028-02-29", "0000"))
check("8e 29/02 nam thuong bi loai", df.backup_key("backup_2026-02-29_0100.sql") is None)
check("8e 2400 bi loai", df.backup_key("backup_2026-12-31_2400.sql") is None)
check("8e 2359 hop le", df.backup_key("backup_2026-12-31_2359.sql") == ("2026-12-31", "2359"))

# =========================================================================== 9. vong 3
# 9a. size=True (bool) + file dich 1 byte: Python coi 1 == True -> KHONG duoc bo qua nhu da du
t = tempfile.mkdtemp(prefix="sun_drive_bool_")
try:
    tp = os.path.join(t, TP_NAME)
    with open(tp, "wb") as f:
        f.write(b"X")
    df.write_manifest(t, {"files": {"TMS": {"complete": True, "id": TMS_NEW, "name": TP_NAME, "size": True}}})
    reset_log()
    ok, err = _attempt(df.run, t, client=client, sources=("TMS",))
    dl = downloads()
    e = df.read_manifest(t)["files"]["TMS"]
    check("9a size=True: khong crash (%r)" % err, err is None)
    check("9a size=True + file 1 byte: phai tai (khong bo qua), %d request" % len(dl), len(dl) >= 1)
    check("9a size=True: tai tu 0 (khong Range)", dl and "Range" not in dl[0].headers)
    check("9a size=True: file dung bytes", ok is True and read(tp) == FILES[TMS_NEW])
    check("9a size=True: manifest size la int dung", e.get("size") == len(FILES[TMS_NEW]) and not isinstance(e.get("size"), bool))
finally:
    shutil.rmtree(t, ignore_errors=True)

# 9b. name "../victim" (va duong dan tuyet doi) trong manifest id cu -> khong xoa file .part ngoai dest
base = tempfile.mkdtemp(prefix="sun_drive_trav_")
try:
    d = os.path.join(base, "dest")
    os.makedirs(d)
    victim = os.path.join(base, "victim.part")
    victim_abs = os.path.join(base, "abs_victim.part")
    for v in (victim, victim_abs):
        with open(v, "wb") as f:
            f.write(b"KHONG DUOC XOA")
    for nm in ("../victim", os.path.join(base, "abs_victim")):
        df.write_manifest(d, {"files": {"TMS": {"complete": False, "id": "1CuKhac" + "0" * 21, "name": nm}}})
        ok, err = _attempt(df.run, d, client=client, sources=("TMS",))
        check("9b name=%r: khong crash (%r)" % (nm, err), err is None and ok is True)
    check("9b ../victim.part ngoai dest con nguyen", os.path.exists(victim))
    check("9b duong dan tuyet doi ngoai dest con nguyen", os.path.exists(victim_abs))
    check("9b file TMS van tai du", read(os.path.join(d, TP_NAME)) == FILES[TMS_NEW])
finally:
    shutil.rmtree(base, ignore_errors=True)

print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
