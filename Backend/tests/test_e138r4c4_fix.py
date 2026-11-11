# -*- coding: utf-8 -*-
"""KHOAN-E138-R4C4-V1: P4 per-factory MES errors + BAI 56 ticket summary via khung_tra_loi.
No Groq / MES / DW / Redis / DB. Vi/en outputs are the exact strings the
function produced BEFORE the move (probe on the base commit); ko is new.
Run: python3 tests/test_e138r4c4_fix.py (from Backend).
"""
import io
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import errors  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.ai import synthesis as syn  # noqa: E402

fails = total = 0


def check(name, cond, extra=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, ("| %s" % (extra,) if extra is not None else ""))


_DAU_VI = re.compile(r"[\u00e0-\u1ef9\u0111\u0110]")
_KEYS = ("resolved_ticket_tool", "resolved_ticket_factory", "resolved_ticket_period",
         "resolved_ticket_group_by", "resolved_ticket_header", "resolved_ticket_previous")

_T1 = {"tool": "san_luong", "khung": {}}
_P1 = {"filters": {"factoryCode": "FAC01"}, "group_by": ["line"]}
# Two factories: the stored factoryCode value is rendered as stored.
_T2 = {"tool": "san_luong", "khung": {}}
_P2 = {"filters": {"factoryCode": ["FAC01", "DJVN1"]}, "group_by": ["line"]}
_T3 = {"tool": "san_luong", "khung": {"tham_chieu_cau_truoc": True}}
_P3 = {"filters": {"factoryCode": "FAC01", "from": "2026-10-01", "to": "2026-10-31"}, "group_by": ["line"]}

_A_VI = ("TÓM TẮT PHIẾU ĐÃ GIẢI (chỉ dùng các giá trị này, không suy thêm): "
         "công cụ (tên nội bộ, không in cho người dùng) san_luong; nhà máy TMS; nhóm theo line.")
_A_EN = ("RESOLVED TICKET SUMMARY (use only these values, do not infer more): "
         "tool (internal name, do not show to the user) san_luong; factory TMS; group by line.")
_A_KO = ("해결된 티켓 요약 (이 값들만 사용하고 추가로 추론하지 마세요): "
         "도구 (내부 이름, 사용자에게 표시하지 않음) san_luong; 공장 TMS; 그룹 기준 line.")
_B_VI = ("TÓM TẮT PHIẾU ĐÃ GIẢI (chỉ dùng các giá trị này, không suy thêm): "
         "công cụ (tên nội bộ, không in cho người dùng) san_luong; "
         "nhà máy ['FAC01', 'DJVN1']; nhóm theo line.")
_B_EN = ("RESOLVED TICKET SUMMARY (use only these values, do not infer more): "
         "tool (internal name, do not show to the user) san_luong; "
         "factory ['FAC01', 'DJVN1']; group by line.")
_C_VI = ("TÓM TẮT PHIẾU ĐÃ GIẢI (chỉ dùng các giá trị này, không suy thêm): "
         "công cụ (tên nội bộ, không in cho người dùng) san_luong; nhà máy TMS; "
         "kỳ 2026-10-01 .. 2026-10-31; nhóm theo line.\n"
         "Câu hỏi trước đó (câu nối tiếp, chỉ dùng nguyên văn): cau hoi truoc")
_C_EN = ("RESOLVED TICKET SUMMARY (use only these values, do not infer more): "
         "tool (internal name, do not show to the user) san_luong; factory TMS; "
         "period 2026-10-01 .. 2026-10-31; group by line.\n"
         "Previous question (follow-up, use verbatim): previous question")
_C_KO = ("해결된 티켓 요약 (이 값들만 사용하고 추가로 추론하지 마세요): "
         "도구 (내부 이름, 사용자에게 표시하지 않음) san_luong; 공장 TMS; "
         "기간 2026-10-01 .. 2026-10-31; 그룹 기준 line.\n"
         "이전 질문 (후속 질문, 원문 그대로 사용): 이전 질문")

check("A vi byte-identical", syn.resolved_ticket_summary(_T1, _P1, None, True) == _A_VI,
      syn.resolved_ticket_summary(_T1, _P1, None, True))
check("A en byte-identical", syn.resolved_ticket_summary(_T1, _P1, None, False) == _A_EN)
check("A ko", syn.resolved_ticket_summary(_T1, _P1, None, "ko") == _A_KO,
      syn.resolved_ticket_summary(_T1, _P1, None, "ko"))
check("B vi byte-identical", syn.resolved_ticket_summary(_T2, _P2, None, True) == _B_VI,
      syn.resolved_ticket_summary(_T2, _P2, None, True))
check("B en byte-identical", syn.resolved_ticket_summary(_T2, _P2, None, False) == _B_EN)
check("C vi byte-identical", syn.resolved_ticket_summary(_T3, _P3, "cau hoi truoc", True) == _C_VI,
      syn.resolved_ticket_summary(_T3, _P3, "cau hoi truoc", True))
check("C en byte-identical", syn.resolved_ticket_summary(_T3, _P3, "previous question", False) == _C_EN)
check("C ko", syn.resolved_ticket_summary(_T3, _P3, "이전 질문", "ko") == _C_KO,
      syn.resolved_ticket_summary(_T3, _P3, "이전 질문", "ko"))
check("bool True/False still mean vi/en",
      syn.resolved_ticket_summary(_T1, _P1, None, True) == _A_VI
      and syn.resolved_ticket_summary(_T1, _P1, None, False) == _A_EN)
_msg_ko = syn._build_user_message("san luong thang 9?", [{"lineCode": "L1", "san_luong": 10}],
                                   "production", "ko", None, data_text="L1: 10",
                                   tool_plan=_T1, execution_plan=_P1)
check("msg ko ticket block", "해결된 티켓 요약" in _msg_ko and "TÓM TẮT PHIẾU" not in _msg_ko, _msg_ko[:200])

# --- B. every key exists in vi/en/ko, non-empty, en/ko carry no Vietnamese diacritics ---
for _k in _KEYS:
    _v = ktl._CAU.get(_k)
    check("key %s has vi/en/ko" % _k,
          isinstance(_v, tuple) and len(_v) == 3 and all(isinstance(x, str) and x.strip() for x in _v), _v)
    if isinstance(_v, tuple) and len(_v) == 3:
        check("key %s en has no Vietnamese diacritics" % _k, not _DAU_VI.search(_v[1]), _v[1])
        check("key %s ko has no Vietnamese diacritics" % _k, not _DAU_VI.search(_v[2]), _v[2])

# --- C. mutation: deleting one key must fail loudly (KeyError), not fall back ---
_saved = ktl._CAU.get("resolved_ticket_factory")
try:
    del ktl._CAU["resolved_ticket_factory"]
    try:
        syn.resolved_ticket_summary(_T1, _P1, None, False)
        check("mutation deleted key goes red", False, "no error raised")
    except KeyError:
        check("mutation deleted key goes red", True)
finally:
    if _saved is not None:
        ktl._CAU["resolved_ticket_factory"] = _saved
check("restored key works again", syn.resolved_ticket_summary(_T1, _P1, None, True) == _A_VI)

# --- D. merge_turn_mes_errors: per-factory MES errors stay per-factory ---
def _part(kind, factory, text):
    return {"error": text, "error_kind": kind, "factory": factory}

_txt, _err, _ly = ktl.merge_turn_mes_errors([
    _part("http:500", "FAC01", "Sản lượng (TMS): MES chưa trả được dữ liệu (lỗi 500), bạn thử lại sau ít phút."),
    _part("http:500", "DJVN1", "Sản lượng (DJVN): MES chưa trả được dữ liệu (lỗi 500), bạn thử lại sau ít phút."),
], "vi")
check("merge http:500 two factories stays per-factory",
      "\n\n" in _txt and "(TMS)" in _txt and "(DJVN)" in _txt and "500" in _txt and _err is None, _txt)
_txt, _err, _ly = ktl.merge_turn_mes_errors([
    _part("http:500", "FAC01", "Sản lượng (TMS): MES chưa trả được dữ liệu (lỗi 500)."),
    _part("http:500", "FAC01", "Lỗi (TMS): MES chưa trả được dữ liệu (lỗi 500)."),
], "vi")
check("merge http:500 same factory still merges",
      "\n\n" not in _txt and _err == errors.MES_HTTP_ERROR, _txt)
_txt, _err, _ly = ktl.merge_turn_mes_errors([
    _part("token", "FAC01", "token het han"),
    _part("token", "DJVN1", "token het han"),
], "vi")
check("merge token two factories still one sentence",
      "\n\n" not in _txt and _txt == ktl.cau("token_het_han", "vi"), _txt)
_txt, _err, _ly = ktl.merge_turn_mes_errors([
    _part("du_lieu_hong", "FAC01", "Dữ liệu (TMS) không đọc được."),
    _part("du_lieu_hong", "DJVN1", "Dữ liệu (DJVN) không đọc được."),
], "vi")
check("merge du_lieu_hong two factories stays per-factory",
      "\n\n" in _txt and "(TMS)" in _txt and "(DJVN)" in _txt and _err is None, _txt)

print("%s — %d loi (%d kiem)" % ("DAT" if not fails else "HONG", fails, total))
raise SystemExit(1 if fails else 0)

