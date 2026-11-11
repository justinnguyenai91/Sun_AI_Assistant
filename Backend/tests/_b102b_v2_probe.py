# -*- coding: utf-8 -*-
"""B102b vong 2 — probe: dung lai probe E2E cua tester (_b102b_tester_probe.py) va them cac chuoi ve cong hoi lai
(ky / nha may / ca hai) va cau nhieu nha may. Doi so 1 = thu muc Backend can chay, doi so 2 = ten chuoi."""
import contextlib
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _b102b_tester_probe as P  # noqa: E402  (doc argv[1], dat env, chen BACKEND vao sys.path)

OK, H599 = P.OK, P.H599
HOST = P.HOST
MOI = [
    # A. cong hoi lai NHA MAY: ky da hieu o luot 1 phai con o luot 2
    ("v2_nm_giu_ky", "vi", [("sản lượng tháng 9/2026", OK, {"fc": ""}), ("TMS", OK, {"fc": ""})]),
    ("v2_nm_giu_ky_dj", "vi", [("sản lượng hôm qua", OK, {"fc": ""}), ("nhà máy DJVN nhé", OK, {"fc": ""})]),
    # B. cong hoi lai KY: nha may da hieu o luot 1 con o luot 2 (da co o tester; them DJVN + tra loi co duoi)
    ("v2_ky_giu_nm", "vi", [("sản lượng DJVN", OK), ("tháng 8/2026", OK)]),
    # C. hai cong lien tiep: thieu ca nha may lan ky -> hoi lan luot, moi luot giu phan da hieu
    ("v2_hai_cong", "vi", [("sản lượng", OK, {"fc": ""}), ("TMS", OK, {"fc": ""}), ("tháng 9/2026", OK, {"fc": ""})]),
    # D. tra loi KHONG phai o con thieu -> khong ghep (cau cho khong ro ri sang luot sau)
    ("v2_tra_loi_khac", "vi", [("sản lượng tháng 9/2026", OK, {"fc": ""}), ("hôm qua", OK, {"fc": ""}), ("TMS", OK, {"fc": ""})]),
    # E. nhieu nha may: ngu canh gom CA yeu cau; cau sau giu pham vi; nhac mot nha may thi chi nha may do
    ("v2_mf_pham_vi", "vi", [("sản lượng tháng 9/2026", HOST(H599, OK), {"fcs": ["TMS", "DJVN"]}), ("theo line thì sao?", OK, {"fc": ""})]),
    ("v2_mf_ca_hai_loi", "vi", [("sản lượng tháng 9/2026", HOST(H599, H599), {"fcs": ["TMS", "DJVN"]}), ("theo line thì sao?", OK, {"fc": ""})]),
    ("v2_mf_roi_mot", "vi", [("sản lượng tháng 9/2026", OK, {"fcs": ["TMS", "DJVN"]}), ("thế còn DJVN?", OK, {"fc": ""})]),
    ("v2_mf_roi_mot_ro", "vi", [("sản lượng tháng 9/2026", OK, {"fcs": ["TMS", "DJVN"]}), ("thế còn DJVN?", OK, {"fc": "DJVN"})]),
    ("v2_mf_roi_mot_lai_mf", "vi", [("sản lượng tháng 9/2026", OK, {"fcs": ["TMS", "DJVN"]}), ("thế còn DJVN?", OK, {"fc": ""}),
                                    ("theo line thì sao?", OK, {"fc": ""})]),
]
P.CHUOI[:] = MOI
# 1B gate F: plans a correct LLM returns for the extra questions of these chains (the shared ones live in P.PLANS).
# E138-R1 V2: no code merges questions any more — the selector gets the verbatim
# question and the history window; the plans below are what a correct LLM returns
# from that window. Chain-specific merged plans live in P.CHAIN_PLANS.
P.PLANS.update({
    "nhà máy DJVN nhé": P.mp.plan("san_luong", "DJVN", follow=True, nm="DJVN"),
    "sản lượng hôm qua DJVN": P.mp.plan("san_luong", "DJVN", P.mp.cal("hôm qua", "ngay", "truoc"), nm="DJVN"),
    "sản lượng hôm qua TMS": P.mp.plan("san_luong", "TMS", P.mp.cal("hôm qua", "ngay", "truoc"), nm="TMS"),
    "sản lượng tháng 9/2026 DJVN": P.mp.plan("san_luong", "DJVN", P.mp.named("tháng 9/2026"), nm="DJVN"),
    "tháng 8/2026": P.mp.plan("san_luong", per=P.mp.named("tháng 8/2026"), follow=True),
})
P.CHAIN_PLANS.update({
    ("v2_ky_giu_nm", "tháng 8/2026"): P.mp.plan("san_luong", "DJVN", P.mp.named("tháng 8/2026"), follow=True, nm="DJVN"),
    ("v2_hai_cong", "tháng 9/2026"): P.mp.plan("san_luong", "TMS", P.mp.named("tháng 9/2026"), follow=True, nm="TMS"),
})

if __name__ == "__main__":
    _chon = set(x for x in (sys.argv[2].split(",") if len(sys.argv) > 2 else []) if x)
    _log = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(_log):
        import logging
        logging.basicConfig(stream=_log, level=logging.WARNING, force=True)
        out = P.main(_chon)
    print(json.dumps({"kq": out, "log": _log.getvalue()[-100000:]}, ensure_ascii=False))
