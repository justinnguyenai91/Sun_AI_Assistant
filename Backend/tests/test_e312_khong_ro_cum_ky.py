# -*- coding: utf-8 -*-
"""KHOAN-E312-KHONG-RO-CUM-KY-V1 (M1, GS E610): a rejected calendar /
named-date frame carrying invented absolute dates asks back with its
already-checked period phrase — only when a previous period could be
inherited (a continuation turn, or a previous checked frame carrying a
period). On a fresh turn the old drop stands.

A follow-up after a table with a period loses its frame when the model
invents from/to; the selector then inherits the previous period and
answers for the wrong period. Keeping {"kieu": "khong_ro",
"nguyen_van": <checked cum phrase>} asks back instead of inheriting.
Only the cum phrase _kiem already checked as a sentence substring is
used, re-anchored with _la_chuoi_con; no new regex, no sentence read
beyond that check.

Hand-made fake tickets (no fixture copy). Korean is written with unicode
escapes. Run: PYTHONPATH=Backend python3 Backend/tests/test_e312_khong_ro_cum_ky.py.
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


PREV = {"thoi_gian": {"kieu": "ky_lich", "nguyen_van": "tháng trước",
                       "don_vi": "thang", "vi_tri": "truoc"}}


def frame(sentence, time_frame, cum=None, khung_truoc=None, tham_chieu=False):
    frame_dict = {"loai_cau": "data", "chi_so": ["oee"]}
    if cum is not None:
        frame_dict["cum_ky_nguyen_van"] = cum
    if tham_chieu:
        frame_dict["tham_chieu_cau_truoc"] = True
    frame_dict["thoi_gian"] = time_frame
    return hc.kiem_khung(copy.deepcopy({"kind": "data", "khung": frame_dict}),
                          sentence, {}, khung_truoc)


def expect_unclear(name, sentence, time_frame, cum, phrase, **kw):
    r = frame(sentence, time_frame, cum, **kw)
    check(name + ": frame still present", r is not None, r)
    if r is not None:
        check(name + ": KEEP khong_ro with cum",
              r.get("thoi_gian") == {"kieu": "khong_ro", "nguyen_van": phrase},
              r.get("thoi_gian"))


def expect_drop(name, sentence, time_frame, cum=None, **kw):
    r = frame(sentence, time_frame, cum, **kw)
    check(name + ": frame still present", r is not None, r)
    if r is not None:
        check(name + ": DROP thoi_gian", "thoi_gian" not in r, r.get("thoi_gian"))


def expect_keep(name, sentence, time_frame, kind, cum=None, **kw):
    r = frame(sentence, time_frame, cum, **kw)
    check(name, r is not None and (r.get("thoi_gian") or {}).get("kieu") == kind,
          r.get("thoi_gian") if r else None)


def ky(nv, **extra):
    return dict({"kieu": "ky_lich", "nguyen_van": nv, "don_vi": "thang",
                 "vi_tri": "truoc"}, **extra)


FROM_TO = {"from": "2026-09-01", "to": "2026-09-30"}

# A rejected calendar / named-date frame with invented from/to asks back
# with the checked cum phrase, in each language, when a previous period
# is in scope (previous checked frame carrying a period).
expect_unclear("KEEP vi ky_lich", "lỗi tháng trước",
               dict(ky("tháng trước"), **FROM_TO), "tháng trước", "tháng trước",
               khung_truoc=PREV)
expect_unclear("KEEP vi ngay_ten", "lỗi ngày 21/10",
               dict({"kieu": "ngay_ten", "nguyen_van": "ngày 21/10",
                      "ngay_nguyen_van": "21", "thang_nguyen_van": "10"}, **FROM_TO),
               "ngày 21/10", "ngày 21/10", khung_truoc=PREV)
expect_unclear("KEEP en ky_lich", "defects last month",
               dict(ky("last month"), **FROM_TO), "last month", "last month",
               khung_truoc=PREV)
expect_unclear("KEEP en ngay_ten", "defects on October 21",
               dict({"kieu": "ngay_ten", "nguyen_van": "October 21",
                      "thang_nguyen_van": "October", "ngay_nguyen_van": "21"}, **FROM_TO),
               "October 21", "October 21", khung_truoc=PREV)
expect_unclear("KEEP ko ky_lich", "\uc9c0\ub09c\ub2ec \ubd88\ub7c9 \uac74\uc218",
               dict(ky("\uc9c0\ub09c\ub2ec"), **FROM_TO), "\uc9c0\ub09c\ub2ec",
               "\uc9c0\ub09c\ub2ec", khung_truoc=PREV)
expect_unclear("KEEP ko ngay_ten", "10\uc6d4 21\uc77c \ubd88\ub7c9",
               dict({"kieu": "ngay_ten", "nguyen_van": "10\uc6d4 21\uc77c",
                      "thang_nguyen_van": "10\uc6d4", "ngay_nguyen_van": "21\uc77c"}, **FROM_TO),
               "10\uc6d4 21\uc77c", "10\uc6d4 21\uc77c", khung_truoc=PREV)
# Same ask-back through the other inheritance channel: a continuation
# turn (tham_chieu_cau_truoc) with no previous frame passed in.
expect_unclear("KEEP vi ky_lich continuation flag", "lỗi tháng trước",
               dict(ky("tháng trước"), **FROM_TO), "tháng trước", "tháng trước",
               tham_chieu=True)
# tu_ngay / den_ngay are the same invented-dates family as from / to.
expect_unclear("KEEP vi ky_lich tu_ngay", "lỗi tháng trước",
               dict(ky("tháng trước"), tu_ngay="2026-09-01", den_ngay="2026-09-30"),
               "tháng trước", "tháng trước", khung_truoc=PREV)

# Reverse cases: the old behaviour stands.
# A fabricated cum (not a substring of the sentence) asks nothing.
expect_drop("DROP cum fabricated", "lỗi tháng trước",
             dict(ky("tháng trước"), **FROM_TO), "tháng này", khung_truoc=PREV)
# khong_co means no period: never ask back.
expect_drop("DROP khong_co with from", "sản lượng EOLE",
             {"kieu": "khong_co", "from": "2026-01-01"}, None, khung_truoc=PREV)
# A foreign-verbatim-only rejection keeps the old behaviour (drop).
expect_drop("DROP foreign verbatim only", "lỗi tháng trước",
             {"kieu": "ky_lich", "nguyen_van": "tháng trước", "vi_tri": "truoc",
              "ca_nguyen_van": "ca 2"}, "tháng trước", khung_truoc=PREV)
# A valid frame is kept with its own kind, not turned into khong_ro.
expect_keep("KEEP valid ky_lich", "lỗi tháng trước",
             ky("tháng trước"), "ky_lich", "tháng trước", khung_truoc=PREV)
# An empty cum asks nothing.
expect_drop("DROP empty cum", "lỗi tháng trước",
             dict(ky("tháng trước"), **FROM_TO), None, khung_truoc=PREV)
# No previous period in scope (fresh turn): the old drop stands, even
# with invented from/to and a checked cum phrase.
expect_drop("DROP fresh turn", "lỗi tháng trước",
             dict(ky("tháng trước"), **FROM_TO), "tháng trước")
# An hour range with from/to still drops (K6-C1), even with a previous
# period in scope: the new branch is calendar / named-date only.
expect_drop("DROP hour range with from", "sản lượng từ 8h đến 10h hôm qua",
             {"kieu": "trong_ngay", "nguyen_van": "từ 8h đến 10h hôm qua",
              "ngay": {"vi_tri": "truoc"}, "bat_dau": "gio",
              "gio_bat_dau_nguyen_van": "8h", "ket_thuc": "gio",
              "gio_ket_thuc_nguyen_van": "10h", **FROM_TO},
             "từ 8h đến 10h hôm qua", khung_truoc=PREV)
# A calendar frame rejected for another reason (bad don_vi, no from/to)
# still drops, even with a previous period in scope (K6-C1).
expect_drop("DROP bad don_vi no from", "lỗi tháng trước",
             dict(ky("tháng trước"), don_vi="ngay_lam_viec"), "tháng trước",
             khung_truoc=PREV)

print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
