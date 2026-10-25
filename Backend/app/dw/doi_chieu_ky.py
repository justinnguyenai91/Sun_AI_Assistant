# -*- coding: utf-8 -*-
"""B09c1 — Doi chieu ma D026 (t_stock_movement_adjustment_history) voi cot /stock-closing-report theo VAT TU. CHI DOC.

  python -m app.dw.doi_chieu_ky --thang 2026-08 --snap <file/thu muc .json.gz> ...
  python -m app.dw.doi_chieu_ky --chup 2026-07 2026-06 [--env-mes <file>]   # goi MES that, tran 4 luot, ghi mkdtemp
  python -m app.dw.doi_chieu_ky --thang 2026-08 --snap ... --bo-deleted khong # thu tinh ca dong DELETED
  python -m app.dw.doi_chieu_ky --nha-may DJVN --thang 2026-08 --snap ...     # raw_djvn_*, core_djvn, factoryCode DJVN1

Cach tinh (chu SP 01/10: bao cao ton kho MES tong hop tu chinh bang lich su nay, cat theo GIO dong ky):
  * Ky = core_<nm>.dim_period closing_type = 'INVENTORY' (BAT BUOC loc loai ky: moi thang co 4 loai ky
    INVENTORY/PRODUCTION/PURCHASE/MATERIAL, quen loc la noi 4 lan -> so nhan 4). Dong vao ky khi
    start_utc <= process_time < end_utc (process_time luu UTC).
  * Raw gom theo vat tu x operation_type x dau(stock_qty_change) x DELETED; vat tu = nhan -> chi tiet nhan -> vat tu
    (du phong ke hoach nhap), cung duong noi voi core_90_onhand. B09c2b6 (chu SP 04/10): bo dong cua nhan DELETED
    hoac dot in (t_label_detail) DELETED — MES bo (build_core.label_live).
  * ANH_XA dat tung (ma, dau) vao mot cot API kem he so; monthStartQty = ton cuoi ky truoc o fact_stock_month
    (scope warehouse), ma vat tu = ma DANH MUC qua material_id (_DM_MA), khong lay chuoi material_code cua bang chot.
  * Do tren TMS 2024-07 + 2026-05..08 (moi nhan): currentQty = dau ky + cac cot nhap - cac cot xuat (ton TINH); closingQty = ton
    CHOT cua thang (t_stock_closing_report_closing_qty = fact_stock_month thang do), KHONG phai cong thuc; gap =
    closingQty - currentQty. Hai so lech nhau khi ton chot khac ton tinh (vd TMS 07 T66640C nhan o PCNG: +42).
  * API tra theo NHAN -> gop theo material.code. Dung sai giong check_api: max(0,2% |API|, 1e-6).
  * B09c2a: mes_core.fact_stock_period (core_75) dung bang CASE viet tay; build_core --check tinh lai bang ANH_XA /
    ap_anh_xa / them_ton / sql_dong cua file nay (hai duong doc lap) -> sua anh xa phai sua CA HAI noi.

DB: raw (moi nhat hoac --raw) va sun_core, deu qua `BEGIN READ ONLY` bang DW_PG_EXEC / DW_PG_USER nhu lenh dw khac.
--chup: chup_api.chup_one + Budget(4) — MOT tran cho ca lan chay (nhieu thang chung 4 luot), ghi vao thu muc
mkdtemp moi (KHONG phai DW_API_SNAPSHOTS: check_api / eval khong duoc thay ban chup nay), khong xoa gi.
Ma thoat: 0 = moi cot khop; 1 = co cot lech; 2 = khong doi chieu duoc (thieu ky / snapshot / DB).
"""
import argparse
import contextlib
import gzip
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from collections import OrderedDict

from app.dw import check_api as ca
from app.dw import load_raw as lr

COLS_API = ("monthStartQty", "grToWH", "exceptGR", "adjustIncrease", "giToLine", "exceptGI", "adjustDecrease",
            "currentQty", "closingQty", "gap")
# Cot nhap (+) va xuat (-) cua cong thuc ton cuoi; API tra so DUONG o ca hai phia
COT_NHAP = ("grToWH", "exceptGR", "adjustIncrease")
COT_XUAT = ("giToLine", "exceptGI", "adjustDecrease")
STOCK_PATH = "/stock-closing-report/search"

# (cot, dau dong, he so). dau: '*' moi dong, '+' / '-' chi dong stock_qty_change duong / am. He so -1 vi raw ghi xuat
# AM ma API tra cot xuat DUONG. Chot tren TMS 2024-07 + 2026-05..08 — ty le khop theo vat tu: docs/kho-du-lieu-MES.md muc B09c1.
ANH_XA = OrderedDict([
    ("D026001", (("grToWH", "*", 1),)),                                  # NORMAL G/R
    ("D026010", (("grToWH", "*", 1),)),                                  # CANCEL G/R: dong am -> giam nhap (TMS 06)
    ("D026002", (("giToLine", "*", -1),)),                               # NORMAL G/I
    ("D026011", (("giToLine", "*", -1),)),                               # CANCEL G/I: dong duong -> giam xuat
    ("D026012", (("exceptGR", "*", 1),)),                                # RETURN
    ("D026013", (("exceptGR", "*", 1),)),                                # CANCEL RETURN: dong am -> giam nhap
    # GR w/t PO: chu SP 01/10 "khong chung cot grToWH" — do duoc la exceptGR (TMS 05/06/07)
    ("D026008", (("exceptGR", "*", 1),)),
    ("D026007", (("exceptGI", "*", -1),)),                               # GI w/t PO
    # STOCK MOVE: chu SP 01/10 — khac kho = 1 dong am kho nguon + 1 dong duong kho dich; cung kho ghi 0
    ("D026009", (("exceptGR", "+", 1), ("exceptGI", "-", -1))),
    ("D026006", (("adjustIncrease", "+", 1), ("adjustDecrease", "-", -1))),  # ADJUST
])
# Ma da thay trong ky nhung KHONG vao cot nao: BLOCK/RELEASE luon ghi 0; SPLIT / MERGE la cap -/+ giua hai nhan cung
# vat tu — gop theo vat tu thi bu nhau, xep vao cot nao cung "khop", nen ty le theo vat tu KHONG chung minh duoc (muon
# chot phai so theo nhan). MERGE chi co o TMS 2024-07. D026014 PM ALLOCATION: chu SP 02/10 "bo" (0 dong o ca hai nha
# may toi raw 30/09 - 01/10) -> khong vao cot nao, khong con la ma la.
CHUA_CHUNG_MINH = ("D026003", "D026004")
BO_QUA = OrderedDict([("D026003", "SPLIT"), ("D026004", "MERGE"), ("D026005", "BLOCK/RELEASE"),
                      ("D026014", "PM ALLOCATION")])
# Cot API -> cot cua mes_core.fact_stock_period (B09c2a): cung thu tu voi build_core.STOCK_PERIOD_QTY (--check so
# theo vi tri) va check_api.STOCK_PERIOD_COLS (K21)
COT_KHO = OrderedDict(zip(COLS_API, ca.bc.STOCK_PERIOD_QTY))
TEN_MA = {"D026001": "NORMAL G/R", "D026002": "NORMAL G/I", "D026003": "SPLIT", "D026004": "MERGE",
          "D026005": "BLOCK/RELEASE", "D026006": "ADJUST", "D026007": "GI w/t PO", "D026008": "GR w/t PO",
          "D026009": "STOCK MOVE", "D026010": "CANCEL G/R", "D026011": "CANCEL G/I", "D026012": "RETURN",
          "D026013": "CANCEL RETURN", "D026014": "PM ALLOCATION"}
# Tran luot MES cua B09c1 (dieu phoi cap 4 cho ca viec)
TRAN_MES = 4
QUERY_TIMEOUT = 300
EXIT_OK, EXIT_DIFF, EXIT_CANT = 0, 1, 2
# Thang ky dang MES ghi (YYYY-MM). '2026-8' / '08/2026' MES van tra 200 rong -> ton luot ma chac chan KhongDoiChieu
# [0-9] chu khong \d: \d khop ca chu so Unicode ('２０２６', '٢٠٢٦') -> lot qua kiem, ton luot MES. Nam 2000-2099: ngoai
# khoang (vd '0000-01') chac chan ky rong ma van ton luot (dieu phoi chot 02/10)
THANG_RX = re.compile(r"^20[0-9]{2}-(0[1-9]|1[0-2])$")


def thang_sai(thangs) -> list:
    """Cac thang khong dung dang YYYY-MM (giu thu tu) — kiem TRUOC moi buoc ton luot MES / hoi DB."""
    # fullmatch: '$' cua match() van nhan '2026-08\n'
    return [t for t in thangs if not isinstance(t, str) or not THANG_RX.fullmatch(t)]


class KhongDoiChieu(Exception):
    """Ma 2: thieu ky / snapshot / DB — khong phai lech."""


# ----------------------------------------------------------------------------- tinh thuan (test duoc khong DB)
def dau_cua(q: float) -> str:
    return "+" if q > 0 else "-" if q < 0 else "0"


def ap_anh_xa(dong, bo_deleted=True, anh_xa=None):
    """dong = [(vat_tu, ma, dau, deleted, so_dong, tong)] -> (kho {vat_tu: {cot: so}}, ngoai {ma: [so_dong, tong]},
    cham {ma: set(vat_tu co stock_qty_change khac 0)}). Ma chua co trong ANH_XA / BO_QUA vao `ngoai` (khong doan cot).
    """
    anh_xa = ANH_XA if anh_xa is None else anh_xa
    kho, ngoai, cham = OrderedDict(), OrderedDict(), {}
    for vt, ma, dau, deleted, n, q in dong:
        if deleted and bo_deleted:
            continue
        if ma in anh_xa:
            if q:
                cham.setdefault(ma, set()).add(vt)
            for cot, chon, he in anh_xa[ma]:
                if chon == "*" or chon == dau:
                    v = kho.setdefault(vt, {c: 0.0 for c in COLS_API})
                    v[cot] += he * q
        elif ma in BO_QUA:
            # Van ghi vat tu cham toi de in so vat tu (SPLIT/MERGE: chi la so dem, khong phai bang chung)
            if q:
                cham.setdefault(ma, set()).add(vt)
        else:
            g = ngoai.setdefault(ma, [0, 0.0])
            g[0] += n
            g[1] += q
    return kho, ngoai, cham


def them_ton(kho, ton_dau, ton_chot=None):
    """monthStartQty = ton chot ky truoc; currentQty = cong thuc; closingQty = ton chot CHINH ky (khong co thi None
    -> lay cong thuc, chi dung cho test); gap = closingQty - currentQty. Vat tu chi co ton cung vao."""
    for vt, q in ton_dau.items():
        kho.setdefault(vt, {c: 0.0 for c in COLS_API})["monthStartQty"] += q
    for vt in ton_chot or {}:
        kho.setdefault(vt, {c: 0.0 for c in COLS_API})
    for vt, v in kho.items():
        v["currentQty"] = v["monthStartQty"] + sum(v[c] for c in COT_NHAP) - sum(v[c] for c in COT_XUAT)
        v["closingQty"] = v["currentQty"] if ton_chot is None else ton_chot.get(vt, 0.0)
        v["gap"] = v["closingQty"] - v["currentQty"]
    return kho


def api_theo_vat_tu(rows):
    """Dong API (moi dong mot nhan) -> {material.code: {cot: tong}}. So hong -> KhongDoiChieu (khong tinh la 0)."""
    out = OrderedDict()
    for r in rows:
        vt = ca._code(ca._get(r, "material", "code"))
        v = out.setdefault(vt, {c: 0.0 for c in COLS_API})
        for c in COLS_API:
            try:
                v[c] += ca._num(r.get(c))
            except ca.CantCheck as e:
                raise KhongDoiChieu("API %s nhan %s cot %s: %s" % (vt, r.get("labelNo"), c, e))
    return out


def khop(x: float, y: float) -> bool:
    """x = kho, y = API; dung sai cua check_api."""
    return math.isfinite(x) and math.isfinite(y) and abs(x - y) <= ca.tol(y)


def so_sanh(api, kho, cols=COLS_API):
    """{cot: (so vat tu khop, so vat tu co so, [(vat_tu, kho, api)])}. Chi dem vat tu khac 0 o it nhat mot ben:
    vat tu 0 = 0 khop hien nhien, dem vao lam ty le dep gia."""
    out = OrderedDict()
    keys = list(api) + [k for k in kho if k not in api]
    for c in cols:
        ok, tong, lech = 0, 0, []
        for vt in keys:
            x, y = kho.get(vt, {}).get(c, 0.0), api.get(vt, {}).get(c, 0.0)
            # Du so float (vd gap = 1e-10 sau phep tru) khong phai "co so"
            if abs(x) <= ca.ABS_TOL and abs(y) <= ca.ABS_TOL:
                continue
            tong += 1
            if khop(x, y):
                ok += 1
            else:
                lech.append((vt, x, y))
        out[c] = (ok, tong, lech)
    return out


def ty_le_theo_ma(api, kho, cham, anh_xa=None):
    """{ma: (khop, tong)}: tren cac vat tu ma do cham toi (so khac 0), vat tu khop khi MOI cot ma do do vao deu khop.
    Ma BO_QUA: khop khi moi cot nhap/xuat deu khop — voi CHUA_CHUNG_MINH (cap +/- cung vat tu) luon dung, vo nghia."""
    anh_xa = ANH_XA if anh_xa is None else anh_xa
    out = OrderedDict()
    muc = [(ma, sorted({c for c, _, _ in dich})) for ma, dich in anh_xa.items()]
    muc += [(ma, list(COT_NHAP + COT_XUAT)) for ma in BO_QUA]
    for ma, cots in muc:
        vts = sorted(cham.get(ma, ()))
        ok = sum(1 for vt in vts if all(khop(kho.get(vt, {}).get(c, 0.0), api.get(vt, {}).get(c, 0.0))
                                        for c in cots))
        out[ma] = (ok, len(vts))
    return out


def pct(ok: int, tong: int) -> str:
    return "%.1f%%" % (100.0 * ok / tong) if tong else "-"


# ----------------------------------------------------------------------------- snapshot API
def _files(paths):
    for p in paths:
        if os.path.isdir(p):
            for d, _, names in sorted(os.walk(p)):
                for n in sorted(names):
                    if n.endswith(".json.gz") and not n.startswith("."):
                        yield os.path.join(d, n)
        else:
            yield p


def doc_api(paths, thang: str, nha_may: str = "FAC01"):
    """Dong API cua /stock-closing-report thang `thang`, nha may `nha_may` (factoryCode) tu cac file/thu muc.
    Nhom = (thu muc chua file, lan chup); trong mot thu muc, trang cach trang lien truoc > ca.CAPTURE_GAP la lan chup
    khac (nhu check_api) — khong bao gio tron trang cua hai lan chup. Lay nhom DU trang moi nhat; khong nhom nao du
    -> KhongDoiChieu. Tra (dong, mo ta nguon).
    Chi nhan ban ghi co DUNG bo tham so cua bao cao day du (ngoai page/size): factoryCode, factoryPks =
    chup_api.DEFAULT_PKS[nha_may], month. Ban co them bo loc (vd materialCode) hay factoryPks khac la tap con / pham vi
    khac — moi hon thi truoc day duoc chon am tham thay ban day du (cung loai loi tron nha may)."""
    from app.dw import chup_api
    pks = chup_api.DEFAULT_PKS.get(nha_may)
    can_khoa = {"factoryCode": nha_may, "factoryPks": pks, "month": thang}
    trangs = {}  # (thu muc, bo tham so tru trang) -> [(luc, so, tong, rows, size)]
    bo = 0
    for f in _files(paths):
        try:
            with gzip.open(f, "rt", encoding="utf-8") as fh:
                rec = json.load(fh)
            cap = [(str(k), str(v)) for k, v in rec.get("params") or []]
        except (OSError, EOFError, ValueError, TypeError, AttributeError) as e:
            raise KhongDoiChieu("snapshot hong %s: %s" % (f, e))
        params = dict(cap)
        if not str(rec.get("path") or "").endswith(STOCK_PATH) or params.get("month") != thang \
                or params.get("factoryCode") != nha_may or rec.get("status") != 200:
            continue
        loc = sorted(kv for kv in cap if kv[0] not in ca.PAGE_KEYS)
        # Khoa lap (hai factoryCode...) cung la ban ghi la: dict() giu gia tri cuoi, so sanh tap khoa se lot
        if dict(loc) != can_khoa or len(loc) != len(can_khoa):
            bo += 1
            continue
        try:
            data = json.loads(rec["body"]).get("data")
        except (ValueError, KeyError, AttributeError) as e:
            raise KhongDoiChieu("snapshot hong %s: %s" % (f, e))
        if isinstance(data, dict) and isinstance(data.get("content"), list):
            so, tong, rows = data.get("number"), data.get("totalPages"), data["content"]
            # bool la int; None / chuoi lam sorted() va so sanh trang vo bang TypeError (traceback = ma 1, trung 'lech')
            if not all(isinstance(x, int) and not isinstance(x, bool) and x >= 0 for x in (so, tong)):
                raise KhongDoiChieu("snapshot %s: number / totalPages khong phai so nguyen >= 0 (%r / %r)"
                                    % (f, so, tong))
        elif isinstance(data, list):
            try:
                so = int(params.get("page") or 0)
            except ValueError:
                raise KhongDoiChieu("snapshot %s: page %r khong phai so" % (f, params.get("page")))
            tong, rows = None, data
        else:
            raise KhongDoiChieu("snapshot %s: data khong phai danh sach / trang" % f)
        luc = str(rec.get("recorded_at") or "")
        trangs.setdefault((os.path.dirname(f), tuple(loc)), []).append((luc, so, tong, rows, params.get("size")))
    if not trangs:
        raise KhongDoiChieu("khong co snapshot %s month=%s factoryCode=%s factoryPks=%s (dung bo tham so day du) trong "
                            "%s%s" % (STOCK_PATH, thang, nha_may, pks, ", ".join(paths),
                                      " — bo %d ban ghi co tham so loc / factoryPks khac" % bo if bo else ""))
    # Bo loc tren chi de lot MOT bo tham so; con nhieu bo la mau thuan (khong biet ban nao la bao cao day du)
    if len({k[1] for k in trangs}) > 1:
        raise KhongDoiChieu("snapshot thang %s co %d bo tham so khac nhau: %s" % (
            thang, len({k[1] for k in trangs}), "; ".join(sorted({repr(k[1]) for k in trangs}))))
    nhom = []
    for (d, _), ds in trangs.items():
        ds.sort(key=lambda x: x[0])
        lan, truoc = [], None
        for x in ds:
            when = ca.Snapshots._when(x[0])
            if lan and (when is None or truoc is None or when - truoc > ca.CAPTURE_GAP):
                nhom.append((d, lan))
                lan = []
            lan.append(x)
            truoc = when
        nhom.append((d, lan))
    hong = []
    for d, lan in sorted(nhom, key=lambda dl: dl[1][-1][0], reverse=True):
        tong = {x[2] for x in lan if x[2] is not None}
        # Ky rong hop le: totalPages 0, content [] -> van can trang 0 (giong chup_one: max(total, 1))
        can = max(max(tong), 1) if tong else 1
        so = sorted(x[1] for x in lan)
        if len(tong) > 1 or so != list(range(can)):
            hong.append("%s chup %s: co trang %s, can %d" % (d, lan[-1][0], so, can))
            continue
        rows = [r for x in sorted(lan, key=lambda x: x[1]) for r in x[3] if isinstance(r, dict)]
        canh_bao = ""
        size = lan[0][4]
        # API tra danh sach tran (khong phan trang): dung bang size co the da bi cat — khong co totalPages de biet
        if not tong and size and size.isdigit() and len(rows) >= int(size):
            canh_bao = " CANH BAO: %d dong = size, co the bi cat" % len(rows)
        if hong:
            canh_bao += " (bo lan chup moi hon nhung thieu trang: %s)" % "; ".join(hong)
        if bo:
            canh_bao += " (bo %d ban ghi co tham so loc / factoryPks khac)" % bo
        return rows, "%s (chup %s, %d dong)%s" % (d, lan[-1][0], len(rows), canh_bao)
    raise KhongDoiChieu("snapshot thang %s thieu trang o moi lan chup: %s" % (thang, "; ".join(hong)))


# ----------------------------------------------------------------------------- kho (chi doc)
def _sql(db: str, sql: str) -> list:
    """Chay trong giao dich READ ONLY; loi -> KhongDoiChieu."""
    try:
        prefix = lr._exec_prefix()
    except lr.LoadError as e:
        raise KhongDoiChieu(str(e))
    head = ("BEGIN READ ONLY;\nSET LOCAL statement_timeout = '%ds';\nSET LOCAL DateStyle = 'ISO, YMD';\n"
            % QUERY_TIMEOUT)
    args = prefix + ["psql", "-U", lr._pg_user(), "-d", db, "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1",
                     "-f", "-"]
    try:
        p = subprocess.run(args, input=head + sql.rstrip().rstrip(";") + ";\nROLLBACK;\n", capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=QUERY_TIMEOUT + 30)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise KhongDoiChieu("khong hoi duoc %s: %s" % (db, e))
    if p.returncode != 0:
        raise KhongDoiChieu("%s thoat %d: %s" % (db, p.returncode, (p.stderr or "").strip()[-600:]))
    return [ln for ln in (p.stdout or "").splitlines() if ln != ""]


def thang_truoc(thang: str) -> str:
    y, m = int(thang[:4]), int(thang[5:7])
    return "%04d-%02d" % ((y - 1, 12) if m == 1 else (y, m - 1))


def sql_ky(schema: str, thang: str) -> str:
    return ("SELECT start_utc, end_utc, count(*) OVER () FROM %s.dim_period WHERE closing_type = 'INVENTORY' "
            "AND month = %s" % (schema, lr._lit(thang)))


# Ma vat tu cua dong ton chot = ma DANH MUC qua material_id (= t_md_material_master.i_material_id, khoa that cua
# bang chot), KHONG phai chuoi material_code chep lai trong t_stock_closing_report_closing_qty (dieu phoi 02/10: DJVN
# ghi '9664504080 IndB' trong khi danh muc id 5870 la '9664504080 INDB' — API tra ma danh muc). Khong upper().
# i_material_id lap trong danh muc (TMS: dong DELETED doi ma, vd S000004 -> '9004' DELETED / '10106-LA0' RUNNING) ->
# uu tien dong song; chi mot ma song (hoac khong dong song nao va chi mot ma) moi dung, con lai la mo ho -> 'id:<id>'
# (giu so, khong doan ma, khong lay chuoi cua bang chot). Raw 30/09-01/10: moi dong ton kho deu ra ma, 0 mo ho; duong
# nhan (label_no -> chi tiet -> danh muc) cho cung ket qua 100%.
_DM_MA = """(SELECT i_material_id, i_factory_code,
        CASE WHEN count(DISTINCT i_code) FILTER (WHERE i_state <> 'DELETED') = 1
             THEN min(i_code) FILTER (WHERE i_state <> 'DELETED')
             WHEN count(*) FILTER (WHERE i_state <> 'DELETED') = 0 AND count(DISTINCT i_code) = 1 THEN min(i_code)
        END AS ma
     FROM public.t_md_material_master GROUP BY 1, 2)"""


def sql_ton_dm(schema: str, thang=None) -> str:
    """Ton chot kho (warehouse) theo (thang, ma danh muc): `thang|ma|tong|so don vi|so material_id`. Chay tren DB RAW
    (`schema` = mes_core cua chinh DB do, cung nguon voi core_<nm> cua sun_core): danh muc chi co o raw."""
    return ("SELECT s.month, coalesce(dm.ma, 'id:' || s.material_id, '-'), sum(s.closing_qty), count(DISTINCT s.unit), "
            "count(DISTINCT s.material_id) FROM %s.fact_stock_month s LEFT JOIN %s dm ON dm.i_material_id = "
            "s.material_id AND dm.i_factory_code = s.factory WHERE s.scope = 'warehouse'%s GROUP BY 1, 2"
            % (schema, _DM_MA, "" if thang is None else " AND s.month = %s" % lr._lit(thang)))


def sql_ton(schema: str, thang: str) -> str:
    """Ton chot kho theo ma danh muc cua `thang` (`ma|tong`) — goi voi thang truoc de co monthStartQty."""
    return "SELECT x.ma, x.q FROM (%s) x(m, ma, q, nu, ni)" % sql_ton_dm(schema, thang)


# Vat tu cua nhan: cung duong core_90_onhand (nhan -> chi tiet -> vat tu; nhan khong ra thi ke hoach nhap)
_NOI_VAT_TU = """
LEFT JOIN public.t_label l ON l.label_id = h.label_id AND l.i_factory_code = h.label_factory_code
LEFT JOIN public.t_label_detail d ON d.label_detail_id = l.label_detail_id AND d.i_factory_code = l.label_detail_factory_code
LEFT JOIN public.t_md_material_master ml ON ml.i_material_master_id = d.i_material_id AND ml.i_factory_code = d.i_material_factory_code
LEFT JOIN public.t_md_good_receipt_plan p ON p.i_gr_plan_id = h.i_gr_plan_id AND p.i_factory_code = h.gr_plan_factory_code
      AND ml.i_material_master_id IS NULL
LEFT JOIN public.t_md_material_master m ON m.i_material_master_id = p.material_id AND m.i_factory_code = p.material_factory_code
LEFT JOIN public.t_md_bin b ON b.i_bin_id = h.bin_id AND b.i_factory_code = h.bin_factory_code"""


def _trong_ky(fac: str, tu: str, den: str) -> str:
    # B09c2b6 (chu SP 04/10): dong cua nhan / dot in DELETED khong ton tai voi MES -> bo o ca doi chieu API lan
    # --check cua core_75 (cung dinh nghia build_core.label_live)
    return ("h.i_factory_code = %s AND h.process_time >= %s::timestamp AND h.process_time < %s::timestamp AND %s"
            % (lr._lit(fac), lr._lit(tu), lr._lit(den), ca.bc.label_live("h")))


def sql_dong(fac: str, tu: str, den: str) -> str:
    return ("SELECT coalesce(ml.i_code, m.i_code, '-'), h.operation_type, CASE WHEN h.stock_qty_change > 0 THEN '+' "
            "WHEN h.stock_qty_change < 0 THEN '-' ELSE '0' END, (h.i_state = 'DELETED'), count(*), "
            "coalesce(sum(h.stock_qty_change), 0) FROM public.t_stock_movement_adjustment_history h %s WHERE %s "
            "GROUP BY 1, 2, 3, 4 ORDER BY 1, 2, 3, 4" % (_NOI_VAT_TU, _trong_ky(fac, tu, den)))


def sql_chi_tiet(fac: str, tu: str, den: str, ma=(), vat_tu=(), gioi_han=40) -> str:
    """Dong that de hoi chu SP: theo ma (ca dong 0) hoac theo vat tu lech (chi dong co so)."""
    dk = []
    if ma:
        dk.append("h.operation_type IN (%s)" % ", ".join(lr._lit(x) for x in ma))
    if vat_tu:
        dk.append("(coalesce(ml.i_code, m.i_code, '-') IN (%s) AND h.stock_qty_change <> 0)"
                  % ", ".join(lr._lit(x) for x in vat_tu))
    return ("SELECT h.operation_type, coalesce(l.label_no, '-'), coalesce(ml.i_code, m.i_code, '-'), h.process_time, "
            "h.stock_qty_change, h.i_state, coalesce(h.operation_no, '-'), coalesce(b.i_code, '-'), "
            "coalesce(b.i_zone_id::text, '-') FROM public.t_stock_movement_adjustment_history h %s WHERE %s AND (%s) "
            "ORDER BY 1, 3, 4 LIMIT %d" % (_NOI_VAT_TU, _trong_ky(fac, tu, den), " OR ".join(dk) or "false",
                                          int(gioi_han)))


def raw_db(folder: str, ten=None) -> str:
    if ten:
        return ten
    names = _sql("postgres", "SELECT datname FROM pg_database WHERE NOT datistemplate ORDER BY 1")
    db = lr.newest_db(names, folder)
    if not db:
        raise KhongDoiChieu("khong co DB raw %s" % folder)
    return db


def doc_kho(folder: str, thang: str, raw: str):
    """(dong gom, ton dau = chot thang truoc, ton chot thang, (tu, den))."""
    schema = ca.bc.SUN_CORE_SRC[folder]
    ky = _sql(ca.CORE_DB, sql_ky(schema, thang))
    if len(ky) != 1:
        raise KhongDoiChieu("%s.dim_period INVENTORY thang %s co %d dong (can 1)" % (schema, thang, len(ky)))
    tu, den, _ = ky[0].split("|")
    if not den:
        raise KhongDoiChieu("ky %s chua dong (end_utc rong)" % thang)
    ton = []
    for t in (thang_truoc(thang), thang):
        d = {}
        # Raw (mes_core + danh muc), khong phai sun_core: ma vat tu lay tu danh muc qua material_id
        for ln in _sql(raw, sql_ton(ca.bc.SCHEMA, t)):
            vt, q = ln.split("|")
            d[vt] = float(q or 0)
        ton.append(d)
    dong = []
    for ln in _sql(raw, sql_dong(ca.FOLDERS[folder], tu, den)):
        vt, ma, dau, dl, n, q = ln.split("|")
        dong.append((vt, ma, dau, dl == "t", int(n), float(q)))
    return dong, ton[0], ton[1], (tu, den)


# ----------------------------------------------------------------------------- chup (goi MES that)
def chup(thangs, env_mes=None, out=print, client=None, env=None, tran=TRAN_MES, goc=None, folder="TMS"):
    """Chup /stock-closing-report tung thang vao MOT thu muc mkdtemp moi, chung mot Budget(<= TRAN_MES). Tra
    (thu muc, so luot da dung, loi hoac ''). Khong xoa gi: thu muc giu de doi chieu lai khong ton them luot."""
    sai = thang_sai(thangs)
    if sai:
        # Truoc config / Budget / mkdtemp: thang sai dang khong duoc ton luot MES nao
        out("thang sai dang (can YYYY-MM): %s — khong goi MES" % ", ".join(repr(t) for t in sai))
        return None, 0, "thang sai dang (can YYYY-MM): %s" % ", ".join(repr(t) for t in sai)
    from app.dw import chup_api, job_dem
    import httpx
    if env is None:
        env = dict(os.environ)
        f = env_mes or job_dem.DEFAULT_MES_ENV
        if os.path.isfile(f):
            vals = job_dem.read_env_file(f)
            env.update({k: v for k, v in vals.items() if k in job_dem.MES_KEYS and k not in os.environ})
    try:
        cfg = chup_api.config(env)
    except chup_api.ChupError as e:
        return None, 0, str(e)
    budget = chup_api.Budget(min(int(tran), TRAN_MES))
    d = tempfile.mkdtemp(prefix="doi_chieu_ky.", dir=goc)  # goc: test dat trong thu muc tam cua no
    # BAI 54 v7: job goi MES THANG bang token dich vu (khong qua mes_gateway) -> chi o tien trinh job, khong bao gio
    # trong tien trinh phuc vu yeu cau (auth_plan.khoa_dich_vu luc app khoi dong). Chi khi TU mo client that: client
    # truyen vao (test / ben goi) khong ra mang qua duong nay; client httpx that truyen vao van qua chot tang mang.
    own = client is None
    # B111: dich_vu la context manager -> khai bang with (ExitStack: chi khai khi job tu mo client that)
    with contextlib.ExitStack() as _dv:
        if own:
            from app.adapters import auth_plan as _ap
            _ap.chi_ngoai_tien_trinh_phuc_vu("doi_chieu_ky")
            # B111 (luat B1): job dung token dich vu -> KHAI bang dich_vu voi ly do trong danh sach co dinh
            # auth_plan.LY_DO_DICH_VU (ly do la -> ValueError; tien trinh phuc vu -> TronNguoiHoi).
            _dv.enter_context(_ap.dich_vu("doi_chieu_ky"))
        client = client or httpx.Client()
        loi = ""
        try:
            for thang in thangs:
                yc = ca.YeuCau(folder, STOCK_PATH, (("month", thang),))
                truoc = budget.used
                try:
                    trang = chup_api.chup_one(client, cfg, yc, d, budget)
                    out("luot MES %d-%d/%d: %s %s month=%s -> %d trang (%s)" % (
                        truoc + 1, budget.used, budget.limit, folder, STOCK_PATH, thang, trang,
                        chup_api.safe_url(cfg["facs"][folder]["base"])))
                except chup_api.ChupError as e:
                    loi = "thang %s: %s" % (thang, e)
                    out("luot MES %d/%d: HONG %s" % (budget.used, budget.limit, loi))
                    break
        finally:
            if own:
                client.close()
    return d, budget.used, loi


# ----------------------------------------------------------------------------- bao cao
def fmt(v: float) -> str:
    return ca.fmt(v)


def bao_cao(thang, api, kho, ngoai, cham, dong, out=print, bo_deleted=True):
    ss = so_sanh(api, kho)
    out("== thang %s: %d vat tu API, %d vat tu kho" % (thang, len(api), len(kho)))
    tong = {c: (sum(v[c] for v in kho.values()), sum(v[c] for v in api.values())) for c in COLS_API}
    for c, (ok, n, lech) in ss.items():
        out("  %-15s khop %3d/%3d vat tu (%s)  tong kho %s / API %s" % (c, ok, n, pct(ok, n), fmt(tong[c][0]),
                                                                       fmt(tong[c][1])))
    out("-- theo ma (vat tu ma cham toi, khop khi moi cot cua ma khop)")
    for ma, (ok, n) in ty_le_theo_ma(api, kho, cham).items():
        out("  %s %-14s %3d/%3d (%s)%s" % (ma, TEN_MA.get(ma, "?"), ok, n, pct(ok, n),
                                            " — cap +/- cung vat tu, khong chung minh duoc theo vat tu"
                                            if ma in CHUA_CHUNG_MINH and n else ""))
    dem = OrderedDict()
    for vt, ma, dau, dl, n, q in dong:
        g = dem.setdefault((ma, dau, dl), [0, 0.0])
        g[0] += n
        g[1] += q
    out("-- dong raw trong ky (ma, dau, DELETED: so dong / tong stock_qty_change)%s"
        % ("" if bo_deleted else " — dang TINH ca DELETED"))
    for (ma, dau, dl), (n, q) in sorted(dem.items()):
        vao = "bo qua" if ma in BO_QUA else ("anh xa" if ma in ANH_XA else "CHUA ANH XA")
        out("  %s %s %s %-14s %6d dong %s  [%s]" % (ma, dau, "DEL" if dl else "   ", TEN_MA.get(ma, "?"), n, fmt(q),
                                                    vao))
    for ma, (n, q) in ngoai.items():
        out("  CHUA ANH XA %s %s: %d dong, tong %s" % (ma, TEN_MA.get(ma, "?"), n, fmt(q)))
    lech_vt = []
    for c, (_, _, lech) in ss.items():
        for vt, x, y in lech:
            out("  LECH %s %s: kho %s / API %s (chenh %s)" % (c, vt, fmt(x), fmt(y), fmt(x - y)))
            # Lech chi o ton (dau/chot/gap) khong do ma D026 nao gay ra -> khong liet ke dong raw cua no
            if c in COT_NHAP + COT_XUAT and vt not in lech_vt:
                lech_vt.append(vt)
    return ss, lech_vt


def run(thang, snaps, raw=None, folder="TMS", out=print, bo_deleted=True, chi_tiet=True) -> int:
    if thang_sai([thang]):
        out("KET QUA: KHONG DOI CHIEU — thang sai dang (can YYYY-MM): %r" % (thang,))
        return EXIT_CANT
    try:
        rows, nguon = doc_api(snaps, thang, ca.FOLDERS[folder])
        out("API: %s" % nguon)
        db = raw_db(folder, raw)
        dong, ton_dau, ton_chot, (tu, den) = doc_kho(folder, thang, db)
        out("kho: %s + %s.%s, ky INVENTORY %s [%s, %s) UTC" % (db, ca.CORE_DB, ca.bc.SUN_CORE_SRC[folder], thang,
                                                                tu, den))
    except KhongDoiChieu as e:
        out("KET QUA: KHONG DOI CHIEU — %s" % e)
        return EXIT_CANT
    api = api_theo_vat_tu(rows)
    kho, ngoai, cham = ap_anh_xa(dong, bo_deleted)
    if not ton_dau:
        # Ky dau (TMS 2022-10, DJVN go-live 2026-06) hay thang truoc chua dung: monthStartQty = 0 am tham thi moi vat
        # tu co ton dau tren API lech ca monthStartQty lan currentQty — bao ro nguyen nhan thay vi de nguoi doc doan
        out("CANH BAO: khong co ton chot %s (fact_stock_month warehouse) — monthStartQty kho = 0, so voi API co the "
            "lech o ton dau / currentQty" % thang_truoc(thang))
    them_ton(kho, ton_dau, ton_chot)
    ss, lech_vt = bao_cao(thang, api, kho, ngoai, cham, dong, out, bo_deleted)
    if chi_tiet and (ngoai or lech_vt):
        out("-- dong that (ma chua anh xa + vat tu lech cot nhap/xuat): ma | nhan | vat tu | process_time UTC | "
            "stock_qty_change | i_state | operation_no | bin | zone_id")
        for ln in _sql(db, sql_chi_tiet(ca.FOLDERS[folder], tu, den, list(ngoai), lech_vt)):
            out("  " + ln)
    lech = sum(len(v[2]) for v in ss.values())
    out("KET QUA: %s thang %s — %d o lech, %d ma chua anh xa" % ("KHOP" if not lech and not ngoai else "LECH", thang,
                                                                lech, len(ngoai)))
    return EXIT_OK if not lech and not ngoai else EXIT_DIFF


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Doi chieu ma D026 voi cot /stock-closing-report theo vat tu (B09c1)")
    ap.add_argument("--thang", nargs="*", default=[], help="thang ky (YYYY-MM) can doi chieu")
    ap.add_argument("--snap", nargs="*", default=[], help="file / thu muc snapshot .json.gz (chi doc)")
    ap.add_argument("--chup", nargs="*", default=[], help="chup /stock-closing-report cac thang nay (MES THAT, <= %d "
                                                            "luot ca lan chay) vao mkdtemp roi doi chieu" % TRAN_MES)
    ap.add_argument("--env-mes", default=None, help="file env MES (mac dinh .env.docker cua checkout chinh)")
    ap.add_argument("--raw", default=None, help="DB raw (mac dinh raw_<nm>_* moi nhat)")
    ap.add_argument("--bo-deleted", choices=("co", "khong"), default="co")
    ap.add_argument("--nha-may", choices=tuple(ca.FOLDERS), default="TMS",
                    help="nha may: raw_<nm>_*, core_<nm>, snapshot loc theo factoryCode (mac dinh TMS)")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    snaps, thangs = list(a.snap), list(a.thang)
    sai = thang_sai(list(a.chup) + thangs)
    if sai:
        print("KET QUA: KHONG DOI CHIEU — thang sai dang (can YYYY-MM): %s — khong goi MES, khong hoi DB"
              % ", ".join(repr(t) for t in sai))
        return EXIT_CANT
    if a.chup:
        d, used, loi = chup(a.chup, env_mes=a.env_mes, folder=a.nha_may)
        print("MES: %d luot, thu muc %s%s" % (used, d, (" — " + loi) if loi else ""))
        if d is None:
            return EXIT_CANT
        snaps.append(d)
        thangs += [t for t in a.chup if t not in thangs]
    if not thangs or not snaps:
        ap.error("can --thang + --snap, hoac --chup")
    rc = EXIT_OK
    for t in thangs:
        rc = max(rc, run(t, snaps, a.raw, folder=a.nha_may, out=print, bo_deleted=a.bo_deleted == "co"))
    return rc


if __name__ == "__main__":
    sys.exit(main())
