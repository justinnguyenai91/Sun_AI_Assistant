# -*- coding: utf-8 -*-
"""B70a tester — ca pha MOI (ngoai test_b70a_ca.py). Dung lai khung gia (LLM/MES/Redis gia) cua test_b70a_ca.py.

Lop loi (luat H59: khong bao gio tra so ca ngay thay ca):
  L1a  duong ngưỡng gia dinh ("dat target OEE 95% ... ca dem") tra tren bang cu (so ca ky) -> phai chan.
  L1b  du bao cuoi ca co NEU ten ca ("du bao cuoi ca dem") -> khong phai ca dang chay -> phai chan.
  L1c  rewriter ke thua "ca dem" tu lich su -> cong chi xet cau goc -> phai xet ca cau da viet lai.
  L1d  cau huong dan goi y "tu 22h hom qua den 6h sang nay" nhung Sun tra so CA NGAY cho chinh cau do.
  L1e  tu vung nhan biet thieu: "ca nao", "ca cuoi", "ca dau", "ca thu 2", "ca do", "ca hom qua", "ca 8h toi", "야근".
  L3   cau KHONG neu ca khong bi chan (doi chung).
Chay: python tests/test_b70a_tester.py (tu Backend). Khong goi Groq / MES / Redis / DB that.
"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_src = open(os.path.join(_HERE, "test_b70a_ca.py"), encoding="utf-8").read().split("\nphan_a()\ninstall()")[0]
exec(compile(_src, "test_b70a_ca_head", "exec"))   # noqa: S102 — chi doc file test cung thu muc

import app.ai.query_rewriter as qr  # noqa: E402


def da_chan(code, body):
    return (code == 200 and (body.get("intent") or {}).get("source") == "ca_chua_tach" and not MES)


def ca_ngay_chay_ra(code, body):
    """Co goi MES hoac tra bang cu / ngưỡng tren bang cu -> so ca ngay da di ra."""
    return bool(MES) or (body.get("intent") or {}).get("source") in ("nguong_gia_dinh", "chart")


def l1a():
    BANG_CU[:] = [{"line": "LA01", "oee_pct": 97.0}, {"line": "LB02", "oee_pct": 80.0}]
    for c in ("nếu target OEE 95% thì ca đêm line nào đạt", "đặt target OEE 95%, ca đêm line nào đạt?",
              "target OEE 95% ca 2 line nào đạt", "if OEE target is 95% which lines pass on night shift"):
        code, body = ask(c, None, saved=dict(SV, last_entity="oee"))
        check("L1a nguong + ca cu the phai chan %r (%s)" % (c, _mo_ta(code, body)), da_chan(code, body))
    BANG_CU[:] = [{"line": "LA01", "totalActualQty": SO_MES}, {"line": "LB02", "totalActualQty": 5150}]


def l1b():
    for c in ("dự báo sản lượng cuối ca đêm hôm nay", "dự báo cuối ca 2 line MO01", "dự báo sản lượng cuối ca ngày",
              "dự báo cuối ca đêm của line MO01", "dự báo cuối ca A line MO01"):
        code, body = ask(c, P("san_luong"))
        check("L1b du bao cuoi ca CO TEN ca phai chan %r (%s)" % (c, _mo_ta(code, body)), da_chan(code, body))
    # doi chung: du bao ca dang chay van qua
    code, body = ask("dự báo cuối ca hôm nay line MO01", P("san_luong"))
    check("L1b0 du bao ca dang chay khong chan (%s)" % _mo_ta(code, body),
          (body.get("intent") or {}).get("source") != "ca_chua_tach")


def l1c():
    real = qr.rewrite_query

    async def fake_rw(u, ctx, locale="vi", allow_local=True):
        return {"rewritten": "sản lượng ca đêm hôm qua line LB02", "is_followup": True, "kind": "data_query"}

    qr.rewrite_query = fake_rw
    try:
        for ten, sv in (("ctx_sl", SV), ("ctx_oee", dict(SV, last_entity="oee"))):
            code, body = ask("còn line LB02 thì sao", None, saved=sv)
            check("L1c rewriter them 'ca dem' (%s) phai chan (%s)" % (ten, _mo_ta(code, body)), da_chan(code, body))
    finally:
        qr.rewrite_query = real


def l1d():
    for c in ("sản lượng line MO01 từ 22h hôm qua đến 6h sáng nay", "output of line MO01 from 22:00 yesterday to 06:00 today",
              "sản lượng line MO01 từ 22 giờ tối qua tới 6 giờ sáng nay"):
        code, body = ask(c, P("san_luong"))
        check("L1d khung gio qua dem phai chan/chua ho tro, khong goi MES ra so ca ngay %r (%s)" % (c, _mo_ta(code, body)),
              code == 200 and not MES)


def l1e():
    for c in ("ca nào sản lượng cao nhất hôm qua", "ca nao nhieu loi nhat hom qua", "ca cuối hôm qua line MO01 sản lượng",
              "ca đầu hôm qua line MO01 sản lượng", "ca thứ 2 hôm qua line MO01 sản lượng", "ca đó thì sao",
              "ca kia thì sao", "ca hôm qua line MO01 sản lượng", "ca 8h tối hôm qua sản lượng line MO01",
              "야근 생산량 어제", "ca sản xuất đêm hôm qua line MO01"):
        check("L1e nhan biet ca: %r" % c, dau_hieu_ca.loai_ca(c) is not None)
        code, body = ask(c, P("san_luong"))
        check("L1e khong goi MES ra so ca ngay %r (%s)" % (c, _mo_ta(code, body)), not MES)


def l3():
    for c in ("sản lượng các line hôm qua", "tổng cả hai nhà máy tháng 9", "Cả 2 nhà máy hôm qua sản lượng",
              "sản lượng line CA01 hôm qua", "máy CAS01-110 dừng bao lâu hôm qua", "please shift the plan to next week",
              "2주간 평균 불량률", "조립 라인 생산량 어제", "cả ngày hôm qua line MO01 sản lượng", "cá nhân tôi hôm qua"):
        check("L3 khong phai ca: %r" % c, dau_hieu_ca.loai_ca(c) is None)
        code, body = ask(c, P("san_luong", ["line"]))
        check("L3 khong bi chan %r (%s)" % (c, _mo_ta(code, body)), (body.get("intent") or {}).get("source") != "ca_chua_tach")


install()
try:
    for fn in (l1a, l1b, l1c, l1d, l1e, l3):
        fn()
finally:
    restore()
print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
