"""1B-G6b-r (GS-QUYET E30): scope inheritance without the LLM's tham_chieu_cau_truoc flag.

A turn inherits pham_vi / hien_thi from last_scope_frame when the LLM flags a follow-up, OR
when (a) its tool reads the same entity as the latest data turn (ctx last_entity), (b) the
question states no value for that key, and (c) its frame names no metric and no object.

Input classes: flag off + all three conditions (inherits), other entity (no), no data turn
yet (no), own object named (no), own metric named (no), key stated (stated value wins),
flag on (inherits as before), other tool whose cong_cu lacks the key (no).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app.planner.hieu_cau import _khoa_ontology, kiem_khung  # noqa: E402

errors = []
total = 0


def check(name, ok):
    global total
    total += 1
    if not ok:
        errors.append(name)
        print("SAI:", name)


PREV = {"pham_vi": {"loai_nhap": {"gia_tri": "mua"}}, "hien_thi": {"ten_ma": "ten"}}


def frame(question, tool="nhap_kho", last_entity="goods_receipt", flag=False, khung_truoc=PREV, **extra):
    khung = {"loai_cau": "data", "chu_the": "he_thong", "tham_chieu_cau_truoc": flag}
    khung.update(extra)
    obj = {"kind": "data", "tool": tool, "args": {}, "missing": [], "khung": khung}
    ctx = {"last_entity": last_entity} if last_entity else {}
    return kiem_khung(obj, question, ctx, khung_truoc=khung_truoc) or {}


def scope(k):
    return ((k.get("pham_vi") or {}).get("loai_nhap") or {}).get("gia_tri")


def display(k):
    return (k.get("hien_thi") or {}).get("ten_ma")


# (a)+(b)+(c) without the flag: the "TMS thang 10" turn after a display-only follow-up
k = frame("TMS tháng 10")
check("same_entity_inherits_scope", scope(k) == "mua")
check("same_entity_inherits_display", display(k) == "ten")

# (a) fails: the latest data turn read another entity
k = frame("TMS tháng 10", last_entity="defect")
check("other_entity_no_scope", scope(k) is None)
check("other_entity_no_display", display(k) is None)

# (a) fails: no data turn yet
k = frame("TMS tháng 10", last_entity=None)
check("no_data_turn_no_scope", scope(k) is None)

# (c) fails: the question names an object of its own
k = frame("10101-C01 tháng 10", doi_tuong=[{"nguyen_van": "10101-C01", "loai": "vat_tu"}])
check("own_object_precondition", bool(k.get("doi_tuong")))
check("own_object_no_scope", scope(k) is None)

# (c) fails: the question names a metric of its own
metric = sorted(_khoa_ontology("metrics"))[0]
k = frame("TMS tháng 10", chi_so=[metric])
check("own_metric_precondition", bool(k.get("chi_so")))
check("own_metric_no_scope", scope(k) is None)

# (b): a key the question states wins over the inherited value
k = frame("nhập sản xuất TMS tháng 10",
          pham_vi={"loai_nhap": {"gia_tri": "san_xuat", "nguyen_van": "nhập sản xuất"}})
check("stated_key_wins", scope(k) == "san_xuat")

# flag on keeps the old behaviour, even with another latest entity
k = frame("TMS tháng 10", last_entity="defect", flag=True)
check("flag_still_inherits", scope(k) == "mua")

# negative chain (v_gs_g6_am): loi turn after a purchase turn; loai_nhap is not a loi key
k = frame("TMS tháng 10", tool="loi", last_entity="defect")
check("loi_turn_no_loai_nhap", scope(k) is None)

print("DAT - 0 loi / %d ca" % total if not errors else "HONG - %d loi / %d ca" % (len(errors), total))
sys.exit(1 if errors else 0)
