# -*- coding: utf-8 -*-
"""G9.1 — Tai file backup SQL (TMS + DJVN) tu thu muc Google Drive cong khai ve dia.

  python -m app.dw.drive_fetch --dest /data/backups            # tai ca hai nguon
  python -m app.dw.drive_fetch --source TMS --dry-run          # chi liet ke, khong tai

Khong dung Drive API (can OAuth) ma doc thang trang HTML cua thu muc "ai co link":
moi muc nhung `data-id` + `data-tooltip="<ten> <loai>"`. Trang chi nhung ~50 muc dau,
nen luon log so muc va ngay moi nhat de nguoi van hanh thay khi Drive doi cach hien thi.

File duoc ghi vao `<ten>.part` roi doi ten khi du byte; chay lai se gui Range de tai tiep.
`drive_manifest.json` trong thu muc dich ghi lai file da tai (ten, id, kich thuoc, thoi diem,
complete) de lan sau bo qua file da co va de job nap DW (B02) biet nen doc file nao.
Ban vua nap OK con tren dia (don_dep giu toi dem sau, chu san pham 27/09) va khop manifest -> `co_san`, khong tai.
File khong con (xoa tay / don_dep luat cu 26/09) ma load_manifest.json co DB tu dung ten + id + chu ky danh sach
bang hien tai va Drive van la ban do -> bo qua, khong tai lai; chu ky lech (doi CORE_TABLES) -> tai lai de load_raw nap lai duoc;
`--tai-lai` ep tai lai (lam tay).

Drive het quota tai (B05j, dem 27/09: "Google Drive - Quota exceeded — Too many users have viewed or downloaded
this file recently", tra trang HTML qua link cong khai) -> DriveQuotaError rieng, ghi `loi: quota` vao manifest.
Loi quota (va CHI loi quota) duoc thu lai trong cung lan chay sau cac lan cho CHO_QUOTA_PHUT (30, 60, 120 phut),
khong bat dau lan cho nao ket thuc sau HAN_CHOT gio VN (05:30) cua ngay VN luc bat dau; `--khong-thu-lai` tat.
Ma thoat: 0 du moi nguon; 6 (EXIT_MOT_PHAN) co nguon du, co nguon hong — job dem nap/dung tiep nguon du;
1 khong nguon nao du. `last_run` trong manifest ghi trang thai + loi tung nguon cua lan chay nay cho job dem doc.

Doc lap voi app.settings: chi can httpx, chay duoc trong container cron rieng.
"""
import argparse
import datetime as dt
import json
import logging
import os
import re
import sys
import time

import httpx

from app.dw import gio_vn
from app.planner.factory_registry import LIVE_MAP  # MUSE-BAI57: nguon duy nhat (khong vong: planner chi stdlib)

log = logging.getLogger("drive_fetch")

# Thu muc goc do MES chia se; thu muc con `Djvn` chua backup DJVN. Cho override qua env
# de doi link ma khong build lai image.
ROOT_ID_DEFAULT = "1--AqcU8kacOIUr3aM1ue_loG4GHaAAUU"
DJVN_FOLDER_NAME = "Djvn"
MANIFEST_NAME = "drive_manifest.json"
# Cua load_raw (LOAD_MANIFEST_NAME): biet ban nao da nap OK de khong tai lai file don_dep da xoa
LOAD_MANIFEST_NAME = "load_manifest.json"

FOLDER_URL = "https://drive.google.com/drive/folders/%s"
# KHONG dung drive.google.com/uc: file lon tra trang "virus scan warning" thay vi file.
DOWNLOAD_URL = "https://drive.usercontent.google.com/download?id=%s&export=download&confirm=t"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0 Safari/537.36"}

ENTRY_RX = re.compile(r'data-id="(1[A-Za-z0-9_-]{20,})"[^>]*?data-tooltip="([^"]+?)"')
# [0-9] chu khong \d: ten file co chu so Unicode khong duoc thanh khoa/ngay backup
BACKUP_RX = re.compile(r"backup_([0-9]{4}-[0-9]{2}-[0-9]{2})_([0-9]{4})\.sql$")

CHUNK = 1 << 20
PROGRESS_EVERY = 64 << 20

# Trang loi quota cua Drive (tieu de "Google Drive - Quota exceeded", than "Too many users have viewed or downloaded
# this file recently"). Chi doc toi QUOTA_PEEK byte dau cua trang HTML de nhan dien.
QUOTA_RX = re.compile(r"quota\s+exceeded|too\s+many\s+users\s+have\s+viewed\s+or\s+downloaded", re.IGNORECASE)
QUOTA_PEEK = 256 << 10
# Cac lan cho truoc khi thu lai loi quota (phut) va han chot gio VN: cron 01:30 VN, sau 05:30 moi tai xong thi
# nap/dung khong kip truoc gio lam viec
CHO_QUOTA_PHUT = (30, 60, 120)
HAN_CHOT = "05:30"
EXIT_OK, EXIT_THIEU, EXIT_MOT_PHAN = 0, 1, 6
# Trang thai tung nguon trong last_run; OK_STATES = nguon co ban dung duoc cho load_raw
OK_STATES = ("tai_xong", "co_san", "da_nap", "dry_run")
ST_LOI, ST_QUOTA = "loi", "quota"


class DriveError(Exception):
    """Loi tu Drive (HTTP xau, tra HTML thay vi file, thieu byte) — run() bat va ghi manifest."""


class DriveQuotaError(DriveError):
    """Drive tu choi tai vi file bi tai qua nhieu (quota). Khac loi HTML chung: tu het sau vai gio -> thu lai co gian
    cach; neu keo dai thi phai tao ban sao file tren Drive (ban sao co quota rieng)."""


def root_id() -> str:
    return os.getenv("DW_DRIVE_ROOT_ID", "").strip() or ROOT_ID_DEFAULT


# ----------------------------------------------------------------------------- liet ke
def parse_folder_html(html: str) -> list:
    """Tach (id, ten, loai) tu HTML trang thu muc. Tooltip co dang "<ten> <loai>", loai co the
    nhieu tu ("Shared folder") nhung ten backup khong co khoang trang nen rpartition la du."""
    out, seen = [], set()
    for m in ENTRY_RX.finditer(html):
        fid, label = m.group(1), m.group(2)
        if fid in seen:
            continue
        seen.add(fid)
        name, _, kind = label.rpartition(" ")
        if not name:
            name, kind = label, ""
        # Thu muc chia se co tooltip "<ten> Shared folder" -> loai 2 tu, tra lai chu "Shared" cho loai
        if kind.lower() == "folder" and name.lower().endswith(" shared"):
            name, kind = name[:-7], "Shared folder"
        out.append((fid, name, kind))
    return out


def list_folder(client: httpx.Client, folder_id: str) -> list:
    r = client.get(FOLDER_URL % folder_id, headers=UA, timeout=60)
    if r.status_code != 200:
        raise DriveError("liet ke thu muc %s: HTTP %d" % (folder_id, r.status_code))
    return parse_folder_html(r.text)


def backup_key(name: str):
    """(ngay, gio) trong ten file de sap xep; None neu khong phai file backup.

    Phai qua strptime: regex chap nhan `2026-13-40_9999` va so chuoi se cho no thang moi file that.
    """
    m = BACKUP_RX.search(name)
    if not m:
        return None
    try:
        dt.datetime.strptime(m.group(1) + m.group(2), "%Y-%m-%d%H%M")
    except ValueError:
        return None
    return (m.group(1), m.group(2))


def pick_latest(entries: list):
    """Chon file backup moi nhat THEO TEN (khong tin thu tu HTML). Tra (id, ten) hoac None."""
    best, best_key = None, None
    for fid, name, kind in entries:
        if "folder" in kind.lower():
            continue
        k = backup_key(name)
        if k and (best_key is None or k > best_key):
            best, best_key = (fid, name), k
    return best


def find_folder(entries: list, name: str):
    for fid, n, kind in entries:
        if n.lower() == name.lower() and "folder" in kind.lower():
            return fid
    return None


# ----------------------------------------------------------------------------- manifest
def read_manifest(dest: str) -> dict:
    path = os.path.join(dest, MANIFEST_NAME)
    if not os.path.exists(path):
        return {"files": {}}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        log.warning("manifest hong (%s) — coi nhu chua co", e)
        return {"files": {}}
    # JSON hop le nhung sai hinh (`[]`, `null`, files=null, entry la chuoi) — do nguoi sua tay
    # hoac phien ban cu; bo phan sai thay vi crash ca job cron
    if not isinstance(data, dict):
        log.warning("manifest khong phai object — coi nhu chua co")
        data = {}
    files = data.get("files")
    if not isinstance(files, dict):
        files = {}
    data["files"] = {k: v for k, v in files.items() if isinstance(v, dict)}
    return data


def write_manifest(dest: str, data: dict) -> None:
    data["updated_at"] = dt.datetime.now().isoformat(timespec="seconds")
    path = os.path.join(dest, MANIFEST_NAME)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    # Windows: antivirus/indexer doi khi khoa file tam vai tram ms -> PermissionError; thu lai
    for attempt in range(3):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == 2:
                raise
            time.sleep(0.2)


# ----------------------------------------------------------------------------- tai file
def _content_range(r: httpx.Response):
    """(start, total) tu header "bytes S-E/T"; phan nao khong doc duoc thi None."""
    m = re.match(r"\s*bytes\s+([0-9]+)-[0-9]+/([0-9]+|\*)", r.headers.get("content-range", ""), re.ASCII)
    if not m:
        return None, None
    return int(m.group(1)), (int(m.group(2)) if m.group(2) != "*" else None)


def _is_quota_page(r: httpx.Response) -> bool:
    """Doc toi QUOTA_PEEK byte dau cua trang HTML (dang stream) tim chu cua trang quota. Trang loi nho, doc them
    khong ton; khong doc het de trang HTML khong lo (neu co) khong giu mang lau."""
    buf = b""
    try:
        for chunk in r.iter_bytes(CHUNK):
            buf += chunk
            if len(buf) >= QUOTA_PEEK:
                break
    except httpx.HTTPError:
        pass  # loi mang giua trang HTML: phan da doc van du de nhan dien
    return bool(QUOTA_RX.search(buf[:QUOTA_PEEK].decode("utf-8", errors="replace")))


def _remove(path: str) -> None:
    if os.path.exists(path):
        os.remove(path)


def download(client: httpx.Client, file_id: str, dest: str, expected_size=None) -> int:
    """Tai file ve `dest` (qua `dest.part`), tai tiep neu .part da co. Tra ve kich thuoc cuoi.

    200 -> ghi lai tu dau; 206 -> noi tiep (chi khi Content-Range bat dau dung byte da co);
    416 -> chi coi la du khi biet expected_size va .part khop dung, con lai .part hong/lon hon
    -> xoa va tai lai tu 0 ngay trong lan goi nay (neu khong cron se lap 416 mai).
    Content-Type text/html nghia la Drive tra trang canh bao/loi -> DriveError (trang quota -> DriveQuotaError),
    giu nguyen .part.
    """
    part = dest + ".part"
    for _attempt in range(2):
        size = _download_once(client, file_id, dest, part, expected_size)
        if size is not None:
            return size
    raise DriveError("tai %s: van 416 sau khi tai lai tu dau" % file_id)


def _download_once(client: httpx.Client, file_id: str, dest: str, part: str, expected_size):
    """Mot request. Tra kich thuoc khi xong, None khi can tai lai tu dau (416 tren .part sai)."""
    have = os.path.getsize(part) if os.path.exists(part) else 0
    headers = dict(UA)
    if have:
        headers["Range"] = "bytes=%d-" % have
    with client.stream("GET", DOWNLOAD_URL % file_id, headers=headers, timeout=httpx.Timeout(120, connect=30)) as r:
        if r.status_code == 416:
            if have and expected_size is not None and have == expected_size:
                log.info("  server bao da du (%d byte)", have)
                os.replace(part, dest)
                return have
            log.warning("  416 voi .part %d byte (mong doi %s) — xoa, tai lai tu dau", have, expected_size)
            _remove(part)
            return None
        ctype = r.headers.get("content-type", "")
        if ctype.startswith("text/html"):
            # Trang quota co the den voi 200 lan 403/429: nhan dien truoc khi xet ma HTTP
            if _is_quota_page(r):
                raise DriveQuotaError("tai %s: Drive quota exceeded (HTTP %d, \"Too many users have viewed or "
                                      "downloaded this file recently\") — thu lai sau / tao ban sao file tren Drive"
                                      % (file_id, r.status_code))
            if r.status_code in (200, 206):
                raise DriveError("tai %s: Drive tra trang HTML thay vi file (virus-scan / trang loi?)" % file_id)
        if r.status_code not in (200, 206):
            raise DriveError("tai %s: HTTP %d" % (file_id, r.status_code))
        if r.status_code == 206:
            start, total = _content_range(r)
            if start != have:
                # noi mu se tao .part rac dai hon file that; bo di de lan sau tai sach tu dau
                _remove(part)
                raise DriveError("tai %s: 206 bat dau tu byte %s, da xin %d — bo .part" % (file_id, start, have))
            mode, done = "ab", have
            log.info("  tai tiep tu byte %d", have)
        else:
            cl = r.headers.get("content-length")
            total = int(cl) if cl else None
            mode, done = "wb", 0
            if have:
                log.info("  server khong ho tro Range -> tai lai tu dau")
        if total is None:
            total = expected_size
        next_mark = PROGRESS_EVERY
        with open(part, mode) as f:
            for chunk in r.iter_bytes(CHUNK):
                f.write(chunk)
                done += len(chunk)
                if done >= next_mark:
                    log.info("  %.0f / %s MB", done / 1e6, "%.0f" % (total / 1e6) if total else "?")
                    next_mark += PROGRESS_EVERY
    size = os.path.getsize(part)
    if size == 0:
        _remove(part)
        raise DriveError("tai %s: than rong (0 byte) — khong phai file backup" % file_id)
    if total is not None and size != total:
        raise DriveError("tai %s: duoc %d byte, mong doi %d (se tai tiep lan sau)" % (file_id, size, total))
    os.replace(part, dest)
    return size


# ----------------------------------------------------------------------------- job
def _resolve_latest(client: httpx.Client, source: str, root_entries: list):
    """TMS nam ngay thu muc goc; DJVN nam trong thu muc con `Djvn`."""
    if source == "TMS":
        entries = root_entries
    else:
        sub = find_folder(root_entries, DJVN_FOLDER_NAME)
        if not sub:
            raise DriveError("khong thay thu muc con '%s' trong thu muc goc" % DJVN_FOLDER_NAME)
        entries = list_folder(client, sub)
    n_backup = sum(1 for _, n, _ in entries if backup_key(n))
    latest = pick_latest(entries)
    if not latest:
        raise DriveError("%s: %d muc, khong co file backup_<ngay>_<gio>.sql" % (source, len(entries)))
    day = (backup_key(latest[1]) or ("", ""))[0]
    log.info("%s: %d muc, %d file backup, moi nhat %s", source, len(entries), n_backup, latest[1])
    try:
        # Ngay VN: ten backup theo ngay VN, 113 chay UTC -> 00:00-07:00 VN date.today() con hom qua, canh bao tre 1 ngay
        if dt.date.fromisoformat(day) < gio_vn.hom_nay() - dt.timedelta(days=2):
            log.warning("%s: backup moi nhat la %s — cu hon 2 ngay, kiem tra job backup tren MES", source, day)
    except ValueError:
        pass
    return latest


def _loaded_db(dest: str, name: str, fid: str):
    """Ten DB ma load_manifest.json ghi da nap OK tu dung file `name` + id `fid` THEO DUNG danh sach bang hien tai
    (tables_sig = load_raw.tables_sig(CORE_TABLES)), hoac None. Chu ky lech / thieu (vd doi CORE_TABLES 89 -> 93):
    load_raw se nap lai ma file backup da bi don_dep xoa -> phai tai lai, khong duoc bo qua (B05g)."""
    # Import trong ham: load_raw import module nay o dau file -> import o dau day la vong
    from app.dw import load_raw as lr
    want_sig = lr.tables_sig(lr.CORE_TABLES)
    try:
        with open(os.path.join(dest, LOAD_MANIFEST_NAME), "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    dbs = data.get("dbs") if isinstance(data, dict) else None
    if not isinstance(dbs, dict):
        return None
    for db, r in dbs.items():
        if (isinstance(r, dict) and r.get("status") == "ok" and r.get("file") == name and r.get("id") == fid
                and r.get("tables_sig") == want_sig):
            return db
    return None


def _fetch_one(client: httpx.Client, src: str, root_entries: list, dest: str, files: dict, dry_run: bool,
               tai_lai: bool) -> tuple:
    """Tai ban moi nhat cua MOT nguon. Tra (trang thai, loi): trang thai trong OK_STATES / ST_LOI / ST_QUOTA."""
    try:
        fid, name = _resolve_latest(client, src, root_entries)
    except (httpx.HTTPError, DriveError) as e:
        log.error("%s: %s", src, e)
        return ST_LOI, str(e)
    local = "%s_%s" % (src, name)
    path = os.path.join(dest, local)
    part = path + ".part"
    entry = files.get(src) or {}
    size_m = entry.get("size")
    # loai bool rieng: True == 1 trong Python, manifest size=true se "khop" file 1 byte rac
    ok_size = isinstance(size_m, int) and not isinstance(size_m, bool) and size_m > 0
    if (entry.get("complete") and entry.get("id") == fid and os.path.exists(path)
            and ok_size and os.path.getsize(path) == size_m):
        log.info("%s: %s đã có, bỏ qua", src, local)
        return "co_san", None
    db = _loaded_db(dest, local, fid)
    if (not tai_lai and db and entry.get("complete") is True and entry.get("id") == fid
            and entry.get("name") == local and not os.path.lexists(path)):
        # File da nap OK khong con tren dia (xoa tay, hoac don_dep luat cu 26/09 — tu 27/09 don_dep giu ban nay toi
        # dem sau nen thuong roi vao `co_san` o tren): Drive van la ban nay -> DB da co, tai lai 8 GB la phi quota.
        # Manifest giu nguyen (complete) de load_raw thay `da_co`.
        log.info("%s: %s đã nạp OK vào %s, file đã dọn — bỏ qua (--tai-lai để tải lại)", src, local, db)
        return "da_nap", None
    if dry_run:
        log.info("%s: [dry-run] se tai %s (id %s)", src, local, fid)
        return "dry_run", None
    # .part cua id khac (backup moi hon xuat hien giua chung) -> khong noi tiep duoc;
    # file cu da tai du van giu lai, chi bo phan do dang
    if entry.get("id") != fid:
        stale = [part]
        nm = entry.get("name")
        if isinstance(nm, str) and nm:
            # basename: manifest sua tay kieu "../x" khong duoc xoa file ngoai dest
            stale.append(os.path.join(dest, os.path.basename(nm) + ".part"))
        for p in stale:
            if os.path.exists(p):
                os.remove(p)
                log.info("%s: bo %s (id cu)", src, os.path.basename(p))
    elif entry.get("complete"):
        # manifest bao du nhung file tren dia khong khop (size thieu/sai kieu, file bi sua)
        # -> khong tin phan dau cua file, tai lai tu 0; file cu giu den khi ban moi du
        _remove(part)
    elif os.path.exists(path) and not os.path.exists(part):
        # file ghi do dang tu lan truoc (manifest chua complete) -> tai tiep tren no
        os.replace(path, part)
    expected = size_m if entry.get("id") == fid and ok_size else None
    files[src] = {"name": local, "id": fid, "size": expected, "complete": False,
                  "fetched_at": dt.datetime.now().isoformat(timespec="seconds"), "error": None}
    t0 = time.time()
    try:
        size = download(client, fid, path, expected)
    except (httpx.HTTPError, DriveError, OSError) as e:
        log.error("%s: %s", src, e)
        kind = ST_QUOTA if isinstance(e, DriveQuotaError) else ST_LOI
        files[src].update(error=str(e), loi=kind)
        if os.path.exists(part):
            files[src]["size"] = expected
        return kind, str(e)
    files[src].update({"size": size, "complete": True,
                       "fetched_at": dt.datetime.now().isoformat(timespec="seconds")})
    log.info("%s: xong %s — %.1f MB trong %.0fs", src, local, size / 1e6, time.time() - t0)
    return "tai_xong", None


def deadline_vn(start: dt.datetime, han_chot):
    """Han chot "HH:MM" gio VN trong NGAY VN cua `start` (khong phai ngay hom sau: chay tay ban ngay qua 05:30 thi
    khong cho — cho toi sang hom sau se de len job cron 01:30). Rong/None -> None (khong gioi han)."""
    if not han_chot:
        return None
    h, _, m = str(han_chot).partition(":")
    start = gio_vn.bay_gio(start)
    return start.replace(hour=int(h), minute=int(m or 0), second=0, microsecond=0)


def run(dest: str, client=None, sources=tuple(LIVE_MAP), dry_run: bool = False, tai_lai: bool = False,
        ket_qua=None, cho_quota=CHO_QUOTA_PHUT, han_chot=HAN_CHOT, sleep=time.sleep, clock=None) -> bool:
    """Tai file moi nhat cua tung nguon. Tra True khi moi nguon deu co file day du (hoac da nap OK ma file da don).

    `tai_lai`: tai lai ca ban da nap OK ma don_dep da xoa file (lam tay, vd can load_raw --force).
    `ket_qua` (dict): nhan {nguon: (trang thai, loi)} — main() dung de phan biet hong mot phan / hong het.
    Loi quota: cho lan luot `cho_quota` phut roi thu lai CHI nguon bi quota; bo lan cho nao ket thuc sau `han_chot`
    (gio VN). `cho_quota` rong = khong thu lai. `sleep` / `clock` (tra datetime) tiem vao de test khong ngu that."""
    os.makedirs(dest, exist_ok=True)
    clock = clock or gio_vn.bay_gio
    deadline = deadline_vn(clock(), han_chot)
    kq = {} if ket_qua is None else ket_qua
    own = client is None
    if own:
        client = httpx.Client(follow_redirects=True, headers=UA)
    manifest = read_manifest(dest)
    files = manifest["files"]
    retries = 0
    try:
        try:
            root_entries = list_folder(client, root_id())
        except (httpx.HTTPError, DriveError) as e:
            log.error("khong liet ke duoc thu muc goc: %s", e)
            kq.update({s: (ST_LOI, "khong liet ke duoc thu muc goc: %s" % e) for s in sources})
            return False
        if not root_entries:
            log.error("thu muc goc %s: parse ra 0 muc — Drive doi markup hoac link het chia se", root_id())
            kq.update({s: (ST_LOI, "thu muc goc parse ra 0 muc") for s in sources})
            return False
        for src in sources:
            kq[src] = _fetch_one(client, src, root_entries, dest, files, dry_run, tai_lai)
        waits = list(cho_quota or ())
        stop = None
        while True:
            quota = [s for s in sources if kq[s][0] == ST_QUOTA]
            if not quota:
                break
            if not waits:
                stop = "het %d lan thu lai" % retries if retries else "khong thu lai (--khong-thu-lai)"
                break
            wait = waits.pop(0)
            t = gio_vn.bay_gio(clock())
            if deadline is not None and t + dt.timedelta(minutes=wait) > deadline:
                stop = "cho %d phut tu %s vuot han chot %s gio VN" % (wait, t.strftime("%H:%M"), han_chot)
                break
            retries += 1
            log.warning("%s: Drive quota — cho %d phut roi thu lai (lan %d, han chot %s gio VN)",
                        ", ".join(quota), wait, retries, han_chot or "-")
            # Ghi loi quota truoc khi ngu: nguoi xem manifest giua chung thay dang cho gi
            write_manifest(dest, manifest)
            sleep(wait * 60)
            for src in quota:
                kq[src] = _fetch_one(client, src, root_entries, dest, files, dry_run, tai_lai)
        if stop:
            for src in sources:
                if kq[src][0] == ST_QUOTA:
                    msg = "%s | da thu lai %d lan, dung: %s" % (kq[src][1], retries, stop)
                    kq[src] = (ST_QUOTA, msg)
                    if isinstance(files.get(src), dict):
                        files[src]["error"] = msg
                    log.error("%s: %s", src, msg)
    finally:
        # Trang thai lan chay nay theo tung nguon: job dem doc de nap tiep nguon du khi nguon kia hong
        manifest["last_run"] = {"at": dt.datetime.now().isoformat(timespec="seconds"), "thu_lai": retries,
                                "sources": {s: v[0] for s, v in kq.items()},
                                "errors": {s: v[1] for s, v in kq.items() if v[1]}}
        if not dry_run:
            write_manifest(dest, manifest)
        if own:
            client.close()
    return all(kq.get(s, (ST_LOI,))[0] in OK_STATES for s in sources)


def default_dest() -> str:
    env = os.getenv("DW_BACKUP_DIR", "").strip()
    if env:
        return env
    if os.path.isdir("/data/backups"):
        return "/data/backups"
    repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    return os.path.join(repo, "_data", "backups")


def main(argv=None, client=None) -> int:
    ap = argparse.ArgumentParser(description="Tai backup SQL moi nhat tu Google Drive")
    ap.add_argument("--dest", default=None, help="thu muc dich (mac dinh: env DW_BACKUP_DIR, /data/backups, <repo>/_data/backups)")
    ap.add_argument("--source", action="append", choices=list(LIVE_MAP), help="chi tai nguon nay (lap lai duoc)")
    ap.add_argument("--dry-run", action="store_true", help="chi liet ke va cho biet se tai gi")
    ap.add_argument("--tai-lai", action="store_true",
                    help="tai lai ca ban da nap OK ma don_dep da xoa file (mac dinh bo qua)")
    ap.add_argument("--khong-thu-lai", action="store_true", help="loi quota Drive: khong cho thu lai")
    ap.add_argument("--cho-quota", default=",".join(str(x) for x in CHO_QUOTA_PHUT),
                    help="cac lan cho (phut) truoc khi thu lai loi quota, cach nhau dau phay (mac dinh %(default)s)")
    ap.add_argument("--han-chot", default=HAN_CHOT,
                    help="khong bat dau lan cho nao ket thuc sau HH:MM gio VN hom nay (mac dinh %(default)s)")
    a = ap.parse_args(argv)
    try:
        waits = () if a.khong_thu_lai else tuple(float(x) for x in a.cho_quota.split(",") if x.strip())
        # am / nan / inf lot qua float() roi no o sleep() giua dem -> chan ngay tu tham so
        bad = [w for w in waits if not (0 <= w <= 24 * 60)]
        if bad:
            raise ValueError("phut cho phai trong 0..1440, co %s" % ", ".join(str(w) for w in bad))
        deadline_vn(gio_vn.bay_gio(), a.han_chot)
    except ValueError as e:
        ap.error("--cho-quota / --han-chot sai: %s" % e)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    dest = a.dest or default_dest()
    log.info("thu muc dich: %s", dest)
    sources = tuple(a.source or LIVE_MAP)
    kq = {}
    ok = run(dest, client=client, sources=sources, dry_run=a.dry_run, tai_lai=a.tai_lai, ket_qua=kq,
             cho_quota=waits, han_chot=a.han_chot)
    rc, line = summary(sources, kq, ok)
    log.info("KET QUA: %s", line)
    return rc


def summary(sources, kq: dict, ok: bool) -> tuple:
    """(ma thoat, phan sau "KET QUA: "). Hong mot phan -> EXIT_MOT_PHAN de job dem nap tiep nguon du."""
    if ok:
        return EXIT_OK, "DU"
    good = [s for s in sources if kq.get(s, (ST_LOI,))[0] in OK_STATES]
    bad = ["%s%s: %s" % (s, " (QUOTA DRIVE)" if kq.get(s, ("",))[0] == ST_QUOTA else "",
                         (kq.get(s) or (None, None))[1] or "khong ro")
           for s in sources if s not in good]
    if good:
        return EXIT_MOT_PHAN, "THIEU FILE (mot phan) — du: %s; hong: %s" % (", ".join(good), "; ".join(bad))
    return EXIT_THIEU, "THIEU FILE — %s" % "; ".join(bad)


if __name__ == "__main__":
    sys.exit(main())
