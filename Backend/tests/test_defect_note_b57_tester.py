# -*- coding: utf-8 -*-
"""B57 — ca pha doc lap cua tester (ghi chu "chua khai bao loi thanh pham").

Gia dw_reader._run (kho) va ApiDataAdapter._execute_api (MES): 0 luot MES / Groq / sun_dw.
Rieng ca (f) goi _run THAT voi DSN tro vao cong dong 127.0.0.1:1 (khong co may chu) -> DwUnavailable nhanh.
  (a) dispatch: wh / supply / views / oee khong qua _execute_api, khong doc kho, khong ghi chu
  (b) nhieu buoc / asyncio.gather / TMS + DJVN cung cau -> dung MOT ghi chu, ten DJVN
  (c) factoryCode thieu / None / list / so / filters la list / chi o params -> khong ghi chu, 0 lan doc kho
  (d) qty la: NaN, "nan", "abc", am, None, Decimal NaN/sNaN, dict, "1,000", " 0 ", bool, dong khong phai dict
  (e) kho: count "abc" -> khong ghi chu va KHONG cache; count "0"/Decimal(0) -> ghi chu; CancelledError di qua
  (f) _run that, DSN khong noi duoc, timeout 1 s -> khong ghi chu, khong nem, < 5 s
  (g) cau chu: co vi + en, khong chen so nao ngoai "0" co dinh; warnings() vi/en lay dung ban
  (h) endpoint: serial-process-defect / part-defect / None / so -> khong; routing DJVN1_PROD -> "DJVN"
Chay:  python tests/test_defect_note_b57_tester.py   (tu thu muc Backend).
"""
import asyncio
import io
import os
import re
import sys
import time
from datetime import date
from decimal import Decimal

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, dw_reader  # noqa: E402
from app.adapters import mes_api_adapter as maa  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


ENV_KEYS = ("DW_READ_ENABLED", "DW_READ_DSN", "DW_READ_TIMEOUT_S")
SAVED = {k: os.environ.get(k) for k in ENV_KEYS}
REAL = {"_run": dw_reader._run, "_execute_api": maa.ApiDataAdapter._execute_api}
DEFECT = "/process-defect/search-v2"
SPAN = {"FAC01": (date(2023, 3, 21), 3585), "DJVN1": (None, 0)}
MEAS = {"var": "defect_count", "op": "sum", "field": ["processDefect.defectQty", "defectQty"]}


class Kho:
    def __init__(self):
        self.calls = []
        self.n_override = None
        self.exc = None

    async def run(self, *queries):
        out = []
        for sql, args in queries:
            self.calls.append((sql, args))
            if self.exc is not None:
                raise self.exc
            if sql not in dw_reader.ALL_SQL:
                raise dw_reader.DwUnavailable("ngoai ALL_SQL")
            first, n = SPAN.get(args[0], (None, 0))
            if self.n_override is not None:
                n = self.n_override
            out.append([{"first_date": first, "n": n}])
        return out


KHO = Kho()


class Api:
    rows = []
    calls = []


async def fake_execute_api(self, p):
    Api.calls.append(p)
    fc = (p.get("filters") or {}).get("factoryCode") if isinstance(p.get("filters"), dict) else None
    if isinstance(Api.rows, dict):
        return Api.rows.get(fc, [])
    return Api.rows


def plan(factory="DJVN", endpoint=DEFECT, measure=MEAS, filters=None):
    f = {"from": "2025-12-31", "to": "2026-01-01"}
    if factory is not None:
        f["factoryCode"] = factory
    p = {"entity": "defect", "action": "statistic", "endpoint": endpoint, "method": "GET",
         "filters": f if filters is None else filters, "template_id": "quality.process_defect.raw"}
    if measure is not None:
        p["measure"] = dict(measure)
    return p


def reset():
    dw_reader._span_cache.clear()
    KHO.calls.clear()
    KHO.n_override = None
    KHO.exc = None
    Api.rows = []
    Api.calls.clear()
    os.environ["DW_READ_ENABLED"] = "1"
    os.environ["DW_READ_DSN"] = "postgresql://gia@khong-noi:1/x"


def run(p, rows=None):
    Api.rows = [] if rows is None else rows
    data_notes.begin()
    try:
        out = asyncio.run(maa.ApiDataAdapter().execute(p))
    except BaseException as e:  # noqa: BLE001
        out = e
    return out, data_notes.snapshot()["notes"]


def djvn_note(notes):
    return len(notes) == 1 and notes[0][0].startswith("DJVN:") and notes[0][1].startswith("DJVN:")


def case_dispatch():
    import app.adapters.oee_service as o
    import app.adapters.supply_service as s
    import app.adapters.views_service as v
    import app.adapters.wh_service as w

    class F:
        def __init__(self, tag):
            self.tag = tag

        async def execute(self, p):
            return [self.tag]

    saved = [(o, "get_oee_service"), (w, "get_wh_service"), (s, "get_supply_service"), (v, "get_views_service")]
    real = {(m, n): getattr(m, n) for m, n in saved}
    try:
        for (m, n), tag in zip(saved, ("oee", "wh", "supply", "views")):
            setattr(m, n, (lambda t: (lambda: F(t)))(tag))
        for tag in ("oee", "wh", "supply", "views", "WH", "Views"):
            reset()
            out, notes = run(dict(plan(), adapter=tag), [])
            check("(a) adapter %r -> dispatch, khong _execute_api, khong ghi chu" % tag,
                  out == [tag.lower()] and Api.calls == [] and notes == [])
            check("(a) adapter %r -> 0 lan doc kho" % tag, KHO.calls == [])
    finally:
        for (m, n), fn in real.items():
            setattr(m, n, fn)


def case_multi():
    reset()
    data_notes.begin()

    async def nhieu_buoc():
        a = maa.ApiDataAdapter()
        await a.execute(plan())
        await a.execute(plan())
        await a.execute(dict(plan(), template_id="quality.defect_rate.line"))

    asyncio.run(nhieu_buoc())
    n = data_notes.snapshot()["notes"]
    check("(b) 3 buoc tuan tu cung DJVN -> 1 ghi chu", djvn_note(n))
    check("(b) cache: 3 buoc -> 1 lan doc kho", len(KHO.calls) == 1)

    reset()
    data_notes.begin()

    async def song_song():
        a = maa.ApiDataAdapter()
        await asyncio.gather(a.execute(plan()), a.execute(plan()), a.execute(plan("TMS")))

    Api.rows = {"DJVN": [], "TMS": [{"defectQty": 7}]}
    asyncio.run(song_song())
    n = data_notes.snapshot()["notes"]
    check("(b) gather DJVN x2 + TMS -> ghi chu ve toi request, dung 1, ten DJVN", djvn_note(n))
    check("(b) TMS co loi -> khong doc kho cho TMS", all(c[1] == ("DJVN1",) for c in KHO.calls))

    # Ca hai nha may deu rong: TMS kho co 3585 dong -> chi DJVN
    reset()
    data_notes.begin()

    async def hai_nm():
        a = maa.ApiDataAdapter()
        await a.execute(plan("TMS"))
        await a.execute(plan("DJVN"))

    Api.rows = {"DJVN": [], "TMS": []}
    asyncio.run(hai_nm())
    n = data_notes.snapshot()["notes"]
    check("(b) TMS + DJVN cung rong -> 1 ghi chu DJVN, khong TMS", djvn_note(n) and "TMS" not in n[0][0])


def case_factory():
    for name, p in [
        ("thieu factoryCode", plan(None)),
        ("factoryCode None", plan(filters={"factoryCode": None})),
        ("factoryCode ''", plan("")),
        ("factoryCode '   '", plan("   ")),
        ("factoryCode \\u200b", plan("\u200b")),
        ("factoryCode list", plan(["DJVN", "TMS"])),
        ("factoryCode so 1", plan(1)),
        ("filters la list", plan(filters=[{"factoryCode": "DJVN"}])),
        ("filters la chuoi", plan(filters="DJVN")),
        ("filters None", plan(filters=None) if False else dict(plan(), filters=None)),
        ("factoryCode chi o params", dict(plan(None), params={"factoryCode": "DJVN"})),
        ("factoryCode chi o top-level", dict(plan(None), factoryCode="DJVN")),
        ("nha may la XYZ", plan("XYZ")),
        ("DJVN1 (test/cloud)", plan("DJVN1")),
        ("DJVN1_TEST", plan("DJVN1_TEST")),
        ("routing Han 'DJVN\uacf5\uc7a5'", plan("DJVN\uacf5\uc7a5")),
    ]:
        reset()
        out, n = run(p, [])
        check("(c) %s -> khong ghi chu, khong nem" % name, n == [] and isinstance(out, list))
        check("(c) %s -> 0 lan doc kho" % name, KHO.calls == [])
    for r in ("DJVN1_PROD", " djvn ", "Djvn\t", "\xa0DJVN\xa0"):
        reset()
        out, n = run(plan(r), [])
        check("(c) routing %r -> ghi chu ten 'DJVN'" % r, djvn_note(n) and KHO.calls[0][1] == ("DJVN1",))
    for r in ("TMS", "FAC01_PROD", "tms"):
        reset()
        _, n = run(plan(r), [])
        check("(c) %r (kho 3585 dong) -> khong ghi chu" % r, n == [] and KHO.calls[0][1] == ("FAC01",))


def case_qty():
    nan = float("nan")
    for label, v, want in [
        ("NaN float", nan, False), ("'nan'", "nan", False), ("'NaN'", "NaN", False), ("'inf'", "inf", False),
        ("-inf", float("-inf"), False), ("'1e400'", "1e400", False), ("1e-320 (sat 0, khac 0)", 1e-320, False),
        ("'abc'", "abc", False), ("''", "", False), ("'   '", "   ", False), ("am -1", -1, False),
        ("'-3'", "-3", False), ("'1,000'", "1,000", False), ("'0,0'", "0,0", True),  # MUSE-C33N: '0,0' = 0 theo chi_so.so (S2 24/10)
        ("dict", {"a": 0}, False),
        ("list [0]", [0], False), ("True", True, False), ("False", False, False),
        ("Decimal NaN", Decimal("NaN"), False), ("Decimal sNaN", Decimal("sNaN"), False),
        ("Decimal 0", Decimal("0"), True), ("' 0 '", " 0 ", True), ("'\\xa00\\xa0'", "\xa00\xa0", True),
        ("-0.0", -0.0, True), ("'0e5'", "0e5", True), ("0", 0, True), ("'0.000'", "0.000", True),
    ]:
        reset()
        out, n = run(plan(), [{"processDefect": {"defectQty": v}}])
        check("(d) qty %s -> %s" % (label, "ghi chu" if want else "khong"), djvn_note(n) if want else n == [])
        check("(d) qty %s -> rows tra nguyen" % label, isinstance(out, list) and len(out) == 1)
    # None: khong assume_one -> coi la 0 (ghi chu); co assume_one -> planner dem 1 -> khong
    reset()
    _, n = run(plan(), [{"processDefect": {"defectQty": None}}])
    check("(d) qty None, khong assume_one -> ghi chu", djvn_note(n))
    reset()
    _, n = run(plan(measure=dict(MEAS, assume_one_if_missing=True)), [{"processDefect": {}}])
    check("(d) qty thieu + assume_one_if_missing -> khong (planner dem 1)", n == [])
    reset()
    _, n = run(plan(measure=dict(MEAS, assume_one_if_missing=True)), [{"defectQty": 0}, {"defectQty": 0}])
    check("(d) assume_one + moi qty = 0 -> ghi chu", djvn_note(n))
    reset()
    _, n = run(plan(measure=dict(MEAS, op="COUNT")), [{"defectQty": 0}])
    check("(d) op 'COUNT' (hoa) + co dong -> khong", n == [])
    reset()
    _, n = run(plan(measure=dict(MEAS, op="count")), [])
    check("(d) op count + rong -> ghi chu", djvn_note(n))
    reset()
    _, n = run(plan(measure=dict(MEAS, field="defectQty")), [{"defectQty": "0"}])
    check("(d) field la chuoi -> ghi chu", djvn_note(n))
    reset()
    _, n = run(plan(), [{"defectQty": 0}, "rac"])
    check("(d) mot dong khong phai dict -> khong", n == [])
    reset()
    _, n = run(plan(), [{"defectQty": 0}, {"defectQty": 0}, {"defectQty": 2}])
    check("(d) 0, 0, 2 -> khong", n == [])
    reset()
    _, n = run(plan(), [{"defectQty": 0}, {"defectQty": nan}])
    check("(d) 0 + NaN -> khong", n == [])
    reset()
    _, n = run(plan(), [{"defectQty": 3}, {"defectQty": -3}])
    check("(d) 3 + -3 (tong 0 nhung co am) -> khong", n == [])
    for weird in (None, "", 0):
        reset()
        out, n = run(plan(), weird if weird is not None else [])
        if weird is None:
            continue
        Api.rows = weird
        data_notes.begin()
        try:
            out = asyncio.run(maa.ApiDataAdapter().execute(plan()))
        except BaseException as e:  # noqa: BLE001
            out = e
        n = data_notes.snapshot()["notes"]
        check("(d) _execute_api tra %r -> khong nem, khong ghi chu" % (weird,),
              n == [] and not isinstance(out, BaseException))


def case_kho():
    reset()
    KHO.n_override = "abc"
    _, n = run(plan(), [])
    check("(e) count 'abc' -> khong ghi chu", n == [])
    check("(e) count 'abc' -> khong cache", "DJVN1" not in dw_reader._span_cache)
    KHO.n_override = None
    _, n = run(plan(), [])
    check("(e) lan sau kho dung -> ghi chu", djvn_note(n))
    for v in ("0", Decimal(0)):
        reset()
        KHO.n_override = v
        _, n = run(plan(), [])
        check("(e) count %r -> ghi chu" % (v,), djvn_note(n))
    for v in (1, "1", Decimal(5)):
        reset()
        KHO.n_override = v
        _, n = run(plan(), [])
        check("(e) count %r -> khong (tu tat)" % (v,), n == [])
    for exc in (dw_reader.DwUnavailable("x"), asyncio.TimeoutError(), TimeoutError(), OSError("x"),
                KeyError("n"), RuntimeError("x")):
        reset()
        KHO.exc = exc
        out, n = run(plan(), [])
        check("(e) kho nem %s -> khong ghi chu, rows nguyen" % type(exc).__name__, n == [] and out == [])
        check("(e) kho nem %s -> khong cache" % type(exc).__name__, dw_reader._span_cache == {})
    reset()
    KHO.exc = asyncio.CancelledError()
    out, n = run(plan(), [])
    check("(e) CancelledError khong bi nuot (huy phai di qua)", isinstance(out, asyncio.CancelledError))
    for val in ("0", "false", "", "off", "no"):
        reset()
        os.environ["DW_READ_ENABLED"] = val
        out, n = run(plan(), [])
        check("(e) DW_READ_ENABLED=%r -> khong ghi chu, 0 doc kho" % val, n == [] and KHO.calls == [] and out == [])
    # cache het han
    reset()
    run(plan(), [])
    k, (t, v) = next(iter(dw_reader._span_cache.items()))
    dw_reader._span_cache[k] = (t - dw_reader.SPAN_CACHE_S - 1, v)
    run(plan(), [])
    check("(e) cache qua 1 gio -> doc lai kho", len(KHO.calls) == 2)


def case_real_run():
    reset()
    os.environ["DW_READ_DSN"] = "postgresql://khong_co@127.0.0.1:1/khong_co"
    os.environ["DW_READ_TIMEOUT_S"] = "1"
    dw_reader._run = REAL["_run"]
    try:
        t0 = time.monotonic()
        out, n = run(plan(), [])
        dt = time.monotonic() - t0
        check("(f) _run that, cong dong -> khong ghi chu, khong nem", n == [] and out == [])
        check("(f) _run that -> xong < 5 s (%.1f s)" % dt, dt < 5)
        check("(f) khong cache loi", dw_reader._span_cache == {})
        os.environ["DW_READ_DSN"] = ""
        out, n = run(plan(), [])
        check("(f) DSN rong -> khong ghi chu", n == [] and out == [])
    finally:
        dw_reader._run = KHO.run


def case_text():
    reset()
    _, n = run(plan(), [])
    vi, en = n[0]
    check("(g) vi co dau tieng Viet", "chưa khai báo" in vi and "KHÔNG" in vi)
    check("(g) en la tieng Anh, ASCII", en.isascii() and "not declared" in en)
    check("(g) vi khong chua so nao ngoai '0' co dinh", re.findall(r"\d+", vi) == ["0"])
    check("(g) en khong chua so nao ngoai '0' co dinh", re.findall(r"\d+", en) == ["0"])
    check("(g) khong lo ma DJVN1 / ngay", "DJVN1" not in vi + en and "2026" not in vi + en)
    w_vi = data_notes.warnings(True, False)
    w_en = data_notes.warnings(False, False)
    check("(g) warnings(vi) co ban vi", any(vi in x for x in w_vi) and not any(en in x for x in w_vi))
    check("(g) warnings(en) co ban en", any(en in x for x in w_en) and not any(vi in x for x in w_en))
    # Ngoai data_notes.begin() (vd goi tu job) khong vo
    reset()
    data_notes._state.set(None)
    Api.rows = []
    out = asyncio.run(maa.ApiDataAdapter().execute(plan()))
    check("(g) khong begin() -> khong nem", out == [])


def case_endpoint():
    for ep, want in [
        ("/serial-process-defect/search", False), ("/part-defect/search", False), (None, False), (123, False),
        ("", False), ("/process-defect/search-v2?factoryPks=1", True), ("/api/v1/process-defect/search", True),
        ("/processDefect/search", True), ("/process-defect/detail", False),
    ]:
        reset()
        out, n = run(plan(endpoint=ep), [])
        check("(h) endpoint %r -> %s" % (ep, "ghi chu" if want else "khong"),
              (djvn_note(n) if want else (n == [] and KHO.calls == [])) and isinstance(out, list))


def main():
    dw_reader._run = KHO.run
    maa.ApiDataAdapter._execute_api = fake_execute_api
    try:
        case_dispatch()
        case_multi()
        case_factory()
        case_qty()
        case_kho()
        case_real_run()
        case_text()
        case_endpoint()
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
