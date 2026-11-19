# -*- coding: utf-8 -*-
"""KHOAN-E666-KY-VONG-KHOP-TRAM-V1 (GS E666, spec round: ONE new test file,
no product code change).

Acceptance criteria for the later M2 station-match round, measured here
against the CURRENT _station_decision (dem_serial_service): the test is
expected to FAIL on the current code -- that failure count is the result.

Matching rule the criteria expect (GS E666 (2)):
- category adjectives weigh: a word seen on many labels is light; a
  match needs >= 1 RARE word;
- a number (or a single letter like 'B') only SELECTS inside an already
  matched group; a number/letter on no label of the group -> ask back
  listing the whole group (result many), never pick the first machine;
- '1 may' / '1 tram' / a bare type word / a phrase with no rare word
  -> none (no more guessing BALANCE 1);
- a typo (no rare word matches) -> none + a difflib suggestion (nearest)
  naming the right station.

Catalogues are the real labels from dim_equipment (station names, not
user data; machine codes are made up ZZ-xxx; 'xN' = N machines on one
station, consecutive codes; '[may khong tram]' = no workstation_name).

Run (from Backend): python tests/test_e666_station_match_spec.py
Prints one table row per phrase: phrase | factory | expected | current |
DAT/DO, then the summary line 'DAT \u2014 N loi / M ca' or
'HONG \u2014 N loi / M ca'. Exit 1 when any counted case fails.
"""
import os
import sys

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))

from app.adapters import dem_serial_service as dss  # noqa: E402

_FAILS = []
_COUNT = [0]
_SKIPPED = [0]


def _row(code, name, station, fac):
    return {"factory": fac, "equipment_code": code, "equipment_name": name,
            "equipment_class_name": "Cleaner", "line_id": 1, "state": "RUNNING",
            "workstation_name": station}


def _build_dm(fac, prefix, spec):
    """spec: (label, count, unnamed?) -- unnamed machines have no station."""
    dm, seq = [], 0
    for item in spec:
        label, count = item[0], item[1]
        unnamed = len(item) > 2 and item[2]
        for _ in range(count):
            seq += 1
            dm.append(_row("ZZ-%s%03d" % (prefix, seq), label,
                            "" if unnamed else label, fac))
    return dm


_TMS_SPEC = [
    ("1st bearing pressing machine", 1),
    ("2nd bearing pressing machine", 1),
    ("Air leak test M/C 1", 1),
    ("Air leak test M/C 2", 1),
    ("Airleak test 3", 1),
    ("Assemble Cass Ass'y and Stator Assy and bolting", 1),
    ("Assemble Leadwire assy with Heatsink and PCBA", 1),
    ("Balance machine", 1),
    ("Bolting M/C", 5),
    ("Bonding machine", 1),
    ("Curing & cooling oven", 1),
    ("DJ-AHU", 1, True),
    ("DJ-AIR", 1, True),
    ("Dispense thermal paste 1", 3),
    ("Dispense thermal paste 2", 2),
    ("Dispenser - Potting", 1),
    ("Dispenser - Sealant", 1),
    ("Drying furnace", 1),
    ("EOL test machine", 1),
    ("Flux check", 1),
    ("Fusing machine", 2),
    ("Insert Grommet", 1),
    ("Insert airvent and press cover", 2),
    ("Insert grommet and press cover", 2),
    ("Jig Ejecter", 1),
    ("Laser printer Case", 2),
    ("Laser printer Motor", 3),
    ("Laser printer Rotor", 2),
    ("Laser printer Stator", 2),
    ("Magnet pull-out test machine", 1),
    ("Magnetizing", 2),
    ("Motor assembly machine", 1),
    ("Plasma cleaning M/C", 4),
    ("Press Terminal A-B-C (Insulator)", 1),
    ("Stator measuring instrument", 3),
    ("UVW Bus bar Welding", 1),
    ("Vibration Test Bench", 4),
    ("Welding M/C", 2),
    ("Winding machine 1", 1),
    ("Winding machine 2", 2),
]

_DM_TMS = _build_dm("TMS", "T", _TMS_SPEC)
_DJVN_SPEC = [
    ("1st Comm Pressing E", 1),
    ("1st Comm pressing D", 1),
    ("2st Comm Pressing D", 2),
    ("2st Comm pressing E", 1),
    ("AIR COMPRESSOR MACHINE", 5, True),
    ("ARM Balance 033D", 1),
    ("ARM Balance E", 1),
    ("ARM Balance M/C", 1),
    ("BALANCE 1", 1),
    ("BALANCE 2", 1),
    ("BALANCE 3", 1),
    ("BALANCE 4", 1),
    ("Balance 053C", 1),
    ("Balance 054C", 1),
    ("Balance 126A", 1),
    ("Balance M/C", 2),
    ("Balance machine", 3),
    ("Comm pressing A", 1),
    ("Core Pressing D", 1),
    ("Core Pressing E", 1),
    ("Core pressing A", 1),
    ("Core pressing C", 1),
    ("FINAL INSPECTION", 4),
    ("FINAL INSPECTION ASS B", 1),
    ("Hydraulic press", 2),
    ("Hydraulic pressing machine", 2),
    ("Hydrolic Pressing machine", 1),
    ("Pressing machine", 10),
    ("ROTOR BALANCE", 1),
    ("SHAFT & CORE INSERTING", 1),
    ("Servo Pressing machine", 4),
    ("Servo pressing machine", 5),
    ("WHEEL PRESSING & NAME PLATE", 1),
    ("Welding machine", 3),
    ("Wheel Balance machine", 4),
]

_DM_DJVN = _build_dm("DJVN", "D", _DJVN_SPEC)

_DMS = {"TMS": _DM_TMS, "DJVN": _DM_DJVN}


def _labels_of(lines):
    """Station labels of 'bullet label -- n: codes' lines, in order."""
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
    if kind == "one_or_many":
        return "one %s or many {%s}" % (exp["label"], ", ".join(sorted(exp["labels"])))
    if kind == "none":
        return "none" + (" (nearest %s)" % exp["nearest"] if "nearest" in exp else "")
    return "CHO CHU SP"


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
    if want == "one_or_many":
        if kind == "one":
            return (payload.get("station") or "") == exp["label"]
        if kind == "many":
            lines, _rest = payload
            return set(_labels_of(lines)) == set(exp["labels"])
        return False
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


_AIRLEAK = {"Air leak test M/C 1", "Air leak test M/C 2", "Airleak test 3"}
_LASER = {"Laser printer Case", "Laser printer Motor",
          "Laser printer Rotor", "Laser printer Stator"}

# Real phrases (GS E666): one row per phrase, no extra sentence.
_REAL = [
    ("airleak test 1", "TMS", {"kind": "one_or_many", "label": "Air leak test M/C 1", "labels": _AIRLEAK}),
    ("máy airleak test 1", "TMS", {"kind": "one_or_many", "label": "Air leak test M/C 1", "labels": _AIRLEAK}),
    ("may plasma 1", "TMS", _many(["Plasma cleaning M/C"])),
    ("máy plasma 1", "TMS", _many(["Plasma cleaning M/C"])),
    ("EOLE", "TMS", _none("EOL test machine")),
    ("EOLE 1", "TMS", _none("EOL test machine")),
    ("trạm EOLE", "TMS", _none("EOL test machine")),
    ("Laser Marking", "TMS", _many(_LASER)),
    ("trạm Laser Marking", "TMS", _many(_LASER)),
    ("Final", "TMS", _none()),
    ("final", "TMS", _none()),
    ("trạm final", "TMS", _none()),
    ("Core pressing B", "TMS", _none()),
    ("1 máy", "TMS", _none()),
    ("1 trạm", "TMS", _none()),
    ("trạm", "TMS", _none()),
    ("từng trạm", "TMS", _none()),
    ("các con bị lỗi rung", "TMS", _none()),
    ("Final", "DJVN", _many(["FINAL INSPECTION", "FINAL INSPECTION ASS B"])),
    ("final", "DJVN", _many(["FINAL INSPECTION", "FINAL INSPECTION ASS B"])),
    ("trạm final", "DJVN", _many(["FINAL INSPECTION", "FINAL INSPECTION ASS B"])),
    ("Core pressing B", "DJVN", _many(["Core pressing A", "Core pressing C", "Core Pressing D", "Core Pressing E"])),
    ("1 máy", "DJVN", _none()),
    ("1 trạm", "DJVN", _none()),
    ("trạm", "DJVN", _none()),
    ("từng trạm", "DJVN", _none()),
]

# Made-up phrases (vi/en/ko, written by hand): >= 2 cases per rule.
# Rare word matching one station; number selecting inside a numbered
# group; number/letter on no label; bare type word; a word shared by
# many labels; a typo. Korean is written with \u escapes.
_FAB = [
    ("bonding machine", "TMS", _one("Bonding machine")),
    ("magnetizing", "TMS", _one("Magnetizing")),
    ("Plasma cleaning", "TMS", _one("Plasma cleaning M/C")),
    ("Core pressing A", "DJVN", _one("Core pressing A")),
    ("Winding machine 1", "TMS", _one("Winding machine 1")),
    ("Winding machine 2", "TMS", _one("Winding machine 2")),
    ("Laser printer Motor 2", "TMS", _one("Laser printer Motor")),
    ("Laser printer Motor 3", "TMS", _one("Laser printer Motor")),
    ("Servo Pressing machine 3", "DJVN", _one("Servo Pressing machine")),
    ("Balance 2", "DJVN", _one("BALANCE 2")),
    ("Air leak test M/C 9", "TMS", _many(_AIRLEAK)),
    ("Winding machine 9", "TMS", _many(["Winding machine 1", "Winding machine 2"])),
    ("Insert grommet 9", "TMS", _many(["Insert Grommet", "Insert grommet and press cover"])),
    ("Balance 9", "DJVN", _many(["BALANCE 1", "BALANCE 2", "BALANCE 3", "BALANCE 4"])),
    ("Laser printer B", "TMS", _many(_LASER)),
    ("Air leak test M/C B", "TMS", _many(_AIRLEAK)),
    ("machine", "TMS", _none()),
    ("test", "TMS", _none()),
    ("M/C", "TMS", _none()),
    ("1 machine", "TMS", _none()),
    ("station", "TMS", _none()),
    ("Welding", "TMS", _many(["UVW Bus bar Welding", "Welding M/C"])),
    ("Weldnig machine", "TMS", _none("Welding M/C")),
    ("\ud50c\ub77c\uc988\ub9c8 \uba38\uc2e0 1", "TMS", _none()),
]

# No expectation yet (GS is asking the product owner): printed, not counted.
_SKIP = [("trạm hàn leadwire", "TMS")]


def _check(phrase, fac, exp):
    _COUNT[0] += 1
    kind, payload = dss._station_decision(_DMS[fac], phrase)
    ok = _matches(kind, payload, exp)
    print("%s | %s | %s | %s | %s" % (phrase, fac, _expect_text(exp),
                                       _current_text(kind, payload),
                                       "DAT" if ok else "DO"))
    if not ok:
        _FAILS.append((phrase, fac))
    return ok


def main():
    import logging
    logging.disable(logging.CRITICAL)
    print("phrase | factory | expected | current | DAT/DO")
    for phrase, fac, exp in _REAL + _FAB:
        _check(phrase, fac, exp)
    for phrase, fac in _SKIP:
        _SKIPPED[0] += 1
        kind, payload = dss._station_decision(_DMS[fac], phrase)
        print("%s | %s | CHO CHU SP | %s | -" % (phrase, fac, _current_text(kind, payload)))
    if _SKIPPED[0]:
        print("bo qua %d cum CHO CHU SP" % _SKIPPED[0])
    print("%s \u2014 %d loi / %d ca" % ("HONG" if _FAILS else "DAT", len(_FAILS), _COUNT[0]))
    return 1 if _FAILS else 0


if __name__ == "__main__":
    sys.exit(main())

