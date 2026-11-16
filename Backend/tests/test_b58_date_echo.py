# -*- coding: utf-8 -*-
"""B58 date echo (KHOAN-B58-0610-V1) — guard giu cau LLM khi ngay/thang trong cau
chi nhac lai ngay cua CAU HOI HIEN TAI theo GIA TRI, khong theo chuoi:
"6/10" == "06/10" == "6/10/2026" == "ngay 6 thang 10" == "2026-10-06" (+ gio)
== "October 6" == "10\uc6d4 6\uc77c"; "hom qua" trong cau hoi == ngay cu the cua hom qua.
Ky vong viet tay tu de-bai: so moi that su (1234 dong, ty le %) van bi thay;
ngay khac (7/10, nam khac) van bi thay; thang khac van bi thay; ngay cu the
khong mien thang chi neu thang (cau hoi chi co thang thi ngay moi la so moi).
Chay:  python tests/test_b58_date_echo.py   (tu thu muc Backend). Khong goi Groq / MES / DB.
"""
import io
import os
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.services import data_freshness as fr  # noqa: E402

total = 0
fails = 0


def check(name, cond, detail=None):
    global total, fails
    total += 1
    if not cond:
        fails += 1
        print("  SAI: %s%s" % (name, "" if detail is None else " -> %r" % (detail,)))


def giu(q, s, loc):
    return fr.guard_chat_reply(s, loc, q) == s


def thay(q, s, loc):
    return fr.guard_chat_reply(s, loc, q) == fr._FIXED[loc]


Q = "Batchjob hom qua ko nap kho ngay 6/10 a"
Q3 = "Batchjob ko nap kho ngay 6/10 a"
QEN = "Batch job yesterday did not load the warehouse for 6/10?"
QKO = "\uc5b4\uc81c \ubc30\uce58\uc7a1\uc774 6/10 \ucc3d\uace0 \uc801\uc7ac\ub97c \uc548 \ud588\uc5b4\uc694?"

GIU = [
    (Q, "Minh chua ho tro xem batchjob hom qua khong nap kho ngay 6/10.", "vi"),
    (Q, "Minh chua ho tro xem batchjob hom qua khong nap kho ngay 06/10.", "vi"),
    (Q, "Minh chua ho tro xem batchjob hom qua khong nap kho ngay 6/10/2026.", "vi"),
    (Q, "Minh chua ho tro xem batchjob hom qua khong nap kho ngay 6 thang 10.", "vi"),
    (Q, "Minh chua ho tro xem batchjob hom qua khong nap kho ngay 6 thang 10 nam 2026.", "vi"),
    (Q, "Minh chua ho tro xem batchjob hom qua khong nap kho ngay 2026-10-06.", "vi"),
    (Q, "Minh chua ho tro xem batchjob hom qua khong nap kho ngay 2026-10-06 14:30.", "vi"),
    (Q, "Minh chua ho tro xem batchjob hom qua khong nap kho ngay 2026-10-06T14:30:00.", "vi"),
    (QEN, "Batch job support for October 6 is not available yet.", "en"),
    (QEN, "Batch job support for 6 October is not available yet.", "en"),
    (QEN, "Batch job support for October 6, 2026 is not available yet.", "en"),
    (QKO, "10\uc6d4 6\uc77c \ubc30\uce58\uc7a1 \uc801\uc7ac\ub294 \uc544\uc9c1 \uc9c0\uc6d0\ud558\uc9c0 \uc54a\uc2b5\ub2c8\ub2e4.", "ko"),
    ("Noi dung bao tri thang 10 la gi?", "Chua ho tro xem noi dung bao tri thang 10.", "vi"),
    ("PM content in October?", "PM content for October is not supported yet.", "en"),
    ("PM content in October?", "Chua ho tro xem noi dung bao tri thang 10.", "vi"),
    ("10\uc6d4 \uc815\ube44 \ub0b4\uc6a9\uc740 \ubb34\uc5c7\uc778\uac00\uc694?", "Chua ho tro xem noi dung bao tri thang 10.", "vi"),
]
for q, s, loc in GIU:
    check("giu %r / %r" % (q, s), giu(q, s, loc), fr.guard_chat_reply(s, loc, q))

# "hom qua" trong cau hoi == ngay cu the cua hom qua (tinh theo gio VN luc chay;
# tu tinh, khong dung ham moi cua patch, de test chay duoc ca tren goc).
from app.adapters import dw_reader as _dw  # noqa: E402
try:
    _TODAY = datetime.now(_dw.VN_TZ).date()
except Exception:
    _TODAY = date.today()
_YDAY = _TODAY - timedelta(days=1)
check("giu hom qua -> ngay cu the",
      giu("Batchjob hom qua ko nap kho a",
          "Minh chua ho tro xem batchjob hom qua khong nap kho ngay %d/%d." % (_YDAY.day, _YDAY.month), "vi"))
check("giu hom nay -> ngay cu the",
      giu("Batchjob hom nay ko nap kho a",
          "Minh chua ho tro xem batchjob hom nay khong nap kho ngay %d/%d." % (_TODAY.day, _TODAY.month), "vi"))
THAY = [
    (Q, "Minh chua ho tro xem batchjob ngay 6/10, da nap 1234 dong.", "vi"),
    (Q, "Minh chua ho tro xem batchjob ngay 6/10, ty le 5%.", "vi"),
    (Q3, "Minh chua ho tro xem batchjob khong nap kho ngay 7/10.", "vi"),
    (Q, "Minh chua ho tro xem batchjob hom qua khong nap kho ngay 6/10/2025.", "vi"),
    (Q, "Minh chua ho tro xem batchjob hom qua khong nap kho ngay 2025-10-06.", "vi"),
    ("Noi dung bao tri thang 10 la gi?", "Chua ho tro xem noi dung bao tri thang 11.", "vi"),
    ("PM content in October?", "PM content for November is not supported yet.", "en"),
    ("Noi dung bao tri thang 10 la gi?",
     "Chua ho tro xem noi dung bao tri ngay 6 thang 10.", "vi"),
    ("Co 123 dot bao tri khong?", "Co 12 dot bao tri.", "vi"),
    ("N\u1ed9i dung b\u1ea3o tr\u00ec th\u00e1ng 11 l\u00e0 g\u00ec?", "Chua ho tro xem noi dung bao tri thang 1.", "vi"),
]
for q, s, loc in THAY:
    check("thay %r / %r" % (q, s), thay(q, s, loc), fr.guard_chat_reply(s, loc, q))

# Nam thieu suy theo qua khu gan nhat: hoi 6/10 vao 01/09/2026 la 06/10/2025.
# Tren goc ham noi bo chi nhan 2 doi so -> ghi loi thay vi crash (de bang goc do).
import inspect as _inspect
if len(_inspect.signature(fr._only_echoes_question_numbers).parameters) >= 3:
    check("nam thieu 01/09 -> 2025 giu",
          fr._only_echoes_question_numbers("Minh chua ho tro xem batchjob ngay 6/10/2025.", Q, date(2026, 9, 1)))
    check("nam thieu 01/09 -> 2026 thay",
          not fr._only_echoes_question_numbers("Minh chua ho tro xem batchjob ngay 6/10/2026.", Q, date(2026, 9, 1)))
    check("nam thieu 15/11 -> 2026 giu",
          fr._only_echoes_question_numbers("Minh chua ho tro xem batchjob ngay 6/10/2026.", Q, date(2026, 11, 15)))
else:
    check("nam thieu 01/09 -> 2025 giu (can tham so today cua patch)", False)
    check("nam thieu 01/09 -> 2026 thay (can tham so today cua patch)", False)
    check("nam thieu 15/11 -> 2026 giu (can tham so today cua patch)", False)

# Khong cau hoi thi thay nhu cu.
for q, s, loc in GIU[:3]:
    check("khong cau hoi thi thay %r" % s, fr.guard_chat_reply(s, loc) == fr._FIXED[loc])


# Forms added in the shared time centre (KHOAN-B58-THOIGIAN-V1): EN
# abbreviations / reversed order, VI reversed order, YYYY/MM/DD, KO with a
# year, and an accented Vietnamese reply (the guard folds both the question
# and the reply before reading values through the same centre function).
GIU2 = [
    (QEN, "Batch job support for Oct 6 is not available yet.", "en"),
    (QEN, "Batch job support for 6 Oct is not available yet.", "en"),
    (QEN, "Batch job support for October 6th is not available yet.", "en"),
    (Q, "Minh chua ho tro xem batchjob hom qua khong nap kho ngay 2026/10/06.", "vi"),
    (Q, "Minh chua ho tro xem batchjob thang 10 ngay 6.", "vi"),
    (Q, "Mình chưa hỗ trợ xem batchjob hôm qua không nạp kho ngày 6 tháng 10.", "vi"),
    (QKO, "2026\ub144 10\uc6d4 6\uc77c \ubc30\uce58\uc7a1 \uc801\uc7ac\ub294 \uc544\uc9c1 \uc9c0\uc6d0\ud558\uc9c0 \uc54a\uc2b5\ub2c8\ub2e4.", "ko"),
]
for q, s, loc in GIU2:
    check("giu2 %r / %r" % (q, s), giu(q, s, loc), fr.guard_chat_reply(s, loc, q))
THAY2 = [
    (QEN, "Batch job support for Oct 7 is not available yet.", "en"),
    (Q, "Minh chua ho tro xem batchjob ngay 2026/10/07.", "vi"),
]
for q, s, loc in THAY2:
    check("thay2 %r / %r" % (q, s), thay(q, s, loc), fr.guard_chat_reply(s, loc, q))

# ------------------------------------------------------------------ dot bien
def mutant_detected(name, apply, undo, probe):
    apply()
    try:
        ok = probe()
    finally:
        undo()
    check("dot bien '%s' bi bat" % name, not ok)


real_numbers = getattr(fr, "_only_echoes_question_numbers", None)


def _set_numbers(fn):
    setattr(fr, "_only_echoes_question_numbers", fn)


def _restore_numbers():
    if real_numbers is None:
        delattr(fr, "_only_echoes_question_numbers")
    else:
        setattr(fr, "_only_echoes_question_numbers", real_numbers)


def _string_only_numbers(reply, question):
    """Chi so chuoi nguyen van (khong so gia tri ngay): ban sao luat cu, gom ca
    vong so tran (vi _OUT_PERIOD khong khop 'thang 10': ranh gioi tu sau chu so don)."""
    import re as _re
    import unicodedata as _ud
    t = "".join(" " if _ud.category(ch) == "Cf" else ch for ch in fr._fold(reply))
    q = "".join(" " if _ud.category(ch) == "Cf" else ch for ch in fr._fold(question))
    stripped = fr._CODE_TOKEN.sub(" ", t)
    stripped = fr._LIST_NUM.sub(" ", stripped)
    found_any = False
    for rx, src in ((fr._OUT_PERIOD, t), (fr._OUT_WORDNUM, t), (fr._OUT_YEAR, stripped),
                    (fr._OUT_YEAR_GLUED, t), (fr._OUT_DATE, stripped)):
        for m in rx.finditer(src):
            found_any = True
            if fr._echoes_in(q, fr._widen_digits(src, m.start(), m.end()).strip()):
                continue
            return False
    covered = []
    for rx, src in ((fr._OUT_YEAR, stripped), (fr._OUT_DATE, stripped)):
        for m in rx.finditer(src):
            covered.append((m.start(), m.end()))
    tokens = [(m.group(0), m.start(), m.end()) for m in _re.finditer(r"[^\W\d_]+", stripped)]
    for dm in _re.finditer(r"\d+", stripped):
        if any(dm.start() >= cs and dm.end() <= ce for cs, ce in covered):
            continue
        found_any = True
        digit = dm.group(0)
        prev_word = None
        next_word = None
        for word, ws, we in tokens:
            if we <= dm.start():
                prev_word = word
            if ws >= dm.end() and next_word is None:
                next_word = word
        candidates = []
        if prev_word:
            candidates.append(prev_word + " " + digit)
            candidates.append(prev_word + digit)
        if next_word:
            candidates.append(digit + " " + next_word)
            candidates.append(digit + next_word)
        if not candidates:
            candidates.append(digit)
        if not any(fr._echoes_in(q, c) for c in candidates):
            return False
    return found_any


def _plain_substring_numbers(reply, question):
    """So khop chuoi con tran, khong ranh gioi chu so."""
    import re as _re
    import unicodedata as _ud
    t = "".join(" " if _ud.category(ch) == "Cf" else ch for ch in fr._fold(reply))
    q = "".join(" " if _ud.category(ch) == "Cf" else ch for ch in fr._fold(question))
    bare = fr._CODE_TOKEN.sub(" ", t)
    bare = fr._LIST_NUM.sub(" ", bare)
    for dm in _re.finditer(r"\d+", bare):
        if dm.group(0) in q:
            continue
        return False
    return True


mutant_detected("so sanh chuoi thay vi gia tri ngay",
                 lambda: _set_numbers(_string_only_numbers),
                 _restore_numbers,
                 lambda: giu(Q, "Minh chua ho tro xem batchjob hom qua khong nap kho ngay 6 thang 10.", "vi"))
mutant_detected("bo mien tru ngay",
                 lambda: _set_numbers(lambda r, q: False),
                 _restore_numbers,
                 lambda: giu(Q, "Minh chua ho tro xem batchjob hom qua khong nap kho ngay 6/10.", "vi"))
mutant_detected("mien moi ngay (ke ca ngay khac)",
                 lambda: _set_numbers(lambda r, q: True),
                 _restore_numbers,
                 lambda: thay(Q3, "Minh chua ho tro xem batchjob khong nap kho ngay 7/10.", "vi"))
mutant_detected("so khop khong ranh gioi chu so",
                 lambda: _set_numbers(_plain_substring_numbers),
                 _restore_numbers,
                 lambda: thay("Co 123 dot bao tri khong?", "Co 12 dot bao tri.", "vi"))

print("%d/%d ca dung" % (total - fails, total))
print("DAT \u2014 0 loi" if fails == 0 else "HONG \u2014 %d loi" % fails)
sys.exit(1 if fails else 0)
