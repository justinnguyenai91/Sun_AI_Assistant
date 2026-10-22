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
                   "API_KEYS": "k", "BACKEND": "groq", "TOOL_SCHEMA_ENABLED": "false"})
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


MODULES = {"data_notes": p_data_notes, "truy_vet": p_truy_vet}

for ten, f in MODULES.items():
    if CHON is None or ten in CHON:
        f()
print("KQ=" + json.dumps(KQ, ensure_ascii=False, sort_keys=True))
