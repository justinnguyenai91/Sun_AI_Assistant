"""gop-2610-fix-t1 (tester Sonnet): canh cho cu_sang_moi_c34 (B93 dich ban ghim) va 2 ma cau OEE moi.
Chay: cd Backend && python tests/test_gop2610_fix_t1.py   (khong mang/DB/Docker/Groq)
Muc tieu: phep dich KHONG che hoi quy that - 0 that giu nguyen, so khac 0 giu nguyen, khoa khac, cot tron, kieu cot."""
import copy
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from _khung_chung import cu_sang_moi_c34  # noqa: E402

fails = 0


def check(ten, cond):
    global fails
    if not cond:
        fails += 1
        print("SAI ", ten)


def body(rows, typ="number", al="right", cols=("totalPlanQty",)):
    return {"planner_result": {"data": copy.deepcopy(rows)},
            "blocks": [{"type": "table",
                        "columns": [{"key": "lineCode", "type": "text", "align": "left"}] +
                                   [{"key": c, "type": typ, "align": al} for c in cols],
                        "rows": copy.deepcopy(rows)}]}


# L1: 0 that (moi cung 0) -> giu nguyen, khong bi doi thanh None
cu = body([{"lineCode": "A", "totalPlanQty": 0.0}])
moi = body([{"lineCode": "A", "totalPlanQty": 0.0}])
check("L1 0 that / moi 0 -> cu_sang_moi giu 0", cu_sang_moi_c34(cu, moi) == moi)
check("L1 0 that: dich KHONG tao None", cu_sang_moi_c34(cu, moi)["planner_result"]["data"][0]["totalPlanQty"] == 0.0)
# L1b: san pham hoi quy 0 that -> None: dich quy ve None => khong the bat o day (gioi han da biet); ghi nhan bang chung
moi_xau = body([{"lineCode": "A", "totalPlanQty": None}], "text", "left")
print("INFO L1b 0 that->None san pham: dich bao khop (gioi han da biet, C34 bat):", cu_sang_moi_c34(cu, moi_xau) == moi_xau)

# L2: cot tron None va so: dong co so van phai y het; chi 0->None theo dong, kieu cot KHONG doi (con so)
cu = body([{"lineCode": "A", "totalPlanQty": 0.0}, {"lineCode": "B", "totalPlanQty": 5.0}])
moi = body([{"lineCode": "A", "totalPlanQty": None}, {"lineCode": "B", "totalPlanQty": 5.0}])
d = cu_sang_moi_c34(cu, moi)
check("L2 tron: dong B giu 5.0", d["planner_result"]["data"][1]["totalPlanQty"] == 5.0)
check("L2 tron: kieu cot van number/right", d["blocks"][0]["columns"][1]["type"] == "number")
check("L2 tron: A 0->None", d["planner_result"]["data"][0]["totalPlanQty"] is None)
moi_sai = body([{"lineCode": "A", "totalPlanQty": None}, {"lineCode": "B", "totalPlanQty": 6.0}])
check("L2 tron: B 5.0 vs moi 6.0 -> van lech", cu_sang_moi_c34(cu, moi_sai) != moi_sai)
moi_sai2 = body([{"lineCode": "A", "totalPlanQty": None}, {"lineCode": "B", "totalPlanQty": None}])
check("L2 tron: B 5.0 -> None (mat so that) -> van lech", cu_sang_moi_c34(cu, moi_sai2) != moi_sai2)

# L2c: cot tron, san pham doi kieu cot sang text/left (sai) -> van lech, khong duoc dich forgive
cu = body([{"lineCode": "A", "totalPlanQty": 0.0}, {"lineCode": "B", "totalPlanQty": 5.0}])
moi_txt = body([{"lineCode": "A", "totalPlanQty": None}, {"lineCode": "B", "totalPlanQty": 5.0}], "text", "left")
check("L2c tron: moi text/left -> van lech", cu_sang_moi_c34(cu, moi_txt) != moi_txt)
# L2d: cot toan None nhung cu kieu khac number/right (percent/right, date/left) -> khong doi kieu
for typ, al in (("percent", "right"), ("date", "left"), ("number", "left")):
    cu = body([{"lineCode": "A", "totalPlanQty": None}], typ, al)
    moi = body([{"lineCode": "A", "totalPlanQty": None}], "text", "left")
    check("L2d cu %s/%s toan None -> moi text/left van lech" % (typ, al), cu_sang_moi_c34(cu, moi) != moi)

# L3: khoa tong khac (khong thuoc C34_TONG): 0 -> None KHONG duoc dich
for k in ("totalFooQty", "orderCount", "defect_percent", "workMinutes", "totalPlanQtyX"):
    cu = body([{"lineCode": "A", k: 0}], cols=(k,))
    moi = body([{"lineCode": "A", k: None}], "text", "left", cols=(k,))
    check("L3 khoa %s 0->None van lech" % k, cu_sang_moi_c34(cu, moi) != moi)

# L4: ca 3 khoa tong; moi khoa dich rieng; 5 (so that) thanh None van lech
cols = ("totalPlanQty", "totalActualQty", "totalDefectQty")
cu = body([{"lineCode": "A", "totalPlanQty": 0.0, "totalActualQty": 7.0, "totalDefectQty": 0}], cols=cols)
moi = body([{"lineCode": "A", "totalPlanQty": None, "totalActualQty": 7.0, "totalDefectQty": None}], cols=cols)
check("L4 dich dung 2 o 0", cu_sang_moi_c34(cu, moi)["planner_result"]["data"] == moi["planner_result"]["data"])
moi2 = body([{"lineCode": "A", "totalPlanQty": None, "totalActualQty": None, "totalDefectQty": None}], cols=cols)
check("L4 actual 7.0->None van lech", cu_sang_moi_c34(cu, moi2)["planner_result"]["data"] != moi2["planner_result"]["data"])

# L5: so dong khac nhau / thu tu dong doi / khoa ngoai khac gia tri -> van lech
cu = body([{"lineCode": "A", "totalPlanQty": 0.0}, {"lineCode": "B", "totalPlanQty": 0.0}])
moi = body([{"lineCode": "A", "totalPlanQty": None}])
check("L5 thieu dong -> van lech", cu_sang_moi_c34(cu, moi) != moi)
moi = body([{"lineCode": "A", "totalPlanQty": None}, {"lineCode": "C", "totalPlanQty": None}])
check("L5 line C khac B -> van lech", cu_sang_moi_c34(cu, moi) != moi)

# L6: cot co so that o ban moi nhung cu 0: kieu cot KHONG doi sang text
cu = body([{"lineCode": "A", "totalPlanQty": 0.0}])
moi = body([{"lineCode": "A", "totalPlanQty": 3.0}])
d = cu_sang_moi_c34(cu, moi)
check("L6 moi 3.0 / cu 0 -> van lech", d != moi)
check("L6 kieu cot cu khong bi doi", d["blocks"][0]["columns"][1]["type"] == "number")
# L6b: cot toan None nhung moi con number/right (khong doi kieu) -> van lech kieu
moi = body([{"lineCode": "A", "totalPlanQty": None}], "number", "right")
check("L6b moi None nhung number/right: dich dua cu ve text/left -> lech", cu_sang_moi_c34(cu, moi) != moi or
      cu_sang_moi_c34(cu, moi)["blocks"][0]["columns"][1]["type"] == "number")

# L7: bool, chuoi "0", "0.0", NaN khong duoc coi la 0 so
for v in (False, "0", "0.0", float("nan")):
    cu = body([{"lineCode": "A", "totalPlanQty": v}])
    moi = body([{"lineCode": "A", "totalPlanQty": None}], "text", "left")
    check("L7 gia tri %r->None van lech" % (v,), cu_sang_moi_c34(cu, moi) != moi)

# L8: ban goc khong bi sua tai cho (deepcopy)
cu = body([{"lineCode": "A", "totalPlanQty": 0.0}])
snap = copy.deepcopy(cu)
cu_sang_moi_c34(cu, body([{"lineCode": "A", "totalPlanQty": None}], "text", "left"))
check("L8 khong sua dau vao", cu == snap)

# Hai ma cau OEE moi: du vi/en/ko, co n/m, khong lan chu Viet o en, co Han o ko, khong tran tham so
from app.ai import khung_tra_loi as ktl  # noqa: E402
import re  # noqa: E402
dau_vi = re.compile("[ăâđêôơưàáạảãầấậẩẫằắặẳẵèéẹẻẽềếệểễìíịỉĩòóọỏõồốộổỗờớợởỡùúụủũừứựửữỳýỵỷỹ]", re.I)
han = re.compile("[가-힣]")
for ma in ("oee_lich_thieu_tg", "oee_lenh_thieu_kh"):
    for lg in ("vi", "en", "ko"):
        s = ktl.cau(ma, lg, f="FAC01", n=2, m=7)
        check("%s %s co FAC01 2/7" % (ma, lg), "FAC01" in s and "2/7" in s)
        check("%s %s khong con %%" % (ma, lg), "%(" not in s)
        if lg == "en":
            check("%s en khong dau Viet/Han" % ma, not dau_vi.search(s) and not han.search(s))
        if lg == "ko":
            check("%s ko co chu Han, khong dau Viet" % ma, bool(han.search(s)) and not dau_vi.search(s))
    check("%s ko khac en" % ma, ktl.cau(ma, "ko", f="F", n=1, m=2) != ktl.cau(ma, "en", f="F", n=1, m=2))
    check("%s n=0 m=0 khong no" % ma, "0/0" in ktl.cau(ma, "vi", f="F", n=0, m=0))

# nguon: oee_service khong con cau nguoi dung dung tay cho 2 nhanh
src = open(os.path.join(os.path.dirname(HERE), "app", "adapters", "oee_service.py"), encoding="utf-8").read()
check("oee_service khong mark_note", "mark_note(" not in src)
check("oee_service dung 2 ma", 'ghi_cau("oee_lich_thieu_tg"' in src and 'ghi_cau("oee_lenh_thieu_kh"' in src)

if fails:
    print("HONG — %d loi" % fails)
    sys.exit(1)
print("DAT — 0 loi")
