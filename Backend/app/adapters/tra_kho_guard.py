# -*- coding: utf-8 -*-
"""B10s1: cong an toan cho tool tra_kho — kiem va viet lai cau SQL tu do CHI DOC tren core.* (chua LLM, chua chat).

Nguyen tac "khong chac thi tu choi": bo tach chi hieu mot tap cu phap nho (tu, so, chuoi '..', dinh danh "thuong",
toan tu ASCII, ( ) [ ] , .). Gap gi nam ngoai tap do — E'..', U&"..", $..$, $1, ;, \\, ky tu dieu khien / Unicode la
ngoai chuoi, dinh danh ngoac kep viet hoa / trung tu khoa, chu thich long nhau, ham khong co trong danh sach — thi
TU CHOI kem ly do, khong co doan. Cau di ra la cau DUNG LAI tu cac token da hieu (chu thich bi bo), khong phai cau
goc noi them.

Cau qua cong:
  * MOT cau SELECT (hoac WITH ... SELECT o dau cau), khong ';'.
  * Moi quan he o FROM/JOIN la core.<bang> trong danh sach trang (hoac ten CTE da khai bao TRUOC cho do); it nhat
    mot bang core.*. core.<bang> o cho khac, ten 3 phan, schema khac (pg_*, public, core_tms...) -> tu choi.
  * Moi core.<bang> duoc thay bang (SELECT * FROM core.<bang> WHERE factory = $1): loc nha may bang tham so, khong
    ghep chuoi; ca cau boc ngoai SELECT * FROM (...) LIMIT GIOI_HAN_DONG.
Lop phong thu thu hai (khong thay cho cong nay): role sun_reader chi doc, giao dich READ ONLY, statement_timeout.

Danh sach trang bang: lay tu `CREATE TABLE mes_core_new.<bang>` trong app/dw/sql/core_*.sql (khong chep tay).
core.<bang> la view UNION ALL do build_sun_core.view_sql dung cho moi bang ALL_TABLES, cot factory la HANG SO tung
nhanh -> moi bang deu co factory, khong bang nao bi loai vi thieu cot nay (test doi chieu ALL_TABLES, view_sql va
information_schema that). do_*.sql la SQL do, khong phai bang kho -> khong doc.
"""
from __future__ import annotations

import glob
import os
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from app.planner.factory_registry import live_factories  # MUSE-BAI57: nguon duy nhat

GIOI_HAN_DONG = 200
MAX_LEN = 4000
MAX_DEPTH = 32
SCHEMA = "core"
COT_NHA_MAY = "factory"
NHA_MAY = live_factories()  # MUSE-BAI57: doc tu factory_registry, khong khai lai
ALIAS_NGOAI = "tra_kho_kq"

SQL_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dw", "sql")
_CREATE_RE = re.compile(r"\bCREATE\s+TABLE\s+mes_core_new\.([A-Za-z_][A-Za-z0-9_]*)\s+(?:AS\b|\()", re.I)
_TEN_THUONG = re.compile(r"[a-z_][a-z0-9_]*")
_SO_RE = re.compile(r"\d+(?:\.\d*)?(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?")


def bang_tu_sql(sql_dir: str = SQL_DIR) -> frozenset:
    """Ten bang kho tu cau CREATE TABLE cua bo dung kho. Bo chu thich '--' truoc de cau mau trong chu thich khong
    thanh bang."""
    out = set()
    for p in sorted(glob.glob(os.path.join(sql_dir, "core_*.sql"))):
        with open(p, encoding="utf-8") as f:
            txt = re.sub(r"--[^\n]*", "", f.read())
        out.update(m.lower() for m in _CREATE_RE.findall(txt))
    return frozenset(out)


BANG = bang_tu_sql()

# Tu khoa ghi/doi trang thai/khoa/thoat giao dich: gap o bat ky dau (ngoai chuoi) la tu choi. Kem INTO (SELECT INTO
# tao bang), FOR (FOR UPDATE/SHARE), LATERAL/ONLY/TABLESAMPLE (FROM la), ham thong tin phien khong co ngoac.
_CAM = frozenset("""
insert update delete merge upsert create drop alter truncate grant revoke copy set reset call do execute exec prepare
deallocate listen notify unlisten lock vacuum analyze analyse cluster reindex comment security load import refresh
declare fetch move close discard begin commit rollback abort savepoint release start transaction checkpoint into for
lateral only tablesample returning show explain current_user session_user current_role user system_user
current_schema current_catalog set_config current_setting
""".split())
_TIEN_TO_CAM = ("pg_", "dblink", "lo_", "txid_")
_REG = frozenset("regclass regproc regprocedure regoper regoperator regtype regconfig regdictionary regnamespace "
                 "regrole regcollation".split())
# Schema khac core: dung lam tien to la tu choi ngay (ke ca o cho tuong la bi danh.cot)
_SCHEMA_CAM = frozenset("public information_schema core_tms core_djvn mes_core mes_core_new eq eq_tms eq_djvn "
                        "core_kiem".split())

# Ham duoc goi (ten + '('). Ngoai danh sach -> tu choi (bat pg_sleep, dblink, lo_import, query_to_xml, ...).
_HAM = frozenset("""
count sum avg min max round trunc coalesce nullif greatest least abs ceil ceiling floor sign mod power sqrt
date_trunc date_part extract to_char to_date make_date age now lower upper initcap trim btrim ltrim rtrim length
char_length substr substring left right replace concat concat_ws split_part strpos lpad rpad string_agg array_agg
bool_and bool_or every stddev stddev_samp stddev_pop variance percentile_cont percentile_disc mode row_number rank
dense_rank percent_rank cume_dist ntile lag lead first_value last_value nth_value cast to_number date
""".split())
# Tu khoa SQL duoc dung ngay truoc '(' (khong phai ham)
_TU_KHOA_NGOAC = frozenset("""
select from where and or not in exists any all some as on using by over filter group when then else case between
like ilike having join distinct union intersect except limit offset array materialized is
""".split())
# Kieu sau '::' / trong CAST(... AS kieu)
_KIEU = frozenset("int int2 int4 int8 integer bigint smallint numeric decimal real float float4 float8 double text "
                  "varchar char date timestamp timestamptz time interval boolean bool".split())
_KIEU_CO_THAM_SO = frozenset("numeric decimal varchar char".split())
# Trong cac ham nay FROM la cu phap cua ham, khong phai quan he
_HAM_CO_FROM = frozenset("extract substring trim".split())
# Ket thuc danh sach FROM o cung muc ngoac
_HET_FROM = frozenset("where group having order limit offset window union intersect except select".split())
# Tu dung ngay sau core.<bang> ma KHONG phai bi danh
_KHONG_PHAI_ALIAS = frozenset("where join left right full inner outer cross natural on using group order limit offset "
                              "having window union intersect except".split())
# Tu khoa du tru cua Postgres: dinh danh ngoac kep trung ten nay doi nghia khi dung lai khong ngoac -> tu choi
_DU_TRU = frozenset("""
all analyse analyze and any array as asc asymmetric both case cast check collate column constraint create
current_catalog current_date current_role current_time current_timestamp current_user default deferrable desc
distinct do else end except false fetch for foreign from grant group having in initially intersect into lateral
leading limit localtime localtimestamp not null offset on only or order placing primary references returning select
session_user some symmetric system_user table then to trailing true union unique user using variadic when where
window with join left right full inner outer cross natural between like ilike is isnull notnull over filter
""".split())
_KY_TU_CAM_TRONG_CHUOI = frozenset(("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"))
_OP = frozenset("+-*/<>=~!%^|:")
_TRANG = " \t\r\n"


class TuChoi(ValueError):
    """Cau SQL khong qua cong; str(e) la ly do (khong chua gia tri bi mat nao, chi mau cau)."""


@dataclass(frozen=True)
class _Tok:
    kind: str  # id | num | str | op | punct
    text: str  # van ban phat lai; id ngoac kep -> ten tran (da kiem la ten thuong)
    pos: int
    quoted: bool = False

    @property
    def norm(self) -> str:
        return self.text.lower() if self.kind == "id" else self.text


@dataclass(frozen=True)
class KiemSql:
    ok: bool
    ly_do: str = ""
    sql: str = ""  # cau da viet lai: tham so $1 = ma nha may, LIMIT GIOI_HAN_DONG boc ngoai
    bang: Tuple[str, ...] = field(default_factory=tuple)  # core.<bang> da doc, theo thu tu gap


def _vi_tri(ch: str) -> str:
    return "U+%04X" % ord(ch)


def _kiem_chuoi(body: str) -> None:
    for ch in body:
        if ch in "\t\r\n":
            continue
        if ch == "\\":
            # standard_conforming_strings co the tat o phien khac -> '\' co the la escape: khong chac -> tu choi
            raise TuChoi("dau \\ trong chuoi")
        if unicodedata.category(ch) in _KY_TU_CAM_TRONG_CHUOI:
            raise TuChoi("ky tu dieu khien/vo hinh trong chuoi (%s)" % _vi_tri(ch))


def _tach(sql: str) -> List[_Tok]:
    """Tach MOT luot theo token: chuoi, chu thich va ma cung mot vong, nen '--' / '/*' trong chuoi khong nuot phan
    sau, va tu khoa trong chuoi/chu thich khong bi tinh."""
    toks: List[_Tok] = []
    i, n = 0, len(sql)
    while i < n:
        c = sql[i]
        if c in _TRANG:
            i += 1
            continue
        if sql.startswith("--", i):
            j = sql.find("\n", i)
            i = n if j < 0 else j + 1
            continue
        if sql.startswith("/*", i):
            j = sql.find("*/", i + 2)
            if j < 0:
                raise TuChoi("chu thich /* khong dong")
            if "/*" in sql[i + 2:j]:
                # Postgres cho long /* /* */ */ — dem sai mot tang la lot ma ra ngoai: khong ho tro
                raise TuChoi("chu thich /* long nhau")
            body = sql[i + 2:j]
            for ch in body:
                if ch not in "\t\r\n" and unicodedata.category(ch) in _KY_TU_CAM_TRONG_CHUOI:
                    raise TuChoi("ky tu dieu khien/vo hinh trong chu thich (%s)" % _vi_tri(ch))
            i = j + 2
            continue
        if c == "'":
            j = i + 1
            while True:
                k = sql.find("'", j)
                if k < 0:
                    raise TuChoi("chuoi ' khong dong")
                if sql.startswith("''", k):
                    j = k + 2
                    continue
                break
            _kiem_chuoi(sql[i + 1:k])
            toks.append(_Tok("str", sql[i:k + 1], i))
            i = k + 1
            continue
        if c == '"':
            k = sql.find('"', i + 1)
            if k < 0:
                raise TuChoi('dinh danh " khong dong')
            name = sql[i + 1:k]
            if not _TEN_THUONG.fullmatch(name) or name in _DU_TRU or name in _CAM:
                raise TuChoi("dinh danh ngoac kep la: %r" % name[:40])
            if k + 1 < n and sql[k + 1] in "\"'":
                raise TuChoi("dinh danh ngoac kep dinh lien nhay")
            toks.append(_Tok("id", name, i, quoted=True))
            i = k + 1
            continue
        m = _SO_RE.match(sql, i)
        if m and (c.isdigit() or c == "."):
            j = m.end()
            if j < n and (sql[j].isalnum() or sql[j] in "_$'\""):
                # 0x1F, 1_000, 1e (Postgres moi doc khac nhau) -> khong chac
                raise TuChoi("so dinh chu: %r" % sql[i:j + 1][:40])
            toks.append(_Tok("num", sql[i:j], i))
            i = j
            continue
        if c.isascii() and (c.isalpha() or c == "_"):
            j = i + 1
            while j < n and sql[j].isascii() and (sql[j].isalnum() or sql[j] == "_"):
                j += 1
            if j < n and sql[j] in "'\"&$":
                # E'..' / B'..' / X'..' / N'..' / U&'..' / U&".." / ten$ — cu phap chuoi dac biet
                raise TuChoi("tien to chuoi/dinh danh dac biet: %r" % sql[i:j + 1][:40])
            toks.append(_Tok("id", sql[i:j], i))
            i = j
            continue
        if c in _OP:
            j = i
            while j < n and sql[j] in _OP and not sql.startswith("--", j) and not sql.startswith("/*", j):
                j += 1
            op = sql[i:j]
            if not op:
                raise TuChoi("toan tu rong")
            if ":" in op and op not in ("::", ":"):
                raise TuChoi("toan tu la: %r" % op)
            toks.append(_Tok("op", op, i))
            i = j
            continue
        if c in "(),.[]":
            toks.append(_Tok("punct", c, i))
            i += 1
            continue
        if c == ";":
            raise TuChoi("co dau ; (chi cho mot cau)")
        if c == "$":
            raise TuChoi("ky tu $ (tham so / dollar-quote)")
        if not c.isascii() or not c.isprintable():
            raise TuChoi("ky tu la ngoai chuoi (%s)" % _vi_tri(c))
        raise TuChoi("ky tu khong ho tro: %r" % c)
    return toks


def _cap_ngoac(toks: List[_Tok]) -> Dict[int, int]:
    """Vi tri mo -> vi tri dong cua ( ) va [ ]; lech cap hoac long qua sau -> tu choi."""
    match: Dict[int, int] = {}
    stack: List[int] = []
    for i, t in enumerate(toks):
        if t.kind != "punct":
            continue
        if t.text in "([":
            stack.append(i)
            if len(stack) > MAX_DEPTH:
                raise TuChoi("ngoac long qua %d tang" % MAX_DEPTH)
        elif t.text in ")]":
            if not stack or toks[stack[-1]].text != ("(" if t.text == ")" else "["):
                raise TuChoi("ngoac lech cap")
            match[stack.pop()] = i
    if stack:
        raise TuChoi("ngoac chua dong")
    return match


def _la(t: Optional[_Tok], kind: str, text: Optional[str] = None) -> bool:
    return t is not None and t.kind == kind and (text is None or t.norm == text)


def _doc_with(toks: List[_Tok], match: Dict[int, int]) -> Tuple[List[Tuple[str, int, int]], bool, int]:
    """WITH o dau cau: [(ten, mo, dong)], co RECURSIVE, vi tri SELECT chinh. Chi nhan dang `ten AS [NOT]
    [MATERIALIZED] ( ... )` noi bang ','; khac di -> tu choi."""
    ctes: List[Tuple[str, int, int]] = []
    if not _la(toks[0], "id", "with"):
        return ctes, False, 0
    j, rec = 1, False
    if _la(toks[j] if j < len(toks) else None, "id", "recursive"):
        rec, j = True, j + 1
    while True:
        name = toks[j] if j < len(toks) else None
        if not _la(name, "id") or name.norm in _DU_TRU or name.norm in _CAM or name.norm in BANG \
                or name.norm.startswith(_TIEN_TO_CAM):
            raise TuChoi("ten CTE khong hop le")
        if any(c[0] == name.norm for c in ctes):
            raise TuChoi("ten CTE trung: %s" % name.norm)
        j += 1
        if not _la(toks[j] if j < len(toks) else None, "id", "as"):
            raise TuChoi("CTE phai la `ten AS (...)` (khong ho tro danh sach cot)")
        j += 1
        if _la(toks[j] if j < len(toks) else None, "id", "not"):
            j += 1
            if not _la(toks[j] if j < len(toks) else None, "id", "materialized"):
                raise TuChoi("CTE: sau NOT phai la MATERIALIZED")
            j += 1
        elif _la(toks[j] if j < len(toks) else None, "id", "materialized"):
            j += 1
        if not _la(toks[j] if j < len(toks) else None, "punct", "("):
            raise TuChoi("CTE thieu ( ... )")
        nxt = toks[j + 1] if j + 1 < len(toks) else None
        if not _la(nxt, "id", "select"):
            raise TuChoi("than CTE phai bat dau bang SELECT")
        end = match[j]
        ctes.append((name.norm, j, end))
        j = end + 1
        if _la(toks[j] if j < len(toks) else None, "punct", ","):
            j += 1
            continue
        break
    if not _la(toks[j] if j < len(toks) else None, "id", "select"):
        raise TuChoi("sau WITH phai la SELECT")
    return ctes, rec, j


class _Khung:
    __slots__ = ("mo", "in_from", "expect", "cast_as")

    def __init__(self, mo: str) -> None:
        self.mo = mo  # tu ngay truoc '(' ('' neu khong co), '[' cho ngoac vuong
        self.in_from = False
        self.expect = False
        self.cast_as = False


def _phan_tich(sql: str) -> Tuple[str, Tuple[str, ...]]:
    if not isinstance(sql, str):
        raise TuChoi("cau SQL phai la chuoi")
    if len(sql) > MAX_LEN:
        raise TuChoi("cau qua dai (%d > %d ky tu)" % (len(sql), MAX_LEN))
    toks = _tach(sql)
    if not toks:
        raise TuChoi("cau rong (hoac chi co chu thich)")
    first = toks[0]
    if not (_la(first, "id", "select") or _la(first, "id", "with")) or first.quoted:
        raise TuChoi("chi nhan SELECT hoac WITH ... SELECT")
    match = _cap_ngoac(toks)
    ctes, rec, _main = _doc_with(toks, match)

    def tok(k: int) -> Optional[_Tok]:
        return toks[k] if 0 <= k < len(toks) else None

    rels: List[int] = []  # vi tri token 'core' cua moi core.<bang> o vi tri quan he
    da_dung: set = set()  # vi tri token thuoc core.<bang> hop le
    stack = [_Khung("")]
    for i, t in enumerate(toks):
        f = stack[-1]
        prev, nxt = tok(i - 1), tok(i + 1)
        n = t.norm
        vua_cast = f.cast_as
        if f.cast_as:
            f.cast_as = False
            if t.kind != "id" or n not in _KIEU:
                raise TuChoi("ep kieu khong ho tro: CAST(... AS %s)" % n[:40])
        if _la(t, "op", "::") and not _la(nxt, "id"):
            raise TuChoi("sau :: phai la ten kieu")
        if t.kind == "id":
            if n in _CAM:
                raise TuChoi("tu khoa cam: %s" % n.upper())
            if n.startswith(_TIEN_TO_CAM):
                raise TuChoi("ten cam (he thong/ham nguy hiem): %s" % n)
            if n in _REG:
                raise TuChoi("kieu reg* (tra danh muc he thong): %s" % n)
            if n in _SCHEMA_CAM and _la(nxt, "punct", "."):
                raise TuChoi("chi doc schema core: %s.*" % n)
            if (n in ("with", "recursive") and i > 0 and not (i == 1 and n == "recursive")) and not t.quoted:
                raise TuChoi("WITH chi duoc o dau cau")
            if _la(prev, "op", "::"):
                if n not in _KIEU:
                    raise TuChoi("ep kieu khong ho tro: ::%s" % n)
                if n == "double" and not _la(nxt, "id", "precision"):
                    raise TuChoi("ep kieu double phai la double precision")
            if n == "as" and f.mo == "cast" and not t.quoted:
                f.cast_as = True
            if _la(nxt, "punct", "("):
                if _la(prev, "punct", "."):
                    raise TuChoi("goi ham co schema: .%s(" % n)
                if _la(prev, "op", "::") or vua_cast:
                    if n not in _KIEU_CO_THAM_SO:
                        raise TuChoi("kieu khong nhan tham so: %s(" % n)
                elif t.quoted or (n not in _HAM and n not in _TU_KHOA_NGOAC):
                    raise TuChoi("ham/cu phap khong ho tro: %s(" % n)
        if t.kind == "punct" and t.text == ".":
            if not _la(prev, "id") or not (_la(nxt, "id") or _la(nxt, "op", "*")):
                raise TuChoi("dau . dat sai cho")
            if _la(tok(i - 2), "punct", "."):
                raise TuChoi("ten 3 phan khong ho tro")
            if i - 1 not in da_dung and prev.norm == SCHEMA:
                raise TuChoi("core.<bang> chi duoc dung o FROM/JOIN")

        if f.expect:
            # Phan tu dau cua mot muc FROM/JOIN
            f.expect = False
            if _la(t, "punct", "("):
                if not _la(nxt, "id", "select"):
                    raise TuChoi("FROM ( ... ) phai la truy van con SELECT")
            elif t.kind == "id" and not t.quoted and n in _DU_TRU:
                raise TuChoi("sau FROM/JOIN phai la bang: gap %s" % n.upper())
            elif t.kind == "id":
                if _la(nxt, "punct", "."):
                    if n != SCHEMA:
                        raise TuChoi("chi doc schema core (gap %s.)" % n)
                    tb = tok(i + 2)
                    if not _la(tb, "id") or tb.norm not in BANG:
                        raise TuChoi("bang ngoai danh sach trang: core.%s"
                                     % (tb.norm[:40] if tb is not None else ""))
                    after = tok(i + 3)
                    if _la(after, "punct", ".") or _la(after, "punct", "("):
                        raise TuChoi("core.%s dung sai cho" % tb.norm)
                    rels.append(i)
                    da_dung.update((i, i + 1, i + 2))
                else:
                    if _la(nxt, "punct", "("):
                        raise TuChoi("ham trong FROM khong ho tro: %s(" % n)
                    ok = any(c[0] == n and (c[2] < i or (rec and c[1] < i < c[2])) for c in ctes)
                    if not ok:
                        raise TuChoi("bang khong ghi schema core (hoac CTE chua khai bao truoc): %s" % n)
            else:
                raise TuChoi("sau FROM/JOIN phai la bang core.* hoac truy van con")

        if t.kind == "punct" and t.text in "([":
            mo = "[" if t.text == "[" else (prev.norm if _la(prev, "id") else "")
            stack.append(_Khung(mo))
            continue
        if t.kind == "punct" and t.text in ")]":
            if f.expect:
                raise TuChoi("FROM/JOIN thieu bang")
            stack.pop()
            continue
        if t.kind == "punct" and t.text == "," and f.in_from:
            f.expect = True
            continue
        if t.kind == "id" and not t.quoted:
            if n == "from":
                if f.mo in _HAM_CO_FROM:
                    continue
                if _la(prev, "id", "distinct") and (_la(tok(i - 2), "id", "is") or
                                                   (_la(tok(i - 2), "id", "not") and _la(tok(i - 3), "id", "is"))):
                    continue
                f.in_from = True
                f.expect = True
            elif n == "join":
                if not f.in_from:
                    raise TuChoi("JOIN ngoai FROM")
                f.expect = True
            elif n in _HET_FROM:
                f.in_from = False
    if stack[-1].expect:
        raise TuChoi("FROM/JOIN thieu bang")
    if not rels:
        raise TuChoi("cau khong doc bang core.* nao")

    out: List[str] = []
    bang: List[str] = []
    i = 0
    while i < len(toks):
        if i in rels:
            tb = toks[i + 2].norm
            out.append("(SELECT * FROM %s.%s WHERE %s = $1)" % (SCHEMA, tb, COT_NHA_MAY))
            after = tok(i + 3)
            if not (_la(after, "id") and (after.norm == "as" or after.quoted or after.norm not in _KHONG_PHAI_ALIAS)):
                # Khong co bi danh: dat ten bang lam bi danh de `fact_x.cot` cua nguoi viet van dung
                out.append("AS %s" % tb)
            if tb not in bang:
                bang.append(tb)
            i += 3
            continue
        out.append(toks[i].text)
        i += 1
    body = " ".join(out)
    return "SELECT * FROM (\n%s\n) AS %s LIMIT %d" % (body, ALIAS_NGOAI, GIOI_HAN_DONG), tuple(bang)


def kiem_sql(sql: str) -> KiemSql:
    """Kiem cau SQL tu do. ok=False -> ly_do; ok=True -> sql da viet lai (tham so $1 = ma nha may) + bang da doc."""
    try:
        out, bang = _phan_tich(sql)
    except TuChoi as e:
        return KiemSql(False, str(e))
    except (RecursionError, IndexError, KeyError) as e:
        # Loi cua chinh bo tach tren dau vao la -> van la tu choi, khong vo
        return KiemSql(False, "khong phan tich duoc (%s)" % type(e).__name__)
    return KiemSql(True, "", out, bang)
