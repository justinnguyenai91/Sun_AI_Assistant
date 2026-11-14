# -*- coding: utf-8 -*-
"""KHOAN-412 (A) warehouse locks for the new table fact_shift_workforce (DE 4.12, tests a-d).

(a) the new table's column set is exactly the approved one; its SQL reads from t_hr_employee
    only the join key, the factory key and the two approved columns (i_code -> worker_code,
    i_name -> worker_name).
(b) every forbidden column of the DE list, if it appeared in the new table, is caught by the
    same forbidden_column() scan that build_core --check runs over every core column (line:
    the _check column loop) — one check per column, i.e. the mutation of adding that column
    to the table's SQL makes --check fail.
(c) fact_line_workforce and every other core table carry no worker_name / worker_code:
    forbidden for them, absent from their SQL; HR_PERSON_TABLES is exactly {fact_shift_workforce}.
(d) the --check recompute for the new table is independent and two-way: _sw_keys_sql rebuilds
    the expected rows from raw with its own spelled-out filters and compares with EXCEPT ALL
    in both directions over all nine columns, dispatched from _check_facts.

Run:  python tests/test_412_warehouse_locks.py   (from Backend). No Docker.
"""
import inspect
import io
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402

fails = 0
n_checks = 0


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("FAIL", name)


from app.dw import truy_vet_serial as _tvse  # noqa: E402

tvse_sql_scans = _tvse.sql_scans()
tvse_sql_po_count = _tvse.sql_po_count()

SW = bc.SW_TABLE
check("SW table name is fact_shift_workforce", SW == "fact_shift_workforce")
check("HR_PERSON_TABLES is exactly the new table", bc.HR_PERSON_TABLES == frozenset({SW}))

# (a) exact column set (from the build's own EXPECTED_TYPES registry)
cols = {k.split(".", 1)[1] for k in bc.EXPECTED_TYPES if k.startswith(SW + ".")}
check("(a) column set is exactly the approved nine", cols == {
    "factory", "line_id", "line_code", "process_id", "process_code", "work_date",
    "shift_code", "worker_code", "worker_name"})
check("(a) NOT NULL set is factory/work_date/worker_code/worker_name",
      set(bc.FACT_NOT_NULL.get(SW) or ()) == {"factory", "work_date", "worker_code", "worker_name"})
sql_all = bc.load_sql()
m = re.search(r"CREATE TABLE mes_core_new\.fact_shift_workforce AS(.*?)CREATE INDEX", sql_all, re.S)
check("(a) CREATE TABLE for the new table exists in load_sql()", m is not None)
sw_sql = m.group(1) if m else ""
check("(a) source is t_md_daily_workforce_info joined to t_hr_employee",
      "t_md_daily_workforce_info" in sw_sql and "t_hr_employee" in sw_sql)
check("(a) only the approved HR columns are read (i_code -> worker_code, i_name -> worker_name)",
      re.search(r"e\.i_code\s+AS worker_code", sw_sql) is not None
      and re.search(r"e\.i_name\s+AS worker_name", sw_sql) is not None)
hr_reads = set(re.findall(r"\be\.(i_[a-z_]+)", sw_sql))
check("(a) t_hr_employee columns touched are only join/factory keys + the two approved",
      hr_reads <= {"i_hr_employee_id", "i_factory_code", "i_code", "i_name"})

# (b) every forbidden column of the DE list is forbidden for the new table
DE_FORBIDDEN = ("i_hr_employee_id", "hr_employee_id", "employee_id", "i_employee_info_code",
                "i_employee_info_id", "i_hr_department_id", "department_id", "i_job", "user_id",
                "i_usr_log_i", "i_usr_log_u", "i_description", "i_name", "i_code",
                "sex", "gender", "hire_day", "hire_date", "enroll_no", "enroll_name", "last_name")
for c in DE_FORBIDDEN:
    check("(b) forbidden in the new table: %s" % c, bc.forbidden_column(SW, c))
check("(b) the two approved columns are NOT forbidden in the new table",
      not bc.forbidden_column(SW, "worker_name") and not bc.forbidden_column(SW, "worker_code"))
check("(b) --check's column scan uses forbidden_column", "forbidden_column(tbl, name)" in inspect.getsource(bc))

# (c) no other table carries the person columns
for t in bc.ALL_TABLES:
    if t == SW:
        continue
    check("(c) worker columns forbidden in %s" % t,
          bc.forbidden_column(t, "worker_name") and bc.forbidden_column(t, "worker_code"))
parts = re.split(r"CREATE TABLE mes_core_new\.(\w+)", sql_all)
_no_comments = lambda s: "\n".join(l for l in s.splitlines() if not l.strip().startswith("--"))  # noqa: E731
sections = {parts[i]: _no_comments(parts[i + 1]) for i in range(1, len(parts) - 1, 2)}
for t, body in sections.items():
    if t == SW:
        continue
    check("(c) SQL of %s has no worker_name/worker_code" % t,
          "worker_name" not in body and "worker_code" not in body)
check("(c) fact_line_workforce SQL has no person columns",
      "worker_name" not in sections.get("fact_line_workforce", "x")
      and "worker_code" not in sections.get("fact_line_workforce", "x"))
check("(a/c) fact_scan_all_process gained the serial key + lot (core_21)",
      "serial_label_id" in sections.get("fact_scan_all_process", "")
      and "lot_no" in sections.get("fact_scan_all_process", ""))
check("(a/c) scan_time_vn is i_scan_time + 7 hours in the warehouse (VN scan time)",
      "i_scan_time + interval '7 hours'" in sections.get("fact_scan_all_process", ""))

# (e) E178: fact_scan_all_process must NOT re-store what fact_production_scan already has
_sa = sections.get("fact_scan_all_process", "")
check("(e) E178 scan key present (scan_id + serial_label_id)",
      "AS scan_id" in _sa and "AS serial_label_id" in _sa)
for _dup in ("po_id", "workstation_id", "process_id", "line_id"):
    check("(e) E178 no duplicated column in core_21: %s" % _dup, ("AS " + _dup) not in _sa)
    check("(e) E178 no duplicated column in EXPECTED_TYPES: %s" % _dup,
          ("fact_scan_all_process." + _dup) not in bc.EXPECTED_TYPES)
check("(e) E178 the trace joins fact_production_scan on scan_id",
      "fact_production_scan" in tvse_sql_scans and "scan_id" in tvse_sql_scans)
check("(e) PO count of a day does not use plan_date",
      "plan_date" not in tvse_sql_po_count and "count(DISTINCT" in tvse_sql_po_count)

# (d) independent two-way recompute in --check
src_keys = inspect.getsource(bc._sw_keys_sql)
check("(d) recompute compares both ways (EXCEPT ALL x2)", src_keys.count("EXCEPT ALL") >= 2)
check("(d) recompute reads raw workforce + employee tables itself",
      "t_md_daily_workforce_info" in src_keys and "t_hr_employee" in src_keys)
check("(d) recompute spells out the live filter instead of reusing the build filter",
      "i_state NOT IN ('DELETED')" in src_keys)
check("(d) _check_facts dispatches the new table's check",
      "_check_shift_workforce" in inspect.getsource(bc._check_facts))
check("(d) duplicate-key + NULL-code + go-live guards exist in the check",
      all(s in inspect.getsource(bc._check_shift_workforce)
          for s in ("count(DISTINCT (factory, process_id, work_date, shift_code, worker_code))",
                    "line_code IS NULL", "work_date <")))

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, n_checks))
sys.exit(1 if fails else 0)
