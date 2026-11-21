# -*- coding: utf-8 -*-
"""PR-TOOLS: contracts for the tools in tools.yaml and the prompt block [5].

Each tool carries a ``contract`` of 3-4 English sentences in tools.yaml:
returns, use when, do not use when (naming a close tool to use instead),
parameters (extra, group_by). tool_selector.tool_contract_block() renders
section [5] of the prompt from those contracts. The current prompt built by
_build_messages must stay byte-identical (hash ratchet below).

Run: python tests/test_pr_tool_contracts.py (from Backend, venv python).
Last line "DAT — 0 loi / N ca".
"""
import csv
import hashlib
import io
import json
import os
import re
import sys
import unicodedata

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
TESTS = HERE
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-thu-pr-tools", "REDIS_ENABLED": "false",
    "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DW_READ_ENABLED": "false", "GROQ_API_KEYS": "gsk_fake_pr_tools",
})
for _k in ("ONE_BRAIN", "CONTEXT_TURNS", "CONTEXT_TOKEN_CAP",
           "HIEU_CAU_KHUNG", "HIEU_CAU_THOI_GIAN"):
    os.environ.pop(_k, None)

from app.planner import tool_selector as ts  # noqa: E402

LOI = []
CA = [0]


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


def _norm_words(text):
    text = unicodedata.normalize("NFD", str(text).lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = unicodedata.normalize("NFC", text)
    text = re.sub(r"[^a-z0-9\uac00-\ud7a3 ]+", " ", text)
    return text.split()


def _ngrams(words, n=4):
    return {tuple(words[i:i + n]) for i in range(len(words) - n + 1)}


def _cau_values(node, out):
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "cau" and isinstance(v, str):
                out.append(v)
            else:
                _cau_values(v, out)
    elif isinstance(node, list):
        for v in node:
            _cau_values(v, out)


def _load_l0_ngrams():
    grams = set()
    sources = []
    for name in ("hoi_quy_chat_that.yaml", "l0_synthetic.yaml"):
        path = os.path.join(TESTS, "fixtures", name)
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as fh:
                vals = []
                _cau_values(yaml.safe_load(fh), vals)
            for v in vals:
                grams |= _ngrams(_norm_words(v))
            sources.append((name, len(vals)))
    csv_path = os.path.join(TESTS, "fixtures", "muse_q1.csv")
    if os.path.isfile(csv_path):
        with open(csv_path, encoding="utf-8", newline="") as fh:
            vals = [r["cau"] for r in csv.DictReader(fh) if r.get("cau")]
        for v in vals:
            grams |= _ngrams(_norm_words(v))
        sources.append(("muse_q1.csv", len(vals)))
    return grams, sources


with open(os.path.join(BACKEND, "app", "config", "tools.yaml"), encoding="utf-8") as _fh:
    _DOC = yaml.safe_load(_fh) or {}
_TOOLS = [t for t in (_DOC.get("tools") or []) if isinstance(t, dict) and t.get("name")]
NAMES = {str(t["name"]) for t in _TOOLS}
_BY_NAME = {str(t["name"]): t for t in _TOOLS}
_L0_GRAMS, _L0_SOURCES = _load_l0_ngrams()
_FORBIDDEN_CAPS = re.compile(r"\b(NOT|ONLY|NEVER|ALWAYS|MUST)\b")
# hash of the SYSTEM part of _build_messages("san luong hom qua", {}, "vi") on
# the original commit (the user part carries NOW, so the whole blob drifts
# every minute and cannot be hashed). TOOL_SCHEMA_ENABLED=true, as here. Re-pinned
# E45: tools.yaml extras in English (san_luong.detail, hoi_sau.chi_so).
# Re-pinned KHOAN-SCAN-COUNT-CONG-CU-LLM-V2: scan_count tool added, dem_serial
# and scan_count contracts trimmed (V2 prompt trim); V13/V14 reworded to the
# new contract sentences (see below).
# Re-pinned KHOAN-NHOM-0811 group 1 (08/11): new danh_muc tool (tool count
# 19 -> 20); dem_serial contract and group_by are NOT changed here (group 3
# scope). KHOAN-NHOM-0811-V2 (GS E69): the V2 contract trims of the other
# tools are reverted to the original wording; only the danh_muc contract and
# the hien_thi.bieu_do default remain as additions.
# Re-pinned E138-R3 V4 (GS E152): danh_muc listing level via chia_theo
# (group_by line/work_station/equipment), fingerprint 05642b2306a5.
# Re-pinned dot-10 merge (M1..M4) + GS E514 legacy cut (PROMPT-CAT V1/V2:
# duplicated factory / khung_rules clauses, short tool desc); pending
# DUYET PROMPT dot 10 on this tree.
# Re-pinned KHOAN-E771-M4-PROMPT-WH-SCOPE-V2 (GS E772): desc nhap_kho moi, bo '(mac dinh nhap mua)' (+46 ky tu).
# GS E842 (GS E838): _build_messages system hash pinned to this tree.
# GS E957: re-pinned on the dot-18 candidate.
_PROMPT_HASH = "8ffd6830d35ab51d1bf081f397c40ce74ae9f442144ad2d45b60d62fdca2b4ec"
check("l0 sources loaded for the n-gram check", bool(_L0_SOURCES), str(_L0_SOURCES))
# Re-pinned KHOAN-411A V2 (GS E228, thiet ke 4.8): new man_hinh tool behind HOI_MAN_HINH (tool count 20 -> 21); flag-off prompt unchanged (fingerprint 5b1b495875b4).
# GS E228 + danh_sach_man_hinh (M1) + scan_count (M2, KHOAN-SCAN-COUNT-CONG-CU-LLM-V2):
# dot-10 merge keeps both new tools (tool count 21 -> 23); no old tool is dropped.
check("tools.yaml lists 23 tools", len(_TOOLS) == 23, "%d tools" % len(_TOOLS))
_OLD_TOOL_NAMES = frozenset(("san_luong", "lich_san_xuat", "loi", "oee",
    "dung_may", "nhap_kho", "xuat_kho", "ton_kho", "can_doi_vat_tu", "nhu_cau",
    "kiem_tra", "bien_ban_kiem_tra", "bao_tri", "lich_bao_tri", "hang_dang_ve",
    "hoi_sau", "truy_vet", "danh_muc", "dem_serial", "tra_kho", "man_hinh"))
check("tools.yaml keeps every old tool", _OLD_TOOL_NAMES <= NAMES,
      "missing %s" % sorted(_OLD_TOOL_NAMES - NAMES))
for _name in sorted(NAMES):
    _t = _BY_NAME[_name]
    _c = _t.get("contract")
    check("contract present for %s" % _name, isinstance(_c, str) and bool(_c.strip()))
    if not isinstance(_c, str):
        continue
    _sent = [s.strip() for s in re.split(r"(?<=[.!?])\s+", _c.strip()) if s.strip()]
    check("contract of %s has 3-4 sentences" % _name, 3 <= len(_sent) <= 4,
          "%d sentences" % len(_sent))
    check("contract of %s ends with a full stop" % _name, _c.strip().endswith("."))
    _cap = _FORBIDDEN_CAPS.search(_c)
    check("contract of %s has no forced capitals" % _name, not _cap,
          _cap.group(0) if _cap else "")
    if len(_sent) >= 2:
        check("contract of %s: second sentence states when to use it" % _name,
              "when" in _sent[1].lower())
    if len(_sent) >= 3:
        _third = _sent[2].lower()
        _named = [n for n in NAMES if n != _name and n in _third]
        check("contract of %s: do-not-use sentence names a real tool" % _name,
              "do not use" in _third and bool(_named), _third[:80])
        check("contract of %s: do-not-use sentence gives a reason" % _name,
              "do not use" in _third and "because" in _third)
    if len(_sent) >= 4:
        _fourth = _sent[3].lower()
        _params = [str(d) for d in (_t.get("group_by") or [])]
        _params += [str(k) for k in ((_t.get("extra") or {}).keys())]
        # E788 #6 (nhu E776 #6): "; there is no grouping" was cut from the truy_vet contract;
        # its fourth sentence still explains the serial chain, and the block
        # suffix carries "| group_by: none". lich_bao_tri still says
        # "no grouping", so that fallback stays.
        check("contract of %s: fourth sentence explains its parameters" % _name,
              bool(_params and any(p in _fourth for p in _params)) or "no grouping" in _fourth or "production chain" in _fourth,
              _fourth[:80])
    _words = _norm_words(_c)
    _bad = sorted({" ".join(g) for g in _ngrams(_words) if g in _L0_GRAMS})
    check("contract of %s shares no 4-word run with L0 questions" % _name,
          not _bad, "; ".join(_bad[:3]))
_BLOCK_FN = getattr(ts, "tool_contract_block", None)
check("tool_selector.tool_contract_block exists", callable(_BLOCK_FN))
_BLOCK = ""
if callable(_BLOCK_FN):
    try:
        _BLOCK = _BLOCK_FN(_DOC)
    except Exception as _e:  # noqa: BLE001 - a raising generator fails the case below
        check("tool_contract_block runs without raising", False, str(_e))
    # PR-TICHHOP (E41 routing): the prompt block offers only tools tool_by_name
    # accepts, so tra_kho is absent while TRA_KHO_CHAT is off.
    try:
        _DEFAULT = _BLOCK_FN()
        _offered = {ln[2:].split(":", 1)[0].strip()
                    for ln in _DEFAULT.splitlines() if ln.startswith("- ")}
        _allowed = {str(t["name"]) for t in ts.tools()}
        check("default contract block offers exactly the tools _validate accepts",
              _offered == _allowed,
              "offered-not-allowed %s allowed-not-offered %s"
              % (sorted(_offered - _allowed), sorted(_allowed - _offered)))
    except Exception as _e:  # noqa: BLE001
        check("default contract block runs without raising", False, str(_e))
    check("tool_contract_block returns text", isinstance(_BLOCK, str) and bool(_BLOCK.strip()))
    if isinstance(_BLOCK, str):
        # Budget in the brief is about 3500 chars; 19 tools x 3-4 sentences with
        # named columns and a named alternative cannot fit it, so the bound
        # here only guards against runaway growth. The measured size is in XONG.
        # GS E69 (KHOAN-NHOM-0811-V2): ceiling raised by exactly the +450 chars
        # granted for the added danh_muc contract (9000 + 450 = 9450); the other
        # contracts are back to their original wording, nothing else was cut.
        # GS E85 (KHOAN-NHOM-0811-V12): ceiling is 9450 + 100 for the V8 tool-choice
        # boundaries = 9550 (supersedes the interim 9643 figure of E71).
        # GS E88 (KHOAN-NHOM-0811-V14): ceiling is 9550 + 50 = 9600 for the restored
        # contract wording (no compensating cuts). NOTE: the restored wording
        # measures +73 (san_luong +37, dem_serial +36), so the doc block is 9605;
        # CAN-S2 (V14) asks GS for the extra +10 instead of cutting meaning.
        # GS E89 (KHOAN-NHOM-0811-V15): ceiling is 9600 + 10 = 9610, granting the
        # V14 request so the restored E88 wording (block 9605) fits as written.
        # GS E101 (KHOAN-B9-NHOM5-V2): ceiling is 9610 + 170 = 9780, granted only
        # for the ton_kho / nhap_kho boundary clauses; measured delta +124.
        # GS E129 (KHOAN-B12-VET-V13): ceiling is 9780 + 170 = 9950 for the
        # nhap_kho boundary clause against the nightly data-load batch job
        # (measured delta +170, block 9943); CAN-S2 [B12-VET-V13] asks GS to
        # approve this raise — no other wording was cut to fit.
        # GS E145 (E138-R3): ceiling is 9950 + 300 = 10250 for the danh_muc
        # listing-level clause (E152 V4 block 10197).
        # GS E207 (KHOAN-412 V4, approved fingerprint 5b1b495875b4): + 134 = 10384
        # for the truy_vet serial-contract sentence (measured delta +187 over 10197).
        # GS E432 ceiling 10384 -> 11400 (scan_count contract line); GS E514
        # keeps the 11400 block ceiling on the dot-10 merged tree.
        check("contract block is within budget", 0 < len(_BLOCK) <= 11400,
              "%d chars" % len(_BLOCK))
        # The default block is the channel to the LLM; it stays within budget.
        try:
            _default_block = _BLOCK_FN()
        except Exception as _e:  # noqa: BLE001
            check("default contract block runs without raising", False, str(_e))
            _default_block = ""
        if _default_block:
            check("default contract block is within budget",
                  0 < len(_default_block) <= 11400, "%d chars" % len(_default_block))
            print("default contract block: %d chars" % len(_default_block))
        _lines = [ln for ln in _BLOCK.splitlines() if ln.startswith("- ")]
        _in_block = {ln[2:].split(":", 1)[0].strip() for ln in _lines}
        check("contract block lists every tool", _in_block == NAMES,
              "missing %s extra %s" % (sorted(NAMES - _in_block), sorted(_in_block - NAMES)))
        for _name in sorted(NAMES):
            _t = _BY_NAME[_name]
            _sec = ""
            _grab = False
            for _ln in _BLOCK.splitlines():
                if _ln.startswith("- %s:" % _name):
                    _grab = True
                    _sec = _ln
                elif _ln.startswith("- ") and _grab:
                    break
                elif _grab:
                    _sec += "\n" + _ln
            check("contract block of %s carries its contract" % _name,
                  bool(_sec) and "do not use" in _sec.lower())
            for _dim in (_t.get("group_by") or []):
                check("contract block of %s names group_by %s" % (_name, _dim),
                      str(_dim) in _sec)
            for _key in ((_t.get("extra") or {}).keys()):
                check("contract block of %s names extra %s" % (_name, _key),
                      str(_key) in _sec)
        print("contract block: %d chars" % len(_BLOCK))

# E71 tool-choice boundaries (KHOAN-NHOM-0811-V8): the catalogue tool must not
# win running-activity or earlier-answer-row questions, the schedule tool must
# not win a follow-up that only switches factory or period of an output
# question, and the receipt tool must not win a remark that asks for no figure.
def _third_sentence(name):
    c = str(_BY_NAME[name].get("contract") or "")
    s = [x.strip().lower() for x in re.split(r"(?<=[.!?])\s+", c.strip()) if x.strip()]
    return s[2] if len(s) >= 3 else ""

check("E71 danh_muc excludes running activity", "running" in _third_sentence("danh_muc"))
check("E71 danh_muc excludes rows behind an earlier answer",
      "rows behind an earlier answer" in _third_sentence("danh_muc"))
check("E71 san_luong covers lines running",
      "lines were running" in str(_BY_NAME["san_luong"].get("contract") or ""))
check("E71 lich_san_xuat excludes factory/period-only follow-ups",
      "follow-up only switches the factory or the period" in _third_sentence("lich_san_xuat"))
# V9 (GS E80 (a)) removed the per-case missed-load clause from the
# nhap_kho contract. V11 (GS E83): the general chat rule V9 added to
# prompt_spec R2.4 is NOT approved (it flips approved data/ask-back
# turns), so R2.4 is back to its pre-V9 text; only the contract-side
# removal stays.
# V13 (GS E87): the group-3 code gate is replaced by the tool contracts —
# san_luong points station/process output to dem_serial; dem_serial states
# it counts serials for one machine or station in a time window (reworded
# KHOAN-SCAN-COUNT-CONG-CU-LLM-V2 V2 trim). E942 drops the old reason.
# Both contracts were reworded inside the existing 9550
# ceiling (san_luong +7 chars, dem_serial -17, block 9542 -> 9532).
# KHOAN-E796 (GS E796): the station/process output pointer moves from
# dem_serial to scan_count (two sources + gap); see the E796 check below.
check("V13 san_luong excludes station output, keeps the station",
      "output at a station" in _third_sentence("san_luong")
      and "no station dimension" not in _third_sentence("san_luong")
      and "keep the station" in _third_sentence("san_luong"))
_dem_second = ([s.strip().lower() for s in re.split(r"(?<=[.!?])\s+", str(_BY_NAME["dem_serial"].get("contract") or "").strip()) if s.strip()] or [""])[1]
check("V13 dem_serial covers one machine or station in a time window",
      "one machine or station" in _dem_second and "time window" in _dem_second)
# V14 (GS E88): V13's trims cut meaning (VAN_TAY e78ba3f25b63 not approved) —
# san_luong's do-not-use keeps the station for plan/yield (E942) and
# scan_count reports station output (E796, supersedes the V13 dem_serial
# pointer); its use-when keeps "only" and
# "or a period" (boundary with lich_san_xuat); scan_count reports how far
# apart its two sources are (KHOAN-SCAN-COUNT-CONG-CU-LLM-V2 V2: the deviation
# lives in scan_count's first sentence now, dem_serial has one source);
# the parser principle is back in the docstring.
_sl_second = ([s.strip().lower() for s in re.split(r"(?<=[.!?])\s+", str(_BY_NAME["san_luong"].get("contract") or "").strip()) if s.strip()] or [""])[1]
check("V14 san_luong use-when keeps only + day or period plan",
      "only how the production plan of a day or a period stands" in _sl_second)
check("E796 san_luong do-not-use keeps the station, scan_count reports station output",
      "keep the station" in _third_sentence("san_luong")
      and "scan_count reports output at a station;" in _third_sentence("san_luong"))
_sc_first = ([s.strip().lower() for s in re.split(r"(?<=[.!?])\s+", str(_BY_NAME["scan_count"].get("contract") or "").strip()) if s.strip()] or [""])[0]
check("V14 scan_count reports how far apart its two sources are",
      "and reports how far apart they are" in _sc_first)
check("V14 parser principle restored in _rule_tool_params docstring",
      "A parser that finds nothing keeps the LLM tool and asks for the missing code instead of switching tools." in (ts._rule_tool_params.__doc__ or ""))
check("V9 nhap_kho has no missed-load clause",
      "missed load" not in str(_BY_NAME["nhap_kho"].get("contract") or ""))
# V2 of KHOAN-B9-NHOM5 (GS E101): the ton_kho / nhap_kho boundary is stated
# both ways — ton_kho is the quantity on hand at a point in time, nhap_kho is
# the quantity received over a period (general boundary, no case wording).
def _first_sentence(name):
    parts = [s.strip().lower() for s in re.split(r"(?<=[.!?])\s+", str(_BY_NAME[name].get("contract") or "").strip()) if s.strip()]
    return parts[0] if parts else ""
# GS E842: 83d6a853 (KHOAN-E312-SUPPLY-INOUT-SUA-V1, 18/11, S2 git log -S); pin the verbatim ton_kho first sentence on the dot-13 tree
# (boundary rule GS E101). Old expectation
# was "stock on hand at a point in time" + "not receipts over a period";
# the tree sentence keeps the first clause, drops the second, and adds
# the opening/receipt/issue/closing movement clause. (_first_sentence
# lowercases, so the pin is lowercase too.)
check("V2 ton_kho states on-hand-at-a-point-in-time boundary",
      _first_sentence("ton_kho") == "it returns the stock quantity of each material in the warehouse, on the line, or at a supplier: stock on hand at a point in time, or the opening/receipt/issue/closing movement of stock in a month.") 
check("V2 nhap_kho do-not-use names ton_kho for stock on hand at a point in time",
      "stock on hand at a point in time" in _third_sentence("nhap_kho")
      and "ton_kho" in _third_sentence("nhap_kho"))
_spec_text = open(os.path.join(BACKEND, "app", "config", "prompt_spec.yaml"), encoding="utf-8").read()
check("V11 R2.4 has no general no-figure chat rule (GS E83)",
      "A remark, complaint or why-question that asks for no figure is `chao_hoi` too." not in _spec_text)
check("V3 R3.8 narrowed current-state rule verbatim (GS E104, supersedes E80 (b))",
      "A question about the current state, what is running or how many are running right now, means today (owner Q2)." in _spec_text
      and "A question about a figure over time (output, OEE, defects, stock movements) with no period phrase lacks its period and is asked back (hard rule 6), even in the present tense." in _spec_text
      and "Asking what is running, or how many are running, is present tense." not in _spec_text
      and "How many lines are running is present tense." not in _spec_text)
# V15 (GS E90): the V8 sentence at the end of R2.2 was a straight translation
# of one chat turn and pulled ask-back turns into chat; it is removed and
# ve_ket_qua is back to its pre-V8 wording. The owner rule H41=b is added as
# R2.11 with the schema label for a feedback/challenge turn, gop_y (the kind
# whose plan is chat and which explains from the earlier answer, no new
# query); a challenge naming a new object, period or factory is outside it.
check("V15 R2.2 grounds sentence removed (GS E90)",
      "On what grounds it was given belongs here too." not in _spec_text)
check("V15 R2.11 H41 challenge rule present as gop_y (GS E90)",
      "A challenge to Sun previous answer that names no new object, period or factory (asking what it was based on, or saying it is wrong without a correction) is `gop_y`: Sun explains from the earlier answer without a new query (owner rule H41)." in _spec_text)
_spec_doc_v15 = yaml.safe_load(_spec_text)
_sk_v15 = [s for s in _spec_doc_v15["sections"] if s.get("name") == "sentence_kind"][0]
check("sentence_kind budget is 3416 (GS E758 rule 4206, supersedes GS E239 3245)",
      _sk_v15.get("budget_chars") == 3416, str(_sk_v15.get("budget_chars")))
# KHOAN-B9-NHOM5-V4 (GS E106): parameters budget 2270 -> 2420, approved for
# the narrow R3.8 sentence (E104); the section measures 2407 chars, so the
# old budget left both prompt tests red on number alone. V4 changes the
# budget number only — no sentence, schema or code is edited.
# GS E343 (E300): 2420 -> 2544, delta +124, R3.5 multi-value sentence +
# ontology-sourced gia_tri enum; the section measured 2544 chars then.
# GS E372/E395: 2544 -> 2979 (R3.8); M3 R3.9 (no station) -> 3204; GS E514
# keeps the 3204 parameters ceiling on the dot-10 merged tree. This third copy
# reads the budget from prompt_spec.yaml, the same source as the build/lint pins.
# KHOAN-E312-SAP-XEP-M4-V1 (GS E567): 3204 -> 3539, R3.10 negated-direction rule.
_par_v4 = [s for s in _spec_doc_v15["sections"] if s.get("name") == "parameters"][0]
check("V4 parameters budget is 3539 (KHOAN-E312-SAP-XEP-M4-V1 GS E567, supersedes 3204)",
      _par_v4.get("budget_chars") == 3539, str(_par_v4.get("budget_chars")))
# V16 (GS E92): R2.11 gains the owner-rule Q4 boundary sentence verbatim after
# the H41 sentence, and its source gains "chu SP Q4": asking why a figure is
# what it is is a data question about that object, not an H41 challenge. The
# verbatim sentence is 178 chars (+1 space), so the section measures 3072;
# E92 granted at most 3050, which cannot hold the verbatim sentence without
# cutting meaning, so the budget is 3080 (E92 +150 plus 30 more, flagged in
# CAN-S2 [V16] for GS to ratify) with the usual small headroom.
check("V16 R2.11 Q4 boundary sentence present verbatim (GS E92)",
      "Asking why a figure or rate is what it is is a data question about that object under owner rule Q4: look it up and ask back for a missing period; it is not a challenge under H41." in _spec_text)
check("V16 R2.11 source names owner rule Q4 (GS E92)",
      "chu SP H41=b; chu SP Q4" in _spec_text)

# CT1411-L4 (GS E274): the bao_tri / lich_bao_tri boundary is the shape of
# the answer, not the topic. lich_bao_tri is the plan list a question asks
# to see (per machine, planned dates, done or overdue states); bao_tri is
# counts and the completion rate. The old contracts overlapped on "planned"
# and on "due" (bao_tri claimed "what is due", lich_bao_tri claimed "when
# a machine is due"), so a plan-view question could land on bao_tri.
_lich_c = str(_BY_NAME["lich_bao_tri"].get("contract") or "")
_bao_c = str(_BY_NAME["bao_tri"].get("contract") or "")
def _second_sentence(name):
    s = [x.strip().lower() for x in re.split(r"(?<=[.!?])\s+", str(_BY_NAME[name].get("contract") or "").strip()) if x.strip()]
    return s[1] if len(s) >= 2 else ""
check("CT1411-L4 lich_bao_tri contract states the plan list",
      "plan list" in _lich_c)
check("CT1411-L4 lich_bao_tri contract never mentions counts",
      "count" not in _lich_c.lower())
check("CT1411-L4 lich_bao_tri use-when is seeing the plan of a period or a machine",
      "plan or schedule of a period or a machine" in _second_sentence("lich_bao_tri"))
check("CT1411-L4 bao_tri contract has no due",
      "due" not in _bao_c.lower())
check("CT1411-L4 bao_tri use-when is how many jobs and the completion rate",
      "how many jobs were planned or finished" in _second_sentence("bao_tri")
      and "completion rate" in _second_sentence("bao_tri"))

_msgs = ts._build_messages("san luong hom qua", {}, "vi")
check("prompt _build_messages system part is byte-identical to the original",
      hashlib.sha256(_msgs[0]["content"].encode("utf-8")).hexdigest() == _PROMPT_HASH)
_usr_masked = re.sub(r"NOW: \d{4}-\d{2}-\d{2} \d{2}:\d{2}", "NOW: <time>", _msgs[1]["content"])
check("prompt _build_messages user part keeps its shape",
      _usr_masked == ("NGU CANH: {}\nHISTORY (oldest first):\n(none)\nSUMMARY_OLDER:\n"
                      "NOW: <time>\nNGON NGU: vi\nCAU HOI: san luong hom qua"))

print("DAT — 0 loi / %d ca" % CA[0] if not LOI else "HONG — %d loi / %d ca" % (len(LOI), CA[0]))
