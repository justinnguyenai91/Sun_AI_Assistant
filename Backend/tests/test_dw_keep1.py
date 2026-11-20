"""DW-KEEP1 (owner 19/11, GS E641): keep one raw copy per source.

The older copy is dropped only AFTER the new copy loaded OK; a failed load keeps the older copy.
Offline: list_dbs / load_source / drop_db are stubbed, no database is touched.
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app.dw import drive_fetch  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

FAILS = []
TOTAL = [0]


def check(name, ok, got=None):
    TOTAL[0] += 1
    print(("OK   " if ok else "SAI  ") + name + ("" if ok else "  -> %r" % (got,)))
    if not ok:
        FAILS.append(name)


os.environ.pop("DW_KEEP", None)
check("default keep is 1", lr.DEFAULT_KEEP == 1, lr.DEFAULT_KEEP)

# pick_drop with keep=1
check("old + new -> drop old", lr.pick_drop(["raw_tms_20261117", "raw_tms_20261118"], 1) == ["raw_tms_20261117"],
      lr.pick_drop(["raw_tms_20261117", "raw_tms_20261118"], 1))
check("only old (new failed, no db) -> drop nothing", lr.pick_drop(["raw_tms_20261117"], 1) == [],
      lr.pick_drop(["raw_tms_20261117"], 1))
check("failed load leftover _loading -> drop only _loading, keep old",
      lr.pick_drop(["raw_tms_20261117", "raw_tms_20261118_loading"], 1) == ["raw_tms_20261118_loading"],
      lr.pick_drop(["raw_tms_20261117", "raw_tms_20261118_loading"], 1))
check("per source: tms new + djvn old only -> drop tms old only",
      lr.pick_drop(["raw_tms_20261117", "raw_tms_20261118", "raw_djvn_20261117"], 1) == ["raw_tms_20261117"],
      lr.pick_drop(["raw_tms_20261117", "raw_tms_20261118", "raw_djvn_20261117"], 1))
check("non-raw names never dropped",
      lr.pick_drop(["sun_core", "sun_dw", "postgres", "tms_review", "raw_tms_20261118"], 1) == [])


def night(load_ok):
    """Run _run_locked with one TMS source; return (dbs after, events order)."""
    dbs = ["raw_tms_20261117", "sun_core"]
    events = []
    entry = {"name": "TMS_backup_2026-11-18_2210.sql", "id": "x"}
    drive_fetch.read_manifest = lambda d: {"TMS": entry}
    lr.source_entry = lambda drive, src: (drive.get(src), None)
    lr.restore_orphans = lambda: []
    lr.list_dbs = lambda: list(dbs)
    lr.check_free = lambda dest, name: None

    def load_source(src, ent, rec, tables):
        events.append("load")
        if not load_ok:
            raise lr.LoadError("pg_restore failed (stub)")
        dbs.append(lr.db_name(src, ent["name"]))

    def drop_db(name):
        events.append("drop " + name)
        dbs.remove(name)

    lr.load_source = load_source
    lr.drop_db = drop_db
    tmp = tempfile.mkdtemp(prefix="sun_dwkeep1_")
    lr._run_locked(tmp, ("TMS",), lr.CORE_TABLES, None)
    return dbs, events


dbs, ev = night(True)
check("load OK -> old dropped, new kept", sorted(dbs) == ["raw_tms_20261118", "sun_core"], dbs)
check("drop happens after the load", ev[:1] == ["load"] and "drop raw_tms_20261117" in ev[1:], ev)
dbs, ev = night(False)
check("load failed -> old copy kept", "raw_tms_20261117" in dbs and not any(e.startswith("drop raw_tms_20261117") for e in ev), (dbs, ev))

print("TONG: %d loi" % len(FAILS))
print("Passed: %d/%d" % (TOTAL[0] - len(FAILS), TOTAL[0]))
sys.exit(1 if FAILS else 0)
