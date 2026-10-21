# -*- coding: utf-8 -*-
"""B87 tester (S1t) — tang 7 so nhan ky trong cau tra loi voi from/to DA CHAY (kiem_so.kiem_ky + chan_so.xu_ly).

Cham theo QUYET DINH S1 (21/10): nhan ky trong cau tra loi HOP LE khi khoang cua nhan NAM TRONG [from, to] da chay
(nhan tuan "01/10–07/10" trong ky thang 10 la hop le); chi chan khi nhan ra NGOAI khoang da chay, hoac noi
"chưa kết thúc" / "cả tháng" sai voi from/to.

A. Nhan con NAM TRONG ky da chay (vi/en/ko, tuan/ngay/thang/quy, nhieu ky) -> khong gan co.
B. Ngay KHONG ghi nam ("25/10", "10월 25일", "October 25") nam trong ky da chay -> khong gan co.
C. Nhan / moc NGOAI ky (vi/en/ko, 25/10, 2026-10-25, "25 tháng 10", tuan/quy/thang chu, so sanh 2 ky) -> gan co.
D. "chưa kết thúc / still open / 진행 중 / 끝나지 않" khi ky da dong -> ky_mo_sai; ky con mo -> khong.
E. Cau hoi KHONG duoc lam giay phep cho nhan lech ky da chay (ky doc tu plan, khong tu cau hoi).
F. Cau tra loi khong phai du lieu (chat / hoi lai / khong co ky da chay) -> khong bi chan nham.
G. from/to thieu / hong / kieu la / long sau / vong -> khong vang, khong gan co gia.
H. chan_so.xu_ly (LLM gia): viet lai lam MOI nhan lech -> khong duoc lot; loi giua chung -> cau co dinh;
   co tat -> khong dung payload.
I. Khong regex moi doc CAU HOI: cac regex B87 chi chay tren cau tra loi (bat bang proxy); app/ chi doi kiem_so / chan_so.
J. NEN (chi in, khong tinh SAI): dinh dang bo doc thoi gian trung tam chua doc ("kỳ 25/10", "25-10-2026", "tháng mười").
K. Dot bien (ban sao cay trong tempfile.mkdtemp(), tien trinh con): moi dot bien phai lam MOI ca SAI so voi goc.

Chay: python tests/test_b87_tester.py (tu Backend). 0 Groq / MES / DB / Redis. B87T_CON=1 -> che do con (khong dot bien,
in JSON ten ca SAI).
"""
import asyncio
import copy
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.pop("KIEM_SO_CHAN", None)
CON = os.environ.get("B87T_CON") == "1"

from app.ai import chan_so, kiem_so, synthesis  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402

H = date(2026, 10, 21)
te.gio_vn.hom_nay = lambda: H

SAI_TEN = []
NEN = []
total = 0


def check(name, cond):
    global total
    total += 1
    if not cond:
        SAI_TEN.append(name)
        if not CON:
            print("SAI ", name)


def nen(name, cond):
    if not cond:
        NEN.append(name)
        if not CON:
            print("NEN ", name)


def d(s):
    return date.fromisoformat(s)


TUAN = [(d("2026-10-19"), d("2026-10-25"))]
T9 = [(d("2026-09-01"), d("2026-09-30"))]
T10 = [(d("2026-10-01"), d("2026-10-31"))]
Q3 = [(d("2026-07-01"), d("2026-09-30"))]
HOM_NAY_KY = [(H, H)]


def K(text, ky, q=None, nguon=None):
    return [x["loai"] for x in kiem_so.kiem_ky(text, ky, q, nguon, today=H)]


# ============================================================================ A. nhan con hop le (QUYET S1)
def phan_a():
    ca = [
        ("vi tuan con trong thang (co nam)", "Kỳ 01/10/2026 – 07/10/2026: 5 lỗi; kỳ 08/10/2026 – 14/10/2026: 3 lỗi.",
         T10),
        ("vi ngay con trong thang", "Kỳ 05/10/2026: 5 lỗi.", T10),
        ("vi ngay con trong tuan", "Kỳ 19/10/2026 có 8 lỗi.", TUAN),
        ("vi thang con trong quy", "Kỳ tháng 8/2026: 5 lỗi.", Q3),
        ("vi giai doan con", "Giai đoạn 10/10/2026 – 20/10/2026 có 7 lỗi.", T10),
        ("en sub-week trong thang", "For the period 2026-10-01 to 2026-10-07 there were 5 defects.", T10),
        ("en period ngay con", "Period: 2026-10-05 — 5 defects.", T10),
        ("ko 기간 tuan con", "기간: 2026-10-01 ~ 2026-10-07, 불량 5건", T10),
        ("ko 부터 tuan con", "2026-10-08부터 2026-10-14까지 기간 불량 3건", T10),
        ("so sanh 2 ky: nhan con moi ky", "Kỳ 01/09/2026 – 07/09/2026: 5 lỗi; kỳ 01/10/2026 – 07/10/2026: 8 lỗi.",
         T9 + T10),
        # #1874 theo QUYET S1: 25/10 nam trong 19..25/10; to=25/10 >= hom nay 21/10 nen "chưa kết thúc" dung
        ("#1874 theo quyet S1 (nhan trong ky, ky con mo)", "Tính đến 21/10/2026 (kỳ 25/10/2026, chưa kết thúc): 8 lỗi.",
         TUAN),
        # nhan trung ky / khoang du (phai van dung)
        ("vi nhan trung ky", "Kỳ 19/10/2026 – 25/10/2026 có 8 lỗi.", TUAN),
        ("vi quy trung", "Kỳ quý 3/2026: 5 lỗi.", Q3),
        ("vi thang trung", "Kỳ tháng 10/2026 (chưa kết thúc): 8 lỗi.", T10),
    ]
    for ten, text, ky in ca:
        kq = K(text, ky)
        check("A nhan con hop le: %s -> [] (%s)" % (ten, kq), kq == [])


# ============================================================================ B. ngay khong nam trong ky
def phan_b():
    ca = [
        ("vi 'đến hết ngày 25/10' ky tuan 19..25/10", "Dữ liệu sẽ cập nhật đến hết ngày 25/10.", TUAN),
        ("vi 'Ngày 25/10' ky thang 10", "Ngày 25/10 có 1 lỗi.", T10),
        ("vi 'Ngày 20/10' ky tuan", "Ngày 20/10 có 1 lỗi.", TUAN),
        ("vi khoang 19/10 – 25/10", "Tuần 19/10 – 25/10 có 8 lỗi.", TUAN),
        ("ko '10월 25일' ky tuan", "10월 25일 불량 1건", TUAN),
        ("en 'October 25' ky tuan", "On October 25 there was 1 defect.", TUAN),
    ]
    for ten, text, ky in ca:
        kq = K(text, ky)
        check("B ngay khong nam trong ky: %s -> [] (%s)" % (ten, kq), kq == [])


# ============================================================================ C. ngoai ky -> gan co
def phan_c():
    ca = [
        ("vi ky ngoai (thang 11)", "Kỳ 01/11/2026 – 07/11/2026: 5 lỗi.", T10),
        ("vi thang 9 khi chay tuan", "Tháng 9/2026 có 8 lỗi.", TUAN),
        ("vi '25 tháng 10 năm 2026' khi chay thang 9", "Ngày 25 tháng 10 năm 2026 có 5 lỗi.", T9),
        ("vi 2026-10-25 khi chay thang 9", "Kỳ 2026-10-25 có 5 lỗi.", T9),
        ("vi 25/10/2026 khi chay thang 9", "Ngày 25/10/2026 có 5 lỗi.", T9),
        ("vi 'cả tháng 10' khi chay tuan", "Cả tháng 10/2026 có 5 lỗi.", TUAN),
        ("vi quy 4 khi chay quy 3", "Kỳ quý 4/2026: 5 lỗi.", Q3),
        ("vi tuan truoc khi chay tuan nay", "Tuần trước có 5 lỗi.", TUAN),
        ("vi hom qua khi chay hom nay", "Hôm qua có 8 lỗi.", HOM_NAY_KY),
        ("en November khi chay thang 10", "Period: November 2026 — 5 defects.", T10),
        ("en 2026-10-25 khi chay thang 9", "On 2026-10-25 there were 5 defects.", T9),
        ("en last week", "Last week there were 8 defects.", TUAN),
        ("ko 기간 thang 11", "기간: 2026-11-01 ~ 2026-11-07, 불량 5건", T10),
        ("ko 지난주", "지난주 불량은 8건입니다.", TUAN),
        ("so sanh 2 ky: ky thu ba lech", "Tháng 8/2026: 5 lỗi; tháng 10/2026: 8 lỗi.", T9 + T10),
        ("so sanh 2 ky: nhan con lech ca hai", "Kỳ 01/08/2026 – 07/08/2026: 5 lỗi; kỳ 01/11/2026 – 07/11/2026: 8.",
         T9 + T10),
    ]
    for ten, text, ky in ca:
        kq = K(text, ky)
        check("C ngoai ky: %s -> co gan (%s)" % (ten, kq), len(kq) >= 1)
    # so sanh 2 ky dung ca hai -> khong
    check("C so sanh 2 ky dung ca hai -> []", K("Tháng 9/2026: 5 lỗi; tháng 10/2026: 8 lỗi.", T9 + T10) == [])
    kq = K("Kỳ 01/08/2026 – 07/08/2026: 5 lỗi; kỳ 01/11/2026 – 07/11/2026: 8.", T9 + T10)
    check("C so sanh: hai nhan lech -> hai muc (%s)" % kq, len(kq) == 2)


# ============================================================================ D. ky mo / dong
def phan_d():
    mo_sai = [
        ("vi", "Tháng 9/2026 (kỳ chưa kết thúc) có 5 lỗi.", T9),
        ("en", "September 2026: 8 defects; the period is still open.", T9),
        ("ko 진행 중", "2026년 9월 불량 8건, 기간 진행 중입니다.", T9),
        ("ko 끝나지 않", "2026년 9월 기간은 끝나지 않았습니다.", T9),
    ]
    for ten, text, ky in mo_sai:
        check("D ky da dong ma noi chua ket thuc %s -> ky_mo_sai" % ten, "ky_mo_sai" in K(text, ky))
    mo_dung = [
        ("vi tuan nay", "Tuần này (kỳ chưa kết thúc) có 8 lỗi.", TUAN),
        ("en", "This week (still open) there were 8 defects.", TUAN),
        ("ko", "이번 주 불량은 8건입니다 (기간 진행 중).", TUAN),
        ("vi thang 10", "Tháng 10/2026, kỳ chưa kết thúc: 8 lỗi.", T10),
        ("vi PO chua ket thuc", "PO-001 chưa kết thúc; tháng 9/2026 có 8 lỗi.", T9),
        ("en order not finished", "Order 123 is not finished; September 2026 had 8 defects.", T9),
    ]
    for ten, text, ky in mo_dung:
        check("D ky con mo / khong noi ky %s -> []" % ten, K(text, ky) == [])


# ============================================================================ E. cau hoi khong la giay phep
def phan_e():
    # ke hoach chay thang 10 (vd hieu nham); cau hoi noi thang 9; LLM ghi nhan thang 9 cho so lieu thang 10
    kq = K("Kỳ tháng 9/2026 có 5 lỗi.", T10, "sản lượng tháng 9")
    check("E cau hoi 'thang 9' khong duoc cho qua nhan thang 9 khi da chay thang 10 (%s)" % kq, len(kq) >= 1)
    kq = K("September 2026: 5 defects.", T10, "defects in September 2026")
    check("E en: cau hoi khong cho qua nhan lech (%s)" % kq, len(kq) >= 1)
    kq = K("기간: 2026년 9월, 불량 5건", T10, "2026년 9월 불량")
    check("E ko: cau hoi khong cho qua nhan lech (%s)" % kq, len(kq) >= 1)
    # cau hoi co nhan lech, cau tra loi sach -> khong (khong doc cau hoi de chan)
    check("E cau hoi lech, tra loi sach -> []", K("Tháng 10/2026 có 5 lỗi.", T10, "kỳ 25/10/2026 chưa kết thúc?") == [])


# ============================================================================ F. khong phai du lieu
def phan_f():
    for ten, text in [("hoi lai", "Bạn muốn xem kỳ nào: tháng 9 hay tháng 10/2026?"),
                      ("chat", "Kỳ 25/10/2026 là ngày nghỉ, chưa kết thúc kế hoạch."),
                      ("en", "Which period do you mean: September or October 2026?"),
                      ("ko", "어느 기간을 원하시나요? 2026년 9월 또는 10월?")]:
        for ky in (None, [], ()):
            check("F khong co ky da chay (%s, %r) -> []" % (ten, ky), K(text, ky) == [])
    check("F ky_chay mode chat -> []", kiem_so.ky_chay({"decision": {"mode": "chat"}}) == [])
    check("F ky_chay hoi lai khong from/to -> []",
          kiem_so.ky_chay({"decision": {"mode": "clarify", "missing": ["time"], "filters": {"factoryCode": "FAC01"}}})
          == [])


# ============================================================================ G. from/to hong
def phan_g():
    class Vong(dict):
        pass
    v = Vong()
    v["x"] = v
    v["from"], v["to"] = "2026-10-19", "2026-10-25"
    lst = []
    lst.append(lst)
    rac_payload = [
        None, 1, "x", [], {}, {"decision": 5}, {"decision": []}, {"decision": {"filters": None}},
        {"decision": {"filters": {"from": 20261019, "to": 20261025}}},
        {"decision": {"filters": {"from": "2026-13-45", "to": "2026-10-25"}}},
        {"decision": {"filters": {"from": "2026-10-19", "to": None}}},
        {"decision": {"filters": {"from": None, "to": "2026-10-25"}}},
        {"decision": {"filters": {"from": "", "to": ""}}},
        {"decision": {"filters": {"from": "19/10/2026", "to": "25/10/2026"}}},
        {"decision": {"filters": {"from": ["2026-10-19"], "to": {"x": 1}}}},
        {"decision": {"filters": {"from": "2026-10-25", "to": "2026-10-19"}}},
        {"decision": {"x": v}}, {"decision": lst}, {"decision": {"f": "\ud800", "from": "\ud800", "to": "x"}},
        {"decision": [{"from": "2026-10-%02d" % (i % 28 + 1), "to": "2026-10-28"} for i in range(5000)]},
    ]
    for p in rac_payload:
        try:
            r = kiem_so.ky_chay(p)
            ok = isinstance(r, list) and all(isinstance(a, date) and isinstance(b, date) and a <= b for a, b in r)
            check("G ky_chay rac %s -> list ngay hop le" % str(p)[:50], ok and len(r) <= kiem_so.MAX_KY_CHAY)
        except Exception as e:  # noqa: BLE001
            check("G ky_chay rac %s nem %s" % (str(p)[:50], type(e).__name__), False)
    check("G from/to la date object duoc doc", kiem_so.ky_chay(
        {"decision": {"filters": {"from": d("2026-10-19"), "to": d("2026-10-25")}}}) == TUAN)
    for ky in ("abc", [1, 2], [(1, 2)], [("2026-10-19", "2026-10-25")], [(d("2026-10-19"),)], {"a": 1},
               [(d("2026-10-25"), None)], [(None, d("2026-10-25"))], 42):
        try:
            r = kiem_so.kiem_ky("Kỳ 01/11/2026: 5 lỗi.", ky, today=H)
            check("G kiem_ky ky rac %r -> list" % (ky,), isinstance(r, list))
        except Exception as e:  # noqa: BLE001
            check("G kiem_ky ky rac %r nem %s" % (ky, type(e).__name__), False)
    for q in (123, ["x"], {"a": 1}, "\ud800", "tháng " * 3000):
        try:
            check("G cau hoi rac %r -> list" % str(q)[:15], isinstance(kiem_so.kiem_ky("Tháng 9/2026.", TUAN, q,
                                                                                        today=H), list))
        except Exception as e:  # noqa: BLE001
            check("G cau hoi rac nem %s" % type(e).__name__, False)
    for ng in (1, "x", {"rows": 5}, {"rows": [5, [None, 1]]}, {"van_ban": 7}, {"van_ban": [None, 3, "\ud800"]}):
        try:
            check("G nguon rac %r -> list" % str(ng)[:20], isinstance(kiem_so.kiem_ky("Tháng 9/2026.", TUAN, None, ng,
                                                                                       today=H), list))
        except Exception as e:  # noqa: BLE001
            check("G nguon rac nem %s" % type(e).__name__, False)


# ============================================================================ H. chan_so.xu_ly
BANG = [{"lineCode": "MO01", "symptom": "AH00004", "qty": 5}, {"lineCode": "MO01", "symptom": "MG00006", "qty": 3}]
QUYET = {"mode": "data", "entity": "defect", "filters": {"factoryCode": "FAC01", "from": "2026-10-01",
                                                         "to": "2026-10-31"}}


class GiaLLM:
    tra = None
    goi = []

    @staticmethod
    async def chat(messages, max_tokens=None):
        GiaLLM.goi.append(copy.deepcopy(messages))
        if isinstance(GiaLLM.tra, BaseException):
            raise GiaLLM.tra
        return GiaLLM.tra


synthesis._groq_chat = GiaLLM.chat


def _chay(text, tra=None, llm=True, co="1", quyet=QUYET, locale="vi", q="lỗi tháng 10?"):
    if co is None:
        os.environ.pop("KIEM_SO_CHAN", None)
    else:
        os.environ["KIEM_SO_CHAN"] = co
    GiaLLM.tra, GiaLLM.goi = tra, []

    async def _f():
        kiem_so.begin()
        if llm:
            kiem_so.danh_dau_llm()
        p = {"chat_text": text, "planner_result": {"data": copy.deepcopy(BANG)}, "intent": {"source": "x"}}
        if quyet is not None:
            p["decision"] = copy.deepcopy(quyet)
        rec = await chan_so.xu_ly(p, q, locale)
        return rec, p

    try:
        return asyncio.run(_f()) + (GiaLLM.goi,)
    finally:
        os.environ.pop("KIEM_SO_CHAN", None)


def phan_h():
    # nhan con hop le qua duong chan: giu nguyen, 0 goi LLM
    t = "Kỳ 01/10/2026 – 07/10/2026: 5 lỗi; kỳ 08/10/2026 – 14/10/2026: 3 lỗi."
    rec, p, goi = _chay(t, tra="x")
    check("H nhan con hop le -> giu, 0 goi LLM (%s)" % (rec or {}).get("hanh_dong"),
          rec and rec["hanh_dong"] == "giu" and p["chat_text"] == t and not goi)
    # chi so la (nhan dung), viet lai sua so nhung THEM nhan lech -> khong duoc lot
    rec, p, goi = _chay("Tháng 10/2026 MO01 có **9 lỗi**.", tra="Tháng 9/2026 MO01 có **8 lỗi**.")
    check("H viet lai them nhan lech moi -> khong lot (chat_text=%r)" % p["chat_text"][:60],
          "9/2026" not in p["chat_text"])
    # nhan lech -> viet lai van lech (khac) -> cau mau, khong chua nhan lech
    rec, p, goi = _chay("Kỳ tháng 11/2026: 8 lỗi.", tra="Kỳ tháng 12/2026: 8 lỗi.")
    check("H viet lai van lech -> cau mau/co dinh, khong con nhan (%r)" % p["chat_text"][:60],
          rec["hanh_dong"] in ("cau_mau", "cau_co_dinh") and "11/2026" not in p["chat_text"]
          and "12/2026" not in p["chat_text"])
    check("H cau mau thay the khong co nhan lech", K(p["chat_text"], T10) == [])
    # en / ko
    for loc, text in (("en", "Period: November 2026 — 8 defects."), ("ko", "기간: 2026-11-01 ~ 2026-11-07, 불량 8건")):
        rec, p, goi = _chay(text, tra=RuntimeError("groq"), locale=loc)
        check("H %s nhan lech + Groq loi -> khong con nhan" % loc,
              rec["hanh_dong"] in ("cau_mau", "cau_co_dinh") and "November" not in p["chat_text"]
              and "2026-11" not in p["chat_text"])
    # loi giua chung chi co nhan lech -> cau co dinh
    goc = chan_so._du_lieu_prompt

    def _no(*a, **k):
        raise RuntimeError("x")
    chan_so._du_lieu_prompt = _no
    try:
        rec, p, goi = _chay("Kỳ tháng 11/2026: 8 lỗi.", tra="x")
    finally:
        chan_so._du_lieu_prompt = goc
    check("H loi giua chung (chi nhan lech) -> cau co dinh (%s)" % rec.get("hanh_dong"),
          rec.get("hanh_dong") == "cau_co_dinh" and "11/2026" not in p["chat_text"])
    # co tat -> None, payload khong doi
    for co in (None, "0", "no", " "):
        rec, p, goi = _chay("Kỳ tháng 11/2026: 8 lỗi.", tra="x", co=co)
        check("H co tat %r -> None, khong doi" % co, rec is None and p["chat_text"] == "Kỳ tháng 11/2026: 8 lỗi."
              and not goi)
    # cau tra loi khong phai du lieu (khong co ky da chay) -> giu
    for quyet in ({"mode": "chat"}, None, {"mode": "data", "filters": {"from": "x", "to": "y"}}):
        rec, p, goi = _chay("Bạn muốn xem kỳ nào: tháng 9 hay tháng 11/2026? Kỳ chưa kết thúc.", tra="x", quyet=quyet)
        check("H khong co ky da chay %r -> giu, 0 goi" % (quyet,), rec["hanh_dong"] == "giu" and not goi)
    # payload rac khong vang
    for pl in (None, 1, {"chat_text": None}, {"chat_text": "Kỳ 01/11/2026", "decision": "x"}):
        os.environ["KIEM_SO_CHAN"] = "1"
        try:
            r = asyncio.run(chan_so.xu_ly(pl, None, None))
            check("H payload rac %r khong vang" % str(pl)[:30], isinstance(r, dict))
        except Exception as e:  # noqa: BLE001
            check("H payload rac %r nem %s" % (str(pl)[:30], type(e).__name__), False)
        finally:
            os.environ.pop("KIEM_SO_CHAN", None)


# ============================================================================ I. khong regex moi doc cau hoi
class _Proxy:
    def __init__(self, goc, so):
        self.goc, self.so = goc, so

    def _ghi(self, s):
        self.so.append(s if isinstance(s, str) else "")

    def search(self, s, *a):
        self._ghi(s)
        return self.goc.search(s, *a)

    def match(self, s, *a):
        self._ghi(s)
        return self.goc.match(s, *a)

    def finditer(self, s, *a):
        self._ghi(s)
        return self.goc.finditer(s, *a)

    def fullmatch(self, s, *a):
        self._ghi(s)
        return self.goc.fullmatch(s, *a)

    def sub(self, r, s, *a):
        self._ghi(s)
        return self.goc.sub(r, s, *a)


def phan_i():
    ten = [k for k, v in vars(kiem_so).items() if k.startswith("_KY_") and isinstance(v, re.Pattern)]
    check("I co regex B87 de kiem (%s)" % ten, len(ten) >= 3)
    so = []
    goc = {k: getattr(kiem_so, k) for k in ten}
    try:
        for k in ten:
            setattr(kiem_so, k, _Proxy(goc[k], so))
        moc = "zqxmarker kỳ 25/10/2026 chưa kết thúc period 기간 진행 중"
        kiem_so.kiem_ky("Tháng 10/2026 có 5 lỗi.", T10, moc, {"van_ban": [], "rows": []}, today=H)
        check("I regex B87 khong chay tren cau hoi", so and not any("zqxmarker" in s for s in so))
    finally:
        for k in ten:
            setattr(kiem_so, k, goc[k])
    # app/: B87 chi doi kiem_so.py + chan_so.py (khong vá hieu cau / planner / time_expressions)
    try:
        r = subprocess.run(["git", "-C", BACKEND, "diff", "--name-only", "727b16a", "e3772e5", "--", "app"],
                           capture_output=True, text=True, timeout=30)
        doi = sorted(x for x in r.stdout.split() if x)
        if r.returncode == 0 and doi:
            check("I app/ chi doi kiem_so + chan_so (%s)" % doi,
                  doi == ["Backend/app/ai/chan_so.py", "Backend/app/ai/kiem_so.py"])
    except Exception:  # noqa: BLE001 — ban sao khong co git (dot bien) -> bo qua
        pass


# ============================================================================ J. NEN: dinh dang bo doc trung tam chua doc
def phan_j():
    nen("J 'Kỳ 25/10' (khong nam) khi chay thang 9 -> gan co", len(K("Kỳ 25/10 có 5 lỗi.", T9)) >= 1)
    nen("J 'Kỳ 25-10-2026' khi chay thang 9 -> gan co", len(K("Kỳ 25-10-2026 có 5 lỗi.", T9)) >= 1)
    nen("J 'Kỳ tháng mười 2026' khi chay thang 9 -> gan co", len(K("Kỳ tháng mười 2026: 5 lỗi.", T9)) >= 1)
    nen("J 'Kỳ 01/11–07/11' (khong nam) khi chay thang 10 -> gan co", len(K("Kỳ 01/11–07/11: 5 lỗi.", T10)) >= 1)
    nen("J en 'Nov 1 – Nov 7, 2026' khi chay thang 10 -> gan co", len(K("Period Nov 1 – Nov 7, 2026: 5.", T10)) >= 1)


# ============================================================================ K. dot bien
DOT_BIEN = [
    ("kiem_so", "1 kiem_ky luon []", "        ds = [(a, b) for a, b in (ky or []) if a and b and a <= b][:MAX_KY_CHAY]",
     "        ds = []"),
    ("kiem_so", "2 bo nhan_ky", '_them_lech(x, "nhan_ky")', "None"),
    ("kiem_so", "3 bo ngoai_ky", '_them_lech(x, "ngoai_ky")', "None"),
    ("kiem_so", "4 ky_mo_sai khong xet ky da dong", "if m and all(b < today for _a, b in ds):", "if m:"),
    ("kiem_so", "5 ky_chay doc sai khoa", '_duyet_ky(p.get("decision"), 0)', '_duyet_ky(p.get("khong_co"), 0)'),
    ("kiem_so", "6 ky_chay chap nhan from > to", "if a and b and a <= b and (a, b) not in out:",
     "if a and b and (a, b) not in out:"),
    # s1t2: moc cu ("if ky_lech: con_ky") het ton tai vi S3 (e3772e5) gio LUON kiem ky sau viet lai -> doi moc,
    # y nghia giu (bo kiem lai ky ban viet lai)
    ("chan_so", "7 bo kiem lai ky sau viet lai", "            con_ky = kiem_so.kiem_ky(moi, ky, q, n)\n",
     "            con_ky = []\n"),
    ("chan_so", "8 chi chan khi co so la", "if not so_la and not ky_lech:", "if not so_la:"),
    ("chan_so", "9 except khong xet ky_lech_truoc", 'rec.get("so_la_truoc") or rec.get("ky_lech_truoc")',
     'rec.get("so_la_truoc")'),
]


def _chay_con(root):
    env = dict(os.environ, B87T_CON="1", PYTHONDONTWRITEBYTECODE="1")
    env.pop("KIEM_SO_CHAN", None)
    r = subprocess.run([sys.executable, os.path.join(root, "tests", "test_b87_tester.py")], cwd=root, env=env,
                       capture_output=True, text=True, timeout=600)
    for dong in reversed(r.stdout.splitlines()):
        if dong.startswith("{"):
            return set(json.loads(dong)["sai"])
    return None


def phan_k():
    tmp = tempfile.mkdtemp(prefix="b87t_")
    try:
        root = os.path.join(tmp, "Backend")
        shutil.copytree(BACKEND, root, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache",
                                                                      "node_modules", "logs", "data", "_data"))
        goc_sai = _chay_con(root)
        check("K ban sao goc chay duoc", goc_sai is not None)
        if goc_sai is None:
            return
        for mod, ten, cu, moi in DOT_BIEN:
            f = os.path.join(root, "app", "ai", mod + ".py")
            with open(f, encoding="utf-8") as fh:
                src = fh.read()
            if src.count(cu) != 1:
                check("K dot bien %s: moc khong duy nhat (%d)" % (ten, src.count(cu)), False)
                continue
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(src.replace(cu, moi))
            try:
                sai = _chay_con(root)
            finally:
                with open(f, "w", encoding="utf-8") as fh:
                    fh.write(src)
            moi_sai = (sai or set()) - goc_sai
            check("K dot bien %s bi bat (%d ca SAI moi)" % (ten, len(moi_sai)), sai is not None and len(moi_sai) > 0)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)  # chi thu muc mkdtemp cua chinh test nay


if __name__ == "__main__":
    for f in (phan_a, phan_b, phan_c, phan_d, phan_e, phan_f, phan_g, phan_h, phan_i, phan_j):
        f()
    if CON:
        print(json.dumps({"sai": SAI_TEN}, ensure_ascii=False))
        sys.exit(0)
    n_goc = len(SAI_TEN)
    phan_k()
    print("NEN: %d" % len(NEN))
    print("%s — %d loi / %d ca (truoc dot bien %d SAI)" % ("DAT" if not SAI_TEN else "HONG", len(SAI_TEN), total,
                                                            n_goc))
    sys.exit(1 if SAI_TEN else 0)
