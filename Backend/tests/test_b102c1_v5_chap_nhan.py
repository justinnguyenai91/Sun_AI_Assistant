# -*- coding: utf-8 -*-
"""B102c1 vong 5 "khop danh muc truoc" — BO CHAP NHAN VIET TRUOC CODE (ATDD, tester Sonnet, 26/10; ban 2 sau khi S2 chot API).

Chay: cd Backend && ../.venv/bin/python tests/test_b102c1_v5_chap_nhan.py     (0 mang / MES / DB / Groq / Docker)
Dat B102C1_SEED=<so> de lap lai danh muc 2.

Do HANH VI qua ham cong khai, khong chep regex hay bang cua san pham:
  planner.ten_goi_map.tim_ten_goi / co_ma, planner.scope_filters.extract_scope_filters / extract_multi_codes,
  planner.nhieu_line.tim_cac_line, planner.tool_selector.hoi_sau_plan.
Danh muc la YAML tam test tu dung (tro ten_goi_map._PATH vao do, dat lai _data). Nhom ca TEN chay HAI LAN:
  [c1] danh muc viet tay (Lắp ráp 1, rotor a, Stator ...)
  [c2] danh muc SINH LUC CHAY (chuoi ngau nhien, cung cau truc: co dau, khoang trang/nhay/gach, tien to, mo ho, thong dung)
  -> chan cach lach "nhet ten test vao code": ca nao chi xanh o c1 se SAI o c2.
Nhom ca MA (CA01, model AB12, ...) la ky tu ASCII co dinh, chay mot lan.

API hoi lai (S2 chot 26/10):
  mo_ho / sai_loai : nhu ten_goi_map hien co.
  khong_thay       : tim_ten_goi(...)["khong_thay"] = [{"ten": str, "goi_y": [<=3 ten]}] khi sau line/model la ten
                     KHONG co trong danh muc; luc do extract_scope_filters KHONG tra lineName doan.
  tim_cac_line     : lines=[ma...] cho ten trong danh muc; ten khong co -> hoi_lai ly_do="khong_thay".
  co_ma(khoa, ma, factory) -> bool
"""
import io
import json
import os
import random
import shutil
import sys
import tempfile
import time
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

TRO = {"ui": "의", "neun": "는", "eseo": "에서", "eul": "을", "ro": "로"}

# ---- Danh muc 1 (viet tay) ---------------------------------------------------------------------------------------
N1 = {
    "dau1": "Lắp ráp 1", "dau12": "Lắp ráp 12", "kt": "ROTOR ASS'Y - A", "kt_alias": "rotor a",
    "tp": "Stator", "tpp": "Stator Plus", "cw1": "Motor", "cw2": "Assembly", "hy": "Hybrid", "model": "Front Flange",
    "unk": "Zzzquux", "unk3": "Lắp ráp 3", "unk123": "Lắp ráp 123", "unk1x": "Lắp rap 1x",
    "c_dau1": "LR01", "c_dau12": "LR12", "c_kt": "RA01", "c_tp": "ST01", "c_tpp": "SP01", "c_cw1": "MO01",
    "c_cw2": "AS99", "c_hy1": "HY01", "c_hy2": "HY02", "c_model": "FF100",
}


def sinh_danh_muc(rng):
    """Danh muc 2: cung cau truc, ten/ma sinh luc chay. Khong trung ten, khong trung ma, khong ra ma nha may."""
    on = list("bcdghklmnprstvx")
    vo = ["ắ", "ề", "ố", "ử", "ợ", "ữ", "ạ", "ế", "ồ", "ú"]
    cu = ["m", "n", "ng", "t", "c", "p"]
    dung = set()

    def tu(dai=2):
        while True:
            w = "".join(rng.choice(on) + rng.choice(vo) + rng.choice(cu) for _ in range(dai))
            if w not in dung and len(w) >= 6 and sf._fold(w) not in dung:
                dung.add(w)
                dung.add(sf._fold(w))
                return w

    def ascii_tu():
        while True:
            w = "".join(rng.choice("bcdfghklmnprstvxz") + rng.choice("aeiou") for _ in range(3)) + rng.choice("kmnpt")
            if w not in dung:
                dung.add(w)
                return w

    codes = set()

    def ma():
        while True:
            c = rng.choice("BCDFGHKLMNPRSTVXZ") + rng.choice("BCDFGHKLMNPRSTVXZ") + "%02d" % rng.randint(1, 98)
            if c not in codes and not sf.is_factory_code(c):
                codes.add(c)
                return c

    w1, w2 = tu(2).capitalize(), tu(2)
    r1, ln = ascii_tu().upper(), rng.choice("QWKJ")
    x, y = ascii_tu().capitalize(), ascii_tu().capitalize()
    n = {
        "dau1": "%s %s 1" % (w1, w2), "dau12": "%s %s 12" % (w1, w2),
        "kt": "%s ASS'Y - %s" % (r1, ln), "kt_alias": "%s %s" % (r1.lower(), ln.lower()),
        "tp": x, "tpp": "%s %s" % (x, y), "cw1": ascii_tu().capitalize(), "cw2": ascii_tu().capitalize(),
        "hy": ascii_tu().capitalize(), "model": "%s %s" % (ascii_tu().capitalize(), ascii_tu().capitalize()),
        "unk": ascii_tu().capitalize(), "unk3": "%s %s 3" % (w1, w2), "unk123": "%s %s 123" % (w1, w2),
        "unk1x": "%s %s 1x" % (w1, sf._fold(w2)),
    }
    for k in ("c_dau1", "c_dau12", "c_kt", "c_tp", "c_tpp", "c_cw1", "c_cw2", "c_hy1", "c_hy2"):
        n[k] = ma()
    n["c_model"] = rng.choice("BCDFGHKLMNPRSTVXZ") + "%03d" % rng.randint(100, 998)
    return n


def danh_muc_cua(N):
    return [(N["dau1"], N["c_dau1"], "line"), (N["dau12"], N["c_dau12"], "line"),
            (N["kt"], N["c_kt"], "line"), (N["kt_alias"], N["c_kt"], "line"),
            (N["tp"], N["c_tp"], "line"), (N["tpp"], N["c_tpp"], "line"),
            (N["cw1"], N["c_cw1"], "line"), (N["cw2"], N["c_cw2"], "line"),
            (N["hy"], N["c_hy1"], "line"), (N["hy"], N["c_hy2"], "line"),
            (N["model"], N["c_model"], "model")]


def _scalar(v):
    return json.dumps(v, ensure_ascii=False)


def dung_yaml(thu_muc, dm):
    p = os.path.join(thu_muc, "ten_goi.yaml")
    dong = ["ten_goi:"]
    for i, (ten, ma, loai) in enumerate(dm, 1):
        dong += ["- dong: %d" % i, "  nha_may: FAC01", "  loai: %s" % _scalar(loai), "  ten_goi: %s" % _scalar(ten),
                 "  ma: %s" % _scalar(ma), "  ten_danh_muc: %s" % _scalar(ten)]
    with open(p, "w", encoding="utf-8") as f:
        f.write("\n".join(dong) + "\n")
    return p


LOI = []
DEM = [0]
TAG = [""]


def kiem(ten, that, kv):
    DEM[0] += 1
    if that != kv:
        LOI.append("%s%s: duoc %r, ky vong %r" % (TAG[0], ten, that, kv))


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


def lon(s):
    return sf._fold(s)


def kt_hop_le(ds, tu_khoa, ten_dm):
    """khong_thay phai la [{ten: str chua tu_khoa, goi_y: list<=3 ten co trong danh muc}] va co dung 1 muc."""
    if not isinstance(ds, list) or len(ds) != 1 or not isinstance(ds[0], dict):
        return "khong_thay=%r" % (ds,)
    d = ds[0]
    t, g = d.get("ten"), d.get("goi_y")
    if not isinstance(t, str) or lon(tu_khoa) not in lon(t):
        return "ten=%r khong chua %r" % (t, tu_khoa)
    if not isinstance(g, list) or len(g) > 3 or any(not isinstance(x, str) or lon(x) not in ten_dm for x in g):
        return "goi_y=%r" % (g,)
    return "OK"


def nhom_ten(N, dm):
    """Moi ca o day dung ten/ma trong N -> chay duoc voi danh muc bat ky cung cau truc."""
    ten_dm = set(lon(t) for t, _, _ in dm)
    d1, d12, kt, al = N["dau1"], N["dau12"], N["kt"], N["kt_alias"]
    tp, tpp, cw1, cw2, hy, md = N["tp"], N["tpp"], N["cw1"], N["cw2"], N["hy"], N["model"]
    c = N

    # === A. Ten co dau / hoa thuong / to hop =====================================================================
    kiem("A1_co_dau", loc("sản lượng line %s tháng 8" % d1), {"lineCode": c["c_dau1"]})
    kiem("A2_khong_dau", loc("san luong line %s thang 8" % lon(d1)), {"lineCode": c["c_dau1"]})
    kiem("A3_viet_hoa", loc(("SAN LUONG LINE %s" % d1).upper()), {"lineCode": c["c_dau1"]})
    kiem("A4_NFD_to_hop", loc(unicodedata.normalize("NFD", "sản lượng line %s" % d1)), {"lineCode": c["c_dau1"]})
    kiem("A5_ten_cuoi_cau", loc("sản lượng của line %s" % d1), {"lineCode": c["c_dau1"]})
    kiem("A6_dau_hoi_dau_cau", loc("line %s, sản lượng bao nhiêu?" % d1), {"lineCode": c["c_dau1"]})
    kiem("A7_dau_hai_cham", loc("line: %s sản lượng" % d1), {"lineCode": c["c_dau1"]})
    kiem("A8_day_chuyen", loc("dây chuyền %s sản lượng" % d1), {"lineCode": c["c_dau1"]})
    kiem("A9_tu_line_han", loc("라인 %s 생산량" % d1), {"lineCode": c["c_dau1"]})

    # === B. Khoang trang / nhay don / gach =======================================================================
    kiem("B1_ten_nhay_gach", loc("sản lượng line %s hôm qua" % kt), {"lineCode": c["c_kt"]})
    kiem("B2_nhay_cong", loc("sản lượng line %s hôm qua" % kt.replace("'", "’")), {"lineCode": c["c_kt"]})
    kiem("B3_bi_danh_thuong", loc("sản lượng line %s hôm qua" % al), {"lineCode": c["c_kt"]})
    kiem("B4_hai_khoang_trang", loc("sản lượng line %s hôm qua" % al.replace(" ", "   ")), {"lineCode": c["c_kt"]})
    kiem("B5_bi_danh_hoa", loc("sản lượng line %s hôm qua" % al.upper()), {"lineCode": c["c_kt"]})
    kiem("B6_cham_cuoi", loc("sản lượng hôm qua của line %s." % al), {"lineCode": c["c_kt"]})

    # === C. Tro tu Han dinh sau ten ===============================================================================
    for nt, tro in sorted(TRO.items()):
        kiem("C1_dau_%s" % nt, loc("line %s%s 생산량" % (d1, tro)), {"lineCode": c["c_dau1"]})
        kiem("C2_alias_%s" % nt, loc("line %s%s 생산량" % (al, tro)), {"lineCode": c["c_kt"]})
        kiem("C3_nhay_gach_%s" % nt, loc("line %s%s 생산량" % (kt, tro)), {"lineCode": c["c_kt"]})
        kiem("C4_tien_to_%s" % nt, loc("line %s%s 생산량" % (tp, tro)), {"lineCode": c["c_tp"]})
        kiem("C5_cum_dai_%s" % nt, loc("line %s%s 생산량" % (tpp, tro)), {"lineCode": c["c_tpp"]})
    kiem("C6_cach_khoang_trang", loc("line %s 의 생산량" % al), {"lineCode": c["c_kt"]})
    kiem("C7_giua_cau", loc("어제 line %s의 생산량 알려줘" % d1), {"lineCode": c["c_dau1"]})

    # === D. Nhieu line trong mot cau ===============================================================================
    kiem("D1_hai_ten_va", bo("so sánh line %s và line %s" % (d1, al)), {"lineCode": sorted([c["c_dau1"], c["c_kt"]])})
    kiem("D2_khong_loc_bua", loc("so sánh line %s và line %s" % (d1, al)), {})
    kiem("D3_hai_ten_tro_tu_Han", bo("line %s과 line %s의 생산량" % (d1, al)),
         {"lineCode": sorted([c["c_dau1"], c["c_kt"]])})
    kiem("D4_ba_ten", bo("line %s, line %s và line %s sản lượng" % (tp, d1, al)),
         {"lineCode": sorted([c["c_tp"], c["c_dau1"], c["c_kt"]])})
    kiem("D5_tien_to_cua_ten_kia", bo("line %s và line %s" % (tp, tpp)), {"lineCode": sorted([c["c_tp"], c["c_tpp"]])})
    # nhieu_line theo TEN (API S2 chot): lines=[ma...] ; ten khong co -> hoi_lai khong_thay
    cm = tt.tao_chi_muc_ma([("line", x) for x in ("CA01", "RA01", "BA01")])

    def nl(q):
        try:
            return tim_cac_line(q, FAC, cm)
        except Exception as e:
            return {"lines": ["LOI " + repr(e)], "hoi_lai": []}
    r = nl("so sánh line %s và line %s" % (d1, al))
    kiem("D11a_nhieu_line_theo_ten_lines", sorted(r.get("lines") or []), sorted([c["c_dau1"], c["c_kt"]]))
    kiem("D11b_nhieu_line_theo_ten_khong_hoi", r.get("hoi_lai"), [])
    r = nl("line %s과 line %s의 생산량" % (d1, al))
    kiem("D11c_nhieu_line_ten_tro_tu_Han", sorted(r.get("lines") or []), sorted([c["c_dau1"], c["c_kt"]]))
    r = nl("so sánh line %s và line %s" % (tp, tpp))
    kiem("D11d_nhieu_line_tien_to", sorted(r.get("lines") or []), sorted([c["c_tp"], c["c_tpp"]]))
    r = nl("so sánh line %s và line %s" % (d1, c["unk"]))
    kiem("D11e_nhieu_line_ten_la_hoi_lai", sorted(h.get("ly_do") for h in r.get("hoi_lai") or []), ["khong_thay"])
    r = nl("so sánh line %s và line %s의 생산량" % (d1, c["unk"]))
    kiem("D11f_ten_la_dinh_tro_tu_van_hoi_lai", sorted(h.get("ly_do") for h in r.get("hoi_lai") or []), ["khong_thay"])

    # === E. Ten KHONG co trong danh muc sau line/model: khong doan, khong loc bua, bao khong_thay ================
    for nhan, q, tu_khoa in (
            ("unk", "sản lượng line %s hôm qua" % c["unk"], c["unk"]),
            ("unk3", "line %s sản lượng" % c["unk3"], c["unk3"].split()[0]),
            ("unk123", "line %s sản lượng" % c["unk123"], c["unk123"].split()[0]),
            ("unk_tro_tu", "line %s의 생산량" % c["unk"], c["unk"]),
            ("unk1x", "line %s sản lượng" % c["unk1x"], c["unk1x"].split()[0])):
        r = tim(q)
        kiem("E1_%s_khong_loc_bua" % nhan, r.get("filters"), {})
        kiem("E2_%s_khong_mo_ho" % nhan, r.get("mo_ho"), [])
        kiem("E3_%s_scope_khong_doan" % nhan,
             sorted(set(sf.extract_scope_filters(q)) & {"lineCode", "lineName"}), [])
        kiem("E5_%s_khong_thay" % nhan, kt_hop_le(r.get("khong_thay"), tu_khoa, ten_dm), "OK")
    r = tim("line %s sản lượng" % c["unk3"])
    kiem("E6_goi_y_gan_nhat_khong_rong", bool((r.get("khong_thay") or [{}])[0].get("goi_y")), True)
    r = tim("so sánh line %s và line %s" % (d1, c["unk"]))
    kiem("E4_mot_ten_co_mot_ten_la_khong_loc", r.get("filters"), {})
    kiem("E4b_khong_thay_ten_la", kt_hop_le(r.get("khong_thay"), c["unk"], ten_dm), "OK")
    r = tim("sản lượng model %s" % c["unk"])
    kiem("E7_model_ten_la_khong_thay", kt_hop_le(r.get("khong_thay"), c["unk"], ten_dm), "OK")
    kiem("E7b_model_ten_la_khong_loc", r.get("filters"), {})
    # doi chung: co trong danh muc / khong noi line / tu khong phai ten  -> KHONG co khoa khong_thay
    for nhan, q in (("co_trong_dm", "sản lượng line %s" % d1), ("co_trong_dm_tro_tu", "line %s의 생산량" % al),
                    ("khong_noi_line", "báo cáo %s tháng này" % c["unk"]),
                    ("line_theo", "sản lượng line theo tháng"), ("model_nao", "model nào tốt nhất"),
                    ("line_chinh", "line chính của nhà máy"), ("mo_ho", "sản lượng line %s" % hy),
                    ("khong_co_gi", "sản lượng tháng 8")):
        kiem("E8_khong_bao_thua_%s" % nhan, "khong_thay" in tim(q), False)

    # === F. Tien to: cum dai thang ===================================================================================
    kiem("F1_cum_dai_khong_bi_cat", loc("line %s sản lượng" % tpp), {"lineCode": c["c_tpp"]})
    kiem("F2_tien_to_don", loc("line %s sản lượng" % tp), {"lineCode": c["c_tp"]})
    kiem("F3_so_dai_khong_bi_cat", loc("line %s sản lượng" % d12), {"lineCode": c["c_dau12"]})
    kiem("F4_so_ngan_khong_an_so", loc("line %s sản lượng" % d1), {"lineCode": c["c_dau1"]})
    kiem("F5_cum_dai_tro_tu", loc("line %s의 생산량" % tpp), {"lineCode": c["c_tpp"]})
    kiem("F6_tien_to_dau_cham", loc("line %s. Sản lượng" % tp), {"lineCode": c["c_tp"]})

    # === H. Tu thong dung khong co "line" truoc thi KHONG khop =====================================================
    kiem("H1_bao_cao_x", loc("báo cáo %s tháng này" % cw1.lower()), {})
    kiem("H2_bao_cao_y", loc("báo cáo %s tháng này" % cw2.lower()), {})
    kiem("H3_x_dinh_tro_tu", loc("%s의 báo cáo" % cw1.lower()), {})
    kiem("H4_y_trong_cau_dai", loc("tổng hợp %s của nhà máy" % cw2.lower()), {})
    kiem("H5_co_line_thi_khop_y", loc("sản lượng line %s" % cw2), {"lineCode": c["c_cw2"]})
    kiem("H6_co_line_thi_khop_x", loc("sản lượng line %s" % cw1), {"lineCode": c["c_cw1"]})
    kiem("H7_online_khong_la_line", sf.extract_scope_filters("online %s sản lượng" % cw1), {})
    kiem("H8_scope_khong_ra_ten", sf.extract_scope_filters("báo cáo %s tháng này" % cw1.lower()), {})

    # === I. Mo ho / sai loai ===========================================================================================
    r = tim("sản lượng line %s hôm qua" % hy)
    kiem("I1_mo_ho_hai_ma", ma_mo_ho(r), sorted([c["c_hy1"], c["c_hy2"]]))
    kiem("I2_mo_ho_chua_loc", r.get("filters"), {})
    kiem("I3_mo_ho_tro_tu_Han", ma_mo_ho(tim("sản lượng line %s는 hôm qua" % hy)), sorted([c["c_hy1"], c["c_hy2"]]))
    kiem("I4_chon_het_mo_ho", loc("sản lượng line %s" % hy, chon=[c["c_hy2"]]), {"lineCode": c["c_hy2"]})
    r = tim("sản lượng model %s" % al)
    kiem("I5_sai_loai_khoa", (r.get("sai_loai") or {}).get("khoa"), "modelCode")
    kiem("I6_sai_loai_ung_vien", sorted(o["ma"] for o in (r.get("sai_loai") or {}).get("lua_chon") or []), [c["c_kt"]])
    kiem("I7_sai_loai_khong_loc", r.get("filters"), {})
    kiem("I8_sai_loai_tro_tu_Han", (tim("sản lượng model %s의 생산량" % al).get("sai_loai") or {}).get("khoa"),
         "modelCode")
    kiem("I9_sai_loai_khong_bi_nham_khong_thay", "khong_thay" in tim("sản lượng model %s" % al), False)

    # === J. Model theo ten / co_ma ======================================================================================
    kiem("J8_model_ten", loc("sản lượng model %s" % md), {"modelCode": c["c_model"]})
    kiem("J9_model_ten_tro_tu_Han", loc("model %s의 생산량" % md), {"modelCode": c["c_model"]})
    kiem("J10_model_ten_khong_dau_hoa", loc(("SAN LUONG MODEL %s" % md).upper()), {"modelCode": c["c_model"]})

    def co(khoa, ma, fac=FAC):
        try:
            return tm.co_ma(khoa, ma, fac)
        except Exception as e:
            return "LOI " + repr(e)
    kiem("J11a_co_ma_model", co("modelCode", c["c_model"]), True)
    kiem("J11b_co_ma_line", co("lineCode", c["c_kt"]), True)
    kiem("J11c_co_ma_model_khong_co", co("modelCode", "ZZ999"), False)
    kiem("J11d_co_ma_sai_khoa", co("lineCode", c["c_model"]), False)
    kiem("J11e_co_ma_nha_may_khac", co("lineCode", c["c_kt"], "DJVN"), False)
    kiem("J11f_co_ma_rong", co("lineCode", ""), False)
    kiem("J11g_co_ma_none", co("lineCode", None), False)
    kiem("J11h_co_ma_khoa_la", co("khongCoKhoa", c["c_kt"]), False)


def nhom_ma():
    """Ma ASCII co dinh (khong phu thuoc danh muc): ma line, ma model, bien."""
    kiem("C8_ma_CA01_dinh_ui", sf.extract_scope_filters("line CA01의 sản lượng"), {"lineCode": "CA01"})
    kiem("C9_ma_CA01_dinh_eseo", sf.extract_scope_filters("line CA01에서 생산량"), {"lineCode": "CA01"})
    kiem("D6_hai_ma_dinh_tro_tu", sf.extract_multi_codes("line CA01와 line RA01의 생산량"),
         {"lineCode": ["CA01", "RA01"]})
    cm = tt.tao_chi_muc_ma([("line", x) for x in ("CA01", "RA01", "BA01")])
    r = tim_cac_line("line CA01와 line RA01의 생산량", "TMS", cm)
    kiem("D7_nhieu_line_ma_tro_tu_lines", sorted(r.get("lines") or []), ["CA01", "RA01"])
    kiem("D8_nhieu_line_ma_tro_tu_khong_hoi", r.get("hoi_lai"), [])
    r = tim_cac_line("so sánh line CA01 và line ZZ99", "TMS", cm)
    kiem("D9_nhieu_line_ma_la_hoi_lai", sorted(h.get("ly_do") for h in r.get("hoi_lai") or []), ["khong_thay"])
    r = tim_cac_line("so sánh line CA01 và line ZZ99의 생산량", "TMS", cm)
    kiem("D10_nhieu_line_ma_la_dinh_tro_tu_van_hoi_lai",
         sorted(h.get("ly_do") for h in r.get("hoi_lai") or []), ["khong_thay"])
    kiem("G1_CA01", sf.extract_scope_filters("sản lượng line CA01 hôm qua"), {"lineCode": "CA01"})
    kiem("G2_ca01_thuong", sf.extract_scope_filters("line ca01 sản lượng"), {"lineCode": "CA01"})
    kiem("G3_cuoi_chuoi", sf.extract_scope_filters("sản lượng line CA01"), {"lineCode": "CA01"})
    kiem("G4_ma_dai_hon_khong_cat", sf.extract_scope_filters("line CA0123 sản lượng"), {"lineCode": "CA0123"})
    kiem("G5_ma_co_duoi_X_khong_cat", sf.extract_scope_filters("line CA01X sản lượng"), {})
    kiem("G6_ma_co_gach_duoi_khong_cat", sf.extract_scope_filters("line CA01_2 sản lượng"), {})
    kiem("G7_ma_co_gach_ngang_khong_cat", sf.extract_scope_filters("line CA01-2 sản lượng"), {})
    kiem("G8_ma_dau_phay", sf.extract_scope_filters("line CA01, sản lượng"), {"lineCode": "CA01"})
    kiem("G9_day_chuyen_ma", sf.extract_scope_filters("dây chuyền CA01 sản lượng"), {"lineCode": "CA01"})
    kiem("H9_line_theo_khong_phai_ten", "lineCode" in sf.extract_scope_filters("sản lượng line theo tháng"), False)
    kiem("H9b_line_theo_khong_ra_lineName", "lineName" in sf.extract_scope_filters("sản lượng line theo tháng"), False)

    def model_cua(q):
        p = hoi_sau_plan(q, {})
        return ((p or {}).get("args") or {}).get("model")
    kiem("J1_model_AB12", model_cua("tai sao model AB12 loi nhieu"), "AB12")
    for nt, tro in sorted(TRO.items()):
        kiem("J2_model_AB12_%s" % nt, model_cua("tai sao model AB12%s loi nhieu" % tro), "AB12")
    kiem("J3_model_AB12_phay", model_cua("tai sao model AB12, loi nhieu"), "AB12")
    kiem("J4_model_AB12_cham", model_cua("tai sao model AB12. loi nhieu"), "AB12")
    kiem("J5_model_AB12_cuoi_cau", model_cua("tai sao loi nhieu o model AB12"), "AB12")
    kiem("J6_model_gach_duoi_ma_dai_hon", model_cua("tai sao model AB12_2 loi nhieu"), "AB12_2")
    kiem("J7_model_gach_ngang_ma_dai_hon", model_cua("tai sao model AB12-2 loi nhieu"), "AB12-2")


def chay():
    thu_muc = tempfile.mkdtemp(prefix="b102c1v5_")
    cu_path, cu_data = tm._PATH, tm._data
    seed = int(os.environ.get("B102C1_SEED") or (time.time_ns() % 10 ** 9))
    print("seed danh muc 2:", seed)
    try:
        TAG[0] = ""
        nhom_ma()
        N2 = sinh_danh_muc(random.Random(seed))
        for tag, N in (("[c1]", N1), ("[c2]", N2)):
            dm = danh_muc_cua(N)
            tm._PATH = dung_yaml(thu_muc, dm)
            tm._data = None
            TAG[0] = tag
            nhom_ten(N, dm)
        print("danh muc 2:", json.dumps(N2, ensure_ascii=False))
    finally:
        tm._PATH, tm._data = cu_path, cu_data
        shutil.rmtree(thu_muc, ignore_errors=True)


if __name__ == "__main__":
    chay()
    for loi in LOI:
        print("SAI ", loi)
    print("B102C1-V5 DAT %d SAI %d (tong %d ca)" % (DEM[0] - len(LOI), len(LOI), DEM[0]))
    sys.exit(1 if LOI else 0)
