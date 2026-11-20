# -*- coding: utf-8 -*-
"""B70a tester vong 2 — ca pha MOI (sau e422d77). Dung lai khung gia cua test_b70a_ca.py.

Lop loi:
  R1  LUI: cau truy vet / thuoc tinh "may nao, ca nao" (lo X, serial, lenh PO chay ca nao) KHONG neu MOT ca cu the
      -> khong duoc chan "ca_chua_tach" (QA-01 cua eval lop D: dap an dung la "chua co du lieu serial").
  R2  reconcile giu chieu shift chi cho cau thuc su "theo ca"; cau khac dung tro (khong doi hanh vi cu).
  R3  khung gio MOT dau co don vi ("7-9h", "7 den 9 gio", "7:30~9", "7-9am", hai moc co ngay) khong duoc ra so ca ngay.
  R4  khung gio trong ngay khong bi chan nham khi khong phai khung gio.
Chay: python tests/test_b70a_tester2.py (tu Backend). Khong goi Groq / MES / Redis / DB that.
"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_src = open(os.path.join(_HERE, "test_b70a_ca.py"), encoding="utf-8").read().split("\nphan_a()\ninstall()")[0]
exec(compile(_src, "test_b70a_ca_head", "exec"))   # noqa: S102 — chi doc file test cung thu muc


def src(body):
    return (body.get("intent") or {}).get("source")


def r1():
    TRUY_VET = (
        "Con hàng khách trả về hôm 20/08/2026 dùng lô vật tư nào, chạy máy nào, ca nào?",
        "Con hàng serial SN123 dùng lô vật tư nào, chạy máy nào, ca nào, ai trực?",
        "lô LOT9 sản xuất ở máy nào, ca nào?",
        "which machine and which shift produced lot LOT9?",
    )
    for c in TRUY_VET:
        code, body = ask(c, P("san_luong"))
        check("R1 truy vet 'ca nao' khong chan ca_chua_tach %r (%s)" % (c, _mo_ta(code, body)),
              code == 200 and src(body) != "ca_chua_tach")
        check("R1b cong ly do khong chan %r" % c,
              appmod._ly_do_chan_ca([c, c, None], P("san_luong"), {}, None) in (None,))
    # doi chung: so sanh giua cac ca van phai chan khi ke hoach khong co chieu shift
    for c in ("ca nào sản lượng cao nhất hôm qua", "ca nào lỗi nhiều nhất tháng 9"):
        code, body = ask(c, P("san_luong", ["line"]))
        check("R1c so sanh giua cac ca khong shift van chan %r (%s)" % (c, _mo_ta(code, body)), src(body) == "ca_chua_tach")


def r2():
    plan = {"kind": "data", "tool": "san_luong", "args": {"group_by": ["shift", "line"]}}
    for c, giu in (("sản lượng theo ca hôm qua", True), ("sản lượng từng ca hôm qua", True), ("교대별 생산량 어제", True),
                   ("output by shift yesterday", True), ("sản lượng các ca hôm qua", True)):
        # retired 1B: 3 checks (shift dropped for "sản lượng hôm qua line MO01", "sản lượng hôm qua", "sản lượng tháng 9
        # theo line"); 1B.5 removed the text-based override, the LLM's dimension (inside the tool's closed set) stands.
        out = ts.reconcile_with_text(json.loads(json.dumps(plan)), c, {})
        gb = (out.get("args") or {}).get("group_by") or []
        check("R2 reconcile %r giu shift=%s (gb=%s)" % (c, giu, gb), ("shift" in gb) == giu)
    # 1B.5 (tool_selector.py:3061-3072): the LLM's dimensions stand, cut to at most 2;
    # the old text-based override that dropped a day dimension is retired.
    plan2 = {"kind": "data", "tool": "san_luong", "args": {"group_by": ["shift", "day", "line"]}}
    out = ts.reconcile_with_text(plan2, "sản lượng theo ca hôm qua", {})
    check("R2b chieu ngay LLM them van duoc giu, cat toi da 2 (%s)" % out["args"]["group_by"],
          out["args"]["group_by"] == ["shift", "day"])


def r3():
    CAU = ("sản lượng line MO01 7-9h sáng nay", "sản lượng line MO01 từ 7 đến 9 giờ sáng nay",
           "sản lượng line MO01 7:30~9 hôm nay", "output of line MO01 7-9am today",
           "sản lượng line MO01 từ 7h ngày 15/10/2026 đến 9h ngày 16/10/2026",
           "sản lượng line MO01 từ 7h hôm qua đến 9 giờ hôm nay", "sản lượng line MO01 7h-9h hôm nay")
    for c in CAU:
        code, body = ask(c, P("san_luong"))
        check("R3 khung gio phai abstain/chan, khong goi MES %r (%s)" % (c, _mo_ta(code, body)), code == 200 and not MES)


def r4():
    for c in ("sản lượng line MO01 từ 15/10 đến 20/10/2026", "sản lượng line MO01 tháng 8 đến tháng 9/2026",
              "sản lượng line MO01 trong 24h qua", "sản lượng line MO01 7 ngày qua", "sản lượng line MO01 hôm qua"):
        check("R4 khong phai khung gio %r" % c, not dau_hieu_ca.co_khung_gio(c))
        code, body = ask(c, P("san_luong"))
        check("R4 khong bi chan ca/khung gio %r (%s)" % (c, _mo_ta(code, body)),
              src(body) not in ("ca_chua_tach", "chua_co_cong_cu"))


install()
try:
    for fn in (r1, r2, r3, r4):
        fn()
finally:
    restore()
print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)
