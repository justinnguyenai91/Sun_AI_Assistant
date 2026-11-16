# -*- coding: utf-8 -*-
"""Screen -> API -> parameter catalog, loaded for runtime use (work 7.1, slice A).

Source data: the B67 catalog CSV (docs/danh-muc-man-hinh-api.csv in the full
repo), copied byte for byte to screen_api_catalog.csv next to this module so
the catalog ships inside Backend. Each CSV row is one API call observed for
one screen: factory, screen code, English menu label, whether the screen is
in the menu, HTTP method, API path template, the request parameters seen
(name and value kind, with call and user counts), total calls and users,
and whether a path segment or parameter name fell outside the dictionary.

Path templates may contain masked segments written as "{x}": a real static
segment that B67 could not prove static. Recovery of the real segments is
done offline (work 7.1, S2) and delivered through an overrides file
(Backend/app/config/screen_api_paths.yaml); this module only provides the slot
and validates overrides strictly when loading.

The optional "hang" column (work 4.11, GS E229 condition 2) records the
approved constant value of a parameter for one API row, as
"name=value;name=value". A value is accepted only when it passes the same
allow-list as the warehouse hang column (GS E236): "true"/"false", an
unsigned integer of 1-3 digits, or a name-like word (letters with hyphens
between words, no digits) sent by at least 10 different users of the row.
Anything else raises ValueError naming the line. A CSV without the column
(the old catalog) loads with every constant empty; the column never
changes which parameters exist, only which fixed values the plan may fill.

This slice only loads and flags. It never calls an API; hard blocking of
non-callable APIs belongs to the caller slice (7.2).

Run `python -m app.mes_screens.catalog --summary` for per-factory counts.
"""
import argparse
import csv
import os
import re
from typing import NamedTuple

import yaml

from app.yaml_chat import YamlChatLoi, nap_chat

# A parameter is a required_candidate when its total calls reach this share
# of its API's calls. See Param.required_candidate: it is only a candidate.
REQUIRED_SHARE = 0.95

MASKED_SEGMENT = "{x}"

# Value kinds in the CSV (Vietnamese, as written by B67) -> English enum.
# A kind outside this map is NOT dropped: the raw word is kept as the kind
# and the parameter is flagged with unknown_kind.
KIND_MAP = {
    "ma": "code",
    "chuoi": "string",
    "ngay": "date",
    "so": "number",
    "co_khong": "flag",
    "danh_sach": "list",
}

COLUMNS = [
    "nha_may", "ma_man_hinh", "ten_menu_en", "trong_menu", "method",
    "api", "tham_so", "so_luot", "so_nguoi", "ngoai_tu_dien",
]

# Optional 11th column (see the module docstring). It is not in COLUMNS
# because old CSVs without it must keep loading.
HANG_COLUMN = "hang"

# Hang allow-list (GS E236, same rule as app/dw/danh_muc_man_hinh.py):
# a name-like constant word is accepted only when at least this many
# different users sent it (the row's so_nguoi count).
CONSTANT_MIN_DISTINCT_USERS = 10
CONSTANT_NUMBER_DIGITS_MAX = 3

_CONSTANT_NAME_WORD = re.compile(r"[A-Za-z]+(?:-[A-Za-z]+)*\Z")
_CONSTANT_NUMBER = re.compile(r"[0-9]{1,3}\Z")

_HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CSV_PATH = os.path.join(_HERE, "screen_api_catalog.csv")
DEFAULT_OVERRIDES_PATH = os.path.join(os.path.dirname(_HERE), "config", "screen_api_paths.yaml")


class ParamKind(NamedTuple):
    """One observed value kind of a parameter, with its call/user counts."""

    kind: str
    calls: int
    users: int


class Param:
    """One request parameter of an API.

    kinds holds one ParamKind per observed value kind, sorted by calls
    descending. unknown_kind is True when at least one observed kind is not
    in KIND_MAP (its raw word is kept in kinds). api_calls is the call total
    of the owning API, kept so required_candidate can be computed.
    """

    def __init__(self, name, kinds, unknown_kind, api_calls):
        self.name = name
        self.kinds = kinds
        self.unknown_kind = unknown_kind
        self.api_calls = api_calls

    @property
    def total_calls(self):
        return sum(k.calls for k in self.kinds)

    @property
    def required_candidate(self):
        """True when this parameter looks required for its API.

        This is only a candidate flag: the total calls of the parameter
        reach REQUIRED_SHARE of the API's calls, which suggests the
        parameter is sent on (nearly) every call. Call counts alone cannot
        prove a parameter is required; a later slice must confirm against
        the API contract before treating it as required.
        """
        return self.total_calls >= REQUIRED_SHARE * self.api_calls

    def __repr__(self):
        return "Param(%r, %r)" % (self.name, self.kinds)


class Api:
    """One API called by a screen (one CSV row).

    path_template is the template after path overrides were applied.
    masked_segments counts the "{x}" segments left in path_template.
    blocked_reason is "not_get" when the method is not GET, "masked_path"
    when masked segments remain after overrides, and None when the API is
    callable. When both apply, "not_get" is reported (the method alone
    already blocks the call). This slice only flags; 7.2 enforces.
    """

    def __init__(self, method, path_template, calls, users, params,
                 constant=None):
        self.method = method
        self.path_template = path_template
        self.masked_segments = path_template.count(MASKED_SEGMENT)
        self.calls = calls
        self.users = users
        self.params = params
        # Approved constant values for this API, from the "hang" column:
        # {parameter name: fixed value}. Empty when the CSV has no hang
        # column. Only names that are parameters of this API are kept;
        # anything else in the cell is rejected while loading.
        self.constant = dict(constant or {})

    @property
    def blocked_reason(self):
        if self.method != "GET":
            return "not_get"
        if self.masked_segments > 0:
            return "masked_path"
        return None

    @property
    def callable(self):
        return self.blocked_reason is None

    def __repr__(self):
        return "Api(%r, %r)" % (self.method, self.path_template)


class Screen:
    """One screen: menu facts plus the list of APIs it calls."""

    def __init__(self, factory, screen_code, menu_en, in_menu, outside_dictionary):
        self.factory = factory
        self.screen_code = screen_code
        self.menu_en = menu_en
        self.in_menu = in_menu
        self.outside_dictionary = outside_dictionary
        self.apis = []

    def __repr__(self):
        return "Screen(%r, %r, %d apis)" % (self.factory, self.screen_code, len(self.apis))


class Catalog:
    """The loaded catalog, keyed by (factory, screen_code)."""

    def __init__(self):
        self.screens = {}

    def get(self, factory, screen_code, default=None):
        return self.screens.get((factory, screen_code), default)

    def __getitem__(self, key):
        factory, screen_code = key
        return self.screens[(factory, screen_code)]

    def __contains__(self, key):
        return key in self.screens

    def __len__(self):
        return len(self.screens)

    def summary(self):
        """Per-factory counts: screens, APIs, callable, masked, not_get.

        masked counts APIs that still have a "{x}" segment after overrides;
        not_get counts APIs whose method is not GET. The two overlap: an API
        can be both masked and not_get, and is then counted in both.
        """
        out = {}
        for (factory, _code), screen in self.screens.items():
            row = out.setdefault(factory, {
                "screens": 0, "apis": 0, "callable": 0, "masked": 0, "not_get": 0,
            })
            row["screens"] += 1
            for api in screen.apis:
                row["apis"] += 1
                if api.callable:
                    row["callable"] += 1
                if api.masked_segments > 0:
                    row["masked"] += 1
                if api.method != "GET":
                    row["not_get"] += 1
        return out


def _parse_int(value, line_no, column):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        raise ValueError(
            "line=%d;column=%s;not_an_integer;%r" % (line_no, column, value)) from None


def _parse_yes_no(value, line_no, column):
    text = str(value).strip()
    if text == "Y":
        return True
    if text == "N":
        return False
    raise ValueError(
        "line=%d;column=%s;expected_Y_or_N;%r" % (line_no, column, value))


def _parse_params(text, line_no, api_calls):
    """Parse a tham_so cell: items `name=kind:calls:users` joined by ';'.

    Entries for the same name are grouped; equal kinds are merged by summing
    counts; kinds are then sorted by calls descending.
    """
    grouped = {}
    order = []
    for item in (text or "").split(";"):
        item = item.strip()
        if not item:
            continue
        name, sep, rest = item.partition("=")
        parts = rest.split(":") if sep else []
        if not sep or len(parts) != 3 or not name.strip():
            raise ValueError(
                "line=%d;bad_tham_so_item;%r;expected_name=kind:calls:users"
                % (line_no, item))
        raw_kind = parts[0].strip()
        calls = _parse_int(parts[1], line_no, "tham_so calls")
        users = _parse_int(parts[2], line_no, "tham_so users")
        kind = KIND_MAP.get(raw_kind, raw_kind)
        unknown = raw_kind not in KIND_MAP
        if name not in grouped:
            grouped[name] = {"kinds": {}, "unknown": False}
            order.append(name)
        entry = grouped[name]
        entry["unknown"] = entry["unknown"] or unknown
        if kind in entry["kinds"]:
            prev = entry["kinds"][kind]
            entry["kinds"][kind] = ParamKind(kind, prev.calls + calls, prev.users + users)
        else:
            entry["kinds"][kind] = ParamKind(kind, calls, users)
    params = []
    for name in order:
        entry = grouped[name]
        kinds = sorted(entry["kinds"].values(), key=lambda k: -k.calls)
        params.append(Param(name, kinds, entry["unknown"], api_calls))
    return params


def _constant_value_ok(value, users):
    """True when one hang value passes the GS E236 allow-list."""
    if value in ("true", "false"):
        return True
    if _CONSTANT_NUMBER.fullmatch(value):
        return True
    if users >= CONSTANT_MIN_DISTINCT_USERS and _CONSTANT_NAME_WORD.fullmatch(value):
        return True
    return False


def _parse_constant(text, line_no, users, param_names):
    """Parse a hang cell: items `name=value` joined by ';'.

    An empty cell means no constant. A name that is not a parameter of
    this API, a repeated name, or a value outside the allow-list raises
    ValueError naming the line; bad rows are never skipped silently.
    """
    constant = {}
    for item in (text or "").split(";"):
        item = item.strip()
        if not item:
            continue
        name, sep, value = item.partition("=")
        name = name.strip()
        value = value.strip()
        if not sep or not name or not value:
            raise ValueError(
                "line=%d;bad_hang_item;%r;expected_name=value"
                % (line_no, item))
        if name in constant:
            raise ValueError(
                "line=%d;duplicate_hang_param;%r" % (line_no, name))
        if name not in param_names:
            raise ValueError(
                "line=%d;hang_param_not_in_api;%r" % (line_no, name))
        if not _constant_value_ok(value, users):
            raise ValueError(
                "line=%d;bad_hang_value;%r=%r" % (line_no, name, value))
        constant[name] = value
    return constant


def _read_csv(csv_path):
    catalog = Catalog()
    with open(csv_path, "r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh)
        try:
            header = next(reader)
        except StopIteration:
            raise ValueError("line=1;empty_catalog_csv;%s" % csv_path) from None
        header = [h.strip() for h in header]
        missing = [c for c in COLUMNS if c not in header]
        if missing:
            raise ValueError(
                "line=1;missing_columns;%s" % ",".join(missing))
        index = {name: header.index(name) for name in COLUMNS}
        hang_index = header.index(HANG_COLUMN) if HANG_COLUMN in header else None
        for row in reader:
            line_no = reader.line_num
            if not row or all(not cell.strip() for cell in row):
                continue
            if len(row) != len(header):
                raise ValueError(
                    "line=%d;expected_fields=%d;got=%d"
                    % (line_no, len(header), len(row)))
            cell = {name: row[index[name]] for name in COLUMNS}
            factory = cell["nha_may"].strip()
            screen_code = cell["ma_man_hinh"].strip()
            calls = _parse_int(cell["so_luot"], line_no, "so_luot")
            users = _parse_int(cell["so_nguoi"], line_no, "so_nguoi")
            params = _parse_params(cell["tham_so"], line_no, calls)
            hang_text = row[hang_index] if hang_index is not None else ""
            constant = _parse_constant(
                hang_text, line_no, users, {p.name for p in params})
            api = Api(cell["method"].strip(), cell["api"].strip(), calls,
                      users, params, constant)
            key = (factory, screen_code)
            screen = catalog.screens.get(key)
            if screen is None:
                screen = Screen(
                    factory,
                    screen_code,
                    cell["ten_menu_en"].strip(),
                    _parse_yes_no(cell["trong_menu"], line_no, "trong_menu"),
                    _parse_yes_no(cell["ngoai_tu_dien"], line_no, "ngoai_tu_dien"),
                )
                catalog.screens[key] = screen
            screen.apis.append(api)
    return catalog


def _read_overrides(overrides_path):
    """Read the overrides YAML as a list of (entry dict, 1-based line number).

    A missing file and an empty document both mean no overrides. Line
    numbers come from the YAML node marks so validation errors can point
    at the offending entry.
    """
    if overrides_path is None or not os.path.exists(overrides_path):
        return []
    with open(overrides_path, "r", encoding="utf-8") as fh:
        text = fh.read()
    # Syntax and duplicate keys are checked by the repo YAML loader (a
    # duplicated "path" must not silently keep the last value); compose then
    # only supplies node line numbers for the checks below.
    try:
        nap_chat(text)
    except YamlChatLoi as exc:
        raise ValueError("overrides=%s;invalid_yaml;%s" % (overrides_path, exc)) from None
    root = yaml.compose(text)
    if root is None:
        return []
    if not isinstance(root, yaml.SequenceNode):
        raise ValueError(
            "overrides=%s;line=%d;top_level_not_a_list"
            % (overrides_path, root.start_mark.line + 1))
    entries = []
    for node in root.value:
        line_no = node.start_mark.line + 1
        if not isinstance(node, yaml.MappingNode):
            raise ValueError(
                "overrides=%s;line=%d;entry_not_a_mapping"
                % (overrides_path, line_no))
        entry = {}
        for key_node, value_node in node.value:
            if not isinstance(value_node, yaml.ScalarNode):
                raise ValueError(
                    "overrides=%s;line=%d;value_not_a_plain_string;%r"
                    % (overrides_path, line_no, key_node.value))
            entry[key_node.value] = value_node.value
        entries.append((entry, line_no))
    return entries


def _apply_overrides(catalog, entries, overrides_path):
    for entry, line_no in entries:
        where = "overrides=%s;line=%d" % (overrides_path, line_no)
        for field in ("factory", "screen_code", "masked", "path"):
            if not entry.get(field):
                raise ValueError("%s;missing_field;%r" % (where, field))
        factory = entry["factory"].strip()
        screen_code = entry["screen_code"].strip()
        masked = entry["masked"].strip()
        path = entry["path"].strip()
        if MASKED_SEGMENT in path:
            raise ValueError(
                "%s;path_still_contains_%s;%r" % (where, MASKED_SEGMENT, path))
        masked_parts = masked.split("/")
        path_parts = path.split("/")
        if len(masked_parts) != len(path_parts):
            raise ValueError(
                "%s;segment_count_differs;masked=%r(%d);path=%r(%d)"
                % (where, masked, len(masked_parts), path, len(path_parts)))
        for pos, (mseg, pseg) in enumerate(zip(masked_parts, path_parts)):
            if mseg != MASKED_SEGMENT and mseg != pseg:
                raise ValueError(
                    "%s;static_segment_differs;pos=%d;masked=%r;path=%r"
                    % (where, pos, masked, path))
        screen = catalog.get(factory, screen_code)
        if screen is None:
            raise ValueError(
                "%s;screen_not_in_catalog;%s;%s" % (where, factory, screen_code))
        matched = [api for api in screen.apis if api.path_template == masked]
        if not matched:
            raise ValueError(
                "%s;no_api_with_masked_template;%s;%s;%r"
                % (where, factory, screen_code, masked))
        for api in matched:
            api.path_template = path
            api.masked_segments = path.count(MASKED_SEGMENT)


def load_catalog(csv_path=None, overrides_path=None):
    """Load the catalog and apply path overrides.

    csv_path defaults to the packaged screen_api_catalog.csv next to this
    module; overrides_path defaults to Backend/app/config/screen_api_paths.yaml.
    A malformed CSV row or override raises ValueError naming the line; bad
    rows are never skipped silently.
    """
    if csv_path is None:
        csv_path = DEFAULT_CSV_PATH
    if overrides_path is None:
        overrides_path = DEFAULT_OVERRIDES_PATH
    catalog = _read_csv(csv_path)
    _apply_overrides(catalog, _read_overrides(overrides_path), overrides_path)
    return catalog


def _main(argv=None):
    parser = argparse.ArgumentParser(prog="app.mes_screens.catalog")
    parser.add_argument("--summary", action="store_true",
                        help="print per-factory screen/API counts")
    args = parser.parse_args(argv)
    if not args.summary:
        parser.print_help()
        return 2
    summary = load_catalog().summary()
    print("factory\tscreens\tapis\tcallable\tmasked\tnot_get")
    for factory in sorted(summary):
        row = summary[factory]
        print("%s\t%d\t%d\t%d\t%d\t%d" % (
            factory, row["screens"], row["apis"], row["callable"],
            row["masked"], row["not_get"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
