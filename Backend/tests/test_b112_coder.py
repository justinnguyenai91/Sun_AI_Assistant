# -*- coding: utf-8 -*-
"""Test rieng cua coder cho B112: luat am tiet cua effective_locale.

Chay: python tests/test_b112_coder.py (tu thu muc Backend). Khong goi LLM / MES.
Chi import locale_detect, khong can app day du.
"""
import ast
import io
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.locale_detect import effective_locale as f  # noqa: E402
from app.locale_detect import _MOT_AM_TIET_RE as _RE_AM  # noqa: E402
from app.locale_detect import _VAN as _VAN_SAN_PHAM  # noqa: E402

# Bang van chuan DOC LAP, viet tay dang danh sach phang tu bang van tieng
# Viet (khong sinh bang code san pham, khong chep tu locale_detect.py):
# moi dong la mot ho van theo am chinh / am dem, ghi du ca am cuoi hop le.
# Neu bang nay lech voi tap van san pham thi phan biet bang ngu phap (van nao
# that su ton tai trong tieng Viet) chu khong chep nguoc tu san pham.
_BANG_VAN_CHUAN = {
    # am chinh don a
    "a", "ac", "ach", "ai", "am", "an", "ang", "anh", "ao", "ap", "at", "au", "ay",
    # am chinh don e
    "e", "ec", "ech", "em", "en", "eng", "enh", "eo", "ep", "et", "eu",
    # am chinh don i
    "i", "ic", "ich", "im", "in", "inh", "ip", "it", "iu",
    # am chinh don o
    "o", "oc", "och", "oi", "om", "on", "ong", "op", "ot",
    # am chinh don u (uy = u + y, cung la van cua ho uy o duoi)
    "u", "uc", "ui", "um", "un", "ung", "up", "ut", "uu", "uy",
    # am chinh don y (qu + y + nh/t/ch: quynh, quyt, quych)
    "y", "ych", "ynh", "yt",
    # am chinh doi ia / ie
    "ia", "iac", "iam", "ian", "iang", "iap", "iat",
    "iec", "iem", "ien", "ieng", "iep", "iet", "ieu",
    # am chinh doi oa / oe (am dem o + a/e)
    "oa", "oac", "oach", "oai", "oam", "oan", "oang", "oanh", "oap", "oat", "oay",
    "oe", "oec", "oech", "oem", "oen", "oenh", "oep", "oet",
    # am chinh doi ua / uo (am dem u + a/o)
    "ua", "uac", "uach", "uam", "uan", "uang", "uanh", "uap", "uat", "uay",
    "uo", "uoc", "uoi", "uom", "uon", "uong", "uop", "uot",
    # am chinh doi uy (am dem u + y: thuy, tuy, huynh, huyt, huych)
    "uynh", "uyt", "uych",
    # am chinh oo (chi oong)
    "oong",
    # am chinh ba uya / uye / uyu / uou (ieu, oai, oay, uoi da co o ho doi tren)
    "uya", "uyen", "uyet", "uyu", "uou",
    # am dem u + am chinh e (tue, due, hue; chi am cuoi phu am, khong ng/nh)
    "ue", "uec", "uech", "uem", "uen", "uep", "uet",
}
_TU_EN_KHONG_NHIEM = ("stock", "output", "orders", "yield", "production",
                      "line", "today", "september", "trace", "equipment",
                      "shipments", "throughput", "balance", "inventory",
                      "maintenance", "genealogy", "machines", "defects",
                      "downtime", "serial", "status", "inbound", "outbound",
                      "purchase", "work", "goods", "issue", "claims",
                      "quality", "material", "receipts", "list", "rate",
                      "march", "april", "august", "november", "december",
                      "february", "january")
_CAU_RV_VI = ("day chuyen", "ke hoach", "doanh thu", "hoa don",
              "cua hang", "dung may", "chuyen line LA01", "mua hang hoa")
_CAU_RV_EN = ("stock TMS", "output line LA01", "orders September",
              "yield CA01 today", "production orders TMS August 2026")

CASES = [
    # (cau, giao dien, locale_truoc, mong doi)
    ("production orders TMS August 2026", "vi", None, "en"),
    ("trace lot LOT-001 in TMS", "en", None, "en"),
    ("TRACE LOT LOT-001 IN DJVN1", "vi", None, "en"),
    ("OEE TMS", "vi", None, "en"),
    ("downtime fac01", "vi", None, "en"),
    ("equipment list FAC01", "en", None, "en"),
    ("PO status May 2026", "vi", None, "en"),
    ("maintenance plan May 2026", "en", None, "en"),
    ("lot genealogy May 2025", "vi", None, "en"),
    ("defects PO123456 DJVN", "en", None, "en"),
    ("production orders TMS September 2026", "vi", "vi", "en"),
    ("san luong thang nay theo line", "en", None, "vi"),
    ("san luong tms thang 8 nam 2026", "en", None, "vi"),
    ("truy vet lot LOT-001 o TMS", "en", None, "vi"),
    ("dung may line 2 TMS hom qua", "en", None, "vi"),
    ("danh sach may DJVN1", "en", None, "vi"),
    ("xem po PO-2026-0012 TMS", "en", None, "vi"),
    ("san luong tms thang 9", "en", "en", "en"),
    ("san luong tms thang 9", "en", "vi", "vi"),
    ("TMS", "en", None, "vi"),
    ("OEE", "en", None, "vi"),
    ("asd", "en", None, "vi"),
    ("TMS line 2", "vi", None, "vi"),
    ("TMS line 2", "ko", None, "ko"),
    ("FAC01-L02", "en", None, "vi"),
    ("why?", "en", "en", "en"),
    ("ok?", "vi", "ko", "ko"),
    ("show me top 5 defects this year", "vi", None, "en"),
    ("nay nhà máy TMS chạy mấy line", "en", None, "vi"),
    ("오늘 생산량", "vi", None, "ko"),
]


def main() -> int:
    dat = loi = 0
    for text, gd, truoc, want in CASES:
        got = f(text, gd, truoc)
        if got == want:
            dat += 1
        else:
            loi += 1
            print("SAI  %r [%s] truoc=%s can %s, nhan %s" % (text, gd, truoc, want, got))
    # Chi export MOT ham cong khai (diem chan duy nhat).
    src = open(os.path.join(os.path.dirname(__file__), "..", "app", "locale_detect.py"),
               encoding="utf-8").read()
    cong_khai = [n.name for n in ast.parse(src).body
                 if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")]
    if cong_khai == ["effective_locale"]:
        dat += 1
    else:
        loi += 1
        print("SAI  ham cong khai:", cong_khai)
    # Chuoi rat dai phai nhanh va ra en.
    t0 = time.time()
    r = f("production orders TMS August 2026 " * 6000, "en")
    if time.time() - t0 < 1.0 and r == "en":
        dat += 1
    else:
        loi += 1
        print("SAI  chuoi dai:", time.time() - t0, r)
    # Bao phu bang van: tap van san pham phai bang dung bang chuan sinh tu
    # cau truc, va moi van chuan deu duoc nhan la mot am tiet Viet.
    if set(_VAN_SAN_PHAM) == _BANG_VAN_CHUAN:
        dat += 1
    else:
        loi += 1
        print("SAI  tap van lech:", sorted(set(_VAN_SAN_PHAM) ^ _BANG_VAN_CHUAN))
    thieu = [v for v in sorted(_BANG_VAN_CHUAN) if not _RE_AM.fullmatch("b" + v)]
    if not thieu:
        dat += 1
    else:
        loi += 1
        print("SAI  van chuan khong duoc nhan:", thieu)
    # Tu tieng Anh hay gap khong bi nhiem van moi.
    nhiem = [w for w in _TU_EN_KHONG_NHIEM if _RE_AM.fullmatch(w)]
    if not nhiem:
        dat += 1
    else:
        loi += 1
        print("SAI  tu en bi nhan la am tiet Viet:", nhiem)
    # Cau reviewer: Viet ngan khong dau ra vi o ca hai giao dien, en ra en.
    sai_rv = [s for s in _CAU_RV_VI if f(s, "vi") != "vi" or f(s, "en") != "vi"]
    sai_rv += [s for s in _CAU_RV_EN if f(s, "en") != "en"]
    if not sai_rv:
        dat += 1
    else:
        loi += 1
        print("SAI  cau reviewer:", sai_rv)
    # Token trung tinh: URL/email/duong dan khong doi ngon ngu, sau khi loai
    # khong con tu co nghia thi giu locale_truoc.
    sai_url = []
    for text, gd, truoc, want in [
            ("https://example.com/x", "en", "vi", "vi"),
            ("https://example.com/x", "vi", "ko", "ko"),
            ("xem https://example.com/x", "en", "vi", "vi"),
            ("www.example.com/x", "en", "vi", "vi"),
            ("lien he a@b.com", "en", "vi", "vi"),
            ("xem /tmp/bao_cao.xlsx", "en", "vi", "vi"),
            ("xem C:\\bao_cao\\file.xlsx", "en", "vi", "vi"),
            ("stock orders https://example.com/x", "vi", None, "en"),
            ("xem C:\\Users\\report.xlsx", "en", "vi", "vi"),
            ("contact john.doe@company.com", "en", "vi", "vi"),
            ("xem data.json", "en", "vi", "vi"),
            ("xem foo.org", "en", "vi", "vi"),
            ("WWW.FOO.ORG/X", "en", "vi", "vi"),
            ("xem mailto:a@b.com", "en", "vi", "vi"),
            ("xem C:\\Users\\Documents", "en", "vi", "vi"),
            ("contact john.doe@company.technology", "en", "vi", "vi")]:
        if f(text, gd, truoc) != want:
            sai_url.append((text, gd, truoc, want, f(text, gd, truoc)))
    if not sai_url:
        dat += 1
    else:
        loi += 1
        print("SAI  token trung tinh:", sai_url)
    # Vong 4: tu ghep bang dau cau khong bi loai nham.
    sai_ghep = []
    for text, gd, truoc, want in [
            ("end.Next order", "vi", None, "en"),
            ("stock.orders", "vi", None, "en")]:
        if f(text, gd, truoc) != want:
            sai_ghep.append((text, gd, truoc, want, f(text, gd, truoc)))
    if not sai_ghep:
        dat += 1
    else:
        loi += 1
        print("SAI  tu ghep:", sai_ghep)
    print("B112-CODER DAT %d / LOI %d" % (dat, loi))
    return 1 if loi else 0


if __name__ == "__main__":
    sys.exit(main())
