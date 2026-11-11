# -*- coding: utf-8 -*-
"""B102b vong 3 (E138-R1 V3) — probe: dung lai probe E2E cua tester (_b102b_tester_probe.py) va them cac chuoi
2 cong (nha may roi ky, ky roi nha may) vi/en/ko + chuoi span-only (tra loi khong neu nha may -> khong ghi).
Doi so 1 = thu muc Backend can chay, doi so 2 = ten chuoi."""
import contextlib
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _b102b_tester_probe as P  # noqa: E402  (doc argv[1], dat env, chen BACKEND vao sys.path)

OK = P.OK
MOI = [
    # Hai cong, nha may truoc roi ky (C1 goc, viet lai o vong 3).
    ("v3_nm_truoc_vi", "vi", [("sản lượng", OK, {"fc": ""}), ("TMS", OK, {"fc": ""}), ("tháng 9/2026", OK, {"fc": ""})]),
    # Hai cong, ky truoc roi nha may (thu tu nguoc).
    ("v3_ky_truoc_vi", "vi", [("sản lượng tháng 9/2026", OK, {"fc": ""}), ("TMS", OK, {"fc": ""})]),
    # Span-only: tra loi "hom qua" khong neu nha may -> khong ghi factory_code; luot 3 chay TMS + hom qua.
    ("v3_span_only_vi", "vi", [("sản lượng tháng 9/2026", OK, {"fc": ""}), ("hôm qua", OK, {"fc": ""}), ("TMS", OK, {"fc": ""})]),
    ("v3_nm_truoc_en", "en", [("production output", OK, {"fc": ""}), ("TMS", OK, {"fc": ""}), ("September 2026", OK, {"fc": ""})]),
    ("v3_ky_truoc_en", "en", [("production output September 2026", OK, {"fc": ""}), ("TMS", OK, {"fc": ""})]),
    ("v3_nm_truoc_ko", "ko", [("생산량", OK, {"fc": ""}), ("TMS", OK, {"fc": ""}), ("2026년 9월", OK, {"fc": ""})]),
    ("v3_ky_truoc_ko", "ko", [("2026년 9월 생산량", OK, {"fc": ""}), ("TMS", OK, {"fc": ""})]),
    # Nha may AO: phieu ghi FAC01 (mac dinh LLM) nhung khong span, khong neu trong cau, khong biet -> phai bo, hoi lai.
    ("v3_ao_nm", "vi", [("sản lượng tháng 9/2026", OK, {"fc": ""})]),
]
P.CHUOI[:] = MOI
# Plans a correct LLM returns for the extra questions (verbatim frame substrings).
P.PLANS.update({
    "production output": P.mp.plan("san_luong", follow=True),
    "production output September 2026": P.mp.plan("san_luong", per=P.fs.named("September 2026", month="September", year="2026")),
    "생산량": P.mp.plan("san_luong", follow=True),
    "2026년 9월 생산량": P.mp.plan("san_luong", per=P.fs.named("2026년 9월", month="9월", year="2026년")),
})
P.CHAIN_PLANS.update({
    ("v3_nm_truoc_vi", "tháng 9/2026"): P.mp.plan("san_luong", "TMS", P.mp.named("tháng 9/2026"), follow=True, nm="TMS"),
    ("v3_nm_truoc_en", "September 2026"): P.mp.plan("san_luong", "TMS", P.fs.named("September 2026", month="September", year="2026"), follow=True, nm="TMS"),
    ("v3_nm_truoc_ko", "2026년 9월"): P.mp.plan("san_luong", "TMS", P.fs.named("2026년 9월", month="9월", year="2026년"), follow=True, nm="TMS"),
    ("v3_ao_nm", "sản lượng tháng 9/2026"): P.mp.plan("san_luong", "FAC01", P.mp.named("tháng 9/2026")),
})

if __name__ == "__main__":
    _chon = set(x for x in (sys.argv[2].split(",") if len(sys.argv) > 2 else []) if x)
    _log = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(_log):
        import logging
        logging.basicConfig(stream=_log, level=logging.WARNING, force=True)
        out = P.main(_chon)
    print(json.dumps({"kq": out, "log": _log.getvalue()[-100000:]}, ensure_ascii=False))
