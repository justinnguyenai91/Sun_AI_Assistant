# -*- coding: utf-8 -*-
"""B05a — Job dem: tai backup -> nap mes_raw -> dung mes_core -> dung sun_core -> (chup API) -> kiem khop kho-API
-> nap du lieu may eq (B30c) -> don dia.

  python -m app.dw.job_dem                   # 14 buoc; chup_api CHI chay Chu nhat (gio VN)
  python -m app.dw.job_dem --chup            # chup MES ca ngay thuong
  python -m app.dw.job_dem --bo-chup         # khong goi MES (chup_api bo qua), check_api dung lan chup san co
  python -m app.dw.job_dem --log-dir <thu muc> --dest <thu muc backup> --env-dw-reader <file> --env-mes <file>
  python -m app.dw.job_dem --trang-thai      # mot dong tu trang-thai.json; ma 0 DAT / 1 HONG / 4 qua 26 gio / 5 khong co

Chu san pham duyet 26/09: chup MES moi TUAN (Chu nhat), check_api moi dem tren lan chup moi nhat (canh bao > 8 ngay);
buoc don_dep xoa file backup CU HON ban da nap OK dem do (ban vua nap giu toi dem sau — chu san pham 27/09) + log/jsonl
job > 30 dem SAU khi nap/dung
DAT; bao cao chi bao-cao.md. Lich cron do dieu phoi dat sau review — file nay khong tu dat lich.

Canh bao (phuong an A, 26/09): `<log-dir>/trang-thai.json` (ngay VN, bat_dau/ket_thuc, ket_qua DAT/HONG/DANG CHAY,
buoc_hong, thong_diep, commit, backup_moi) ghi nguyen tu luc bat dau, dau moi buoc, va trong finally khi xong / hong
giua chung. Lan chay bi khoa (ma 3) KHONG dong toi trang-thai.json / bao-cao.md (cua job dang giu khoa) — chi ghi
`lan-bi-khoa.json` + mot dong log. Dong DAU bao-cao.md = `DAT` / `HONG — <buoc>: <ly do>` / `KHONG CO BACKUP MOI`.
Job bi SIGKILL de lai DANG CHAY: --trang-thai thay khoa khong con lam moi -> HONG.

Buoc chay TUAN TU, moi buoc la mot tien trinh `<python> -m app.dw.<buoc>` (python tuyet doi = python dang chay job, cwd
= Backend cua checkout dang chay -> dung ma cua checkout nay). Buoc DUNG KHO (BUOC_KHO: drive_fetch .. build_sun_core
--check) hong (ma != 0) -> DUNG, khong chay buoc sau, ma thoat 1: check_api tren sun_core cu ma bao DAT la tin gia;
load_raw hong ma van build_core thi dung lai tu raw cu. Sau nhom do (B30c): chup_api, check_api, check_api facts,
load_eq, load_eq --check, don_dep (buoc cuoi) chay HET du buoc nao hong — dem van HONG, buoc_hong = buoc hong dau
tien, buoc hong khac ghi `cung hong`. Nhu vay load_eq hong khong lam mat check_api, check_api hong khong chan don dia
(nhu truoc B30c khi don_dep dung truoc chup_api); don_dep tu giu file cua nha may co load_eq hong.
B12b: buoc `bat_thuong --canh-bao` (truoc don_dep) TUY CHON — hong / qua gio / JSON hong chi thanh dong canh bao
"canh bao sang: <ly do>", khong lam dem HONG; bao-cao.md co muc "Canh bao sang" moi lan chay.
Buoc --check chay ngay sau buoc dung tuong ung (reviewer B02/B03g).
Ngoai le DUY NHAT (B05j): drive_fetch ma EXIT_MOT_PHAN (mot nha may tai du, nha may kia hong — vd quota Drive) ->
di tiep, load_raw chi `--source <nha may du>`, cac buoc sau chay nhu thuong (nha may hong dung DB raw cu); cuoi lan
chay trang thai HONG, buoc_hong `1 drive_fetch (mot phan)`, thong_diep + bao-cao.md ghi nguon tung nha may (DB nao,
ban cu vi sao). don_dep khong xoa gi cua nha may hong (ban moi nhat cua no chua nap OK / khong co trong last_run).

  * Khoa rieng `job_dem.lock` trong --log-dir (O_EXCL + token nhu load_raw). Dang co job khac -> ma 3, khong chay gi.
    Job dang chay lam moi mtime khoa moi HEARTBEAT giay; khoa cu hon LOCK_STALE_SECS la mo coi -> chiem lai (giu
    file gac nhu load_raw). Cac buoc van giu load_raw.lock cua rieng chung (chung voi chay tay).
  * Moi buoc: stdout+stderr noi vao `<log-dir>/<YYYY-MM-DD>.log`; mot dong JSONL vao `<log-dir>/<YYYY-MM-DD>.jsonl`
    (buoc, bat dau/ket thuc, giay, ma thoat, dong KET QUA/KIEM cuoi; load_raw them analyze_secs + reloaded doc tu
    load_manifest.json). Cuoi lan chay mot dong `(tong)` + viet lai `<log-dir>/bao-cao.md` cho N dem gan nhat (commit
    cua ma da chay, dung luong dia trong < DISK_WARN_GB -> CANH BAO, khong co backup moi -> CANH BAO).
  * Tu nap `Backend/.env.dw_reader` (build_core can DW_READER_PASSWORD) bang cach DOC file KEY=VALUE — khong qua
    shell, khong bao gio in gia tri; chi lay khoa trong READER_KEYS, khoa khac bo qua + ghi TEN. DW_BACKUP_DIR truyen
    cho moi buoc la duong dan TUYET DOI.
  * Cron khong co env MES: luc toi buoc chup_api, DOC `--env-mes` (mac dinh DEFAULT_MES_ENV = .env.docker cua checkout
    chinh) cung cach, chi lay MES_KEYS, chi cap cho RIENG chup_api (buoc khac khong thay token). Bien da co trong moi
    truong uu tien. File thieu (va moi truong khong co URL + token) -> khong goi chup_api, buoc ma 2, HONG noi ro file.
  * Chi buoc don_dep (app.dw.don_dep) xoa file, va chi backup / `<ngay>.log` / `<ngay>.jsonl` / thu muc tam chup hong
    `<snap>/<TMS|DJVN>/.<ngay>.*.tmp` dung mau ten; job khong tu xoa gi khac (snapshot da chup, bao-cao.md,
    trang-thai.json).

Doc lap voi app.settings (giong load_raw).
"""
import argparse
import datetime as dt
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections import namedtuple

from app.dw import chup_api
from app.dw import drive_fetch
from app.planner.factory_registry import live_factories  # MUSE-BAI57: nguon duy nhat
from app.dw import gio_vn
from app.dw import load_raw as lr

BACKEND = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REPO = os.path.dirname(BACKEND)
DEFAULT_LOG_DIR = os.path.join(REPO, "_data", "job_dem")
DEFAULT_READER_ENV = os.path.join(BACKEND, ".env.dw_reader")
LOCK_NAME = "job_dem.lock"
# Job dang chay lam moi khoa moi HEARTBEAT giay -> khoa khong doi qua LOCK_STALE_SECS chac chan la mo coi
HEARTBEAT = 30
LOCK_STALE_SECS = 2 * 3600
# Mot buoc treo khong duoc giu khoa (lam moi mai) vo han: tai 8,4 GB + nap TMS moi thu ~1 gio
STEP_TIMEOUT = 4 * 3600
# drive_fetch con co the cho thu lai loi quota Drive (B05j, toi 30+60+120 phut, han chot 05:30 VN) roi moi tai:
# cung STEP_TIMEOUT thi buoc bi giet giua lan tai cuoi -> mat luon nha may da tai xong
FETCH_TIMEOUT_THEM = 3 * 3600
# drive_fetch: co nguon du, co nguon hong -> van nap/dung nguon du, trang thai dem HONG (mot phan)
EXIT_MOT_PHAN = drive_fetch.EXIT_MOT_PHAN
MOT_PHAN = "mot phan"
DISK_WARN_GB = 30
REPORT_NIGHTS = 7
REPORT_NAME = "bao-cao.md"
# Khoa duy nhat --env-dw-reader duoc cap cho cac buoc (build_core.READER_PW_ENV)
READER_KEYS = ("DW_READER_PASSWORD",)
# Cron cua sun_agent khong co env MES: --env-mes mac dinh la .env.docker cua checkout CHINH (backend dang chay dung
# file nay) — job chay tu checkout rieng (sun_job) khong co ban sao khoa. Doi bang --env-mes <file>.
DEFAULT_MES_ENV = "/home/sun_agent/sun/Backend/.env.docker"
# Chi cac khoa chup_api.config can (TIMEOUT cua chup_api la hang so, khong doc env). MES_FACTORY_DEFAULT_PARAMS
# khong cap: chup_api lui ve DEFAULT_PKS (FAC01-6 / DJVN1-13, cung gia tri .env.docker 26/09)
MES_KEYS = ("MES_FACTORY_BASE_URLS", "EXTERNAL_API_TOKEN", "EXTERNAL_API_PREFIX", "EXTERNAL_API_FEATURE_CODE")
# Thieu mot trong hai -> chup_api chac chan ma 2 (thieu cau hinh)
MES_NEED = ("MES_FACTORY_BASE_URLS", "EXTERNAL_API_TOKEN")
EXIT_CONFIG = 2  # = chup_api.EXIT_CONFIG

EXIT_OK, EXIT_STEP, EXIT_LOCKED = 0, 1, 3
# --trang-thai (chu san pham chon phuong an A 26/09: dieu phoi doc moi luot /loop)
EXIT_STALE, EXIT_NO_STATUS = 4, 5
STATUS_NAME = "trang-thai.json"
# Lan chay bi khoa (ma 3) cuoi cung — file rieng, khong ghi de trang thai cua job dang giu khoa
LOCKED_NAME = "lan-bi-khoa.json"
KQ_DAT, KQ_HONG, KQ_RUN = "DAT", "HONG", "DANG CHAY"
# Cron moi dem 01:30 VN: lan bat dau gan nhat cu hon 26 gio = da lo mot dem
STALE_HOURS = 26
# Khoa khong duoc lam moi qua DEAD_BEATS nhip HEARTBEAT -> tien trinh job da chet (trang thai con DANG CHAY)
DEAD_BEATS = 10

# B42: dong so do graph cua build_sun_core --check (= build_sun_core.KG_QUALITY_TAG; khong import de job khong keo
# build_core vao luc chi doc trang thai) va nguong canh bao khi so voi dem truoc. Lua chon ky thuat (agent dat 04/10,
# chua phai luat chu san pham): so nut / so canh cua mot nha may giam > 5% trong mot dem la dung kho hong hoac MES xoa
# hang loat (du lieu chi tang dan); ba ty le (mo coi, canh co ngay, vat tu trong BOM) xau di > 2 diem % moi dem la dau
# hieu mot rel / mot nguon mat canh — nho hon thi la dao dong binh thuong.
KG_QUALITY_TAG = "KG_QUALITY:"
KG_Q_COUNT_DROP_WARN = 0.05
KG_Q_PCT_WARN = 2.0
KG_Q_STEP = "build_sun_core --check"

# B12b phan B: dong JSON canh bao sang cua bat_thuong --canh-bao (= chuoi in trong bat_thuong.main; chep chuoi, khong
# import, cung ly do KG_QUALITY_TAG). Buoc nay TUY CHON: hong / qua gio / JSON hong chi thanh mot dong canh bao, dem
# van DU va don_dep van chay — canh bao sang la tien ich, khong duoc lam mat dem nap kho.
CANH_BAO_TAG = "CANH_BAO_SANG:"
CANH_BAO_STEP = "bat_thuong --canh-bao"
# MHM-P0 (22/10): quet lai luoc do t_md_* tu backup moi nhat, ghi <log-dir>/luoc_do_mes.json, so voi ban dem truoc
# (chua co: voi app/config/luoc_do_mes.json). Luoc do doi -> quet_luoc_do ma 6 -> dong "canh bao sang: ..." (cung cach
# bat_thuong --canh-bao), dem KHONG HONG. Dem so dong 2 nha may ~3,5 phut (do 22/10, may tai 25) -> tran rieng 30 phut.
LUOC_DO_STEP = "quet_luoc_do"
LUOC_DO_TIMEOUT = 1800
BUOC_TUY_CHON = frozenset({CANH_BAO_STEP, LUOC_DO_STEP})
# Rieng, khong dung STEP_TIMEOUT 4 gio: mot ngay x hai nha may la vai truy van nho; treo lau thi bo canh bao con hon
# giu khoa job. 900 s la uoc luong (chua do tren sun_dw that) — chinh lai theo cot "Giay" cua buoc nay trong log
# dem that dau tien.
CANH_BAO_TIMEOUT = 900
# MUSE-BAI57: doc tu factory_registry; noi dung ham dung live_factories() luc chay.
CANH_BAO_NHA_MAY = live_factories()  # noqa: F841 — giu ten cu cho noi khac import

Buoc = namedtuple("Buoc", "name module args")
STEPS = (
    Buoc("drive_fetch", "drive_fetch", ()),
    Buoc("load_raw", "load_raw", ()),
    Buoc("load_raw --check", "load_raw", ("--check",)),
    Buoc("build_core", "build_core", ()),
    Buoc("build_core --check", "build_core", ("--check",)),
    Buoc("build_sun_core", "build_sun_core", ()),
    Buoc("build_sun_core --check", "build_sun_core", ("--check",)),
    Buoc("chup_api", "chup_api", ()),
    Buoc("check_api", "check_api", ()),
    # B08: cung 21 cau, so kho tu bang gop facts_daily_* — chatbot doc bang gop phai ra dung so nhu bang goc
    Buoc("check_api --nguon facts", "check_api", ("--nguon", "facts")),
    # B30c: du lieu may SAU check_api — eq hong / cham khong lam mat kiem khop kho-API cua dem do
    Buoc("load_eq", "load_eq", ()),
    Buoc("load_eq --check", "load_eq", ("--check",)),
    # B12b: sau moi buoc nap/kiem (doc kho da dung xong), truoc don_dep; tuy chon (BUOC_TUY_CHON)
    Buoc(CANH_BAO_STEP, "bat_thuong", ("--canh-bao",)),
    # MHM-P0: doc file backup bang pg_restore (khong noi DB), tuy chon; truoc don_dep (don_dep giu ban moi nhat)
    Buoc(LUOC_DO_STEP, "quet_luoc_do", ("--json", "{log_dir}/luoc_do_mes.json", "--so-sanh")),
    # Buoc CUOI: chi toi day khi moi buoc BUOC_KHO DAT (DB raw/core/sun_core da nap + kiem xong truoc khi xoa backup);
    # nha may co load_eq hong thi don_dep tu giu file cua no (eq_manifest last_run)
    Buoc("don_dep", "don_dep", ("--log-dir", "{log_dir}", "--hom-nay", "{day}")),
)
# Buoc dung kho: hong -> DUNG ngay (buoc sau chay tren kho cu / chua kiem la tin gia, don_dep co the xoa file con can).
# Buoc sau nhom nay (chup/check_api/load_eq/don_dep) hong KHONG chan buoc sau no: kho da dung + kiem DAT, cac buoc do
# doc lap nhau — dem van HONG o buoc hong DAU TIEN, cac buoc hong khac ghi kem (B30c: truoc day don_dep dung truoc
# chup_api nen check_api hong cung khong chan don dep; giu nguyen dieu do khi don_dep thanh buoc cuoi).
BUOC_KHO = frozenset(("drive_fetch", "load_raw", "load_raw --check", "build_core", "build_core --check",
                      "build_sun_core", "build_sun_core --check"))
CHUP = "chup_api"
# Lich va ten log theo gio VN (cron 01:30 VN = 18:30 UTC hom truoc); gio bat dau/ket thuc buoc van theo gio may de so
# duoc voi finished_at cua load_manifest
VN = gio_vn.VN
SUNDAY = 6


# ----------------------------------------------------------------------------- khoa
def acquire_lock(path: str, out=print):
    """Token khi giu khoa; None khi job khac dang giu (khoa con moi). Khoa cu hon LOCK_STALE_SECS -> chiem lai, phai
    giu file gac `<khoa>.takeover` (O_EXCL, cua load_raw) roi doc lai mtime: hai job cung thay khoa cu thi chi mot ben
    chiem, ben kia nhuong."""
    token = lr._create_lock(path)
    if token:
        return token
    age = _age(path)
    if age is not None and age < LOCK_STALE_SECS:
        return None
    guard = path + lr.GUARD_SUFFIX
    if not lr._take_guard(guard):
        return None
    try:
        age = _age(path)
        if age is not None and age < LOCK_STALE_SECS:
            return None  # ben khac vua chiem xong truoc minh
        if age is not None:
            out("khoa %s cu %.1f gio (%s) — mo coi, chiem lai" % (path, age / 3600, lr._read_lock(path)))
            try:
                os.remove(path)
            except FileNotFoundError:
                pass
        return lr._create_lock(path)
    finally:
        try:
            os.remove(guard)
        except OSError:
            pass


def _age(path: str):
    try:
        return time.time() - os.path.getmtime(path)
    except OSError:
        return None


def _mine(path: str, token) -> bool:
    return bool(token) and ("token=%s " % token) in (lr._read_lock(path) + " ")


def release_lock(path: str, token) -> None:
    if _mine(path, token):
        try:
            os.remove(path)
        except FileNotFoundError:
            pass


def _touch(path: str, token) -> None:
    if _mine(path, token):
        try:
            os.utime(path)
        except OSError:
            pass


# ----------------------------------------------------------------------------- moi truong
BAD_BYTE = "�"  # read_env_file thay byte ngoai UTF-8 bang ky tu nay


def _unquote(body: str, q: str):
    """(gia tri, True) neu `body` (sau nhay mo) co nhay dong; (None, False) neu chua. Nhay kep: \\" va \\\\ la escape
    (nhu docker compose); nhay don: nguyen van. Phan sau nhay dong (vd ' # chu thich') bo."""
    buf, i = [], 0
    while i < len(body):
        ch = body[i]
        if q == '"' and ch == "\\" and i + 1 < len(body) and body[i + 1] in '"\\':
            buf.append(body[i + 1])
            i += 2
            continue
        if ch == q:
            return "".join(buf), True
        buf.append(ch)
        i += 1
    return None, False


def read_env_file(path: str, unclosed=None) -> dict:
    """KEY=VALUE gan cach docker compose doc .env: bo dong trong / '#', 'export<cach|TAB>', BOM dau file, chu thich
    ' #' cuoi dong khi KHONG trong nhay, nhay don / kep (kep co \\" \\\\), gia tri trong nhay duoc keo qua nhieu dong
    (JSON nhieu dong); khoa trung -> dong sau thang. Khong chay shell (mat khau co ky tu dac biet). Byte ngoai UTF-8
    thanh BAD_BYTE thay vi nem loi: mot khoa khong lien quan hong khong duoc lam mat ca file — nguoi goi tu kiem
    khoa minh can. `unclosed` (set): nhan TEN cac khoa co nhay khong dong toi cuoi file (gia tri giu nguyen van dong
    do, nguoi goi nen bo khoa + CANH BAO: compose bao loi ca file, con gia tri co dau nhay la token / URL sai).

    Khong dung python-dotenv (B05i, thu dotenv_values(interpolate=False) 1.0.1): nhay khong dong chi log "line N"
    khong co TEN khoa, va nuot cac dong sau toi dau nhay ke tiep (mat khoa hop le); byte ngoai UTF-8 nem
    UnicodeDecodeError ca file; nhay kep giai ma \\n, \\t... khac compose -> gia tri token / mat khau co the doi."""
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        lines = f.read().splitlines()
    out, i = {}, 0
    while i < len(lines):
        s = lines[i].strip()
        i += 1
        if not s or s.startswith("#"):
            continue
        if s.startswith("export") and s[6:7] in (" ", "\t"):
            s = s[6:].lstrip()
        if "=" not in s:
            continue
        k, v = s.split("=", 1)
        k, v = k.strip(), v.strip()
        if v[:1] in ("'", '"'):
            q, body, j = v[0], v[1:], i
            val, closed = _unquote(body, q)
            while not closed and j < len(lines):
                body += "\n" + lines[j]
                j += 1
                val, closed = _unquote(body, q)
            if closed:
                v, i = val, j
            elif k and unclosed is not None:
                # Nhay khong dong toi cuoi file: giu nguyen dong nay (khong nuot phan con lai cua file), bao ten khoa
                unclosed.add(k)
                out[k] = v
                continue
        else:
            # ' #' / '\t#' = chu thich; '#' dinh lien (vd mat khau 'ab#c') la mot phan gia tri
            for sep in (" #", "\t#"):
                if sep in v:
                    v = v[:v.index(sep)].rstrip()
        if k:
            out[k] = v
            if unclosed is not None:
                unclosed.discard(k)  # khoa trung: dong sau hop le thang
    return out


def _json_dict(raw: str) -> bool:
    """Object JSON khong rong THEO DUNG ham chup_api doc (goi thang, khong chep lai): hai ban lech nhau thi job bao
    "nap" mot gia tri chup_api coi la rong."""
    return bool(chup_api._json_env({"v": raw}, "v"))


def step_env(dest: str, reader_env: str, out=print) -> dict:
    env = dict(os.environ)
    env["DW_BACKUP_DIR"] = os.path.abspath(dest)
    env["PYTHONUNBUFFERED"] = "1"  # log buoc dai (tai / nap) hien dan, khong don cuoi
    if reader_env and os.path.isfile(reader_env):
        opn = set()
        vals = read_env_file(reader_env, opn)
        # File nay chi de cap mat khau sun_reader: khoa khac (vd DW_BACKUP_DIR tuong doi / '/') ma lot vao se de len
        # cau hinh cua job -> bo qua, chi ghi TEN. Bien da dat san o moi truong (chay tay) duoc uu tien.
        extra = sorted(k for k in vals if k not in READER_KEYS)
        empty = sorted(k for k in vals if k in READER_KEYS and not vals[k])
        bad = sorted(k for k in vals if k in READER_KEYS and BAD_BYTE in vals[k])
        if bad:
            out("CANH BAO: %s: %s co byte ngoai UTF-8 — bo qua" % (reader_env, ", ".join(bad)))
        opn = sorted(k for k in opn if k in READER_KEYS)
        if opn:
            out("CANH BAO: %s: %s co nhay khong dong — bo qua" % (reader_env, ", ".join(opn)))
            bad += opn
        vals = {k: v for k, v in vals.items() if k in READER_KEYS and v and k not in bad}
        env.update({k: v for k, v in vals.items() if k not in os.environ})
        out("nap %s: %s" % (reader_env, ", ".join(sorted(vals)) or "(rong)"))
        if empty:
            # Mat khau rong = chua dat (build_core giu mat khau cu): noi ro thay vi bao "nap"
            out("CANH BAO: %s: %s rong — bo qua (build_core giu mat khau sun_reader cu)"
                % (reader_env, ", ".join(empty)))
        if extra:
            out("CANH BAO: %s co khoa khong duoc phep, bo qua: %s" % (reader_env, ", ".join(extra)))
    else:
        out("CANH BAO: khong co %s — build_core giu mat khau sun_reader cu" % reader_env)
    return env


def mes_step_env(env: dict, mes_env: str, out=print) -> tuple:
    """(env cho RIENG buoc chup_api, ly do hong hoac None). Chi lay MES_KEYS tu file, khoa khac (mat khau DB, khoa
    Groq... cua .env.docker) bo qua — chi ghi SO khoa bo, khong liet ke ca file backend. Gia tri khong bao gio in."""
    env = dict(env)
    # chup_api cung nhan MES_API_TOKEN thay EXTERNAL_API_TOKEN
    have = [k for k in MES_NEED if os.environ.get(k) or (k == "EXTERNAL_API_TOKEN" and os.environ.get("MES_API_TOKEN"))]
    if not mes_env or not os.path.isfile(mes_env):
        if len(have) == len(MES_NEED):
            out("CANH BAO: khong co file env MES %s — dung %s co san trong moi truong" % (mes_env, ", ".join(have)))
            return env, None
        return env, "KET QUA: KHONG CHUP — khong co file env MES %s (--env-mes); cron khong co %s" % (
            mes_env, ", ".join(k for k in MES_NEED if k not in have))
    try:
        opn = set()
        vals = read_env_file(mes_env, opn)
    except (OSError, UnicodeDecodeError) as e:
        return env, "KET QUA: KHONG CHUP — khong doc duoc file env MES %s: %s" % (mes_env, type(e).__name__)
    extra = sum(1 for k in vals if k not in MES_KEYS)
    vals = {k: v for k, v in vals.items() if k in MES_KEYS and v}
    warn = []
    for k in sorted(vals):
        if BAD_BYTE in vals[k]:
            warn.append("%s co byte ngoai UTF-8 — bo qua" % k)
            del vals[k]
        elif k in opn:
            # Gia tri con dau nhay mo = token / URL sai: bo, chup_api bao thieu cau hinh thay vi goi MES voi rac
            warn.append("%s co nhay khong dong — bo qua" % k)
            del vals[k]
    if "MES_FACTORY_BASE_URLS" in vals and not _json_dict(vals["MES_FACTORY_BASE_URLS"]):
        # Khong bao "nap" mot gia tri chup_api se coi la rong -> nguoi doc log tuong URL da co
        warn.append("MES_FACTORY_BASE_URLS khong phai JSON hop le (object) — bo qua")
        del vals["MES_FACTORY_BASE_URLS"]
    # Bien dat san o moi truong (chay tay) uu tien hon file; bien RONG coi nhu khong co. Token la MOT gia tri
    # (chup_api doc EXTERNAL_API_TOKEN roi MES_API_TOKEN): moi truong co bat ky khoa token nao -> khong lay token file
    env_tok = bool(os.environ.get("EXTERNAL_API_TOKEN") or os.environ.get("MES_API_TOKEN"))
    skip = [k for k in vals if os.environ.get(k) or (k == "EXTERNAL_API_TOKEN" and env_tok)]
    vals = {k: v for k, v in vals.items() if k not in skip}
    env.update(vals)
    out("nap %s cho chup_api: %s%s%s" % (mes_env, ", ".join(sorted(vals)) or "(rong)",
                                           " (moi truong thang: %s)" % ", ".join(sorted(skip)) if skip else "",
                                           " (bo qua %d khoa khac)" % extra if extra else ""))
    for w in warn:
        out("CANH BAO: %s: %s" % (mes_env, w))
    lack = [k for k in MES_NEED if not (env.get(k) or (k == "EXTERNAL_API_TOKEN" and env.get("MES_API_TOKEN")))]
    if lack:
        out("CANH BAO: %s thieu %s — chup_api se bao thieu cau hinh" % (mes_env, ", ".join(lack)))
    return env, None


def commit_of(path: str = BACKEND) -> str:
    try:
        sha = subprocess.run(["git", "-C", path, "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                             timeout=30).stdout.strip()
        dirty = subprocess.run(["git", "-C", path, "status", "--porcelain", "--untracked-files=no"],
                               capture_output=True, text=True, timeout=30).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "?"
    return (sha or "?") + (" (co sua chua commit)" if dirty else "")


# ----------------------------------------------------------------------------- mot buoc
def _last_result(text: str) -> str:
    """Dong KET QUA (hoac KIEM: cua --check) cuoi cung cua buoc."""
    hit = ""
    for ln in text.splitlines():
        if "KET QUA:" in ln:
            hit = ln[ln.index("KET QUA:"):]
        elif "KIEM:" in ln:
            hit = ln[ln.index("KIEM:"):]
    return hit.strip()[:600]


def _kg_quality(text: str):
    """B42: dict JSON cua dong KG_QUALITY: cuoi cung trong log buoc build_sun_core --check (None khi khong co / hong —
    bao cao ghi "khong co so do" chu khong doan)."""
    hit = None
    for ln in text.splitlines():
        if KG_QUALITY_TAG in ln:
            hit = ln[ln.index(KG_QUALITY_TAG) + len(KG_QUALITY_TAG):]
    if hit is None:
        return None
    try:
        q = json.loads(hit)
    except ValueError:
        return None
    # Sai dang ma van luu vao jsonl thi moi bao cao cac dem sau deu nem loi -> chan ngay tu luc doc
    return q if _kg_shape_ok(q) else None


def _kg_num(v) -> bool:
    # json.loads nhan NaN/Infinity/1e400 -> so khong huu han coi la sai dang, khong de lot vao jsonl lam moc dem sau
    # int > ~1.8e308 (json.loads tra int, khong phai float): math.isfinite nem OverflowError -> job dem chet;
    # coi la sai dang vi cac buoc sau (ty le %, so sanh) deu doi ra float
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return False
    try:
        return math.isfinite(float(v))
    except OverflowError:
        return False


def _kg_pair(v) -> bool:
    return isinstance(v, (list, tuple)) and len(v) >= 2 and _kg_num(v[0]) and _kg_num(v[1])


def _kg_shape_ok(q) -> bool:
    """Dung dang ma _kg_tot / _kg_quality_lines doc: nut{fac:{loai:so}}, canh/mo_coi{fac:{k:[so, so]}},
    bom{fac:[so, so]}, trung_tam[[...]]. Thieu khoa = rong (ban cu chua in du); co khoa ma sai kieu = hong."""
    if not isinstance(q, dict):
        return False
    for key, leaf in (("nut", _kg_num), ("canh", _kg_pair), ("mo_coi", _kg_pair)):
        v = q.get(key)
        if v is None:
            continue
        if not isinstance(v, dict):
            return False
        for per in v.values():
            if not isinstance(per, dict) or not all(leaf(x) for x in per.values()):
                return False
    bom = q.get("bom")
    if bom is not None and (not isinstance(bom, dict) or not all(_kg_pair(x) for x in bom.values())):
        return False
    tt = q.get("trung_tam")
    if tt is not None and (not isinstance(tt, list) or not all(isinstance(r, (list, tuple)) for r in tt)):
        return False
    # bac (phan tu thu 4) NaN/Infinity lot qua thi bang "Nut trung tam" in "nan" khong canh bao
    if tt is not None and not all(len(r) < 4 or _kg_num(r[3]) for r in tt):
        return False
    return True


def _cb_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


_CB_MUC_KEYS = ("line_code", "chi_so", "don_vi", "gia_tri", "trung_vi_nen", "diem", "huong", "ghi_chu", "loai",
                "ghi_chu_loai")


def _cb_shape_ok(q) -> bool:
    """Dung dang bat_thuong.canh_bao / chay_canh_bao in ra. Kiem ca so dem khop danh sach (so == len(muc), tong ==
    tong so): khong tinh lai so, chi tu choi ban tu mau thuan — khong chac thi bao "khong co so do" con hon in sai."""
    if not isinstance(q, dict) or not _cb_int(q.get("tong")) or not isinstance(q.get("nha_may"), dict):
        return False
    if not isinstance(q.get("nguong"), str):
        return False
    ngay = q.get("ngay")
    if ngay is None:
        return q["tong"] == 0 and not q["nha_may"]
    if not isinstance(ngay, str) or not ngay:
        return False
    tong = 0
    for fac, v in q["nha_may"].items():
        if not isinstance(v, dict) or not _cb_int(v.get("so")) or not isinstance(v.get("muc"), list):
            return False
        if not isinstance(v.get("thong_diep", ""), str) or v["so"] != len(v["muc"]):
            return False
        for m in v["muc"]:
            if not isinstance(m, dict) or not all(isinstance(m.get(k, ""), str) for k in _CB_MUC_KEYS):
                return False
        tong += v["so"]
    return tong == q["tong"]


def _canh_bao(text: str):
    """(dict, None) khi doan log co dong CANH_BAO_SANG: dung dang; (None, ly do) khi khong. Lay dong CUOI (cung quy
    uoc _kg_quality)."""
    hit = None
    for ln in text.splitlines():
        if CANH_BAO_TAG in ln:
            hit = ln[ln.index(CANH_BAO_TAG) + len(CANH_BAO_TAG):]
    if hit is None:
        return None, "khong co dong %s" % CANH_BAO_TAG
    try:
        q = json.loads(hit)
    except (ValueError, RecursionError):
        return None, "dong %s khong phai JSON" % CANH_BAO_TAG
    if not _cb_shape_ok(q):
        return None, "dong %s sai dang" % CANH_BAO_TAG
    return q, None


def run_step(cmd: list, env: dict, log_path: str, lock: str, token, timeout=None) -> tuple:
    """(ma thoat, dong KET QUA). stdout+stderr noi thang vao log (khong qua pipe: buoc in nhieu khong bi treo).
    `timeout` None = STEP_TIMEOUT (doc luc goi de test doi duoc)."""
    timeout = STEP_TIMEOUT if timeout is None else timeout
    start = os.path.getsize(log_path) if os.path.exists(log_path) else 0
    with open(log_path, "ab") as lf:
        try:
            p = subprocess.Popen(cmd, cwd=BACKEND, env=env, stdin=subprocess.DEVNULL, stdout=lf,
                                 stderr=subprocess.STDOUT)
        except OSError as e:
            lf.write(("khong chay duoc %s: %s\n" % (cmd, e)).encode("utf-8"))
            return 127, "khong chay duoc: %s" % e
        t0 = time.time()
        rc = None
        while rc is None:
            try:
                rc = p.wait(timeout=HEARTBEAT)
            except subprocess.TimeoutExpired:
                _touch(lock, token)
                if time.time() - t0 > timeout:
                    p.kill()
                    rc = p.wait()
                    lf.write(("QUA GIO %d s — da dung buoc\n" % timeout).encode("utf-8"))
    with open(log_path, "rb") as f:
        f.seek(start)
        text = f.read().decode("utf-8", errors="replace")
    return rc, _last_result(text)


def _load_info(dest: str, since: str) -> dict:
    """analyze_secs cua DB nap trong buoc nay + reloaded cua lan nap nay (load_manifest.json)."""
    lm = lr.read_load_manifest(dest)
    ana = {db: r.get("analyze_secs") for db, r in lm["dbs"].items()
           if str(r.get("finished_at") or "") >= since and r.get("analyze_secs") is not None}
    last = lm.get("last_run") if isinstance(lm.get("last_run"), dict) else {}
    fresh = str(last.get("at") or "") >= since
    return {"analyze_secs": ana, "reloaded": list(last.get("reloaded") or []) if fresh else None,
            "nguon": last.get("sources") if fresh else None}


def _backup_names(dest: str) -> dict:
    files = drive_fetch.read_manifest(dest).get("files") or {}
    return {s: e.get("name") for s, e in files.items() if isinstance(e, dict) and e.get("complete") is True}


def _fetch_partial(dest: str, since: str):
    """drive_fetch ma EXIT_MOT_PHAN: {"du": [nguon], "hong": {nguon: loi}} tu last_run cua drive_manifest (chi lan
    chay nay: at >= since). None khi khong doc duoc / khong thuc su mot phan -> job coi nhu hong, dung."""
    last = drive_fetch.read_manifest(dest).get("last_run")
    if not isinstance(last, dict) or str(last.get("at") or "") < since:
        return None
    srcs = last.get("sources") if isinstance(last.get("sources"), dict) else {}
    errs = last.get("errors") if isinstance(last.get("errors"), dict) else {}
    du = [s for s in lr.LIVE if srcs.get(s) in drive_fetch.OK_STATES]
    hong = {s: str(errs.get(s) or srcs.get(s)) for s in srcs if s in lr.LIVE and s not in du}
    if not du or not hong:
        return None
    return {"du": du, "hong": hong}


def _nguon(dest: str, partial) -> dict:
    """Ban raw moi nhat da nap OK cua tung nha may (load_manifest) + ban do moi hay cu vi tai hong: nguoi doc bao cao
    phai biet sun_core dem nay dung du lieu ngay nao cua moi nha may."""
    dbs = lr.read_load_manifest(dest)["dbs"]
    files = drive_fetch.read_manifest(dest).get("files") or {}
    hong = (partial or {}).get("hong") or {}
    out = {}
    for src in lr.LIVE:
        names = [n for n, r in dbs.items() if r.get("status") == "ok"
                 and (lr.parse_raw(n) or ("", "", "x"))[::2] == (src.lower(), "")]
        db = max(names, key=lambda n: lr.parse_raw(n)[1]) if names else None
        entry = files.get(src) if isinstance(files.get(src), dict) else {}
        name = entry.get("name") if isinstance(entry.get("name"), str) else None
        # "moi nhat" CHI khi DB dang dung la DB cua ban moi nhat trong drive_manifest va ban do da nap OK: ca hai
        # nha may tai hong (ma 1) hay load_raw hong sau ma 6 van de DB cu -> khong duoc ghi la moi nhat
        want = lr.db_name(src, name) if name else None
        if db and want == db:
            out[src] = {"db": db, "ban": "moi nhat", "ly_do": None}
            continue
        why = hong.get(src) or (entry.get("error") if isinstance(entry.get("error"), str) else None)
        tai_hong = bool(why)
        if not why:
            why = ("chua nap %s" % name) if name else "khong co trong drive_manifest"
        out[src] = {"db": db, "ban": "cu", "ly_do": why, "tai_hong": tai_hong}
    return out


def _nguon_text(nguon: dict) -> str:
    parts = []
    for src, v in sorted((nguon or {}).items(), key=lambda kv: list(lr.LIVE).index(kv[0]) if kv[0] in lr.LIVE else 9):
        if not isinstance(v, dict):
            continue
        if v.get("ly_do"):
            parts.append("%s %s (BẢN CŨ — %s%s)" % (src, v.get("db") or "-",
                                                    "tải hỏng: " if v.get("tai_hong", True) else "", v["ly_do"]))
        else:
            parts.append("%s %s (bản mới nhất Drive)" % (src, v.get("db") or "-"))
    return "; ".join(parts)


def _now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


# ----------------------------------------------------------------------------- job
def run(log_dir: str = DEFAULT_LOG_DIR, dest=None, chup=None, reader_env: str = DEFAULT_READER_ENV,
        python=None, steps=STEPS, nights: int = REPORT_NIGHTS, out=print, now=None, mes_env=None) -> int:
    """`chup`: True = chup MES, False = khong, None = chi Chu nhat gio VN (chu san pham duyet 26/09: chup moi tuan,
    check_api moi dem tren lan chup moi nhat). `now` (datetime co mui gio) de test. `mes_env`: file KEY=VALUE cap
    MES_KEYS cho RIENG chup_api (main() mac dinh DEFAULT_MES_ENV); None = khong nap (chup_api chi thay os.environ)."""
    log_dir = os.path.abspath(log_dir)
    os.makedirs(log_dir, exist_ok=True)
    vn = (now or dt.datetime.now(VN)).astimezone(VN)
    lock = os.path.join(log_dir, LOCK_NAME)
    token = acquire_lock(lock, out)
    st = {"ngay": vn.date().isoformat(), "bat_dau": _now_vn(), "ket_thuc": None, "ket_qua": KQ_RUN,
          "buoc_dang": None, "buoc_hong": None, "thong_diep": None, "ma": None, "commit": commit_of(),
          "backup_moi": None, "file_moi": [], "run": None}
    if not token:
        msg = "job dem khac dang giu %s (%s)" % (lock, lr._read_lock(lock))
        out("KET QUA: KHONG CHAY — " + msg)
        # KHONG dong toi trang-thai.json / bao-cao.md: chung la cua job dang giu khoa (ghi de -> /loop bao HONG gia
        # suot nhieu phut). Chi ghi lan bi khoa vao file rieng + log ngay; job chet ma khoa dung yen thi --trang-thai
        # tu thay qua DANG CHAY + khoa cu.
        rec = {"luc": _now_vn(), "ngay": st["ngay"], "ma": EXIT_LOCKED, "commit": st["commit"],
               "thong_diep": "KHONG CHAY — " + msg}
        try:
            _write_atomic(os.path.join(log_dir, LOCKED_NAME), json.dumps(rec, ensure_ascii=False, indent=2) + "\n")
            with open(os.path.join(log_dir, st["ngay"] + ".log"), "a", encoding="utf-8") as lf:
                lf.write("\n===== job_dem BI KHOA %s — %s\n" % (rec["luc"], rec["thong_diep"]))
        except OSError as e:
            out("CANH BAO: khong ghi duoc lan bi khoa: %s" % e)
        return EXIT_LOCKED
    try:
        _write_status(log_dir, st, out)
        return _run_locked(log_dir, lock, token, dest, chup, reader_env, python, steps, out, vn, st, mes_env)
    except BaseException as e:
        # Loi Python giua chung (dia day, file env hong, Ctrl-C): trang thai van phai noi HONG o buoc nao
        st.update(ket_qua=KQ_HONG, buoc_hong=st.get("buoc_dang") or "khoi dong", ma=EXIT_STEP,
                  thong_diep=("loi %s: %s" % (type(e).__name__, e)).replace("\n", " ")[:600])
        raise
    finally:
        st["ket_thuc"] = _now_vn()
        if st["ket_qua"] == KQ_RUN:
            st.update(ket_qua=KQ_HONG, buoc_hong=st.get("buoc_dang") or "khoi dong", ma=EXIT_STEP,
                      thong_diep="ket thuc khong ro ket qua")
        _finish(log_dir, st, nights, out)
        release_lock(lock, token)


def _run_locked(log_dir, lock, token, dest, chup, reader_env, python, steps, out, vn, status, mes_env=None) -> int:
    dest = os.path.abspath(dest or drive_fetch.default_dest())
    python = os.path.abspath(python or sys.executable)
    day = vn.date().isoformat()
    if chup is None:
        chup, why_skip = vn.weekday() == SUNDAY, "khong phai Chu nhat gio VN — chup MES moi tuan"
    else:
        why_skip = "--bo-chup"
    log_path = os.path.join(log_dir, day + ".log")
    jsonl = os.path.join(log_dir, day + ".jsonl")
    # Mili giay: hai lan chay trong cung mot giay (chay lai ngay sau hong) khong duoc gop thanh mot muc bao cao
    run_id = dt.datetime.now().isoformat(timespec="milliseconds")
    commit = status["commit"]
    status["run"] = run_id
    env = step_env(dest, reader_env, out)
    with open(log_path, "a", encoding="utf-8") as lf:
        lf.write("\n===== job_dem %s | commit %s | python %s | DW_BACKUP_DIR=%s%s\n"
                 % (run_id, commit, python, dest, "" if chup else " | bo chup: " + why_skip))
    out("job_dem %s: commit %s, log %s" % (run_id, commit, log_path))

    def emit(rec):
        rec = dict({"run": run_id, "commit": commit}, **rec)
        with open(jsonl, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    before = _backup_names(dest)
    failed, done, partial, more = None, 0, None, []
    kg_warn, cb_warn = [], []
    for i, st in enumerate(steps, 1):
        if not chup and st.module == CHUP:
            emit({"so": i, "buoc": st.name, "bo_qua": True, "ket_qua": why_skip})
            out("[%d/%d] %s: BO QUA (%s)" % (i, len(steps), st.name, why_skip))
            continue
        start, t0 = _now(), time.time()
        status["buoc_dang"] = "%d %s" % (i, st.name)
        _write_status(log_dir, status, out)
        with open(log_path, "a", encoding="utf-8") as lf:
            lf.write("----- [%d/%d] %s bat dau %s\n" % (i, len(steps), st.name, start))
        args = [a.format(log_dir=log_dir, day=day) for a in st.args]
        if partial and st.module in ("load_raw", "load_eq") and not st.args:
            # Chi nap nha may tai du: nha may hong giu DB raw cu (load_raw bo_qua no se bao CO LOI va dung job).
            # --check / build_core / build_sun_core van chay ca hai: DB moi nhat cua nha may hong la ban cu, con dung.
            # load_eq (B30c) cung vay: nha may hong giu eq cu (cung ngay voi DB raw cu cua no)
            args += [x for s in partial["du"] for x in ("--source", s)]
        step_e, why = env, None
        if st.module == CHUP and mes_env is not None:
            # Doc file luc toi buoc (khong phai Chu nhat thi khong dung toi); khoa MES khong lot sang buoc khac
            step_e, why = mes_step_env(env, mes_env, out)
        if why:
            # Khong goi chup_api: chac chan ma 2 ma ly do "thieu cau hinh" cua no khong noi thieu FILE nao
            with open(log_path, "a", encoding="utf-8") as lf:
                lf.write(why + "\n")
            rc, line = EXIT_CONFIG, why
        else:
            pos = os.path.getsize(log_path)
            if st.name in BUOC_TUY_CHON:
                tmo = LUOC_DO_TIMEOUT if st.name == LUOC_DO_STEP else CANH_BAO_TIMEOUT
            else:
                tmo = STEP_TIMEOUT + (FETCH_TIMEOUT_THEM if st.module == "drive_fetch" else 0)
            rc, line = run_step([python, "-m", "app.dw." + st.module] + args, step_e, log_path, lock, token, tmo)
        rec = {"so": i, "buoc": st.name, "bat_dau": start, "ket_thuc": _now(), "giay": round(time.time() - t0, 1),
               "ma": rc, "ket_qua": line}
        if st.name in BUOC_TUY_CHON:
            # B12b: moi loi cua buoc tuy chon (ke ca loi doc log / bug parse) chi thanh mot dong canh bao — dem khong
            # duoc HONG hay dung truoc don_dep vi canh bao sang
            why_cb = None
            try:
                with open(log_path, "rb") as f:
                    f.seek(pos)
                    seg = f.read().decode("utf-8", errors="replace")
                if "QUA GIO %d s" % tmo in seg:
                    why_cb = "qua gio %d s" % tmo
                elif rc != 0:
                    why_cb = "ma %s — %s" % (rc, line or "(khong co KET QUA)")
                elif st.name == LUOC_DO_STEP:
                    pass  # ma 0 = luoc do khong doi (hoac chua co ban truoc); khong co dong CANH_BAO_SANG
                else:
                    cb, why_cb = _canh_bao(seg)
                    if cb is not None:
                        rec["canh_bao_sang"] = cb
            except Exception as e:  # noqa: BLE001 — buoc tuy chon: khong loi nao duoc lam chet job
                why_cb = "loi doc ket qua (%s: %s)" % (type(e).__name__, e)
            if why_cb:
                rec["canh_bao_sang_loi"] = why_cb[:300]
                cb_warn.append("canh bao sang: " + why_cb[:300])
            emit(rec)
            out("[%d/%d] %s: ma %s, %.0f s — %s" % (i, len(steps), st.name, rc, rec["giay"],
                                                    ("TUY CHON HONG: " + why_cb) if why_cb else (line or "co so do")))
            _touch(lock, token)
            if not why_cb:
                done += 1
            continue
        if st.name == KG_Q_STEP and not why:
            # B42: doc lai doan log cua buoc (run_step chi tra dong KET QUA/KIEM) de lay dong KG_QUALITY
            with open(log_path, "rb") as f:
                f.seek(pos)
                seg = f.read().decode("utf-8", errors="replace")
            q = _kg_quality(seg)
            if q is not None:
                rec["kg_quality"] = q
                kg_warn = kg_quality_warn(q, _prev_kg_quality(log_dir, run_id))
            elif KG_QUALITY_TAG in seg:
                # co in dong so do ma JSON hong / sai dang: bao ro, khong im lang coi nhu "khong co so do"
                kg_warn = ["dong %s hong hoac sai dang — khong luu so do dem nay (xem log)" % KG_QUALITY_TAG]
        if st.module == "load_raw" and not st.args:
            rec.update(_load_info(dest, start))
        if st.module == "drive_fetch":
            after = _backup_names(dest)
            rec["tai_moi"] = sorted(n for s, n in after.items() if n and before.get(s) != n)
            if rc == EXIT_MOT_PHAN:
                partial = _fetch_partial(dest, start)
                if partial:
                    rec["mot_phan"] = partial
        emit(rec)
        out("[%d/%d] %s: ma %s, %.0f s — %s" % (i, len(steps), st.name, rc, rec["giay"], line or "(khong co KET QUA)"))
        _touch(lock, token)
        if partial and st.module == "drive_fetch":
            # Mot nha may tai hong khong chan nha may kia (B05j): di tiep, cuoi lan chay van HONG (mot phan)
            out("  -> %s: nap/dung tiep %s; %s giu ban cu" % (MOT_PHAN, ", ".join(partial["du"]),
                                                               ", ".join(sorted(partial["hong"]))))
            done += 1
            continue
        if rc != 0:
            if failed is None:
                failed = rec
            else:
                more.append("%d %s" % (i, st.name))
            if st.name in BUOC_KHO:
                break
            continue
        done += 1

    after = _backup_names(dest)
    new = sorted(n for s, n in after.items() if n and before.get(s) != n)
    warn = []
    try:
        free_gb = shutil.disk_usage(dest).free / 1e9
    except OSError:
        free_gb = None
    if free_gb is not None and free_gb < DISK_WARN_GB:
        warn.append("dia trong %.1f GB < %d GB" % (free_gb, DISK_WARN_GB))
    if not new:
        warn.append("khong co backup moi (van %s)" % (", ".join(sorted(n for n in after.values() if n)) or "-"))
    # B42: graph tut so voi dem truoc -> vao canh bao chung (trang-thai.json dieu phoi doc moi luot), khong lam dem HONG
    warn += ["graph: " + w for w in kg_warn]
    warn += cb_warn
    nguon = _nguon(dest, partial)
    hong_mp = None
    if partial:
        hong_mp = "%s — %s tai hong, giu ban cu: %s" % (
            MOT_PHAN, ", ".join(sorted(partial["hong"])),
            "; ".join("%s: %s" % (s, e) for s, e in sorted(partial["hong"].items())))
    total = {"so": 0, "buoc": "(tong)", "ket_thuc": _now(), "ma": EXIT_STEP if failed or partial else EXIT_OK,
             "xong": done, "hong": failed["buoc"] if failed else ("drive_fetch (%s)" % MOT_PHAN if partial else None),
             "bo_chup": not chup, "dia_trong_gb": round(free_gb, 1) if free_gb is not None else None,
             "backup_moi": new, "canh_bao": warn, "nguon": nguon}
    if partial:
        total["mot_phan"] = partial
    if more:
        total["hong_them"] = more
    emit(total)
    status.update(backup_moi=bool(new), file_moi=new, nguon=nguon)
    tail = (" | CANH BAO: " + "; ".join(warn)) if warn else ""
    if failed:
        also = " | cung hong: " + ", ".join(more) if more else ""
        status.update(ket_qua=KQ_HONG, buoc_hong="%d %s" % (failed["so"], failed["buoc"]), ma=EXIT_STEP,
                      thong_diep=("ma %s — %s%s%s" % (failed["ma"], failed["ket_qua"] or "(khong co KET QUA)",
                                                       " | " + hong_mp if hong_mp else "", also))[:600])
        out("KET QUA: HONG o buoc %d %s (ma %s) — %s%s%s%s" % (failed["so"], failed["buoc"], failed["ma"],
                                                            failed["ket_qua"] or "-",
                                                            " | " + hong_mp if hong_mp else "", also, tail))
        return EXIT_STEP
    if partial:
        # Nha may du da nap/dung xong nhung dem nay van HONG: dieu phoi phai bao chu san pham nha may nao cu
        msg = "%s | du %d buoc, nguon: %s%s" % (hong_mp, done, _nguon_text(nguon), tail)
        status.update(ket_qua=KQ_HONG, buoc_dang=None, buoc_hong="1 drive_fetch (%s)" % MOT_PHAN, ma=EXIT_STEP,
                      thong_diep=msg[:600])
        out("KET QUA: HONG MOT PHAN — " + msg)
        return EXIT_STEP
    # Owner 17/11 (GS E397): keep one raw copy. load_raw still keeps DW_KEEP copies while loading, so the
    # previous copy is dropped only here, after every step of this night passed on the new copy. A failed
    # drop is a warning, never a failed night (the warehouse is already built and checked).
    with open(log_path, "a", encoding="utf-8") as lf:
        lf.write("----- keep_newest_only bat dau %s\n" % _now())
    rc_keep, line_keep = run_step([python, "-m", "app.dw.load_raw", "--keep-newest-only"], env, log_path, lock,
                                  token)
    emit({"buoc": "load_raw --keep-newest-only", "ket_thuc": _now(), "ma": rc_keep, "ket_qua": line_keep})
    out("keep_newest_only: ma %s — %s" % (rc_keep, line_keep or "(khong co KET QUA)"))
    if rc_keep != 0:
        warn.append("giu 1 ban raw: ma %s — %s" % (rc_keep, line_keep or "(khong co KET QUA)"))
        tail = " | CANH BAO: " + "; ".join(warn)
    status.update(ket_qua=KQ_DAT, buoc_dang=None, ma=EXIT_OK,
                  thong_diep="DU %d buoc%s%s" % (done, "" if chup else " (bo chup)", tail))
    out("KET QUA: DU %d buoc%s%s" % (done, "" if chup else " (bo chup)", tail))
    return EXIT_OK


# ----------------------------------------------------------------------------- trang thai (dieu phoi doc)
def _now_vn() -> str:
    return dt.datetime.now(VN).isoformat(timespec="seconds")


def _write_atomic(path: str, text: str) -> None:
    """tmp rieng (mkstemp) + os.replace: nguoi doc khong bao gio thay file do dang; job bi khoa ghi cung luc voi job
    dang chay khong dung chung ten tmp."""
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix="." + os.path.basename(path) + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, 0o644)  # mkstemp tao 0600; bao cao cho nguoi doc nhu file thuong
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)  # tmp do chinh ham nay vua tao bang mkstemp
        except OSError:
            pass
        raise


def _write_status(log_dir: str, st: dict, out=print) -> None:
    try:
        _write_atomic(os.path.join(log_dir, STATUS_NAME), json.dumps(st, ensure_ascii=False, indent=2) + "\n")
    except OSError as e:
        out("CANH BAO: khong viet duoc %s: %s" % (STATUS_NAME, e))


def _finish(log_dir: str, st: dict, nights: int, out=print) -> None:
    _write_status(log_dir, st, out)
    try:
        write_report(log_dir, nights)
    except OSError as e:
        out("CANH BAO: khong viet duoc %s: %s" % (REPORT_NAME, e))


def status_line(st: dict) -> str:
    """Mot dong: `DAT` / `HONG — <buoc>: <ly do>` / `KHONG CO BACKUP MOI` (/ `DANG CHAY — <buoc>`)."""
    kq = st.get("ket_qua")
    if kq == KQ_HONG:
        line = "HONG — %s: %s" % (st.get("buoc_hong") or "?", st.get("thong_diep") or "-")
    elif kq == KQ_RUN:
        line = "DANG CHAY — buoc %s" % (st.get("buoc_dang") or "khoi dong")
    elif kq == KQ_DAT:
        line = KQ_DAT if st.get("backup_moi") else "KHONG CO BACKUP MOI"
    else:
        line = "KHONG RO — ket_qua %r" % (kq,)
    return " ".join(str(line).split())


def read_status(log_dir: str):
    try:
        with open(os.path.join(log_dir, STATUS_NAME), "r", encoding="utf-8") as f:
            st = json.load(f)
    except (OSError, ValueError):
        return None
    return st if isinstance(st, dict) else None


def trang_thai(log_dir: str = DEFAULT_LOG_DIR, now=None, out=print) -> int:
    """Mot dong tom tat cho dieu phoi (/loop). Ma: 0 DAT (hoac dang chay that), 1 HONG, 4 qua STALE_HOURS gio chua
    chay, 5 khong co / khong doc duoc trang-thai.json."""
    log_dir = os.path.abspath(log_dir)
    path = os.path.join(log_dir, STATUS_NAME)
    st = read_status(log_dir)
    try:
        start = dt.datetime.fromisoformat(str((st or {}).get("bat_dau")))
    except ValueError:
        start = None
    if st is None or start is None or st.get("ket_qua") not in (KQ_DAT, KQ_HONG, KQ_RUN):
        out("KHONG CO TRANG THAI — %s thieu / hong / sai dang" % path)
        return EXIT_NO_STATUS
    if start.tzinfo is None:
        start = start.replace(tzinfo=VN)
    now = (now or dt.datetime.now(VN)).astimezone(VN)
    when = "dem %s, bat dau %s, commit %s" % (st.get("ngay"), st.get("bat_dau"), st.get("commit"))
    if st["ket_qua"] == KQ_RUN:
        # Job con song lam moi khoa moi HEARTBEAT giay; khoa dung yen = tien trinh job da chet (SIGKILL / tat may)
        age = _age(os.path.join(log_dir, LOCK_NAME))
        if age is not None and age < DEAD_BEATS * HEARTBEAT:
            out("%s | %s" % (status_line(st), when))
            return EXIT_OK
    if now - start > dt.timedelta(hours=STALE_HOURS):
        out("QUA %d GIO CHUA CHAY — lan cuoi: %s | %s" % (STALE_HOURS, status_line(st), when))
        return EXIT_STALE
    if st["ket_qua"] == KQ_RUN:
        out("HONG — %s: job chet giua chung (khoa khong con duoc lam moi) | %s" % (st.get("buoc_dang") or "khoi dong",
                                                                                   when))
        return EXIT_STEP
    out("%s | %s" % (status_line(st), when))
    return EXIT_STEP if st["ket_qua"] == KQ_HONG else EXIT_OK


# ----------------------------------------------------------------------------- bao cao
def _read_jsonl(path: str) -> list:
    out = []
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for ln in f:
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if isinstance(r, dict):
                out.append(r)
    return out


# ----------------------------------------------------------------------------- B42: chat luong graph
def _prev_kg_quality(log_dir: str, run_id: str):
    """So do graph cua lan chay gan nhat TRUOC `run_id` co so do (bat ke dem do DU hay HONG o buoc sau). Doc moi
    <ngay>.jsonl cua log_dir: dem truoc co the cach vai ngay neu job lo dem."""
    best = None
    try:
        names = sorted(n for n in os.listdir(log_dir) if n.endswith(".jsonl"))
    except OSError:
        return None
    for name in names:
        for r in _read_jsonl(os.path.join(log_dir, name)):
            rid = str(r.get("run") or "")
            if _kg_shape_ok(r.get("kg_quality")) and rid < str(run_id) and (best is None or rid > best[0]):
                best = (rid, r["kg_quality"])
    return best[1] if best else None


def _kg_tot(q: dict) -> dict:
    """{nha may: (nut, canh, % mo coi, % canh co ngay, % vat tu trong bom_con)} — ty le None khi mau so 0."""
    def pct(a, b):
        return 100.0 * a / b if b else None
    out = {}
    facs = set(q.get("nut") or {}) | set(q.get("canh") or {})
    for fac in facs:
        nut = sum((q.get("nut") or {}).get(fac, {}).values())
        canh = (q.get("canh") or {}).get(fac, {}).values()
        mc = (q.get("mo_coi") or {}).get(fac, {}).values()
        bom = (q.get("bom") or {}).get(fac) or [0, 0]
        out[fac] = (nut, sum(c[0] for c in canh), pct(sum(m[1] for m in mc), sum(m[0] for m in mc)),
                    pct(sum(c[1] for c in canh), sum(c[0] for c in canh)), pct(bom[1], bom[0]))
    return out


# Loi co the gap khi so do sai dang (jsonl cu, ban build_sun_core khac) — bat de job/bao cao khong chet
# OverflowError: "%d" % inf (so vo han lot qua jsonl cu) — khong de lam chet job
_KG_ERR = (TypeError, ValueError, AttributeError, IndexError, KeyError, OverflowError)


def kg_quality_warn(cur: dict, prev) -> list:
    """Canh bao khi graph dem nay xau hon dem truoc qua nguong (KG_Q_COUNT_DROP_WARN / KG_Q_PCT_WARN). Khong co dem
    truoc -> khong canh bao (chua co moc so). So do sai dang -> mot dong canh bao noi ro, khong nem."""
    try:
        return _kg_quality_warn(cur, prev)
    except _KG_ERR as e:
        return ["so do KG_QUALITY sai dang, khong so sanh duoc voi dem truoc (%s: %s)" % (type(e).__name__, e)]


def _kg_quality_warn(cur: dict, prev) -> list:
    if not isinstance(prev, dict):
        return []
    a, b = _kg_tot(cur), _kg_tot(prev)
    out = []
    for fac in sorted(b):
        if fac not in a:
            out.append("%s mat het nut/canh (dem truoc %d nut, %d canh)" % (fac, b[fac][0], b[fac][1]))
            continue
        for k, what in ((0, "nut"), (1, "canh")):
            if b[fac][k] and (b[fac][k] - a[fac][k]) > KG_Q_COUNT_DROP_WARN * b[fac][k]:
                out.append("%s so %s giam %d -> %d (> %.0f%%)" % (fac, what, b[fac][k], a[fac][k],
                                                                   100 * KG_Q_COUNT_DROP_WARN))
        # (chi so, ten, +1 = tang la xau)
        for k, what, sign in ((2, "% nut mo coi", 1), (3, "% canh co ngay", -1), (4, "% vat tu trong bom_con", -1)):
            x, y = a[fac][k], b[fac][k]
            # round: tang dung 2 diem tren float ra 2,0000000000000004 — khong duoc tinh la vuot nguong
            if x is not None and y is not None and round(sign * (x - y), 6) > KG_Q_PCT_WARN:
                out.append("%s %s %.1f -> %.1f (xau hon > %.0f diem)" % (fac, what, y, x, KG_Q_PCT_WARN))
    return out


def _vn_int(n) -> str:
    return "{:,}".format(n).replace(",", ".")


def _vn_pct(p) -> str:
    return "-" if p is None else ("%.1f%%" % p).replace(".", ",")


def _delta(x, y, pct=False) -> str:
    if y is None or x is None:
        return ""
    d = x - y
    if pct:
        return " (%s%s)" % ("+" if d >= 0 else "", ("%.1f" % d).replace(".", ","))
    return " (%s%s)" % ("+" if d >= 0 else "-", _vn_int(abs(d)))


def _kg_quality_lines(q: dict, prev) -> list:
    """Muc "Chat luong graph" cua mot lan chay; so trong ngoac la thay doi so voi lan chay truoc co so do. So do sai
    dang -> ghi ro trong bao cao thay vi lam hong ca bao-cao.md."""
    try:
        return _kg_quality_lines_raw(q, prev)
    except _KG_ERR as e:
        return ["### Chất lượng graph (`build_sun_core --check`)", "",
                "- **CANH BAO graph**: số đo `%s` sai dạng, không dựng được bảng (%s: %s) — xem log." % (
                    KG_QUALITY_TAG, type(e).__name__, e), ""]


def _kg_quality_lines_raw(q: dict, prev) -> list:
    a, b = _kg_tot(q), _kg_tot(prev) if isinstance(prev, dict) else {}
    facs = sorted(a)
    lines = ["### Chất lượng graph (`build_sun_core --check`)", "",
             "So với lần chạy trước có số đo: %s." % ("có (số trong ngoặc là thay đổi)" if b else
                                                       "không có (chưa lần chạy nào trước đó có số đo)"), "",
             "| Nhà máy | Nút | Cạnh | % nút mồ côi | % cạnh có ngày | % vật tư trong bom_con |",
             "|---|---|---|---|---|---|"]
    for fac in facs:
        x, y = a[fac], b.get(fac, (None,) * 5)
        lines.append("| %s | %s%s | %s%s | %s%s | %s%s | %s%s |" % (
            fac, _vn_int(x[0]), _delta(x[0], y[0]), _vn_int(x[1]), _delta(x[1], y[1]), _vn_pct(x[2]),
            _delta(x[2], y[2], True), _vn_pct(x[3]), _delta(x[3], y[3], True), _vn_pct(x[4]), _delta(x[4], y[4], True)))
    for w in kg_quality_warn(q, prev):
        lines.append("")
        lines.append("- **CANH BAO graph**: %s" % w)
    nut, mc = q.get("nut") or {}, q.get("mo_coi") or {}
    types = sorted({t for f in facs for t in nut.get(f, {})})
    lines += ["", "Nút theo loại — số nút (mồ côi %):", "", "| Loại | " + " | ".join(facs) + " |",
              "|---|" + "---|" * len(facs)]
    for t in types:
        cells = []
        for f in facs:
            n = nut.get(f, {}).get(t)
            m = mc.get(f, {}).get(t) or [0, 0]
            cells.append("-" if n is None else "%s (%s)" % (_vn_int(n), _vn_pct(100.0 * m[1] / m[0] if m[0] else None)))
        lines.append("| %s | %s |" % (t, " | ".join(cells)))
    canh = q.get("canh") or {}
    rels = sorted({r for f in facs for r in canh.get(f, {})})
    lines += ["", "Cạnh theo quan hệ — số cạnh (có ngày %):", "", "| Quan hệ | " + " | ".join(facs) + " |",
              "|---|" + "---|" * len(facs)]
    for r in rels:
        cells = []
        for f in facs:
            c = canh.get(f, {}).get(r)
            cells.append("-" if c is None else "%s (%s)" % (_vn_int(c[0]), _vn_pct(100.0 * c[1] / c[0] if c[0] else
                                                                                   None)))
        lines.append("| %s | %s |" % (r, " | ".join(cells)))
    lines += ["", "Nút trung tâm (bậc = số dòng cạnh chạm nút):", "", "| # | Nhà máy | Nút | Mã | Bậc |",
              "|---|---|---|---|---|"]
    for k, row in enumerate(q.get("trung_tam") or [], 1):
        fac, t, i, deg, code = (list(row) + [""] * 5)[:5]
        lines.append("| %d | %s | %s:%s | %s | %s |" % (k, fac, t, i, str(code).replace("|", "/") or "-",
                                                        _vn_int(deg) if isinstance(deg, int) else deg))
    lines.append("")
    return lines


# ----------------------------------------------------------------------------- B12b: canh bao sang
def _cb_txt(v) -> str:
    # Chuoi tu JSON vao o bang markdown: "|" pha cot, xuong dong pha dong
    return str(v).replace("|", "/").replace("\r", " ").replace("\n", " ").strip()


def _canh_bao_lines(rec: dict) -> list:
    """Muc "Canh bao sang" cua mot lan chay tu dong JSONL cua buoc bat_thuong --canh-bao. Moi so chep nguyen chuoi
    trong JSON (bat_thuong da lam tron); loi bat ky -> "Khong co so do", khong lam hong bao-cao.md."""
    try:
        return _canh_bao_lines_raw(rec)
    except Exception as e:  # noqa: BLE001 — muc tuy chon, khong duoc lam hong ca bao cao
        return ["### Cảnh báo sáng", "", "Không có số đo (dựng mục lỗi %s: %s — xem log)." % (
            type(e).__name__, _cb_txt(e)), ""]


def _canh_bao_lines_raw(rec: dict) -> list:
    q = rec.get("canh_bao_sang")
    if not _cb_shape_ok(q):
        why = rec.get("canh_bao_sang_loi") or "không có dòng `%s` hợp lệ" % CANH_BAO_TAG
        return ["### Cảnh báo sáng", "", "Không có số đo (%s — xem log)." % _cb_txt(why), ""]
    ngay = _cb_txt(q["ngay"]) if q["ngay"] is not None else "chưa có ngày dữ liệu"
    lines = ["### Cảnh báo sáng — %s (ngưỡng %s)" % (ngay, _cb_txt(q["nguong"])), ""]
    if q["ngay"] is None:
        lines += ["%s." % _cb_txt(q.get("thong_diep") or "kho chưa có dữ liệu"), ""]
    nm = q["nha_may"]
    facs = list(live_factories()) + sorted(f for f in nm if f not in live_factories())
    for fac in facs:
        v = nm.get(fac)
        if v is None:
            # ngay None: ca kho chua co du lieu; con lai: JSON thieu nha may -> khong doan la 0
            lines.append("- %s: %s" % (fac, "không có dữ liệu ngày này" if q["ngay"] is None else "không có số đo"))
        elif v["so"] == 0 and v.get("thong_diep"):
            lines.append("- %s: %s" % (fac, _cb_txt(v["thong_diep"])))
        else:
            lines.append("- %s: %d cảnh báo" % (fac, v["so"]))
    muc = [(fac, m) for fac in facs for m in (nm.get(fac) or {}).get("muc", [])]
    if muc:
        lines += ["", "| Nhà máy | Line | Chỉ số | Giá trị / trung vị nền | Điểm | Loại | Ghi chú |",
                  "|---|---|---|---|---|---|---|"]
        for fac, m in muc:
            dv = (" " + _cb_txt(m["don_vi"])) if m.get("don_vi") else ""
            lines.append("| %s | %s | %s | %s%s / %s%s | %s%s | %s | %s |" % (
                _cb_txt(fac), _cb_txt(m.get("line_code") or "-"), _cb_txt(m.get("chi_so", "")),
                _cb_txt(m.get("gia_tri", "")), dv, _cb_txt(m.get("trung_vi_nen", "")), dv,
                _cb_txt(m.get("diem", "")), (" (%s)" % _cb_txt(m["huong"])) if m.get("huong") else "",
                _cb_txt(m.get("loai") or "-"), _cb_txt(m.get("ghi_chu") or "-")))
        # Giai thich loai (H22) mot lan moi loai, khong lap lai tren tung dong
        seen = []
        for _fac, m in muc:
            if m.get("loai") and m.get("ghi_chu_loai") and m["loai"] not in [x[0] for x in seen]:
                seen.append((m["loai"], m["ghi_chu_loai"]))
        if seen:
            lines.append("")
            lines += ["- *%s*: %s" % (_cb_txt(a), _cb_txt(b)) for a, b in seen]
    lines.append("")
    return lines


def write_report(log_dir: str, nights: int = REPORT_NIGHTS) -> str:
    """Viet lai bao-cao.md tu JSONL cua `nights` dem gan nhat (moi lan chay mot muc, moi nhat truoc)."""
    days = sorted(n for n in os.listdir(log_dir) if n.endswith(".jsonl"))[-max(1, nights):]
    runs = []
    for name in days:
        by = {}
        for r in _read_jsonl(os.path.join(log_dir, name)):
            by.setdefault(r.get("run"), []).append(r)
        runs.extend(by.items())
    runs.sort(key=lambda kv: str(kv[0]), reverse=True)
    # Dong DAU = trang-thai.json (lan chay gan nhat, ke ca lan bi khoa / chet giua chung): nguoi doc chi can mot dong
    st = read_status(log_dir)
    head = status_line(st) if st else "KHONG RO — khong doc duoc %s" % STATUS_NAME
    lines = [head, "", "# Job đêm — báo cáo %d đêm gần nhất" % nights, "",
             "Sinh tự động bởi `python -m app.dw.job_dem` lúc %s. Log đầy đủ: `<ngày>.log`, từng bước: `<ngày>.jsonl`."
             % _now(), ""]
    for rid, recs in runs:
        tot = next((r for r in recs if r.get("buoc") == "(tong)"), None)
        steps = [r for r in recs if r.get("buoc") != "(tong)"]
        state = ("ĐANG CHẠY / CHẾT GIỮA CHỪNG" if tot is None else
                 "ĐỦ" if tot.get("ma") == 0 else "HỎNG ở %s" % tot.get("hong"))
        lines.append("## %s — %s" % (rid, state))
        lines.append("")
        lines.append("- Commit: `%s`" % (recs[0].get("commit") or "?"))
        if tot is not None:
            lines.append("- Đĩa trống: %s GB; backup mới: %s" % (
                tot.get("dia_trong_gb"), ", ".join(tot.get("backup_moi") or []) or "không"))
            if tot.get("nguon"):
                lines.append("- Nguồn từng nhà máy: %s" % _nguon_text(tot["nguon"]))
            for w in tot.get("canh_bao") or []:
                lines.append("- **CANH BAO**: %s" % w)
        lines += ["", "| # | Bước | Mã | Giây | Kết quả |", "|---|---|---|---|---|"]
        for r in steps:
            extra = ""
            if r.get("analyze_secs"):
                extra += " · analyze_secs %s" % json.dumps(r["analyze_secs"], ensure_ascii=False)
            if r.get("reloaded"):
                extra += " · **NẠP LẠI** %s" % ", ".join(r["reloaded"])
            if r.get("tai_moi"):
                extra += " · tải %s" % ", ".join(r["tai_moi"])
            res = "bỏ qua (%s)" % r.get("ket_qua") if r.get("bo_qua") else (r.get("ket_qua") or "-")
            lines.append("| %s | %s | %s | %s | %s |" % (r.get("so"), r.get("buoc"), "-" if r.get("bo_qua") else
                                                         r.get("ma"), r.get("giay", "-"),
                                                         (res + extra).replace("|", "/")))
        lines.append("")
        # B42: buoc build_sun_core --check da chay ma khong co so do (ban cu / loi doc view) -> ghi ro, khong bo trong
        kq = next((r for r in steps if r.get("buoc") == KG_Q_STEP and not r.get("bo_qua")), None)
        if kq is not None:
            if isinstance(kq.get("kg_quality"), dict):
                lines += _kg_quality_lines(kq["kg_quality"], _prev_kg_quality(log_dir, str(rid)))
            else:
                lines += ["### Chất lượng graph (`build_sun_core --check`)", "", "Không có số đo (bước không in dòng "
                          "`%s` — xem log)." % KG_QUALITY_TAG, ""]
        # B12b: chi khi buoc canh bao da chay (BUOC_KHO hong -> khong chay -> khong co muc)
        cbr = next((r for r in steps if r.get("buoc") == CANH_BAO_STEP and not r.get("bo_qua")), None)
        if isinstance(cbr, dict):
            lines += _canh_bao_lines(cbr)
    path = os.path.join(log_dir, REPORT_NAME)
    _write_atomic(path, "\n".join(lines))
    return path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Job dem kho MES: tai -> nap -> dung -> kiem (B05)")
    lich = ap.add_mutually_exclusive_group()
    lich.add_argument("--chup", action="store_true", help="chup API MES ca khi khong phai Chu nhat")
    lich.add_argument("--bo-chup", action="store_true", help="khong chup API MES (dung snapshot san co)")
    ap.add_argument("--dest", default=None, help="thu muc backup (mac dinh $DW_BACKUP_DIR / <repo>/_data/backups)")
    ap.add_argument("--log-dir", default=DEFAULT_LOG_DIR, help="thu muc log + bao-cao.md + khoa (mac dinh %(default)s)")
    ap.add_argument("--env-dw-reader", default=DEFAULT_READER_ENV, help="file KEY=VALUE chua DW_READER_PASSWORD")
    ap.add_argument("--env-mes", default=DEFAULT_MES_ENV,
                    help="file KEY=VALUE, chi lay %s cho buoc chup_api (mac dinh %%(default)s)" % ", ".join(MES_KEYS))
    ap.add_argument("--dem", type=int, default=REPORT_NIGHTS, help="so dem trong bao-cao.md")
    ap.add_argument("--trang-thai", action="store_true",
                    help="chi in mot dong tu %s (ma 0 DAT / 1 HONG / 4 qua %d gio / 5 khong co), khong chay job"
                    % (STATUS_NAME, STALE_HOURS))
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if a.trang_thai:
        return trang_thai(a.log_dir, out=lambda s: print(s, flush=True))
    chup = True if a.chup else (False if a.bo_chup else None)
    return run(a.log_dir, a.dest, chup, a.env_dw_reader, nights=a.dem, out=lambda s: print(s, flush=True),
               mes_env=a.env_mes)


if __name__ == "__main__":
    sys.exit(main())
