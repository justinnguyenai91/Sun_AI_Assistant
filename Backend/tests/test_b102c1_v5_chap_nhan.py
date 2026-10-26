# -*- coding: utf-8 -*-
"""B102c1 vong 5 "khop danh muc truoc" — BO CHAP NHAN VIET TRUOC CODE (ATDD, tester Sonnet, 26/10).

Chay: cd Backend && ../.venv/bin/python tests/test_b102c1_v5_chap_nhan.py     (0 mang / MES / DB / Groq / Docker)

Do HANH VI qua ham cong khai, khong chep regex hay bang cua san pham:
  - planner.ten_goi_map.tim_ten_goi(text, factory, chon)  — khop ten trong danh muc
  - planner.scope_filters.extract_scope_filters / extract_multi_codes
  - planner.nhieu_line.tim_cac_line(text, factory, chi_muc)
  - planner.tool_selector.hoi_sau_plan (model)
Danh muc DUNG TRONG TEST la danh muc nho tu dung (YAML tam, tro ten_goi_map._PATH vao do, dat lai _data) — khong
phu thuoc ten_goi.yaml that. Ky vong viet tay.

Cach bieu dien "hoi lai" (chi dung dang DA CO trong ten_goi_map / nhieu_line):
  mo_ho     : tim_ten_goi(...)["mo_ho"] = [lua chon] (>=2 ma cho mot ten)           -> hoi nguoi dung chon
  sai_loai  : tim_ten_goi(...)["sai_loai"] = {"khoa", "lua_chon", ...}              -> noi sai loai ("model <ten line>")
  hoi_lai   : nhieu_line.tim_cac_line(...)["hoi_lai"] = [{"ly_do": "khong_thay"|"mo_ho"|...}] (cho MA GO)
  CHO-API   : "line <ten KHONG co trong danh muc>" chua co khoa nao bieu dien duoc "hay hoi lai" (xem cuoi file).
              Ca CHO-API khong tinh vao DAT/SAI; chi in de Muse/dieu phoi quyet API.
Ca tinh vao DAT/SAI deu co ten dang  NHOM_mo_ta  de doc ra loi ngay.
"""
import io
import json
import os
import shutil
import sys
import tempfile
import unicodedata

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.setdefault("MES_FACTORY_BASE_URLS",
                      '{"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",'
                      ' "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}')

from app.planner import scope_filters as sf  # noqa: E402
from app.planner import ten_goi_map as tm  # noqa: E402
from app.planner import thuc_the as tt  # noqa: E402
from app.planner.nhieu_line import tim_cac_line  # noqa: E402
from app.planner.tool_selector import hoi_sau_plan  # noqa: E402

sf._FACTORY_CACHE = None
FAC = "TMS"          # nha may cua danh muc tu dung (tim_ten_goi doi sang FAC01)

# ---- Danh muc tu dung (ten_goi, ma, loai). Ky vong ben duoi viet tay theo bang nay. ----------------------------
DANH_MUC = [
    ("Lắp ráp 1", "LR01", "line"),            # ten co dau + so
    ("Lắp ráp 12", "LR12", "line"),           # ten dai hon, ten kia la TIEN TO cua no
    ("ROTOR ASS'Y - A", "RA01", "line"),      # ten co khoang trang, nhay don, gach
    ("rotor a", "RA01", "line"),              # bi danh ngan cua cung ma
    ("Stator", "ST01", "line"),               # tien to
    ("Stator Plus", "SP01", "line"),          # ten dai chua tien to
    ("Case A", "CA01", "line"),               # ma line dang CA01 cung ton tai nhu ten
    ("Motor", "MO01", "line"),                # tu thong dung
    ("Assembly", "AS99", "line"),             # tu thong dung (khong nam trong bang tu-can-tu-truoc cua san pham)
    ("Hybrid", "HY01", "line"),               # hai ma cung mot ten -> mo ho
    ("Hybrid", "HY02", "line"),
    ("Front Flange", "FF100", "model"),       # ten model
]


def _scalar(v):
    return json.dumps(v, ensure_ascii=False)


def dung_danh_muc(thu_muc):
    p = os.path.join(thu_muc, "ten_goi.yaml")
    dong = ["ten_goi:"]
    for i, (ten, ma, loai) in enumerate(DANH_MUC, 1):
        dong += ["- dong: %d" % i, "  nha_may: FAC01", "  loai: %s" % _scalar(loai), "  ten_goi: %s" % _scalar(ten),
                 "  ma: %s" % _scalar(ma), "  ten_danh_muc: %s" % _scalar(ten)]
    with open(p, "w", encoding="utf-8") as f:
        f.write("\n".join(dong) + "\n")
    return p


LOI = []
DEM = [0]
CHO_API = []


def kiem(ten, that, kv):
    DEM[0] += 1
    if that != kv:
        LOI.append("%s: duoc %r, ky vong %r" % (ten, that, kv))


def cho_api(ten, ghi_chu):
    CHO_API.append("%s — %s" % (ten, ghi_chu))


def tim(q, chon=None):
    try:
        return tm.tim_ten_goi(q, FAC, chon=chon)
    except Exception as e:  # loi la SAI, khong de test chet
        return {"loi": repr(e)}


def loc(q, chon=None):
    return tim(q, chon).get("filters")


def ma_mo_ho(r):
    return sorted(o["ma"] for o in r.get("mo_ho") or [])


def bo(q):
    return {k: sorted(v) for k, v in (tim(q).get("bo") or {}).items()}


TRO = {"ui": "의", "neun": "는", "eseo": "에서", "eul": "을", "ro": "로"}


def main():
    # === A. Ten co dau (kho: lop ky tu Latin cua regex cat/mat ten) ===========================================
    kiem("A1_co_dau", loc("sản lượng line Lắp ráp 1 tháng 8"), {"lineCode": "LR01"})
    kiem("A2_khong_dau", loc("san luong line lap rap 1 thang 8"), {"lineCode": "LR01"})
    kiem("A3_viet_hoa", loc("SAN LUONG LINE LẮP RÁP 1"), {"lineCode": "LR01"})
    kiem("A4_NFD_to_hop", loc(unicodedata.normalize("NFD", "sản lượng line Lắp ráp 1")), {"lineCode": "LR01"})
    kiem("A5_ten_cuoi_cau", loc("sản lượng của line Lắp ráp 1"), {"lineCode": "LR01"})
    kiem("A6_dau_hoi_dau_cau", loc("line Lắp ráp 1, sản lượng bao nhiêu?"), {"lineCode": "LR01"})
    kiem("A7_dau_hai_cham", loc("line: Lắp ráp 1 sản lượng"), {"lineCode": "LR01"})
    kiem("A8_day_chuyen", loc("dây chuyền Lắp ráp 1 sản lượng"), {"lineCode": "LR01"})
    kiem("A9_tu_line_han", loc("라인 Lắp ráp 1 생산량"), {"lineCode": "LR01"})

    # === B. Ten co khoang trang / nhay don / gach ==============================================================
    kiem("B1_ROTOR_ASSY_A", loc("sản lượng line ROTOR ASS'Y - A hôm qua"), {"lineCode": "RA01"})
    kiem("B2_ROTOR_ASSY_nhay_cong", loc("sản lượng line ROTOR ASS’Y - A hôm qua"), {"lineCode": "RA01"})
    kiem("B3_rotor_a_thuong", loc("sản lượng line rotor a hôm qua"), {"lineCode": "RA01"})
    kiem("B4_rotor_a_hai_khoang_trang", loc("sản lượng line rotor   a hôm qua"), {"lineCode": "RA01"})
    kiem("B5_rotor_a_hoa", loc("sản lượng line ROTOR A hôm qua"), {"lineCode": "RA01"})
    kiem("B6_rotor_a_cham_cuoi", loc("sản lượng hôm qua của line rotor a."), {"lineCode": "RA01"})

    # === C. Tro tu Han dinh sau ten (kho: bien \w coi chu Han la chu) ==========================================
    for ten_tro, tro in sorted(TRO.items()):
        kiem("C1_Lap_rap_1_%s" % ten_tro, loc("line Lắp ráp 1%s 생산량" % tro), {"lineCode": "LR01"})
        kiem("C2_rotor_a_%s" % ten_tro, loc("line rotor a%s 생산량" % tro), {"lineCode": "RA01"})
        kiem("C3_ROTOR_ASSY_A_%s" % ten_tro, loc("line ROTOR ASS'Y - A%s 생산량" % tro), {"lineCode": "RA01"})
        kiem("C4_Stator_%s" % ten_tro, loc("line Stator%s 생산량" % tro), {"lineCode": "ST01"})
        kiem("C5_Stator_Plus_%s" % ten_tro, loc("line Stator Plus%s 생산량" % tro), {"lineCode": "SP01"})
    kiem("C6_cach_khoang_trang_va_tro_tu", loc("line rotor a 의 생산량"), {"lineCode": "RA01"})
    # Tro tu Han khong duoc LAM MAT ten dang dung truoc no khi o giua cau
    kiem("C7_giua_cau", loc("어제 line Lắp ráp 1의 생산량 알려줘"), {"lineCode": "LR01"})
    # scope_filters (duong bo loc ma go) cung phai dung voi ma dinh tro tu
    kiem("C8_ma_CA01_dinh_ui", sf.extract_scope_filters("line CA01의 sản lượng"), {"lineCode": "CA01"})
    kiem("C9_ma_CA01_dinh_eseo", sf.extract_scope_filters("line CA01에서 생산량"), {"lineCode": "CA01"})

    # === D. Hai (hay ba) line trong mot cau =====================================================================
    kiem("D1_hai_ten_va", bo("so sánh line Lắp ráp 1 và line rotor a"), {"lineCode": ["LR01", "RA01"]})
    kiem("D2_hai_ten_va_khong_loc_bua", loc("so sánh line Lắp ráp 1 và line rotor a"), {})
    kiem("D3_hai_ten_tro_tu_Han", bo("line Lắp ráp 1과 line rotor a의 생산량"), {"lineCode": ["LR01", "RA01"]})
    kiem("D4_ba_ten", bo("line Stator, line Lắp ráp 1 và line rotor a sản lượng"),
         {"lineCode": ["LR01", "RA01", "ST01"]})
    kiem("D5_ten_la_tien_to_cua_ten_kia", bo("line Stator và line Stator Plus"), {"lineCode": ["SP01", "ST01"]})
    kiem("D6_hai_ma_dinh_tro_tu", sf.extract_multi_codes("line CA01와 line RA01의 생산량"),
         {"lineCode": ["CA01", "RA01"]})
    # nhieu_line (ma go) — danh sach line + hoi lai
    cm = tt.tao_chi_muc_ma([("line", x) for x in ("CA01", "RA01", "BA01")])
    r = tim_cac_line("line CA01와 line RA01의 생산량", "TMS", cm)
    kiem("D7_nhieu_line_ma_tro_tu_lines", sorted(r.get("lines") or []), ["CA01", "RA01"])
    kiem("D8_nhieu_line_ma_tro_tu_khong_hoi", r.get("hoi_lai"), [])
    r = tim_cac_line("so sánh line CA01 và line ZZ99", "TMS", cm)
    kiem("D9_nhieu_line_ma_la_hoi_lai", sorted(h.get("ly_do") for h in r.get("hoi_lai") or []), ["khong_thay"])
    r = tim_cac_line("so sánh line CA01 và line ZZ99의 생산량", "TMS", cm)
    kiem("D10_nhieu_line_ma_la_dinh_tro_tu_van_hoi_lai",
         sorted(h.get("ly_do") for h in r.get("hoi_lai") or []), ["khong_thay"])
    cho_api("D11_nhieu_line_theo_TEN",
            "tim_cac_line chi nhan MA GO (qua chi_muc); 'line Lắp ráp 1 và line rotor a' tra lines=[]. De xuat: "
            "tim_cac_line goi them tim_ten_goi (cung danh muc), tra lines=[ma...] cho moi ten khop + hoi_lai "
            "ly_do='khong_thay' cho ten khong co trong danh muc.")

    # === E. Ten KHONG co trong danh muc sau chu line -> khong doan, khong loc bua =============================
    for q in ("sản lượng line Zzzquux hôm qua", "line Lắp ráp 3 sản lượng", "line Lắp ráp 123 sản lượng",
              "line Zzzquux의 생산량", "line Lắp rap 1x sản lượng"):
        kiem("E1_khong_loc_bua[%s]" % q, loc(q), {})
        kiem("E2_khong_mo_ho[%s]" % q, tim(q).get("mo_ho"), [])
        kiem("E3_scope_khong_ra_lineCode[%s]" % q, "lineCode" in sf.extract_scope_filters(q), False)
    kiem("E4_mot_ten_co_mot_ten_la_khong_loc_mot_nua",
         loc("so sánh line Lắp ráp 1 và line Zzzquux"), {})
    cho_api("E5_tin_hieu_hoi_lai_cho_ten_la",
            "Chua co khoa nao noi 'sau chu line co ten nhung danh muc khong co'. extract_scope_filters van tra "
            "lineName (doan) cho 'line Zzzquux'. De xuat: tim_ten_goi them khoa 'khong_thay': "
            "[{'ten': 'Zzzquux', 'goi_y': [ma/ten gan nhat toi da 3]}] (chi khi danh muc nap duoc va co chu line/"
            "day chuyen/라인 dung truoc); extract_scope_filters het tra lineName doan. Test se doi E1..E4 them "
            "kiem khoa nay co mat.")

    # === F. Tien to: cum dai thang ==============================================================================
    kiem("F1_Stator_Plus_khong_bi_cat_thanh_Stator", loc("line Stator Plus sản lượng"), {"lineCode": "SP01"})
    kiem("F2_Stator_don", loc("line Stator sản lượng"), {"lineCode": "ST01"})
    kiem("F3_Lap_rap_12_khong_bi_cat_thanh_1", loc("line Lắp ráp 12 sản lượng"), {"lineCode": "LR12"})
    kiem("F4_Lap_rap_1_khong_an_so", loc("line Lắp ráp 1 sản lượng"), {"lineCode": "LR01"})
    kiem("F5_Stator_Plus_tro_tu", loc("line Stator Plus의 생산량"), {"lineCode": "SP01"})
    kiem("F6_Stator_dau_cham", loc("line Stator. Sản lượng"), {"lineCode": "ST01"})

    # === G. Ma line dang CA01 van dung ==========================================================================
    kiem("G1_CA01", sf.extract_scope_filters("sản lượng line CA01 hôm qua"), {"lineCode": "CA01"})
    kiem("G2_ca01_thuong", sf.extract_scope_filters("line ca01 sản lượng"), {"lineCode": "CA01"})
    kiem("G3_cuoi_chuoi", sf.extract_scope_filters("sản lượng line CA01"), {"lineCode": "CA01"})
    kiem("G4_ma_dai_hon_khong_cat", sf.extract_scope_filters("line CA0123 sản lượng"), {"lineCode": "CA0123"})
    kiem("G5_ma_co_duoi_X_khong_cat", sf.extract_scope_filters("line CA01X sản lượng"), {})
    kiem("G6_ma_co_gach_duoi_khong_cat", sf.extract_scope_filters("line CA01_2 sản lượng"), {})
    kiem("G7_ma_co_gach_ngang_khong_cat", sf.extract_scope_filters("line CA01-2 sản lượng"), {})
    kiem("G8_ma_dau_phay", sf.extract_scope_filters("line CA01, sản lượng"), {"lineCode": "CA01"})
    kiem("G9_day_chuyen_ma", sf.extract_scope_filters("dây chuyền CA01 sản lượng"), {"lineCode": "CA01"})

    # === H. Tu thong dung khong co "line" truoc thi KHONG khop ================================================
    kiem("H1_bao_cao_motor", loc("báo cáo motor tháng này"), {})
    kiem("H2_bao_cao_assembly", loc("báo cáo assembly tháng này"), {})
    kiem("H3_motor_dinh_tro_tu", loc("motor의 báo cáo"), {})
    kiem("H4_assembly_trong_cau_dai", loc("tổng hợp assembly của nhà máy"), {})
    kiem("H5_co_line_thi_khop_Assembly", loc("sản lượng line Assembly"), {"lineCode": "AS99"})
    kiem("H6_co_line_thi_khop_Motor", loc("sản lượng line Motor"), {"lineCode": "MO01"})
    kiem("H7_online_khong_la_line", sf.extract_scope_filters("online Motor sản lượng"), {})
    kiem("H8_scope_khong_ra_ten_tu_bao_cao_motor", sf.extract_scope_filters("báo cáo motor tháng này"), {})
    kiem("H9_line_theo_khong_phai_ten", "lineCode" in sf.extract_scope_filters("sản lượng line theo tháng"), False)

    # === I. Mo ho / sai loai (dang hoi lai DA CO) ================================================================
    r = tim("sản lượng line Hybrid hôm qua")
    kiem("I1_mo_ho_hai_ma", ma_mo_ho(r), ["HY01", "HY02"])
    kiem("I2_mo_ho_chua_loc", r.get("filters"), {})
    r = tim("sản lượng line Hybrid는 hôm qua")
    kiem("I3_mo_ho_tro_tu_Han", ma_mo_ho(r), ["HY01", "HY02"])
    kiem("I4_chon_HY02_het_mo_ho", loc("sản lượng line Hybrid", chon=["HY02"]), {"lineCode": "HY02"})
    r = tim("sản lượng model rotor a")
    kiem("I5_sai_loai_khoa", (r.get("sai_loai") or {}).get("khoa"), "modelCode")
    kiem("I6_sai_loai_ung_vien", sorted(o["ma"] for o in (r.get("sai_loai") or {}).get("lua_chon") or []), ["RA01"])
    kiem("I7_sai_loai_khong_loc", r.get("filters"), {})
    r = tim("sản lượng model rotor a의 생산량")
    kiem("I8_sai_loai_tro_tu_Han", (r.get("sai_loai") or {}).get("khoa"), "modelCode")

    # === J. Ma model ============================================================================================
    # (tren sun/job chua co test_rv*_b102c1* de giu -> ca model viet moi: token dinh tro tu Han, dau phan cach)
    def model_cua(q):
        p = hoi_sau_plan(q, {})
        return ((p or {}).get("args") or {}).get("model")
    kiem("J1_model_AB12", model_cua("tai sao model AB12 loi nhieu"), "AB12")
    for ten_tro, tro in sorted(TRO.items()):
        kiem("J2_model_AB12_%s" % ten_tro, model_cua("tai sao model AB12%s loi nhieu" % tro), "AB12")
    kiem("J3_model_AB12_phay", model_cua("tai sao model AB12, loi nhieu"), "AB12")
    kiem("J4_model_AB12_cham", model_cua("tai sao model AB12. loi nhieu"), "AB12")
    kiem("J5_model_AB12_cuoi_cau", model_cua("tai sao loi nhieu o model AB12"), "AB12")
    kiem("J6_model_gach_duoi_la_ma_dai_hon_khong_cat", model_cua("tai sao model AB12_2 loi nhieu"), "AB12_2")
    kiem("J7_model_gach_ngang_la_ma_dai_hon_khong_cat", model_cua("tai sao model AB12-2 loi nhieu"), "AB12-2")
    kiem("J8_model_ten_trong_danh_muc", loc("sản lượng model front flange"), {"modelCode": "FF100"})
    kiem("J9_model_ten_tro_tu_Han", loc("model front flange의 생산량"), {"modelCode": "FF100"})
    kiem("J10_model_ten_khong_dau_hoa", loc("SAN LUONG MODEL FRONT FLANGE"), {"modelCode": "FF100"})
    cho_api("J11_model_theo_danh_muc_that",
            "Chi thi cau 4: neu kho/MES co danh muc model day du thi model cung phai khop danh muc. Hien model ma "
            "chi co token regex (tool_selector._HOI_SAU_MODEL_RE) + 16 ten trong ten_goi.yaml. Chua co ham cong "
            "khai 'ma model co trong danh muc nha may X khong' de viet ca 'model ZZ99 khong co trong danh muc -> "
            "hoi lai'. De xuat: ten_goi_map.co_ma(khoa, ma, factory) -> bool (da co _ma_cua_khoa noi bo).")


if __name__ == "__main__":
    thu_muc = tempfile.mkdtemp(prefix="b102c1v5_")
    cu_path, cu_data = tm._PATH, tm._data
    try:
        tm._PATH = dung_danh_muc(thu_muc)
        tm._data = None
        main()
    finally:
        tm._PATH, tm._data = cu_path, cu_data
        shutil.rmtree(thu_muc, ignore_errors=True)
    dat = DEM[0] - len(LOI)
    for loi in LOI:
        print("SAI ", loi)
    for c in CHO_API:
        print("CHO-API", c)
    print("B102C1-V5 DAT %d SAI %d (CHO-API %d, tong %d ca)" % (dat, len(LOI), len(CHO_API), DEM[0]))
    sys.exit(1 if LOI else 0)
