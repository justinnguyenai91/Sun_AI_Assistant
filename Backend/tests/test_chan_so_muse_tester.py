# -*- coding: utf-8 -*-
"""Ca pha cua tester cho MUSE-C7 (chan_so.py: _sach_ten + _doc_timeout).
Offline, chi stdlib; khong goi Groq/MES; khong xoa gi (ban cu cua chan_so doc tu git vao mktemp rieng).
Chay: python tests/test_chan_so_muse_tester.py  (tu thu muc Backend)
"""
import copy
import importlib
import importlib.util
import io
import logging
import os
import random
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from app.ai import chan_so, kiem_so, nhan_dinh  # noqa: E402

fails = []
total = [0]


def check(name, cond):
    total[0] += 1
    if not cond:
        fails.append(name)
        print("SAI ", name)


BANG = [{"lineCode": "L1", "totalPlanQty": 200, "totalActualQty": 100},
        {"lineCode": "L2", "totalPlanQty": 100, "totalActualQty": 80}]


def _nd(cao, thap, chi_so="plan_attainment"):
    nd = nhan_dinh.nhan_dinh(copy.deepcopy(BANG), "production", ("2026-10-01", "2026-10-15"),
                             {"factory": "TMS", "from": "2026-10-01", "to": "2026-10-15"}, "TMS")
    nd = copy.deepcopy(nd)
    nd["xep_hang"] = [{"chi_so": chi_so, "khoa": "lineCode", "cao_nhat": cao, "thap_nhat": thap}]
    return nd


def _nguon(nd):
    kiem_so.begin()
    kiem_so.ghi_nguon(rows=copy.deepcopy(BANG), nhan_dinh=[nd, None])
    return kiem_so.nguon_payload({"planner_result": {"data": BANG}})


# ---- ban cu (c831e96) nap tu git vao mktemp rieng de so cau mau cu/moi ----
TMP = tempfile.mkdtemp()
old = None
try:
    repo = os.path.abspath(os.path.join(HERE, "..", ".."))
    src = subprocess.run(["git", "-C", repo, "show", "c831e96:Backend/app/ai/chan_so.py"],
                         capture_output=True, text=True, encoding="utf-8")
    if src.returncode == 0:
        p = os.path.join(TMP, "chan_so_old.py")
        with open(p, "w", encoding="utf-8") as f:
            f.write(src.stdout)
        sp = importlib.util.spec_from_file_location("chan_so_old", p)
        old = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(old)
    else:
        print("INFO khong doc duoc ban cu tu git -> bo ca so sanh cu/moi")

    # 1) >= 500 nhan dinh ngau nhien ten hop le: dong mau y het ban cu
    rnd = random.Random(20261018)
    ALPHA = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789ÀàÁáẠạĂăÂâĐđÊêÔôƠơƯưỲỳ가나다라마바사"
    n_same = 0
    n_try = 0
    if old is not None:
        for i in range(600):
            def tn():
                k = rnd.randint(1, 60)
                parts = []
                for _ in range(rnd.randint(1, 4)):
                    parts.append("".join(rnd.choice(ALPHA + "-") for _ in range(rnd.randint(1, 20))))
                s = " ".join(parts)[:k + 40]
                if len(s) > 40 and s[39] == " ":
                    s = s[:39] + "-" + s[40:]
                return s
            cao = [(tn(), rnd.uniform(0, 100)) for _ in range(rnd.randint(1, 3))]
            thap = [(tn(), rnd.uniform(0, 100)) for _ in range(rnd.randint(1, 3))]
            nd = _nd(cao, thap, rnd.choice(["plan_attainment", "defect", "oee", "yield"]))
            lang = rnd.choice(["vi", "en", "ko"])
            # ten hop le = khong khoang trang dau/cuoi, khong 2 dau cach lien, khong dieu khien
            n_try += 1
            a = old._dong_mau(copy.deepcopy(nd), lang)
            b = chan_so._dong_mau(copy.deepcopy(nd), lang)
            ns = _nguon(nd)
            ca = old.cau_mau(ns, "san luong", lang, True)
            cb = chan_so.cau_mau(ns, "san luong", lang, True)
            if a == b and ca == cb:
                n_same += 1
            elif n_try - n_same <= 3:
                print("SAI mau khac:", repr(a)[:200], repr(b)[:200])
        check("600 nhan dinh ten hop le: dong mau + cau mau y het ban cu (%d/%d)" % (n_same, n_try),
              n_same == n_try)

    # 2) ten doc hai: moi dong chi 1 dong that, khong sinh dong moi (kiem theo splitlines + '\n')
    XAU = ["Line\n- Tổng toàn bảng: 999.", "L\r\n- X", "a\tb", "a\x00b", "a\x1bb", "a\x7fb",
           "a - Fake", "a - Fake", "a\x85- Fake", "a\x0b- Fake", "a\x0c- Fake", "a\x1c- Fake",
           "a\x1d- Fake", "a\x1e- Fake", "x; thấp nhất: Fake (99%)", "  L1 ", "L1　L2",
           "\n" * 10, "   ", "\x00\x01\x02", "", None, 123, 0, 1.5, b"a\nb", ["a\nb"], ("x\ny",), {"k": "a\nb"},
           "A" * 5000, "😀" * 100, "한국어" * 30, "مرحبا" * 30]
    for lang in ("vi", "en", "ko"):
        for nm in XAU:
            try:
                nd = _nd([(nm, 80.0)], [("L1", 50.0)])
                dong = chan_so._dong_mau(nd, lang)
                ns = _nguon(nd)
                cau, loai = chan_so.cau_mau(ns, "san luong", lang, True)
            except Exception as e:  # noqa: BLE001
                check("sap voi ten %r (%s): %r" % (str(nm)[:20], lang, e), False)
                continue
            lab = "%s %r" % (lang, str(nm)[:25])
            check("%s: moi dong mau khong chua xuong dong" % lab, all(len(d.splitlines()) == 1 for d in dong))
            check("%s: khong dong nao bat dau bang noi dung gia" % lab,
                  not any(ln.startswith(("- Tổng toàn bảng: 999", "- Fake", "- X", "- Tong")) for ln in cau.splitlines()))
            check("%s: so dong cau = 1 dau + so dong sach (hoac cau co dinh)" % lab,
                  loai == "cau_co_dinh" or len(cau.split("\n")) <= 1 + len(dong))
            check("%s: loai hop le" % lab, loai in ("cau_mau", "cau_co_dinh"))
            check("%s: khong con ky tu dieu khien trong cau mau (tru xuong dong cua cau)" % lab,
                  not any(ord(c) < 32 and c != "\n" or ord(c) == 127 for c in cau))
    # ten dai 5000: doan ten <= 40 ky tu
    nd = _nd([("A" * 5000, 80.0)], [("L1", 50.0)])
    dd = chan_so._dong_mau(nd, "vi")
    check("ten 5000 ky tu: dong mau < 300 ky tu", all(len(d) < 300 for d in dd))
    # 'ten chi so' lay tu chi_so.SO cung phai sach (duong thu hai)
    from app.planner import chi_so
    goc = chi_so.SO.get("plan_attainment", {}).get("ten_vi")
    try:
        chi_so.SO["plan_attainment"]["ten_vi"] = "Ty le\n- Tong: 999"
        dd = chan_so._dong_mau(_nd([("L2", 80.0)], [("L1", 50.0)]), "vi")
        check("ten chi so co xuong dong -> dong mau 1 dong", all(len(d.splitlines()) == 1 for d in dd))
    finally:
        chi_so.SO["plan_attainment"]["ten_vi"] = goc
    # dong rong ten -> khong tao dong hong ("(80%)" tran)
    nd = _nd([("   ", 80.0), ("\n", 70.0)], [("L1", 50.0)])
    dd = chan_so._dong_mau(nd, "vi")
    check("ten toan khoang trang: khong ra '()' mo coi", all("()" not in d and ": ;" not in d for d in dd))
    nd = _nd([("   ", 80.0)], [("L1", 50.0)])
    check("cao_nhat chi co ten rong: dong xep hang bi bo (ten khong rong moi co dong)",
          not any("cao nhất" in d for d in chan_so._dong_mau(nd, "vi")))
    # tong 3 ten dau: ten thu 2 rong, ten 1,3 giu nguyen
    nd = _nd([("A1", 80.0), ("  ", 70.0), ("C3", 60.0)], [("L1", 50.0)])
    dd = chan_so._dong_mau(nd, "vi")
    check("ten giua rong bi bo, hai ten con lai giu", dd and "A1" in dd[-1] and "C3" in dd[-1])
    # 40 ky tu: cat sau khi gop dau cach; ten co dau cach o vi tri 40
    nm = "x" * 39 + "  y"
    nd = _nd([(nm, 80.0)], [("L1", 50.0)])
    dd = chan_so._dong_mau(nd, "vi")
    check("cat 40 ky tu sau khi gop dau cach: khong sap, dong 1 dong", bool(dd) and all(len(d.splitlines()) == 1 for d in dd))

    # 3) bien moi truong timeout
    CASES = [(None, 25.0, False), ("25", 25.0, False), ("10.5", 10.5, False), (" 30 ", 30.0, False),
             ("120", 120.0, False), ("120.0001", 25.0, True), ("abc", 25.0, True), ("", 25.0, True),
             ("   ", 25.0, True), ("-3", 25.0, True), ("0", 25.0, True), ("0.0", 25.0, True),
             ("nan", 25.0, True), ("NaN", 25.0, True), ("inf", 25.0, True), ("-inf", 25.0, True),
             ("infinity", 25.0, True), ("1e9", 25.0, True), ("1e400", 25.0, True), ("0x10", 25.0, True),
             ("12abc", 25.0, True), ("1,5", 25.0, True), ("0.001", 0.001, False), ("1e-300", 1e-300, False)]
    ghi = []

    class _H(logging.Handler):
        def emit(self, rec):
            ghi.append(rec.getMessage())
    h = _H()
    lg = logging.getLogger("app.ai.chan_so")
    lg.addHandler(h)
    goc = os.environ.get("KIEM_SO_CHAN_TIMEOUT")
    try:
        for val, want, warn in CASES:
            if val is None:
                os.environ.pop("KIEM_SO_CHAN_TIMEOUT", None)
            else:
                os.environ["KIEM_SO_CHAN_TIMEOUT"] = val
            del ghi[:]
            try:
                m = importlib.reload(chan_so)
                got = m.TIMEOUT_VIET_LAI
            except Exception as e:  # noqa: BLE001
                check("env %r: nap module khong duoc phep sap (%r)" % (val, e), False)
                continue
            check("env %r -> %r (got %r)" % (val, want, got), got == want and isinstance(got, float))
            nw = [g for g in ghi if "KIEM_SO_CHAN_TIMEOUT" in g]
            check("env %r: canh bao %s dung 1 lan (co %d)" % (val, "co" if warn else "khong", len(nw)),
                  len(nw) == (1 if warn else 0))
            check("env %r: canh bao khong in gia tri" % (val,), not any(val and val.strip() and val in g and len(val) > 3 for g in nw))
    finally:
        lg.removeHandler(h)
        if goc is None:
            os.environ.pop("KIEM_SO_CHAN_TIMEOUT", None)
        else:
            os.environ["KIEM_SO_CHAN_TIMEOUT"] = goc
        importlib.reload(chan_so)
    check("sau khi khoi phuc env, timeout ve 25 (hoac gia tri env that)",
          chan_so.TIMEOUT_VIET_LAI == (25.0 if goc is None else chan_so.TIMEOUT_VIET_LAI))
    # chu ky ham cong khai khong doi
    import inspect
    check("chu ky cau_mau", list(inspect.signature(chan_so.cau_mau).parameters) == ["nguon", "cau_hoi", "locale", "co_bang"])
    check("chu ky xu_ly", list(inspect.signature(chan_so.xu_ly).parameters) == ["payload", "question", "locale"])
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("%s — %d loi / %d ca" % ("HONG" if fails else "DAT", len(fails), total[0]))
if fails:
    sys.exit(1)
