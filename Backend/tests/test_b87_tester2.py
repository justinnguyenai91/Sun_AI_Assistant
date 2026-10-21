"""Tester B87 vong 2 (sun/B87-s1t2, kiem lai S3 2e9fc5d + e3772e5 theo "BAI 39 SUA").

Quyet S1: nhan ky CON nam trong [from, to] da chay la HOP LE (#1874 hop le). Ca o day co gang PHA phan sua:
A. Ky vat nam (chay 28/12/2025 – 03/01/2026), ba "hom nay" (trong ky / sau ky vai ngay / 10 thang sau).
B. Ky nam truoc (chay thang 10/2025, hom nay 21/10/2026): ngay khong ghi nam phai lay nam theo KY (muc 2 cua S1:
   "goi hieu_thoi_gian voi moc la `to` cua ky, khong phai hom nay").
C. Nhan con cham bien (19..25/10): dung bien -> []; lo 1 ngay -> nhan_ky.
D. Ky tuong lai mot phan (19..25/10, hom nay 21/10).
E. So sanh 2 ky (thang 9 + thang 10, va hai ky khong lien nhau) + qua chan_so voi decision long nhau.
F. en / ko.
G. Cau hoi KHONG con la "giay phep": kiem_ky(text, ky, q) == kiem_ky(text, ky, None) voi moi q; qua chan_so cung vay.
H. Viet lai: them nhan lech / van lech / sua dung / nhan con hop le / en, ko.
J. NEN (chi in): bo doc trung tam chua doc mot so dinh dang.
K. Dot bien (ban sao trong tempfile.mkdtemp(), tien trinh con).

Chay: python tests/test_b87_tester2.py (tu Backend). 0 Groq / MES / DB / Redis.
"""
import asyncio
import copy
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import date

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.pop("KIEM_SO_CHAN", None)
CON = os.environ.get("B87T2_CON") == "1"

from app.ai import chan_so, kiem_so, synthesis  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402

H = date(2026, 10, 21)
_HOM_NAY = [H]
te.gio_vn.hom_nay = lambda: _HOM_NAY[0]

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


def K(text, ky, q=None, nguon=None, today=None):
    t = today or H
    _HOM_NAY[0] = t
    try:
        return [x["loai"] for x in kiem_so.kiem_ky(text, ky, q, nguon, today=t)]
    finally:
        _HOM_NAY[0] = H


TUAN = [(d("2026-10-19"), d("2026-10-25"))]
T9 = [(d("2026-09-01"), d("2026-09-30"))]
T10 = [(d("2026-10-01"), d("2026-10-31"))]
T10_25 = [(d("2025-10-01"), d("2025-10-31"))]
VAT = [(d("2025-12-28"), d("2026-01-03"))]


# ============================================================================ A. ky vat nam
def phan_a():
    for hn in (d("2025-12-30"), d("2026-01-05"), H):
        for ten, text in (
            ("Ngày 02/01", "Ngày 02/01 có 1 lỗi."),
            ("Ngày 29/12", "Ngày 29/12 có 1 lỗi."),
            ("Từ 28/12 đến 03/01", "Từ 28/12 đến 03/01 có 5 lỗi."),
            ("1월 2일", "1월 2일 불량 1건"),
            ("기간 12월 28일 ~ 1월 3일", "기간: 12월 28일 ~ 1월 3일, 불량 5건"),
            ("Kỳ 02/01/2026 (co nam)", "Kỳ 02/01/2026: 5 lỗi."),
            ("Kỳ 29/12/2025 – 02/01/2026", "Kỳ 29/12/2025 – 02/01/2026: 5 lỗi."),
        ):
            kq = K(text, VAT, today=hn)
            check("A vat nam hom nay %s: %s trong ky -> [] (%s)" % (hn, ten, kq), kq == [])
        for ten, text in (
            ("Ngày 27/12", "Ngày 27/12 có 1 lỗi."),
            ("12월 27일", "12월 27일 불량 1건"),
            ("Từ 28/12 đến 05/01", "Từ 28/12 đến 05/01 có 5 lỗi."),
            ("Kỳ 28/12/2025 – 05/01/2026", "Kỳ 28/12/2025 – 05/01/2026: 5 lỗi."),
            ("Kỳ 02/01/2025 (nam sai)", "Kỳ 02/01/2025: 5 lỗi."),
            ("Kỳ 02/01/2027 (nam sai)", "Kỳ 02/01/2027: 5 lỗi."),
        ):
            kq = K(text, VAT, today=hn)
            check("A vat nam hom nay %s: %s ngoai ky -> co (%s)" % (hn, ten, kq), len(kq) >= 1)
    # ngay 05/01 khi hom nay da qua 05/01 -> ngoai ky (khong phai hom nay, khong phai ngay SX ke tiep)
    check("A vat nam: Ngày 05/01 hom nay 30/12/2025 -> co", len(K("Ngày 05/01 có 1 lỗi.", VAT, today=d("2025-12-30"))) >= 1)


# ============================================================================ B. ky nam truoc
def phan_b():
    # muc 2 S1: ngay khong nam doc theo `to` cua ky (2025-10-31), khong theo hom nay
    for ten, text in (
        ("Ngày 15/10", "Ngày 15/10 có 1 lỗi."),
        ("Ngày 25/10", "Ngày 25/10 có 1 lỗi."),
        ("10월 15일", "10월 15일 불량 1건"),
        ("Từ 01/10 đến 07/10", "Từ 01/10 đến 07/10 có 5 lỗi."),
        ("Kỳ 01/10/2025 – 07/10/2025 (co nam)", "Kỳ 01/10/2025 – 07/10/2025: 5 lỗi."),
    ):
        kq = K(text, T10_25)
        check("B ky thang 10/2025 (hom nay 21/10/2026): %s -> [] (%s)" % (ten, kq), kq == [])
    for ten, text in (
        ("Ngày 15/11", "Ngày 15/11 có 1 lỗi."),
        ("Kỳ 15/10/2026 (nam hien tai)", "Kỳ 15/10/2026: 1 lỗi."),
        ("Tháng 10/2026", "Tháng 10/2026 có 5 lỗi."),
    ):
        kq = K(text, T10_25)
        check("B ky thang 10/2025: %s ngoai ky -> co (%s)" % (ten, kq), len(kq) >= 1)


# ============================================================================ C. nhan con cham bien
def phan_c():
    for t in ("Kỳ 19/10/2026: 1 lỗi.", "Kỳ 25/10/2026: 1 lỗi.", "Kỳ 19/10/2026 – 25/10/2026: 8 lỗi.",
              "Kỳ 19/10/2026 – 21/10/2026: 8 lỗi.", "Period: 2026-10-25 — 1 defect.", "기간: 2026-10-19, 불량 1건"):
        kq = K(t, TUAN)
        check("C bien trong: %r -> [] (%s)" % (t, kq), kq == [])
    for t in ("Kỳ 18/10/2026: 1 lỗi.", "Kỳ 26/10/2026: 1 lỗi.", "Kỳ 18/10/2026 – 25/10/2026: 8 lỗi.",
              "Kỳ 19/10/2026 – 26/10/2026: 8 lỗi.", "Period: 2026-10-18 — 1 defect.", "기간: 2026-10-26, 불량 1건"):
        kq = K(t, TUAN)
        check("C lo bien 1 ngay: %r -> nhan_ky (%s)" % (t, kq), "nhan_ky" in kq)


# ============================================================================ D. ky tuong lai mot phan
def phan_d():
    for t in ("Kỳ 23/10/2026: 1 lỗi.", "Kỳ 22/10/2026 – 25/10/2026 (chưa kết thúc): 1 lỗi.", "Ngày 24/10/2026 có 1 lỗi.",
              "10월 23일 불량 1건", "Tính đến 21/10/2026 (kỳ 25/10/2026, chưa kết thúc): 8 lỗi.",
              "Kỳ 19/10/2026 – 25/10/2026 (chưa kết thúc): 8 lỗi."):
        kq = K(t, TUAN)
        check("D tuong lai trong ky: %r -> [] (%s)" % (t, kq), kq == [])
    # ky con da qua ma noi "chua ket thuc" -> ky_mo_sai
    kq = K("Kỳ 19/10/2026 – 20/10/2026 (chưa kết thúc): 1 lỗi.", TUAN)
    check("D ky con da qua noi chua ket thuc -> ky_mo_sai (%s)" % kq, "ky_mo_sai" in kq)
    # vuot qua `to` vao tuong lai -> lech
    kq = K("Kỳ 22/10/2026 – 28/10/2026: 1 lỗi.", TUAN)
    check("D tuong lai vuot to -> nhan_ky (%s)" % kq, "nhan_ky" in kq)


# ============================================================================ E. so sanh 2 ky
def phan_e():
    hai = T9 + T10
    check("E nhan con moi ky -> []", K("Tháng 9/2026: 5; kỳ 01/10/2026 – 07/10/2026: 8.", hai) == [])
    kq = K("Kỳ 25/09/2026 – 05/10/2026: 8 lỗi.", [(d("2026-09-01"), d("2026-09-30")),
                                                (d("2026-10-02"), d("2026-10-31"))])
    check("E nhan vat qua khe giua 2 ky -> nhan_ky (%s)" % kq, "nhan_ky" in kq)
    kq = K("Kỳ 01/09/2026 – 07/09/2026: 5; kỳ 01/11/2026 – 07/11/2026: 8.", hai)
    check("E mot nhan dung mot nhan lech -> dung 1 muc (%s)" % kq, kq == ["nhan_ky"])
    # qua chan_so: decision so sanh long nhau, nhan con hop le -> giu, 0 LLM
    quyet = {"mode": "data", "compare": [{"filters": {"from": "2026-09-01", "to": "2026-09-30"}},
                                         {"filters": {"from": "2026-10-01", "to": "2026-10-31"}}]}
    t = "Kỳ 01/09/2026 – 07/09/2026: 5 lỗi; kỳ 01/10/2026 – 07/10/2026: 3 lỗi."
    rec, p, goi = _chay(t, tra="x", quyet=quyet)
    check("E chan_so so sanh nhan con hop le -> giu (%s)" % rec.get("hanh_dong"),
          rec.get("hanh_dong") == "giu" and p["chat_text"] == t and not goi)
    t = "Kỳ 01/09/2026 – 07/09/2026: 5 lỗi; kỳ 01/11/2026 – 07/11/2026: 3 lỗi."
    rec, p, goi = _chay(t, tra=RuntimeError("groq"), quyet=quyet)
    check("E chan_so so sanh nhan lech -> chan (%s)" % rec.get("hanh_dong"),
          rec.get("hanh_dong") in ("cau_mau", "cau_co_dinh") and "11/2026" not in p["chat_text"])


# ============================================================================ F. en / ko
def phan_f():
    for t in ("Period: Oct 1 – Oct 7, 2026 — 5 defects.", "Period: 2026-10-05 — 5 defects.",
              "기간: 2026-10-01 ~ 2026-10-07, 불량 5건", "Week Oct 19–25, 2026 (period still open): 8 defects."):
        kq = K(t, T10)
        check("F en/ko nhan con trong thang 10 -> [] %r (%s)" % (t, kq), kq == [])
    for t, ky in (("Period: 2026-11-02 — 5 defects.", T10), ("기간: 2026-09-28 ~ 2026-10-03, 불량 5건", T10),
                  ("10월 26일 불량 1건", TUAN), ("Period: September 2026 — 5 defects.", T10)):
        kq = K(t, ky)
        check("F en/ko lech %r -> co (%s)" % (t, kq), len(kq) >= 1)
    kq = K("September 2026 (period still open): 5 defects.", T9)
    check("F en still open khi ky da dong -> ky_mo_sai (%s)" % kq, "ky_mo_sai" in kq)
    kq = K("2026년 9월 기간은 진행 중입니다. 불량 5건", T9)
    check("F ko 진행 중 khi ky da dong -> ky_mo_sai (%s)" % kq, "ky_mo_sai" in kq)


# ============================================================================ G. cau hoi khong la giay phep
CAU_HOI = ["lỗi tháng 9/2026?", "so sánh tháng 9/2026 với tháng 11/2026", "lỗi ngày 15/09/2026 và 05/11/2026",
           "defects in September 2026 vs November 2026", "2026년 9월 불량", "kỳ 01/11/2026 – 07/11/2026 chưa kết thúc?",
           "tuần trước và tháng trước", "hôm qua", "năm 2025"]
VB = ["Tháng 9/2026 có 5 lỗi.", "Ngày 15/09/2026 có 5 lỗi.", "Kỳ 01/11/2026 – 07/11/2026: 3 lỗi.",
      "Period: November 2026 — 5 defects.", "2026년 9월 불량 5건", "Tháng trước có 5 lỗi.",
      "Năm 2025 có 9 lỗi.", "Hôm qua có 2 lỗi.", "Tháng 10/2026 có 8 lỗi.", "Kỳ 01/10/2026 – 07/10/2026: 5 lỗi."]


def phan_g():
    for t in VB:
        goc = K(t, T10)
        for q in CAU_HOI:
            kq = K(t, T10, q)
            check("G q khong doi ket qua: %r + q=%r (%s vs %s)" % (t, q, kq, goc), kq == goc)
    for t in VB[:7]:  # "Hôm qua" / "tháng 10" / tuan con trong thang 10 -> hop le, khong xet
        check("G nhan ngoai thang 10 bi gan du q nhac den: %r" % t, len(K(t, T10, CAU_HOI[1])) >= 1)
    # qua chan_so: q nhac thang 9 khong cuu cau tra loi noi thang 9 khi plan chay thang 10
    for q in ("lỗi tháng 9/2026?", "lỗi tháng 10?"):
        rec, p, goi = _chay("Tháng 9/2026 MO01 có 8 lỗi.", tra=RuntimeError("groq"), q=q)
        check("G chan_so q=%r: nhan thang 9 van bi chan (%s)" % (q, rec.get("hanh_dong")),
              rec.get("ky_lech_truoc", 0) >= 1 and "9/2026" not in p["chat_text"])


# ============================================================================ H. viet lai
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


def _chay(text, tra=None, quyet=QUYET, locale="vi", q="lỗi tháng 10?"):
    os.environ["KIEM_SO_CHAN"] = "1"
    GiaLLM.tra, GiaLLM.goi = tra, []

    async def _f():
        kiem_so.begin()
        kiem_so.danh_dau_llm()
        p = {"chat_text": text, "planner_result": {"data": copy.deepcopy(BANG)}, "intent": {"source": "x"},
             "decision": copy.deepcopy(quyet)}
        rec = await chan_so.xu_ly(p, q, locale)
        return rec, p

    try:
        rec, p = asyncio.run(_f())
        return (rec or {}), p, GiaLLM.goi
    finally:
        os.environ.pop("KIEM_SO_CHAN", None)


def phan_h():
    # 1. nhan lech -> viet lai sua dung -> dung ban viet lai; prompt co ky da chay
    rec, p, goi = _chay("Kỳ tháng 11/2026: 8 lỗi.", tra="Kỳ tháng 10/2026: 8 lỗi.")
    check("H1 viet lai sua dung -> viet_lai (%s)" % rec.get("hanh_dong"),
          rec.get("hanh_dong") == "viet_lai" and p["chat_text"] == "Kỳ tháng 10/2026: 8 lỗi.")
    check("H1 prompt noi ky da chay 2026-10-01 .. 2026-10-31",
          bool(goi) and "2026-10-01 .. 2026-10-31" in goi[0][-1]["content"])
    check("H1 ky_lech_sau = 0 (%s)" % rec.get("ky_lech_sau"), rec.get("ky_lech_sau") == 0)
    # 2. viet lai bang nhan con hop le -> chap nhan
    rec, p, goi = _chay("Kỳ tháng 11/2026: 8 lỗi.", tra="Kỳ 01/10/2026 – 07/10/2026: 8 lỗi.")
    check("H2 viet lai bang nhan con hop le -> viet_lai (%s)" % rec.get("hanh_dong"),
          rec.get("hanh_dong") == "viet_lai")
    # 3. cau goc chi so la, viet lai THEM ngay lech / nhan lech / ky_mo_sai -> khong lot
    for them in ("Ngày 15/09/2026 MO01 có 8 lỗi.", "Kỳ 01/11/2026: MO01 có 8 lỗi.",
                 "Period: November 2026 — MO01 8 defects.", "Tháng 10/2026 MO01 có 8 lỗi (tháng trước)."):
        rec, p, goi = _chay("Tháng 10/2026 MO01 có **9 lỗi**.", tra=them)
        check("H3 viet lai them lech %r -> khong lot (%s, %r)" % (them, rec.get("hanh_dong"), p["chat_text"][:50]),
              p["chat_text"] != them and rec.get("hanh_dong") in ("cau_mau", "cau_co_dinh")
              and rec.get("ky_lech_sau", 0) >= 1)
    # 4. viet lai VAN lech -> cau mau, ly_do ghi, cau thay the sach ky
    for loc, goc, tra in (("vi", "Kỳ tháng 11/2026: 8 lỗi.", "Kỳ tháng 11/2026: 8 lỗi."),
                          ("vi", "Kỳ tháng 11/2026: 8 lỗi.", "Kỳ tháng 9/2026: 8 lỗi."),
                          ("en", "Period: November 2026 — 8 defects.", "Period: December 2026 — 8 defects."),
                          ("ko", "기간: 2026-11-01 ~ 2026-11-07, 불량 8건", "기간: 2026-09-01 ~ 2026-09-07, 불량 8건")):
        rec, p, goi = _chay(goc, tra=tra, locale=loc)
        check("H4 %s viet lai van lech -> cau mau (%s, ly_do=%s)" % (loc, rec.get("hanh_dong"), rec.get("ly_do")),
              rec.get("hanh_dong") in ("cau_mau", "cau_co_dinh") and p["chat_text"] not in (goc, tra)
              and rec.get("ly_do") == "van_con_so_la" and rec.get("ky_lech_sau", 0) >= 1)
        check("H4 %s cau thay the khong con nhan lech (%r)" % (loc, p["chat_text"][:60]), K(p["chat_text"], T10) == [])
        check("H4 %s chi viet lai DUNG 1 lan (%d)" % (loc, len(goi)), len(goi) == 1)
    # 5. LLM tra rong / None -> cau mau
    for tra in ("", None, "   "):
        rec, p, goi = _chay("Kỳ tháng 11/2026: 8 lỗi.", tra=tra)
        check("H5 viet lai rong %r -> cau mau (%s)" % (tra, rec.get("hanh_dong")),
              rec.get("hanh_dong") in ("cau_mau", "cau_co_dinh") and "11/2026" not in p["chat_text"])


# ============================================================================ J. NEN
def phan_j():
    nen("J ko '2026년 10월 26일 기간' khi chay 19..25/10 -> gan co", len(K("2026년 10월 26일 기간 불량 1건", TUAN)) >= 1)
    nen("J en 'October 26, 2026' khi chay 19..25/10 -> gan co", len(K("On October 26, 2026 there was 1 defect.", TUAN)) >= 1)
    nen("J 'Kỳ 04/01' (khong nam) khi chay 28/12..03/01 -> gan co", len(K("Kỳ 04/01: 5 lỗi.", VAT)) >= 1)
    nen("J ghi chu he thong khong duoc lam giay phep thang 9 cho plan thang 10",
        len(K("Tháng 9/2026 có 5 lỗi.", T10, None, {"van_ban": ["lỗi tháng 9/2026?"], "rows": []})) >= 1)


# ============================================================================ K. dot bien
DOT_BIEN = [
    ("kiem_so", "1 bo doc nam theo ky", "    if moc_ky and moc_ky != today:\n", "    if False:\n"),
    ("kiem_so", "2 nhan con trong ky bi coi la lech",
     "                trong = any(ra <= a and b <= rb for ra, rb in ds + khoang_nguon)\n",
     "                trong = False\n"),
    ("kiem_so", "3 nhan con lo bien +1 ngay van cho qua",
     "                trong = any(ra <= a and b <= rb for ra, rb in ds + khoang_nguon)\n",
     "                trong = any(ra - timedelta(days=1) <= a and b <= rb + timedelta(days=1)"
     " for ra, rb in ds + khoang_nguon)\n"),
    ("kiem_so", "4 cau hoi lai lam giay phep", '    for s in list(n.get("van_ban") or [])[:50]:\n',
     '    for s in (list(n.get("van_ban") or []) + ([str(cau_hoi)] if cau_hoi else []))[:50]:\n'),
    ("kiem_so", "5 bo ky_mo_sai cua ky con", "                elif b < today and _KY_MO_CAU", "                elif False and _KY_MO_CAU"),
    ("chan_so", "6 bo kiem ky ban viet lai", "            con_ky = kiem_so.kiem_ky(moi, ky, q, n)\n",
     "            con_ky = []\n"),
    ("chan_so", "7 kiem ky ban viet lai chi khi goc lech", "            con_ky = kiem_so.kiem_ky(moi, ky, q, n)\n",
     "            con_ky = kiem_so.kiem_ky(moi, ky, q, n) if ky_lech else []\n"),
    ("chan_so", "8 prompt khong noi ky da chay", '"; ".join("%s .. %s" % (a.isoformat(), b.isoformat())',
     '"; ".join("?" '),
]


def _chay_con(root):
    env = dict(os.environ, B87T2_CON="1", PYTHONDONTWRITEBYTECODE="1")
    env.pop("KIEM_SO_CHAN", None)
    r = subprocess.run([sys.executable, os.path.join(root, "tests", "test_b87_tester2.py")], cwd=root, env=env,
                       capture_output=True, text=True, timeout=600)
    for dong in reversed(r.stdout.splitlines()):
        if dong.startswith("{"):
            return set(json.loads(dong)["sai"])
    return None


def phan_k():
    tmp = tempfile.mkdtemp(prefix="b87t2_")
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
    for f in (phan_a, phan_b, phan_c, phan_d, phan_e, phan_f, phan_g, phan_h, phan_j):
        f()
    if CON:
        print(json.dumps({"sai": SAI_TEN}, ensure_ascii=False))
        sys.exit(0)
    phan_k()
    print("NEN: %d" % len(NEN))
    print("%s — %d loi / %d ca" % ("DAT" if not SAI_TEN else "HONG", len(SAI_TEN), total))
    sys.exit(1 if SAI_TEN else 0)
