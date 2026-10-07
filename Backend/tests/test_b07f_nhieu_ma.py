# -*- coding: utf-8 -*-
"""B07f — cau GO THANG >= 2 ma cung loai ("line CA01 va line MO01") khong duoc giau ma sau.

Truoc B07f: ten_goi chi biet TEN goi, resolver/LLM lay ma DAU -> chi tra CA01, MO01 bo im lang.
Sau: scope_filters.extract_multi_codes tim moi ma go thang; Planner._ten_goi_bo gop vao khoa bo -> _merge_ten_goi
bo loc khoa do + ghi chu neu du ma (luat B07b/B07b2).

Lop dau vao:
  (a) 2 ma co tu loai moi ma / chi tu loai dau / 3 ma / tu noi , va and & / voi
  (b) trung khac hoa thuong = 1 ma          (c) 1 ma -> giu nguyen, khong ghi chu
  (d) ma nha may canh ma khong tinh          (e) may / cong doan 2 ma
  (f) ke hoach gia LLM (schema) da dien lineCode=CA01 -> bi go, ghi chu "CA01, MO01"; ca duong regex resolver
  (g) _ten_goi_bo san [CA01, RA01] + ma go thang -> du ma, khong trung
  (h) khoa la / gia tri khong phai list bi bo   (i) en/ko khong ma -> {}
  chong bat nham: tu thuong / chu ngan sau "va" khong phai ma
  dot bien (ban sao trong tempfile.mkdtemp()): bo phan gop -> (f) hong; bo mau noi tiep -> (a) hong;
    bo kiem doan giua -> 'hoac' hong; bo kiem cung dang -> FY2026 hong
  vong 2: chu chen giua hai ma (hoac/khong phai/thay vi/so voi/thang 8 va...) -> khong gop; ma tran khac dang -> khong nhan
  vong 2 tester2: BUG-C tu noi KET HOP (dau cach/phay + chu noi) khong duoc _NOI (1 token) nhan dien du la
    liet ke THAT -> mat ma sau lang le, giong loi B07f sua truoc do.
  vong 3 tester3: thu nhieu to hop moi (bien cap 3/4 token, tron EN+VN trong 1 cho noi, thu tu chu/dau cach
    nguoc, khong lam lan processCode<->equipmentCode qua cho noi) — KHONG tim them hong moi o lop nay; giu lam
    hang rao chong hoi quy cho ban sua cuoi cung nay.
Chay:  python tests/test_b07f_nhieu_ma.py   (tu thu muc Backend). Khong goi Groq / MES / DB.
"""
import io
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes  # noqa: E402
from app.planner import scope_filters as sf  # noqa: E402
from app.planner.planner import Planner  # noqa: E402
from app.planner.semantic_resolver import SemanticResolver  # noqa: E402

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
fails = 0
cases = 0


def check(name, cond):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# Khong co MES_FACTORY_BASE_URLS thi is_factory_code coi moi ma dang line la nha may -> dat danh sach that.
_kfc = sf.known_factory_codes
sf.known_factory_codes = lambda: {"FAC01", "DJVN1", "TMS", "DJVN"}
logging.disable(logging.CRITICAL)
emc = sf.extract_multi_codes
P = Planner(SemanticResolver(), None, None)


def schema(q, line="CA01", bo=None, fac="TMS"):
    """Duong chat that: app.py:1799 luon dat _ten_goi_bo (rong khi khong co ten goi)."""
    data_notes.begin()
    tp = {"entity": "production", "tool": "san_luong",
          "args": {"from": "2026-08-01", "to": "2026-08-31", "factory": fac, "line": line}}
    req = {"_tool_plan": tp, "context": {"factoryCode": fac}, "user_input": q, "original_input": q,
           "_ten_goi_bo": {} if bo is None else bo}
    plan = P._semantic_phase(req)
    return plan["params"], [n for n in data_notes.snapshot()["notes"]]


try:
    # ---------------------------------------------------------------- (a) nhieu ma
    for q, want in [
            ("so sánh sản lượng line CA01 và line MO01 tháng 8/2026", ["CA01", "MO01"]),
            ("so sánh line CA01 và MO01 tháng 8", ["CA01", "MO01"]),
            ("line CA01, MO01 and RA01", ["CA01", "MO01", "RA01"]),
            ("line CA01, line MO01, line RA01", ["CA01", "MO01", "RA01"]),
            ("line CA01 & MO01", ["CA01", "MO01"]),
            ("line CA01 / MO01", ["CA01", "MO01"]),
            ("line CA01 với line MO01", ["CA01", "MO01"]),
            ("line CA01 voi MO01", ["CA01", "MO01"]),
            ("line CA01 va MO01", ["CA01", "MO01"]),
            ("dây chuyền CA01 và dây chuyền MO01", ["CA01", "MO01"]),
            ("line ca01 và mo01", ["CA01", "MO01"]),
            ("compare line CA01 and line MO01 in August 2026", ["CA01", "MO01"]),
            # vong 2: liet ke that, du kieu noi
            ("line CA01, MO01 và RA01", ["CA01", "MO01", "RA01"]),
            ("line CA01 & line MO01 / RA01", ["CA01", "MO01", "RA01"]),
            ("line CA01 and MO01", ["CA01", "MO01"]),
            ("line CA01 và line MO01 và line RA01", ["CA01", "MO01", "RA01"]),
            ("line CA01,line MO01", ["CA01", "MO01"]),
            ("máy TMS-013-0001, máy TMS-016-0001 và TMS-017-0001", None)]:
        r = emc(q)
        if want is None:
            check("(a) may 3 ma (%s)" % r, r == {"equipmentCode": ["TMS-013-0001", "TMS-016-0001", "TMS-017-0001"]})
            continue
        check("(a) %r -> %s (%s)" % (q, want, r), r == {"lineCode": want})
    # ---------------------------------------------------------------- vong 2: chu chen giua hai ma -> KHONG gop
    # Khong chac nghia (loai tru / lua chon / so sanh / ky khac) -> khong gop, de luong cu (1 ma) xu ly.
    for q in ("line CA01 hoặc line MO01", "line CA01 hoặc MO01", "line CA01 không phải line MO01",
              "line CA01 chứ không phải line MO01", "line CA01 khác line MO01", "line CA01 thay vì line MO01",
              "line CA01 rồi line MO01", "line CA01 so với line MO01", "line CA01 so sánh line MO01",
              "line CA01 so với tháng 9 line MO01", "line CA01 tháng 8 và line MO01 tháng 9",
              "không phải line CA01, là line MO01", "line CA01 hay line MO01", "line CA01, không phải MO01",
              "line CA01 or line MO01", "not line CA01 but line MO01", "not CA01 but line MO01",
              "line CA01 instead of line MO01", "công đoạn SH01 hoặc công đoạn BA02",
              "máy TMS-013-0001 thay vì máy TMS-016-0001"):
        r = emc(q)
        check("chen giua khong gop %r -> {} (%s)" % (q, r), r == {})
    # ---------------------------------------------------------------- vong 2: ma tran khac dang -> khong nhan
    for q in ("line CA01 và FY2026", "line CA01 và OEE2026", "line CA01 và OEE85", "line CA01, KPI2026",
              "line CA01 và C1", "line CA01 & ABC123", "công đoạn SH01 và Q2026", "máy STA0101 và TMS-016-0001"):
        r = emc(q)
        check("ma tran khac dang %r -> {} (%s)" % (q, r), r == {})
    check("ma tran khac dang nhung CO tu loai -> nhan", emc("line CA01 và line OEE85") == {"lineCode": ["CA01", "OEE85"]})
    check("ma tran khac dang cat chuoi, ma sau khong nhan", emc("line CA01, FY2026, MO01") == {})
    # danh muc line hoc tu du lieu MES (learn_line_names) -> ma tran khac dang van nhan
    sf.learn_line_names([{"lineCode": "MOT1", "lineName": "Motor 1"}], "B07FTEST")
    try:
        check("ma tran trong danh muc line -> nhan (%s)" % emc("line CA01 và MOT1"),
              emc("line CA01 và MOT1") == {"lineCode": ["CA01", "MOT1"]})
    finally:
        sf._LINE_NAMES.pop("B07FTEST", None)
    check("het danh muc -> MOT1 khong nhan", emc("line CA01 và MOT1") == {})
    # ---------------------------------------------------------------- (b) trung khac hoa thuong
    for q in ("line CA01 và line ca01", "line CA01, CA01", "line ca01 và CA01"):
        check("(b) %r -> {} (%s)" % (q, emc(q)), emc(q) == {})
    check("(b) 'line CA01, ca01 va MO01' -> 2 ma", emc("line CA01 và line ca01 và line MO01") == {"lineCode": ["CA01", "MO01"]})
    # ---------------------------------------------------------------- (c) mot ma
    for q in ("sản lượng line CA01 tháng 8/2026", "line CA01", ""):
        check("(c) %r -> {}" % q, emc(q) == {})
    check("(c) None -> {}", emc(None) == {})
    p, notes = schema("sản lượng line CA01 tháng 8/2026")
    check("(c) schema 1 ma -> giu CA01, khong ghi chu (%s %s)" % (p, notes), p.get("lineCode") == "CA01" and not notes)
    # ---------------------------------------------------------------- (d) ma nha may
    for q in ("line CA01 và FAC01", "line CA01 và line DJVN1", "line FAC01 và line CA01", "line CA01 & line djvn1",
              "công đoạn SH01 và FAC01"):
        check("(d) %r -> {} (%s)" % (q, emc(q)), emc(q) == {})
    check("(d) nha may giua chuoi khong cat chuoi", emc("line CA01, FAC01, MO01") == {"lineCode": ["CA01", "MO01"]})
    p, notes = schema("sản lượng line CA01 nhà máy FAC01 tháng 8/2026")
    check("(d) schema line + nha may -> giu CA01 (%s)" % p, p.get("lineCode") == "CA01" and not notes)
    # ---------------------------------------------------------------- (e) may / cong doan
    for q, k, want in [
            ("máy TMS-013-0001 và máy TMS-016-0001", "equipmentCode", ["TMS-013-0001", "TMS-016-0001"]),
            ("machine TMS-013-0001, TMS-016-0001", "equipmentCode", ["TMS-013-0001", "TMS-016-0001"]),
            ("máy STA0101 và STA0102", "equipmentCode", ["STA0101", "STA0102"]),
            ("công đoạn SH01 và công đoạn BA02", "processCode", ["SH01", "BA02"]),
            ("process SH01 / BA02", "processCode", ["SH01", "BA02"])]:
        check("(e) %r -> %s (%s)" % (q, want, emc(q)), emc(q) == {k: want})
    r = emc("line CA01 và line MO01, máy TMS-013-0001 và TMS-016-0001")
    check("(e) line + may cung cau -> hai khoa (%s)" % r, r == {"lineCode": ["CA01", "MO01"],
                                                               "equipmentCode": ["TMS-013-0001", "TMS-016-0001"]})
    check("(e) line + 1 may -> chi khoa line", emc("line CA01 và line MO01, máy TMS-013-0001") == {"lineCode": ["CA01", "MO01"]})
    # ---------------------------------------------------------------- chong bat nham
    for q in ("line CA01 và ca 3 tháng 8", "line CA01 và tháng 8/2026", "line CA01 và top10", "line CA01 vang",
              "line CA01 and android5", "line CA01 với 2 ca", "line CA01 và line motor", "line CA01 và Q3",
              "line CA01, sản lượng MO01", "line CA01 và model 10101-R01", "line CA01 & OK"):
        check("chong bat nham %r -> {} (%s)" % (q, emc(q)), emc(q) == {})
    # ---------------------------------------------------------------- (i) en / ko khong ma
    for q in ("compare output of line A and line B in August 2026", "8월 라인 생산량 비교", "라인 CA01 과 MO01",
              "output by line for August 2026"):
        check("(i) %r -> {} (%s)" % (q, emc(q)), emc(q) == {})
    # ---------------------------------------------------------------- LOI TESTER TIM THAY (tester1, 07/10/2026)
    # BUG-B (PHAI SUA): hai cum deu mang DU tu loai ("line X ... line Y") duoc rx.finditer bat o CAP TREN (khong
    # qua _NOI_TIEP/_NOI), nen tu NOI GIUA hai cum khong he duoc xet: phu dinh ("khong phai ... la"), lua chon
    # ("hoac"), thay the ("thay vi"), khac nghia ("khac") van bi gop thanh "ca hai line" nhu "va" that -> bo loc
    # lineCode + ghi chu "Cau co 2 line (CA01, MO01)" trong khi nguoi hoi noi RO chi muon MO01 (khong phai CA01) —
    # so lieu tra ve thanh toan nha may thay vi dung MO01. Ky vong: KHONG duoc tra giong het truong hop "va" that.
    for q in ("line CA01 hoặc line MO01", "line CA01 không phải line MO01", "line CA01 khác line MO01",
              "line CA01 thay vì line MO01", "không phải line CA01, là line MO01"):
        r = emc(q)
        check("BUG-B tu noi KHONG phai liet ke van bi gop lam 2 line %r -> %s (ky vong KHAC {'lineCode': ['CA01', 'MO01']})"
              % (q, r), r != {"lineCode": ["CA01", "MO01"]})
    # BUG-A (de xuat PHAI SUA vi doi so lieu tra ve): ma TRAN viet hoa + co chu so dung SAU tu noi duoc nhan la
    # "ma go thang" cho du khong giong dang line/may/cong doan that trong ngu canh (FY2026, OEE2026, OEE85 la
    # nam tai chinh/ten chi so, khong phai line) -> lineCode=CA01 bi go oan, pham vi cau hoi roi tu "chi line CA01"
    # thanh "toan nha may" sai. Ky vong: khong nhan them ma tran gia nay (giu {'lineCode': ['CA01']} hoac {}).
    for q in ("line CA01 và FY2026", "line CA01 và OEE2026", "line CA01 và OEE85"):
        r = emc(q)
        check("BUG-A ma tran gia (nam/chi so) bi nhan nham la line %r -> %s (ky vong {'lineCode': ['CA01']} hoac {})"
              % (q, r), r in ({"lineCode": ["CA01"]}, {}))
    # BUG-C (tester2, PHAI SUA vi lang le mat ma — chinh loai loi B07f sinh ra de sua): _NOI chi khop MOT token
    # noi ((,|&|/|va|and|voi) duy nhat); cau liet ke THAT ghep HAI token lien tiep cho cung mot khoang trong
    # (dau phay RoI chu noi, kieu "A, va B"/"A, and B" — rat thuong trong van noi VN/EN khi nguoi dung dem/ngat
    # cau) khong khop _NOI_TIEP ngay tu lan dau -> vong while break ngay, seen chi co 1 ma -> extract_multi_codes
    # tra {} -> Planner._merge_ten_goi KHONG go lineCode=CA01, KHONG ghi chu gi ca: cau hoi 2 line tro thanh
    # ket qua CHI 1 line (CA01), MO01 bi mat HOAN TOAN, im lang — dung chinh loai loi "truoc B07f" docstring dau
    # file mo ta, B07f duoc sinh ra de sua.
    for q in ("line CA01, và MO01", "line CA01, and MO01", "line CA01, và line MO01",
              "máy TMS-013-0001, và máy TMS-016-0001", "công đoạn SH01, và công đoạn BA02"):
        r = emc(q)
        check("BUG-C tu noi ket hop (phay+chu) lang le mat ma sau %r -> %s (ky vong co 2 ma, KHAC {})"
              % (q, r), r != {})
    r = emc("line CA01, MO01, và RA01")
    check("BUG-C 3 ma, phay+va truoc ma CUOI lam mat ma cuoi %r -> %s (ky vong 3 ma RA01 co mat)" % (r, r),
          r == {"lineCode": ["CA01", "MO01", "RA01"]})
    p, notes = schema("so sánh line CA01, và line MO01 tháng 8/2026", line="CA01")
    check("BUG-C duong planner that: 'CA01, va MO01' van giu lineCode=CA01, khong ghi chu -> MO01 mat lang le (%s %s)"
          % (p, notes), not (p.get("lineCode") == "CA01" and not notes))
    # ---------------------------------------------------------------- vong 3: cho noi = chuoi 1..3 token lien nhau
    # Lop: (dau , & /) va/hoac (mot tu va/and/voi) dung lien, khoang trang tuy y. ",," (go nham) chon COI LA NOI —
    # khong co chu khac chen giua nen van la liet ke. Qua 3 token lien (", , , ,") -> khong chac -> khong gop.
    for q, k, want in [
            ("line CA01, và MO01", "lineCode", ["CA01", "MO01"]),
            ("line CA01, and line MO01", "lineCode", ["CA01", "MO01"]),
            ("line CA01, với line MO01", "lineCode", ["CA01", "MO01"]),
            ("line CA01,và MO01", "lineCode", ["CA01", "MO01"]),
            ("line CA01 ,và MO01", "lineCode", ["CA01", "MO01"]),
            ("line CA01 ,\xa0và\tMO01", "lineCode", ["CA01", "MO01"]),
            ("line CA01\xa0,\xa0and\xa0MO01", "lineCode", ["CA01", "MO01"]),
            ("line CA01,\nand\nline MO01", "lineCode", ["CA01", "MO01"]),
            ("line CA01 / và MO01", "lineCode", ["CA01", "MO01"]),
            ("line CA01,, MO01", "lineCode", ["CA01", "MO01"]),
            ("line CA01, MO01, và RA01", "lineCode", ["CA01", "MO01", "RA01"]),
            ("line CA01, MO01, and RA01", "lineCode", ["CA01", "MO01", "RA01"]),
            ("line CA01, MO01, RA01, và SA01", "lineCode", ["CA01", "MO01", "RA01", "SA01"]),
            ("line CA01, MO01, RA01 và SA01", "lineCode", ["CA01", "MO01", "RA01", "SA01"]),
            ("compare line CA01, line MO01, line RA01, and line SA01", "lineCode", ["CA01", "MO01", "RA01", "SA01"]),
            ("dây chuyền CA01, và dây chuyền MO01", "lineCode", ["CA01", "MO01"]),
            ("máy TMS-013-0001, và máy TMS-016-0001", "equipmentCode", ["TMS-013-0001", "TMS-016-0001"]),
            ("machine TMS-013-0001, TMS-016-0001, and TMS-017-0001", "equipmentCode",
             ["TMS-013-0001", "TMS-016-0001", "TMS-017-0001"]),
            ("công đoạn SH01, và công đoạn BA02", "processCode", ["SH01", "BA02"]),
            ("process SH01, BA02, and WD03", "processCode", ["SH01", "BA02", "WD03"])]:
        r = emc(q)
        check("vong3 noi ket hop %r -> %s (%s)" % (q, want, r), r == {k: want})
    # ket hop KHONG duoc mo cua cho chu chen giua / ma gia / qua tran token
    for q in ("line CA01, hoặc MO01", "line CA01, và tháng 8 MO01", "line CA01, và FY2026", "line CA01, và, hoặc MO01",
              "line CA01, or MO01", "line CA01, and not line MO01", "line CA01, , , , MO01",
              "công đoạn SH01, hoặc công đoạn BA02", "máy TMS-013-0001, thay vì máy TMS-016-0001"):
        r = emc(q)
        check("vong3 ket hop khong gop %r -> {} (%s)" % (q, r), r == {})
    # ghi chu qua duong planner that phai neu DU moi ma (khong rot ma cuoi)
    for q, line, n, ds in [("so sánh line CA01, MO01, và RA01 tháng 8/2026", "MO01", 3, "CA01, MO01, RA01"),
                           ("so sánh line CA01, MO01, RA01, và SA01 tháng 8/2026", "CA01", 4, "CA01, MO01, RA01, SA01"),
                           ("compare line CA01, and line MO01 in August 2026", "CA01", 2, "CA01, MO01")]:
        p, notes = schema(q, line=line)
        check("vong3 planner %r -> go lineCode, ghi chu %d line (%s) (%s %s)" % (q, n, ds, p, notes),
              not p.get("lineCode") and len(notes) == 1 and ("Câu có %d line (%s)" % (n, ds)) in notes[0][0]
              and ("%d lines (%s)" % (n, ds)) in notes[0][1])
    import time as _time
    _t0 = _time.time()
    _dai = emc("line CA01" + ", và" * 3000 + " x")
    check("ReDoS: chuoi ', va' lap 3000 lan < 2 s (%.2fs)" % (_time.time() - _t0), _time.time() - _t0 < 2
          and _dai == {})
    # ---------------------------------------------------------------- vong 3 tester3 (07/10/2026): bien lop them
    # Da co tinh thu nhieu to hop khac o chinh lop nay (cho noi 1..3 token): bien cap 3/4 token dung ranh gioi,
    # tron chu EN+VN trong CUNG mot cho noi, thu tu chu-truoc/dau-cach-sau, hoa/thuong qua cho noi nhieu token,
    # khong lam lan chuoi giua hai khoa (lineCode/processCode/equipmentCode) qua cung mot cho noi. KHONG tim
    # them hong moi o lop nay (da thu ca nha may la, tieng Han, chuoi rong — xem cac khoi (c)/(d)/(i) o tren da
    # phu) — giu cac ca duoi day lam hang rao chong hoi quy cho ban sua cuoi cung (vong 3).
    for q, want in [
            ("line CA01, và, MO01", {"lineCode": ["CA01", "MO01"]}),          # dung 3 token (, va ,) -> nhan
            ("line CA01 và, và MO01", {"lineCode": ["CA01", "MO01"]}),        # va , va = 3 token -> nhan
            ("line CA01, và and MO01", {"lineCode": ["CA01", "MO01"]}),       # tron EN+VN trong 1 cho noi
            ("line CA01 and và MO01", {"lineCode": ["CA01", "MO01"]}),        # thu tu chu truoc, dau cach sau
            ("line CA01 với, và MO01", {"lineCode": ["CA01", "MO01"]})]:      # voi , va = 3 token -> nhan
        r = emc(q)
        check("vong3b bien 3 token dung bien -> nhan %r -> %s (%s)" % (q, want, r), r == want)
    for q in ("line CA01, và và, MO01",      # , va va , = 4 token -> tu choi (khong chac)
              "line CA01, và and, MO01",     # , va and , = 4 token -> tu choi
              "line CA01, với, và MO01",     # , voi , va = 4 token -> tu choi
              "line CA01, và, , MO01"):      # , va , , = 4 token -> tu choi
        r = emc(q)
        check("vong3b qua 4 token lien -> tu choi %r -> {} (%s)" % (q, r), r == {})
    # khong lam lan chuoi: cho noi 3 token giua mot cum processCode KHONG duoc keo sang equipmentCode khac dang
    # tu loai (va nguoc lai) cua mot cum khac trong cung cau.
    r = emc("công đoạn SH01, và máy TMS-013-0001")
    check("vong3b khong lam lan processCode<->equipmentCode qua cho noi (%s)" % r, r == {})
    r = emc("line CA01, và công đoạn SH01, và công đoạn BA02")
    check("vong3b hai khoa doc lap qua cho noi 3 token, line 1 ma khong tinh (%s)" % r,
          r == {"processCode": ["SH01", "BA02"]})
    # hoa/thuong qua cho noi nhieu token: khong "tu loai" + khac hoa thuong voi ma dau van tu choi (giu luat cu);
    # ca hai thuong deu duoc (mau noi tiep cung dang viet thuong).
    check("vong3b 3 token, khong tu loai, khac hoa thuong voi ma dau -> tu choi",
          emc("line CA01, và, mo01") == {})
    check("vong3b 3 token, khong tu loai, ca hai thuong -> nhan",
          emc("line ca01, và, mo01") == {"lineCode": ["CA01", "MO01"]})
    # ReDoS voi to hop token khac nhau (khong chi lap 1 loai) van phai nhanh
    _t0 = _time.time()
    emc("line CA01" + (", và/ và ," * 2000) + " x")
    check("ReDoS: to hop token tron lap 2000 lan < 2 s (%.2fs)" % (_time.time() - _t0), _time.time() - _t0 < 2)
    # ---------------------------------------------------------------- ca bien chuoi (docs/ca-bien-thuong-gap.md muc 2)
    check("NBSP quanh tu noi van tach (%s)" % emc("line CA01\xa0và\xa0MO01"),
          emc("line CA01\xa0và\xa0MO01") == {"lineCode": ["CA01", "MO01"]})
    check("tab/xuong dong quanh tu noi", emc("line CA01\tvà\nMO01") == {"lineCode": ["CA01", "MO01"]})
    # ZWSP dinh vao ma: khong chac -> khong tach (giu hanh vi cu, 1 ma), khong vo
    check("ZWSP giua ma va tu noi -> khong vo", isinstance(emc("line CA01​ và MO01"), dict))
    check("ma o cuoi chuoi", emc("line CA01,MO01") == {"lineCode": ["CA01", "MO01"]})
    check("nha may DJVN1 va FAC01 (khong tu loai line) -> {}", emc("nhà máy DJVN1 và FAC01") == {})
    import time as _time
    _t0 = _time.time()
    _dai = emc("line CA01" + " và MO01" * 300 + " " + "và " * 700 + "x" * 2000)
    check("ReDoS: chuoi ~6000 ky tu < 2 s (%.2fs)" % (_time.time() - _t0), _time.time() - _t0 < 2
          and _dai == {"lineCode": ["CA01", "MO01"]})
    _t0 = _time.time()
    emc("line " + "CA01 , " * 1500)
    check("ReDoS: chuoi noi dai < 2 s (%.2fs)" % (_time.time() - _t0), _time.time() - _t0 < 2)
    # tu loai/dang ma cua mau noi tiep phai la DUNG phan cua regex extract_scope_filters (khong troi dang)
    for khoa, rx, tu, ma in sf._TU_MA:
        check("dang ma %s nam trong regex goc" % khoa, tu in rx.pattern and ma in rx.pattern)
    check("extract_scope_filters khong doi: van lay ma dau",
          sf.extract_scope_filters("line CA01 và line MO01") == {"lineCode": "CA01"})

    # ---------------------------------------------------------------- (f) LLM/schema da dien lineCode
    p, notes = schema("so sánh sản lượng line CA01 và line MO01 tháng 8/2026")
    check("(f) schema: lineCode=CA01 bi go (%s)" % p, not p.get("lineCode") and not p.get("lineName")
          and p.get("factoryCode") == "TMS")
    check("(f) schema: ghi chu neu du 'CA01, MO01' (%s)" % notes, len(notes) == 1
          and "Câu có 2 line (CA01, MO01)" in notes[0][0] and "toàn nhà máy FAC01" in notes[0][0]
          and "2 lines (CA01, MO01)" in notes[0][1])
    p, notes = schema("so sánh line CA01, MO01 và RA01 tháng 8/2026", line="MO01")
    check("(f) schema 3 ma, LLM chon ma giua -> van go, ghi du (%s %s)" % (p, notes), not p.get("lineCode")
          and len(notes) == 1 and "CA01, MO01, RA01" in notes[0][0])
    p, notes = schema("so sánh line AR01 và line AR02 tháng 8/2026", line="AR01", fac="DJVN")
    check("(f) DJVN: go line, ghi chu nha may DJVN1 (%s %s)" % (p, notes), not p.get("lineCode")
          and p.get("factoryCode") == "DJVN" and len(notes) == 1 and "toàn nhà máy DJVN1" in notes[0][0])
    # duong regex (khong schema) cung qua _merge_ten_goi
    data_notes.begin()
    q = "so sánh sản lượng line CA01 và line MO01 tháng 8/2026"
    plan = P._semantic_phase({"context": {"factoryCode": "TMS"}, "user_input": q, "original_input": q,
                              "_ten_goi_bo": {}})
    notes = data_notes.snapshot()["notes"]
    check("(f) resolver: lineCode go + ghi chu (%s %s)" % (plan.get("params"), notes),
          not (plan.get("params") or {}).get("lineCode") and len(notes) == 1 and "CA01, MO01" in notes[0][0])
    # nguoi goi truc tiep (khong _ten_goi_bo) cung duoc
    data_notes.begin()
    plan = {"params": {"factoryCode": "TMS", "lineCode": "CA01"}}
    Planner._merge_ten_goi(plan, {"original_input": "line CA01 và line MO01", "context": {"factoryCode": "TMS"}})
    check("(f) khong _ten_goi_bo -> van go (%s)" % plan["params"], plan["params"] == {"factoryCode": "TMS"})

    # ---------------------------------------------------------------- (g) gop voi khoa bo co san
    bo = Planner._ten_goi_bo({"_ten_goi_bo": {"lineCode": ["CA01", "RA01"]},
                              "original_input": "line rotor a, line CA01 và line MO01"}, {})
    check("(g) [CA01,RA01] + go thang CA01,MO01 -> 3 ma (%s)" % bo, bo == {"lineCode": ["CA01", "RA01", "MO01"]})
    bo = Planner._ten_goi_bo({"_ten_goi_bo": {"lineCode": ["RA01", "SA01"]},
                              "original_input": "line rotor a, line stator a và line MO01"}, {})
    check("(g) khoa bo vi ten goi + 1 ma go thang -> them (%s)" % bo, bo == {"lineCode": ["RA01", "SA01", "MO01"]})
    bo = Planner._ten_goi_bo({"_ten_goi_bo": {"equipmentCode": ["TMS-013-0001", "TMS-016-0001"]},
                              "original_input": "máy a, máy b, line CA01"}, {})
    check("(g) khoa khac khong bo vi 1 ma line (%s)" % bo, bo == {"equipmentCode": ["TMS-013-0001", "TMS-016-0001"]})
    p, notes = schema("line rotor a, line CA01 và line MO01 tháng 8/2026", bo={"lineCode": ["CA01", "RA01"]})
    check("(g) schema: ghi chu 3 line (%s)" % notes, len(notes) == 1 and "Câu có 3 line (CA01, RA01, MO01)" in notes[0][0])

    # ---------------------------------------------------------------- (h) khoa la / gia tri la
    for gia, want in [({"factoryCode": ["X", "Y"]}, {}), ({"lineCode": "CA01"}, {}), ({"lineCode": []}, {}),
                      ({"lineCode": None}, {}), ("lineCode", {}), (["lineCode"], {}), (None, {}),
                      ({"khoaLa": ["A", "B"], "processCode": ["06S1", "10BA"]}, {"processCode": ["06S1", "10BA"]}),
                      ({"lineCode": ("ca01", "MO01", "CA01")}, {"lineCode": ["CA01", "MO01"]})]:
        bo = Planner._ten_goi_bo({"_ten_goi_bo": gia, "original_input": "sản lượng line CA01"}, {})
        check("(h) _ten_goi_bo=%r -> %s (%s)" % (gia, want, bo), bo == want)
    p, notes = schema("sản lượng line CA01 tháng 8/2026", bo={"factoryCode": ["X", "Y"]})
    check("(h) khoa factoryCode la -> factoryCode van con, CA01 giu (%s)" % p,
          p.get("factoryCode") == "TMS" and p.get("lineCode") == "CA01" and not notes)
    check("(h) request khong phai dict -> {}", Planner._ten_goi_bo("line CA01 và MO01", {}) == {})

    # ---------------------------------------------------------------- dot bien trong ban sao (mkdtemp)
    t = tempfile.mkdtemp(prefix="b07f_")
    try:
        shutil.copytree(os.path.join(BACKEND, "app"), os.path.join(t, "app"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        probe = (
            "import json, logging, sys\n"
            "sys.path.insert(0, %r)\n"
            "logging.disable(logging.CRITICAL)\n"
            "from app.adapters import data_notes\n"
            "from app.planner import scope_filters as sf\n"
            "sf.known_factory_codes = lambda: {'FAC01', 'DJVN1', 'TMS', 'DJVN'}\n"
            "from app.planner.planner import Planner\n"
            "data_notes.begin()\n"
            "plan = {'params': {'factoryCode': 'TMS', 'lineCode': 'CA01'}}\n"
            "Planner._merge_ten_goi(plan, {'_ten_goi_bo': {}, 'original_input': 'line CA01 và line MO01',"
            " 'context': {'factoryCode': 'TMS'}})\n"
            "print(json.dumps({'a': sf.extract_multi_codes('line CA01 và MO01'), 'f': plan['params'],"
            " 'h': sf.extract_multi_codes('line CA01 hoặc line MO01'),"
            " 'y': sf.extract_multi_codes('line CA01 và FY2026'),"
            " 'c': sf.extract_multi_codes('line CA01, MO01, và RA01'),"
            " 'n': len(data_notes.snapshot()['notes'])}))\n" % t)

        def chay():
            out = subprocess.run([sys.executable, "-c", probe], cwd=t, capture_output=True, text=True, timeout=120)
            try:
                return json.loads(out.stdout.strip().splitlines()[-1])
            except Exception:  # noqa: BLE001
                return {"loi": out.stderr[-300:]}

        r = chay()
        check("dot bien: ban sao nguyen van DAT (%s)" % r, r.get("a") == {"lineCode": ["CA01", "MO01"]}
              and r.get("f") == {"factoryCode": "TMS"} and r.get("n") == 1 and r.get("h") == {} and r.get("y") == {}
              and r.get("c") == {"lineCode": ["CA01", "MO01", "RA01"]})

        def dot_bien(rel, cu, moi):
            fp = os.path.join(t, "app", "planner", rel)
            with open(fp, encoding="utf-8") as f:
                src = f.read()
            check("dot bien: tim thay %r trong %s" % (cu, rel), cu in src)
            with open(fp, "w", encoding="utf-8") as f:
                f.write(src.replace(cu, moi))
            return src, fp

        src, fp = dot_bien("planner.py", "extract_multi_codes(str(text), toi_thieu=1).items()", "{}.items()")
        r = chay()
        check("dot bien bo gop -> (f) hong (%s)" % r, r.get("f") == {"factoryCode": "TMS", "lineCode": "CA01"}
              and r.get("n") == 0)
        with open(fp, "w", encoding="utf-8") as f:
            f.write(src)
        src, fp = dot_bien("scope_filters.py", "n = tiep.match(s, pos)", "n = None")
        r = chay()
        check("dot bien bo mau noi tiep -> (a) 'line CA01 và MO01' hong (%s)" % r, r.get("a") == {})
        with open(fp, "w", encoding="utf-8") as f:
            f.write(src)
        dot_bien("scope_filters.py", "itertools.islice(rx.finditer(s), 1)", "rx.finditer(s)")
        r = chay()
        check("dot bien bo kiem doan giua -> 'hoac' hong (%s)" % r, r.get("h") == {"lineCode": ["CA01", "MO01"]})
        with open(fp, "w", encoding="utf-8") as f:
            f.write(src)
        dot_bien("scope_filters.py", "not _ma_tran_hop_le(khoa, ma, mau)", "False")
        r = chay()
        check("dot bien bo kiem cung dang -> FY2026 hong (%s)" % r, r.get("y") == {"lineCode": ["CA01", "FY2026"]})
        with open(fp, "w", encoding="utf-8") as f:
            f.write(src)
        dot_bien("scope_filters.py", '_NOI = r"\\s*" + _NOI_TOKEN + r"(?:\\s*" + _NOI_TOKEN + r"){0,2}\\s*"',
                 '_NOI = r"\\s*" + _NOI_TOKEN + r"\\s*"')
        r = chay()
        check("dot bien _NOI mot token -> BUG-C hong, mat RA01 (%s)" % r, r.get("c") == {"lineCode": ["CA01", "MO01"]})
    finally:
        shutil.rmtree(t)
finally:
    sf.known_factory_codes = _kfc
    logging.disable(logging.NOTSET)

print("%d/%d ca dung" % (cases - fails, cases))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
