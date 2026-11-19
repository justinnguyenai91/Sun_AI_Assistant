# -*- coding: utf-8 -*-
"""KHOAN-E663-QUET-CUM-TRAM-V1 (scoping round: scan tool + fake sample only).

Measures how far the 'every word of the phrase must be in the station
name' rule (dem_serial_service._station_word_matches, via
_station_decision) breaks station phrases, so the fix can be chosen from
the catalogue (match on the catalogue label word set + ranking) instead
of a hard-coded word list.

scan(catalogue_rows, phrases) -> list of rows, one per phrase:
  phrase, result (one|many|none), matched (station labels),
  first_bad_word (first word of the phrase no nearest station name
  contains -- the breaking word), nearest_station (first line of
  _station_suggestions), extra_words (stripped-phrase words missing
  from the nearest station name).

CLI (scan mode):
  python tests/test_e663_station_phrase_scan.py \
      --catalogue <json> --phrases <json|txt> [--out <tsv>]
Catalogue JSON: a list of rows, each with equipment_code / ma,
equipment_name / ten and workstation_name / nhan (either key spelling
works). Phrases JSON: a list of strings (or {"phrases": [...]});
phrases TXT: one phrase per line, '#' lines skipped. The scan prints a
TSV table plus the summary line
'one/many/none = a/b/c; hong do tu thua = d' (d = rows carrying a
bad word) and, with --out, writes the same text to that file.

No arguments: runs the fake sample below (fake catalogue ZZ-xxx and
>= 30 fake phrases, vi/en/ko) and reports semantic DAT/DO per case.
Fake names only (E54); no real station name, no DB, no MES, no LLM.

Run (from Backend): python tests/test_e663_station_phrase_scan.py
"""
import argparse
import io
import json
import os
import sys

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))

from app.adapters import dem_serial_service as dss  # noqa: E402


def _row(code, name, station):
    return {"factory": "FAC01", "equipment_code": code, "equipment_name": name,
            "equipment_class_name": "Cleaner", "line_id": 1, "state": "RUNNING",
            "workstation_name": station}


# Fake catalogue, same shape as the test_e201_station_suggest fixture
# (ZZ-xxx codes, made-up labels), plus four extra distinct stations.
_DM = [
    _row("ZZ-101-0001", "QX10-010", "Leadwire Assy 10106"),
    _row("ZZ-102-0001", "QX10-020", "Leadwire Assy 10109"),
    _row("ZZ-103-0001", "QX10-030", "Leadwire Assy 10112"),
    _row("ZZ-104-0001", "QX10-040", "30.6 Assemble Leadwire"),
    _row("ZZ-105-0001", "QX10-050", "Alpha Press"),
    _row("ZZ-106-0001", "QX10-060", "Beta Cure"),
    _row("ZZ-107-0001", "QX10-070", "Gamma Wash"),
    _row("ZZ-108-0001", "QX10-080", "Delta Pack"),
    _row("ZZ-109-0001", "QX10-090", "Echo Test"),
    _row("ZZ-110-0001", "QX10-100", "Foam wash M/C"),
    _row("ZZ-111-0001", "QX10-110", "Welding M/C"),
    _row("ZZ-112-0001", "QX10-120", "Zulu Final"),
    _row("ZZ-113-0001", "Plasma Cutter", "Plasma Cut"),
    _row("ZZ-114-0001", "Plasma Cutter", "Plasma Cut"),
    _row("ZZ-115-0001", "QX10-150", "Kappa Mold"),
    _row("ZZ-116-0001", "QX10-160", "Lambda Seal"),
    _row("ZZ-117-0001", "QX10-170", "Mu Solder"),
    _row("ZZ-118-0001", "QX10-180", "Nu Inspect"),
]

_LEADWIRE = ["Leadwire Assy 10106", "Leadwire Assy 10109",
              "Leadwire Assy 10112", "30.6 Assemble Leadwire"]


def _first_label(lines):
    """Station label of the first 'bullet label -- n: codes' line, or ''."""
    if not lines:
        return ""
    first = lines.split("\n")[0]
    if first.startswith("\u2022 "):
        first = first[2:]
    return first.split(" \u2014 ")[0].strip()


def scan(catalogue_rows, phrases):
    """Scan phrases against catalogue rows with the existing helpers."""
    dm = list(catalogue_rows)
    rows = []
    for phrase in phrases:
        phrase = str(phrase or "")
        stripped = dss._strip_type_names(phrase)
        kind, _payload = dss._station_decision(dm, phrase)
        matched = [g["label"] for g in dss._station_word_matches(dm, stripped)]
        lines, _rest = dss._station_suggestions(dm, stripped or phrase)
        nearest = _first_label(lines)
        words = dss._fold_words(stripped)
        near_words = set(dss._fold_words(nearest))
        extra = [w for w in words if w not in near_words]
        rows.append({"phrase": phrase, "result": kind, "matched": matched,
                     "first_bad_word": extra[0] if extra else "",
                     "nearest_station": nearest, "extra_words": extra})
    return rows


def _summary_line(rows):
    counts = {"one": 0, "many": 0, "none": 0}
    for r in rows:
        counts[r["result"]] = counts.get(r["result"], 0) + 1
    bad = sum(1 for r in rows if r["first_bad_word"])
    return "one/many/none = %d/%d/%d; hong do tu thua = %d" % (
        counts["one"], counts["many"], counts["none"], bad)


def _clean(value):
    return str(value).replace("\t", " ").replace("\n", " ").replace("\r", " ")


def _tsv(rows):
    out = ["phrase\tresult\tmatched\tfirst_bad_word\tnearest_station\textra_words"]
    for r in rows:
        out.append("\t".join([_clean(r["phrase"]), r["result"],
                                ";".join(r["matched"]), _clean(r["first_bad_word"]),
                                _clean(r["nearest_station"]), " ".join(r["extra_words"])]))
    out.append(_summary_line(rows))
    return "\n".join(out) + "\n"


# --- catalogue / phrase loading (scan mode) -------------------------------


def _norm_row(raw):
    if not isinstance(raw, dict):
        raise ValueError("catalogue row is not an object: %r" % (raw,))
    code = raw.get("equipment_code") or raw.get("ma") or raw.get("code") or ""
    name = raw.get("equipment_name") or raw.get("ten") or raw.get("name") or ""
    station = (raw.get("workstation_name") or raw.get("nhan")
               or raw.get("station") or "")
    return _row(str(code), str(name), str(station))


def _load_catalogue(path):
    with io.open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        data = data.get("rows") or data.get("catalogue") or data.get("stations") or []
    return [_norm_row(r) for r in data]


def _load_phrases(path):
    with io.open(path, encoding="utf-8") as f:
        text = f.read()
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if isinstance(data, list):
        return [str(p) for p in data]
    if isinstance(data, dict):
        return [str(p) for p in data.get("phrases") or data.get("items") or []]
    out = []
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            out.append(line)
    return out


# --- cause of a deviating case (structural only, no word list) ------------

_HANGUL_LO = 0xAC00
_HANGUL_HI = 0xD7A3


def _has_hangul(word):
    return any(_HANGUL_LO <= ord(ch) <= _HANGUL_HI for ch in word)


def _is_partial(a, b):
    return a != b and (a.startswith(b) or b.startswith(a))


def _matches_expected(kind, expected_kind):
    return kind == expected_kind or (expected_kind == "ask"
                                     and kind in ("many", "none"))


def _cause(row, dm, expected_kind, expected_labels):
    """Cause bucket of a deviating case, from the scan machinery only.

    type_only: nothing left after the type-name strip. korean_not_in_label:
    the breaking word is Hangul and no catalogue label holds it.
    abbrev_or_typo: the breaking word is a strict prefix of a label word
    (or the reverse). extra_word: the stripped phrase holds the whole
    expected label (or dropping the breaking word recovers the expected
    decision) plus other words. other: none of the above.
    """
    if _matches_expected(row["result"], expected_kind):
        return ""
    stripped = dss._strip_type_names(row["phrase"])
    if not stripped:
        return "type_only"
    bad = row["first_bad_word"]
    if expected_kind == "many" and expected_labels:
        common = None
        for label in expected_labels:
            words = set(dss._fold_words(label))
            common = words if common is None else common & words
        label_words = common or set()
    else:
        label_words = set()
        for label in expected_labels:
            label_words |= set(dss._fold_words(label))
    if bad and _has_hangul(bad):
        return "korean_not_in_label"
    if bad and any(_is_partial(bad, w) for w in label_words):
        return "abbrev_or_typo"
    words = dss._fold_words(stripped)
    if label_words and set(words) >= label_words:
        return "extra_word"
    if bad:
        probe = " ".join(w for w in words if w != bad)
        kind, _ = dss._station_decision(dm, probe)
        if _matches_expected(kind, expected_kind):
            return "extra_word"
    return "other"


# --- fake sample: phrases, semantic expectation, report -------------------

# (phrase, template, expected decision, expected station labels).
# "ask" accepts many or none: no station is identifiable, so asking back
# (either way) is the correct behaviour. Fake phrases only (E54).
_CASES = [
    ("Zulu Final", "full", "one", ["Zulu Final"]),
    ("Alpha Press", "full", "one", ["Alpha Press"]),
    ("Echo Test", "full", "one", ["Echo Test"]),
    ("Kappa Mold", "full", "one", ["Kappa Mold"]),
    ("leadwire", "full", "many", _LEADWIRE),
    ("Plasma Cut", "full", "one", ["Plasma Cut"]),
    ("tr\u1ea1m h\u00e0n Zulu Final", "name_process", "one", ["Zulu Final"]),
    ("m\u00e1y \u00e9p Alpha Press", "name_process", "one", ["Alpha Press"]),
    ("tr\u1ea1m ki\u1ec3m tra Echo Test", "name_process", "one", ["Echo Test"]),
    ("m\u00e1y r\u1eeda Gamma Wash", "name_process", "one", ["Gamma Wash"]),
    ("welding station Zulu Final", "name_process", "ask", []),
    ("tr\u1ea1m h\u00e0n Leadwire", "name_process", "many", _LEADWIRE),
    ("tr\u1ea1m h\u00e0n Mu Solder", "name_process", "one", ["Mu Solder"]),
    ("leadwir", "abbrev", "ask", []),
    ("Zul Final", "abbrev", "ask", []),
    ("assy 1010", "abbrev", "ask", []),
    ("Alpha Pres", "abbrev", "ask", []),
    ("tram Zulu Final", "abbrev", "one", ["Zulu Final"]),
    ("zulu final", "abbrev", "one", ["Zulu Final"]),
    ("tr\u1ea1m h\u00e0n", "process_only", "ask", []),
    ("m\u00e1y \u00e9p", "process_only", "ask", []),
    ("welding station", "process_only", "ask", []),
    ("c\u00f4ng \u0111o\u1ea1n", "process_only", "ask", []),
    ("\uacf5\uc815", "process_only", "ask", []),
    ("tr\u1ea1m 10106", "type_number", "one", ["Leadwire Assy 10106"]),
    ("m\u00e1y 10109", "type_number", "one", ["Leadwire Assy 10109"]),
    ("station 10112", "type_number", "one", ["Leadwire Assy 10112"]),
    ("tr\u1ea1m s\u1ed1 10106", "type_number", "one", ["Leadwire Assy 10106"]),
    ("c\u1ee7a Zulu Final", "extra", "one", ["Zulu Final"]),
    ("the Zulu Final", "extra", "one", ["Zulu Final"]),
    ("Zulu Final \u1edf line 2", "extra", "one", ["Zulu Final"]),
    ("Zulu Final line", "extra", "one", ["Zulu Final"]),
    ("line Zulu Final", "extra", "one", ["Zulu Final"]),
    ("Zulu Final \uacf5\uc815", "korean", "one", ["Zulu Final"]),
    ("\uc2a4\ud14c\uc774\uc158 Zulu Final", "korean", "one", ["Zulu Final"]),
    ("\uc6a9\uc811 Zulu Final", "korean", "one", ["Zulu Final"]),
    ("\uc54c\ud30c \ud504\ub808\uc2a4", "korean", "ask", []),
    ("leadwire \uacf5\uc815", "korean", "many", _LEADWIRE),
]


def _case_scan():
    rows = scan(_DM, [c[0] for c in _CASES])
    dat = do = 0
    groups = {}
    print("phrase | template | expected | got | matched | bad word | cause | verdict")
    for case, row in zip(_CASES, rows):
        phrase, khuon, exp_kind, exp_labels = case
        ok = _matches_expected(row["result"], exp_kind)
        if exp_kind == "one" and row["result"] == "one":
            ok = row["matched"] == exp_labels
        if exp_kind == "many" and row["result"] == "many":
            ok = set(row["matched"]) == set(exp_labels)
        cause = "" if ok else _cause(row, _DM, exp_kind, exp_labels)
        if ok:
            dat += 1
        else:
            do += 1
            groups.setdefault((khuon, cause), []).append(phrase)
        print("%s | %s | %s | %s | %s | %s | %s | %s" % (
            phrase, khuon, exp_kind, row["result"], ";".join(row["matched"]),
            row["first_bad_word"] or "-", cause or "-", "DAT" if ok else "DO"))
    print("SCAN: %d phrases -- semantic DAT %d, DO %d" % (len(_CASES), dat, do))
    for (khuon, cause), phrases in sorted(groups.items()):
        print("DO group %s / %s: %d (%s)" % (khuon, cause, len(phrases),
                                              "; ".join(phrases)))
    return dat, do


# --- harness checks + CLI --------------------------------------------------

_FAILS = []
_COUNT = [0]


def check(name, ok, detail=""):
    _COUNT[0] += 1
    print(("DAT  " if ok else "SAI  ") + name + ("" if ok else " -> %r" % (detail,)))
    if not ok:
        _FAILS.append(name)


def _case_units():
    check("scan: no phrases -> no rows", scan(_DM, []) == [])
    one = scan(_DM, ["Zulu Final"])
    check("scan: exact name -> one Zulu Final",
          len(one) == 1 and one[0]["result"] == "one"
          and one[0]["matched"] == ["Zulu Final"]
          and one[0]["first_bad_word"] == "" and one[0]["extra_words"] == [], one)
    many = scan(_DM, ["leadwire"])
    check("scan: 'leadwire' -> many, the 4 Leadwire stations",
          len(many) == 1 and many[0]["result"] == "many"
          and set(many[0]["matched"]) == set(_LEADWIRE), many)
    none = scan(_DM, ["xyzqq nopq"])
    check("scan: unknown phrase -> none with a nearest station",
          len(none) == 1 and none[0]["result"] == "none"
          and none[0]["matched"] == [] and none[0]["nearest_station"] != "", none)
    bad = scan(_DM, ["tr\u1ea1m h\u00e0n Zulu Final"])
    check("scan: common process word does not block a rare-word match",
          len(bad) == 1 and bad[0]["result"] == "one"
          and bad[0]["matched"] == ["Zulu Final"]
          and bad[0]["first_bad_word"] == "han"
          and bad[0]["nearest_station"] == "Zulu Final", bad)


def _case_cli():
    import contextlib
    import tempfile
    catalogue = [{"ma": "ZZ-201-0001", "ten": "QX20-010", "nhan": "Zulu Final"},
                 {"ma": "ZZ-202-0001", "ten": "QX20-020", "nhan": "Alpha Press"}]
    phrases = ["Zulu Final", "tr\u1ea1m h\u00e0n Alpha Press", "xyzqq"]
    with tempfile.TemporaryDirectory() as tmp:
        cat = os.path.join(tmp, "cat.json")
        phr = os.path.join(tmp, "phrases.txt")
        out = os.path.join(tmp, "out.tsv")
        with io.open(cat, "w", encoding="utf-8") as f:
            json.dump(catalogue, f, ensure_ascii=False)
        with io.open(phr, "w", encoding="utf-8") as f:
            f.write("\n".join(phrases) + "\n")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["--catalogue", cat, "--phrases", phr, "--out", out])
        text = buf.getvalue()
        with io.open(out, encoding="utf-8") as f:
            saved = f.read()
        check("cli: exit 0", rc == 0, rc)
        check("cli: stdout is the TSV the file holds", text == saved, (text, saved))
        lines = saved.splitlines()
        check("cli: header + 3 rows + summary",
              len(lines) == 5 and lines[0].startswith("phrase\tresult\t"), lines)
        check("cli: summary counts one/many/none = 2/0/1",
              lines[-1] == "one/many/none = 2/0/1; hong do tu thua = 2", lines[-1])
        try:
            main(["--catalogue", cat])
            code = 0
        except SystemExit as e:
            code = e.code
        check("cli: --catalogue without --phrases -> usage error", code == 2, code)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Scan station phrases against a catalogue (E663).")
    parser.add_argument("--catalogue", help="catalogue JSON file")
    parser.add_argument("--phrases", help="phrases JSON or TXT file")
    parser.add_argument("--out", help="TSV output file")
    args = parser.parse_args(argv)
    if not args.catalogue and not args.phrases:
        return _run_sample()
    if not args.catalogue or not args.phrases:
        parser.error("--catalogue and --phrases go together")
    rows = scan(_load_catalogue(args.catalogue), _load_phrases(args.phrases))
    text = _tsv(rows)
    if args.out:
        with io.open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
    sys.stdout.write(text)
    return 0


def _run_sample():
    import logging
    logging.disable(logging.CRITICAL)
    _case_units()
    _case_cli()
    _case_scan()
    print("%s -- %d loi / %d ca" % ("HONG" if _FAILS else "DAT", len(_FAILS), _COUNT[0]))
    return 1 if _FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
