# -*- coding: utf-8 -*-
"""B05 — Don dia cua job dem: xoa file backup cu hon ban da nap OK va log job cu. Buoc CUOI cua job_dem (B30c), chay SAU
load_raw + build_core + build_sun_core (va --check cua chung) da DAT dem do — job hong o cac buoc do thi khong toi day;
chup_api / check_api / load_eq hong thi van toi (job_dem.BUOC_KHO).
CHI chay qua job_dem: chay tay KHONG kiem build_core / build_sun_core / --check da DAT, chi kiem manifest nap.

  python -m app.dw.don_dep --dest <thu muc backup> --log-dir <_data/job_dem>
  python -m app.dw.don_dep ... --thu        # chi liet ke se xoa gi, khong xoa

Chu san pham quyet 27/09 (thay luat 26/09 "xoa ngay ban vua nap"): GIU ban moi nhat da nap OK khoang 1 dem de dieu
tra loi ma khong phai tai lai tu Drive (su co quota Drive 26-27/09 do tai lai nhieu lan). DB raw van giu DW_KEEP=2
ban; file cu hon da xoa can lai thi `python -m app.dw.drive_fetch --tai-lai`. Chi dung toi dung cac loai file duoi,
moi thu khac (ten la, thu muc, symlink, .part, manifest, .jsonl, bao-cao.md) KHONG BAO GIO bi dong toi:
  * Backup trong --dest, ten fullmatch `<TMS|DJVN>_backup_<YYYY-MM-DD>_<HHMM>.sql` (ngay/gio co that). Moi nha may:
    chi khi ban moi nhat cua drive_manifest.json da nap OK (load_manifest.json: DB co cung ten file + cung id Drive,
    status ok) VA lan
    load_raw gan nhat (load_manifest last_run) bao nha may do `nap_xong` / `da_co` VA lan load_eq gan nhat
    (eq_manifest.json last_run, B30c) KHONG bao trang thai khac `nap_xong` / `da_co` / `cho_file` (vd `loi`)
    -> xoa moi ban CU HON ban do;
    ban do GIU (dem N giu file dem N; dem N+1 nap OK thi xoa file dem N). File MOI HON ban da nap (dat tay / chua
    nap) -> giu. Nha may chua nap OK -> khong xoa gi cua nha may do. Dia: toi da ~2 ban/nha may luc dang tai dem sau.
  * Log job trong --log-dir, ten fullmatch `<YYYY-MM-DD>.log` / `<YYYY-MM-DD>.jsonl` (file thuong), ngay cu hon
    GIU_LOG_DEM dem so voi hom nay (chu san pham duyet xoa log job > 30 dem; bao-cao.md chi doc 7 dem gan nhat).
  * Thu muc tam chup hong cua chup_api `<snap>/<TMS|DJVN>/.<YYYY-MM-DD>.<8 ky tu mkdtemp>.tmp` (--snap, mac dinh
    cung cho chup_api ghi), ngay cu hon GIU_TMP_NGAY ngay. Chi khi thu muc that (khong symlink) va BEN TRONG chi co
    file thuong ten `<20 hex>.json.gz` (dung thu chup_api ghi) — co gi khac -> giu nguyen ca thu muc + CANH BAO.
    Xoa tung file roi rmdir, khong rmtree.
"Hom nay" = ngay VN (gio_vn), khong phai ngay cua may (113 chay UTC). Moi file / thu muc xoa ghi mot dong (ten +
dung luong); dong cuoi `KET QUA: ...`. Ma thoat 0 = xong (ke ca khong co gi de xoa), 1 = co thu khong xoa duoc.

Doc lap voi app.settings (giong load_raw).
"""
import argparse
import datetime as dt
import os
import re
import sys

from app.dw import check_api as ca
from app.dw import drive_fetch
from app.dw import gio_vn
from app.dw import load_eq as le
from app.dw import load_raw as lr

GIU_LOG_DEM = 30
# Trang thai load_raw last_run.sources coi la "nap OK dem nay" (cu_bo_qua: ban moi nhat KHONG duoc nap)
NAP_OK = ("nap_xong", "da_co")
# [0-9] chu khong \d (chu so Unicode), fullmatch: ten phu (".sql.bak", "x_TMS_backup_...") khong bao gio khop
BACKUP_NAME_RX = re.compile(r"(TMS|DJVN)_backup_([0-9]{4}-[0-9]{2}-[0-9]{2})_([0-9]{4})\.sql")
LOG_NAME_RX = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2})\.log")
JSONL_NAME_RX = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2})\.jsonl")
# Thu muc tam chup hong: tempfile.mkdtemp(prefix=".<ngay>.", suffix=".tmp") -> 8 ky tu [a-z0-9_] o giua
GIU_TMP_NGAY = 7
TMP_DIR_RX = re.compile(r"\.([0-9]{4}-[0-9]{2}-[0-9]{2})\.[a-z0-9_]{8}\.tmp")
# Ten file chup_api ghi (rec_key: sha1 cat 20 hex + .json.gz)
SNAP_FILE_RX = re.compile(r"[0-9a-f]{20}\.json\.gz")


def _backup(name: str):
    """(nha may, (ngay, gio)) neu `name` la file backup hop le, nguoc lai None."""
    m = BACKUP_NAME_RX.fullmatch(name)
    if not m:
        return None
    try:
        dt.datetime.strptime(m.group(2) + m.group(3), "%Y-%m-%d%H%M")
    except ValueError:
        return None
    return m.group(1), (m.group(2), m.group(3))


def _plain_file(path: str) -> bool:
    return os.path.isfile(path) and not os.path.islink(path)


def pick_backups(dest: str, out=print) -> list:
    """Duong dan backup can xoa: moi nha may da nap OK ban moi nhat -> moi ban CU HON ban do (ten hop le, file
    thuong); ban vua nap giu lai toi dem sau (chu san pham 27/09)."""
    dest = os.path.abspath(dest)
    if not os.path.isdir(dest):
        # --dest go sai / o dia chua gan: khong co gi de xoa, nhung van phai de don_dep xoay log / thu muc tam
        # (truoc day listdir nem FileNotFoundError -> traceback, buoc cuoi job dem hong)
        out("CANH BAO: thu muc backup %s khong ton tai — khong xoa backup nao" % dest)
        return []
    lm = lr.read_load_manifest(dest)
    drive = drive_fetch.read_manifest(dest)
    # {ten file: [(db, id Drive)]}: cung ten co the da nap tu ban Drive khac (Drive thay noi dung giu nguyen ten)
    loaded = {}
    for db, r in lm["dbs"].items():
        if r.get("status") == "ok" and isinstance(r.get("file"), str) and r.get("file"):
            loaded.setdefault(r["file"], []).append((db, r.get("id")))
    last = lm.get("last_run") if isinstance(lm.get("last_run"), dict) else {}
    srcs = last.get("sources") if isinstance(last.get("sources"), dict) else {}
    by_fac = {}
    for name in sorted(os.listdir(dest)):
        b = _backup(name)
        if b and _plain_file(os.path.join(dest, name)):
            by_fac.setdefault(b[0], []).append((b[1], name))
    drop = []
    for fac, items in sorted(by_fac.items()):
        newest = (drive["files"].get(fac) or {}).get("name")
        if newest is not None and not isinstance(newest, str):
            # Manifest sua tay / sai hinh: khong biet ban nao la moi nhat -> khong duoc doan, giu het
            out("CANH BAO: %s: BO QUA — drive_manifest files.%s.name khong phai chuoi (%s), giu moi backup"
                % (fac, fac, type(newest).__name__))
            continue
        if not newest or newest not in loaded:
            out("%s: BO QUA — ban moi nhat %s chua nap OK, giu moi backup" % (fac, newest or "(khong co trong "
                                                                                    "drive_manifest)"))
            continue
        # "Da nap OK" = cung ten + cung id Drive nhu drive_fetch._loaded_db / load_raw same_file: ten trung ma id
        # khac la noi dung moi chua nap -> file tren dia la ban duy nhat nap duoc
        fid = (drive["files"].get(fac) or {}).get("id")
        db = next((b for b, i in loaded[newest] if isinstance(fid, str) and fid and i == fid), None)
        if db is None:
            out("%s: BO QUA — ban moi nhat %s id Drive khac ban da nap, giu moi backup" % (fac, newest))
            continue
        key = _backup(newest)
        if not key or key[0] != fac:
            # Ten khong dung mau / tro nha may khac: khong co moc de so "cu hon" -> giu het
            out("%s: BO QUA — ten ban moi nhat %r khong dung mau, giu moi backup" % (fac, newest))
            continue
        if srcs.get(fac) not in NAP_OK:
            # load_manifest co the con ban ghi ok cu; chi tin lan nap gan nhat cua dung nha may nay
            out("%s: BO QUA — lan load_raw gan nhat bao %s = %r (can %s), giu moi backup"
                % (fac, fac, srcs.get(fac), "/".join(NAP_OK)))
            continue
        eq = le.last_state(dest, fac)
        if eq is not None and eq not in le.OK_STATES:
            # B30c: nap du lieu may (load_eq) hong -> giu file de dieu tra ma khong tai lai tu Drive. None = load_eq
            # chua chay cho nha may nay (chua co eq_manifest / chay tay) -> khong co gi hong de giu; trong job, load_eq
            # luon chay truoc don_dep nen luon co trang thai
            out("%s: BO QUA — lan load_eq gan nhat bao %s = %r (can %s), giu moi backup"
                % (fac, fac, eq, "/".join(le.OK_STATES)))
            continue
        for k, name in sorted(items):
            if k > key[1]:
                out("%s: giu %s — moi hon ban da nap %s" % (fac, name, newest))
                continue
            if k == key[1]:
                # Giu ban vua nap ~1 dem (chu san pham 27/09): dieu tra loi khong phai tai lai tu Drive (quota);
                # dem sau nap OK ban moi hon thi ban nay thanh "cu hon" va bi xoa
                out("%s: giu %s — ban moi nhat da nap, xoa khi dem sau nap OK ban moi hon" % (fac, name))
                continue
            drop.append(os.path.join(dest, name))
        out("%s: %s da nap OK vao %s — xoa %d file backup cu hon" % (fac, newest, db,
                                                                     sum(1 for k, _ in items if k < key[1])))
    return drop


def _day(s: str):
    try:
        return dt.datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        return None  # ngay ao (2026-02-30): khong phai ten job dat -> khong dong toi


def _pick_dated(log_dir: str, today: dt.date, keep_nights: int, rx) -> list:
    if not os.path.isdir(log_dir):
        return []
    limit = today - dt.timedelta(days=max(1, int(keep_nights)))
    drop = []
    for name in sorted(os.listdir(log_dir)):
        m = rx.fullmatch(name)
        if not m or not _plain_file(os.path.join(log_dir, name)):
            continue
        day = _day(m.group(1))
        if day is not None and day < limit:
            drop.append(os.path.join(log_dir, name))
    return drop


def pick_logs(log_dir: str, today: dt.date, keep_nights: int = GIU_LOG_DEM) -> list:
    """Log job `<ngay>.log` cu hon `keep_nights` dem."""
    return _pick_dated(log_dir, today, keep_nights, LOG_NAME_RX)


def pick_jsonl(log_dir: str, today: dt.date, keep_nights: int = GIU_LOG_DEM) -> list:
    """Nhat ky tung buoc `<ngay>.jsonl` cu hon `keep_nights` dem (cung moc voi .log)."""
    return _pick_dated(log_dir, today, keep_nights, JSONL_NAME_RX)


def pick_snap_tmps(snap: str, today: dt.date, keep_days: int = GIU_TMP_NGAY, out=print) -> list:
    """[(thu muc tam, [file ben trong])] cua chup_api hong cu hon `keep_days` ngay. Chi thu muc nha may TMS/DJVN
    (khong symlink) va thu muc tam that; ben trong co bat cu gi khac file `<20 hex>.json.gz` -> khong phai (chi) thu
    chup_api ghi -> giu ca thu muc, CANH BAO.
    Goc `snap` thi DI THEO symlink (os.path.isdir / listdir): $DW_API_SNAPSHOTS tro sang dia khac van xoay vong
    duoc; chi thu muc nha may, thu muc tam va file ben trong la symlink moi bi bo qua."""
    if not snap or not os.path.isdir(snap):
        return []
    limit = today - dt.timedelta(days=max(1, int(keep_days)))
    drop = []
    for folder in sorted(ca.FOLDERS):
        parent = os.path.join(snap, folder)
        if os.path.islink(parent) or not os.path.isdir(parent):
            continue
        for name in sorted(os.listdir(parent)):
            m = TMP_DIR_RX.fullmatch(name)
            if not m:
                continue
            d = os.path.join(parent, name)
            day = _day(m.group(1))
            if day is None or day >= limit or os.path.islink(d) or not os.path.isdir(d):
                continue
            files, odd = [], []
            for x in sorted(os.listdir(d)):
                p = os.path.join(d, x)
                (files if SNAP_FILE_RX.fullmatch(x) and _plain_file(p) else odd).append(p)
            if odd:
                out("CANH BAO: giu %s — co %d muc khong phai file chup (vd %s)"
                    % (d, len(odd), os.path.basename(odd[0])))
                continue
            drop.append((d, files))
    return drop


def run(dest: str, log_dir: str, today=None, keep_nights: int = GIU_LOG_DEM, dry: bool = False, out=print,
        snap=None, keep_tmp_days: int = GIU_TMP_NGAY) -> int:
    """`snap` None = khong xoay vong thu muc tam chup (main() luon truyen, mac dinh cung cho chup_api ghi)."""
    # Ngay VN: chay tay luc 00:00-07:00 VN (may UTC con hom qua) thi date.today() lui mot ngay -> giu thua mot dem
    today = today or gio_vn.hom_nay()
    targets = pick_backups(dest, out) + pick_logs(log_dir, today, keep_nights) + pick_jsonl(log_dir, today,
                                                                                            keep_nights)
    n, size, errs = 0, 0, []
    for p in targets:
        try:
            sz = os.path.getsize(p)
        except OSError:
            sz = 0
        if dry:
            out("SE XOA %s (%.2f GB)" % (p, sz / 1e9))
            continue
        try:
            os.remove(p)
        except OSError as e:
            errs.append("%s: %s" % (p, e))
            out("KHONG XOA DUOC %s: %s" % (p, e))
            continue
        n, size = n + 1, size + sz
        out("DA XOA %s (%d byte, %.2f GB)" % (p, sz, sz / 1e9))
    tmps = pick_snap_tmps(snap, today, keep_tmp_days, out) if snap else []
    nd = 0
    for d, files in tmps:
        sz = 0
        for p in files:
            try:
                sz += os.path.getsize(p)
            except OSError:
                pass
        if dry:
            out("SE XOA thu muc tam %s (%d file, %.2f GB)" % (d, len(files), sz / 1e9))
            continue
        freed, bad = 0, None
        for p in files:
            try:
                one = os.path.getsize(p)
                os.remove(p)
            except OSError as e:
                bad = "%s: %s" % (p, e)
                break
            freed += one
        if bad is None:
            try:
                # rmdir chi xoa thu muc RONG: co gi moi lot vao giua chung thi loi, khong xoa lan
                os.rmdir(d)
            except OSError as e:
                bad = "%s: %s" % (d, e)
        size += freed
        if bad:
            errs.append(bad)
            out("KHONG XOA DUOC %s" % bad)
            continue
        nd += 1
        out("DA XOA thu muc tam %s (%d file, %d byte, %.2f GB)" % (d, len(files), freed, freed / 1e9))
    if dry:
        out("KET QUA: THU — se xoa %d file, %d thu muc tam" % (len(targets), len(tmps)))
        return 0
    out("KET QUA: %s xoa %d file, %d thu muc tam, %.2f GB%s" % ("DU" if not errs else "CO LOI", n, nd, size / 1e9,
                                                                 (" — loi: " + "; ".join(errs)) if errs else ""))
    return 0 if not errs else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Xoa file backup cu hon ban da nap OK, log/jsonl job cu (> %d dem), thu muc tam chup "
                                             "hong (> %d ngay)" % (GIU_LOG_DEM, GIU_TMP_NGAY))
    ap.add_argument("--dest", default=None, help="thu muc backup (mac dinh giong drive_fetch)")
    ap.add_argument("--log-dir", required=True, help="thu muc log job dem")
    ap.add_argument("--hom-nay", default=None, help="YYYY-MM-DD (mac dinh hom nay gio VN) — de tinh log cu")
    ap.add_argument("--snap", default=None, help="thu muc snapshot (mac dinh $%s hoac tests/eval/snapshots, nhu "
                                                 "chup_api)" % ca.SNAP_ENV)
    ap.add_argument("--thu", action="store_true", help="chi liet ke, khong xoa")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    today = dt.datetime.strptime(a.hom_nay, "%Y-%m-%d").date() if a.hom_nay else None
    return run(a.dest or drive_fetch.default_dest(), a.log_dir, today, dry=a.thu, out=lambda s: print(s, flush=True),
               snap=a.snap or ca.snap_root())


if __name__ == "__main__":
    sys.exit(main())
