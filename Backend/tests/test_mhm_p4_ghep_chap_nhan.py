# -*- coding: utf-8 -*-
"""MHM P4 (gói MUSE-MHM-P4-GHEP) — ATDD chấp nhận: bộ tính thời gian ghép, "từ sáng tới giờ" (B99, B94, B97-kỳ).

Viết TRƯỚC code (vai tester, S2 27/10). Phải ĐỎ trên sun/job f893a230 vì đúng lý do: không nơi nào đọc "từ sáng / sáng giờ /
từ đầu ca ... tới giờ" thành khoảng (mốc đầu, bây giờ); đếm serial hỏi lại khung giờ; sản lượng/lỗi bị chặn "chưa lọc khung
giờ" hoặc rơi về kỳ lượt trước / "tháng này".

Hợp đồng (docs/phien/MHM-P4P5-chia-goi-2710.md mục P4):
  - "từ sáng" = đầu ca ĐẦU TIÊN hôm nay theo lịch MES (/work-calendar/search, ca sớm nhất, mọi line); không lịch hoặc lịch lỗi
    -> 06:00 và câu trả lời nói rõ; cạnh cuối "giờ / nay / tới giờ" = bây giờ.
  - Chỉ số theo NGÀY (sản lượng, lỗi, dừng máy): khoảng "đầu ngày SX tới giờ" = kỳ HÔM NAY (from = to = hôm nay) + câu trả lời ghi
    "tính đến HH:MM"; KHÔNG chặn "chưa lọc khung giờ", KHÔNG hỏi kỳ, KHÔNG lấy kỳ lượt trước / tháng này.
  - Đếm serial (0 LLM): khung = [đầu ca, bây giờ]; trước đầu ca thì "chưa vào ca", không quét MES.
Quan sát: POST /analyze, MES giả (lịch ca, quét, process-defect...), LLM tool_select chết hoặc theo kịch bản. 0 Groq/MES/DB/Docker.
Chạy: cd Backend && ../.venv/bin/python tests/test_mhm_p4_ghep_chap_nhan.py
"""
import os
import re
import sys
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _mhm_p4p5_lib import (HOM_NAY, LLM, check, dat_mes, hang_quet, hoi, ket, lich_hang, luot_lich, luot_quet,  # noqa: E402
                           vn_dt, Ctx)
from app.planner import thoi_gian_ghep as TG  # noqa: E402
from app.planner import tool_selector as TS  # noqa: E402

HOM = HOM_NAY.isoformat()
HQ = "2026-10-20"

# ==== One-brain scripts (E312, GS E421/E422/E424) ====
# Every turn now needs an LLM ticket: with no script the fake LLM raises,
# the selector returns no ticket, and /analyze answers the overload
# sentence (E312: a dead LLM means the overload reply, there is no
# deterministic fallback that still returns a number). The tickets below
# are the frames a real LLM returns under the current contract (the
# khung.thoi_gian_kieu examples in ontology.yaml): kind / tool / args /
# khung only, never a number or a parameter the question does not state
# (E296). All scripts live in this one block so S2 can re-point them in
# one place when a real C4 measurement shows a different ticket.
# ASSUMED FLAG (GS E424): PHIEU_I1 is the only scripted ticket assumed to
# carry khung.tham_chieu_cau_truoc = True (a follow-up turn about the
# same entity as the previous turn). No other script in this file sets
# that flag.


def _trong_ngay(nguyen_van, bat_dau="dau_ca", ket_thuc="bay_gio", vi_tri="nay", **kw):
    tg = {"kieu": "trong_ngay", "ngay": {"vi_tri": vi_tri}, "bat_dau": bat_dau, "ket_thuc": ket_thuc}
    if nguyen_van is not None:
        tg["nguyen_van"] = nguyen_van
    tg.update(kw)
    return tg


def _phieu_dem_serial(thoi_gian):
    return {"kind": "data", "tool": "dem_serial", "args": {"factory": "TMS"},
            "khung": {"loai_cau": "data", "chi_so": ["serial_count"], "thoi_gian": thoi_gian}}


def _phieu_san_luong(thoi_gian):
    return {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"},
            "khung": {"loai_cau": "data", "chi_so": ["actual_production_qty"], "thoi_gian": thoi_gian}}


def _kich_ban(cau_con, phieu):
    LLM.xoa()
    LLM.dat(cau_con, phieu)


# Follow-up turn I: same entity as the previous turn (defect), with its own
# new composed window. ASSUMED (GS E424): tham_chieu_cau_truoc = True.
PHIEU_I1 = {"kind": "data", "tool": "loi", "args": {"factory": "TMS"},
            "khung": {"loai_cau": "data", "chi_so": ["defect_count"], "tham_chieu_cau_truoc": True,
                      "thoi_gian": _trong_ngay("từ sáng tới giờ")}}
CAU_DS = "Đếm số serial đi qua máy EOLE 1 từ sáng tới giờ đi"
LICH1 = [lich_hang("Ca 2", "15:30", "23:30"), lich_hang("Ca 1", "07:30", "15:30")]   # ca sớm KHÔNG đứng đầu danh sách
QUET = [hang_quet(vn_dt("06:30"), "S-0630"), hang_quet(vn_dt("08:00"), "S-0800"), hang_quet(vn_dt("09:10"), "S-0910"),
        hang_quet(vn_dt("14:00"), "S-1400")]


def so_dem(text):
    m = re.search(r"\*\*(\d+)\*\*\s*serial", text)
    return int(m.group(1)) if m else None


def goi_ngay(res):
    """Các lượt MES khác lịch ca/quét serial, có from == to == hôm nay."""
    return [(p, q) for p, q in res["mes"] if q.get("from") == HOM and q.get("to") == HOM and "work-calendar" not in p]


# ============ PHAN 1 — ca ARGS / khung tang 1 (3.1a): XANH khi co bo_nhan_cau_yaml TAT (mac dinh) ============
# LLM tang 1 (3.2) se dien bat_dau/ket_thuc; o day gia lap bang cach tiem args vao ke hoach dem_serial, cau chu KHONG chua cum ghep.
# One-brain note: dem_serial_plan no longer has any caller in Backend/app
# and ticket args bat_dau/ket_thuc are dropped by the selector, so the
# tier-1 window is now simulated as the ticket frame itself: _ARGS keeps
# the original values and _phieu_tu_args() expresses them as a
# khung.thoi_gian trong_ngay frame (symbolic values map 1:1).
# GS E427 (round 2): CAU_TRON states no hour, so an ISO hour carried only
# by injected args (the old AR6/AR7) is an invented hour and must NOT be
# used. Those two cases now script the faithful ticket for a question
# with no time frame (thoi_gian khong_co) and expect the current service
# behaviour: it asks for the window (or, under a default-shift ticket,
# would use the shift default) and never scans with an invented window.
CAU_TRON = "Đếm số serial đi qua máy EOLE 1 nhé"
_ARGS = {}


def _phieu_tu_args():
    def _mot(v, la_dau):
        if v in ("dau_ca", "bay_gio"):
            return v, {}
        return "gio", {("gio_bat_dau_nguyen_van" if la_dau else "gio_ket_thuc_nguyen_van"): v[11:16]}

    bd, x1 = _mot(_ARGS["bat_dau"], True)
    kt, x2 = _mot(_ARGS["ket_thuc"], False)
    tg = {"kieu": "trong_ngay", "ngay": {"vi_tri": "nay"}, "bat_dau": bd, "ket_thuc": kt}
    tg.update(x1)
    tg.update(x2)
    return _phieu_dem_serial(tg)


def _hoi_tron():
    _kich_ban("EOLE 1 nhé", _phieu_tu_args())
    return hoi(CAU_TRON)


assert not TG.bat(), "yaml mac dinh phai TAT co bo_nhan_cau_yaml"

_ARGS.update({"bat_dau": "dau_ca", "ket_thuc": "bay_gio"})
dat_mes(lich=LICH1, quet=QUET)
r = _hoi_tron()
check("AR1 args dau_ca->bay_gio: 1 luot lich, quet, so = 3", len(luot_lich(r)) == 1 and so_dem(r["text"]) == 3, (r["text"][:200], r["mes"]))
check("AR2 args: cau noi khung 07:30 -> 15:20", "07:30" in r["text"] and "15:20" in r["text"], r["text"][:300])
dat_mes(lich=[], quet=QUET)
r = _hoi_tron()
check("AR3 args khong lich: 06:00, so = 4, noi mac dinh", so_dem(r["text"]) == 4 and "06:00" in r["text"]
      and ("mặc định" in r["text"] or "không có lịch" in r["text"]), r["text"][:300])
dat_mes(lich=LICH1, quet=QUET, lich_loi=RuntimeError("mes 503"))
r = _hoi_tron()
check("AR4 args lich loi: so = 4, noi khong lay duoc lich", so_dem(r["text"]) == 4 and "không lấy được lịch" in r["text"], r["text"][:300])
dat_mes(lich=LICH1, quet=QUET, now=vn_dt("07:00"))
r = _hoi_tron()
check("AR5 args truoc dau ca: chua vao ca, khong quet", "chưa vào ca" in r["text"] and not luot_quet(r), (r["text"][:200], r["mes"]))
dat_mes(lich=LICH1, quet=QUET, now=vn_dt("21:00"))
# AR6 (E427): the old case injected args 08:00-09:30 for a question that
# states no hour. The injection is removed; the scripted ticket carries
# no time frame, and the expectation is the current behaviour: ask for
# the window, with no invented hour in the answer and no scan turn.
_kich_ban("EOLE 1 nhé", _phieu_dem_serial({"kieu": "khong_co"}))
r = hoi(CAU_TRON)
check("AR6 no stated hour (E427): asks for the window, no invented 08:00-09:30, no scan",
      "khung giờ" in r["text"] and "08:00" not in r["text"] and "09:30" not in r["text"] and not luot_quet(r),
      (r["text"][:200], r["mes"]))
dat_mes(lich=LICH1, quet=QUET)
# AR7 (E427): same removal for the injected end hour 10:00.
_kich_ban("EOLE 1 nhé", _phieu_dem_serial({"kieu": "khong_co"}))
r = hoi(CAU_TRON)
check("AR7 no stated hour (E427): asks for the window, no invented 10:00, no scan",
      "khung giờ" in r["text"] and "10:00" not in r["text"] and not luot_quet(r),
      (r["text"][:200], r["mes"]))
_ARGS.clear()

# ============ PHAN 2 — ca NHAN CAU bang YAML (cho 3.2): chay voi co BAT qua monkeypatch, khong sua yaml ============
_bat_goc = TG.bat
TG.bat = lambda: True

# ---- A. B99: đếm serial "từ sáng tới giờ", lịch có ca 07:30
# The script registered here stays in place for B, C and D (same question,
# only the fake MES / clock changes), exactly as the old file relied on
# the deterministic reader staying in place.
dat_mes(lich=LICH1, quet=QUET)
_kich_ban("đi qua máy EOLE 1 từ sáng tới giờ", _phieu_dem_serial(_trong_ngay("từ sáng tới giờ")))
r = hoi(CAU_DS)
check("A1 B99 vi: có lượt quét serial (không hỏi khung giờ)", bool(luot_quet(r)), (r["text"][:120], r["mes"]))
check("A2 B99 vi: 1 lượt lịch ca đúng ngày", len(luot_lich(r)) == 1 and luot_lich(r)[0][1].get("from") == HOM, luot_lich(r))
check("A3 B99 vi: số = 3 (08:00, 09:10, 14:00; 06:30 trước đầu ca 07:30 không tính)", so_dem(r["text"]) == 3, r["text"][:300])
check("A4 B99 vi: câu nói rõ khung đã dùng 07:30 -> 15:20", "07:30" in r["text"] and "15:20" in r["text"], r["text"][:300])
check("A5 B99 vi: không câu hỏi lại khung", "Cho mình khung giờ" not in r["text"], r["text"][:120])

# ---- B. không lịch -> 06:00, nói rõ
dat_mes(lich=[], quet=QUET)
r = hoi(CAU_DS)
check("B1 không lịch: số = 4 (06:30 tính vì mốc 06:00)", so_dem(r["text"]) == 4, r["text"][:300])
check("B2 không lịch: câu ghi mốc 06:00 và nói là mặc định / không có lịch",
      "06:00" in r["text"] and ("mặc định" in r["text"] or "không có lịch" in r["text"]), r["text"][:300])

# ---- C. lịch MES lỗi -> 06:00, vẫn đếm, nói rõ không lấy được lịch
dat_mes(lich=LICH1, quet=QUET, lich_loi=RuntimeError("mes 503"))
r = hoi(CAU_DS)
check("C1 lịch lỗi: vẫn đếm từ 06:00 (số 4)", so_dem(r["text"]) == 4, r["text"][:300])
check("C2 lịch lỗi: câu nói không lấy được lịch", "không lấy được lịch" in r["text"], r["text"][:300])

# ---- D. bây giờ 07:00 < đầu ca 07:30: chưa vào ca, KHÔNG quét MES, không số
dat_mes(lich=LICH1, quet=QUET, now=vn_dt("07:00"))
r = hoi(CAU_DS)
check("D1 trước đầu ca: không quét serial", not luot_quet(r), r["mes"])
check("D2 trước đầu ca: nói chưa vào ca, không có số", "chưa vào ca" in r["text"] and so_dem(r["text"]) is None, r["text"][:300])

# ---- E. cách nói khác cùng nghĩa (bộ tính MỘT chỗ, không mỗi cụm một luật)
dat_mes(lich=LICH1, quet=QUET)
for cau, _nv, _bd in (("Đếm số serial máy EOLE 1 từ đầu ca tới giờ", "từ đầu ca tới giờ", "current_shift"),
                      ("Bao nhiêu serial máy EOLE 1 sáng nay tới giờ?", "sáng nay tới giờ", "dau_ca"),
                      ("đếm serial máy EOLE 1 từ sáng đến nay", "từ sáng đến nay", "dau_ca")):
    _kich_ban(_nv, _phieu_dem_serial(_trong_ngay(_nv, bat_dau=_bd)))
    r = hoi(cau)
    check("E %r: khung từ 07:30 (số 3)" % cau, so_dem(r["text"]) == 3 and "07:30" in r["text"], r["text"][:200])

# ---- F. toán tử "từ … đến": neo ca + mốc giờ cụ thể
_kich_ban("từ sáng đến 10h", _phieu_dem_serial(_trong_ngay("từ sáng đến 10h", ket_thuc="gio", gio_ket_thuc_nguyen_van="10h")))
r = hoi("Đếm số serial máy EOLE 1 từ sáng đến 10h")
check("F1 'từ sáng đến 10h': khung 07:30–10:00, số 2", so_dem(r["text"]) == 2 and "10:00" in r["text"], r["text"][:300])

# ---- G. hồi quy: giờ cụ thể đứng trước neo, không gọi lịch
dat_mes(lich=LICH1, quet=QUET, now=vn_dt("21:00"))
_kich_ban("08h00 đến 09h30", _phieu_dem_serial(_trong_ngay("từ 08h00 đến 09h30", bat_dau="gio", ket_thuc="gio", gio_bat_dau_nguyen_van="08h00", gio_ket_thuc_nguyen_van="09h30")))
r = hoi("Đếm số serial máy EOLE 1 từ 08h00 đến 09h30")
check("G1 giờ cụ thể: số 2, KHÔNG gọi lịch ca", so_dem(r["text"]) == 2 and not luot_lich(r), (r["text"][:200], r["mes"]))

# ---- H. B94: sản lượng theo ngày
# GS E427 (round 2): H is checked on the ANSWER TEXT, not on the shape of
# the MES call (the intraday details call legitimately spans
# from=yesterday to=today). The fake MES returns different counts per
# day so a mixed-up number is visible: yesterday (2026-10-20) has 5 scan
# rows inside the same clock window, today has 4 rows of which 3 are
# inside the shift window [07:30, 15:20] (the 06:30 row is before the
# first shift). The expected answer number is therefore 3 (today only);
# 8 would mean yesterday was added in, 9 would mean every returned row
# was counted.
QUET_HQ = [hang_quet(vn_dt(t, ngay=HOM_NAY - timedelta(days=1)), "Y-" + t.replace(":", ""))
           for t in ("08:00", "09:00", "10:00", "11:00", "12:00")]


def so_san_luong(text, loc):
    pat = r"15:20\uae4c\uc9c0\.\s*(\d+)" if loc == "ko" else r"15:20:\s*(\d+)"
    m = re.search(pat, text)
    return int(m.group(1)) if m else None


dat_mes(lich=LICH1, quet=QUET_HQ + QUET)
for cau, loc, _neo, _nv, _hnay, _tinh_den in (
        ("Hôm nay từ sáng tới giờ sản lượng TMS", "vi", "Hôm nay từ sáng tới giờ sản lượng", "từ sáng tới giờ", "hôm nay", "tính đến 15:20"),
        ("Sáng giờ sản lượng TMS thế nào", "vi", "Sáng giờ sản lượng", "Sáng giờ", "hôm nay", "tính đến 15:20"),
        ("TMS production since this morning", "en", "production since this morning", "since this morning", "today", "as of 15:20"),
        ("TMS 오늘 아침부터 지금까지 생산량", "ko", "\uc544\uce68\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0", "\uc544\uce68\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0", "\uc624\ub298", "15:20 \uae30\uc900")):
    _kich_ban(_neo, _phieu_san_luong(_trong_ngay(_nv)))
    r = hoi(cau, loc)
    check("H %r: answer labels the period as today (E427a)" % cau, _hnay in r["text"], r["text"][:200])
    check("H %r: không chặn 'chưa lọc khung giờ' / không hỏi kỳ" % cau,
          not re.search(r"chưa lọc|khoảng thời gian nào|which period|기간을|기간은", r["text"]), r["text"][:200])
    check("H %r: answer states the as-of time (E427b)" % cau, _tinh_den in r["text"], r["text"][:200])
    check("H %r: answer number is today's count 3, not yesterday's or the sum (E427c)" % cau,
          so_san_luong(r["text"], loc) == 3, r["text"][:300])

# ---- I. B97: kỳ trong câu thắng kỳ ngữ cảnh (lượt trước là 20/10)
dat_mes(lich=LICH1, quet=[])
_kich_ban("tình hình lỗi", PHIEU_I1)
Ctx.gan("p4-i", {"factory_code": "TMS", "last_tool": "loi", "last_entity": "defect", "last_time_from": HQ, "last_time_to": HQ})
r = hoi("Thế còn từ sáng tới giờ tình hình lỗi thì sao ?", sid="p4-i")
kyr = {(q.get("from"), q.get("to")) for p, q in r["mes"] if "defect" in p}
check("I1 B97: lượt lỗi lấy kỳ HÔM NAY (không phải 20/10, không phải tháng này)", kyr == {(HOM, HOM)}, (kyr, r["text"][:160]))
LLM.xoa()
Ctx.gan("p4-i2", {"factory_code": "TMS", "last_tool": "loi", "last_entity": "defect", "last_time_from": HQ, "last_time_to": HQ})
r = hoi("Thế còn từ sáng tới giờ tình hình lỗi thì sao ?", sid="p4-i2")     # LLM chết
# GS E427 (round 2) approves the round-1 E300 proposal: under the
# one-brain rule (E312) a dead LLM means the overload reply that keeps
# the user's question; there is no deterministic fallback that still
# returns today's period, and no defect call is made for this turn.
kyr = {(q.get("from"), q.get("to")) for p, q in r["mes"] if "defect" in p}
check("I2 B97 (dead LLM, E312/E427): overload reply, no defect call", "quá tải" in r["text"] and not kyr, (kyr, r["text"][:160]))

# ---- J. cách lách: cùng cụm nhưng đổi neo ngày -> KHÔNG được ép về hôm nay
dat_mes(lich=LICH1, quet=[])
_kich_ban("Hôm qua từ sáng tới giờ sản lượng", _phieu_san_luong(_trong_ngay("từ sáng tới giờ", vi_tri="truoc")))
r = hoi("Hôm qua từ sáng tới giờ sản lượng TMS")
check("J1 'hôm qua từ sáng tới giờ' không được trả kỳ hôm nay như thể là câu 'hôm nay'",
      not goi_ngay(r), (r["mes"], r["text"][:200]))

TG.bat = _bat_goc
ket("MHM-P4-GHEP")
