# -*- coding: utf-8 -*-
"""KHOAN-E138-R4-C4-V1 — R4 ticket summary in the analysis prompt + C-4 turn-level MES error merge.

No Groq / MES / DW / Redis / DB. Pure unit checks on:
- factory_registry.user_facing_factories (single display mapping, LIVE_MAP-derived)
- khung_tra_loi.run_error_sentence (one run's sentence + turn-level kind)
- khung_tra_loi.merge_turn_mes_errors (merge into ONE turn-level sentence + error code)
- synthesis.resolved_ticket_summary / _build_user_message (resolved ticket block only)
- synthesis._source_note (factory shown as display name)

Run: python3 tests/test_e138r4c4.py (from Backend).
"""
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx
from app.adapters import errors
from app.adapters import mes_gateway as _mg
from app.ai import khung_tra_loi as ktl
from app.ai import synthesis as syn
from app.planner import factory_registry as fr

fails = total = 0


def check(name, cond, extra=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, ("| %s" % (extra,) if extra is not None else ""))


def _req():
    return httpx.Request("GET", "http://mes.test/x")


def _http(status):
    return httpx.HTTPStatusError("mes http %d" % status, request=_req(),
                                 response=httpx.Response(status, request=_req()))


def _part(kind, factory="FAC01", text="run error sentence"):
    return {"error": text, "error_kind": kind, "factory": factory}


# --- A. user_facing_factories ---
check("uff FAC01->TMS", fr.user_facing_factories(["FAC01"]) == ["TMS"])
check("uff DJVN1->DJVN", fr.user_facing_factories(["DJVN1"]) == ["DJVN"])
check("uff TMS->TMS", fr.user_facing_factories(["TMS"]) == ["TMS"])
check("uff DJVN->DJVN", fr.user_facing_factories(["DJVN"]) == ["DJVN"])
check("uff cloud passthrough", fr.user_facing_factories(["FAC01_CLOUD"]) == ["FAC01_CLOUD"])
check("uff unknown passthrough", fr.user_facing_factories(["XXX"]) == ["XXX"])
check("uff dedup/order/empty", fr.user_facing_factories(["FAC01", "DJVN1", "FAC01", "", None, "DJVN1"]) == ["TMS", "DJVN"])
check("uff str input", fr.user_facing_factories("FAC01") == ["TMS"])
check("uff empty", fr.user_facing_factories([]) == [])
check("uff lowercase api", fr.user_facing_factories(["fac01"]) == ["TMS"])
_cu = dict(fr.LIVE_MAP)
try:
    fr.LIVE_MAP["NEW1"] = "FAC99"
    check("uff third factory from LIVE_MAP", fr.user_facing_factories(["FAC99"]) == ["NEW1"])
finally:
    fr.LIVE_MAP.clear()
    fr.LIVE_MAP.update(_cu)
check("uff restored", fr.user_facing_factories(["FAC01"]) == ["TMS"])

# --- B. run_error_sentence: one run's sentence + turn-level kind ---
_NAME = "San luong (TMS)"
_txt, _kind = ktl.run_error_sentence(errors.MesAuthError("/x", status=401), _NAME, "vi", True)
check("run token kind", _kind == "token", _kind)
check("run token text", _txt == _NAME + ": " + ktl.cau("token_het_han", "vi"), _txt)
check("run quyen kind", ktl.run_error_sentence(errors.MesAuthError("/x", status=403), _NAME, "vi", True)[1] == "quyen")
check("run cau_hinh kind", ktl.run_error_sentence(errors.MesAuthError("/x", status=401, cau_hinh=True), _NAME, "vi", True)[1] == "cau_hinh")
check("run integration_token kind", ktl.run_error_sentence(errors.MesAuthError("/x", status=401), _NAME, "vi", False)[1] == "integration_token")
check("run http 500", ktl.run_error_sentence(_http(500), _NAME, "vi", True)[1] == "http:500")
check("run http 404", ktl.run_error_sentence(_http(404), _NAME, "vi", True)[1] == "http:404")
check("run du_lieu_hong", ktl.run_error_sentence(_mg.loi_khong_doc_duoc("http://mes.test/x"), _NAME, "vi", True)[1] == "du_lieu_hong")
_txt, _kind = ktl.run_error_sentence(httpx.ConnectError("khong noi duoc", request=_req()), _NAME, "vi", True, factory="FAC01")
check("run khong_toi kind", _kind == "khong_toi", _kind)
check("run khong_toi text shows TMS", "hệ thống MES TMS" in _txt, _txt)
_txt, _kind = ktl.run_error_sentence(ValueError("boom"), _NAME, "vi", True)
check("run chung kind", _kind == "chung", _kind)
check("run chung text hides class", "ValueError" not in _txt and "boom" not in _txt, _txt)

# --- C. merge_turn_mes_errors: ONE turn-level sentence ---
_txt, _err, _ly = ktl.merge_turn_mes_errors([_part("token", "FAC01"), _part("token", "DJVN1")], "vi")
check("merge token x2 one sentence", "\n\n" not in _txt and _txt == ktl.cau("token_het_han", "vi"), _txt)
check("merge token x2 error+ly_do", _err == errors.NO_PERMISSION and _ly == "token_het_han", (_err, _ly))
_txt, _err, _ly = ktl.merge_turn_mes_errors([_part("token"), _part("token")], "en")
check("merge token en", _txt == ktl.cau("token_het_han", "en"), _txt)
_txt, _err, _ly = ktl.merge_turn_mes_errors([_part("token"), _part("token")], "ko")
check("merge token ko", _txt == ktl.cau("token_het_han", "ko"), _txt)
_txt, _err, _ly = ktl.merge_turn_mes_errors([_part("integration_token"), _part("integration_token")], "vi")
check("merge integration_token", _txt == ktl.cau_theo_ma(errors.MES_UNAUTHORIZED, "vi") and _err == errors.MES_UNAUTHORIZED, _txt)
_txt, _err, _ly = ktl.merge_turn_mes_errors([_part("quyen"), _part("quyen")], "vi")
check("merge quyen", _txt == ktl.cau_theo_ma(errors.NO_PERMISSION, "vi") and _err == errors.NO_PERMISSION, _txt)
_txt, _err, _ly = ktl.merge_turn_mes_errors([_part("khong_toi", "FAC01"), _part("khong_toi", "FAC01")], "vi")
check("merge khong_toi same factory", "\n\n" not in _txt and "hệ thống MES TMS" in _txt and _err == errors.MES_UNREACHABLE, _txt)
_txt, _err, _ly = ktl.merge_turn_mes_errors([_part("khong_toi", "FAC01"), _part("khong_toi", "DJVN1")], "vi")
check("merge khong_toi two factories", "TMS" in _txt and "DJVN" in _txt and "\n\n" not in _txt, _txt)
_txt, _err, _ly = ktl.merge_turn_mes_errors([_part("http:500"), _part("http:500")], "vi")
check("merge http 500 x2", "\n\n" not in _txt and _err == errors.MES_HTTP_ERROR, _txt)
_txt, _err, _ly = ktl.merge_turn_mes_errors([_part("http:500"), _part("http:404")], "vi")
check("merge http 500+404 no merge", "\n\n" in _txt and _err is None, _txt)
_txt, _err, _ly = ktl.merge_turn_mes_errors([_part("token"), _part("http:500")], "vi")
check("merge token+http no merge", "\n\n" in _txt and _err is None, _txt)
_txt, _err, _ly = ktl.merge_turn_mes_errors([_part("du_lieu_hong"), _part("du_lieu_hong")], "vi")
check("merge du_lieu_hong", "\n\n" not in _txt and _err == errors.MES_DU_LIEU_HONG, _txt)
_txt, _err, _ly = ktl.merge_turn_mes_errors([_part("chua_co_api"), _part("chua_co_api")], "vi")
check("merge chua_co_api no merge", "\n\n" in _txt and _err is None, _txt)
_txt, _err, _ly = ktl.merge_turn_mes_errors([_part("cau_hinh"), _part("cau_hinh")], "vi")
check("merge cau_hinh no merge", "\n\n" in _txt and _err is None, _txt)
_txt, _err, _ly = ktl.merge_turn_mes_errors([_part("chung"), _part("chung")], "vi")
check("merge chung one text no error", "\n\n" not in _txt and _txt == ktl.cau("multi_run_error_detail", "vi") + "." and _err is None, _txt)
check("merge empty", ktl.merge_turn_mes_errors([], "vi") == ("", None, None))
check("merge no error parts", ktl.merge_turn_mes_errors([{"error": None, "error_kind": "token", "factory": "FAC01"}], "vi") == ("", None, None))
check("merge missing kind no merge", ktl.merge_turn_mes_errors([_part(""), _part("")], "vi")[0].count("\n\n") == 1)

# --- D. resolved_ticket_summary + _build_user_message (R4) ---
_TICKET = {"tool": "san_luong", "khung": {"tham_chieu_cau_truoc": True}}
_PLAN = {"filters": {"factoryCode": "FAC01", "from": "2026-10-01", "to": "2026-10-31"}, "group_by": ["line"]}
_block = syn.resolved_ticket_summary(_TICKET, _PLAN, "cau hoi truoc", True)
check("block has tool", "san_luong" in _block, _block)
check("block tool marked internal vi", "(tên nội bộ, không in cho người dùng)" in _block, _block)
check("block has display factory", "TMS" in _block and "FAC01" not in _block, _block)
check("block has period", "2026-10-01" in _block and "2026-10-31" in _block, _block)
check("block has group_by", "line" in _block, _block)
check("block has previous question", "cau hoi truoc" in _block, _block)
_block_en = syn.resolved_ticket_summary(_TICKET, _PLAN, "previous question", False)
check("block en", "tool (internal name, do not show to the user) san_luong" in _block_en and "factory TMS" in _block_en and "previous question" in _block_en, _block_en)
check("block tool marked internal en", "(internal name, do not show to the user)" in _block_en, _block_en)
check("block no previous when not follow-up", "cau hoi truoc" not in syn.resolved_ticket_summary({"tool": "san_luong", "khung": {}}, _PLAN, "cau hoi truoc", True))
check("block empty ticket", syn.resolved_ticket_summary({}, {}, None, True) == "")
check("block no ticket no previous", syn.resolved_ticket_summary(None, None, "cau hoi truoc", True) == "")
_rows = [{"lineCode": "L1", "san_luong": 10}]
_msg0 = syn._build_user_message("san luong thang 9?", _rows, "production", "vi", None, data_text="L1: 10")
_msg1 = syn._build_user_message("san luong thang 9?", _rows, "production", "vi", None, data_text="L1: 10", tool_plan=_TICKET, execution_plan=_PLAN, previous_question="cau hoi truoc")
check("msg keeps latest question", "san luong thang 9?" in _msg1 and "san luong thang 9?" in _msg0)
check("msg no ticket block without ticket", "TÓM TẮT PHIẾU" not in _msg0)
check("msg ticket block with ticket", "TÓM TẮT PHIẾU" in _msg1 and "TMS" in _msg1 and "cau hoi truoc" in _msg1)
print("R4 prompt char delta: %d (with ticket %d - without ticket %d)" % (len(_msg1) - len(_msg0), len(_msg1), len(_msg0)))

# --- E. _source_note shows the display name ---
check("source_note FAC01->TMS", "TMS" in syn._source_note({"factory": "FAC01"}, True) and "FAC01" not in syn._source_note({"factory": "FAC01"}, True))
check("source_note DJVN1->DJVN", "DJVN" in syn._source_note({"factory": "DJVN1"}, True))

print("%s — %d loi (%d kiem)" % ("DAT" if not fails else "HONG", fails, total))
raise SystemExit(1 if fails else 0)
