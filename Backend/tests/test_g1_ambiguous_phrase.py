"""1B-G1 (S2): ontology.ambiguous_phrases -> clarify plan listing the candidate tools.

Input classes: data plan on a candidate tool (asks), chat plan with the phrase not understood (asks),
chat plan without it (stands), how-to question (stands), pin of one tool (stands), data plan on a
non-candidate tool (stands), no phrase (stands), vi/en/ko phrases, rendering in three languages.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app.planner import ask_back_reply as abr  # noqa: E402
from app.planner.tool_selector import _ambiguous_ask  # noqa: E402

errors = []
total = 0


def check(name, ok):
    global total
    total += 1
    if not ok:
        errors.append(name)
        print("SAI:", name)


def data(tool):
    return {"kind": "data", "tool": tool, "args": {"factory": "FAC01"}}


NOT_UNDERSTOOD = {"chua_hieu": [{"nguyen_van": "purchase order of TMS", "loai": "khac"}]}

p = _ambiguous_ask(data("hang_dang_ve"), {}, "purchase order of TMS")
check("data_candidate_asks", p and p["kind"] == "clarify" and p["missing"] == ["loai_so_lieu"]
      and p["candidates"] == ["nhap_kho", "hang_dang_ve"] and p["phrase"] == "purchase order")
check("data_candidate_keeps_factory", (p or {}).get("factory") == "FAC01")
check("chat_not_understood_asks", (_ambiguous_ask({"kind": "chat"}, NOT_UNDERSTOOD, "purchase order of TMS")
                                   or {}).get("kind") == "clarify")
check("chat_understood_stands", _ambiguous_ask({"kind": "chat"}, {}, "purchase order of TMS") is None)
check("how_to_stands", _ambiguous_ask({"kind": "chat"}, NOT_UNDERSTOOD, "how do I register a purchase order") is None)
check("pin_incoming_stands", _ambiguous_ask(data("hang_dang_ve"), {}, "purchase orders in transit for TMS") is None)
check("pin_receipt_stands", _ambiguous_ask(data("nhap_kho"), {}, "purchase order receipts in October") is None)
check("other_tool_stands", _ambiguous_ask(data("san_luong"), {}, "purchase order of TMS") is None)
check("no_phrase_stands", _ambiguous_ask(data("nhap_kho"), {}, "warehouse receipts of TMS") is None)
check("about_result_stands", _ambiguous_ask({"kind": "about_result"}, NOT_UNDERSTOOD, "purchase order of TMS") is None)
check("vi_phrase", (_ambiguous_ask(data("nhap_kho"), {}, "đơn mua hàng của TMS") or {}).get("phrase") == "đơn mua hàng")
check("vi_pin_stands", _ambiguous_ask(data("hang_dang_ve"), {}, "PO mua đang về của TMS") is None)
ko = "TMS 발주"
check("ko_phrase", (_ambiguous_ask(data("nhap_kho"), {}, ko) or {}).get("phrase") == "발주")

for loc in ("vi", "en", "ko"):
    txt = abr.compose(loc, {"nha_may_nguyen_van": "TMS"}, [], candidates=["nhap_kho", "hang_dang_ve"],
                      phrase="purchase order")
    check("render_" + loc, "purchase order" in txt and "TMS" in txt and txt.count("“") == 1)
check("render_one_candidate_falls_back", "purchase order" not in abr.compose(
    "en", {}, [], candidates=["nhap_kho"], phrase="purchase order"))

print("DAT - 0 loi / %d ca" % total if not errors else "HONG - %d loi / %d ca" % (len(errors), total))
sys.exit(1 if errors else 0)
