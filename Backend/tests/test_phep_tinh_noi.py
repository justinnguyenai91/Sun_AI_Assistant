# -*- coding: utf-8 -*-
"""B65-3 luot 2-3 (tang 5b) — noi phep tinh bang ma vao bo chon, synthesis va /analyze; du bao cuoi ca TMS.

A. Bo chon (tool_selector._validate): spec phep_tinh hop le giu o about_result / data; enum la, muc tieu am / 0,
   cot sai kieu, dong rac, spec rac -> bo spec, KHONG doi kind; "khac" giu de ma tra "chua tinh duoc"; chat khong
   mang spec; E4 data -> about_result mang spec theo. _RULES liet ke du cac phep.
B. Synthesis: prompt QA VI / EN khong con "TINH TOAN / CALCULATE" (LLM tu tinh), co luat chi chep KET QUA PHEP TINH;
   khoi phep tinh vao prompt QA / phan tich, ten cot ky thuat doi sang ten hien thi (B65-4d), <= gioi han 413.
C. _phep_tinh_cho_bang (app.py): spec bo chon / cot khong co -> du phong tu khoa; du bao chi TMS + ngay SX dang chay
   + nguoi dung hoi (DJVN / ky cu / ngoai ca / khong lich / lich rong -> ly do, 0 MES khi khong du dieu kien);
   00-06 VN thuoc ngay SX truoc; can_moi_ngay so ngay lich + ghi chu; EN; ghi nguon tang 7; dau vao rac.
D. Qua /analyze (Groq / planner / Redis / MES gia): about_result truyen phep_tinh vao QA; Groq ban -> khoi ket qua
   van toi nguoi dung; duong data: du bao khi hoi, 0 du bao + 0 lich khi khong hoi; DJVN tu choi co ly do;
   B53b2rv(1) co cat ghi TRUOC bang moi; B53b2rv(2) entity None + bang khong co cot san luong -> khong nhanh top SL;
   R5B-V3 D8a/D8b: nhanh top bang cu doc KHUNG phieu (co khung giam + actual_production_qty -> vao nhanh;
   khong khung -> khong vao), khong con doc cau tho.
E. Gac: khong phep chia trong _phep_tinh_cho_bang; ket qua du bao luon co chu "du bao"; tu khoa du phong < 0,5 s
   tren cau 20.000 ky tu.
F. Dot bien: bo chon khong kiem spec / ngay SX theo ngay lich -> ca tuong ung phai HONG.

Chay: python tests/test_phep_tinh_noi.py (tu Backend). 0 Groq, 0 MES. Khong ghi / xoa file nao.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import copy
import inspect
import io
import os
import re
import sys
import time
import tokenize

HERE = os.path.dirname(os.path.abspath(__file__))
# Khung /analyze gia (Groq / planner / Redis / MES) cua test_dinh_tuyen_chung
SRC = open(os.path.join(HERE, "test_dinh_tuyen_chung.py"), encoding="utf-8").read()
NS = {"__name__": "dtc", "__file__": os.path.join(HERE, "test_dinh_tuyen_chung.py")}
exec(compile(SRC[:SRC.index("logging.disable(logging.NOTSET)")], "test_dinh_tuyen_chung(phan dau)", "exec"), NS)  # noqa: S102
# Lich gia dung cau truc ban ghi that cua test_phep_tinh_chung (phan dau, truoc cac ca). Phan dau do cung boc lai
# sys.stdout -> giu ban boc truoc, khong thi no bi don rac va dong luon buffer chung.
_STDOUT_GIU = sys.stdout
SRC2 = open(os.path.join(HERE, "test_phep_tinh_chung.py"), encoding="utf-8").read()
NS2 = {"__name__": "ptc", "__file__": os.path.join(HERE, "test_phep_tinh_chung.py")}
exec(compile(SRC2[:SRC2.index("# ============================================================== A. lich ca")],  # noqa: S102
             "test_phep_tinh_chung(phan dau)", "exec"), NS2)

install = NS["install"]
restore = NS["restore"]
TestClient = NS["TestClient"]
appmod = NS["appmod"]
Planner = NS["Planner"]
Dem = NS["Dem"]
BatLog = NS["BatLog"]
Groq = NS["Groq"]
Ctx = NS["Ctx"]
FC = NS["FC"]
ts = NS["ts"]
synthesis = NS["synthesis"]
L = NS2["L"]
P = NS2["P"]
vn = NS2["vn"]
ca12 = NS2["ca12"]
D = NS2["D"]

from app.ai import kiem_so  # noqa: E402
from app.ai import chi_ra_top  # noqa: E402
from app.adapters import oee_service  # noqa: E402

fails = 0
total = 0


def bo_khung(ct):
    """B98+B101 (S1 22/10): chan chi thay CAU CHINH; dong khung do ma gan (chi so · nha may · ky) van dung dau.
    Test nay kiem cau chinh -> bo doan khung dau (chi khi co " · ")."""
    ct = ct if isinstance(ct, str) else ""
    dau, _, sau = ct.partition("\n\n")
    return sau if sau and " · " in dau else ct


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


NGAY = D.isoformat()                      # 2026-09-10, ngay SX cua lich gia
GIO_CA = vn(10, 0)                        # 10:00 VN: 240/660 phut lam cua SHIFT 1 da qua
SX = [{"lineCode": "SA01", "totalPlanQty": 3000, "totalActualQty": 1000, "plan_attainment_percent": 33.33},
      {"lineCode": "SA02", "totalPlanQty": 2000, "totalActualQty": 500, "plan_attainment_percent": 25.0}]
LOI = [{"symptom": "Short", "defect_count": 30, "defect_percent": 0.3},
       {"symptom": "Open", "defect_count": 10, "defect_percent": 0.1}]
SRC_TMS = {"factory": "TMS", "from": NGAY, "to": NGAY, "entity": "production"}


class Lich:
    """Gia OeeService.lich_hom_nay: dem luot goi (= luot MES that)."""
    goi = []
    tra = "ca12"

    @staticmethod
    async def lich_hom_nay(self, factory, ngay_sx, token=None, bao_loi=False):
        Lich.goi.append((factory, str(ngay_sx)))
        if Lich.tra == "ca12":
            return L.doan_tu_api(ca12(), ngay_sx)
        if Lich.tra == "rong":
            return L.doan_tu_api([], ngay_sx)
        return None


_REAL_LICH = oee_service.OeeService.lich_hom_nay
_REAL_GIO = appmod._gio_hien_tai
# Ca file: lich ca la gia (0 luot MES that), tra lai o cuoi
oee_service.OeeService.lich_hom_nay = Lich.lich_hom_nay


def _pt(plan, cau, rows, src=SRC_TMS, locale="vi", cat=False, chi_du_bao=False, now=GIO_CA, lich="ca12"):
    Lich.goi = []
    Lich.tra = lich
    appmod._gio_hien_tai = lambda: now
    try:
        return asyncio.new_event_loop().run_until_complete(
            appmod._phep_tinh_cho_bang(plan, cau, rows, src, locale, cat, chi_du_bao=chi_du_bao))
    finally:
        appmod._gio_hien_tai = _REAL_GIO


# E300 (GS E312/E574): _phep_tinh_cho_bang reads the spec only from the plan
# built by the real ticket conversion (ticket_adapter.to_legacy_obj +
# hieu_cau.kiem_khung); the ticket carries phep_tinh.loai /
# muc_tieu_nguyen_van from the legacy plan spec. cot / dong have no ticket
# field, so a ticket plan never carries them.
import _ticket_plan as _tp_s3  # noqa: E402
from app.planner import ticket_adapter as _ta_s3  # noqa: E402
from app.planner.hieu_cau import kiem_khung as _kk_s3  # noqa: E402


def _pt_phieu(plan, cau, loai=None):
    t = _tp_s3.to_ticket(plan)
    spec = plan.get("phep_tinh") if isinstance(plan, dict) else None
    spec = spec if isinstance(spec, dict) else {}
    t["phep_tinh"] = {"loai": loai or spec.get("loai") or "",
                       "muc_tieu_nguyen_van": str(spec["muc_tieu"]) if spec.get("muc_tieu") is not None else ""}
    obj = _ta_s3.to_legacy_obj(copy.deepcopy(t))
    obj["khung"] = _kk_s3(obj, cau, {}) or {}
    return obj


def _ptf(plan, cau, rows, loai=None, **kw):
    return _pt(_pt_phieu(plan, cau, loai=loai), cau, rows, **kw)


def _so(kq, i=0):
    try:
        return kq["ket_qua"][i]["gia_tri"]
    except Exception:  # noqa: BLE001
        return None


# ============================================================== A. bo chon
def phan_a():
    v = ts._validate
    ab = v({"kind": "about_result", "phep_tinh": {"loai": "tong", "cot": "totalActualQty"}}, {})
    check("A1 about_result giu spec tong", ab == {"kind": "about_result",
                                                  "phep_tinh": {"loai": "tong", "cot": "totalActualQty"}})
    d = v({"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"},
           "phep_tinh": {"loai": "du_bao_cuoi_ca"}}, {})
    check("A2 data giu spec du bao + tool", (d or {}).get("tool") == "san_luong"
          and (d or {}).get("phep_tinh") == {"loai": "du_bao_cuoi_ca"})
    for spec in ({"loai": "nhan_doi"}, {"loai": "TONG"}, {"loai": ""}, {"loai": None}, {"loai": 3},
                 {"loai": "con_thieu_ke_hoach", "muc_tieu": -5}, {"loai": "con_thieu_ke_hoach", "muc_tieu": 0},
                 {"loai": "con_thieu_ke_hoach", "muc_tieu": "abc"}, {"loai": "tong", "cot": 5},
                 {"loai": "tong", "cot": "x" * 200}, {"loai": "tong", "dong": [None]}, {"loai": "tong", "dong": ["a"] * 50},
                 "tong", ["tong"], 7, None, {"cot": "totalActualQty"}):
        for kind, extra in (("about_result", {}), ("data", {"tool": "san_luong", "args": {}})):
            r = v(dict({"kind": kind, "phep_tinh": spec}, **extra), {})
            check("A3 %s spec rac %r -> bo spec, giu kind (%r)" % (kind, spec, r),
                  isinstance(r, dict) and r.get("kind") == kind and "phep_tinh" not in r)
    k = v({"kind": "about_result", "phep_tinh": {"loai": "khac", "cot": "x"}}, {})
    check("A4 'khac' giu (ma tra chua tinh duoc + goi y)", (k or {}).get("phep_tinh") == {"loai": "khac"})
    c = v({"kind": "chat", "phep_tinh": {"loai": "tong"}}, {})
    check("A5 chat khong mang spec", c == {"kind": "chat"})
    mt = v({"kind": "about_result", "phep_tinh": {"loai": "con_thieu_ke_hoach", "muc_tieu": "5000",
                                                   "dong": "SA01"}}, {})
    check("A6 muc tieu chuoi so -> so, dong chuoi -> list",
          (mt or {}).get("phep_tinh") == {"loai": "con_thieu_ke_hoach", "muc_tieu": 5000.0, "dong": ["SA01"]})
    for loai in P.LOAI + ("khac",):
        check("A7 _RULES co phep %s" % loai, loai in ts._RULES)
# HAM-CHET V1 (GS E516): chinh_theo_bang_cu removed, no production caller
# The A8 case called it directly and was removed with it; the live E4 flip is
# covered by test_e4_phieu and test_b65_4c section C.

def phan_b():
    for ten in ("QA_SYSTEM_PROMPT_VI", "QA_SYSTEM_PROMPT_EN", "SYSTEM_PROMPT_VI", "SYSTEM_PROMPT_EN"):
        p = getattr(synthesis, ten)
        check("B1 %s khong con TINH TOAN / CALCULATE" % ten, "TÍNH TOÁN" not in p and "CALCULATE" not in p)
    src = open(synthesis.__file__, encoding="utf-8").read()
    check("B2 synthesis.py khong con TINH TOAN / CALCULATE", "TÍNH TOÁN" not in src and "CALCULATE" not in src)
    check("B3 QA VI co luat chi chep KET QUA PHEP TINH", "KẾT QUẢ PHÉP TÍNH" in synthesis.QA_SYSTEM_PROMPT_VI)
    check("B3 QA EN co luat chi chep CALCULATION RESULT", "CALCULATION RESULT" in synthesis.QA_SYSTEM_PROMPT_EN)
    kq = P.tinh({"loai": "tong", "cot": "totalActualQty"}, SX)
    for is_vi in (True, False):
        k = synthesis.khoi_phep_tinh(P.tinh({"loai": "tong", "cot": "totalActualQty"}, SX,
                                            lang="vi" if is_vi else "en"), is_vi)
        check("B4 khoi %s co so 1500 va KHONG co ten cot ky thuat (%r)" % (is_vi, k[:80]),
              "1,500" in k or "1.500" in k or "1500" in k)
        check("B4b khoi %s doi ten cot -> ten hien thi" % is_vi, "totalActualQty" not in k)
    um = synthesis._qa_user_message("tổng bao nhiêu", SX, True, SRC_TMS, "[]", None, phep_tinh=kq)
    check("B5 prompt QA co khoi KET QUA PHEP TINH", "KẾT QUẢ PHÉP TÍNH" in um)
    um0 = synthesis._qa_user_message("tổng bao nhiêu", SX, True, SRC_TMS, "[]", None)
    check("B6 khong co phep -> khong co khoi", "KẾT QUẢ PHÉP TÍNH" not in um0)
    db = P.tinh({"loai": "du_bao_cuoi_ca"}, SX, nha_may="TMS", ky_dang_chay=True,
                lich={"da_qua": 240, "tong": 660, "ca_hien_tai": "SHIFT 1", "ghi_chu": []})
    bm = synthesis._build_user_message("đến cuối ca được bao nhiêu", SX, "production", "vi", None,
                                       data_text="[]", source=SRC_TMS, phep_tinh=db)
    check("B7 prompt phan tich co khoi du bao + chu 'dự báo'", "KẾT QUẢ PHÉP TÍNH" in bm and "dự báo" in bm)
    bm0 = synthesis._build_user_message("hôm nay bao nhiêu", SX, "production", "vi", None, data_text="[]",
                                        source=SRC_TMS)
    check("B8 khong hoi -> prompt phan tich khong co du bao", "dự báo" not in bm0 and "KẾT QUẢ PHÉP TÍNH" not in bm0)
    dai = {"loai": "tong", "ket_qua": [{"nhan": "x" * 50, "gia_tri": i, "don_vi": "sp"} for i in range(200)],
           "cong_thuc": "", "ghi_chu": [], "khong_tinh_duoc": None, "lang": "vi"}
    check("B9 khoi <= gioi han 413", len(synthesis.khoi_phep_tinh(dai, True)) <= P.GIOI_HAN_KHOI + 50)
    for rac in (None, "x", 5, [], {"loai": "tong"}):
        try:
            synthesis.khoi_phep_tinh(rac, True)
            ok = True
        except Exception:  # noqa: BLE001
            ok = False
        check("B10 khoi_phep_tinh(%r) khong nem loi" % (rac,), ok)
    sig = inspect.signature(synthesis.answer_about_result)
    check("B11 answer_about_result nhan phep_tinh=", "phep_tinh" in sig.parameters)
    check("B11 generate_analysis nhan phep_tinh=", "phep_tinh" in inspect.signature(synthesis.generate_analysis).parameters)


# ============================================================== C. _phep_tinh_cho_bang
def phan_c():
    kq = _pt({"kind": "about_result", "phep_tinh": {"loai": "tong", "cot": "totalActualQty"}}, "tổng", SX)
    check("C1 spec tong -> 1500", _so(kq) == 1500 and not kq.get("khong_tinh_duoc"))
    # E300: cot has no ticket field; the ticket carries only loai=tong, and a
    # tong spec with no column on a multi-column table asks which column.
    kq = _ptf({"kind": "about_result", "phep_tinh": {"loai": "tong", "cot": "khongCo"}}, "tổng sản lượng", SX)
    check("C2 phieu loai tong, khong cot -> hoi lai cot nao (%r)" % (kq or {}).get("khong_tinh_duoc"),
          (kq or {}).get("loai") == "tong" and "cột nào" in ((kq or {}).get("khong_tinh_duoc") or ""))
    check("C3 cot khong co + cau khong xin phep -> None",
          _pt({"kind": "about_result", "phep_tinh": {"loai": "tong", "cot": "khongCo"}}, "vì sao thấp", SX) is None)
    check("C4 khong spec, khong tu khoa -> None", _pt({"kind": "about_result"}, "vì sao thấp vậy", SX) is None)
    kq = _pt({"kind": "about_result", "phep_tinh": {"loai": "khac"}}, "nhân đôi giúp mình", SX)
    check("C5 'khac' -> chua tinh duoc + goi y cac phep",
          kq and kq.get("khong_tinh_duoc") and "tổng" in kq["khong_tinh_duoc"])
    kq = _pt({"kind": "about_result", "phep_tinh": {"loai": "trung_binh", "cot": "plan_attainment_percent"}},
             "trung bình", SX)
    check("C6 trung binh %% = Σtu/Σmau (1500/5000 = 30), khong TB cong (29.17) (%r)" % _so(kq), _so(kq) == 30.0)
    # ---- du bao
    kq = _pt({"kind": "about_result", "phep_tinh": {"loai": "du_bao_cuoi_ca"}}, "đến cuối ca được bao nhiêu", SX)
    txt = P.khoi_van_ban(kq) if kq else ""
    check("C7 du bao TMS 10:00 -> 1500 x 660 / 240 = 4125, 1 luot lich (%r %r)" % (_so(kq, 1), Lich.goi),
          _so(kq, 1) == 4125 and len(Lich.goi) == 1 and "dự báo" in txt and "240" in txt and "660" in txt)
    kq = _pt({"kind": "about_result", "phep_tinh": {"loai": "du_bao_cuoi_ca"}}, "đến cuối ca được bao nhiêu", SX,
             src=dict(SRC_TMS, factory="FAC01"))
    check("C8 ma MES FAC01 cung la TMS", _so(kq, 1) == 4125)
    kq = _pt({"kind": "about_result", "phep_tinh": {"loai": "du_bao_cuoi_ca"}}, "đến cuối ca được bao nhiêu", SX,
             src=dict(SRC_TMS, factory="DJVN"))
    check("C9 DJVN -> tu choi co ly do, 0 luot lich (%r)" % (kq or {}).get("khong_tinh_duoc"),
          kq and "TMS" in (kq.get("khong_tinh_duoc") or "") and not kq["ket_qua"] and Lich.goi == [])
    kq = _pt({"kind": "about_result", "phep_tinh": {"loai": "du_bao_cuoi_ca"}}, "đến cuối ca", SX,
             src=dict(SRC_TMS, **{"from": "2026-09-09", "to": "2026-09-09"}))
    check("C10 spec du bao tren ky cu -> ly do 'ngay SX dang chay', 0 lich",
          kq and "đang chạy" in (kq.get("khong_tinh_duoc") or "") and Lich.goi == [])
    check("C11 tu khoa 'cuoi ca' tren ky DA DONG -> None (khong hoi du bao)",
          _pt({"kind": "about_result"}, "sản lượng cuối ca hôm qua", SX,
              src=dict(SRC_TMS, **{"from": "2026-09-09", "to": "2026-09-09"})) is None and Lich.goi == [])
    # E300: C12-C20 ride on a ticket carrying phep_tinh.loai=du_bao_cuoi_ca
    # (the old keyword-only input is no longer read, GS E312).
    _DB = "du_bao_cuoi_ca"
    kq = _ptf({"kind": "about_result"}, "đến cuối ca được bao nhiêu", SX, loai=_DB, src=dict(SRC_TMS, factory="DJVN"))
    check("C12 phieu du bao + DJVN hom nay -> tu choi co ly do", kq and "TMS" in (kq.get("khong_tinh_duoc") or ""))
    kq = _ptf({"kind": "about_result"}, "dự báo cuối ca", SX, loai=_DB, lich=None)
    check("C13 khong lay duoc lich -> ly do 'không có lịch'", kq and "lịch" in (kq.get("khong_tinh_duoc") or ""))
    kq = _ptf({"kind": "about_result"}, "dự báo cuối ca", SX, loai=_DB, lich="rong")
    check("C14 lich rong -> ly do + ghi chu", kq and kq.get("khong_tinh_duoc") and kq.get("ghi_chu"))
    kq = _ptf({"kind": "about_result"}, "dự báo cuối ca", SX, loai=_DB, now=vn(19, 0))
    check("C15 19:00 VN (sau SHIFT 1) -> ngoai ca", kq and "ngoài ca" in (kq.get("khong_tinh_duoc") or ""))
    kq = _ptf({"kind": "about_result"}, "dự báo cuối ca", SX, loai=_DB, now=vn(10, 15))
    check("C16 giua gio nghi 10:15 -> van 240 phut da qua (%r)" % _so(kq, 1), _so(kq, 1) == 4125)
    kq = _ptf({"kind": "about_result"}, "dự báo cuối ca", SX, loai=_DB, now=vn(2, 0, ngay=11))
    check("C17 02:00 VN 11/09 thuoc ngay SX 10/09 -> ky 10/09 dang chay (goi lich 10/09) (%r)" % Lich.goi,
          Lich.goi == [("TMS", NGAY)])
    kq = _ptf({"kind": "about_result"}, "forecast to end of shift", SX, loai=_DB, locale="en")
    check("C18 EN -> 'forecast'", kq and "forecast" in P.khoi_van_ban(kq, "en"))
    kq = _ptf({"kind": "about_result"}, "dự báo cuối ca", SX, loai=_DB, cat=True)
    check("C19 bang cat -> khong du bao", kq and kq.get("khong_tinh_duoc") and not kq["ket_qua"])
    kq = _ptf({"kind": "about_result"}, "dự báo cuối ca", LOI, loai=_DB)
    check("C20 bang loi (khong cot san luong) -> ly do", kq and kq.get("khong_tinh_duoc"))
    # ---- duong data: chi du bao
    check("C21 duong data + spec tong -> None (chi du bao)",
          _pt({"kind": "data", "phep_tinh": {"loai": "tong"}}, "tổng", SX, chi_du_bao=True) is None)
    check("C22 duong data, cau khong hoi -> None, 0 lich",
          _pt({"kind": "data"}, "hôm nay STATOR được bao nhiêu", SX, chi_du_bao=True) is None and Lich.goi == [])
    # ---- can moi ngay
    kq = _pt({"kind": "about_result", "phep_tinh": {"loai": "can_moi_ngay"}}, "mỗi ngày cần bao nhiêu", SX,
             src=dict(SRC_TMS, **{"from": "2026-09-01", "to": "2026-09-30"}))
    check("C23 can moi ngay: con thieu 3500 / 21 ngay lich (10->30/09) = 167 + ghi chu ngay lich (%r)"
          % (kq or {}).get("ket_qua"),
          kq and any(k["gia_tri"] == 167 for k in kq["ket_qua"]) and any("ngày lịch" in g for g in kq["ghi_chu"]))
    kq = _pt({"kind": "about_result", "phep_tinh": {"loai": "can_moi_ngay"}}, "mỗi ngày cần bao nhiêu", SX,
             src=dict(SRC_TMS, **{"from": "2026-08-01", "to": "2026-08-31"}))
    check("C24 can moi ngay ky da dong -> ly do", kq and kq.get("khong_tinh_duoc"))
    # ---- ghi nguon tang 7
    kiem_so.begin()
    kq = _ptf({"kind": "about_result"}, "dự báo cuối ca", SX, loai=_DB)
    ng = kiem_so.nguon_hien_tai()
    check("C25 so du bao co nguon (tang 7)", 4125.0 in kiem_so.tap_hop_le(ng))
    # ---- dau vao rac
    for plan, rows, src in ((None, SX, SRC_TMS), ("x", SX, SRC_TMS), ({"phep_tinh": "tong"}, SX, SRC_TMS),
                            ({"kind": "about_result"}, None, SRC_TMS), ({"kind": "about_result"}, [], SRC_TMS),
                            ({"kind": "about_result"}, ["x", 3], SRC_TMS), ({"kind": "about_result"}, SX, None),
                            ({"kind": "about_result"}, SX, {"from": 5, "to": ["x"], "factory": {}})):
        try:
            _pt(plan, "tổng \ud800" + "a" * 3000, rows, src=src)
            ok = True
        except Exception:  # noqa: BLE001
            ok = False
        check("C26 rac plan=%r rows=%r src=%r khong nem loi" % (plan, str(rows)[:20], src), ok)


# ============================================================== D. /analyze
# E758: 'hom nay' here is a ky_lich calendar day (E674: "'hom nay'
# (ky_lich ngay nay)"), NOT the trong_ngay window of test_b66_noi.py:91
# (TG_HOMNAY, for dem_serial). A trong_ngay frame with bat_dau
# dau_ngay_lam_viec / ket_thuc bay_gio makes select() add args.time_window,
# and app.py:5190 (intraday branch) then returns before _phep_tinh runs,
# so no forecast ever reaches the user. Same value as
# fs.calendar("hom nay", "ngay", "nay").
_TG_HOM_NAY = {"kieu": "ky_lich", "nguyen_van": "hôm nay", "don_vi": "ngay", "vi_tri": "nay"}


def _khung_that(tool, tg, text):
    """KHOAN-E674 (GS E312/E554), restored KHOAN-E758 from
    Backend/tests/test_b65_7_luot2.py:65 (verbatim copy, not an import:
    test_b65_3_tester.py execs a text slice of this file, and every E674
    test file keeps its own copy of this helper; it must sit inside the
    D slice that test_b65_3_tester.py execs, i.e. after the D header and
    before def phan_d). Old-shape frame for a fake legacy LLM plan. Same
    real path as test_b65_7_luot2._khung_that: the period comes from
    ticket_adapter.to_legacy_obj on an LLM-shaped ticket, validated by
    hieu_cau.kiem_khung on that legacy obj. The ticket's thoi_gian
    nguyen_van is in the question's own language. No hand-written
    thoi_gian. The raw adapter frame is carried (not the validated
    frame): hieu_cau._kiem_khung reads a legacy plan's period only when
    its khung carries loai_cau, and select() then validates it with
    kiem_khung. The loai_cau tag is the validated frame's own kind. The
    ticket's flat period fields are hoisted back onto thoi_gian: the
    adapter folds them into a nested moc, but the ticket schema carries
    them flat, and the fake-Groq round trip (to_ticket) copies only flat
    str fields -- without thang_nguyen_van the adapter cannot rebuild
    the moc and doi_moc answers HoiLai('moc_la')."""
    from app.planner import ticket_adapter as _ta
    from app.planner.hieu_cau import kiem_khung as _kk
    _ticket = {"loai_cau": "du_lieu", "cong_cu": tool, "chi_so": ["x"],
               "thoi_gian": copy.deepcopy(tg)}
    _legacy = _ta.to_legacy_obj(_ticket)
    _frame = _kk(_legacy, text, {})
    if not _frame:
        raise AssertionError("E674: ticket frame does not validate: %r" % (tg,))
    _khung = dict(_legacy.get("khung") or {})
    _khung["loai_cau"] = _frame["kind"]
    _tg = _khung.get("thoi_gian") if isinstance(_khung.get("thoi_gian"), dict) else {}
    for _f in ("don_vi", "vi_tri", "so_nguyen_van", "ngay_nguyen_van",
               "thang_nguyen_van", "nam_nguyen_van", "bat_dau", "ket_thuc",
               "tu_nguyen_van", "den_nguyen_van"):
        if isinstance(tg.get(_f), str) and tg[_f]:
            _tg[_f] = tg[_f]
    return _khung


CAP = {"about": [], "analysis": []}


async def cap_about(question, rows, locale="vi", source=None, phep_tinh=None):
    CAP["about"].append(phep_tinh)
    return CAP.get("about_tra", "tra loi bang cu gia")


async def cap_analysis(**kw):
    CAP["analysis"].append(kw.get("phep_tinh"))
    return "nhan xet gia"


class PlannerSX(Planner):
    fac = "TMS"

    @staticmethod
    async def execute(request):
        Planner.requests.append(request)
        dec = {"entity": "production", "action": "statistic", "group_by": ["line"], "order_by": None,
               "limit": None, "metrics": None, "template_id": "x", "adapter": "oee", "viz": "table",
               "filters": {"factoryCode": PlannerSX.fac, "from": NGAY, "to": NGAY}}
        return {"data": copy.deepcopy(SX), "count": len(SX), "_execution_plan": dec, "_semantic_plan": None}


SET_LOG = []


def _phieu_pt(text, plan):
    """E300: the selector answer for /analyze cases is a real ticket (the
    dinh_tuyen _phieu conversion) that also carries the plan phep_tinh spec
    (loai / muc_tieu), which _ticket_plan.to_ticket does not copy."""
    t = NS["_phieu"](text, plan)
    if isinstance(t, dict) and "loai_cau" in t and isinstance(plan, dict) \
            and plan.get("kind") == "about_result" and not t.get("tham_chieu"):
        # A follow-up about the table on screen: the model ticket names the
        # reference explicitly (ticket_adapter docstring, E574).
        t["tham_chieu"] = "ket_qua_tren_man"
    if isinstance(t, dict) and "loai_cau" in t and isinstance(plan, dict) \
            and isinstance(plan.get("phep_tinh"), dict):
        spec = plan["phep_tinh"]
        t["phep_tinh"] = {"loai": spec.get("loai") or "",
                           "muc_tieu_nguyen_van": str(spec["muc_tieu"]) if spec.get("muc_tieu") is not None else ""}
    return t


def ask2(client, text, plan, sid, saved=None, bang=None, cat=None, phieu=False):
    Groq.plan = _phieu_pt(text, plan) if phieu else plan
    for k in [k for k in FC.store if k.startswith("toolsel:") or k.startswith("session:")]:
        FC.store.pop(k, None)
    if bang is not None:
        FC.store["session:%s:last_result" % sid] = copy.deepcopy(bang)
    if cat is not None:
        FC.store["session:%s:last_result_cat" % sid] = cat
    Ctx.saved = dict(saved or {})
    Planner.requests = []
    Dem.route = Dem.about = Dem.mes = 0
    CAP["about"], CAP["analysis"] = [], []
    Lich.goi = []
    SET_LOG.clear()
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", "locale": "vi", "session_id": sid,
                                                                    "factoryCode": "TMS"}},
                    headers={"Authorization": "Bearer " + NS["API_KEY"]})
    try:
        return r.status_code, r.json()
    except Exception:  # noqa: BLE001
        return r.status_code, {}


def phan_d():
    install()
    goc_set, goc_tl = FC.set, chi_ra_top.tra_loi
    dem_top = [0]

    async def set_log(key, value, ttl=3600):
        SET_LOG.append(key)
        await goc_set(key, value, ttl)

    def tl_dem(spec, rows, locale="vi", ky=None):
        dem_top[0] += 1
        return goc_tl(spec, rows, locale, ky=ky)

    synthesis.answer_about_result = cap_about
    synthesis.generate_analysis = cap_analysis
    oee_service.OeeService.lich_hom_nay = Lich.lich_hom_nay
    appmod._gio_hien_tai = lambda: GIO_CA
    appmod.planner = PlannerSX
    NS["RC"].set = set_log
    chi_ra_top.tra_loi = tl_dem
    try:
        client = TestClient(appmod.app, raise_server_exceptions=False)
        nc = {"factory_code": "TMS", "last_entity": "production", "last_time_from": NGAY, "last_time_to": NGAY}
        ab = {"kind": "about_result", "phep_tinh": {"loai": "tong", "cot": "totalActualQty"}}
        # Cau KHONG khop loi tat _ABOUT_RESULT_RE (loi tat khong goi LLM -> khong co spec, chi tu khoa du phong)
        code, b = ask2(client, "tổng thực tế của bảng vừa rồi là bao nhiêu", ab, "pt1", saved=nc, bang=SX, cat=False)
        kq = CAP["about"][0] if CAP["about"] else None
        check("D1 about_result -> QA nhan phep_tinh tong 1500, 0 MES (%s %r)" % (code, kq),
              code == 200 and _so(kq) == 1500 and Dem.mes == 0 and not Planner.requests)
        CAP["about_tra"] = None
        code, b = ask2(client, "tổng thực tế của bảng vừa rồi là bao nhiêu", ab, "pt2", saved=nc, bang=SX, cat=False)
        CAP.pop("about_tra")
        ct = str(b.get("chat_text") or "")
        check("D2 Groq ban -> khoi ket qua van toi nguoi dung, ten hien thi (%r)" % ct[:120],
              code == 200 and "KẾT QUẢ PHÉP TÍNH" in ct and ("1,500" in ct or "1.500" in ct or "1500" in ct))
        check("D2b khong lo ten cot ky thuat", "totalActualQty" not in ct)
        dbp = {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}, "phep_tinh": {"loai": "du_bao_cuoi_ca"}}
        code, b = ask2(client, "hôm nay TMS đến cuối ca được bao nhiêu", dbp, "pt3", phieu=True)
        kq = CAP["analysis"][0] if CAP["analysis"] else None
        check("D3 duong data hoi du bao -> phan tich nhan du bao 4125, 1 luot lich (%s %r %r)"
              % (code, _so(kq, 1), Lich.goi),
              code == 200 and _so(kq, 1) == 4125 and len(Lich.goi) == 1
              and "dự báo" in P.khoi_van_ban(kq))
        check("D4 B53b2rv(1): co cat ghi TRUOC bang moi (%r)" % [k.split(":")[-1] for k in SET_LOG],
              "session:pt3:last_result_cat" in SET_LOG and "session:pt3:last_result" in SET_LOG
              and SET_LOG.index("session:pt3:last_result_cat") < SET_LOG.index("session:pt3:last_result"))
        check("D4b co cat cuoi cung = gia tri that (bang du -> False)",
              FC.store.get("session:pt3:last_result_cat") is False)
        code, b = ask2(client, "hôm nay TMS được bao nhiêu", {"kind": "data", "tool": "san_luong",
                                                            "args": {"factory": "TMS"}}, "pt4", phieu=True)
        check("D5 khong hoi du bao -> phep_tinh None, <= 1 lich (chi cho moc nhip, B65-3d L2) (%r)" % CAP["analysis"],
              code == 200 and CAP["analysis"] == [None] and len(Lich.goi) <= 1)
        PlannerSX.fac = "DJVN"
        code, b = ask2(client, "hôm nay DJVN đến cuối ca được bao nhiêu",
                       dict(dbp, args={"factory": "DJVN"}), "pt5", phieu=True)
        PlannerSX.fac = "TMS"
        kq = CAP["analysis"][0] if CAP["analysis"] else None
        check("D6 DJVN -> tu choi du bao co ly do, 0 lich (%s %r %r %r)" % (code, CAP["analysis"], len(Planner.requests), str(b)[:300]),
              kq and "TMS" in (kq.get("khong_tinh_duoc") or "") and Lich.goi == [])
        # B53b2rv(2): ngu canh mat entity
        nc_none = {"factory_code": "TMS", "last_time_from": NGAY, "last_time_to": NGAY}
        dem_top[0] = 0
        ask2(client, "symptom nào nhiều nhất", {"kind": "about_result"}, "pt6", saved=nc_none, bang=LOI, cat=False)
        check("D7 entity None + bang loi -> KHONG di nhanh top san luong (%d)" % dem_top[0], dem_top[0] == 0)
        # R5B-V3 (CAN-S2 1, GS E156): D8 cu ghim loi goi nhan_dien(cau tho) — loi goi do da bo o R5B-V2.
        # Hop dong moi: nhanh top bang cu doc KHUNG cua phieu (hoac khung_luot() khi ENABLED),
        # khong doc cau tho: co khung hop le thi vao nhanh, khong khung thi khong vao.
        khung_top = {"loai_cau": "about_result", "chi_so": ["actual_production_qty"],
                     "sap_xep": {"chieu": "giam", "nguyen_van": "nhiều nhất"}}
        dem_top[0] = 0
        ask2(client, "line nào nhiều nhất", {"kind": "about_result", "khung": khung_top}, "pt7", saved=nc_none, bang=SX, cat=False)
        check("D8a phieu about_result CO khung (giam, actual_production_qty) + bang co cot san luong -> nhanh top san luong (%d)" % dem_top[0], dem_top[0] >= 1)
        dem_top[0] = 0
        ask2(client, "line nào nhiều nhất", {"kind": "about_result"}, "pt7b", saved=nc_none, bang=SX, cat=False)
        check("D8b phieu about_result KHONG khung -> KHONG di nhanh top (hop dong moi) (%d)" % dem_top[0], dem_top[0] == 0)

        # Khong co phep tinh -> KHONG truyen phep_tinh= (ban thay the chu ky cu van chay; loi tester B58 v2)
        async def about_cu(question, rows, locale="vi", source=None):
            return "tra loi chu ky cu"
        synthesis.answer_about_result = about_cu
        code, b = ask2(client, "bảng vừa rồi nói lên điều gì?", {"kind": "about_result"}, "pt8", saved=nc, bang=SX,
                       cat=False)
        check("D9 khong phep tinh -> chu ky cu answer_about_result van dung (%s %r)" % (code, b.get("chat_text")),
              code == 200 and bo_khung(b.get("chat_text")) == "tra loi chu ky cu")
    finally:
        chi_ra_top.tra_loi = goc_tl
        NS["RC"].set = goc_set
        appmod._gio_hien_tai = _REAL_GIO
        restore()


# ============================================================== E. gac
def phan_e():
    src = inspect.getsource(appmod._phep_tinh_cho_bang)
    # Chi xet ma that: bo chuoi (docstring, cau tra loi) + chu thich
    chia = [t.string for t in tokenize.generate_tokens(io.StringIO(src).readline)
            if t.type == tokenize.OP and t.string in ("/", "//", "/=", "//=")]
    check("E1 _phep_tinh_cho_bang khong co phep chia (chi so qua chi_so / phep_tinh) (%r)" % chia, not chia)
    lich = {"da_qua": 240, "tong": 660, "ca_hien_tai": "SHIFT 1", "ghi_chu": []}
    for rows in (SX, SX[:1], [{"totalActualQty": 0}], [{"actualQty": "1.234"}]):
        for lang in ("vi", "en"):
            kq = P.tinh({"loai": "du_bao_cuoi_ca"}, rows, nha_may="TMS", ky_dang_chay=True, lich=lich, lang=lang)
            if kq["ket_qua"]:
                tu = "dự báo" if lang == "vi" else "forecast"
                check("E2 %s du bao %r co chu '%s' o nhan + cach tinh" % (lang, rows[:1], tu),
                      tu in kq["ket_qua"][-1]["nhan"] and tu in kq["cong_thuc"])
    for cau in (" " * 20000, "cuối " * 4000, "tổng " * 4000, "a" * 20000, "đ" * 20000):
        t0 = time.process_time()
        P.doan_loai(cau)
        check("E3 doan_loai %r x %d < 0,5 s" % (cau[:6], len(cau)), time.process_time() - t0 < 0.5)


# ============================================================== F. dot bien
def _chay_sai(ham):
    global fails, total
    f0, t0 = fails, total
    import io as _io
    goc = sys.stdout
    sys.stdout = _io.StringIO()
    try:
        ham()
    except Exception:  # noqa: BLE001
        fails += 1
    finally:
        out = sys.stdout.getvalue()
        sys.stdout = goc
    n = fails - f0
    fails, total = f0, t0
    return n, out


def phan_f():
    goc = ts._phep_tinh.kiem_spec
    ts._phep_tinh.kiem_spec = lambda s, c=None: (dict(s), "")
    try:
        n, out = _chay_sai(phan_a)
    finally:
        ts._phep_tinh.kiem_spec = goc
    check("F1 dot bien bo chon khong kiem spec -> phan A HONG (%d)" % n, n > 0 and "A3" in out)
    goc2 = L.ngay_sx_cua
    L.ngay_sx_cua = lambda now: now.astimezone(L.VN).date() if hasattr(now, "astimezone") else None
    try:
        n, out = _chay_sai(phan_c)
    finally:
        L.ngay_sx_cua = goc2
    check("F2 dot bien ngay SX = ngay lich -> C17 HONG (%d)" % n, "C17" in out)
    check("F3 sau khoi phuc A + C sach", _chay_sai(phan_a)[0] == 0 and _chay_sai(phan_c)[0] == 0)


# ============================================================== G. OeeService.lich_hom_nay (MES gia)
def phan_g():
    from app.adapters.errors import MesAuthError

    sv = oee_service.OeeService()
    goi = []

    def fetch(kieu):
        async def _f(factory, path, params, token=None):
            goi.append((factory, path, dict(params), token))
            if kieu == "quyen":
                raise MesAuthError(path, "UNAUTHORIZED")
            if kieu == "loi":
                raise RuntimeError("MES 599")
            return [NS2["tom_tat"](*ca12())]
        return _f

    chay = asyncio.new_event_loop().run_until_complete
    sv._fetch_all = fetch("ok")
    d = chay(_REAL_LICH(sv, "TMS", D, token="tokNguoiHoi"))
    check("G1 lich_hom_nay TMS -> doan process cuoi (%d doan)" % len((d or {}).get("doan") or []),
          isinstance(d, dict) and len(d["doan"]) == 3)
    f, path, params, tok = goi[0]
    check("G2 mot luot /work-calendar/search, from = to = ngay SX, ma MES FAC01, token nguoi hoi (%r)" % (params,),
          len(goi) == 1 and path == "/work-calendar/search" and params.get("from") == params.get("to") == NGAY
          and params.get("factoryCode") == "FAC01" and tok == "tokNguoiHoi")
    for kieu in ("quyen", "loi"):
        sv._fetch_all = fetch(kieu)
        check("G3 %s -> None (khong du bao, khong nem loi)" % kieu, chay(_REAL_LICH(sv, "TMS", D)) is None)
    goi.clear()
    sv._fetch_all = fetch("ok")
    for ngay in (None, "", "10/09/2026", "2026-13-01", vn(10, 0), 5):
        check("G4 ngay SX rac %r -> None, 0 luot MES" % (ngay,), chay(_REAL_LICH(sv, "TMS", ngay)) is None)
    check("G4b ngay rac khong goi MES", goi == [])
    check("G5 nha may rong -> None", chay(_REAL_LICH(sv, "", D)) is None)


# ============================================================== H. vong sua sau tester
def phan_h():
    import re as _re
    import unicodedata
    from app.ai import synthesis as S

    # (1a) "cả" khong phai "ca": bo dau lam "hết cả tháng" trung "het ca"
    for cau, mong in [("hết cả tháng được bao nhiêu", None), ("cuối cả tuần tổng bao nhiêu", "tong"),
                      ("Hết Cả Tháng", None), ("hết cả", None), ("cuối cả năm", None),
                      ("het ca thang nay tong", "tong"), ("cuoi ca tuan", None),
                      ("đến cuối ca được bao nhiêu?", "du_bao_cuoi_ca"), ("hết ca được bao nhiêu", "du_bao_cuoi_ca"),
                      ("Hết Ca", "du_bao_cuoi_ca"), ("cuối ca.", "du_bao_cuoi_ca"),
                      (unicodedata.normalize("NFD", "hết cả tháng"), None),
                      (unicodedata.normalize("NFD", "đến cuối ca"), "du_bao_cuoi_ca"),
                      ("đến cuối\xa0ca", "du_bao_cuoi_ca"), ("hết​ cả tháng", None),
                      ("het ca duoc bao nhieu", "du_bao_cuoi_ca"), ("by end of shift", "du_bao_cuoi_ca")]:
        check("H1 doan_loai(%r) = %r (%r)" % (cau, mong, P.doan_loai(cau)), P.doan_loai(cau) == mong)
    # (1b) phu dinh trong cung menh de -> khong tinh; ngoai menh de / cau hoi -> van tinh
    for cau, mong in [("đừng dự báo, chỉ cho tôi sản lượng", None), ("không cần dự báo cuối ca", None),
                      ("khỏi dự báo", None), ("no forecast please", None), ("don't forecast, just the total", "tong"),
                      ("dung du bao", None), ("chưa cần dự báo đâu", None), ("đừng tính tổng, chỉ trung bình", "trung_binh"),
                      ("sao không dự báo cuối ca?", "du_bao_cuoi_ca"), ("đúng rồi, dự báo cuối ca", "du_bao_cuoi_ca"),
                      ("sử dụng dự báo cuối ca", "du_bao_cuoi_ca"), ("khối lượng dự báo cuối ca", "du_bao_cuoi_ca"),
                      ("đừng lo, dự báo cuối ca giúp", "du_bao_cuoi_ca")]:
        check("H2 doan_loai(%r) = %r (%r)" % (cau, mong, P.doan_loai(cau)), P.doan_loai(cau) == mong)
    check("H2 bi_phu_dinh rac khong nem", P.bi_phu_dinh(None, None) is False and P.bi_phu_dinh(123, "x") is False)
    # (1c) duong app: spec cua bo chon cung bo khi nguoi dung phu dinh; tu khoa "đừng dự báo" khong chen, 0 luot lich
    db = {"kind": "about_result", "phep_tinh": {"loai": "du_bao_cuoi_ca"}}
    for cau in ("đừng dự báo, chỉ cho tôi sản lượng", "không cần dự báo cuối ca, cho tôi số hiện tại",
                "don't forecast, just the numbers"):
        for plan in (db, {"kind": "about_result"}):
            kq = _pt(plan, cau, SX)
            check("H3 %r spec=%s -> None, 0 lich (%r)" % (cau, "phep_tinh" in plan, Lich.goi),
                  kq is None and Lich.goi == [])
        kq = _pt({"kind": "data", "phep_tinh": {"loai": "du_bao_cuoi_ca"}}, cau, SX, chi_du_bao=True)
        check("H3 data chi_du_bao %r -> None" % (cau,), kq is None and Lich.goi == [])
    kq = _pt({"kind": "about_result"}, "hết cả ngày hôm nay được bao nhiêu", SX)
    check("H3 'hết cả ngày' -> khong du bao, 0 lich", (kq or {}).get("loai") != "du_bao_cuoi_ca" and Lich.goi == [])
    kq = _pt(db, "đến cuối ca được bao nhiêu", SX)
    check("H3 duong (+) van du bao", (kq or {}).get("loai") == "du_bao_cuoi_ca")
    # ReDoS: chuoi dai phu dinh / ranh menh de
    t0 = time.process_time()
    for s in ("đừng " * 20000, "không cần " * 10000, "cuối ca " * 10000, "a," * 20000, "do not " * 10000):
        P.doan_loai(s)
        P.bi_phu_dinh(s, "du_bao_cuoi_ca")
    check("H4 phu dinh ReDoS < 0,5 s", time.process_time() - t0 < 0.5)

    # (2) cot khong nhan -> khong lot ten ky thuat; cot co nhan van ra nhan; ma line viet hoa giu nguyen
    rows = [{"line_code": "FC_01", "wip_qty": 10, "abc_def_ghi": 3, "fooBar": 1, "defect_count": 2},
            {"line_code": "FC_02", "wip_qty": 5, "abc_def_ghi": 4, "fooBar": 2, "defect_count": 5}]
    ky_thuat = _re.compile(r"(?<![A-Za-z0-9])[a-z][a-z0-9]*_[a-z0-9_]+|\bfooBar\b")
    for spec in ({"loai": "tong", "cot": "wip_qty"}, {"loai": "chenh_lech", "cot": "abc_def_ghi"},
                 {"loai": "tong", "cot": "abc_def_ghi"}, {"loai": "chenh_lech", "cot": "fooBar"},
                 {"loai": "trung_binh", "cot": "wip_qty"}):
        for is_vi in (True, False):
            k = S.khoi_phep_tinh(P.tinh(spec, rows, lang="vi" if is_vi else "en"), is_vi)
            check("H5 %s/%s vi=%s khoi khong co ten ky thuat: %r" % (spec["loai"], spec["cot"], is_vi, k[:160]),
                  k and not ky_thuat.search(k) and "cột cột" not in k and "column column" not in k)
    k = S.khoi_phep_tinh(P.tinh({"loai": "chenh_lech", "cot": "defect_count"}, rows), True)
    check("H5 cot co nhan -> nhan hien thi", "Số lỗi" in k and "defect_count" not in k and "cột này" not in k)
    check("H5 ma viet hoa giu", S._doi_nhan_van_ban("FC_01 − FC_02 (wip_qty)", True, bo_khong_nhan=True)
          == "FC_01 − FC_02 (cột này)")
    check("H5 mac dinh (chu giai) khong doi", S._doi_nhan_van_ban("wip_qty", True) == "wip_qty")
    t0 = time.process_time()
    for s in ("a" * 20000, "a_" * 10000, "aB" * 10000, "cột " * 5000, "a" * 20000 + "B", "column " * 5000):
        S._doi_nhan_van_ban(s, True, bo_khong_nhan=True)
    check("H6 _KHONG_NHAN_RE ReDoS < 0,5 s", time.process_time() - t0 < 0.5)


phan_a()
phan_b()
phan_g()
phan_h()
phan_c()
phan_d()
phan_e()
phan_f()
oee_service.OeeService.lich_hom_nay = _REAL_LICH
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
