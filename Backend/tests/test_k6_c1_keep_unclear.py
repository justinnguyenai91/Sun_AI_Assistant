# -*- coding: utf-8 -*-
"""KHOAN-K6-C1-GIU-KHONGRO-SUA-V1 (M4, GS E541 Q1): _khong_ro_giu_lai keeps
the ask-back only for a stated hour range.

A rejected frame keeps {"kieu": "khong_ro"} only when it states an hour
range (kind trong_ngay with both ends hour spans); any other rejected
frame drops its time entirely (design section 4), so the deterministic
text period answers instead of an ask-back. A foreign verbatim field
carrying a phrase rejects the whole frame (design 3.2 section 4.1);
an empty slot still drops silently (GS E502).

E721 (GS E721, Q19) supersedes the drop rule above for five cases below:
a named-date sub-frame and a bad hour span now ask back (khong_ro), and
a foreign verbatim field whose loss keeps the same detail now keeps the frame.

Hand-made fake tickets (no fixture copy). Korean is written with unicode
escapes. Run: PYTHONPATH=Backend python3 Backend/tests/test_k6_c1_keep_unclear.py.
0 LLM / MES / DB.
"""
import copy
import io
import logging
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false"})

logging.disable(logging.CRITICAL)

from app.planner import hieu_cau as hc  # noqa: E402

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("FAIL ", name, "->", repr(got)[:400])


def frame(sentence, time_frame, cum_phrase=None):
    frame_dict = {"loai_cau": "data", "chi_so": ["oee"]}
    if cum_phrase is not None:
        frame_dict["cum_ky_nguyen_van"] = cum_phrase
    frame_dict["thoi_gian"] = time_frame
    return hc.kiem_khung(copy.deepcopy({"kind": "data", "khung": frame_dict}), sentence)


def expect_keep_unclear(name, sentence, time_frame, cum_phrase=None):
    r = frame(sentence, time_frame, cum_phrase)
    check(name + ": frame still present", r is not None, r)
    if r is not None:
        check(name + ": KEEP khong_ro", (r.get("thoi_gian") or {}).get("kieu") == "khong_ro", r.get("thoi_gian"))


def expect_drop(name, sentence, time_frame, cum_phrase=None):
    r = frame(sentence, time_frame, cum_phrase)
    check(name + ": frame still present", r is not None, r)
    if r is not None:
        check(name + ": DROP thoi_gian", "thoi_gian" not in r, r.get("thoi_gian"))


def expect_keep(name, sentence, time_frame, kind, cum_phrase=None):
    r = frame(sentence, time_frame, cum_phrase)
    check(name, r is not None and (r.get("thoi_gian") or {}).get("kieu") == kind, r.get("thoi_gian") if r else None)


def expect_unclear_exact(name, sentence, time_frame, mong, cum_phrase=None):
    # E721 (a): the frame asks back as khong_ro (mong holds the exact frame).
    r = frame(sentence, time_frame, cum_phrase)
    check(name + ": frame still present", r is not None, r)
    if r is not None:
        check(name + ": KEEP khong_ro (E721 a)", r.get("thoi_gian") == mong, r.get("thoi_gian"))


def expect_keep_exact(name, sentence, time_frame, mong, cum_phrase=None):
    # E721 (b): the foreign verbatim field is dropped and the remaining frame
    # is kept at the same detail (mong holds the exact remaining frame).
    r = frame(sentence, time_frame, cum_phrase)
    check(name + ": frame still present", r is not None, r)
    if r is not None:
        check(name + ": KEEP frame (E721 b)", r.get("thoi_gian") == mong, r.get("thoi_gian"))


def calendar_period(verbatim, unit="thang", position="truoc", **extra):
    return dict({"kieu": "ky_lich", "nguyen_van": verbatim, "don_vi": unit, "vi_tri": position}, **extra)


ONE_ENDED_FRAME = {"kieu": "trong_ngay", "nguyen_van": "sáng giờ", "ngay": {"vi_tri": "nay"}, "bat_dau": "dau_ca",
         "ket_thuc": "bay_gio"}


# An hour range keeps its ask-back when the check rejects it (the foreign
# vi_tri field below is what rejects these frames; the spans stay hour spans).
expect_keep_unclear("KEEP vi hour range", "sản lượng từ 2 giờ chiều đến 5 giờ chiều",
    {"kieu": "trong_ngay", "nguyen_van": "từ 2 giờ chiều đến 5 giờ chiều", "vi_tri": "nay",
     "bat_dau": "gio", "gio_bat_dau_nguyen_van": "2 giờ chiều",
     "ket_thuc": "gio", "gio_ket_thuc_nguyen_van": "5 giờ chiều"})
expect_keep_unclear("KEEP en hour range", "TMS output between 2 and 5 in the afternoon today",
    {"kieu": "trong_ngay", "nguyen_van": "between 2 and 5 in the afternoon today",
     "don_vi": "", "vi_tri": "nay", "so_nguyen_van": "", "ngay_nguyen_van": "",
     "thang_nguyen_van": "", "nam_nguyen_van": "", "bat_dau": "gio", "ket_thuc": "gio",
     "gio_bat_dau_nguyen_van": "2 in the afternoon",
     "gio_ket_thuc_nguyen_van": "5 in the afternoon",
     "ca_nguyen_van": "", "tu_nguyen_van": "", "den_nguyen_van": ""})
expect_keep_unclear("KEEP ko hour range", "\uc624\ud6c4 2\uc2dc\ubd80\ud130 5\uc2dc\uae4c\uc9c0 \uc0dd\uc0b0\ub7c9",
    {"kieu": "trong_ngay", "nguyen_van": "\uc624\ud6c4 2\uc2dc\ubd80\ud130 5\uc2dc\uae4c\uc9c0", "vi_tri": "nay",
     "bat_dau": "gio", "gio_bat_dau_nguyen_van": "\uc624\ud6c4 2\uc2dc",
     "ket_thuc": "gio", "gio_ket_thuc_nguyen_van": "5\uc2dc"})

# Any other rejected frame drops its time entirely.
expect_drop("DROP vi ky_lich", "lỗi tháng trước", calendar_period("tháng trước", "ngay_lam_viec", "truoc"), "tháng trước")
expect_drop("DROP en ky_lich", "defects last month",
    {"kieu": "ky_lich", "nguyen_van": "last month", "don_vi": "ngay_lam_viec", "vi_tri": "truoc"}, "last month")
expect_drop("DROP ko ky_lich", "\uc9c0\ub09c\ub2ec \ubd88\ub7c9 \uac74\uc218",
    {"kieu": "ky_lich", "nguyen_van": "\uc9c0\ub09c\ub2ec", "don_vi": "ngay_lam_viec", "vi_tri": "truoc"},
    "\uc9c0\ub09c\ub2ec")
# E721 (a): Q19 forbids answering the whole month for 'loi ngay 21/10 thang truoc';
# dropping the day sub-frame would widen the period, so the frame asks back.
expect_unclear_exact("KEEP-UNCLEAR vi ky_lich subframe", "lỗi ngày 21/10 tháng trước",
    dict(calendar_period("tháng trước"), ngay={"kieu": "ngay_ten", "nguyen_van": "ngày 21/10",
                                    "ngay_nguyen_van": "21", "thang_nguyen_van": "10"}),
    {"kieu": "khong_ro", "nguyen_van": "tháng trước"}, "tháng trước")
# E721 (b): drop the foreign verbatim field, keep the remaining month frame.
expect_keep_exact("KEEP vi ky_lich foreign verbatim", "lỗi ca 2 tháng trước",
    dict(calendar_period("tháng trước"), ca_nguyen_van="ca 2"),
    calendar_period("tháng trước"), "tháng trước")
# E721 (b): drop the foreign verbatim field inside the day dict, keep the ca frame.
expect_keep_exact("KEEP vi ca verbatim in day", "sản lượng ca 2 hôm qua",
    {"kieu": "ca", "nguyen_van": "ca 2 hôm qua", "ca_nguyen_van": "ca 2",
     "ngay": {"vi_tri": "truoc", "ca_nguyen_van": "ca 2"}},
    {"kieu": "ca", "nguyen_van": "ca 2 hôm qua", "ca_nguyen_van": "ca 2",
     "ngay": {"vi_tri": "truoc"}})
expect_drop("DROP vi ngay_ten 9/2026", "lỗi tháng 9 năm 2026",
    {"kieu": "ngay_ten", "nguyen_van": "tháng 9 năm 2026", "thang_nguyen_van": "tháng 9",
     "nam_nguyen_van": "năm 2026", "nam": 2026})
expect_drop("DROP vi hien tai", "vậy thì hiện tại thì sao",
    {"kieu": "trong_ngay", "nguyen_van": "hiện tại", "vi_tri": "nay", "ket_thuc": "bay_gio"})
# E721 (a): a lost hour span would widen to the whole day, so the frame asks back.
expect_unclear_exact("KEEP-UNCLEAR vi one-ended hour span", "sản lượng từ 8h tới giờ",
    dict(ONE_ENDED_FRAME, nguyen_van="từ 8h tới giờ", bat_dau="gio", gio_bat_dau_nguyen_van="9h"),
    {"kieu": "khong_ro", "nguyen_van": "từ 8h tới giờ"}, "từ 8h tới giờ")
expect_drop("DROP vi invented hour start", "sản lượng từ 8h đến giờ",
    dict(ONE_ENDED_FRAME, nguyen_van="từ 8h đến giờ", bat_dau="08:00"), "từ 8h đến giờ")
expect_drop("DROP vi hour range with day", "sản lượng từ 8h đến 10h hôm qua",
    {"kieu": "trong_ngay", "nguyen_van": "từ 8h đến 10h hôm qua", "ngay": {"vi_tri": "truoc"},
     "bat_dau": "gio", "gio_bat_dau_nguyen_van": "8h", "ket_thuc": "gio",
     "gio_ket_thuc_nguyen_van": "10h", "from": "2026-10-01", "to": "2026-10-31"}, "từ 8h đến 10h hôm qua")
# E721 (a): a lost hour span would widen to the whole day, so the frame asks back.
expect_unclear_exact("KEEP-UNCLEAR vi hour range fabricated span", "sản lượng từ 8h đến 10h hôm qua",
    {"kieu": "trong_ngay", "nguyen_van": "từ 8h đến 10h hôm qua", "ngay": {"vi_tri": "truoc"},
     "bat_dau": "gio", "gio_bat_dau_nguyen_van": "zq 8h", "ket_thuc": "gio",
     "gio_ket_thuc_nguyen_van": "10h"},
    {"kieu": "khong_ro", "nguyen_van": "từ 8h đến 10h hôm qua"}, "từ 8h đến 10h hôm qua")
expect_drop("DROP vi hour range extra number", "sản lượng từ 8h đến 10h hôm qua",
    {"kieu": "trong_ngay", "nguyen_van": "từ 8h đến 10h hôm qua", "ngay": {"vi_tri": "truoc"},
     "bat_dau": "gio", "gio_bat_dau_nguyen_van": "8h", "ket_thuc": "gio",
     "gio_ket_thuc_nguyen_van": "10h", "so": 5}, "từ 8h đến 10h hôm qua")

# A valid frame is still kept with its own kind (the fix must not drop everything).
expect_keep("KEEP valid vi hour frame", "sản lượng từ 8 giờ đến giờ",
    {"kieu": "trong_ngay", "nguyen_van": "từ 8 giờ đến giờ", "ngay": {"vi_tri": "nay"}, "bat_dau": "gio",
     "gio_bat_dau_nguyen_van": "8 giờ", "ket_thuc": "bay_gio"}, "trong_ngay", "từ 8 giờ đến giờ")
expect_keep("KEEP valid ky_lich", "lỗi tháng trước", calendar_period("tháng trước"), "ky_lich", "tháng trước")

print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)

