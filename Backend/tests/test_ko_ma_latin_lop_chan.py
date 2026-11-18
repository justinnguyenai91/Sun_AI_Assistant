# -*- coding: utf-8 -*-
"""Glued Latin|Hangul codes at the two blocking layers (KHOAN-KO-MA-LATIN-LOP-CHAN-SUA-V1).

Real LLM tickets (field llm of s2-m3-lopchan-do-1711/luot.jsonl, copied as
unicode escapes) whose object code is glued to a Korean type noun were
blocked inside tool_selector: (1) line tickets in _validate, which looked
the whole glued token up in the catalogue, deleted args.line and added
missing line; (2) the dem_serial ticket in _drop_fabricated_ticket_spans,
whose span (code + equipment noun) never matched the question token that
also carries the object particle after the noun. The fix uses ONE shared
splitter (_phrase_tokens / _split_latin_hangul, the M4 splitter lifted to
module level): _validate derives the bare code when the Hangul part is a
line type name, and the token split adds a boundary before a trailing
Korean particle (thuc_the._tro_tu_han_tat_ca) for question and span alike.

Harness mirrors probe_ko_ma_latin_lop_chan.py (adapter -> kiem_khung ->
select with the turn supplied, 0 LLM / MES / DB). Korean text uses unicode
escapes only. Run: python3 tests/test_ko_ma_latin_lop_chan.py
"""
import asyncio
import copy
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

LINE = "\ub77c\uc778"
EQUIP = "\uc124\ube44"
FACTORY_NOUN = "\uacf5\uc7a5"

# id -> [question, real llm ticket JSON] (verbatim from the DO file)
REAL = json.loads(r'''{
 "v_k1_ca01_line_today": [
  "CA01\ub77c\uc778 \uc624\ub298 \uc0dd\uc0b0\ub7c9 \uc54c\ub824\uc918",
  "{\"loai_cau\":\"du_lieu\",\"cong_cu\":\"san_luong\",\"chi_so\":[\"actual_production_qty\"],\"y_dinh\":\"\",\"nha_may\":\"\",\"nha_may_nguyen_van\":\"\",\"thoi_gian\":{\"kieu\":\"ky_lich\",\"nguyen_van\":\"\uc624\ub298\",\"don_vi\":\"ngay\",\"vi_tri\":\"nay\",\"so_nguyen_van\":\"\",\"ngay_nguyen_van\":\"\",\"thang_nguyen_van\":\"\",\"nam_nguyen_van\":\"\",\"bat_dau\":\"\",\"ket_thuc\":\"\",\"gio_bat_dau_nguyen_van\":\"\",\"gio_ket_thuc_nguyen_van\":\"\",\"ca_nguyen_van\":\"\",\"tu_nguyen_van\":\"\",\"den_nguyen_van\":\"\"},\"doi_tuong\":[{\"loai\":\"line\",\"nguyen_van\":\"CA01\"}],\"pham_vi\":[],\"chia_theo\":[],\"sap_xep\":{\"chieu\":\"\",\"so_luong_nguyen_van\":\"\"},\"phep_tinh\":{\"loai\":\"\",\"muc_tieu_nguyen_van\":\"\"},\"hien_thi\":{\"ten_ma\":\"\",\"bieu_do\":\"\",\"an_cot\":[]},\"tham_chieu\":\"khong\",\"thieu\":[],\"nguong\":{\"che_do\":\"\",\"nguyen_van\":[]},\"chua_hieu\":[]}"
 ],
 "v_k2_ca01_line_eolma": [
  "\uc624\ub298 CA01\ub77c\uc778 \uc0dd\uc0b0\ub7c9 \uc5bc\ub9c8\uc57c",
  "{\"loai_cau\":\"du_lieu\",\"cong_cu\":\"san_luong\",\"chi_so\":[\"actual_production_qty\"],\"y_dinh\":\"\",\"nha_may\":\"\",\"nha_may_nguyen_van\":\"\",\"thoi_gian\":{\"kieu\":\"ky_lich\",\"nguyen_van\":\"\uc624\ub298\",\"don_vi\":\"ngay\",\"vi_tri\":\"nay\",\"so_nguyen_van\":\"\",\"ngay_nguyen_van\":\"\",\"thang_nguyen_van\":\"\",\"nam_nguyen_van\":\"\",\"bat_dau\":\"\",\"ket_thuc\":\"\",\"gio_bat_dau_nguyen_van\":\"\",\"gio_ket_thuc_nguyen_van\":\"\",\"ca_nguyen_van\":\"\",\"tu_nguyen_van\":\"\",\"den_nguyen_van\":\"\"},\"doi_tuong\":[{\"loai\":\"line\",\"nguyen_van\":\"CA01\ub77c\uc778\"}],\"pham_vi\":[],\"chia_theo\":[],\"sap_xep\":{\"chieu\":\"\",\"so_luong_nguyen_van\":\"\"},\"phep_tinh\":{\"loai\":\"\",\"muc_tieu_nguyen_van\":\"\"},\"hien_thi\":{\"ten_ma\":\"\",\"bieu_do\":\"\",\"an_cot\":[]},\"tham_chieu\":\"khong\",\"thieu\":[],\"nguong\":{\"che_do\":\"\",\"nguyen_van\":[]},\"chua_hieu\":[]}"
 ],
 "v_k3_line_left_ca01": [
  "\ub77c\uc778CA01 \uc624\ub298 \uc0dd\uc0b0\ub7c9 \ubcf4\uc5ec\uc918",
  "{\"loai_cau\":\"du_lieu\",\"cong_cu\":\"san_luong\",\"chi_so\":[\"actual_production_qty\"],\"y_dinh\":\"\",\"nha_may\":\"\",\"nha_may_nguyen_van\":\"\",\"thoi_gian\":{\"kieu\":\"ky_lich\",\"nguyen_van\":\"\uc624\ub298\",\"don_vi\":\"ngay\",\"vi_tri\":\"nay\",\"so_nguyen_van\":\"\",\"ngay_nguyen_van\":\"\",\"thang_nguyen_van\":\"\",\"nam_nguyen_van\":\"\",\"bat_dau\":\"\",\"ket_thuc\":\"\",\"gio_bat_dau_nguyen_van\":\"\",\"gio_ket_thuc_nguyen_van\":\"\",\"ca_nguyen_van\":\"\",\"tu_nguyen_van\":\"\",\"den_nguyen_van\":\"\"},\"doi_tuong\":[{\"loai\":\"line\",\"nguyen_van\":\"\ub77c\uc778CA01\"}],\"pham_vi\":[],\"chia_theo\":[],\"sap_xep\":{\"chieu\":\"\",\"so_luong_nguyen_van\":\"\"},\"phep_tinh\":{\"loai\":\"\",\"muc_tieu_nguyen_van\":\"\"},\"hien_thi\":{\"ten_ma\":\"\",\"bieu_do\":\"\",\"an_cot\":[]},\"tham_chieu\":\"khong\",\"thieu\":[],\"nguong\":{\"che_do\":\"\",\"nguyen_van\":[]},\"chua_hieu\":[]}"
 ],
 "v_k4_plasma1_seolbi": [
  "\uc624\ub298 PLASMA1\uc124\ube44\ub97c \ud1b5\uacfc\ud55c \uc2dc\ub9ac\uc5bc \uba87 \uac1c\uc57c",
  "{\"loai_cau\":\"du_lieu\",\"cong_cu\":\"dem_serial\",\"chi_so\":[\"so_serial\"],\"y_dinh\":\"\",\"nha_may\":\"\",\"nha_may_nguyen_van\":\"\",\"thoi_gian\":{\"kieu\":\"ky_lich\",\"nguyen_van\":\"\uc624\ub298\",\"don_vi\":\"ngay\",\"vi_tri\":\"nay\",\"so_nguyen_van\":\"\",\"ngay_nguyen_van\":\"\",\"thang_nguyen_van\":\"\",\"nam_nguyen_van\":\"\",\"bat_dau\":\"\",\"ket_thuc\":\"\",\"gio_bat_dau_nguyen_van\":\"\",\"gio_ket_thuc_nguyen_van\":\"\",\"ca_nguyen_van\":\"\",\"tu_nguyen_van\":\"\",\"den_nguyen_van\":\"\"},\"doi_tuong\":[{\"loai\":\"may\",\"nguyen_van\":\"PLASMA1\uc124\ube44\"}],\"pham_vi\":[],\"chia_theo\":[],\"sap_xep\":{\"chieu\":\"\",\"so_luong_nguyen_van\":\"\"},\"phep_tinh\":{\"loai\":\"\",\"muc_tieu_nguyen_van\":\"\"},\"hien_thi\":{\"ten_ma\":\"\",\"bieu_do\":\"\",\"an_cot\":[]},\"tham_chieu\":\"khong\",\"thieu\":[],\"nguong\":{\"che_do\":\"\",\"nguyen_van\":[]},\"chua_hieu\":[]}"
 ]
}''')

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def plan_of(cau, ticket):
    legacy = ta.to_legacy_obj(copy.deepcopy(ticket))
    kh = hc.kiem_khung(legacy, cau, {})
    ts.ENABLED = True
    ts._khung_luot.set(kh)
    return asyncio.run(ts.select(cau, {"factory_code": "TMS"}, "ko",
                                 luot={"obj": legacy, "khung": kh}))


def real_plan(qid, cau_mut=None, nv_mut=None):
    cau, llm = REAL[qid]
    ticket = json.loads(llm)
    if nv_mut is not None:
        ticket["doi_tuong"] = [dict(ticket["doi_tuong"][0], nguyen_van=nv_mut)]
    if cau_mut is not None:
        cau = cau_mut(cau)
    return plan_of(cau, ticket)


def is_data(plan):
    return isinstance(plan, dict) and plan.get("kind") == "data" and not plan.get("missing")


# --- The 4 real tickets -------------------------------------------------
_p = real_plan("v_k1_ca01_line_today")
check("k1 unchanged: DATA", is_data(_p), _p and (_p.get("kind"), _p.get("missing")))
check("k1 line=CA01", (_p.get("args") or {}).get("line") == "CA01", _p.get("args"))
_p = real_plan("v_k2_ca01_line_eolma")
check("k2 glued right: DATA", is_data(_p), _p and (_p.get("kind"), _p.get("missing")))
check("k2 line=CA01", (_p.get("args") or {}).get("line") == "CA01", _p.get("args"))
_p = real_plan("v_k3_line_left_ca01")
check("k3 glued left: DATA", is_data(_p), _p and (_p.get("kind"), _p.get("missing")))
check("k3 line=CA01", (_p.get("args") or {}).get("line") == "CA01", _p.get("args"))
_p = real_plan("v_k4_plasma1_seolbi")
check("k4 glued machine: DATA", is_data(_p), _p and (_p.get("kind"), _p.get("missing")))
check("k4 equipment is PLASMA1", str((_p.get("args") or {}).get("equipment") or "").startswith("PLASMA1"), _p.get("args"))
check("k4 frame keeps the object", [i.get("nguyen_van") for i in ((_p.get("khung") or {}).get("doi_tuong") or [])] == ["PLASMA1" + EQUIP], (_p.get("khung") or {}).get("doi_tuong"))

# --- Line variants (mutated from the real k2/k3 tickets) ----------------
_p = real_plan("v_k2_ca01_line_eolma", cau_mut=lambda c: c.replace("CA01" + LINE, "CA011" + LINE), nv_mut="CA011" + LINE)
check("fabricated CA011 glued: missing line", "line" in (_p.get("missing") or []), _p.get("missing"))
check("fabricated CA011 glued: no line arg", not (_p.get("args") or {}).get("line"), _p.get("args"))
_p = real_plan("v_k2_ca01_line_eolma", cau_mut=lambda c: c.replace("CA01" + LINE, "ZZ99" + LINE), nv_mut="ZZ99" + LINE)
check("fabricated ZZ99 glued: missing line", "line" in (_p.get("missing") or []), _p.get("missing"))
_p = real_plan("v_k2_ca01_line_eolma", cau_mut=lambda c: c.replace("CA01" + LINE, "CA01" + FACTORY_NOUN), nv_mut="CA01" + FACTORY_NOUN)
check("Hangul part not a line type name: missing line", "line" in (_p.get("missing") or []), _p.get("missing"))
_p = real_plan("v_k2_ca01_line_eolma", cau_mut=lambda c: c.replace("CA01" + LINE, "CA01"), nv_mut="CA01")
check("clean code unchanged: DATA line=CA01", is_data(_p) and (_p.get("args") or {}).get("line") == "CA01", _p and (_p.get("kind"), _p.get("missing"), _p.get("args")))

# --- Machine spans at the E296 drop (harness of the M4 suite) -----------
def drop(question, may):
    fr = {"doi_tuong": [{"nguyen_van": may, "loai": "may"}]}
    tk = {"kind": "data", "tool": "dem_serial", "entity": "serial_count",
          "args": {"factory": "TMS", "equipment": "EQ"}, "missing": [], "khung": fr}
    return ts._drop_fabricated_ticket_spans(tk, tk, question, {})


K4_CAU = REAL["v_k4_plasma1_seolbi"][0]
_rp = drop(K4_CAU, "PLASMA1")
check("clean code span kept vs glued+particle question", (_rp.get("args") or {}).get("equipment") == "EQ" and not (_rp.get("missing") or []), _rp.get("missing"))
_rp = drop(K4_CAU, "PLASMA1" + EQUIP)
check("glued span kept vs glued+particle question", (_rp.get("args") or {}).get("equipment") == "EQ" and not (_rp.get("missing") or []), _rp.get("missing"))
_rp = drop(K4_CAU, "PLASMA9")
check("fabricated PLASMA9 dropped + missing may", "may" in (_rp.get("missing") or []) and "equipment" not in (_rp.get("args") or {}), _rp.get("missing"))

print("%s \u2014 %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
