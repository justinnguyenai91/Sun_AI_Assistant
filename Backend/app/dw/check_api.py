# -*- coding: utf-8 -*-
"""B04 — Kiem khop kho <-> API: 23 cau lop A tinh tu `sun_core` (view core.*) so voi snapshot API MES da ghi.

  python -m app.dw.check_api                      # snapshot mac dinh (DW_API_SNAPSHOTS hoac tests/eval/snapshots)
  python -m app.dw.check_api --snap <thu muc>     # thu muc co TMS/*.json.gz, DJVN/*.json.gz
  python -m app.dw.check_api --nguon facts        # B08: K01-K17 tinh tu bang gop core.facts_daily_* (K18-K23 van
                                                  # doc bang goc: ton / lich / kiem nhap / bao tri
                                                  # khong co bang gop)

Ma thoat: 0 = moi cau DAT; 1 = co cau lech (in cau / khoa / cot / so kho / so API); 2 = KHONG kiem duoc (sun_core
thieu hoac da cu so voi DB raw moi nhat, thieu cot, snapshot thieu / thieu trang / chup truoc khi het ky).
Dong cuoi `KET QUA: ...` de job dem B05 doc.

Nguyen tac:
  * Kho doc bang role chi doc sun_reader (bc.READER_ROLE) qua DW_PG_EXEC nhu cac lenh dw khac; dang nhap qua socket
    trong container nen khong can (va khong bao gio in) mat khau.
  * Snapshot chi DOC. Parser viet rieng o day, KHONG dung lai tests/eval/expected.py (khu trung sai — B04d): khu
    trung theo khoa that cua tung API (pk.id, processDefect.pk.id, grNo, pk.id cua doan lich).
  * Moi cau / ky chi dung MOT nhom snapshot: du trang, phu kin ky, chup sau ky, recorded_at moi nhat (B04e). Khong
    hop nhieu nhom: chup chong ky o hai luc ma MES doi truong phu se ra mau thuan gia. Nhom da chon in `nhom: ...`.
    Nhom tach theo LAN CHUP (thu muc con <nha may>/<dem>/, roi `run_id`, du phong recorded_at cach > CAPTURE_GAP);
    trang so sau chup truoc trang so truoc -> nhom khong tin duoc. Khong bao gio tron trang cua hai lan chup.
    Thu muc/file ten bat dau '.' (lan chup dang ghi cua chup_api) bi bo qua; thu muc long hai cap -> ma 2 (B04f).
  * Nhom da chon chup som hon DB raw cua nha may qua --canh-bao-ngay (mac dinh 8) -> dong CANH BAO, ma khong doi.
  * Dung sai moi so: |kho - API| <= max(0,2% * |API|, 1e-6). Khoa co mot ben thieu tinh la 0 o ben do.
  * Ky chi 06..08/2026: snapshot chup 18/09 truoc raw 20/09, thang 09 con dang chay nen hai ben lech la dung.
  * Cot `loi` cua lenh (B31b): lenh ky da dong van nhan loi moi -> kho tru loi MANUAL cua lenh co ngay loi > ngay
    chup (gio VN). Loi ghi lui ngay khong bat duoc -> LECH kem so that, KHONG noi dung sai.
  * Loi chi MANUAL (B04c, chu san pham duyet 27/09): API /process-defect chi tra loi nguoi nhap, kho giu ca AUTO (may
    ghi; TMS 08: 1.720 / 2.079 dong, khong PO, khong ca). Moi cau co loi — K07..K10 va cot `loi` cua K01/K02/K04..K06
    (defect_qty cua core_35 + phan tru _LATE) — chi dem/cong dong MANUAL (MANUAL_ONLY). Bo loc nay thi K07 TMS 08 ra
    2.079 / 359: lech do dinh nghia, khong phai kho sai. Dong AUTO van nam trong fact_defect cho phan tich sau.

Doc lap voi app.settings (giong load_raw / build_core).
"""
import argparse
import gzip
import hashlib
import json
import math
import os
import subprocess
import sys
import zlib
from collections import OrderedDict, namedtuple
from datetime import datetime, timedelta, timezone

from app.dw import build_core as bc
from app.dw import gio_vn
from app.dw import load_raw as lr

BACKEND = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_SNAP = os.path.join(BACKEND, "tests", "eval", "snapshots")
SNAP_ENV = "DW_API_SNAPSHOTS"


def snap_root() -> str:
    """Thu muc snapshot mac dinh — chung cho check_api, chup_api va don_dep (xoay vong thu muc tam chup hong): ba
    buoc phai nhin cung mot cho."""
    return os.getenv(SNAP_ENV, "").strip() or DEFAULT_SNAP


CORE_DB = bc.SUN_CORE_DB
READER = bc.READER_ROLE
# Thu muc snapshot -> ma nha may (hang so cua load_raw)
FOLDERS = {"TMS": lr.LIVE["TMS"], "DJVN": lr.LIVE["DJVN"]}
REL_TOL = 0.002
ABS_TOL = 1e-6
# Tham so phan trang: hai ban ghi chi khac nhau o day la hai trang cua CUNG mot cau hoi
PAGE_KEYS = frozenset({"page", "size", "pageNumber", "pageSize"})
# Hai trang cung tham so cach nhau hon muc nay = hai lan chup khac nhau. Mot lan chup lat trang lien tuc (snapshot
# 18/09: ca bo 41 file trong 14 phut, hai trang cua mot cau cach nhau vai giay); job dem cach nhau ~24 gio.
CAPTURE_GAP = timedelta(minutes=60)
BAD_PAGES, PARTIAL, UNTRUSTED = "phan trang sai", "thieu trang", "khong tin duoc"
QUERY_TIMEOUT = 300
TOTAL = "(tong)"

EXIT_OK, EXIT_DIFF, EXIT_CANT = 0, 1, 2
# B08: nguon so kho. core = bang su kien core.fact_*; facts = bang gop theo ngay core.facts_daily_* (G10.3) — cung 20
# cau, cung snapshot: facts DAT 20/20 nghia la chatbot doc bang gop ra dung so API nhu doc bang goc. Loi ghi sau lan
# chup cua cot `loi` (_LATE) van tru tu bang loi goc fact_defect (can ngay loi cua tung lenh, bang gop khong co).
NGUON_CORE, NGUON_FACTS = "core", "facts"
NGUONS = (NGUON_CORE, NGUON_FACTS)
FACTS_VIEWS = ("facts_daily_po", "facts_daily_defect", "facts_daily_loss", "facts_daily_move")
_nguon = NGUON_CORE


class CantCheck(Exception):
    """Khong kiem duoc (ma thoat 2): thieu / cu, khong phai lech."""


# ----------------------------------------------------------------------------- snapshot
class Snapshots:
    """Doc moi ban ghi *.json.gz, gom theo (duong dan, tham so tru phan trang, lan chup). Nhom chi dung khi DU trang;
    moi cau / ky chi lay MOT nhom (B04e)."""

    def __init__(self, root: str):
        self.root = root
        # (nha may, path, params, so lan chup) -> {"pages": {so: trang}, "totals": {totalPages}, "params": {...}}
        self.groups = {}
        self._pending = {}  # (nha may, path, params) -> moi trang, chua chia lan chup
        self.files = 0
        self.recorded = []
        self.origin = {}  # id(dong) -> file, de bao mau thuan giua cac trang
        self.used = []  # nhom da chon (file + recorded_at) de in trong bao cao
        self.used_at = []  # (nha may, recorded_at) cua nhom da chon — de canh bao snapshot cu so voi raw
        if not os.path.isdir(root):
            raise CantCheck("khong co thu muc snapshot %s" % root)
        for folder, fac in FOLDERS.items():
            d = os.path.join(root, folder)
            if not os.path.isdir(d):
                continue
            for name in sorted(os.listdir(d)):
                # Ten bat dau '.' = lan chup dang ghi / chet do cua chup_api (.<ngay>.*.tmp) — chua du trang, doc vao
                # se thanh nhom 'thieu trang' moi hon moi lan chup that (B04f)
                if name.startswith("."):
                    continue
                p = os.path.join(d, name)
                if name.endswith(".json.gz"):
                    self._add(fac, p, None)
                elif os.path.isdir(p):
                    # Bo cuc cho job dem: <root>/<nha may>/<lan chup, vd YYYY-MM-DD>/*.json.gz — ca thu muc la mot
                    # lan chup, khong phai doan theo gio
                    for sub in sorted(os.listdir(p)):
                        if sub.startswith("."):
                            continue
                        if os.path.isdir(os.path.join(p, sub)):
                            # Long hai cap khong thuoc bo cuc nao: bo qua lang le thi mat ca lan chup ma van DAT
                            # tren ban cu -> bao ma 2 de nguoi xem
                            raise CantCheck("thu muc snapshot long hai cap %s — bo cuc chi co <nha may>/<lan chup>/"
                                            "*.json.gz" % os.path.join(p, sub))
                        if sub.endswith(".json.gz"):
                            self._add(fac, os.path.join(p, sub), "dir:" + name)
        if not self.files:
            raise CantCheck("thu muc snapshot %s khong co file *.json.gz nao" % root)
        self._split_captures()

    def _add(self, fac: str, path: str, capture) -> None:
        """Moi loi doc/cau truc -> CantCheck kem ten file (ma 2). Traceback thoat 1 = trung ma 'lech' (tester B04)."""
        try:
            with gzip.open(path, "rt", encoding="utf-8") as f:
                rec = json.load(f)
            if not isinstance(rec, dict):
                raise ValueError("ban ghi la %s, can object" % type(rec).__name__)
            body = json.loads(rec["body"]) if isinstance(rec.get("body"), str) else rec.get("body")
            raw_params = rec.get("params") or []
            if not isinstance(raw_params, list) or not all(isinstance(p, list) and len(p) == 2 for p in raw_params):
                raise ValueError("params phai la danh sach cap [ten, gia tri]")
            params = [(str(k), str(v)) for k, v in raw_params]
            data = body.get("data") if isinstance(body, dict) else None
            number, total = 0, None
            if isinstance(data, dict) and isinstance(data.get("content"), list):
                number, total = data.get("number"), data.get("totalPages")
                if not isinstance(number, int) or not isinstance(total, int) or isinstance(number, bool) \
                        or isinstance(total, bool) or number < 0 or total < 0:
                    raise ValueError("number / totalPages phai la so nguyen >= 0 (%r / %r)" % (number, total))
                rows = data["content"]
            elif isinstance(data, list):
                rows = data
            else:
                rows = None
        except (OSError, EOFError, zlib.error, UnicodeDecodeError, ValueError, KeyError, TypeError,
                AttributeError) as e:
            raise CantCheck("snapshot hong %s: %s: %s" % (path, type(e).__name__, e))
        self.files += 1
        recorded = str(rec.get("recorded_at") or "")
        self.recorded.append(recorded)
        if rec.get("status") != 200 or rows is None:
            return
        name = os.path.relpath(path, self.root).replace(os.sep, "/")
        method = str(rec.get("method") or "GET").upper()
        # Recorder dat ten file = bam(tham so + body request) nhung KHONG luu body request -> hai POST khac body
        # chi phan biet duoc qua ten file. Co `request_body` thi bam no (trang cung body van gom duoc).
        if method == "GET":
            body_key = ""
        elif rec.get("request_body") is not None:
            body_key = "body:" + hashlib.sha1(str(rec["request_body"]).encode("utf-8")).hexdigest()
        else:
            body_key = "file:" + os.path.basename(path)
        key = (fac, str(rec.get("path") or ""), tuple(sorted(p for p in params if p[0] not in PAGE_KEYS)), method,
               body_key)
        if capture is None and rec.get("run_id") not in (None, ""):
            capture = "run:%s" % rec["run_id"]
        kept = [r for r in rows if isinstance(r, dict)]
        for r in kept:
            self.origin[id(r)] = name
        self._pending.setdefault(key, {"params": dict(params), "pages": []})["pages"].append(
            {"number": number, "total": total, "rows": kept, "recorded_at": recorded, "file": name,
             "capture": capture})

    @staticmethod
    def _when(recorded: str):
        try:
            t = datetime.fromisoformat(recorded.replace("Z", "+00:00"))
        except ValueError:
            return None
        # Tru gio co mui gio voi gio khong mui gio -> TypeError; recorder ghi UTC
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)

    def _split_captures(self) -> None:
        """Nhom = (nha may, duong dan, tham so, method + body, LAN CHUP). Xac dinh lan chup, uu tien:
          (a) thu muc con <nha may>/<ten>/ -> ca thu muc la mot lan chup;
          (b) truong `run_id` cua ban ghi -> cung run_id la mot lan chup;
          (c) du phong cho bo phang (18/09): ten file la bam(tham so gom page) nen chay sau GHI DE trang cung so, trang
              thua cua lan truoc sot lai -> chi con recorded_at: trang cach trang lien truoc > CAPTURE_GAP la lan chup
              moi. Khong cat theo ngay: lan chup vat qua 0 gio UTC se bi xe doi. recorded_at thieu -> lan chup rieng.
        Moi lan chup (ca a, b): trang so lon hon phai chup khong som hon trang so nho hon (lat trang tuan tu). Nguoc lai
        la chay lai chet do trong cung lan chup (trang 0 moi + trang 1 cu, dong bi day qua ranh trang se mat) -> nhom
        danh dau khong tin duoc, khong bao gio dung."""
        for key, q in self._pending.items():
            pages = sorted(q["pages"], key=lambda x: (x["recorded_at"], x["file"]))
            n, prev = -1, None
            for pg in pages:
                if pg["capture"] is not None:
                    label = pg["capture"]
                else:
                    when = self._when(pg["recorded_at"])
                    if when is None or prev is None or when - prev > CAPTURE_GAP:
                        n += 1
                    prev = when
                    label = "gap:%d" % n
                g = self.groups.setdefault(key + (label,), {"pages": {}, "totals": set(), "params": q["params"],
                                                            "untrusted": ""})
                # Cung trang chup hai lan trong mot lan chup: lay ban moi hon (da sap theo gio; khong cong don — B04d)
                g["pages"][pg["number"]] = pg
                if pg["total"] is not None:
                    g["totals"].add(pg["total"])
        self._pending = {}
        for g in self.groups.values():
            nums = sorted(g["pages"])
            for a, b in zip(nums, nums[1:]):
                ra, rb = g["pages"][a]["recorded_at"], g["pages"][b]["recorded_at"]
                wa, wb = self._when(ra), self._when(rb)
                if (wb < wa) if (wa is not None and wb is not None) else (rb < ra):
                    g["untrusted"] = "trang %d (%s) chup TRUOC trang %d (%s) — chay lai chet do?" % (
                        b, rb, a, ra)
                    break

    def where(self, row) -> str:
        """File snapshot chua dong nay (de in khi mau thuan)."""
        return self.origin.get(id(row), "?")

    @staticmethod
    def _bad_pages(g) -> str:
        """'' neu phan trang hop le; khac thi ly do. totalPages lech giua cac trang, hay trang >= totalPages
        (trang thua — cong vao se phong so) -> khong dung nhom."""
        if len(g["totals"]) > 1:
            return "totalPages khong dong nhat %s" % sorted(g["totals"])
        if g["totals"]:
            total = next(iter(g["totals"]))
            extra = sorted(i for i in g["pages"] if i >= max(total, 1))
            if extra:
                return "trang %s vuot totalPages=%d (%s)" % (extra, total,
                                                            ", ".join(g["pages"][i]["file"] for i in extra))
        return ""

    @staticmethod
    def _complete(g) -> bool:
        if not g["totals"]:
            return 0 in g["pages"]
        return all(i in g["pages"] for i in range(max(next(iter(g["totals"])), 1)))

    def _rows(self, g) -> list:
        bad = self._bad_pages(g)
        if bad:
            raise CantCheck("snapshot phan trang sai: %s" % bad)
        return [r for i in sorted(g["pages"]) for r in g["pages"][i]["rows"]]

    @staticmethod
    def _recorded(g) -> str:
        return min(p["recorded_at"] for p in g["pages"].values())

    @staticmethod
    def _files(g) -> str:
        names = [g["pages"][i]["file"] for i in sorted(g["pages"])]
        return ", ".join(names[:3]) + (" (+%d trang)" % (len(names) - 3) if len(names) > 3 else "")

    def _newest(self, fac: str, path: str, what: str, reject) -> list:
        """Chon MOT nhom: dat moi dieu kien `reject(g)` (tra '' = dung duoc), chup moi nhat. KHONG hop nhieu nhom: job
        dem (B05) chup chong ky, MES doi truong phu (dteLogU, version...) giua hai lan chup -> so ca ban ghi giua nhom
        la mau thuan gia, ma 2 vinh vien. Moi nhom bi loai -> CantCheck ke ly do tung nhom.

        Lan chup moi hon nhom da chon ma THIEU TRANG (dem sau chup do dang) -> van dung nhom cu hon du trang (so cua ky
        da dong khong doi), ghi ro trong dong `nhom:`. Lan chup moi hon ma PHAN TRANG SAI -> CantCheck: snapshot hong,
        khong lang le lui ve ban cu."""
        best, why = None, []
        for (f, p, *_), g in self.groups.items():
            if f != fac or not p.endswith(path):
                continue
            reason = reject(g)
            if reason:
                why.append((g, reason))
                continue
            # Cung luc chup -> ten file lon hon, de ket qua khong phu thuoc thu tu doc thu muc
            if best is None or (self._recorded(g), self._files(g)) > (self._recorded(best), self._files(best)):
                best = g
        desc = lambda g, r: "%s chup %s: %s" % (self._files(g), self._recorded(g), r)  # noqa: E731
        # Nhom phu ky ma bi loai (thieu trang, khong tin duoc...) la ly do can doc truoc; danh sach cat o 6 nhom
        why.sort(key=lambda x: x[1].startswith(("khong phu kin ky", "month=", "thieu tham so")))
        if best is None:
            raise CantCheck("%s %s %s: khong co snapshot du trang, phu kin ky, chup sau ky%s"
                            % (fac, path, what, ("; nhom bi loai: " + "; ".join(desc(g, r) for g, r in why[:6])
                                                 + (" (+%d nhom)" % (len(why) - 6) if len(why) > 6 else ""))
                               if why else " (khong co nhom nao cho duong dan nay)"))
        newer = [(g, r) for g, r in why if r.startswith((BAD_PAGES, PARTIAL, UNTRUSTED))
                 and self._recorded(g) > self._recorded(best)]
        for g, r in newer:
            if r.startswith(BAD_PAGES):
                raise CantCheck("%s %s %s: lan chup moi nhat %s" % (fac, path, what, desc(g, r)))
        self.used.append("%s %s %s: %s chup %s%s" % (fac, path, what, self._files(best), self._recorded(best),
                                                     "".join(" (bo qua lan chup moi hon %s)" % desc(g, r)
                                                             for g, r in newer)))
        self.used_at.append((fac, self._recorded(best)))
        return self._rows(best)

    def period(self, fac: str, path: str, frm: str, to: str) -> list:
        """Dong cua nhom chup moi nhat trong cac nhom DU trang co [from, to] phu kin ky, chup SAU ngay cuoi ky.
        Chua khu trung (trong nhom van co the trung giua cac trang)."""
        def reject(g):
            prm = g["params"]
            if "from" not in prm or "to" not in prm:
                return "thieu tham so from/to"
            if not (prm["from"] <= frm and prm["to"] >= to):
                return "khong phu kin ky (%s..%s)" % (prm["from"], prm["to"])
            return self._page_problem(g) or ("chup truoc het ky" if self._recorded(g)[:10] <= to else "")
        return self._newest(fac, path, "%s..%s" % (frm, to), reject)

    def _page_problem(self, g) -> str:
        """Ly do nhom khong dung duoc vi phan trang: BAD_PAGES... (hong) hoac PARTIAL... (chup do dang); '' neu on."""
        if self._bad_pages(g):
            return "%s: %s" % (BAD_PAGES, self._bad_pages(g))
        if g.get("untrusted"):
            return "%s: %s" % (UNTRUSTED, g["untrusted"])
        if not self._complete(g):
            return "%s (co %s / totalPages %s)" % (PARTIAL, sorted(g["pages"]), sorted(g["totals"]) or "?")
        return ""

    def month(self, fac: str, path: str, month: str) -> list:
        """Dong cua nhom DU trang, tham so month = `month`, chup moi nhat. API ton khong co khoa dong (pk.id null) nen
        hop nhieu nhom se cong doi."""
        def reject(g):
            if g["params"].get("month") != month:
                return "month=%s" % g["params"].get("month", "(thieu)")
            return self._page_problem(g) or ("chup trong thang (ton chua chot)" if self._recorded(g)[:7] <= month
                                             else "")
        return self._newest(fac, path, "thang %s" % month, reject)


def _num(v) -> float:
    """None / "" = 0 (MES bo trong = chua co so). Gia tri khong doc duoc -> CantCheck (ma 2): tinh no la 0 thi hai
    ben cung 0 van DAT gia, con NaN lam moi phep so sanh ra False nen lech cung thanh DAT (B04j)."""
    if v is None or v == "":
        return 0.0
    # bool la con cua int: float(True) = 1.0 se lot qua nhu mot so that
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        raise CantCheck("gia tri so khong doc duoc: %r" % (v,))
    try:
        x = float(v)
    # OverflowError: int qua lon cho float (vd 10**400) — khong bat thi traceback = ma 1, trung ma 'lech'
    except (ValueError, OverflowError):
        raise CantCheck("gia tri so khong doc duoc: %r" % (v,))
    if not math.isfinite(x):
        raise CantCheck("gia tri so khong huu han: %r" % (v,))
    return x


def _get(r, *path):
    for k in path:
        if not isinstance(r, dict):
            return None
        r = r.get(k)
    return r


def _code(v) -> str:
    return str(v) if v not in (None, "") else "-"


def uniq(rows, keyfn, where=None) -> list:
    """Bo trung theo khoa that. Dong khong co khoa giu nguyen (khong doan). Dong vao chi tu MOT nhom (period/month),
    nen cung khoa khac noi dung chi xay ra giua hai trang cua cung lan chup (MES sua giua hai trang) -> CantCheck:
    chon mot ben theo thu tu trang la DAT gia (tester B04)."""
    out, seen = [], {}
    for r in rows:
        k = keyfn(r)
        if k is not None:
            if k in seen:
                if seen[k] != r:
                    w = where or (lambda _r: "?")
                    raise CantCheck("snapshot mau thuan: khoa %s khac noi dung giua %s va %s"
                                    % (k, w(seen[k]), w(r)))
                continue
            seen[k] = r
        out.append(r)
    return out


def _in(d, frm, to) -> bool:
    s = str(d or "")[:10]
    return bool(s) and frm <= s <= to


def group(rows, keyfn, cols) -> dict:
    """{khoa: {cot: tong}}; `cols` = {cot: ham(dong) -> so}."""
    out = OrderedDict()
    for r in rows:
        g = out.setdefault(_code(keyfn(r)), {c: 0.0 for c in cols})
        for c, fn in cols.items():
            g[c] += fn(r)
    return out


# ---- API: lenh san xuat (productionOrder — KHONG phai /production/search, do la dung line)
def api_po(snap, fac, frm, to):
    rows = uniq(snap.period(fac, "/productionOrder/search", frm, to), lambda r: _get(r, "pk", "id"), snap.where)
    return [r for r in rows if _in(r.get("planDate"), frm, to)]


# loi (B31b) = defectQty cua lenh: MES tra dung tong loi MANUAL cua lenh (TMS 08 = 382), kho tinh lai o
# fact_production_order.defect_qty (core_35) — so goc i_defect_qty cua bang lenh KHONG dung
PO_COLS = {"plan": lambda r: _num(r.get("planQty")), "actual": lambda r: _num(r.get("actualQty")),
           "lenh": lambda r: 1.0, "loi": lambda r: _num(r.get("defectQty"))}


# ---- API: loi thanh pham. Dong serial (D062001) la mot san pham, dong model (D062002) mang defectQty
def api_defect(snap, fac, frm, to):
    rows = uniq(snap.period(fac, "/process-defect/search-v2", frm, to),
                lambda r: _get(r, "processDefect", "pk", "id"), snap.where)
    return [r for r in rows if _in(_get(r, "processDefect", "defectDate"), frm, to)]


def _defect_qty(r) -> float:
    pd = r.get("processDefect") or {}
    if _get(pd, "registerType", "code") == "D062002" and pd.get("defectQty") is not None:
        return _num(pd.get("defectQty"))
    return 1.0


DEFECT_COLS = {"dong": lambda r: 1.0, "qty": _defect_qty}


# ---- API: dung may / dung line. lossTime la GIAY
def api_loss(snap, fac, path, frm, to):
    rows = uniq(snap.period(fac, path, frm, to), lambda r: _get(r, "pk", "id"), snap.where)
    return [r for r in rows if _in(r.get("lossDate"), frm, to)]


LOSS_COLS = {"dong": lambda r: 1.0, "phut": lambda r: _num(r.get("lossTime")) / 60.0}


# ---- API: nhap kho theo phieu (grNo)
def api_gr(snap, fac, path, frm, to):
    rows = uniq(snap.period(fac, path, frm, to), lambda r: r.get("grNo"), snap.where)
    return [r for r in rows if _in(r.get("planDate"), frm, to)]


# ---- API: lich lam viec — moi doan (workCalendarSummaryItem) mot dong, khoa pk.id cua doan
def api_calendar(snap, fac, frm, to):
    items = []
    for r in snap.period(fac, "/work-calendar/search", frm, to):
        for i in r.get("workCalendarSummaryItem") or []:
            if isinstance(i, dict):
                snap.origin[id(i)] = snap.where(r)
                items.append(i)
    items = uniq(items, lambda i: _get(i, "pk", "id"), snap.where)
    return [i for i in items if _in(i.get("workDate"), frm, to)]


# ----------------------------------------------------------------------------- kho (sun_reader)
def reader_sql(sql: str) -> list:
    """Chay SQL trong CORE_DB bang sun_reader, tra danh sach dong (cot ngan boi |). Loi -> CantCheck."""
    try:
        prefix = lr._exec_prefix()
    except lr.LoadError as e:  # DW_PG_EXEC hong: cau hinh sai, khong phai lech -> ma 2
        raise CantCheck(str(e))
    args = prefix + ["psql", "-U", READER, "-d", CORE_DB, "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1",
                                "-f", "-"]
    head = ("SET statement_timeout = '%s'; SET lock_timeout = '%s'; SET DateStyle = 'ISO, YMD';\n"
            % (bc.CHECK_STATEMENT_TIMEOUT, bc.CHECK_LOCK_TIMEOUT))
    try:
        p = subprocess.run(args, input=head + sql, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=QUERY_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise CantCheck("khong hoi duoc %s bang %s: %s" % (CORE_DB, READER, e))
    if p.returncode != 0:
        raise CantCheck("%s (%s) thoat %d: %s" % (CORE_DB, READER, p.returncode, (p.stderr or "").strip()[-600:]))
    return [ln for ln in (p.stdout or "").splitlines() if ln != ""]


def kho(sql: str, cols) -> dict:
    """SQL tra `khoa|cot1|cot2...` theo thu tu `cols` -> {khoa: {cot: so}}."""
    out = OrderedDict()
    for ln in reader_sql(sql):
        parts = ln.split("|")
        out[_code(parts[0])] = {c: _num(v if v != "" else None) for c, v in zip(cols, parts[1:])}
    return out


def _lits(vals) -> str:
    return ", ".join(lr._lit(v) for v in vals) or "NULL"


def source_of_core() -> dict:
    """{schema nguon: DB raw} tu COMMENT cua sun_core; thieu / cu so voi DB raw moi nhat -> CantCheck."""
    try:
        names = reader_sql("SELECT datname FROM pg_database WHERE NOT datistemplate ORDER BY 1")
    except CantCheck as e:
        raise CantCheck("chua co / khong vao duoc DB %s: %s" % (CORE_DB, e))
    got = dict(r.split("|", 1) for r in reader_sql(
        "SELECT nspname || '|' || coalesce(obj_description(oid, 'pg_namespace'), '') FROM pg_namespace "
        "WHERE nspname IN (%s)" % _lits(bc.SUN_CORE_SRC.values())))
    errs = []
    for src, schema in bc.SUN_CORE_SRC.items():
        newest = lr.newest_db(names, src)
        if schema not in got:
            errs.append("thieu schema %s" % schema)
        elif not newest:
            errs.append("%s: khong co DB raw nao" % src)
        elif got[schema] != newest:
            errs.append("%s dung tu %r, DB raw moi nhat la %s — sun_core da cu, chay build_core + build_sun_core"
                        % (schema, got[schema], newest))
    if not reader_sql("SELECT 1 FROM information_schema.columns WHERE table_schema = %s AND table_name = 'fact_defect' "
                      "AND column_name = 'input_type'" % lr._lit(bc.SUN_CORE_VIEW)):
        errs.append("%s.fact_defect chua co cot input_type (B04) — dung lai build_core + build_sun_core"
                    % bc.SUN_CORE_VIEW)
    if _nguon == NGUON_FACTS:
        have = set(reader_sql("SELECT table_name FROM information_schema.tables WHERE table_schema = %s "
                              "AND table_name IN (%s)" % (lr._lit(bc.SUN_CORE_VIEW), _lits(FACTS_VIEWS))))
        miss = [t for t in FACTS_VIEWS if t not in have]
        if miss:
            errs.append("%s chua co %s (B08) — dung lai build_core + build_sun_core" % (bc.SUN_CORE_VIEW,
                                                                                        ", ".join(miss)))
    if errs:
        raise CantCheck("; ".join(errs))
    return {s: got[s] for s in bc.SUN_CORE_SRC.values()}


# ----------------------------------------------------------------------------- 23 cau
Period = namedtuple("Period", "fac frm to")
TMS08 = Period("FAC01", "2026-08-01", "2026-08-31")
TMS07 = Period("FAC01", "2026-07-01", "2026-07-31")
TMS06 = Period("FAC01", "2026-06-01", "2026-06-30")
DJVN07 = Period("DJVN1", "2026-07-01", "2026-07-31")
MONTH = "2026-08"


def _where(p: Period, date_col: str) -> str:
    return "factory = %s AND %s BETWEEN %s AND %s" % (lr._lit(p.fac), date_col, lr._lit(p.frm), lr._lit(p.to))


VN = gio_vn.VN
# B04c: MOT dieu kien cho moi cau so loi voi API (API chi tra MANUAL) — sua o day la sua ca K07..K10 lan phan tru loi
# sau lan chup cua cot `loi`; test_check_api dot bien bo dieu kien nay phai do.
MANUAL_ONLY = "input_type = 'MANUAL'"
# Loi MANUAL cua lenh ghi SAU lan chup: kho (raw moi hon) co, API (chup truoc) chua co. Chi bat theo NGAY loi > ngay
# chup (gio VN); loi ghi lui ngay (ngay loi <= ngay chup nhung nhap sau luc chup) khong bat duoc -> LECH so that,
# khong noi dung sai (dieu phoi chot 26/09). Ten cot l_* de `factory`/`po_id` trong _where khong mo ho.
# Loc loi "cua lenh" CUNG dieu kien core_35 (po_factory_code = factory): thieu thi loi cua lenh nha may kia trung
# po_id bi tru vao lenh nay -> loi am (tester B31b: PO 501 ra -8).
# B04g: _LATE cu ghep luc nap module nen doi MANUAL_ONLY khong lan sang. Nay SQL dung LUC GOI:
# _late_sql() dung tu MANUAL_ONLY hien hanh; _LATE van la ten cu, nhung % tren no (qua _LateSQL)
# cung dung lai tu MANUAL_ONLY hien hanh, nen noi dung that van viet `_LATE % cond` nhu cu va
# dot bien gan _LATE (test cu) van co hieu luc. {m} la cho MANUAL_ONLY, %s la cho dieu kien ngay.
def _late_sql():
    """SQL _LATE dung tu MANUAL_ONLY hien hanh. Khi MANUAL_ONLY khong doi, SQL giong het chuoi cu."""
    return ("SELECT factory AS l_fac, po_id AS l_po, count(*) AS l_n, sum(qty) AS l_qty FROM core.fact_defect "
            "WHERE level = 'product' AND {m} AND po_factory_code = factory AND %s GROUP BY 1, 2").replace("{m}", MANUAL_ONLY)


class _LateSQL(str):
    """Tuong thich nguoc cho _LATE cu (chuoi): code/test cu van doc `in _LATE`, `_LATE % cond`.
    Moi noi dung that trong module nay goi _late_sql(); % va `in` o day dung lai tu MANUAL_ONLY
    hien hanh, khong phai gia tri luc nap module."""

    def __new__(cls):
        return super().__new__(cls, _late_sql())

    def __mod__(self, other):
        return _late_sql() % other

    def __contains__(self, item):
        return item in _late_sql()


_LATE = _LateSQL()


def _snap_day(snap):
    """Ngay VN (YYYY-MM-DD) cua nhom snapshot period() vua chon; None neu recorded_at khong doc duoc."""
    if not snap.used_at:
        return None
    when = Snapshots._when(snap.used_at[-1][1])
    return when.astimezone(VN).date().isoformat() if when else None


def _late_cond(day) -> str:
    # Khong biet ngay chup -> khong tru gi (so kho nguyen, lech thi hien LECH)
    return "date > %s" % lr._lit(day) if day else "false"


def _po_sql(p, key, day=None):
    if _nguon == NGUON_FACTS:
        # Bang gop khong co tung lenh -> loi ghi sau lan chup tru o nhanh rieng (am), khoa cua lenh lay tu
        # fact_production_order (cung cot line_code / model_code / plan_date nhu bang gop)
        return ("SELECT k, sum(pl), sum(ac), sum(n), sum(d) FROM ("
                "SELECT %s AS k, plan_qty AS pl, actual_qty AS ac, po_count AS n, defect_qty AS d FROM core.facts_daily_po "
                "WHERE %s UNION ALL SELECT %s, 0, 0, 0, -late.l_qty FROM core.fact_production_order o JOIN (%s) late "
                "ON late.l_fac = o.factory AND late.l_po = o.po_id WHERE %s) x GROUP BY 1"
                % (key, _where(p, "plan_date"), key, _LATE % _late_cond(day), _where(p, "plan_date")))
    return ("SELECT %s, sum(plan_qty), sum(actual_qty), count(*), sum(defect_qty - coalesce(late.l_qty, 0)) "
            "FROM core.fact_production_order o LEFT JOIN (%s) late ON late.l_fac = o.factory AND late.l_po = o.po_id "
            "WHERE %s GROUP BY 1" % (key, _LATE % _late_cond(day), _where(p, "plan_date")))


def _po_note(p, day) -> list:
    rows = reader_sql("SELECT coalesce(sum(late.l_n), 0) || '|' || coalesce(sum(late.l_qty), 0) || '|' "
                      "|| coalesce(sum(o.defect_qty), 0) FROM core.fact_production_order o JOIN (%s) late "
                      "ON late.l_fac = o.factory AND late.l_po = o.po_id WHERE %s"
                      % (_LATE % _late_cond(day), _where(p, "plan_date")))
    # Ghi chu khong duoc lam do ca cau (IndexError = traceback = ma 1, trung ma 'lech'): khong co dong -> 0
    r = (rows[0] if rows else "0|0|0").split("|") + ["0", "0"]
    if not day:
        return ["%s %s: khong doc duoc ngay chup -> loi kho KHONG tru loi ghi sau lan chup" % (p.fac, p.frm[:7])]
    return ["%s %s: loi kho = defect_qty (loi MANUAL) tru %s dong / %s loi ghi ngay > %s (sau lan chup, API chua co)"
            % (p.fac, p.frm[:7], r[0], fmt(_num(r[1])), day)]


def _add_total(d: dict, cols) -> dict:
    t = {c: sum(v.get(c, 0.0) for k, v in d.items() if k != TOTAL) for c in cols}
    d[TOTAL] = t
    return d


def c_po_line(snap, p):
    cols = list(PO_COLS)
    a = _add_total(group(api_po(snap, p.fac, p.frm, p.to), lambda r: _get(r, "line", "code"), PO_COLS), cols)
    day = _snap_day(snap)
    k = _add_total(kho(_po_sql(p, "line_code", day), cols), cols)
    return a, k, _po_note(p, day)


def _pct(d: dict) -> dict:
    return OrderedDict((key, {"pct": (v["actual"] / v["plan"] * 100.0) if v["plan"] else 0.0}) for key, v in d.items())


def c_po_pct(snap, p):
    a, k, _ = c_po_line(snap, p)
    return _pct(a), _pct(k), []


def c_po_model(snap, p):
    cols = list(PO_COLS)
    a = _add_total(group(api_po(snap, p.fac, p.frm, p.to), lambda r: _get(r, "modelId", "parentCode", "code"),
                         PO_COLS), cols)
    day = _snap_day(snap)
    k = _add_total(kho(_po_sql(p, "model_code", day), cols), cols)
    return a, k, _po_note(p, day)


def c_po_total(snap, _p):
    a, k, notes = OrderedDict(), OrderedDict(), []
    for p in (TMS08, TMS07, DJVN07):
        name = "%s %s" % (p.fac, p.frm[:7])
        rows = api_po(snap, p.fac, p.frm, p.to)
        day = _snap_day(snap)
        a[name] = {c: sum(fn(r) for r in rows) for c, fn in PO_COLS.items()}
        got = kho(_po_sql(p, "'x'", day), list(PO_COLS))
        k[name] = got.get("x", {c: 0.0 for c in PO_COLS})
        notes.extend(_po_note(p, day))
    return a, k, notes


def _defect_sql(p, key):
    if _nguon == NGUON_FACTS:
        return ("SELECT %s, sum(rows), sum(qty) FROM core.facts_daily_defect WHERE level = 'product' AND %s "
                "AND %s GROUP BY 1" % (key, MANUAL_ONLY, _where(p, "date")))
    return ("SELECT %s, count(*), sum(qty) FROM core.fact_defect WHERE level = 'product' AND %s "
            "AND %s GROUP BY 1" % (key, MANUAL_ONLY, _where(p, "date")))


# B04g: gia tri 'chuan' la MANUAL/AUTO sau khi chuan hoa (luat chung, khong liet ke bien the loi):
# - translate: chu cai Latin toan chieu rong (U+FF21-FF5A) -> ASCII (anh xa NFKC cho bang chu cai);
# - btrim: khoang trang ASCII + U+3000 (chr(12288), khoang trang toan chieu rong) + U+00A0 (chr(160));
# - upper: chu thuong -> chu hoa. NULL khong chuan hoa duoc -> la.
# Ten cot va gia tri MANUAL suy ra tu MANUAL_ONLY (khong viet tay lai) de moi dieu kien
# ve cot nay chi co mot dinh nghia goc.
_COT_INPUT_TYPE = MANUAL_ONLY.split(" = ", 1)[0]
_GT_MANUAL = MANUAL_ONLY.split("'")[1]
_CHUAN_INPUT_TYPE = ("upper(btrim(translate(%s, "
                     "'ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺａｂｃｄｅｆｇｈｉｊｋｌｍｎｏｐｑｒｓｔｕｖｗｘｙｚ', "
                     "'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'), "
                     "' ' || chr(12288) || chr(160)))" % _COT_INPUT_TYPE)
_LA_INPUT_TYPE = "(%s IS NULL OR %s NOT IN ('%s', 'AUTO'))" % (_COT_INPUT_TYPE, _CHUAN_INPUT_TYPE, _GT_MANUAL)


def _defect_note(p):
    # NOT coalesce(...) thay vi IS DISTINCT FROM: dong input_type NULL (khong co o product, phong xa) van vao cot 'bo'.
    # Bang gop: moi nhom mang so dong (rows) -> cong rows thay vi dem nhom; coalesce vi ky khong co nhom -> sum() NULL
    # B04g: dem rieng dong input_type la (cot thu ba). La = 0 -> tra dung 1 dong cu; la > 0 -> them dong canh bao.
    # So la da nam trong so 'bo' cua dong dau (bo = moi dong khong phai MANUAL), khong cong them.
    t, n = ("core.facts_daily_defect", "rows") if _nguon == NGUON_FACTS else ("core.fact_defect", "1")
    r = (reader_sql("SELECT coalesce(sum({n}) FILTER (WHERE {m}), 0) || '|' || coalesce(sum({n}) FILTER (WHERE NOT "
                    "coalesce({m}, false)), 0) || '|' || coalesce(sum({n}) FILTER (WHERE {la}), 0) "
                    "FROM {t} WHERE level = 'product' AND {w}"
                    .format(n=n, m=MANUAL_ONLY, la=_LA_INPUT_TYPE, t=t, w=_where(p, "date")))[0].split("|")
           + ["0", "0"])
    if r[2] == "0":
        return ["kho loc input_type='MANUAL' (API chi tra MANUAL, B04c): %s dong MANUAL, bo %s dong AUTO/khac"
                % (r[0], r[1])]
    return ["kho loc input_type='MANUAL' (API chi tra MANUAL, B04c): %s dong MANUAL, bo %s dong AUTO/khac"
            % (r[0], r[1]),
            "CANH BAO: %s dong co %s la (khong phai MANUAL/AUTO sau khi chuan hoa, ke ca NULL) "
            "— da nam trong so 'bo' o tren, can kiem tra dinh nghia" % (r[2], _COT_INPUT_TYPE)]


def c_defect(key_api, key_kho):
    def run(snap, p):
        cols = list(DEFECT_COLS)
        a = _add_total(group(api_defect(snap, p.fac, p.frm, p.to), key_api, DEFECT_COLS), cols)
        k = _add_total(kho(_defect_sql(p, key_kho), cols), cols)
        return a, k, _defect_note(p)
    return run


def _line_of_defect(r):
    return _get(r, "processDefect", "workStation", "process", "line", "code")


def _symptom_of_defect(r):
    return _get(r, "processDefect", "defectSymptomDetail", "code")


def c_loss(scope, path, key_api, key_kho):
    def run(snap, p):
        cols = list(LOSS_COLS)
        a = _add_total(group(api_loss(snap, p.fac, path, p.frm, p.to), key_api, LOSS_COLS), cols)
        t, n = ("core.facts_daily_loss", "sum(rows)") if _nguon == NGUON_FACTS else ("core.fact_loss_time", "count(*)")
        k = _add_total(kho("SELECT %s, %s, sum(minutes) FROM %s WHERE scope = %s AND %s GROUP BY 1"
                           % (key_kho, n, t, lr._lit(scope), _where(p, "date")), cols), cols)
        bad = reader_sql("SELECT coalesce(%s, 0) FROM %s WHERE scope = %s AND NOT is_valid AND %s"
                         % (n, t, lr._lit(scope), _where(p, "date")))[0]
        return a, k, ["kho KHONG loc is_valid (API tra moi dong); dong is_valid = false trong ky: %s" % bad]
    return run


# B04k: nhap cua mot phieu = dong result (GR) + nhap SX RETURN tu bang lich su (RT, CANCEL mang so am). Phieu RETURN
# khong co dong GR nao -> chi dem GR thi kho 0 ma API co so.
GR_KINDS = ("GR", "RT")


def _gr_kho(p, move_type, plan_nos):
    """Kho khong co ngay ke hoach cua phieu -> chon phieu theo grNo cua API, cong MOI dong nhap cua phieu (moi ngay,
    kind GR_KINDS): so sanh la tong tung phieu, khong phai tap phieu."""
    if not plan_nos:
        return OrderedDict()
    t, n = ("core.facts_daily_move", "sum(rows)") if _nguon == NGUON_FACTS else ("core.fact_stock_move", "count(*)")
    return kho("SELECT plan_no, sum(qty), %s FROM %s WHERE factory = %s AND kind IN (%s) "
               "AND move_type = %s AND plan_no IN (%s) GROUP BY 1"
               % (n, t, lr._lit(p.fac), _lits(GR_KINDS), lr._lit(move_type), _lits(sorted(plan_nos))), ["qty", "dong"])


def c_gr_purchase(snap, p):
    rows = api_gr(snap, p.fac, "/gr/purchase/search", p.frm, p.to)
    a = _add_total(group(rows, lambda r: r.get("grNo"), {"qty": lambda r: _num(r.get("actualQty"))}), ["qty"])
    k = _add_total(OrderedDict((key, {"qty": v["qty"]}) for key, v in
                               _gr_kho(p, "purchase", [r.get("grNo") for r in rows if r.get("grNo")]).items()),
                   ["qty"])
    return a, k, ["%d phieu API (trang thai %s)" % (len(rows), _status_count(rows))]


def _status_count(rows) -> str:
    c = OrderedDict()
    for r in rows:
        s = _get(r, "grStatus", "code") or "-"
        c[s] = c.get(s, 0) + 1
    return ", ".join("%s %d" % kv for kv in sorted(c.items()))


def c_gr_production(snap, p):
    """So MOI phieu, khong mien theo trang thai (B04l, giong K16); kho cong GR + RT. Truoc B04l phieu D019001 bi loai
    vi tuong actualQty chi la ke hoach — B04k chung minh phieu D019001 co actualQty deu la RETURN co nhap that (dong
    RT), phieu actualQty null thi kho cung khong co dong nao -> so ca hai phia van khop."""
    rows = api_gr(snap, p.fac, "/gr/production/search", p.frm, p.to)
    a = _add_total(group(rows, lambda r: r.get("grNo"), {"qty": lambda r: _num(r.get("actualQty"))}), ["qty"])
    k = _add_total(OrderedDict((key, {"qty": v["qty"]}) for key, v in
                               _gr_kho(p, "production", [r.get("grNo") for r in rows if r.get("grNo")]).items()),
                   ["qty"])
    return a, k, ["%d phieu API (trang thai %s)" % (len(rows), _status_count(rows))]


STOCK_PATHS = {"warehouse": ("/stock-closing-report/search", None),
               "line": ("/line-stock-report/search", "line"),
               "supplier": ("/supplier-stock-report/search", "supplier")}


def _stock(snap, p, scope, by_loc):
    path, loc = STOCK_PATHS[scope]
    rows = snap.month(p.fac, path, MONTH)
    if by_loc:
        keyfn = lambda r: "%s %s/%s" % (scope, _code(_get(r, loc, "code")), _code(_get(r, "material", "code")))  # noqa
        kkey = "%s || ' ' || coalesce(location, '-') || '/' || coalesce(material_code, '-')" % lr._lit(scope)
    else:
        # Kho ghi `location` = ma kho (stock), API ghi bin -> so theo vat tu
        keyfn = lambda r: _get(r, "material", "code")  # noqa: E731
        kkey = "material_code"
    a = group(rows, keyfn, {"ton": lambda r: _num(r.get("closingQty"))})
    k = kho("SELECT %s, sum(closing_qty) FROM core.fact_stock_month WHERE factory = %s AND scope = %s AND month = %s "
            "GROUP BY 1" % (kkey, lr._lit(p.fac), lr._lit(scope), lr._lit(MONTH)), ["ton"])
    return a, k


def c_stock_wh(snap, p):
    a, k = _stock(snap, p, "warehouse", False)
    return _add_total(a, ["ton"]), _add_total(k, ["ton"]), []


def c_stock_line_sup(snap, p):
    a, k = OrderedDict(), OrderedDict()
    for scope in ("line", "supplier"):
        sa, sk = _stock(snap, p, scope, True)
        a.update(sa)
        k.update(sk)
        a["%s %s" % (scope, TOTAL)] = {"ton": sum(v["ton"] for v in sa.values())}
        k["%s %s" % (scope, TOTAL)] = {"ton": sum(v["ton"] for v in sk.values())}
    return a, k, []


# B09c2a: cot /stock-closing-report -> cot core.fact_stock_period (phai bang doi_chieu_ky.COT_KHO; test so hai ben).
# Khong import doi_chieu_ky o day: no import check_api -> vong.
STOCK_PERIOD_COLS = OrderedDict(zip(("monthStartQty", "grToWH", "exceptGR", "adjustIncrease", "giToLine", "exceptGI",
                                     "adjustDecrease", "currentQty", "closingQty", "gap"), bc.STOCK_PERIOD_QTY))


# K21 (B09c2b2): TMS 08 (cung nhom snapshot voi K18) + DJVN 07 (ky dong thu hai sau go-live, raw 02/10 co 25 o gap
# khac 0 — kho phai ra DUNG so do, khong phai 0)
STOCK_PERIOD_PERIODS = (TMS08, DJVN07)


def c_stock_period(snap, _p):
    """K21: bien dong ton kho cua ky INVENTORY theo vat tu, 10 cot, moi ky trong STOCK_PERIOD_PERIODS. API tra theo
    NHAN, kho theo vat tu -> gop API theo material.code. Khoa mang tien to nha may + thang (nhu K20): cung ma vat tu
    o hai nha may la hai khoa."""
    cols = list(STOCK_PERIOD_COLS)
    a, k, notes = OrderedDict(), OrderedDict(), []
    for p in STOCK_PERIOD_PERIODS:
        month = p.frm[:7]
        pre = "%s %s " % (p.fac, month)
        ga = group(snap.month(p.fac, STOCK_PATHS["warehouse"][0], month), lambda r: _get(r, "material", "code"),
                   OrderedDict((c, (lambda r, c=c: _num(r.get(c)))) for c in STOCK_PERIOD_COLS))
        gk = kho("SELECT material_code, %s FROM core.fact_stock_period WHERE factory = %s AND month = %s"
                 % (", ".join(STOCK_PERIOD_COLS.values()), lr._lit(p.fac), lr._lit(month)), cols)
        for src, dst in ((ga, a), (gk, k)):
            for key, v in src.items():
                dst[pre + key] = v
            # get(): giong _add_total — khoa thieu cot (dong kho ngan) tinh 0, khong KeyError
            dst[pre + TOTAL] = {c: sum(v.get(c, 0.0) for v in src.values()) for c in cols}
        r = reader_sql("SELECT count(*) || '|' || coalesce(bool_and(start_known)::text, '') "
                       "FROM core.fact_stock_period WHERE factory = %s AND month = %s"
                       % (lr._lit(p.fac), lr._lit(month)))[0].split("|")
        if r[1] == "false":
            # Ky dau: kho khong co ton chot thang truoc -> monthStartQty / currentQty / gap lech API la do thieu so,
            # khong phai anh xa sai
            notes.append("%s: ky %s khong co ton chot thang truoc trong kho (start_known false): monthStartQty kho = 0"
                         % (p.fac, month))
    return a, k, notes


def c_calendar(snap, _p):
    """KHONG loc is_valid: API tra moi doan. Luat rieng cua kho (bao cao loc is_valid) in trong ghi chu."""
    cols = {"doan": lambda i: 1.0, "phut": lambda i: _num(i.get("workTime"))}
    a, k, notes = OrderedDict(), OrderedDict(), []
    for p in (TMS08, DJVN07):
        pre = "%s %s " % (p.fac, p.frm[:7])
        ga = group(api_calendar(snap, p.fac, p.frm, p.to), lambda i: _get(i, "process", "line", "code"), cols)
        gk = kho("SELECT line_code, count(*), sum(minutes) FROM core.fact_work_calendar WHERE %s GROUP BY 1"
                 % _where(p, "date"), list(cols))
        for src, dst in ((ga, a), (gk, k)):
            for key, v in src.items():
                dst[pre + key] = v
            dst[pre + TOTAL] = {c: sum(v[c] for v in src.values()) for c in cols}
        r = reader_sql("SELECT count(*) FILTER (WHERE is_valid) || '|' || coalesce(sum(minutes) FILTER (WHERE is_valid), 0)"
                       " FROM core.fact_work_calendar WHERE %s" % _where(p, "date"))[0].split("|")
        notes.append("%s: neu loc is_valid (luat bao cao cua kho) con %s doan / %s phut" % (pre.strip(), r[0],
                                                                                           fmt(_num(r[1]))))
    return a, k, notes


# ---- K22 kiem nhap IQC (B04b1). /inspection/search loc from/to theo NGAY KE HOACH NHAP (goodReceiptPlan.planDate;
# inspectionTime API luon null), kho chi co ngay KIEM (core.fact_inspection.date) -> khong so duoc theo thang. So theo
# TUNG lan kiem: chon dong kho theo pk.id cua API (= src_id, inspect_kind 'plan'). Dong API pk null la ke hoach chua
# kiem (qty 0) — kho khong co lan kiem nao de so -> bo khoi phep so, in so. Dong kiem khac thang hai phia chi ghi chu.
INSP_COLS = {"dong": lambda r: 1.0, "qty": lambda r: _num(r.get("qty")), "ng": lambda r: _num(r.get("ngQty"))}
NOTE_IDS = 10  # ghi chu liet ke toi da chung nay ma, du roi chi dem


def _note_row(rows, n: int) -> list:
    # Ghi chu khong duoc lam do ca cau (IndexError = traceback = ma 1, trung ma 'lech'): thieu cot -> chuoi rong
    return ((rows[0] if rows else "").split("|") + [""] * n)[:n]


def _not_in(col: str, ids) -> str:
    # NOT IN (NULL) ra NULL -> loai MOI dong: tap API rong thi moi dong kho deu la ngoai tap
    return "%s NOT IN (%s)" % (col, _lits(ids)) if ids else "true"


def api_iqc(snap, p):
    rows = uniq(snap.period(p.fac, "/inspection/search", p.frm, p.to), lambda r: _get(r, "pk", "id"), snap.where)
    # Nhom chup rong hon ky: bo dong co ngay ke hoach ngoai ky. Ngay null giu lai (MES da loc, khong doan bo)
    return [r for r in rows if not _get(r, "goodReceiptPlan", "planDate")
            or _in(_get(r, "goodReceiptPlan", "planDate"), p.frm, p.to)]


def c_iqc(snap, p):
    rows = api_iqc(snap, p)
    done = [r for r in rows if _get(r, "pk", "id") is not None]
    todo = [r for r in rows if _get(r, "pk", "id") is None]
    ids = sorted({str(_get(r, "pk", "id")) for r in done})
    cols = list(INSP_COLS)
    a = _add_total(group(done, lambda r: _get(r, "pk", "id"), INSP_COLS), cols)
    base = "FROM core.fact_inspection WHERE factory = %s AND inspect_kind = 'plan'" % lr._lit(p.fac)
    in_month = "date BETWEEN %s AND %s" % (lr._lit(p.frm), lr._lit(p.to))
    # API khong co lan kiem nao: chon theo pk thi kho cung rong -> DAT gia. Lui ve ngay kiem: kho co dong la lech
    pick_kho = "src_id IN (%s)" % _lits(ids) if ids else in_month
    k = _add_total(kho("SELECT src_id, count(*), sum(qty), sum(ng_qty) %s AND %s GROUP BY 1" % (base, pick_kho), cols),
                   cols)
    notes = ["API %d dong pk null (ke hoach chua kiem, qty %s, NG %s) — kho khong co lan kiem, bo khoi phep so"
             % (len(todo), fmt(sum(INSP_COLS["qty"](r) for r in todo)), fmt(sum(INSP_COLS["ng"](r) for r in todo)))]
    agg = ("count(*) || '|' || coalesce(sum(qty), 0) || '|' || coalesce(sum(ng_qty), 0) || '|' || coalesce("
           "array_to_string((array_agg(src_id || ' ' || coalesce(date::text, 'khong ngay') ORDER BY src_id))[1:%d], "
           "', '), '')" % NOTE_IDS)
    if ids:
        r = _note_row(reader_sql("SELECT %s %s AND src_id IN (%s) AND (date IS NULL OR NOT %s)"
                                 % (agg, base, _lits(ids), in_month)), 4)
        notes.append("API loc theo ngay KE HOACH nhap, kho theo ngay KIEM: %s lan kiem API kiem ngoai %s (qty %s, NG "
                     "%s): %s" % (r[0] or "0", p.frm[:7], fmt(_num(r[1])), fmt(_num(r[2])), r[3] or "-"))
    # Kho kiem trong thang ma ke hoach nhap ngoai tap API (thang khac) + kiem theo NHAN (src_id bang khac, khong so
    # duoc voi pk API) — khong tinh vao phep so, in so de nguoi xem
    r = _note_row(reader_sql("SELECT %s FROM core.fact_inspection WHERE factory = %s AND %s AND (inspect_kind <> 'plan' "
                             "OR %s)" % (agg, lr._lit(p.fac), in_month, _not_in("src_id", ids))), 4)
    notes.append("kho %s lan kiem trong %s ngoai tap API (ke hoach thang khac / kiem theo nhan; qty %s, NG %s): %s"
                 % (r[0] or "0", p.frm[:7], fmt(_num(r[1])), fmt(_num(r[2])), r[3] or "-"))
    return a, k, notes


# ---- K23 bao tri dinh ky PM (B04b1). pmNo KHONG duy nhat trong kho (TMS: 540 phieu / 490 pm_no — MES dung lai so
# phieu) -> chon dong kho theo pk.id (= src_id), khoa hien thi pmNo. `lam` = pmResult true <-> done (kho); actualPMDate
# co ma pmResult null (3 phieu TMS 07) la chua xong o ca hai ben. Cot ky MES loc chua ro (phieu pmplanDate null van
# ra) -> KHONG loc ngay phia API. Phieu kho ngoai tap API chi ghi chu, KHONG vao phep so (cho chu SP — H20).
PM_COLS = {"phieu": lambda r: 1.0, "lam": lambda r: 1.0 if r.get("pmResult") is True else 0.0}
_PM_STATUSES = tuple(("approvalStatuses", s) for s in ("D018001", "D018002", "D018003", "D018004"))


def c_pm(snap, p):
    rows = uniq(snap.period(p.fac, "/pm-result/search", p.frm, p.to), lambda r: _get(r, "pk", "id"), snap.where)
    keyed = [r for r in rows if _get(r, "pk", "id") is not None]
    ids = sorted({str(_get(r, "pk", "id")) for r in keyed})
    cols = list(PM_COLS)
    a = _add_total(group(keyed, lambda r: r.get("pmNo"), PM_COLS), cols)
    base = "FROM core.fact_maintenance WHERE factory = %s" % lr._lit(p.fac)
    in_month = "plan_date BETWEEN %s AND %s" % (lr._lit(p.frm), lr._lit(p.to))
    pick_kho = "src_id IN (%s)" % _lits(ids) if ids else in_month
    k = _add_total(kho("SELECT pm_no, count(*), count(*) FILTER (WHERE done) %s AND %s GROUP BY 1" % (base, pick_kho),
                       cols), cols)
    notes = []
    if len(keyed) != len(rows):
        notes.append("API %d phieu pk null — khong chon duoc dong kho, bo khoi phep so" % (len(rows) - len(keyed)))
    r = reader_sql("SELECT coalesce(app_status, '-') || ' ' || CASE WHEN done THEN 'da lam' ELSE 'chua lam' END || "
                   "' ' || count(*) %s AND %s AND %s GROUP BY coalesce(app_status, '-'), done ORDER BY 1"
                   % (base, in_month, _not_in("src_id", ids)))
    n = sum(int(_num(x.rsplit(" ", 1)[-1])) for x in r if x.rsplit(" ", 1)[-1].isdigit())
    notes.append("kho them %d phieu ke hoach %s ngoai tap API (%s) — KHONG vao phep so, cho H20"
                 % (n, p.frm[:7], ", ".join(r) or "-"))
    return a, k, notes


Cau = namedtuple("Cau", "code title period run")
CAU = [
    Cau("K01", "lenh SX theo line (ke hoach / thuc te / so lenh / loi MANUAL)", TMS08, c_po_line),
    Cau("K02", "lenh SX theo line (loi MANUAL)", DJVN07, c_po_line),
    Cau("K03", "ty le dat ke hoach theo line (%)", TMS08, c_po_pct),
    Cau("K04", "lenh SX theo model (modelId.parentCode = model_code, loi MANUAL)", TMS08, c_po_model),
    Cau("K05", "tong lenh SX, loi MANUAL (TMS 08, TMS 07, DJVN 07)", None, c_po_total),
    Cau("K06", "lenh SX theo line (loi MANUAL)", TMS07, c_po_line),
    Cau("K07", "loi thanh pham MANUAL theo line", TMS08, c_defect(_line_of_defect, "line_code")),
    Cau("K08", "loi thanh pham MANUAL theo trieu chung", TMS08, c_defect(_symptom_of_defect, "symptom_code")),
    Cau("K09", "loi thanh pham MANUAL theo line", TMS07, c_defect(_line_of_defect, "line_code")),
    Cau("K10", "loi thanh pham MANUAL theo line", DJVN07, c_defect(_line_of_defect, "line_code")),
    Cau("K11", "dung MAY theo may (phut)", TMS08,
        c_loss("machine", "/loss-time/machine/search-v2", lambda r: _get(r, "equipmentID", "code"), "equipment_code")),
    Cau("K12", "dung SAN XUAT theo tram (phut)", TMS08,
        c_loss("production", "/production/search-v2", lambda r: _get(r, "workStation", "code"), "workstation_code")),
    Cau("K13", "dung MAY theo may (phut)", TMS07,
        c_loss("machine", "/loss-time/machine/search-v2", lambda r: _get(r, "equipmentID", "code"), "equipment_code")),
    Cau("K14", "dung SAN XUAT theo tram (phut)", TMS07,
        c_loss("production", "/production/search-v2", lambda r: _get(r, "workStation", "code"), "workstation_code")),
    Cau("K15", "dung MAY theo may (phut)", DJVN07,
        c_loss("machine", "/loss-time/machine/search-v2", lambda r: _get(r, "equipmentID", "code"), "equipment_code")),
    Cau("K16", "nhap MUA theo phieu (plan_no = grNo)", TMS08, c_gr_purchase),
    Cau("K17", "nhap SAN XUAT theo phieu (plan_no = grNo, moi trang thai)", TMS08, c_gr_production),
    Cau("K18", "ton cuoi ky kho (warehouse) theo vat tu, thang " + MONTH, TMS08, c_stock_wh),
    Cau("K19", "ton cuoi ky line / gia cong theo (noi, vat tu), thang " + MONTH, TMS08, c_stock_line_sup),
    Cau("K20", "lich lam viec theo line (so doan / phut, KHONG loc is_valid), TMS 08 + DJVN 07", None, c_calendar),
    Cau("K21", "bien dong ton kho ky INVENTORY theo vat tu (10 cot /stock-closing-report), TMS 08 + DJVN 07", None,
        c_stock_period),
    Cau("K22", "kiem nhap IQC theo lan kiem (pk API = src_id; so dong / qty / NG)", TMS06, c_iqc),
    Cau("K23", "bao tri dinh ky PM theo phieu (pk API = src_id; so phieu / da lam)", TMS07, c_pm),
]

# Yeu cau API ma job dem (chup_api, B05) chup de 23 cau tren co nhom dung duoc. Dat canh CAU de sua cau nao thi thay
# ngay phai sua ca day; test_chup_api chay tung cau tren snapshot gia de chac moi (nha may, duong dan, ky) deu duoc phu.
# folder = thu muc snapshot (TMS/DJVN); params them sau factoryCode + factoryPks, "{pks}" = factoryPks cua nha may.
# TMS 07 va 08 chung mot yeu cau 07-01..08-31: period() chi can from/to phu kin ky -> it luot MES hon.
YeuCau = namedtuple("YeuCau", "folder path params")
PKS = "{pks}"
_TMS78 = (("from", TMS07.frm), ("to", TMS08.to))
_TMS08 = (("from", TMS08.frm), ("to", TMS08.to))
_DJVN07 = (("from", DJVN07.frm), ("to", DJVN07.to))
_GR_STATUSES = tuple(("grStatuses", s) for s in ("D019001", "D019002", "D019003", "D019004", "D019005", "D019007"))
_PO_PARAMS = (("factoryPk", PKS), ("state", "RUNNING"))
YEU_CAU_CHUP = (
    YeuCau("TMS", "/productionOrder/search", _PO_PARAMS + _TMS78),
    YeuCau("TMS", "/process-defect/search-v2", _TMS78),
    YeuCau("TMS", "/loss-time/machine/search-v2", _TMS78),
    YeuCau("TMS", "/production/search-v2", _TMS78),
    YeuCau("TMS", "/gr/purchase/search", _TMS08 + _GR_STATUSES),
    YeuCau("TMS", "/gr/production/search", _TMS08 + _GR_STATUSES),
    YeuCau("TMS", STOCK_PATHS["warehouse"][0], (("month", MONTH),)),
    YeuCau("TMS", STOCK_PATHS["line"][0], (("month", MONTH), ("searchType", "line"))),
    YeuCau("TMS", STOCK_PATHS["supplier"][0], (("month", MONTH), ("searchType", ""))),
    YeuCau("TMS", "/work-calendar/search", _TMS08),
    # K22 / K23 (B04b1): dung tham so cua snapshot 18/09; MES 10/10 tra cung 92 phieu PM co / khong approvalStatuses
    YeuCau("TMS", "/inspection/search", (("from", TMS06.frm), ("to", TMS06.to))),
    YeuCau("TMS", "/pm-result/search", (("from", TMS07.frm), ("to", TMS07.to)) + _PM_STATUSES),
    YeuCau("DJVN", "/productionOrder/search", _PO_PARAMS + _DJVN07),
    YeuCau("DJVN", "/process-defect/search-v2", _DJVN07),
    YeuCau("DJVN", "/loss-time/machine/search-v2", _DJVN07),
    YeuCau("DJVN", "/work-calendar/search", _DJVN07),
    # K21 DJVN 07 (B09c2b2)
    YeuCau("DJVN", STOCK_PATHS["warehouse"][0], (("month", DJVN07.frm[:7]),)),
)
# Nhom chon duoc chup som hon raw moi nhat qua so ngay nay -> CANH BAO (job dem ngung chup ma van DAT tren ban cu)
WARN_DAYS = 8


# ----------------------------------------------------------------------------- so sanh
def tol(api: float) -> float:
    return max(REL_TOL * abs(api), ABS_TOL)


def compare(a: dict, k: dict) -> list:
    """[(khoa, cot, kho, api)] lech qua dung sai. Khoa/cot thieu mot ben = 0 o ben do."""
    out = []
    for key in list(a) + [x for x in k if x not in a]:
        va, vk = a.get(key, {}), k.get(key, {})
        for c in list(va) + [x for x in vk if x not in va]:
            x, y = vk.get(c, 0.0), va.get(c, 0.0)
            # NaN > gi cung False: khong chan thi NaN o mot / hai ben thanh DAT gia (B04j)
            if not (math.isfinite(x) and math.isfinite(y)) or abs(x - y) > tol(y):
                out.append((key, c, x, y))
    return out


def fmt(v: float) -> str:
    s = ("%.6f" % v).rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _summary(a: dict, k: dict) -> str:
    """So khoa + moi dong tong (hoac moi khoa neu cau khong co dong tong, vd K05) dang `cot kho x / API y`."""
    keys = list(a) + [x for x in k if x not in a]
    shown = [x for x in keys if TOTAL in x] or keys
    parts = ["%d khoa" % len([x for x in keys if TOTAL not in x])]
    for key in shown:
        label = key.replace(TOTAL, "").strip()
        for c in list(a.get(key) or k.get(key) or {}):
            parts.append("%s%s kho %s / API %s" % (label + " " if label else "", c, fmt(k.get(key, {}).get(c, 0.0)),
                                                   fmt(a.get(key, {}).get(c, 0.0))))
    return "; ".join(parts)


def pick(only) -> list:
    """Cau se chay. `only` = ma cau (khong phan biet hoa/thuong); ma la hay rong -> CantCheck: bo qua het roi bao
    'DAT 0/0' ma 0 la DAT gia (tester B04)."""
    if only is None:
        return list(CAU)
    want = {str(x).strip().upper() for x in only}
    known = {c.code for c in CAU}
    odd = sorted(want - known)
    if odd or not want:
        raise CantCheck("--cau khong hop le: %s (co %s..%s)" % (", ".join(repr(x) for x in odd) or "rong",
                                                                CAU[0].code, CAU[-1].code))
    return [c for c in CAU if c.code in want]


def raw_days(src: dict) -> dict:
    """{ma nha may: ngay (date) cua DB raw ma sun_core dung}. Ten DB khong doc duoc -> bo nha may do (khong canh bao)."""
    out = {}
    for folder, fac in FOLDERS.items():
        p = lr.parse_raw(src.get(bc.SUN_CORE_SRC.get(folder), ""))
        if p:
            out[fac] = datetime.strptime(p[1], "%Y%m%d").date()
    return out


def stale(used_at, raw: dict, warn_days: int) -> list:
    """[(nha may, ngay chup, so ngay)] cua nhom chup som hon raw qua `warn_days` ngay."""
    out = []
    for fac, recorded in used_at:
        when = Snapshots._when(recorded)
        if fac in raw and when is not None:
            age = (raw[fac] - when.date()).days
            if age > warn_days:
                out.append((fac, when.date().isoformat(), age))
    return out


def newer(used_at, raw: dict) -> list:
    """[(nha may, ngay chup VN, ngay raw)] cua nhom chup SAU ngay backup raw (B31b): API co the da co loi / lenh moi ma
    kho chua co -> LECH la that nhung phai ghi ro nguon moi hon, KHONG noi dung sai."""
    out = []
    for fac, recorded in used_at:
        when = Snapshots._when(recorded)
        if fac in raw and when is not None and when.astimezone(VN).date() > raw[fac]:
            item = (fac, when.astimezone(VN).date().isoformat(), raw[fac].isoformat())
            if item not in out:
                out.append(item)
    return out


def run(snap_dir: str, only=None, out=print, warn_days: int = WARN_DAYS, nguon: str = NGUON_CORE) -> int:
    global _nguon
    if nguon not in NGUONS:
        out("KET QUA: KHONG KIEM DUOC — --nguon %r (co %s)" % (nguon, ", ".join(NGUONS)))
        return EXIT_CANT
    _nguon = nguon
    try:
        return _run(snap_dir, only, out, warn_days)
    finally:
        # Test goi run() lien tiep: nguon cua lan truoc khong duoc lot sang lan sau
        _nguon = NGUON_CORE


def _run(snap_dir: str, only, out, warn_days: int) -> int:
    try:
        cau = pick(only)
        src = source_of_core()
        snap = Snapshots(snap_dir)
    except CantCheck as e:
        out("KHONG KIEM DUOC: %s" % e)
        out("KET QUA: KHONG KIEM DUOC — %s" % e)
        return EXIT_CANT
    nguon = ", ".join("%s=%s" % kv for kv in sorted(src.items()))
    rec = sorted(r[:10] for r in snap.recorded if r)
    raw = raw_days(src)
    out("NGUON %s (sun_reader): %s" % (CORE_DB, nguon))
    if _nguon == NGUON_FACTS:
        out("SO KHO: K01-K17 tu bang gop %s.facts_daily_* (B08); K18-K23 tu bang goc" % bc.SUN_CORE_VIEW)
    out("SNAPSHOT %s: %d file, chup %s..%s" % (snap_dir, snap.files, rec[0] if rec else "?", rec[-1] if rec else "?"))
    out("DUNG SAI: |kho - API| <= max(%s%% * |API|, %s)" % (fmt(REL_TOL * 100), ABS_TOL))
    ok, bad, old = [], [], []
    for c in cau:
        head = "%s %s" % ((c.period.fac + " " + c.period.frm[:7]) if c.period else "", c.title)
        snap.used, snap.used_at = [], []
        try:
            a, k, notes = c.run(snap, c.period)
        except CantCheck as e:
            out("%s KHONG KIEM DUOC  %s — %s" % (c.code, head.strip(), e))
            for u in snap.used:
                out("    nhom: %s" % u)
            out("KET QUA: KHONG KIEM DUOC — %s: %s | nguon %s" % (c.code, e, nguon))
            return EXIT_CANT
        diffs = compare(a, k)
        (bad if diffs else ok).append(c.code)
        out("%s %s  %s — %s" % (c.code, "SAI" if diffs else "DAT", head.strip(), _summary(a, k)))
        new = newer(snap.used_at, raw)
        tag = (" (du lieu moi hon kho: %s)" % ", ".join("%s chup %s > raw %s" % n for n in new)) if new else ""
        for key, col, x, y in diffs:
            out("    LECH %s khoa=%s cot=%s kho=%s API=%s (|lech| %s > dung sai %s)%s"
                % (c.code, key, col, fmt(x), fmt(y), fmt(abs(x - y)), fmt(tol(y)), tag))
        for u in snap.used:
            out("    nhom: %s" % u)
        for n in notes:
            out("    ghi chu: %s" % n)
        # Chi canh bao, khong doi ma: so ky da dong khong doi nen ban cu van so dung; nhung job dem ngung chup thi
        # nguoi van hanh phai biet (B04f)
        for fac, day, age in stale(snap.used_at, raw, warn_days):
            out("    CANH BAO: %s nhom chup %s, som hon raw %s %d ngay (> %d) — job dem ngung chup snapshot?"
                % (fac, day, raw[fac].isoformat(), age, warn_days))
            if c.code not in old:
                old.append(c.code)
    n = len(ok) + len(bad)
    out("KET QUA: %s %d/%d cau khop%s | nguon %s%s | snapshot %s%s"
        % ("DAT" if not bad else "SAI", len(ok), n, (" — lech " + ", ".join(bad)) if bad else "", nguon,
           " (facts_daily)" if _nguon == NGUON_FACTS else "",
           rec[-1] if rec else "?",
           (" | CANH BAO snapshot cu hon raw > %d ngay: %s" % (warn_days, ", ".join(old))) if old else ""))
    return EXIT_OK if not bad else EXIT_DIFF


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Kiem khop kho sun_core voi snapshot API MES (23 cau lop A)")
    ap.add_argument("--snap", default=None, help="thu muc snapshot (mac dinh $%s hoac tests/eval/snapshots)" % SNAP_ENV)
    ap.add_argument("--cau", action="append", default=None, help="chi cau nay (vd K07), lap lai duoc")
    ap.add_argument("--canh-bao-ngay", type=int, default=WARN_DAYS,
                    help="canh bao khi nhom snapshot chon duoc chup som hon raw qua so ngay nay (mac dinh %d)" % WARN_DAYS)
    ap.add_argument("--nguon", choices=NGUONS, default=NGUON_CORE,
                    help="so kho tu bang goc (core, mac dinh) hay bang gop facts_daily_* (facts, B08)")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    snap = a.snap or snap_root()
    return run(snap, set(a.cau) if a.cau else None, warn_days=a.canh_bao_ngay, nguon=a.nguon)


if __name__ == "__main__":
    sys.exit(main())
