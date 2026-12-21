# -*- coding: utf-8 -*-
"""B09d3 — ca pha doc lap cua tester (vong 1).

(L) Kho THAT (docker exec sun_dw, sun_reader, chi doc), di TRON execute() (khong goi _load_dw truc tiep):
    - K11..K15 + 5 thang khac (TMS may 2024-09 co doan am, TMS line 2025-10 co doan > 24 gio, TMS may 2026-06,
      TMS line 2026-06, DJVN may 2026-08): moi may / moi line so voi SQL DOC LAP doc bang GOC core.fact_loss_time
      (khong phai facts_daily_loss) -> loss_count, loss_minutes, work_minutes, availability_pct tung dong.
    - Ma may trung trong dim_equipment (TMS-030-0001, 0404FS02-079-0001, 0605GB03-085-0001) khong nhan doi phut.
    - Duong API that su: TMS may 2026-05 (kho thieu), TMS 2025-11..2026-01 (lich thieu 2025-12), DJVN dung line,
      TMS may 2023-05 (chi co doan khong hop le).
    - Dot bien SQL (bo scope / bo is_valid / bo tung DISTINCT ON) chay tren kho that qua execute -> so phai khac.
(R) Hoi quy `cnt[k] += r.get("count", 1)`: nap oee_service.py cua 7652d91 (git show -> thu muc mkdtemp) va so
    _view_loss_line / _view_loss_machine cu va moi tren 300 bo du lieu dang API ngau nhien (khong co "count").
(F) Kho gia: lich am, count Decimal, nhom theo date / rong, cau tieng Anh / Han, kho tra ca hai scope (khong cong),
    ghi chu VN/EN so doan loai > 0 (bad_rows tu nhom co ca dong hop le).
Khong goi MES / Groq that (mes_gateway.request gia). Khong ghi gi ngoai thu muc mkdtemp cua chinh test.
"""
import contextlib
import asyncio
import importlib.util
import io
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from decimal import Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

ENV_KEYS = ("DW_READ_ENABLED", "DW_READ_DSN", "DW_READER_PASSWORD", "DW_READ_TIMEOUT_S", "MES_FACTORY_BASE_URLS",
            "MES_FACTORY_DEFAULT_PARAMS", "EXTERNAL_API_BASE_URL", "EXTERNAL_API_PREFIX", "EXTERNAL_API_TOKEN",
            "MES_API_TOKEN")
SAVED = {k: os.environ.get(k) for k in ENV_KEYS}
BASES = {"TMS": "http://172.17.0.1:19083", "FAC01_PROD": "http://172.17.0.1:19083",
         "DJVN": "http://172.17.0.1:19084", "DJVN1_PROD": "http://172.17.0.1:19084",
         "FAC01": "http://113.test:9082", "DJVN1": "http://113.test:9082"}


from _khai_auth import chay_khai, ctx_tu_auth, hai_ca_v5  # noqa: E402 — BAI 54 v5: khai nguoi hoi TUONG MINH, khong doc frame


def env():
    os.environ["DW_READ_ENABLED"] = "true"
    os.environ["DW_READ_DSN"] = "postgresql://sun_reader@sun_dw:5432/sun_core"
    os.environ["DW_READER_PASSWORD"] = "Pw!tester-b09d3"
    os.environ.pop("DW_READ_TIMEOUT_S", None)
    os.environ.pop("MES_FACTORY_DEFAULT_PARAMS", None)
    os.environ["EXTERNAL_API_TOKEN"] = "svc-token-tester-b09d3"
    os.environ.pop("MES_API_TOKEN", None)
    os.environ["MES_FACTORY_BASE_URLS"] = json.dumps(BASES)
    os.environ["EXTERNAL_API_BASE_URL"] = "http://khong-duoc-dung:1"
    os.environ["EXTERNAL_API_PREFIX"] = "/api/rest/v1"


env()

from app.adapters import data_notes, dw_reader, mes_gateway  # noqa: E402
from app.adapters import oee_service as oe  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402

fails = 0
total = 0
TOKEN = "tokTester-B09d3-77ff"


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


class Mes:
    def __init__(self):
        self.reset()

    def reset(self, check_code=200):
        self.check_code = check_code
        self.checks = []
        self.fetches = []

    async def request(self, method, url, *, params=None, headers=None, timeout=60, retries=3, cacheable=True, **kw):
        if url.endswith(ss.TOKEN_CHECK_PATH) and (params or {}).get("size") == 1:
            self.checks.append(url)
            body = json.dumps({"data": [{"material": {"code": "M1"}, "currentQty": 1}]}
                              if self.check_code == 200 else {"statusCode": "x"})
            return mes_gateway.CachedResponse(self.check_code, body)
        self.fetches.append(url)
        return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


MES = Mes()
REAL = {"request": mes_gateway.request, "_run": dw_reader._run}


def plan(view, gb, factory, frm, to, raw=None, token=TOKEN):
    p = {"filters": {"factoryCode": factory, "from": frm, "to": to}, "fixed_params": {"view": view},
         "group_by": gb, "raw_query": raw if raw is not None else ("dừng máy" if view == "loss_machine"
                                                                   else "dừng line")}
    if token is not None:
        p["auth"] = {"mes_token": token}
    return p


def execute(p, check_code=200):
    ss._token_cache.clear()
    oe._service = None
    MES.reset(check_code)
    data_notes.begin()
    try:
        rows = chay_khai(oe.OeeService().execute(p), token=TOKEN)
    except Exception as e:  # noqa: BLE001
        rows = e
    return rows, data_notes.snapshot()["notes"]


# ---------------------------------------------------------------- kho that
def psql(sql):
    r = subprocess.run(["docker", "exec", "-i", "sun_dw", "psql", "-U", "sun_reader", "-d", "sun_core", "-At",
                        "-v", "ON_ERROR_STOP=1"], input=sql, capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError("psql: %s" % r.stderr.strip()[:200])
    return r.stdout.strip()


def lit(sql, args):
    for i in range(len(args), 0, -1):
        sql = sql.replace("$%d" % i, "'%s'" % str(args[i - 1]).replace("'", "''"))
    return sql


SUBST = {}  # cau hang so -> cau dot bien (chay tren kho that thay cho cau goc)
SQL_SEEN = []


async def live_run(*queries):
    out = []
    for sql, args in queries:
        if sql not in dw_reader.ALL_SQL:
            raise dw_reader.DwUnavailable("cau SQL khong nam trong danh sach hang so")
        SQL_SEEN.append(sql)
        real = SUBST.get(sql, sql)
        if sql == dw_reader.SQL_SNAPSHOT:
            out.append([(psql(lit(real, args)),)])
        else:
            out.append(json.loads(psql("SELECT coalesce(json_agg(x), '[]') FROM (%s) x" % lit(real, args))))
    return out


def indep_machine(fac, frm, to):
    """Doc lap: bang GOC fact_loss_time (scope machine, is_valid) theo may + lich hop le theo cong doan cua dong
    dung (process_code cua chinh bang goc). -> {equipment: (count, minutes, work)}."""
    q = ("WITH l AS (SELECT equipment_code eq, min(process_code) pc, count(*) n, sum(minutes) m "
         "FROM core.fact_loss_time WHERE factory = '%s' AND scope = 'machine' AND is_valid IS TRUE "
         "AND date >= '%s' AND date <= '%s' GROUP BY equipment_code), "
         "c AS (SELECT process_code pc, sum(minutes) w FROM core.fact_work_calendar WHERE factory = '%s' "
         "AND is_valid IS TRUE AND date >= '%s' AND date <= '%s' GROUP BY process_code) "
         "SELECT coalesce(l.eq, '<null>') || '|' || l.n || '|' || l.m || '|' || coalesce(c.w, 0) "
         "FROM l LEFT JOIN c ON c.pc = l.pc" % (fac, frm, to, fac, frm, to))
    out = {}
    for line in psql(q).splitlines():
        eq, n, m, w = line.split("|")
        out[None if eq == "<null>" else eq] = (int(n), float(m), float(w))
    return out


def indep_line(fac, frm, to):
    """Doc lap: dung line tu fact_loss_time scope production theo line; gio lam = tong theo (ngay, ca) cua MAX
    cac cong doan trong line. -> {line: (count, minutes, work)}."""
    q = ("WITH l AS (SELECT line_code ln, count(*) n, sum(minutes) m FROM core.fact_loss_time "
         "WHERE factory = '%s' AND scope = 'production' AND is_valid IS TRUE AND date >= '%s' AND date <= '%s' "
         "GROUP BY line_code), "
         "c AS (SELECT line_code ln, process_code pc, date d, upper(trim(split_part(shift, '(', 1))) sh, "
         "sum(minutes) m FROM core.fact_work_calendar WHERE factory = '%s' AND is_valid IS TRUE "
         "AND process_code IS NOT NULL AND line_code IS NOT NULL AND date >= '%s' AND date <= '%s' "
         "GROUP BY 1, 2, 3, 4), "
         "w AS (SELECT ln, sum(mx) w FROM (SELECT ln, d, sh, max(m) mx FROM c GROUP BY 1, 2, 3) x GROUP BY ln) "
         "SELECT coalesce(l.ln, '?') || '|' || l.n || '|' || l.m || '|' || coalesce(w.w, 0) "
         "FROM l LEFT JOIN w ON w.ln = l.ln" % (fac, frm, to, fac, frm, to))
    out = {}
    for line in psql(q).splitlines():
        ln, n, m, w = line.split("|")
        out[ln] = (int(n), float(m), float(w))
    return out


def av(w, l):
    return round((w - l) / w * 100, 2) if w else None


LIVE = (  # (ma, routing, ma kho, from, to, view, so doan, phut) — so doan / phut: kho-du-lieu-MES.md hoac SQL goc
    ("K11", "TMS", "FAC01", "2026-08-01", "2026-08-31", "loss_machine", 127, 11901.07),
    ("K12", "TMS", "FAC01", "2026-08-01", "2026-08-31", "loss_line", 157, 2970.0),
    ("K13", "TMS", "FAC01", "2026-07-01", "2026-07-31", "loss_machine", 174, 11930.35),
    ("K14", "TMS", "FAC01", "2026-07-01", "2026-07-31", "loss_line", 235, 3787.0),
    ("K15", "DJVN", "DJVN1", "2026-07-01", "2026-07-31", "loss_machine", 28, 3294.07),
    ("TMS may 2024-09 (17 doan am)", "TMS", "FAC01", "2024-09-01", "2024-09-30", "loss_machine", 270, 14570.70),
    ("TMS line 2025-10 (1 doan > 24h)", "TMS", "FAC01", "2025-10-01", "2025-10-31", "loss_line", 32, 964.92),
    ("TMS may 2026-06", "TMS", "FAC01", "2026-06-01", "2026-06-30", "loss_machine", 143, 8277.98),
    ("TMS line 2026-06", "TMS", "FAC01", "2026-06-01", "2026-06-30", "loss_line", 170, 2841.0),
    ("DJVN may 2026-08", "DJVN", "DJVN1", "2026-08-01", "2026-08-31", "loss_machine", 16, 1261.40),
)
DUP_EQ = ("TMS-030-0001", "0404FS02-079-0001", "0605GB03-085-0001")


def case_live():
    try:
        ok = psql("SELECT 1") == "1"
    except Exception as e:  # noqa: BLE001
        print("BO QUA (L) kho that: %s" % str(e)[:120])
        return
    if not ok:
        return
    dw_reader._run = live_run
    try:
        for code, fac, kfac, frm, to, view, n, m in LIVE:
            gb = "equipment" if view == "loss_machine" else "line"
            p = plan(view, gb, fac, frm, to)
            rows, notes = execute(p)
            if not isinstance(rows, list):
                check("(L) %s chay duoc %r" % (code, rows), False)
                continue
            check("(L) %s di kho, 0 luot MES du lieu (%d)" % (code, len(MES.fetches)),
                  p.get("dw_source") == "sun_core" and not MES.fetches)
            vn = sum(r["loss_count"] for r in rows)
            vm = sum(r["loss_minutes"] for r in rows)
            check("(L) %s tong %d doan / %.1f phut = %d / %.2f" % (code, vn, vm, n, m),
                  vn == n and abs(vm - m) <= 0.05 * len(rows) + 1e-6)
            ind = indep_machine(kfac, frm, to) if view == "loss_machine" else indep_line(kfac, frm, to)
            key = "equipment" if view == "loss_machine" else "line"
            got = {r[key]: r for r in rows}
            # loss_line liet ke ca line chi co lich (0 doan dung) -> tap line co dung phai trung SQL goc
            with_loss = {k for k, r in got.items() if r["loss_count"]}
            check("(L) %s cung tap %s co dung voi SQL goc (%d / %d)" % (code, key, len(with_loss), len(ind)),
                  with_loss == set(ind))
            bad = []
            for k, (cn, cm, cw) in ind.items():
                r = got.get(k)
                if r is None:
                    continue
                want = (cn, round(cm, 1), round(cw, 1), av(cw, cm))
                have = (r["loss_count"], r["loss_minutes"], r["work_minutes"], r["availability_pct"])
                # phut: view cong float tung nhom ngay roi lam tron 0,1 -> lech toi da 0,1 o ranh x,x5
                if have[0] != want[0] or abs(have[1] - want[1]) > 0.1 + 1e-9 or have[2] != want[2] \
                        or (want[3] is None) != (have[3] is None) or (
                        want[3] is not None and abs(have[3] - av(r["work_minutes"], r["loss_minutes"])) > 0.011):
                    bad.append((k, have, want))
            check("(L) %s tung %s: dem / phut / gio lam / availability khop SQL goc %r" % (code, key, bad[:3]),
                  not bad)
            if view == "loss_machine":
                for eq in DUP_EQ:
                    if eq in ind:
                        check("(L) %s may trung ma %s khong nhan doi phut" % (code, eq),
                              got.get(eq, {}).get("loss_count") == ind[eq][0])
            vi = " ".join(x[0] for x in notes)
            check("(L) %s ghi chu nguon kho + so doan loai" % code, "kho bản sao" in vi and "Đã loại " in vi)
        # ghi chu dem dung so doan loai (2024-09: 17 doan am)
        p = plan("loss_machine", "equipment", "TMS", "2024-09-01", "2024-09-30")
        _r, notes = execute(p)
        vi = " ".join(x[0] for x in notes)
        en = " ".join(x[1] for x in notes)
        check("(L) TMS 2024-09 ghi chu VN 'Đã loại 17 đoạn' + -24258 phut %r" % vi[:250],
              "Đã loại 17 đoạn dừng không hợp lệ" in vi and "-24258 phút" in vi)
        check("(L) TMS 2024-09 ghi chu EN 'Excluded 17'", "Excluded 17 invalid stop segment" in en)
        p = plan("loss_line", "line", "TMS", "2025-10-01", "2025-10-31")
        _r, notes = execute(p)
        check("(L) TMS line 2025-10 ghi chu loai 1 doan (1455 phut)",
              any("Đã loại 1 đoạn dừng không hợp lệ" in x[0] and "1455 phút" in x[0] for x in notes))

        # Duong API that su (kho thieu / rong)
        for name, view, fac, frm, to in (
                ("TMS may 2026-05 (kho thieu thang)", "loss_machine", "TMS", "2026-05-01", "2026-05-31"),
                ("TMS may 2026-04..06 (thieu 05 giua)", "loss_machine", "TMS", "2026-04-01", "2026-06-30"),
                ("TMS line 2025-11..2026-01 (lich thieu 2025-12)", "loss_line", "TMS", "2025-11-01", "2026-01-31"),
                ("TMS line 31/12/2025..01/01/2026 (lich + dung thieu 12)", "loss_line", "TMS", "2025-12-31",
                 "2026-01-01"),
                ("DJVN dung line 2026-07 (production 0 dong)", "loss_line", "DJVN", "2026-07-01", "2026-07-31"),
                ("TMS may 2023-05 (chi co doan khong hop le)", "loss_machine", "TMS", "2023-05-01", "2023-05-31"),
                ("DJVN may 2026-04 (truoc do phu kho)", "loss_machine", "DJVN", "2026-04-01", "2026-04-30")):
            p = plan(view, "equipment" if view == "loss_machine" else "line", fac, frm, to)
            rows, notes = execute(p)
            check("(L) %s -> API (MES lay du lieu %d, dw_source %r)" % (name, len(MES.fetches), p.get("dw_source")),
                  isinstance(rows, list) and MES.fetches and not p.get("dw_source")
                  and not any("kho bản sao" in x[0] for x in notes))

        # Dot bien tren kho that qua execute: so phai khac bao chung
        s = dw_reader.SQL_LOSS_RANGE
        muts = (("bo loc scope", s.replace(" AND l.scope = $4", ""), "loss_line", "TMS", "2026-08-01",
                 "2026-08-31", 157, 2970.0),
                ("bo loc is_valid", s.replace(" FILTER (WHERE l.is_valid)", ""), "loss_machine", "TMS",
                 "2024-09-01", "2024-09-30", 270, 14570.70),
                ("bo DISTINCT ON may", s.replace("DISTINCT ON (equipment_code) ", ""), "loss_machine", "DJVN",
                 "2026-07-01", "2026-07-31", 28, 3294.07),
                ("bo DISTINCT ON cong doan", s.replace("DISTINCT ON (process_id) ", ""), "loss_machine", "TMS",
                 "2026-08-01", "2026-08-31", 127, 11901.07),
                )
        for name, mut, view, fac, frm, to, n, m in muts:
            check("(L) dot bien %s doi duoc cau" % name, mut != s)
            SUBST[s] = mut
            try:
                p = plan(view, "equipment" if view == "loss_machine" else "line", fac, frm, to)
                rows, _n = execute(p)
            finally:
                SUBST.clear()
            same = (isinstance(rows, list) and p.get("dw_source") == "sun_core"
                    and sum(r["loss_count"] for r in rows) == n
                    and abs(sum(r["loss_minutes"] for r in rows) - m) <= 0.05 * len(rows) + 1e-6)
            check("(L) dot bien %s -> so khac / ve API (test do)" % name, not same)
        # Hai dot bien khong quan sat duoc qua execute tren du lieu 05/10 (TMS khong co ma tram trung; lich khong
        # hop le DJVN chi o cong doan khong co dung may; DJVN dung line ve API) -> kiem o muc SQL tren kho that.
        def tot(sql, args):
            return psql("SELECT coalesce(sum(rows), 0) || '|' || round(coalesce(sum(minutes), 0), 2) FROM (%s) x"
                        % lit(sql, args))
        dup_ws = psql("SELECT count(*) FROM (SELECT workstation_code FROM core.dim_org WHERE factory = 'DJVN1' "
                      "AND workstation_code IS NOT NULL GROUP BY 1 HAVING count(*) > 1) x")
        a1 = tot(s, ("DJVN1", "2026-07-01", "2026-09-30", "machine"))
        a2 = tot(s.replace("DISTINCT ON (workstation_code) ", ""), ("DJVN1", "2026-07-01", "2026-09-30", "machine"))
        print("INFO bo DISTINCT ON tram (DJVN1 may 07..09, %s ma tram trung): %s -> %s" % (dup_ws, a1, a2))
        check("(L) DISTINCT ON tram: cau goc DJVN1 07..09 = bang gop (28+16+11 doan) %s" % a1,
              a1.split("|")[0] == "55")
        c = dw_reader.SQL_LOSS_CAL
        q = "SELECT round(coalesce(sum(minutes), 0), 2) FROM (%s) x"
        c1 = psql(q % lit(c, ("DJVN1", "2026-07-01", "2026-07-31")))
        c2 = psql(q % lit(c.replace(" FILTER (WHERE is_valid)", ""), ("DJVN1", "2026-07-01", "2026-07-31")))
        check("(L) lich DJVN 07 hop le = 1.416.870 phut (kho-du-lieu-MES.md) %s" % c1, float(c1) == 1416870.0)
        check("(L) dot bien lich bo is_valid -> tong lich khac (%s -> %s)" % (c1, c2), c1 != c2)
    finally:
        dw_reader._run = REAL["_run"]


# ---------------------------------------------------------------- (R) hoi quy view cu / moi
def load_old(tmp):
    src = subprocess.run(["git", "show", "7652d91:Backend/app/adapters/oee_service.py"], capture_output=True,
                         text=True, cwd=HERE)
    if src.returncode != 0:
        print("BO QUA (R): khong lay duoc ban 7652d91 (%s)" % src.stderr.strip()[:100])
        return None
    path = os.path.join(tmp, "oee_old_7652d91.py")
    with open(path, "w", encoding="utf-8") as f:
        f.write(src.stdout)
    spec = importlib.util.spec_from_file_location("app.adapters._oee_old_7652d91", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def rand_api_data(rnd):
    lines = ["L%d" % i for i in range(rnd.randint(0, 4))]
    procs = ["P%d" % i for i in range(rnd.randint(0, 5))]
    days = ["2026-10-%02d" % d for d in (1, 2, 3)] + ["2026-09-30", "2026-09-30T08:00:00"]
    shifts = ["SHIFT 1", "SHIFT 2", "?"]
    from collections import defaultdict
    cal = defaultdict(float)
    pl = {}
    for pc in procs:
        if lines and rnd.random() < 0.8:
            pl[pc] = rnd.choice(lines)
        for _ in range(rnd.randint(0, 4)):
            cal[(pc, rnd.choice(days), rnd.choice(shifts))] += rnd.choice([0.0, 120.0, 480.0, 330.5])
    ll, ml = [], []
    for _ in range(rnd.randint(0, 25)):
        ll.append({"line": rnd.choice(lines + ["?"]), "process": rnd.choice(procs + [None]), "date": rnd.choice(days),
                   "shift": rnd.choice(shifts), "minutes": rnd.choice([0.0, 1.5, 30.0, 1500.0, -20.0]),
                   "productive": rnd.random() < 0.5, "classification": None, "loss_cls": None, "reason": None})
    for _ in range(rnd.randint(0, 25)):
        ml.append({"equipment": rnd.choice(["E1", "E2", "E3", None]), "equipment_name": rnd.choice(["n", None]),
                   "line": rnd.choice(lines + ["?"]), "process": rnd.choice(procs + [None]),
                   "date": rnd.choice(days), "shift": rnd.choice(shifts),
                   "minutes": rnd.choice([0.0, 2.25, 60.0, -5.0])})
    return {"cal_proc": cal, "proc_line": pl, "line_loss": ll, "mc_loss": ml, "po": [], "defects": [], "scans": []}


def case_regression():
    tmp = tempfile.mkdtemp(prefix="b09d3_tester_")
    try:
        old = load_old(tmp)
        if old is None:
            return
        o, n = old.OeeService(), oe.OeeService()
        rnd = random.Random(20261005)
        dims_set = ([], ["line"], ["equipment"], ["month"], ["shift"], ["process"], ["line", "month"],
                    ["equipment", "shift"], ["line", "shift", "month"], ["process", "month"], ["date"],
                    ["model"], ["equipment", "line", "process"])
        diff = []
        for i in range(300):
            data = rand_api_data(rnd)
            for dims in dims_set:
                for fn in ("_view_loss_line", "_view_loss_machine"):
                    a = getattr(o, fn)(data, list(dims))
                    b = getattr(n, fn)(data, list(dims))
                    if a != b:
                        diff.append((i, fn, dims))
        check("(R) 300 bo du lieu API x 13 nhom x 2 view: view moi = view 7652d91 %r" % diff[:3], not diff)
        # _load khong doi: so nguyen van ham
        import inspect
        # B09d3b co y doi _load (loai doan dung am / > 24h / khong doc duoc, luat 20/09): chi cho phep cac dong
        # khac 7652d91 thuoc thay doi do (lossTime / sec / loss_bad / _bad / ghi log); dong khac doi -> van do
        import difflib
        import re as _re
        b09d3b = _re.compile(r"lossTime|\bsec\b|loss_bad|_bad\(|scope|logger\.warning|\" %\.1f phut|^\s*$|^\s*#|"
                             r"^\s*continue\s*$|^\s*if n:\s*$|^\s*for it in loss_(line|mc):\s*$|def _bad|f = _loss_raw|"
                             r"if f is not None|\+= f / 60|"
                             # BAI56 vong 3: 2 ghi chu quet doi tu mark_note(vi, en) sang ghi_cau (vi/en/ko o ktl)
                             r"mark_note\(|Đã bỏ %d|Dropped %d|scan date\)|ghi_cau\(\"oee_scan_|"
                             r"lượt quét có số lượng|scans have an unreadable|% \(fname, off_range, valid\)")
        dl = [x[1:] for x in difflib.unified_diff(inspect.getsource(old.OeeService._load).splitlines(),
                                                 inspect.getsource(oe.OeeService._load).splitlines(), lineterm="", n=0)
              if x[:1] in "+-" and not x.startswith(("+++", "---"))]
        lech = [x for x in dl if not b09d3b.search(x)]
        # MUSE-C35: nhom khong lenh -> None (chu SP 24/10, S2 quyet 25/10): cho phep cac dong cua khoi doc lich/ke hoach MUSE-C35 (cal_thieu/cal_tong/po_thieu/po_tong/chi_so.so)
        lech = [x for x in lech if not _re.search(
            r"cal_thieu|cal_tong|po_thieu|po_tong|chi_so\.so\(|if m is None:|if p is None:|^\s*else:\s*$|"
            r'"plan": (p|float\(r\.get\("planQty"\) or 0\)),|'
            r'cal_proc\[\(pc, s\.get\("workDate"\) or "", sh\)\] \+= (m|float\(s\.get\("workTime"\) or 0\))', x)]
        # KHOAN-E982 V2 (GS E988, S2 tra): KHOAN-E942-A1-TRAM-SL-OEE V1 (e7274b39) + V2 (90757a99) co y doi
        # _load: giu 'workstation' tren dong scan va 'workstation_code' tren dong defect de loc du lieu tram.
        # Chi cho phep cac dong doi mang dung 2 khoa do; dong doi khac van do.
        lech = [x for x in lech if not _re.search(r"[\"']workstation(_code)?[\"']\s*:", x)]
        # KHOAN-E982 V3 (S2 tra V2 tren cay day du): E942-A1 V1 e7274b39
        # split the scan dict line so the workstation line follows: the
        # old/new ideal_minutes lines differ ONLY in the tail ('})' ->
        # ','); the _ws/_ws_code lines lift the station of a defect row.
        # KHOAN-E982 V4 (S2 tra V3 tren cay day du): E942-A1 V1 e7274b39
        # split the defect dict line the same way: the old/new qty lines
        # differ ONLY in the tail ('})' -> ',') so the workstation_code
        # line follows; the value stays 1.0, any other change still fails.
        # Allow exactly these 4 forms; any other changed line still fails.
        lech = [x for x in lech if not _re.search(
            r'"ideal_minutes": q \* t / 60\.0 if t else 0\.0, "no_tact_qty": 0\.0 if t else q(}\)|,)\s*$|'
            r'^\s*_ws = x\.get\("workStation"\) or \{\}\s*$|'
            r'^\s*_ws_code = _ws\.get\("code"\) if isinstance\(_ws, dict\) else None\s*$|'
            r'"qty": float\(q\) if isinstance\(q, \(int, float\)\) else 1\.0(}\)|,)\s*$', x)]

        check("(R) _load cua oee_service chi doi phan B09d3b so voi 7652d91 %r" % lech[:3], not lech)
        # B65-1 co y doi ma _view_oee (phep chia qua chi_so, B53c2 ghi chu) -> khong so nguyen van nua ma so SO:
        # 300 bo du lieu (lich + dung + quet / ke hoach / loi) x 5 nhom: moi dong view moi = view 7652d91
        rnd2 = random.Random(20261014)
        d_oee = []
        for i in range(300):
            data = rand_api_data(rnd2)
            lns = sorted({v for v in data["proc_line"].values()}) or ["L0"]
            dd = ["2026-10-01", "2026-10-02", "2026-09-30"]
            for _ in range(rnd2.randint(0, 8)):
                q = rnd2.choice([1.0, 50.0, 333.0])
                t = rnd2.choice([0.0, 30.0, 61.5])
                data["scans"].append({"line": rnd2.choice(lns), "date": rnd2.choice(dd), "po": "", "qty": q,
                                      "ideal_minutes": q * t / 60.0, "no_tact_qty": 0.0 if t else q})
            for _ in range(rnd2.randint(0, 4)):
                data["po"].append({"line": rnd2.choice(lns), "date": rnd2.choice(dd), "plan": rnd2.choice([0.0, 100.0])})
                data["defects"].append({"line": rnd2.choice(lns), "date": rnd2.choice(dd), "qty": rnd2.choice([0.0, 3.0])})
            data["scan_rows"] = len(data["scans"])
            for dims in (["line"], ["line", "month"], ["line", "shift"], ["line", "date"], ["date"]):
                # MUSE-C35: nhom khong lenh -> None (chu SP 24/10, S2 quyet 25/10): ban 7652d91 ghi 0.0 cho nhom khong co lenh
                ro = o._view_oee(data, list(dims))
                ed = [d for d in dims if d in ("line", "shift", "month", "date")] or ["line"]
                ed = ed if "line" in ed else ["line"] + ed
                pd = [d for d in ed if d != "shift"]
                po_k = {tuple(oe.OeeService._key(r, pd)) for r in data["po"]}
                for r in ro:
                    if r.get("plan_qty") == 0.0 and tuple(r.get(d) for d in pd) not in po_k:
                        r["plan_qty"] = None
                rn = n._view_oee(data, list(dims))
                if ro != rn:
                    d_oee.append((i, dims))
        check("(R) _view_oee: 300 bo du lieu x 5 nhom, so moi = so 7652d91 %r" % d_oee[:3], not d_oee)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- (F) kho gia
def lrow(scope, d, line, ws, eq, prod, name, pc, n, m, bn=0, bm=0):
    return {"_scope": scope, "date": d, "line_code": line, "workstation_code": ws, "equipment_code": eq,
            "productivity": prod, "equipment_name": name, "process_code": pc, "rows": n,
            "minutes": None if m is None else Decimal(str(m)), "bad_rows": bn, "bad_minutes": Decimal(str(bm))}


def crow(pc, line, d, shift, m, bad=0):
    return {"process_code": pc, "line_code": line, "date": d, "shift": shift,
            "minutes": None if m is None else Decimal(str(m)), "bad_rows": bad}


class Kho:
    def __init__(self, loss, cal, snap="raw_tms_20261004", ignore_scope=False):
        self.loss, self.cal, self.snap, self.ignore_scope = loss, cal, snap, ignore_scope
        self.calls = []

    async def run(self, *queries):
        out = []
        for sql, args in queries:
            if sql not in dw_reader.ALL_SQL:
                raise dw_reader.DwUnavailable("ngoai danh sach")
            self.calls.append(sql)
            if sql == dw_reader.SQL_SNAPSHOT:
                out.append([(self.snap,)])
            elif sql == dw_reader.SQL_LOSS_RANGE:
                out.append([r for r in self.loss if (self.ignore_scope or r["_scope"] == args[3])
                            and args[1] <= r["date"] <= args[2]])
            elif sql == dw_reader.SQL_LOSS_CAL:
                out.append([r for r in self.cal if args[1] <= r["date"] <= args[2]])
            else:
                out.append([])
        return out


D = date
BASE_LOSS = [lrow("machine", D(2026, 8, 3), "L1", "W1", "E1", None, "May 1", "P1", 2, 30, 3, 4500),
             lrow("production", D(2026, 8, 3), "L1", "W1", None, "Y", None, "P1", 4, 40)]
BASE_CAL = [crow("P1", "L1", D(2026, 8, 3), "S1", 480)]


def fake(p, loss=None, cal=None, **kw):
    k = Kho(BASE_LOSS if loss is None else loss, BASE_CAL if cal is None else cal, **kw)
    dw_reader._run = k.run
    try:
        rows, notes = execute(p)
    finally:
        dw_reader._run = REAL["_run"]
    return rows, notes, k


def case_fake():
    # nhom rong / tieng Anh / tieng Han
    for name, p, want_view in (
            ("nhom rong (may)", plan("loss_machine", None, "TMS", "2026-08-01", "2026-08-31"), "m"),
            ("tieng Anh 'machine downtime'", plan("loss_machine", "equipment", "TMS", "2026-08-01", "2026-08-31",
                                                  raw="machine downtime August 2026"), "m"),
            ("tieng Han '설비 정지' (khong co tu may) -> dung line", plan("loss_line", "line", "TMS", "2026-08-01",
                                                                     "2026-08-31", raw="8월 설비 정지 시간"), "l")):
        rows, notes, k = fake(p)
        ok = isinstance(rows, list) and p.get("dw_source") == "sun_core" and not MES.fetches and len(rows) == 1
        if ok and want_view == "m":
            ok = rows[0].get("equipment") == "E1" and rows[0]["loss_count"] == 2
        elif ok:
            ok = rows[0].get("line") == "L1" and rows[0]["loss_count"] == 4
        check("(F) %s -> kho, dung view %r" % (name, rows), ok)

    # count Decimal / so lon tu kho
    loss = [lrow("machine", D(2026, 8, 3), "L1", "W1", "E1", None, "May 1", "P1", Decimal("5"), 50)]
    p = plan("loss_machine", "equipment", "TMS", "2026-08-01", "2026-08-31")
    rows, _n, _k = fake(p, loss=loss)
    check("(F) count Decimal -> int 5 %r" % (rows,),
          isinstance(rows, list) and rows and rows[0]["loss_count"] == 5 and isinstance(rows[0]["loss_count"], int))

    # rows am o nhom hop le -> bo (n <= 0) nhung khong lam am loss_count
    loss = [lrow("machine", D(2026, 8, 3), "L1", "W1", "E1", None, "May 1", "P1", -3, 10),
            lrow("machine", D(2026, 8, 4), "L1", "W1", "E2", None, "May 2", "P1", 1, 5)]
    rows, _n, _k = fake(plan("loss_machine", "equipment", "TMS", "2026-08-01", "2026-08-31"), loss=loss)
    check("(F) so doan am -> khong dem am %r" % (rows,),
          isinstance(rows, list) and all(r["loss_count"] >= 0 for r in rows))

    # lich hop le am (kho hong) -> khong duoc ra availability > 100 hoac gio lam am
    cal = [crow("P1", "L1", D(2026, 8, 3), "S1", -480)]
    p = plan("loss_machine", "equipment", "TMS", "2026-08-01", "2026-08-31")
    rows, _n, _k = fake(p, cal=cal)
    # Reviewer B09d3 v1: lich am phai ve API nhu phut dung am (truoc day ra availability 106,25 %)
    check("(F) lich hop le am -> API, khong availability > 100 %r" % (rows if not isinstance(rows, list) else "",),
          isinstance(rows, list) and not p.get("dw_source") and MES.fetches
          and all((r.get("availability_pct") or 0) <= 100 for r in rows))

    # lich Infinity / chuoi -> API
    for bad in (Decimal("-Infinity"), "abc", float("nan")):
        c = [dict(BASE_CAL[0], minutes=bad)]
        p = plan("loss_line", "line", "TMS", "2026-08-01", "2026-08-31")
        rows, _n, _k = fake(p, cal=c)
        check("(F) lich %r -> API" % (bad,), isinstance(rows, list) and not p.get("dw_source") and MES.fetches)
    # bad_rows NaN -> API
    loss = [dict(BASE_LOSS[0], bad_minutes=Decimal("NaN"))]
    p = plan("loss_machine", "equipment", "TMS", "2026-08-01", "2026-08-31")
    rows, _n, _k = fake(p, loss=loss)
    check("(F) bad_minutes NaN -> API", isinstance(rows, list) and not p.get("dw_source") and MES.fetches)

    # work = 0 (lich 0 phut hop le) -> availability None, khong chia 0
    p = plan("loss_line", "line", "TMS", "2026-08-01", "2026-08-31")
    rows, _n, _k = fake(p, cal=[crow("P1", "L1", D(2026, 8, 3), "S1", 0)])
    check("(F) lich 0 phut -> availability None %r" % (rows,),
          isinstance(rows, list) and rows and rows[0]["availability_pct"] is None)

    # ghi chu: bad_rows den tu nhom co ca dong hop le (3 doan, 4500 phut) -> VN + EN neu so
    p = plan("loss_machine", "equipment", "TMS", "2026-08-01", "2026-08-31")
    rows, notes, _k = fake(p)
    vi = " ".join(x[0] for x in notes)
    en = " ".join(x[1] for x in notes)
    check("(F) ghi chu VN 'Đã loại 3 đoạn' 4500 phut, khong lan sang tieng Anh %r" % vi[:200],
          "Đã loại 3 đoạn dừng không hợp lệ" in vi and "4500 phút" in vi and "Excluded" not in vi)
    check("(F) ghi chu EN 'Excluded 3' %r" % en[:200], "Excluded 3 invalid stop segment" in en and "đoạn" not in en)
    check("(F) ghi chu nhac TMS / FAC01 + ngay ban sao 04/10", "FAC01" in vi and "04/10" in vi)

    # sai nha may / routing test / token hong / kho tat -> 0 cau SQL dung
    for name, p, code, flag in (
            ("routing FAC01 (MES test)", plan("loss_machine", "equipment", "FAC01", "2026-08-01", "2026-08-31"),
             200, "true"),
            ("nha may DJVN2 la", plan("loss_machine", "equipment", "DJVN2", "2026-08-01", "2026-08-31"), 200, "true"),
            ("token hong (401)", plan("loss_machine", "equipment", "TMS", "2026-08-01", "2026-08-31"), 401, "true"),
            ("token hong (403)", plan("loss_line", "line", "TMS", "2026-08-01", "2026-08-31"), 403, "true"),
            ("token None", plan("loss_machine", "equipment", "TMS", "2026-08-01", "2026-08-31", token=None), 200,
             "true"),
            ("DW_READ_ENABLED=0", plan("loss_machine", "equipment", "TMS", "2026-08-01", "2026-08-31"), 200, "0"),
            ("DW_READ_ENABLED rong", plan("loss_machine", "equipment", "TMS", "2026-08-01", "2026-08-31"), 200, "")):
        os.environ["DW_READ_ENABLED"] = flag
        try:
            k = Kho(BASE_LOSS, BASE_CAL)
            dw_reader._run = k.run
            ss._token_cache.clear()
            oe._service = None
            MES.reset(code)
            data_notes.begin()
            try:
                rows = chay_khai(oe.OeeService().execute(p), ctx=ctx_tu_auth(p.get("auth")))
            except Exception as e:  # noqa: BLE001
                rows = e
        finally:
            os.environ["DW_READ_ENABLED"] = "true"
            dw_reader._run = REAL["_run"]
        loss_sql = [s for s in k.calls if s in (dw_reader.SQL_LOSS_RANGE, dw_reader.SQL_LOSS_CAL)]
        notes = data_notes.snapshot()["notes"]
        if code in (401, 403):
            # _dw_checked kiem token SONG SONG voi doc kho (B10b2): doc co the da chay nhung ket qua phai bi bo
            check("(F) %s -> bo ket qua kho, ve API, khong ghi chu kho" % name,
                  isinstance(rows, list) and not p.get("dw_source") and MES.fetches
                  and not any("kho bản sao" in x[0] for x in notes))
        else:
            check("(F) %s -> 0 cau SQL dung/lich, khong dw_source %r" % (name, k.calls[:2]),
                  not loss_sql and not p.get("dw_source"))

    # nhom theo ngay / ca / cong doan / model -> API; view oee -> API
    for name, view, gb in (("nhom theo ngay", "loss_line", ["line", "date"]),
                           ("nhom ca (may)", "loss_machine", ["equipment", "shift"]),
                           ("nhom cong doan + thang", "loss_line", ["process", "month"]),
                           ("view oee", "oee", "line")):
        p = plan(view, gb, "TMS", "2026-08-01", "2026-08-31", raw="OEE" if view == "oee" else None)
        rows, _n, k = fake(p)
        check("(F) %s -> khong doc kho dung" % name,
              not p.get("dw_source") and not any(s == dw_reader.SQL_LOSS_RANGE for s in k.calls))

    # period spanning into the still-open month (15th of last month .. today) -> 0 SQL;
    # derived from today so the case does not silently close as the calendar moves on
    _today = date.today()
    _prev = date(_today.year - (_today.month == 1), (_today.month - 2) % 12 + 1, 15)
    p = plan("loss_machine", "equipment", "TMS", _prev.isoformat(), _today.isoformat())
    rows, _n, k = fake(p)
    check("(F) ky vat sang thang mo -> 0 cau SQL kho %r" % k.calls[:2], not k.calls and not p.get("dw_source"))


def main():
    mes_gateway.request = MES.request
    try:
        env()
        case_regression()
        case_fake()
        case_live()
    finally:
        mes_gateway.request = REAL["request"]
        dw_reader._run = REAL["_run"]
        for k, v in SAVED.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    # BAI 54 v5: hai ca bat buoc cua bo (khai A + plan/tham so khong mang A -> MES nhan A; tham so B -> Tron)
    for _t, _ok, _info in hai_ca_v5('supply', 'oee'):
        check(_t, _ok)
    print("%d/%d ca dung" % (total - fails, total))
    print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
