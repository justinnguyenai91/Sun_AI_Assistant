# -*- coding: utf-8 -*-
# REVIEW cham cheo MUSE-NEN-N3v2-L2 (M1 cham M2), vong cuoi.
# Chay: python tests/test_rv_NEN-N3v2-L2.py (tu Backend).
# Y nghia: (1) group_by/note khi rot chieu (dieu kien S2-2) - cac bo cua bai khong khang dinh,
# dot bien M4 (cap [:1]) va M5 (bo ghi chu) deu lot qua bo cua bai, file nay bat ca hai;
# (2) cac ca lach cung lop (en/ko/viet hoa/lap/oee/loi/ten sau moc/DJVN/mo-ho) - xanh tren SAU.
# Ten that tu kem/danh-muc-ten.yaml. Khong chep regex/bang cua san pham, chi khang dinh hanh vi.
import asyncio, logging, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
os.environ.update({"BACKEND": "groq", "API_KEYS": "khoa-thu", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "true", "MES_FACTORY_BASE_URLS": '{"TMS": "http://127.0.0.1:1", "DJVN": "http://127.0.0.1:1"}', "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1", "EXTERNAL_API_TOKEN": "tokTester", "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/khong_co"})
from app import app as appmod
from app.adapters import data_notes
from app.planner import nhieu_line_noi as nn
from app.planner import thuc_the as tt
fails = 0
total = 0
def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, info)
class Kho:
    ma = {"FAC01": tt.tao_chi_muc_ma([("line", x) for x in ("CA01", "RA01", "SA01", "MO01", "BA00")]), "DJVN1": tt.tao_chi_muc_ma([("line", x) for x in ("SH01", "BA01", "BA02", "PR01", "ASSB", "ARMC")])}
    pk = {"FAC01": [{"line_code": "CA01", "line_id": 101, "line_state": "RUNNING"}, {"line_code": "RA01", "line_id": 202, "line_state": "RUNNING"}, {"line_code": "SA01", "line_id": 303, "line_state": "RUNNING"}, {"line_code": "MO01", "line_id": 404, "line_state": "RUNNING"}], "DJVN1": [{"line_code": "SH01", "line_id": 11, "line_state": "RUNNING"}, {"line_code": "PR01", "line_id": 31, "line_state": "RUNNING"}, {"line_code": "BA01", "line_id": 41, "line_state": "RUNNING"}, {"line_code": "BA02", "line_id": 42, "line_state": "RUNNING"}, {"line_code": "ASSB", "line_id": 51, "line_state": "RUNNING"}, {"line_code": "ARMC", "line_id": 52, "line_state": "RUNNING"}]}
    @staticmethod
    async def nap_ma(fac):
        return Kho.ma.get(tt.api_code(fac), tt.tao_chi_muc_ma([]))
    @staticmethod
    async def nap_may(fac):
        return []
    @staticmethod
    async def nap_pk(fac):
        return Kho.pk.get(tt.api_code(fac), [])
    @staticmethod
    async def co_quyen(fac_api, tool_plan):
        return []
def km(text, fac, tool, group_by=None):
    plan = {"kind": "data", "entity": "production", "tool": tool, "args": {"from": "2026-10-01", "to": "2026-10-31"}}
    if group_by is not None:
        plan["args"]["group_by"] = list(group_by)
    data_notes.begin()
    r = asyncio.run(appmod._kiem_ma_go(text, fac, plan, None, "vi"))
    notes = " | ".join(str(n) for n in data_notes.snapshot()["notes"])
    return (r.get("nhieu_line") or {}).get("lines"), bool(r.get("hoi")), plan["args"].get("group_by"), notes
def ck(name, text, fac, tool, exp):
    got, hoi, _gb, _nt = km(text, fac, tool)
    check(name, got == exp, str(got))
def main():
    got, hoi, gb, notes = km("dừng máy line CA01 và line rotor a hôm qua", "TMS", "dung_may", ["equipment", "shift"])
    check("groupby_rot_2chieu", got == ["CA01", "RA01"] and gb == ["line", "equipment"], str((got, gb)))
    check("note_rot_chieu_shift", "shift" in notes, notes)
    got, hoi, gb, notes = km("dừng máy line CA01 và line rotor a hôm qua", "TMS", "dung_may", ["equipment"])
    check("groupby_khong_rot", got == ["CA01", "RA01"] and gb == ["line", "equipment"], str((got, gb)))
    ck("lach_en_2ten", "downtime of line rotor a and line stator a yesterday", "TMS", "dung_may", ["RA01", "SA01"])
    ck("lach_ko_2ten", "어제 line rotor a와 line stator a 정지 시간 알려줘", "TMS", "dung_may", ["RA01", "SA01"])
    ck("lach_vi_3ten", "dừng máy line rotor a, line stator a và line CA01 hôm qua", "TMS", "dung_may", ["RA01", "SA01", "CA01"])
    ck("lach_sanluong_2ten", "sản lượng line rotor a và line stator a hôm qua", "TMS", "san_luong", ["RA01", "SA01"])
    ck("lach_oee_2ten", "oee line rotor a và line stator a hôm qua", "TMS", "oee", ["RA01", "SA01"])
    ck("lach_loi_2ten", "lỗi line rotor a và line stator a hôm qua", "TMS", "loi", ["RA01", "SA01"])
    ck("lach_viet_hoa", "Dừng Máy LINE ROTOR A Và LINE STATOR A Hôm Qua", "TMS", "dung_may", ["RA01", "SA01"])
    ck("lach_lap", "dừng máy line rotor a và line rotor a và line stator a hôm qua", "TMS", "dung_may", ["RA01", "SA01"])
    ck("lach_hai_cham", "dừng máy: line rotor a và line stator a hôm qua", "TMS", "dung_may", ["RA01", "SA01"])
    ck("lach_ten_sau_moc", "dừng máy line rotor a và line stator a hôm qua và line CA01", "TMS", "dung_may", ["RA01", "SA01", "CA01"])
    ck("lach_djvn_ass_arm", "dừng máy line ass b và line arm c hôm qua", "DJVN", "dung_may", ["ASSB", "ARMC"])
    got, hoi, _gb, _nt = km("dừng máy SH01, PR01 và line BASE hôm qua", "DJVN", "dung_may")
    check("lach_djvn_moho_hoi_chu_khong_im_lang", got is None and hoi, str((got, hoi)))
if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    goc = (tt.nap_danh_muc_ma, tt.nap_danh_muc_may, nn.nap_danh_muc_line_pk, appmod._nha_may_co_quyen, os.environ.get("DW_READ_ENABLED"))
    tt.nap_danh_muc_ma, tt.nap_danh_muc_may = Kho.nap_ma, Kho.nap_may
    nn.nap_danh_muc_line_pk = Kho.nap_pk
    appmod._nha_may_co_quyen = Kho.co_quyen
    os.environ["DW_READ_ENABLED"] = "true"
    try:
        main()
    finally:
        tt.nap_danh_muc_ma, tt.nap_danh_muc_may, nn.nap_danh_muc_line_pk, appmod._nha_may_co_quyen = goc[:4]
        if goc[4] is None:
            os.environ.pop("DW_READ_ENABLED", None)
        else:
            os.environ["DW_READ_ENABLED"] = goc[4]
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)
