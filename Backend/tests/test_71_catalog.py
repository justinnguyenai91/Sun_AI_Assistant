# -*- coding: utf-8 -*-
"""Work 7.1 slice A: tests for app.mes_screens.catalog.

Expectations come from the task text and from hand-written sample rows
below, never from the product code: counts and summary figures are
recomputed here with the csv module straight from the fixture bytes, and
the parameter-kind expectations restate the six kinds named in the task
(ma/chuoi/ngay/so/co_khong/danh_sach -> code/string/date/number/flag/list).

The real-catalog section at the end runs only when the packaged CSV
(Backend/app/mes_screens/screen_api_catalog.csv) exists; it recounts that
file independently, byte-compares it with docs/danh-muc-man-hinh-api.csv
when the docs file is present, and checks the PP02010401 / DJVN1 giNo
 example from the task text. When the packaged CSV is absent the section
prints an NGOAI line instead of counting cases.

Run: cd Backend && python tests/test_71_catalog.py
"""
import contextlib
import csv
import io
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)

from app.mes_screens import catalog as cat  # noqa: E402

fails = 0
total = 0


def check(name, cond, detail=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, detail)


def expect_value_error(name, fn, needle=None):
    try:
        fn()
    except ValueError as exc:
        check(name, needle is None or needle in str(exc),
              "message %r should contain %r" % (str(exc), needle))
    except Exception as exc:  # noqa: BLE001 - report the wrong type as a failure
        check(name, False, "wrong exception %r" % (exc,))
    else:
        check(name, False, "no ValueError raised")


HEADER = ["nha_may", "ma_man_hinh", "ten_menu_en", "trong_menu", "method",
          "api", "tham_so", "so_luot", "so_nguoi", "ngoai_tu_dien"]

# Hand-written sample catalog. giNo mirrors the task-text example shape:
# one name seen with two kinds, the higher-call kind first.
FIXTURE_ROWS = [
    ["FAC01", "AA01010101", "Stock Search", "Y", "GET",
     "/api/rest/v1/stock/search",
     "giNo=ma:263:9;giNo=chuoi:45:2;from=ngay:300:10;note=chuoi:12:3",
     "308", "11", "N"],
    ["FAC01", "AA01010101", "Stock Search", "Y", "POST",
     "/api/rest/v1/stock/save", "", "5", "1", "N"],
    ["DJVN1", "BB02020202", "", "N", "GET",
     "/api/rest/v1/{x}/search",
     "item=ma:40:4;when=ngay_gio:7:1;raw=blob:3:1", "50", "4", "Y"],
    ["DJVN1", "BB02020202", "", "N", "GET",
     "/api/rest/v1/{x}/{x}", "", "9", "2", "Y"],
    ["DJVN1", "CC03030303", "Report", "Y", "GET",
     "/api/rest/v1/report/list",
     "day=ngay:95:5;flag=co_khong:100:5;ids=danh_sach:98:5;opt=so:4:1",
     "100", "5", "N"],
]


def write_csv(path, rows, header=HEADER, bom=False):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(header)
    writer.writerows(rows)
    data = buf.getvalue().encode("utf-8")
    if bom:
        data = b"\xef\xbb\xbf" + data
    with open(path, "wb") as fh:
        fh.write(data)
    return path


def write_text(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


def independent_counts(path):
    """Recount a catalog CSV from its raw rows, restating the task rules."""
    screens = set()
    summary = {}
    apis = 0
    with open(path, "r", encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            key = (row["nha_may"], row["ma_man_hinh"])
            entry = summary.setdefault(row["nha_may"], {
                "screens": 0, "apis": 0, "callable": 0, "masked": 0, "not_get": 0})
            if key not in screens:
                screens.add(key)
                entry["screens"] += 1
            apis += 1
            entry["apis"] += 1
            masked = "{x}" in row["api"]
            not_get = row["method"] != "GET"
            if masked:
                entry["masked"] += 1
            if not_get:
                entry["not_get"] += 1
            if not masked and not not_get:
                entry["callable"] += 1
    return len(screens), apis, summary


with tempfile.TemporaryDirectory(prefix="t71_") as tmp:
    fixture = write_csv(os.path.join(tmp, "fixture.csv"), FIXTURE_ROWS, bom=True)
    empty_yaml = write_text(os.path.join(tmp, "empty.yaml"), "[]\n")
    loaded = cat.load_catalog(fixture, empty_yaml)

    n_screens, n_apis, want_summary = independent_counts(fixture)
    check("screen count matches independent recount", len(loaded) == n_screens,
          "%d vs %d" % (len(loaded), n_screens))
    check("api count matches independent recount",
          sum(len(s.apis) for s in loaded.screens.values()) == n_apis)
    check("summary matches independent recount", loaded.summary() == want_summary,
          "%r vs %r" % (loaded.summary(), want_summary))
    check("REQUIRED_SHARE is 0.95", cat.REQUIRED_SHARE == 0.95)

    stock = loaded[("FAC01", "AA01010101")]
    check("lookup by (factory, screen_code) tuple", stock.screen_code == "AA01010101")
    check("get() returns the same screen", loaded.get("FAC01", "AA01010101") is stock)
    check("get() of unknown screen returns None", loaded.get("FAC01", "ZZ99999999") is None)
    check("screen menu fields", stock.menu_en == "Stock Search"
          and stock.in_menu is True and stock.outside_dictionary is False)
    check("screen groups its two api rows", len(stock.apis) == 2)

    search = stock.apis[0]
    check("clean GET api is callable", search.callable is True and search.blocked_reason is None)
    check("api counts are integers", search.calls == 308 and search.users == 11)
    check("api has no masked segments", search.masked_segments == 0)
    params = {p.name: p for p in search.params}
    check("param names parsed", sorted(params) == ["from", "giNo", "note"])
    check("giNo keeps both kinds in calls-descending order",
          [tuple(k) for k in params["giNo"].kinds]
          == [("code", 263, 9), ("string", 45, 2)],
          "%r" % (params["giNo"].kinds,))
    check("kind mapping for date", [tuple(k) for k in params["from"].kinds] == [("date", 300, 10)])
    check("known kinds are not flagged unknown",
          params["giNo"].unknown_kind is False and params["from"].unknown_kind is False)
    check("required_candidate: param on every call qualifies",
          params["giNo"].required_candidate is True)
    check("required_candidate: near-total param qualifies",
          params["from"].required_candidate is True)
    check("required_candidate: rare param does not qualify",
          params["note"].required_candidate is False)

    save = stock.apis[1]
    check("non-GET api is blocked as not_get",
          save.blocked_reason == "not_get" and save.callable is False)
    check("api without params parses to an empty list", save.params == [])

    masked_screen = loaded[("DJVN1", "BB02020202")]
    check("outside-menu screen fields", masked_screen.in_menu is False
          and masked_screen.outside_dictionary is True and masked_screen.menu_en == "")
    one_masked, two_masked = masked_screen.apis
    check("one masked segment counted", one_masked.masked_segments == 1)
    check("two masked segments counted", two_masked.masked_segments == 2)
    check("masked GET api is blocked as masked_path",
          one_masked.blocked_reason == "masked_path" and one_masked.callable is False)
    mparams = {p.name: p for p in one_masked.params}
    check("unknown kinds keep their raw word and set the flag",
          [tuple(k) for k in mparams["when"].kinds] == [("ngay_gio", 7, 1)]
          and mparams["when"].unknown_kind is True
          and [tuple(k) for k in mparams["raw"].kinds] == [("blob", 3, 1)]
          and mparams["raw"].unknown_kind is True)
    check("known kind beside unknown ones stays unflagged",
          mparams["item"].unknown_kind is False)

    report = loaded[("DJVN1", "CC03030303")].apis[0]
    rparams = {p.name: p for p in report.params}
    check("kind mapping for flag, list and number",
          [tuple(k) for k in rparams["flag"].kinds] == [("flag", 100, 5)]
          and [tuple(k) for k in rparams["ids"].kinds] == [("list", 98, 5)]
          and [tuple(k) for k in rparams["opt"].kinds] == [("number", 4, 1)])
    check("required_candidate boundary: exactly 95 percent qualifies",
          rparams["day"].required_candidate is True)
    check("required_candidate: 98 percent qualifies, 4 percent does not",
          rparams["ids"].required_candidate is True
          and rparams["opt"].required_candidate is False)

    def load_with_override(text):
        path = write_text(os.path.join(tmp, "override.yaml"), text)
        return cat.load_catalog(fixture, path)

    fixed = load_with_override(
        "- factory: DJVN1\n  screen_code: BB02020202\n"
        "  masked: \"/api/rest/v1/{x}/search\"\n"
        "  path: \"/api/rest/v1/equipment/search\"\n")
    fixed_api = fixed[("DJVN1", "BB02020202")].apis[0]
    check("valid override replaces the path and makes the api callable",
          fixed_api.path_template == "/api/rest/v1/equipment/search"
          and fixed_api.masked_segments == 0
          and fixed_api.callable is True and fixed_api.blocked_reason is None)
    check("valid override leaves other masked apis untouched",
          fixed[("DJVN1", "BB02020202")].apis[1].blocked_reason == "masked_path")
    check("summary after override matches hand-computed counts",
          fixed.summary()["DJVN1"]
          == {"screens": 2, "apis": 3, "callable": 2, "masked": 1, "not_get": 0},
          "%r" % (fixed.summary(),))

    expect_value_error(
        "override with a different static segment raises",
        lambda: load_with_override(
            "- factory: DJVN1\n  screen_code: BB02020202\n"
            "  masked: \"/api/rest/v1/{x}/search\"\n"
            "  path: \"/api/rest/v1/equipment/list\"\n"),
        "line=1")
    expect_value_error(
        "override with a different segment count raises",
        lambda: load_with_override(
            "- factory: DJVN1\n  screen_code: BB02020202\n"
            "  masked: \"/api/rest/v1/{x}/search\"\n"
            "  path: \"/api/rest/v1/a/b/search\"\n"),
        "line=1")
    expect_value_error(
        "override whose path still contains {x} raises",
        lambda: load_with_override(
            "- factory: DJVN1\n  screen_code: BB02020202\n"
            "  masked: \"/api/rest/v1/{x}/search\"\n"
            "  path: \"/api/rest/v1/{x}/search\"\n"),
        "line=1")
    expect_value_error(
        "override for an unknown screen raises",
        lambda: load_with_override(
            "- factory: FAC01\n  screen_code: ZZ99999999\n"
            "  masked: \"/api/rest/v1/{x}/search\"\n"
            "  path: \"/api/rest/v1/equipment/search\"\n"),
        "line=1")
    expect_value_error(
        "override missing a field raises",
        lambda: load_with_override(
            "- factory: DJVN1\n  screen_code: BB02020202\n"
            "  masked: \"/api/rest/v1/{x}/search\"\n"),
        "line=1")
    expect_value_error(
        "override with a duplicated key raises instead of keeping the last value",
        lambda: load_with_override(
            "- factory: DJVN1\n  screen_code: BB02020202\n"
            "  masked: \"/api/rest/v1/{x}/search\"\n"
            "  path: \"/api/rest/v1/equipment/search\"\n"
            "  path: \"/api/rest/v1/other/search\"\n"),
        "invalid_yaml")
    expect_value_error(
        "override file with broken YAML syntax raises",
        lambda: load_with_override("- factory: [DJVN1\n"),
        "invalid_yaml")

    repo_overrides = os.path.join(BACKEND, "app", "config", "screen_api_paths.yaml")
    check("default overrides path points at the repo schema file",
          cat.DEFAULT_OVERRIDES_PATH == repo_overrides and os.path.exists(repo_overrides))
    via_defaults = cat.load_catalog(fixture)
    check("loading with the default (empty) overrides file works",
          via_defaults.summary() == want_summary)

    bad_int = write_csv(os.path.join(tmp, "bad_int.csv"),
                        [FIXTURE_ROWS[0],
                         ["FAC01", "DD04040404", "X", "Y", "GET", "/a", "", "abc", "1", "N"]])
    expect_value_error("non-integer so_luot raises with its line number",
                       lambda: cat.load_catalog(bad_int, empty_yaml), "line=3")
    short = write_csv(os.path.join(tmp, "short.csv"),
                      [["FAC01", "DD04040404", "X", "Y", "GET", "/a", "", "1", "1"]])
    expect_value_error("row with a missing field raises with its line number",
                       lambda: cat.load_catalog(short, empty_yaml), "line=2")
    no_api_header = [h for h in HEADER if h != "api"]
    bad_header = write_csv(os.path.join(tmp, "bad_header.csv"),
                           [["FAC01", "DD04040404", "X", "Y", "GET", "", "1", "1", "N"]],
                           header=no_api_header)
    expect_value_error("header missing a column raises with line 1",
                       lambda: cat.load_catalog(bad_header, empty_yaml), "line=1")
    bad_param = write_csv(os.path.join(tmp, "bad_param.csv"),
                          [["FAC01", "DD04040404", "X", "Y", "GET", "/a",
                            "giNo-ma:263:9", "1", "1", "N"]])
    expect_value_error("tham_so item without '=' raises with its line number",
                       lambda: cat.load_catalog(bad_param, empty_yaml), "line=2")
    bad_param2 = write_csv(os.path.join(tmp, "bad_param2.csv"),
                           [["FAC01", "DD04040404", "X", "Y", "GET", "/a",
                             "x=ma:1", "1", "1", "N"]])
    expect_value_error("tham_so item with a missing count raises with its line number",
                       lambda: cat.load_catalog(bad_param2, empty_yaml), "line=2")
    bad_yn = write_csv(os.path.join(tmp, "bad_yn.csv"),
                       [["FAC01", "DD04040404", "X", "Q", "GET", "/a", "", "1", "1", "N"]])
    expect_value_error("trong_menu value other than Y or N raises with its line number",
                       lambda: cat.load_catalog(bad_yn, empty_yaml), "line=2")

PACKAGED = os.path.join(BACKEND, "app", "mes_screens", "screen_api_catalog.csv")
DOCS_CSV = os.path.join(os.path.dirname(BACKEND), "docs", "danh-muc-man-hinh-api.csv")
if os.path.exists(PACKAGED):
    real = cat.load_catalog()
    r_screens, r_apis, r_summary = independent_counts(PACKAGED)
    check("real catalog: screen count matches independent recount", len(real) == r_screens,
          "%d vs %d" % (len(real), r_screens))
    check("real catalog: api count matches independent recount",
          sum(len(s.apis) for s in real.screens.values()) == r_apis)
    check("real catalog: summary matches independent recount",
          real.summary() == r_summary)
    if os.path.exists(DOCS_CSV):
        with open(PACKAGED, "rb") as fh:
            packaged_bytes = fh.read()
        with open(DOCS_CSV, "rb") as fh:
            docs_bytes = fh.read()
        check("real catalog: packaged copy is byte-identical to the docs source",
              packaged_bytes == docs_bytes)
    else:
        print("NGOAI| docs catalog absent -> byte-compare skipped")
    target = real.get("DJVN1", "PP02010401")
    gino_kinds = []
    if target is not None:
        for api in target.apis:
            for param in api.params:
                if param.name == "giNo":
                    gino_kinds.append([tuple(k) for k in param.kinds])
    check("real catalog: PP02010401 (DJVN1) giNo has the two task-text kinds in order",
          [("code", 263, 9), ("string", 45, 2)] in gino_kinds, "%r" % (gino_kinds,))
    summary_out = io.StringIO()
    with contextlib.redirect_stdout(summary_out):
        summary_rc = cat._main(["--summary"])
    summary_text = summary_out.getvalue()
    check("summary CLI exits cleanly and lists both factories",
          summary_rc == 0 and "FAC01" in summary_text and "DJVN1" in summary_text,
          "rc=%r out=%r" % (summary_rc, summary_text[:200]))
else:
    print("NGOAI| packaged catalog CSV absent -> real-catalog checks skipped")
    try:
        cat.load_catalog()
    except FileNotFoundError:
        check("default load without the packaged CSV raises FileNotFoundError", True)
    except Exception as exc:  # noqa: BLE001
        check("default load without the packaged CSV raises FileNotFoundError", False, repr(exc))
    else:
        check("default load without the packaged CSV raises FileNotFoundError", False, "no error")

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
