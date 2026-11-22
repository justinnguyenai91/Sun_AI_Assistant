# KHOAN-E987-M4-TUAN-THANG-V1: tuan N / dau / cuoi cua thang M (GS E987).
# 0 LLM / 0 MES that: replay qua duong prod select(q, {'factory_code':
# 'TMS'}, locale), chi monkeypatch groq_keys.chat_async tra phieu that
# (6 row E980 + 2 row E984, today 2026-11-22 trung ngay DO), cong cac ca
# luat truc tiep qua doi_moc voi hom_nay co dinh. Chay:
#   cd Backend && python3 tests/test_e987_week_of_month.py
# Cuoi: 'Passed: <dat>/<tong>' (run_all._verdict doc dong nay).
import asyncio, copy, json, os, sys
from datetime import date, datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[0]))
from _groq_keys_fallback import install_if_missing as _gk_fb
_gk_fb()
os.environ.update({"BACKEND": "groq", "API_KEYS": "khoa-thu-e987", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false", "MES_FACTORY_BASE_URLS": json.dumps({"FAC01": "http://khong-duoc-dung:1"}), "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1", "EXTERNAL_API_TOKEN": "tokE987", "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://e987:x@127.0.0.1:1/khong_co"})
from app.ai import groq_keys
groq_keys.has_keys = lambda: True
from app.planner import tool_selector
from app.planner import kieu_thoi_gian as kt
from app.planner.kieu_thoi_gian import HoiLai
from app.app import _needs_period_question
import logging
logging.disable(logging.INFO)
WS = str(Path(__file__).resolve().parents[2])
CUR = {}
CA = [0]
LOI = []


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("FAIL %s %s" % (name, detail))


async def _fake_chat_async(payload, timeout=None):
    return {"choices": [{"message": {"content": json.dumps(CUR["ticket"], ensure_ascii=False)}, "finish_reason": "stop"}]}


groq_keys.chat_async = _fake_chat_async

TODAY = date(2026, 11, 22)
BG = datetime(2026, 11, 22, 9, 0)
CTX = {"factory_code": "TMS"}


def _tr(frm, to, chi_tiet="ky_lich"):
    return {"from": frm, "to": to, "do_chi_tiet": chi_tiet, "nguon": "khung"}


async def _replay(row):
    CUR["ticket"] = copy.deepcopy(row["ticket"])
    return await tool_selector.select(row["question"], CTX, row["locale"])


# (a) 6 row PHIEU-THAT-E980: luat tuan-cua-thang, ngay phai noi ro from/to.
async def _a():
    rows = json.load(open(WS + "/docs/phien/PHIEU-THAT-E980.json"))
    exp_tr = [
        _tr("2026-10-05", "2026-10-11"),
        _tr("2026-10-26", "2026-10-31"),
        _tr("2026-11-01", "2026-11-01"),
        _tr("2026-10-05", "2026-10-11"),
        _tr("2026-10-05", "2026-10-11", "ngay_ten"),
    ]
    for i in range(5):
        p = await _replay(rows[i])
        check("a%d_kind_tool" % i, p.get("kind") == "data" and p.get("tool") == "san_luong" and p.get("entity") == "production", str(p.get("kind")) + "/" + str(p.get("tool")))
        check("a%d_time_result" % i, p.get("time_result") == exp_tr[i], str(p.get("time_result")))
        check("a%d_args" % i, p.get("args") == {"factory": "FAC01", "from": exp_tr[i]["from"], "to": exp_tr[i]["to"], "group_by": ["line"]}, str(p.get("args")))
        check("a%d_missing" % i, p.get("missing") is None, str(p.get("missing")))
        check("a%d_no_ask" % i, _needs_period_question(p, CTX, text=rows[i]["question"]) is False, str(p.get("time_result")))
    # row 5: thang trong phieu rong -> hoi lai, khong doan thang (Hang A:
    # plan gio co time_result, khong nho cong app nua).
    p = await _replay(rows[5])
    check("a5_kind_tool", p.get("kind") == "data" and p.get("tool") == "dem_serial", str(p.get("tool")))
    check("a5_time_result", p.get("time_result") == {"hoi_lai": "khong_ro", "nguyen_van": "tuần 2 tháng 10", "phrase": "tuần 2 tháng 10"}, str(p.get("time_result")))
    check("a5_no_period_args", "from" not in (p.get("args") or {}) and "to" not in (p.get("args") or {}), str(p.get("args")))
    check("a5_missing", p.get("missing") is None, str(p.get("missing")))
    check("a5_ask", _needs_period_question(p, CTX, text=rows[5]["question"]) is True, str(p.get("time_result")))


# (b) Luat truc tiep qua doi_moc, hom_nay co dinh (khong qua select).
# doi_moc tra ve HoiLai nhu gia tri (khong raise) o mot so duong.
def _b():
    def _doi(f, hom_nay=TODAY, loai="kho"):
        try:
            out = kt.doi_moc(f, hom_nay, BG, loai)
        except HoiLai as e:
            return "HoiLai(%s)" % e.ly_do
        if isinstance(out, HoiLai):
            return "HoiLai(%s)" % out.ly_do
        return out
    # Tuan 1 / cuoi cat theo thang: thang bat dau Thu 6/2026.
    check("b_jun_w1", _doi({"kieu": "ky_lich", "don_vi": "tuan", "nguyen_van": "tuần 1 tháng 6 năm 2026"}) == _tr("2026-06-01", "2026-06-07"))
    check("b_jun_last", _doi({"kieu": "ky_lich", "don_vi": "tuan", "nguyen_van": "tuần cuối tháng 6 năm 2026"}) == _tr("2026-06-29", "2026-06-30"))
    # Thang 11/2026 bat dau Chu nhat: tuan 1 chi co 1/11; tuan 5 = 23..29/11.
    check("b_nov_w1", _doi({"kieu": "ky_lich", "don_vi": "tuan", "nguyen_van": "tuần 1 tháng 11"}) == _tr("2026-11-01", "2026-11-01"))
    check("b_nov_w5", _doi({"kieu": "ky_lich", "don_vi": "tuan", "nguyen_van": "tuần 5 tháng 11"}, hom_nay=date(2026, 11, 30)) == _tr("2026-11-23", "2026-11-29"))
    # Tuan 6 thang 11 ton tai (30/11) nhung o tuong lai so voi 22/11.
    check("b_nov_w6_future", _doi({"kieu": "ky_lich", "don_vi": "tuan", "nguyen_van": "tuần 6 tháng 11"}) == "HoiLai(tuong_lai)")
    # Thang 2/2027 (bat dau Thu 2, 28 ngay, dung 4 tuan): tuan 5 khong co.
    check("b_feb27_w5", _doi({"kieu": "ky_lich", "don_vi": "tuan", "nguyen_van": "tuần 5 tháng 2 năm 2027"}) == "HoiLai(khong_ro)")
    # Tuan khong ton tai hoi lai, khong roi ve ca thang: tuan 6 thang 2,
    # tuan 7 / tuan 12 thang 10, tenth week / week 7 (en).
    check("b_feb_w6", _doi({"kieu": "ky_lich", "don_vi": "tuan", "nguyen_van": "tuần 6 tháng 2"}) == "HoiLai(khong_ro)")
    check("b_oct_w7", _doi({"kieu": "ky_lich", "don_vi": "tuan", "nguyen_van": "tuần 7 tháng 10"}) == "HoiLai(khong_ro)")
    check("b_oct_w12", _doi({"kieu": "ky_lich", "don_vi": "tuan", "nguyen_van": "tuần 12 tháng 10"}) == "HoiLai(khong_ro)")
    check("b_en_tenth", _doi({"kieu": "ky_lich", "don_vi": "tuan", "nguyen_van": "tenth week of October"}) == "HoiLai(khong_ro)")
    check("b_en_w7", _doi({"kieu": "ky_lich", "don_vi": "tuan", "nguyen_van": "week 7 of October"}) == "HoiLai(khong_ro)")
    # Tuan dang chay cat o hom nay (H67): hom 18/11 (Thu), loai san_xuat
    # cat ky mo, loai ke_hoach giu tron tuan.
    check("b_open_sx", _doi({"kieu": "ky_lich", "don_vi": "tuan", "nguyen_van": "tuần 4 tháng 11"}, hom_nay=date(2026, 11, 18), loai="san_xuat") == _tr("2026-11-16", "2026-11-18"))
    check("b_open_kh", _doi({"kieu": "ky_lich", "don_vi": "tuan", "nguyen_van": "tuần 4 tháng 11"}, hom_nay=date(2026, 11, 18), loai="ke_hoach") == _tr("2026-11-16", "2026-11-22"))
    # So thu tu khong co thang -> hoi lai, khong doan thang.
    check("b_bare_w2", _doi({"kieu": "ky_lich", "don_vi": "tuan", "nguyen_van": "tuần 2"}) == "HoiLai(khong_ro)")
    # "trong 6 thang" la khoang thoi gian, khong phai thang 6: hoi lai,
    # khong roi ve ca thang 6; thang that + khoang thi van giai duoc.
    check("b_trong_6_thang", _doi({"kieu": "ky_lich", "don_vi": "tuan", "nguyen_van": "lỗi tuần 3 trong 6 tháng"}) == "HoiLai(khong_ro)")
    check("b_thang9_trong_6_thang", _doi({"kieu": "ky_lich", "don_vi": "tuan", "nguyen_van": "tuần 3 tháng 9 trong 6 tháng"}) == _tr("2026-09-14", "2026-09-20"))


# (c) Khong doi so voi goc (gia tri goc do bang stash o base cc97a5ee6efc),
# tru 'tuan dau thang' (GS E991: = tuan 1 theo E987) va 'tuan dau thang
# nay' (row 2, da kiem o (a)). DET 'theo tuan' do bo canh kiem
# (test_thoi_gian_chung, test_b65_4b), khong do file nay.
def _c():
    def _doi(f, hom_nay=TODAY, loai="kho"):
        try:
            out = kt.doi_moc(f, hom_nay, BG, loai)
        except HoiLai as e:
            return "HoiLai(%s)" % e.ly_do
        if isinstance(out, HoiLai):
            return "HoiLai(%s)" % out.ly_do
        return out
    check("c_tuan_nay", _doi({"kieu": "ky_lich", "don_vi": "tuan", "vi_tri": "nay", "nguyen_van": "tuần này"}) == _tr("2026-11-16", "2026-11-22"))
    check("c_tuan_truoc", _doi({"kieu": "ky_lich", "don_vi": "tuan", "vi_tri": "truoc", "nguyen_van": "tuần trước"}) == _tr("2026-11-09", "2026-11-15"))
    check("c_tuan_gan_nhat", _doi({"kieu": "ky_lich", "don_vi": "tuan", "vi_tri": "gan_nhat", "nguyen_van": "tuần gần nhất"}) == "HoiLai(ky_lich_la)")
    check("c_tuan_dau_thang", _doi({"kieu": "ky_lich", "don_vi": "tuan", "nguyen_van": "tuần đầu tháng"}) == _tr("2026-11-01", "2026-11-01"))
    check("c_tuan_cuoi_thang_future", _doi({"kieu": "ky_lich", "don_vi": "tuan", "nguyen_van": "tuần cuối tháng"}) == "HoiLai(tuong_lai)")
    check("c_dau_thang_tron", _doi({"kieu": "ky_lich", "don_vi": "thang", "nguyen_van": "đầu tháng"}) == "HoiLai(ranh_trong_thang)")


# (d) 2 row PHIEU-THAT-E984 ngoai pham vi: byte nhu goc (tru gio_den chay).
async def _d():
    rows = json.load(open(WS + "/docs/phien/PHIEU-THAT-E984.json"))
    for i, row in enumerate(rows):
        p = await _replay(row)
        exp = row["plan"]
        if i == 0:
            # ung19 merge (S2): E986 (M3, GS E986) is on the same tree; a
            # one-day frame naming two day parts ('this morning vs this
            # afternoon') now asks back khong_ro instead of running one
            # period, so this row is pinned to that ask-back.
            check("d0_kind_tool", (p.get("kind"), p.get("tool")) == (exp.get("kind"), exp.get("tool")), str((p.get("kind"), p.get("tool"))))
            check("d0_time_result E986 ask-back", (p.get("time_result") or {}).get("hoi_lai") == "khong_ro", str(p.get("time_result")))
            check("d0_ask E986", _needs_period_question(p, CTX, text=row["question"]) is True, str(p.get("time_result")))
            continue
        check("d%d_kind_tool" % i, (p.get("kind"), p.get("tool"), p.get("entity")) == (exp.get("kind"), exp.get("tool"), exp.get("entity")), str((p.get("kind"), p.get("tool"))))
        check("d%d_args" % i, p.get("args") == exp.get("args"), str(p.get("args")))
        check("d%d_missing" % i, p.get("missing") == exp.get("missing"), str(p.get("missing")))
        got_tr = dict(p.get("time_result") or {})
        exp_tr = dict(exp.get("time_result") or {})
        got_tr.pop("gio_den", None)
        exp_tr.pop("gio_den", None)
        check("d%d_time_result" % i, got_tr == exp_tr, str(p.get("time_result")))
        hoi_exp = _needs_period_question(exp, CTX, text=row["question"])
        check("d%d_ask" % i, _needs_period_question(p, CTX, text=row["question"]) == hoi_exp, str(p.get("time_result")))


async def main():
    await _a()
    _b()
    _c()
    await _d()


asyncio.run(main())
print("Passed: %d/%d" % (CA[0] - len(LOI), CA[0]))
sys.exit(1 if LOI else 0)
