# -*- coding: utf-8 -*-
"""B12-VET-V13 (GS E129) — ranh gioi thuat ngu cua nhap_kho voi job nap du lieu dem.

Goc loi (de bai + nen S2 LAP 3 tren 636c478f, phieu s2-b12-ct05-l3-1011):
CT05-B031 dat 2/3; luot truot LLM khung du_lieu + cong_cu nhap_kho, va
chinh no ghi cum chi viec nap du lieu vao chua_hieu loai khac — thuat ngu
nap du lieu dem khong nam trong bat ky danh sach dong nghia / priority
nao cua goods_receipt (ontology goods_receipt chi co cac dang nhan hang
vao kho), nen LLM tu suy ra cong cu nhan hang theo nghia mat chu.

Ky vong (de bai + GS E129, viet bang loi): viec nap du lieu dem cua Sun
(batch job) la viec cua he thong, khong phai nhan hang vao kho, nen khong
bao gio la nhap_kho du no duoc goi bang ten gi; luat nay dat trong cau
do-not-use cua hop dong nhap_kho. Phan dung-khi cua hop dong (nhan hang
vao kho theo ke hoach) giu nguyen nen cau nhap kho that van ra nhap_kho.
Tran khoi contract 9780 khong con cho (khoi goc 9773) nen ghim tran nang
dung bang delta do duoc (+170 -> 9950) va ghi CAN-S2 xin GS duyet.

Chay: python tests/test_b12_vet_v13.py (tu Backend). Phai DO tren goc
(chua co ve ranh gioi, khoi 9773).
"""
import io
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import prompt_build as pb  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


# Ve ranh gioi nguyen van theo huong GS E129 (noi dung de bai giao, khong
# phai cau cua bo test).
VE = ("or for the nightly batch job that loads MES data into the data "
      "warehouse, whatever name that data load goes by, because that job "
      "moves system data, not goods into stock")

import yaml  # noqa: E402

_CFG = os.path.join(BACKEND_DIR, "app", "config", "tools.yaml")
with open(_CFG, encoding="utf-8") as _fh:
    _DOC = yaml.safe_load(_fh) or {}
_by_name = {str(t.get("name")): t for t in ts.tools()}
contract = str(_by_name["nhap_kho"].get("contract") or "")
block = ts.tool_contract_block(_DOC)
prompt_block = pb.tool_contract_text()
prompt = pb.build_system_prompt()
stats = pb.section_stats()

# --- 1. Ve moi co mat trong hop dong, khoi contract va prompt -----------------
check("ve ranh gioi co trong contract nhap_kho", VE in contract, contract)
check("ve ranh gioi xuat hien dung mot lan trong khoi contract", block.count(VE) == 1, block.count(VE))
check("ve ranh gioi co trong prompt da render", VE in prompt)
check("ve noi du thanh phan: batch job dem + nap du lieu MES + kho du lieu + khong phai hang vao kho",
      "nightly batch job" in VE and "loads MES data" in VE and "data warehouse" in VE
      and "not goods into stock" in VE and "whatever name that data load goes by" in VE)

# --- 2. Ve nam o cau do-not-use (cau 3), hop dong con 3 cau ---------------------
# GS E839/E516, commit f56766dd (E751): contract nhap_kho 4 cau -> 3 cau.
sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", contract.strip()) if s.strip()]
check("contract nhap_kho con 3 cau (GS E839/E516)", len(sents) == 3, len(sents))
third = sents[2].lower() if len(sents) >= 3 else ""
check("ve nam trong cau do-not-use thu 3", VE in (sents[2] if len(sents) >= 3 else ""), third)
check("cau 3 giu ranh gioi ton_kho cua E101 (stock on hand + ton_kho)",
      "stock on hand at a point in time" in third and "ton_kho" in third, third)
check("khong dung cum 'missed load' bi V9 loai bo", "missed load" not in contract.lower())

# --- 3. Phan dung-khi giu nguyen: cau nhap kho that van thuoc nhap_kho ----------
check("contract van noi so nhan hang ke hoach vs thuc te",
      "planned and actual goods receipt quantities" in contract, contract[:120])
check("contract van dung-khi cho cau hoi hang nhan vao kho",
      "what was received into stock" in contract)
# GS E839/E516, commit f56766dd (E751): contract nhap_kho no longer lists its group_by.
check("contract khong con liet ke group_by cua nhap_kho (GS E839/E516)",
      "group_by" not in contract and "partner_type" not in contract)

# --- 4. Tran khoi contract: goc 9773 + 170 = 9943, ghim 9950 (CAN-S2 E129) -----
# E788 #6: truy_vet contract -22, khoi contract 9943 -> 9921, trong prompt 9413 -> 9391.
# GS E838: van tay 2fdbf504d03c (cay dot13): khoi contract 9921 -> 11340, trong prompt 9391 -> 10164 (exact sizes measured on this tree; E942 +2).
check("khoi contract day du (moi cong cu) dai 11339 ky tu (GS E957)", len(block) == 11339, len(block))
check("khoi contract trong prompt (cong cu duoc mo) dai 10163 va bang muc tool_contracts (GS E957)",
      len(prompt_block) == 10163 and stats["tool_contracts"]["chars"] == len(prompt_block),
      (len(prompt_block), stats["tool_contracts"]))
check("ve ranh gioi co trong khoi contract cua prompt", VE in prompt_block)
# E788: priority_terms 1751 -> 1639.
# GS E838: van tay 2fdbf504d03c (cay dot13): sentence_kind 3168 -> 3416 (exact size measured on this tree).
check("cac muc prompt khac giu nguyen (priority_terms 1639, sentence_kind 3416)",
      stats["priority_terms"]["chars"] == 1639 and stats["sentence_kind"]["chars"] == 3416,
      {k: v["chars"] for k, v in stats.items()})

# --- 5. Chi doi config prompt: khong nhanh code (tran dong giu nguyen) ---------
BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
# GS E838: van tay 2fdbf504d03c (cay dot13): tool_selector.py 3775 -> 4975 lines, app.py 7082 -> 7813 lines.
# GS E863 (E828/E842): tool_selector.py 4975 -> 5010 lines (tang do E828/E842 da duyet); app.py giu 7837.
# GS E844: app.py +24 (E622 phan B) -> 7837 lines.
# GS E914 (conditional approval; content diff, ws has one commit so the source commits are untraced):
# tool_selector.py 5010 -> 5035 lines, app.py 7837 -> 7898 lines. Every added segment was checked
# for rule 1B.5 (an if/regex on the user sentence choosing a tool/kind):
#   tool_selector.py:2636 (1 line) E898 docstring sentence in _time_window_for_frame; 1B.5: no.
#   tool_selector.py:2668-2680 (13 lines) E898 gio -> het_ca branch: reads tier-1 frame fields and
#     the ask_reason symbol only, builds the symbolic window for the already chosen tool; 1B.5: no.
#   tool_selector.py:2824-2828 (5 lines) E898 caller comment (comment only); 1B.5: no.
#   app.py:3145-3171 (27 lines) E889 item 3 + the E900 trio gate in _khung_tu_ke_hoach: reads plan
#     time_result / filters / the adapter end date only, formats the frame line; 1B.5: no.
#   app.py:5286-5298 (13 lines) E900 _ke_pi copy of the resolved het_ca hours, gated on the
#     time_window end symbol; 1B.5: no.
#   app.py:5679-5691 (13 lines) E900 _ke_ds copy, same gate; 1B.5: no.
# Net growth per S2: tool_selector +15 E898 (rest merge), app.py +24 E889 +35 E900 (rest merge).
# GS E957: dot-18 candidate lines (dot18 day-start + E926/E928/E937/E942-A1/F1b/F1b2/E941): tool_selector 5047, app.py 8157.
for rel, want in (("app/planner/tool_selector.py", 5047), ("app/app.py", 8157)):
    with open(os.path.join(BACKEND, rel), encoding="utf-8") as f:
        n = sum(1 for _ in f)
    check("%s giu nguyen %d dong" % (rel, want), n == want, n)

print("B12_VET_V13: %d/%d ca dung" % (total - fails, total))
print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)
