# -*- coding: utf-8 -*-
"""B98 + B101 tester doc lap (S1T) — trinh tu cau tra loi co du lieu qua /analyze.

Chu SP: (1) dong KHUNG do ma dung (chi so · nha may · ky tu du lieu, moc dau + cuoi / den gio) -> (2) so / cau chinh
-> (3) nhan xet + ghi chu gop mot khoi, moi canh bao mot lan -> (4) do tuoi 🕒 + bo loc. Moi nhanh co ky; LLM khong tu
viet ky; cau "chua ho tro" theo ngon ngu nguoi hoi. S1 chot: chan_so chi thay cau chinh (lap SAU chan); duong tra som
co du lieu qua ham lap; time_defaulted ngay sau khung.

Nhom kiem (doc lap voi test_b98_synthesis.py — LLM gia o tang groq_keys.chat_async, synthesis.generate_analysis THAT):
  T1 trinh tu 4 phan theo VI TRI chuoi, vi / en / ko x nhanh: LLM, du phong (LLM chet), bang rong, dung may
     (loss_time), dem serial (dich vu that, MES gia), truy vet, bang cu (about_result), nguong gia dinh.
  T2 ky dung (dong ho co dinh 21/10/2026 14:37 VN): hom nay "tinh den 14:37", hom qua, tuan nay cat toi hom nay,
     thang tron (thang truoc / thang nay), khoang tuy y.
  T3 ghi chu: canh bao OP > 100 % khong lap (moi line mot lan, khong dong B60 rieng), so trong ghi chu nguyen van.
  T4 KIEM_SO_CHAN=1 + so la: so la bi chan, khung + ghi chu con nguyen, dung thu tu.
  T5 khong lo _phan_tl / _time_note: 200, status >= 400 (502 / 400), raw dict, lap loi, lap_payload loi.
  T6 "chua ho tro": prompt gui LLM cho vi / ko khong chua "not supported yet"; cau gia vi / ko giu nguyen ngon ngu.
  T7 so: moi so trong cau (tru ngay / gio cua khung) lay nguyen tu du lieu gia.
  T8 time_defaulted ngay sau khung.
  T9 dot bien (ban sao Backend trong tempfile.mkdtemp): ghi chu len dau, lap truoc chan, bo khung o duong tra som
     (serial / truy vet / bang cu / nguong), LLM tu in ky -> ban sao phai HONG.

0 Groq / 0 MES / 0 DB. Chay tu Backend: python tests/test_b98_tester.py. B98T_CON=1 -> chi chay ban goc (dung cho dot
bien), khong de quy.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
LA_CON = os.environ.get("B98T_CON") == "1"
SRC = open(os.path.join(HERE, "test_dinh_tuyen_chung.py"), encoding="utf-8").read()
CUT = SRC.index("logging.disable(logging.NOTSET)")
NS = {"__name__": "dtc", "__file__": os.path.join(HERE, "test_dinh_tuyen_chung.py")}
exec(compile(SRC[:CUT], "test_dinh_tuyen_chung(phan dau)", "exec"), NS)  # noqa: S102
os.environ.pop("KIEM_SO_CHAN", None)

install, restore, TestClient, appmod, Planner, Groq, FC, Ctx = (NS[k] for k in (
    "install", "restore", "TestClient", "appmod", "Planner", "Groq", "FC", "Ctx"))
API_KEY = NS["API_KEY"]

from fastapi.responses import JSONResponse  # noqa: E402

import _mig_plan as mp  # noqa: E402
import _ticket_plan as _tp  # noqa: E402  (GS E699: legacy plan -> ticket, as in test_dinh_tuyen_chung)
import _ticket as tk  # noqa: E402  (T1c: prod-shaped ticket carrying an hour frame)
from app.adapters import data_notes  # noqa: E402
from app.adapters import dem_serial_service as DSS  # noqa: E402
from app.adapters import oee_service as osv  # noqa: E402
from app.adapters import truy_vet_service as TVS  # noqa: E402
from app.adapters.oee_service import SCAN_PATH, _Rows, get_oee_service  # noqa: E402
from app.ai import groq_keys, khung_tra_loi as K, synthesis  # noqa: E402
from app.dw import gio_vn  # noqa: E402

GEN_THAT = synthesis.generate_analysis
fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


# ------------------------------------------------------------------ dong ho co dinh
VN = timezone(timedelta(hours=7))
UTC = timezone.utc
NOW = datetime(2026, 10, 21, 14, 37, 12, tzinfo=VN)   # thu Tu
HN = NOW.date()
HQ = HN - timedelta(days=1)
GIO_GOC = gio_vn.bay_gio


def gio_gia(now=None):
    return NOW if now is None else GIO_GOC(now)


def d(x):
    return x.strftime("%d/%m/%Y")


def iso(x):
    return x.isoformat()


# ------------------------------------------------------------------ LLM gia (tang groq_keys.chat_async)
LLM_CAU = {"vi": "OEE cao nhất là RA01 với **133,65%**.", "en": "Highest OEE is RA01 at **133.65%**.",
           "ko": "최고 OEE는 RA01 **133.65%**입니다."}


class LLM:
    chet = False
    cau = None          # thay cau tra loi (T4: so la)
    viet_lai = None     # cau viet lai (chan_so)
    prompts = []
    loc = "vi"


def _co_dan_khung(u):
    # LLM gia NGHE LOI prompt: duoc bao "he thong da gan dong khung" thi khong tu viet ky; khong thi tu viet ky o dau
    return "dòng khung" in u or "header line" in u


def _ky_trong_prompt(u):
    for dong in u.splitlines():
        for dau in ("Kỳ dữ liệu đang xem (hệ thống đã tính sẵn từ dữ liệu): ", "Kỳ dữ liệu đang xem: ",
                    "Period of this data (computed by the system from the data): ", "Period of this data: "):
            if dong.startswith(dau):
                return dong[len(dau):].strip()
    return None


async def chat_gia(payload, timeout=None):
    msgs = payload.get("messages") or []
    he = str(msgs[0].get("content")) if msgs else ""
    if "CONG CU:" in he:
        return await Groq.chat_async(payload, timeout)
    u = str(msgs[-1].get("content")) if msgs else ""
    LLM.prompts.append((he, u))
    if "You correct a factory-data answer" in he:
        return {"choices": [{"message": {"content": LLM.viet_lai or ""}}]}
    if LLM.chet:
        raise RuntimeError("Groq 429 gia")
    cau = LLM.cau or LLM_CAU[LLM.loc]
    if not _co_dan_khung(u):
        ky = _ky_trong_prompt(u)
        if ky:
            cau = "Kỳ dữ liệu: %s (không phải hôm qua).\n\n%s" % (ky, cau)
    return {"choices": [{"message": {"content": cau}}]}


# ------------------------------------------------------------------ planner gia
NOTE_SO_VI = ("Số vô lý: RA01 OP 150,00% > 100% — lịch làm việc MES có 1 ngày (600 phút); BA00 OP 120,00% > 100% — "
              "lịch làm việc MES có 1 ngày (600 phút); kiểm tra lịch làm việc.")
NOTE_SO_EN = ("Implausible figure: RA01 OP 150.00% > 100% — MES work calendar has 1 day(s) (600 min); BA00 OP 120.00% > "
              "100% — MES work calendar has 1 day(s) (600 min); check the work calendar.")
ROWS_OEE = [{"line": "RA01", "oa_pct": 90.0, "op_pct": 150.0, "oq_pct": 99.0, "oee_pct": 133.65},
            {"line": "BA00", "oa_pct": 88.0, "op_pct": 120.0, "oq_pct": 98.0, "oee_pct": 103.49}]
ROWS_LOSS = [{"line": "RA01", "loss_reason": "Thay khuôn", "loss_minutes": 125},
             {"line": "BA00", "loss_reason": "Chờ vật tư", "loss_minutes": 47}]


class P:
    entity = "oee"
    f = iso(HQ)
    t = iso(HQ)
    rong = False
    td = False
    cu = False          # du lieu MES lay luc da cu (🕒)
    ghi_chu_op = True


async def planner_gia(request):
    Planner.requests.append(request)
    dec = {"entity": P.entity, "action": "statistic", "group_by": ["line"], "order_by": None, "limit": None,
           "metrics": None, "template_id": "x", "adapter": "oee", "viz": "table",
           "filters": {"factoryCode": "TMS", "from": P.f, "to": P.t}}
    if P.cu:
        data_notes.mark_fetch(time.time() - 3600)
    if P.rong:
        return {"data": [], "count": 0, "_execution_plan": dec, "_semantic_plan": None}
    rows = [dict(r) for r in (ROWS_LOSS if P.entity == "loss_time" else ROWS_OEE)]
    if P.entity == "oee" and P.ghi_chu_op:
        data_notes.mark_note(NOTE_SO_VI, NOTE_SO_EN, gop={
            "vai": "so", "muc": [("RA01", "RA01 OP 150,00% > 100% — lịch làm việc MES có 1 ngày (600 phút)",
                                  "RA01 OP 150.00% > 100% — MES work calendar has 1 day(s) (600 min)"),
                                 ("BA00", "BA00 OP 120,00% > 100% — lịch làm việc MES có 1 ngày (600 phút)",
                                  "BA00 OP 120.00% > 100% — MES work calendar has 1 day(s) (600 min)")],
            "them": ("", ""), "dau": ("Số vô lý: ", "Implausible figure: "),
            "duoi": ("kiểm tra lịch làm việc.", "check the work calendar.")})
        osv._ghi_chu_op_line(rows, "FAC01")   # ghi chu B60 theo line THAT (gop vao dong "Số vô lý")
    out = {"data": rows, "count": len(rows), "_execution_plan": dec, "_semantic_plan": None}
    if P.td:
        out["time_defaulted"] = {"from": P.f, "to": P.t}
    return out


def _don_phien():
    for k in [k for k in FC.store if k.startswith("toolsel:") or k.startswith("session:")]:
        FC.store.pop(k, None)


SID = [0]


def hoi(client, text, locale, plan, saved=None, bang=None):
    SID[0] += 1
    sid = "b98t-%d" % SID[0]
    # GS E699 (a), pattern GS E674: the legacy data plan carries its period only in
    # args.from/to. On the ticket path those model dates are dropped and a range built
    # from them is cut by kiem_khung (its cum_ky is not a substring of the question), so
    # every data case was answered with the period ask-back instead of the figure.
    # Supplement through real paths only: the plan becomes a ticket via _ticket_plan
    # (to_legacy_obj -> kiem_khung stays the app's own), and the plan's own period rides
    # the saved context, which select() inherits (_inherited period) exactly as for a
    # follow-up turn. Expectations unchanged.
    if isinstance(plan, dict) and plan.get("kind") == "data" \
            and (plan.get("args") or {}).get("from") and (plan.get("args") or {}).get("to"):
        _args = plan["args"]
        saved = dict(saved or {})
        saved.setdefault("factory_code", _args.get("factory") or "TMS")
        saved.setdefault("last_time_from", _args["from"])
        saved.setdefault("last_time_to", _args["to"])
        if plan.get("entity"):
            saved.setdefault("last_entity", plan["entity"])
        plan = _tp.to_ticket(plan)
    Groq.plan = plan
    _don_phien()
    if bang is not None:
        FC.store["session:%s:last_result" % sid] = json.loads(json.dumps(bang))
    Ctx.saved = dict(saved or {})
    Planner.requests = []
    LLM.prompts = []
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", "locale": locale, "session_id": sid,
                                                                    "factoryCode": "TMS"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json(), r.text
    except Exception:  # noqa: BLE001
        return r.status_code, {}, r.text


def plan_data(entity="oee", f=None, t=None):
    return {"kind": "data", "tool": "oee", "entity": entity, "args": {"factory": "TMS", "from": f or P.f,
                                                                       "to": t or P.t}}


# ------------------------------------------------------------------ kiem chung
KY_HQ = {"vi": "hôm qua %s" % d(HQ), "en": "yesterday %s" % d(HQ), "ko": "어제 %s" % d(HQ)}
BO_LOC = ("Bộ lọc đã dùng", "Filters used", "사용한 필터")  # BAI56: ko day du
_RE_NGAY = re.compile(r"\d{2}/\d{2}/\d{4}")
# BAI 49 (S1T): \b khong co giua so va chu Han ("14:37까지": Hangul la \w) -> gio cua dong ho bi dem la so la o ko.
# Ranh gioi theo CHU SO (khong phai \w) dung cho moi ngon ngu.
_RE_GIO = re.compile(r"(?<!\d)\d{2}:\d{2}(?!\d)")
# Cau du phong (LLM chet) theo ngon ngu nguoi hoi — truoc BAI 49 ko roi ve en ("Fetched 2 rows") la LOI, khong ghim
DU_PHONG_2 = {"vi": "Đã lấy 2 dòng", "en": "Fetched 2 rows", "ko": "데이터 2행을 가져왔습니다"}
_RE_SO = re.compile(r"\d+(?:[.,]\d+)*")
_RE_ISO = re.compile(r"\d{4}-\d{2}-\d{2}")


def tong_cot(rows):
    """Tong tung cot so cua bang gia (tom tat du phong in 'tổng: … = N' — so tinh tu du lieu)."""
    out = {}
    for r in rows:
        for k, v in r.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                out[k] = out.get(k, 0) + v
    return list(out.values())


def doan(txt):
    return txt.split("\n\n")


def kiem_khung(ten, txt, ky, chi_so_dau=None):
    """Doan DAU = dong khung: mot dong, co ' · ', co ky; khong mo dau bang canh bao."""
    d0 = doan(txt)[0]
    check(ten + " khung la doan dau, mot dong, co ' · '", "\n" not in d0 and " · " in d0
          and not d0.startswith(("ℹ️", "⚠️", "🕒", "Bộ lọc", "Filters")), txt[:300])
    check(ten + " khung co ky '%s'" % ky, ky in d0, d0)
    if chi_so_dau:
        check(ten + " khung mo dau bang chi so '%s'" % chi_so_dau, d0.startswith(chi_so_dau), d0)
    check(ten + " ky chi xuat hien o khung (LLM khong tu in ky)", txt.count(ky) == 1, txt)
    return d0


def kiem_thu_tu(ten, txt, chinh, ghi_chu=None, tuoi=None, bo_loc=None):
    """Vi tri chuoi: khung (doan 0) < chinh < ghi chu < tuoi < bo loc. Chi so sanh cac moc co mat."""
    i_k = 0
    i_c = txt.find(chinh)
    check(ten + " cau chinh co mat sau khung", i_c > len(doan(txt)[0]), (chinh, txt[:400]))
    moc = [("khung", i_k), ("chinh", i_c)]
    for nhan, x in (("ghi_chu", ghi_chu), ("tuoi", tuoi), ("bo_loc", bo_loc)):
        if x:
            i = txt.find(x)
            check(ten + " %s co mat" % nhan, i >= 0, (x, txt))
            moc.append((nhan, i))
    vt = [i for _n, i in moc]
    check(ten + " thu tu %s" % " < ".join(n for n, _i in moc), vt == sorted(vt) and len(set(vt)) == len(vt),
          (moc, txt))
    if ghi_chu:
        # khoi ghi chu: moi dong ℹ️ / ⚠️ nam SAU cau chinh
        dau_gc = [m.start() for m in re.finditer("ℹ️|⚠️", txt)]
        check(ten + " moi ℹ️/⚠️ nam sau cau chinh", all(i > i_c for i in dau_gc), (dau_gc, i_c, txt))


def so_trong(txt):
    t = _RE_GIO.sub(" ", _RE_NGAY.sub(" ", _RE_ISO.sub(" ", txt)))
    return [x for x in _RE_SO.findall(t)]


def _bien_the(v):
    out = set()
    if isinstance(v, bool) or v is None:
        return out
    if isinstance(v, (int, float)):
        out.add(str(v))
        if float(v).is_integer():
            out.add(str(int(v)))
        for s in ("%.2f" % v, "%.1f" % v):
            out.add(s)
            out.add(s.replace(".", ","))
    elif isinstance(v, str):
        out.update(_RE_SO.findall(v))
    return out


def tap_so(*nguon):
    s = set()
    for x in nguon:
        if isinstance(x, dict):
            for v in x.values():
                s |= tap_so(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                s |= tap_so(v)
        else:
            s |= _bien_the(x)
    return s


def kiem_so_nguon(ten, txt, nguon, bo_doan_dau=True):
    phan = "\n\n".join(doan(txt)[1:]) if bo_doan_dau else txt
    la = [x for x in so_trong(phan) if x not in nguon]
    check(ten + " moi so lay tu du lieu gia", not la, (la, phan[:500]))


# ------------------------------------------------------------------ T1 + T3 + T6 + T7: nhanh LLM / du phong / rong
CAU = {"vi": "OEE hôm qua TMS theo line", "en": "OEE yesterday TMS by line", "ko": "어제 TMS 라인별 OEE"}
CHI_SO_OEE = "**OEE** · "


def phan_t1(client, nhan=""):
    global fails
    truoc = fails
    P.entity, P.f, P.t, P.td, P.cu, P.ghi_chu_op = "oee", iso(HQ), iso(HQ), False, False, True
    for loc in ("vi", "en", "ko"):
        LLM.loc = loc
        for nhanh in ("llm", "du_phong", "rong"):
            P.rong = nhanh == "rong"
            LLM.chet = nhanh == "du_phong"
            code, b, raw = hoi(client, CAU[loc], loc, plan_data())
            txt = str(b.get("chat_text") or "")
            ten = "T1%s %s/%s" % (nhan, loc, nhanh)
            check(ten + " 200 + co chu", code == 200 and bool(txt), (code, txt[:200]))
            kiem_khung(ten, txt, KY_HQ[loc], CHI_SO_OEE)
            check(ten + " khong lo khoa noi bo", "_phan_tl" not in raw and "_time_note" not in raw, sorted(b))
            if nhanh == "rong":
                bl = BO_LOC[{"vi": 0, "en": 1, "ko": 2}.get(loc, 1)]
                kiem_thu_tu(ten, txt, doan(txt)[1] if len(doan(txt)) > 1 else "\0", bo_loc=bl)
                check(ten + " Bộ lọc la doan CUOI", doan(txt)[-1].startswith(bl), txt)
                continue
            so = "OP 150,00%" if loc == "vi" else "OP 150.00%"
            if nhanh == "llm":
                chinh = LLM_CAU[loc]
                check(ten + " cau LLM nguyen van, mot lan", txt.count(chinh) == 1, txt)
                # T6: prompt gui LLM khong ep mau "not supported yet" (vi / ko)
                for he, u in LLM.prompts:
                    if loc in ("vi", "ko"):
                        check(ten + " prompt khong co 'not supported yet'", "not supported yet" not in (he + u).lower())
                check(ten + " co goi LLM tong hop", bool(LLM.prompts))
            else:
                chinh = DU_PHONG_2[loc]
            kiem_thu_tu(ten, txt, chinh, ghi_chu=so)
            # T3: canh bao OP > 100 % mot lan / line, khong dong B60 rieng, so nguyen van
            i_n = txt.find("ℹ️")
            khoi = txt[i_n:]
            check(ten + " T3 'OP 150' mot lan trong ca cau", txt.count(so) == 1, txt)
            check(ten + " T3 RA01 / BA00 mot lan trong khoi ghi chu", khoi.count("RA01") == 1
                  and khoi.count("BA00") == 1, khoi)
            check(ten + " T3 khong con dong B60 rieng", "OP vượt 100 %" not in txt and "has OP above" not in txt
                  and "OP 100% 초과" not in txt, txt)
            check(ten + " T3 khoi ghi chu la MOT doan", khoi.count("\n\n") == 0, khoi)
            goc = NOTE_SO_VI if loc == "vi" else NOTE_SO_EN
            check(ten + " T3 so trong ghi chu = so cua ghi chu goc", sorted(so_trong(khoi)) ==
                  sorted(so_trong(goc)), (so_trong(khoi), so_trong(goc)))
            kiem_so_nguon(ten + " T7", txt, tap_so(ROWS_OEE, NOTE_SO_VI, NOTE_SO_EN, len(ROWS_OEE)))
    LLM.chet = False
    P.rong = False
    return fails - truoc


# ------------------------------------------------------------------ T1b: dung may (loss_time) + do tuoi 🕒
CAU_LOSS = {"vi": "thời gian dừng máy hôm nay TMS theo line", "en": "downtime today TMS by line",
            "ko": "오늘 TMS 라인별 정지 시간"}
KHUNG_LOSS = {"vi": "**Loss time (thời gian dừng máy)** · ", "en": "**Downtime (loss time)** · ",
              "ko": "**\uC124\uBE44 \uC815\uC9C0 \uC2DC\uAC04** · "}
KY_HN = {"vi": "hôm nay %s, tính đến 14:37 — kỳ đang mở" % d(HN),
         "en": "today %s, as of 14:37 — period still open" % d(HN),
         "ko": "오늘 %s, 14:37 기준 — 진행 중인 기간" % d(HN)}
LOSS_LLM = {"vi": "Dừng máy nhiều nhất là RA01 với **125** phút.", "en": "Most downtime is RA01 with **125** min.",
            "ko": "정지 시간이 가장 긴 라인은 RA01 **125**분입니다."}


def phan_t1b(client, nhan=""):
    global fails
    truoc = fails
    P.entity, P.f, P.t, P.cu, P.rong, P.td = "loss_time", iso(HN), iso(HN), True, False, False
    try:
        for loc in ("vi", "en", "ko"):
            LLM.loc = loc
            for nhanh in ("llm", "du_phong", "rong"):
                P.rong = nhanh == "rong"
                LLM.chet = nhanh == "du_phong"
                LLM.cau = LOSS_LLM[loc]
                code, b, raw = hoi(client, CAU_LOSS[loc], loc, plan_data("loss_time"))
                txt = str(b.get("chat_text") or "")
                ten = "T1b%s dung may %s/%s" % (nhan, loc, nhanh)
                check(ten + " 200", code == 200 and bool(txt), (code, txt[:200]))
                kiem_khung(ten, txt, KY_HN[loc], KHUNG_LOSS[loc])
                tuoi = "🕒"
                check(ten + " 🕒 dung mot lan (bang rong: toi da mot)", txt.count(tuoi) == 1
                      or (nhanh == "rong" and txt.count(tuoi) == 0), txt)
                if nhanh == "rong":
                    # bang rong: 🕒 chi gan khi co dong (hanh vi cu, G3.4) -> khong bat buoc; co thi dung truoc Bộ lọc
                    bl = BO_LOC[{"vi": 0, "en": 1, "ko": 2}.get(loc, 1)]
                    kiem_thu_tu(ten, txt, doan(txt)[1] if len(doan(txt)) > 1 else "\0",
                                tuoi=tuoi if tuoi in txt else None, bo_loc=bl)
                    check(ten + " Bộ lọc la doan CUOI", doan(txt)[-1].startswith(bl), txt)
                    continue
                chinh = LOSS_LLM[loc] if nhanh == "llm" else DU_PHONG_2[loc]
                kiem_thu_tu(ten, txt, chinh, tuoi=tuoi)
                check(ten + " 🕒 nam o doan CUOI", doan(txt)[-1].startswith(tuoi), txt)
                kiem_so_nguon(ten + " T7", txt, tap_so(ROWS_LOSS, len(ROWS_LOSS), tong_cot(ROWS_LOSS)))
    finally:
        LLM.chet, LLM.cau, P.cu, P.rong = False, None, False, False
    return fails - truoc


# ------------------------------------------------------------------ T2: ky dung
def phan_t2(client):
    T_NAY_DAU = HN - timedelta(days=HN.weekday())          # thu Hai 19/10
    THANG_TRUOC = (date(2026, 9, 1), date(2026, 9, 30))
    THANG_NAY = (date(2026, 10, 1), date(2026, 10, 31))
    ca = [
        ("hom nay", HN, HN, {"vi": "hôm nay 21/10/2026, tính đến 14:37 — kỳ đang mở",
                             "en": "today 21/10/2026, as of 14:37 — period still open",
                             "ko": "오늘 21/10/2026, 14:37 기준 — 진행 중인 기간"}, ()),
        ("hom qua", HQ, HQ, {"vi": "hôm qua 20/10/2026", "en": "yesterday 20/10/2026", "ko": "어제 20/10/2026"},
         ("tính đến", "as of", "기준")),
        ("tuan nay cat toi hom nay", T_NAY_DAU, HN,
         {"vi": "19/10/2026 – 21/10/2026, tính đến 14:37 ngày 21/10/2026 — kỳ đang mở",
          "en": "19/10/2026 – 21/10/2026, as of 14:37 on 21/10/2026 — period still open",
          "ko": "19/10/2026 – 21/10/2026, 21/10/2026 14:37 기준 — 진행 중인 기간"}, ("25/10", "tuần này 21")),
        ("thang truoc tron", THANG_TRUOC[0], THANG_TRUOC[1],
         {"vi": "tháng trước 01/09/2026 – 30/09/2026", "en": "last month 01/09/2026 – 30/09/2026",
          "ko": "지난달 01/09/2026 – 30/09/2026"}, ("tính đến", "as of", "기준")),
        ("thang nay tron", THANG_NAY[0], THANG_NAY[1],
         {"vi": "tháng này 01/10/2026 – 31/10/2026, tính đến 14:37 ngày 21/10/2026 — kỳ đang mở",
          "en": "this month 01/10/2026 – 31/10/2026, as of 14:37 on 21/10/2026 — period still open",
          "ko": "이번 달 01/10/2026 – 31/10/2026, 21/10/2026 14:37 기준 — 진행 중인 기간"}, ()),
        ("khoang tuy y", date(2026, 10, 5), date(2026, 10, 7),
         {"vi": "05/10/2026 – 07/10/2026", "en": "05/10/2026 – 07/10/2026", "ko": "05/10/2026 – 07/10/2026"},
         ("tính đến", "as of", "기준", "hôm", "tuần", "tháng")),
    ]
    P.entity, P.cu, P.rong, P.td, P.ghi_chu_op = "oee", False, False, False, False
    try:
        for ten_ca, f, t, mong, cam in ca:
            P.f, P.t = iso(f), iso(t)
            for loc in ("vi", "en", "ko"):
                LLM.loc = loc
                code, b, raw = hoi(client, CAU[loc], loc, plan_data(f=iso(f), t=iso(t)))
                txt = str(b.get("chat_text") or "")
                d0 = doan(txt)[0]
                ten = "T2 %s %s" % (ten_ca, loc)
                check(ten + " khung = '**OEE** · TMS · %s'" % mong[loc], d0 == "**OEE** · TMS · " + mong[loc], d0)
                check(ten + " khong chua %s" % (cam,), not any(x in d0 for x in cam), d0)
                check(ten + " co moc dau va moc cuoi", d(f) in d0 and (d(t) in d0 or "14:37" in d0), d0)
        # Bang rong cung co ky (moi nhanh)
        P.rong, P.f, P.t = True, iso(date(2026, 10, 5)), iso(date(2026, 10, 7))
        code, b, raw = hoi(client, CAU["vi"], "vi", plan_data(f=P.f, t=P.t))
        check("T2 bang rong khoang tuy y co ky", doan(str(b.get("chat_text")))[0].endswith("05/10/2026 – 07/10/2026"),
              b.get("chat_text"))
    finally:
        P.rong, P.ghi_chu_op, P.f, P.t = False, True, iso(HQ), iso(HQ)


# ------------------------------------------------------------------ T4: KIEM_SO_CHAN=1
SO_LA = {"vi": "OEE cao nhất là RA01 với **777%**.", "en": "Highest OEE is RA01 at **777%**.",
         "ko": "최고 OEE는 RA01 **777%**입니다."}
SACH = {"vi": "OEE cao nhất là RA01.", "en": "Highest OEE is RA01.", "ko": "최고 OEE는 RA01입니다."}


def phan_t4(client, nhan=""):
    global fails
    truoc = fails
    from app.ai import chan_so
    goc = os.environ.get("KIEM_SO_CHAN")
    os.environ["KIEM_SO_CHAN"] = "1"
    P.entity, P.f, P.t, P.rong, P.cu, P.ghi_chu_op, P.td = "oee", iso(HQ), iso(HQ), False, False, True, False
    try:
        for loc in ("vi", "en", "ko"):
            LLM.loc, LLM.cau = loc, SO_LA[loc]
            for hd, vl in (("viet_lai", SACH[loc]), ("cau_mau", SO_LA[loc])):
                LLM.viet_lai = vl
                code, b, raw = hoi(client, CAU[loc], loc, plan_data())
                txt = str(b.get("chat_text") or "")
                ten = "T4%s %s/%s" % (nhan, loc, hd)
                check(ten + " 200", code == 200, code)
                check(ten + " so la 777 bi chan (chat_text + blocks)", "777" not in raw, txt)
                d0 = kiem_khung(ten, txt, KY_HQ[loc], CHI_SO_OEE)
                check(ten + " khung nguyen van nhu khi khong chan", d0 == "**OEE** · TMS · " + KY_HQ[loc], d0)
                if hd == "viet_lai":
                    chinh = SACH[loc]
                else:
                    chinh = next((x for x in (chan_so._DAU_MAU.get(loc), chan_so._CO_DINH_BANG.get(loc))
                                  if x and x in txt), "\0")
                so = "OP 150,00%" if loc == "vi" else "OP 150.00%"
                kiem_thu_tu(ten, txt, chinh, ghi_chu=so)
                check(ten + " ghi chu con, mot lan", txt.count(so) == 1, txt)
    finally:
        LLM.cau = LLM.viet_lai = None
        if goc is None:
            os.environ.pop("KIEM_SO_CHAN", None)
        else:
            os.environ["KIEM_SO_CHAN"] = goc
    return fails - truoc


# ------------------------------------------------------------------ T8: time_defaulted
def phan_t8(client):
    P.entity, P.f, P.t, P.rong, P.td, P.ghi_chu_op = "oee", iso(HQ), iso(HQ), False, True, True
    try:
        for loc in ("vi", "en"):
            LLM.loc = loc
            code, b, raw = hoi(client, CAU[loc], loc, plan_data())
            txt = str(b.get("chat_text") or "")
            ds = doan(txt)
            mo = "ℹ️ Câu hỏi không nêu mốc" if loc == "vi" else "ℹ️ No period was given"
            check("T8 %s khung dau" % loc, KY_HQ[loc] in ds[0], txt[:300])
            check("T8 %s cau mac dinh ky NGAY SAU khung" % loc, len(ds) > 1 and ds[1].startswith(mo), txt[:400])
            check("T8 %s khong lo _time_note / _phan_tl" % loc, "_time_note" not in raw and "_phan_tl" not in raw)
            check("T8 %s time_note_first False (khung dung dau)" % loc, b.get("time_note_first") is False,
                  b.get("time_note_first"))
    finally:
        P.td = False


# ------------------------------------------------------------------ T1c: duong tra som (serial / truy vet / bang cu / nguong)
CAU_DS = {"vi": "Đếm số serial đi qua máy EOLE 1 từ 8 giờ đến 10 giờ hôm nay",
          "en": "How many serials passed machine EOLE 1 from 8:00 to 10:00 today",
          "ko": "오늘 8시부터 10시까지 EOLE 1 기계를 지나간 시리얼 수"}
KHUNG_DS = {"vi": "**Số serial** · ", "en": "**Serial count** · ", "ko": "**Serial count** · "}
MAY = {"ma": "TMS-050-0001", "ten": "EOLE 1", "process_id": 90, "so_may": 1}
SCAN = []


def _quet(hhmm, serial, qty=1):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    t = datetime(HN.year, HN.month, HN.day, h, m, tzinfo=VN).astimezone(UTC)
    return {"factoryCode": "FAC01", "process": "EOLE1", "serialQty": qty, "serialNo": serial,
            "productionTime": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "actualDate": iso(HN)}


SCAN[:] = [_quet("08:05", "S1"), _quet("08:40", "S2"), _quet("09:10", "S3"), _quet("09:10", "S3"),
           _quet("09:55", "S4"), _quet("10:30", "S5")]


def _phieu_ds(loc):
    # T1c ticket (prod shape, E158): the time frame carries the 08:00-10:00 window
    # the question states. The legacy plan used before carried no frame at all, so
    # reconcile could only supply the day and the service counted day-so-far.
    if loc == "vi":
        tf = tk.time_frame(kieu="trong_ngay", nguyen_van="từ 8 giờ đến 10 giờ hôm nay",
                           vi_tri="nay", bat_dau="gio", gio_bat_dau_nguyen_van="8 giờ",
                           ket_thuc="gio", gio_ket_thuc_nguyen_van="10 giờ")
        may = "máy EOLE 1"
    else:
        tf = tk.time_frame(kieu="trong_ngay", nguyen_van="from 8:00 to 10:00 today",
                           vi_tri="nay", bat_dau="gio", gio_bat_dau_nguyen_van="8:00",
                           ket_thuc="gio", gio_ket_thuc_nguyen_van="10:00")
        may = "machine EOLE 1"
    return tk.ticket("dem_serial", metrics=["so_serial"],
                     objects=[{"loai": "may", "nguyen_van": may}], factory="TMS", tf=tf)


def phan_t1c(client, nhan=""):
    global fails
    truoc = fails
    svc = get_oee_service()
    goc = (DSS.giai_may, svc._fetch_all, TVS.chay)

    async def giai_may_gia(text, fac, token=None):
        return dict(MAY)

    async def fetch_gia(factory, path, params, token=None):
        out = _Rows([r for r in SCAN if params.get("from", "") <= r["actualDate"] <= params.get("to", "9")]
                    if path == SCAN_PATH else [])
        out.truncated = 0
        return out

    async def tv_gia(plan):
        return {"chat_text": "Mã ABC123 qua **2** công đoạn.", "rows": [{"cong_doan": "A"}, {"cong_doan": "B"}],
                "factory": "FAC01", "snapshot": None}
    DSS.giai_may, svc._fetch_all, TVS.chay = giai_may_gia, fetch_gia, tv_gia
    try:
        # --- dem serial (dich vu THAT sau B99, MES gia). ko: cau tieng Han khong vao dem_serial (cong
        # 'chua_co_cong_cu' tang dinh tuyen, co tu truoc B98) -> ngoai pham vi, chi kiem vi / en.
        for loc in ("vi", "en"):
            code, b, raw = hoi(client, CAU_DS[loc], loc, _phieu_ds(loc))
            txt = str(b.get("chat_text") or "")
            ten = "T1c%s serial %s" % (nhan, loc)
            check(ten + " 200 + nguon dem_serial", code == 200 and (b.get("intent") or {}).get("source") == "dem_serial",
                  (code, b.get("intent"), txt[:300]))
            kiem_khung(ten, txt, {"vi": "hôm nay 21/10/2026", "en": "today 21/10/2026",
                                  "ko": "오늘 21/10/2026"}[loc], KHUNG_DS[loc])
            check(ten + " khong lo khoa noi bo", "_phan_tl" not in raw, sorted(b))
            chinh = {"vi": "**4** serial", "en": "**4** serials", "ko": "**4**"}[loc]
            kiem_thu_tu(ten, txt, chinh)
            lay = {"vi": "Lấy từ MES lúc", "en": "MES", "ko": "MES"}[loc]
            check(ten + " do tuoi sau so", txt.rfind(lay) > txt.find(chinh), txt)
            kiem_so_nguon(ten + " T7", txt, tap_so(SCAN, 4, 1, 2, MAY["ma"]) | {"8", "10"})
        # --- truy vet
        for loc in ("vi", "en"):
            code, b, raw = hoi(client, "truy vết nhãn ABC123" if loc == "vi" else "please trace the history of label ABC123", loc,
                               {"kind": "data", "tool": "truy_vet", "args": {"ma": "ABC123"}})
            txt = str(b.get("chat_text") or "")
            ten = "T1c%s truy vet %s" % (nhan, loc)
            mo = "**Truy vết** · " if loc == "vi" else "**Trace** · "
            kiem_khung(ten, txt, "hiện tại lúc 14:37 ngày 21/10" if loc == "vi" else "current, as of 14:37 on 21/10", mo)
            kiem_thu_tu(ten, txt, "Mã ABC123 qua **2** công đoạn.")
            check(ten + " khong lo khoa noi bo", "_phan_tl" not in raw, sorted(b))
        # --- hoi ve bang cu co ky
        bang = [{"lineCode": "L1", "qty": 100}, {"lineCode": "L2", "qty": 80}]
        for loc in ("vi", "en"):
            code, b, raw = hoi(client, "trong bảng vừa rồi line nào cao nhất" if loc == "vi" else
                               "in that table which line is highest", loc, {"kind": "about_result"},
                               saved={"factory_code": "TMS", "last_entity": "production", "last_time_from": iso(HQ),
                                      "last_time_to": iso(HQ)}, bang=bang)
            txt = str(b.get("chat_text") or "")
            ten = "T1c%s bang cu %s" % (nhan, loc)
            mo = "**Sản lượng** · " if loc == "vi" else "**Production** · "
            kiem_khung(ten, txt, KY_HQ[loc], mo)
            kiem_thu_tu(ten, txt, "tra loi bang cu gia")
            check(ten + " khong lo khoa noi bo", "_phan_tl" not in raw, sorted(b))
        # --- nguong gia dinh tren bang vua xem co ky
        bang_oee = [{"line": "RA01", "oee_pct": 133.65}, {"line": "BA00", "oee_pct": 80.5}]
        for loc, cau in (("vi", "đặt target OEE 95%"), ("en", "set the OEE target to 95% please")):
            # 1B gate F: a clear command is the LLM verdict khung.lenh_nguong.che_do = ra_lenh (verbatim words of the question)
            _lenh = "đặt target OEE 95%" if loc == "vi" else "set the OEE target to 95%"
            code, b, raw = hoi(client, cau, loc, mp.about(loai_cau="lenh_nguong", lenh_nguong={"che_do": "ra_lenh", "nguyen_van": _lenh}),
                               saved={"factory_code": "TMS", "last_entity": "oee", "last_time_from": iso(HQ),
                                      "last_time_to": iso(HQ)}, bang=bang_oee)
            txt = str(b.get("chat_text") or "")
            ten = "T1c%s nguong %s" % (nhan, loc)
            check(ten + " 200 + nguon nguong_gia_dinh", code == 200 and
                  (b.get("intent") or {}).get("source") == "nguong_gia_dinh", (code, b.get("intent"), txt[:300]))
            kiem_khung(ten, txt, KY_HQ[loc], CHI_SO_OEE)
            check(ten + " cau sau khung co so dem tu bang", len(doan(txt)) > 1 and "95" in txt, txt)
            check(ten + " khong lo khoa noi bo", "_phan_tl" not in raw, sorted(b))
            kiem_so_nguon(ten + " T7", txt, tap_so(bang_oee, 95, 0, 1, len(bang_oee), 95 - 80.5))
    finally:
        DSS.giai_may, svc._fetch_all, TVS.chay = goc
    return fails - truoc


# ------------------------------------------------------------------ T5: khong lo khoa noi bo
def phan_t5(client):
    goc_impl = appmod._analyze_impl
    phan = {"khung": "KHUNG", "ghi_chu": ["ℹ️ x"]}
    for st in (400, 500, 502):
        async def impl_loi(request, authorization=None, _st=st):
            return JSONResponse(status_code=_st, content={"chat_text": "loi", "error": "x", "_phan_tl": phan,
                                                           "_time_note": "ℹ️ tn", "session_id": "s"})
        appmod._analyze_impl = impl_loi
        try:
            code, b, raw = hoi(client, CAU["vi"], "vi", plan_data())
        finally:
            appmod._analyze_impl = goc_impl
        check("T5 status %d giu nguyen" % st, code == st, code)
        check("T5 status %d khong lo _phan_tl / _time_note" % st, "_phan_tl" not in raw and "_time_note" not in raw,
              raw[:300])

    async def impl_dict(request, authorization=None):
        return {"chat_text": "CHINH", "_phan_tl": phan, "_time_note": "ℹ️ tn", "session_id": "s"}
    appmod._analyze_impl = impl_dict
    try:
        code, b, raw = hoi(client, CAU["vi"], "vi", plan_data())
    finally:
        appmod._analyze_impl = goc_impl
    check("T5 raw dict: lap + khong lo", code == 200 and "_phan_tl" not in raw and "_time_note" not in raw
          and str(b.get("chat_text")).startswith("KHUNG\n\nCHINH"), (code, raw[:300]))
    # lap loi giua chung (lap nem) va lap_payload nem truoc khi bo khoa -> van khong lo, cau chinh con
    P.entity, P.f, P.t, P.rong, P.td, P.ghi_chu_op = "oee", iso(HQ), iso(HQ), False, True, True
    LLM.loc = "vi"
    goc_lap, goc_lp = K.lap, K.lap_payload

    def lap_no(*a, **k):
        raise RuntimeError("lap hong")

    def lp_no(payload):
        raise RuntimeError("lap_payload hong")
    for ten, ten_ham, ham in (("lap", "lap", lap_no), ("lap_payload", "lap_payload", lp_no)):
        setattr(K, ten_ham, ham)
        try:
            code, b, raw = hoi(client, CAU["vi"], "vi", plan_data())
        finally:
            K.lap, K.lap_payload = goc_lap, goc_lp
        check("T5 %s loi: 200, khong lo khoa noi bo" % ten, code == 200 and "_phan_tl" not in raw
              and "_time_note" not in raw, (code, raw[:300]))
        check("T5 %s loi: cau chinh con" % ten, LLM_CAU["vi"] in str(b.get("chat_text")), b.get("chat_text"))
    P.td = False


# ------------------------------------------------------------------ T6b: cau "chua ho tro" theo ngon ngu
def phan_t6(client):
    for loc, cau in (("vi", "Sun chưa hỗ trợ đếm dừng máy theo ca đêm từ sáng tới giờ."),
                     ("ko", "Sun은 아직 야간 교대별 정지 집계를 지원하지 않습니다.")):
        LLM.loc, LLM.cau = loc, cau
        P.entity, P.f, P.t, P.rong, P.td, P.ghi_chu_op = "oee", iso(HQ), iso(HQ), False, False, False
        try:
            code, b, raw = hoi(client, CAU[loc], loc, plan_data())
        finally:
            LLM.cau = None
        txt = str(b.get("chat_text") or "")
        check("T6 %s: cau chua ho tro giu ngon ngu, khong 'not supported yet'" % loc, cau in txt
              and "not supported" not in txt.lower(), txt)
        sys_p = " ".join(he + u for he, u in LLM.prompts)
        check("T6 %s: prompt dan cung ngon ngu nguoi hoi, khong mau tieng Anh" % loc,
              "not supported yet" not in sys_p.lower() and bool(LLM.prompts), sys_p[-300:])
        kiem_khung("T6 %s" % loc, txt, KY_HQ[loc], CHI_SO_OEE)
    P.ghi_chu_op = True


# ------------------------------------------------------------------ T9: dot bien trong mkdtemp
def _ap(src, cu, moi, so=1):
    if src.count(cu) != so:
        raise ValueError("khong ap duoc dot bien: %r xuat hien %d lan" % (cu[:60], src.count(cu)))
    return src.replace(cu, moi)


def _sua(goc, rel, doi):
    p = os.path.join(goc, rel)
    with open(p, encoding="utf-8") as fh:
        s = fh.read()
    for cu, moi in doi:
        s = _ap(s, cu, moi)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(s)


DOT_BIEN = {
    "ghi chu len dau": [("app/ai/khung_tra_loi.py", [
        ("    khoi = []\n    if isinstance(khung, str) and khung.strip():",
         "    khoi = []\n    if _sach(ghi_chu):\n        khoi.append(\"\\n\".join(_sach(ghi_chu)))\n"
         "    if isinstance(khung, str) and khung.strip():"),
        ("    gc = _sach(ghi_chu)\n    if gc:\n        khoi.append(\"\\n\".join(gc))\n", "")])],
    "lap truoc chan": [("app/app.py", [
        ("    _chan = None\n    if status < 400:\n        try:\n            from app.ai import chan_so\n",
         "    from app.ai import khung_tra_loi as _ktl_db\n    _ktl_db.lap_payload(payload)\n"
         "    _chan = None\n    if status < 400:\n        try:\n            from app.ai import chan_so\n")])],
    "bo khung tra som: serial": [("app/app.py", [
        ("                **({\"_phan_tl\": {\"khung\": _khung_tu_ke_hoach(_ke_ds, locale)}} if _ds_rows else {}),\n",
         "")])],
    "bo khung tra som: truy vet": [("app/app.py", [
        ("                **({\"_phan_tl\": {\"khung\": _khung_tu_ke_hoach(_dec_tv, locale)}} if _kq_tv[\"rows\"] else {}),\n",
         "")])],
    "bo khung tra som: bang cu": [("app/app.py", [
        ("                        **_phan_qa,\n", "")])],
    "bo khung tra som: nguong": [("app/app.py", [
        ("                        **_phan_ng,\n", "")])],
    "LLM tu in ky": [
        ("app/app.py", [("            _khung_tl = _khung_tu_ke_hoach(_plan_tl, locale)\n",
                         "            _khung_tl = None\n")]),
        ("app/ai/synthesis.py", [("    if _nk:\n        parts.append(_dong_nhan_ky(_nk, is_vi))\n    elif period:",
                                  "    if period:")])],
}


def phan_t9():
    if LA_CON:
        return
    py = sys.executable
    bo_qua = shutil.ignore_patterns("__pycache__", ".env*", "groq_keys.txt", "*.pyc", "tests")
    for ten, sua in DOT_BIEN.items():
        tmp = tempfile.mkdtemp(prefix="b98t_")
        ban = os.path.join(tmp, "Backend")
        try:
            shutil.copytree(BACKEND, ban, ignore=bo_qua)
            os.makedirs(os.path.join(ban, "tests"))
            # B111-t1: ca hai file import helper _goi_analyze -> chep kem helper
            # _ticket.py / _ticket_plan.py: test_dinh_tuyen_chung imports both (E158);
            # without them the child copy dies on import and every mutation reads as a
            # crash instead of a measured HONG.
            for f in ("test_dinh_tuyen_chung.py", "test_b98_tester.py", "_goi_analyze.py",
                      "_fake_selector.py", "_mig_plan.py", "_ticket.py", "_ticket_plan.py"):
                shutil.copy2(os.path.join(HERE, f), os.path.join(ban, "tests", f))
            try:
                for rel, doi in sua:
                    _sua(ban, rel, doi)
            except ValueError as e:
                check("T9 dot bien '%s' ap duoc" % ten, False, str(e))
                continue
            env = dict(os.environ, B98T_CON="1", PYTHONDONTWRITEBYTECODE="1")
            r = subprocess.run([py, os.path.join(ban, "tests", "test_b98_tester.py")], cwd=ban, env=env,
                               capture_output=True, text=True, timeout=900)
            cuoi = (r.stdout.strip().splitlines() or [""])[-1]
            check("T9 dot bien '%s' -> ban sao HONG (%s)" % (ten, cuoi), r.returncode != 0 and cuoi.startswith("HONG"),
                  (r.returncode, r.stdout[-600:], r.stderr[-400:]))
            print("ok   T9 dot bien %s -> %s" % (ten, cuoi) if r.returncode != 0 else "")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)   # chi xoa thu muc do chinh test tao bang mkdtemp


# ------------------------------------------------------------------ chay
logging.disable(logging.CRITICAL)
install()
groq_keys.chat_async = chat_gia
synthesis.generate_analysis = GEN_THAT
gio_vn.bay_gio = gio_gia
goc_exec = Planner.execute
Planner.execute = staticmethod(planner_gia)
try:
    client = TestClient(appmod.app, raise_server_exceptions=False)
    phan_t1(client)
    phan_t1b(client)
    phan_t1c(client)
    phan_t2(client)
    phan_t4(client)
    phan_t5(client)
    phan_t6(client)
    phan_t8(client)
finally:
    Planner.execute = goc_exec
    gio_vn.bay_gio = GIO_GOC
    restore()

if not LA_CON:
    if fails == 0:
        phan_t9()
    else:
        print("bo qua dot bien vi ban goc SAI")

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
