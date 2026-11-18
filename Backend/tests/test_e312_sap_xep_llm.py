# -*- coding: utf-8 -*-
"""E312 sap_xep (GS E567): _sap_xep keeps the LLM-written direction as-is.

No Groq / MES / DB. The direction is accepted when it belongs to the
category (tang / giam), even when nguyen_van is empty: the span is only the
top-N count. When nguyen_van is present but is not a substring of the
question, only the span is dropped, never the direction; code never
re-derives or flips it from question keywords, so a negated direction
phrase ('not low' style) is kept with the direction the LLM wrote for it.

Run:  python tests/test_e312_sap_xep_llm.py   (from the Backend directory)
"""
import os
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)

from app.planner import hieu_cau as hc  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def got(cau, chieu, nv):
    return hc._sap_xep({"chieu": chieu, "nguyen_van": nv}, ["tang", "giam"],
                       hc._chuan(cau), hc._bo_dau(cau))


# Negated direction, kept with the LLM-written direction (vi / en / ko).
check("giam + 'khong thap' (vi)",
      got("cho xem 5 line có kế hoạch không thấp tháng 9", "giam", "không thấp")
      == {"chieu": "giam", "nguyen_van": "không thấp"})
check("giam + 'not low' (en)",
      got("show the 5 lines whose plan is not low", "giam", "not low")
      == {"chieu": "giam", "nguyen_van": "not low"})
check("giam + negated low (ko)",
      got("\uacc4\ud68d\uc774 \ub0ae\uc9c0 \uc54a\uc740 \ub77c\uc778 5\uac1c \ubcf4\uc5ec\uc918",
          "giam", "\ub0ae\uc9c0 \uc54a\uc740")
      == {"chieu": "giam", "nguyen_van": "\ub0ae\uc9c0 \uc54a\uc740"})
check("tang + 'khong cao' (vi)",
      got("cho xem 5 line có sản lượng không cao tháng 9", "tang", "không cao")
      == {"chieu": "tang", "nguyen_van": "không cao"})
check("tang + 'not high' (en)",
      got("show the 5 lines whose output is not high", "tang", "not high")
      == {"chieu": "tang", "nguyen_van": "not high"})
check("tang + negated high (ko)",
      got("\uc2e4\uc801\uc774 \ub192\uc9c0 \uc54a\uc740 \ub77c\uc778 5\uac1c \ubcf4\uc5ec\uc918",
          "tang", "\ub192\uc9c0 \uc54a\uc740")
      == {"chieu": "tang", "nguyen_van": "\ub192\uc9c0 \uc54a\uc740"})

# Plain direction phrases are kept the same way.
check("tang + 'thap nhat' (vi)",
      got("top 3 line kế hoạch thấp nhất", "tang", "thấp nhất")
      == {"chieu": "tang", "nguyen_van": "thấp nhất"})
check("tang + 'lowest' (en)",
      got("bottom 3 lines by lowest output", "tang", "lowest")
      == {"chieu": "tang", "nguyen_van": "lowest"})
check("giam + 'cao nhat' (vi)",
      got("top 3 line kế hoạch cao nhất", "giam", "cao nhất")
      == {"chieu": "giam", "nguyen_van": "cao nhất"})
check("giam + 'highest' (en)",
      got("top 3 lines by highest output", "giam", "highest")
      == {"chieu": "giam", "nguyen_van": "highest"})

# Direction outside the category, or nguyen_van missing from the question.
check("chieu outside category -> {}",
      got("cho xem 5 line co ke hoach khong thap", "ngang", "không thấp") == {})
check("chieu empty -> {}",
      got("cho xem 5 line co ke hoach khong thap", "", "không thấp") == {})
check("khung not a dict -> {}",
      hc._sap_xep("giam", ["tang", "giam"], "cho xem 5 line", "cho xem 5 line") == {})
check("nguyen_van not in question -> keep chieu, drop span",
      got("cho xem 5 line co ke hoach cao", "giam", "không thấp") == {"chieu": "giam"})
check("nguyen_van None -> keep chieu",
      got("cho xem 5 line co ke hoach khong thap", "giam", None) == {"chieu": "giam"})

# Empty top-N span keeps the direction (FIX-V1: a direction without a count).
check("giam + empty span keeps giam (vi)",
      got("line nào cao nhất", "giam", "") == {"chieu": "giam"})
check("tang + empty span keeps tang ('not the highest', en)",
      got("show the lines that are not the highest", "tang", "") == {"chieu": "tang"})

# A span that is a substring is kept together with the direction.
check("'top 3' span is a substring -> keep both",
      got("top 3 line kế hoạch cao nhất", "giam", "top 3")
      == {"chieu": "giam", "nguyen_van": "top 3"})

# A span that is not a substring drops only the span, never the direction.
check("span not a substring -> keep chieu, drop span",
      got("cho xem 5 line sản lượng cao nhất", "giam", "không thấp")
      == {"chieu": "giam"})

# Invariance: the same khung gives the same result when the question gains
# a keyword of the opposite direction (old code dropped the direction).
check("giam kept with opposite keyword in question",
      got("cho xem 5 line kế hoạch không thấp, kể cả line thấp nhất tháng trước",
          "giam", "không thấp")
      == {"chieu": "giam", "nguyen_van": "không thấp"})
check("giam kept without opposite keyword",
      got("cho xem 5 line kế hoạch không thấp", "giam", "không thấp")
      == {"chieu": "giam", "nguyen_van": "không thấp"})
check("tang kept with opposite keyword in question",
      got("cho xem 5 line sản lượng không cao, kể cả line cao nhất tháng trước",
          "tang", "không cao")
      == {"chieu": "tang", "nguyen_van": "không cao"})

print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
