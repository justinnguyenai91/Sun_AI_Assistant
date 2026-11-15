# -*- coding: utf-8 -*-
"""Korean empty-result labels (KHOAN-KO-NHAN-RONG-V1).

Bug: the empty-result entity labels lived in app.py as local (vi, en) pairs and
were picked with khung_tra_loi.chon_cap, so the Korean locale silently fell
back to the English label (an empty defect answer printed the English word
'defects' inside a Korean sentence, and the filter line did the same).

Fix pinned here: every label lives in khung_tra_loi as a (vi, en, ko) triple
under an empty_label_* key and app.py reads it through ktl.cau.

Checks, for every entity (event + data) x every empty-sentence form
(rong_su_kien / rong_du_lieu / rong_chua_den) x vi/en/ko, plus the filter line:
  - vi/en labels are byte-identical to the root pairs (299105cc);
  - the ko label carries no Latin word of 3+ letters, except the proper names
    TMS / OEE, and the full ko sentence carries none either;
  - a missing ko entry must fail loudly (no silent English fallback).

Run: python tests/test_ko_empty_labels.py (from Backend)
"""
import os
import re
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
for k, v in (("BACKEND", "groq"), ("API_KEYS", "x"), ("RATE_LIMIT", "10"), ("ALLOW_ORIGINS", "x"), ("PORT", "1"),
             ("GROQ_API_KEY", ""), ("MES_BASE_URL", "http://127.0.0.1:9")):
    os.environ.setdefault(k, v)

from app.ai import khung_tra_loi as ktl  # noqa: E402
from app import app as appmod  # noqa: E402

fails = 0
total = 0


def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, ("| %s" % (info,))[:300] if info != "" else "")


# Expected labels, written from the brief: vi/en are the root (299105cc) pairs,
# kept byte for byte; ko uses the Korean terms already used in khung_tra_loi
# (defect, downtime, maintenance, inspection, goods receipt/issue, output).
EXPECTED = {
    "loss_time": ("loss time (thời gian dừng máy)", "downtime (loss time)", "설비 정지 시간"),
    "defect": ("lỗi", "defects", "불량"),
    "maintenance": ("lượt bảo trì", "maintenance records", "보전"),
    "inspection": ("phiếu kiểm tra chất lượng", "inspection records", "품질 검사"),
    "goods_receipt": ("phiếu nhập kho", "goods receipts", "입고"),
    "goods_issue": ("phiếu xuất kho", "goods issues", "출고"),
    "production": ("dữ liệu sản lượng", "production data", "생산량 데이터"),
    "oee": ("dữ liệu OEE", "OEE data", "OEE 데이터"),
}
FORMS = ("rong_su_kien", "rong_du_lieu", "rong_chua_den")
ALLOWED_LATIN = {"TMS", "OEE"}  # factory code / metric name, not label words
LATIN_WORD = re.compile(r"[A-Za-z]{3,}")
HANGUL = re.compile(r"[가-힣]")


def latin_words(text):
    return [w for w in LATIN_WORD.findall(text) if w not in ALLOWED_LATIN]


def lab(entity, locale):
    fn = getattr(appmod, "_entity_label", None)
    return fn(entity, locale) if fn else None


def plan(entity, frm, to):
    return {"entity": entity, "filters": {"factoryCode": "TMS", "from": frm, "to": to}}


def main():
    # ---- 1. label level: exact triple per entity, through the app lookup
    for entity, want in EXPECTED.items():
        for locale, idx in (("vi", 0), ("en", 1), ("ko", 2)):
            got = lab(entity, locale)
            check("%s label %s == expected" % (entity, locale), got == want[idx], got)
        ko_label = lab(entity, "ko")
        check("%s ko label has Hangul and no Latin word" % entity,
              bool(ko_label) and bool(HANGUL.search(ko_label)) and not latin_words(ko_label), ko_label)
    check("unknown entity has no label", lab("no_such_entity", "ko") is None)

    # ---- 2. catalog level: every empty_label_* entry is a full triple whose
    # ko slot is real Korean text (deleting it must not fall back silently)
    keys = [k for k in ktl._CAU if k.startswith("empty_label_")]
    check("catalog holds one empty_label_* key per entity (%d)" % len(keys), len(keys) == len(EXPECTED), keys)
    for key in keys:
        triple = ktl._CAU[key]
        check("%s is a (vi, en, ko) triple" % key,
              isinstance(triple, tuple) and len(triple) == 3 and all(isinstance(x, str) and x.strip() for x in triple),
              triple)
        check("%s ko slot is Korean, not the English label" % key,
              bool(HANGUL.search(triple[2])) and triple[2] != triple[1] and not latin_words(triple[2]), triple)
        for locale in ("vi", "en", "ko"):
            try:
                ktl.cau(key, locale)
                ok = True
            except Exception:  # noqa: BLE001 - a missing slot must surface here
                ok = False
            check("%s renders in %s" % (key, locale), ok)

    # ---- 3. sentence level: every entity x every form x every locale
    for entity, want in EXPECTED.items():
        for form in FORMS:
            for locale, idx in (("vi", 0), ("en", 1), ("ko", 2)):
                label = lab(entity, locale)
                if form == "rong_chua_den":
                    period = {"vi": "tháng 1/2027", "en": "in 01/2027", "ko": "2027년 1월"}[locale]
                    text = ktl.cau(form, locale, ky=period, nhan=label, noi="")
                else:
                    text = ktl.cau(form, locale, nhan=label, noi="", luc="")
                check("%s %s %s carries its label" % (entity, form, locale), want[idx] in text, text)
                if locale == "ko":
                    check("%s %s ko has no Latin label word" % (entity, form),
                          not latin_words(text), text)

    # ---- 4. end to end through _empty_result_message (core + filter line):
    # past period -> event form for event entities, data form for data ones;
    # future period -> not-yet form for all.
    for entity, want in EXPECTED.items():
        for frm, to in (("2026-09-01", "2026-09-30"), ("2027-01-01", "2027-01-31")):
            msg_ko = appmod._empty_result_message(plan(entity, frm, to), "ko")
            check("%s %s..%s ko message has no Latin label word" % (entity, frm, to),
                  not latin_words(msg_ko), msg_ko)
            check("%s %s..%s ko message carries the ko label" % (entity, frm, to),
                  want[2] in msg_ko, msg_ko)
            for locale, idx in (("vi", 0), ("en", 1)):
                msg = appmod._empty_result_message(plan(entity, frm, to), locale)
                check("%s %s..%s %s message carries the root label" % (entity, frm, to, locale),
                      want[idx] in msg, msg)
        line_ko = appmod._dong_bo_loc(plan(entity, "2026-09-01", "2026-09-30"), "ko")
        check("%s filter line ko names the ko label as the metric" % entity,
              ("지표: " + want[2]) in line_ko and not latin_words(line_ko), line_ko)

    # ---- 5. the reported case: an empty defect answer in Korean is fully
    # Korean (root printed the English 'defects' inside the Korean sentence)
    msg = appmod._empty_result_message(plan("defect", "2026-09-01", "2026-09-30"), "ko")
    check("empty defect ko sentence is the Korean no-records sentence",
          "**불량 기록이 없습니다**" in msg, msg)
    check("empty defect ko sentence has no English 'defects'", "defects" not in msg, msg)

    # ---- 6. frame line (B98) also uses the Korean label, not the English one
    frame = appmod._khung_tu_ke_hoach(plan("defect", "2026-09-01", "2026-09-30"), "ko")
    check("frame line ko exists and carries the ko label",
          isinstance(frame, str) and "불량" in frame and "defects" not in frame, frame)

    # ---- 8. frame line (V2): every entity x vi/en/ko names the bare metric.
    # The frame label is the empty label trimmed of its generic data word:
    # vi drops the data prefix, en drops the data suffix, ko drops the data
    # suffix word (production and oee are the only entities whose empty label
    # carries that word). Expected values below are written from the brief;
    # the frame builder capitalizes the first letter of the metric.
    FRAME_EXPECTED = {
        "loss_time": ("Loss time (thời gian dừng máy)", "Downtime (loss time)", "설비 정지 시간"),
        "defect": ("Lỗi", "Defects", "불량"),
        "maintenance": ("Lượt bảo trì", "Maintenance records", "보전"),
        "inspection": ("Phiếu kiểm tra chất lượng", "Inspection records", "품질 검사"),
        "goods_receipt": ("Phiếu nhập kho", "Goods receipts", "입고"),
        "goods_issue": ("Phiếu xuất kho", "Goods issues", "출고"),
        "production": ("Sản lượng", "Production", "생산량"),
        "oee": ("OEE", "OEE", "OEE"),
    }
    for entity, want in FRAME_EXPECTED.items():
        for locale, idx in (("vi", 0), ("en", 1), ("ko", 2)):
            frame = appmod._khung_tu_ke_hoach(plan(entity, "2026-09-01", "2026-09-30"), locale)
            check("%s frame %s opens with the bare metric" % (entity, locale),
                  isinstance(frame, str) and frame.startswith("**%s** · TMS · " % want[idx]), frame)
        frame_ko = appmod._khung_tu_ke_hoach(plan(entity, "2026-09-01", "2026-09-30"), "ko")
        check("%s frame ko has no Latin label word" % entity,
              isinstance(frame_ko, str) and not latin_words(frame_ko), frame_ko)
        check("%s frame ko has no data suffix word" % entity,
              isinstance(frame_ko, str) and " 데이터" not in frame_ko, frame_ko)

    # ---- 9. frame line of the special tools (serial_count / trace): these are
    # frame-only labels, so they follow the same rule — ko gets its own label,
    # vi/en keep the exact root wording (the frame builder capitalizes it).
    SPECIAL_FRAME_EXPECTED = {
        "serial_count": ("Số serial", "Serial count", "시리얼 수"),
        "trace": ("Truy vết", "Trace", "추적"),
    }
    for entity, want in SPECIAL_FRAME_EXPECTED.items():
        for locale, idx in (("vi", 0), ("en", 1), ("ko", 2)):
            frame = appmod._khung_tu_ke_hoach(plan(entity, "2026-09-01", "2026-09-30"), locale)
            check("%s frame %s opens with its label" % (entity, locale),
                  isinstance(frame, str) and frame.startswith("**%s** · TMS · " % want[idx]), frame)
        frame_ko = appmod._khung_tu_ke_hoach(plan(entity, "2026-09-01", "2026-09-30"), "ko")
        check("%s frame ko has no Latin label word" % entity,
              isinstance(frame_ko, str) and not latin_words(frame_ko), frame_ko)

    # ---- 7. source guard: the local (vi, en) pairs are gone from app.py
    src = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()
    check("app.py no longer defines the local (vi, en) label pairs",
          "_EVENT_ENTITY_LABELS" not in src and "_DATA_ENTITY_LABELS" not in src)

    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
