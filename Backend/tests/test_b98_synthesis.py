# -*- coding: utf-8 -*-
"""B98 + B101 — tang 6 tong hop cau tra loi (chat that chu SP 21/10, msg 7550 / 7554 / 7556 / 7522 / 7442).

A. (a)(e) nhan ky tinh san tu from/to (khung_tra_loi.nhan_ky): hom qua / hom nay / thang nay / thang truoc / tuan nay /
   tuan truoc, ky khong tron -> ngay tuyet doi; luon co moc dau + moc cuoi; vi / en / ko. dong_khung: chi so · nha may
   · ky (+ "tinh den HH:MM — ky dang mo"), khong from/to -> "hien tai, tinh den HH:MM".
B. (a) prompt synthesis (LLM gia) mang nhan ky + loi dan khong viet lai / danh gia ky, khong mo dau bang canh bao.
C. (b) cau "chua ho tro" theo ngon ngu nguoi hoi: khong con mau tieng Anh "not supported yet:"; prompt vi / en / ko co
   dong dan ngon ngu.
D. (c) OP > 100 %: "Số vô lý" + ghi chu ly do theo line (B60) gop MOT dong, moi line neu mot lan; so khong doi; khoi ghi
   chu da hien vao prompt kem loi dan khong lap lai.
E. (d) khung_tra_loi.lap: trinh tu co dinh, phan rong bi bo, chu giu nguyen.
F. (d)(e) qua /analyze (Groq / planner / Redis / MES gia — khung test_dinh_tuyen_chung): vi / en / ko x nhanh LLM gia,
   du phong (LLM chet), bang rong: thu tu [khung] < [cau chinh] < [ghi chu ℹ️] < [Bộ lọc đã dùng]; khung co ky day du;
   so khong doi, canh bao khong mat.
G. Dot bien: ghi chu len dau -> F phai HONG; bo dong khung -> F phai HONG.
H. (S1 22/10 muc 1) KIEM_SO_CHAN=1: cau LLM co so la -> viet lai sach / cau mau CHI thay cau chinh; khung + ghi chu
   con nguyen, thu tu dung; so la khong lot. Dot bien "lap truoc chan" (thu tu cu) -> H phai HONG.
I. (muc 4) time_defaulted: cau mac dinh ky dung NGAY SAU khung; time_note_first False (khoi text giu thu tu).
J. (muc 3) duong tra som co du lieu qua lap_payload: dem serial (ky = ngay da dem), truy vet, hoi ve bang cu co ky;
   hoi ve bang cu khong ky -> khong khung. _khung_tu_ke_hoach / lap_payload don vi. Ghi chu DW (_dw_oee_after) gop
   cung co che gop.

Chay: python tests/test_b98_synthesis.py (tu Backend). Khong goi Groq / MES / Redis / DB that.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import contextlib
import asyncio
import io
import json
import logging
import os
import re
import sys
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, "test_dinh_tuyen_chung.py"), encoding="utf-8").read()
CUT = SRC.index("logging.disable(logging.NOTSET)")
NS = {"__name__": "dtc", "__file__": os.path.join(HERE, "test_dinh_tuyen_chung.py")}
exec(compile(SRC[:CUT], "test_dinh_tuyen_chung(phan dau)", "exec"), NS)  # noqa: S102
os.environ.pop("KIEM_SO_CHAN", None)

install, restore, TestClient, appmod, Planner, Groq, FC, Ctx = (NS[k] for k in (
    "install", "restore", "TestClient", "appmod", "Planner", "Groq", "FC", "Ctx"))
API_KEY = NS["API_KEY"]

from app.adapters import data_notes  # noqa: E402
from app.adapters import oee_service as osv  # noqa: E402
from app.adapters.oee_service import OeeService, SCAN_PATH, _Rows  # noqa: E402
from app.ai import groq_keys, khung_tra_loi as K, synthesis  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402

GEN_THAT = synthesis.generate_analysis   # install() thay bang ham gia; B/C/D can ban that (LLM gia ben trong)
T = te.today_vn()                        # ngay VN that cua may (moi nhan tinh tuong doi tu day)
fails = 0
total = 0


# BAI 54 v3 — ly do khai o file nay: run_oee() goi thang OeeService.execute (phan D), plan khong token; cac phan /analyze KHONG khai (di cua vao that)
def _dich_vu(ly_do):
    """BAI 54 v3: goi THANG adapter / Planner (khong qua cua vao yeu cau /analyze) phai KHAI che do chay; plan khong
    token -> token dich vu TUONG MINH (truoc: lui im lang khi chua khai). Cay cu chua co auth_plan.dich_vu -> khong khai."""
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        return contextlib.nullcontext()
    f = getattr(_ap, "dich_vu", None)
    return f("kiem_thu: " + ly_do) if f else contextlib.nullcontext()


def _chay_dich_vu(coro):
    """asyncio.run trong khai dich vu (asyncio.run chep ngu canh luc goi -> moi luot MES ben trong thay khai bao)."""
    with _dich_vu(os.path.basename(__file__) + ": goi thang adapter"):
        return asyncio.run(coro)


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def d(x):
    return x.strftime("%d/%m/%Y")


def iso(x):
    return x.isoformat()


# ------------------------------------------------------------------ A. nhan ky + dong khung
def phan_a():
    T0 = date(2026, 10, 21)
    for f, t, vi, en, ko in [
        ("2026-10-20", "2026-10-20", "hôm qua 20/10/2026", "yesterday 20/10/2026", "어제 20/10/2026"),
        ("2026-10-21", "2026-10-21", "hôm nay 21/10/2026", "today 21/10/2026", "오늘 21/10/2026"),
        ("2026-10-01", "2026-10-31", "tháng này 01/10/2026 – 31/10/2026", "this month 01/10/2026 – 31/10/2026",
         "이번 달 01/10/2026 – 31/10/2026"),
        ("2026-09-01", "2026-09-30", "tháng trước 01/09/2026 – 30/09/2026", "last month 01/09/2026 – 30/09/2026",
         "지난달 01/09/2026 – 30/09/2026"),
        ("2026-10-19", "2026-10-25", "tuần này 19/10/2026 – 25/10/2026", "this week 19/10/2026 – 25/10/2026",
         "이번 주 19/10/2026 – 25/10/2026"),
        ("2026-10-12", "2026-10-18", "tuần trước 12/10/2026 – 18/10/2026", "last week 12/10/2026 – 18/10/2026",
         "지난주 12/10/2026 – 18/10/2026"),
        ("2026-10-19", "2026-10-19", "19/10/2026", "19/10/2026", "19/10/2026"),
        # thang cat toi hom nay: kiem_so (B87) doc "tháng này" = 01..31 -> khong gan nhan tuong doi, van du 2 moc
        ("2026-10-01", "2026-10-21", "01/10/2026 – 21/10/2026", "01/10/2026 – 21/10/2026", "01/10/2026 – 21/10/2026"),
    ]:
        for loc, mong in (("vi", vi), ("en", en), ("ko", ko)):
            got = K.nhan_ky(f, t, loc, T0)
            check("A nhan_ky %s %s..%s" % (loc, f, t), got == mong, got)
    check("A from > to -> None", K.nhan_ky("2026-10-21", "2026-10-20", "vi", T0) is None)
    check("A rac -> None", K.nhan_ky("abc", None, "vi", T0) is None and K.nhan_ky(None, None, "en", T0) is None)
    check("A from/to co gio", K.nhan_ky("2026-10-20T00:00:00", "2026-10-20T23:59:59", "vi", T0) == "hôm qua 20/10/2026")
    check("A synthesis.nhan_ky dung chung", synthesis.nhan_ky("2026-10-20", "2026-10-20", True, today=T0)
          == "hôm qua 20/10/2026")

    luc = datetime(2026, 10, 21, 21, 37)
    k = K.dong_khung("sản lượng", "TMS", "2026-10-21", "2026-10-21", "vi", now=luc)
    check("A khung hom nay mo", k == "**Sản lượng** · TMS · hôm nay 21/10/2026, tính đến 21:37 — kỳ đang mở", k)
    k = K.dong_khung("sản lượng", "TMS", "2026-10-20", "2026-10-20", "vi", now=luc)
    check("A khung hom qua dong", k == "**Sản lượng** · TMS · hôm qua 20/10/2026", k)
    # 02:00 ngay 21: ngay SX 20/10 con chay toi 06:00 -> ky hom qua van mo, neu ngay cua moc gio
    k = K.dong_khung("sản lượng", "TMS", "2026-10-20", "2026-10-20", "vi", now=datetime(2026, 10, 21, 2, 0))
    check("A khung hom qua luc 02:00 -> mo, co ngay", k.endswith("hôm qua 20/10/2026, tính đến 02:00 ngày 21/10/2026 "
                                                                  "— kỳ đang mở"), k)
    k = K.dong_khung("OEE", "DJVN", "2026-10-01", "2026-10-31", "vi", now=luc)
    check("A khung thang nay: 2 moc + tinh den", "tháng này 01/10/2026 – 31/10/2026, tính đến 21:37 ngày 21/10/2026"
          in k, k)
    k = K.dong_khung("loss time (thời gian dừng máy)", "TMS", "2026-10-19", "2026-10-25", "vi", now=luc)
    check("A khung tuan nay (#7522): khong con 'kỳ 25/10' don le", "tuần này 19/10/2026 – 25/10/2026" in k, k)
    k = K.dong_khung("tồn kho", "TMS", None, None, "vi", now=luc)
    check("A khung khong ky -> hien tai", k == "**Tồn kho** · TMS · hiện tại lúc 21:37 ngày 21/10", k)
    k = K.dong_khung("production", "TMS", "2026-10-21", "2026-10-21", "en", now=luc)
    check("A khung en", k == "**Production** · TMS · today 21/10/2026, as of 21:37 — period still open", k)
    k = K.dong_khung(None, "TMS", "2026-10-21", "2026-10-21", "ko", now=luc)
    check("A khung ko", k == "TMS · 오늘 21/10/2026, 21:37 기준 — 진행 중인 기간", k)
    k = K.dong_khung(None, None, "x", "y", "vi", now=luc)
    check("A khung rac -> van co ky hien tai", k == "hiện tại lúc 21:37 ngày 21/10", k)


# ------------------------------------------------------------------ LLM gia cho synthesis
BAT = []
TRA_LOI_LLM = "Sản lượng RA01 là **900**."


async def llm_gia(messages, max_tokens=None):
    BAT.append(messages)
    return TRA_LOI_LLM


ROWS = [{"line": "RA01", "date": iso(T - timedelta(days=1)), "actual_qty": 900, "op_pct": 150.0},
        {"line": "BA00", "date": iso(T - timedelta(days=1)), "actual_qty": 720, "op_pct": 120.0}]


def chay(cau, f, t, locale="vi", rows=ROWS):
    BAT.clear()
    synthesis._groq_call = llm_gia     # LLM gia (install() da cho has_keys -> True; restore() khong dung _groq_call)
    kq = asyncio.run(GEN_THAT(cau, rows, "oee", locale, period=None,
                              source={"factory": "FAC01", "from": f, "to": t, "entity": "oee"}))
    return kq, (BAT[-1] if BAT else None)


# ------------------------------------------------------------------ B. prompt synthesis
def phan_b():
    hq = T - timedelta(days=1)
    data_notes.begin()
    kq, msg = chay("OEE hôm qua TMS theo line", iso(hq), iso(hq))
    check("B LLM gia duoc goi, tra nguyen van", kq == TRA_LOI_LLM and msg is not None, kq)
    u = msg[1]["content"] if msg else ""
    check("B prompt co nhan 'hôm qua %s'" % d(hq), "hôm qua %s" % d(hq) in u, u[-800:])
    check("B prompt dan khong viet lai / danh gia ky", "KHÔNG viết lại dòng kỳ" in u and "KHÔNG tự đánh giá" in u
          and "không phải hôm qua" in u)
    check("B prompt dan khong mo dau bang canh bao", "KHÔNG mở đầu bằng cảnh báo" in u)
    kq, msg = chay("OEE hôm nay TMS", iso(T), iso(T))
    check("B prompt hom nay", msg and "hôm nay %s" % d(T) in msg[1]["content"])
    dau = T.replace(day=1)
    cuoi = (dau + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    kq, msg = chay("OEE tháng này TMS", iso(dau), iso(cuoi))
    check("B prompt thang nay", msg and "tháng này %s – %s" % (d(dau), d(cuoi)) in msg[1]["content"])
    kq, msg = chay("OEE yesterday TMS", iso(hq), iso(hq), "en")
    check("B prompt en yesterday", msg and "yesterday %s" % d(hq) in msg[1]["content"]
          and "do NOT rewrite the period line" in msg[1]["content"]
          and "NEVER start with a warning" in msg[1]["content"])
    u0 = synthesis._build_user_message("q", ROWS, "oee", "vi", None, "ngày 20/10/2026", source=None)
    check("B khong nguon -> dong ky cu tu app.py", "Kỳ dữ liệu đang xem: ngày 20/10/2026" in u0)


# ------------------------------------------------------------------ C. ngon ngu cau "chua ho tro"
def phan_c():
    for ten in ("_LUAT_TANG_6_EN", "SYSTEM_PROMPT_EN", "QA_SYSTEM_PROMPT_EN"):
        v = getattr(synthesis, ten)
        check("C %s khong con mau 'not supported yet:'" % ten, "not supported yet" not in v.lower())
        check("C %s dan cung ngon ngu nguoi hoi" % ten, "SAME language the user wrote in" in v)
    check("C luat EN co mau tieng Viet / Han", "Sun chưa hỗ trợ" in synthesis._LUAT_TANG_6_EN
          and "지원하지 않습니다" in synthesis._LUAT_TANG_6_EN)
    check("C luat VI van 'chưa hỗ trợ'", "chưa hỗ trợ" in synthesis._LUAT_TANG_6_VI)
    kq, msg = chay("dừng máy từ sáng tới giờ", iso(T), iso(T))
    check("C prompt vi: dong dan tieng Viet", msg and "Trả lời bằng tiếng Việt" in msg[0]["content"])
    kq, msg = chay("downtime since morning", iso(T), iso(T), "en")
    check("C prompt en: dong dan tieng Anh", msg and "Answer in English" in msg[0]["content"])
    kq, msg = chay("오늘 아침부터 정지", iso(T), iso(T), "ko")
    check("C prompt ko: dong dan tieng Han", msg and "KOREAN" in msg[0]["content"]
          and "SAME language the user wrote in" in msg[0]["content"])
    goc = os.path.abspath(os.path.join(HERE, "..", "app"))
    con = []
    for dd, _x, fs in os.walk(goc):
        for f in fs:
            if f.endswith(".py"):
                with open(os.path.join(dd, f), encoding="utf-8") as fh:
                    if "not supported yet: <" in fh.read():
                        con.append(f)
    check("C app/ khong con 'not supported yet: <'", not con, con)


# ------------------------------------------------------------------ D. gop canh bao OP > 100 %
def cal(line, day, minutes):
    return {"workCalendarSummaryItem": [{"process": {"code": "P" + line, "line": {"code": line}}, "workDate": day,
                                         "shift": {"name": "SHIFT 1"}, "workTime": minutes}]}


def scan(no, line, day, qty, tact):
    return {"prodOrderNo": no, "lineCode": line, "actualDate": day, "serialQty": qty, "tactTime": tact,
            "finalYn": "Y", "reflect": "Y"}


DATA = {
    "/work-calendar/search": [cal("RA01", "2026-10-20", 600), cal("BA00", "2026-10-20", 600),
                              cal("CA01", "2026-10-20", 600)],
    "/production/search-v2": [],
    "/productionOrder/search": [{"prodOrderNo": "PO%d" % i, "line": {"code": ln}, "planDate": "2026-10-20",
                                 "planQty": 100, "tactTime": 60} for i, ln in enumerate(("RA01", "BA00", "CA01"))],
    "/process-defect/search-v2": [],
    # RA01 OP 150 (line sat thuc te -> "hiem"), BA00 OP 120 (-> "lech gio"), CA01 OP 100 (khong canh bao)
    SCAN_PATH: [scan("PO0", "RA01", "2026-10-20", 900, 60), scan("PO1", "BA00", "2026-10-20", 720, 60),
                scan("PO2", "CA01", "2026-10-20", 600, 60)],
}


def run_oee(data=None, gb=("line",), f="2026-10-20", t="2026-10-20"):
    svc = OeeService()

    async def fake(factory, path, params, token=None):
        return _Rows((data or DATA).get(path, []))

    svc._fetch_all = fake
    data_notes.begin()  # ngoai asyncio.run: contextvar dat trong task khong ve lai tien trinh chinh

    async def go():
        return await svc.execute({"filters": {"factoryCode": "FAC01", "from": f, "to": t},
                                  "group_by": list(gb), "fixed_params": {"view": "oee"}})
    return _chay_dich_vu(go())


def so_trong(text):
    return sorted(re.findall(r"\d+(?:[.,]\d+)?", text))


def doan_line(txt, line):
    return [s for s in txt.split("; ") if line in s]


def phan_d():
    rows = run_oee()
    notes = data_notes.snapshot()["notes"]
    check("D snapshot van 3 ghi chu rieng (kiem_so / test cu doc)", len(notes) == 3
          and sum(1 for vi, _ in notes if vi.startswith("Số vô lý")) == 1, notes)
    w = data_notes.warnings(True, False)
    check("D vi: 1 dong canh bao OP", len(w) == 1, w)
    txt = w[0] if w else ""
    check("D vi: RA01 neu mot lan", txt.count("RA01") == 1, txt)
    check("D vi: BA00 neu mot lan", txt.count("BA00") == 1, txt)
    check("D vi: khong con ghi chu B60 rieng 'OP vượt 100 %'", "OP vượt 100 %" not in txt, txt)
    check("D vi: ly do dung line", any("hiếm gặp ở line này" in s for s in doan_line(txt, "RA01"))
          and any("lệch giờ do in tem" in s for s in doan_line(txt, "BA00")), txt)
    check("D vi: giu 'Số vô lý' + 'Số giữ nguyên'", txt.startswith("ℹ️ Số vô lý: ") and "Số giữ nguyên" in txt, txt)
    so_vo_ly = next((vi for vi, _ in notes if vi.startswith("Số vô lý")), "")
    check("D vi: so khong doi (tap so = ghi chu Số vô lý goc)", so_trong(txt) == so_trong(so_vo_ly),
          (so_trong(txt), so_trong(so_vo_ly)))
    check("D vi: OP 150,00 / 120,00 nguyen van", "OP 150,00%" in txt and "OP 120,00%" in txt, txt)
    ops = {r["line"]: r.get("op_pct") for r in rows}
    check("D so tren bang khong doi", ops == {"RA01": 150.0, "BA00": 120.0, "CA01": 100.0}, ops)
    w_en = data_notes.warnings(False, False, lang="en")
    check("D en: 1 dong, moi line 1 lan", len(w_en) == 1 and w_en[0].count("RA01") == 1
          and w_en[0].count("BA00") == 1 and "rare on this line" in w_en[0] and "Figures kept as is" in w_en[0], w_en)
    w_ko = data_notes.warnings(False, False, lang="ko")
    check("D ko: 1 dong, ly do ko", len(w_ko) == 1 and "드문" in w_ko[0] and w_ko[0].count("RA01") == 1, w_ko)
    p = data_notes.warnings_phan(True, False)
    check("D warnings_phan: ghi chu nam o 'ghi_chu'", p["ghi_chu"] == w and not p["dau"] and not p["tuoi"], p)

    # Chi B60 (khong co "Số vô lý") -> khong gop, giu nguyen nhu cu
    data_notes.begin()
    osv._ghi_chu_op_line([{"line": "RA01", "op_pct": 130}, {"line": "BA00", "op_pct": 130}], "FAC01")
    w2 = data_notes.warnings(True, False)
    check("D chi B60: 2 dong nhu cu", len(w2) == 2 and "OP vượt 100 %" in w2[0], w2)

    # Theo ngay: RA01 hai nhom (2 ngay) -> ly do gan MOT lan sau muc cuoi
    d2 = dict(DATA)
    d2["/work-calendar/search"] = [cal("RA01", "2026-10-19", 600), cal("RA01", "2026-10-20", 600)]
    d2["/productionOrder/search"] = [{"prodOrderNo": "PO0", "line": {"code": "RA01"}, "planDate": "2026-10-19",
                                      "planQty": 100, "tactTime": 60}]
    d2[SCAN_PATH] = [scan("PO0", "RA01", "2026-10-19", 900, 60), scan("PO0", "RA01", "2026-10-20", 900, 60)]
    run_oee(d2, ("line", "date"), "2026-10-19", "2026-10-20")
    n2 = data_notes.snapshot()["notes"]
    w3 = [x for x in data_notes.warnings(True, False) if "Số vô lý" in x]
    check("D theo ngay: 1 dong so vo ly", len(w3) == 1, data_notes.warnings(True, False))
    check("D theo ngay: ly do 'hiếm gặp' mot lan", bool(w3) and w3[0].count("hiếm gặp") == 1, w3)
    check("D theo ngay: khong con dong B60 rieng", not any("OP vượt 100 %" in x for x in data_notes.warnings(True, False)))
    sv2 = [vi for vi, _ in n2 if vi.startswith("Số vô lý")]
    check("D theo ngay: so khong doi", bool(w3) and bool(sv2) and so_trong(w3[0]) == so_trong(sv2[0]), (w3, sv2))

    # Prompt synthesis mang khoi ghi chu da hien + loi dan khong lap lai
    rows = run_oee()
    kq, msg = chay("OEE hôm qua TMS theo line", "2026-10-20", "2026-10-20", rows=rows)
    u = msg[1]["content"] if msg else ""
    check("D prompt co khoi GHI CHÚ ĐÃ HIỂN THỊ", "GHI CHÚ ĐÃ HIỂN THỊ" in u and "KHÔNG lặp lại" in u, u[-600:])
    check("D prompt chua dong canh bao da gop (mot lan)", u.count("hiếm gặp ở line này") == 1)
    data_notes.begin()
    kq, msg = chay("OEE hôm qua TMS theo line", "2026-10-20", "2026-10-20")
    check("D khong ghi chu -> khong khoi", msg and "GHI CHÚ ĐÃ HIỂN THỊ" not in msg[1]["content"])
    run_oee()
    g = data_notes._gop_op_vuot
    data_notes._gop_op_vuot = lambda *a, **k: 1 / 0
    try:
        w4 = data_notes.warnings(True, False)
    finally:
        data_notes._gop_op_vuot = g
    check("D gop loi -> 3 dong nhu cu (khong mat canh bao)", len(w4) == 3, w4)


# ------------------------------------------------------------------ E. lap (ham thuan)
def phan_e():
    t = K.lap("CHINH 900", khung="KHUNG", mac_dinh_ky="ℹ️ MDK", truoc_chinh=["ℹ️ H74"],
              ghi_chu=["ℹ️ Số vô lý: 150,00", "⚠️ cat"], cuoi=["🕒 lay luc", "Bộ lọc đã dùng: x."])
    # S1 22/10: cau mac dinh ky giai thich ky -> NGAY SAU khung (khung luon dau)
    check("E thu tu 6 phan", t == "KHUNG\n\nℹ️ MDK\n\nℹ️ H74\n\nCHINH 900\n\nℹ️ Số vô lý: 150,00\n⚠️ cat\n\n"
                                "🕒 lay luc\nBộ lọc đã dùng: x.", t)
    check("E phan rong bi bo", K.lap("  X  ", khung="", ghi_chu=[None, "", "  "], cuoi=[]) == "X")
    check("E chi khung", K.lap("", khung="K") == "K")
    check("E rac khong vo", K.lap(None, khung=None, ghi_chu=None, cuoi=None) == "")


def phan_e2():
    # lap_payload: MOT cho lap, luon bo khoa noi bo
    p = {"chat_text": "CHINH", K.KHOA_PHAN: {"khung": "KH", "mac_dinh_ky": "ℹ️ MDK", "ghi_chu": ["ℹ️ n"]},
         "_time_note": "ℹ️ MDK", "time_note_first": True}
    check("E2 lap_payload lap", K.lap_payload(p) is True and p["chat_text"] == "KH\n\nℹ️ MDK\n\nCHINH\n\nℹ️ n", p)
    check("E2 lap_payload bo khoa noi bo", K.KHOA_PHAN not in p and "_time_note" not in p, p)
    check("E2 co khung -> time_note_first False", p["time_note_first"] is False)
    p = {"chat_text": "CHINH", K.KHOA_PHAN: {"mac_dinh_ky": "ℹ️ MDK"}, "_time_note": "ℹ️ MDK", "time_note_first": True}
    K.lap_payload(p)
    check("E2 khong khung + MDK dau -> time_note_first True", p["time_note_first"] is True
          and p["chat_text"].startswith("ℹ️ MDK"), p)
    p = {"chat_text": "X", "_time_note": "t"}
    check("E2 khong co phan -> khong doi chu, van bo khoa", K.lap_payload(p) is False and p == {"chat_text": "X"}, p)
    check("E2 rac khong vo", K.lap_payload(None) is False and K.lap_payload({K.KHOA_PHAN: "x"}) is False)
    # _khung_tu_ke_hoach: chung cho moi duong co du lieu
    kh = appmod._khung_tu_ke_hoach({"entity": "oee", "filters": {"factoryCode": "TMS", "from": iso(T - timedelta(days=1)),
                                                                  "to": iso(T - timedelta(days=1))}}, "vi")
    check("E2 khung tu ke hoach: chi so + nha may + ky", kh.startswith("**OEE** · ") and
          ("hôm qua %s" % d(T - timedelta(days=1))) in kh, kh)
    kh = appmod._khung_tu_ke_hoach({"entity": "serial_count", "filters": {"factoryCode": "TMS"}}, "en")
    check("E2 khung khong ky -> hien tai, tinh den", kh.startswith("**Serial count** · ") and "current, as of" in kh,
          kh)
    check("E2 khung ke hoach rac khong vo", isinstance(appmod._khung_tu_ke_hoach("x", "vi"), str))


# ------------------------------------------------------------------ F. qua /analyze
HQ = T - timedelta(days=1)


class Ra:
    kieu = "oee"     # "oee" | "rong"
    bat = []
    td = False       # planner bao time_defaulted (cau khong neu ky)


async def planner_gia(request):
    Planner.requests.append(request)
    dec = {"entity": "oee", "action": "statistic", "group_by": ["line"], "order_by": None, "limit": None,
           "metrics": None, "template_id": "x", "adapter": "oee", "viz": "table",
           "filters": {"factoryCode": "TMS", "from": iso(HQ), "to": iso(HQ)}}
    if Ra.kieu == "rong":
        return {"data": [], "count": 0, "_execution_plan": dec, "_semantic_plan": None}
    rows = [{"line": "RA01", "oa_pct": 90.0, "op_pct": 150.0, "oq_pct": 99.0, "oee_pct": 133.65},
            {"line": "BA00", "oa_pct": 88.0, "op_pct": 120.0, "oq_pct": 98.0, "oee_pct": 103.49}]
    # Ghi chu nhu oee_service ghi that (Số vô lý + B60 theo line)
    data_notes.mark_note("Số vô lý: RA01 OP 150,00% > 100% — lịch làm việc MES có 1 ngày (600 phút), lượt quét có ở "
                         "1 ngày; BA00 OP 120,00% > 100% — lịch làm việc MES có 1 ngày (600 phút), lượt quét có ở 1 "
                         "ngày; kiểm tra lịch làm việc.",
                         "Implausible figure: RA01 OP 150.00% > 100% — MES work calendar has 1 day(s) (600 min), scans "
                         "on 1 day(s); BA00 OP 120.00% > 100% — MES work calendar has 1 day(s) (600 min), scans on 1 "
                         "day(s); check the work calendar.",
                         gop={"vai": "so", "muc": [
                             ("RA01", "RA01 OP 150,00% > 100% — lịch làm việc MES có 1 ngày (600 phút), lượt quét có "
                                      "ở 1 ngày",
                              "RA01 OP 150.00% > 100% — MES work calendar has 1 day(s) (600 min), scans on 1 day(s)"),
                             ("BA00", "BA00 OP 120,00% > 100% — lịch làm việc MES có 1 ngày (600 phút), lượt quét có "
                                      "ở 1 ngày",
                              "BA00 OP 120.00% > 100% — MES work calendar has 1 day(s) (600 min), scans on 1 day(s)")],
                             "them": ("", ""), "dau": ("Số vô lý: ", "Implausible figure: "),
                             "duoi": ("kiểm tra lịch làm việc.", "check the work calendar.")})
    osv._ghi_chu_op_line(rows, "FAC01")
    out = {"data": rows, "count": len(rows), "_execution_plan": dec, "_semantic_plan": None}
    if Ra.td:
        out["time_defaulted"] = {"from": iso(HQ), "to": iso(HQ)}
    return out


LLM_TRA = {"vi": "OEE cao nhất là RA01 với **133,65%**.", "en": "Highest OEE is RA01 at **133.65%**.",
           "ko": "최고 OEE는 RA01 **133.65%**입니다."}


class Llm:
    song = True
    loc = "vi"
    cau = None       # thay cau LLM (H: cau co so la)


async def analysis_gia(**kw):
    if Llm.song:
        from app.ai import kiem_so
        kiem_so.danh_dau_llm()      # nhu synthesis._groq_call tra chu that
    return (Llm.cau or LLM_TRA[Llm.loc]) if Llm.song else None


# E632 (E300/E312): the fake LLM returns a real ticket whose thoi_gian names
# yesterday in the question's own language (like test_ton_khong_ky._khung_that).
# A scripted old plan carries no frame, so _validate drops its args.from/to
# and the app asks the period back; the period must come from the ticket.
TG_HQ = {"vi": "hôm qua", "en": "yesterday", "ko": "\uc5b4\uc81c"}


def phieu_hq(locale):
    return {"loai_cau": "du_lieu", "cong_cu": "oee", "chi_so": ["oee"],
            "thoi_gian": {"kieu": "ky_lich", "nguyen_van": TG_HQ[locale],
                          "don_vi": "ngay", "vi_tri": "truoc"}}


def hoi(client, text, locale, sid, phieu=None):
    Groq.plan = phieu if phieu is not None else phieu_hq(locale)
    for k in [k for k in FC.store if k.startswith("toolsel:") or k.startswith("session:")]:
        FC.store.pop(k, None)
    Ctx.saved = {}
    Planner.requests = []
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", "locale": locale, "session_id": sid,
                                                                    "factoryCode": "TMS"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:  # noqa: BLE001
        return r.status_code, {}


KHUNG_KY = {"vi": "hôm qua %s" % d(HQ), "en": "yesterday %s" % d(HQ), "ko": "어제 %s" % d(HQ)}
BO_LOC = {"vi": "Bộ lọc đã dùng", "en": "Filters used", "ko": "사용한 필터"}  # chi bang rong; BAI56: ko day du (truoc: tieng Anh)
CAU = {"vi": "OEE hôm qua TMS theo line", "en": "OEE yesterday TMS by line", "ko": "어제 TMS 라인별 OEE"}


def phan_f(nhan=""):
    """Tra so loi cua RIENG phan nay (dot bien G can biet)."""
    global fails
    truoc = fails
    client = TestClient(appmod.app, raise_server_exceptions=False)
    goc_exec, goc_an = Planner.execute, synthesis.generate_analysis
    Planner.execute = staticmethod(planner_gia)
    synthesis.generate_analysis = analysis_gia
    try:
        for loc in ("vi", "en", "ko"):
            Llm.loc = loc
            for nhanh in ("llm", "du_phong", "rong"):
                Ra.kieu = "rong" if nhanh == "rong" else "oee"
                Llm.song = nhanh == "llm"
                code, b = hoi(client, CAU[loc], loc, "b98-%s-%s%s" % (loc, nhanh, nhan))
                txt = str(b.get("chat_text") or "")
                ten = "F%s %s/%s" % (nhan, loc, nhanh)
                check(ten + " 200 + co chu", code == 200 and bool(txt), (code, b.get("error"), txt[:200]))
                i_k = txt.find(KHUNG_KY[loc])
                check(ten + " khung co ky day du '%s'" % KHUNG_KY[loc], i_k >= 0, txt[:300])
                check(ten + " khung la doan DAU (khong mo dau bang canh bao)",
                      txt.split("\n\n")[0].find(KHUNG_KY[loc]) >= 0 and not txt.startswith(("ℹ️", "⚠️")),
                      txt[:300])
                i_bl = txt.find(BO_LOC[loc])
                if nhanh == "rong":
                    check(ten + " Bộ lọc o cuoi", i_bl > i_k >= 0 and txt.rstrip().endswith("."), txt[-200:])
                else:
                    # cau co so: khong them "Bộ lọc" (khoi nguon da co); phan cuoi = khoi ghi chu
                    check(ten + " khong them dong Bộ lọc (giu pham vi cu)", i_bl < 0, txt[-200:])
                    i_bl = len(txt)
                if nhanh == "rong":
                    i_c = max(txt.find("Chưa có"), txt.find("No "), txt.find("데이터가 아직 없습니다"), txt.find("기록이 없습니다"))  # BAI56: ko day du
                    check(ten + " cau rong sau khung, truoc bo loc", i_k < i_c < i_bl, txt)
                    continue
                if nhanh == "llm":
                    i_c = txt.find(LLM_TRA[loc])
                    check(ten + " cau LLM nguyen van mot lan", txt.count(LLM_TRA[loc]) == 1, txt)
                else:
                    # BAI 49: du phong ko bang tieng Han (mot bo dung voi chan_so.cau_mau), khong roi ve en
                    i_c = max(txt.find("Đã lấy 2 dòng"), txt.find("Fetched 2 rows"), txt.find("데이터 2행을 가져왔습니다"))
                    check(ten + " du phong khong roi ve en", loc != "ko" or "Fetched" not in txt, txt)
                    check(ten + " tom tat du phong co mat", i_c >= 0, txt)
                i_n = txt.find("ℹ️")
                check(ten + " thu tu khung < chinh < ghi chu < bo loc", 0 <= i_k < i_c < i_n < i_bl,
                      (i_k, i_c, i_n, i_bl, txt))
                so = "OP 150,00%" if loc == "vi" else "OP 150.00%"
                check(ten + " canh bao con, so nguyen van, moi line mot lan trong ghi chu",
                      txt.count(so) == 1 and txt[i_n:i_bl].count("RA01") == 1 and txt[i_n:i_bl].count("BA00") == 1,
                      txt[i_n:])
                check(ten + " khong con dong B60 rieng", "OP vượt 100 %" not in txt and "has OP above" not in txt
                      and "OP 100% 초과" not in txt, txt)
        # Reverse case: a ticket with no period still asks the period back.
        code, b = hoi(client, CAU["vi"], "vi", "b98-khong-ky%s" % nhan,
                      phieu={"loai_cau": "du_lieu", "cong_cu": "oee", "chi_so": ["oee"]})
        txt = str(b.get("chat_text") or "")
        check("F%s vi/khong-ky van hoi lai ky" % nhan,
              code == 200 and txt.startswith("Bạn muốn xem số liệu"), txt[:200])
    finally:
        Planner.execute, synthesis.generate_analysis = goc_exec, goc_an
    return fails - truoc


# ------------------------------------------------------------------ H. KIEM_SO_CHAN=1 (chan chi tren cau chinh)
BIA_H = {"vi": "OEE cao nhất là RA01 với **777%**.", "en": "Highest OEE is RA01 at **777%**.",
         "ko": "최고 OEE는 RA01 **777%**입니다."}
SACH_H = {"vi": "OEE cao nhất là RA01.", "en": "Highest OEE is RA01.", "ko": "최고 OEE는 RA01입니다."}


class GiaViet:
    tra = None
    goi = 0

    @staticmethod
    async def chat(messages, max_tokens=None):
        GiaViet.goi += 1
        return GiaViet.tra


def phan_h(nhan=""):
    global fails
    truoc = fails
    client = TestClient(appmod.app, raise_server_exceptions=False)
    goc = (Planner.execute, synthesis.generate_analysis, synthesis._groq_chat, os.environ.get("KIEM_SO_CHAN"))
    Planner.execute = staticmethod(planner_gia)
    synthesis.generate_analysis = analysis_gia
    synthesis._groq_chat = GiaViet.chat
    os.environ["KIEM_SO_CHAN"] = "1"
    Ra.kieu, Llm.song = "oee", True
    try:
        for loc in ("vi", "en", "ko"):
            Llm.loc, Llm.cau = loc, BIA_H[loc]
            for hd, tra in (("viet_lai", SACH_H[loc]), ("cau_mau", BIA_H[loc])):
                GiaViet.tra, GiaViet.goi = tra, 0
                code, b = hoi(client, CAU[loc], loc, "b98h-%s-%s%s" % (loc, hd, nhan))
                txt = str(b.get("chat_text") or "")
                ten = "H%s %s/%s" % (nhan, loc, hd)
                doan = txt.split("\n\n")
                check(ten + " 200, da goi viet lai 1 lan", code == 200 and GiaViet.goi == 1, (code, GiaViet.goi))
                check(ten + " so la 777 khong lot", "777" not in txt and "777" not in json.dumps(b.get("blocks"),
                                                                                                 ensure_ascii=False),
                      txt)
                check(ten + " khung van la doan DAU, ky day du", KHUNG_KY[loc] in doan[0] and " · " in doan[0], txt)
                i_n = txt.find("ℹ️")
                if hd == "viet_lai":
                    i_c = txt.find(SACH_H[loc])
                    check(ten + " cau viet lai mot lan", txt.count(SACH_H[loc]) == 1, txt)
                else:
                    from app.ai import chan_so
                    i_c = max(txt.find(chan_so._DAU_MAU[loc]), txt.find(chan_so._CO_DINH_BANG[loc]))
                    check(ten + " cau mau / co dinh thay cau chinh", i_c > 0, txt)
                check(ten + " thu tu khung < chinh < ghi chu", 0 < i_c < i_n, (i_c, i_n, txt))
                so = "OP 150,00%" if loc == "vi" else "OP 150.00%"
                check(ten + " ghi chu con nguyen (so dung, moi line mot lan)", txt.count(so) == 1
                      and txt[i_n:].count("RA01") == 1 and txt[i_n:].count("BA00") == 1, txt[i_n:])
    finally:
        Planner.execute, synthesis.generate_analysis, synthesis._groq_chat = goc[:3]
        Llm.cau = None
        if goc[3] is None:
            os.environ.pop("KIEM_SO_CHAN", None)
        else:
            os.environ["KIEM_SO_CHAN"] = goc[3]
    return fails - truoc


# ------------------------------------------------------------------ I. time_defaulted ngay sau khung
def phan_i():
    client = TestClient(appmod.app, raise_server_exceptions=False)
    goc = (Planner.execute, synthesis.generate_analysis)
    Planner.execute = staticmethod(planner_gia)
    synthesis.generate_analysis = analysis_gia
    Ra.kieu, Ra.td, Llm.song, Llm.loc = "oee", True, True, "vi"
    try:
        # planner gia bao time_defaulted (cau nao duoc mac dinh ky la viec cua planner — o day chi kiem cach lap)
        code, b = hoi(client, CAU["vi"], "vi", "b98-td")
        txt = str(b.get("chat_text") or "")
        doan = txt.split("\n\n")
        check("I 200", code == 200, code)
        check("I khung la doan dau", KHUNG_KY["vi"] in doan[0], txt[:300])
        check("I cau mac dinh ky NGAY SAU khung", len(doan) > 1 and doan[1].startswith("ℹ️ Câu hỏi không nêu mốc"),
              txt[:400])
        check("I time_note_first False (khung dung dau)", b.get("time_note_first") is False, b.get("time_note_first"))
        check("I khong lo khoa noi bo", "_phan_tl" not in b and "_time_note" not in b, sorted(b))
        blk = json.dumps(b.get("blocks"), ensure_ascii=False)
        i_k, i_td = blk.find(KHUNG_KY["vi"]), blk.find("Câu hỏi không nêu mốc")
        check("I blocks: khung truoc cau mac dinh ky", 0 <= i_k < i_td, blk[:400])
    finally:
        Planner.execute, synthesis.generate_analysis = goc
        Ra.td = False


# ------------------------------------------------------------------ J. duong tra som co du lieu
def phan_j(nhan=""):
    global fails
    truoc = fails
    from app.adapters import dem_serial_service as dss, truy_vet_service as tvs
    client = TestClient(appmod.app, raise_server_exceptions=False)
    goc = (dss.chay, tvs.chay)

    async def ds_gia(plan):
        return {"chat_text": "Máy M1 có **12** serial.", "rows": [{"may": "M1", "ngay": iso(T), "gio_tu": "08:00",
                                                                     "gio_den": "09:00", "so_serial": 12}]}

    async def tv_gia(plan):
        return {"chat_text": "Mã ABC123 qua **2** công đoạn.", "rows": [{"cong_doan": "A"}, {"cong_doan": "B"}],
                "factory": "FAC01", "snapshot": None}
    dss.chay, tvs.chay = ds_gia, tv_gia
    try:
        Groq.plan = None
        for ten, plan, mo, chinh in (
                ("dem serial", {"kind": "data", "tool": "dem_serial", "args": {"machine": "M1"}},
                 ("**Số serial** · ", "hôm nay %s" % d(T)), "Máy M1 có **12** serial."),
                ("truy vet", {"kind": "data", "tool": "truy_vet", "args": {"ma": "ABC123"}},
                 ("**Truy vết** · ", "hiện tại lúc"), "Mã ABC123 qua **2** công đoạn.")):
            for k in [k for k in FC.store if k.startswith("toolsel:") or k.startswith("session:")]:
                FC.store.pop(k, None)
            NS["Groq"].plan = plan
            Ctx.saved = {}
            r = goi_analyze(client, "/analyze", json={"input": "đếm serial máy M1 hôm nay" if ten == "dem serial" else
                                              "truy vết nhãn ABC123", "context": {"mesToken": "token-test-b111-gia", "locale": "vi",
                                                                                "session_id": "b98j-" + ten + nhan,
                                                                                "factoryCode": "TMS"}},
                            headers={"Authorization": "Bearer " + API_KEY})
            b = r.json() if r.status_code == 200 else {}
            txt = str(b.get("chat_text") or "")
            doan = txt.split("\n\n")
            check("J%s %s: khung dau (%s)" % (nhan, ten, mo[0]), doan[0].startswith(mo[0]) and mo[1] in doan[0],
                  (r.status_code, (b.get("intent") or {}), txt[:300]))
            check("J%s %s: cau chinh nguyen van sau khung" % (nhan, ten), len(doan) > 1 and doan[1] == chinh, txt)
            check("J%s %s: khong lo khoa noi bo" % (nhan, ten), "_phan_tl" not in b, sorted(b))
        # Hoi ve bang vua xem: co ky -> khung; khong ky -> giu nhu cu
        bang = [{"lineCode": "L1", "qty": 100}, {"lineCode": "L2", "qty": 80}]
        for co_ky in (True, False):
            sid = "b98j-ab-%s%s" % (co_ky, nhan)
            for k in [k for k in FC.store if k.startswith("toolsel:") or k.startswith("session:")]:
                FC.store.pop(k, None)
            FC.store["session:%s:last_result" % sid] = list(bang)
            Ctx.saved = {"factory_code": "TMS", "last_entity": "production"}
            if co_ky:
                Ctx.saved.update({"last_time_from": iso(HQ), "last_time_to": iso(HQ)})
            NS["Groq"].plan = {"kind": "about_result"}
            r = goi_analyze(client, "/analyze", json={"input": "trong bảng vừa rồi line nào cao nhất",
                                              "context": {"mesToken": "token-test-b111-gia", "locale": "vi", "session_id": sid, "factoryCode": "TMS"}},
                            headers={"Authorization": "Bearer " + API_KEY})
            b = r.json() if r.status_code == 200 else {}
            txt = str(b.get("chat_text") or "")
            doan = txt.split("\n\n")
            if co_ky:
                check("J%s bang cu co ky: khung dau" % nhan, doan[0].startswith("**Sản lượng** · ")
                      and ("hôm qua %s" % d(HQ)) in doan[0], (r.status_code, txt[:300]))
                check("J%s bang cu co ky: cau tra loi sau khung" % nhan, doan[-1] == "tra loi bang cu gia", txt)
            else:
                check("J%s bang cu khong ky: khong khung, giu nhu cu" % nhan, txt == "tra loi bang cu gia", txt)
            check("J%s bang cu: khong lo khoa noi bo" % nhan, "_phan_tl" not in b, sorted(b))
    finally:
        dss.chay, tvs.chay = goc
    return fails - truoc


def phan_k():
    """Ghi chu DW (_dw_oee_after) gop cung co che gop: line co dong "Số vô lý" -> ly do noi vao dong do, khong dong rieng."""
    data_notes.begin()
    data_notes.mark_note("Số vô lý: RA01 OP 150,00%; kiểm tra lịch làm việc.", "Implausible figure: RA01 OP 150.00%; "
                         "check the work calendar.",
                         gop={"vai": "so", "muc": [("RA01", "RA01 OP 150,00%", "RA01 OP 150.00%")], "them": ("", ""),
                              "dau": ("Số vô lý: ", "Implausible figure: "),
                              "duoi": ("kiểm tra lịch làm việc.", "check the work calendar.")})
    osv._ghi_chu_op_line([{"line": "RA01", "op_pct": 150.0}], "FAC01")
    rows = [{"line": "RA01", "op_pct": 150.0, "plan_qty": 5}]
    OeeService._dw_oee_after(rows, "TMS")
    w = data_notes.warnings(True, False)
    j = "\n".join(w)
    check("K DW gop: mot dong OP cho RA01", sum(1 for x in w if "RA01" in x) == 1, w)
    check("K DW gop: so 150,00% con, ly do DW co mat", "150,00%" in j and "tact × sản lượng" in j, w)
    check("K DW gop: plan_qty None nhu cu", rows[0]["plan_qty"] is None)
    # Khong co dong "Số vô lý" -> ghi chu DW nguyen van nhu cu (kem so)
    data_notes.begin()
    OeeService._dw_oee_after([{"line": "RA01", "op_pct": 150.0}], "TMS")
    w = data_notes.warnings(True, False)
    check("K DW khong gop: nguyen van", len(w) == 1 and "RA01 OP 150,00%" in w[0] and "tact × sản lượng" in w[0], w)


# ------------------------------------------------------------------ G. dot bien
def phan_g():
    global fails, total
    goc_lap, goc_khung = K.lap, K.dong_khung

    def lap_ghi_chu_dau(chinh, khung=None, mac_dinh_ky=None, truoc_chinh=(), ghi_chu=(), cuoi=()):
        return goc_lap(chinh, khung=None, mac_dinh_ky=mac_dinh_ky,
                       truoc_chinh=list(ghi_chu or []) + [khung or ""] + list(truoc_chinh or []), cuoi=cuoi)

    for ten, vá in (("ghi chu len dau", ("lap", lap_ghi_chu_dau)),
                    ("bo dong khung", ("dong_khung", lambda *a, **k: ""))):
        f0, t0 = fails, total
        setattr(K, vá[0], vá[1])
        try:
            loi = phan_f("-dotbien")
        finally:
            K.lap, K.dong_khung = goc_lap, goc_khung
        fails, total = f0, t0           # loi cua ban dot bien khong tinh vao ket qua that
        check("G dot bien '%s' -> F phai HONG (%d loi)" % (ten, loi), loi > 0)
    # Thu tu cu (lap TRUOC chan: chan thay ca van ban da lap) -> H phai HONG
    from app.ai import chan_so
    goc_xl = chan_so.xu_ly

    async def xu_ly_sau_lap(payload, question, locale):
        K.lap_payload(payload)
        return await goc_xl(payload, question, locale)
    f0, t0 = fails, total
    chan_so.xu_ly = xu_ly_sau_lap
    try:
        loi = phan_h("-dotbien")
    finally:
        chan_so.xu_ly = goc_xl
    fails, total = f0, t0
    check("G dot bien 'lap truoc chan' -> H phai HONG (%d loi)" % loi, loi > 0)
    # Duong tra som khong qua lap_payload (bo khoa) -> J phai HONG
    goc_lp = K.lap_payload

    def lp_bo(payload):
        if isinstance(payload, dict):
            payload.pop(K.KHOA_PHAN, None)
            payload.pop("_time_note", None)
        return False
    f0, t0 = fails, total
    K.lap_payload = lp_bo
    try:
        loi = phan_j("-dotbien")
    finally:
        K.lap_payload = goc_lp
    fails, total = f0, t0
    check("G dot bien 'tra som khong lap' -> J phai HONG (%d loi)" % loi, loi > 0)


logging.disable(logging.CRITICAL)
install()
try:
    phan_a()
    phan_b()
    phan_c()
    phan_d()
    phan_e()
    phan_e2()
    loi_f = phan_f()
    loi_f += phan_h()
    phan_i()
    loi_f += phan_j()
    phan_k()
    if loi_f == 0:
        _in = sys.stdout
        sys.stdout = io.StringIO()      # SAI cua ban dot bien khong in ra (run_all doc dong SAI)
        try:
            phan_g()
        finally:
            _g_out, sys.stdout = sys.stdout.getvalue(), _in
        for dong in _g_out.splitlines():
            if dong.startswith("SAI ") and dong.startswith("SAI  G"):
                print(dong)
    else:
        print("bo qua dot bien vi ban goc SAI")
finally:
    restore()

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
