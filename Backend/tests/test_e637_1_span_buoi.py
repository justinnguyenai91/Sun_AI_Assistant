# -*- coding: utf-8 -*-
"""KHOAN-E637-1-SPAN-BUOI-V1: hour span + shared day-part word.

Law, stated in words: a ticket hour span that is an hour mark plus one
day-part word ("7h toi", "7 pm", "7 in the evening", a Korean day-part
plus hour) counts as stated when (i) its hour core is a substring of the
frame's own stated time text with a safe left boundary ("8h" is not
rescued by "18h"), (ii) its day-part word is the LAST day-part word of
that frame text, and (iii) no other day-part word sits between that hour
core and that day-part. A fabricated hour, a fabricated day-part, or a
wrong day-part (the span's day-part is not the frame's last one, or
another day-part stands between) is still dropped. Day-part words come
from the shared time config, never from a list in this test or in code.

The frames below are hand-written tickets; expectations come from the
law above, not from the product code. Run: python
tests/test_e637_1_span_buoi.py (from Backend).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))

from app.planner.tool_selector import _drop_fabricated_ticket_spans  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if cond:
        print("OK  ", name)
    else:
        fails += 1
        print("SAI ", name)


def tg(nv, bd, kt):
    return {"kieu": "trong_ngay", "nguyen_van": nv, "vi_tri": "nay",
            "bat_dau": "gio", "gio_bat_dau_nguyen_van": bd,
            "ket_thuc": "gio", "gio_ket_thuc_nguyen_van": kt}


def kept(cau, frame_tg):
    plan = {"kind": "data", "tool": "dem_serial", "args": {"factory": "TMS"},
            "khung": {"loai_cau": "data",
                      "doi_tuong": [{"nguyen_van": "airleak test 1", "loai": "may"}],
                      "thoi_gian": frame_tg}}
    res = {"kind": "data", "tool": "dem_serial",
           "args": {"factory": "TMS", "from": "x", "to": "y"},
           "khung": plan["khung"]}
    out = _drop_fabricated_ticket_spans(res, plan, cau, {})
    return "from" in (out.get("args") or {})


# A-E (brief): A keeps, B keeps, C/D/E drop.
CAU_A = "dem serial may airleak test 1 tu 7h den 8h toi nay"
check("A vi dau 7h-toi GIU", kept(CAU_A, tg("tu 7h den 8h toi nay", "7h toi", "8h toi")))
check("B vi dau 7h GIU", kept(CAU_A, tg("tu 7h den 8h toi nay", "7h", "8h toi")))
check("C vi dau 9h-toi BO (bia gio)", not kept(CAU_A, tg("tu 7h den 8h toi nay", "9h toi", "8h toi")))
check("D vi dau 7h-sang BO (bia buoi)", not kept(CAU_A, tg("tu 7h den 8h toi nay", "7h sang", "8h toi")))
check("E vi dau 7h-toi tren khung sang-toi BO (buoi sai)",
      not kept("dem serial may airleak test 1 tu 7h sang den 8h toi nay",
               tg("tu 7h sang den 8h toi nay", "7h toi", "8h toi")))

# Vietnamese without accents: one keep, one drop (wrong day-part).
CAU_KD = "dem serial may airleak test 1 tu 7h den 8h toi nay"
check("vi khong dau 7h-toi GIU", kept(CAU_KD, tg("tu 7h den 8h toi nay", "7h toi", "8h toi")))
check("vi khong dau 7h-sang BO", not kept(CAU_KD, tg("tu 7h den 8h toi nay", "7h sang", "8h toi")))

# English: one keep, one drop per day-part form.
CAU_EN = "how many serials did air leak test 1 record from 7 to 8 pm"
check("en 7-pm GIU", kept(CAU_EN, tg("from 7 to 8 pm", "7 pm", "8 pm")))
check("en 7-am BO", not kept(CAU_EN, tg("from 7 to 8 pm", "7 am", "8 pm")))
CAU_EN2 = "how many serials did air leak test 1 record from 7 to 8 in the evening"
check("en 7-in-the-evening GIU", kept(CAU_EN2, tg("from 7 to 8 in the evening", "7 in the evening", "8 in the evening")))
check("en 7-in-the-morning BO", not kept(CAU_EN2, tg("from 7 to 8 in the evening", "7 in the morning", "8 in the evening")))

# Korean: day-part before the hour (prefix) and after the hour (suffix).
# Korean words are written as \u escapes (BAI59 ratchet).
KO_PM = "\uc624\ud6c4"  # afternoon/evening prefix
KO_AM = "\uc624\uc804"  # morning prefix
KO_SI = "\uc2dc"  # hour unit
CAU_KO = "airleak test 1 " + KO_PM + " 7" + KO_SI + "\ubd80\ud130 8" + KO_SI + "\uae4c\uc9c0 serial"
check("ko prefix pm-hour GIU", kept(CAU_KO, tg(KO_PM + " 7" + KO_SI + "\ubd80\ud130 8" + KO_SI + "\uae4c\uc9c0", KO_PM + " 7" + KO_SI, "8" + KO_SI)))
check("ko prefix am-hour BO", not kept(CAU_KO, tg(KO_PM + " 7" + KO_SI + "\ubd80\ud130 8" + KO_SI + "\uae4c\uc9c0", KO_AM + " 7" + KO_SI, "8" + KO_SI)))
CAU_KO2 = "airleak test 1 7" + KO_SI + "\ubd80\ud130 8" + KO_SI + " " + KO_PM + " serial"
check("ko suffix hour-pm GIU", kept(CAU_KO2, tg("7" + KO_SI + "\ubd80\ud130 8" + KO_SI + " " + KO_PM, "7" + KO_SI + " " + KO_PM, "8" + KO_SI + " " + KO_PM)))
check("ko suffix hour-am BO", not kept(CAU_KO2, tg("7" + KO_SI + "\ubd80\ud130 8" + KO_SI + " " + KO_PM, "7" + KO_SI + " " + KO_AM, "8" + KO_SI + " " + KO_PM)))

# Safe left boundary (i): "8h" is not rescued by "18h".
check("bien an toan 8h-toi tren khung 18h BO",
      not kept("dem serial may airleak test 1 tu 18h den 19h toi nay",
               tg("tu 18h den 19h toi nay", "8h toi", "19h toi")))

print("DAT - 0 loi / %d ca" % total if fails == 0 else "HONG - %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
