# -*- coding: utf-8 -*-
"""KHOAN-E138-R4-C4-V1 — R4 ticket summary in the analysis prompt + C-4 turn-level MES error merge.

No Groq / MES / DW / Redis / DB. Pure unit checks on:
- factory_registry.user_facing_factories (single display mapping, LIVE_MAP-derived)
- khung_tra_loi.cau_loi_chay (one run's sentence + turn-level kind)
- khung_tra_loi.gop_loi_mes_luot (merge into ONE turn-level sentence + error code)
- synthesis.khoi_tom_tat_phieu / _build_user_message (resolved ticket block only)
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


def _part(kind, factory="FAC01", text="cau loi chay"):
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

# --- B. cau_loi_chay: one run's sentence + turn-level kind ---
_TEN = "San luong (TMS)"
_txt, _kind = ktl.cau_loi_chay(errors.MesAuthError("/x", status=401), _TEN, "vi", True)
check("chay token kind", _kind == "token", _kind)
check("chay token text", _txt == _TEN + ": " + ktl.cau("token_het_han", "vi"), _txt)
check("chay quyen kind", ktl.cau_loi_chay(errors.MesAuthError("/x", status=403), _TEN, "vi", True)[1] == "quyen")
check("chay cau_hinh kind", ktl.cau_loi_chay(errors.MesAuthError("/x", status=401, cau_hinh=True), _TEN, "vi", True)[1] == "cau_hinh")
check("chay token_tich_hop kind", ktl.cau_loi_chay(errors.MesAuthError("/x", status=401), _TEN, "vi", False)[1] == "token_tich_hop")
check("chay http 500", ktl.cau_loi_chay(_http(500), _TEN, "vi", True)[1] == "http:500")
check("chay http 404", ktl.cau_loi_chay(_http(404), _TEN, "vi", True)[1] == "http:404")
check("chay du_lieu_hong", ktl.cau_loi_chay(_mg.loi_khong_doc_duoc("http://mes.test/x"), _TEN, "vi", True)[1] == "du_lieu_hong")
_txt, _kind = ktl.cau_loi_chay(httpx.ConnectError("khong noi duoc", request=_req()), _TEN, "vi", True, nha_may="FAC01")
check("chay khong_toi kind", _kind == "khong_toi", _kind)
check("chay khong_toi text shows TMS", "hệ thống MES TMS" in _txt, _txt)
_txt, _kind = ktl.cau_loi_chay(ValueError("boom"), _TEN, "vi", True)
check("chay chung kind", _kind == "chung", _kind)
check("chay chung text hides class", "ValueError" not in _txt and "boom" not in _txt, _txt)

# --- C. gop_loi_mes_luot: ONE turn-level sentence ---
_txt, _err, _ly = ktl.gop_loi_mes_luot([_part("token", "FAC01"), _part("token", "DJVN1")], "vi")
check("gop token x2 one sentence", "\n\n" not in _txt and _txt == ktl.cau("token_het_han", "vi"), _txt)
check("gop token x2 error+ly_do", _err == errors.NO_PERMISSION and _ly == "token_het_han", (_err, _ly))
_txt, _err, _ly = ktl.gop_loi_mes_luot([_part("token"), _part("token")], "en")
check("gop token en", _txt == ktl.cau("token_het_han", "en"), _txt)
_txt, _err, _ly = ktl.gop_loi_mes_luot([_part("token"), _part("token")], "ko")
check("gop token ko", _txt == ktl.cau("token_het_han", "ko"), _txt)
_txt, _err, _ly = ktl.gop_loi_mes_luot([_part("token_tich_hop"), _part("token_tich_hop")], "vi")
check("gop token_tich_hop", _txt == ktl.cau_theo_ma(errors.MES_UNAUTHORIZED, "vi") and _err == errors.MES_UNAUTHORIZED, _txt)
_txt, _err, _ly = ktl.gop_loi_mes_luot([_part("quyen"), _part("quyen")], "vi")
check("gop quyen", _txt == ktl.cau_theo_ma(errors.NO_PERMISSION, "vi") and _err == errors.NO_PERMISSION, _txt)
_txt, _err, _ly = ktl.gop_loi_mes_luot([_part("khong_toi", "FAC01"), _part("khong_toi", "FAC01")], "vi")
check("gop khong_toi same factory", "\n\n" not in _txt and "hệ thống MES TMS" in _txt and _err == errors.MES_UNREACHABLE, _txt)
_txt, _err, _ly = ktl.gop_loi_mes_luot([_part("khong_toi", "FAC01"), _part("khong_toi", "DJVN1")], "vi")
check("gop khong_toi two factories", "TMS" in _txt and "DJVN" in _txt and "\n\n" not in _txt, _txt)
_txt, _err, _ly = ktl.gop_loi_mes_luot([_part("http:500"), _part("http:500")], "vi")
check("gop http 500 x2", "\n\n" not in _txt and _err == errors.MES_HTTP_ERROR, _txt)
_txt, _err, _ly = ktl.gop_loi_mes_luot([_part("http:500"), _part("http:404")], "vi")
check("gop http 500+404 no merge", "\n\n" in _txt and _err is None, _txt)
_txt, _err, _ly = ktl.gop_loi_mes_luot([_part("token"), _part("http:500")], "vi")
check("gop token+http no merge", "\n\n" in _txt and _err is None, _txt)
_txt, _err, _ly = ktl.gop_loi_mes_luot([_part("du_lieu_hong"), _part("du_lieu_hong")], "vi")
check("gop du_lieu_hong", "\n\n" not in _txt and _err == errors.MES_DU_LIEU_HONG, _txt)
_txt, _err, _ly = ktl.gop_loi_mes_luot([_part("chua_co_api"), _part("chua_co_api")], "vi")
check("gop chua_co_api no merge", "\n\n" in _txt and _err is None, _txt)
_txt, _err, _ly = ktl.gop_loi_mes_luot([_part("cau_hinh"), _part("cau_hinh")], "vi")
check("gop cau_hinh no merge", "\n\n" in _txt and _err is None, _txt)
_txt, _err, _ly = ktl.gop_loi_mes_luot([_part("chung"), _part("chung")], "vi")
check("gop chung one text no error", "\n\n" not in _txt and _txt == ktl.cau("multi_run_error_detail", "vi") + "." and _err is None, _txt)
check("gop empty", ktl.gop_loi_mes_luot([], "vi") == ("", None, None))
check("gop no error parts", ktl.gop_loi_mes_luot([{"error": None, "error_kind": "token", "factory": "FAC01"}], "vi") == ("", None, None))
check("gop missing kind no merge", ktl.gop_loi_mes_luot([_part(""), _part("")], "vi")[0].count("\n\n") == 1)

# --- D. khoi_tom_tat_phieu + _build_user_message (R4) ---
_TP = {"tool": "san_luong", "khung": {"tham_chieu_cau_truoc": True}}
_EP = {"filters": {"factoryCode": "FAC01", "from": "2026-10-01", "to": "2026-10-31"}, "group_by": ["line"]}
_khoi = syn.khoi_tom_tat_phieu(_TP, _EP, "cau hoi truoc", True)
check("khoi has tool", "san_luong" in _khoi, _khoi)
check("khoi has display factory", "TMS" in _khoi and "FAC01" not in _khoi, _khoi)
check("khoi has period", "2026-10-01" in _khoi and "2026-10-31" in _khoi, _khoi)
check("khoi has group_by", "line" in _khoi, _khoi)
check("khoi has previous question", "cau hoi truoc" in _khoi, _khoi)
_khoi_en = syn.khoi_tom_tat_phieu(_TP, _EP, "previous question", False)
check("khoi en", "tool san_luong" in _khoi_en and "factory TMS" in _khoi_en and "previous question" in _khoi_en, _khoi_en)
check("khoi no previous when not follow-up", "cau hoi truoc" not in syn.khoi_tom_tat_phieu({"tool": "san_luong", "khung": {}}, _EP, "cau hoi truoc", True))
check("khoi empty ticket", syn.khoi_tom_tat_phieu({}, {}, None, True) == "")
check("khoi no ticket no previous", syn.khoi_tom_tat_phieu(None, None, "cau hoi truoc", True) == "")
_rows = [{"lineCode": "L1", "san_luong": 10}]
_msg0 = syn._build_user_message("san luong thang 9?", _rows, "production", "vi", None, data_text="L1: 10")
_msg1 = syn._build_user_message("san luong thang 9?", _rows, "production", "vi", None, data_text="L1: 10", tool_plan=_TP, execution_plan=_EP, previous_question="cau hoi truoc")
check("msg keeps latest question", "san luong thang 9?" in _msg1 and "san luong thang 9?" in _msg0)
check("msg no ticket block without ticket", "TÓM TẮT PHIẾU" not in _msg0)
check("msg ticket block with ticket", "TÓM TẮT PHIẾU" in _msg1 and "TMS" in _msg1 and "cau hoi truoc" in _msg1)
print("R4 prompt char delta: %d (co phieu %d - khong phieu %d)" % (len(_msg1) - len(_msg0), len(_msg1), len(_msg0)))

# --- E. _source_note shows the display name ---
check("source_note FAC01->TMS", "TMS" in syn._source_note({"factory": "FAC01"}, True) and "FAC01" not in syn._source_note({"factory": "FAC01"}, True))
check("source_note DJVN1->DJVN", "DJVN" in syn._source_note({"factory": "DJVN1"}, True))

print("%s — %d loi (%d kiem)" % ("DAT" if not fails else "HONG", fails, total))
raise SystemExit(1 if fails else 0)
