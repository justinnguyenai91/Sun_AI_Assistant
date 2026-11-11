# -*- coding: utf-8 -*-
"""E138 B58 (H-1 = a) — guard giu cau LLM khi moc tuong doi chi nhac lai cau hoi.
Ky vong viet tay tu de-bai: cau hoi co "hom qua" + tra loi "chua co du lieu ve viec do
hom qua" -> giu; cau hoi khong moc + "du lieu cap nhat toi hom qua" -> thay; "OEE la gi?"
+ giai thich khong so -> giu; "du lieu toi thang 6/2024" -> thay; en/ko tuong ung.
Chay:  python tests/test_e138b58_giu_moc.py   (tu thu muc Backend).
"""
import io
import os
import sys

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


GIU_MOC = [
    ("Hôm qua có dữ liệu gì mới không?", "Chưa có dữ liệu về việc đó hôm qua.", "vi"),
    ("Dữ liệu hôm qua thế nào?", "Dữ liệu hôm qua chưa có.", "vi"),
    ("Hom qua co du lieu gi khong?", "Chua co du lieu ve viec do hom qua.", "vi"),
    ("Hôm qua và tuần trước có dữ liệu gì?", "Dữ liệu hôm qua và tuần trước đều chưa có.", "vi"),
    ("Was there any new data yesterday?", "There is no data about that yesterday.", "en"),
    ("How is the data today?", "The data for today is not available yet.", "en"),
    ("어제 데이터가 있나요?", "어제 그에 대한 데이터가 없습니다.", "ko"),
    ("오늘 데이터는 어때요?", "오늘 데이터는 아직 없습니다.", "ko"),
]
for q, s, loc in GIU_MOC:
    check("giu (moc) %r / %r" % (q, s), fr._has_unsourced_fact(s) == "moc_tuong_doi" and giu(q, s, loc), fr._has_unsourced_fact(s))

GIU_SACH = [
    ("OEE là gì?", "OEE là chỉ số đo hiệu suất thiết bị tổng thể.", "vi"),
    ("What is OEE?", "OEE measures overall equipment effectiveness.", "en"),
    ("OEE가 뭐예요?", "OEE는 설비 종합 효율을 나타내는 지표입니다.", "ko"),
]
for q, s, loc in GIU_SACH:
    check("giu (giai thich) %r" % s, fr._has_unsourced_fact(s) is None and giu(q, s, loc))

THAY = [
    ("Dữ liệu mới nhất thế nào?", "Dữ liệu cập nhật tới hôm qua.", "vi"),
    ("Dữ liệu tới đâu rồi?", "Dữ liệu tới tháng 6/2024.", "vi"),
    ("Hôm qua có dữ liệu gì?", "Dữ liệu tới tháng 6/2024, hôm qua chưa có.", "vi"),
    ("Tuần sau có dữ liệu không?", "Dữ liệu sẽ được cập nhật vào tuần sau.", "vi"),
    ("Mai có dữ liệu không?", "Dữ liệu sẽ cập nhật vào ngày mai.", "vi"),
    ("Hôm qua có dữ liệu gì?", "Dữ liệu hôm qua và tháng trước đều chưa có.", "vi"),
    ("Hôm qua có dữ liệu gì?", "Dữ liệu hôm qua chưa có, mai mình sẽ kiểm tra lại.", "vi"),
    ("How fresh is the data?", "Data up to yesterday.", "en"),
    ("Will there be data next week?", "Data will be updated next week.", "en"),
    ("데이터가 얼마나 최신인가요?", "데이터는 어제까지 업데이트되었습니다.", "ko"),
    ("다음 주에 데이터가 있나요?", "데이터는 다음 주에 업데이트됩니다.", "ko"),
]
for q, s, loc in THAY:
    check("thay %r / %r" % (q, s), thay(q, s, loc), fr.guard_chat_reply(s, loc, q))

# Khong co cau hoi -> khong mien: cac cau giu o tren phai bi thay.
for q, s, loc in GIU_MOC:
    check("khong cau hoi thi thay %r" % s, fr.guard_chat_reply(s, loc) == fr._FIXED[loc])
    check("cau hoi rong thi thay %r" % s, fr.guard_chat_reply(s, loc, "") == fr._FIXED[loc])

real_guard = fr.guard_chat_reply
try:
    fr.guard_chat_reply = lambda r, l, q=None: real_guard(r, l)
    caught = all(fr.guard_chat_reply(s, loc, q) == fr._FIXED[loc] for q, s, loc in GIU_MOC)
finally:
    fr.guard_chat_reply = real_guard
check("dot bien bo dieu kien (i) bi bat", caught)

print("%d/%d ca dung" % (total - fails, total))
print("DAT — 0 loi" if fails == 0 else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)

