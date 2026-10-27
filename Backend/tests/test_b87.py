# -*- coding: utf-8 -*-
"""B87 — tang 7 so nhan ky trong cau tra loi voi from/to DA CHAY (kiem_so.kiem_ky + chan_so.xu_ly).

Ca goc #1874: lan chay tuan 19..25/10/2026, LLM viet "(kỳ 25/10/2026, chưa kết thúc)".
A. kiem_ky vi / en / ko: nhan dung (trung ky / ky cat toi hom nay / khoang "A – B" / tuong doi) -> khong co;
   nhan lech (#1874, thang, ngay le) -> nhan_ky; moc ngoai ky -> ngoai_ky; khong nhan / khong ky da chay -> [];
   ky chua ket thuc (ky mo dung / noi mo khi ky da dong / "PO chưa kết thúc"); nhieu ky; ngay co trong nguon.
B. ky_chay doc tu payload["decision"] (filters / args / time_range / long nhau), bo rac (from > to, khong phai ngay).
C. chan_so.xu_ly (LLM gia, 0 Groq): co tat -> None + payload giong; LLM viet + lech -> viet lai co noi ky da chay;
   viet lai sach -> dung; van lech -> cau mau; cau tat dinh -> chi log; khong lech -> prompt cu giong tung byte.
D. kiem_so.ban_ghi: "ky_lech" chi co khi lech.
E. Dot bien (monkeypatch trong tien trinh): moi dot bien phai lam it nhat mot ca SAI.

Chay: python tests/test_b87.py   (tu thu muc Backend). Khong goi Groq / MES / Redis / DB.
"""
import asyncio
import copy
import io
import json
import os
import re
import sys
import time
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.pop("KIEM_SO_CHAN", None)

from app.ai import chan_so, kiem_so, synthesis  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402

HOM_NAY = date(2026, 10, 21)
te.gio_vn.hom_nay = lambda: HOM_NAY

fails = 0
total = 0
IM = [False]


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        if not IM[0]:
            print("SAI ", name)


TUAN = [(date(2026, 10, 19), date(2026, 10, 25))]
THANG9 = [(date(2026, 9, 1), date(2026, 9, 30))]
HOM_NAY_KY = [(HOM_NAY, HOM_NAY)]
CA_1874 = ("Tính đến **13:26 ngày 21/10/2026** (kỳ 25/10/2026, chưa kết thúc), trên dây chuyền **MO01** tại nhà máy "
           "**TMS** đã ghi nhận **8 lỗi**. Đây là tổng số lỗi đến hiện tại; dữ liệu sẽ tiếp tục cập nhật cho đến khi "
           "kỳ kết thúc vào ngày 25/10/2026.")
# Quyet S1 (BAI 39 SUA): #1874 la nhan con NAM TRONG ky da chay -> hop le. Ca lech de thu duong chan: nhan 26/10 (ngoai)
CA_LECH = CA_1874.replace("(kỳ 25/10/2026, chưa kết thúc)", "(kỳ 26/10/2026, chưa kết thúc)")


def _loai(text, ky, **kw):
    return [x["loai"] for x in kiem_so.kiem_ky(text, ky, today=HOM_NAY, **kw)]


# ============================================================================ A. kiem_ky
DUNG = [
    # (ten, text, ky)
    ("vi khoang du", "Tuần này (kỳ 19/10/2026 – 25/10/2026, chưa kết thúc): 8 lỗi.", TUAN),
    ("vi khoang cat toi hom nay", "Kỳ 19/10/2026 – 21/10/2026 có 8 lỗi.", TUAN),
    ("vi ky tuong doi", "Kỳ tuần này có 8 lỗi.", TUAN),
    ("vi tinh den hom nay + ket thuc 25/10", CA_1874.replace("(kỳ 25/10/2026, chưa kết thúc)", "(tuần này)"), TUAN),
    ("vi ngay trong ky", "Ngày 20/10/2026 có 1 lỗi, hôm qua là ngày nhiều lỗi nhất.", TUAN),
    ("vi den 06:00 ngay SX ke tiep", "Kỳ 20/10/2026: 1 lỗi (ngày sản xuất kéo tới 06:00 ngày 21/10/2026).",
     [(date(2026, 10, 20), date(2026, 10, 20))]),
    ("vi hom nay", "Hôm nay (kỳ 21/10/2026, chưa kết thúc) có 3 lỗi.", HOM_NAY_KY),
    ("vi tu..den", "Giai đoạn từ 19/10/2026 đến 25/10/2026 có 8 lỗi.", TUAN),
    ("vi markdown dam", "**Kỳ:** **19/10/2026 – 25/10/2026** · 8 lỗi", TUAN),
    ("en khoang to", "For the period 2026-10-19 to 2026-10-25 there were 8 defects.", TUAN),
    ("en this week", "This week (still open) there were 8 defects.", TUAN),
    ("en as of today", "As of October 21, 2026 there were 8 defects this week.", TUAN),
    ("ko khoang ~", "기간: 2026-10-19 ~ 2026-10-25, 불량 8건", TUAN),
    ("ko 부터", "2026-10-19부터 2026-10-25까지 기간 불량 8건", TUAN),
    ("ko khoang ~ roi 기간", "2026-10-19 ~ 2026-10-25 기간 불량 8건", TUAN),
    ("ko 이번 주", "이번 주 불량은 8건입니다 (기간 진행 중).", TUAN),
    # Quyet S1 (BAI 39 SUA): nhan con nam trong ky hop le ke ca chua bat dau
    ("#1874", CA_1874, TUAN),
    ("vi ky con chua bat dau", "Kỳ 23/10/2026 – 25/10/2026 có 8 lỗi.", TUAN),
    ("en period con", "For the period 2026-10-25 there were 8 defects.", TUAN),
    ("ko 기간 con", "기간: 2026-10-25, 불량 8건", TUAN),
    # tester B87: ngay khong nam doc theo nam cua ky da chay
    ("vi ngay khong nam", "Ngày 25/10 có 1 lỗi.", TUAN),
    ("vi thang dong", "Tháng 9/2026 (kỳ 01/09/2026 – 30/09/2026) có 8 lỗi.", THANG9),
    # Quyet S1 21/10: nhan ky con nam trong ky da chay, da bat dau -> hop le
    ("vi ky con mot ngay da qua", "Kỳ 19/10/2026 có 8 lỗi.", TUAN),
    ("vi ky con tuan trong thang", "Kỳ 01/10/2026 – 07/10/2026: 5 lỗi; kỳ 08/10/2026 – 14/10/2026: 3 lỗi.",
     [(date(2026, 10, 1), date(2026, 10, 31))]),
    ("vi ky con dang mo chua ket thuc", "Kỳ 15/10/2026 – 21/10/2026, chưa kết thúc: 8 lỗi.",
     [(date(2026, 10, 1), date(2026, 10, 31))]),
    ("en sub-period", "Period 2026-10-08 to 2026-10-14: 3 defects.", [(date(2026, 10, 1), date(2026, 10, 31))]),
    ("ko 하위 기간", "기간: 2026-10-08 ~ 2026-10-14, 불량 3건", [(date(2026, 10, 1), date(2026, 10, 31))]),
    ("khong nhan ky", "Có 8 lỗi trên MO01, nhiều nhất là AH00004.", TUAN),
    ("ngay co trong nguon", "PO giao ngày 30/10/2026 còn thiếu 8 cái.", TUAN),
    ("khoang co trong ghi chu", "Không nêu mốc nên lấy tháng này (01/10/2026 – 21/10/2026): 8 lỗi.", TUAN),
    ("PO chua ket thuc, ky da dong", "PO PO-001 chưa kết thúc; tháng 9/2026 có 8 lỗi.", THANG9),
]
LECH = [
    # (ten, text, ky, loai mong doi co trong ket qua)
    ("nhan ngoai ky 26/10", CA_LECH, TUAN, "nhan_ky"),
    ("vi ky thang thay vi tuan", "Kỳ tháng 10/2026: 8 lỗi.", TUAN, "nhan_ky"),
    ("vi ky con lech ra ngoai", "Kỳ 23/10/2026 – 27/10/2026 có 8 lỗi.", TUAN, "nhan_ky"),
    ("vi ky con ngoai thang", "Kỳ tháng 10 (tuần 29/09/2026 – 05/10/2026): 8 lỗi.",
     [(date(2026, 10, 1), date(2026, 10, 21))], "nhan_ky"),
    ("vi ky con da qua noi chua ket thuc", "Kỳ 01/10/2026 – 07/10/2026, chưa kết thúc: 8 lỗi.",
     [(date(2026, 10, 1), date(2026, 10, 31))], "ky_mo_sai"),
    ("vi ca thang khi chay tuan", "Cả tháng 10/2026 có 8 lỗi.", TUAN, "ngoai_ky"),
    ("vi ky ngay khac", "Giai đoạn 22/10/2026 có 8 lỗi.", HOM_NAY_KY, "nhan_ky"),
    ("vi moc ngoai ky", "Tháng 9/2026 có 8 lỗi.", TUAN, "ngoai_ky"),
    ("vi hom qua khi chay hom nay", "Hôm qua có 8 lỗi.", HOM_NAY_KY, "ngoai_ky"),
    ("vi ngay ngoai ky", "Ngày 05/10/2026 có 8 lỗi.", TUAN, "ngoai_ky"),
    ("en period lech", "For the period 2026-10-26 there were 8 defects.", TUAN, "nhan_ky"),
    ("en last week", "Last week there were 8 defects.", TUAN, "ngoai_ky"),
    ("en month label", "Period: October 2026 — 8 defects.", TUAN, "nhan_ky"),
    ("ko 기간 lech", "기간: 2026-10-26, 불량 8건", TUAN, "nhan_ky"),
    ("ko 지난주", "지난주 불량은 8건입니다.", TUAN, "ngoai_ky"),
    ("vi noi ky mo khi ky da dong", "Tháng 9/2026: 8 lỗi. Kỳ này chưa kết thúc, số còn tăng.", THANG9, "ky_mo_sai"),
    ("en still open khi ky da dong", "September 2026: 8 defects; the period is still open.", THANG9, "ky_mo_sai"),
    ("ko 진행 중 khi ky da dong", "2026년 9월 불량 8건, 기간 진행 중입니다.", THANG9, "ky_mo_sai"),
]
NGUON = {"rows": [[{"po": "PO-001", "due": "2026-10-30", "thieu": 8}]],
         "van_ban": ["ℹ️ Câu hỏi không nêu mốc thời gian nên mình lấy tháng này (2026-10-01 → 2026-10-21)."],
         "nhan_dinh": []}
NGUON_BANG = {"rows": NGUON["rows"], "van_ban": [], "nhan_dinh": []}


def phan_a():
    for ten, text, ky in DUNG:
        kq = kiem_so.kiem_ky(text, ky, None, NGUON, today=HOM_NAY)
        check("A dung %s -> [] (%s)" % (ten, kq), kq == [])
    for ten, text, ky, loai in LECH:
        ls = _loai(text, ky, nguon=NGUON_BANG)
        check("A lech %s -> %s (%s)" % (ten, loai, ls), loai in ls)
    # gop "A – B": ca khoang 20–27/10 la MOT nhan lech (nhan_ky); khong gop thi 20/10 lot, 27/10 thanh moc ngoai_ky
    for t in ("Kỳ 2026-10-20 ~ 2026-10-27: 8 lỗi.", "Period 2026-10-20 to 2026-10-27: 8 defects.",
              "기간: 2026-10-20 ~ 2026-10-27, 불량 8건"):
        check("A gop khoang %r -> dung ['nhan_ky']" % t, _loai(t, TUAN) == ["nhan_ky"])
    kq = kiem_so.kiem_ky(CA_LECH, TUAN, today=HOM_NAY)
    check("A nhan 26/10: dung mot nhan lech, gia tri 26/10/2026",
          len(kq) == 1 and kq[0]["gia_tri"] == "26/10/2026" and "kỳ 26/10/2026" in kq[0]["doan"])
    # khong co ky da chay -> khong kiem
    for ky in (None, [], [(None, None)], [(date(2026, 10, 25), date(2026, 10, 19))]):
        check("A khong ky da chay %r -> []" % (ky,), kiem_so.kiem_ky(CA_1874, ky, today=HOM_NAY) == [])
    # nhieu ky (so sanh): nhan cua tung ky dung, ky thu ba lech
    hai = TUAN + [(date(2026, 10, 12), date(2026, 10, 18))]
    check("A nhieu ky: hai nhan dung",
          _loai("Kỳ 19/10/2026 – 25/10/2026: 8 lỗi; kỳ 12/10/2026 – 18/10/2026: 5 lỗi.", hai) == [])
    check("A nhieu ky: ky thu ba lech",
          _loai("Kỳ 19/10/2026 – 25/10/2026: 8 lỗi; kỳ 28/09/2026 – 04/10/2026: 5 lỗi.", hai) == ["nhan_ky"])
    check("A nhieu ky: tuan truoc la mot ky da chay", _loai("Tuần trước có 5 lỗi, tuần này 8.", hai) == [])
    check("A ghi chu noi thang nay -> nhan thang 10 co nguon",
          kiem_so.kiem_ky("Kỳ tháng 10/2026: 8 lỗi.", TUAN, None, NGUON, today=HOM_NAY) == [])
    # cau hoi noi ky -> nhac lai ky cua cau hoi khong tinh lech
    # tester B87: ky chi lay tu plan — cau hoi "tháng 9" khong cho qua moc thang 9 khi da chay tuan thang 10
    check("A ky co trong cau hoi KHONG cho qua", "ngoai_ky" in _loai("Tháng 9/2026 có 8 lỗi.", TUAN,
                                                                    cau_hoi="so với tháng 9/2026?"))
    # rac
    for x in (None, "", "   ", 123, ["kỳ 25/10/2026"], "\ud800 kỳ 25/10/2026", "kỳ " * 5000):
        try:
            kq = kiem_so.kiem_ky(x, TUAN, today=HOM_NAY)
            check("A rac %r khong nem loi" % (str(x)[:20],), isinstance(kq, list))
        except Exception as e:  # noqa: BLE001
            check("A rac %r nem %s" % (str(x)[:20], type(e).__name__), False)
    dai = ("Có 8 lỗi trên MO01. " * 950) + "(kỳ 26/10/2026)"
    t0 = time.process_time()
    kq = kiem_so.kiem_ky(dai, TUAN, None, NGUON_BANG, today=HOM_NAY)
    check("A 20k ky tu < 2 s (%.2f s)" % (time.process_time() - t0), time.process_time() - t0 < 2)
    check("A 20k ky tu van bat nhan cuoi", [x["loai"] for x in kq] == ["nhan_ky"])
    check("A tran so muc tra ve", len(kiem_so.kiem_ky("Tháng 9/2026. " * 40, TUAN, today=HOM_NAY))
          <= kiem_so.MAX_SO_LA_LOG)


# ============================================================================ B. ky_chay
def phan_b():
    d = lambda s: date.fromisoformat(s)  # noqa: E731
    check("B filters", kiem_so.ky_chay({"decision": {"filters": {"from": "2026-10-19", "to": "2026-10-25"}}})
          == [(d("2026-10-19"), d("2026-10-25"))])
    check("B args + time_range + trung bo",
          kiem_so.ky_chay({"decision": {"args": {"from": "2026-10-19T00:00:00", "to": "2026-10-25"},
                                        "params": {"time_range": {"from": "2026-10-19", "to": "2026-10-25"}},
                                        "so_sanh": [{"from": "2026-10-12", "to": "2026-10-18"}]}})
          == [(d("2026-10-19"), d("2026-10-25")), (d("2026-10-12"), d("2026-10-18"))])
    for rac in (None, {}, {"decision": None}, {"decision": "x"}, {"decision": {"filters": {"from": "x", "to": "y"}}},
                {"decision": {"filters": {"from": "2026-10-25", "to": "2026-10-19"}}},
                {"decision": {"filters": {"from": "2026-10-19"}}}, [1, 2],
                {"planner_result": {"from": "2026-10-19", "to": "2026-10-25"}}):
        check("B rac %r -> []" % (str(rac)[:40],), kiem_so.ky_chay(rac) == [])
    sau = {"from": "2026-10-19", "to": "2026-10-25"}
    for _ in range(10):
        sau = {"x": sau}
    check("B long qua sau -> bo", kiem_so.ky_chay({"decision": sau}) == [])


# ============================================================================ C. chan_so.xu_ly
BANG = [{"lineCode": "MO01", "symptom": "AH00004", "qty": 5}, {"lineCode": "MO01", "symptom": "MG00006", "qty": 2},
        {"lineCode": "MO01", "symptom": "MH00013", "qty": 1}]
QUYET = {"mode": "data", "entity": "defect", "filters": {"factoryCode": "FAC01", "from": "2026-10-19",
                                                         "to": "2026-10-25"}}
SACH = "Tuần này (kỳ 19/10/2026 – 25/10/2026, chưa kết thúc), MO01 có **8 lỗi**."
VAN_LECH = "Kỳ 26/10/2026 trên MO01 có 8 lỗi."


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


def _chay(text, tra=None, llm=True, co="1", quyet=QUYET, locale="vi"):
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
        rec = await chan_so.xu_ly(p, "vậy tuần này ?", locale)
        return rec, p

    try:
        rec, p = asyncio.run(_f())
    finally:
        os.environ.pop("KIEM_SO_CHAN", None)
    return rec, p, GiaLLM.goi


def phan_c():
    for co in (None, "0", "off", ""):
        p0 = {"chat_text": CA_LECH, "planner_result": {"data": copy.deepcopy(BANG)}, "intent": {"source": "x"},
              "decision": copy.deepcopy(QUYET)}
        rec, p, goi = _chay(CA_LECH, tra=SACH, co=co)
        check("C tat %r -> None, payload giong, 0 goi" % (co,),
              rec is None and json.dumps(p, sort_keys=True) == json.dumps(p0, sort_keys=True) and not goi)
    rec, p, goi = _chay(CA_LECH, tra=SACH)
    check("C #1874 viet lai sach -> dung cau viet lai", p["chat_text"] == SACH and rec["hanh_dong"] == "viet_lai")
    check("C #1874 ban ghi dem lech", rec.get("ky_lech_truoc") == 1 and rec.get("ky_lech_sau") == 0
          and rec.get("so_la_truoc") == 0)
    check("C #1874 dung mot lan goi", len(goi) == 1)
    nd = goi[0][1]["content"] if goi else ""
    check("C prompt co nhan lech + ky da chay",
          "WRONG PERIOD LABELS" in nd and '"26/10/2026"' in nd and "2026-10-19 .. 2026-10-25" in nd)
    check("C prompt system noi ky", goi and "QUERIED PERIOD" in goi[0][0]["content"])
    rec, p, goi = _chay(CA_LECH, tra=VAN_LECH)
    check("C viet lai van lech -> cau mau / co dinh", rec["hanh_dong"] in ("cau_mau", "cau_co_dinh")
          and "26/10" not in p["chat_text"] and rec.get("ky_lech_sau") == 1)
    rec, p, goi = _chay(CA_LECH, tra=RuntimeError("groq"))
    check("C Groq loi -> cau co dinh, khong con nhan lech", rec["hanh_dong"] in ("cau_mau", "cau_co_dinh")
          and "26/10" not in p["chat_text"])
    rec, p, goi = _chay(CA_LECH, tra=SACH, llm=False)
    check("C cau tat dinh -> chi log, giu nguyen", rec["hanh_dong"] == "chi_log" and p["chat_text"] == CA_LECH
          and not goi)
    rec, p, goi = _chay(SACH, tra=VAN_LECH)
    check("C nhan dung -> giu, 0 goi", rec["hanh_dong"] == "giu" and p["chat_text"] == SACH and not goi
          and "ky_lech_truoc" not in rec)
    rec, p, goi = _chay(CA_LECH, tra=VAN_LECH, quyet={"mode": "chat"})
    check("C khong ky da chay -> giu", rec["hanh_dong"] == "giu" and p["chat_text"] == CA_LECH and not goi)
    for loc, text in (("en", "For the period 2026-10-26 there were 8 defects."), ("ko", "기간: 2026-10-26, 불량 8건")):
        rec, p, goi = _chay(text, tra=VAN_LECH, locale=loc)
        check("C %s lech -> khong con nhan" % loc, rec["hanh_dong"] in ("cau_mau", "cau_co_dinh")
              and "2026-10-26" not in p["chat_text"] and len(goi) == 1)
    # so la (khong lech ky): prompt giong tung byte ban cu (khong khoi ky)
    rec, p, goi = _chay("Tuần này MO01 có **9 lỗi**.", tra=SACH)
    cu = chan_so._messages("Tuần này MO01 có **9 lỗi**.", [{"gia_tri": "9"}], "vậy tuần này ?",
                           chan_so._du_lieu_prompt(p, kiem_so.nguon_payload(p), True), "vi")
    check("C chi so la: prompt khong co khoi ky", goi and "PERIOD" not in json.dumps(goi[0]))
    check("C chi so la: prompt = _messages cu", goi and goi[0] == cu)
    # so la + ky lech cung luc
    rec, p, goi = _chay("Kỳ 26/10/2026 MO01 có **9 lỗi**.", tra=SACH)
    check("C so la + ky lech -> ca hai dem", rec.get("so_la_truoc") == 1 and rec.get("ky_lech_truoc") == 1
          and p["chat_text"] == SACH)


# ============================================================================ D. ban_ghi
def phan_d():
    async def _f(text, quyet):
        kiem_so.begin()
        p = {"chat_text": text, "planner_result": {"data": copy.deepcopy(BANG)}, "decision": quyet}
        return kiem_so.ban_ghi(p, "vậy tuần này ?")
    rec = asyncio.run(_f(CA_LECH, QUYET))
    check("D ban_ghi co ky_lech", rec and [x["loai"] for x in rec.get("ky_lech") or []] == ["nhan_ky"])
    rec = asyncio.run(_f(SACH, QUYET))
    check("D ban_ghi sach khong co khoa ky_lech", rec and "ky_lech" not in rec)
    rec = asyncio.run(_f(CA_LECH, None))
    check("D ban_ghi khong ky da chay khong co khoa", rec and "ky_lech" not in rec)


# ============================================================================ E. dot bien
def _dot_bien(ten, doi, tra_lai):
    global fails, total
    f0, t0 = fails, total
    IM[0] = True
    try:
        doi()
        phan_a()
        phan_b()
        phan_c()
        phan_d()
    finally:
        tra_lai()
        IM[0] = False
    bat = fails - f0
    fails, total = f0, t0
    check("E dot bien %s bi bat (%d ca SAI)" % (ten, bat), bat > 0)


def phan_e():
    goc_kiem_ky, goc_ky_chay = kiem_so.kiem_ky, kiem_so.ky_chay
    goc_truoc, goc_noi, goc_tu = kiem_so._KY_NHAN_TRUOC, kiem_so._KY_NOI, kiem_so._KY_TU
    goc_msg = chan_so._messages

    def _khong_kiem(*a, **k):
        return []

    def _tra_kiem_ky():
        kiem_so.kiem_ky = goc_kiem_ky

    _dot_bien("1 kiem_ky luon []", lambda: setattr(kiem_so, "kiem_ky", _khong_kiem), _tra_kiem_ky)
    _dot_bien("2 nhan ky chi can nam trong ky (bo so trung)",
              lambda: setattr(kiem_so, "_KY_NHAN_TRUOC", re.compile(r"(?!x)x")),
              lambda: setattr(kiem_so, "_KY_NHAN_TRUOC", goc_truoc))
    _dot_bien("3 ky_chay luon []", lambda: setattr(kiem_so, "ky_chay", lambda p: []),
              lambda: setattr(kiem_so, "ky_chay", goc_ky_chay))
    _dot_bien("4 khong gop khoang A – B", lambda: setattr(kiem_so, "_KY_NOI", set()),
              lambda: setattr(kiem_so, "_KY_NOI", goc_noi))
    _dot_bien("5 bo dieu kien tu chi ky truoc 'chưa kết thúc'",
              lambda: setattr(kiem_so, "_KY_TU", re.compile(r"")),
              lambda: setattr(kiem_so, "_KY_TU", goc_tu))

    # 6: chan_so khong kiem lai nhan ky sau viet lai -> cau viet lai van lech lot ra
    def _doi6():
        dem = [0]

        def _mot_lan(*a, **k):
            dem[0] += 1
            return goc_kiem_ky(*a, **k) if dem[0] % 2 == 1 else []
        kiem_so.kiem_ky = _mot_lan
    _dot_bien("6 khong kiem lai sau viet lai", _doi6, _tra_kiem_ky)
    _dot_bien("7 prompt khong noi ky da chay",
              lambda: setattr(chan_so, "_messages", lambda t, s, q, d, l, *a, **k: goc_msg(t, s, q, d, l)),
              lambda: setattr(chan_so, "_messages", goc_msg))


if __name__ == "__main__":
    phan_a()
    phan_b()
    phan_c()
    phan_d()
    if fails == 0:
        phan_e()
    else:
        print("bo qua dot bien vi ban goc SAI")
    print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
    sys.exit(1 if fails else 0)
