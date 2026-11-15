# -*- coding: utf-8 -*-
"""Korean endpoint and name-kind labels (KHOAN-KO-NHAN-CON-V1).

Bug: two label tables still carried only (vi, en) pairs and were read through
khung_tra_loi.chon_cap, so the Korean locale printed the English word inside
a Korean sentence:
  - app._ENDPOINT_LABELS (20 endpoints), read by app._endpoint_label in the
    MES error sentences (permission / config / HTTP / multi-metric paths);
  - planner.ten_goi_map._TEN_KHOA, read at app.py _kiem_ma_go for the
    ten_nhieu_loai clarify sentence (the ko sentence printed 'process').
The Korean kind words also lived as Hangul literals in ten_goi_map
(_TEN_KHOA_KO), outside the one shared source.

Fix pinned here: every label lives in khung_tra_loi as a (vi, en, ko) triple
under an endpoint_label_* / name_kind_* key; app.py and ten_goi_map keep
only pointer tables (endpoint -> key, filter key -> key). The English
plural of a kind is used only in English sentences, so it stays in
ten_goi_map as an English-only table (_TEN_KHOA_EN_PLURAL).

Checks:
  - every endpoint x vi/en/ko through app._endpoint_label: vi/en are
    byte-identical to the root pairs (eb78a417); ko is the new Korean label
    (Hangul, no Latin word except the proper name BOM);
  - an endpoint missing from the table keeps the old behaviour (raw path);
  - every _TEN_KHOA kind x vi/en/ko: exact triple through the pointer
    table, the plural through ghi_chu_nhieu_ma / cau_hoi_sai_loai, and the
    ten_nhieu_loai sentence through the real app._kiem_ma_go path
    (fixture catalogue copied from test_b65_7_luot4, no MES / LLM call).

Run: python tests/test_ko_endpoint_kind_labels.py (from Backend)
"""
import asyncio
import io
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-thu", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "true",
    "MES_FACTORY_BASE_URLS": '{"TMS": "http://127.0.0.1:1", "DJVN": "http://127.0.0.1:1"}',
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokTester", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/khong_co"})

from app import app as appmod  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.planner import ten_goi_map as tgm  # noqa: E402
from app.planner import thuc_the as tt  # noqa: E402

fails = 0
total = 0


def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, ("| %s" % (info,))[:300] if info != "" else "")


# Expected labels, written from the brief: vi/en are the root (eb78a417)
# pairs, kept byte for byte; ko uses Korean terms already used in
# khung_tra_loi (downtime, maintenance, inspection, goods receipt/issue,
# equipment, line, supplier).
EXPECTED_ENDPOINTS = {
    "/productionOrder/search": ("sản lượng / lệnh sản xuất", "production orders", "생산 주문"),
    "/production-result/details/search": ("kết quả sản xuất", "production results", "생산 결과"),
    "/process-defect/search-v2": ("lỗi chất lượng", "quality defects", "품질 불량"),
    "/production/search-v2": ("thời gian dừng theo line", "line downtime", "라인 정지 시간"),
    "/loss-time/machine/search-v2": ("thời gian dừng theo máy", "machine downtime", "설비 정지 시간"),
    "/work-calendar/search": ("lịch làm việc", "work calendar", "근무 달력"),
    "/equipment-id/search-v2": ("danh mục thiết bị", "equipment master", "설비 목록"),
    "/gr/purchase/search": ("nhập kho mua hàng", "purchase goods receipt", "구매 입고"),
    "/gr/production/search": ("nhập kho sản xuất", "production goods receipt", "생산 입고"),
    "/gi/shipping/search": ("xuất kho", "goods issue", "출고"),
    "/inspection/search": ("kiểm tra chất lượng", "inspection", "품질 검사"),
    "/pm-result/search": ("bảo trì", "maintenance", "보전"),
    "/stock-closing-report/search": ("tồn kho", "warehouse stock", "창고 재고"),
    "/line-stock-report/search": ("tồn trên line", "line stock", "라인 재고"),
    "/supplier-stock-report/search": ("tồn ở nhà cung cấp", "supplier stock", "공급사 재고"),
    "/stock-movement/search-adjustment": ("chi tiết tồn kho", "stock detail", "재고 상세"),
    "/demand/detail/search-v2": ("nhu cầu dự báo", "demand forecast", "수요 예측"),
    "/shipping/search-v2": ("kế hoạch giao hàng", "shipping plan", "출하 계획"),
    "/bom/flatting-bom/search": ("định mức BOM", "BOM", "BOM"),
    "/inbound-delivery/search": ("hàng đang về", "inbound delivery", "입고 예정"),
}
# filter key -> (vi, en singular, ko, en plural): vi/en/plural are the root
# _TEN_KHOA values byte for byte; ko is the root _TEN_KHOA_KO value.
EXPECTED_KINDS = {
    "lineCode": ("line", "line", "라인", "lines"),
    "equipmentCode": ("máy", "machine", "설비", "machines"),
    "modelCode": ("model", "model", "모델", "models"),
    "materialCode": ("vật tư", "material", "자재", "materials"),
    "processCode": ("công đoạn", "process", "공정", "processes"),
    "partnerCode": ("nhà cung cấp", "supplier", "공급사", "suppliers"),
}
HANGUL = re.compile(r"[가-힣]")
LATIN_WORD = re.compile(r"[A-Za-z]{3,}")


def _row(f, code, name, cls=None):
    return {"factory": f, "equipment_code": code, "equipment_name": name, "equipment_class_name": cls,
            "state": "RUNNING"}


FS_B, FS_A = "0404FS02-079-0001", "0404FS01-079-0001"
DM_DJ = [_row("DJVN1", FS_B, "Fusing B (Fusing - B)"), _row("DJVN1", FS_A, "Fusing A")]
DM_TMS = [_row("FAC01", "TMS-016-0001", "ROT01-020 (Magnet bonding)")]
CM_TMS = tt.tao_chi_muc_ma([("line", x) for x in ("CA01", "RA01", "BA01", "BA02", "BA00", "MO01")])
CM_DJ = tt.tao_chi_muc_ma([("line", x) for x in ("GL01", "DA01", "MAG1")])


class Kho:
    ma = {"FAC01": CM_TMS, "DJVN1": CM_DJ}
    may = {"FAC01": DM_TMS, "DJVN1": DM_DJ}

    @staticmethod
    async def nap_ma(fac):
        return Kho.ma.get(tt.api_code(fac), tt.tao_chi_muc_ma([]))

    @staticmethod
    async def nap_may(fac):
        return Kho.may.get(tt.api_code(fac), [])


def km(text, fac="DJVN", chon=None, locale="vi"):
    return asyncio.run(appmod._kiem_ma_go(text, fac, None, chon, locale))


def main():
    # ---- 1. endpoints: exact label per locale through app._endpoint_label
    for ep, want in EXPECTED_ENDPOINTS.items():
        for locale, idx in (("vi", 0), ("en", 1), ("ko", 2)):
            got = appmod._endpoint_label(ep, locale)
            check("endpoint %s label %s == expected" % (ep, locale), got == want[idx], got)
        ko_label = appmod._endpoint_label(ep, "ko")
        if ep == "/bom/flatting-bom/search":
            check("endpoint %s ko label is the proper name BOM" % ep, ko_label == "BOM", ko_label)
        else:
            check("endpoint %s ko label has Hangul and no Latin word" % ep,
                  bool(HANGUL.search(ko_label or "")) and not LATIN_WORD.findall(ko_label or ""), ko_label)
    ep_keys = getattr(appmod, "_ENDPOINT_LABEL_KEYS", {})
    check("endpoint pointer table keys == expected endpoints",
          set(ep_keys) == set(EXPECTED_ENDPOINTS))
    check("every endpoint key resolves to the expected triple in khung_tra_loi",
          all(ktl._CAU.get(ep_keys.get(ep)) == want for ep, want in EXPECTED_ENDPOINTS.items()))
    # ---- 2. unknown endpoint keeps the old behaviour: the raw path
    for locale in ("vi", "en", "ko"):
        check("unknown endpoint %s returns the raw path" % locale,
              appmod._endpoint_label("/no-such/endpoint", locale) == "/no-such/endpoint")
    # ---- 3. kinds: exact triple through the pointer table + plural table
    check("kind pointer table keys == expected kinds", set(tgm._TEN_KHOA) == set(EXPECTED_KINDS))
    for khoa, want in EXPECTED_KINDS.items():
        key = tgm._TEN_KHOA.get(khoa)
        check("kind %s triple == expected" % khoa, bool(key) and ktl._CAU.get(key) == want[:3],
              ktl._CAU.get(key) if key else key)
        check("kind %s en plural == expected" % khoa,
              getattr(tgm, "_TEN_KHOA_EN_PLURAL", {}).get(khoa) == want[3],
              getattr(tgm, "_TEN_KHOA_EN_PLURAL", {}).get(khoa))
        for locale, idx in (("vi", 0), ("en", 1), ("ko", 2)):
            got = ktl.cau(key, locale) if isinstance(key, str) else None
            check("kind %s label %s == expected" % (khoa, locale), got == want[idx], got)
    # ---- 4. kinds through the real note / wrong-kind sentences
    for khoa, want in EXPECTED_KINDS.items():
        g = tgm.ghi_chu_nhieu_ma({khoa: ["A1", "B2"]}, {"factoryCode": "TMS"}, "TMS", True)
        check("kind %s ghi_chu returns one (vi, en, ko) note" % khoa, len(g) == 1 and len(g[0]) == 3, g)
        if len(g) == 1 and len(g[0]) == 3:
            check("kind %s ghi_chu vi names the vi kind" % khoa, want[0] in g[0][0], g[0][0])
            check("kind %s ghi_chu en names the en plural" % khoa, want[3] in g[0][1], g[0][1])
            check("kind %s ghi_chu ko names the ko kind, no en word" % khoa,
                  want[2] in g[0][2] and want[1] not in g[0][2] and want[3] not in g[0][2], g[0][2])
        opt = {"ma": "M1", "ten_danh_muc": "Ten", "ten_goi": "xyz", "loai": "line", "khoa": khoa}
        sl = {"ten_goi": "xyz", "khoa": khoa, "lua_chon": [opt]}
        cau_ko = tgm.cau_hoi_sai_loai(sl, "TMS", "ko")
        check("kind %s sai_loai ko names the ko kind, no en word" % khoa,
              want[2] in cau_ko and want[1] not in cau_ko, cau_ko)
        sl2 = {"ten_goi": "xyz", "khoa": khoa, "lua_chon": [opt, dict(opt, ma="M2")]}
        cau_en2 = tgm.cau_hoi_sai_loai(sl2, "TMS", "en")
        check("kind %s sai_loai en (many) names the en plural" % khoa, want[3] in cau_en2, cau_en2)
    slx = {"ten_goi": "xyz", "khoa": "lineCode",
           "lua_chon": [{"ma": "M1", "ten_danh_muc": "Ten", "ten_goi": "xyz", "loai": "line", "khoa": "zzzCode"}]}
    check("code fallback ko is the Korean code word", "코드" in tgm.cau_hoi_sai_loai(slx, "TMS", "ko"),
          tgm.cau_hoi_sai_loai(slx, "TMS", "ko"))
    check("code fallback vi is the vi code word", "mã" in tgm.cau_hoi_sai_loai(slx, "TMS", "vi"),
          tgm.cau_hoi_sai_loai(slx, "TMS", "vi"))
    # ---- 5. ten_nhieu_loai sentence per kind (label resolved as app.py does)
    for khoa, want in EXPECTED_KINDS.items():
        key = tgm._TEN_KHOA.get(khoa)
        lab = {loc: (ktl.cau(key, loc) if isinstance(key, str) else None) for loc in ("vi", "en", "ko")}
        for locale, idx in (("vi", 0), ("en", 1), ("ko", 2)):
            cau = ktl.cau("ten_nhieu_loai", locale, ten="FUSING", loai=lab[locale], nm="DJVN")
            check("kind %s ten_nhieu_loai %s names the kind" % (khoa, locale), want[idx] in cau, cau)
        cau_ko = ktl.cau("ten_nhieu_loai", "ko", ten="FUSING", loai=lab["ko"], nm="DJVN")
        check("kind %s ten_nhieu_loai ko has no en kind word" % khoa,
              want[1] not in cau_ko and want[3] not in cau_ko, cau_ko)
    # ---- 6. ten_nhieu_loai through the real app path (_kiem_ma_go, ~2329)
    tt.nap_danh_muc_ma, tt.nap_danh_muc_may = Kho.nap_ma, Kho.nap_may
    want_process = EXPECTED_KINDS["processCode"]
    for locale, idx in (("vi", 0), ("en", 1), ("ko", 2)):
        r = km("fusing hôm qua", locale=locale)
        h = r.get("hoi") or ("", "", None)
        check("app path ten_nhieu_loai %s kind" % locale,
              h[0] == "ten_nhieu_loai" and want_process[idx] in h[1], h[1] if len(h) > 1 else r)
    r = km("fusing hôm qua", locale="ko")
    h = r.get("hoi") or ("", "", None)
    check("app path ten_nhieu_loai ko has no English 'process'",
          h[0] == "ten_nhieu_loai" and "process" not in h[1], h[1] if len(h) > 1 else r)
    # ---- 7. source guards: the old tables are gone
    src_app = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()
    src_tgm = open(os.path.join(BACKEND, "app", "planner", "ten_goi_map.py"), encoding="utf-8").read()
    check("app.py no longer defines _ENDPOINT_LABELS", "_ENDPOINT_LABELS" not in src_app)
    check("ten_goi_map no longer defines _TEN_KHOA_KO", "_TEN_KHOA_KO" not in src_tgm)
    check("ten_goi_map no longer carries the moved ko kind words",
          all(w not in src_tgm for w in ("자재", "공급사", "코드")))
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
