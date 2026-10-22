# -*- coding: utf-8 -*-
"""BAI 56 vong 2 — probe cac tang THAP dung cau nguoi dung (data_notes, truy_vet, chi_ra_top, ...). Goi truc tiep tung
ham voi nhieu dau vao, ngon ngu vi / en / ko / fr / ja. In 1 dong "KQ=<json>" {ten_ca: ket_qua}. Doi so 1 = thu muc Backend
(cay hien tai hay ban 552ba3f3 giai nen tam, de so vi/en y het). Doi so 2 (tuy chon) = danh sach module, cach nhau bang dau phay.
Ham nem loi -> ket qua "EXC:<ten loi>" (cung phai y het giua hai ban). 0 Groq, 0 MES, 0 DB."""
import json
import os
import sys

BACKEND = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else \
    os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
CHON = sys.argv[2].split(",") if len(sys.argv) > 2 and sys.argv[2] else None
os.environ.update({"DW_READ_ENABLED": "0", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false",
                   "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid", "EXTERNAL_API_TOKEN": "x", "OEE_API_TOKEN": "x",
                   "API_KEYS": "k", "BACKEND": "groq", "TOOL_SCHEMA_ENABLED": "false"})
sys.path.insert(0, BACKEND)

# (nhan, is_vi, locale) — vi, en, ko, va locale la (fr, ja) phai = en
NGON = [("vi", True, "vi"), ("en", False, "en"), ("ko", False, "ko"), ("fr", False, "fr"), ("ja", False, "ja")]
KQ = {}


def ghi(ten, f):
    try:
        v = f()
    except Exception as e:  # noqa: BLE001
        v = "EXC:%s" % type(e).__name__
    KQ[ten] = v


# ------------------------------------------------------------------ data_notes
def p_data_notes():
    from app.adapters import data_notes as dn
    kich_ban = {
        "cat": lambda: dn.mark_truncated("/a", 5, 100),
        "cat_khong_tong": lambda: dn.mark_truncated("/b", 7),
        "dut_loi": lambda: dn.mark_truncated("/c", 3, 50, reason=dn.REASON_ERROR),
        "dut_html": lambda: dn.mark_truncated("/d", 2, None, reason=dn.REASON_UNREADABLE),
    }
    for kb, f in kich_ban.items():
        for nh, is_vi, loc in NGON:
            def run(f=f, is_vi=is_vi, loc=loc):
                dn.begin()
                f()
                dn.mark_fetch(1000.0)
                return dn.warnings_phan(is_vi, True, now=5000.0, lang=loc)
            ghi("dn_%s_%s" % (kb, nh), run)
    # ghi chu: dau / thuong / co ban ko / gop OP vuot 100
    for nh, is_vi, loc in NGON:
        def run2(is_vi=is_vi, loc=loc):
            dn.begin()
            dn.mark_note("Ghi chú dầu", "Head note", "머리 메모", dau=True)
            dn.mark_note("Ghi chú thường", "Plain note")
            dn.mark_note("Ghi chú có ko", "Note with ko", "한국어 메모")
            dn.mark_note("Số vô lý: L1 OP 120%", "Odd: L1 OP 120%", "이상: L1 OP 120%",
                         gop={"vai": "so", "muc": [("L1", "L1 120%", "L1 120%"), ("L2", "L2 130%", "L2 130%")],
                              "them": ("", ""), "dau": ("Số vô lý: ", "Odd: "), "duoi": ("", "")})
            dn.mark_note("L1 OP vượt", "L1 OP over", "L1 OP 초과", gop={"vai": "ly_do", "lines": ["L1"],
                         "vi": "lệch ca", "en": "shift mismatch", "ko": "교대 불일치"})
            dn.mark_note("L3 OP vượt", "L3 OP over", gop={"vai": "ly_do", "lines": ["L3"],
                         "vi": "lệch ca", "en": "shift mismatch"})
            return dn.warnings(is_vi, False, lang=loc)
        ghi("dn_ghichu_%s" % nh, run2)


MODULES = {"data_notes": p_data_notes}

for ten, f in MODULES.items():
    if CHON is None or ten in CHON:
        f()
print("KQ=" + json.dumps(KQ, ensure_ascii=False, sort_keys=True))
