# -*- coding: utf-8 -*-
"""B65-3e — hoi quy chan deploy 0dbfc96 do B65-3 (0 luot Groq / MES that).

A. phep_tinh chenh_ky: bang that H03 (eval deploy 0dbfc96, tep tho eval_20261016_065741.json luot H03.1) ->
   -43 833 va 93 986 -> 50 153, % thay doi; bang 3 ky (ky cuoi vs ky truoc, ghi chu); cot % -> diem %; nhieu
   dong / ky; ky so tu nhien ("W5" < "W10"); dau vao rac.
B. doan_loai / so_voi_ke_hoach / cot_theo_cau: vi / en / ko, co / khong dau, phu dinh, "so với kế hoạch".
C. _phep_tinh_cho_bang: chuyen chenh_lech -> chenh_ky chi tren bang theo ky; ke hoach giu phep cu; duong data
   (chi_du_bao) van tinh chenh_ky; bo chon "khac" + tu khoa.
D. /analyze: H03.2 duong data (truy van lai) va about_result -> khoi co -43,833; du bao cuoi ca hom nay KHONG bi
   luat ngoai pham vi chan, "dự báo tháng sau" van bi chan.
E. ReDoS mau moi < 0,5 s.
"""
import copy
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
# Khung chung cua test_phep_tinh_noi (Groq / planner / Redis / lich ca gia) — cat truoc phan D (co goi ham)
_SRC = open(os.path.join(HERE, "test_phep_tinh_noi.py"), encoding="utf-8").read()
_NSN = {"__name__": "ptn", "__file__": os.path.join(HERE, "test_phep_tinh_noi.py")}
exec(compile(_SRC[:_SRC.index("def phan_d():")], "test_phep_tinh_noi(phan dau)", "exec"), _NSN)  # noqa: S102
_STDOUT_GIU = sys.stdout

P = _NSN["P"]
appmod = _NSN["appmod"]
synthesis = _NSN["synthesis"]
TestClient = _NSN["TestClient"]
Planner = _NSN["Planner"]
FC = _NSN["FC"]
NS = _NSN["NS"]
CAP = _NSN["CAP"]
ask2 = _NSN["ask2"]
install = _NSN["install"]
restore = _NSN["restore"]
cap_about = _NSN["cap_about"]
cap_analysis = _NSN["cap_analysis"]
Lich = _NSN["Lich"]
oee_service = _NSN["oee_service"]
_pt = _NSN["_pt"]
GIO_CA = _NSN["GIO_CA"]
NGAY = _NSN["NGAY"]
SX = _NSN["SX"]
_REAL_GIO = _NSN["_REAL_GIO"]
_REAL_LICH = _NSN["_REAL_LICH"]

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# Bang that luot H03.1 (eval deploy 0dbfc96, planner_result.data — thang moi nhat dung truoc)
BANG_H03 = [
    {"month": "2026-08", "totalPlanQty": 55406.0, "totalActualQty": 50153.0, "totalDefectQty": 383.0,
     "avgTactTime": 43.541818181818186, "plan_attainment_percent": 90.52, "defect_percent": 0.76,
     "yield_percent": 99.24, "factoryCode": "TMS"},
    {"month": "2026-07", "totalPlanQty": 95478.0, "totalActualQty": 93986.0, "totalDefectQty": 320.0,
     "avgTactTime": 41.86027027027027, "plan_attainment_percent": 98.44, "defect_percent": 0.34,
     "yield_percent": 99.66, "factoryCode": "TMS"},
]
SRC_H03 = {"factory": "TMS", "from": "2026-07-01", "to": "2026-08-31", "entity": "production"}


def _so_trong(txt, n):
    """So n (co dau) co trong txt, bo dau phan cach nghin (',' '.' ' ')."""
    return str(n) in re.sub(r"(?<=\d)[,.  ](?=\d{3}\b)", "", txt)


def _gt(kq, i=0):
    try:
        return kq["ket_qua"][i]["gia_tri"]
    except Exception:  # noqa: BLE001
        return None


# ============================================================== A. phep chenh_ky
def phan_a():
    kq = P.tinh({"loai": "chenh_ky"}, BANG_H03)
    k = P.khoi_van_ban(kq)
    check("A1 H03 mac dinh cot thuc te: -43833 (%r)" % (kq,), _gt(kq) == -43833 and not kq["khong_tinh_duoc"])
    check("A1b khoi co -43 833 va 93 986 -> 50 153 (%r)" % k,
          _so_trong(k, -43833) and re.search(r"93.?986 → 50.?153", k) and "giảm" in k)
    check("A1c %% thay doi = -46.64 (%r)" % (_gt(kq, 1),), _gt(kq, 1) == -46.64)
    check("A1d ghi ro cot da dung (mac dinh)", any("Thực tế" in g for g in kq["ghi_chu"]) and not any("totalActualQty" in g for g in kq["ghi_chu"]))
    # Thu tu dong khong doi ket qua (adapter co the tra thang cu truoc)
    kq2 = P.tinh({"loai": "chenh_ky"}, list(reversed(BANG_H03)))
    check("A2 dao thu tu dong -> van 07 -> 08", _gt(kq2) == -43833)
    # Tieng Anh
    ke = P.khoi_van_ban(P.tinh({"loai": "chenh_ky"}, BANG_H03, lang="en"))
    check("A3 en: 'down' + so (%r)" % ke, "down" in ke and _so_trong(ke, -43833))
    # Cot ty le -> diem %
    kq = P.tinh({"loai": "chenh_ky", "cot": "plan_attainment_percent"}, BANG_H03)
    check("A4 ty le -> diem %% -7.92, khong %% thay doi (%r)" % (kq,),
          _gt(kq) == -7.92 and kq["ket_qua"][0]["don_vi"] == "điểm %" and len(kq["ket_qua"]) == 1)
    kq = P.tinh({"loai": "chenh_ky", "cot": "avgTactTime"}, BANG_H03)
    check("A5 cot trung binh san -> khong tinh", kq["khong_tinh_duoc"] and not kq["ket_qua"])
    # 3 ky: ky cuoi vs ky lien truoc + ghi chu
    b3 = BANG_H03 + [{"month": "2026-09", "totalActualQty": 60000.0, "totalPlanQty": 1.0}]
    kq = P.tinh({"loai": "chenh_ky"}, b3)
    check("A6 3 ky -> 2026-09 vs 2026-08 = 9847 + ghi chu (%r)" % (kq,),
          _gt(kq) == 9847 and any("3 kỳ" in g for g in kq["ghi_chu"]))
    kq = P.tinh({"loai": "chenh_ky", "dong": ["2026-07", "2026-09"]}, b3)
    check("A7 dong ten 2 ky -> 09 - 07 = -33986 (%r)" % (_gt(kq),), _gt(kq) == 60000 - 93986)
    kq = P.tinh({"loai": "chenh_ky", "dong": ["2026-07", "2026-12"]}, b3)
    check("A8 ky khong co -> khong tinh", kq["khong_tinh_duoc"] and "2026-12" in kq["khong_tinh_duoc"])
    kq = P.tinh({"loai": "chenh_ky", "dong": ["2026-07", "2026-07"]}, b3)
    check("A8b hai ky trung -> khong tinh", bool(kq["khong_tinh_duoc"]))
    # Ky so tu nhien
    bw = [{"week": "2026-W10", "totalActualQty": 10}, {"week": "2026-W5", "totalActualQty": 30}]
    check("A9 W5 < W10 (khong theo chu) -> 10 - 30", _gt(P.tinh({"loai": "chenh_ky"}, bw)) == -20)
    # Nhieu dong moi ky: cot cong -> cong theo ky; cot ty le -> khong; bang cat -> khong
    bl = [{"month": "2026-07", "lineCode": "A", "totalActualQty": 10, "plan_attainment_percent": 50},
          {"month": "2026-07", "lineCode": "B", "totalActualQty": 20, "plan_attainment_percent": 60},
          {"month": "2026-08", "lineCode": "A", "totalActualQty": 5, "plan_attainment_percent": 40}]
    kq = P.tinh({"loai": "chenh_ky"}, bl)
    check("A10 nhieu dong / ky cong theo ky -> 5 - 30 (%r)" % (kq,),
          _gt(kq) == -25 and any("cộng" in g for g in kq["ghi_chu"]))
    check("A10b cot ty le nhieu dong / ky -> khong TB cong",
          P.tinh({"loai": "chenh_ky", "cot": "plan_attainment_percent"}, bl)["khong_tinh_duoc"])
    check("A10c bang cat -> khong tinh", P.tinh({"loai": "chenh_ky"}, bl, bang_cat=True)["khong_tinh_duoc"])
    check("A11 bang khong cot ky -> khong tinh", P.tinh({"loai": "chenh_ky"}, SX)["khong_tinh_duoc"])
    check("A12 1 ky -> khong tinh", P.tinh({"loai": "chenh_ky"}, BANG_H03[:1])["khong_tinh_duoc"])
    # Ky truoc = 0 -> khong chia, ghi chu
    kq = P.tinh({"loai": "chenh_ky"}, [{"month": "2026-07", "totalActualQty": 0}, {"month": "2026-08", "totalActualQty": 5}])
    check("A13 ky truoc 0 -> hieu 5, khong %%", _gt(kq) == 5 and len(kq["ket_qua"]) == 1 and kq["ghi_chu"])
    # Rac
    for rows in ([{"month": "2026-07", "totalActualQty": "abc"}, {"month": "2026-08", "totalActualQty": 1}],
                 [{"month": None, "totalActualQty": 1}, {"month": "2026-08", "totalActualQty": 1}],
                 [{"month": "2026-07", "totalActualQty": float("inf")}, {"month": "2026-08", "totalActualQty": 1}],
                 [{"month": True, "totalActualQty": 1}, {"month": False, "totalActualQty": 2}], [], None, "x"):
        try:
            kq = P.tinh({"loai": "chenh_ky"}, rows)
            ok = bool(kq.get("khong_tinh_duoc"))
        except Exception:  # noqa: BLE001
            ok = False
        check("A14 rac %r -> khong tinh, khong nem" % (rows,), ok)
    # Nhieu cot cong, khong co cot thuc te -> hoi lai cot
    kq = P.tinh({"loai": "chenh_ky"}, [{"month": "2026-07", "loss_minutes": 1, "loss_count": 2},
                                       {"month": "2026-08", "loss_minutes": 3, "loss_count": 4}])
    check("A15 nhieu cot, khong thuc te -> chua ro cot", "chưa rõ" in (kq["khong_tinh_duoc"] or ""))
    # Khoi qua synthesis: ten hien thi, khong ten ky thuat
    ks = synthesis.khoi_phep_tinh(P.tinh({"loai": "chenh_ky"}, BANG_H03), True)
    check("A16 synthesis: 'Thực tế', khong totalActualQty (%r)" % ks, "Thực tế" in ks and "totalActualQty" not in ks)


# ============================================================== B. doan loai
def phan_b():
    for cau in ("giảm bao nhiêu?", "giam bao nhieu", "GIẢM BAO NHIÊU", "tăng bao nhiêu", "tăng thêm bao nhiêu",
                "sụt bao nhiêu", "tăng hay giảm", "thay đổi bao nhiêu", "how much did it drop",
                "how much did output drop", "dropped by how much", "how big was the decrease",
                "감소량은 얼마?", "얼마나 줄었어", "giảm bao nhiêu", "giảm bn"):
        check("B1 doan_loai(%r) = chenh_ky (%r)" % (cau, P.doan_loai(cau)), P.doan_loai(cau) == "chenh_ky")
    for cau in ("tầng bao nhiêu", "tăng ca bao nhiêu người", "giảm thiểu lỗi", "đừng tính giảm bao nhiêu",
                "không cần tăng giảm bao nhiêu, chỉ bảng", "don't tell me how much it dropped"):
        check("B2 doan_loai(%r) != chenh_ky (%r)" % (cau, P.doan_loai(cau)), P.doan_loai(cau) != "chenh_ky")
    for cau, mong in (("giảm bao nhiêu so với kế hoạch", True), ("thực tế kém kế hoạch bao nhiêu", True),
                      ("kế hoạch và thực tế chênh bao nhiêu", True), ("how much lower than plan", True),
                      ("actual vs plan", True), ("계획 대비 얼마", True), ("giảm bao nhiêu", False),
                      ("kế hoạch tháng 8 giảm bao nhiêu", False), ("so voi ke hoach giam bao nhieu", True)):
        check("B3 so_voi_ke_hoach(%r) = %r" % (cau, mong), P.so_voi_ke_hoach(cau) is mong)
    for cau, mong in (("giảm bao nhiêu", None), ("tỷ lệ đạt giảm bao nhiêu", "plan_attainment_percent"),
                      ("tỷ lệ lỗi tăng bao nhiêu", "defect_percent"), ("lỗi tăng bao nhiêu", "totalDefectQty"),
                      ("kế hoạch giảm bao nhiêu", "totalPlanQty"), ("sản lượng giảm bao nhiêu", "totalActualQty"),
                      ("chất lượng giảm bao nhiêu", "yield_percent"), ("OEE giảm bao nhiêu", "oee_pct"),
                      ("불량률 얼마나 늘었어", "defect_percent")):
        check("B4 cot_theo_cau(%r) = %r (%r)" % (cau, mong, P.cot_theo_cau(cau, BANG_H03)),
              P.cot_theo_cau(cau, BANG_H03) == mong)
    check("B5 cot_theo_cau rac khong nem", P.cot_theo_cau(None, None) is None and P.so_voi_ke_hoach(None) is False)
    for cau, mong in (("dự báo sản lượng cuối ca hôm nay", True), ("dự báo hôm nay TMS", True),
                      ("forecast end of shift", True), ("dự báo tháng sau", False), ("dự báo nhu cầu hôm nay", False),
                      ("dự báo hết cả tháng", False), ("forecast next month", False), ("dự báo sản lượng", False),
                      ("dự báo cuối ca ngày mai", False), ("", False), (None, False)):
        check("B6 la_du_bao_ca(%r) = %r" % (cau, mong), P.la_du_bao_ca(cau) is mong)


# ============================================================== C. _phep_tinh_cho_bang
def phan_c():
    def pt(plan, cau, rows=BANG_H03, **kw):
        return _pt(plan, cau, rows, src=SRC_H03, **kw)

    # E300 (GS E312/E574): the period-diff kind rides on the ticket
    # (phep_tinh.loai via _ptf); the raw question is no longer read.
    _ptf = _NSN["_ptf"]
    kq = _ptf({"kind": "about_result", "phep_tinh": {"loai": "chenh_ky"}}, "giảm bao nhiêu?", BANG_H03, src=SRC_H03)
    check("C1 phieu chenh_ky -> -43833", (kq or {}).get("loai") == "chenh_ky" and _gt(kq) == -43833)
    kq = _ptf({"kind": "about_result", "phep_tinh": {"loai": "chenh_ky"}}, "giảm bao nhiêu?", BANG_H03,
              src=SRC_H03, chi_du_bao=True)
    check("C2 duong data (chi_du_bao) van tinh chenh_ky", _gt(kq) == -43833)
    kq = pt({"kind": "about_result", "phep_tinh": {"loai": "chenh_lech", "cot": "totalActualQty"}}, "giảm bao nhiêu?")
    check("C3 spec chenh_lech tren bang ky -> chenh_ky, giu cot", (kq or {}).get("loai") == "chenh_ky"
          and _gt(kq) == -43833)
    kq = pt({"kind": "about_result", "phep_tinh": {"loai": "chenh_lech"}}, "tỷ lệ đạt giảm bao nhiêu?")
    check("C4 cot theo cau -> diem %% -7.92 (%r)" % (kq,), _gt(kq) == -7.92)
    kq = pt({"kind": "about_result", "phep_tinh": {"loai": "khac"}}, "giảm bao nhiêu?")
    # E300 (GS E312, brief item 2): 'khac' is the only spec and the question
    # wording no longer upgrades it -> no period diff is guessed.
    check("C5 'khac' + tu khoa -> khong doan chenh_ky (%r)" % (kq,), kq is None or (kq or {}).get("loai") != "chenh_ky")
    kq = pt({"kind": "about_result"}, "hơn bao nhiêu?")
    # E300 (GS E312, brief item 2): the B65-4e question class has no ticket
    # field; with no phep_tinh on the ticket nothing is guessed -> None.
    check("C6 khong phieu phep_tinh -> None, khong doan (%r)" % (kq,), kq is None)
    # So voi ke hoach -> khong phai chenh ky
    kq = pt({"kind": "about_result", "phep_tinh": {"loai": "con_thieu_ke_hoach"}}, "giảm bao nhiêu so với kế hoạch?")
    check("C7 'so với kế hoạch' + spec con_thieu -> giu con_thieu (%r)" % ((kq or {}).get("loai"),),
          (kq or {}).get("loai") == "con_thieu_ke_hoach")
    kq = pt({"kind": "about_result"}, "giảm bao nhiêu so với kế hoạch?")
    check("C8 'so với kế hoạch' tu khoa -> khong chenh_ky (%r)" % (kq,), (kq or {}).get("loai") != "chenh_ky")
    kq = pt({"kind": "about_result", "phep_tinh": {"loai": "chenh_ky"}}, "thực tế kém kế hoạch bao nhiêu?")
    # E300 (GS E312): the ticket field wins over the wording; a vs-plan
    # question is a different ticket kind (con_thieu_ke_hoach, C7), the raw
    # question no longer cancels a stated chenh_ky spec.
    check("C9 spec chenh_ky + so ke hoach -> giu chenh_ky (phieu thang cau)", (kq or {}).get("loai") == "chenh_ky")
    # Bang khong theo ky -> chenh_lech giu nguyen
    kq = _pt({"kind": "about_result", "phep_tinh": {"loai": "chenh_lech", "cot": "totalActualQty"}},
             "chênh bao nhiêu", [SX[0], dict(SX[0], lineCode="SA02", totalActualQty=400)])
    check("C10 bang line -> chenh_lech nhu cu (%r)" % (kq,), (kq or {}).get("loai") == "chenh_lech" and _gt(kq) == 600)
    kq = _pt({"kind": "about_result"}, "giảm bao nhiêu?", SX)
    check("C11 bang line + 'giảm bao nhiêu' -> khong chenh_ky", (kq or {}).get("loai") != "chenh_ky")
    # Spec chenh_lech goi ten line tren bang ky -> khong chuyen
    kq = pt({"kind": "about_result", "phep_tinh": {"loai": "chenh_lech", "cot": "totalActualQty",
                                                   "dong": ["FC01", "FC02"]}}, "FC01 hơn FC02 bao nhiêu")
    check("C12 dong khong phai ky -> giu chenh_lech", (kq or {}).get("loai") == "chenh_lech")
    # Phu dinh
    for cau in ("đừng tính giảm bao nhiêu, chỉ cho bảng", "không cần tăng giảm bao nhiêu"):
        kq = pt({"kind": "about_result"}, cau)
        check("C13 phu dinh %r -> None (%r)" % (cau, kq), kq is None)
    kq = pt({"kind": "about_result"}, "bảng này nói gì?", chi_du_bao=True)
    check("C14 duong data khong hoi -> None", kq is None)
    kq = pt({"kind": "about_result", "phep_tinh": {"loai": "tong", "cot": "totalActualQty"}}, "tổng", chi_du_bao=True)
    check("C15 duong data phep khac (tong) -> van None", kq is None)


# ============================================================== D. /analyze
class PlannerH03(Planner):
    @staticmethod
    async def execute(request):
        Planner.requests.append(request)
        dec = {"entity": "production", "action": "statistic", "group_by": ["month"], "order_by": None,
               "limit": None, "metrics": None, "template_id": "prod.po.actual.month", "adapter": "mes",
               "viz": "table", "filters": {"factoryCode": "TMS", "from": "2026-07-01", "to": "2026-08-31"}}
        return {"data": copy.deepcopy(BANG_H03), "count": 2, "_execution_plan": dec, "_semantic_plan": None}


def phan_d():
    install()
    goc_planner = appmod.planner
    synthesis.answer_about_result = cap_about
    synthesis.generate_analysis = cap_analysis
    oee_service.OeeService.lich_hom_nay = Lich.lich_hom_nay
    appmod._gio_hien_tai = lambda: GIO_CA
    try:
        client = TestClient(appmod.app, raise_server_exceptions=False)
        appmod.planner = PlannerH03
        nc = {"factory_code": "TMS", "last_entity": "production", "last_group_by": ["month"],
              "last_time_from": "2026-07-01", "last_time_to": "2026-08-31"}
        dp = {"kind": "data", "tool": "san_luong",
              "args": {"factory": "TMS", "from": "2026-07-01", "to": "2026-08-31", "group_by": ["month"]}}
        # E300: the selector answer is a ticket carrying phep_tinh.loai
        # (chenh_ky for D1/D1b, con_thieu_ke_hoach for D3); ask2 phieu=True
        # runs the real ticket conversion (period from the plan args too).
        dp_ck = dict(dp, phep_tinh={"loai": "chenh_ky"})
        code, b = ask2(client, "giảm bao nhiêu?", dp_ck, "e1", saved=nc, bang=BANG_H03, cat=False, phieu=True)
        kq = CAP["analysis"][0] if CAP["analysis"] else None
        k = synthesis.khoi_phep_tinh(kq, True) if kq else ""
        check("D1 H03.2 duong data -> khoi -43833, 93 986 -> 50 153 (%s %r)" % (code, k[:200]),
              code == 200 and _so_trong(k, -43833) and re.search(r"93.?986 → 50.?153", k) is not None)
        # Groq ban: khoi phep tinh noi vao loi van du phong
        CAP["analysis"] = []
        goc_ga = synthesis.generate_analysis

        async def ga_none(**kw):
            CAP["analysis"].append(kw.get("phep_tinh"))
            return None
        synthesis.generate_analysis = ga_none
        code, b = ask2(client, "giảm bao nhiêu?", dp_ck, "e1b", saved=nc, bang=BANG_H03, cat=False, phieu=True)
        synthesis.generate_analysis = goc_ga
        txt = str(b)
        check("D1b Groq ban -> khoi so toi nguoi dung (%r)" % txt[:300], _so_trong(txt, -43833))
        # about_result (bang cu khong co cot ke hoach -> B65-4e giu bang cu)
        b2 = [{"month": "2026-07", "totalActualQty": 93986.0}, {"month": "2026-08", "totalActualQty": 50153.0}]
        # E300: the about_result ticket names the table metric (chi_so) like
        # a real selector ticket; without it the checked frame is not a
        # result-view frame and the question falls back to a data query.
        code, b = ask2(client, "giảm bao nhiêu?", {"kind": "about_result", "khung": {"chi_so": ["actual_production_qty"]},
                                                  "phep_tinh": {"loai": "chenh_ky"}},
                       "e2", saved=nc, bang=b2, cat=False, phieu=True)
        kq = CAP["about"][0] if CAP["about"] else None
        check("D2 about_result -> QA nhan chenh_ky -43833 (%s %r)" % (code, kq), code == 200 and _gt(kq) == -43833)
        # So voi ke hoach tren duong data -> khong chenh_ky
        code, b = ask2(client, "giảm bao nhiêu so với kế hoạch?",
                       dict(dp, phep_tinh={"loai": "con_thieu_ke_hoach"}), "e3", saved=nc, bang=BANG_H03,
                       cat=False, phieu=True)
        kq = CAP["analysis"][0] if CAP["analysis"] else None
        check("D3 'so với kế hoạch' duong data -> khong chenh_ky (%r)" % (kq,), (kq or {}).get("loai") != "chenh_ky")
        # Du bao cuoi ca hom nay: qua luat ngoai pham vi -> tang phep tinh
        appmod.planner = _NSN["PlannerSX"]
        dbp = {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}, "phep_tinh": {"loai": "du_bao_cuoi_ca"}}
        code, b = ask2(client, "dự báo sản lượng cuối ca hôm nay của TMS", dbp, "e4", phieu=True)
        kq = CAP["analysis"][0] if CAP["analysis"] else None
        txt = str(b)
        check("D4 'dự báo ... cuối ca hôm nay' khong bi chan, toi du bao (%s %r %r)" % (code, kq, txt[:200]),
              code == 200 and "chưa dự báo" not in txt and (kq or {}).get("loai") == "du_bao_cuoi_ca"
              and len(Lich.goi) == 1)
        Lich.tra = "rong"
        code, b = ask2(client, "dự báo sản lượng cuối ca hôm nay của TMS", dbp, "e4b", phieu=True)
        Lich.tra = "ca12"
        kq = CAP["analysis"][0] if CAP["analysis"] else None
        check("D4b lich ca rong -> khong tinh co ly do (%r)" % (kq,), kq is not None and kq.get("khong_tinh_duoc"))
        # CAN-S2 (E300, brief item 3): the out-of-scope forecast sentence was
        # produced by a gate reading the raw question together with a data
        # plan; GS E312 removed that read and no ticket field carries a
        # forecast-scope flag, so these three cases stay red until GS decides
        # the ticket shape for out-of-scope forecasts. Input below is the
        # lawful ticket conversion of the old data plan.
        for cau in ("dự báo sản lượng tháng sau", "dự báo nhu cầu hôm nay", "forecast next month"):
            code, b = ask2(client, cau, dbp, "e5", phieu=True)
            txt = str(b)
            check("D5 %r van ngoai pham vi (%r)" % (cau, txt[:160]),
                  code == 200 and ("chưa dự báo" in txt or "forecasting" in txt) and not CAP["analysis"])
    finally:
        appmod.planner = goc_planner
        appmod._gio_hien_tai = _REAL_GIO
        restore()


# ============================================================== E. ReDoS
def phan_e():
    t0 = time.time()
    for s in ("giảm " * 20000, "tăng thêm " * 10000, "how much did " * 5000, "얼마 " * 20000, "감소" * 20000,
              "so voi " * 15000, "ke hoach " * 10000, "dự báo hôm nay " * 5000, "a" * 100000):
        P.doan_loai(s)
        P.so_voi_ke_hoach(s)
        P.cot_theo_cau(s, BANG_H03)
        P.la_du_bao_ca(s)
    check("E1 mau moi ReDoS < 0,5 s (%.2f)" % (time.time() - t0), time.time() - t0 < 0.5)
    t0 = time.time()
    P.tinh({"loai": "chenh_ky"}, [{"month": "2026-%05d" % i, "totalActualQty": i} for i in range(5000)])
    check("E2 bang 5000 ky < 0,5 s", time.time() - t0 < 0.5)


import logging  # noqa: E402

sys.stdout = _STDOUT_GIU
logging.disable(logging.CRITICAL)
try:
    phan_a()
    phan_b()
    phan_c()
    phan_d()
    phan_e()
finally:
    oee_service.OeeService.lich_hom_nay = _REAL_LICH
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
