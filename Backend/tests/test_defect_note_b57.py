# -*- coding: utf-8 -*-
"""B57 — ghi chu "nha may chua khai bao loi thanh pham tren MES" (chu SP 05/10, phuong an c).

Ghi chu bat khi: endpoint /process-defect/search*, co factoryCode production, rows rong hoac moi qty = 0 (doc duoc),
VA kho co 0 dong facts_daily_defect product MANUAL cua nha may (hien la DJVN1). Kho co >= 1 dong -> tu tat.

Gia dw_reader._run (kho) va ApiDataAdapter._execute_api (MES): 0 luot MES / Groq / sun_dw.
  (a) SQL hang so: trong ALL_SQL, chi core.*, tham so $1, khong SELECT *
  (b) so: rows rong / qty 0 / "0" / None -> ghi chu; "abc" / NaN / Infinity / am / > 0 / bool -> khong
  (c) du lieu: span (None, 0) -> ghi chu; TMS co dong -> khong; part-defect / PO / thieu factoryCode / routing test
      -> khong; hai nha may -> chi DJVN; goi nhieu buoc -> mot ghi chu; moi template process-defect trong yaml deu moc
  (d) ha tang: kho tat / DwUnavailable / timeout / loi la -> khong ghi chu, rows nguyen; MesAuthError / RuntimeError
      di qua nguyen ven; ngoai data_notes.begin() khong vo; cache 1 gio
  (e) dot bien: bo dieu kien count = 0 -> ca TMS phai bat duoc
Chay:  python tests/test_defect_note_b57.py   (tu thu muc Backend).
"""
import asyncio
import inspect
import io
import os
import re
import sys
import textwrap
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import yaml  # noqa: E402

from app.adapters import data_notes, dw_reader  # noqa: E402
from app.adapters import mes_api_adapter as maa  # noqa: E402
from app.adapters.errors import MesAuthError  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


ENV_KEYS = ("DW_READ_ENABLED", "DW_READ_DSN")
SAVED = {k: os.environ.get(k) for k in ENV_KEYS}
REAL = {"_run": dw_reader._run, "_execute_api": maa.ApiDataAdapter._execute_api}
DEFECT = "/process-defect/search-v2"
# Kho gia: so dong product MANUAL theo ma goc nha may
SPAN = {"FAC01": (date(2024, 3, 1), 1234), "DJVN1": (None, 0)}


class Kho:
    def __init__(self):
        self.calls = []
        self.raise_exc = None

    async def run(self, *queries):
        out = []
        for sql, args in queries:
            self.calls.append((sql, args))
            if self.raise_exc is not None:
                raise self.raise_exc
            if sql not in dw_reader.ALL_SQL:
                raise dw_reader.DwUnavailable("ngoai ALL_SQL")
            first, n = SPAN.get(args[0], (None, 0))
            out.append([{"first_date": first, "n": n}])
        return out


KHO = Kho()


class Api:
    rows = []
    exc = None


async def fake_execute_api(self, plan):
    if Api.exc is not None:
        raise Api.exc
    return Api.rows


def plan(factory="DJVN", endpoint=DEFECT, measure=True):
    f = {"from": "2026-09-01", "to": "2026-09-30"}
    if factory is not None:
        f["factoryCode"] = factory
    p = {"entity": "defect", "action": "statistic", "endpoint": endpoint, "method": "GET", "filters": f,
         "template_id": "quality.process_defect.raw"}
    if measure:
        p["measure"] = {"var": "defect_count", "op": "sum", "field": ["processDefect.defectQty", "defectQty", "qty"]}
    return p


def run(p, rows=None, begin=True):
    """(rows tra ve hoac ngoai le, ghi chu)."""
    Api.rows = [] if rows is None else rows
    if begin:
        data_notes.begin()
    try:
        out = asyncio.run(maa.ApiDataAdapter().execute(p))
    except BaseException as e:  # noqa: BLE001
        out = e
    return out, data_notes.snapshot()["notes"]


def reset():
    dw_reader._span_cache.clear()
    KHO.calls.clear()
    KHO.raise_exc = None
    Api.exc = None
    os.environ["DW_READ_ENABLED"] = "1"
    os.environ["DW_READ_DSN"] = "postgresql://gia@khong-noi:1/x"


def has_note(notes, name="DJVN"):
    return len(notes) == 1 and notes[0][0].startswith(name + ":") and notes[0][1].startswith(name + ":")


def has_new_note(notes, name="DJVN"):
    # B57c-V2 note (ii): states the rate cannot be calculated, never claims empty/0.
    return (len(notes) == 1 and notes[0][0].startswith(name + ":")
            and "kế hoạch không khai đo lỗi nên không tính được tỉ lệ lỗi" in notes[0][0]
            and "defect rate cannot be calculated" in notes[0][1]
            and "rỗng/0" not in notes[0][0] and "empty/0" not in notes[0][1]
            and "lỗi bằng 0" not in notes[0][0] and "defects are 0" not in notes[0][1])


def case_sql():
    s = dw_reader.SQL_PRODUCT_DEFECT_SPAN
    check("(a) trong ALL_SQL, cau cu van con", s in dw_reader.ALL_SQL and all(x in dw_reader.ALL_SQL for x in (
        dw_reader.SQL_CLOSED_PERIOD, dw_reader.SQL_STOCK_MONTH, dw_reader.SQL_SNAPSHOT, dw_reader.SQL_STOCK_PERIOD,
        dw_reader.SQL_DEFECT_RANGE)))
    rels = re.findall(r"\b(?:FROM|JOIN)\s+([A-Za-z_][\w.]*)", s, re.I)
    check("(a) chi quan he core.* %r" % rels, rels and all(r.startswith("core.") for r in rels))
    check("(a) tham so $1, khong noi chuoi", "$1" in s and "%" not in s and "{" not in s)
    check("(a) khong SELECT *", not re.search(r"select\s+\*", s, re.I))
    check("(a) cung dieu kien voi SQL_DEFECT_RANGE (product + MANUAL)",
          "level = 'product'" in s and "input_type = 'MANUAL'" in s)
    check("(a) chi doc", not re.search(r"\b(insert|update|delete|drop|alter|create|truncate)\b", s, re.I))


def case_numbers():
    reset()
    _, n = run(plan(), [])
    check("(b) DJVN rows rong -> 1 ghi chu", has_note(n))
    vi, en = n[0] if n else ("", "")
    # "rong/0" la chu co dinh cua cau (chu SP duyet), ngoai no khong duoc co so nao (so chi tu SQL)
    check("(b) cau chu vi co ten NM 2 lan, khong chen so",
          vi.count("DJVN") == 2 and not re.search(r"\d", vi.replace("rỗng/0", "")))
    check("(b) cau chu en co ten NM 2 lan, khong chen so",
          en.count("DJVN") == 2 and not re.search(r"\d", en.replace("empty/0", "")))
    check("(b) cau vi noi KHONG co nghia la khong co loi", "KHÔNG có nghĩa" in vi and "process defect" in vi)
    for label, rows in (("qty 0", [{"defectQty": 0}]), ("qty '0'", [{"defectQty": "0"}]),
                        ("qty ' 0.0 '", [{"defectQty": " 0.0 "}]), ("qty None", [{"defectQty": None}]),
                        ("long nhau 0", [{"processDefect": {"defectQty": 0}}]),
                        ("thieu truong qty", [{"lineCode": "L1"}]), ("-0.0", [{"defectQty": -0.0}]),
                        ("tron 0/'0'/None", [
                            {"defectQty": 0}, {"defectQty": "0"}, {"defectQty": None}])):
        reset()
        out, n = run(plan(), rows)
        check("(b) %s -> ghi chu, rows nguyen" % label, has_note(n) and out == rows)
    for label, rows in (("'abc'", [{"defectQty": "abc"}]), ("NaN", [{"defectQty": float("nan")}]),
                        ("'NaN'", [{"defectQty": "NaN"}]), ("Infinity", [{"defectQty": float("inf")}]),
                        ("'1e400'", [{"defectQty": "1e400"}]), ("'-Infinity'", [{"defectQty": "-Infinity"}]),
                        ("''", [{"defectQty": ""}]),
                        ("am", [{"defectQty": -1}]), ("'-0.5'", [{"defectQty": "-0.5"}]),
                        ("> 0", [{"defectQty": 3}]), ("0 + 2", [{"defectQty": 0}, {"defectQty": 2}]),
                        ("'1'", [{"defectQty": "1"}]), ("bool True", [{"defectQty": True}]),
                        ("list", [{"defectQty": [0]}]), ("dong khong phai dict", ["x"])):
        reset()
        out, n = run(plan(), rows)
        check("(b) qty %s -> khong ghi chu, rows nguyen" % label, n == [] and out == rows)
    reset()
    _, n = run(plan(measure=False), [{"defectQty": 0}])
    check("(b) plan khong co measure, qty 0 -> ghi chu (ii) khong khai do, khong phai ghi chu rong/0", has_new_note(n))
    reset()
    _, n = run(plan(measure=False), [{"defectQty": 5}])
    check("(b) plan khong co measure, qty 5 -> ghi chu (ii) vi khong khai cot nen khong doan duoc cot do", has_new_note(n))
    # Planner coi dong thieu qty la 1 khi assume_one_if_missing (template loi deu bat) -> cau tra loi khong ra 0
    p1 = plan()
    p1["measure"]["assume_one_if_missing"] = True
    reset()
    _, n = run(p1, [{"defectQty": None}])
    check("(b) assume_one_if_missing + qty None -> khong ghi chu (planner dem 1)", n == [])
    reset()
    _, n = run(p1, [{"defectQty": 0}, {"defectQty": "0"}])
    check("(b) assume_one_if_missing + qty 0 -> ghi chu", has_note(n))
    reset()
    _, n = run(p1, [])
    check("(b) assume_one_if_missing + rows rong -> ghi chu", has_note(n))
    p2 = plan()
    p2["measure"]["op"] = "count"
    reset()
    _, n = run(p2, [{"defectQty": 0}])
    check("(b) op count + 1 dong -> khong ghi chu (planner dem dong)", n == [])
    reset()
    _, n = run(p2, [])
    check("(b) op count + rows rong -> ghi chu", has_note(n))
    reset()
    _, n = run(plan(), {"x": 1})
    check("(b) rows khong phai list -> khong ghi chu", n == [])


def case_data():
    reset()
    _, n = run(plan(), [])
    check("(c) span (None, 0) -> ghi chu, doc kho bang ma goc DJVN1",
          has_note(n) and KHO.calls and KHO.calls[0] == (dw_reader.SQL_PRODUCT_DEFECT_SPAN, ("DJVN1",)))
    for fac in ("TMS", "FAC01_PROD"):
        reset()
        _, n = run(plan(fac), [])
        check("(c) %s co dong trong kho -> khong ghi chu" % fac, n == [] and KHO.calls[0][1] == ("FAC01",))
    reset()
    _, n = run(plan("DJVN1_PROD"), [])
    check("(c) DJVN1_PROD -> ghi chu ten DJVN", has_note(n))
    for fc in (" djvn ", "djvn", "DJVN "):
        reset()
        _, n = run(plan(fc), [])
        check("(c) routing %r (hoa/thuong, trang) -> ghi chu DJVN, kho doc DJVN1" % fc,
              has_note(n) and KHO.calls and KHO.calls[0][1] == ("DJVN1",))
    for fc in ("DJVN\x00", "DJVN;--", "x" * 5000):
        reset()
        _, n = run(plan(fc), [])
        check("(c) routing la %r -> khong ghi chu, 0 lan doc kho" % fc[:12], n == [] and KHO.calls == [])
    for ep in ("/part-defect/search", "/productionOrder/search", "/t-part-defect/search-v2", "", None):
        reset()
        _, n = run(plan(endpoint=ep), [])
        check("(c) endpoint %r -> khong ghi chu, 0 lan doc kho" % ep, n == [] and KHO.calls == [])
    for fc in (None, "", "   ", 5):
        reset()
        _, n = run(plan(factory=fc), [])
        check("(c) factoryCode %r -> khong ghi chu, 0 lan doc kho" % (fc,), n == [] and KHO.calls == [])
    for fc in ("DJVN1", "DJVN1_TEST", "FAC01"):
        reset()
        _, n = run(plan(factory=fc), [])
        check("(c) routing test/cloud %s -> khong ghi chu (kho la ban sao production)" % fc,
              n == [] and KHO.calls == [])
    # hai nha may: planner chay tung nha may trong CUNG mot cau hoi (cung contextvar)
    reset()
    data_notes.begin()
    run(plan("TMS"), [], begin=False)
    _, n = run(plan("DJVN"), [], begin=False)
    check("(c) hai nha may -> chi DJVN co ghi chu", has_note(n))
    # template ghep nhieu buoc (vd defect_rate: buoc loi + buoc loi theo ngay) -> mot ghi chu
    reset()
    data_notes.begin()
    run(plan(), [], begin=False)
    run(plan(), [{"defectQty": 0}], begin=False)
    _, n = run(plan(), [], begin=False)
    check("(c) 3 buoc process-defect -> 1 ghi chu, kho doc 1 lan (cache)", has_note(n) and len(KHO.calls) == 1)
    # moi template trong yaml co endpoint process-defect deu di qua moc
    doc = yaml.safe_load(open(os.path.join(os.path.dirname(__file__), "..", "app", "config", "templates.yaml"),
                              encoding="utf-8"))
    tpls = doc.get("templates") if isinstance(doc, dict) else doc
    tids = [t.get("id") for t in (tpls or []) if isinstance(t, dict)
            and "/process-defect/search" in str(t.get("endpoint") or "")]
    check("(c) yaml co >= 5 template process-defect (%d)" % len(tids), len(tids) >= 5)
    from app.planner.query_builder import QueryBuilder

    for tid in tids:
        reset()
        p = QueryBuilder().build({"entity": "defect", "action": "statistic", "group_by": ["line"], "metrics": None,
                                  "filters": {"factoryCode": "DJVN", "from": "2026-09-01", "to": "2026-09-30"},
                                  "template_id": tid})
        _, n = run(p, [])
        check("(c) template %s -> ghi chu" % tid, has_note(n))
    # kho co tu 1 dong DJVN -> tu tat, khong sua ma
    reset()
    SPAN["DJVN1"] = (date(2026, 10, 3), 1)
    try:
        _, n = run(plan(), [])
        check("(c) DJVN co 1 dong product -> tu tat", n == [])
    finally:
        SPAN["DJVN1"] = (None, 0)


def case_infra():
    reset()
    os.environ["DW_READ_ENABLED"] = "0"
    out, n = run(plan(), [])
    check("(d) kho tat -> khong ghi chu, khong doc kho, rows nguyen", n == [] and KHO.calls == [] and out == [])
    for label, exc in (("DwUnavailable", dw_reader.DwUnavailable("x")), ("TimeoutError", asyncio.TimeoutError()),
                       ("ValueError", ValueError("la"))):
        reset()
        KHO.raise_exc = exc
        out, n = run(plan(), [{"defectQty": 0}])
        check("(d) kho %s -> khong ghi chu, khong nem, rows nguyen" % label,
              n == [] and out == [{"defectQty": 0}])
    reset()
    os.environ["DW_READ_DSN"] = ""  # _run that -> DwUnavailable("DW_READ_DSN rong")
    dw_reader._run = REAL["_run"]
    try:
        out, n = run(plan(), [])
        check("(d) _run that, DSN rong -> khong ghi chu, khong nem", n == [] and out == [])
    finally:
        dw_reader._run = KHO.run
    for label, exc in (("MesAuthError", MesAuthError("het han")), ("RuntimeError", RuntimeError("mes_missing"))):
        reset()
        Api.exc = exc
        out, n = run(plan(), [])
        check("(d) %s di qua nguyen ven, khong doc kho" % label, out is exc and KHO.calls == [] and n == [])
    reset()
    data_notes._state.set(None)
    out, _ = run(plan(), [], begin=False)
    check("(d) ngoai data_notes.begin() -> khong vo", out == [])
    # cache 1 gio: het han thi doc lai
    reset()
    run(plan(), [])
    run(plan(), [])
    check("(d) cache: 2 cau -> 1 lan doc kho", len(KHO.calls) == 1)
    k = "DJVN1"
    t, v = dw_reader._span_cache[k]
    dw_reader._span_cache[k] = (t - dw_reader.SPAN_CACHE_S - 1, v)
    run(plan(), [])
    check("(d) cache qua 1 gio -> doc lai", len(KHO.calls) == 2)
    # loi kho khong bi cache
    reset()
    KHO.raise_exc = dw_reader.DwUnavailable("x")
    run(plan(), [])
    KHO.raise_exc = None
    _, n = run(plan(), [])
    check("(d) loi kho khong cache, lan sau doc lai -> ghi chu", has_note(n) and len(KHO.calls) == 2)
    # count khong doc duoc -> DwUnavailable -> khong ghi chu
    reset()
    SPAN["DJVN1"] = (None, "abc")
    try:
        _, n = run(plan(), [])
        check("(d) count 'abc' -> khong ghi chu", n == [])
    finally:
        SPAN["DJVN1"] = (None, 0)


def case_dispatch():
    """4 nhanh dispatch khong di qua _execute_api / moc."""
    called = []

    async def boom(self, p):
        called.append(p.get("adapter"))
        return []

    maa.ApiDataAdapter._execute_api = boom
    try:
        import app.adapters.oee_service as o

        real = o.get_oee_service

        class F:
            async def execute(self, p):
                return ["oee"]

        o.get_oee_service = lambda: F()
        try:
            reset()
            data_notes.begin()
            out = asyncio.run(maa.ApiDataAdapter().execute(dict(plan(), adapter="oee")))
            check("(d) adapter oee -> dispatch, khong goi _execute_api, khong ghi chu",
                  out == ["oee"] and called == [] and data_notes.snapshot()["notes"] == [])
        finally:
            o.get_oee_service = real
    finally:
        maa.ApiDataAdapter._execute_api = fake_execute_api


def case_mutation():
    """Bo dieu kien count = 0 -> TMS (co 1234 dong) cung bi ghi chu: test (c) phai bat duoc."""
    src = textwrap.dedent(inspect.getsource(maa.ApiDataAdapter._undeclared_defect_note))
    needle = 'span.get("count") != 0'
    check("(e) tim thay dieu kien count trong ma", needle in src)
    ns = {}
    exec(compile(src.replace(needle, "False"), "<dot_bien>", "exec"), vars(maa), ns)
    real = maa.ApiDataAdapter._undeclared_defect_note
    maa.ApiDataAdapter._undeclared_defect_note = ns["_undeclared_defect_note"]
    try:
        reset()
        _, n = run(plan("TMS"), [])
        check("(e) dot bien bo count = 0 -> TMS co ghi chu (test (c) se HONG)", len(n) == 1)
    finally:
        maa.ApiDataAdapter._undeclared_defect_note = real
    reset()
    _, n = run(plan("TMS"), [])
    check("(e) ma that -> TMS khong ghi chu", n == [])


def main():
    dw_reader._run = KHO.run
    maa.ApiDataAdapter._execute_api = fake_execute_api
    try:
        case_sql()
        case_numbers()
        case_data()
        case_infra()
        case_dispatch()
        case_mutation()
    finally:
        dw_reader._run = REAL["_run"]
        maa.ApiDataAdapter._execute_api = REAL["_execute_api"]
        dw_reader._span_cache.clear()
        for k, v in SAVED.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    print("%d/%d ca dung" % (total - fails, total))
    print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
