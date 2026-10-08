# -*- coding: utf-8 -*-
"""B10b-0 — test tinh cho SQL do `app/dw/sql/do_b10b0_nhan_lo.sql` (chi doc, chay tay tren DB raw).

File nay chay bang `psql -U sun_dw` (chu so huu kho) nen moi cau ghi lot vao la ghi that -> test chan tu van ban:
  A. sau khi bo chu thich (-- va /* */ long nhau) va bo chuoi ('..', E'..', $tag$..$tag$): moi cau (tach theo ;)
     phai bat dau bang SELECT / WITH; khong co tu khoa ghi (INSERT UPDATE DELETE MERGE CREATE DROP ALTER TRUNCATE
     COPY GRANT REVOKE VACUUM CALL DO SET ROLE/SESSION...), khong ham ghi / doc file / doi cau hinh (pg_*file*,
     lo_import/export, set_config, dblink, pg_terminate_backend...), khong lenh psql (\\copy, \\o, \\!).
  B. khong cot cam: build_core.FORBIDDEN_COLUMNS + moi FORBIDDEN_BY_TABLE (lay tu module, khong chep tay);
     khong SELECT * / x.*; moi cau co CTE nha may `f` va loc theo no.
  C. file that dat; Q1..Q5 du; khong byte dieu khien.
  D. dot bien (ban sao trong tempfile.mkdtemp()): create table, "-- x\\nDELETE", hoa-thuong, chu thich chen,
     nhieu cau tren mot dong, chuoi chua ; va tu khoa (khong duoc bao sai), \\copy, cot cam, SELECT *, bo loc
     nha may -> bo kiem phai bat (hoac phai im voi ca am).
Chay:  python tests/test_do_b10b0_tinh.py   (tu thu muc Backend). Khong goi kho / MES / Groq.
"""
import io
import os
import re
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.dw import build_core  # noqa: E402

SQL_PATH = os.path.join(os.path.dirname(__file__), "..", "app", "dw", "sql", "do_b10b0_nhan_lo.sql")

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


class Loi(ValueError):
    pass


def tach(sql):
    """Bo chu thich + chuoi, tra (van ban da lam sach, so chuoi). Postgres: /* */ long nhau; '' trong chuoi la
    dau nhay; E'..' cho phep \\' ; $tag$..$tag$. Chu thich thay bang dau cach vi Postgres coi no la khoang trang
    (DEL/**/ETE la hai tu, khong phai DELETE)."""
    out = []
    i, n = 0, len(sql)
    while i < n:
        c = sql[i]
        if sql.startswith("--", i):
            j = sql.find("\n", i)
            i = n if j < 0 else j
            out.append(" ")
        elif sql.startswith("/*", i):
            depth, i = 1, i + 2
            while i < n and depth:
                if sql.startswith("/*", i):
                    depth, i = depth + 1, i + 2
                elif sql.startswith("*/", i):
                    depth, i = depth - 1, i + 2
                else:
                    i += 1
            if depth:
                raise Loi("chu thich /* khong dong")
            out.append(" ")
        elif c == "'":
            esc = i > 0 and sql[i - 1] in "eE" and (i < 2 or not (sql[i - 2].isalnum() or sql[i - 2] == "_"))
            i += 1
            while True:
                if i >= n:
                    raise Loi("chuoi khong dong")
                if esc and sql[i] == "\\":
                    i += 2
                    continue
                if sql[i] == "'":
                    if sql.startswith("''", i):
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            out.append("''")
        elif c == "$":
            m = re.match(r"\$([A-Za-z_][A-Za-z0-9_]*)?\$", sql[i:])
            if m and not (i > 0 and (sql[i - 1].isalnum() or sql[i - 1] == "_")):
                tag = m.group(0)
                j = sql.find(tag, i + len(tag))
                if j < 0:
                    raise Loi("chuoi $ khong dong")
                i = j + len(tag)
                out.append("''")
            else:
                out.append(c)
                i += 1
        elif c == '"':
            # ten trich dan: giu noi dung (de bat cot cam "i_email") nhung bo dau nhay
            j = sql.find('"', i + 1)
            if j < 0:
                raise Loi("ten trich dan khong dong")
            out.append(" " + sql[i + 1:j] + " ")
            i = j + 1
        else:
            out.append(c)
            i += 1
    return "".join(out)


TU_GHI = ("INSERT", "UPDATE", "DELETE", "MERGE", "CREATE", "DROP", "ALTER", "TRUNCATE", "COPY", "GRANT",
          "REVOKE", "VACUUM", "ANALYZE", "CLUSTER", "REINDEX", "CALL", "DO", "LOCK", "COMMENT", "REFRESH",
          "SECURITY", "LISTEN", "NOTIFY", "PREPARE", "EXECUTE", "DISCARD", "RESET", "IMPORT", "LOAD", "INTO")
TU_GHI_RX = re.compile(r"\b(%s)\b" % "|".join(TU_GHI), re.I)
SET_RX = re.compile(r"\bSET\s+(ROLE|SESSION|LOCAL|search_path|statement_timeout|default_transaction)\b|^\s*SET\b",
                    re.I | re.M)
HAM_RX = re.compile(r"\b(pg_\w*file\w*|pg_read_\w+|pg_ls_\w+|pg_stat_file|lo_\w+|set_config|dblink\w*|"
                    r"pg_terminate_backend|pg_cancel_backend|pg_reload_conf|pg_rotate_logfile|pg_switch_wal|"
                    r"pg_advisory\w*|nextval|setval|txid_\w+|pg_sleep\w*)\s*\(", re.I)
SAO_RX = re.compile(r"(\bSELECT\s+(DISTINCT\s+)?|,\s*|\b[A-Za-z_][A-Za-z0-9_]*\s*\.\s*)\*", re.I)
CAM = set(build_core.FORBIDDEN_COLUMNS)
for _v in build_core.FORBIDDEN_BY_TABLE.values():
    CAM |= set(_v)
CAM = {c.lower() for c in CAM}


def kiem(sql):
    """Tra danh sach loi (rong = dat)."""
    loi = []
    if any(ord(ch) < 32 and ch not in "\n\r\t" for ch in sql):
        loi.append("byte dieu khien")
    try:
        sach = tach(sql)
    except Loi as e:
        return ["khong tach duoc: %s" % e]
    if "\\" in sach:
        loi.append("lenh psql / gach cheo ngoai chuoi")
    cau = [c.strip() for c in sach.split(";") if c.strip()]
    if not cau:
        loi.append("khong co cau nao")
    for k, c in enumerate(cau, 1):
        if not re.match(r"(SELECT|WITH)\b", c, re.I):
            loi.append("cau %d khong bat dau bang SELECT/WITH" % k)
        m = TU_GHI_RX.search(c)
        if m:
            loi.append("cau %d co tu ghi %s" % (k, m.group(1).upper()))
        if SET_RX.search(c):
            loi.append("cau %d co SET" % k)
        m = HAM_RX.search(c)
        if m:
            loi.append("cau %d goi ham cam %s" % (k, m.group(1)))
        if SAO_RX.search(c):
            loi.append("cau %d co SELECT *" % k)
        cot = {w.lower() for w in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", c)} & CAM
        if cot:
            loi.append("cau %d co cot cam %s" % (k, sorted(cot)))
        # moi cau phai suy nha may tu ten DB va loc theo no (khong lan nha may)
        if not re.search(r"\bf\s+AS\s*\(\s*SELECT\s+CASE\s+WHEN\s+current_database\s*\(\s*\)", c, re.I) \
                or not re.search(r"\(\s*SELECT\s+fac\s+FROM\s+f\s*\)", c, re.I):
            loi.append("cau %d thieu CTE nha may f" % k)
    return loi


def main():
    # B10b-0b import tach()/kiem() tu file nay -> phan chay test va boc stdout chi khi chay truc tiep
    global SQL, RAW
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    # ---- C. file that ----
    with open(SQL_PATH, "rb") as fh:
        RAW = fh.read()
    SQL = RAW.decode("utf-8")
    check("C file that dat: %s" % kiem(SQL), kiem(SQL) == [])
    check("C khong byte 0x08", RAW.count(bytes([8])) == 0)
    check("C du Q1..Q5", all(("'Q%d' AS q" % k) in SQL for k in range(1, 6)))
    check("C 5 cau", len([c for c in tach(SQL).split(";") if c.strip()]) == 5)
    check("C co DELETED (luat B09c2b6)", "'DELETED'" in SQL)
    check("C ca hai nha may", "'FAC01'" in SQL and "'DJVN1'" in SQL)
    check("C cam lay tu module (>= 20 cot)", len(CAM) >= 20 and "i_email" in CAM and "i_usr_log_i" in CAM)

    # ---- A/B. ham kiem: ca am va ca duong tren mau nho ----
    OK = ("WITH f AS (SELECT CASE WHEN current_database() LIKE 'raw\\_tms\\_%' THEN 'FAC01' END AS fac)\n"
          "SELECT count(*) FROM public.t_label l WHERE l.i_factory_code = (SELECT fac FROM f)")
    check("A mau goc dat", kiem(OK + ";") == [])
    AM = {  # phai im: tu khoa nam trong chuoi / chu thich / ten dai hon
        "chuoi chua DELETE ; DROP": OK.replace("count(*)", "count(*) FILTER (WHERE l.i_state <> 'x; DELETE; DROP')"),
        "chu thich chua INSERT": "-- INSERT INTO x\n/* DROP TABLE y; */" + OK,
        "DELETED khong phai DELETE": OK + " AND l.i_state = 'DELETED' AND 1 = 1",
        "chuoi $$": OK.replace("count(*)", "count(*) FILTER (WHERE l.label_no <> $q$; drop table x$q$)"),
        "E'' co \\'": OK.replace("count(*)", "count(*) FILTER (WHERE l.label_no <> E'a\\'; delete')"),
        "ten cot co tu ghi ben trong": OK.replace("count(*)", "count(l.updated_at), count(l.created_by)"),
        "count(*) khong phai SELECT *": OK,
    }
    for ten, s in AM.items():
        check("A ca am im: %s -> %s" % (ten, kiem(s + ";")), kiem(s + ";") == [])
    DUONG = {
        "create table": OK + ";\ncreate table x()",
        "-- x\\nDELETE": OK + ";\n-- x\nDELETE FROM public.t_label",
        "hoa thuong DeLeTe": OK + "; DeLeTe FROM public.t_label",
        "insert trong WITH": OK.replace("SELECT count(*)", "INSERT INTO z SELECT count(*)"),
        "update trong CTE": "WITH u AS (UPDATE public.t_label SET qty = 0 RETURNING 1) " + OK[5:],
        "chu thich chen giua": OK + "; /* a */ DROP /* b */ TABLE x",
        "chu thich long nhau giau cau": OK + "; /* a /* b */ c */ TRUNCATE x",
        "nhieu cau 1 dong": OK + "; SELECT 1; ALTER TABLE x ADD c int",
        "chuoi dong som roi xoa": OK + " AND 'a' = 'a'; delete from x",
        # bo chu thich truoc khi bo chuoi thi '--' nuot phan con lai cua dong (ca bien muc 5)
        "chuoi '--' roi xoa": OK + " AND l.label_no <> '--'; delete from x",
        "chuoi '/*' roi xoa": OK + " AND l.label_no <> '/*'; delete from x; select '*/'",
        "copy to program": OK + "; COPY (SELECT 1) TO PROGRAM 'id'",
        "grant": OK + "; GRANT ALL ON x TO y",
        "set role": OK + "; SET ROLE postgres",
        "set_config": OK.replace("count(*)", "set_config('a', 'b', false)"),
        "pg_read_file": OK.replace("count(*)", "pg_read_file('/etc/passwd')"),
        "lo_export": OK.replace("count(*)", "lo_export(1, '/tmp/x')"),
        "pg_terminate_backend": OK.replace("count(*)", "pg_terminate_backend(1)"),
        "\\copy psql": OK + ";\n\\copy x to '/tmp/x'",
        "\\! psql": OK + ";\n\\! id",
        "select into": OK.replace("FROM public", "INTO tam FROM public"),
        "cot cam i_email": OK.replace("count(*)", "l.i_email"),
        "cot cam hoa I_FULL_NAME": OK.replace("count(*)", "l.I_FULL_NAME"),
        "cot cam trich dan": OK.replace("count(*)", 'l."i_phone"'),
        "cot cam theo bang i_usr_log_i": OK.replace("count(*)", "l.i_usr_log_i"),
        "SELECT *": OK.replace("count(*)", "*"),
        "SELECT l.*": OK.replace("count(*)", "l.*"),
        "thieu CTE nha may": "SELECT count(*) FROM public.t_label",
        "chuoi khong dong": OK + " AND l.label_no = 'abc",
        "chu thich khong dong": OK + " /* abc",
        "DO block": "DO $$ BEGIN DELETE FROM x; END $$",
        "byte dieu khien": OK.replace("count", "co\x08unt"),
    }
    for ten, s in DUONG.items():
        check("A/B ca duong bat: %s" % ten, kiem(s + ";") != [])

    # ---- D. dot bien file that (ban sao trong mkdtemp) ----
    DOT_BIEN = {
        "create table x()": lambda s: s + "\ncreate table x();\n",
        "-- x\\nDELETE": lambda s: s + "\n-- x\nDELETE FROM public.t_label;\n",
        "Q4 doi thanh UPDATE": lambda s: s.replace("SELECT 'Q4'", "UPDATE public.t_label SET qty = 0; SELECT 'Q4'", 1),
        "Q3 them i_full_name": lambda s: s.replace("SELECT sl.i_type,", "SELECT sl.i_type, l.i_full_name,", 1),
        "Q5 bo loc nha may": lambda s: s[:s.index("-- Q5")] + "SELECT 'Q5' AS q, count(*) FROM mes_core.fact_stock_move m;\n",
        "Q1 SELECT *": lambda s: s.replace("SELECT 'Q1' AS q,", "SELECT *, 'Q1' AS q,", 1),
        "them \\o": lambda s: "\\o /tmp/x\n" + s,
    }
    t = tempfile.mkdtemp(prefix="b10b0_test_")
    try:
        for ten, f in DOT_BIEN.items():
            p = os.path.join(t, "dot_bien.sql")
            moi = f(SQL)
            check("D dot bien thuc su doi file: %s" % ten, moi != SQL)
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(moi)
            with open(p, encoding="utf-8") as fh:
                check("D dot bien bi bat: %s" % ten, kiem(fh.read()) != [])
    finally:
        shutil.rmtree(t)

    print("%d kiem tra" % total)
    print("DAT — 0 loi" if fails == 0 else "HONG — %d loi" % fails)
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
