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

V2 (same ticket, GS E610): the real rejected "now" frame — kind
trong_ngay, bat_dau present but "", ket_thuc "bay_gio", no from/to —
asks back the same way, under the same inheritance condition. A
missing bat_dau is not an empty one (K6-C1 bare "hien tai" frame).

V3 (same ticket, GS E610): the start check is missing-or-empty —
the adapter drops empty ticket fields, so the real frame carries no
bat_dau key at all. The main cases below go through the real path
(full LLM ticket -> ticket_adapter.to_legacy_obj ->
hieu_cau.kiem_khung); no hand-made frame for them. The V2
'bat_dau missing -> DROP' case is replaced by the same frame with
no inheritance (co_ky_ke_thua False) -> DROP: under V3 the missing
key no longer distinguishes it, the missing inheritance does.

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
from app.planner import ticket_adapter as ta  # noqa: E402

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
# KHOAN-E312-KHONG-RO-CUM-KY-V2 (GS E610): the real rejected "now"
# frame — kind trong_ngay, bat_dau present but "", ket_thuc "bay_gio",
# no from/to — asks back with the checked cum phrase, in each
# language, when a previous period is in scope. The frame states no
# hour range (_is_hour_range needs both ends "gio"), so without this
# branch it drops and the selector inherits the previous period.
def trong_now(nv):
    return {"kieu": "trong_ngay", "nguyen_van": nv, "vi_tri": "nay",
            "bat_dau": "", "ket_thuc": "bay_gio",
            "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": ""}

expect_unclear("KEEP vi trong_ngay bay gio", "lỗi bây giờ",
               trong_now("bây giờ"), "bây giờ", "bây giờ", khung_truoc=PREV)
expect_unclear("KEEP vi trong_ngay hien tai", "lỗi hiện tại",
               trong_now("hiện tại"), "hiện tại", "hiện tại", khung_truoc=PREV)
expect_unclear("KEEP en trong_ngay now", "defects now",
               trong_now("now"), "now", "now", khung_truoc=PREV)
expect_unclear("KEEP ko trong_ngay now", "\uc9c0\uae08 \ubd88\ub7c9",
               trong_now("\uc9c0\uae08"), "\uc9c0\uae08", "\uc9c0\uae08",
               khung_truoc=PREV)
# Same ask-back through the continuation channel, no previous frame.
expect_unclear("KEEP vi trong_ngay continuation flag", "lỗi bây giờ",
               trong_now("bây giờ"), "bây giờ", "bây giờ", tham_chieu=True)

# Reverse cases: the old behaviour stands.
# Same shape on a fresh turn: nothing to inherit, drop.
expect_drop("DROP trong_ngay fresh turn", "lỗi bây giờ",
            trong_now("bây giờ"), "bây giờ")
# A fabricated cum (not a substring of the sentence) asks nothing.
expect_drop("DROP trong_ngay cum fabricated", "lỗi bây giờ",
            trong_now("bây giờ"), "tháng trước", khung_truoc=PREV)
# V3: the bare "hien tai" frame has NO bat_dau key at all (K6-C1),
# which now counts as the empty-start shape — so with a previous
# period in scope it would ask back. What still drops it is the
# missing inheritance: no follow_up and no khung_truoc, so
# co_ky_ke_thua is False (same reason the K6-C1 test itself drops
# it: that test calls kiem_khung with neither).
expect_drop("DROP trong_ngay bat_dau missing no inheritance", "vậy thì hiện tại thì sao",
            {"kieu": "trong_ngay", "nguyen_van": "hiện tại", "vi_tri": "nay",
             "ket_thuc": "bay_gio"}, "hiện tại")
# Invented absolute dates still drop, even in the new shape.
expect_drop("DROP trong_ngay with from", "lỗi bây giờ",
            dict(trong_now("bây giờ"), **FROM_TO), "bây giờ", khung_truoc=PREV)
# An end at an hour (ket_thuc "gio") is not the "now" shape.
expect_drop("DROP trong_ngay ket_thuc gio", "lỗi bây giờ",
            dict(trong_now("bây giờ"), ket_thuc="gio"), "bây giờ",
            khung_truoc=PREV)
# Q19 / GS E721 (S2 chot E835-V2): old expectation DROP -> new khong_ro.
# A one-ended hour span (bat_dau "gio") with a bad start hour ("9h" not
# in the sentence) is not the empty-start shape, but dropping the hour
# would widen the frame to the whole day, so rule 6 asks back khong_ro
# with the remaining anchored phrase (checked exactly by expect_unclear:
# kieu + nguyen_van, not just not drop).
expect_unclear("KEEP trong_ngay one-ended hour span", "sản lượng từ 8h tới giờ",
                {"kieu": "trong_ngay", "nguyen_van": "từ 8h tới giờ",
                 "ngay": {"vi_tri": "nay"}, "bat_dau": "gio",
                 "gio_bat_dau_nguyen_van": "9h", "ket_thuc": "bay_gio"},
                "từ 8h tới giờ", "từ 8h tới giờ", khung_truoc=PREV)
# A valid trong_ngay frame (hour start present) is kept with its own
# kind, not turned into khong_ro.
expect_keep("KEEP valid trong_ngay one-ended", "sản lượng từ 8 giờ đến giờ",
            {"kieu": "trong_ngay", "nguyen_van": "từ 8 giờ đến giờ",
             "ngay": {"vi_tri": "nay"}, "bat_dau": "gio",
             "gio_bat_dau_nguyen_van": "8 giờ", "ket_thuc": "bay_gio"},
            "trong_ngay", "từ 8 giờ đến giờ", khung_truoc=PREV)


# KHOAN-E312-KHONG-RO-CUM-KY-V3 (GS E610): the same cases through
# the REAL path — a full LLM ticket (every thoi_gian key present,
# empty ones "") -> ticket_adapter.to_legacy_obj ->
# hieu_cau.kiem_khung(obj, cau, ctx, khung_truoc). The adapter drops
# empty fields, so the legacy frame carries NO bat_dau key at all;
# only the V3 missing-or-empty check asks back for it.
def _tg3(**kw):
    base = {"kieu": "khong_co", "nguyen_van": "", "don_vi": "", "vi_tri": "",
            "so_nguyen_van": "", "ngay_nguyen_van": "", "thang_nguyen_van": "",
            "nam_nguyen_van": "", "bat_dau": "", "ket_thuc": "",
            "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "",
            "ca_nguyen_van": "", "tu_nguyen_van": "", "den_nguyen_van": "",
            "from": "", "to": ""}
    base.update(kw)
    return base


def _tk3(**kw):
    base = {"loai_cau": "du_lieu", "cong_cu": "", "chi_so": ["oee"], "y_dinh": "",
            "nha_may": "", "nha_may_nguyen_van": "", "thoi_gian": _tg3(),
            "doi_tuong": [], "pham_vi": [], "chia_theo": [],
            "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
            "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
            "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
            "tham_chieu": "khong", "thieu": [],
            "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": []}
    base.update(kw)
    return base


_CTX3 = {"factory_code": "FAC01", "history": []}


def _frame3(ticket, sentence, khung_truoc=None):
    return hc.kiem_khung(ta.to_legacy_obj(copy.deepcopy(ticket)),
                         sentence, _CTX3, khung_truoc)


def expect_unclear3(name, sentence, tg, phrase, tham_chieu="cau_truoc", khung_truoc=None):
    r = _frame3(_tk3(thoi_gian=tg, tham_chieu=tham_chieu), sentence, khung_truoc)
    check(name + ": frame still present", r is not None, r)
    if r is not None:
        check(name + ": KEEP khong_ro with cum",
              r.get("thoi_gian") == {"kieu": "khong_ro", "nguyen_van": phrase},
              r.get("thoi_gian"))


def expect_drop3(name, sentence, tg, tham_chieu="cau_truoc", khung_truoc=None):
    r = _frame3(_tk3(thoi_gian=tg, tham_chieu=tham_chieu), sentence, khung_truoc)
    check(name + ": frame still present", r is not None, r)
    if r is not None:
        check(name + ": DROP thoi_gian", "thoi_gian" not in r, r.get("thoi_gian"))


def expect_keep3(name, sentence, tg, kind, tham_chieu="cau_truoc", khung_truoc=None):
    r = _frame3(_tk3(thoi_gian=tg, tham_chieu=tham_chieu), sentence, khung_truoc)
    check(name, r is not None and (r.get("thoi_gian") or {}).get("kieu") == kind,
          r.get("thoi_gian") if r else None)


def _now3(nv):
    return _tg3(kieu="trong_ngay", nguyen_van=nv, vi_tri="nay",
                bat_dau="", ket_thuc="bay_gio")

expect_unclear3("KEEP-REAL vi trong_ngay bay gio", "lỗi bây giờ",
                _now3("bây giờ"), "bây giờ")
expect_unclear3("KEEP-REAL vi trong_ngay hien tai", "lỗi hiện tại",
                _now3("hiện tại"), "hiện tại")
expect_unclear3("KEEP-REAL en trong_ngay now", "defects now",
                _now3("now"), "now")
expect_unclear3("KEEP-REAL ko trong_ngay now", "\uc9c0\uae08 \ubd88\ub7c9",
                _now3("\uc9c0\uae08"), "\uc9c0\uae08")
# Same ask-back through the other inheritance channel: a previous
# checked frame carrying a period, on top of the continuation flag.
expect_unclear3("KEEP-REAL vi trong_ngay prev frame", "lỗi bây giờ",
                _now3("bây giờ"), "bây giờ", khung_truoc=PREV)
# A fabricated cum (not a substring of the sentence) asks nothing.
expect_drop3("DROP-REAL trong_ngay cum fabricated", "lỗi bây giờ",
             _now3("tháng trước"))
# A valid trong_ngay frame (bat_dau dau_ca) is kept with its own
# kind, not turned into khong_ro.
expect_keep3("KEEP-REAL valid trong_ngay dau_ca", "sản lượng từ đầu ca tới giờ",
             _tg3(kieu="trong_ngay", nguyen_van="từ đầu ca tới giờ", vi_tri="nay",
                  bat_dau="dau_ca", ket_thuc="bay_gio"), "trong_ngay")


print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
