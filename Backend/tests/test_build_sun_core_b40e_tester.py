# -*- coding: utf-8 -*-
"""B40e — tester doc lap: co tinh lam hong walk_sql loc ngay / stop_types.

Ca:
  * tinh (khong Postgres): tham so la (ngay str / datetime / lop con date ghi de isoformat, stop_types chuoi, dict,
    generator, loai nut co khoang trang / dau nhay / lop con str) -> CoreError; date.min / date.max ra SQL hop le;
    tham so moi dung theo vi tri -> TypeError.
  * tren Postgres tam (container sun_test_b40e_<ngau nhien>, bang "core".kg_edge tu dung, KHONG dung du lieu that):
    - canh hieu_luc con hieu luc (last NULL): di duoc tu ngay first tro ve sau, ke ca 2099; khong di truoc first;
    - canh su_kien first = last = 31/12/2026: dung ngay bien di, 30/12 va 01/01/2027 khong; khoang 31/12..01/01 di;
    - canh first NULL / last co: di moi ngay <= last, khong di sau last; ca hai NULL: di moi ngay;
    - canh hieu_luc last < first (raw bat thuong): khong di o bat ky ngay nao (ghi nhan hanh vi);
    - loc ngay o CA HAI chieu (di nguoc canh);
    - stop_types: nut dau thuoc loai chan van lan; nut loai chan o buoc 1 co mat nhung khong lan; vong quay ve nut dau;
      ket hop on_date + stop_types; khong nhay nha may;
    - SQL sinh ra khong co ';' va chay duoc voi date.min / date.max.

Khong Groq / MES / sun_dw that. Chay: python tests/test_build_sun_core_b40e_tester.py (tu thu muc Backend).
"""
import datetime as dt
import io
import os
import secrets
import sys

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import build_sun_core as bsc  # noqa: E402
from _fact_base import IMAGE, docker_ok, sh, wait_container  # noqa: E402

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


W = bsc.walk_sql
D = dt.date


# ---------------------------------------------------------------- tinh
class _EvilDate(dt.date):
    def isoformat(self):
        return "2026-01-01'); DROP TABLE x; --"


class _EvilStr(str):
    def __eq__(self, o):
        return True

    __hash__ = str.__hash__


def _gen():
    yield "po"


BAD = [
    ("on_date str", dict(on_date="2026-09-29")),
    ("on_date datetime", dict(on_date=dt.datetime(2026, 9, 29, 23, 59))),
    ("on_date lop con date ghi de isoformat", dict(on_date=_EvilDate(2026, 9, 29))),
    ("date_to lop con date", dict(date_from=D(2026, 1, 1), date_to=_EvilDate(2026, 9, 29))),
    ("chi date_to", dict(date_to=D(2026, 9, 29))),
    ("date_from > date_to (31/12 -> 01/01 nguoc)", dict(date_from=D(2027, 1, 1), date_to=D(2026, 12, 31))),
    ("on_date + date_from", dict(on_date=D(2026, 9, 29), date_from=D(2026, 9, 1))),
    ("on_date int", dict(on_date=20260929)),
    ("stop_types chuoi", dict(stop_types="material")),
    ("stop_types dict", dict(stop_types={"po": 1})),
    ("stop_types generator", dict(stop_types=_gen())),
    ("stop_types rong", dict(stop_types=[])),
    ("stop_types injection", dict(stop_types=["po') OR 1=1 --"])),
    ("stop_types khoang trang", dict(stop_types=["po "])),
    ("stop_types hoa", dict(stop_types=["PO"])),
    ("stop_types lop con str __eq__ luon dung", dict(stop_types=[_EvilStr("x'); DROP TABLE y; --")])),
    ("stop_types None ben trong", dict(stop_types=[None])),
    ("stop_types bytes", dict(stop_types=[b"po"])),
]
for name, kw in BAD:
    try:
        s = W("FAC01", "line", 1, **kw)
        check("B40e-T tu choi %s (lai sinh SQL ...%s)" % (name, s[-120:]), False)
    except bc.CoreError:
        check("B40e-T tu choi %s" % name, True)
    except Exception as ex:  # noqa: BLE001
        check("B40e-T tu choi %s bang CoreError (duoc %s: %s)" % (name, type(ex).__name__, ex), False)

for pos in ((4, D(2026, 9, 29)), (4, None, D(2026, 1, 1), D(2026, 2, 1)), (4, None, None, None, ("po",))):
    try:
        W("FAC01", "line", 1, *pos)
        check("B40e-T tham so moi theo vi tri phai TypeError %r" % (pos,), False)
    except TypeError:
        check("B40e-T tham so moi theo vi tri -> TypeError", True)

_smin = W("FAC01", "line", 1, on_date=D.min)
_smax = W("DJVN1", "line", 1, date_from=D.min, date_to=D.max, stop_types=set(bc.KG_NODE_TYPES))
check("B40e-T date.min / date.max ra DATE '0001-01-01' / '9999-12-31', khong ';'",
      "DATE '0001-01-01'" in _smin and "DATE '9999-12-31'" in _smax and ";" not in _smin + _smax)
check("B40e-T stop_types tuple / list / set / frozenset cung chuoi SQL",
      len({W("FAC01", "po", 1, stop_types=k(("po", "material"))) for k in (tuple, list, set, frozenset)}) == 1)
check("B40e-T date_from = date_to = 31/12 giong on_date 31/12",
      W("FAC01", "po", 1, date_from=D(2026, 12, 31), date_to=D(2026, 12, 31)) == W("FAC01", "po", 1,
                                                                                     on_date=D(2026, 12, 31)))

# ---------------------------------------------------------------- Postgres tam
EDGES = [
    # factory, src_type, src_id, dst_type, dst_id, first, last
    ("FAC01", "part", 1, "line", 1, "2025-01-01", None),            # hieu_luc con hieu luc
    ("FAC01", "po", 7, "line", 1, "2026-12-31", "2026-12-31"),      # su_kien ngay bien
    ("FAC01", "line", 1, "equipment", 11, None, "2026-06-30"),      # first NULL, last co
    ("FAC01", "line", 1, "work_station", 9, None, None),            # ca hai NULL
    ("FAC01", "line", 1, "process", 3, "2026-05-10", "2026-05-01"),  # hieu_luc last < first (raw bat thuong)
    ("FAC01", "material", 5, "partner", 60, None, None),            # sau vat tu
    ("FAC01", "po", 8, "material", 5, "2026-12-31", "2027-01-01"),   # su kien qua nam
    ("FAC01", "material", 5, "line", 1, None, None),                # vong line 1 <-> material 5
    ("DJVN1", "line", 1, "po", 99, None, None),                     # nha may khac, cung id
]


def lit(v):
    return "NULL" if v is None else ("'%s'" % v)


def docker_part():
    cname = "sun_test_b40e_%s" % secrets.token_hex(4)
    r = sh(["docker", "run", "-d", "--name", cname, "-e", "POSTGRES_USER=sun_dw",
            "-e", "POSTGRES_PASSWORD=" + secrets.token_hex(12), "-e", "POSTGRES_DB=sun_dw", IMAGE])
    if r.returncode != 0:
        check("docker run: " + r.stderr.strip(), False)
        return
    try:
        if not wait_container(cname):
            check("postgres trong %s khong san sang" % cname, False)
            return

        def q(sql):
            r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", "sun_dw", "-XAtq", "-v",
                    "ON_ERROR_STOP=1", "-f", "-"], input=sql, stdin=None)
            return r.returncode, r.stdout, r.stderr

        vals = ", ".join("(%s, %s, %d, %s, %d, %s::date, %s::date)" % (lit(f), lit(a), i, lit(b), j, lit(d0), lit(d1))
                         for f, a, i, b, j, d0, d1 in EDGES)
        # MHM-P2b1: walk_sql loc e.rel (rel di_walk: false cua B) -> bang tam co cot rel nhu kg_edge that (core_98: moi
        # nhanh ghi rel hang, khong NULL); canh test deu la rel di duoc ('chua').
        rc, _o, err = q('CREATE SCHEMA "%s"; CREATE TABLE "%s".kg_edge (factory text, src_type text, src_id bigint, '
                        'dst_type text, dst_id bigint, first_date date, last_date date, rel text NOT NULL DEFAULT '
                        '\'chua\'); INSERT INTO "%s".kg_edge (factory, src_type, src_id, dst_type, dst_id, first_date, '
                        'last_date) VALUES %s;' % (bsc.VIEW, bsc.VIEW, bsc.VIEW, vals))
        check("tao kg_edge tam: %s" % err.strip(), rc == 0)

        def walk(*a, **k):
            rc, out, err = q(W(*a, **k))
            return set(out.splitlines()) if rc == 0 else {"LOI " + err.strip()}

        # hieu_luc con hieu luc
        for d, want in ((D(2025, 1, 1), True), (D(2099, 12, 31), True), (D(2026, 9, 29), True),
                        (D(2024, 12, 31), False)):
            got = walk("FAC01", "part", 1, steps=1, on_date=d)
            check("hieu_luc last NULL on_date %s -> %s (duoc %s)" % (d, want, sorted(got)), ("line:1" in got) == want)
        got = walk("FAC01", "part", 1, steps=1, date_from=D(2020, 1, 1), date_to=D(2024, 12, 31))
        check("hieu_luc: khoang ket thuc truoc first khong di %s" % sorted(got), got == {"part:1"})
        got = walk("FAC01", "part", 1, steps=1, date_from=D(2020, 1, 1), date_to=D(2025, 1, 1))
        check("hieu_luc: khoang cham dung first thi di %s" % sorted(got), "line:1" in got)

        # su_kien bien 31/12
        for d, want in ((D(2026, 12, 31), True), (D(2026, 12, 30), False), (D(2027, 1, 1), False)):
            got = walk("FAC01", "po", 7, steps=1, on_date=d)
            check("su_kien 31/12 on_date %s -> %s (%s)" % (d, want, sorted(got)), ("line:1" in got) == want)
        for a, b, want in ((D(2026, 12, 31), D(2027, 1, 1), True), (D(2027, 1, 1), D(2027, 1, 2), False),
                           (D(2026, 12, 1), D(2026, 12, 30), False), (D(2026, 1, 1), D(2027, 12, 31), True)):
            got = walk("FAC01", "po", 7, steps=1, date_from=a, date_to=b)
            check("su_kien 31/12 khoang %s..%s -> %s (%s)" % (a, b, want, sorted(got)), ("line:1" in got) == want)
        # su kien qua nam 31/12 -> 01/01
        for d, want in ((D(2026, 12, 31), True), (D(2027, 1, 1), True), (D(2027, 1, 2), False)):
            got = walk("FAC01", "po", 8, steps=1, on_date=d)
            check("su_kien 31/12..01/01 on_date %s -> %s (%s)" % (d, want, sorted(got)), ("material:5" in got) == want)

        # first NULL, last co; ca hai NULL; last < first
        for d, want in ((D.min, True), (D(2026, 6, 30), True), (D(2026, 7, 1), False)):
            got = walk("FAC01", "line", 1, steps=1, on_date=d)
            check("first NULL last 30/06 on_date %s -> %s (%s)" % (d, want, sorted(got)), ("equipment:11" in got) == want)
            check("first/last NULL on_date %s van di (%s)" % (d, sorted(got)), "work_station:9" in got)
        for d in (D(2026, 5, 1), D(2026, 5, 5), D(2026, 5, 10)):
            got = walk("FAC01", "line", 1, steps=1, on_date=d)
            check("hieu_luc last < first: on_date %s khong di (hanh vi hien tai) %s" % (d, sorted(got)),
                  "process:3" not in got)
        got = walk("FAC01", "line", 1, steps=1)
        check("khong loc: canh last < first van di %s" % sorted(got), "process:3" in got)

        # chieu nguoc: tu line:1 di nguoc canh po:7 -> line:1
        got = walk("FAC01", "line", 1, steps=1, on_date=D(2026, 12, 30))
        check("loc ngay o chieu nguoc: po:7 khong toi ngay 30/12 %s" % sorted(got), "po:7" not in got)
        got = walk("FAC01", "line", 1, steps=1, on_date=D(2026, 12, 31))
        check("loc ngay o chieu nguoc: po:7 toi ngay 31/12 %s" % sorted(got), "po:7" in got and "part:1" in got)

        # stop_types
        full = walk("FAC01", "material", 5, steps=2)
        got = walk("FAC01", "material", 5, steps=2, stop_types=("material",))
        check("nut dau loai chan van lan (2 buoc = khong chan, vi khong vat tu nao khac) %s / %s"
              % (sorted(got), sorted(full)), got == full and "partner:60" in got and "part:1" in got)
        got = walk("FAC01", "line", 1, steps=2, stop_types=("material",))
        check("vat tu buoc 1 co mat nhung khong lan -> partner:60 mat %s" % sorted(got),
              "material:5" in got and "partner:60" not in got)
        got = walk("FAC01", "line", 1, steps=3, stop_types=("line",))
        check("vong quay ve nut dau loai chan: van co partner:60 (qua material) %s" % sorted(got),
              "partner:60" in got and "line:1" in got)
        got = walk("FAC01", "po", 8, steps=3, on_date=D(2027, 1, 1), stop_types=("line",))
        check("on_date + stop_types: po:8 -> material:5 -> line:1 (co, khong lan) + partner:60 %s" % sorted(got),
              {"po:8", "material:5", "line:1", "partner:60"} <= got and "part:1" not in got
              and "work_station:9" not in got)
        got = walk("FAC01", "line", 1, steps=4, date_from=D.min, date_to=D.max, stop_types=list(bc.KG_NODE_TYPES))
        check("chan moi loai: chi nut dau + ke 1 buoc %s" % sorted(got),
              got == walk("FAC01", "line", 1, steps=1, date_from=D.min, date_to=D.max))
        got = walk("DJVN1", "line", 1, steps=4, on_date=D(2026, 12, 31), stop_types=("po",))
        check("khong nhay nha may khi loc %s" % sorted(got), got == {"line:1", "po:99"})
        got = walk("FAC01", "line", 1, steps=0, on_date=D(2026, 12, 31), stop_types=("line",))
        check("0 buoc + loc -> chi nut dau %s" % sorted(got), got == {"line:1"})
    finally:
        sh(["docker", "rm", "-f", "-v", cname])


if docker_ok():
    docker_part()
else:
    check("docker co san (image %s)" % IMAGE, False)

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "HONG", fails, n))
sys.exit(1 if fails else 0)
