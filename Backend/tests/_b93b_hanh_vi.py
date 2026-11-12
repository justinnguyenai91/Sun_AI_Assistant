# -*- coding: utf-8 -*-
"""B93b — probe cua test_b93b.py: dung lai bo MES gia cua _b93_mes_loi_http_hanh_vi.py (monkeypatch
mes_gateway.request, TestClient /analyze, 0 Groq / MES / DB) nhung voi cau san luong / OEE / dung may / loi chat luong
(duong mes_api_adapter + oee_service). In 1 dong JSON ket qua.

Doi so 1 = thu muc Backend can chay (cay hien tai hoac ban sao bi dot bien trong mkdtemp), doi so 2 (tuy chon) =
danh sach ten ca, cach nhau dau phay.
"""
import importlib.util
import os
import sys

_spec = importlib.util.spec_from_file_location(
    "_b93_probe", os.path.join(os.path.dirname(os.path.abspath(__file__)), "_b93_mes_loi_http_hanh_vi.py"))
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)  # dat env + sys.path theo sys.argv[1] nhu probe B93

# Cau "show ..." cho en: cau tieng Anh khong co dong tu bi effective_locale doan la vi (ngoai pham vi B93b)
P.CAU = {
    "sl": {"vi": "sản lượng TMS tháng 9/2026", "en": "show the production output at TMS for September 2026",
           "ko": "TMS 2026년 9월 생산량 보여줘"},
    "oee": {"vi": "OEE TMS tháng 9/2026", "en": "show OEE at TMS for September 2026",
            "ko": "TMS 2026년 9월 OEE 보여줘"},
    "dung": {"vi": "loss time theo máy TMS tháng 9/2026", "en": "show machine loss time at TMS for September 2026",
             "ko": "TMS 2026년 9월 설비별 loss time 보여줘"},
    # B105 (deliberate): vehicle question re-routed, guard now refuses month+processType for production
    "loi": {"vi": "tỷ lệ lỗi theo line TMS tháng 9/2026",
            "en": "show the defect rate by line at TMS for September 2026",
            "ko": "TMS 2026년 9월 라인별 불량률 보여줘"}, 
}
# E158: the shared probe's _PLANS only covers its own nhap/xuat questions, so this
# probe supplies plans for its own CAU (same shapes as _b93c_hanh_vi); the shared
# probe's install converts them to tickets (_ticket_plan) like prod.
# E158-D-V2: en/ko split month/year pieces like vi (see
# _b93_mes_loi_http_hanh_vi.py: the whole string in thang_nguyen_van is
# misread by the snapshot tree's parser, so the sl/oee/dung/loi bodies
# differed from 553c4d3 for en/ko only).
_T9B = {"vi": P.fs.named("tháng 9/2026", month="tháng 9", year="2026"),
        "en": P.fs.named("September 2026", month="September", year="2026"), "ko": P.fs.named("2026년 9월", month="9월", year="2026년")}
P._PLANS = {}
# E172 (A): the oee ticket carries chi_so ['oee'] explicitly, as the real LLM emits it for the OEE question (E165); not left to the plan builder's default metric.
for _loai, _tool, _gb, _cs in (("sl", "san_luong", None, None), ("oee", "oee", None, ["oee"]),
                               ("dung", "dung_may", "equipment", None),
                               ("loi", "loi", "line", ["defect_percent"])):
    for _loc in ("vi", "en", "ko"):
        _kw = {"gb": _gb} if _gb else {}
        if _cs:
            _kw["cs"] = _cs
        P._PLANS[P.CAU[_loai][_loc]] = P.mp.plan(_tool, "TMS", _T9B[_loc], nm="TMS", **_kw)
LOAI = ("sl", "oee", "dung", "loi")


def tat_ca_ca():
    out = []
    for loai in LOAI:
        for loc in ("vi", "en", "ko"):
            for ten, kieu, gt in P.KIEU:
                for tok in (True, False):
                    out.append(("%s_%s_%s_%s" % (loai, loc, ten, "user" if tok else "svc"), loai, loc, kieu, gt, tok))
    return out


P.tat_ca_ca = tat_ca_ca


class _CacheMoiCa(dict):
    """main() cua probe B93 xoa mes_gateway._mem_cache dau moi ca -> xoa luon OeeService (cache rieng cua dich vu),
    neu khong ca sau dung ket qua ca truoc va khong goi MES."""

    def clear(self):
        super().clear()
        from app.adapters import oee_service
        oee_service._service = None


def _gan_cache():
    from app.adapters import mes_gateway
    mes_gateway._mem_cache = _CacheMoiCa()

if __name__ == "__main__":
    import contextlib
    import io
    import json
    import logging

    _chon = set(x for x in (sys.argv[2].split(",") if len(sys.argv) > 2 else []) if x)
    _log = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(_log):
        logging.basicConfig(stream=_log, level=logging.WARNING, force=True)
        _gan_cache()
        out = P.main(_chon)
    print(json.dumps({"kq": out, "log": _log.getvalue()[-400000:]}, ensure_ascii=False))
