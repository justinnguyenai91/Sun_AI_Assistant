# -*- coding: utf-8 -*-
"""B58 tester vong 1 — do moi du lieu tu kho + chan chat tu neu ngay / so (luat 5).

Nhom:
  K. kho that (chi doc, neu co container sun_dw): SQL hang cua data_freshness + dw_reader chay NGUYEN VAN tren
     sun_core qua psql (PREPARE/EXECUTE), so voi truy van DOC LAP (to_char min/max, comment schema) -> ngay trong
     answer() phai khop; DJVN "dung that tu" = thang cua min(date) DJVN trong kho; sun_reader khong ghi duoc.
  N. nguon hong: DSN that tro cong dong (duong _ket_noi that) / connect treo / fetch treo / loi chua DSN-host-mat
     khau / thieu mot nha may / ban sao None / ranh nam 31/12-01/01 / gio UTC / locale la / danh sach nha may la.
  R. nhan dien theo nhom (vi co dau / khong dau / viet tat, en, ko, nha may 1 / 2공장) + ca am so lieu + chao.
  G. guard dau ra: ngay tuong doi ("den hom qua", "last year", "작년"), nam dinh chu ("June2024", "FY2024");
     ty le thay oan tren 25 cau xa giao.
  A. muc app: CA 3 nhanh chat con lai (gate / rewriter kind=other / hoi-dap khong bang) phai qua guard; cau do moi
     co blocks cho FE.
  E. ca eval C-B58-*: cu phap, khong ngay viet cung trong ky vong, cham offline tren phan hoi that cua app.
  M. dot bien tren BAN CHEP (tempfile.mkdtemp) cua data_freshness.py.
Chay:  python tests/test_b58_tester.py  (tu Backend). Khong Groq / MES / Redis; sun_dw chi doc qua sun_reader.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-b58t"
PW = "Pw!b58t#Bi"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "false",
    "DW_READ_ENABLED": "true", "DW_READ_DSN": "postgresql://sun_reader@kho-b58t.invalid:5432/sun_core",
    "DW_READER_PASSWORD": PW,
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://127.0.0.1:1", "DJVN": "http://127.0.0.1:1"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tok-b58t",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b58t:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in list(ENV) + ["DW_READ_TIMEOUT_S"]}
os.environ.update(ENV)

from app.adapters import dw_reader  # noqa: E402
from app.dw import build_core  # noqa: E402
from app.services import data_freshness as fr  # noqa: E402

VN = dw_reader.VN_TZ
fails = 0
total = 0


def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, ("— " + str(info)[:300]) if info else "")


REAL = {"snap": dw_reader.snapshot_date, "kn": dw_reader._ket_noi, "cto": dw_reader.COMMAND_TIMEOUT_S,
        "connect": dw_reader.asyncpg.connect, "gl": dict(build_core.GO_LIVE_MONTH)}


def restore():
    dw_reader.snapshot_date = REAL["snap"]
    dw_reader._ket_noi = REAL["kn"]
    dw_reader.COMMAND_TIMEOUT_S = REAL["cto"]
    dw_reader.asyncpg.connect = REAL["connect"]
    build_core.GO_LIVE_MONTH.clear()
    build_core.GO_LIVE_MONTH.update(REAL["gl"])
    fr._cache.clear()
    os.environ.update({k: ENV[k] for k in ("DW_READ_ENABLED", "DW_READ_DSN")})
    os.environ.pop("DW_READ_TIMEOUT_S", None)


def ans(facs, loc="vi", now=None, unknown=None):
    fr._cache.clear()
    return asyncio.run(fr.answer(facs, loc, now or datetime.now(VN), unknown=unknown))


def dmy(d):
    return "%02d/%02d/%04d" % (d.day, d.month, d.year)


# ============================================================================ K. kho that (chi doc)
def psql(sql):
    """Chi doc, vai sun_reader. None neu khong co container / docker (bo qua nhom K, khong tinh loi)."""
    try:
        p = subprocess.run(["docker", "exec", "sun_dw", "psql", "-U", "sun_reader", "-d", "sun_core", "-At",
                            "-v", "ON_ERROR_STOP=1", "-c", sql], capture_output=True, text=True, timeout=60)
    except Exception:
        return None
    if p.returncode != 0:
        return None
    return [ln for ln in p.stdout.splitlines() if ln and ln not in ("PREPARE", "DEALLOCATE")]


class Row(dict):
    def __init__(self, names, vals):
        super().__init__(zip(names, vals))
        self._v = vals

    def __getitem__(self, k):
        return self._v[k] if isinstance(k, int) else dict.__getitem__(self, k)


class PsqlConn:
    """Chay NGUYEN VAN cau SQL hang cua ma san pham qua PREPARE p(text) + EXECUTE (tham so $1 nhu asyncpg)."""
    sqls = []

    async def fetch(self, sql, *args):
        PsqlConn.sqls.append(sql)
        assert "'" not in "".join(args)
        lit = ", ".join("'%s'" % a for a in args)
        typ = "(%s)" % ", ".join("text" for _ in args) if args else ""
        out = psql("PREPARE p%s AS %s; EXECUTE p%s;" % (typ, sql, "(%s)" % lit if args else ""))
        if out is None:
            raise RuntimeError("psql loi")
        names = re.findall(r"\bAS\s+(\w+)", sql, re.I)
        rows = []
        for ln in out:
            vals = []
            for v in ln.split("|"):
                vals.append(date.fromisoformat(v) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) else (v or None))
            rows.append(Row(names, vals))
        return rows


@contextlib.asynccontextmanager
async def psql_ket_noi():
    yield PsqlConn()


truth = psql("SELECT factory || '|' || to_char(min(date),'DD/MM/YYYY') || '|' || to_char(max(date),'DD/MM/YYYY') "
             "|| '|' || to_char(min(date),'MM/YYYY') FROM core.facts_daily_output GROUP BY factory ORDER BY 1")
snapc = psql("SELECT obj_description(to_regnamespace('core_tms')::oid,'pg_namespace') || '|' || "
             "obj_description(to_regnamespace('core_djvn')::oid,'pg_namespace')")
if truth is None or snapc is None:
    print("(bo qua nhom K: khong doc duoc sun_dw qua docker exec)")
else:
    span = {ln.split("|")[0]: ln.split("|")[1:] for ln in truth}
    tms_c, djvn_c = snapc[0].split("|")

    def snap_dmy(c):
        m = re.search(r"(\d{4})(\d{2})(\d{2})$", c)
        return ("%s/%s/%s" % (m.group(3), m.group(2), m.group(1)), "%s/%s" % (m.group(2), m.group(1))) if m else None

    priv = psql("SELECT has_table_privilege('core.facts_daily_output','INSERT')::text || "
                "has_table_privilege('core.facts_daily_output','UPDATE')::text || "
                "has_table_privilege('core.facts_daily_output','DELETE')::text || "
                "(SELECT rolsuper::text FROM pg_roles WHERE rolname = current_user)")
    check("K sun_reader khong ghi / khong superuser", priv == ["falsefalsefalsefalse"], priv)
    dw_reader._ket_noi = psql_ket_noi
    try:
        now = datetime.now(VN)
        PsqlConn.sqls = []
        t = ans(["FAC01", "DJVN1"], "vi", now)
        check("K chi chay 2 cau hang (snapshot + span)", set(PsqlConn.sqls) == {dw_reader.SQL_SNAPSHOT, fr.SQL_OUTPUT_SPAN},
              PsqlConn.sqls)
        tms_blk, _, djvn_blk = t.partition("**DJVN**")
        for name, blk, code, comment in (("TMS", tms_blk, "FAC01", tms_c), ("DJVN", djvn_blk, "DJVN1", djvn_c)):
            sd = snap_dmy(comment)
            check("K %s ngay ban sao = comment schema (%s)" % (name, comment), sd is not None and sd[0] in blk, blk)
            first, last, _m = span[code]
            check("K %s tu %s den %s (doc lap)" % (name, first, last), ("từ %s đến %s" % (first, last)) in blk, blk)
            # Thang mo doc lap: ban sao trong thang S, gio >= ban sao -> moi thang < S dong, S con mo.
            check("K %s thang mo = thang ban sao %s" % (name, sd and sd[1]), sd is not None and
                  ("Từ tháng %s (tháng còn mở)" % sd[1]) in blk, blk)
            check("K %s gio HH:MM VN luc hoi" % name, ("%02d:%02d giờ VN" % (now.hour, now.minute)) in blk
                  or ("%02d:%02d giờ VN" % ((now - timedelta(minutes=1)).hour, (now - timedelta(minutes=1)).minute)) in blk, blk)
        check("K DJVN go-live = thang min(date) DJVN trong kho (%s)" % span["DJVN1"][2],
              ("DJVN dùng MES thật từ tháng %s" % span["DJVN1"][2]) in djvn_blk, djvn_blk)
        check("K TMS khong co dong go-live", "MES thật từ" not in tms_blk)
        # moi chuoi ngay trong cau tra loi deu truy duoc ve kho / build_core / gio luc hoi
        allowed = {span["FAC01"][0], span["FAC01"][1], span["DJVN1"][0], span["DJVN1"][1],
                   snap_dmy(tms_c)[0], snap_dmy(djvn_c)[0]}
        allowed_m = {snap_dmy(tms_c)[1], snap_dmy(djvn_c)[1], span["DJVN1"][2]}
        stray = [d for d in re.findall(r"\d{2}/\d{2}/\d{4}", t) if d not in allowed] + \
                [m for m in re.findall(r"(?<![\d/])\d{2}/\d{4}(?![\d/])", t) if m not in allowed_m]
        check("K khong co ngay nao ngoai nguon", stray == [], stray)
        ten = ans(["DJVN1"], "en", now)
        check("K en: chi DJVN, ngay khop", "**TMS**" not in ten and span["DJVN1"][1] in ten and "warehouse" in ten, ten)
        tko = ans(["FAC01"], "ko", now)
        check("K ko: TMS, ngay khop", span["FAC01"][0] in tko and "사본" in tko, tko)
    finally:
        restore()

# ============================================================================ N. nguon hong
NOW = datetime(2026, 10, 6, 14, 5, tzinfo=VN)
LEAK = ("kho-b58t", "5432", PW, "postgresql://", "sun_reader", "sun_dw", "Traceback", "Errno")


def no_leak(t):
    return not any(x in t for x in LEAK)


# N1. duong _ket_noi THAT, DSN tro ten mien .invalid -> loi phan giai ten, khong lo host / mat khau
os.environ["DW_READ_TIMEOUT_S"] = "1"
t0 = time.monotonic()
t = ans(["FAC01", "DJVN1"], "vi", NOW)
dt = time.monotonic() - t0
check("N1 DSN hong (duong that) -> 'Chưa đọc được' ca hai nha may", t.count("Chưa đọc được kho") == 2, t)
check("N1 khong lo DSN / host / mat khau", no_leak(t), t)
check("N1 xong < 8 s (%.1f s)" % dt, dt < 8)
check("N1 loi khong cache", fr._cache == {}, fr._cache)
restore()


# N2. connect treo -> timeout cua _ket_noi, khong treo cau hoi
async def hang_connect(*a, **kw):
    await asyncio.sleep(3600)

dw_reader.asyncpg.connect = hang_connect
os.environ["DW_READ_TIMEOUT_S"] = "0.3"
t0 = time.monotonic()
t = ans(["FAC01"], "vi", NOW)
check("N2 connect treo -> tra loi trong < 4 s, noi khong doc duoc (%.1f s)" % (time.monotonic() - t0),
      time.monotonic() - t0 < 4 and "Chưa đọc được kho" in t, t)
restore()


# N3. fetch span treo (snapshot doc duoc) -> wait_for COMMAND_TIMEOUT_S + 1
class HangConn:
    async def fetch(self, sql, *a):
        await asyncio.sleep(3600)


@contextlib.asynccontextmanager
async def hang_kn():
    try:
        yield HangConn()
    except (asyncio.TimeoutError, TimeoutError):
        raise dw_reader.DwUnavailable("qua thoi gian") from None


async def snap_ok(code):
    return date(2026, 10, 5)

dw_reader.snapshot_date = snap_ok
dw_reader._ket_noi = hang_kn
dw_reader.COMMAND_TIMEOUT_S = 0.2
t0 = time.monotonic()
t = ans(["DJVN1"], "vi", NOW)
check("N3 fetch treo -> < 4 s, khong neu ban sao nua voi (%.1f s)" % (time.monotonic() - t0),
      time.monotonic() - t0 < 4 and "Chưa đọc được kho" in t and "05/10/2026" not in t, t)
restore()


# N4. loi mang thong diep chua DSN / host / mat khau -> cau tra loi chi noi chung
def raiser(exc):
    async def f(code):
        raise exc
    return f

for exc in (dw_reader.DwUnavailable("OSError: connect postgresql://sun_reader:%s@sun_dw:5432 failed" % PW),
            RuntimeError("could not connect kho-b58t:5432 password=%s" % PW), KeyError("sun_dw"),
            asyncio.TimeoutError()):
    dw_reader.snapshot_date = raiser(exc)
    for loc in ("vi", "en", "ko"):
        t = ans(["FAC01", "DJVN1"], loc, NOW)
        check("N4 %s/%s khong lo, noi khong doc duoc" % (type(exc).__name__, loc),
              no_leak(t) and ("Chưa đọc được" in t or "could not read" in t or "읽지 못해" in t), t)
restore()


# N5. thieu mot nha may: DJVN loi, TMS doc duoc -> TMS co ngay, DJVN noi khong doc duoc (khong muon ngay TMS)
class SpanConn:
    data = {"FAC01": (date(2022, 10, 26), date(2026, 10, 5)), "DJVN1": (date(2026, 6, 1), date(2026, 10, 5))}

    async def fetch(self, sql, code):
        f, l = SpanConn.data.get(code, (None, None))
        return [{"first_date": f, "last_date": l}]


@contextlib.asynccontextmanager
async def span_kn():
    yield SpanConn()


async def snap_tms_only(code):
    if code == "DJVN1":
        raise dw_reader.DwUnavailable("x")
    return date(2026, 10, 5)

dw_reader._ket_noi = span_kn
dw_reader.snapshot_date = snap_tms_only
t = ans([], "vi", NOW)
tms_b, _, djvn_b = t.partition("**DJVN**")
check("N5 TMS doc duoc", "05/10/2026" in tms_b and "26/10/2022" in tms_b, tms_b)
check("N5 DJVN loi -> khong muon ngay TMS", "Chưa đọc được" in djvn_b and "26/10/2022" not in djvn_b
      and "05/10/2026" not in djvn_b, djvn_b)
check("N5 DJVN loi van giu moc go-live tu build_core", "06/2026" in djvn_b, djvn_b)


# N6. ranh nam: ban sao 31/12/2026, gio 01/01/2027 00:10 VN -> thang mo 12/2026; ban sao 01/01/2027 -> 01/2027
async def snap_v(v):
    async def f(code):
        return v
    return f

for snap, now, want in ((date(2026, 12, 31), datetime(2027, 1, 1, 0, 10, tzinfo=VN), "12/2026"),
                        (date(2027, 1, 1), datetime(2027, 1, 1, 0, 10, tzinfo=VN), "01/2027"),
                        (date(2026, 12, 31), datetime(2026, 12, 31, 17, 10, tzinfo=timezone.utc), "12/2026"),
                        (date(2026, 11, 30), datetime(2027, 1, 2, 9, 0, tzinfo=VN), "11/2026"),
                        (date(2027, 2, 1), datetime(2027, 1, 20, 9, 0, tzinfo=VN), "01/2027")):
    dw_reader.snapshot_date = asyncio.run(snap_v(snap))
    t = ans(["FAC01"], "vi", now)
    check("N6 ban sao %s gio %s -> thang mo %s" % (snap, now.isoformat(), want),
          ("Từ tháng %s (tháng còn mở)" % want) in t, t)
dw_reader.snapshot_date = asyncio.run(snap_v(date(2026, 12, 31)))
t = ans(["FAC01"], "vi", datetime(2026, 12, 31, 17, 30, tzinfo=timezone.utc))
check("N6 17:30 UTC 31/12 -> 00:30 giờ VN", "00:30 giờ VN" in t, t)
t = ans(["FAC01"], "vi", datetime(2026, 12, 31, 23, 59))
check("N6 gio tran (khong mui) coi la gio VN", "23:59 giờ VN" in t, t)

# N7. ban sao None / span None / danh sach nha may la / locale la
dw_reader.snapshot_date = asyncio.run(snap_v(None))
SpanConn.data = {}
t = ans(["XYZ", None, ""], "vi", NOW)
check("N7 nha may la -> ca TMS va DJVN", "**TMS**" in t and "**DJVN**" in t, t)
check("N7 ban sao None + span None -> noi ro, khong ngay kho", "Chưa đọc được ngày bản sao" in t and
      "chưa có dòng sản lượng" in t and not re.search(r"\d{2}/\d{2}/\d{4}", t), t)
check("N7 ban sao None -> moi cau hoi MES (khong bịa thang mo)", "tháng còn mở" not in t and "Mọi câu hỏi" in t, t)
for loc, mark in (("ko-KR", "사본"), ("EN-us", "snapshot"), ("ja", "snapshot"), (None, "bản sao"), (123, "bản sao")):  # BAI56 C24L: khong phai chuoi -> vi
    t = ans(["FAC01"], loc, NOW)
    check("N7 locale %r -> %s" % (loc, mark), mark in t, t)
os.environ["DW_READ_ENABLED"] = "0"
t = ans(["FAC01"], "en", NOW)
check("N7 kho tat en: noi thang, khong ngay kho", "switched off" in t and not re.search(r"\d{2}/\d{2}/\d{4}", t), t)
restore()

# ============================================================================ R. nhan dien theo nhom
POS = {
    "vi_dau": ["số liệu cập nhật đến ngày nào?", "dữ liệu mới nhất ngày nào", "Sun có số liệu từ tháng nào?",
               "dữ liệu có từ bao giờ", "số liệu tới ngày nào", "số liệu Sun lấy đến lúc nào"],
    "vi_khong_dau": ["du lieu den ngay nao vay", "so lieu cap nhat lan cuoi khi nao", "dl moi nhat ngay nao"],
    "en": ["TMS data up to when?", "how recent is the data?", "when does the data start?", "data last refreshed?"],
    "ko": ["데이터 최신 날짜", "자료는 언제부터 있나요", "DJVN 데이터 몇 월부터"],
}
for grp, qs in POS.items():
    for q in qs:
        check("R+ %s %r" % (grp, q), fr.is_freshness_question(q))
FAC = {"số liệu nhà máy 1 đến ngày nào": (["FAC01", "DJVN1"], "1"), "2공장 데이터 언제까지": (["FAC01", "DJVN1"], "2"),
       "dữ liệu DJVN có từ khi nào": (["DJVN1"], None), "TMS data up to when?": (["FAC01"], None),
       "data cua tms va djvn den ngay nao": (["FAC01", "DJVN1"], None)}
for q, want in FAC.items():
    check("R nha may %r" % q, fr.factories_in(q) == want, fr.factories_in(q))
NEG = ["sản lượng đến ngày 15", "tồn kho cập nhật đến hôm nay chưa", "sản lượng cập nhật đến ngày nào",
       "OEE đến ngày nào", "số liệu sản lượng mới nhất", "dữ liệu lỗi DJVN cập nhật khi nào", "sl moi nhat ngay nao",
       "dữ liệu dừng máy đến ngày nào", "số liệu tháng 9 đến ngày nào", "số liệu từ ngày 1/9 đến nay",
       "khoảng thời gian nào sản lượng cao nhất", "phạm vi lỗi của line CA01", "dữ liệu cập nhật đến ngày 3/10 chưa",
       "dữ liệu nhập kho đến ngày nào", "dữ liệu PO đến ngày nào", "lệnh sản xuất cập nhật đến ngày nào",
       "생산량 언제까지", "불량 데이터 언제부터", "data from 2025?", "Hi", "xin chào", "안녕", "hello Sun",
       "cảm ơn nhé", "Sun làm được gì?", "dữ liệu tồn kho đến ngày nào", "DỮ LIỆU SẢN LƯỢNG ĐẾN NGÀY NÀO"]
for q in NEG:
    check("R- %r -> luong thuong" % q, not fr.is_freshness_question(q))

# ============================================================================ G. guard dau ra
# Cau chat ma LLM tu neu NGAY / PHAM VI du lieu (luat 5) — phai thay.
MUST = ["Dữ liệu được cập nhật đến hôm qua.", "Số liệu cập nhật đến tháng trước.", "Kiến thức của mình đến năm ngoái.",
        "I was trained on data up to last year.", "데이터는 작년까지입니다.", "데이터는 어제까지 업데이트되었습니다.",
        "Data is available through June2024.", "My knowledge cutoff is FY2024.",
        # da co tu coder — giu lam hoi quy
        "Dữ liệu cập nhật đến tháng 6/2024.", "Data covers May 2024", "Tôi có dữ liệu đến tháng Mười Hai."]
for s in MUST:
    check("G thay %r" % s, fr.guard_chat_reply(s, "vi") == fr._FIXED["vi"], fr._has_unsourced_fact(s))
OK25 = [
    "Xin chào! Mình là Sun, trợ lý MES. Mình có thể giúp gì cho bạn?", "Chào bạn, rất vui được hỗ trợ bạn hôm nay!",
    "Không có gì, chúc bạn một ngày làm việc hiệu quả!", "Cảm ơn bạn! Nếu cần gì cứ hỏi mình nhé.",
    "Hello! I'm Sun, your MES assistant. How can I help?", "You're welcome! Have a great day.",
    "안녕하세요! 저는 MES 도우미 Sun입니다. 무엇을 도와드릴까요?", "감사합니다! 좋은 하루 되세요.",
    "Mình là Sun — trợ lý AI cho hệ thống MES của Dongjin, hỗ trợ hai nhà máy TMS và DJVN.",
    "Mình có thể giúp bạn tra cứu sản lượng, OEE, tồn kho, lỗi và kế hoạch sản xuất của TMS và DJVN.",
    "Sun có thể:\n- Xem sản lượng theo line\n- Xem OEE\n- Xem tồn kho",
    "Sun có thể:\n1. Xem sản lượng theo line\n2. Xem OEE\n3. Xem tồn kho",
    "OEE (Overall Equipment Effectiveness) là chỉ số đo hiệu suất thiết bị tổng thể.",
    "MES là hệ thống điều hành sản xuất, kết nối kế hoạch với xưởng.",
    "Chào buổi sáng! Bạn cần xem số liệu nhà máy nào?", "Tạm biệt, hẹn gặp lại bạn!",
    "Bạn hỏi kèm nhà máy (TMS/DJVN) và mốc thời gian giúp mình nhé.", "Dạ, mình hiểu rồi. Bạn muốn xem gì tiếp?",
    "Mình không chắc câu đó, bạn nói rõ hơn được không?", "Rất tiếc, mình chỉ hỗ trợ câu hỏi về MES thôi.",
    "Xin chào 👋 Mình là **Sun**.", "Good morning! Ask me about production at TMS or DJVN.",
    "Chúc bạn năm mới vui vẻ!", "Hôm nay bạn thế nào? Mình sẵn sàng giúp bạn.",
    "Bạn có thể hỏi 'sản lượng hôm nay theo line'."]
oan = [s for s in OK25 if fr.guard_chat_reply(s, "vi") != s]
print("(guard thay oan %d/%d cau xa giao: %s)" % (len(oan), len(OK25), [s[:30] for s in oan]))
check("G thay oan <= 3/25", len(oan) <= 3, oan)
for s in ("Chúc bạn năm mới vui vẻ!", "Hôm nay bạn thế nào? Mình sẵn sàng giúp bạn.",
          "Bạn có thể hỏi 'sản lượng hôm nay theo line'.", "Line TMS-023-0001 và FAC01_CLOUD thuộc TMS."):
    check("G giu %r" % s, fr.guard_chat_reply(s, "vi") == s)
for v in (None, "", "   ", 123, ["2024"]):
    check("G dau vao la %r tra nguyen" % (v,), fr.guard_chat_reply(v, "vi") == v)

# ============================================================================ A. muc app
from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.ai import llm_router  # noqa: E402
from app.planner import tool_selector  # noqa: E402


class Ctx:
    ctx = {}

    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        SAVED_MSG.append(kw)

    async def get_context(self, session_id):
        return dict(Ctx.ctx)

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


ROUTE, SAVED_MSG = [], []
BIA = "Chào bạn! Dữ liệu được cập nhật đến tháng 6/2024."


def fake_route(messages, *a, **kw):
    ROUTE.append(messages)
    return BIA


async def fake_record(**kw):
    return None


TS_REAL = (tool_selector.ENABLED, tool_selector.select)
APP_REAL = {"ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm}
client = TestClient(appmod.app, raise_server_exceptions=False)


def ask(text, locale="vi"):
    ROUTE.clear()
    SAVED_MSG.clear()
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", "locale": locale, "session_id": "b58t"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


RESP = {}
appmod.context_manager = Ctx()
history.record_exchange = fake_record
llm_router.route_llm = fake_route
try:
    # A1 (GS E682(1)(a)): the weak-signal gate path this case pinned was removed with approval (E312/1B.5,
    # selector off is not the prod configuration). Real path now: selector on, a fake ticket equal to the one
    # the real selector returned for this question (DO s2-b58-e682-do-1911: hoi_lai, thieu chu_de, frame
    # "hôm nay"). The turn asks back for the topic without any answer LLM call, so no date can be invented.
    import _fake_selector as fs  # noqa: E402
    from app.ai import groq_keys as _gk  # noqa: E402
    _gk_real = (_gk.chat_async, _gk.has_keys)
    _a1_ticket = {
        "loai_cau": "hoi_lai", "cong_cu": "", "chi_so": [], "y_dinh": "", "nha_may": "", "nha_may_nguyen_van": "",
        "thoi_gian": {"kieu": "ky_lich", "nguyen_van": "hôm nay", "don_vi": "ngay", "vi_tri": "nay"},
        "doi_tuong": [], "pham_vi": [], "chia_theo": [], "tham_chieu": "khong", "thieu": ["chu_de"],
        "chua_hieu": [{"nguyen_van": "số liệu", "loai": "khac"}]}
    tool_selector.ENABLED = True
    fs.CALLS.clear()
    fs.install(lambda q: _a1_ticket if q.strip() == "số liệu đến hôm nay chưa" else None)
    code, body = ask("số liệu đến hôm nay chưa")
    it = body.get("intent") or {}
    check("A1 real path: one selector call, ticket hoi_lai -> clarify",
          len(fs.CALLS) == 1 and it.get("intent") == "clarify", (len(fs.CALLS), it))
    check("A1 real path: asks for the topic, not the period", it.get("source") != "period", it)
    check("A1 real path: no answer LLM call, invented 6/2024 cannot appear",
          len(ROUTE) == 0 and "6/2024" not in (body.get("chat_text") or ""), (len(ROUTE), body.get("chat_text")))
    check("A1 lich su khong luu ngay bia", not any("6/2024" in str(m.get("content")) for m in SAVED_MSG), SAVED_MSG)
    _gk.chat_async, _gk.has_keys = _gk_real
    tool_selector.ENABLED, tool_selector.select = TS_REAL
    # A2. tool_selector xep "chat" (kind=other) — cung roi vao gate / rewriter
    tool_selector.ENABLED = True

    async def sel_chat(*a, **kw):
        return {"kind": "chat"}
    tool_selector.select = sel_chat
    code, body = ask("cảm ơn nhé, hôm nay vậy là đủ")
    check("A2 kind=other: LLM bia 6/2024 phai bi thay", body.get("chat_text") == fr._FIXED["vi"],
          ((body.get("intent") or {}).get("source"), body.get("chat_text")))

    # A3. hoi-dap ve bang vua xem nhung KHONG co bang (Redis tat) -> _chat_via_llm (~1610)
    async def sel_about(*a, **kw):
        return {"kind": "about_result"}
    tool_selector.select = sel_about
    code, body = ask("vì sao hôm nay vậy?")
    check("A3 hoi-dap khong bang: LLM bia 6/2024 phai bi thay",
          len(ROUTE) >= 1 and body.get("chat_text") == fr._FIXED["vi"],
          ((body.get("intent") or {}).get("source"), len(ROUTE), body.get("chat_text")))
    tool_selector.ENABLED, tool_selector.select = TS_REAL

    # A4. cau do moi: blocks cho FE, khong goi LLM, kho tat / bat
    os.environ["DW_READ_ENABLED"] = "false"
    for q, loc in (("số liệu đến ngày nào?", "vi"), ("What is the latest date in the data?", "en"),
                   ("데이터 언제까지 있어요?", "vi")):
        code, body = ask(q, loc)
        RESP[q] = body
        blocks = body.get("blocks") or []
        check("A4 %r: data_freshness, 0 LLM, co blocks text" % q,
              (body.get("intent") or {}).get("intent") == "data_freshness" and ROUTE == []
              and any(b.get("type") == "text" and b.get("content") == body.get("chat_text") for b in blocks),
              (body.get("intent"), len(ROUTE), [b.get("type") for b in blocks]))
    os.environ["DW_READ_ENABLED"] = "true"
    dw_reader._ket_noi = span_kn
    dw_reader.snapshot_date = asyncio.run(snap_v(date(2026, 10, 5)))
    SpanConn.data = {"FAC01": (date(2022, 10, 26), date(2026, 10, 5)), "DJVN1": (date(2026, 6, 1), date(2026, 10, 5))}
    fr._cache.clear()
    code, body = ask("dữ liệu cập nhật lần cuối khi nào?")
    RESP["bat"] = body
    check("A4 kho bat qua app: ngay tu kho", "05/10/2026" in (body.get("chat_text") or ""), body.get("chat_text"))
    code, body = ask("Sản lượng TMS cập nhật đến ngày nào?")
    check("A4 ca am qua app: khong phai data_freshness",
          (body.get("intent") or {}).get("intent") != "data_freshness", body.get("intent"))
finally:
    tool_selector.ENABLED, tool_selector.select = TS_REAL
    appmod.context_manager = APP_REAL["ctx"]
    history.record_exchange = APP_REAL["record"]
    llm_router.route_llm = APP_REAL["route"]
    restore()

# ============================================================================ E. ca eval C-B58-*
try:
    import yaml
    sys.path.insert(0, os.path.join(HERE, "eval"))
    from run_eval import score_resp
    cases = yaml.safe_load(open(os.path.join(HERE, "eval", "cases_c.yaml"), encoding="utf-8"))["cases"]
    ids = [c.get("id") for c in cases]
    check("E id duy nhat trong cases_c", len(ids) == len(set(ids)), ids)
    b58 = {c["id"]: c for c in cases if str(c.get("id", "")).startswith("C-B58")}
    check("E du 4 ca C-B58 (VI/EN/KO/HI)", set(b58) == {"C-B58-VI", "C-B58-EN", "C-B58-KO", "C-B58-HI"}, list(b58))
    for cid, c in b58.items():
        exp = dict(c.get("expect") or {})
        exp.pop("text_not_contains", None)
        check("E %s ky vong khong viet cung ngay / nam" % cid, not re.search(r"(19|20)\d{2}|\d{1,2}/\d", json.dumps(exp)),
              exp)
    for cid, q in (("C-B58-VI", "số liệu đến ngày nào?"), ("C-B58-EN", "What is the latest date in the data?"),
                   ("C-B58-KO", "데이터 언제까지 있어요?")):
        if q in RESP and cid in b58:
            errs = score_resp(b58[cid], RESP[q])
            check("E %s cham offline tren phan hoi that (kho tat): 0 loi" % cid, errs == [], errs)
    if "C-B58-VI" in b58 and "bat" in RESP:
        errs = score_resp(b58["C-B58-VI"], RESP["bat"])
        check("E C-B58-VI cham offline (kho bat)", errs == [], errs)
except Exception as e:  # noqa: BLE001
    check("E doc / cham cases_c.yaml", False, "%s: %s" % (type(e).__name__, e))

# ============================================================================ M. dot bien tren ban chep mkdtemp
SRC = open(os.path.join(BACKEND, "app", "services", "data_freshness.py"), encoding="utf-8").read()
tmpdir = tempfile.mkdtemp(prefix="b58t_")
try:
    def load(src, n):
        p = os.path.join(tmpdir, "df_mut_%d.py" % n)
        with open(p, "w", encoding="utf-8") as f:
            f.write(src)
        spec = importlib.util.spec_from_file_location("df_mut_%d" % n, p)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m

    async def snap5(code):
        return date(2026, 10, 5)

    def probe_answer(m, want_in=(), want_out=(), now=NOW, loc="vi"):
        dw_reader._ket_noi = span_kn
        dw_reader.snapshot_date = snap5
        SpanConn.data = {"FAC01": (date(2022, 10, 26), date(2026, 10, 5)), "DJVN1": (date(2026, 6, 1), date(2026, 10, 5))}
        m._cache.clear()
        try:
            t = asyncio.run(m.answer(["FAC01", "DJVN1"], loc, now))
        finally:
            restore()
        return all(x in t for x in want_in) and not any(x in t for x in want_out)

    MUTS = [
        ("bo kiem chu so trong cau hoi", 'if re.search(r"\\d", rest):\n        return False', "if False:\n        return False",
         lambda m: not m.is_freshness_question("số liệu tháng 9 đến ngày nào")),
        # BAI56 v4 ("cau nguoi dung doc chi dung o khung_tra_loi"): cau data_freshness chuyen sang ktl.cau("df_*", ...) nen
        # dot bien doi theo dang goi moi; y nghia dot bien khong doi
        ("dao first/last", 'cau("df_span", a=_d(first), b=_d(last))', 'cau("df_span", a=_d(last), b=_d(first))',
         lambda m: probe_answer(m, ["từ 26/10/2022 đến 05/10/2026"])),
        ("bo doi mui gio", "now_vn = now_vn.astimezone(dw_reader.VN_TZ)", "pass",
         lambda m: probe_answer(m, ["00:30 giờ VN"], now=datetime(2026, 12, 31, 17, 30, tzinfo=timezone.utc))),
        ("bo nam trong guard", '("nam", _OUT_YEAR, bare)', '("nam", re.compile("(?!x)x"), bare)',
         lambda m: m._has_unsourced_fact("Data covers May 2024") == "nam"),
        ("guard khong bo ma truoc", "bare = _CODE_TOKEN.sub(\" \", t)", "bare = t",
         lambda m: m.guard_chat_reply("Line TMS-023-0001 thuộc FAC01.", "vi") == "Line TMS-023-0001 thuộc FAC01."),
        ("thang mo lay thang hien tai", 'return "%02d/%04d" % (m, y)', 'return "%02d/%04d" % (now_d.month, now_d.year)',
         lambda m: _probe_snap_old(m)),
        ("loi lo thong diep", (('type(e).__name__)\n        return {"error": True}',
                                'type(e).__name__)\n        return {"error": True, "msg": str(e)}'),
                               ('lines.append(cau("df_err"))', 'lines.append(cau("df_err") + str(info.get("msg", "")))')),
         None, lambda m: _probe_err(m)),
    ]

    def _probe_snap_old(m):
        async def s(code):
            return date(2026, 9, 30)
        dw_reader._ket_noi = span_kn
        dw_reader.snapshot_date = s
        m._cache.clear()
        try:
            t = asyncio.run(m.answer(["FAC01"], "vi", NOW))
        finally:
            restore()
        return "Từ tháng 09/2026 (tháng còn mở)" in t

    def _probe_err(m):
        async def s(code):
            raise RuntimeError("postgresql://sun_reader:%s@sun_dw:5432" % PW)
        dw_reader.snapshot_date = s
        m._cache.clear()
        try:
            t = asyncio.run(m.answer(["FAC01"], "vi", NOW))
        finally:
            restore()
        return no_leak(t)

    base = load(SRC, 0)
    for i, (name, old, new, probe) in enumerate(MUTS, 1):
        check("M ban goc qua dau do '%s'" % name, probe(base))
        pairs = old if isinstance(old, tuple) else ((old, new),)
        if not all(o in SRC for o, _n in pairs):
            check("M dot bien '%s' ap duoc (chuoi goc con)" % name, False)
            continue
        msrc = SRC
        for o, n in pairs:
            msrc = msrc.replace(o, n, 1)
        mut = load(msrc, i)
        check("M dot bien '%s' bi bat" % name, not probe(mut))
finally:
    restore()
    shutil.rmtree(tmpdir, ignore_errors=True)
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v

print("%d/%d ca dung" % (total - fails, total))
print("DAT — 0 loi" if fails == 0 else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
