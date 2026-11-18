# -*- coding: utf-8 -*-
"""Latin|Hangul token split in _drop_fabricated_ticket_spans (KHOAN-KO-TACH-TOKEN-LATIN-HAN-V1, GS E429).

Bug (E84): a Latin machine name with a Hangul particle glued to it was dropped as fabricated.
_chuan folds NFKD, which decomposes a Hangul syllable into jamo with no space, so the
question token was 'printer' + the jamo of 'reul' while the span was ('printer',):
_contains_tokens never matched, the drop popped equipment, added missing 'may', and Sun
asked back for the machine the user had already stated. The fix splits _toks at a
Latin-letter/digit | Hangul script boundary (code points only, no particle list, no regex
on the raw sentence); only boundaries are added, tokens are never merged, and the question
and the span go through the same split.

Groups: (A) the 6 error sentences from the ticket; (B) other kept shapes (pure Hangul
name, hyphenated name + particle, name + neun); (C) vi/en canaries; (D) fabricated
mutations that must still drop (E296 stays intact); (E) the pre-existing sub-token /
prefix leak ('Solder' for 'Solder Printer 2') is PINNED as kept, not fixed here --
pre-existing, tracked separately; (F) B98 time regression (9h30 + kkaji kept, fabricated
9h still dropped). Korean sentences use \\u escapes (BAI 59).

0 LLM / 0 MES: planner-only imports. Run: python tests/test_drop_fabricated_latin_hangul.py
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.planner import tool_selector as ts  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def ticket_with_frame(frame, args=None, missing=None):
    t = {"kind": "data", "tool": "dem_serial", "entity": "serial_count",
         "args": dict({"factory": "FAC01"}, **(args or {})), "missing": list(missing or []), "khung": frame}
    return t


def drop(question, may, tg=None):
    fr = {"doi_tuong": [{"nguyen_van": may, "loai": "may"}]}
    if tg is not None:
        fr["thoi_gian"] = tg
    tk = ticket_with_frame(fr, args={"equipment": "EQ"}, missing=[])
    return ts._drop_fabricated_ticket_spans(tk, tk, question, {})


# A. The 6 error sentences: Latin machine + Hangul particle, kept, no ask-back.
KO_PASS = " \ud1b5\uacfc\ud55c \uc2dc\ub9ac\uc5bc \uba87 \uac1c\uc57c"  # " tonggwahan sireol myeot gaeya"
for _label, _q, _may in [
    ("ko Solder Printer + reul", "Solder Printer\ub97c" + KO_PASS, "Solder Printer"),
    ("ko Solder Printer + eul", "Solder Printer\uc744" + KO_PASS, "Solder Printer"),
    ("ko Solder Printer + eseo", "Solder Printer\uc5d0\uc11c" + KO_PASS, "Solder Printer"),
    ("ko Camera Tester 2 + reul", "Camera Tester 2\ub97c" + KO_PASS, "Camera Tester 2"),
    ("ko Camera Tester 2 + i", "Camera Tester 2\uc774" + KO_PASS, "Camera Tester 2"),
    ("ko EOLE 1 + eseo", "EOLE 1\uc5d0\uc11c" + KO_PASS, "EOLE 1"),
]:
    _rp = drop(_q, _may)
    check(_label + " keeps equipment", (_rp.get("args") or {}).get("equipment") == "EQ", _rp.get("args"))
    check(_label + " asks nothing back", (_rp.get("missing") or []) == [], _rp.get("missing"))

# B. Other kept shapes.
_rp = drop("\uc624\ub298 \ud50c\ub77c\uc988\ub9c8 1\ud638\uae30 \uc2dc\ub9ac\uc5bc \uba87 \uac1c",
           "\ud50c\ub77c\uc988\ub9c8 1\ud638\uae30")
check("ko pure Hangul name keeps equipment", (_rp.get("args") or {}).get("equipment") == "EQ", _rp.get("args"))
_rp = drop("Solder-Printer\ub97c" + KO_PASS, "Solder-Printer")
check("ko hyphenated name + particle keeps equipment", (_rp.get("args") or {}).get("equipment") == "EQ", _rp.get("args"))
_rp = drop("Solder Printer\ub294" + KO_PASS, "Solder Printer")
check("ko name + neun keeps equipment", (_rp.get("args") or {}).get("equipment") == "EQ", _rp.get("args"))

# C. Canaries: vi/en names with no Hangul around them still keep.
for _label, _q, _may in [
    ("vi Solder Printer", "bao nhi\u00eau serial qua m\u00e1y Solder Printer h\u00f4m nay", "Solder Printer"),
    ("en Solder Printer", "how many serials passed Solder Printer today", "Solder Printer"),
    ("en EOLE 1", "how many serials passed EOLE 1 today", "EOLE 1"),
]:
    _rp = drop(_q, _may)
    check(_label + " keeps equipment", (_rp.get("args") or {}).get("equipment") == "EQ", _rp.get("args"))

# D. E296 anti-fabrication is intact: a machine the question never stated still drops.
for _label, _q, _may in [
    ("ko other machine", "Solder Printer\ub97c" + KO_PASS, "Camera Tester 2"),
    ("ko longer name", "Solder Printer\ub97c" + KO_PASS, "Solder Printer 2"),
    ("ko no name at all", "\uc624\ub298 \uc2dc\ub9ac\uc5bc \uba87 \uac1c", "plasma 9"),
]:
    _rp = drop(_q, _may)
    check(_label + " asks back for may", "may" in (_rp.get("missing") or []), _rp.get("missing"))
    check(_label + " drops equipment", "equipment" not in (_rp.get("args") or {}), _rp.get("args"))

# E. Prefix pin (pre-existing, tracked separately): a sub-token of a longer stated name
# is kept by the one-way containment check today; this round does not change that.
_rp = drop("Solder Printer 2\ub97c" + KO_PASS, "Solder")
check("prefix pin keeps equipment", (_rp.get("args") or {}).get("equipment") == "EQ", _rp.get("args"))

# F. B98 time regression: a glued hour mark + particle is kept, a fabricated mark drops.
_tg_keep = {"kieu": "trong_ngay", "nguyen_van": "9h30\uae4c\uc9c0",
            "gio_bat_dau_nguyen_van": "9h30", "gio_ket_thuc_nguyen_van": ""}
_rp = drop("\uc624\ub298 9h30\uae4c\uc9c0 EOLE 1 \uc2dc\ub9ac\uc5bc \uba87 \uac1c", "EOLE 1", _tg_keep)
check("time 9h30 + kkaji asks nothing back", not (_rp.get("time_result") or {}).get("hoi_lai"), _rp.get("time_result"))
check("time 9h30 + kkaji keeps span in frame", "thoi_gian" in (_rp.get("khung") or {}), _rp.get("khung"))
_tg_fab = {"kieu": "trong_ngay", "nguyen_van": "8h-10h h\u00f4m nay",
           "gio_bat_dau_nguyen_van": "8h", "gio_ket_thuc_nguyen_van": "9h"}
_rp = drop("bao nhi\u00eau serial qua m\u00e1y EOLE 1 8h-10h h\u00f4m nay", "EOLE 1", _tg_fab)
check("time fabricated 9h asks back for time", (_rp.get("time_result") or {}).get("hoi_lai") == "khong_ro", _rp.get("time_result"))
check("time fabricated 9h drops span from frame", "thoi_gian" not in (_rp.get("khung") or {}), _rp.get("khung"))
check("time fabricated 9h keeps stated machine", (_rp.get("args") or {}).get("equipment") == "EQ", _rp.get("args"))

# Rule path end to end: the ticket frame reaches _drop through _rule_tool_params
# (reconcile + drop) and the stated machine survives there too.
_tk = ticket_with_frame({"doi_tuong": [{"nguyen_van": "Solder Printer", "loai": "may"}]},
                        args={"equipment": "EQ"}, missing=[])
_rp = ts._rule_tool_params(_tk, "Solder Printer\ub97c" + KO_PASS, {})
check("rule path keeps Solder Printer equipment", (_rp.get("args") or {}).get("equipment") == "EQ", _rp.get("args"))

print(("DAT" if fails == 0 else "HONG") + " - %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)

