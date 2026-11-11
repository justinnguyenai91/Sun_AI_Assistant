# -*- coding: utf-8 -*-
"""B102b vong 4 (E138-R1 V4) — probe: dung lai probe E2E cua tester (_b102b_tester_probe.py) va them cac chuoi
V4: nha may ao ghi vao ngu canh (lo V3), chuoi hoi lai nha may -> chi noi ky, va cau noi tiep chi doi ky (3).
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
    # (1) Nha may AO: phieu ghi FAC01 nhung khong span, khong neu trong cau, phien khong biet -> hoi lai, MES khong goi, ngu canh KHONG co factory_code (lo V3, V4 dong).
    ("v4_ao_ctx_vi", "vi", [("sản lượng tháng 9/2026", OK, {"fc": ""})]),
    # (1) Chuoi hoi lai: hoi nha may -> nguoi dung chi noi ky -> van hoi nha may, khong chay bang nha may doan.
    ("v4_askback_period_vi", "vi", [("sản lượng tháng 9/2026", OK, {"fc": ""}), ("hôm qua", OK, {"fc": ""})]),
    # (3) Phien TMS (nhu S2 do): san luong hom qua -> cau noi tiep chi doi ky (hom kia) -> khong tien to 'chay lai', chay ky moi 09/11. fc TMS vi luat chung V3 chi giu factory trong ticket khi span nam trong cau hoac factory da biet trong phien.
    ("v4_period_change_vi", "vi", [("sản lượng TMS hôm qua", OK, {"fc": "TMS"}), ("còn hôm kia thì sao", OK, {"fc": "TMS"})]),
]
P.CHUOI[:] = MOI
# Plans a correct LLM returns for the extra questions (verbatim frame substrings).
P.CHAIN_PLANS.update({
    ("v4_ao_ctx_vi", "sản lượng tháng 9/2026"): P.mp.plan("san_luong", "FAC01", P.mp.named("tháng 9/2026")),
    # Luot 2 mang factory TMS nhu ticket that cua LLM (lay tu ngu canh phien): chi ky doi, nha may giu nguyen.
    ("v4_period_change_vi", "còn hôm kia thì sao"): P.mp.plan("san_luong", "TMS", per=P.mp.cal("hôm kia", "ngay", "truoc"), follow=True),
})

if __name__ == "__main__":
    _chon = set(x for x in (sys.argv[2].split(",") if len(sys.argv) > 2 else []) if x)
    _log = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(_log):
        import logging
        logging.basicConfig(stream=_log, level=logging.WARNING, force=True)
        out = P.main(_chon)
    print(json.dumps({"kq": out, "log": _log.getvalue()[-100000:]}, ensure_ascii=False))
