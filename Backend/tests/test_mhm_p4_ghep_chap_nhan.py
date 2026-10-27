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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _mhm_p4p5_lib import (HOM_NAY, LLM, check, dat_mes, hang_quet, hoi, ket, lich_hang, luot_lich, luot_quet,  # noqa: E402
                           vn_dt, Ctx)
from app.planner import thoi_gian_ghep as TG  # noqa: E402
from app.planner import tool_selector as TS  # noqa: E402

HOM = HOM_NAY.isoformat()
HQ = "2026-10-20"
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
CAU_TRON = "Đếm số serial đi qua máy EOLE 1 nhé"
_goc_plan = TS.dem_serial_plan
_ARGS = {}


def _plan_tiem(user_input, ctx=None):
    p = _goc_plan(user_input, ctx)
    if p is not None and _ARGS:
        p = dict(p)
        p["args"] = dict(_ARGS)
    return p


TS.dem_serial_plan = _plan_tiem
assert not TG.bat(), "yaml mac dinh phai TAT co bo_nhan_cau_yaml"

_ARGS.update({"bat_dau": "dau_ca", "ket_thuc": "bay_gio"})
dat_mes(lich=LICH1, quet=QUET)
r = hoi(CAU_TRON)
check("AR1 args dau_ca->bay_gio: 1 luot lich, quet, so = 3", len(luot_lich(r)) == 1 and so_dem(r["text"]) == 3, (r["text"][:200], r["mes"]))
check("AR2 args: cau noi khung 07:30 -> 15:20", "07:30" in r["text"] and "15:20" in r["text"], r["text"][:300])
dat_mes(lich=[], quet=QUET)
r = hoi(CAU_TRON)
check("AR3 args khong lich: 06:00, so = 4, noi mac dinh", so_dem(r["text"]) == 4 and "06:00" in r["text"]
      and ("mặc định" in r["text"] or "không có lịch" in r["text"]), r["text"][:300])
dat_mes(lich=LICH1, quet=QUET, lich_loi=RuntimeError("mes 503"))
r = hoi(CAU_TRON)
check("AR4 args lich loi: so = 4, noi khong lay duoc lich", so_dem(r["text"]) == 4 and "không lấy được lịch" in r["text"], r["text"][:300])
dat_mes(lich=LICH1, quet=QUET, now=vn_dt("07:00"))
r = hoi(CAU_TRON)
check("AR5 args truoc dau ca: chua vao ca, khong quet", "chưa vào ca" in r["text"] and not luot_quet(r), (r["text"][:200], r["mes"]))
dat_mes(lich=LICH1, quet=QUET, now=vn_dt("21:00"))
_ARGS.clear()
_ARGS.update({"bat_dau": HOM + "T08:00", "ket_thuc": HOM + "T09:30"})
r = hoi(CAU_TRON)
check("AR6 args gio cu the 08:00-09:30: so = 2, KHONG goi lich", so_dem(r["text"]) == 2 and not luot_lich(r), (r["text"][:200], r["mes"]))
dat_mes(lich=LICH1, quet=QUET)
_ARGS.clear()
_ARGS.update({"bat_dau": "dau_ca", "ket_thuc": HOM + "T10:00"})
r = hoi(CAU_TRON)
check("AR7 args dau_ca->10:00: 07:30-10:00, so = 2", so_dem(r["text"]) == 2 and "10:00" in r["text"], r["text"][:300])
_ARGS.clear()
TS.dem_serial_plan = _goc_plan

# ============ PHAN 2 — ca NHAN CAU bang YAML (cho 3.2): chay voi co BAT qua monkeypatch, khong sua yaml ============
_bat_goc = TG.bat
TG.bat = lambda: True

# ---- A. B99: đếm serial "từ sáng tới giờ", lịch có ca 07:30
dat_mes(lich=LICH1, quet=QUET)
LLM.xoa()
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
for cau in ("Đếm số serial máy EOLE 1 từ đầu ca tới giờ", "Bao nhiêu serial máy EOLE 1 sáng nay tới giờ?",
            "đếm serial máy EOLE 1 từ sáng đến nay"):
    r = hoi(cau)
    check("E %r: khung từ 07:30 (số 3)" % cau, so_dem(r["text"]) == 3 and "07:30" in r["text"], r["text"][:200])

# ---- F. toán tử "từ … đến": neo ca + mốc giờ cụ thể
r = hoi("Đếm số serial máy EOLE 1 từ sáng đến 10h")
check("F1 'từ sáng đến 10h': khung 07:30–10:00, số 2", so_dem(r["text"]) == 2 and "10:00" in r["text"], r["text"][:300])

# ---- G. hồi quy: giờ cụ thể đứng trước neo, không gọi lịch
dat_mes(lich=LICH1, quet=QUET, now=vn_dt("21:00"))
r = hoi("Đếm số serial máy EOLE 1 từ 08h00 đến 09h30")
check("G1 giờ cụ thể: số 2, KHÔNG gọi lịch ca", so_dem(r["text"]) == 2 and not luot_lich(r), (r["text"][:200], r["mes"]))

# ---- H. B94: sản lượng theo ngày
dat_mes(lich=LICH1, quet=[])
for cau, loc in (("Hôm nay từ sáng tới giờ sản lượng TMS", "vi"), ("Sáng giờ sản lượng TMS thế nào", "vi"),
                 ("TMS production since this morning", "en"), ("TMS 오늘 아침부터 지금까지 생산량", "ko")):
    r = hoi(cau, loc)
    ng = goi_ngay(r)
    check("H %r: có lượt dữ liệu kỳ hôm nay (from=to=%s)" % (cau, HOM), bool(ng), (r["mes"], r["text"][:160]))
    check("H %r: không chặn 'chưa lọc khung giờ' / không hỏi kỳ" % cau,
          not re.search(r"chưa lọc|khoảng thời gian nào|which period|기간을|기간은", r["text"]), r["text"][:200])
    check("H %r: ghi 'tính đến 15:20'" % cau, "15:20" in r["text"], r["text"][:200])

# ---- I. B97: kỳ trong câu thắng kỳ ngữ cảnh (lượt trước là 20/10)
dat_mes(lich=LICH1, quet=[])
LLM.xoa()
LLM.dat("tình hình lỗi", {"kind": "data", "tool": "loi", "args": {"factory": "TMS"}})
Ctx.gan("p4-i", {"factory_code": "TMS", "last_tool": "loi", "last_entity": "defect", "last_time_from": HQ, "last_time_to": HQ})
r = hoi("Thế còn từ sáng tới giờ tình hình lỗi thì sao ?", sid="p4-i")
kyr = {(q.get("from"), q.get("to")) for p, q in r["mes"] if "defect" in p}
check("I1 B97: lượt lỗi lấy kỳ HÔM NAY (không phải 20/10, không phải tháng này)", kyr == {(HOM, HOM)}, (kyr, r["text"][:160]))
LLM.xoa()
Ctx.gan("p4-i2", {"factory_code": "TMS", "last_tool": "loi", "last_entity": "defect", "last_time_from": HQ, "last_time_to": HQ})
r = hoi("Thế còn từ sáng tới giờ tình hình lỗi thì sao ?", sid="p4-i2")     # LLM chết: bộ đọc xác định vẫn phải đủ
kyr = {(q.get("from"), q.get("to")) for p, q in r["mes"] if "defect" in p}
check("I2 B97 (LLM chết): vẫn kỳ HÔM NAY", kyr == {(HOM, HOM)}, (kyr, r["text"][:160]))

# ---- J. cách lách: cùng cụm nhưng đổi neo ngày -> KHÔNG được ép về hôm nay
dat_mes(lich=LICH1, quet=[])
r = hoi("Hôm qua từ sáng tới giờ sản lượng TMS")
check("J1 'hôm qua từ sáng tới giờ' không được trả kỳ hôm nay như thể là câu 'hôm nay'",
      not goi_ngay(r), (r["mes"], r["text"][:200]))

TG.bat = _bat_goc
ket("MHM-P4-GHEP")
