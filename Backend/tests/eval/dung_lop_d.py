# -*- coding: utf-8 -*-
"""Lop D (B11c): 30 cau hoi theo vai tro, dap an SO tinh doc lap bang SQL tren kho sun_core (chi doc).

Khac lop A (dap an tu ban ghi API) va lop B (du lieu song): lop D do Sun tren cau hoi THAT cua tung vai tro
(docs/cau-hoi-theo-vai-tro.md), dap an tinh tu core.fact_* / core.dim_* — khong qua facts_daily_* / kg_* de
loi cua bang gop khong lot vao dap an. SQL tu viet lech Sun (API) chinh la dieu lop D muon do.

Chay (tu Backend):
  python tests/eval/dung_lop_d.py              # chay SQL cases_d.yaml -> ghi docs/eval-lop-d/lop-d-B11c.csv
  python tests/eval/dung_lop_d.py --kiem-lai   # chay lai SQL, so voi CSV da ghi; khong ghi gi
  python tests/eval/dung_lop_d.py --chi D05    # in ket qua mot cau, khong ghi CSV

SQL chay qua `docker exec -i sun_dw psql -U sun_reader -d sun_core` (role chi doc), moi cau mot phien, co
statement_timeout va timeout tien trinh. Khong goi Groq, khong goi MES.

Ma thoat dung CSV: 0 = da ghi; 1 = YAML sai luat / SQL loi (KHONG ghi CSV nao, khong ghi so rong nhu dung).
Ma thoat --kiem-lai: 0 = moi cau khop (ke ca khi ban kho da dung lai ma so khong doi — van in ra);
1 = lech so tren CUNG ban kho / SQL loi / CSV lech YAML; 2 = ban kho khac VA so doi (dung lai CSV, khong phai loi).
"""
from __future__ import annotations

import argparse
import csv
import io
import os
import re
import subprocess
import sys
import unicodedata
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
CASES = os.path.join(HERE, "cases_d.yaml")
CSV_PATH = os.path.join(REPO, "docs", "eval-lop-d", "lop-d-B11c.csv")

COLUMNS = ["id", "vai_tro", "ma_goc", "nha_may", "cau_hoi", "ky", "loai", "dap_an_so", "sql", "bang_chung",
           "nguon_kho", "ghi_chu", "chu_sp_danh_dau"]
LOAI = ("so", "vi_sao", "hoi_lai", "chua_co_du_lieu")
CO_SQL = ("so", "vi_sao")
VAI_TRO = ("to_truong", "ke_hoach", "mua_hang", "qc_qa", "bao_tri", "thu_kho", "giam_doc")
NHA_MAY = {"TMS": ("core_tms",), "DJVN": ("core_djvn",), "TMS+DJVN": ("core_tms", "core_djvn")}
# Ky da dong so ca hai nha may (PRODUCTION + INVENTORY trong core.dim_period) — cau so/vi_sao chi duoc hoi ky nay
KY_DONG = ("2026-08",)
DAP_AN_HOI_LAI = "hỏi lại"
DAP_AN_CHUA_CO = "chưa có dữ liệu"
TIEN_TO_BC = "bc_"  # cot ket qua bat dau bc_ -> bang_chung, con lai -> dap_an_so

# Cot / ten cam trong SQL: du lieu ca nhan, gia, ty gia, nhat ky — quy tac kho (muc 1) va B11c (khong gia)
COT_CAM = ("password", "access_token", "i_name", "employee_name", "i_user_last_name", "i_user_enroll_name",
           "mobile_number", "phone_number", "birthday", "address", "tax_code", "i_account_number",
           "i_account_name", "exchangerate", "i_exchange_rate", "currency", "i_nat_currency", "price",
           "unit_price", "amount", "gr_pic", "last_gi_pic", "i_usr_log_i", "i_usr_log_u", "i_param", "who",
           "reason_text")
# Lenh ghi / DDL / ham nguy hiem — sun_reader da chi doc, chan them o day de YAML sai bi bat truoc khi chay
TU_CAM = ("insert", "update", "delete", "merge", "drop", "alter", "create", "truncate", "grant", "revoke",
          "copy", "call", "do", "vacuum", "analyze", "set", "reset", "lock", "listen", "notify", "execute",
          "prepare", "refresh", "comment", "security", "into")
HAM_CAM = ("pg_sleep", "dblink", "pg_read", "pg_ls_dir", "lo_import", "lo_export", "pg_terminate", "pg_cancel",
           "set_config", "current_setting", "pg_stat_file")
# Chi doc bang lop sach core.fact_* / core.dim_* (khong bang gop, khong do thi, khong raw / schema ban sao)
NGUON_CAM = ("facts_daily_", "kg_node", "kg_edge", "mes_raw", "mes_core", "public.", "core_tms.", "core_djvn.",
             "eq.", "pg_catalog", "information_schema")


class LoiSQL(Exception):
    """SQL mot cau loi / qua han / ket qua khong dung dang -> khong duoc ghi so cua cau do."""


def chuan_cau(s: str) -> str:
    """Khoa so trung cau hoi: NFC + chu thuong + gop khoang trang (cau go lai khac dau cach van la trung).
    Ky tu vo hinh (Cf: U+200B, U+FEFF, U+00AD...) bi bo — dan tu Word/Excel hay mang theo, mat thuong khong thay."""
    s = "".join(ch for ch in unicodedata.normalize("NFC", str(s or "")) if unicodedata.category(ch) != "Cf")
    return re.sub(r"\s+", " ", s).strip().lower()


def _bo_chuoi(sql: str) -> str:
    """Bo noi dung '...' va chu thich de kiem tu khoa: 'DELETED' khong duoc bao nham la delete."""
    s = re.sub(r"--[^\n]*", " ", sql)
    s = re.sub(r"/\*.*?\*/", " ", s, flags=re.S)
    return re.sub(r"'(?:[^']|'')*'", "''", s)


def kiem_sql(sql: str) -> List[str]:
    """Luat SQL lop D. Tra danh sach loi (rong = dat)."""
    loi: List[str] = []
    s = str(sql or "").strip()
    if not s:
        return ["sql rong"]
    tran = _bo_chuoi(s).lower()
    if not re.match(r"^(select|with)\b", tran.strip()):
        loi.append("sql phai bat dau bang SELECT/WITH")
    if re.search(r"select\s+(distinct\s+)?\*|\.\*", tran):
        loi.append("cam select * (chi lay cot can)")
    if ";" in tran.rstrip().rstrip(";"):
        loi.append("co ';' giua cau (chi mot lenh)")
    elif ";" in tran:
        loi.append("bo ';' cuoi cau (bo dung tu boc lenh)")
    # SQL di qua stdin cua psql: '\' mo dau lenh psql (\! chay shell trong container, \i doc file) -> cam han,
    # ky tu xuong dong trong chuoi dung chr(10)
    if "\\" in s:
        loi.append("cam dau \\ (lenh psql) — dung chr(10) thay E'\\n'")
    for w in TU_CAM:
        if re.search(r"\b%s\b" % w, tran):
            loi.append("tu khoa cam: %s" % w)
    for w in HAM_CAM:
        if w in tran:
            loi.append("ham cam: %s" % w)
    for w in COT_CAM:
        if re.search(r"\b%s\b" % re.escape(w), tran):
            loi.append("cot cam: %s" % w)
    for w in NGUON_CAM:
        if w in tran:
            loi.append("nguon cam: %s" % w)
    if not re.search(r"\bcore\.(fact|dim)_", tran):
        loi.append("phai doc core.fact_* / core.dim_*")
    if not re.search(r"\border\s+by\b", tran):
        loi.append("thieu ORDER BY (thu tu dong phai co dinh de --kiem-lai so duoc)")
    if not re.search(r"\bas\s+bc_\w+", tran):
        loi.append("thieu cot bang chung (AS bc_...)")
    return loi


def kiem_case(c: dict) -> List[str]:
    """Luat mot cau trong cases_d.yaml."""
    cid = c.get("id", "?")
    loi: List[str] = []
    for k in ("id", "vai_tro", "ma_goc", "nha_may", "cau_hoi", "loai"):
        if not str(c.get(k) or "").strip():
            loi.append("%s: thieu %s" % (cid, k))
    if c.get("vai_tro") not in VAI_TRO:
        loi.append("%s: vai_tro la %r" % (cid, c.get("vai_tro")))
    if c.get("nha_may") not in NHA_MAY:
        loi.append("%s: nha_may la %r" % (cid, c.get("nha_may")))
    loai = c.get("loai")
    if loai not in LOAI:
        loi.append("%s: loai la %r" % (cid, loai))
    ky = c.get("ky")
    sql = str(c.get("sql") or "").strip()
    if loai in CO_SQL:
        if ky not in KY_DONG:
            loi.append("%s: ky %r khong phai thang da dong %s" % (cid, ky, KY_DONG))
        loi += ["%s: %s" % (cid, e) for e in kiem_sql(sql)]
        if not str(c.get("cach_doc") or "").strip():
            loi.append("%s: thieu cach_doc" % cid)
        if c.get("bang_chung"):
            # Bang chung cau co SQL chi lay tu cot bc_ — chu viet tay se bi bo qua mot cach im lang
            loi.append("%s: cau %s lay bang_chung tu cot bc_, khong ghi tay" % (cid, loai))
    else:
        if ky not in (None, ""):
            loi.append("%s: cau %s phai de ky rong" % (cid, loai))
        if sql:
            loi.append("%s: cau %s khong co sql" % (cid, loai))
        if not str(c.get("bang_chung") or "").strip():
            loi.append("%s: cau %s phai ghi bang_chung (vi sao hoi lai / thieu bang nao)" % (cid, loai))
    return loi


def kiem_bo(cases: Sequence[dict]) -> List[str]:
    """Luat ca bo: dung 30 cau, id / cau hoi khong trung, du 7 vai tro, moi loai >= 2."""
    loi: List[str] = []
    for c in cases:
        loi += kiem_case(c)
    if len(cases) != 30:
        loi.append("bo co %d cau, can dung 30" % len(cases))
    ids = [str(c.get("id")) for c in cases]
    for x in sorted({i for i in ids if ids.count(i) > 1}):
        loi.append("trung id %s" % x)
    cau = [chuan_cau(c.get("cau_hoi")) for c in cases]
    for x in sorted({q for q in cau if cau.count(q) > 1}):
        loi.append("trung cau hoi: %s" % x)
    vt = {c.get("vai_tro") for c in cases}
    for v in VAI_TRO:
        if v not in vt:
            loi.append("thieu vai tro %s" % v)
    for la in LOAI:
        n = sum(1 for c in cases if c.get("loai") == la)
        if n < 2:
            loi.append("loai %s chi co %d cau (can >= 2)" % (la, n))
    return loi


def doc_cases(path: str = CASES) -> List[dict]:
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    cases = data.get("cases") or []
    if not isinstance(cases, list):
        raise ValueError("cases_d.yaml: 'cases' phai la danh sach")
    return cases


# ---------------------------------------------------------------- dinh dang so / ket qua
_SO_THAP_PHAN = re.compile(r"^-?\d+\.\d+$")


def dinh_dang(v: Optional[str]) -> str:
    """Gia tri psql -> chuoi on dinh: NULL ghi ro 'NULL' (khong de rong nhu so 0), bo so 0 thua sau dau cham
    (numeric 2970.0000 va 2970 la cung so), -0 -> 0. Giu dau cham thap phan: CSV de may so, khong de doc dep."""
    if v is None or v == "":
        return "NULL"
    s = str(v)
    if _SO_THAP_PHAN.match(s):
        s = s.rstrip("0").rstrip(".")
    if s in ("-0", "-0.0"):
        s = "0"
    return s


def ghep(header: Sequence[str], rows: Sequence[Sequence[str]], bang_chung: bool) -> str:
    """Mot dong ket qua -> 'cot=gia; cot=gia', nhieu dong noi bang ' | '. bang_chung=True chi lay cot bc_."""
    idx = [i for i, h in enumerate(header) if h.startswith(TIEN_TO_BC) == bang_chung]
    out = []
    for r in rows:
        out.append("; ".join("%s=%s" % (header[i], dinh_dang(r[i] if i < len(r) else None)) for i in idx))
    return " | ".join(out)


def tach(dap_an: str, bang_chung: str) -> Tuple[List[str], List[List[str]]]:
    """Nguoc cua ghep (cho test dung lai CSV): dung lai header + dong tu hai o CSV."""
    def _p(s: str) -> List[List[Tuple[str, str]]]:
        if not s:
            return []
        return [[tuple(kv.split("=", 1)) for kv in dong.split("; ")] for dong in s.split(" | ")]
    a, b = _p(dap_an), _p(bang_chung)
    n = max(len(a), len(b))
    a += [[]] * (n - len(a))
    b += [[]] * (n - len(b))
    header = [k for k, _ in (a[0] if a else [])] + [k for k, _ in (b[0] if b else [])]
    rows = [["" if v == "NULL" else v for _, v in x + y] for x, y in zip(a, b)]
    return header, rows


# ---------------------------------------------------------------- chay SQL
NGUON_SQL = ("SELECT obj_description('core_tms'::regnamespace, 'pg_namespace') AS nguon_tms, "
             "obj_description('core_djvn'::regnamespace, 'pg_namespace') AS nguon_djvn;")


def boc_lenh(sql: str, timeout_s: int) -> str:
    """Kich ban psql: doc nguon kho TRUOC va SAU cau hoi trong cung phien chi doc; khac nhau = kho dung lai giua
    chung -> cau do khong tin duoc (bao loi, khong ghi)."""
    return ("SET statement_timeout = '%ds';\nBEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;\n"
            "%s\n%s\n;\n%s\nCOMMIT;\n" % (int(timeout_s), NGUON_SQL, sql.strip().rstrip(";").rstrip(), NGUON_SQL))


def doc_ket_qua(out: str) -> Tuple[List[str], List[List[str]], Dict[str, str]]:
    """Tach ba ket qua CSV noi tiep cua psql: [nguon truoc] [cau hoi] [nguon sau]."""
    rec = list(csv.reader(io.StringIO(out)))
    if len(rec) < 5 or rec[0] != ["nguon_tms", "nguon_djvn"] or rec[-2] != ["nguon_tms", "nguon_djvn"]:
        raise LoiSQL("ket qua psql khong dung dang (%d ban ghi)" % len(rec))
    truoc, sau = rec[1], rec[-1]
    if truoc != sau:
        raise LoiSQL("ban kho doi giua luc chay (%s -> %s) — chay lai" % (truoc, sau))
    mid = rec[2:-2]
    header, rows = mid[0], mid[1:]
    for r in rows:
        if len(r) != len(header):
            raise LoiSQL("dong ket qua co %d cot, header %d" % (len(r), len(header)))
    return header, rows, {"core_tms": truoc[0], "core_djvn": truoc[1]}


def chay_psql(sql: str, timeout_s: int = 60) -> Tuple[List[str], List[List[str]], Dict[str, str]]:
    """Mot cau qua docker exec psql (sun_reader, chi doc). Loi / qua han -> LoiSQL voi dong loi dau tien."""
    cmd = ["docker", "exec", "-i", "sun_dw", "psql", "-U", "sun_reader", "-d", "sun_core", "-X", "-q",
           "--csv", "-v", "ON_ERROR_STOP=1", "-f", "-"]
    try:
        p = subprocess.run(cmd, input=boc_lenh(sql, timeout_s), capture_output=True, text=True,
                           encoding="utf-8", timeout=timeout_s + 30)
    except subprocess.TimeoutExpired:
        raise LoiSQL("qua %d giay (tien trinh)" % (timeout_s + 30))
    except OSError as e:
        raise LoiSQL("khong chay duoc docker: %s" % type(e).__name__)
    if p.returncode != 0:
        dong = next((x for x in (p.stderr or "").splitlines() if x.strip()), "ma thoat %d" % p.returncode)
        raise LoiSQL(dong[:300])
    return doc_ket_qua(p.stdout)


Runner = Callable[[str], Tuple[List[str], List[List[str]], Dict[str, str]]]


def nguon_cua(nha_may: str, nguon: Dict[str, str]) -> str:
    """Chi ghi ban sao cua schema cau hoi dung toi: kho DJVN dung lai khong lam cau TMS thanh 'ban kho khac'."""
    parts = []
    for sch in NHA_MAY.get(nha_may, ()):
        v = nguon.get(sch) or ""
        if not v:
            raise LoiSQL("schema %s khong co ghi chu ban sao" % sch)
        parts.append("%s=%s" % (sch, v))
    return "; ".join(parts)


def dung_dong(c: dict, runner: Runner) -> Dict[str, str]:
    """Mot cau YAML -> mot dong CSV. Cau so/vi_sao chay SQL; 0 dong ket qua la loi (khong ghi o rong)."""
    loai = c["loai"]
    sql = str(c.get("sql") or "").strip()
    d = {"id": str(c["id"]), "vai_tro": c["vai_tro"], "ma_goc": str(c["ma_goc"]), "nha_may": c["nha_may"],
         "cau_hoi": str(c["cau_hoi"]).strip(), "ky": str(c.get("ky") or ""), "loai": loai, "sql": sql,
         "ghi_chu": str(c.get("ghi_chu") or "").strip(), "chu_sp_danh_dau": ""}
    if loai in CO_SQL:
        header, rows, nguon = runner(sql)
        if not rows:
            raise LoiSQL("%s: SQL ra 0 dong" % d["id"])
        if not any(h.startswith(TIEN_TO_BC) for h in header) or all(h.startswith(TIEN_TO_BC) for h in header):
            raise LoiSQL("%s: ket qua phai co ca cot so va cot bc_" % d["id"])
        d["dap_an_so"] = ghep(header, rows, False)
        d["bang_chung"] = ghep(header, rows, True)
        d["nguon_kho"] = nguon_cua(c["nha_may"], nguon)
        # Cach doc di truoc ghi chu: chu SP doc CSV khong co YAML ben canh
        d["ghi_chu"] = ("Cách đọc: %s %s" % (str(c.get("cach_doc")).strip(), d["ghi_chu"])).strip()
    else:
        d["dap_an_so"] = DAP_AN_HOI_LAI if loai == "hoi_lai" else DAP_AN_CHUA_CO
        d["bang_chung"] = str(c.get("bang_chung") or "").strip()
        d["nguon_kho"] = ""
    return d


def ghi_csv(rows: Sequence[Dict[str, str]]) -> bytes:
    """UTF-8 co BOM (Excel tren may chu SP mo dung tieng Viet). Xuong dong LF: repo dat
    core.autocrlf=input nen CRLF bi doi khi commit -> ban checkout lech byte voi ban dung lai."""
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS, quoting=csv.QUOTE_MINIMAL, lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in COLUMNS})
    return buf.getvalue().encode("utf-8-sig")


def doc_csv(path: str) -> List[Dict[str, str]]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        if rd.fieldnames != COLUMNS:
            raise ValueError("cot CSV %s khac %s" % (rd.fieldnames, COLUMNS))
        return list(rd)


def dung_bo(cases: Sequence[dict], runner: Runner, giu_danh_dau: Optional[Dict[str, str]] = None
            ) -> Tuple[List[Dict[str, str]], List[str]]:
    """Ca bo -> dong CSV. Gom moi loi SQL roi tra ve mot luot (khong dung o cau dau, khong ghi khi con loi)."""
    out, loi = [], []
    for c in cases:
        try:
            r = dung_dong(c, runner)
        except LoiSQL as e:
            loi.append("%s: %s" % (c.get("id"), e))
            continue
        r["chu_sp_danh_dau"] = (giu_danh_dau or {}).get(r["id"], "")
        out.append(r)
    return out, loi


COT_TINH = ("id", "vai_tro", "ma_goc", "nha_may", "cau_hoi", "ky", "loai", "sql", "ghi_chu")


def so_lai(cu: Sequence[Dict[str, str]], moi: Sequence[Dict[str, str]]) -> List[Tuple[str, str, str]]:
    """So CSV da ghi voi lan chay lai -> [(id, trang_thai, chi_tiet)]. trang_thai: KHOP / KHOP_KHO_KHAC /
    LECH_SO (cung ban kho) / KHO_KHAC (ban kho khac va so doi) / LECH_YAML (cau / sql / ghi chu da sua)."""
    by_id = {r["id"]: r for r in moi}
    kq = []
    for r in cu:
        m = by_id.get(r["id"])
        if m is None:
            kq.append((r["id"], "LECH_YAML", "khong con trong cases_d.yaml"))
            continue
        lech_tinh = [k for k in COT_TINH if (r.get(k) or "") != (m.get(k) or "")]
        if lech_tinh:
            kq.append((r["id"], "LECH_YAML", "cot " + ", ".join(lech_tinh)))
            continue
        so_doi = (r["dap_an_so"], r["bang_chung"]) != (m["dap_an_so"], m["bang_chung"])
        kho_khac = r["nguon_kho"] != m["nguon_kho"]
        ct = "kho %s -> %s" % (r["nguon_kho"], m["nguon_kho"]) if kho_khac else ""
        if so_doi:
            ct = (ct + "; " if ct else "") + "dap_an %s -> %s" % (r["dap_an_so"][:120], m["dap_an_so"][:120])
            kq.append((r["id"], "KHO_KHAC" if kho_khac else "LECH_SO", ct))
        else:
            kq.append((r["id"], "KHOP_KHO_KHAC" if kho_khac else "KHOP", ct))
    for i in sorted(set(by_id) - {r["id"] for r in cu}):
        kq.append((i, "LECH_YAML", "cau moi chua co trong CSV"))
    return kq


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Dung / kiem lai lop D (B11c)")
    ap.add_argument("--cases", default=CASES)
    ap.add_argument("--csv", default=CSV_PATH)
    ap.add_argument("--kiem-lai", action="store_true", help="chay lai SQL, so voi CSV, khong ghi")
    ap.add_argument("--chi", help="chi chay mot id, in ra, khong ghi CSV")
    ap.add_argument("--timeout", type=int, default=60, help="giay / cau (statement_timeout)")
    a = ap.parse_args(argv)
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

    cases = doc_cases(a.cases)
    loi = kiem_bo(cases)
    if loi and not a.chi:
        print("YAML SAI LUAT — %d loi:" % len(loi))
        for e in loi:
            print("  - " + e)
        return 1

    def runner(sql: str):
        return chay_psql(sql, a.timeout)

    if a.chi:
        c = next((x for x in cases if str(x.get("id")) == a.chi), None)
        if c is None:
            print("khong co id %s" % a.chi)
            return 1
        try:
            r = dung_dong(c, runner)
        except LoiSQL as e:
            print("LOI SQL %s: %s" % (a.chi, e))
            return 1
        for k in ("dap_an_so", "bang_chung", "nguon_kho"):
            print("%s: %s" % (k, r[k]))
        return 0

    if a.kiem_lai:
        cu = doc_csv(a.csv)
        moi, loi = dung_bo(cases, runner)
        kq = so_lai(cu, moi)
        for e in loi:
            print("LOI SQL " + e)
        for i, tt, ct in kq:
            if tt != "KHOP":
                print("%s %s %s" % (i, tt, ct))
        khop = sum(1 for _, tt, _ in kq if tt in ("KHOP", "KHOP_KHO_KHAC"))
        print("%d/%d cau khop" % (khop, len(kq)))
        if any(tt == "KHOP_KHO_KHAC" for _, tt, _ in kq):
            print("GHI CHU: ban kho khac luc dung CSV nhung so khong doi")
        if loi or any(tt in ("LECH_SO", "LECH_YAML") for _, tt, _ in kq):
            return 1
        if any(tt == "KHO_KHAC" for _, tt, _ in kq):
            print("BAN KHO KHAC: so doi vi kho da dung lai tu ban sao moi — dung lai CSV (khong phai lech so)")
            return 2
        return 0

    giu = {}
    if os.path.exists(a.csv):
        try:
            giu = {r["id"]: r.get("chu_sp_danh_dau", "") for r in doc_csv(a.csv)}
        except (ValueError, OSError, KeyError):
            giu = {}
    rows, loi = dung_bo(cases, runner, giu)
    if loi:
        print("SQL LOI — khong ghi CSV (%d cau):" % len(loi))
        for e in loi:
            print("  - " + e)
        return 1
    os.makedirs(os.path.dirname(a.csv), exist_ok=True)
    tam = a.csv + ".tam"
    with open(tam, "wb") as f:
        f.write(ghi_csv(rows))
    os.replace(tam, a.csv)
    print("Da ghi %s: %d cau" % (a.csv, len(rows)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
