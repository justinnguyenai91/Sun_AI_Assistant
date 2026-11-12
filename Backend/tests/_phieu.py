# -*- coding: utf-8 -*-
"""Shared ticket builder for the E158 migration: a fake selector answers with a production-shaped
TICKET (the JSON the selection LLM returns under TOOL_SCHEMA_ENABLED=true), never with a legacy
plan. The ticket runs through the real select() path (ticket_adapter -> normalize -> validate ->
rule params), exactly like the converted suites of E138-R5B (test_truy_vet_chat, test_b09d2h).

Usage: import _phieu as ph; fs.install(lambda q: ph.phieu("san_luong", chi_so=["oee"], ...))
Time words are copied verbatim from the question, never invented numbers (prompt rule)."""


def thoi_gian(**kw):
    """A ticket time frame with every field present (empty unless given)."""
    t = {"kieu": "khong_co", "nguyen_van": "", "don_vi": "", "vi_tri": "",
         "so_nguyen_van": "", "ngay_nguyen_van": "", "thang_nguyen_van": "",
         "nam_nguyen_van": "", "bat_dau": "", "ket_thuc": "",
         "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "",
         "ca_nguyen_van": "", "tu_nguyen_van": "", "den_nguyen_van": ""}
    t.update(kw)
    return t


def ngay_ten(nguyen_van, ngay="", thang="", nam=""):
    """Named date / month frame, e.g. ngay_ten('thang 8/2026', thang='thang 8', nam='2026')."""
    return thoi_gian(kieu="ngay_ten", nguyen_van=nguyen_van, ngay_nguyen_van=ngay,
                     thang_nguyen_van=thang, nam_nguyen_van=nam)


def hom_nay(nguyen_van="hôm nay"):
    """Today as a trong_ngay frame (vi_tri hom_nay)."""
    return thoi_gian(kieu="trong_ngay", nguyen_van=nguyen_van, vi_tri="hom_nay")


def hom_qua(nguyen_van="hôm qua"):
    """Yesterday as a trong_ngay frame (vi_tri truoc, per ontology time examples)."""
    return thoi_gian(kieu="trong_ngay", nguyen_van=nguyen_van, vi_tri="truoc")


def khoang(tu, den):
    """Absolute range frame; endpoints are verbatim date words parsed by the adapter's time engine."""
    return thoi_gian(kieu="khoang", nguyen_van="từ %s đến %s" % (tu, den),
                     tu_nguyen_van=tu, den_nguyen_van=den)


def ky_lich(nguyen_van, don_vi, vi_tri):
    """Relative calendar frame, e.g. ky_lich('thang nay', 'thang', 'nay')."""
    return thoi_gian(kieu="ky_lich", nguyen_van=nguyen_van, don_vi=don_vi, vi_tri=vi_tri)


def phieu(cong_cu=None, loai_cau="du_lieu", chi_so=(), doi_tuong=(), nha_may="",
          tg=None, chia_theo=(), sap_xep=None, pham_vi=(), tham_chieu="khong",
          phep_tinh=None, hien_thi=None, thieu=(), chua_hieu=()):
    """One full ticket. doi_tuong entries: {'loai': ..., 'nguyen_van': ...}; pham_vi entries:
    {'khoa': ..., 'gia_tri': ..., 'nguyen_van': ...}; sap_xep: {'chieu': 'tang'|'giam', ...}."""
    return {"loai_cau": loai_cau, "cong_cu": cong_cu or "", "chi_so": list(chi_so),
            "y_dinh": "", "nha_may": nha_may, "nha_may_nguyen_van": nha_may,
            "thoi_gian": tg if tg is not None else thoi_gian(),
            "doi_tuong": [dict(d) for d in doi_tuong], "pham_vi": [dict(p) for p in pham_vi],
            "chia_theo": list(chia_theo),
            "sap_xep": dict(sap_xep) if sap_xep else {"chieu": "", "so_luong_nguyen_van": ""},
            "phep_tinh": phep_tinh if phep_tinh is not None else {"loai": "", "muc_tieu_nguyen_van": ""},
            "hien_thi": hien_thi if hien_thi is not None else {"ten_ma": "", "bieu_do": "", "an_cot": []},
            "tham_chieu": tham_chieu, "thieu": list(thieu),
            "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": list(chua_hieu)}


def ve_ket_qua(chi_so=(), sap_xep=None, tg=None, phep_tinh=None):
    """An about-the-previous-table ticket (loai_cau ve_ket_qua, refers to the previous turn)."""
    return phieu(None, loai_cau="ve_ket_qua", chi_so=chi_so, tg=tg, sap_xep=sap_xep,
                 tham_chieu="cau_truoc", phep_tinh=phep_tinh)


def tra_loi_chon(q):
    """Generic fake-selector reply for the BAI54-family suites (E158): map a question to the
    production-shaped ticket the real selector would emit for it. Returns None for anything else
    (the suite's own no-LLM guard then applies, as before). Test input building only."""
    import re
    if not isinstance(q, str):
        return None
    nm = "TMS" if "TMS" in q else ("DJVN" if "DJVN" in q else "")  # empty: factory comes from request context
    hq = hom_qua("yesterday" if "yesterday" in q else "hôm qua")
    m = re.search(r"truy vết serial (\S+)", q)
    if m:
        return phieu("truy_vet", doi_tuong=[{"loai": "serial", "nguyen_van": m.group(1)}])
    m = re.search(r"lot (\S+) đi qua", q)
    if m:
        return phieu("truy_vet", doi_tuong=[{"loai": "lo", "nguyen_van": m.group(1)}])
    m = re.search(r"truy vết nhãn (\S+)", q)
    if m:
        return phieu("truy_vet", doi_tuong=[{"loai": "nhan", "nguyen_van": m.group(1)}])
    if "total loss" in q:
        return phieu("loi", chi_so=["total_loss_qty"], nha_may=nm, tg=hq, chia_theo=["line"])
    if "sản lượng" in q or "production quantity" in q:
        return phieu("san_luong", chi_so=["actual_production_qty"], nha_may=nm, tg=hq, chia_theo=["line"])
    if "lỗi theo line" in q:
        return phieu("loi", chi_so=["defect_count"], nha_may=nm, tg=hq, chia_theo=["line"])
    if "tồn kho" in q:
        return phieu("ton_kho", nha_may=nm, tg=hom_nay())
    if "nhập kho" in q:
        return phieu("nhap_kho", nha_may=nm, tg=hq)
    if "dừng máy" in q:
        return phieu("dung_may", chi_so=["loss_minutes"], nha_may=nm, tg=hq, chia_theo=["line"])
    if "OEE theo line" in q or "OEE by line" in q:
        return phieu("oee", chi_so=["oee"], nha_may=nm, tg=hq, chia_theo=["line"])
    if q.strip() == "hôm qua thì sao?":
        # Follow-up turn: the selector re-emits the previous data tool with the new (yesterday)
        # time frame and the follow-up reference set.
        return phieu("san_luong", chi_so=["actual_production_qty"], tg=hom_qua(), tham_chieu="cau_truoc")
    if "goods receipt" in q:  # English: goods receipt yesterday -> nhap_kho
        return phieu("nhap_kho", nha_may=nm, tg=hom_qua("yesterday"))
    if "inventory by line" in q:  # English: stock by line now -> ton_kho
        return phieu("ton_kho", nha_may=nm)
    if "OEE" in q and "라인별" in q:  # Korean: OEE by line yesterday
        return phieu("oee", chi_so=["oee"], nha_may=nm, tg=hom_qua("어제"), chia_theo=["line"])
    if "생산량" in q:  # Korean: production quantity by line yesterday
        return phieu("san_luong", chi_so=["actual_production_qty"], nha_may=nm,
                     tg=hom_qua("어제"), chia_theo=["line"])
    m = re.search(r"시리얼 (\S+) 추적", q)  # Korean: trace serial <code>
    if m:
        return phieu("truy_vet", doi_tuong=[{"loai": "serial", "nguyen_van": m.group(1)}])
    if "đếm serial" in q:  # serial count, no machine named -> the service asks back; no MES call either way
        return phieu("dem_serial", chi_so=["so_serial"], nha_may=nm, tg=hq)
    if "시리얼 몇 개" in q:  # Korean: how many serials yesterday
        return phieu("dem_serial", chi_so=["so_serial"], nha_may=nm, tg=hom_qua("어제"))
    return None


def chat(loai_cau="chao_hoi"):
    """A non-data ticket (greeting / general chat)."""
    return phieu(None, loai_cau=loai_cau)
