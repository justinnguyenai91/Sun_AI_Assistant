# -*- coding: utf-8 -*-
"""B64-4 — query_rewriter thoi day LLM tu doi ngay; cum thoi gian theo HOM NAY di nguyen van toi bo doc trung tam.

Hom nay co dinh 13/10/2026, LLM gia: 0 Groq, 0 MES, 0 Redis that.
  K. time_expressions.ky_theo_hom_nay: moi key trong YAML, dung theo luat (to_date/last_n/since_month/fixed/
     weekday/after_day = True; month/day/quarter/year/range/hoi_lai = False), key la / rong = False.
  A-D. _keep_user_central_time (qua ca chuoi bo gac nhu /analyze): LLM quy doi "tu dau nam", "8 thang gan nhat",
     "tu dau quy", "year to date", "6 tuan gan nhat" ra thang -> sua lai dung ky; con ", nha may X", "theo line".
  L. Lop dau vao: vi/en/ko; co/khong ", nha may X"; LLM chep dung / doi dang cung ky / bo mat cum / them cum khac /
     cau goc hai ky (khong chac -> khong sua) / sua van lech -> cau goc. Khong de lai tu noi rac ("tu den nay").
  E-F. Khong dung: "thang 7 va thang 8/2026 gop lai", LLM da chep "tu dau nam", "the con thang 3?" -> "thang 3/2025".
  G. Prompt that gui di (chat_async gia): co 'tu dau nam' trong danh sach giu nguyen, het "with TODAY", <= 7636 byte,
     moi dong vi du bat dau "- '"; prompt local <= 996 + 60 byte. Goi tai app.py ngay sau _keep_user_dates.
  H. Moi cau trong tests/eval/cases_*.yaml: f(q, q) == q; cau co ky theo hom nay, thay cum bang "thang 1/2026" -> khoi phuc.

Chay:  python tests/test_b64_4_rewriter.py   (tu thu muc Backend).
"""
import asyncio
import glob
import io
import json
import logging
import os
import sys
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

ENV = {
    "BACKEND": "groq", "API_KEYS": "khoa-thu-b64-4", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "DW_READ_ENABLED": "false", "DATABASE_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://127.0.0.1:1", "DJVN": "http://127.0.0.1:1"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_TOKEN": "tokB644",
    "DATABASE_URL": "postgresql://b644:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

import yaml  # noqa: E402

from app import app as appmod  # noqa: E402
from app.ai import groq_keys, query_rewriter  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


D = date(2026, 10, 13)
CTX = "thống kê sản lượng"


def ky(q):
    r = te.find(q, D)
    return (r["from"], r["to"]) if r else None


def chuoi(orig, rw):
    """Chuoi bo gac dung thu tu nhu /analyze (app.py), bo gac moi cuoi cung."""
    e = rw
    for g in (appmod._keep_user_factory, appmod._keep_user_time, appmod._keep_user_period, appmod._keep_user_dates):
        e = g(orig, e)
    return appmod._keep_user_central_time(orig, e, D)


def sach(s):
    """Khong con tu noi treo sau khi cat cum."""
    w = s.lower().replace(",", " ").split()
    bad = {"từ", "đến", "tới", "from", "to", "until", "까지", "부터"}
    return not any(a in bad and (i + 1 == len(w) or w[i + 1] in bad | {"nay", "now", "giờ"})
                   for i, a in enumerate(w)) and " ," not in s and "  " not in s


# ============================================================================ K. ky_theo_hom_nay
def phan_k():
    theo = {"to_date", "last_n", "since_month", "fixed", "weekday", "after_day", "latest_day_with_data"}
    rules = {}
    for e in te._load()["entries"]:
        rules.setdefault(e["key"], set()).add(e["rule"])
    check("K0 YAML co du cac luat", len(rules) > 30, len(rules))
    for k, rs in sorted(rules.items()):
        check("K1 ky_theo_hom_nay(%s) theo luat %s" % (k, sorted(rs)), te.ky_theo_hom_nay(k) == bool(rs & theo))
    for k in ("year_to_date", "quarter_to_date", "month_to_date", "week_to_date", "last_n_days", "last_n_weeks",
              "last_n_months", "last_n_years", "since_month", "today", "yesterday", "this_month", "last_week",
              "weekday_last_week", "after_day", "this_year"):
        check("K2 %s theo hom nay" % k, te.ky_theo_hom_nay(k) is True)
    for k in ("month", "month_year", "month_span", "day_month", "day_full", "quarter", "year", "date_range",
              "week", "week_iso", "hoi_lai", "", None, "khong_co_key", 5):
        check("K3 %r KHONG theo hom nay" % (k,), te.ky_theo_hom_nay(k) is False)


# ============================================================================ A-D. ca chinh
def phan_abcd():
    ytd = ("2026-01-01", "2026-10-13")
    # a. cau XONG KHI
    o = "thế còn từ đầu năm thì sao?"
    e = chuoi(o, CTX + " từ tháng 1/2026 đến tháng 10/2026, nhà máy FAC01")
    check("a ky dung year_to_date 01-01..10-13 (khong lo toi 10-31)", ky(e) == ytd and te.find(e, D)["key"] == "year_to_date", (e, ky(e)))
    check("a con ', nhà máy FAC01' o cuoi", e.endswith(", nhà máy FAC01"), e)
    check("a con 'sản lượng'", "sản lượng" in e, e)
    check("a cau sach", sach(e), e)
    # b
    e = chuoi("từ đầu năm đến giờ theo line", CTX + " từ tháng 1/2026 đến tháng 10/2026 theo line, nhà máy FAC01")
    check("b ky 01-01..10-13", ky(e) == ytd, (e, ky(e)))
    check("b con 'theo line' va nha may", "theo line" in e and e.endswith(", nhà máy FAC01"), e)
    # c
    e = chuoi("top 5 lỗi 8 tháng gần nhất",
              "top 5 lỗi (defect) nhiều nhất theo symptom từ tháng 1/2026 đến tháng 8/2026, nhà máy FAC01")
    check("c ky 2026-02-14..10-13", ky(e) == ("2026-02-14", "2026-10-13"), (e, ky(e)))
    check("c con 'top 5' va 'theo symptom'", "top 5" in e and "theo symptom" in e, e)
    # d
    for orig, rw, want in (
            ("thế còn từ đầu quý?", CTX + " từ tháng 10/2026 đến tháng 10/2026, nhà máy FAC01", ("2026-10-01", "2026-10-13")),
            ("thế còn từ đầu quý?", CTX + " quý 4/2026, nhà máy FAC01", ("2026-10-01", "2026-10-13")),
            ("year to date please", "production from January 2026 to October 2026, factory FAC01", ytd),
            ("còn 6 tuần gần nhất?", CTX + " từ tháng 9/2026 đến tháng 10/2026, nhà máy FAC01", ("2026-09-02", "2026-10-13")),
            ("từ đầu tháng thì sao", CTX + " tháng 10/2026, nhà máy FAC01", ("2026-10-01", "2026-10-13")),
            ("3 ngày gần nhất", CTX + " tháng 10/2026, nhà máy FAC01", ("2026-10-11", "2026-10-13")),
            ("từ tháng 3 đến nay", CTX + " từ tháng 3/2026 đến tháng 10/2026, nhà máy FAC01", ("2026-03-01", "2026-10-13")),
    ):
        e = chuoi(orig, rw)
        check("d %r -> %s" % (orig, want), ky(e) == want, (e, ky(e)))
        if "đến nay" not in orig:               # "den nay" cua chinh nguoi dung khong phai tu noi treo
            check("d %r cau sach" % orig, sach(e), e)


# ============================================================================ L. lop dau vao
def phan_l():
    ytd = ("2026-01-01", "2026-10-13")
    f = appmod._keep_user_central_time
    # vi / en / ko, co & khong nha may
    for orig, rw, want, fac in (
            ("từ đầu năm", CTX + " từ tháng 1/2026 đến tháng 10/2026", ytd, None),
            ("year to date by line", "production from January 2026 to October 2026 by line, factory FAC01", ytd, ", factory FAC01"),
            ("year to date", "production from January to now", ytd, None),
            ("최근 3개월 생산", "2026년 7월부터 2026년 10월까지 생산, 공장 FAC01", ("2026-07-14", "2026-10-13"), ", 공장 FAC01"),
            ("sau ngày 5/9", "sản lượng từ ngày 5/9/2026 đến nay, nhà máy FAC01", ("2026-09-06", "2026-10-13"), ", nhà máy FAC01"),
            ("thứ 7 tuần trước", "sản lượng ngày 11/10/2026, nhà máy FAC01", ("2026-10-10", "2026-10-10"), ", nhà máy FAC01"),
            ("TỪ ĐẦU NĂM", CTX + " từ tháng 1/2026 đến tháng 10/2026, NHÀ MÁY FAC01", ytd, ", NHÀ MÁY FAC01"),
    ):
        e = f(orig, rw, D)
        check("L1 %r -> %s" % (orig, want), ky(e) == want, (e, ky(e)))
        check("L1 %r cau sach" % orig, sach(e), e)
        if fac:
            check("L1 %r giu nha may cuoi cau" % orig, e.endswith(fac), e)
    # LLM chep dung / doi dang ma CUNG ky -> giu nguyen cau LLM
    for orig, rw in (("từ đầu năm", CTX + " từ đầu năm, nhà máy FAC01"),
                     ("từ đầu năm đến hôm nay", CTX + " từ đầu năm đến hôm nay, nhà máy FAC01"),
                     ("6 tuần gần nhất", CTX + " từ ngày 02/09/2026 đến ngày 13/10/2026, nhà máy FAC01"),
                     ("hôm nay", CTX + " ngày 13/10/2026, nhà máy FAC01"),
                     ("tháng này", CTX + " tháng 10/2026, nhà máy FAC01"),
                     ("올해 누적 생산", "2026년 생산")):
        check("L2 cung ky -> giu cau LLM %r" % rw, f(orig, rw, D) == rw, f(orig, rw, D))
    # LLM bo mat cum thoi gian -> them lai nguyen van
    e = f("6 tuần gần nhất", CTX + ", nhà máy FAC01", D)
    check("L3 bo mat cum -> chen lai", e == CTX + " 6 tuần gần nhất, nhà máy FAC01", e)
    # LLM them cum khac (find uu tien van ra ytd, nhung con thang 8 lac) -> sua
    e = f("từ đầu năm", CTX + " từ đầu năm tháng 8/2026, nhà máy FAC01", D)
    check("L4 them cum khac -> bo cum lac", ky(e) == ytd and "tháng 8" not in e, e)
    # cau goc hai ky -> khong chac, khong sua
    rw = "so sánh sản lượng tháng 10/2026, nhà máy FAC01"
    check("L5 cau goc hai ky -> giu cau LLM", f("so sánh tuần này với tuần trước", rw, D) == rw)
    # khong sua duoc (cat xong cau khong con gi doc ra dung ky) -> cau goc
    orig = "từ đầu năm"
    bad = "từ đầu năm tuần 3"                       # cau LLM co cum hoi lai, cat ra van con 'tuan'?
    e = f(orig, bad, D)
    check("L6 sua that bai -> cau goc hoac ky dung", e == orig or ky(e) == ytd, e)
    # dau vao rac khong lam vo
    for o2, r2 in ((None, None), ("", ""), ("từ đầu năm", ""), ("từ đầu năm", None), (123, "x"), ("từ đầu năm", "x" * 5000)):
        try:
            out = f(o2, r2, D)
            check("L7 rac %r khong vo" % (str(r2)[:20],), out is None or isinstance(out, str), out)
        except Exception as ex:
            check("L7 rac %r khong vo" % (str(r2)[:20],), False, ex)
    # ky tu trang la (NBSP, ZWSP) trong cau LLM, khong dau: ky dung hoac cau goc, khong vo
    NB, ZW = chr(0xA0), chr(0x200B)
    for orig, rw in (("từ đầu năm", CTX + " từ" + NB + "tháng 1/2026 đến tháng 10/2026," + NB + "nhà máy FAC01"),
                     ("từ đầu năm", CTX + " từ tháng 1/2026" + ZW + " đến tháng 10/2026, nhà máy FAC01"),
                     ("tu dau nam", "thong ke san luong tu thang 1/2026 den thang 10/2026, nha may FAC01"),
                     ("từ đầu năm" + NB + "theo line", CTX + " từ tháng 1/2026 đến tháng 10/2026 theo line")):
        e = f(orig, rw, D)
        o = te.find(orig, D)
        check("L9 trang la/khong dau %r -> ky cau goc" % rw[-30:], o is None or ky(e) == (o["from"], o["to"]) or e == orig,
              (o, e, ky(e)))
    # cau dai ~2000 ky tu: khong treo (bo gac khong them regex, chi goi bo doc trung tam)
    import time as _t
    t0 = _t.time()
    e = f("từ đầu năm", (CTX + " tháng 1/2026 ") * 60, D)
    check("L10 cau dai < 3 s", _t.time() - t0 < 3, _t.time() - t0)
    check("L10 cau dai -> ky dung hoac cau goc", ky(e) == ytd or e == "từ đầu năm", e[:80])
    # today mac dinh = gio_vn.hom_nay (khong truyen today)
    from app.dw import gio_vn
    goc = gio_vn.hom_nay
    try:
        gio_vn.hom_nay = lambda: D
        e = appmod._keep_user_central_time("từ đầu năm", CTX + " từ tháng 1/2026 đến tháng 10/2026")
        check("L8 today mac dinh = hom nay VN", ky(e) == ytd, e)
    finally:
        gio_vn.hom_nay = goc


# ============================================================================ E-F. khong dung
def phan_ef():
    for orig, rw in (("tháng 7 và tháng 8/2026 gộp lại", CTX + " từ tháng 7/2026 đến tháng 8/2026, nhà máy FAC01"),
                     ("thế còn từ đầu năm?", CTX + " từ đầu năm, nhà máy FAC01"),
                     ("thế còn tháng 3?", CTX + " tháng 3/2025, nhà máy FAC01"),
                     ("thế còn quý 2?", CTX + " quý 2/2026, nhà máy FAC01"),
                     ("chia theo line thì sao?", CTX + " tháng 8/2026 theo line, nhà máy FAC01")):
        # chi xet bo gac moi: "chia theo line" (khong ky) thi _keep_user_time cu da bo cum thang tu bia
        e = appmod._keep_user_central_time(orig, rw, D)
        check("E/F khong dung %r" % orig, e == rw, e)


# ============================================================================ G. prompt
class FakeCache:
    def __init__(self):
        self.store = {}

    async def get(self, k):
        return self.store.get(k)

    async def set(self, k, v, ttl=None):
        self.store[k] = v

    async def delete(self, k):
        self.store.pop(k, None)


def phan_g():
    sent = []

    async def fake_chat_async(payload, timeout=None):
        sent.append(payload)
        out = {"rewritten": CTX + " từ tháng 1/2026 đến tháng 10/2026, nhà máy FAC01", "is_followup": True,
               "kind": "data_query"}
        return {"choices": [{"message": {"content": json.dumps(out, ensure_ascii=False)}}]}

    RC = redis_cache.cache
    real = (groq_keys.has_keys, groq_keys.chat_async, RC.get, RC.set, query_rewriter.REWRITER_ENABLED)
    fc = FakeCache()
    try:
        groq_keys.has_keys = lambda: True
        groq_keys.chat_async = fake_chat_async
        RC.get, RC.set = fc.get, fc.set
        query_rewriter.REWRITER_ENABLED = True
        ctx = {"factory_code": "FAC01", "last_entity": "production", "last_time_from": "2026-08-01",
               "last_time_to": "2026-08-31"}
        meta = asyncio.run(query_rewriter.rewrite_query("thế còn từ đầu năm thì sao?", ctx, "vi"))
    finally:
        groq_keys.has_keys, groq_keys.chat_async, RC.get, RC.set, query_rewriter.REWRITER_ENABLED = real
    check("G0 goi LLM gia dung 1 lan", len(sent) == 1, len(sent))
    if not sent:
        return
    sysmsg = sent[0]["messages"][0]["content"]
    check("G1 system la SYSTEM_PROMPT", sysmsg == query_rewriter.SYSTEM_PROMPT)
    keep = next((ln for ln in sysmsg.split("\n") if ln.startswith("- KEEP day/week")), "")
    for p in ("'từ đầu năm", "gần nhất'", "'year to date'"):
        check("G2 danh sach giu nguyen co %s" % p, p in keep, keep)
    check("G3 het 'with TODAY'", "with TODAY" not in sysmsg)
    check("G4 SYSTEM_PROMPT <= 7636 byte", len(sysmsg.encode("utf-8")) <= 7636, len(sysmsg.encode("utf-8")))
    ex = sysmsg[sysmsg.index("Examples ("):].split("\n")[1:]
    ex = [ln for ln in ex if ln and not ln.startswith("Return ONLY")]
    check("G5 co >= 8 dong vi du", len(ex) >= 8, len(ex))
    for ln in ex:
        check("G5 dong vi du bat dau \"- '\": %s" % ln[:50], ln.startswith("- '"), ln[:60])
    # khong con vi du nao doi ky tuong doi ra khoang thang
    check("G6 vi du '8 thang gan nhat' giu nguyen van",
          all("từ tháng 1/2026 đến tháng 8/2026" not in ln for ln in ex) and
          any("8 tháng gần nhất' ->" in ln and ln.count("8 tháng gần nhất") == 2 for ln in ex))
    check("G7 vi du 'tinh giup' co nhan cau nguoi dung", any(ln.startswith("- 'tính giúp") for ln in ex))
    loc = query_rewriter.LOCAL_SYSTEM_PROMPT
    check("G8 prompt local <= 996+60 byte", len(loc.encode("utf-8")) <= 1056, len(loc.encode("utf-8")))
    check("G8 prompt local giu 'tu dau nam', 'N thang gan nhat'", "tu dau nam" in loc and "N thang gan nhat" in loc)
    # ket qua LLM qua chuoi bo gac -> ky dung
    rw = (meta or {}).get("rewritten") or ""
    e = chuoi("thế còn từ đầu năm thì sao?", rw)
    check("G9 rewrite_query + bo gac -> 01-01..10-13", ky(e) == ("2026-01-01", "2026-10-13"), (rw, e))
    # app.py goi bo gac ngay sau _keep_user_dates trong /analyze
    src = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()
    a = "effective_input = _keep_user_dates(user_input, effective_input)\n"
    i = src.find(a)
    nxt = src[i + len(a):].lstrip(" ").split("\n", 1)[0] if i >= 0 else ""
    check("G10 /analyze goi _keep_user_central_time ngay sau _keep_user_dates",
          nxt == "effective_input = _keep_user_central_time(user_input, effective_input)", nxt)


# ============================================================================ H. cau eval
def phan_h():
    qs = []

    def walk(n):
        if isinstance(n, dict):
            for k, v in n.items():
                if k == "question" and isinstance(v, str):
                    qs.append(v)
                else:
                    walk(v)
        elif isinstance(n, list):
            for v in n:
                walk(v)

    for fn in sorted(glob.glob(os.path.join(BACKEND, "tests", "eval", "cases_*.yaml"))):
        with open(fn, encoding="utf-8") as fh:
            walk(yaml.safe_load(fh))
    check("H0 doc duoc cau eval", len(qs) > 100, len(qs))
    f = appmod._keep_user_central_time
    n = 0
    for q in qs:
        check("H1 f(q, q) == q: %s" % q[:60], f(q, q, D) == q, f(q, q, D))
        o = te.find(q, D)
        if not (o and te.ky_theo_hom_nay(o["key"])):
            continue
        n += 1
        rw = q.replace(o["text"], "tháng 1/2026", 1)
        e = f(q, rw, D)
        check("H2 khoi phuc ky %s: %s" % (o["key"], q[:60]), ky(e) == (o["from"], o["to"]), (rw, e))
    check("H3 co cau eval theo hom nay de thu (>= 10)", n >= 10, n)


try:
    logging.disable(logging.CRITICAL)
    phan_k()
    phan_abcd()
    phan_l()
    phan_ef()
    phan_g()
    phan_h()
finally:
    logging.disable(logging.NOTSET)
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "HONG", fails, total))
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
