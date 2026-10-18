# -*- coding: utf-8 -*-
"""MUSE-C5 — tieu de bang truy_vet_nhan_vt: trung tinh khi xuoi / thang, cu khi qua_po / la.

Chay: python tests/test_truy_vet_tieu_de_muse.py (tu thu muc Backend). Chi stdlib + ma repo.
"""
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app import response_blocks as rb  # noqa: E402
from app.adapters import truy_vet_service as tvs  # noqa: E402

fails = 0
n_checks = 0
OLD_VI = [v for (s, v, e) in rb.TRACE_SECTIONS if s == "truy_vet_nhan_vt"][0]
OLD_EN = [e for (s, v, e) in rb.TRACE_SECTIONS if s == "truy_vet_nhan_vt"][0]
NEU_VI = rb._TRUY_VET_NHAN_VT_NEUTRAL_VI
NEU_EN = rb._TRUY_VET_NHAN_VT_NEUTRAL_EN


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def title(rows, locale="vi"):
    ts = rb._truy_vet_tables(rows, locale)
    # tim bang nhan_vt theo thu tu section
    secs = [s for (s, v, e) in rb.TRACE_SECTIONS if any(isinstance(r, dict) and r.get("section") == s for r in rows)]
    i = secs.index("truy_vet_nhan_vt")
    return ts[i]["title"]


def mk_vt(cert=None, n=1, section="truy_vet_nhan_vt"):
    out = []
    for k in range(n):
        r = {"section": section, "label_code": "L%d" % k}
        if cert != "ABSENT":
            r["certainty"] = cert
        out.append(r)
    return out


def fake_out(chieu, vi=True):
    # out gia kieu truy_vet.nguoc/xuoi: nhan_vt co do_chac -> phang_hoa gan certainty
    if chieu == "nguoc":
        return {"chieu": "nguoc",
                "nhan_vt": {"do_chac": "qua_po", "nut": [{"code": "VT1", "lot_no": "L1"}]},
                "po": {"do_chac": "thang", "nut": []}, "nhan_sp": {"nut": []}}
    return {"chieu": "xuoi",
            "nhan_vt": {"nut": [{"code": "VT1", "lot_no": "L1"}]},
            "po": {"do_chac": "thang", "nut": []}, "nhan_sp": {"nut": []}}


# 1. xuoi (khong certainty) -> trung tinh vi
check("xuoi-vi", title(mk_vt("ABSENT"), "vi") == NEU_VI)
# 2. xuoi -> trung tinh en
check("xuoi-en", title(mk_vt("ABSENT"), "en") == NEU_EN)
# 3. nguoc (qua_po vi) -> cu
check("nguoc-vi", title(mk_vt(tvs.DO_CHAC_VI["qua_po"]), "vi") == OLD_VI)
# 4. nguoc en -> cu en
check("nguoc-en", title(mk_vt(tvs.DO_CHAC_EN["qua_po"]), "en") == OLD_EN)
# 5. toan thang vi -> trung tinh
check("thang-vi", title(mk_vt(tvs.DO_CHAC_VI["thang"]), "vi") == NEU_VI)
# 6. toan thang en -> trung tinh en
check("thang-en", title(mk_vt(tvs.DO_CHAC_EN["thang"]), "en") == NEU_EN)
# 7. chuoi "thang" tran -> trung tinh
check("thang-raw", title(mk_vt("thang"), "vi") == NEU_VI)
# 8. None / rong -> trung tinh
check("none-empty", title([{"section": "truy_vet_nhan_vt", "label_code": "A", "certainty": None},
                           {"section": "truy_vet_nhan_vt", "label_code": "B", "certainty": ""},
                           {"section": "truy_vet_nhan_vt", "label_code": "C", "certainty": "   "}], "vi") == NEU_VI)
# 9. lan khong-certainty + qua_po -> cu
check("lan", title([{"section": "truy_vet_nhan_vt", "label_code": "A"},
                    {"section": "truy_vet_nhan_vt", "label_code": "B",
                     "certainty": tvs.DO_CHAC_VI["qua_po"]}], "vi") == OLD_VI)
# 10. gia tri la -> cu
check("la", title(mk_vt("khong_biet"), "vi") == OLD_VI)
# 11. sai kieu: so / bool / list / dict -> cu
for j, bad in enumerate([123, True, ["x"], {"a": 1}]):
    check("saikieu-%d" % j, title(mk_vt(bad), "vi") == OLD_VI)
# 12. import hong (monkeypatch) -> cu
import app.adapters.truy_vet_service as _m
_sav_vi, _sav_en = _m.DO_CHAC_VI, _m.DO_CHAC_EN
try:
    del _m.DO_CHAC_VI
    import importlib
    importlib.reload(rb)
    OLD2 = [v for (s, v, e) in rb.TRACE_SECTIONS if s == "truy_vet_nhan_vt"][0]
    check("import-hong", rb._truy_vet_tables(mk_vt("ABSENT"), "vi")[0]["title"] == OLD2)
finally:
    _m.DO_CHAC_VI, _m.DO_CHAC_EN = _sav_vi, _sav_en
    importlib.reload(rb)
    OLD_VI = [v for (s, v, e) in rb.TRACE_SECTIONS if s == "truy_vet_nhan_vt"][0]
    OLD_EN = [e for (s, v, e) in rb.TRACE_SECTIONS if s == "truy_vet_nhan_vt"][0]
    NEU_VI = rb._TRUY_VET_NHAN_VT_NEUTRAL_VI
    NEU_EN = rb._TRUY_VET_NHAN_VT_NEUTRAL_EN
# 13. section khac khong doi (nhan SP co certainty la van giu tieu de cu the section do)
sp_old = [v for (s, v, e) in rb.TRACE_SECTIONS if s == "truy_vet_nhan_sp"][0]
check("section-khac", rb._truy_vet_tables(
    [{"section": "truy_vet_nhan_sp", "label_code": "S", "certainty": "la"}, ], "vi")[0]["title"] == sp_old)
# 14. chu en trong bang vi van nhan (thang en + locale vi -> trung tinh)
check("en-trong-vi", title(mk_vt(tvs.DO_CHAC_EN["thang"]), "vi") == NEU_VI)
# 15. chu vi trong bang en van nhan
check("vi-trong-en", title(mk_vt(tvs.DO_CHAC_VI["thang"]), "en") == NEU_EN)
# 16. locale None / la -> theo quy tac hien co (None~vi)
check("locale-none", title(mk_vt("ABSENT"), None) == NEU_VI)
check("locale-la", title(mk_vt("ABSENT"), "fr") == NEU_EN)
# 17. qua phang_hoa: xuoi that -> trung tinh; nguoc that -> cu
rx = tvs.phang_hoa(fake_out("xuoi"), True)
check("phang-xuoi", title(rx, "vi") == NEU_VI)
rn = tvs.phang_hoa(fake_out("nguoc"), True)
check("phang-nguoc", title(rn, "vi") == OLD_VI)
# 18. khoang trang quanh chu thang (NBSP, xuong dong) van trung tinh
check("strip", title(mk_vt("  " + tvs.DO_CHAC_VI["thang"] + "\n"), "vi") == NEU_VI)
# 19. bang rong van khong ve
check("rong", rb._truy_vet_tables([], "vi") == [])
# 20. ZWSP rieng (khong strip duoc) -> cu
check("zwsp", title(mk_vt("​" + tvs.DO_CHAC_VI["thang"]), "vi") == OLD_VI)

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, n_checks))
sys.exit(1 if fails else 0)
