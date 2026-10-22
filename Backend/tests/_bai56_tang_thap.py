# -*- coding: utf-8 -*-
"""BAI 56 vong 2 — probe cac tang THAP dung cau nguoi dung (data_notes, truy_vet, chi_ra_top, ...). Goi truc tiep tung
ham voi nhieu dau vao, ngon ngu vi / en / ko / fr / ja. In 1 dong "KQ=<json>" {ten_ca: ket_qua}. Doi so 1 = thu muc Backend
(cay hien tai hay ban 552ba3f3 giai nen tam, de so vi/en y het). Doi so 2 (tuy chon) = danh sach module, cach nhau bang dau phay.
Ham nem loi -> ket qua "EXC:<ten loi>" (cung phai y het giua hai ban). 0 Groq, 0 MES, 0 DB."""
import json
import os
import sys

BACKEND = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else \
    os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
CHON = sys.argv[2].split(",") if len(sys.argv) > 2 and sys.argv[2] else None
os.environ.update({"DW_READ_ENABLED": "0", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false",
                   "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid", "EXTERNAL_API_TOKEN": "x", "OEE_API_TOKEN": "x",
                   "API_KEYS": "k", "BACKEND": "groq", "TOOL_SCHEMA_ENABLED": "false", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost", "PORT": "8000"})
sys.path.insert(0, BACKEND)

# (nhan, is_vi, locale) — vi, en, ko, va locale la (fr, ja) phai = en
NGON = [("vi", True, "vi"), ("en", False, "en"), ("ko", False, "ko"), ("fr", False, "fr"), ("ja", False, "ja")]
KQ = {}


def ghi(ten, f):
    try:
        v = f()
    except Exception as e:  # noqa: BLE001
        v = "EXC:%s" % type(e).__name__
    KQ[ten] = v


# ------------------------------------------------------------------ data_notes
def p_data_notes():
    from app.adapters import data_notes as dn
    kich_ban = {
        "cat": lambda: dn.mark_truncated("/a", 5, 100),
        "cat_khong_tong": lambda: dn.mark_truncated("/b", 7),
        "dut_loi": lambda: dn.mark_truncated("/c", 3, 50, reason=dn.REASON_ERROR),
        "dut_html": lambda: dn.mark_truncated("/d", 2, None, reason=dn.REASON_UNREADABLE),
    }
    for kb, f in kich_ban.items():
        for nh, is_vi, loc in NGON:
            def run(f=f, is_vi=is_vi, loc=loc):
                dn.begin()
                f()
                dn.mark_fetch(1000.0)
                return dn.warnings_phan(is_vi, True, now=5000.0, lang=loc)
            ghi("dn_%s_%s" % (kb, nh), run)
    # ghi chu: dau / thuong / co ban ko / gop OP vuot 100
    for nh, is_vi, loc in NGON:
        def run2(is_vi=is_vi, loc=loc):
            dn.begin()
            dn.mark_note("Ghi chú dầu", "Head note", "머리 메모", dau=True)
            dn.mark_note("Ghi chú thường", "Plain note")
            dn.mark_note("Ghi chú có ko", "Note with ko", "한국어 메모")
            dn.mark_note("Số vô lý: L1 OP 120%", "Odd: L1 OP 120%", "이상: L1 OP 120%",
                         gop={"vai": "so", "muc": [("L1", "L1 120%", "L1 120%"), ("L2", "L2 130%", "L2 130%")],
                              "them": ("", ""), "dau": ("Số vô lý: ", "Odd: "), "duoi": ("", "")})
            dn.mark_note("L1 OP vượt", "L1 OP over", "L1 OP 초과", gop={"vai": "ly_do", "lines": ["L1"],
                         "vi": "lệch ca", "en": "shift mismatch", "ko": "교대 불일치"})
            dn.mark_note("L3 OP vượt", "L3 OP over", gop={"vai": "ly_do", "lines": ["L3"],
                         "vi": "lệch ca", "en": "shift mismatch"})
            return dn.warnings(is_vi, False, lang=loc)
        ghi("dn_ghichu_%s" % nh, run2)


# ------------------------------------------------------------------ truy_vet_service
def _chon(e, loc):
    if hasattr(e, "cau"):
        return e.cau(loc)
    return e.vi if str(loc).lower().startswith("vi") else e.en  # ban 552ba3f3: ko lui ve en


def p_truy_vet():
    import asyncio
    from datetime import date
    from app.adapters import truy_vet_service as tvs

    def nut(n, pre="C"):
        return [{"id": i, "code": "%s%d" % (pre, i), "name": ("ten %d" % i) if i % 2 else None, "state": "S"} for i in range(1, n + 1)]
    ng = {"chieu": "nguoc", "label_no": "SP-1", "nhan_sp": {"nut": nut(2, "L"), "do_chac": "thang"},
          "po": {"nut": nut(2, "PO"), "do_chac": "thang", "bi_cat": True, "tran": 2},
          "line": {"nut": nut(1, "LN"), "do_chac": "thang"}, "model": {"nut": nut(12, "M"), "do_chac": "thang"},
          "nhan_vt": {"nut": nut(3, "VT"), "do_chac": "qua_po"}, "lo": ["A", "B"],
          "vat_tu": {"nut": nut(2, "MAT"), "do_chac": "thang"},
          "ncc": {"nut": [{"id": 1, "code": "N1", "name": "n", "material_id": 1}], "do_chac": "theo_vat_tu"},
          "ghi_chu": ["g1", "g2"]}
    ng2 = {"chieu": "nguoc", "label_no": "SP-2", "nhan_sp": {"nut": nut(1), "do_chac": "thang"}, "po": {"nut": []},
           "vat_tu": {"nut": nut(1, "MAT")}, "ncc": {"nut": []}, "nhan_vt": {"nut": []}}
    xu = {"chieu": "xuoi", "lot_no": "LOT9", "nhan_vt": {"nut": nut(2, "VT"), "do_chac": "thang"},
          "po": {"nut": nut(2, "PO"), "do_chac": "qua_po"}, "nhan_sp": {"nut": nut(11, "SP"), "do_chac": "thang", "bi_cat": True, "tran": 5}}
    xu2 = {"chieu": "xuoi", "label_no": "VT-7", "nhan_vt": {"nut": nut(1, "VT")}, "po": {"nut": []}, "nhan_sp": {"nut": []}}
    for ten_c, o in (("ng", ng), ("ng2", ng2), ("xu", xu), ("xu2", xu2)):
        for nh, is_vi, loc in NGON:
            for sn in (date(2026, 10, 1), None):
                ghi("tv_ctl_%s_%s_%s" % (ten_c, "snap" if sn else "khong", nh),
                    lambda o=o, sn=sn, loc=loc, is_vi=is_vi: tvs.cau_tra_loi(o, "FAC01", sn, is_vi if loc in ("vi", "en") else loc))
            ghi("tv_phang_%s_%s" % (ten_c, nh), lambda o=o, loc=loc, is_vi=is_vi: tvs.phang_hoa(o, is_vi if loc in ("vi", "en") else loc))
    # _tra_loi_loi: chu ky cu nhan chuoi vi_ma, chu ky moi nhan (ten, ma)
    for tt, ly in (("khong_tim_thay", "khong co"), ("khong_noi_duoc", "ma nay dung truy xuoi"),
                   ("khong_tim_thay", "ma nay dung truy nguoc"), ("khong_noi_duoc", "x")):
        for ten in ("lot_no", "label_no"):
            def run(tt=tt, ly=ly, ten=ten, loc=None):
                out = {"trang_thai": tt, "ly_do": ly, "label_no": "MA1"}
                if hasattr(tvs, "_vi"):  # ban 552ba3f3: tham so la chuoi "lô 'MA1'"
                    e = tvs._tra_loi_loi(out, ("lô '%s'" if ten == "lot_no" else "nhãn '%s'") % "MA1")
                else:
                    e = tvs._tra_loi_loi(out, (ten, "MA1"))
                return {nh: _chon(e, loc) for nh, _v, loc in NGON}
            ghi("tv_loi_%s_%s_%s" % (tt, ly[:8].replace(" ", ""), ten), run)
    # chay(): cac nhanh nem ngoai le
    from app.adapters import dw_reader

    def plan(**kw):
        p = {"filters": {"factoryCode": "TMS"}, "args": {"chieu": "nguoc", "ten": "label_no", "ma": "SP-1"},
             "locale": "vi", "auth": {"mes_token": "tok"}}
        p.update(kw)
        return p
    cases = {
        "thieu_nha_may": plan(filters={}),
        "tham_so": plan(args={"chieu": "xx", "ten": "yy", "ma": "a"}),
        "ma_hong": plan(args={"chieu": "nguoc", "ten": "label_no", "ma": ""}),
        "kho_tat": plan(),
        "routing_test": plan(filters={"factoryCode": "TESTX"}),
    }
    for k, pl in cases.items():
        def run(pl=pl):
            try:
                asyncio.run(tvs.chay(pl))
                return "KHONG-NEM"
            except Exception as e:  # noqa: BLE001
                if not hasattr(e, "ly_do"):
                    return "EXC:" + type(e).__name__
                return {nh: _chon(e, loc) for nh, _v, loc in NGON} | {"ly_do": e.ly_do}
        ghi("tv_chay_%s" % k, run)
    ghi("tv_kho_hong", lambda: {nh: tvs.ghi_chu_kho_hong(loc) for nh, _v, loc in NGON})

# ------------------------------------------------------------------ chi_ra_top
def p_chi_ra_top():
    from app.ai import chi_ra_top as crt
    NG = NGON + [("EN-us", False, "EN-us"), ("none", True, None)]

    def L(code, tt, kh=None, thang=None, ten=None):
        r = {"lineCode": code, "totalActualQty": tt}
        if kh is not None:
            r["totalPlanQty"] = kh
        if thang:
            r["month"] = thang
        if ten:
            r["lineName"] = ten
        return r
    kh_rows = [L("A1", 80, 100, ten="Line A"), L("B2", 50, 100), L("C3", -5, 10), L("D4", 5, 0)]
    kh_hoa = [L("A1", 50, 100), L("B2", 50, 100)]
    sl_rows = [L("A1", 1234.5), L("B2", 99), L("C3", 1234.5), L("D4", None)]
    sl_1 = [L("A1", 10), L("B2", 20)]
    gi = [L("A1", 100, thang="2026-08"), L("A1", 40, thang="2026-09"), L("B2", 50, thang="2026-08"),
          L("B2", 30, thang="2026-09"), L("C3", -1, thang="2026-09")]
    gi_hoa = [L("A1", 100, thang="2026-08"), L("A1", 50, thang="2026-09"), L("B2", 100, thang="2026-08"),
              L("B2", 50, thang="2026-09")]
    gi_khong = [L("A1", 10, thang="2026-08"), L("A1", 40, thang="2026-09")]
    gi_rong = [L("A1", 0, thang="2026-08"), L("A1", 0, thang="2026-09")]
    gi_1thang = [L("A1", 10, thang="2026-08")]
    gi_ky = [L("A1", 10, thang="2026-08"), L("A1", 5, thang="2026-09")]
    ky = ("2026-08-01", "2026-09-30")
    ca = {
        "kh_asc": ({"kind": "line", "order": "asc", "metric": "dat_ke_hoach"}, kh_rows, None),
        "kh_desc": ({"kind": "line", "order": "desc", "metric": "dat_ke_hoach"}, kh_rows, None),
        "kh_hoa": ({"kind": "line", "order": "desc", "metric": "dat_ke_hoach"}, kh_hoa, None),
        "sl_desc": ({"kind": "line", "order": "desc", "metric": "san_luong"}, sl_rows, None),
        "sl_asc": ({"kind": "line", "order": "asc", "metric": "san_luong"}, sl_1, None),
        "giam_desc": ({"kind": "line", "order": "desc", "metric": "giam"}, gi, ky),
        "giam_asc": ({"kind": "line", "order": "asc", "metric": "giam"}, gi, None),
        "giam_hoa": ({"kind": "line", "order": "desc", "metric": "giam"}, gi_hoa, None),
        "giam_khong": ({"kind": "line", "order": "desc", "metric": "giam"}, gi_khong, None),
        "giam_rong": ({"kind": "line", "order": "desc", "metric": "giam"}, gi_rong, None),
        "giam_1thang": ({"kind": "line", "order": "desc", "metric": "giam"}, gi_1thang, None),
        "giam_ky_thieu": ({"kind": "line", "order": "desc", "metric": "giam"}, gi_ky, ("2026-07-01", "2026-09-30")),
    }
    for k, (spec, rows, kyy) in ca.items():
        for nh, _v, loc in NG:
            ghi("cr_%s_%s" % (k, nh.replace("-", "").lower()), lambda spec=spec, rows=rows, kyy=kyy, loc=loc: crt.tra_loi(spec, rows, loc, kyy))
    mrows = [{"equipment": "M1", "equipment_name": "May 1", "loss_minutes": 12.5, "factoryCode": "F1"},
             {"equipment": "M2", "loss_minutes": 12.5, "factoryCode": "F1"}, {"equipment": "M3", "loss_minutes": 1}]
    m1 = [{"equipment": "M1", "loss_minutes": 12.5}, {"equipment": "M2", "loss_minutes": 3}]
    m2 = [{"equipment": "M1", "loss_count": 4}, {"equipment": "M2", "loss_count": 1}]
    d1 = [{"line": "L1", "defect_count": 7, "factoryCode": "A"}, {"line": "L1", "defect_count": 2, "factoryCode": "B"}]
    o1 = [{"line": "L1", "oee_pct": 91.234}, {"line": "L2", "oee_pct": 80}]
    o2 = [{"line": "L1", "oee_pct": 80}, {"line": "L2", "oee_pct": 80}]
    bad = [{"equipment": "M1", "loss_minutes": "x"}]
    sp = lambda kind, order, metric: {"kind": kind, "order": order, "metric": metric}
    cs = {
        "may_phut": (sp("equipment", "desc", "loss_minutes"), m1), "may_phut_hoa": (sp("equipment", "desc", "loss_minutes"), mrows[:2]),
        "may_lan": (sp("equipment", "desc", "loss_count"), m2), "loi": (sp("line", "desc", "defect_count"), d1),
        "oee_thap": (sp("line", "asc", "oee_pct"), o1), "oee_cao": (sp("line", "desc", "oee_pct"), o1),
        "oee_hoa": (sp("line", "asc", "oee_pct"), o2), "oee_hoa2": (sp("line", "desc", "oee_pct"), o2),
        "rong": (sp("equipment", "desc", "loss_minutes"), []), "hong": (sp("equipment", "desc", "loss_minutes"), bad),
        "trong_line": (sp("line", "desc", "defect_count"), [{"line": "L1", "defect_count": "n"}]),
    }
    for k, (spec, rows) in cs.items():
        for nh, _v, loc in NG:
            ghi("cs_%s_%s" % (k, nh.replace("-", "").lower()), lambda spec=spec, rows=rows, loc=loc: crt.tra_loi_chi_so(spec, rows, loc))
    ghi("cr_fmt", lambda: [crt._fmt(1234.5, True, 1), crt._fmt(1234.5, False, 1), crt._fmt(3, True)])


# ------------------------------------------------------------------ nhieu_line_noi / ten_goi_map / thuc_the
def p_nhieu_line():
    from app.planner import nhieu_line_noi as nln, ten_goi_map as tgm, thuc_the as tt
    # vi/en: cay cu nhan bool is_vi, cay moi nhan locale; ko/fr/ja chi co o cay moi (so voi cay cu: bo qua)
    ARG = [("vi", True, "vi"), ("en", False, "en"), ("ko", False, "ko"), ("fr", False, "fr"), ("ja", False, "ja")]
    for nh, v, loc in ARG:
        a = v if nh in ("vi", "en") else loc
        for m in (0, 1, 9):
            ghi("mk_%s_%d" % (nh, m), lambda m=m, loc=loc: tgm.cau_muc_khac(m, loc))
        hoi = [{"ma": "A-B", "ly_do": "ghep_gach"}, {"ma_go": "ASSB", "ma": "x", "ly_do": "nhieu_pk", "ids": ["1", "2", "3"]},
               {"ma": "ZZ9", "ly_do": "khong_thay"}, {"ma": "A-B", "ly_do": "ghep_gach"}]
        ghi("nlc_hoi_%s" % nh, lambda a=a: nln._cau_hoi(hoi, "TMS", a))
        many = [{"ma": "L%d" % i, "ly_do": "khong_thay"} for i in range(11)]
        ghi("nlc_cat_%s" % nh, lambda a=a: nln._cau_hoi(many, "TMS", a))
        ids = [{"ma": "L1", "ly_do": "nhieu_pk", "ids": [str(i) for i in range(12)]}]
        ghi("nlc_ids_%s" % nh, lambda a=a: nln._cau_hoi(ids, "TMS", a))
        ghi("nlc_rong_%s" % nh, lambda a=a: nln._cau_hoi([], "TMS", a))
        ghi("nlc_rac_%s" % nh, lambda a=a: nln._cau_hoi([None, 5, {"ma": None, "ly_do": ["x"]}], "TMS", a))
        sl1 = {"ten_goi": "rotor a", "khoa": "lineCode", "lua_chon": []}
        o1 = {"ma": "A1", "khoa": "lineCode", "loai": "line", "ten_danh_muc": "Dong A", "ten_goi": "rotor a"}
        o2 = {"ma": "A2", "khoa": "lineCode", "loai": "line", "ten_danh_muc": "", "ten_goi": "rotor a"}
        o3 = {"ma": "M1", "khoa": "modelCode", "loai": "model", "ten_danh_muc": "Mo", "ten_goi": "rotor a"}
        for k, sl in (("0", sl1), ("1", dict(sl1, lua_chon=[o1])), ("2", dict(sl1, lua_chon=[o1, o2])),
                      ("3", dict(sl1, lua_chon=[o1, o3])), ("9", dict(sl1, khoa="zzz", lua_chon=[dict(o1, ma="A%d" % i) for i in range(11)]))):
            ghi("sai_%s_%s" % (k, nh), lambda sl=sl, loc=loc: tgm.cau_hoi_sai_loai(sl, "TMS", loc))
        kq = {"khong_thay": ["X1", "X2"], "da_tim": ["line", "vat_tu", "zzz"], "factory": "FAC01"}
        ghi("tt_kt_%s" % nh, lambda a=a: tt.cau_khong_thay_ma(kq, a))
        ghi("tt_kt_rong_%s" % nh, lambda a=a: tt.cau_khong_thay_ma({"khong_thay": []}, a))
        kq2 = {"nha_may_khac": [{"ma_go": "A1", "loai": "line", "nha_may": "DJVN"}, {"ma_go": "B2", "loai": "vat_tu", "nha_may": "TMS"}],
               "factory": "FAC01"}
        ghi("tt_nmk_%s" % nh, lambda a=a: tt.cau_ma_nha_may_khac(kq2, a))
        ghi("tt_nmk_rong_%s" % nh, lambda a=a: tt.cau_ma_nha_may_khac({}, a))
    bo = {"lineCode": ["A1", "A2"], "equipmentCode": ["E1", "E2", "E3"], "zzz": ["Q", "R"]}
    for k, f in (("line", {"lineCodes": ["A1", "A2"], "factoryCode": "FAC01"}), ("nm", {}), ("name", {"lineName": "Rotor"})):
        ghi("nhm_%s" % k, lambda f=f: [list(x[:2]) for x in tgm.ghi_chu_nhieu_ma(bo, f, "FAC01")])
        ghi("nhm_ko_%s" % k, lambda f=f: [list(x) for x in tgm.ghi_chu_nhieu_ma(bo, f, "FAC01", True)])
    for nh, kk in (("vi", 0), ("en", 1)):
        ghi("nlc_ghi_%s" % nh, lambda kk=kk: [nln._ghi_chu_khong_ma(5)[kk], nln._ghi_chu_ngoai_danh_muc(3)[kk]])


# ------------------------------------------------------------------ metrics_insights / tool_selector
def p_insights():
    from app.planner import metrics_insights as mi, tool_selector as ts
    g = mi.InsightsGenerator.tu_nhan_dinh
    nds = {
        "xt": {"xu_huong": {"chi_so": "plan_attainment", "huong": "tăng", "dau": 80, "cuoi": 91.26}},
        "xg": {"xu_huong": {"chi_so": "plan_attainment", "huong": "giảm", "dau": 90, "cuoi": 70}},
        "xn": {"xu_huong": {"chi_so": "plan_attainment", "huong": "đi ngang", "dau": 90, "cuoi": 90}},
        "xl": {"xu_huong": {"chi_so": "plan_attainment", "huong": "la", "dau": None, "cuoi": "x"}},
        "lech": {"lech": [{"ten": "L1", "z": 3.2, "gia_tri": 55.55}, {"ten": "L2", "z": -2, "gia_tri": 10}, {"ten": "L3", "z": 1, "gia_tri": 1}]},
        "rank": {"xep_hang": [{"chi_so": "plan_attainment", "cao_nhat": [("A", 99), ("B", 98)], "thap_nhat": [("C", 1), ("D", 2)]}]},
        "tong": {"tong": {"plan_attainment": {"gop": True, "gia_tri": 87.456}}},
        "hong": {"xu_huong": 5, "lech": 5, "xep_hang": [1], "tong": 3},
    }
    for nh, _v, loc in NGON:
        for k, nd in nds.items():
            ghi("mi_%s_%s" % (k, nh), lambda nd=nd, loc=loc: g(nd, loc))
        ghi("mi_none_%s" % nh, lambda loc=loc: g(None, loc))
    for nh, _v, loc in NGON + [("none", True, None), ("blank", True, " ")]:
        for q in ("bao nhieu so serial tu 19h04 den 20h04", "can nang tung chiec", "san luong hom nay"):
            ghi("cccc_%s_%s" % (q[:6].replace(" ", "_"), nh), lambda q=q, loc=loc: ts.tra_loi_chua_co_cong_cu(q, loc))


# ------------------------------------------------------------------ ca_nhan (ho so ca nhan)
def p_ca_nhan():
    import asyncio
    from app import ca_nhan as cn
    from app.planner import thuc_the as tt0
    HS = {"factory_code": "FAC01", "line_code": "RA01", "model_code": "10101-R01"}
    st = {"doc": (True, HS), "ghi": True, "xoa": True, "km": {}, "quyen": ["FAC01", "DJVN1"]}

    async def _doc(uid):
        return st["doc"]

    async def _ghi(uid, hs):
        return st["ghi"]

    async def _xoa(uid):
        return st["xoa"]

    async def _quyen(token, fac):
        return st["quyen"]
    cn.doc, cn.ghi, cn.xoa = _doc, _ghi, _xoa
    cn.kiem_ma = lambda loai, x, fac=None: st["km"]
    cn.ma_go_thang = lambda text, loai, fac: st.get("go", [])
    tt0.nha_may_co_quyen = _quyen

    def khai(kb, loc, nmb="TMS"):
        return asyncio.run(cn.xu_ly_khai_bao(kb, "u1", nmb, loc, token="t"))
    for nh, _v, loc in NGON + [("none", True, None), ("vi-VN", True, "vi-VN")]:
        k = nh.replace("-", "").lower()
        ghi("cn_mt_%s" % k, lambda loc=loc: [cn.mo_ta_ho_so(HS, loc), cn.mo_ta_ho_so(None, loc), cn.mo_ta_ho_so({"factory_code": "DJVN1"}, loc)])
        ghi("cn_vd_%s" % k, lambda loc=loc: [cn._vi_du_khai(x, loc) for x in ("line", "model", "factory")])
        for ld in ("khong_user", "db", "lech", "chua_khai"):
            for lo in ("line", "model", "factory"):
                ghi("cn_hl_%s_%s_%s" % (ld, lo, k), lambda ld=ld, lo=lo, loc=loc: cn._hoi_lai(lo, ld, loc, hs=HS, fac_cau="DJVN1"))

        def run(cas, kb, loc=loc):
            st.update({"doc": (True, HS), "ghi": True, "xoa": True, "km": {}, "quyen": ["FAC01", "DJVN1"]})
            st.update(cas)
            return khai(kb, loc, cas.get("nmb", "TMS"))
        cs = {
            "xem": ({}, {"hanh_dong": "xem"}),
            "quen_het": ({}, {"hanh_dong": "quen", "loai": None}),
            "quen_het_loi": ({"xoa": False}, {"hanh_dong": "quen", "loai": None}),
            "quen_line": ({}, {"hanh_dong": "quen", "loai": "line"}),
            "quen_nm": ({}, {"hanh_dong": "quen", "loai": "factory"}),
            "quen_loi": ({"ghi": False}, {"hanh_dong": "quen", "loai": "line"}),
            "doc_loi": ({"doc": (False, None)}, {"hanh_dong": "xem"}),
            "nm_la": ({}, {"hanh_dong": "khai", "loai": "factory", "x": "XYZ", "nha_may": None}),
            "nm_ok": ({}, {"hanh_dong": "khai", "loai": "factory", "x": "DJVN", "nha_may": "DJVN1"}),
            "nm_luu_loi": ({"ghi": False}, {"hanh_dong": "khai", "loai": "factory", "x": "DJVN", "nha_may": "DJVN1"}),
            "mo_ho": ({"km": {"mo_ho": [("RA01", "Rotor A"), ("RA02", "Rotor B")], "factory": "FAC01"}},
                      {"hanh_dong": "khai", "loai": "line", "x": "rotor", "nha_may": "FAC01"}),
            "nhieu_nm": ({"km": {"nhieu_nha_may": ["TMS", "DJVN"]}, "nmb": None},
                         {"hanh_dong": "khai", "loai": "model", "x": "m1", "nha_may": None}),
            "khong_thay": ({"km": {}}, {"hanh_dong": "khai", "loai": "line", "x": "zz", "nha_may": "FAC01"}),
            "khong_thay_khac": ({"km": {"nha_may_khac": ["DJVN", "TMS"]}}, {"hanh_dong": "khai", "loai": "line", "x": "zz", "nha_may": "FAC01"}),
            "luu_line": ({"km": {"ma": "RA01", "factory": "FAC01"}}, {"hanh_dong": "khai", "loai": "line", "x": "ra01", "nha_may": "FAC01"}),
            "luu_model_bo": ({"km": {"ma": "M9", "factory": "DJVN1"}}, {"hanh_dong": "khai", "loai": "model", "x": "m9", "nha_may": "DJVN1"}),
            "luu_loi": ({"km": {"ma": "RA01", "factory": "FAC01"}, "ghi": False}, {"hanh_dong": "khai", "loai": "line", "x": "ra01", "nha_may": "FAC01"}),
        }
        for c, (cas, kb) in cs.items():
            ghi("cn_kb_%s_%s" % (c, k), lambda cas=cas, kb=kb, run=run: run(cas, kb))

        def ap(cas, text, fcc, fcn, loc=loc):
            st.update({"doc": (True, HS)})
            st.update(cas)
            r = asyncio.run(cn.ap_dung(text, "u1", fcc, fcn, loc))
            # cay moi them ban ko vao moi ghi chu (cap 3 phan tu): vi/en so voi cay cu, ko dua vao khoa rieng
            if isinstance(r, dict) and r.get("ghi_chu"):
                day_du = r["ghi_chu"]
                r = dict(r, ghi_chu=[list(g[:2]) for g in day_du])
                if loc == "ko":
                    r["ghi_chu_ko"] = [list(g[2:]) for g in day_du]
            return r
        for c, (cas, text, fcc, fcn) in {
                "mac_dinh": ({}, "san luong thang 8", None, None),
                "chuyen_toi": ({}, "san luong chuyen toi thang 8", None, None),
                "nm_toi": ({}, "nha may cua toi san luong", None, None),
                "go_khac": ({"go": ["RA09"]}, "san luong chuyen toi thang 8", "FAC01", None),
                "lech": ({}, "san luong chuyen toi", "DJVN1", None),
                "khong_user": ({"doc": (True, None)}, "san luong chuyen toi", None, None),
                "db": ({"doc": (False, None)}, "san luong chuyen toi", None, None),
                "model_toi": ({}, "model toi thang 8", "FAC01", None)}.items():
            ghi("cn_ap_%s_%s" % (c, k), lambda cas=cas, text=text, fcc=fcc, fcn=fcn, ap=ap: ap(cas, text, fcc, fcn))


# ------------------------------------------------------------------ _capability_answer
def p_cap():
    from app import app as A
    for nh, _v, loc in NGON + [("none", True, None), ("vi-VN", True, "vi-VN")]:
        k = nh.replace("-", "").lower()
        for c, t in (("thuong", "ban cung cap duoc gi"), ("ngoai", "ngoài sản lượng và oee ra còn gì"),
                     ("loi", "ngoài chất lượng ra bạn làm được gì"), ("rong", "")):
            ghi("cap_%s_%s" % (c, k), lambda t=t, loc=loc: A._capability_answer(t, loc))


# ------------------------------------------------------------------ hoi_sau_service
def p_hoi_sau():
    import asyncio
    from datetime import date
    from app.adapters import hoi_sau_service as hs, dw_reader, data_notes as dn
    from app.adapters.supply_service import get_supply_service
    svc = get_supply_service()
    ngh = [{"loai": "symptom", "ma": "S1", "chenh_lech": 1.5, "ty_le_ky": 0.2, "ty_le_nen": 0.1, "he_so": 2.0, "so_ky": 5,
            "so_nen": 3, "du_mau": True, "bang_chung": {"walk": [{"toi_tu_nut_dau": True, "canh": [1, 2]}]}},
           {"loai": "part_material", "ma": None, "bang_chung": {"walk": []}}, {"loai": "equipment", "ma": "E1"},
           {"loai": "work_station", "ma": "W1"}, {"loai": "la", "ma": "X"}]
    lich = {"ky": {"so_ngay": 7, "ngay_co_lich": 5, "ngay_khong_lich": ["a"], "cac_ca": ["1", "2"]}, "nen": {}}
    for nh, is_vi, loc in NGON:
        arg = is_vi if loc in ("vi", "en") else loc
        for cs in ("loi", "dung"):
            out = {"chi_so": cs, "line_code": "L1", "model_code": "M1", "nghi_pham": ngh, "nghi_pham_linh_kien": ngh[:2],
                   "lich_nhan_luc": lich, "ky": [date(2026, 9, 1), date(2026, 9, 7)], "nen": [date(2026, 8, 4), date(2026, 8, 31)]}
            ghi("hs_phang_%s_%s" % (cs, nh), lambda out=out, arg=arg: hs.phang_hoa(out, arg))

    def plan(loc="vi", **flt):
        f = {"factoryCode": "TMS", "chiSo": "loi", "lineCode": "L1", "from": "2026-09-01", "to": "2026-09-07"}
        f.update(flt)
        f = {k: v for k, v in f.items() if v is not None}
        return {"filters": f, "locale": loc, "auth": {"mes_token": "tok"}, "raw_query": "vi sao loi"}

    def ket(e):
        return {nh: _chon(e, loc) for nh, _v, loc in NGON} | {"ly_do": e.ly_do}
    ghi_dw = dw_reader.enabled
    tok_ok = type(svc)._token_ok
    dwc = type(svc)._dw_checked
    snap_f = dw_reader.snapshot_date
    hoi_f = dw_reader.hoi_sau
    try:
        kich = {}
        kich["thieu_nm"] = (plan(factoryCode=None), {})
        kich["tham_so"] = (plan(lineCode="!!"), {})
        kich["qua_dai"] = (plan(**{"from": "2026-01-01"}), {})
        kich["kho_tat"] = (plan(), {"enabled": False})
        kich["routing_test"] = (plan(factoryCode="TESTX"), {"enabled": True})
        kich["khong_token"] = ({**plan(), "auth": {}}, {"enabled": True})
        kich["token_tu_choi"] = (plan(), {"enabled": True, "ok": False})
        kich["token_none"] = (plan(), {"enabled": True, "ok": None})
        kich["kho_loi"] = (plan(), {"enabled": True, "ok": True, "dw": "none"})
        kich["khong_ro_ban_sao"] = (plan(), {"enabled": True, "ok": True, "dw": "ok", "snap": None})
        kich["sau_ban_sao"] = (plan(), {"enabled": True, "ok": True, "dw": "ok", "snap": date(2026, 8, 30)})
        kich["line_0"] = (plan(), {"enabled": True, "ok": True, "dw": "ok", "snap": date(2026, 9, 20), "hoi": "l0"})
        kich["line_nhieu"] = (plan(), {"enabled": True, "ok": True, "dw": "ok", "snap": date(2026, 9, 20), "hoi": "ln"})
        for loai in ("loi", "dung"):
            for snap in (date(2026, 9, 20), date(2026, 9, 5)):
                for md in (None, "M1"):
                    for rong in (False, True):
                        kich["ok_%s_%s_%s_%s" % (loai, snap.day, md, rong)] = (
                            plan(chiSo=loai, modelCode=md), {"enabled": True, "ok": True, "dw": "ok", "snap": snap,
                                                             "hoi": "ok", "rong": rong, "loai": loai})
        for ten, (pl, c) in kich.items():
            def run(pl=pl, c=c):
                dw_reader.enabled = lambda: c.get("enabled", False)

                async def tok(self, f, t, m):
                    return c.get("ok", True)

                async def snap(code):
                    return c.get("snap")

                async def hoi(code, cs, line, model, d0, d1):
                    if c.get("hoi") == "l0":
                        raise dw_reader.DwLineKhongRo(code, line, [])
                    if c.get("hoi") == "ln":
                        raise dw_reader.DwLineKhongRo(code, line, [3, 4])
                    return {"chi_so": cs, "line_code": line, "model_code": model,
                            "nghi_pham": [] if c.get("rong") else ngh[:1], "nghi_pham_linh_kien": [],
                            "lich_nhan_luc": lich, "ky": [d0, d1], "nen": [d0, d1],
                            "ghi_chu": ["khoa line", "ghi chu them"]}

                async def dwchk(self, plan_, routing, thang, read, period):
                    if c.get("dw") == "none":
                        return None
                    code = "DW1"
                    rng = await period(code, thang)
                    return code, rng, await read(code, thang)
                type(svc)._token_ok = tok
                type(svc)._dw_checked = dwchk
                dw_reader.snapshot_date = snap
                dw_reader.hoi_sau = hoi
                dn.begin()
                try:
                    rows = asyncio.run(hs.chay(pl))
                except Exception as e:  # noqa: BLE001
                    if not hasattr(e, "ly_do"):
                        return "EXC:" + type(e).__name__
                    return ket(e)
                KQ["hs_ghichu_%s" % ten] = {nh: dn.warnings(_v, False, lang=loc) for nh, _v, loc in NGON}
                return {"rows": rows}
            ghi("hs_chay_%s" % ten, run)
    finally:
        dw_reader.enabled = ghi_dw
        type(svc)._token_ok = tok_ok
        type(svc)._dw_checked = dwc
        dw_reader.snapshot_date = snap_f
        dw_reader.hoi_sau = hoi_f


# ------------------------------------------------------------------ tra_kho_service
def p_tra_kho():
    import asyncio
    from datetime import date, datetime
    from app.adapters import tra_kho_service as tk, dw_reader, data_notes as dn, tra_kho_llm
    from app.adapters.supply_service import get_supply_service
    from app.dw import gio_vn
    svc = get_supply_service()
    luu = (dw_reader.enabled, dw_reader.snapshot_date, tra_kho_llm.sinh_va_chay, type(svc)._token_ok, gio_vn.bay_gio,
           os.environ.get("TRA_KHO_CHAT"))

    def plan(loc="vi", **flt):
        f = {"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-31"}
        f.update(flt)
        f = {k: v for k, v in f.items() if v is not None}
        return {"filters": f, "locale": loc, "auth": {"mes_token": "tok"}, "raw_query": "ton kho thang 8"}

    def ket(e):
        return {nh: _chon(e, loc) for nh, _v, loc in NGON} | {"ly_do": e.ly_do}
    ok_r = {"ok": True, "cot": ["a", "b"], "dong": [[1, 2], [3, 4]], "giai_thich": "tong theo thang"}
    ca = {"co_tat": (plan(), {"bat": False}),
          "thieu_ky": (plan(**{"from": None}), {}),
          "routing_test": (plan(factoryCode="TESTX"), {}),
          "kho_tat": (plan(), {"enabled": False}),
          "khong_token": ({**plan(), "auth": {}}, {}),
          "token_tu_choi": (plan(), {"ok": None}),
          "token_chua": (plan(), {"ok": False}),
          "ky_khong_ro": (plan(), {"snap": None}),
          "ky_mo_tach": (plan(**{"from": "2026-08-01", "to": "2026-10-20"}), {}),
          "ky_mo_khong_tach": (plan(**{"from": "2026-10-01", "to": "2026-10-20"}), {}),
          "sql_vuot_ky": (plan(), {"r": {"ok": False, "vuot_ky": True}}),
          "ky_lech": (plan(), {"r": {"ok": False, "ky_lech": True}}),
          "hoi_lai": (plan(), {"r": {"ok": False, "hoi_lai": "Ban muon xem chi so nao?"}}),
          "hoi_lai_so": (plan(), {"r": {"ok": False, "hoi_lai": "Ban muon xem 2 chi so nao?"}}),
          "khong_ra_so": (plan(), {"r": {"ok": False, "ly_do": "x"}}),
          "dong_sai_dang": (plan(), {"r": {"ok": True, "cot": "x", "dong": []}}),
          "0_dong": (plan(), {"r": {"ok": True, "cot": ["a"], "dong": []}}),
          "ok": (plan(), {"r": ok_r}),
          "ok_cat": (plan(), {"r": {**ok_r, "co_the_bi_cat": True, "theo_thang": True}}),
          "ok_gt_so": (plan(), {"r": {**ok_r, "giai_thich": "tong 12"}})}
    try:
        for ten, (pl, c) in ca.items():
            def run(pl=pl, c=c):
                os.environ["TRA_KHO_CHAT"] = "1" if c.get("bat", True) else "0"
                dw_reader.enabled = lambda: c.get("enabled", True)

                async def tok(self, f, t, m):
                    return c.get("ok", True)

                async def snap(code):
                    return c["snap"] if "snap" in c else date(2026, 10, 10)

                async def sinh(*a, **k):
                    return c.get("r", ok_r)
                type(svc)._token_ok = tok
                dw_reader.snapshot_date = snap
                tra_kho_llm.sinh_va_chay = sinh
                gio_vn.bay_gio = lambda now=None: datetime(2026, 10, 20, 9, 0, tzinfo=gio_vn.VN)
                dn.begin()
                try:
                    rows = asyncio.run(tk.chay(pl))
                except Exception as e:  # noqa: BLE001
                    if not hasattr(e, "ly_do"):
                        return "EXC:" + type(e).__name__
                    return ket(e)
                KQ["tk_ghichu_%s" % ten] = {nh: dn.warnings(_v, False, lang=loc) for nh, _v, loc in NGON}
                return {"rows": rows}
            ghi("tk_chay_%s" % ten, run)
    finally:
        dw_reader.enabled, dw_reader.snapshot_date, tra_kho_llm.sinh_va_chay, type(svc)._token_ok, gio_vn.bay_gio = luu[:5]
        if luu[5] is None:
            os.environ.pop("TRA_KHO_CHAT", None)
        else:
            os.environ["TRA_KHO_CHAT"] = luu[5]


# ------------------------------------------------------------------ scope_filters (ghi chu bo loc khong ap duoc)
def p_scope():
    from app.adapters import data_notes as dn
    from app.planner import scope_filters as sf
    rows_khong = [{"a": 1}, {"a": 2}]
    rows_co = [{"lineCode": "L1", "materialCode": "M1", "a": 1}, {"lineCode": "L2", "materialCode": "M2", "a": 2}]
    ca = {
        "khong_cot_line": (rows_khong, {"factoryCode": "TMS", "lineCodes": ["L1", "L2"], "materialCode": "m1"}),
        "khong_cot_nm": (rows_khong, {"factoryCode": "TMS", "equipmentCode": "e1"}),
        "khong_cot_bang": (rows_khong, {"processCode": "p1"}),
        "khong_cot_partner": (rows_khong, {"partnerCode": "n1", "modelCode": "x"}),
        "khong_dong": (rows_co, {"materialCode": "zz"}),
        "khong_dong_model": ([{"modelCode": "A"}], {"modelCode": "zz"}),
    }
    for ten, (rows, flt) in ca.items():
        def run(rows=rows, flt=flt):
            dn.begin()
            try:
                sf.apply_scope_filters(list(rows), dict(flt))
            except Exception as e:  # noqa: BLE001
                return "EXC:" + type(e).__name__
            return {nh: dn.warnings(_v, False, lang=loc) for nh, _v, loc in NGON}
        ghi("sf_%s" % ten, run)


MODULES = {"cap": p_cap, "ca_nhan": p_ca_nhan, "insights": p_insights, "nhieu_line": p_nhieu_line, "data_notes": p_data_notes, "truy_vet": p_truy_vet, "chi_ra_top": p_chi_ra_top, "hoi_sau": p_hoi_sau, "tra_kho": p_tra_kho, "scope": p_scope}

for ten, f in MODULES.items():
    if CHON is None or ten in CHON:
        f()
print("KQ=" + json.dumps(KQ, ensure_ascii=False, sort_keys=True))
