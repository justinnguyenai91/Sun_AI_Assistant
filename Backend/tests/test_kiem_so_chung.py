# -*- coding: utf-8 -*-
"""B65-2 luot 1 — tang 7 kiem so, CHE DO CHI GHI LOG (app/ai/kiem_so.py + cam vao analyze()).

A. kiem() tren bang loi gia: so DUNG (o bang, 82,24<->82.2, 1.234<->1,234, %, ngay, ma line co so, Σ cot, gop Σ/Σ,
   ty le tung dong, nhan dinh, cau hoi, nghin / trieu) KHONG bi gan co; so BIA (so la, chenh lech LLM tu tinh,
   trung binh cong %) PHAI bi gan co.
B. Dot bien: tha long tap so (moi so deu khop / sai so x100 / bo che ngay-ma) -> bo ca A phai HONG.
C. Dau vao rac: text rong / None / rat dai / ky tu an / surrogate, rows None / rong / co None / chuoi so VN-EN,
   nhan_dinh long sau / vong, cau khong so -> khong nem loi; ghi_nguon khi chua begin() -> bo qua.
D. ban_ghi: dong [KiemSo] co request_id / answer_kind / nguon / cau hoi <= 80 ky tu / so_la <= 10; token / khoa
   trong cau hoi va chat_text bi che (ca khi cat ngang token).
E. Qua /analyze (Groq / planner / Redis gia): moi duong (planner + synthesis, tom tat du phong, chi_ra_top, bang cu
   about_result / chi_ra_top / offline, chat, hoi_sau / tra_kho / truy_vet ve duong cu, hoi_sau / tra_kho tra loi co
   dinh, truy vet, hoi lai, capability...) -> chat_text / blocks / ma HTTP GIONG HET khi tat tang 7, co dong
   [KiemSo], body khong co kiem_so, record_exchange nhan kiem_so; so dung khong co, so bia co; kiem_so vo -> van 200.
F. record_exchange luu kiem_so trong response_json; /history bo khoa kiem_so.
G. Grep gac: _analyze_impl( chi goi trong analyze(); kiem_so.py chi import stdlib + module Sun.
H. Luot 2: nguon ca_nhan / ten_goi / chu_de_chi_kho; cau co dinh co so (ten goi mo ho) phai ghi nguon -> so_la rong.

Chay:  python tests/test_kiem_so_chung.py   (tu thu muc Backend). Khong goi Groq / MES / Redis / DB that.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import copy
import io
import json
import logging
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-b65-2"
TOKEN_DV = "tokB65-2-DichVu-9f8e7d6c5b4a"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": TOKEN_DV, "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b652:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import hoi_sau_service, mes_gateway, tra_kho_service, truy_vet_service  # noqa: E402
from app.ai import groq_keys, kiem_so, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
import _fake_selector as fs  # noqa: E402  (plan builders: the suite's own Groq fake answers the one selector call)
import _ticket_plan as _tp  # noqa: E402

fails = 0
total = 0


IM = [False]  # dang chay dot bien: SAI la mong doi, khong in


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        if not IM[0]:
            print("SAI ", name)


# ============================================================================ A. kiem() tren bang loi gia
ROWS = [
    {"lineCode": "FC01", "totalPlanQty": 1000, "totalActualQty": 822.4, "totalDefectQty": "12"},
    {"lineCode": "RA01", "totalPlanQty": "1,500", "totalActualQty": 1234, "totalDefectQty": 3},
    {"lineCode": "TMS-023-0001", "totalPlanQty": 900, "totalActualQty": 900, "totalDefectQty": None},
]
# Σ ke hoach 3400, Σ thuc te 2956.4, Σ loi 15; Σ/Σ dat = 86.95%; dong 1 = 82.24%, dong 2 = 82.27%, dong 3 = 100%
ND = {"tong": {"plan_attainment": {"gia_tri": 86.95, "gop": True}}, "xep_hang": [{"ma": "FC01", "gia_tri": 82.24}],
      "trang_thai": "khong_dat", "nguong": {"dat": 95}}
NGUON = {"rows": [ROWS], "nhan_dinh": [ND], "van_ban": ["Kết quả có thể bị cắt ở 500 dòng đầu."]}
CAU_HOI = "sản lượng tháng 9/2026 của top 5 line, ngưỡng 90%"

DUNG = [
    ("o bang (so)", "Line RA01 thực tế 1234 sản phẩm."),
    ("82,24 VN", "FC01 đạt 82,24% kế hoạch."),
    ("82.2 lam tron", "FC01 đạt khoảng 82.2%."),
    ("82 lam tron nguyen", "FC01 đạt khoảng 82%."),
    ("1.234 VN nghin", "RA01 làm 1.234 sp."),
    ("1,234 EN nghin", "RA01 làm 1,234 sp."),
    ("chuoi '1,500' trong o", "Kế hoạch RA01 là 1.500."),
    ("Σ cot", "Tổng thực tế 2.956,4 sản phẩm, tổng kế hoạch 3,400."),
    ("Σ cot nguyen", "Tổng lỗi 15 sản phẩm."),
    ("gop Σ/Σ", "Cả bảng đạt 86,95% kế hoạch (Σ/Σ)."),
    ("ty le dong", "RA01 đạt 82,27%, TMS-023-0001 đạt 100%."),
    ("nhan dinh nguong", "Ngưỡng đạt là 95%."),
    ("so dong", "Bảng có 3 line."),
    ("ngay / gio / thang", "Số liệu ngày 14/10/2026 lúc 08:30, tháng 9, ngày 2026-10-14, năm 2026."),
    ("ma line co so", "Line FC01 và RA01, máy TMS-023-0001."),
    ("so thu tu dong", "1. FC01\n2. RA01\n3. TMS-023-0001"),
    ("cau hoi", "Bạn hỏi top 5 line, ngưỡng 90%."),
    ("ghi chu / data_notes", "Kết quả có thể bị cắt ở 500 dòng đầu."),
    ("nghin", "Tổng kế hoạch khoảng 3,4 nghìn."),
    ("ty le 0..1 x100", None),  # dien o duoi (nguon rieng)
    ("so 0", "Không có lỗi nào ở 0 line."),
    ("khong co so", "Mọi line đều chạy ổn."),
]
BIA = [
    ("so la", "RA01 lỗi 999 sản phẩm.", "999"),
    ("chenh lech LLM tu tinh", "TMS-023-0001 cao hơn FC01 77,6 sản phẩm.", "77,6"),
    ("trung binh cong %", "Trung bình đạt 88,17% kế hoạch.", "88,17%"),
    ("so bia lan so dung", "FC01 đạt 82,24%, RA01 đạt 91,5%.", "91,5%"),
    # "Doanh thu 7" khong dung duoc: "thu 7" (thu bay) bi che la moc ky — dung luat "khong chac -> khong co"
    ("trieu bia", "Lợi nhuận 7 triệu.", "7"),
]


def _a_dung():
    loi = []
    for ten, text in DUNG:
        if text is None:
            r = kiem_so.kiem("Hiệu suất 87,5%.", "", {"rows": [[{"ty_le": 0.875}]]})
        else:
            r = kiem_so.kiem(text, CAU_HOI, NGUON)
        if r["so_la"]:
            loi.append((ten, r["so_la"]))
    return loi


def _a_bia():
    loi = []
    for ten, text, so in BIA:
        r = kiem_so.kiem(text, CAU_HOI, NGUON)
        if not any(x["gia_tri"] == so for x in r["so_la"]):
            loi.append((ten, r["so_la"]))
    return loi


def phan_a():
    l1 = _a_dung()
    check("A1 so dung khong bi gan co: %s" % l1, not l1)
    l2 = _a_bia()
    check("A2 so bia bi gan co: %s" % l2, not l2)
    r = kiem_so.kiem("FC01 đạt 82,24%, RA01 đạt 91,5%.", CAU_HOI, NGUON)
    check("A3 so_cau dem so da xet (%s)" % r, r["so_cau"] == 2 and len(r["so_la"]) == 1)
    check("A4 doan trich <= 30 ky tu, chua so", len(r["so_la"][0]["doan"]) <= 30 and "91,5" in r["so_la"][0]["doan"])
    r = kiem_so.kiem("Số liệu ngày 14/10/2026, line FC01.", "", NGUON)
    lt = {x["ly_do"] for x in r["loai_tru"]}
    check("A5 loai_tru ghi ly do ngay / ma (%s)" % r["loai_tru"], {"ngay", "ma"} <= lt and r["so_cau"] == 0)
    # "95,5" doc la 95.5 (khong phai 955)
    r = kiem_so.kiem("OEE 95,5%.", "", {"rows": [[{"oee": 95.5}]]})
    check("A6 '95,5' = 95.5 khop", not r["so_la"])
    r = kiem_so.kiem("OEE 955.", "", {"rows": [[{"oee": 95.5}]]})
    check("A7 955 khong khop 95.5", r["so_la"])
    # khong co nguon nao -> moi so (tru loai tru) la so la
    r = kiem_so.kiem("Sun hỗ trợ 45 container.", "", None)
    check("A8 khong nguon -> so la (%s)" % r, [x["gia_tri"] for x in r["so_la"]] == ["45"])
    # 'M' hoa = trieu, 'm' thuong = met
    r = kiem_so.kiem("Tổng 3M", "", {"rows": [[{"x": 3000000}]]})
    check("A9 3M = 3 trieu khop", not r["so_la"])
    r = kiem_so.kiem("Dây dài 3 m", "", {"rows": [[{"x": 3000000}]]})
    check("A10 '3 m' (met) khong nhan trieu -> so la", [x["gia_tri"] for x in r["so_la"]] == ["3"])


# ============================================================================ B. dot bien
def phan_b():
    # B65-2b: kiem() lay tap qua _tap_va_tong (tap, dem/tong theo nhan, tong) -> dot bien dat o do
    goc_co, goc_tap, goc_che = kiem_so._co_trong, kiem_so._tap_va_tong, kiem_so._CHE
    try:
        kiem_so._co_trong = lambda tap, v, sai: True
        check("B1 dot bien 'moi so deu khop' -> A2 phai hong", len(_a_bia()) == len(BIA))
        kiem_so._co_trong = lambda tap, v, sai: goc_co(tap, v, sai * 100)
        check("B2 dot bien sai so x100 -> A2 phai hong (%d)" % len(_a_bia()), len(_a_bia()) >= 2)
        kiem_so._co_trong = goc_co
        kiem_so._tap_va_tong = lambda n, q=None: (sorted(goc_tap(n, q)[0] + [float(i) for i in range(0, 1001)]),)\
            + tuple(goc_tap(n, q)[1:])
        check("B3 dot bien them 0..1000 vao tap -> A2 phai hong", len(_a_bia()) >= 1)
        kiem_so._tap_va_tong = goc_tap
        kiem_so._CHE = []
        check("B4 dot bien bo che ngay / thu tu -> A1 phai hong", len(_a_dung()) >= 1)
    finally:
        kiem_so._co_trong, kiem_so._tap_va_tong, kiem_so._CHE = goc_co, goc_tap, goc_che
    check("B5 sau dot bien tra lai: A1 + A2 lai dat", not _a_dung() and not _a_bia())


# ============================================================================ C. dau vao rac
class Vong(dict):
    pass


def phan_c():
    vong = Vong(a=1)
    vong["tu_tro"] = vong
    sau = {"x": 1}
    cur = sau
    for i in range(500):
        cur["con"] = {"v": i}
        cur = cur["con"]
    texts = [None, "", "   ", "​​", "a" * 50000 + " 5", "\ud800 12", "1​234", "５０", "−5%", "%%%",
             "1.2.3.4", "1,2,3", "12,34,56", "+-1", "--5", ".5", ",5", "5.", "9" * 400, "1e400", "NaN", "inf",
             "١٢٣", "\x00\x07 7", 12345, 3.5, ["5"], {"a": 5}, b"5", "🙂 3️⃣ 4", "#1 #2", "x" * 30 + "1" * 30]
    rowss = [None, [], [None], [None, 1, "x"], [{}], [{"a": None}], [{"a": "1.234,5"}, {"a": "1,234.5"}],
             [{"a": float("nan")}, {"a": float("inf")}, {"a": 10 ** 400}], [{"a": [1, {"b": "7"}]}], "khong phai list",
             [{"a": True}], [{"k%d" % i: i for i in range(300)}]]
    nds = [None, vong, sau, [1, [2, [3, [4]]]], "chuoi 5", 7, {1, 2}, (3, 4)]
    n_ok = 0
    for t in texts:
        for rows in rowss:
            for nd in nds:
                try:
                    r = kiem_so.kiem(t, "câu hỏi 3", {"rows": [rows], "nhan_dinh": [nd], "van_ban": [None, 5, "x"]})
                    ok = isinstance(r, dict) and set(r) == {"so_cau", "so_la", "loai_tru"}
                except Exception as e:  # noqa: BLE001
                    ok = False
                    print("   nem", type(e).__name__, repr(t)[:30], repr(rows)[:30])
                n_ok += ok
    check("C1 %d to hop rac -> khong nem loi, dung khoa" % (len(texts) * len(rowss) * len(nds)),
          n_ok == len(texts) * len(rowss) * len(nds))
    for nguon in (None, "x", 5, [], {"rows": None}, {"rows": "abc"}, {"rows": [None]}, {"van_ban": 7}):
        try:
            kiem_so.kiem("5 sp", None, nguon)
            ok = True
        except Exception:  # noqa: BLE001
            ok = False
        check("C2 nguon rac %r khong nem loi" % (nguon,), ok)
    # chuoi rat dai: gioi han thoi gian (che do log khong duoc lam cham request)
    # CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
    # cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
    import time as _t
    t0 = _t.process_time()
    big = [{"lineCode": "L%d" % i, "totalPlanQty": i * 10, "totalActualQty": i * 9, "totalDefectQty": i % 7,
            "oee_pct": "%d,%d" % (i % 100, i % 10)} for i in range(2000)]
    kiem_so.kiem(("Line L5 đạt 90%, tổng 123.456 sp. " * 400), "x", {"rows": [big], "nhan_dinh": [ND]})
    dt = _t.process_time() - t0
    print("C3 DO: 2000 dong x 5 cot + 16 KB van ban -> %.2f s" % dt)
    check("C3 2000 dong + 16 KB van ban < 5 s (%.2f)" % dt, dt < 5)
    t0 = _t.process_time()
    for xau in ("1" * 20000, "1." * 10000, "1," * 10000, "thang " * 4000, "a1-" * 6000, "​1" * 10000,
                 " " * 20000 + "x", " - " * 7000, "** " * 7000, "1 /" * 7000, "top #" * 5000):
        kiem_so.kiem(xau, xau, {"van_ban": [xau]})
    check("C4 ReDoS 11 xau 20 KB < 5 s", _t.process_time() - t0 < 5)
    # contextvar: chua begin -> ghi_nguon bo qua; begin -> ghi; rac khong nem
    import contextvars
    ctx = contextvars.copy_context()

    def _chay():
        kiem_so._state.set(None)
        kiem_so.ghi_nguon(rows=[{"a": 1}])
        a = kiem_so.nguon_hien_tai()
        kiem_so.begin()
        kiem_so.ghi_nguon(rows=[{"a": 1}], nhan_dinh={"b": 2}, van_ban="c 3")
        kiem_so.ghi_nguon(rows="x", nhan_dinh=None, van_ban=[None, "d"])
        kiem_so.ghi_nguon(rows=None)
        b = kiem_so.nguon_hien_tai()
        return a, b

    a, b = ctx.run(_chay)
    check("C5 chua begin -> rong", a == {"rows": [], "nhan_dinh": [], "van_ban": []})
    check("C6 begin + ghi_nguon (%s)" % b, b["rows"] == [[{"a": 1}]] and b["nhan_dinh"] == [{"b": 2}]
          and b["van_ban"] == ["c 3", "d"])
    # So khong huu han / int tran float / Decimal (kieu asyncpg) o rows lan nhan_dinh
    from decimal import Decimal
    r = kiem_so.kiem("Giá trị 12,5 và 7.", "", {"rows": [[{"a": Decimal("12.5"), "b": 10 ** 400, "c": -10 ** 400}]],
                                               "nhan_dinh": [{"x": 10 ** 400, "y": Decimal("7"), "z": float("nan")}]})
    check("C7 Decimal doc la so, int 10**400 / NaN khong lam vo (%s)" % r, r["so_la"] == [] and r["so_cau"] == 2)
    r = kiem_so.kiem("Số " + "9" * 400 + " lạ.", "", {"rows": [[{"a": 1e308}]]})
    check("C8 token 400 chu so (float inf) -> khong_doc_duoc, khong khop gia (%s)" % r["loai_tru"][:1],
          r["so_cau"] == 0 and any(x["ly_do"] == "khong_doc_duoc" for x in r["loai_tru"]))

    # ContextVar: hai request song song khong thay nguon cua nhau
    async def _req(ten, n):
        kiem_so.begin()
        kiem_so.ghi_nguon(van_ban="%s %d" % (ten, n))
        await asyncio.sleep(0.01)
        kiem_so.ghi_nguon(rows=[{"v": n}])
        await asyncio.sleep(0)
        return kiem_so.nguon_hien_tai()

    async def _hai():
        return await asyncio.gather(_req("a", 111), _req("b", 222))

    ra, rb = asyncio.new_event_loop().run_until_complete(_hai())
    check("C9 gather 2 request -> nguon tach rieng", ra["van_ban"] == ["a 111"] and rb["van_ban"] == ["b 222"]
          and ra["rows"] == [[{"v": 111}]] and rb["rows"] == [[{"v": 222}]])


# ============================================================================ D. ban_ghi / log
class BatLog(logging.Handler):
    dong = []

    def emit(self, record):
        try:
            BatLog.dong.append(record.getMessage())
        except Exception:  # noqa: BLE001
            pass


def _kiemso_log():
    out = []
    for m in BatLog.dong:
        if m.startswith("[KiemSo] {"):
            out.append(json.loads(m[len("[KiemSo] "):]))
    return out


def phan_d():
    from app.adapters import mes_token as mt
    import contextvars
    BatLog.dong = []
    tok = "gsk_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8S9t0"
    cau = ("x" * 70) + tok + " cuối câu 777"
    payload = {"chat_text": "Kết quả 999 sp, khoá " + tok + " và 5 line" + " 4242" * 20,
               "intent": {"source": "b65-2"}, "planner_result": {"data": [{"a": 5}]}}

    def _chay():
        kiem_so.begin()
        return kiem_so.ban_ghi(payload, cau, request_id="r1", answer_kind="analysis",
                               che_bi_mat=lambda s: mt.scrub_secrets(s, [tok]))

    rec = contextvars.copy_context().run(_chay)
    logs = _kiemso_log()
    # 6c1ca3ea: the log line carries the safe form of the scrubbed FULL
    # question, the record carries the raw question cut to 80 chars, so the
    # log field cannot be rebuilt from rec['cau_hoi'] alone (here 86 chars
    # scrubbed vs 80 kept). Compare the log against the record with only
    # that field replaced by safe_log_text of the scrubbed question actually
    # passed to ban_ghi; every other field must still match exactly.
    log_mong = json.loads(json.dumps(rec, default=str))
    log_mong["cau_hoi"] = te.safe_log_text(mt.scrub_secrets(cau, [tok]))
    check("D1 mot dong [KiemSo] JSON", len(logs) == 1 and logs[0] == log_mong)
    # New case (6c1ca3ea): the log line must not carry the raw question,
    # even when it holds digits and a line name; it carries only its safe form.
    BatLog.dong = []
    cau_tho = "sản lượng line FC01 tháng 9 là 1234 sản phẩm?"
    payload_tho = {"chat_text": "Kết quả ổn.", "intent": {"source": "b65-2"},
                   "planner_result": {"data": []}}

    def _chay_tho():
        kiem_so.begin()
        return kiem_so.ban_ghi(payload_tho, cau_tho, request_id="r-tho", answer_kind="analysis")

    rec_tho = contextvars.copy_context().run(_chay_tho)
    logs_tho = _kiemso_log()
    dong_tho = "\n".join(BatLog.dong)
    check("D1b log khong chua cau tho (so/ten line)",
          rec_tho is not None and len(logs_tho) == 1
          and logs_tho[0]["cau_hoi"] == te.safe_log_text(cau_tho)
          and "FC01" not in dong_tho and "1234" not in dong_tho
          and "sản lượng line" not in dong_tho)
    check("D2 khoa log", set(rec) >= {"request_id", "answer_kind", "nguon", "cau_hoi", "so_la", "so_cau"}
          and rec["request_id"] == "r1" and rec["answer_kind"] == "analysis" and rec["nguon"] == "b65-2")
    check("D3 cau hoi <= 80 ky tu", len(rec["cau_hoi"]) <= 80)
    raw = json.dumps(rec, ensure_ascii=False) + "\n".join(BatLog.dong)
    check("D4 khong lo token (ca nua token)", tok not in raw and tok[:12] not in raw and "gsk_" not in raw)
    check("D5 so_la <= 10, so_la_tong dem du (%d)" % rec["so_la_tong"],
          len(rec["so_la"]) <= 10 and rec["so_la_tong"] >= 11)
    check("D6 so 5 tu planner_result.data khong bi gan co", "5" not in [x["gia_tri"] for x in rec["so_la"]])
    # ban_ghi vo ben trong -> None + warning, khong nem
    goc = kiem_so.kiem
    try:
        kiem_so.kiem = lambda *a, **k: 1 / 0
        BatLog.dong = []
        r = contextvars.copy_context().run(lambda: kiem_so.ban_ghi({"chat_text": "5"}, "q"))
        check("D7 kiem vo -> ban_ghi None + warning", r is None and any("[KiemSo]" in m for m in BatLog.dong))
    finally:
        kiem_so.kiem = goc
    for p in (None, [], "x", {"chat_text": None}, {"chat_text": 5, "intent": "x", "planner_result": "y"}):
        try:
            contextvars.copy_context().run(lambda: kiem_so.ban_ghi(p, None))
            ok = True
        except Exception:  # noqa: BLE001
            ok = False
        check("D8 payload rac %r khong nem" % (p,), ok)


# ============================================================================ E. qua /analyze
class FakeCache:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return copy.deepcopy(self.store.get(key))

    async def set(self, key, value, ttl=3600):
        self.store[key] = json.loads(json.dumps(value, ensure_ascii=False))

    async def delete(self, key):
        self.store.pop(key, None)


class Groq:
    plan = None

    @staticmethod
    async def chat_async(payload, timeout):
        msgs = payload.get("messages") or []
        if msgs and "CONG CU:" in str(msgs[0].get("content")):
            if Groq.plan is None:
                raise RuntimeError("Groq 429 gia")
            return {"choices": [{"message": {"content": json.dumps(Groq.plan)}}]}
        raise RuntimeError("b65-2: khong goi LLM ngoai chon cong cu")


HOM_NAY = te.today_vn().isoformat()
NC_SX = {"factory_code": "TMS", "last_entity": "production", "last_time_from": HOM_NAY, "last_time_to": HOM_NAY}
BANG = [{"lineCode": "L1", "totalPlanQty": 200, "totalActualQty": 100},
        {"lineCode": "L2", "totalPlanQty": 100, "totalActualQty": 80}]


class Ctx:
    saved = {}

    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        return None

    async def get_context(self, session_id):
        return dict(Ctx.saved)

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


class Planner:
    loi = None
    rows = None

    @staticmethod
    async def execute(request):
        if Planner.loi is not None:
            raise Planner.loi
        dec = {"entity": "production", "action": "statistic", "group_by": ["line"], "order_by": None,
               "limit": None, "metrics": None, "template_id": "x", "adapter": "oee", "viz": "table",
               "filters": {"factoryCode": "TMS", "from": HOM_NAY, "to": HOM_NAY}}
        rows = copy.deepcopy(Planner.rows if Planner.rows is not None else BANG)
        return {"data": rows, "count": len(rows), "_execution_plan": dec, "_semantic_plan": None}


class LLM:
    analysis = "Sản lượng L1 là 100, L2 là 80; tổng 180 sản phẩm."
    about = "Trong bảng, L1 làm 100 sản phẩm."
    chat = "Chào bạn."


# E554: intent parser removed; the turn is driven by the selector ticket
# (Groq.plan, built by _phieu from the suite's plan). No fake intent.
async def fake_analysis(**kw):
    return LLM.analysis


async def fake_about(*a, **kw):
    return LLM.about


def fake_route(messages, *a, **kw):
    return LLM.chat


async def fake_request(method, url, **kw):
    raise RuntimeError("b65-2: khong goi MES")


RECORDS = []


async def fake_record(**kw):
    RECORDS.append(kw)


class TV:
    kq = {"chat_text": "Nhãn ABC123 → PO 4500012345 → 2 lô vật tư.",
          "rows": [{"cap": 1, "ma": "PO 4500012345"}, {"cap": 2, "ma": "LOT-1"}, {"cap": 2, "ma": "LOT-2"}],
          "factory": "FAC01", "snapshot": "13/10"}

    @staticmethod
    async def chay(plan):
        return copy.deepcopy(TV.kq)


FC = FakeCache()
RC = redis_cache.cache
REAL = {"get": RC.get, "set": RC.set, "delete": RC.delete, "has_keys": groq_keys.has_keys,
        "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED,
        "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
        "analysis": synthesis.generate_analysis, "about": synthesis.answer_about_result,
        "request": mes_gateway.request, "planner": appmod.planner, "tv": truy_vet_service.chay}


def install():
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    ts.ENABLED = True
    appmod.context_manager = Ctx()
    history.record_exchange = fake_record
    llm_router.route_llm = fake_route
    synthesis.generate_analysis = fake_analysis
    synthesis.answer_about_result = fake_about
    mes_gateway.request = fake_request
    appmod.planner = Planner
    truy_vet_service.chay = TV.chay
    RC.get, RC.set, RC.delete = FC.get, FC.set, FC.delete


def restore():
    RC.get, RC.set, RC.delete = REAL["get"], REAL["set"], REAL["delete"]
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    ts.ENABLED = REAL["ENABLED"]
    appmod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    llm_router.route_llm = REAL["route"]
    synthesis.generate_analysis = REAL["analysis"]
    synthesis.answer_about_result = REAL["about"]
    mes_gateway.request = REAL["request"]
    appmod.planner = REAL["planner"]
    truy_vet_service.chay = REAL["tv"]
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def _loai_chat(text):
    """Ticket loai_cau for a chat verdict, from the question itself."""
    if "xin chào" in text or "cảm ơn" in text:
        return "chao_hoi"
    if "của tôi là" in text:
        return "khai_bao"
    if "có thể cung cấp thông tin gì" in text or "ẩn cột" in text or "vẽ biểu đồ" in text:
        return "huong_dan"
    if "dữ liệu cập nhật đến ngày nào" in text:
        return "khai_niem"
    return "ngoai_pham_vi"


def _phieu(text, plan):
    """Legacy selector plan -> ticket JSON (GS E158); the suite's Groq fake
    answers the one selector call with this, so the prod ticket path
    (is_ticket -> to_legacy_obj -> kiem_khung -> _validate) runs for real.
    Only the input construction changes; no assertion moves. Question words
    fill what the legacy plan left out: the stated period for data tickets
    (a khong_co frame trips the period ask-back the khung-less legacy plan
    never hit), top chi_so/sap_xep for 'cao nhất' / 'thấp nhất', the trace
    code/direction for truy_vet, the chat kind.
    """
    if plan is None:
        return None
    kind = plan.get("kind") if isinstance(plan, dict) else None
    if kind == "data":
        if plan.get("tool") == "truy_vet" and (plan.get("args") or {}).get("ma"):
            t = _tp.to_ticket({"kind": "data", "tool": "truy_vet", "args": {}})
            t["doi_tuong"] = [{"loai": "nhan", "nguyen_van": str(plan["args"]["ma"])}]
            t["pham_vi"] = [{"khoa": "huong_truy_vet",
                            "gia_tri": str(plan["args"].get("chieu") or ""), "nguyen_van": ""}]
            return t
        t = _tp.to_ticket(plan)
        if "hôm nay" in text:
            t["thoi_gian"].update(fs.calendar("hôm nay", "ngay", "nay"))
        elif "tuần này" in text:
            t["thoi_gian"].update(fs.calendar("tuần này", "tuan", "nay"))
        return t
    if kind == "about_result":
        t = _tp.to_ticket(plan)
        if "cao nhất" in text:
            t["chi_so"] = ["actual_production_qty"]
            t["sap_xep"] = {"chieu": "giam", "so_luong_nguyen_van": "cao nhất"}
        elif "thấp nhất" in text:
            t["chi_so"] = ["actual_production_qty"]
            t["sap_xep"] = {"chieu": "tang", "so_luong_nguyen_van": "thấp nhất"}
        return t
    if kind == "chat":
        khung = {"chu_the": "khong_ro"}
        ht = plan.get("khung") if isinstance(plan.get("khung"), dict) else {}
        if isinstance(ht.get("hien_thi"), dict):
            khung["hien_thi"] = ht["hien_thi"]
        t = _tp.to_ticket({"kind": "chat", "khung": khung})
        t["loai_cau"] = _loai_chat(text)
        if "XYZ9" in text:
            # E300 (brief item 4, GS E574): the unknown-factory span rides on
            # the ticket (nha_may_nguyen_van, an exact substring of the
            # question) so the checked frame carries it and the app abstains
            # instead of answering from the saved table (E99).
            t["nha_may_nguyen_van"] = "nhà máy XYZ9"
        return t
    return plan


def _ask_mot(client, text, plan, sid, saved, bang, cat=False):
    Groq.plan = _phieu(text, plan)
    for k in [k for k in FC.store if k.startswith("toolsel:") or k.startswith("session:") or k.startswith("nc:")]:
        FC.store.pop(k, None)
    if bang is not None:
        FC.store["session:%s:last_result" % sid] = copy.deepcopy(bang)
        FC.store["session:%s:last_result_cat" % sid] = cat
    Ctx.saved = dict(saved or {})
    RECORDS.clear()
    BatLog.dong = []
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", "locale": "vi", "session_id": sid,
                                                                    "factoryCode": "TMS"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        b = r.json()
    except Exception:  # noqa: BLE001
        b = {}
    return r.status_code, b, r.text, _kiemso_log(), list(RECORDS)


def _tat_tang7():
    """Tat tang 7: ghi_nguon / ban_ghi thanh no-op -> ban 'truoc B65-2' de so chat_text tung byte."""
    goc = (kiem_so.ghi_nguon, kiem_so.ban_ghi)
    kiem_so.ghi_nguon = lambda *a, **k: None
    kiem_so.ban_ghi = lambda *a, **k: None
    return goc


def _so_sanh(client, ten, text, plan, saved=None, bang=None, cat=False, mong_nguon=None, so_la=None):
    """Chay 2 lan (bat / tat tang 7), so tung byte chat_text + blocks + ma HTTP. Tra (body, ban ghi kiem so)."""
    code, b, raw, logs, recs = _ask_mot(client, text, plan, "s_" + ten, saved, bang, cat)
    goc = _tat_tang7()
    try:
        code0, b0, raw0, logs0, _r0 = _ask_mot(client, text, plan, "s_" + ten, saved, bang, cat)
    finally:
        kiem_so.ghi_nguon, kiem_so.ban_ghi = goc
    nguon = ((b or {}).get("intent") or {}).get("source")
    SEEN.append((ten, nguon, code))
    check("E %s: ma HTTP %s == %s (tat tang 7)" % (ten, code, code0), code == code0)
    check("E %s: chat_text giong tung byte" % ten,
          (b or {}).get("chat_text") == (b0 or {}).get("chat_text") and "chat_text" in (b or {}))
    check("E %s: blocks giong het" % ten,
          json.dumps((b or {}).get("blocks"), sort_keys=True) == json.dumps((b0 or {}).get("blocks"), sort_keys=True))
    check("E %s: body khong co kiem_so" % ten, '"kiem_so"' not in raw and set(b) == set(b0))
    check("E %s: tat tang 7 -> khong co dong [KiemSo]" % ten, not logs0)
    if code != 200:
        return b, None
    check("E %s: co dung 1 dong [KiemSo] (%d)" % (ten, len(logs)), len(logs) == 1)
    rec = logs[0] if logs else {}
    # 6c1ca3ea: the log line carries the safe form of the full question the
    # app received, the record carries the raw question cut to 80 chars, so
    # the log field cannot be rebuilt from rec['cau_hoi'] alone (cuc_dai is
    # 3000 chars, rong loses its hidden char in _lam_sach). Build the
    # expected log from the record with only that field replaced by
    # safe_log_text of the input actually sent to /analyze; every other
    # field must still match exactly.
    mong_log = json.loads(json.dumps(recs[0].get("kiem_so"), default=str)) if recs else {}
    if mong_log:
        mong_log["cau_hoi"] = te.safe_log_text(appmod._sua_surrogate(text))
    check("E %s: record_exchange nhan kiem_so == dong log" % ten,
          len(recs) == 1 and rec == mong_log)
    check("E %s: log nguon == intent.source (%r)" % (ten, nguon), rec.get("nguon") == (str(nguon) if nguon else None))
    if mong_nguon is not None:
        check("E %s: intent.source %r == %r" % (ten, nguon, mong_nguon), nguon == mong_nguon)
    if so_la is not None:
        gt = [x["gia_tri"] for x in rec.get("so_la") or []]
        check("E %s: so_la %r == %r (chat_text: %r)" % (ten, gt, so_la, (b or {}).get("chat_text")), gt == so_la)
    return b, rec


SEEN = []


def phan_e():
    client = TestClient(appmod.app, raise_server_exceptions=False)
    data = {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}
    ab = {"kind": "about_result"}
    # 1. planner + synthesis: so dung / so bia
    Planner.loi, Planner.rows = None, None
    LLM.analysis = "Sản lượng L1 là 100, L2 là 80; tổng 180 sản phẩm, đạt 60% kế hoạch, L1 đạt 50%."
    _so_sanh(client, "synthesis_dung", "sản lượng hôm nay theo line", data, so_la=[])
    LLM.analysis = "Sản lượng L1 là 100, L2 là 80; trung bình đạt 65% kế hoạch, chênh 21 sp."
    _so_sanh(client, "synthesis_bia", "sản lượng hôm nay theo line", data, so_la=["65%", "21"])
    # 2. synthesis chet -> tom tat du phong (ma tinh)
    LLM.analysis = None
    _so_sanh(client, "tom_tat_du_phong", "sản lượng hôm nay theo line", data, so_la=[])
    # 3. chi_ra_top tren planner
    LLM.analysis = "x"
    _so_sanh(client, "chi_ra_top_planner", "line nào sản lượng cao nhất hôm nay", data, so_la=[])
    # 4. bang rong
    Planner.rows = []
    _so_sanh(client, "bang_rong", "sản lượng hôm nay theo line", data, so_la=[])
    Planner.rows = None
    # 5. bang cu: about_result (LLM) dung / bia
    LLM.about = "Trong bảng, L1 làm 100 sản phẩm, L2 làm 80, L2 đạt 80%."
    _so_sanh(client, "bang_cu_llm_dung", "trong bảng vừa rồi L1 làm bao nhiêu", ab, saved=NC_SX, bang=BANG,
             mong_nguon="rewriter", so_la=[])
    LLM.about = "Trong bảng, L1 làm 130 sản phẩm."
    _so_sanh(client, "bang_cu_llm_bia", "trong bảng vừa rồi L1 làm bao nhiêu", ab, saved=NC_SX, bang=BANG,
             mong_nguon="rewriter", so_la=["130"])
    # 6. bang cu: chi_ra_top tat dinh
    _so_sanh(client, "bang_cu_chi_ra_top", "line nào sản lượng cao nhất", ab, saved=NC_SX, bang=BANG,
             mong_nguon="rewriter", so_la=[])
    # 7. bang cu: LLM chet -> offline (bang cat -> chi_ra_top nhuong, _answer_from_rows_offline tra loi)
    LLM.about = None
    b, _r = _so_sanh(client, "bang_cu_offline", "line nào sản lượng thấp nhất", ab, saved=NC_SX, bang=BANG,
                     cat=True, mong_nguon="rewriter", so_la=[])
    check("E bang_cu_offline: thuc su di offline (%r)" % (b or {}).get("chat_text"),
          "thấp nhất" in str((b or {}).get("chat_text")))
    LLM.about = "Trong bảng, L1 làm 100 sản phẩm."
    # 8. chat: khong so / so bia
    LLM.chat = "Chào bạn, mình là Sun."
    _so_sanh(client, "chat", "xin chào", {"kind": "chat"}, so_la=[])
    # Chat: luoi B58 (data_freshness._has_unsourced_fact) da thay cau co so khong nguon bang cau co dinh TRUOC tang 7
    # -> so bia khong toi duoc chat_text; tang 7 ghi log 0 so la (khong bao nham cau co dinh)
    LLM.chat = "Sun đang chạy 45 container."
    b, rec = _so_sanh(client, "chat_bia", "xin chào", {"kind": "chat"}, so_la=[])
    check("E chat_bia: luoi B58 da bo so 45", "45" not in (b or {}).get("chat_text", "45"))
    LLM.chat = "Chào bạn."
    # chon None (Groq 429) + cam on trong phien co ngu canh -> chat nguon gate
    # 1B: no "gate" source any more (needs_rewriter gate removed); the selector's chat verdict is final, answer = chat LLM
    _so_sanh(client, "chat_gate", "cảm ơn nhé", fs.chat(), saved=NC_SX, bang=BANG, so_la=[])
    # 9. ve duong cu (hoi sau / tra kho) -> bang cu + ghi chu
    for ten, loi, nguon in (("hoi_sau_ve_duong_cu", hoi_sau_service.HoiSauVeDuongCu(
            "Kho bản sao tới 13/10 chưa đọc được (3 lần thử).", "Warehouse unread (3 tries).", "x"),
            "hoi_sau_ve_duong_cu"),
            ("tra_kho_ve_duong_cu", tra_kho_service.TraKhoVeDuongCu(
                "Kỳ chưa đóng sổ: 7 ngày còn mở.", "Period open: 7 days.", "ky_mo"), "tra_kho_ve_duong_cu")):
        Planner.loi = loi
        _so_sanh(client, ten, "vì sao lỗi line L1 tăng hôm nay", data, saved=NC_SX, bang=BANG, mong_nguon=nguon,
                 so_la=[])
    # 10. tra loi co dinh hoi sau / tra kho (so do ma dung)
    for ten, loi, nguon in (("hoi_sau_co_dinh", hoi_sau_service.HoiSauTraLoi(
            "Kho bản sao chỉ tới 13/10; kỳ hỏi vượt 4 ngày.", "Copy until 13/10; 4 days over.", "x"), "hoi_sau"),
            ("tra_kho_co_dinh", tra_kho_service.TraKhoTraLoi(
                "Kho có 0 dòng; giới hạn 500 dòng, đã thử 3 bảng.", "0 rows; cap 500, 3 tables.", "x"), "tra_kho")):
        Planner.loi = loi
        _so_sanh(client, ten, "lượt quét tuần này", data, saved=NC_SX, mong_nguon=nguon, so_la=[])
    Planner.loi = None
    # 11. truy vet (rows + chat_text tu kho) va truy vet thieu ma (hoi lai)
    _so_sanh(client, "truy_vet", "truy vết nhãn ABC123", {"kind": "data", "tool": "truy_vet",
                                                           "args": {"ma": "ABC123", "chieu": "xuoi"}},
             mong_nguon="truy_vet", so_la=[])
    _so_sanh(client, "truy_vet_thieu_ma", "truy vết giúp mình", {"kind": "data", "tool": "truy_vet", "args": {}},
             mong_nguon="truy_vet_ma")
    goc_tv = TV.chay

    async def _tv_ve(plan):
        raise truy_vet_service.TruyVetVeDuongCu("Kho chưa đọc được (2 lần).", "Warehouse unread (2).", "x")

    truy_vet_service.chay = _tv_ve
    try:
        _so_sanh(client, "truy_vet_ve_duong_cu", "truy vết nhãn ABC123",
                 {"kind": "data", "tool": "truy_vet", "args": {"ma": "ABC123", "chieu": "xuoi"}}, saved=NC_SX,
                 bang=BANG, mong_nguon="truy_vet_ve_duong_cu", so_la=[])
    finally:
        truy_vet_service.chay = goc_tv
    # cau du lieu khong moc thoi gian -> hoi lai ky; lenh an cot -> ui (router)
    _so_sanh(client, "hoi_ky", "sản lượng theo line", data, mong_nguon="period")
    _so_sanh(client, "ui_an_cot", "ẩn cột totalPlanQty", {"kind": "chat"}, saved=NC_SX, bang=BANG)
    # 12. hoi sau thieu line -> hoi lai
    _so_sanh(client, "hoi_sau_line", "vì sao lỗi tăng hôm nay", {"kind": "data", "tool": "hoi_sau", "args": {}},
             mong_nguon="hoi_sau_line")
    # 13. cac duong co dinh khac (khong ep so_la — eval do ty le bao nham)
    # 1B.5: no fixed "capability" text; the chat verdict is answered by the chat LLM (no digits to flag)
    _so_sanh(client, "capability", "bạn có thể cung cấp thông tin gì", fs.chat(), so_la=[])
    for ten, cau in (("chart", "vẽ biểu đồ cột"),
                     ("do_moi", "dữ liệu cập nhật đến ngày nào"), ("abstain", "doanh thu nhà máy XYZ9 năm ngoái"),
                     ("rong", "​"), ("cuc_dai", "sản lượng " * 300), ("surrogate", "line FC\ud800 hôm nay")):
        # chart: the selector sends khung.hien_thi.bieu_do (1B.5), the chart is built from the table on screen
        _so_sanh(client, ten, cau, fs.chat(hien_thi={"bieu_do": "bar"}) if ten == "chart" else {"kind": "chat"})
    # 14. kiem_so vo ben trong -> van 200, chat_text khong doi, warning
    # vo_trang_thai: contextvar hong -> ghi_nguon (goi truc tiep o 4 duong trong _analyze_impl) phai tu nuot loi
    class _StateVo:
        def get(self, *a):
            raise ZeroDivisionError("vo gia")

        def set(self, *a):
            return None

    for ten, vo in (("vo_tap", "_tap_va_tong"), ("vo_kiem", "kiem"), ("vo_ban_ghi", "ban_ghi"),
                    ("vo_trang_thai", "_state")):
        goc = getattr(kiem_so, vo)

        def _no(*a, **k):
            raise ZeroDivisionError("vo gia")

        LLM.about = "Trong bảng, L1 làm 100 sản phẩm."
        code0, b0, _r, _l, _rc = _ask_mot(client, "trong bảng vừa rồi L1 làm bao nhiêu", ab, "v_" + ten, NC_SX, BANG)
        setattr(kiem_so, vo, _StateVo() if vo == "_state" else _no)
        try:
            code, b, _r, _l, recs = _ask_mot(client, "trong bảng vừa rồi L1 làm bao nhiêu", ab, "v_" + ten, NC_SX,
                                             BANG)
        finally:
            setattr(kiem_so, vo, goc)
        check("E14 %s -> 200, chat_text khong doi (%s)" % (ten, code),
              code == 200 == code0 and b.get("chat_text") == b0.get("chat_text"))
        check("E14 %s -> co warning [KiemSo] / record van chay" % ten,
              any("KiemSo" in m for m in BatLog.dong) and len(recs) == 1)
    # Dot bien: tang 7 sua chat_text / lo kiem_so ra body -> phep so "giong tung byte" phai bat
    global fails, total
    goc_bg = kiem_so.ban_ghi
    for ten_db, sua in (("sua_chat_text", lambda p: p.__setitem__("chat_text", p.get("chat_text", "") + " ")),
                        ("lo_kiem_so", lambda p: p.__setitem__("kiem_so", {"so_la": []}))):
        def _bg(payload, *a, _s=sua, **k):
            _s(payload)
            return goc_bg(payload, *a, **k)

        f0, t0 = fails, total
        kiem_so.ban_ghi = _bg
        IM[0] = True
        try:
            _so_sanh(client, "dot_bien_" + ten_db, "trong bảng vừa rồi L1 làm bao nhiêu", ab, saved=NC_SX, bang=BANG)
        finally:
            IM[0] = False
            kiem_so.ban_ghi = goc_bg
            SEEN.pop()
        bat = fails - f0
        fails, total = f0, t0
        check("E dot bien %s -> phep so bat duoc (%d)" % (ten_db, bat), bat >= 1)
    # tong ket nguon da phu
    nguon_phu = sorted({str(n) for _t, n, _c in SEEN})
    print("E DO: %d duong qua /analyze, intent.source da phu: %s" % (len(SEEN), nguon_phu))
    # "b65-2" removed (E558): only the deleted fake intent_parser ever
    # produced that source, so no live route can cover it anymore.
    can = {"rewriter", "hoi_sau_ve_duong_cu", "tra_kho_ve_duong_cu", "hoi_sau", "tra_kho", "truy_vet",
           "truy_vet_ma", "hoi_sau_line", "chart", "data", "abstain", "truy_vet_ve_duong_cu", "period",
           "router"}  # retired 1B: "gate" / "capability" sources (rule routes) are gone
    check("E99 phu du intent.source chinh (thieu %s)" % (can - set(nguon_phu)), can <= set(nguon_phu))
    check("E98 co it nhat 1 nguon chat (router)", any(n in ("router",) for n in nguon_phu))
    check("E97 khong duong nao 500", all(c != 500 for _t, _n, c in SEEN))


# ============================================================================ F. response_json + /history
class FakeMsg:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class FakeRes:
    def __init__(self, items):
        self.items = items

    def scalars(self):
        return self

    def all(self):
        return list(self.items)

    def first(self):
        return self.items[0] if self.items else None


def phan_f():
    from contextlib import asynccontextmanager
    from datetime import datetime
    from app.models import database

    them = []

    class DB:
        def __init__(self, ket_qua):
            self.kq = list(ket_qua)

        async def execute(self, *a, **k):
            return FakeRes(self.kq.pop(0) if self.kq else [])

        def add(self, obj):
            them.append(obj)

        async def flush(self):
            return None

    hang = []

    @asynccontextmanager
    async def fake_session():
        yield DB(hang.pop(0) if hang else [])

    goc_s = database.get_db_session
    goc_own, goc_votes = history.owned_conversation, history._votes_for
    database.get_db_session = fake_session
    try:
        ks = {"so_cau": 1, "so_la": [{"gia_tri": "9", "doan": "x 9"}], "loai_tru": []}
        hang.append([[], []])
        asyncio.new_event_loop().run_until_complete(REAL["record"](
            session_id="sF", user_id="u", factory_code="TMS", locale="vi", question="q",
            payload={"chat_text": "t", "blocks": [{"type": "text"}]}, started_at=datetime.utcnow(),
            request_id="rF", kiem_so=ks))
        tl = [o for o in them if getattr(o, "role", None) == "assistant"]
        check("F1 record_exchange luu kiem_so trong response_json",
              len(tl) == 1 and tl[0].response_json.get("kiem_so") == ks and tl[0].response_json.get("blocks"))
        them.clear()
        hang.append([[], []])
        asyncio.new_event_loop().run_until_complete(REAL["record"](
            session_id="sF2", user_id="u", factory_code="TMS", locale="vi", question="q",
            payload={"chat_text": "t"}, started_at=datetime.utcnow(), request_id="rF2"))
        tl = [o for o in them if getattr(o, "role", None) == "assistant"]
        check("F2 khong kiem_so -> response_json khong co khoa", len(tl) == 1 and "kiem_so" not in tl[0].response_json)

        async def own(db, sid, uid):
            # locale: cot that cua Conversation (B106: /history dua blocks luu qua bat bien text theo locale cuoc)
            return FakeMsg(id=1, session_id=sid, factory_code="TMS", locale="vi", created_at=None, updated_at=None)

        async def votes(db, uid, rids):
            return {}

        history.owned_conversation, history._votes_for = own, votes
        msgs = [FakeMsg(id=1, role="user", content="q", created_at=None, request_id="r1", response_json=None),
                FakeMsg(id=2, role="assistant", content="t", created_at=None, request_id="r1",
                        response_json={"blocks": [{"type": "text"}], "usage": None, "kiem_so": ks})]
        hang.append([msgs])
        client = TestClient(appmod.app, raise_server_exceptions=False)
        r = client.get("/history/conversations/sF", params={"user_id": "u"},
                       headers={"Authorization": "Bearer " + API_KEY})
        check("F3 /history 200 (%s)" % r.status_code, r.status_code == 200)
        check("F4 /history khong tra kiem_so", "kiem_so" not in r.text and '"blocks"' in r.text)
        check("F5 response_json goc khong bi sua", "kiem_so" in msgs[1].response_json)
    finally:
        database.get_db_session = goc_s
        history.owned_conversation, history._votes_for = goc_own, goc_votes


# ============================================================================ G. grep gac
def phan_g():
    goc = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app"))
    app_src = open(os.path.join(goc, "app.py"), encoding="utf-8").read()
    goi = [ln for ln in app_src.splitlines() if "_analyze_impl(" in ln and not ln.lstrip().startswith("#")]
    check("G1 _analyze_impl( chi: def + 1 lan goi trong analyze() (%d)" % len(goi),
          len(goi) == 2 and any(ln.startswith("async def _analyze_impl(") for ln in goi)
          and any("raw = await _analyze_impl(" in ln for ln in goi))
    m = re.search(r"^async def analyze\(.*?(?=^@app\.)", app_src, re.S | re.M)
    than = m.group(0) if m else ""
    check("G2 analyze() goi kiem_so.begin + ban_ghi + record_exchange(kiem_so=)",
          "kiem_so.begin()" in than and "kiem_so.ban_ghi(" in than and "kiem_so=_kiem" in than)
    ks_src = open(os.path.join(goc, "ai", "kiem_so.py"), encoding="utf-8").read()
    imps = set(re.findall(r"^\s*(?:from|import)\s+([\w.]+)", ks_src, re.M))
    la = {i for i in imps if i.split(".")[0] not in sys.stdlib_module_names
          and i not in ("app.planner", "app.services.data_freshness", "app.adapters", "__future__",
                        "app.planner.time_expressions", "app",
                        "app.ai.lich_ca")}  # BAI56 v5: from app import columns (kiem_ky_thuat); GS E973: ngay_sx_cua (E969)
    check("G3 kiem_so.py chi stdlib + module Sun (%s)" % la, not la)
    # B64-0: moc ky lay tu trung tam thoi gian, khong regex thoi gian rieng (luat cua test_thoi_gian_chung)
    import importlib.util
    _sp = importlib.util.spec_from_file_location("_tgc", os.path.join(os.path.dirname(__file__), "test_thoi_gian_chung.py"))
    _tgc_src = open(_sp.origin, encoding="utf-8").read()
    _ns = {"re": re}
    exec(_tgc_src[_tgc_src.index("_LOP = re.compile"):_tgc_src.index("def dem_regex_thoi_gian")], _ns)
    n_tg = sum(1 for ln in ks_src.splitlines()
               if _ns["_DONG_RE"].search(ln) and _ns["_TU_TG"].search(_ns["_ESC"].sub(" ", _ns["_LOP"].sub(r"\1", ln))))
    check("G3b kiem_so.py 0 dong regex thoi gian (%d) + goi hieu_thoi_gian" % n_tg,
          n_tg == 0 and "hieu_thoi_gian(" in ks_src)
    # Moc ky qua trung tam: so trong cum thoi gian khong bi gan co, so bia ngay canh van bi bat; nam tran -> so_nam
    r = kiem_so.kiem("Tháng 7 và 8, quý 3 năm 2025, T9, 9월: L1 làm 500, L2 làm 777.", "", {"rows": [[{"q": 500}]]})
    check("G3c moc ky qua hieu_thoi_gian (%s)" % r, [x["gia_tri"] for x in r["so_la"]] == ["777"]
          and sum(1 for x in r["loai_tru"] if x["ly_do"] == "moc_ky") >= 4)
    r = kiem_so.kiem("Năm 2025 đạt 500; 2025 cũng thế; 2025% lạ.", "", {"rows": [[{"q": 500}]]})
    check("G3d '2025' tran -> so_nam, '2025%%' van kiem (%s)" % r, [x["gia_tri"] for x in r["so_la"]] == ["2025%"]
          and any(x["ly_do"] == "so_nam" for x in r["loai_tru"]))
    check("G4 ghi_nguon(rows=last_rows) trong _tra_loi_bang_cu",
          re.search(r"async def _tra_loi_bang_cu\(.*?kiem_so\.ghi_nguon\(rows=last_rows", app_src, re.S) is not None)
    check("G5 ghi_nguon(nhan_dinh=[_nd ...", "kiem_so.ghi_nguon(nhan_dinh=[_nd, insights])" in app_src)
    check("G6 kiem_so khong lam doi payload: khong gan payload['kiem_so']", "payload[\"kiem_so\"]" not in app_src)


# ============================================================================ H. luot 2: ca_nhan / ten_goi / chu de kho
def phan_h():
    """Cau co dinh do ma dung: khong so -> khong can nguon; co so (so ma, so lua chon) -> phai co nguon (so_la rong)."""
    client = TestClient(appmod.app, raise_server_exceptions=False)
    data = {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}
    SEEN.clear()
    # ca_nhan: khai bao ho so (DB tat -> cau co dinh), hoi lai ho so khi cau co cum ca nhan ma chua khai
    from app import ca_nhan as _cn
    goc_doc = _cn.doc

    async def _doc_rong(uid):
        return True, None

    _cn.doc = _doc_rong
    try:
        b, rec = _so_sanh(client, "ca_nhan_khai", "chuyền của tôi là line FC01", {"kind": "chat"},
                          mong_nguon="ca_nhan", so_la=[])
        check("H ca_nhan_khai: co cau tra loi (%r)" % (b or {}).get("chat_text"), bool((b or {}).get("chat_text")))
        _so_sanh(client, "ca_nhan_hoi_lai", "sản lượng line của tôi hôm nay", data, mong_nguon="ca_nhan", so_la=[])
    finally:
        _cn.doc = goc_doc
    # ten_goi mo ho: cau hoi lai liet ke ma (co so) + dem so lua chon -> so do ma dem, khong duoc gan co
    from app.planner import ten_goi_map as _tgm
    goc_tg = _tgm.tim_ten_goi
    opts = [{"ma": "T695201-PB1-A", "ten_goi": "main box", "ten_danh_muc": "Main box 5 inch", "loai": "model"},
            {"ma": "T695202-PB2-B", "ten_goi": "main box", "ten_danh_muc": "Main box 7 inch", "loai": "model"},
            {"ma": "T695203-PB3-C", "ten_goi": "main box", "ten_danh_muc": None, "loai": "model"}]
    _tgm.tim_ten_goi = lambda *a, **k: {"filters": {}, "mo_ho": copy.deepcopy(opts)}
    try:
        b, rec = _so_sanh(client, "ten_goi", "sản lượng main box hôm nay", data, mong_nguon="ten_goi", so_la=[])
        check("H ten_goi: cau hoi lai co so lua chon + ma (%r)" % (b or {}).get("chat_text"),
              "3" in str((b or {}).get("chat_text")) and "T695201" in str((b or {}).get("chat_text")))
        check("H ten_goi: kiem tren so (so_cau %r > 0)" % (rec or {}).get("so_cau"), (rec or {}).get("so_cau", 0) > 0)
    finally:
        _tgm.tim_ten_goi = goc_tg
    # retired 1B: chu_de_chi_kho fixed text (E3 warehouse-only re-route of a chat verdict is gone, _chi_kho is always False)
    nguon_phu = {str(n) for _t, n, _c in SEEN}
    check("H phu ca_nhan / ten_goi (%s)" % sorted(nguon_phu),
          {"ca_nhan", "ten_goi"} <= nguon_phu)
    # Cau co dinh co so ma KHONG ghi nguon -> phai bi gan co (de ghi_nguon o tren khong thua)
    kiem_so.begin()
    r = kiem_so.kiem("“main box” ứng với 3 mã khác nhau", "sản lượng main box", kiem_so.nguon_hien_tai())
    check("H doi chung: cau co so khong nguon bi gan co (%s)" % r["so_la"], [x["gia_tri"] for x in r["so_la"]] == ["3"])


# ============================================================================ I. B65-2a tach so (nhom nghin / gach noi)
NGUON_I = {"rows": [[{"a": 10160, "b": 1234567, "c": 5, "d": 10, "e": 653758.1}]]}


def _i_nhom():
    """Nhom nghin bang moi loai khoang trang + ngay / ma / dau tru Unicode: khong gan co. Tra danh sach loi."""
    loi = []
    for t in ("Line A: 10 160 sp", "Line A: 10\u00a0160 sp", "Line A: 10\u202f160 sp", "Line A: 10\u2009160 sp",
              "Line A: 10\u2007160 sp", "Tổng 1 234 567.", "Tổng 1\u202f234\u202f567 sản phẩm", "Giảm \u22125 sp",
              "**10\u202f160**, giảm \u22125",
              "Line A: 10\u3000160 sp", "Tồn 653\u202f758,1 kg", "Tồn 653 758.1 kg"):
        r = kiem_so.kiem(t, "", NGUON_I)
        if r["so_la"] or r["so_cau"] == 0:
            loi.append((t, r["so_la"]))
    # Moi bien the gach noi (ca bien B64-5c): ngay / ma deu bi che, khong con so le
    for g in ("-", "\u2010", "\u2011", "\u2012", "\u2013", "\u2014", "\u2015", "\u2212"):
        for t, ly_do in (("Ngày 2026%s07%s01" % (g, g), "ngay"), ("Máy TMS%s036%s0001" % (g, g), "ma")):
            r = kiem_so.kiem(t, "", {})
            if r["so_la"] or ly_do not in {x["ly_do"] for x in r["loai_tru"]}:
                loi.append((t, r["so_la"], r["loai_tru"]))
    for t, ly_do in (("Kỳ 2026\u201107\u201101 ~ 2026\u201108\u201131", "ngay"), ("Ngày 2026\u201007\u201001", "ngay"),
                     ("Máy TMS\u2011036\u20110001 dừng", "ma"), ("Máy TMS\u2012036\u20120001", "ma")):
        r = kiem_so.kiem(t, "", {})
        if r["so_la"] or ly_do not in {x["ly_do"] for x in r["loai_tru"]}:
            loi.append((t, r["so_la"], r["loai_tru"]))
    return loi


def phan_i():
    l = _i_nhom()
    check("I1 nhom nghin / ngay / ma / dau tru Unicode khong bi gan co: %s" % l, not l)
    # Khong gop: nhom sau khong du 3 chu so / nhom dau 4 chu so
    toks = [t[1] for t in kiem_so._token_so("line 2 10 cái, năm 2026 100 cái, 12 1234 x, 1 23 456")[0]]
    # "nam 2026" che la moc ky; "1 23 456": "1 23" khong gop (23 khong du 3 chu so), "23 456" la nhom hop le -> gop
    check("I2 khong gop '2 10' / '2026 100' / '12 1234' / '1 23' (%s)" % toks,
          toks == ["10", "100", "12", "1234", "1", "23 456"])
    r = kiem_so.kiem("line 2 10 cái", "", NGUON_I)
    check("I3 'line 2 10 cai': 10 doc rieng, khop (%s)" % r, not r["so_la"] and r["so_cau"] == 1)
    # Hanh vi chon: "3 160" doc gop 3160; khong khop nhung 3 va 160 deu co nguon -> khong chac -> khong gan co
    r = kiem_so.kiem("3 160 cái", "", {"rows": [[{"x": 3, "y": 160}]]})
    check("I4 '3 160' nguon co 3 va 160 rieng -> khong co (%s)" % r, not r["so_la"])
    r = kiem_so.kiem("3 160 cái", "", {"rows": [[{"x": 3160, "y": 7}]]})
    check("I5 '3 160' nguon co 3160 -> khop (%s)" % r, not r["so_la"])
    r = kiem_so.kiem("3 160 cái", "", {"rows": [[{"x": 3, "y": 7}]]})
    check("I6 '3 160' chi co 3 -> so la '3 160' (%s)" % r["so_la"], [x["gia_tri"] for x in r["so_la"]] == ["3 160"])
    # So bia van bi gan co
    for t, so in (("Line A: 10\u202f161 sp", "10 161"), ("Tổng 99 999 sp", "99 999"), ("Giảm \u22127 sp", "-7"),
                  ("Tổng 1\u202f234\u202f568", "1 234 568"), ("Đạt 10 160,5%", "10 160,5%")):
        r = kiem_so.kiem(t, "", NGUON_I)
        check("I7 so bia '%s' bi gan co (%s)" % (t, r["so_la"]), [x["gia_tri"] for x in r["so_la"]] == [so])
    # Nguon co nhom nghin trong chuoi ("10 160" o bang / ghi chu) -> cau tra loi 10160 / 10,160 khop
    r = kiem_so.kiem("Tổng 10,160 và 10160.", "", {"van_ban": ["Tổng 10\u202f160 sp"]})
    check("I8 nguon '10 160' -> 10,160 / 10160 khop (%s)" % r, not r["so_la"] and r["so_cau"] == 2)
    # Dot bien: bo tung phan chuan hoa -> I1 phai hong
    goc = (kiem_so._SO, kiem_so._AN_CACH, kiem_so._TRU_UNICODE)
    IM[0] = True
    try:
        kiem_so._SO = re.compile(r"(?<![\w])[-+]?\d[\d.,]*%?")
        check("I9 dot bien _SO cu (khong gop nhom) -> I1 phai hong", len(_i_nhom()) >= 5)
        kiem_so._SO = goc[0]
        kiem_so._AN_CACH = {ord(" "): " "}
        check("I10 dot bien bo chuan hoa khoang trang Unicode -> I1 phai hong", len(_i_nhom()) >= 4)
        kiem_so._AN_CACH = goc[1]
        kiem_so._TRU_UNICODE = {}
        check("I11 dot bien bo chuan hoa gach noi -> I1 phai hong", len(_i_nhom()) >= 4)
    finally:
        kiem_so._SO, kiem_so._AN_CACH, kiem_so._TRU_UNICODE = goc
        IM[0] = False
    check("I12 sau dot bien tra lai: I1 dat", not _i_nhom())
    # ReDoS: chuoi dai toan nhom / gach noi / khoang trang Unicode
    import time as _t
    # Do tung xau: ban truoc B65-2a cung ~0,5-1 s / xau 20 KB (hieu_thoi_gian + che) -> nguong theo xau; regex
    # nhom nghin lui tu trai sang mot lan -> tuyen tinh, xau dai gap doi khong duoc cham gap 4
    for xau in ("1 234" * 4000, "1 " * 10000, "1 2345 " * 3000, "\u202f1" * 10000, "1\u2011" * 10000,
                "12 345" + " 678" * 5000 + "9", "1" + " 000" * 5000 + ",", "- 1 000 " * 3000):
        t0 = _t.process_time()
        kiem_so.kiem(xau, xau, {"van_ban": [xau]})
        dt = _t.process_time() - t0
        check("I13 ReDoS %r x %d < 2,5 s (%.2f)" % (xau[:8], len(xau), dt), dt < 2.5)
    t0 = _t.process_time()
    kiem_so._token_so("1" + " 000" * 2400)
    t1 = _t.process_time()
    kiem_so._token_so("1" + " 000" * 4800)
    t2 = _t.process_time()
    check("I14 tach so tuyen tinh (%.3f -> %.3f s)" % (t1 - t0, t2 - t1), (t2 - t1) < 4 * (t1 - t0) + 0.05)


def phan_j():
    """tests/eval/kiem_so_chay_lai.py tren eval / log gia (khong mang): file hong bo qua, ghep log bu nguon."""
    import shutil
    import tempfile
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "eval"))
    import kiem_so_chay_lai as KL
    d = tempfile.mkdtemp(prefix="b65_2a_")
    try:
        ev = {"results": [
            {"id": "X1", "question": "san luong", "session_id": "s1",
             "raw": {"chat_text": "Line A: 10 160 sp, ghi chu 450 phut.", "planner_result": {"data": [{"q": 10160}]},
                     "blocks": [{"type": "text", "content": "450"}]}},
            {"id": "X2", "question": "tai sao?", "session_id": "s1",
             "raw": {"chat_text": "Vi line A lam 10 160, bia 77.", "planner_result": {"data": []}}},
            {"id": "X3", "question": "khong co raw", "raw": None}, "rac"]}
        p_ev = os.path.join(d, "eval_x.json")
        with open(p_ev, "w", encoding="utf-8") as f:
            json.dump(ev, f, ensure_ascii=False)
        p_hong = os.path.join(d, "eval_hong.json")
        with open(p_hong, "w", encoding="utf-8") as f:
            f.write("{khong phai json")
        # log that cua X1: chi gan co "10" va "160" (tach so cu) -> 450 luc chay that co nguon (data_notes)
        rec = {"request_id": "r1", "cau_hoi": "san luong", "so_cau": 3, "so_la_tong": 2,
               "so_la": [{"gia_tri": "10", "doan": ""}, {"gia_tri": "160", "doan": ""}]}
        p_log = os.path.join(d, "bk.log")
        with open(p_log, "w", encoding="utf-8") as f:
            f.write("rac\nINFO [KiemSo] " + json.dumps(rec) + "\n")
        p_goc = os.path.join(d, "kiem_so_goc.py")
        # Ban "cu" = ban hien tai voi dong _SO thay bang regex truoc B65-2a (khong gop nhom nghin)
        dong = open(kiem_so.__file__, encoding="utf-8").read().split("\n")
        so_dong = [i for i, x in enumerate(dong) if x.startswith("_SO = re.compile(")]
        check("J0 tim dung 1 dong _SO (%s)" % so_dong, len(so_dong) == 1)
        dong[so_dong[0]] = '_SO = re.compile(r"(?<![\\w])[-+]?\\d[\\d.,]*%?")'
        with open(p_goc, "w", encoding="utf-8") as f:
            f.write("\n".join(dong))
        buf = io.StringIO()
        rc = KL.main([p_ev, p_hong, "--goc", p_goc, "--log", p_log, os.path.join(d, "khong_co.log"), "--chi-tiet"],
                     out=buf)
        s = buf.getvalue()
        check("J1 chay xong, file hong bo qua (%s)" % s, rc == 0 and "2 cau co chat_text" in s)
        check("J2 ghep log 1 cau (%s)" % s, "ghep log: 1 / 2" in s)
        # TRUOC: X1 (10,160) + X2 (10,160,77) co so la; SAU: chi X2 (77 bia); X2 lay 10160 tu luot truoc cung phien
        check("J3 TRUOC 2/2, SAU 1/2 chi so bia (%s)" % s,
              "2 cau co so, 2 cau co so la" in s and "2 cau co so, 1 cau co so la" in s
              and "X2 | tai sao? | ['77']" in s)
    finally:
        shutil.rmtree(d, ignore_errors=True)


logging.disable(logging.NOTSET)
_h = BatLog()
logging.getLogger().addHandler(_h)
logging.getLogger().setLevel(logging.INFO)
install()
try:
    phan_a()
    phan_b()
    phan_c()
    phan_d()
    phan_e()
    phan_f()
    phan_g()
    phan_h()
    phan_i()
    phan_j()
finally:
    restore()
    logging.getLogger().removeHandler(_h)

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
