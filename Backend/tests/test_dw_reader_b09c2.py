# -*- coding: utf-8 -*-
"""B09c2b1 — dw_reader.stock_period: doc nhap/xuat/ton ky INVENTORY da dong tu core.fact_stock_period.

asyncpg gia (khong noi sun_dw):
  (a) SQL_STOCK_PERIOD la hang so trong ALL_SQL, chi SELECT, chi quan he core.*, loc nha may + thang, chi ky ket thuc
      muon nhat, ten vat tu gop theo ma (max + GROUP BY), du 10 cot so + start_known
  (b) numeric (Decimal) -> float, NULL -> 0, start_known NULL -> False, ngay ban sao
  (c) so khong doc duoc / loi ket noi -> DwUnavailable, khong lo mat khau
Chay:  python tests/test_dw_reader_b09c2.py   (tu thu muc Backend). Khong goi Groq / MES / sun_dw.
"""
import asyncio
import io
import os
import re
import sys
from decimal import Decimal

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import dw_reader  # noqa: E402
from app.dw import build_core as bc  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


PW = "Pw!b09c2#kho"
ENV = ("DW_READ_ENABLED", "DW_READ_DSN", "DW_READER_PASSWORD", "DW_READ_TIMEOUT_S")
SAVED = {k: os.environ.get(k) for k in ENV}


def row(code="M1", name="Vat tu 1", known=True, **kw):
    r = {"material_code": code, "material_name": name, "start_known": known}
    for c in dw_reader.STOCK_PERIOD_NUM:
        r[c] = kw.get(c, Decimal("0"))
    return r


class Conn:
    rows = []
    sqls = []

    async def fetch(self, sql, *args):
        Conn.sqls.append((sql, args))
        if "fact_stock_period" in sql:
            return list(Conn.rows)
        return [("raw_tms_20260930",)]

    async def close(self):
        pass


class Kho:
    fail = None

    async def connect(self, dsn, **kw):
        if Kho.fail:
            raise Kho.fail
        return Conn()


REAL_CONNECT = dw_reader.asyncpg.connect
dw_reader.asyncpg.connect = Kho().connect


def run(rows, fail=None):
    Conn.rows, Conn.sqls, Kho.fail = rows, [], fail
    try:
        return asyncio.run(dw_reader.stock_period("FAC01", "2026-08"))
    except dw_reader.DwUnavailable as e:
        return e


def main():
    os.environ["DW_READ_DSN"] = "postgresql://sun_reader@sun_dw:5432/sun_core"
    os.environ["DW_READER_PASSWORD"] = PW
    os.environ["DW_READ_ENABLED"] = "true"
    os.environ.pop("DW_READ_TIMEOUT_S", None)

    # (a) hang so SQL
    s = dw_reader.SQL_STOCK_PERIOD
    check("(a) trong ALL_SQL", s in dw_reader.ALL_SQL)
    check("(a) cau cu van trong ALL_SQL", all(x in dw_reader.ALL_SQL for x in (
        dw_reader.SQL_CLOSED_PERIOD, dw_reader.SQL_STOCK_MONTH, dw_reader.SQL_SNAPSHOT)))
    rels = re.findall(r"\b(?:FROM|JOIN)\s+([A-Za-z_][\w.]*)", s, re.I)
    check("(a) chi quan he core.* %r" % rels, rels and all(r.startswith("core.") for r in rels))
    check("(a) chi SELECT, khong ';'", s.lstrip().upper().startswith("SELECT") and ";" not in s)
    check("(a) doc fact_stock_period + dim_material", "core.fact_stock_period" in s and "core.dim_material" in s)
    check("(a) loc nha may + thang bang tham so", "p.factory = $1" in s and "p.month = $2" in s)
    check("(a) chi ky ket thuc muon nhat (khong cong hai ky cung thang)", "max(end_utc)" in s)
    # B09d1: ten lay dong khong DELETED, id moi nhat (max theo chu cai ra ten dong da xoa — 12 ma FAC01)
    check("(a) ten vat tu gop theo ma truoc khi noi",
          "state IS DISTINCT FROM 'DELETED' DESC, material_id DESC" in s and "max(material_name)" not in s
          and "GROUP BY material_code" in s and "LEFT JOIN" in s)
    check("(a) du 10 cot so = build_core.STOCK_PERIOD_QTY", dw_reader.STOCK_PERIOD_NUM == bc.STOCK_PERIOD_QTY
          and all("p.%s" % c in s for c in dw_reader.STOCK_PERIOD_NUM) and "p.start_known" in s)
    check("(a) cau la bi tu choi", isinstance(asyncio.run(_raises(("SELECT 1 FROM public.t_x", ()))),
                                               dw_reader.DwUnavailable))

    # (b) doi kieu
    got = run([row("M1", "Vat tu 1", True, gr_to_wh=Decimal("382019.44"), except_gr=Decimal("-12"),
                   closing_qty=Decimal("1024806.564"), gap_qty=Decimal("-42")),
               row("M2", None, None, month_start_qty=None)])
    check("(b) tra dict rows + snapshot %r" % (got,), isinstance(got, dict) and len(got["rows"]) == 2)
    if isinstance(got, dict) and len(got["rows"]) == 2:
        a, b = got["rows"]
        check("(b) numeric -> float", type(a["gr_to_wh"]) is float and a["gr_to_wh"] == 382019.44
              and a["closing_qty"] == 1024806.564)
        check("(b) so am giu nguyen (RETURN am, gap am)", a["except_gr"] == -12.0 and a["gap_qty"] == -42.0)
        check("(b) NULL -> 0.0", b["month_start_qty"] == 0.0 and type(b["month_start_qty"]) is float)
        check("(b) start_known True / NULL -> False", a["start_known"] is True and b["start_known"] is False)
        check("(b) ten NULL -> ''", b["material_name"] == "")
        check("(b) du 10 cot so", all(c in a for c in dw_reader.STOCK_PERIOD_NUM))
        check("(b) ngay ban sao 30/09 (%r)" % got["snapshot"], got["snapshot"] == "30/09")
    sql_args = [a for q, a in Conn.sqls if q == dw_reader.SQL_STOCK_PERIOD]
    check("(b) tham so (FAC01, 2026-08) %r" % sql_args, sql_args == [("FAC01", "2026-08")])
    check("(b) ban sao doc schema core_tms", any(a == ("core_tms",) for q, a in Conn.sqls if q == dw_reader.SQL_SNAPSHOT))
    got = run([])
    check("(b) ky khong co dong -> rows rong", isinstance(got, dict) and got["rows"] == [])

    # (c) loi
    got = run([row(closing_qty="khong-phai-so")])
    check("(c) so hong -> DwUnavailable (%r)" % (got,), isinstance(got, dw_reader.DwUnavailable))
    got = run([], fail=OSError("ket noi hong postgresql://sun_reader:%s@sun_dw" % PW))
    check("(c) loi ket noi -> DwUnavailable", isinstance(got, dw_reader.DwUnavailable))
    check("(c) thong bao loi khong lo mat khau", PW not in str(got))
    os.environ["DW_READ_DSN"] = ""
    got = run([row()])
    check("(c) thieu DSN -> DwUnavailable", isinstance(got, dw_reader.DwUnavailable))


async def _raises(q):
    try:
        await dw_reader._run(q)
    except dw_reader.DwUnavailable as e:
        return e
    return None


try:
    main()
finally:
    dw_reader.asyncpg.connect = REAL_CONNECT
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v

print("%d/%d ca dung" % (total - fails, total))
print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
