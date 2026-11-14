# -*- coding: utf-8 -*-
"""B58 echo (KHOAN-B58-ECHO-V1) — guard giu cau LLM khi moi so / ky / nam / ngay trong cau
chi nhac lai CAU HOI HIEN TAI (sau _fold, bo Cf), xet theo TUNG lan xuat hien.
Ky vong viet tay tu de-bai (#3256): cau hoi co "thang 11" + tra loi lap lai -> giu;
"Thang 11 co 13 dot" -> thay (13 khong co trong cau hoi); nam / ngay / en / ko tuong tu;
moc tuong lai mem + tro dong tu tuong lai van thay du co trong cau hoi; question None / rong -> thay.
Chay:  python tests/test_b58_echo_question.py   (tu thu muc Backend). Khong goi Groq / MES / DB.
"""
import io
import os
import re
import sys
import unicodedata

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


Q3256 = "Nội dung các đợt bảo trì của Core pressing B trong tháng 11 là gì?"
S3256 = "Hiện mình chưa hỗ trợ xem nội dung các đợt bảo trì của Core pressing B trong tháng 11."

GIU = [
    (Q3256, S3256, "vi"),
    ("Noi dung bao tri thang 11 la gi?", "Chua ho tro xem noi dung bao tri thang 11.", "vi"),
    ("Nội dung bảo trì tháng 11 năm 2026 là gì?",
     "Mình chưa hỗ trợ xem nội dung bảo trì tháng 11 năm 2026.", "vi"),
    ("Sản lượng năm 2026 là bao nhiêu?", "Mình chưa hỗ trợ xem sản lượng năm 2026.", "vi"),
    ("Dữ liệu ngày 13/11 thế nào?", "Mình chưa hỗ trợ xem dữ liệu ngày 13/11.", "vi"),
    ("11 đợt bảo trì trong tháng này có gì mới không?",
     "Trong tháng này có 11 đợt bảo trì.", "vi"),
    ("Ba line nào đang chạy?", "Mình chưa hỗ trợ xem ba line.", "vi"),
    ("Data through June2024?", "June2024 data is not supported yet.", "en"),
    ("PM content of Core pressing B in November?",
     "PM content for November is not supported yet.", "en"),
    ("11월 Core pressing B의 정비 내용은 무엇인가요?",
     "11월 정비 내용은 아직 지원하지 않습니다.", "ko"),
]
for q, s, loc in GIU:
    check("giu %r / %r" % (q, s), giu(q, s, loc), fr.guard_chat_reply(s, loc, q))

THAY = [
    (Q3256, "Tháng 11 có 13 đợt bảo trì.", "vi"),
    ("Nội dung các đợt bảo trì của Core pressing B là gì?", S3256, "vi"),
    ("Sản lượng năm 2026 là bao nhiêu?", "Mình chưa hỗ trợ xem sản lượng năm 2025.", "vi"),
    ("Dữ liệu ngày 13/11 thế nào?", "Mình chưa hỗ trợ xem dữ liệu ngày 14/11.", "vi"),
    ("PM content of Core pressing B?", "PM content for November is not supported yet.", "en"),
    ("10월 정비 내용은 무엇인가요?", "11월 정비 내용은 아직 지원하지 않습니다.", "ko"),
    ("Tuần sau có dữ liệu không?", "Dữ liệu sẽ được cập nhật vào tuần sau.", "vi"),
    ("Nội dung bảo trì tháng 11 là gì?",
     "Mình chưa hỗ trợ xem nội dung bảo trì tháng 11, dữ liệu sẽ cập nhật vào ngày mai.", "vi"),
    # S2 review: a new number that is a substring of a question number is not an echo.
    (Q3256, "Hiện mình chưa hỗ trợ xem nội dung các đợt bảo trì của Core pressing B trong tháng 1.", "vi"),
    ("Có 13 đợt bảo trì của Core pressing B không?", "Có 3 đợt bảo trì.", "vi"),
    ("11월 Core pressing B 보전 작업 내용은 뭐예요?", "1월 Core pressing B 보전 작업 내용은 아직 지원하지 않습니다.", "ko"),
]
for q, s, loc in THAY:
    check("thay %r / %r" % (q, s), thay(q, s, loc), fr.guard_chat_reply(s, loc, q))

# Question None / rong -> hanh vi cu (thay).
for q, s, loc in GIU:
    check("khong cau hoi thi thay %r" % s, fr.guard_chat_reply(s, loc) == fr._FIXED[loc])
    check("cau hoi rong thi thay %r" % s, fr.guard_chat_reply(s, loc, "") == fr._FIXED[loc])


# ------------------------------------------------------------------ dot bien
def mutant_detected(name, apply, undo, probe):
    apply()
    try:
        ok = probe()
    finally:
        undo()
    check("dot bien '%s' bi bat" % name, not ok)


def _strip_cf_folded(text):
    return "".join(" " if unicodedata.category(ch) == "Cf" else ch for ch in fr._fold(text))


def _numbers_echo(reply, question, fold_question=True, first_only=False, history=None):
    t = _strip_cf_folded(reply)
    q = _strip_cf_folded(history if history is not None else question) if fold_question else question
    bare = fr._CODE_TOKEN.sub(" ", t)
    bare = fr._LIST_NUM.sub(" ", bare)
    for rx, src in ((fr._OUT_PERIOD, t), (fr._OUT_WORDNUM, t), (fr._OUT_YEAR, bare),
                    (fr._OUT_YEAR_GLUED, t), (fr._OUT_DATE, bare)):
        for m in rx.finditer(src):
            if m.group(0).strip() not in q:
                return False
            if first_only:
                return True
    for dm in re.finditer(r"\d+", bare):
        prev = re.findall(r"[^\W\d_]+", bare[:dm.start()])
        nxt = re.findall(r"[^\W\d_]+", bare[dm.end():])
        cands = []
        if prev:
            cands.append(prev[-1] + " " + dm.group(0))
        if nxt:
            cands.append(dm.group(0) + " " + nxt[0])
        if not cands:
            cands.append(dm.group(0))
        if not any(c in q for c in cands):
            return False
        if first_only:
            return True
    return True


real_numbers = getattr(fr, "_only_echoes_question_numbers", None)


def _set_numbers(fn):
    setattr(fr, "_only_echoes_question_numbers", fn)


def _restore_numbers():
    if real_numbers is None:
        delattr(fr, "_only_echoes_question_numbers")
    else:
        setattr(fr, "_only_echoes_question_numbers", real_numbers)


mutant_detected("mien tru theo ly do dau tien",
                 lambda: _set_numbers(lambda r, q: _numbers_echo(r, q, first_only=True)),
                 _restore_numbers,
                 lambda: fr.guard_chat_reply("Tháng 11 có 13 đợt bảo trì.", "vi", Q3256) == fr._FIXED["vi"])
mutant_detected("so khop khong _fold",
                 lambda: _set_numbers(lambda r, q: _numbers_echo(r, q, fold_question=False)),
                 _restore_numbers,
                 lambda: fr.guard_chat_reply("Chua ho tro xem noi dung bao tri thang 11.", "vi",
                                              "Nội dung bảo trì tháng 11 là gì?") == "Chua ho tro xem noi dung bao tri thang 11.")
mutant_detected("lay lich su phien thay cau hoi hien tai",
                 lambda: _set_numbers(lambda r, q: _numbers_echo(r, q, history=Q3256)),
                 _restore_numbers,
                 lambda: fr.guard_chat_reply(S3256, "vi",
                                              "Nội dung các đợt bảo trì của Core pressing B là gì?") == fr._FIXED["vi"])

print("%d/%d ca dung" % (total - fails, total))
print("DAT — 0 loi" if fails == 0 else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
