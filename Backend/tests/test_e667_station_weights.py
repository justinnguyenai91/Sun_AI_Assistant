# -*- coding: utf-8 -*-
"""KHOAN-E667-M2-KHOP-TRAM-V1 (GS E666 (2)): word weights from a made-up
catalogue, checked against dem_serial_service._station_decision.

The catalogue below is invented (fake labels ZZ-xxx, no real station
name): rare words sit on few labels, common words on many. Cases cover
rare-word matching, common-only words -> none, a number/letter selecting
inside the matched group, a number/letter on no label of the group ->
many listing the group, a bare number -> none, and a typo -> none with a
difflib suggestion. Two mutation checks at the end prove the cases catch
regressions: (a) the old every-word rule (no rare-word condition) makes
'1' and 'test' match, (b) a selector picking outside the matched group
picks the wrong station for 'Gamma Washer 5'.

Run (from Backend): python tests/test_e667_station_weights.py
Prints one row per case, then 'DAT - N loi / M ca' or 'HONG - ...'.
Exit 1 when any counted case fails.
"""
import os
import sys

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))

from app.adapters import dem_serial_service as dss  # noqa: E402

_FAILS = []
_COUNT = [0]


def _row(code, name, station):
    return {"factory": "FAC01", "equipment_code": code, "equipment_name": name,
            "equipment_class_name": "Cleaner", "line_id": 1, "state": "RUNNING",
            "workstation_name": station}


def _build_dm(spec):
    dm, seq = [], 0
    for label, count in spec:
        for _ in range(count):
            seq += 1
            dm.append(_row("ZZ-%03d" % seq, label, label))
    return dm


_DM = _build_dm([
    ("Alpha Press", 1),
    ("Alpha Press A", 1),
    ("Alpha Press B", 1),
    ("Pi Press", 1),
    ("Phi Pressing", 1),
    ("Beta Washer", 2),
    ("Gamma Washer 1", 1),
    ("Gamma Washer 2", 1),
    ("Delta Test Bench", 1),
    ("Epsilon Test Bench", 1),
    ("Zeta Test Bench", 1),
    ("Eta Test Bench", 1),
    ("Theta Test Bench", 1),
    ("Iota Test Bench", 1),
    ("Kappa Machine", 1),
    ("Lambda Machine", 1),
    ("Mu Machine", 1),
    ("Nu Machine", 1),
    ("Xi Machine", 1),
    ("Omicron Machine", 1),
    ("Rho Cutter", 1),
    ("Sigma Cutter", 1),
    ("Tau Mixer 10106", 1),
    ("Upsilon Mixer", 1),
    ("Omega Mixer 5", 1),
    ("Quasar", 1),
])


def _labels_of(lines):
    out = []
    for line in (lines or "").splitlines():
        if line.startswith("\u2022 "):
            out.append(line[2:].split(" \u2014 ")[0].strip())
    return out


def _expect_text(exp):
    kind = exp["kind"]
    if kind == "one":
        return "one %s" % exp["label"]
    if kind == "many":
        return "many {%s}" % ", ".join(sorted(exp["labels"]))
    if kind == "none":
        return "none" + (" (nearest %s)" % exp["nearest"] if "nearest" in exp else "")
    return "?"


def _current_text(kind, payload):
    if kind == "one":
        return "one %s" % (payload.get("station") or "")
    lines, _rest = payload
    labels = _labels_of(lines)
    if kind == "many":
        return "many {%s}" % ", ".join(sorted(labels))
    return "none (nearest %s)" % (labels[0] if labels else "")


def _matches(kind, payload, exp):
    want = exp["kind"]
    if want == "one":
        return kind == "one" and (payload.get("station") or "") == exp["label"]
    if want == "many":
        if kind != "many":
            return False
        lines, _rest = payload
        return set(_labels_of(lines)) == set(exp["labels"])
    if want == "none":
        if kind != "none":
            return False
        if "nearest" not in exp:
            return True
        lines, _rest = payload
        labels = _labels_of(lines)
        return bool(labels) and labels[0] == exp["nearest"]
    return False


def _one(label):
    return {"kind": "one", "label": label}


def _many(labels):
    return {"kind": "many", "labels": set(labels)}


def _none(nearest=None):
    exp = {"kind": "none"}
    if nearest is not None:
        exp["nearest"] = nearest
    return exp

_CASES = [
    ("rho", _many(["Rho Cutter"])),
    ("cutter", _many(["Rho Cutter", "Sigma Cutter"])),
    ("sigma", _many(["Sigma Cutter"])),
    ("quasar", _one("Quasar")),
    ("washer", _many(["Beta Washer", "Gamma Washer 1", "Gamma Washer 2"])),
    ("mixer", _many(["Tau Mixer 10106", "Upsilon Mixer", "Omega Mixer 5"])),
    ("test", _none()),
    ("bench", _none()),
    ("test bench", _none()),
    ("press", _none()),
    ("machine", _none()),
    ("Gamma Washer 1", _one("Gamma Washer 1")),
    ("Gamma Washer 2", _one("Gamma Washer 2")),
    ("Gamma Washer 9", _many(["Gamma Washer 1", "Gamma Washer 2"])),
    ("washer 9", _many(["Beta Washer", "Gamma Washer 1", "Gamma Washer 2"])),
    ("rho 9", _many(["Rho Cutter"])),
    ("Alpha Press B", _one("Alpha Press B")),
    ("Alpha Press Z", _many(["Alpha Press", "Alpha Press A", "Alpha Press B"])),
    ("Tau Mixer 10106", _one("Tau Mixer 10106")),
    ("10106", _one("Tau Mixer 10106")),
    ("Tau Mixer 1010", _none()),
    ("mixer 1010", _none()),
    ("mixer 9999", _many(["Tau Mixer 10106", "Upsilon Mixer", "Omega Mixer 5"])),
    ("1", _none()),
    ("1 machine", _none()),
    ("Cuttre", _none("Rho Cutter")),
    ("Rho Cuttre", _many(["Rho Cutter"])),
    ("Zulu", _none()),
    ("phi", _one("Phi Pressing")),
    ("Gamma Washer 5", _many(["Gamma Washer 1", "Gamma Washer 2"])),
    ("test bench 1", _none()),
]


def _check(phrase, exp):
    _COUNT[0] += 1
    kind, payload = dss._station_decision(_DM, phrase)
    ok = _matches(kind, payload, exp)
    print("%s | %s | %s | %s" % (phrase, _expect_text(exp),
                                 _current_text(kind, payload),
                                 "DAT" if ok else "DO"))
    if not ok:
        _FAILS.append(phrase)
    return ok


def _run_table():
    for phrase, exp in _CASES:
        _check(phrase, exp)


def _mutation_checks():
    """Each mutation must change an answer the table expects, proving
    the table catches the regression; then the code is restored and the
    table must pass again."""
    orig = dss._station_candidates

    def _old_rule(dm, phrase):
        words = set(dss._fold_words(phrase))
        named, _u = dss._station_groups(dm)
        groups = [g for g in named if words <= set(dss._fold_words(g["label"]))]
        cat = dss._station_catalogue(dm)
        return groups, "rare", cat, [], list(words)

    try:
        dss._station_candidates = _old_rule
        kind, _p = dss._station_decision(_DM, "1")
        caught_a = kind != "none"
        kind, _p = dss._station_decision(_DM, "test")
        caught_a = caught_a and kind != "none"
        print("mutation (a) old every-word rule: %s" % ("caught" if caught_a else "MISSED"))
        if not caught_a:
            _FAILS.append("mutation-a")
    finally:
        dss._station_candidates = orig

    def _all_groups(dm, phrase):
        groups, source, cat, selectors, words = orig(dm, phrase)
        return list(cat["named"]), source, cat, selectors, words

    try:
        dss._station_candidates = _all_groups
        kind, payload = dss._station_decision(_DM, "Gamma Washer 5")
        caught_b = kind == "one" and (payload.get("station") or "") == "Omega Mixer 5"
        print("mutation (b) selector outside group: %s" % ("caught" if caught_b else "MISSED"))
        if not caught_b:
            _FAILS.append("mutation-b")
    finally:
        dss._station_candidates = orig


def main():
    import logging
    logging.disable(logging.CRITICAL)
    print("phrase | expected | current | DAT/DO")
    _run_table()
    _mutation_checks()
    _run_table()
    print("%s \u2014 %d loi / %d ca" % ("HONG" if _FAILS else "DAT", len(_FAILS), _COUNT[0]))
    return 1 if _FAILS else 0


if __name__ == "__main__":
    sys.exit(main())

