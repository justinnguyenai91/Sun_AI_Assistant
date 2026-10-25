# -*- coding: utf-8 -*-
"""B89 sua (S1, eval 21/10): supplier MES that khong co 'name', chi co englishName / nationalName
-> partner_name phai lay tu do (truoc day rong 100%). Nhan cot partner / partner_name co ten de doc.
Du lieu gia, 0 Groq / MES / DB. Chay: python tests/test_b89_s1fix.py (tu Backend)."""
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters.wh_service import WhService, _ten_doi_tac  # noqa: E402
from app.response_blocks import column_label  # noqa: E402

DAT, HONG = [], []


def check(ten, ok, chi_tiet=""):
    (DAT if ok else HONG).append(ten)
    if not ok:
        print("HONG:", ten, chi_tiet)


# Dang ban ghi MES that (snapshot gr/purchase TMS, eval 21/10): code, englishName, nationalName, type
THAT = {"code": "S001", "englishName": " ABC Vina Co. ", "nationalName": "Công ty ABC", "type": {"code": "SUP"}}
check("MES that -> englishName (strip)", _ten_doi_tac(THAT) == "ABC Vina Co.", _ten_doi_tac(THAT))
check("chi nationalName", _ten_doi_tac({"code": "S2", "nationalName": "동진"}) == "동진")
check("englishName rong -> nationalName", _ten_doi_tac({"englishName": "  ", "nationalName": "Cty B"}) == "Cty B")
check("name uu tien", _ten_doi_tac({"name": "N", "englishName": "E"}) == "N")
check("name kieu la -> englishName", _ten_doi_tac({"name": {"x": 1}, "englishName": "E"}) == "E")
check("khong co ten nao", _ten_doi_tac({"code": "S3"}) == "")
check("ten so -> rong", _ten_doi_tac({"englishName": 12, "nationalName": None}) == "")
check("supplier khong phai dict", _ten_doi_tac(None) == "" and _ten_doi_tac("S1") == "" and _ten_doi_tac([1]) == "")

gr = WhService._norm_gr([{"grNo": "G1", "supplier": THAT, "planQty": 5, "actualQty": 4}], "purchase")[0]
check("_norm_gr partner_name", gr["partner_name"] == "ABC Vina Co.", gr)
check("_norm_gr partner van la ma", gr["partner"] == "S001", gr)
gi = WhService._norm_gi([{"giNo": "I1", "supplier": {"code": "K9", "nationalName": "Khách K"}}])[0]
check("_norm_gi partner_name", gi["partner_name"] == "Khách K" and gi["partner"] == "K9", gi)
gi2 = WhService._norm_gi([{"giNo": "I2"}])[0]
check("_norm_gi khong supplier", gi2["partner_name"] == "" and gi2["partner"] == "", gi2)

for loc, ma, ten in (("vi", "Mã đối tác", "Tên đối tác"), ("en", "Partner code", "Partner name"),
                     ("ko", "거래처 코드", "거래처명")):  # BAI56 v5: nhan ko that (truoc day ko -> en)
    check("nhan partner " + loc, column_label("partner", loc) == ma, column_label("partner", loc))
    check("nhan partner_name " + loc, column_label("partner_name", loc) == ten, column_label("partner_name", loc))

print("%s — %d loi / %d ca" % ("HONG" if HONG else "DAT", len(HONG), len(DAT) + len(HONG)))
sys.exit(1 if HONG else 0)
